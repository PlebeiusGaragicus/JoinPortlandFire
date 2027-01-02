"""
V16 PHASE 2 — PORTLAND BUREAU OF TRANSPORTATION (PBOT) MAINTENANCE DUMP/UTILITY TRUCK
Authentic Ford F-550 Super Duty Commercial Dump/Street-Maintenance Truck (Blender 5.3 + NumPy)

Run:
  /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 \
      --python scripts/build_v16_pbot_maintenance_truck.py

Inspection sheet (4 studio Cycles views @ 512x384, 32 samples, denoised -> 1024x768 2x2 sheet.png):
  /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 \
      --python scripts/build_v16_pbot_maintenance_truck.py -- --render /tmp/v16_pbot_sheet

Writes ONLY:
  godot_sim/assets_v4/v15_pbot_maintenance_truck.glb

Conventions (Godot space, metres, matching portland_civic_and_agency_fleet.gd):
  - Forward = -Z, Rear = +Z, Passenger/Curb = +X, Driver/Street = -X, Up = +Y
  - Tires sit strictly on Y = 0.000 (min_y == 0.000)
  - Size: W = 2.30 m (body), H = 2.65 m (to top of folding Arrow_Board), L = 6.50 m
  - Wheel radius = 0.44 m, wheelbase = 3.95 m (front -2.18, rear +1.77), track = 1.94 m
  - Nodes:
      PBOT_Body       sculpted F-550 cab, 3D interior, dump bed, hydraulics, payload, headache rack
      Strobe_Amber    cab roof amber LED lightbar lenses + rear corner amber strobe pods
      Arrow_Board     elevated folding black aluminum arrow-board housing on headache rack
        Arrow_Seg_0   left glowing amber LED chevron segment (child of Arrow_Board)
        Arrow_Seg_1   center glowing amber LED chevron segment (child of Arrow_Board)
        Arrow_Seg_2   right glowing amber LED chevron segment (child of Arrow_Board)
      Wheel_FL / FR   single 19.5" commercial front wheels, origins on axle (y = 0.44)
      Wheel_RL / RR   dual-profile 19.5" commercial rear wheels, origins on axle (y = 0.44)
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
import build_v8_pfr_gear as g8  # noqa: E402
from build_v8_pfr_gear import FONT_BLACK, FONT_SANS, G2B, PI, raster_text  # noqa: E402

# =============================================================================
# 1. CONSTANTS & VEHICLE DIMENSIONS (Godot space, metres)
# =============================================================================

OUT_GLB = Path(__file__).resolve().parent.parent / "godot_sim/assets_v4/v15_pbot_maintenance_truck.glb"
RENDER_DIR = Path(sys.argv[sys.argv.index("--render") + 1]) if "--render" in sys.argv else None

MIN_TRIS = 11500
MAX_TRIS = 16000
MIN_PNG_PEAK = 200

# Master envelope matching portland_civic_and_agency_fleet.gd:
#   size = Vector3(2.30, 2.65, 6.50), wheel_r = 0.44, wheelbase = 3.95, track = 1.94
BODY_W = 2.30
BODY_H = 2.65
BODY_L = 6.50
HW = BODY_W * 0.5         # 1.15 m
HL = BODY_L * 0.5         # 3.25 m

WHEEL_R = 0.44
WHEELBASE = 3.95
TRACK_F = 1.94            # +/- 0.97 m
AXLE_F = -2.18
AXLE_R = AXLE_F + WHEELBASE  # +1.77 m
ARCH_R_F = 0.515

# Key longitudinal stations
FRONT_Z = -3.25
CAB_NOSE_Z = -3.14
COWL_Z = -1.74
CAB_BACK_Z = -0.22
BED_FRONT_Z = -0.10
BED_REAR_Z = 3.16
REAR_Z = 3.25

# Key vertical stations
CHASSIS_Y0 = 0.62
CHASSIS_Y1 = 0.80
CAB_SILL_Y = 0.56
CAB_BELT_Y = 1.34
CAB_ROOF_Y = 2.04
BED_FLOOR_Y = 1.06
BED_TOP_Y = 1.65
RACK_TOP_Y = 2.22
ARROW_PIVOT = (0.0, 2.22, -0.14)  # top visor reaches y = 2.22 + 0.43 = 2.650 m

# Atlas layout (2048 x 2048)
ATLAS = 2048
CELL = 256
GUTTER = 12


def hex3(s):
    return tuple(int(s[i:i + 2], 16) / 255.0 for i in (1, 3, 5))


WHITE = hex3("#F4F6F8")
PBOT_AMBER = hex3("#EB9E14")
PBOT_AMBER_HOT = hex3("#FFBA2C")
PBOT_NAVY = hex3("#14335C")
PORTLAND_GREEN = hex3("#226A3E")
BED_STEEL = hex3("#3A3E44")
BLACK_STEEL = hex3("#191C20")
CHROME = hex3("#E5E8EC")
GALV_STEEL = hex3("#9CA2A8")
DIAMOND_ALU = hex3("#BAC1C8")
RUBBER = hex3("#141517")
GRILLE_DARK = hex3("#101215")
CAB_VINYL = hex3("#282C32")
CONE_ORANGE = hex3("#F55210")
HIVIS_LIME = hex3("#C6F218")
WOOD_ASH = hex3("#B5864F")
COMPACTOR_RED = hex3("#BA2219")
ASPHALT_DARK = hex3("#24262A")
HEADLIGHT_WHITE = hex3("#EEF5FF")
TAILLIGHT_RED = hex3("#D41616")
REFLECT_WHITE = hex3("#F6F8FB")
DOT_RED = hex3("#CC1818")
BAG_KRAFT = hex3("#C6A678")

TMP_DIR = Path(tempfile.mkdtemp(prefix="v16_pbot_", dir="/tmp"))


# =============================================================================
# 2. 2048x2048 PBR ATLAS GENERATOR (Albedo, Normal, ORM, Emission + Glass RGBA)
# =============================================================================

def grid(h, w):
    return np.mgrid[0:h, 0:w].astype(np.float64) + 0.5


def smoothstep(a, b, x):
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def mix_rgb(img, col, mask):
    img += (np.array(col, dtype=np.float64) - img) * np.clip(mask, 0.0, 1.0)[..., None]


def seamless_noise(n, cells, seed):
    rng = np.random.default_rng(seed)
    g = rng.random((cells, cells))
    t = np.arange(n, dtype=np.float64) / n * cells
    i = t.astype(np.int64)
    f = t - i
    f = f * f * (3.0 - 2.0 * f)
    j = (i + 1) % cells
    a = g[np.ix_(i, i)] * (1.0 - f)[None] + g[np.ix_(i, j)] * f[None]
    b = g[np.ix_(j, i)] * (1.0 - f)[None] + g[np.ix_(j, j)] * f[None]
    return a * (1.0 - f)[:, None] + b * f[:, None]


def height_to_normal(height, strength=0.65, wrap=True):
    """Tangent-space OpenGL normal map (row 0 = top -> +dy is green-up)."""
    if wrap:
        dx = (np.roll(height, -1, axis=1) - np.roll(height, 1, axis=1)) * strength
        dy = (np.roll(height, -1, axis=0) - np.roll(height, 1, axis=0)) * strength
    else:
        dy_raw, dx_raw = np.gradient(height)
        dx = dx_raw * strength * 2.0
        dy = dy_raw * strength * 2.0
    nrm = np.dstack([-dx, dy, np.ones_like(height)])
    nrm /= np.linalg.norm(nrm, axis=2, keepdims=True) + 1e-8
    return np.clip(nrm * 0.5 + 0.5, 0.0, 1.0)


def draw_text(img, s, cx, cy, col, width=None, height=None, font=FONT_SANS, emit=None, glow=0.0):
    """2x supersampled anti-aliased text centered at (cx, cy)."""
    h, w, _ = img.shape
    k = 2
    m = raster_text(
        (h * k, w * k), s, cx * k, cy * k, font,
        width=width * k if width else None,
        height=height * k if height else None,
    )
    m = m.reshape(h, k, w, k).mean((1, 3))
    mix_rgb(img, col, m)
    if emit is not None and glow > 0.0:
        mix_rgb(emit, tuple(c * glow for c in col), m)


def draw_portland_seal(img, cx, cy, radius):
    """Crisp circular City of Portland municipal seal emblem (navy/gold rings, Mt. Hood, river, rose)."""
    h, w, _ = img.shape
    yy, xx = grid(h, w)
    dx, dy = (xx - cx) / radius, (yy - cy) / radius
    r = np.hypot(dx, dy)
    ang = np.arctan2(dy, dx)

    # Outer gold rim & deep navy banner ring
    mix_rgb(img, PBOT_AMBER, smoothstep(1.02, 0.98, r))
    mix_rgb(img, PBOT_NAVY, smoothstep(0.92, 0.89, r))
    # Subtle beaded ring dots around the navy band
    dots = (np.abs(r - 0.80) < 0.032) & (np.sin(ang * 24.0) > 0.55)
    mix_rgb(img, WHITE, dots.astype(np.float64) * 0.85)
    # Inner white sky disc
    mix_rgb(img, (0.90, 0.95, 0.99), smoothstep(0.69, 0.66, r))
    # Snow-capped Mount Hood silhouette
    in_disc = smoothstep(0.67, 0.65, r)
    peak_y = -0.34 + np.abs(dx) * 0.82
    mtn = in_disc * (dy > peak_y) * (dy < 0.14)
    mix_rgb(img, (0.34, 0.48, 0.62), mtn)
    snow = mtn * (dy < -0.02 + 0.06 * np.sin(dx * 22.0))
    mix_rgb(img, WHITE, snow)
    # Forested Oregon foothills
    hills = in_disc * (dy > 0.08 + 0.07 * np.sin(dx * 7.0)) * (dy < 0.34)
    mix_rgb(img, PORTLAND_GREEN, hills)
    # Willamette River band
    river = in_disc * (dy >= 0.32)
    mix_rgb(img, (0.14, 0.42, 0.72), river)
    # Portland Rose center emblem
    rose_r = np.hypot(dx, dy - 0.34)
    mix_rgb(img, DOT_RED, in_disc * smoothstep(0.18, 0.14, rose_r))
    mix_rgb(img, PBOT_AMBER_HOT, in_disc * smoothstep(0.07, 0.04, rose_r))
    # Inner gold divider ring
    ring = (np.abs(r - 0.67) < 0.028).astype(np.float64)
    mix_rgb(img, PBOT_AMBER, ring)


# Tile layout: top 3 rows of 8 x 256 px cells (y = 0 .. 768)
TILES = {
    # Row 0 (y = 0..256): vehicle paint & metals
    "white_paint":        (0, 0),
    "pbot_amber":         (1, 0),
    "pbot_navy":          (2, 0),
    "bed_interior_steel": (3, 0),
    "black_steel":        (4, 0),
    "chrome":             (5, 0),
    "galv_steel":         (6, 0),
    "diamond_plate":      (7, 0),
    # Row 1 (y = 256..512): rubber, mesh, interior, payload materials
    "rubber_tire":        (0, 1),
    "grille_mesh":        (1, 1),
    "cab_vinyl":          (2, 1),
    "cone_orange":        (3, 1),
    "hivis_lime":         (4, 1),
    "wood_handle":        (5, 1),
    "red_metal":          (6, 1),
    "asphalt_patch":      (7, 1),
    # Row 2 (y = 512..768): lights, safety tape, signage tiles
    "amber_led":          (0, 2),
    "headlight_lens":     (1, 2),
    "taillight_red":      (2, 2),
    "reflect_white":      (3, 2),
    "dot_tape":           (4, 2),
    "barricade_stripe":   (5, 2),
    "cold_patch_bag":     (6, 2),
    "dash_cluster":       (7, 2),
}

# High-resolution PBOT decals in bottom 1280 px (y = 768 .. 2048)
DECALS = {
    "door_livery":     (0,    768,  1024, 512),
    "tailgate_livery": (1024, 768,  1024, 512),
    "bed_side_livery": (0,    1280, 1536, 512),
    "plate_oregon":    (1536, 1280, 512,  256),
    "f550_badge":      (1536, 1536, 512,  256),
    "sign_work":       (0,    1792, 512,  256),
    "ford_emblem":     (512,  1792, 512,  256),
    "cab_stripe":      (1024, 1792, 1024, 256),
}


def build_tile(name):
    """Generates a single 256x256 PBR tile -> (albedo, normal, orm, emission)."""
    n = CELL
    yy, xx = grid(n, n)
    rng = np.random.default_rng(abs(hash(name)) % (2 ** 31))
    n_lo = seamless_noise(n, 6, 11 + abs(hash(name)) % 97)
    n_md = seamless_noise(n, 24, 31 + abs(hash(name)) % 97)
    n_hi = seamless_noise(n, 64, 71 + abs(hash(name)) % 97)

    alb = np.full((n, n, 3), 0.5, dtype=np.float64)
    h = np.zeros((n, n), dtype=np.float64)
    ao = np.ones((n, n), dtype=np.float64)
    ro = np.full((n, n), 0.45, dtype=np.float64)
    me = np.zeros((n, n), dtype=np.float64)
    emi = np.zeros((n, n, 3), dtype=np.float64)
    n_str = 0.55

    if name == "white_paint":
        alb[:] = WHITE
        alb *= (0.985 + 0.03 * n_lo)[..., None]
        h = 0.06 * n_hi
        ro[:] = 0.22 + 0.04 * (n_md - 0.5)
        n_str = 0.22
    elif name == "pbot_amber":
        alb[:] = PBOT_AMBER
        alb *= (0.98 + 0.04 * n_lo)[..., None]
        h = 0.06 * n_hi
        ro[:] = 0.24 + 0.04 * (n_md - 0.5)
        n_str = 0.22
    elif name == "pbot_navy":
        alb[:] = PBOT_NAVY
        alb *= (0.97 + 0.05 * n_lo)[..., None]
        h = 0.06 * n_hi
        ro[:] = 0.26 + 0.04 * (n_md - 0.5)
        n_str = 0.22
    elif name == "bed_interior_steel":
        # Weathered dark industrial steel dump bed with asphalt dust & bright scraped metal scratches
        alb[:] = BED_STEEL
        dust = smoothstep(0.45, 0.85, 0.65 * n_lo + 0.35 * n_md)
        mix_rgb(alb, (0.31, 0.30, 0.28), dust * 0.55)
        # Shovel / gravel drag scratches along the bed
        scratches = np.zeros((n, n), dtype=np.float64)
        for _ in range(55):
            y0 = rng.uniform(0, n)
            x0 = rng.uniform(0, n)
            ang = rng.uniform(-0.35, 0.35)
            length = rng.uniform(28, 120)
            w_sc = rng.uniform(0.9, 2.3)
            u = (xx - x0) * math.cos(ang) + (yy - y0) * math.sin(ang)
            v = -(xx - x0) * math.sin(ang) + (yy - y0) * math.cos(ang)
            sc = ((np.abs(u) < length * 0.5) & (np.abs(v) < w_sc)).astype(np.float64)
            scratches = np.maximum(scratches, sc * rng.uniform(0.45, 1.0))
        mix_rgb(alb, (0.64, 0.66, 0.68), scratches * 0.72)
        h = 0.22 * n_md + 0.14 * n_hi - 0.38 * scratches + 0.20 * dust * n_hi
        ro[:] = np.clip(0.56 + 0.28 * dust - 0.34 * scratches, 0.18, 0.92)
        me[:] = np.clip(0.28 - 0.22 * dust + 0.62 * scratches, 0.0, 0.92)
        ao[:] = np.clip(1.0 - 0.22 * scratches - 0.15 * dust, 0.6, 1.0)
        n_str = 0.85
    elif name == "black_steel":
        alb[:] = BLACK_STEEL
        alb *= (0.94 + 0.12 * n_md)[..., None]
        h = 0.16 * n_hi + 0.08 * n_md
        ro[:] = 0.42 + 0.08 * (n_md - 0.5)
        me[:] = 0.32
        n_str = 0.40
    elif name == "chrome":
        alb[:] = CHROME
        h = 0.02 * n_hi
        ro[:] = 0.09 + 0.02 * n_md
        me[:] = 1.0
        n_str = 0.12
    elif name == "galv_steel":
        streak = np.repeat(rng.random((n, 1)), n, axis=1)
        alb[:] = GALV_STEEL
        alb *= (0.93 + 0.10 * n_lo + 0.07 * (streak - 0.5))[..., None]
        h = 0.12 * streak + 0.18 * n_md
        ro[:] = np.clip(0.36 + 0.10 * (n_md - 0.5), 0.16, 0.60)
        me[:] = 0.88
        n_str = 0.45
    elif name == "diamond_plate":
        # Authentic raised 5-bar aluminum diamond tread plate
        alb[:] = DIAMOND_ALU
        alb *= (0.94 + 0.08 * n_lo)[..., None]
        cell_sz = 32.0
        gx = (xx % cell_sz) / cell_sz - 0.5
        gy = (yy % cell_sz) / cell_sz - 0.5
        parity = (((xx // cell_sz).astype(int) + (yy // cell_sz).astype(int)) % 2) == 0
        u = np.where(parity, (gx + gy) * 0.707, (gx - gy) * 0.707)
        v = np.where(parity, (-gx + gy) * 0.707, (gx + gy) * 0.707)
        lug = smoothstep(0.36, 0.24, np.abs(u)) * smoothstep(0.11, 0.05, np.abs(v))
        h = 0.75 * lug + 0.06 * n_hi
        alb *= (0.90 + 0.16 * lug)[..., None]
        ao[:] = 0.86 + 0.14 * lug
        ro[:] = 0.34 - 0.10 * lug
        me[:] = 0.86
        n_str = 1.15
    elif name == "rubber_tire":
        alb[:] = RUBBER
        # Ribbed tire tread & subtle sidewall molding grain
        rib = 0.5 + 0.5 * np.sin(yy * 2.0 * PI / 24.0)
        sipe = smoothstep(0.42, 0.58, np.sin((xx + yy * 0.5) * 2.0 * PI / 32.0))
        h = 0.38 * rib * (0.4 + 0.6 * sipe) + 0.14 * n_hi
        alb *= (0.86 + 0.20 * h)[..., None]
        ao[:] = 0.78 + 0.22 * h
        ro[:] = 0.84 + 0.08 * (n_md - 0.5)
        n_str = 0.90
    elif name == "grille_mesh":
        # Perforated honeycomb / automotive intake grille mesh
        alb[:] = GRILLE_DARK
        sx = (xx % 16.0) / 16.0 - 0.5
        sy = (yy % 16.0) / 16.0 - 0.5
        bar = np.maximum(smoothstep(0.32, 0.42, np.abs(sx)), smoothstep(0.30, 0.42, np.abs(sy)))
        h = 0.65 * bar + 0.05 * n_hi
        mix_rgb(alb, (0.20, 0.22, 0.25), bar * 0.75)
        ao[:] = 0.42 + 0.58 * bar
        ro[:] = 0.48
        me[:] = 0.35 * bar
        n_str = 1.10
    elif name == "cab_vinyl":
        alb[:] = CAB_VINYL
        pebble = np.abs(seamless_noise(n, 48, 91) - 0.5) * 2.0
        h = 0.32 * pebble + 0.10 * n_md
        alb *= (0.92 + 0.14 * pebble)[..., None]
        ro[:] = 0.62 + 0.06 * (n_md - 0.5)
        n_str = 0.65
    elif name == "cone_orange":
        alb[:] = CONE_ORANGE
        alb *= (0.96 + 0.06 * n_lo)[..., None]
        h = 0.12 * n_hi
        ro[:] = 0.34
        emi[:] = np.array(CONE_ORANGE) * 0.05
        n_str = 0.30
    elif name == "hivis_lime":
        alb[:] = HIVIS_LIME
        weave = 0.5 + 0.5 * np.sin(xx * PI / 3.0) * np.sin(yy * PI / 3.0)
        h = 0.24 * weave + 0.08 * n_md
        alb *= (0.94 + 0.10 * weave)[..., None]
        ro[:] = 0.72
        emi[:] = np.array(HIVIS_LIME) * 0.08
        n_str = 0.50
    elif name == "wood_handle":
        alb[:] = WOOD_ASH
        grain = 0.5 + 0.5 * np.sin(xx * 0.28 + 3.5 * n_lo)
        alb *= (0.86 + 0.24 * grain)[..., None]
        h = 0.22 * grain + 0.08 * n_hi
        ro[:] = 0.64 + 0.08 * (1.0 - grain)
        n_str = 0.45
    elif name == "red_metal":
        alb[:] = COMPACTOR_RED
        alb *= (0.95 + 0.08 * n_lo)[..., None]
        h = 0.08 * n_hi
        ro[:] = 0.30
        me[:] = 0.18
        n_str = 0.28
    elif name == "asphalt_patch":
        alb[:] = ASPHALT_DARK
        grit = seamless_noise(n, 72, 131)
        alb *= (0.72 + 0.50 * grit)[..., None]
        h = 0.65 * grit + 0.25 * n_md
        ao[:] = 0.72 + 0.28 * grit
        ro[:] = 0.90
        n_str = 1.15
    elif name == "amber_led":
        # Ribbed Fresnel optic glowing amber LED dome
        alb[:] = PBOT_AMBER_HOT
        flute = 0.5 + 0.5 * np.sin(xx * 2.0 * PI / 16.0)
        diode = np.exp(-(((xx % 32.0) - 16.0) ** 2 + ((yy % 32.0) - 16.0) ** 2) / 55.0)
        mix_rgb(alb, (1.0, 0.92, 0.62), diode * 0.65)
        h = 0.42 * flute + 0.20 * diode
        ro[:] = 0.14
        emi[:] = np.clip(np.array(PBOT_AMBER_HOT) * (0.78 + 0.22 * diode)[..., None], 0.0, 1.0)
        n_str = 0.75
    elif name == "headlight_lens":
        alb[:] = HEADLIGHT_WHITE
        d = np.hypot(xx - n * 0.5, yy - n * 0.5) / (n * 0.5)
        ring = np.exp(-((d - 0.55) / 0.12) ** 2)
        core = np.exp(-(d / 0.42) ** 2)
        mix_rgb(alb, (1.0, 1.0, 1.0), np.clip(core + 0.5 * ring, 0.0, 1.0))
        h = 0.28 * np.sin(xx * 2.0 * PI / 20.0) * (d > 0.45)
        ro[:] = 0.08
        me[:] = 0.12
        emi[:] = np.array(HEADLIGHT_WHITE) * (0.28 + 0.42 * core + 0.18 * ring)[..., None]
        n_str = 0.45
    elif name == "taillight_red":
        alb[:] = TAILLIGHT_RED
        diode = np.exp(-(((xx % 28.0) - 14.0) ** 2 + ((yy % 28.0) - 14.0) ** 2) / 40.0)
        mix_rgb(alb, (1.0, 0.42, 0.30), diode * 0.55)
        h = 0.35 * np.sin(yy * 2.0 * PI / 14.0)
        ro[:] = 0.12
        emi[:] = np.array(TAILLIGHT_RED) * (0.32 + 0.45 * diode)[..., None]
        n_str = 0.55
    elif name == "reflect_white":
        alb[:] = REFLECT_WHITE
        prism = 0.5 + 0.5 * np.sin((xx + yy) * PI / 6.0) * np.sin((xx - yy) * PI / 6.0)
        h = 0.28 * prism
        ro[:] = 0.18
        me[:] = 0.12
        emi[:] = np.array(REFLECT_WHITE) * 0.12
        n_str = 0.50
    elif name == "dot_tape":
        # Authentic red/white alternating DOT-C2 reflective conspicuity tape
        alb[:] = REFLECT_WHITE
        is_red = ((xx // 64).astype(int) % 2) == 0
        mix_rgb(alb, DOT_RED, is_red.astype(np.float64))
        border = (yy < 14) | (yy > n - 14)
        mix_rgb(alb, (0.78, 0.80, 0.83), border.astype(np.float64))
        prism = 0.5 + 0.5 * np.sin((xx + yy) * PI / 5.0) * np.sin((xx - yy) * PI / 5.0)
        h = 0.28 * prism
        ro[:] = 0.20
        me[:] = 0.10
        emi[:] = alb * 0.08
        n_str = 0.50
    elif name == "barricade_stripe":
        # Diagonal PBOT amber-orange & white hazard stripes
        alb[:] = REFLECT_WHITE
        diag = (((xx + yy) // 30.0).astype(int) % 2) == 0
        mix_rgb(alb, PBOT_AMBER, diag.astype(np.float64))
        ro[:] = 0.26
        emi[:] = alb * 0.05
        h = 0.10 * n_hi
        n_str = 0.25
    elif name == "cold_patch_bag":
        alb[:] = BAG_KRAFT
        alb *= (0.94 + 0.10 * n_lo)[..., None]
        mix_rgb(alb, PBOT_NAVY, ((yy > 58) & (yy < 198) & (xx > 22) & (xx < n - 22)).astype(np.float64) * 0.92)
        draw_text(alb, "COLD PATCH", n * 0.5, 102, PBOT_AMBER_HOT, width=n * 0.78, height=44, font=FONT_BLACK)
        draw_text(alb, "ASPHALT 50 LB", n * 0.5, 158, WHITE, width=n * 0.72, height=30, font=FONT_SANS)
        h = 0.24 * n_lo + 0.10 * n_hi
        ro[:] = 0.76
        n_str = 0.45
    elif name == "dash_cluster":
        alb[:] = (0.04, 0.045, 0.055)
        for cx, lbl in ((0.25, "RPM"), (0.75, "MPH")):
            d = np.hypot(xx - n * cx, yy - n * 0.50)
            ring = (np.abs(d - n * 0.18) < 3.5).astype(np.float64)
            mix_rgb(alb, (0.45, 0.75, 1.0), ring)
            mix_rgb(emi, (0.45, 0.75, 1.0), ring * 0.85)
            needle = (np.abs((yy - n * 0.50) + (xx - n * cx) * 0.6) < 2.2) & (d < n * 0.16) & (xx < n * cx)
            mix_rgb(alb, (1.0, 0.25, 0.10), needle.astype(np.float64))
            mix_rgb(emi, (1.0, 0.25, 0.10), needle.astype(np.float64) * 0.9)
            draw_text(alb, lbl, n * cx, n * 0.66, WHITE, width=42, height=18, emit=emi, glow=0.75)
        # Center Super Duty info screen
        scr = (np.abs(xx - n * 0.5) < 32) & (np.abs(yy - n * 0.48) < 42)
        mix_rgb(alb, (0.08, 0.22, 0.42), scr.astype(np.float64))
        mix_rgb(emi, (0.12, 0.34, 0.62), scr.astype(np.float64) * 0.7)
        draw_text(alb, "PTO", n * 0.5, n * 0.46, PBOT_AMBER_HOT, width=46, height=22, font=FONT_BLACK, emit=emi, glow=0.85)
        ro[:] = 0.20

    nrm = height_to_normal(h, strength=n_str, wrap=True)
    orm = np.dstack([ao, np.clip(ro, 0.04, 1.0), np.clip(me, 0.0, 1.0)])
    return np.clip(alb, 0.0, 1.0), nrm, orm, np.clip(emi, 0.0, 1.0)


def build_pbr_atlas():
    """Builds the 2048x2048 Albedo, Normal, ORM, and Emission arrays."""
    alb = np.ones((ATLAS, ATLAS, 3), dtype=np.float64) * np.array(WHITE)
    nrm = np.ones((ATLAS, ATLAS, 3), dtype=np.float64) * np.array((0.5, 0.5, 1.0))
    orm = np.ones((ATLAS, ATLAS, 3), dtype=np.float64) * np.array((1.0, 0.32, 0.0))
    emi = np.zeros((ATLAS, ATLAS, 3), dtype=np.float64)

    for key, (cx, cy) in TILES.items():
        t_alb, t_nrm, t_orm, t_emi = build_tile(key)
        ys, xs = slice(cy * CELL, (cy + 1) * CELL), slice(cx * CELL, (cx + 1) * CELL)
        alb[ys, xs] = t_alb
        nrm[ys, xs] = t_nrm
        orm[ys, xs] = t_orm
        emi[ys, xs] = t_emi

    def decal_slice(key, bg, ro=0.25, me=0.0):
        x0, y0, w, h = DECALS[key]
        a = alb[y0:y0 + h, x0:x0 + w]
        e = emi[y0:y0 + h, x0:x0 + w]
        o = orm[y0:y0 + h, x0:x0 + w]
        n_sl = nrm[y0:y0 + h, x0:x0 + w]
        a[:] = bg
        e[:] = 0.0
        o[:] = (1.0, ro, me)
        n_sl[:] = (0.5, 0.5, 1.0)
        return a, e, o, n_sl, w, h

    # 1. Door Livery (1024 x 512): crisp white + PBOT amber stripe + City of Portland seal + lettering
    a, e, o, n_sl, w, h = decal_slice("door_livery", WHITE, ro=0.24)
    yy, xx = grid(h, w)
    # Bold PBOT safety amber-yellow horizontal band + navy accent pinstripe
    mix_rgb(a, PBOT_AMBER, smoothstep(h * 0.62, h * 0.63, yy) * smoothstep(h * 0.82, h * 0.81, yy))
    mix_rgb(a, PBOT_NAVY, smoothstep(h * 0.59, h * 0.60, yy) * smoothstep(h * 0.62, h * 0.61, yy))
    mix_rgb(a, PBOT_NAVY, smoothstep(h * 0.82, h * 0.83, yy) * smoothstep(h * 0.85, h * 0.84, yy))
    # City of Portland seal on left of door
    draw_portland_seal(a, w * 0.20, h * 0.34, h * 0.22)
    # Bold PBOT wordmark & bureau subtitle
    draw_text(a, "PBOT", w * 0.62, h * 0.26, PBOT_NAVY, width=w * 0.52, height=h * 0.24, font=FONT_BLACK)
    draw_text(a, "PORTLAND BUREAU OF", w * 0.62, h * 0.43, PBOT_NAVY, width=w * 0.56, height=h * 0.085, font=FONT_SANS)
    draw_text(a, "TRANSPORTATION", w * 0.62, h * 0.52, PBOT_NAVY, width=w * 0.52, height=h * 0.085, font=FONT_SANS)
    draw_text(a, "STREET MAINTENANCE   UNIT 418", w * 0.50, h * 0.72, PBOT_NAVY, width=w * 0.82, height=h * 0.11, font=FONT_BLACK)
    # Subtle lower road film
    road_film = smoothstep(h * 0.84, h * 1.0, yy) * 0.14
    a *= (1.0 - road_film)[..., None]

    # 2. Dump Bed Side Livery (1536 x 512): municipal white, PBOT amber band, lettering, DOT tape & light weathering
    a, e, o, n_sl, w, h = decal_slice("bed_side_livery", WHITE, ro=0.28)
    yy, xx = grid(h, w)
    # Bold PBOT amber-yellow lower livery band with crisp angled forward slash
    slash = smoothstep(w * 0.14, w * 0.15, xx + (h - yy) * 0.45)
    mix_rgb(a, PBOT_AMBER, smoothstep(h * 0.56, h * 0.57, yy) * smoothstep(h * 0.84, h * 0.83, yy) * slash)
    mix_rgb(a, PBOT_NAVY, smoothstep(h * 0.53, h * 0.54, yy) * smoothstep(h * 0.56, h * 0.55, yy) * slash)
    # City of Portland seal + PBOT banner
    draw_portland_seal(a, w * 0.11, h * 0.34, h * 0.21)
    draw_text(a, "PBOT", w * 0.33, h * 0.31, PBOT_NAVY, width=w * 0.26, height=h * 0.30, font=FONT_BLACK)
    draw_text(a, "PORTLAND BUREAU OF", w * 0.71, h * 0.24, PBOT_NAVY, width=w * 0.48, height=h * 0.12, font=FONT_BLACK)
    draw_text(a, "TRANSPORTATION", w * 0.71, h * 0.41, PBOT_NAVY, width=w * 0.44, height=h * 0.12, font=FONT_BLACK)
    draw_text(a, "STREET MAINTENANCE DIVISION", w * 0.55, h * 0.70, PBOT_NAVY, width=w * 0.64, height=h * 0.14, font=FONT_BLACK)
    # Red/white DOT reflective conspicuity strip along bottom sill
    in_dot = (yy >= h * 0.88) & (yy <= h * 0.97)
    dot_red = in_dot & (((xx // 96).astype(int) % 2) == 0)
    dot_wht = in_dot & (((xx // 96).astype(int) % 2) == 1)
    mix_rgb(a, DOT_RED, dot_red.astype(np.float64))
    mix_rgb(a, REFLECT_WHITE, dot_wht.astype(np.float64))
    mix_rgb(e, DOT_RED, dot_red.astype(np.float64) * 0.08)
    mix_rgb(e, REFLECT_WHITE, dot_wht.astype(np.float64) * 0.08)
    # Realistic light asphalt dust & minor scuffs along lower third
    dust_noise = seamless_noise(512, 16, 203)
    dust_tile = np.tile(dust_noise, (1, 3))
    dust_mask = smoothstep(h * 0.68, h * 1.0, yy) * (0.14 + 0.16 * dust_tile)
    mix_rgb(a, (0.34, 0.33, 0.31), dust_mask)
    o[..., 1] = np.clip(0.28 + 0.42 * dust_mask, 0.18, 0.85)

    # 3. Rear Tailgate Livery (1024 x 512): PBOT amber/navy safety chevrons + STAY BACK 100 FT
    a, e, o, n_sl, w, h = decal_slice("tailgate_livery", WHITE, ro=0.30)
    yy, xx = grid(h, w)
    # Inverted V chevron pattern across full tailgate
    v_coord = np.abs(xx - w * 0.5) + yy * 0.95
    is_amber = ((v_coord // 64.0).astype(int) % 2) == 0
    mix_rgb(a, PBOT_AMBER, is_amber.astype(np.float64))
    mix_rgb(a, PBOT_NAVY, (~is_amber).astype(np.float64))
    # Clean central white placard box for readable stencil lettering
    box_m = (np.abs(xx - w * 0.5) < w * 0.34) & (np.abs(yy - h * 0.46) < h * 0.28)
    border_m = (np.abs(xx - w * 0.5) < w * 0.355) & (np.abs(yy - h * 0.46) < h * 0.305) & (~box_m)
    mix_rgb(a, PBOT_NAVY, border_m.astype(np.float64))
    mix_rgb(a, WHITE, box_m.astype(np.float64))
    draw_text(a, "PBOT", w * 0.5, h * 0.33, PBOT_NAVY, width=w * 0.42, height=h * 0.20, font=FONT_BLACK)
    draw_text(a, "STAY BACK 100 FT", w * 0.5, h * 0.58, DOT_RED, width=w * 0.58, height=h * 0.13, font=FONT_BLACK)
    # DOT conspicuity strip along bottom tailgate edge
    in_dot = (yy >= h * 0.87) & (yy <= h * 0.96)
    mix_rgb(a, DOT_RED, (in_dot & (((xx // 64).astype(int) % 2) == 0)).astype(np.float64))
    mix_rgb(a, REFLECT_WHITE, (in_dot & (((xx // 64).astype(int) % 2) == 1)).astype(np.float64))
    # Dust weathering along tailgate bottom
    mix_rgb(a, (0.30, 0.29, 0.28), smoothstep(h * 0.72, h * 1.0, yy) * 0.22)

    # 4. Oregon Publicly Owned License Plate (512 x 256)
    a, e, o, n_sl, w, h = decal_slice("plate_oregon", (0.76, 0.86, 0.93), ro=0.30)
    yy, xx = grid(h, w)
    ridge = h * (0.62 - 0.10 * np.abs(np.sin(xx / w * 8.0)) - 0.11 * np.exp(-((xx / w - 0.5) / 0.18) ** 2))
    mix_rgb(a, (0.56, 0.71, 0.82), (yy > ridge).astype(np.float64))
    tree = (np.abs(xx - w * 0.5) < (yy - h * 0.18) * 0.24) & (yy > h * 0.18) & (yy < h * 0.82)
    mix_rgb(a, PORTLAND_GREEN, tree.astype(np.float64) * 0.55)
    draw_text(a, "OREGON", w * 0.5, h * 0.15, PBOT_NAVY, width=w * 0.36, height=h * 0.15, font=FONT_SANS)
    draw_text(a, "E 27409", w * 0.5, h * 0.54, (0.04, 0.08, 0.22), width=w * 0.84, height=h * 0.46, font=FONT_BLACK)
    draw_text(a, "PUBLICLY OWNED", w * 0.5, h * 0.89, PBOT_NAVY, width=w * 0.54, height=h * 0.11, font=FONT_SANS)

    # 5. F-550 Super Duty Side Fender Badge (512 x 256)
    a, e, o, n_sl, w, h = decal_slice("f550_badge", BLACK_STEEL, ro=0.22, me=0.65)
    yy, xx = grid(h, w)
    rim = (xx < 14) | (xx > w - 14) | (yy < 14) | (yy > h - 14)
    mix_rgb(a, CHROME, rim.astype(np.float64))
    draw_text(a, "F-550", w * 0.5, h * 0.38, CHROME, width=w * 0.78, height=h * 0.44, font=FONT_BLACK)
    draw_text(a, "SUPER DUTY", w * 0.5, h * 0.78, PBOT_AMBER, width=w * 0.74, height=h * 0.20, font=FONT_SANS)

    # 6. Stowed Orange Road Work Sign (512 x 256)
    a, e, o, n_sl, w, h = decal_slice("sign_work", CONE_ORANGE, ro=0.35)
    yy, xx = grid(h, w)
    border = (xx < 16) | (xx > w - 16) | (yy < 16) | (yy > h - 16)
    mix_rgb(a, BLACK_STEEL, border.astype(np.float64))
    draw_text(a, "ROAD WORK", w * 0.5, h * 0.34, BLACK_STEEL, width=w * 0.82, height=h * 0.32, font=FONT_BLACK)
    draw_text(a, "AHEAD", w * 0.5, h * 0.70, BLACK_STEEL, width=w * 0.54, height=h * 0.30, font=FONT_BLACK)

    # 7. Front Grille Oval Emblem (512 x 256)
    a, e, o, n_sl, w, h = decal_slice("ford_emblem", PBOT_NAVY, ro=0.16, me=0.35)
    yy, xx = grid(h, w)
    ov = np.hypot((xx - w * 0.5) / (w * 0.46), (yy - h * 0.5) / (h * 0.42))
    mix_rgb(a, CHROME, ((ov > 0.84) & (ov < 0.98)).astype(np.float64))
    draw_text(a, "SUPER DUTY", w * 0.5, h * 0.50, CHROME, width=w * 0.72, height=h * 0.30, font=FONT_BLACK)

    # 8. Continuous PBOT Cab/Fender Accent Stripe (1024 x 256)
    a, e, o, n_sl, w, h = decal_slice("cab_stripe", WHITE, ro=0.24)
    yy, xx = grid(h, w)
    mix_rgb(a, PBOT_NAVY, ((yy > h * 0.22) & (yy < h * 0.30)).astype(np.float64))
    mix_rgb(a, PBOT_AMBER, ((yy >= h * 0.30) & (yy <= h * 0.72)).astype(np.float64))
    mix_rgb(a, PBOT_NAVY, ((yy > h * 0.72) & (yy < h * 0.80)).astype(np.float64))

    return np.clip(alb, 0.0, 1.0), np.clip(nrm, 0.0, 1.0), np.clip(orm, 0.0, 1.0), np.clip(emi, 0.0, 1.0)


def build_glass_rgba():
    """256x256 tinted automotive glass (Alpha ~0.35) with ceramic frit border and soft sky sheen."""
    n = 256
    yy, xx = grid(n, n)
    u, v = xx / n, 1.0 - yy / n
    d = u * 0.82 - v * 0.52
    sheen = (
        0.95 * smoothstep(-0.04, 0.05, d) * smoothstep(0.24, 0.15, d)
        + 0.45 * smoothstep(0.29, 0.33, d) * smoothstep(0.39, 0.35, d)
    ) * (0.35 + 0.65 * v)
    edge = smoothstep(0.032, 0.010, np.minimum(np.minimum(u, 1.0 - u), np.minimum(v, 1.0 - v)))
    rgba = np.ones((n, n, 4), dtype=np.float64) * np.array((0.12, 0.20, 0.22, 0.33))
    rgba[..., :3] += (np.array((0.86, 0.93, 0.98)) - rgba[..., :3]) * (sheen * 0.85)[..., None]
    rgba[..., 3] += 0.06 * sheen
    rgba[..., :3] *= (1.0 - 0.88 * edge)[..., None]
    rgba[..., 3] = np.maximum(rgba[..., 3], 0.78 * edge)
    return np.clip(rgba, 0.0, 1.0)


def pack_png(name, arr, non_color=False, has_alpha=False):
    """Blender 5.3 safe image packer: write PNG to disk -> reload -> pack so nothing embeds black."""
    path = TMP_DIR / f"{name}.png"
    h, w, ch = arr.shape
    gen = bpy.data.images.new(name + "_gen", width=w, height=h, alpha=has_alpha)
    if has_alpha:
        gen.alpha_mode = "CHANNEL_PACKED"
        px = np.flipud(np.clip(arr, 0.0, 1.0)).astype(np.float32)
    else:
        px = np.ones((h, w, 4), dtype=np.float32)
        px[..., :3] = np.flipud(np.clip(arr, 0.0, 1.0))
    gen.pixels.foreach_set(px.ravel())
    gen.update()
    gen.filepath_raw = str(path)
    gen.file_format = "PNG"
    gen.save()
    bpy.data.images.remove(gen)

    img = bpy.data.images.load(str(path))
    img.name = name
    if has_alpha:
        img.alpha_mode = "CHANNEL_PACKED"
    if non_color:
        img.colorspace_settings.name = "Non-Color"
    img.pack()
    return img


def build_materials():
    """Creates PBOT_Atlas_Mat (2048x2048 Albedo+Normal+ORM+Emission) and PBOT_TintedGlass."""
    alb, nrm, orm, emi = build_pbr_atlas()
    img_alb = pack_png("v16_pbot_albedo", alb, non_color=False)
    img_nrm = pack_png("v16_pbot_normal", nrm, non_color=True)
    img_orm = pack_png("v16_pbot_orm", orm, non_color=True)
    img_emi = pack_png("v16_pbot_emission", emi, non_color=False)
    img_glass = pack_png("v16_pbot_glass", build_glass_rgba(), non_color=False, has_alpha=True)

    # 1. Main PBR Atlas Material
    m_body = bpy.data.materials.new("PBOT_Atlas_Mat")
    m_body.use_nodes = True
    m_body.use_backface_culling = True
    nt = m_body.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    def add_tex(img):
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = img
        return t

    t_alb = add_tex(img_alb)
    nt.links.new(t_alb.outputs["Color"], bsdf.inputs["Base Color"])

    t_orm = add_tex(img_orm)
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(t_orm.outputs["Color"], sep.inputs["Color"])
    nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
    nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])

    # Wire Red channel (AO) into glTF Material Output Occlusion socket
    grp = bpy.data.node_groups.new("glTF Material Output", "ShaderNodeTree")
    grp.interface.new_socket("Occlusion", in_out="INPUT", socket_type="NodeSocketFloat")
    g_node = nt.nodes.new("ShaderNodeGroup")
    g_node.node_tree = grp
    nt.links.new(sep.outputs["Red"], g_node.inputs["Occlusion"])

    t_nrm = add_tex(img_nrm)
    nm = nt.nodes.new("ShaderNodeNormalMap")
    nm.inputs["Strength"].default_value = 0.85
    nt.links.new(t_nrm.outputs["Color"], nm.inputs["Color"])
    nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])

    t_emi = add_tex(img_emi)
    nt.links.new(t_emi.outputs["Color"], bsdf.inputs["Emission Color"])
    bsdf.inputs["Emission Strength"].default_value = 2.8

    # 2. Transparent Tinted Automotive Glass (Alpha ~0.35, Roughness 0.06)
    m_glass = bpy.data.materials.new("PBOT_TintedGlass")
    m_glass.use_nodes = True
    m_glass.surface_render_method = "BLENDED"
    m_glass.use_backface_culling = False
    ntg = m_glass.node_tree
    ntg.nodes.clear()
    out_g = ntg.nodes.new("ShaderNodeOutputMaterial")
    bsdf_g = ntg.nodes.new("ShaderNodeBsdfPrincipled")
    ntg.links.new(bsdf_g.outputs["BSDF"], out_g.inputs["Surface"])
    t_g = ntg.nodes.new("ShaderNodeTexImage")
    t_g.image = img_glass
    ntg.links.new(t_g.outputs["Color"], bsdf_g.inputs["Base Color"])
    ntg.links.new(t_g.outputs["Alpha"], bsdf_g.inputs["Alpha"])
    bsdf_g.inputs["Roughness"].default_value = 0.06
    bsdf_g.inputs["Metallic"].default_value = 0.0
    if "IOR" in bsdf_g.inputs:
        bsdf_g.inputs["IOR"].default_value = 1.52

    return {"atlas": m_body, "glass": m_glass}


# =============================================================================
# 3. GODOT-SPACE SCULPTING MESH BUILDER
# =============================================================================

def rot(ax, deg):
    return Matrix.Rotation(math.radians(deg), 4, ax)


class Mesh:
    """Authors geometry in Godot Y-up (-Z forward) coordinates and exports clean BMesh objects."""

    def __init__(self, name, pivot=(0.0, 0.0, 0.0)):
        self.name = name
        self.pivot = Vector(pivot)
        self.v, self.f, self.uv, self.m = [], [], [], []
        self.mats = []
        self.xf = Matrix.Identity(4)

    def _mi(self, mat_key):
        if mat_key not in self.mats:
            self.mats.append(mat_key)
        return self.mats.index(mat_key)

    def face(self, pts, uvs, mat_key="atlas", facing=None):
        p = [self.xf @ Vector(q) for q in pts]
        if len(p) < 3:
            return
        if facing is not None:
            n = (p[1] - p[0]).cross(p[2] - p[0])
            if n.length < 1e-10 and len(p) >= 4:
                n = (p[2] - p[0]).cross(p[3] - p[0])
            f_dir = self.xf.to_3x3() @ Vector(facing)
            if n.length > 1e-10 and n.dot(f_dir) < 0.0:
                p = p[::-1]
                uvs = list(uvs)[::-1]
        i = len(self.v)
        self.v.extend(p)
        self.f.append(list(range(i, i + len(p))))
        self.uv.append(list(uvs))
        self.m.append(self._mi(mat_key))

    def sw(self, pts, key, facing=None, tile_m=0.55):
        """Polygon mapped cleanly into a 256x256 tile cell in the 2048 atlas."""
        cx, cy = TILES[key]
        x0 = cx * CELL + GUTTER
        y0 = cy * CELL + GUTTER
        span = CELL - 2 * GUTTER
        p = [Vector(q) for q in pts]
        n = Vector((0.0, 0.0, 0.0))
        for i in range(len(p)):
            n += p[i].cross(p[(i + 1) % len(p)])
        ax = max(range(3), key=lambda k: abs(n[k]))
        iu, iv = ((2, 1), (0, 2), (0, 1))[ax]
        q = np.array([(pt[iu], pt[iv]) for pt in p], dtype=np.float64)
        q = (q - q.min(0)) / max(tile_m, 1e-5)
        mx = np.maximum(1.0, q.max(0))
        q = q / mx
        uvs = [((x0 + u * span) / ATLAS, 1.0 - (y0 + (1.0 - v) * span) / ATLAS) for u, v in q]
        self.face(pts, uvs, "atlas", facing)

    def sw_uv(self, pts, key, coords, facing=None):
        """Polygon with explicit [0, 1] UVs inside a 256x256 tile cell."""
        cx, cy = TILES[key]
        x0 = cx * CELL + GUTTER
        y0 = cy * CELL + GUTTER
        span = CELL - 2 * GUTTER
        uvs = [((x0 + u * span) / ATLAS, 1.0 - (y0 + (1.0 - v) * span) / ATLAS) for u, v in coords]
        self.face(pts, uvs, "atlas", facing)

    def decal(self, pts, key, facing=None):
        """Quad ordered [bottom-left, bottom-right, top-right, top-left] as read."""
        x, y, w, h = DECALS[key]
        u0 = (x + 2.0) / ATLAS
        u1 = (x + w - 2.0) / ATLAS
        v0 = 1.0 - (y + h - 2.0) / ATLAS
        v1 = 1.0 - (y + 2.0) / ATLAS
        self.face(pts, [(u0, v0), (u1, v0), (u1, v1), (u0, v1)], "atlas", facing)

    def glass(self, pts, facing, u_span=(0.0, 1.0), v_span=(0.0, 1.0)):
        u0, u1 = u_span
        v0, v1 = v_span
        uvs = [(u0, v0), (u1, v0), (u1, v1), (u0, v1)][:len(pts)]
        self.face(pts, uvs, "glass", facing)

    def box(self, lo, hi, key, skip="", keys=None, tile_m=0.55):
        keys = keys or {}
        lo, hi = Vector(lo), Vector(hi)
        for ax in range(3):
            for s in (-1, 1):
                nm = ("-" if s < 0 else "+") + "xyz"[ax]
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
                self.sw(pts, keys.get(nm, key), f, tile_m=tile_m)

    def bevel_box(self, lo, hi, key, q=0.015, tile_m=0.55):
        """Chamfered solid box via convex hull (clean automotive fillets, zero sharp razor edges)."""
        lo, hi = Vector(lo), Vector(hi)
        c = (lo + hi) * 0.5
        h = (hi - lo) * 0.5
        qx = min(q, h.x * 0.45)
        qy = min(q, h.y * 0.45)
        qz = min(q, h.z * 0.45)
        tmp = bmesh.new()
        for sx in (-1, 1):
            for sy in (-1, 1):
                for sz in (-1, 1):
                    for dx, dy, dz in ((qx, qy, 0.0), (qx, 0.0, qz), (0.0, qy, qz)):
                        tmp.verts.new((c.x + sx * (h.x - dx), c.y + sy * (h.y - dy), c.z + sz * (h.z - dz)))
        bmesh.ops.convex_hull(tmp, input=tmp.verts[:])
        bmesh.ops.dissolve_limit(tmp, angle_limit=0.01, verts=tmp.verts[:], edges=tmp.edges[:])
        bmesh.ops.recalc_face_normals(tmp, faces=tmp.faces[:])
        for f in tmp.faces:
            self.sw([tuple(v.co) for v in f.verts], key, tuple(f.normal), tile_m=tile_m)
        tmp.free()

    def loft(self, stations, key, closed=False, cap_start=False, cap_end=False, flip=False, tile_m=0.65):
        """Lofts a smooth quad mesh across a list of cross-section rings (each ring = list of 3D pts)."""
        n_st = len(stations)
        n_pt = len(stations[0])
        for i in range(n_st - 1):
            A, B = stations[i], stations[i + 1]
            m = n_pt if closed else n_pt - 1
            for j in range(m):
                k = (j + 1) % n_pt
                q = [A[j], A[k], B[k], B[j]]
                if flip:
                    q = q[::-1]
                self.sw(q, key, tile_m=tile_m)
        if cap_start:
            ring = stations[0][::-1] if not flip else stations[0]
            self.sw(ring, key, tile_m=tile_m)
        if cap_end:
            ring = stations[-1] if not flip else stations[-1][::-1]
            self.sw(ring, key, tile_m=tile_m)

    def cyl(self, p0, p1, r0, r1=None, key="black_steel", segs=10, caps=True, tile_m=0.50):
        """Cylinder or tapered frustum from p0 (radius r0) to p1 (radius r1)."""
        if r1 is None:
            r1 = r0
        p0, p1 = Vector(p0), Vector(p1)
        axis = p1 - p0
        if axis.length < 1e-7:
            return
        d = axis.normalized()
        up = d.orthogonal().normalized()
        side = d.cross(up).normalized()
        ring0, ring1 = [], []
        for k in range(segs):
            t = 2.0 * PI * k / segs
            radial = up * math.cos(t) + side * math.sin(t)
            ring0.append(p0 + radial * r0)
            ring1.append(p1 + radial * r1)
        mid = (p0 + p1) * 0.5
        for k in range(segs):
            j = (k + 1) % segs
            q = [ring0[k], ring0[j], ring1[j], ring1[k]]
            fc = sum(q, Vector()) * 0.25 - mid
            self.sw(q, key, fc, tile_m=tile_m)
        if caps:
            if r0 > 1e-5:
                self.sw(ring0, key, -d, tile_m=tile_m)
            if r1 > 1e-5:
                self.sw(ring1, key, d, tile_m=tile_m)

    def tube(self, pts, r, key, segs=6, caps=True, closed=False, tile_m=0.45):
        """Sweeps a circular tube along a 3D polyline."""
        p = [Vector(q) for q in pts]
        n = len(p)
        rings = []
        up = None
        for i in range(n):
            a = p[(i - 1) % n] if (closed or i > 0) else p[i]
            b = p[(i + 1) % n] if (closed or i < n - 1) else p[i]
            d = (b - a).normalized()
            if up is None:
                up = d.orthogonal().normalized()
            else:
                up = up - d * up.dot(d)
                up = up.normalized() if up.length > 1e-6 else d.orthogonal().normalized()
            w = d.cross(up).normalized()
            k_miter = 1.0
            if closed or (0 < i < n - 1):
                ang = (p[i] - a).angle(b - p[i], 0.0)
                k_miter = 1.0 / max(0.62, math.cos(ang * 0.5))
            rings.append([
                p[i] + (up * math.cos(t) + w * math.sin(t)) * (r * k_miter)
                for t in (2.0 * PI * j / segs for j in range(segs))
            ])
        count = n if closed else n - 1
        for i in range(count):
            A, B = rings[i], rings[(i + 1) % n]
            mid = (p[i] + p[(i + 1) % n]) * 0.5
            for j in range(segs):
                k = (j + 1) % segs
                q = [A[j], A[k], B[k], B[j]]
                self.sw(q, key, sum(q, Vector()) * 0.25 - mid, tile_m=tile_m)
        if caps and not closed:
            self.sw(rings[0], key, p[0] - p[1], tile_m=tile_m)
            self.sw(rings[-1], key, p[-1] - p[-2], tile_m=tile_m)

    def lathe_x(self, prof, segs, key_of, side=1, phase=-PI * 0.5, tile_m=0.50):
        """Revolves [(x, r)] profile around X axis; phase=-PI/2 places sample 0 exactly at y=-r."""
        for i in range(len(prof) - 1):
            (x0, r0), (x1, r1) = prof[i], prof[i + 1]
            key = key_of(i)
            for j in range(segs):
                a = phase + 2.0 * PI * j / segs
                b = phase + 2.0 * PI * (j + 1) / segs
                q = [
                    (x0 * side, r0 * math.sin(a), r0 * math.cos(a)),
                    (x0 * side, r0 * math.sin(b), r0 * math.cos(b)),
                    (x1 * side, r1 * math.sin(b), r1 * math.cos(b)),
                    (x1 * side, r1 * math.sin(a), r1 * math.cos(a)),
                ]
                if r0 < 1e-6 and r1 < 1e-6:
                    continue
                if r0 < 1e-6:
                    q = [q[0], q[2], q[3]]
                elif r1 < 1e-6:
                    q = [q[0], q[1], q[2]]
                m = 0.5 * (a + b)
                dx, dr = x1 - x0, r1 - r0
                self.sw(q, key, (-dr * side, dx * math.sin(m), dx * math.cos(m)), tile_m=tile_m)

    def tris(self):
        return sum(max(0, len(f) - 2) for f in self.f)

    def finish(self, mats, parent_obj, parent_world_pivot=(0.0, 0.0, 0.0)):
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
        for mk in self.mats:
            me.materials.append(mats[mk])
        ob = bpy.data.objects.new(self.name, me)
        rel_pivot = self.pivot - Vector(parent_world_pivot)
        ob.location = G2B @ rel_pivot
        ob.parent = parent_obj
        bpy.context.scene.collection.objects.link(ob)
        return ob


# =============================================================================
# 4. GEOMETRY EMITTERS
# =============================================================================

# --- 4A. Commercial 19.5" Wheels (Single Front, Dual-Profile Rear) -----------

def emit_wheel(side, dual):
    """Heavy-duty 19.5" F-550 commercial wheel: sculpted tire + 3D tread lugs, 10-lug steel rim, hub & drum."""
    def go(b):
        b.xf = Matrix.Translation(b.pivot)
        segs = 18
        r_crown = WHEEL_R          # 0.440 exact contact radius (tread blocks sit flush to 0.440!)
        r_carcass = WHEEL_R - 0.010
        r_rim = 0.258              # 19.5" rim ~0.248-0.258 m radius

        if not dual:
            # Single wide front commercial steer tire (width 0.25 m)
            prof = [
                (-0.145, 0.165),   # inboard brake rotor/drum face
                (-0.125, 0.215),   # drum outer edge
                (-0.125, r_rim),   # inner rim bead
                (-0.128, r_carcass - 0.030),
                (-0.102, r_carcass),
                (0.102, r_carcass),
                (0.128, r_carcass - 0.030),
                (0.125, r_rim),    # outer tire bead
                (0.112, r_rim - 0.012),  # steel rim lip
                (0.088, 0.228),    # rim dish drop
                (0.106, 0.150),    # lug mounting ring
                (0.106, 0.095),    # hub collar
                (0.142, 0.088),    # protruding front 4x4 locking hub cap
                (0.148, 0.0),
            ]
            keys = [
                "black_steel", "black_steel", "rubber_tire", "rubber_tire",
                "rubber_tire", "rubber_tire", "rubber_tire", "galv_steel",
                "galv_steel", "galv_steel", "galv_steel", "chrome", "chrome",
            ]
            tread_spans = [(-0.096, 0.096)]
            lug_x = 0.106
            hole_x_base = 0.094
        else:
            # Dual-profile F-550 rear commercial tires (outer + inboard twin tire + deep-dish steel rim)
            prof = [
                (-0.310, 0.175),   # inboard brake drum
                (-0.290, 0.220),
                (-0.290, r_rim),   # inner tire inboard sidewall
                (-0.295, r_carcass - 0.028),
                (-0.272, r_carcass),
                (-0.098, r_carcass),
                (-0.078, r_carcass - 0.028),
                (-0.078, r_rim + 0.010),  # gap between dual tires
                (-0.042, r_rim + 0.010),
                (-0.042, r_carcass - 0.028),
                (-0.018, r_carcass),
                (0.156, r_carcass),
                (0.178, r_carcass - 0.028),
                (0.174, r_rim),    # outer rim bead
                (0.158, r_rim - 0.014),  # deep-dish dually outer lip
                (0.055, 0.205),    # deep inset steel dish wall
                (0.055, 0.142),    # lug circle flange
                (0.055, 0.098),    # axle hub collar
                (0.152, 0.092),    # heavy full-floating rear axle hub dome
                (0.158, 0.0),
            ]
            keys = [
                "black_steel", "black_steel", "rubber_tire", "rubber_tire",
                "rubber_tire", "rubber_tire", "rubber_tire", "black_steel",
                "rubber_tire", "rubber_tire", "rubber_tire", "rubber_tire",
                "rubber_tire", "galv_steel", "galv_steel", "galv_steel",
                "galv_steel", "chrome", "chrome",
            ]
            tread_spans = [(-0.266, -0.104), (-0.012, 0.150)]
            lug_x = 0.058
            hole_x_base = 0.088

        b.lathe_x(prof, segs, lambda i: keys[i], side=side, phase=-PI * 0.5, tile_m=0.45)

        # Sculpted 3D tire tread lug blocks reaching exact r = WHEEL_R (0.440) -> guarantees min_y == 0.000
        for x_lo, x_hi in tread_spans:
            for j in range(segs):
                a_mid = -PI * 0.5 + 2.0 * PI * j / segs
                da = (2.0 * PI / segs) * 0.34
                a0, a1 = a_mid - da, a_mid + da
                # Ensure sample j=0 touches y = -WHEEL_R exactly
                y0, z0 = r_crown * math.sin(a0), r_crown * math.cos(a0)
                y1, z1 = r_crown * math.sin(a1), r_crown * math.cos(a1)
                ym, zm = r_crown * math.sin(a_mid), r_crown * math.cos(a_mid)
                yi0, zi0 = r_carcass * math.sin(a0), r_carcass * math.cos(a0)
                yi1, zi1 = r_carcass * math.sin(a1), r_carcass * math.cos(a1)
                sx0, sx1 = x_lo * side, x_hi * side
                if sx0 > sx1:
                    sx0, sx1 = sx1, sx0
                # Crown outer face (split at bottom & top poles so y spans exact [0.000, 0.880])
                if j == 0 or j == segs // 2:
                    b.sw([(sx0, y0, z0), (sx1, y0, z0), (sx1, ym, zm), (sx0, ym, zm)], "rubber_tire", (0, ym, zm))
                    b.sw([(sx0, ym, zm), (sx1, ym, zm), (sx1, y1, z1), (sx0, y1, z1)], "rubber_tire", (0, ym, zm))
                else:
                    b.sw([(sx0, y0, z0), (sx1, y0, z0), (sx1, y1, z1), (sx0, y1, z1)], "rubber_tire", (0, ym, zm))
                # Leading and trailing tread groove walls
                b.sw([(sx0, yi0, zi0), (sx1, yi0, zi0), (sx1, y0, z0), (sx0, y0, z0)], "rubber_tire", (0, -math.cos(a0), math.sin(a0)))
                b.sw([(sx0, y1, z1), (sx1, y1, z1), (sx1, yi1, zi1), (sx0, yi1, zi1)], "rubber_tire", (0, math.cos(a1), -math.sin(a1)))

        # 10-lug commercial Ford F-550 chrome lug nuts (clearly show wheel rotation!)
        for k in range(10):
            a = 2.0 * PI * k / 10.0
            r_lug = 0.128
            y, z = r_lug * math.sin(a), r_lug * math.cos(a)
            p0 = (side * lug_x, y, z)
            p1 = (side * (lug_x + 0.026), y, z)
            b.cyl(p0, p1, 0.0135, 0.0125, "chrome", segs=6, caps=True)

        # 5 ventilation hand-hole recesses on steel wheel dish
        for k in range(5):
            a = 2.0 * PI * (k + 0.5) / 5.0
            pts = []
            for u, v in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                rr = 0.194 + 0.020 * v
                t = a + 0.14 * u
                bx = hole_x_base + (0.016 * v if dual else -0.004 * v)
                pts.append((side * bx, rr * math.sin(t), rr * math.cos(t)))
            b.sw(pts, "black_steel", (side, 0, 0))

        b.xf = Matrix.Identity(4)
    return go


