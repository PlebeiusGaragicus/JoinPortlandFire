"""
V15-A4 WALK-IN PORTLAND TRIMET GILLIG LOW-FLOOR 40-FT BUS (Blender 5.3 + NumPy)

Run:
  /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 \
      --python scripts/build_v15_trimet_walkin_bus.py
      (preview renders instead of nothing:  -- --render /tmp/some_dir)

Writes ONLY godot_sim/assets_v4/v15_trimet_walkin_bus.glb

Conventions (Godot space, metres): nose = -Z, curb side (doors) = +X, tyres on Y = 0, origin under the middle of the bus.
Length and width are those of the body: 12.19 x 2.59 x 3.15 m. As on the real bus, the side mirrors stand outside the width.

Nodes
  TriMet_Bus_Body      shell, floor, glass, lamps, bike rack, mirrors
  TriMet_Interior      seats, rails, cockpit, fare equipment (a separate node so the game can cull it with distance)
  TriMet_Overlay       amber LED headsigns. Texture rows of 0.25 in V: 0 = Route 75, 1 = Route 14, 2 = Route 15
  StopRequested_LED    lit STOP REQUESTED text; hide it while nobody has pulled the cord
  FleetNo_3909 / FleetNo_3214   show one of them
  Door_Front_L / _R, Door_Rear_L / _R   origin on the hinge. L = leaf nearer the nose. Open: L.rotation.y = -90 deg, R = +90 deg
  Wheel_FL / FR / RL / RR               origin on the axle. Rolling forward: rotation.x decreases
The DOORS / AXLE / floor numbers below are mirrored in traffic_manager.gd (collision hull): change both together.
"""
import json
import math
import struct
import sys
import tempfile
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_v12_extrication_and_ems as kit  # noqa: E402  packed_image(): save -> reload -> pack, so nothing embeds black
from build_v8_pfr_gear import FONT_BLACK, FONT_SANS, G2B, PI, raster_text  # noqa: E402

# The kit shares one scratch prefix between builds; this one keeps its textures to itself
kit.TMP.rmdir()
kit.TMP = Path(tempfile.mkdtemp(prefix="v15c6_", dir="/tmp"))

OUT = Path(__file__).resolve().parent.parent / "godot_sim/assets_v4/v15_trimet_walkin_bus.glb"
RENDER = Path(sys.argv[sys.argv.index("--render") + 1]) if "--render" in sys.argv else None
MAX_TRIS = 15000
MAX_MATERIALS = 12
MIN_PEAK = 200

# --- Dimensions ---------------------------------------------------------------------------------------------------
HL, HW, TOP = 6.095, 1.295, 3.15          # half length, half width, height over the roof pods
WI = 1.235                                # inside face of the side walls
SKIRT, SILL, HEAD, CANT = 0.28, 1.22, 2.42, 2.80   # skirt edge, window sill, window head, start of the roof curve
ROOF, CEIL = 2.96, 2.88
FLOOR, DECK = 0.34, 0.62
STEP1, STEP2 = 0.80, 1.10                 # z of the two risers up to the rear deck
AISLE = 0.40                              # half width between the forward-facing seats
AXLE_F, AXLE_R, WHEEL_R = -3.45, 3.50, 0.49
ARCH_R = 0.55
WELL = 0.57                               # half length of the wheel boxes
DOORS = {"Front": -4.60, "Rear": -0.10}   # centre of each doorway
LEAF, HINGE = 0.492, 0.50                 # leaf width, hinge distance from the doorway centre
DOOR_X = 1.265
DOOR_TOP = 2.42
FRONT_Z, REAR_Z = -5.98, 6.08             # fascia on the centreline; the bumpers reach +-HL
SIDE_F, SIDE_R = -5.70, 5.98              # where the flat sides end and the corners begin
IN_F = -5.64                              # front end of the lining, inside the rounded corner


def hex3(s):
    return tuple(int(s[i:i + 2], 16) / 255 for i in (1, 3, 5))


BLUE, AMBER, WHITE, CHARCOAL, SKY = hex3("#084C8D"), hex3("#E89A1E"), hex3("#E9EEF2"), hex3("#1C2024"), hex3("#4FA3DC")
YELLOW = hex3("#FFC915")


# =============================================================================
# TEXTURES
# =============================================================================

def grid(h, w):
    return np.mgrid[0:h, 0:w].astype(np.float64) + 0.5


def mix(img, col, m):
    img += (np.array(col) - img) * np.clip(m, 0, 1)[..., None]


def text(img, s, cx, cy, col, width=None, height=None, font=FONT_SANS, emit=None, glow=1.0):
    """Anti-aliased text centred on (cx, cy) pixels."""
    h, w, _ = img.shape
    k = 3
    m = raster_text((h * k, w * k), s, cx * k, cy * k, font, width=width * k if width else None, height=height * k if height else None)
    m = m.reshape(h, k, w, k).mean((1, 3))
    mix(img, col, m)
    if emit is not None:
        mix(emit, tuple(c * glow for c in col), m)


def smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


LIV_Y0, LIV_Y1, LIV_H = 0.24, 2.98, 456   # height range covered by one 456 px strip; two strips per side


def livery():
    """Whole side as 2048 x 456 (nose on the left), stacked as two 1024 strips. Both sides share it; lettering is separate."""
    y, x = grid(LIV_H, 2048)
    z = x / 2048 * 2 * HL - HL
    h = LIV_Y1 - y / LIV_H * (LIV_Y1 - LIV_Y0)
    aa = 0.006
    img = np.ones((LIV_H, 2048, 3)) * np.array(WHITE)
    s = smooth(-5.9, 4.0, z)
    top = 0.67 + 0.33 * s + 3.2 * smooth(4.55, 6.5, z) ** 1.5 + 0.02 * np.sin(z * 1.1)
    wide = 0.075 + 0.035 * s + 0.16 * smooth(4.6, 6.0, z)
    slope = np.sqrt(1 + np.gradient(top, axis=1) ** 2 / (2 * HL / 2048) ** 2)          # constant ribbon width on the sweep
    d = (h - top) / slope
    mix(img, AMBER, smooth(wide + aa, wide - aa, d))
    mix(img, SKY, smooth(wide + 0.055 + aa, wide + 0.055 - aa, d) * smooth(wide + 0.030 - aa, wide + 0.030 + aa, d))
    mix(img, BLUE, smooth(aa, -aa, d))
    mix(img, SKY, smooth(-0.050 - aa, -0.050 + aa, d) * smooth(-0.028 + aa, -0.028 - aa, d))
    band = smooth(SILL - 0.06 - aa, SILL - 0.06 + aa, h) * smooth(HEAD + 0.04 + aa, HEAD + 0.04 - aa, h) * smooth(5.06 + aa, 5.06 - aa, z + (h - SILL) * 0.16)
    mix(img, CHARCOAL, band)
    img *= (1 - 0.16 * smooth(0.42, 0.24, h))[..., None]                                # road film along the skirt
    for zz in (-5.15, -2.85, -1.55, 0.55, 1.45, 2.85, 4.15, 5.10):                      # panel joints and access doors
        img *= (1 - 0.35 * (np.abs(z - zz) < 0.004) * (h < SILL - 0.06))[..., None]
    for zz in (-4.03, -1.46, 0.0, 1.38, 2.76, 4.14, 5.40):                              # roof coves butt together over the window posts
        img *= (1 - 0.22 * (np.abs(z - zz) < 0.004) * (h > HEAD + 0.05))[..., None]
    for hh, k in ((SILL - 0.10, 0.20), (HEAD + 0.062, 0.26)):                            # belt and cantrail seams, each with a lit lower lip
        img *= (1 - k * (np.abs(h - hh) < 0.0035))[..., None]
        mix(img, WHITE, 0.35 * (np.abs(h - hh + 0.007) < 0.0035))
    rivet = np.hypot((z + 0.06) % 0.12 - 0.06, h - HEAD - 0.078) < 0.0055
    img *= (1 - 0.20 * rivet)[..., None]
    full = np.ones((1024, 1024, 3)) * np.array(WHITE)
    full[:LIV_H], full[LIV_H:2 * LIV_H] = img[:, :1024], img[:, 1024:]
    full[2 * LIV_H:] = BLUE
    return full


# name: (column, row, colour, roughness, metallic, emission) in the 8 x 2 block of 128 px swatches
SWATCH = {
    "blue": (0, 0, BLUE, 0.24, 0.0, 0.0), "white": (1, 0, WHITE, 0.26, 0.0, 0.0), "amber": (2, 0, AMBER, 0.26, 0.0, 0.0),
    "charcoal": (3, 0, CHARCOAL, 0.30, 0.0, 0.0), "rubber": (4, 0, (0.075, 0.077, 0.08), 0.86, 0.0, 0.0),
    "steel": (5, 0, (0.62, 0.64, 0.66), 0.34, 0.85, 0.0), "chrome": (6, 0, (0.88, 0.90, 0.92), 0.08, 1.0, 0.0),
    "yellow": (7, 0, YELLOW, 0.32, 0.0, 0.10), "panel": (0, 1, (0.74, 0.76, 0.77), 0.55, 0.0, 0.13),
    "ceiling": (1, 1, (0.88, 0.885, 0.87), 0.60, 0.0, 0.16), "plastic": (2, 1, (0.22, 0.235, 0.25), 0.55, 0.0, 0.07),
    "strip": (3, 1, (1.0, 0.93, 0.80), 0.40, 0.0, 1.0), "lens": (4, 1, (0.93, 0.96, 1.0), 0.10, 0.1, 0.04),
    "red": (5, 1, (0.72, 0.03, 0.03), 0.14, 0.0, 0.03), "orange": (6, 1, (1.0, 0.50, 0.04), 0.14, 0.0, 0.03),
    "green": (7, 1, (0.55, 0.78, 0.15), 0.35, 0.0, 0.25),
}
TILE = {"fabric": (0, 256), "floor": (256, 256), "grille": (512, 256), "deckfloor": (768, 256)}   # 256 px tiles
TILE_M = {"fabric": 0.45, "floor": 1.1, "grille": 0.9, "deckfloor": 1.1}
DECAL = {   # name: (x, y, w, h)
    "trimet": (0, 512, 640, 128), "trimet_small": (640, 512, 256, 64), "org": (640, 576, 256, 64),
    "3909": (896, 512, 128, 64), "3214": (896, 576, 128, 64),
    "plate": (0, 640, 256, 128), "cluster": (256, 640, 256, 128), "hop": (512, 640, 128, 128), "farebox": (640, 640, 128, 128),
    "priority": (768, 640, 256, 128), "ad1": (0, 768, 512, 128), "ad2": (512, 768, 512, 128), "ad3": (0, 896, 512, 128),
    "exit": (512, 896, 256, 64), "holdon": (512, 960, 256, 64), "fan": (768, 896, 128, 128),
    "emergency": (896, 896, 128, 64), "marker": (896, 960, 64, 64), "redmarker": (960, 960, 64, 64),
}


