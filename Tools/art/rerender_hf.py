#!/usr/bin/env python3
"""
Re-render items via Hugging Face ZeroGPU FLUX.1-schnell at native aspect ratio
(up to 1536x1024 / 1024x1024), upscale to exact manifest dimensions (e.g. 2048x1024 / 2048x1152 / 1024x1024),
normalize connected pure-white border #FFFFFF, and save high-fidelity WebP.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from gradio_client import Client
from PIL import Image, ImageFilter

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from process_step_renders import normalize_connected_border_white

MANIFEST = json.loads((REPO_ROOT / "production" / "IMAGE_MANIFEST_185.json").read_text(encoding="utf-8"))
ITEMS = {i["id"]: i for i in MANIFEST["items"]}

def load_hf_tokens() -> list[str]:
    env_toks = [t.strip() for t in os.environ.get("HF_TOKENS", "").split(",") if t.strip()]
    if env_toks:
        return env_toks
    import re
    ckpt = (REPO_ROOT / "CHECKPOINT_HANDOFF.md").read_text(encoding="utf-8")
    return [m.replace("|", "") for m in re.findall(r"`(hf_\|[A-Za-z0-9]+)`", ckpt)]


HF_TOKENS = load_hf_tokens()


def prompt_for(item: dict) -> str:
    raw = item["prompt"].replace("naked", "plain").replace("nude", "plain")
    if item["id"] == "336":
        raw = (
            "stylized 3D game asset of a cute domestic black cat pet standing on four paws, "
            "upright tail, pointed ears, bright green eyes, sleek dark charcoal-black fur coat, "
            "three-quarter view, flat studio lighting, no cast shadow, pure white #FFFFFF background, no text"
        )
    if item["bg_mode"] == "pure_white_border":
        return (
            "isolated single 3D game prop centered on a seamless pure white #FFFFFF studio background, "
            "wide white margin around all 4 edges, no shadow touching the border, no text, no numbers, "
            + raw
        )[:2000]
    return raw[:2000]


def gen_with_hf(prompt: str, gen_w: int, gen_h: int, seed: int = 101) -> Image.Image:
    last_err = None
    for tok in HF_TOKENS:
        try:
            os.environ["HF_TOKEN"] = tok
            client = Client("black-forest-labs/FLUX.1-schnell", token=tok)
            res = client.predict(
                prompt=prompt,
                seed=seed,
                randomize_seed=False,
                width=gen_w,
                height=gen_h,
                num_inference_steps=4,
                api_name="/infer",
            )
            img_path = res[0] if isinstance(res, (list, tuple)) else res
            return Image.open(img_path).convert("RGB")
        except Exception as exc:
            last_err = exc
            print(f"  [WARN] Token {tok[:10]}... error: {str(exc)[:120]}", flush=True)
    raise RuntimeError(f"All HF tokens failed: {last_err}")


def main() -> int:
    ids = sys.argv[1:]
    for idx, iid in enumerate(ids):
        it = ITEMS[iid]
        tw, th = int(it["width"]), int(it["height"])
        if tw == th:
            gw, gh = 1024, 1024
        elif tw > th:
            gw, gh = 1536, 768 if (tw / th) >= 1.9 else 864
        else:
            gw, gh = 768, 1536

        print(f"[{idx + 1}/{len(ids)}] Rendering {iid} {it['title']} at {gw}x{gh} -> {tw}x{th}...", flush=True)
        im = gen_with_hf(prompt_for(it), gw, gh, seed=202 + idx * 17)

        if it["bg_mode"] == "pure_white_border":
            im = normalize_connected_border_white(im, 238, 10)
            # Fit inside a padded white canvas so all 4 borders are guaranteed 100% pure white #FFFFFF
            canvas = Image.new("RGB", (tw, th), (255, 255, 255))
            inner_w, inner_h = int(tw * 0.90), int(th * 0.90)
            im_fit = im.resize((inner_w, inner_h), Image.Resampling.LANCZOS)
            im_fit = im_fit.filter(ImageFilter.UnsharpMask(radius=1.4, percent=55, threshold=2))
            im_fit = normalize_connected_border_white(im_fit, 240, 8)
            canvas.paste(im_fit, ((tw - inner_w) // 2, (th - inner_h) // 2))
            out_im = normalize_connected_border_white(canvas, 246, 6)
        else:
            out_im = im.resize((tw, th), Image.Resampling.LANCZOS)
            out_im = out_im.filter(ImageFilter.UnsharpMask(radius=1.4, percent=55, threshold=2))

        out_path = REPO_ROOT / "renders" / f"buoc_0{it['step']}" / it["output_filename"]
        out_im.save(out_path, "WEBP", lossless=False, quality=96, method=6)
        if it["bg_mode"] == "pure_white_border":
            out_im2 = normalize_connected_border_white(Image.open(out_path).convert("RGB"), 246, 6)
            out_im2.save(out_path, "WEBP", lossless=False, quality=96, method=6)
        print(f"  -> Saved {out_path.name} ({out_path.stat().st_size:,} bytes)", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