# --- 4B. Sculpted Ford F-550 Super Duty Cab Exterior -------------------------

def emit_cab_exterior(b):
    """Sculpted F-550 Super Duty hood, twin-bar grille, quad headlights, steel bumper, arches, doors, roof & tow mirrors."""

    # 1. Lofted Super Duty Power-Dome Hood (8 longitudinal stations x 9 transverse pts)
    hood_xs = [-1.04, -0.94, -0.68, -0.42, 0.0, 0.42, 0.68, 0.94, 1.04]
    hood_stations = []
    z_samples = [-3.14, -3.09, -2.96, -2.74, -2.44, -2.12, -1.82]
    for idx, z in enumerate(z_samples):
        t = (z - (-3.14)) / ((-1.82) - (-3.14))  # 0 at nose, 1 at cowl
        # Nose drops gently into grille top; rises steadily to cowl
        base_y = 1.275 + 0.135 * (t ** 0.78) - (0.045 if idx == 0 else (0.014 if idx == 1 else 0.0))
        width_scale = 0.96 + 0.04 * smoothstep(0.0, 0.45, t)
        ring = []
        for x0 in hood_xs:
            x = x0 * width_scale
            ax = abs(x0)
            # Signature F-550 Super Duty center power-dome + crisp outer fender shoulders
            if ax < 0.44:
                dome = 0.052 * (1.0 - (ax / 0.44) ** 2 * 0.18) * (0.55 + 0.45 * t)
            elif ax < 0.72:
                dome = 0.018 * (1.0 - (ax - 0.44) / 0.28)
            elif ax < 0.96:
                dome = -0.012
            else:
                dome = -0.055
            # Slight nose brow round-off on z
            z_curve = z + 0.055 * (ax / 1.04) ** 2.4 * (1.0 - 0.72 * t)
            ring.append((x, base_y + dome, z_curve))
        hood_stations.append(ring)
    b.loft(hood_stations, "white_paint", closed=False, flip=True, tile_m=0.80)

    # Hood front brow fascia strip rolling into grille top
    front_ring = hood_stations[0]
    lower_brow = [(p[0] * 0.99, p[1] - 0.042, p[2] - 0.008) for p in front_ring]
    b.loft([lower_brow, front_ring], "white_paint", closed=False, flip=True, tile_m=0.60)

    # Black recessed wiper cowl panel between hood & windshield base
    b.bevel_box((-0.98, 1.33, -1.83), (0.98, 1.40, -1.68), "black_steel", q=0.012)

    # 2. Iconic F-550 Super Duty Twin-Bar Front Grille & Stacked Quad Headlights
    # Recessed dark honeycomb grille backing
    b.box((-0.70, 0.79, -3.05), (0.70, 1.27, -2.96), "grille_mesh", skip="+z", tile_m=0.35)
    # Outer sculpted chrome Super Duty grille surround frame (top, bottom, left, right C-clamps)
    b.bevel_box((-0.72, 1.22, -3.145), (0.72, 1.285, -3.04), "chrome", q=0.014)
    b.bevel_box((-0.72, 0.785, -3.145), (0.72, 0.845, -3.04), "chrome", q=0.014)
    for s in (-1, 1):
        b.bevel_box((min(s * 0.65, s * 0.73), 0.79, -3.145), (max(s * 0.65, s * 0.73), 1.285, -3.04), "chrome", q=0.014)
        # Inner black mesh vertical strut ribs
        b.box((min(s * 0.34, s * 0.37), 0.84, -3.09), (max(s * 0.34, s * 0.37), 1.23, -3.03), "black_steel")
    # Twin bold horizontal chamfered Super Duty chrome bars
    b.bevel_box((-0.68, 1.095, -3.158), (0.68, 1.158, -3.05), "chrome", q=0.014)
    b.bevel_box((-0.68, 0.922, -3.158), (0.68, 0.985, -3.05), "chrome", q=0.014)
    # Center grille oval emblem housing + decal
    b.bevel_box((-0.145, 0.985, -3.168), (0.145, 1.095, -3.08), "chrome", q=0.014)
    b.decal([(-0.13, 0.998, -3.171), (0.13, 0.998, -3.171), (0.13, 1.082, -3.171), (-0.13, 1.082, -3.171)], "ford_emblem", (0, 0, -1))

    # Stacked Quad Headlights (left & right) + outer amber C-clamp DRLs
    for s in (-1, 1):
        x_in, x_out = sorted((s * 0.72, s * 1.015))
        # Dark recessed headlight housing bucket
        b.box((x_in, 0.80, -3.09), (x_out, 1.26, -2.97), "black_steel", skip="+z")
        # Upper & lower stacked projector lenses + chrome separator bar
        b.bevel_box((x_in + 0.015, 1.055, -3.132), (x_out - 0.030, 1.240, -3.06), "headlight_lens", q=0.012)
        b.bevel_box((x_in + 0.015, 0.822, -3.132), (x_out - 0.030, 1.005, -3.06), "headlight_lens", q=0.012)
        b.box((x_in + 0.008, 1.010, -3.138), (x_out - 0.020, 1.048, -3.07), "chrome")
        # Outer wraparound vertical amber LED turn/DRL strip
        xa, xb = sorted((s * 0.985, s * 1.042))
        b.bevel_box((xa, 0.825, -3.120), (xb, 1.240, -3.025), "amber_led", q=0.010)

    # 3. Heavy Commercial Steel Front Bumper (sculpted wraparound + valance + fogs + forged tow loops)
    # Curved wraparound bumper loft across 9 X stations
    bump_xs = [-1.09, -1.03, -0.84, -0.48, 0.0, 0.48, 0.84, 1.03, 1.09]
    bump_prof = [
        (0.47, -3.195),   # bottom lip
        (0.50, -3.238),   # lower face
        (0.72, -3.242),   # upper face
        (0.76, -3.215),   # top chamfer
        (0.76, -3.040),   # top step
    ]
    bump_stations = []
    for x in bump_xs:
        ax = abs(x) / 1.09
        dz = 0.145 * (ax ** 3.2)  # corners sweep back around front fenders
        bump_stations.append([(x, y, z + dz) for (y, z) in bump_prof])
    b.loft(bump_stations, "chrome", closed=False, cap_start=True, cap_end=True, flip=False, tile_m=0.65)
    # Black textured bumper top step pad
    b.bevel_box((-0.92, 0.755, -3.205), (0.92, 0.785, -3.06), "black_steel", q=0.008)
    # Lower black commercial air dam valance
    b.bevel_box((-0.98, 0.365, -3.185), (0.98, 0.480, -3.04), "black_steel", q=0.014)
    # Recessed fog lamps in bumper
    for s in (-1, 1):
        fa, fb = sorted((s * 0.68, s * 0.86))
        b.bevel_box((fa, 0.545, -3.226), (fb, 0.645, -3.15), "black_steel", q=0.008)
        b.bevel_box((fa + 0.018, 0.562, -3.234), (fb - 0.018, 0.628, -3.18), "headlight_lens", q=0.006)
    # Two heavy forged steel front tow loops / D-hooks reaching z = -3.250 exact!
    for s in (-1, 1):
        tx = s * 0.44
        b.tube(
            [
                (tx - 0.038, 0.515, -3.12),
                (tx - 0.038, 0.515, -3.225),
                (tx, 0.515, -3.240),
                (tx + 0.038, 0.515, -3.225),
                (tx + 0.038, 0.515, -3.12),
            ],
            r=0.015, key="black_steel", segs=6, caps=False,
        )
    # Front Oregon Publicly Owned license plate
    b.box((-0.165, 0.515, -3.246), (0.165, 0.685, -3.225), "black_steel")
    b.decal([(-0.152, 0.525, -3.249), (0.152, 0.525, -3.249), (0.152, 0.675, -3.249), (-0.152, 0.675, -3.249)], "plate_oregon", (0, 0, -1))

    # 4. Sculpted Front Fenders with True Circular Wheel Arches, Wide-Track Flares & Mudflaps
    ah = math.sqrt(max(ARCH_R_F ** 2 - (WHEEL_R - 0.54) ** 2, 0.01))  # arch chord at y=0.54
    z_arch0, z_arch1 = AXLE_F - ah, AXLE_F + ah
    arch_segs = 12
    arch_zs = [AXLE_F - ah * math.cos(PI * k / arch_segs) for k in range(arch_segs + 1)]
    arch_ys = [WHEEL_R + math.sqrt(max(ARCH_R_F ** 2 - (zz - AXLE_F) ** 2, 0.0)) for zz in arch_zs]

    for s in (-1, 1):
        # Upper fender body ahead of wheel arch (z = -3.05 .. z_arch0)
        b.sw([
            (s * 1.035, 0.54, -3.02), (s * 1.085, 0.54, z_arch0),
            (s * 1.080, 1.24, z_arch0), (s * 1.030, 1.22, -3.05),
        ], "white_paint", (s, 0, 0))
        # Fender section aft of wheel arch (z = z_arch1 .. -1.52)
        b.sw([
            (s * 1.085, 0.54, z_arch1), (s * 1.085, 0.56, -1.52),
            (s * 1.075, 1.35, -1.52), (s * 1.075, 1.32, z_arch1),
        ], "white_paint", (s, 0, 0))
        # Sculpted upper fender crown over the circular arch + black wheel-well liner + wide-track F-550 flare lip
        well_in = s * 0.72
        for k in range(arch_segs):
            z0, z1 = arch_zs[k], arch_zs[k + 1]
            y0, y1 = arch_ys[k], arch_ys[k + 1]
            t0 = (z0 - (-3.05)) / ((-1.52) - (-3.05))
            t1 = (z1 - (-3.05)) / ((-1.52) - (-3.05))
            yt0 = 1.24 + 0.11 * np.clip(t0, 0.0, 1.0)
            yt1 = 1.24 + 0.11 * np.clip(t1, 0.0, 1.0)
            # Painted outer fender panel above arch
            b.sw([
                (s * 1.085, y0, z0), (s * 1.085, y1, z1),
                (s * 1.068, yt1, z1), (s * 1.068, yt0, z0),
            ], "white_paint", (s, 0, 0))
            # Deep black rubber wheel-well liner arch
            n_in = (0.0, WHEEL_R - 0.5 * (y0 + y1), AXLE_F - 0.5 * (z0 + z1))
            b.sw([
                (s * 1.085, y0, z0), (s * 1.085, y1, z1),
                (well_in, y1, z1), (well_in, y0, z0),
            ], "rubber_tire", n_in)
            # Proud textured black commercial F-550 fender flare lip (protrudes to x = +/- 1.135)
            k_fl = (ARCH_R_F + 0.068) / ARCH_R_F
            fy0 = WHEEL_R + (y0 - WHEEL_R) * k_fl
            fy1 = WHEEL_R + (y1 - WHEEL_R) * k_fl
            fz0 = AXLE_F + (z0 - AXLE_F) * k_fl
            fz1 = AXLE_F + (z1 - AXLE_F) * k_fl
            b.sw([
                (s * 1.135, y0, z0), (s * 1.135, y1, z1),
                (s * 1.095, fy1, fz1), (s * 1.095, fy0, fz0),
            ], "black_steel", (s, 0.35, 0))
            # Flare outer edge return down to wheel well
            b.sw([
                (s * 1.085, y0, z0), (s * 1.085, y1, z1),
                (s * 1.135, y1, z1), (s * 1.135, y0, z0),
            ], "black_steel", n_in)
        # Inner wheel-well back wall
        b.sw([
            (well_in, 0.48, z_arch0), (well_in, 0.48, z_arch1),
            (well_in, WHEEL_R + ARCH_R_F, z_arch1), (well_in, WHEEL_R + ARCH_R_F, z_arch0),
        ], "rubber_tire", (s, 0, 0))
        # Front rubber mudflap hanging behind front tire
        mfa, mfb = sorted((s * 0.80, s * 1.11))
        b.box((mfa, 0.17, -1.65), (mfb, 0.56, -1.62), "rubber_tire")
        # F-550 Super Duty side fender badge
        bx = s * 1.088
        za, zb = (-1.78, -1.56) if s < 0 else (-1.56, -1.78)
        b.decal([(bx, 1.14, za), (bx, 1.14, zb), (bx, 1.25, zb), (bx, 1.25, za)], "f550_badge", (s, 0, 0))
        # PBOT accent stripe continuing onto front fender
        za2, zb2 = (-2.96, -2.68) if s < 0 else (-2.68, -2.96)
        b.decal([(s * 1.072, 0.78, za2), (s * 1.072, 0.78, zb2), (s * 1.072, 0.94, zb2), (s * 1.072, 0.94, za2)], "cab_stripe", (s, 0, 0))

    # 5. Sculpted Cab Body, Doors, Greenhouse, Pillars & Crowned Roof (z = -1.52 .. -0.22)
    # Side doors (lower body with crisp Super Duty rocker tuck + beltline dip at mirror corner)
    for s in (-1, 1):
        # Lower rocker kick-in panel (y = 0.56 .. 0.72)
        b.sw([
            (s * 1.035, 0.56, -1.52), (s * 1.035, 0.56, CAB_BACK_Z),
            (s * 1.085, 0.72, CAB_BACK_Z), (s * 1.085, 0.72, -1.52),
        ], "white_paint", (s, -0.25, 0))
        # Mid door panel (y = 0.72 .. 1.24)
        b.sw([
            (s * 1.085, 0.72, -1.52), (s * 1.085, 0.72, CAB_BACK_Z),
            (s * 1.075, 1.26, CAB_BACK_Z), (s * 1.075, 1.26, -1.52),
        ], "white_paint", (s, 0, 0))
        # Upper door sill with signature F-550 Super Duty front dip (dips at z=-1.52..-1.26, rises aft)
        b.sw([
            (s * 1.075, 1.26, -1.52), (s * 1.075, 1.26, -1.26),
            (s * 1.062, 1.32, -1.26), (s * 1.062, 1.32, -1.52),
        ], "white_paint", (s, 0, 0))
        b.sw([
            (s * 1.075, 1.26, -1.26), (s * 1.075, 1.26, CAB_BACK_Z),
            (s * 1.058, 1.36, CAB_BACK_Z), (s * 1.058, 1.36, -1.16),
            (s * 1.062, 1.32, -1.26),
        ], "white_paint", (s, 0, 0))
        # Crisp PBOT Door Livery Decal ("PBOT / PORTLAND BUREAU OF TRANSPORTATION" + City Seal)
        dx = s * 1.088
        za, zb = (-1.46, -0.34) if s < 0 else (-0.34, -1.46)
        b.decal([(dx, 0.74, za), (dx, 0.74, zb), (dx, 1.24, zb), (dx, 1.24, za)], "door_livery", (s, 0, 0))
        # Exterior black commercial door handle
        ha, hb = sorted((s * 1.072, s * 1.112))
        b.bevel_box((ha, 1.185, -0.62), (hb, 1.245, -0.45), "black_steel", q=0.008)
        # Black lower window weatherstrip trim
        wa, wb = sorted((s * 1.045, s * 1.072))
        b.box((wa, 1.345, -1.16), (wb, 1.372, -0.36), "rubber_tire")
        b.box((wa, 1.308, -1.50), (wb, 1.332, -1.26), "rubber_tire")

        # Sculpted A-pillar (sloped from cowl (-1.68, 1.36) up to roof brow (-1.22, 1.99))
        a_pts_out = [
            (s * 1.055, 1.32, -1.66), (s * 1.055, 1.32, -1.52),
            (s * 0.930, 1.99, -1.14), (s * 0.930, 1.99, -1.24),
        ]
        b.sw(a_pts_out, "white_paint", (s, 0.25, -0.35))
        # A-pillar front bevel face
        b.sw([
            (s * 0.975, 1.36, -1.69), (s * 1.055, 1.32, -1.66),
            (s * 0.930, 1.99, -1.24), (s * 0.880, 1.99, -1.27),
        ], "white_paint", (s * 0.3, 0.3, -1.0))

        # Sculpted B/C rear cab pillar (z = -0.38 .. -0.22) with tumblehome
        b.sw([
            (s * 1.058, 1.36, -0.38), (s * 1.058, 1.36, CAB_BACK_Z),
            (s * 0.930, 1.99, CAB_BACK_Z), (s * 0.930, 1.99, -0.36),
        ], "white_paint", (s, 0.15, 0))
        # Roof cantrail header above side door window
        b.sw([
            (s * 0.945, 1.92, -1.20), (s * 0.945, 1.92, -0.36),
            (s * 0.922, 2.01, -0.36), (s * 0.922, 2.01, -1.22),
        ], "white_paint", (s, 0.2, 0))

        # Transparent Tinted Side Door Window (recessed cleanly inside pillar opening, Alpha ~0.35)
        b.glass([
            (s * 1.040, 1.32, -1.50),
            (s * 1.040, 1.36, -0.38),
            (s * 0.935, 1.92, -0.38),
            (s * 0.935, 1.92, -1.17),
        ], (s, 0.15, 0))

        # Heavy Diamond-Plate Running Board Cab Step + 3 steel support brackets
        ra, rb = sorted((s * 1.02, s * 1.21))
        b.bevel_box((ra, 0.425, -1.52), (rb, 0.480, -0.26), "diamond_plate", q=0.010, tile_m=0.35)
        # Black rubber anti-slip step pads on running board
        b.box((min(s * 1.06, s * 1.18), 0.478, -1.36), (max(s * 1.06, s * 1.18), 0.488, -0.44), "rubber_tire")
        for bz in (-1.34, -0.88, -0.42):
            ba, bb = sorted((s * 0.46, s * 1.12))
            b.box((ba, 0.405, bz - 0.025), (bb, 0.432, bz + 0.025), "black_steel")

    # 6. Contoured Crowned Cab Roof (lofted across 5 Z stations x 7 X stations)
    roof_xs = [-0.93, -0.78, -0.46, 0.0, 0.46, 0.78, 0.93]
    roof_zs = [-1.25, -1.04, -0.76, -0.48, CAB_BACK_Z]
    roof_st = []
    for z in roof_zs:
        t = (z - (-1.25)) / (CAB_BACK_Z - (-1.25))
        z_brow = -0.022 * (1.0 - t)  # front brow curves slightly down
        ring = []
        for x in roof_xs:
            ax = abs(x) / 0.93
            crown = 0.068 * (1.0 - ax ** 2.1)
            # Twin subtle stamped roof drip-channel grooves at x = +/- 0.62
            groove = -0.008 if (0.58 < abs(x) < 0.80) else 0.0
            ring.append((x, 1.995 + crown + groove + z_brow, z + 0.03 * (ax ** 2.0) * (1.0 - t)))
        roof_st.append(ring)
    b.loft(roof_st, "white_paint", closed=False, flip=True, tile_m=0.80)

    # 7. Curved Multi-Segment Tinted Windshield (6 X segments, Alpha ~0.35) + Rubber Trim + Wipers
    ws_xs = [-0.91, -0.68, -0.34, 0.0, 0.34, 0.68, 0.91]
    for i in range(len(ws_xs) - 1):
        x0, x1 = ws_xs[i], ws_xs[i + 1]
        a0, a1 = abs(x0) / 0.91, abs(x1) / 0.91
        # Gentle horizontal wrap curvature matching A-pillars
        zb0, zb1 = -1.70 + 0.045 * (a0 ** 2), -1.70 + 0.045 * (a1 ** 2)
        zt0, zt1 = -1.27 + 0.045 * (a0 ** 2), -1.27 + 0.045 * (a1 ** 2)
        xb0, xb1 = x0 * 1.07, x1 * 1.07
        u0 = (x0 + 0.91) / 1.82
        u1 = (x1 + 0.91) / 1.82
        b.glass(
            [(xb0, 1.37, zb0), (xb1, 1.37, zb1), (x1, 1.97, zt1), (x0, 1.97, zt0)],
            (0, 0.45, -1.0), u_span=(u0, u1),
        )
    # Windshield top header seal
    b.box((-0.90, 1.965, -1.275), (0.90, 1.998, -1.225), "rubber_tire")
    # Twin sculpted windshield wiper arms & rubber blades
    for wx0, wx1 in ((-0.52, -0.02), (0.08, 0.60)):
        b.tube([(wx0, 1.385, -1.705), (wx0 + 0.14, 1.445, -1.665), (wx1, 1.452, -1.662)], 0.008, "black_steel", segs=5)
        b.box((wx0 + 0.10, 1.438, -1.674), (wx1 + 0.04, 1.458, -1.656), "rubber_tire")

    # 8. Rear Cab Wall + Recessed Rear Tinted Window (visible through headache rack)
    z_cb = CAB_BACK_Z
    # Lower solid rear cab wall
    b.sw([(-1.055, 0.56, z_cb), (1.055, 0.56, z_cb), (1.045, 1.42, z_cb), (-1.045, 1.42, z_cb)], "white_paint", (0, 0, 1))
    # Rear window side pillars & top header
    for s in (-1, 1):
        xa, xb = sorted((s * 0.68, s * 1.04))
        xa_t, xb_t = sorted((s * 0.66, s * 0.93))
        b.sw([(xa, 1.42, z_cb), (xb, 1.42, z_cb), (xb_t, 1.99, z_cb), (xa_t, 1.99, z_cb)], "white_paint", (0, 0, 1))
    b.sw([(-0.68, 1.90, z_cb), (0.68, 1.90, z_cb), (0.68, 2.02, z_cb), (-0.68, 2.02, z_cb)], "white_paint", (0, 0, 1))
    # Rear window rubber gasket & tinted glass pane
    b.box((-0.69, 1.41, z_cb - 0.015), (0.69, 1.435, z_cb + 0.012), "rubber_tire")
    b.box((-0.69, 1.885, z_cb - 0.015), (0.69, 1.912, z_cb + 0.012), "rubber_tire")
    b.glass([(-0.67, 1.43, z_cb - 0.004), (0.67, 1.43, z_cb - 0.004), (0.66, 1.89, z_cb - 0.004), (-0.66, 1.89, z_cb - 0.004)], (0, 0, 1))

    # 9. Five Sculpted Amber LED Cab Roof Clearance Lights (3 center cluster + 2 outer corners)
    for cx in (-0.68, -0.17, 0.0, 0.17, 0.68):
        cy = 2.042 - 0.042 * (abs(cx) / 0.93) ** 2.0
        cz = -1.16 + 0.02 * (abs(cx) / 0.93) ** 2.0
        b.box((cx - 0.044, cy - 0.005, cz - 0.045), (cx + 0.044, cy + 0.012, cz + 0.045), "black_steel")
        b.bevel_box((cx - 0.036, cy + 0.008, cz - 0.038), (cx + 0.036, cy + 0.032, cz + 0.028), "amber_led", q=0.008)

    # 10. Telescoping Dual-Arm Ford Super Duty Trailer Tow Mirrors (left & right)
    for s in (-1, 1):
        # Triangular sail base at front corner of door window
        sa, sb = sorted((s * 1.01, s * 1.07))
        b.bevel_box((sa, 1.33, -1.49), (sb, 1.54, -1.33), "black_steel", q=0.010)
        # Dual horizontal telescoping support arms
        for ay in (1.40, 1.51):
            b.tube([(s * 1.05, ay, -1.41), (s * 1.24, ay + 0.02, -1.38)], 0.013, "black_steel", segs=6)
        # Vertical dual-pane tow mirror housing (extends to x = +/- 1.30)
        ma, mb = sorted((s * 1.19, s * 1.305))
        b.bevel_box((ma, 1.34, -1.43), (mb, 1.69, -1.345), "black_steel", q=0.014)
        # Upper main mirror reflective glass + lower convex spotter mirror (facing +Z rear toward driver)
        b.box((ma + 0.010, 1.465, -1.346), (mb - 0.010, 1.672, -1.339), "chrome")
        b.box((ma + 0.012, 1.358, -1.346), (mb - 0.012, 1.448, -1.339), "chrome")
        # Outer amber LED turn-signal marker strip on mirror cap (facing forward -Z)
        b.bevel_box((ma + 0.018, 1.47, -1.436), (mb - 0.018, 1.56, -1.420), "amber_led", q=0.005)


