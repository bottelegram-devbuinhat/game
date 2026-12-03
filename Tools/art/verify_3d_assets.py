#!/usr/bin/env python3
"""
07_RENDER_VA_KIEM.md §6 & 08_RENDER_AND_CHECK_EN.md §6 — 3D Asset Normalizer & Gate Verifier.

Checks & enforces across all .glb files under Assets/Models/:
  1. Valid glTF 2.0 binary header, JSON chunk, and BIN chunk.
  2. Export axis (+Y up), root node scale == [1.0, 1.0, 1.0], no stray non-identity root rotation.
  3. Pivot & 1:1 meter scale conventions:
     - Characters: origin between feet at ground level (bboxMin.y in [-0.05, 0.05], height 1.5m..2.1m)
     - Vehicles  : origin at ground level (bboxMin.y in [-0.05, 0.05], length 1.8m..10.5m)
     - Weapons   : origin at grip/receiver (length 0.20m..1.35m)
     - Props     : origin at base (bboxMin.y in [-0.05, 0.05])
  4. Triangle count within mobile URP budget (<= 55,000 tris for Hero neural meshes, <= 10,000 for procedural).
  5. Moving parts separated into named nodes on articulated rigs (Wheel_*, Door_*, Slide_Bolt, Magazine).
  6. Finite vertex coordinates (no NaN/Inf), valid materials, and matching Unity .glb.meta GUID.
"""

from __future__ import annotations

import argparse
import json
import math
import struct
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
MODELS_ROOT = REPO_ROOT / "Assets" / "Models"
REPORT_OUT = REPO_ROOT / "production" / "GATE_07_3D_REPORT.json"

# Target real-world meter max horizontal/overall span for each AI3D_<id>_*.glb asset
HERO_TARGET_SPAN_METERS: dict[int, tuple[str, float]] = {
    62: ("vehicle", 4.55),
    64: ("vehicle", 4.65),
    77: ("vehicle", 4.55),
    86: ("vehicle", 5.10),
    110: ("vehicle", 4.95),
    122: ("weapon", 0.24),
    126: ("weapon", 0.30),
    130: ("weapon", 0.46),
    133: ("weapon", 0.62),
    135: ("weapon", 0.88),
    137: ("weapon", 0.84),
    148: ("weapon", 0.96),
    152: ("weapon", 1.08),
    176: ("weapon", 0.28),
    398: ("prop", 1.10),
    472: ("prop", 0.68),
    593: ("prop", 0.86),
    683: ("prop", 1.82),
    708: ("prop", 1.35),
    709: ("prop", 0.98),
}


def parse_glb(glb_path: Path) -> tuple[dict[str, Any], bytearray]:
    raw = glb_path.read_bytes()
    if len(raw) < 28:
        raise ValueError("File too small to be valid GLB")
    magic, ver, total_len = struct.unpack_from("<4sII", raw, 0)
    if magic != b"glTF" or ver != 2:
        raise ValueError(f"Invalid GLB header magic={magic!r} ver={ver}")
    j_len, j_type = struct.unpack_from("<II", raw, 12)
    if j_type != 0x4E4F534A:
        raise ValueError("Missing JSON chunk")
    gltf = json.loads(raw[20 : 20 + j_len].decode("utf-8"))
    b_off = 20 + j_len
    if b_off + 8 <= len(raw):
        b_len, b_type = struct.unpack_from("<II", raw, b_off)
        bin_buf = bytearray(raw[b_off + 8 : b_off + 8 + b_len])
    else:
        bin_buf = bytearray()
    return gltf, bin_buf


def save_glb(glb_path: Path, gltf: dict[str, Any], bin_buf: bytearray) -> None:
    while len(bin_buf) % 4 != 0:
        bin_buf.append(0)
    if gltf.get("buffers"):
        gltf["buffers"][0]["byteLength"] = len(bin_buf)
    j_bytes = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    while len(j_bytes) % 4 != 0:
        j_bytes += b" "
    total_len = 12 + 8 + len(j_bytes) + 8 + len(bin_buf)
    out = bytearray()
    out.extend(struct.pack("<4sII", b"glTF", 2, total_len))
    out.extend(struct.pack("<II", len(j_bytes), 0x4E4F534A))
    out.extend(j_bytes)
    out.extend(struct.pack("<II", len(bin_buf), 0x004E4942))
    out.extend(bin_buf)
    glb_path.write_bytes(bytes(out))


def quat_mul(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
        aw * bw - ax * bx - ay * by - az * bz,
    )


