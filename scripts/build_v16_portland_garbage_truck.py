"""
V16 PORTLAND AUTOMATED SIDE-LOADER GARBAGE / RECYCLING TRUCK (Blender 5.3 BMesh + NumPy)
Peterbilt 520 / Autocar ACX Low-Entry Cab-Over + Heil/McNeilus Curved-Body Packer & Side Grabber Arm.

Run:
  /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 \
      --python scripts/build_v16_portland_garbage_truck.py

  Optional 4-view studio Cycles inspection sheet (512x384 x 4 -> 1024x768 sheet.png):
  /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 \
      --python scripts/build_v16_portland_garbage_truck.py -- --render /tmp/v16_garbage_sheet

Writes ONLY:
  godot_sim/assets_v4/v15_portland_garbage_truck.glb

Conventions (Godot space, metres):
  * Nose = -Z, rear tailgate = +Z, curbside (grabber arm / deep curb-view door) = +X, up = +Y.
  * Ground contact: min_y == 0.000 (tires sit cleanly on Y = 0).
  * Dimensions matching portland_civic_and_agency_fleet.gd:
      body size = (W=2.52, H=3.45, L=8.90) m, wheel_r = 0.52 m, wheelbase = 5.30 m, track = 2.12 m.
  * Nodes:
      Garbage_Body  -- sculpted cab-over, full 3D dual-drive interior, curved/ribbed compaction
                       hopper, curved rear tailgate, automated right-side bin-grabber arm,
                       exhaust stack & heat shield, hydraulic tank, chassis, mirrors, glazing
      Strobe_Amber  -- cab roof amber LED lightbar lenses + rear tailgate amber strobe lenses
      Wheel_FL / FR / RL / RR -- axle-centered pivots (y = 0.52), 22.5" deep-lugged refuse tires,
                                 10-lug steel front wheels & wide dual-tire rear assemblies
  * Textures: 2048x2048 Albedo, Normal (OpenGL +Y), ORM (AO/Roughness/Metallic), Emission, plus
    512x512 RGBA cab glazing, all packed via save -> reload -> pack for Blender 5.3.
"""
import json
import math
import shutil
import struct
import sys
import tempfile
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_v8_pfr_gear as v8  # noqa: E402
from build_v8_pfr_gear import FONT_BLACK, FONT_SANS, G2B, PI, raster_text  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
OUT = REPO / "godot_sim" / "assets_v4" / "v15_portland_garbage_truck.glb"
if "--out" in sys.argv:
    OUT = Path(sys.argv[sys.argv.index("--out") + 1])
RENDER = Path(sys.argv[sys.argv.index("--render") + 1]) if "--render" in sys.argv else None

TMP = Path(tempfile.mkdtemp(prefix="v16_garbage_", dir="/tmp"))

# --- Target Budget & Dimensions (Godot space, metres) -------------------------------------------
MIN_TRIS = 13000
MAX_TRIS = 17000
MIN_PEAK = 200

LENGTH = 8.90
WIDTH = 2.52
HEIGHT = 3.45
HL = LENGTH * 0.5       # 4.45 m (-4.45 front bumper to +4.45 rear bumper)
HW = WIDTH * 0.5        # 1.26 m (curved packer body half-width)

WHEEL_R = 0.52
WHEELBASE = 5.30
TRACK = 2.12
AXLE_F = -2.85          # front steer axle Z
AXLE_R = AXLE_F + WHEELBASE  # +2.45 m rear drive axle Z
TRACK_F = TRACK * 0.5   # 1.06 m front wheel pivot |X|
TRACK_R = 0.96          # rear dual-wheel assembly pivot |X| (outermost rubber at 1.24 m < 1.26 m)

# Longitudinal layout Z coordinates
BUMP_F_Z = -4.45        # front galvanized bumper leading face
CAB_F_Z = -4.28         # curved cab-over front nose centerline
CAB_R_Z = -2.18         # cab rear bulkhead
CAB_HW = 1.19           # cab half-width (2.38 m; sleeker than 2.52 m packer body)
BODY_F_Z = -1.48        # curved packer hopper front bulkhead
HOPPER_END_Z = -0.22    # end of recessed top hopper opening, start of closed compaction barrel
BODY_R_Z = 3.28         # packer body rear seam / tailgate hinge line
TAIL_END_Z = 4.34       # curved convex rear tailgate crown
BUMP_R_Z = 4.45         # heavy rear tubular underride bumper trailing edge

# --- Authentic Portland Sanitation Palette ------------------------------------------------------
def hex3(s):
    return tuple(int(s[i:i + 2], 16) / 255.0 for i in (1, 3, 5))


PNW_GREEN = hex3("#1D5432")       # Pacific Northwest forest green
PNW_GREEN_DK = hex3("#133B22")    # Deep forest shade
PNW_TEAL = hex3("#1D7A5C")        # Accent compost/recycle teal
RECYCLE_LIME = hex3("#78C83C")    # Bright recycle/compost graphic lime
WHITE_BODY = hex3("#F2F5F2")      # Clean crisp sanitation white
SAFETY_YELLOW = hex3("#F0BE1A")   # High-vis chevron & safety yellow
SAFETY_RED = hex3("#C82020")      # DOT tape & brake lamp red
CHARCOAL = hex3("#1D2024")        # Chassis & trim charcoal
DARK_STEEL = hex3("#3A4047")      # Structural steel
GALV_STEEL = hex3("#A0A6AC")      # Galvanized steel bumper
CHROME = hex3("#EAEFF2")          # Mirror chrome / stainless
BRUSHED_ALU = hex3("#BDC4CB")     # Brushed aluminum tank & diamond tread
TIRE_BLACK = hex3("#161719")      # Heavy refuse tire rubber
AMBER_STROBE = hex3("#FFA81A")    # Amber warning strobe
AMBER_HOT = hex3("#FFD260")       # Hot strobe core
WHEEL_GREY = hex3("#CDD2D6")      # Commercial 22.5" steel rim


# ================================================================================================
# 1. 2048x2048 PBR TEXTURE ATLAS (Albedo, Normal OpenGL +Y, ORM, Emission) + 512x512 GLAZING RGBA
# ================================================================================================

ATLAS = 2048
TILE_SZ = 256
TILE_GUTTER = 20

# Upper half (y = 0..1024): high-res livery & decal regions (x, y, w, h)
DECALS = {
    "compactor_side": (0,    0,    2048, 512),
    "rear_chevron":   (0,    512,  1024, 320),
    "cab_door":       (1024, 512,  640,  320),
    "plate_or":       (1664, 512,  384,  192),
    "dash_cluster":   (1664, 704,  384,  128),
    "dot_tape":       (0,    832,  512,  192),
    "backup_screen":  (512,  832,  512,  192),
    "cab_badge":      (1024, 832,  512,  192),
    "tail_lights":    (1536, 832,  512,  192),
}

# Lower half (y = 1024..2048): 8 x 4 grid of 256x256 seamless PBR material tiles
# key: (col, row, uv_world_scale_m)
TILES = {
    # Row 0 (y=1024..1280)
    "paint_green":    (0, 0, 1.20),
    "paint_white":    (1, 0, 1.20),
    "paint_lime":     (2, 0, 1.00),
    "paint_yellow":   (3, 0, 0.80),
    "galv_steel":     (4, 0, 0.65),
    "chrome":         (5, 0, 0.50),
    "brushed_alu":    (6, 0, 0.60),
    "chassis_black":  (7, 0, 0.80),
    # Row 1 (y=1280..1536)
    "dark_steel":     (0, 1, 0.70),
    "perf_shield":    (1, 1, 0.35),
    "grille_mesh":    (2, 1, 0.45),
    "diamond_plate":  (3, 1, 0.35),
    "tire_rubber":    (4, 1, 0.45),
    "tire_tread":     (5, 1, 0.35),
    "hose_rubber":    (6, 1, 0.30),
    "mudflap_rubber": (7, 1, 0.40),
    # Row 2 (y=1536..1792)
    "wheel_steel":    (0, 2, 0.55),
    "hydraulic_tank": (1, 2, 0.70),
    "cab_dash":       (2, 2, 0.45),
    "seat_fabric":    (3, 2, 0.40),
    "cab_liner":      (4, 2, 0.80),
    "brass_fitting":  (5, 2, 0.25),
    "hopper_grime":   (6, 2, 0.90),
    "mirror_glass":   (7, 2, 0.50),
    # Row 3 (y=1792..2048)
    "headlight_lens": (0, 3, 0.25),
    "amber_lens":     (1, 3, 0.20),
    "red_lens":       (2, 3, 0.20),
    "white_led":      (3, 3, 0.20),
    "strobe_amber":   (4, 3, 0.25),
    "joystick_red":   (5, 3, 0.20),
    "warning_stripe": (6, 3, 0.40),
    "rust_wear":      (7, 3, 0.45),
}


def _grid(h, w):
    return np.mgrid[0:h, 0:w].astype(np.float64) + 0.5


def _smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _mix(img, col, mask):
    img += (np.array(col, dtype=np.float64) - img) * np.clip(mask, 0.0, 1.0)[..., None]


def _noise_periodic(h, w, freq_y, freq_x, seed):
    rng = np.random.default_rng(seed)
    spec = np.fft.rfft2(rng.standard_normal((h, w)))
    ky = np.fft.fftfreq(h)[:, None] * (h / max(freq_y, 1.0))
    kx = np.fft.rfftfreq(w)[None, :] * (w / max(freq_x, 1.0))
    spec *= np.exp(-2.0 * (ky * ky + kx * kx))
    spec[0, 0] = 0.0
    out = np.fft.irfft2(spec, s=(h, w))
    s = float(out.std())
    return out / max(s, 1e-8)


def _fbm(h, w, freqs, seed):
    acc = np.zeros((h, w), dtype=np.float64)
    amp = 1.0
    norm = 0.0
    for i, f in enumerate(freqs):
        acc += amp * _noise_periodic(h, w, f, f, seed + i * 31)
        norm += amp
        amp *= 0.5
    return acc / max(norm, 1e-8)


def _height_to_normal(height, strength=2.0, periodic=True):
    """Converts height field (row 0 = top / +V) to OpenGL +Y tangent-space normal RGB in [0, 1]."""
    if periodic:
        dh_dx = (np.roll(height, -1, axis=1) - np.roll(height, 1, axis=1)) * 0.5 * strength
        dh_dy = (np.roll(height, 1, axis=0) - np.roll(height, -1, axis=0)) * 0.5 * strength
    else:
        dh_dx = np.gradient(height, axis=1) * strength
        dh_dy = -np.gradient(height, axis=0) * strength
    nx = -dh_dx
    ny = -dh_dy
    nz = np.ones_like(height)
    inv = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz + 1e-12)
    return np.stack([0.5 + 0.5 * nx * inv, 0.5 + 0.5 * ny * inv, 0.5 + 0.5 * nz * inv], axis=-1)


def _draw_text(img, s, cx, cy, col, width=None, height=None, font=FONT_SANS, emit=None, glow=1.0, k=2):
    h, w, _ = img.shape
    m = raster_text((h * k, w * k), s, cx * k, cy * k, font,
                    width=width * k if width else None,
                    height=height * k if height else None)
    m = m.reshape(h, k, w, k).mean((1, 3))
    _mix(img, col, m)
    if emit is not None:
        _mix(emit, tuple(c * glow for c in col), m)
    return m


def _recycle_emblem_mask(xx, yy, cx, cy, rad):
    """Clean stylized 3-arrow recycling ring + center compost leaf mask."""
    dx = (xx - cx) / rad
    dy = (yy - cy) / rad
    r = np.hypot(dx, dy)
    ang = np.arctan2(dy, dx)
    # 3 curved arrow arcs at 120 deg intervals
    sec = ((ang + PI) / (2.0 * PI / 3.0)) % 1.0
    ring = _smooth(0.56, 0.60, r) * _smooth(0.92, 0.88, r) * _smooth(0.08, 0.14, sec) * _smooth(0.84, 0.78, sec)
    # 3 triangular arrowheads at sector ends
    heads = np.zeros_like(r)
    for k in range(3):
        a = -PI + (k + 0.84) * (2.0 * PI / 3.0)
        ca, sa = math.cos(a), math.sin(a)
        tx, ty = -sa, ca  # tangent
        px, py = dx - ca * 0.74, dy - sa * 0.74
        u = px * tx + py * ty
        v = px * ca + py * sa
        head = (u > -0.05) & (u < 0.24) & (np.abs(v) < (0.24 - u) * 0.95)
        heads = np.maximum(heads, head.astype(np.float64))
    # Inner stylized compost leaf
    lu = dx * 0.707 + dy * 0.707
    lv = -dx * 0.707 + dy * 0.707
    leaf = ((lu / 0.42) ** 2 + (lv / 0.23) ** 2 < 1.0).astype(np.float64)
    vein = (np.abs(lv) < 0.035) & (np.abs(lu) < 0.34)
    leaf = np.clip(leaf - 0.8 * vein, 0.0, 1.0)
    return np.clip(np.maximum(ring, heads), 0.0, 1.0), leaf


def _paint_compactor_side(alb, nrm, orm, emi, w, h):
    """2048x512 curved packer flank livery: PNW forest green + crisp white swoosh + lime/teal stripe."""
    yy, xx = _grid(h, w)
    u = xx / w
    v = yy / h   # 0 = top shoulder, 1 = bottom rub-rail

    # Base PNW forest green with fine automotive clearcoat micro-grain
    micro = _fbm(h, w, (18.0, 64.0), 101)
    alb[:] = np.clip(np.array(PNW_GREEN) * (1.0 + 0.025 * micro)[..., None], 0.0, 1.0)
    orm[:] = (1.0, 0.26, 0.04)
    height = 0.08 * micro

    # Crisp white upper-mid sweeping banner swoosh (angled smoothly toward the front nose)
    top_edge = 0.14 + 0.03 * np.sin(u * PI * 1.1)
    bot_edge = 0.64 + 0.09 * _smooth(0.10, 0.88, u) - 0.03 * np.sin(u * PI * 1.8)
    white_band = _smooth(top_edge - 0.008, top_edge + 0.008, v) * _smooth(bot_edge + 0.008, bot_edge - 0.008, v)
    _mix(alb, WHITE_BODY, white_band)
    orm[..., 1] = orm[..., 1] * (1.0 - white_band) + 0.23 * white_band

    # Bright recycle lime & PNW teal dynamic accent ribbons framing the swoosh
    lime_band = _smooth(bot_edge - 0.006, bot_edge + 0.006, v) * _smooth(bot_edge + 0.070, bot_edge + 0.058, v)
    teal_band = _smooth(bot_edge + 0.064, bot_edge + 0.074, v) * _smooth(bot_edge + 0.115, bot_edge + 0.105, v)
    top_lime = _smooth(top_edge - 0.048, top_edge - 0.038, v) * _smooth(top_edge + 0.004, top_edge - 0.004, v)
    _mix(alb, RECYCLE_LIME, np.maximum(lime_band, top_lime))
    _mix(alb, PNW_TEAL, teal_band)

    # Stylized recycle arrows + compost leaf emblem near forward third
    arrows, leaf = _recycle_emblem_mask(xx, yy, w * 0.155, h * 0.40, h * 0.21)
    _mix(alb, PNW_GREEN, arrows)
    _mix(alb, RECYCLE_LIME, leaf)

    # Crisp authentic Portland sanitation typography (NO fake names, NO 555 numbers)
    _draw_text(alb, "PORTLAND RECYCLING & COMPOST", w * 0.57, h * 0.31, PNW_GREEN,
               width=w * 0.66, height=h * 0.18, font=FONT_BLACK, k=2)
    # Dark green sub-ribbon bar behind ARROW SANITARY
    sub_bar = ((xx > w * 0.27) & (xx < w * 0.87) & (yy > h * 0.45) & (yy < h * 0.60)).astype(np.float64)
    _mix(alb, PNW_GREEN, sub_bar)
    _draw_text(alb, "ARROW SANITARY", w * 0.57, h * 0.525, WHITE_BODY,
               width=w * 0.46, height=h * 0.115, font=FONT_BLACK, k=2)
    _draw_text(alb, "UNIT 418", w * 0.92, h * 0.82, WHITE_BODY,
               width=w * 0.11, height=h * 0.065, font=FONT_SANS, k=2)

    # Panel seam grooves & rivet rows (in both albedo AO & normal map height!)
    for su in (0.19, 0.36, 0.53, 0.70, 0.87):
        seam = np.exp(-((u - su) / 0.0018) ** 2)
        alb *= (1.0 - 0.28 * seam)[..., None]
        orm[..., 0] *= (1.0 - 0.35 * seam)
        height -= 0.45 * seam
        # Rivet dots alongside seam
        riv_y = ((yy % 24.0) - 12.0) / 3.2
        riv_x = np.minimum(np.abs(xx - (su * w - 10.0)), np.abs(xx - (su * w + 10.0))) / 3.2
        rivet = np.clip(1.0 - (riv_x * riv_x + riv_y * riv_y), 0.0, 1.0)
        height += 0.25 * rivet
        alb *= (1.0 - 0.10 * rivet)[..., None]

    # Subtle lower road grime & hydraulic wear streaks near hopper
    grime_noise = _fbm(h, w, (12.0, 48.0), 107)
    road_grime = _smooth(0.76, 0.99, v) * np.clip(0.55 + 0.35 * grime_noise, 0.0, 1.0)
    _mix(alb, (0.16, 0.17, 0.15), road_grime * 0.42)
    orm[..., 1] = np.clip(orm[..., 1] + 0.38 * road_grime, 0.0, 1.0)

    # Subtle vertical hydraulic oil streak near front hopper seam
    hyd_streak = np.exp(-((u - 0.06) / 0.03) ** 2) * _smooth(0.20, 0.85, v) * np.clip(0.5 + 0.5 * grime_noise, 0, 1)
    _mix(alb, (0.10, 0.12, 0.10), hyd_streak * 0.25)

    # DOT-C2 alternating Red / White conspicuity reflective tape along bottom rub-rail
    dot_mask = (v > 0.905) & (v < 0.965)
    stripe_idx = (np.floor(xx / 68.0).astype(int) % 2) == 0
    dot_col = np.where(stripe_idx[..., None], np.array(SAFETY_RED), np.array((0.96, 0.97, 0.98)))
    # Prismatic diamond sheen on DOT tape
    prism = 0.90 + 0.10 * np.sin((xx + yy) * 0.7) * np.sin((xx - yy) * 0.7)
    alb[dot_mask] = np.clip(dot_col[dot_mask] * prism[dot_mask, None], 0.0, 1.0)
    orm[dot_mask] = (1.0, 0.16, 0.15)
    height[dot_mask] += 0.12 * prism[dot_mask]

    nrm[:] = _height_to_normal(height, strength=1.8, periodic=False)


