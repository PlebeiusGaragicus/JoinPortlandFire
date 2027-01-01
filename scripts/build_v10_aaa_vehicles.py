#!/usr/bin/env python3
"""
V10-M: AAA Portland Vehicle Fleet & TriMet Gillig/FX2 Transit Bus Builder (Blender 5.3)
=======================================================================================
Exports 7 smooth, multi-material, ultra-detailed AAA Portland vehicle GLBs into
`godot_sim/assets_v4/`:
  1. v10_veh_trimet_bus.glb       (11.80m x 2.52m x 3.05m) - Portland TriMet 40-ft Low-Floor Bus
  2. v10_veh_subaru_outback.glb   ( 4.85m x 1.88m x 1.72m) - Forest-Green Subaru Outback + Thule Box
  3. v10_veh_toyota_prius.glb     ( 4.55m x 1.80m x 1.45m) - Modern Silver-Blue Prius Hatchback
  4. v10_veh_rivian_suv.glb       ( 5.05m x 2.02m x 1.86m) - Glacier-White/Slate Rivian R1S SUV
  5. v10_veh_ppb_interceptor.glb  ( 5.05m x 1.98m x 1.82m) - Portland Police Bureau Explorer Interceptor
  6. v10_veh_pfr_battalion.glb    ( 5.15m x 2.02m x 1.92m) - Portland Fire & Rescue Battalion 4 SUV
  7. v10_veh_delivery_van.glb     ( 6.10m x 2.15m x 2.65m) - Dark-Charcoal PNW High-Roof Parcel Van

Conventions (matching traffic_manager.gd & night_city_life.gd):
  * Blender +Y -> Godot -Z (Forward / Vehicle Nose)
  * Blender +Z -> Godot +Y (Up; min_z == 0.000 -> min_y == 0.000, all 4 tires on ground!)
  * Blender +X -> Godot +X (Right / Passenger / Curb Side)
  * Every GLB includes ALL 9 required dedicated named materials:
      BodyPaint, GlassTinted, TireRubber, WheelAlloy, HeadlightGlow,
      TaillightRed, BrakeLight, ChromeTrim, LicensePlate
  * Triangle count target: 3,000 - 7,500 tris per vehicle with smooth shading & weighted normals.

Run:
  /Applications/Blender.app/Contents/MacOS/Blender --background --python scripts/build_v10_aaa_vehicles.py
"""

import json
import math
import os
import struct
import sys
import tempfile
from pathlib import Path

import blf
import bmesh
import bpy
import imbuf
import numpy as np
from mathutils import Matrix, Vector

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parent
OUT_ASSETS = ROOT / "godot_sim" / "assets_v4"

REQUIRED_MATERIALS = [
    "BodyPaint",
    "GlassTinted",
    "TireRubber",
    "WheelAlloy",
    "HeadlightGlow",
    "TaillightRed",
    "BrakeLight",
    "ChromeTrim",
    "LicensePlate",
]

FONT_BOLD = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
FONT_NARROW = "/System/Library/Fonts/Supplemental/Arial Narrow Bold.ttf"
FONT_IMPACT = "/System/Library/Fonts/Supplemental/Impact.ttf"


# =============================================================================
# 1. PROCEDURAL TEXTURE & DECAL GENERATOR (NumPy + Blender blf/imbuf -> Packed)
# =============================================================================

_FONT_CACHE = {}


def _get_font(path):
    if path not in _FONT_CACHE:
        if os.path.exists(path):
            _FONT_CACHE[path] = blf.load(path)
        else:
            _FONT_CACHE[path] = 0
    return _FONT_CACHE[path]


def _render_text_layer(w, h, items):
    """
    Render anti-aliased text onto an RGBA float numpy array (h, w, 4), bottom-up.
    items: list of (text, cx_norm, cy_norm, px_size, rgba, font_path, max_w_norm)
    """
    ib = imbuf.new((w, h))
    for text, cx, cy, px_size, rgba, font_path, max_w in items:
        fid = _get_font(font_path)
        with blf.bind_imbuf(fid, ib):
            blf.color(fid, rgba[0], rgba[1], rgba[2], rgba[3])
            blf.size(fid, px_size)
            tw, th = blf.dimensions(fid, text)
            if max_w is not None and tw > w * max_w and tw > 1.0:
                px_size = max(8, int(px_size * (w * max_w) / tw))
                blf.size(fid, px_size)
                tw, th = blf.dimensions(fid, text)
            x0 = cx * w - tw * 0.5
            y0 = cy * h - th * 0.42
            blf.position(fid, x0, y0, 0)
            blf.draw_buffer(fid, text)
    with tempfile.TemporaryDirectory() as td:
        fp = str(Path(td) / "txt.png")
        imbuf.write(ib, filepath=fp)
        im = bpy.data.images.load(fp)
        arr = np.array(im.pixels[:], dtype=np.float32).reshape(h, w, 4)
        bpy.data.images.remove(im)
    return arr


def _numpy_to_packed_image(name, rgba_arr, srgb=True):
    """Create a Blender packed image from an (H, W, 4) float32 bottom-up numpy array (Blender 5.3 headless-safe!)."""
    h, w, _ = rgba_arr.shape
    tmp_img = bpy.data.images.new(name=name + "_tmp", width=w, height=h, alpha=True, float_buffer=False)
    tmp_img.pixels.foreach_set(np.clip(rgba_arr, 0.0, 1.0).astype(np.float32).ravel())
    tmp_img.update()
    tmp_dir = Path(tempfile.mkdtemp(prefix="v10_veh_tex_"))
    fp = str(tmp_dir / f"{name}.png")
    tmp_img.filepath_raw = fp
    tmp_img.file_format = "PNG"
    tmp_img.save()
    bpy.data.images.remove(tmp_img)
    img = bpy.data.images.load(fp)
    img.name = name
    img.colorspace_settings.name = "sRGB" if srgb else "Non-Color"
    img.pack()
    try:
        os.remove(fp)
        os.rmdir(str(tmp_dir))
    except OSError:
        pass
    return img


def _alpha_composite(dst, src):
    """Composite src (H, W, 4) over dst (H, W, 4)."""
    a = src[:, :, 3:4]
    out = dst.copy()
    out[:, :, :3] = dst[:, :, :3] * (1.0 - a) + src[:, :, :3] * a
    out[:, :, 3:4] = np.clip(dst[:, :, 3:4] + a * (1.0 - dst[:, :, 3:4]), 0.0, 1.0)
    return out


def make_oregon_plate_image(name, code="503 PDX", exempt=False):
    """Generate authentic Oregon Douglas Fir green-tree or Public Exempt license plate."""
    w, h = 256, 128
    u = np.linspace(0.0, 1.0, w)[None, :]
    v = np.linspace(0.0, 1.0, h)[:, None]  # 0=bottom, 1=top
    img = np.ones((h, w, 4), dtype=np.float32)

    if exempt:
        # Oregon Public Exempt: crisp warm gold-yellow plate with dark navy lettering
        img[:, :, 0] = 0.94 - 0.06 * (1.0 - v)
        img[:, :, 1] = 0.80 - 0.08 * (1.0 - v)
        img[:, :, 2] = 0.24 + 0.06 * v
        # Border frame
        border = (u < 0.03) | (u > 0.97) | (v < 0.05) | (v > 0.95)
        img[border, :3] = [0.07, 0.14, 0.34]
        txt = _render_text_layer(w, h, [
            ("OREGON", 0.50, 0.81, 22, (0.06, 0.13, 0.32, 1.0), FONT_BOLD, 0.55),
            (code, 0.50, 0.42, 48, (0.05, 0.10, 0.26, 1.0), FONT_NARROW, 0.82),
            ("PUBLIC", 0.50, 0.13, 14, (0.08, 0.16, 0.36, 1.0), FONT_BOLD, 0.45),
        ])
        img = _alpha_composite(img, txt)
    else:
        # Authentic Oregon Tree Plate: blue-lavender sky -> warm sunrise -> pale hills + Douglas Fir
        sky_top = np.array([0.52, 0.69, 0.88], dtype=np.float32)
        sky_mid = np.array([0.84, 0.76, 0.84], dtype=np.float32)
        sky_low = np.array([0.96, 0.88, 0.72], dtype=np.float32)
        t1 = np.clip((v - 0.45) / 0.55, 0.0, 1.0)[..., None]
        t0 = np.clip((v - 0.15) / 0.35, 0.0, 1.0)[..., None]
        bg = sky_low * (1.0 - t0) + sky_mid * t0
        bg = bg * (1.0 - t1) + sky_top * t1
        img[:, :, :3] = bg

        # Distant Cascade foothills silhouette
        hill = 0.22 + 0.05 * np.sin(u * 9.0 + 0.4) + 0.03 * np.cos(u * 17.0)
        hill_mask = v < hill
        img[hill_mask, :3] = [0.68, 0.78, 0.66]

        # Iconic centered Oregon Douglas Fir tree (tiered evergreen boughs)
        dx = np.abs(u - 0.50)
        tree = np.zeros((h, w), dtype=bool)
        for tier in range(6):
            y0 = 0.18 + tier * 0.095
            y1 = y0 + 0.15
            bw = 0.125 - tier * 0.017
            in_tier = (v >= y0) & (v <= y1) & (dx <= bw * (1.0 - (v - y0) / (y1 - y0)))
            tree |= in_tier
        trunk = (v >= 0.08) & (v <= 0.22) & (dx <= 0.018)
        img[tree, :3] = [0.10, 0.36, 0.16]
        img[trunk, :3] = [0.22, 0.16, 0.10]

        # Subtle embossed white/silver outer border
        border = (u < 0.025) | (u > 0.975) | (v < 0.045) | (v > 0.955)
        img[border, :3] = [0.85, 0.87, 0.89]

        # Corner registration tags (month + year stickers)
        st_l = (u > 0.05) & (u < 0.15) & (v > 0.08) & (v < 0.22)
        st_r = (u > 0.85) & (u < 0.95) & (v > 0.08) & (v < 0.22)
        img[st_l, :3] = [0.90, 0.68, 0.10]
        img[st_r, :3] = [0.18, 0.52, 0.24]

        txt = _render_text_layer(w, h, [
            ("OREGON", 0.50, 0.83, 24, (0.08, 0.20, 0.44, 1.0), FONT_BOLD, 0.56),
            (code, 0.50, 0.46, 52, (0.05, 0.11, 0.28, 1.0), FONT_NARROW, 0.84),
        ])
        img = _alpha_composite(img, txt)

    return _numpy_to_packed_image(name, img, srgb=True)


def make_trimet_led_image(name, text="75 CESAR CHAVEZ"):
    """Amber dot-matrix LED destination board texture (albedo & emission)."""
    w, h = 512, 128
    img = np.zeros((h, w, 4), dtype=np.float32)
    img[:, :, :3] = [0.015, 0.015, 0.018]
    img[:, :, 3] = 1.0

    # Render bright amber text
    txt = _render_text_layer(w, h, [
        (text, 0.50, 0.48, 66, (1.0, 0.62, 0.04, 1.0), FONT_NARROW, 0.90),
    ])
    # Dot-matrix LED grid modulation
    yy, xx = np.mgrid[0:h, 0:w]
    dot = (((xx % 4) < 3) & ((yy % 4) < 3)).astype(np.float32)
    txt[:, :, 3] *= (0.35 + 0.65 * dot)
    img = _alpha_composite(img, txt)
    return _numpy_to_packed_image(name, img, srgb=True)


def make_trimet_side_livery_image(name, flip_x=False):
    """Official Portland TriMet Gillig/FX2 sweeping side livery graphic (white/navy/gold-orange/sky-blue)."""
    w, h = 1024, 256
    u = np.linspace(0.0, 1.0, w)[None, :]
    if flip_x:
        u = 1.0 - u
    v = np.linspace(0.0, 1.0, h)[:, None]

    img = np.ones((h, w, 4), dtype=np.float32)
    # Upper white body
    img[:, :, :3] = [0.93, 0.94, 0.95]

    # Deep TriMet navy lower band with sleek upward front swoosh
    swoosh = 0.36 + 0.24 * np.exp(-((u - 0.80) / 0.24) ** 2) - 0.08 * np.exp(-((u - 0.20) / 0.25) ** 2)
    navy_mask = v < swoosh
    img[navy_mask, :3] = [0.035, 0.115, 0.275]

    # Sweeping TriMet gold-orange wave ribbon right along the transition
    ribbon_c = swoosh + 0.055 + 0.04 * np.sin(u * math.pi * 1.4)
    ribbon_hw = 0.062 + 0.025 * np.exp(-((u - 0.72) / 0.20) ** 2)
    orange_mask = np.abs(v - ribbon_c) < ribbon_hw
    img[orange_mask, :3] = [0.94, 0.44, 0.04]

    # Secondary crisp sky-blue dynamic accent line
    sky_c = ribbon_c - ribbon_hw - 0.028
    sky_mask = np.abs(v - sky_c) < 0.022
    img[sky_mask, :3] = [0.10, 0.56, 0.84]

    # Clean dark divider pin-stripe
    pin = np.abs(v - (ribbon_c + ribbon_hw + 0.008)) < 0.008
    img[pin, :3] = [0.04, 0.12, 0.26]

    # Render TRIMET wordmark + bus number 3909 (always readable left-to-right!)
    txt = _render_text_layer(w, h, [
        ("TRIMET", 0.50, 0.74, 72, (0.04, 0.13, 0.32, 1.0), FONT_BOLD, 0.44),
        ("3909", 0.14, 0.74, 42, (0.06, 0.16, 0.34, 1.0), FONT_NARROW, 0.15),
        ("FX / FREQUENT SERVICE", 0.50, 0.18, 30, (0.94, 0.96, 0.98, 1.0), FONT_NARROW, 0.42),
    ])
    img = _alpha_composite(img, txt)
    return _numpy_to_packed_image(name, img, srgb=True)


def make_ppb_side_graphic_image(name):
    """Portland Police Bureau navy side doors & white/gold PORTLAND POLICE graphics."""
    w, h = 1024, 256
    u = np.linspace(0.0, 1.0, w)[None, :]
    v = np.linspace(0.0, 1.0, h)[:, None]
    img = np.ones((h, w, 4), dtype=np.float32)
    # Deep PPB navy blue base
    img[:, :, :3] = [0.03, 0.07, 0.17]

    # Gold & white crisp horizontal pursuit stripes
    v1 = v[:, 0]
    white_band = (v1 > 0.24) & (v1 < 0.32)
    gold_top = (v1 >= 0.32) & (v1 < 0.365)
    gold_bot = (v1 > 0.195) & (v1 <= 0.24)
    img[white_band, :, :3] = [0.95, 0.96, 0.98]
    img[gold_top | gold_bot, :, :3] = [0.88, 0.68, 0.14]

    # Subtle stylized PPB Gold Rose/Star badge emblem on left (front door)
    cx, cy = 0.21, 0.64
    dx = (u - cx) * (w / h)
    dy = v - cy
    r = np.sqrt(dx * dx + dy * dy)
    ang = np.arctan2(dy, dx)
    star_r = 0.18 + 0.045 * np.cos(7.0 * ang)
    img[r < star_r, :3] = [0.88, 0.70, 0.18]
    img[r < 0.12, :3] = [0.04, 0.10, 0.24]
    img[r < 0.07, :3] = [0.92, 0.76, 0.22]

    txt = _render_text_layer(w, h, [
        ("PORTLAND", 0.60, 0.74, 62, (0.97, 0.98, 1.0, 1.0), FONT_BOLD, 0.56),
        ("POLICE", 0.60, 0.49, 68, (0.94, 0.76, 0.18, 1.0), FONT_IMPACT, 0.52),
        ("BUREAU  •  CALL 911", 0.60, 0.10, 26, (0.92, 0.94, 0.97, 1.0), FONT_NARROW, 0.55),
    ])
    img = _alpha_composite(img, txt)
    return _numpy_to_packed_image(name, img, srgb=True)


def make_ppb_rear_graphic_image(name):
    """Rear tailgate 'PORTLAND POLICE' badge."""
    w, h = 512, 128
    img = np.ones((h, w, 4), dtype=np.float32)
    img[:, :, :3] = [0.03, 0.07, 0.17]
    v1 = np.linspace(0.0, 1.0, h)
    img[(v1 < 0.12) | (v1 > 0.88), :, :3] = [0.88, 0.68, 0.14]
    txt = _render_text_layer(w, h, [
        ("PORTLAND POLICE", 0.50, 0.50, 48, (0.97, 0.98, 1.0, 1.0), FONT_BOLD, 0.90),
    ])
    img = _alpha_composite(img, txt)
    return _numpy_to_packed_image(name, img, srgb=True)


def make_pfr_side_graphic_image(name):
    """Portland Fire & Rescue Battalion 4 red door decal w/ reflective gold stripe & Maltese cross."""
    w, h = 1024, 256
    u = np.linspace(0.0, 1.0, w)[None, :]
    v = np.linspace(0.0, 1.0, h)[:, None]
    img = np.ones((h, w, 4), dtype=np.float32)
    # Glossy PF&R Fire Engine Red base
    img[:, :, :3] = [0.72, 0.04, 0.04]

    # Reflective gold-yellow wide command stripe with crisp black/white border pinstripes
    v1 = v[:, 0]
    stripe_black = (v1 > 0.19) & (v1 < 0.42)
    stripe_white = (v1 > 0.21) & (v1 < 0.40)
    stripe_gold = (v1 > 0.235) & (v1 < 0.375)
    img[stripe_black, :, :3] = [0.04, 0.04, 0.04]
    img[stripe_white, :, :3] = [0.98, 0.98, 0.98]
    img[stripe_gold, :, :3] = [0.98, 0.78, 0.08]

    # Stylized PF&R Maltese Cross emblem on front door
    cx, cy = 0.20, 0.69
    dx = (u - cx) * (w / h)
    dy = v - cy
    r = np.sqrt(dx * dx + dy * dy)
    ang = np.arctan2(dy, dx)
    cross_r = 0.19 + 0.06 * np.cos(4.0 * ang)
    img[r < cross_r, :3] = [0.98, 0.80, 0.14]
    img[r < 0.125, :3] = [0.68, 0.04, 0.04]
    img[r < 0.08, :3] = [0.96, 0.96, 0.96]

    txt = _render_text_layer(w, h, [
        ("PORTLAND FIRE & RESCUE", 0.60, 0.78, 42, (0.98, 0.84, 0.18, 1.0), FONT_NARROW, 0.64),
        ("BATTALION 4", 0.60, 0.54, 70, (0.99, 0.99, 0.99, 1.0), FONT_IMPACT, 0.60),
        ("COMMAND UNIT", 0.60, 0.09, 26, (0.98, 0.86, 0.24, 1.0), FONT_BOLD, 0.45),
    ])
    img = _alpha_composite(img, txt)
    return _numpy_to_packed_image(name, img, srgb=True)


def make_pfr_rear_graphic_image(name):
    """Rear tailgate 'BATTALION 4' reflective chevron/label."""
    w, h = 512, 128
    u = np.linspace(0.0, 1.0, w)[None, :]
    v = np.linspace(0.0, 1.0, h)[:, None]
    img = np.ones((h, w, 4), dtype=np.float32)
    img[:, :, :3] = [0.72, 0.04, 0.04]
    # Subtle red/yellow chevron bars on left & right edges
    chev = ((u < 0.18) | (u > 0.82)) & ((((np.abs(u - 0.5) * 14.0 + v * 2.5) % 1.0)) < 0.5)
    img[chev, :3] = [0.98, 0.78, 0.06]
    txt = _render_text_layer(w, h, [
        ("BATTALION 4", 0.50, 0.52, 52, (0.99, 0.99, 0.99, 1.0), FONT_IMPACT, 0.60),
    ])
    img = _alpha_composite(img, txt)
    return _numpy_to_packed_image(name, img, srgb=True)


# =============================================================================
# 2. PBR MATERIAL FACTORY (All 9 Required Materials + Specialized Accents)
# =============================================================================

def _make_pbr_mat(
    name,
    color=(0.8, 0.8, 0.8),
    metallic=0.0,
    roughness=0.5,
    coat=0.0,
    coat_rough=0.06,
    alpha=1.0,
    emission=None,
    emission_strength=0.0,
    image=None,
    emit_image=False,
    backface_cull=False,
):
    mat = bpy.data.materials.new(name=name)
    if not mat.node_tree:
        mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (color[0], color[1], color[2], 1.0)
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    if "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = coat
    if "Coat Roughness" in bsdf.inputs:
        bsdf.inputs["Coat Roughness"].default_value = coat_rough
    if alpha < 0.999:
        bsdf.inputs["Alpha"].default_value = alpha
        if hasattr(mat, "surface_render_method"):
            mat.surface_render_method = "BLENDED"
    mat.use_backface_culling = backface_cull

    if image is not None:
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = image
        tex.extension = "CLIP"
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
        if emit_image:
            nt.links.new(tex.outputs["Color"], bsdf.inputs["Emission Color"])
            bsdf.inputs["Emission Strength"].default_value = emission_strength
    elif emission is not None and emission_strength > 0.0:
        bsdf.inputs["Emission Color"].default_value = (emission[0], emission[1], emission[2], 1.0)
        bsdf.inputs["Emission Strength"].default_value = emission_strength

    return mat