# --- 4C. Full 3D Visible Cab Interior (Seats, Wheel, Dash, Console, Safety Vest)

def emit_cab_interior(b):
    """Full 3D cab interior clearly visible through Alpha~0.35 windshield & side windows."""
    # Dark floor pan + raised center transmission tunnel
    b.box((-0.98, 0.66, -1.62), (0.98, 0.72, -0.25), "black_steel")
    b.bevel_box((-0.24, 0.70, -1.58), (0.24, 0.84, -0.30), "cab_vinyl", q=0.025)
    # Inner door trim panels + molded armrests (left & right)
    for s in (-1, 1):
        da, db = sorted((s * 0.96, s * 1.03))
        b.box((da, 0.72, -1.48), (db, 1.30, -0.28), "cab_vinyl")
        aa, ab = sorted((s * 0.88, s * 0.97))
        b.bevel_box((aa, 1.04, -1.24), (ab, 1.11, -0.52), "cab_vinyl", q=0.012)
    # Inner rear cab lining & headliner (prevents any see-through gaps)
    b.box((-0.96, 0.72, -0.27), (0.96, 1.42, -0.235), "cab_vinyl")
    b.box((-0.88, 1.94, -1.20), (0.88, 1.98, -0.25), "cab_vinyl")

    # Sculpted Super Duty Multi-Tier Dashboard
    b.bevel_box((-0.95, 0.92, -1.64), (0.95, 1.32, -1.28), "cab_vinyl", q=0.028)
    # Driver instrument binnacle hood + illuminated gauge cluster decal
    b.bevel_box((-0.72, 1.24, -1.54), (-0.18, 1.39, -1.26), "cab_vinyl", q=0.020)
    b.sw_uv(
        [(-0.67, 1.26, -1.255), (-0.23, 1.26, -1.255), (-0.23, 1.36, -1.285), (-0.67, 1.36, -1.285)],
        "dash_cluster", [(0, 0), (1, 0), (1, 1), (0, 1)], (0, 0, 1),
    )
    # Center stack (radio/HVAC + Ford Super Duty PTO & strobe upfitter switch bank)
    b.bevel_box((-0.17, 0.96, -1.36), (0.17, 1.33, -1.22), "black_steel", q=0.012)
    # Upfitter glowing indicator switches (amber & red toggles)
    for k, sw_x in enumerate((-0.10, -0.04, 0.02, 0.08)):
        b.box((sw_x - 0.014, 1.27, -1.225), (sw_x + 0.014, 1.30, -1.208), "amber_led" if k < 3 else "taillight_red")
    # Passenger dash grab handle
    b.tube([(0.42, 1.25, -1.27), (0.44, 1.26, -1.21), (0.76, 1.26, -1.21), (0.78, 1.25, -1.27)], 0.014, "black_steel", segs=6)

    # Steering Column + Sculpted 3-Spoke Steering Wheel (Driver side x = -0.46)
    b.cyl((-0.46, 1.12, -1.34), (-0.46, 1.24, -1.11), 0.042, 0.038, "black_steel", segs=8)
    # Tilted steering wheel torus rim + 3 spokes + airbag hub
    wc = Vector((-0.46, 1.25, -1.09))
    tilt = rot("X", 24.0)
    rim_r = 0.195
    rim_pts = []
    for k in range(16):
        a = 2.0 * PI * k / 16.0
        p_loc = Vector((rim_r * math.cos(a), rim_r * math.sin(a), 0.0))
        rim_pts.append(wc + (tilt @ p_loc))
    b.tube(rim_pts, 0.018, "black_steel", segs=6, closed=True)
    # Center airbag hub & 3 spokes
    b.cyl(wc + (tilt @ Vector((0, 0, -0.025))), wc + (tilt @ Vector((0, 0, 0.028))), 0.068, 0.062, "cab_vinyl", segs=10)
    for ang_deg in (195.0, 345.0, 270.0):
        ar = math.radians(ang_deg)
        p_edge = wc + (tilt @ Vector((rim_r * 0.92 * math.cos(ar), rim_r * 0.92 * math.sin(ar), 0.0)))
        b.tube([wc, p_edge], 0.014, "galv_steel", segs=5)

    # Two Sculpted Commercial Bucket Seats (driver x=-0.47, passenger x=+0.47)
    for sx in (-0.47, 0.47):
        # Steel seat riser pedestal
        b.box((sx - 0.18, 0.72, -0.78), (sx + 0.18, 0.88, -0.44), "black_steel")
        # Bolstered seat cushion
        b.bevel_box((sx - 0.26, 0.88, -0.88), (sx + 0.26, 1.02, -0.40), "cab_vinyl", q=0.032)
        for bs in (-1, 1):
            b.bevel_box((sx + bs * 0.20 - 0.06, 0.96, -0.84), (sx + bs * 0.20 + 0.06, 1.06, -0.44), "cab_vinyl", q=0.022)
        # Reclined sculpted backrest (slight rear tilt)
        b.xf = Matrix.Translation((sx, 1.00, -0.44)) @ rot("X", -12.0)
        b.bevel_box((-0.25, 0.0, -0.06), (0.25, 0.62, 0.07), "cab_vinyl", q=0.032)
        # Twin chrome headrest posts + contoured headrest
        for hx in (-0.07, 0.07):
            b.cyl((hx, 0.60, 0.0), (hx, 0.69, 0.0), 0.008, 0.008, "chrome", segs=5)
        b.bevel_box((-0.14, 0.68, -0.05), (0.14, 0.85, 0.06), "cab_vinyl", q=0.028)
        b.xf = Matrix.Identity(4)

    # Center Fold-Down Commercial Work Console + Cupholders
    b.bevel_box((-0.18, 0.84, -0.88), (0.18, 1.15, -0.38), "cab_vinyl", q=0.025)
    b.bevel_box((-0.16, 1.13, -0.84), (0.16, 1.18, -0.44), "black_steel", q=0.012)
    for cx in (-0.07, 0.07):
        b.cyl((cx, 1.16, -0.80), (cx, 1.19, -0.80), 0.036, 0.036, "black_steel", segs=8)

    # Hi-Vis ANSI Lime-Yellow Safety Vest Draped Over Passenger Seat Backrest (x = +0.47)!
    b.xf = Matrix.Translation((0.47, 1.02, -0.44)) @ rot("X", -12.0)
    # Contoured vest body wrapping snugly over upper backrest front, shoulders & top
    b.bevel_box((-0.268, 0.08, -0.082), (0.268, 0.59, 0.088), "hivis_lime", q=0.024)
    # V-neck cutout detail in dark vinyl on front face
    b.sw([(-0.08, 0.58, -0.084), (0.08, 0.58, -0.084), (0.0, 0.42, -0.084)], "cab_vinyl", (0, 0, -1))
    # Bright silver reflective safety vest stripes (horizontal waist + dual vertical shoulder bands)
    for vy in (0.16, 0.28):
        b.box((-0.272, vy, -0.086), (0.272, vy + 0.042, 0.092), "reflect_white")
    for vx in (-0.15, 0.15):
        b.box((vx - 0.024, 0.28, -0.086), (vx + 0.024, 0.60, 0.092), "reflect_white")
    b.xf = Matrix.Identity(4)

    # Interior Rearview Mirror & Dual Sun Visors
    b.cyl((0.0, 1.93, -1.27), (0.0, 1.84, -1.22), 0.008, 0.008, "black_steel", segs=5)
    b.box((-0.11, 1.80, -1.23), (0.11, 1.86, -1.19), "black_steel")
    for sx in (-0.48, 0.48):
        b.box((sx - 0.24, 1.89, -1.23), (sx + 0.24, 1.93, -1.10), "cab_vinyl")


