from io import BytesIO
from time import monotonic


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


def generate_mesh(inputs, prompt, quality, target, progress, model="auto", text_model="local-text",
                  checkpoint=None, text_options=None):
    import torch
    from local_models import download_model, render_text

    torch.set_num_threads(4)
    if prompt:
        reference = render_text(prompt, progress, model=text_model, checkpoint=checkpoint, options=text_options)
        with BytesIO() as data:
            reference.save(data, format="PNG")
            inputs = {"front": data.getvalue()}
    if model == "wonder3d-turbo":
        from wonder3d_cpu import condition_views

        if prompt or len(inputs) != 1:
            raise ValueError("Otomatik pafta için tek bir tam boy ön görsel yükle.")
        progress("Ön görsel pafta için hazırlanıyor…", stage="view-reference")
        image = prepare_references(inputs)["front"]
        inputs = condition_views(image, target, progress, quality)
        model = "multiview-turbo"
    if model == "auto":
        model = "multiview" if len(inputs) > 1 else "standard"
    if model == "triposr":
        from triposr_cpu import generate_triposr

        progress("TripoSR için ön görünüm hazırlanıyor…")
        image = prepare_references({"front": inputs["front"]})["front"]
        if prompt:
            image.save(target.parent / "reference.png")
        return generate_triposr(image, quality, target, progress)
    from hy3dgen.shapegen import Hunyuan3DDiTFlowMatchingPipeline

    _, _, multi, turbo = MODELS[model]
    if not multi:
        inputs = {"front": inputs["front"]}
    progress("Referans görselleri hazırlanıyor…", stage="references")
    images = prepare_references(inputs)
    if prompt:
        images["front"].save(target.parent / "reference.png")

    progress("Model dosyaları hazırlanıyor. İlk kullanımda birkaç GB indirilebilir…", stage="geometry-weights")
    weight_start = monotonic()
    config, weights = download_model(model)
    weight_seconds = round(monotonic() - weight_start)
    progress("Model belleğe yükleniyor…", stage="geometry-load", weight_seconds=weight_seconds)
    pipeline = Hunyuan3DDiTFlowMatchingPipeline.from_single_file(
        weights, config, device="cpu", dtype=torch.float32, use_safetensors=True,
    )
    steps, resolution = QUALITY[quality]
    if turbo:
        steps = 5
    geometry_start = monotonic()
    progress("Görünümler 3D model için işleniyor…", stage="geometry-conditioning", geometry_started_at=geometry_start)

    def begin_geometry(_, __):
        sampling_hook.remove()
        progress("3D geometri hesaplanıyor…", stage="geometry", total_steps=steps)

    sampling_hook = pipeline.model.register_forward_pre_hook(begin_geometry)

    def step_progress(step_index, _timestep, _outputs):
        completed = min(int(step_index) + 1, steps)
        if completed == steps:
            progress("Yüzey ağı çıkarılıyor…", stage="mesh-export")
        else:
            progress("3D geometri hesaplanıyor…", stage="geometry", completed_steps=completed)

    try:
        mesh = pipeline(
            image=images if multi else images["front"], num_inference_steps=steps,
            octree_resolution=resolution, num_chunks=4000,
            generator=torch.Generator().manual_seed(12345),
            callback=step_progress, callback_steps=1,
        )[0]
    finally:
        sampling_hook.remove()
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