def _paint_rear_chevron(alb, nrm, orm, emi, w, h):
    """1024x320 curved rear tailgate high-visibility diagonal safety chevrons + warning plaque."""
    yy, xx = _grid(h, w)
    # 45-degree upward-pointing safety chevrons (sloping down & out from centerline)
    period = 68.0
    d = (yy + np.abs(xx - w * 0.5)) / period
    phase = d % 1.0
    is_yel = phase < 0.50
    is_pin = (np.abs(phase - 0.50) < 0.04) | (phase < 0.04) | (phase > 0.96)
    alb[:] = np.where(is_yel[..., None], np.array(SAFETY_YELLOW), np.array(PNW_GREEN))
    _mix(alb, WHITE_BODY, is_pin.astype(np.float64))
    # Prismatic sheeting micro-lattice
    prism = 0.92 + 0.08 * np.sin((xx + yy) * 0.65) * np.sin((xx - yy) * 0.65)
    alb *= prism[..., None]
    orm[:] = (1.0, 0.22, 0.08)

    # Centered white-bordered safety warning sign plaque
    px0, px1, py0, py1 = int(w * 0.21), int(w * 0.79), int(h * 0.18), int(h * 0.82)
    outer = (xx > px0 - 8) & (xx < px1 + 8) & (yy > py0 - 8) & (yy < py1 + 8)
    inner = (xx > px0) & (xx < px1) & (yy > py0) & (yy < py1)
    _mix(alb, CHARCOAL, outer.astype(np.float64))
    _mix(alb, WHITE_BODY, inner.astype(np.float64))
    header = inner & (yy < py0 + (py1 - py0) * 0.36)
    _mix(alb, SAFETY_YELLOW, header.astype(np.float64))
    _draw_text(alb, "CAUTION - FREQUENT STOPS", w * 0.50, py0 + (py1 - py0) * 0.18, CHARCOAL,
               width=(px1 - px0) * 0.90, height=(py1 - py0) * 0.22, font=FONT_BLACK, k=2)
    _draw_text(alb, "STAY BACK 50 FT", w * 0.50, py0 + (py1 - py0) * 0.54, SAFETY_RED,
               width=(px1 - px0) * 0.72, height=(py1 - py0) * 0.22, font=FONT_BLACK, k=2)
    _draw_text(alb, "ARROW SANITARY  -  PORTLAND, OR", w * 0.50, py0 + (py1 - py0) * 0.82, PNW_GREEN,
               width=(px1 - px0) * 0.84, height=(py1 - py0) * 0.14, font=FONT_SANS, k=2)

    height = 0.08 * prism + 0.30 * outer.astype(np.float64) - 0.12 * inner.astype(np.float64)
    nrm[:] = _height_to_normal(height, strength=1.6, periodic=False)


def _paint_cab_door(alb, nrm, orm, emi, w, h):
    """640x320 white cab-over door with PNW green/lime lower stripe & Arrow Sanitary Portland mark."""
    yy, xx = _grid(h, w)
    v = yy / h
    alb[:] = WHITE_BODY
    orm[:] = (1.0, 0.24, 0.02)

    _mix(alb, RECYCLE_LIME, _smooth(0.68, 0.70, v) * _smooth(0.77, 0.75, v))
    _mix(alb, PNW_GREEN, _smooth(0.75, 0.77, v))

    arrows, leaf = _recycle_emblem_mask(xx, yy, w * 0.16, h * 0.34, h * 0.18)
    _mix(alb, PNW_GREEN, arrows)
    _mix(alb, RECYCLE_LIME, leaf)

    _draw_text(alb, "ARROW SANITARY", w * 0.60, h * 0.25, PNW_GREEN,
               width=w * 0.64, height=h * 0.18, font=FONT_BLACK, k=2)
    _draw_text(alb, "PORTLAND RECYCLING & COMPOST", w * 0.60, h * 0.45, PNW_TEAL,
               width=w * 0.64, height=h * 0.10, font=FONT_SANS, k=2)
    _draw_text(alb, "PORTLAND FRANCHISED HAULER  -  UNIT 418", w * 0.50, h * 0.88, WHITE_BODY,
               width=w * 0.86, height=h * 0.11, font=FONT_SANS, k=2)

    micro = _fbm(h, w, (16.0, 48.0), 123)
    nrm[:] = _height_to_normal(0.06 * micro, strength=1.2, periodic=False)


def _paint_oregon_plate(alb, nrm, orm, emi, w, h):
    """384x192 Oregon commercial license plate (E 48219)."""
    yy, xx = _grid(h, w)
    alb[:] = (0.76, 0.86, 0.92)
    orm[:] = (1.0, 0.30, 0.15)
    # Cascade mountain ridge & centered Douglas fir silhouette
    ridge = h * (0.62 - 0.10 * np.abs(np.sin(xx / w * 8.5)) - 0.12 * np.exp(-((xx / w - 0.5) / 0.18) ** 2))
    _mix(alb, (0.56, 0.72, 0.82), (yy > ridge).astype(np.float64))
    fir = ((np.abs(xx - w * 0.5) < (yy - h * 0.18) * 0.22) & (yy > h * 0.18) & (yy < h * 0.84)).astype(np.float64)
    _mix(alb, (0.22, 0.48, 0.32), fir * 0.55)
    navy = (0.05, 0.10, 0.28)
    _draw_text(alb, "OREGON", w * 0.50, h * 0.15, navy, width=w * 0.38, height=h * 0.15, font=FONT_BLACK, k=2)
    m_num = _draw_text(alb, "E 48219", w * 0.50, h * 0.54, (0.03, 0.06, 0.18),
                       width=w * 0.84, height=h * 0.44, font=FONT_BLACK, k=2)
    _draw_text(alb, "COMMERCIAL", w * 0.50, h * 0.89, navy, width=w * 0.44, height=h * 0.10, font=FONT_SANS, k=2)
    # Mounting bolts
    for bx in (0.10, 0.90):
        for by in (0.14, 0.86):
            _mix(alb, (0.35, 0.37, 0.40), (np.hypot(xx - w * bx, yy - h * by) < 5.5).astype(np.float64))
    border = ((xx < 6) | (xx > w - 6) | (yy < 6) | (yy > h - 6)).astype(np.float64)
    _mix(alb, (0.15, 0.22, 0.35), border)
    nrm[:] = _height_to_normal(0.35 * m_num + 0.25 * border, strength=2.2, periodic=False)


def _paint_dash_cluster(alb, nrm, orm, emi, w, h):
    """384x128 illuminated dual-drive instrument gauge cluster."""
    yy, xx = _grid(h, w)
    alb[:] = (0.04, 0.045, 0.055)
    orm[:] = (1.0, 0.22, 0.05)
    for cx, r, label in ((0.20, 0.38, "55"), (0.50, 0.38, "18"), (0.76, 0.26, "110")):
        d = np.hypot(xx - w * cx, yy - h * 0.52)
        ang = np.arctan2(yy - h * 0.52, xx - w * cx)
        ring = np.abs(d - h * r) < 2.2
        ticks = (np.abs(d - h * r * 0.86) < 4.5) & (np.abs(((ang * 16.0 / PI) % 1.0) - 0.5) > 0.34)
        needle = (np.abs((yy - h * 0.52) + (xx - w * cx) * 0.65) < 2.4) & (d < h * r * 0.78) & (xx < w * cx)
        for mask, col in ((ring, (0.45, 0.72, 0.90)), (ticks, (0.92, 0.96, 1.0)), (needle, (1.0, 0.32, 0.08))):
            _mix(alb, col, mask.astype(np.float64))
            _mix(emi, col, mask.astype(np.float64) * 0.85)
        _draw_text(alb, label, w * cx, h * 0.72, (0.95, 0.98, 1.0), height=h * 0.16, emit=emi, glow=0.85, k=2)
    # Indicator lamps on right
    for i, col in enumerate(((0.15, 0.95, 0.30), (1.0, 0.68, 0.08), (1.0, 0.16, 0.10), (0.20, 0.62, 1.0))):
        m = ((np.abs(xx - w * 0.93) < 9.0) & (np.abs(yy - h * (0.20 + 0.20 * i)) < 7.0)).astype(np.float64)
        _mix(alb, col, m)
        _mix(emi, col, m * 0.95)
    nrm[:] = (0.5, 0.5, 1.0)


def _paint_dot_tape(alb, nrm, orm, emi, w, h):
    """512x192 DOT-C2 red/white reflective conspicuity tape strip."""
    yy, xx = _grid(h, w)
    idx = (np.floor(xx / 64.0).astype(int) % 2) == 0
    alb[:] = np.where(idx[..., None], np.array(SAFETY_RED), np.array((0.96, 0.97, 0.98)))
    prism = 0.88 + 0.12 * np.sin((xx + yy) * 0.5) * np.sin((xx - yy) * 0.5)
    alb *= prism[..., None]
    orm[:] = (1.0, 0.15, 0.15)
    nrm[:] = _height_to_normal(0.25 * prism, strength=2.0, periodic=True)


def _paint_backup_screen(alb, nrm, orm, emi, w, h):
    """512x192 cab interior rear/curbside camera LCD screen."""
    yy, xx = _grid(h, w)
    alb[:] = (0.06, 0.08, 0.10)
    orm[:] = (1.0, 0.18, 0.0)
    # Stylized asphalt road perspective + guide lines
    road = (yy > h * 0.35) & (np.abs(xx - w * 0.5) < (yy - h * 0.20) * 1.45)
    _mix(alb, (0.22, 0.24, 0.26), road.astype(np.float64))
    _mix(emi, (0.14, 0.16, 0.18), road.astype(np.float64))
    # Green/yellow/red parking guide lines
    for y_frac, col in ((0.48, (0.20, 0.95, 0.30)), (0.68, (1.0, 0.82, 0.10)), (0.84, (1.0, 0.18, 0.12))):
        line = ((np.abs(yy - h * y_frac) < 3.5) & (np.abs(xx - w * 0.5) < w * (0.18 + 0.24 * y_frac))).astype(np.float64)
        _mix(alb, col, line)
        _mix(emi, col, line * 0.9)
    _draw_text(alb, "CURB CAM  ACTIVE", w * 0.50, h * 0.15, (0.30, 1.0, 0.45),
               width=w * 0.65, height=h * 0.14, emit=emi, glow=0.8, k=2)
    nrm[:] = (0.5, 0.5, 1.0)


def _paint_cab_badge(alb, nrm, orm, emi, w, h):
    """512x192 front cab chrome emblem & clean nose plaque."""
    yy, xx = _grid(h, w)
    alb[:] = PNW_GREEN
    orm[:] = (1.0, 0.22, 0.25)
    oval = (((xx - w * 0.5) / (w * 0.44)) ** 2 + ((yy - h * 0.5) / (h * 0.38)) ** 2)
    rim = ((oval < 1.0) & (oval > 0.78)).astype(np.float64)
    _mix(alb, CHROME, rim)
    orm[rim > 0.5] = (1.0, 0.10, 0.95)
    _draw_text(alb, "ARROW", w * 0.50, h * 0.50, WHITE_BODY, width=w * 0.62, height=h * 0.44, font=FONT_BLACK, k=2)
    nrm[:] = _height_to_normal(0.35 * rim, strength=1.8, periodic=False)


def _paint_tail_lights(alb, nrm, orm, emi, w, h):
    """512x192 commercial LED tail/brake/turn/reverse pod cluster."""
    yy, xx = _grid(h, w)
    alb[:] = CHARCOAL
    orm[:] = (1.0, 0.20, 0.05)
    height = np.zeros((h, w), dtype=np.float64)
    for cx, col, em_mul in ((0.20, (0.92, 0.08, 0.06), 0.95),
                            (0.50, (1.00, 0.56, 0.05), 0.85),
                            (0.80, (0.94, 0.97, 1.00), 0.55)):
        d = np.hypot(xx - w * cx, yy - h * 0.50)
        rad = h * 0.36
        lens = _smooth(rad + 2.0, rad - 2.0, d)
        ring = _smooth(rad * 0.55, rad * 0.68, d) * lens
        dots = (0.70 + 0.30 * np.cos(d * 0.45) * np.cos(np.arctan2(yy - h * 0.5, xx - w * cx) * 10.0)) * lens
        _mix(alb, col, lens)
        _mix(alb, (1.0, 0.92, 0.78), ring * 0.35)
        _mix(emi, tuple(c * em_mul for c in col), np.clip(dots + 0.4 * ring, 0.0, 1.0))
        height += 0.30 * lens + 0.12 * dots
    nrm[:] = _height_to_normal(height, strength=2.0, periodic=False)