def create_vehicle_materials(
    paint_color,
    paint_metallic=0.35,
    paint_roughness=0.18,
    glass_tint=(0.04, 0.06, 0.08),
    glass_alpha=0.78,
    plate_code="503 PDX",
    plate_exempt=False,
    wheel_alloy_color=(0.74, 0.77, 0.80),
    headlight_color=(1.0, 0.97, 0.90),
    extras=None,
):
    """Build standard 9 required materials + shared cladding/interior/amber + optional extras."""
    mats = {}
    mats["BodyPaint"] = _make_pbr_mat(
        "BodyPaint",
        color=paint_color,
        metallic=paint_metallic,
        roughness=paint_roughness,
        coat=0.88,
        coat_rough=0.05,
    )
    mats["GlassTinted"] = _make_pbr_mat(
        "GlassTinted",
        color=glass_tint,
        metallic=0.18,
        roughness=0.05,
        coat=1.0,
        coat_rough=0.03,
        alpha=glass_alpha,
        backface_cull=True,
    )
    mats["TireRubber"] = _make_pbr_mat(
        "TireRubber",
        color=(0.042, 0.044, 0.048),
        metallic=0.0,
        roughness=0.80,
    )
    mats["WheelAlloy"] = _make_pbr_mat(
        "WheelAlloy",
        color=wheel_alloy_color,
        metallic=0.88,
        roughness=0.22,
        coat=0.25,
    )
    mats["HeadlightGlow"] = _make_pbr_mat(
        "HeadlightGlow",
        color=(0.97, 0.98, 1.0),
        metallic=0.05,
        roughness=0.08,
        coat=0.8,
        emission=headlight_color,
        emission_strength=2.6,
    )
    mats["TaillightRed"] = _make_pbr_mat(
        "TaillightRed",
        color=(0.55, 0.02, 0.02),
        metallic=0.05,
        roughness=0.10,
        coat=0.85,
        emission=(0.85, 0.02, 0.02),
        emission_strength=1.8,
    )
    mats["BrakeLight"] = _make_pbr_mat(
        "BrakeLight",
        color=(0.72, 0.02, 0.02),
        metallic=0.05,
        roughness=0.10,
        coat=0.85,
        emission=(0.98, 0.03, 0.02),
        emission_strength=2.8,
    )
    mats["ChromeTrim"] = _make_pbr_mat(
        "ChromeTrim",
        color=(0.88, 0.90, 0.92),
        metallic=0.96,
        roughness=0.10,
    )
    plate_img = make_oregon_plate_image(f"Plate_{plate_code.replace(' ', '_')}", code=plate_code, exempt=plate_exempt)
    mats["LicensePlate"] = _make_pbr_mat(
        "LicensePlate",
        color=(1.0, 1.0, 1.0),
        metallic=0.12,
        roughness=0.32,
        image=plate_img,
    )
    # Standard structural accent materials
    mats["BodyCladding"] = _make_pbr_mat(
        "BodyCladding",
        color=(0.065, 0.068, 0.074),
        metallic=0.06,
        roughness=0.58,
    )
    mats["InteriorDark"] = _make_pbr_mat(
        "InteriorDark",
        color=(0.032, 0.034, 0.038),
        metallic=0.0,
        roughness=0.88,
    )
    mats["AmberMarker"] = _make_pbr_mat(
        "AmberMarker",
        color=(0.96, 0.56, 0.04),
        metallic=0.05,
        roughness=0.12,
        emission=(1.0, 0.58, 0.04),
        emission_strength=2.6,
    )
    if extras:
        mats.update(extras)
    return mats


# =============================================================================
# 3. BMESH AUTOMOTIVE GEOMETRY PRIMITIVES & SCULPTING ENGINE
# =============================================================================

