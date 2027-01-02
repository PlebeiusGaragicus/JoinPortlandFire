"""
V16 PHASE 2 - MULTNOMAH COUNTY SHERIFF'S OFFICE PATROL SUV (Chevrolet Tahoe PPV)   (Blender 5.3 + NumPy)

Run:
  /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 \
      --python scripts/build_v16_mcso_sheriff_suv.py
      (also write an inspection sheet:  -- --render /tmp/v16_mcso_sheet)

Writes ONLY godot_sim/assets_v4/v15_mcso_sheriff_suv.glb

Conventions (Godot space, metres): nose = -Z, up = +Y, driver = -X, tyres on Y = 0, origin midway between the axles.
Numbers follow VEHICLE_SPECS["mcso_sheriff_suv"] in portland_civic_and_agency_fleet.gd: 2.02 x 1.90 x 5.25, wheel_r 0.40,
wheelbase 3.05, track 1.72. Length runs from the push bumper to the hitch. Width and height are those of the sheet metal:
mirrors stand outside the width, lightbar and antennas above the height.

Nodes
  Body                      shell, lamps, tinted panes, mirrors, spotlight, antennas, brakes
  Patrol_Interior           dash, MDT, seats, prisoner cage (separate, so the game can cull it with distance)
  Push_Bumper, Cab_Lightbar
  Strobe_Red / Strobe_Blue  every warning LED of that colour. The game replaces their material as a whole
  Wheel_FL / FR / RL / RR   origin on the axle

Material names must not contain "glass" or "window": the fleet script turns such materials into opaque black.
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

OUT = Path(__file__).resolve().parent.parent / "godot_sim/assets_v4/v15_mcso_sheriff_suv.glb"
RENDER = Path(sys.argv[sys.argv.index("--render") + 1]) if "--render" in sys.argv else None
TMP = Path(tempfile.mkdtemp(prefix="v16_mcso_", dir="/tmp"))
MIN_TRIS, MAX_TRIS = 11000, 16000
MIN_PEAK = 200
REQUIRED = ["Body", "Push_Bumper", "Cab_Lightbar", "Strobe_Red", "Strobe_Blue", "Wheel_FL", "Wheel_FR", "Wheel_RL", "Wheel_RR"]

# --- Dimensions ---------------------------------------------------------------------------------------------------
HW, HL, TOP = 1.01, 2.625, 1.90
WHEEL_R, AXLE, TRACK2, TYRE2 = 0.40, 1.525, 0.86, 0.135      # axles at z = -+AXLE, wheels at x = +-TRACK2, half tyre width
ARCH_R = 0.465
FLOOR_Y = 0.30                                              # lower edge of the body
CHORD = math.sqrt(ARCH_R ** 2 - (WHEEL_R - FLOOR_Y) ** 2)
ZF, ZC, ZR = -2.20, -AXLE + CHORD, 2.42                     # front corner, cowl (rear edge of the front arch), rear corner
BELT, SILL, HEAD, RAIL = 1.20, 1.24, 1.69, 1.775
LEVELS = [FLOOR_Y, 0.38, 0.48, 0.60, 0.66, 0.72, 0.86, 0.95, 1.01, 1.05, 1.12]   # rows of the lower body; the last one is the belt


def hex3(s):
    return tuple(int(s[i:i + 2], 16) / 255 for i in (1, 3, 5))


GREEN, GOLD, WHITE = hex3("#14331E"), hex3("#D9B54A"), hex3("#F4F6F4")
BLACK = (0.035, 0.037, 0.04)


def smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def pchip(xs, ys):
    """Monotone cubic through the knots, flat beyond the ends."""
    n = len(xs)
    h = [xs[i + 1] - xs[i] for i in range(n - 1)]
    s = [(ys[i + 1] - ys[i]) / h[i] for i in range(n - 1)]
    m = [s[0]] + [0.0 if s[i - 1] * s[i] <= 0 else 2 * s[i - 1] * s[i] / (s[i - 1] + s[i]) for i in range(1, n - 1)] + [s[-1]]

    def f(x):
        if x <= xs[0]:
            return ys[0]
        if x >= xs[-1]:
            return ys[-1]
        i = max(k for k in range(n - 1) if xs[k] <= x)
        t = (x - xs[i]) / h[i]
        return ((1 + 2 * t) * (1 - t) ** 2 * ys[i] + t * (1 - t) ** 2 * h[i] * m[i] + t * t * (3 - 2 * t) * ys[i + 1] + t * t * (t - 1) * h[i] * m[i + 1])
    return f


# =============================================================================
# TEXTURES: one 2048 px atlas (albedo, normal, ORM)
# =============================================================================

N = 2048
PPM = 390.0                                                 # pixels per metre on the flanks and the tail
SIDE_H, SIDE_TOP = 640, 1.92                                # flank strips: driver side in rows 0..640, passenger side in 640..1280
REAR = (0, 1280, 800, 640)
PLAN, PLAN_PPM = (808, 1280, 1024, 394), 195.0              # hood and roof from above, nose on the left
SW0, SWS, SWN = (808, 1680), 64, 19

# name: (colour, roughness, metallic, material)
SWATCH = {
    "green": (GREEN, 0.20, 0.0, "paint"), "gloss": (BLACK, 0.14, 0.0, "paint"), "plastic": ((0.085, 0.088, 0.092), 0.62, 0.0, "trim"),
    "rubber": ((0.062, 0.063, 0.066), 0.88, 0.0, "trim"), "liner": ((0.035, 0.035, 0.037), 0.95, 0.0, "trim"),
    "steel": ((0.60, 0.61, 0.63), 0.34, 0.9, "trim"), "iron": ((0.34, 0.34, 0.35), 0.42, 0.8, "trim"),
    "chrome": ((0.88, 0.89, 0.91), 0.09, 1.0, "trim"), "gold": (GOLD, 0.25, 0.7, "trim"), "white": (WHITE, 0.3, 0.0, "trim"),
    "silver": ((0.52, 0.53, 0.55), 0.36, 0.6, "trim"), "powder": ((0.052, 0.054, 0.058), 0.46, 0.25, "trim"),
    "rim": ((0.048, 0.05, 0.054), 0.34, 0.35, "trim"), "caliper": ((0.42, 0.40, 0.37), 0.5, 0.6, "trim"),
    "dash": ((0.13, 0.133, 0.14), 0.66, 0.0, "trim"), "panel": ((0.26, 0.26, 0.265), 0.68, 0.0, "trim"),
    "carpet": ((0.11, 0.11, 0.115), 0.95, 0.0, "trim"), "headliner": ((0.46, 0.455, 0.44), 0.92, 0.0, "trim"),
    "cage": ((0.10, 0.104, 0.11), 0.42, 0.45, "trim"), "bench": ((0.20, 0.215, 0.235), 0.5, 0.0, "trim"),
    "redlens": ((0.50, 0.02, 0.025), 0.12, 0.0, "trim"), "amberlens": ((0.95, 0.45, 0.04), 0.14, 0.0, "trim"),
    "led_white": ((0.97, 0.985, 1.0), 0.15, 0.0, "lit"), "led_amber": ((1.0, 0.58, 0.05), 0.15, 0.0, "lit"),
    "led_red": ((0.95, 0.05, 0.04), 0.15, 0.0, "lit"), "led_blue": ((0.06, 0.24, 1.0), 0.15, 0.0, "lit"),
    "led_dim": ((0.55, 0.60, 0.66), 0.15, 0.0, "lit"),
}
SW_AT = {k: (SW0[0] + (i % SWN) * SWS, SW0[1] + (i // SWN) * SWS) for i, k in enumerate(SWATCH)}

# name: (x, y, w, h, roughness, metallic, material)
DECAL = {
    "sidewall": (0, 1928, 800, 56, 0.86, 0.0, "trim"), "tread": (0, 1992, 800, 48, 0.9, 0.0, "trim"),
    "plate": (808, 1816, 256, 128, 0.35, 0.1, "trim"), "mdt": (1072, 1816, 192, 128, 0.2, 0.0, "lit"),
    "cluster": (1272, 1816, 192, 96, 0.2, 0.0, "lit"), "mesh": (1472, 1816, 128, 128, 0.45, 0.2, "trim"),
    "vinyl": (1608, 1816, 128, 128, 0.72, 0.0, "trim"), "perf": (1744, 1816, 128, 128, 0.42, 0.45, "trim"),
    "radio": (1880, 1816, 160, 64, 0.3, 0.0, "lit"), "switches": (1880, 1888, 160, 64, 0.35, 0.0, "lit"),
    "arr_red": (808, 1952, 128, 64, 0.15, 0.0, "lit"), "arr_blue": (944, 1952, 128, 64, 0.15, 0.0, "lit"),
    "arr_white": (1080, 1952, 128, 64, 0.15, 0.0, "lit"), "keys": (1216, 1952, 160, 88, 0.5, 0.0, "trim"),
    "disc": (1384, 1952, 88, 88, 0.3, 0.85, "trim"), "taillamp": (1840, 1280, 96, 192, 0.10, 0.0, "lit"),
}


def grid(h, w):
    return np.mgrid[0:h, 0:w].astype(np.float64) + 0.5


def mix(img, col, m):
    img += (np.array(col) - img) * np.clip(m, 0, 1)[..., None]


def text(img, s, cx, cy, col, width=None, height=None, font=FONT_SANS, grow=0.0, grow_col=None):
    """Anti-aliased text centred on (cx, cy) pixels; `grow` px of outline in grow_col lie below it. Returns its coverage."""
    h, w, _ = img.shape
    bw, bh = int((width or 6 * height) + 2 * grow) + 6, int((height or width) + 2 * grow) + 6
    k = 4
    m = raster_text((bh * k, bw * k), s, bw * k / 2, bh * k / 2, font, width=width * k if width else None, height=height * k if height else None)
    x0, y0 = int(round(cx - bw / 2)), int(round(cy - bh / 2))
    ax, ay = max(0, -x0), max(0, -y0)
    bx, by = min(bw, w - x0), min(bh, h - y0)
    view = img[y0 + ay:y0 + by, x0 + ax:x0 + bx]

    def cover(mask):
        return mask.reshape(bh, k, bw, k).mean((1, 3))[ay:by, ax:bx]
    if grow:
        wide = m.copy()
        for a in np.linspace(0, 2 * PI, 24, endpoint=False):
            wide |= np.roll(m, (int(round(grow * k * math.sin(a))), int(round(grow * k * math.cos(a)))), (0, 1))
        mix(view, grow_col, cover(wide))
    mix(view, col, cover(m))
    out = np.zeros((h, w))
    out[y0 + ay:y0 + by, x0 + ax:x0 + bx] = cover(m)
    return out


def seg_dist(x, y, pts):
    """Distance from every pixel to a polyline."""
    d = np.full(x.shape, 1e9)
    for (ax, ay), (bx, by) in zip(pts, pts[1:]):
        ux, uy = bx - ax, by - ay
        t = np.clip(((x - ax) * ux + (y - ay) * uy) / max(ux * ux + uy * uy, 1e-12), 0, 1)
        d = np.minimum(d, np.hypot(x - ax - t * ux, y - ay - t * uy))
    return d


def groove(alb, orm, hgt, d, wide=0.0045, deep=1.5):
    """Shut line: dark, occluded and pressed into the normal map."""
    m = smooth(wide, wide * 0.35, d)
    alb *= (1 - 0.85 * m)[..., None]
    orm[..., 0] *= 1 - 0.7 * m
    hgt -= deep * m


def star(img, cx, cy, r, small="MCSO"):
    """Gold six-point sheriff star with faceted points, ball tips and a green seal."""
    h, w, _ = img.shape
    y, x = grid(h, w)
    x, y = (x - cx) / r, (cy - y) / r
    aa = 1.2 / r

    def tri(s, k=0.5):
        return np.max([x * math.cos(a) + y * math.sin(a) for a in (s * PI / 2 + 2 * PI * i / 3 + PI for i in range(3))], 0) - k
    d = np.minimum(tri(1), tri(-1))
    ang = np.arctan2(y, x)
    balls = np.min([np.hypot(x - 0.97 * math.cos(a), y - 0.97 * math.sin(a)) for a in (PI / 2 + PI * i / 3 for i in range(6))], 0) - 0.085
    shape = np.minimum(d, balls)
    mix(img, (0.03, 0.06, 0.035), smooth(0.055 + aa, 0.055 - aa, shape))
    k = ((ang - PI / 2) / (PI / 3)) % 1.0                                       # two facets per point, lit from the left
    shade = np.where(k > 0.5, 1.10, 0.70) * (1.05 - 0.18 * np.hypot(x, y))
    face = np.clip(np.array(GOLD) * shade[..., None], 0, 1)
    m = smooth(aa, -aa, shape)[..., None]
    img += (face - img) * m
    rr = np.hypot(x, y)
    for a, b, col in ((0.0, 0.50, (0.42, 0.31, 0.07)), (0.0, 0.475, hex3("#F0D27A")), (0.0, 0.445, GREEN), (0.0, 0.27, hex3("#F0D27A")), (0.0, 0.245, WHITE)):
        mix(img, col, smooth(b + aa, b - aa, rr))
    beads = smooth(0.030 + aa, 0.030 - aa, np.hypot(((ang / (PI / 12)) % 1 - 0.5) * (PI / 12) * rr, rr - 0.358))
    mix(img, hex3("#F0D27A"), beads)
    text(img, small, cx, cy, GREEN, width=0.40 * r, height=0.15 * r, font=FONT_BLACK)


def stripe_y(z):
    return 0.655 + 0.05 * smooth(-2.2, 0.8, z) + 0.80 * smooth(0.95, 2.55, z) ** 1.5


def flank(alb, orm, hgt, left):
    """One side as seen by somebody standing next to it, so that lettering reads properly on both."""
    row, col = grid(SIDE_H, N)
    z = col / PPM - HL if left else HL - col / PPM
    y = SIDE_TOP - row / PPM
    alb[:], orm[:] = GREEN, (1.0, 0.20, 0.0)
    slope = np.sqrt(1 + ((stripe_y(z + 0.005) - stripe_y(z - 0.005)) / 0.01) ** 2)
    d = (y - stripe_y(z)) / slope
    aa = 0.0016

    def band(a, b, colour, m=1.0):
        k = smooth(a - aa, a + aa, d) * smooth(b + aa, b - aa, d) * m
        mix(alb, colour, k)
        orm[..., 1] += (0.30 - orm[..., 1]) * k
    band(-0.042, 0.042, GOLD)
    band(0.056, 0.078, WHITE)
    band(-0.078, -0.056, WHITE)
    band(-0.150, -0.094, GOLD, smooth(1.55, 1.95, z))                            # second slash on the rear quarter
    band(-0.186, -0.164, WHITE, smooth(1.60, 2.0, z))

    def px(zz, yy):
        return ((zz + HL) if left else (HL - zz)) * PPM, (SIDE_TOP - yy) * PPM
    text(alb, "SHERIFF", *px(0.40, 0.895), WHITE, width=1.24 * PPM, height=0.165 * PPM, font=FONT_BLACK, grow=2.6, grow_col=(0.02, 0.05, 0.03))
    text(alb, "MULTNOMAH COUNTY", *px(0.40, 1.034), GOLD, width=1.06 * PPM, height=0.056 * PPM)
    text(alb, "911", *px(2.235, 0.84), WHITE, width=0.26 * PPM, height=0.115 * PPM, font=FONT_BLACK)
    text(alb, "EMERGENCY", *px(2.235, 0.755), GOLD, width=0.25 * PPM, height=0.030 * PPM)
    text(alb, "4127", *px(-1.52, 0.985), WHITE, width=0.26 * PPM, height=0.062 * PPM)
    cx, cy = px(-0.60, 0.925)
    R = int(0.20 * PPM)
    ys, xs = slice(int(cy) - R, int(cy) + R), slice(int(cx) - R, int(cx) + R)
    star(alb[ys, xs], R + cx - int(cx), R + cy - int(cy), 0.158 * PPM)
    lines = [[(-0.97, 0.395), (-0.97, 1.20), (-0.40, 1.78)], [(0.275, 0.395), (0.275, 1.78)],
             [(1.235, 1.78), (1.235, 1.03), (1.14, 0.84), (1.035, 0.62), (1.02, 0.395)], [(-0.97, 0.395), (1.02, 0.395)],
             [(-2.06, 0.30), (-2.06, 0.70), (-2.30, 0.72)], [(2.16, 0.30), (2.16, 0.69), (2.60, 0.70)]]
    for p in lines:
        groove(alb, orm, hgt, seg_dist(z, y, p))
    if left:                                                                     # fuel door
        q = np.maximum(np.abs(z - 2.08), np.abs(y - 1.085)) * 0.6 + 0.4 * np.hypot(z - 2.08, y - 1.085)
        groove(alb, orm, hgt, np.abs(q - 0.066), 0.0035)
    for zh in (0.145, 1.10):                                                     # finger cups behind the handles
        q = np.hypot((z - zh) / 0.075, (y - 1.112) / 0.030)
        m = smooth(1.1, 0.5, q)
        alb *= (1 - 0.72 * m)[..., None]
        hgt -= 3.5 * m
    for ax in (-AXLE, AXLE):                                                     # soft dirt and occlusion around the arches
        r = np.hypot(z - ax, y - WHEEL_R)
        m = smooth(ARCH_R + 0.05, ARCH_R, r)
        orm[..., 0] *= 1 - 0.35 * m
        alb *= (1 - 0.25 * m)[..., None]
    alb *= (1 - 0.22 * smooth(0.52, 0.32, y))[..., None]
    orm[..., 1] += 0.16 * smooth(0.52, 0.34, y)


def tail(alb, orm, hgt):
    """Liftgate and rear bumper, seen from behind."""
    row, col = grid(REAR[3], REAR[2])
    x, y = col / PPM - REAR[2] / 2 / PPM, SIDE_TOP - row / PPM
    alb[:], orm[:] = GREEN, (1.0, 0.20, 0.0)
    gate = smooth(0.744, 0.752, y) * smooth(0.858, 0.850, y)                      # reflective chevrons: low on the gate and on the bumper
    bumper = smooth(0.486, 0.494, y) * smooth(0.652, 0.644, y)
    k = (y - np.abs(x)) / (0.125 * math.sqrt(2)) % 2.0
    stripe = smooth(0.0, 0.02, k) * smooth(1.0, 0.98, k)
    m = np.maximum(gate, bumper)
    chev = np.array((0.78, 0.03, 0.04)) + (np.array((0.98, 0.86, 0.10)) - np.array((0.78, 0.03, 0.04))) * stripe[..., None]
    alb += (chev - alb) * m[..., None]
    orm[..., 1] += (0.28 - orm[..., 1]) * m
    mid = REAR[2] / 2

    def py(yy):
        return (SIDE_TOP - yy) * PPM
    text(alb, "SHERIFF", mid, py(1.115), WHITE, width=0.86 * PPM, height=0.105 * PPM, font=FONT_BLACK, grow=2.0, grow_col=(0.02, 0.05, 0.03))
    text(alb, "MULTNOMAH COUNTY", mid - 0.44 * PPM, py(1.022), GOLD, width=0.36 * PPM, height=0.030 * PPM)
    text(alb, "911", mid + 0.47 * PPM, py(0.965), WHITE, width=0.20 * PPM, height=0.070 * PPM, font=FONT_BLACK)
    text(alb, "4127", mid - 0.47 * PPM, py(0.945), WHITE, width=0.20 * PPM, height=0.062 * PPM)
    for s in (-1, 1):
        groove(alb, orm, hgt, seg_dist(x, y, [(s * 0.775, 1.78), (s * 0.775, 0.80), (s * 0.74, 0.735), (0, 0.735)]))
    alb *= (1 - 0.22 * smooth(0.52, 0.32, y))[..., None]


def plan(alb, orm, hgt):
    """Hood and roof from above. Drawn as (x down, z right)."""
    row, col = grid(PLAN[3], PLAN[2])
    z, x = col / PLAN_PPM - HL, row / PLAN_PPM - HW
    alb[:], orm[:] = GREEN, (1.0, 0.18, 0.0)
    for s in (-1, 1):
        groove(alb, orm, hgt, seg_dist(z, x, [(-2.44, s * 0.74), (-2.20, s * 0.80), (-1.06, s * 0.845)]), 0.0065)
    for zz in (-1.66, -1.55, -1.44):                                             # hood vents
        m = smooth(0.016, 0.010, np.abs(z - zz)) * smooth(0.40, 0.385, np.abs(x)) * smooth(0.20, 0.215, np.abs(x))
        alb *= (1 - 0.8 * m)[..., None]
        hgt -= 2.0 * m
    for xx in (-0.44, -0.22, 0.22, 0.44):                                        # pressed roof ribs
        hgt += 2.2 * smooth(0.035, 0.0, np.abs(x - xx)) * smooth(0.25, 0.45, z) * smooth(2.10, 1.95, z)
    for s in (-1, 1):                                                            # ditch mouldings
        m = smooth(0.011, 0.007, np.abs(x - s * 0.715)) * smooth(-0.45, -0.43, z)
        mix(alb, BLACK, m)
    w, h = int(1.10 * PLAN_PPM), int(0.50 * PLAN_PPM)                            # aerial roof number, read with the nose up
    c = np.ones((h, w, 3)) * np.array(GREEN)
    text(c, "S 4127", w / 2, h / 2, WHITE, width=w * 0.86, height=h * 0.66, font=FONT_BLACK)
    z0, x0 = int((1.02 + HL) * PLAN_PPM), PLAN[3] // 2 - w // 2
    ink = np.transpose(c, (1, 0, 2))
    dst = alb[x0:x0 + w, z0:z0 + h]
    dst[:] = np.where((ink.sum(-1) > sum(GREEN) + 0.05)[..., None], ink, dst)


def noise(n, cells, seed):
    g = np.random.default_rng(seed).random((cells, cells))
    t = np.arange(n) / n * cells
    i = t.astype(int)
    f = t - i
    f = f * f * (3 - 2 * f)
    j = (i + 1) % cells
    a = g[np.ix_(i, i)] * (1 - f)[None] + g[np.ix_(i, j)] * f[None]
    b = g[np.ix_(j, i)] * (1 - f)[None] + g[np.ix_(j, j)] * f[None]
    return a * (1 - f)[:, None] + b * f[:, None]


def details(alb, orm, hgt):
    for key, (rgb, ro, me, _) in SWATCH.items():
        x, y = SW_AT[key]
        alb[y:y + SWS, x:x + SWS], orm[y:y + SWS, x:x + SWS] = rgb, (1.0, ro, me)

    def dec(key, bg):
        x, y, w, h, ro, me, _ = DECAL[key]
        s = slice(y, y + h), slice(x, x + w)
        alb[s], orm[s] = bg, (1.0, ro, me)
        yy, xx = grid(h, w)
        return alb[s], orm[s], hgt[s], xx, yy, w, h
    # Tyre: one strip covers half a turn, outer edge at the top
    a, o, g, x, y, w, h = dec("sidewall", (0.060, 0.061, 0.064))
    for cx, s in ((w * 0.25, "PURSUIT RATED"), (w * 0.75, "P275/55R20  111V")):
        m = text(a, s, cx, h * 0.52, (0.135, 0.137, 0.14), width=w * 0.36, height=h * 0.34, font=FONT_BLACK)
        g += 2.5 * m
    for r in (0.12, 0.20, 0.86):
        g += 1.5 * smooth(2.0, 0.8, np.abs(y - h * r))
    g += 1.0 * (np.sin(x * 2 * PI / 8) > 0) * (y < h * 0.10)
    a, o, g, x, y, w, h = dec("tread", (0.066, 0.067, 0.07))
    sipe = np.abs((x + 14 * np.sin(y / h * PI * 2)) % 25 - 12.5)
    m = smooth(3.0, 1.6, sipe)
    a *= (1 - 0.62 * m)[..., None]
    o[..., 0] *= 1 - 0.5 * m
    g -= 3.0 * m
    a, o, g, x, y, w, h = dec("plate", (0.72, 0.83, 0.90))                       # Oregon publicly owned plate
    ridge = h * (0.60 - 0.10 * np.abs(np.sin(x / w * 9.0)) - 0.10 * np.exp(-((x / w - 0.5) / 0.16) ** 2))
    mix(a, (0.55, 0.70, 0.80), smooth(-1, 1, y - ridge))
    mix(a, (0.24, 0.50, 0.34), 0.55 * ((np.abs(x - w / 2) < (y - h * 0.20) * 0.24) & (y > h * 0.20) & (y < h * 0.84)))
    text(a, "OREGON", w * 0.5, h * 0.13, (0.06, 0.12, 0.30), width=w * 0.34, height=h * 0.14)
    g += 2.0 * text(a, "E 284617", w * 0.5, h * 0.54, (0.03, 0.07, 0.20), width=w * 0.86, height=h * 0.44)
    text(a, "PUBLICLY OWNED", w * 0.5, h * 0.90, (0.06, 0.12, 0.30), width=w * 0.50, height=h * 0.09)
    # Mobile data terminal: dispatch list beside a street map
    a, o, g, x, y, w, h = dec("mdt", (0.03, 0.06, 0.12))
    mix(a, (0.05, 0.20, 0.42), y < h * 0.13)
    text(a, "MCSO CAD  4127", w * 0.30, h * 0.065, (0.9, 0.95, 1.0), width=w * 0.5, height=h * 0.07)
    for i, c in enumerate(((0.95, 0.25, 0.2), (1.0, 0.7, 0.15), (0.3, 0.85, 0.4), (0.3, 0.6, 0.95), (0.3, 0.6, 0.95))):
        yy = h * (0.22 + 0.15 * i)
        mix(a, c, (np.abs(x - w * 0.05) < 3) & (np.abs(y - yy) < h * 0.045))
        mix(a, (0.55, 0.66, 0.78), (x > w * 0.09) & (x < w * (0.30 + 0.05 * (i * 7 % 4))) & (np.abs(y - yy + 4) < 1.6))
        mix(a, (0.30, 0.40, 0.52), (x > w * 0.09) & (x < w * (0.24 + 0.05 * (i * 5 % 4))) & (np.abs(y - yy - 4) < 1.2))
    sel = (x > w * 0.50) & (y > h * 0.16)
    mix(a, (0.10, 0.15, 0.16), sel)
    mix(a, (0.42, 0.47, 0.48), sel & ((x % 17 < 1.6) | (y % 15 < 1.6)))
    mix(a, (0.95, 0.75, 0.25), sel & (np.abs(y - h * 0.9 + (x - w * 0.5) * 0.65) < 2.2))
    mix(a, (0.15, 0.55, 1.0), np.hypot(x - w * 0.75, y - h * 0.58) < 5)
    a, o, g, x, y, w, h = dec("cluster", (0.015, 0.018, 0.022))
    for cx in (0.25, 0.75):
        d, an = np.hypot(x - w * cx, y - h * 0.52), np.arctan2(y - h * 0.52, x - w * cx)
        gap = (an > PI * 0.28) & (an < PI * 0.72)
        mix(a, (0.50, 0.68, 0.82), np.abs(d - h * 0.43) < 1.2)
        mix(a, (0.95, 0.97, 1.0), (np.abs(d - h * 0.37) < 3.2) & (np.abs((an * 16 / PI) % 1 - 0.5) > 0.34) & ~gap)
        mix(a, (1.0, 0.25, 0.08), (np.abs((y - h * 0.52) - (x - w * cx) * 0.7) < 1.5) & (d < h * 0.34) & (x < w * cx))
    mix(a, (0.10, 0.32, 0.46), (np.abs(x - w * 0.5) < w * 0.075) & (np.abs(y - h * 0.5) < h * 0.28))
    text(a, "65", w * 0.5, h * 0.46, (1, 1, 1), height=h * 0.20, width=w * 0.10)
    a, o, g, x, y, w, h = dec("mesh", (0.055, 0.057, 0.06))                      # honeycomb
    u, v = x / 16, y / 13.856
    c1 = np.hypot((u % 1 - 0.5) * 16, (v % 2 - 0.5) * 13.856)
    c2 = np.hypot(((u + 0.5) % 1 - 0.5) * 16, ((v - 1) % 2 - 0.5) * 13.856)
    m = smooth(6.6, 5.2, np.minimum(c1, c2))
    a *= (1 - 0.85 * m)[..., None]
    o[..., 0] *= 1 - 0.8 * m
    g -= 4 * m
    a, o, g, x, y, w, h = dec("vinyl", (0.105, 0.108, 0.115))
    a *= (0.92 + 0.16 * noise(128, 32, 5))[..., None]
    for c in (0.22, 0.78):                                                       # piping and stitches beside the insert
        m = smooth(2.6, 1.0, np.abs(x - w * c))
        g -= 3.0 * m
        a *= (1 - 0.5 * m)[..., None]
        mix(a, (0.38, 0.39, 0.40), (np.abs(x - w * c - 5) < 0.9) & (y % 7 < 4))
    g += 1.4 * np.abs(np.sin(y * PI / 21.3)) * ((x > w * 0.25) & (x < w * 0.75))
    a, o, g, x, y, w, h = dec("perf", (0.125, 0.13, 0.138))
    q = np.hypot(x % 16 - 8, y % 16 - 8)
    m = smooth(5.2, 4.0, q)
    a *= (1 - 0.85 * m)[..., None]
    g -= 4 * m
    a, o, g, x, y, w, h = dec("radio", (0.02, 0.022, 0.025))
    mix(a, (0.85, 0.55, 0.10), (np.abs(x - w * 0.42) < w * 0.25) & (np.abs(y - h * 0.34) < h * 0.20))
    text(a, "MCSO DISP 1", w * 0.42, h * 0.34, (0.05, 0.03, 0.0), width=w * 0.44, height=h * 0.18)
    for i in range(6):
        mix(a, (0.28, 0.30, 0.32), (np.abs(x - w * (0.12 + 0.12 * i)) < 6) & (np.abs(y - h * 0.78) < 5))
    mix(a, (0.14, 0.15, 0.16), np.hypot(x - w * 0.86, y - h * 0.45) < h * 0.24)
    a, o, g, x, y, w, h = dec("switches", (0.02, 0.022, 0.025))
    for i in range(8):
        for j in range(2):
            c = ((0.85, 0.10, 0.08), (0.12, 0.35, 0.95), (0.75, 0.78, 0.8), (0.9, 0.55, 0.08))[(i + 3 * j) % 4]
            mix(a, c, (np.abs(x - w * (0.09 + 0.117 * i)) < 6.5) & (np.abs(y - h * (0.3 + 0.4 * j)) < 7))
    for key, c, hot in (("arr_red", (0.80, 0.03, 0.03), (1.0, 0.45, 0.38)), ("arr_blue", (0.03, 0.14, 0.85), (0.45, 0.65, 1.0)), ("arr_white", (0.62, 0.66, 0.70), (1, 1, 1))):
        a, o, g, x, y, w, h = dec(key, tuple(0.55 * q for q in c))
        q = np.hypot(x % 21.33 - 10.67, y % 32 - 16)                             # two rows of six emitters with collimators
        mix(a, c, smooth(10.5, 9.0, q))
        mix(a, hot, smooth(6.5, 2.5, q))
    a, o, g, x, y, w, h = dec("keys", (0.06, 0.062, 0.066))
    k = (x > 8) & (x < w - 8) & (y > 8) & (y < h * 0.62)
    kk = k & (x % 12 > 2) & (y % 11 > 2)
    mix(a, (0.15, 0.155, 0.165), kk)
    g += 2.0 * kk
    mix(a, (0.11, 0.115, 0.12), (np.abs(x - w / 2) < w * 0.15) & (np.abs(y - h * 0.81) < h * 0.13))
    a, o, g, x, y, w, h = dec("disc", (0.52, 0.52, 0.53))
    r = np.hypot(x - w / 2, y - h / 2)
    a *= (0.94 + 0.08 * np.sin(r * 2.1))[..., None]
    mix(a, (0.07, 0.07, 0.072), smooth(1, -1, r - w * 0.27))
    ring = (np.arctan2(y - h / 2, x - w / 2) * 9 / PI) % 1 - 0.5
    mix(a, (0.10, 0.10, 0.10), (np.abs(ring + (r - w * 0.38) * 0.03) < 0.07) & (r > w * 0.31) & (r < w * 0.46))
    a, o, g, x, y, w, h = dec("taillamp", (0.085, 0.006, 0.008))                 # smoked lens, LED C inside, reverse lamp in the middle
    u, v = np.abs(x - w / 2) / (w / 2), np.abs(y - h / 2) / (h / 2)
    bar = np.maximum(smooth(0.10, 0.06, np.abs(u - 0.66)) * (v < 0.80), smooth(0.05, 0.03, np.abs(v - 0.76)) * (u < 0.74))
    mix(a, (0.92, 0.05, 0.04), bar)
    mix(a, (0.55, 0.56, 0.58), 0.8 * smooth(0.40, 0.34, u) * smooth(0.17, 0.14, np.abs(y / h - 0.66)))
    mix(a, (0.42, 0.02, 0.02), 0.8 * smooth(0.40, 0.34, u) * smooth(0.20, 0.17, np.abs(y / h - 0.32)) * (0.6 + 0.4 * (x % 8 > 2)))


def atlas():
    alb, orm, hgt = np.full((N, N, 3), 0.25), np.ones((N, N, 3)) * (1.0, 0.5, 0.0), np.zeros((N, N))
    flank(alb[:SIDE_H], orm[:SIDE_H], hgt[:SIDE_H], True)
    flank(alb[SIDE_H:2 * SIDE_H], orm[SIDE_H:2 * SIDE_H], hgt[SIDE_H:2 * SIDE_H], False)
    for (x, y, w, h), paint in ((REAR, tail), (PLAN, plan)):
        s = slice(y, y + h), slice(x, x + w)
        paint(alb[s], orm[s], hgt[s])
    details(alb, orm, hgt)
    gy, gx = np.gradient(hgt)
    nrm = np.stack([-gx * 0.55, gy * 0.55, np.ones_like(hgt)], -1)               # green points up (OpenGL); image rows run down
    nrm /= np.linalg.norm(nrm, axis=-1, keepdims=True)
    return np.clip(alb, 0, 1), np.clip(orm, 0, 1), nrm * 0.5 + 0.5


def packed_image(name, rgb, non_color):
    """Save -> reload -> pack: an image that was only generated in memory would be embedded black."""
    path = TMP / f"{name}.png"
    h, w, _ = rgb.shape
    px = np.ones((h, w, 4), np.float32)
    px[..., :3] = np.flipud(np.clip(rgb, 0, 1))
    gen = bpy.data.images.new(name + "_gen", w, h, alpha=False)
    gen.pixels.foreach_set(px.ravel())
    gen.update()
    gen.filepath_raw, gen.file_format = str(path), "PNG"
    gen.save()
    bpy.data.images.remove(gen)
    img = bpy.data.images.load(str(path))
    img.name = name
    if non_color:
        img.colorspace_settings.name = "Non-Color"
    img.pack()
    return img


def build_materials():
    alb, orm, nrm = atlas()
    img = {"albedo": packed_image("v16_mcso_albedo", alb, False), "orm": packed_image("v16_mcso_orm", orm, True), "normal": packed_image("v16_mcso_normal", nrm, True)}
    occ = bpy.data.node_groups.new("glTF Material Output", "ShaderNodeTree")       # the exporter reads occlusion from here
    occ.interface.new_socket("Occlusion", in_out="INPUT", socket_type="NodeSocketFloat")
    mats = {}

    def new(key, name):
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        m.use_backface_culling = True
        mats[key] = m
        return m, m.node_tree, next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")

    def tex(nt, k):
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = img[k]
        return t.outputs["Color"]
    for key, name in (("paint", "McsoClearcoatPaint"), ("trim", "McsoTrim"), ("lit", "McsoLit")):
        m, nt, b = new(key, name)
        base = tex(nt, "albedo")
        nt.links.new(base, b.inputs["Base Color"])
        sep = nt.nodes.new("ShaderNodeSeparateColor")
        nt.links.new(tex(nt, "orm"), sep.inputs["Color"])
        nt.links.new(sep.outputs["Green"], b.inputs["Roughness"])
        nt.links.new(sep.outputs["Blue"], b.inputs["Metallic"])
        g = nt.nodes.new("ShaderNodeGroup")
        g.node_tree = occ
        nt.links.new(sep.outputs["Red"], g.inputs["Occlusion"])
        if key == "lit":
            nt.links.new(base, b.inputs["Emission Color"])
            b.inputs["Emission Strength"].default_value = 1.6
            continue
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nt.links.new(tex(nt, "normal"), nm.inputs["Color"])
        nt.links.new(nm.outputs["Normal"], b.inputs["Normal"])
        if key == "paint":
            b.inputs["Coat Weight"].default_value, b.inputs["Coat Roughness"].default_value = 1.0, 0.03
    for key, name, rgba, ro in (("pane", "McsoTintedPane", (0.020, 0.030, 0.030, 0.35), 0.06), ("lens", "McsoClearLens", (0.30, 0.34, 0.38, 0.14), 0.04)):
        m, nt, b = new(key, name)
        b.inputs["Base Color"].default_value = (*rgba[:3], 1)
        b.inputs["Alpha"].default_value = rgba[3]
        b.inputs["Roughness"].default_value, b.inputs["Metallic"].default_value = ro, 0.0
        m.surface_render_method = "BLENDED"
        m.use_backface_culling = key == "lens"                                     # tinted panes are seen from both sides
    return mats


# =============================================================================
# MESH BUILDER (Godot space)
# =============================================================================

def V(*a):
    return np.array(a, float)


def rot(axis, deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return {"x": np.array([[1, 0, 0], [0, c, -s], [0, s, c]]), "y": np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]]), "z": np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])}[axis]


def newell(p):
    q = np.roll(p, -1, 0)
    return np.array([((p[:, 1] - q[:, 1]) * (p[:, 2] + q[:, 2])).sum(), ((p[:, 2] - q[:, 2]) * (p[:, 0] + q[:, 0])).sum(), ((p[:, 0] - q[:, 0]) * (p[:, 1] + q[:, 1])).sum()])


class Mesh:
    def __init__(self, name, pivot=(0, 0, 0)):
        self.name, self.pivot = name, V(*pivot)
        self.v, self.f, self.uv, self.m, self.mats = [], [], [], [], []
        self.R, self.T = np.eye(3), np.zeros(3)

    def at(self, t=(0, 0, 0), r=None):
        """Places everything emitted from now on."""
        self.R, self.T = np.eye(3) if r is None else r, V(*t)

    def face(self, pts, uvs, mat, facing, double=False):
        """Adds a polygon, turned so that it looks along `facing`. Coincident corners are dropped."""
        p = np.array(pts, float)
        keep = [i for i in range(len(p)) if np.abs(p[i] - p[i - 1]).max() > 1e-6]
        if len(keep) < 3:
            return
        p, uvs = p[keep], [uvs[i] for i in keep]
        n = newell(p)
        if np.linalg.norm(n) < 1e-9:
            return
        if n @ np.array(facing, float) < 0:
            p, uvs = p[::-1], uvs[::-1]
        if mat not in self.mats:
            self.mats.append(mat)
        p = p @ self.R.T + self.T
        n = newell(p)
        behind = p - n / np.linalg.norm(n) * 0.0006                                # apart, or welding would merge the two sides
        for q, w in ((p, uvs), (behind[::-1], uvs[::-1]))[:2 if double else 1]:
            i = len(self.v)
            self.v += list(q)
            self.f.append(list(range(i, i + len(q))))
            self.uv.append([(float(a), float(b)) for a, b in w])
            self.m.append(self.mats.index(mat))

    def sw(self, pts, key, facing, double=False):
        """Polygon in a plain swatch, or planar-mapped into a detail tile of 0.30 m."""
        p = np.array(pts, float)
        ax = int(np.argmax(np.abs(newell(p))))
        q = p[:, ((2, 1), (0, 2), (0, 1))[ax]]
        q = q - q.min(0)
        if key in SWATCH:
            x, y, w, h, size, mat = *SW_AT[key], SWS, SWS, 0.6, SWATCH[key][3]
            pad = 20
        else:
            x, y, w, h, _, _, mat = DECAL[key]
            size, pad = 0.30, 2
        q = q / np.maximum(size, q.max(0))
        self.face(pts, [((x + pad + a * (w - 2 * pad)) / N, 1 - (y + h - pad - b * (h - 2 * pad)) / N) for a, b in q], mat, facing, double)

    def paint(self, pts, region, facing, key="green"):
        """Painted panel: picks its place in the livery from its position on the car."""
        uv = []
        for x, y, z in np.array(pts, float):
            if region == "side":
                left = facing[0] < 0
                u, v = (z + HL if left else HL - z) * PPM, (SIDE_TOP - y) * PPM
                u, v = min(max(u, 1), N - 1), min(max(v, 1), SIDE_H - 1) + (0 if left else SIDE_H)
            elif region == "rear":
                u, v = x * PPM + REAR[2] / 2, (SIDE_TOP - y) * PPM
                u, v = REAR[0] + min(max(u, 1), REAR[2] - 1), REAR[1] + min(max(v, 1), REAR[3] - 1)
            else:
                u, v = (z + HL) * PLAN_PPM, (x + HW) * PLAN_PPM
                u, v = PLAN[0] + min(max(u, 1), PLAN[2] - 1), PLAN[1] + min(max(v, 1), PLAN[3] - 1)
            uv.append((u / N, 1 - v / N))
        self.face(pts, uv, "paint", facing)

    def decal(self, pts, key, facing, double=False):
        """pts: bottom left, bottom right, top right, top left as read."""
        x, y, w, h, _, _, mat = DECAL[key]
        u0, u1, v0, v1 = (x + 1) / N, (x + w - 1) / N, 1 - (y + h - 1) / N, 1 - (y + 1) / N
        self.face(pts, [(u0, v0), (u1, v0), (u1, v1), (u0, v1)], mat, facing, double)

    def clear(self, pts, facing, mat="pane"):
        self.face(pts, [(0.5 + 0.5 * math.cos(2 * PI * i / len(pts)), 0.5 + 0.5 * math.sin(2 * PI * i / len(pts))) for i in range(len(pts))], mat, facing)

    def box(self, lo, hi, key, skip="", keys=None, bevel=0.0):
        """Box by its corners. skip: faces left out, e.g. "-y+x". With a bevel: chamfered on all edges (44 triangles)."""
        lo, hi = np.minimum(lo, hi).astype(float), np.maximum(lo, hi).astype(float)
        keys = keys or {}
        c, h = (lo + hi) / 2, (hi - lo) / 2
        for ax in range(3):
            a, b = [i for i in range(3) if i != ax]
            for s in (-1, 1):
                nm = "-+"[s > 0] + "xyz"[ax]
                if nm in skip:
                    continue
                f = np.zeros(3)
                f[ax] = s
                pts = []
                for u, v in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                    p = c.copy()
                    p[ax] += s * h[ax]
                    p[a] += u * (h[a] - bevel)
                    p[b] += v * (h[b] - bevel)
                    pts.append(p)
                self.sw(pts, keys.get(nm, key), f)
        if not bevel:
            return
        for ax in range(3):                                                        # edges along ax
            a, b = [i for i in range(3) if i != ax]
            for u in (-1, 1):
                for v in (-1, 1):
                    f = np.zeros(3)
                    f[a], f[b] = u, v
                    q = []
                    for t, (da, db) in ((-1, (0, bevel)), (1, (0, bevel)), (1, (bevel, 0)), (-1, (bevel, 0))):
                        p = c.copy()
                        p[ax] += t * (h[ax] - bevel)
                        p[a] += u * (h[a] - da)
                        p[b] += v * (h[b] - db)
                        q.append(p)
                    self.sw(q, key, f)
        for s in np.array(np.meshgrid((-1, 1), (-1, 1), (-1, 1))).T.reshape(-1, 3):
            self.sw([c + s * (h - bevel * (1 - np.eye(3)[i])) for i in range(3)], key, s)

    def loft(self, rings, key, caps=(True, True), closed=True):
        """Skin over cross-sections with equal point counts. key: a name, or key(ring, point)."""
        rings = [np.array(r, float) for r in rings]
        k_of = key if callable(key) else (lambda i, j: key)
        n = len(rings[0])
        for i, (A, B) in enumerate(zip(rings, rings[1:])):
            mid = (A.mean(0) + B.mean(0)) / 2
            for j in range(n if closed else n - 1):
                q = [A[j], A[(j + 1) % n], B[(j + 1) % n], B[j]]
                self.sw(q, k_of(i, j), np.mean(q, 0) - mid)
        if caps[0]:
            self.sw(rings[0], k_of(0, -1), rings[0].mean(0) - rings[1].mean(0))
        if caps[1]:
            self.sw(rings[-1], k_of(len(rings) - 2, -1), rings[-1].mean(0) - rings[-2].mean(0))

    def tube(self, pts, r, key, segs=6, caps=True, closed=False):
        p = [V(*q) for q in pts]
        n, rings, up = len(p), [], None
        for i in range(n):
            a = p[i - 1] if closed or i else p[i]
            b = p[(i + 1) % n] if closed or i < n - 1 else p[i]
            d = (b - a) / np.linalg.norm(b - a)
            if up is None:
                up = np.cross(d, V(0, 1, 0) if abs(d[1]) < 0.9 else V(0, 0, 1))
            up = up - d * (up @ d)
            up /= np.linalg.norm(up)
            w = np.cross(d, up)
            k = 1.0
            if closed or 0 < i < n - 1:
                e, f = p[i] - a, b - p[i]
                k = 1 / max(0.7, math.sqrt(max(0.0, (1 + e @ f / np.linalg.norm(e) / np.linalg.norm(f)) / 2)))
            off = PI / 4 if segs == 4 else 0.0
            rings.append([p[i] + (up * math.cos(t) + w * math.sin(t)) * r * k for t in (off + 2 * PI * j / segs for j in range(segs))])
        self.loft(rings + rings[:1] if closed else rings, key, (caps and not closed,) * 2)

    def lathe(self, prof, segs, key, origin=(0, 0, 0), axis=(1, 0, 0), uv=None):
        """Revolves (t, r) around `axis`. Outward is to the left of the profile direction. key: a name or key(i)."""
        o, d = V(*origin), V(*axis) / np.linalg.norm(axis)
        up = V(0, 1, 0) if abs(d[1]) < 0.9 else V(0, 0, 1)
        up = up - d * (up @ d)
        up /= np.linalg.norm(up)
        w = np.cross(d, up)
        k_of = key if callable(key) else (lambda i: key)
        dirs = [-(up * math.cos(a) + w * math.sin(a)) for a in (2 * PI * j / segs for j in range(segs + 1))]   # first point straight down
        for i, ((t0, r0), (t1, r1)) in enumerate(zip(prof, prof[1:])):
            for j in range(segs):
                e, f = dirs[j], dirs[j + 1]
                q = [o + d * t0 + e * r0, o + d * t0 + f * r0, o + d * t1 + f * r1, o + d * t1 + e * r1]
                out = (e + f) / 2 * (t1 - t0) - d * (r1 - r0)
                k = k_of(i)
                if uv and k in uv:
                    x, y, ww, h, _, _, mat = DECAL[k]
                    va, vb = uv[k][i] if isinstance(uv[k], dict) else uv[k]
                    a = (2 * j / segs) % 1.0                                       # two repeats per turn, read from outside
                    u = [1 - a, 1 - a - 2 / segs]
                    us = [u[0], u[1], u[1], u[0]]
                    vs = [va, va, vb, vb]
                    self.face(q, [((x + 1 + a * (ww - 2)) / N, 1 - (y + 1 + b * (h - 2)) / N) for a, b in zip(us, vs)], mat, out)
                else:
                    self.sw(q, k, out)

    def tris(self):
        return sum(len(f) - 2 for f in self.f)

    def finish(self, mats, root):
        bm = bmesh.new()
        uvl = bm.loops.layers.uv.new("UVMap")
        vs = [bm.verts.new(G2B @ Vector(v - self.pivot)) for v in self.v]
        for idx, uvs, mi in zip(self.f, self.uv, self.m):
            f = bm.faces.new([vs[i] for i in idx])
            f.material_index, f.smooth = mi, True
            for lp, uv in zip(f.loops, uvs):
                lp[uvl].uv = uv
        bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=2e-5)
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
        ob.location = G2B @ Vector(self.pivot)
        ob.parent = root
        bpy.context.scene.collection.objects.link(ob)
        return ob


def rrect(cx, cy, hw, hh, r):
    """Octagonal rounded rectangle in 2D."""
    return [(cx + a, cy + b) for a, b in ((-hw + r, -hh), (hw - r, -hh), (hw, -hh + r), (hw, hh - r), (hw - r, hh), (-hw + r, hh), (-hw, hh - r), (-hw, -hh + r))]


# =============================================================================
# BODY SURFACE: every panel, pane and lamp samples these functions, so that neighbours share their edges
# =============================================================================

half_width = pchip([ZF, -1.95, -1.50, -0.90, 0.0, 1.50, 2.10, ZR], [0.930, 0.968, 0.986, 0.990, 0.990, 0.990, 0.972, 0.925])
belt_y = pchip([ZF, -1.80, ZC, 0.0], [1.065, 1.115, BELT, BELT])
section = pchip([0.30, 0.38, 0.48, 0.60, 0.66, 0.72, 0.86, 0.95, 1.01, 1.05, 1.12], [-0.070, -0.034, -0.018, -0.008, -0.024, -0.022, -0.006, 0.0, 0.002, -0.014, -0.040])
cabin = pchip([BELT, SILL, 1.40, 1.56, HEAD, RAIL], [-0.040, -0.047, -0.078, -0.114, -0.152, -0.186])
roof_mid = pchip([-0.42, -0.05, 0.34, 1.25, 2.30], [1.835, 1.883, TOP, 1.892, 1.850])


def y_of(z, lev):
    return lev if lev <= 1.01 else 1.01 + (lev - 1.01) * (belt_y(z) - 1.01) / (LEVELS[-1] - 1.01)


def body_x(z, y):
    """Half width of the body at height y."""
    if y >= BELT:
        return half_width(z) + cabin(y)
    t = belt_y(z)
    lev = y if y <= 1.01 else 1.01 + (y - 1.01) * (LEVELS[-1] - 1.01) / (t - 1.01)
    r = min(math.hypot(z - a, y - WHEEL_R) for a in (-AXLE, AXLE))
    flare = 0.027 * math.exp(-(max(r - ARCH_R, 0) / 0.050) ** 2) * float(smooth(1.03, 0.90, y))
    return min(half_width(z) + section(min(lev, LEVELS[-1])) + flare, HW)


def round_end(r, n=3.0):
    return (1 - min(abs(r), 1.0) ** n) ** (1 / n)


NOSE_IN = pchip(LEVELS, [0.080, 0.030, 0.0, 0.0, 0.010, 0.018, 0.026, 0.032, 0.042, 0.054, 0.082])


def nose(r, lev, back=0.0):
    """Front fascia. r: -1..1 across, back: metres behind the surface."""
    y = y_of(ZF, lev)
    return V(r * body_x(ZF, y), y, ZF - 0.30 * round_end(r) + NOSE_IN(lev) * (1 - r ** 4) + back)


def gate_z(y):
    return ZR if y <= BELT else ZR - 0.12 * (y - BELT) / (RAIL - BELT)


BUMP = pchip([0.30, 0.38, 0.48, 0.60, 0.66, 0.72, 0.76], [-0.05, 0.035, 0.060, 0.060, 0.052, 0.0, 0.0])


def gate(r, y, out=0.0):
    """Liftgate, tail and rear bumper."""
    z = gate_z(y)
    return V(r * body_x(z, y), y, z + 0.12 * round_end(r, 3.4) + BUMP(y) * (1 - abs(r) ** 7) + out)


ROOF_R = [0.0, 0.28, 0.56, 0.78, 0.91, 0.975, 1.0]
ROOF_R = [-r for r in ROOF_R[:0:-1]] + ROOF_R
# Pillar edges of the cabin as (z at the belt, z at the rail)
POSTS = [(ZC, -0.42), (-0.90, -0.33), (-0.30, -0.05), (0.21, 0.23), (0.335, 0.34), (0.75, 0.74), (1.17, 1.14), (1.30, 1.25), (1.70, 1.64), (2.07, 1.95), (ZR, 2.30)]
OPENINGS = [(1, 3), (4, 6), (7, 9)]                          # columns of POSTS spanned by each side window
ROWS = [BELT, SILL, 1.40, 1.56, HEAD, RAIL]


def post_z(c, y):
    a, b = POSTS[c]
    return a + (b - a) * (y - BELT) / (RAIL - BELT)


def roof_xy(r, z):
    return r * (half_width(z) + cabin(RAIL)), RAIL + (roof_mid(z) - RAIL) * (1 - abs(r) ** 3) ** 0.72


def roof(r, c, down=0.0):
    z = POSTS[c][1]
    x, y = roof_xy(r, z)
    bow = (-0.11 * (1 - r * r) * (1.0, 0.8, 0.35)[c]) if c < 3 else 0.12 * round_end(r, 3.4) * (0.3, 0.7, 1.0)[c - 8] if c > 7 else 0.0
    return V(x, y - down, z + bow)


def hood(r, z):
    """Hood and fender tops between the nose and the cowl, with a raised centre panel and its two creases."""
    v = (z - ZF) / (ZC - ZF)
    edge = belt_y(z)
    x = r * body_x(z, edge - 1e-6)
    zz = z + (nose(r, LEVELS[-1])[2] - ZF) * (1 - v) - 0.17 * (1 - r * r) * v
    crown = (0.030 + 0.030 * v) * (1 - r ** 4) * float(smooth(-0.02, 0.10, v) ** 0.6 if v > 0 else 0.0)
    bulge = 0.020 * float(smooth(0.535, 0.455, abs(r))) * float(smooth(0.0, 0.16, v))
    return V(x, edge + crown + bulge, zz)


def outward(q, y=0.9):
    c = np.mean(q, 0)
    return c - V(0, y, min(max(c[2], -1.6), 1.7))


# =============================================================================
# BODY
# =============================================================================

NOSE_R = [0.0, 0.26, 0.46, 0.535, 0.62, 0.667, 0.80, 0.90, 0.965, 1.0]
NOSE_R = [-r for r in NOSE_R[:0:-1]] + NOSE_R
GATE_R = [0.0, 0.27, 0.54, 0.76, 0.87, 0.945, 0.985, 1.0]
GATE_R = [-r for r in GATE_R[:0:-1]] + GATE_R
ARCH_Z = [-CHORD * math.cos(PI * k / 12) for k in range(13)]
SIDE_Z = [ZF, -2.16, -2.07] + [-AXLE + d for d in ARCH_Z] + [-0.60, -0.15, 0.30, 0.72] + [AXLE + d for d in ARCH_Z] + [2.14, 2.30, ZR]


def arch_y(z):
    d = min(abs(z + AXLE), abs(z - AXLE))
    return WHEEL_R + math.sqrt(ARCH_R ** 2 - d * d) if d < CHORD - 1e-6 else FLOOR_Y


def emit_flanks(b):
    for s in (-1, 1):
        for z0, z1 in zip(SIDE_Z, SIDE_Z[1:]):
            inside = any(abs((z0 + z1) / 2 - a) < CHORD for a in (-AXLE, AXLE))
            low = [max(arch_y(z), FLOOR_Y) if inside else FLOOR_Y for z in (z0, z1)]
            for j in range(len(LEVELS) - 1):
                q = []
                for z, lo, lev in ((z0, low[0], LEVELS[j]), (z1, low[1], LEVELS[j]), (z1, low[1], LEVELS[j + 1]), (z0, low[0], LEVELS[j + 1])):
                    y = max(y_of(z, lev), lo)
                    q.append(V(s * body_x(z, min(y, belt_y(z) - 1e-6)), y, z))
                if j == 0:
                    b.sw(q, "plastic", (s, 0, 0))                                   # black rocker cladding
                else:
                    b.paint(q, "side", (s, 0, 0))
        for axle in (-AXLE, AXLE):                                                  # rolled arch lip, liner and inner wall
            deep = 0.56 if axle < 0 else 0.62
            zs = [axle + d for d in ARCH_Z]
            for z0, z1 in zip(zs, zs[1:]):
                y0, y1 = arch_y(z0), arch_y(z1)
                xa, xb = body_x(z0, y0), body_x(z1, y1)
                f = (0, WHEEL_R - (y0 + y1) / 2, axle - (z0 + z1) / 2)
                b.sw([(s * xa, y0, z0), (s * xb, y1, z1), (s * (xb - 0.035), y1, z1), (s * (xa - 0.035), y0, z0)], "gloss", f)
                b.sw([(s * (xa - 0.035), y0, z0), (s * (xb - 0.035), y1, z1), (s * deep, y1, z1), (s * deep, y0, z0)], "liner", f)
            b.sw([(s * deep, arch_y(z), z) for z in zs], "liner", (s, 0, 0))
            hub = s * (TRACK2 - 0.075)                                              # disc, caliper and axle stub stay with the body
            d = [(hub, WHEEL_R + 0.185 * math.sin(a), axle + 0.185 * math.cos(a)) for a in (2 * PI * k / 20 for k in range(20))]
            x, y, w, h, _, _, mat = DECAL["disc"]
            b.face(d, [((x + w / 2 + 43 * math.cos(a)) / N, 1 - (y + h / 2 + 43 * math.sin(a)) / N) for a in (2 * PI * k / 20 for k in range(20))], mat, (s, 0, 0))
            ring = []
            for a in (-50, -20, 10, 40):                                            # caliper behind the axle on the front, ahead of it on the rear
                t = math.radians(a + 8) if axle < 0 else PI - math.radians(a + 8)
                c, e = math.cos(t), math.sin(t)
                ring.append([(hub + s * dx, WHEEL_R + rr * e, axle + rr * c) for dx, rr in ((-0.03, 0.125), (0.030, 0.125), (0.034, 0.165), (0.026, 0.205), (-0.03, 0.205))])
            b.loft(ring, "caliper")


def emit_nose(b):
    def cell(j, k, back=0.0):
        r0, r1 = NOSE_R[k], NOSE_R[k + 1]
        return [nose(r0, LEVELS[j], back), nose(r1, LEVELS[j], back), nose(r1, LEVELS[j + 1], back), nose(r0, LEVELS[j + 1], back)]

    def span(a, c, j0, j1):
        return {(j, k) for j in range(j0, j1) for k in range(len(NOSE_R) - 1) if a - 1e-6 <= NOSE_R[k] and NOSE_R[k + 1] <= c + 1e-6}

    def pocket(cells, depth, back_key, wall_key):
        """Removes cells from the skin and sets them back behind a wall."""
        for j, k in cells:
            f = cell(j, k)
            g = cell(j, k, depth)
            b.sw(g, back_key, (0, 0, -1))
            mid = np.mean(f, 0)
            for (dj, dk), (p, q) in {(-1, 0): (0, 1), (0, 1): (1, 2), (1, 0): (2, 3), (0, -1): (3, 0)}.items():
                if (j + dj, k + dk) not in cells:
                    b.sw([f[p], f[q], g[q], g[p]], wall_key, mid - (f[p] + f[q]) / 2)
    grille = span(-0.62, 0.62, 5, 9)
    intake = span(-0.535, 0.535, 2, 3)
    lamps = span(0.667, 0.965, 5, 8) | span(-0.965, -0.667, 5, 8)
    pocket(grille, 0.055, "mesh", "gloss")
    pocket(intake, 0.060, "mesh", "plastic")
    pocket(lamps, 0.075, "gloss", "gloss")
    for j in range(len(LEVELS) - 1):
        for k in range(len(NOSE_R) - 1):
            if (j, k) in grille | intake | lamps:
                continue
            q = cell(j, k)
            mid = abs(NOSE_R[k] + NOSE_R[k + 1]) / 2
            key = "silver" if j == 0 and mid < 0.5 else "plastic" if j < 2 or (j == 2 and mid < 0.9) else "gloss" if 5 <= j < 9 and 0.62 < mid < 0.667 else "green"
            if key == "green" and mid > 0.667:
                b.paint(q, "side", outward(q, 0.7))                                 # the stripes run on around the corner
            else:
                b.sw(q, key, outward(q, 0.7))
    # Grille: gloss black frame, five bars with the middle pair in chrome, gold cross badge
    for y, t, key in ((0.752, 0.011, "gloss"), (0.806, 0.011, "gloss"), (0.866, 0.016, "chrome"), (0.926, 0.011, "gloss"), (0.980, 0.011, "gloss")):
        rings = []
        for r in (-0.617, -0.46, -0.26, 0.0, 0.26, 0.46, 0.617):
            p = nose(r, y, 0.0)
            rings.append([p + V(0, -t, 0.046), p + V(0, -t, 0.006), p + V(0, 0, -0.004), p + V(0, t, 0.006), p + V(0, t, 0.046)])
        b.loft(rings, key, (False, False), closed=False)
    c = nose(0, 0.866, -0.016)
    badge = [(-0.085, -0.014), (-0.030, -0.014), (-0.026, -0.030), (0.034, -0.030), (0.030, -0.014), (0.085, -0.014), (0.077, 0.014), (0.022, 0.014), (0.018, 0.030), (-0.042, 0.030), (-0.038, 0.014), (-0.093, 0.014)]
    for p in (badge[1:5] + badge[7:11], [badge[0], badge[1], badge[10], badge[11]], [badge[4], badge[5], badge[6], badge[7]]):
        b.sw([c + V(x, y, 0) for x, y in p], "gold", (0, 0, -1))
    b.loft([[c + V(x, y, z) for x, y in badge] for z in (0.0, 0.014)], "chrome", (False, False))
    # Lamps: two stacked projectors inside a C of daytime LEDs, behind a clear cover that carries on the body surface
    for s in (-1, 1):
        for lev in (0.775, 0.895):
            o = nose(s * 0.775, lev, 0.060)
            b.lathe([(0.0, 0.046), (0.038, 0.050), (0.040, 0.043), (0.026, 0.036)], 10, lambda i: ("gloss", "chrome", "chrome")[i], o, (0, 0, -1))
            b.lathe([(0.024, 0.036), (0.042, 0.026), (0.048, 0.0)], 10, "led_white", o, (0, 0, -1))
        drl = [nose(s * r, lev, 0.022) for r, lev in ((0.690, 0.935), (0.80, 0.936), (0.90, 0.934), (0.938, 0.915), (0.945, 0.835), (0.938, 0.755), (0.90, 0.738), (0.80, 0.736), (0.690, 0.737))]
        b.tube(drl, 0.0095, "led_white", 4)
        b.box(nose(s * 0.885, 0.79, 0.055) - V(0.020, 0.045, 0), nose(s * 0.885, 0.79, 0.055) + V(0.020, 0.135, 0.02), "amberlens", skip="+z")
        for j, k in lamps:
            if NOSE_R[k] * s > 0:
                q = cell(j, k, -0.001)
                b.clear(q, outward(q, 0.7), "lens")
    for s in (-1, 1):                                                               # fog lamps, tow hooks
        o = nose(s * 0.73, 0.54, 0.004)
        b.lathe([(0.0, 0.040), (0.014, 0.038), (0.008, 0.030), (0.014, 0.0)], 10, lambda i: ("gloss", "chrome", "led_dim")[i], o, (0, 0, -1))
        h = nose(s * 0.40, 0.43, 0.01)
        b.tube([h + V(-0.03, 0, 0.02), h + V(-0.03, 0, -0.035), h + V(0.03, 0, -0.035), h + V(0.03, 0, 0.02)], 0.010, "iron", 5, caps=False)


def emit_hood_and_roof(b):
    zs = [z for z in SIDE_Z if z <= ZC + 1e-6]
    zs = zs[:5] + zs[5:-1:2] + [zs[-1]] if (len(zs) - 6) % 2 else zs
    pts = [[hood(r, z) for r in NOSE_R] for z in zs]
    pts[0] = [nose(r, LEVELS[-1]) for r in NOSE_R]
    for A, B in zip(pts, pts[1:]):
        for k in range(len(NOSE_R) - 1):
            b.paint([A[k], A[k + 1], B[k + 1], B[k]], "plan", (0, 1, -0.2))
    # Cowl panel, windshield with its black border, wipers
    base = [windshield(r, 0.0) for r in ROOF_R]
    for k in range(len(ROOF_R) - 1):
        r0, r1 = ROOF_R[k], ROOF_R[k + 1]
        a0, a1 = (hood(r, ZC) + V(0, -0.006, -0.02) for r in (r0, r1))
        b.sw([a0, a1, base[k + 1], base[k]], "plastic", (0, 1, -0.3))
    vs = [0.0, 0.07, 0.38, 0.68, 0.94, 1.0]
    rs = [-1.0, -0.955] + ROOF_R[3:-3] + [0.955, 1.0]
    for i in range(5):
        for k in range(len(rs) - 1):
            q = [windshield(rs[k], vs[i]), windshield(rs[k + 1], vs[i]), windshield(rs[k + 1], vs[i + 1]), windshield(rs[k], vs[i + 1])]
            if i in (0, 4) or k in (0, len(rs) - 2):
                b.sw(q, "gloss", (0, 0.6, -1), double=True)
            else:
                b.clear(q, (0, 0.6, -1))
    for r0, r1, v in ((-0.72, -0.06, 0.085), (0.08, 0.76, 0.085)):
        b.tube([windshield(r0 + (r1 - r0) * t, v + 0.05 * t) + V(0, 0.010, -0.012) for t in (0, 0.5, 1)], 0.0065, "plastic", 4)
        b.tube([windshield(r0 + (r1 - r0) * 0.5, v + 0.025) + V(0, 0.014, -0.016), windshield(r1 - 0.02, 0.0) + V(0, 0.012, -0.02)], 0.008, "plastic", 4)
    # Roof
    for c in range(len(POSTS) - 1):
        for k in range(len(ROOF_R) - 1):
            r0, r1 = ROOF_R[k], ROOF_R[k + 1]
            b.paint([roof(r0, c), roof(r1, c), roof(r1, c + 1), roof(r0, c + 1)], "plan", (0.4 * (r0 + r1), 1, 0))
    # Spoiler: covers the joint between roof and liftgate
    last = len(POSTS) - 1
    rings = []
    for r in (-0.97, -0.90, -0.60, -0.28, 0.0, 0.28, 0.60, 0.90, 0.97):
        p = roof(r, last)
        k = 0.55 if abs(r) > 0.95 else 1.0
        rings.append([p + V(0, 0.003, -0.05), p + V(0, 0.005, 0.02), p + V(0, -0.006, 0.105 * k), p + V(0, -0.026, 0.110 * k), p + V(0, -0.050, 0.02)])
    b.loft(rings, lambda i, j: "gloss" if j in (2, 3) else "green")
    p = roof(0, last)
    b.sw([p + V(-0.20, -0.0225, 0.1115), p + V(0.20, -0.0225, 0.1115), p + V(0.20, -0.0095, 0.1080), p + V(-0.20, -0.0095, 0.1080)], "redlens", (0, 0, 1))


def windshield(r, v):
    """v: 0 at the cowl, 1 at the roof."""
    a = hood(r, ZC) + V(0, -0.012, 0.045 * (1 - r ** 4)) * (1 - r ** 8)
    c = roof(r, 0)
    p = a + (c - a) * v
    w = 4 * v * (1 - v)
    return p + V(0, 0.55, -0.83) * 0.022 * w * (1 - r ** 4)


def cabin_pt(s, c, y, inset=0.0):
    z = post_z(c, y)
    return V(s * (half_width(z) + cabin(y) - inset), y, z)


def emit_cabin(b):
    for s in (-1, 1):
        f = (s, 0.25, 0)
        for c in range(len(POSTS) - 1):
            opening = any(a <= c < e for a, e in OPENINGS)
            for j in range(len(ROWS) - 1):
                q = [cabin_pt(s, c, ROWS[j]), cabin_pt(s, c + 1, ROWS[j]), cabin_pt(s, c + 1, ROWS[j + 1]), cabin_pt(s, c, ROWS[j + 1])]
                if opening and 1 <= j < 4:
                    b.clear([cabin_pt(s, c, ROWS[j], 0.013), cabin_pt(s, c + 1, ROWS[j], 0.013), cabin_pt(s, c + 1, ROWS[j + 1], 0.013), cabin_pt(s, c, ROWS[j + 1], 0.013)], f)
                    continue
                if c in (3, 6) and 1 <= j < 4:
                    b.sw(q, "gloss", f)                                              # B and C pillars
                else:
                    b.paint(q, "side", f)
                if j:                                                                # trim on the inside of the posts
                    b.sw([p - V(s * 0.040, 0, 0) for p in q], "headliner", (-s, 0, 0))
        for a, e in OPENINGS:                                                       # black reveal around each pane, and a raised frame
            loop = [(c, SILL) for c in range(a, e + 1)] + [(e, y) for y in ROWS[2:5]] + [(c, HEAD) for c in range(e - 1, a - 1, -1)] + [(a, y) for y in ROWS[3:1:-1]]
            mid = np.mean([cabin_pt(s, c, y) for c, y in loop], 0)
            for (c0, y0), (c1, y1) in zip(loop, loop[1:] + loop[:1]):
                p, q = cabin_pt(s, c0, y0), cabin_pt(s, c1, y1)
                b.sw([p + V(s * 0.003, 0, 0), q + V(s * 0.003, 0, 0), cabin_pt(s, c1, y1, 0.016), cabin_pt(s, c0, y0, 0.016)], "gloss", mid - (p + q) / 2)
                o = [w + (w - mid) * V(0, 0.045, 0.020) / max(abs(w - mid)[1:].max(), 0.1) * 0.55 for w in (p, q)]
                b.sw([p + V(s * 0.003, 0, 0), q + V(s * 0.003, 0, 0), o[1] + V(s * 0.003, 0, 0), o[0] + V(s * 0.003, 0, 0)], "gloss", f)
        # Belt moulding: hides the joint between doors and cabin
        zs = [ZC + 0.02, -0.60, -0.15, 0.30, 0.72, 1.20, 1.70, 2.14, ZR - 0.02]
        b.loft([[V(s * (body_x(z, y) + d), y, z) for y, d in ((1.190, -0.004), (1.193, 0.007), (1.208, 0.009), (1.222, 0.005), (1.224, -0.004))] for z in zs], "gloss", closed=False, caps=(False, False))
        # Running board on two brackets
        rings = []
        for z, k in ((-0.99, 0.5), (-0.94, 1.0), (0.0, 1.0), (0.94, 1.0), (0.99, 0.5)):
            x0, x1 = 0.90, 0.90 + 0.105 * k
            rings.append([(s * x0, 0.335, z), (s * (x1 - 0.015), 0.325, z), (s * x1, 0.340, z), (s * x1, 0.362, z), (s * (x1 - 0.012), 0.374, z), (s * x0, 0.376, z)])
        b.loft(rings, lambda i, j: "rubber" if j == 4 else "plastic")
        for z in (-0.55, 0.55):
            b.box((s * 0.70, 0.315, z - 0.025), (s * 0.93, 0.345, z + 0.025), "iron", skip="-x+x")
        # Handles: body-colour pulls standing off their finger cups
        for zh in (0.145, 1.10):
            x = body_x(zh, 1.112)
            rings = []
            for dz, off, k in ((-0.085, -0.004, 0.6), (-0.060, 0.016, 1.0), (0.060, 0.018, 1.0), (0.085, -0.004, 0.6)):
                rings.append([(s * (x + off - 0.006), 1.112 - 0.013 * k, zh + dz), (s * (x + off + 0.006), 1.112 - 0.008 * k, zh + dz), (s * (x + off + 0.006), 1.112 + 0.008 * k, zh + dz), (s * (x + off - 0.006), 1.112 + 0.013 * k, zh + dz)])
            b.loft(rings, "green")
        emit_mirror(b, s)


def emit_mirror(b, s):
    """Folding power mirror: tapered shell, flat reflector, repeater and arm."""
    c = V(s * 1.105, 1.330, -0.800)
    rings = []
    for dz, kx, ky, dx in ((-0.105, 0.35, 0.35, -0.012), (-0.085, 0.72, 0.72, -0.006), (-0.045, 0.94, 0.95, 0.0), (0.010, 1.0, 1.0, 0.0), (0.045, 0.97, 0.97, 0.0)):
        rings.append([(c[0] + s * dx + x, c[1] + y, c[2] + dz) for x, y in rrect(0, 0, 0.118 * kx, 0.108 * ky, 0.040 * ky)])
    b.loft(rings, lambda i, j: "gloss" if i == 3 or j in (0, 1, 7) else "green", (True, False))
    rim, inner = rings[-1], [(c[0] + x, c[1] + y, c[2] + 0.036) for x, y in rrect(0, 0, 0.102, 0.092, 0.034)]
    for k in range(8):
        b.sw([rim[k], rim[(k + 1) % 8], inner[(k + 1) % 8], inner[k]], "gloss", (0, 0, 1))
    b.sw(inner, "chrome", (0, 0, 1))
    b.box((c[0] + s * 0.070, c[1] + 0.028, c[2] - 0.075), (c[0] + s * 0.116, c[1] + 0.040, c[2] - 0.020), "led_amber")
    b.loft([[(s * x, y + dy, z + dz) for dy, dz in ((-0.016, -0.03), (-0.016, 0.03), (0.016, 0.025), (0.016, -0.025))] for x, y, z in ((0.925, 1.236, -0.80), (1.02, 1.240, -0.80), (1.07, 1.262, -0.795))], "gloss", (False, True))


def emit_tail(b):
    ys = [y for y in LEVELS[:-1]] + [BELT]
    plate = {(5 + j, k) for j in (1, 2) for k in range(len(GATE_R) - 1) if abs(GATE_R[k] + GATE_R[k + 1]) < 0.30}
    for j in range(len(ys) - 1):
        for k in range(len(GATE_R) - 1):
            r0, r1 = GATE_R[k], GATE_R[k + 1]
            q = [gate(r0, ys[j]), gate(r1, ys[j]), gate(r1, ys[j + 1]), gate(r0, ys[j + 1])]
            if (j, k) in plate:                                                     # recessed plate well
                g = [p + V(0, 0, -0.040) for p in q]
                b.sw(g, "plastic", (0, 0, 1))
                mid = np.mean(q, 0)
                for (dj, dk), (p, t) in {(-1, 0): (0, 1), (0, 1): (1, 2), (1, 0): (2, 3), (0, -1): (3, 0)}.items():
                    if (j + dj, k + dk) not in plate:
                        b.sw([q[p], q[t], g[t], g[p]], "gloss", mid - (q[p] + q[t]) / 2)
                continue
            if j < 2 or j == 4:
                b.sw(q, "plastic", outward(q, 0.75))                                 # lower valance and bumper step pad
            else:
                b.paint(q, "rear", outward(q, 0.9))
    z = gate(0, 0.93)[2] - 0.036
    b.decal([(-0.152, 0.872, z), (0.152, 0.872, z), (0.152, 1.000, z), (-0.152, 1.000, z)], "plate", (0, 0, 1))
    zt = gate(0, 1.01)[2]
    b.box((-0.20, 1.006, zt - 0.03), (0.20, 1.028, zt + 0.018), "chrome", skip="-z", bevel=0.004)
    for s in (-1, 1):
        b.sw([(s * 0.06, 1.0055, zt - 0.03), (s * 0.13, 1.0055, zt - 0.03), (s * 0.13, 1.0055, zt), (s * 0.06, 1.0055, zt)], "led_white", (0, -1, 0))
    # Liftgate pane and its frame
    top = [roof(r, len(POSTS) - 1) for r in GATE_R]

    def pt(k, j, d=0.0):
        y = ROWS[j]
        lift = (top[k][1] - RAIL) * (0, 0, 0.28, 0.58, 0.84, 1)[j]
        p = gate(GATE_R[k], y, d)
        p[1] += lift
        return p if j < 5 else top[k] + V(0, 0, d)
    n = len(GATE_R) - 1
    for j in range(len(ROWS) - 1):
        for k in range(n):
            q = [pt(k, j), pt(k + 1, j), pt(k + 1, j + 1), pt(k, j + 1)]
            if 1 <= j < 4 and 3 <= k < n - 3:
                b.clear([p - V(0, 0, 0.012) for p in q], (0, 0.2, 1))
            elif 0 < j and 2 <= k < n - 2:
                b.sw(q, "gloss", (0, 0.2, 1))
            else:
                b.paint(q, "rear", outward(q, 1.0))
            if not (1 <= j < 4 and 3 <= k < n - 3):
                b.sw([p * V(0.97, 1, 1) - V(0, 0, 0.04) for p in q], "headliner", (0, 0, -1))
    # Smoked LED tail lamps wrapped around the corners
    for s in (-1, 1):
        rs, yy = (0.80, 0.90, 0.965, 1.0), (0.88, 1.00, 1.12, 1.20, 1.34)

        def lamp(i, j, d):
            p = gate(s * rs[i], yy[j]) if i < 3 else None
            if p is None:                                                           # last column turns onto the flank
                zz = gate_z(yy[j]) - 0.06
                p = V(s * body_x(zz, yy[j]), yy[j], zz)
            nrm = V(s * (0.15, 0.45, 0.85, 1.0)[i], 0, (1.0, 0.9, 0.5, 0.0)[i])
            return p + nrm / np.linalg.norm(nrm) * d
        x0, y0, w, h, _, _, mat = DECAL["taillamp"]
        for i in range(3):
            for j in range(4):
                uv = [((x0 + 1 + (w - 2) * (i + a) / 3) / N, 1 - (y0 + h - 1 - (h - 2) * (yy[j + c] - yy[0]) / (yy[-1] - yy[0])) / N) for a, c in ((0, 0), (1, 0), (1, 1), (0, 1))]
                q = [lamp(i + a, j + c, 0.014) for a, c in ((0, 0), (1, 0), (1, 1), (0, 1))]
                b.face(q, uv, mat, outward(q, 1.1))
        edge = [(i, 0) for i in range(4)] + [(3, j) for j in range(1, 5)] + [(i, 4) for i in (2, 1, 0)] + [(0, j) for j in (3, 2, 1)]
        mid = np.mean([lamp(i, j, 0) for i, j in edge], 0)
        for (i0, j0), (i1, j1) in zip(edge, edge[1:] + edge[:1]):
            q = [lamp(i0, j0, -0.002), lamp(i1, j1, -0.002), lamp(i1, j1, 0.014), lamp(i0, j0, 0.014)]
            b.sw(q, "gloss", np.mean(q, 0) - mid)
        for r0, r1 in ((0.72, 0.80), (0.80, 0.88)):                                 # reflectors let into the bumper skin
            q = [gate(s * a, y, 0.004) for a, y in ((r0, 0.528), (r1, 0.528), (r1, 0.556), (r0, 0.556))]
            b.sw(q, "redlens", outward(q, 0.54))
    # Wiper, handle, hitch receiver, exhaust
    w0 = pt(n // 2, 1) + V(0.0, 0.0, 0.016)
    b.lathe([(0.0, 0.024), (0.022, 0.018), (0.024, 0.0)], 8, "plastic", w0 - V(0, 0, 0.018), (0, 0.25, 1))
    b.tube([w0 + V(0, 0.006, 0.006), w0 + V(0.16, 0.060, -0.002), w0 + V(0.34, 0.090, -0.020)], 0.0070, "plastic", 4)
    b.tube([(-0.085, 0.395, 2.48), (-0.085, 0.395, 2.56)], 0.030, "iron", 4, caps=False)
    b.box((-0.045, 0.335, 2.44), (0.045, 0.425, HL), "powder", skip="-z+z")
    rim, bore = ([(a * k, 0.380 + c * k, HL) for a, c in ((-1, -1), (1, -1), (1, 1), (-1, 1))] for k in (0.045, 0.031))
    for k in range(4):                                                              # receiver tube, open to the rear
        q = [rim[k], rim[(k + 1) % 4], bore[(k + 1) % 4], bore[k]]
        b.sw(q, "iron", (0, 0, 1))
    b.sw([(x, y, HL - 0.001) for x, y, _ in bore], "liner", (0, 0, 1))
    b.box((-0.26, 0.335, 2.38), (0.26, 0.385, 2.45), "iron", bevel=0.008)
    b.lathe([(0.0, 0.036), (0.16, 0.036), (0.16, 0.029), (0.06, 0.029)], 10, lambda i: ("steel", "chrome", "liner")[i], (0.62, 0.315, 2.34), (0, 0, 1))


def emit_underside(b):
    y = FLOOR_Y
    b.sw([(-0.56, y, -2.36), (0.56, y, -2.36), (0.56, y, 2.44), (-0.56, y, 2.44)], "liner", (0, -1, 0))
    for s in (-1, 1):
        for z0, z1 in ((ZC, AXLE - CHORD), (AXLE + CHORD, 2.44), (-2.30, -AXLE - CHORD)):
            b.sw([(s * 0.56, y, z0), (s * 0.935, y, z0), (s * 0.935, y, z1), (s * 0.56, y, z1)], "liner", (0, -1, 0))
        b.box((s * 0.46 - 0.05, 0.235, -2.20), (s * 0.46 + 0.05, 0.305, 2.30), "iron", skip="+y")   # frame rails
        for axle in (-AXLE, AXLE):
            b.tube([(s * 0.30, WHEEL_R - 0.02, axle), (s * 0.79, WHEEL_R, axle)], 0.034, "iron", 6, caps=False)
    b.lathe([(-0.14, 0.0), (-0.12, 0.10), (0.0, 0.135), (0.12, 0.10), (0.14, 0.0)], 8, "iron", (0, 0.36, AXLE), (0, 0, 1))


def emit_roof_gear(b):
    """Spotlight on the driver's A pillar, shark fin and two whip antennas."""
    p = cabin_pt(-1, 0, 1.335) + V(-0.012, 0, 0.03)
    c = p + V(-0.075, 0.045, -0.060)
    b.tube([p + V(0.09, -0.02, 0.05), p, c + V(0, -0.050, 0.02)], 0.011, "chrome", 6)
    b.lathe([(-0.070, 0.0), (-0.066, 0.030), (-0.035, 0.062), (0.015, 0.076), (0.040, 0.078), (0.044, 0.070)], 12, lambda i: "gloss" if i < 3 else "chrome", c, (-0.10, 0.02, -1))
    b.lathe([(0.040, 0.070), (0.048, 0.040), (0.050, 0.0)], 12, "led_dim", c, (-0.10, 0.02, -1))
    z = 1.72
    y = roof_mid(z) - 0.004
    fin = [(z - 0.11, 0.0, 0.030), (z - 0.05, 0.028, 0.026), (z + 0.03, 0.062, 0.014), (z + 0.075, 0.066, 0.008), (z + 0.095, 0.0, 0.024)]
    b.loft([[(-w, y, zz), (-w * 0.45, y + h + 0.002, zz), (w * 0.45, y + h + 0.002, zz), (w, y, zz)] for zz, h, w in fin], "gloss")
    for x, h in ((-0.40, 0.34), (0.40, 0.26)):
        zz = 1.90
        y = float(roof(x / 0.75, 8)[1]) - 0.010
        b.lathe([(0.0, 0.026), (0.022, 0.022), (0.050, 0.008), (0.050, 0.0)], 8, lambda i: "chrome" if i == 1 else "gloss", (x, y, zz), (0, 1, 0))
        b.tube([(x, y + 0.045, zz), (x, y + 0.12, zz)], 0.0065, "gloss", 5)
        b.tube([(x, y + 0.12, zz), (x, y + h * 0.6, zz + 0.012), (x, y + h, zz + 0.035)], 0.0030, "powder", 4)


