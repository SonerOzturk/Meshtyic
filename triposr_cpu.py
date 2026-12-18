from pathlib import Path
import sys
from time import monotonic


ROOT = Path(__file__).resolve().parent
MODEL_REPO = "stabilityai/TripoSR"
REVISION = "5b521936b01fbe1890f6f9baed0254ab6351c04a"
RESOLUTIONS = {"draft": 80, "balanced": 112, "detail": 160}


def orient_glb(model, target):
    from trimesh.transformations import rotation_matrix
    from math import pi

    # TripoSR uses +Z up. glTF and the viewer use +Y up.
    model.apply_transform(rotation_matrix(-pi / 2, (1, 0, 0)))
    pending = target.with_suffix(".tmp")
    model.export(pending, file_type="glb", include_normals=True)
    pending.replace(target)


def reorient_triposr(source, target):
    from trimesh import load_scene

    scene = load_scene(source, process=False)
    if scene.is_empty:
        raise ValueError("GLB dosyasında döndürülebilecek geometri yok.")
    orient_glb(scene, target)


def generate_triposr(image, quality, target, progress):
    source = ROOT / "TripoSR"
    if not (source / "tsr/system.py").is_file():
        raise RuntimeError("TripoSR kurulmamış. Terminal’de bash kur-mac.sh --triposr çalıştır.")
    sys.path.insert(0, str(source))
    try:
        import torch
        from local_models import download_model
        from omegaconf import OmegaConf
        from PIL import Image
        from tsr.system import TSR
        from tsr.utils import resize_foreground

        started = monotonic()
        progress("TripoSR ağırlıkları hazırlanıyor. İlk kullanımda yaklaşık 1,7 GB indirilebilir…", stage="triposr-weights")
        config_path, weights_path = download_model("triposr")
        progress("TripoSR belleğe yükleniyor…", stage="triposr-load", weight_seconds=round(monotonic() - started))
        config = OmegaConf.load(config_path)
        OmegaConf.resolve(config)
        model = TSR(config).eval()
        model.load_state_dict(torch.load(weights_path, map_location="cpu", weights_only=True))
        model.renderer.set_chunk_size(8192)

        rgba = resize_foreground(image, 0.85)
        background = Image.new("RGBA", rgba.size, (128, 128, 128, 255))
        rgb = Image.alpha_composite(background, rgba).convert("RGB")
        geometry_start = monotonic()
        progress("TripoSR referansı işliyor…", stage="triposr-reference", geometry_started_at=geometry_start)
        with torch.inference_mode():
            scene_codes = model([rgb], device="cpu")
            progress("TripoSR renkli yüzeyi çıkarıyor…", stage="triposr-surface")
            mesh = model.extract_mesh(scene_codes, True, resolution=RESOLUTIONS[quality])[0]
        if mesh.is_empty:
            raise RuntimeError("TripoSR geçerli geometri üretmedi.")
        mesh.fix_normals()
        orient_glb(mesh, target)
        return round(monotonic() - geometry_start)
    finally:
        sys.path.remove(str(source))