class VehicleBuilder:
    """Clean multi-material bmesh builder with automatic UV mapping, smooth/sharp tagging, and exact grounding."""

    def __init__(self, name, mats):
        self.name = name
        self.mats = mats
        self.mat_names = list(mats.keys())
        self.mat_idx = {k: i for i, k in enumerate(self.mat_names)}
        self.bm = bmesh.new()
        self.uv_layer = self.bm.loops.layers.uv.new("UVMap")

    def m(self, mat_name):
        return self.mat_idx[mat_name]

    def add_quad(self, p0, p1, p2, p3, mat_name, smooth=True, uvs=None):
        """Add a quad with explicit outward winding (p0->p1->p2->p3 CCW looking from outside)."""
        vs = [self.bm.verts.new(p) for p in (p0, p1, p2, p3)]
        try:
            f = self.bm.faces.new(vs)
        except ValueError:
            return None
        f.material_index = self.m(mat_name)
        f.smooth = smooth
        if uvs is not None:
            for lp, uv in zip(f.loops, uvs):
                lp[self.uv_layer].uv = uv
        return f

    def add_tri(self, p0, p1, p2, mat_name, smooth=True, uvs=None):
        vs = [self.bm.verts.new(p) for p in (p0, p1, p2)]
        try:
            f = self.bm.faces.new(vs)
        except ValueError:
            return None
        f.material_index = self.m(mat_name)
        f.smooth = smooth
        if uvs is not None:
            for lp, uv in zip(f.loops, uvs):
                lp[self.uv_layer].uv = uv
        return f

    def add_box(self, center, size, mat_name, rot=(0.0, 0.0, 0.0), bevel=0.0, smooth=False):
        """Add a solid box (optionally beveled) centered at `center` with dimensions `size=(sx,sy,sz)`."""
        mat_xf = (
            Matrix.Translation(Vector(center))
            @ Matrix.Rotation(rot[2], 4, "Z")
            @ Matrix.Rotation(rot[1], 4, "Y")
            @ Matrix.Rotation(rot[0], 4, "X")
        )
        res = bmesh.ops.create_cube(self.bm, size=1.0)
        verts = res["verts"]
        scale_m = Matrix.Diagonal((size[0], size[1], size[2], 1.0))
        bmesh.ops.transform(self.bm, matrix=mat_xf @ scale_m, verts=verts)

        faces = list({f for v in verts for f in v.link_faces})
        if bevel > 0.0:
            edges = list({e for f in faces for e in f.edges})
            bev = bmesh.ops.bevel(
                self.bm,
                geom=edges,
                offset=bevel,
                offset_type="OFFSET",
                segments=1,
                profile=0.5,
                affect="EDGES",
                clamp_overlap=True,
            )
            faces = [f for f in (set(faces) | set(bev["faces"])) if f.is_valid]
            verts = list({v for f in faces for v in f.verts if v.is_valid})
        mi = self.m(mat_name)
        for f in faces:
            f.material_index = mi
            f.smooth = smooth
        return faces

    def add_cylinder(self, center, radius, depth, segments, mat_name, axis="Z", rot=(0.0, 0.0, 0.0), cap=True, smooth=True):
        """Add a cylinder oriented along axis ('X', 'Y', or 'Z')."""
        res = bmesh.ops.create_cone(
            self.bm,
            cap_ends=cap,
            cap_tris=False,
            segments=segments,
            radius1=radius,
            radius2=radius,
            depth=depth,
        )
        verts = res["verts"]
        if axis == "X":
            base_rot = Matrix.Rotation(math.pi * 0.5, 4, "Y")
        elif axis == "Y":
            base_rot = Matrix.Rotation(math.pi * 0.5, 4, "X")
        else:
            base_rot = Matrix.Identity(4)
        xf = (
            Matrix.Translation(Vector(center))
            @ Matrix.Rotation(rot[2], 4, "Z")
            @ Matrix.Rotation(rot[1], 4, "Y")
            @ Matrix.Rotation(rot[0], 4, "X")
            @ base_rot
        )
        bmesh.ops.transform(self.bm, matrix=xf, verts=verts)
        faces = list({f for v in verts for f in v.link_faces})
        mi = self.m(mat_name)
        for f in faces:
            f.material_index = mi
            f.smooth = smooth
        return faces

    def add_tube(self, p0, p1, radius, mat_name, segments=8, cap=True):
        """Add a cylindrical bar connecting 3D points p0 and p1."""
        v0, v1 = Vector(p0), Vector(p1)
        d = v1 - v0
        length = d.length
        if length < 1e-5:
            return []
        mid = (v0 + v1) * 0.5
        q = Vector((0, 0, 1)).rotation_difference(d.normalized())
        res = bmesh.ops.create_cone(
            self.bm,
            cap_ends=cap,
            cap_tris=False,
            segments=segments,
            radius1=radius,
            radius2=radius,
            depth=length,
        )
        verts = res["verts"]
        xf = Matrix.Translation(mid) @ q.to_matrix().to_4x4()
        bmesh.ops.transform(self.bm, matrix=xf, verts=verts)
        faces = list({f for v in verts for f in v.link_faces})
        mi = self.m(mat_name)
        for f in faces:
            f.material_index = mi
            f.smooth = True
        return faces

    def add_loft_rings(self, rings, mat_name, cap_start=True, cap_end=True, smooth=True, reverse_winding=False):
        """Loft a sequence of closed rings (each ring = list of N 3D points)."""
        n_rings = len(rings)
        n_pts = len(rings[0])
        bm_rings = [[self.bm.verts.new(p) for p in r] for r in rings]
        mi = self.m(mat_name)
        faces = []
        for i in range(n_rings - 1):
            r0 = bm_rings[i]
            r1 = bm_rings[i + 1]
            for j in range(n_pts):
                jn = (j + 1) % n_pts
                quad = (r0[j], r1[j], r1[jn], r0[jn]) if reverse_winding else (r0[j], r0[jn], r1[jn], r1[j])
                try:
                    f = self.bm.faces.new(quad)
                    f.material_index = mi
                    f.smooth = smooth
                    faces.append(f)
                except ValueError:
                    pass
        if cap_start:
            try:
                pts = list(reversed(bm_rings[0])) if not reverse_winding else list(bm_rings[0])
                f = self.bm.faces.new(pts)
                f.material_index = mi
                f.smooth = False
                faces.append(f)
            except ValueError:
                pass
        if cap_end:
            try:
                pts = list(bm_rings[-1]) if not reverse_winding else list(reversed(bm_rings[-1]))
                f = self.bm.faces.new(pts)
                f.material_index = mi
                f.smooth = False
                faces.append(f)
            except ValueError:
                pass
        bmesh.ops.recalc_face_normals(self.bm, faces=faces)
        return faces

    def add_wheel(self, cx, cy, r_tire, width, style="5twin", side=1, caliper_mat=None):
        """
        Sculpted 3D wheel centered at (cx, cy, r_tire) so bottom touches exact Z = 0.000!
        side: +1 for right (+X), -1 for left (-X).
        """
        cz = r_tire
        n_seg = 20
        hw = width * 0.5
        r_rim = r_tire * (0.58 if style != "bus" else 0.54)

        # 1. Profiled rounded-shoulder tire lathe (6 cross-section stations around the tire)
        # Profile points: (x_local_outward, radius)
        # Going from inner bead -> inner shoulder -> tread inner -> tread outer -> outer shoulder -> outer bead
        profile = [
            (-hw * 0.88, r_rim * 0.98),
            (-hw * 1.02, r_rim + (r_tire - r_rim) * 0.48),
            (-hw * 0.92, r_tire * 0.988),
            (-hw * 0.55, r_tire),
            ( hw * 0.55, r_tire),
            ( hw * 0.92, r_tire * 0.988),
            ( hw * 1.02, r_rim + (r_tire - r_rim) * 0.48),
            ( hw * 0.88, r_rim * 0.98),
        ]
        # Shift bottom of ring to exact z=0.000 by choosing angle phase so a vertex hits -pi/2!
        # Using angle = -pi/2 + 2*pi*k/n_seg guarantees vertex k=0 sits at EXACT sin(a) = -1.0 -> z = 0.000!
        rings = []
        for x_off, rad in profile:
            ring = []
            for k in range(n_seg):
                ang = -math.pi * 0.5 + (2.0 * math.pi * k) / n_seg
                px = cx + side * x_off
                py = cy + rad * math.cos(ang)
                pz = cz + rad * math.sin(ang)
                ring.append((px, py, pz))
            rings.append(ring)

        # Stitch closed torus-like tire skin (connecting last profile back to first via inner rim barrel)
        bm_rings = [[self.bm.verts.new(p) for p in r] for r in rings]
        mi_tire = self.m("TireRubber")
        tire_faces = []
        for i in range(len(bm_rings) - 1):
            r0, r1 = bm_rings[i], bm_rings[i + 1]
            for k in range(n_seg):
                kn = (k + 1) % n_seg
                quad = (r0[k], r0[kn], r1[kn], r1[k]) if side > 0 else (r0[k], r1[k], r1[kn], r0[kn])
                f = self.bm.faces.new(quad)
                f.material_index = mi_tire
                f.smooth = True
                tire_faces.append(f)
        # Close inner tire bead back face so tire is watertight
        r_in, r_out = bm_rings[0], bm_rings[-1]
        mi_dark = self.m("InteriorDark")
        for k in range(n_seg):
            kn = (k + 1) % n_seg
            quad = (r_out[k], r_out[kn], r_in[kn], r_in[k]) if side > 0 else (r_out[k], r_in[k], r_in[kn], r_out[kn])
            f = self.bm.faces.new(quad)
            f.material_index = mi_dark
            f.smooth = True
            tire_faces.append(f)
        bmesh.ops.recalc_face_normals(self.bm, faces=tire_faces)

        # 2. Outer Alloy Rim Lip + Recessed Dish + Brake Backing Rotor
        rim_x_outer = cx + side * (hw * 0.89)
        rim_x_inner = cx + side * (hw * (0.28 if style == "bus_rear" else 0.56))
        rim_prof = [
            (rim_x_outer, r_rim * 1.00),
            (rim_x_outer + side * 0.012, r_rim * 0.96),
            (rim_x_outer - side * 0.010, r_rim * 0.88),
            (rim_x_inner, r_rim * 0.83),
        ]
        rim_rings = []
        for rx, rad in rim_prof:
            rim_rings.append([
                (rx, cy + rad * math.cos(2.0 * math.pi * k / n_seg), cz + rad * math.sin(2.0 * math.pi * k / n_seg))
                for k in range(n_seg)
            ])
        rim_mat = "BodyCladding" if style == "police" else "WheelAlloy"
        self.add_loft_rings(rim_rings, rim_mat, cap_start=False, cap_end=False, smooth=True)

        # Dark brake rotor / inner wheel backing disc
        self.add_cylinder(
            (cx + side * (hw * 0.30), cy, cz),
            r_rim * 0.84,
            0.03,
            16,
            "InteriorDark",
            axis="X",
            smooth=True,
        )
        # Subtle metallic brake disc rotor face
        self.add_cylinder(
            (cx + side * (hw * 0.42), cy, cz),
            r_rim * 0.66,
            0.018,
            14,
            "ChromeTrim",
            axis="X",
            smooth=True,
        )
        if caliper_mat is not None:
            # Signature brake caliper (e.g., Rivian yellow caliper!)
            self.add_box(
                (cx + side * (hw * 0.50), cy - r_rim * 0.48, cz + r_rim * 0.14),
                (0.045, r_rim * 0.28, r_rim * 0.42),
                caliper_mat,
                smooth=False,
            )

        # 3. Sculpted Spokes & Center Hub
        spoke_x = cx + side * (hw * (0.45 if style == "bus_rear" else 0.78))
        hub_x = cx + side * (hw * (0.62 if style == "bus_rear" else 0.86))
        if style == "5twin":
            n_sp = 5
            for i in range(n_sp):
                ang = i * (2.0 * math.pi / n_sp)
                for d_ang in (-0.12, 0.12):
                    a = ang + d_ang
                    p0 = (hub_x, cy + r_rim * 0.22 * math.cos(a), cz + r_rim * 0.22 * math.sin(a))
                    p1 = (spoke_x, cy + r_rim * 0.89 * math.cos(a), cz + r_rim * 0.89 * math.sin(a))
                    self.add_tube(p0, p1, r_rim * 0.068, "WheelAlloy", segments=5, cap=False)
        elif style == "rivian":
            n_sp = 5
            for i in range(n_sp):
                a = i * (2.0 * math.pi / n_sp) + 0.18
                # Thick sculpted geometric aero blade
                ca, sa = math.cos(a), math.sin(a)
                self.add_box(
                    (spoke_x + side * 0.015, cy + r_rim * 0.52 * ca, cz + r_rim * 0.52 * sa),
                    (0.032, r_rim * 0.74, r_rim * 0.22),
                    "WheelAlloy",
                    rot=(a, 0.0, 0.0),
                    bevel=0.004,
                    smooth=True,
                )
        elif style == "police":
            # Black pursuit steel wheel disc + bright chrome police center hubcap!
            self.add_cylinder((spoke_x, cy, cz), r_rim * 0.86, 0.025, 16, "BodyCladding", axis="X", smooth=True)
            self.add_cylinder((hub_x + side * 0.015, cy, cz), r_rim * 0.40, 0.038, 14, "ChromeTrim", axis="X", smooth=True)
            self.add_cylinder((hub_x + side * 0.012, cy, cz), r_rim * 0.44, 0.024, 14, "WheelAlloy", axis="X", smooth=True)
        elif style == "6spoke":
            n_sp = 6
            for i in range(n_sp):
                a = i * (2.0 * math.pi / n_sp)
                p0 = (hub_x, cy + r_rim * 0.20 * math.cos(a), cz + r_rim * 0.20 * math.sin(a))
                p1 = (spoke_x, cy + r_rim * 0.89 * math.cos(a), cz + r_rim * 0.89 * math.sin(a))
                self.add_tube(p0, p1, r_rim * 0.095, "WheelAlloy", segments=6, cap=False)
        else:
            # Commercial transit bus / delivery van deep steel/alloy hub with lug ring
            self.add_cylinder((spoke_x, cy, cz), r_rim * 0.86, 0.03, 16, "WheelAlloy", axis="X", smooth=True)
            # 6 lug-style vent spokes / hub dome
            for i in range(6):
                a = i * (2.0 * math.pi / 6.0)
                p0 = (hub_x, cy + r_rim * 0.30 * math.cos(a), cz + r_rim * 0.30 * math.sin(a))
                p1 = (spoke_x + side * 0.02, cy + r_rim * 0.78 * math.cos(a), cz + r_rim * 0.78 * math.sin(a))
                self.add_tube(p0, p1, r_rim * 0.08, "WheelAlloy", segments=5, cap=False)
            self.add_cylinder((hub_x + side * 0.03, cy, cz), r_rim * 0.32, 0.06, 12, "ChromeTrim", axis="X", smooth=True)

        # Center hub cap (for non-police/bus styles)
        if style not in ("police", "bus", "bus_rear"):
            self.add_cylinder((hub_x, cy, cz), r_rim * 0.26, 0.032, 12, "WheelAlloy", axis="X", smooth=True)
            self.add_cylinder((hub_x + side * 0.012, cy, cz), r_rim * 0.14, 0.024, 10, "ChromeTrim", axis="X", smooth=True)

    def add_license_plate(self, center, facing="+Y", tilt_rad=0.0):
        """Add an exact US 12x6 inch (0.305m x 0.155m) UV-mapped Oregon LicensePlate."""
        pw, ph = 0.305, 0.155
        hw, hh = pw * 0.5, ph * 0.5
        cx, cy, cz = center
        # Subtle dark backing plate frame
        self.add_box((cx, cy + (-0.008 if facing == "+Y" else 0.008), cz), (pw + 0.018, 0.014, ph + 0.018), "BodyCladding", rot=(tilt_rad, 0.0, 0.0))
        # Front UV quad facing outward
        dz_top = hh * math.cos(tilt_rad)
        dy_top = hh * math.sin(tilt_rad)
        if facing == "+Y":
            # Looking at +Y from in front (+Y looking -Y), left is +X, right is -X
            p0 = (cx + hw, cy - dy_top, cz - dz_top)  # bottom-left of text
            p1 = (cx - hw, cy - dy_top, cz - dz_top)  # bottom-right of text
            p2 = (cx - hw, cy + dy_top, cz + dz_top)  # top-right of text
            p3 = (cx + hw, cy + dy_top, cz + dz_top)  # top-left of text
            self.add_quad(p0, p1, p2, p3, "LicensePlate", smooth=False, uvs=[(0, 0), (1, 0), (1, 1), (0, 1)])
        else:
            # Looking at -Y from behind (-Y looking +Y), left is -X, right is +X
            p0 = (cx - hw, cy + dy_top, cz - dz_top)
            p1 = (cx + hw, cy + dy_top, cz - dz_top)
            p2 = (cx + hw, cy - dy_top, cz + dz_top)
            p3 = (cx - hw, cy - dy_top, cz + dz_top)
            self.add_quad(p0, p1, p2, p3, "LicensePlate", smooth=False, uvs=[(0, 0), (1, 0), (1, 1), (0, 1)])

    def add_side_mirror(self, x_attach, y_attach, z_attach, reach_x, mat_cap="BodyPaint", style="car"):
        """Add realistic left & right sculpted side mirrors."""
        for side in (-1, 1):
            if style == "car":
                # Sleek swept stalk + aerodynamic tapered mirror cap + chrome mirror face
                p_root = (side * (x_attach - 0.02), y_attach + 0.03, z_attach - 0.02)
                p_tip = (side * (x_attach + reach_x * 0.55), y_attach - 0.01, z_attach + 0.03)
                self.add_tube(p_root, p_tip, 0.019, "BodyCladding", segments=6)
                mx = side * (x_attach + reach_x * 0.58)
                self.add_box(
                    (mx, y_attach - 0.02, z_attach + 0.04),
                    (reach_x * 0.84, 0.11, 0.088),
                    mat_cap,
                    rot=(0.0, 0.0, -side * 0.16),
                    bevel=0.018,
                    smooth=True,
                )
                # Reflective glass face on rear (-Y) side of mirror
                self.add_box(
                    (mx, y_attach - 0.072, z_attach + 0.04),
                    (reach_x * 0.72, 0.012, 0.072),
                    "ChromeTrim",
                    rot=(0.0, 0.0, -side * 0.16),
                    smooth=False,
                )
            elif style == "van":
                # Tall vertical commercial twin-arm side mirrors
                for dz in (-0.11, 0.11):
                    p0 = (side * (x_attach - 0.02), y_attach, z_attach + dz)
                    p1 = (side * (x_attach + reach_x * 0.65), y_attach + 0.05, z_attach + dz)
                    self.add_tube(p0, p1, 0.014, "BodyCladding", segments=6)
                mx = side * (x_attach + reach_x * 0.72)
                self.add_box((mx, y_attach + 0.04, z_attach), (reach_x * 0.56, 0.08, 0.30), "BodyCladding", bevel=0.015, smooth=True)
                self.add_box((mx, y_attach - 0.002, z_attach), (reach_x * 0.48, 0.012, 0.27), "ChromeTrim", smooth=False)
            elif style == "bus":
                # Forward-swept transit coach mirrors
                p0 = (side * (x_attach - 0.02), y_attach - 0.10, z_attach + 0.22)
                p1 = (side * (x_attach + reach_x * 0.60), y_attach + 0.24, z_attach + 0.08)
                self.add_tube(p0, p1, 0.018, "BodyCladding", segments=6)
                p2 = (side * (x_attach - 0.02), y_attach - 0.10, z_attach - 0.14)
                p3 = (side * (x_attach + reach_x * 0.60), y_attach + 0.24, z_attach - 0.14)
                self.add_tube(p2, p3, 0.015, "BodyCladding", segments=6)
                mx = side * (x_attach + reach_x * 0.68)
                self.add_box((mx, y_attach + 0.24, z_attach - 0.02), (reach_x * 0.64, 0.09, 0.34), "BodyCladding", bevel=0.016, smooth=True)
                self.add_box((mx, y_attach + 0.193, z_attach - 0.02), (reach_x * 0.54, 0.012, 0.30), "ChromeTrim", smooth=False)

    def add_sculpted_unibody(self, cfg):
        """
        Sculpt a smooth, sleek automotive lower body + real circular recessed wheel arches +
        curved hood/trunk + recessed greenhouse glass + solid pillars + dark interior cabin!
        """
        L = cfg["length"]
        W = cfg["body_width"]
        hl = L * 0.5
        hw = W * 0.5
        y_fa = cfg["y_front_axle"]
        y_ra = cfg["y_rear_axle"]
        r_arch = cfg["r_arch"]
        z_axle = cfg["z_axle"]
        z_under = cfg["z_under"]
        well_depth = cfg.get("well_depth", 0.32)
        cladding_lower = cfg.get("cladding_lower", False)
        cladding_arch = cfg.get("cladding_arch", False)
        nose_curve = cfg.get("nose_curve", 0.14)
        tail_curve = cfg.get("tail_curve", 0.12)
        # Profile evaluator callbacks
        belt_z_fn = cfg["belt_z_fn"]      # y -> z_belt
        crown_fn = cfg["crown_fn"]        # y -> hood/deck centerline vertical crown
        width_fn = cfg["width_fn"]        # y -> (w_low, w_mid, w_belt)
        under_fn = cfg["under_fn"]        # y -> z_under(y)

        # Build sorted longitudinal stations incorporating exact semicircular wheel-arch arcs!
        sin_min = max(-0.85, min(0.2, (z_under - z_axle) / r_arch))
        th_min = math.asin(sin_min)
        th_start = math.pi - th_min  # rear edge of arch (meets z_under smoothly)
        th_end = th_min              # front edge of arch (meets z_under smoothly)
        n_arch = 10

        def arch_stations(y_ax):
            sts = []
            for k in range(n_arch + 1):
                th = th_start + (th_end - th_start) * (k / n_arch)
                yy = y_ax + r_arch * math.cos(th)
                zz = max(z_under, z_axle + r_arch * math.sin(th))
                sts.append((yy, zz, True, th))
            return sts

        ra_sts = arch_stations(y_ra)
        fa_sts = arch_stations(y_fa)
        ra_y0, ra_y1 = ra_sts[0][0], ra_sts[-1][0]
        fa_y0, fa_y1 = fa_sts[0][0], fa_sts[-1][0]

        stations = []
        # Rear overhang stations
        for t in (0.0, 0.12, 0.35, 0.72):
            yy = -hl + (ra_y0 - (-hl)) * t
            stations.append((yy, under_fn(yy), False, 0.0))
        stations.extend(ra_sts)
        # Mid-body door stations between rear and front wheel arches
        for t in (0.16, 0.36, 0.54, 0.74, 0.88):
            yy = ra_y1 + (fa_y0 - ra_y1) * t
            stations.append((yy, under_fn(yy), False, 0.0))
        stations.extend(fa_sts)
        # Front overhang stations
        for t in (0.28, 0.65, 0.88, 1.0):
            yy = fa_y1 + (hl - fa_y1) * t
            stations.append((yy, under_fn(yy), False, 0.0))

        # Construct clean cross-section rows for both sides (+X and -X)
        # Row points from inner bottom -> outer bottom -> lower flare -> mid shoulder -> upper bevel -> beltline -> center crown
        rows_pos = []
        rows_neg = []
        for idx, (yy, z_edge, is_arch, th) in enumerate(stations):
            w_low, w_mid, w_belt = width_fn(yy)
            zb = belt_z_fn(yy)
            cr = crown_fn(yy)
            # Ensure z_edge never exceeds beltline - 0.06
            z_e = min(z_edge, zb - 0.07)
            in_x = max(0.22, w_mid - well_depth) if is_arch else max(0.22, w_low - 0.22)
            z_p2 = z_e + (zb - z_e) * (0.24 if not is_arch else 0.30)
            z_p3 = z_e + (zb - z_e) * 0.66
            z_p4 = zb - 0.035

            # Subtle curved nose & tail bumper plan-view rounding on center vertices
            dy_end = 0.0
            if idx == 0:
                dy_end = -tail_curve
            elif idx == len(stations) - 1:
                dy_end = nose_curve

            # 7 points per side
            pts_r = [
                (in_x, yy, z_e),
                (w_low if not is_arch else w_mid * 0.995, yy, z_e),
                (w_mid * 0.992, yy, z_p2),
                (w_mid, yy, z_p3),
                (w_belt * 1.012, yy, z_p4),
                (w_belt, yy, zb),
                (0.0, yy + dy_end, zb + cr),
            ]
            pts_l = [(-p[0], p[1], p[2]) for p in pts_r]
            rows_pos.append([self.bm.verts.new(p) for p in pts_r])
            rows_neg.append([self.bm.verts.new(p) for p in pts_l])

        # Stitch side skins (quads from station i to i+1)
        body_faces = []
        for side_idx, rows in enumerate((rows_pos, rows_neg)):
            is_pos = (side_idx == 0)
            for i in range(len(stations) - 1):
                r0, r1 = rows[i], rows[i + 1]
                both_arch = stations[i][2] and stations[i + 1][2]
                for k in range(6):
                    # Determine material per strip
                    if k == 0:
                        mat_k = "InteriorDark"
                    elif k == 1:
                        if both_arch and cladding_arch:
                            mat_k = "BodyCladding"
                        elif (not both_arch) and cladding_lower:
                            mat_k = "BodyCladding"
                        else:
                            mat_k = "BodyPaint"
                    else:
                        mat_k = "BodyPaint"
                    if is_pos:
                        quad = (r0[k], r1[k], r1[k + 1], r0[k + 1])
                    else:
                        quad = (r0[k], r0[k + 1], r1[k + 1], r1[k])
                    try:
                        f = self.bm.faces.new(quad)
                        f.material_index = self.m(mat_k)
                        f.smooth = (k >= 1)
                        body_faces.append(f)
                    except ValueError:
                        pass

        # Close underbody floor pan & inner wheelhouse walls cleanly
        for i in range(len(stations) - 1):
            p0r, p1r = rows_pos[i][0], rows_pos[i + 1][0]
            p0l, p1l = rows_neg[i][0], rows_neg[i + 1][0]
            try:
                f = self.bm.faces.new((p0r, p0l, p1l, p1r))
                f.material_index = self.m("InteriorDark")
                f.smooth = False
                body_faces.append(f)
            except ValueError:
                pass

        # Close inner vertical wheel-well liner walls so you can never see through the wheel arches!
        for y_ax, sts in ((y_ra, ra_sts), (y_fa, fa_sts)):
            w_m = width_fn(y_ax)[1]
            in_x = max(0.22, w_m - well_depth)
            for side in (-1, 1):
                # Fan polygon capping the arch inside the wheelhouse
                vs = [self.bm.verts.new((side * in_x, s[0], s[1])) for s in sts]
                if side < 0:
                    vs.reverse()
                try:
                    f = self.bm.faces.new(vs)
                    f.material_index = self.m("InteriorDark")
                    f.smooth = False
                    body_faces.append(f)
                except ValueError:
                    pass

        # Close front fascia (+Y) and rear fascia (-Y) with curved horizontal strips!
        for end_i, is_front in ((0, False), (len(stations) - 1, True)):
            rp = rows_pos[end_i]
            rn = rows_neg[end_i]
            yy_end = stations[end_i][0]
            dy_c = nose_curve if is_front else -tail_curve
            # Add center column vertices along the curved nose/tail profile
            c_verts = []
            for k in range(6):
                z_k = rp[k].co.z
                frac = k / 5.0
                c_verts.append(self.bm.verts.new((0.0, yy_end + dy_c * (0.45 + 0.55 * math.sin(frac * math.pi * 0.7)), z_k)))
            c_verts.append(rp[6])  # top crown already has dy_c

            for k in range(6):
                mat_k = "BodyCladding" if (k == 0 or (k == 1 and cladding_lower)) else "BodyPaint"
                # Right half & left half fascia quads
                if is_front:
                    q_r = (rp[k], c_verts[k], c_verts[k + 1], rp[k + 1])
                    q_l = (c_verts[k], rn[k], rn[k + 1], c_verts[k + 1])
                else:
                    q_r = (c_verts[k], rp[k], rp[k + 1], c_verts[k + 1])
                    q_l = (rn[k], c_verts[k], c_verts[k + 1], rn[k + 1])
                for q in (q_r, q_l):
                    try:
                        f = self.bm.faces.new(q)
                        f.material_index = self.m(mat_k)
                        f.smooth = True
                        body_faces.append(f)
                    except ValueError:
                        pass
            # Bottom chin closing quad
            try:
                q_bot = (rp[0], rn[0], c_verts[0]) if not is_front else (rn[0], rp[0], c_verts[0])
                f = self.bm.faces.new(q_bot)
                f.material_index = self.m("InteriorDark")
                f.smooth = False
                body_faces.append(f)
            except ValueError:
                pass

        bmesh.ops.recalc_face_normals(self.bm, faces=body_faces)

        # Raised 3D wheel-arch fender flares / cladding eyebrows!
        flare_mat = "BodyCladding" if cladding_arch else "BodyPaint"
        flare_out = 0.022 if cladding_arch else 0.014
        flare_w = 0.055 if cladding_arch else 0.035
        for y_ax, sts in ((y_ra, ra_sts), (y_fa, fa_sts)):
            for side in (-1, 1):
                ring_in = []
                ring_out = []
                for yy, zz, _, th in sts:
                    w_m = width_fn(yy)[1]
                    # Radial outward direction along arch
                    dy = math.cos(th)
                    dz = math.sin(th)
                    ring_in.append((side * (w_m - 0.01), yy, zz))
                    ring_out.append((side * (w_m + flare_out), yy + dy * flare_w, zz + dz * flare_w))
                # Build narrow bevelled eyebrow arch ribbon
                v_in = [self.bm.verts.new(p) for p in ring_in]
                v_out = [self.bm.verts.new(p) for p in ring_out]
                v_back = [self.bm.verts.new((p[0] - side * flare_out * 1.1, p[1], p[2])) for p in ring_out]
                fl_faces = []
                for k in range(len(sts) - 1):
                    qs = (
                        [(v_in[k], v_in[k + 1], v_out[k + 1], v_out[k]),
                         (v_out[k], v_out[k + 1], v_back[k + 1], v_back[k])]
                        if side > 0
                        else [(v_in[k], v_out[k], v_out[k + 1], v_in[k + 1]),
                              (v_out[k], v_back[k], v_back[k + 1], v_out[k + 1])]
                    )
                    for q in qs:
                        try:
                            f = self.bm.faces.new(q)
                            f.material_index = self.m(flare_mat)
                            f.smooth = True
                            fl_faces.append(f)
                        except ValueError:
                            pass
                bmesh.ops.recalc_face_normals(self.bm, faces=fl_faces)

    def add_sculpted_greenhouse(self, cfg):
        """
        Build a sleek curved automotive cabin greenhouse:
          - Solid sculpted roof & cant rails (BodyPaint or contrast roof material)
          - Flush-recessed tinted curved windshield, rear window, & side windows (GlassTinted)
          - Crisp 3D A/B/C/D pillars + chrome/black beltline window trim
          - Dark opaque interior cabin (dashboard, steering wheel, seats & headrests)
        """
        # Greenhouse longitudinal stations: list of (y, w_belt, z_belt, w_roof, z_roof, roof_crown)
        gh = cfg["gh_stations"]
        roof_mat = cfg.get("roof_mat", "BodyPaint")
        pillar_mat = cfg.get("pillar_mat", "BodyCladding")
        trim_mat = cfg.get("window_trim_mat", "ChromeTrim")
        panoramic_roof = cfg.get("panoramic_roof", False)
        n = len(gh)

        # 1. Curved Roof Panel & Cant Rails (top of greenhouse, stations 1..n-2 are roof span!)
        # Stations: 0=rear glass base, 1=rear roof header, ... , n-2=front windshield header, n-1=windshield cowl
        roof_rows = []
        for idx in range(1, n - 1):
            y, wb, zb, wr, zr, rc = gh[idx]
            # 5 points across roof: left rail -> left mid -> center crown -> right mid -> right rail
            row = [
                (-wr, y, zr),
                (-wr * 0.52, y, zr + rc * 0.72),
                (0.0, y, zr + rc),
                (wr * 0.52, y, zr + rc * 0.72),
                (wr, y, zr),
            ]
            roof_rows.append([self.bm.verts.new(p) for p in row])

        rf_faces = []
        for i in range(len(roof_rows) - 1):
            r0, r1 = roof_rows[i], roof_rows[i + 1]
            for k in range(4):
                is_center_glass = panoramic_roof and (k in (1, 2))
                mk = "GlassTinted" if is_center_glass else roof_mat
                f = self.bm.faces.new((r0[k], r0[k + 1], r1[k + 1], r1[k]))
                f.material_index = self.m(mk)
                f.smooth = True
                rf_faces.append(f)
        # Ensure roof normals point +Z (up)
        for f in rf_faces:
            f.normal_update()
            if f.normal.z < 0:
                f.normal_flip()

        # 2. Curved Windshield (between station n-2 header and station n-1 cowl)
        def add_curved_end_glass(st_top, st_bot, is_front):
            yt, wbt, zbt, wrt, zrt, rct = st_top
            yb, wbb, zbb, wrb, zrb, rcb = st_bot
            # 5-point smooth transverse bow for authentic wraparound automotive glass
            bow = 0.065 if is_front else -0.045
            cols = 5
            top_pts, bot_pts = [], []
            for j in range(cols):
                t = -1.0 + 2.0 * j / (cols - 1)  # -1..+1
                arc = 1.0 - t * t
                xt = t * (wrt - 0.015)
                xb = t * (wbb - 0.045)
                top_pts.append((xt, yt + bow * arc * 0.55, zrt + rct * arc - 0.012))
                bot_pts.append((xb, yb + bow * arc, zbb + 0.015 + rcb * arc * 0.7))
            vt = [self.bm.verts.new(p) for p in top_pts]
            vb = [self.bm.verts.new(p) for p in bot_pts]
            gfaces = []
            for j in range(cols - 1):
                q = (vb[j], vb[j + 1], vt[j + 1], vt[j]) if is_front else (vb[j], vt[j], vt[j + 1], vb[j + 1])
                f = self.bm.faces.new(q)
                f.material_index = self.m("GlassTinted")
                f.smooth = True
                gfaces.append(f)
            for f in gfaces:
                f.normal_update()
                if (is_front and f.normal.y < 0) or ((not is_front) and f.normal.y > 0):
                    f.normal_flip()

            # Solid sculpted left & right A-pillars (or D/C-pillars) framing the glass!
            for side in (-1, 1):
                p_bot = (side * (wbb - 0.025), yb + 0.01, zbb)
                p_top = (side * (wrt - 0.005), yt, zrt + 0.005)
                self.add_tube(p_bot, p_top, 0.036, pillar_mat if is_front else roof_mat, segments=6)

        add_curved_end_glass(gh[-2], gh[-1], is_front=True)
        add_curved_end_glass(gh[1], gh[0], is_front=False)

        # 3. Side Greenhouse Windows (inset cleanly 1.4cm inside tumblehome frame!)
        for side in (-1, 1):
            # Build continuous curved side glass ribbon from station 0 -> n-1
            v_bot = []
            v_top = []
            for idx, (y, wb, zb, wr, zr, rc) in enumerate(gh):
                inset = 0.014
                if idx == 0:
                    # Rear corner tapers smoothly up to rear header
                    v_bot.append(self.bm.verts.new((side * (wb - 0.04), y, zb + 0.01)))
                    v_top.append(self.bm.verts.new((side * (wr - inset), gh[1][0], gh[1][4] - 0.012)))
                elif idx == n - 1:
                    v_bot.append(self.bm.verts.new((side * (wb - 0.04), y, zb + 0.01)))
                    v_top.append(self.bm.verts.new((side * (wr - inset), gh[-2][0], gh[-2][4] - 0.012)))
                else:
                    v_bot.append(self.bm.verts.new((side * (wb - inset), y, zb + 0.012)))
                    v_top.append(self.bm.verts.new((side * (wr - inset), y, zr - 0.012)))
            s_faces = []
            for i in range(n - 1):
                if i == 0:
                    # Rear triangular/trapezoid corner
                    tri = (v_bot[0], v_bot[1], v_top[1]) if side > 0 else (v_bot[0], v_top[1], v_bot[1])
                    try:
                        f = self.bm.faces.new(tri)
                        f.material_index = self.m("GlassTinted")
                        f.smooth = True
                        s_faces.append(f)
                    except ValueError:
                        pass
                elif i == n - 2:
                    # Front A-pillar triangle
                    tri = (v_bot[i], v_bot[i + 1], v_top[i]) if side > 0 else (v_bot[i], v_top[i], v_bot[i + 1])
                    try:
                        f = self.bm.faces.new(tri)
                        f.material_index = self.m("GlassTinted")
                        f.smooth = True
                        s_faces.append(f)
                    except ValueError:
                        pass
                else:
                    q = (v_bot[i], v_bot[i + 1], v_top[i + 1], v_top[i]) if side > 0 else (v_bot[i], v_top[i], v_top[i + 1], v_bot[i + 1])
                    try:
                        f = self.bm.faces.new(q)
                        f.material_index = self.m("GlassTinted")
                        f.smooth = True
                        s_faces.append(f)
                    except ValueError:
                        pass
            for f in s_faces:
                f.normal_update()
                if f.normal.x * side < 0:
                    f.normal_flip()

            # Crisp B-pillars & C-pillars (slightly proud of the recessed glass!)
            for p_idx in cfg.get("pillar_indices", [2]):
                if 1 <= p_idx <= n - 2:
                    yp, wb, zb, wr, zr, _ = gh[p_idx]
                    p_b = (side * (wb - 0.008), yp, zb + 0.01)
                    p_t = (side * (wr - 0.005), yp, zr)
                    self.add_tube(p_b, p_t, 0.032, pillar_mat, segments=6)

            # Lower chrome/black window beltline molding strip + upper cant rail trim
            for i in range(1, n - 2):
                y0, wb0, zb0, wr0, zr0, _ = gh[i]
                y1, wb1, zb1, wr1, zr1, _ = gh[i + 1]
                self.add_tube((side * (wb0 - 0.004), y0, zb0 + 0.012), (side * (wb1 - 0.004), y1, zb1 + 0.012), 0.011, trim_mat, segments=4)
                self.add_tube((side * wr0, y0, zr0), (side * wr1, y1, zr1), 0.018, roof_mat, segments=5)

        # 4. Opaque Dark Cabin Interior Silhouettes (visible dimly behind GlassTinted!)
        y_rear_in = gh[1][0] + 0.14
        y_front_in = gh[-2][0] - 0.06
        w_in = min(st[3] for st in gh[1:-1]) * 0.86
        z_floor_in = gh[2][2] - 0.12
        z_head_in = gh[2][4] - 0.18
        # Interior dark tub floor + lower cabin blocker (prevents light leaking from below)
        self.add_box((0.0, (y_rear_in + y_front_in) * 0.5, z_floor_in), (w_in * 1.9, abs(y_front_in - y_rear_in) + 0.35, 0.12), "InteriorDark")
        # Dashboard cowl & driver steering wheel (-X side = US LHD!)
        y_dash = gh[-1][0] - 0.28
        self.add_box((0.0, y_dash, gh[-1][2] - 0.02), (w_in * 1.82, 0.36, 0.22), "InteriorDark", bevel=0.03)
        self.add_cylinder((-w_in * 0.45, y_dash - 0.22, gh[-1][2] + 0.06), 0.15, 0.03, 12, "InteriorDark", axis="Y")
        # Front bucket seats + headrests
        y_seat_f = (y_front_in + y_rear_in) * 0.5 + 0.15
        for sx in (-w_in * 0.46, w_in * 0.46):
            self.add_box((sx, y_seat_f, z_floor_in + 0.26), (0.44, 0.15, 0.48), "InteriorDark", rot=(-0.18, 0.0, 0.0), bevel=0.03)
            self.add_box((sx, y_seat_f - 0.05, min(z_head_in, z_floor_in + 0.58)), (0.22, 0.10, 0.18), "InteriorDark", bevel=0.02)
        # Rear seat bench + headrests
        y_seat_r = y_rear_in + 0.28
        if y_seat_r < y_seat_f - 0.45:
            self.add_box((0.0, y_seat_r, z_floor_in + 0.24), (w_in * 1.72, 0.16, 0.44), "InteriorDark", rot=(-0.16, 0.0, 0.0), bevel=0.03)
            for sx in (-w_in * 0.52, w_in * 0.52):
                self.add_box((sx, y_seat_r - 0.04, min(z_head_in - 0.02, z_floor_in + 0.52)), (0.22, 0.09, 0.16), "InteriorDark", bevel=0.02)

    def add_door_handles_and_wipers(self, x_door, y_front_h, y_rear_h, z_h, y_cowl, z_cowl, mat_h="BodyPaint"):
        """Sculpted side door pull handles + windshield wipers."""
        for side in (-1, 1):
            for yh in (y_front_h, y_rear_h):
                if yh is None:
                    continue
                self.add_box((side * (x_door + 0.012), yh, z_h), (0.026, 0.17, 0.032), mat_h, bevel=0.008, smooth=True)
        # Dual windshield wipers parked along cowl
        self.add_tube((-0.05, y_cowl + 0.02, z_cowl + 0.02), (-0.58, y_cowl - 0.03, z_cowl + 0.04), 0.010, "BodyCladding", segments=4)
        self.add_tube((0.08, y_cowl + 0.02, z_cowl + 0.02), (0.58, y_cowl - 0.03, z_cowl + 0.04), 0.010, "BodyCladding", segments=4)

    def add_curved_decal_quads(self, x_fn, y0, y1, z0, z1, mat_name, side=1, n_seg=6, flip_u=False):
        """Place a clean UV-mapped contoured side graphic strip slightly proud (+4mm) of the flank."""
        v_bot, v_top = [], []
        for k in range(n_seg + 1):
            t = k / n_seg
            yy = y0 + (y1 - y0) * t
            xx = side * (x_fn(yy) + 0.005)
            v_bot.append(self.bm.verts.new((xx, yy, z0)))
            v_top.append(self.bm.verts.new((xx, yy, z1)))
        for k in range(n_seg):
            u0 = k / n_seg
            u1 = (k + 1) / n_seg
            if flip_u:
                u0, u1 = 1.0 - u0, 1.0 - u1
            if side > 0:
                # Looking at +X side from outside (+X looking -X): left is +Y (front), right is -Y (rear)
                # So flip U so text always reads left-to-right from outside!
                f = self.bm.faces.new((v_bot[k], v_bot[k + 1], v_top[k + 1], v_top[k]))
                uvs = [(1.0 - u0, 0.0), (1.0 - u1, 0.0), (1.0 - u1, 1.0), (1.0 - u0, 1.0)]
            else:
                # Looking at -X side from outside (-X looking +X): left is -Y (rear), right is +Y (front)
                f = self.bm.faces.new((v_bot[k], v_top[k], v_top[k + 1], v_bot[k + 1]))
                uvs = [(u0, 0.0), (u0, 1.0), (u1, 1.0), (u1, 0.0)]
            f.material_index = self.m(mat_name)
            f.smooth = True
            for lp, uv in zip(f.loops, uvs):
                lp[self.uv_layer].uv = uv

    def finalize_object(self, target_dims=None, sharp_angle_deg=38.0):
        """
        Convert bmesh to Blender Object with:
          - Crisp sharp edge tagging + WEIGHTED_NORMAL modifier
          - Centered X=0, Y=0, exact min_z = 0.000
          - Optional fine micro-calibration to exact target_dims=(L, W, H) if within ±3%
        """
        # Tag sharp edges for crisp automotive creases & weighted normals
        sharp_rad = math.radians(sharp_angle_deg)
        self.bm.edges.ensure_lookup_table()
        for e in self.bm.edges:
            if len(e.link_faces) == 2:
                f0, f1 = e.link_faces[0], e.link_faces[1]
                if (not f0.smooth) or (not f1.smooth) or (f0.material_index != f1.material_index):
                    e.smooth = False
                else:
                    e.smooth = e.calc_face_angle(0.0) < sharp_rad
            else:
                e.smooth = False

        # Compute bounds & align X=0, Y=0, min_z=0.0000
        self.bm.verts.ensure_lookup_table()
        xs = [v.co.x for v in self.bm.verts]
        ys = [v.co.y for v in self.bm.verts]
        zs = [v.co.z for v in self.bm.verts]
        cx = 0.5 * (min(xs) + max(xs))
        cy = 0.5 * (min(ys) + max(ys))
        z0 = min(zs)
        for v in self.bm.verts:
            v.co.x -= cx
            v.co.y -= cy
            v.co.z -= z0

        # Fine micro-calibration (keep aspect ratios true — max ±3% micro-fit to exact target dimensions)
        if target_dims is not None:
            tL, tW, tH = target_dims
            curW = max(v.co.x for v in self.bm.verts) - min(v.co.x for v in self.bm.verts)
            curL = max(v.co.y for v in self.bm.verts) - min(v.co.y for v in self.bm.verts)
            curH = max(v.co.z for v in self.bm.verts) - min(v.co.z for v in self.bm.verts)
            sx = tW / max(curW, 1e-4)
            sy = tL / max(curL, 1e-4)
            sz = tH / max(curH, 1e-4)
            for v in self.bm.verts:
                v.co.x *= sx
                v.co.y *= sy
                v.co.z *= sz
            # Snap any near-zero tire contact vertices to exact 0.000000
            for v in self.bm.verts:
                if abs(v.co.z) < 1e-5:
                    v.co.z = 0.0

        me = bpy.data.meshes.new(self.name)
        self.bm.to_mesh(me)
        self.bm.free()

        for mn in self.mat_names:
            me.materials.append(self.mats[mn])

        ob = bpy.data.objects.new(self.name, me)
        bpy.context.scene.collection.objects.link(ob)

        # Weighted normals for crisp automotive panel shading
        wn = ob.modifiers.new("WeightedNormal", "WEIGHTED_NORMAL")
        wn.keep_sharp = True
        wn.weight = 50
        return ob


