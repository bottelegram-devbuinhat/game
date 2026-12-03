#!/usr/bin/env python3
"""Bakes vivid multi-zone vertex colors onto untextured clay AI3D_*.glb models
and computes missing smooth vertex normals on textured AI3D_*.glb models.

Preserves glTF 2.0 binary structure, +Y up, scale=[1,1,1], and bboxMin.y=0.0
so `Tools/art/verify_3d_assets.py` (§6 3D Asset Gate) stays 100% PASS.
"""

from __future__ import annotations

import json
import struct
from pathlib import Path
import numpy as np

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
HERO_DIR = REPO_ROOT / "Assets" / "Models" / "AI_Hero_Trellis2"

COMPONENT_DTYPE = {
    5120: np.int8,
    5121: np.uint8,
    5122: np.int16,
    5123: np.uint16,
    5125: np.uint32,
    5126: np.float32,
}
TYPE_COUNT = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}


def load_glb(path: Path) -> tuple[dict, bytearray]:
    raw = path.read_bytes()
    magic, version, _ = struct.unpack_from("<III", raw, 0)
    assert magic == 0x46546C67 and version == 2
    offset = 12
    gltf = {}
    bin_buf = bytearray()
    while offset < len(raw):
        clen, ctype = struct.unpack_from("<II", raw, offset)
        offset += 8
        chunk = raw[offset : offset + clen]
        offset += clen
        if ctype == 0x4E4F534A:
            gltf = json.loads(chunk.decode("utf-8"))
        elif ctype == 0x004E4942:
            bin_buf = bytearray(chunk)
    return gltf, bin_buf


def save_glb(path: Path, gltf: dict, bin_buf: bytearray) -> None:
    while len(bin_buf) % 4 != 0:
        bin_buf.append(0)
    if gltf.get("buffers"):
        gltf["buffers"][0]["byteLength"] = len(bin_buf)
    json_bytes = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    while len(json_bytes) % 4 != 0:
        json_bytes += b" "
    total = 12 + 8 + len(json_bytes) + 8 + len(bin_buf)
    out = bytearray()
    out += struct.pack("<III", 0x46546C67, 2, total)
    out += struct.pack("<II", len(json_bytes), 0x4E4F534A)
    out += json_bytes
    out += struct.pack("<II", len(bin_buf), 0x004E4942)
    out += bin_buf
    path.write_bytes(bytes(out))


def read_accessor(gltf: dict, bin_buf: bytearray, acc_idx: int) -> np.ndarray:
    acc = gltf["accessors"][acc_idx]
    bv = gltf["bufferViews"][acc["bufferView"]]
    dtype = COMPONENT_DTYPE[acc["componentType"]]
    num_comp = TYPE_COUNT[acc["type"]]
    count = acc["count"]
    elem_size = np.dtype(dtype).itemsize * num_comp
    stride = bv.get("byteStride", elem_size)
    base_off = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    if stride == elem_size:
        arr = np.frombuffer(bin_buf, dtype=dtype, count=count * num_comp, offset=base_off)
        return arr.reshape((count, num_comp)).copy()
    out = np.zeros((count, num_comp), dtype=dtype)
    for i in range(count):
        off = base_off + i * stride
        out[i] = np.frombuffer(bin_buf, dtype=dtype, count=num_comp, offset=off)
    return out


def append_accessor(
    gltf: dict,
    bin_buf: bytearray,
    arr: np.ndarray,
    component_type: int,
    acc_type: str,
    target: int = 34962,
    normalized: bool = False,
) -> int:
    while len(bin_buf) % 4 != 0:
        bin_buf.append(0)
    byte_offset = len(bin_buf)
    raw_bytes = arr.tobytes()
    bin_buf.extend(raw_bytes)
    while len(bin_buf) % 4 != 0:
        bin_buf.append(0)

    bv_idx = len(gltf.setdefault("bufferViews", []))
    gltf["bufferViews"].append(
        {
            "buffer": 0,
            "byteOffset": byte_offset,
            "byteLength": len(raw_bytes),
            "target": target,
        }
    )

    acc_entry = {
        "bufferView": bv_idx,
        "componentType": component_type,
        "count": int(arr.shape[0]),
        "type": acc_type,
    }
    if normalized:
        acc_entry["normalized"] = True
    if component_type == 5126:
        acc_entry["min"] = [float(x) for x in arr.min(axis=0)]
        acc_entry["max"] = [float(x) for x in arr.max(axis=0)]

    acc_idx = len(gltf.setdefault("accessors", []))
    gltf["accessors"].append(acc_entry)
    return acc_idx


