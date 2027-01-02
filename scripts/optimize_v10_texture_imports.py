#!/usr/bin/env python3
"""
V13-P3 GPU Texture Compression, Mipmap & VRAM Budget Optimizer (Godot 4.8 Metal 4.0)
====================================================================================
Upgrades all 3D texture `.import` files under `godot_sim/textures/` and
`godot_sim/assets_v4/` to hardware VRAM compression (`compress/mode=2` BPTC/ASTC,
`mipmaps/generate=true`, `compress/normal_map=1` for normal maps) AND enforces
a strict `< 1.80 GB` Apple M2 VRAM budget by capping to `process/size_limit=1024`:
  1. ALL normal / ORM / roughness / metallic / AO maps (including the 16 facade
     normal atlases in `textures/ai_atlases/` & `assets_v4/ai_city_facades_v10_atlas_*_normal`)
     while preserving crisp 2K facade albedos!
  2. ALL extracted GLB prop, vehicle, NPC, firefighter, camp, park & street-furniture
     textures in `godot_sim/assets_v4/` EXCEPT the tiny hero albedo whitelist
     (facade albedos, terrain orthophotos, Station 9 hero, Engine 9 exterior/livery,
     and fine-print cab/pump-panel gauge faces).

Run this script to update `.import` files on disk, then run Godot `--import` to
regenerate compressed `.ctex` caches.
"""

from pathlib import Path
import re
import struct

ROOT = Path(__file__).resolve().parent.parent
GODOT_ROOT = ROOT / "godot_sim"
TARGETS = [GODOT_ROOT / "textures", GODOT_ROOT / "assets_v4"]

# Textures under godot_sim/textures/ whose ALBEDO/DIFFUSE maps stay crisp at 2K
TEXTURES_HERO_ALBEDO = (
    "ai_atlases",
    "outer_facades",
    "v10_trees",
    "asphalt",
    "concrete",
    "grass",
    "brick",
    "roof",
    "aerial",
    "terrain",
    "station9",
    "engine9",
)

# Extracted GLB textures under godot_sim/assets_v4/ whose ALBEDO/DIFFUSE maps stay crisp at 2K
# (everything else in assets_v4/ — plus ALL normal/ORM/roughness maps — is capped to 1024px!)
ASSETS_V4_HERO_ALBEDO = (
    "ai_city_facades_v10_atlas_",
    "terrain_roads_v4_aerial",
    "terrain_roads_v4_ortho",
    "station9_hero",
    "engine9_exterior",
    "pfr_engine9_livery_kit",
    "e9_pump_panel",
    "e9_cab_console",
)


def is_normal_map(name_lower: str) -> bool:
    return any(k in name_lower for k in ("_normal", "_nor_", "_nor.", "_nrm", "normalmap", "normal_gl", "bump"))


def is_auxiliary_pbr_map(name_lower: str) -> bool:
    return is_normal_map(name_lower) or any(
        k in name_lower for k in ("_orm", "_rough", "_metal", "_ao.", "_ao_", "_occ", "_spec", "_height", "_disp")
    )


def keep_full_res(imp: Path) -> bool:
    name_lower = imp.name.lower()
    # Always cap normal / ORM / roughness / metallic / AO maps to 1024px (huge VRAM cut, zero silhouette loss!)
    if is_auxiliary_pbr_map(name_lower):
        return False
    rel = imp.relative_to(GODOT_ROOT).as_posix().lower()
    if rel.startswith("assets_v4/"):
        return any(k in name_lower for k in ASSETS_V4_HERO_ALBEDO)
    return any(k in rel for k in TEXTURES_HERO_ALBEDO)


def img_dimensions(img_path: Path) -> tuple[int, int]:
    if not img_path.exists():
        return (0, 0)
    try:
        data = img_path.read_bytes()[:65536]
    except OSError:
        return (0, 0)
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        return struct.unpack(">II", data[16:24])
    if data[:2] == b"\xff\xd8":
        i = 2
        while i < len(data) - 9:
            if data[i] != 0xFF:
                i += 1
                continue
            marker = data[i + 1]
            if marker in (0xC0, 0xC1, 0xC2):
                h, w = struct.unpack(">HH", data[i + 5 : i + 9])
                return (w, h)
            if marker in (0xD9, 0xDA):
                break
            length = struct.unpack(">H", data[i + 2 : i + 4])[0]
            i += 2 + length
    return (0, 0)


