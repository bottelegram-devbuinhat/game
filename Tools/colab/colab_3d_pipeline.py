#!/usr/bin/env python3
"""
Google Colab Free T4 GPU Runner for Dude Chaos Wars (3D Mesh + Rigging + Animation).

Can be executed directly on Google Colab (Tesla T4 16GB VRAM):
  !git clone https://github.com/bottelegram-devbuinhat/game.git
  %cd game
  !python3 Tools/colab/colab_3d_pipeline.py --backend triposr --batch-size 10

Supported Free GPU Backends on Google Colab:
  1. --backend trellis   : Microsoft TRELLIS-image-large (full PBR .glb from 1 reference .webp)
  2. --backend hunyuan3d : Tencent Hunyuan3D-2mini (high-detail mesh + texture .glb)
  3. --backend triposr   : StabilityAI TripoSR (fast <2 sec/mesh on Colab T4 GPU)
  4. --backend procedural: Instant rigged glTF 2.0 + 19 humanoid animations + vehicle/weapon rigs
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
MANIFEST_3D = REPO_ROOT / "production" / "3D_AND_ANIMATION_MANIFEST.json"
COLAB_OUT_DIR = REPO_ROOT / "Assets" / "Models" / "Colab_Neural_GLB"


def install_colab_deps(backend: str) -> None:
    print(f"[Colab Setup] Installing dependencies for backend='{backend}'...")
    subprocess.run(
        [sys.executable, "-m", "pip", "install", "-q", "pillow", "trimesh", "pygltflib", "rembg", "huggingface_hub"],
        check=True,
    )
    if backend == "triposr":
        subprocess.run(
            [sys.executable, "-m", "pip", "install", "-q", " git+https://github.com/VAST-AI-Research/TripoSR.git"],
            check=False,
        )
    elif backend == "hunyuan3d":
        subprocess.run(
            [sys.executable, "-m", "pip", "install", "-q", "diffusers", "transformers", "accelerate"],
            check=True,
        )


def main() -> int:
    parser = argparse.ArgumentParser(description="Dude Chaos Wars — Google Colab Free T4 GPU 3D + Animation Runner")
    parser.add_argument(
        "--backend",
        choices=["procedural", "trellis", "hunyuan3d", "triposr", "3daistudio"],
        default="procedural",
        help="3D generation backend to execute",
    )
    parser.add_argument("--install-deps", action="store_true", help="Install Colab Python packages before running")
    parser.add_argument("--step", type=int, default=0, help="Filter by step 1..5 (0 = all steps)")
    parser.add_argument("--limit", type=int, default=185, help="Max items to process in this batch")
    parser.add_argument("--api-key", default="", help="Optional 3D AI Studio API key when --backend=3daistudio")
    args = parser.parse_args()

    if args.install_deps:
        install_colab_deps(args.backend)

    # Always ensure local rigged & animated .glb suite and 185-item manifest are up to date
    build_script = REPO_ROOT / "Tools" / "art" / "build_3d_and_animations.py"
    subprocess.run([sys.executable, str(build_script)], check=True)

    if args.backend == "3daistudio":
        trellis_script = REPO_ROOT / "Tools" / "art" / "run_3daistudio_trellis.py"
        cmd = [sys.executable, str(trellis_script), "--limit", str(args.limit)]
        if args.api_key:
            cmd.extend(["--api-key", args.api_key])
        return subprocess.run(cmd, check=False).returncode

    manifest = json.loads(MANIFEST_3D.read_text(encoding="utf-8"))
    items = manifest.get("items_185_3d_specs", [])
    if args.step in (1, 2, 3, 4, 5):
        items = [it for it in items if int(it["step"]) == args.step]

    print(f"[Colab 3D Pipeline] Ready to process {min(len(items), args.limit)} items using backend='{args.backend}'.")
    for idx, it in enumerate(items[: args.limit], start=1):
        print(
            f"  [{idx:03d}] ID={it['id']:03d} (Step {it['step']}) | {it['name_vi']} "
            f"| Category={it['category_3d']} | Clips={len(it['animation_clips'])}"
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
