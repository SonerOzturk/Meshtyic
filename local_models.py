import json
from pathlib import Path, PurePosixPath
from time import monotonic
from urllib.parse import unquote, urlsplit
from uuid import uuid4

from triposr_cpu import MODEL_REPO, REVISION


TEXT_MODELS = {
    "local-text": ("Stable Diffusion 1.5", "stable-diffusion-v1-5/stable-diffusion-v1-5",
                   "451f4fe16113bff5a5d2269ed5ad43b0592e9a14"),
    "dreamshaper-8": ("DreamShaper 8", "Lykon/dreamshaper-8", "a7e52b98680b1ba8ff7bce97c7f9f2e2e5337917"),
}
TEXT_DEFAULTS = {
    "width": 512, "height": 512, "steps": 25, "guidance_scale": 7.5, "seed": 12345,
    "sampler": "karras", "negative_prompt": "", "clip_skip": 1, "noise": "diffusionbee",
}
TEXT_SAMPLERS = {
    "karras": ("DPMSolverMultistepScheduler", {"use_karras_sigmas": True, "solver_order": 2,
                                               "algorithm_type": "dpmsolver++", "solver_type": "midpoint",
                                               "lower_order_final": False}),
    "ddim": ("DDIMScheduler", {}),
    "lmsd": ("LMSDiscreteScheduler", {}),
    "pndm": ("PNDMScheduler", {"skip_prk_steps": True}),
    "euler": ("EulerDiscreteScheduler", {"timestep_spacing": "linspace"}),
    "euler-a": ("EulerAncestralDiscreteScheduler", {"timestep_spacing": "linspace"}),
    "lcm": ("LCMScheduler", {}),
}