def atlas():
    """Albedo, ORM and emission of everything except the painted sides, the glass and the LED signs."""
    n = 1024
    alb, orm, emi = np.full((n, n, 3), 0.5), np.ones((n, n, 3)) * (1.0, 0.5, 0.0), np.zeros((n, n, 3))
    noise = kit.noise(128, 16, 3)
    for c, r, rgb, ro, me, em in SWATCH.values():
        ys, xs = slice(r * 128, r * 128 + 128), slice(c * 128, c * 128 + 128)
        alb[ys, xs] = np.clip(np.array(rgb) * (1 + (0.0 if r == 0 and c < 3 else 0.05) * (noise - 0.5))[..., None], 0, 1)     # paint must match the lettering
        orm[ys, xs] = (1.0, ro, me)
        emi[ys, xs] = np.array(rgb) * em

    def tile(key, img, ro, me, em):
        x, y = TILE[key]
        alb[y:y + 256, x:x + 256], emi[y:y + 256, x:x + 256] = img, img * em
        orm[y:y + 256, x:x + 256] = (1.0, ro, me)
    y, x = grid(256, 256)
    rng = np.random.default_rng(39)
    # Transit blue moquette with small confetti flecks
    f = np.ones((256, 256, 3)) * np.array((0.055, 0.20, 0.44))
    f *= (0.90 + 0.14 * (0.5 + 0.5 * np.sin(x * PI / 2) * np.sin(y * PI / 2)))[..., None]
    for i in range(95):
        cx, cy, a = rng.uniform(6, 250), rng.uniform(6, 250), rng.uniform(0, PI)
        u, v = (x - cx) * math.cos(a) + (y - cy) * math.sin(a), -(x - cx) * math.sin(a) + (y - cy) * math.cos(a)
        mix(f, (AMBER, SKY, WHITE, (0.03, 0.11, 0.28), (0.10, 0.52, 0.50))[i % 5], ((np.abs(u) < 6.5) & (np.abs(v) < 1.7)) * 0.9)
    tile("fabric", f, 0.90, 0.0, 0.12)
    for key, base in (("floor", (0.34, 0.36, 0.385)), ("deckfloor", (0.34, 0.36, 0.385))):
        g = np.ones((256, 256, 3)) * np.array(base) * (0.92 + 0.16 * kit.noise(256, 128, 5))[..., None]
        sp = rng.random((256, 256))
        g[sp > 0.985], g[sp < 0.012] = (0.72, 0.74, 0.76), (0.14, 0.15, 0.17)
        if key == "floor":                                                              # ribbed aisle runner
            g *= (1 - 0.10 * (np.sin(x * PI / 4) > 0.5))[..., None]
        tile(key, g, 0.78, 0.0, 0.10)
    g = np.ones((256, 256, 3)) * 0.13
    g[(y % 16) < 7] = 0.035
    g[(x % 128) < 6] = 0.17
    tile("grille", g, 0.55, 0.3, 0.0)

    def dec(key, bg, ro=0.3, em=0.0):
        x0, y0, w, h = DECAL[key]
        orm[y0:y0 + h, x0:x0 + w] = (1.0, ro, 0.0)
        a = alb[y0:y0 + h, x0:x0 + w]
        e = emi[y0:y0 + h, x0:x0 + w]
        a[:], e[:] = bg, np.array(bg) * em
        return a, e, w, h
    a, e, w, h = dec("trimet", BLUE, 0.24)
    text(a, "TRIMET", w * 0.5, h * 0.5, WHITE, width=w * 0.94, height=h * 0.78, font=FONT_BLACK)
    a, e, w, h = dec("trimet_small", WHITE, 0.26)
    text(a, "TRIMET", w * 0.5, h * 0.5, BLUE, width=w * 0.92, height=h * 0.70, font=FONT_BLACK)
    a, e, w, h = dec("org", BLUE, 0.24)
    text(a, "trimet.org", w * 0.5, h * 0.5, WHITE, width=w * 0.90, height=h * 0.74)
    for k in ("3909", "3214"):
        a, e, w, h = dec(k, BLUE, 0.24)
        text(a, k, w * 0.5, h * 0.5, WHITE, width=w * 0.88, height=h * 0.74)
    a, e, w, h = dec("plate", (0.72, 0.83, 0.90), 0.35)                                  # Oregon publicly owned plate
    yy, xx = grid(h, w)
    ridge = h * (0.60 - 0.10 * np.abs(np.sin(xx / w * 9.0)) - 0.10 * np.exp(-((xx / w - 0.5) / 0.16) ** 2))
    mix(a, (0.55, 0.70, 0.80), yy > ridge)
    tree = np.maximum(0, (np.abs(xx - w / 2) < (yy - h * 0.20) * 0.24) & (yy > h * 0.20) & (yy < h * 0.84))
    mix(a, (0.24, 0.50, 0.34), tree * 0.55)
    text(a, "OREGON", w * 0.5, h * 0.13, (0.06, 0.12, 0.30), width=w * 0.34, height=h * 0.14)
    text(a, "E 27409", w * 0.5, h * 0.54, (0.03, 0.07, 0.20), width=w * 0.86, height=h * 0.46)
    text(a, "PUBLICLY OWNED", w * 0.5, h * 0.90, (0.06, 0.12, 0.30), width=w * 0.50, height=h * 0.09)
    for px in (0.10, 0.90):
        mix(a, (0.3, 0.3, 0.3), np.hypot(xx - w * px, yy - h * 0.12) < 4)
    a, e, w, h = dec("cluster", (0.03, 0.035, 0.04), 0.2)
    yy, xx = grid(h, w)
    for cx, r, num in ((0.25, 0.40, "35"), (0.62, 0.40, "120")):
        d = np.hypot(xx - w * cx, yy - h * 0.5)
        ang = np.arctan2(yy - h * 0.5, xx - w * cx)
        ticks = (np.abs(d - h * r * 0.92) < 4) & (np.abs(((ang * 18 / PI) % 1) - 0.5) > 0.36) & ~((ang > PI * 0.30) & (ang < PI * 0.70))
        needle = (np.abs((yy - h * 0.5) + (xx - w * cx) * 0.7) < 2.2) & (d < h * r * 0.8) & (xx < w * cx)
        for m, col in ((np.abs(d - h * r) < 1.8, (0.55, 0.75, 0.90)), (ticks, (0.95, 0.97, 1.0)), (needle, (1.0, 0.35, 0.08))):
            mix(a, col, m)
            mix(e, col, m * 0.8)
        text(a, num, w * cx, h * 0.72, (0.95, 0.97, 1.0), height=h * 0.13, emit=e, glow=0.8)
    for k, col in enumerate(((0.2, 1.0, 0.3), (1.0, 0.65, 0.05), (1.0, 0.12, 0.08), (0.25, 0.55, 1.0))):
        m = (np.abs(xx - w * 0.91) < 9) & (np.abs(yy - h * (0.2 + 0.2 * k)) < 7)
        mix(a, col, m)
        mix(e, col, m * 0.8)
    a, e, w, h = dec("hop", (0.02, 0.42, 0.62), 0.15, 0.45)                              # Hop Fastpass reader: blue over green
    yy, xx = grid(h, w)
    lower = yy > h * 0.60 + 7 * np.sin(xx / w * PI * 2)
    mix(a, (0.50, 0.78, 0.16), lower)
    mix(e, (0.25, 0.39, 0.08), lower)
    text(a, "hop", w * 0.5, h * 0.27, (1, 1, 1), width=w * 0.72, height=h * 0.40, font=FONT_BLACK, emit=e, glow=0.9)
    text(a, "TAP HERE", w * 0.5, h * 0.86, (1, 1, 1), width=w * 0.78, height=h * 0.13, emit=e, glow=0.9)
    for r in (8, 15, 22):
        m = (np.abs(np.hypot(xx - w * 0.5, yy - h * 0.72) - r) < 1.6) & (yy < h * 0.72 - np.abs(xx - w * 0.5) * 0.6)
        mix(a, (1, 1, 1), m)
        mix(e, (0.9, 0.9, 0.9), m)
    a, e, w, h = dec("farebox", (0.50, 0.52, 0.54), 0.4, 0.06)
    yy, xx = grid(h, w)
    mix(a, (0.04, 0.05, 0.05), (np.abs(xx - w * 0.5) < w * 0.36) & (np.abs(yy - h * 0.24) < h * 0.12))
    text(a, "$2.80", w * 0.5, h * 0.24, (0.35, 1.0, 0.45), width=w * 0.5, height=h * 0.15, emit=e, glow=0.9)
    mix(a, (0.05, 0.05, 0.05), (np.abs(xx - w * 0.30) < w * 0.13) & (np.abs(yy - h * 0.52) < h * 0.03))
    mix(a, (0.05, 0.05, 0.05), (np.abs(xx - w * 0.70) < w * 0.17) & (np.abs(yy - h * 0.52) < h * 0.022))
    text(a, "COINS", w * 0.30, h * 0.64, (0.06, 0.08, 0.12), width=w * 0.26)
    text(a, "BILLS", w * 0.70, h * 0.64, (0.06, 0.08, 0.12), width=w * 0.26)
    mix(a, BLUE, yy > h * 0.80)
    text(a, "EXACT FARE", w * 0.5, h * 0.90, WHITE, width=w * 0.80, height=h * 0.10)
    a, e, w, h = dec("priority", (0.05, 0.27, 0.58), 0.4, 0.10)
    text(a, "PRIORITY SEATING", w * 0.5, h * 0.28, WHITE, width=w * 0.88, height=h * 0.20, emit=e, glow=0.15)
    text(a, "for seniors & people", w * 0.5, h * 0.58, WHITE, width=w * 0.74, emit=e, glow=0.15)
    text(a, "with disabilities", w * 0.5, h * 0.80, WHITE, width=w * 0.60, emit=e, glow=0.15)
    a, e, w, h = dec("ad1", (0.50, 0.78, 0.16), 0.45, 0.14)
    text(a, "TAP. RIDE. REPEAT.", w * 0.42, h * 0.36, WHITE, width=w * 0.74, height=h * 0.36, font=FONT_BLACK, emit=e, glow=0.2)
    text(a, "Get your Hop card at myhopcard.com", w * 0.42, h * 0.74, (0.04, 0.16, 0.30), width=w * 0.74, emit=e, glow=0.1)
    yy, xx = grid(h, w)
    mix(a, (0.02, 0.42, 0.62), np.hypot(xx - w * 0.90, yy - h * 0.5) < h * 0.38)
    text(a, "hop", w * 0.90, h * 0.47, WHITE, width=h * 0.54, font=FONT_BLACK)
    a, e, w, h = dec("ad2", WHITE, 0.45, 0.14)
    yy, xx = grid(h, w)
    mix(a, BLUE, yy < h * 0.26)
    text(a, "75  CESAR CHAVEZ / LOMBARD", w * 0.5, h * 0.13, WHITE, width=w * 0.70, height=h * 0.15)
    mix(a, AMBER, (np.abs(yy - h * 0.48) < 4) & (np.abs(xx - w * 0.5) < w * 0.43))
    for k, nm in enumerate(("St Johns", "Hollywood TC", "Belmont", "Hawthorne", "Division", "Milwaukie")):
        cx = w * (0.07 + 0.172 * k)
        mix(a, BLUE, np.hypot(xx - cx, yy - h * 0.48) < 8)
        mix(a, WHITE, np.hypot(xx - cx, yy - h * 0.48) < 4)
        text(a, nm, np.clip(cx, 38, w - 38), h * 0.76, BLUE, width=min(68, 8.5 * len(nm)), height=h * 0.16)
    a, e, w, h = dec("ad3", (0.08, 0.13, 0.22), 0.45, 0.14)
    yy, xx = grid(h, w)
    mix(a, (0.93, 0.50, 0.30), yy < h * 0.55 + 10 * np.sin(xx / 60))
    peak = h * 0.14 + np.abs(xx - w * 0.78) * 0.62
    mix(a, (0.32, 0.38, 0.52), (yy > peak) & (yy < h * 0.80))
    mix(a, WHITE, (yy > peak) & (yy < h * 0.34 + 5 * np.sin(xx / 7)))
    mix(a, (0.06, 0.20, 0.16), yy > h * 0.78 - 6 * np.abs(np.sin(xx / 9)))
    text(a, "KEEP PORTLAND MOVING", w * 0.34, h * 0.36, WHITE, width=w * 0.60, height=h * 0.22, font=FONT_BLACK, emit=e, glow=0.2)
    a, e, w, h = dec("exit", (0.05, 0.27, 0.58), 0.4, 0.12)
    text(a, "EXIT  -  STEP DOWN", w * 0.5, h * 0.5, WHITE, width=w * 0.88, height=h * 0.44, emit=e, glow=0.2)
    a, e, w, h = dec("holdon", YELLOW, 0.4, 0.12)
    text(a, "PLEASE HOLD ON", w * 0.5, h * 0.5, (0.05, 0.05, 0.05), width=w * 0.88, height=h * 0.46)
    a, e, w, h = dec("fan", WHITE, 0.4)
    yy, xx = grid(h, w)
    d = np.hypot(xx - w / 2, yy - h / 2)
    ang = np.arctan2(yy - h / 2, xx - w / 2)
    mix(a, (0.05, 0.055, 0.06), d < h * 0.45)
    mix(a, (0.25, 0.26, 0.28), (d < h * 0.43) & (np.sin(ang * 7 + d * 0.06) > 0.25))
    mix(a, (0.16, 0.17, 0.18), (d < h * 0.45) & ((d % 9) < 2.2))
    a, e, w, h = dec("emergency", (0.70, 0.03, 0.03), 0.4, 0.15)
    text(a, "EMERGENCY EXIT", w * 0.5, h * 0.32, WHITE, width=w * 0.90, height=h * 0.26, emit=e, glow=0.3)
    text(a, "PULL HANDLES, PUSH OUT", w * 0.5, h * 0.72, WHITE, width=w * 0.90, height=h * 0.17, emit=e, glow=0.3)
    for key, col in (("marker", (1.0, 0.56, 0.06)), ("redmarker", (0.90, 0.05, 0.04))):   # lit LED clearance lamps behind a ribbed lens
        a, e, w, h = dec(key, col, 0.14, 0.55)
        yy, xx = grid(h, w)
        glow = np.exp(-((xx / w - 0.5) / 0.30) ** 2 - ((yy / h - 0.5) / 0.34) ** 2) * (0.82 + 0.18 * np.sin(xx * 0.8))
        mix(a, (1.0, 0.86, 0.55) if key == "marker" else (1.0, 0.45, 0.38), glow * 0.7)
        e += np.array(col) * (glow * 0.45)[..., None]
    return alb, orm, np.clip(emi, 0, 1)


def glass_tint():
    """RGBA pane: neutral green-grey tint at 22 % with two soft sky reflections, so that it reads as glass from either side."""
    y, x = grid(256, 256)
    u, v = x / 256, 1 - y / 256
    d = u * 0.85 - v * 0.55
    sheen = 1.0 * smooth(-0.02, 0.05, d) * smooth(0.23, 0.16, d) + 0.45 * smooth(0.28, 0.31, d) * smooth(0.37, 0.34, d)
    sheen *= 0.35 + 0.65 * v
    edge = smooth(0.022, 0.008, np.minimum(np.minimum(u, 1 - u), np.minimum(v, 1 - v)))   # dark bonded border
    img = np.ones((256, 256, 4)) * (0.10, 0.19, 0.20, 0.205)
    img[..., :3] += (np.array((0.80, 0.90, 0.97)) - img[..., :3]) * (sheen * 0.92)[..., None]
    img[..., 3] += 0.07 * sheen
    img[..., :3] *= (1 - 0.9 * edge)[..., None]
    img[..., 3] = np.maximum(img[..., 3], 0.62 * edge)
    return np.clip(img, 0, 1)


def packed_rgba(name, rgba):
    """kit.packed_image() for a texture with an alpha channel: save -> reload -> pack."""
    path = kit.TMP / f"{name}.png"
    h, w, _ = rgba.shape
    gen = bpy.data.images.new(name + "_gen", w, h, alpha=True)
    gen.alpha_mode = "CHANNEL_PACKED"
    gen.pixels.foreach_set(np.flipud(rgba).astype(np.float32).ravel())
    gen.update()
    gen.filepath_raw, gen.file_format = str(path), "PNG"
    gen.save()
    bpy.data.images.remove(gen)
    img = bpy.data.images.load(str(path))
    img.name, img.alpha_mode = name, "CHANNEL_PACKED"
    img.pack()
    return img


