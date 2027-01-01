#!/usr/bin/env python3
"""
V10-I PORTLAND FIRE STATION 9 — AAA LIVING INTERIOR & OFF-DUTY CREW PROPS (Blender 5.3)

Run:
  /Applications/Blender.app/Contents/MacOS/Blender --background --python scripts/build_v10_station9_interior.py

Exports 7 self-contained PBR GLBs (all procedural textures packed cleanly inside the GLBs!)
into godot_sim/assets_v4/:
  1. st9_int_kitchen_range.glb   — Commercial stainless 6-burner range + range hood + Bunn coffee maker
  2. st9_int_dining_table.glb    — Heavy solid oak 8-seat firehouse crew dining table w/ plates, mugs & benches
  3. st9_int_recliner_chair.glb  — Plush dark brown distressed leather firehouse dayroom recliner chair
  4. st9_int_dayroom_tv.glb      — Wall-mounted 65" firehouse TV w/ glowing Portland radar & BOEC turnout board
  5. st9_int_bunk_bed.glb        — Solid oak/steel firehouse dormitory twin bed w/ folded PF&R navy wool blanket & pillow
  6. st9_int_watch_desk.glb      — Watch office radio dispatch console w/ dual CAD monitors, backlit FMA 09 map, red phone & Motorola bank
  7. st9_int_gym_rack.glb        — Heavy steel power squat rack + loaded Olympic barbell w/ bumper plates + 2-tier dumbbell rack

Conventions:
  * Authored in Godot meters: X = right, Y = up, +Z = front facing viewer.
  * Converted to Blender Z-up via G2B and exported back to Godot Y-up with export_yup=True.
  * Every GLB is grounded cleanly to min_y == 0.000.
"""

import math
import shutil
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector

ROOT = Path(__file__).resolve().parent.parent
OUT_GLB = ROOT / "godot_sim" / "assets_v4"

FONT_DIR = Path("/System/Library/Fonts/Supplemental")
FONT_SANS = FONT_DIR / "Arial Bold.ttf"
FONT_BLACK = FONT_DIR / "Arial Black.ttf"
FONT_SERIF = FONT_DIR / "Georgia Bold.ttf"
FONT_MONO = FONT_DIR / "Andale Mono.ttf"

PI = math.pi
G2B = Matrix(((1, 0, 0, 0), (0, 0, -1, 0), (0, 1, 0, 0), (0, 0, 0, 1)))
SHARP_ANGLE = math.radians(36.0)

TEMP_TEX_DIR = Path(tempfile.mkdtemp(prefix="v10_st9_int_tex_"))
REPORT = []
_FONTS = {}


def T(x, y, z):
    return Matrix.Translation((x, y, z))


def R(rx=0.0, ry=0.0, rz=0.0):
    return Euler((math.radians(rx), math.radians(ry), math.radians(rz)), "XYZ").to_matrix().to_4x4()


def new_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _FONTS.clear()


# =============================================================================
# PROCEDURAL HIGH-RES TEXTURE SYNTHESIS (PACKED DIRECTLY INTO GLBS)
# =============================================================================

def _load_font(path):
    key = str(path)
    if key not in _FONTS:
        try:
            _FONTS[key] = bpy.data.fonts.load(key)
        except RuntimeError:
            _FONTS[key] = None
    return _FONTS[key]


def _text_triangles(text, font_path, res=6):
    cu = bpy.data.curves.new("tmp_txt", "FONT")
    cu.body = text
    cu.size = 1.0
    cu.extrude = 0.0
    cu.resolution_u = res
    f = _load_font(font_path)
    if f is not None:
        cu.font = f
    ob = bpy.data.objects.new("tmp_txt", cu)
    bpy.context.scene.collection.objects.link(ob)
    ev = ob.evaluated_get(bpy.context.evaluated_depsgraph_get())
    me = ev.to_mesh()
    me.calc_loop_triangles()
    v = np.array([p.co[:] for p in me.vertices], dtype=np.float64).reshape(-1, 3)
    t = np.array([lt.vertices[:] for lt in me.loop_triangles], dtype=np.int64).reshape(-1, 3)
    ev.to_mesh_clear()
    bpy.data.objects.remove(ob)
    bpy.data.curves.remove(cu)
    if len(v) == 0:
        return np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int64)
    lo, hi = v.min(0), v.max(0)
    v[:, :2] -= ((lo + hi) * 0.5)[:2]
    return v, t


def raster_text(img, text, cx, cy, col, font_path=FONT_SANS, max_w=None, height=None, align="center"):
    """Draw anti-aliased crisp text onto (H, W, 3) float image (row 0 = top)."""
    H, W, _ = img.shape
    v, t = _text_triangles(text, font_path, res=5)
    if len(v) == 0:
        return
    ext = np.maximum(v.max(0) - v.min(0), 1e-6)
    k = min((max_w / ext[0]) if max_w else 1e9, (height / ext[1]) if height else 1e9)
    w_px = ext[0] * k
    if align == "left":
        cx = cx + w_px * 0.5
    elif align == "right":
        cx = cx - w_px * 0.5
    px = cx + v[:, 0] * k
    py = cy - v[:, 1] * k
    mask = np.zeros((H, W), dtype=bool)
    for a, b, c in t:
        xs, ys = px[[a, b, c]], py[[a, b, c]]
        x0, x1 = max(int(xs.min()), 0), min(int(xs.max()) + 2, W)
        y0, y1 = max(int(ys.min()), 0), min(int(ys.max()) + 2, H)
        if x1 <= x0 or y1 <= y0:
            continue
        gx, gy = np.meshgrid(np.arange(x0, x1) + 0.5, np.arange(y0, y1) + 0.5)
        e0 = (xs[1] - xs[0]) * (gy - ys[0]) - (ys[1] - ys[0]) * (gx - xs[0])
        e1 = (xs[2] - xs[1]) * (gy - ys[1]) - (ys[2] - ys[1]) * (gx - xs[1])
        e2 = (xs[0] - xs[2]) * (gy - ys[2]) - (ys[0] - ys[2]) * (gx - xs[2])
        inside = ((e0 >= 0) & (e1 >= 0) & (e2 >= 0)) | ((e0 <= 0) & (e1 <= 0) & (e2 <= 0))
        mask[y0:y1, x0:x1] |= inside
    img[mask] = col


def draw_rect(img, x0, y0, x1, y1, col):
    H, W, _ = img.shape
    ix0, ix1 = max(0, int(round(x0))), min(W, int(round(x1)))
    iy0, iy1 = max(0, int(round(y0))), min(H, int(round(y1)))
    if ix1 > ix0 and iy1 > iy0:
        img[iy0:iy1, ix0:ix1] = col


def draw_rect_outline(img, x0, y0, x1, y1, col, t=2):
    draw_rect(img, x0, y0, x1, y0 + t, col)
    draw_rect(img, x0, y1 - t, x1, y1, col)
    draw_rect(img, x0, y0, x0 + t, y1, col)
    draw_rect(img, x1 - t, y0, x1, y1, col)


def draw_line(img, x0, y0, x1, y1, col, width=2.0):
    H, W, _ = img.shape
    pad = int(math.ceil(width)) + 2
    ix0 = max(0, int(min(x0, x1)) - pad)
    ix1 = min(W, int(max(x0, x1)) + pad)
    iy0 = max(0, int(min(y0, y1)) - pad)
    iy1 = min(H, int(max(y0, y1)) + pad)
    if ix1 <= ix0 or iy1 <= iy0:
        return
    gx, gy = np.meshgrid(np.arange(ix0, ix1) + 0.5, np.arange(iy0, iy1) + 0.5)
    dx, dy = x1 - x0, y1 - y0
    l2 = max(dx * dx + dy * dy, 1e-6)
    t = np.clip(((gx - x0) * dx + (gy - y0) * dy) / l2, 0.0, 1.0)
    dist = np.hypot(gx - (x0 + t * dx), gy - (y0 + t * dy))
    img[iy0:iy1, ix0:ix1][dist <= width * 0.5] = col


def draw_disc(img, cx, cy, r, col):
    H, W, _ = img.shape
    ix0, ix1 = max(0, int(cx - r - 1)), min(W, int(cx + r + 2))
    iy0, iy1 = max(0, int(cy - r - 1)), min(H, int(cy + r + 2))
    if ix1 <= ix0 or iy1 <= iy0:
        return
    gx, gy = np.meshgrid(np.arange(ix0, ix1) + 0.5, np.arange(iy0, iy1) + 0.5)
    img[iy0:iy1, ix0:ix1][(gx - cx) ** 2 + (gy - cy) ** 2 <= r * r] = col


def _save_temp_png(arr_rgb, fname):
    h, w, c = arr_rgb.shape
    if c == 3:
        rgba = np.dstack([arr_rgb, np.ones((h, w), dtype=np.float32)])
    else:
        rgba = arr_rgb
    path = TEMP_TEX_DIR / fname
    img = bpy.data.images.new(path.stem, width=w, height=h, alpha=True)
    img.pixels.foreach_set(np.flipud(np.clip(rgba, 0.0, 1.0)).astype(np.float32).ravel())
    img.filepath_raw = str(path)
    img.file_format = "PNG"
    img.save()
    bpy.data.images.remove(img)
    return path