def registered_checkpoints(registry):
    try:
        value = json.loads(registry.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def save_checkpoints(registry, models):
    registry.parent.mkdir(parents=True, exist_ok=True)
    temporary = registry.with_suffix(".tmp")
    temporary.write_text(json.dumps(models, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(registry)


def add_model_file(registry, kind, value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Yerel bir .safetensors dosya yolu seç.")
    path = Path(value.strip()).expanduser().absolute()
    if path.suffix.lower() != ".safetensors" or not path.is_file():
        raise ValueError("Yerel .safetensors dosyası bulunamadı.")
    validate_safetensors(path, kind)
    return register_file(registry, kind, {"name": path.stem, "path": str(path)})


def validate_safetensors(path, kind):
    from safetensors import SafetensorError, safe_open

    encoder = "cond_stage_model.transformer.text_model.embeddings.token_embedding.weight"
    unet = "model.diffusion_model.input_blocks.0.0.weight"
    try:
        with safe_open(path, framework="pt", device="cpu") as checkpoint:
            if kind == "lora":
                keys = checkpoint.keys()
                up_projections = (".lora_up.", ".lora_B.", ".lora.up.", ".lora_linear_layer.up.")
                if any(marker in key for key in keys for marker in up_projections):
                    return
                raise ValueError("Stable Diffusion 1.5 için bir LoRA .safetensors dosyası seç.")
            if checkpoint.get_slice(encoder).get_shape()[-1] != 768 or checkpoint.get_slice(unet).get_shape()[1] != 4:
                raise ValueError("SD 1.5 tam model dosyası gerekiyor.")
            checkpoint.get_slice("first_stage_model.encoder.conv_in.weight")
    except (SafetensorError, KeyError, IndexError) as error:
        label = "LoRA" if kind == "lora" else "tam checkpoint"
        raise ValueError(f"Okunabilir bir SD 1.5 {label} .safetensors dosyası seç.") from error


def huggingface_file(repo, filename):
    from huggingface_hub import HfApi
    from huggingface_hub.utils import HfHubHTTPError, validate_repo_id

    repo = repo.strip()
    filename = filename.strip()
    revision = None
    if repo.startswith("https://"):
        url = urlsplit(repo)
        if url.netloc != "huggingface.co":
            raise ValueError("Bir huggingface.co depo veya dosya bağlantısı gir.")
        segments = [unquote(part) for part in url.path.strip("/").split("/")]
        if len(segments) >= 5 and segments[2] in ("blob", "resolve"):
            revision = segments[3]
            filename = "/".join(segments[4:])
        elif len(segments) != 2:
            raise ValueError("Hugging Face model deposunu veya .safetensors dosya bağlantısını gir.")
        repo = "/".join(segments[:2])
    parts = filename.split("/")
    if (repo.count("/") != 1 or any(part in ("", ".", "..") for part in parts)
            or "\\" in filename or not filename.lower().endswith(".safetensors")):
        raise ValueError("Hugging Face depo kimliğini (sahip/depo) ve .safetensors dosya yolunu gir.")
    validate_repo_id(repo)
    try:
        info = HfApi().model_info(repo, revision=revision, timeout=15)
    except (OSError, HfHubHTTPError) as error:
        raise ValueError("Hugging Face deposuna erişilemedi. Depo kimliğini ve erişimini kontrol et.") from error
    if not info.sha or filename not in {item.rfilename for item in info.siblings or ()}:
        raise ValueError("Belirtilen .safetensors dosyası Hugging Face deposunda bulunamadı.")
    return {"name": f"{PurePosixPath(filename).stem} · {repo}", "repo": repo, "filename": filename,
            "revision": info.sha}


def register_file(registry, kind, entry):
    models = registered_checkpoints(registry)
    for key, existing in models.items():
        if entry == existing:
            return key
    key = f"{kind}-" + uuid4().hex
    models[key] = entry
    save_checkpoints(registry, models)
    return key


def cached_model_file(entry):
    from huggingface_hub import try_to_load_from_cache

    if "path" in entry:
        path = Path(entry["path"])
        return str(path) if path.is_file() else None
    cached = try_to_load_from_cache(entry["repo"], entry["filename"], revision=entry["revision"])
    return cached if isinstance(cached, str) else None


def prepare_model_file(entry, kind):
    from huggingface_hub import hf_hub_download

    path = cached_model_file(entry)
    if path is None:
        if "path" in entry:
            raise ValueError("Yerel .safetensors dosyası bulunamadı.")
        path = hf_hub_download(entry["repo"], entry["filename"], revision=entry["revision"])
    validate_safetensors(path, kind)
    return path


def text_model_status(registry, lora_registry):
    from huggingface_hub import try_to_load_from_cache
    from huggingface_hub.constants import HF_HUB_CACHE

    files = ("model_index.json", "unet/diffusion_pytorch_model.fp16.safetensors",
             "text_encoder/model.fp16.safetensors", "vae/diffusion_pytorch_model.fp16.safetensors")

    def registered(path, kind):
        models = []
        for key, entry in registered_checkpoints(path).items():
            cached = cached_model_file(entry)
            model = {**entry, "id": key, "custom": True, "ready": cached is not None}
            if cached and "repo" in entry:
                try:
                    validate_safetensors(cached, kind)
                except (OSError, ValueError) as error:
                    model.update(ready=False, format_error=str(error))
            models.append(model)
        return models

    return {
        "cache": HF_HUB_CACHE,
        "models": [
            {"id": key, "name": title, "repo": repo, "ready": all(
                isinstance(try_to_load_from_cache(repo, name, revision=revision), str) for name in files
            )}
            for key, (title, repo, revision) in TEXT_MODELS.items()
        ] + registered(registry, "checkpoint"),
        "loras": registered(lora_registry, "lora"),
    }


def remove_text_weights(model):
    from huggingface_hub import scan_cache_dir
    from huggingface_hub.constants import HF_HUB_CACHE

    _, repo, revision = TEXT_MODELS[model]
    if not Path(HF_HUB_CACHE).is_dir():
        return
    cache = scan_cache_dir(HF_HUB_CACHE)
    if any(entry.repo_id == repo and any(ref.commit_hash == revision for ref in entry.revisions) for entry in cache.repos):
        cache.delete_revisions(revision).execute()


def download_model(model):
    from huggingface_hub import hf_hub_download, snapshot_download

    if model == "wonder3d":
        from wonder3d_cpu import REPO, REVISION

        return snapshot_download(REPO, revision=REVISION, allow_patterns=["*.json", "*.bin"], max_workers=3)
    if model == "wonder3d-turbo":
        return download_model("wonder3d"), download_model("multiview-turbo")
    if model in TEXT_MODELS:
        _, repo, revision = TEXT_MODELS[model]
        return snapshot_download(
            repo, revision=revision,
            allow_patterns=["*.json", "*.txt", "*/*.fp16.safetensors"],
            max_workers=2,
        )
    if model == "triposr":
        return tuple(hf_hub_download(MODEL_REPO, filename, revision=REVISION)
                     for filename in ("config.yaml", "model.ckpt"))

    from engine import MODELS

    repo, folder, _, _ = MODELS[model]
    return tuple(hf_hub_download(repo, filename, subfolder=folder)
                 for filename in ("config.yaml", "model.fp16.safetensors"))


def render_text(prompt, progress, model="local-text", checkpoint=None, options=None, for_3d=True):
    import diffusers
    import numpy as np
    import torch
    from diffusers import StableDiffusionPipeline
    from huggingface_hub import snapshot_download

    settings = {**TEXT_DEFAULTS, **(options or {})}
    started = monotonic()
    progress("Yerel metin modeli hazırlanıyor. İlk kullanımda ağırlıklar indirilir…", stage="text-weights")
    if checkpoint:
        if isinstance(checkpoint, dict):
            checkpoint = prepare_model_file(checkpoint, "checkpoint")
        _, repo, revision = TEXT_MODELS["local-text"]
        path = snapshot_download(repo, revision=revision, allow_patterns=["*.json", "*.txt"], max_workers=2)
    else:
        path = download_model(model)
    lora = settings.get("lora")
    if lora:
        lora = Path(prepare_model_file(lora, "lora"))
    progress("Metin modeli belleğe yükleniyor…", stage="text-load", text_weight_seconds=round(monotonic() - started))
    if checkpoint:
        pipeline = StableDiffusionPipeline.from_single_file(
            checkpoint, config=path, torch_dtype=torch.float32,
            safety_checker=None, feature_extractor=None, requires_safety_checker=False, local_files_only=True,
        )
    else:
        pipeline = StableDiffusionPipeline.from_pretrained(
            path, variant="fp16", torch_dtype=torch.float32, use_safetensors=True, local_files_only=True,
        )
    if lora:
        try:
            pipeline.load_lora_weights(str(lora.parent), weight_name=lora.name, use_safetensors=True,
                                       local_files_only=True, adapter_name="meshtyic")
            pipeline.set_adapters("meshtyic", adapter_weights=settings["lora_scale"])
        except (ValueError, RuntimeError, KeyError) as error:
            raise ValueError("LoRA seçili SD 1.5 modeliyle yüklenemedi. Uyumlu bir LoRA seç.") from error
    if settings["sampler"] != "model":
        scheduler_name, overrides = TEXT_SAMPLERS[settings["sampler"]]
        scheduler = getattr(diffusers, scheduler_name)
        pipeline.scheduler = scheduler.from_config(pipeline.scheduler.config, **overrides)

    latents = None
    if settings["noise"] == "diffusionbee":
        scale = pipeline.vae_scale_factor
        shape = (1, settings["height"] // scale, settings["width"] // scale, pipeline.unet.config.in_channels)
        noise = np.random.RandomState(settings["seed"]).standard_normal(shape).astype(np.float32)
        latents = torch.from_numpy(noise).permute(0, 3, 1, 2).contiguous()
    steps = settings["steps"]
    progress("Metinden referans görseli oluşturuluyor…", stage="text-image", total_steps=steps)

    def render_progress(pipe, step, _timestep, tensors):
        if step + 1 == pipe.num_timesteps:
            progress("Referans görseli hazırlanıyor…", stage="text-decode")
        else:
            progress("Metinden referans görseli oluşturuluyor…", stage="text-image",
                     completed_steps=step + 1, total_steps=pipe.num_timesteps)
        return tensors

    description = prompt + ", stylized collectible toy, entire subject in frame, front view, isolated on a plain background" if for_3d else prompt
    result = pipeline(
        description, width=settings["width"], height=settings["height"], num_inference_steps=steps,
        negative_prompt=settings["negative_prompt"] or None, clip_skip=settings["clip_skip"] - 1 or None,
        guidance_scale=settings["guidance_scale"], callback_on_step_end=render_progress,
        latents=latents,
        generator=torch.Generator(device="cpu").manual_seed(settings["seed"]),
    )
    if result.nsfw_content_detected and result.nsfw_content_detected[0]:
        raise ValueError("Yerel görsel modeli bu referansı döndürmedi. Tarifi değiştirip yeniden dene.")
    return result.images[0]