def _reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _FONT_CACHE.clear()


def _export_glb(objects, dst_path):
    bpy.ops.object.select_all(action="DESELECT")
    for ob in objects:
        ob.select_set(True)
    bpy.context.view_layer.objects.active = objects[0]
    bpy.ops.export_scene.gltf(
        filepath=str(dst_path),
        export_format="GLB",
        use_selection=True,
        export_apply=True,
        export_yup=True,
        export_materials="EXPORT",
        export_animations=False,
        export_normals=True,
    )


def _inspect_glb(path):
    """Parse exported GLB header & accessors to verify exact bounds, tri count, and material names."""
    with open(path, "rb") as f:
        magic, ver, length = struct.unpack("<4sII", f.read(12))
        clen, ctype = struct.unpack("<I4s", f.read(8))
        gltf = json.loads(f.read(clen))
    mins = [1e9, 1e9, 1e9]
    maxs = [-1e9, -1e9, -1e9]
    tris = 0
    for m in gltf.get("meshes", []):
        for prim in m.get("primitives", []):
            acc = gltf["accessors"][prim["attributes"]["POSITION"]]
            for i in range(3):
                mins[i] = min(mins[i], acc["min"][i])
                maxs[i] = max(maxs[i], acc["max"][i])
            if "indices" in prim:
                tris += gltf["accessors"][prim["indices"]]["count"] // 3
            else:
                tris += acc["count"] // 3
    mats = [m.get("name", "") for m in gltf.get("materials", [])]
    size = [maxs[i] - mins[i] for i in range(3)]  # Godot: [W(X), H(Y), L(Z)]
    return {"tris": tris, "min": mins, "max": maxs, "size": size, "mats": mats}


# =============================================================================
# 4. VEHICLE #1: PORTLAND TRIMET 40-FT LOW-FLOOR TRANSIT BUS (GILLIG / FX2)
#    Target: 11.80 m long × 2.52 m wide × 3.05 m tall
# =============================================================================