# --- 4D. Under-Chassis Frame, Hydraulics, Side Toolboxes, Axle & Rear Bumper -

def emit_chassis_and_hydraulics(b):
    """Heavy F-550 C-channel ladder frame, visible dump hydraulic hoist, toolboxes, rear axle & pintle bumper."""
    # 1. Twin C-channel steel ladder frame rails + crossmembers
    for s in (-1, 1):
        ra, rb = sorted((s * 0.36, s * 0.45))
        b.box((ra, CHASSIS_Y0, -3.08), (rb, CHASSIS_Y1, 3.16), "black_steel")
    for cz in (-2.90, -1.55, -0.15, 0.95, 2.55, 3.06):
        b.box((-0.36, CHASSIS_Y0 + 0.03, cz - 0.045), (0.36, CHASSIS_Y1 - 0.02, cz + 0.045), "black_steel")

    # 2. Visible Hydraulic Dump Hoist Scissor Cradle & Twin Chrome Telescopic Lift Cylinders
    # Heavy hoist sub-frame trunnion beams between chassis rails
    for s in (-1, 1):
        # Lower scissor arm pivoted forward -> aft
        b.tube([(s * 0.26, 0.68, 0.25), (s * 0.26, 0.98, 1.38)], 0.038, "black_steel", segs=6)
        # Upper scissor arm crossing from rear to front bed beam
        b.tube([(s * 0.26, 0.98, 0.38), (s * 0.26, 0.70, 1.48)], 0.034, "black_steel", segs=6)
        # Twin hydraulic dump lift cylinders (black barrel + gleaming chrome piston rod!)
        b.cyl((s * 0.16, 0.65, 0.30), (s * 0.16, 0.86, 0.84), 0.056, 0.056, "black_steel", segs=10)
        b.cyl((s * 0.16, 0.84, 0.79), (s * 0.16, 1.04, 1.28), 0.034, 0.034, "chrome", segs=10)
        # Hydraulic oil line hose
        b.tube([(s * 0.21, 0.66, 0.24), (s * 0.23, 0.62, 0.50), (s * 0.21, 0.70, 0.76)], 0.011, "rubber_tire", segs=5)
    # Hoist pivot shaft & rear dump hinge pins (at z = +3.02)
    b.cyl((-0.48, 0.98, 3.00), (0.48, 0.98, 3.00), 0.038, 0.038, "galv_steel", segs=8)
    b.cyl((-0.34, 0.84, 0.84), (0.34, 0.84, 0.84), 0.028, 0.028, "galv_steel", segs=8)

    # 3. Side-Mounted Diesel Fuel Tank (-X), Exhaust System & DEF Tank (+X)
    b.bevel_box((-0.94, 0.45, -1.22), (-0.48, 0.78, -0.26), "black_steel", q=0.030)
    for sz in (-1.04, -0.44):
        b.box((-0.955, 0.44, sz - 0.025), (-0.47, 0.79, sz + 0.025), "galv_steel")
    # Exhaust muffler & tailpipe exiting ahead of rear right duals
    b.cyl((0.56, 0.52, -0.85), (0.56, 0.52, 0.15), 0.095, 0.095, "galv_steel", segs=10)
    b.tube([(0.56, 0.52, 0.15), (0.64, 0.50, 0.85), (0.98, 0.46, 1.02)], 0.038, "chrome", segs=8)

    # 4. Rear Solid Axle, Differential Pumpkin & Multi-Leaf Spring Packs (at z = AXLE_R = +1.77)
    b.cyl((-0.78, WHEEL_R, AXLE_R), (0.78, WHEEL_R, AXLE_R), 0.068, 0.068, "black_steel", segs=10)
    b.bevel_box((-0.18, WHEEL_R - 0.17, AXLE_R - 0.17), (0.18, WHEEL_R + 0.17, AXLE_R + 0.18), "black_steel", q=0.055)
    # Driveshaft running forward from differential
    b.cyl((0.0, 0.56, -0.35), (0.0, WHEEL_R + 0.02, AXLE_R - 0.16), 0.044, 0.044, "black_steel", segs=8)
    # Heavy rear multi-leaf spring packs on both sides
    for s in (-1, 1):
        b.tube(
            [(s * 0.49, 0.64, AXLE_R - 0.66), (s * 0.49, 0.52, AXLE_R), (s * 0.49, 0.64, AXLE_R + 0.66)],
            0.036, "black_steel", segs=6,
        )

    # 5. Under-Body Black Steel Side Toolboxes with Chrome T-Handles (left & right, ahead of rear duals)
    for s in (-1, 1):
        xa, xb = sorted((s * 0.52, s * 1.115))
        # Main powder-coated black steel box
        b.bevel_box((xa, 0.54, -0.02), (xb, 0.96, 0.96), "black_steel", q=0.014)
        # Raised overhanging weather-lip door on outboard side
        da, db = sorted((s * 1.105, s * 1.132))
        b.bevel_box((da, 0.565, 0.01), (db, 0.935, 0.93), "black_steel", q=0.008)
        # Stainless piano hinge along bottom edge
        b.cyl((s * 1.132, 0.575, 0.04), (s * 1.132, 0.575, 0.90), 0.009, 0.009, "chrome", segs=6)
        # Recessed chrome latch pan + 3D chrome T-handle!
        pa, pb = sorted((s * 1.128, s * 1.142))
        b.box((pa, 0.72, 0.41), (pb, 0.84, 0.53), "galv_steel")
        b.cyl((s * 1.136, 0.78, 0.47), (s * 1.164, 0.78, 0.47), 0.010, 0.010, "chrome", segs=6)
        b.cyl((s * 1.162, 0.78, 0.425), (s * 1.162, 0.78, 0.515), 0.009, 0.009, "chrome", segs=6)

    # 6. Rear Dual-Wheel Half-Fenders & Heavy Rubber Mudflaps
    for s in (-1, 1):
        fa, fb = sorted((s * 0.62, s * 1.145))
        # Angled steel splash shield over rear duals
        b.sw([
            (fa, 0.74, AXLE_R - 0.62), (fb, 0.74, AXLE_R - 0.62),
            (fb, 0.99, AXLE_R - 0.42), (fa, 0.99, AXLE_R - 0.42),
        ], "black_steel", (0, 0.6, -0.8))
        b.sw([
            (fa, 0.99, AXLE_R - 0.42), (fb, 0.99, AXLE_R - 0.42),
            (fb, 0.99, AXLE_R + 0.42), (fa, 0.99, AXLE_R + 0.42),
        ], "black_steel", (0, 1, 0))
        b.sw([
            (fa, 0.99, AXLE_R + 0.42), (fb, 0.99, AXLE_R + 0.42),
            (fb, 0.74, AXLE_R + 0.62), (fa, 0.74, AXLE_R + 0.62),
        ], "black_steel", (0, 0.6, 0.8))
        # Heavy rubber rear mudflaps behind rear dual tires
        b.box((fa + 0.02, 0.16, AXLE_R + 0.58), (fb - 0.02, 0.74, AXLE_R + 0.61), "rubber_tire")
        # Bright DOT tape strip across top of mudflap bracket
        b.sw_uv(
            [(fa + 0.03, 0.68, AXLE_R + 0.615), (fb - 0.03, 0.68, AXLE_R + 0.615),
             (fb - 0.03, 0.73, AXLE_R + 0.615), (fa + 0.03, 0.73, AXLE_R + 0.615)],
            "dot_tape", [(0, 0), (1, 0), (1, 1), (0, 1)], (0, 0, 1),
        )

    # 7. Heavy Steel Rear Bumper / Tow Apron, Taillights & Pintle Hitch (reaches z = +3.250 exact!)
    # Main steel rear apron & step bumper
    b.bevel_box((-1.13, 0.52, 3.00), (1.13, 0.94, 3.175), "black_steel", q=0.016)
    # Recessed lower hitch mounting plate
    b.bevel_box((-0.34, 0.44, 3.04), (0.34, 0.70, 3.190), "black_steel", q=0.010)
    # Forged steel Pintle Hitch Hook (reaching exact z = +3.250!)
    b.tube(
        [(0.0, 0.56, 3.16), (0.0, 0.52, 3.215), (0.0, 0.565, 3.234), (0.0, 0.635, 3.225)],
        0.016, "galv_steel", segs=8,
    )
    # Upper locking latch jaw on pintle hitch
    b.bevel_box((-0.026, 0.605, 3.175), (0.026, 0.665, 3.238), "black_steel", q=0.006)
    # Twin forged D-ring safety-chain loops flanking pintle hitch
    for s in (-1, 1):
        b.tube(
            [(s * 0.20, 0.53, 3.18), (s * 0.24, 0.50, 3.225), (s * 0.28, 0.53, 3.18)],
            0.011, "galv_steel", segs=6, caps=False,
        )
    # Quad recessed rear LED tail/brake & reverse lamps
    for s in (-1, 1):
        la, lb = sorted((s * 0.74, s * 0.92))
        b.bevel_box((la, 0.72, 3.155), (lb, 0.83, 3.188), "taillight_red", q=0.008)
        ra, rb = sorted((s * 0.58, s * 0.70))
        b.bevel_box((ra, 0.73, 3.155), (rb, 0.82, 3.186), "headlight_lens", q=0.007)
    # Rear Oregon Publicly Owned license plate
    b.decal([(-0.52, 0.56, 3.180), (-0.22, 0.56, 3.180), (-0.22, 0.71, 3.180), (-0.52, 0.71, 3.180)], "plate_oregon", (0, 0, 1))
    # Rear bumper red/white DOT conspicuity tape strip
    b.sw_uv(
        [(-1.08, 0.55, 3.180), (-0.56, 0.55, 3.180), (-0.56, 0.61, 3.180), (-1.08, 0.61, 3.180)],
        "dot_tape", [(0, 0), (1, 0), (1, 1), (0, 1)], (0, 0, 1),
    )
    b.sw_uv(
        [(0.38, 0.55, 3.180), (1.08, 0.55, 3.180), (1.08, 0.61, 3.180), (0.38, 0.61, 3.180)],
        "dot_tape", [(0, 0), (1, 0), (1, 1), (0, 1)], (0, 0, 1),
    )


