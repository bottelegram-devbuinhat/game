#!/usr/bin/env python3
"""
Builds the complete 3D Model (.glb glTF 2.0), Humanoid Rigging, and Keyframe Animation
suite for Dude Chaos Wars, plus the 185-item 3D & Animation Prompt Manifest.

Outputs:
  1. production/3D_AND_ANIMATION_MANIFEST.json (185 items with tailored Image-to-3D prompts,
     skeleton hierarchies, and animation clip specifications)
  2. Assets/Models/Characters/*.glb (5 rigged 19-bone humanoid characters with 19 embedded glTF animations)
  3. Assets/Models/Vehicles/VEH_*.glb (18 articulated vehicles with 6 embedded glTF animations each)
  4. Assets/Models/Weapons/WPN_*.glb (48 articulated weapons with 4 embedded glTF animations each)
  5. Assets/Models/Props/PRP_*.glb (16 articulated interactive props with embedded glTF animations)
  6. Valid deterministic Unity .meta files for all folders and .glb files under Assets/Models/
"""

from __future__ import annotations

import hashlib
import json
import math
import struct
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
MANIFEST_185_PATH = REPO_ROOT / "production" / "IMAGE_MANIFEST_185.json"
MANIFEST_3D_OUT = REPO_ROOT / "production" / "3D_AND_ANIMATION_MANIFEST.json"
MODELS_ROOT = REPO_ROOT / "Assets" / "Models"


def deterministic_guid(rel_posix: str) -> str:
    return hashlib.md5(f"DudeChaosUnity:{rel_posix}".encode("utf-8")).hexdigest()


def write_folder_meta(folder_path: Path) -> None:
    rel_posix = folder_path.relative_to(REPO_ROOT).as_posix()
    guid = deterministic_guid(rel_posix)
    meta_path = Path(f"{folder_path}.meta")
    meta_content = (
        "fileFormatVersion: 2\n"
        f"guid: {guid}\n"
        "folderAsset: yes\n"
        "DefaultImporter:\n"
        "  externalObjects: {}\n"
        "  userData: \n"
        "  assetBundleName: \n"
        "  assetBundleVariant: \n"
    )
    meta_path.write_text(meta_content, encoding="utf-8")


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


def euler_to_quat(rx_deg: float, ry_deg: float, rz_deg: float) -> tuple[float, float, float, float]:
    """Converts (rx, ry, rz) in degrees to quaternion (x, y, z, w)."""
    rx = math.radians(rx_deg) * 0.5
    ry = math.radians(ry_deg) * 0.5
    rz = math.radians(rz_deg) * 0.5
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)
    qw = cx * cy * cz + sx * sy * sz
    qx = sx * cy * cz - cx * sy * sz
    qy = cx * sy * cz + sx * cy * sz
    qz = cx * cy * sz - sx * sy * cz
    return (round(qx, 6), round(qy, 6), round(qz, 6), round(qw, 6))


class GlbBuilder:
    """Minimal, dependency-free, 100% spec-compliant glTF 2.0 binary (.glb) builder
    supporting multi-node hierarchies, PBR metallic-roughness materials, vertex colors,
    and multi-clip keyframe animations (translation, rotation, scale)."""

    def __init__(self, asset_name: str) -> None:
        self.asset_name = asset_name
        self.bin_data = bytearray()
        self.buffer_views: list[dict[str, Any]] = []
        self.accessors: list[dict[str, Any]] = []
        self.materials: list[dict[str, Any]] = []
        self.meshes: list[dict[str, Any]] = []
        self.nodes: list[dict[str, Any]] = []
        self.animations: list[dict[str, Any]] = []
        self.root_node_indices: list[int] = []

    def _align4(self) -> None:
        rem = len(self.bin_data) % 4
        if rem:
            self.bin_data.extend(b"\x00" * (4 - rem))

    def add_material(
        self,
        name: str,
        base_color: tuple[float, float, float, float],
        metallic: float = 0.1,
        roughness: float = 0.65,
    ) -> int:
        idx = len(self.materials)
        self.materials.append(
            {
                "name": name,
                "pbrMetallicRoughness": {
                    "baseColorFactor": [round(c, 4) for c in base_color],
                    "metallicFactor": round(metallic, 4),
                    "roughnessFactor": round(roughness, 4),
                },
                "doubleSided": False,
            }
        )
        return idx

    def _add_buffer_view(self, raw_bytes: bytes, target: int | None = None) -> int:
        self._align4()
        offset = len(self.bin_data)
        self.bin_data.extend(raw_bytes)
        bv: dict[str, Any] = {
            "buffer": 0,
            "byteOffset": offset,
            "byteLength": len(raw_bytes),
        }
        if target is not None:
            bv["target"] = target
        idx = len(self.buffer_views)
        self.buffer_views.append(bv)
        return idx

    def _add_accessor(
        self,
        buffer_view: int,
        component_type: int,
        count: int,
        acc_type: str,
        min_vals: list[float | int] | None = None,
        max_vals: list[float | int] | None = None,
    ) -> int:
        acc: dict[str, Any] = {
            "bufferView": buffer_view,
            "byteOffset": 0,
            "componentType": component_type,
            "count": count,
            "type": acc_type,
        }
        if min_vals is not None:
            acc["min"] = min_vals
        if max_vals is not None:
            acc["max"] = max_vals
        idx = len(self.accessors)
        self.accessors.append(acc)
        return idx

    def add_box_mesh(
        self,
        name: str,
        size: tuple[float, float, float],
        material_idx: int,
        offset: tuple[float, float, float] = (0.0, 0.0, 0.0),
    ) -> int:
        """Creates a 24-vertex, 12-triangle watertight box mesh with normals & UVs."""
        hx, hy, hz = size[0] * 0.5, size[1] * 0.5, size[2] * 0.5
        ox, oy, oz = offset

        faces = [
            # +Z (front)
            ((0, 0, 1), [(-hx, -hy, hz), (hx, -hy, hz), (hx, hy, hz), (-hx, hy, hz)]),
            # -Z (back)
            ((0, 0, -1), [(hx, -hy, -hz), (-hx, -hy, -hz), (-hx, hy, -hz), (hx, hy, -hz)]),
            # +X (right)
            ((1, 0, 0), [(hx, -hy, hz), (hx, -hy, -hz), (hx, hy, -hz), (hx, hy, hz)]),
            # -X (left)
            ((-1, 0, 0), [(-hx, -hy, -hz), (-hx, -hy, hz), (-hx, hy, hz), (-hx, hy, -hz)]),
            # +Y (top)
            ((0, 1, 0), [(-hx, hy, hz), (hx, hy, hz), (hx, hy, -hz), (-hx, hy, -hz)]),
            # -Y (bottom)
            ((0, -1, 0), [(-hx, -hy, -hz), (hx, -hy, -hz), (hx, -hy, hz), (-hx, -hy, hz)]),
        ]

        positions: list[tuple[float, float, float]] = []
        normals: list[tuple[float, float, float]] = []
        uvs: list[tuple[float, float]] = []
        indices: list[int] = []

        for norm, verts in faces:
            base = len(positions)
            for vx, vy, vz in verts:
                positions.append((round(vx + ox, 5), round(vy + oy, 5), round(vz + oz, 5)))
                normals.append(norm)
            uvs.extend([(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)])
            indices.extend([base, base + 1, base + 2, base, base + 2, base + 3])

        pos_bytes = b"".join(struct.pack("<3f", *p) for p in positions)
        norm_bytes = b"".join(struct.pack("<3f", *n) for n in normals)
        uv_bytes = b"".join(struct.pack("<2f", *u) for u in uvs)
        idx_bytes = b"".join(struct.pack("<H", i) for i in indices)

        xs = [p[0] for p in positions]
        ys = [p[1] for p in positions]
        zs = [p[2] for p in positions]

        pos_bv = self._add_buffer_view(pos_bytes, target=34962)
        norm_bv = self._add_buffer_view(norm_bytes, target=34962)
        uv_bv = self._add_buffer_view(uv_bytes, target=34962)
        idx_bv = self._add_buffer_view(idx_bytes, target=34963)

        pos_acc = self._add_accessor(
            pos_bv, 5126, len(positions), "VEC3", [min(xs), min(ys), min(zs)], [max(xs), max(ys), max(zs)]
        )
        norm_acc = self._add_accessor(norm_bv, 5126, len(normals), "VEC3")
        uv_acc = self._add_accessor(uv_bv, 5126, len(uvs), "VEC2")
        idx_acc = self._add_accessor(idx_bv, 5123, len(indices), "SCALAR", [0], [len(positions) - 1])

        mesh_idx = len(self.meshes)
        self.meshes.append(
            {
                "name": name,
                "primitives": [
                    {
                        "attributes": {
                            "POSITION": pos_acc,
                            "NORMAL": norm_acc,
                            "TEXCOORD_0": uv_acc,
                        },
                        "indices": idx_acc,
                        "material": material_idx,
                        "mode": 4,
                    }
                ],
            }
        )
        return mesh_idx

    def add_node(
        self,
        name: str,
        translation: tuple[float, float, float] = (0.0, 0.0, 0.0),
        rotation: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 1.0),
        scale: tuple[float, float, float] = (1.0, 1.0, 1.0),
        mesh_idx: int | None = None,
        parent_idx: int | None = None,
    ) -> int:
        idx = len(self.nodes)
        node: dict[str, Any] = {
            "name": name,
            "translation": [round(v, 5) for v in translation],
            "rotation": [round(v, 6) for v in rotation],
            "scale": [round(v, 5) for v in scale],
        }
        if mesh_idx is not None:
            node["mesh"] = mesh_idx
        self.nodes.append(node)
        if parent_idx is None:
            self.root_node_indices.append(idx)
        else:
            children = self.nodes[parent_idx].setdefault("children", [])
            children.append(idx)
        return idx

    def add_animation(
        self,
        name: str,
        tracks: list[dict[str, Any]],
    ) -> None:
        """
        Adds a glTF 2.0 animation clip.
        Each entry in tracks is:
          {"node": int, "path": "translation"|"rotation"|"scale",
           "times": [float, ...], "values": [tuple, ...]}
        """
        samplers: list[dict[str, Any]] = []
        channels: list[dict[str, Any]] = []

        for tr in tracks:
            times = [float(t) for t in tr["times"]]
            t_bytes = b"".join(struct.pack("<f", t) for t in times)
            t_bv = self._add_buffer_view(t_bytes)
            t_acc = self._add_accessor(t_bv, 5126, len(times), "SCALAR", [min(times)], [max(times)])

            path = tr["path"]
            vals = tr["values"]
            if path == "rotation":
                v_bytes = b"".join(struct.pack("<4f", *v) for v in vals)
                v_bv = self._add_buffer_view(v_bytes)
                v_acc = self._add_accessor(v_bv, 5126, len(vals), "VEC4")
            else:
                v_bytes = b"".join(struct.pack("<3f", *v) for v in vals)
                v_bv = self._add_buffer_view(v_bytes)
                v_acc = self._add_accessor(v_bv, 5126, len(vals), "VEC3")

            s_idx = len(samplers)
            samplers.append(
                {
                    "input": t_acc,
                    "interpolation": "LINEAR",
                    "output": v_acc,
                }
            )
            channels.append(
                {
                    "sampler": s_idx,
                    "target": {
                        "node": tr["node"],
                        "path": path,
                    },
                }
            )

        if channels:
            self.animations.append(
                {
                    "name": name,
                    "samplers": samplers,
                    "channels": channels,
                }
            )

    def to_glb_bytes(self) -> bytes:
        self._align4()
        gltf: dict[str, Any] = {
            "asset": {
                "version": "2.0",
                "generator": "DudeChaosWars 3D & Animation Pipeline (Unity 6.3 LTS URP)",
            },
            "scene": 0,
            "scenes": [{"name": self.asset_name, "nodes": self.root_node_indices}],
            "nodes": self.nodes,
            "meshes": self.meshes,
            "materials": self.materials,
            "accessors": self.accessors,
            "bufferViews": self.buffer_views,
            "buffers": [{"byteLength": len(self.bin_data)}],
        }
        if self.animations:
            gltf["animations"] = self.animations

        json_bytes = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
        json_pad = (4 - (len(json_bytes) % 4)) % 4
        if json_pad:
            json_bytes += b" " * json_pad

        bin_bytes = bytes(self.bin_data)
        total_len = 12 + 8 + len(json_bytes) + 8 + len(bin_bytes)

        header = struct.pack("<4sII", b"glTF", 2, total_len)
        json_chunk_hdr = struct.pack("<II", len(json_bytes), 0x4E4F534A)  # JSON
        bin_chunk_hdr = struct.pack("<II", len(bin_bytes), 0x004E4942)  # BIN
        return header + json_chunk_hdr + json_bytes + bin_chunk_hdr + bin_bytes


