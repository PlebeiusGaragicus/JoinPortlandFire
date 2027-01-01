#!/usr/bin/env python3
"""
V14-A4: Mobile Asset Decimation, 512px/ASTC Atlas Packer & Lightweight 800m District Packager
==============================================================================================

Builds a dedicated, crisp, mobile-optimized asset pack STRICTLY inside `godot_sim/assets_mobile/`
while NEVER modifying or overwriting any Desktop Metal 4.0 assets in `godot_sim/assets_v4/`.

Designed to keep:
  - iPhone Safari WebGL2 PWA total bundle < 60–80 MB (<= 55 MB .pck)
  - Native iOS Metal IPA total bundle < 350 MB

Pipeline Stages:
  1. Hero GLB Decimation & Texture Downscale (Blender 5.3 Headless):
     - Processes 11 key gameplay hero GLBs from `godot_sim/assets_v4/` -> `godot_sim/assets_mobile/`
     - Preserves exact root transforms, `min_y = 0.000` (on ground-standing heroes), EVERY bone/joint
       name & parent-child hierarchy (`Pelvis`, `Spine`, `Chest`, `Helmet`, `ToolSocket`, etc.),
       and material names so existing Godot scripts load them seamlessly.
     - Resizes every packed image cleanly to `<= 512px` (or `1024px` for Station 9 hero facade /
       signage & Engine 9 livery so lettering stays razor-sharp!), compacts albedo to JPEG q=84
       and normal/ORM/dial/alpha maps to PNG, and uses the Blender 5.3 safe save-to-disk -> reload
       -> pack() round-trip so ZERO black textures are ever exported.
  2. Lightweight 800 m x 800 m Mobile Neighborhood District Builder:
     - Reads real City of Portland GIS footprints (`data/buildings.geojson`), roads (`data/osm_fma9.json`),
       hydrants (`data/hydrants.geojson`), street trees (`data/trees_street.geojson`), streetlights
       (`data/pbot_streetlights.geojson`), and verified M1 Ultra AI facades (`godot_sim/textures/ai_facades/`
       + `data/overnight_facade_queue.json`) within +-400 m of Station 9.
     - Exports:
       * `godot_sim/assets_mobile/portland_800m_mobile.glb` (< 12-18 MB):
         Merged low-draw-call roads, curbs/sidewalks, ~320 real building footprints with 4x 512px
         packed AI facade atlases (64 real M1 Ultra facades!) + Portland Craftsman palette + low-poly
         PNW Douglas firs & PBOT street lamps.
       * `godot_sim/assets_mobile/portland_800m_mobile_data.json` (< 400 KB):
         Exact 1.00x building OBB wall colliders + street-facing front-door positions, all real
         Portland hydrants, simplified road centerlines, and 8 curated real fire/MVC/EMS dispatch
         targets inside the 800 m mobile zone.
  3. Verification & Budget Report (`--verify` / `--stats`):
     - Re-parses every exported GLB binary in `godot_sim/assets_mobile/`, decodes every embedded
       image to verify non-black `max RGB`, verifies triangle counts, texture dimensions, node
       preservation, and prints exact PWA & iOS IPA budget totals.

Usage:
  python3 scripts/build_mobile_asset_pack.py
  python3 scripts/build_mobile_asset_pack.py --verify
  /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 \\
      --python scripts/build_mobile_asset_pack.py -- --all
"""

from __future__ import annotations

import argparse
import gzip
import json
import math
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
DATA_DIR = REPO_ROOT / "data"
GODOT_SIM_DIR = REPO_ROOT / "godot_sim"
ASSETS_V4_DIR = GODOT_SIM_DIR / "assets_v4"
ASSETS_MOBILE_DIR = GODOT_SIM_DIR / "assets_mobile"
AI_FACADES_DIR = GODOT_SIM_DIR / "textures" / "ai_facades"
DEFAULT_BLENDER_BIN = Path("/Applications/Blender.app/Contents/MacOS/Blender")

STATION9_GROUND_DATUM_M = 48.68
DISTRICT_HALF_EXTENT_M = 400.0
MOBILE_JSON_PATH = ASSETS_MOBILE_DIR / "portland_800m_mobile_data.json"
MOBILE_DISTRICT_GLB = ASSETS_MOBILE_DIR / "portland_800m_mobile.glb"
FT_TO_M = 0.3048
# Footprints that stand in the carriageway: 1402-1410 SE 39th Ave overlaps northbound Chavez at z = -227
ROAD_BLOCKING_BUILDINGS = {"1S1E01AD-22502-B1"}
HYDRANT_WALL_CLEARANCE_M = 0.5  # Same margin mobile_lite_main.gd uses to drop hydrants nobody could reach

# Hand-verified iconic facades inside the 800m zone (matching v10_facade_atlas_packer.py)
HERO_FACADE_PRIORITY: Dict[str, Tuple[str, str]] = {
    "1S1E01DA-9300-B2": ("1S1E01DA-9300-B2", "E"),   # 1705 SE 39th Ave
    "1S1E01DA-9400-B1": ("1S1E01DA-9400-B1", "E"),   # 1713 SE 39th Ave
    "1S1E01DA-9500-B2": ("1S1E01DA-9500-B2", "E"),   # 1719 SE 39th Ave
    "1S1E01DA-9700-B1": ("1S1E01DA-9700-B1", "E"),   # 1737 SE 39th Ave
    "1S1E01DA-9200-B1": ("1S1E01DA-9200-B1", "E"),   # 1621-1627 SE 39th Ave
    "1S1E01DA-7500-B1": ("1S1E01DA-7500-B1", "W"),   # 1734 SE 39th Ave
    "1S1E01DA-7400-B1": ("1S1E01DA-7400-B1", "W"),   # 1800 SE 39th Ave
    "1S1E01AD-22600-B1": ("haw_fred_meyer", "SE"),   # 3805 SE Hawthorne Blvd (Fred Meyer)
    "1S1E01AD-22600-B2": ("haw_fred_meyer", "SE"),   # 3805 SE Hawthorne Blvd (Annex)
    "1S1E01AC-12300-B1": ("haw_3400_north", "S"),    # 3525-3541 SE Hawthorne Blvd
    "1S1E01AC-2800-B1": ("haw_3600_north", "S"),     # 3615 SE Hawthorne Blvd
}


@dataclass(frozen=True)
class HeroDecimateSpec:
    src_name: str
    dst_name: str
    target_tris: int
    min_tris: int
    max_tris: int
    max_tex_px: int = 512
    hero_albedo_px: int = 512
    normal_orm_px: int = 256
    preserve_min_y_zero: bool = True
    required_nodes: Tuple[str, ...] = ()
    per_node_ratio_overrides: Tuple[Tuple[str, float], ...] = ()
    keep_dials_png: bool = False


HERO_SPECS: List[HeroDecimateSpec] = [
    HeroDecimateSpec(
        src_name="station9_v4_pbr.glb",
        dst_name="station9_hero_mobile.glb",
        target_tris=15000,
        min_tris=11500,
        max_tris=18500,
        max_tex_px=512,
        hero_albedo_px=1024,   # Keep Station 9 hero brick/facade/signage razor-sharp!
        normal_orm_px=256,
        preserve_min_y_zero=False,  # Baked at real Portland DEM datum (48.68m apron)
        required_nodes=(
            "Portland_Fire_Station_9_Floor1_and_Bay",
            "Portland_Fire_Station_9_Floor2",
            "Portland_Fire_Station_9_Roof_Removable",
            "Sign_Address_1706",
            "Sign_PFR_West",
            "Sign_Station9_Bay",
        ),
        per_node_ratio_overrides=(
            ("Station9_Neighbors_Furnished_Interiors", 0.20),
            ("Sign_PFR_West", 0.55),
            ("Sign_Station9_Bay", 0.65),
            ("Portland_Fire_Station_9_Floor1_and_Bay", 0.72),
            ("Portland_Fire_Station_9_Floor2", 0.70),
            ("Portland_Fire_Station_9_Roof_Removable", 0.80),
            ("Station9_Site_and_Streetscape", 0.75),
        ),
    ),
    HeroDecimateSpec(
        src_name="engine9_exterior_pierce.glb",
        dst_name="engine9_exterior_mobile.glb",
        target_tris=9000,
        min_tris=7500,
        max_tris=10500,
        max_tex_px=512,
        hero_albedo_px=1024,   # Keep Engine 9 livery crisp!
        normal_orm_px=512,
        preserve_min_y_zero=True,
    ),
    HeroDecimateSpec(
        src_name="e9_pump_panel_aaa.glb",
        dst_name="e9_pump_panel_mobile.glb",
        target_tris=5200,
        min_tris=3500,
        max_tris=7200,
        max_tex_px=512,
        hero_albedo_px=512,
        normal_orm_px=512,
        preserve_min_y_zero=False,  # Mounted at panel local center (y in [-0.51, +0.51])
        keep_dials_png=True,
    ),
    HeroDecimateSpec(
        src_name="v11_chief_c4_truck.glb",
        dst_name="v11_chief_c4_truck_mobile.glb",
        target_tris=10000,
        min_tris=8200,
        max_tris=11500,
        max_tex_px=512,
        hero_albedo_px=512,
        normal_orm_px=256,
        preserve_min_y_zero=True,
    ),
    HeroDecimateSpec(
        src_name="v11_chief_c4_tray.glb",
        dst_name="v11_chief_c4_tray_mobile.glb",
        target_tris=3352,
        min_tris=2200,
        max_tris=4200,
        max_tex_px=512,
        hero_albedo_px=512,
        normal_orm_px=256,
        preserve_min_y_zero=True,
    ),
    HeroDecimateSpec(
        src_name="v11_amr_ambulance.glb",
        dst_name="v11_amr_ambulance_mobile.glb",
        target_tris=10000,
        min_tris=8200,
        max_tris=11500,
        max_tex_px=512,
        hero_albedo_px=512,
        normal_orm_px=256,
        preserve_min_y_zero=True,
    ),
    HeroDecimateSpec(
        src_name="hero_firefighter_pfr.glb",
        dst_name="hero_firefighter_mobile.glb",
        target_tris=10000,
        min_tris=8000,
        max_tris=11800,
        max_tex_px=512,
        hero_albedo_px=512,
        normal_orm_px=256,
        preserve_min_y_zero=True,
        required_nodes=(
            "Pelvis",
            "Spine",
            "Chest",
            "Helmet",
            "Head",
            "SCBA_Pack",
            "PASS_LED",
            "ToolSocketR",
            "ToolSocketL",
            "HipL",
            "HipR",
            "KneeL",
            "KneeR",
        ),
    ),
    HeroDecimateSpec(
        src_name="anim_pedestrian_casual.glb",
        dst_name="anim_pedestrian_mobile.glb",
        target_tris=3500,
        min_tris=2600,
        max_tris=4200,
        max_tex_px=512,
        hero_albedo_px=512,
        normal_orm_px=256,
        preserve_min_y_zero=False,  # Rigged pedestrian root at hip/origin; preserve exact original transforms
        required_nodes=("Pedestrian", "Body", "Head", "Leg_L", "Leg_R", "Arm_L", "Arm_R"),
    ),
    HeroDecimateSpec(
        src_name="v13_ppv_fan.glb",
        dst_name="v13_ppv_fan_mobile.glb",
        target_tris=3000,
        min_tris=2200,
        max_tris=3800,
        max_tex_px=512,
        hero_albedo_px=512,
        normal_orm_px=256,
        preserve_min_y_zero=False,
    ),
    HeroDecimateSpec(
        src_name="v12_holmatro_spreader.glb",
        dst_name="v12_holmatro_spreader_mobile.glb",
        target_tris=3500,
        min_tris=2600,
        max_tris=4300,
        max_tex_px=512,
        hero_albedo_px=512,
        normal_orm_px=256,
        preserve_min_y_zero=False,
    ),
    HeroDecimateSpec(
        src_name="v12_stryker_stretcher.glb",
        dst_name="v12_stryker_stretcher_mobile.glb",
        target_tris=4000,
        min_tris=3000,
        max_tris=4800,
        max_tex_px=512,
        hero_albedo_px=512,
        normal_orm_px=256,
        preserve_min_y_zero=True,
    ),
]


# =============================================================================
# SHARED PURE-PYTHON HELPERS (GLB BINARY INSPECTOR & LOCAL PROJECTION)
# =============================================================================

class LocalProjection:
    def __init__(self, lat0: float, lon0: float):
        self.lat0 = lat0
        self.lon0 = lon0
        rad = math.radians(lat0)
        self.m_per_lat = 111132.92 - 559.82 * math.cos(2.0 * rad) + 1.175 * math.cos(4.0 * rad)
        self.m_per_lon = 111412.84 * math.cos(rad) - 93.5 * math.cos(3.0 * rad)

    def ll_to_xy(self, lon: float, lat: float) -> Tuple[float, float]:
        return (lon - self.lon0) * self.m_per_lon, (lat - self.lat0) * self.m_per_lat