# --- 4E. Heavy Steel Dump Bed, Ribs, Top Rails & Hinged Tailgate -------------

def emit_dump_bed_and_tailgate(b):
    """Heavy steel dump bed with vertical ribs, beveled top rails, DOT tape, PBOT livery & chained tailgate."""
    z0, z1 = BED_FRONT_Z, BED_REAR_Z

    # 1. Under-bed longitudinal sills & transverse structural I-beam cross-sills
    for s in (-1, 1):
        sa, sb = sorted((s * 0.42, s * 0.50))
        b.box((sa, 0.90, z0 + 0.02), (sb, BED_FLOOR_Y - 0.02, z1 - 0.04), "black_steel")
    for cz in np.linspace(z0 + 0.08, z1 - 0.10, 7):
        b.box((-1.06, 0.96, float(cz) - 0.03), (1.06, BED_FLOOR_Y - 0.02, float(cz) + 0.03), "black_steel")

    # 2. Weathered Scratched Steel Dump Bed Floor (y = 1.06)
    b.box((-1.07, BED_FLOOR_Y - 0.04, z0), (1.07, BED_FLOOR_Y, z1 - 0.02), "bed_interior_steel", tile_m=0.85)
    # 45-degree sloped inner floor-to-wall dirt-shedding chamfers (classic dump bed detail!)
    for s in (-1, 1):
        b.sw([
            (s * 0.98, BED_FLOOR_Y, z0 + 0.04), (s * 0.98, BED_FLOOR_Y, z1 - 0.06),
            (s * 1.06, BED_FLOOR_Y + 0.09, z1 - 0.06), (s * 1.06, BED_FLOOR_Y + 0.09, z0 + 0.04),
        ], "bed_interior_steel", (-s, 1, 0), tile_m=0.75)

    # 3. Left & Right Dump Bed Side Walls (outer width = +/- 1.150 m exact!)
    for s in (-1, 1):
        # Outer sloped mud-shedding lower rub rail (y = 0.96 .. 1.08)
        b.sw([
            (s * 1.06, 0.96, z0), (s * 1.06, 0.96, z1),
            (s * 1.148, 1.06, z1), (s * 1.148, 1.06, z0),
        ], "white_paint", (s, -0.7, 0))
        # Outer main bed side skin (y = 1.06 .. 1.56)
        b.sw([
            (s * 1.148, 1.06, z0), (s * 1.148, 1.06, z1),
            (s * 1.148, 1.56, z1), (s * 1.148, 1.56, z0),
        ], "white_paint", (s, 0, 0))
        # High-resolution PBOT Bed Side Livery Decal (with integrated amber stripe, lettering & DOT tape!)
        lx = s * 1.151
        za, zb = (z0 + 0.08, z1 - 0.08) if s < 0 else (z1 - 0.08, z0 + 0.08)
        b.decal([(lx, 1.06, za), (lx, 1.06, zb), (lx, 1.555, zb), (lx, 1.555, za)], "bed_side_livery", (s, 0, 0))

        # Inner weathered steel bed wall
        b.sw([
            (s * 1.055, BED_FLOOR_Y, z0 + 0.04), (s * 1.055, BED_FLOOR_Y, z1 - 0.06),
            (s * 1.055, 1.58, z1 - 0.06), (s * 1.055, 1.58, z0 + 0.04),
        ], "bed_interior_steel", (-s, 0, 0), tile_m=0.80)

        # Heavy Beveled Box-Section Top Rail (PBOT safety amber-yellow top accent!)
        ra, rb = sorted((s * 1.045, s * 1.150))
        b.bevel_box((ra, 1.555, z0), (rb, BED_TOP_Y, z1), "pbot_amber", q=0.014)

        # 6 Beveled Vertical Exterior Structural Ribs per side (classic heavy-duty dump bed!)
        rib_zs = np.linspace(z0 + 0.05, z1 - 0.06, 6)
        for rz in rib_zs:
            rza, rzb = float(rz) - 0.036, float(rz) + 0.036
            rx0, rx1 = sorted((s * 1.142, s * 1.174))
            # Slightly thinner proud ribs at ends/middle (keep body width ~2.30-2.34)
            b.box((rx0, 1.04, rza), (rx1, 1.56, rzb), "white_paint")
            # Stake pocket recess cap on top rail above each rib
            sa, sb = sorted((s * 1.075, s * 1.125))
            b.box((sa, BED_TOP_Y - 0.002, rza + 0.01), (sb, BED_TOP_Y + 0.006, rzb - 0.01), "black_steel")

        # Side clearance amber marker lights (front & rear corners of bed sill)
        for mz, mk in ((z0 + 0.14, "amber_led"), (z1 - 0.14, "taillight_red")):
            ma, mb = sorted((s * 1.144, s * 1.164))
            b.box((ma, 0.995, mz - 0.038), (mb, 1.038, mz + 0.038), mk)

    # 4. Front Dump Bulkhead Wall (z = -0.10 .. -0.02)
    b.box((-1.14, BED_FLOOR_Y - 0.02, z0), (1.14, 1.66, z0 + 0.075), "bed_interior_steel", keys={"-z": "white_paint"}, tile_m=0.80)

    # 5. Hinged Rear Steel Tailgate (ribs, corner posts, hinge pins, spreader latch & steel chains!)
    # Heavy rear corner latch posts (left & right)
    for s in (-1, 1):
        pa, pb = sorted((s * 1.05, s * 1.155))
        b.bevel_box((pa, 0.96, z1 - 0.08), (pb, 1.68, z1 + 0.015), "white_paint", q=0.010)
        # Upper tailgate hinge ear & pivot pin
        ha, hb = sorted((s * 1.04, s * 1.12))
        b.cyl((s * 1.04, 1.62, z1 + 0.01), (s * 1.16, 1.62, z1 + 0.01), 0.018, 0.018, "galv_steel", segs=8)
        # Lower quick-release tailgate latch jaw
        b.bevel_box((ha, 0.98, z1 - 0.01), (hb, 1.10, z1 + 0.04), "black_steel", q=0.008)
    # Tailgate manual release lever handle on driver side (-X)
    b.tube([(-1.15, 1.04, z1 - 0.03), (-1.20, 1.04, z1 - 0.03), (-1.20, 1.32, z1 - 0.10)], 0.012, "black_steel", segs=6)

    # Main hinged steel tailgate slab
    b.bevel_box((-1.055, 1.04, z1 - 0.075), (1.055, 1.64, z1 + 0.005), "bed_interior_steel", q=0.012, tile_m=0.80)
    # Rear PBOT chevron & "STAY BACK 100 FT" tailgate decal
    b.decal([(-1.02, 1.06, z1 + 0.009), (1.02, 1.06, z1 + 0.009), (1.02, 1.615, z1 + 0.009), (-1.02, 1.615, z1 + 0.009)], "tailgate_livery", (0, 0, 1))
    # 3 Vertical exterior structural ribs on rear tailgate
    for rx in (-0.64, 0.0, 0.64):
        b.box((rx - 0.028, 1.06, z1 + 0.004), (rx + 0.028, 1.62, z1 + 0.030), "white_paint")
    # Heavy Steel Tailgate Restraint Chains (segmented steel links on both rear corners!)
    for s in (-1, 1):
        p_top = Vector((s * 1.10, 1.56, z1 + 0.02))
        p_bot = Vector((s * 1.02, 1.24, z1 + 0.025))
        n_links = 7
        for lk in range(n_links):
            t0, t1 = lk / n_links, (lk + 1) / n_links
            # Natural slight chain sag outward
            sag0 = math.sin(t0 * PI) * 0.035
            sag1 = math.sin(t1 * PI) * 0.035
            q0 = p_top.lerp(p_bot, t0) + Vector((s * sag0, 0.0, sag0 * 0.8))
            q1 = p_top.lerp(p_bot, t1) + Vector((s * sag1, 0.0, sag1 * 0.8))
            b.cyl(q0, q1, 0.011, 0.011, "galv_steel", segs=6, caps=True)