def build_rigged_humanoid_glb(
    name: str,
    shirt_color: tuple[float, float, float, float],
    pants_color: tuple[float, float, float, float],
    skin_color: tuple[float, float, float, float] = (0.87, 0.71, 0.58, 1.0),
    shoe_color: tuple[float, float, float, float] = (0.14, 0.14, 0.16, 1.0),
) -> bytes:
    """Builds a 19-bone humanoid rigged character .glb with 4 modular attachment sockets
    and 19 embedded glTF 2.0 skeletal animations."""
    b = GlbBuilder(name)
    m_skin = b.add_material("MAT_Skin", skin_color, metallic=0.05, roughness=0.75)
    m_shirt = b.add_material("MAT_Shirt", shirt_color, metallic=0.08, roughness=0.7)
    m_pants = b.add_material("MAT_Pants", pants_color, metallic=0.08, roughness=0.75)
    m_shoe = b.add_material("MAT_Shoe", shoe_color, metallic=0.15, roughness=0.6)

    root = b.add_node("Armature_Root", (0.0, 0.0, 0.0))

    # 1. Hips (Pelvis) at y=0.92m
    hips_mesh = b.add_box_mesh("Mesh_Hips", (0.34, 0.18, 0.22), m_pants)
    hips = b.add_node("Hips", (0.0, 0.92, 0.0), mesh_idx=hips_mesh, parent_idx=root)

    # 2. Spine & Chest
    spine_mesh = b.add_box_mesh("Mesh_Spine", (0.32, 0.22, 0.20), m_shirt, offset=(0.0, 0.11, 0.0))
    spine = b.add_node("Spine", (0.0, 0.09, 0.0), mesh_idx=spine_mesh, parent_idx=hips)

    chest_mesh = b.add_box_mesh("Mesh_Chest", (0.38, 0.26, 0.22), m_shirt, offset=(0.0, 0.13, 0.0))
    chest = b.add_node("Chest", (0.0, 0.22, 0.0), mesh_idx=chest_mesh, parent_idx=spine)
    b.add_node("Socket_Backpack", (0.0, 0.14, -0.14), parent_idx=chest)

    # 3. Neck & Head (+ Hat/Mask sockets)
    neck_mesh = b.add_box_mesh("Mesh_Neck", (0.12, 0.08, 0.12), m_skin, offset=(0.0, 0.04, 0.0))
    neck = b.add_node("Neck", (0.0, 0.26, 0.0), mesh_idx=neck_mesh, parent_idx=chest)

    head_mesh = b.add_box_mesh("Mesh_Head", (0.24, 0.26, 0.24), m_skin, offset=(0.0, 0.13, 0.0))
    head = b.add_node("Head", (0.0, 0.08, 0.0), mesh_idx=head_mesh, parent_idx=neck)
    b.add_node("Socket_Hat", (0.0, 0.26, 0.0), parent_idx=head)
    b.add_node("Socket_Mask", (0.0, 0.13, 0.13), parent_idx=head)

    # 4. Left Arm Chain
    l_sh = b.add_node("LeftShoulder", (-0.21, 0.22, 0.0), parent_idx=chest)
    l_ua_mesh = b.add_box_mesh("Mesh_LeftUpperArm", (0.12, 0.26, 0.12), m_shirt, offset=(0.0, -0.13, 0.0))
    l_ua = b.add_node("LeftUpperArm", (-0.04, 0.0, 0.0), mesh_idx=l_ua_mesh, parent_idx=l_sh)
    l_la_mesh = b.add_box_mesh("Mesh_LeftLowerArm", (0.10, 0.24, 0.10), m_skin, offset=(0.0, -0.12, 0.0))
    l_la = b.add_node("LeftLowerArm", (0.0, -0.26, 0.0), mesh_idx=l_la_mesh, parent_idx=l_ua)
    l_hand_mesh = b.add_box_mesh("Mesh_LeftHand", (0.09, 0.10, 0.05), m_skin, offset=(0.0, -0.05, 0.0))
    l_hand = b.add_node("LeftHand", (0.0, -0.24, 0.0), mesh_idx=l_hand_mesh, parent_idx=l_la)

    # 5. Right Arm Chain (+ WeaponSocket_R)
    r_sh = b.add_node("RightShoulder", (0.21, 0.22, 0.0), parent_idx=chest)
    r_ua_mesh = b.add_box_mesh("Mesh_RightUpperArm", (0.12, 0.26, 0.12), m_shirt, offset=(0.0, -0.13, 0.0))
    r_ua = b.add_node("RightUpperArm", (0.04, 0.0, 0.0), mesh_idx=r_ua_mesh, parent_idx=r_sh)
    r_la_mesh = b.add_box_mesh("Mesh_RightLowerArm", (0.10, 0.24, 0.10), m_skin, offset=(0.0, -0.12, 0.0))
    r_la = b.add_node("RightLowerArm", (0.0, -0.26, 0.0), mesh_idx=r_la_mesh, parent_idx=r_ua)
    r_hand_mesh = b.add_box_mesh("Mesh_RightHand", (0.09, 0.10, 0.05), m_skin, offset=(0.0, -0.05, 0.0))
    r_hand = b.add_node("RightHand", (0.0, -0.24, 0.0), mesh_idx=r_hand_mesh, parent_idx=r_la)
    b.add_node("Socket_Weapon_R", (0.0, -0.06, 0.04), parent_idx=r_hand)

    # 6. Left Leg Chain
    l_ul_mesh = b.add_box_mesh("Mesh_LeftUpperLeg", (0.15, 0.42, 0.15), m_pants, offset=(0.0, -0.21, 0.0))
    l_ul = b.add_node("LeftUpperLeg", (-0.10, -0.06, 0.0), mesh_idx=l_ul_mesh, parent_idx=hips)
    l_ll_mesh = b.add_box_mesh("Mesh_LeftLowerLeg", (0.13, 0.40, 0.13), m_pants, offset=(0.0, -0.20, 0.0))
    l_ll = b.add_node("LeftLowerLeg", (0.0, -0.42, 0.0), mesh_idx=l_ll_mesh, parent_idx=l_ul)
    l_ft_mesh = b.add_box_mesh("Mesh_LeftFoot", (0.14, 0.08, 0.24), m_shoe, offset=(0.0, -0.04, 0.05))
    l_ft = b.add_node("LeftFoot", (0.0, -0.40, 0.0), mesh_idx=l_ft_mesh, parent_idx=l_ll)

    # 7. Right Leg Chain
    r_ul_mesh = b.add_box_mesh("Mesh_RightUpperLeg", (0.15, 0.42, 0.15), m_pants, offset=(0.0, -0.21, 0.0))
    r_ul = b.add_node("RightUpperLeg", (0.10, -0.06, 0.0), mesh_idx=r_ul_mesh, parent_idx=hips)
    r_ll_mesh = b.add_box_mesh("Mesh_RightLowerLeg", (0.13, 0.40, 0.13), m_pants, offset=(0.0, -0.20, 0.0))
    r_ll = b.add_node("RightLowerLeg", (0.0, -0.42, 0.0), mesh_idx=r_ll_mesh, parent_idx=r_ul)
    r_ft_mesh = b.add_box_mesh("Mesh_RightFoot", (0.14, 0.08, 0.24), m_shoe, offset=(0.0, -0.04, 0.05))
    r_ft = b.add_node("RightFoot", (0.0, -0.40, 0.0), mesh_idx=r_ft_mesh, parent_idx=r_ll)

    # --- 19 EMBEDDED HUMANOID SKELETAL ANIMATION CLIPS ---
    # 1. Idle_Breathe (2.0s loop)
    b.add_animation(
        "Idle_Breathe",
        [
            {"node": hips, "path": "translation", "times": [0.0, 1.0, 2.0], "values": [(0.0, 0.92, 0.0), (0.0, 0.905, 0.0), (0.0, 0.92, 0.0)]},
            {"node": chest, "path": "rotation", "times": [0.0, 1.0, 2.0], "values": [euler_to_quat(0, 0, 0), euler_to_quat(-3, 1.5, 0), euler_to_quat(0, 0, 0)]},
            {"node": head, "path": "rotation", "times": [0.0, 0.65, 1.35, 2.0], "values": [euler_to_quat(0, 0, 0), euler_to_quat(2, 6, 0), euler_to_quat(-1, -6, 0), euler_to_quat(0, 0, 0)]},
            {"node": l_ua, "path": "rotation", "times": [0.0, 1.0, 2.0], "values": [euler_to_quat(2, 0, 3), euler_to_quat(-2, 0, 5), euler_to_quat(2, 0, 3)]},
            {"node": r_ua, "path": "rotation", "times": [0.0, 1.0, 2.0], "values": [euler_to_quat(-2, 0, -3), euler_to_quat(2, 0, -5), euler_to_quat(-2, 0, -3)]},
        ],
    )

    # Helper for gait cycles (Walk, Run, Sprint)
    def add_gait_clip(clip_name: str, dur: float, leg_deg: float, knee_deg: float, arm_deg: float, elbow_deg: float, bob: float, torso_lean: float) -> None:
        t0, t1, t2, t3, t4 = 0.0, dur * 0.25, dur * 0.5, dur * 0.75, dur
        b.add_animation(
            clip_name,
            [
                {"node": hips, "path": "translation", "times": [t0, t1, t2, t3, t4], "values": [(0.0, 0.92, 0.0), (0.0, 0.92 + bob, 0.0), (0.0, 0.92, 0.0), (0.0, 0.92 + bob, 0.0), (0.0, 0.92, 0.0)]},
                {"node": spine, "path": "rotation", "times": [t0, t1, t2, t3, t4], "values": [euler_to_quat(torso_lean, -4, 0), euler_to_quat(torso_lean, 0, 0), euler_to_quat(torso_lean, 4, 0), euler_to_quat(torso_lean, 0, 0), euler_to_quat(torso_lean, -4, 0)]},
                {"node": l_ul, "path": "rotation", "times": [t0, t1, t2, t3, t4], "values": [euler_to_quat(-leg_deg, 0, 0), euler_to_quat(0, 0, 0), euler_to_quat(leg_deg, 0, 0), euler_to_quat(0, 0, 0), euler_to_quat(-leg_deg, 0, 0)]},
                {"node": r_ul, "path": "rotation", "times": [t0, t1, t2, t3, t4], "values": [euler_to_quat(leg_deg, 0, 0), euler_to_quat(0, 0, 0), euler_to_quat(-leg_deg, 0, 0), euler_to_quat(0, 0, 0), euler_to_quat(leg_deg, 0, 0)]},
                {"node": l_ll, "path": "rotation", "times": [t0, t1, t2, t3, t4], "values": [euler_to_quat(10, 0, 0), euler_to_quat(knee_deg, 0, 0), euler_to_quat(5, 0, 0), euler_to_quat(15, 0, 0), euler_to_quat(10, 0, 0)]},
                {"node": r_ll, "path": "rotation", "times": [t0, t1, t2, t3, t4], "values": [euler_to_quat(5, 0, 0), euler_to_quat(15, 0, 0), euler_to_quat(10, 0, 0), euler_to_quat(knee_deg, 0, 0), euler_to_quat(5, 0, 0)]},
                {"node": l_ua, "path": "rotation", "times": [t0, t1, t2, t3, t4], "values": [euler_to_quat(arm_deg, 0, 0), euler_to_quat(0, 0, 0), euler_to_quat(-arm_deg, 0, 0), euler_to_quat(0, 0, 0), euler_to_quat(arm_deg, 0, 0)]},
                {"node": r_ua, "path": "rotation", "times": [t0, t1, t2, t3, t4], "values": [euler_to_quat(-arm_deg, 0, 0), euler_to_quat(0, 0, 0), euler_to_quat(arm_deg, 0, 0), euler_to_quat(0, 0, 0), euler_to_quat(-arm_deg, 0, 0)]},
                {"node": l_la, "path": "rotation", "times": [t0, t2, t4], "values": [euler_to_quat(-elbow_deg, 0, 0), euler_to_quat(-elbow_deg * 0.6, 0, 0), euler_to_quat(-elbow_deg, 0, 0)]},
                {"node": r_la, "path": "rotation", "times": [t0, t2, t4], "values": [euler_to_quat(-elbow_deg * 0.6, 0, 0), euler_to_quat(-elbow_deg, 0, 0), euler_to_quat(-elbow_deg * 0.6, 0, 0)]},
            ],
        )

    # 2. Walk_Cycle (1.0s), 3. Run_Cycle (0.7s), 4. Sprint_Cycle (0.5s)
    add_gait_clip("Walk_Cycle", 1.0, leg_deg=28, knee_deg=35, arm_deg=22, elbow_deg=20, bob=0.03, torso_lean=4)
    add_gait_clip("Run_Cycle", 0.68, leg_deg=48, knee_deg=65, arm_deg=45, elbow_deg=55, bob=0.06, torso_lean=12)
    add_gait_clip("Sprint_Cycle", 0.48, leg_deg=62, knee_deg=82, arm_deg=60, elbow_deg=75, bob=0.08, torso_lean=18)

    # 5. Crouch_Idle (1.6s)
    b.add_animation(
        "Crouch_Idle",
        [
            {"node": hips, "path": "translation", "times": [0.0, 0.8, 1.6], "values": [(0.0, 0.62, 0.0), (0.0, 0.60, 0.0), (0.0, 0.62, 0.0)]},
            {"node": spine, "path": "rotation", "times": [0.0, 0.8, 1.6], "values": [euler_to_quat(22, 0, 0), euler_to_quat(25, 0, 0), euler_to_quat(22, 0, 0)]},
            {"node": l_ul, "path": "rotation", "times": [0.0, 1.6], "values": [euler_to_quat(-55, 0, 0), euler_to_quat(-55, 0, 0)]},
            {"node": r_ul, "path": "rotation", "times": [0.0, 1.6], "values": [euler_to_quat(-55, 0, 0), euler_to_quat(-55, 0, 0)]},
            {"node": l_ll, "path": "rotation", "times": [0.0, 1.6], "values": [euler_to_quat(75, 0, 0), euler_to_quat(75, 0, 0)]},
            {"node": r_ll, "path": "rotation", "times": [0.0, 1.6], "values": [euler_to_quat(75, 0, 0), euler_to_quat(75, 0, 0)]},
        ],
    )

    # 6. Crouch_Walk (1.1s)
    b.add_animation(
        "Crouch_Walk",
        [
            {"node": hips, "path": "translation", "times": [0.0, 0.55, 1.1], "values": [(0.0, 0.62, 0.0), (0.0, 0.65, 0.0), (0.0, 0.62, 0.0)]},
            {"node": spine, "path": "rotation", "times": [0.0, 1.1], "values": [euler_to_quat(24, 0, 0), euler_to_quat(24, 0, 0)]},
            {"node": l_ul, "path": "rotation", "times": [0.0, 0.55, 1.1], "values": [euler_to_quat(-70, 0, 0), euler_to_quat(-35, 0, 0), euler_to_quat(-70, 0, 0)]},
            {"node": r_ul, "path": "rotation", "times": [0.0, 0.55, 1.1], "values": [euler_to_quat(-35, 0, 0), euler_to_quat(-70, 0, 0), euler_to_quat(-35, 0, 0)]},
            {"node": l_ll, "path": "rotation", "times": [0.0, 0.55, 1.1], "values": [euler_to_quat(80, 0, 0), euler_to_quat(55, 0, 0), euler_to_quat(80, 0, 0)]},
            {"node": r_ll, "path": "rotation", "times": [0.0, 0.55, 1.1], "values": [euler_to_quat(55, 0, 0), euler_to_quat(80, 0, 0), euler_to_quat(55, 0, 0)]},
        ],
    )

    # 7. Jump_Takeoff (0.45s), 8. Fall_AirLoop (0.8s), 9. Land_Recovery (0.4s)
    b.add_animation(
        "Jump_Takeoff",
        [
            {"node": hips, "path": "translation", "times": [0.0, 0.15, 0.45], "values": [(0.0, 0.92, 0.0), (0.0, 0.72, 0.0), (0.0, 1.25, 0.0)]},
            {"node": l_ul, "path": "rotation", "times": [0.0, 0.15, 0.45], "values": [euler_to_quat(0, 0, 0), euler_to_quat(-45, 0, 0), euler_to_quat(-15, 0, 0)]},
            {"node": r_ul, "path": "rotation", "times": [0.0, 0.15, 0.45], "values": [euler_to_quat(0, 0, 0), euler_to_quat(-45, 0, 0), euler_to_quat(20, 0, 0)]},
            {"node": l_ua, "path": "rotation", "times": [0.0, 0.15, 0.45], "values": [euler_to_quat(0, 0, 0), euler_to_quat(35, 0, 0), euler_to_quat(-110, 0, 15)]},
            {"node": r_ua, "path": "rotation", "times": [0.0, 0.15, 0.45], "values": [euler_to_quat(0, 0, 0), euler_to_quat(35, 0, 0), euler_to_quat(-110, 0, -15)]},
        ],
    )
    b.add_animation(
        "Fall_AirLoop",
        [
            {"node": l_ua, "path": "rotation", "times": [0.0, 0.4, 0.8], "values": [euler_to_quat(-100, 0, 25), euler_to_quat(-125, 0, 35), euler_to_quat(-100, 0, 25)]},
            {"node": r_ua, "path": "rotation", "times": [0.0, 0.4, 0.8], "values": [euler_to_quat(-125, 0, -35), euler_to_quat(-100, 0, -25), euler_to_quat(-125, 0, -35)]},
            {"node": l_ul, "path": "rotation", "times": [0.0, 0.4, 0.8], "values": [euler_to_quat(-25, 0, 0), euler_to_quat(15, 0, 0), euler_to_quat(-25, 0, 0)]},
            {"node": r_ul, "path": "rotation", "times": [0.0, 0.4, 0.8], "values": [euler_to_quat(15, 0, 0), euler_to_quat(-25, 0, 0), euler_to_quat(15, 0, 0)]},
        ],
    )
    b.add_animation(
        "Land_Recovery",
        [
            {"node": hips, "path": "translation", "times": [0.0, 0.15, 0.4], "values": [(0.0, 0.92, 0.0), (0.0, 0.68, 0.0), (0.0, 0.92, 0.0)]},
            {"node": spine, "path": "rotation", "times": [0.0, 0.15, 0.4], "values": [euler_to_quat(8, 0, 0), euler_to_quat(25, 0, 0), euler_to_quat(0, 0, 0)]},
            {"node": l_ll, "path": "rotation", "times": [0.0, 0.15, 0.4], "values": [euler_to_quat(15, 0, 0), euler_to_quat(65, 0, 0), euler_to_quat(0, 0, 0)]},
            {"node": r_ll, "path": "rotation", "times": [0.0, 0.15, 0.4], "values": [euler_to_quat(15, 0, 0), euler_to_quat(65, 0, 0), euler_to_quat(0, 0, 0)]},
        ],
    )

    # 10. Aim_TwoHand_Rifle (1.5s), 11. Aim_OneHand_Pistol (1.5s), 12. Shoot_Recoil (0.25s), 13. Reload_Weapon (1.4s)
    b.add_animation(
        "Aim_TwoHand_Rifle",
        [
            {"node": chest, "path": "rotation", "times": [0.0, 0.75, 1.5], "values": [euler_to_quat(0, 18, 0), euler_to_quat(-2, 18, 0), euler_to_quat(0, 18, 0)]},
            {"node": r_ua, "path": "rotation", "times": [0.0, 1.5], "values": [euler_to_quat(-75, -15, 0), euler_to_quat(-75, -15, 0)]},
            {"node": r_la, "path": "rotation", "times": [0.0, 1.5], "values": [euler_to_quat(-25, 0, 0), euler_to_quat(-25, 0, 0)]},
            {"node": l_ua, "path": "rotation", "times": [0.0, 1.5], "values": [euler_to_quat(-68, 32, 0), euler_to_quat(-68, 32, 0)]},
            {"node": l_la, "path": "rotation", "times": [0.0, 1.5], "values": [euler_to_quat(-35, 0, 0), euler_to_quat(-35, 0, 0)]},
        ],
    )
    b.add_animation(
        "Aim_OneHand_Pistol",
        [
            {"node": r_ua, "path": "rotation", "times": [0.0, 0.75, 1.5], "values": [euler_to_quat(-88, 0, 0), euler_to_quat(-90, 0, 0), euler_to_quat(-88, 0, 0)]},
            {"node": r_la, "path": "rotation", "times": [0.0, 1.5], "values": [euler_to_quat(-5, 0, 0), euler_to_quat(-5, 0, 0)]},
        ],
    )
    b.add_animation(
        "Shoot_Recoil",
        [
            {"node": chest, "path": "rotation", "times": [0.0, 0.06, 0.25], "values": [euler_to_quat(0, 15, 0), euler_to_quat(-10, 15, 0), euler_to_quat(0, 15, 0)]},
            {"node": r_ua, "path": "rotation", "times": [0.0, 0.06, 0.25], "values": [euler_to_quat(-80, -10, 0), euler_to_quat(-98, -10, 0), euler_to_quat(-80, -10, 0)]},
            {"node": r_la, "path": "rotation", "times": [0.0, 0.06, 0.25], "values": [euler_to_quat(-15, 0, 0), euler_to_quat(-32, 0, 0), euler_to_quat(-15, 0, 0)]},
        ],
    )
    b.add_animation(
        "Reload_Weapon",
        [
            {"node": r_ua, "path": "rotation", "times": [0.0, 0.4, 0.9, 1.4], "values": [euler_to_quat(-75, -15, 0), euler_to_quat(-55, -25, 0), euler_to_quat(-65, -20, 0), euler_to_quat(-75, -15, 0)]},
            {"node": l_ua, "path": "rotation", "times": [0.0, 0.35, 0.7, 1.05, 1.4], "values": [euler_to_quat(-68, 32, 0), euler_to_quat(-20, 10, 0), euler_to_quat(-72, 35, 0), euler_to_quat(-82, 25, 0), euler_to_quat(-68, 32, 0)]},
            {"node": l_la, "path": "rotation", "times": [0.0, 0.35, 0.7, 1.4], "values": [euler_to_quat(-35, 0, 0), euler_to_quat(-75, 0, 0), euler_to_quat(-45, 0, 0), euler_to_quat(-35, 0, 0)]},
        ],
    )

    # 14. Melee_Swing (0.55s)
    b.add_animation(
        "Melee_Swing",
        [
            {"node": chest, "path": "rotation", "times": [0.0, 0.18, 0.34, 0.55], "values": [euler_to_quat(0, 0, 0), euler_to_quat(-8, -35, 0), euler_to_quat(15, 42, 0), euler_to_quat(0, 0, 0)]},
            {"node": r_ua, "path": "rotation", "times": [0.0, 0.18, 0.34, 0.55], "values": [euler_to_quat(0, 0, 0), euler_to_quat(-135, -30, 0), euler_to_quat(-35, 45, 0), euler_to_quat(0, 0, 0)]},
            {"node": r_la, "path": "rotation", "times": [0.0, 0.18, 0.34, 0.55], "values": [euler_to_quat(-20, 0, 0), euler_to_quat(-65, 0, 0), euler_to_quat(-10, 0, 0), euler_to_quat(-20, 0, 0)]},
        ],
    )

    # 15. Drive_Seated (1.6s loop)
    b.add_animation(
        "Drive_Seated",
        [
            {"node": hips, "path": "translation", "times": [0.0, 1.6], "values": [(0.0, 0.52, 0.0), (0.0, 0.52, 0.0)]},
            {"node": l_ul, "path": "rotation", "times": [0.0, 1.6], "values": [euler_to_quat(-82, 0, 0), euler_to_quat(-82, 0, 0)]},
            {"node": r_ul, "path": "rotation", "times": [0.0, 1.6], "values": [euler_to_quat(-82, 0, 0), euler_to_quat(-82, 0, 0)]},
            {"node": l_ll, "path": "rotation", "times": [0.0, 1.6], "values": [euler_to_quat(75, 0, 0), euler_to_quat(75, 0, 0)]},
            {"node": r_ll, "path": "rotation", "times": [0.0, 1.6], "values": [euler_to_quat(75, 0, 0), euler_to_quat(75, 0, 0)]},
            {"node": l_ua, "path": "rotation", "times": [0.0, 0.5, 1.1, 1.6], "values": [euler_to_quat(-65, 15, 0), euler_to_quat(-75, 15, 0), euler_to_quat(-55, 15, 0), euler_to_quat(-65, 15, 0)]},
            {"node": r_ua, "path": "rotation", "times": [0.0, 0.5, 1.1, 1.6], "values": [euler_to_quat(-65, -15, 0), euler_to_quat(-55, -15, 0), euler_to_quat(-75, -15, 0), euler_to_quat(-65, -15, 0)]},
        ],
    )

    # 16. Hit_Stagger (0.45s) & 17. Death_Collapse (1.1s)
    b.add_animation(
        "Hit_Stagger",
        [
            {"node": chest, "path": "rotation", "times": [0.0, 0.12, 0.45], "values": [euler_to_quat(0, 0, 0), euler_to_quat(-28, -15, 8), euler_to_quat(0, 0, 0)]},
            {"node": head, "path": "rotation", "times": [0.0, 0.12, 0.45], "values": [euler_to_quat(0, 0, 0), euler_to_quat(-22, 12, 0), euler_to_quat(0, 0, 0)]},
        ],
    )
    b.add_animation(
        "Death_Collapse",
        [
            {"node": hips, "path": "translation", "times": [0.0, 0.45, 1.1], "values": [(0.0, 0.92, 0.0), (0.0, 0.48, -0.15), (0.0, 0.14, -0.45)]},
            {"node": hips, "path": "rotation", "times": [0.0, 0.45, 1.1], "values": [euler_to_quat(0, 0, 0), euler_to_quat(-35, 0, 0), euler_to_quat(-88, 0, 0)]},
            {"node": l_ua, "path": "rotation", "times": [0.0, 1.1], "values": [euler_to_quat(0, 0, 0), euler_to_quat(-45, 0, 65)]},
            {"node": r_ua, "path": "rotation", "times": [0.0, 1.1], "values": [euler_to_quat(0, 0, 0), euler_to_quat(-45, 0, -65)]},
        ],
    )

    # 18. Emote_Dance (2.0s loop) & 19. Emote_Laugh (1.6s loop)
    b.add_animation(
        "Emote_Dance",
        [
            {"node": hips, "path": "translation", "times": [0.0, 0.5, 1.0, 1.5, 2.0], "values": [(0.0, 0.92, 0.0), (-0.08, 0.84, 0.0), (0.0, 0.94, 0.0), (0.08, 0.84, 0.0), (0.0, 0.92, 0.0)]},
            {"node": chest, "path": "rotation", "times": [0.0, 0.5, 1.0, 1.5, 2.0], "values": [euler_to_quat(0, 0, 0), euler_to_quat(5, -18, 10), euler_to_quat(-5, 0, 0), euler_to_quat(5, 18, -10), euler_to_quat(0, 0, 0)]},
            {"node": l_ua, "path": "rotation", "times": [0.0, 0.5, 1.0, 1.5, 2.0], "values": [euler_to_quat(-120, 0, 30), euler_to_quat(-60, 0, 45), euler_to_quat(-135, 0, 20), euler_to_quat(-60, 0, 45), euler_to_quat(-120, 0, 30)]},
            {"node": r_ua, "path": "rotation", "times": [0.0, 0.5, 1.0, 1.5, 2.0], "values": [euler_to_quat(-60, 0, -45), euler_to_quat(-135, 0, -20), euler_to_quat(-60, 0, -45), euler_to_quat(-120, 0, -30), euler_to_quat(-60, 0, -45)]},
        ],
    )
    b.add_animation(
        "Emote_Laugh",
        [
            {"node": chest, "path": "rotation", "times": [0.0, 0.2, 0.4, 0.6, 0.8, 1.0, 1.2, 1.4, 1.6], "values": [
                euler_to_quat(0, 0, 0), euler_to_quat(-14, 0, 0), euler_to_quat(-6, 0, 0),
                euler_to_quat(-16, 0, 0), euler_to_quat(-5, 0, 0), euler_to_quat(-15, 0, 0),
                euler_to_quat(-6, 0, 0), euler_to_quat(-12, 0, 0), euler_to_quat(0, 0, 0),
            ]},
            {"node": head, "path": "rotation", "times": [0.0, 0.4, 0.8, 1.2, 1.6], "values": [euler_to_quat(0, 0, 0), euler_to_quat(-18, 5, 0), euler_to_quat(-8, -5, 0), euler_to_quat(-18, 0, 0), euler_to_quat(0, 0, 0)]},
        ],
    )

    return b.to_glb_bytes()