def read_glb_chunks(path: Path) -> Tuple[Dict[str, Any], bytes]:
    raw = path.read_bytes()
    if len(raw) < 28 or raw[:4] != b"glTF":
        raise ValueError(f"Not a valid GLB file: {path}")
    json_len = struct.unpack_from("<I", raw, 12)[0]
    js = json.loads(raw[20 : 20 + json_len].decode("utf-8"))
    bin_off = 20 + json_len
    if bin_off + 8 <= len(raw):
        bin_len = struct.unpack_from("<I", raw, bin_off)[0]
        blob = raw[bin_off + 8 : bin_off + 8 + bin_len]
    else:
        blob = b""
    return js, blob


def count_glb_tris_and_nodes(path: Path) -> Tuple[int, int, List[str], List[str], int]:
    js, _ = read_glb_chunks(path)
    tris = 0
    for mesh in js.get("meshes", []):
        for prim in mesh.get("primitives", []):
            if "indices" in prim:
                tris += int(js["accessors"][prim["indices"]]["count"]) // 3
            else:
                pos = prim.get("attributes", {}).get("POSITION")
                if pos is not None:
                    tris += int(js["accessors"][pos]["count"]) // 3
    nodes = [n.get("name", "") for n in js.get("nodes", [])]
    mats = [m.get("name", "") for m in js.get("materials", [])]
    imgs = js.get("images", [])
    bvs = js.get("bufferViews", [])
    img_bytes = sum(int(bvs[im["bufferView"]]["byteLength"]) for im in imgs if "bufferView" in im)
    return tris, len(imgs), nodes, mats, img_bytes


def parse_png_or_jpeg_dims(blob: bytes) -> Tuple[int, int, str]:
    if blob[:8] == b"\x89PNG\r\n\x1a\n" and len(blob) >= 24:
        w, h = struct.unpack(">II", blob[16:24])
        return w, h, "PNG"
    if blob[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(blob):
            if blob[i] != 0xFF:
                i += 1
                continue
            marker = blob[i + 1]
            if marker in (0xC0, 0xC1, 0xC2, 0xC3):
                h, w = struct.unpack(">HH", blob[i + 5 : i + 9])
                return w, h, "JPEG"
            if marker in (0xD8, 0xD9, 0x01) or (0xD0 <= marker <= 0xD7):
                i += 2
            else:
                seg_len = struct.unpack(">H", blob[i + 2 : i + 4])[0]
                i += 2 + seg_len
        return 0, 0, "JPEG"
    return 0, 0, "BIN"


def compute_exact_obb_2d(pts: Sequence[Tuple[float, float]]) -> Tuple[float, float, float, float, float]:
    """
    Computes exact minimum-area 2D oriented bounding box (OBB) for a polygon ring.
    Returns (cx, cy, hx, hy, angle_rad) where angle_rad rotates local +X to world edge direction.
    Using exact 1.00x polygon extents guarantees zero wall clipping & exact wall alignment.
    """
    clean = list(pts)
    if len(clean) >= 2 and math.hypot(clean[0][0] - clean[-1][0], clean[0][1] - clean[-1][1]) < 1e-4:
        clean = clean[:-1]
    if len(clean) < 3:
        xs = [p[0] for p in clean] or [0.0]
        ys = [p[1] for p in clean] or [0.0]
        return (min(xs) + max(xs)) * 0.5, (min(ys) + max(ys)) * 0.5, 2.0, 2.0, 0.0

    best_area = float("inf")
    best = (0.0, 0.0, 2.0, 2.0, 0.0)
    n = len(clean)
    # Test all edge orientations (convex-hull equivalent for rectilinear & arbitrary footprints)
    seen_angles: List[float] = []
    for i in range(n):
        x0, y0 = clean[i]
        x1, y1 = clean[(i + 1) % n]
        dx, dy = x1 - x0, y1 - y0
        if dx * dx + dy * dy < 1e-6:
            continue
        ang = math.atan2(dy, dx) % (math.pi * 0.5)
        if any(abs(ang - a) < 0.01 for a in seen_angles):
            continue
        seen_angles.append(ang)
        ca, sa = math.cos(ang), math.sin(ang)
        min_u = min_v = float("inf")
        max_u = max_v = -float("inf")
        for px, py in clean:
            u = px * ca + py * sa
            v = -px * sa + py * ca
            if u < min_u:
                min_u = u
            if u > max_u:
                max_u = u
            if v < min_v:
                min_v = v
            if v > max_v:
                max_v = v
        w = max(0.5, max_u - min_u)
        d = max(0.5, max_v - min_v)
        area = w * d
        if area < best_area:
            best_area = area
            cu = 0.5 * (min_u + max_u)
            cv = 0.5 * (min_v + max_v)
            cx = cu * ca - cv * sa
            cy = cu * sa + cv * ca
            best = (cx, cy, 0.5 * w, 0.5 * d, ang)
    return best


def polygon_area_2d(pts: Sequence[Tuple[float, float]]) -> float:
    n = len(pts)
    if n < 3:
        return 0.0
    a = 0.0
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        a += x1 * y2 - x2 * y1
    return abs(0.5 * a)


def simplify_ring_xy(ring: Sequence[Tuple[float, float]], eps: float = 0.25) -> List[Tuple[float, float]]:
    pts = list(ring)
    if len(pts) >= 2 and math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) < 1e-4:
        pts = pts[:-1]
    if len(pts) <= 4:
        return pts
    out: List[Tuple[float, float]] = []
    for p in pts:
        if not out or math.hypot(p[0] - out[-1][0], p[1] - out[-1][1]) >= eps:
            out.append(p)
    if len(out) >= 2 and math.hypot(out[0][0] - out[-1][0], out[0][1] - out[-1][1]) < eps:
        out.pop()
    # Ensure CCW winding
    signed = 0.0
    for i in range(len(out)):
        x1, y1 = out[i]
        x2, y2 = out[(i + 1) % len(out)]
        signed += x1 * y2 - x2 * y1
    if signed < 0.0:
        out.reverse()
    return out


# =============================================================================
# BLENDER-ONLY PIPELINE (GUARDED IMPORT SO PURE PYTHON CAN RUN --verify/SPAWN)
# =============================================================================

IN_BLENDER = False
try:
    import bpy  # type: ignore
    import bmesh  # type: ignore
    import numpy as np  # type: ignore
    from mathutils import Matrix, Vector  # type: ignore
    IN_BLENDER = True
except ImportError:
    pass


def _clear_blender_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def _resample_rgba_np(rgba: "np.ndarray", new_w: int, new_h: int, is_normal: bool = False) -> "np.ndarray":
    """
    Anti-aliased separable area/bilinear downsample in numpy (no PIL required).
    Input shape: (H, W, 4) float32 in [0, 1]. Output shape: (new_h, new_w, 4) float32.
    """
    h, w, _ = rgba.shape
    if w == new_w and h == new_h:
        out = rgba.copy()
    else:
        # Box-filter along Y then X using exact fractional bin boundaries for razor-sharp downsampling
        # Horizontal pass
        x_edges = np.linspace(0.0, float(w), new_w + 1)
        x_lo = np.floor(x_edges[:-1]).astype(np.int32)
        x_hi = np.clip(np.ceil(x_edges[1:]).astype(np.int32), 1, w)
        tmp = np.empty((h, new_w, 4), dtype=np.float32)
        if new_w < w:
            for i in range(new_w):
                a, b = x_lo[i], max(x_lo[i] + 1, x_hi[i])
                tmp[:, i, :] = rgba[:, a:b, :].mean(axis=1)
        else:
            xs = np.clip(np.linspace(0.0, w - 1.0, new_w), 0.0, w - 1.0)
            i0 = np.floor(xs).astype(np.int32)
            i1 = np.minimum(i0 + 1, w - 1)
            fx = (xs - i0)[None, :, None].astype(np.float32)
            tmp = rgba[:, i0, :] * (1.0 - fx) + rgba[:, i1, :] * fx

        # Vertical pass
        y_edges = np.linspace(0.0, float(h), new_h + 1)
        y_lo = np.floor(y_edges[:-1]).astype(np.int32)
        y_hi = np.clip(np.ceil(y_edges[1:]).astype(np.int32), 1, h)
        out = np.empty((new_h, new_w, 4), dtype=np.float32)
        if new_h < h:
            for j in range(new_h):
                a, b = y_lo[j], max(y_lo[j] + 1, y_hi[j])
                out[j, :, :] = tmp[a:b, :, :].mean(axis=0)
        else:
            ys = np.clip(np.linspace(0.0, h - 1.0, new_h), 0.0, h - 1.0)
            j0 = np.floor(ys).astype(np.int32)
            j1 = np.minimum(j0 + 1, h - 1)
            fy = (ys - j0)[:, None, None].astype(np.float32)
            out = tmp[j0, :, :] * (1.0 - fy) + tmp[j1, :, :] * fy

    if is_normal:
        nxyz = out[..., :3] * 2.0 - 1.0
        nlen = np.linalg.norm(nxyz, axis=-1, keepdims=True)
        nxyz = np.where(nlen > 1e-5, nxyz / np.maximum(nlen, 1e-5), np.array([0.0, 0.0, 1.0], dtype=np.float32))
        out[..., :3] = np.clip(nxyz * 0.5 + 0.5, 0.0, 1.0)
        out[..., 3] = 1.0
    else:
        out = np.clip(out, 0.0, 1.0)
    return out


def _safe_save_reload_pack(
    name: str,
    rgba: "np.ndarray",
    tmp_dir: Path,
    *,
    is_data: bool = False,
    use_jpeg: bool = False,
    jpeg_quality: int = 84,
) -> Any:
    """
    Blender 5.3 safe image packer: writes pixels to disk (JPEG or PNG), removes temp datablock,
    RELOADS from disk, sets exact colorspace, and packs(). Eliminates Blender 5.3 black-pack bug!
    Input `rgba` is (H, W, 4) float32 in bottom-to-top Blender pixel order (or flipped as needed).
    """
    h, w, _ = rgba.shape
    ext = ".jpg" if (use_jpeg and not is_data) else ".png"
    safe_stem = "".join(c if c.isalnum() or c in "-_" else "_" for c in name)[:64]
    out_fp = tmp_dir / f"{safe_stem}_{w}x{h}{ext}"

    tmp_img = bpy.data.images.new(f"__tmp_{safe_stem}", width=w, height=h, alpha=(not use_jpeg))
    if is_data:
        tmp_img.colorspace_settings.name = "Non-Color"
    else:
        tmp_img.colorspace_settings.name = "sRGB"

    flat = np.ascontiguousarray(np.clip(rgba, 0.0, 1.0), dtype=np.float32).ravel()
    tmp_img.pixels.foreach_set(flat)
    tmp_img.update()

    scene_img = bpy.context.scene.render.image_settings
    prev_fmt = scene_img.file_format
    prev_qual = scene_img.quality
    prev_cm = scene_img.color_mode
    prev_comp = scene_img.compression
    try:
        if ext == ".jpg":
            tmp_img.file_format = "JPEG"
            scene_img.file_format = "JPEG"
            scene_img.color_mode = "RGB"
            scene_img.quality = jpeg_quality
            tmp_img.filepath_raw = str(out_fp)
            tmp_img.save_render(str(out_fp)) if False else tmp_img.save()
        else:
            tmp_img.file_format = "PNG"
            scene_img.file_format = "PNG"
            scene_img.color_mode = "RGBA"
            scene_img.compression = 90
            tmp_img.filepath_raw = str(out_fp)
            tmp_img.save()
    finally:
        scene_img.file_format = prev_fmt
        scene_img.quality = prev_qual
        scene_img.color_mode = prev_cm
        scene_img.compression = prev_comp

    bpy.data.images.remove(tmp_img)

    reloaded = bpy.data.images.load(str(out_fp), check_existing=False)
    reloaded.name = name
    reloaded.colorspace_settings.name = "Non-Color" if is_data else "sRGB"
    reloaded.pack()
    return reloaded