# =============================================================================
# PATROL INTERIOR
# =============================================================================

FL = 0.46


def emit_seat(b, cx):
    """Police bucket: bolstered cushion, reclined back, headrest."""
    def sec(y, z, hw, hd, bol, tilt):
        """Plan section with side bolsters reaching forward (-z)."""
        c, s = math.cos(tilt), math.sin(tilt)
        q = [(-hw, hd), (hw, hd), (hw, -hd - bol), (hw * 0.72, -hd - bol), (hw * 0.58, -hd), (-hw * 0.58, -hd), (-hw * 0.72, -hd - bol), (-hw, -hd - bol)]
        return [(cx + x, y - dz * s, z + dz * c) for x, dz in q]
    b.box((cx - 0.20, FL, -0.24), (cx + 0.20, 0.57, 0.20), "powder", skip="-y+y")
    rings = []
    for z, hw, top, bol in ((-0.315, 0.20, 0.665, 0.0), (-0.285, 0.245, 0.700, 0.018), (-0.10, 0.255, 0.712, 0.035), (0.14, 0.250, 0.700, 0.035), (0.20, 0.24, 0.69, 0.02)):
        rings.append([(cx - hw, 0.57, z), (cx + hw, 0.57, z), (cx + hw, top + bol, z), (cx + hw * 0.74, top + bol, z), (cx + hw * 0.60, top, z), (cx - hw * 0.60, top, z), (cx - hw * 0.74, top + bol, z), (cx - hw, top + bol, z)])
    b.loft(rings, lambda i, j: "vinyl" if j in (4, 3, 5) else "dash")
    back = []
    for y, z, hw, hd, bol in ((0.66, 0.160, 0.235, 0.045, 0.03), (0.80, 0.185, 0.255, 0.055, 0.050), (1.02, 0.225, 0.262, 0.050, 0.055), (1.20, 0.258, 0.235, 0.040, 0.030), (1.27, 0.270, 0.175, 0.030, 0.0)):
        back.append(sec(y, z, hw, hd, bol, 0.16))
    b.loft(back, lambda i, j: "vinyl" if j in (4, 3, 5) else "dash")
    for s in (-1, 1):
        b.tube([(cx + s * 0.055, 1.25, 0.268), (cx + s * 0.055, 1.35, 0.284)], 0.007, "steel", 4, caps=False)
    b.loft([[(cx + x, y, 0.288 + (y - 1.33) * 0.15 + z) for x, z in rrect(0, 0, 0.125 * k, 0.045 * k, 0.022 * k)] for y, k in ((1.325, 0.80), (1.350, 1.0), (1.440, 1.0), (1.470, 0.72))], "dash")


