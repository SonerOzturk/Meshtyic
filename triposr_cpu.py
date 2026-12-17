from pathlib import Path
import sys
from time import monotonic


ROOT = Path(__file__).resolve().parent
MODEL_REPO = "stabilityai/TripoSR"
REVISION = "5b521936b01fbe1890f6f9baed0254ab6351c04a"
RESOLUTIONS = {"draft": 80, "balanced": 112, "detail": 160}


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
        progress("TripoSR ağırlıkları hazırlanıyor. İlk kullanımda yaklaşık 1,7 GB indirilebilir…")
        config_path, weights_path = download_model("triposr")
        progress("TripoSR belleğe yükleniyor…", weight_seconds=round(monotonic() - started))
        config = OmegaConf.load(config_path)
        OmegaConf.resolve(config)
        model = TSR(config).eval()
        model.load_state_dict(torch.load(weights_path, map_location="cpu", weights_only=True))
        model.renderer.set_chunk_size(8192)

        rgba = resize_foreground(image, 0.85)
        background = Image.new("RGBA", rgba.size, (128, 128, 128, 255))
        rgb = Image.alpha_composite(background, rgba).convert("RGB")
        geometry_start = monotonic()
        progress("TripoSR referansı işliyor…", geometry_started_at=geometry_start)
        with torch.inference_mode():
            scene_codes = model([rgb], device="cpu")
            progress("TripoSR renkli yüzeyi çıkarıyor…")
            mesh = model.extract_mesh(scene_codes, True, resolution=RESOLUTIONS[quality])[0]
        if mesh.is_empty:
            raise RuntimeError("TripoSR geçerli geometri üretmedi.")
        mesh.fix_normals()
        pending = target.with_suffix(".tmp")
        mesh.export(pending, file_type="glb")
        pending.replace(target)
        return round(monotonic() - geometry_start)
    finally:
        sys.path.remove(str(source))