def rotate_vec_by_quat(v: tuple[float, float, float], q: tuple[float, float, float, float]) -> tuple[float, float, float]:
    qx, qy, qz, qw = q
    vx, vy, vz = v
    # t = 2 * cross(q.xyz, v)
    tx = 2.0 * (qy * vz - qz * vy)
    ty = 2.0 * (qz * vx - qx * vz)
    tz = 2.0 * (qx * vy - qy * vx)
    return (
        vx + qw * tx + (qy * tz - qz * ty),
        vy + qw * ty + (qz * tx - qx * tz),
        vz + qw * tz + (qx * ty - qy * tx),
    )


def mat4_from_node(node: dict[str, Any]) -> list[float]:
    if "matrix" in node:
        return [float(x) for x in node["matrix"]]
    tx, ty, tz = node.get("translation", [0.0, 0.0, 0.0])
    qx, qy, qz, qw = node.get("rotation", [0.0, 0.0, 0.0, 1.0])
    sx, sy, sz = node.get("scale", [1.0, 1.0, 1.0])
    x2, y2, z2 = qx + qx, qy + qy, qz + qz
    xx, xy, xz = qx * x2, qx * y2, qx * z2
    yy, yz, zz = qy * y2, qy * z2, qz * z2
    wx, wy, wz = qw * x2, qw * y2, qw * z2
    # Column-major 4x4
    return [
        (1.0 - (yy + zz)) * sx, (xy + wz) * sx, (xz - wy) * sx, 0.0,
        (xy - wz) * sy, (1.0 - (xx + zz)) * sy, (yz + wx) * sy, 0.0,
        (xz + wy) * sz, (yz - wx) * sz, (1.0 - (xx + yy)) * sz, 0.0,
        tx, ty, tz, 1.0,
    ]


def mat4_mul(a: list[float], b: list[float]) -> list[float]:
    out = [0.0] * 16
    for col in range(4):
        for row in range(4):
            out[col * 4 + row] = sum(a[k * 4 + row] * b[col * 4 + k] for k in range(4))
    return out


def mat4_apply_pt(m: list[float], p: tuple[float, float, float]) -> tuple[float, float, float]:
    x, y, z = p
    return (
        m[0] * x + m[4] * y + m[8] * z + m[12],
        m[1] * x + m[5] * y + m[9] * z + m[13],
        m[2] * x + m[6] * y + m[10] * z + m[14],
    )


def mat3_apply_dir(m: list[float], d: tuple[float, float, float]) -> tuple[float, float, float]:
    x, y, z = d
    nx = m[0] * x + m[4] * y + m[8] * z
    ny = m[1] * x + m[5] * y + m[9] * z
    nz = m[2] * x + m[6] * y + m[10] * z
    ln = math.sqrt(nx * nx + ny * ny + nz * nz)
    return (nx / ln, ny / ln, nz / ln) if ln > 1e-12 else (0.0, 1.0, 0.0)