# --- 4F. Authentic Street Maintenance Payload Inside Open Dump Bed -----------

def _emit_traffic_cone(b, cx, y_base, cz):
    """Sculpted PBOT 28-inch orange traffic cone with square rubber base & dual reflective collars."""
    # Heavy black weighted square rubber base
    b.bevel_box((cx - 0.175, y_base, cz - 0.175), (cx + 0.175, y_base + 0.036, cz + 0.175), "rubber_tire", q=0.010)
    # Lower fluorescent orange cone frustum
    b.cyl((cx, y_base + 0.034, cz), (cx, y_base + 0.34, cz), 0.125, 0.080, "cone_orange", segs=10, caps=False)
    # Lower reflective white collar band
    b.cyl((cx, y_base + 0.34, cz), (cx, y_base + 0.43, cz), 0.081, 0.068, "reflect_white", segs=10, caps=False)
    # Mid orange separator band
    b.cyl((cx, y_base + 0.43, cz), (cx, y_base + 0.49, cz), 0.068, 0.059, "cone_orange", segs=10, caps=False)
    # Upper reflective white collar band
    b.cyl((cx, y_base + 0.49, cz), (cx, y_base + 0.59, cz), 0.060, 0.046, "reflect_white", segs=10, caps=False)
    # Top orange cone tip
    b.cyl((cx, y_base + 0.59, cz), (cx, y_base + 0.70, cz), 0.046, 0.028, "cone_orange", segs=10, caps=True)


