#!/usr/bin/env python3
"""
Neural Image-to-3D (.glb with PBR materials) generator using 3D AI Studio's TRELLIS.2 API.

Endpoint:
  - Submit: POST https://api.3daistudio.com/v1/3d-models/trellis2/generate/ (10 credits / model)
  - Poll:   GET  https://api.3daistudio.com/v1/generation-request/<task_id>/status/
  - Wallet: GET  https://api.3daistudio.com/account/user/wallet/

Features:
  - Automatically converts pure-white border-connected background of reference .webp renders
    to clean RGBA transparent PNG (required by TRELLIS.2 for clean 3D silhouette extraction).
  - Respects the 3 requests/minute rate limit and supports --resume and --limit.
  - Writes deterministic Unity .meta files alongside every downloaded .glb in
    Assets/Models/AI_Hero_Trellis2/.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import os
import time
import urllib.error
import urllib.request
from collections import deque
from pathlib import Path
from typing import Any

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
MANIFEST_3D_PATH = REPO_ROOT / "production" / "3D_AND_ANIMATION_MANIFEST.json"
OUT_DIR = REPO_ROOT / "Assets" / "Models" / "AI_Hero_Trellis2"
API_BASE = "https://api.3daistudio.com"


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


def webp_to_transparent_png_data_uri(webp_path: Path, max_side: int = 1024) -> str:
    """Loads a pure-white background .webp render, flood-fills border-connected white
    pixels to alpha=0 (transparent), crops/pads cleanly, and returns a data:image/png;base64 URI."""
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
            if is_bg_white(r, g, b):
                idx = y * w + x
                if not visited[idx]:
                    visited[idx] = 1
                    q.append((x, y))
    for y in range(h):
        for x in (0, w - 1):
            r, g, b, _ = px[x, y]
            if is_bg_white(r, g, b):
                idx = y * w + x
                if not visited[idx]:
                    visited[idx] = 1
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

    buf = io.BytesIO()
    im.save(buf, format="PNG", optimize=True)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/png;base64,{b64}"


def api_request(url: str, api_key: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Accept": "application/json",
        "User-Agent": "DudeChaosWars-3DPipeline/1.0",
    }
    data = None
    method = "GET"
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode("utf-8")
        method = "POST"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))


def download_binary(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "DudeChaosWars-3DPipeline/1.0"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        return resp.read()


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate neural 3D .glb assets via 3D AI Studio TRELLIS.2")
    parser.add_argument("--api-key", default=os.environ.get("THREED_AI_STUDIO_KEY", ""), help="3D AI Studio API key")
    parser.add_argument("--limit", type=int, default=20, help="Max models to generate in this run")
    parser.add_argument("--poll-timeout", type=int, default=240, help="Max seconds to wait per 3D model")
    args = parser.parse_args()

    api_key = args.api_key.strip()
    if not api_key:
        print("ERROR: Provide --api-key or set THREED_AI_STUDIO_KEY environment variable.")
        return 1

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    manifest = json.loads(MANIFEST_3D_PATH.read_text(encoding="utf-8"))
    queue = manifest.get("trellis2_hero_20_queue", [])
    items_by_id = {int(it["id"]): it for it in manifest.get("items_185_3d_specs", [])}

    wallet = api_request(f"{API_BASE}/account/user/wallet/", api_key)
    print(f"[Wallet] Balance: {wallet.get('balance')} credits | Rate limit: {wallet.get('rate_limit')}/min")

    generated_count = 0
    pending: list[tuple[dict[str, Any], Path, Path]] = []
    for entry in queue:
        if len(pending) >= args.limit:
            break
        iid = int(entry["id"])
        target_rel = entry["target_glb"]
        target_path = REPO_ROOT / target_rel
        if target_path.is_file() and target_path.stat().st_size > 1024:
            print(f"[SKIP] {target_rel} already exists ({target_path.stat().st_size:,} bytes)", flush=True)
            write_asset_meta(target_path)
            continue
        spec = items_by_id.get(iid)
        if not spec:
            continue
        src_webp = REPO_ROOT / spec["source_webp"]
        if not src_webp.is_file():
            print(f"[WARN] Missing source webp: {src_webp}", flush=True)
            continue
        pending.append((entry, src_webp, target_path))

    # Process one job at a time (each ~90s job naturally clears the 60s POST rate-limit window)
    for entry, src_webp, target_path in pending:
        target_rel = entry["target_glb"]
        print(f"[SUBMIT] Converting {src_webp.name} -> RGBA PNG & submitting to TRELLIS.2...", flush=True)
        data_uri = webp_to_transparent_png_data_uri(src_webp)
        task_id = None
        for attempt in range(3):
            try:
                submit_resp = api_request(
                    f"{API_BASE}/v1/3d-models/trellis2/generate/",
                    api_key,
                    payload={"image": data_uri},
                )
                task_id = submit_resp.get("task_id") or submit_resp.get("id")
                print(f"  -> Submitted {target_rel}: task_id={task_id}", flush=True)
                break
            except urllib.error.HTTPError as exc:
                err_body = exc.read().decode("utf-8", errors="replace")
                print(f"[HTTP ERROR {exc.code}] {err_body}", flush=True)
                if exc.code == 429 and attempt < 2:
                    print("  -> Waiting 60s for rate-limit window...", flush=True)
                    time.sleep(60)
                else:
                    break

        if not task_id:
            continue

        start_t = time.time()
        while time.time() - start_t < args.poll_timeout:
            time.sleep(8)
            status_resp = api_request(f"{API_BASE}/v1/generation-request/{task_id}/status/", api_key)
            st = str(status_resp.get("status", "")).upper()
            prog = status_resp.get("progress", "")
            print(f"  -> Poll {Path(target_rel).name} ({str(task_id)[:8]}): status={st} progress={prog}", flush=True)
            if st in ("FINISHED", "SUCCEEDED", "COMPLETED", "SUCCESS"):
                glb_url = None
                results = status_resp.get("results") or []
                if results and isinstance(results[0], dict):
                    glb_url = results[0].get("asset") or results[0].get("asset_url") or results[0].get("url")
                if not glb_url:
                    glb_url = status_resp.get("asset") or status_resp.get("asset_url")
                if glb_url:
                    print(f"  -> Downloading {target_rel}...", flush=True)
                    glb_bytes = download_binary(glb_url)
                    target_path.write_bytes(glb_bytes)
                    write_asset_meta(target_path)
                    generated_count += 1
                    print(f"  -> Saved {target_rel} ({len(glb_bytes):,} bytes)", flush=True)
                break
            if st in ("FAILED", "ERROR", "CANCELLED"):
                print(f"  -> Task {task_id} failed: {status_resp}", flush=True)
                break

    wallet_after = api_request(f"{API_BASE}/account/user/wallet/", api_key)
    print(f"[Done] Generated {generated_count} neural TRELLIS.2 .glb models in this run. Remaining credits: {wallet_after.get('balance')}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