def emit_interior(b):
    # Floor, side cards, ceiling
    b.sw([(-0.90, FL, -1.06), (0.90, FL, -1.06), (0.90, FL, 1.05), (-0.90, FL, 1.05)], "carpet", (0, 1, 0))
    b.sw([(-0.62, FL, 1.05), (0.62, FL, 1.05), (0.62, FL, 2.44), (-0.62, FL, 2.44)], "carpet", (0, 1, 0))
    b.sw([(-0.90, FL, -1.06), (0.90, FL, -1.06), (0.90, 1.16, -1.06), (-0.90, 1.16, -1.06)], "liner", (0, 0, 1))
    b.sw([(-0.86, FL, 2.43), (0.86, FL, 2.43), (0.86, SILL, 2.43), (-0.86, SILL, 2.43)], "panel", (0, 0, -1))
    for s in (-1, 1):
        for z0, z1 in ((-1.04, 0.27), (0.27, 1.05)):
            a = [(s * 0.900, FL, z0), (s * 0.900, FL, z1), (s * 0.895, 0.86, z1), (s * 0.895, 0.86, z0)]
            b.sw(a, "panel", (-s, 0, 0))
            b.sw([(s * 0.895, 0.86, z0), (s * 0.895, 0.86, z1), (s * 0.915, 1.222, z1), (s * 0.915, 1.222, z0)], "dash", (-s, 0.1, 0))
            b.box((s * 0.83, 0.86, z0 + 0.20), (s * 0.90, 0.915, z1 - 0.28), "dash", skip=("-+"[s > 0] + "x"), bevel=0.010)
        b.sw([(s * 0.62, FL, 1.05), (s * 0.62, FL, 2.44), (s * 0.62, 0.90, 2.44), (s * 0.62, 0.90, 1.05)], "panel", (-s, 0, 0))
        b.sw([(s * 0.62, 0.90, 1.05), (s * 0.90, 0.90, 1.05), (s * 0.88, 0.90, 2.40), (s * 0.62, 0.90, 2.40)], "panel", (0, 1, 0))
        b.sw([(s * 0.90, 0.90, 1.05), (s * 0.915, 1.222, 1.05), (s * 0.89, 1.222, 2.38), (s * 0.88, 0.90, 2.40)], "panel", (-s, 0, 0))
        b.sw([(s * 0.62, FL, 1.05), (s * 0.90, FL, 1.05), (s * 0.90, 0.90, 1.05), (s * 0.62, 0.90, 1.05)], "panel", (0, 0, -1))
    cols = (0, 2, 4, 7, 10)
    for c0, c1 in zip(cols, cols[1:]):
        for r0, r1 in ((-0.97, -0.5), (-0.5, 0.0), (0.0, 0.5), (0.5, 0.97)):
            b.sw([roof(r, c, 0.035) for r, c in ((r0, c0), (r1, c0), (r1, c1), (r0, c1))], "headliner", (0, -1, 0))
    b.box((-0.11, 1.755, -0.37), (0.11, 1.80, -0.20), "dash", skip="+y", keys={"-y": "panel"})
    b.box((-0.125, 1.66, -0.478), (0.125, 1.73, -0.455), "gloss", bevel=0.008, keys={"+z": "chrome"})          # mirror
    for s in (-1, 1):                                                                # sun visors
        b.box((s * 0.17, 1.735, -0.44), (s * 0.62, 1.752, -0.27), "headliner", bevel=0.006)
    for r0, r1 in zip(ROOF_R[1:-1], ROOF_R[2:-1]):                                    # defroster shelf between dash and windshield
        p, q = windshield(r0, 0.03) - V(0, 0.012, 0), windshield(r1, 0.03) - V(0, 0.012, 0)
        b.sw([p, q, (r1 * 0.90, 1.163, -1.045), (r0 * 0.90, 1.163, -1.045)], "dash", (0, 1, 0.5))
    # Dash: a swept pad with a dropped knee panel
    prof = [(-1.05, 0.62), (-0.84, 0.62), (-0.73, 0.74), (-0.66, 0.93), (-0.650, 1.055), (-0.690, 1.115), (-0.80, 1.150), (-1.05, 1.165)]
    rings = []
    for x, k in ((-0.895, 0.06), (-0.84, 0.01), (-0.42, 0.0), (-0.16, -0.015), (0.16, -0.015), (0.42, 0.0), (0.84, 0.01), (0.895, 0.06)):
        rings.append([(x, y, z if z < -1.0 else z - k) for z, y in prof])
    b.loft(rings, lambda i, j: "panel" if j in (1, 2) else "dash")
    b.loft([[(-0.42 + x, y, z) for z, y in ((-0.80, 1.14), (-0.655, 1.10), (-0.640, 1.16 + h), (-0.80, 1.155 + h))] for x, h in ((-0.20, 0.0), (-0.15, 0.030), (0.15, 0.030), (0.20, 0.0))], "dash")
    b.decal([(-0.57, 1.075, -0.640), (-0.27, 1.075, -0.640), (-0.27, 1.175, -0.6365), (-0.57, 1.175, -0.6365)], "cluster", (0, 0, 1))
    for x in (-0.80, -0.16, 0.16, 0.80):                                             # air vents
        b.box((x - 0.055, 1.010, -0.665), (x + 0.055, 1.060, -0.633), "gloss", skip="-z", keys={"+z": "mesh"})
    # Steering wheel, column, pedals
    c, Rw = V(-0.42, 1.045, -0.475), rot("x", -24)
    b.at(c, Rw)
    b.tube([(0.185 * math.sin(a), 0.185 * math.cos(a), 0) for a in (2 * PI * k / 16 for k in range(16))], 0.0155, "dash", 5, closed=True)
    b.loft([[(x, y, z) for x, y in rrect(0, -0.005, 0.070 * k, 0.055 * k, 0.022 * k)] for z, k in ((-0.045, 0.8), (-0.005, 1.0), (0.010, 0.72))], "dash")
    for a in (90, -90, 180):
        t = math.radians(a)
        b.tube([(0.055 * math.sin(t), 0.050 * math.cos(t), -0.014), (0.180 * math.sin(t), 0.180 * math.cos(t), -0.002)], 0.016, "silver", 4, caps=False)
    b.tube([(0, 0, -0.04), (0, 0, -0.24)], 0.036, "dash", 6, caps=False)
    b.at()
    b.tube([(-0.36, 1.03, -0.53), (-0.20, 1.06, -0.52)], 0.007, "dash", 4)             # column shifter
    for x in (-0.47, -0.33):
        b.box((x - 0.035, 0.56, -0.86), (x + 0.035, 0.64, -0.835), "rubber", bevel=0.006)
    # Equipment console with radio head, siren switches, cup holders
    b.loft([[(-0.135, FL, z), (0.135, FL, z), (0.135, y, z), (0.120, y + 0.014, z), (-0.120, y + 0.014, z), (-0.135, y, z)] for z, y in ((-0.72, 0.92), (-0.60, 0.90), (-0.42, 0.765), (0.20, 0.755), (0.24, 0.74))], "powder")

    def slope(x0, x1, t0, t1, key, lift=0.018):
        a, d = V(0, 0.765, -0.42), V(0, 0.135, -0.18)
        b.decal([a + d * t + V(x, lift, 0.010) for x, t in ((x0, t0), (x1, t0), (x1, t1), (x0, t1))], key, (0, 1, 0.6))
    slope(-0.11, 0.11, 0.52, 0.96, "radio")
    slope(-0.11, 0.11, 0.06, 0.48, "switches")
    for z in (-0.05, 0.08):
        b.lathe([(0.0, 0.046), (0.010, 0.046), (0.010, 0.038), (-0.004, 0.0)], 8, lambda i: "silver" if i < 2 else "liner", (0.055, 0.770, z), (0, 1, 0))
    b.box((-0.10, 0.772, 0.02), (-0.045, 0.800, 0.10), "dash", bevel=0.008)            # hand microphone
    b.tube([(-0.07, 0.79, 0.02), (-0.09, 0.85, -0.10), (-0.10, 0.80, -0.30), (-0.09, 0.83, -0.44)], 0.005, "rubber", 4)
    # Patrol laptop on a swing mount, turned towards the driver
    b.tube([(0.10, 0.76, -0.34), (0.10, 0.93, -0.36), (0.055, 0.955, -0.38)], 0.018, "steel", 6)
    b.at((0.055, 0.965, -0.39), rot("y", -24))
    b.box((-0.155, 0.0, -0.115), (0.155, 0.026, 0.115), "powder", bevel=0.006)
    b.decal([(-0.140, 0.0268, 0.100), (0.140, 0.0268, 0.100), (0.140, 0.0268, -0.095), (-0.140, 0.0268, -0.095)], "keys", (0, 1, 0))
    b.at(V(0.055, 0.965, -0.39) + rot("y", -24) @ V(0, 0.022, -0.110), rot("y", -24) @ rot("x", -18))
    b.box((-0.155, 0.0, -0.014), (0.155, 0.225, 0.006), "powder", bevel=0.005)
    b.decal([(-0.140, 0.018, 0.0066), (0.140, 0.018, 0.0066), (0.140, 0.210, 0.0066), (-0.140, 0.210, 0.0066)], "mdt", (0, 0, 1))
    b.at()
    for cx in (-0.42, 0.42):
        emit_seat(b, cx)
    b.box((-0.19, 0.80, 0.30), (-0.13, 1.42, 0.35), "powder", bevel=0.008)            # long-gun rack between the seats
    b.tube([(-0.10, 0.72, 0.33), (-0.10, 1.52, 0.33)], 0.016, "liner", 6)
    b.box((-0.125, 0.78, 0.295), (-0.075, 1.02, 0.365), "liner", bevel=0.008)
    # Prisoner partition: steel lower panel, polycarbonate upper half behind bars
    z = 0.43

    def cage(z, bars, low):
        frame = [(-0.84, FL + 0.02), (-0.84, 1.16), (-0.70, 1.70), (0.70, 1.70), (0.84, 1.16), (0.84, FL + 0.02)]
        b.tube([(x, y, z) for x, y in frame], 0.019, "cage", 6)
        b.tube([(-0.83, low, z), (0.83, low, z)], 0.015, "cage", 6)
        for i in range(5):
            for j in range(2):
                (x0, x1), (y0, y1) = [-0.83 + 0.332 * k for k in (i, i + 1)], [FL + 0.02 + (low - FL - 0.02) * k / 2 for k in (j, j + 1)]
                b.decal([(x0, y0, z), (x1, y0, z), (x1, y1, z), (x0, y1, z)], "perf", (0, 0, 1), double=True)
        for i in range(bars):
            x = -0.70 + 1.40 * (i + 0.5) / bars
            b.tube([(x, low, z), (x, 1.70 if abs(x) < 0.69 else 1.66, z)], 0.0075, "cage", 4, caps=False)
    cage(z, 8, 1.06)
    b.clear([(-0.82, 1.08, z - 0.022), (0.82, 1.08, z - 0.022), (0.69, 1.68, z - 0.022), (-0.69, 1.68, z - 0.022)], (0, 0, -1))
    # Moulded prisoner bench
    sect = [(0.74, 0.56), (0.74, 0.735), (0.77, 0.755), (1.06, 0.715), (1.17, 1.24), (1.20, 1.265), (1.25, 1.25), (1.25, 0.56)]
    b.loft([[(x, y - dy if y > 0.6 else y, zz) for zz, y in sect] for x, dy in ((-0.82, 0.03), (-0.78, 0.0), (-0.07, 0.0), (0.0, 0.025), (0.07, 0.0), (0.78, 0.0), (0.82, 0.03))], "bench")
    for x in (-0.62, -0.22, 0.22, 0.62):                                              # belts
        b.sw([(x - 0.024, 1.235, 1.164), (x + 0.024, 1.235, 1.164), (x + 0.024, 0.730, 1.057), (x - 0.024, 0.730, 1.057)], "redlens", (0, 0.2, -1))
    cage(1.40, 7, 1.00)
    b.box((-0.50, FL, 1.66), (0.02, 0.80, 2.12), "powder", bevel=0.015)               # equipment vault, medical bag, extinguisher
    b.box((0.14, FL, 1.72), (0.52, 0.72, 2.08), "redlens", bevel=0.030)
    b.sw([(0.26, 0.56, 2.0805), (0.40, 0.56, 2.0805), (0.40, 0.66, 2.0805), (0.26, 0.66, 2.0805)], "white", (0, 0, 1))