def build_all_textures():
    """Generate crisp procedural PBR & glowing UI screen textures in TEMP_TEX_DIR."""
    paths = {}

    # 1. Warm Firehouse Quarter-Sawn White Oak Plank Texture (512x512)
    n = 512
    rng = np.random.default_rng(109)
    y, x = np.mgrid[0:n, 0:n] / float(n)
    planks = 6
    plank_id = np.floor(y * planks).astype(int)
    plank_v = (y * planks) % 1.0
    plank_tint = np.array([0.92, 1.03, 0.96, 1.06, 0.90, 1.00])[plank_id][..., None]
    wob = (
        0.045 * np.sin(2 * PI * (2.0 * x + plank_id * 0.37))
        + 0.020 * np.sin(2 * PI * (5.0 * x + 1.3 * y + plank_id * 0.71))
        + 0.008 * np.sin(2 * PI * (13.0 * x + 3.0 * y))
    )
    rings = 0.5 + 0.5 * np.sin(2 * PI * (16.0 * (plank_v + wob)))
    fine = np.repeat(rng.random((n, 1)) * 0.5 + 0.5, n, axis=1)
    fine_x = np.kron(rng.random((n // 2, n // 16)), np.ones((2, 16)))[:n, :n]
    grain = np.clip(0.55 * rings + 0.25 * fine + 0.20 * fine_x, 0.0, 1.0)[..., None]
    c_dark = np.array([0.23, 0.125, 0.055])
    c_light = np.array([0.48, 0.305, 0.155])
    oak = (c_dark * (1.0 - grain) + c_light * grain) * plank_tint
    seam = (plank_v < 0.016) | (plank_v > 0.984)
    oak[seam] *= 0.42
    paths["oak"] = _save_temp_png(oak, "st9_oak.png")

    # 2. Warm Espresso / Saddle-Brown Distressed Full-Grain Leather Texture (512x512)
    rng = np.random.default_rng(209)
    n = 512
    coarse = np.kron(rng.random((n // 16, n // 16)), np.ones((16, 16)))
    mid = np.kron(rng.random((n // 4, n // 4)), np.ones((4, 4)))
    fine = rng.random((n, n))
    # Smooth pebbles via 3x3 average
    peb = (mid + np.roll(mid, 1, 0) + np.roll(mid, -1, 0) + np.roll(mid, 1, 1) + np.roll(mid, -1, 1)) * 0.2
    val = np.clip(0.45 * coarse + 0.38 * peb + 0.17 * fine, 0.0, 1.0)[..., None]
    l_dark = np.array([0.145, 0.072, 0.038])
    l_warm = np.array([0.320, 0.170, 0.092])
    leather = l_dark * (1.0 - val) + l_warm * val
    paths["leather"] = _save_temp_png(leather, "st9_leather.png")

    # 3. Fine Brushed Commercial Stainless Steel Texture (512x512)
    rng = np.random.default_rng(309)
    n = 512
    streaks = np.repeat(rng.normal(0.0, 0.014, (n, 1)), n, axis=1)
    micro = np.kron(rng.normal(0.0, 0.010, (n, n // 32)), np.ones((1, 32)))
    sheen = 0.022 * np.sin(np.linspace(0, 3 * PI, n))[None, :]
    sval = np.clip(0.80 + streaks + micro + sheen, 0.72, 0.89)[..., None]
    stainless = sval * np.array([0.96, 0.98, 1.00])
    paths["stainless"] = _save_temp_png(stainless, "st9_stainless.png")

    # 4. PF&R Navy Wool Firehouse Blanket w/ Crimson & Gold Heritage Stripes (512x512)
    rng = np.random.default_rng(409)
    n = 512
    yy, xx = np.mgrid[0:n, 0:n]
    twill = (((xx + yy) % 4) < 2).astype(np.float32) * 0.08 + rng.normal(0.0, 0.03, (n, n))
    wool = np.clip(np.array([0.055, 0.095, 0.215]) + twill[..., None] * np.array([0.12, 0.16, 0.24]), 0.02, 0.35)
    # Heritage firehouse stripe band near U/V header edge (V in [0.16..0.28])
    vn = yy / float(n)
    gold_band = ((vn > 0.155) & (vn < 0.178)) | ((vn > 0.252) & (vn < 0.275))
    crimson_band = (vn >= 0.188) & (vn <= 0.242)
    wool[gold_band] = np.array([0.80, 0.58, 0.12]) + twill[gold_band, None] * 0.18
    wool[crimson_band] = np.array([0.52, 0.045, 0.045]) + twill[crimson_band, None] * 0.14
    paths["wool_navy"] = _save_temp_png(wool, "st9_wool_navy.png")

    # 5. Speckled Vulcanized Gym Rubber Floor Mat (256x256)
    rng = np.random.default_rng(509)
    n = 256
    mat_img = np.full((n, n, 3), np.array([0.042, 0.044, 0.048]), dtype=np.float32)
    noise = rng.random((n, n))
    mat_img[noise > 0.94] = np.array([0.22, 0.23, 0.25])
    mat_img[noise > 0.985] = np.array([0.48, 0.12, 0.10])
    mat_img[noise > 0.993] = np.array([0.12, 0.28, 0.50])
    paths["rubber_mat"] = _save_temp_png(mat_img, "st9_rubber_mat.png")

    # 6. 65" Dayroom TV: Live Portland Doppler Weather Radar + BOEC Station 9 Turnout Board (1024x576)
    W, H = 1024, 576
    tv = np.full((H, W, 3), np.array([0.025, 0.040, 0.068]), dtype=np.float32)
    # Top status bar
    draw_rect(tv, 0, 0, W, 56, np.array([0.06, 0.09, 0.15]))
    draw_rect(tv, 0, 54, W, 58, np.array([0.82, 0.12, 0.08]))
    draw_rect(tv, 16, 11, 212, 45, np.array([0.74, 0.06, 0.06]))
    raster_text(tv, "PF&R STATION 9", 114, 28, np.array([0.98, 0.96, 0.92]), FONT_BLACK, max_w=180, height=22)
    raster_text(tv, "LIVE PDX WEATHER RADAR & BOEC TURNOUT BOARD", 525, 28, np.array([0.85, 0.92, 0.98]), FONT_SANS, max_w=540, height=19)
    raster_text(tv, "52 F  RAIN", 928, 28, np.array([0.38, 0.92, 0.98]), FONT_BLACK, max_w=150, height=21)

    # Left panel: Portland Doppler Weather Radar (X in [18..594], Y in [72..558])
    rx0, ry0, rx1, ry1 = 18, 72, 594, 558
    draw_rect(tv, rx0, ry0, rx1, ry1, np.array([0.020, 0.036, 0.055]))
    # Subtle tactical street/lat-lon grid
    for gx in range(rx0 + 48, rx1, 48):
        draw_line(tv, gx, ry0, gx, ry1, np.array([0.05, 0.09, 0.14]), 1.2)
    for gy in range(ry0 + 48, ry1, 48):
        draw_line(tv, rx0, gy, rx1, gy, np.array([0.05, 0.09, 0.14]), 1.2)
    # Willamette River & Columbia River blue channels
    w_river = [(140, 74), (165, 160), (205, 260), (232, 365), (218, 465), (230, 556)]
    for a, b in zip(w_river, w_river[1:]):
        draw_line(tv, a[0], a[1], b[0], b[1], np.array([0.07, 0.24, 0.44]), 18.0)
    c_river = [(20, 128), (185, 118), (380, 148), (592, 164)]
    for a, b in zip(c_river, c_river[1:]):
        draw_line(tv, a[0], a[1], b[0], b[1], np.array([0.07, 0.24, 0.44]), 20.0)
    # I-5, I-84, I-205, SE Chavez Blvd highways
    draw_line(tv, 238, 74, 210, 556, np.array([0.30, 0.36, 0.42]), 3.5)
    draw_line(tv, 225, 265, 592, 235, np.array([0.30, 0.36, 0.42]), 3.5)
    draw_line(tv, 472, 74, 495, 556, np.array([0.28, 0.34, 0.40]), 3.0)
    draw_line(tv, 336, 225, 336, 495, np.array([0.82, 0.72, 0.20]), 3.0)  # SE Cesar Chavez Blvd
    # Doppler rain echoes sweeping across East Portland & Mt. Tabor!
    gy_r, gx_r = np.mgrid[ry0:ry1, rx0:rx1].astype(np.float32)
    echo = (
        0.85 * np.exp(-(((gx_r - 365) / 115.0) ** 2 + ((gy_r - 305) / 82.0) ** 2))
        + 0.72 * np.exp(-(((gx_r - 245) / 95.0) ** 2 + ((gy_r - 360) / 70.0) ** 2))
        + 0.95 * np.exp(-(((gx_r - 455) / 78.0) ** 2 + ((gy_r - 240) / 56.0) ** 2))
        + 0.55 * np.exp(-(((gx_r - 175) / 80.0) ** 2 + ((gy_r - 220) / 65.0) ** 2))
    )
    echo += 0.14 * np.sin(gx_r * 0.065) * np.cos(gy_r * 0.075)
    sub = tv[ry0:ry1, rx0:rx1]
    m_lt = (echo > 0.26) & (echo <= 0.48)
    m_md = (echo > 0.48) & (echo <= 0.72)
    m_hv = (echo > 0.72) & (echo <= 0.92)
    m_pk = echo > 0.92
    sub[m_lt] = sub[m_lt] * 0.35 + np.array([0.05, 0.62, 0.22]) * 0.65
    sub[m_md] = sub[m_md] * 0.25 + np.array([0.16, 0.88, 0.14]) * 0.75
    sub[m_hv] = sub[m_hv] * 0.20 + np.array([0.96, 0.82, 0.08]) * 0.80
    sub[m_pk] = sub[m_pk] * 0.18 + np.array([0.96, 0.26, 0.06]) * 0.82
    # Radar range rings centered on Station 9 (336, 338)
    stx, sty = 336, 338
    ang = np.linspace(0, 2 * PI, 120)
    for rr in (55, 115, 185):
        xs_c = stx + rr * np.cos(ang)
        ys_c = sty + rr * np.sin(ang)
        for p0, p1 in zip(zip(xs_c, ys_c), zip(xs_c[1:], ys_c[1:])):
            draw_line(tv, p0[0], p0[1], p1[0], p1[1], np.array([0.24, 0.54, 0.64]), 1.3)
    draw_line(tv, stx, sty, stx + 170, sty - 75, np.array([0.30, 0.95, 0.55]), 2.2)
    draw_disc(tv, stx, sty, 9.5, np.array([1.0, 0.12, 0.08]))
    draw_disc(tv, stx, sty, 4.0, np.array([1.0, 0.96, 0.85]))
    raster_text(tv, "STA 9", stx + 42, sty - 16, np.array([1.0, 0.96, 0.80]), FONT_BLACK, max_w=70, height=16)
    raster_text(tv, "MT TABOR", 482, 335, np.array([0.90, 0.95, 0.92]), FONT_SANS, max_w=95, height=14)
    raster_text(tv, "KRTX DOPPLER LIVE", rx0 + 14, ry0 + 22, np.array([0.65, 0.96, 0.82]), FONT_BLACK, max_w=190, height=15, align="left")
    draw_rect_outline(tv, rx0, ry0, rx1, ry1, np.array([0.24, 0.42, 0.58]), 2)

    # Right panel: BOEC Station 9 Turnout Board (X in [612..1006], Y in [72..558])
    bx0, by0, bx1, by1 = 612, 72, 1006, 558
    draw_rect(tv, bx0, by0, bx1, by1, np.array([0.032, 0.048, 0.078]))
    draw_rect_outline(tv, bx0, by0, bx1, by1, np.array([0.24, 0.42, 0.58]), 2)
    draw_rect(tv, bx0 + 2, by0 + 2, bx1 - 2, by0 + 40, np.array([0.08, 0.14, 0.24]))
    raster_text(tv, "BOEC UNIT STATUS — FMA 09", (bx0 + bx1) * 0.5, by0 + 21, np.array([0.96, 0.86, 0.34]), FONT_BLACK, max_w=360, height=18)

    units = [
        ("E9",  "IN QUARTERS • BAY 1",  np.array([0.10, 0.72, 0.30]), np.array([0.96, 1.00, 0.96])),
        ("E9B", "RESERVE • BAY 2",      np.array([0.78, 0.52, 0.06]), np.array([1.00, 0.96, 0.86])),
        ("C3",  "BATTALION 3 • ACTIVE", np.array([0.12, 0.44, 0.72]), np.array([0.92, 0.98, 1.00])),
    ]
    for i, (code, status, bg, fg) in enumerate(units):
        uy0 = by0 + 54 + i * 70
        draw_rect(tv, bx0 + 14, uy0, bx1 - 14, uy0 + 58, np.array([0.055, 0.080, 0.125]))
        draw_rect(tv, bx0 + 14, uy0, bx0 + 96, uy0 + 58, bg)
        raster_text(tv, code, bx0 + 55, uy0 + 29, fg, FONT_BLACK, max_w=68, height=28)
        raster_text(tv, status, bx0 + 110, uy0 + 29, np.array([0.92, 0.95, 0.98]), FONT_SANS, max_w=260, height=17, align="left")

    # Recent BOEC CAD log
    ly0 = by0 + 276
    draw_rect(tv, bx0 + 14, ly0, bx1 - 14, ly0 + 30, np.array([0.46, 0.06, 0.06]))
    raster_text(tv, "RECENT FMA 09 DISPATCH LOG", (bx0 + bx1) * 0.5, ly0 + 15, np.array([1.0, 0.95, 0.90]), FONT_BLACK, max_w=340, height=15)
    logs = [
        ("14:18  SE HAWTHORNE & 37TH", "ALARM - CLEAR"),
        ("13:42  1706 SE CHAVEZ BLVD", "EMS CODE 3"),
        ("12:15  SE BELMONT & 34TH",   "MVA - MINOR"),
        ("10:50  MT TABOR RES 6",      "HYDRANT TEST"),
    ]
    for i, (addr, kind) in enumerate(logs):
        ry = ly0 + 48 + i * 42
        draw_rect(tv, bx0 + 14, ry - 14, bx1 - 14, ry + 20, np.array([0.045, 0.066, 0.102]))
        raster_text(tv, addr, bx0 + 24, ry - 1, np.array([0.88, 0.93, 0.98]), FONT_SANS, max_w=225, height=13, align="left")
        raster_text(tv, kind, bx1 - 24, ry + 7, np.array([0.45, 0.90, 0.65]), FONT_SANS, max_w=125, height=12, align="right")
    paths["tv_screen"] = _save_temp_png(tv, "st9_tv_radar_turnout.png")

    # 7. Watch Desk Left CAD Monitor (640x400)
    W, H = 640, 400
    cad_l = np.full((H, W, 3), np.array([0.022, 0.038, 0.064]), dtype=np.float32)
    draw_rect(cad_l, 0, 0, W, 44, np.array([0.07, 0.13, 0.24]))
    draw_rect(cad_l, 0, 42, W, 46, np.array([0.20, 0.78, 0.96]))
    raster_text(cad_l, "BOEC 911 CAD — STATION 9 WATCH CONSOLE", 320, 22, np.array([0.92, 0.97, 1.0]), FONT_BLACK, max_w=590, height=17)
    rows = [
        ("INC #26-0941", "3720 SE HAWTHORNE", "COMM ALARM",   np.array([0.98, 0.76, 0.14])),
        ("INC #26-0938", "3912 SE DIVISION",  "EMS PRIORITY", np.array([0.95, 0.24, 0.20])),
        ("INC #26-0931", "3345 SE BELMONT",   "WIRES DOWN",   np.array([0.28, 0.86, 0.98])),
        ("INC #26-0924", "1706 SE CHAVEZ",    "E9 IN QTRS",   np.array([0.22, 0.92, 0.42])),
        ("INC #26-0919", "LAURELHURST PK",    "SMOKE CHECK",  np.array([0.74, 0.82, 0.90])),
    ]
    for i, (inc, loc, typ, col) in enumerate(rows):
        y_top = 64 + i * 62
        draw_rect(cad_l, 16, y_top, W - 16, y_top + 52, np.array([0.042, 0.066, 0.106]))
        draw_rect(cad_l, 16, y_top, 24, y_top + 52, col)
        raster_text(cad_l, inc, 36, y_top + 17, col, FONT_BLACK, max_w=155, height=15, align="left")
        raster_text(cad_l, loc, 36, y_top + 38, np.array([0.90, 0.94, 0.98]), FONT_SANS, max_w=330, height=15, align="left")
        raster_text(cad_l, typ, W - 28, y_top + 26, col, FONT_BLACK, max_w=185, height=16, align="right")
    paths["cad_left"] = _save_temp_png(cad_l, "st9_cad_left.png")

    # 8. Watch Desk Right CAD Monitor: Live AVL Tactical GPS Map (640x400)
    cad_r = np.full((H, W, 3), np.array([0.018, 0.032, 0.048]), dtype=np.float32)
    draw_rect(cad_r, 0, 0, W, 42, np.array([0.06, 0.12, 0.20]))
    raster_text(cad_r, "ENGINE 9 AVL • HYDRANT & FMA 09 LIVE GIS", 320, 21, np.array([0.45, 0.95, 0.82]), FONT_BLACK, max_w=590, height=16)
    for gx in range(40, W, 56):
        draw_line(cad_r, gx, 46, gx, H - 10, np.array([0.06, 0.12, 0.18]), 1.5)
    for gy in range(72, H - 10, 48):
        draw_line(cad_r, 14, gy, W - 14, gy, np.array([0.06, 0.12, 0.18]), 1.5)
    # Main arterials
    draw_line(cad_r, 278, 46, 278, H - 10, np.array([0.78, 0.68, 0.16]), 4.0)  # Chavez Blvd
    draw_line(cad_r, 14, 210, W - 14, 210, np.array([0.52, 0.62, 0.72]), 3.5)  # Hawthorne
    draw_line(cad_r, 14, 152, W - 14, 152, np.array([0.46, 0.56, 0.66]), 3.0)  # Belmont
    draw_line(cad_r, 14, 306, W - 14, 306, np.array([0.46, 0.56, 0.66]), 3.0)  # Division
    # Parks: Laurelhurst & Mt. Tabor
    draw_disc(cad_r, 250, 102, 34, np.array([0.08, 0.30, 0.14]))
    draw_disc(cad_r, 520, 224, 56, np.array([0.08, 0.32, 0.14]))
    draw_disc(cad_r, 505, 214, 14, np.array([0.12, 0.45, 0.78]))
    # FMA 09 yellow boundary polygon
    poly = [(84, 72), (560, 72), (584, 346), (112, 356), (84, 72)]
    for a, b in zip(poly, poly[1:]):
        draw_line(cad_r, a[0], a[1], b[0], b[1], np.array([0.96, 0.82, 0.12]), 3.2)
    # Hydrant dots
    rng_h = np.random.default_rng(909)
    for _ in range(36):
        draw_disc(cad_r, rng_h.uniform(96, 555), rng_h.uniform(86, 336), 3.6, np.array([0.20, 0.72, 1.0]))
    # Station 9 Engine 9 active GPS beacon
    draw_disc(cad_r, 278, 226, 14, np.array([0.12, 0.96, 0.38]))
    draw_disc(cad_r, 278, 226, 7, np.array([0.96, 1.0, 0.96]))
    raster_text(cad_r, "E9", 308, 226, np.array([0.30, 1.0, 0.50]), FONT_BLACK, max_w=42, height=19)
    paths["cad_right"] = _save_temp_png(cad_r, "st9_cad_right.png")

    # 9. Backlit FMA 09 Tactical Wall Map (1024x640)
    W, H = 1024, 640
    wm = np.full((H, W, 3), np.array([0.86, 0.88, 0.84]), dtype=np.float32)
    # Top PF&R dark header bar
    draw_rect(wm, 0, 0, W, 68, np.array([0.10, 0.12, 0.18]))
    draw_rect(wm, 0, 64, W, 72, np.array([0.74, 0.08, 0.08]))
    raster_text(wm, "PORTLAND FIRE & RESCUE  •  FMA 09  •  STATION 9 RESPONSE MAP", 512, 33, np.array([0.98, 0.95, 0.86]), FONT_BLACK, max_w=960, height=24)
    # Parks (Laurelhurst, Sunnyside, Mt. Tabor)
    draw_disc(wm, 388, 175, 62, np.array([0.52, 0.76, 0.50]))
    draw_disc(wm, 396, 182, 16, np.array([0.24, 0.56, 0.82]))  # Firwood Pond
    draw_disc(wm, 805, 345, 112, np.array([0.48, 0.72, 0.46]))
    draw_disc(wm, 780, 320, 26, np.array([0.22, 0.54, 0.82]))  # Reservoir 5
    draw_disc(wm, 822, 376, 22, np.array([0.22, 0.54, 0.82]))  # Reservoir 6
    # Dense Portland eastside street grid
    for gx in range(44, W - 24, 44):
        draw_line(wm, gx, 76, gx, H - 56, np.array([0.74, 0.76, 0.72]), 1.6)
    for gy in range(96, H - 56, 42):
        draw_line(wm, 24, gy, W - 24, gy, np.array([0.74, 0.76, 0.72]), 1.6)
    # Major Arterials
    draw_line(wm, 412, 76, 412, H - 56, np.array([0.84, 0.34, 0.16]), 6.5)  # SE Cesar Chavez (39th)
    draw_line(wm, 24, 134, W - 24, 134, np.array([0.36, 0.42, 0.50]), 4.5)  # E Burnside
    draw_line(wm, 24, 248, W - 24, 248, np.array([0.40, 0.46, 0.54]), 4.5)  # SE Stark
    draw_line(wm, 24, 306, W - 24, 306, np.array([0.40, 0.46, 0.54]), 4.5)  # SE Belmont
    draw_line(wm, 24, 368, W - 24, 368, np.array([0.82, 0.46, 0.12]), 6.0)  # SE Hawthorne
    draw_line(wm, 24, 476, W - 24, 476, np.array([0.42, 0.48, 0.56]), 5.0)  # SE Division
    draw_line(wm, 24, 548, W - 24, 548, np.array([0.42, 0.48, 0.56]), 4.5)  # SE Powell
    draw_line(wm, 148, 76, 148, H - 56, np.array([0.42, 0.48, 0.56]), 4.5)  # SE 20th
    draw_line(wm, 676, 76, 676, H - 56, np.array([0.42, 0.48, 0.56]), 4.5)  # SE 60th
    # Bold Crimson FMA 09 District Perimeter
    fma_poly = [(110, 128), (888, 128), (924, 520), (144, 528), (110, 128)]
    for a, b in zip(fma_poly, fma_poly[1:]):
        draw_line(wm, a[0], a[1], b[0], b[1], np.array([0.78, 0.08, 0.08]), 7.0)
    # Hydrant blue markers
    rng_m = np.random.default_rng(709)
    for _ in range(52):
        draw_disc(wm, rng_m.uniform(126, 875), rng_m.uniform(144, 508), 4.0, np.array([0.08, 0.42, 0.88]))
    # Street & Landmark Labels
    raster_text(wm, "LAURELHURST", 388, 152, np.array([0.10, 0.28, 0.12]), FONT_BLACK, max_w=130, height=16)
    raster_text(wm, "MT. TABOR PARK", 805, 294, np.array([0.08, 0.26, 0.10]), FONT_BLACK, max_w=155, height=17)
    raster_text(wm, "SE HAWTHORNE BLVD", 232, 353, np.array([0.22, 0.14, 0.06]), FONT_BLACK, max_w=205, height=15)
    raster_text(wm, "SE BELMONT ST", 220, 292, np.array([0.14, 0.18, 0.24]), FONT_SANS, max_w=155, height=14)
    raster_text(wm, "SE DIVISION ST", 220, 461, np.array([0.14, 0.18, 0.24]), FONT_SANS, max_w=155, height=14)
    raster_text(wm, "SE CHAVEZ BLVD", 488, 422, np.array([0.52, 0.12, 0.06]), FONT_BLACK, max_w=155, height=15)
    # Station 9 Hero Marker
    draw_disc(wm, 412, 392, 18, np.array([0.82, 0.06, 0.06]))
    draw_disc(wm, 412, 392, 13, np.array([0.98, 0.84, 0.22]))
    raster_text(wm, "9", 412, 392, np.array([0.55, 0.03, 0.03]), FONT_BLACK, max_w=18, height=18)
    # Legend footer
    draw_rect(wm, 0, H - 52, W, H, np.array([0.12, 0.15, 0.20]))
    raster_text(wm, "1706 SE CESAR E. CHAVEZ BLVD  •  ENGINE 9 FIRST-DUE DISTRICT  •  WATER MAINS & HYDRANTS", 512, H - 26, np.array([0.90, 0.92, 0.94]), FONT_SANS, max_w=940, height=15)
    paths["fma_map"] = _save_temp_png(wm, "st9_fma09_wallmap.png")

    return paths


# =============================================================================
# MATERIALS
# =============================================================================

TEX_PATHS = {}

PALETTE = {
    "oak":            ("tex:oak",        0.00, 0.46, {}),
    "oak_dark":       ((0.18, 0.10, 0.05), 0.00, 0.48, {}),
    "leather":        ("tex:leather",    0.00, 0.44, {}),
    "leather_stitch": ((0.52, 0.34, 0.18), 0.00, 0.72, {}),
    "stainless":      ("tex:stainless",  0.90, 0.24, {}),
    "chrome":         ((0.84, 0.86, 0.88), 1.00, 0.12, {}),
    "steel_dark":     ((0.065, 0.070, 0.078), 0.82, 0.42, {}),
    "cast_iron":      ((0.035, 0.036, 0.040), 0.72, 0.64, {}),
    "aluminum":       ((0.68, 0.70, 0.73), 0.92, 0.28, {}),
    "pfr_red":        ((0.60, 0.025, 0.025), 0.10, 0.26, {}),
    "pfr_red_matte":  ((0.46, 0.030, 0.030), 0.00, 0.68, {}),
    "pfr_navy":       ((0.045, 0.085, 0.20), 0.00, 0.84, {}),
    "wool_navy":      ("tex:wool_navy",  0.00, 0.88, {}),
    "bumper_red":     ((0.58, 0.04, 0.04), 0.00, 0.56, {}),
    "bumper_blue":    ((0.04, 0.16, 0.56), 0.00, 0.56, {}),
    "bumper_black":   ((0.030, 0.032, 0.035), 0.00, 0.62, {}),
    "rubber_mat":     ("tex:rubber_mat", 0.00, 0.84, {}),
    "plastic_black":  ((0.028, 0.030, 0.034), 0.00, 0.44, {}),
    "ceramic_white":  ((0.88, 0.87, 0.84), 0.00, 0.16, {}),
    "ceramic_cream":  ((0.80, 0.75, 0.66), 0.00, 0.20, {}),
    "cotton_white":   ((0.88, 0.87, 0.85), 0.00, 0.86, {}),
    "coffee_dark":    ((0.04, 0.018, 0.008), 0.00, 0.08, {}),
    "glass_carafe":   ((0.78, 0.86, 0.90), 0.05, 0.06, {"alpha": 0.34}),
    "brass":          ((0.78, 0.54, 0.16), 0.95, 0.24, {}),
    "yellow_hi":      ((0.88, 0.68, 0.04), 0.00, 0.34, {}),
    "orange_decaf":   ((0.85, 0.26, 0.02), 0.00, 0.34, {}),
    "led_green":      ((0.08, 0.95, 0.25), 0.00, 0.20, {"emit": 2.4}),
    "led_red":        ((0.98, 0.08, 0.06), 0.00, 0.20, {"emit": 2.4}),
    "led_amber":      ((0.98, 0.62, 0.04), 0.00, 0.20, {"emit": 2.0}),
    "flame_blue":     ((0.12, 0.58, 1.00), 0.00, 0.15, {"emit": 2.8}),
    "hood_light":     ((1.00, 0.92, 0.76), 0.00, 0.20, {"emit": 3.0}),
    "tv_screen":      ("tex:tv_screen",  0.00, 0.12, {"emit_tex": 1.65}),
    "cad_left":       ("tex:cad_left",   0.00, 0.14, {"emit_tex": 1.65}),
    "cad_right":      ("tex:cad_right",  0.00, 0.14, {"emit_tex": 1.65}),
    "fma_map":        ("tex:fma_map",    0.00, 0.22, {"emit_tex": 1.25}),
}


def get_mat(key):
    name = "St9Int_" + key
    m = bpy.data.materials.get(name)
    if m is not None:
        return m
    col, metal, rough, ex = PALETTE[key]
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    bsdf.inputs["Metallic"].default_value = metal
    bsdf.inputs["Roughness"].default_value = rough

    if isinstance(col, str) and col.startswith("tex:"):
        tkey = col.split(":", 1)[1]
        tex = nt.nodes.new("ShaderNodeTexImage")
        img = bpy.data.images.load(str(TEX_PATHS[tkey]), check_existing=True)
        img.pack()
        tex.image = img
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
        if "emit_tex" in ex:
            nt.links.new(tex.outputs["Color"], bsdf.inputs["Emission Color"])
            bsdf.inputs["Emission Strength"].default_value = ex["emit_tex"]
    else:
        bsdf.inputs["Base Color"].default_value = (*col, 1.0)
        if "emit" in ex:
            bsdf.inputs["Emission Color"].default_value = (*col, 1.0)
            bsdf.inputs["Emission Strength"].default_value = ex["emit"]
        if "alpha" in ex:
            bsdf.inputs["Alpha"].default_value = ex["alpha"]
            m.surface_render_method = "BLENDED"
    return m


# =============================================================================
# GODOT-SPACE BMESH BUILDER
# =============================================================================

class Builder:
    def __init__(self, name):
        self.name = name
        self.bm = bmesh.new()
        self.uv = self.bm.loops.layers.uv.new("UVMap")
        self.mats = []
        self.M = Matrix.Identity(4)

    @contextmanager
    def at(self, m):
        old = self.M
        self.M = old @ m
        yield self
        self.M = old

    def _mi(self, key):
        if key not in self.mats:
            self.mats.append(key)
        return self.mats.index(key)

    def _v(self, p):
        return self.bm.verts.new(G2B @ (self.M @ Vector(p)))

    def _face(self, vs, mi, uvs=None, smooth=True):
        f = self.bm.faces.new(vs)
        f.material_index = mi
        f.smooth = smooth
        if uvs:
            for lp, q in zip(f.loops, uvs):
                lp[self.uv].uv = q
        return f

    def _merge(self, tmp, mat, uv_scale=1.0, smooth=True):
        mi = self._mi(mat)
        tmp.normal_update()
        vm = {v: self._v(v.co) for v in tmp.verts}
        for f in tmp.faces:
            n = f.normal
            ax = max(range(3), key=lambda i: abs(n[i]))
            iu, iv = ((2, 1), (0, 2), (0, 1))[ax]
            self._face(
                [vm[v] for v in f.verts],
                mi,
                [(v.co[iu] * uv_scale, v.co[iv] * uv_scale) for v in f.verts],
                smooth=smooth,
            )
        tmp.free()

    def box(self, c, s, mat, rot=None, bevel=0.005, uv_scale=1.0):
        tmp = bmesh.new()
        bmesh.ops.create_cube(tmp, size=1.0)
        for v in tmp.verts:
            v.co = Vector((v.co.x * s[0], v.co.y * s[1], v.co.z * s[2]))
        bevel = min(bevel, min(s) * 0.42)
        if bevel > 0.0004:
            bmesh.ops.bevel(tmp, geom=tmp.edges[:], offset=bevel, segments=2, profile=0.5, affect="EDGES")
        with self.at(T(*c) @ (rot or Matrix.Identity(4))):
            self._merge(tmp, mat, uv_scale)

    def pillow(self, c, s, mat, rot=None, puff=0.14, segs_x=8, segs_y=6, segs_z=8, uv_scale=1.2):
        """Sculpted superellipsoid cushion / pillow / mattress with plush rounded contours."""
        tmp = bmesh.new()
        bmesh.ops.create_cube(tmp, size=1.0)
        bmesh.ops.subdivide_edges(tmp, edges=tmp.edges[:], cuts=max(segs_x, segs_z) // 2, use_grid_fill=True)
        hx, hy, hz = s[0] * 0.5, s[1] * 0.5, s[2] * 0.5
        for v in tmp.verts:
            # Map unit cube [-0.5, 0.5] to soft superellipsoid pillow
            ux, uy, uz = v.co.x * 2.0, v.co.y * 2.0, v.co.z * 2.0
            r2 = ux * ux + uy * uy + uz * uz
            # Blend between cube and sphere for rounded pillow corners + central crown puff
            r = math.sqrt(max(r2, 1e-8))
            sx = ux / r
            sy = uy / r
            sz = uz / r
            blend = 0.34
            nx = ux * (1.0 - blend) + sx * blend
            ny = uy * (1.0 - blend) + sy * blend
            nz = uz * (1.0 - blend) + sz * blend
            # Extra plush puff in the center of top/bottom faces
            crown = 1.0 + puff * max(0.0, 1.0 - (ux * ux + uz * uz) * 0.65)
            v.co = Vector((nx * hx, ny * hy * crown, nz * hz))
        bmesh.ops.recalc_face_normals(tmp, faces=tmp.faces[:])
        with self.at(T(*c) @ (rot or Matrix.Identity(4))):
            self._merge(tmp, mat, uv_scale, smooth=True)

    def rings(self, rings, mat, closed=True, cap=True, loop=False, uv=(1.0, 1.0)):
        n = len(rings[0])
        vs = [[self._v(p) for p in r] for r in rings]
        run = [0.0]
        for a, b in zip(rings, rings[1:]):
            run.append(run[-1] + (Vector(b[0]) - Vector(a[0])).length)
        mi = self._mi(mat)
        faces = []
        spans = len(rings) if loop else len(rings) - 1
        for i in range(spans):
            a, b = vs[i], vs[(i + 1) % len(vs)]
            v0 = run[i] * uv[1]
            v1 = (run[i + 1] if i + 1 < len(run) else run[-1]) * uv[1]
            for j in range(n if closed else n - 1):
                k = (j + 1) % n
                u0, u1 = j / n * uv[0], (j + 1) / n * uv[0]
                faces.append(self._face((a[j], a[k], b[k], b[j]), mi, ((u0, v0), (u1, v0), (u1, v1), (u0, v1))))
        if cap and closed and not loop:
            faces.append(self._face(vs[0][::-1], mi))
            faces.append(self._face(vs[-1], mi))
        bmesh.ops.recalc_face_normals(self.bm, faces=faces)
        return faces

    def lathe(self, profile, origin, axis, mat, segs=20, cap=True, uv=(1.0, 1.0)):
        ax = Vector(axis).normalized()
        ref = Vector((0, 0, 1)) if abs(ax.z) < 0.8 else Vector((1, 0, 0))
        a = ax.cross(ref).normalized()
        b = ax.cross(a)
        o = Vector(origin)
        rg = []
        for r, h in profile:
            r = max(r, 1e-4)
            rg.append([
                o + ax * h + (a * math.cos(2 * PI * i / segs) + b * math.sin(2 * PI * i / segs)) * r
                for i in range(segs)
            ])
        return self.rings(rg, mat, cap=cap, uv=uv)

    def cyl(self, p0, p1, r0, mat, r1=None, segs=16, cap=True):
        v0, v1 = Vector(p0), Vector(p1)
        d = v1 - v0
        L = d.length
        if L < 1e-6:
            return
        r1 = r0 if r1 is None else r1
        self.lathe([(r0, 0.0), (r1, L)], v0, d / L, mat, segs=segs, cap=cap)

    def sweep(self, path, rx, mat, ry=None, segs=10, cap=True, loop=False):
        P = [Vector(p) for p in path]
        n = len(P)
        ry = rx if ry is None else ry
        prof = [(math.cos(2 * PI * i / segs), math.sin(2 * PI * i / segs)) for i in range(segs)]
        rg, side = [], None
        for i in range(n):
            t = (P[(i + 1) % n] - P[i - 1]) if loop else (P[min(i + 1, n - 1)] - P[max(i - 1, 0)])
            t.normalize()
            if side is None:
                ref = Vector((0, 0, 1)) if abs(t.z) < 0.8 else Vector((1, 0, 0))
                side = t.cross(ref)
            else:
                side = side - t * side.dot(t)
            side.normalize()
            nrm = side.cross(t)
            rg.append([P[i] + side * (a * rx) + nrm * (b * ry) for a, b in prof])
        self.rings(rg, mat, cap=cap, loop=loop)

    def quad_uv(self, bl, br, tr, tl, mat):
        """Single planar quad with exact [0,1]x[0,1] UVs (BL=(0,0), BR=(1,0), TR=(1,1), TL=(0,1))."""
        mi = self._mi(mat)
        vs = [self._v(bl), self._v(br), self._v(tr), self._v(tl)]
        self._face(vs, mi, ((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)), smooth=False)

    def finish(self, path, ground=True):
        bm = self.bm
        if ground:
            min_z = min(v.co.z for v in bm.verts)
            for v in bm.verts:
                v.co.z -= min_z
        for e in bm.edges:
            if len(e.link_faces) == 2 and e.calc_face_angle(0.0) > SHARP_ANGLE:
                e.smooth = False
        tris = sum(len(f.verts) - 2 for f in bm.faces)
        me = bpy.data.meshes.new(self.name)
        bm.to_mesh(me)
        bm.free()
        for k in self.mats:
            me.materials.append(get_mat(k))
        ob = bpy.data.objects.new(self.name, me)
        bpy.context.scene.collection.objects.link(ob)
        bpy.ops.object.select_all(action="DESELECT")
        ob.select_set(True)
        bpy.context.view_layer.objects.active = ob
        bpy.ops.export_scene.gltf(
            filepath=str(path),
            export_format="GLB",
            use_selection=True,
            export_apply=True,
            export_yup=True,
            export_materials="EXPORT",
            export_image_format="AUTO",
        )
        co = np.array([v.co[:] for v in me.vertices])
        lo, hi = co.min(0), co.max(0)
        # Report in Godot axes: W=X, H=Blender_Z, D=Blender_Y, min_y=lo[2]
        REPORT.append((path.name, path.stat().st_size, tris, (hi[0] - lo[0], hi[2] - lo[2], hi[1] - lo[1]), lo[2], len(self.mats)))


# =============================================================================
# SHARED MINI-PROP EMITTERS (MUGS, PLATES, COFFEE CARAFE)
# =============================================================================

def emit_mug(b, pos, yaw_deg=0.0, mat="ceramic_white"):
    with b.at(T(*pos) @ R(0, yaw_deg, 0)):
        prof = [(0.036, 0.000), (0.041, 0.004), (0.042, 0.094), (0.040, 0.098), (0.035, 0.094), (0.034, 0.012)]
        b.lathe(prof, (0, 0, 0), (0, 1, 0), mat, segs=18)
        # Dark coffee fill inside
        b.cyl((0, 0.072, 0), (0, 0.078, 0), 0.034, "coffee_dark", segs=16)
        # Curved D-handle on +X
        handle = [
            (0.039, 0.078, 0), (0.062, 0.076, 0), (0.068, 0.052, 0),
            (0.062, 0.026, 0), (0.039, 0.024, 0),
        ]
        b.sweep(handle, 0.006, mat, segs=8)


def emit_plate(b, pos):
    with b.at(T(*pos)):
        prof = [(0.088, 0.000), (0.095, 0.004), (0.132, 0.018), (0.135, 0.021), (0.128, 0.022), (0.090, 0.009), (0.004, 0.008)]
        b.lathe(prof, (0, 0, 0), (0, 1, 0), "ceramic_white", segs=24)


def emit_carafe(b, pos, handle_mat="plastic_black", filled=True):
    with b.at(T(*pos)):
        if filled:
            b.lathe([(0.058, 0.004), (0.074, 0.030), (0.074, 0.068), (0.062, 0.092), (0.004, 0.092)], (0, 0, 0), (0, 1, 0), "coffee_dark", segs=20)
        b.lathe([(0.062, 0.000), (0.078, 0.030), (0.078, 0.072), (0.052, 0.116), (0.054, 0.148), (0.048, 0.150)], (0, 0, 0), (0, 1, 0), "glass_carafe", segs=22)
        b.lathe([(0.055, 0.138), (0.057, 0.154), (0.046, 0.160)], (0, 0, 0), (0, 1, 0), handle_mat, segs=20)
        handle = [(0.054, 0.144, 0), (0.104, 0.136, 0), (0.108, 0.088, 0), (0.096, 0.044, 0), (0.074, 0.038, 0)]
        b.sweep(handle, 0.0075, handle_mat, segs=8)


# =============================================================================
# 1. st9_int_kitchen_range.glb — 6-BURNER RANGE + RANGE HOOD + COFFEE MAKER
# =============================================================================

def emit_kitchen_range(b):
    """Commercial stainless 6-burner range + overhead hood + attached Bunn coffee station.
    W=1.84m (X in [-0.92, +0.92]), D=0.80m (Z in [-0.40, +0.40], front +Z), H=2.46m."""
    # --- A. 6-Burner Commercial Range (X in [-0.90, +0.34]) ---
    rx = -0.28
    rw = 1.24
    # 4 heavy cylindrical stainless adjustable legs
    for lx in (rx - rw * 0.44, rx + rw * 0.44):
        for lz in (-0.30, 0.28):
            b.cyl((lx, 0.000, lz), (lx, 0.025, lz), 0.028, "plastic_black", segs=12)
            b.cyl((lx, 0.025, lz), (lx, 0.165, lz), 0.024, "stainless", segs=14)

    # Main stainless range body
    b.box((rx, 0.525, -0.02), (rw, 0.72, 0.74), "stainless", bevel=0.008, uv_scale=0.8)
    # Recessed dark cooktop pan
    b.box((rx, 0.892, -0.02), (rw - 0.06, 0.022, 0.66), "steel_dark", bevel=0.003)

    # Dual commercial oven doors + heavy chrome tubular handles
    for ox in (rx - 0.305, rx + 0.305):
        b.box((ox, 0.445, 0.358), (0.565, 0.52, 0.042), "stainless", bevel=0.008, uv_scale=0.9)
        b.box((ox, 0.420, 0.378), (0.42, 0.24, 0.014), "steel_dark", bevel=0.004)  # oven window/vent recess
        # Handle brackets & thick chrome bar
        for sx in (-0.21, 0.21):
            b.cyl((ox + sx, 0.645, 0.375), (ox + sx, 0.645, 0.425), 0.012, "chrome", segs=12)
        b.cyl((ox - 0.23, 0.645, 0.425), (ox + 0.23, 0.645, 0.425), 0.015, "chrome", segs=14)

    # Angled bullnose control panel + 6 crimson Wolf/Vulcan fluted burner knobs + 2 oven dials
    b.box((rx, 0.805, 0.365), (rw, 0.145, 0.068), "stainless", bevel=0.010, uv_scale=0.9)
    b.box((rx, 0.735, 0.382), (rw - 0.04, 0.020, 0.030), "chrome", bevel=0.004)  # bullnose rail
    for i in range(6):
        kx = rx - 0.50 + i * 0.165
        b.cyl((kx, 0.810, 0.395), (kx, 0.810, 0.426), 0.028, "pfr_red", r1=0.024, segs=16)
        b.cyl((kx, 0.810, 0.426), (kx, 0.810, 0.432), 0.015, "chrome", segs=14)
        b.box((kx, 0.810, 0.434), (0.008, 0.038, 0.010), "pfr_red", bevel=0.002)
    # 2 stainless oven thermostat dials on far right of manifold + glowing pilot LEDs
    for i, kx in enumerate((rx + 0.44, rx + 0.53)):
        b.cyl((kx, 0.810, 0.395), (kx, 0.810, 0.422), 0.022, "chrome", segs=14)
        b.cyl((kx, 0.858, 0.398), (kx, 0.858, 0.405), 0.007, "led_red" if i == 0 else "led_amber", segs=10)

    # 6 Cast-Iron Heavy Spider Burner Grates (3x2 grid!) + Gas Burner Heads
    for col in range(3):
        for row in range(2):
            bx = rx - 0.38 + col * 0.38
            bz = -0.17 + row * 0.32
            # Outer square cast-iron grate frame
            b.box((bx, 0.916, bz - 0.135), (0.34, 0.024, 0.022), "cast_iron", bevel=0.003)
            b.box((bx, 0.916, bz + 0.135), (0.34, 0.024, 0.022), "cast_iron", bevel=0.003)
            b.box((bx - 0.16, 0.916, bz), (0.022, 0.024, 0.28), "cast_iron", bevel=0.003)
            b.box((bx + 0.16, 0.916, bz), (0.022, 0.024, 0.28), "cast_iron", bevel=0.003)
            # 8 spider grate fingers radiating toward center
            for ang in (0, 45, 90, 135):
                b.box((bx, 0.918, bz), (0.31, 0.016, 0.016), "cast_iron", R(0, ang, 0), bevel=0.002)
            # Circular cast-iron burner head
            b.cyl((bx, 0.896, bz), (bx, 0.914, bz), 0.056, "cast_iron", segs=16)
            if col == 0 and row == 1:
                b.cyl((bx, 0.908, bz), (bx, 0.916, bz), 0.062, "flame_blue", segs=18)

    # Firehouse Chili Stockpot on front-left burner + Cast-Iron Skillet on center-front burner!
    px, pz = rx - 0.38, 0.15
    b.lathe([(0.120, 0.000), (0.126, 0.012), (0.126, 0.215), (0.132, 0.222), (0.122, 0.224)], (px, 0.930, pz), (0, 1, 0), "stainless", segs=24)
    b.lathe([(0.124, 0.000), (0.128, 0.008), (0.075, 0.028), (0.015, 0.032)], (px, 1.152, pz), (0, 1, 0), "stainless", segs=24)
    b.sweep([(px - 0.035, 1.182, pz), (px - 0.025, 1.208, pz), (px + 0.025, 1.208, pz), (px + 0.035, 1.182, pz)], 0.007, "chrome", segs=8)
    for sx in (-1, 1):
        b.sweep([(px + sx * 0.125, 1.095, pz), (px + sx * 0.158, 1.100, pz), (px + sx * 0.158, 1.060, pz), (px + sx * 0.125, 1.065, pz)], 0.007, "chrome", segs=8)
    # Cast-iron skillet on center-front burner
    sx, sz = rx, 0.15
    b.lathe([(0.115, 0.000), (0.132, 0.044), (0.126, 0.048), (0.108, 0.010), (0.004, 0.010)], (sx, 0.930, sz), (0, 1, 0), "cast_iron", segs=24)
    b.box((sx + 0.185, 0.968, sz + 0.055), (0.165, 0.012, 0.028), "cast_iron", R(0, -18, 8), bevel=0.003)

    # Tall Stainless Backsplash & Upper Salamander Plate Shelf
    b.box((rx, 1.265, -0.372), (rw, 0.78, 0.042), "stainless", bevel=0.005, uv_scale=0.8)
    b.box((rx, 1.590, -0.230), (rw, 0.034, 0.28), "stainless", bevel=0.005)
    for lx in (rx - 0.56, rx + 0.56):
        b.box((lx, 1.515, -0.265), (0.028, 0.15, 0.22), "stainless", bevel=0.003)
    # Spice jars & olive oil bottle on salamander shelf
    for i, (jx, mcol) in enumerate(((rx - 0.42, "pfr_red"), (rx - 0.31, "yellow_hi"), (rx - 0.20, "oak_dark"))):
        b.cyl((jx, 1.608, -0.22), (jx, 1.715, -0.22), 0.028, mcol, segs=14)
        b.cyl((jx, 1.715, -0.22), (jx, 1.735, -0.22), 0.024, "steel_dark", segs=12)

    # --- B. Commercial Overhead Stainless Range Hood (Y in [1.88, 2.46]) ---
    hx = rx + 0.03
    hw = 1.32
    # Sloped canopy profile via lofted rings (bottom wide -> top narrower)
    r_bot = [(hx - hw * 0.5, 1.88, -0.40), (hx + hw * 0.5, 1.88, -0.40), (hx + hw * 0.5, 1.88, 0.36), (hx - hw * 0.5, 1.88, 0.36)]
    r_mid = [(hx - hw * 0.5, 2.02, -0.40), (hx + hw * 0.5, 2.02, -0.40), (hx + hw * 0.5, 2.02, 0.36), (hx - hw * 0.5, 2.02, 0.36)]
    r_top = [(hx - hw * 0.5, 2.34, -0.40), (hx + hw * 0.5, 2.34, -0.40), (hx + hw * 0.5, 2.34, 0.04), (hx - hw * 0.5, 2.34, 0.04)]
    b.rings([r_bot, r_mid, r_top], "stainless", uv=(1.2, 1.0))
    # Rear duct riser to ceiling
    b.box((hx, 2.40, -0.20), (0.58, 0.12, 0.36), "stainless", bevel=0.005)
    # Angled stainless baffle grease filters & twin warm LED under-hood light strips
    for fi in range(4):
        fx = hx - 0.45 + fi * 0.30
        b.box((fx, 1.98, -0.22), (0.27, 0.025, 0.28), "aluminum", R(38, 0, 0), bevel=0.003)
    for lx in (hx - 0.34, hx + 0.34):
        b.box((lx, 1.885, 0.14), (0.44, 0.022, 0.09), "hood_light", bevel=0.003)
    # Ansul wet-chemical fire suppression drop & red pull station box on hood side
    b.box((hx + hw * 0.5 + 0.024, 2.05, -0.10), (0.042, 0.14, 0.10), "pfr_red", bevel=0.004)

    # --- C. Attached Stainless Prep Side-Cabinet + Commercial Dual-Pot Bunn Coffee Maker ---
    cx = 0.64
    cw = 0.56
    for lx in (cx - 0.22, cx + 0.22):
        for lz in (-0.30, 0.28):
            b.cyl((lx, 0.000, lz), (lx, 0.025, lz), 0.024, "plastic_black", segs=10)
            b.cyl((lx, 0.025, lz), (lx, 0.165, lz), 0.020, "stainless", segs=12)
    b.box((cx, 0.878, -0.02), (cw, 0.044, 0.74), "stainless", bevel=0.006, uv_scale=0.9)
    b.box((cx, 0.200, -0.02), (cw - 0.04, 0.032, 0.68), "stainless", bevel=0.004)
    b.box((cx, 0.530, -0.02), (cw - 0.04, 0.66, 0.68), "stainless", bevel=0.006, uv_scale=0.9)
    b.box((cx, 0.525, 0.335), (cw - 0.08, 0.56, 0.028), "stainless", bevel=0.005)
    b.cyl((cx - 0.18, 0.58, 0.365), (cx - 0.18, 0.44, 0.365), 0.010, "chrome", segs=10)

    # Commercial Bunn Dual-Burner Coffee Brewer on counter (Y = 0.90)
    by = 0.900
    b.box((cx - 0.04, by + 0.028, -0.06), (0.34, 0.056, 0.42), "stainless", bevel=0.005)
    b.box((cx - 0.04, by + 0.245, -0.19), (0.28, 0.42, 0.18), "stainless", bevel=0.006)
    b.box((cx - 0.04, by + 0.420, -0.04), (0.28, 0.085, 0.34), "stainless", bevel=0.006)
    b.box((cx - 0.04, by + 0.352, 0.05), (0.14, 0.065, 0.14), "plastic_black", bevel=0.006)  # brew funnel
    b.box((cx - 0.04, by + 0.352, 0.15), (0.022, 0.028, 0.08), "plastic_black", bevel=0.004)  # funnel handle
    # Warmer plates & glowing switches
    b.cyl((cx - 0.04, by + 0.056, 0.04), (cx - 0.04, by + 0.068, 0.04), 0.072, "steel_dark", segs=20)
    b.cyl((cx - 0.04, by + 0.462, -0.04), (cx - 0.04, by + 0.474, -0.04), 0.072, "steel_dark", segs=20)
    b.box((cx - 0.14, by + 0.032, 0.155), (0.024, 0.018, 0.012), "led_green", bevel=0.002)
    b.box((cx - 0.10, by + 0.032, 0.155), (0.024, 0.018, 0.012), "led_amber", bevel=0.002)
    # 2 Glass Coffee Carafes (regular black handle on lower warmer + decaf orange handle on top warmer!)
    emit_carafe(b, (cx - 0.04, by + 0.068, 0.04), "plastic_black", filled=True)
    emit_carafe(b, (cx - 0.04, by + 0.474, -0.04), "orange_decaf", filled=True)
    # 2 Firehouse Coffee Mugs ready beside the brewer
    emit_mug(b, (cx + 0.19, by, 0.14), 25.0, "pfr_red")
    emit_mug(b, (cx + 0.19, by, -0.02), -40.0, "ceramic_white")


# =============================================================================
# 2. st9_int_dining_table.glb — HEAVY OAK 8-SEAT CREW TABLE, BENCHES & DISHES
# =============================================================================

def emit_dining_table(b):
    """Heavy oak 8-seat Portland firehouse crew dining table w/ plates, mugs, condiments & benches.
    W=2.50m (X in [-1.25, +1.25]), D=1.26m (Z in [-0.63, +0.63] incl. tucked benches), H=0.98m."""
    tw, td, th = 2.50, 0.88, 0.76
    # Heavy quarter-sawn oak butcher-block tabletop
    b.box((0, th - 0.032, 0), (tw, 0.064, td), "oak", bevel=0.009, uv_scale=0.55)
    # Under-table solid oak apron frame
    b.box((0, th - 0.095, 0), (tw - 0.24, 0.062, td - 0.16), "oak_dark", bevel=0.005)

    # Heavy black powder-coated welded steel trestle legs & central stretcher beam
    for lx in (-0.94, 0.94):
        b.box((lx, 0.022, 0), (0.085, 0.044, 0.74), "steel_dark", bevel=0.005)
        b.box((lx, th - 0.095, 0), (0.085, 0.044, 0.74), "steel_dark", bevel=0.005)
        for sz in (-0.28, 0.28):
            b.box((lx, 0.36, sz), (0.070, 0.66, 0.070), "steel_dark", bevel=0.005)
        # Diagonal brace gussets
        b.box((lx, 0.22, 0), (0.048, 0.060, 0.56), "steel_dark", bevel=0.004)
    b.box((0, 0.22, 0), (1.92, 0.065, 0.065), "steel_dark", bevel=0.005)

    # Two Matching Heavy Oak Crew Benches (4 seats per side = 8 seats!)
    # Placed at Z = +-0.46 (outer bench edge at +-0.63m -> fits both rooms & F2 1.66m corridor!)
    bw, bd, bh = 2.18, 0.34, 0.455
    for side in (-1.0, 1.0):
        bz = side * 0.46
        b.box((0, bh - 0.024, bz), (bw, 0.048, bd), "oak", bevel=0.007, uv_scale=0.65)
        for lx in (-0.86, 0.86):
            b.box((lx, 0.018, bz), (0.055, 0.036, bd - 0.04), "steel_dark", bevel=0.004)
            b.box((lx, bh - 0.062, bz), (0.055, 0.036, bd - 0.04), "steel_dark", bevel=0.004)
            for oz in (-0.11, 0.11):
                b.box((lx, 0.22, bz + oz), (0.044, 0.40, 0.044), "steel_dark", bevel=0.004)
        b.box((0, 0.14, bz), (1.74, 0.036, 0.036), "steel_dark", bevel=0.003)

    # 8 Off-Duty Firefighter Dinner Place Settings (plates, silverware, folded navy napkins, 6 mugs!)
    mug_colors = ["pfr_red", "ceramic_white", "pfr_navy", "ceramic_cream", "pfr_red", "ceramic_white"]
    m_idx = 0
    for si, side in enumerate((-1.0, 1.0)):
        pz = side * 0.275
        for pi in range(4):
            px = -0.90 + pi * 0.60
            emit_plate(b, (px, th, pz))
            # Folded navy linen napkin & stainless fork/knife
            b.box((px - 0.185, th + 0.005, pz), (0.085, 0.010, 0.17), "pfr_navy", bevel=0.003)
            b.box((px - 0.185, th + 0.012, pz), (0.014, 0.004, 0.155), "chrome", bevel=0.001)
            b.box((px + 0.165, th + 0.005, pz), (0.012, 0.004, 0.175), "chrome", bevel=0.001)
            if (pi + si) % 4 != 3:
                emit_mug(b, (px + 0.185, th, pz - side * 0.10), yaw_deg=float((pi * 43 + si * 71) % 360), mat=mug_colors[m_idx % len(mug_colors)])
                m_idx += 1

    # Center Firehouse Condiment Caddy + Stainless Water Pitcher!
    b.box((0.0, th + 0.010, 0.0), (0.28, 0.020, 0.18), "oak_dark", bevel=0.004)
    for sz in (-0.084, 0.084):
        b.box((0.0, th + 0.048, sz), (0.28, 0.068, 0.014), "oak_dark", bevel=0.003)
    for sx in (-0.134, 0.134):
        b.box((sx, th + 0.048, 0.0), (0.014, 0.068, 0.18), "oak_dark", bevel=0.003)
    b.box((0.0, th + 0.075, 0.0), (0.26, 0.11, 0.014), "oak_dark", bevel=0.003)
    # Ketchup (red), Mustard (yellow), Hot Sauce, Salt & Pepper shakers
    b.cyl((-0.075, th + 0.020, 0.032), (-0.075, th + 0.175, 0.032), 0.026, "pfr_red", r1=0.020, segs=14)
    b.cyl((-0.075, th + 0.175, 0.032), (-0.075, th + 0.205, 0.032), 0.012, "pfr_red", r1=0.004, segs=10)
    b.cyl((-0.010, th + 0.020, 0.032), (-0.010, th + 0.165, 0.032), 0.024, "yellow_hi", r1=0.018, segs=14)
    b.cyl((-0.010, th + 0.165, 0.032), (-0.010, th + 0.195, 0.032), 0.010, "yellow_hi", r1=0.004, segs=10)
    b.cyl((0.065, th + 0.020, -0.035), (0.065, th + 0.095, -0.035), 0.018, "ceramic_white", segs=12)
    b.cyl((0.065, th + 0.095, -0.035), (0.065, th + 0.106, -0.035), 0.017, "chrome", segs=12)
    b.cyl((0.015, th + 0.020, -0.035), (0.015, th + 0.095, -0.035), 0.018, "steel_dark", segs=12)
    b.cyl((0.015, th + 0.095, -0.035), (0.015, th + 0.106, -0.035), 0.017, "chrome", segs=12)
    # Stainless Steel Pitcher beside caddy
    b.lathe([(0.056, 0.000), (0.066, 0.035), (0.060, 0.165), (0.052, 0.215), (0.056, 0.228)], (0.34, th, -0.02), (0, 1, 0), "stainless", segs=20)
    b.sweep([(0.396, th + 0.195, -0.02), (0.440, th + 0.185, -0.02), (0.445, th + 0.105, -0.02), (0.402, th + 0.055, -0.02)], 0.007, "chrome", segs=8)


# =============================================================================
# 3. st9_int_recliner_chair.glb — PLUSH DARK BROWN LEATHER FIREHOUSE RECLINER
# =============================================================================

def emit_recliner_chair(b):
    """Plush dark espresso leather La-Z-Boy style firehouse dayroom recliner.
    W=0.94m (X in [-0.47, +0.47]), D=0.96m (Z in [-0.48, +0.48], front +Z), H=1.04m."""
    # Solid dark walnut & steel rocker-recliner base + 4 short block feet
    for fx in (-0.34, 0.34):
        for fz in (-0.34, 0.34):
            b.box((fx, 0.030, fz), (0.075, 0.060, 0.075), "oak_dark", bevel=0.006)
    b.box((0.0, 0.095, -0.02), (0.78, 0.075, 0.78), "steel_dark", bevel=0.008)
    b.box((0.0, 0.185, -0.04), (0.82, 0.140, 0.80), "leather", bevel=0.018, uv_scale=1.2)

    # Folded front padded footrest apron (classic recliner silhouette!)
    b.pillow((0.0, 0.235, 0.425), (0.56, 0.26, 0.11), "leather", R(-8, 0, 0), puff=0.14)

    # Deep overstuffed seat cushion + rounded waterfall front bolster
    b.pillow((0.0, 0.365, 0.075), (0.58, 0.20, 0.62), "leather", R(-4, 0, 0), puff=0.18)
    b.pillow((0.0, 0.360, 0.375), (0.56, 0.15, 0.16), "leather", puff=0.16)
    # Subtle contrast leather stitch welt along seat front
    b.box((0.0, 0.435, 0.385), (0.52, 0.010, 0.010), "leather_stitch", bevel=0.003)

    # Left & Right Sculpted Side Panels + Plush Pillow-Top Armrests
    for sx in (-1.0, 1.0):
        b.box((sx * 0.375, 0.345, -0.02), (0.165, 0.42, 0.80), "leather", bevel=0.028, uv_scale=1.2)
        b.pillow((sx * 0.385, 0.565, 0.03), (0.21, 0.165, 0.78), "leather", puff=0.20)
        b.pillow((sx * 0.385, 0.490, 0.405), (0.18, 0.20, 0.14), "leather", puff=0.14)

    # Classic side-mounted dark walnut & chrome recliner pull lever (+X right side!)
    b.cyl((0.460, 0.310, 0.14), (0.505, 0.310, 0.14), 0.012, "chrome", segs=12)
    b.box((0.508, 0.365, 0.14), (0.024, 0.145, 0.044), "oak_dark", R(14, 0, 0), bevel=0.006)

    # Two-Tier Tufted Reclining Backrest (lower lumbar cushion + plush winged headrest!)
    # Rear structural upholstery shell
    b.box((0.0, 0.680, -0.345), (0.78, 0.68, 0.15), "leather", R(-15, 0, 0), bevel=0.032, uv_scale=1.1)
    # Lower plush lumbar pillow
    b.pillow((0.0, 0.580, -0.235), (0.64, 0.30, 0.22), "leather", R(-15, 0, 0), puff=0.22)
    # Upper plush winged headrest cushion
    b.pillow((0.0, 0.865, -0.315), (0.72, 0.32, 0.22), "leather", R(-13, 0, 0), puff=0.22)
    # Flanking upper shoulder wings
    for sx in (-1.0, 1.0):
        b.pillow((sx * 0.32, 0.835, -0.255), (0.15, 0.32, 0.20), "leather", R(-14, -sx * 16, 0), puff=0.16)
    # Contrast horizontal tuft seam between lumbar and headrest
    b.box((0.0, 0.720, -0.225), (0.58, 0.012, 0.012), "leather_stitch", bevel=0.003)


# =============================================================================
# 4. st9_int_dayroom_tv.glb — 65" FIREHOUSE TV W/ GLOWING RADAR & TURNOUT BOARD
# =============================================================================

def emit_dayroom_tv(b):
    """Wall-mounted 65" firehouse TV w/ glowing Portland Doppler radar & BOEC turnout board.
    W=1.48m (X in [-0.74, +0.74]), H=0.88m (Y in [0.000, 0.88]), D=0.13m (back Z=0, front +Z)."""
    # Heavy matte black articulating steel VESA wall-mount bracket (Z = 0.00 .. 0.068)
    b.box((0.0, 0.45, 0.012), (0.56, 0.32, 0.024), "steel_dark", bevel=0.003)
    for sx in (-0.22, 0.22):
        for sy in (0.35, 0.55):
            b.cyl((sx, sy, 0.000), (sx, sy, 0.028), 0.008, "chrome", segs=10)
        b.box((sx, 0.45, 0.044), (0.046, 0.26, 0.048), "steel_dark", bevel=0.004)
    b.box((0.0, 0.45, 0.072), (0.64, 0.36, 0.018), "steel_dark", bevel=0.003)

    # Lower integrated firehouse acoustic soundbar (Y = 0.000 .. 0.068)
    b.box((0.0, 0.034, 0.095), (1.06, 0.068, 0.072), "plastic_black", bevel=0.007)
    b.box((0.0, 0.034, 0.131), (1.00, 0.046, 0.006), "steel_dark", bevel=0.002)
    b.box((0.46, 0.024, 0.134), (0.018, 0.006, 0.004), "led_green", bevel=0.001)

    # Slim 65" Aluminum-Bezel TV Chassis (1.46m W x 0.80m H, Y = 0.080 .. 0.880)
    b.box((0.0, 0.480, 0.098), (1.46, 0.80, 0.040), "plastic_black", bevel=0.006)
    # Perimeter micro-bezel rails framing the screen recess
    bt = 0.018
    b.box((0.0, 0.880 - bt * 0.5, 0.120), (1.46, bt, 0.012), "steel_dark", bevel=0.002)
    b.box((0.0, 0.080 + bt * 0.5, 0.120), (1.46, bt, 0.012), "steel_dark", bevel=0.002)
    b.box((-0.73 + bt * 0.5, 0.480, 0.120), (bt, 0.80, 0.012), "steel_dark", bevel=0.002)
    b.box((0.73 - bt * 0.5, 0.480, 0.120), (bt, 0.80, 0.012), "steel_dark", bevel=0.002)
    # Crisp Glowing 16:9 Screen Quad facing +Z (exact [0,1]x[0,1] UVs!)
    sw, sh = 1.424, 0.764
    b.quad_uv(
        (-sw * 0.5, 0.480 - sh * 0.5, 0.121),
        (sw * 0.5, 0.480 - sh * 0.5, 0.121),
        (sw * 0.5, 0.480 + sh * 0.5, 0.121),
        (-sw * 0.5, 0.480 + sh * 0.5, 0.121),
        "tv_screen",
    )


# =============================================================================
# 5. st9_int_bunk_bed.glb — SOLID OAK/STEEL DORMITORY BED W/ PF&R NAVY BLANKET
# =============================================================================

def emit_bunk_bed(b):
    """Solid oak & welded steel Portland firehouse dormitory twin bed w/ PF&R navy wool blanket & pillow.
    Length along X: L=2.18m (X in [-1.09, +1.09]), W=1.24m (Z in [-0.62, +0.62]), H=1.12m.
    Headboard at -X; cleanly encases legacy 2.05x1.15x1.00m placeholder dorm beds with zero poke-through."""
    # 4 heavy square black steel corner posts (tall headboard posts at -X, lower footboard posts at +X)
    for sz in (-0.59, 0.59):
        b.box((-1.055, 0.560, sz), (0.068, 1.12, 0.068), "steel_dark", bevel=0.005)
        b.box((1.055, 0.340, sz), (0.068, 0.68, 0.068), "steel_dark", bevel=0.005)
        # Subtle brass post finials
        b.box((-1.055, 1.124, sz), (0.074, 0.016, 0.074), "brass", bevel=0.003)
        b.box((1.055, 0.684, sz), (0.074, 0.016, 0.074), "brass", bevel=0.003)

    # Solid oak & steel Captain's Storage Base (houses A/B/C shift bedding lockers underneath!)
    b.box((0.0, 0.220, 0.0), (2.10, 0.32, 1.20), "oak", bevel=0.008, uv_scale=0.65)
    b.box((0.0, 0.045, 0.0), (2.04, 0.055, 1.14), "steel_dark", bevel=0.004)  # recessed steel plinth kickplate
    # Recessed shift-storage drawer fronts + brushed steel pulls on both sides
    for sz in (-1.0, 1.0):
        for dx in (-0.48, 0.48):
            b.box((dx, 0.215, sz * 0.606), (0.86, 0.22, 0.022), "oak_dark", bevel=0.005)
            b.box((dx, 0.235, sz * 0.625), (0.18, 0.016, 0.018), "chrome", bevel=0.003)

    # Solid Oak Headboard (-X) & Footboard (+X) framed in black steel
    # Headboard thickness covers X in [-1.09, -0.92], height to 1.10m
    b.box((-1.005, 0.600, 0.0), (0.165, 1.00, 1.16), "oak", bevel=0.008, uv_scale=0.70)
    b.box((-1.005, 1.095, 0.0), (0.175, 0.045, 1.22), "steel_dark", bevel=0.005)
    b.box((-0.920, 0.880, 0.0), (0.018, 0.045, 1.10), "oak_dark", bevel=0.004)
    # Footboard (+X)
    b.box((1.050, 0.380, 0.0), (0.072, 0.56, 1.16), "oak", bevel=0.007, uv_scale=0.70)
    b.box((1.050, 0.665, 0.0), (0.080, 0.036, 1.22), "steel_dark", bevel=0.005)

    # Plush Quilted White Cotton Mattress (X in [-0.94, +1.01], Z in [-0.57, +0.57], Y in [0.36, 0.60])
    b.pillow((0.035, 0.480, 0.0), (1.96, 0.235, 1.14), "cotton_white", puff=0.07, uv_scale=1.0)

    # Crisp Turned-Down White Top Sheet Cuff (X in [-0.48, -0.28])
    b.pillow((-0.38, 0.540, 0.0), (0.24, 0.165, 1.17), "cotton_white", puff=0.08)

    # Heavy Folded PF&R Navy Wool Blanket w/ Heritage Crimson & Gold Stripes!
    # Main top blanket body + draped side overhangs down to Y=0.38 so it looks heavy & neatly tucked!
    # Build blanket top & sides with explicit UVs so the crimson/gold header stripe runs across the fold line!
    x0, x1 = -0.34, 1.02
    z0, z1 = -0.595, 0.595
    y_top, y_mid, y_bot = 0.635, 0.585, 0.385
    # 5-point cross-section profile draped over mattress from -Z edge -> top -> +Z edge
    secs = []
    xs_b = np.linspace(x0, x1, 9)
    for xi, xx in enumerate(xs_b):
        # Slight organic blanket loft + tucked foot drop
        crown = 0.015 * math.sin(PI * xi / (len(xs_b) - 1))
        yt = y_top + crown
        sec = [
            (xx, y_bot, z0),
            (xx, y_mid, z0 - 0.008),
            (xx, yt, z0 + 0.075),
            (xx, yt + 0.012, 0.0),
            (xx, yt, z1 - 0.075),
            (xx, y_mid, z1 + 0.008),
            (xx, y_bot, z1),
        ]
        secs.append(sec)
    b.rings(secs, "wool_navy", closed=False, cap=False, uv=(0.85, 0.72))
    # Cap front fold cuff & foot tuck end of blanket
    b.box((x0, 0.580, 0.0), (0.045, 0.105, 1.18), "wool_navy", bevel=0.016, uv_scale=0.6)
    b.box((x1 - 0.015, 0.510, 0.0), (0.040, 0.25, 1.19), "wool_navy", bevel=0.014, uv_scale=0.6)

    # Plump Sculpted White Cotton Pillow at Headboard End (X in [-0.90, -0.48], Y up to 0.75!)
    b.pillow((-0.69, 0.648, 0.0), (0.42, 0.165, 0.84), "cotton_white", R(0, 0, -6), puff=0.22)


# =============================================================================
# 6. st9_int_watch_desk.glb — WATCH OFFICE DISPATCH CONSOLE, CAD, MAP & RADIOS
# =============================================================================

def emit_watch_desk(b):
    """Station 9 Watch Office Radio Dispatch Console Desk w/ Dual Glowing CAD Monitors,
    Backlit FMA 09 Wall Map, Red Hotline Desk Phone & 6-Bay Motorola APX Charger Bank!
    W=2.30m (X in [-1.15, +1.15]), D=1.62m (Z in [-0.88, +0.74], desk front +Z, map back -Z), H=2.34m."""
    # --- A. Heavy Oak & Charcoal Steel Dispatch Console Desk (Z in [-0.20, +0.72]) ---
    dz = 0.26
    dw, dd, dh = 2.26, 0.90, 0.76
    # Thick oak butcher-block work surface
    b.box((0.0, dh - 0.025, dz), (dw, 0.050, dd), "oak", bevel=0.008, uv_scale=0.60)
    # Twin 3-drawer charcoal steel file pedestals (left & right)
    for px in (-0.86, 0.86):
        b.box((px, 0.368, dz - 0.02), (0.48, 0.735, 0.80), "steel_dark", bevel=0.006)
        for dy in (0.14, 0.36, 0.58):
            b.box((px, dy, dz + 0.39), (0.43, 0.185, 0.022), "plastic_black", bevel=0.004)
            b.box((px, dy + 0.03, dz + 0.408), (0.14, 0.016, 0.016), "chrome", bevel=0.003)
    # Recessed center modesty panel & cable chase
    b.box((0.0, 0.42, dz - 0.36), (1.28, 0.60, 0.040), "steel_dark", bevel=0.004)
    # Raised dispatch radio console turret shelf along rear of desk
    b.box((0.0, dh + 0.075, dz - 0.32), (2.14, 0.15, 0.24), "steel_dark", bevel=0.006)
    b.box((0.0, dh + 0.155, dz - 0.32), (2.16, 0.024, 0.26), "oak_dark", bevel=0.005)
    # Status LEDs & speaker grille on dispatch console face
    for ix in (-0.84, -0.78, -0.72, 0.72, 0.78, 0.84):
        b.cyl((ix, dh + 0.08, dz - 0.198), (ix, dh + 0.08, dz - 0.190), 0.008, "led_green" if ix < 0 else "led_amber", segs=10)
    b.box((0.0, dh + 0.075, dz - 0.196), (0.46, 0.09, 0.012), "plastic_black", bevel=0.002)

    # --- B. Dual 27" Angled Glowing BOEC CAD Monitors (center on turret stand!) ---
    # Dual-arm desktop stand post
    b.cyl((0.0, dh + 0.165, dz - 0.30), (0.0, dh + 0.44, dz - 0.30), 0.024, "steel_dark", segs=14)
    for side, mat_scr in ((-1.0, "cad_left"), (1.0, "cad_right")):
        mx = side * 0.335
        mz = dz - 0.16
        yaw = -side * 12.0
        with b.at(T(mx, dh + 0.40, mz) @ R(-4, yaw, 0)):
            b.box((0.0, 0.0, -0.022), (0.62, 0.37, 0.026), "plastic_black", bevel=0.005)
            # Arm linkage
            b.box((-side * 0.14, 0.0, -0.055), (0.28, 0.036, 0.028), "steel_dark", bevel=0.004)
            # Crisp glowing CAD screen quad facing +Z
            sw, sh = 0.59, 0.34
            b.quad_uv((-sw * 0.5, -sh * 0.5, -0.008), (sw * 0.5, -sh * 0.5, -0.008),
                      (sw * 0.5, sh * 0.5, -0.008), (-sw * 0.5, sh * 0.5, -0.008), mat_scr)

    # Desk Blotter Mat + Mechanical Keyboard + Mouse + Logbook Clipboard + Coffee Mug
    b.box((0.0, dh + 0.004, dz + 0.18), (0.86, 0.008, 0.38), "steel_dark", bevel=0.002)
    b.box((-0.04, dh + 0.018, dz + 0.16), (0.44, 0.022, 0.145), "plastic_black", R(5, 0, 0), bevel=0.003)
    b.pillow((0.28, dh + 0.018, dz + 0.18), (0.068, 0.032, 0.115), "plastic_black", puff=0.25)
    b.box((-0.56, dh + 0.008, dz + 0.24), (0.24, 0.014, 0.32), "oak_dark", R(0, 14, 0), bevel=0.002)
    b.box((-0.56, dh + 0.017, dz + 0.24), (0.20, 0.006, 0.27), "ceramic_white", R(0, 14, 0), bevel=0.001)
    emit_mug(b, (-0.36, dh, dz + 0.32), 40.0, "pfr_red")

    # --- C. Iconic Firehouse Red Emergency Hotline Desk Phone (left side X = -0.78) ---
    with b.at(T(-0.78, dh, dz + 0.08) @ R(0, 18, 0)):
        b.box((0.0, 0.042, 0.0), (0.21, 0.084, 0.23), "pfr_red", R(14, 0, 0), bevel=0.010)
        b.box((0.03, 0.082, 0.02), (0.11, 0.014, 0.12), "ceramic_white", R(14, 0, 0), bevel=0.003)  # keypad
        b.box((0.03, 0.095, -0.065), (0.032, 0.014, 0.024), "led_red", bevel=0.002)  # flashing dispatch hotline key
        # Classic sculpted red handset resting on cradle
        b.cyl((-0.065, 0.112, -0.075), (-0.065, 0.112, 0.085), 0.016, "pfr_red", segs=12)
        b.cyl((-0.065, 0.098, -0.075), (-0.065, 0.126, -0.075), 0.030, "pfr_red", segs=14)
        b.cyl((-0.065, 0.098, 0.085), (-0.065, 0.126, 0.085), 0.030, "pfr_red", segs=14)

    # --- D. 6-Bay Motorola APX 8000 Fireground Radio Charger Bank (right side X = +0.76) ---
    with b.at(T(0.76, dh, dz + 0.06) @ R(0, -16, 0)):
        b.box((0.0, 0.038, 0.0), (0.48, 0.076, 0.165), "plastic_black", bevel=0.007)
        for ri in range(6):
            rx = -0.195 + ri * 0.078
            # Glowing charge LED per bay
            b.box((rx, 0.044, 0.084), (0.014, 0.008, 0.006), "led_green" if ri < 4 else ("led_amber" if ri == 4 else "steel_dark"), bevel=0.001)
            if ri < 5:  # 5 radios docked, 1 empty slot (out on Captain's belt!)
                b.box((rx, 0.135, 0.0), (0.052, 0.155, 0.040), "plastic_black", R(-6, 0, 0), bevel=0.005)
                b.box((rx, 0.175, 0.018), (0.046, 0.046, 0.008), "yellow_hi", R(-6, 0, 0), bevel=0.002)  # hi-vis lime/yellow APX bezel
                b.cyl((rx + 0.014, 0.212, -0.008), (rx + 0.014, 0.345, -0.022), 0.0045, "plastic_black", segs=8)  # UHF whip antenna
                b.cyl((rx - 0.012, 0.212, -0.005), (rx - 0.012, 0.232, -0.008), 0.009, "orange_decaf", segs=10)   # emergency orange top knob

    # --- E. Backlit FMA 09 Tactical Response Wall Map Display Board (Z = -0.84, Y = 0.00..2.54) ---
    # Supported by twin brushed steel uprights so it stands flush against the wall cleanly!
    mz = -0.84
    for sx in (-1.04, 1.04):
        b.box((sx, 1.25, mz - 0.015), (0.055, 2.50, 0.045), "steel_dark", bevel=0.004)
        b.box((sx, 0.016, mz + 0.08), (0.10, 0.032, 0.28), "steel_dark", bevel=0.004)
    # Brushed aluminum backlit light-box frame (2.30m W x 1.50m H, Y in [1.03, 2.53])
    b.box((0.0, 1.78, mz), (2.30, 1.50, 0.055), "aluminum", bevel=0.007)
    # Glowing FMA 09 Wall Map Quad facing +Z (exact [0,1]x[0,1] UVs!)
    mw, mh = 2.20, 1.40
    b.quad_uv(
        (-mw * 0.5, 1.78 - mh * 0.5, mz + 0.029),
        (mw * 0.5, 1.78 - mh * 0.5, mz + 0.029),
        (mw * 0.5, 1.78 + mh * 0.5, mz + 0.029),
        (-mw * 0.5, 1.78 + mh * 0.5, mz + 0.029),
        "fma_map",
    )


# =============================================================================
# 7. st9_int_gym_rack.glb — POWER SQUAT RACK + BARBELL + PLATES + DUMBBELL RACK
# =============================================================================

def emit_gym_rack(b):
    """Heavy welded steel power squat rack + Olympic barbell w/ bumper plates + 2-tier dumbbell rack
    + oak/rubber lifting platform!
    W=2.26m (X in [-1.13, +1.13]), D=1.60m (Z in [-0.80, +0.80], faces +Z), H=2.26m."""
    # --- A. Beveled Vulcanized Rubber & Oak Olympic Lifting Platform (Y = 0.000 .. 0.034) ---
    b.box((0.0, 0.017, 0.0), (2.24, 0.034, 1.58), "rubber_mat", bevel=0.008, uv_scale=1.2)
    b.box((-0.24, 0.020, 0.0), (1.06, 0.032, 1.48), "oak", bevel=0.004, uv_scale=0.8)

    # --- B. Commercial 4-Post Steel Power Squat Rack (centered X = -0.24, Z = -0.04) ---
    rx, rz = -0.24, -0.04
    rw, rd, rh = 1.24, 1.18, 2.26
    py0 = 0.034
    # Lower steel base rails & gusset plates
    for sx in (-1.0, 1.0):
        px = rx + sx * rw * 0.5
        b.box((px, py0 + 0.038, rz), (0.080, 0.076, rd + 0.14), "steel_dark", bevel=0.005)
        b.box((px, rh - 0.038, rz), (0.076, 0.076, rd + 0.08), "steel_dark", bevel=0.005)
        for sz in (-1.0, 1.0):
            pz = rz + sz * rd * 0.5
            # Heavy 75mm x 75mm upright post
            b.box((px, (py0 + rh) * 0.5, pz), (0.076, rh - py0, 0.076), "steel_dark", bevel=0.005)
            # Bolted red PF&R steel corner gusset plate at top
            b.box((px, rh - 0.14, pz - sz * 0.08), (0.084, 0.14, 0.12), "pfr_red", bevel=0.003)
    # Rear crossbars & upper multi-grip pull-up bar across front!
    b.box((rx, py0 + 0.038, rz - rd * 0.5), (rw, 0.076, 0.076), "steel_dark", bevel=0.005)
    b.box((rx, rh - 0.038, rz - rd * 0.5), (rw, 0.076, 0.076), "steel_dark", bevel=0.005)
    b.box((rx, rh - 0.11, rz - rd * 0.5), (rw - 0.08, 0.14, 0.020), "pfr_red", bevel=0.003)  # red PF&R nameplate crossbeam!
    # Knurled Pull-up Bar (front top)
    b.cyl((rx - rw * 0.5, rh - 0.055, rz + rd * 0.5), (rx + rw * 0.5, rh - 0.055, rz + rd * 0.5), 0.017, "chrome", segs=14)
    b.cyl((rx - rw * 0.5, rh - 0.055, rz + rd * 0.5 - 0.16), (rx + rw * 0.5, rh - 0.055, rz + rd * 0.5 - 0.16), 0.016, "steel_dark", segs=14)
    for gx in (-0.28, 0.28):
        b.cyl((rx + gx, rh - 0.055, rz + rd * 0.5), (rx + gx, rh - 0.055, rz + rd * 0.5 - 0.16), 0.015, "chrome", segs=12)

    # Heavy Steel Safety Spotter Bars (Y = 0.84) + Crimson Red J-Cups (Y = 1.36)
    for sx in (-1.0, 1.0):
        px = rx + sx * rw * 0.5
        b.box((px, 0.84, rz), (0.068, 0.064, rd - 0.04), "steel_dark", bevel=0.004)
        # Red J-cup on front uprights
        b.box((px, 1.35, rz + rd * 0.5 + 0.065), (0.086, 0.13, 0.11), "pfr_red", bevel=0.005)
        b.box((px, 1.39, rz + rd * 0.5 + 0.115), (0.086, 0.055, 0.024), "pfr_red", bevel=0.004)
        # Rear plate storage horns + spare black 25lb bumper plates
        for sy_p in (0.48, 0.98):
            b.cyl((px, sy_p, rz - rd * 0.5), (px + sx * 0.24, sy_p, rz - rd * 0.5), 0.024, "chrome", segs=12)
            for pi in range(2):
                b.cyl((px + sx * (0.08 + pi * 0.052), sy_p, rz - rd * 0.5),
                      (px + sx * (0.122 + pi * 0.052), sy_p, rz - rd * 0.5), 0.185, "bumper_black", segs=22)

    # --- C. 7-Foot Knurled Chrome Olympic Barbell + Color-Coded Bumper Plates ---
    by_bar = 1.395
    bz_bar = rz + rd * 0.5 + 0.072
    # Main steel shaft
    b.cyl((rx - 0.66, by_bar, bz_bar), (rx + 0.66, by_bar, bz_bar), 0.015, "chrome", segs=16)
    # Dark knurling grip bands
    for kx in (-0.42, 0.42):
        b.cyl((rx + kx - 0.14, by_bar, bz_bar), (rx + kx + 0.14, by_bar, bz_bar), 0.0158, "steel_dark", segs=14)
    # Rotating thick chrome sleeves + bumper plates + collars on both ends!
    for sx in (-1.0, 1.0):
        # Sleeve collar flange
        b.cyl((rx + sx * 0.65, by_bar, bz_bar), (rx + sx * 0.68, by_bar, bz_bar), 0.036, "chrome", segs=16)
        # Outer sleeve
        b.cyl((rx + sx * 0.68, by_bar, bz_bar), (rx + sx * 1.04, by_bar, bz_bar), 0.025, "chrome", segs=16)
        # Loaded Olympic Bumper Plates: 45 lb Red, 35 lb Blue, 25 lb Black!
        plates = [
            (0.695, 0.052, 0.225, "bumper_red"),
            (0.755, 0.044, 0.225, "bumper_blue"),
            (0.808, 0.038, 0.198, "bumper_black"),
        ]
        for off, thick, rad, pmat in plates:
            x0 = rx + sx * off
            x1 = rx + sx * (off + thick)
            b.cyl((x0, by_bar, bz_bar), (x1, by_bar, bz_bar), rad, pmat, segs=28)
            # Chrome inner hub ring
            b.cyl((x0 - sx * 0.002, by_bar, bz_bar), (x1 + sx * 0.002, by_bar, bz_bar), 0.062, "aluminum", segs=18)
        # Lock-jaw red clamp collar
        b.cyl((rx + sx * 0.855, by_bar, bz_bar), (rx + sx * 0.892, by_bar, bz_bar), 0.040, "pfr_red", segs=14)

    # --- D. 2-Tier Angled Steel Dumbbell Rack + 10 Hex Dumbbells + 2 Kettlebells (Right Side X = +0.84) ---
    dx = 0.84
    dd_r = 1.24
    # A-frame steel legs
    for sz in (-0.54, 0.54):
        b.box((dx, py0 + 0.025, sz), (0.44, 0.050, 0.055), "steel_dark", bevel=0.004)
        b.box((dx - 0.14, py0 + 0.39, sz), (0.052, 0.74, 0.052), "steel_dark", R(0, 0, -10), bevel=0.004)
        b.box((dx + 0.14, py0 + 0.36, sz), (0.052, 0.68, 0.052), "steel_dark", R(0, 0, 12), bevel=0.004)
    # 2 Tilted Steel Tray Shelves (lower & upper)
    for ty, tx_off in ((0.38, 0.03), (0.72, -0.02)):
        b.box((dx + tx_off, py0 + ty, 0.0), (0.28, 0.028, dd_r), "steel_dark", R(0, 0, -14), bevel=0.003)
        b.box((dx + tx_off - 0.135, py0 + ty - 0.015, 0.0), (0.024, 0.055, dd_r), "pfr_red", bevel=0.002)  # front lip rail
        # 5 Graduated Hex Rubber Dumbbells per tier (10 total!)
        for di in range(5):
            dz_d = -0.46 + di * 0.23
            r_hex = 0.052 + (0.016 if ty < 0.5 else 0.0) + di * 0.0045
            hw_d = 0.050 + di * 0.004
            yc = py0 + ty + r_hex + 0.014
            xc = dx + tx_off
            b.cyl((xc - 0.070, yc, dz_d), (xc + 0.070, yc, dz_d), 0.015, "chrome", segs=12)
            b.cyl((xc - 0.070 - hw_d, yc, dz_d), (xc - 0.070, yc, dz_d), r_hex, "bumper_black", segs=6)
            b.cyl((xc + 0.070, yc, dz_d), (xc + 0.070 + hw_d, yc, dz_d), r_hex, "bumper_black", segs=6)

    # 2 Cast-Iron Kettlebells resting on rubber mat in front-right corner
    for (kx, kz, kr, kmat) in ((0.64, 0.66, 0.088, "bumper_black"), (0.86, 0.66, 0.076, "pfr_red")):
        b.lathe([(kr * 0.68, 0.000), (kr, kr * 0.65), (kr * 0.96, kr * 1.15), (kr * 0.55, kr * 1.55)], (kx, py0, kz), (0, 1, 0), kmat, segs=18)
        b.sweep([(kx - kr * 0.58, py0 + kr * 1.38, kz), (kx - kr * 0.65, py0 + kr * 2.15, kz),
                 (kx + kr * 0.65, py0 + kr * 2.15, kz), (kx + kr * 0.58, py0 + kr * 1.38, kz)], 0.016, kmat, segs=8)


# =============================================================================
# MAIN DRIVER
# =============================================================================

def build_asset(fname, emit_fn):
    new_scene()
    b = Builder(Path(fname).stem)
    emit_fn(b)
    b.finish(OUT_GLB / fname, ground=True)


def main():
    global TEX_PATHS
    OUT_GLB.mkdir(parents=True, exist_ok=True)
    print("=== V10-I Portland Fire Station 9 Living Interior & Off-Duty Crew Props ===")
    try:
        new_scene()
        TEX_PATHS = build_all_textures()
        print(f"  Synthesized {len(TEX_PATHS)} packed procedural PBR/screen textures.")

        build_asset("st9_int_kitchen_range.glb", emit_kitchen_range)
        build_asset("st9_int_dining_table.glb", emit_dining_table)
        build_asset("st9_int_recliner_chair.glb", emit_recliner_chair)
        build_asset("st9_int_dayroom_tv.glb", emit_dayroom_tv)
        build_asset("st9_int_bunk_bed.glb", emit_bunk_bed)
        build_asset("st9_int_watch_desk.glb", emit_watch_desk)
        build_asset("st9_int_gym_rack.glb", emit_gym_rack)

        print(f"\n  {'GLB':30s}{'bytes':>10s}{'tris':>8s}{'mats':>6s}   W x H x D (m)          min_y")
        for n, sz, tris, d, lo, mats in REPORT:
            print(f"  {n:30s}{sz:>10,}{tris:>8,}{mats:>6d}   {d[0]:.3f} x {d[1]:.3f} x {d[2]:.3f}   {lo:.4f}")
        print(f"  Total: {len(REPORT)} GLBs | {sum(r[1] for r in REPORT):,} bytes | {sum(r[2] for r in REPORT):,} tris")
    finally:
        shutil.rmtree(TEMP_TEX_DIR, ignore_errors=True)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        traceback.print_exc()
        sys.stdout.flush()
        sys.exit(1)