def build_articulated_vehicle_glb(
    veh_id: str,
    body_color: tuple[float, float, float, float],
    dims: tuple[float, float, float],
    vtype: str = "car",
) -> bytes:
    """Builds an articulated vehicle .glb with Chassis, Doors, SteeringWheel,
    4 rotating/steering Wheels, optional Rotor/Turret, and 6 embedded glTF 2.0 animations."""
    b = GlbBuilder(veh_id)
    m_body = b.add_material(f"MAT_{veh_id}_Body", body_color, metallic=0.35, roughness=0.4)
    m_glass = b.add_material("MAT_Glass", (0.16, 0.22, 0.28, 1.0), metallic=0.8, roughness=0.15)
    m_tire = b.add_material("MAT_Tire", (0.12, 0.12, 0.13, 1.0), metallic=0.05, roughness=0.85)
    m_metal = b.add_material("MAT_Metal", (0.28, 0.30, 0.32, 1.0), metallic=0.65, roughness=0.35)

    w, h, length = dims
    root = b.add_node(f"{veh_id}_Root", (0.0, 0.0, 0.0))

    chassis_mesh = b.add_box_mesh("Mesh_Chassis", (w, h * 0.55, length), m_body, offset=(0.0, h * 0.28, 0.0))
    chassis = b.add_node("Chassis", (0.0, 0.35, 0.0), mesh_idx=chassis_mesh, parent_idx=root)

    cabin_mesh = b.add_box_mesh("Mesh_Cabin", (w * 0.86, h * 0.42, length * 0.48), m_glass, offset=(0.0, h * 0.72, -length * 0.04))
    b.add_node("Cabin_Glass", (0.0, 0.0, 0.0), mesh_idx=cabin_mesh, parent_idx=chassis)

    # Doors & Steering Wheel
    door_mesh = b.add_box_mesh("Mesh_Door", (0.08, h * 0.45, length * 0.28), m_body, offset=(0.0, 0.0, -length * 0.14))
    door_l = b.add_node("Door_L", (-w * 0.5, h * 0.3, length * 0.15), mesh_idx=door_mesh, parent_idx=chassis)
    door_r = b.add_node("Door_R", (w * 0.5, h * 0.3, length * 0.15), mesh_idx=door_mesh, parent_idx=chassis)

    steer_mesh = b.add_box_mesh("Mesh_SteeringWheel", (0.36, 0.36, 0.06), m_metal)
    steer = b.add_node("SteeringWheel", (-w * 0.24, h * 0.52, length * 0.18), mesh_idx=steer_mesh, parent_idx=chassis)

    # 4 Wheels (with steer pivots on front wheels)
    wheel_mesh = b.add_box_mesh("Mesh_Wheel", (0.26, 0.68, 0.68), m_tire)
    wx = w * 0.5
    wz_f = length * 0.33
    wz_r = -length * 0.33
    fl_steer = b.add_node("Wheel_FL_Steer", (-wx, 0.34, wz_f), parent_idx=root)
    fl = b.add_node("Wheel_FL", (0.0, 0.0, 0.0), mesh_idx=wheel_mesh, parent_idx=fl_steer)
    fr_steer = b.add_node("Wheel_FR_Steer", (wx, 0.34, wz_f), parent_idx=root)
    fr = b.add_node("Wheel_FR", (0.0, 0.0, 0.0), mesh_idx=wheel_mesh, parent_idx=fr_steer)
    rl = b.add_node("Wheel_RL", (-wx, 0.34, wz_r), mesh_idx=wheel_mesh, parent_idx=root)
    rr = b.add_node("Wheel_RR", (wx, 0.34, wz_r), mesh_idx=wheel_mesh, parent_idx=root)

    # Special articulated node (Rotor for helicopter, Turret for military)
    special_mesh = b.add_box_mesh(
        "Mesh_Special",
        (6.5, 0.06, 0.35) if vtype == "heli" else (w * 0.55, 0.42, length * 0.45),
        m_metal,
    )
    special_node = b.add_node("Special_Articulation", (0.0, h * 0.98, 0.0), mesh_idx=special_mesh, parent_idx=chassis)

    # --- 6 VEHICLE ANIMATIONS ---
    b.add_animation(
        "Idle_EngineVibration",
        [
            {"node": chassis, "path": "translation", "times": [0.0, 0.1, 0.2, 0.3, 0.4], "values": [(0.0, 0.35, 0.0), (0.0, 0.356, 0.0), (0.0, 0.348, 0.0), (0.0, 0.355, 0.0), (0.0, 0.35, 0.0)]},
        ],
    )
    spin_times = [0.0, 0.25, 0.5, 0.75, 1.0]
    spin_quats = [euler_to_quat(0, 0, 0), euler_to_quat(90, 0, 0), euler_to_quat(180, 0, 0), euler_to_quat(270, 0, 0), euler_to_quat(360, 0, 0)]
    b.add_animation(
        "Drive_WheelsSpin",
        [{"node": w_node, "path": "rotation", "times": spin_times, "values": spin_quats} for w_node in (fl, fr, rl, rr)],
    )
    b.add_animation(
        "Steer_LeftRight",
        [
            {"node": fl_steer, "path": "rotation", "times": [0.0, 0.5, 1.5, 2.0], "values": [euler_to_quat(0, 0, 0), euler_to_quat(0, -32, 0), euler_to_quat(0, 32, 0), euler_to_quat(0, 0, 0)]},
            {"node": fr_steer, "path": "rotation", "times": [0.0, 0.5, 1.5, 2.0], "values": [euler_to_quat(0, 0, 0), euler_to_quat(0, -32, 0), euler_to_quat(0, 32, 0), euler_to_quat(0, 0, 0)]},
            {"node": steer, "path": "rotation", "times": [0.0, 0.5, 1.5, 2.0], "values": [euler_to_quat(0, 0, 0), euler_to_quat(0, 0, 75), euler_to_quat(0, 0, -75), euler_to_quat(0, 0, 0)]},
        ],
    )
    b.add_animation(
        "Door_OpenClose",
        [
            {"node": door_l, "path": "rotation", "times": [0.0, 0.6, 1.4, 2.0], "values": [euler_to_quat(0, 0, 0), euler_to_quat(0, 68, 0), euler_to_quat(0, 68, 0), euler_to_quat(0, 0, 0)]},
            {"node": door_r, "path": "rotation", "times": [0.0, 0.6, 1.4, 2.0], "values": [euler_to_quat(0, 0, 0), euler_to_quat(0, -68, 0), euler_to_quat(0, -68, 0), euler_to_quat(0, 0, 0)]},
        ],
    )
    b.add_animation(
        "Damage_SuspensionBounce",
        [
            {"node": chassis, "path": "translation", "times": [0.0, 0.15, 0.35, 0.6], "values": [(0.0, 0.35, 0.0), (0.0, 0.22, 0.0), (0.0, 0.42, 0.0), (0.0, 0.35, 0.0)]},
            {"node": chassis, "path": "rotation", "times": [0.0, 0.15, 0.35, 0.6], "values": [euler_to_quat(0, 0, 0), euler_to_quat(6, 0, -4), euler_to_quat(-4, 0, 3), euler_to_quat(0, 0, 0)]},
        ],
    )
    b.add_animation(
        "Special_RotorOrTurret",
        [
            {
                "node": special_node,
                "path": "rotation",
                "times": [0.0, 0.25, 0.5, 0.75, 1.0],
                "values": [euler_to_quat(0, 0, 0), euler_to_quat(0, 90, 0), euler_to_quat(0, 180, 0), euler_to_quat(0, 270, 0), euler_to_quat(0, 360, 0)],
            }
        ],
    )
    return b.to_glb_bytes()