# =============================================================================
# EMERGENCY EQUIPMENT
# =============================================================================

def emit_push_bumper(b):
    """Setina-style push bumper: two formed uprights with rubber guards, cross channels and wrap bars."""
    z0 = -HL
    side = [(z0 + 0.012, 0.44), (z0 + 0.012, 0.98), (z0 + 0.050, 1.070), (z0 + 0.085, 1.080), (z0 + 0.100, 1.040), (z0 + 0.085, 0.95), (z0 + 0.085, 0.44), (z0 + 0.060, 0.395), (z0 + 0.030, 0.400)]
    for s in (-1, 1):
        xs = ((0.255, 0.006), (0.263, 0.0), (0.317, 0.0), (0.325, 0.006))
        cz, cy = z0 + 0.055, 0.74
        b.loft([[(s * x, y + (cy - y) / 0.35 * i, z + (cz - z) / 0.05 * i) for z, y in side] for x, i in xs], "powder")
        b.loft([[(s * 0.290 + x, y, z0 + 0.012 - d) for x, d in ((-0.024, -0.004), (-0.020, 0.009), (-0.010, 0.012), (0.010, 0.012), (0.020, 0.009), (0.024, -0.004))] for y in (0.455, 0.600, 0.820, 0.965)], "rubber")
        for y in (0.50, 0.93):                                                       # bolts
            b.lathe([(0.0, 0.013), (0.008, 0.011), (0.008, 0.0)], 6, "steel", (s * 0.326, y, z0 + 0.05), (s, 0, 0))
        b.box((s * 0.265, 0.415, z0 + 0.080), (s * 0.315, 0.475, -2.34), "powder", skip="-z+z")   # frame bracket
        wrap = [V(s * 0.325, 0.66, z0 + 0.055)] + [nose(s * r, 0.66, -0.050) for r in (0.46, 0.667, 0.80, 0.90, 0.955)] + [nose(s * 0.955, 0.62, -0.046), nose(s * 0.90, 0.555, -0.050), nose(s * 0.80, 0.55, -0.055), nose(s * 0.667, 0.55, -0.055), nose(s * 0.46, 0.55, -0.050), V(s * 0.325, 0.55, z0 + 0.055)]
        b.tube(wrap, 0.017, "powder", 6, caps=False)
    # Cross channels: the upper one carries the lightheads
    for ya, yb, d in ((0.86, 0.955, 0.018), (0.565, 0.645, 0.020)):
        b.loft([[(x, ya, z0 + 0.075), (x, ya, z0 + d + 0.008), (x, ya + 0.008, z0 + d), (x, yb - 0.008, z0 + d), (x, yb, z0 + d + 0.008), (x, yb, z0 + 0.075)] for x in (-0.258, 0.258)], "powder", (False, False))
    b.tube([(-0.26, 1.045, z0 + 0.072), (0.26, 1.045, z0 + 0.072)], 0.019, "powder", 8, caps=False)
    b.box((-0.060, 0.882, z0 + 0.004), (0.060, 0.932, z0 + 0.022), "gloss", skip="+z", bevel=0.004)
    b.decal([(0.052, 0.888, z0 + 0.0035), (-0.052, 0.888, z0 + 0.0035), (-0.052, 0.926, z0 + 0.0035), (0.052, 0.926, z0 + 0.0035)], "arr_white", (0, 0, -1))
    for s in (-1, 1):                                                                # housings of the coloured lightheads
        b.box((s * 0.095, 0.882, z0 + 0.006), (s * 0.235, 0.932, z0 + 0.022), "gloss", skip="+z")


