import argparse
import hashlib
import io
import json
import multiprocessing
import sys
from datetime import datetime
from pathlib import Path
from time import monotonic
from uuid import uuid4

from engine import QUALITY, generate_mesh


ROOT = Path(__file__).resolve().parent
VARIANTS = (("multiview-turbo", "2mv Turbo"), ("multiview", "2mv Standart"))


def crop_sheet(path):
    from PIL import Image, ImageOps

    layout = json.loads((ROOT / "static/pafta.json").read_text(encoding="utf-8"))
    with Image.open(path) as source:
        sheet = ImageOps.exif_transpose(source).convert("RGBA")
    width, height = sheet.size
    x_scale, y_scale = width / layout["width"], height / layout["height"]
    if abs(width / height - layout["width"] / layout["height"]) > 0.02:
        raise ValueError("Ön, profil ve arka görünümleri içeren orijinal 3:2 karakter paftasını seç.")
    inputs = {}
    for name, (x1, y1, x2, y2) in layout["views"].items():
        crop = sheet.transform(
            (x2 - x1, y2 - y1),
            Image.Transform.EXTENT,
            (x1 * x_scale, y1 * y_scale, x2 * x_scale, y2 * y_scale),
            resample=Image.Resampling.BICUBIC,
        )
        with io.BytesIO() as png:
            crop.save(png, format="PNG")
            inputs[name] = png.getvalue()
    return inputs


def run_variant(inputs, quality, variant, title, target, timing):
    sys.path.insert(0, str(ROOT / "Hunyuan3D-2"))
    target.parent.mkdir(parents=True)
    (target.parent / "ad.txt").write_text(title + " karşılaştırma", encoding="utf-8")
    start = monotonic()
    result = {"variant": variant, "model": title, "glb": str(target)}

    def progress(message, **fields):
        if "weight_seconds" in fields:
            result["weight_seconds"] = fields["weight_seconds"]
        print(f"{title} · {message}", flush=True)

    result["geometry_seconds"] = generate_mesh(inputs, "", quality, target, progress, model=variant)
    result["total_seconds"] = round(monotonic() - start)
    timing.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{title} · Geometri {result['geometry_seconds']} sn · GLB {target}", flush=True)


def main():
    parser = argparse.ArgumentParser(description="Bir karakter paftasıyla 2mv ve 2mv Turbo hızını karşılaştır.")
    parser.add_argument("pafta", type=Path, help="Ön, profil ve arka açıları içeren orijinal 3:2 pafta")
    parser.add_argument("--quality", choices=QUALITY, default="balanced")
    args = parser.parse_args()
    if not (ROOT / "Hunyuan3D-2").is_dir():
        parser.exit(1, "Önce Forma 3D kurulumunu tamamla.\n")
    try:
        inputs = crop_sheet(args.pafta.expanduser())
    except (OSError, ValueError) as error:
        parser.exit(1, f"Pafta açılamadı. {error}\n")

    batch = ROOT / "karsilastirmalar" / datetime.now().strftime("%Y%m%d-%H%M%S")
    batch = batch.with_name(batch.name + "-" + uuid4().hex[:6])
    batch.mkdir(parents=True)
    report = {
        "input_sha256": {view: hashlib.sha256(png).hexdigest() for view, png in inputs.items()},
        "quality": args.quality, "octree_resolution": QUALITY[args.quality][1],
        "steps": {"multiview-turbo": 5, "multiview": QUALITY[args.quality][0]},
        "results": [],
    }

    context = multiprocessing.get_context("spawn")
    for variant, title in VARIANTS:
        target = ROOT / "modeller" / uuid4().hex / "karakter.glb"
        timing = batch / f"{variant}.json"
        job = context.Process(target=run_variant, args=(inputs, args.quality, variant, title, target, timing))
        job.start()
        try:
            job.join()
        except KeyboardInterrupt:
            if job.is_alive():
                job.terminate()
                job.join()
            parser.exit(130, f"Karşılaştırma durduruldu. Tamamlanan sonuçlar: {batch}\n")
        if job.exitcode != 0:
            parser.exit(1, f"{title} tamamlanamadı (çıkış: {job.exitcode}). Tamamlanan sonuçlar: {batch}\n")
        report["results"].append(json.loads(timing.read_text(encoding="utf-8")))

    turbo, standard = report["results"]
    if turbo["geometry_seconds"] > 0:
        ratio = standard["geometry_seconds"] / turbo["geometry_seconds"]
        report["standard_over_turbo_geometry_ratio"] = round(ratio, 2)
        print(f"Geometri · Standart {standard['geometry_seconds']} sn · Turbo {turbo['geometry_seconds']} sn · Standart/Turbo {ratio:.2f}×")
    summary = batch / "sonuc.json"
    summary.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Karşılaştırma raporu: {summary}")


if __name__ == "__main__":
    main()