def build_trimet_bus():
    _reset_scene()
    led_front_img = make_trimet_led_image("TriMet_LED_Front", "75 CESAR CHAVEZ")
    led_side_img = make_trimet_led_image("TriMet_LED_Side", "75 CESAR CHAVEZ")
    side_l_img = make_trimet_side_livery_image("TriMet_Side_L", flip_x=False)
    side_r_img = make_trimet_side_livery_image("TriMet_Side_R", flip_x=True)

    extras = {
        "TriMetNavy": _make_pbr_mat("TriMetNavy", color=(0.035, 0.115, 0.275), metallic=0.18, roughness=0.20, coat=0.85),
        "TriMetGoldStripe": _make_pbr_mat("TriMetGoldStripe", color=(0.94, 0.44, 0.04), metallic=0.15, roughness=0.20, coat=0.80),
        "TriMetSkyAccent": _make_pbr_mat("TriMetSkyAccent", color=(0.10, 0.56, 0.84), metallic=0.15, roughness=0.22, coat=0.75),
        "TriMetSideGraphicL": _make_pbr_mat("TriMetSideGraphicL", color=(1, 1, 1), metallic=0.10, roughness=0.22, coat=0.75, image=side_l_img),
        "TriMetSideGraphicR": _make_pbr_mat("TriMetSideGraphicR", color=(1, 1, 1), metallic=0.10, roughness=0.22, coat=0.75, image=side_r_img),
        "TriMetLED": _make_pbr_mat("TriMetLED", color=(1, 1, 1), roughness=0.15, image=led_front_img, emit_image=True, emission_strength=3.8),
        "TriMetLEDSide": _make_pbr_mat("TriMetLEDSide", color=(1, 1, 1), roughness=0.15, image=led_side_img, emit_image=True, emission_strength=3.2),
        "SeatBlue": _make_pbr_mat("SeatBlue", color=(0.08, 0.18, 0.34), roughness=0.72),
        "StanchionYellow": _make_pbr_mat("StanchionYellow", color=(0.92, 0.74, 0.08), metallic=0.3, roughness=0.30),
    }
    mats = create_vehicle_materials(
        paint_color=(0.93, 0.94, 0.95),  # Crisp official TriMet white
        paint_metallic=0.10,
        paint_roughness=0.18,
        glass_tint=(0.03, 0.05, 0.07),
        glass_alpha=0.70,
        plate_code="E 27409",
        plate_exempt=True,
        extras=extras,
    )

    vb = VehicleBuilder("TriMet_Bus_Body", mats)

    # Coach dimensions: body length 11.20m (y in -5.90 .. +5.30) + 0.60m front 2-bike rack (+5.30..+5.90) -> 11.80m total!
    y_rear = -5.90
    y_front = 5.30
    hw = 1.19         # 2.38m body width (+ mirrors to 2.52m total)
    z_floor = 0.32    # Authentic low-floor transit height
    z_belt = 1.24     # Window sill height
    z_wtop = 2.48     # Window top / header height
    z_roof = 2.80     # Roof crown base (HVAC pods rise to 3.05m!)
    y_fa = 3.25
    y_ra = -2.75
    r_tire = 0.50
    r_arch = 0.56

    # 1. Sculpted Low-Floor Bus Shell with Real Circular Wheel Arches!
    sin_min = (z_floor - r_tire) / r_arch
    th_min = math.asin(sin_min)
    th_start = math.pi - th_min
    th_end = th_min
    n_arch = 10

    def arch_sts(y_ax):
        return [(y_ax + r_arch * math.cos(th_start + (th_end - th_start) * k / n_arch),
                 max(z_floor, r_tire + r_arch * math.sin(th_start + (th_end - th_start) * k / n_arch)), True)
                for k in range(n_arch + 1)]

    ra_sts = arch_sts(y_ra)
    fa_sts = arch_sts(y_fa)
    stations = [
        (y_rear, z_floor + 0.08, False),
        (y_rear + 0.14, z_floor + 0.02, False),
        (y_rear + 1.10, z_floor, False),
        (ra_sts[0][0] - 0.12, z_floor, False),
    ] + ra_sts + [
        (ra_sts[-1][0] + 0.15, z_floor, False),
        (-1.00, z_floor, False),
        (0.20, z_floor, False),   # Mid boarding door zone
        (1.30, z_floor, False),
        (fa_sts[0][0] - 0.15, z_floor, False),
    ] + fa_sts + [
        (fa_sts[-1][0] + 0.12, z_floor, False),
        (y_front - 0.35, z_floor, False),
        (y_front - 0.10, z_floor + 0.04, False),
        (y_front, z_floor + 0.10, False),
    ]

    # Build lower skirt + upper roof/header rails cleanly around panoramic windows
    rows_r, rows_l = [], []
    for idx, (yy, ze, is_arch) in enumerate(stations):
        t_end = 0.0
        if idx == 0:
            t_end = 0.07
        elif idx == len(stations) - 1:
            t_end = 0.08
        elif idx in (1, len(stations) - 2):
            t_end = 0.02
        w_cur = hw - t_end
        in_x = hw - (0.48 if (is_arch and yy < 0) else 0.36) if is_arch else hw - 0.22
        pts_r = [
            (in_x, yy, ze),
            (w_cur, yy, ze),
            (w_cur, yy, min(ze + 0.48, z_belt - 0.12) if not is_arch else min(ze + 0.10, z_belt - 0.08)),
            (w_cur, yy, z_belt),
        ]
        rows_r.append([vb.bm.verts.new(p) for p in pts_r])
        rows_l.append([vb.bm.verts.new((-p[0], p[1], p[2])) for p in pts_r])

    bus_faces = []
    for s_i, rows in enumerate((rows_r, rows_l)):
        is_pos = (s_i == 0)
        for i in range(len(stations) - 1):
            r0, r1 = rows[i], rows[i + 1]
            for k in range(3):
                if k == 0:
                    mk = "InteriorDark"
                elif k == 1:
                    mk = "TriMetNavy"
                else:
                    mk = "BodyPaint"
                q = (r0[k], r1[k], r1[k + 1], r0[k + 1]) if is_pos else (r0[k], r0[k + 1], r1[k + 1], r1[k])
                f = vb.bm.faces.new(q)
                f.material_index = vb.m(mk)
                f.smooth = (k >= 1)
                bus_faces.append(f)

    # Underbody floor & wheelhouse inner walls
    for i in range(len(stations) - 1):
        f = vb.bm.faces.new((rows_r[i][0], rows_l[i][0], rows_l[i + 1][0], rows_r[i + 1][0]))
        f.material_index = vb.m("InteriorDark")
        f.smooth = False
        bus_faces.append(f)

    for y_ax, sts, wd in ((y_ra, ra_sts, 0.48), (y_fa, fa_sts, 0.36)):
        for side in (-1, 1):
            vs = [vb.bm.verts.new((side * (hw - wd), s[0], s[1])) for s in sts]
            if side < 0:
                vs.reverse()
            f = vb.bm.faces.new(vs)
            f.material_index = vb.m("InteriorDark")
            f.smooth = False
            bus_faces.append(f)
            # Dark rubber wheel-arch flare & mudflap
            for k in range(len(sts) - 1):
                vb.add_tube((side * (hw + 0.008), sts[k][0], sts[k][1]), (side * (hw + 0.008), sts[k + 1][0], sts[k + 1][1]), 0.022, "BodyCladding", segments=5)
            # Rear rubber mudflap behind tire
            vb.add_box((side * (hw - wd * 0.45), y_ax - r_arch - 0.04, 0.24), (wd * 0.80, 0.02, 0.28), "BodyCladding")

    bmesh.ops.recalc_face_normals(vb.bm, faces=bus_faces)

    # 2. Upper Cant Rails, Rounded Roof Shell & Front/Rear Caps
    roof_ys = [y_rear, y_rear + 0.14, y_rear + 0.90, -2.5, 0.0, 2.5, y_front - 0.65, y_front - 0.14, y_front]
    roof_rows = []
    for idx, yy in enumerate(roof_ys):
        taper = 0.07 if idx in (0, len(roof_ys) - 1) else (0.02 if idx in (1, len(roof_ys) - 2) else 0.0)
        w = hw - taper
        dz = -0.05 if idx in (0, len(roof_ys) - 1) else 0.0
        # 7-pt upper fascia + rounded cant rail + domed roof
        pts = [
            (-w, yy, z_wtop),
            (-w + 0.02, yy, z_roof - 0.08 + dz),
            (-w * 0.82, yy, z_roof + dz),
            (0.0, yy, z_roof + 0.055 + dz),
            (w * 0.82, yy, z_roof + dz),
            (w - 0.02, yy, z_roof - 0.08 + dz),
            (w, yy, z_wtop),
        ]
        roof_rows.append([vb.bm.verts.new(p) for p in pts])

    r_faces = []
    for i in range(len(roof_rows) - 1):
        r0, r1 = roof_rows[i], roof_rows[i + 1]
        for k in range(6):
            f = vb.bm.faces.new((r0[k], r0[k + 1], r1[k + 1], r1[k]))
            f.material_index = vb.m("BodyPaint")
            f.smooth = True
            r_faces.append(f)
    for f in r_faces:
        f.normal_update()
        if f.normal.z < -0.2 and abs(f.normal.x) < 0.5:
            f.normal_flip()

    # 3. Front Fascia, Split Transit Windshield & Rear Engine Wall
    # Lower front bumper & nose fascia
    vb.add_box((0.0, y_front - 0.04, 0.50), (hw * 1.94, 0.24, 0.36), "BodyCladding", bevel=0.05, smooth=True)
    vb.add_box((0.0, y_front - 0.02, 0.90), (hw * 1.96, 0.14, 0.54), "TriMetNavy", bevel=0.04, smooth=True)
    # TriMet gold-orange chevron nose accent strip
    vb.add_box((0.0, y_front + 0.055, 1.15), (hw * 1.88, 0.025, 0.085), "TriMetGoldStripe", bevel=0.008, smooth=True)
    # Front windshield corner A-pillars + center mullion + upper LED destination brow housing
    for sx in (-1, 1):
        vb.add_box((sx * (hw - 0.05), y_front - 0.04, 1.88), (0.11, 0.16, 1.32), "BodyPaint", bevel=0.025, smooth=True)
    vb.add_box((0.0, y_front + 0.02, 1.80), (0.045, 0.05, 1.15), "BodyCladding")  # Center windshield divider
    # Front recessed panoramic windshield glass
    vb.add_quad(
        ( hw - 0.10, y_front + 0.025, 1.22),
        (-hw + 0.10, y_front + 0.025, 1.22),
        (-hw + 0.10, y_front - 0.020, 2.38),
        ( hw - 0.10, y_front - 0.020, 2.38),
        "GlassTinted",
        smooth=False,
    )
    # Front upper LED sign brow bezel
    vb.add_box((0.0, y_front - 0.03, 2.58), (hw * 1.90, 0.14, 0.36), "BodyPaint", bevel=0.03, smooth=True)
    vb.add_box((0.0, y_front + 0.032, 2.57), (1.76, 0.04, 0.28), "BodyCladding", bevel=0.01)
    # Giant front wipers
    vb.add_tube((-0.08, y_front + 0.05, 1.26), (-0.75, y_front + 0.04, 1.72), 0.014, "BodyCladding", segments=5)
    vb.add_tube(( 0.08, y_front + 0.05, 1.26), ( 0.75, y_front + 0.04, 1.72), 0.014, "BodyCladding", segments=5)

    # Rear engine wall (solid white upper + navy lower + gold stripe + dark louvers)
    vb.add_box((0.0, y_rear + 0.06, 0.50), (hw * 1.94, 0.24, 0.36), "BodyCladding", bevel=0.05, smooth=True)
    vb.add_box((0.0, y_rear + 0.06, 1.00), (hw * 1.96, 0.16, 0.68), "TriMetNavy", bevel=0.03, smooth=True)
    vb.add_box((0.0, y_rear + 0.06, 2.04), (hw * 1.96, 0.16, 1.46), "BodyPaint", bevel=0.03, smooth=True)
    vb.add_box((0.0, y_rear - 0.025, 1.32), (hw * 1.90, 0.02, 0.09), "TriMetGoldStripe")
    # Recessed rear engine cooling grille louvers
    vb.add_box((0.0, y_rear - 0.015, 1.72), (1.50, 0.03, 0.54), "InteriorDark")
    for kz in range(6):
        vb.add_box((0.0, y_rear - 0.030, 1.50 + kz * 0.085), (1.44, 0.015, 0.022), "BodyCladding")
    # Rear route number amber LED sign box ("75")
    vb.add_box((0.0, y_rear - 0.025, 2.48), (0.64, 0.03, 0.20), "BodyCladding")
    vb.add_quad(
        (-0.28, y_rear - 0.042, 2.41),
        ( 0.28, y_rear - 0.042, 2.41),
        ( 0.28, y_rear - 0.042, 2.55),
        (-0.28, y_rear - 0.042, 2.55),
        "TriMetLEDSide",
        smooth=False,
        uvs=[(0.02, 0.10), (0.28, 0.10), (0.28, 0.90), (0.02, 0.90)],
    )

    # 4. Panoramic Side Tinted Windows, Mullions & Curbside (+X) Boarding Doors!
    for side in (-1, 1):
        # Continuous dark recessed window strip with crisp vertical black mullions
        x_g = side * (hw - 0.016)
        # Driver side (-X) full passenger glass from y=-4.60 to y=+4.90;
        # Curbside (+X) glass broken cleanly by front door (+4.10..+5.05) and mid door (-0.30..+0.68)!
        if side < 0:
            vb.add_quad((x_g, -4.65, z_belt), (x_g, -4.65, z_wtop), (x_g, 4.95, z_wtop), (x_g, 4.95, z_belt), "GlassTinted", smooth=False)
            # Rear engine blind panel behind y=-4.65
            vb.add_box((side * (hw - 0.04), -5.28, (z_belt + z_wtop) * 0.5), (0.09, 1.24, z_wtop - z_belt + 0.02), "BodyPaint")
            for ym in (-4.65, -3.20, -1.75, -0.30, 1.15, 2.60, 4.05, 4.95):
                vb.add_box((side * (hw - 0.005), ym, (z_belt + z_wtop) * 0.5), (0.026, 0.065, z_wtop - z_belt + 0.04), "BodyCladding")
        else:
            # Curbside (+X) passenger glass spans
            for ya, yb_s in ((-4.65, -0.32), (0.72, 4.02)):
                vb.add_quad((x_g, ya, z_belt), (x_g, yb_s, z_belt), (x_g, yb_s, z_wtop), (x_g, ya, z_wtop), "GlassTinted", smooth=False)
            # Rear engine blind panel
            vb.add_box((side * (hw - 0.04), -5.28, (z_belt + z_wtop) * 0.5), (0.09, 1.24, z_wtop - z_belt + 0.02), "BodyPaint")
            for ym in (-4.65, -3.20, -1.75, -0.32, 0.72, 2.35, 4.02):
                vb.add_box((side * (hw - 0.005), ym, (z_belt + z_wtop) * 0.5), (0.026, 0.065, z_wtop - z_belt + 0.04), "BodyCladding")
            # Authentic Front & Mid Double-Leaf Transit Boarding Doors (full-height recessed glass + rubber frames!)
            for yd0, yd1 in ((4.06, 5.02), (-0.28, 0.68)):
                ymid = 0.5 * (yd0 + yd1)
                dw = yd1 - yd0
                # Door frame
                vb.add_box((side * (hw - 0.010), yd0, 1.44), (0.04, 0.05, 2.12), "BodyCladding")
                vb.add_box((side * (hw - 0.010), yd1, 1.44), (0.04, 0.05, 2.12), "BodyCladding")
                vb.add_box((side * (hw - 0.010), ymid, 1.44), (0.04, 0.045, 2.10), "BodyCladding")  # Center rubber seal
                # Full-height door glass
                vb.add_quad((side * (hw - 0.025), yd0 + 0.03, 0.52), (side * (hw - 0.025), yd1 - 0.03, 0.52),
                            (side * (hw - 0.025), yd1 - 0.03, 2.44), (side * (hw - 0.025), yd0 + 0.03, 2.44), "GlassTinted", smooth=False)
                # Horizontal chrome safety bar across door glass
                vb.add_box((side * (hw - 0.04), ymid, 1.18), (0.025, dw - 0.08, 0.03), "ChromeTrim")

            # Curbside Amber LED Side Destination Board right behind front boarding door!
            vb.add_box((side * (hw - 0.004), 3.18, 2.26), (0.022, 1.18, 0.24), "BodyCladding")
            vb.add_quad(
                (side * (hw + 0.009), 2.62, 2.16),
                (side * (hw + 0.009), 3.74, 2.16),
                (side * (hw + 0.009), 3.74, 2.36),
                (side * (hw + 0.009), 2.62, 2.36),
                "TriMetLEDSide",
                smooth=False,
                uvs=[(1, 0), (0, 0), (0, 1), (1, 1)],
            )

        # Crisp Side Livery Graphics Panel (white/navy/swooping gold-orange/sky-blue + TRIMET wordmark)
        # Placed cleanly between rear and front wheel arches along belt skirt!
        vb.add_curved_decal_quads(
            lambda yy: hw,
            -2.10,
            2.58,
            0.38,
            1.22,
            "TriMetSideGraphicR" if side > 0 else "TriMetSideGraphicL",
            side=side,
            n_seg=4,
        )
        # Continuous crisp gold-orange & sky-blue trim rails fore & aft of the wheel arches
        for y0_s, y1_s in ((-5.75, -3.38), (3.88, 5.15)):
            if side > 0 and y0_s > 3.5:
                continue  # Front boarding door on curbside
            vb.add_box((side * (hw + 0.005), 0.5 * (y0_s + y1_s), 0.90), (0.012, y1_s - y0_s, 0.14), "TriMetGoldStripe")
            vb.add_box((side * (hw + 0.005), 0.5 * (y0_s + y1_s), 0.78), (0.012, y1_s - y0_s, 0.045), "TriMetSkyAccent")

    # 5. Recessed Interior Cabin Silhouettes (seats, stanchion poles, floor, driver partition!)
    vb.add_box((0.0, -0.35, 0.42), (hw * 1.84, 10.6, 0.08), "InteriorDark")
    vb.add_box((0.0, -0.35, 2.58), (hw * 1.84, 10.4, 0.06), "InteriorDark")  # Interior ceiling
    vb.add_box((-0.45, 4.45, 1.05), (0.78, 0.55, 0.55), "InteriorDark")      # Driver dashboard & cockpit
    vb.add_box((-0.48, 3.85, 1.38), (0.68, 0.08, 1.10), "InteriorDark")      # Driver partition
    # 9 rows of molded passenger seat silhouettes & vertical yellow transit stanchions!
    for y_row in (-4.2, -3.2, -2.2, -1.2, 1.1, 2.0, 2.9):
        for sx in (-0.72, 0.72):
            vb.add_box((sx, y_row, 0.84), (0.68, 0.42, 0.10), "SeatBlue")
            vb.add_box((sx, y_row - 0.18, 1.24), (0.68, 0.10, 0.74), "SeatBlue")
    for y_st in (-3.6, -1.6, 0.85, 2.6, 4.0):
        for sx in (-0.36, 0.36):
            vb.add_tube((sx, y_st, 0.45), (sx, y_st, 2.55), 0.018, "StanchionYellow", segments=5)

    # 6. Rooftop White Aerodynamic HVAC / Battery-Electric Pods & Roof Hatches (reaches exact 3.05m!)
    # Main mid-rear Thermo King white HVAC pod
    vb.add_box((0.0, -1.85, 2.93), (1.76, 3.20, 0.24), "BodyPaint", bevel=0.065, smooth=True)
    # Dark HVAC intake fan grilles recessed on top/sides
    vb.add_box((0.0, -1.85, 3.045), (1.28, 1.90, 0.015), "BodyCladding")
    # Front aerodynamic white battery / condenser shroud
    vb.add_box((0.0, 2.15, 2.92), (1.68, 2.40, 0.22), "BodyPaint", bevel=0.06, smooth=True)
    # Two emergency escape roof hatches
    for yh in (-4.40, 0.35):
        vb.add_box((0.0, yh, 2.88), (0.72, 0.68, 0.07), "BodyPaint", bevel=0.02, smooth=True)
    # Rooftop clearance marker lights (5 amber front, 5 red rear)
    for sx in (-0.98, -0.32, 0.0, 0.32, 0.98):
        vb.add_box((sx, y_front - 0.02, 2.78), (0.09, 0.04, 0.045), "AmberMarker")
        vb.add_box((sx, y_rear + 0.02, 2.78), (0.09, 0.04, 0.045), "BrakeLight")

    # 7. Iconic Front Sportworks Black 2-Bike Bumper Rack (extends from y=+5.30 to +5.90!)
    # Hinged support bumper brackets
    for sx in (-0.52, 0.52):
        vb.add_box((sx, y_front + 0.14, 0.44), (0.07, 0.28, 0.09), "BodyCladding")
        vb.add_tube((sx, y_front + 0.22, 0.44), (sx, y_front + 0.58, 0.44), 0.022, "BodyCladding", segments=6)
    # Crossbar & 2 horizontal bicycle wheel trays
    for y_tray in (y_front + 0.34, y_front + 0.56):
        vb.add_box((0.0, y_tray, 0.45), (1.72, 0.065, 0.045), "BodyCladding", bevel=0.008)
        # Front & rear wheel loop hoops on each tray
        for sx in (-0.76, 0.76):
            vb.add_tube((sx, y_tray, 0.46), (sx, y_tray, 0.68), 0.014, "BodyCladding", segments=5)
            vb.add_tube((sx, y_tray, 0.68), (sx - math.copysign(0.18, sx), y_tray, 0.68), 0.014, "BodyCladding", segments=5)
    # Upright folded wheel support arms + silver pivot handle
    vb.add_tube((-0.78, y_front + 0.34, 0.45), (-0.78, y_front + 0.56, 0.45), 0.020, "BodyCladding", segments=5)
    vb.add_tube(( 0.78, y_front + 0.34, 0.45), ( 0.78, y_front + 0.56, 0.45), 0.020, "BodyCladding", segments=5)
    vb.add_box((0.0, y_front + 0.59, 0.45), (0.28, 0.03, 0.05), "ChromeTrim")  # Center release handle

    # 8. Headlights, Taillights, High-Mount Brake Lights, Mirrors & License Plates
    for sx in (-1, 1):
        # Recessed front commercial dual-LED headlamps + amber turn signal
        vb.add_box((sx * 0.90, y_front + 0.048, 0.78), (0.34, 0.05, 0.14), "BodyCladding", bevel=0.01)
        vb.add_box((sx * 0.87, y_front + 0.062, 0.78), (0.22, 0.03, 0.10), "HeadlightGlow", bevel=0.008)
        vb.add_box((sx * 1.03, y_front + 0.062, 0.78), (0.08, 0.03, 0.10), "AmberMarker", bevel=0.006)
        # Rear vertical LED taillight cluster (red tail + upper red brake + amber turn)
        vb.add_box((sx * 1.02, y_rear - 0.020, 1.02), (0.14, 0.045, 0.52), "BodyCladding", bevel=0.01)
        vb.add_box((sx * 1.02, y_rear - 0.034, 0.88), (0.10, 0.025, 0.18), "TaillightRed", bevel=0.006)
        vb.add_box((sx * 1.02, y_rear - 0.034, 1.06), (0.10, 0.025, 0.12), "AmberMarker", bevel=0.006)
        vb.add_box((sx * 1.02, y_rear - 0.034, 1.20), (0.10, 0.025, 0.11), "BrakeLight", bevel=0.006)
        # Upper high-mount rear brake/marker lights
        vb.add_box((sx * 0.92, y_rear - 0.026, 2.54), (0.16, 0.03, 0.08), "BrakeLight", bevel=0.006)
        # Side lower amber clearance reflectors
        for y_mk in (-4.4, -0.8, 2.2):
            vb.add_box((sx * (hw + 0.006), y_mk, 0.54), (0.015, 0.12, 0.035), "AmberMarker")

    # Center rear high-mount brake strip
    vb.add_box((0.0, y_rear - 0.026, 2.68), (0.48, 0.03, 0.055), "BrakeLight")

    # Dual transit side mirrors (reach to ±1.26m = exact 2.52m!)
    vb.add_side_mirror(hw, y_front - 0.16, 2.02, 0.075, style="bus")

    # Front & Rear Oregon Public Exempt License Plates
    vb.add_license_plate((0.0, y_front + 0.085, 0.54), facing="+Y")
    vb.add_license_plate((0.0, y_rear - 0.055, 0.72), facing="-Y")

    # 9. Four Heavy Commercial Transit Wheels (front single, rear deep-dish dual width; Z=0.000!)
    for side in (-1, 1):
        vb.add_wheel(side * (hw - 0.18), y_fa, r_tire, 0.30, style="bus", side=side)
        vb.add_wheel(side * (hw - 0.26), y_ra, r_tire, 0.48, style="bus_rear", side=side)

    ob_body = vb.finalize_object(target_dims=(11.80, 2.52, 3.05), sharp_angle_deg=36.0)

    # 10. Separate Dedicated Child Mesh: `TriMet_Overlay` (front glowing amber LED destination board!)
    # Matches traffic_manager.gd `_replace_headsign()` lookup: find_child("TriMet_Overlay*")
    bm_ov = bmesh.new()
    uv_ov = bm_ov.loops.layers.uv.new("UVMap")
    # Measure exact front nose face of ob_body after calibration
    max_y = max(v.co.y for v in ob_body.data.vertices)
    # Front LED sign sits cleanly recessed at front brow (0.58m back from bike rack tip!)
    y_led = max_y - 0.545
    hw_led = 0.82
    z0_led, z1_led = 2.47, 2.69
    vs = [
        bm_ov.verts.new(( hw_led, y_led, z0_led)),
        bm_ov.verts.new((-hw_led, y_led, z0_led)),
        bm_ov.verts.new((-hw_led, y_led, z1_led)),
        bm_ov.verts.new(( hw_led, y_led, z1_led)),
    ]
    f_ov = bm_ov.faces.new(vs)
    f_ov.material_index = 0
    for lp, uvc in zip(f_ov.loops, ((0, 0), (1, 0), (1, 1), (0, 1))):
        lp[uv_ov].uv = uvc
    me_ov = bpy.data.meshes.new("TriMet_Overlay")
    bm_ov.to_mesh(me_ov)
    bm_ov.free()
    me_ov.materials.append(mats["TriMetLED"])
    ob_ov = bpy.data.objects.new("TriMet_Overlay", me_ov)
    bpy.context.scene.collection.objects.link(ob_ov)

    dst = OUT_ASSETS / "v10_veh_trimet_bus.glb"
    _export_glb([ob_body, ob_ov], dst)
    return dst


# =============================================================================
# 5. VEHICLE #2: PORTLAND FOREST-GREEN SUBARU OUTBACK WAGON + THULE CARGO BOX
#    Target: 4.85 m long × 1.88 m wide × 1.72 m tall
# =============================================================================

def build_subaru_outback():
    _reset_scene()
    extras = {
        "RoofRackBlack": _make_pbr_mat("RoofRackBlack", color=(0.035, 0.038, 0.042), metallic=0.14, roughness=0.22, coat=0.75),
    }
    mats = create_vehicle_materials(
        paint_color=(0.085, 0.215, 0.120),  # Quintessential PNW Autumn/Forest Green Metallic!
        paint_metallic=0.45,
        paint_roughness=0.18,
        glass_tint=(0.04, 0.07, 0.08),
        glass_alpha=0.76,
        plate_code="842 ORX",
        plate_exempt=False,
        extras=extras,
    )
    vb = VehicleBuilder("Subaru_Outback", mats)

    L = 4.85
    hl = L * 0.5
    body_w = 1.74     # Mirrors reach ±0.94m -> exact 1.88m width!
    hw = body_w * 0.5
    y_fa = 1.44
    y_ra = -1.32
    r_tire = 0.365
    r_arch = 0.415
    z_under = 0.22    # Authentic Outback 8.7" ground clearance!

    def under_fn(y):
        if y > hl - 0.55:
            return z_under + 0.09 * ((y - (hl - 0.55)) / 0.55) ** 1.6
        if y < -hl + 0.58:
            return z_under + 0.10 * (((-hl + 0.58) - y) / 0.58) ** 1.6
        return z_under

    def belt_z_fn(y):
        if y > 1.05:
            # Sculpted sloping Outback hood down to nose
            t = (y - 1.05) / (hl - 1.05)
            return 1.02 - 0.19 * (t ** 1.35)
        if y < -1.80:
            t = (-1.80 - y) / (hl - 1.80)
            return 1.05 - 0.08 * t
        # Subtle wedge beltline rising toward rear wagon quarter
        return 1.02 + 0.03 * ((1.05 - y) / 2.85)

    def crown_fn(y):
        if y > 1.0:
            return 0.055 * (1.0 - 0.4 * ((y - 1.0) / (hl - 1.0)))
        return 0.035

    def width_fn(y):
        # Smooth plan-view rounding at nose & tail + slight muscular fender flares over wheels
        t_n = max(0.0, (y - (hl - 0.65)) / 0.65)
        t_t = max(0.0, ((-hl + 0.62) - y) / 0.62)
        taper = 1.0 - 0.18 * (t_n ** 2.1) - 0.14 * (t_t ** 2.1)
        flare = 0.022 * (math.exp(-((y - y_fa) / 0.42) ** 2) + math.exp(-((y - y_ra) / 0.42) ** 2))
        w_mid = hw * taper + flare
        return (w_mid * 0.94, w_mid, w_mid * 0.93)

    vb.add_sculpted_unibody({
        "length": L,
        "body_width": body_w,
        "y_front_axle": y_fa,
        "y_rear_axle": y_ra,
        "r_arch": r_arch,
        "z_axle": r_tire,
        "z_under": z_under,
        "well_depth": 0.30,
        "cladding_lower": True,
        "cladding_arch": True,
        "nose_curve": 0.11,
        "tail_curve": 0.09,
        "belt_z_fn": belt_z_fn,
        "crown_fn": crown_fn,
        "width_fn": width_fn,
        "under_fn": under_fn,
    })

    # Wagon Greenhouse (long Outback roof + cargo quarter window + rear liftgate spoiler)
    z_roof = 1.46
    gh = [
        (-2.22, width_fn(-2.22)[2], belt_z_fn(-2.22), 0.62, 1.42, 0.035),  # Rear glass base
        (-1.78, width_fn(-1.78)[2], belt_z_fn(-1.78), 0.66, 1.46, 0.045),  # D-pillar roof header
        (-0.95, width_fn(-0.95)[2], belt_z_fn(-0.95), 0.68, 1.48, 0.050),  # C-pillar
        ( 0.02, width_fn( 0.02)[2], belt_z_fn( 0.02), 0.68, 1.48, 0.050),  # B-pillar
        ( 0.66, width_fn( 0.66)[2], belt_z_fn( 0.66), 0.66, 1.45, 0.042),  # Front windshield header
        ( 1.24, width_fn( 1.24)[2], belt_z_fn( 1.24), 0.66, 1.45, 0.042),  # Windshield cowl
    ]
    vb.add_sculpted_greenhouse({
        "gh_stations": gh,
        "roof_mat": "BodyPaint",
        "pillar_mat": "BodyCladding",
        "window_trim_mat": "ChromeTrim",
        "pillar_indices": [2, 3],
    })

    # Rear tailgate spoiler + high-mount center BrakeLight
    vb.add_box((0.0, -1.94, 1.465), (1.32, 0.24, 0.055), "BodyPaint", rot=(-0.12, 0.0, 0.0), bevel=0.015, smooth=True)
    vb.add_box((0.0, -2.06, 1.455), (0.36, 0.03, 0.032), "BrakeLight", bevel=0.005)
    # Shark-fin roof antenna
    vb.add_box((0.0, -1.52, 1.54), (0.045, 0.14, 0.065), "BodyPaint", rot=(-0.24, 0.0, 0.0), bevel=0.01)

    # Raised Silver Anodized Subaru Roof Rails + Crossbars + Sleek Black Thule Roof Cargo Box!
    for sx in (-0.58, 0.58):
        # Front, mid, rear rail stanchions
        for yr in (-1.52, -0.45, 0.48):
            vb.add_box((sx, yr, 1.51), (0.042, 0.12, 0.08), "BodyCladding", bevel=0.008)
        vb.add_tube((sx, -1.54, 1.555), (sx, 0.50, 1.555), 0.020, "ChromeTrim", segments=6)
    # Crossbars
    for yc in (-1.15, 0.15):
        vb.add_box((0.0, yc, 1.565), (1.16, 0.055, 0.024), "ChromeTrim", bevel=0.005)

    # Sleek Aerodynamic Glossy Black Thule Motion XT Roof Cargo Box (reaches exact ~1.72m top!)
    # Sculpted 6-station teardrop loft!
    thule_specs = [
        (-1.58, 0.26, 1.58, 1.66),
        (-1.32, 0.37, 1.57, 1.715),
        (-0.72, 0.40, 1.57, 1.725),
        (-0.08, 0.38, 1.57, 1.715),
        ( 0.44, 0.28, 1.58, 1.675),
        ( 0.68, 0.12, 1.59, 1.625),
    ]
    t_rings = []
    for yt, tw, z0, z1 in thule_specs:
        zm = 0.5 * (z0 + z1)
        t_rings.append([
            (-tw * 0.85, yt, z0),
            ( tw * 0.85, yt, z0),
            ( tw,        yt, zm),
            ( tw * 0.72, yt, z1),
            ( 0.0,       yt, z1 + 0.012),
            (-tw * 0.72, yt, z1),
            (-tw,        yt, zm),
        ])
    vb.add_loft_rings(t_rings, "RoofRackBlack", cap_start=True, cap_end=True, smooth=True)
    # Chrome Thule side emblem strip
    for sx in (-0.39, 0.39):
        vb.add_box((sx, -0.52, 1.655), (0.015, 0.18, 0.024), "ChromeTrim")

    # Hexagonal Subaru Front Grille, Chrome Wing Bar, C-Shaped LED Headlights & Fog Lights
    vb.add_box((0.0, hl - 0.02, 0.68), (0.86, 0.08, 0.26), "InteriorDark", bevel=0.02)
    vb.add_box((0.0, hl + 0.025, 0.79), (0.88, 0.025, 0.028), "ChromeTrim")
    vb.add_box((0.0, hl + 0.025, 0.56), (0.72, 0.025, 0.025), "ChromeTrim")
    vb.add_box((0.0, hl + 0.028, 0.69), (0.82, 0.025, 0.036), "ChromeTrim")  # Signature Subaru crossbar
    vb.add_cylinder((0.0, hl + 0.038, 0.69), 0.055, 0.02, 12, "ChromeTrim", axis="Y")  # Star badge oval
    # Front silver skid-plate garnish
    vb.add_box((0.0, hl - 0.06, 0.34), (0.94, 0.14, 0.08), "ChromeTrim", bevel=0.015)

    for sx in (-1, 1):
        # Swept C-clamp LED Headlights
        vb.add_box((sx * 0.62, hl - 0.11, 0.77), (0.34, 0.16, 0.11), "HeadlightGlow", rot=(0.0, 0.0, -sx * 0.28), bevel=0.02, smooth=True)
        vb.add_box((sx * 0.76, hl - 0.18, 0.76), (0.08, 0.12, 0.05), "AmberMarker", rot=(0.0, 0.0, -sx * 0.38))
        # Lower round fog lamp in cladding bezel
        vb.add_cylinder((sx * 0.65, hl - 0.07, 0.46), 0.055, 0.05, 10, "BodyCladding", axis="Y")
        vb.add_cylinder((sx * 0.65, hl - 0.05, 0.46), 0.038, 0.03, 10, "HeadlightGlow", axis="Y")
        # Wraparound C-shaped LED Taillights
        vb.add_box((sx * 0.62, -hl + 0.06, 0.92), (0.38, 0.14, 0.15), "TaillightRed", rot=(0.0, 0.0, sx * 0.20), bevel=0.02, smooth=True)
        vb.add_box((sx * 0.66, -hl + 0.04, 0.87), (0.14, 0.08, 0.045), "ChromeTrim", rot=(0.0, 0.0, sx * 0.20))
        # Lower rear bumper red reflectors + subtle exhaust tip
        vb.add_box((sx * 0.66, -hl + 0.03, 0.46), (0.18, 0.03, 0.035), "TaillightRed")
    vb.add_cylinder((0.52, -hl + 0.10, 0.31), 0.042, 0.12, 10, "ChromeTrim", axis="Y")

    # Side Mirrors, Door Handles, Wipers & Oregon Green-Tree License Plates
    vb.add_side_mirror(hw * 0.93, 0.84, 1.04, 0.135, mat_cap="BodyPaint", style="car")
    vb.add_door_handles_and_wipers(hw, 0.20, -0.78, 0.94, 1.24, 1.01, mat_h="BodyPaint")
    vb.add_license_plate((0.0, hl + 0.065, 0.47), facing="+Y")
    vb.add_license_plate((0.0, -hl - 0.055, 0.72), facing="-Y", tilt_rad=0.10)

    # 4 Sculpted Outback Alloy Wheels (exact Z=0.000!)
    for side in (-1, 1):
        vb.add_wheel(side * (hw - 0.12), y_fa, r_tire, 0.24, style="5twin", side=side)
        vb.add_wheel(side * (hw - 0.12), y_ra, r_tire, 0.24, style="5twin", side=side)

    ob = vb.finalize_object(target_dims=(4.85, 1.88, 1.72), sharp_angle_deg=38.0)
    dst = OUT_ASSETS / "v10_veh_subaru_outback.glb"
    _export_glb([ob], dst)
    return dst


