import json
import logging
import os
from pathlib import Path
import subprocess
import sys
from time import monotonic


ROOT = Path(__file__).resolve().parent
MODEL = "wonder3d-turbo"
REPO = "flamehaze1115/wonder3d-v1.0"
REVISION = "d6d2efc033a06a74d3761268de7295c97e6935d2"
VIEWS = ("front", "left", "back")
STEPS = {"draft": 6, "balanced": 12, "detail": 20}


def condition_views(image, target, progress, quality):
    from PIL import Image, ImageOps

    from local_models import download_model

    source = ROOT / "Wonder3D"
    dependencies = ROOT / ".runtime/wonder3d-deps"
    if not (source / "mvdiffusion").is_dir() or not (dependencies / "diffusers").is_dir():
        raise RuntimeError("Pafta motoru kurulmamış. Güncel Meshtyic başlatıcısını aç.")
    frame_dir = target.parent / "pafta"
    frame_dir.mkdir(exist_ok=True)
    reference = target.parent / "reference.png"
    image.save(reference)

    start = monotonic()
    progress("Pafta ağırlıkları hazırlanıyor…", stage="view-weights")
    weights = download_model("wonder3d")
    progress("Pafta motoru başlatılıyor…", stage="view-start", view_weight_seconds=round(monotonic() - start))
    child_env = dict(os.environ, PYTHONPATH=str(dependencies), PYTHONUTF8="1")
    arguments = [sys.executable, str(ROOT / "wonder3d_worker.py"), str(source),
                 weights, str(reference), str(frame_dir), "--steps", str(STEPS[quality])]
    with subprocess.Popen(arguments, env=child_env, stdout=subprocess.PIPE, text=True,
                          encoding="utf-8", errors="replace") as process:
        for line in process.stdout:
            try:
                event = json.loads(line)
                message = event.pop("message")
            except (AttributeError, TypeError, ValueError, KeyError):
                logging.info("Wonder3D: %s", line.rstrip())
                continue
            progress(message, **event)
        if process.wait() != 0:
            raise RuntimeError("Pafta üretimi tamamlanamadı. Meshtyic günlüğünde Wonder3D hata ayrıntısı var.")

    montage = Image.new("RGB", (768, 256), "white")
    # Use the real front view for the mesh so the original details reach 2mv.
    front = image.crop(image.getchannel("A").getbbox())
    front = ImageOps.contain(front, (204, 204), Image.Resampling.LANCZOS)
    montage.paste(front, ((256 - front.width) // 2, (256 - front.height) // 2), front)
    views = {"front": reference.read_bytes()}
    for i, name in enumerate(VIEWS[1:], 1):
        path = frame_dir / f"{name}.png"
        with Image.open(path) as frame:
            montage.paste(frame.convert("RGB"), (i * 256, 0))
        views[name] = path.read_bytes()
    montage.save(target.parent / "pafta.png")
    return views
