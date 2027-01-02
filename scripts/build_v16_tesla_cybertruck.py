"""
V16 PHASE 2 - TESLA CYBERTRUCK (2024-2025, stainless exoskeleton)   (Blender 5.3 + NumPy)

Run:
  /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 \
      --python scripts/build_v16_tesla_cybertruck.py
      (also write an inspection sheet:  -- --render /tmp/v16_cybertruck_sheet)

Writes ONLY godot_sim/assets_v4/v15_car_tesla_cybertruck.glb

Conventions (Godot space, metres): nose = -Z, up = +Y, driver = -X, tyres on Y = 0.
Length 5.68, width 2.03 over the flares and 2.20 over the mirrors, height 1.79, wheel_r 0.445, wheelbase 3.635, track 1.76.

Nodes: the 19 of the v15_car_* crash contract (NODE_NAMES). Pivots: wheels on the axle, doors on their front edge, hood at
the cowl, tailgate on its lower hinge, airbags at the centre of each cushion. Everything else sits on the origin.

Materials: Car_Paint is BARE BRUSHED STAINLESS here (metallic 0.88, no clearcoat). A game script that recolours Car_Paint
should leave this model alone, or multiply by white.

Shape: every outer panel is cut from four ruled surfaces, so neighbours always share their edges:
  top(u, z)    hood + windshield plane, and roof + tonneau plane behind the apex
  upper(z, d)  side facet between the shoulder crease and the cantrail
  side(z, y)   side facet below the crease
  nose / tail  front and rear fascias
Geometry is plain NumPy; bpy is used only for lettering, materials, export and renders.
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
from mathutils import Vector

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_v8_pfr_gear import FONT_BLACK, FONT_SANS, G2B, PI, raster_text  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "godot_sim/assets_v4/v15_car_tesla_cybertruck.glb"
RENDER = Path(sys.argv[sys.argv.index("--render") + 1]) if "--render" in sys.argv else None
TMP = Path(tempfile.mkdtemp(prefix="v16_cyber_", dir="/tmp"))
MIN_TRIS, MAX_TRIS, MIN_PEAK, N = 10500, 14500, 200, 2048

NODE_NAMES = [
    "Chassis_Body", "Interior_Cabin", "Engine_Bay", "Bumper_Front", "Bumper_Rear", "Hood", "Trunk_Tailgate",
    "Door_FL", "Door_FR", "Door_RL", "Door_RR", "Windshield", "Wheel_FL", "Wheel_FR", "Wheel_RL", "Wheel_RR",
    "Airbag_Driver", "Airbag_Passenger", "Airbag_Curtain",
]
MATERIALS = ["Car_Paint", "Car_Body_Parts", "Car_Glass", "Headlight_Glass", "Taillight_Glass"]
PAINT, PARTS, GLASS, HEAD, TAIL = MATERIALS

# --- Dimensions ---------------------------------------------------------------------------------------------------
LENGTH, WIDTH, HEIGHT, MIRROR_W = 5.68, 2.03, 1.79, 2.20
WHEEL_R, AX_F, AX_R, TRACK2, TYRE2 = 0.445, -1.935, 1.700, 0.880, 0.132
ZA = -0.20                                                  # apex, directly above the B-pillar
Z_NOSE, Z_TAIL = -2.82, 2.82                                # centre of the fascias; lightbar and bumper add the last 2 cm
ZC_F, ZC_R = -2.645, 2.770                                  # front and rear corners of the sides
Z_FD, Z_BP, Z_RD = -1.16, -0.18, 0.88                       # shut lines: front door, B-pillar, rear door
Z_COWL, Z_BED = -1.64, 0.90
ROCKER, FLOOR, BED_Y, BED_X = 0.50, 0.52, 0.88, 0.66


# =============================================================================
# TEXTURES: one 2048 px atlas (albedo, normal, ORM) and a half-size emission map for the screens
# =============================================================================

# name: (x, y, w, h, metres across, metres down, roughness, metallic)
TILE = {
    "steel": (0, 1024, 2048, 1024, 3.0, 1.10, 0.26, 0.88),
    "plastic": (0, 0, 256, 256, 0.45, 0.45, 0.66, 0.0), "bedliner": (256, 0, 256, 256, 0.50, 0.50, 0.84, 0.0),
    "white": (512, 0, 256, 256, 0.40, 0.40, 0.56, 0.0), "char": (768, 0, 256, 256, 0.40, 0.40, 0.72, 0.0),
    "dash": (1024, 0, 256, 256, 0.40, 0.40, 0.88, 0.0), "carpet": (1280, 0, 256, 256, 0.50, 0.50, 0.96, 0.0),
    "rotor": (1536, 0, 256, 256, 0.37, 0.37, 0.30, 0.85), "fins": (1792, 0, 256, 256, 0.40, 0.40, 0.40, 0.7),
    "nylon": (1792, 384, 128, 128, 0.30, 0.30, 0.82, 0.0), "mesh": (1920, 384, 128, 128, 0.16, 0.16, 0.45, 0.2),
}
# name: (x, y, w, h, roughness, metallic)
DECAL = {
    "tread": (0, 256, 1024, 192, 0.90, 0.0), "sidewall": (0, 448, 1024, 64, 0.84, 0.0),
    "screen": (1024, 256, 384, 240, 0.10, 0.0), "plate": (1408, 256, 384, 192, 0.35, 0.05),
    "lens": (1792, 256, 128, 128, 0.06, 0.0), "srs": (1920, 256, 128, 128, 0.80, 0.0),
    "headbar": (0, 512, 1024, 64, 0.06, 0.0), "tailbar": (0, 576, 1024, 64, 0.07, 0.0),
    "rearscreen": (1024, 512, 256, 160, 0.12, 0.0), "hv": (1280, 512, 192, 128, 0.40, 0.0), "pads": (1472, 512, 192, 128, 0.55, 0.0),
}
# name: (sRGB colour, roughness, metallic)
SWATCH = {
    "gloss": ((0.030, 0.032, 0.036), 0.08, 0.0), "liner": ((0.040, 0.040, 0.043), 0.95, 0.0), "satin": ((0.085, 0.088, 0.094), 0.42, 0.1),
    "rubber": ((0.075, 0.076, 0.079), 0.90, 0.0), "rim": ((0.115, 0.118, 0.125), 0.40, 0.5), "cover": ((0.072, 0.074, 0.079), 0.52, 0.0),
    "cover_hi": ((0.125, 0.128, 0.135), 0.42, 0.05), "alu": ((0.72, 0.73, 0.75), 0.34, 0.9), "iron": ((0.36, 0.36, 0.37), 0.48, 0.8),
    "caliper": ((0.50, 0.51, 0.53), 0.38, 0.6), "chrome": ((0.90, 0.91, 0.93), 0.06, 1.0), "amber": ((0.96, 0.50, 0.04), 0.14, 0.0),
    "orange": ((0.98, 0.36, 0.02), 0.42, 0.0), "ltgrey": ((0.66, 0.665, 0.67), 0.74, 0.0), "midgrey": ((0.34, 0.345, 0.355), 0.80, 0.0),
    "headliner": ((0.24, 0.245, 0.255), 0.94, 0.0), "blue": ((0.10, 0.30, 0.62), 0.35, 0.0), "red": ((0.52, 0.010, 0.016), 0.10, 0.0),
    "led": ((0.99, 0.995, 1.0), 0.10, 0.0), "ambient": ((0.80, 0.90, 1.0), 0.30, 0.0),
}
SW_AT = {k: (64 * (i % 32), 704 + 64 * (i // 32)) for i, k in enumerate(SWATCH)}
LIT = {"screen": 1.0, "rearscreen": 1.0, "ambient": 0.55}    # what glows on Car_Body_Parts


def smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def grid(h, w):
    return np.mgrid[0:h, 0:w].astype(np.float64) + 0.5


def mix(img, col, m):
    img += (np.array(col, float) - img) * np.clip(m, 0, 1)[..., None]


def noise(h, w, ch, cw, seed):
    """Smooth value noise with ch x cw cells. Tiles in both directions."""
    g = np.random.default_rng(seed).random((ch, cw))

    def axis(n, c):
        t = np.arange(n) / n * c
        i = t.astype(int)
        f = t - i
        return i, (i + 1) % c, f * f * (3 - 2 * f)
    i, j, f = axis(h, ch)
    k, m, e = axis(w, cw)
    return (g[np.ix_(i, k)] * (1 - e) + g[np.ix_(i, m)] * e) * (1 - f)[:, None] + (g[np.ix_(j, k)] * (1 - e) + g[np.ix_(j, m)] * e) * f[:, None]


def text(img, s, cx, cy, col, width, height, font=FONT_SANS):
    """Anti-aliased text centred on (cx, cy) pixels. Returns its coverage."""
    h, w, _ = img.shape
    k = 3
    m = raster_text((h * k, w * k), s, cx * k, cy * k, font, width=width * k, height=height * k).reshape(h, k, w, k).mean((1, 3))
    mix(img, col, m)
    return m


def atlas():
    alb = np.full((N, N, 3), 0.5)
    orm = np.full((N, N, 3), (1.0, 0.6, 0.0))
    hgt = np.zeros((N, N))

    def region(rect, rgb, ro, me):
        x, y, w, h = rect
        s = np.s_[y:y + h, x:x + w]
        alb[s], orm[s] = rgb, (1.0, ro, me)
        yy, xx = grid(h, w)
        return alb[s], orm[s], hgt[s], xx, yy, w, h

    def tile(key, rgb):
        return region(TILE[key][:4], rgb, *TILE[key][6:])

    def dec(key, rgb):
        return region(DECAL[key][:4], rgb, *DECAL[key][4:])

    for key, (rgb, ro, me) in SWATCH.items():
        region((*SW_AT[key], 64, 64), rgb, ro, me)

    # 30X cold-rolled stainless. The grain runs along u, which every panel maps to its long direction. Streaks of three
    # widths, a faint rolling mottle, and a few hand marks that only show in the roughness.
    a, o, g, x, y, w, h = tile("steel", (0.765, 0.772, 0.785))
    fine, mid, wide = noise(h, w, 1024, 10, 1), noise(h, w, 400, 6, 2), noise(h, w, 90, 4, 3)
    grain = 0.55 * fine + 0.30 * mid + 0.15 * wide - 0.5
    mottle = noise(h, w, 5, 9, 4) - 0.5
    a *= (1 + 0.085 * grain + 0.022 * mottle)[..., None]
    a *= 1 + np.array((0.006, 0.0, -0.008)) * mottle[..., None]
    marks = smooth(0.66, 0.92, noise(h, w, 12, 22, 5)) * smooth(0.45, 0.8, noise(h, w, 40, 60, 6))
    o[..., 1] = np.clip(0.26 + 0.13 * grain + 0.03 * mottle + 0.05 * marks, 0.16, 0.42)
    g += 0.55 * grain

    a, o, g, x, y, w, h = tile("plastic", (0.098, 0.101, 0.107))                 # pebbled black composite
    p = 0.6 * noise(h, w, 128, 128, 11) + 0.4 * noise(h, w, 48, 48, 12)
    a *= (0.86 + 0.28 * p)[..., None]
    o[..., 1] += 0.16 * (p - 0.5)
    g += 1.1 * p
    a, o, g, x, y, w, h = tile("bedliner", (0.092, 0.094, 0.099))
    p = noise(h, w, 128, 128, 13)
    rib = smooth(0.3, 0.7, 0.5 + 0.5 * np.sin(x * 2 * PI / 32))
    a *= (0.74 + 0.30 * rib + 0.22 * p)[..., None]
    g += 2.6 * rib + 1.0 * p
    for key, c in (("white", (0.86, 0.86, 0.85)), ("char", (0.16, 0.163, 0.172))):     # perforated synthetic leather
        a, o, g, x, y, w, h = tile(key, c)
        p = smooth(1.9, 0.7, np.hypot(x % 6.4 - 3.2, y % 6.4 - 3.2)) * (np.abs(x - 128) < 90)
        seam = smooth(2.4, 1.0, np.minimum(np.abs(x - 32), np.abs(x - 224)))
        a *= (0.97 + 0.05 * noise(h, w, 64, 64, 14))[..., None]
        a *= (1 - 0.26 * p - 0.34 * seam)[..., None]
        g -= 1.5 * p + 2.4 * seam
    a, o, g, x, y, w, h = tile("dash", (0.235, 0.24, 0.25))                     # woven textile
    wv = np.sin(x * PI / 2) * np.sin(y * PI / 2)
    a *= (0.95 + 0.06 * wv + 0.10 * (noise(h, w, 90, 90, 15) - 0.5))[..., None]
    g += 0.5 * wv
    a, o, g, x, y, w, h = tile("carpet", (0.120, 0.122, 0.130))
    p = noise(h, w, 128, 128, 16)
    a *= (0.70 + 0.6 * p)[..., None]
    g += 1.6 * p
    a, o, g, x, y, w, h = tile("rotor", (0.66, 0.67, 0.69))                     # polar: turned face, slots, drillings
    r, an = np.hypot(x - 128, y - 128), np.arctan2(y - 128, x - 128)
    a *= (0.92 + 0.08 * np.sin(r * 2.2))[..., None]
    sw = ((an + r * 0.006) * 24 / (2 * PI)) % 1 - 0.5
    hole = np.hypot(sw * 2 * PI * r / 24, (r % 19) - 9.5) < 2.3
    m = hole & (r > 72) & (r < 120)
    mix(a, (0.07, 0.07, 0.08), m * 1.0)
    o[..., 2] *= 1 - 0.8 * m
    mix(a, (0.33, 0.33, 0.34), smooth(66, 62, r))
    a, o, g, x, y, w, h = tile("fins", (0.20, 0.21, 0.23))
    mix(a, (0.62, 0.64, 0.67), (x % 6 < 2.5) * 0.9)
    mix(a, (0.74, 0.76, 0.79), (y % 32 < 7) * 1.0)
    g += 2.0 * (y % 32 < 7)
    a, o, g, x, y, w, h = tile("nylon", (0.93, 0.925, 0.90))
    wv = np.sin(x * PI / 4) * np.sin(y * PI / 4)
    a *= (0.95 + 0.05 * wv)[..., None]
    g += 0.6 * wv
    a, o, g, x, y, w, h = tile("mesh", (0.105, 0.108, 0.115))                   # hexagonal intake mesh
    u, v = x / 16, y / 12.8
    row = np.floor(v)
    d = np.maximum(np.abs((u + 0.5 * (row % 2)) % 1 - 0.5) * 1.1, np.abs(v % 1 - 0.5))
    m = smooth(0.42, 0.34, d)
    a *= (1 - 0.85 * m)[..., None]
    o[..., 0] *= 1 - 0.7 * m
    g -= 3.5 * m

    # Tyre: one strip is half a turn, outer edge at the top
    a, o, g, x, y, w, h = dec("tread", (0.082, 0.083, 0.087))
    zig = np.abs((x + 16 * np.sign(np.sin(y / h * PI * 4)) * np.abs(np.sin(y / h * PI * 4)) ** 0.5) % 51.2 - 25.6)
    m = np.maximum(smooth(5.0, 3.2, zig), smooth(6, 4, np.abs(y - h / 2)))
    m = np.maximum(m, 0.6 * smooth(1.8, 0.8, np.abs((x + y * 0.5) % 17.07 - 8.5)))
    a *= (1 - 0.68 * m)[..., None]
    o[..., 0] *= 1 - 0.5 * m
    g -= 4.0 * m
    a, o, g, x, y, w, h = dec("sidewall", (0.078, 0.079, 0.082))
    for cx, s in ((0.14, "GOODYEAR"), (0.39, "WRANGLER"), (0.64, "TERRITORY RT"), (0.89, "35 IN  LT285/65R20")):
        g += 3.0 * text(a, s, w * cx, h * 0.50, (0.185, 0.187, 0.19), width=w * 0.20, height=h * 0.40, font=FONT_BLACK)
    for r in (0.10, 0.88):
        g += 2.0 * smooth(2.2, 0.8, np.abs(y - h * r))

    # Oregon plate: pale sky, Cascade ridge, Douglas fir
    a, o, g, x, y, w, h = dec("plate", (0.74, 0.85, 0.92))
    a += (np.array((0.96, 0.93, 0.86)) - a) * (0.6 * y / h)[..., None]
    ridge = h * (0.62 - 0.08 * np.abs(np.sin(x / w * 9)) - 0.15 * np.exp(-((x / w - 0.30) / 0.10) ** 2))
    mix(a, (0.50, 0.64, 0.78), smooth(-1, 1, y - ridge) * 0.9)
    t = (y - h * 0.20) / (h * 0.64)
    mix(a, (0.16, 0.42, 0.26), 0.62 * ((t > 0) & (t < 1) & (np.abs(x - w / 2) < t * w * 0.11 * (0.75 + 0.25 * np.sin(t * 26)))))
    text(a, "OREGON", w * 0.5, h * 0.13, (0.05, 0.14, 0.38), width=w * 0.40, height=h * 0.15, font=FONT_BLACK)
    g += 3.0 * text(a, "EV 9402", w * 0.5, h * 0.58, (0.03, 0.07, 0.22), width=w * 0.86, height=h * 0.46, font=FONT_BLACK)
    for cx, c in ((0.08, (0.84, 0.22, 0.14)), (0.92, (0.95, 0.76, 0.12))):
        mix(a, c, (np.abs(x - w * cx) < w * 0.045) & (np.abs(y - h * 0.89) < h * 0.06))
    mix(a, (0.06, 0.13, 0.32), np.minimum(np.minimum(x, w - x), np.minimum(y, h - y)) < 4)

    # 18.5 inch centre display: truck telemetry on the left, EV map with the route on the right
    a, o, g, x, y, w, h = dec("screen", (0.88, 0.895, 0.91))
    left = x < w * 0.34
    text(a, "42", w * 0.17, h * 0.15, (0.08, 0.09, 0.11), width=w * 0.13, height=h * 0.14, font=FONT_BLACK)
    text(a, "MPH", w * 0.17, h * 0.265, (0.38, 0.40, 0.44), width=w * 0.07, height=h * 0.04)
    px, py = (x - w * 0.17) / (w * 0.13), (y - h * 0.58) / (h * 0.13)            # side view of the truck
    roof = np.where(px < -0.15, (px + 0.97) / 0.82, 1 - (px + 0.15) / 1.12 * 0.62)
    mix(a, (0.58, 0.60, 0.63), (np.abs(px) < 0.97) & (py < 0.35) & (py > 0.05 - 0.85 * roof))
    for cx in (-0.62, 0.60):
        mix(a, (0.10, 0.10, 0.12), np.hypot(x - w * (0.17 + 0.13 * cx), y - h * 0.63) < h * 0.052)
    mix(a, (0.76, 0.78, 0.80), (np.abs(x - w * 0.17) < w * 0.13) & (np.abs(y - h * 0.80) < h * 0.022))
    mix(a, (0.16, 0.74, 0.36), (x > w * 0.04) & (x < w * 0.245) & (np.abs(y - h * 0.80) < h * 0.022))
    text(a, "82%  271 MI", w * 0.17, h * 0.735, (0.15, 0.17, 0.20), width=w * 0.20, height=h * 0.05)
    mix(a, (0.80, 0.84, 0.82), ~left)
    for k in range(7):                                                          # street grid, turned as in Portland's east side
        mix(a, (0.97, 0.97, 0.96), ~left & (np.abs((x + 0.12 * y) - w * (0.38 + 0.10 * k)) < 1.8))
        mix(a, (0.97, 0.97, 0.96), ~left & (np.abs((y - 0.12 * x) - h * (-0.05 + 0.155 * k)) < 1.8))
    mix(a, (0.45, 0.68, 0.88), ~left & (np.abs(x - w * (0.53 + 0.05 * np.sin(y / 34))) < w * 0.032))
    mix(a, (0.98, 0.80, 0.34), ~left & (np.abs(y - h * 0.34 - 0.20 * (x - w * 0.34)) < 3.2))
    route = (np.abs(x - w * 0.76) < 3.4) & (y > h * 0.34) | (np.abs(y - h * 0.34) < 3.4) & (x > w * 0.76) & (x < w * 0.93)
    mix(a, (0.12, 0.42, 0.96), ~left & route)
    mix(a, (1, 1, 1), np.hypot(x - w * 0.76, y - h * 0.70) < 9)
    mix(a, (0.12, 0.42, 0.96), np.hypot(x - w * 0.76, y - h * 0.70) < 6.5)
    mix(a, (0.90, 0.14, 0.16), np.hypot(x - w * 0.93, y - h * 0.34) < 7)
    mix(a, (0.13, 0.14, 0.16), y > h * 0.91)
    for k, c in enumerate(((0.9, 0.9, 0.9), (0.25, 0.75, 0.40), (0.95, 0.35, 0.30), (0.95, 0.75, 0.25), (0.35, 0.60, 0.98), (0.9, 0.9, 0.9))):
        mix(a, c, (np.abs(x - w * (0.30 + 0.08 * k)) < 5) & (np.abs(y - h * 0.955) < 5))
    for cx, s in ((0.08, "68"), (0.92, "70")):
        text(a, s, w * cx, h * 0.955, (0.95, 0.96, 0.97), width=w * 0.05, height=h * 0.05)
    mix(a, (0.02, 0.02, 0.025), np.minimum(np.minimum(x, w - x), np.minimum(y, h - y)) < 4)

    a, o, g, x, y, w, h = dec("rearscreen", (0.10, 0.11, 0.13))
    mix(a, (0.20, 0.24, 0.34), (x < w * 0.44) & (y > h * 0.10) & (y < h * 0.80) & (x > w * 0.05))
    for k in range(4):
        mix(a, (0.55, 0.57, 0.60), (x > w * 0.50) & (x < w * (0.90 - 0.09 * (k % 3))) & (np.abs(y - h * (0.20 + 0.17 * k)) < 3))
    mix(a, (0.25, 0.60, 0.98), (x > w * 0.05) & (x < w * 0.60) & (np.abs(y - h * 0.90) < 2.5))
    a, o, g, x, y, w, h = dec("lens", (0.30, 0.33, 0.37))                       # square projector module
    q = np.maximum(np.abs(x - 64), np.abs(y - 64))
    mix(a, (0.97, 0.985, 1.0), smooth(46, 42, q))
    mix(a, (0.66, 0.74, 0.84), smooth(2, 0.5, np.abs(q - 34)))
    a, o, g, x, y, w, h = dec("srs", (0.93, 0.925, 0.90))
    text(a, "SRS", 64, 64, (0.40, 0.40, 0.42), width=70, height=34, font=FONT_BLACK)
    # Lightbars are even: one bright core across the height, no segments along the length
    a, o, g, x, y, w, h = dec("headbar", (0.95, 0.97, 1.0))
    mix(a, (1, 1, 1), smooth(0.42, 0.25, np.abs(y / h - 0.5)))
    a, o, g, x, y, w, h = dec("tailbar", (0.46, 0.006, 0.014))
    mix(a, (0.70, 0.012, 0.018), smooth(0.40, 0.15, np.abs(y / h - 0.5)))
    a, o, g, x, y, w, h = dec("hv", (0.97, 0.60, 0.04))
    mix(a, (0.05, 0.05, 0.05), (np.abs(x - w * 0.24) < (y - h * 0.16) * 0.50) & (y > h * 0.16) & (y < h * 0.84))
    mix(a, (0.97, 0.60, 0.04), (np.abs(x - w * 0.24 + (y - h * 0.55) * 0.3) < 4) & (y > h * 0.36) & (y < h * 0.76))
    text(a, "HIGH VOLTAGE", w * 0.70, h * 0.36, (0.05, 0.05, 0.05), width=w * 0.50, height=h * 0.15, font=FONT_BLACK)
    text(a, "800 V DC", w * 0.70, h * 0.66, (0.05, 0.05, 0.05), width=w * 0.40, height=h * 0.15)
    a, o, g, x, y, w, h = dec("pads", (0.085, 0.087, 0.092))                    # twin wireless chargers
    for cx in (0.27, 0.73):
        q = np.maximum(np.abs(x - w * cx) / (w * 0.20), np.abs(y - h * 0.5) / (h * 0.42))
        mix(a, (0.20, 0.205, 0.215), smooth(1.0, 0.97, q))
        g -= 2.0 * smooth(1.0, 0.95, q)

    # Normals per tile, so that no edge bleeds into a neighbour
    nrm = np.full((N, N, 3), (0.5, 0.5, 1.0))
    for x, y, w, h in [t[:4] for t in (*TILE.values(), *DECAL.values())]:
        s = np.s_[y:y + h, x:x + w]
        q = hgt[s]
        gx, gy = (np.roll(q, -1, 1) - np.roll(q, 1, 1)) / 2, (np.roll(q, -1, 0) - np.roll(q, 1, 0)) / 2
        n = np.stack([-gx, gy, np.full_like(q, 2.2)], -1)
        nrm[s] = n / np.linalg.norm(n, axis=-1, keepdims=True) * 0.5 + 0.5
    emi = np.zeros((N, N, 3))
    for key, k in LIT.items():
        x, y, w, h = DECAL[key][:4] if key in DECAL else (*SW_AT[key], 64, 64)
        emi[y:y + h, x:x + w] = alb[y:y + h, x:x + w] * k
    return alb, orm, nrm, emi.reshape(N // 2, 2, N // 2, 2, 3).mean((1, 3))


def packed(name, px3, data):
    """Blender 5.3 embeds a black PNG when a generated image is packed: save, reload, then pack."""
    path = TMP / f"{name}.png"
    h, w, _ = px3.shape
    gen = bpy.data.images.new(name + "_gen", w, h, alpha=False)
    px = np.ones((h, w, 4), np.float32)
    px[..., :3] = np.flipud(np.clip(px3, 0, 1))
    gen.pixels.foreach_set(px.ravel())
    gen.update()
    gen.filepath_raw, gen.file_format = str(path), "PNG"
    gen.save()
    bpy.data.images.remove(gen)
    img = bpy.data.images.load(str(path))
    img.name = name
    if data:
        img.colorspace_settings.name = "Non-Color"
    img.pack()
    return img


def build_materials():
    alb, orm, nrm, emi = atlas()
    img = {"alb": packed("cyber_albedo", alb, False), "orm": packed("cyber_orm", orm, True), "nrm": packed("cyber_normal", nrm, True), "emi": packed("cyber_emission", emi, False)}
    mats = {}
    for name in MATERIALS:
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        m.use_backface_culling = name != GLASS                                  # panes are seen from both sides
        nt = m.node_tree
        b = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")

        def tex(k):
            t = nt.nodes.new("ShaderNodeTexImage")
            t.image = img[k]
            return t.outputs["Color"]
        mats[name] = m
        if name == GLASS:                                                       # one flat tint, no texture: nothing can stripe
            b.inputs["Base Color"].default_value = (0.012, 0.016, 0.020, 1)
            b.inputs["Alpha"].default_value = 0.36
            b.inputs["Roughness"].default_value, b.inputs["Metallic"].default_value = 0.05, 0.0
            m.surface_render_method = "BLENDED"
            continue
        base = tex("alb")
        nt.links.new(base, b.inputs["Base Color"])
        if name in (HEAD, TAIL):
            b.inputs["Roughness"].default_value, b.inputs["Metallic"].default_value = 0.06, 0.0
            b.inputs["Coat Weight"].default_value, b.inputs["Coat Roughness"].default_value = 0.9, 0.03
            nt.links.new(base, b.inputs["Emission Color"])
            b.inputs["Emission Strength"].default_value = 1.0 if name == HEAD else 0.35
            continue
        sep = nt.nodes.new("ShaderNodeSeparateColor")
        nt.links.new(tex("orm"), sep.inputs["Color"])
        nt.links.new(sep.outputs["Green"], b.inputs["Roughness"])
        nt.links.new(sep.outputs["Blue"], b.inputs["Metallic"])
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nt.links.new(tex("nrm"), nm.inputs["Color"])
        nt.links.new(nm.outputs["Normal"], b.inputs["Normal"])
        if name == PARTS:
            nt.links.new(tex("emi"), b.inputs["Emission Color"])
            b.inputs["Emission Strength"].default_value = 1.0
    return mats


# =============================================================================
# MESH BUILDER (Godot space)
# =============================================================================

def V(*a):
    return np.array(a, float)


def unit(v):
    return v / np.linalg.norm(v)


def rot(axis, deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return {"x": np.array([[1, 0, 0], [0, c, -s], [0, s, c]]), "y": np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]]), "z": np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])}[axis]


def newell(p):
    return np.cross(p, np.roll(p, -1, 0)).sum(0) / 2


def ears(q):
    """Triangulates a simple counter-clockwise 2D polygon, concave or not."""
    idx, out = list(range(len(q))), []

    def area(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    while len(idx) > 3:
        best = None
        for k in range(len(idx)):
            i, j, m = idx[k - 1], idx[k], idx[(k + 1) % len(idx)]
            s = area(q[i], q[j], q[m])
            if s <= 1e-10 or any(min(area(q[i], q[j], q[n]), area(q[j], q[m], q[n]), area(q[m], q[i], q[n])) >= -1e-12 for n in idx if n not in (i, j, m)):
                continue
            e = max(np.linalg.norm(q[i] - q[j]), np.linalg.norm(q[j] - q[m]), np.linalg.norm(q[m] - q[i]))
            if best is None or s / e ** 2 > best[0]:
                best = (s / e ** 2, k, (i, j, m))
        if best is None:
            raise ValueError("polygon is not simple")
        out.append(best[2])
        idx.pop(best[1])
    return out + [tuple(idx)]


class Mesh:
    def __init__(self, name, pivot=(0, 0, 0)):
        self.name, self.pivot = name, V(*pivot)
        self.v, self.f, self.uv, self.m, self.soft, self.mats = [], [], [], [], [], []
        self.R, self.T, self.round = np.eye(3), np.zeros(3), False

    def at(self, t=(0, 0, 0), r=None):
        """Places everything emitted from now on."""
        self.R, self.T = np.eye(3) if r is None else r, V(*t)

    def face(self, pts, uvs, mat, facing):
        """Adds a polygon, turned so that it looks along `facing`. Coincident corners are dropped."""
        p = np.array(pts, float)
        keep = [i for i in range(len(p)) if np.abs(p[i] - p[i - 1]).max() > 1e-6]
        if len(keep) < 3:
            return
        p, uvs = p[keep], [uvs[i] for i in keep]
        n = newell(p - p[0])
        if np.linalg.norm(n) < 1e-9:
            return
        if n @ np.array(facing, float) < 0:
            p, uvs, n = p[::-1], uvs[::-1], -n
        faces = [tuple(range(len(p)))]
        if len(p) > 4:
            e = unit(np.cross(n, V(0, 1, 0) if abs(n[1]) < 0.9 * np.linalg.norm(n) else V(1, 0, 0)))
            faces = ears(np.stack([p @ e, p @ np.cross(unit(n), e)], 1))
        if mat not in self.mats:
            self.mats.append(mat)
        q = p @ self.R.T + self.T
        for f in faces:
            i = len(self.v)
            self.v += [q[k] for k in f]
            self.f.append(list(range(i, i + len(f))))
            self.uv.append([(float(uvs[k][0]), float(uvs[k][1])) for k in f])
            self.m.append(self.mats.index(mat))
            self.soft.append(self.round)

    def sw(self, pts, key, facing, mat=None):
        """Polygon in a swatch or planar-mapped into a tile. Steel keeps its grain along the car (or across the fascias)."""
        p = np.array(pts, float)
        if key == "glass":
            return self.face(p, [(0.5, 0.5)] * len(p), GLASS, facing)
        ax = int(np.argmax(np.abs(newell(p - p[0]))))
        q = p[:, ((2, 1), (2, 0) if key == "steel" else (0, 2), (0, 1))[ax]]
        q = q - q.min(0)
        if key in TILE:
            x, y, w, h, sx, sy = TILE[key][:6]
            pad = 3
        else:
            (x, y), w, h, sx, sy, pad = SW_AT[key], 64, 64, 1.0, 1.0, 20
        q = q / np.maximum((sx, sy), q.max(0))
        uv = [((x + pad + a * (w - 2 * pad)) / N, 1 - (y + h - pad - b * (h - 2 * pad)) / N) for a, b in q]
        self.face(p, uv, mat or (PAINT if key == "steel" else PARTS), facing)

    def decal(self, pts, key, facing, mat=PARTS, sub=(0, 0, 1, 1)):
        """pts: bottom left, bottom right, top right, top left as read. sub: part of the picture, from its lower left."""
        x, y, w, h = DECAL[key][:4]
        u = [(x + 1 + a * (w - 2)) / N for a in (sub[0], sub[2])]
        v = [1 - (y + h - 1 - a * (h - 2)) / N for a in (sub[1], sub[3])]
        self.face(pts, [(u[0], v[0]), (u[1], v[0]), (u[1], v[1]), (u[0], v[1])], mat, facing)

    def panel(self, pts, facing, key="steel", seams=None, gap=0.0026, bevel=0.0030, depth=0.020):
        """Sheet-metal panel. Every edge flagged in `seams` (edge i runs from pts[i] to pts[i+1]) is pulled back by half the
        shut line, chamfered and folded inwards; the others stay flush with their neighbour. Also works for concave outlines."""
        p = np.array(pts, float)
        seams = [True] * len(p) if seams is None else list(seams)
        n = newell(p - p[0])
        if n @ np.array(facing, float) < 0:
            p, n = p[::-1], -n
            seams = seams[::-1][1:] + seams[::-1][:1]
        n = unit(n)
        e0 = unit(p[1] - p[0] - n * ((p[1] - p[0]) @ n))
        e1 = np.cross(n, e0)
        q, lift = np.stack([p @ e0, p @ e1], 1), p @ n
        d = np.roll(q, -1, 0) - q
        d /= np.linalg.norm(d, axis=1, keepdims=True)
        inward = np.stack([-d[:, 1], d[:, 0]], 1)

        def ring(off, down):
            out = []
            for i in range(len(q)):
                a, b = i - 1, i
                oa, ob = off * seams[a], off * seams[b]
                det = d[a] @ inward[b]
                k = inward[a] * oa + d[a] * ((ob - oa * (inward[a] @ inward[b])) / det) if abs(det) > 1e-4 else inward[b] * max(oa, ob)
                s = q[i] + k
                out.append(e0 * s[0] + e1 * s[1] + n * (lift[i] - down))
            return out
        A, B, C = ring(gap + bevel, 0.0), ring(gap, bevel * 0.8), ring(gap, depth)
        self.sw(A, key, n)
        for i, on in enumerate(seams):
            if on:
                j = (i + 1) % len(q)
                side = -(e0 * inward[i, 0] + e1 * inward[i, 1])
                self.sw([A[i], A[j], B[j], B[i]], key, n + side)
                self.sw([B[i], B[j], C[j], C[i]], "liner", side)             # the gap itself reads dark

    def box(self, c, s, key, bevel=0.0, r=None, skip="", mat=None):
        """Box by centre and size, turned by r about its centre. skip: faces left out, e.g. "-y+x"."""
        c, h = V(*c), V(*s) / 2
        r = np.eye(3) if r is None else r

        def put(q, f):
            self.sw([c + r @ v for v in q], key, r @ f, mat)
        b = min(bevel, h.min() * 0.9)
        for ax in range(3):
            i, j = [k for k in range(3) if k != ax]
            for sg in (-1, 1):
                if "-+"[sg > 0] + "xyz"[ax] in skip:
                    continue
                f = np.zeros(3)
                f[ax] = sg
                q = []
                for u, v in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                    p = f * h
                    p[i], p[j] = u * (h[i] - b), v * (h[j] - b)
                    q.append(p)
                put(q, f)
            for u in (-1, 1) if b else ():
                for v in (-1, 1):
                    f, q = np.zeros(3), []
                    f[i], f[j] = u, v
                    for t, di, dj in ((-1, 0, b), (1, 0, b), (1, b, 0), (-1, b, 0)):
                        p = np.zeros(3)
                        p[ax], p[i], p[j] = t * (h[ax] - b), u * (h[i] - di), v * (h[j] - dj)
                        q.append(p)
                    put(q, f)
        if b:
            for sg in np.array(np.meshgrid((-1, 1), (-1, 1), (-1, 1))).T.reshape(-1, 3):
                put([sg * (h - b * (1 - np.eye(3)[i])) for i in range(3)], sg.astype(float))

    def loft(self, rings, key, caps=(True, True), closed=True, mat=None):
        """Skin over cross-sections with equal point counts. key: a name, or key(ring, point)."""
        rings = [np.array(r, float) for r in rings]
        k_of = key if callable(key) else (lambda i, j: key)
        n = len(rings[0])
        quads, vote = [], 0.0
        for i, (A, B) in enumerate(zip(rings, rings[1:])):
            mid = (A.mean(0) + B.mean(0)) / 2
            for j in range(n if closed else n - 1):
                q = np.array([A[j], A[(j + 1) % n], B[(j + 1) % n], B[j]])
                area = newell(q - q[0])
                vote += area @ (q.mean(0) - mid)
                quads.append((q, k_of(i, j), area))
        for q, k, area in quads:                                                # one orientation for all: hollows face outwards too
            self.sw(q, k, area if vote > 0 else -area, mat)
        if caps[0]:
            self.sw(rings[0], k_of(0, -1), rings[0].mean(0) - rings[1].mean(0), mat)
        if caps[1]:
            self.sw(rings[-1], k_of(len(rings) - 2, -1), rings[-1].mean(0) - rings[-2].mean(0), mat)

    def tube(self, pts, r, key, segs=6, closed=False):
        p = [V(*q) for q in pts]
        n, rings, up = len(p), [], None
        for i in range(n):
            a = p[i - 1] if closed or i else p[i]
            b = p[(i + 1) % n] if closed or i < n - 1 else p[i]
            d = unit(b - a)
            up = np.cross(d, V(0, 1, 0) if abs(d[1]) < 0.9 else V(0, 0, 1)) if up is None else up - d * (up @ d)
            up = unit(up)
            w = np.cross(d, up)
            rings.append([p[i] + (up * math.cos(t) + w * math.sin(t)) * r for t in (2 * PI * j / segs for j in range(segs))])
        keep, self.round = self.round, True
        self.loft(rings + rings[:1] if closed else rings, key, (not closed,) * 2)
        self.round = keep

    def lathe(self, prof, segs, key, axis=(1, 0, 0), origin=(0, 0, 0), strip=None, hard=False):
        """Revolves (t, r) around `axis`; outward is to the left of the profile. strip: band -> (decal, v0, v1), twice a turn."""
        o, d = V(*origin), unit(V(*axis))
        up = V(0, 1, 0) if abs(d[1]) < 0.9 else V(0, 0, 1)
        w = np.cross(d, up)
        dirs = [-(up * math.cos(a) + w * math.sin(a)) for a in (2 * PI * j / segs for j in range(segs + 1))]   # the first points straight down
        keep, self.round = self.round, not hard
        for i, ((t0, r0), (t1, r1)) in enumerate(zip(prof, prof[1:])):
            k = key if isinstance(key, str) else key[i]
            for j in range(segs):
                e, f = dirs[j], dirs[j + 1]
                q = [o + d * t0 + e * r0, o + d * t0 + f * r0, o + d * t1 + f * r1, o + d * t1 + e * r1]
                out = (e + f) / 2 * (t1 - t0) - d * (r1 - r0)
                if strip and i in strip:
                    name, v0, v1 = strip[i]
                    a = (2 * j / segs) % 1
                    self.decal(q, name, out, sub=(1 - a, v0, 1 - a - 2 / segs, v1))
                else:
                    self.sw(q, k, out)
        self.round = keep

    def tris(self):
        return sum(len(f) - 2 for f in self.f)

    def finish(self, mats, root):
        bm = bmesh.new()
        uvl, tag = bm.loops.layers.uv.new("UVMap"), bm.faces.layers.int.new("soft")
        vs = [bm.verts.new(G2B @ Vector(v - self.pivot)) for v in self.v]
        for idx, uvs, mi, soft in zip(self.f, self.uv, self.m, self.soft):
            f = bm.faces.new([vs[i] for i in idx])
            f.material_index, f.smooth, f[tag] = mi, True, int(soft)
            for lp, uv in zip(f.loops, uvs):
                lp[uvl].uv = uv
        bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=2e-5)
        bmesh.ops.triangulate(bm, faces=bm.faces[:])
        bm.normal_update()
        for e in bm.edges:                                                      # folded sheet stays crisp, turned parts are round
            lim = 50 if all(f[tag] for f in e.link_faces) else 8
            e.smooth = len(e.link_faces) == 2 and e.calc_face_angle(0.0) < math.radians(lim)
        bm.faces.layers.int.remove(tag)
        me = bpy.data.meshes.new(self.name)
        bm.to_mesh(me)
        bm.free()
        for m in self.mats:
            me.materials.append(mats[m])
        ob = bpy.data.objects.new(self.name, me)
        ob.location = G2B @ Vector(self.pivot)
        ob.parent = root
        bpy.context.scene.collection.objects.link(ob)


# =============================================================================
# BODY SURFACES. s = -1 driver's side, +1 passenger's side; u = -1..1 across the car
# =============================================================================

def lerp(a, b, t):
    return a + (b - a) * t


def g(u):
    """Plan shape shared by nose, tail, cowl and the planes between them: flat centre, two facets towards each corner."""
    return float(np.interp(abs(u), [0.0, 0.45, 0.75, 1.0], [0.0, 0.0, 0.34, 1.0]))


CAN = 0.93                                                  # inner edge of the cantrail
HOOD_U = [-CAN, -0.75, -0.45, 0.45, 0.75, CAN]
FULL_U = [-1.0, -0.75, -0.45, 0.45, 0.75, 1.0]


def nose_z(u):
    return Z_NOSE + 0.16 * g(u)


def tail_z(u):
    return Z_TAIL - 0.05 * g(u)


def top(u, z, out=0.0):
    """The two planes that meet at the apex. out: metres above the sheet metal."""
    if z <= ZA:
        k = (ZA - z) / (ZA + 2.66)
        x, y = 0.67 + 0.25 * k, HEIGHT - 0.2729 * (ZA - z) - (0.030 + 0.0137 * k) * g(u)
    else:
        k = (z - ZA) / (Z_TAIL - ZA)
        x, y = 0.67 + 0.22 * k, HEIGHT - 0.1633 * (z - ZA) - (0.030 - 0.018 * k) * g(u)
    return V(u * x, y + out, z)


def crease(z, s=1):
    """Shoulder line: widest part of the sheet metal."""
    return V(s * np.interp(z, [ZC_F, Z_FD, Z_RD, ZC_R], [0.935, 0.985, 0.988, 0.938]), 1.055 + (z - ZC_F) * 0.0266, z)


def side(z, y, s=1, out=0.0):
    c = crease(z)
    return V(s * (c[0] - 0.055 * (c[1] - y) / (c[1] - ROCKER) + out), y, z)


def upper(z, d, s=1, below=False, inset=0.0):
    """Point on the side facet, d metres above the crease, or with `below` d metres under the cantrail."""
    a, b = crease(z), top(1, z)
    e = unit(b - a)
    p = b - e * d if below else a + e * d
    n = V(e[1], -e[0], 0)
    p = p - n * inset
    return V(s * p[0], p[1], p[2])


def rail_w(z):
    """Visible width of the steel cantrail on the side facet."""
    return float(np.interp(z, [ZC_F, -1.62, ZC_R], [0.010, 0.050, 0.045]))


SILL = 0.035                                                # steel strip between the crease and the side glass


def fascia(u, y, dz, rear=False):
    z = ZC_R if rear else ZC_F
    c, e = crease(z), top(1, z)
    w = side(z, y)[0] if y < c[1] else np.interp(y, [c[1], e[1]], [c[0], e[0]])
    return V(u * w, y, (tail_z(u) if rear else nose_z(u)) + dz)


def arch(az, grow=0.0):
    """Trapezoidal wheel opening as (z, y), front to back. grow = 1 gives the outer edge of the flare."""
    i = np.array([(-0.555, 0.40), (-0.505, 0.715), (-0.270, 0.965), (0.270, 0.965), (0.505, 0.715), (0.555, 0.40)])
    o = np.array([(-0.640, 0.40), (-0.575, 0.755), (-0.310, 1.042), (0.310, 1.042), (0.575, 0.755), (0.640, 0.40)])
    q = i + (o - i) * grow
    return [(az + z, y) for z, y in q]


def strip(b, rows, key, facing, mat=None):
    """Quads between polylines with equal point counts."""
    for A, B in zip(rows, rows[1:]):
        for i in range(len(A) - 1):
            b.sw([A[i], A[i + 1], B[i + 1], B[i]], key, facing, mat)


# =============================================================================
# CHASSIS: fenders, flares, cantrails, roof glass, sails, bed, fascias, underbody
# =============================================================================

def emit_flares(b):
    for s in (-1, 1):
        for az, inner in ((AX_F, 0.60), (AX_R, 0.69)):
            I, M, O = arch(az), arch(az, 0.62), arch(az, 1.0)

            def lip(z):
                return s * (WIDTH / 2 - 0.030 * max(0.0, abs(z - az) - 0.30) / 0.34)
            a = [V(lip(z), y, z) for z, y in I]
            a2 = [V(lip(z), y, z) for z, y in arch(az, 0.10)]
            m = [V(lip(z) - s * 0.006, y, z) for z, y in M]
            o = [side(z, y, s, 0.004) for z, y in O]
            o = [V(o[i][0], y, z) for i, (z, y) in enumerate(O)]
            a = [p - V(s * 0.006, 0, 0) for p in a]
            well = [V(s * inner, y, z) for z, y in I]
            for i in range(5):
                mid = (a[i] + a[i + 1]) / 2
                inw = V(0, WHEEL_R - mid[1], az - mid[2])
                b.sw([a[i], a[i + 1], a2[i + 1], a2[i]], "plastic", V(s, 0, 0) + unit(inw))
                b.sw([a2[i], a2[i + 1], m[i + 1], m[i]], "plastic", (s, 0, 0))
                b.sw([m[i], m[i + 1], o[i + 1], o[i]], "plastic", V(s, 0, 0) - unit(inw))
                b.sw([a[i], a[i + 1], well[i + 1], well[i]], "liner", inw)
            b.sw(well, "liner", (s, 0, 0))
            for i, f in ((0, -1), (5, 1)):                                      # feet of the flare
                b.sw([a[i], m[i], o[i], V(s * 0.90, o[i][1], o[i][2])], "plastic", (0, -1, 0))
            # Armour fasteners and the front amber marker
            for i in (1, 4):
                z, y = (M[i][0] + a2[i][2]) / 2, (M[i][1] + a2[i][1]) / 2
                b.box((lip(z) - s * 0.002, y - 0.06, z + (0.012 if i == 4 else -0.012)), (0.006, 0.020, 0.020), "satin", skip="-x" if s > 0 else "+x")
            if az == AX_F:
                z, y = lerp(V(*M[0]), V(*M[1]), 0.62)
                b.box((lip(z) + s * 0.000, y, z), (0.008, 0.075, 0.018), "amber", r=rot("x", -11), skip="-x" if s > 0 else "+x")


def emit_sides(b):
    for s in (-1, 1):
        f = (s, 0, 0)
        # Front fender: lower facet around the flare, upper facet up to the cantrail, sharing the crease
        O = arch(AX_F, 1.0)
        foot = lerp(V(*O[5]), V(*O[4]), (ROCKER - 0.40) / (O[4][1] - 0.40))
        low = [(ZC_F - 0.014, None), (-2.665, 1.015), (-2.588, 0.775), O[1], O[2], O[3], O[4], (foot[0], ROCKER), (Z_FD, ROCKER), (Z_FD, None)]
        b.panel([crease(z, s) if y is None else side(z, y, s) for z, y in low], f, seams=[True] * 9 + [False])
        gz0, gz1 = -1.96, -1.62                                                 # slanted front edge of the side glass
        up = [crease(ZC_F - 0.014, s), crease(Z_FD, s), upper(Z_FD, SILL, s), upper(gz0, SILL, s), upper(gz1, rail_w(gz1), s, True), upper(ZC_F - 0.010, rail_w(ZC_F), s, True)]
        b.panel(up, (s, 1, 0), seams=[False, True, True, True, True, True])
        # Black quarter panel, then the fixed quarter glass
        q = [upper(gz0 - 0.015, SILL - 0.008, s, inset=0.006), upper(-1.50, SILL - 0.008, s, inset=0.006), upper(-1.50, 0.044, s, True, 0.006), upper(gz1 - 0.015, 0.044, s, True, 0.006)]
        b.sw(q, "gloss", (s, 1, 0))
        b.sw([upper(-1.50, SILL - 0.008, s, inset=0.006), upper(Z_FD - 0.03, SILL - 0.008, s, inset=0.006), upper(Z_FD - 0.03, 0.044, s, True, 0.006), upper(-1.50, 0.044, s, True, 0.006)], "glass", (s, 1, 0))
        b.sw([upper(Z_FD - 0.03, SILL - 0.008, s, inset=0.006), upper(Z_FD + 0.005, SILL - 0.008, s, inset=0.008), upper(Z_FD + 0.005, 0.044, s, True, 0.008), upper(Z_FD - 0.03, 0.044, s, True, 0.006)], "gloss", (s, 1, 0))
        # Rear quarter and sail
        O = arch(AX_R, 1.0)
        foot = lerp(V(*O[0]), V(*O[1]), (ROCKER - 0.40) / (O[1][1] - 0.40))
        low = [(Z_RD, None), (Z_RD, ROCKER), (foot[0], ROCKER), O[1], O[2], O[3], O[4], (2.711, 0.775), (2.759, 0.980), (ZC_R + 0.004, None)]
        b.panel([crease(z, s) if y is None else side(z, y, s) for z, y in low], f, seams=[True] * 9 + [False])
        gz2, gz3 = 1.02, 1.36
        up = [crease(Z_RD, s), crease(ZC_R + 0.004, s), upper(ZC_R + 0.002, rail_w(ZC_R), s, True), upper(gz2, rail_w(gz2), s, True), upper(gz3, SILL, s), upper(Z_RD, SILL, s)]
        b.panel(up, (s, 1, 0), seams=[False, True, True, True, True, True])
        q = [upper(Z_RD, SILL - 0.008, s, inset=0.006), upper(gz3 + 0.03, SILL - 0.008, s, inset=0.006), upper(gz2 + 0.015, 0.042, s, True, 0.006), upper(Z_RD, 0.042, s, True, 0.006)]
        b.sw(q, "gloss", (s, 1, 0))

        # Cantrail: one folded bar from the nose over the apex to the tail
        for z0, z1 in ((-2.655, gz1), (gz1, ZA), (ZA, ZC_R)):
            tip = 0.006
            k0, k1 = (1 - tip / top(1, z0)[0]), (1 - tip / top(1, z1)[0])
            A, B = [top(s * CAN, z) for z in (z0, z1)], [top(s * k0, z0), top(s * k1, z1)]
            if z0 < ZC_F:                                                       # the front end follows the lip over the lightbar
                A[0], B[0] = top(s * CAN, nose_z(CAN) + 0.003), top(s * k0, nose_z(k0) + 0.003)
            C, D = [upper(z, tip, s, True) for z in (z0, z1)], [upper(z, rail_w(z), s, True) for z in (z0, z1)]
            b.sw([*A, *B[::-1]], "steel", (0, 1, 0))
            b.sw([*B, *C[::-1]], "steel", (s, 2, 0))
            b.sw([*C, *D[::-1]], "steel", (s, 1, 0))
            b.sw([A[0], A[1], A[1] - V(0, 0.022, 0), A[0] - V(0, 0.022, 0)], "satin", (-s, 0, 0))
            b.sw([D[0], D[1], upper(z1, rail_w(z1), s, True, 0.022), upper(z0, rail_w(z0), s, True, 0.022)], "satin", (0, -1, 0))
        # B-pillar, door jambs behind every shut line, black sill
        b.sw([upper(Z_BP - 0.045, 0, s, inset=0.010), upper(Z_BP + 0.045, 0, s, inset=0.010), upper(Z_BP + 0.045, 0.03, s, True, 0.010), upper(Z_BP - 0.045, 0.03, s, True, 0.010)], "gloss", (s, 1, 0))
        b.sw([upper(Z_BP - 0.007, 0.13, s, inset=0.002), upper(Z_BP + 0.007, 0.13, s, inset=0.002), upper(Z_BP + 0.007, 0.25, s, inset=0.002), upper(Z_BP - 0.007, 0.25, s, inset=0.002)], "ambient", (s, 1, 0))
        for z in (Z_FD, Z_BP, Z_RD):
            b.sw([side(z - 0.05, 0.47, s, -0.019), side(z + 0.05, 0.47, s, -0.019), crease(z + 0.05, s) - V(s * 0.019, 0, 0), crease(z - 0.05, s) - V(s * 0.019, 0, 0)], "liner", f)
            b.sw([crease(z - 0.05, s) - V(s * 0.019, 0, 0), crease(z + 0.05, s) - V(s * 0.019, 0, 0), upper(z + 0.05, 0.06, s, inset=0.019), upper(z - 0.05, 0.06, s, inset=0.019)], "liner", (s, 1, 0))
        b.sw([upper(0.842, 0.05, s, inset=0.016), upper(0.93, 0.05, s, inset=0.016), upper(0.93, 0.03, s, True, 0.016), upper(0.842, 0.03, s, True, 0.016)], "liner", (s, 1, 0))
        z0, z1 = AX_F + 0.63, AX_R - 0.63
        rows = [[V(s * (side(z, ROCKER)[0] + dx), y, z) for z in (z0, z1)] for dx, y in ((-0.030, 0.512), (0.010, 0.496), (0.028, 0.455), (0.004, 0.375), (-0.10, 0.345))]
        strip(b, rows[:2], "plastic", (0, 1, 0))
        strip(b, rows[1:4], "plastic", f)
        strip(b, rows[3:], "plastic", (0, -1, 0))
        # Inside of the roof rails
        for z0, z1 in ((-1.58, ZA), (ZA, 0.85)):
            P = [[top(s * 0.985, z, -0.012), top(s * 0.90, z, -0.030), top(s * 0.86, z, -0.012)] for z in (z0, z1)]
            strip(b, [list(r) for r in zip(*P)], "headliner", (-s, -1, 0))
            E = [[top(s * 0.985, z, -0.012), upper(z, 0.062, s, True, 0.030), upper(z, rail_w(z) + 0.001, s, True, 0.008)] for z in (z0, z1)]
            strip(b, [list(r) for r in zip(*E)], "headliner", (-s, -0.5, 0))
        # Seam backing along the rail, trim of the B-pillar, kick panel, and the corner beside the rear bulkhead
        for z0, z1 in ((-2.60, gz1), (gz2, 2.74)):
            b.sw([upper(z0, rail_w(z0) - 0.006, s, True, 0.016), upper(z1, rail_w(z1) - 0.02, s, True, 0.016), upper(z1, rail_w(z1) + 0.03, s, True, 0.016), upper(z0, rail_w(z0) + 0.008, s, True, 0.016)], "liner", (s, 1, 0))
        zp = (Z_BP - 0.055, Z_BP + 0.055)
        P = [[V(s * 0.865, FLOOR, z), V(s * 0.875, 1.120, z), upper(z, 0.055, s, True, 0.030)] for z in zp]
        strip(b, [list(r) for r in zip(*P)], "midgrey", (-s, 0, 0))
        for A, d in zip(P, (-1, 1)):
            b.sw([*A, upper(A[0][2], 0.055, s, True, 0.012), upper(A[0][2], 0.02, s, inset=0.012), side(A[0][2], FLOOR, s, -0.02)], "char", (0, 0, d))
        b.sw([(s * 0.86, FLOOR, -1.46), (s * 0.86, FLOOR, Z_FD + 0.04), (s * 0.87, 1.10, Z_FD + 0.04), (s * 0.87, 1.10, -1.46)], "midgrey", (-s, 0, 0))
        b.sw([(s * 0.86, FLOOR, Z_FD + 0.04), (s * 0.905, FLOOR, Z_FD + 0.04), (s * 0.945, 1.09, Z_FD + 0.04), (s * 0.87, 1.09, Z_FD + 0.04)], "char", (0, 0, 1))
        b.sw([(s * 0.68, FLOOR, 0.842), (s * 0.910, FLOOR, 0.842), (s * 0.948, 1.06, 0.842), upper(0.842, 0.010, s, inset=0.011), upper(0.842, 0.045, s, True, 0.009), (s * 0.68, 1.55, 0.842)], "char", (0, 0, -1))


def emit_roof(b):
    """Glass roof behind the apex, with a black border printed on its edges."""
    for u0, u1 in zip(HOOD_U, HOOD_U[1:]):
        b.sw([top(u0, ZA - 0.055), top(u1, ZA - 0.055), top(u1, ZA), top(u0, ZA)], "gloss", (0, 1, 0))
        b.sw([top(u0, ZA), top(u1, ZA), top(u1, ZA + 0.055), top(u0, ZA + 0.055)], "gloss", (0, 1, 0))
        b.sw([top(u0, ZA - 0.07, -0.014), top(u1, ZA - 0.07, -0.014), top(u1, ZA + 0.07, -0.014), top(u0, ZA + 0.07, -0.014)], "headliner", (0, -1, 0))
        a, c = max(u0, -0.87), min(u1, 0.87)
        b.sw([top(a, ZA + 0.055), top(c, ZA + 0.055), top(c, 0.78), top(a, 0.78)], "glass", (0, 1, 0))
        b.sw([top(u0, 0.78), top(u1, 0.78), top(u1, 0.84), top(u0, 0.84)], "gloss", (0, 1, 0))
        b.sw([top(u0, 0.843, -0.004), top(u1, 0.843, -0.004), top(u1, Z_BED, -0.004), top(u0, Z_BED, -0.004)], "satin", (0, 1, 0))   # tonneau garage
        b.sw([top(u0, 0.78, -0.012), top(u1, 0.78, -0.012), top(u1, 0.86, -0.012), top(u0, 0.86, -0.012)], "headliner", (0, -1, 0))
    for s in (-1, 1):
        b.sw([top(s * 0.87, ZA + 0.055), top(s * CAN, ZA + 0.055), top(s * CAN, 0.78), top(s * 0.87, 0.78)], "gloss", (0, 1, 0))


def rail_in(z, s=1, out=0.0):
    """Inner edge of the cap on the sails."""
    u = 1 - 0.088 / top(1, z)[0]
    return top(s * u, z, out)


def emit_bed(b):
    z0, z1, lip = Z_BED, 2.742, 1.140
    b.sw([(-BED_X, BED_Y, z0), (BED_X, BED_Y, z0), (BED_X, BED_Y, z1), (-BED_X, BED_Y, z1)], "bedliner", (0, 1, 0))
    for x in np.linspace(-0.56, 0.56, 9):                                       # moulded ribs of the composite floor
        b.loft([[(x - 0.032, BED_Y, z), (x - 0.022, BED_Y + 0.016, z + e), (x + 0.022, BED_Y + 0.016, z + e), (x + 0.032, BED_Y, z)] for z, e in ((z0 + 0.04, 0.02), (z1 - 0.05, -0.02))], "plastic", closed=False)
    # Bulkhead with the rear window above the seat backs, closed on both sides
    hz, hy = z0 - 0.004, top(0.5, z0)[1]
    for zz, f, key in ((z0, 1, "bedliner"), (z0 - 0.055, -1, "char")):
        b.sw([(-0.69, 0.50, zz), (0.69, 0.50, zz), (0.69, 1.20, zz), (-0.69, 1.20, zz)], key, (0, 0, f))
        b.sw([(-0.55, hy - 0.09, zz), (0.55, hy - 0.09, zz), (0.55, hy - 0.006, zz), (-0.55, hy - 0.006, zz)], key, (0, 0, f))
        for s in (-1, 1):
            b.sw([(s * 0.55, 1.20, zz), (s * 0.78, 1.20, zz), (s * 0.69, hy - 0.030, zz), (s * 0.55, hy - 0.006, zz)], key, (0, 0, f))
    b.sw([(-0.55, 1.20, hz - 0.02), (0.55, 1.20, hz - 0.02), (0.55, hy - 0.09, hz - 0.02), (-0.55, hy - 0.09, hz - 0.02)], "glass", (0, 0, 1))
    for s in (-1, 1):
        x = s * BED_X
        b.sw([(x, BED_Y, z0), (x, BED_Y, z1), (x, lip, z1), (x, lip, z0)], "plastic", (-s, 0, 0))
        b.sw([(x, lip, z0), (x, lip, z1), rail_in(z1, s, -0.03), rail_in(z0, s, -0.03)], "plastic", (-s, 0.4, 0))    # flying buttress, inner face
        b.sw([rail_in(z0, s, -0.03), rail_in(z1, s, -0.03), rail_in(z1, s), rail_in(z0, s)], "satin", (-s, 0, 0))
        b.sw([top(s * CAN, z0, -0.001), top(s * CAN, ZC_R, -0.001), rail_in(ZC_R, s, -0.001), rail_in(z0, s, -0.001)], "satin", (0, 1, 0))    # tonneau track cap
        for z in np.linspace(z0 + 0.20, z1 - 0.20, 6):                          # pressed ribs of the wall
            b.box((x - s * 0.007, 0.985, z), (0.014, 0.150, 0.050), "plastic", skip="+x-y" if s > 0 else "-x-y")
        b.box((x - s * 0.010, 1.100, (z0 + z1) / 2), (0.020, 0.030, z1 - z0 - 0.10), "alu", skip="+x" if s > 0 else "-x")    # L-track
        for z in (1.25, 1.90, 2.55):                                            # sliding cleats
            b.box((x - s * 0.030, 1.100, z), (0.028, 0.044, 0.060), "satin", 0.008)
        b.box((x - s * 0.006, 1.126, 1.85), (0.006, 0.006, 1.50), "led", skip="+x" if s > 0 else "-x", mat=HEAD)
    b.box((BED_X - 0.012, 0.985, 2.60), (0.014, 0.075, 0.115), "satin", 0.005)    # 120/240 V outlets


def bar(b, us, rear, y0, y1, key, mat, proud, back):
    """LED lightbar following the fascia between the stations us."""
    f = 1 if rear else -1
    c = 0.005
    prof = [(y0, -back), (y0, proud - c), (y0 + c, proud), (y1 - c, proud), (y1, proud - c), (y1, -back)]
    rows = [[fascia(u, y, f * dz, rear) for u in us] for y, dz in prof]
    for k, (A, B) in enumerate(zip(rows, rows[1:])):
        n = ((0, -1, 0), (0, -1, f), (0, 0, f), (0, 1, f), (0, 1, 0))[k]
        v = (0.05, 0.10, 0.20, 0.80, 0.90, 0.95)
        for i in range(len(us) - 1):
            a, e = (us[i] + 1) / 2, (us[i + 1] + 1) / 2
            b.decal([A[i], A[i + 1], B[i + 1], B[i]], key, n, mat, (a, v[k], e, v[k + 1]))
    for i, sg in ((0, -1), (-1, 1)):
        b.sw([r[i] for r in rows], "red" if rear else "led", (sg, 0, 0), mat)


def emit_front(b):
    """Steel lip, full-width lightbar in its black channel, steel fascia under it, and what the bumper hides."""
    us = FULL_U

    def row(y, dz):
        return [fascia(u, y, dz) for u in us]
    lip_y = [top(u, nose_z(u))[1] for u in us]
    edge = [fascia(u, y - 0.001, 0.004) for u, y in zip(us, lip_y)]
    strip(b, [edge, row(1.067, -0.006)], "steel", (0, 0.5, -1))
    strip(b, [row(1.067, -0.006), row(1.066, 0.016)], "gloss", (0, -1, 0))
    strip(b, [row(1.066, 0.016), row(1.022, 0.016)], "gloss", (0, 0, -1))
    strip(b, [row(1.022, 0.016), row(1.021, -0.004)], "gloss", (0, 1, 0))
    bar(b, us, False, 1.030, 1.060, "headbar", HEAD, 0.020, 0.010)
    strip(b, [row(1.021, -0.004), row(1.015, -0.008), row(0.800, 0.066)], "steel", (0, 0.1, -1))
    strip(b, [row(0.800, 0.066), row(0.792, 0.072)], "steel", (0, -1, -1))
    strip(b, [row(0.792, 0.072), row(0.790, 0.150)], "liner", (0, -1, 0))
    strip(b, [row(0.792, 0.150), row(0.640, 0.150)], "liner", (0, 0, -1))
    b.box((0, 0.990, nose_z(0) + 0.008), (0.040, 0.016, 0.012), "gloss")          # front camera
    b.box((0, 0.56, -2.56), (1.50, 0.16, 0.10), "iron")                          # crash beam and radiator behind the bumper
    b.box((0, 0.64, -2.44), (1.10, 0.34, 0.05), "fins", skip="+z")


def emit_tail(b):
    def corner(s):
        us = [s * 0.752, s * 1.0]

        def row(y, dz):
            return [fascia(u, y, dz, True) for u in us]
        edge = [V(*(fascia(u, top(u, tail_z(u))[1] - 0.001, 0, True))) for u in us]
        strip(b, [edge, row(1.244, 0.004)], "steel", (0, 0.2, 1))
        strip(b, [row(1.244, 0.004), row(1.243, -0.018), row(1.192, -0.018), row(1.191, 0.002)], "gloss", (0, 0, 1))
        bar(b, sorted(us), True, 1.198, 1.238, "tailbar", TAIL, 0.012, 0.012)
        strip(b, [row(1.191, 0.002), row(0.980, -0.012), row(0.775, -0.058)], "steel", (0, 0, 1))
        col = [edge[0]] + [row(y, d)[0] for y, d in ((1.244, 0.004), (1.191, 0.002), (0.980, -0.012), (0.775, -0.058))]
        for p, q in zip(col, col[1:]):                                           # jamb beside the tailgate
            b.sw([p, q, q - V(0, 0, 0.10), p - V(0, 0, 0.10)], "satin", (-s, 0, 0))
    for s in (-1, 1):
        corner(s)
    b.box((0, 0.70, 2.66), (1.62, 0.18, 0.10), "iron", skip="-z")
    b.sw([(-0.72, BED_Y, 2.742), (0.72, BED_Y, 2.742), (0.72, 0.76, 2.742), (-0.72, 0.76, 2.742)], "liner", (0, 0, 1))


def emit_under(b):
    """Structural battery, skid plates, subframes, arms and brakes."""
    b.box((0, 0.400, -0.10), (1.66, 0.110, 2.30), "satin", 0.02)
    for s in (-1, 1):
        b.sw([(s * 0.83, 0.455, -1.28), (s * 0.93, 0.455, -1.28), (s * 0.93, 0.455, 1.06), (s * 0.83, 0.455, 1.06)], "liner", (0, -1, 0))
        for az, d in ((AX_F, -1), (AX_R, 1)):
            b.tube([(s * 0.34, 0.40, az - 0.16), (s * 0.74, 0.40, az)], 0.026, "iron", 5)
            b.tube([(s * 0.34, 0.40, az + 0.16), (s * 0.74, 0.40, az)], 0.026, "iron", 5)
            b.tube([(s * 0.30, 0.47, az), (s * 0.76, 0.445, az)], 0.030, "satin", 6)
            # Caliper: straddles the rotor inside the rim, does not turn with the wheel
            r = rot("x", -24 if d < 0 else 204)
            c = V(s * (TRACK2 + 0.034), WHEEL_R, az) + r @ V(0, 0, 0.166)
            b.box(c, (0.078, 0.190, 0.070), "caliper", 0.012, r)
            b.box(c + V(s * 0.040, 0, 0), (0.010, 0.120, 0.034), "satin", r=r, skip="-x" if s > 0 else "+x")
    for z0, z1, y0, y1 in ((-2.60, -1.26, 0.400, 0.360), (1.06, 2.62, 0.360, 0.440)):
        b.sw([(-0.60, y0, z0), (0.60, y0, z0), (0.60, y1, z1), (-0.60, y1, z1)], "satin", (0, -1, 0))
    for az in (AX_F, AX_R):                                                     # drive units
        b.box((0, 0.54, az), (0.56, 0.24, 0.42), "alu", 0.04)


# =============================================================================
# BUMPERS
# =============================================================================

def wing(rows_def, u_list, rear):
    """Bumper cross-sections along the fascia, ended by a return that tucks under the flare."""
    out = []
    for y, dz in rows_def:
        r = [fascia(u, y, dz, rear) for u in u_list]
        for i, s in ((0, -1), (-1, 1)):
            z = AX_R + 0.60 if rear else AX_F - 0.575
            e = side(z, y, s, 0.006)
            if abs(y - 0.35) < 0.08 and abs(dz) > 0.14:
                e = V(s * 0.70, y, z)
            r = [e] + r if i == 0 else r + [e]
        out.append(r)
    return out


def emit_bumper_front(b):
    rows = wing([(0.705, 0.150), (0.705, 0.030), (0.690, 0.010), (0.535, 0.006), (0.400, 0.075), (0.365, 0.170)], FULL_U, False)
    strip(b, rows[:2], "plastic", (0, 1, 0))
    n = len(rows[0])
    for A, B in zip(rows[1:-1], rows[2:-1]):
        for i in range(n - 1):
            f = V(-1 if i == 0 else 1 if i == n - 2 else 0, 0.1, -0.3 if i in (0, n - 2) else -1)
            b.sw([A[i], A[i + 1], B[i + 1], B[i]], "plastic", f)
    strip(b, rows[-2:], "satin", (0, -1, 0))
    # Headlights: two square projectors a side, deep in the slot between fascia and bumper
    for s in (-1, 1):
        for u0, u1 in ((0.52, 0.640), (0.655, 0.775)):
            p = [fascia(s * u, y, 0.074) for u, y in ((u0, 0.712), (u1, 0.712), (u1, 0.784), (u0, 0.784))]
            q = [v + V(0, 0, 0.065) for v in p]
            c = np.mean(p, 0)
            for i in range(4):
                e = [p[i], p[(i + 1) % 4], q[(i + 1) % 4], q[i]]
                b.sw(e, "gloss", np.mean(e, 0) - c)
            b.sw(p, "gloss", (0, 0, -1))
            r = [lerp(v, c, 0.14) - V(0, 0, 0.003) for v in p]
            b.decal(r if s < 0 else [r[1], r[0], r[3], r[2]], "lens", (0, 0, -1), HEAD)
        b.box(fascia(s * 0.865, 0.748, 0.105), (0.100, 0.014, 0.030), "amber", r=rot("y", -s * 32))
        # Forged tow hook in its pocket
        x = s * 0.52
        z = nose_z(0.55)
        b.sw([(x - 0.062, 0.435, z + 0.055), (x + 0.062, 0.435, z + 0.055), (x + 0.062, 0.512, z + 0.014), (x - 0.062, 0.512, z + 0.014)], "liner", (0, 0, -1))
        b.tube([(x - 0.036, 0.475, z + 0.10), (x - 0.036, 0.472, z + 0.008), (x - 0.016, 0.470, z - 0.016), (x + 0.016, 0.470, z - 0.016), (x + 0.036, 0.472, z + 0.008), (x + 0.036, 0.475, z + 0.10)], 0.012, "alu", 6)
    z = Z_NOSE
    for x in (-0.19, 0.19):                                                     # lower intake
        b.sw([(x - 0.15, 0.420, z + 0.060), (x + 0.15, 0.420, z + 0.060), (x + 0.15, 0.515, z + 0.011), (x - 0.15, 0.515, z + 0.011)], "mesh", (0, 0, -1))
    plate(b, V(0, 0.612, z + 0.006), False)
    # Aluminium skid plate
    b.loft([[(-w, y, zz), (w, y, zz), (w, y - 0.012, zz), (-w, y - 0.012, zz)] for w, y, zz in ((0.44, 0.385, z + 0.120), (0.40, 0.350, z + 0.30), (0.40, 0.350, z + 0.52))], "alu")


def plate(b, c, rear):
    f = 1 if rear else -1
    b.box(c + V(0, 0, f * 0.003), (0.325, 0.172, 0.012), "satin", skip="-z" if rear else "+z")
    z = c[2] + f * 0.0105
    b.decal([(-f * 0.1525, c[1] - 0.076, z), (f * 0.1525, c[1] - 0.076, z), (f * 0.1525, c[1] + 0.076, z), (-f * 0.1525, c[1] + 0.076, z)], "plate", (0, 0, f))


def emit_bumper_rear(b):
    rows = wing([(0.762, -0.085), (0.762, 0.004), (0.746, 0.020), (0.600, 0.020), (0.470, -0.060), (0.440, -0.20)], FULL_U, True)
    strip(b, rows[:2], "plastic", (0, 1, 0))
    n = len(rows[0])
    for A, B in zip(rows[1:-1], rows[2:-1]):
        for i in range(n - 1):
            b.sw([A[i], A[i + 1], B[i + 1], B[i]], "plastic", V(-1 if i == 0 else 1 if i == n - 2 else 0, 0.1, 0.3 if i in (0, n - 2) else 1))
    strip(b, rows[-2:], "satin", (0, -1, 0))
    for x in (-0.50, 0.0, 0.50):                                                # grip pads on the step
        for dz in (-0.060, -0.038, -0.016):
            b.box((x, 0.765, Z_TAIL + dz), (0.42, 0.008, 0.010), "rubber", skip="-y")
    plate(b, V(0, 0.672, Z_TAIL + 0.012), True)
    for s in (-1, 1):
        q = [fascia(s * u, y, 0.0225, True) for u, y in ((0.60, 0.676), (0.72, 0.676), (0.72, 0.700), (0.60, 0.700))]
        b.sw(q, "led", (0, 0, 1), HEAD)                                          # reversing lamp
        q = [fascia(s * u, y, 0.0225, True) for u, y in ((0.79, 0.668), (0.96, 0.668), (0.96, 0.700), (0.79, 0.700))]
        b.sw(q, "red", (s * 0.3, 0, 1), TAIL)
        b.tube([(s * 0.15, 0.50, 2.70), (s * 0.15, 0.475, 2.795), (s * 0.20, 0.475, 2.795), (s * 0.20, 0.50, 2.70)], 0.010, "iron", 5)   # chain loops
    o, i, z = 0.040, 0.029, 2.832                                               # 2 in receiver, really hollow
    for s in (-1, 1):
        b.box((s * (o + i) / 2, 0.470, z - 0.09), (o - i, 2 * o, 0.18), "iron", skip="-z")
        b.box((0, 0.470 + s * (o + i) / 2, z - 0.09), (2 * i, o - i, 0.18), "iron", skip="-z-x+x")
    b.sw([(-i, 0.470 - i, z - 0.10), (i, 0.470 - i, z - 0.10), (i, 0.470 + i, z - 0.10), (-i, 0.470 + i, z - 0.10)], "liner", (0, 0, 1))
    b.box((0.115, 0.545, Z_TAIL + 0.002), (0.070, 0.060, 0.030), "gloss", 0.006, rot("x", 18))    # 7-pin socket


# =============================================================================
# HOOD, FRUNK, WINDSHIELD, TAILGATE
# =============================================================================

def cowl_z(u):
    return Z_COWL + 0.10 * g(u)


def emit_hood(b):
    for i, (u0, u1) in enumerate(zip(HOOD_U, HOOD_U[1:])):
        b.panel([top(u0, nose_z(u0) + 0.004), top(u1, nose_z(u1) + 0.004), top(u1, cowl_z(u1)), top(u0, cowl_z(u0))], (0, 1, 0), seams=[True, i == 4, True, i == 0])
        b.sw([top(u0, nose_z(u0) + 0.03, -0.021), top(u1, nose_z(u1) + 0.03, -0.021), top(u1, cowl_z(u1) - 0.02, -0.021), top(u0, cowl_z(u0) - 0.02, -0.021)], "satin", (0, -1, 0))
    for x0, x1 in ((-0.55, -0.20), (0.55, 0.20), (-0.20, 0.20)):                # inner frame
        a, c = V(x0, top(0, -2.60)[1] - 0.034, -2.60), V(x1, top(0, -1.75)[1] - 0.034, -1.75)
        d = unit(np.cross(c - a, V(0, 1, 0))) * 0.035
        b.loft([[p - d + V(0, 0.012, 0), p + d + V(0, 0.012, 0), p + d * 0.6 - V(0, 0.012, 0), p - d * 0.6 - V(0, 0.012, 0)] for p in (a, c)], "satin")
    b.tube([top(u, nose_z(u) + 0.05, -0.030) for u in (-0.8, -0.45, 0.45, 0.8)], 0.010, "rubber", 5)


def emit_frunk(b):
    """Lined front trunk at the nose; inverter, high-voltage cables and fluids between it and the firewall."""
    def rim(z, x):
        return top(x / top(1, z)[0], z)[1] - 0.045
    z0, z1, zf = -2.56, -2.06, -1.66
    X, x = 0.58, 0.55
    top_ = [V(-X, rim(z0, X), z0), V(X, rim(z0, X), z0), V(X, rim(z1, X), z1), V(-X, rim(z1, X), z1)]
    bot = [V(-x, 0.68, z0 + 0.06), V(x, 0.68, z0 + 0.06), V(x, 0.68, z1 - 0.04), V(-x, 0.68, z1 - 0.04)]
    b.sw(bot, "carpet", (0, 1, 0))
    for i in range(4):
        q = [top_[i], top_[(i + 1) % 4], bot[(i + 1) % 4], bot[i]]
        b.sw(q, "plastic", bot[0] + bot[2] - q[0] - q[1])
    for s in (-1, 1):                                                           # trim around the opening
        b.sw([top_[0 if s < 0 else 1], top_[3 if s < 0 else 2], V(s * 0.84, rim(z1, 0.84), z1), V(s * 0.84, rim(z0, 0.84), z0)], "satin", (0, 1, 0))
        b.sw([V(s * 0.58, 0.55, z1), V(s * 0.58, 0.55, zf), V(s * 0.58, rim(zf, 0.58), zf), V(s * 0.58, rim(z1, 0.58), z1)], "liner", (-s, 0, 0))
        b.sw([V(s * 0.58, rim(zf, 0.58), zf), V(s * 0.84, rim(zf, 0.84), zf), V(s * 0.84, rim(z1, 0.84), z1), V(s * 0.58, rim(z1, 0.58), z1)], "satin", (0, 1, 0))
        b.box((s * 0.34, 0.682, (z0 + z1) / 2), (0.030, 0.010, 0.30), "alu", skip="-y")
    b.sw([(-0.60, 0.55, zf), (0.60, 0.55, zf), (0.60, rim(zf, 0.6), zf), (-0.60, rim(zf, 0.6), zf)], "liner", (0, 0, -1))
    b.sw([(-0.60, 0.55, z1), (0.60, 0.55, z1), (0.60, 0.55, zf), (-0.60, 0.55, zf)], "liner", (0, 1, 0))
    b.sw([(-0.60, 0.55, z1), (0.60, 0.55, z1), (0.60, rim(z1, 0.6), z1), (-0.60, rim(z1, 0.6), z1)], "satin", (0, 0, 1))
    b.sw([(-0.11, 0.76, z1 - 0.030), (0.11, 0.76, z1 - 0.030), (0.11, 0.90, z1 - 0.018), (-0.11, 0.90, z1 - 0.018)], "midgrey", (0, 0.2, -1))
    c = -1.86
    b.box((0.02, 0.86, c), (0.52, 0.24, 0.28), "alu", 0.022)                     # power conversion system
    for z in (-0.09, -0.03, 0.03, 0.09):
        b.box((0.02, 0.986, c + z), (0.44, 0.014, 0.018), "alu", skip="-y")
    b.decal([(-0.10, 0.84, c - 0.1415), (-0.27 + 0.02, 0.84, c - 0.1415), (-0.25, 0.94, c - 0.1415), (-0.10, 0.94, c - 0.1415)], "hv", (0, 0, -1))
    b.box((-0.44, 0.84, c), (0.20, 0.20, 0.26), "satin", 0.012)                  # 48 V battery
    b.box((0.45, 0.86, c + 0.04), (0.18, 0.22, 0.18), "ltgrey", 0.02)            # coolant reservoir
    b.lathe([(0.0, 0.034), (0.030, 0.034), (0.030, 0.0)], 8, "blue", (0, 1, 0), (0.45, 0.968, c + 0.04))
    for k, x in enumerate((-0.14, -0.06, 0.10)):                                # orange high-voltage cables
        b.tube([(x, 0.90, c + 0.13), (x, 0.97, c + 0.165), (x - 0.10 - 0.05 * k, 0.90, c + 0.180), (x - 0.16 - 0.05 * k, 0.60, c + 0.175)], 0.015, "orange", 6)
        b.box((x, 0.90, c + 0.145), (0.046, 0.050, 0.024), "orange")
    b.tube([(0.26, 0.96, c - 0.09), (0.36, 1.00, c - 0.05), (0.45, 0.95, c - 0.02)], 0.013, "rubber", 6)


def emit_windshield(b):
    z1 = ZA - 0.055
    for u0, u1 in zip(HOOD_U, HOOD_U[1:]):
        a, c = max(u0, -0.885), min(u1, 0.885)
        p, q = cowl_z(u0) + 0.006, cowl_z(u1) + 0.006
        b.sw([top(u0, p), top(u1, q), top(u1, q + 0.07), top(u0, p + 0.07)], "gloss", (0, 1, -0.3))
        b.sw([top(a, cowl_z(a) + 0.076), top(c, cowl_z(c) + 0.076), top(c, z1), top(a, z1)], "glass", (0, 1, -0.3))
    for s in (-1, 1):
        b.sw([top(s * 0.885, cowl_z(0.885) + 0.076), top(s * CAN, cowl_z(CAN) + 0.076), top(s * CAN, z1), top(s * 0.885, z1)], "gloss", (0, 1, -0.3))
    b.box(top(0, -0.345, -0.022), (0.20, 0.022, 0.10), "gloss", r=rot("x", 15.3))      # camera housing
    # The single wiper: parked upright along the driver's pillar
    n = unit(V(0, 1, -0.2729))
    u = -0.815

    def at(z, du=0.0, h=0.0):
        return top(u, z) + V(du, 0, 0) + n * h
    rings = []
    for z, w, h in ((-1.56, 0.032, 0.036), (-1.46, 0.030, 0.046), (-0.98, 0.022, 0.040), (-0.42, 0.012, 0.022)):
        rings.append([at(z, -w, 0.014), at(z, -w * 0.5, h), at(z, w * 0.5, h), at(z, w, 0.014)])
    b.loft(rings, "plastic")
    b.loft([[at(z, 0.030 - 0.010, 0.003), at(z, 0.030 - 0.012, 0.018), at(z, 0.030 + 0.012, 0.018), at(z, 0.030 + 0.010, 0.003)] for z in (-1.50, -0.34)], "rubber")
    b.lathe([(0.0, 0.050), (0.040, 0.046), (0.052, 0.030), (0.052, 0.0)], 10, "plastic", n, at(-1.575, 0.005))


def emit_tailgate(b):
    U = 0.746
    us = [-U, -0.45, 0.45, U]

    def row(y, dz, clip=U):
        return [fascia(min(max(u, -clip), clip), y, dz, True) for u in us]
    edge = [fascia(u, top(u, tail_z(u))[1] - 0.003, -0.002, True) for u in us]
    strip(b, [edge, row(1.244, 0.004)], "steel", (0, 0.2, 1))
    strip(b, [row(1.244, 0.004), row(1.243, -0.018), row(1.192, -0.018), row(1.191, 0.002)], "gloss", (0, 0, 1))
    bar(b, us, True, 1.198, 1.238, "tailbar", TAIL, 0.012, 0.012)
    lev = [(1.191, 0.002), (0.980, -0.012), (0.785, -0.056)]
    for (y0, d0), (y1, d1) in zip(lev, lev[1:]):
        A, B = row(y0, d0), row(y1, d1)
        for i in range(3):
            b.panel([A[i], A[i + 1], B[i + 1], B[i]], (0, 0, 1), seams=[False, i == 2, y1 < 0.9, i == 0])
    # Cap, inner face, sides
    zi, x = 2.744, 0.688
    yt = edge[1][1]
    top_in = [V(-x, yt - 0.006, zi), V(-0.42, yt - 0.006, zi), V(0.42, yt - 0.006, zi), V(x, yt - 0.006, zi)]
    strip(b, [edge, top_in], "plastic", (0, 1, 0))
    b.sw([(-x, 0.80, zi), (x, 0.80, zi), (x, yt - 0.006, zi), (-x, yt - 0.006, zi)], "bedliner", (0, 0, -1))
    for xx in np.linspace(-0.52, 0.52, 7):
        b.box((xx, 1.02, zi - 0.006), (0.080, 0.30, 0.012), "plastic", skip="+z")
    for i, s in ((0, -1), (3, 1)):
        col = [edge[i], row(1.191, 0.002)[i], row(0.980, -0.012)[i], row(0.785, -0.056)[i]]
        b.sw([*col, V(s * x, 0.80, zi), V(s * x, yt - 0.006, zi)], "satin", (s, 0, 0))
    b.box(fascia(0, 1.178, 0.002, True), (0.060, 0.016, 0.010), "gloss", skip="-z")     # camera and release button
    # Tonneau: interlocking slats, stopped part-way so that the vault stays open behind them
    z0, pitch, count = Z_BED + 0.004, 0.0560, 14
    for k in range(count):
        a = z0 + k * pitch
        prof = [(a, -0.036), (a + 0.006, -0.020), (a + pitch - 0.014, -0.020), (a + pitch - 0.008, -0.036), (a + pitch, -0.036)]
        for (za, ha), (zb, hb) in zip(prof, prof[1:]):
            q = [rail_in(za, -1, ha), rail_in(za, 1, ha), rail_in(zb, 1, hb), rail_in(zb, -1, hb)]
            b.sw(q, "satin", (0, 1, (-1 if hb > ha else 1 if hb < ha else 0) * 1.5))
    e = z0 + count * pitch
    b.sw([rail_in(z0, -1, -0.046), rail_in(z0, 1, -0.046), rail_in(e, 1, -0.046), rail_in(e, -1, -0.046)], "satin", (0, -1, 0))
    c = (rail_in(e, 1, -0.033) + rail_in(e, -1, -0.033)) / 2
    b.box(c + V(0, 0, 0.014), (2 * rail_in(e)[0] - 0.01, 0.034, 0.034), "plastic", 0.008, rot("x", 9.3))       # leading edge with its pull
    b.box(c + V(0, 0.018, 0.014), (0.22, 0.008, 0.016), "alu", r=rot("x", 9.3), skip="-y")


# =============================================================================
# DOORS
# =============================================================================

def emit_door(s, rear):
    z0, z1 = (Z_BP, Z_RD) if rear else (Z_FD, Z_BP)

    def go(b):
        f = (s, 0, 0)
        b.panel([side(z0, ROCKER, s), side(z1, ROCKER, s), crease(z1, s), crease(z0, s)], f, seams=[True, True, False, True])
        b.panel([crease(z0, s), crease(z1, s), upper(z1, SILL, s), upper(z0, SILL, s)], (s, 1, 0), seams=[False, True, True, True])
        # Frameless window, black seal at the belt and a printed border along the free edges
        a, e = z0 + (0.012 if rear else 0.008), z1 - (0.008 if rear else 0.012)

        def pane(z, t, i=0.006):
            return lerp(upper(z, SILL - 0.006, s, inset=i), upper(z, rail_w(z) - 0.005, s, True, i), t)
        m0, m1 = (0.050, 0.030) if rear else (0.030, 0.050)
        b.sw([pane(a + m0, 0.035), pane(e - m1, 0.035), pane(e - m1, 0.95), pane(a + m0, 0.95)], "glass", (s, 1, 0))
        for q in ([pane(a, 0), pane(a + m0, 0), pane(a + m0, 1), pane(a, 1)], [pane(e - m1, 0), pane(e, 0), pane(e, 1), pane(e - m1, 1)],
                  [pane(a + m0, 0), pane(e - m1, 0), pane(e - m1, 0.035), pane(a + m0, 0.035)], [pane(a + m0, 0.95), pane(e - m1, 0.95), pane(e - m1, 1), pane(a + m0, 1)]):
            b.sw(q, "gloss", (s, 1, 0))
        # Inner card: armrest shelf, white insert, ambient line, pull and speaker
        za, zb = z0 + 0.03, z1 - 0.03
        xi = side(0.0, 1.0)[0]
        prof = [(xi - 0.045, 1.138), (xi - 0.105, 1.125), (xi - 0.115, 0.985), (xi - 0.165, 0.930), (xi - 0.165, 0.880), (xi - 0.100, 0.845), (xi - 0.090, 0.535)]
        keys = ["char", "ltgrey", "white", "char", "char", "midgrey"]
        for (x, y), (x2, y2), k in zip(prof, prof[1:], keys):
            b.sw([(s * x, y, za), (s * x, y, zb), (s * x2, y2, zb), (s * x2, y2, za)], k, (-s, 0.9 if k in ("white", "char") and y > 0.9 else -0.2, 0))
        for z, d in ((za, -1), (zb, 1)):
            b.sw([(s * (xi - 0.010), 1.138, z)] + [(s * x, y, z) for x, y in prof] + [(s * (xi - 0.055), 0.535, z)], "char", (0, 0, d))
        b.sw([(s * (xi - 0.010), 1.138, za), (s * (xi - 0.010), 1.138, zb), (s * (xi - 0.045), 1.138, zb), (s * (xi - 0.045), 1.138, za)], "char", (0, 1, 0))
        b.box((s * (xi - 0.1115), 1.085, (za + zb) / 2), (0.004, 0.007, zb - za - 0.06), "ambient", skip="+x" if s > 0 else "-x")
        b.box((s * (xi - 0.172), 0.905, za + 0.34), (0.016, 0.026, 0.20), "satin", 0.005)
        b.sw([(s * (xi - 0.099), 0.62, za + 0.06), (s * (xi - 0.099), 0.62, za + 0.26), (s * (xi - 0.1045), 0.80, za + 0.26), (s * (xi - 0.1045), 0.80, za + 0.06)], "mesh", (-s, 0, 0))
        if rear:
            return
        # Angular mirror on a flat arm. Its tip is the 2.20 m width of the car
        zm = z0 + 0.135
        y = upper(zm, SILL)[1]
        b.loft([[(s * x, yy + h, zz + d) for h, d in ((-t, -w), (t, -w), (t, w), (-t, w))] for x, yy, zz, t, w in ((0.950, y + 0.020, zm, 0.016, 0.050), (1.000, y + 0.060, zm, 0.013, 0.036))], "plastic")

        def sec(x, k, dy):
            c = V(s * x, y + 0.118 + dy, zm)
            return [c + V(0, h * k, d) for h, d in ((-0.072, 0.045), (0.078, 0.045), (0.066, -0.020), (-0.010, -0.078), (-0.062, -0.040))]
        b.loft([sec(0.938, 0.72, -0.006), sec(0.962, 0.96, 0.0), sec(1.068, 1.0, 0.002), sec(MIRROR_W / 2, 0.76, 0.006)], "plastic")
        c = y + 0.120
        b.sw([(s * 0.962, c - 0.056, zm + 0.0465), (s * 1.078, c - 0.056, zm + 0.0465), (s * 1.078, c + 0.060, zm + 0.0465), (s * 0.962, c + 0.060, zm + 0.0465)], "chrome", (0, 0, 1))
        b.box((s * 1.082, c - 0.010, zm - 0.062), (0.022, 0.010, 0.014), "amber")
    return go


# =============================================================================
# INTERIOR
# =============================================================================



def seat(b, x, z, w, back, rear=False):
    """Bolstered seat: white leather, charcoal shell. w: half width."""
    def section(k=1.0, bol=0.048, t=0.105):
        """Closed outline as (across, outwards): shell below, bolsters beside a flat insert."""
        return [(-0.90 * w * k, 0), (-w * k, t * 0.75), (-0.88 * w * k, t + bol), (-0.60 * w * k, t), (0.60 * w * k, t), (0.88 * w * k, t + bol), (w * k, t * 0.75), (0.90 * w * k, 0)]

    def key(i, j):
        return "char" if j in (0, 6, 7, -1) else "white"
    y = FLOOR + 0.23
    rings = []
    for zz, dy, k, bol in ((z - 0.300, -0.045, 0.94, 0.020), (z - 0.245, 0.018, 1.0, 0.045), (z + 0.17, -0.012, 1.0, 0.045)):
        rings.append([(x + a, y + dy + h, zz) for a, h in section(k, 0.030 if rear else bol)])
    b.round = True
    b.loft(rings, key)
    lean = rot("x", 19 if not rear else 16)
    o = V(x, y + 0.055, z + 0.235)
    rings = []
    for t, k, bol, d in ((0.0, 0.92, 0.030, 0.100), (0.20, 1.0, 0.058, 0.118), (back * 0.72, 0.98, 0.055, 0.100), (back, 0.66, 0.018, 0.078)):
        rings.append([o + lean @ V(a, t, -h) for a, h in section(k, bol * (0.6 if rear else 1), d)])
    b.loft(rings, key)
    b.round = False
    for s in (-1, 1):
        b.box(o + lean @ V(s * 0.055, back + 0.020, -0.045), (0.012, 0.060, 0.012), "satin", r=lean, skip="-y+y")
    b.box(o + lean @ V(0, back + 0.110, -0.055), (0.250 if not rear else 0.220, 0.135 if not rear else 0.100, 0.085), "white", 0.030, lean)
    if not rear:
        b.box((x, FLOOR + 0.13, z - 0.03), (w * 1.5, 0.20, 0.40), "char", 0.02)
        for s in (-1, 1):
            b.box((x + s * 0.17, FLOOR + 0.018, z - 0.03), (0.035, 0.036, 0.58), "satin", skip="-y")
        b.box((x + w * 1.05 * (-1 if x < 0 else 1), FLOOR + 0.21, z - 0.03), (0.030, 0.075, 0.34), "satin", 0.008)
        b.box(o + lean @ V(0, 0.16, -0.01), (0.060, 0.040, 0.030), "satin", r=lean)


def emit_interior(b):
    zf = -1.46
    b.sw([(-0.905, FLOOR, zf), (0.905, FLOOR, zf), (0.905, FLOOR, 0.845), (-0.905, FLOOR, 0.845)], "carpet", (0, 1, 0))
    b.sw([(-0.86, FLOOR, zf), (0.86, FLOOR, zf), (0.86, 1.12, zf), (-0.86, 1.12, zf)], "carpet", (0, 0, 1))
    # Dashboard: one wide angular plank in the plane of the glass, white lower band, line of light between them
    prof = [(1.335, -1.60), (1.168, -0.985), (1.140, -0.945), (1.095, -0.940), (1.086, -0.962), (1.074, -0.962), (1.060, -0.930), (0.965, -0.950), (0.850, -1.10), (0.66, -1.18)]
    keys = ["dash", "dash", "dash", "satin", "ambient", "ltgrey", "ltgrey", "char", "char"]
    us = [-1.0, -0.62, 0.62, 1.0]

    def dash(k, u):
        y, z = prof[k]
        sweep = 0.055 * max(0.0, (abs(u) - 0.62) / 0.38)
        x = 0.865 if k else 0.74
        return V(u * x, y - (0.05 * abs(u) if k == 0 else 0), z + (sweep if 0 < k < 8 else 0))
    for k, key in enumerate(keys):
        for u0, u1 in zip(us, us[1:]):
            b.sw([dash(k, u0), dash(k, u1), dash(k + 1, u1), dash(k + 1, u0)], key, (0, 1.0 if k < 2 else -0.3 if k > 6 else 0, 1))
    for u0, u1 in zip(us, us[1:]):
        b.sw([dash(0, u0), dash(0, u1), top(u1 * 0.91, -1.58, -0.010), top(u0 * 0.91, -1.58, -0.010)], "satin", (0, 0, 1))
    for s in (-1, 1):
        b.sw([dash(0, s), dash(1, s), dash(2, s), upper(-0.90, 0.0, s, inset=0.030), upper(-1.58, 0.02, s, inset=0.016)], "dash", (-s, 1, 0))
        b.sw([dash(0, s), upper(-1.58, 0.02, s, inset=0.016), upper(-1.58, 0.05, s, True, 0.014), top(s * 0.91, -1.58, -0.010)], "satin", (-s * 0.1, 0, 1))
    for s in (-1, 1):                                                           # seams of the top pad and its outer vents
        b.box((s * 0.60, 1.122, -0.9385), (0.30, 0.010, 0.006), "gloss", skip="-z")
    # Floating 18.5 in landscape display
    r = rot("x", -10)
    c = V(0.0, 1.190, -0.835)
    b.box(c, (0.424, 0.268, 0.016), "gloss", 0.006, r)
    w, h, d = 0.205, 0.127, 0.0092
    b.decal([c + r @ V(-w, -h, d), c + r @ V(w, -h, d), c + r @ V(w, h, d), c + r @ V(-w, h, d)], "screen", (0, 0, 1))
    b.box((0, 1.130, -0.900), (0.16, 0.060, 0.110), "satin", 0.010)
    # Squircle yoke: flattened top and bottom, two spokes, column
    r = rot("x", -24)
    c = V(-0.44, 1.065, -0.760)
    pts = []
    for k in range(16):
        a = 2 * PI * (k + 0.5) / 16
        q = (abs(math.cos(a)) ** 4 + abs(math.sin(a)) ** 4) ** -0.25
        pts.append(c + r @ V(0.178 * q * math.cos(a), 0.122 * q * math.sin(a), 0))
    b.tube(pts, 0.0165, "char", 6, True)
    b.box(c + r @ V(0, -0.004, -0.008), (0.170, 0.105, 0.040), "dash", 0.014, r)
    for s in (-1, 1):
        b.box(c + r @ V(s * 0.122, 0.006, -0.006), (0.085, 0.034, 0.020), "satin", 0.005, r)
        b.box(c + r @ V(s * 0.112, 0.006, 0.007), (0.026, 0.026, 0.010), "gloss", r=r, skip="-z")
    b.tube([c + r @ V(0, -0.01, -0.02), c + r @ V(0, -0.01, -0.26)], 0.036, "satin", 8)
    for x, w, y in ((-0.36, 0.055, 0.63), (-0.52, 0.105, 0.64)):                # pedals
        b.box((x, y, -1.26), (w, 0.10, 0.016), "alu", r=rot("x", -28))
    # Console with chargers, cup holders, lid and the rear display
    b.loft([[(-0.15, FLOOR, z), (-0.165, y, z), (0.165, y, z), (0.15, FLOOR, z)] for z, y in ((-0.93, 0.80), (-0.82, 0.845), (-0.02, 0.885))], lambda i, j: "ltgrey" if j in (0, 2) else "satin")
    b.decal([(-0.130, 0.8525, -0.66), (0.130, 0.8525, -0.66), (0.130, 0.8455, -0.81), (-0.130, 0.8455, -0.81)], "pads", (0, 1, 0))
    for x in (-0.070, 0.070):
        b.lathe([(0.0, 0.048), (0.005, 0.048), (0.005, 0.040), (0.001, 0.036), (0.001, 0.0)], 10, ["alu", "alu", "liner", "liner"], (0, 1, 0), (x, 0.8625, -0.565))
    b.box((0, 0.892, -0.26), (0.310, 0.044, 0.44), "white", 0.014, rot("x", -2.8))
    b.box((0, 0.775, -0.012), (0.225, 0.150, 0.020), "gloss", 0.005)
    b.decal([(-0.104, 0.710, -0.0012), (0.104, 0.710, -0.0012), (0.104, 0.840, -0.0012), (-0.104, 0.840, -0.0012)], "rearscreen", (0, 0, 1))
    b.box((0, 0.635, -0.012), (0.20, 0.050, 0.016), "mesh", skip="-z")
    for s in (-1, 1):
        seat(b, s * 0.44, -0.53, 0.250, 0.56)
    for x, w in ((-0.47, 0.235), (0.0, 0.215), (0.47, 0.235)):
        seat(b, x, 0.43, w, 0.47, True)
    b.box((0, FLOOR + 0.12, 0.44), (1.40, 0.22, 0.46), "char", skip="-y+z")
    # Mirror and visors under the windshield header
    b.box(top(0, -0.48, -0.075), (0.235, 0.060, 0.022), "gloss", 0.006, rot("x", 8))
    b.box(top(0, -0.44, -0.035), (0.020, 0.050, 0.020), "satin")
    for s in (-1, 1):
        b.box(top(s * 0.56, -0.36, -0.032), (0.34, 0.014, 0.15), "headliner", 0.005, rot("x", 15.3))


# =============================================================================
# WHEELS
# =============================================================================

def emit_wheel(s):
    """35 in all-terrain tyre with real shoulder lugs; seven-spoke angular aero cover over a dark rim and the brake disc."""
    def go(b):
        b.at(b.pivot)
        R, w, ax = WHEEL_R, TYRE2, (s, 0, 0)
        segs = 28
        prof = [(-0.116, 0.262), (-w, 0.335), (-w + 0.003, 0.396), (-0.114, 0.427), (-0.064, 0.432), (-0.056, R), (0.056, R), (0.064, 0.432), (0.114, 0.427), (w - 0.003, 0.396), (w, 0.335), (0.116, 0.262)]
        b.lathe(prof, segs, "rubber", ax, strip={5: ("tread", 0.0, 1.0), 9: ("sidewall", 1.0, 0.56), 10: ("sidewall", 0.56, 0.0)})
        n = 20
        for side_ in (-1, 1):
            for k in range(n):
                a0, ha, skew = 2 * PI * (k + (0.5 if side_ > 0 else 0.0)) / n, 0.098, 0.060
                low = 0.392 if k % 2 else 0.410                                  # long and short biters

                def p(t, r, a):
                    return V(s * side_ * t, r * math.cos(a), r * math.sin(a))
                L = [[p(0.070, 0.420, a), p(0.070, 0.4445, a), p(0.120, 0.4395, a + skew), p(w + 0.0025, low, a + skew)] for a in (a0 - ha, a0 + ha)]
                mid = V(s * side_ * 0.10, 0.42 * math.cos(a0 + skew / 2), 0.42 * math.sin(a0 + skew / 2))
                up = V(0, math.cos(a0), math.sin(a0))
                for i, f in ((0, V(-s * side_, 0, 0)), (1, up), (2, V(s * side_, 0, 0) + up * 0.5)):
                    b.sw([L[0][i], L[0][i + 1], L[1][i + 1], L[1][i]], "rubber", f)
                for e in L:
                    b.sw(e, "rubber", np.mean(e, 0) - mid)
        b.lathe([(0.116, 0.262), (0.108, 0.250), (0.060, 0.240), (-0.116, 0.240), (-0.116, 0.262)], 20, "rim", ax)
        # Disc: polar picture on its outer face, hat in the middle
        for j in range(20):
            a, c = 2 * PI * j / 20, 2 * PI * (j + 1) / 20
            q = [V(s * 0.040, r * math.cos(t), r * math.sin(t)) for r, t in ((0.0, a), (0.182, a), (0.182, c))]
            b.sw(q, "rotor", ax)
            x, y, tw, th = TILE["rotor"][:4]
            b.uv[-1] = [((x + tw / 2 + v[1] / 0.185 * tw / 2) / N, 1 - (y + th / 2 - v[2] / 0.185 * th / 2) / N) for v in (np.array(b.v[i]) - b.pivot for i in b.f[-1])]
        b.lathe([(-0.040, 0.182), (-0.014, 0.182), (-0.014, 0.0)], 20, "iron", (-s, 0, 0))
        # Cover: every spoke is a faceted wedge that widens to the rim and ends in a tab over the tyre bead
        m = 7
        for k in range(m):
            a = 2 * PI * k / m
            c, e = math.cos(a), math.sin(a)

            def at(t, r, x):
                return V(s * x, r * c - t * e, r * e + t * c)
            rings = []
            for r, hw, x, d in ((0.050, 0.026, 0.118, 0.040), (0.150, 0.033, 0.127, 0.036), (0.236, 0.066, 0.126, 0.030), (0.290, 0.050, 0.136, 0.012)):
                rings.append([at(-hw, r, x - d), at(-hw, r, x - 0.006), at(-hw * 0.42, r, x), at(hw * 0.42, r, x), at(hw, r, x - 0.006), at(hw, r, x - d)])
            b.loft(rings, lambda i, j: "cover_hi" if j == 2 else "cover", (False, True), closed=False)
            # Recessed web between two spokes
            h = PI / m
            c, e = math.cos(a + h), math.sin(a + h)
            b.sw([at(-0.036, 0.208, 0.090), at(0.036, 0.208, 0.090), at(0.062, 0.264, 0.110), at(-0.062, 0.264, 0.110)], "cover", ax)
            b.sw([at(-0.036, 0.208, 0.090), at(0.036, 0.208, 0.090), at(0.032, 0.204, 0.066), at(-0.032, 0.204, 0.066)], "cover", (-0.0, -c, -e))
        b.lathe([(0.090, 0.074), (0.124, 0.066), (0.132, 0.046), (0.1295, 0.040), (0.1295, 0.0)], 7, ["cover", "cover", "cover_hi", "gloss"], ax, hard=True)
        b.at()
    return go


# =============================================================================
# AIRBAGS: authored deployed; the game hides them until a crash and then grows them from their pivot
# =============================================================================

def emit_cushion(rx, ry, rz, lobes):
    def go(b):
        nu, nv = 14, 7
        rows = []
        for j in range(nv + 1):
            v = PI * j / nv
            q = math.sin(v) ** 0.7 if 0 < j < nv else 0.0
            rows.append([b.pivot + V(rx * q * math.cos(t) * k, ry * q * math.sin(t) * k, rz * math.cos(v)) for t, k in ((2 * PI * i / nu, 1 + 0.05 * q * math.sin(lobes * 2 * PI * i / nu)) for i in range(nu))])
        b.round = True
        b.loft(rows, "nylon", (False, False))
        b.round = False
        d = rz + 0.002
        b.decal([b.pivot + V(x, y, d) for x, y in ((-0.06, -0.05), (0.06, -0.05), (0.06, 0.05), (-0.06, 0.05))], "srs", (0, 0, 1))
    return go


def emit_curtains(b):
    """Inflated curtains hanging from the roof rails over the side glass, inside the slope of the roof."""
    nz, t = 9, [0.0, 0.34, 0.67, 1.0]
    for s in (-1, 1):
        for face in (-1, 1):
            rows = []
            for i in range(nz + 1):
                z = lerp(-0.98, 0.74, i / nz)
                cell = 0.35 + 0.65 * abs(math.sin(PI * i / nz * 4.5)) if 0 < i < nz else 0.0
                rows.append([upper(z, lerp(0.075, 0.075 + min(0.34, 0.75 * np.linalg.norm(top(1, z) - crease(z))), k), s, True, 0.085) + V(s * face * 0.040 * math.sin(PI * k) * cell, 0, 0) for k in t])
            b.round = True
            strip(b, rows, "nylon", (s * face, 0, 0))
            b.round = False


# =============================================================================
# ASSEMBLY
# =============================================================================

def parts():
    out = []

    def part(name, pivot, *emitters):
        m = Mesh(name, pivot)
        for e in emitters:
            e(m)
        out.append(m)
    o = (0, 0, 0)
    part("Chassis_Body", o, emit_sides, emit_flares, emit_roof, emit_bed, emit_front, emit_tail, emit_under)
    part("Interior_Cabin", o, emit_interior)
    part("Engine_Bay", o, emit_frunk)
    part("Bumper_Front", o, emit_bumper_front)
    part("Bumper_Rear", o, emit_bumper_rear)
    part("Hood", top(0, Z_COWL), emit_hood)
    part("Trunk_Tailgate", (0, 0.80, 2.744), emit_tailgate)
    for nm, s, rear in (("FL", -1, False), ("FR", 1, False), ("RL", -1, True), ("RR", 1, True)):
        z = Z_BP if rear else Z_FD
        part("Door_" + nm, side(z, 0.80, s), emit_door(s, rear))
    part("Windshield", o, emit_windshield)
    for nm, s, z in (("FL", -1, AX_F), ("FR", 1, AX_F), ("RL", -1, AX_R), ("RR", 1, AX_R)):
        part("Wheel_" + nm, (s * TRACK2, WHEEL_R, z), emit_wheel(s))
    part("Airbag_Driver", (-0.44, 1.110, -0.605), emit_cushion(0.24, 0.20, 0.13, 3))
    part("Airbag_Passenger", (0.44, 1.170, -0.680), emit_cushion(0.27, 0.19, 0.19, 4))
    part("Airbag_Curtain", (0, 1.44, -0.12), emit_curtains)
    return out


def build():
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob)
    ps = parts()
    assert sorted(m.name for m in ps) == sorted(NODE_NAMES)
    mats = build_materials()
    root = bpy.data.objects.new(OUT.stem, None)
    bpy.context.scene.collection.objects.link(root)
    for m in ps:
        m.finish(mats, root)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", export_yup=True, export_materials="EXPORT", export_tangents=True)


# =============================================================================
# CHECKS: everything below is measured on the exported file
# =============================================================================

def check_file():
    data = OUT.read_bytes()
    jl = struct.unpack_from("<I", data, 12)[0]
    gl = json.loads(data[20:20 + jl])
    blob = data[20 + jl + 8:]
    nodes = {n["name"]: n for n in gl["nodes"]}
    missing = [n for n in NODE_NAMES if "mesh" not in nodes.get(n, {})]
    assert not missing, f"missing nodes: {missing}"
    assert set(nodes) == {*NODE_NAMES, OUT.stem}, f"unexpected nodes: {set(nodes) - {*NODE_NAMES, OUT.stem}}"
    tris, box = 0, {}
    for name in NODE_NAMES:
        node = nodes[name]
        assert "rotation" not in node and "scale" not in node, name
        off = np.array(node.get("translation", (0, 0, 0)))
        lo, hi, n = np.full(3, 1e9), np.full(3, -1e9), 0
        for p in gl["meshes"][node["mesh"]]["primitives"]:
            n += gl["accessors"][p["indices"]]["count"] // 3
            a = gl["accessors"][p["attributes"]["POSITION"]]
            lo, hi = np.minimum(lo, off + a["min"]), np.maximum(hi, off + a["max"])
        tris += n
        box[name] = (lo, hi)
        print(f"    {name:18s} {n:6,d} tris  x {lo[0]:+.3f}..{hi[0]:+.3f}  y {lo[1]:+.3f}..{hi[1]:+.3f}  z {lo[2]:+.3f}..{hi[2]:+.3f}")
    lo, hi = np.min([b[0] for b in box.values()], 0), np.max([b[1] for b in box.values()], 0)
    body = box["Chassis_Body"][1][0] - box["Chassis_Body"][0][0]
    print(f"\n  {OUT.name}: {OUT.stat().st_size:,} bytes, {tris:,} tris, {len(gl['materials'])} materials")
    print(f"    length {hi[2] - lo[2]:.3f}  width {body:.3f} ({hi[0] - lo[0]:.3f} over mirrors)  height {hi[1]:.3f}  min_y {lo[1]:+.6f}")
    assert MIN_TRIS <= tris <= MAX_TRIS, tris
    assert abs(lo[1]) < 0.002, lo[1]
    assert abs(hi[2] - lo[2] - LENGTH) < 0.01 and abs(body - WIDTH) < 0.01 and abs(hi[0] - lo[0] - MIRROR_W) < 0.01 and abs(hi[1] - HEIGHT) < 0.005, "outer dimensions"
    for nm, s, z in (("FL", -1, AX_F), ("FR", 1, AX_F), ("RL", -1, AX_R), ("RR", 1, AX_R)):
        w, c = "Wheel_" + nm, (s * TRACK2, WHEEL_R, z)
        assert np.allclose(nodes[w]["translation"], c, atol=1e-4), f"{w}: origin is not on the axle"
        mid = (box[w][0] + box[w][1]) / 2
        assert np.allclose(mid[1:], c[1:], atol=0.004) and abs(mid[0] - c[0]) < 0.01 and abs(box[w][0][1]) < 0.002, f"{w}: not centred"
    mats = {m["name"]: m for m in gl["materials"]}
    assert set(mats) == set(MATERIALS), sorted(mats)
    pane = mats[GLASS]
    assert pane["alphaMode"] == "BLEND" and abs(pane["pbrMetallicRoughness"]["baseColorFactor"][3] - 0.36) < 0.01 and "baseColorTexture" not in pane["pbrMetallicRoughness"], pane
    assert len(gl["images"]) >= 4, [i.get("name") for i in gl["images"]]
    for i, im in enumerate(gl["images"]):
        bv = gl["bufferViews"][im["bufferView"]]
        png = TMP / f"check_{i}.png"
        png.write_bytes(blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]])
        img = bpy.data.images.load(str(png))
        img.colorspace_settings.name = "Non-Color"
        px = np.empty(len(img.pixels), np.float32)
        img.pixels.foreach_get(px)
        rgb = px.reshape(-1, img.channels)[:, :3] * 255
        print(f"    PNG {im['name']:18s} {img.size[0]}x{img.size[1]}  max RGB {rgb.max():5.1f}  mean {rgb.mean():5.1f}")
        assert rgb.max() >= MIN_PEAK, f"{im['name']} is black"
        bpy.data.images.remove(img)


# =============================================================================
# INSPECTION SHEET
# =============================================================================

VIEWS = (   # name, camera, target, lens (36 mm sensor)
    ("front_34", (-4.9, 1.75, -6.3), (0.0, 0.84, -0.15), 47), ("rear_34", (4.4, 2.75, 6.2), (0.0, 0.84, 0.20), 46),
    ("side_profile", (-10.0, 1.25, 0.0), (0.0, 0.90, 0.0), 58), ("interior_detail", (0.05, 1.50, 0.05), (-0.13, 1.06, -0.95), 17),
)


def render(folder):
    """Four studio views of the exported file and their 2 x 2 sheet."""
    folder.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(OUT))
    sc = bpy.context.scene
    for ob in sc.objects:
        ob.hide_render = ob.name.startswith("Airbag_")
    sc.render.engine = "CYCLES"
    sc.cycles.samples, sc.cycles.use_denoising = 32, True
    sc.cycles.transparent_max_bounces = 24
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 512, 384, 100
    sc.render.image_settings.file_format = "PNG"
    sc.view_settings.view_transform = "AgX"
    for m in bpy.data.materials:                                                # Cycles ignores culling; the game does not
        if m.use_nodes and m.use_backface_culling:
            nt = m.node_tree
            out = next((n for n in nt.nodes if n.type == "OUTPUT_MATERIAL"), None)
            if out is None or not out.inputs["Surface"].links:
                continue
            mx, tr, geo = nt.nodes.new("ShaderNodeMixShader"), nt.nodes.new("ShaderNodeBsdfTransparent"), nt.nodes.new("ShaderNodeNewGeometry")
            nt.links.new(geo.outputs["Backfacing"], mx.inputs[0])
            nt.links.new(out.inputs["Surface"].links[0].from_socket, mx.inputs[1])
            nt.links.new(tr.outputs[0], mx.inputs[2])
            nt.links.new(mx.outputs[0], out.inputs["Surface"])
    # Bare metal needs something to reflect: dark ground, bright horizon, mid-grey zenith
    w = bpy.data.worlds.new("studio")
    sc.world = w
    w.use_nodes = True
    nt = w.node_tree
    bg = next(n for n in nt.nodes if n.type == "BACKGROUND")
    co, sep, ramp = nt.nodes.new("ShaderNodeTexCoord"), nt.nodes.new("ShaderNodeSeparateXYZ"), nt.nodes.new("ShaderNodeValToRGB")
    half = nt.nodes.new("ShaderNodeMapRange")
    half.inputs["From Min"].default_value, half.inputs["From Max"].default_value = -1.0, 1.0
    nt.links.new(co.outputs["Generated"], sep.inputs[0])
    nt.links.new(sep.outputs["Z"], half.inputs["Value"])
    nt.links.new(half.outputs["Result"], ramp.inputs[0])
    nt.links.new(ramp.outputs["Color"], bg.inputs[0])
    el = ramp.color_ramp.elements
    el[0].position, el[0].color = 0.44, (0.05, 0.05, 0.055, 1)
    el[1].position, el[1].color = 1.0, (0.20, 0.26, 0.36, 1)
    for pos, col in ((0.505, (0.80, 0.82, 0.84, 1)), (0.64, (0.62, 0.69, 0.78, 1)), (0.80, (0.32, 0.39, 0.49, 1))):
        el.new(pos).color = col
    bg.inputs[1].default_value = 0.95

    def aim(ob, at):
        ob.rotation_euler = (G2B @ Vector(at) - ob.location).to_track_quat("-Z", "Y").to_euler()

    def lamp(pos, kind, power, size, at=(0, 0.8, 0)):
        li = bpy.data.objects.new("lamp", bpy.data.lights.new("lamp", kind))
        li.data.energy = power
        setattr(li.data, "size" if kind == "AREA" else "shadow_soft_size", size)
        li.location = G2B @ Vector(pos)
        li.visible_camera = False
        aim(li, at)
        sc.collection.objects.link(li)
    lamp((-5.0, 5.5, -5.0), "AREA", 520, 4.0)
    lamp((5.5, 4.5, -3.0), "AREA", 300, 4.0)
    lamp((2.5, 5.5, 6.5), "AREA", 480, 4.0)
    lamp((-6.0, 3.0, 3.5), "AREA", 240, 3.0)
    lamp((0.0, 1.62, -0.10), "POINT", 7, 0.08)                                   # cabin lamp, in the renders only
    me = bpy.data.meshes.new("floor")
    me.from_pydata([(-40, -40, 0), (40, -40, 0), (40, 40, 0), (-40, 40, 0)], [], [(0, 1, 2, 3)])
    gm = bpy.data.materials.new("floor")
    gm.use_nodes = True
    b = next(n for n in gm.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    b.inputs["Base Color"].default_value, b.inputs["Roughness"].default_value = (0.30, 0.305, 0.315, 1), 0.55
    me.materials.append(gm)
    sc.collection.objects.link(bpy.data.objects.new("floor", me))
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    sheet = np.ones((768, 1024, 4), np.float32)
    for i, (name, pos, at, lens) in enumerate(VIEWS):
        cam.location = G2B @ Vector(pos)
        aim(cam, at)
        cam.data.lens, cam.data.clip_start = lens, 0.02
        path = folder / (name + ".png")
        sc.render.filepath = str(path)
        bpy.ops.render.render(write_still=True)
        img = bpy.data.images.load(str(path))
        px = np.empty(len(img.pixels), np.float32)
        img.pixels.foreach_get(px)
        r, c = 1 - i // 2, i % 2                                                # Blender images start at the bottom row
        sheet[r * 384:(r + 1) * 384, c * 512:(c + 1) * 512, :img.channels] = px.reshape(384, 512, img.channels)
        bpy.data.images.remove(img)
    img = bpy.data.images.new("sheet", 1024, 768, alpha=False)
    img.pixels.foreach_set(sheet.ravel())
    img.filepath_raw, img.file_format = str(folder / "sheet.png"), "PNG"
    img.save()
    print(f"    sheet: {folder / 'sheet.png'}")


def main():
    try:
        build()
        check_file()
        if RENDER:
            render(RENDER)
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
    print(f"\n  {OUT.name} verified")


if __name__ == "__main__":
    main()
