import argparse
import json
import logging
import math
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from statistics import median
from struct import error as StructError, unpack
from threading import Lock
from time import monotonic
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile

from flask import Flask, abort, jsonify, request, send_file

from engine import MODELS, QUALITY, color_mesh, generate_mesh
from local_models import (TEXT_DEFAULTS, TEXT_MODELS, TEXT_SAMPLERS, add_model_file, download_model,
                          huggingface_file, prepare_model_file, register_file, registered_checkpoints,
                          remove_text_weights, render_text, save_checkpoints, text_model_status)
from triposr_cpu import reorient_triposr
from wonder3d_cpu import MODEL as AUTOMATIC_VIEWS


ROOT = Path(__file__).resolve().parent
LIMIT = 12 * 1024 * 1024
MODEL_LIMIT = 64 * 1024 * 1024
DOWNLOADABLE = {*MODELS, *TEXT_MODELS, "triposr", AUTOMATIC_VIEWS}
STANDALONE = ["Meshtyic.command", "Meshtyic.cmd", "standalone.py", "triposr_cpu.py", "local_models.py", "triposr_isosurface.py", "triposr-LICENSE.txt"]
PACKAGE = [
    "server.py", "engine.py", "paint.py", "karsilastir.py", "requirements.txt", "README.md", "kur-mac.sh", "three-LICENSE.txt",
    "package.json", "package-lock.json", "web/viewer.js", "static/index.html",
    "static/style.css", "static/viewer.js", "static/pafta.json", "static/meshtyic.png",
    "wonder3d_cpu.py", "wonder3d_worker.py", "requirements-wonder3d.txt",
    *STANDALONE,
]
UPDATE = ["server.py", "engine.py", "paint.py", "karsilastir.py", "static/index.html", "static/style.css", "static/viewer.js", "static/pafta.json", "static/meshtyic.png", "requirements.txt", "kur-mac.sh",
          "wonder3d_cpu.py", "wonder3d_worker.py", "requirements-wonder3d.txt", *STANDALONE]
UPRIGHT_MODEL = "karakter-dik.glb"
MODEL_NAMES = ("karakter-renkli.glb", "karakter.glb", UPRIGHT_MODEL)