def build_articulated_weapon_glb(
    wpn_id: str,
    primary_color: tuple[float, float, float, float],
    accent_color: tuple[float, float, float, float],
    dims: tuple[float, float, float] = (0.08, 0.22, 0.68),
) -> bytes:
    """Builds an articulated weapon .glb with Receiver, Slide_Bolt, Magazine, Trigger,
    MuzzleSocket, and 4 embedded glTF 2.0 animations."""
    b = GlbBuilder(wpn_id)
    m_main = b.add_material(f"MAT_{wpn_id}_Main", primary_color, metallic=0.65, roughness=0.35)
    m_acc = b.add_material(f"MAT_{wpn_id}_Accent", accent_color, metallic=0.25, roughness=0.6)

    w, h, length = dims
    root = b.add_node(f"{wpn_id}_Root", (0.0, 0.0, 0.0))

    rec_mesh = b.add_box_mesh("Mesh_Receiver", (w, h * 0.55, length), m_main, offset=(0.0, h * 0.2, length * 0.15))
    receiver = b.add_node("Receiver", (0.0, 0.0, 0.0), mesh_idx=rec_mesh, parent_idx=root)

    slide_mesh = b.add_box_mesh("Mesh_SlideBolt", (w * 0.92, h * 0.28, length * 0.55), m_main)
    slide = b.add_node("Slide_Bolt", (0.0, h * 0.45, length * 0.15), mesh_idx=slide_mesh, parent_idx=receiver)

    mag_mesh = b.add_box_mesh("Mesh_Magazine", (w * 0.75, h * 0.85, length * 0.18), m_acc, offset=(0.0, -h * 0.4, 0.0))
    mag = b.add_node("Magazine", (0.0, 0.0, length * 0.12), mesh_idx=mag_mesh, parent_idx=receiver)

    trig_mesh = b.add_box_mesh("Mesh_Trigger", (w * 0.35, h * 0.22, length * 0.08), m_acc)
    trig = b.add_node("Trigger", (0.0, -h * 0.05, -length * 0.05), mesh_idx=trig_mesh, parent_idx=receiver)

    b.add_node("Socket_Muzzle", (0.0, h * 0.32, length * 0.65), parent_idx=receiver)

    # --- 4 WEAPON ANIMATIONS ---
    b.add_animation(
        "Idle_Sway",
        [
            {"node": receiver, "path": "rotation", "times": [0.0, 0.8, 1.6], "values": [euler_to_quat(0, 0, 0), euler_to_quat(1.5, -1.5, 0), euler_to_quat(0, 0, 0)]},
        ],
    )
    b.add_animation(
        "Fire_SlideBlowback",
        [
            {"node": slide, "path": "translation", "times": [0.0, 0.04, 0.14], "values": [(0.0, h * 0.45, length * 0.15), (0.0, h * 0.45, length * 0.02), (0.0, h * 0.45, length * 0.15)]},
            {"node": trig, "path": "rotation", "times": [0.0, 0.04, 0.14], "values": [euler_to_quat(0, 0, 0), euler_to_quat(28, 0, 0), euler_to_quat(0, 0, 0)]},
            {"node": receiver, "path": "rotation", "times": [0.0, 0.05, 0.18], "values": [euler_to_quat(0, 0, 0), euler_to_quat(-12, 0, 0), euler_to_quat(0, 0, 0)]},
        ],
    )
    b.add_animation(
        "Reload_MagOutIn",
        [
            {"node": mag, "path": "translation", "times": [0.0, 0.4, 0.8, 1.2, 1.5], "values": [(0.0, 0.0, length * 0.12), (0.0, -0.35, length * 0.12), (0.0, -0.35, length * 0.12), (0.0, 0.0, length * 0.12), (0.0, 0.0, length * 0.12)]},
            {"node": slide, "path": "translation", "times": [0.0, 1.2, 1.35, 1.5], "values": [(0.0, h * 0.45, length * 0.15), (0.0, h * 0.45, length * 0.15), (0.0, h * 0.45, length * 0.02), (0.0, h * 0.45, length * 0.15)]},
        ],
    )
    b.add_animation(
        "Melee_Or_Inspect",
        [
            {"node": receiver, "path": "rotation", "times": [0.0, 0.3, 0.7, 1.1], "values": [euler_to_quat(0, 0, 0), euler_to_quat(15, 35, -20), euler_to_quat(-10, -35, 15), euler_to_quat(0, 0, 0)]},
        ],
    )
    return b.to_glb_bytes()


