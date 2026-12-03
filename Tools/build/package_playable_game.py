#!/usr/bin/env python3
"""Packages Dude Chaos Wars into a standalone playable 3D WebGL game build.

Compiles all 196 real Unity ScriptableObject `.asset` files (`Assets/Data/`),
real rigged/Neural-PBR `.glb` 3D models (`Assets/Models/`), and real RGBA `.webp`
renders (`renders/buoc_01..05/`) into `PlayableGame/` + `DudeChaosWars_Playable_WebGL.zip`.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import unicodedata
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
BUILD_DIR = REPO_ROOT / "PlayableGame"
ZIP_PATH = REPO_ROOT / "DudeChaosWars_Playable_WebGL.zip"
THREE_VENDOR_SRC = Path("/tmp/three_vendor/node_modules/three")


def slugify_ascii(text: str) -> str:
    norm = unicodedata.normalize("NFKD", text).replace("đ", "d").replace("Đ", "D")
    ascii_str = norm.encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-zA-Z0-9._-]+", "_", ascii_str).strip("_").lower()


def parse_unity_yaml_asset(path: Path) -> dict:
    """Lightweight parser for Unity 6 MonoBehaviour YAML `.asset` files."""
    raw = path.read_text(encoding="utf-8", errors="replace")
    data: dict = {"_assetFile": path.stem}
    lines = raw.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        # Top-level MonoBehaviour field (2-space indent)
        m = re.match(r"^  ([A-Za-z0-9_]+):\s*(.*)$", line)
        if not m:
            i += 1
            continue
        key, val = m.group(1), m.group(2).strip()
        if key in {
            "m_ObjectHideFlags",
            "m_CorrespondingSourceObject",
            "m_PrefabInstance",
            "m_PrefabAsset",
            "m_GameObject",
            "m_Enabled",
            "m_EditorHideFlags",
            "m_Script",
            "m_EditorClassIdentifier",
        }:
            i += 1
            continue

        # Inline vector: {x: 1100, y: 700}
        if val.startswith("{") and val.endswith("}"):
            vec = {}
            for vm in re.finditer(r"([xyzw]):\s*([-+0-9.eE]+)", val):
                vec[vm.group(1)] = float(vm.group(2))
            if vec:
                data[key] = vec
            i += 1
            continue

        # Array block (`  objectives:\n  - "..."`)
        if val == "":
            arr = []
            j = i + 1
            while j < len(lines) and lines[j].startswith("  - "):
                item = lines[j][4:].strip()
                if len(item) >= 2 and item[0] == '"' and item[-1] == '"':
                    item = item[1:-1]
                arr.append(item)
                j += 1
            if arr:
                data[key] = arr
                i = j
                continue
            # Skip nested curve/struct blocks
            while j < len(lines) and lines[j].startswith("    "):
                j += 1
            i = j
            continue

        # Quoted string
        if len(val) >= 2 and val[0] == '"' and val[-1] == '"':
            data[key] = val[1:-1]
        else:
            try:
                if "." in val or "e" in val.lower():
                    data[key] = float(val)
                else:
                    data[key] = int(val)
            except ValueError:
                data[key] = val
        i += 1
    return data


def build_render_index() -> dict[int, Path]:
    idx: dict[int, Path] = {}
    renders_root = REPO_ROOT / "renders"
    for step_dir in sorted(renders_root.glob("buoc_*")):
        for p in sorted(step_dir.glob("*.webp")):
            m = re.match(r"^(\d{3})\s+", p.name)
            if m:
                idx[int(m.group(1))] = p
    return idx


COCKPIT_OPENING_IDS = {684, 685, 686, 687, 688, 689, 690, 691, 692, 700, 701, 702, 704, 705}


def copy_render(render_idx: dict[int, Path], item_id: int, dst_renders: Path) -> str | None:
    src = render_idx.get(item_id)
    if not src or not src.exists():
        return None
    dst_name = f"{item_id:03d}_{slugify_ascii(src.stem[4:])}.webp"
    dst = dst_renders / dst_name
    if item_id in COCKPIT_OPENING_IDS:
        import cv2
        import numpy as np
        from PIL import Image

        arr = np.array(Image.open(src).convert("RGBA"))
        h, w, _ = arr.shape
        rgb = arr[:, :, :3].astype(np.int16)
        bright_neutral = (
            (rgb[:, :, 0] >= 236)
            & (rgb[:, :, 1] >= 236)
            & (rgb[:, :, 2] >= 236)
            & (np.abs(rgb[:, :, 0] - rgb[:, :, 1]) <= 12)
            & (np.abs(rgb[:, :, 1] - rgb[:, :, 2]) <= 12)
        ).astype(np.uint8)
        num_labels, labels, stats, centroids = cv2.connectedComponentsWithStats(bright_neutral, connectivity=8)
        win_mask = np.zeros((h, w), dtype=bool)
        for lbl in range(1, num_labels):
            area = stats[lbl, cv2.CC_STAT_AREA]
            cy = centroids[lbl][1]
            if area >= 4000 and cy < h * 0.65:
                win_mask |= labels == lbl
        arr[:, :, 3] = np.where(win_mask, 0, arr[:, :, 3])
        Image.fromarray(arr, mode="RGBA").save(dst, format="WEBP", quality=90)
    else:
        shutil.copy2(src, dst)
    return f"assets/renders/{dst_name}"


def copy_glb(rel_path: str, dst_models: Path) -> str | None:
    src = REPO_ROOT / rel_path
    if not src.exists():
        return None
    dst = dst_models / src.name
    shutil.copy2(src, dst)
    return f"assets/models/{src.name}"


WEAPON_HERO_GLB = {
    "wpn_9mm_pistol": "Assets/Models/AI_Hero_Trellis2/AI3D_122_sung_luc_9mm.glb",
    "wpn_revolver_44": "Assets/Models/AI_Hero_Trellis2/AI3D_126_revolver_44.glb",
    "wpn_uzi": "Assets/Models/AI_Hero_Trellis2/AI3D_130_uzi.glb",
    "wpn_vector_smg": "Assets/Models/AI_Hero_Trellis2/AI3D_133_smg_vector.glb",
    "wpn_ak_rifle": "Assets/Models/AI_Hero_Trellis2/AI3D_135_ak.glb",
    "wpn_carbine": "Assets/Models/AI_Hero_Trellis2/AI3D_137_carbine.glb",
    "wpn_combat_shotgun": "Assets/Models/AI_Hero_Trellis2/AI3D_148_combat_shotgun.glb",
    "wpn_semi_sniper": "Assets/Models/AI_Hero_Trellis2/AI3D_152_sniper_ban_tu_dong.glb",
    "wpn_c4_charge": "Assets/Models/AI_Hero_Trellis2/AI3D_176_c4_charge.glb",
}

WEAPON_ICON_ID = {
    "wpn_9mm_pistol": 122,
    "wpn_compact_pistol": 123,
    "wpn_heavy_pistol": 124,
    "wpn_revolver_44": 126,
    "wpn_flare_gun": 129,
    "wpn_uzi": 130,
    "wpn_machine_pistol": 132,
    "wpn_vector_smg": 133,
    "wpn_pdw": 134,
    "wpn_ak_rifle": 135,
    "wpn_carbine": 137,
    "wpn_charge_rifle": 140,
    "wpn_battle_rifle": 143,
    "wpn_auto_shotgun": 146,
    "wpn_sawn_off": 147,
    "wpn_combat_shotgun": 148,
    "wpn_semi_sniper": 152,
    "wpn_nailgun": 165,
    "wpn_baseball_bat": 166,
    "wpn_sledgehammer": 167,
    "wpn_c4_charge": 176,
    "wpn_molotov": 177,
    "wpn_anti_materiel": 183,
}

VEHICLE_HERO_GLB = {
    "veh_sedan": "Assets/Models/AI_Hero_Trellis2/AI3D_062_sedan.glb",
    "veh_muscle_gt": "Assets/Models/AI_Hero_Trellis2/AI3D_064_muscle_gt.glb",
    "veh_taxi": "Assets/Models/AI_Hero_Trellis2/AI3D_077_taxi.glb",
    "veh_cargo_van": "Assets/Models/AI_Hero_Trellis2/AI3D_086_xe_tai_nho.glb",
}

VEHICLE_COCKPIT_ID = {
    "veh_sedan": 684,
    "veh_sport_coupe": 685,
    "veh_muscle_gt": 685,
    "veh_pickup_truck": 686,
    "veh_monster_truck": 686,
    "veh_cargo_van": 687,
    "veh_city_bus": 688,
    "veh_police_cruiser": 689,
    "veh_taxi": 690,
    "veh_ambulance": 691,
    "veh_light_jet": 700,
    "veh_helicopter": 702,
    "veh_tank": 704,
    "veh_anti_air_truck": 705,
    "veh_rocket_truck": 705,
    "veh_armoured_carrier": 705,
    "veh_sport_bike": 693,
    "veh_street_bike": 693,
}

VEHICLE_COLOR_HEX = {
    "veh_sedan": "#2d6cdf",
    "veh_muscle_gt": "#d93829",
    "veh_taxi": "#f4b41a",
    "veh_police_cruiser": "#1d2939",
    "veh_ambulance": "#f8fafc",
    "veh_city_bus": "#2563eb",
    "veh_helicopter": "#334155",
    "veh_light_jet": "#64748b",
    "veh_tank": "#4d5d3b",
    "veh_anti_air_truck": "#556b2f",
    "veh_rocket_truck": "#4b5320",
    "veh_armoured_carrier": "#374151",
    "veh_monster_truck": "#ea580c",
    "veh_pickup_truck": "#991b1b",
    "veh_cargo_van": "#e2e8f0",
    "veh_sport_coupe": "#eab308",
    "veh_sport_bike": "#dc2626",
    "veh_street_bike": "#0ea5e9",
}

DISTRICT_VI_LABELS = {
    "district_downtown": "Trung Tâm Thành Phố (Downtown)",
    "district_hotel": "Khu Khách Sạn Cao Cấp",
    "district_secret": "Đặc Khu Ngầm (Secret Zone)",
    "district_restaurant": "Phố Ẩm Thực & Quán Bar",
    "district_showroom": "Phố Siêu Xe (Showroom)",
    "district_market": "Chợ Đêm & Khu Thương Mại",
    "district_residential": "Khu Dân Cư Ngoại Ô",
    "district_slums": "Khu Ổ Chuột (Slums)",
    "district_port": "Cảng Biển Quốc Tế (Port)",
    "district_airport": "Sân Bay Quốc Tế (Airport)",
    "district_military": "Căn Cứ Quân Sự (Military Base)",
    "district_farm": "Nông Trại Ngoại Vi (Farm)",
}


def stage_vendor() -> None:
    vendor_dir = BUILD_DIR / "vendor"
    (vendor_dir / "addons" / "loaders").mkdir(parents=True, exist_ok=True)
    (vendor_dir / "addons" / "utils").mkdir(parents=True, exist_ok=True)

    if not THREE_VENDOR_SRC.exists():
        raise FileNotFoundError(
            f"Missing {THREE_VENDOR_SRC}; install three via npm first."
        )

    shutil.copy2(
        THREE_VENDOR_SRC / "build" / "three.module.min.js",
        vendor_dir / "three.module.min.js",
    )
    shutil.copy2(
        THREE_VENDOR_SRC / "examples" / "jsm" / "loaders" / "GLTFLoader.js",
        vendor_dir / "addons" / "loaders" / "GLTFLoader.js",
    )
    shutil.copy2(
        THREE_VENDOR_SRC / "examples" / "jsm" / "utils" / "SkeletonUtils.js",
        vendor_dir / "addons" / "utils" / "SkeletonUtils.js",
    )
    shutil.copy2(
        THREE_VENDOR_SRC / "examples" / "jsm" / "utils" / "BufferGeometryUtils.js",
        vendor_dir / "addons" / "utils" / "BufferGeometryUtils.js",
    )


def compile_assets() -> dict:
    dst_models = BUILD_DIR / "assets" / "models"
    dst_renders = BUILD_DIR / "assets" / "renders"
    dst_data = BUILD_DIR / "data"
    dst_models.mkdir(parents=True, exist_ok=True)
    dst_renders.mkdir(parents=True, exist_ok=True)
    dst_data.mkdir(parents=True, exist_ok=True)

    render_idx = build_render_index()

    # Characters
    characters = {
        "player": copy_glb("Assets/Models/Characters/CHR_PlayerDude_Rigged.glb", dst_models),
        "citizen": copy_glb("Assets/Models/Characters/CHR_NPC_Citizen_Rigged.glb", dst_models),
        "police": copy_glb("Assets/Models/Characters/CHR_NPC_Police_Rigged.glb", dst_models),
        "gang": copy_glb("Assets/Models/Characters/CHR_NPC_Gang_Rigged.glb", dst_models),
        "military": copy_glb("Assets/Models/Characters/CHR_NPC_Military_Rigged.glb", dst_models),
    }

    # Props
    props = {
        "streetlight": copy_glb("Assets/Models/Props/PRP_375_Streetlight.glb", dst_models),
        "traffic_light": copy_glb("Assets/Models/Props/PRP_376_Traffic_Light.glb", dst_models),
        "cafe_table": copy_glb("Assets/Models/AI_Hero_Trellis2/AI3D_398_ban_cafe.glb", dst_models)
        or copy_glb("Assets/Models/Props/PRP_398_Cafe_Table.glb", dst_models),
        "explosive_barrel": copy_glb("Assets/Models/Props/PRP_399_Explosive_Barrel.glb", dst_models),
        "ammo_crate": copy_glb("Assets/Models/Props/PRP_469_Ammo_Crate.glb", dst_models),
        "atm": copy_glb("Assets/Models/Props/PRP_610_ATM_Machine.glb", dst_models),
        "drone": copy_glb("Assets/Models/AI_Hero_Trellis2/AI3D_472_drone_flycam_trinh_sat.glb", dst_models),
        "uav_station": copy_glb("Assets/Models/AI_Hero_Trellis2/AI3D_709_tram_dieu_khien_uav.glb", dst_models),
        "ice_cream_truck_hero": copy_glb("Assets/Models/AI_Hero_Trellis2/AI3D_110_xe_ban_kem.glb", dst_models),
    }

    # Weapons (48)
    weapons = []
    for p in sorted((REPO_ROOT / "Assets" / "Data" / "Weapons").glob("*.asset")):
        w = parse_unity_yaml_asset(p)
        wid = w.get("weaponId", p.stem.lower())
        rig_glb = copy_glb(f"Assets/Models/Weapons/{p.stem}.glb", dst_models)
        hero_rel = WEAPON_HERO_GLB.get(wid)
        hero_glb = copy_glb(hero_rel, dst_models) if hero_rel else None
        icon_id = WEAPON_ICON_ID.get(wid, 540 if w.get("weaponClass", 0) in (2, 3) else 122)
        w["rigGlb"] = rig_glb
        w["heroGlb"] = hero_glb
        w["iconUrl"] = copy_render(render_idx, icon_id, dst_renders)
        weapons.append(w)

    # Vehicles (18)
    vehicles = []
    for p in sorted((REPO_ROOT / "Assets" / "Data" / "Vehicles").glob("*.asset")):
        v = parse_unity_yaml_asset(p)
        vid = v.get("vehicleId", p.stem.lower())
        rig_glb = copy_glb(f"Assets/Models/Vehicles/{p.stem}.glb", dst_models)
        hero_rel = VEHICLE_HERO_GLB.get(vid)
        hero_glb = copy_glb(hero_rel, dst_models) if hero_rel else None
        cockpit_id = VEHICLE_COCKPIT_ID.get(vid, 684)
        v["rigGlb"] = rig_glb
        v["heroGlb"] = hero_glb
        v["cockpitUrl"] = copy_render(render_idx, cockpit_id, dst_renders)
        v["colorHex"] = VEHICLE_COLOR_HEX.get(vid, "#3b82f6")
        vehicles.append(v)

    # Districts (12)
    districts = []
    for p in sorted((REPO_ROOT / "Assets" / "Data" / "Districts").glob("*.asset")):
        d = parse_unity_yaml_asset(p)
        did = d.get("districtId", p.stem)
        d["labelVi"] = DISTRICT_VI_LABELS.get(did, did)
        districts.append(d)

    # Missions (20)
    missions = []
    for p in sorted((REPO_ROOT / "Assets" / "Data" / "Missions").glob("*.asset")):
        missions.append(parse_unity_yaml_asset(p))

    # Shop (25), Equipment (59), Emotes (10), Impacts (4)
    shop = [
        parse_unity_yaml_asset(p)
        for p in sorted((REPO_ROOT / "Assets" / "Data" / "Shop").glob("*.asset"))
    ]
    equipment = [
        parse_unity_yaml_asset(p)
        for p in sorted((REPO_ROOT / "Assets" / "Data" / "Equipment").glob("*.asset"))
    ]
    emotes = [
        parse_unity_yaml_asset(p)
        for p in sorted((REPO_ROOT / "Assets" / "Data" / "Emotes").glob("*.asset"))
    ]
    impacts = [
        parse_unity_yaml_asset(p)
        for p in sorted((REPO_ROOT / "Assets" / "Data" / "Impacts").glob("*.asset"))
    ]

    # UI, VFX, Buildings & Interiors renders
    ui_renders = {
        "logo": copy_render(render_idx, 536, dst_renders),
        "subLogo": copy_render(render_idx, 537, dst_renders),
        "dudePortrait": copy_render(render_idx, 1, dst_renders),
        "swatPortrait": copy_render(render_idx, 22, dst_renders),
        "uavFeed": copy_render(render_idx, 706, dst_renders),
        "uavHud": copy_render(render_idx, 707, dst_renders),
        "muzzleFlash": copy_render(render_idx, 413, dst_renders),
        "explosionFlash": copy_render(render_idx, 433, dst_renders),
        "fireSprite": copy_render(render_idx, 431, dst_renders),
        "shockwave": copy_render(render_idx, 459, dst_renders),
    }

    building_facades = {}
    for bid in range(729, 751):
        url = copy_render(render_idx, bid, dst_renders)
        if url:
            building_facades[str(bid)] = url

    interiors = [
        {
            "id": "int_convenience",
            "name": "Cửa Hàng Tiện Lợi 24/7",
            "district": "district_downtown",
            "pos": {"x": -38, "z": -28},
            "action": "Mua máu (+50 HP) hoặc Cướp két tiền (+$450, +1★)",
            "rewardCash": 450,
            "healHp": 50,
            "wantedGain": 1,
            "imageUrl": copy_render(render_idx, 715, dst_renders),
        },
        {
            "id": "int_bank_vault",
            "name": "Két Sắt Ngân Hàng Trung Tâm",
            "district": "district_downtown",
            "pos": {"x": 52, "z": 36},
            "action": "Phá két vàng ngân hàng (+$2,500, +3★ Truy nã!)",
            "rewardCash": 2500,
            "healHp": 0,
            "wantedGain": 3,
            "imageUrl": copy_render(render_idx, 727, dst_renders),
        },
        {
            "id": "int_safehouse",
            "name": "Căn Hộ Ẩn Náucủa Dude (Safehouse)",
            "district": "district_downtown",
            "pos": {"x": -18, "z": 22},
            "action": "Nghỉ ngơi hồi 100% Máu & Xóa sạch Sao Truy Nã",
            "rewardCash": 0,
            "healHp": 100,
            "clearWanted": True,
            "wantedGain": 0,
            "imageUrl": copy_render(render_idx, 711, dst_renders),
        },
        {
            "id": "int_bar",
            "name": "Quán Bar Neon",
            "district": "district_restaurant",
            "pos": {"x": 340, "z": 240},
            "action": "Thu thập tin tình báo thế giới ngầm (+25 Uy tín, +100 Máu)",
            "rewardCash": 200,
            "healHp": 100,
            "wantedGain": 0,
            "imageUrl": copy_render(render_idx, 718, dst_renders),
        },
        {
            "id": "int_police_hq",
            "name": "Sảnh Đồn Cảnh Sát",
            "district": "district_downtown",
            "pos": {"x": 78, "z": -64},
            "action": "Đột nhập kho tang vật (+Đạn tối đa, +2★ Truy nã)",
            "rewardCash": 800,
            "refillAmmo": True,
            "wantedGain": 2,
            "imageUrl": copy_render(render_idx, 720, dst_renders),
        },
    ]

    catalog = {
        "gameTitle": "DUDE CHAOS WARS",
        "unityVersion": "6000.3.28f1",
        "counts": {
            "weapons": len(weapons),
            "vehicles": len(vehicles),
            "districts": len(districts),
            "missions": len(missions),
            "shop": len(shop),
            "equipment": len(equipment),
            "emotes": len(emotes),
            "impacts": len(impacts),
            "totalAssets": len(weapons)
            + len(vehicles)
            + len(districts)
            + len(missions)
            + len(shop)
            + len(equipment)
            + len(emotes)
            + len(impacts),
        },
        "characters": characters,
        "props": props,
        "weapons": weapons,
        "vehicles": vehicles,
        "districts": districts,
        "missions": missions,
        "shop": shop,
        "equipment": equipment,
        "emotes": emotes,
        "impacts": impacts,
        "ui": ui_renders,
        "buildingFacades": building_facades,
        "interiors": interiors,
    }

    (dst_data / "game_data.json").write_text(
        json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return catalog


def create_zip() -> Path:
    if ZIP_PATH.exists():
        ZIP_PATH.unlink()
    with zipfile.ZipFile(ZIP_PATH, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for file_path in sorted(BUILD_DIR.rglob("*")):
            if file_path.is_file():
                arcname = f"DudeChaosWars_Playable/{file_path.relative_to(BUILD_DIR).as_posix()}"
                zf.write(file_path, arcname)
    return ZIP_PATH


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--zip-only", action="store_true")
    args = parser.parse_args()

    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    if not args.zip_only:
        stage_vendor()
        catalog = compile_assets()
        print(
            f"[Package] Compiled {catalog['counts']['totalAssets']} Unity .asset configs "
            f"({catalog['counts']['weapons']} weapons, {catalog['counts']['vehicles']} vehicles, "
            f"{catalog['counts']['districts']} districts, {catalog['counts']['missions']} missions, "
            f"{catalog['counts']['shop']} shop items) -> {BUILD_DIR / 'data/game_data.json'}"
        )

    if (BUILD_DIR / "index.html").exists():
        zp = create_zip()
        size_mb = zp.stat().st_size / (1024 * 1024)
        print(f"[Package] Sealed standalone archive: {zp} ({size_mb:.2f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