BAR_Z, BAR_D = 0.02, 0.145                                                            # lightbar centre and half depth
BAR_Y = TOP + 0.022


def bar_ring(x, y, k):
    """Plan outline of the lightbar: full depth in the middle, swept back at the tips."""
    a = abs(x) / 0.62
    d = BAR_D * k * (1 - 0.42 * max(0.0, (a - 0.72) / 0.28) ** 2)
    return d


def emit_lightbar(b):
    xs = [-0.62, -0.595, -0.53, -0.44, -0.22, 0.0, 0.22, 0.44, 0.53, 0.595, 0.62]

    def sec(x, lo, hi, k):
        d = bar_ring(x, lo, k)
        return [(x, lo, BAR_Z - d * 0.94), (x, lo + 0.008, BAR_Z - d), (x, hi - 0.003, BAR_Z - d), (x, hi, BAR_Z - d * 0.97), (x, hi, BAR_Z + d * 0.97), (x, hi - 0.003, BAR_Z + d), (x, lo + 0.008, BAR_Z + d), (x, lo, BAR_Z + d * 0.94)]
    b.loft([sec(x, BAR_Y, BAR_Y + 0.026, 1.0) for x in xs], "gloss")
    # Clear optical domes, one per module
    for x0, x1 in zip(xs, xs[1:]):
        rings = []
        for x in (x0, x1):
            d = bar_ring(x, 0, 0.985)
            h = 0.040 if abs(x) < 0.6 else 0.026
            yb = BAR_Y + 0.026
            rings.append([(x, yb, BAR_Z - d), (x, yb + h * 0.62, BAR_Z - d * 0.96), (x, yb + h, BAR_Z - d * 0.78), (x, yb + h, BAR_Z + d * 0.78), (x, yb + h * 0.62, BAR_Z + d * 0.96), (x, yb, BAR_Z + d)])
        for j in range(5):
            q = [rings[0][j], rings[0][j + 1], rings[1][j + 1], rings[1][j]]
            b.clear(q, np.mean(q, 0) - V((x0 + x1) / 2, yb, BAR_Z), "lens")
        if abs(x0) > 0.61 or abs(x1) > 0.61:
            e = rings[0] if abs(x0) > 0.61 else rings[1]
            b.clear(e, (x0 + x1, 0, 0), "lens")
    for x in (-0.44, -0.22, 0.0, 0.22, 0.44):                                          # dome joints
        d = BAR_D * 1.005
        b.box((x - 0.004, BAR_Y + 0.02, BAR_Z - d), (x + 0.004, BAR_Y + 0.0675, BAR_Z + d * 1.0), "gloss", skip="-y")
    b.box((-0.50, BAR_Y + 0.026, BAR_Z - 0.060), (0.50, BAR_Y + 0.052, BAR_Z + 0.060), "powder", skip="-y")    # circuit spine
    for z, f in ((BAR_Z - 0.108, -1), (BAR_Z + 0.108, 1)):                              # white take-down modules
        b.box((-0.085, BAR_Y + 0.027, z - 0.008), (0.085, BAR_Y + 0.058, z + 0.008), "powder", skip="-y")
        b.decal([(f * -0.08, BAR_Y + 0.030, z + f * 0.0085), (f * 0.08, BAR_Y + 0.030, z + f * 0.0085), (f * 0.08, BAR_Y + 0.056, z + f * 0.0085), (f * -0.08, BAR_Y + 0.056, z + f * 0.0085)], "arr_white", (0, 0, f))
    for s in (-1, 1):                                                                  # feet and gutter straps
        b.box((s * 0.47, TOP - 0.045, BAR_Z - 0.06), (s * 0.55, BAR_Y + 0.002, BAR_Z + 0.06), "powder", skip="+y-y")
        pts = [(0.55, BAR_Y - 0.002)] + [(x + 0.003, y + 0.005) for x, y in (roof_xy(r, BAR_Z) for r in (0.82, 0.91, 0.975, 1.0))]
        for (xa, ya), (xc, yc) in zip(pts, pts[1:]):
            b.sw([(s * xa, ya, BAR_Z - 0.02), (s * xc, yc, BAR_Z - 0.02), (s * xc, yc, BAR_Z + 0.02), (s * xa, ya, BAR_Z + 0.02)], "steel", (s * 0.7, 1, 0))