def build_articulated_prop_glb(
    prp_id: str,
    color: tuple[float, float, float, float],
    dims: tuple[float, float, float],
) -> bytes:
    """Builds an articulated interactive 3D prop .glb with Base, MovingPart, and 3 animations."""
    b = GlbBuilder(prp_id)
    m_base = b.add_material(f"MAT_{prp_id}_Base", color, metallic=0.3, roughness=0.55)
    m_part = b.add_material(f"MAT_{prp_id}_Moving", (0.22, 0.24, 0.26, 1.0), metallic=0.6, roughness=0.35)

    w, h, d = dims
    root = b.add_node(f"{prp_id}_Root", (0.0, 0.0, 0.0))
    base_mesh = b.add_box_mesh("Mesh_Base", (w, h, d), m_base, offset=(0.0, h * 0.5, 0.0))
    base_node = b.add_node("Prop_Base", (0.0, 0.0, 0.0), mesh_idx=base_mesh, parent_idx=root)

    part_mesh = b.add_box_mesh("Mesh_MovingPart", (w * 0.75, h * 0.25, d * 0.75), m_part)
    moving_node = b.add_node("Prop_MovingPart", (0.0, h * 0.85, 0.0), mesh_idx=part_mesh, parent_idx=base_node)

    b.add_animation(
        "Prop_Active_SpinOrLoop",
        [
            {"node": moving_node, "path": "rotation", "times": [0.0, 0.25, 0.5, 0.75, 1.0], "values": [euler_to_quat(0, 0, 0), euler_to_quat(0, 90, 0), euler_to_quat(0, 180, 0), euler_to_quat(0, 270, 0), euler_to_quat(0, 360, 0)]},
        ],
    )
    b.add_animation(
        "Prop_OpenClose",
        [
            {"node": moving_node, "path": "translation", "times": [0.0, 0.6, 1.2], "values": [(0.0, h * 0.85, 0.0), (0.0, h * 1.65, 0.0), (0.0, h * 0.85, 0.0)]},
        ],
    )
    b.add_animation(
        "Prop_HitReaction",
        [
            {"node": base_node, "path": "rotation", "times": [0.0, 0.1, 0.25, 0.45], "values": [euler_to_quat(0, 0, 0), euler_to_quat(8, 0, -6), euler_to_quat(-4, 0, 3), euler_to_quat(0, 0, 0)]},
        ],
    )
    return b.to_glb_bytes()