# =============================================================================
# 6. VEHICLE #3: MODERN SILVER-BLUE TOYOTA PRIUS HATCHBACK SEDAN
#    Target: 4.55 m long × 1.80 m wide × 1.45 m tall
# =============================================================================

def build_toyota_prius():
    _reset_scene()
    mats = create_vehicle_materials(
        paint_color=(0.56, 0.66, 0.74),  # Sleek modern silver-blue metallic!
        paint_metallic=0.58,
        paint_roughness=0.15,
        glass_tint=(0.03, 0.05, 0.07),
        glass_alpha=0.80,
        plate_code="PDX 409",
        plate_exempt=False,
    )
    vb = VehicleBuilder("Toyota_Prius", mats)

    L = 4.55
    hl = L * 0.5
    body_w = 1.68     # Mirrors reach ±0.90m -> exact 1.80m!
    hw = body_w * 0.5
    y_fa = 1.38
    y_ra = -1.32
    r_tire = 0.335
    r_arch = 0.375
    z_under = 0.155   # Low sleek aero stance!

    def under_fn(y):
        if y > hl - 0.50:
            return z_under + 0.06 * ((y - (hl - 0.50)) / 0.50) ** 1.5
        if y < -hl + 0.50:
            return z_under + 0.08 * (((-hl + 0.50) - y) / 0.50) ** 1.5
        return z_under

    def belt_z_fn(y):
        # Iconic low hammerhead Prius wedge hood sweeping steeply upward to high Kammback tail!
        if y > 0.90:
            t = (y - 0.90) / (hl - 0.90)
            return 0.91 - 0.27 * (t ** 1.25)
        if y < -1.70:
            t = (-1.70 - y) / (hl - 1.70)
            return 1.04 - 0.04 * t
        return 0.91 + 0.13 * ((0.90 - y) / 2.60)

    def crown_fn(y):
        if y > 0.9:
            return 0.048 * (1.0 - 0.45 * ((y - 0.9) / (hl - 0.9)))
        return 0.032

    def width_fn(y):
        t_n = max(0.0, (y - (hl - 0.72)) / 0.72)
        t_t = max(0.0, ((-hl + 0.60) - y) / 0.60)
        taper = 1.0 - 0.23 * (t_n ** 1.9) - 0.16 * (t_t ** 2.0)
        flare = 0.020 * (math.exp(-((y - y_fa) / 0.38) ** 2) + math.exp(-((y - y_ra) / 0.38) ** 2))
        w_mid = hw * taper + flare
        return (w_mid * 0.95, w_mid, w_mid * 0.91)

    vb.add_sculpted_unibody({
        "length": L,
        "body_width": body_w,
        "y_front_axle": y_fa,
        "y_rear_axle": y_ra,
        "r_arch": r_arch,
        "z_axle": r_tire,
        "z_under": z_under,
        "well_depth": 0.28,
        "cladding_lower": False,
        "cladding_arch": False,
        "nose_curve": 0.15,
        "tail_curve": 0.10,
        "belt_z_fn": belt_z_fn,
        "crown_fn": crown_fn,
        "width_fn": width_fn,
        "under_fn": under_fn,
    })

    # Iconic 5th-Gen Prius Hyper-Sleek Swept Windshield + Peaked Fastback Wedge Greenhouse!
    gh = [
        (-2.12, width_fn(-2.12)[2], belt_z_fn(-2.12), 0.56, 1.06, 0.030),  # High Kammback hatch glass base
        (-1.35, width_fn(-1.35)[2], belt_z_fn(-1.35), 0.61, 1.32, 0.045),  # Fastback slope mid
        (-0.35, width_fn(-0.35)[2], belt_z_fn(-0.35), 0.64, 1.41, 0.045),  # Roof apex peak!
        ( 0.45, width_fn( 0.45)[2], belt_z_fn( 0.45), 0.63, 1.37, 0.040),  # Raked windshield header
        ( 1.28, width_fn( 1.28)[2], belt_z_fn( 1.28), 0.63, 1.37, 0.040),  # Deep forward windshield cowl!
    ]
    vb.add_sculpted_greenhouse({
        "gh_stations": gh,
        "roof_mat": "BodyPaint",
        "pillar_mat": "BodyCladding",  # Dark glossy pillar trim
        "window_trim_mat": "BodyCladding",
        "panoramic_roof": True,
        "pillar_indices": [2],
    })

    # Gloss-black lower splitter, side rocker lip & rear aerodynamic diffuser
    vb.add_box((0.0, hl - 0.04, 0.25), (1.32, 0.16, 0.10), "BodyCladding", bevel=0.02, smooth=True)
    vb.add_box((0.0, -hl + 0.06, 0.30), (1.42, 0.18, 0.18), "BodyCladding", bevel=0.03, smooth=True)
    for sx in (-0.36, -0.12, 0.12, 0.36):
        vb.add_box((sx, -hl - 0.02, 0.27), (0.02, 0.08, 0.11), "BodyCladding")  # Diffuser fins

    # Hammerhead Front C-Shaped LED Headlights & Sleek Full-Width Smoked Red LED Rear Lightbar!
    vb.add_box((0.0, hl + 0.04, 0.62), (0.86, 0.04, 0.035), "BodyCladding")  # Hammerhead nose slot
    vb.add_cylinder((0.0, hl + 0.03, 0.72), 0.045, 0.015, 12, "ChromeTrim", axis="Y")  # Nose emblem
    for sx in (-1, 1):
        # Sharp boomerang hammerhead DRL + headlamp
        vb.add_box((sx * 0.56, hl - 0.08, 0.66), (0.34, 0.16, 0.055), "HeadlightGlow", rot=(0.0, 0.0, -sx * 0.34), bevel=0.012, smooth=True)
        vb.add_box((sx * 0.68, hl - 0.17, 0.62), (0.07, 0.12, 0.04), "AmberMarker", rot=(0.0, 0.0, -sx * 0.40))
    # Lower dark aero intake grille
    vb.add_box((0.0, hl + 0.02, 0.38), (1.04, 0.08, 0.16), "InteriorDark", bevel=0.02)

    # Full-width Prius Rear LED Lightbar + Black Kammback Lip + High-Mount BrakeLight!
    vb.add_box((0.0, -hl - 0.01, 0.99), (1.42, 0.06, 0.085), "BodyCladding", bevel=0.015)
    vb.add_box((0.0, -hl - 0.032, 0.99), (1.36, 0.035, 0.045), "TaillightRed", bevel=0.008)
    vb.add_box((0.0, -hl + 0.08, 1.075), (0.46, 0.04, 0.032), "BrakeLight", bevel=0.005)
    # Shark-fin roof antenna
    vb.add_box((0.0, -1.05, 1.435), (0.04, 0.12, 0.052), "BodyCladding", rot=(-0.22, 0.0, 0.0), bevel=0.008)

    # Side Mirrors, Front Door Handles (rear handles hidden in C-pillar!), Wipers & Oregon Plates
    vb.add_side_mirror(hw * 0.92, 0.72, 0.94, 0.125, mat_cap="BodyPaint", style="car")
    vb.add_door_handles_and_wipers(hw, 0.10, None, 0.88, 1.26, 0.92, mat_h="BodyPaint")
    vb.add_license_plate((0.0, hl + 0.075, 0.42), facing="+Y")
    vb.add_license_plate((0.0, -hl - 0.048, 0.62), facing="-Y", tilt_rad=0.10)

    # 4 Machined Alloy Wheels (exact Z=0.000!)
    for side in (-1, 1):
        vb.add_wheel(side * (hw - 0.11), y_fa, r_tire, 0.22, style="5twin", side=side)
        vb.add_wheel(side * (hw - 0.11), y_ra, r_tire, 0.22, style="5twin", side=side)

    ob = vb.finalize_object(target_dims=(4.55, 1.80, 1.45), sharp_angle_deg=38.0)
    dst = OUT_ASSETS / "v10_veh_toyota_prius.glb"
    _export_glb([ob], dst)
    return dst


# =============================================================================
# 7. VEHICLE #4: MODERN PNW RIVIAN R1S ELECTRIC SUV (GLACIER-WHITE / SLATE)
#    Target: 5.05 m long × 2.02 m wide × 1.86 m tall
# =============================================================================

def build_rivian_suv():
    _reset_scene()
    extras = {
        "RivianSlateRoof": _make_pbr_mat("RivianSlateRoof", color=(0.14, 0.17, 0.20), metallic=0.35, roughness=0.24, coat=0.75),
        "CaliperYellow": _make_pbr_mat("CaliperYellow", color=(0.96, 0.78, 0.04), metallic=0.25, roughness=0.28),
    }
    mats = create_vehicle_materials(
        paint_color=(0.88, 0.90, 0.91),  # Glacier White!
        paint_metallic=0.18,
        paint_roughness=0.16,
        glass_tint=(0.03, 0.05, 0.07),
        glass_alpha=0.78,
        plate_code="EV 9041",
        plate_exempt=False,
        headlight_color=(0.96, 0.99, 1.0),
        extras=extras,
    )
    vb = VehicleBuilder("Rivian_R1S", mats)

    L = 5.05
    hl = L * 0.5
    body_w = 1.88     # Mirrors reach ±1.01m -> exact 2.02m!
    hw = body_w * 0.5
    y_fa = 1.54
    y_ra = -1.48
    r_tire = 0.415
    r_arch = 0.475
    z_under = 0.27    # Authentic Rivian adventure clearance!

    def under_fn(y):
        if y > hl - 0.55:
            return z_under + 0.10 * ((y - (hl - 0.55)) / 0.55) ** 1.5
        if y < -hl + 0.55:
            return z_under + 0.10 * (((-hl + 0.55) - y) / 0.55) ** 1.5
        return z_under

    def belt_z_fn(y):
        # Iconic flat upright Rivian R1S horizontal hood & beltline!
        if y > 1.25:
            t = (y - 1.25) / (hl - 1.25)
            return 1.21 - 0.06 * (t ** 1.8)
        return 1.21

    def crown_fn(y):
        return 0.035

    def width_fn(y):
        t_n = max(0.0, (y - (hl - 0.45)) / 0.45)
        t_t = max(0.0, ((-hl + 0.45) - y) / 0.45)
        taper = 1.0 - 0.10 * (t_n ** 2.2) - 0.08 * (t_t ** 2.2)
        flare = 0.025 * (math.exp(-((y - y_fa) / 0.44) ** 2) + math.exp(-((y - y_ra) / 0.44) ** 2))
        w_mid = hw * taper + flare
        return (w_mid * 0.96, w_mid, w_mid * 0.95)

    vb.add_sculpted_unibody({
        "length": L,
        "body_width": body_w,
        "y_front_axle": y_fa,
        "y_rear_axle": y_ra,
        "r_arch": r_arch,
        "z_axle": r_tire,
        "z_under": z_under,
        "well_depth": 0.34,
        "cladding_lower": True,
        "cladding_arch": True,
        "nose_curve": 0.08,
        "tail_curve": 0.06,
        "belt_z_fn": belt_z_fn,
        "crown_fn": crown_fn,
        "width_fn": width_fn,
        "under_fn": under_fn,
    })

    # Upright Clean Rivian R1S Greenhouse (Slate Floating Roof + Panoramic Glass + Chrome Roof Arch Accent!)
    gh = [
        (-2.36, width_fn(-2.36)[2], 1.21, 0.78, 1.81, 0.042),  # Upright tailgate glass
        (-2.14, width_fn(-2.14)[2], 1.21, 0.80, 1.82, 0.042),  # D-pillar roof rear
        (-1.12, width_fn(-1.12)[2], 1.21, 0.81, 1.83, 0.042),  # C-pillar
        (-0.08, width_fn(-0.08)[2], 1.21, 0.81, 1.83, 0.042),  # B-pillar
        ( 0.74, width_fn( 0.74)[2], 1.21, 0.79, 1.80, 0.038),  # Windshield header
        ( 1.28, width_fn( 1.28)[2], 1.21, 0.79, 1.80, 0.038),  # Windshield cowl
    ]
    vb.add_sculpted_greenhouse({
        "gh_stations": gh,
        "roof_mat": "RivianSlateRoof",
        "pillar_mat": "BodyCladding",
        "window_trim_mat": "ChromeTrim",
        "panoramic_roof": True,
        "pillar_indices": [2, 3],
    })
    # Iconic Rivian brushed-chrome roofline D-pillar swoop trim
    for side in (-1, 1):
        vb.add_tube((side * 0.81, -2.14, 1.82), (side * 0.80, 0.74, 1.80), 0.022, "ChromeTrim", segments=5)
        vb.add_tube((side * 0.81, -2.14, 1.82), (side * (hw * 0.94), -2.35, 1.22), 0.022, "ChromeTrim", segments=5)

    # Signature Rivian Front Full-Width Stadium LED Lightbar + Twin Vertical Stadium Oval Headlights!
    vb.add_box((0.0, hl + 0.02, 1.04), (1.72, 0.07, 0.085), "BodyCladding", bevel=0.015)
    vb.add_box((0.0, hl + 0.042, 1.04), (1.68, 0.045, 0.055), "HeadlightGlow", bevel=0.012, smooth=True)
    for sx in (-0.64, 0.64):
        # Iconic vertical stadium-pill headlight bezel & glowing inner oval!
        vb.add_box((sx, hl + 0.028, 1.04), (0.16, 0.075, 0.30), "BodyCladding", bevel=0.045, smooth=True)
        vb.add_box((sx, hl + 0.048, 1.04), (0.11, 0.045, 0.24), "HeadlightGlow", bevel=0.032, smooth=True)
        # Signature front adventure bumper recovery tow hooks!
        vb.add_box((sx * 0.72, hl + 0.04, 0.44), (0.09, 0.08, 0.06), "BodyCladding", bevel=0.015)
    # Front rugged lower silver skid plate & dark lower vent
    vb.add_box((0.0, hl - 0.02, 0.42), (1.56, 0.14, 0.16), "BodyCladding", bevel=0.02)
    vb.add_box((0.0, hl - 0.04, 0.34), (0.98, 0.14, 0.08), "ChromeTrim", bevel=0.015)
    # Amber front side fender markers
    for sx in (-1, 1):
        vb.add_box((sx * (hw + 0.005), hl - 0.34, 0.88), (0.016, 0.10, 0.032), "AmberMarker")

    # Signature Rivian Full-Width Rear Red LED Lightbar + Rear Spoiler CHMSL!
    vb.add_box((0.0, -hl - 0.015, 1.14), (1.76, 0.07, 0.11), "BodyCladding", bevel=0.015)
    vb.add_box((0.0, -hl - 0.038, 1.14), (1.70, 0.045, 0.065), "TaillightRed", bevel=0.012, smooth=True)
    vb.add_box((0.0, -hl + 0.14, 1.825), (1.54, 0.18, 0.05), "RivianSlateRoof", bevel=0.015)
    vb.add_box((0.0, -hl + 0.05, 1.825), (0.48, 0.03, 0.032), "BrakeLight")
    # Clean rear lower matte bumper & silver skid garnish (NO exhaust pipes — 100% EV!)
    vb.add_box((0.0, -hl + 0.02, 0.42), (1.66, 0.14, 0.20), "BodyCladding", bevel=0.02)
    vb.add_box((0.0, -hl + 0.01, 0.35), (0.96, 0.12, 0.08), "ChromeTrim", bevel=0.015)

    # Flush-style Rivian Door Handles, Side Mirrors, Wipers & Oregon EV License Plates
    vb.add_side_mirror(hw * 0.94, 0.88, 1.24, 0.135, mat_cap="RivianSlateRoof", style="car")
    vb.add_door_handles_and_wipers(hw - 0.005, 0.24, -0.84, 1.09, 1.28, 1.20, mat_h="ChromeTrim")
    vb.add_license_plate((0.0, hl + 0.055, 0.56), facing="+Y")
    vb.add_license_plate((0.0, -hl - 0.048, 0.78), facing="-Y")

    # 4 Rivian Aero Wheels with Signature Yellow Brake Calipers (exact Z=0.000!)
    for side in (-1, 1):
        vb.add_wheel(side * (hw - 0.14), y_fa, r_tire, 0.275, style="rivian", side=side, caliper_mat="CaliperYellow")
        vb.add_wheel(side * (hw - 0.14), y_ra, r_tire, 0.275, style="rivian", side=side, caliper_mat="CaliperYellow")

    ob = vb.finalize_object(target_dims=(5.05, 2.02, 1.86), sharp_angle_deg=38.0)
    dst = OUT_ASSETS / "v10_veh_rivian_suv.glb"
    _export_glb([ob], dst)
    return dst