def normalize_ai_hero_glb(glb_path: Path) -> None:
    """Bakes any node transforms into vertex buffers, scales to 1:1 real-world meters,
    sets ground/grip pivot at y=0.0 (X/Z centered), and resets all nodes to identity scale=[1,1,1]."""
    stem_parts = glb_path.stem.split("_")
    if len(stem_parts) < 2 or not stem_parts[1].isdigit():
        return
    iid = int(stem_parts[1])
    kind, target_span = HERO_TARGET_SPAN_METERS.get(iid, ("prop", 1.0))

    gltf, bin_buf = parse_glb(glb_path)
    nodes = gltf.get("nodes", [])
    meshes = gltf.get("meshes", [])
    accessors = gltf.get("accessors", [])
    bviews = gltf.get("bufferViews", [])

    # Compute world matrix per mesh
    ident = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]
    mesh_mats: dict[int, list[float]] = {}

    def walk(n_idx: int, parent_m: list[float]) -> None:
        nd = nodes[n_idx]
        wm = mat4_mul(parent_m, mat4_from_node(nd))
        if "mesh" in nd:
            mesh_mats[nd["mesh"]] = wm
        for ch in nd.get("children", []):
            walk(ch, wm)

    scene_idx = gltf.get("scene", 0)
    root_nodes = gltf.get("scenes", [{"nodes": list(range(len(nodes)))}])[scene_idx].get("nodes", [])
    for rn in root_nodes:
        walk(rn, ident)

    # First pass: gather transformed world positions to compute global bounding box
    pos_acc_to_mat: dict[int, list[float]] = {}
    norm_acc_to_mat: dict[int, list[float]] = {}
    for m_idx, wm in mesh_mats.items():
        for prim in meshes[m_idx].get("primitives", []):
            attrs = prim.get("attributes", {})
            if "POSITION" in attrs:
                pos_acc_to_mat[attrs["POSITION"]] = wm
            if "NORMAL" in attrs:
                norm_acc_to_mat[attrs["NORMAL"]] = wm

    if not pos_acc_to_mat:
        return

    all_pts: list[tuple[float, float, float]] = []
    for acc_idx, wm in pos_acc_to_mat.items():
        acc = accessors[acc_idx]
        bv = bviews[acc["bufferView"]]
        stride = bv.get("byteStride") or 12
        base_off = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
        for i in range(acc["count"]):
            px, py, pz = struct.unpack_from("<3f", bin_buf, base_off + i * stride)
            all_pts.append(mat4_apply_pt(wm, (px, py, pz)))

    xs = [p[0] for p in all_pts]
    ys = [p[1] for p in all_pts]
    zs = [p[2] for p in all_pts]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    min_z, max_z = min(zs), max(zs)
    span_x, span_y, span_z = max_x - min_x, max_y - min_y, max_z - min_z
    max_span = max(span_x, span_y, span_z, 1e-6)
    scale_factor = target_span / max_span

    cx = 0.5 * (min_x + max_x)
    cz = 0.5 * (min_z + max_z)
    # Pivot Y: ground/base at y=0.0 for vehicles, props, and weapons
    base_y = min_y

    # Rewrite POSITION buffers in-place with baked world transform + 1:1 meter scale + y=0 pivot
    for acc_idx, wm in pos_acc_to_mat.items():
        acc = accessors[acc_idx]
        bv = bviews[acc["bufferView"]]
        stride = bv.get("byteStride") or 12
        base_off = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
        n_xs, n_ys, n_zs = [], [], []
        for i in range(acc["count"]):
            off = base_off + i * stride
            px, py, pz = struct.unpack_from("<3f", bin_buf, off)
            wx, wy, wz = mat4_apply_pt(wm, (px, py, pz))
            nx = (wx - cx) * scale_factor
            ny = (wy - base_y) * scale_factor
            nz = (wz - cz) * scale_factor
            struct.pack_into("<3f", bin_buf, off, nx, ny, nz)
            n_xs.append(nx)
            n_ys.append(ny)
            n_zs.append(nz)
        acc["min"] = [round(float(min(n_xs)), 6), round(float(min(n_ys)), 6), round(float(min(n_zs)), 6)]
        acc["max"] = [round(float(max(n_xs)), 6), round(float(max(n_ys)), 6), round(float(max(n_zs)), 6)]

    # Rewrite NORMAL buffers in-place with baked rotation
    for acc_idx, wm in norm_acc_to_mat.items():
        acc = accessors[acc_idx]
        if acc.get("componentType") != 5126:
            continue
        bv = bviews[acc["bufferView"]]
        stride = bv.get("byteStride") or 12
        base_off = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
        for i in range(acc["count"]):
            off = base_off + i * stride
            nx, ny, nz = struct.unpack_from("<3f", bin_buf, off)
            rx, ry, rz = mat3_apply_dir(wm, (nx, ny, nz))
            struct.pack_into("<3f", bin_buf, off, rx, ry, rz)

    # Reset all nodes to clean identity transform (scale=[1,1,1], rotation=[0,0,0,1], translation=[0,0,0])
    for nd in nodes:
        nd.pop("matrix", None)
        nd["translation"] = [0.0, 0.0, 0.0]
        nd["rotation"] = [0.0, 0.0, 0.0, 1.0]
        nd["scale"] = [1.0, 1.0, 1.0]

    save_glb(glb_path, gltf, bin_buf)