def emit_maintenance_payload(b):
    """Authentic PBOT street-maintenance equipment neatly stowed inside the open dump bed."""
    y0 = BED_FLOOR_Y  # 1.06 m

    # 1. Stacks of Orange Reflective PBOT Traffic Cones (rear-left quadrant)
    # Stack A: 5 nested cones (4 rubber bases + full nested top cone + staggered cone rims!)
    sx_a, sz_a = -0.64, 2.52
    for k in range(4):
        yb = y0 + k * 0.072
        b.box((sx_a - 0.175, yb, sz_a - 0.175), (sx_a + 0.175, yb + 0.036, sz_a + 0.175), "rubber_tire")
        b.cyl((sx_a, yb + 0.034, sz_a), (sx_a, yb + 0.082, sz_a), 0.125, 0.118, "cone_orange", segs=10, caps=False)
    _emit_traffic_cone(b, sx_a, y0 + 4 * 0.072, sz_a)

    # Stack B: 3 nested cones right ahead of Stack A
    sx_b, sz_b = -0.64, 2.02
    for k in range(2):
        yb = y0 + k * 0.072
        b.box((sx_b - 0.175, yb, sz_b - 0.175), (sx_b + 0.175, yb + 0.036, sz_b + 0.175), "rubber_tire")
        b.cyl((sx_b, yb + 0.034, sz_b), (sx_b, yb + 0.082, sz_b), 0.125, 0.118, "cone_orange", segs=10, caps=False)
    _emit_traffic_cone(b, sx_b, y0 + 2 * 0.072, sz_b)

    # Ready standalone cone beside the stacks
    _emit_traffic_cone(b, -0.18, y0, 2.66)

    # 2. Side-Mounted Long-Handled Tool Rack (left inner bed wall: asphalt lute/rake + 2 shovels)
    # Two black steel U-bracket racks welded to inner left wall
    for rz in (0.65, 1.55):
        b.box((-1.055, 1.32, rz - 0.03), (-0.84, 1.36, rz + 0.03), "black_steel")
        b.box((-0.87, 1.32, rz - 0.03), (-0.84, 1.48, rz + 0.03), "black_steel")

    # Wide Aluminum Asphalt Lute / Rake (angled slightly upward toward front so head shows cleanly!)
    b.cyl((-0.94, 1.42, 1.98), (-0.94, 1.66, 0.24), 0.017, 0.017, "wood_handle", segs=7)
    # Wide aluminum rake head + triangular support struts + teeth
    b.box((-0.97, 1.60, 0.18), (-0.91, 1.74, 0.24), "galv_steel")
    b.bevel_box((-1.00, 1.54, 0.16), (-0.88, 1.92, 0.22), "galv_steel", q=0.006)
    for ty in np.linspace(1.56, 1.90, 6):
        b.box((-0.98, float(ty) - 0.012, 0.11), (-0.90, float(ty) + 0.012, 0.17), "galv_steel")

    # Flat-Blade Asphalt Transfer Shovel (resting in side rack)
    b.cyl((-0.90, 1.38, 1.88), (-0.90, 1.48, 0.72), 0.016, 0.016, "wood_handle", segs=7)
    # D-grip handle at rear end
    b.tube([(-0.90, 1.38, 1.88), (-0.90, 1.43, 1.96), (-0.90, 1.33, 1.96), (-0.90, 1.38, 1.88)], 0.011, "black_steel", segs=5)
    # Cupped square asphalt shovel blade at front
    b.bevel_box((-0.93, 1.37, 0.44), (-0.87, 1.61, 0.72), "black_steel", q=0.008)

    # Round-Point Digging Shovel (stowed on lower side rack tier)
    b.cyl((-0.96, 1.18, 1.72), (-0.96, 1.24, 0.56), 0.016, 0.016, "wood_handle", segs=7)
    b.bevel_box((-0.99, 1.14, 0.30), (-0.93, 1.34, 0.56), "galv_steel", q=0.012)

    # 3. Steel Vibratory Plate Compactor / Tamper (forward-right corner, x=+0.48, z=+0.66)
    pcx, pcz = 0.48, 0.66
    # Heavy curved-front steel compaction baseplate
    b.bevel_box((pcx - 0.24, y0, pcz - 0.28), (pcx + 0.24, y0 + 0.048, pcz + 0.28), "galv_steel", q=0.010)
    # Upturned front ski edge of compaction plate
    b.sw([
        (pcx - 0.24, y0, pcz - 0.28), (pcx + 0.24, y0, pcz - 0.28),
        (pcx + 0.24, y0 + 0.11, pcz - 0.38), (pcx - 0.24, y0 + 0.11, pcz - 0.38),
    ], "galv_steel", (0, -0.7, -0.7))
    b.sw([
        (pcx - 0.24, y0 + 0.048, pcz - 0.28), (pcx + 0.24, y0 + 0.048, pcz - 0.28),
        (pcx + 0.24, y0 + 0.135, pcz - 0.36), (pcx - 0.24, y0 + 0.135, pcz - 0.36),
    ], "galv_steel", (0, 0.7, 0.7))
    # Front cylindrical eccentric exciter drum
    b.cyl((pcx - 0.20, y0 + 0.11, pcz - 0.16), (pcx + 0.20, y0 + 0.11, pcz - 0.16), 0.068, 0.068, "black_steel", segs=10)
    # Rubber shock-mount isolation deck + industrial 4-stroke engine block (red tank + charcoal shroud)
    b.box((pcx - 0.21, y0 + 0.08, pcz - 0.08), (pcx + 0.21, y0 + 0.13, pcz + 0.24), "black_steel")
    b.bevel_box((pcx - 0.17, y0 + 0.13, pcz - 0.06), (pcx + 0.17, y0 + 0.34, pcz + 0.20), "black_steel", q=0.018)
    # Iconic bright red Honda-style overhead fuel tank & pull-start cover
    b.bevel_box((pcx - 0.16, y0 + 0.33, pcz - 0.04), (pcx + 0.16, y0 + 0.45, pcz + 0.18), "red_metal", q=0.022)
    b.cyl((pcx + 0.17, y0 + 0.25, pcz + 0.06), (pcx + 0.22, y0 + 0.25, pcz + 0.06), 0.085, 0.080, "red_metal", segs=10)
    # Side V-belt guard housing
    b.bevel_box((pcx - 0.24, y0 + 0.09, pcz - 0.19), (pcx - 0.17, y0 + 0.29, pcz + 0.14), "pbot_amber", q=0.012)
    # Tall angled tubular steel operator U-handlebar (peeks above bed rail at y=1.84 for authentic silhouette!)
    b.tube(
        [
            (pcx - 0.18, y0 + 0.14, pcz + 0.20),
            (pcx - 0.18, y0 + 0.78, pcz + 0.48),
            (pcx + 0.18, y0 + 0.78, pcz + 0.48),
            (pcx + 0.18, y0 + 0.14, pcz + 0.20),
        ],
        0.016, "black_steel", segs=6,
    )
    # Foam grip bar on handle
    b.cyl((pcx - 0.15, y0 + 0.78, pcz + 0.48), (pcx + 0.15, y0 + 0.78, pcz + 0.48), 0.022, 0.022, "rubber_tire", segs=8)

    # 4. Rolled-Up Orange Warning Sign & Folding Tripod Sign Stand (mid-bed, x=+0.02, z=+1.05..+2.05)
    # Compact folded galvanized steel spring-base sign stand
    b.bevel_box((-0.09, y0, 1.18), (0.11, y0 + 0.10, 1.44), "galv_steel", q=0.012)
    for leg_x in (-0.07, 0.09):
        b.cyl((leg_x, y0 + 0.05, 1.24), (leg_x, y0 + 0.05, 2.08), 0.018, 0.018, "galv_steel", segs=6)
    # Rolled fluorescent orange "ROAD WORK AHEAD" vinyl sign strapped next to stand
    b.cyl((0.20, y0 + 0.085, 1.26), (0.20, y0 + 0.085, 2.12), 0.078, 0.078, "cone_orange", segs=10)
    # Flat folded orange diamond warning sign board leaning beside compactor (readable decal!)
    b.bevel_box((0.28, y0 + 0.02, 1.38), (0.33, y0 + 0.56, 2.02), "cone_orange", q=0.008)
    b.decal([(0.276, y0 + 0.07, 1.43), (0.276, y0 + 0.07, 1.97), (0.276, y0 + 0.51, 1.97), (0.276, y0 + 0.51, 1.43)], "sign_work", (-1, 0, 0))

    # 5. Two Striped Yellow/Amber-and-White Type-I Street Barricade Boards (leaning along right bed wall)
    for bi, bx in enumerate((0.86, 0.96)):
        bz0, bz1 = 1.46 + bi * 0.06, 2.74 + bi * 0.06
        # Folding galvanized steel A-frame barricade legs
        for lz in (bz0 + 0.14, bz1 - 0.14):
            b.box((bx - 0.022, y0, lz - 0.022), (bx + 0.022, y0 + 0.72, lz + 0.022), "galv_steel")
        # Upper & lower striped reflective hazard boards (peeking cleanly above bed wall!)
        zm = 0.5 * (bz0 + bz1)
        for by0, by1 in ((y0 + 0.44, y0 + 0.68), (y0 + 0.14, y0 + 0.34)):
            b.box((bx - 0.028, by0, bz0), (bx + 0.028, by1, bz1), "white_paint")
            for za, zb in ((bz0, zm), (zm, bz1)):
                b.sw_uv(
                    [(bx - 0.031, by0, za), (bx - 0.031, by0, zb), (bx - 0.031, by1, zb), (bx - 0.031, by1, za)],
                    "barricade_stripe", [(0, 0), (1, 0), (1, 1), (0, 1)], (-1, 0, 0),
                )
                b.sw_uv(
                    [(bx + 0.031, by0, zb), (bx + 0.031, by0, za), (bx + 0.031, by1, za), (bx + 0.031, by1, zb)],
                    "barricade_stripe", [(0, 0), (1, 0), (1, 1), (0, 1)], (1, 0, 0),
                )
        # Yellow flashing barricade warning light puck mounted atop board
        b.cyl((bx, y0 + 0.72, bz0 + 0.24), (bx, y0 + 0.80, bz0 + 0.24), 0.036, 0.034, "amber_led", segs=8)

    # 6. Three Plump Bags of Asphalt Cold-Patch (stacked neatly against front bulkhead)
    bag_coords = [
        (-0.34, y0, 0.24),
        (-0.34, y0 + 0.13, 0.26),
        (-0.32, y0, 0.74),
    ]
    for bx, by, bz in bag_coords:
        b.bevel_box((bx - 0.26, by, bz - 0.20), (bx + 0.26, by + 0.135, bz + 0.20), "cold_patch_bag", q=0.035, tile_m=0.52)


# --- 4G. Heavy Steel Cab Headache Rack & Roof Lightbar Mounting Base ---------

def emit_headache_rack_and_lightbar_base(b):
    """Heavy steel portal headache rack with mesh window guard, cab shield, floodlights & strobe base."""
    rz = -0.14
    # Vertical side upright square steel posts rising from bed bulkhead to y = 2.22
    for s in (-1, 1):
        pa, pb = sorted((s * 0.94, s * 1.02))
        b.bevel_box((pa, 1.62, rz - 0.045), (pb, RACK_TOP_Y, rz + 0.045), "black_steel", q=0.010)
        # Angled rear diagonal gusset braces down to bed top rails
        b.tube([(s * 0.98, 2.12, rz + 0.02), (s * 1.08, BED_TOP_Y, 0.34)], 0.028, "black_steel", segs=6)
        # Side wings of cab-shield overhang canopy
        b.bevel_box((pa, 2.08, rz - 0.32), (pb, RACK_TOP_Y, rz + 0.045), "black_steel", q=0.010)
    # Top horizontal cross-beam & lower horizontal cross-beam
    b.bevel_box((-1.03, RACK_TOP_Y - 0.075, rz - 0.05), (1.03, RACK_TOP_Y, rz + 0.05), "black_steel", q=0.010)
    b.bevel_box((-1.00, 1.64, rz - 0.04), (1.00, 1.71, rz + 0.04), "black_steel", q=0.008)
    # Protective louvered steel window-guard bars across rear cab window cutout (see-through!)
    for gy in (1.76, 1.85, 1.94, 2.03, 2.11):
        b.box((-0.94, gy - 0.012, rz - 0.018), (0.94, gy + 0.012, rz + 0.018), "black_steel")
    for gx in (-0.48, 0.0, 0.48):
        b.box((gx - 0.014, 1.70, rz - 0.022), (gx + 0.014, RACK_TOP_Y - 0.06, rz + 0.022), "black_steel")
    # Sloped steel dump cab-protector canopy overhanging rear cab roof
    b.sw([
        (-0.98, RACK_TOP_Y, rz - 0.04), (0.98, RACK_TOP_Y, rz - 0.04),
        (0.96, 2.14, rz - 0.32), (-0.96, 2.14, rz - 0.32),
    ], "black_steel", (0, 1, -0.25))
    # Twin rear-facing rectangular LED work floodlights on upper headache rack shoulders
    for s in (-1, 1):
        fa, fb = sorted((s * 0.80, s * 0.96))
        b.box((fa, 2.08, rz + 0.04), (fb, 2.19, rz + 0.12), "black_steel")
        b.box((fa + 0.016, 2.095, rz + 0.115), (fb - 0.016, 2.175, rz + 0.126), "headlight_lens")

    # Cab Roof Amber Lightbar Mounting Feet & Black Aluminum Extrusion Base (for Strobe_Amber!)
    lz = -0.88
    b.box((-0.66, 2.075, lz - 0.12), (0.66, 2.112, lz + 0.12), "black_steel")
    # Center aluminum bridge divider between left/right amber Fresnel domes
    b.box((-0.09, 2.105, lz - 0.125), (0.09, 2.192, lz + 0.125), "black_steel")
    # Twin roof gutter mounting feet & brackets
    for s in (-1, 1):
        fa, fb = sorted((s * 0.56, s * 0.72))
        b.box((fa, 2.01, lz - 0.09), (fb, 2.085, lz + 0.09), "black_steel")


# --- 4H. Strobe_Amber Node (Roof Lightbar Amber Lenses + Rear Corner Strobes)

def emit_strobe_amber(b):
    """Separate Strobe_Amber mesh (ONLY glowing amber lens modules so Godot flashes them cleanly)."""
    lz = -0.88
    # Left & right sculpted chamfered Whelen-style Fresnel amber LED lightbar domes
    for s in (-1, 1):
        xa, xb = sorted((s * 0.095, s * 0.675))
        b.bevel_box((xa, 2.110, lz - 0.122), (xb, 2.190, lz + 0.122), "amber_led", q=0.022, tile_m=0.32)
    # Twin rear bumper corner flush amber warning strobe pods (pulse together with roof bar!)
    for s in (-1, 1):
        xa, xb = sorted((s * 0.94, s * 1.07))
        b.bevel_box((xa, 0.73, 3.162), (xb, 0.82, 3.194), "amber_led", q=0.008, tile_m=0.25)


# --- 4I. Folding LED Arrow_Board & 3 Sequential Children Arrow_Seg_0..2 ------