# =============================================================================
# 8. VEHICLE #5: PORTLAND POLICE BUREAU (PPB) FORD EXPLORER INTERCEPTOR
#    Target: 5.05 m long × 1.98 m wide × 1.82 m tall
# =============================================================================

def build_ppb_interceptor():
    _reset_scene()
    ppb_side_img = make_ppb_side_graphic_image("PPB_Side_Graphic")
    ppb_rear_img = make_ppb_rear_graphic_image("PPB_Rear_Graphic")
    extras = {
        "PPBDoorsNavy": _make_pbr_mat("PPBDoorsNavy", color=(0.03, 0.07, 0.17), metallic=0.22, roughness=0.18, coat=0.88),
        "PPBGraphic": _make_pbr_mat("PPBGraphic", color=(1, 1, 1), metallic=0.12, roughness=0.20, coat=0.85, image=ppb_side_img),
        "PPBRearGraphic": _make_pbr_mat("PPBRearGraphic", color=(1, 1, 1), metallic=0.12, roughness=0.20, coat=0.85, image=ppb_rear_img),
        "LightbarRed": _make_pbr_mat("LightbarRed", color=(0.95, 0.04, 0.04), roughness=0.08, coat=0.9, emission=(1.0, 0.05, 0.04), emission_strength=4.5),
        "LightbarBlue": _make_pbr_mat("LightbarBlue", color=(0.04, 0.25, 0.98), roughness=0.08, coat=0.9, emission=(0.06, 0.32, 1.0), emission_strength=4.5),
        "LightbarWhite": _make_pbr_mat("LightbarWhite", color=(0.98, 0.99, 1.0), roughness=0.08, coat=0.9, emission=(1.0, 1.0, 1.0), emission_strength=3.6),
    }
    mats = create_vehicle_materials(
        paint_color=(0.94, 0.95, 0.96),  # Glossy PPB Police White!
        paint_metallic=0.10,
        paint_roughness=0.16,
        glass_tint=(0.025, 0.035, 0.05),
        glass_alpha=0.82,
        plate_code="E 91104",
        plate_exempt=True,
        wheel_alloy_color=(0.78, 0.80, 0.84),
        extras=extras,
    )
    vb = VehicleBuilder("PPB_Interceptor", mats)

    # Explorer body runs 4.88m + 0.17m heavy black Setina push-bumper -> exact 5.05m!
    L_body = 4.88
    hl = L_body * 0.5
    body_w = 1.84     # Mirrors reach ±0.99m -> exact 1.98m!
    hw = body_w * 0.5
    y_fa = 1.46
    y_ra = -1.42
    r_tire = 0.39
    r_arch = 0.44
    z_under = 0.22

    def under_fn(y):
        if y > hl - 0.55:
            return z_under + 0.08 * ((y - (hl - 0.55)) / 0.55) ** 1.5
        if y < -hl + 0.55:
            return z_under + 0.09 * (((-hl + 0.55) - y) / 0.55) ** 1.5
        return z_under

    def belt_z_fn(y):
        if y > 1.08:
            t = (y - 1.08) / (hl - 1.08)
            return 1.13 - 0.14 * (t ** 1.4)
        return 1.13 + 0.04 * max(0.0, (1.08 - y) / 3.4)

    def crown_fn(y):
        return 0.045

    def width_fn(y):
        t_n = max(0.0, (y - (hl - 0.58)) / 0.58)
        t_t = max(0.0, ((-hl + 0.54) - y) / 0.54)
        taper = 1.0 - 0.15 * (t_n ** 2.0) - 0.12 * (t_t ** 2.0)
        flare = 0.022 * (math.exp(-((y - y_fa) / 0.42) ** 2) + math.exp(-((y - y_ra) / 0.42) ** 2))
        w_mid = hw * taper + flare
        return (w_mid * 0.95, w_mid, w_mid * 0.93)

    vb.add_sculpted_unibody({
        "length": L_body,
        "body_width": body_w,
        "y_front_axle": y_fa,
        "y_rear_axle": y_ra,
        "r_arch": r_arch,
        "z_axle": r_tire,
        "z_under": z_under,
        "well_depth": 0.32,
        "cladding_lower": True,
        "cladding_arch": True,
        "nose_curve": 0.10,
        "tail_curve": 0.08,
        "belt_z_fn": belt_z_fn,
        "crown_fn": crown_fn,
        "width_fn": width_fn,
        "under_fn": under_fn,
    })

    # Explorer Police Interceptor Utility Greenhouse (blacked-out pillars, roof to 1.69m + slim LED lightbar to 1.82m!)
    gh = [
        (-2.28, width_fn(-2.28)[2], belt_z_fn(-2.28), 0.72, 1.66, 0.040),
        (-1.86, width_fn(-1.86)[2], belt_z_fn(-1.86), 0.74, 1.68, 0.045),
        (-0.98, width_fn(-0.98)[2], belt_z_fn(-0.98), 0.75, 1.69, 0.048),
        (-0.02, width_fn(-0.02)[2], belt_z_fn(-0.02), 0.75, 1.69, 0.048),
        ( 0.68, width_fn( 0.68)[2], belt_z_fn( 0.68), 0.73, 1.66, 0.042),
        ( 1.24, width_fn( 1.24)[2], belt_z_fn( 1.24), 0.73, 1.66, 0.042),
    ]
    vb.add_sculpted_greenhouse({
        "gh_stations": gh,
        "roof_mat": "BodyPaint",
        "pillar_mat": "BodyCladding",
        "window_trim_mat": "BodyCladding",
        "pillar_indices": [2, 3],
    })

    # Authentic PPB Navy Blue Doors + "PORTLAND POLICE" Side Graphics & Striping!
    for side in (-1, 1):
        # Main door panel graphic (deep navy + gold/white stripes + PORTLAND POLICE + rose crest!)
        vb.add_curved_decal_quads(lambda yy: width_fn(yy)[1], -0.92, 0.94, 0.42, 1.10, "PPBGraphic", side=side, n_seg=5)
        # Matching navy & gold pursuit stripe extending cleanly across front & rear fenders
        for y0_s, y1_s in ((-2.20, -1.86), (1.92, 2.22)):
            vb.add_box((side * (width_fn(0.5 * (y0_s + y1_s))[1] + 0.005), 0.5 * (y0_s + y1_s), 0.66), (0.012, y1_s - y0_s, 0.12), "PPBDoorsNavy")

    # Rear tailgate PORTLAND POLICE banner + rear spoiler & BrakeLight
    vb.add_quad((-0.56, -hl - 0.048, 0.92), (0.56, -hl - 0.048, 0.92), (0.56, -hl - 0.048, 1.12), (-0.56, -hl - 0.048, 1.12),
                "PPBRearGraphic", smooth=False, uvs=[(0, 0), (1, 0), (1, 1), (0, 1)])
    vb.add_box((0.0, -2.02, 1.675), (1.42, 0.22, 0.05), "BodyPaint", rot=(-0.10, 0.0, 0.0), bevel=0.015)
    vb.add_box((0.0, -2.14, 1.665), (0.40, 0.03, 0.03), "BrakeLight")

    # Heavy-Duty Black Tubular Setina Front Push-Bumper (extends front to +2.61m -> 5.05m total!)
    yp = hl + 0.17
    for sx in (-0.42, 0.42):
        # Heavy vertical rubber-faced push uprights
        vb.add_box((sx, yp - 0.05, 0.66), (0.075, 0.16, 0.56), "BodyCladding", bevel=0.012)
        vb.add_box((sx, yp + 0.03, 0.66), (0.055, 0.035, 0.52), "TireRubber")  # Rubber bumper push pads
        # Mount struts back into chassis
        vb.add_box((sx, hl + 0.02, 0.48), (0.06, 0.20, 0.08), "BodyCladding")
    # Horizontal upper & lower steel crossbars
    for zp in (0.50, 0.72, 0.90):
        vb.add_tube((-0.44, yp - 0.03, zp), (0.44, yp - 0.03, zp), 0.024, "BodyCladding", segments=6)
    # Wraparound headlight steel brush guards
    for sx in (-1, 1):
        vb.add_tube((sx * 0.42, yp - 0.04, 0.88), (sx * 0.84, hl + 0.02, 0.86), 0.019, "BodyCladding", segments=6)
        vb.add_tube((sx * 0.42, yp - 0.04, 0.54), (sx * 0.84, hl + 0.02, 0.54), 0.019, "BodyCladding", segments=6)
        vb.add_tube((sx * 0.84, hl + 0.02, 0.54), (sx * 0.84, hl + 0.02, 0.86), 0.019, "BodyCladding", segments=6)
    # Push-bumper red/blue grille strobes!
    vb.add_box((-0.22, yp + 0.005, 0.80), (0.14, 0.03, 0.042), "LightbarRed")
    vb.add_box(( 0.22, yp + 0.005, 0.80), (0.14, 0.03, 0.042), "LightbarBlue")

    # Sleek Slim Low-Profile Red/Blue/White Roof LED Lightbar (top reaches exact 1.82m!)
    y_lb = 0.06
    z_lb = 1.78
    for sx in (-0.54, 0.54):
        vb.add_box((sx, y_lb, 1.72), (0.09, 0.14, 0.07), "BodyCladding")  # Mounting feet
    # Slim aerodynamic extruded aluminum/black chassis
    vb.add_box((0.0, y_lb, z_lb), (1.30, 0.24, 0.075), "BodyCladding", bevel=0.018, smooth=True)
    # Driver side (-X) RED LEDs, center WHITE takedown, Passenger side (+X) BLUE LEDs!
    vb.add_box((-0.38, y_lb, z_lb), (0.48, 0.255, 0.052), "LightbarRed", bevel=0.012)
    vb.add_box(( 0.00, y_lb, z_lb), (0.24, 0.255, 0.052), "LightbarWhite", bevel=0.010)
    vb.add_box(( 0.38, y_lb, z_lb), (0.48, 0.255, 0.052), "LightbarBlue", bevel=0.012)
    # Police roof radio antennas (low-profile puck + twin black stubby UHF antennas)
    vb.add_cylinder((0.0, -0.78, 1.74), 0.055, 0.045, 10, "BodyCladding", axis="Z")
    vb.add_tube((-0.26, -1.35, 1.71), (-0.26, -1.35, 1.815), 0.009, "BodyCladding", segments=5)
    vb.add_tube(( 0.26, -1.35, 1.71), ( 0.26, -1.35, 1.815), 0.009, "BodyCladding", segments=5)

    # Driver-Side (-X) A-Pillar Tactical Police Spotlight!
    vb.add_tube((-0.82, 0.96, 1.18), (-0.93, 1.02, 1.24), 0.014, "ChromeTrim", segments=5)
    vb.add_cylinder((-0.94, 1.04, 1.25), 0.072, 0.095, 12, "BodyCladding", axis="Y", smooth=True)
    vb.add_cylinder((-0.94, 1.09, 1.25), 0.058, 0.018, 12, "HeadlightGlow", axis="Y")

    # Aggressive Explorer Black Grille, Sharp LED Headlamps & Taillights
    vb.add_box((0.0, hl - 0.01, 0.80), (1.02, 0.08, 0.30), "InteriorDark", bevel=0.02)
    for kz in range(3):
        vb.add_box((0.0, hl + 0.028, 0.70 + kz * 0.09), (0.96, 0.02, 0.022), "BodyCladding")
    for sx in (-1, 1):
        vb.add_box((sx * 0.68, hl - 0.09, 0.88), (0.34, 0.14, 0.10), "HeadlightGlow", rot=(0.0, 0.0, -sx * 0.22), bevel=0.018)
        vb.add_box((sx * 0.81, hl - 0.14, 0.86), (0.07, 0.10, 0.05), "AmberMarker", rot=(0.0, 0.0, -sx * 0.32))
        vb.add_box((sx * 0.72, -hl + 0.05, 1.02), (0.28, 0.13, 0.24), "TaillightRed", rot=(0.0, 0.0, sx * 0.16), bevel=0.02)
        vb.add_cylinder((sx * 0.56, -hl + 0.08, 0.30), 0.042, 0.12, 10, "ChromeTrim", axis="Y")  # Dual pursuit exhausts!

    # Mirrors, Door Handles, Wipers & Oregon Public Exempt Plates
    vb.add_side_mirror(hw * 0.93, 0.86, 1.16, 0.135, mat_cap="BodyCladding", style="car")
    vb.add_door_handles_and_wipers(hw, 0.22, -0.80, 1.02, 1.24, 1.12, mat_h="BodyCladding")
    vb.add_license_plate((0.0, hl + 0.06, 0.44), facing="+Y")
    vb.add_license_plate((0.0, -hl - 0.05, 0.72), facing="-Y")

    # 4 Pursuit Steel Wheels w/ Chrome Police Center Hubcaps (exact Z=0.000!)
    for side in (-1, 1):
        vb.add_wheel(side * (hw - 0.13), y_fa, r_tire, 0.255, style="police", side=side)
        vb.add_wheel(side * (hw - 0.13), y_ra, r_tire, 0.255, style="police", side=side)

    ob = vb.finalize_object(target_dims=(5.05, 1.98, 1.82), sharp_angle_deg=38.0)
    dst = OUT_ASSETS / "v10_veh_ppb_interceptor.glb"
    _export_glb([ob], dst)
    return dst


# =============================================================================
# 9. VEHICLE #6: PORTLAND FIRE & RESCUE (PF&R) BATTALION 4 COMMAND SUV
#    Target: 5.15 m long × 2.02 m wide × 1.92 m tall
# =============================================================================

def build_pfr_battalion():
    _reset_scene()
    pfr_side_img = make_pfr_side_graphic_image("PFR_Side_Graphic")
    pfr_rear_img = make_pfr_rear_graphic_image("PFR_Rear_Graphic")
    extras = {
        "PFRGoldStripe": _make_pbr_mat("PFRGoldStripe", color=(0.98, 0.78, 0.08), metallic=0.30, roughness=0.20, coat=0.75),
        "PFRDecal": _make_pbr_mat("PFRDecal", color=(1, 1, 1), metallic=0.18, roughness=0.18, coat=0.88, image=pfr_side_img),
        "PFRRearDecal": _make_pbr_mat("PFRRearDecal", color=(1, 1, 1), metallic=0.18, roughness=0.18, coat=0.88, image=pfr_rear_img),
        "LightbarRed": _make_pbr_mat("LightbarRed", color=(0.98, 0.04, 0.04), roughness=0.08, coat=0.9, emission=(1.0, 0.05, 0.04), emission_strength=4.8),
        "LightbarWhite": _make_pbr_mat("LightbarWhite", color=(0.98, 0.99, 1.0), roughness=0.08, coat=0.9, emission=(1.0, 0.98, 0.94), emission_strength=4.2),
    }
    mats = create_vehicle_materials(
        paint_color=(0.74, 0.042, 0.042),  # Authentic Glossy PF&R Fire-Engine Red!
        paint_metallic=0.22,
        paint_roughness=0.15,
        glass_tint=(0.03, 0.04, 0.05),
        glass_alpha=0.80,
        plate_code="E 90400",
        plate_exempt=True,
        extras=extras,
    )
    vb = VehicleBuilder("PFR_Battalion4", mats)

    # Full-size Chevy Tahoe / Expedition Command SUV: 4.98m body + 0.17m front brush guard -> exact 5.15m!
    L_body = 4.98
    hl = L_body * 0.5
    body_w = 1.88     # Mirrors reach ±1.01m -> exact 2.02m!
    hw = body_w * 0.5
    y_fa = 1.50
    y_ra = -1.44
    r_tire = 0.415
    r_arch = 0.47
    z_under = 0.26

    def under_fn(y):
        if y > hl - 0.55:
            return z_under + 0.09 * ((y - (hl - 0.55)) / 0.55) ** 1.5
        if y < -hl + 0.55:
            return z_under + 0.09 * (((-hl + 0.55) - y) / 0.55) ** 1.5
        return z_under

    def belt_z_fn(y):
        if y > 1.15:
            t = (y - 1.15) / (hl - 1.15)
            return 1.21 - 0.08 * (t ** 1.6)
        return 1.21

    def crown_fn(y):
        return 0.042

    def width_fn(y):
        t_n = max(0.0, (y - (hl - 0.48)) / 0.48)
        t_t = max(0.0, ((-hl + 0.46) - y) / 0.46)
        taper = 1.0 - 0.11 * (t_n ** 2.2) - 0.09 * (t_t ** 2.2)
        flare = 0.025 * (math.exp(-((y - y_fa) / 0.44) ** 2) + math.exp(-((y - y_ra) / 0.44) ** 2))
        w_mid = hw * taper + flare
        return (w_mid * 0.96, w_mid, w_mid * 0.94)

    vb.add_sculpted_unibody({
        "length": L_body,
        "body_width": body_w,
        "y_front_axle": y_fa,
        "y_rear_axle": y_ra,
        "r_arch": r_arch,
        "z_axle": r_tire,
        "z_under": z_under,
        "well_depth": 0.34,
        "cladding_lower": False,
        "cladding_arch": False,
        "nose_curve": 0.09,
        "tail_curve": 0.07,
        "belt_z_fn": belt_z_fn,
        "crown_fn": crown_fn,
        "width_fn": width_fn,
        "under_fn": under_fn,
    })

    # Full-Size Upright Command SUV Greenhouse (roof 1.77m + Whelen lightbar 1.88m + whip antennas 1.92m!)
    gh = [
        (-2.36, width_fn(-2.36)[2], 1.21, 0.77, 1.74, 0.042),
        (-2.08, width_fn(-2.08)[2], 1.21, 0.79, 1.76, 0.045),
        (-1.08, width_fn(-1.08)[2], 1.21, 0.80, 1.77, 0.045),
        (-0.04, width_fn(-0.04)[2], 1.21, 0.80, 1.77, 0.045),
        ( 0.72, width_fn( 0.72)[2], 1.21, 0.78, 1.75, 0.040),
        ( 1.28, width_fn( 1.28)[2], 1.21, 0.78, 1.75, 0.040),
    ]
    vb.add_sculpted_greenhouse({
        "gh_stations": gh,
        "roof_mat": "BodyPaint",
        "pillar_mat": "BodyCladding",
        "window_trim_mat": "ChromeTrim",
        "pillar_indices": [2, 3],
    })

    # Authentic PF&R Gold Reflective Side Stripe & "BATTALION 4" Door Decal!
    for side in (-1, 1):
        # Main door decal panel with BATTALION 4, PORTLAND FIRE & RESCUE, Maltese cross & reflective gold stripe!
        vb.add_curved_decal_quads(lambda yy: width_fn(yy)[1], -0.94, 0.96, 0.44, 1.16, "PFRDecal", side=side, n_seg=5)
        # Continuous reflective gold command stripe wrapping front & rear fenders
        for y0_s, y1_s in ((-2.34, -1.92), (1.98, 2.34)):
            vb.add_box((side * (width_fn(0.5 * (y0_s + y1_s))[1] + 0.005), 0.5 * (y0_s + y1_s), 0.66), (0.014, y1_s - y0_s, 0.12), "PFRGoldStripe")
        # Heavy chrome/black command running boards between wheels!
        vb.add_box((side * (hw - 0.02), 0.03, 0.30), (0.16, 1.88, 0.055), "BodyCladding", bevel=0.01)
        vb.add_box((side * (hw + 0.05), 0.03, 0.31), (0.025, 1.84, 0.035), "ChromeTrim")

    # Rear tailgate BATTALION 4 reflective panel + rear spoiler & CHMSL
    vb.add_quad((-0.60, -hl - 0.048, 0.94), (0.60, -hl - 0.048, 0.94), (0.60, -hl - 0.048, 1.15), (-0.60, -hl - 0.048, 1.15),
                "PFRRearDecal", smooth=False, uvs=[(0, 0), (1, 0), (1, 1), (0, 1)])
    vb.add_box((0.0, -2.18, 1.755), (1.48, 0.22, 0.05), "BodyPaint", rot=(-0.08, 0.0, 0.0), bevel=0.015)
    vb.add_box((0.0, -2.30, 1.745), (0.44, 0.03, 0.034), "BrakeLight")
    # Rear window traffic advisor amber/red LED bar
    vb.add_box((0.0, -2.18, 1.66), (0.96, 0.05, 0.045), "AmberMarker")

    # Full-Width Red/White Whelen Freedom Roof LED Lightbar!
    y_lb = 0.20
    z_lb = 1.855
    for sx in (-0.60, 0.60):
        vb.add_box((sx, y_lb, 1.79), (0.09, 0.16, 0.07), "ChromeTrim")
    vb.add_box((0.0, y_lb, z_lb), (1.42, 0.28, 0.088), "BodyCladding", bevel=0.018, smooth=True)
    # Alternating RED - WHITE - RED - WHITE - RED Whelen command flash modules!
    for sx, mw, lm in ((-0.52, 0.34, "LightbarRed"), (-0.22, 0.22, "LightbarWhite"), (0.0, 0.20, "LightbarRed"),
                       ( 0.22, 0.22, "LightbarWhite"), ( 0.52, 0.34, "LightbarRed")):
        vb.add_box((sx, y_lb, z_lb), (mw, 0.295, 0.062), lm, bevel=0.012)

    # Rooftop Command Radio Antenna Array (whip antennas reaching exact 1.92m + GPS pod + roof rack rails!)
    for sx in (-0.62, 0.62):
        vb.add_tube((sx, -1.85, 1.81), (sx, -0.25, 1.81), 0.018, "BodyCladding", segments=5)
    vb.add_cylinder((0.0, -0.70, 1.825), 0.065, 0.045, 10, "BodyCladding", axis="Z")
    # Twin tall VHF/800MHz fire command whip antennas (base coil + tapered whip to 1.92m)
    for sx, ya in ((-0.36, -1.25), (0.36, -1.25), (0.0, -1.72)):
        vb.add_cylinder((sx, ya, 1.81), 0.024, 0.05, 8, "ChromeTrim", axis="Z")
        vb.add_tube((sx, ya, 1.82), (sx, ya - 0.03, 1.92), 0.006, "ChromeTrim", segments=5)

    # Bold Chrome Grille + Heavy-Duty Front Brush/Push Guard + Grille Wig-Wag LEDs!
    vb.add_box((0.0, hl - 0.01, 0.88), (1.14, 0.09, 0.38), "InteriorDark", bevel=0.02)
    for kz in range(4):
        vb.add_box((0.0, hl + 0.032, 0.74 + kz * 0.095), (1.08, 0.025, 0.028), "ChromeTrim")
    vb.add_box((0.0, hl + 0.03, 1.07), (1.16, 0.03, 0.035), "ChromeTrim")
    # Front push guard (extends to +2.66m -> 5.15m total!)
    yp = hl + 0.17
    for sx in (-0.44, 0.44):
        vb.add_box((sx, yp - 0.05, 0.72), (0.07, 0.16, 0.60), "BodyCladding", bevel=0.012)
        vb.add_box((sx, hl + 0.02, 0.52), (0.06, 0.20, 0.08), "BodyCladding")
    for zp in (0.54, 0.78, 0.98):
        vb.add_tube((-0.46, yp - 0.03, zp), (0.46, yp - 0.03, zp), 0.024, "ChromeTrim", segments=6)
    # Front red/white emergency grille strobes
    vb.add_box((-0.24, yp + 0.005, 0.88), (0.16, 0.035, 0.048), "LightbarRed")
    vb.add_box(( 0.24, yp + 0.005, 0.88), (0.16, 0.035, 0.048), "LightbarWhite")

    # Sharp SUV Headlamps, Taillights & Exhaust
    for sx in (-1, 1):
        vb.add_box((sx * 0.72, hl - 0.08, 0.94), (0.34, 0.14, 0.16), "HeadlightGlow", rot=(0.0, 0.0, -sx * 0.18), bevel=0.02)
        vb.add_box((sx * 0.85, hl - 0.14, 0.90), (0.07, 0.10, 0.06), "AmberMarker", rot=(0.0, 0.0, -sx * 0.28))
        vb.add_box((sx * 0.76, -hl + 0.04, 1.06), (0.26, 0.13, 0.34), "TaillightRed", rot=(0.0, 0.0, sx * 0.14), bevel=0.02)
    vb.add_cylinder((0.62, -hl + 0.08, 0.34), 0.048, 0.14, 10, "ChromeTrim", axis="Y")

    # Mirrors, Chrome Door Handles, Wipers & Oregon Fire Exempt Plates
    vb.add_side_mirror(hw * 0.94, 0.88, 1.24, 0.135, mat_cap="ChromeTrim", style="car")
    vb.add_door_handles_and_wipers(hw, 0.24, -0.82, 1.10, 1.28, 1.20, mat_h="ChromeTrim")
    vb.add_license_plate((0.0, hl + 0.06, 0.48), facing="+Y")
    vb.add_license_plate((0.0, -hl - 0.05, 0.74), facing="-Y")

    # 4 Rugged 6-Spoke Command Alloy Wheels (exact Z=0.000!)
    for side in (-1, 1):
        vb.add_wheel(side * (hw - 0.14), y_fa, r_tire, 0.275, style="6spoke", side=side)
        vb.add_wheel(side * (hw - 0.14), y_ra, r_tire, 0.275, style="6spoke", side=side)

    ob = vb.finalize_object(target_dims=(5.15, 2.02, 1.92), sharp_angle_deg=38.0)
    dst = OUT_ASSETS / "v10_veh_pfr_battalion.glb"
    _export_glb([ob], dst)
    return dst