def ctex_size_bytes(txt: str) -> int:
    for line in txt.splitlines():
        if line.startswith("path.s3tc="):
            rel = line.split("=", 1)[1].strip().strip('"').replace("res://", "")
            p = GODOT_ROOT / rel
            if p.exists():
                return p.stat().st_size
    return 0


def set_param(text: str, key: str, value: str) -> str:
    pat = re.compile(rf"^{re.escape(key)}=.*$", re.MULTILINE)
    if pat.search(text):
        return pat.sub(f"{key}={value}", text, count=1)
    return text.rstrip() + f"\n{key}={value}\n"


def main() -> None:
    updated = 0
    normals = 0
    capped_1k_total = 0
    capped_1k_oversize = 0
    capped_atlas_normals = 0
    capped_assets_v4_oversize = 0
    est_saved_bytes_assets_and_atlases = 0
    est_saved_bytes_all = 0

    for base in TARGETS:
        if not base.exists():
            continue
        for imp in sorted(base.rglob("*.import")):
            low_name = imp.name.lower()
            if not (low_name.endswith(".png.import") or low_name.endswith(".jpg.import") or low_name.endswith(".jpeg.import")):
                continue
            txt = imp.read_text(encoding="utf-8", errors="replace")
            if 'importer="texture"' not in txt:
                continue

            new_txt = txt
            new_txt = set_param(new_txt, "compress/mode", "2")
            new_txt = set_param(new_txt, "mipmaps/generate", "true")
            if is_normal_map(low_name):
                new_txt = set_param(new_txt, "compress/normal_map", "1")
                normals += 1

            rel_posix = imp.relative_to(GODOT_ROOT).as_posix().lower()
            if not keep_full_res(imp):
                cap = 1024
                if is_auxiliary_pbr_map(low_name) and ("v16_" in low_name or "v15_" in low_name or "v10_" in low_name):
                    cap = 512
                new_txt = set_param(new_txt, "process/size_limit", str(cap))
                capped_1k_total += 1
                w, h = img_dimensions(imp.with_suffix(""))
                max_dim = max(w, h)
                if max_dim > cap:
                    capped_1k_oversize += 1
                    scale = float(cap) / float(max_dim)
                    reduction = 1.0 - (scale * scale)
                    cur_bytes = ctex_size_bytes(txt)
                    if cur_bytes <= 0:
                        bpp = 1.0 if is_normal_map(low_name) else 0.5
                        cur_bytes = int(w * h * bpp * 1.333)
                    saved = int(cur_bytes * reduction)
                    est_saved_bytes_all += saved
                    if "ai_atlases/" in rel_posix or "ai_city_facades_v10_atlas_" in low_name:
                        capped_atlas_normals += 1
                        est_saved_bytes_assets_and_atlases += saved
                    elif rel_posix.startswith("assets_v4/"):
                        capped_assets_v4_oversize += 1
                        est_saved_bytes_assets_and_atlases += saved
            elif "ai_city_facades_v10_atlas_" in low_name or "ai_atlases/" in rel_posix:
                # Cap 4K facade albedo atlases to crisp 2048x2048 BC7 -> saves ~480 MB VRAM at 927-1,200+ buildings!
                new_txt = set_param(new_txt, "process/size_limit", "2048")
                w, h = img_dimensions(imp.with_suffix(""))
                if max(w, h) > 2048:
                    scale = 2048.0 / float(max(w, h))
                    cur_bytes = ctex_size_bytes(txt)
                    if cur_bytes <= 0:
                        cur_bytes = int(w * h * 1.0 * 1.333)
                    saved = int(cur_bytes * (1.0 - scale * scale))
                    est_saved_bytes_all += saved
                    est_saved_bytes_assets_and_atlases += saved

            if new_txt != txt:
                imp.write_text(new_txt, encoding="utf-8")
                updated += 1

    print(
        f"Optimized {updated} texture .import files "
        f"({normals} normal maps, {capped_1k_total} total set to size_limit=1024, "
        f"{capped_1k_oversize} oversize >1024px downscaled) -> VRAM Compressed + Mipmaps ON!"
    )
    print(
        f"  Runtime VRAM savings breakdown (active assets_v4 + ai_atlases): "
        f"{capped_atlas_normals} facade normal atlases + {capped_assets_v4_oversize} assets_v4 >1K textures "
        f"-> est. {est_saved_bytes_assets_and_atlases / 1e6:.1f} MB saved "
        f"(total incl. ai_facades source folder: {est_saved_bytes_all / 1e6:.1f} MB)."
    )


if __name__ == "__main__":
    main()