def emit_strobes(s, tile, key):
    """All warning LEDs of one colour: red on the driver's side (s = -1), blue on the passenger's."""
    def go(b):
        def head(o, w, h, f, t=0.010, up=(0, 1, 0)):
            """Lighthead standing `t` proud of o, looking along f."""
            f = V(*f) / np.linalg.norm(f)
            r = np.cross(V(*up), f)
            r /= np.linalg.norm(r)
            u = np.cross(f, r)
            q = [o + r * a * w / 2 + u * c * h / 2 for a, c in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
            g = [p + f * t for p in q]
            b.decal(g, tile, f)
            for i in range(4):
                e = [q[i], q[(i + 1) % 4], g[(i + 1) % 4], g[i]]
                b.sw(e, key, np.mean(e, 0) - o - f * t / 2)
        y = BAR_Y + 0.043
        for f in (-1, 1):
            for x, tw in ((0.155, 0.110), (0.330, 0.190), (0.485, 0.075)):
                head(V(s * x, y, BAR_Z + f * 0.098), tw, 0.030, (0, 0, f), 0.016)
            head(V(s * 0.560, y - 0.002, BAR_Z + f * 0.066), 0.070, 0.028, (s * 0.75, 0, f), 0.014)
        head(V(s * 0.590, y - 0.004, BAR_Z), 0.075, 0.024, (s, 0, 0), 0.010)
        head(V(s * 0.165, 0.907, -HL + 0.014), 0.125, 0.038, (0, 0, -1), 0.011)            # push bumper
        for r, lev in ((0.44, 0.836), (0.44, 0.953)):                                     # grille
            head(nose(s * r, lev, 0.014), 0.125, 0.030, (0, 0, -1), 0.012)
        head(V(s * 1.112, 1.318, -0.890), 0.080, 0.026, (s * 0.20, 0, -1), 0.020)         # mirror shells
        x = body_x(-2.02, 0.985)
        head(V(s * (x - 0.002), 0.985, -2.02), 0.105, 0.030, (s, 0, -0.10), 0.010)        # front fender
        for dx in (0.27, 0.46):                                                          # behind the rear pane
            head(gate(dx * s / 0.78, 1.60) - V(0, 0, 0.055), 0.150, 0.034, (0, 0, 1), 0.014)
        head(gate(s * 0.54, 0.795, -0.001), 0.125, 0.030, (0, 0, 1), 0.010)               # either side of the plate
        head(V(s * (body_x(1.50, 1.56) - 0.040), 1.60, 1.47), 0.150, 0.030, (s, 0.2, 0), 0.012)   # rear quarter pane
    return go


def emit_wheel(s):
    """P275/55R20 pursuit tyre on the black five-spoke PPV steel wheel with a chrome dog-dish cap."""
    def go(b):
        b.at(b.pivot)
        R, w = WHEEL_R, TYRE2
        prof = [(-w + 0.012, 0.262), (-w, 0.350), (-w + 0.036, R), (-0.040, R), (-0.029, R - 0.010), (-0.018, R), (0.018, R), (0.029, R - 0.010), (0.040, R), (w - 0.040, R), (w - 0.014, 0.378), (w, 0.325), (w - 0.016, 0.268)]
        keys = ["rubber"] * 2 + ["tread", "rubber", "rubber", "tread", "rubber", "rubber", "tread", "tread", "sidewall", "sidewall"]
        vs = [None, None, (0.25, 0.75), None, None, (0.2, 0.8), None, None, (0.25, 0.75), (0.75, 1.0), (0.0, 0.48), (0.48, 1.0)]
        axis = (s, 0, 0)
        b.lathe(prof, 24, lambda i: keys[i], axis=axis, uv={"tread": dict(enumerate(vs)), "sidewall": dict(enumerate(vs))})
        # Rim: bright lip, barrel, closed at the back by the brake
        b.lathe([(w - 0.016, 0.268), (w - 0.006, 0.262), (w - 0.012, 0.250), (w - 0.040, 0.238), (-0.085, 0.232)], 24, lambda i: "steel" if i == 0 else "rim", axis=axis)
        # Pressed disc with five wide spokes
        b.lathe([(0.064, 0.140), (0.086, 0.122), (0.088, 0.070)], 20, "rim", axis=axis)
        for k in range(5):
            a = 2 * PI * k / 5 + PI
            c, e = math.cos(a), math.sin(a)
            rings = []
            for r, hw, x, d in ((0.118, 0.066, 0.084, 0.022), (0.185, 0.048, 0.101, 0.024), (0.246, 0.062, 0.090, 0.024)):
                rings.append([(s * (x - q), r * c - t * e, r * e + t * c) for t, q in ((-hw, d), (-hw * 0.66, 0.0), (hw * 0.66, 0.0), (hw, d))])
            b.loft(rings, "rim", (False, False), closed=False)
        b.lathe([(0.084, 0.082), (0.106, 0.078), (0.120, 0.055), (0.126, 0.0)], 16, "chrome", axis=axis)
        for k in range(6):
            a = 2 * PI * (k + 0.5) / 6
            b.lathe([(0.084, 0.0105), (0.104, 0.0095), (0.107, 0.0)], 5, "chrome", (0, 0.1015 * math.cos(a), 0.1015 * math.sin(a)), axis)
        b.at()
    return go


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
    part("Body", o, emit_flanks, emit_nose, emit_hood_and_roof, emit_cabin, emit_tail, emit_underside, emit_roof_gear)
    part("Patrol_Interior", o, emit_interior)
    part("Push_Bumper", o, emit_push_bumper)
    part("Cab_Lightbar", o, emit_lightbar)
    part("Strobe_Red", o, emit_strobes(-1, "arr_red", "led_red"))
    part("Strobe_Blue", o, emit_strobes(1, "arr_blue", "led_blue"))
    for nm, s, z in (("FL", -1, -AXLE), ("FR", 1, -AXLE), ("RL", -1, AXLE), ("RR", 1, AXLE)):
        part("Wheel_" + nm, (s * TRACK2, WHEEL_R, z), emit_wheel(s))
    return out


def build():
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob)
    mats = build_materials()
    root = bpy.data.objects.new("v15_mcso_sheriff_suv", None)
    bpy.context.scene.collection.objects.link(root)
    total = 0
    for m in parts():
        total += m.tris()
        print(f"    {m.name:18s} {m.tris():6,d} tris  {m.mats}")
        m.finish(mats, root)
    print(f"    {'TOTAL':18s} {total:6,d} tris")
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
    nodes = {n["name"]: n for n in g["nodes"]}
    assert not [n for n in REQUIRED if n not in nodes], f"missing nodes: {[n for n in REQUIRED if n not in nodes]}"
    tris = surfs = 0
    box = {}
    for name, node in nodes.items():
        if "mesh" not in node:
            continue
        assert "rotation" not in node and "scale" not in node, name
        off = np.array(node.get("translation", (0, 0, 0)))
        lo, hi, n = np.full(3, 1e9), np.full(3, -1e9), 0
        for p in g["meshes"][node["mesh"]]["primitives"]:
            surfs += 1
            n += g["accessors"][p["indices"]]["count"] // 3
            a = g["accessors"][p["attributes"]["POSITION"]]
            lo, hi = np.minimum(lo, off + a["min"]), np.maximum(hi, off + a["max"])
        tris += n
        box[name] = (lo, hi)
        print(f"    {name:18s} {n:6,d} tris  x {lo[0]:+.3f}..{hi[0]:+.3f}  y {lo[1]:+.3f}..{hi[1]:+.3f}  z {lo[2]:+.3f}..{hi[2]:+.3f}")
    lo, hi = np.min([b[0] for b in box.values()], 0), np.max([b[1] for b in box.values()], 0)
    print(f"\n  {OUT.name}: {OUT.stat().st_size:,} bytes, {tris:,} tris, {surfs} surfaces, {len(g['materials'])} materials")
    print(f"    length {hi[2] - lo[2]:.3f}  width over mirrors {hi[0] - lo[0]:.3f}  height over antennas {hi[1]:.3f}  min_y {lo[1]:+.6f}")
    assert MIN_TRIS <= tris <= MAX_TRIS, tris
    assert abs(lo[1]) < 0.002, lo[1]
    assert abs(hi[2] - lo[2] - 2 * HL) < 0.004 and abs(hi[2] + lo[2]) < 0.004, "length"
    flank = max(body_x(z, y) for z in SIDE_Z for y in LEVELS[:-1] if y >= arch_y(z) - 1e-6)
    assert abs(flank - HW) < 0.003 and abs(max(roof(0, c)[1] for c in range(len(POSTS))) - TOP) < 0.003, "sheet metal envelope"
    for nm, s, z in (("FL", -1, -AXLE), ("FR", 1, -AXLE), ("RL", -1, AXLE), ("RR", 1, AXLE)):
        w = "Wheel_" + nm
        assert np.allclose(nodes[w]["translation"], (s * TRACK2, WHEEL_R, z), atol=1e-4), f"{w}: origin is not on the axle"
        assert np.allclose((box[w][0] + box[w][1]) / 2, (s * TRACK2, WHEEL_R, z), atol=0.004) and abs(box[w][0][1]) < 0.002, f"{w}: not centred"
    for m in g["materials"]:
        assert "glass" not in m["name"].lower() and "window" not in m["name"].lower(), "the fleet script would black out " + m["name"]
    pane = next(m for m in g["materials"] if m["name"] == "McsoTintedPane")
    assert pane["alphaMode"] == "BLEND" and abs(pane["pbrMetallicRoughness"]["baseColorFactor"][3] - 0.35) < 0.01, pane
    assert len(g["images"]) >= 3, [i.get("name") for i in g["images"]]
    for i, im in enumerate(g["images"]):
        bv = g["bufferViews"][im["bufferView"]]
        png = TMP / f"check_{i}.png"
        png.write_bytes(blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]])
        img = bpy.data.images.load(str(png))
        img.colorspace_settings.name = "Non-Color"
        px = np.empty(len(img.pixels), np.float32)
        img.pixels.foreach_get(px)
        rgb = px.reshape(-1, img.channels)[:, :3] * 255
        print(f"    PNG {im['name']:22s} {img.size[0]}x{img.size[1]}  max RGB {rgb.max():5.1f}  mean {rgb.mean():5.1f}")
        assert tuple(img.size) == (N, N) and rgb.max() >= MIN_PEAK and rgb.mean() > 15, im["name"]
        bpy.data.images.remove(img)