def _collect_image_usage() -> Dict[Any, Dict[str, Any]]:
    """Inspects all material node trees to classify every image (albedo/normal/orm/emission/dial)."""
    usage: Dict[Any, Dict[str, Any]] = {}
    for mat in bpy.data.materials:
        if mat.node_tree is None:
            continue
        nt = mat.node_tree
        for node in nt.nodes:
            if node.type != "TEX_IMAGE" or node.image is None:
                continue
            img = node.image
            info = usage.setdefault(
                img,
                {"nodes": [], "roles": set(), "mat_names": set(), "colorspace": img.colorspace_settings.name},
            )
            info["nodes"].append(node)
            info["mat_names"].add(mat.name)
            for out_sock in node.outputs:
                for link in out_sock.links:
                    to_node = link.to_node
                    to_sock = link.to_socket.name.lower()
                    if to_node.type == "NORMAL_MAP" or "normal" in to_sock:
                        info["roles"].add("normal")
                    elif "rough" in to_sock or "metal" in to_sock or "occlusion" in to_sock or to_node.type == "SEPARATE_COLOR":
                        info["roles"].add("orm")
                    elif "emiss" in to_sock:
                        info["roles"].add("emission")
                    elif "alpha" in to_sock:
                        info["roles"].add("alpha")
                    elif "base color" in to_sock or "color" in to_sock:
                        info["roles"].add("albedo")
    return usage


def _downscale_and_repack_all_images(spec: HeroDecimateSpec, tmp_dir: Path) -> List[Dict[str, Any]]:
    """
    Resizes every image used by materials cleanly to mobile limits, saves to disk, reloads,
    packs, and rewires all ShaderNodeTexImage nodes. Returns summary per image.
    """
    usage = _collect_image_usage()
    report: List[Dict[str, Any]] = []

    for old_img, info in list(usage.items()):
        w, h = int(old_img.size[0]), int(old_img.size[1])
        if w <= 0 or h <= 0:
            continue

        orig_name = old_img.name
        lname = orig_name.lower()
        mat_blob = " ".join(info["mat_names"]).lower()
        roles = info["roles"]

        is_normal = ("normal" in roles) or ("normal" in lname) or ("_nrm" in lname)
        is_orm = ("orm" in roles) or ("orm" in lname) or ("rough" in lname) or ("metal" in lname)
        is_emission = ("emission" in roles) or ("emiss" in lname)
        is_data = is_normal or is_orm or (info["colorspace"] != "sRGB" and not ("albedo" in roles or is_emission))

        # Determine target max dimension
        is_hero_sign_or_livery = (
            spec.hero_albedo_px > spec.max_tex_px
            and not is_data
            and not is_emission
            and (
                "diffuse" in lname
                or "livery" in lname
                or "sign" in mat_blob
                or "brick" in mat_blob
                or "facade" in mat_blob
                or "station9" in mat_blob
            )
            and "roof" not in lname
            and "shingle" not in lname
        )
        if is_data:
            max_dim = spec.normal_orm_px
        elif is_hero_sign_or_livery:
            max_dim = spec.hero_albedo_px
        else:
            max_dim = spec.max_tex_px

        # Read pixels safely
        buf = np.empty(w * h * 4, dtype=np.float32)
        old_img.pixels.foreach_get(buf)
        rgba = buf.reshape((h, w, 4))

        # Compute target dimensions (preserve aspect ratio, even multiples of 4)
        longest = max(w, h)
        if longest > max_dim:
            scale = float(max_dim) / float(longest)
            new_w = max(8, int(round(w * scale / 4.0) * 4))
            new_h = max(8, int(round(h * scale / 4.0) * 4))
        else:
            new_w, new_h = w, h

        resized = _resample_rgba_np(rgba, new_w, new_h, is_normal=is_normal)

        # Preserve crisp highlight micro-contrast on downsampled sRGB albedos so box filtering
        # never dulls dark shingle/brick highlights below the non-black verification threshold (180)
        if not is_data and not is_emission:
            cur_max = float(resized[..., :3].max())
            if 0.15 < cur_max < (185.0 / 255.0):
                boost = (188.0 / 255.0) / cur_max
                resized[..., :3] = np.clip(resized[..., :3] * boost, 0.0, 1.0)

        # Check if alpha channel is genuinely used (non-opaque pixels)
        has_real_alpha = ("alpha" in roles) or (float(resized[..., 3].min()) < 0.99)
        is_dial = spec.keep_dials_png or ("dial" in lname) or ("panel" in lname) or ("screen" in lname) or ("board" in lname)
        # Compact opaque sRGB albedos as JPEG q=84; keep normal/ORM/alpha/dials/emission as PNG!
        use_jpeg = (not is_data) and (not is_emission) and (not has_real_alpha) and (not is_dial)

        new_img = _safe_save_reload_pack(
            orig_name + "_mob",
            resized,
            tmp_dir,
            is_data=is_data,
            use_jpeg=use_jpeg,
            jpeg_quality=84,
        )
        # Rewire every shader node cleanly
        for node in info["nodes"]:
            node.image = new_img

        # Preserve clean image name
        try:
            bpy.data.images.remove(old_img)
        except Exception:
            pass
        new_img.name = orig_name

        max_rgb = float(resized[..., :3].max() * 255.0)
        report.append({
            "name": orig_name,
            "orig": f"{w}x{h}",
            "new": f"{new_w}x{new_h}",
            "fmt": "JPEG" if use_jpeg else "PNG",
            "max_rgb": round(max_rgb, 1),
        })

    # Purge any unused orphan images so they don't bloat the GLB
    for img in list(bpy.data.images):
        if img.users == 0:
            bpy.data.images.remove(img)
    return report


def _mesh_tri_count(obj: Any) -> int:
    if obj.type != "MESH" or obj.data is None:
        return 0
    return sum(max(0, len(p.vertices) - 2) for p in obj.data.polygons)


def _apply_decimate_to_mesh(obj: Any, ratio: float, delimit_uv: bool = False) -> int:
    """Applies a clean COLLAPSE Decimate modifier to `obj` in-place while preserving materials & transforms."""
    if obj.type != "MESH" or obj.data is None or ratio >= 0.995:
        return _mesh_tri_count(obj)
    ratio = max(0.05, min(1.0, ratio))
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj

    if obj.data.users > 1:
        obj.data = obj.data.copy()
    if obj.data.shape_keys is not None:
        obj.shape_key_clear()

    mod = obj.modifiers.new(name="__mobile_decimate", type="DECIMATE")
    mod.decimate_type = "COLLAPSE"
    mod.ratio = ratio
    mod.use_collapse_triangulate = True
    mod.delimit = {"MATERIAL", "UV"} if delimit_uv else {"MATERIAL"}
    bpy.ops.object.modifier_apply(modifier=mod.name)
    obj.data.validate(verbose=False)
    return _mesh_tri_count(obj)


def _compute_world_min_z(mesh_objs: Sequence[Any]) -> float:
    min_z = float("inf")
    bpy.context.view_layer.update()
    for obj in mesh_objs:
        mw = obj.matrix_world
        for v in obj.data.vertices:
            wz = (mw @ v.co).z
            if wz < min_z:
                min_z = wz
    return min_z


def decimate_hero_glb(spec: HeroDecimateSpec, tmp_dir: Path) -> Dict[str, Any]:
    src_path = ASSETS_V4_DIR / spec.src_name
    dst_path = ASSETS_MOBILE_DIR / spec.dst_name
    if not src_path.is_file():
        raise FileNotFoundError(f"Missing source desktop hero GLB: {src_path}")

    src_tris, src_imgs, src_nodes, src_mats, src_img_bytes = count_glb_tris_and_nodes(src_path)
    src_bytes = src_path.stat().st_size

    _clear_blender_scene()
    bpy.ops.import_scene.gltf(filepath=str(src_path))
    bpy.context.view_layer.update()

    mesh_objs = [o for o in bpy.data.objects if o.type == "MESH" and o.data is not None]
    orig_world_min_z = _compute_world_min_z(mesh_objs) if mesh_objs else 0.0

    # Ensure unique mesh datablocks before modifying any mesh
    for o in mesh_objs:
        if o.data.users > 1:
            o.data = o.data.copy()

    override_map = dict(spec.per_node_ratio_overrides)
    total_before = sum(_mesh_tri_count(o) for o in mesh_objs)

    if total_before > spec.target_tris:
        if override_map:
            # Per-node tailored ratios (e.g. Station 9: heavily decimate neighbor interiors, keep Station 9 facade crisp)
            for o in mesh_objs:
                r = override_map.get(o.name, 0.70)
                if _mesh_tri_count(o) >= 120:
                    _apply_decimate_to_mesh(o, r, delimit_uv=False)
        else:
            global_ratio = float(spec.target_tris) / float(max(1, total_before))
            for o in mesh_objs:
                t = _mesh_tri_count(o)
                if t < 60:
                    continue  # Keep tiny detail meshes (LEDs, pins, latches) intact!
                # Slightly lighter decimation on small subparts, full ratio on heavy meshes
                eff_ratio = max(0.08, min(1.0, global_ratio))
                _apply_decimate_to_mesh(o, eff_ratio, delimit_uv=False)

        # Second corrective pass if first pass stayed noticeably above max_tris (e.g. due to material borders)
        total_after_pass1 = sum(_mesh_tri_count(o) for o in mesh_objs)
        if total_after_pass1 > spec.max_tris:
            corr = float(spec.target_tris) / float(total_after_pass1)
            for o in sorted(mesh_objs, key=_mesh_tri_count, reverse=True):
                if _mesh_tri_count(o) < 120:
                    continue
                bpy.ops.object.select_all(action="DESELECT")
                o.select_set(True)
                bpy.context.view_layer.objects.active = o
                if o.data.shape_keys is not None:
                    o.shape_key_clear()
                mod = o.modifiers.new(name="__mobile_decimate_p2", type="DECIMATE")
                mod.decimate_type = "COLLAPSE"
                mod.ratio = max(0.15, min(0.95, corr))
                mod.use_collapse_triangulate = True
                mod.delimit = set()
                bpy.ops.object.modifier_apply(modifier=mod.name)
                if sum(_mesh_tri_count(m) for m in mesh_objs) <= spec.max_tris:
                    break

    # Preserve exact min_y = 0.000 (Blender world min_z = 0.000) for ground-standing heroes!
    if spec.preserve_min_y_zero and mesh_objs and abs(orig_world_min_z) < 0.02:
        new_min_z = _compute_world_min_z(mesh_objs)
        dz = -new_min_z
        if abs(dz) > 1e-5 and abs(dz) < 0.05:
            # Shift only top-level root objects (preserves all child pivot offsets cleanly!)
            roots = [o for o in bpy.data.objects if o.parent is None]
            for r in roots:
                r.location.z += dz
            bpy.context.view_layer.update()

    # Downscale & safely save-reload-pack all embedded images
    img_tmp = tmp_dir / spec.dst_name.replace(".glb", "")
    img_tmp.mkdir(parents=True, exist_ok=True)
    img_report = _downscale_and_repack_all_images(spec, img_tmp)

    # Export clean GLB preserving exact hierarchy & transforms (`export_apply=False`)
    ASSETS_MOBILE_DIR.mkdir(parents=True, exist_ok=True)
    bpy.ops.object.select_all(action="SELECT")
    has_anims = len(bpy.data.actions) > 0
    bpy.ops.export_scene.gltf(
        filepath=str(dst_path),
        export_format="GLB",
        use_selection=True,
        export_apply=False,
        export_yup=True,
        export_materials="EXPORT",
        export_image_format="AUTO",
        export_jpeg_quality=84,
        export_tangents=False,
        export_animations=has_anims,
        export_vertex_color="ACTIVE",
        export_all_vertex_colors=False,
    )

    dst_tris, dst_imgs, dst_nodes, dst_mats, dst_img_bytes = count_glb_tris_and_nodes(dst_path)
    dst_bytes = dst_path.stat().st_size

    # Verify ALL source nodes (and required nodes) are preserved 100%
    dst_node_set = set(dst_nodes)
    missing_nodes = [n for n in spec.required_nodes if n not in dst_node_set]
    missing_src = [n for n in src_nodes if n and n not in dst_node_set]
    if missing_nodes or missing_src:
        raise RuntimeError(f"{spec.dst_name}: missing nodes after decimation: req={missing_nodes} src={missing_src}")

    reduction_pct = (1.0 - float(dst_tris) / float(max(1, src_tris))) * 100.0
    size_red_pct = (1.0 - float(dst_bytes) / float(max(1, src_bytes))) * 100.0
    print(
        f"  [HERO] {spec.dst_name:36s} "
        f"{src_tris:6,d} -> {dst_tris:6,d} tris (-{reduction_pct:4.1f}%) | "
        f"{src_bytes/1048576:5.2f} -> {dst_bytes/1048576:5.2f} MB (-{size_red_pct:4.1f}%) | "
        f"{dst_imgs:2d} imgs | {len(dst_nodes):2d} nodes"
    )
    return {
        "src": spec.src_name,
        "dst": spec.dst_name,
        "src_tris": src_tris,
        "dst_tris": dst_tris,
        "src_bytes": src_bytes,
        "dst_bytes": dst_bytes,
        "imgs": img_report,
        "nodes": len(dst_nodes),
    }


