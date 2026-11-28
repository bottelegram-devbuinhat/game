#!/usr/bin/env python3
"""Multi-Key Rotating AI Image Renderer & Step Packager for Dude Chaos Wars (Steps 1..5).

Uses the official `google-genai` SDK (supporting both AI Studio `generativelanguage.googleapis.com`
and Vertex AI Express `aiplatform.googleapis.com` with `AIza...` or `AQ....` keys).

Features:
  - Reads keys from `--keys-file` (one key per line) or `GEMINI_API_KEYS` (comma/newline separated).
    NEVER commit API keys to the repository.
  - Probes each key against both `vertexai=False` (AI Studio) and `vertexai=True` (Vertex Express)
    and auto-selects the working `(vertexai, model)` pair.
  - Automatically rotates to the next key when a key hits HTTP 429 quota limits.
  - Generates missing items strictly in step order (`buoc_02` -> `buoc_03` -> `buoc_04` -> `buoc_05`),
    pipes each raw render through `process_step_renders.py`, validates with `review_images.py --strict`,
    and seals `buoc_0N.zip` (`ZIP_STORED`) as soon as all items in Step N pass.
"""

from __future__ import annotations

import argparse
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from PIL import Image

from process_step_renders import load_manifest, process_single_item, seal_step_zip

REPO_ROOT = Path(__file__).resolve().parents[2]
REVIEW_SCRIPT = Path(__file__).resolve().parent / "review_images.py"

CANDIDATE_MODELS = (
    "gemini-3.1-flash-image-preview",
    "gemini-3.1-flash-image",
    "gemini-2.5-flash-image-preview",
    "gemini-2.0-flash-preview-image-generation",
    "imagen-3.0-generate-002",
    "imagen-4.0-generate-001",
)


def aspect_ratio_for(w: int, h: int) -> str:
    if w == h:
        return "1:1"
    if w * 2 == h * 3:
        return "3:2"
    if w > h:
        return "16:9"
    return "1:1"


def load_keys(keys_file: Path | None) -> list[str]:
    raw_lines: list[str] = []
    if keys_file and keys_file.is_file():
        raw_lines.extend(keys_file.read_text(encoding="utf-8").splitlines())
    env_keys = os.environ.get("GEMINI_API_KEYS", "")
    if env_keys:
        for chunk in env_keys.replace(",", "\n").splitlines():
            raw_lines.append(chunk)
    keys: list[str] = []
    for line in raw_lines:
        k = line.strip()
        if k and not k.startswith("#") and k not in keys:
            keys.append(k)
    return keys


def probe_key(api_key: str, preferred_model: str | None = None) -> tuple[bool, bool, str, str]:
    """Returns (ok, vertexai_flag, model_name, diagnostic_message)."""
    from google import genai
    from google.genai import types

    models_to_try = (preferred_model,) if preferred_model else CANDIDATE_MODELS
    last_err = "No model probed"

    for vertex_mode in (False, True):
        client = genai.Client(vertexai=vertex_mode, api_key=api_key)
        for model in models_to_try:
            if not model:
                continue
            try:
                if model.startswith("imagen"):
                    if not vertex_mode:
                        # On AI Studio, test via predict REST or skip if unsupported
                        pass
                    res = client.models.generate_images(
                        model=model,
                        prompt="flat pure white #FFFFFF background, a simple grey cube, no text",
                        config=types.GenerateImagesConfig(number_of_images=1),
                    )
                    if res.generated_images:
                        return True, vertex_mode, model, "OK (generate_images)"
                else:
                    res = client.models.generate_content(
                        model=model,
                        contents="flat pure white #FFFFFF background, a simple grey cube, no text",
                        config=types.GenerateContentConfig(response_modalities=["IMAGE", "TEXT"]),
                    )
                    if res.candidates:
                        return True, vertex_mode, model, "OK (generate_content)"
            except Exception as exc:
                msg = str(exc)
                last_err = f"vertexai={vertex_mode} {model}: {msg[:240]}"
                # If 429 quota exceeded on this model, key IS valid but out of quota for this model
                if "429" in msg or "RESOURCE_EXHAUSTED" in msg:
                    continue
    return False, False, "", last_err