def _make_tile(key):
    """Returns (alb[256,256,3], nrm[256,256,3], orm[256,256,3], emi[256,256,3]) for a seamless PBR tile."""
    n = TILE_SZ
    yy, xx = _grid(n, n)
    alb = np.full((n, n, 3), 0.5, dtype=np.float64)
    orm = np.ones((n, n, 3), dtype=np.float64) * (1.0, 0.5, 0.0)
    emi = np.zeros((n, n, 3), dtype=np.float64)
    h = np.zeros((n, n), dtype=np.float64)

    f_lo = _fbm(n, n, (4.0, 10.0), abs(hash(key)) % 9973 + 11)
    f_hi = _fbm(n, n, (16.0, 42.0), abs(hash(key)) % 9973 + 53)

    if key in ("paint_green", "paint_white", "paint_lime", "paint_yellow"):
        base = {"paint_green": PNW_GREEN, "paint_white": WHITE_BODY,
                "paint_lime": RECYCLE_LIME, "paint_yellow": SAFETY_YELLOW}[key]
        ro = 0.25 if key != "paint_yellow" else 0.32
        alb[:] = np.clip(np.array(base) * (1.0 + 0.025 * f_lo + 0.012 * f_hi)[..., None], 0.0, 1.0)
        orm[:] = (1.0, ro, 0.03)
        h = 0.06 * f_hi
    elif key == "galv_steel":
        # Galvanized crystalline zinc spangle
        spangle = np.sin(xx * 0.14 + f_lo * 2.2) * np.cos(yy * 0.14 - f_lo * 2.0)
        alb[:] = np.clip(np.array(GALV_STEEL) * (0.92 + 0.14 * spangle + 0.06 * f_hi)[..., None], 0.0, 1.0)
        orm[..., 0] = 1.0
        orm[..., 1] = np.clip(0.38 + 0.12 * spangle, 0.20, 0.60)
        orm[..., 2] = 0.84
        h = 0.18 * spangle + 0.10 * f_hi
    elif key == "chrome":
        alb[:] = np.clip(np.array(CHROME) * (0.97 + 0.03 * f_hi)[..., None], 0.0, 1.0)
        orm[:] = (1.0, 0.09, 0.98)
        h = 0.03 * f_hi
    elif key == "brushed_alu":
        brush = _noise_periodic(n, n, 4.0, 64.0, 211)
        alb[:] = np.clip(np.array(BRUSHED_ALU) * (0.95 + 0.07 * brush)[..., None], 0.0, 1.0)
        orm[:] = (1.0, 0.26, 0.90)
        h = 0.14 * brush
    elif key == "chassis_black":
        alb[:] = np.clip(np.array(CHARCOAL) * (0.90 + 0.18 * f_lo)[..., None], 0.0, 1.0)
        orm[:] = (1.0, 0.46, 0.35)
        h = 0.16 * f_hi
    elif key == "dark_steel":
        alb[:] = np.clip(np.array(DARK_STEEL) * (0.90 + 0.15 * f_lo + 0.08 * f_hi)[..., None], 0.0, 1.0)
        orm[:] = (1.0, 0.44, 0.72)
        h = 0.22 * f_hi
    elif key == "perf_shield":
        # Perforated stainless exhaust heat shield: crisp staggered circular punch holes!
        row_shift = ((yy // 20.0) % 2) * 10.0
        px = ((xx + row_shift) % 20.0) - 10.0
        py = (yy % 20.0) - 10.0
        d = np.hypot(px, py)
        hole = _smooth(5.6, 4.4, d)
        alb[:] = np.array((0.82, 0.85, 0.87)) * (1.0 - 0.88 * hole)[..., None] + 0.02
        orm[..., 0] = 1.0 - 0.75 * hole
        orm[..., 1] = 0.18 + 0.65 * hole
        orm[..., 2] = 0.94 * (1.0 - hole)
        h = -0.85 * hole
    elif key == "grille_mesh":
        # Recessed horizontal mesh radiator grille
        slat_y = (yy % 16.0)
        bar_x = (xx % 32.0)
        open_v = ((slat_y > 4.0) & (slat_y < 13.0) & (bar_x > 3.0) & (bar_x < 29.0)).astype(np.float64)
        alb[:] = np.where(open_v[..., None] > 0.5, np.array((0.05, 0.055, 0.065)), np.array((0.26, 0.28, 0.31)))
        orm[..., 0] = 1.0 - 0.70 * open_v
        orm[..., 1] = 0.35 + 0.45 * open_v
        orm[..., 2] = 0.65 * (1.0 - open_v)
        h = -0.75 * open_v
    elif key == "diamond_plate":
        # Aluminum anti-slip diamond tread plate
        gx, gy = (xx % 32.0) - 16.0, (yy % 32.0) - 16.0
        rot_flip = (((xx // 32.0) + (yy // 32.0)) % 2) > 0.5
        u = np.where(rot_flip, (gx + gy) * 0.707, (gx - gy) * 0.707)
        v = np.where(rot_flip, (-gx + gy) * 0.707, (gx + gy) * 0.707)
        loz = np.clip(1.0 - (u / 10.0) ** 2 - (v / 3.4) ** 2, 0.0, 1.0)
        alb[:] = np.clip(np.array(BRUSHED_ALU) * (0.90 + 0.16 * loz + 0.05 * f_hi)[..., None], 0.0, 1.0)
        orm[:] = (1.0, 0.32, 0.86)
        h = 0.70 * loz
    elif key == "tire_rubber":
        ribs = 0.5 + 0.5 * np.sin(xx * 2.0 * PI / 16.0)
        alb[:] = np.clip(np.array(TIRE_BLACK) * (0.88 + 0.24 * f_lo + 0.08 * ribs)[..., None], 0.0, 1.0)
        orm[:] = (1.0, 0.86, 0.0)
        h = 0.24 * ribs + 0.18 * f_hi
    elif key == "tire_tread":
        # Deep commercial refuse chevron tread sipes
        zig = np.sin((xx + np.abs((yy % 64.0) - 32.0) * 0.8) * 2.0 * PI / 32.0)
        lug = _smooth(-0.15, 0.20, zig)
        alb[:] = np.clip(np.array((0.08, 0.082, 0.088)) * (0.78 + 0.38 * lug + 0.12 * f_lo)[..., None], 0.0, 1.0)
        orm[..., 0] = 0.70 + 0.30 * lug
        orm[..., 1] = 0.88
        orm[..., 2] = 0.0
        h = 0.85 * lug + 0.15 * f_hi
    elif key == "hose_rubber":
        # Ribbed black rubber gripping belts & braided hydraulic hoses
        rib = 0.5 + 0.5 * np.sin(yy * 2.0 * PI / 12.0)
        alb[:] = np.clip(np.array((0.075, 0.08, 0.085)) * (0.85 + 0.25 * rib)[..., None], 0.0, 1.0)
        orm[:] = (1.0, 0.72, 0.04)
        h = 0.45 * rib + 0.10 * f_hi
    elif key == "mudflap_rubber":
        groove = 0.5 + 0.5 * np.sin(xx * 2.0 * PI / 10.0)
        alb[:] = np.clip(np.array((0.085, 0.088, 0.095)) * (0.86 + 0.22 * groove + 0.10 * f_lo)[..., None], 0.0, 1.0)
        orm[:] = (1.0, 0.82, 0.0)
        h = 0.35 * groove + 0.10 * f_hi
    elif key == "wheel_steel":
        alb[:] = np.clip(np.array(WHEEL_GREY) * (0.93 + 0.10 * f_lo)[..., None], 0.0, 1.0)
        orm[:] = (1.0, 0.30, 0.72)
        h = 0.10 * f_hi
    elif key == "hydraulic_tank":
        alb[:] = np.clip(np.array((0.14, 0.22, 0.17)) * (0.92 + 0.14 * f_lo)[..., None], 0.0, 1.0)
        orm[:] = (1.0, 0.36, 0.48)
        h = 0.12 * f_hi
    elif key == "cab_dash":
        alb[:] = np.clip(np.array((0.13, 0.14, 0.16)) * (0.92 + 0.12 * f_hi)[..., None], 0.0, 1.0)
        orm[:] = (1.0, 0.62, 0.0)
        h = 0.22 * f_hi
    elif key == "seat_fabric":
        weave = 0.5 + 0.5 * np.sin(xx * PI / 3.0) * np.sin(yy * PI / 3.0)
        alb[:] = np.clip(np.array((0.18, 0.20, 0.22)) * (0.88 + 0.18 * weave + 0.10 * f_lo)[..., None], 0.0, 1.0)
        orm[:] = (1.0, 0.84, 0.0)
        h = 0.30 * weave
    elif key == "cab_liner":
        alb[:] = np.clip(np.array((0.55, 0.58, 0.60)) * (0.94 + 0.08 * f_hi)[..., None], 0.0, 1.0)
        orm[:] = (1.0, 0.78, 0.0)
        h = 0.10 * f_hi
    elif key == "brass_fitting":
        alb[:] = np.clip(np.array((0.76, 0.60, 0.26)) * (0.94 + 0.08 * f_hi)[..., None], 0.0, 1.0)
        orm[:] = (1.0, 0.26, 0.90)
        h = 0.08 * f_hi
    elif key == "hopper_grime":
        scrape = _noise_periodic(n, n, 32.0, 4.0, 307)
        alb[:] = np.clip(np.array((0.15, 0.17, 0.16)) * (0.82 + 0.30 * scrape + 0.15 * f_lo)[..., None], 0.0, 1.0)
        orm[:] = (1.0, 0.66, 0.48)
        h = 0.35 * scrape + 0.15 * f_hi
    elif key == "mirror_glass":
        alb[:] = (0.88, 0.92, 0.96)
        orm[:] = (1.0, 0.03, 0.99)
        h = np.zeros((n, n), dtype=np.float64)
    elif key == "headlight_lens":
        flute = 0.5 + 0.5 * np.sin(xx * 2.0 * PI / 16.0)
        alb[:] = np.clip(np.array((0.94, 0.97, 1.00)) * (0.90 + 0.10 * flute)[..., None], 0.0, 1.0)
        orm[:] = (1.0, 0.08, 0.12)
        emi[:] = np.array((0.95, 0.97, 1.00)) * 0.45
        h = 0.35 * flute
    elif key == "amber_lens":
        flute = 0.5 + 0.5 * np.sin(xx * 2.0 * PI / 14.0)
        alb[:] = np.clip(np.array(AMBER_STROBE) * (0.88 + 0.14 * flute)[..., None], 0.0, 1.0)
        orm[:] = (1.0, 0.12, 0.05)
        emi[:] = np.array(AMBER_STROBE) * 0.65
        h = 0.35 * flute
    elif key == "red_lens":
        flute = 0.5 + 0.5 * np.sin(xx * 2.0 * PI / 14.0)
        alb[:] = np.clip(np.array((0.86, 0.09, 0.08)) * (0.88 + 0.14 * flute)[..., None], 0.0, 1.0)
        orm[:] = (1.0, 0.12, 0.05)
        emi[:] = np.array((0.95, 0.10, 0.08)) * 0.55
        h = 0.35 * flute
    elif key == "white_led":
        alb[:] = (0.95, 0.97, 1.00)
        orm[:] = (1.0, 0.10, 0.05)
        emi[:] = (0.45, 0.48, 0.52)
        h = 0.15 * np.sin(xx * 0.4) * np.sin(yy * 0.4)
    elif key == "strobe_amber":
        flute = 0.5 + 0.5 * np.sin(xx * 2.0 * PI / 12.0)
        alb[:] = np.clip(np.array(AMBER_HOT) * (0.92 + 0.08 * flute)[..., None], 0.0, 1.0)
        orm[:] = (1.0, 0.10, 0.05)
        emi[:] = np.array(AMBER_HOT) * 1.0
        h = 0.40 * flute
    elif key == "joystick_red":
        alb[:] = (0.84, 0.14, 0.10)
        orm[:] = (1.0, 0.34, 0.0)
        h = 0.06 * f_hi
    elif key == "warning_stripe":
        idx = (np.floor((xx + yy) / 28.0).astype(int) % 2) == 0
        alb[:] = np.where(idx[..., None], np.array(SAFETY_YELLOW), np.array(CHARCOAL))
        orm[:] = (1.0, 0.36, 0.0)
        h = 0.08 * f_hi
    elif key == "rust_wear":
        alb[:] = np.clip(np.array((0.30, 0.24, 0.20)) * (0.85 + 0.25 * f_lo)[..., None], 0.0, 1.0)
        orm[:] = (1.0, 0.58, 0.52)
        h = 0.28 * f_hi

    nrm = _height_to_normal(h, strength=2.2, periodic=True)
    return alb, nrm, orm, emi


def _build_glazing_rgba():
    """512x512 RGBA tinted cab glazing: Alpha ~0.35 revealing full 3D dual-drive interior."""
    n = 512
    yy, xx = _grid(n, n)
    u, v = xx / n, 1.0 - yy / n
    # Subtle sky reflection sheen bands
    d = u * 0.82 - v * 0.52
    sheen = (_smooth(-0.04, 0.06, d) * _smooth(0.24, 0.15, d)
             + 0.40 * _smooth(0.30, 0.34, d) * _smooth(0.41, 0.37, d)) * (0.35 + 0.65 * v)
    # Dark ceramic frit perimeter border
    edge = _smooth(0.032, 0.012, np.minimum(np.minimum(u, 1.0 - u), np.minimum(v, 1.0 - v)))
    rgba = np.ones((n, n, 4), dtype=np.float64) * np.array((0.12, 0.20, 0.22, 0.34))
    rgba[..., :3] += (np.array((0.86, 0.93, 0.98)) - rgba[..., :3]) * (sheen * 0.72)[..., None]
    rgba[..., 3] += 0.06 * sheen
    rgba[..., :3] *= (1.0 - 0.88 * edge)[..., None]
    rgba[..., 3] = np.maximum(rgba[..., 3], 0.84 * edge)
    return np.clip(rgba, 0.0, 1.0)


def packed_image_rgb(name, rgb, is_data=False):
    """Blender 5.3 save -> reload -> pack so ZERO textures embed black."""
    path = TMP / f"{name}.png"
    h, w, _ = rgb.shape
    gen = bpy.data.images.new(name + "_gen", w, h, alpha=False)
    px = np.ones((h, w, 4), dtype=np.float32)
    px[..., :3] = np.flipud(np.clip(rgb, 0.0, 1.0))
    gen.pixels.foreach_set(px.ravel())
    gen.update()
    gen.filepath_raw = str(path)
    gen.file_format = "PNG"
    gen.save()
    bpy.data.images.remove(gen)

    img = bpy.data.images.load(str(path))
    img.name = name
    if is_data:
        img.colorspace_settings.name = "Non-Color"
    img.pack()
    return img


def packed_image_rgba(name, rgba):
    """Blender 5.3 RGBA save -> reload -> pack."""
    path = TMP / f"{name}.png"
    h, w, _ = rgba.shape
    gen = bpy.data.images.new(name + "_gen", w, h, alpha=True)
    gen.alpha_mode = "CHANNEL_PACKED"
    gen.pixels.foreach_set(np.flipud(np.clip(rgba, 0.0, 1.0)).astype(np.float32).ravel())
    gen.update()
    gen.filepath_raw = str(path)
    gen.file_format = "PNG"
    gen.save()
    bpy.data.images.remove(gen)

    img = bpy.data.images.load(str(path))
    img.name = name
    img.alpha_mode = "CHANNEL_PACKED"
    img.pack()
    return img


def build_pbr_materials():
    """Builds 2048x2048 Albedo, Normal, ORM, Emission atlases + 512x512 RGBA glazing material."""
    alb = np.ones((ATLAS, ATLAS, 3), dtype=np.float64) * np.array(WHITE_BODY)
    nrm = np.ones((ATLAS, ATLAS, 3), dtype=np.float64) * np.array((0.5, 0.5, 1.0))
    orm = np.ones((ATLAS, ATLAS, 3), dtype=np.float64) * np.array((1.0, 0.45, 0.0))
    emi = np.zeros((ATLAS, ATLAS, 3), dtype=np.float64)

    painters = {
        "compactor_side": _paint_compactor_side,
        "rear_chevron":   _paint_rear_chevron,
        "cab_door":       _paint_cab_door,
        "plate_or":       _paint_oregon_plate,
        "dash_cluster":   _paint_dash_cluster,
        "dot_tape":       _paint_dot_tape,
        "backup_screen":  _paint_backup_screen,
        "cab_badge":      _paint_cab_badge,
        "tail_lights":    _paint_tail_lights,
    }
    for key, (x0, y0, w, h) in DECALS.items():
        painters[key](
            alb[y0:y0 + h, x0:x0 + w],
            nrm[y0:y0 + h, x0:x0 + w],
            orm[y0:y0 + h, x0:x0 + w],
            emi[y0:y0 + h, x0:x0 + w],
            w, h,
        )

    for key, (col, row, _scale) in TILES.items():
        x0 = col * TILE_SZ
        y0 = 1024 + row * TILE_SZ
        ta, tn, to, te = _make_tile(key)
        alb[y0:y0 + TILE_SZ, x0:x0 + TILE_SZ] = ta
        nrm[y0:y0 + TILE_SZ, x0:x0 + TILE_SZ] = tn
        orm[y0:y0 + TILE_SZ, x0:x0 + TILE_SZ] = to
        emi[y0:y0 + TILE_SZ, x0:x0 + TILE_SZ] = te

    img_alb = packed_image_rgb("v16_garbage_albedo", alb, is_data=False)
    img_nrm = packed_image_rgb("v16_garbage_normal", nrm, is_data=True)
    img_orm = packed_image_rgb("v16_garbage_orm", orm, is_data=True)
    img_emi = packed_image_rgb("v16_garbage_emission", emi, is_data=False)
    img_glz = packed_image_rgba("v16_garbage_glazing", _build_glazing_rgba())

    # Shared glTF occlusion node group
    occ_grp = bpy.data.node_groups.new("glTF Material Output", "ShaderNodeTree")
    occ_grp.interface.new_socket("Occlusion", in_out="INPUT", socket_type="NodeSocketFloat")

    def make_atlas_mat(mat_name, emit_strength):
        m = bpy.data.materials.new(mat_name)
        m.use_nodes = True
        m.use_backface_culling = False
        nt = m.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

        t_alb = nt.nodes.new("ShaderNodeTexImage")
        t_alb.image = img_alb
        nt.links.new(t_alb.outputs["Color"], bsdf.inputs["Base Color"])

        t_orm = nt.nodes.new("ShaderNodeTexImage")
        t_orm.image = img_orm
        sep = nt.nodes.new("ShaderNodeSeparateColor")
        nt.links.new(t_orm.outputs["Color"], sep.inputs["Color"])
        nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
        nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])

        g_occ = nt.nodes.new("ShaderNodeGroup")
        g_occ.node_tree = occ_grp
        nt.links.new(sep.outputs["Red"], g_occ.inputs["Occlusion"])

        t_nrm = nt.nodes.new("ShaderNodeTexImage")
        t_nrm.image = img_nrm
        nmap = nt.nodes.new("ShaderNodeNormalMap")
        nmap.inputs["Strength"].default_value = 0.85
        nt.links.new(t_nrm.outputs["Color"], nmap.inputs["Color"])
        nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])

        t_emi = nt.nodes.new("ShaderNodeTexImage")
        t_emi.image = img_emi
        nt.links.new(t_emi.outputs["Color"], bsdf.inputs["Emission Color"])
        bsdf.inputs["Emission Strength"].default_value = emit_strength
        return m

    mat_atlas = make_atlas_mat("GarbageAtlasMat", emit_strength=2.2)
    mat_strobe = make_atlas_mat("GarbageStrobeAmber", emit_strength=4.2)

    # Translucent glazing revealing the full 3D dual-drive interior (Alpha ~0.35, Roughness 0.06)
    mat_glaze = bpy.data.materials.new("GarbageCabGlazing")
    mat_glaze.use_nodes = True
    mat_glaze.surface_render_method = "BLENDED"
    mat_glaze.use_backface_culling = False
    nt = mat_glaze.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    t_glz = nt.nodes.new("ShaderNodeTexImage")
    t_glz.image = img_glz
    nt.links.new(t_glz.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(t_glz.outputs["Alpha"], bsdf.inputs["Alpha"])
    bsdf.inputs["Roughness"].default_value = 0.06
    bsdf.inputs["Metallic"].default_value = 0.08
    if "IOR" in bsdf.inputs:
        bsdf.inputs["IOR"].default_value = 1.50

    return {
        "GarbageAtlasMat": mat_atlas,
        "GarbageStrobeAmber": mat_strobe,
        "GarbageCabGlazing": mat_glaze,
    }


# ================================================================================================
# 2. SCULPTING MESH BUILDER (Godot Space -> Blender BMesh)
# ================================================================================================

def rot(ax, deg):
    return Matrix.Rotation(math.radians(deg), 4, ax)


class Mesh:
    def __init__(self, name, pivot=(0.0, 0.0, 0.0), default_mat="GarbageAtlasMat"):
        self.name = name
        self.pivot = Vector(pivot)
        self.default_mat = default_mat
        self.v = []
        self.f = []
        self.uv = []
        self.m = []
        self.mats = []
        self.xf = Matrix.Identity(4)

    def _mi(self, mat):
        if mat not in self.mats:
            self.mats.append(mat)
        return self.mats.index(mat)

    def face(self, pts, uvs, mat=None, facing=None):
        mat = mat or self.default_mat
        p = [self.xf @ Vector(q) for q in pts]
        if len(p) < 3:
            return
        # Guard against degenerate faces
        n = Vector((0.0, 0.0, 0.0))
        for k in range(1, len(p) - 1):
            n += (p[k] - p[0]).cross(p[k + 1] - p[0])
        if n.length < 1e-10:
            return
        uv_list = list(uvs)
        if facing is not None:
            f_vec = self.xf.to_3x3() @ Vector(facing)
            if n.dot(f_vec) < 0.0:
                p = p[::-1]
                uv_list = uv_list[::-1]
        i0 = len(self.v)
        self.v.extend(p)
        self.f.append(list(range(i0, i0 + len(p))))
        self.uv.append(uv_list)
        self.m.append(self._mi(mat))

    def sw(self, pts, key, facing=None, mat=None):
        """Maps a polygon onto a 256x256 seamless PBR tile cell in the lower half of the 2048 atlas."""
        col, row, scale_m = TILES[key]
        x0 = col * TILE_SZ + TILE_GUTTER
        y0 = 1024 + row * TILE_SZ + TILE_GUTTER
        span = TILE_SZ - 2 * TILE_GUTTER
        p = [Vector(q) for q in pts]
        n = Vector((0.0, 0.0, 0.0))
        for i in range(len(p)):
            n += p[i].cross(p[(i + 1) % len(p)])
        ax = max(range(3), key=lambda k: abs(n[k]))
        iu, iv = ((2, 1), (0, 2), (0, 1))[ax]
        q = np.array([(a[iu], a[iv]) for a in p], dtype=np.float64)
        q = (q - q.min(0)) / max(scale_m, 1e-4)
        mx = np.maximum(1.0, q.max(0))
        q = q / mx
        uvs = [((x0 + u * span) / ATLAS, 1.0 - (y0 + (1.0 - v) * span) / ATLAS) for u, v in q]
        self.face(pts, uvs, mat=mat, facing=facing)

    def decal(self, pts, key, facing=None, u0=0.0, u1=1.0, v0=0.0, v1=1.0, mat=None):
        """Maps a quad (BL, BR, TR, TL) to a sub-rect (u0..u1, v0..v1) of a named decal panel."""
        x, y, w, h = DECALS[key]
        pad = 2.0
        xa = (x + pad + u0 * (w - 2.0 * pad)) / ATLAS
        xb = (x + pad + u1 * (w - 2.0 * pad)) / ATLAS
        # v=0 is bottom of decal (y+h), v=1 is top of decal (y)
        va = 1.0 - (y + h - pad - v0 * (h - 2.0 * pad)) / ATLAS
        vb = 1.0 - (y + h - pad - v1 * (h - 2.0 * pad)) / ATLAS
        self.face(pts, [(xa, va), (xb, va), (xb, vb), (xa, vb)], mat=mat, facing=facing)

    def glazing(self, pts, facing=None, u=(0.0, 1.0), v=(0.0, 1.0)):
        uvs = [(u[0], v[0]), (u[1], v[0]), (u[1], v[1]), (u[0], v[1])][:len(pts)]
        self.face(pts, uvs, mat="GarbageCabGlazing", facing=facing)

    def box(self, lo, hi, key, skip="", keys=None, bevel=0.0, mat=None):
        keys = keys or {}
        lo, hi = Vector(lo), Vector(hi)
        if bevel > 0.0:
            self._bevel_box(lo, hi, key, bevel, mat=mat)
            return
        for ax in range(3):
            for s in (-1, 1):
                nm = "-+"[s > 0] + "xyz"[ax]
                if nm in skip:
                    continue
                a, b = [i for i in range(3) if i != ax]
                pts = []
                for u, v in ((0, 0), (1, 0), (1, 1), (0, 1)):
                    p = [0.0, 0.0, 0.0]
                    p[ax] = (lo, hi)[s > 0][ax]
                    p[a], p[b] = (lo, hi)[u][a], (lo, hi)[v][b]
                    pts.append(p)
                f = [0.0, 0.0, 0.0]
                f[ax] = float(s)
                self.sw(pts, keys.get(nm, key), facing=f, mat=mat)

    def _bevel_box(self, lo, hi, key, q, mat=None):
        c, h = (lo + hi) * 0.5, (hi - lo) * 0.5
        q = min(q, h.x * 0.45, h.y * 0.45, h.z * 0.45)
        tmp = bmesh.new()
        for sx in (-1, 1):
            for sy in (-1, 1):
                for sz in (-1, 1):
                    for k in ((q, q, 0.0), (q, 0.0, q), (0.0, q, q)):
                        tmp.verts.new((c.x + sx * (h.x - k[0]),
                                       c.y + sy * (h.y - k[1]),
                                       c.z + sz * (h.z - k[2])))
        bmesh.ops.convex_hull(tmp, input=tmp.verts[:])
        bmesh.ops.dissolve_limit(tmp, angle_limit=0.01, verts=tmp.verts[:], edges=tmp.edges[:])
        bmesh.ops.recalc_face_normals(tmp, faces=tmp.faces[:])
        for f in tmp.faces:
            self.sw([tuple(v.co) for v in f.verts], key, facing=tuple(f.normal), mat=mat)
        tmp.free()

    def tube(self, pts, r, key, segs=6, caps=True, closed=False, r_list=None, mat=None):
        p = [Vector(q) for q in pts]
        n = len(p)
        if n < 2:
            return
        rings = []
        up = None
        for i in range(n):
            a = p[(i - 1) % n] if (closed or i > 0) else p[i]
            b = p[(i + 1) % n] if (closed or i < n - 1) else p[i]
            d = (b - a)
            if d.length < 1e-8:
                d = Vector((0.0, 1.0, 0.0))
            else:
                d.normalize()
            if up is None:
                up = d.orthogonal().normalized()
            else:
                up = up - d * up.dot(d)
                up = d.orthogonal().normalized() if up.length < 1e-6 else up.normalized()
            w = d.cross(up)
            k = 1.0
            if 0 < i < n - 1 or closed:
                ang = (p[i] - a).angle(b - p[i], 0.0)
                k = 1.0 / max(0.65, math.cos(ang * 0.5))
            ri = (r_list[i] if r_list is not None else r) * k
            rings.append([p[i] + (up * math.cos(t) + w * math.sin(t)) * ri
                          for t in (2.0 * PI * j / segs for j in range(segs))])
        count = n if closed else n - 1
        for i in range(count):
            A, B = rings[i], rings[(i + 1) % n]
            mid = (p[i] + p[(i + 1) % n]) * 0.5
            for j in range(segs):
                jn = (j + 1) % segs
                q = [A[j], A[jn], B[jn], B[j]]
                self.sw(q, key, facing=sum(q, Vector()) * 0.25 - mid, mat=mat)
        if caps and not closed:
            self.sw(rings[0], key, facing=p[0] - p[1], mat=mat)
            self.sw(rings[-1], key, facing=p[-1] - p[-2], mat=mat)

    def cyl(self, p0, p1, r0, r1=None, key="dark_steel", segs=10, caps=True, mat=None):
        if r1 is None:
            r1 = r0
        p0, p1 = Vector(p0), Vector(p1)
        d = (p1 - p0)
        if d.length < 1e-7:
            return
        d.normalize()
        up = d.orthogonal().normalized()
        side = d.cross(up)
        ring0 = [p0 + (up * math.cos(t) + side * math.sin(t)) * r0
                 for t in (2.0 * PI * k / segs for k in range(segs))]
        ring1 = [p1 + (up * math.cos(t) + side * math.sin(t)) * r1
                 for t in (2.0 * PI * k / segs for k in range(segs))]
        mid = (p0 + p1) * 0.5
        for k in range(segs):
            kn = (k + 1) % segs
            if r0 < 1e-6:
                q = [p0, ring1[kn], ring1[k]]
            elif r1 < 1e-6:
                q = [ring0[k], ring0[kn], p1]
            else:
                q = [ring0[k], ring0[kn], ring1[kn], ring1[k]]
            self.sw(q, key, facing=sum(q, Vector()) / len(q) - mid, mat=mat)
        if caps:
            if r0 > 1e-6:
                self.sw(ring0, key, facing=-d, mat=mat)
            if r1 > 1e-6:
                self.sw(ring1, key, facing=d, mat=mat)

    def extrude_x(self, prof_zy, x_slices, key_fn, mat=None):
        """Extrudes a closed 2D [(z, y)] profile along X with optional inset bevels [(x, inset)]."""
        n = len(prof_zy)
        rings = []
        for x, ins in x_slices:
            ring = []
            for i in range(n):
                a = np.array(prof_zy[i - 1], dtype=np.float64)
                b = np.array(prof_zy[(i + 1) % n], dtype=np.float64)
                t = b - a
                nr = np.array((t[1], -t[0])) / max(float(np.hypot(*t)), 1e-9)
                pt = np.array(prof_zy[i], dtype=np.float64) - nr * ins
                ring.append((x, float(pt[1]), float(pt[0])))
            rings.append(ring)
        area = sum(prof_zy[i - 1][0] * prof_zy[i][1] - prof_zy[i][0] * prof_zy[i - 1][1] for i in range(n))
        sgn = 1.0 if area > 0.0 else -1.0
        for A, B in zip(rings, rings[1:]):
            for i in range(n):
                k = (i + 1) % n
                t = np.array(prof_zy[k]) - np.array(prof_zy[i])
                self.sw([A[i], A[k], B[k], B[i]], key_fn(i), facing=(0.0, -t[0] * sgn, t[1] * sgn), mat=mat)
        self.sw(rings[0], key_fn(-1), facing=(-1.0, 0.0, 0.0), mat=mat)
        self.sw(rings[-1], key_fn(-1), facing=(1.0, 0.0, 0.0), mat=mat)

    def lathe_x(self, prof_xr, segs, key_fn, side=1, phase=-PI * 0.5, mat=None):
        """Revolves [(x, r)] profile around X axis; outward normal points right of profile travel."""
        for i in range(len(prof_xr) - 1):
            (x0, r0), (x1, r1) = prof_xr[i], prof_xr[i + 1]
            for j in range(segs):
                a = phase + 2.0 * PI * j / segs
                b = phase + 2.0 * PI * (j + 1) / segs
                q = [
                    (x0 * side, r0 * math.sin(a), r0 * math.cos(a)),
                    (x0 * side, r0 * math.sin(b), r0 * math.cos(b)),
                    (x1 * side, r1 * math.sin(b), r1 * math.cos(b)),
                    (x1 * side, r1 * math.sin(a), r1 * math.cos(a)),
                ]
                if r0 < 1e-6:
                    q = [q[0], q[2], q[3]]
                elif r1 < 1e-6:
                    q = [q[0], q[1], q[2]]
                m = 0.5 * (a + b)
                dx, dr = x1 - x0, r1 - r0
                self.sw(q, key_fn(i), facing=(-dr * side, dx * math.sin(m), dx * math.cos(m)), mat=mat)

    def tris(self):
        return sum(len(f) - 2 for f in self.f)

    def finish(self, mats, root):
        bm = bmesh.new()
        uvl = bm.loops.layers.uv.new("UVMap")
        vs = [bm.verts.new(G2B @ (v - self.pivot)) for v in self.v]
        for idx, uvs, mi in zip(self.f, self.uv, self.m):
            try:
                f = bm.faces.new([vs[i] for i in idx])
            except ValueError:
                continue
            f.material_index = mi
            f.smooth = True
            for lp, uv in zip(f.loops, uvs):
                lp[uvl].uv = uv
        bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=2e-5)
        bmesh.ops.dissolve_degenerate(bm, edges=bm.edges[:], dist=1e-5)
        bmesh.ops.triangulate(bm, faces=bm.faces[:])
        bm.normal_update()
        for e in bm.edges:
            e.smooth = (len(e.link_faces) == 2 and e.calc_face_angle(0.0) < math.radians(38.0))
        me = bpy.data.meshes.new(self.name)
        bm.to_mesh(me)
        bm.free()
        for m_name in self.mats:
            me.materials.append(mats[m_name])
        ob = bpy.data.objects.new(self.name, me)
        ob.location = G2B @ self.pivot
        ob.parent = root
        bpy.context.scene.collection.objects.link(ob)
        return ob


# ================================================================================================
# 3. SCULPTED LOW-ENTRY CAB-OVER (PETERBILT 520 / AUTOCAR ACX) + 3D DUAL-DRIVE INTERIOR
# ================================================================================================

def _cab_front_z(x, y):
    """Curved Peterbilt 520 / Autocar ACX nose profile: flat-nose rounded corners + raked windshield."""
    ax = min(abs(x) / CAB_HW, 1.0)
    corner = 0.16 * (ax ** 3.4)
    rake = max(0.0, y - 1.32) * 0.22 * (1.0 - 0.55 * (ax ** 3.0))
    return CAB_F_Z + corner + rake


def _cab_roof_y(x, z):
    """Gently crowned aerodynamic cab-over roof surface."""
    ax = min(abs(x) / CAB_HW, 1.0)
    crown = 0.11 * (1.0 - ax ** 2.4)
    front_drop = 0.04 * max(0.0, (-3.65 - z) / 0.45)
    return 2.55 + crown - front_drop


def emit_cab_exterior(b):
    """Sculpted low-entry cab-over exterior, grille, quad headlights, bumper, doors, mirrors, A/C pod."""
    xs = [-CAB_HW, -1.10, -0.94, -0.68, -0.34, 0.0, 0.34, 0.68, 0.94, 1.10, CAB_HW]

    # --- 1. Curved Front Nose Fascia & Split Panoramic Windshield ---
    def front_band(y0, y1, key, sub_xs=xs, is_glaze=False):
        for x0, x1 in zip(sub_xs, sub_xs[1:]):
            q = [
                (x0, y0, _cab_front_z(x0, y0)),
                (x1, y0, _cab_front_z(x1, y0)),
                (x1, y1, _cab_front_z(x1, y1)),
                (x0, y1, _cab_front_z(x0, y1)),
            ]
            if is_glaze:
                u0 = (x0 - sub_xs[0]) / max(sub_xs[-1] - sub_xs[0], 1e-4)
                u1 = (x1 - sub_xs[0]) / max(sub_xs[-1] - sub_xs[0], 1e-4)
                b.glazing(q, facing=(0, 0, -1), u=(u0, u1))
            else:
                b.sw(q, key, facing=(0, 0, -1))

    # Lower green apron + lime accent strip + white cowl
    front_band(0.68, 0.84, "paint_green")
    front_band(0.84, 0.90, "paint_lime")
    front_band(0.90, 1.32, "paint_white")

    # Split curved panoramic windshield (left & right panes separated by center mullion)
    front_band(1.32, 2.44, "", sub_xs=[-1.08, -0.94, -0.68, -0.34, -0.028], is_glaze=True)
    front_band(1.32, 2.44, "", sub_xs=[0.028, 0.34, 0.68, 0.94, 1.08], is_glaze=True)
    # Center windshield mullion & sculpted A-pillars
    front_band(1.32, 2.44, "chassis_black", sub_xs=[-0.028, 0.028])
    front_band(1.32, 2.44, "paint_white", sub_xs=[-CAB_HW, -1.08])
    front_band(1.32, 2.44, "paint_white", sub_xs=[1.08, CAB_HW])
    # Upper windshield header brow
    front_band(2.44, 2.58, "paint_white")

    # Sculpted overhanging sun visor brow + 5 amber ICC roof clearance markers
    visor_xs = [-1.14, -0.92, -0.50, 0.0, 0.50, 0.92, 1.14]
    for x0, x1 in zip(visor_xs, visor_xs[1:]):
        z0a, z1a = _cab_front_z(x0, 2.52), _cab_front_z(x1, 2.52)
        z0b, z1b = z0a - 0.14, z1a - 0.14
        y0t, y1t = _cab_roof_y(x0, z0a), _cab_roof_y(x1, z1a)
        b.sw([(x0, 2.45, z0b), (x1, 2.45, z1b), (x1, y1t, z1a), (x0, y0t, z0a)],
             "paint_green", facing=(0, 0.3, -1))
        b.sw([(x0, 2.45, z0b), (x1, 2.45, z1b), (x1, 2.47, z1a), (x0, 2.47, z0a)],
             "chassis_black", facing=(0, -1, 0))
    for mx in (-0.82, -0.26, 0.0, 0.26, 0.82):
        mz = _cab_front_z(mx, 2.53) - 0.09
        b.box((mx - 0.042, 2.51, mz - 0.025), (mx + 0.042, 2.55, mz + 0.025), "amber_lens")

    # Twin articulated windshield wipers resting at bottom sill
    for s in (-1, 1):
        wx0 = s * 0.12
        wz0 = _cab_front_z(wx0, 1.32) - 0.015
        wx1 = s * 0.68
        wz1 = _cab_front_z(wx1, 1.48) - 0.018
        b.tube([(wx0, 1.31, wz0), (wx1, 1.46, wz1)], 0.010, "chassis_black", segs=5)
        b.tube([(wx1 - s * 0.26, 1.44, wz1 - 0.008), (wx1 + s * 0.24, 1.48, wz1 - 0.008)],
               0.008, "tire_rubber", segs=4)

    # --- 2. Recessed Horizontal Mesh Radiator Grille & Chrome Louver Bars ---
    gz = CAB_F_Z - 0.015
    # Outer stainless grille surround bezel
    b.box((-0.64, 0.78, gz - 0.020), (0.64, 0.82, gz + 0.03), "chrome")
    b.box((-0.64, 1.21, gz - 0.020), (0.64, 1.25, gz + 0.03), "chrome")
    b.box((-0.64, 0.78, gz - 0.020), (-0.60, 1.25, gz + 0.03), "chrome")
    b.box((0.60, 0.78, gz - 0.020), (0.64, 1.25, gz + 0.03), "chrome")
    # Dark recessed mesh grille core
    b.sw([(-0.60, 0.82, gz + 0.005), (0.60, 0.82, gz + 0.005),
          (0.60, 1.21, gz + 0.005), (-0.60, 1.21, gz + 0.005)], "grille_mesh", facing=(0, 0, -1))
    # 5 horizontal sculpted chrome louver bars
    for k in range(5):
        gy = 0.87 + k * 0.072
        b.box((-0.59, gy - 0.012, gz - 0.018), (0.59, gy + 0.012, gz + 0.008), "chrome")
    # Front Arrow Sanitary emblem plaque centered above grille (front facing: +X -> -X reads L->R!)
    bz = CAB_F_Z - 0.012
    b.decal([(0.16, 1.23, bz), (-0.16, 1.23, bz), (-0.16, 1.31, bz), (0.16, 1.31, bz)],
            "cab_badge", facing=(0, 0, -1))

    # --- 3. Recessed Quad Headlights & Wraparound Amber Turn Signals ---
    for s in (-1, 1):
        xa, xb = sorted((s * 0.70, s * 1.12))
        hz = _cab_front_z(s * 0.92, 0.94)
        # Contoured dark headlight bezel housing
        b.box((xa, 0.79, hz - 0.032), (xb, 1.07, hz + 0.035), "chassis_black", bevel=0.016)
        # Twin recessed projector headlamp pods per side (quad headlights total!)
        for ox in (0.79, 0.96):
            cx = s * ox
            cz = _cab_front_z(cx, 0.93) - 0.025
            b.cyl((cx, 0.93, cz + 0.030), (cx, 0.93, cz - 0.010), 0.068, 0.064, "chrome", segs=10)
            b.cyl((cx, 0.93, cz - 0.008), (cx, 0.93, cz - 0.018), 0.056, 0.052, "headlight_lens", segs=10)
        # Outer amber wraparound corner turn signal
        tx = s * 1.08
        tz = _cab_front_z(tx, 0.93) - 0.012
        b.box((min(s * 1.04, s * 1.14), 0.84, tz - 0.02), (max(s * 1.04, s * 1.14), 1.03, tz + 0.06),
              "amber_lens", bevel=0.010)

    # --- 4. Heavy Galvanized Steel Front Bumper with Tow Pins & Oregon Plate ---
    # Swept multi-segment galvanized bumper reaching exact BUMP_F_Z (-4.45 m)
    bp_pts = [
        (-1.24, -4.08), (-1.20, -4.34), (-0.98, -4.45),
        (0.98, -4.45), (1.20, -4.34), (1.24, -4.08),
    ]
    for (x0, z0), (x1, z1) in zip(bp_pts, bp_pts[1:]):
        # Front face, top bevel, bottom bevel, back face
        b.sw([(x0, 0.42, z0), (x1, 0.42, z1), (x1, 0.69, z1), (x0, 0.69, z0)],
             "galv_steel", facing=(0, 0, -1))
        b.sw([(x0, 0.69, z0), (x1, 0.69, z1), (x1, 0.72, z1 + 0.14), (x0, 0.72, z0 + 0.14)],
             "galv_steel", facing=(0, 1, 0))
        b.sw([(x0, 0.42, z0), (x1, 0.42, z1), (x1, 0.39, z1 + 0.14), (x0, 0.39, z0 + 0.14)],
             "galv_steel", facing=(0, -1, 0))
    # Bumper end caps & center step grate
    for s in (-1, 1):
        b.sw([(s * 1.24, 0.42, -4.08), (s * 1.24, 0.69, -4.08),
              (s * 1.12, 0.69, -3.96), (s * 1.12, 0.42, -3.96)], "galv_steel", facing=(s, 0, 0))
    b.box((-0.30, 0.46, -4.44), (0.30, 0.56, -4.32), "diamond_plate")
    # Heavy cast tow pins & clevis pockets (left & right)
    for s in (-1, 1):
        tx = s * 0.52
        b.box((tx - 0.065, 0.48, -4.450), (tx + 0.065, 0.63, -4.35), "dark_steel")
        b.cyl((tx, 0.46, -4.425), (tx, 0.67, -4.425), 0.022, 0.022, "rust_wear", segs=8)
        b.cyl((tx, 0.67, -4.425), (tx, 0.69, -4.425), 0.032, 0.028, "chrome", segs=8)
    # Front Oregon commercial license plate (+X -> -X reads L->R!)
    b.decal([(0.16, 0.47, -4.454), (-0.16, 0.47, -4.454),
             (-0.16, 0.64, -4.454), (0.16, 0.64, -4.454)], "plate_or", facing=(0, 0, -1))
    # Front bumper fog / marker recesses
    for s in (-1, 1):
        b.box((min(s * 0.84, s * 1.00), 0.50, -4.452), (max(s * 0.84, s * 1.00), 0.60, -4.41),
              "white_led")

    # --- 5. Domed Cab Roof & Rear Cab Wall ---
    rzs = [-4.02, -3.55, -3.05, -2.58, CAB_R_Z]
    for z0, z1 in zip(rzs, rzs[1:]):
        for x0, x1 in zip(xs, xs[1:]):
            za0 = max(z0, _cab_front_z(x0, 2.55))
            za1 = max(z0, _cab_front_z(x1, 2.55))
            b.sw([(x0, _cab_roof_y(x0, za0), za0), (x1, _cab_roof_y(x1, za1), za1),
                  (x1, _cab_roof_y(x1, z1), z1), (x0, _cab_roof_y(x0, z1), z1)],
                 "paint_white", facing=(0, 1, 0))
    # Cab rear bulkhead exterior
    for x0, x1 in zip(xs, xs[1:]):
        b.sw([(x0, 0.68, CAB_R_Z), (x1, 0.68, CAB_R_Z),
              (x1, _cab_roof_y(x1, CAB_R_Z), CAB_R_Z), (x0, _cab_roof_y(x0, CAB_R_Z), CAB_R_Z)],
             "paint_white", facing=(0, 0, 1))
    # Rear cab observation window
    b.glazing([(-0.56, 1.56, CAB_R_Z + 0.006), (0.56, 1.56, CAB_R_Z + 0.006),
               (0.56, 2.18, CAB_R_Z + 0.006), (-0.56, 2.18, CAB_R_Z + 0.006)], facing=(0, 0, 1))

    # --- 6. Sculpted Cab Sides, Wheel Arches, Low-Entry Doors & Deep Curb-View Glass ---
    arch_r = 0.59
    arch_z0 = AXLE_F - arch_r   # -3.44
    arch_z1 = AXLE_F + arch_r   # -2.26
    for s in (-1, 1):
        x = s * CAB_HW
        # Front corner panel ahead of door (-4.12 .. -3.96)
        z_fr_lo = _cab_front_z(x, 0.68)
        z_fr_md = _cab_front_z(x, 1.32)
        z_fr_hi = _cab_front_z(x, 2.55)
        b.sw([(x, 0.68, z_fr_lo), (x, 0.68, -3.98), (x, 1.32, -3.98), (x, 1.32, z_fr_md)],
             "paint_white", facing=(s, 0, 0))
        b.sw([(x, 1.32, z_fr_md), (x, 1.32, -3.98), (x, 2.55, -3.98), (x, 2.55, z_fr_hi)],
             "paint_white", facing=(s, 0, 0))

        # Circular front wheel arch cutout & rubber fender flare (12 arc segments)
        segs_a = 12
        well_in = s * 0.78
        for k in range(segs_a):
            a0 = PI * k / segs_a
            a1 = PI * (k + 1) / segs_a
            z0 = AXLE_F - arch_r * math.cos(a0)
            z1 = AXLE_F - arch_r * math.cos(a1)
            y0 = max(0.56, WHEEL_R + arch_r * math.sin(a0))
            y1 = max(0.56, WHEEL_R + arch_r * math.sin(a1))
            # Outer cab panel above arch up to beltline y = 1.34
            b.sw([(x, y0, z0), (x, y1, z1), (x, 1.34, z1), (x, 1.34, z0)],
                 "paint_white", facing=(s, 0, 0))
            # Inner dark wheel well liner
            b.sw([(x, y0, z0), (x, y1, z1), (well_in, y1, z1), (well_in, y0, z0)],
                 "chassis_black", facing=(0, WHEEL_R - 0.5 * (y0 + y1), AXLE_F - 0.5 * (z0 + z1)))
            # Molded black rubber fender flare lip (+0.045 m proud)
            fr = arch_r + 0.055
            fy0 = max(0.56, WHEEL_R + fr * math.sin(a0))
            fy1 = max(0.56, WHEEL_R + fr * math.sin(a1))
            fz0 = AXLE_F - fr * math.cos(a0)
            fz1 = AXLE_F - fr * math.cos(a1)
            fx = s * (CAB_HW + 0.032)
            b.sw([(x, y0, z0), (x, y1, z1), (fx, fy1, fz1), (fx, fy0, fz0)],
                 "tire_rubber", facing=(s, 0.3, 0))
            b.sw([(fx, fy0, fz0), (fx, fy1, fz1), (x, fy1, fz1), (x, fy0, fz0)],
                 "tire_rubber", facing=(0, 1, 0))
        # Inner wheel well back wall
        b.sw([(well_in, 0.56, arch_z0), (well_in, 0.56, arch_z1),
              (well_in, 1.15, arch_z1), (well_in, 1.15, arch_z0)], "chassis_black", facing=(s, 0, 0))
        # Lower cab rear sill behind front wheel arch (-2.26 .. -2.18)
        b.sw([(x, 0.62, arch_z1), (x, 0.62, CAB_R_Z), (x, 1.34, CAB_R_Z), (x, 1.34, arch_z1)],
             "paint_white", facing=(s, 0, 0))

        # Low-entry step-in door sill & recessed 2-tier diamond-plate step well (-3.98 .. -3.44)
        b.box((min(s * 0.94, x), 0.38, -3.96), (max(s * 0.94, x), 0.43, -3.46), "diamond_plate")
        b.box((min(s * 0.92, s * 1.12), 0.54, -3.96), (max(s * 0.92, s * 1.12), 0.58, -3.46), "diamond_plate")
        # Step well vertical kick panel
        b.sw([(s * 0.94, 0.42, -3.96), (s * 0.94, 0.42, -3.46),
              (s * 0.94, 0.60, -3.46), (s * 0.94, 0.60, -3.96)], "chassis_black", facing=(s, 0, 0))

        # Door window sill height: curbside (+X) gets DEEP curb-view drop glass!
        if s > 0:
            # Right (curbside) low-entry door: deep curb-view window (y=0.98..2.40) + lower peep window (y=0.60..0.88)
            b.sw([(x, 0.56, -3.98), (x, 0.56, -3.44), (x, 0.60, -3.44), (x, 0.60, -3.98)],
                 "paint_green", facing=(s, 0, 0))
            b.sw([(x, 0.88, -3.98), (x, 0.88, -3.44), (x, 0.98, -3.44), (x, 0.98, -3.98)],
                 "paint_white", facing=(s, 0, 0))
            # Lower curb-view peep glass
            b.glazing([(x - 0.008, 0.60, -3.94), (x - 0.008, 0.60, -3.50),
                       (x - 0.008, 0.88, -3.50), (x - 0.008, 0.88, -3.94)], facing=(1, 0, 0))
            # Deep main curb-view glass (-3.96 .. -3.10, y=0.98..2.40)
            b.glazing([(x - 0.008, 0.98, -3.96), (x - 0.008, 0.98, -3.10),
                       (x - 0.008, 2.40, -3.10), (x - 0.008, 2.40, -3.96)], facing=(1, 0, 0))
            # Door livery decal cleanly behind curb-view drop panel (-3.10 .. -2.22, y=0.96..1.42)
            b.decal([(x + 0.005, 0.98, -2.22), (x + 0.005, 0.98, -3.08),
                     (x + 0.005, 1.42, -3.08), (x + 0.005, 1.42, -2.22)], "cab_door", facing=(1, 0, 0))
        else:
            # Left (driver) low-entry door: solid lower panel (y=0.56..1.34) with Arrow Sanitary livery
            b.sw([(x, 0.56, -3.98), (x, 0.56, -3.44), (x, 1.34, -3.44), (x, 1.34, -3.98)],
                 "paint_white", facing=(-1, 0, 0))
            b.decal([(x - 0.005, 0.66, -3.95), (x - 0.005, 0.66, -3.10),
                     (x - 0.005, 1.32, -3.10), (x - 0.005, 1.32, -3.95)], "cab_door", facing=(-1, 0, 0))
            b.glazing([(x + 0.008, 1.34, -3.96), (x + 0.008, 1.34, -3.10),
                       (x + 0.008, 2.40, -3.10), (x + 0.008, 2.40, -3.96)], facing=(-1, 0, 0))

        # B-pillar (-3.10 .. -2.96), rear quarter window (-2.96 .. -2.34), C-pillar (-2.34 .. -2.18)
        b.sw([(x, 1.34, -3.10), (x, 1.34, -2.96), (x, 2.42, -2.96), (x, 2.42, -3.10)],
             "paint_white", facing=(s, 0, 0))
        b.sw([(x, 1.34, -2.96), (x, 1.34, -2.34), (x, 1.48, -2.34), (x, 1.48, -2.96)],
             "paint_white", facing=(s, 0, 0))
        b.glazing([(x - s * 0.008, 1.48, -2.96), (x - s * 0.008, 1.48, -2.34),
                   (x - s * 0.008, 2.38, -2.34), (x - s * 0.008, 2.38, -2.96)], facing=(s, 0, 0))
        b.sw([(x, 1.34, -2.34), (x, 1.34, CAB_R_Z), (x, 2.42, CAB_R_Z), (x, 2.42, -2.34)],
             "paint_white", facing=(s, 0, 0))
        # Upper cab cantrail band above side windows (y=2.40..2.55)
        b.sw([(x, 2.40, -3.98), (x, 2.40, CAB_R_Z), (x, 2.55, CAB_R_Z), (x, 2.55, -3.98)],
             "paint_white", facing=(s, 0, 0))

        # Exterior chrome door handle + twin vertical chrome entry grab handles!
        hx = s * (CAB_HW + 0.025)
        b.box((min(x, hx), 1.05, -3.26), (max(x, hx), 1.14, -3.12), "chrome")
        for gz_h in (-4.02, -3.04):
            b.tube([(x, 1.04, gz_h), (s * (CAB_HW + 0.055), 1.08, gz_h),
                    (s * (CAB_HW + 0.055), 1.96, gz_h), (x, 2.00, gz_h)],
                   0.014, "chrome", segs=6)

        # Side amber marker / repeater lamp on front cab corner
        b.box((min(x, s * (CAB_HW + 0.018)), 0.72, -3.92),
              (max(x, s * (CAB_HW + 0.018)), 0.79, -3.80), "amber_lens")

    # --- 7. Heavy West Coast Mirrors (Both Sides) + Front Convex Blind-Spot Mirror ---
    for s in (-1, 1):
        # Multi-arm stainless West Coast mirror frame
        mx = s * 1.35
        mz = -3.88
        b.tube([(s * CAB_HW, 2.26, -3.94), (mx, 2.26, mz), (mx, 1.54, mz), (s * CAB_HW, 1.54, -3.94)],
               0.012, "chrome", segs=6)
        b.tube([(s * CAB_HW, 1.72, -3.72), (mx, 1.72, mz)], 0.010, "chrome", segs=5)
        b.tube([(s * CAB_HW, 2.22, -3.72), (mx, 2.22, mz)], 0.010, "chrome", segs=5)
        # Main tall rectangular West Coast mirror head + reflective chrome glass
        b.box((mx - 0.095, 1.74, mz - 0.032), (mx + 0.095, 2.22, mz + 0.022), "chrome", bevel=0.012)
        b.sw([(mx - 0.082, 1.76, mz + 0.025), (mx + 0.082, 1.76, mz + 0.025),
              (mx + 0.082, 2.20, mz + 0.025), (mx - 0.082, 2.20, mz + 0.025)],
             "mirror_glass", facing=(0, 0, 1))
        # Lower convex wide-angle spot mirror
        b.box((mx - 0.085, 1.49, mz - 0.028), (mx + 0.085, 1.69, mz + 0.020), "chassis_black", bevel=0.014)
        b.sw([(mx - 0.072, 1.51, mz + 0.023), (mx + 0.072, 1.51, mz + 0.023),
              (mx + 0.072, 1.67, mz + 0.023), (mx - 0.072, 1.67, mz + 0.023)],
             "mirror_glass", facing=(0, 0, 1))

    # Front right-corner convex blind-spot cross-view mirror (classic refuse truck safety feature!)
    b.tube([(1.16, 2.40, -3.96), (1.28, 2.46, -4.24), (1.06, 2.38, -4.34)], 0.011, "chrome", segs=6)
    b.tube([(1.18, 2.02, -4.06), (1.06, 2.34, -4.34)], 0.009, "chrome", segs=5)
    # Domed circular convex mirror head tilted down/back toward curbside front corner
    b.xf = Matrix.Translation((1.05, 2.36, -4.35)) @ rot("X", 28) @ rot("Y", -26)
    b.cyl((0, 0, -0.04), (0, 0, 0.02), 0.115, 0.132, "chassis_black", segs=12)
    b.cyl((0, 0, 0.02), (0, 0, 0.032), 0.122, 0.040, "mirror_glass", segs=12)
    b.xf = Matrix.Identity(4)

    # --- 8. Sculpted Roof Air-Conditioning Pod & Cab Lightbar Black Mounting Housing ---
    ac_prof = [(-3.18, 2.64), (-3.04, 2.86), (-2.86, 2.94), (-2.38, 2.94), (-2.28, 2.86), (-2.26, 2.64)]
    b.extrude_x(ac_prof, [(-0.62, 0.035), (-0.56, 0.0), (0.56, 0.0), (0.62, 0.035)],
                lambda i: "paint_white")
    # Side condenser vent grilles on roof A/C pod
    for s in (-1, 1):
        b.sw([(s * 0.625, 2.70, -2.92), (s * 0.625, 2.70, -2.38),
              (s * 0.625, 2.86, -2.38), (s * 0.625, 2.86, -2.92)], "grille_mesh", facing=(s, 0, 0))
    # Rear condenser fan louvers
    b.sw([(-0.46, 2.70, -2.256), (0.46, 2.70, -2.256),
          (0.46, 2.88, -2.256), (-0.46, 2.88, -2.256)], "grille_mesh", facing=(0, 0, 1))

    # Cab roof amber LED lightbar black aluminum base, feet & center cap (lenses go in Strobe_Amber!)
    for sx in (-0.52, 0.52):
        b.box((sx - 0.06, 2.63, -3.58), (sx + 0.06, 2.72, -3.40), "chassis_black")
    b.box((-0.68, 2.70, -3.60), (0.68, 2.74, -3.38), "chassis_black", bevel=0.010)
    b.box((-0.14, 2.74, -3.59), (0.14, 2.84, -3.39), "chassis_black", bevel=0.010)


def emit_cab_interior(b):
    """Full 3D dual-drive interior visible through translucent cab glazing (Alpha ~0.35)."""
    # Floor pan & raised central engine tunnel doghouse
    b.box((-1.12, 0.54, -3.96), (1.12, 0.58, -2.24), "chassis_black")
    b.box((-0.38, 0.58, -3.72), (0.38, 1.06, -2.26), "cab_dash", bevel=0.03)
    # Interior light-grey headliner & rear bulkhead lining (improves interior readability through glass!)
    b.box((-1.10, 2.48, -3.88), (1.10, 2.52, -2.24), "cab_liner")
    b.box((-1.10, 0.58, -2.26), (1.10, 2.48, -2.21), "cab_liner")
    # Twin interior sun visors hanging behind windshield header
    for s in (-1, 1):
        b.box((min(s * 0.14, s * 0.92), 2.34, -3.94), (max(s * 0.14, s * 0.92), 2.44, -3.90), "cab_dash")

    # Sculpted wraparound dual-drive dashboard + twin instrument binnacles
    dash_prof = [(-4.14, 0.96), (-4.14, 1.30), (-3.96, 1.32), (-3.72, 1.24), (-3.68, 1.08), (-3.76, 0.94)]
    b.extrude_x(dash_prof, [(-1.08, 0.02), (-1.04, 0.0), (1.04, 0.0), (1.08, 0.02)], lambda i: "cab_dash")
    # Raised left & right gauge cluster hoods + glowing instrument decals
    for s in (-1, 1):
        cx = s * 0.72
        b.box((cx - 0.24, 1.26, -4.02), (cx + 0.24, 1.40, -3.74), "cab_dash", bevel=0.018)
        b.decal([(cx - 0.20, 1.27, -3.735), (cx + 0.20, 1.27, -3.735),
                 (cx + 0.20, 1.38, -3.765), (cx - 0.20, 1.38, -3.765)],
                "dash_cluster", facing=(0, 0.2, 1))
    # Center PTO / compactor switch console & glowing backup/curbside camera LCD screen
    b.box((-0.24, 1.06, -3.68), (0.24, 1.24, -3.32), "cab_dash", bevel=0.015)
    for k, sw_key in enumerate(("joystick_red", "paint_yellow", "paint_lime", "amber_lens", "white_led")):
        b.box((-0.16 + k * 0.072, 1.24, -3.56), (-0.12 + k * 0.072, 1.265, -3.50), sw_key)
    # Angled LCD monitor on dash center
    b.xf = Matrix.Translation((0.0, 1.41, -3.76)) @ rot("X", -18)
    b.box((-0.14, -0.09, -0.02), (0.14, 0.09, 0.01), "chassis_black", bevel=0.008)
    b.decal([(-0.125, -0.072, 0.012), (0.125, -0.072, 0.012),
             (0.125, 0.072, 0.012), (-0.125, 0.072, 0.012)], "backup_screen", facing=(0, 0, 1))
    b.xf = Matrix.Identity(4)

    # Dual steering wheels & columns (left driver + right curbside operator!)
    for s in (-1, 1):
        sx = s * 0.72
        # Steering column shaft
        b.cyl((sx, 1.02, -3.82), (sx, 1.44, -3.52), 0.036, 0.032, "chassis_black", segs=8)
        # 18-inch 3-spoke sculpted steering wheel (12-seg torus rim)
        w_xf = Matrix.Translation((sx, 1.46, -3.50)) @ rot("X", 54)
        rim_pts = [w_xf @ Vector((0.21 * math.cos(2 * PI * k / 12), 0.0, 0.21 * math.sin(2 * PI * k / 12)))
                   for k in range(12)]
        b.tube(rim_pts, 0.018, "cab_dash", segs=6, closed=True)
        b.xf = w_xf
        b.cyl((0, -0.03, 0), (0, 0.025, 0), 0.055, 0.048, "cab_dash", segs=8)
        for ang_deg in (0, 120, 240):
            a = math.radians(ang_deg)
            b.cyl((0, 0, 0), (0.20 * math.cos(a), 0, 0.20 * math.sin(a)), 0.012, 0.010, "dark_steel", segs=5)
        b.xf = Matrix.Identity(4)
        # Dual brake & accelerator pedals
        b.box((sx - 0.12, 0.59, -3.82), (sx - 0.03, 0.64, -3.68), "tire_rubber")
        b.box((sx + 0.05, 0.59, -3.82), (sx + 0.13, 0.64, -3.68), "tire_rubber")

    # Right-side curbside operator bin-grabber JOYSTICK control pod!
    b.box((0.40, 1.06, -3.38), (0.58, 1.24, -3.02), "cab_dash", bevel=0.015)
    b.cyl((0.49, 1.24, -3.22), (0.49, 1.28, -3.22), 0.042, 0.026, "tire_rubber", segs=8)  # rubber boot
    b.tube([(0.49, 1.27, -3.22), (0.49, 1.38, -3.25), (0.49, 1.44, -3.28)],
           0.018, "cab_dash", segs=7)  # ergonomic pistol-grip joystick
    b.cyl((0.49, 1.44, -3.28), (0.49, 1.465, -3.29), 0.016, 0.014, "joystick_red", segs=6)  # red thumb switch
    b.cyl((0.46, 1.42, -3.27), (0.45, 1.43, -3.28), 0.011, 0.010, "paint_yellow", segs=6)   # grab toggle

    # Dual high-back air-ride seats (left driver + right curbside operator)
    for s in (-1, 1):
        sx = s * 0.72
        # Accordion air-ride suspension pedestal
        b.cyl((sx, 0.58, -2.86), (sx, 0.96, -2.86), 0.14, 0.12, "tire_rubber", segs=8)
        b.box((sx - 0.22, 0.96, -3.10), (sx + 0.22, 1.02, -2.64), "dark_steel")
        # Contoured seat cushion
        cush_prof = [(-3.16, 1.02), (-3.14, 1.15), (-2.64, 1.14), (-2.62, 1.02)]
        b.extrude_x(cush_prof, [(sx - 0.25, 0.02), (sx - 0.22, 0.0), (sx + 0.22, 0.0), (sx + 0.25, 0.02)],
                    lambda i: "seat_fabric")
        # Bolstered high-back backrest
        back_prof = [(-2.72, 1.12), (-2.64, 1.82), (-2.52, 1.82), (-2.58, 1.10)]
        b.extrude_x(back_prof, [(sx - 0.24, 0.02), (sx - 0.21, 0.0), (sx + 0.21, 0.0), (sx + 0.24, 0.02)],
                    lambda i: "seat_fabric")
        # Sculpted headrest
        b.box((sx - 0.14, 1.82, -2.64), (sx + 0.14, 2.02, -2.53), "seat_fabric", bevel=0.024)
        # Inboard armrest
        ax = sx - s * 0.27
        b.box((ax - 0.035, 1.24, -3.02), (ax + 0.035, 1.31, -2.64), "cab_dash", bevel=0.012)


# ================================================================================================
# 4. HEAVY CHASSIS, VERTICAL CHROME EXHAUST STACK + HEAT SHIELD & CYLINDRICAL HYDRAULIC OIL TANK
# ================================================================================================

def emit_chassis_and_behind_cab(b):
    """Heavy ladder frame rails, axles, diesel tank, exhaust stack + heat shield, hydraulic oil tank."""
    # Twin C-channel heavy steel ladder frame rails
    for s in (-1, 1):
        rx = s * 0.46
        b.box((rx - 0.055, 0.58, -4.18), (rx + 0.055, 0.88, 4.18), "chassis_black")
        # Lower & upper flange lips
        b.box((rx - 0.075, 0.58, -4.15), (rx + 0.075, 0.61, 4.15), "dark_steel")
        b.box((rx - 0.075, 0.85, -4.15), (rx + 0.075, 0.88, 4.15), "dark_steel")
    # Frame crossmembers
    for cz in (-3.65, -2.10, -0.85, 0.65, 1.90, 3.25, 4.12):
        b.box((-0.41, 0.64, cz - 0.06), (0.41, 0.84, cz + 0.06), "dark_steel")

    # Front steer axle I-beam & leaf spring packs
    b.box((-0.94, 0.46, AXLE_F - 0.06), (0.94, 0.58, AXLE_F + 0.06), "dark_steel")
    # Rear heavy drive axle housing + central differential pumpkin + driveshaft
    b.cyl((-0.78, WHEEL_R, AXLE_R), (0.78, WHEEL_R, AXLE_R), 0.095, 0.095, "dark_steel", segs=10)
    b.cyl((0.0, WHEEL_R, AXLE_R - 0.18), (0.0, WHEEL_R, AXLE_R + 0.18), 0.21, 0.20, "chassis_black", segs=10)
    b.cyl((0.0, 0.66, -1.75), (0.0, 0.54, AXLE_R - 0.16), 0.048, 0.048, "dark_steel", segs=8)
    for s in (-1, 1):
        # Heavy multi-leaf rear suspension spring packs
        b.box((s * 0.54 - 0.045, 0.52, AXLE_R - 0.65), (s * 0.54 + 0.045, 0.64, AXLE_R + 0.65), "dark_steel")
        # Twin under-body air brake reservoirs
        b.cyl((s * 0.26, 0.50, -0.35), (s * 0.26, 0.50, 0.45), 0.11, 0.11, "chassis_black", segs=10)

    # --- Vertical Chrome Exhaust Stack + Perforated Stainless Heat Shield (Left behind cab) ---
    ex_x, ex_z = -1.04, -1.90
    # Lower DPF / horizontal-to-vertical muffler canister
    b.cyl((ex_x + 0.36, 0.72, ex_z), (ex_x, 0.72, ex_z), 0.145, 0.145, "dark_steel", segs=12)
    b.cyl((ex_x, 0.72, ex_z), (ex_x, 1.18, ex_z), 0.13, 0.10, "brushed_alu", segs=12)
    # Tall chrome vertical exhaust pipe rising to exact height <= 3.45 m with curved turn-out miter tip!
    stack_pts = [
        (ex_x, 1.16, ex_z),
        (ex_x, 1.85, ex_z),
        (ex_x, 2.75, ex_z),
        (ex_x, 3.12, ex_z),
        (ex_x - 0.04, 3.25, ex_z + 0.04),
        (ex_x - 0.11, 3.34, ex_z + 0.09),
        (ex_x - 0.18, 3.385, ex_z + 0.13),
    ]
    b.tube(stack_pts, 0.072, "chrome", segs=12, caps=True)
    # Perforated stainless cylindrical heat shield wrapping middle of stack (y=1.32..2.86)
    b.cyl((ex_x, 1.32, ex_z), (ex_x, 2.86, ex_z), 0.112, 0.112, "perf_shield", segs=14, caps=True)
    # 3 heavy stainless mounting band clamps & standoff brackets to cab/body frame
    for cy in (1.36, 2.10, 2.82):
        b.cyl((ex_x, cy - 0.025, ex_z), (ex_x, cy + 0.025, ex_z), 0.120, 0.120, "chrome", segs=14)
        b.box((ex_x + 0.08, cy - 0.024, ex_z - 0.025), (-0.52, cy + 0.024, ex_z + 0.025), "dark_steel")

    # --- Cylindrical Hydraulic Oil Tank (Behind Cab, Right-Center) ---
    # Tall pressurized cylindrical reservoir visible behind the cab & above the grabber bay!
    ht_x, ht_z = 0.62, -1.86
    b.cyl((ht_x, 1.02, ht_z), (ht_x, 2.26, ht_z), 0.24, 0.24, "hydraulic_tank", segs=16, caps=False)
    # Domed top & bottom endcaps
    b.cyl((ht_x, 2.26, ht_z), (ht_x, 2.34, ht_z), 0.24, 0.14, "hydraulic_tank", segs=16, caps=True)
    b.cyl((ht_x, 0.94, ht_z), (ht_x, 1.02, ht_z), 0.14, 0.24, "hydraulic_tank", segs=16, caps=True)
    # Twin heavy painted/steel tank mounting strap bands + chassis cradle
    for sy in (1.28, 1.98):
        b.cyl((ht_x, sy - 0.032, ht_z), (ht_x, sy + 0.032, ht_z), 0.252, 0.252, "chrome", segs=16)
        b.box((ht_x - 0.24, sy - 0.03, ht_z + 0.16), (ht_x + 0.24, sy + 0.03, BODY_F_Z + 0.02), "dark_steel")
    # Top chrome filler breather cap + spin-on hydraulic return filter canister + sight glass
    b.cyl((ht_x - 0.07, 2.34, ht_z), (ht_x - 0.07, 2.44, ht_z), 0.048, 0.048, "chrome", segs=10)
    b.cyl((ht_x + 0.10, 2.32, ht_z - 0.02), (ht_x + 0.10, 2.54, ht_z - 0.02), 0.068, 0.068, "paint_yellow", segs=10)
    b.box((ht_x + 0.23, 1.48, ht_z - 0.035), (ht_x + 0.265, 1.88, ht_z + 0.035), "chrome")
    b.box((ht_x + 0.255, 1.52, ht_z - 0.018), (ht_x + 0.272, 1.84, ht_z + 0.018), "amber_lens")
    # Hydraulic supply hoses descending from tank to right-side grabber valve manifold
    b.tube([(ht_x + 0.18, 1.06, ht_z), (0.98, 0.96, -1.68), (1.12, 0.96, -1.35)],
           0.024, "hose_rubber", segs=6)
    b.tube([(ht_x + 0.10, 2.42, ht_z + 0.04), (0.98, 2.32, -1.60), (1.14, 1.45, -1.35)],
           0.020, "hose_rubber", segs=6)

    # --- Left Under-Body Brushed Aluminum Cylindrical Diesel Fuel Tank, Battery Box & Wheel Chocks ---
    # Cylindrical diesel tank (-X side, between front & rear wheels)
    ft_x, ft_y = -0.96, 0.70
    b.cyl((ft_x, ft_y, -1.48), (ft_x, ft_y, -0.22), 0.24, 0.24, "brushed_alu", segs=14, caps=True)
    for sz in (-1.24, -0.46):
        b.cyl((ft_x, ft_y, sz - 0.028), (ft_x, ft_y, sz + 0.028), 0.252, 0.252, "chassis_black", segs=14)
    b.cyl((ft_x - 0.10, ft_y + 0.22, -1.32), (ft_x - 0.10, ft_y + 0.28, -1.32), 0.048, 0.048, "chrome", segs=8)
    b.box((-1.21, 0.56, -1.30), (-1.14, 0.60, -0.40), "diamond_plate")  # tank side step
    # Battery & DEF box behind fuel tank
    b.box((-1.16, 0.52, -0.10), (-0.64, 0.88, 0.48), "chassis_black", bevel=0.015)
    b.box((-1.17, 0.56, -0.04), (-1.14, 0.84, 0.42), "diamond_plate")
    # Under-body wheel chock carrier rack + 2 safety-yellow rubber wheel chocks!
    b.box((-1.14, 0.52, 0.62), (-0.72, 0.82, 1.18), "dark_steel")
    for cz in (0.76, 1.02):
        chock = [(cz - 0.10, 0.54), (cz + 0.10, 0.54), (cz + 0.06, 0.72), (cz - 0.02, 0.72)]
        b.extrude_x(chock, [(-1.12, 0.0), (-0.86, 0.0)], lambda i: "paint_yellow")


# ================================================================================================
# 5. SCULPTED CURVED/RIBBED COMPACTION HOPPER BODY & CURVED REAR PACKER TAILGATE
# ================================================================================================

# 19-point Heil/McNeilus curved-body barrel cross-section (symmetric, exact W=2.52 m, crown Y=3.425 m)
BARREL_PTS = [
    (-0.98, 0.92), (-1.18, 1.06), (-1.23, 1.32), (-1.26, 1.72),
    (-1.26, 2.22), (-1.22, 2.68), (-1.10, 3.06), (-0.82, 3.30),
    (-0.42, 3.40), (0.00,  3.425),
    (0.42,  3.40), (0.82,  3.30), (1.10,  3.06), (1.22,  2.68),
    (1.26,  2.22), (1.26,  1.72), (1.23,  1.32), (1.18,  1.06),
    (0.98,  0.92),
]

# Precompute arc-length fraction along left (indices 1..6) and right (indices 12..17) curved livery flanks
def _flank_v_fractions():
    pts = BARREL_PTS[1:7]  # bottom rub-rail (-1.18,1.06) up to shoulder (-1.10,3.06)
    dists = [0.0]
    for a, c in zip(pts, pts[1:]):
        dists.append(dists[-1] + math.hypot(c[0] - a[0], c[1] - a[1]))
    tot = dists[-1]
    return [d / tot for d in dists]


FLANK_V = _flank_v_fractions()


def _barrel_ring(z, sx=1.0, sy=1.0, y_ref=0.92, out_offset=0.0):
    ring = []
    for x, y in BARREL_PTS:
        nx, ny = x * sx, y_ref + (y - y_ref) * sy
        if out_offset != 0.0:
            vx, vy = nx, ny - 2.05
            ln = max(math.hypot(vx, vy), 1e-6)
            nx += out_offset * (vx / ln)
            ny += out_offset * (vy / ln)
        ring.append((nx, ny, z))
    return ring


def _emit_barrel_bay(b, z0, z1, open_top=False):
    """Emits one curved barrel compaction bay between z0 and z1 with continuous side livery UV mapping."""
    r0 = _barrel_ring(z0)
    r1 = _barrel_ring(z1)
    u_a = (z0 - BODY_F_Z) / (BODY_R_Z - BODY_F_Z)
    u_b = (z1 - BODY_F_Z) / (BODY_R_Z - BODY_F_Z)

    n = len(BARREL_PTS)
    for i in range(n - 1):
        # Skip closed roof arch over the recessed top hopper chute opening!
        if open_top and 6 <= i <= 11:
            continue
        p00, p01 = r0[i], r0[i + 1]
        p10, p11 = r1[i], r1[i + 1]
        # Outward normal from barrel center (0, 2.05)
        mx = 0.25 * (p00[0] + p01[0] + p10[0] + p11[0])
        my = 0.25 * (p00[1] + p01[1] + p10[1] + p11[1]) - 2.05
        fc = (mx, my, 0.0)

        if 1 <= i <= 5:
            # Left (-X) curved livery flank: looking from -X, nose (-Z) is LEFT, rear (+Z) is RIGHT -> u=u_a..u_b
            v0, v1 = FLANK_V[i - 1], FLANK_V[i]
            b.decal([p00, p10, p11, p01], "compactor_side", facing=fc, u0=u_a, u1=u_b, v0=v0, v1=v1)
        elif 12 <= i <= 16:
            # Right (+X) curved livery flank: looking from +X, rear (+Z) is LEFT, nose (-Z) is RIGHT -> u=1-u_b..1-u_a
            # Note: indices 12..16 travel DOWNWARD (12=top shoulder, 17=bottom rub-rail)
            j_top = 17 - i       # 5 down to 1
            j_bot = 16 - i       # 4 down to 0
            v_bot, v_top = FLANK_V[j_bot], FLANK_V[j_top]
            # Quad corners: BL=(z1, bot=p11), BR=(z0, bot=p01), TR=(z0, top=p00), TL=(z1, top=p10)
            b.decal([p11, p01, p00, p10], "compactor_side", facing=fc,
                    u0=1.0 - u_b, u1=1.0 - u_a, v0=v_bot, v1=v_top)
        elif i == 0 or i == n - 2:
            b.sw([p00, p10, p11, p01], "paint_green", facing=fc)
        else:
            # Curved arched roof panels
            b.sw([p00, p10, p11, p01], "paint_white", facing=fc)

    # Bottom packer floor closing the underside
    b.sw([r0[0], r0[-1], r1[-1], r1[0]], "chassis_black", facing=(0, -1, 0))


def emit_packer_body_and_tailgate(b):
    """Curved/ribbed Heil/McNeilus compaction hopper, top chute, hydraulics, fenders, curved tailgate."""
    # --- 1. Curved Barrel Compaction Shell (6 longitudinal bays; bay 0 is open-top hopper!) ---
    bays = [BODY_F_Z, HOPPER_END_Z, 0.62, 1.48, 2.36, BODY_R_Z]
    for idx, (z0, z1) in enumerate(zip(bays, bays[1:])):
        _emit_barrel_bay(b, z0, z1, open_top=(idx == 0))

    # Front bulkhead of compaction hopper (z = BODY_F_Z, up to hopper rim y = 3.06)
    r_front = _barrel_ring(BODY_F_Z)
    # Build clean front cap strips
    for i in range(6):
        b.sw([r_front[i], r_front[i + 1], r_front[18 - (i + 1)], r_front[18 - i]],
             "paint_green", facing=(0, 0, -1))
    # Rear bulkhead of hopper / front wall of closed roof arch (z = HOPPER_END_Z)
    r_hop = _barrel_ring(HOPPER_END_Z)
    for i in range(6, 9):
        b.sw([r_hop[i], r_hop[i + 1], r_hop[18 - (i + 1)], r_hop[18 - i]],
             "paint_green", facing=(0, 0, -1))

    # --- 2. Recessed Top Hopper Chute Opening (Behind Cab, z = -1.48 .. -0.22) ---
    # Deep dark scuffed compaction hopper throat with sloped chute baffles
    b.sw([(-0.96, 2.38, BODY_F_Z + 0.04), (0.96, 2.38, BODY_F_Z + 0.04),
          (0.96, 2.38, HOPPER_END_Z), (-0.96, 2.38, HOPPER_END_Z)], "hopper_grime", facing=(0, 1, 0))
    # Sloped left/right inner hopper chute walls (right curbside lip sits slightly lower for grabber dump!)
    b.sw([(-1.10, 3.06, BODY_F_Z), (-1.10, 3.06, HOPPER_END_Z),
          (-0.96, 2.38, HOPPER_END_Z), (-0.96, 2.38, BODY_F_Z)], "hopper_grime", facing=(1, 0.3, 0))
    b.sw([(1.10, 3.06, BODY_F_Z), (1.10, 3.06, HOPPER_END_Z),
          (0.96, 2.38, HOPPER_END_Z), (0.96, 2.38, BODY_F_Z)], "hopper_grime", facing=(-1, 0.3, 0))
    # Front inner hopper chute wall + angled compactor packing ram face visible inside!
    b.sw([(-0.96, 2.38, BODY_F_Z + 0.04), (0.96, 2.38, BODY_F_Z + 0.04),
          (1.10, 3.06, BODY_F_Z + 0.04), (-1.10, 3.06, BODY_F_Z + 0.04)], "hopper_grime", facing=(0, 0, 1))
    b.sw([(-0.94, 2.38, HOPPER_END_Z - 0.04), (0.94, 2.38, HOPPER_END_Z - 0.04),
          (1.06, 3.04, HOPPER_END_Z - 0.04), (-1.06, 3.04, HOPPER_END_Z - 0.04)], "dark_steel", facing=(0, 0, -1))
    # Raised left hopper wind-guard fairing + curbside tubular safety deflector rail
    b.box((-1.14, 3.04, BODY_F_Z), (-1.06, 3.36, HOPPER_END_Z), "paint_green", bevel=0.015)
    b.tube([(1.12, 3.06, BODY_F_Z + 0.04), (1.16, 3.24, BODY_F_Z + 0.14),
            (1.16, 3.24, HOPPER_END_Z - 0.06), (1.12, 3.06, HOPPER_END_Z)],
           0.022, "paint_yellow", segs=6)

    # --- 3. 5 Structural Exterior Curved Reinforcing Ribs (Hugging the Exact Barrel Contour!) ---
    for rib_z in (HOPPER_END_Z, 0.62, 1.48, 2.36, BODY_R_Z - 0.08):
        rib_w = 0.065
        r_a = _barrel_ring(rib_z - rib_w)
        r_b = _barrel_ring(rib_z + rib_w)
        # Project rib +0.024 m proud of curved skin (so roof apex hits 3.425 + 0.024 = 3.449 m exact!)
        p_a = _barrel_ring(rib_z - rib_w * 0.68, out_offset=0.024)
        p_b = _barrel_ring(rib_z + rib_w * 0.68, out_offset=0.024)
        for i in range(1, len(BARREL_PTS) - 2):
            rib_key = "paint_white" if 6 <= i <= 11 else "paint_green"
            mx = 0.5 * (p_a[i][0] + p_a[i + 1][0])
            my = 0.5 * (p_a[i][1] + p_a[i + 1][1]) - 2.05
            # Outer proud face + beveled front & rear flanges
            b.sw([p_a[i], p_b[i], p_b[i + 1], p_a[i + 1]], rib_key, facing=(mx, my, 0))
            b.sw([r_a[i], p_a[i], p_a[i + 1], r_a[i + 1]], rib_key, facing=(0, 0, -1))
            b.sw([p_b[i], r_b[i], r_b[i + 1], p_b[i + 1]], rib_key, facing=(0, 0, 1))

    # --- 4. Side Hydraulic Tubing, Valve Manifold Block & Top Clearance Lamps ---
    for s in (-1, 1):
        # Twin parallel stainless steel hydraulic hard-lines along lower packer sill
        for hy in (0.97, 1.03):
            b.tube([(s * 1.15, hy, BODY_F_Z + 0.05), (s * 1.15, hy, BODY_R_Z - 0.12)],
                   0.013, "chrome", segs=6)
        # Clamp brackets along hydraulic hard-lines
        for cz in (-0.80, 0.25, 1.30, 2.50):
            b.box((min(s * 1.12, s * 1.18), 0.94, cz - 0.02),
                  (max(s * 1.12, s * 1.18), 1.06, cz + 0.02), "chassis_black")
        # Side upper roof amber/red clearance marker lamps
        for mz, mkey in ((BODY_F_Z + 0.22, "amber_lens"), (0.90, "amber_lens"), (BODY_R_Z - 0.20, "red_lens")):
            b.box((min(s * 1.12, s * 1.18), 2.98, mz - 0.055),
                  (max(s * 1.12, s * 1.18), 3.04, mz + 0.055), mkey)

    # Curbside (+X) machined hydraulic control valve manifold block + brass fittings behind grabber bay
    vx, vy, vz = 1.16, 1.02, 0.42
    b.box((vx - 0.08, vy - 0.08, vz - 0.16), (vx + 0.08, vy + 0.09, vz + 0.16), "brushed_alu", bevel=0.010)
    for k in range(4):
        fz = vz - 0.11 + k * 0.072
        b.cyl((vx + 0.07, vy + 0.02, fz), (vx + 0.13, vy + 0.02, fz), 0.016, 0.014, "brass_fitting", segs=6)
        b.cyl((vx + 0.02, vy + 0.09, fz), (vx + 0.02, vy + 0.16, fz), 0.022, 0.022, "chassis_black", segs=6)

    # --- 5. Curved Rear Dual-Tire Half-Fenders & Heavy Commercial Mudflaps ---
    f_r = 0.61
    for s in (-1, 1):
        fx_in = s * 0.64
        fx_out = s * 1.25
        # Smooth curved poly half-fender hugging the rear dual wheels
        segs_f = 10
        for k in range(segs_f):
            a0 = math.radians(15.0 + 150.0 * k / segs_f)
            a1 = math.radians(15.0 + 150.0 * (k + 1) / segs_f)
            z0, y0 = AXLE_R - f_r * math.cos(a0), WHEEL_R + f_r * math.sin(a0)
            z1, y1 = AXLE_R - f_r * math.cos(a1), WHEEL_R + f_r * math.sin(a1)
            t = 0.028
            z0o, y0o = AXLE_R - (f_r + t) * math.cos(a0), WHEEL_R + (f_r + t) * math.sin(a0)
            z1o, y1o = AXLE_R - (f_r + t) * math.cos(a1), WHEEL_R + (f_r + t) * math.sin(a1)
            b.sw([(fx_in, y0o, z0o), (fx_out, y0o, z0o), (fx_out, y1o, z1o), (fx_in, y1o, z1o)],
                 "chassis_black", facing=(0, y0o - WHEEL_R, z0o - AXLE_R))
            b.sw([(fx_in, y0, z0), (fx_out, y0, z0), (fx_out, y1, z1), (fx_in, y1, z1)],
                 "chassis_black", facing=(0, WHEEL_R - y0, AXLE_R - z0))
            b.sw([(fx_out, y0, z0), (fx_out, y1, z1), (fx_out, y1o, z1o), (fx_out, y0o, z0o)],
                 "chassis_black", facing=(s, 0, 0))
        # Tubular fender mounting struts to chassis rail
        for fz in (AXLE_R - 0.56, AXLE_R + 0.56):
            b.tube([(s * 0.50, 0.74, fz), (s * 1.18, 0.74, fz)], 0.018, "dark_steel", segs=6)
        # Heavy rear dual-tire rubber mudflaps + stainless anti-sail bottom weights
        b.box((min(s * 0.66, s * 1.24), 0.22, AXLE_R + 0.60),
              (max(s * 0.66, s * 1.24), 0.76, AXLE_R + 0.635), "mudflap_rubber")
        b.box((min(s * 0.66, s * 1.24), 0.21, AXLE_R + 0.595),
              (max(s * 0.66, s * 1.24), 0.26, AXLE_R + 0.640), "chrome")
        # Front steer-tire rubber mudflaps
        b.box((min(s * 0.88, s * 1.20), 0.22, AXLE_F + 0.57),
              (max(s * 0.88, s * 1.20), 0.64, AXLE_F + 0.60), "mudflap_rubber")

    # --- 6. Sculpted Curved Rear Packer Tailgate (Convex Bustle Loft) ---
    tg_stations = [
        (BODY_R_Z,      1.00, 1.00, 0.92),
        (BODY_R_Z + 0.42, 0.97, 0.97, 0.95),
        (BODY_R_Z + 0.82, 0.91, 0.90, 1.00),
        (TAIL_END_Z,    0.82, 0.78, 1.08),
    ]
    tg_rings = [_barrel_ring(z, sx=sx, sy=sy, y_ref=yr) for (z, sx, sy, yr) in tg_stations]
    for r0, r1 in zip(tg_rings, tg_rings[1:]):
        for i in range(len(BARREL_PTS) - 1):
            p00, p01 = r0[i], r0[i + 1]
            p10, p11 = r1[i], r1[i + 1]
            mx = 0.25 * (p00[0] + p01[0] + p10[0] + p11[0])
            my = 0.25 * (p00[1] + p01[1] + p10[1] + p11[1]) - 2.00
            key = "paint_white" if 6 <= i <= 11 else "paint_green"
            b.sw([p00, p10, p11, p01], key, facing=(mx, my, 0.35))
        # Curved tailgate underside
        b.sw([r0[0], r0[-1], r1[-1], r1[0]], "chassis_black", facing=(0, -1, 0.15))

    # Convex sculpted rear tailgate end-cap
    r_end = tg_rings[-1]
    for i in range(9):
        b.sw([r_end[i], r_end[i + 1], r_end[18 - (i + 1)], r_end[18 - i]],
             "paint_green", facing=(0, 0, 1))

    # High-visibility diagonal safety chevron panel mounted cleanly across rear tailgate (-X -> +X reads L->R!)
    b.box((-0.94, 1.44, TAIL_END_Z - 0.02), (0.94, 2.34, TAIL_END_Z + 0.018), "chassis_black", bevel=0.012)
    b.decal([(-0.91, 1.47, TAIL_END_Z + 0.022), (0.91, 1.47, TAIL_END_Z + 0.022),
             (0.91, 2.31, TAIL_END_Z + 0.022), (-0.91, 2.31, TAIL_END_Z + 0.022)],
            "rear_chevron", facing=(0, 0, 1))

    # Heavy upper tailgate hinge pivots & gusseted hinge ears at roof seam
    for s in (-1, 1):
        hx = s * 0.80
        b.box((hx - 0.09, 3.16, BODY_R_Z - 0.24), (hx + 0.09, 3.38, BODY_R_Z + 0.22), "dark_steel", bevel=0.015)
        b.cyl((hx - 0.12, 3.28, BODY_R_Z), (hx + 0.12, 3.28, BODY_R_Z), 0.044, 0.044, "chrome", segs=10)

    # Twin Side Hydraulic Tailgate Lift Rams (Green Barrel + Polished Chrome Piston Rod + Clevises)
    for s in (-1, 1):
        rx = s * 1.27
        p_bot = Vector((rx, 1.88, BODY_R_Z - 0.56))
        p_mid = Vector((rx - s * 0.03, 2.48, BODY_R_Z - 0.10))
        p_top = Vector((rx - s * 0.08, 2.94, BODY_R_Z + 0.26))
        # Lower & upper steel clevis mounts
        b.box((min(s * 1.20, rx + s * 0.04), 1.80, BODY_R_Z - 0.64),
              (max(s * 1.20, rx + s * 0.04), 1.96, BODY_R_Z - 0.48), "dark_steel")
        b.box((min(s * 1.10, p_top.x + s * 0.04), 2.86, BODY_R_Z + 0.18),
              (max(s * 1.10, p_top.x + s * 0.04), 3.02, BODY_R_Z + 0.34), "dark_steel")
        # Hydraulic cylinder barrel + gland collar + gleaming chrome piston rod
        b.cyl(p_bot, p_mid, 0.056, 0.056, "paint_green", segs=10)
        b.cyl(p_mid - Vector((0, 0.03, 0.02)), p_mid + Vector((0, 0.02, 0.015)), 0.064, 0.064, "dark_steel", segs=10)
        b.cyl(p_mid, p_top, 0.030, 0.030, "chrome", segs=8)

    # Twin Chrome Tailgate Locking Turnbuckles at lower rear corners
    for s in (-1, 1):
        tx = s * 1.22
        b.cyl((tx, 1.08, BODY_R_Z - 0.24), (tx, 1.08, BODY_R_Z + 0.24), 0.020, 0.020, "chrome", segs=8)
        b.cyl((tx, 1.08, BODY_R_Z - 0.08), (tx, 1.08, BODY_R_Z + 0.08), 0.036, 0.036, "chrome", segs=6)
        # Locking T-handle bar
        b.cyl((tx, 1.08, BODY_R_Z), (tx + s * 0.09, 1.18, BODY_R_Z), 0.012, 0.012, "paint_yellow", segs=6)
        # Welded latch ears
        for dz in (-0.22, 0.22):
            b.box((min(s * 1.14, tx + s * 0.03), 1.02, BODY_R_Z + dz - 0.03),
                  (max(s * 1.14, tx + s * 0.03), 1.14, BODY_R_Z + dz + 0.03), "dark_steel")

    # Recessed LED Brake / Turn / Reverse Light Clusters + Rear Plate + Backup Camera + Strobe Housings
    for s in (-1, 1):
        lx = s * 0.72
        b.box((lx - 0.22, 1.12, TAIL_END_Z - 0.02), (lx + 0.22, 1.32, TAIL_END_Z + 0.025),
              "chassis_black", bevel=0.012)
        b.decal([(lx - 0.20, 1.14, TAIL_END_Z + 0.029), (lx + 0.20, 1.14, TAIL_END_Z + 0.029),
                 (lx + 0.20, 1.30, TAIL_END_Z + 0.029), (lx - 0.20, 1.30, TAIL_END_Z + 0.029)],
                "tail_lights", facing=(0, 0, 1))
        # Upper corner amber strobe beacon mounting brackets (lenses live in Strobe_Amber!)
        b.box((s * 0.76 - 0.08, 2.80, TAIL_END_Z - 0.22), (s * 0.76 + 0.08, 2.88, TAIL_END_Z - 0.02),
              "chassis_black", bevel=0.010)
        # Vertical safety grab handles on rear tailgate corners
        b.tube([(s * 0.96, 1.24, TAIL_END_Z - 0.04), (s * 1.02, 1.28, TAIL_END_Z + 0.04),
                (s * 1.02, 1.98, TAIL_END_Z + 0.04), (s * 0.96, 2.02, TAIL_END_Z - 0.04)],
               0.014, "chrome", segs=6)

    # Rear Oregon commercial license plate + top 3-lamp ICC red ID bar + Backup Camera Pod
    b.box((-0.17, 1.13, TAIL_END_Z - 0.01), (0.17, 1.31, TAIL_END_Z + 0.015), "chassis_black")
    b.decal([(-0.155, 1.145, TAIL_END_Z + 0.020), (0.155, 1.145, TAIL_END_Z + 0.020),
             (0.155, 1.295, TAIL_END_Z + 0.020), (-0.155, 1.295, TAIL_END_Z + 0.020)],
            "plate_or", facing=(0, 0, 1))
    for cx in (-0.16, 0.0, 0.16):
        b.box((cx - 0.032, 2.88, TAIL_END_Z - 0.12), (cx + 0.032, 2.93, TAIL_END_Z - 0.05), "red_lens")
    # Backup camera pod on arched hood bracket at top center of tailgate
    b.box((-0.075, 2.98, TAIL_END_Z - 0.24), (0.075, 3.09, TAIL_END_Z - 0.10), "chassis_black", bevel=0.014)
    b.cyl((0.0, 3.03, TAIL_END_Z - 0.10), (0.0, 3.00, TAIL_END_Z - 0.06), 0.028, 0.024, "mirror_glass", segs=8)

    # Heavy Tubular Rear Underride Bumper Bar reaching exact BUMP_R_Z (+4.45 m)
    b.box((-1.14, 0.48, BUMP_R_Z - 0.16), (1.14, 0.64, BUMP_R_Z), "dark_steel", bevel=0.018)
    # DOT red/white reflective conspicuity strip across rear underride bar
    b.decal([(-1.08, 0.51, BUMP_R_Z + 0.004), (1.08, 0.51, BUMP_R_Z + 0.004),
             (1.08, 0.61, BUMP_R_Z + 0.004), (-1.08, 0.61, BUMP_R_Z + 0.004)],
            "dot_tape", facing=(0, 0, 1))
    # Rear bumper steel frame gussets & diamond-plate corner steps
    for s in (-1, 1):
        b.box((s * 0.46 - 0.05, 0.54, 4.02), (s * 0.46 + 0.05, 0.84, BUMP_R_Z - 0.10), "chassis_black")
        b.box((min(s * 0.84, s * 1.14), 0.64, BUMP_R_Z - 0.22),
              (max(s * 0.84, s * 1.14), 0.68, BUMP_R_Z - 0.02), "diamond_plate")


# ================================================================================================
# 6. RIGHT-SIDE (+X CURBSIDE) AUTOMATED MECHANICAL BIN-GRABBER ARM (HEIL / MCNEILUS STYLE)
# ================================================================================================

def emit_grabber_arm(b):
    """Detailed curbside (+X) automated bin-grabber arm tucked cleanly in road-transport position."""
    # Mounted in curbside pocket below hopper opening: z = -1.38 .. +0.18, x = +0.96 .. +1.44

    # --- 1. Heavy Bolted Steel Mounting Subframe & Horizontal Telescoping Guide Rails ---
    b.box((0.94, 0.68, -1.38), (1.14, 1.40, 0.18), "dark_steel", bevel=0.015)
    # Warning hazard tape strip along subframe top lip
    b.box((1.12, 1.32, -1.34), (1.16, 1.40, 0.14), "warning_stripe")
    # Heavy vertical end-stop gussets holding upper & lower horizontal telescoping steel rails
    for ez in (-1.34, 0.14):
        b.box((1.10, 0.72, ez - 0.045), (1.28, 1.34, ez + 0.045), "chassis_black", bevel=0.010)
    # Twin machined chrome-steel horizontal telescoping guide rails
    for ry in (0.82, 1.24):
        b.cyl((1.21, ry, -1.32), (1.21, ry, 0.12), 0.036, 0.036, "chrome", segs=10)
    # Horizontal telescoping reach hydraulic cylinder tucked between the rails
    b.cyl((1.18, 1.03, -1.28), (1.18, 1.03, -0.58), 0.044, 0.044, "paint_green", segs=10)
    b.cyl((1.18, 1.03, -0.58), (1.18, 1.03, 0.08), 0.024, 0.024, "chrome", segs=8)

    # --- 2. Sliding Steel Carriage Block & Guide Rollers ---
    cz = -0.62
    b.box((1.12, 0.76, cz - 0.24), (1.30, 1.32, cz + 0.24), "paint_yellow", bevel=0.016)
    # 4 exposed heavy steel guide rollers riding the horizontal rails
    for ry in (0.82, 1.24):
        for dz in (-0.18, 0.18):
            b.cyl((1.16, ry, cz + dz), (1.31, ry, cz + dz), 0.048, 0.048, "dark_steel", segs=8)

    # --- 3. Articulated Swing Boom Arm, Parallel Leveling Link & Main Lift Cylinder ---
    # Tapered sculpted heavy box-section swing boom sweeping up & slightly forward from carriage
    boom_prof = [
        (-0.80, 0.88), (-0.54, 0.88), (-0.42, 1.62),
        (-0.62, 1.72), (-0.82, 1.56),
    ]
    b.extrude_x(boom_prof, [(1.26, 0.015), (1.28, 0.0), (1.36, 0.0), (1.38, 0.015)],
                lambda i: "paint_yellow")
    # Parallel 4-bar leveling linkage arm beside main boom
    link_prof = [(-0.48, 0.96), (-0.40, 0.96), (-0.32, 1.62), (-0.40, 1.64)]
    b.extrude_x(link_prof, [(1.27, 0.0), (1.33, 0.0)], lambda i: "dark_steel")
    # Heavy welded pivot pin bosses & grease caps
    for py, pz in ((0.96, -0.66), (1.60, -0.58), (0.98, -0.44), (1.60, -0.36)):
        b.cyl((1.24, py, pz), (1.40, py, pz), 0.044, 0.044, "rust_wear", segs=10)
        b.cyl((1.40, py, pz), (1.415, py, pz), 0.022, 0.020, "chrome", segs=8)

    # Articulated hydraulic lift cylinder (connecting carriage base to mid-boom lug)
    b.cyl((1.32, 0.84, -0.88), (1.35, 1.24, -0.76), 0.046, 0.046, "paint_green", segs=10)
    b.cyl((1.35, 1.24, -0.76), (1.35, 1.54, -0.66), 0.026, 0.026, "chrome", segs=8)
    # Grabber-jaw hydraulic actuator cylinder nested inside wrist yoke
    b.cyl((1.34, 1.48, -0.84), (1.34, 1.48, -0.56), 0.036, 0.036, "chassis_black", segs=8)
    b.cyl((1.34, 1.48, -0.56), (1.34, 1.48, -0.36), 0.020, 0.020, "chrome", segs=8)

    # 3 Sweeping Curved Black Rubber Hydraulic Hoses (Smooth 3D Spline Loops!)
    hose_paths = [
        [(1.18, 1.04, 0.28), (1.28, 1.12, 0.02), (1.34, 1.30, -0.22),
         (1.36, 1.52, -0.38), (1.34, 1.62, -0.56)],
        [(1.18, 0.98, 0.28), (1.30, 1.04, -0.02), (1.38, 1.22, -0.28),
         (1.40, 1.44, -0.44), (1.36, 1.56, -0.60)],
        [(1.18, 1.10, 0.28), (1.26, 1.22, -0.04), (1.32, 1.44, -0.32),
         (1.33, 1.68, -0.50), (1.32, 1.72, -0.68)],
    ]
    for path in hose_paths:
        b.tube(path, 0.015, "hose_rubber", segs=6, caps=True)
        # Brass hydraulic crimp fittings at hose start & end
        p_start = Vector(path[0])
        p_end = Vector(path[-1])
        b.cyl(p_start, p_start + Vector((0.0, 0.0, -0.04)), 0.020, 0.020, "brass_fitting", segs=6)
        b.cyl(p_end, p_end + Vector((-0.03, 0.0, 0.0)), 0.020, 0.020, "brass_fitting", segs=6)

    # --- 4. Curved Dual-Jaw Mechanical Grabber Claws with Black Rubber Gripping Belts ---
    # Wrist mounting yoke block
    b.box((1.28, 1.34, -0.84), (1.40, 1.78, -0.32), "chassis_black", bevel=0.015)

    # Front (-Z) and Rear (+Z) curved articulated grabber jaw claws sized to hug ~0.58 m Portland roll carts!
    # Tucked neatly semi-closed in transport position so the curved claw silhouette pops cleanly.
    def emit_curved_jaw(z_hinge, z_dir):
        # 5-station curved jaw arc sweeping outward in +X then curling around the cart capture zone
        arc = [
            (1.37, z_hinge),
            (1.43, z_hinge + z_dir * 0.14),
            (1.46, z_hinge + z_dir * 0.28),
            (1.42, z_hinge + z_dir * 0.40),
            (1.33, z_hinge + z_dir * 0.46),
        ]
        # Twin upper & lower curved steel jaw arms
        for y_bar in (1.40, 1.68):
            h_bar = 0.042
            t_bar = 0.028
            for (x0, z0), (x1, z1) in zip(arc, arc[1:]):
                # Compute outward normal of jaw curve
                dz, dx = z1 - z0, x1 - x0
                ln = max(math.hypot(dx, dz), 1e-6)
                nx, nz = (dz / ln) * z_dir, (-dx / ln) * z_dir
                # Outer & inner rail faces
                p0o, p1o = (x0 + nx * t_bar, z0 + nz * t_bar), (x1 + nx * t_bar, z1 + nz * t_bar)
                b.sw([(p0o[0], y_bar - h_bar, p0o[1]), (p1o[0], y_bar - h_bar, p1o[1]),
                      (p1o[0], y_bar + h_bar, p1o[1]), (p0o[0], y_bar + h_bar, p0o[1])],
                     "paint_yellow", facing=(nx, 0, nz))
                b.sw([(x0, y_bar - h_bar, z0), (x1, y_bar - h_bar, z1),
                      (x1, y_bar + h_bar, z1), (x0, y_bar + h_bar, z0)],
                     "dark_steel", facing=(-nx, 0, -nz))
                b.sw([(x0, y_bar + h_bar, z0), (x1, y_bar + h_bar, z1),
                      (p1o[0], y_bar + h_bar, p1o[1]), (p0o[0], y_bar + h_bar, p0o[1])],
                     "paint_yellow", facing=(0, 1, 0))
                b.sw([(x0, y_bar - h_bar, z0), (x1, y_bar - h_bar, z1),
                      (p1o[0], y_bar - h_bar, p1o[1]), (p0o[0], y_bar - h_bar, p0o[1])],
                     "paint_yellow", facing=(0, -1, 0))
            # Rounded steel tip cap
            tx, tz = arc[-1]
            b.cyl((tx, y_bar - h_bar, tz), (tx, y_bar + h_bar, tz), 0.028, 0.028, "dark_steel", segs=8)

        # Wide ribbed black rubber gripping belt spanning between the upper & lower curved steel jaw arms!
        yb0, yb1 = 1.38, 1.70
        for (x0, z0), (x1, z1) in zip(arc[1:], arc[2:]):
            dz, dx = z1 - z0, x1 - x0
            ln = max(math.hypot(dx, dz), 1e-6)
            nx, nz = (dz / ln) * z_dir, (-dx / ln) * z_dir
            b.sw([(x0, yb0, z0), (x1, yb0, z1), (x1, yb1, z1), (x0, yb1, z0)],
                 "hose_rubber", facing=(-nx, 0, -nz))
            b.sw([(x0 + nx * 0.018, yb0, z0 + nz * 0.018), (x1 + nx * 0.018, yb0, z1 + nz * 0.018),
                  (x1 + nx * 0.018, yb1, z1 + nz * 0.018), (x0 + nx * 0.018, yb1, z0 + nz * 0.018)],
                 "hose_rubber", facing=(nx, 0, nz))
        # Vertical rubber gripping belt tension pin at jaw tip
        tx, tz = arc[-1]
        b.cyl((tx - 0.015, yb0 - 0.01, tz), (tx - 0.015, yb1 + 0.01, tz), 0.022, 0.022, "hose_rubber", segs=8)

    # Front jaw (hinged at z=-0.82, curling rearward toward -0.36) & Rear jaw (hinged at z=-0.34, curling forward)
    emit_curved_jaw(-0.82, +1.0)
    emit_curved_jaw(-0.34, -1.0)


# ================================================================================================
# 7. STROBE_AMBER NODE (CAB ROOF LED LIGHTBAR LENSES + REAR TAILGATE AMBER STROBES)
# ================================================================================================

def emit_strobes(b):
    """Emissive amber LED lenses ONLY (black mounting housings sit on Garbage_Body so Godot strobe
    material_override flashes ONLY the lenses cleanly!)."""
    # Cab roof amber LED lightbar: sculpted beveled wraparound amber lens capsules
    for sx in (-1, 1):
        xa, xb = sorted((sx * 0.15, sx * 0.66))
        b.box((xa, 2.74, -3.595), (xb, 2.845, -3.385), "strobe_amber", bevel=0.022,
              mat="GarbageStrobeAmber")
        # Raised optical Fresnel rib bands across each lightbar wing
        for rx in (0.28, 0.44, 0.58):
            cx = sx * rx
            b.box((cx - 0.035, 2.75, -3.605), (cx + 0.035, 2.852, -3.375), "strobe_amber",
                  bevel=0.008, mat="GarbageStrobeAmber")

    # Twin high-visibility rear tailgate amber strobe beacons (upper corners of curved tailgate!)
    for s in (-1, 1):
        bx, by, bz = s * 0.76, 2.88, TAIL_END_Z - 0.12
        b.cyl((bx, by, bz), (bx, by + 0.11, bz), 0.068, 0.060, "strobe_amber",
              segs=12, caps=False, mat="GarbageStrobeAmber")
        b.cyl((bx, by + 0.11, bz), (bx, by + 0.145, bz), 0.060, 0.028, "strobe_amber",
              segs=12, caps=True, mat="GarbageStrobeAmber")
        # Rearward-facing flush amber LED strobe pod right below roof line
        b.box((s * 0.52 - 0.09, 2.62, TAIL_END_Z - 0.04), (s * 0.52 + 0.09, 2.74, TAIL_END_Z + 0.028),
              "strobe_amber", bevel=0.012, mat="GarbageStrobeAmber")


# ================================================================================================
# 8. HEAVY COMMERCIAL 22.5" ROLLING WHEELS (FRONT 10-LUG STEEL & DUAL-TIRE REAR ASSEMBLIES)
# ================================================================================================

def emit_wheel(side, dual):
    """Axle-centered heavy 22.5" refuse wheel (exact r = 0.52 m, pivot at y = 0.52 -> min_y == 0.000).
    Dual rear assemblies are centered around local X = 0 so Godot's pivot check never shifts them."""
    def go(b):
        b.xf = Matrix.Translation(b.pivot)
        r = WHEEL_R         # 0.520 m exact outer lug crown radius!
        r_carc = r - 0.012  # 0.508 m carcass under deep tread lugs
        segs = 18

        if not dual:
            # Front 315/80R22.5 heavy steer tire (width 0.30 m: local x in [-0.15, +0.15])
            prof = [
                (-0.150, 0.285), (-0.150, 0.468), (-0.125, r_carc),
                (-0.040, r_carc), (-0.030, r_carc - 0.014), (-0.020, r_carc),
                (0.020,  r_carc), (0.030,  r_carc - 0.014), (0.040,  r_carc),
                (0.125,  r_carc), (0.150,  0.468), (0.150,  0.295),
                (0.135,  0.282), (0.115,  0.268),
                (0.118,  0.188), (0.145,  0.118), (0.168,  0.106), (0.172, 0.0),
            ]
            keys = (
                ["tire_rubber", "tire_rubber"]
                + ["tire_tread"] * 7
                + ["tire_rubber", "tire_rubber"]
                + ["wheel_steel", "wheel_steel", "wheel_steel", "wheel_steel", "chrome", "chrome"]
            )
            b.lathe_x(prof, segs, lambda i: keys[i], side=side)
            lug_xs = [(-0.122, -0.044), (0.044, 0.122)]
            lug_x_base = 0.122
            hub_bolt_x = 0.145
            hand_x_fn = lambda rr: 0.120 + (rr - 0.188) * 0.05
        else:
            # Wide dual-tire 11R22.5 rear assembly centered at local X = 0 (total width 0.56 m: [-0.28, +0.28])
            # Inner tire: [-0.28, -0.02], cooling gap: [-0.02, +0.02], Outer tire: [+0.02, +0.28]
            prof = [
                (-0.280, 0.285), (-0.280, 0.468), (-0.256, r_carc),
                (-0.160, r_carc), (-0.150, r_carc - 0.014), (-0.140, r_carc),
                (-0.044, r_carc), (-0.022, 0.468), (-0.022, 0.310),
                (0.022,  0.310), (0.022,  0.468), (0.044,  r_carc),
                (0.140,  r_carc), (0.150,  r_carc - 0.014), (0.160,  r_carc),
                (0.256,  r_carc), (0.280,  0.468), (0.280,  0.295),
                (0.262,  0.282), (0.238,  0.268),
                # Deep-dished dual rear steel rim + protruding heavy rear axle hub cap
                (0.115,  0.190), (0.115,  0.122), (0.255,  0.112), (0.262, 0.0),
            ]
            keys = (
                ["tire_rubber", "tire_rubber"]
                + ["tire_tread"] * 4
                + ["tire_rubber", "tire_rubber", "dark_steel", "tire_rubber", "tire_rubber"]
                + ["tire_tread"] * 4
                + ["tire_rubber", "tire_rubber"]
                + ["wheel_steel", "wheel_steel", "wheel_steel", "wheel_steel", "dark_steel", "chrome"]
            )
            b.lathe_x(prof, segs, lambda i: keys[i], side=side)
            lug_xs = [(-0.252, -0.166), (-0.134, -0.048), (0.048, 0.134), (0.166, 0.252)]
            lug_x_base = 0.122
            hub_bolt_x = 0.256
            hand_x_fn = lambda rr: 0.118 + (rr - 0.190) * 1.48

        # Sculpted 3D deep refuse tire tread lug blocks (aligned to -PI/2 so min_y == 0.000000 exact!)
        n_lugs = 12
        for row_idx, (xa, xb) in enumerate(lug_xs):
            phase_off = -PI * 0.5 + ((PI / n_lugs) if (row_idx % 2 == 1) else 0.0)
            for k in range(n_lugs):
                a0 = phase_off + 2.0 * PI * k / n_lugs
                a1 = a0 + 2.0 * PI * 0.56 / n_lugs
                ca0, sa0 = math.cos(a0), math.sin(a0)
                ca1, sa1 = math.cos(a1), math.sin(a1)
                x0, x1 = sorted((side * xa, side * xb))
                # Outer crown face at exact r = 0.520 (guaranteeing min_y == 0.000!)
                p00 = (x0, r * sa0, r * ca0)
                p01 = (x0, r * sa1, r * ca1)
                p10 = (x1, r * sa0, r * ca0)
                p11 = (x1, r * sa1, r * ca1)
                q00 = (x0, (r_carc - 0.004) * sa0, (r_carc - 0.004) * ca0)
                q01 = (x0, (r_carc - 0.004) * sa1, (r_carc - 0.004) * ca1)
                q10 = (x1, (r_carc - 0.004) * sa0, (r_carc - 0.004) * ca0)
                q11 = (x1, (r_carc - 0.004) * sa1, (r_carc - 0.004) * ca1)
                am = 0.5 * (a0 + a1)
                b.sw([p00, p01, p11, p10], "tire_tread", facing=(0, math.sin(am), math.cos(am)))
                b.sw([q00, p00, p10, q10], "tire_tread", facing=(0, -ca0, sa0))
                b.sw([q01, p01, p11, q11], "tire_tread", facing=(0, ca1, -sa1))
                b.sw([q00, q01, p01, p00], "tire_tread", facing=(-1, 0, 0))
                b.sw([q10, q11, p11, p10], "tire_tread", facing=(1, 0, 0))

        # 10 Heavy Commercial Chrome Lug Nuts (clearly shows wheel rotation!)
        for k in range(10):
            a = 2.0 * PI * k / 10.0
            ly, lz = 0.156 * math.sin(a), 0.156 * math.cos(a)
            x0 = side * lug_x_base
            b.cyl((x0, ly, lz), (x0 + side * 0.036, ly, lz), 0.016, 0.014, "chrome", segs=5)

        # 5 Heavy Steel Wheel Ventilation Hand-Holes
        for k in range(5):
            a = 2.0 * PI * (k + 0.5) / 5.0
            pts = []
            for u, v in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                rr = 0.228 + 0.022 * v
                t = a + 0.14 * u
                hx = side * (hand_x_fn(rr) + 0.008)
                pts.append((hx, rr * math.sin(t), rr * math.cos(t)))
            b.sw(pts, "chassis_black", facing=(side, 0, 0))

        # 6 Center Axle Hub Flange Bolts
        for k in range(6):
            a = 2.0 * PI * k / 6.0
            hy, hz = 0.072 * math.sin(a), 0.072 * math.cos(a)
            x0 = side * hub_bolt_x
            b.cyl((x0, hy, hz), (x0 + side * 0.018, hy, hz), 0.011, 0.010, "chrome", segs=4)

        b.xf = Matrix.Identity(4)
    return go


# ================================================================================================
# 9. BUILD, EXPORT & AUTOMATED VERIFICATION
# ================================================================================================

def build_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    v8._fonts.clear()

    mats = build_pbr_materials()
    root = bpy.data.objects.new("v15_portland_garbage_truck", None)
    bpy.context.scene.collection.objects.link(root)

    parts = []

    def add_part(name, pivot, default_mat, *emitters):
        m = Mesh(name, pivot=pivot, default_mat=default_mat)
        for fn in emitters:
            fn(m)
        parts.append(m)

    add_part(
        "Garbage_Body", (0.0, 0.0, 0.0), "GarbageAtlasMat",
        emit_cab_exterior,
        emit_cab_interior,
        emit_chassis_and_behind_cab,
        emit_packer_body_and_tailgate,
        emit_grabber_arm,
    )
    add_part("Strobe_Amber", (0.0, 0.0, 0.0), "GarbageStrobeAmber", emit_strobes)

    for nm, s, x_tr, z_ax, is_dual in (
        ("FL", -1, TRACK_F, AXLE_F, False),
        ("FR", +1, TRACK_F, AXLE_F, False),
        ("RL", -1, TRACK_R, AXLE_R, True),
        ("RR", +1, TRACK_R, AXLE_R, True),
    ):
        add_part(f"Wheel_{nm}", (s * x_tr, WHEEL_R, z_ax), "GarbageAtlasMat", emit_wheel(s, is_dual))

    print("\n[V16 Portland Garbage Truck] Mesh Part Breakdown:")
    total_raw = 0
    for m in parts:
        nt = m.tris()
        total_raw += nt
        print(f"    {m.name:18s} {nt:6,d} tris   mats={m.mats}")
        m.finish(mats, root)
    print(f"    {'TOTAL RAW':18s} {total_raw:6,d} tris")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=str(OUT),
        export_format="GLB",
        export_yup=True,
        export_materials="EXPORT",
        export_tangents=True,
    )
    print(f"\n[V16 Portland Garbage Truck] Exported {OUT} ({OUT.stat().st_size:,} bytes)")