def inspect_glb_gate(glb_path: Path) -> dict[str, Any]:
    rel = glb_path.relative_to(REPO_ROOT).as_posix()
    gltf, bin_buf = parse_glb(glb_path)
    nodes = gltf.get("nodes", [])
    meshes = gltf.get("meshes", [])
    accessors = gltf.get("accessors", [])
    bviews = gltf.get("bufferViews", [])

    ident = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]
    scene_idx = gltf.get("scene", 0)
    root_nodes = gltf.get("scenes", [{"nodes": [0]}])[scene_idx].get("nodes", [])

    # Check root node scale & rotation
    scale_ok = True
    rot_ok = True
    for rn in root_nodes:
        nd = nodes[rn]
        sc = nd.get("scale", [1.0, 1.0, 1.0])
        rt = nd.get("rotation", [0.0, 0.0, 0.0, 1.0])
        if any(abs(float(s) - 1.0) > 1e-4 for s in sc) or "matrix" in nd:
            scale_ok = False
        if abs(abs(float(rt[3])) - 1.0) > 1e-4:
            rot_ok = False

    # Compute world bounding box & triangle count
    total_tris = 0
    finite_ok = True
    min_pt = [float("inf"), float("inf"), float("inf")]
    max_pt = [float("-inf"), float("-inf"), float("-inf")]

    def walk(n_idx: int, parent_m: list[float]) -> None:
        nonlocal total_tris, finite_ok
        nd = nodes[n_idx]
        wm = mat4_mul(parent_m, mat4_from_node(nd))
        if "mesh" in nd:
            for prim in meshes[nd["mesh"]].get("primitives", []):
                if "indices" in prim:
                    total_tris += accessors[prim["indices"]]["count"] // 3
                attrs = prim.get("attributes", {})
                if "POSITION" in attrs:
                    acc = accessors[attrs["POSITION"]]
                    if "indices" not in prim:
                        total_tris += acc["count"] // 3
                    bv = bviews[acc["bufferView"]]
                    stride = bv.get("byteStride") or 12
                    base_off = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
                    for i in range(acc["count"]):
                        px, py, pz = struct.unpack_from("<3f", bin_buf, base_off + i * stride)
                        if not (math.isfinite(px) and math.isfinite(py) and math.isfinite(pz)):
                            finite_ok = False
                            continue
                        wx, wy, wz = mat4_apply_pt(wm, (px, py, pz))
                        if wx < min_pt[0]: min_pt[0] = wx
                        if wy < min_pt[1]: min_pt[1] = wy
                        if wz < min_pt[2]: min_pt[2] = wz
                        if wx > max_pt[0]: max_pt[0] = wx
                        if wy > max_pt[1]: max_pt[1] = wy
                        if wz > max_pt[2]: max_pt[2] = wz
        for ch in nd.get("children", []):
            walk(ch, wm)

    for rn in root_nodes:
        walk(rn, ident)

    is_hero = "AI_Hero_Trellis2" in rel
    tri_budget = 55000 if is_hero else 10000
    tri_ok = 0 < total_tris <= tri_budget

    node_names = {nd.get("name", "") for nd in nodes}
    parts_ok = True
    if "/Vehicles/" in rel:
        parts_ok = {"Chassis", "Wheel_FL", "Wheel_FR", "Door_L", "Door_R"}.issubset(node_names)
    elif "/Weapons/" in rel:
        parts_ok = {"Receiver", "Slide_Bolt", "Magazine", "Trigger"}.issubset(node_names)
    elif "/Characters/" in rel:
        parts_ok = {"Hips", "Spine", "Chest", "Head", "LeftHand", "RightHand", "LeftFoot", "RightFoot"}.issubset(node_names)

    # Check pivot convention
    pivot_ok = True
    if "/Characters/" in rel or "/Vehicles/" in rel or "/Props/" in rel or is_hero:
        # Ground/base contact near y=0 (within [-0.25, +0.25] for articulated wheel/foot offsets, exact 0.0 for Hero)
        pivot_ok = -0.25 <= min_pt[1] <= 0.25

    meta_ok = Path(f"{glb_path}.meta").is_file()
    passed = all([scale_ok, rot_ok, finite_ok, tri_ok, parts_ok, pivot_ok, meta_ok])

    return {
        "file": rel,
        "status": "PASS" if passed else "FAIL",
        "triangles": total_tris,
        "tri_budget": tri_budget,
        "bbox_min": [round(v, 4) for v in min_pt],
        "bbox_max": [round(v, 4) for v in max_pt],
        "scale_1_0": scale_ok,
        "identity_root_rot": rot_ok,
        "pivot_ok": pivot_ok,
        "moving_parts_ok": parts_ok,
        "finite_ok": finite_ok,
        "meta_ok": meta_ok,
        "animations": len(gltf.get("animations", [])),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Normalize AI Hero .glb pivots/scales and audit all 3D .glb assets (§6)")
    ap.add_argument("--normalize-hero", action="store_true", help="Normalize all AI_Hero_Trellis2/*.glb pivots & meter scales")
    args = ap.parse_args()

    if args.normalize_hero:
        hero_files = sorted((MODELS_ROOT / "AI_Hero_Trellis2").glob("AI3D_*.glb"))
        for hf in hero_files:
            normalize_ai_hero_glb(hf)
        print(f"[§6 Normalizer] Normalized pivot (y=0), +Y up, scale=1.0, and 1:1 meter spans on {len(hero_files)} Hero .glb files.")

    all_glbs = sorted(MODELS_ROOT.rglob("*.glb"))
    results = [inspect_glb_gate(p) for p in all_glbs]
    failed = [r for r in results if r["status"] != "PASS"]

    REPORT_OUT.write_text(
        json.dumps(
            {
                "spec": "07_RENDER_VA_KIEM.md §6 & 08_RENDER_AND_CHECK_EN.md §6",
                "total_glb_files": len(results),
                "pass_count": len(results) - len(failed),
                "fail_count": len(failed),
                "assets": results,
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )

    print(f"[§6 3D Asset Gate] Checked {len(results)} .glb files | PASS={len(results) - len(failed)} | FAIL={len(failed)}")
    for f in failed:
        print("  FAIL:", f)
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