def render(folder):
    """Four studio views of the exported file and their 2 x 2 sheet."""
    folder.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(OUT))
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.samples, sc.cycles.use_denoising = 32, True
    sc.cycles.transparent_max_bounces = 24
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 512, 384, 100
    sc.render.image_settings.file_format = "PNG"
    sc.view_settings.view_transform = "Standard"
    for m in bpy.data.materials:                                                          # Cycles ignores culling; the game does not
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
    w = bpy.data.worlds.new("studio")
    sc.world = w
    w.use_nodes = True
    bg = next(n for n in w.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs[0].default_value, bg.inputs[1].default_value = (0.66, 0.72, 0.80, 1), 0.75

    def aim(ob, at):
        ob.rotation_euler = (G2B @ Vector(at) - ob.location).to_track_quat("-Z", "Y").to_euler()
    for pos, size, power in (((-5.0, 5.5, -5.0), 4.0, 650), ((5.5, 4.5, -3.0), 4.0, 420), ((2.5, 5.0, 6.0), 4.0, 560), ((-6.0, 3.0, 3.5), 3.0, 320)):
        li = bpy.data.objects.new("softbox", bpy.data.lights.new("softbox", "AREA"))
        li.data.energy, li.data.size = power, size
        li.location = G2B @ Vector(pos)
        aim(li, (0, 0.8, 0))
        sc.collection.objects.link(li)
    dome = bpy.data.objects.new("dome", bpy.data.lights.new("dome", "POINT"))              # cabin light, in the renders only
    dome.data.energy, dome.data.shadow_soft_size = 9, 0.10
    dome.location = G2B @ Vector((0.0, 1.66, -0.05))
    sc.collection.objects.link(dome)
    me = bpy.data.meshes.new("floor")
    me.from_pydata([(-30, -30, 0), (30, -30, 0), (30, 30, 0), (-30, 30, 0)], [], [(0, 1, 2, 3)])
    gm = bpy.data.materials.new("floor")
    gm.use_nodes = True
    b = next(n for n in gm.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    b.inputs["Base Color"].default_value, b.inputs["Roughness"].default_value = (0.20, 0.205, 0.215, 1), 0.55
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
        r, c = 1 - i // 2, i % 2                                                         # Blender images start at the bottom row
        sheet[r * 384:(r + 1) * 384, c * 512:(c + 1) * 512] = px.reshape(384, 512, img.channels)[..., :4]
        bpy.data.images.remove(img)
    img = bpy.data.images.new("sheet", 1024, 768, alpha=False)
    img.pixels.foreach_set(sheet.ravel())
    img.filepath_raw, img.file_format = str(folder / "sheet.png"), "PNG"
    img.save()
    print(f"    sheet: {folder / 'sheet.png'}")


VIEWS = (   # name, camera, target, lens (36 mm sensor)
    ("front_34", (-4.6, 2.05, -5.9), (0.0, 0.86, -0.15), 46), ("rear_34", (4.5, 2.15, 6.0), (0.0, 0.90, 0.10), 46),
    ("side_profile", (-9.5, 1.35, 0.0), (0.0, 0.98, 0.0), 56), ("interior_detail", (0.58, 1.60, 0.10), (-0.30, 1.00, -0.50), 15),
)


def main():
    try:
        build()
        check_file()
        if RENDER:
            render(RENDER)
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
    print("\n  v15_mcso_sheriff_suv.glb verified")


if __name__ == "__main__":
    main()