def create_app(preview=False, text_enabled=True):
    app = Flask(__name__, static_folder="static", static_url_path="")
    app.config["MAX_CONTENT_LENGTH"] = 3 * LIMIT + 128 * 1024
    pool = ThreadPoolExecutor(max_workers=1)
    lock = Lock()
    jobs = {}
    downloads = set()
    data = ROOT / "modeller"
    checkpoint_registry = ROOT / ".runtime" / "text-checkpoints.json"
    lora_registry = ROOT / ".runtime" / "text-loras.json"
    history_file = ROOT / ".runtime" / "meshtyic-timing.json"
    try:
        history = json.loads(history_file.read_text()) if not preview else {}
    except (OSError, ValueError):
        history = {}
    if not isinstance(history, dict):
        history = {}
    triposr_enabled = not preview and (ROOT / "TripoSR/tsr/system.py").is_file()
    wonder_enabled = not preview and (ROOT / "Wonder3D/mvdiffusion").is_dir() and (ROOT / ".runtime/wonder3d-deps/diffusers").is_dir()

    def model_label(path):
        try:
            return path.with_name("ad.txt").read_text(encoding="utf-8").strip() or path.name
        except OSError:
            return path.name

    def known_job_id(job_id):
        return not preview and len(job_id) == 32 and all(char in "0123456789abcdef" for char in job_id)

    def saved_image(job_id):
        if known_job_id(job_id):
            path = data / job_id / "imaj.png"
            if path.is_file():
                return path
        return None

    def saved_model(job_id):
        if not known_job_id(job_id):
            return None
        for name in MODEL_NAMES:
            path = data / job_id / name
            try:
                with path.open("rb") as file:
                    header = file.read(12)
                    if len(header) != 12:
                        continue
                    magic, version, length = unpack("<4sII", header)
                    if magic == b"glTF" and version == 2 and length >= 20 and length == path.stat().st_size:
                        return path
            except OSError:
                continue
        return None

    def model_entries():
        entries = []
        if not preview:
            for folder in data.glob("*"):
                path = saved_model(folder.name)
                if path:
                    entries.append({"id": folder.name, "name": model_label(path),
                                    "modified": path.stat().st_mtime})
        return sorted(entries, key=lambda entry: entry["modified"], reverse=True)

    def update(job_id, state, message, **fields):
        with lock:
            job = jobs[job_id]
            now = monotonic()
            stage_finished = state != "running" or ("stage" in fields and fields["stage"] != job.get("stage"))
            if stage_finished and "stage_started_at" in job:
                job["measurements"][job["stage"]] = now - job["stage_started_at"]
            if state == "running" and "stage" in fields and fields["stage"] != job.get("stage"):
                job.update(stage_started_at=now, completed_steps=0, total_steps=None)
            if "completed_steps" in fields:
                job["step_sampled_at"] = now
                if fields["completed_steps"] == 1:
                    job["first_step_at"] = now
            job.update(state=state, message=message, **fields)
            if state == "done" and job["measurements"]:
                model_history = history.setdefault(job["timing_key"], {})
                for stage, seconds in job["measurements"].items():
                    if not stage.endswith("-weights"):
                        model_history[stage] = (model_history.get(stage, []) + [seconds])[-5:]
                try:
                    history_file.parent.mkdir(parents=True, exist_ok=True)
                    pending = history_file.with_suffix(".tmp")
                    pending.write_text(json.dumps(history), encoding="utf-8")
                    pending.replace(history_file)
                except OSError:
                    logging.exception("Süre geçmişi kaydedilemedi")

    def run(job_id, inputs, prompt, quality, source, model, upright, text_model, checkpoint, text_options, image_only):
        filename = "imaj.png" if image_only else UPRIGHT_MODEL if upright or model == "triposr" else MODEL_NAMES[0] if source else MODEL_NAMES[1]
        target = data / job_id / filename
        def progress(message, **fields):
            update(job_id, "running", message, **fields)

        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            fields = {}
            message = "GLB hazır."
            if image_only:
                import torch

                torch.set_num_threads(4)
                image = render_text(prompt, progress, model=text_model, checkpoint=checkpoint,
                                    options=text_options, for_3d=False)
                pending = target.with_suffix(".tmp")
                image.save(pending, format="PNG")
                pending.replace(target)
                message = "İmaj hazır."
            elif upright:
                progress("TripoSR modelinin yönü düzeltiliyor…")
                reorient_triposr(source, target)
                message = "Dikleştirilmiş GLB hazır."
            elif source:
                color_mesh(source, inputs, target, progress)
                message = "Renkli GLB hazır."
            else:
                fields["geometry_seconds"] = generate_mesh(inputs, prompt, quality, target, progress,
                                                           model=model, text_model=text_model,
                                                           checkpoint=checkpoint, text_options=text_options)
        except Exception as error:
            logging.exception("3D üretim hatası")
            message = str(error) if isinstance(error, (ValueError, RuntimeError)) else "3D motoru çalışamadı. Terminaldeki hata ayrıntısını kontrol et."
            update(job_id, "error", message, finished_at=monotonic())
        else:
            update(job_id, "done", message, finished_at=monotonic(), **fields)

    def read_views():
        inputs = {}
        for view in ("front", "left", "back"):
            file = request.files.get(view)
            if file:
                inputs[view] = file.read(LIMIT + 1)
                if not inputs[view] or len(inputs[view]) > LIMIT:
                    raise ValueError("Görsel başına üst sınır 12 MB.")
        if not inputs.get("front"):
            raise ValueError("Önden görünüm ekle.")
        return inputs

    def enqueue(inputs, prompt="", quality=None, source=None, model="auto", upright=False, text_model="local-text",
                checkpoint=None, text_options=None, image_only=False):
        with lock:
            active_id = next((key for key, job in jobs.items() if job["state"] == "running"), None)
            if active_id:
                return jsonify(id=active_id)
            job_id = uuid4().hex
            engine = "text-image" if image_only else ("multiview" if len(inputs) > 1 else "standard") if model == "auto" else model
            dimensions = f"/{text_options['width']}x{text_options['height']}" if text_options else ""
            jobs[job_id] = {"state": "running", "message": "İşlem başlatılıyor…", "started_at": monotonic(),
                            "workflow": "text-image" if image_only else "text" if prompt else "image",
                            "timing_key": f"{engine}/{quality}/{text_model if prompt else 'image'}{dimensions}", "measurements": {}}
        pool.submit(run, job_id, inputs, prompt, quality, source, model, upright, text_model, checkpoint, text_options, image_only)
        return jsonify(id=job_id), 202

    @app.get("/")
    def index():
        return app.send_static_file("index.html")

    @app.get("/api/config")
    def config():
        return jsonify(preview=preview, engine=not preview, text=text_enabled and not preview,
                       triposr=triposr_enabled, wonder3d=wonder_enabled)

    @app.post("/api/weights/<model>")
    def fetch_weights(model):
        if preview:
            return jsonify(error="Ağırlık indirme yerel uygulamada çalışır."), 503
        if request.headers.get("X-Forma-Request") != "local":
            return jsonify(error="Listeden indirilebilir bir model seç."), 400
        with lock:
            kind = "lora" if model.startswith("lora-") else "checkpoint"
            registry = lora_registry if kind == "lora" else checkpoint_registry
            entry = registered_checkpoints(registry).get(model)
            if model not in DOWNLOADABLE and (not entry or "repo" not in entry):
                return jsonify(error="Listeden indirilebilir bir model seç."), 400
            if model in downloads:
                return jsonify(error="Bu modelin indirmesi devam ediyor."), 409
            downloads.add(model)
        try:
            if entry:
                prepare_model_file(entry, kind)
            else:
                download_model(model)
        except ValueError as error:
            return jsonify(error=str(error)), 400
        except Exception:
            logging.exception("Ağırlık indirme hatası")
            return jsonify(error="Model indirilemedi. Bağlantını ve boş disk alanını kontrol et."), 502
        finally:
            with lock:
                downloads.discard(model)
        return jsonify(message="Model ağırlıkları hazır.")

    @app.get("/api/text-models")
    def list_text_models():
        if preview:
            return jsonify(models=[], loras=[])
        return jsonify(text_model_status(checkpoint_registry, lora_registry))

    @app.post("/api/text-models")
    def import_checkpoint():
        if preview or request.headers.get("X-Forma-Request") != "local":
            return jsonify(error="Model ekleme yerel uygulamada çalışır."), 403
        body = request.get_json(silent=True)
        if not isinstance(body, dict) or body.get("kind", "checkpoint") not in ("checkpoint", "lora"):
            return jsonify(error="Checkpoint veya LoRA seç."), 400
        kind = body.get("kind", "checkpoint")
        registry = lora_registry if kind == "lora" else checkpoint_registry
        try:
            remote = None
            if "repo" in body or "filename" in body:
                if not isinstance(body.get("repo"), str) or not isinstance(body.get("filename"), str):
                    raise ValueError("Hugging Face depo kimliğini ve dosya yolunu gir.")
                remote = huggingface_file(body["repo"], body["filename"])
            with lock:
                model = (register_file(registry, kind, remote) if remote else
                         add_model_file(registry, kind, body.get("path")))
        except (OSError, ValueError, RuntimeError) as error:
            return jsonify(error=str(error)), 400
        return jsonify(id=model, message="LoRA listeye eklendi." if kind == "lora" else "Görsel modeli listeye eklendi."), 201

    @app.delete("/api/text-models/<model>")
    def delete_text_model(model):
        if preview or request.headers.get("X-Forma-Request") != "local":
            return jsonify(error="Silinecek metin modeli seçilemedi."), 400
        with lock:
            if model in downloads or any(job["state"] == "running" for job in jobs.values()):
                return jsonify(error="Önce çalışan işi veya indirmeyi tamamla."), 409
            try:
                if model in TEXT_MODELS:
                    remove_text_weights(model)
                else:
                    registry = lora_registry if model.startswith("lora-") else checkpoint_registry
                    models = registered_checkpoints(registry)
                    if model not in models:
                        return jsonify(error="Metin modeli bulunamadı."), 404
                    del models[model]
                    save_checkpoints(registry, models)
                    return jsonify(message="Model listeden kaldırıldı.")
            except OSError:
                logging.exception("Metin modeli silinemedi")
                return jsonify(error="Metin modeli silinemedi."), 500
        return jsonify(message="Metin ağırlıkları kaldırıldı.")

    @app.errorhandler(413)
    def too_large(_):
        if request.endpoint == "import_model":
            return jsonify(error="GLB dosyası en fazla 64 MB olabilir."), 413
        return jsonify(error="Görsel başına üst sınır 12 MB."), 413

    @app.get("/api/models")
    def list_models():
        return jsonify(models=model_entries())

    @app.post("/api/models")
    def import_model():
        if preview:
            return jsonify(error="GLB açma Mac’e kurulan sürümde çalışır."), 503
        if request.headers.get("X-Forma-Request") != "local":
            return jsonify(error="İsteği uygulamanın içinden başlat."), 403
        request.max_content_length = MODEL_LIMIT + 128 * 1024
        file = request.files.get("model")
        if not file or Path(file.filename).suffix.lower() != ".glb":
            return jsonify(error="Bir GLB dosyası seç."), 400
        content = file.read(MODEL_LIMIT + 1)
        if len(content) > MODEL_LIMIT:
            return jsonify(error="GLB dosyası en fazla 64 MB olabilir."), 413
        try:
            magic, version, length, json_length, chunk_type = unpack("<4sIII4s", content[:20])
            if (magic, version, length, chunk_type) != (b"glTF", 2, len(content), b"JSON") or json_length > length - 20:
                raise ValueError
            metadata = json.loads(content[20:20 + json_length])
            if not metadata.get("meshes"):
                raise ValueError
            for section in ("buffers", "images"):
                for asset in metadata.get(section, []):
                    uri = asset.get("uri", "")
                    if not isinstance(uri, str) or (uri and not uri.startswith("data:")):
                        return jsonify(error="Görselleri ve geometriyi içinde barındıran tek bir GLB kullan."), 400
        except (ValueError, TypeError, AttributeError, StructError):
            return jsonify(error="GLB okunamadı veya dosyada geometri yok."), 400
        job_id = uuid4().hex
        folder = data / job_id
        folder.mkdir(parents=True)
        label = "".join(char for char in file.filename.replace("\\", "/").rsplit("/", 1)[-1] if char.isprintable())
        (folder / "ad.txt").write_text(label[:180], encoding="utf-8")
        pending = folder / "model.tmp"
        pending.write_bytes(content)
        pending.replace(folder / MODEL_NAMES[1])
        return jsonify(id=job_id), 201

    @app.post("/api/jobs")
    def launch():
        if preview:
            return jsonify(error="Üretim, Mac’e kurulan sürümde çalışır."), 503
        if request.headers.get("X-Forma-Request") != "local":
            return jsonify(error="İsteği uygulamanın içinden başlat."), 403
        mode = request.form.get("mode")
        quality = request.form.get("quality")
        model = request.form.get("model", "auto")
        text_model = request.form.get("text_model", "local-text")
        prompt = ""
        inputs = {}
        if quality not in QUALITY or mode not in {"image", "text", "text-image"}:
            return jsonify(error="Geçerli bir mod ve geometri ayarı seç."), 400
        if model not in {"auto", "triposr", AUTOMATIC_VIEWS} and model not in MODELS:
            return jsonify(error="Geçerli bir yapay zekâ modeli seç."), 400
        if mode != "text-image" and model == "triposr" and not triposr_enabled:
            return jsonify(error="TripoSR kurulumu için Meshtyic başlatıcısını yeniden çalıştır."), 503
        checkpoint = None
        text_options = None
        if mode in {"text", "text-image"}:
            if not text_enabled:
                return jsonify(error="Yerel metin modeli kullanılamıyor."), 503
            prompt = request.form.get("prompt", "").strip()
            if not 0 < len(prompt) <= 800:
                return jsonify(error="1–800 karakter arası bir tarif yaz."), 400
            if text_model not in TEXT_MODELS:
                entry = registered_checkpoints(checkpoint_registry).get(text_model)
                if not entry or ("path" in entry and not Path(entry["path"]).is_file()):
                    return jsonify(error="Listeden erişilebilir bir metin modeli seç."), 400
                checkpoint = entry
            try:
                text_options = {key: type(default)(request.form.get(key, default))
                                for key, default in TEXT_DEFAULTS.items()}
                if any(not 256 <= text_options[key] <= 896 or text_options[key] % 64 for key in ("width", "height")):
                    raise ValueError
                if not (1 <= text_options["steps"] <= 75 and 1 <= text_options["guidance_scale"] <= 20
                        and 0 <= text_options["seed"] <= 4294967295):
                    raise ValueError
                if (text_options["sampler"] not in TEXT_SAMPLERS and text_options["sampler"] != "model"
                        or text_options["clip_skip"] not in (1, 2)
                        or text_options["noise"] not in ("diffusionbee", "pytorch")
                        or len(text_options["negative_prompt"]) > 800):
                    raise ValueError
                if text_options["sampler"] == "lcm" and text_options["steps"] > 50:
                    return jsonify(error="LCM sampler ile 1–50 adım seç."), 400
                lora_id = request.form.get("lora", "")
                if lora_id:
                    lora = registered_checkpoints(lora_registry).get(lora_id)
                    if not lora or ("path" in lora and not Path(lora["path"]).is_file()):
                        return jsonify(error="Listeden erişilebilir bir LoRA seç."), 400
                    lora_scale = float(request.form.get("lora_scale", "0.8"))
                    if not 0 <= lora_scale <= 2:
                        return jsonify(error="LoRA gücünü 0–2 aralığında seç."), 400
                    text_options.update(lora=lora, lora_scale=lora_scale)
            except ValueError:
                return jsonify(error="İmaj ayarlarını kontrol et. Boyutlar 256–896 arasında ve 64’ün katı olmalı."), 400
            if mode == "text-image":
                return enqueue({}, prompt, quality, text_model=text_model, checkpoint=checkpoint,
                               text_options=text_options, image_only=True)
        else:
            try:
                inputs = read_views()
            except ValueError as error:
                return jsonify(error=str(error)), 400
        if model in MODELS and MODELS[model][2] and len(inputs) < 2:
            return jsonify(error="2mv için bir ön görünüm ve en az bir ek açı yükle."), 400
        if model == AUTOMATIC_VIEWS:
            if not wonder_enabled:
                return jsonify(error="Pafta motoru kurulmamış. Güncel Meshtyic başlatıcısını aç."), 503
            if mode != "image" or len(inputs) != 1:
                return jsonify(error="Otomatik pafta için yalnızca tek bir ön görünüm yükle."), 400
        return enqueue(inputs, prompt, quality, model=model, text_model=text_model,
                       checkpoint=checkpoint, text_options=text_options)

    @app.post("/api/jobs/<job_id>/paint")
    def paint(job_id):
        if preview:
            return jsonify(error="Renklendirme Mac’e kurulan sürümde çalışır."), 503
        if request.headers.get("X-Forma-Request") != "local":
            return jsonify(error="İsteği uygulamanın içinden başlat."), 403
        source = saved_model(job_id)
        if source is None:
            return jsonify(error="Renklendirilecek model bulunamadı."), 404
        try:
            return enqueue(read_views(), source=source)
        except ValueError as error:
            return jsonify(error=str(error)), 400

    @app.post("/api/jobs/<job_id>/upright")
    def upright_model(job_id):
        if preview:
            return jsonify(error="Yön düzeltme yerel uygulamada çalışır."), 503
        if request.headers.get("X-Forma-Request") != "local":
            return jsonify(error="İsteği uygulamanın içinden başlat."), 403
        source = saved_model(job_id)
        if source is None:
            return jsonify(error="Dikleştirilecek model bulunamadı."), 404
        if source.name == UPRIGHT_MODEL:
            return jsonify(error="Model zaten düzeltilmiş yönde kaydedildi."), 400
        return enqueue({}, source=source, upright=True)

    @app.get("/api/jobs/latest")
    def latest_job():
        with lock:
            job_id = next(reversed(jobs), None)
            if job_id and jobs[job_id]["state"] != "done":
                return jsonify(id=job_id, state=jobs[job_id]["state"], workflow=jobs[job_id]["workflow"])
        if job_id and saved_image(job_id):
            return jsonify(id=job_id)
        entries = model_entries()
        if entries:
            job_id = entries[0]["id"]
        return jsonify(id=job_id)

    @app.get("/api/jobs/<job_id>")
    def job_status(job_id):
        with lock:
            item = dict(jobs.get(job_id, {}))
            samples = history.get(item.get("timing_key"), {}).get(item.get("stage"), [])
        if not item:
            path = saved_model(job_id)
            if path:
                return jsonify(state="done", message="Kayıtlı model açıldı.", name=model_label(path),
                               **job_files(job_id, path))
            if saved_image(job_id):
                return jsonify(state="done", message="Kayıtlı imaj açıldı.", image=f"/api/jobs/{job_id}/imaj.png")
            return jsonify(error="Üretim kaydı bulunamadı."), 404
        now = monotonic()
        finished = item.get("finished_at", now)
        result = {"state": item["state"], "message": item["message"],
                  "elapsed_seconds": round(finished - item["started_at"])}
        total_steps = item.get("total_steps")
        if item["state"] == "running" and total_steps:
            completed_steps = item["completed_steps"]
            result.update(completed_steps=completed_steps, total_steps=total_steps)
            if 1 <= completed_steps < total_steps:
                sampled = item["step_sampled_at"]
                if completed_steps > 1 and "first_step_at" in item:
                    average = (sampled - item["first_step_at"]) / (completed_steps - 1)
                else:
                    average = sampled - item["stage_started_at"]
                remaining = average * (total_steps - completed_steps) - (now - sampled)
                result["estimated_remaining_seconds"] = math.ceil(remaining) if remaining > 0 else None
        if item["state"] == "running" and result.get("estimated_remaining_seconds") is None and samples:
            remaining = median(samples) - (now - item["stage_started_at"])
            if remaining > 0:
                result["estimated_remaining_seconds"] = math.ceil(remaining)
        if "weight_seconds" in item:
            result["weight_seconds"] = item["weight_seconds"]
        if "view_weight_seconds" in item:
            result["view_weight_seconds"] = item["view_weight_seconds"]
        if "geometry_seconds" in item:
            result["geometry_seconds"] = item["geometry_seconds"]
        elif "geometry_started_at" in item:
            result["geometry_seconds"] = round(finished - item["geometry_started_at"])
        if item["state"] == "done":
            path = saved_model(job_id)
            if path:
                result.update(job_files(job_id, path))
            elif saved_image(job_id):
                result["image"] = f"/api/jobs/{job_id}/imaj.png"
        return jsonify(result)

    @app.delete("/api/jobs/<job_id>")
    def delete_model(job_id):
        if preview or request.headers.get("X-Forma-Request") != "local":
            return jsonify(error="Model silme yerel uygulamada çalışır."), 403
        with lock:
            if any(job["state"] == "running" for job in jobs.values()):
                return jsonify(error="Önce çalışan işi tamamla."), 409
            path = saved_model(job_id)
            if path is None or path.parent.is_symlink():
                return jsonify(error="Silinecek kayıtlı model bulunamadı."), 404
            try:
                shutil.rmtree(path.parent)
            except OSError:
                logging.exception("Kayıtlı model silinemedi")
                return jsonify(error="Kayıtlı model silinemedi."), 500
            jobs.pop(job_id, None)
        return jsonify(message="Kayıtlı model silindi.")

    def job_files(job_id, path):
        files = {"model": f"/api/jobs/{job_id}/model.glb", "filename": path.name}
        if path.with_name("pafta.png").is_file():
            files["sheet"] = f"/api/jobs/{job_id}/pafta.png"
        return files

    @app.get("/api/jobs/<job_id>/model.glb")
    def model(job_id):
        path = saved_model(job_id)
        if path is None:
            abort(404)
        return send_file(path, mimetype="model/gltf-binary", download_name=path.name)

    @app.get("/api/jobs/<job_id>/pafta.png")
    def generated_sheet(job_id):
        path = saved_model(job_id)
        if path is None or not path.with_name("pafta.png").is_file():
            abort(404)
        return send_file(path.with_name("pafta.png"), mimetype="image/png", download_name="pafta.png")

    @app.get("/api/jobs/<job_id>/imaj.png")
    def rendered_image(job_id):
        path = saved_image(job_id)
        if path is None:
            abort(404)
        return send_file(path, mimetype="image/png", download_name="imaj.png")

    def archived(files, folder, filename):
        archive = BytesIO()
        with ZipFile(archive, "w", ZIP_DEFLATED) as package:
            for path in files:
                package.write(ROOT / path, folder + path)
        archive.seek(0)
        return send_file(archive, as_attachment=True, download_name=filename, mimetype="application/zip")

    @app.get("/kurulum.zip")
    def installer():
        return archived(PACKAGE, "Meshtyic/", "Meshtyic-Mac-kaynak.zip")

    @app.get("/guncelleme.zip")
    def update_bundle():
        return archived(UPDATE, "", "Meshtyic-Guncelleme.zip")

    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Meshtyic")
    parser.add_argument("--port", type=int, default=3000)
    parser.add_argument("--preview", action="store_true", help="Arayüzü üretim kapalı şekilde sun")
    parser.add_argument("--local-text", action="store_true", help="Yerel Stable Diffusion API'yi etkinleştir")
    options = parser.parse_args()
    if not options.preview:
        upstream = ROOT / "Hunyuan3D-2"
        if not upstream.is_dir():
            parser.exit(1, "Hunyuan3D-2 bulunamadı. README.md içindeki kurulum adımlarını uygula.\n")
        sys.path.insert(0, str(upstream))
    app = create_app(preview=options.preview, text_enabled=True)
    app.run(host="0.0.0.0" if options.preview else "127.0.0.1", port=options.port)