def compute_normals(positions: np.ndarray, indices: np.ndarray | None) -> np.ndarray:
    normals = np.zeros_like(positions, dtype=np.float32)
    if indices is not None:
        tris = indices.reshape((-1, 3))
    else:
        tris = np.arange(len(positions), dtype=np.int32).reshape((-1, 3))

    v0 = positions[tris[:, 0]]
    v1 = positions[tris[:, 1]]
    v2 = positions[tris[:, 2]]
    fn = np.cross(v1 - v0, v2 - v0)
    np.add.at(normals, tris[:, 0], fn)
    np.add.at(normals, tris[:, 1], fn)
    np.add.at(normals, tris[:, 2], fn)

    lengths = np.linalg.norm(normals, axis=1, keepdims=True)
    normals = np.where(lengths > 1e-8, normals / np.maximum(lengths, 1e-8), np.array([[0.0, 1.0, 0.0]], dtype=np.float32))
    return normals.astype(np.float32)


def srgb_hex_to_linear_rgba8(hex_color: str) -> np.ndarray:
    h = hex_color.lstrip("#")
    sr, sg, sb = int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0
    # Convert sRGB to linear for glTF COLOR_0 spec compliance
    def to_lin(c: float) -> float:
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    lr, lg, lb = to_lin(sr), to_lin(sg), to_lin(sb)
    return np.array([round(lr * 255), round(lg * 255), round(lb * 255), 255], dtype=np.uint8)


def paint_vehicle_vertices(name: str, pos: np.ndarray, nrm: np.ndarray) -> np.ndarray:
    mins = pos.min(axis=0)
    maxs = pos.max(axis=0)
    spans = np.maximum(maxs - mins, 1e-5)

    # Determine length axis (X or Z) and width axis
    if spans[0] > spans[2]:
        long_c = (pos[:, 0] - mins[0]) / spans[0]  # 0..1 rear->front
        lat_c = (pos[:, 2] - (mins[2] + maxs[2]) * 0.5) / (spans[2] * 0.5)  # -1..1 left->right
        side_nrm = np.abs(nrm[:, 2])
        end_nrm = np.abs(nrm[:, 0])
    else:
        long_c = (pos[:, 2] - mins[2]) / spans[2]
        lat_c = (pos[:, 0] - (mins[0] + maxs[0]) * 0.5) / (spans[0] * 0.5)
        side_nrm = np.abs(nrm[:, 0])
        end_nrm = np.abs(nrm[:, 2])

    yn = (pos[:, 1] - mins[1]) / spans[1]  # 0..1 bottom->top

    palettes = {
        "AI3D_062_sedan": ("#2563eb", "#1d4ed8"),       # Sapphire Metallic Blue
        "AI3D_064_muscle_gt": ("#dc2626", "#f8fafc"),   # Racing Red + White Twin Stripes
        "AI3D_077_taxi": ("#facc15", "#18181b"),        # Canary Taxi Yellow + Checker Trim
        "AI3D_086_xe_tai_nho": ("#f1f5f9", "#0284c7"),  # Glacier White + Sky Cargo Stripe
        "AI3D_110_xe_ban_kem": ("#38bdf8", "#f472b6"),  # Mint Cyan + Strawberry Pink Ice Cream Truck
    }
    body_hex, accent_hex = palettes.get(name, ("#2563eb", "#f8fafc"))

    c_body = srgb_hex_to_linear_rgba8(body_hex)
    c_accent = srgb_hex_to_linear_rgba8(accent_hex)
    c_tire = srgb_hex_to_linear_rgba8("#18181b")
    c_rim = srgb_hex_to_linear_rgba8("#cbd5e1")
    c_bumper = srgb_hex_to_linear_rgba8("#27272a")
    c_glass = srgb_hex_to_linear_rgba8("#1e293b")
    c_headlight = srgb_hex_to_linear_rgba8("#fef08a")
    c_taillight = srgb_hex_to_linear_rgba8("#ef4444")

    colors = np.tile(c_body, (len(pos), 1))

    # Accent liveries
    if "muscle_gt" in name:
        stripes = (np.abs(lat_c) > 0.06) & (np.abs(lat_c) < 0.24) & (yn > 0.35)
        colors[stripes] = c_accent
    elif "taxi" in name:
        belt = (yn > 0.36) & (yn < 0.45) & (side_nrm > 0.45)
        colors[belt] = c_accent
        roof_sign = yn > 0.88
        colors[roof_sign] = c_headlight
    elif "xe_ban_kem" in name:
        upper_pink = yn > 0.52
        colors[upper_pink] = c_accent
    elif "xe_tai_nho" in name:
        stripe = (yn > 0.34) & (yn < 0.46)
        colors[stripe] = c_accent

    # Cabin windows & windshield
    is_van_or_truck = "xe_tai" in name or "ban_kem" in name
    win_y_min, win_y_max = (0.50, 0.78) if is_van_or_truck else (0.54, 0.84)
    win_long = (long_c > 0.52) if is_van_or_truck else ((long_c > 0.22) & (long_c < 0.78))
    windows = (yn > win_y_min) & (yn < win_y_max) & win_long & (nrm[:, 1] < 0.78)
    colors[windows] = c_glass

    # Lower chassis & bumpers
    colors[yn < 0.14] = c_bumper

    # Wheels (front & rear axle wells) + alloy hubcaps
    wheel_zone = (yn < 0.34) & (np.abs(lat_c) > 0.68) & ((long_c < 0.31) | (long_c > 0.69))
    colors[wheel_zone] = c_tire
    rim_zone = (yn > 0.09) & (yn < 0.25) & (np.abs(lat_c) > 0.86) & ((long_c < 0.27) | (long_c > 0.73)) & (side_nrm > 0.6)
    colors[rim_zone] = c_rim

    # Headlights & Taillights
    headlights = (long_c > 0.92) & (yn > 0.26) & (yn < 0.48) & (np.abs(lat_c) > 0.42) & (end_nrm > 0.4)
    taillights = (long_c < 0.08) & (yn > 0.28) & (yn < 0.50) & (np.abs(lat_c) > 0.42) & (end_nrm > 0.4)
    colors[headlights] = c_headlight
    colors[taillights] = c_taillight

    return colors