def generate_3d_prompt_entry(item: dict[str, Any]) -> dict[str, Any]:
    """Builds a tailored per-item 3D & Animation specification for each of the 185 items."""
    iid = int(item["id"])
    step = int(item["step"])
    name_vi = item.get("title") or item.get("name_vi") or f"Item {iid:03d}"
    step_dir = REPO_ROOT / "renders" / f"buoc_{step:02d}"
    out_fn = item.get("output_filename")
    matches = sorted(step_dir.glob(f"{iid:03d}*.webp"))
    if out_fn and (step_dir / out_fn).is_file():
        rel_webp = (step_dir / out_fn).relative_to(REPO_ROOT).as_posix()
        slug = Path(out_fn).stem[4:].strip().lower().replace(" ", "_")
    elif matches:
        rel_webp = matches[0].relative_to(REPO_ROOT).as_posix()
        slug = matches[0].stem[4:].strip().lower().replace(" ", "_")
    else:
        slug = item.get("slug") or f"item_{iid:03d}"
        rel_webp = f"renders/buoc_{step:02d}/{out_fn or f'{iid:03d}_{slug}.webp'}"

    # Classify into 3D asset category
    if 1 <= iid <= 61:
        cat = "character_modular_part_3d"
        target_glb = "Assets/Models/Characters/CHR_PlayerDude_Rigged.glb"
        bones = [
            "Hips", "Spine", "Chest", "Neck", "Head",
            "LeftShoulder", "LeftUpperArm", "LeftLowerArm", "LeftHand",
            "RightShoulder", "RightUpperArm", "RightLowerArm", "RightHand",
            "LeftUpperLeg", "LeftLowerLeg", "LeftFoot",
            "RightUpperLeg", "RightLowerLeg", "RightFoot",
            "Socket_Hat", "Socket_Mask", "Socket_Backpack", "Socket_Weapon_R",
        ]
        anims = [
            "Idle_Breathe", "Walk_Cycle", "Run_Cycle", "Sprint_Cycle",
            "Crouch_Idle", "Crouch_Walk", "Jump_Takeoff", "Fall_AirLoop", "Land_Recovery",
            "Aim_TwoHand_Rifle", "Aim_OneHand_Pistol", "Shoot_Recoil", "Reload_Weapon",
            "Melee_Swing", "Drive_Seated", "Hit_Stagger", "Death_Collapse",
            "Emote_Dance", "Emote_Laugh",
        ]
        prompt_3d = (
            f"3D game-ready modular character asset for '{name_vi}' ({slug}), extracted from reference {rel_webp}. "
            "Watertight low-poly 3D mesh (800-1800 triangles), stylized semi-realistic mobile URP PBR material "
            "(2048x2048 albedo, normal, metallic-roughness), rigged to standard 19-bone Unity Humanoid skeleton "
            "with origin at ground contact between feet (0,0,0), +Z forward, +Y up."
        )
        prompt_anim = (
            f"Bind '{name_vi}' to Unity Humanoid Avatar (19 bones) with 19 embedded glTF 2.0 skeletal animation clips "
            "(Idle, Walk, Run, Sprint, Crouch, Jump/Fall/Land, Aim/Shoot/Reload, Melee, Drive, Hit/Death, Dance/Laugh) "
            "plus runtime ProceduralWalker & IK blending."
        )
    elif (62 <= iid <= 116) or (684 <= iid <= 699):
        cat = "vehicle_articulated_3d"
        target_glb = "Assets/Models/Vehicles/VEH_Sedan.glb"
        bones = ["Chassis", "Cabin_Glass", "Door_L", "Door_R", "SteeringWheel", "Wheel_FL_Steer", "Wheel_FL", "Wheel_FR_Steer", "Wheel_FR", "Wheel_RL", "Wheel_RR", "Special_Articulation"]
        anims = ["Idle_EngineVibration", "Drive_WheelsSpin", "Steer_LeftRight", "Door_OpenClose", "Damage_SuspensionBounce", "Special_RotorOrTurret"]
        prompt_3d = (
            f"3D game-ready articulated vehicle/part mesh for '{name_vi}' ({slug}), reference {rel_webp}. "
            "Clean separated sub-meshes for Chassis, 4 Wheels, Left/Right Doors, Steering Wheel, and Glass windows. "
            "Mobile URP PBR material (albedo, metallic, roughness, normal), 2500-4500 triangles, pivot at ground center."
        )
        prompt_anim = (
            f"Articulated vehicle hierarchy for '{name_vi}': 4 wheel spin & front +/-32 deg steering, "
            "left/right 68 deg door open/close, engine idle vibration, suspension bounce, and turret/rotor spin."
        )
    elif 122 <= iid <= 291:
        cat = "weapon_or_equipment_3d"
        target_glb = "Assets/Models/Weapons/WPN_AK_Rifle.glb"
        bones = ["WeaponRoot", "Receiver", "Slide_Bolt", "Magazine", "Trigger", "Socket_Muzzle"]
        anims = ["Idle_Sway", "Fire_SlideBlowback", "Reload_MagOutIn", "Melee_Or_Inspect"]
        prompt_3d = (
            f"3D game-ready articulated weapon/attachment mesh for '{name_vi}' ({slug}), reference {rel_webp}. "
            "Separated moving sub-meshes for Receiver, Slide/Bolt, Detachable Magazine, Trigger, and Muzzle socket. "
            "PBR metallic-roughness gunmetal/polymer/wood textures, 1200-2800 triangles, grip pivot aligned to RightHand."
        )
        prompt_anim = (
            f"Weapon animation set for '{name_vi}': procedural aim sway, high-speed slide/bolt blowback on fire, "
            "magazine drop & re-insert + charging handle rack on reload, and melee/inspect motion."
        )
    elif (413 <= iid <= 466) or (731 <= iid <= 745):
        cat = "vfx_or_hud_billboard_3d"
        target_glb = "Assets/Models/Props/PRP_472_Drone_Flycam.glb"
        bones = ["QuadRoot", "BillboardPlane"]
        anims = ["UV_Flipbook_Cycle", "Pulse_Scale"]
        prompt_3d = (
            f"3D camera-facing VFX/HUD quad mesh for '{name_vi}' ({slug}) using sprite/flipbook texture {rel_webp}. "
            "Unlit/URP Particle additive/alpha-blended material with UV flipbook animation."
        )
        prompt_anim = f"Flipbook UV frame stepping and scale/alpha curve over particle lifetime for '{name_vi}'."
    elif 700 <= iid <= 728:
        cat = "cockpit_or_building_interior_3d"
        target_glb = "Assets/Models/Props/PRP_708_Missile_Console.glb"
        bones = ["InteriorRoot", "Shell", "Door_Or_Hatch", "Interactive_Control", "Screen_Emissive"]
        anims = ["Control_Operate", "Door_OpenClose", "Screen_TelemetryPulse"]
        prompt_3d = (
            f"3D game-ready interior room / first-person cockpit environment for '{name_vi}' ({slug}), reference {rel_webp}. "
            "Modular walls, floor, ceiling, interactive doors, and illuminated dashboard/console controls with baked AO and PBR materials."
        )
        prompt_anim = (
            f"Interior/cockpit interactive animations for '{name_vi}': steering/joystick/lever actuation, "
            "door/hatch open-close, and animated HUD gauge needles."
        )
    else:
        cat = "street_or_military_prop_3d"
        target_glb = "Assets/Models/Props/PRP_398_Cafe_Table.glb"
        bones = ["Prop_Root", "Prop_Base", "Prop_MovingPart"]
        anims = ["Prop_Active_SpinOrLoop", "Prop_OpenClose", "Prop_HitReaction"]
        prompt_3d = (
            f"3D game-ready world prop mesh for '{name_vi}' ({slug}), reference {rel_webp}. "
            "Watertight low-poly 3D mesh (400-1800 triangles) with box/convex physics collider and PBR material."
        )
        prompt_anim = (
            f"Interactive prop animation for '{name_vi}': idle rotor/fan spin, door/lid open-close, "
            "and physics impact wobble/destruction trigger."
        )

    return {
        "id": iid,
        "step": step,
        "name_vi": name_vi,
        "slug": slug,
        "source_webp": rel_webp,
        "category_3d": cat,
        "target_glb_template": target_glb,
        "skeleton_or_nodes": bones,
        "animation_clips": anims,
        "prompt_3d_generation": prompt_3d,
        "prompt_animation_rigging": prompt_anim,
    }