def verify_glb(path):
    """Inspects exported GLB binary: tri budget, min_y, dimensions, required nodes, non-black PNGs."""
    data = path.read_bytes()
    jl = struct.unpack_from("<I", data, 12)[0]
    g = json.loads(data[20:20 + jl])
    blob = data[20 + jl + 8:]

    node_by_name = {n["name"]: n for n in g["nodes"]}
    required = {"Garbage_Body", "Strobe_Amber", "Wheel_FL", "Wheel_FR", "Wheel_RL", "Wheel_RR"}
    missing = required - set(node_by_name.keys())
    assert not missing, f"Missing required GLB nodes: {missing}"

    lo = np.full(3, 1e9, dtype=np.float64)
    hi = np.full(3, -1e9, dtype=np.float64)
    tris = 0
    for node in g["nodes"]:
        if "mesh" not in node:
            continue
        off = np.array(node.get("translation", (0.0, 0.0, 0.0)), dtype=np.float64)
        for p in g["meshes"][node["mesh"]]["primitives"]:
            tris += g["accessors"][p["indices"]]["count"] // 3
            a = g["accessors"][p["attributes"]["POSITION"]]
            lo = np.minimum(lo, off + np.array(a["min"], dtype=np.float64))
            hi = np.maximum(hi, off + np.array(a["max"], dtype=np.float64))

    span = hi - lo
    print(f"\n[GLB Verification] {path.name}")
    print(f"    tris  = {tris:,d}  (required {MIN_TRIS:,d} .. {MAX_TRIS:,d})")
    print(f"    size  = W:{span[0]:.3f} m (body {WIDTH:.2f} m + mirrors/arm), "
          f"H:{hi[1]:.3f} m (target {HEIGHT:.2f} m), L:{span[2]:.3f} m (target {LENGTH:.2f} m)")
    print(f"    min_y = {lo[1]:+.6f} m  (required |min_y| < 0.002)")
    print(f"    bounds X=[{lo[0]:+.3f}, {hi[0]:+.3f}]  Y=[{lo[1]:+.3f}, {hi[1]:+.3f}]  Z=[{lo[2]:+.3f}, {hi[2]:+.3f}]")

    assert MIN_TRIS <= tris <= MAX_TRIS, f"Triangle count {tris:,} outside [{MIN_TRIS:,}, {MAX_TRIS:,}]"
    assert abs(lo[1]) < 0.002, f"Ground contact failed: min_y = {lo[1]:+.6f}"
    assert abs(span[2] - LENGTH) < 0.15, f"Length {span[2]:.3f} too far from {LENGTH:.2f}"
    assert abs(hi[1] - HEIGHT) < 0.15, f"Height {hi[1]:.3f} too far from {HEIGHT:.2f}"

    for wn in ("Wheel_FL", "Wheel_FR", "Wheel_RL", "Wheel_RR"):
        tr = node_by_name[wn].get("translation", [0.0, 0.0, 0.0])
        print(f"    {wn:10s} pivot = ({tr[0]:+.3f}, {tr[1]:+.3f}, {tr[2]:+.3f})")
        assert abs(tr[1] - WHEEL_R) < 0.005, f"{wn} pivot.y {tr[1]} != {WHEEL_R}"

    # Verify every packed PNG in the GLB is non-black
    assert len(g.get("images", [])) >= 4, f"Expected >= 4 packed PNGs, found {len(g.get('images', []))}"
    for i, im in enumerate(g["images"]):
        bv = g["bufferViews"][im["bufferView"]]
        png = TMP / f"verify_{i}.png"
        off = bv.get("byteOffset", 0)
        png.write_bytes(blob[off:off + bv["byteLength"]])
        img = bpy.data.images.load(str(png))
        img.colorspace_settings.name = "Non-Color"
        px = np.empty(len(img.pixels), dtype=np.float32)
        img.pixels.foreach_get(px)
        rgb = px.reshape(-1, img.channels)[:, :3] * 255.0
        peak, mean = float(rgb.max()), float(rgb.mean())
        print(f"    PNG {im.get('name', f'img_{i}'):24s} {img.size[0]:4d}x{img.size[1]:<4d}  "
              f"max RGB {peak:5.1f}  mean {mean:5.1f}")
        req_peak = 120.0 if "glazing" in str(im.get("name", "")).lower() else MIN_PEAK
        assert peak >= req_peak, f"Packed PNG {im.get('name')} appears black/dim (max RGB {peak:.1f})"
        bpy.data.images.remove(img)

    print("    ALL GLB CHECKS PASSED!")


