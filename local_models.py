from time import monotonic

from triposr_cpu import MODEL_REPO, REVISION


TEXT_REPO = "stable-diffusion-v1-5/stable-diffusion-v1-5"
TEXT_REVISION = "451f4fe16113bff5a5d2269ed5ad43b0592e9a14"


def download_model(model):
    from huggingface_hub import hf_hub_download, snapshot_download

    if model == "wonder3d":
        from wonder3d_cpu import REPO, REVISION

        return snapshot_download(REPO, revision=REVISION, allow_patterns=["*.json", "*.bin"], max_workers=3)
    if model == "wonder3d-turbo":
        return download_model("wonder3d"), download_model("multiview-turbo")
    if model == "local-text":
        return snapshot_download(
            TEXT_REPO, revision=TEXT_REVISION,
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


def render_text(prompt, progress):
    import torch
    from diffusers import StableDiffusionPipeline

    started = monotonic()
    progress("Yerel metin modeli hazırlanıyor. İlk kullanımda ağırlıklar indirilir…")
    path = download_model("local-text")
    progress("Metin modeli belleğe yükleniyor…", text_weight_seconds=round(monotonic() - started))
    pipeline = StableDiffusionPipeline.from_pretrained(
        path, variant="fp16", torch_dtype=torch.float32, use_safetensors=True, local_files_only=True
    )
    steps = 16
    progress("Metinden referans görseli oluşturuluyor…", stage="text-image", total_steps=steps)

    def render_progress(_, step, __, tensors):
        if step + 1 == steps:
            progress("Referans görseli hazırlanıyor…", stage="text-decode")
        else:
            progress("Metinden referans görseli oluşturuluyor…", stage="text-image", completed_steps=step + 1)
        return tensors

    result = pipeline(
        prompt + ", stylized collectible toy, entire subject in frame, front view, isolated on a plain background",
        width=384, height=384, num_inference_steps=steps, callback_on_step_end=render_progress,
        generator=torch.Generator(device="cpu").manual_seed(12345)
    )
    if result.nsfw_content_detected and result.nsfw_content_detected[0]:
        raise ValueError("Yerel görsel modeli bu referansı döndürmedi. Tarifi değiştirip yeniden dene.")
    return result.images[0]