def emit_arrow_board_frame(b):
    """Elevated black aluminum folding Arrow_Board frame mounted atop headache rack (top y = 2.650 m)."""
    px, py, pz = ARROW_PIVOT  # (0.0, 2.22, -0.14)
    # Twin steel folding hinge clevises & gas-strut lift actuators connecting headache rack to board
    for s in (-1, 1):
        b.bevel_box((s * 0.52 - 0.032, py - 0.015, pz - 0.035), (s * 0.52 + 0.032, py + 0.055, pz + 0.035), "galv_steel", q=0.006)
        b.cyl((s * 0.52, py + 0.025, pz - 0.045), (s * 0.52, py + 0.025, pz + 0.045), 0.012, 0.012, "chrome", segs=6)
        # Folding actuator strut behind board
        b.cyl((s * 0.62, py - 0.01, pz - 0.16), (s * 0.62, py + 0.15, pz - 0.04), 0.015, 0.015, "black_steel", segs=6)
        b.cyl((s * 0.62, py + 0.14, pz - 0.05), (s * 0.62, py + 0.28, pz - 0.03), 0.009, 0.009, "chrome", segs=6)

    # Main powder-coated black aluminum arrow board cabinet (1.56 m wide x 0.38 m tall x 0.075 m deep)
    bw = 0.78
    y_bot, y_top = py + 0.04, py + 0.42  # 2.26 .. 2.64
    b.bevel_box((-bw, y_bot, pz - 0.035), (bw, y_top, pz + 0.035), "black_steel", q=0.012)
    # Recessed matte black LED face plate
    b.box((-bw + 0.035, y_bot + 0.025, pz + 0.030), (bw - 0.035, y_top - 0.025, pz + 0.040), "grille_mesh", tile_m=0.45)
    # Top angled anti-glare sun visor hood (reaches exact y = 2.650 m!)
    b.bevel_box((-bw - 0.008, y_top - 0.008, pz - 0.030), (bw + 0.008, py + 0.430, pz + 0.105), "black_steel", q=0.006)
    # Side anti-glare sun blinders
    for s in (-1, 1):
        sa, sb = sorted((s * (bw - 0.015), s * (bw + 0.008)))
        b.box((sa, y_bot + 0.01, pz + 0.03), (sb, y_top, pz + 0.088), "black_steel")
    # Front-side electrical control box & power conduit loop
    b.bevel_box((-0.18, y_bot + 0.08, pz - 0.075), (0.18, y_bot + 0.24, pz - 0.032), "black_steel", q=0.008)
    b.tube([(0.16, y_bot + 0.12, pz - 0.055), (0.28, y_bot + 0.04, pz - 0.07), (0.34, py - 0.02, pz - 0.04)], 0.010, "rubber_tire", segs=5)


def emit_arrow_seg(seg_idx):
    """One glowing amber LED chevron arrow segment (Arrow_Seg_0, 1, or 2), child of Arrow_Board."""
    def go(b):
        cx, cy, cz = b.pivot  # world center of this chevron segment on the +Z rear face of Arrow_Board
        # 5 sculpted 3D amber LED optic lamps arranged in a crisp directional chevron '>'
        chevron_pts = [
            (-0.085,  0.110),
            ( 0.005,  0.055),
            ( 0.095,  0.000),
            ( 0.005, -0.055),
            (-0.085, -0.110),
        ]
        for dx, dy in chevron_pts:
            # Sculpted circular amber LED optic pod protruding from board face
            b.cyl(
                (cx + dx, cy + dy, cz - 0.004),
                (cx + dx, cy + dy, cz + 0.022),
                0.034, 0.028, "amber_led", segs=8, caps=True, tile_m=0.18,
            )
        # Connecting glowing amber chevron lightbar ribs linking the 5 pods so arrows read crisply from afar
        b.tube(
            [
                (cx - 0.085, cy + 0.110, cz + 0.012),
                (cx + 0.095, cy + 0.000, cz + 0.012),
                (cx - 0.085, cy - 0.110, cz + 0.012),
            ],
            0.016, "amber_led", segs=6, caps=True, tile_m=0.22,
        )
    return go


# =============================================================================
# 5. SCENE BUILD, GLB EXPORT & AUTOMATED VERIFICATION
# =============================================================================

def build_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    g8._fonts.clear()
    mats = build_materials()

    root = bpy.data.objects.new("v15_pbot_maintenance_truck", None)
    bpy.context.scene.collection.objects.link(root)

    parts_report = []

    # 1. Main PBOT_Body
    body = Mesh("PBOT_Body", pivot=(0.0, 0.0, 0.0))
    emit_cab_exterior(body)
    emit_cab_interior(body)
    emit_chassis_and_hydraulics(body)
    emit_dump_bed_and_tailgate(body)
    emit_maintenance_payload(body)
    emit_headache_rack_and_lightbar_base(body)
    body.finish(mats, root)
    parts_report.append((body.name, body.tris()))

    # 2. Strobe_Amber (roof LED lightbar amber domes + rear corner amber strobes)
    strobe = Mesh("Strobe_Amber", pivot=(0.0, 0.0, 0.0))
    emit_strobe_amber(strobe)
    strobe.finish(mats, root)
    parts_report.append((strobe.name, strobe.tris()))

    # 3. Elevated Folding Arrow_Board + 3 Separate Child Nodes Arrow_Seg_0, Arrow_Seg_1, Arrow_Seg_2
    ab_mesh = Mesh("Arrow_Board", pivot=ARROW_PIVOT)
    emit_arrow_board_frame(ab_mesh)
    ab_obj = ab_mesh.finish(mats, root, parent_world_pivot=(0.0, 0.0, 0.0))
    parts_report.append((ab_mesh.name, ab_mesh.tris()))

    seg_xs = (-0.46, 0.0, 0.46)
    for seg_i, sx in enumerate(seg_xs):
        seg_world = (ARROW_PIVOT[0] + sx, ARROW_PIVOT[1] + 0.23, ARROW_PIVOT[2] + 0.042)
        seg = Mesh(f"Arrow_Seg_{seg_i}", pivot=seg_world)
        emit_arrow_seg(seg_i)(seg)
        seg.finish(mats, ab_obj, parent_world_pivot=ARROW_PIVOT)
        parts_report.append((seg.name, seg.tris()))

    # 4. Four Separate Axle-Centered Commercial Wheels (Wheel_FL, FR, RL, RR)
    wheel_specs = (
        ("Wheel_FL", -1, False, (-TRACK_F * 0.5, WHEEL_R, AXLE_F)),
        ("Wheel_FR",  1, False, ( TRACK_F * 0.5, WHEEL_R, AXLE_F)),
        ("Wheel_RL", -1, True,  (-0.94,          WHEEL_R, AXLE_R)),
        ("Wheel_RR",  1, True,  ( 0.94,          WHEEL_R, AXLE_R)),
    )
    for wname, side, dual, piv in wheel_specs:
        wm = Mesh(wname, pivot=piv)
        emit_wheel(side, dual)(wm)
        wm.finish(mats, root)
        parts_report.append((wm.name, wm.tris()))

    print("\n  BUILD SUMMARY (pre-export mesh tris):")
    for nm, nt in parts_report:
        print(f"    {nm:20s} {nt:6,d} tris")

    OUT_GLB.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=str(OUT_GLB),
        export_format="GLB",
        export_yup=True,
        export_materials="EXPORT",
        export_tangents=False,
    )
    return mats


def verify_glb():
    """Reads back the exported GLB and validates tri budget, min_y, node hierarchy & packed PNGs."""
    data = OUT_GLB.read_bytes()
    jl = struct.unpack_from("<I", data, 12)[0]
    g = json.loads(data[20:20 + jl])
    blob = data[20 + jl + 8:]

    nodes = g["nodes"]
    node_by_name = {n["name"]: (i, n) for i, n in enumerate(nodes) if "name" in n}

    required = {
        "PBOT_Body", "Arrow_Board", "Arrow_Seg_0", "Arrow_Seg_1", "Arrow_Seg_2",
        "Strobe_Amber", "Wheel_FL", "Wheel_FR", "Wheel_RL", "Wheel_RR",
    }
    missing = required - set(node_by_name.keys())
    assert not missing, f"Missing required GLB nodes: {sorted(missing)}"

    # Verify Arrow_Seg_0..2 are children of Arrow_Board (exact portland_civic_and_agency_fleet.gd contract!)
    ab_idx, ab_node = node_by_name["Arrow_Board"]
    ab_children = {nodes[c].get("name") for c in ab_node.get("children", [])}
    for i in range(3):
        seg_name = f"Arrow_Seg_{i}"
        assert seg_name in ab_children, f"{seg_name} must be a child of Arrow_Board (children={ab_children})"

    # Traverse full scene graph accumulating world translation offsets
    lo = np.full(3, 1e9, dtype=np.float64)
    hi = np.full(3, -1e9, dtype=np.float64)
    tris = 0
    surfs = 0

    def walk(node_idx, parent_off):
        nonlocal lo, hi, tris, surfs
        node = nodes[node_idx]
        off = parent_off + np.array(node.get("translation", (0.0, 0.0, 0.0)), dtype=np.float64)
        if "mesh" in node:
            for p in g["meshes"][node["mesh"]]["primitives"]:
                surfs += 1
                tris += g["accessors"][p["indices"]]["count"] // 3
                pos_acc = g["accessors"][p["attributes"]["POSITION"]]
                lo = np.minimum(lo, off + np.array(pos_acc["min"], dtype=np.float64))
                hi = np.maximum(hi, off + np.array(pos_acc["max"], dtype=np.float64))
        for ci in node.get("children", []):
            walk(ci, off)

    scene_idx = g.get("scene", 0)
    for root_idx in g["scenes"][scene_idx]["nodes"]:
        walk(root_idx, np.zeros(3, dtype=np.float64))

    span = hi - lo
    print(f"\n  GLB VERIFICATION: {OUT_GLB.name}")
    print(f"    file size : {OUT_GLB.stat().st_size:,} bytes")
    print(f"    geometry  : {tris:,} tris across {surfs} primitives on {len(nodes)} nodes, {len(g['materials'])} materials")
    print(f"    bounds    : W={span[0]:.3f} m (over mirrors), H={hi[1]:.3f} m, L={span[2]:.3f} m")
    print(f"    min_y     : {lo[1]:+.6f} m   z=[{lo[2]:+.3f}, {hi[2]:+.3f}]")

    assert MIN_TRIS <= tris <= MAX_TRIS, f"Triangle count {tris:,} outside [{MIN_TRIS:,}, {MAX_TRIS:,}]"
    assert abs(lo[1]) < 0.002, f"min_y {lo[1]:.6f} violates abs(min_y) < 0.002"
    assert abs(span[2] - BODY_L) < 0.15, f"Length {span[2]:.3f} deviates from {BODY_L}"
    assert abs(hi[1] - BODY_H) < 0.10, f"Height {hi[1]:.3f} deviates from {BODY_H}"

    # Verify wheel pivots at exact axle height y = 0.44
    for wn in ("Wheel_FL", "Wheel_FR", "Wheel_RL", "Wheel_RR"):
        tr = node_by_name[wn][1].get("translation", (0.0, 0.0, 0.0))
        print(f"    {wn:10s}: pivot = ({tr[0]:+.3f}, {tr[1]:+.3f}, {tr[2]:+.3f})")
        assert abs(tr[1] - WHEEL_R) < 0.005, f"{wn} pivot.y {tr[1]} != {WHEEL_R}"

    # Verify every packed PNG in GLB is non-black
    assert len(g.get("images", [])) >= 3, f"Expected packed PBR PNGs, found {len(g.get('images', []))}"
    for i, im in enumerate(g["images"]):
        bv = g["bufferViews"][im["bufferView"]]
        raw = blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]
        p = TMP_DIR / f"verify_{i}.png"
        p.write_bytes(raw)
        img = bpy.data.images.load(str(p))
        img.colorspace_settings.name = "Non-Color"
        px = np.empty(len(img.pixels), dtype=np.float32)
        img.pixels.foreach_get(px)
        rgb = px.reshape(-1, img.channels)[:, :3] * 255.0
        peak, mean = float(rgb.max()), float(rgb.mean())
        print(f"    PNG {im.get('name', str(i)):24s} {img.size[0]:4d}x{img.size[1]:<4d}  max RGB={peak:5.1f}  mean={mean:5.1f}")
        assert peak >= MIN_PNG_PEAK, f"Packed PNG {im.get('name', i)} is black/dark (max RGB {peak:.1f})"
        bpy.data.images.remove(img)

    print("  [PASS] All V16 PBOT Maintenance Truck automated checks passed!")


# =============================================================================
# 6. STUDIO CYCLES 4-VIEW INSPECTION SHEET (--render <outdir>)
# =============================================================================

def render_inspection_sheet(out_dir):
    """Renders 4 studio Cycles views (512x384, 32 samples, denoised) -> 1024x768 2x2 sheet.png."""
    out_dir.mkdir(parents=True, exist_ok=True)
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.samples = 32
    try:
        sc.cycles.use_denoising = True
    except Exception:
        pass
    sc.render.resolution_x = 512
    sc.render.resolution_y = 384
    sc.render.resolution_percentage = 100
    try:
        sc.view_settings.view_transform = "AgX"
    except Exception:
        sc.view_settings.view_transform = "Standard"

    # Studio sky + 3-point lighting
    world = bpy.data.worlds.new("PBOT_StudioWorld")
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs[0].default_value = (0.56, 0.64, 0.74, 1.0)
    bg.inputs[1].default_value = 0.90
    sc.world = world

    sun_key = bpy.data.objects.new("StudioKeySun", bpy.data.lights.new("StudioKeySun", "SUN"))
    sun_key.data.energy = 3.2
    sun_key.data.angle = math.radians(4.5)
    sun_key.rotation_euler = (math.radians(46), math.radians(12), math.radians(132))
    sc.collection.objects.link(sun_key)

    sun_fill = bpy.data.objects.new("StudioFillSun", bpy.data.lights.new("StudioFillSun", "SUN"))
    sun_fill.data.energy = 1.1
    sun_fill.data.color = (0.86, 0.92, 1.0)
    sun_fill.rotation_euler = (math.radians(52), math.radians(-10), math.radians(-52))
    sc.collection.objects.link(sun_fill)

    # Asphalt studio floor plane sitting at y = -0.001 (Blender z = -0.001)
    bpy.ops.mesh.primitive_plane_add(size=48.0, location=(0.0, 0.0, -0.001))
    floor = bpy.context.active_object
    fmat = bpy.data.materials.new("StudioAsphaltFloor")
    fmat.use_nodes = True
    fbsdf = fmat.node_tree.nodes["Principled BSDF"]
    fbsdf.inputs["Base Color"].default_value = (0.14, 0.145, 0.155, 1.0)
    fbsdf.inputs["Roughness"].default_value = 0.82
    floor.data.materials.append(fmat)

    # Respect backface culling in Cycles for opaque materials (matches Godot)
    for m in bpy.data.materials:
        if m.use_nodes and m.use_backface_culling:
            nt = m.node_tree
            out_n = next((n for n in nt.nodes if n.type == "OUTPUT_MATERIAL"), None)
            if out_n and out_n.inputs["Surface"].links:
                mx = nt.nodes.new("ShaderNodeMixShader")
                tr = nt.nodes.new("ShaderNodeBsdfTransparent")
                geo = nt.nodes.new("ShaderNodeNewGeometry")
                src_sock = out_n.inputs["Surface"].links[0].from_socket
                nt.links.new(geo.outputs["Backfacing"], mx.inputs[0])
                nt.links.new(src_sock, mx.inputs[1])
                nt.links.new(tr.outputs[0], mx.inputs[2])
                nt.links.new(mx.outputs[0], out_n.inputs["Surface"])

    cam = bpy.data.objects.new("SheetCam", bpy.data.cameras.new("SheetCam"))
    sc.collection.objects.link(cam)
    sc.camera = cam

    # 4 studio views in Godot space: (name, cam_pos, target_pos, lens_mm)
    views = [
        ("front_34",           ( 5.4, 2.25, -5.8),  (-0.15, 1.20, -0.20), 40.0),
        ("rear_34",            (-5.3, 2.40,  5.9),  ( 0.10, 1.35,  0.35), 40.0),
        ("side_profile",       ( 9.6, 1.40,  0.0),  ( 0.00, 1.25,  0.00), 48.0),
        ("bed_payload_detail", ( 2.55, 3.10, 4.15), (-0.05, 1.38,  1.25), 36.0),
    ]

    tiles = []
    for tag, pos_g, tgt_g, lens in views:
        cam.location = G2B @ Vector(pos_g)
        cam.rotation_euler = (G2B @ Vector(tgt_g) - cam.location).to_track_quat("-Z", "Y").to_euler()
        cam.data.lens = lens
        cam.data.clip_start = 0.05
        fp = out_dir / f"{tag}.png"
        sc.render.filepath = str(fp)
        bpy.ops.render.render(write_still=True)

        img = bpy.data.images.load(str(fp))
        px = np.empty(len(img.pixels), dtype=np.float32)
        img.pixels.foreach_get(px)
        tiles.append(px.reshape(img.size[1], img.size[0], img.channels))
        bpy.data.images.remove(img)

    # Composite 2x2 contact sheet -> 1024x768 sheet.png (Blender images are bottom-up!)
    h, w, c = tiles[0].shape
    sheet = np.zeros((h * 2, w * 2, c), dtype=np.float32)
    sheet[h:2 * h, 0:w] = tiles[0]       # top-left:     front_34
    sheet[h:2 * h, w:2 * w] = tiles[1]   # top-right:    rear_34
    sheet[0:h, 0:w] = tiles[2]           # bottom-left:  side_profile
    sheet[0:h, w:2 * w] = tiles[3]       # bottom-right: bed_payload_detail

    comp = bpy.data.images.new("v16_pbot_sheet", width=w * 2, height=h * 2, alpha=(c == 4))
    comp.pixels.foreach_set(sheet.ravel())
    comp.update()
    sheet_path = out_dir / "sheet.png"
    comp.filepath_raw = str(sheet_path)
    comp.file_format = "PNG"
    comp.save()
    bpy.data.images.remove(comp)
    print(f"  [Inspection Sheet] wrote {sheet_path} ({w * 2}x{h * 2})")


def main():
    try:
        build_scene()
        verify_glb()
        if RENDER_DIR is not None:
            render_inspection_sheet(RENDER_DIR)
    finally:
        shutil.rmtree(TMP_DIR, ignore_errors=True)


if __name__ == "__main__":
    main()
