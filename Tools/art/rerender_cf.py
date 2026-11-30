#!/usr/bin/env python3
"""Re-render interior items via Cloudflare Workers AI FLUX.1-schnell, crop to 2:1, upscale to 2048x1024.

Usage: CF_ACCOUNT_ID=... CF_TOKEN=... python3 Tools/art/rerender_cf.py 717 718 ...
Writes renders/buoc_05/<file>.webp; run review_images.py + enhance afterwards.
"""
from __future__ import annotations

import base64
import io
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parent.parent.parent
MANIFEST = json.loads((ROOT / "production" / "IMAGE_MANIFEST_185.json").read_text(encoding="utf-8"))
ITEMS = {i["id"]: i for i in MANIFEST["items"]}
ACC, TOK = os.environ["CF_ACCOUNT_ID"], os.environ["CF_TOKEN"]
URL = f"https://api.cloudflare.com/client/v4/accounts/{ACC}/ai/run/@cf/black-forest-labs/flux-1-schnell"
STYLE = ("photorealistic AAA game environment concept, first-person eye-level wide view, interior fully visible, "
         "moody practical lighting but well exposed, sharp focus, crisp fine detail, high resolution, no people, no text, no watermark")


def prompt_for(item: dict) -> str:
    p = item["prompt"]
    p = p.split("flat studio lighting")[0]
    p = re.sub(r"3D game asset, ", "", p)
    return f"{item['title']}: {p} {STYLE}"[:2000]


def render(prompt: str) -> Image.Image:
    req = urllib.request.Request(URL, data=json.dumps({"prompt": prompt, "steps": 8}).encode(),
                                 headers={"Authorization": f"Bearer {TOK}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        data = json.loads(r.read())
    return Image.open(io.BytesIO(base64.b64decode(data["result"]["image"]))).convert("RGB")


def main() -> int:
    for iid in sys.argv[1:]:
        it = ITEMS[iid]
        try:
            im = render(prompt_for(it))
        except urllib.error.HTTPError as e:
            print(iid, "HTTP", e.code, e.read()[:200]); return 1
        w, h = im.size
        ch = w // 2
        top = (h - ch) // 2
        im = im.crop((0, top, w, top + ch)).resize((2048, 1024), Image.Resampling.LANCZOS)
        im = im.filter(ImageFilter.UnsharpMask(radius=1.6, percent=60, threshold=2))
        out = ROOT / "renders" / f"buoc_0{it['step']}" / it["output_filename"]
        im.save(out, "WEBP", lossless=True, quality=100, method=4)
        print(iid, it["title"], "->", out.name, (w, h))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