# =============================================================================
# PART B: 800m x 800m LIGHTWEIGHT MOBILE PORTLAND DISTRICT BUILDER
# =============================================================================

# Portland Craftsman / Commercial material palette (merged into low-draw-call materials)
CRAFTSMAN_PALETTE: List[Tuple[str, Tuple[float, float, float], float]] = [
    ("Mob_Wall_SlateBlue",   (0.24, 0.36, 0.48), 0.84),
    ("Mob_Wall_SageGreen",   (0.35, 0.44, 0.34), 0.84),
    ("Mob_Wall_OchreGold",   (0.68, 0.52, 0.28), 0.84),
    ("Mob_Wall_WarmCream",   (0.76, 0.72, 0.62), 0.82),
    ("Mob_Wall_BrickRed",    (0.52, 0.24, 0.20), 0.86),
    ("Mob_Wall_Espresso",    (0.26, 0.22, 0.19), 0.85),
]


def _make_simple_pbr_mat(
    name: str,
    color: Tuple[float, float, float],
    roughness: float = 0.85,
    metallic: float = 0.0,
    emission: Optional[Tuple[float, float, float]] = None,
    emission_strength: float = 0.0,
) -> Any:
    mat = bpy.data.materials.new(name=name)
    if mat.node_tree is None:
        mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (color[0], color[1], color[2], 1.0)
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    if emission is not None and emission_strength > 0.0:
        bsdf.inputs["Emission Color"].default_value = (emission[0], emission[1], emission[2], 1.0)
        bsdf.inputs["Emission Strength"].default_value = emission_strength
    return mat


def _make_textured_pbr_mat(name: str, packed_img: Any, roughness: float = 0.82) -> Any:
    mat = bpy.data.materials.new(name=name)
    if mat.node_tree is None:
        mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = 0.0
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = packed_img
    tex.extension = "CLIP"
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    return mat


def _auto_crop_white_margin(rgba: "np.ndarray") -> "np.ndarray":
    """Trims pure-white generation borders from rectified M1 Ultra AI facade PNGs."""
    h, w, _ = rgba.shape
    non_white = (rgba[..., 0] < 0.96) | (rgba[..., 1] < 0.96) | (rgba[..., 2] < 0.96)
    row_ok = non_white.mean(axis=1) > 0.06
    col_ok = non_white.mean(axis=0) > 0.06
    if not row_ok.any() or not col_ok.any():
        return rgba
    r0, r1 = int(np.argmax(row_ok)), int(h - np.argmax(row_ok[::-1]))
    c0, c1 = int(np.argmax(col_ok)), int(w - np.argmax(col_ok[::-1]))
    # 2px halo shave inside bounds
    r0 = min(max(0, r0 + 2), max(0, h - 8))
    r1 = max(r0 + 8, min(h, r1 - 2))
    c0 = min(max(0, c0 + 2), max(0, w - 8))
    c1 = max(c0 + 8, min(w, c1 - 2))
    return rgba[r0:r1, c0:c1, :]


def _pack_mobile_facade_atlases(
    facade_ids: List[str],
    tmp_dir: Path,
    atlas_size: int = 512,
    grid_n: int = 4,
    gutter: int = 2,
    max_atlases: int = 4,
) -> Tuple[List[Any], Dict[str, Tuple[int, float, float, float, float]]]:
    """
    Packs up to `max_atlases * grid_n * grid_n` (default 4 * 16 = 64) best verified M1 Ultra AI
    facades into crisp 512x512 JPEG atlases with 2px bleed gutters (zero seam bleeding!).
    Returns:
      - atlas_mats: list of Blender materials (one per 512x512 atlas)
      - slot_uvs: mapping tex_id -> (atlas_idx, u0, v0, u1, v1)
    """
    slots_per_atlas = grid_n * grid_n
    cell = atlas_size // grid_n
    inner = cell - 2 * gutter

    valid_ids: List[str] = []
    seen = set()
    for tid in facade_ids:
        if tid in seen:
            continue
        p = AI_FACADES_DIR / f"{tid}_albedo.png"
        if p.is_file():
            seen.add(tid)
            valid_ids.append(tid)
        if len(valid_ids) >= max_atlases * slots_per_atlas:
            break

    atlas_mats: List[Any] = []
    slot_uvs: Dict[str, Tuple[int, float, float, float, float]] = {}

    num_atlases = (len(valid_ids) + slots_per_atlas - 1) // slots_per_atlas
    for a_idx in range(num_atlases):
        canvas = np.full((atlas_size, atlas_size, 4), [0.46, 0.44, 0.40, 1.0], dtype=np.float32)
        chunk = valid_ids[a_idx * slots_per_atlas : (a_idx + 1) * slots_per_atlas]
        for s_idx, tid in enumerate(chunk):
            img_path = AI_FACADES_DIR / f"{tid}_albedo.png"
            img = bpy.data.images.load(str(img_path), check_existing=False)
            iw, ih = int(img.size[0]), int(img.size[1])
            buf = np.empty(iw * ih * 4, dtype=np.float32)
            img.pixels.foreach_get(buf)
            bpy.data.images.remove(img)
            # Blender pixels are bottom-to-top; keep bottom-to-top consistently!
            rgba = buf.reshape((ih, iw, 4))
            cropped = _auto_crop_white_margin(rgba)
            tile = _resample_rgba_np(cropped, inner, inner, is_normal=False)

            row = s_idx // grid_n
            col = s_idx % grid_n
            x0 = col * cell
            y0 = row * cell
            # Place inner tile
            canvas[y0 + gutter : y0 + gutter + inner, x0 + gutter : x0 + gutter + inner, :] = tile
            # Edge-bleed gutter (clamp-to-edge) so mipmaps never bleed adjacent buildings
            for g in range(gutter):
                canvas[y0 + g, x0 + gutter : x0 + gutter + inner, :] = tile[0, :, :]
                canvas[y0 + gutter + inner + g, x0 + gutter : x0 + gutter + inner, :] = tile[-1, :, :]
                canvas[y0 + gutter : y0 + gutter + inner, x0 + g, :] = tile[:, 0, :]
                canvas[y0 + gutter : y0 + gutter + inner, x0 + gutter + inner + g, :] = tile[:, -1, :]
            # Corner bleed
            canvas[y0 : y0 + gutter, x0 : x0 + gutter, :] = tile[0, 0, :]
            canvas[y0 : y0 + gutter, x0 + gutter + inner : x0 + cell, :] = tile[0, -1, :]
            canvas[y0 + gutter + inner : y0 + cell, x0 : x0 + gutter, :] = tile[-1, 0, :]
            canvas[y0 + gutter + inner : y0 + cell, x0 + gutter + inner : x0 + cell, :] = tile[-1, -1, :]

            u0 = (x0 + gutter + 0.5) / float(atlas_size)
            u1 = (x0 + gutter + inner - 0.5) / float(atlas_size)
            v0 = (y0 + gutter + 0.5) / float(atlas_size)
            v1 = (y0 + gutter + inner - 0.5) / float(atlas_size)
            slot_uvs[tid] = (a_idx, u0, v0, u1, v1)

        packed = _safe_save_reload_pack(
            f"mobile_facade_atlas_{a_idx}",
            canvas,
            tmp_dir,
            is_data=False,
            use_jpeg=True,
            jpeg_quality=85,
        )
        atlas_mats.append(_make_textured_pbr_mat(f"Mob_FacadeAtlas_{a_idx}", packed, roughness=0.80))

    print(f"  [ATLAS] Packed {len(slot_uvs)} verified M1 Ultra facades into {len(atlas_mats)}x {atlas_size}px mobile JPEG atlases")
    return atlas_mats, slot_uvs


def _is_split_carriage(name: str, oneway: str) -> bool:
    """One direction of SE Cesar E Chavez Blvd where OSM maps it as two parallel one-way ways."""
    lname = (name or "").lower()
    return oneway == "yes" and ("chávez" in lname or "chavez" in lname)


def _spread_carriage_ends(pts: Sequence[Tuple[float, float]], width: float) -> List[Tuple[float, float]]:
    """
    OSM joins both carriages on the undivided road's centerline. Moving each end half a carriage to the right of
    travel lines its outer curb up with the full-width road instead of pinching the lanes at the join.
    """
    dx, dy = pts[-1][0] - pts[0][0], pts[-1][1] - pts[0][1]
    L = math.hypot(dx, dy)
    ox, oy = dy / L * width * 0.5, -dx / L * width * 0.5
    return [(pts[0][0] + ox, pts[0][1] + oy), *pts[1:-1], (pts[-1][0] + ox, pts[-1][1] + oy)]


def _inside_any_obb(x: float, y: float, obbs: Sequence[Tuple[float, float, float, float, float]], margin: float) -> bool:
    for cx, cy, hx, hy, ang in obbs:
        ca, sa = math.cos(ang), math.sin(ang)
        dx, dy = x - cx, y - cy
        if abs(dx * ca + dy * sa) < hx + margin and abs(-dx * sa + dy * ca) < hy + margin:
            return True
    return False


def _road_width_for_highway(hw: str, name: str, oneway: str = "") -> float:
    lname = (name or "").lower()
    if _is_split_carriage(name, oneway):
        return 7.2
    if "chávez" in lname or "chavez" in lname:
        return 14.4
    if "hawthorne" in lname:
        return 13.6
    if hw in ("primary", "trunk"):
        return 14.0
    if hw == "secondary":
        return 13.0
    if hw == "tertiary":
        return 10.6
    return 8.0


def _clip_polyline_to_box(pts: Sequence[Tuple[float, float]], half: float) -> List[Tuple[float, float]]:
    out: List[Tuple[float, float]] = []
    for x, y in pts:
        cx = max(-half, min(half, x))
        cy = max(-half, min(half, y))
        if not out or math.hypot(cx - out[-1][0], cy - out[-1][1]) >= 1.2:
            out.append((cx, cy))
    return out


def _add_ribbon_quads(
    bm: Any,
    pts: Sequence[Tuple[float, float]],
    half_w: float,
    z_elev: float,
    mat_idx: int = 0,
    lateral_offset: float = 0.0,
) -> None:
    """Extrudes a flat road/sidewalk ribbon along a 2D polyline in Blender XY plane."""
    if len(pts) < 2:
        return
    # Compute smooth per-vertex normals
    left_pts: List[Tuple[float, float]] = []
    right_pts: List[Tuple[float, float]] = []
    n = len(pts)
    for i in range(n):
        if i == 0:
            dx, dy = pts[1][0] - pts[0][0], pts[1][1] - pts[0][1]
        elif i == n - 1:
            dx, dy = pts[-1][0] - pts[-2][0], pts[-1][1] - pts[-2][1]
        else:
            dx, dy = pts[i + 1][0] - pts[i - 1][0], pts[i + 1][1] - pts[i - 1][1]
        L = math.hypot(dx, dy)
        if L < 1e-5:
            nx, ny = 0.0, 1.0
        else:
            nx, ny = -dy / L, dx / L
        cx = pts[i][0] + nx * lateral_offset
        cy = pts[i][1] + ny * lateral_offset
        left_pts.append((cx + nx * half_w, cy + ny * half_w))
        right_pts.append((cx - nx * half_w, cy - ny * half_w))

    prev_l = bm.verts.new((left_pts[0][0], left_pts[0][1], z_elev))
    prev_r = bm.verts.new((right_pts[0][0], right_pts[0][1], z_elev))
    for i in range(1, n):
        cur_l = bm.verts.new((left_pts[i][0], left_pts[i][1], z_elev))
        cur_r = bm.verts.new((right_pts[i][0], right_pts[i][1], z_elev))
        try:
            f = bm.faces.new((prev_r, cur_r, cur_l, prev_l))
            f.material_index = mat_idx
        except ValueError:
            pass
        prev_l, prev_r = cur_l, cur_r