FONT57 = {  # classic 5 x 7 LED matrix glyphs, one 5-bit row per entry
    "0": "0E11131519110E", "1": "040C040404040E", "2": "0E11010204081F", "3": "1F02040201110E", "4": "02060A121F0202", "5": "1F101E0101110E",
    "6": "0608101E11110E", "7": "1F010204080808", "9": "0E11110F01020C", "A": "0E11111F111111", "B": "1E11111E11111E", "C": "0E11101010110E",
    "D": "1C12111111121C", "E": "1F10101E10101F", "F": "1F10101E101010", "G": "0E11101711110F", "H": "1111111F111111", "I": "0E04040404040E",
    "L": "1010101010101F", "M": "111B1515111111", "N": "11191915131311", "O": "0E11111111110E", "P": "1E11111E101010", "Q": "0E11111115120D",
    "R": "1E11111E141211", "S": "0F10100E01011E", "T": "1F040404040404", "U": "1111111111110E", "V": "11111111110A04", "W": "1111111515150A",
    "Z": "1F01020408101F", "/": "01020204080810", " ": "00000000000000", "-": "0000001F000000",
}
LED_FRONT = (0, 0, 1000, 176)             # px inside a 256 px row: front & side sign (125 x 22 dots)
LED_REAR = (0, 184, 184, 64)              # route number only (23 x 8 dots)


def led_signs():
    """Amber dot-matrix signs, 8 px per dot. Row 3 is the red STOP REQUESTED sign."""
    lit = np.zeros((128, 128))

    def put(s, cx, cy, k=1, left=None):
        w = len(s) * 6 * k - k
        x0 = left if left is not None else cx - w // 2
        for i, ch in enumerate(s):
            rows = bytes.fromhex(FONT57[ch])
            for r in range(7):
                for c in range(5):
                    if rows[r] >> (4 - c) & 1:
                        lit[cy + r * k:cy + (r + 1) * k, x0 + (i * 6 + c) * k:x0 + (i * 6 + c + 1) * k] = 1
    for row, (num, a, b) in enumerate((("75", "CESAR CHAVEZ", "/ LOMBARD"), ("14", "HAWTHORNE", "TO FOSTER RD"), ("15", "BELMONT", "TO NW 23RD AVE"))):
        y = row * 32
        put(num, 0, y + 4, 2, left=3)
        put(a, 77, y + 2)
        put(b, 77, y + 13)
        put(num, 11, y + 24 - 1 + 0)
    put("STOP REQUESTED", 62, 96 + 7)
    y, x = grid(1024, 1024)
    r = np.hypot(x % 8 - 4, y % 8 - 4)
    dot = smooth(3.9, 2.7, r)
    on = np.kron(lit, np.ones((8, 8)))
    col = np.where((y < 768)[..., None], np.array((1.0, 0.60, 0.07)), np.array((1.0, 0.10, 0.05)))
    return np.clip(0.012 + col * (dot * (0.045 + 0.955 * on))[..., None], 0, 1)


def build_materials():
    img = {"livery": kit.packed_image("v15_bus_livery", livery(), False)}
    alb, orm, emi = atlas()
    img["atlas"], img["orm"], img["emission"] = (kit.packed_image("v15_bus_" + n, v, n == "orm") for n, v in (("atlas", alb), ("orm", orm), ("emission", emi)))
    img["led"] = kit.packed_image("v15_bus_led", led_signs(), False)
    mats = {}

    def new(name):
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        m.use_backface_culling = True
        nt = m.node_tree
        b = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
        mats[name] = m

        def tex(k):
            t = nt.nodes.new("ShaderNodeTexImage")
            t.image = img[k]
            return t.outputs["Color"]
        return m, nt, b, tex
    _, nt, b, tex = new("TriMetLivery")
    nt.links.new(tex("livery"), b.inputs["Base Color"])
    b.inputs["Roughness"].default_value, b.inputs["Metallic"].default_value = 0.24, 0.0
    _, nt, b, tex = new("TriMetAtlas")
    nt.links.new(tex("atlas"), b.inputs["Base Color"])
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(tex("orm"), sep.inputs["Color"])
    nt.links.new(sep.outputs["Green"], b.inputs["Roughness"])
    nt.links.new(sep.outputs["Blue"], b.inputs["Metallic"])
    nt.links.new(tex("emission"), b.inputs["Emission Color"])
    b.inputs["Emission Strength"].default_value = 2.2
    _, nt, b, tex = new("TriMetLED")
    b.inputs["Base Color"].default_value = (0.01, 0.01, 0.012, 1)
    b.inputs["Roughness"].default_value = 0.25
    nt.links.new(tex("led"), b.inputs["Emission Color"])
    b.inputs["Emission Strength"].default_value = 3.6
    m, nt, b, _ = new("TriMetTintedGlass")
    pane = nt.nodes.new("ShaderNodeTexImage")
    pane.image = packed_rgba("v15_bus_glass", glass_tint())
    nt.links.new(pane.outputs["Color"], b.inputs["Base Color"])
    nt.links.new(pane.outputs["Alpha"], b.inputs["Alpha"])
    b.inputs["Roughness"].default_value, b.inputs["Metallic"].default_value = 0.04, 0.0
    m.surface_render_method = "BLENDED"
    m.use_backface_culling = False                       # one pane, seen from the street and from the seats
    return mats


# =============================================================================
# MESH BUILDER (Godot space)
# =============================================================================

def rot(ax, deg):
    return Matrix.Rotation(math.radians(deg), 4, ax)


class Mesh:
    def __init__(self, name, pivot=(0, 0, 0)):
        self.name, self.pivot = name, Vector(pivot)
        self.v, self.f, self.uv, self.m, self.flat = [], [], [], [], []
        self.mats = []
        self.xf = Matrix.Identity(4)

    def _mi(self, mat):
        if mat not in self.mats:
            self.mats.append(mat)
        return self.mats.index(mat)

    def face(self, pts, uvs, mat, facing=None, flat=False):
        """Adds a polygon. `facing` flips it if it looks the other way."""
        p = [self.xf @ Vector(q) for q in pts]
        if facing is not None:
            n = (p[1] - p[0]).cross(p[2] - p[0])
            if n.length < 1e-10:
                n = (p[2] - p[0]).cross(p[3] - p[0])
            if n.dot(self.xf.to_3x3() @ Vector(facing)) < 0:
                p, uvs = p[::-1], list(uvs)[::-1]
        i = len(self.v)
        self.v += p
        self.f.append(list(range(i, i + len(p))))
        self.uv.append(list(uvs))
        self.m.append(self._mi(mat))
        self.flat.append(flat)

    def sw(self, pts, key, facing=None):
        """Polygon in a plain swatch or a tiled surface of the atlas."""
        if key in SWATCH:
            c, r = SWATCH[key][:2]
            x0, y0, span = c * 128 + 24, r * 128 + 24, 80
            size = 0.6
        else:
            x0, y0 = TILE[key]
            x0, y0, span, size = x0 + 6, y0 + 6, 244, TILE_M[key]
        p = [Vector(q) for q in pts]
        n = Vector((0, 0, 0))
        for i in range(len(p)):
            n += p[i].cross(p[(i + 1) % len(p)])
        ax = max(range(3), key=lambda i: abs(n[i]))
        iu, iv = ((2, 1), (0, 2), (0, 1))[ax]
        q = np.array([(a[iu], a[iv]) for a in p])
        q = (q - q.min(0)) / size
        q = q / np.maximum(1.0, q.max(0))
        self.face(pts, [((x0 + u * span) / 1024, 1 - (y0 + (1 - v) * span) / 1024) for u, v in q], "TriMetAtlas", facing)

    def strip(self, z0, z1, rect, key, facing, tile=None):
        """Long surface cut into pieces of at most one texture tile. rect(z0, z1) -> 4 points."""
        n = max(1, math.ceil((z1 - z0) / (tile or TILE_M.get(key, 1e9)) - 1e-6))
        for i in range(n):
            self.sw(rect(z0 + (z1 - z0) * i / n, z0 + (z1 - z0) * (i + 1) / n), key, facing)

    def decal(self, pts, key, facing, mat="TriMetAtlas"):
        """pts: bottom left, bottom right, top right, top left as read."""
        x, y, w, h = DECAL[key]
        u0, u1, v0, v1 = (x + 2) / 1024, (x + w - 2) / 1024, 1 - (y + h - 2) / 1024, 1 - (y + 2) / 1024
        self.face(pts, [(u0, v0), (u1, v0), (u1, v1), (u0, v1)], mat, facing)

    def led(self, pts, region, row, facing):
        x, y, w, h = region
        y += row * 256
        self.face(pts, [(x / 1024, 1 - (y + h) / 1024), ((x + w) / 1024, 1 - (y + h) / 1024), ((x + w) / 1024, 1 - y / 1024), (x / 1024, 1 - y / 1024)], "TriMetLED", facing)

    def glass(self, pts, facing, u=(0.0, 1.0)):
        """u: the part of the pane's width this piece covers, for panes made of several pieces."""
        self.face(pts, [(u[0], 0), (u[1], 0), (u[1], 1), (u[0], 1)][:len(pts)], "TriMetTintedGlass", facing)

    def lamp(self, lo, hi, side, key):
        """Clearance lamp: a small body with a lit lens on the face named by `side`, e.g. "+x"."""
        self.box(lo, hi, "plastic", skip=side)
        ax, out = "xyz".index(side[1]), side[0] == "+"
        b = 2 if ax == 0 else 0
        p = [[0.0, 0.0, 0.0] for _ in range(4)]
        for q, (u, v) in zip(p, ((0, 0), (1, 0), (1, 1), (0, 1))):
            q[ax], q[b], q[1] = (lo, hi)[out][ax], (lo, hi)[u][b], (lo, hi)[v][1]
        f = [0, 0, 0]
        f[ax] = 1 if out else -1
        self.decal(p, key, f)

    def box(self, lo, hi, key, skip="", keys=None, bevel=0.0):
        """Axis-aligned box by its corners. skip: faces left out, e.g. "-y+x". bevel chamfers the vertical-view edges."""
        keys = keys or {}
        lo, hi = Vector(lo), Vector(hi)
        if bevel > 0:
            self._bevel_box(lo, hi, key, bevel)
            return
        for ax in range(3):
            for s in (-1, 1):
                nm = "-+"[s > 0] + "xyz"[ax]
                if nm in skip:
                    continue
                a, b = [i for i in range(3) if i != ax]
                pts = []
                for u, v in ((0, 0), (1, 0), (1, 1), (0, 1)):
                    p = [0, 0, 0]
                    p[ax] = (lo, hi)[s > 0][ax]
                    p[a], p[b] = (lo, hi)[u][a], (lo, hi)[v][b]
                    pts.append(p)
                f = [0, 0, 0]
                f[ax] = s
                self.sw(pts, keys.get(nm, key), f)

    def _bevel_box(self, lo, hi, key, q):
        c, h = (lo + hi) / 2, (hi - lo) / 2
        tmp = bmesh.new()
        for sx in (-1, 1):
            for sy in (-1, 1):
                for sz in (-1, 1):
                    for k in ((q, q, 0), (q, 0, q), (0, q, q)):
                        tmp.verts.new((c.x + sx * (h.x - k[0]), c.y + sy * (h.y - k[1]), c.z + sz * (h.z - k[2])))
        bmesh.ops.convex_hull(tmp, input=tmp.verts[:])
        bmesh.ops.dissolve_limit(tmp, angle_limit=0.01, verts=tmp.verts[:], edges=tmp.edges[:])
        bmesh.ops.recalc_face_normals(tmp, faces=tmp.faces[:])
        for f in tmp.faces:
            self.sw([tuple(v.co) for v in f.verts], key, tuple(f.normal))
        tmp.free()

    def tube(self, pts, r, key, segs=6, caps=True, closed=False):
        p = [Vector(q) for q in pts]
        n = len(p)
        rings = []
        up = None
        for i in range(n):
            a, b = p[(i - 1) % n] if closed or i else p[i], p[(i + 1) % n] if closed or i < n - 1 else p[i]
            d = (b - a).normalized()
            up = d.orthogonal().normalized() if up is None else (up - d * up.dot(d)).normalized()
            w = d.cross(up)
            k = 1.0
            if 0 < i < n - 1 or closed:
                k = 1 / max(0.6, math.cos((p[i] - a).angle(b - p[i], 0.0) / 2))
            rings.append([p[i] + (up * math.cos(t) + w * math.sin(t)) * r * k for t in (2 * PI * j / segs for j in range(segs))])
        for i in range(n if closed else n - 1):
            A, B = rings[i], rings[(i + 1) % n]
            mid = (p[i] + p[(i + 1) % n]) / 2
            for j in range(segs):
                k = (j + 1) % segs
                q = [A[j], A[k], B[k], B[j]]
                self.sw(q, key, sum(q, Vector()) / 4 - mid)
        if caps and not closed:
            self.sw(rings[0], key, p[0] - p[1])
            self.sw(rings[-1], key, p[-1] - p[-2])

    def lathe_x(self, prof, segs, key_of, side=1, phase=-PI / 2):
        """Revolves (x, r) points around the X axis. key_of(i) names the material of ring segment i."""
        for i in range(len(prof) - 1):
            (x0, r0), (x1, r1) = prof[i], prof[i + 1]
            for j in range(segs):
                a, b = phase + 2 * PI * j / segs, phase + 2 * PI * (j + 1) / segs
                q = [(x0 * side, r0 * math.sin(a), r0 * math.cos(a)), (x0 * side, r0 * math.sin(b), r0 * math.cos(b)),
                     (x1 * side, r1 * math.sin(b), r1 * math.cos(b)), (x1 * side, r1 * math.sin(a), r1 * math.cos(a))]
                if r0 < 1e-6:
                    q = [q[0], q[2], q[3]]
                elif r1 < 1e-6:
                    q = [q[0], q[1], q[2]]
                m = (a + b) / 2
                dx, dr = x1 - x0, r1 - r0                                 # outward = to the right of the profile direction
                self.sw(q, key_of(i), (-dr * side, dx * math.sin(m), dx * math.cos(m)))

    def extrude(self, prof, widths, key_of, axis=0):
        """Closed side profile [(z, y)] swept along X. widths: [(x, inset)], where inset pulls the outline in at the ends."""
        c = np.mean(np.array(prof), 0)
        rings = []
        for x, ins in widths:
            ring = []
            n = len(prof)
            for i in range(n):
                a, b = np.array(prof[i - 1]), np.array(prof[(i + 1) % n])
                t = b - a
                nr = np.array((t[1], -t[0])) / max(np.hypot(*t), 1e-9)
                ring.append(np.array(prof[i]) - nr * ins)
            rings.append([(x, q[1], q[0]) for q in ring])
        area = sum(prof[i - 1][0] * prof[i][1] - prof[i][0] * prof[i - 1][1] for i in range(len(prof)))
        sgn = 1 if area > 0 else -1
        for A, B in zip(rings, rings[1:]):
            for i in range(len(prof)):
                k = (i + 1) % len(prof)
                t = np.array(prof[k]) - np.array(prof[i])
                self.sw([A[i], A[k], B[k], B[i]], key_of(i), (0, -t[0] * sgn, t[1] * sgn))
        self.sw(rings[0], key_of(-1), (-1, 0, 0))
        self.sw(rings[-1], key_of(-1), (1, 0, 0))

    def tris(self):
        return sum(len(f) - 2 for f in self.f)

    def finish(self, mats, root):
        bm = bmesh.new()
        uvl = bm.loops.layers.uv.new("UVMap")
        vs = [bm.verts.new(G2B @ (v - self.pivot)) for v in self.v]
        for idx, uvs, mi in zip(self.f, self.uv, self.m):
            f = bm.faces.new([vs[i] for i in idx])
            f.material_index, f.smooth = mi, True
            for lp, uv in zip(f.loops, uvs):
                lp[uvl].uv = uv
        bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=2e-5)
        bmesh.ops.dissolve_degenerate(bm, edges=bm.edges[:], dist=1e-5)
        bmesh.ops.triangulate(bm, faces=bm.faces[:])
        bm.normal_update()
        for e in bm.edges:
            e.smooth = len(e.link_faces) == 2 and e.calc_face_angle(0.0) < math.radians(38)
        me = bpy.data.meshes.new(self.name)
        bm.to_mesh(me)
        bm.free()
        for m in self.mats:
            me.materials.append(mats[m])
        ob = bpy.data.objects.new(self.name, me)
        ob.location = G2B @ self.pivot
        ob.parent = root
        bpy.context.scene.collection.objects.link(ob)
        return ob


