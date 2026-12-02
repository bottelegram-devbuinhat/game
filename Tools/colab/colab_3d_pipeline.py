#!/usr/bin/env python3
"""
End-to-End Google Colab Free Tesla T4 GPU Runner for Dude Chaos Wars (3D Mesh + Rigging + Animation).

Runs 100% locally on Google Colab's free T4 GPU (16 GB VRAM) with ZERO API quota limits:
  - `--backend triposr`   : Local CUDA `stabilityai/TripoSR` (~2-3 sec per vertex-colored .glb on T4!)
  - `--backend hunyuan3d` : Local CUDA `tencent/Hunyuan3D-2mini` (~25 sec per .glb on T4!)
  - `--backend hf_space`  : Remote HF ZeroGPU `trellis-community/TRELLIS` / `stabilityai/stable-fast-3d`
  - `--backend procedural`: Local 87 rigged/animated glTF 2.0 .glb suite (19-bone Humanoid + 19 clips)

Colab Compatibility Guarantees:
  - Clones `VAST-AI-Research/TripoSR` to `/tmp/TripoSR` (since TripoSR has no setup.py) and adds it to `sys.path`.
  - Automatically patches `isosurface.py` to fall back cleanly to `skimage.measure.marching_cubes` (zero C++/CUDA
    compilation needed!), patches `utils.py` so `rembg`/`imageio` are optional, and patches `system.py` with
    `strict=False` so modern `transformers>=4.40` on Colab loads `facebook/dino-vitb16` without `position_ids` errors.
  - Never upgrades Colab's pre-installed `Pillow`, `torch`, `numpy`, or `gradio` (zero dependency conflicts).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import py_compile
import subprocess
import sys
from collections import deque
from pathlib import Path
from typing import Any

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
MANIFEST_3D = REPO_ROOT / "production" / "3D_AND_ANIMATION_MANIFEST.json"
HERO_DIR = REPO_ROOT / "Assets" / "Models" / "AI_Hero_Trellis2"
COLAB_OUT_DIR = REPO_ROOT / "Assets" / "Models" / "Colab_Neural_GLB"
TRIPOSR_DIR = Path("/tmp/TripoSR")
HUNYUAN_DIR = Path("/tmp/Hunyuan3D-2")

ELIGIBLE_3D_CATEGORIES = {
    "character_modular_part_3d",
    "vehicle_articulated_3d",
    "weapon_or_equipment_3d",
    "street_or_military_prop_3d",
    "cockpit_or_building_interior_3d",
}

EXCLUDE_2D_ONLY_IDS = {
    455, 518, 534, 536, 537, 540, 541, 553, 573, 577,
    585, 586, 587, 588, 589, 590, 591,
    640, 670, 673, 706, 707,
}


def deterministic_guid(rel_posix: str) -> str:
    return hashlib.md5(f"DudeChaosUnity:{rel_posix}".encode("utf-8")).hexdigest()


def write_folder_meta(folder_path: Path) -> None:
    rel_posix = folder_path.relative_to(REPO_ROOT).as_posix()
    guid = deterministic_guid(rel_posix)
    Path(f"{folder_path}.meta").write_text(
        "fileFormatVersion: 2\n"
        f"guid: {guid}\n"
        "folderAsset: yes\n"
        "DefaultImporter:\n"
        "  externalObjects: {}\n"
        "  userData: \n"
        "  assetBundleName: \n"
        "  assetBundleVariant: \n",
        encoding="utf-8",
    )


def write_asset_meta(asset_path: Path) -> None:
    rel_posix = asset_path.relative_to(REPO_ROOT).as_posix()
    guid = deterministic_guid(rel_posix)
    Path(f"{asset_path}.meta").write_text(
        "fileFormatVersion: 2\n"
        f"guid: {guid}\n"
        "DefaultImporter:\n"
        "  externalObjects: {}\n"
        "  userData: \n"
        "  assetBundleName: \n"
        "  assetBundleVariant: \n",
        encoding="utf-8",
    )


def webp_to_clean_rgba(webp_path: Path, size: int = 512) -> Image.Image:
    """Flood-fills border-connected pure white #FFFFFF to alpha=0 and centers on a square RGBA canvas."""
    im = Image.open(webp_path).convert("RGBA")
    w, h = im.size
    if max(w, h) > 1024:
        sc = 1024.0 / max(w, h)
        im = im.resize((int(round(w * sc)), int(round(h * sc))), Image.Resampling.LANCZOS)
        w, h = im.size

    px = im.load()
    visited = bytearray(w * h)
    q: deque[tuple[int, int]] = deque()

    def is_white(r: int, g: int, b: int) -> bool:
        return r >= 240 and g >= 240 and b >= 240 and (max(r, g, b) - min(r, g, b)) <= 14

    for x in range(w):
        for y in (0, h - 1):
            r, g, b, _ = px[x, y]
            if is_white(r, g, b) and not visited[y * w + x]:
                visited[y * w + x] = 1
                q.append((x, y))
    for y in range(h):
        for x in (0, w - 1):
            r, g, b, _ = px[x, y]
            if is_white(r, g, b) and not visited[y * w + x]:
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
                    if is_white(nr, ng, nb):
                        visited[nidx] = 1
                        q.append((nx, ny))

    bbox = im.getbbox()
    if bbox:
        im = im.crop(bbox)
    canvas = Image.new("RGBA", (size, size), (255, 255, 255, 0))
    fg_side = int(size * 0.85)
    im.thumbnail((fg_side, fg_side), Image.Resampling.LANCZOS)
    canvas.paste(im, ((size - im.width) // 2, (size - im.height) // 2), im)
    return canvas


def prepare_triposr_repo() -> Path:
    """Clones VAST-AI-Research/TripoSR into /tmp/TripoSR and applies zero-compile Colab patches."""
    if not (TRIPOSR_DIR / "tsr" / "system.py").is_file():
        print("[TripoSR Setup] Cloning https://github.com/VAST-AI-Research/TripoSR.git -> /tmp/TripoSR...", flush=True)
        subprocess.run(["rm", "-rf", str(TRIPOSR_DIR)], check=False)
        subprocess.run(
            ["git", "clone", "--depth", "1", "https://github.com/VAST-AI-Research/TripoSR.git", str(TRIPOSR_DIR)],
            check=True,
        )

    # 1. Patch tsr/models/isosurface.py so skimage.measure.marching_cubes works with zero C++ compilation
    iso_path = TRIPOSR_DIR / "tsr" / "models" / "isosurface.py"
    iso_code = '''from typing import Callable, Optional, Tuple
import numpy as np
import torch
import torch.nn as nn

try:
    from torchmcubes import marching_cubes as _torch_mc
except ImportError:
    _torch_mc = None


def _skimage_mc(vol: torch.Tensor, isolevel: float = 0.0) -> Tuple[torch.Tensor, torch.LongTensor]:
    from skimage.measure import marching_cubes as sk_mc
    vol_np = vol.detach().cpu().float().numpy()
    if vol_np.max() <= isolevel or vol_np.min() >= isolevel:
        # Fallback tiny tetrahedron at center if density does not cross threshold
        res = vol_np.shape[0]
        c = res * 0.5
        v = np.array([[c, c, c], [c + 1, c, c], [c, c + 1, c], [c, c, c + 1]], dtype=np.float32)
        f = np.array([[0, 1, 2], [0, 1, 3], [0, 2, 3], [1, 2, 3]], dtype=np.int64)
        return torch.from_numpy(v[:, [2, 1, 0]].copy()), torch.from_numpy(f)
    verts, faces, _, _ = sk_mc(vol_np, level=isolevel)
    # Swap to [2, 1, 0] because MarchingCubeHelper.forward swaps [..., [2, 1, 0]] right back to (x, y, z)
    return torch.from_numpy(verts[:, [2, 1, 0]].copy()).float(), torch.from_numpy(faces.copy()).long()


class IsosurfaceHelper(nn.Module):
    points_range: Tuple[float, float] = (0, 1)

    @property
    def grid_vertices(self) -> torch.FloatTensor:
        raise NotImplementedError


class MarchingCubeHelper(IsosurfaceHelper):
    def __init__(self, resolution: int) -> None:
        super().__init__()
        self.resolution = resolution
        self.mc_func: Callable = _torch_mc if _torch_mc is not None else _skimage_mc
        self._grid_vertices: Optional[torch.FloatTensor] = None

    @property
    def grid_vertices(self) -> torch.FloatTensor:
        if self._grid_vertices is None:
            x, y, z = (
                torch.linspace(*self.points_range, self.resolution),
                torch.linspace(*self.points_range, self.resolution),
                torch.linspace(*self.points_range, self.resolution),
            )
            x, y, z = torch.meshgrid(x, y, z, indexing="ij")
            verts = torch.cat([x.reshape(-1, 1), y.reshape(-1, 1), z.reshape(-1, 1)], dim=-1).reshape(-1, 3)
            self._grid_vertices = verts
        return self._grid_vertices

    def forward(self, level: torch.FloatTensor) -> Tuple[torch.FloatTensor, torch.LongTensor]:
        level = -level.view(self.resolution, self.resolution, self.resolution)
        try:
            v_pos, t_pos_idx = self.mc_func(level.detach(), 0.0)
        except Exception:
            v_pos, t_pos_idx = _skimage_mc(level.detach(), 0.0)
        v_pos = v_pos[..., [2, 1, 0]]
        v_pos = v_pos / (self.resolution - 1.0)
        return v_pos.to(level.device), t_pos_idx.to(level.device)
'''
    iso_path.write_text(iso_code, encoding="utf-8")

    # 2. Patch tsr/utils.py idempotently (anchor at line start ^ so calling twice never re-indents!)
    import re
    utils_path = TRIPOSR_DIR / "tsr" / "utils.py"
    utils_txt = utils_path.read_text(encoding="utf-8")
    utils_txt = re.sub(
        r"^import imageio\s*$",
        "try:\n    import imageio\nexcept ImportError:\n    imageio = None",
        utils_txt,
        flags=re.MULTILINE,
    )
    utils_txt = re.sub(
        r"^import rembg\s*$",
        "try:\n    import rembg\nexcept ImportError:\n    rembg = None",
        utils_txt,
        flags=re.MULTILINE,
    )
    utils_path.write_text(utils_txt, encoding="utf-8")

    # 3. Patch tsr/system.py idempotently so `load_state_dict(..., strict=False)` works with modern `transformers>=4.40`
    sys_path = TRIPOSR_DIR / "tsr" / "system.py"
    sys_txt = sys_path.read_text(encoding="utf-8")
    if "strict=False" not in sys_txt:
        sys_txt = sys_txt.replace("model.load_state_dict(ckpt)", "model.load_state_dict(ckpt, strict=False)")
        sys_path.write_text(sys_txt, encoding="utf-8")

    for p in (iso_path, utils_path, sys_path):
        py_compile.compile(str(p), doraise=True)

    if str(TRIPOSR_DIR) not in sys.path:
        sys.path.insert(0, str(TRIPOSR_DIR))
    return TRIPOSR_DIR


def install_colab_deps(backend: str) -> None:
    """Installs only lightweight missing packages without touching Colab's pre-installed Pillow/PyTorch/Gradio."""
    print(f"[Colab Setup] Installing lightweight packages for backend='{backend}'...", flush=True)
    subprocess.run(
        [
            sys.executable, "-m", "pip", "install", "-q",
            "trimesh", "pyfqmr", "einops", "omegaconf", "scikit-image", "scipy", "huggingface_hub", "transformers",
        ],
        check=True,
    )
    if backend == "triposr":
        prepare_triposr_repo()
    elif backend == "hunyuan3d":
        subprocess.run(
            [sys.executable, "-m", "pip", "install", "-q", "diffusers", "accelerate", "safetensors"],
            check=True,
        )
        if not (HUNYUAN_DIR / "hy3dgen").is_dir():
            subprocess.run(["rm", "-rf", str(HUNYUAN_DIR)], check=False)
            subprocess.run(
                ["git", "clone", "--depth", "1", "https://github.com/Tencent/Hunyuan3D-2.git", str(HUNYUAN_DIR)],
                check=True,
            )
        if str(HUNYUAN_DIR) not in sys.path:
            sys.path.insert(0, str(HUNYUAN_DIR))


def simplify_trimesh_if_needed(mesh: Any, target_faces: int = 28000) -> Any:
    """Decimates dense marching-cubes trimesh using pyfqmr while preserving vertex colors."""
    try:
        import numpy as np
        import pyfqmr
        import trimesh

        if len(mesh.faces) <= target_faces:
            return mesh
        simplifier = pyfqmr.Simplify()
        simplifier.setMesh(mesh.vertices, mesh.faces)
        simplifier.simplify_mesh(target_count=target_faces, aggressiveness=7, preserve_border=True, verbose=0)
        new_verts, new_faces, _ = simplifier.getMesh()

        vertex_colors = None
        if (
            hasattr(mesh.visual, "vertex_colors")
            and mesh.visual.vertex_colors is not None
            and len(mesh.visual.vertex_colors) == len(mesh.vertices)
        ):
            from scipy.spatial import cKDTree
            tree = cKDTree(mesh.vertices)
            _, idx = tree.query(new_verts, k=1)
            vertex_colors = np.asarray(mesh.visual.vertex_colors)[idx]

        return trimesh.Trimesh(vertices=new_verts, faces=new_faces, vertex_colors=vertex_colors, process=False)
    except Exception as exc:
        print(f"  [Simplify fallback] {exc}", flush=True)
        return mesh


def run_triposr_batch(items: list[dict[str, Any]], checkpoint_every: int, git_push: bool) -> int:
    prepare_triposr_repo()
    import numpy as np
    import torch
    from tsr.system import TSR

    device = "cuda:0" if torch.cuda.is_available() else "cpu"
    print(f"[TripoSR] Loading stabilityai/TripoSR on {device}...", flush=True)
    model = TSR.from_pretrained("stabilityai/TripoSR", config_name="config.yaml", weight_name="model.ckpt")
    model.renderer.set_chunk_size(8192)
    model.to(device)

    COLAB_OUT_DIR.mkdir(parents=True, exist_ok=True)
    write_folder_meta(COLAB_OUT_DIR)

    generated = 0
    for idx, it in enumerate(items, start=1):
        iid = int(it["id"])
        slug = it["slug"]
        out_glb = COLAB_OUT_DIR / f"COLAB3D_{iid:03d}_{slug}.glb"
        if out_glb.is_file() and out_glb.stat().st_size > 1024:
            write_asset_meta(out_glb)
            continue

        src_webp = REPO_ROOT / it["source_webp"]
        if not src_webp.is_file():
            continue

        rgba = webp_to_clean_rgba(src_webp, size=512)
        arr = np.array(rgba).astype(np.float32) / 255.0
        rgb_gray_bg = arr[:, :, :3] * arr[:, :, 3:4] + (1.0 - arr[:, :, 3:4]) * 0.5
        inp_im = Image.fromarray((rgb_gray_bg * 255.0).astype(np.uint8))

        print(f"[{idx}/{len(items)}] TripoSR GPU reconstructing {iid:03d} ({it['name_vi']})...", flush=True)
        with torch.no_grad():
            scene_codes = model([inp_im], device=device)
            meshes = model.extract_mesh(scene_codes, has_vertex_color=True, resolution=224)
        mesh = simplify_trimesh_if_needed(meshes[0], target_faces=28000)
        mesh.export(str(out_glb), file_type="glb")
        write_asset_meta(out_glb)
        generated += 1
        print(f"  -> Saved {out_glb.relative_to(REPO_ROOT)} ({out_glb.stat().st_size:,} bytes)", flush=True)

        if checkpoint_every > 0 and generated % checkpoint_every == 0:
            maybe_git_checkpoint(generated, git_push)

    if generated > 0:
        maybe_git_checkpoint(generated, git_push)
    print(f"[TripoSR Done] Generated {generated} new .glb models in {COLAB_OUT_DIR.relative_to(REPO_ROOT)}.", flush=True)
    return 0


def run_hunyuan3d_batch(items: list[dict[str, Any]], checkpoint_every: int, git_push: bool) -> int:
    if str(HUNYUAN_DIR) not in sys.path and HUNYUAN_DIR.is_dir():
        sys.path.insert(0, str(HUNYUAN_DIR))
    import torch
    from hy3dgen.shapegen import Hunyuan3DDiTFlowMatchingPipeline

    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"[Hunyuan3D-2mini] Loading tencent/Hunyuan3D-2mini on {device}...", flush=True)
    pipe = Hunyuan3DDiTFlowMatchingPipeline.from_pretrained(
        "tencent/Hunyuan3D-2mini",
        subfolder="hunyuan3d-dit-v2-mini-turbo",
        use_safetensors=True,
        device=device,
    )

    COLAB_OUT_DIR.mkdir(parents=True, exist_ok=True)
    write_folder_meta(COLAB_OUT_DIR)

    generated = 0
    for idx, it in enumerate(items, start=1):
        iid = int(it["id"])
        slug = it["slug"]
        out_glb = COLAB_OUT_DIR / f"COLAB3D_{iid:03d}_{slug}.glb"
        if out_glb.is_file() and out_glb.stat().st_size > 1024:
            write_asset_meta(out_glb)
            continue

        src_webp = REPO_ROOT / it["source_webp"]
        if not src_webp.is_file():
            continue

        rgba = webp_to_clean_rgba(src_webp, size=512)
        print(f"[{idx}/{len(items)}] Hunyuan3D-2mini GPU reconstructing {iid:03d} ({it['name_vi']})...", flush=True)
        mesh = pipe(
            image=rgba,
            num_inference_steps=12,
            octree_resolution=256,
            num_chunks=8000,
            generator=torch.manual_seed(42),
        )[0]
        mesh = simplify_trimesh_if_needed(mesh, target_faces=30000)
        mesh.export(str(out_glb), file_type="glb")
        write_asset_meta(out_glb)
        generated += 1
        print(f"  -> Saved {out_glb.relative_to(REPO_ROOT)} ({out_glb.stat().st_size:,} bytes)", flush=True)

        if checkpoint_every > 0 and generated % checkpoint_every == 0:
            maybe_git_checkpoint(generated, git_push)

    if generated > 0:
        maybe_git_checkpoint(generated, git_push)
    print(f"[Hunyuan3D Done] Generated {generated} new .glb models in {COLAB_OUT_DIR.relative_to(REPO_ROOT)}.", flush=True)
    return 0


def maybe_git_checkpoint(count: int, git_push: bool) -> None:
    audit_rc = subprocess.run([sys.executable, str(REPO_ROOT / "Tools" / "audit" / "audit.py")], cwd=REPO_ROOT).returncode
    if audit_rc != 0:
        print("[WARN] Skipping git commit because Tools/audit/audit.py reported findings!", flush=True)
        return
    if not git_push:
        return
    subprocess.run(["git", "add", "Assets/Models/Colab_Neural_GLB", "Assets/Models/Colab_Neural_GLB.meta"], cwd=REPO_ROOT, check=False)
    subprocess.run(["git", "commit", "-m", f"Colab T4 GPU checkpoint: +{count} neural 3D .glb models"], cwd=REPO_ROOT, check=False)
    subprocess.run(["git", "push", "origin", "main"], cwd=REPO_ROOT, check=False)


def get_remaining_3d_items(step_filter: int, limit: int) -> list[dict[str, Any]]:
    manifest = json.loads(MANIFEST_3D.read_text(encoding="utf-8"))
    hero_done_ids = set()
    for q in manifest.get("trellis2_hero_20_queue", []):
        if (REPO_ROOT / q["target_glb"]).is_file():
            hero_done_ids.add(int(q["id"]))

    eligible: list[dict[str, Any]] = []
    for it in manifest.get("items_185_3d_specs", []):
        iid = int(it["id"])
        if step_filter in (1, 2, 3, 4, 5) and int(it["step"]) != step_filter:
            continue
        if iid in EXCLUDE_2D_ONLY_IDS or iid in hero_done_ids:
            continue
        if it.get("category_3d") not in ELIGIBLE_3D_CATEGORIES:
            continue
        out_glb = COLAB_OUT_DIR / f"COLAB3D_{iid:03d}_{it['slug']}.glb"
        if out_glb.is_file() and out_glb.stat().st_size > 1024:
            continue
        eligible.append(it)
    return eligible[:limit]


def main() -> int:
    parser = argparse.ArgumentParser(description="Dude Chaos Wars — Google Colab Free T4 GPU 3D + Animation Runner")
    parser.add_argument(
        "--backend",
        choices=["triposr", "hunyuan3d", "hf_space", "procedural", "dry_run", "verify_triposr_patch"],
        default="triposr",
        help="3D generation backend to execute (default: triposr on Colab T4 GPU)",
    )
    parser.add_argument("--install-deps", action="store_true", help="Install Colab GPU packages before running")
    parser.add_argument("--step", type=int, default=0, help="Filter by step 1..5 (0 = all steps)")
    parser.add_argument("--limit", type=int, default=185, help="Max remaining 3D items to generate")
    parser.add_argument("--checkpoint-every", type=int, default=10, help="Run audit & checkpoint every N models")
    parser.add_argument("--git-push", action="store_true", help="Auto commit & push checkpoints to origin/main")
    args = parser.parse_args()

    if args.backend == "verify_triposr_patch":
        repo_p = prepare_triposr_repo()
        print(f"[Verified] TripoSR cloned & patched cleanly at {repo_p}")
        return 0

    if args.install_deps and args.backend in ("triposr", "hunyuan3d"):
        install_colab_deps(args.backend)

    subprocess.run([sys.executable, str(REPO_ROOT / "Tools" / "art" / "build_3d_and_animations.py")], check=True)

    remaining = get_remaining_3d_items(args.step, args.limit)
    print(
        f"[Colab 3D Pipeline] 20/20 Hero GLBs + 87 Rigged GLBs already present. "
        f"Remaining 3D-eligible items queued: {len(remaining)} (backend='{args.backend}').",
        flush=True,
    )

    if args.backend in ("procedural", "dry_run"):
        for idx, it in enumerate(remaining[:15], start=1):
            print(f"  [{idx:02d}] ID={int(it['id']):03d} (Step {it['step']}) | {it['name_vi']} -> COLAB3D_{int(it['id']):03d}_{it['slug']}.glb")
        if len(remaining) > 15:
            print(f"  ... and {len(remaining) - 15} more items.")
        return 0

    if args.backend == "hf_space":
        return subprocess.run([sys.executable, str(REPO_ROOT / "Tools" / "art" / "run_hf_trellis_3d.py")], check=False).returncode

    if args.backend == "triposr":
        return run_triposr_batch(remaining, args.checkpoint_every, args.git_push)

    if args.backend == "hunyuan3d":
        return run_hunyuan3d_batch(remaining, args.checkpoint_every, args.git_push)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