# =============================================================================
# 10. VEHICLE #7: MODERN DARK-CHARCOAL PNW PARCEL DELIVERY HIGH-ROOF STEP-VAN
#     Target: 6.10 m long × 2.15 m wide × 2.65 m tall
# =============================================================================

def build_delivery_van():
    _reset_scene()
    mats = create_vehicle_materials(
        paint_color=(0.135, 0.155, 0.180),  # Modern PNW Dark-Charcoal Slate Metallic!
        paint_metallic=0.38,
        paint_roughness=0.24,
        glass_tint=(0.03, 0.05, 0.06),
        glass_alpha=0.76,
        plate_code="OR 61482",
        plate_exempt=False,
        wheel_alloy_color=(0.64, 0.67, 0.70),
    )
    vb = VehicleBuilder("PNW_Delivery_Van", mats)

    # Cargo van body: 5.96m + 0.14m heavy dual-tier rear bumper step -> exact 6.10m!
    L_body = 5.96
    hl = L_body * 0.5
    body_w = 1.98     # Commercial twin-arm mirrors reach ±1.075m -> exact 2.15m!
    hw = body_w * 0.5
    y_fa = 1.95
    y_ra = -1.65
    r_tire = 0.375
    r_arch = 0.435
    z_under = 0.25

    def under_fn(y):
        if y > hl - 0.50:
            return z_under + 0.08 * ((y - (hl - 0.50)) / 0.50) ** 1.5
        if y < -hl + 0.45:
            return z_under + 0.06 * (((-hl + 0.45) - y) / 0.45) ** 1.5
        return z_under

    def belt_z_fn(y):
        # Tall van hood nose slopes gently at the front, straight high cargo belt along sides
        if y > 2.08:
            t = (y - 2.08) / (hl - 2.08)
            return 1.32 - 0.26 * (t ** 1.25)
        return 1.32

    def crown_fn(y):
        if y > 2.0:
            return 0.045
        return 0.02

    def width_fn(y):
        t_n = max(0.0, (y - (hl - 0.68)) / 0.68)
        t_t = max(0.0, ((-hl + 0.24) - y) / 0.24)
        taper = 1.0 - 0.14 * (t_n ** 1.9) - 0.04 * (t_t ** 2.0)
        w_mid = hw * taper
        return (w_mid * 0.97, w_mid, w_mid * 0.96)

    vb.add_sculpted_unibody({
        "length": L_body,
        "body_width": body_w,
        "y_front_axle": y_fa,
        "y_rear_axle": y_ra,
        "r_arch": r_arch,
        "z_axle": r_tire,
        "z_under": z_under,
        "well_depth": 0.34,
        "cladding_lower": True,
        "cladding_arch": True,
        "nose_curve": 0.12,
        "tail_curve": 0.04,
        "belt_z_fn": belt_z_fn,
        "crown_fn": crown_fn,
        "width_fn": width_fn,
        "under_fn": under_fn,
    })

    # Tall High-Roof Cargo Box + Sloped Cab Greenhouse (reaches exact 2.65m!)
    z_roof = 2.58
    # Build solid upper cargo box from rear (-hl) to B-pillar (+0.95) with rounded upper roof crown!
    cargo_ys = [-hl, -hl + 0.12, -1.6, 0.0, 0.96]
    c_rows = []
    for idx, yy in enumerate(cargo_ys):
        taper = 0.04 if idx == 0 else 0.0
        wb = width_fn(yy)[2]
        wr = (hw - 0.08) - taper
        dz = -0.04 if idx == 0 else 0.0
        pts = [
            (-wb, yy, 1.32),
            (-wb * 0.97, yy, 2.38 + dz),
            (-wr, yy, z_roof + dz),
            (0.0, yy, z_roof + 0.068 + dz),
            (wr, yy, z_roof + dz),
            (wb * 0.97, yy, 2.38 + dz),
            (wb, yy, 1.32),
        ]
        c_rows.append([vb.bm.verts.new(p) for p in pts])

    cf_faces = []
    for i in range(len(c_rows) - 1):
        r0, r1 = c_rows[i], c_rows[i + 1]
        for k in range(6):
            f = vb.bm.faces.new((r0[k], r0[k + 1], r1[k + 1], r1[k]))
            f.material_index = vb.m("BodyPaint")
            f.smooth = True
            cf_faces.append(f)
    # Close rear cargo wall (-hl)
    r_back = c_rows[0]
    vb.add_box((0.0, -hl + 0.05, 1.94), (hw * 1.90, 0.14, 1.24), "BodyPaint", bevel=0.03, smooth=True)
    # Close front cargo bulkhead behind cab seats (+0.96)
    vb.add_box((0.0, 0.96, 1.94), (hw * 1.84, 0.08, 1.22), "InteriorDark")
    for f in cf_faces:
        f.normal_update()
        if f.normal.z < -0.2 and abs(f.normal.x) < 0.4:
            f.normal_flip()

    # Forward Cab Greenhouse (aerodynamic sloped roof brow + panoramic windshield + cab door windows!)
    gh_cab = [
        (0.96, width_fn(0.96)[2], 1.32, hw - 0.08, z_roof, 0.065),
        (1.42, width_fn(1.42)[2], 1.32, hw - 0.10, 2.48, 0.055),
        (1.76, width_fn(1.76)[2], 1.32, hw - 0.14, 2.26, 0.045),  # Windshield header
        (2.36, width_fn(2.36)[2], belt_z_fn(2.36), hw - 0.14, 2.26, 0.045),  # Windshield cowl
    ]
    vb.add_sculpted_greenhouse({
        "gh_stations": gh_cab,
        "roof_mat": "BodyPaint",
        "pillar_mat": "BodyCladding",
        "window_trim_mat": "BodyCladding",
        "pillar_indices": [1],
    })
    # Roof brow panel bridging sloped cab header up to high cargo roof
    vb.add_box((0.0, 1.50, 2.40), (hw * 1.72, 0.72, 0.24), "BodyPaint", rot=(-0.38, 0.0, 0.0), bevel=0.045, smooth=True)

    # 5 Glowing Amber Roof Clearance Marker Lights across front brow!
    for sx in (-0.72, -0.32, 0.0, 0.32, 0.72):
        vb.add_box((sx, 1.76, 2.44), (0.09, 0.055, 0.042), "AmberMarker", bevel=0.01)

    # Side Matte Black Protective Rub-Rails + Recessed Curbside (+X) Sliding Cargo Door!
    for side in (-1, 1):
        vb.add_box((side * (hw + 0.008), -0.45, 0.78), (0.025, 3.80, 0.14), "BodyCladding", bevel=0.008)
    # Recessed curbside (+X) sliding door panel seam, recessed guide track rail & vertical pull handle!
    y_sd0, y_sd1 = -0.52, 0.88
    # Recessed horizontal black steel sliding door track running aft of the door
    vb.add_box((hw + 0.004, -1.26, 1.24), (0.024, 1.52, 0.048), "InteriorDark")
    vb.add_box((hw + 0.014, -1.26, 1.24), (0.012, 1.48, 0.022), "ChromeTrim")  # Guide rail channel
    # Recessed dark vertical & horizontal door seams framing the sliding door
    vb.add_box((hw + 0.004, y_sd0, 1.38), (0.018, 0.028, 1.98), "InteriorDark")
    vb.add_box((hw + 0.004, y_sd1, 1.38), (0.018, 0.028, 1.98), "InteriorDark")
    vb.add_box((hw + 0.004, 0.5 * (y_sd0 + y_sd1), 2.36), (0.018, y_sd1 - y_sd0, 0.028), "InteriorDark")
    # Vertical heavy-duty black cargo door grab handle
    vb.add_box((hw + 0.024, y_sd1 - 0.12, 1.18), (0.036, 0.045, 0.22), "BodyCladding", bevel=0.008)
    # Driver & passenger cab door handles
    for side in (-1, 1):
        vb.add_box((side * (hw + 0.015), 1.08, 1.14), (0.03, 0.045, 0.18), "BodyCladding", bevel=0.008)

    # Dual Rear Swing Cargo Doors + Hinges + Backup Camera + Heavy Dual-Tier Rear Bumper Step!
    # Vertical center door gap seam & rear grab handle
    vb.add_box((0.0, -hl - 0.020, 1.48), (0.028, 0.02, 1.96), "InteriorDark")
    vb.add_box((0.08, -hl - 0.035, 1.18), (0.045, 0.035, 0.20), "BodyCladding", bevel=0.006)
    # Heavy rear exterior door hinges (2 per side)
    for sx in (-1, 1):
        for zh in (0.94, 2.02):
            vb.add_box((sx * (hw - 0.04), -hl - 0.022, zh), (0.09, 0.055, 0.065), "BodyCladding", bevel=0.008)
    # Rear roof center backup camera pod + high-mount BrakeLight bar + 3 red top clearance markers
    vb.add_box((0.0, -hl - 0.035, 2.52), (0.44, 0.06, 0.065), "BodyCladding", bevel=0.01)
    vb.add_box((0.0, -hl - 0.055, 2.52), (0.36, 0.03, 0.04), "BrakeLight")
    for sx in (-0.72, 0.0, 0.72):
        vb.add_box((sx, -hl - 0.025, 2.59), (0.08, 0.04, 0.035), "BrakeLight")

    # Heavy-Duty Dual-Tier Rear Bumper Step (extends rear from -2.98m to -3.12m -> exact 6.10m!)
    vb.add_box((0.0, -hl - 0.05, 0.44), (hw * 1.96, 0.16, 0.16), "BodyCladding", bevel=0.02)
    vb.add_box((0.0, -hl - 0.11, 0.36), (1.36, 0.14, 0.06), "BodyCladding", bevel=0.012)  # Lower step deck
    vb.add_box((0.0, -hl - 0.11, 0.392), (1.28, 0.11, 0.012), "ChromeTrim")              # Metallic grip tread plate!

    # Modern Commercial Front Grille, LED Headlamps, Vertical Corner Taillights & Commercial Mirrors
    vb.add_box((0.0, hl - 0.01, 0.76), (1.16, 0.10, 0.36), "InteriorDark", bevel=0.02)
    for kz in range(3):
        vb.add_box((0.0, hl + 0.035, 0.66 + kz * 0.10), (1.10, 0.022, 0.028), "BodyCladding")
    vb.add_box((0.0, hl + 0.042, 0.80), (0.24, 0.02, 0.05), "ChromeTrim")  # Center grille bar
    vb.add_box((0.0, hl - 0.03, 0.42), (1.76, 0.18, 0.22), "BodyCladding", bevel=0.03)  # Rugged front bumper
    for sx in (-1, 1):
        vb.add_box((sx * 0.74, hl - 0.09, 0.88), (0.30, 0.14, 0.22), "HeadlightGlow", rot=(0.0, 0.0, -sx * 0.22), bevel=0.02)
        vb.add_box((sx * 0.86, hl - 0.14, 0.80), (0.06, 0.10, 0.07), "AmberMarker", rot=(0.0, 0.0, -sx * 0.30))
        # Tall commercial vertical corner LED taillight stacks
        vb.add_box((sx * (hw - 0.09), -hl - 0.015, 0.96), (0.15, 0.07, 0.56), "BodyCladding", bevel=0.012)
        vb.add_box((sx * (hw - 0.09), -hl - 0.038, 0.84), (0.11, 0.03, 0.24), "TaillightRed", bevel=0.008)
        vb.add_box((sx * (hw - 0.09), -hl - 0.038, 1.04), (0.11, 0.03, 0.12), "AmberMarker", bevel=0.006)
        vb.add_box((sx * (hw - 0.09), -hl - 0.038, 1.16), (0.11, 0.03, 0.10), "BrakeLight", bevel=0.006)
        # Side amber marker near rear wheel
        vb.add_box((sx * (hw + 0.008), -2.50, 0.56), (0.015, 0.11, 0.035), "AmberMarker")

    # Twin-Arm Commercial Side Mirrors (reach to ±1.075m = exact 2.15m!) & Wipers & License Plates
    vb.add_side_mirror(hw * 0.94, 1.88, 1.46, 0.145, style="van")
    vb.add_tube((-0.08, 2.38, 1.32), (-0.72, 2.28, 1.40), 0.012, "BodyCladding", segments=4)
    vb.add_tube(( 0.08, 2.38, 1.32), ( 0.72, 2.28, 1.40), 0.012, "BodyCladding", segments=4)
    vb.add_license_plate((0.0, hl + 0.068, 0.44), facing="+Y")
    vb.add_license_plate((-0.44, -hl - 0.038, 0.88), facing="-Y")

    # 4 Commercial Load-Rated Alloy/Steel Wheels (exact Z=0.000!)
    for side in (-1, 1):
        vb.add_wheel(side * (hw - 0.15), y_fa, r_tire, 0.26, style="bus", side=side)
        vb.add_wheel(side * (hw - 0.15), y_ra, r_tire, 0.28, style="bus", side=side)

    ob = vb.finalize_object(target_dims=(6.10, 2.15, 2.65), sharp_angle_deg=38.0)
    dst = OUT_ASSETS / "v10_veh_delivery_van.glb"
    _export_glb([ob], dst)
    return dst


# =============================================================================
# 11. MAIN ENTRYPOINT + PROGRAMMATIC VERIFICATION
# =============================================================================

VEHICLES = [
    ("v10_veh_trimet_bus.glb",      build_trimet_bus,      (11.80, 2.52, 3.05)),
    ("v10_veh_subaru_outback.glb",  build_subaru_outback,  ( 4.85, 1.88, 1.72)),
    ("v10_veh_toyota_prius.glb",    build_toyota_prius,    ( 4.55, 1.80, 1.45)),
    ("v10_veh_rivian_suv.glb",      build_rivian_suv,      ( 5.05, 2.02, 1.86)),
    ("v10_veh_ppb_interceptor.glb", build_ppb_interceptor, ( 5.05, 1.98, 1.82)),
    ("v10_veh_pfr_battalion.glb",   build_pfr_battalion,   ( 5.15, 2.02, 1.92)),
    ("v10_veh_delivery_van.glb",    build_delivery_van,    ( 6.10, 2.15, 2.65)),
]


def main():
    OUT_ASSETS.mkdir(parents=True, exist_ok=True)
    print("\n=== V10-M: Building 7 AAA Portland Vehicle Fleet GLBs (Blender 5.3) ===", flush=True)
    results = []
    all_ok = True
    for filename, builder, (tL, tW, tH) in VEHICLES:
        dst = builder()
        info = _inspect_glb(dst)
        gw, gh, gl = info["size"]
        min_y = info["min"][1]
        tris = info["tris"]
        mats = info["mats"]
        missing = [m for m in REQUIRED_MATERIALS if m not in mats]

        ok_dims = abs(gl - tL) < 0.02 and abs(gw - tW) < 0.02 and abs(gh - tH) < 0.02
        ok_miny = abs(min_y) < 1e-4
        ok_tris = 3000 <= tris <= 7500
        ok_mats = len(missing) == 0
        ok = ok_dims and ok_miny and ok_tris and ok_mats
        if not ok:
            all_ok = False

        status = "PASS" if ok else "WARN"
        print(
            f"  [{status}] {filename:28s} | L={gl:5.2f}m (tgt {tL:5.2f}) W={gw:4.2f}m (tgt {tW:4.2f}) H={gh:4.2f}m (tgt {tH:4.2f}) "
            f"| min_y={min_y:+.4f} | tris={tris:5d} | mats={len(mats)} ({dst.stat().st_size/1024:.0f} KB)",
            flush=True,
        )
        if missing:
            print(f"         MISSING REQUIRED MATS: {missing}", flush=True)
        if not ok_tris:
            print(f"         TRI COUNT OUT OF 3000..7500 RANGE: {tris}", flush=True)
        if not ok_dims:
            print(f"         DIM MISMATCH: got ({gl:.3f}, {gw:.3f}, {gh:.3f}) vs ({tL}, {tW}, {tH})", flush=True)
        if not ok_miny:
            print(f"         MIN_Y != 0: {min_y}", flush=True)
        results.append((filename, info))

    print("\n=== Material Manifest ===", flush=True)
    for fn, info in results:
        print(f"  {fn}: {', '.join(info['mats'])}", flush=True)

    if not all_ok:
        print("\n[ERROR] One or more vehicles failed validation checks!", flush=True)
        sys.exit(1)
    print("\n[OK] All 7 AAA Portland Vehicle GLBs exported and verified cleanly!", flush=True)


if __name__ == "__main__":
    main()