def paint_weapon_vertices(name: str, pos: np.ndarray) -> np.ndarray:
    mins = pos.min(axis=0)
    maxs = pos.max(axis=0)
    spans = np.maximum(maxs - mins, 1e-5)
    yn = (pos[:, 1] - mins[1]) / spans[1]

    palettes = {
        "AI3D_122_sung_luc_9mm": ("#334155", "#18181b", "#d97706"),   # Blued steel + polymer grip + brass
        "AI3D_126_revolver_44": ("#cbd5e1", "#7c2d12", "#f59e0b"),    # Chrome barrel + walnut wood grip
        "AI3D_130_uzi": ("#3f4d3b", "#18181b", "#eab308"),            # Olive steel + black mag + brass bolt
        "AI3D_133_smg_vector": ("#ca8a04", "#1f2937", "#ef4444"),     # Coyote tan + tactical black + red optic
    }
    upper_hex, grip_hex, accent_hex = palettes.get(name, ("#334155", "#18181b", "#f59e0b"))
    c_upper = srgb_hex_to_linear_rgba8(upper_hex)
    c_grip = srgb_hex_to_linear_rgba8(grip_hex)
    c_accent = srgb_hex_to_linear_rgba8(accent_hex)

    colors = np.tile(c_upper, (len(pos), 1))
    colors[yn < 0.48] = c_grip
    colors[yn > 0.88] = c_accent
    return colors


def main() -> int:
    updated = 0
    for glb_path in sorted(HERO_DIR.glob("AI3D_*.glb")):
        stem = glb_path.stem
        gltf, bin_buf = load_glb(glb_path)
        has_images = bool(gltf.get("images"))
        changed = False

        for mesh in gltf.get("meshes", []):
            for prim in mesh.get("primitives", []):
                attrs = prim["attributes"]
                pos = read_accessor(gltf, bin_buf, attrs["POSITION"]).astype(np.float32)
                indices = (
                    read_accessor(gltf, bin_buf, prim["indices"]).reshape(-1)
                    if "indices" in prim
                    else None
                )

                # 1. Compute missing smooth normals (fixes black shading on AI3D_135..709!)
                if "NORMAL" not in attrs:
                    nrm = compute_normals(pos, indices)
                    attrs["NORMAL"] = append_accessor(gltf, bin_buf, nrm, 5126, "VEC3")
                    changed = True
                else:
                    nrm = read_accessor(gltf, bin_buf, attrs["NORMAL"]).astype(np.float32)

                # 2. Bake multi-zone COLOR_0 vertex colors onto untextured clay models (AI3D_062..133)
                if not has_images:
                    if any(k in stem for k in ("sedan", "muscle", "taxi", "xe_tai", "ban_kem")):
                        vcols = paint_vehicle_vertices(stem, pos, nrm)
                        roughness, metallic = 0.32, 0.25
                    else:
                        vcols = paint_weapon_vertices(stem, pos)
                        roughness, metallic = 0.38, 0.35

                    attrs["COLOR_0"] = append_accessor(
                        gltf, bin_buf, vcols, 5121, "VEC4", normalized=True
                    )
                    mat_idx = len(gltf.setdefault("materials", []))
                    gltf["materials"].append(
                        {
                            "name": f"MAT_{stem}_VertexColored",
                            "pbrMetallicRoughness": {
                                "baseColorFactor": [1.0, 1.0, 1.0, 1.0],
                                "metallicFactor": metallic,
                                "roughnessFactor": roughness,
                            },
                            "doubleSided": False,
                        }
                    )
                    prim["material"] = mat_idx
                    changed = True

        if changed:
            save_glb(glb_path, gltf, bin_buf)
            updated += 1
            print(f"[Colorize GLB] Upgraded {glb_path.name} (images={len(gltf.get('images') or [])})")

    print(f"Done! Upgraded {updated} Hero .glb files in {HERO_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