# =============================================================================
# SHELL
# =============================================================================

WIN_L = [(-5.35, -4.36), (-4.20, -2.92), (-2.84, -1.50), (-1.42, -0.08), (0.08, 1.34), (1.42, 2.72), (2.80, 4.10), (4.18, 4.98)]
WIN_R = [(-5.62, -5.22), (-3.98, -2.92), (-2.84, -1.76), (-1.68, -0.72), (0.52, 1.34), (1.42, 2.72), (2.80, 4.10), (4.18, 4.98)]
DOOR_HALF = 0.53                          # opening in the skin


def liv_uv(z, y, rear):
    u = (z + HL) / HL - (1.0 if rear else 0.0)
    v = (LIV_Y1 - y) / (LIV_Y1 - LIV_Y0) * LIV_H + (LIV_H if rear else 0)
    return (min(max(u, 0.001), 0.999), 1 - min(max(v, 1.0 + (LIV_H if rear else 0)), LIV_H * (2 if rear else 1) - 1.0) / 1024)


def skin(b, side, quad_zy):
    """Painted outer panel from [(z, y)] points. Panels are cut at z = 0, where the livery texture changes strips."""
    rear = sum(p[0] for p in quad_zy) > 0
    b.face([(side * HW, y, z) for z, y in quad_zy], [liv_uv(z, y, rear) for z, y in quad_zy], "TriMetLivery", (side, 0, 0))


def cut(spans, holes):
    """Parts of `spans` outside `holes`, split at 0."""
    out = []
    for a, b in spans:
        edges = sorted({a, b, *[e for h in holes for e in h if a < e < b], *([0.0] if a < 0 < b else [])})
        out += [(p, q) for p, q in zip(edges, edges[1:]) if not any(h[0] - 1e-6 <= p and q <= h[1] + 1e-6 for h in holes)]
    return out


def arch_y(z, axle):
    return WHEEL_R + math.sqrt(max(ARCH_R ** 2 - (z - axle) ** 2, 0))


def emit_side(b, side):
    wins = WIN_R if side > 0 else WIN_L
    doors = [(c - DOOR_HALF, c + DOOR_HALF) for c in DOORS.values()] if side > 0 else []
    ah = math.sqrt(ARCH_R ** 2 - (WHEEL_R - SKIRT) ** 2)
    arches = [(AXLE_F - ah, AXLE_F + ah), (AXLE_R - ah, AXLE_R + ah)]
    s = side
    # Lower panels with real wheel cut-outs, window posts, cantrail
    for z0, z1 in cut([(SIDE_F, SIDE_R)], doors + arches):
        skin(b, s, [(z0, SKIRT), (z1, SKIRT), (z1, SILL), (z0, SILL)])
    for (a0, a1), axle in zip(arches, (AXLE_F, AXLE_R)):
        deep = s * (0.76 if axle == AXLE_F else 0.64)                                       # liner stays inside the wheel box
        k_lip = (ARCH_R + 0.05) / ARCH_R
        zs = [axle - ah * math.cos(PI * k / 12) for k in range(13)]
        for z0, z1 in zip(zs, zs[1:]):
            y0, y1 = arch_y(z0, axle), arch_y(z1, axle)
            skin(b, s, [(z0, y0), (z1, y1), (z1, SILL), (z0, SILL)])
            b.sw([(s * HW, y0, z0), (s * HW, y1, z1), (deep, y1, z1), (deep, y0, z0)], "rubber", (0, WHEEL_R - (y0 + y1) / 2, axle - (z0 + z1) / 2))
            b.sw([(s * (HW + 0.012), y0, z0), (s * (HW + 0.012), y1, z1), (s * (HW + 0.012), WHEEL_R + (y1 - WHEEL_R) * k_lip, axle + (z1 - axle) * k_lip),
                  (s * (HW + 0.012), WHEEL_R + (y0 - WHEEL_R) * k_lip, axle + (z0 - axle) * k_lip)],
                 "rubber", (s, 0, 0))                                                   # rubber fender lip
        b.sw([(deep, SKIRT, a0), (deep, SKIRT, a1), (deep, WHEEL_R + ARCH_R, a1), (deep, WHEEL_R + ARCH_R, a0)], "rubber", (s, 0, 0))
    for z0, z1 in cut([(SIDE_F, SIDE_R)], doors + wins):
        skin(b, s, [(z0, SILL), (z1, SILL), (z1, HEAD), (z0, HEAD)])
    for z0, z1 in cut([(SIDE_F, SIDE_R)], []):
        skin(b, s, [(z0, HEAD), (z1, HEAD), (z1, CANT), (z0, CANT)])
    # Inside lining
    f = (-s, 0, 0)
    for z0, z1 in cut([(IN_F, 5.75)], doors):
        y0 = FLOOR if z0 < STEP1 else DECK
        b.sw([(s * WI, y0, z0), (s * WI, y0, z1), (s * WI, SILL, z1), (s * WI, SILL, z0)], "panel", f)
    for z0, z1 in cut([(IN_F, 5.75)], doors + wins):
        b.sw([(s * WI, SILL, z0), (s * WI, SILL, z1), (s * WI, HEAD, z1), (s * WI, HEAD, z0)], "panel", f)
    b.sw([(s * WI, HEAD, IN_F), (s * WI, HEAD, 5.75), (s * WI, 2.58, 5.75), (s * WI, 2.58, IN_F)], "panel", f)
    b.sw([(s * WI, 2.58, IN_F), (s * WI, 2.58, 5.75), (s * 0.98, CEIL, 5.75), (s * 0.98, CEIL, IN_F)], "ceiling", (-s, -1, 0))
    # Windows: dark reveals, pane, slider bar
    for z0, z1 in wins:
        for (za, ya, zb, yb), fc in (((z0, SILL, z1, SILL), (0, 1, 0)), ((z0, HEAD, z1, HEAD), (0, -1, 0)), ((z0, SILL, z0, HEAD), (0, 0, 1)), ((z1, SILL, z1, HEAD), (0, 0, -1))):
            b.sw([(s * HW, ya, za), (s * HW, yb, zb), (s * WI, yb, zb), (s * WI, ya, za)], "charcoal", fc)
        b.glass([(s * 1.284, SILL, z0), (s * 1.284, SILL, z1), (s * 1.284, HEAD, z1), (s * 1.284, HEAD, z0)], (s, 0, 0))
        if z1 - z0 > 0.9:
            b.box((min(s * 1.276, s * 1.291), 2.06, z0), (max(s * 1.276, s * 1.291), 2.10, z1), "charcoal", skip="-z+z")
    # Doorways: threshold, jambs, header
    for z0, z1 in doors:
        b.sw([(WI, FLOOR, z0), (HW, FLOOR, z0), (HW, FLOOR, z1), (WI, FLOOR, z1)], "yellow", (0, 1, 0))
        b.sw([(HW, SKIRT, z0), (HW, SKIRT, z1), (HW, FLOOR, z1), (HW, FLOOR, z0)], "yellow", (1, 0, 0))
        for z, d in ((z0, 1), (z1, -1)):
            b.sw([(WI, FLOOR, z), (HW, FLOOR, z), (HW, HEAD, z), (WI, HEAD, z)], "charcoal", (0, 0, d))
        b.sw([(WI, HEAD, z0), (HW, HEAD, z0), (HW, HEAD, z1), (WI, HEAD, z1)], "charcoal", (0, -1, 0))
        b.box((1.17, HEAD, z0 + 0.03), (WI, 2.56, z1 - 0.03), "plastic", skip="+x")     # door operator housing
    # Lettering reads nose-first on neither side: left to right as seen from the street
    x = s * (HW + 0.004)

    def sign(key, z0, z1, y0, y1):
        a, c = (z0, z1) if s < 0 else (z1, z0)
        b.decal([(x, y0, a), (x, y0, c), (x, y1, c), (x, y1, a)], key, (s, 0, 0))
    sign("trimet", 0.72, 2.66, 0.375, 0.763)
    sign("trimet_small", -1.30, -0.42, 2.515, 2.735)
    b.box((min(s * HW, s * 1.303), 1.02, 4.72), (max(s * HW, s * 1.303), 1.08, 4.84), "orange")     # side marker / repeaters
    b.box((min(s * HW, s * 1.303), 0.58, -2.66), (max(s * HW, s * 1.303), 0.64, -2.52), "orange")
    for z, key in ((-5.45, "marker"), (0.06, "marker"), (5.72, "redmarker")):              # roofline clearance lamps
        b.lamp((min(s * 1.285, s * 1.309), 2.755, z - 0.055), (max(s * 1.285, s * 1.309), 2.792, z + 0.055), "+x" if s > 0 else "-x", key)
    # Engine bay louvres behind the last axle
    b.sw([(s * (HW + 0.003), 0.42, 4.50), (s * (HW + 0.003), 0.42, 5.45), (s * (HW + 0.003), 0.86, 5.45), (s * (HW + 0.003), 0.86, 4.50)], "grille", (s, 0, 0))


def front_z(x, y):
    a = abs(x) / HW
    return FRONT_Z + 0.28 * a ** 4 + max(0.0, y - 1.05) * 0.045 * (1 - a ** 4)      # raked glass, upright corners


def rear_z(x, y):
    return REAR_Z - 0.10 * (abs(x) / HW) ** 6


XS = [-1.295, -1.22, -1.08, -0.86, -0.55, 0.0, 0.55, 0.86, 1.08, 1.22, 1.295]
REAR_WIN = (0.78, 1.74, 2.26)             # rear emergency exit: half width, sill, head
XS_R = sorted(XS + [-REAR_WIN[0], REAR_WIN[0]])


