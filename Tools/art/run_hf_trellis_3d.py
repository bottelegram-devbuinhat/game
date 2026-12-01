#!/usr/bin/env python3
"""
Free Neural Image-to-3D (.glb with baked texture) generator via Hugging Face ZeroGPU
Spaces (`trellis-community/TRELLIS` and `VAST-AI/TripoSG`).

Rotates automatically across HF tokens loaded from `HF_TOKENS` or `CHECKPOINT_HANDOFF.md`,
converts pure-white border `.webp` renders to clean RGBA transparent PNGs, extracts `.glb`
meshes (`mesh_simplify=0.95, texture_size=1024`), and writes deterministic Unity `.meta` files.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import tempfile
from collections import deque
from pathlib import Path

from gradio_client import Client, handle_file
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
MANIFEST_3D_PATH = REPO_ROOT / "production" / "3D_AND_ANIMATION_MANIFEST.json"


def deterministic_guid(rel_posix: str) -> str:
    return hashlib.md5(f"DudeChaosUnity:{rel_posix}".encode("utf-8")).hexdigest()


def write_asset_meta(asset_path: Path) -> None:
    rel_posix = asset_path.relative_to(REPO_ROOT).as_posix()
    guid = deterministic_guid(rel_posix)
    meta_path = Path(f"{asset_path}.meta")
    meta_content = (
        "fileFormatVersion: 2\n"
        f"guid: {guid}\n"
        "DefaultImporter:\n"
        "  externalObjects: {}\n"
        "  userData: \n"
        "  assetBundleName: \n"
        "  assetBundleVariant: \n"
    )
    meta_path.write_text(meta_content, encoding="utf-8")


def load_hf_tokens() -> list[str]:
    env_toks = [t.strip() for t in os.environ.get("HF_TOKENS", "").split(",") if t.strip()]
    if env_toks:
        return env_toks
    ckpt = (REPO_ROOT / "CHECKPOINT_HANDOFF.md").read_text(encoding="utf-8")
    return [m.replace("\\", "").replace("|", "") for m in re.findall(r"`(hf_\\?\|[A-Za-z0-9]+)`", ckpt)]


def save_transparent_png(webp_path: Path, out_png: Path, max_side: int = 1024) -> None:
    im = Image.open(webp_path).convert("RGBA")
    w, h = im.size
    if max(w, h) > max_side:
        scale = max_side / float(max(w, h))
        im = im.resize((int(round(w * scale)), int(round(h * scale))), Image.Resampling.LANCZOS)
        w, h = im.size

    px = im.load()
    visited = bytearray(w * h)
    q: deque[tuple[int, int]] = deque()

    def is_bg_white(r: int, g: int, b: int) -> bool:
        return r >= 242 and g >= 242 and b >= 242 and (max(r, g, b) - min(r, g, b)) <= 14

    for x in range(w):
        for y in (0, h - 1):
            r, g, b, _ = px[x, y]
            if is_bg_white(r, g, b) and not visited[y * w + x]:
                visited[y * w + x] = 1
                q.append((x, y))
    for y in range(h):
        for x in (0, w - 1):
            r, g, b, _ = px[x, y]
            if is_bg_white(r, g, b) and not visited[y * w + x]:
                visited[y * w + x] = 1
                q.append((x, y))

    while q:
        cx, cy = q.popleft()
        r, g, b, _ = px[cx, cy]
        px[cx, cy] = (r, g, b, 0)
        for nx, ny in ((cx - 1, cy), (cx + 1, cy), (cx, cy - 1), (cx, cy + 1)):
            if 0 <= nx < w and 0 <= ny < h:
                nidx = ny * w + nx
                if not visited[nidx]:
                    nr, ng, nb, _ = px[nx, ny]
                    if is_bg_white(nr, ng, nb):
                        visited[nidx] = 1
                        q.append((nx, ny))

    im.save(out_png, format="PNG")


def generate_glb_via_hf(png_path: Path, tokens: list[str], start_tok_idx: int = 0) -> tuple[Path, int]:
    """Tries `trellis-community/TRELLIS` first across tokens, then falls back to `VAST-AI/TripoSG`."""
    n = len(tokens)
    last_err: Exception | None = None

    for offset in range(n):
        t_idx = (start_tok_idx + offset) % n
        tok = tokens[t_idx]
        os.environ["HF_TOKEN"] = tok
        try:
            client = Client("trellis-community/TRELLIS", token=tok)
            client.predict(api_name="/start_session")
            prep = client.predict(image=handle_file(str(png_path)), api_name="/preprocess_image")
            prep_path = prep["path"] if isinstance(prep, dict) else prep
            res = client.predict(
                image=handle_file(str(prep_path)),
                multiimages=[],
                seed=42,
                ss_guidance_strength=7.5,
                ss_sampling_steps=12,
                slat_guidance_strength=3.0,
                slat_sampling_steps=12,
                multiimage_algo="stochastic",
                mesh_simplify=0.95,
                texture_size=1024,
                api_name="/generate_and_extract_glb",
            )
            # res is (generated_3d_asset, extracted_glbgaussian, download_glb)
            glb_file = res[2] if isinstance(res, (list, tuple)) and len(res) >= 3 else res[1]
            if isinstance(glb_file, dict):
                glb_file = glb_file.get("path") or glb_file.get("value")
            p = Path(str(glb_file))
            if p.is_file() and p.stat().st_size > 1024:
                return p, t_idx
        except Exception as exc:
            last_err = exc
            print(f"  [WARN TRELLIS token #{t_idx + 1}] {str(exc)[:140]}", flush=True)

    # Fallback to VAST-AI/TripoSG
    for offset in range(n):
        t_idx = (start_tok_idx + offset) % n
        tok = tokens[t_idx]
        os.environ["HF_TOKEN"] = tok
        try:
            client = Client("VAST-AI/TripoSG", token=tok)
            client.predict(api_name="/start_session")
            seg = client.predict(image=handle_file(str(png_path)), api_name="/run_segmentation")
            seg_path = seg["path"] if isinstance(seg, dict) else seg
            mesh_glb = client.predict(
                image=handle_file(str(seg_path)),
                seed=42,
                num_inference_steps=30,
                guidance_scale=7.0,
                simplify=True,
                target_face_num=35000,
                api_name="/image_to_3d",
            )
            mesh_p = mesh_glb["path"] if isinstance(mesh_glb, dict) else mesh_glb
            tex_glb = client.predict(
                image=handle_file(str(seg_path)),
                mesh_path=handle_file(str(mesh_p)),
                seed=42,
                api_name="/run_texture",
            )
            tex_p = Path(str(tex_glb["path"] if isinstance(tex_glb, dict) else tex_glb))
            if tex_p.is_file() and tex_p.stat().st_size > 1024:
                return tex_p, t_idx
        except Exception as exc:
            last_err = exc
            print(f"  [WARN TripoSG token #{t_idx + 1}] {str(exc)[:140]}", flush=True)

    # Fallback 1b: stabilityai/stable-fast-3d (ultra-fast ~10s PBR .glb with UV texture & normals)
    for cand_tok in list(tokens) + [None]:
        try:
            if cand_tok:
                os.environ["HF_TOKEN"] = cand_tok
            else:
                os.environ.pop("HF_TOKEN", None)
            client = Client("stabilityai/stable-fast-3d", token=cand_tok)
            res = client.predict(
                input_image=handle_file(str(png_path)),
                foreground_ratio=0.88,
                remesh_option="Triangle",
                vertex_count=15000,
                texture_size=1024,
                api_name="/run_button",
            )
            glb_f = res[1] if isinstance(res, (list, tuple)) and len(res) >= 2 else res
            if isinstance(glb_f, dict):
                glb_f = glb_f.get("path") or glb_f.get("value")
            p = Path(str(glb_f))
            if p.is_file() and p.stat().st_size > 1024:
                return p, start_tok_idx
        except Exception as exc:
            last_err = exc
            print(f"  [WARN StableFast3D ({'token' if cand_tok else 'guest'})] {str(exc)[:140]}", flush=True)

    # Fallback 2: tencent/Hunyuan3D-2.1 (/generation_all) across tokens + guest
    for cand_tok in list(tokens) + [None]:
        try:
            if cand_tok:
                os.environ["HF_TOKEN"] = cand_tok
            else:
                os.environ.pop("HF_TOKEN", None)
            client = Client("tencent/Hunyuan3D-2.1", token=cand_tok)
            res = client.predict(
                image=handle_file(str(png_path)),
                mv_image_front=None,
                mv_image_back=None,
                mv_image_left=None,
                mv_image_right=None,
                steps=20,
                guidance_scale=5.0,
                seed=42,
                octree_resolution=256,
                check_box_rembg=False,
                num_chunks=8000,
                randomize_seed=False,
                api_name="/generation_all",
            )
            # res[1] is textured glb, res[0] is white mesh glb
            for idx_out in (1, 0):
                cand_f = res[idx_out]
                if isinstance(cand_f, dict):
                    cand_f = cand_f.get("path") or cand_f.get("value")
                if cand_f and Path(str(cand_f)).is_file() and Path(str(cand_f)).stat().st_size > 1024:
                    return Path(str(cand_f)), start_tok_idx
        except Exception as exc:
            last_err = exc
            print(f"  [WARN Hunyuan3D-2.1 ({'token' if cand_tok else 'guest'})] {str(exc)[:140]}", flush=True)

    # Fallback 3: Guest (unauthenticated IP) on trellis-community/TRELLIS
    try:
        os.environ.pop("HF_TOKEN", None)
        client = Client("trellis-community/TRELLIS")
        client.predict(api_name="/start_session")
        prep = client.predict(image=handle_file(str(png_path)), api_name="/preprocess_image")
        prep_path = prep["path"] if isinstance(prep, dict) else prep
        res = client.predict(
            image=handle_file(str(prep_path)),
            multiimages=[],
            seed=42,
            ss_guidance_strength=7.5,
            ss_sampling_steps=12,
            slat_guidance_strength=3.0,
            slat_sampling_steps=12,
            multiimage_algo="stochastic",
            mesh_simplify=0.95,
            texture_size=1024,
            api_name="/generate_and_extract_glb",
        )
        glb_file = res[2] if isinstance(res, (list, tuple)) and len(res) >= 3 else res[1]
        if isinstance(glb_file, dict):
            glb_file = glb_file.get("path") or glb_file.get("value")
        p = Path(str(glb_file))
        if p.is_file() and p.stat().st_size > 1024:
            return p, start_tok_idx
    except Exception as exc:
        last_err = exc
        print(f"  [WARN TRELLIS guest] {str(exc)[:140]}", flush=True)

    raise RuntimeError(f"All HF 3D backends exhausted: {last_err}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate neural textured .glb models via HF ZeroGPU TRELLIS / TripoSG")
    parser.add_argument("--min-rank", type=int, default=10, help="Start rank in trellis2_hero_20_queue (1-based)")
    parser.add_argument("--max-rank", type=int, default=20, help="End rank in trellis2_hero_20_queue (1-based)")
    args = parser.parse_args()

    tokens = load_hf_tokens()
    if not tokens:
        print("ERROR: No HF tokens found.")
        return 1

    manifest = json.loads(MANIFEST_3D_PATH.read_text(encoding="utf-8"))
    queue = [q for q in manifest.get("trellis2_hero_20_queue", []) if args.min_rank <= int(q["rank"]) <= args.max_rank]
    items_by_id = {int(it["id"]): it for it in manifest.get("items_185_3d_specs", [])}

    tok_idx = 0
    done = 0
    with tempfile.TemporaryDirectory() as tmpdir:
        for entry in queue:
            target_rel = entry["target_glb"]
            target_path = REPO_ROOT / target_rel
            target_path.parent.mkdir(parents=True, exist_ok=True)
            if target_path.is_file() and target_path.stat().st_size > 1024:
                print(f"[SKIP] {target_rel} already exists ({target_path.stat().st_size:,} bytes)", flush=True)
                write_asset_meta(target_path)
                continue

            iid = int(entry["id"])
            spec = items_by_id.get(iid)
            if not spec:
                continue
            src_webp = REPO_ROOT / spec["source_webp"]
            if not src_webp.is_file():
                print(f"[WARN] Missing source webp: {src_webp}", flush=True)
                continue

            png_tmp = Path(tmpdir) / f"{iid:03d}.png"
            save_transparent_png(src_webp, png_tmp)
            print(f"[HF-3D Rank {entry['rank']}] Generating {target_rel} from {src_webp.name}...", flush=True)
            glb_tmp, tok_idx = generate_glb_via_hf(png_tmp, tokens, start_tok_idx=tok_idx)
            shutil.copyfile(glb_tmp, target_path)
            write_asset_meta(target_path)
            done += 1
            print(f"  -> Saved {target_rel} ({target_path.stat().st_size:,} bytes)", flush=True)
            tok_idx = (tok_idx + 1) % len(tokens)

    print(f"[Done] Generated {done} neural 3D .glb models via HF ZeroGPU.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