def main() -> int:
    # Ensure folder hierarchy + folder .meta files under Assets/Models/
    subdirs = [
        MODELS_ROOT,
        MODELS_ROOT / "Characters",
        MODELS_ROOT / "Vehicles",
        MODELS_ROOT / "Weapons",
        MODELS_ROOT / "Props",
        MODELS_ROOT / "AI_Hero_Trellis2",
    ]
    for d in subdirs:
        d.mkdir(parents=True, exist_ok=True)
        write_folder_meta(d)

    created_glbs: list[Path] = []

    # 1. Build 5 Rigged Humanoid Characters (19 bones + 4 sockets + 19 animations each)
    characters = [
        ("CHR_PlayerDude_Rigged", (0.20, 0.45, 0.82, 1.0), (0.18, 0.22, 0.30, 1.0)),
        ("CHR_NPC_Citizen_Rigged", (0.82, 0.35, 0.22, 1.0), (0.24, 0.26, 0.32, 1.0)),
        ("CHR_NPC_Police_Rigged", (0.12, 0.18, 0.35, 1.0), (0.10, 0.14, 0.26, 1.0)),
        ("CHR_NPC_Gang_Rigged", (0.65, 0.14, 0.16, 1.0), (0.16, 0.16, 0.18, 1.0)),
        ("CHR_NPC_Military_Rigged", (0.28, 0.34, 0.22, 1.0), (0.24, 0.28, 0.18, 1.0)),
    ]
    for cname, shirt_c, pants_c in characters:
        out_p = MODELS_ROOT / "Characters" / f"{cname}.glb"
        out_p.write_bytes(build_rigged_humanoid_glb(cname, shirt_c, pants_c))
        write_asset_meta(out_p)
        created_glbs.append(out_p)

    # 2. Build all 18 Articulated Vehicles matching Assets/Data/Vehicles/VEH_*.asset
    vehicles = [
        ("VEH_Ambulance", (0.94, 0.94, 0.96, 1.0), (2.1, 2.3, 5.2), "van"),
        ("VEH_Anti_Air_Truck", (0.30, 0.35, 0.24, 1.0), (2.4, 2.6, 6.2), "military"),
        ("VEH_Armoured_Carrier", (0.26, 0.30, 0.22, 1.0), (2.5, 2.4, 6.0), "military"),
        ("VEH_Cargo_Van", (0.85, 0.86, 0.88, 1.0), (2.0, 2.1, 4.9), "van"),
        ("VEH_City_Bus", (0.20, 0.52, 0.82, 1.0), (2.5, 3.0, 9.5), "bus"),
        ("VEH_Helicopter", (0.22, 0.26, 0.24, 1.0), (2.2, 2.5, 7.8), "heli"),
        ("VEH_Light_Jet", (0.36, 0.40, 0.44, 1.0), (7.5, 2.1, 8.8), "jet"),
        ("VEH_Monster_Truck", (0.82, 0.18, 0.14, 1.0), (2.6, 2.5, 5.0), "truck"),
        ("VEH_Muscle_GT", (0.86, 0.38, 0.10, 1.0), (1.9, 1.35, 4.6), "car"),
        ("VEH_Pickup_Truck", (0.24, 0.42, 0.62, 1.0), (2.0, 1.75, 5.1), "truck"),
        ("VEH_Police_Cruiser", (0.12, 0.16, 0.28, 1.0), (1.9, 1.45, 4.7), "car"),
        ("VEH_Rocket_Truck", (0.32, 0.36, 0.24, 1.0), (2.5, 2.7, 6.5), "military"),
        ("VEH_Sedan", (0.22, 0.48, 0.78, 1.0), (1.85, 1.42, 4.5), "car"),
        ("VEH_Sport_Bike", (0.85, 0.14, 0.16, 1.0), (0.75, 1.15, 2.05), "bike"),
        ("VEH_Sport_Coupe", (0.92, 0.76, 0.12, 1.0), (1.92, 1.28, 4.45), "car"),
        ("VEH_Street_Bike", (0.22, 0.24, 0.28, 1.0), (0.72, 1.12, 2.0), "bike"),
        ("VEH_Tank", (0.28, 0.34, 0.22, 1.0), (3.2, 2.6, 7.2), "military"),
        ("VEH_Taxi", (0.94, 0.78, 0.12, 1.0), (1.85, 1.45, 4.55), "car"),
    ]
    for vid, vcol, vdims, vtype in vehicles:
        out_p = MODELS_ROOT / "Vehicles" / f"{vid}.glb"
        out_p.write_bytes(build_articulated_vehicle_glb(vid, vcol, vdims, vtype))
        write_asset_meta(out_p)
        created_glbs.append(out_p)

    # 3. Build all 48 Articulated Weapons matching Assets/Data/Weapons/WPN_*.asset
    weapons_dir = REPO_ROOT / "Assets" / "Data" / "Weapons"
    weapon_assets = sorted(p.stem for p in weapons_dir.glob("WPN_*.asset"))
    for idx, wid in enumerate(weapon_assets):
        is_pistol = any(k in wid for k in ("Pistol", "Revolver", "Taser", "Flare", "Uzi", "Micro"))
        is_heavy = any(k in wid for k in ("LMG", "Minigun", "Rocket", "Mortar", "Anti_", "Railgun", "Flamethrower"))
        dims = (0.06, 0.16, 0.28) if is_pistol else ((0.14, 0.28, 0.98) if is_heavy else (0.08, 0.22, 0.72))
        c_main = (0.20 + (idx % 4) * 0.03, 0.22 + (idx % 3) * 0.03, 0.25, 1.0)
        c_acc = (0.42, 0.28, 0.16, 1.0) if "AK" in wid or "Double" in wid or "Baseball" in wid else (0.14, 0.15, 0.17, 1.0)
        out_p = MODELS_ROOT / "Weapons" / f"{wid}.glb"
        out_p.write_bytes(build_articulated_weapon_glb(wid, c_main, c_acc, dims))
        write_asset_meta(out_p)
        created_glbs.append(out_p)

    # 4. Build 16 Interactive 3D Props & Stations
    props = [
        ("PRP_375_Streetlight", (0.35, 0.38, 0.42, 1.0), (0.4, 4.5, 0.8)),
        ("PRP_376_Traffic_Light", (0.22, 0.24, 0.26, 1.0), (0.5, 3.8, 0.5)),
        ("PRP_398_Cafe_Table", (0.58, 0.38, 0.22, 1.0), (1.1, 0.78, 1.1)),
        ("PRP_399_Explosive_Barrel", (0.82, 0.18, 0.14, 1.0), (0.62, 0.95, 0.62)),
        ("PRP_405_Military_Crate", (0.32, 0.38, 0.24, 1.0), (1.2, 0.75, 0.8)),
        ("PRP_469_Ammo_Crate", (0.28, 0.34, 0.22, 1.0), (0.85, 0.55, 0.55)),
        ("PRP_470_Auto_Turret", (0.26, 0.28, 0.30, 1.0), (1.1, 1.35, 1.1)),
        ("PRP_472_Drone_Flycam", (0.22, 0.24, 0.28, 1.0), (0.65, 0.22, 0.65)),
        ("PRP_473_Landmine", (0.30, 0.34, 0.24, 1.0), (0.35, 0.10, 0.35)),
        ("PRP_593_AC_Outdoor", (0.86, 0.86, 0.84, 1.0), (0.85, 0.62, 0.36)),
        ("PRP_596_Rolling_Door", (0.52, 0.56, 0.60, 1.0), (3.2, 2.8, 0.18)),
        ("PRP_610_ATM_Machine", (0.18, 0.38, 0.68, 1.0), (0.85, 1.75, 0.75)),
        ("PRP_683_Waiting_Chairs", (0.20, 0.48, 0.78, 1.0), (1.85, 0.82, 0.62)),
        ("PRP_708_Missile_Console", (0.24, 0.28, 0.24, 1.0), (1.35, 1.15, 0.85)),
        ("PRP_709_UAV_Station", (0.26, 0.28, 0.30, 1.0), (0.95, 0.65, 0.75)),
        ("PRP_710_Remote_Control", (0.18, 0.20, 0.22, 1.0), (0.32, 0.18, 0.22)),
    ]
    for pid, pcol, pdims in props:
        out_p = MODELS_ROOT / "Props" / f"{pid}.glb"
        out_p.write_bytes(build_articulated_prop_glb(pid, pcol, pdims))
        write_asset_meta(out_p)
        created_glbs.append(out_p)

    # 5. Build production/3D_AND_ANIMATION_MANIFEST.json for all 185 items
    manifest_185 = json.loads(MANIFEST_185_PATH.read_text(encoding="utf-8"))
    items_185 = manifest_185.get("items", [])
    entries_3d = [generate_3d_prompt_entry(it) for it in items_185]

    hero_20_trellis2_queue = [
        {"rank": 1, "id": 62, "slug": "sedan", "target_glb": "Assets/Models/AI_Hero_Trellis2/AI3D_062_sedan.glb"},
        {"rank": 2, "id": 64, "slug": "muscle_gt", "target_glb": "Assets/Models/AI_Hero_Trellis2/AI3D_064_muscle_gt.glb"},
        {"rank": 3, "id": 77, "slug": "taxi", "target_glb": "Assets/Models/AI_Hero_Trellis2/AI3D_077_taxi.glb"},
        {"rank": 4, "id": 86, "slug": "xe_tai_nho", "target_glb": "Assets/Models/AI_Hero_Trellis2/AI3D_086_xe_tai_nho.glb"},
        {"rank": 5, "id": 110, "slug": "xe_ban_kem", "target_glb": "Assets/Models/AI_Hero_Trellis2/AI3D_110_xe_ban_kem.glb"},
        {"rank": 6, "id": 122, "slug": "sung_luc_9mm", "target_glb": "Assets/Models/AI_Hero_Trellis2/AI3D_122_sung_luc_9mm.glb"},
        {"rank": 7, "id": 126, "slug": "revolver_44", "target_glb": "Assets/Models/AI_Hero_Trellis2/AI3D_126_revolver_44.glb"},
        {"rank": 8, "id": 130, "slug": "uzi", "target_glb": "Assets/Models/AI_Hero_Trellis2/AI3D_130_uzi.glb"},
        {"rank": 9, "id": 133, "slug": "smg_vector", "target_glb": "Assets/Models/AI_Hero_Trellis2/AI3D_133_smg_vector.glb"},
        {"rank": 10, "id": 135, "slug": "ak", "target_glb": "Assets/Models/AI_Hero_Trellis2/AI3D_135_ak.glb"},
        {"rank": 11, "id": 137, "slug": "carbine", "target_glb": "Assets/Models/AI_Hero_Trellis2/AI3D_137_carbine.glb"},
        {"rank": 12, "id": 148, "slug": "combat_shotgun", "target_glb": "Assets/Models/AI_Hero_Trellis2/AI3D_148_combat_shotgun.glb"},
        {"rank": 13, "id": 152, "slug": "sniper_ban_tu_dong", "target_glb": "Assets/Models/AI_Hero_Trellis2/AI3D_152_sniper_ban_tu_dong.glb"},
        {"rank": 14, "id": 176, "slug": "c4_charge", "target_glb": "Assets/Models/AI_Hero_Trellis2/AI3D_176_c4_charge.glb"},
        {"rank": 15, "id": 398, "slug": "ban_cafe", "target_glb": "Assets/Models/AI_Hero_Trellis2/AI3D_398_ban_cafe.glb"},
        {"rank": 16, "id": 472, "slug": "drone_flycam_trinh_sat", "target_glb": "Assets/Models/AI_Hero_Trellis2/AI3D_472_drone_flycam_trinh_sat.glb"},
        {"rank": 17, "id": 593, "slug": "cuc_nong_dieu_hoa", "target_glb": "Assets/Models/AI_Hero_Trellis2/AI3D_593_cuc_nong_dieu_hoa.glb"},
        {"rank": 18, "id": 683, "slug": "ghe_cho", "target_glb": "Assets/Models/AI_Hero_Trellis2/AI3D_683_ghe_cho.glb"},
        {"rank": 19, "id": 708, "slug": "bang_dieu_khien_ten_lua_dan_dao", "target_glb": "Assets/Models/AI_Hero_Trellis2/AI3D_708_bang_dieu_khien_ten_lua.glb"},
        {"rank": 20, "id": 709, "slug": "tram_dieu_khien_uav", "target_glb": "Assets/Models/AI_Hero_Trellis2/AI3D_709_tram_dieu_khien_uav.glb"},
    ]

    out_manifest = {
        "project": "Dude Chaos Wars — 3D Models, Rigging & Animation Pipeline",
        "unity_version": "6000.3.28f1",
        "counts": {
            "total_185_prompts": len(entries_3d),
            "rigged_character_glbs": len(characters),
            "articulated_vehicle_glbs": len(vehicles),
            "articulated_weapon_glbs": len(weapon_assets),
            "articulated_prop_glbs": len(props),
            "total_local_rigged_glbs": len(created_glbs),
            "trellis2_hero_queue_200_credits": len(hero_20_trellis2_queue),
        },
        "humanoid_animation_clips_19": [
            "Idle_Breathe", "Walk_Cycle", "Run_Cycle", "Sprint_Cycle",
            "Crouch_Idle", "Crouch_Walk", "Jump_Takeoff", "Fall_AirLoop", "Land_Recovery",
            "Aim_TwoHand_Rifle", "Aim_OneHand_Pistol", "Shoot_Recoil", "Reload_Weapon",
            "Melee_Swing", "Drive_Seated", "Hit_Stagger", "Death_Collapse",
            "Emote_Dance", "Emote_Laugh",
        ],
        "trellis2_hero_20_queue": hero_20_trellis2_queue,
        "items_185_3d_specs": entries_3d,
    }
    MANIFEST_3D_OUT.write_text(json.dumps(out_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(
        f"Built {len(created_glbs)} rigged/animated .glb files under Assets/Models/ "
        f"and wrote {MANIFEST_3D_OUT.relative_to(REPO_ROOT)} ({len(entries_3d)} 3D+Animation specs)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