def emit_ends(b):
    def row(fn, y0, y1, key, fz, xs=XS, glass=False, dz=0.0, sub=None):
        for x0, x1 in zip(xs, xs[1:]):
            q = [(x0, y0, fn(x0, y0) + dz), (x1, y0, fn(x1, y0) + dz), (x1, y1, fn(x1, y1) + dz), (x0, y1, fn(x0, y1) + dz)]
            b.glass(q, (0, 0, fz), [(x - xs[0]) / (xs[-1] - xs[0]) for x in (x0, x1)]) if glass else b.sw(q, key, (0, 0, fz))
    # Nose: blue apron, amber line, white cowl, panoramic windshield, destination sign box
    row(front_z, SKIRT, 0.67, "blue", -1)
    row(front_z, 0.67, 0.745, "amber", -1)
    row(front_z, 0.745, 1.05, "white", -1)
    row(front_z, 1.05, HEAD, "", -1, XS[1:-1], glass=True)
    for x0, x1 in ((-1.295, -1.22), (1.22, 1.295)):
        row(front_z, 1.05, HEAD, "charcoal", -1, [x0, x1])
    row(front_z, HEAD, 2.84, "charcoal", -1)
    row(front_z, 2.84, 2.87, "white", -1)
    for x in (-1.22, 1.22):                                                              # inner faces of the pillars
        b.sw([(x, 1.05, front_z(x, 1.05)), (x, HEAD, front_z(x, HEAD)), (math.copysign(WI, x), HEAD, -5.60), (math.copysign(WI, x), 1.05, -5.60)], "plastic", (-x, 0, 1))
    b.tube([(0, 1.05, front_z(0, 1.05) + 0.01), (0, HEAD, front_z(0, HEAD) + 0.01)], 0.014, "charcoal", 4, caps=False)
    b.sw([(-WI, HEAD, -5.60), (WI, HEAD, -5.60), (WI, 2.60, -5.45), (-WI, 2.60, -5.45)], "plastic", (0, -0.6, 1))        # sign box, from inside
    b.sw([(-WI, 2.60, -5.45), (WI, 2.60, -5.45), (WI, CEIL, -5.45), (-WI, CEIL, -5.45)], "panel", (0, 0, 1))
    row(lambda x, y: front_z(x, HEAD) if y == 0 else -5.60, 0, 0, "plastic", 1, [0, 0])
    for x0, x1 in zip(XS, XS[1:]):
        b.sw([(x0, HEAD, front_z(x0, HEAD)), (x1, HEAD, front_z(x1, HEAD)), (x1, HEAD, -5.60), (x0, HEAD, -5.60)], "plastic", (0, -1, 0))
    # Energy-absorbing bumpers reach the full 12.19 m
    for sgn, key in ((-1, "rubber"), (1, "rubber")):
        fn = front_z if sgn < 0 else rear_z
        for x0, x1 in zip(XS, XS[1:]):
            def z_at(x):
                return sgn * HL + (fn(x, 0.4) - fn(0, 0.4))
            b.sw([(x0, 0.30, z_at(x0)), (x1, 0.30, z_at(x1)), (x1, 0.53, z_at(x1)), (x0, 0.53, z_at(x0))], key, (0, 0, sgn))
            for y, d in ((0.53, 1), (0.30, -1)):
                b.sw([(x0, y, z_at(x0)), (x1, y, z_at(x1)), (x1, y, fn(x1, y)), (x0, y, fn(x0, y))], key, (0, d, 0))
    # Headlamp clusters: two LED projectors and a turn signal in a dark bezel, wrapped on the corner
    for s in (-1, 1):
        def on(x, y, d):
            return (x, y, front_z(x, y) - d)
        xs = [0.80, 0.95, 1.08, 1.19]
        for xa, xb in zip(xs, xs[1:]):
            b.sw([on(s * xa, 0.69, 0.010), on(s * xb, 0.69, 0.010), on(s * xb, 0.93, 0.010), on(s * xa, 0.93, 0.010)], "charcoal", (0, 0, -1))
        for cx, r in ((0.89, 0.060), (1.03, 0.060)):
            ring = [(s * cx + r * math.cos(t), 0.83 + r * math.sin(t)) for t in (2 * PI * k / 12 for k in range(12))]
            b.sw([on(px, py, 0.018) for px, py in ring], "lens", (0, 0, -1))
        b.sw([on(s * 1.10, 0.77, 0.018), on(s * 1.185, 0.77, 0.018), on(s * 1.185, 0.89, 0.018), on(s * 1.10, 0.89, 0.018)], "orange", (0, 0, -1))
        b.sw([on(s * 0.84, 0.71, 0.018), on(s * 1.08, 0.71, 0.018), on(s * 1.08, 0.75, 0.018), on(s * 0.84, 0.75, 0.018)], "lens", (0, 0, -1))
        # Wipers
        b.tube([(s * 0.30, 1.07, FRONT_Z - 0.03), (s * 0.62, 1.32, FRONT_Z - 0.022)], 0.010, "rubber", 4)
        b.tube([(s * 0.34, 1.10, FRONT_Z - 0.015), (s * 0.98, 1.58, front_z(0.98, 1.58) - 0.014)], 0.008, "rubber", 4)
        # High-mount transit mirrors: arm, housing, glass
        b.tube([(s * 1.24, 2.50, -5.72), (s * 1.38, 2.52, -5.90), (s * 1.42, 2.40, -5.94)], 0.017, "rubber", 6)
        b.box((min(s * 1.32, s * 1.54), 1.98, -5.985), (max(s * 1.32, s * 1.54), 2.42, -5.895), "rubber", bevel=0.022)
        for y0, y1 in ((2.01, 2.14), (2.16, 2.39)):
            b.sw([(s * 1.345, y0, -5.893), (s * 1.515, y0, -5.893), (s * 1.515, y1, -5.893), (s * 1.345, y1, -5.893)], "chrome", (0, 0, 1))
    for x in (-0.95, -0.18, 0.0, 0.18, 0.95):                                            # clearance lamps
        b.lamp((x - 0.045, 2.880, -5.885), (x + 0.045, 2.925, -5.80), "-z", "marker")
        b.lamp((x - 0.045, 2.880, 5.96), (x + 0.045, 2.925, 6.035), "+z", "redmarker")

    def decal_front(key, cx, w, y0, y1, d=0.008):
        b.decal([(cx + w / 2, y0, FRONT_Z - d), (cx - w / 2, y0, FRONT_Z - d), (cx - w / 2, y1, FRONT_Z - d), (cx + w / 2, y1, FRONT_Z - d)], key, (0, 0, -1))
    decal_front("plate", 0.0, 0.305, 0.545, 0.697, 0.012)
    decal_front("trimet_small", 0.0, 0.84, 0.79, 1.00)
    # Sportworks 2-bike rack, folded up against the nose
    for z, x in ((-6.060, 0.78), (-6.022, 0.70)):
        b.tube([(-x, 0.545, z), (-x, 1.00, z), (-x + 0.06, 1.06, z), (x - 0.06, 1.06, z), (x, 1.00, z), (x, 0.545, z)], 0.016, "rubber", 6)
    for y in (0.60, 0.99):                                                               # wheel trays
        b.box((-0.76, y - 0.022, -6.075), (0.76, y + 0.022, -6.050), "rubber")
    for x in (-0.44, 0.44):
        b.tube([(x, 0.60, -6.045), (x * 0.90, 0.80, -6.066), (x * 0.90, 1.02, -6.066)], 0.012, "steel", 5)
        b.tube([(x * 0.55, 0.60, -6.045), (x * 0.55, 1.04, -6.045)], 0.012, "steel", 5)
    b.box((-0.10, 0.74, -6.072), (0.10, 0.775, -6.040), "yellow")                        # release handle

    # Tail: blue engine door with louvres, amber line sweeping round, LED lamp columns
    wx, wy0, wy1 = REAR_WIN
    row(rear_z, SKIRT, wy0, "blue", 1, XS_R)
    for xs in (XS_R[:XS_R.index(-wx) + 1], XS_R[XS_R.index(wx):]):
        row(rear_z, wy0, wy1, "blue", 1, xs)
    row(rear_z, wy1, 2.84, "blue", 1, XS_R)
    row(rear_z, 2.84, 2.87, "white", 1, XS_R)
    zr = REAR_Z + 0.003

    def rear(x0, x1, y0, y1, key, d=0.003):
        b.sw([(x0, y0, zr + d), (x1, y0, zr + d), (x1, y1, zr + d), (x0, y1, zr + d)], key, (0, 0, 1))
    rear(-0.80, 0.80, 0.88, 1.28, "grille")
    rear(-0.80, 0.80, 1.625, 1.670, "amber", 0.001)
    for x in (-0.82, 0.82):
        rear(x - 0.005, x + 0.005, 0.56, 1.60, "charcoal", 0.001)
    # Emergency exit window: pane, rubber surround outside, deep reveal through the bulkhead
    zo, zi = REAR_Z - 0.004, 5.75
    b.glass([(-wx, wy0, zo), (wx, wy0, zo), (wx, wy1, zo), (-wx, wy1, zo)], (0, 0, 1))
    for (xa, ya, xb, yb), fc in (((-wx, wy0, wx, wy0), (0, 1, 0)), ((-wx, wy1, wx, wy1), (0, -1, 0)), ((-wx, wy0, -wx, wy1), (1, 0, 0)), ((wx, wy0, wx, wy1), (-1, 0, 0))):
        b.sw([(xa, ya, zi), (xb, yb, zi), (xb, yb, REAR_Z), (xa, ya, REAR_Z)], "charcoal", fc)
    for x0, x1, y0, y1 in ((-wx - 0.035, wx + 0.035, wy0 - 0.035, wy0), (-wx - 0.035, wx + 0.035, wy1, wy1 + 0.035), (-wx - 0.035, -wx, wy0, wy1), (wx, wx + 0.035, wy0, wy1)):
        rear(x0, x1, y0, y1, "rubber", 0.002)
    for s in (-1, 1):
        for y, key in ((1.10, "red"), (1.26, "orange"), (1.42, "red"), (0.94, "lens"), (2.60, "red")):
            z = rear_z(1.06, 0) + 0.004
            n = 10
            for k, (r0, r1, m, d) in enumerate(((0.062, 0.050, "charcoal", 0.004), (0.050, 0.0, key, 0.006))):
                for j in range(n):
                    a, c = 2 * PI * j / n, 2 * PI * (j + 1) / n
                    q = [(s * 1.05 + r0 * math.cos(a), y + r0 * math.sin(a), z + d), (s * 1.05 + r0 * math.cos(c), y + r0 * math.sin(c), z + d)]
                    q += [(s * 1.05 + r1 * math.cos(c), y + r1 * math.sin(c), z + d), (s * 1.05 + r1 * math.cos(a), y + r1 * math.sin(a), z + d)] if r1 else [(s * 1.05, y, z + d)]
                    b.sw(q, m, (0, 0, 1))

    def decal_rear(key, cx, w, y0, y1):
        b.decal([(cx - w / 2, y0, zr + 0.006), (cx + w / 2, y0, zr + 0.006), (cx + w / 2, y1, zr + 0.006), (cx - w / 2, y1, zr + 0.006)], key, (0, 0, 1))
    decal_rear("plate", 0.0, 0.305, 0.66, 0.812)
    decal_rear("trimet", 0.0, 1.35, 1.325, 1.595)
    decal_rear("org", -0.50, 0.58, 0.655, 0.80)
    rear(-0.40, 0.40, 2.32, 2.66, "charcoal", 0.001)
    for x0, x1, y0, y1 in ((-WI, WI, DECK, wy0), (-WI, WI, wy1, CEIL), (-WI, -wx, wy0, wy1), (wx, WI, wy0, wy1)):    # bulkhead round the window
        b.sw([(x0, y0, zi), (x1, y0, zi), (x1, y1, zi), (x0, y1, zi)], "panel", (0, 0, -1))


def emit_roof(b):
    prof = [(HW, CANT), (1.275, 2.87), (1.20, 2.925), (1.05, 2.95), (0.0, ROOF)]
    prof = prof + [(-x, y) for x, y in prof[-2::-1]]
    z0, z1 = -5.62, 5.98
    for (xa, ya), (xb, yb) in zip(prof, prof[1:]):
        b.sw([(xa, ya, z0), (xb, yb, z0), (xb, yb, z1), (xa, ya, z1)], "white", ((xa + xb) / 2, 1.2, 0))
    for zs, fn in ((z0, front_z), (z1, rear_z)):                                          # caps between roof and the curved ends
        for x0, x1 in zip(XS, XS[1:]):
            def ry(x):
                return float(np.interp(-x, [-p[0] for p in prof], [p[1] for p in prof]))
            lo0, lo1 = min(2.87, ry(x0)), min(2.87, ry(x1))
            b.sw([(x0, lo0, fn(x0, 2.87)), (x1, lo1, fn(x1, 2.87)), (x1, ry(x1), zs), (x0, ry(x0), zs)], "white", (0, 1, -0.3 if zs < 0 else 0.3))
        for s in (-1, 1):                                                                  # quarter panels beside the ends
            za, zb = sorted((zs, SIDE_F if zs < 0 else SIDE_R))
            if zb - za > 1e-3:
                b.sw([(s * HW, HEAD, za), (s * HW, HEAD, zb), (s * HW, CANT, zb), (s * HW, CANT, za)], "white", (s, 0, 0))
    # Hybrid battery fairing in front, twin-fan HVAC condenser behind
    b.box((-0.78, 2.93, -3.70), (0.78, 3.09, 0.55), "white", bevel=0.06)
    b.box((-0.92, 2.93, 2.35), (0.92, TOP - 0.001, 5.25), "white", bevel=0.07)
    for z in (3.05, 3.80, 4.55):
        b.decal([(-0.31, TOP, z + 0.31), (0.31, TOP, z + 0.31), (0.31, TOP, z - 0.31), (-0.31, TOP, z - 0.31)], "fan", (0, 1, 0))
    for s in (-1, 1):
        b.sw([(s * 0.921, 2.98, 2.55), (s * 0.921, 2.98, 5.05), (s * 0.921, 3.07, 5.05), (s * 0.921, 3.07, 2.55)], "grille", (s, 0, 0))
    b.box((-0.30, 2.94, 1.20), (0.30, 3.00, 1.80), "white", bevel=0.02)                   # roof hatch


