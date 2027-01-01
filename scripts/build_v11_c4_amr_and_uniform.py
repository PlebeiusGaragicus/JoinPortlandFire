#!/usr/bin/env python3
"""
V11-E1: PF&R Chief C4 Command Pickup w/ Slide-Out Bed Tray, AAA AMR Multnomah County
Ambulance, PF&R Station Uniform Kit & Crossbody Radio Sling / 3M Scott SCBA / Cairns
Yellow-Red-White Helmet Modular Wearable Kit (Blender 5.3)
====================================================================================
Run:
  /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 \
      --python scripts/build_v11_c4_amr_and_uniform.py

Exports into godot_sim/assets_v4/:
  1. v11_chief_c4_truck.glb      (5.95m L x 2.08m W x 2.15m H, < 7,500 tris)
  2. v11_chief_c4_tray.glb       (2.10m L x 1.56m W x 0.92m H, < 5,500 tris)
  3. v11_amr_ambulance.glb       (6.75m L x 2.38m W x 2.75m H, < 7,500 tris)
  4. pfr_station_uniform_kit.glb (modular joint-pivoted PF&R station uniform)
  5. pfr_radio_sling_scott.glb   (crossbody leather radio sling, Nomex hood down/up,
                                  Scott AV-3000 HT mask, EZ-Flo+ regulator, Scott X3 Pro
                                  detail kit, Yellow/Red/White leather Cairns helmets)

Conventions (Godot space):
  * Blender +Y -> Godot -Z (Forward)
  * Blender +Z -> Godot +Y (Up; exact min_y == 0.000)
  * Blender +X -> Godot +X (Right)
  * Vehicle glass `GlassTinted` is OPAQUE glossy automotive privacy glass:
    alpha = 1.0, roughness = 0.045, coat = 1.0 (NEVER transparent X-ray glass).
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

ROOT = Path(__file__).resolve().parent.parent
OUT_ASSETS = ROOT / "godot_sim" / "assets_v4"

PI, TAU = math.pi, math.tau
FRONT, BACK = PI * 0.5, PI * 1.5

FONT_BOLD = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
FONT_BLACK = "/System/Library/Fonts/Supplemental/Arial Black.ttf"
FONT_NARROW = "/System/Library/Fonts/Supplemental/Arial Narrow Bold.ttf"
FONT_IMPACT = "/System/Library/Fonts/Supplemental/Impact.ttf"

# Exact joint pivots matching scripts/build_v10_hero_firefighter.py (Blender space, right side +X)
HIP = (0.100, 0.0, 0.900)
KNEE = (0.104, 0.004, 0.495)
ANKLE = (0.108, -0.004, 0.110)
SHOULDER = (0.212, -0.006, 1.412)
ELBOW = (0.232, -0.006, 1.140)
WRIST = (0.234, 0.002, 0.872)
PELVIS = (0.0, 0.0, 0.940)
SPINE = (0.0, 0.0, 1.060)
CHEST = (0.0, 0.0, 1.230)
NECK = (0.0, -0.012, 1.490)
HEAD = (0.0, -0.004, 1.572)
HELMET = (0.0, -0.002, 1.742)
PACK = (0.0, -0.150, 1.260)
HC = Vector((0.0, 0.008, 1.686))

_FONT_CACHE = {}


# =============================================================================
# 1. PROCEDURAL TEXTURE, GRAPHICS & MATERIAL HELPERS
# =============================================================================

def _reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _FONT_CACHE.clear()


def _get_font(path):
    if path not in _FONT_CACHE:
        _FONT_CACHE[path] = blf.load(path) if os.path.exists(path) else 0
    return _FONT_CACHE[path]


def _render_text_layer(w, h, items):
    """Render anti-aliased text onto an RGBA float32 numpy array (h, w, 4), bottom-up (v=0 bottom)."""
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


def _alpha_composite(dst, src):
    a = src[:, :, 3:4]
    out = dst.copy()
    out[:, :, :3] = dst[:, :, :3] * (1.0 - a) + src[:, :, :3] * a
    out[:, :, 3:4] = np.clip(dst[:, :, 3:4] + a * (1.0 - dst[:, :, 3:4]), 0.0, 1.0)
    return out


def _packed_image(name, rgba_arr, srgb=True):
    h, w, _ = rgba_arr.shape
    tmp_img = bpy.data.images.new(name=name + "_tmp", width=w, height=h, alpha=True, float_buffer=False)
    tmp_img.pixels.foreach_set(np.clip(rgba_arr, 0.0, 1.0).astype(np.float32).ravel())
    tmp_img.update()
    tmp_dir = Path(tempfile.mkdtemp(prefix="v11_tex_"))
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


def _pbr_mat(
    name,
    color=(0.8, 0.8, 0.8),
    metallic=0.0,
    roughness=0.5,
    coat=0.0,
    coat_rough=0.05,
    alpha=1.0,
    emission=None,
    emission_strength=0.0,
    image=None,
    emit_image=False,
    backface_cull=False,
):
    mat = bpy.data.materials.new(name=name)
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


def make_oregon_exempt_plate(name, code="E 90404"):
    """Authentic Oregon Public Exempt license plate (warm gold plate, navy text)."""
    w, h = 256, 128
    u = np.linspace(0.0, 1.0, w)[None, :]
    v = np.linspace(0.0, 1.0, h)[:, None]
    img = np.ones((h, w, 4), dtype=np.float32)
    img[:, :, 0] = 0.94 - 0.05 * (1.0 - v)
    img[:, :, 1] = 0.79 - 0.07 * (1.0 - v)
    img[:, :, 2] = 0.22 + 0.05 * v
    border = (u < 0.035) | (u > 0.965) | (v < 0.055) | (v > 0.945)
    img[border, :3] = [0.06, 0.13, 0.32]
    txt = _render_text_layer(w, h, [
        ("OREGON", 0.50, 0.81, 22, (0.05, 0.12, 0.30, 1.0), FONT_BOLD, 0.56),
        (code, 0.50, 0.43, 46, (0.04, 0.09, 0.25, 1.0), FONT_NARROW, 0.84),
        ("PUBLIC EXEMPT", 0.50, 0.13, 14, (0.07, 0.15, 0.34, 1.0), FONT_BOLD, 0.62),
    ])
    img = _alpha_composite(img, txt)
    return _packed_image(name, img, srgb=True)


def _draw_maltese_cross(img, cx, cy, scale_r):
    """Draw a sharp gold/red/white PF&R Maltese Cross emblem into bottom-up RGBA array."""
    h, w, _ = img.shape
    u = np.linspace(0.0, 1.0, w)[None, :]
    v = np.linspace(0.0, 1.0, h)[:, None]
    dx = (u - cx) * (w / h)
    dy = v - cy
    r = np.sqrt(dx * dx + dy * dy)
    ang = np.arctan2(dy, dx)
    # 4 scalloped lobes of a Maltese cross + center medallion
    lobe = scale_r * (0.76 + 0.24 * np.cos(4.0 * ang) + 0.08 * np.cos(8.0 * ang))
    notch = np.abs(np.sin(2.0 * ang)) < 0.22
    outer = (r < lobe) & (~((r > scale_r * 0.72) & notch))
    inner = (r < lobe * 0.84) & (~((r > scale_r * 0.62) & notch))
    img[outer, :3] = [0.98, 0.80, 0.12]
    img[inner, :3] = [0.68, 0.03, 0.04]
    img[r < scale_r * 0.44, :3] = [0.98, 0.82, 0.16]
    img[r < scale_r * 0.36, :3] = [0.06, 0.11, 0.24]
    img[r < scale_r * 0.24, :3] = [0.96, 0.96, 0.98]


def _draw_star_of_life(img, cx, cy, radius, blue=(0.04, 0.26, 0.68)):
    """Draw an authentic 6-bar EMS Blue Star of Life with white staff & serpent silhouette."""
    h, w, _ = img.shape
    u = np.linspace(0.0, 1.0, w)[None, :]
    v = np.linspace(0.0, 1.0, h)[:, None]
    dx = (u - cx) * (w / h)
    dy = v - cy
    # White circular outline halo
    r = np.sqrt(dx * dx + dy * dy)
    star_white = np.zeros((h, w), dtype=bool)
    star_blue = np.zeros((h, w), dtype=bool)
    for deg in (0.0, 60.0, 120.0):
        th = math.radians(deg)
        c, s = math.cos(th), math.sin(th)
        px = dx * c + dy * s
        py = -dx * s + dy * c
        star_white |= (np.abs(px) < radius * 0.28) & (np.abs(py) < radius * 1.06)
        star_blue |= (np.abs(px) < radius * 0.22) & (np.abs(py) < radius * 0.98)
    img[star_white, :3] = [0.97, 0.98, 0.99]
    img[star_blue, :3] = blue
    # White Rod of Asclepius (vertical staff + S-wave serpent)
    staff = (np.abs(dx) < radius * 0.055) & (np.abs(dy) < radius * 0.72)
    serp = (np.abs(dx - radius * 0.12 * np.sin(dy / max(radius, 1e-4) * 7.5)) < radius * 0.045) & (np.abs(dy) < radius * 0.56)
    img[staff | serp, :3] = [0.98, 0.99, 1.0]


def make_c4_side_livery(name):
    """PF&R Chief 4 Command Rig red door & canopy side graphic with reflective gold/white stripe & Maltese cross."""
    w, h = 1024, 256
    u = np.linspace(0.0, 1.0, w)[None, :]
    v = np.linspace(0.0, 1.0, h)[:, None]
    img = np.ones((h, w, 4), dtype=np.float32)
    img[:, :, :3] = [0.74, 0.035, 0.035]

    # Reflective white/gold/black PF&R horizontal hockey-stick command stripe
    v1 = v[:, 0]
    img[(v1 > 0.17) & (v1 < 0.41), :, :3] = [0.05, 0.05, 0.05]
    img[(v1 > 0.19) & (v1 < 0.39), :, :3] = [0.98, 0.98, 0.99]
    img[(v1 > 0.225) & (v1 < 0.355), :, :3] = [0.98, 0.80, 0.10]

    # PF&R Maltese Cross on cab door
    _draw_maltese_cross(img, 0.17, 0.69, 0.21)

    txt = _render_text_layer(w, h, [
        ("PORTLAND FIRE & RESCUE", 0.56, 0.79, 44, (0.99, 0.86, 0.18, 1.0), FONT_NARROW, 0.62),
        ("CHIEF 4", 0.56, 0.55, 76, (0.99, 0.99, 0.99, 1.0), FONT_IMPACT, 0.44),
        ("BATTALION 4 COMMAND  •  FMA 09", 0.56, 0.09, 24, (0.99, 0.94, 0.68, 1.0), FONT_BOLD, 0.62),
    ])
    img = _alpha_composite(img, txt)
    return _packed_image(name, img, srgb=True)


def make_c4_rear_chevron(name):
    """NFPA 1901 red & reflective gold rear safety chevrons for Chief C4 rear pillars & tailgate."""
    w, h = 512, 256
    u = np.linspace(0.0, 1.0, w)[None, :]
    v = np.linspace(0.0, 1.0, h)[:, None]
    img = np.ones((h, w, 4), dtype=np.float32)
    img[:, :, :3] = [0.74, 0.035, 0.035]
    # Inverted-V 45-deg NFPA safety chevrons
    phase = (np.abs(u - 0.5) * 8.0 + v * 4.0) % 1.0
    img[phase < 0.48, :3] = [0.98, 0.80, 0.06]
    # Center nameplate band
    band = (np.abs(u - 0.5) < 0.30) & (v > 0.32) & (v < 0.70)
    img[band, :3] = [0.68, 0.03, 0.03]
    txt = _render_text_layer(w, h, [
        ("CHIEF 4", 0.50, 0.56, 48, (0.99, 0.99, 0.99, 1.0), FONT_IMPACT, 0.52),
        ("PORTLAND FIRE", 0.50, 0.39, 20, (0.99, 0.86, 0.16, 1.0), FONT_BOLD, 0.50),
    ])
    img = _alpha_composite(img, txt)
    return _packed_image(name, img, srgb=True)


def make_c4_command_board(name):
    """Tilted dry-erase PF&R FMA 09 Tactical Command Whiteboard texture."""
    w, h = 512, 384
    u = np.linspace(0.0, 1.0, w)[None, :]
    v = np.linspace(0.0, 1.0, h)[:, None]
    img = np.ones((h, w, 4), dtype=np.float32)
    # Crisp glossy dry-erase whiteboard surface
    img[:, :, :3] = [0.95, 0.96, 0.97]
    # PF&R Red header banner
    img[v[:, 0] > 0.82, :, :3] = [0.72, 0.05, 0.06]
    # Tactical grid lines
    for gy in (0.82, 0.66, 0.50, 0.34, 0.18):
        img[np.abs(v[:, 0] - gy) < 0.006, :, :3] = [0.18, 0.24, 0.34]
    for gx in (0.34, 0.67):
        img[(np.abs(u[0, :] - gx) < 0.005)[None, :] & (v < 0.82), :3] = [0.22, 0.28, 0.38]
    # Outer aluminum frame rim
    border = (u < 0.025) | (u > 0.975) | (v < 0.03) | (v > 0.97)
    img[border, :3] = [0.55, 0.58, 0.62]

    txt = _render_text_layer(w, h, [
        ("PF&R FMA 09 — BATTALION 4 COMMAND", 0.50, 0.90, 24, (1.0, 0.98, 0.92, 1.0), FONT_BOLD, 0.92),
        ("ST9 / E9", 0.18, 0.74, 24, (0.76, 0.06, 0.06, 1.0), FONT_BLACK, 0.28),
        ("C4 — IC", 0.50, 0.74, 24, (0.06, 0.18, 0.56, 1.0), FONT_BLACK, 0.28),
        ("OPS 1 / TAC 2", 0.83, 0.74, 22, (0.08, 0.42, 0.16, 1.0), FONT_BOLD, 0.28),
        ("ATTACK: E9", 0.18, 0.58, 18, (0.10, 0.12, 0.16, 1.0), FONT_BOLD, 0.28),
        ("WATER: 5\" LDH", 0.50, 0.58, 18, (0.06, 0.22, 0.62, 1.0), FONT_BOLD, 0.28),
        ("RIC / SAFETY", 0.83, 0.58, 18, (0.72, 0.08, 0.08, 1.0), FONT_BOLD, 0.28),
        ("AMR M309", 0.18, 0.42, 18, (0.08, 0.20, 0.52, 1.0), FONT_BOLD, 0.28),
        ("PPB TRAFFIC", 0.50, 0.42, 18, (0.08, 0.12, 0.22, 1.0), FONT_BOLD, 0.28),
        ("PAR: 4 / 4 OK", 0.83, 0.42, 18, (0.06, 0.46, 0.16, 1.0), FONT_BOLD, 0.28),
        ("DIV A: CHAVEZ", 0.18, 0.26, 16, (0.12, 0.14, 0.18, 1.0), FONT_NARROW, 0.28),
        ("VENT / ATTIC", 0.50, 0.26, 16, (0.70, 0.22, 0.04, 1.0), FONT_NARROW, 0.28),
        ("REHAB / SCBA", 0.83, 0.26, 16, (0.12, 0.14, 0.18, 1.0), FONT_NARROW, 0.28),
        ("PORTLAND FIRE STATION 9  •  1706 SE CESAR CHAVEZ BLVD", 0.50, 0.09, 15, (0.16, 0.20, 0.26, 1.0), FONT_BOLD, 0.90),
    ])
    img = _alpha_composite(img, txt)
    return _packed_image(name, img, srgb=True)


def make_lifepak_screen(name):
    """Yellow Lifepak 15 cardiac monitor ECG screen texture."""
    w, h = 256, 192
    u = np.linspace(0.0, 1.0, w)[None, :]
    v = np.linspace(0.0, 1.0, h)[:, None]
    img = np.ones((h, w, 4), dtype=np.float32)
    img[:, :, :3] = [0.02, 0.04, 0.05]
    # Green ECG QRS sinus wave
    x = (u[0, :] * 3.0) % 1.0
    ecg = (
        0.58
        + 0.04 * np.exp(-((x - 0.20) / 0.04) ** 2)
        - 0.06 * np.exp(-((x - 0.36) / 0.015) ** 2)
        + 0.22 * np.exp(-((x - 0.40) / 0.016) ** 2)
        - 0.08 * np.exp(-((x - 0.44) / 0.016) ** 2)
        + 0.07 * np.exp(-((x - 0.62) / 0.06) ** 2)
    )
    mask_ecg = np.abs(v - ecg[None, :]) < 0.016
    img[mask_ecg, :3] = [0.10, 0.98, 0.26]
    # Cyan SpO2 pleth wave below
    spo2 = 0.28 + 0.06 * np.sin(u[0, :] * TAU * 3.0) + 0.02 * np.sin(u[0, :] * TAU * 6.0)
    img[np.abs(v - spo2[None, :]) < 0.014, :3] = [0.12, 0.82, 0.98]
    txt = _render_text_layer(w, h, [
        ("HR 78", 0.84, 0.82, 24, (0.12, 1.0, 0.30, 1.0), FONT_BOLD, 0.28),
        ("SpO2 99%", 0.82, 0.34, 18, (0.14, 0.86, 1.0, 1.0), FONT_BOLD, 0.32),
        ("LIFEPAK 15", 0.22, 0.88, 15, (0.98, 0.86, 0.14, 1.0), FONT_BOLD, 0.38),
    ])
    img = _alpha_composite(img, txt)
    return _packed_image(name, img, srgb=True)


def make_scott_cylinder_wrap(name):
    """3M Scott Air-Pak 4500 PSI black carbon-wrapped cylinder with yellow Scott band."""
    w, h = 512, 256
    y, x = np.mgrid[0:h, 0:w]
    v = (y + 0.5) / h
    twill = ((x // 6 + y // 6) % 4) < 2
    img = np.ones((h, w, 4), dtype=np.float32)
    img[:, :, :3] = np.where(twill[..., None], [0.14, 0.15, 0.17], [0.06, 0.065, 0.075])
    yel = (v > 0.28) & (v < 0.76)
    img[yel, :3] = [0.96, 0.76, 0.05]
    refl = (np.abs(v - 0.31) < 0.022) | (np.abs(v - 0.73) < 0.022)
    img[refl, :3] = [0.88, 0.90, 0.92]
    txt = _render_text_layer(w, h, [
        ("3M SCOTT", 0.50, 0.60, 34, (0.05, 0.05, 0.06, 1.0), FONT_BLACK, 0.42),
        ("4500 PSI", 0.50, 0.42, 28, (0.76, 0.05, 0.05, 1.0), FONT_BOLD, 0.36),
    ])
    img = _alpha_composite(img, txt)
    return _packed_image(name, img, srgb=True)


def make_amr_side_livery(name):
    """Authentic AMR Multnomah County Type III Ambulance box side graphics."""
    w, h = 1024, 512
    u = np.linspace(0.0, 1.0, w)[None, :]
    v = np.linspace(0.0, 1.0, h)[:, None]
    img = np.ones((h, w, 4), dtype=np.float32)
    img[:, :, :3] = [0.95, 0.96, 0.97]

    # Sweeping AMR Red / Navy-Blue / Gold reflective striping
    swoosh = 0.36 + 0.08 * np.sin(u * PI * 1.15 - 0.3)
    navy_band = (v > swoosh - 0.08) & (v < swoosh + 0.04)
    red_band = (v >= swoosh + 0.04) & (v < swoosh + 0.13)
    gold_top = (v >= swoosh + 0.13) & (v < swoosh + 0.155)
    gold_bot = (v > swoosh - 0.105) & (v <= swoosh - 0.08)
    img[navy_band, :3] = [0.04, 0.12, 0.34]
    img[red_band, :3] = [0.80, 0.06, 0.08]
    img[gold_top | gold_bot, :3] = [0.94, 0.74, 0.12]

    # Lower navy rocker accent
    img[v[:, 0] < 0.08, :, :3] = [0.05, 0.13, 0.34]

    # Blue Star of Life emblem on rear panel
    _draw_star_of_life(img, 0.80, 0.72, 0.21)

    txt = _render_text_layer(w, h, [
        ("AMR", 0.28, 0.76, 128, (0.04, 0.14, 0.42, 1.0), FONT_IMPACT, 0.34),
        ("MEDIC 309", 0.28, 0.57, 46, (0.80, 0.06, 0.08, 1.0), FONT_BLACK, 0.36),
        ("MULTNOMAH COUNTY 911", 0.46, 0.39, 36, (0.98, 0.99, 1.0, 1.0), FONT_BOLD, 0.64),
        ("AMERICAN MEDICAL RESPONSE  •  PARAMEDIC ALS", 0.48, 0.19, 24, (0.06, 0.14, 0.34, 1.0), FONT_NARROW, 0.78),
    ])
    img = _alpha_composite(img, txt)
    return _packed_image(name, img, srgb=True)


def make_amr_rear_chevrons(name):
    """High-visibility AMR red/white diagonal rear safety chevrons + MEDIC 309 + Star of Life."""
    w, h = 512, 512
    u = np.linspace(0.0, 1.0, w)[None, :]
    v = np.linspace(0.0, 1.0, h)[:, None]
    img = np.ones((h, w, 4), dtype=np.float32)
    img[:, :, :3] = [0.96, 0.96, 0.97]
    # Red & white alternating diagonal chevrons across lower 58%
    phase = (np.abs(u - 0.5) * 9.0 + v * 5.0) % 1.0
    lower = v < 0.58
    img[lower & (phase < 0.50), :3] = [0.84, 0.05, 0.06]
    # Navy & gold header band above rear doors
    img[(v[:, 0] > 0.84) & (v[:, 0] < 0.96), :, :3] = [0.04, 0.13, 0.34]
    img[(v[:, 0] >= 0.81) & (v[:, 0] <= 0.84), :, :3] = [0.94, 0.74, 0.12]
    # Center white door badge box
    box = (np.abs(u - 0.5) < 0.36) & (v > 0.58) & (v < 0.81)
    img[box, :3] = [0.96, 0.97, 0.98]
    _draw_star_of_life(img, 0.18, 0.70, 0.09)
    _draw_star_of_life(img, 0.82, 0.70, 0.09)
    txt = _render_text_layer(w, h, [
        ("AMR  •  MEDIC 309", 0.50, 0.90, 34, (0.99, 0.99, 1.0, 1.0), FONT_BOLD, 0.86),
        ("MULTNOMAH COUNTY", 0.50, 0.73, 24, (0.04, 0.14, 0.40, 1.0), FONT_BOLD, 0.56),
        ("EMERGENCY — STAY BACK", 0.50, 0.63, 20, (0.82, 0.05, 0.06, 1.0), FONT_NARROW, 0.58),
    ])
    img = _alpha_composite(img, txt)
    return _packed_image(name, img, srgb=True)


def make_amr_front_header(name):
    """Over-cab front brow 'AMBULANCE' graphic."""
    w, h = 512, 128
    img = np.ones((h, w, 4), dtype=np.float32)
    img[:, :, :3] = [0.95, 0.96, 0.97]
    v = np.linspace(0.0, 1.0, h)
    img[(v < 0.12) | (v > 0.88), :, :3] = [0.80, 0.06, 0.08]
    txt = _render_text_layer(w, h, [
        ("AMBULANCE", 0.50, 0.50, 62, (0.82, 0.05, 0.06, 1.0), FONT_IMPACT, 0.86),
    ])
    img = _alpha_composite(img, txt)
    return _packed_image(name, img, srgb=True)


def make_pfr_patch_tex(name):
    """PF&R shoulder sleeve patch (navy/gold/red Maltese cross + PORTLAND FIRE)."""
    w, h = 256, 256
    u = np.linspace(0.0, 1.0, w)[None, :]
    v = np.linspace(0.0, 1.0, h)[:, None]
    img = np.ones((h, w, 4), dtype=np.float32)
    img[:, :, :3] = [0.05, 0.09, 0.20]
    border = (u < 0.06) | (u > 0.94) | (v < 0.06) | (v > 0.94)
    img[border, :3] = [0.92, 0.74, 0.16]
    _draw_maltese_cross(img, 0.50, 0.44, 0.30)
    txt = _render_text_layer(w, h, [
        ("PORTLAND", 0.50, 0.84, 34, (0.98, 0.82, 0.18, 1.0), FONT_BOLD, 0.82),
        ("FIRE", 0.50, 0.14, 30, (0.98, 0.98, 0.98, 1.0), FONT_BLACK, 0.56),
    ])
    img = _alpha_composite(img, txt)
    return _packed_image(name, img, srgb=True)


def make_helmet_shield_tex(name, rank="firefighter"):
    """Rank-specific Cairns helmet leather front shield texture."""
    w, h = 256, 256
    u = np.linspace(0.0, 1.0, w)[None, :]
    v = np.linspace(0.0, 1.0, h)[:, None]
    img = np.ones((h, w, 4), dtype=np.float32)
    if rank == "chief":
        bg = [0.93, 0.94, 0.96]
        ribbon = [0.06, 0.10, 0.20]
        num_col = (0.78, 0.60, 0.08, 1.0)
        top_txt, mid_txt, bot_txt = "PORTLAND", "C4", "CHIEF"
    elif rank == "officer":
        bg = [0.68, 0.04, 0.05]
        ribbon = [0.06, 0.06, 0.07]
        num_col = (0.98, 0.82, 0.16, 1.0)
        top_txt, mid_txt, bot_txt = "CAPT", "9", "PF&R"
    else:
        bg = [0.66, 0.05, 0.06]
        ribbon = [0.06, 0.06, 0.07]
        num_col = (0.98, 0.82, 0.18, 1.0)
        top_txt, mid_txt, bot_txt = "PORTLAND", "9", "FIRE"
    img[:, :, :3] = bg
    img[(v[:, 0] > 0.74) & (v[:, 0] < 0.90), :, :3] = ribbon
    img[(v[:, 0] > 0.08) & (v[:, 0] < 0.24), :, :3] = ribbon
    border = (u < 0.05) | (u > 0.95) | (v < 0.04) | (v > 0.96)
    img[border, :3] = [0.92, 0.74, 0.16]
    txt = _render_text_layer(w, h, [
        (top_txt, 0.50, 0.82, 34, (0.98, 0.84, 0.22, 1.0), FONT_BOLD, 0.82),
        (mid_txt, 0.50, 0.49, 108, num_col, FONT_IMPACT, 0.72),
        (bot_txt, 0.50, 0.16, 32, (0.98, 0.84, 0.22, 1.0), FONT_BOLD, 0.74),
    ])
    img = _alpha_composite(img, txt)
    return _packed_image(name, img, srgb=True)


def make_opaque_glass_mat():
    """MANDATORY opaque glossy dark automotive privacy glass (NEVER transparent X-ray!)."""
    return _pbr_mat(
        "GlassTinted",
        color=(0.022, 0.032, 0.044),
        metallic=0.22,
        roughness=0.045,
        coat=1.0,
        coat_rough=0.02,
        alpha=1.0,
        backface_cull=True,
    )


# =============================================================================
# 2. CLEAN MULTI-MATERIAL BMESH BUILDER
# =============================================================================

class MeshBuilder:
    def __init__(self, name, mats):
        self.name = name
        self.mats = mats
        self.mat_names = list(mats.keys())
        self.mat_idx = {k: i for i, k in enumerate(self.mat_names)}
        self.bm = bmesh.new()
        self.uv_layer = self.bm.loops.layers.uv.new("UVMap")

    def m(self, mat_name):
        return self.mat_idx[mat_name]

    def add_quad(self, p0, p1, p2, p3, mat_name, smooth=False, uvs=None):
        vs = [self.bm.verts.new(p) for p in (p0, p1, p2, p3)]
        try:
            f = self.bm.faces.new(vs)
        except ValueError:
            return None
        f.material_index = self.m(mat_name)
        f.smooth = smooth
        if uvs:
            for lp, uv in zip(f.loops, uvs):
                lp[self.uv_layer].uv = uv
        return f

    def add_box(self, center, size, mat_name, rot=(0.0, 0.0, 0.0), bevel=0.0, smooth=False):
        xf = (
            Matrix.Translation(Vector(center))
            @ Matrix.Rotation(rot[2], 4, "Z")
            @ Matrix.Rotation(rot[1], 4, "Y")
            @ Matrix.Rotation(rot[0], 4, "X")
        )
        res = bmesh.ops.create_cube(self.bm, size=1.0)
        verts = res["verts"]
        bmesh.ops.transform(self.bm, matrix=xf @ Matrix.Diagonal((*size, 1.0)), verts=verts)
        faces = list({f for v in verts for f in v.link_faces})
        if bevel > 0.0:
            edges = list({e for f in faces for e in f.edges})
            bev = bmesh.ops.bevel(
                self.bm, geom=edges, offset=bevel, offset_type="OFFSET",
                segments=1, profile=0.5, affect="EDGES", clamp_overlap=True,
            )
            faces = [f for f in (set(faces) | set(bev["faces"])) if f.is_valid]
        mi = self.m(mat_name)
        for f in faces:
            f.material_index = mi
            f.smooth = smooth
        return faces

    def add_cyl(self, center, radius, depth, segs, mat_name, axis="Z", rot=(0.0, 0.0, 0.0), r2=None, cap=True, smooth=True):
        res = bmesh.ops.create_cone(
            self.bm, cap_ends=cap, cap_tris=False, segments=segs,
            radius1=radius, radius2=radius if r2 is None else r2, depth=depth,
        )
        verts = res["verts"]
        if axis == "X":
            base_rot = Matrix.Rotation(PI * 0.5, 4, "Y")
        elif axis == "Y":
            base_rot = Matrix.Rotation(PI * 0.5, 4, "X")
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

    def add_tube(self, p0, p1, radius, mat_name, segs=8, cap=True):
        v0, v1 = Vector(p0), Vector(p1)
        d = v1 - v0
        length = d.length
        if length < 1e-5:
            return []
        q = Vector((0, 0, 1)).rotation_difference(d.normalized())
        res = bmesh.ops.create_cone(
            self.bm, cap_ends=cap, cap_tris=False, segments=segs,
            radius1=radius, radius2=radius, depth=length,
        )
        verts = res["verts"]
        bmesh.ops.transform(self.bm, matrix=Matrix.Translation((v0 + v1) * 0.5) @ q.to_matrix().to_4x4(), verts=verts)
        faces = list({f for v in verts for f in v.link_faces})
        mi = self.m(mat_name)
        for f in faces:
            f.material_index = mi
            f.smooth = True
        return faces

    def add_sphere(self, center, rx, ry, rz, segs, rings, mat_name, smooth=True):
        res = bmesh.ops.create_uvsphere(self.bm, u_segments=segs, v_segments=rings, radius=1.0)
        verts = res["verts"]
        xf = Matrix.Translation(Vector(center)) @ Matrix.Diagonal((rx, ry, rz, 1.0))
        bmesh.ops.transform(self.bm, matrix=xf, verts=verts)
        faces = list({f for v in verts for f in v.link_faces})
        mi = self.m(mat_name)
        for f in faces:
            f.material_index = mi
            f.smooth = smooth
        return faces

    def add_wheel(self, cx, cy, r_tire, width, side=1, segs=18, rim_style="truck"):
        """Sculpted tire + recessed alloy rim + lug hub touching exact Z = 0.000."""
        cz = r_tire
        hw = width * 0.5
        r_rim = r_tire * (0.56 if rim_style == "truck" else 0.54)
        profile = [
            (-hw * 0.86, r_rim * 0.96),
            (-hw * 1.00, r_rim + (r_tire - r_rim) * 0.52),
            (-hw * 0.88, r_tire * 0.99),
            (-hw * 0.50, r_tire),
            ( hw * 0.50, r_tire),
            ( hw * 0.88, r_tire * 0.99),
            ( hw * 1.00, r_rim + (r_tire - r_rim) * 0.52),
            ( hw * 0.86, r_rim * 0.96),
        ]
        rings = []
        for x_off, rad in profile:
            ring = []
            for k in range(segs):
                ang = -PI * 0.5 + TAU * k / segs
                ring.append(self.bm.verts.new((cx + side * x_off, cy + rad * math.cos(ang), cz + rad * math.sin(ang))))
            rings.append(ring)
        mi_t = self.m("TireRubber")
        tfaces = []
        for i in range(len(rings) - 1):
            r0, r1 = rings[i], rings[i + 1]
            for k in range(segs):
                kn = (k + 1) % segs
                q = (r0[k], r1[k], r1[kn], r0[kn]) if side > 0 else (r0[k], r0[kn], r1[kn], r1[k])
                try:
                    f = self.bm.faces.new(q)
                    f.material_index = mi_t
                    f.smooth = True
                    tfaces.append(f)
                except ValueError:
                    pass
        bmesh.ops.recalc_face_normals(self.bm, faces=tfaces)
        # Inner drum & outer alloy rim face + center hub + 6/8 spoke slots
        self.add_cyl((cx - side * hw * 0.25, cy, cz), r_rim * 0.96, width * 0.65, segs, "InteriorDark", axis="X")
        self.add_cyl((cx + side * hw * 0.42, cy, cz), r_rim * 0.98, width * 0.22, segs, "WheelAlloy", axis="X")
        self.add_cyl((cx + side * hw * 0.55, cy, cz), r_rim * 0.34, width * 0.16, 12, "ChromeTrim", axis="X")
        n_spokes = 6 if rim_style == "truck" else 8
        for k in range(n_spokes):
            a = TAU * k / n_spokes
            py = cy + r_rim * 0.62 * math.cos(a)
            pz = cz + r_rim * 0.62 * math.sin(a)
            self.add_cyl((cx + side * hw * 0.56, py, pz), r_rim * 0.11, 0.03, 6, "InteriorDark", axis="X")

    def add_plate(self, center, facing="-Y", w=0.31, h=0.155):
        cx, cy, cz = center
        hw, hh = w * 0.5, h * 0.5
        if facing == "+Y":
            self.add_quad((cx + hw, cy, cz - hh), (cx - hw, cy, cz - hh),
                          (cx - hw, cy, cz + hh), (cx + hw, cy, cz + hh),
                          "LicensePlate", smooth=False, uvs=[(0, 0), (1, 0), (1, 1), (0, 1)])
        else:
            self.add_quad((cx - hw, cy, cz - hh), (cx + hw, cy, cz - hh),
                          (cx + hw, cy, cz + hh), (cx - hw, cy, cz + hh),
                          "LicensePlate", smooth=False, uvs=[(0, 0), (1, 0), (1, 1), (0, 1)])

    def add_side_panel(self, x_pos, y0, y1, z0, z1, mat_name, side=1):
        """UV-mapped side graphic quad with exact outward normal (+X or -X) and L->R text."""
        if side > 0:
            # Facing +X: viewer left is y0 (-Y), right is y1 (+Y); (+Y) x (+Z) = +X outward!
            self.add_quad((x_pos, y0, z0), (x_pos, y1, z0), (x_pos, y1, z1), (x_pos, y0, z1),
                          mat_name, smooth=False, uvs=[(0, 0), (1, 0), (1, 1), (0, 1)])
        else:
            # Facing -X: viewer left is y1 (+Y), right is y0 (-Y); (-Y) x (+Z) = -X outward!
            self.add_quad((x_pos, y1, z0), (x_pos, y0, z0), (x_pos, y0, z1), (x_pos, y1, z1),
                          mat_name, smooth=False, uvs=[(0, 0), (1, 0), (1, 1), (0, 1)])

    def add_grid(self, pts, mat_name, uvs=None, closed=False, out_center=None, cap0=False, cap1=False, smooth=True):
        rows, cols = len(pts), len(pts[0])
        mi = self.m(mat_name)
        vs = [[self.bm.verts.new(p) for p in row] for row in pts]
        faces = []
        for i in range(rows - 1):
            for j in range(cols if closed else cols - 1):
                j1 = (j + 1) % cols
                try:
                    f = self.bm.faces.new((vs[i][j], vs[i][j1], vs[i + 1][j1], vs[i + 1][j]))
                    if uvs is not None:
                        for lp, uv in zip(f.loops, (uvs[i][j], uvs[i][j + 1], uvs[i + 1][j + 1], uvs[i + 1][j])):
                            lp[self.uv_layer].uv = uv
                    faces.append(f)
                except ValueError:
                    pass
        for flag, row in ((cap0, vs[0]), (cap1, vs[-1])):
            if flag:
                c = self.bm.verts.new(sum((v.co for v in row), Vector()) / cols)
                for j in range(cols):
                    a, b = (j, (j + 1) % cols) if row is vs[-1] else ((j + 1) % cols, j)
                    try:
                        f = self.bm.faces.new((row[a], row[b], c))
                        faces.append(f)
                    except ValueError:
                        pass
        vote = 0.0
        for f in faces:
            f.material_index = mi
            f.smooth = smooth
            f.normal_update()
            if out_center is not None:
                c = f.calc_center_median()
                o = out_center(c) if callable(out_center) else (c - Vector(out_center))
                if o.length > 1e-6:
                    vote += f.normal.dot(o.normalized()) * f.calc_area()
        if out_center is not None and vote < 0:
            bmesh.ops.reverse_faces(self.bm, faces=faces)
        return faces

    def finalize_vehicle(self, target_dims=None, sharp_angle_deg=38.0):
        """Center X=0, Y=0, ground exact min_z=0.000, micro-fit target_dims=(L,W,H), weighted normals."""
        bmesh.ops.triangulate(self.bm, faces=[f for f in self.bm.faces if len(f.verts) > 4])
        self.bm.normal_update()
        sharp_rad = math.radians(sharp_angle_deg)
        for e in self.bm.edges:
            if len(e.link_faces) == 2:
                f0, f1 = e.link_faces[0], e.link_faces[1]
                e.smooth = f0.smooth and f1.smooth and f0.material_index == f1.material_index and (e.calc_face_angle(0.0) < sharp_rad)
            else:
                e.smooth = False
        self.bm.verts.ensure_lookup_table()
        xs = [v.co.x for v in self.bm.verts]
        ys = [v.co.y for v in self.bm.verts]
        zs = [v.co.z for v in self.bm.verts]
        cx, cy, z0 = 0.5 * (min(xs) + max(xs)), 0.5 * (min(ys) + max(ys)), min(zs)
        for v in self.bm.verts:
            v.co.x -= cx
            v.co.y -= cy
            v.co.z -= z0
        if target_dims is not None:
            tL, tW, tH = target_dims
            curW = max(v.co.x for v in self.bm.verts) - min(v.co.x for v in self.bm.verts)
            curL = max(v.co.y for v in self.bm.verts) - min(v.co.y for v in self.bm.verts)
            curH = max(v.co.z for v in self.bm.verts) - min(v.co.z for v in self.bm.verts)
            sx, sy, sz = tW / max(curW, 1e-4), tL / max(curL, 1e-4), tH / max(curH, 1e-4)
            for v in self.bm.verts:
                v.co.x *= sx
                v.co.y *= sy
                v.co.z *= sz
                if abs(v.co.z) < 1e-5:
                    v.co.z = 0.0
        me = bpy.data.meshes.new(self.name)
        self.bm.to_mesh(me)
        self.bm.free()
        for mn in self.mat_names:
            me.materials.append(self.mats[mn])
        ob = bpy.data.objects.new(self.name, me)
        bpy.context.scene.collection.objects.link(ob)
        wn = ob.modifiers.new("WeightedNormal", "WEIGHTED_NORMAL")
        wn.keep_sharp = True
        wn.weight = 50
        return ob

    def finalize_part(self, pivot, location=None, sharp_angle_deg=55.0):
        """Shift vertices into joint-local space relative to `pivot` and place object at `location`."""
        bmesh.ops.triangulate(self.bm, faces=[f for f in self.bm.faces if len(f.verts) > 3])
        self.bm.normal_update()
        sharp_rad = math.radians(sharp_angle_deg)
        for e in self.bm.edges:
            if len(e.link_faces) == 2:
                f0, f1 = e.link_faces[0], e.link_faces[1]
                e.smooth = f0.smooth and f1.smooth and f0.material_index == f1.material_index and (e.calc_face_angle(0.0) < sharp_rad)
            else:
                e.smooth = False
        piv = Vector(pivot)
        bmesh.ops.translate(self.bm, verts=self.bm.verts, vec=-piv)
        me = bpy.data.meshes.new(self.name)
        self.bm.to_mesh(me)
        self.bm.free()
        for mn in self.mat_names:
            me.materials.append(self.mats[mn])
        ob = bpy.data.objects.new(self.name, me)
        ob.location = Vector(location) if location is not None else piv
        bpy.context.scene.collection.objects.link(ob)
        return ob


def _export_glb(objects, dst_path, apply_mods=True):
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.object.select_all(action="DESELECT")
    for ob in objects:
        ob.select_set(True)
    bpy.context.view_layer.objects.active = objects[0]
    bpy.ops.export_scene.gltf(
        filepath=str(dst_path),
        export_format="GLB",
        use_selection=True,
        export_apply=apply_mods,
        export_yup=True,
        export_materials="EXPORT",
        export_animations=False,
        export_normals=True,
    )


def _verify_glb(path):
    """Re-import GLB in Blender to measure EXACT world bounds, min_y, tris, and GlassTinted alphaMode."""
    with open(path, "rb") as f:
        _magic, _ver, _len = struct.unpack("<4sII", f.read(12))
        clen, _ctype = struct.unpack("<I4s", f.read(8))
        gltf = json.loads(f.read(clen))
    glass_blend = False
    for m in gltf.get("materials", []):
        if m.get("name") == "GlassTinted" and m.get("alphaMode", "OPAQUE") != "OPAQUE":
            glass_blend = True

    _reset_scene()
    bpy.ops.import_scene.gltf(filepath=str(path))
    bpy.context.view_layer.update()
    obs = [o for o in bpy.data.objects if o.type == "MESH"]
    co = [o.matrix_world @ v.co for o in obs for v in o.data.vertices]
    # Blender coords after glTF import: X=Godot X, Y=Godot -Z, Z=Godot Y
    lo = [min(c[i] for c in co) for i in range(3)]
    hi = [max(c[i] for c in co) for i in range(3)]
    tris = sum(len(p.vertices) - 2 for o in obs for p in o.data.polygons)
    return {
        "W": hi[0] - lo[0],
        "L": hi[1] - lo[1],
        "H": hi[2] - lo[2],
        "min_y": lo[2],
        "tris": tris,
        "nodes": [o.name for o in obs],
        "mats": [m.get("name", "") for m in gltf.get("materials", [])],
        "glass_blend": glass_blend,
    }


# =============================================================================
# 3. ASSET #1: PF&R BATTALION CHIEF C4 COMMAND RIG (FORD F-350 CREW CAB + CANOPY)
#    Target: 5.95 m L x 2.08 m W x 2.15 m H (< 7,500 tris)
# =============================================================================

def build_chief_c4_truck():
    _reset_scene()
    plate_img = make_oregon_exempt_plate("Plate_C4", "E 90404")
    side_img = make_c4_side_livery("PFR_C4_Side")
    rear_img = make_c4_rear_chevron("PFR_C4_Rear")

    mats = {
        "BodyPaint": _pbr_mat("BodyPaint", (0.74, 0.035, 0.035), metallic=0.30, roughness=0.16, coat=0.95),
        "GlassTinted": make_opaque_glass_mat(),
        "TireRubber": _pbr_mat("TireRubber", (0.042, 0.044, 0.048), roughness=0.82),
        "WheelAlloy": _pbr_mat("WheelAlloy", (0.76, 0.78, 0.82), metallic=0.88, roughness=0.22, coat=0.25),
        "HeadlightGlow": _pbr_mat("HeadlightGlow", (0.98, 0.99, 1.0), roughness=0.08, coat=0.8, emission=(1.0, 0.97, 0.90), emission_strength=2.8),
        "TaillightRed": _pbr_mat("TaillightRed", (0.60, 0.02, 0.02), roughness=0.10, coat=0.85, emission=(0.90, 0.03, 0.02), emission_strength=1.8),
        "BrakeLight": _pbr_mat("BrakeLight", (0.76, 0.02, 0.02), roughness=0.10, coat=0.85, emission=(1.0, 0.04, 0.02), emission_strength=2.6),
        "ChromeTrim": _pbr_mat("ChromeTrim", (0.88, 0.90, 0.93), metallic=0.96, roughness=0.10),
        "LicensePlate": _pbr_mat("LicensePlate", (1.0, 1.0, 1.0), metallic=0.10, roughness=0.32, image=plate_img),
        "BodyCladding": _pbr_mat("BodyCladding", (0.06, 0.064, 0.070), metallic=0.08, roughness=0.56),
        "InteriorDark": _pbr_mat("InteriorDark", (0.035, 0.038, 0.042), roughness=0.86),
        "CanopyInterior": _pbr_mat("CanopyInterior", (0.14, 0.15, 0.16), metallic=0.25, roughness=0.68),
        "AmberMarker": _pbr_mat("AmberMarker", (0.98, 0.58, 0.04), roughness=0.12, emission=(1.0, 0.60, 0.05), emission_strength=2.6),
        "LightbarRed": _pbr_mat("LightbarRed", (0.88, 0.04, 0.04), roughness=0.08, coat=0.9, emission=(1.0, 0.06, 0.05), emission_strength=3.6),
        "LightbarWhite": _pbr_mat("LightbarWhite", (0.96, 0.98, 1.0), roughness=0.08, coat=0.9, emission=(1.0, 0.98, 0.94), emission_strength=3.2),
        "PFR_C4_SideDecal": _pbr_mat("PFR_C4_SideDecal", (1.0, 1.0, 1.0), metallic=0.15, roughness=0.20, coat=0.82, image=side_img),
        "PFR_C4_RearDecal": _pbr_mat("PFR_C4_RearDecal", (1.0, 1.0, 1.0), metallic=0.12, roughness=0.24, coat=0.70, image=rear_img),
    }

    b = MeshBuilder("PF_Chief_C4_F350", mats)

    # Coordinate frame: Y in [-2.975 .. +2.975] (5.95m L), X body half-width 0.96m (mirrors to ±1.04m = 2.08m W)
    # Z: tires r = 0.44m -> ground at 0.000; roof lightbar top at 2.15m.
    hw = 0.96
    y_fa, y_ra = 1.92, -1.78
    r_tire = 0.44

    # 1. Underbody heavy-duty steel frame rails + axle housings + fuel tank
    b.add_box((0.0, 0.05, 0.44), (1.36, 5.15, 0.18), "InteriorDark")
    b.add_cyl((0.0, y_fa, r_tire), 0.07, 1.56, 8, "InteriorDark", axis="X")
    b.add_cyl((0.0, y_ra, r_tire), 0.08, 1.56, 8, "InteriorDark", axis="X")

    # 2. Front Super Duty Hood, Fenders & Chrome Grille (+Y nose)
    # Hood block with subtle crown + beveled front nose
    b.add_box((0.0, 2.04, 1.04), (hw * 1.96, 1.68, 0.56), "BodyPaint", bevel=0.05, smooth=True)
    b.add_box((0.0, 2.02, 1.32), (hw * 1.78, 1.56, 0.12), "BodyPaint", bevel=0.03, smooth=True)
    # Lower front bumper & chrome valance
    b.add_box((0.0, 2.84, 0.56), (hw * 1.98, 0.24, 0.26), "ChromeTrim", bevel=0.03, smooth=True)
    b.add_box((0.0, 2.82, 0.38), (hw * 1.88, 0.20, 0.14), "BodyCladding", bevel=0.02)
    # Bold Ford F-350 Super Duty Twin-Bar Chrome Grille + dark honeycomb intake
    b.add_box((0.0, 2.86, 0.98), (1.28, 0.10, 0.50), "InteriorDark", bevel=0.02)
    for zg in (0.86, 1.10):
        b.add_box((0.0, 2.91, zg), (1.32, 0.05, 0.085), "ChromeTrim", bevel=0.012)
    # Grille surround chrome frame
    b.add_box((0.0, 2.88, 1.24), (1.38, 0.07, 0.055), "ChromeTrim", bevel=0.01)
    b.add_box((0.0, 2.88, 0.72), (1.38, 0.07, 0.055), "ChromeTrim", bevel=0.01)
    # Dual stacked Super Duty C-clamp LED headlamps + amber corner markers
    for sx in (-1, 1):
        b.add_box((sx * 0.78, 2.83, 1.00), (0.28, 0.12, 0.44), "HeadlightGlow", bevel=0.02)
        b.add_box((sx * 0.90, 2.75, 0.94), (0.06, 0.16, 0.18), "AmberMarker", bevel=0.01)
        # Black wheel-arch fender flares (front & rear)
        for yax in (y_fa, y_ra):
            for k in range(7):
                a = math.radians(15 + k * 25)
                py = yax + 0.51 * math.cos(a)
                pz = r_tire + 0.51 * math.sin(a)
                b.add_box((sx * (hw + 0.015), py, pz), (0.06, 0.22, 0.07), "BodyCladding", rot=(a - PI * 0.5, 0.0, 0.0), bevel=0.01)

    # 3. Heavy-Duty Chrome Push Bumper (Setina HD) + Dual Red/White Grille Strobes + Oregon Exempt Front Plate
    b.add_box((0.0, 2.95, 0.74), (0.98, 0.07, 0.065), "ChromeTrim", bevel=0.012)
    b.add_box((0.0, 2.95, 1.06), (0.96, 0.06, 0.055), "ChromeTrim", bevel=0.012)
    for sx in (-1, 1):
        b.add_box((sx * 0.46, 2.93, 0.86), (0.075, 0.14, 0.62), "BodyCladding", bevel=0.014)
        b.add_box((sx * 0.46, 2.99, 0.86), (0.055, 0.04, 0.54), "BodyCladding")  # rubber push pad
        # Red & white LED grille emergency strobes mounted on push bar
        b.add_box((sx * 0.26, 2.97, 1.11), (0.14, 0.045, 0.045), "LightbarRed" if sx < 0 else "LightbarWhite", bevel=0.008)
        # Front chrome tow hooks
        b.add_box((sx * 0.54, 2.94, 0.48), (0.06, 0.12, 0.06), "ChromeTrim", bevel=0.01)
    b.add_plate((0.0, 2.975, 0.56), facing="+Y")

    # 4. 4-Door Crew Cab Body + Sloped Windshield + Opaque Privacy Glass Windows
    # Lower crew cab body (Y in [-0.62 .. +1.24])
    b.add_box((0.0, 0.31, 0.90), (hw * 1.98, 1.88, 0.84), "BodyPaint", bevel=0.04, smooth=True)
    # Crew cab greenhouse (Y in [-0.60 .. +1.22], Z in [1.30 .. 1.96])
    # Sculpted cab roof
    b.add_box((0.0, 0.18, 1.92), (hw * 1.72, 1.54, 0.10), "BodyPaint", bevel=0.035, smooth=True)
    # Sloped front windshield (opaque glossy dark GlassTinted! Outward normal +Y/+Z)
    b.add_quad((0.82, 1.24, 1.32), (-0.82, 1.24, 1.32), (-0.78, 0.86, 1.89), (0.78, 0.86, 1.89), "GlassTinted", smooth=True)
    # A-pillars, B-pillars, C-pillars framing cab windows
    for sx in (-1, 1):
        b.add_tube((sx * 0.85, 1.24, 1.30), (sx * 0.80, 0.86, 1.91), 0.042, "BodyPaint", segs=6)
        b.add_tube((sx * 0.86, 0.24, 1.30), (sx * 0.82, 0.24, 1.91), 0.040, "BodyCladding", segs=6)
        b.add_tube((sx * 0.86, -0.56, 1.30), (sx * 0.82, -0.56, 1.91), 0.055, "BodyPaint", segs=6)
        # Side opaque privacy glass panes (exact outward normal +X / -X!)
        x_g = sx * 0.87
        x_gt = sx * 0.83
        if sx > 0:
            b.add_quad((x_g, -0.52, 1.33), (x_g, 1.18, 1.33), (x_gt, 0.84, 1.88), (x_gt, -0.52, 1.88), "GlassTinted", smooth=False)
        else:
            b.add_quad((x_g, 1.18, 1.33), (x_g, -0.52, 1.33), (x_gt, -0.52, 1.88), (x_gt, 0.84, 1.88), "GlassTinted", smooth=False)
        # Cab rear backwall dark bulkhead
        b.add_box((0.0, -0.58, 1.60), (hw * 1.68, 0.08, 0.62), "BodyPaint", bevel=0.02)
        # Door handles (front & rear crew doors)
        for yd in (0.36, -0.34):
            b.add_box((sx * (hw + 0.015), yd, 1.14), (0.032, 0.16, 0.038), "BodyCladding", bevel=0.008)
        # Heavy-duty Ford Super Duty twin-arm towing mirrors (reach to ±1.04m = exact 2.08m!)
        for dz in (-0.08, 0.08):
            b.add_tube((sx * 0.88, 0.94, 1.44 + dz), (sx * 1.01, 0.98, 1.44 + dz), 0.014, "BodyCladding", segs=6)
        b.add_box((sx * 1.01, 0.98, 1.44), (0.06, 0.09, 0.27), "BodyCladding", bevel=0.012)
        b.add_box((sx * 1.01, 0.934, 1.44), (0.048, 0.01, 0.24), "ChromeTrim")
        # Heavy-duty tubular black/chrome side running boards
        b.add_box((sx * (hw + 0.03), 0.30, 0.42), (0.14, 2.02, 0.065), "BodyCladding", bevel=0.012)
        b.add_box((sx * (hw + 0.085), 0.30, 0.42), (0.03, 1.96, 0.048), "ChromeTrim", bevel=0.008)

    # 5 Amber Ford Super Duty cab roof clearance marker lights
    for xm in (-0.64, -0.24, 0.0, 0.24, 0.64):
        b.add_box((xm, 0.84, 1.97), (0.075, 0.055, 0.032), "AmberMarker", bevel=0.008)

    # 5. Roof Whelen Liberty II Low-Profile Red/White LED Lightbar + Radio Whip Antennas
    b.add_box((0.0, 0.44, 2.05), (1.36, 0.28, 0.11), "BodyCladding", bevel=0.02)
    for sx in (-1, 1):
        b.add_box((sx * 0.56, 0.44, 2.05), (0.24, 0.29, 0.095), "LightbarRed", bevel=0.015)
        b.add_box((sx * 0.30, 0.44, 2.05), (0.20, 0.29, 0.090), "LightbarWhite", bevel=0.012)
        b.add_box((sx * 0.10, 0.44, 2.05), (0.16, 0.29, 0.090), "LightbarRed", bevel=0.012)
        # Mounting feet
        b.add_box((sx * 0.62, 0.44, 1.97), (0.08, 0.16, 0.08), "BodyCladding")
    # Dual PF&R VHF/800MHz command antennas on canopy roof
    for xa, ya in ((-0.52, -0.95), (0.52, -0.95)):
        b.add_cyl((xa, ya, 2.06), 0.025, 0.05, 8, "BodyCladding")
        b.add_cyl((xa, ya, 2.11), 0.006, 0.08, 6, "ChromeTrim")

    # 6. HOLLOW PICKUP BED + MATCHING RED HIGH-PROFILE COMMERCIAL CANOPY WITH OPEN REAR LIFTGATE FRAMING!
    # Bed spans Y in [-2.90 .. -0.64] (2.26m deep), inner clear cavity X in [-0.82 .. +0.82], Z in [0.76 .. 1.88]!
    # Bed floor slab (top at Z = 0.76 so v11_chief_c4_tray.glb sits flush on steel rails at Z = 0.78!)
    b.add_box((0.0, -1.77, 0.66), (hw * 1.94, 2.24, 0.20), "CanopyInterior")
    # Twin steel Extendobed slide-rail guides along the bed floor
    for sx in (-1, 1):
        b.add_box((sx * 0.68, -1.78, 0.77), (0.07, 2.14, 0.024), "ChromeTrim")
    # Left & right exterior pickup bed walls (hollow inside!)
    for sx in (-1, 1):
        b.add_box((sx * (hw - 0.07), -1.77, 0.98), (0.14, 2.24, 0.74), "BodyPaint", bevel=0.03, smooth=True)
        # Inner dark bed liner wall
        b.add_box((sx * 0.83, -1.77, 1.04), (0.03, 2.18, 0.56), "CanopyInterior")
        # High-profile commercial canopy side walls (Z in [1.34 .. 1.98], subtle inward taper)
        b.add_box((sx * (hw - 0.09), -1.77, 1.66), (0.10, 2.22, 0.66), "BodyPaint", bevel=0.025, smooth=True)
        # Commercial side flip-up toolbox door outline + tinted canopy window + chrome T-handle!
        b.add_box((sx * (hw - 0.035), -1.74, 1.64), (0.02, 1.68, 0.46), "BodyCladding", bevel=0.008)
        b.add_box((sx * (hw - 0.028), -1.74, 1.66), (0.015, 1.56, 0.36), "GlassTinted")
        b.add_box((sx * (hw - 0.022), -1.74, 1.44), (0.028, 0.14, 0.035), "ChromeTrim", bevel=0.006)
        # Rear corner canopy frame pillars (OPEN framing at Y = -2.88!)
        b.add_box((sx * (hw - 0.09), -2.85, 1.38), (0.14, 0.12, 1.24), "BodyPaint", bevel=0.02)
        # Rear vertical F-350 LED taillights
        b.add_box((sx * (hw - 0.06), -2.90, 1.02), (0.12, 0.07, 0.44), "TaillightRed", bevel=0.015)
        b.add_box((sx * (hw - 0.06), -2.91, 1.18), (0.10, 0.04, 0.14), "BrakeLight", bevel=0.008)
        # Rear upper canopy LED red/amber emergency flashers
        b.add_box((sx * 0.72, -2.90, 1.94), (0.20, 0.06, 0.065), "LightbarRed", bevel=0.01)
        # Raised rear glass liftgate struts (showing canopy rear hatch is OPEN ready for slide-out tray!)
        b.add_tube((sx * 0.78, -2.82, 1.82), (sx * 0.78, -2.62, 1.96), 0.012, "ChromeTrim", segs=6)

    # Canopy front bulkhead (seals bed from cab) & high-profile canopy roof!
    b.add_box((0.0, -0.68, 1.38), (hw * 1.72, 0.08, 1.22), "CanopyInterior")
    b.add_box((0.0, -1.77, 1.98), (hw * 1.78, 2.24, 0.10), "BodyPaint", bevel=0.035, smooth=True)
    # Rear roof amber traffic-advisor bar + center 3rd brake light
    b.add_box((0.0, -2.89, 1.95), (0.94, 0.06, 0.065), "BodyCladding", bevel=0.01)
    for xa in (-0.34, -0.17, 0.0, 0.17, 0.34):
        b.add_box((xa, -2.92, 1.95), (0.12, 0.025, 0.045), "AmberMarker")

    # Heavy-duty chrome rear step bumper + tow hitch + Oregon Public Exempt Rear Plate
    b.add_box((0.0, -2.90, 0.54), (hw * 1.96, 0.18, 0.22), "ChromeTrim", bevel=0.025, smooth=True)
    b.add_box((0.0, -2.90, 0.65), (1.30, 0.15, 0.025), "BodyCladding")
    b.add_box((0.0, -2.94, 0.38), (0.18, 0.14, 0.12), "BodyCladding")  # 2.5" Class V receiver hitch
    b.add_plate((0.0, -2.995, 0.54), facing="-Y")

    # 7. Crisp PF&R Side Door Livery Decals (both flanks!) + Rear Chevron Pillar Decals
    for sx in (-1, 1):
        b.add_side_panel(sx * (hw + 0.004), -2.65, 1.18, 0.62, 1.28, "PFR_C4_SideDecal", side=sx)
    # Rear tailgate lower chevron strip below open bed entrance
    b.add_quad((-0.78, -2.91, 0.64), (0.78, -2.91, 0.64), (0.78, -2.91, 0.77), (-0.78, -2.91, 0.77),
               "PFR_C4_RearDecal", smooth=False, uvs=[(0, 0), (1, 0), (1, 1), (0, 1)])

    # 8. 4 Heavy-Duty F-350 Off-Road Tires & 8-Lug Alloy Wheels (exact Z = 0.000!)
    for sx in (-1, 1):
        b.add_wheel(sx * (hw - 0.14), y_fa, r_tire, 0.30, side=sx, segs=18, rim_style="truck")
        b.add_wheel(sx * (hw - 0.14), y_ra, r_tire, 0.30, side=sx, segs=18, rim_style="truck")

    ob = b.finalize_vehicle(target_dims=(5.95, 2.08, 2.15), sharp_angle_deg=38.0)
    dst = OUT_ASSETS / "v11_chief_c4_truck.glb"
    _export_glb([ob], dst)
    return dst


# =============================================================================
# 4. ASSET #2: EXTENDOBED / TRUCKVAULT SLIDE-OUT COMMAND TRAY
#    Target: 2.10 m L x 1.56 m W x 0.92 m H (< 5,500 tris, min_y == 0.000)
# =============================================================================

def build_chief_c4_tray():
    _reset_scene()
    board_img = make_c4_command_board("C4_CommandBoard")
    lp_img = make_lifepak_screen("Lifepak_Screen")
    scott_img = make_scott_cylinder_wrap("Scott_4500_Wrap")

    mats = {
        "SteelBlack": _pbr_mat("SteelBlack", (0.075, 0.080, 0.088), metallic=0.55, roughness=0.44),
        "DiamondPlate": _pbr_mat("DiamondPlate", (0.74, 0.76, 0.79), metallic=0.90, roughness=0.26),
        "ChromeTrim": _pbr_mat("ChromeTrim", (0.88, 0.90, 0.93), metallic=0.96, roughness=0.12),
        "Brass": _pbr_mat("Brass", (0.84, 0.58, 0.18), metallic=0.94, roughness=0.24),
        "ScottBottle": _pbr_mat("ScottBottle", (1.0, 1.0, 1.0), metallic=0.12, roughness=0.28, coat=0.5, image=scott_img),
        "TraumaRed": _pbr_mat("TraumaRed", (0.78, 0.05, 0.06), roughness=0.68),
        "LifepakYellow": _pbr_mat("LifepakYellow", (0.94, 0.72, 0.04), roughness=0.34, coat=0.3),
        "LifepakScreen": _pbr_mat("LifepakScreen", (1.0, 1.0, 1.0), roughness=0.12, image=lp_img, emit_image=True, emission_strength=1.2),
        "O2Green": _pbr_mat("O2Green", (0.06, 0.44, 0.18), metallic=0.45, roughness=0.28, coat=0.4),
        "CommandBoard": _pbr_mat("CommandBoard", (1.0, 1.0, 1.0), roughness=0.16, coat=0.65, image=board_img),
        "RadioHiVis": _pbr_mat("RadioHiVis", (0.68, 0.95, 0.06), roughness=0.38),
        "LEDGreen": _pbr_mat("LEDGreen", (0.08, 1.0, 0.20), roughness=0.2, emission=(0.08, 1.0, 0.20), emission_strength=2.4),
        "Hickory": _pbr_mat("Hickory", (0.64, 0.46, 0.26), roughness=0.62),
        "WhiteReflect": _pbr_mat("WhiteReflect", (0.94, 0.96, 0.98), metallic=0.25, roughness=0.24),
    }

    b = MeshBuilder("Chief_C4_Extendobed_Tray", mats)

    # 1. Heavy-Duty Steel Slide Frame, Roller Bearings & Dual Lockable TruckVault Drawers
    # Base deck spans X in [-0.78..+0.78] (1.56m W), Y in [-1.05..+1.05] (2.10m L), Z from 0.000 up to 0.30m!
    # Lower steel roller-guide rails touching exact Z = 0.000
    for sx in (-1, 1):
        b.add_box((sx * 0.72, 0.0, 0.03), (0.08, 2.06, 0.06), "SteelBlack")
        b.add_box((sx * 0.76, 0.0, 0.04), (0.03, 2.04, 0.04), "ChromeTrim")
    # TruckVault twin drawer box housing (Z in [0.06 .. 0.28])
    b.add_box((0.0, 0.02, 0.17), (1.52, 2.00, 0.22), "SteelBlack", bevel=0.01)
    # Brushed diamond-plate aluminum top command deck (Z = 0.28 .. 0.305)
    b.add_box((0.0, 0.02, 0.295), (1.54, 2.02, 0.03), "DiamondPlate", bevel=0.006)
    # Raised aluminum side retention lips
    for sx in (-1, 1):
        b.add_box((sx * 0.765, 0.04, 0.36), (0.03, 1.98, 0.12), "DiamondPlate", bevel=0.005)
    # Rear twin lockable drawer faces (-Y end faces rear of Chief C4!), chrome T-handles & pull bar!
    for sx in (-1, 1):
        b.add_box((sx * 0.37, -0.99, 0.17), (0.68, 0.04, 0.17), "SteelBlack", bevel=0.008)
        b.add_box((sx * 0.37, -1.02, 0.18), (0.14, 0.03, 0.032), "ChromeTrim", bevel=0.005)
    # Full-width heavy chrome rear slide-out pull handle + locking release bar (Y = -1.05)
    b.add_tube((-0.56, -1.04, 0.29), (0.56, -1.04, 0.29), 0.014, "ChromeTrim", segs=8)
    for sx in (-1, 1):
        b.add_tube((sx * 0.56, -0.98, 0.29), (sx * 0.56, -1.04, 0.29), 0.012, "ChromeTrim", segs=6)

    # 2. 4 Racked Spare 3M Scott Air-Pak 4500 PSI Carbon SCBA Cylinders (driver-left -X rack!)
    # Aluminum cradle frame on X in [-0.72..-0.12], Y in [-0.15..+0.92]
    b.add_box((-0.42, 0.40, 0.33), (0.62, 1.02, 0.04), "SteelBlack")
    for idx in range(4):
        cx = -0.64 + idx * 0.15
        # Cradle divider fins
        b.add_box((cx, 0.42, 0.40), (0.02, 0.62, 0.14), "SteelBlack")
        # Horizontal carbon-wrapped Scott cylinder lying along Y (valves pointing rearward -Y!)
        cy_cyl = 0.44
        cz_cyl = 0.44
        r_cyl = 0.068
        # UV-mapped cylinder barrel
        segs = 14
        ring0, ring1 = [], []
        y_a, y_b = cy_cyl - 0.24, cy_cyl + 0.24
        for k in range(segs):
            a = TAU * k / segs
            ring0.append((cx + r_cyl * math.cos(a), y_a, cz_cyl + r_cyl * math.sin(a)))
            ring1.append((cx + r_cyl * math.cos(a), y_b, cz_cyl + r_cyl * math.sin(a)))
        uv_grid = [[(k / segs, 0.0) for k in range(segs + 1)], [(k / segs, 1.0) for k in range(segs + 1)]]
        b.add_grid([ring0, ring1], "ScottBottle", uvs=uv_grid, closed=True, out_center=Vector((cx, cy_cyl, cz_cyl)))
        # Rounded domes at both ends
        b.add_sphere((cx, y_a, cz_cyl), r_cyl, 0.055, r_cyl, 12, 6, "SteelBlack")
        b.add_sphere((cx, y_b, cz_cyl), r_cyl, 0.055, r_cyl, 12, 6, "SteelBlack")
        # Brass valve + black ribbed handwheel facing rearward (-Y)
        b.add_cyl((cx, y_a - 0.08, cz_cyl), 0.020, 0.07, 10, "Brass", axis="Y")
        b.add_cyl((cx, y_a - 0.12, cz_cyl), 0.032, 0.025, 10, "SteelBlack", axis="Y")
        # Retention strap over bottles
        b.add_box((cx, cy_cyl, cz_cyl + r_cyl + 0.008), (0.04, 0.04, 0.014), "LifepakYellow")

    # 3. Red ALS Trauma Medical Bag (front-right +X, Y in [+0.20..+0.88])
    b.add_box((0.36, 0.56, 0.45), (0.52, 0.34, 0.28), "TraumaRed", bevel=0.035, smooth=True)
    # Side trauma pockets & white reflective stripe + black straps
    for sx in (-1, 1):
        b.add_box((0.36 + sx * 0.26, 0.56, 0.42), (0.07, 0.26, 0.20), "TraumaRed", bevel=0.02, smooth=True)
    b.add_box((0.36, 0.56, 0.50), (0.53, 0.35, 0.032), "WhiteReflect")
    for xp in (0.24, 0.48):
        b.add_box((xp, 0.56, 0.59), (0.035, 0.16, 0.045), "SteelBlack", bevel=0.008)

    # 4. Yellow Lifepak 15 Cardiac Monitor / AED (mid-right +X, Y in [-0.26..+0.16])
    b.add_box((0.38, -0.06, 0.45), (0.34, 0.24, 0.28), "LifepakYellow", bevel=0.025, smooth=True)
    b.add_box((0.38, -0.06, 0.36), (0.36, 0.26, 0.08), "SteelBlack", bevel=0.015)  # rugged rubber bumper
    # Top carry handle
    b.add_tube((0.28, -0.06, 0.62), (0.48, -0.06, 0.62), 0.014, "SteelBlack", segs=8)
    for sx in (-1, 1):
        b.add_tube((0.38 + sx * 0.10, -0.06, 0.58), (0.38 + sx * 0.10, -0.06, 0.62), 0.012, "SteelBlack", segs=6)
    # Recessed glowing ECG display facing rearward (-Y)
    b.add_quad((0.25, -0.185, 0.40), (0.51, -0.185, 0.40), (0.51, -0.185, 0.55), (0.25, -0.185, 0.55),
               "LifepakScreen", smooth=False, uvs=[(0, 0), (1, 0), (1, 1), (0, 1)])
    # Red defibrillator SHOCK button
    b.add_cyl((0.52, -0.186, 0.48), 0.016, 0.014, 10, "TraumaRed", axis="Y")

    # 5. Green Aluminum Medical O2 Cylinder (nestled along center aisle beside Lifepak)
    b.add_cyl((0.04, 0.12, 0.39), 0.056, 0.46, 14, "O2Green", axis="Y")
    b.add_sphere((0.04, -0.11, 0.39), 0.056, 0.045, 0.056, 12, 6, "DiamondPlate")
    b.add_cyl((0.04, -0.18, 0.39), 0.022, 0.08, 10, "Brass", axis="Y")

    # 6. Tilted Dry-Erase PF&R FMA 09 Tactical Command Whiteboard (mounted at rear -Y facing rearward!)
    # Aluminum angled Command Lectern Base (X in [-0.66..+0.12], Y in [-0.94..-0.36], Z up to 0.92m!)
    b.add_box((-0.26, -0.62, 0.46), (0.78, 0.52, 0.30), "SteelBlack", bevel=0.015)
    # Tilted aluminum backing plate + crisp UV-mapped dry-erase whiteboard facing rearward & slightly up!
    # Tilt angle ~36 deg off vertical so Chief standing behind the tray can read every word clearly!
    wb_w, wb_h = 0.78, 0.54
    p_bl = (-0.26 - wb_w * 0.5, -0.90, 0.56)
    p_br = (-0.26 + wb_w * 0.5, -0.90, 0.56)
    p_tr = (-0.26 + wb_w * 0.5, -0.58, 0.91)
    p_tl = (-0.26 - wb_w * 0.5, -0.58, 0.91)
    b.add_quad(p_bl, p_br, p_tr, p_tl, "CommandBoard", smooth=False, uvs=[(0, 0), (1, 0), (1, 1), (0, 1)])
    # Backing frame behind whiteboard
    b.add_box((-0.26, -0.71, 0.71), (wb_w + 0.04, 0.04, 0.48), "DiamondPlate", rot=(-0.74, 0.0, 0.0), bevel=0.008)
    # Marker tray lip + dry-erase markers (black, red, blue)
    b.add_box((-0.26, -0.91, 0.55), (0.58, 0.055, 0.025), "DiamondPlate")
    for xm, mat_m in ((-0.40, "SteelBlack"), (-0.26, "TraumaRed"), (-0.12, "O2Green")):
        b.add_cyl((xm, -0.92, 0.57), 0.009, 0.11, 8, mat_m, axis="X")

    # 7. Portable Motorola APX 8000XE 4-Bay Radio Charger Bank (rear-right +X, Y in [-0.88..-0.40])
    b.add_box((0.40, -0.64, 0.35), (0.44, 0.18, 0.08), "SteelBlack", bevel=0.01)
    for k in range(4):
        rx = 0.24 + k * 0.105
        # Motorola APX radio body + Hi-Vis accent bezel + whip antenna + green charging LED
        b.add_box((rx, -0.64, 0.46), (0.056, 0.042, 0.155), "SteelBlack", bevel=0.008)
        b.add_box((rx, -0.662, 0.48), (0.044, 0.008, 0.036), "RadioHiVis")
        b.add_cyl((rx + 0.018, -0.64, 0.62), 0.0045, 0.18, 6, "SteelBlack")
        b.add_box((rx, -0.735, 0.36), (0.018, 0.008, 0.012), "LEDGreen")

    # 8. Racked Forcible Entry Tools (Pickhead Axe & Steel Halligan Bar along right rail +X!)
    # Pickhead Axe lying flat along right rail
    b.add_cyl((0.68, 0.12, 0.34), 0.018, 0.86, 8, "Hickory", axis="Y")
    b.add_box((0.68, 0.52, 0.35), (0.035, 0.10, 0.20), "TraumaRed", bevel=0.005)
    b.add_box((0.68, 0.52, 0.44), (0.020, 0.09, 0.06), "ChromeTrim")
    # Steel Halligan Bar racked alongside
    b.add_cyl((0.68, -0.58, 0.34), 0.014, 0.72, 8, "ChromeTrim", axis="Y")
    b.add_box((0.68, -0.22, 0.36), (0.12, 0.04, 0.09), "ChromeTrim", bevel=0.005)
    b.add_box((0.68, -0.94, 0.34), (0.07, 0.06, 0.03), "ChromeTrim", bevel=0.004)

    ob = b.finalize_vehicle(target_dims=(2.10, 1.56, 0.92), sharp_angle_deg=38.0)
    dst = OUT_ASSETS / "v11_chief_c4_tray.glb"
    _export_glb([ob], dst)
    return dst


# =============================================================================
# 5. ASSET #3: AMR MULTNOMAH COUNTY TYPE III FORD E-350 / AEV TRAUMAHAWK AMBULANCE
#    Target: 6.75 m L x 2.38 m W x 2.75 m H (< 7,500 tris, min_y == 0.000)
# =============================================================================

def build_amr_ambulance():
    _reset_scene()
    plate_img = make_oregon_exempt_plate("Plate_AMR", "E 30914")
    side_img = make_amr_side_livery("AMR_Side")
    rear_img = make_amr_rear_chevrons("AMR_Rear")
    front_img = make_amr_front_header("AMR_Front")

    mats = {
        "BodyPaint": _pbr_mat("BodyPaint", (0.95, 0.96, 0.97), metallic=0.10, roughness=0.16, coat=0.92),
        "GlassTinted": make_opaque_glass_mat(),
        "TireRubber": _pbr_mat("TireRubber", (0.042, 0.044, 0.048), roughness=0.82),
        "WheelAlloy": _pbr_mat("WheelAlloy", (0.82, 0.84, 0.86), metallic=0.92, roughness=0.16),
        "HeadlightGlow": _pbr_mat("HeadlightGlow", (0.98, 0.99, 1.0), roughness=0.08, coat=0.8, emission=(1.0, 0.97, 0.90), emission_strength=2.8),
        "TaillightRed": _pbr_mat("TaillightRed", (0.62, 0.02, 0.02), roughness=0.10, coat=0.85, emission=(0.92, 0.03, 0.02), emission_strength=1.9),
        "BrakeLight": _pbr_mat("BrakeLight", (0.78, 0.02, 0.02), roughness=0.10, coat=0.85, emission=(1.0, 0.04, 0.02), emission_strength=2.8),
        "ChromeTrim": _pbr_mat("ChromeTrim", (0.88, 0.90, 0.93), metallic=0.96, roughness=0.10),
        "DiamondPlate": _pbr_mat("DiamondPlate", (0.76, 0.78, 0.81), metallic=0.90, roughness=0.25),
        "LicensePlate": _pbr_mat("LicensePlate", (1.0, 1.0, 1.0), metallic=0.10, roughness=0.32, image=plate_img),
        "BodyCladding": _pbr_mat("BodyCladding", (0.06, 0.064, 0.070), metallic=0.08, roughness=0.56),
        "InteriorDark": _pbr_mat("InteriorDark", (0.035, 0.038, 0.042), roughness=0.88),
        "AmberMarker": _pbr_mat("AmberMarker", (0.98, 0.58, 0.04), roughness=0.12, emission=(1.0, 0.60, 0.05), emission_strength=2.6),
        "LightbarRed": _pbr_mat("LightbarRed", (0.88, 0.04, 0.04), roughness=0.08, coat=0.9, emission=(1.0, 0.06, 0.05), emission_strength=3.8),
        "LightbarWhite": _pbr_mat("LightbarWhite", (0.96, 0.98, 1.0), roughness=0.08, coat=0.9, emission=(1.0, 0.98, 0.94), emission_strength=3.4),
        "AMR_SideDecal": _pbr_mat("AMR_SideDecal", (1.0, 1.0, 1.0), metallic=0.08, roughness=0.20, coat=0.82, image=side_img),
        "AMR_RearChevrons": _pbr_mat("AMR_RearChevrons", (1.0, 1.0, 1.0), metallic=0.10, roughness=0.22, coat=0.72, image=rear_img),
        "AMR_FrontHeader": _pbr_mat("AMR_FrontHeader", (1.0, 1.0, 1.0), metallic=0.08, roughness=0.20, coat=0.75, image=front_img),
    }

    b = MeshBuilder("AMR_Multnomah_Medic309", mats)

    # Dimensions: L = 6.75m (Y in [-3.375..+3.375]), Box W = 2.32m (mirrors to ±1.19m = 2.38m W), H = 2.75m!
    hw_box = 1.15
    hw_cab = 0.99
    y_fa, y_ra = 2.15, -1.65
    r_tire = 0.43

    # 1. Heavy-Duty Ford E-350 Chassis Frame & Axles
    b.add_box((0.0, 0.0, 0.44), (1.52, 6.10, 0.20), "InteriorDark")
    b.add_cyl((0.0, y_fa, r_tire), 0.075, 1.68, 8, "InteriorDark", axis="X")
    b.add_cyl((0.0, y_ra, r_tire), 0.085, 1.88, 8, "InteriorDark", axis="X")

    # 2. Ford E-350 Cutaway Van Front Cab (Y in [+1.05 .. +3.35])
    # Short Econoline van engine hood & rounded front fascia
    b.add_box((0.0, 2.78, 0.92), (hw_cab * 1.94, 1.10, 0.72), "BodyPaint", bevel=0.07, smooth=True)
    b.add_box((0.0, 2.74, 1.28), (hw_cab * 1.82, 1.02, 0.14), "BodyPaint", rot=(-0.18, 0.0, 0.0), bevel=0.04, smooth=True)
    # Cab doors body (Y in [+1.08 .. +2.26])
    b.add_box((0.0, 1.67, 0.92), (hw_cab * 1.96, 1.22, 0.84), "BodyPaint", bevel=0.05, smooth=True)
    # Cab roof & sloped Econoline windshield (opaque glossy GlassTinted! Outward normal +Y/+Z)
    b.add_box((0.0, 1.54, 2.02), (hw_cab * 1.78, 1.04, 0.12), "BodyPaint", bevel=0.04, smooth=True)
    b.add_quad((0.86, 2.38, 1.32), (-0.86, 2.38, 1.32), (-0.82, 1.96, 1.99), (0.82, 1.96, 1.99), "GlassTinted", smooth=True)
    for sx in (-1, 1):
        # A-pillar & B-pillar + cab door opaque glass (exact outward normal +X / -X)
        b.add_tube((sx * 0.89, 2.36, 1.32), (sx * 0.85, 1.96, 2.00), 0.042, "BodyPaint", segs=6)
        b.add_tube((sx * 0.92, 1.14, 1.32), (sx * 0.88, 1.14, 2.00), 0.045, "BodyPaint", segs=6)
        if sx > 0:
            b.add_quad((sx * 0.94, 1.18, 1.34), (sx * 0.94, 2.30, 1.34), (sx * 0.89, 1.94, 1.95), (sx * 0.89, 1.18, 1.95), "GlassTinted")
        else:
            b.add_quad((sx * 0.94, 2.30, 1.34), (sx * 0.94, 1.18, 1.34), (sx * 0.89, 1.18, 1.95), (sx * 0.89, 1.94, 1.95), "GlassTinted")
        # Cab door handle + aluminum diamond-plate cab step running board
        b.add_box((sx * (hw_cab + 0.015), 1.32, 1.12), (0.032, 0.16, 0.04), "BodyCladding", bevel=0.008)
        b.add_box((sx * (hw_cab + 0.05), 1.66, 0.42), (0.14, 1.14, 0.06), "DiamondPlate", bevel=0.01)
        # Tall twin-arm commercial ambulance side mirrors (reach to ±1.19m = exact 2.38m W!)
        for dz in (-0.11, 0.11):
            b.add_tube((sx * 0.95, 1.98, 1.54 + dz), (sx * 1.15, 2.04, 1.54 + dz), 0.014, "ChromeTrim", segs=6)
        b.add_box((sx * 1.15, 2.04, 1.54), (0.07, 0.09, 0.34), "BodyCladding", bevel=0.014)
        b.add_box((sx * 1.15, 1.992, 1.54), (0.055, 0.01, 0.30), "ChromeTrim")
        # Front wheel arch flare
        for k in range(7):
            a = math.radians(15 + k * 25)
            b.add_box((sx * (hw_cab + 0.01), y_fa + 0.49 * math.cos(a), r_tire + 0.49 * math.sin(a)),
                      (0.05, 0.21, 0.065), "BodyCladding", rot=(a - PI * 0.5, 0.0, 0.0), bevel=0.01)

    # Ford E-350 Chrome Grille, Dual Rectangular Headlights, Front Bumper, Grille Flashers & License Plate
    b.add_box((0.0, 3.31, 0.88), (1.16, 0.08, 0.38), "InteriorDark", bevel=0.015)
    for zg in (0.78, 0.88, 0.98):
        b.add_box((0.0, 3.34, zg), (1.18, 0.04, 0.04), "ChromeTrim")
    b.add_box((0.0, 3.32, 0.50), (hw_cab * 1.96, 0.18, 0.22), "ChromeTrim", bevel=0.025, smooth=True)
    for sx in (-1, 1):
        b.add_box((sx * 0.76, 3.29, 0.90), (0.28, 0.10, 0.22), "HeadlightGlow", bevel=0.018)
        b.add_box((sx * 0.76, 3.29, 0.72), (0.24, 0.08, 0.075), "AmberMarker", bevel=0.01)
        # Dual red/white front grille LED strobes
        b.add_box((sx * 0.34, 3.36, 0.88), (0.14, 0.04, 0.07), "LightbarRed" if sx < 0 else "LightbarWhite", bevel=0.008)
    b.add_plate((0.0, 3.415, 0.50), facing="+Y")

    # 3. AEV TRAUMAHAWK TYPE III MODULAR BOX AMBULANCE BODY (Y in [-3.24 .. +1.14], Z in [0.46 .. 2.70])
    # Main chamfered white modular aluminum body
    b.add_box((0.0, -1.05, 1.58), (hw_box * 2.0, 4.38, 2.24), "BodyPaint", bevel=0.06, smooth=True)
    # Recessed black wheelhouse arches on modular box sides
    for sx in (-1, 1):
        b.add_box((sx * (hw_box - 0.12), y_ra, 0.52), (0.28, 1.04, 0.54), "InteriorDark")
        # Aluminum diamond-plate lower rub-rails + wheel-arch fenderettes
        b.add_box((sx * (hw_box + 0.01), -2.68, 0.56), (0.035, 1.08, 0.14), "DiamondPlate", bevel=0.006)
        b.add_box((sx * (hw_box + 0.01), -0.02, 0.56), (0.035, 2.22, 0.14), "DiamondPlate", bevel=0.006)
        for k in range(7):
            a = math.radians(15 + k * 25)
            b.add_box((sx * (hw_box + 0.01), y_ra + 0.50 * math.cos(a), r_tire + 0.50 * math.sin(a)),
                      (0.055, 0.21, 0.065), "DiamondPlate", rot=(a - PI * 0.5, 0.0, 0.0), bevel=0.008)
        # Exterior ALS compartment door outlines & chrome D-ring latches
        for yc, wc, hc, zc in ((0.62, 0.78, 1.58, 1.44), (-0.42, 0.96, 1.10, 1.20), (-2.64, 0.86, 1.38, 1.36)):
            b.add_box((sx * (hw_box + 0.005), yc, zc), (0.012, wc, 0.018), "InteriorDark")
            b.add_box((sx * (hw_box + 0.010), yc, zc - hc * 0.34), (0.022, 0.10, 0.065), "ChromeTrim", bevel=0.006)
        # Curbside (+X) patient side-entry door opaque privacy window (exact outward normal +X)
        if sx > 0:
            b.add_box((hw_box + 0.008, 0.62, 1.88), (0.022, 0.44, 0.54), "BodyCladding", bevel=0.01)
            b.add_quad((hw_box + 0.022, 0.42, 1.64), (hw_box + 0.022, 0.82, 1.64),
                       (hw_box + 0.022, 0.82, 2.12), (hw_box + 0.022, 0.42, 2.12), "GlassTinted")

    # 4. Crisp AMR Multnomah County Side Graphics, Front "AMBULANCE" Brow & Rear Safety Chevrons!
    for sx in (-1, 1):
        b.add_side_panel(sx * (hw_box + 0.004), -3.14, 1.04, 0.72, 2.52, "AMR_SideDecal", side=sx)
    # Front over-cab module brow "AMBULANCE" decal (Y = +1.15, Z in [2.14..2.58])
    b.add_quad((0.86, 1.148, 2.18), (-0.86, 1.148, 2.18), (-0.86, 1.148, 2.54), (0.86, 1.148, 2.54),
               "AMR_FrontHeader", smooth=False, uvs=[(0, 0), (1, 0), (1, 1), (0, 1)])
    # Rear high-visibility red/white safety chevrons + MEDIC 309 graphic
    b.add_quad((-1.08, -3.248, 0.62), (1.08, -3.248, 0.62), (1.08, -3.248, 2.60), (-1.08, -3.248, 2.60),
               "AMR_RearChevrons", smooth=False, uvs=[(0, 0), (1, 0), (1, 1), (0, 1)])
    # Dual rear patient entry doors seam, chrome handles & twin opaque privacy glass windows!
    b.add_box((0.0, -3.254, 1.50), (0.028, 0.018, 1.72), "InteriorDark")
    for sx in (-1, 1):
        b.add_box((sx * 0.42, -3.256, 1.94), (0.50, 0.024, 0.54), "BodyCladding", bevel=0.01)
        b.add_quad((sx * 0.42 - 0.22, -3.272, 1.70), (sx * 0.42 + 0.22, -3.272, 1.70),
                   (sx * 0.42 + 0.22, -3.272, 2.18), (sx * 0.42 - 0.22, -3.272, 2.18), "GlassTinted")
        b.add_box((sx * 0.12, -3.268, 1.38), (0.045, 0.035, 0.16), "ChromeTrim", bevel=0.008)

    # 5. Perimeter Red/White/Amber Whelen 900-Series LED Emergency & Scene Lightbars + Roof A/C
    # Front brow full-width LED emergency flasher bank (7 pods across Y = +1.16, Z = 2.60)
    for idx, xl in enumerate((-0.94, -0.64, -0.32, 0.0, 0.32, 0.64, 0.94)):
        mat_l = "LightbarWhite" if idx in (1, 3, 5) else "LightbarRed"
        b.add_box((xl, 1.16, 2.60), (0.22, 0.06, 0.09), mat_l, bevel=0.012)
    # Cab roof slim LED lightbar
    b.add_box((0.0, 1.62, 2.13), (1.36, 0.24, 0.10), "BodyCladding", bevel=0.018)
    for sx in (-1, 1):
        b.add_box((sx * 0.48, 1.62, 2.13), (0.34, 0.25, 0.085), "LightbarRed", bevel=0.01)
    b.add_box((0.0, 1.62, 2.13), (0.32, 0.25, 0.085), "LightbarWhite", bevel=0.01)
    # Side box upper red/white emergency & LED scene light pods (4 per side)
    for sx in (-1, 1):
        for yl, mat_l in ((0.88, "LightbarRed"), (-0.18, "LightbarWhite"), (-1.52, "LightbarWhite"), (-2.96, "LightbarRed")):
            b.add_box((sx * (hw_box + 0.018), yl, 2.58), (0.04, 0.24, 0.10), mat_l, bevel=0.01)
    # Rear upper warning bar (red/amber/red) + rear corner taillights + load lights
    for xl, mat_l in ((-0.92, "LightbarRed"), (-0.54, "AmberMarker"), (-0.18, "LightbarWhite"),
                      (0.18, "LightbarWhite"), (0.54, "AmberMarker"), (0.92, "LightbarRed")):
        b.add_box((xl, -3.26, 2.62), (0.22, 0.055, 0.09), mat_l, bevel=0.01)
    for sx in (-1, 1):
        b.add_box((sx * 0.94, -3.26, 0.96), (0.18, 0.05, 0.22), "TaillightRed", bevel=0.01)
        b.add_box((sx * 0.94, -3.26, 1.18), (0.18, 0.05, 0.12), "AmberMarker", bevel=0.008)
        b.add_box((sx * 0.94, -3.26, 1.32), (0.18, 0.05, 0.10), "BrakeLight", bevel=0.008)
    # Roof A/C condenser pod (reaches exact 2.75m!)
    b.add_box((0.0, -0.80, 2.72), (0.92, 1.18, 0.10), "BodyPaint", bevel=0.025, smooth=True)

    # 6. Heavy Aluminum Diamond-Plate Rear Bumper Step & Flip-Up Dock Plate + Oregon Rear Plate
    b.add_box((0.0, -3.32, 0.48), (hw_box * 1.98, 0.22, 0.16), "DiamondPlate", bevel=0.02)
    b.add_box((0.0, -3.36, 0.56), (1.36, 0.18, 0.04), "DiamondPlate", bevel=0.008)
    for sx in (-1, 1):
        b.add_box((sx * 0.88, -3.40, 0.48), (0.16, 0.08, 0.14), "BodyCladding", bevel=0.01)  # rubber dock bumpers
    b.add_plate((-0.72, -3.262, 0.72), facing="-Y")

    # 7. 4 Commercial Load-Rated Wheels with Chrome Simulators (exact Z = 0.000!)
    for sx in (-1, 1):
        b.add_wheel(sx * (hw_cab - 0.14), y_fa, r_tire, 0.26, side=sx, segs=18, rim_style="van")
        b.add_wheel(sx * (hw_box - 0.18), y_ra, r_tire, 0.34, side=sx, segs=18, rim_style="van")

    ob = b.finalize_vehicle(target_dims=(6.75, 2.38, 2.75), sharp_angle_deg=38.0)
    dst = OUT_ASSETS / "v11_amr_ambulance.glb"
    _export_glb([ob], dst)
    return dst


# =============================================================================
# 6. ASSET #4: PF&R STATION UNIFORM KIT (JOINT-PIVOTED MODULAR WEARABLE MESHES)
#    Exact joint origins matching hero_firefighter_pfr.glb!
# =============================================================================

def _loft_limb(b, rows, mat_name, segs=16, power=2.1, cap0=True, cap1=True):
    """Loft vertical superellipse stations [(cx, cy, z, rx, ry), ...]."""
    e = 2.0 / power
    pts = []
    for cx, cy, z, rx, ry in rows:
        row = []
        for k in range(segs):
            th = TAU * k / segs
            c, s = math.cos(th), math.sin(th)
            px = cx + math.copysign(abs(c) ** e, c) * rx
            py = cy + math.copysign(abs(s) ** e, s) * ry
            row.append((px, py, z))
        pts.append(row)
    z_mid = 0.5 * (rows[0][2] + rows[-1][2])
    c_mid = Vector((rows[0][0], rows[0][1], z_mid))
    b.add_grid(pts, mat_name, closed=True, out_center=lambda p: p - Vector((rows[0][0], rows[0][1], p.z)), cap0=cap0, cap1=cap1)


def build_station_uniform_kit():
    _reset_scene()
    patch_img = make_pfr_patch_tex("PFR_ShoulderPatch")

    mats = {
        "NavyShirt": _pbr_mat("NavyShirt", (0.042, 0.068, 0.135), roughness=0.78),
        "NavyPants": _pbr_mat("NavyPants", (0.032, 0.046, 0.090), roughness=0.82),
        "UnderTee": _pbr_mat("UnderTee", (0.025, 0.035, 0.065), roughness=0.86),
        "DutyBelt": _pbr_mat("DutyBelt", (0.035, 0.032, 0.032), roughness=0.38, coat=0.35),
        "BadgeGold": _pbr_mat("BadgeGold", (0.94, 0.76, 0.24), metallic=0.96, roughness=0.16),
        "BadgeSilver": _pbr_mat("BadgeSilver", (0.86, 0.89, 0.93), metallic=0.96, roughness=0.14),
        "PatchPFR": _pbr_mat("PatchPFR", (1.0, 1.0, 1.0), roughness=0.72, image=patch_img),
        "StationBoot": _pbr_mat("StationBoot", (0.026, 0.026, 0.028), roughness=0.24, coat=0.55),
        "BootSole": _pbr_mat("BootSole", (0.020, 0.020, 0.022), roughness=0.78),
        "Skin": _pbr_mat("Skin", (0.76, 0.56, 0.44), roughness=0.58),
    }

    objs = []

    # 1. Uni_Chest (tailored PF&R navy button-up duty shirt torso, collar, buttons, pockets, metallic chest badge & nameplate!)
    bc = MeshBuilder("Uni_Chest", mats)
    _loft_limb(bc, [
        (0.0, 0.000, 1.195, 0.162, 0.118),
        (0.0, 0.003, 1.275, 0.172, 0.125),
        (0.0, 0.003, 1.355, 0.184, 0.128),
        (0.0, -0.002, 1.425, 0.182, 0.118),
        (0.0, -0.008, 1.472, 0.142, 0.094),
        (0.0, -0.012, 1.505, 0.074, 0.074),
    ], "NavyShirt", segs=22, power=2.4, cap0=True, cap1=True)
    # Dark navy crew-neck undershirt visible at open shirt V-collar
    bc.add_cyl((0.0, -0.004, 1.490), 0.068, 0.055, 16, "UnderTee")
    # Crisp folded button-up shirt collar wings
    for sx in (-1, 1):
        bc.add_box((sx * 0.052, 0.055, 1.486), (0.062, 0.030, 0.044), "NavyShirt", rot=(0.25, -sx * 0.25, -sx * 0.35), bevel=0.006, smooth=True)
    # Center front button placket & dark buttons
    bc.add_box((0.0, 0.127, 1.330), (0.030, 0.010, 0.245), "NavyShirt", bevel=0.003)
    for zb in (1.245, 1.310, 1.375, 1.435):
        bc.add_cyl((0.0, 0.133, zb), 0.0065, 0.005, 8, "DutyBelt", axis="Y")
    # Twin pleated chest shirt pockets + scalloped button flaps
    for sx in (-1, 1):
        bc.add_box((sx * 0.088, 0.122, 1.325), (0.092, 0.014, 0.105), "NavyShirt", rot=(0.0, 0.0, -sx * 0.22), bevel=0.004)
        bc.add_box((sx * 0.088, 0.128, 1.368), (0.096, 0.012, 0.032), "NavyShirt", rot=(0.0, 0.0, -sx * 0.22), bevel=0.003)
    # Metallic Silver/Gold PF&R Maltese Cross Chest Badge (wearer's left chest = -X!)
    bc.add_cyl((-0.092, 0.134, 1.404), 0.025, 0.008, 8, "BadgeSilver", axis="Y")
    bc.add_cyl((-0.092, 0.138, 1.404), 0.015, 0.006, 8, "BadgeGold", axis="Y")
    # Gold brass nameplate (wearer's right chest = +X!)
    bc.add_box((0.090, 0.134, 1.394), (0.064, 0.008, 0.018), "BadgeGold", rot=(0.0, 0.0, -0.20), bevel=0.002)
    # Military shoulder epaulets
    for sx in (-1, 1):
        bc.add_box((sx * 0.145, -0.008, 1.466), (0.092, 0.036, 0.012), "NavyShirt", rot=(0.0, sx * 0.24, 0.0), bevel=0.003)
    objs.append(bc.finalize_part(CHEST))

    # 2. Uni_Spine (tucked lower navy duty shirt + polished black leather belt & silver/gold buckle)
    bs = MeshBuilder("Uni_Spine", mats)
    _loft_limb(bs, [
        (0.0, 0.000, 1.005, 0.154, 0.114),
        (0.0, 0.000, 1.095, 0.156, 0.115),
        (0.0, 0.001, 1.215, 0.162, 0.118),
    ], "NavyShirt", segs=20, power=2.4)
    # Polished black leather station duty belt + metallic buckle
    _loft_limb(bs, [
        (0.0, 0.000, 0.996, 0.163, 0.123),
        (0.0, 0.000, 1.044, 0.163, 0.123),
    ], "DutyBelt", segs=20, power=2.4)
    bs.add_box((0.0, 0.128, 1.020), (0.056, 0.014, 0.044), "BadgeSilver", bevel=0.004)
    objs.append(bs.finalize_part(SPINE))

    # 3. Uni_Pelvis (tailored dark navy/black station duty trousers seat & hips)
    bp = MeshBuilder("Uni_Pelvis", mats)
    _loft_limb(bp, [
        (0.0, -0.004, 0.805, 0.118, 0.096),
        (0.0, -0.004, 0.875, 0.156, 0.116),
        (0.0, -0.002, 0.945, 0.160, 0.120),
        (0.0, 0.000, 1.015, 0.156, 0.116),
    ], "NavyPants", segs=20, power=2.3)
    objs.append(bp.finalize_part(PELVIS))

    # 4. Arms & Hands (navy duty shirt sleeves w/ PF&R shoulder patches + cuffed wrists + bare skin hands)
    for side, sfx in ((1, "R"), (-1, "L")):
        sx = side
        bu = MeshBuilder(f"Uni_UpperArm{sfx}", mats)
        _loft_limb(bu, [
            (sx * 0.232, -0.006, 1.132, 0.050, 0.052),
            (sx * 0.228, -0.006, 1.250, 0.054, 0.057),
            (sx * 0.218, -0.006, 1.365, 0.060, 0.064),
            (sx * 0.205, -0.007, 1.420, 0.056, 0.062),
        ], "NavyShirt", segs=16)
        # PF&R Shoulder Sleeve Patch on outer upper arm (exact outward normal +X / -X!)
        x_p = sx * 0.281
        if sx > 0:
            bu.add_quad((x_p, -0.040, 1.275), (x_p, 0.028, 1.275), (x_p, 0.028, 1.355), (x_p, -0.040, 1.355),
                        "PatchPFR", smooth=False, uvs=[(0, 0), (1, 0), (1, 1), (0, 1)])
        else:
            bu.add_quad((x_p, 0.028, 1.275), (x_p, -0.040, 1.275), (x_p, -0.040, 1.355), (x_p, 0.028, 1.355),
                        "PatchPFR", smooth=False, uvs=[(0, 0), (1, 0), (1, 1), (0, 1)])
        objs.append(bu.finalize_part((sx * SHOULDER[0], SHOULDER[1], SHOULDER[2])))

        bf = MeshBuilder(f"Uni_Forearm{sfx}", mats)
        _loft_limb(bf, [
            (sx * 0.234, 0.002, 0.892, 0.041, 0.043),
            (sx * 0.234, 0.000, 0.990, 0.045, 0.047),
            (sx * 0.232, -0.005, 1.145, 0.050, 0.052),
        ], "NavyShirt", segs=16)
        # Shirt cuff ring at wrist + wristwatch on left arm
        bf.add_cyl((sx * 0.234, 0.002, 0.902), 0.044, 0.030, 14, "NavyShirt")
        if sx < 0:
            bf.add_cyl((sx * 0.234, 0.002, 0.884), 0.041, 0.018, 14, "DutyBelt")
            bf.add_box((sx * 0.273, 0.002, 0.884), (0.012, 0.026, 0.026), "BadgeSilver", bevel=0.003)
        objs.append(bf.finalize_part((sx * ELBOW[0], ELBOW[1], ELBOW[2])))

        bh = MeshBuilder(f"Uni_Hand{sfx}", mats)
        wx, wy, wz = sx * WRIST[0], WRIST[1], WRIST[2]
        bh.add_cyl((wx, wy, wz + 0.008), 0.034, 0.034, 12, "Skin")
        bh.add_box((wx, wy + 0.002, wz - 0.038), (0.042, 0.072, 0.078), "Skin", bevel=0.014, smooth=True)
        bh.add_box((wx - sx * 0.014, wy + 0.032, wz - 0.058), (0.024, 0.026, 0.048), "Skin", rot=(0.25, 0.0, 0.0), bevel=0.008, smooth=True)
        bh.add_box((wx - sx * 0.006, wy + 0.002, wz - 0.088), (0.036, 0.068, 0.046), "Skin", bevel=0.012, smooth=True)
        objs.append(bh.finalize_part((wx, wy, wz)))

    # 5. Legs & Polished Black Firefighter Station Boots (exact min_z == 0.000!)
    for side, sfx in ((1, "R"), (-1, "L")):
        sx = side
        bt = MeshBuilder(f"Uni_Thigh{sfx}", mats)
        _loft_limb(bt, [
            (sx * 0.104, 0.004, 0.490, 0.068, 0.072),
            (sx * 0.103, 0.002, 0.680, 0.078, 0.082),
            (sx * 0.100, -0.002, 0.900, 0.084, 0.088),
        ], "NavyPants", segs=16)
        # Sleek EMT/Firefighter side thigh utility cargo pocket
        bt.add_box((sx * 0.180, -0.004, 0.675), (0.016, 0.110, 0.130), "NavyPants", bevel=0.005, smooth=True)
        objs.append(bt.finalize_part((sx * HIP[0], HIP[1], HIP[2])))

        bsh = MeshBuilder(f"Uni_Shin{sfx}", mats)
        _loft_limb(bsh, [
            (sx * 0.108, -0.004, 0.125, 0.064, 0.068),
            (sx * 0.107, -0.006, 0.305, 0.064, 0.068),
            (sx * 0.104, 0.003, 0.505, 0.067, 0.071),
        ], "NavyPants", segs=16)
        objs.append(bsh.finalize_part((sx * KNEE[0], KNEE[1], KNEE[2])))

        bb = MeshBuilder(f"Uni_Boot{sfx}", mats)
        ax, ay = sx * ANKLE[0], ANKLE[1]
        # Ankle shaft
        bb.add_cyl((ax, ay - 0.005, 0.128), 0.052, 0.115, 14, "StationBoot")
        # Polished leather vamp & rounded toe box
        bb.add_box((ax, ay + 0.048, 0.066), (0.094, 0.258, 0.078), "StationBoot", bevel=0.022, smooth=True)
        bb.add_sphere((ax, ay + 0.145, 0.056), 0.047, 0.058, 0.036, 12, 8, "StationBoot")
        # Low-profile Vibram lug sole touching exact Z = 0.000!
        bb.add_box((ax, ay + 0.048, 0.015), (0.102, 0.292, 0.030), "BootSole", bevel=0.005)
        objs.append(bb.finalize_part((ax, ay, ANKLE[2])))

    dst = OUT_ASSETS / "pfr_station_uniform_kit.glb"
    _export_glb(objs, dst, apply_mods=False)
    return dst


# =============================================================================
# 7. ASSET #5: CROSSBODY LEATHER RADIO SLING, NOMEX HOODS, SCOTT AV-3000 HT MASK,
#    SCOTT EZ-FLO+ REGULATOR, SCOTT X3 PRO OVERLAY & YELLOW/RED/WHITE CAIRNS HELMETS
#    Each mesh's vertices are in EXACT joint-local space; scene locations ground min_y == 0.000!
# =============================================================================

def _make_crossbody_sling_mesh(name, mats, rad_scale=1.0):
    """Rich saddle-leather crossbody radio strap from left shoulder (-X) to right hip (+X) w/ Motorola APX & lapel mic."""
    b = MeshBuilder(name, mats)
    rx = 0.178 * rad_scale
    ry = 0.132 * rad_scale
    # Front diagonal path: left shoulder (-0.125, 0.05, 1.46) -> across chest -> right hip (+rx, 0.02, 1.04)
    # Back diagonal path: right hip -> up across back -> left shoulder
    pts_path = []
    # Front sweep (12 stations)
    for k in range(13):
        t = k / 12.0
        th = math.radians(122.0 - 118.0 * t)  # left shoulder -> front -> right hip
        z = 1.465 - 0.425 * t
        s_w = 1.04 if (0.15 < t < 0.85) else 0.96
        x = rx * s_w * math.cos(th)
        y = ry * s_w * math.sin(th) + 0.012 * math.sin(PI * t)
        n = Vector((math.cos(th), math.sin(th), 0.18 * (1.0 - t))).normalized()
        pts_path.append((Vector((x, y, z)), n))
    # Back sweep returning to left shoulder (12 stations)
    for k in range(1, 13):
        t = k / 12.0
        th = math.radians(4.0 - 134.0 * t)  # right hip -> across back -> behind left shoulder
        z = 1.040 + 0.425 * t
        x = rx * 1.02 * math.cos(th)
        y = ry * 1.04 * math.sin(th) - 0.010 * math.sin(PI * t)
        n = Vector((math.cos(th), math.sin(th), 0.18 * t)).normalized()
        pts_path.append((Vector((x, y, z)), n))

    # Build thick stitched leather ribbon
    width, thick = 0.042, 0.008
    grid_rows = []
    for i, (p, n) in enumerate(pts_path):
        p_prev = pts_path[i - 1][0]
        p_next = pts_path[(i + 1) % len(pts_path)][0]
        tang = (p_next - p_prev).normalized()
        side = tang.cross(n).normalized() * (width * 0.5)
        o = n * thick
        grid_rows.append([p - side, p - side + o, p + side + o, p + side])
    grid_rows.append(grid_rows[0])
    b.add_grid(grid_rows, "SaddleLeather", closed=False, out_center=lambda c: c - Vector((0.0, 0.0, c.z)), smooth=True)

    # Brushed brass buckle & trigger snap on front chest strap
    p_b, _ = pts_path[4]
    b.add_box(p_b + Vector((0, 0.010, 0)), (0.052, 0.014, 0.042), "Brass", rot=(0.0, 0.55, 0.0), bevel=0.003)

    # Molded saddle-leather Motorola APX radio holster at RIGHT hip (+X)
    hx = rx + 0.024
    hz = 1.015
    b.add_box((hx, -0.005, hz), (0.056, 0.074, 0.145), "SaddleLeather", bevel=0.010, smooth=True)
    b.add_box((hx + 0.026, -0.005, hz + 0.032), (0.012, 0.078, 0.022), "Brass", bevel=0.003)  # brass retention strap snap
    # Motorola APX 8000XE radio tucked cleanly inside leather holster
    b.add_box((hx, -0.005, hz + 0.035), (0.046, 0.062, 0.150), "PolymerBlack", bevel=0.008, smooth=True)
    b.add_box((hx + 0.022, -0.005, hz + 0.078), (0.010, 0.044, 0.028), "RadioHiVis")
    b.add_cyl((hx + 0.004, 0.016, hz + 0.195), 0.005, 0.185, 6, "PolymerBlack")  # whip antenna
    b.add_cyl((hx + 0.004, -0.014, hz + 0.118), 0.010, 0.020, 8, "SafetyYellow")  # orange/yellow emergency button

    # Shoulder Lapel Mic clipped to left-chest leather mic loop + cord running along strap!
    p_mic, _ = pts_path[2]
    mic_c = p_mic + Vector((0.0, 0.024, 0.0))
    b.add_box(mic_c, (0.044, 0.026, 0.062), "PolymerBlack", rot=(-0.35, 0.0, 0.30), bevel=0.006, smooth=True)
    b.add_box(mic_c + Vector((-0.022, 0.002, 0.004)), (0.008, 0.016, 0.026), "SafetyYellow")  # PTT button
    b.add_box(mic_c + Vector((0.0, 0.014, 0.006)), (0.026, 0.004, 0.024), "Steel")  # speaker grille
    # Mic cable running along strap to right-hip radio
    for k in range(2, 11):
        p0, n0 = pts_path[k]
        p1, n1 = pts_path[k + 1]
        b.add_tube(p0 + n0 * 0.014, p1 + n1 * 0.014, 0.0045, "PolymerBlack", segs=5)
    return b


def _make_cairns_helmet_mesh(name, mats, shell_mat, shield_mat):
    """Authentic traditional leather Cairns fire helmet with comb, duck-bill brim, brass eagle, rank shield & Bourkes."""
    b = MeshBuilder(name, mats)
    o = Vector((0.0, 0.002, 1.740))
    RX, RY, RZ = 0.104, 0.128, 0.118

    def dome(th, la, off=0.0):
        c, s = math.cos(la) ** 0.86, math.sin(la)
        rib = max(0.0, math.cos(4.0 * th)) ** 18 * 0.0045 * (1.0 - max(0.0, min(1.0, (la - 0.85) / 0.45)))
        n = Vector((math.cos(th) / RX, math.sin(th) / RY, 0.0)).normalized() * math.cos(la) + Vector((0.0, 0.0, s))
        return o + Vector((RX * c * math.cos(th), RY * c * math.sin(th), RZ * s)) + n * (rib + off)

    n = 32
    lats = [0.0, 0.16, 0.42, 0.72, 1.05, 1.34]
    ths = [TAU * k / n for k in range(n)]
    b.add_grid([[dome(t, la) for t in ths] for la in lats], shell_mat, closed=True, out_center=o, cap1=True)

    # Leather ridge comb
    for i in range(8):
        a0 = 0.90 - i * 0.28
        a1 = 0.90 - (i + 1) * 0.28
        p0 = dome(FRONT if a0 > 0 else BACK, PI * 0.5 - abs(a0), 0.004)
        p1 = dome(FRONT if a1 > 0 else BACK, PI * 0.5 - abs(a1), 0.004)
        b.add_tube(p0, p1, 0.0075, shell_mat, segs=6)

    # Duck-bill brim (short sides, long protective rear neck brim!)
    def brim(th, t):
        s = math.sin(th)
        back, front = max(0.0, -s), max(0.0, s)
        ext = 0.028 + 0.022 * front ** 2 + 0.082 * back ** 2.2
        drop = 0.010 + 0.004 * front + 0.042 * back ** 2
        rad = Vector((RX * math.cos(th), RY * math.sin(th), 0.0))
        return o + rad + rad.normalized() * ext * t + Vector((0.0, 0.0, 0.002 - drop * max(t, 0.0) ** 1.35))

    m = 28
    bt = [TAU * k / m for k in range(m)]
    prof = [(0.0, 0.002), (0.55, 0.002), (1.0, 0.001), (1.0, -0.005), (0.50, -0.005), (0.0, -0.004)]
    b.add_grid([[brim(t, q) + Vector((0, 0, h)) for t in bt] for q, h in prof], shell_mat, closed=True,
               out_center=lambda c: Vector((0, 0, 1)) if c.z > o.z - 0.002 else Vector((0, 0, -1)))

    # Black leather hatband + underside liner
    b.add_grid([[dome(t, la, 0.0025) for t in bt] for la in (0.02, 0.11)], "PolymerBlack", closed=True, out_center=o)
    b.add_cyl((0.0, 0.002, 1.734), 0.092, 0.012, 16, "PolymerBlack")

    # Lime reflective tetrahedrons around crown
    for deg in (25, 155, 205, 250, 290, 335):
        a = math.radians(deg)
        p0 = dome(a - 0.22, 0.18, 0.003)
        p1 = dome(a + 0.22, 0.18, 0.003)
        p2 = dome(a, 0.56, 0.003)
        vs = [b.bm.verts.new(p) for p in (p0, p1, p2)]
        f = b.bm.faces.new(vs)
        f.material_index = b.m("ReflectLime")
        f.normal_update()
        if f.normal.dot((f.calc_center_median() - o)) < 0:
            f.normal_flip()

    # Front curved leather rank shield (exact outward normal +Y, L->R text!)
    b.add_quad((0.052, 0.148, 1.742), (-0.052, 0.148, 1.742), (-0.044, 0.130, 1.882), (0.044, 0.130, 1.882),
               shield_mat, smooth=False, uvs=[(0, 0), (1, 0), (1, 1), (0, 1)])
    b.add_box((0.0, 0.136, 1.812), (0.098, 0.010, 0.136), "Brass", rot=(-0.12, 0.0, 0.0), bevel=0.002)

    # Brass Cairns Eagle frontpiece holder
    b.add_tube((0.0, 0.068, 1.856), (0.0, 0.144, 1.894), 0.011, "Brass", segs=8)
    for sx in (-1, 1):
        b.add_tube((sx * 0.008, 0.104, 1.874), (sx * 0.042, 0.072, 1.854), 0.006, "Brass", segs=6)

    # Flip-down Bourke eye shields (clear-tinted lenses on brass mounts)
    for sx in (-1, 1):
        b.add_box((sx * 0.078, 0.118, 1.758), (0.054, 0.010, 0.042), "VisorClear", rot=(0.0, 0.0, -sx * 0.42), bevel=0.002)
        b.add_cyl((sx * 0.054, 0.128, 1.752), 0.005, 0.018, 6, "Brass")

    return b


def build_radio_sling_scott_kit():
    _reset_scene()
    scott_img = make_scott_cylinder_wrap("Scott_X3_Wrap")
    sh_ff = make_helmet_shield_tex("Shield_FF", "firefighter")
    sh_off = make_helmet_shield_tex("Shield_Officer", "officer")
    sh_chf = make_helmet_shield_tex("Shield_Chief", "chief")

    mats = {
        "SaddleLeather": _pbr_mat("SaddleLeather", (0.28, 0.13, 0.055), roughness=0.46, coat=0.28),
        "Brass": _pbr_mat("Brass", (0.86, 0.62, 0.18), metallic=0.95, roughness=0.22),
        "Steel": _pbr_mat("Steel", (0.68, 0.70, 0.74), metallic=0.92, roughness=0.26),
        "PolymerBlack": _pbr_mat("PolymerBlack", (0.030, 0.032, 0.036), roughness=0.42),
        "RubberEPDM": _pbr_mat("RubberEPDM", (0.022, 0.022, 0.025), roughness=0.62),
        "RadioHiVis": _pbr_mat("RadioHiVis", (0.68, 0.96, 0.06), roughness=0.36),
        "SafetyYellow": _pbr_mat("SafetyYellow", (0.94, 0.72, 0.04), roughness=0.36),
        "ScottRed": _pbr_mat("ScottRed", (0.84, 0.05, 0.06), roughness=0.30, coat=0.45),
        "ScottWrap": _pbr_mat("ScottWrap", (1.0, 1.0, 1.0), roughness=0.28, coat=0.4, image=scott_img),
        "LEDGreen": _pbr_mat("LEDGreen", (0.10, 1.0, 0.22), roughness=0.2, emission=(0.10, 1.0, 0.22), emission_strength=2.6),
        "NomexCream": _pbr_mat("NomexCream", (0.82, 0.79, 0.71), roughness=0.90),
        "VisorClear": _pbr_mat("VisorClear", (0.16, 0.22, 0.26), metallic=0.18, roughness=0.04, coat=1.0, alpha=0.42),
        "ReflectLime": _pbr_mat("ReflectLime", (0.66, 1.0, 0.04), roughness=0.26, metallic=0.12),
        "HelmetYellow": _pbr_mat("HelmetYellow", (0.94, 0.72, 0.04), roughness=0.26, coat=0.72),
        "HelmetRed": _pbr_mat("HelmetRed", (0.72, 0.04, 0.05), roughness=0.24, coat=0.76),
        "HelmetWhite": _pbr_mat("HelmetWhite", (0.95, 0.96, 0.98), roughness=0.22, coat=0.80),
        "ShieldFF": _pbr_mat("ShieldFF", (1.0, 1.0, 1.0), roughness=0.36, image=sh_ff),
        "ShieldOfficer": _pbr_mat("ShieldOfficer", (1.0, 1.0, 1.0), roughness=0.36, image=sh_off),
        "ShieldChief": _pbr_mat("ShieldChief", (1.0, 1.0, 1.0), roughness=0.36, image=sh_chf),
    }

    # Helper to finalize each modular kit piece in EXACT joint-local vertex coords while grounding display Z = 0.000!
    objs = []
    display_x = -1.35

    def add_piece(builder, pivot, dx_step=0.42):
        nonlocal display_x
        piv = Vector(pivot)
        min_local_z = min(v.co.z - piv.z for v in builder.bm.verts)
        ob = builder.finalize_part(pivot, location=(display_x, 0.0, -min_local_z))
        objs.append(ob)
        display_x += dx_step

    # 1. Crossbody Leather Radio Sling (Station Uniform tight fit) — Joint: Chest
    add_piece(_make_crossbody_sling_mesh("Radio_Sling_Uniform", mats, rad_scale=1.02), CHEST, 0.48)

    # 2. Crossbody Leather Radio Sling (Turnout Coat outer fit) — Joint: Chest
    add_piece(_make_crossbody_sling_mesh("Radio_Sling_Turnout", mats, rad_scale=1.24), CHEST, 0.48)

    # 3. Nomex Cream/Natural Flash Hood Pulled Down Around Neck (dons BEFORE coat!) — Joint: Neck
    bhd = MeshBuilder("Nomex_Hood_Down", mats)
    pts = []
    for i in range(21):
        a = TAU * i / 20.0
        fr = max(0.0, math.sin(a))
        c = Vector((math.cos(a) * 0.072, -0.012 + math.sin(a) * (0.076 + 0.006 * fr), 1.544 - 0.022 * fr))
        o = Vector((math.cos(a), math.sin(a), 0.0))
        ring = []
        for k in range(8):
            ang = TAU * k / 8.0
            r = 0.022 * (1.0 + 0.16 * math.sin(6 * a + 2 * ang))
            ring.append(c + o * r * math.cos(ang) * 0.90 + Vector((0.0, 0.0, r * math.sin(ang) * 1.45)))
        pts.append(ring)
    bhd.add_grid(pts, "NomexCream", closed=True,
                 out_center=lambda q: q - (Vector((0, -0.012, 1.544)) + Vector((q.x, q.y + 0.012, 0)).normalized() * 0.072))
    # Bib apron tucking down inside collar
    _loft_limb(bhd, [
        (0.0, -0.012, 1.462, 0.088, 0.088),
        (0.0, -0.012, 1.525, 0.078, 0.082),
    ], "NomexCream", segs=18, cap0=False, cap1=False)
    add_piece(bhd, NECK, 0.34)

    # 4. Nomex Cream Flash Hood Pulled UP Over Head & Mask Perimeter (Mask-Up Step 3!) — Joint: Head
    bhu = MeshBuilder("Nomex_Hood_Up", mats)
    # Full head balaclava wrap with face opening matching Scott AV-3000 HT mask perimeter!
    lons = [math.radians(a) for a in range(-180, 180, 18)]
    lats = [math.radians(a) for a in (-78, -56, -34, -12, 10, 32, 54, 74)]
    h_rows = []
    for la in lats:
        row = []
        cl, sl = math.cos(la), math.sin(la)
        for lo in lons:
            x = math.sin(lo) * cl * 0.094
            y = math.cos(lo) * cl * 0.112
            z = sl * 0.130
            # Pull front face area slightly inward behind the Scott AV-3000 mask seal so it frames the mask cleanly!
            if y > 0.045 and -0.082 < z < 0.055 and abs(x) < 0.068:
                y = 0.058
            row.append(HC + Vector((x, y, z)))
        h_rows.append(row)
    bhu.add_grid(h_rows, "NomexCream", closed=True, out_center=HC, cap0=False, cap1=True)
    # Neck bib skirt draping down over standing coat collar
    _loft_limb(bhu, [
        (0.0, -0.010, 1.485, 0.094, 0.096),
        (0.0, -0.006, 1.565, 0.086, 0.094),
        (0.0, 0.000, 1.615, 0.084, 0.096),
    ], "NomexCream", segs=18, cap0=False, cap1=False)
    add_piece(bhu, HEAD, 0.36)

    # 5. 3M Scott AV-3000 HT Full-Facepiece SCBA Mask (Mask-Up Step 2!) — Joint: Head
    bm = MeshBuilder("Scott_AV3000_Mask", mats)
    # Black EPDM perimeter face-seal gasket wrapping cheeks, brow, and chin
    m_pts = []
    for k in range(21):
        a = TAU * k / 20.0
        cx = 0.072 * math.cos(a)
        cz = -0.012 + 0.084 * math.sin(a)
        cy = 0.086 - 0.018 * (math.cos(a) ** 2) - 0.008 * max(0.0, -math.sin(a))
        c = HC + Vector((cx, cy, cz))
        rad_dir = Vector((math.cos(a), 0.15, math.sin(a))).normalized()
        ring = []
        for j in range(6):
            b_ang = TAU * j / 6.0
            ring.append(c + rad_dir * (0.014 * math.cos(b_ang)) + Vector((0.0, 0.016 * math.sin(b_ang), 0.0)))
        m_pts.append(ring)
    bm.add_grid(m_pts, "RubberEPDM", closed=True, out_center=HC + Vector((0, 0.04, -0.01)))
    # Sculpted curved panoramic polycarbonate visor lens (sitting cleanly in front of eyes/nose!)
    v_rows = []
    for iz in range(5):
        vz = -0.068 + iz * 0.032
        row = []
        for ix in range(7):
            t = -1.0 + 2.0 * ix / 6.0
            vx = t * 0.068 * (1.0 - 0.18 * ((vz + 0.01) / 0.07) ** 2)
            vy = 0.128 - 0.028 * t * t - 0.012 * ((vz + 0.005) / 0.07) ** 2
            row.append(HC + Vector((vx, vy, vz)))
        v_rows.append(row)
    bm.add_grid(v_rows, "VisorClear", closed=False, out_center=HC + Vector((0, 0.02, -0.01)))
    # Internal black rubber nosecup + center quarter-turn regulator port bay + dual side voice-emitter ports
    bm.add_sphere(HC + Vector((0.0, 0.114, -0.044)), 0.034, 0.026, 0.030, 12, 8, "RubberEPDM")
    bm.add_cyl(HC + Vector((0.0, 0.132, -0.062)), 0.028, 0.024, 14, "PolymerBlack", axis="Y")
    bm.add_cyl(HC + Vector((0.0, 0.144, -0.062)), 0.022, 0.008, 12, "Steel", axis="Y")
    for sx in (-1, 1):
        bm.add_cyl(HC + Vector((sx * 0.052, 0.110, -0.052)), 0.018, 0.016, 10, "PolymerBlack", axis="X", rot=(0.0, 0.0, -sx * 0.45))
        bm.add_cyl(HC + Vector((sx * 0.056, 0.114, -0.052)), 0.013, 0.006, 10, "Steel", axis="X", rot=(0.0, 0.0, -sx * 0.45))
        # Kevlar 4-point head harness temple & cheek straps
        bm.add_tube(HC + Vector((sx * 0.070, 0.072, 0.036)), HC + Vector((sx * 0.066, -0.072, 0.044)), 0.008, "RubberEPDM", segs=5)
        bm.add_tube(HC + Vector((sx * 0.068, 0.074, -0.048)), HC + Vector((sx * 0.062, -0.072, -0.038)), 0.008, "RubberEPDM", segs=5)
    bm.add_box(HC + Vector((0.0, -0.088, 0.008)), (0.095, 0.014, 0.102), "RubberEPDM", bevel=0.005)  # Kevlar rear net pad
    add_piece(bm, HEAD, 0.36)

    # 6. 3M Scott EZ-Flo+ Mask-Mounted Regulator + Breathing Hose (Mask-Up Step 5!) — Joint: Head
    br = MeshBuilder("Scott_EZFlo_Regulator", mats)
    reg_c = HC + Vector((0.0, 0.168, -0.066))
    br.add_cyl(reg_c, 0.035, 0.044, 16, "PolymerBlack", axis="Y")
    br.add_cyl(reg_c + Vector((0.0, 0.022, 0.0)), 0.028, 0.010, 14, "ScottRed", axis="Y")  # iconic Scott red purge face
    br.add_box(reg_c + Vector((0.0, 0.002, 0.034)), (0.028, 0.024, 0.014), "ScottRed", bevel=0.003)  # top air-saver switch
    for sx in (-1, 1):
        br.add_box(reg_c + Vector((sx * 0.036, -0.004, 0.0)), (0.010, 0.016, 0.022), "SafetyYellow", bevel=0.002)
    # Corrugated low-pressure rubber breathing hose sweeping down-left toward left shoulder SCBA line
    hose_pts = [
        reg_c + Vector((-0.022, -0.004, -0.016)),
        reg_c + Vector((-0.062, -0.018, -0.056)),
        reg_c + Vector((-0.096, -0.046, -0.118)),
        reg_c + Vector((-0.118, -0.088, -0.184)),
    ]
    for i in range(len(hose_pts) - 1):
        br.add_tube(hose_pts[i], hose_pts[i + 1], 0.0125, "RubberEPDM", segs=8)
    add_piece(br, HEAD, 0.36)

    # 7. 3M Scott Air-Pak X3 Pro SCBA Detail Upgrade Overlay — Joint: SCBA_Pack
    bsx = MeshBuilder("Scott_X3Pro_Overlay", mats)
    # Iconic Scott X3 Pro silver/red side buddy-indicator pods & high-vis backframe branding accents
    for sx in (-1, 1):
        bsx.add_box((sx * 0.114, -0.220, 1.355), (0.026, 0.048, 0.082), "ScottRed", bevel=0.006)
        bsx.add_box((sx * 0.126, -0.220, 1.365), (0.010, 0.026, 0.038), "LEDGreen")  # Scott Pak-Alert buddy lights
        bsx.add_box((sx * 0.106, -0.195, 1.135), (0.022, 0.036, 0.140), "Steel", bevel=0.004)
    # Bright 3M Scott X3 Pro top carry handle + upper cylinder collar shield
    bsx.add_tube((-0.075, -0.200, 1.455), (0.075, -0.200, 1.455), 0.012, "ScottRed", segs=8)
    bsx.add_box((0.0, -0.354, 1.280), (0.085, 0.010, 0.180), "ScottWrap", bevel=0.002)
    add_piece(bsx, PACK, 0.40)

    # 8-10. Interchangeable PF&R Leather Cairns Helmets: Yellow (Firefighter), Red (Officer), White (Chief C4)!
    add_piece(_make_cairns_helmet_mesh("Helmet_Shell_Yellow", mats, "HelmetYellow", "ShieldFF"), HELMET, 0.40)
    add_piece(_make_cairns_helmet_mesh("Helmet_Shell_Red", mats, "HelmetRed", "ShieldOfficer"), HELMET, 0.40)
    add_piece(_make_cairns_helmet_mesh("Helmet_Shell_White", mats, "HelmetWhite", "ShieldChief"), HELMET, 0.40)

    dst = OUT_ASSETS / "pfr_radio_sling_scott.glb"
    _export_glb(objs, dst, apply_mods=False)
    return dst


# =============================================================================
# 8. MAIN ENTRYPOINT & STRICT VALIDATION
# =============================================================================

def main():
    OUT_ASSETS.mkdir(parents=True, exist_ok=True)
    print("\n=== V11-E1: Building Chief C4, Slide-Out Tray, AMR Ambulance & PF&R Uniform/Scott Kits ===", flush=True)

    specs = [
        ("v11_chief_c4_truck.glb",      build_chief_c4_truck,      (5.95, 2.08, 2.15), 7500, True),
        ("v11_chief_c4_tray.glb",       build_chief_c4_tray,       (2.10, 1.56, 0.92), 5500, False),
        ("v11_amr_ambulance.glb",       build_amr_ambulance,       (6.75, 2.38, 2.75), 7500, True),
        ("pfr_station_uniform_kit.glb", build_station_uniform_kit, None,               9500, False),
        ("pfr_radio_sling_scott.glb",   build_radio_sling_scott_kit, None,             12000, False),
    ]

    all_ok = True
    for fname, builder, tgt_dims, max_tris, check_glass in specs:
        dst = builder()
        info = _verify_glb(dst)
        ok_miny = abs(info["min_y"]) < 1e-3
        ok_tris = info["tris"] <= max_tris
        ok_glass = (not check_glass) or (not info["glass_blend"])
        ok_dims = True
        if tgt_dims is not None:
            tL, tW, tH = tgt_dims
            ok_dims = abs(info["L"] - tL) < 0.03 and abs(info["W"] - tW) < 0.03 and abs(info["H"] - tH) < 0.03
        ok = ok_miny and ok_tris and ok_glass and ok_dims
        if not ok:
            all_ok = False
        st = "PASS" if ok else "FAIL"
        print(
            f"  [{st}] {fname:28s} | L={info['L']:5.2f}m W={info['W']:4.2f}m H={info['H']:4.2f}m "
            f"| min_y={info['min_y']:+.4f} | tris={info['tris']:5d}/{max_tris} "
            f"| nodes={len(info['nodes']):2d} | {dst.stat().st_size/1024:6.1f} KB",
            flush=True,
        )
        if not ok_miny:
            print(f"         ERROR: min_y={info['min_y']:.5f} != 0.000", flush=True)
        if not ok_tris:
            print(f"         ERROR: tris={info['tris']} > {max_tris}", flush=True)
        if not ok_glass:
            print("         ERROR: GlassTinted exported with BLEND alphaMode instead of OPAQUE!", flush=True)
        if not ok_dims:
            print(f"         ERROR: dims ({info['L']:.2f},{info['W']:.2f},{info['H']:.2f}) != {tgt_dims}", flush=True)

    if not all_ok:
        sys.exit(1)
    print("\n[OK] All 5 V11-E1 GLB assets exported & strictly verified!", flush=True)


if __name__ == "__main__":
    main()