# ================================================================================================
# 10. STUDIO CYCLES 4-VIEW INSPECTION SHEET (512x384 x 4, 32 SAMPLES, DENOISED -> 1024x768)
# ================================================================================================

def render_inspection_sheet(out_dir):
    """Renders 4 studio Cycles views (front_34, rear_34, side_profile, grabber_arm_detail) at
    512x384 (32 samples, denoised) and composites into a 1024x768 2x2 sheet.png."""
    out_dir.mkdir(parents=True, exist_ok=True)
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.samples = 32
    sc.cycles.use_denoising = True
    sc.render.resolution_x = 512
    sc.render.resolution_y = 384
    sc.render.resolution_percentage = 100
    try:
        sc.view_settings.view_transform = "AgX"
    except Exception:
        sc.view_settings.view_transform = "Standard"

    # Neutral bright studio environment world
    world = bpy.data.worlds.new("StudioWorld")
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs[0].default_value = (0.70, 0.76, 0.84, 1.0)
    bg.inputs[1].default_value = 0.90
    sc.world = world

    # Studio 3-point lighting (warm key + cool fill + rim sun for metallic & clearcoat highlights)
    key = bpy.data.objects.new("StudioKey", bpy.data.lights.new("StudioKey", "SUN"))
    key.data.energy = 3.2
    key.data.angle = math.radians(5.0)
    key.data.color = (1.0, 0.97, 0.92)
    key.rotation_euler = (math.radians(46), math.radians(14), math.radians(-38))
    sc.collection.objects.link(key)

    fill = bpy.data.objects.new("StudioFill", bpy.data.lights.new("StudioFill", "SUN"))
    fill.data.energy = 1.35
    fill.data.angle = math.radians(16.0)
    fill.data.color = (0.82, 0.90, 1.0)
    fill.rotation_euler = (math.radians(54), math.radians(-10), math.radians(140))
    sc.collection.objects.link(fill)

    rim = bpy.data.objects.new("StudioRim", bpy.data.lights.new("StudioRim", "SUN"))
    rim.data.energy = 0.95
    rim.data.angle = math.radians(10.0)
    rim.data.color = (0.95, 0.98, 1.0)
    rim.rotation_euler = (math.radians(32), 0.0, math.radians(65))
    sc.collection.objects.link(rim)

    # Studio cyclorama floor at y = 0.000
    bpy.ops.mesh.primitive_plane_add(size=80.0, location=(0.0, 0.0, -0.001))
    floor = bpy.context.active_object
    fmat = bpy.data.materials.new("StudioGround")
    fmat.use_nodes = True
    fbsdf = fmat.node_tree.nodes["Principled BSDF"]
    fbsdf.inputs["Base Color"].default_value = (0.42, 0.44, 0.46, 1.0)
    fbsdf.inputs["Roughness"].default_value = 0.68
    floor.data.materials.append(fmat)

    cam = bpy.data.objects.new("SheetCam", bpy.data.cameras.new("SheetCam"))
    cam.data.clip_start = 0.05
    cam.data.clip_end = 250.0
    sc.collection.objects.link(cam)
    sc.camera = cam

    # 4 studio views in Godot coordinates (cam_pos, look_at, lens_mm)
    views = [
        ("front_34",           (6.3,  2.65, -8.1), (0.0, 1.55, -0.25), 35.0),
        ("rear_34",            (-6.3, 2.75,  8.3), (0.0, 1.65,  0.40), 35.0),
        ("side_profile",       (11.6, 1.80,  0.0), (0.0, 1.68,  0.00), 40.0),
        ("grabber_arm_detail", (4.1,  1.72, -2.25), (1.12, 1.32, -0.58), 42.0),
    ]

    tiles = []
    for name, cam_g, tgt_g, lens in views:
        cam.location = G2B @ Vector(cam_g)
        cam.rotation_euler = (G2B @ Vector(tgt_g) - cam.location).to_track_quat("-Z", "Y").to_euler()
        cam.data.lens = lens
        fp = out_dir / f"{name}.png"
        sc.render.filepath = str(fp)
        bpy.ops.render.render(write_still=True)

        img = bpy.data.images.load(str(fp))
        px = np.empty(len(img.pixels), dtype=np.float32)
        img.pixels.foreach_get(px)
        tiles.append(px.reshape(img.size[1], img.size[0], img.channels))
        bpy.data.images.remove(img)
        print(f"    [Render] {fp}")

    # Composite 2x2 into 1024x768 sheet.png (Blender image pixels are bottom-up: top row = tiles 0, 1)
    h, w, c = tiles[0].shape
    sheet = np.zeros((h * 2, w * 2, c), dtype=np.float32)
    sheet[h:2 * h, 0:w] = tiles[0]          # top-left: front_34
    sheet[h:2 * h, w:2 * w] = tiles[1]      # top-right: rear_34
    sheet[0:h, 0:w] = tiles[2]              # bottom-left: side_profile
    sheet[0:h, w:2 * w] = tiles[3]          # bottom-right: grabber_arm_detail

    comp = bpy.data.images.new("v16_garbage_sheet", w * 2, h * 2, alpha=(c == 4))
    comp.pixels.foreach_set(sheet.ravel())
    comp.update()
    comp.file_format = "PNG"
    sheet_path = out_dir / "sheet.png"
    comp.filepath_raw = str(sheet_path)
    comp.save()
    bpy.data.images.remove(comp)
    print(f"    [Inspection Sheet] wrote {sheet_path} ({w * 2}x{h * 2})")


def main():
    build_scene()
    verify_glb(OUT)
    if RENDER is not None:
        render_inspection_sheet(RENDER)


if __name__ == "__main__":
    try:
        main()
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