def emit_floor(b):
    up, dn = (0, 1, 0), (0, -1, 0)

    def plate(x0, x1, z0, z1, y, key):
        b.strip(z0, z1, lambda a, c: [(x0, y, a), (x1, y, a), (x1, y, c), (x0, y, c)], key, up)
    plate(-AISLE, AISLE, -5.50, STEP1, FLOOR, "floor")
    plate(-1.0, 1.0, -5.84, -5.50, FLOOR, "deckfloor")
    for s in (-1, 1):
        x0, x1 = sorted((s * AISLE, s * WI))
        plate(x0, x1, -5.50, STEP1, FLOOR, "deckfloor")
        plate(x0, x1, STEP2, 5.75, DECK, "deckfloor")
        # Wheel boxes inside, with a brushed luggage top in front
        wx = s * (0.74 if s else 0)
        for axle, y0, inner, key in ((AXLE_F, FLOOR, 0.74, "panel"), (AXLE_R, DECK, 0.62, "panel")):
            b.box((min(s * inner, s * WI), y0, axle - WELL), (max(s * inner, s * WI), 1.06, axle + WELL), key, skip="-y" + ("+x" if s > 0 else "-x"), keys={"+y": "plastic"})
    plate(-AISLE, AISLE, STEP2, 5.20, DECK, "floor")
    mid = (FLOOR + DECK) / 2
    b.sw([(-WI, FLOOR, STEP1), (WI, FLOOR, STEP1), (WI, mid, STEP1), (-WI, mid, STEP1)], "plastic", (0, 0, -1))
    b.sw([(-WI, mid, STEP1), (WI, mid, STEP1), (WI, mid, STEP2), (-WI, mid, STEP2)], "deckfloor", up)
    b.sw([(-WI, mid, STEP2), (WI, mid, STEP2), (WI, DECK, STEP2), (-WI, DECK, STEP2)], "plastic", (0, 0, -1))
    for z, y in ((STEP1, mid), (STEP2, DECK)):                                            # yellow nosings
        b.box((-WI, y - 0.03, z - 0.006), (WI, y + 0.004, z + 0.045), "yellow", skip="-x+x+z-y")
    b.sw([(-0.38, FLOOR + 0.003, -4.06), (0.74, FLOOR + 0.003, -4.06), (0.74, FLOOR + 0.003, -4.00), (-0.38, FLOOR + 0.003, -4.00)], "yellow", up)    # standee line
    # Underside
    for x0, x1, z0, z1 in ((-0.70, 0.70, -5.90, 6.0), (0.70, HW, -5.70, -4.02), (-HW, -0.70, -5.70, -4.02), (0.70, HW, -2.88, 2.93), (-HW, -0.70, -2.88, 2.93), (0.70, HW, 4.07, 5.98), (-HW, -0.70, 4.07, 5.98)):
        b.sw([(x0, SKIRT, z0), (x1, SKIRT, z0), (x1, SKIRT, z1), (x0, SKIRT, z1)], "rubber", dn)
    b.tube([(-0.95, WHEEL_R, AXLE_R), (0.95, WHEEL_R, AXLE_R)], 0.07, "rubber", 6)
    for s in (-1, 1):                                                                     # the low floor leaves no room for a front axle
        # Starts outside the arch liner (0.76): any further in and its end shows as a black disc on the wheel box by the door
        b.tube([(s * 0.775, WHEEL_R, AXLE_F), (s * 0.97, WHEEL_R, AXLE_F)], 0.07, "rubber", 6)
    # Ceiling and the two warm diffuser strips
    b.sw([(-0.98, CEIL, -5.45), (0.98, CEIL, -5.45), (0.98, CEIL, 5.75), (-0.98, CEIL, 5.75)], "ceiling", dn)
    for s in (-1, 1):
        for k in range(7):
            z0 = -4.10 + 1.38 * k
            b.box((s * 0.74 - 0.075, CEIL - 0.022, z0), (s * 0.74 + 0.075, CEIL, z0 + 1.28), "strip", skip="+y")


# =============================================================================
# INTERIOR
# =============================================================================

# Seat side view: (d, h) with d = forward from the backrest plane, h = above the floor. Fabric in front, shell behind.
SEAT = [(0.455, 0.438), (0.475, 0.405), (0.440, 0.365), (0.05, 0.360), (-0.050, 0.420), (-0.125, 1.000), (-0.115, 1.050), (-0.075, 1.055),
        (-0.050, 0.940), (-0.012, 0.740), (0.004, 0.600), (0.045, 0.480), (0.120, 0.446), (0.270, 0.432), (0.390, 0.446)]
SHELL = {1, 2, 3, 4, 5}
SEATS = {"n": 0}


def seat(b, x, y, z, w, yaw, handle=0, lift=0.0, leg=True, count=True):
    """One passenger seat. yaw 0 = facing the nose. handle: -1 / +1 puts a yellow grab on that shoulder."""
    b.xf = Matrix.Translation((x, y + lift, z)) @ rot("Y", yaw)
    h = w / 2
    b.extrude([(-d, v) for d, v in SEAT], [(-h, 0.018), (-h + 0.022, 0.0), (h - 0.022, 0.0), (h, 0.018)], lambda i: "plastic" if i in SHELL or i < 0 else "fabric")
    if leg:
        b.box((-0.03, -lift, -0.33), (0.03, 0.37, -0.10), "plastic", skip="+y-y")
    if handle:
        hx = handle * (h - 0.045)
        b.tube([(hx, 0.99, 0.10), (hx, 1.10, 0.115), (hx - handle * 0.05, 1.135, 0.115), (hx - handle * 0.13, 1.135, 0.115), (hx - handle * 0.18, 1.10, 0.115), (hx - handle * 0.18, 1.00, 0.10)],
               0.012, "yellow", 5, caps=False)
    b.xf = Matrix.Identity(4)
    if count:
        SEATS["n"] += 1


# Stanchions as (x, z, foot height). One stands on the wheel box by the front door.
STANCHIONS = [(-0.43, -4.16, FLOOR), (-0.66, -2.86, FLOOR), (-0.66, -1.36, FLOOR), (-0.44, -0.30, FLOOR), (0.78, -3.96, 1.06), (0.66, -2.86, FLOOR), (0.66, -1.83, FLOOR),
              (0.70, -0.72, FLOOR), (0.70, 0.52, FLOOR)] + [(s * 0.44, z, DECK) for s in (-1, 1) for z in (1.30, 3.24)]
POLE_R = 0.0165
RAIL_X, RAIL_LO, RAIL_HI = 0.52, 2.60, 2.69
CORD_X, CORD_Y = 1.215, 2.385
CARD_L = 1.20                             # cove cards are 1.2 x 0.3 m
CARDS = {-1: ("ad2", "holdon", "ad1"), 1: ("ad3", "holdon", "ad2")}                          # front to back
COVE = np.array(((WI, 2.58), (0.98, CEIL)))   # the sloping panel above the windows, (x, y)
CARD_T = (0.115, 0.877)                   # where the lower and upper edge of a card sit on it
READERS = [(0.0, y, z) for y, z in ((1.95, -4.35), (2.10, -3.70), (2.35, 4.40))]           # eyes at both ends of the aisle


def card_cover(s, z):
    """Share of the lettering on the card centred at z that a stanchion, rail or hanger hides: (square on, worst reader)."""
    def hidden(eye):
        n = 0
        for u in np.linspace(-0.46, 0.46, 47):
            for v in (0.2, 0.5, 0.8):
                x, y = COVE[0] + (COVE[1] - COVE[0]) * (CARD_T[0] + (CARD_T[1] - CARD_T[0]) * v)
                p = np.array((s * x, y, z + u * CARD_L))
                d = p - eye
                hit = False
                for x, pz, _ in STANCHIONS:
                    t = ((x - eye[0]) * d[0] + (pz - eye[2]) * d[2]) / (d[0] ** 2 + d[2] ** 2)
                    hit |= 0 < t < 1 and math.hypot(eye[0] + d[0] * t - x, eye[2] + d[2] * t - pz) < POLE_R
                t = s * RAIL_X / d[0]
                q = eye + d * t
                rail = RAIL_LO if q[2] < 0.5 else RAIL_HI
                hit |= -3.87 < q[2] < 5.08 and abs(q[1] - rail) < POLE_R * 1.3
                n += hit
        return n / 141
    return hidden(np.array((0.0, 2.05 if z < 0.8 else 2.33, z))), [hidden(np.array(e)) for e in READERS]


def place_cards(s):
    """Best set of card centres on one side: clear square on, and as clear as possible from the ends of the aisle."""
    zs = np.arange(-3.30, 4.45, 0.05)
    cost = []
    for z in zs:
        front, far = card_cover(s, z)
        cost.append(50 * front + sum(c / (1 + 0.25 * abs(z - e[2])) for c, e in zip(far, READERS)))
    n, gap = len(zs), int(round((CARD_L + 0.12) / 0.05))
    best = [(c, [i]) for i, c in enumerate(cost)]
    for _ in CARDS[s][1:]:
        nxt = []
        for i in range(n):
            prev = [best[j] for j in range(max(0, i - gap + 1)) if best[j]]
            k = min(prev, key=lambda q: q[0]) if prev else None
            nxt.append((k[0] + cost[i], k[1] + [i]) if k else None)
        best = nxt
    return [float(zs[i]) for i in min((q for q in best if q), key=lambda q: q[0])[1]]