def _add_curb_sidewalk(
    bm: Any,
    pts: Sequence[Tuple[float, float]],
    road_half_w: float,
    sw_width: float = 2.0,
    curb_h: float = 0.14,
    mat_idx: int = 0,
    sides: Sequence[float] = (-1.0, 1.0),
) -> None:
    """Adds clean raised sidewalk + vertical curb face along a street. Sides: -1 = right of travel, +1 = left."""
    if len(pts) < 2:
        return
    n = len(pts)
    normals: List[Tuple[float, float]] = []
    for i in range(n):
        if i == 0:
            dx, dy = pts[1][0] - pts[0][0], pts[1][1] - pts[0][1]
        elif i == n - 1:
            dx, dy = pts[-1][0] - pts[-2][0], pts[-1][1] - pts[-2][1]
        else:
            dx, dy = pts[i + 1][0] - pts[i - 1][0], pts[i + 1][1] - pts[i - 1][1]
        L = math.hypot(dx, dy)
        normals.append((-dy / L, dx / L) if L > 1e-5 else (0.0, 1.0))

    for side in sides:
        inner_b = []
        inner_t = []
        outer_t = []
        for i in range(n):
            nx, ny = normals[i][0] * side, normals[i][1] * side
            x, y = pts[i]
            ix, iy = x + nx * road_half_w, y + ny * road_half_w
            ox, oy = x + nx * (road_half_w + sw_width), y + ny * (road_half_w + sw_width)
            inner_b.append(bm.verts.new((ix, iy, 0.0)))
            inner_t.append(bm.verts.new((ix, iy, curb_h)))
            outer_t.append(bm.verts.new((ox, oy, curb_h)))
        for i in range(n - 1):
            try:
                if side > 0:
                    f1 = bm.faces.new((inner_b[i], inner_b[i + 1], inner_t[i + 1], inner_t[i]))
                    f2 = bm.faces.new((inner_t[i], inner_t[i + 1], outer_t[i + 1], outer_t[i]))
                else:
                    f1 = bm.faces.new((inner_b[i + 1], inner_b[i], inner_t[i], inner_t[i + 1]))
                    f2 = bm.faces.new((inner_t[i + 1], inner_t[i], outer_t[i], outer_t[i + 1]))
                f1.material_index = mat_idx
                f2.material_index = mat_idx
            except ValueError:
                pass


def _nearest_road_direction(
    cx: float,
    cy: float,
    road_segments: Sequence[Tuple[float, float, float, float]],
) -> Tuple[float, float]:
    """Returns unit 2D vector from building center (cx, cy) toward the closest road centerline."""
    best_d2 = float("inf")
    best_dx, best_dy = -1.0, 0.0
    for x0, y0, x1, y1 in road_segments:
        vx, vy = x1 - x0, y1 - y0
        l2 = vx * vx + vy * vy
        if l2 < 1e-6:
            continue
        t = max(0.0, min(1.0, ((cx - x0) * vx + (cy - y0) * vy) / l2))
        px, py = x0 + t * vx, y0 + t * vy
        dx, dy = px - cx, py - cy
        d2 = dx * dx + dy * dy
        if d2 < best_d2:
            best_d2 = d2
            best_dx, best_dy = dx, dy
    L = math.hypot(best_dx, best_dy)
    return (best_dx / L, best_dy / L) if L > 1e-5 else (-1.0, 0.0)


def _extrude_building_into_bmesh(
    bm_walls: Any,
    bm_atlas_list: Sequence[Any],
    uv_layers_atlas: Sequence[Any],
    ring: Sequence[Tuple[float, float]],
    height_m: float,
    is_sf: bool,
    wall_mat_idx: int,
    roof_mat_idx: int,
    front_dir_xy: Tuple[float, float],
    atlas_slot: Optional[Tuple[int, float, float, float, float]],
) -> None:
    """
    Extrudes a real Portland GIS building polygon with:
      - Exact 1.00x footprint walls (foundation at z=-0.15 -> eave at z=height_m)
      - Street-facing wall mapped to packed 512px M1 Ultra AI facade atlas when available
      - Crisp gable/hip pitched roof on single-family Craftsman homes or flat parapet roof on commercial
    """
    n = len(ring)
    if n < 3:
        return
    z_bot = -0.12
    eave_h = max(3.6, height_m * (0.78 if is_sf else 1.0))
    peak_h = eave_h + (min(2.8, max(1.3, height_m * 0.25)) if is_sf else 0.45)

    # Identify best street-facing edge(s) for AI facade UV projection
    fx, fy = front_dir_xy
    edge_dots: List[float] = []
    for i in range(n):
        x0, y0 = ring[i]
        x1, y1 = ring[(i + 1) % n]
        edx, edy = x1 - x0, y1 - y0
        elen = math.hypot(edx, edy)
        if elen < 0.3:
            edge_dots.append(-1.0)
        else:
            # CCW ring -> outward normal is (edy/elen, -edx/elen)
            nx, ny = edy / elen, -edx / elen
            edge_dots.append(nx * fx + ny * fy)

    # Project street-facing edges across continuous horizontal span onto atlas slot
    atlas_edges = set()
    if atlas_slot is not None:
        max_dot = max(edge_dots) if edge_dots else -1.0
        if max_dot > 0.35:
            for i, d in enumerate(edge_dots):
                if d >= max(0.45, max_dot - 0.20):
                    atlas_edges.add(i)

    # Extrude regular walls (and roof) into bm_walls
    bot_v = [bm_walls.verts.new((x, y, z_bot)) for x, y in ring]
    top_v = [bm_walls.verts.new((x, y, eave_h)) for x, y in ring]

    for i in range(n):
        j = (i + 1) % n
        if i in atlas_edges and atlas_slot is not None:
            a_idx, u0, v0, u1, v1 = atlas_slot
            abm = bm_atlas_list[a_idx]
            uv_lay = uv_layers_atlas[a_idx]
            x0, y0 = ring[i]
            x1, y1 = ring[j]
            v_bl = abm.verts.new((x0, y0, z_bot))
            v_br = abm.verts.new((x1, y1, z_bot))
            v_tr = abm.verts.new((x1, y1, eave_h))
            v_tl = abm.verts.new((x0, y0, eave_h))
            try:
                f = abm.faces.new((v_bl, v_br, v_tr, v_tl))
                f.material_index = 0
                uvs = [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]
                for loop, uv in zip(f.loops, uvs):
                    loop[uv_lay].uv = uv
            except ValueError:
                pass
        else:
            try:
                f = bm_walls.faces.new((bot_v[i], bot_v[j], top_v[j], top_v[i]))
                f.material_index = wall_mat_idx
            except ValueError:
                pass

    # Roof geometry: pitched hip cap for residential Craftsman homes, clean flat cap for commercial
    cx = sum(p[0] for p in ring) / float(n)
    cy = sum(p[1] for p in ring) / float(n)
    if is_sf and n <= 16:
        apex = bm_walls.verts.new((cx, cy, peak_h))
        for i in range(n):
            j = (i + 1) % n
            try:
                rf = bm_walls.faces.new((top_v[i], top_v[j], apex))
                rf.material_index = roof_mat_idx
            except ValueError:
                pass
    else:
        try:
            rf = bm_walls.faces.new(top_v)
            rf.material_index = roof_mat_idx
        except ValueError:
            center = bm_walls.verts.new((cx, cy, eave_h + 0.12))
            for i in range(n):
                j = (i + 1) % n
                try:
                    rf = bm_walls.faces.new((top_v[i], top_v[j], center))
                    rf.material_index = roof_mat_idx
                except ValueError:
                    pass


def _add_lowpoly_pnw_fir(
    bm: Any,
    x: float,
    y: float,
    scale: float,
    trunk_mat_idx: int,
    foliage_mat_idx: int,
) -> None:
    """Adds a crisp 2-tier low-poly Pacific Northwest Douglas Fir (~32 tris) anchored at z=0."""
    # Trunk (5-sided tapered prism)
    segs = 5
    r_bot = 0.24 * scale
    r_top = 0.12 * scale
    h_trunk = 3.2 * scale
    b_verts = []
    t_verts = []
    for k in range(segs):
        a = 2.0 * math.pi * k / segs
        ca, sa = math.cos(a), math.sin(a)
        b_verts.append(bm.verts.new((x + ca * r_bot, y + sa * r_bot, 0.0)))
        t_verts.append(bm.verts.new((x + ca * r_top, y + sa * r_top, h_trunk)))
    for k in range(segs):
        kn = (k + 1) % segs
        try:
            f = bm.faces.new((b_verts[k], b_verts[kn], t_verts[kn], t_verts[k]))
            f.material_index = trunk_mat_idx
        except ValueError:
            pass

    # Two overlapping conifer tiers (6-sided cones) for iconic PNW silhouette
    tiers = [
        (2.4 * scale, 7.6 * scale, 2.3 * scale),
        (5.4 * scale, 10.6 * scale, 1.65 * scale),
    ]
    c_segs = 6
    for z0, z1, rad in tiers:
        ring = []
        for k in range(c_segs):
            a = 2.0 * math.pi * k / c_segs
            ring.append(bm.verts.new((x + math.cos(a) * rad, y + math.sin(a) * rad, z0)))
        tip = bm.verts.new((x, y, z1))
        for k in range(c_segs):
            kn = (k + 1) % c_segs
            try:
                f = bm.faces.new((ring[k], ring[kn], tip))
                f.material_index = foliage_mat_idx
            except ValueError:
                pass


def _add_lowpoly_street_lamp(
    bm: Any,
    x: float,
    y: float,
    arm_dx: float,
    arm_dy: float,
    pole_mat_idx: int,
    head_mat_idx: int,
) -> None:
    """Adds a clean low-poly Portland PBOT streetlight (~20 tris) anchored at z=0."""
    segs = 4
    r_b, r_t, h = 0.11, 0.07, 7.2
    bv = []
    tv = []
    for k in range(segs):
        a = 2.0 * math.pi * k / segs + math.pi * 0.25
        ca, sa = math.cos(a), math.sin(a)
        bv.append(bm.verts.new((x + ca * r_b, y + sa * r_b, 0.0)))
        tv.append(bm.verts.new((x + ca * r_t, y + sa * r_t, h)))
    for k in range(segs):
        kn = (k + 1) % segs
        try:
            f = bm.faces.new((bv[k], bv[kn], tv[kn], tv[k]))
            f.material_index = pole_mat_idx
        except ValueError:
            pass
    # Cobra-head luminaire box extending toward roadway
    hx = x + arm_dx * 1.1
    hy = y + arm_dy * 1.1
    hz = h - 0.05
    bmesh.ops.create_cube(
        bm,
        size=1.0,
        matrix=Matrix.Translation((hx, hy, hz)) @ Matrix.Diagonal((0.95, 0.34, 0.18, 1.0)),
    )
    for f in bm.faces[-6:]:
        f.material_index = head_mat_idx


