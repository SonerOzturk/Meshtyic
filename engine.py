import base64
import json
from io import BytesIO
from time import monotonic
from urllib.request import Request, urlopen


QUALITY = {
    "draft": (20, 128),
    "balanced": (30, 192),
    "detail": (45, 256),
}
MODELS = {
    "standard": ("tencent/Hunyuan3D-2", "hunyuan3d-dit-v2-0", False, False),
    "multiview": ("tencent/Hunyuan3D-2mv", "hunyuan3d-dit-v2-mv", True, False),
    "multiview-turbo": ("tencent/Hunyuan3D-2mv", "hunyuan3d-dit-v2-mv-turbo", True, True),
    "mini": ("tencent/Hunyuan3D-2mini", "hunyuan3d-dit-v2-mini", False, False),
    "mini-turbo": ("tencent/Hunyuan3D-2mini", "hunyuan3d-dit-v2-mini-turbo", False, True),
}


def text_image(prompt):
    body = json.dumps({
        "prompt": prompt + ", full body, front view, isolated on plain background, entire figure in frame",
        "steps": 20, "width": 512, "height": 512, "batch_size": 1,
    }).encode()
    request = Request("http://127.0.0.1:7860/sdapi/v1/txt2img", body,
                      headers={"Content-Type": "application/json"})
    try:
        with urlopen(request, timeout=1800) as response:
            image = json.load(response)["images"][0]
        return base64.b64decode(image, validate=True)
    except (OSError, ValueError, KeyError, IndexError) as error:
        raise RuntimeError("Yerel Stable Diffusion API yanıt vermedi. API'nin 7860 portunda açık olduğunu kontrol et.") from error


def generate_mesh(inputs, prompt, quality, target, progress, model="auto"):
    import torch
    from huggingface_hub import hf_hub_download
    from hy3dgen.shapegen import Hunyuan3DDiTFlowMatchingPipeline
    torch.set_num_threads(4)
    if prompt:
        progress("Metinden referans görsel üretiliyor…")
        inputs = {"front": text_image(prompt)}
    if model == "auto":
        model = "multiview" if len(inputs) > 1 else "standard"
    repo, folder, multi, turbo = MODELS[model]
    if not multi:
        inputs = {"front": inputs["front"]}
    progress("Referans görselleri hazırlanıyor…")
    images = prepare_references(inputs)
    if prompt:
        images["front"].save(target.parent / "reference.png")

    progress("Model dosyaları hazırlanıyor. İlk kullanımda birkaç GB indirilebilir…")
    weight_start = monotonic()
    config = hf_hub_download(repo, "config.yaml", subfolder=folder)
    weights = hf_hub_download(repo, "model.fp16.safetensors", subfolder=folder)
    weight_seconds = round(monotonic() - weight_start)
    progress("Model belleğe yükleniyor…", weight_seconds=weight_seconds)
    pipeline = Hunyuan3DDiTFlowMatchingPipeline.from_single_file(
        weights, config, device="cpu", dtype=torch.float32, use_safetensors=True,
    )
    steps, resolution = QUALITY[quality]
    if turbo:
        steps = 5
    geometry_start = monotonic()
    progress("3D geometri hesaplanıyor…", geometry_started_at=geometry_start)

    def step_progress(_, step, *__):
        progress(f"3D geometri hesaplanıyor · {min(step + 1, steps)}/{steps}")

    mesh = pipeline(
        image=images if multi else images["front"], num_inference_steps=steps,
        octree_resolution=resolution, num_chunks=4000,
        generator=torch.Generator().manual_seed(12345),
        callback=step_progress, callback_steps=1,
    )[0]
    if mesh is None or not len(mesh.faces):
        raise RuntimeError("Model geçerli geometri üretmedi. Farklı bir referans görseli dene.")
    pending = target.with_suffix(".tmp")
    mesh.export(pending, file_type="glb")
    pending.replace(target)
    return round(monotonic() - geometry_start)


def prepare_references(inputs):
    from PIL import Image, ImageOps, UnidentifiedImageError

    images = {}
    segmentation = None
    for view, content in inputs.items():
        try:
            with Image.open(BytesIO(content)) as source:
                if source.format not in {"PNG", "JPEG", "WEBP"}:
                    raise ValueError("PNG, JPG veya WEBP kullan.")
                if source.width * source.height > 24_000_000:
                    raise ValueError("Referans görselinin çözünürlüğü çok büyük.")
                image = ImageOps.exif_transpose(source).convert("RGBA")
        except (UnidentifiedImageError, Image.DecompressionBombError, OSError) as error:
            raise ValueError("Referans görseli okunamadı veya çözünürlüğü çok büyük.") from error
        image.thumbnail((1024, 1024))
        if image.getchannel("A").getextrema() == (255, 255):
            from rembg import new_session, remove

            if segmentation is None:
                segmentation = new_session("u2netp", providers=["CPUExecutionProvider"])
            image = remove(image.convert("RGB"), session=segmentation)
        alpha = image.getchannel("A").point(lambda value: 0 if value < 24 else value)
        bounds = alpha.getbbox()
        if not bounds or min(bounds[2] - bounds[0], bounds[3] - bounds[1]) < 4:
            raise ValueError("Görselde belirgin bir figür bulunamadı.")
        image.putalpha(alpha)
        images[view] = image
    return images


def color_mesh(source, inputs, target, progress):
    import trimesh

    from paint import project_colors

    progress("Referans renkleri hazırlanıyor…")
    references = prepare_references(inputs)
    mesh = trimesh.load(source, force="mesh", process=False)
    if mesh.is_empty or len(mesh.vertices) < 3:
        raise ValueError("Kaydedilmiş GLB dosyasında boyanabilir geometri yok.")
    progress("Renkler model yüzeyine aktarılıyor…")
    mesh.visual = trimesh.visual.ColorVisuals(mesh, vertex_colors=project_colors(mesh, references))
    pending = target.with_suffix(".tmp")
    mesh.export(pending, file_type="glb")
    pending.replace(target)