def emit_interior(b):
    # --- 26 passenger seats ------------------------------------------------------------------------------------------
    w = (WI - AISLE - 0.012) / 2
    for z in (-2.58, -2.10, -1.62):                                                       # ADA fold-up benches, facing the aisle
        seat(b, -(WI - 0.14), FLOOR, z, 0.45, -90, leg=False)
    for z in (-2.58, -2.10):
        seat(b, WI - 0.14, FLOOR, z, 0.45, 90, leg=False)
    for s, z0, z1 in ((-1, -2.82, -1.38), (1, -2.82, -1.86)):
        b.box((min(s * 0.80, s * 1.13), FLOOR, z0 + 0.03), (max(s * 0.80, s * 1.13), FLOOR + 0.36, z1 - 0.03), "plastic", skip="-y+y")

    def pair(s, z, y, lift=0.0):
        for k in (0, 1):
            seat(b, s * (AISLE + w * (k + 0.5) + 0.004 * k), y, z, w - 0.004, 0, handle=(-s if k == 0 else 0), lift=lift)
    for z in (-0.85, 0.05):
        pair(-1, z, FLOOR)
    for z, lift in ((1.95, 0.0), (3.00, 0.0), (4.05, 0.09)):
        pair(-1, z, DECK, lift)
        pair(1, z, DECK, lift)
    bw = 2 * WI / 5
    for k in range(5):                                                                    # rear bench
        seat(b, -WI + bw * (k + 0.5), DECK, 5.60, bw - 0.006, 0, leg=False)
    b.box((-WI, DECK, 5.24), (WI, DECK + 0.36, 5.72), "plastic", skip="-y+y-x+x+z")

    # --- Yellow stanchions, grab rails, pull cords -------------------------------------------------------------------
    for x, z, y0 in STANCHIONS:
        b.tube([(x, y0, z), (x, CEIL, z)], POLE_R, "yellow", 6, caps=False)
        b.tube([(x, y0, z), (x, y0 + 0.011, z)], 0.044, "steel", 8)                        # bolted floor flange with a raised collar
        b.tube([(x, y0 + 0.011, z), (x, y0 + 0.045, z)], 0.024, "yellow", 6)
        b.tube([(x, CEIL - 0.010, z), (x, CEIL, z)], 0.036, "steel", 8)
    for s in (-1, 1):
        # High grab rail. Seen by anyone standing in the aisle it lines up above the cards in the cove, and so do its hangers
        x = s * RAIL_X
        b.tube([(x, CEIL, -3.86), (x, RAIL_LO + 0.05, -3.86), (x, RAIL_LO, -3.81), (x, RAIL_LO, 0.50), (x, RAIL_HI, 1.25), (x, RAIL_HI, 5.02), (x, RAIL_HI + 0.05, 5.07), (x, CEIL, 5.07)],
               POLE_R, "yellow", 6, caps=False)
        for z, y in ((-2.35, RAIL_LO), (-0.90, RAIL_LO), (0.45, RAIL_LO), (2.50, RAIL_HI), (3.80, RAIL_HI)):
            b.tube([(x, y, z), (x, CEIL, z)], 0.010, "steel", 5, caps=False)
        # Stop-request cord: clipped to every window post, the same shallow sag in each bay
        for posts in ([[-4.02, -2.88, -1.72, -0.70], [0.47, 1.38, 2.76, 4.14, 5.02]] if s > 0 else [[-4.17, -2.88, -1.46, 0.0, 1.38, 2.76, 4.14, 5.02]]):
            pts = [(s * CORD_X, CORD_Y, posts[0])]
            for z0, z1 in zip(posts, posts[1:]):
                pts += [(s * CORD_X, CORD_Y - 0.024 * 4 * t * (1 - t), z0 + (z1 - z0) * t) for t in (0.25, 0.5, 0.75, 1.0)]
            b.tube(pts, 0.0045, "yellow", 4, caps=False)
            for z in posts:
                b.box((min(s * 1.207, s * WI), CORD_Y - 0.014, z - 0.011), (max(s * 1.207, s * WI), CORD_Y + 0.014, z + 0.011), "plastic", skip="+x" if s > 0 else "-x")
    for x in (-0.66, 0.70):                                                                # STOP buttons
        b.box((x - 0.025, 1.34, (-1.36 if x < 0 else -0.72) - 0.030), (x + 0.025, 1.43, (-1.36 if x < 0 else -0.72) + 0.030), "red")
    # Modesty panels beside the rear doorway and at the step
    for s, x0, x1, z, y0, y1 in ((1, 0.72, 1.22, 0.525, FLOOR, 1.14), (1, 0.72, 1.22, -0.725, FLOOR, 1.14), (1, 0.45, 1.22, 1.30, DECK, 1.50), (-1, -1.22, -0.45, 1.30, DECK, 1.50)):
        b.box((x0, y0 + 0.06, z - 0.012), (x1, y1, z + 0.012), "plastic")
        b.tube([(x0, y1 + 0.02, z), (x1, y1 + 0.02, z)], 0.014, "yellow", 5)
    for s, z0, z1 in ((-1, -3.99, -2.92), (1, -3.93, -2.92)):                              # luggage rails on the front wheel boxes
        b.tube([(s * 0.76, 1.06, z0), (s * 0.76, 1.24, z0 + 0.02), (s * 0.76, 1.24, z1 - 0.02), (s * 0.76, 1.06, z1)], 0.012, "yellow", 5, caps=False)

    # --- Driver's cockpit ---------------------------------------------------------------------------------------------
    dx = -0.80
    b.xf = Matrix.Translation((dx, FLOOR + 0.10, -4.52))
    prof = [(-d * 1.04, v * 1.05) for d, v in SEAT]
    b.extrude(prof, [(-0.25, 0.03), (-0.21, 0.0), (0.21, 0.0), (0.25, 0.03)], lambda i: "plastic")
    b.box((-0.13, 1.12, 0.075), (0.13, 1.33, 0.155), "plastic", bevel=0.02)               # headrest
    b.box((-0.16, -0.10, -0.38), (0.16, 0.38, -0.06), "rubber", skip="-y+y")              # air-ride base
    for s in (-1, 1):
        b.box((s * 0.285 - 0.025, 0.66, -0.30), (s * 0.285 + 0.025, 0.71, 0.02), "rubber")
    b.xf = Matrix.Identity(4)
    b.tube([(dx + 0.16, FLOOR + 1.15, -4.40), (dx + 0.02, FLOOR + 0.90, -4.52), (dx - 0.19, FLOOR + 0.58, -4.66)], 0.016, "orange", 4)                   # belt
    # Steering wheel: 0.46 m, tilted toward the driver
    hub = Matrix.Translation((dx, 1.16, -5.19)) @ rot("X", 32)
    ring = [hub @ Vector((0.23 * math.cos(t), 0, 0.23 * math.sin(t))) for t in (2 * PI * k / 20 for k in range(20))]
    b.tube(ring, 0.014, "rubber", 6, closed=True)
    for t in (90, 210, 330):
        b.tube([hub @ Vector((0, -0.02, 0)), hub @ Vector((0.225 * math.cos(math.radians(t)), 0, 0.225 * math.sin(math.radians(t))))], 0.012, "plastic", 4, caps=False)
    b.tube([hub @ Vector((0, 0.015, 0)), hub @ Vector((0, -0.05, 0))], 0.055, "plastic", 10)
    b.tube([hub @ Vector((0, -0.04, 0)), (dx, 0.72, -5.48)], 0.035, "plastic", 6, caps=False)
    # Dashboard with a raised binnacle; the low half runs across to the door
    b.extrude([(-5.83, 0.36), (-5.83, 1.04), (-5.70, 1.06), (-5.48, 1.00), (-5.42, 0.86), (-5.50, 0.36)][::-1], [(-1.06, 0), (1.06, 0)], lambda i: "plastic")
    for s in (-1, 1):
        b.box((min(s * 1.06, s * WI), FLOOR, -5.66), (max(s * 1.06, s * WI), 1.02, -5.48), "plastic", skip="-y")
    b.extrude([(-5.80, 1.03), (-5.76, 1.20), (-5.60, 1.22), (-5.44, 0.98), (-5.48, 0.94)][::-1], [(-1.12, 0.01), (-1.10, 0), (-0.45, 0), (-0.43, 0.01)], lambda i: "plastic")
    c0, c1 = Vector((0, 0.995, -5.450)), Vector((0, 1.210, -5.593))
    nrm = Vector((0, 0.143, 0.215)).normalized() * 0.004
    b.decal([(dx - 0.22, *(c0 + nrm)[1:]), (dx + 0.22, *(c0 + nrm)[1:]), (dx + 0.22, *(c1 + nrm)[1:]), (dx - 0.22, *(c1 + nrm)[1:])], "cluster", (0, 0.5, 1))
    for k, key in enumerate(("red", "green", "amber", "lens")):                           # door and light switches
        b.box((-0.555 + 0.05 * k, 1.045, -5.505), (-0.525 + 0.05 * k, 1.085, -5.480), key)
    b.box((dx + 0.10, FLOOR, -5.44), (dx + 0.20, FLOOR + 0.05, -5.20), "rubber")          # pedals
    b.box((dx - 0.14, FLOOR, -5.44), (dx - 0.02, FLOOR + 0.05, -5.20), "rubber")
    # Acrylic driver shield and the partition behind the seat
    b.box((-0.415, FLOOR, -5.02), (-0.385, 1.14, -4.22), "plastic", skip="-y")
    b.box((-WI, FLOOR, -4.240), (-0.385, 1.30, -4.210), "plastic", skip="-y-x")
    b.glass([(-0.40, 1.14, -5.02), (-0.40, 1.14, -4.22), (-0.40, 2.16, -4.22), (-0.40, 2.16, -4.92)], (1, 0, 0))
    b.glass([(-WI, 1.30, -4.225), (-0.40, 1.30, -4.225), (-0.40, 2.30, -4.225), (-WI, 2.30, -4.225)], (0, 0, 1))
    b.tube([(-0.40, 1.14, -5.02), (-0.40, 2.16, -4.92), (-0.40, 2.16, -4.20)], 0.011, "yellow", 5)
    b.decal([(-1.05, 0.86, -4.207), (-0.55, 0.86, -4.207), (-0.55, 1.11, -4.207), (-1.05, 1.11, -4.207)], "priority", (0, 0, 1))

    # --- Fare equipment inside the front doorway ----------------------------------------------------------------------
    b.box((-0.16, FLOOR, -5.40), (0.10, 1.26, -5.17), "steel", skip="-y", bevel=0.0)
    b.decal([(-0.15, 1.00, -5.168), (0.09, 1.00, -5.168), (0.09, 1.24, -5.168), (-0.15, 1.24, -5.168)], "farebox", (0, 0, 1))
    b.box((-0.13, 1.26, -5.38), (0.07, 1.32, -5.20), "plastic", bevel=0.02)
    hx = 0.40                                                                              # Hop Fastpass reader on its pedestal
    b.tube([(hx, FLOOR, -5.30), (hx, 1.16, -5.30)], 0.030, "yellow", 8, caps=False)
    b.box((hx - 0.09, FLOOR, -5.39), (hx + 0.09, FLOOR + 0.02, -5.21), "steel", skip="-y")
    b.xf = Matrix.Translation((hx, 1.25, -5.27)) @ rot("X", -28)
    b.box((-0.105, -0.13, -0.045), (0.105, 0.13, 0.030), "green", bevel=0.018)
    b.decal([(-0.085, -0.108, 0.0315), (0.085, -0.108, 0.0315), (0.085, 0.108, 0.0315), (-0.085, 0.108, 0.0315)], "hop", (0, 0, 1))
    b.xf = Matrix.Identity(4)

    # --- Signs ----------------------------------------------------------------------------------------------------------
    b.box((-0.40, 2.64, -4.40), (0.40, CEIL, -4.32), "plastic", skip="+y")                 # STOP REQUESTED housing
    n = Vector((-(COVE[1][1] - COVE[0][1]), COVE[1][0] - COVE[0][0], 0)).normalized()        # out of the cove, for side +1
    for s in (-1, 1):
        for z, key in zip(place_cards(s), CARDS[s]):                                       # cards in the cove, in the bays between the stanchions
            front, far = card_cover(s, z)
            print(f"    card {key:7s} side {s:+d} z {z:+.2f}: hidden {front:.0%} square on, {' / '.join(f'{c:.0%}' for c in far)} from the aisle ends")
            assert front == 0.0, key
            ln = CARD_L
            a, c = (z + ln / 2, z - ln / 2) if s < 0 else (z - ln / 2, z + ln / 2)
            lo, hi = (Vector((s * q[0], q[1], 0)) for q in (COVE[0] + (COVE[1] - COVE[0]) * t for t in CARD_T))
            off = Vector((s * n.x, n.y, 0)) * 0.004
            p, q = lo + off, hi + off
            b.decal([(p.x, p.y, a), (p.x, p.y, c), (q.x, q.y, c), (q.x, q.y, a)], key, (-s, -1, 0))
    # Rear bulkhead: surround, handles and notice of the emergency exit, return-air grille above it, panel joints
    wx, wy0, wy1 = REAR_WIN
    zb = 5.75
    for x0, x1, y0, y1 in ((-wx - 0.05, wx + 0.05, wy0 - 0.05, wy0), (-wx - 0.05, wx + 0.05, wy1, wy1 + 0.05), (-wx - 0.05, -wx, wy0, wy1), (wx, wx + 0.05, wy0, wy1)):
        b.box((x0, y0, zb - 0.022), (x1, y1, zb), "rubber", skip="+z")
    for x in (-0.50, 0.50):
        b.tube([(x - 0.085, wy0 + 0.02, zb - 0.015), (x - 0.085, wy0 + 0.055, zb - 0.045), (x + 0.085, wy0 + 0.055, zb - 0.045), (x + 0.085, wy0 + 0.02, zb - 0.015)], 0.011, "red", 5)
    b.decal([(0.19, wy1 + 0.056, zb - 0.004), (-0.19, wy1 + 0.056, zb - 0.004), (-0.19, wy1 + 0.216, zb - 0.004), (0.19, wy1 + 0.216, zb - 0.004)], "emergency", (0, 0, -1))
    b.box((-0.62, 2.52, zb - 0.020), (0.62, 2.80, zb), "plastic", skip="+z")
    b.sw([(-0.59, 2.545, zb - 0.0215), (0.59, 2.545, zb - 0.0215), (0.59, 2.775, zb - 0.0215), (-0.59, 2.775, zb - 0.0215)], "grille", (0, 0, -1))
    for x in (-0.98, 0.98):
        b.box((x - 0.004, 1.66, zb - 0.003), (x + 0.004, 2.58, zb), "plastic", skip="+z")
        for y in (1.80, 2.10, 2.40):
            b.tube([(x + math.copysign(0.03, x), y, zb - 0.006), (x + math.copysign(0.03, x), y, zb)], 0.009, "steel", 6)
    b.decal([(1.168, 2.44, -0.35), (1.168, 2.44, 0.15), (1.168, 2.55, 0.15), (1.168, 2.55, -0.35)], "exit", (-1, 0, 0))


# =============================================================================
# MOVING PARTS & SIGNS
# =============================================================================

def emit_overlay(b):
    x0, x1, y0, y1 = -0.90, 0.90, 2.475, 2.792
    z = front_z(0, HEAD) - 0.006
    b.led([(x1, y0, z), (x0, y0, z), (x0, y1, z + 0.006), (x1, y1, z + 0.006)], LED_FRONT, 0, (0, 0, -1))
    for s in (-1, 1):
        a, c = (-3.95, -2.55) if s < 0 else (-2.55, -3.95)
        x = s * (HW + 0.005)
        b.led([(x, 2.505, a), (x, 2.505, c), (x, 2.751, c), (x, 2.751, a)], LED_FRONT, 0, (s, 0, 0))
    z = REAR_Z + 0.010
    b.led([(-0.37, 2.361, z), (0.37, 2.361, z), (0.37, 2.619, z), (-0.37, 2.619, z)], LED_REAR, 0, (0, 0, 1))


def emit_stop_requested(b):
    b.led([(-0.38, 2.665, -4.318), (0.38, 2.665, -4.318), (0.38, 2.855, -4.318), (-0.38, 2.855, -4.318)], (80, 32, 840, 104), 3, (0, 0, 1))


def emit_fleet_no(key, d):
    def go(b):
        for s in (-1, 1):
            x = s * (HW + d)
            a, c = (-5.66, -5.32) if s < 0 else (-5.32, -5.66)
            b.decal([(x, 0.40, a), (x, 0.40, c), (x, 0.57, c), (x, 0.57, a)], key, (s, 0, 0))
        z = FRONT_Z - d
        b.decal([(-0.38, 0.555, z), (-0.66, 0.555, z), (-0.66, 0.66, z), (-0.38, 0.66, z)], key, (0, 0, -1))
        z = REAR_Z + d
        b.decal([(0.34, 0.64, z), (0.72, 0.64, z), (0.72, 0.82, z), (0.34, 0.82, z)], key, (0, 0, 1))
    return go


def emit_leaf(z_hinge, d):
    """Glazed door leaf reaching from its hinge towards +z (d = 1) or -z (d = -1)."""
    def go(b):
        x0, x1 = DOOR_X - 0.018, DOOR_X + 0.018
        y0, y1, f = FLOOR + 0.02, DOOR_TOP - 0.02, 0.052

        def bar(a, c, ya, yb, key="charcoal"):
            za, zb = sorted((z_hinge + d * a, z_hinge + d * c))
            b.box((x0, ya, za), (x1, yb, zb), key)
        bar(0.004, f, y0, y1)
        bar(LEAF - f, LEAF - 0.008, y0, y1)
        bar(LEAF - 0.008, LEAF, y0, y1, "rubber")
        bar(f, LEAF - f, y0, y0 + 0.10)
        bar(f, LEAF - f, 1.12, 1.17)
        bar(f, LEAF - f, y1 - 0.07, y1)
        for ya, yb in ((y0 + 0.10, 1.12), (1.17, y1 - 0.07)):
            za, zb = z_hinge + d * f, z_hinge + d * (LEAF - f)
            b.glass([(DOOR_X, ya, za), (DOOR_X, ya, zb), (DOOR_X, yb, zb), (DOOR_X, yb, za)], (1, 0, 0))
        zt = z_hinge + d * (LEAF - 0.075)
        b.tube([(x0, 0.86, zt), (x0 - 0.045, 0.90, zt), (x0 - 0.045, 1.46, zt), (x0, 1.50, zt)], 0.012, "yellow", 5, caps=False)
    return go