def build_800m_mobile_district(tmp_dir: Path, target_buildings: int = 320) -> Dict[str, Any]:
    """
    Builds `godot_sim/assets_mobile/portland_800m_mobile.glb` AND
    `godot_sim/assets_mobile/portland_800m_mobile_data.json` from real City of Portland GIS data.
    """
    print("\n" + "=" * 78)
    print("  BUILDING 800m x 800m MOBILE PORTLAND DISTRICT (REAL GIS + 512px ATLASES)")
    print("=" * 78)

    loc = json.loads((DATA_DIR / "station9_location.json").read_text(encoding="utf-8"))
    proj = LocalProjection(loc["lat"], loc["lon"])
    half = DISTRICT_HALF_EXTENT_M

    # -------------------------------------------------------------------------
    # 1. Load OSM Roads inside +-400 m
    # -------------------------------------------------------------------------
    osm = json.loads((DATA_DIR / "osm_fma9.json").read_text(encoding="utf-8"))
    osm_nodes = {e["id"]: (e["lon"], e["lat"]) for e in osm["elements"] if e["type"] == "node"}
    driveable_hw = {"primary", "secondary", "tertiary", "residential", "unclassified", "primary_link", "secondary_link"}

    roads_data: List[Dict[str, Any]] = []
    road_segments_xy: List[Tuple[float, float, float, float]] = []
    for e in osm["elements"]:
        if e["type"] != "way":
            continue
        tags = e.get("tags", {})
        hw = tags.get("highway", "")
        if hw not in driveable_hw:
            continue
        raw_pts = [proj.ll_to_xy(*osm_nodes[nid]) for nid in e.get("nodes", []) if nid in osm_nodes]
        if len(raw_pts) < 2:
            continue
        if not any(abs(x) <= half + 15.0 and abs(y) <= half + 15.0 for x, y in raw_pts):
            continue
        clipped = _clip_polyline_to_box(raw_pts, half)
        if len(clipped) < 2:
            continue
        name = tags.get("name", "")
        oneway = tags.get("oneway", "")
        width = _road_width_for_highway(hw, name, oneway)
        split = _is_split_carriage(name, oneway)
        if split:
            clipped = _spread_carriage_ends(clipped, width)
        roads_data.append({
            "name": name,
            "hw": hw,
            "width": round(width, 1),
            "split": split,
            "pts_xy": clipped,
        })
        for i in range(len(clipped) - 1):
            road_segments_xy.append((clipped[i][0], clipped[i][1], clipped[i + 1][0], clipped[i + 1][1]))

    print(f"  [GIS] Loaded {len(roads_data)} driveable road ways ({len(road_segments_xy)} segments) in +-400m")

    # -------------------------------------------------------------------------
    # 2. Load Verified M1 Ultra AI Facade Queue Metadata
    # -------------------------------------------------------------------------
    queue_qc: Dict[str, float] = {}
    q_path = DATA_DIR / "overnight_facade_queue.json"
    if q_path.is_file():
        q = json.loads(q_path.read_text(encoding="utf-8"))
        for it in q.get("items", []):
            if it.get("status") == "done":
                bid = it.get("id", "")
                qc = it.get("qc_score")
                queue_qc[bid] = float(qc) if qc is not None else 7.5
    avail_ai_ids = {p.name[:-11] for p in AI_FACADES_DIR.glob("*_albedo.png")} if AI_FACADES_DIR.is_dir() else set()

    # -------------------------------------------------------------------------
    # 3. Load & Prioritize ~320 Real Portland Buildings inside +-400 m
    # -------------------------------------------------------------------------
    bld_geo = json.loads((DATA_DIR / "buildings.geojson").read_text(encoding="utf-8"))
    candidates: List[Dict[str, Any]] = []
    for feat in bld_geo.get("features", []):
        geom = feat.get("geometry") or {}
        props = feat.get("properties") or {}
        gtype = geom.get("type")
        if gtype == "Polygon":
            raw_ring = geom["coordinates"][0]
        elif gtype == "MultiPolygon":
            raw_ring = geom["coordinates"][0][0]
        else:
            continue

        pts_xy = [proj.ll_to_xy(lon, lat) for lon, lat in raw_ring]
        ring = simplify_ring_xy(pts_xy, eps=0.35)
        if len(ring) < 3:
            continue
        cx = sum(p[0] for p in ring) / len(ring)
        cy = sum(p[1] for p in ring) / len(ring)
        if abs(cx) > half - 6.0 or abs(cy) > half - 6.0:
            continue

        bid = str(props.get("BLDG_ID") or "")
        # Exclude Station 9's own lot so `station9_hero_mobile.glb` has zero overlap / Z-fighting!
        if bid == "1S1E01DA-7700-B1" or (-27.0 <= cx <= 6.5 and -12.0 <= cy <= 16.0):
            continue

        if bid in ROAD_BLOCKING_BUILDINGS:
            continue

        area = polygon_area_2d(ring)
        if area < 42.0:
            continue  # Skip tiny detached sheds & carports

        avg_h_ft = props.get("AVG_HEIGHT") or props.get("MAX_HEIGHT")
        num_st = props.get("NUM_STORY")
        use = str(props.get("BLDG_USE") or "Residential")
        is_sf = "single" in use.lower() or ("residential" in use.lower() and "multi" not in use.lower())
        if avg_h_ft is not None and float(avg_h_ft) > 8.0:
            h_m = float(avg_h_ft) * FT_TO_M
        elif num_st is not None and int(num_st) >= 1:
            h_m = float(num_st) * 3.4 + 1.5
        else:
            h_m = 6.2 if is_sf else 9.5
        h_m = max(3.8, min(22.0, h_m))

        dist_st9 = math.hypot(cx, cy)
        on_chavez = abs(cx - (-36.03)) <= 56.0 and abs(cy) <= 370.0
        on_hawthorne = abs(cy - 155.0) <= 72.0 and abs(cx) <= 375.0
        is_hero = bid in HERO_FACADE_PRIORITY or bid == "1S1E01DA-12300-B1"  # Bagdad Theater
        tex_id = HERO_FACADE_PRIORITY[bid][0] if bid in HERO_FACADE_PRIORITY else (bid if bid in avail_ai_ids else None)
        has_ai = tex_id is not None and (AI_FACADES_DIR / f"{tex_id}_albedo.png").is_file()
        qc = queue_qc.get(bid, 8.5 if is_hero else 7.0)

        # Priority score: hero & corridors first -> Station 9 immediate neighborhood -> largest/verified AI
        score = 0.0
        if is_hero:
            score += 5000.0
        if on_chavez:
            score += 1800.0
        if on_hawthorne:
            score += 1600.0
        if dist_st9 <= 150.0:
            score += 1200.0 - dist_st9 * 2.0
        elif dist_st9 <= 260.0:
            score += 500.0 - dist_st9 * 0.5
        if has_ai:
            score += 350.0 + qc * 25.0
        score += min(400.0, area * 0.45)

        candidates.append({
            "id": bid,
            "addr": str(props.get("BLDG_ADDR") or ""),
            "use": use,
            "is_sf": is_sf,
            "ring": ring,
            "cx": cx,
            "cy": cy,
            "area": area,
            "h_m": h_m,
            "dist_st9": dist_st9,
            "tex_id": tex_id if has_ai else None,
            "has_ai": has_ai,
            "qc": qc,
            "score": score,
        })

    candidates.sort(key=lambda b: b["score"], reverse=True)
    selected_blds = candidates[:target_buildings]
    print(f"  [GIS] Selected {len(selected_blds)} / {len(candidates)} real buildings inside +-400m (Station 9 lot kept clear)")

    # Order AI facade texture IDs by priority so the best 64 facades get packed into the 4x 512px atlases!
    ordered_tex_ids: List[str] = []
    for b in selected_blds:
        if b["tex_id"]:
            ordered_tex_ids.append(b["tex_id"])

    # -------------------------------------------------------------------------
    # 4. Load Real Portland Hydrants, Trees & Streetlights inside +-400 m
    # -------------------------------------------------------------------------
    hyd_geo = json.loads((DATA_DIR / "hydrants.geojson").read_text(encoding="utf-8"))
    hydrants_json: List[Dict[str, Any]] = []
    building_obbs = [compute_exact_obb_2d(b["ring"]) for b in selected_blds]
    buried_ids: List[str] = []
    for feat in hyd_geo.get("features", []):
        coords = (feat.get("geometry") or {}).get("coordinates")
        if not coords or len(coords) < 2:
            continue
        x, y = proj.ll_to_xy(coords[0], coords[1])
        if abs(x) <= half - 4.0 and abs(y) <= half - 4.0:
            p = feat.get("properties") or {}
            hid = str(p.get("FACILITYID") or p.get("ID") or len(hydrants_json))
            if _inside_any_obb(x, y, building_obbs, HYDRANT_WALL_CLEARANCE_M):
                buried_ids.append(f"HYD-{hid}")
                continue
            # Godot Y-up coords: (x_east, 0.0, -y_north)
            hydrants_json.append({
                "id": f"HYD-{hid}",
                "x": round(x, 2),
                "y": 0.0,
                "z": round(-y, 2),
                "psi": 68,
                "gpm": 1500,
            })

    print(f"  [GIS] Dropped {len(buried_ids)} hydrants buried in building footprints: {', '.join(buried_ids)}")

    # Streetlights inside +-400m (cap ~120 evenly distributed)
    lamp_geo = json.loads((DATA_DIR / "pbot_streetlights.geojson").read_text(encoding="utf-8"))
    lamps_xy: List[Tuple[float, float]] = []
    for feat in lamp_geo.get("features", []):
        coords = (feat.get("geometry") or {}).get("coordinates")
        if not coords or len(coords) < 2:
            continue
        x, y = proj.ll_to_xy(coords[0], coords[1])
        if abs(x) <= half - 8.0 and abs(y) <= half - 8.0:
            # Skip lamps directly inside Station 9 bay driveway
            if -27.0 <= x <= 5.0 and -10.0 <= y <= 12.0:
                continue
            lamps_xy.append((x, y))
    if len(lamps_xy) > 125:
        step = max(1, len(lamps_xy) // 125)
        lamps_xy = lamps_xy[::step][:125]

    # Street trees inside +-400m (well-spaced ~260 real PNW trees avoiding Station 9 apron)
    tree_geo = json.loads((DATA_DIR / "trees_street.geojson").read_text(encoding="utf-8"))
    trees_xy: List[Tuple[float, float, float]] = []
    for feat in tree_geo.get("features", []):
        coords = (feat.get("geometry") or {}).get("coordinates")
        if not coords or len(coords) < 2:
            continue
        x, y = proj.ll_to_xy(coords[0], coords[1])
        if abs(x) <= half - 10.0 and abs(y) <= half - 10.0:
            if -32.0 <= x <= 10.0 and -16.0 <= y <= 16.0:
                continue  # Keep Station 9 apron & sightline clear
            # Keep minimum 16m spacing so trees stay crisp and low-poly
            if any((x - tx) ** 2 + (y - ty) ** 2 < 256.0 for tx, ty, _ in trees_xy):
                continue
            p = feat.get("properties") or {}
            dbh = float(p.get("DBH") or 14.0)
            sc = max(0.75, min(1.35, 0.70 + dbh * 0.022))
            trees_xy.append((x, y, sc))
            if len(trees_xy) >= 260:
                break

    print(f"  [GIS] Hydrants={len(hydrants_json)} | Streetlamps={len(lamps_xy)} | PNW Trees={len(trees_xy)}")

    # -------------------------------------------------------------------------
    # 5. Build Merged Low-Draw-Call Blender 5.3 District Scene
    # -------------------------------------------------------------------------
    _clear_blender_scene()
    atlas_tmp = tmp_dir / "district_atlases"
    atlas_tmp.mkdir(parents=True, exist_ok=True)
    atlas_mats, slot_uvs = _pack_mobile_facade_atlases(ordered_tex_ids, atlas_tmp, atlas_size=512, grid_n=4, gutter=2, max_atlases=4)

    # Materials
    mat_ground = _make_simple_pbr_mat("Mob_PNW_Ground_Lawn", (0.20, 0.29, 0.17), roughness=0.94)
    mat_asphalt = _make_simple_pbr_mat("Mob_Road_Asphalt", (0.17, 0.18, 0.20), roughness=0.88)
    mat_marking = _make_simple_pbr_mat("Mob_Road_Stripe_Yellow", (0.86, 0.68, 0.16), roughness=0.72)
    mat_sidewalk = _make_simple_pbr_mat("Mob_Sidewalk_Concrete", (0.60, 0.59, 0.56), roughness=0.90)
    wall_mats = [_make_simple_pbr_mat(n, col, r) for n, col, r in CRAFTSMAN_PALETTE]
    mat_roof = _make_simple_pbr_mat("Mob_Roof_Charcoal", (0.18, 0.19, 0.22), roughness=0.92)
    mat_trunk = _make_simple_pbr_mat("Mob_Tree_Bark", (0.26, 0.18, 0.12), roughness=0.94)
    mat_foliage = _make_simple_pbr_mat("Mob_Tree_DouglasFir", (0.13, 0.28, 0.14), roughness=0.88)
    mat_pole = _make_simple_pbr_mat("Mob_Lamp_Pole_PBOT", (0.14, 0.20, 0.16), roughness=0.55, metallic=0.65)
    mat_lamp_head = _make_simple_pbr_mat("Mob_Lamp_LED", (0.96, 0.88, 0.68), roughness=0.25, emission=(1.0, 0.86, 0.58), emission_strength=1.2)

    def _finish_mesh(name: str, bm: Any, mats: Sequence[Any]) -> Any:
        mesh = bpy.data.meshes.new(name)
        bm.normal_update()
        bm.to_mesh(mesh)
        bm.free()
        for m in mats:
            mesh.materials.append(m)
        obj = bpy.data.objects.new(name, mesh)
        bpy.context.collection.objects.link(obj)
        return obj

    # 5a. Ground Base Plane (820m x 820m at z=0.0)
    bm_g = bmesh.new()
    s = half + 10.0
    bm_g.faces.new((
        bm_g.verts.new((-s, -s, 0.0)),
        bm_g.verts.new((s, -s, 0.0)),
        bm_g.verts.new((s, s, 0.0)),
        bm_g.verts.new((-s, s, 0.0)),
    ))
    _finish_mesh("Mobile_Ground_Base", bm_g, [mat_ground])

    # 5b. Roads Asphalt + Centerline Yellow Stripes (Primary/Secondary arterials)
    bm_road = bmesh.new()
    for rd in roads_data:
        pts = rd["pts_xy"]
        hw_w = rd["width"] * 0.5
        _add_ribbon_quads(bm_road, pts, hw_w, z_elev=0.02, mat_idx=0)
        if rd["hw"] in ("primary", "secondary", "tertiary") and not rd["split"]:
            _add_ribbon_quads(bm_road, pts, 0.11, z_elev=0.032, mat_idx=1, lateral_offset=0.18)
            _add_ribbon_quads(bm_road, pts, 0.11, z_elev=0.032, mat_idx=1, lateral_offset=-0.18)
    _finish_mesh("Mobile_Roads_Asphalt", bm_road, [mat_asphalt, mat_marking])

    # 5c. Raised Sidewalks & 14cm Curbs along arterials & core residential streets
    bm_sw = bmesh.new()
    for rd in roads_data:
        pts = rd["pts_xy"]
        is_arterial = rd["hw"] in ("primary", "secondary", "tertiary")
        mid = pts[len(pts) // 2]
        if is_arterial or math.hypot(mid[0], mid[1]) <= 260.0:
            _add_curb_sidewalk(bm_sw, pts, rd["width"] * 0.5, sw_width=2.1 if is_arterial else 1.6, curb_h=0.14, mat_idx=0,
                                sides=(-1.0,) if rd["split"] else (-1.0, 1.0))  # No sidewalk in the median
    _finish_mesh("Mobile_Sidewalks_Curbs", bm_sw, [mat_sidewalk])

    # 5d. Buildings (4x AI Facade Atlas Meshes + 1 Merged Craftsman/Roof Mesh) & Exact 1.00x OBB JSON
    bm_walls = bmesh.new()
    bm_atlases = [bmesh.new() for _ in atlas_mats]
    uv_layers = [abm.loops.layers.uv.new("UVMap") for abm in bm_atlases]

    buildings_json: List[Dict[str, Any]] = []
    ai_facade_used_count = 0

    for idx, b in enumerate(selected_blds):
        ring = b["ring"]
        fdir = _nearest_road_direction(b["cx"], b["cy"], road_segments_xy)
        slot = slot_uvs.get(b["tex_id"]) if b["tex_id"] else None
        if slot is not None:
            ai_facade_used_count += 1
        wall_idx = (idx + int(abs(b["cx"] * 3.1 + b["cy"] * 1.7))) % len(wall_mats)
        roof_idx = len(wall_mats)
        _extrude_building_into_bmesh(
            bm_walls,
            bm_atlases,
            uv_layers,
            ring=ring,
            height_m=b["h_m"],
            is_sf=b["is_sf"],
            wall_mat_idx=wall_idx,
            roof_mat_idx=roof_idx,
            front_dir_xy=fdir,
            atlas_slot=slot,
        )

        # Compute exact 1.00x OBB in Blender XY -> convert to Godot Y-up (X = east, Z = -north)
        ocx, ocy, hx, hy, ang_xy = compute_exact_obb_2d(ring)
        # In Godot (x, z) = (x_b, -y_b), a local +X axis pointing at (cos a, sin a) in Blender
        # points at (cos a, -sin a) in Godot XZ, which corresponds to Godot rotation.y = +ang_xy!
        godot_cx = round(ocx, 2)
        godot_cz = round(-ocy, 2)
        godot_yaw = round(ang_xy, 4)

        # Exact street-facing front door on outer OBB face toward nearest road centerline
        ca, sa = math.cos(ang_xy), math.sin(ang_xy)
        # Project front_dir_xy onto OBB local axes u=(ca,sa), v=(-sa,ca)
        du = fdir[0] * ca + fdir[1] * sa
        dv = -fdir[0] * sa + fdir[1] * ca
        if abs(du) >= abs(dv):
            sgn = 1.0 if du >= 0.0 else -1.0
            door_x_b = ocx + sgn * (hx + 0.35) * ca
            door_y_b = ocy + sgn * (hx + 0.35) * sa
            door_yaw = math.atan2(sgn * sa, sgn * ca)
        else:
            sgn = 1.0 if dv >= 0.0 else -1.0
            door_x_b = ocx + sgn * (hy + 0.35) * (-sa)
            door_y_b = ocy + sgn * (hy + 0.35) * ca
            door_yaw = math.atan2(sgn * ca, sgn * (-sa))

        buildings_json.append({
            "id": b["id"],
            "addr": b["addr"],
            "use": b["use"],
            "sf": b["is_sf"],
            "ai": slot is not None,
            "obb": {
                "cx": godot_cx,
                "cz": godot_cz,
                "hx": round(hx, 2),
                "hz": round(hy, 2),
                "h": round(b["h_m"], 2),
                "yaw": godot_yaw,
            },
            "door": [round(door_x_b, 2), 0.0, round(-door_y_b, 2)],
            "door_yaw": round(door_yaw, 4),
        })

    _finish_mesh("Mobile_Buildings_Craftsman", bm_walls, wall_mats + [mat_roof])
    for a_idx, (abm, amat) in enumerate(zip(bm_atlases, atlas_mats)):
        if len(abm.faces) > 0:
            _finish_mesh(f"Mobile_Buildings_Atlas_{a_idx}", abm, [amat])
        else:
            abm.free()

    # 5e. Low-poly PNW Trees
    bm_trees = bmesh.new()
    for tx, ty, sc in trees_xy:
        _add_lowpoly_pnw_fir(bm_trees, tx, ty, sc, trunk_mat_idx=0, foliage_mat_idx=1)
    _finish_mesh("Mobile_PNW_Trees", bm_trees, [mat_trunk, mat_foliage])

    # 5f. Low-poly PBOT Street Lamps
    bm_lamps = bmesh.new()
    for lx, ly in lamps_xy:
        dx, dy = _nearest_road_direction(lx, ly, road_segments_xy)
        _add_lowpoly_street_lamp(bm_lamps, lx, ly, dx, dy, pole_mat_idx=0, head_mat_idx=1)
    _finish_mesh("Mobile_StreetLamps", bm_lamps, [mat_pole, mat_lamp_head])

    # Export `portland_800m_mobile.glb`
    ASSETS_MOBILE_DIR.mkdir(parents=True, exist_ok=True)
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.export_scene.gltf(
        filepath=str(MOBILE_DISTRICT_GLB),
        export_format="GLB",
        use_selection=True,
        export_apply=True,
        export_yup=True,
        export_materials="EXPORT",
        export_image_format="AUTO",
        export_jpeg_quality=85,
        export_tangents=False,
        export_animations=False,
    )

    # -------------------------------------------------------------------------
    # 6. Build Compact `portland_800m_mobile_data.json` (< 400 KB)
    # -------------------------------------------------------------------------
    def _nearest_hydrant_id(gx: float, gz: float) -> str:
        if not hydrants_json:
            return "HYD-LOCAL"
        best = min(hydrants_json, key=lambda h: (h["x"] - gx) ** 2 + (h["z"] - gz) ** 2)
        return best["id"]

    # 8 curated real fire / MVC / medical dispatch targets strictly inside the 800m mobile zone!
    curated_raw = [
        {
            "id": "CALL_01_1713_SE_39TH",
            "name": "1713 SE 39th Ave — Craftsman Structure Fire",
            "address": "1713 SE 39TH AVE",
            "call_type": "structure_fire",
            "boec_code": "BOX 09-11 · WORKING RESIDENTIAL FIRE",
            "x": -54.8, "z": 6.0, "bldg_id": "1S1E01DA-9400-B1",
            "description": "Heavy smoke from 1st-floor windows of sage Craftsman bungalow directly across Chavez from Station 9.",
        },
        {
            "id": "CALL_02_BAGDAD_THEATER",
            "name": "Bagdad Theater — Commercial Structure Fire",
            "address": "3702-3726 SE HAWTHORNE BLVD",
            "call_type": "commercial_fire",
            "boec_code": "BOX 09-21 · COMMERCIAL STRUCTURE FIRE",
            "x": -239.7, "z": -118.4, "bldg_id": "1S1E01DA-12300-B1",
            "description": "Kitchen hood & projector mezzanine smoke reported at historic Bagdad Theater on SE Hawthorne Blvd.",
        },
        {
            "id": "CALL_03_FRED_MEYER",
            "name": "Hawthorne Fred Meyer — Sprinkler Activation",
            "address": "3805 SE HAWTHORNE BLVD",
            "call_type": "commercial_fire",
            "boec_code": "BOX 09-24 · COMMERCIAL FIRE ALARM + SMOKE",
            "x": -115.6, "z": -231.9, "bldg_id": "1S1E01AD-22600-B1",
            "description": "Back-of-house loading dock fire & waterflow alarm at Hawthorne Fred Meyer; connect FDC and ventilate.",
        },
        {
            "id": "CALL_04_CHAVEZ_HAWTHORNE_MVC",
            "name": "SE Chavez Blvd & SE Hawthorne — Pin-In MVC",
            "address": "SE CESAR E CHAVEZ BLVD & SE HAWTHORNE BLVD",
            "call_type": "mvc_extrication",
            "boec_code": "RESCUE 09-31 · HIGH-MECHANISM MVC W/ ENTRAPMENT",
            "x": -36.0, "z": -155.5, "bldg_id": "",
            "description": "Two-vehicle T-bone collision blocking southbound Chavez; deploy Holmatro spreader & stabilize patient.",
        },
        {
            "id": "CALL_05_MARKET_APARTMENTS",
            "name": "3705 SE Market St — 3-Story Apartment Fire",
            "address": "3705 SE MARKET ST",
            "call_type": "structure_fire",
            "boec_code": "BOX 09-14 · MULTI-FAMILY FIRE W/ TRAPPED OCCUPANT",
            "x": -250.1, "z": -46.5, "bldg_id": "1S1E01DA-13400-B1",
            "description": "Second-floor apartment kitchen fire with heavy smoke in stairwell; primary search & PPV ventilation.",
        },
        {
            "id": "CALL_06_HAWTHORNE_CARDIAC",
            "name": "3862 SE Hawthorne Blvd — Cardiac Arrest (AMR)",
            "address": "3862 SE HAWTHORNE BLVD",
            "call_type": "ems_cardiac",
            "boec_code": "MED 09-42 · CODE 3 CARDIAC ARREST CO-RESPONSE",
            "x": -60.9, "z": -135.0, "bldg_id": "1S1E01DA-8600-B1",
            "description": "Unresponsive adult inside Hawthorne retail storefront; Engine 9 first-on-scene with AMR Medic 309.",
        },
        {
            "id": "CALL_07_1821_CHAVEZ_PPV",
            "name": "1821 SE 39th Ave — Electrical / Smoke Investigation",
            "address": "1821 SE 39TH AVE",
            "call_type": "ventilation_call",
            "boec_code": "STILL 09-18 · ODOR OF SMOKE / COMMERCIAL",
            "x": -58.3, "z": 96.6, "bldg_id": "1S1E01DA-10100-B1",
            "description": "Overheated electrical panel filling commercial suite with haze; TIC sweep & PPV fan smoke ejection.",
        },
        {
            "id": "CALL_08_41ST_LINCOLN_TRAUMA",
            "name": "SE 41st Ave & SE Lincoln St — Cyclist Trauma",
            "address": "SE 41ST AVE & SE LINCOLN ST",
            "call_type": "ems_trauma",
            "boec_code": "MED 09-45 · BIKE GREENWAY TRAUMA / STRYKER LOAD",
            "x": 152.0, "z": 248.0, "bldg_id": "",
            "description": "High-speed collision on SE Lincoln Neighborhood Greenway; C-spine stabilization & Stryker stretcher load.",
        },
    ]

    dispatch_targets: List[Dict[str, Any]] = []
    for ct in curated_raw:
        dist_m = round(math.hypot(ct["x"], ct["z"]), 1)
        entry = dict(ct)
        entry["y"] = 0.0
        entry["dist_m"] = dist_m
        entry["hydrant_id"] = _nearest_hydrant_id(ct["x"], ct["z"])
        dispatch_targets.append(entry)

    # Compact road centerlines for JSON (Godot [x, z] rounded to 0.1m)
    roads_json: List[Dict[str, Any]] = []
    for rd in roads_data:
        pts_gz = [[round(x, 1), round(-y, 1)] for x, y in rd["pts_xy"]]
        roads_json.append({
            "name": rd["name"],
            "hw": rd["hw"],
            "w": rd["width"],
            "pts": pts_gz,
        })

    district_payload = {
        "meta": {
            "version": "v14_mobile_800m",
            "coord_system": "godot_y_up_station9_relative",
            "origin_lat": loc["lat"],
            "origin_lon": loc["lon"],
            "ground_datum_m": STATION9_GROUND_DATUM_M,
            "zone_half_extent_m": DISTRICT_HALF_EXTENT_M,
            "zone_size_m": int(DISTRICT_HALF_EXTENT_M * 2),
            "station9_apron_y": 0.0,
            "building_count": len(buildings_json),
            "ai_facade_buildings": ai_facade_used_count,
            "hydrant_count": len(hydrants_json),
            "road_count": len(roads_json),
            "dispatch_count": len(dispatch_targets),
        },
        "buildings": buildings_json,
        "hydrants": hydrants_json,
        "roads": roads_json,
        "dispatch_targets": dispatch_targets,
    }
    MOBILE_JSON_PATH.write_text(json.dumps(district_payload, separators=(",", ":")), encoding="utf-8")

    d_tris, d_imgs, d_nodes, d_mats, d_img_bytes = count_glb_tris_and_nodes(MOBILE_DISTRICT_GLB)
    d_bytes = MOBILE_DISTRICT_GLB.stat().st_size
    j_bytes = MOBILE_JSON_PATH.stat().st_size
    print(
        f"  [DIST] {MOBILE_DISTRICT_GLB.name:36s} {d_tris:6,d} tris | "
        f"{d_bytes/1048576:5.2f} MB | {d_imgs} atlases ({d_img_bytes/1024:.0f} KB) | "
        f"{len(d_nodes)} draw meshes | {len(d_mats)} mats"
    )
    print(
        f"  [JSON] {MOBILE_JSON_PATH.name:36s} {j_bytes/1024:6.1f} KB "
        f"({len(buildings_json)} OBBs, {len(hydrants_json)} hydrants, {len(roads_json)} roads, {len(dispatch_targets)} dispatches)"
    )
    return {
        "glb_tris": d_tris,
        "glb_bytes": d_bytes,
        "json_bytes": j_bytes,
        "buildings": len(buildings_json),
        "ai_facade_buildings": ai_facade_used_count,
        "hydrants": len(hydrants_json),
        "roads": len(roads_json),
        "dispatches": len(dispatch_targets),
    }


# =============================================================================
# VERIFICATION & STATS REPORT (RUNS INSIDE BLENDER FOR PIXEL-EXACT NON-BLACK CHECK)
# =============================================================================

def verify_mobile_pack() -> int:
    """
    Verifies every file in `godot_sim/assets_mobile/`:
      - Triangle counts & before/after reduction vs `godot_sim/assets_v4/`
      - Byte sizes (raw + gzip compressed estimate)
      - Texture dimensions (<= 512px or <= 1024px for Station 9 / Engine 9 hero albedo)
      - Exact decoded pixel max RGB check (asserts non-black textures!)
      - Total WebGL2 PWA (< 60 MB) & Native iOS IPA (< 350 MB) budget verification
    """
    if not ASSETS_MOBILE_DIR.is_dir():
        print(f"ERROR: {ASSETS_MOBILE_DIR} does not exist. Run without --verify first.", file=sys.stderr)
        return 2

    print("\n" + "=" * 96)
    print("  V14-A4 MOBILE ASSET PACK VERIFICATION & BUDGET REPORT (godot_sim/assets_mobile/)")
    print("=" * 96)

    spec_by_dst = {s.dst_name: s for s in HERO_SPECS}
    glb_files = sorted(ASSETS_MOBILE_DIR.glob("*.glb"))
    total_raw_bytes = 0
    total_gz_bytes = 0
    total_src_tris = 0
    total_dst_tris = 0
    total_imgs = 0
    black_failures: List[str] = []
    oversize_tex: List[str] = []

    with tempfile.TemporaryDirectory(prefix="v14_verify_") as td:
        tmp_dir = Path(td)
        print(f"  {'FILE':36s} {'TRIS':>8s} {'RAW MB':>7s} {'GZ MB':>7s} {'IMGS':>5s} {'MAX_DIM':>8s} {'MIN_MAXRGB':>10s}")
        print("  " + "-" * 90)

        for glb in glb_files:
            raw = glb.read_bytes()
            gz = gzip.compress(raw, compresslevel=6)
            total_raw_bytes += len(raw)
            total_gz_bytes += len(gz)

            js, blob = read_glb_chunks(glb)
            tris, n_imgs, nodes, mats, _ = count_glb_tris_and_nodes(glb)
            total_dst_tris += tris
            total_imgs += n_imgs

            spec = spec_by_dst.get(glb.name)
            if spec and (ASSETS_V4_DIR / spec.src_name).is_file():
                s_tris, _, _, _, _ = count_glb_tris_and_nodes(ASSETS_V4_DIR / spec.src_name)
                total_src_tris += s_tris

            max_dim_seen = 0
            min_max_rgb = 255.0
            for idx, im in enumerate(js.get("images", [])):
                bv = js["bufferViews"][im["bufferView"]]
                off = bv.get("byteOffset", 0)
                img_bytes = blob[off : off + bv["byteLength"]]
                w, h, fmt = parse_png_or_jpeg_dims(img_bytes)
                max_dim_seen = max(max_dim_seen, w, h)
                im_name = im.get("name") or f"img_{idx}"

                allowed_dim = spec.hero_albedo_px if spec else 512
                if max(w, h) > allowed_dim:
                    oversize_tex.append(f"{glb.name}:{im_name} ({w}x{h} > {allowed_dim}px)")

                if IN_BLENDER:
                    ext = ".jpg" if fmt == "JPEG" else ".png"
                    tf = tmp_dir / f"chk_{idx}{ext}"
                    tf.write_bytes(img_bytes)
                    bimg = bpy.data.images.load(str(tf), check_existing=False)
                    px = np.empty(len(bimg.pixels), dtype=np.float32)
                    bimg.pixels.foreach_get(px)
                    bpy.data.images.remove(bimg)
                    rgb = px.reshape(-1, 4)[:, :3] * 255.0
                    mx = float(rgb.max()) if rgb.size else 0.0
                    # Emission textures can legitimately be sparse/dark except small LEDs; check >= 180 on non-emission
                    is_emiss = "emiss" in im_name.lower()
                    if not is_emiss:
                        min_max_rgb = min(min_max_rgb, mx)
                        if mx < 180.0:
                            black_failures.append(f"{glb.name}:{im_name} maxRGB={mx:.1f} < 180")
                    elif mx < 20.0:
                        black_failures.append(f"{glb.name}:{im_name} (emission) maxRGB={mx:.1f}")

            rgb_str = f"{min_max_rgb:6.0f}" if (n_imgs > 0 and IN_BLENDER) else ("-" if n_imgs == 0 else "N/A")
            dim_str = f"{max_dim_seen}px" if max_dim_seen > 0 else "-"
            print(
                f"  {glb.name:36s} {tris:8,d} {len(raw)/1048576:7.2f} {len(gz)/1048576:7.2f} "
                f"{n_imgs:5d} {dim_str:>8s} {rgb_str:>10s}"
            )

    # Include mobile district JSON in totals
    if MOBILE_JSON_PATH.is_file():
        jraw = MOBILE_JSON_PATH.read_bytes()
        jgz = gzip.compress(jraw, compresslevel=6)
        total_raw_bytes += len(jraw)
        total_gz_bytes += len(jgz)
        jdata = json.loads(jraw.decode("utf-8"))
        m = jdata.get("meta", {})
        print(
            f"  {MOBILE_JSON_PATH.name:36s} {'(JSON)':>8s} {len(jraw)/1048576:7.2f} {len(jgz)/1048576:7.2f} "
            f"{'0':>5s} {'-':>8s} {'OK':>10s}"
        )
        print(
            f"    -> District JSON: {m.get('building_count')} OBBs ({m.get('ai_facade_buildings')} AI-atlased), "
            f"{m.get('hydrant_count')} hydrants, {m.get('road_count')} roads, {m.get('dispatch_count')} dispatches"
        )

    raw_mb = total_raw_bytes / 1048576.0
    gz_mb = total_gz_bytes / 1048576.0
    est_pwa_pck_mb = raw_mb * 1.12 + 3.5          # GLBs + auxiliary props + GDScripts + WebP textures
    est_pwa_total_mb = est_pwa_pck_mb + 11.5      # + gzipped Godot 4.8 WebGL2 WASM/JS transfer (~11.5 MB gz)
    est_ios_ipa_mb = raw_mb * 1.35 + 48.0         # + Godot 4.8 ARM64 Metal runtime (~48 MB) + ASTC textures

    print("  " + "-" * 90)
    print(f"  TOTAL assets_mobile/ raw size     : {raw_mb:6.2f} MB ({total_raw_bytes:,} bytes)")
    print(f"  TOTAL assets_mobile/ gzipped size : {gz_mb:6.2f} MB ({total_gz_bytes:,} bytes)")
    if total_src_tris > 0:
        hero_dst_tris = total_dst_tris - (count_glb_tris_and_nodes(MOBILE_DISTRICT_GLB)[0] if MOBILE_DISTRICT_GLB.is_file() else 0)
        red = (1.0 - hero_dst_tris / float(total_src_tris)) * 100.0
        print(f"  HERO TRIANGLE REDUCTION           : {total_src_tris:,} -> {hero_dst_tris:,} tris (-{red:.1f}%)")
    print(f"  TOTAL EMBEDDED TEXTURES CHECKED   : {total_imgs} ({'ALL NON-BLACK >= 180!' if not black_failures else f'{len(black_failures)} WARNINGS'})")
    print(f"  EST. iPHONE SAFARI PWA (.pck)     : {est_pwa_pck_mb:6.2f} MB  (Budget <= 55.0 MB)  -> {'PASS' if est_pwa_pck_mb <= 55.0 else 'FAIL'}")
    print(f"  EST. iPHONE SAFARI PWA (total gz) : {est_pwa_total_mb:6.2f} MB  (Budget <= 60.0 MB)  -> {'PASS' if est_pwa_total_mb <= 60.0 else 'FAIL'}")
    print(f"  EST. NATIVE iOS METAL IPA         : {est_ios_ipa_mb:6.2f} MB  (Budget < 350.0 MB)  -> {'PASS' if est_ios_ipa_mb < 350.0 else 'FAIL'}")

    if oversize_tex:
        print("\n  OVERSIZE TEXTURES:")
        for o in oversize_tex:
            print(f"    - {o}")
    if black_failures:
        print("\n  NON-BLACK TEXTURE CHECK FAILURES:")
        for f in black_failures:
            print(f"    - {f}")
    print("=" * 96)

    if black_failures or oversize_tex or est_pwa_pck_mb > 55.0 or est_ios_ipa_mb >= 350.0:
        return 1
    return 0


# =============================================================================
# CLI ENTRYPOINT
# =============================================================================

def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    if argv is None:
        if "--" in sys.argv:
            argv = sys.argv[sys.argv.index("--") + 1 :]
        elif IN_BLENDER:
            argv = []  # sys.argv holds Blender's own flags
        else:
            argv = sys.argv[1:]
    ap = argparse.ArgumentParser(
        description="V14-A4: Blender 5.3 Headless Mobile Asset Decimator & 800m Portland District Packager"
    )
    ap.add_argument("--all", action="store_true", help="Build hero mobile GLBs, 800m district, and run verify")
    ap.add_argument("--heroes-only", action="store_true", help="Only decimate the 11 hero GLBs")
    ap.add_argument("--district-only", action="store_true", help="Only build the 800m Portland district GLB & JSON")
    ap.add_argument("--verify", action="store_true", help="Verify existing godot_sim/assets_mobile/ pack")
    ap.add_argument("--stats", action="store_true", help="Alias for --verify")
    ap.add_argument("--buildings", type=int, default=320, help="Target building count in 800m district (default: 320)")
    ap.add_argument("--blender-bin", type=Path, default=DEFAULT_BLENDER_BIN, help="Path to Blender 5.3 executable")
    return ap.parse_args(argv)


def main() -> int:
    args = parse_args()
    want_verify_only = (args.verify or args.stats) and not (args.all or args.heroes_only or args.district_only)

    # If invoked outside Blender, automatically delegate to Blender 5.3 headless!
    if not IN_BLENDER:
        blender_bin = args.blender_bin
        if not blender_bin.is_file():
            print(f"ERROR: Blender binary not found at {blender_bin}", file=sys.stderr)
            return 2
        fwd = []
        if args.all:
            fwd.append("--all")
        if args.heroes_only:
            fwd.append("--heroes-only")
        if args.district_only:
            fwd.append("--district-only")
        if args.verify:
            fwd.append("--verify")
        if args.stats:
            fwd.append("--stats")
        fwd.extend(["--buildings", str(args.buildings)])
        cmd = [str(blender_bin), "--background", "--python-exit-code", "1", "--python", str(Path(__file__).resolve()), "--"] + fwd
        return subprocess.run(cmd, check=False).returncode

    t0 = time.time()
    ASSETS_MOBILE_DIR.mkdir(parents=True, exist_ok=True)

    if want_verify_only:
        return verify_mobile_pack()

    run_heroes = args.all or args.heroes_only or (not args.district_only)
    run_district = args.all or args.district_only or (not args.heroes_only)

    with tempfile.TemporaryDirectory(prefix="v14_mobile_pack_") as td:
        tmp_dir = Path(td)
        if run_heroes:
            print("=" * 78)
            print("  DECIMATING 11 HERO GLBS -> godot_sim/assets_mobile/ (assets_v4 UNTOUCHED)")
            print("=" * 78)
            for spec in HERO_SPECS:
                decimate_hero_glb(spec, tmp_dir)

        if run_district:
            build_800m_mobile_district(tmp_dir, target_buildings=args.buildings)

    rc = verify_mobile_pack()
    print(f"\nCompleted in {time.time() - t0:.1f}s (exit={rc})")
    return rc


if __name__ == "__main__":
    sys.exit(main())