def generate_raw_image_bytes(
    api_key: str,
    vertex_mode: bool,
    model: str,
    prompt: str,
    aspect_ratio: str,
) -> bytes:
    from google import genai
    from google.genai import types

    client = genai.Client(vertexai=vertex_mode, api_key=api_key)
    if model.startswith("imagen"):
        res = client.models.generate_images(
            model=model,
            prompt=prompt,
            config=types.GenerateImagesConfig(
                number_of_images=1,
                aspect_ratio=aspect_ratio,
            ),
        )
        if not res.generated_images or not res.generated_images[0].image:
            raise RuntimeError("No image returned from generate_images")
        return res.generated_images[0].image.image_bytes

    res = client.models.generate_content(
        model=model,
        contents=prompt,
        config=types.GenerateContentConfig(
            response_modalities=["IMAGE", "TEXT"],
        ),
    )
    for cand in res.candidates or []:
        for part in (cand.content.parts if cand.content else []) or []:
            if part.inline_data and part.inline_data.data:
                return part.inline_data.data
    raise RuntimeError("No inline_data image bytes returned from generate_content")


def main() -> int:
    parser = argparse.ArgumentParser(description="Multi-key rotating AI image renderer for Steps 1..5")
    parser.add_argument("--keys-file", type=Path, help="Path to file containing API keys (1 per line)")
    parser.add_argument("--step", type=int, choices=[1, 2, 3, 4, 5], help="Specific step to render (default: all pending 2..5)")
    parser.add_argument("--model", type=str, default=None, help="Optional specific model override")
    parser.add_argument("--probe-only", action="store_true", help="Only probe which keys/models are active")
    parser.add_argument("--max-items", type=int, default=0, help="Max items to render in this run (0 = unlimited)")
    args = parser.parse_args()

    keys = load_keys(args.keys_file)
    if not keys:
        print("ERROR: No API keys provided via --keys-file or GEMINI_API_KEYS.", file=sys.stderr)
        return 1

    active_pool: list[tuple[str, bool, str]] = []
    for idx, k in enumerate(keys, 1):
        masked = f"{k[:10]}...{k[-4:]}"
        ok, vmode, model, msg = probe_key(k, preferred_model=args.model)
        status = "ACTIVE" if ok else "REJECTED"
        print(f"[Key {idx}/{len(keys)} {masked}] {status} -> {msg}")
        if ok:
            active_pool.append((k, vmode, model))

    if args.probe_only:
        print(f"Probe summary: {len(active_pool)}/{len(keys)} key(s) active.")
        return 0 if active_pool else 1

    if not active_pool:
        print("ERROR: 0 active keys passed authentication probe. Stopping.", file=sys.stderr)
        return 1

    manifest = load_manifest()
    steps = [args.step] if args.step else [2, 3, 4, 5]
    pool_idx = 0
    rendered_total = 0

    with tempfile.TemporaryDirectory(prefix="dcw_genai_raw_") as tmp:
        tmp_dir = Path(tmp)
        for step in steps:
            step_dir = REPO_ROOT / "renders" / f"buoc_{step:02d}"
            step_dir.mkdir(parents=True, exist_ok=True)
            step_items = [m for m in manifest.values() if int(m["step"]) == step]

            for meta in step_items:
                out_file = step_dir / meta["output_filename"]
                if out_file.is_file():
                    continue

                w, h = meta["expected_size"]
                ar = aspect_ratio_for(w, h)
                success = False

                while pool_idx < len(active_pool):
                    api_key, vmode, model = active_pool[pool_idx]
                    masked = f"{api_key[:10]}...{api_key[-4:]}"
                    try:
                        img_bytes = generate_raw_image_bytes(
                            api_key=api_key,
                            vertex_mode=vmode,
                            model=model,
                            prompt=meta["prompt"],
                            aspect_ratio=ar,
                        )
                        raw_path = tmp_dir / f"raw_{meta['id']}.png"
                        with Image.open(io.BytesIO(img_bytes)) as im:
                            im.save(raw_path, format="PNG")
                        process_single_item(raw_path, meta, out_dir=step_dir)
                        print(f"[OK] Step {step} #{meta['id']} -> {out_file.name} (via {masked} / {model})")
                        rendered_total += 1
                        success = True
                        break
                    except Exception as exc:
                        print(f"[ROTATE] Key {masked} failed on #{meta['id']}: {str(exc)[:180]}")
                        pool_idx += 1

                if not success:
                    print(f"All active keys exhausted at Step {step} #{meta['id']}. Rendered {rendered_total} item(s).")
                    return 2

                if args.max_items and rendered_total >= args.max_items:
                    print(f"Reached --max-items={args.max_items}. Stopping.")
                    return 0

            # Verify completed step and seal buoc_0X.zip
            rev_cmd = [sys.executable, str(REVIEW_SCRIPT), str(step_dir), "--step", str(step), "--strict"]
            rev_res = subprocess.run(rev_cmd, check=False)
            if rev_res.returncode == 0:
                zip_path = seal_step_zip(step, renders_dir=step_dir)
                print(f"[SEALED] {zip_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