def emit_wheel(side, dual):
    def go(b):
        b.xf = Matrix.Translation(b.pivot)
        r = WHEEL_R
        inner = -0.44 if dual else -0.14
        prof = [(inner, 0.27), (inner, r - 0.035), (inner + 0.035, r)]
        keys = ["rubber"] * 2
        if dual:
            prof += [(-0.16, r), (-0.145, r - 0.06), (-0.13, r)]
            keys += ["rubber"] * 3
        prof += [(0.115, r), (0.148, r - 0.035), (0.150, 0.300), (0.135, 0.285), (0.120, 0.270)]
        keys += ["rubber"] * 3 + ["steel"] * 2
        prof += [(0.045 if dual else 0.125, 0.19), (0.045 if dual else 0.140, 0.115), (0.160, 0.105), (0.165, 0.0)]
        keys += ["steel", "steel", "chrome", "chrome"]
        b.lathe_x(prof, 20, lambda i: keys[i], side)
        for k in range(10):                                                                # lug nuts: these show the wheel turning
            a = 2 * PI * k / 10
            y, z = 0.150 * math.sin(a), 0.150 * math.cos(a)
            x = side * (0.045 if dual else 0.133)
            b.tube([(x, y, z), (x + side * 0.030, y, z)], 0.014, "chrome", 5)
        for k in range(5):                                                                 # hand holes
            a = 2 * PI * (k + 0.5) / 5
            pts = []
            for u, v in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                rr = 0.228 + 0.022 * v
                t = a + 0.13 * u
                base = (0.045 + (rr - 0.19) * 0.94) if dual else (0.125 - (rr - 0.19) * 0.063)
                pts.append((side * (base + 0.006), rr * math.sin(t), rr * math.cos(t)))
            b.sw(pts, "rubber", (side, 0, 0))
        b.xf = Matrix.Identity(4)
    return go


def build():
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob)
    mats = build_materials()
    root = bpy.data.objects.new("v15_trimet_walkin_bus", None)
    bpy.context.scene.collection.objects.link(root)
    parts = []

    def part(name, pivot, *emitters):
        m = Mesh(name, pivot)
        for e in emitters:
            e(m)
        parts.append(m)
    part("TriMet_Bus_Body", (0, 0, 0), lambda b: emit_side(b, -1), lambda b: emit_side(b, 1), emit_ends, emit_roof, emit_floor)
    part("TriMet_Interior", (0, 0, 0), emit_interior)
    part("TriMet_Overlay", (0, 0, 0), emit_overlay)
    part("StopRequested_LED", (0, 0, 0), emit_stop_requested)
    part("FleetNo_3909", (0, 0, 0), emit_fleet_no("3909", 0.008))
    part("FleetNo_3214", (0, 0, 0), emit_fleet_no("3214", 0.004))
    for nm, c in DOORS.items():
        for leaf, d in (("L", 1), ("R", -1)):                                              # L hinges at the nose-side jamb
            zh = c - d * HINGE
            part(f"Door_{nm}_{leaf}", (DOOR_X, 0, zh), emit_leaf(zh, d))
    for nm, s, z in (("FL", -1, AXLE_F), ("FR", 1, AXLE_F), ("RL", -1, AXLE_R), ("RR", 1, AXLE_R)):
        part("Wheel_" + nm, (s * 1.105, WHEEL_R, z), emit_wheel(s, nm[0] == "R"))
    for m in parts:
        print(f"    {m.name:20s} {m.tris():6,d} tris  {m.mats}")
        m.finish(mats, root)
    assert SEATS["n"] == 26, SEATS
    OUT.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", export_yup=True, export_materials="EXPORT", export_tangents=False)


# =============================================================================
# CHECKS: everything below is measured on the exported file
# =============================================================================

def check_file():
    data = OUT.read_bytes()
    jl = struct.unpack_from("<I", data, 12)[0]
    g = json.loads(data[20:20 + jl])
    blob = data[20 + jl + 8:]
    tris = surfs = 0
    lo, hi, body_lo, body_hi = np.full(3, 1e9), np.full(3, -1e9), np.full(3, 1e9), np.full(3, -1e9)
    for node in g["nodes"]:
        if "mesh" not in node:
            continue
        off = np.array(node.get("translation", (0, 0, 0)))
        for p in g["meshes"][node["mesh"]]["primitives"]:
            surfs += 1
            tris += g["accessors"][p["indices"]]["count"] // 3
            a = g["accessors"][p["attributes"]["POSITION"]]
            lo, hi = np.minimum(lo, off + a["min"]), np.maximum(hi, off + a["max"])
            if g["materials"][p["material"]]["name"] == "TriMetLivery":
                body_lo, body_hi = np.minimum(body_lo, a["min"]), np.maximum(body_hi, a["max"])
    print(f"\n  {OUT.name}: {OUT.stat().st_size:,} bytes, {tris:,} tris, {surfs} surfaces on {len(g['nodes']) - 1} nodes, {len(g['materials'])} materials, {SEATS['n']} seats")
    print(f"    length {hi[2] - lo[2]:.3f}  body width {body_hi[0] - body_lo[0]:.3f} (over mirrors {hi[0] - lo[0]:.3f})  height {hi[1]:.3f}  min_y {lo[1]:+.6f}")
    assert abs(hi[2] - lo[2] - 12.19) < 0.002 and abs(hi[2] + lo[2]) < 0.002
    assert abs(body_hi[0] - body_lo[0] - 2.59) < 0.002 and abs(hi[1] - TOP) < 0.003
    assert abs(lo[1]) < 5e-4, lo[1]
    assert tris <= MAX_TRIS and len(g["materials"]) <= MAX_MATERIALS
    assert [m for m in g["materials"] if m["name"] == "TriMetTintedGlass"][0]["alphaMode"] == "BLEND"
    axle_in = [o for o in bpy.data.objects["TriMet_Bus_Body"].data.vertices if abs(o.co.y + AXLE_F) < 0.08 and abs(o.co.z - WHEEL_R) < 0.08 and 0.5 < abs(o.co.x) < 0.755]
    assert not axle_in, "front axle pokes through the wheel box"
    for i, im in enumerate(g["images"]):
        bv = g["bufferViews"][im["bufferView"]]
        png = kit.TMP / f"check_{i}.png"
        png.write_bytes(blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]])
        img = bpy.data.images.load(str(png))
        img.colorspace_settings.name = "Non-Color"
        px = np.empty(len(img.pixels), np.float32)
        img.pixels.foreach_get(px)
        rgb = px.reshape(-1, img.channels)[:, :3] * 255
        print(f"    PNG {im['name']:22s} {img.size[0]}x{img.size[1]}  max RGB {rgb.max():5.1f}  mean {rgb.mean():5.1f}")
        assert rgb.max() >= MIN_PEAK and max(img.size) <= 1024, im["name"]
        bpy.data.images.remove(img)
    want = {f"Door_{a}_{b}" for a in DOORS for b in "LR"} | {"Wheel_" + k for k in ("FL", "FR", "RL", "RR")} | {"TriMet_Bus_Body", "TriMet_Interior", "TriMet_Overlay", "StopRequested_LED"}
    assert not want - {n["name"] for n in g["nodes"]}


def set_doors(t):
    for ob in bpy.data.objects:
        if ob.name.startswith("Door_"):
            ob.rotation_mode = "XYZ"
            ob.rotation_euler = (0, 0, math.radians(90) * t * (-1 if ob.name.endswith("L") else 1))    # Godot Y = Blender Z
    bpy.context.view_layer.update()


def check_walkway():
    """Re-imports the GLB and pushes boxes through the doorways and down the aisle."""
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob)
    bpy.ops.import_scene.gltf(filepath=str(OUT))
    b2g = G2B.inverted()

    def tree():
        v, f = [], []
        for ob in bpy.data.objects:
            if ob.type == "MESH":
                n = len(v)
                v += [b2g @ ob.matrix_world @ p.co for p in ob.data.vertices]
                f += [[n + i for i in p.vertices] for p in ob.data.polygons]
        return BVHTree.FromPolygons(v, f)

    def hits(t, lo, hi):
        c = [(x, y, z) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]
        box = BVHTree.FromPolygons([Vector(p) for p in c], [(0, 1, 3, 2), (4, 5, 7, 6), (0, 1, 5, 4), (2, 3, 7, 6), (0, 2, 6, 4), (1, 3, 7, 5)])
        # A thin lattice inside the box catches anything that floats in the middle without touching its sides
        inner = [Vector((0.5 * (lo[0] + hi[0]), 0, 0))]
        mid = BVHTree.FromPolygons([Vector((inner[0].x, y, z)) for y, z in ((lo[1], lo[2]), (hi[1], lo[2]), (hi[1], hi[2]), (lo[1], hi[2]))], [(0, 1, 2, 3)])
        return bool(t.overlap(box)) or bool(t.overlap(mid))

    def widest(t, y0, y1, z0, z1):
        w = 0.20
        while w < 1.3 and not hits(t, (-w, y0, z0), (w, y1, z1)):
            w += 0.005
        return 2 * (w - 0.005)
    set_doors(0.0)
    shut = tree()
    for nm, c in DOORS.items():
        assert hits(shut, (1.20, 0.5, c - 0.3), (1.35, 2.2, c + 0.3)), f"{nm} door does not close the opening"
    set_doors(1.0)
    t = tree()
    for nm, c in DOORS.items():
        w = 0.30
        while w < 0.6 and not hits(t, (0.74, FLOOR + 0.02, c - w), (1.80, 2.36, c + w)):
            w += 0.0025
        w = 2 * (w - 0.0025)
        print(f"    {nm} doorway: {w:.3f} m clear with the doors open, 2.02 m high")
        assert w >= 0.94, nm
    low = widest(t, FLOOR + 0.02, FLOOR + 1.94, -4.10, STEP1 - 0.02)
    high = widest(t, DECK + 0.02, DECK + 1.94, STEP2 + 0.05, 5.08)
    print(f"    aisle: {low:.3f} m wide on the low floor, {high:.3f} m on the rear deck")
    assert min(low, high) >= 0.76
    for nm, y, z0, z1 in (("low floor", FLOOR, -4.30, STEP1 - 0.02), ("rear deck", DECK, STEP2 + 0.05, 5.08)):
        assert not hits(t, (-0.30, y + 0.02, z0), (0.30, y + 2.25, z1)), f"headroom on the {nm}"
    print("    headroom: 2.25 m along the whole aisle")


def render(folder):
    folder.mkdir(parents=True, exist_ok=True)
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.samples, sc.cycles.use_denoising = 12, True
    sc.render.resolution_x, sc.render.resolution_y = 1120, 630
    sc.view_settings.view_transform = "Standard"
    w = bpy.data.worlds.new("w")
    sc.world = w
    w.use_nodes = True
    w.node_tree.nodes["Background"].inputs[0].default_value = (0.62, 0.72, 0.85, 1)
    w.node_tree.nodes["Background"].inputs[1].default_value = 0.8
    sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
    sun.data.energy, sun.rotation_euler = 2.6, (math.radians(50), 0, math.radians(130))
    sc.collection.objects.link(sun)
    bpy.ops.mesh.primitive_plane_add(size=60)
    for m in bpy.data.materials:                                                          # Cycles ignores culling; the game does not
        if m.use_nodes and m.use_backface_culling:
            nt = m.node_tree
            out = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
            mx, tr, geo = nt.nodes.new("ShaderNodeMixShader"), nt.nodes.new("ShaderNodeBsdfTransparent"), nt.nodes.new("ShaderNodeNewGeometry")
            nt.links.new(geo.outputs["Backfacing"], mx.inputs[0])
            nt.links.new(out.inputs["Surface"].links[0].from_socket, mx.inputs[1])
            nt.links.new(tr.outputs[0], mx.inputs[2])
            nt.links.new(mx.outputs[0], out.inputs["Surface"])
    gm = bpy.data.materials.new("ground")
    gm.use_nodes = True
    gm.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.12, 0.12, 0.13, 1)
    bpy.context.object.data.materials.append(gm)
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    for name, pos, at, lens, doors in (
            ("1_curb_front", (7.2, 2.2, -10.2), (0.2, 1.35, -1.2), 34, 1.0), ("2_street_side", (-10.5, 1.9, -2.0), (0, 1.5, 0.2), 26, 0.0),
            ("3_rear", (5.2, 2.4, 11.5), (0.0, 1.45, 2.0), 32, 0.0), ("4_aisle_back", (0.0, 1.98, -4.5), (0.0, 1.45, 3.0), 18, 1.0), ("4b_aisle_mid", (0.0, 2.05, -1.9), (-0.9, 2.1, 0.2), 18, 1.0), ("4c_bulkhead", (0.0, 2.2, 2.9), (0.0, 1.95, 5.75), 20, 1.0), ("4d_entry", (2.9, 1.7, -5.3), (-0.74, 0.8, -3.6), 30, 1.0),
            ("5_aisle_front", (0.0, 2.24, 4.6), (0.0, 1.55, -3.0), 18, 1.0), ("6_front_door", (3.0, 1.75, -4.7), (0.0, 1.25, -4.75), 26, 1.0),
            ("7_cockpit", (0.45, 1.95, -3.9), (-0.55, 1.15, -5.4), 20, 1.0), ("9_wheel", (3.4, 0.9, -3.0), (1.2, 0.6, -3.5), 40, 0.0), ("8_side_curb", (10.5, 1.7, 0.4), (0, 1.5, 0.2), 26, 0.5)):
        set_doors(doors)
        cam.location = G2B @ Vector(pos)
        cam.rotation_euler = (G2B @ Vector(at) - cam.location).to_track_quat("-Z", "Y").to_euler()
        cam.data.lens, cam.data.clip_start = lens, 0.02
        sc.render.filepath = str(folder / (name + ".png"))
        bpy.ops.render.render(write_still=True)


def main():
    build()
    check_file()
    check_walkway()
    if RENDER:
        render(RENDER)
    for f in kit.TMP.iterdir():
        f.unlink()
    kit.TMP.rmdir()
    print("\n  v15_trimet_walkin_bus.glb verified")


if __name__ == "__main__":
    main()
