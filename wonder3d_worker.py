import argparse
import json
import math
import sys
from pathlib import Path
from types import SimpleNamespace


def emit(message, **fields):
    print(json.dumps({"message": message, **fields}, ensure_ascii=False), flush=True)


def camera_tensor(torch):
    # Wonder3D order: front, front-right, right, back, left, front-left.
    angles = (0, 45, 90, 180, 270, 315)
    return torch.tensor(
        [[0, 0, math.radians(angle), *mode] for mode in ((1, 0), (0, 1)) for angle in angles],
        dtype=torch.float32,
    )


def generate(source, weights, reference, output, steps):
    sys.path.insert(0, str(source))

    import torch
    import torch.nn.functional as functional
    from PIL import Image, ImageOps
    from mvdiffusion.models import transformer_mv2d
    from mvdiffusion.pipelines.pipeline_mvdiffusion_image import MVDiffusionImagePipeline

    torch.set_num_threads(4)

    def cpu_attention(query, key, value, attn_bias=None):
        # Limit attention workspace on Intel CPUs without a fused attention kernel.
        out = torch.empty_like(query)
        for head in range(0, query.size(0), 8):
            selected = slice(head, head + 8)
            for offset in range(0, query.size(1), 192):
                chunk = slice(offset, offset + 192)
                mask = attn_bias[selected, chunk] if attn_bias is not None else None
                out[selected, chunk] = functional.scaled_dot_product_attention(
                    query[selected, chunk].unsqueeze(1), key[selected].unsqueeze(1),
                    value[selected].unsqueeze(1), attn_mask=None if mask is None else mask.unsqueeze(1),
                ).squeeze(1)
        return out

    # The upstream cross-view processors call xFormers here. Retain their view grouping
    # and replace only the attention operation inside this isolated CPU process.
    transformer_mv2d.xformers = SimpleNamespace(ops=SimpleNamespace(memory_efficient_attention=cpu_attention))
    emit("Pafta modeli belleğe yükleniyor…", stage="view-load")
    pipeline = MVDiffusionImagePipeline.from_pretrained(
        str(weights), torch_dtype=torch.float32, local_files_only=True, requires_safety_checker=False,
    )
    for module in pipeline.unet.modules():
        if isinstance(module, transformer_mv2d.CustomAttention):
            module.set_processor(transformer_mv2d.XFormersMVAttnProcessor())
        elif isinstance(module, transformer_mv2d.CustomJointAttention):
            module.set_processor(transformer_mv2d.XFormersJointAttnProcessor())
    pipeline.set_progress_bar_config(disable=True)
    pipeline.vae.enable_slicing()

    with Image.open(reference) as source_image:
        source_image = source_image.convert("RGBA")
    subject = source_image.crop(source_image.getchannel("A").getbbox())
    subject = ImageOps.contain(subject, (204, 204), Image.Resampling.LANCZOS)
    image = Image.new("RGB", (256, 256), "white")
    image.paste(subject, ((256 - subject.width) // 2, (256 - subject.height) // 2), subject)

    def on_step(step, _, __):
        if step + 1 == steps:
            emit("Pafta görselleri çözülüyor…", stage="view-decode")
        else:
            emit("Ön, profil ve arka açılar oluşturuluyor…", stage="views", completed_steps=step + 1)

    emit("Ön, profil ve arka açılar oluşturuluyor…", stage="views", total_steps=steps)
    with torch.inference_mode():
        views = pipeline(
            image, camera_embedding=camera_tensor(torch), num_inference_steps=steps,
            guidance_scale=1.0, generator=torch.Generator(device="cpu").manual_seed(12345),
            callback=on_step, callback_steps=1, output_type="latent",
        ).images
        if len(views) != 12 or views.shape[1] != 4:
            raise RuntimeError("Wonder3D beklenen görünümleri üretmedi.")
        # Wonder3D's right camera shows a left-facing profile, as Hunyuan's left slot expects.
        # Keep the normal maps and unused angles in latent space.
        selected = views[[8, 9]] / pipeline.vae.config.scaling_factor
        decoded = pipeline.vae.decode(selected, return_dict=False)[0]
        colors = pipeline.image_processor.postprocess(decoded, output_type="pil")
    for name, color in zip(("left", "back"), colors):
        color.save(output / f"{name}.png")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for argument in ("source", "weights", "reference", "output"):
        parser.add_argument(argument, type=Path)
    parser.add_argument("--steps", type=int, default=20)
    args = parser.parse_args()
    generate(args.source, args.weights, args.reference, args.output, args.steps)
