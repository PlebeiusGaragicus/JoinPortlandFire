"""
V16 TRIMET ROAD SUPERVISOR SUV (Blender 5.3 + NumPy)

Run:
  /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 \
      --python scripts/build_v16_trimet_supervisor_suv.py
      (adds a 2 x 2 Cycles inspection sheet:  -- --render /tmp/v16_trimet_suv_sheet)

Writes ONLY godot_sim/assets_v4/v15_trimet_supervisor_suv.glb

Conventions (Godot space, metres): nose = -Z, curb side = +X, tyres on Y = 0, origin under the middle of the vehicle.
Body 5.02 x 1.98 x 1.84 m (height is the top of the light bar; the door mirrors stand outside the width, as on the real car).
The size, wheel radius, wheelbase and track match "trimet_supervisor_suv" in portland_civic_and_agency_fleet.gd.

Nodes
  TriMet_SUV_Body       shell, glass, lamps, roof rack, light bar housing, mirrors
  TriMet_SUV_Interior   seats, dash, dispatch gear, cargo (a separate node so the game can cull it with distance)
  Strobe_Amber          only the amber lenses. The game overrides the material of this whole node, so no housing may live here
  Wheel_FL / FR / RL / RR   origin on the axle. Rolling forward: rotation.x decreases

How the shell works: the lower body is one surface S(t, y). t runs along the plan outline from the middle of the nose, round
the corner, down the side and round to the middle of the tail; y is the height. Arches, lamps, grille and number plate well are
openings in that grid, so every edge of them lies exactly on the curved skin. Everything is built for +X and mirrored.
"""
import json
import math
import shutil
import struct
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Vector

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_v12_extrication_and_ems as kit  # noqa: E402  packed_image(): save -> reload -> pack, so nothing embeds black
from build_v8_pfr_gear import FONT_BLACK, FONT_SANS, raster_text  # noqa: E402

# The kit shares one scratch prefix between builds; this one keeps its textures to itself
kit.TMP.rmdir()
kit.TMP = Path(tempfile.mkdtemp(prefix="v16suv_", dir="/tmp"))

OUT = Path(__file__).resolve().parent.parent / "godot_sim/assets_v4/v15_trimet_supervisor_suv.glb"
RENDER = Path(sys.argv[sys.argv.index("--render") + 1]) if "--render" in sys.argv else None
MIN_TRIS, MAX_TRIS = 10000, 14500
MIN_PEAK = 200
PI = math.pi

# --- Dimensions ---------------------------------------------------------------------------------------------------
LENGTH, WIDTH, HEIGHT = 5.02, 1.98, 1.84
WHEEL_R, WHEELBASE, TRACK = 0.38, 2.90, 1.68
AXLE_F = -1.52
AXLE_R = AXLE_F + WHEELBASE
ARCH_R = 0.42
SILL = 0.24                               # lower edge of the body
WAIST = 0.87                              # below: rows at fixed heights. Above: rows follow the rising belt line
FLOOR, CARGO = 0.40, 0.81


def hex3(s):
    return tuple(int(s[i:i + 2], 16) / 255 for i in (1, 3, 5))


BLUE, ORANGE, WHITE = hex3("#084C8D"), hex3("#D14414"), hex3("#F5F6F8")
YELLOW, LIME = hex3("#FFD21A"), hex3("#C6F03A")
INK = (0.035, 0.038, 0.042)


# =============================================================================
# SMALL MATHS
# =============================================================================

def smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def unit(v):
    v = np.asarray(v, float)
    return v / max(float(np.linalg.norm(v)), 1e-12)


def curve(*pts):
    """Monotone cubic through (x, y) points: smooth, and it never overshoots between them."""
    x, y = np.array(pts, float).T
    h, d = np.diff(x), np.diff(y) / np.diff(x)
    m = np.concatenate([[d[0]], np.zeros(len(x) - 2), [d[-1]]])
    for i in range(1, len(x) - 1):
        if d[i - 1] * d[i] > 0:
            a, b = 2 * h[i] + h[i - 1], h[i] + 2 * h[i - 1]
            m[i] = (a + b) / (a / d[i - 1] + b / d[i])

    def f(q):
        q = np.clip(q, x[0], x[-1])
        i = np.clip(np.searchsorted(x, q, side="right") - 1, 0, len(x) - 2)
        t = (q - x[i]) / h[i]
        return ((1 + 2 * t) * (1 - t) ** 2 * y[i] + t * (1 - t) ** 2 * h[i] * m[i] + t * t * (3 - 2 * t) * y[i + 1] + t * t * (t - 1) * h[i] * m[i + 1])
    return f


def move(x=0.0, y=0.0, z=0.0):
    m = np.eye(4)
    m[:3, 3] = x, y, z
    return m


def turn(ax, deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    i, j = {"x": (1, 2), "y": (2, 0), "z": (0, 1)}[ax]
    m = np.eye(4)
    m[i, i], m[i, j], m[j, i], m[j, j] = c, -s, s, c
    return m


# =============================================================================
# ATLAS LAYOUT (2048 px)
# =============================================================================
ATLAS = 2048
# Painted areas, projected flat. name: (x, y, w, h, (a0, a1), (b0, b1)): metres at the left / right and at the bottom / top edge
PAINT = {
    "side": (0, 0, 2048, 624, (-2.51, 2.51), (0.20, 1.73)),          # z, y. Both sides share it; lettering is separate
    "hood": (0, 624, 832, 640, (1.0, -1.0), (-2.50, -0.96)),         # x, z. Reads upright from in front of the car
    "front": (832, 624, 832, 344, (1.0, -1.0), (0.20, 1.027)),       # x, y
    "rear": (832, 968, 832, 424, (-1.0, 1.0), (0.20, 1.219)),        # x, y
}
SWATCH_PX, SWATCH_Y = 96, 1392
SWATCH = {  # name: (colour, roughness, metallic, emission)
    "white": (WHITE, 0.22, 0.0, 0.0), "blue": (BLUE, 0.22, 0.0, 0.0), "orange": (ORANGE, 0.24, 0.0, 0.0),
    "gloss": ((0.03, 0.032, 0.036), 0.12, 0.0, 0.0), "plastic": ((0.085, 0.088, 0.093), 0.62, 0.0, 0.0),
    "void": ((0.022, 0.023, 0.025), 0.85, 0.0, 0.0), "rubber": ((0.060, 0.062, 0.065), 0.88, 0.0, 0.0),
    "alloy": ((0.80, 0.81, 0.83), 0.24, 0.92, 0.0), "gunmetal": ((0.17, 0.175, 0.185), 0.36, 0.60, 0.0),
    "steel": ((0.56, 0.57, 0.58), 0.38, 0.90, 0.0), "chrome": ((0.90, 0.91, 0.93), 0.07, 1.0, 0.0),
    "drl": ((0.95, 0.98, 1.0), 0.15, 0.0, 1.0), "lens": ((0.90, 0.94, 1.0), 0.08, 0.1, 0.30),
    "red": ((0.72, 0.03, 0.03), 0.15, 0.0, 0.18), "amberlamp": ((1.0, 0.50, 0.05), 0.16, 0.0, 0.10),
    "clearlens": ((0.88, 0.91, 0.94), 0.10, 0.0, 0.10), "liner": ((0.60, 0.60, 0.585), 0.90, 0.0, 0.0),
    "dash": ((0.13, 0.135, 0.145), 0.70, 0.0, 0.0), "trim": ((0.24, 0.245, 0.26), 0.78, 0.0, 0.0),
    "cone": ((1.0, 0.34, 0.05), 0.50, 0.0, 0.03), "lime": (LIME, 0.70, 0.0, 0.04),
    "reflect": ((0.84, 0.86, 0.88), 0.28, 0.2, 0.03), "caliper": ((0.42, 0.43, 0.45), 0.42, 0.75, 0.0),
}
TILE_PX, TILE_Y = 192, 1584
TILE = ("honey", "tread", "sidewall", "rotor", "fabric", "carpet", "mesh", "tail", "strobe", "clad")
TILE_M = {"honey": 0.20, "fabric": 0.22, "carpet": 0.35, "mesh": 0.16, "clad": 0.45}
DECAL = {  # name: (x, y, w, h)
    "trimet": (0, 1264, 640, 128), "sup14": (640, 1264, 192, 128),
    "tablet": (1664, 624, 256, 192), "radio": (1920, 624, 128, 64), "badge": (1920, 688, 128, 64), "hivis": (1920, 752, 128, 64),
    "infotainment": (1664, 816, 256, 144), "cluster": (1664, 960, 256, 96), "plate": (1664, 1056, 256, 128),
    "org": (1664, 1184, 384, 80), "trimet_rev": (1664, 1264, 256, 64), "sup14_rev": (1664, 1328, 256, 64),
    "supervisor": (0, 1776, 1024, 88), "sup14_side": (1024, 1776, 384, 104),
}


def box_of(key):
    """Pixel rectangle of a swatch, tile or decal."""
    if key in SWATCH:
        i = list(SWATCH).index(key)
        return (i % 21) * SWATCH_PX, SWATCH_Y + (i // 21) * SWATCH_PX, SWATCH_PX, SWATCH_PX
    if key in TILE:
        return TILE.index(key) * TILE_PX, TILE_Y, TILE_PX, TILE_PX
    return DECAL[key]


def paint_uv(region, p):
    x, y, w, h, (a0, a1), (b0, b1) = PAINT[region]
    a, b = {"side": (p[2], p[1]), "hood": (p[0], p[2])}.get(region, (p[0], p[1]))
    u, v = min(max((a - a0) / (a1 - a0), 0.0), 1.0), min(max((b - b0) / (b1 - b0), 0.0), 1.0)
    return (x + 1.5 + u * (w - 3)) / ATLAS, 1 - (y + 1.5 + (1 - v) * (h - 3)) / ATLAS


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


class Maps:
    def __init__(self):
        n = ATLAS
        self.alb = np.full((n, n, 3), 0.5)
        self.nrm = np.ones((n, n, 3)) * (0.5, 0.5, 1.0)
        self.orm = np.ones((n, n, 3)) * (1.0, 0.5, 0.0)
        self.emi = np.zeros((n, n, 3))

    def view(self, x, y, w, h):
        s = np.s_[y:y + h, x:x + w]
        return self.alb[s], self.nrm[s], self.orm[s], self.emi[s]

    @staticmethod
    def relief(nrm, height, k):
        """Heights in pixels to a tangent space normal map (OpenGL, +Y up), one region at a time so borders stay clean."""
        gy, gx = np.gradient(height)
        n = np.dstack([-gx * k, gy * k, np.ones_like(height)])
        nrm[:] = n / np.linalg.norm(n, axis=2, keepdims=True) * 0.5 + 0.5


def line_distance(a, b, pts, reach=0.03):
    """Distance in metres from every pixel to a polyline; only computed close to it."""
    d = np.full(a.shape, 1.0)
    for (a0, b0), (a1, b1) in zip(pts, pts[1:]):
        m = (a > min(a0, a1) - reach) & (a < max(a0, a1) + reach) & (b > min(b0, b1) - reach) & (b < max(b0, b1) + reach)
        pa, pb, da, db = a[m] - a0, b[m] - b0, a1 - a0, b1 - b0
        t = np.clip((pa * da + pb * db) / (da * da + db * db), 0, 1)
        d[m] = np.minimum(d[m], np.hypot(pa - t * da, pb - t * db))
    return d


SWEEP = curve((-1.10, 0.34), (-0.5, 0.415), (0.0, 0.475), (0.5, 0.565), (0.92, 0.70), (1.38, 0.97), (1.84, 1.34), (2.2, 1.78), (2.51, 2.2))


def paint_field(region):
    x, y, w, h, (a0, a1), (b0, b1) = PAINT[region]
    r, c = grid(h, w)
    return a0 + c / w * (a1 - a0), b1 - r / h * (b1 - b0)


def rounded(pts, times=3):
    """Chaikin corner cutting; the ends stay put."""
    p = np.array(pts, float)
    for _ in range(times):
        p = np.vstack([p[:1], np.stack([p[:-1] * 0.75 + p[1:] * 0.25, p[:-1] * 0.25 + p[1:] * 0.75], 1).reshape(-1, 2), p[-1:]])
    return p


def shut_lines(m, region, lines, a, b):
    """Panel gaps: a dark line with a groove in the normal map and a soft shadow beside it."""
    lines = [rounded(pts) if len(pts) > 2 else pts for pts in lines]
    alb, nrm, orm, _ = m.view(*PAINT[region][:4])
    d = np.minimum.reduce([line_distance(a, b, pts) for pts in lines])
    gap = smooth(0.0042, 0.0022, d)
    alb *= (1 - 0.86 * gap)[..., None]
    alb *= (1 - 0.10 * smooth(0.016, 0.004, d))[..., None]
    orm[..., 0] *= 1 - 0.6 * gap
    orm[..., 1] += 0.45 * gap
    m.relief(nrm, -2.0 * smooth(0.0075, 0.0025, d), 0.8)


def paint_livery(m):
    """White clearcoat, navy sweep with an orange ribbon, as on the TriMet bus."""
    for region in PAINT:
        alb, _, orm, _ = m.view(*PAINT[region][:4])
        alb[:], orm[:] = WHITE, (1.0, 0.22, 0.0)
    aa = 0.0022
    # Sides
    z, y = paint_field("side")
    alb = m.view(*PAINT["side"][:4])[0]
    top = SWEEP(z)
    slope = np.sqrt(1 + (np.gradient(top, axis=1) / (5.02 / 2048)) ** 2)                 # constant ribbon width on the sweep
    d = (y - top) / slope
    wide = 0.040 + 0.050 * smooth(-1.0, 1.9, z)
    d = d + 9.0 * (z < -1.2)                                                             # the sweep starts behind the front wheel
    mix(alb, BLUE, smooth(aa, -aa, d))
    mix(alb, ORANGE, smooth(0.020 - aa, 0.020 + aa, d) * smooth(0.020 + wide + aa, 0.020 + wide - aa, d))
    e = d - wide - 0.034
    mix(alb, BLUE, smooth(-aa, aa, e) * smooth(0.011 + aa, 0.011 - aa, e))
    alb *= (1 - 0.14 * smooth(0.50, 0.36, y))[..., None]                                 # road film above the rocker
    arc = [(AXLE_R + 0.49 * math.cos(t), WHEEL_R + 0.49 * math.sin(t)) for t in np.linspace(PI * 0.97, PI * 0.76, 6)]
    shut_lines(m, "side", [
        [(-0.78, 1.14), (-0.795, 0.90), (-0.79, 0.52), (-0.74, 0.405), (0.20, 0.405), (0.265, 0.47), (0.275, 1.16)],      # front door
        [(0.275, 0.47), (0.33, 0.405), (0.82, 0.405), *arc, (1.055, 0.87), (1.08, 1.0), (1.085, 1.16)],                      # rear door
        [(-2.07, 0.785), (-2.03, 0.74), (-1.965, 0.60)],                                                                  # front bumper
        [(1.81, 0.62), (1.95, 0.652), (2.45, 0.655)],                                                                     # rear bumper
    ], z, y)
    # Hood: two swooshes that open towards the windshield
    x, z = paint_field("hood")
    alb = m.view(*PAINT["hood"][:4])[0]
    ax, g = np.abs(x), np.clip((z + 2.44) / 1.46, 0, 1)
    swoosh(alb, ax, 0.17 + 0.44 * g ** 1.5, 0.026 + 0.066 * g, aa)
    text(alb, "TRIMET", 832 * 0.5, 640 * (-0.96 + 1.36) / 1.54, BLUE, width=0.56 * 416, font=FONT_BLACK)
    # Nose: the swooshes carry on down to the grille
    x, y = paint_field("front")
    alb = m.view(*PAINT["front"][:4])[0]
    swoosh(alb, np.abs(x) + (y < 0.865) * 9.0, 0.17, 0.026, aa)
    # Tail: navy, with retroreflective chevrons on the hatch and the bumper
    x, y = paint_field("rear")
    alb, _, orm, _ = m.view(*PAINT["rear"][:4])
    alb[:] = BLUE
    ax = np.abs(x)
    f = ((ax + y) / 0.15) % 1.0
    band = smooth(0.0 - 0.012, 0.012, f) * smooth(0.5 + 0.012, 0.5 - 0.012, f)
    chev = np.array(ORANGE) + (np.array(YELLOW) - ORANGE) * band[..., None]
    bead = 1 - 0.05 * ((np.floor(x / 0.006) + np.floor(y / 0.006)) % 2)                  # prismatic sheeting
    for y0, y1 in ((0.705, 0.862), (0.485, 0.605)):
        q = smooth(0.84, 0.836, ax) * smooth(y0 - aa, y0 + aa, y) * smooth(y1 + aa, y1 - aa, y)
        alb += (chev * bead[..., None] - alb) * q[..., None]
        orm[..., 1] += (0.34 - orm[..., 1]) * q
    shut_lines(m, "rear", [[(s * 0.87, 0.66), (s * 0.87, 0.88)] for s in (-1, 1)] + [[(-0.95, 0.655), (0.95, 0.655)]], x, y)


def swoosh(alb, ax, mid, half, aa):
    d = ax - mid
    mix(alb, BLUE, smooth(half + aa, half - aa, np.abs(d)))
    o = d - half - 0.012
    mix(alb, ORANGE, smooth(-aa, aa, o) * smooth(0.55 * half + 0.012 + aa, 0.55 * half + 0.012 - aa, o))


def hexes(h, w, across):
    """Distance from the nearest hexagon border, 0..1, tiling when w / across is whole."""
    y, x = grid(h, w)
    sx, sy = across, across * h / w * round(w / across) / max(1, round(w / across / 1.732)) / 1.0
    best = np.full((h, w), 9.0)
    second = best.copy()
    for ox, oy in ((0, 0), (0.5, 0.5)):
        px, py = (x / sx - ox) % 1 - 0.5, (y / sy - oy) % 1 - 0.5
        for q in (-1, 0, 1):
            d = np.hypot((px + q) * sx, py * sy)
            second = np.minimum(second, np.maximum(best, d))
            best = np.minimum(best, d)
    return np.clip((second - best) / across, 0, 1)


def paint_tiles(m):
    rng = np.random.default_rng(14)
    n = TILE_PX
    y, x = grid(n, n)
    noise = kit.noise(n, 48, 7)

    def tile(key, alb, rough, metal=0.0, height=None, k=1.0, emi=None, ao=None):
        a, nr, o, e = m.view(*box_of(key))
        a[:] = np.clip(alb, 0, 1)
        o[..., 0], o[..., 1], o[..., 2] = 1.0 if ao is None else ao, rough, metal
        if height is not None:
            m.relief(nr, height, k)
        if emi is not None:
            e[:] = np.clip(emi, 0, 1)
    gray = np.ones((n, n, 3))
    e = hexes(n, n, n / 6)
    web = smooth(0.22, 0.12, e)
    tile("honey", gray * (0.012 + 0.060 * web)[..., None], 0.45, 0.0, web * 3, 0.8)
    e = hexes(n, n, n / 12)
    web = smooth(0.34, 0.20, e)
    tile("mesh", gray * (0.010 + 0.075 * web)[..., None], 0.55, 0.0, web * 2, 0.8)
    # Tread: u runs round the tyre, v across it. Four pitches of staggered blocks, with sipes
    u, v = x / n * 4, y / n
    shift = np.floor(v * 3) * 0.37
    skew = (v * 3 % 1 - 0.5) * 0.35
    gap = np.abs((u + shift + skew) % 1 - 0.5)
    groove = smooth(0.43, 0.46, gap)
    sipe = smooth(0.035, 0.015, np.abs(((u + shift + skew) * 2) % 1 - 0.5)) * 0.5
    low = np.maximum(groove, sipe)
    tile("tread", gray * (0.066 - 0.045 * low + 0.012 * noise)[..., None], 0.90, 0.0, -4 * low, 0.8, ao=1 - 0.6 * low)
    # Sidewall: v from bead to shoulder
    rings = sum(smooth(0.016, 0.006, np.abs(v - q)) for q in (0.12, 0.17, 0.62))
    ribs = (np.sin(x * 2 * PI / 6) > 0) * (v > 0.70) * (v < 0.93)
    tile("sidewall", gray * (0.058 + 0.022 * rings + 0.014 * ribs + 0.008 * noise)[..., None], 0.84, 0.0, 1.5 * rings + 1.2 * ribs, 0.8)
    # Brake disc, seen face on: swept face, cross-drilled and slotted
    r, a = np.hypot(x - n / 2, y - n / 2) / (n / 2), np.arctan2(y - n / 2, x - n / 2)
    brushed = 0.56 + 0.05 * np.sin(r * 190) + 0.04 * noise
    holes = np.zeros((n, n))
    for i, rr in enumerate((0.60, 0.72, 0.84)):
        k = 16
        b = (a + i * 0.13) % (2 * PI / k) - PI / k
        holes = np.maximum(holes, smooth(0.030, 0.018, np.hypot(r * np.cos(b) - rr, r * np.sin(b))))
    slot = smooth(0.05, 0.03, np.abs((a * 6 / (2 * PI) + r * 0.35) % 1 - 0.5) * r) * (r > 0.52) * (r < 0.93)
    cut = np.maximum(holes, slot * 0.6)
    tile("rotor", gray * (brushed * (1 - 0.85 * cut) * np.where(r < 0.46, 0.55, 1.0))[..., None], 0.34 + 0.3 * cut, 0.9 * (1 - cut), -2 * cut, 0.8)
    # Seat cloth, carpet
    weave = np.sin(x * PI / 3) * np.sin(y * PI / 3)
    cloth = gray * (0.105, 0.115, 0.130) * (1 + 0.20 * weave + 0.25 * (noise - 0.5))[..., None]
    fleck = kit.noise(n, 64, 31)
    mix(cloth, (0.10, 0.27, 0.48), 0.65 * smooth(0.70, 0.86, fleck))
    tile("fabric", cloth, 0.92, 0.0, weave, 0.5)
    tile("carpet", gray * (0.085 + 0.05 * rng.random((n, n)))[..., None], 0.97, 0.0, rng.random((n, n)), 0.5)
    # LED tail lamp: three light guides behind a ribbed red lens
    glow = sum(np.exp(-((y / n - q) / 0.055) ** 2) for q in (0.24, 0.50, 0.76))
    lamp = gray * (0.34, 0.012, 0.014)
    mix(lamp, (1.0, 0.16, 0.10), glow * 0.85)
    tile("tail", lamp, 0.10, 0.0, np.sin(x * PI / 6), 0.25, np.array((0.95, 0.03, 0.02)) * (0.10 + 0.62 * glow)[..., None])
    # Strobe: 3 x 2 LED reflector cups under an amber lens
    cx, cy = x % (n / 3) - n / 6, y % (n / 2) - n / 4
    cup = np.exp(-(cx ** 2 + cy ** 2) / 260)
    lamp = gray * (1.0, 0.55, 0.06)
    mix(lamp, (1.0, 0.90, 0.60), cup)
    tile("strobe", lamp, 0.12, 0.0, np.hypot(cx, cy) * 0.1, 0.5, np.array((1.0, 0.48, 0.03)) * (0.22 + 0.70 * cup)[..., None])
    # Grained cladding
    grain = kit.noise(n, 64, 21) + 0.5 * kit.noise(n, 96, 22)
    tile("clad", gray * (0.072 + 0.016 * grain)[..., None], 0.74, 0.0, grain, 0.45)


def paint_decals(m):
    def dec(key, bg, rough=0.3, em=0.0):
        a, _, o, e = m.view(*DECAL[key])
        a[:], o[:], e[:] = bg, (1.0, rough, 0.0), np.array(bg) * em
        h, w, _ = a.shape
        yy, xx = grid(h, w)
        return a, e, w, h, xx, yy
    for key, s, bg, fg, kw, kh, font in (
            ("trimet", "TRIMET", WHITE, BLUE, 0.96, 0.86, FONT_BLACK), ("supervisor", "ROAD SUPERVISOR", WHITE, BLUE, 0.97, 0.78, FONT_BLACK),
            ("sup14", "SUP 14", WHITE, BLUE, 0.92, 0.60, FONT_BLACK), ("sup14_side", "SUP 14", WHITE, BLUE, 0.96, 0.84, FONT_BLACK), ("org", "trimet.org", BLUE, WHITE, 0.90, 0.80, FONT_SANS),
            ("trimet_rev", "TRIMET", BLUE, WHITE, 0.94, 0.86, FONT_BLACK), ("sup14_rev", "SUP 14", BLUE, WHITE, 0.90, 0.80, FONT_BLACK)):
        a, e, w, h, xx, yy = dec(key, bg, 0.22)
        text(a, s, w * 0.5, h * 0.5, fg, width=w * kw, height=h * kh, font=font)
        if key == "supervisor":
            mix(a, ORANGE, (yy > h * 0.94) * 1.0)
    # Oregon publicly owned plate
    a, e, w, h, xx, yy = dec("plate", (0.72, 0.83, 0.90), 0.35)
    ridge = h * (0.60 - 0.10 * np.abs(np.sin(xx / w * 9.0)) - 0.10 * np.exp(-((xx / w - 0.5) / 0.16) ** 2))
    mix(a, (0.55, 0.70, 0.80), yy > ridge)
    mix(a, (0.24, 0.50, 0.34), 0.55 * ((np.abs(xx - w / 2) < (yy - h * 0.20) * 0.24) & (yy > h * 0.20) & (yy < h * 0.84)))
    text(a, "OREGON", w * 0.5, h * 0.13, (0.06, 0.12, 0.30), width=w * 0.34, height=h * 0.14)
    text(a, "E 281 14", w * 0.5, h * 0.54, (0.03, 0.07, 0.20), width=w * 0.86, height=h * 0.46)
    text(a, "PUBLICLY OWNED", w * 0.5, h * 0.90, (0.06, 0.12, 0.30), width=w * 0.50, height=h * 0.09)
    # CAD dispatch tablet
    a, e, w, h, xx, yy = dec("tablet", (0.05, 0.08, 0.12), 0.12, 0.9)

    def patch(col, x0, y0, x1, y1, glow=0.8):
        q = ((xx > x0 * w) & (xx < x1 * w) & (yy > y0 * h) & (yy < y1 * h)) * 1.0
        mix(a, col, q)
        mix(e, tuple(c * glow for c in col), q)

    def label(s, cx, cy, col, kw, kh=None, font=FONT_SANS):
        text(a, s, w * cx, h * cy, col, width=w * kw, height=h * kh if kh else None, font=font, emit=e, glow=0.9)
    patch(BLUE, 0, 0, 1, 0.13)
    label("TRIMET CAD   SUP 14", 0.34, 0.065, WHITE, 0.60)
    label("17:42", 0.90, 0.065, WHITE, 0.14)
    patch((0.13, 0.20, 0.22), 0.02, 0.16, 0.60, 0.84)
    for k in range(6):                                                                     # street grid
        patch((0.30, 0.38, 0.42), 0.02, 0.22 + 0.11 * k, 0.60, 0.228 + 0.11 * k)
        patch((0.30, 0.38, 0.42), 0.07 + 0.095 * k, 0.16, 0.076 + 0.095 * k, 0.84)
    route = np.abs((yy / h - 0.50) - 0.55 * (xx / w - 0.31)) < 0.014
    for img, g in ((a, 1.0), (e, 0.9)):
        mix(img, tuple(c * g for c in (1.0, 0.45, 0.10)), route & (xx > 0.03 * w) & (xx < 0.59 * w))
        mix(img, tuple(c * g for c in (0.25, 0.75, 1.0)), np.hypot(xx - w * 0.31, yy - h * 0.50) < 6)
    for k, (s, col) in enumerate((("LINE 75 DELAY", (0.95, 0.30, 0.15)), ("LINE 14 OK", (0.20, 0.70, 0.35)), ("MAX BLUE OK", (0.20, 0.70, 0.35)), ("BUS 3909", (0.20, 0.45, 0.75)))):
        patch(col, 0.63, 0.17 + 0.17 * k, 0.98, 0.31 + 0.17 * k, 0.7)
        label(s, 0.805, 0.24 + 0.17 * k, WHITE, 0.30)
    for k, s in enumerate(("ENROUTE", "ON SCENE", "CLEAR")):
        patch((0.16, 0.24, 0.34), 0.02 + 0.33 * k, 0.87, 0.32 + 0.33 * k, 0.98)
        label(s, 0.17 + 0.33 * k, 0.925, WHITE, 0.22)
    a, e, w, h, xx, yy = dec("infotainment", (0.03, 0.04, 0.06), 0.10, 0.8)
    for k, col in enumerate(((0.15, 0.45, 0.85), (0.20, 0.65, 0.40), (0.90, 0.45, 0.15), (0.55, 0.35, 0.80))):
        patch(col, 0.05 + 0.235 * k, 0.20, 0.245 + 0.235 * k, 0.58, 0.55)
    label("FM 91.5", 0.25, 0.74, WHITE, 0.34)
    label("54 F", 0.80, 0.74, WHITE, 0.20)
    label("5:42", 0.5, 0.10, WHITE, 0.10)
    patch((0.20, 0.45, 0.85), 0.05, 0.90, 0.62, 0.93)
    a, e, w, h, xx, yy = dec("cluster", (0.02, 0.022, 0.026), 0.12, 0.5)
    for cx, s in ((0.20, "0"), (0.80, "62")):
        d = np.hypot(xx - w * cx, yy - h * 0.52)
        ang = np.arctan2(yy - h * 0.52, xx - w * cx)
        for q, col in ((np.abs(d - h * 0.40) < 1.6, (0.30, 0.65, 1.0)), ((np.abs(d - h * 0.34) < 3) & (np.abs((ang * 8 / PI) % 1 - 0.5) > 0.40), WHITE)):
            mix(a, col, q * 1.0)
            mix(e, col, q * 0.9)
        label(s, cx, 0.54, WHITE, 0.09, 0.30)
    label("READY", 0.5, 0.36, (0.35, 1.0, 0.45), 0.18)
    label("18,204 mi", 0.5, 0.72, WHITE, 0.20)
    a, e, w, h, xx, yy = dec("radio", (0.045, 0.047, 0.05), 0.5)
    patch((0.10, 0.42, 0.22), 0.20, 0.12, 0.80, 0.55, 0.5)
    label("TRI OPS 1", 0.5, 0.33, (0.75, 1.0, 0.80), 0.50)
    for k in range(5):
        patch((0.34, 0.35, 0.37), 0.20 + 0.125 * k, 0.68, 0.29 + 0.125 * k, 0.86, 0.1)
    for cx in (0.09, 0.91):
        mix(a, (0.22, 0.225, 0.24), (np.hypot(xx - w * cx, yy - h * 0.45) < h * 0.17) * 1.0)
    a, e, w, h, xx, yy = dec("badge", (0.86, 0.87, 0.89), 0.14)
    m.view(*DECAL["badge"])[2][..., 2] = 0.9
    oval = np.hypot((xx - w / 2) / (w * 0.43), (yy - h / 2) / (h * 0.38))
    mix(a, (0.02, 0.12, 0.34), smooth(1.02, 0.97, oval))
    a, e, w, h, xx, yy = dec("hivis", LIME, 0.6)
    mix(a, (1.0, 0.42, 0.06), (np.abs(yy - h * 0.5) < h * 0.30) * 1.0)
    mix(a, (0.86, 0.88, 0.90), (np.abs(yy - h * 0.5) < h * 0.17) * 1.0)
    a *= (1 - 0.06 * ((np.floor(xx / 4) + np.floor(yy / 4)) % 2))[..., None]


def build_maps():
    m = Maps()
    for key, (rgb, ro, me, em) in SWATCH.items():
        a, _, o, e = m.view(*box_of(key))
        a[:], o[:], e[:] = rgb, (1.0, ro, me), np.array(rgb) * em
    paint_tiles(m)
    paint_livery(m)
    paint_decals(m)
    half = ATLAS // 2
    return {"albedo": m.alb, "normal": m.nrm, "orm": np.clip(m.orm, 0, 1), "emission": m.emi.reshape(half, 2, half, 2, 3).mean((1, 3))}


def build_materials():
    img = {k: kit.packed_image("v16_suv_" + k, v, k in ("normal", "orm")) for k, v in build_maps().items()}
    grp = bpy.data.node_groups.new("glTF Material Output", "ShaderNodeTree")
    grp.interface.new_socket("Occlusion", in_out="INPUT", socket_type="NodeSocketFloat")
    mats = {}

    def new(name):
        mt = bpy.data.materials.new(name)
        mt.use_nodes = True
        mt.use_backface_culling = True
        mats[name] = mt
        return mt, mt.node_tree, next(n for n in mt.node_tree.nodes if n.type == "BSDF_PRINCIPLED")

    def atlas(name):
        mt, nt, b = new(name)

        def tex(k):
            t = nt.nodes.new("ShaderNodeTexImage")
            t.image = img[k]
            return t.outputs["Color"]
        nt.links.new(tex("albedo"), b.inputs["Base Color"])
        sep = nt.nodes.new("ShaderNodeSeparateColor")
        nt.links.new(tex("orm"), sep.inputs["Color"])
        nt.links.new(sep.outputs["Green"], b.inputs["Roughness"])
        nt.links.new(sep.outputs["Blue"], b.inputs["Metallic"])
        ao = nt.nodes.new("ShaderNodeGroup")
        ao.node_tree = grp
        nt.links.new(sep.outputs["Red"], ao.inputs["Occlusion"])
        bump = nt.nodes.new("ShaderNodeNormalMap")
        nt.links.new(tex("normal"), bump.inputs["Color"])
        nt.links.new(bump.outputs["Normal"], b.inputs["Normal"])
        return nt, b, tex
    nt, b, _ = atlas("TriMetSUV_Paint")
    b.inputs["Coat Weight"].default_value, b.inputs["Coat Roughness"].default_value = 1.0, 0.03
    nt, b, tex = atlas("TriMetSUV_Atlas")
    nt.links.new(tex("emission"), b.inputs["Emission Color"])
    b.inputs["Emission Strength"].default_value = 2.4
    mt, nt, b = new("TriMetSUV_Glass")
    b.inputs["Base Color"].default_value = (0.022, 0.032, 0.036, 1)
    b.inputs["Alpha"].default_value = 0.34
    b.inputs["Roughness"].default_value, b.inputs["Metallic"].default_value = 0.06, 0.0
    mt.surface_render_method = "BLENDED"
    mt.use_backface_culling = False                      # one pane, seen from the street and from the seats
    return mats


# =============================================================================
# MESH BUILDER (Godot space)
# =============================================================================

def newell(p):
    q = np.roll(p, -1, 0)
    return np.cross(p, q).sum(0)


class Mesh:
    def __init__(self, name, pivot=(0, 0, 0)):
        self.name, self.pivot = name, np.array(pivot, float)
        self.v, self.f, self.uv, self.m, self.mats = [], [], [], [], []
        self.xf = np.eye(4)

    @contextmanager
    def at(self, *mats):
        old = self.xf
        for mt in mats:
            self.xf = self.xf @ mt
        yield self
        self.xf = old

    def face(self, pts, uvs, mat, facing=None):
        """Adds a polygon. `facing` flips it if it looks the other way."""
        p = np.array(pts, float)
        uvs = list(uvs)
        if facing is not None and newell(p) @ np.asarray(facing, float) < 0:
            p, uvs = p[::-1], uvs[::-1]
        p = p @ self.xf[:3, :3].T + self.xf[:3, 3]
        if mat not in self.mats:
            self.mats.append(mat)
        i = len(self.v)
        self.v.extend(p)
        self.f.append(list(range(i, i + len(p))))
        self.uv.append(uvs)
        self.m.append(self.mats.index(mat))

    def sw(self, pts, key, facing=None, mat="TriMetSUV_Atlas"):
        """Polygon in a plain swatch or a surface tile, projected along its main axis."""
        x0, y0, w, _ = box_of(key)
        pad = 20 if key in SWATCH else 4
        p = np.array(pts, float)
        ax = int(np.argmax(np.abs(newell(p))))
        q = p[:, [(2, 1), (0, 2), (0, 1)][ax]]
        q = (q - q.min(0)) / TILE_M.get(key, 0.6)
        q = q / np.maximum(1.0, q.max(0))
        span = w - 2 * pad
        self.face(p, [((x0 + pad + u * span) / ATLAS, 1 - (y0 + pad + (1 - v) * span) / ATLAS) for u, v in q], mat, facing)

    def paint(self, pts, region, facing=None):
        self.face(pts, [paint_uv(region, p) for p in pts], "TriMetSUV_Paint", facing)

    def glass(self, pts, facing=None):
        self.face(pts, [(0, 0), (1, 0), (1, 1), (0, 1)][:len(pts)], "TriMetSUV_Glass", facing)

    def put(self, pts, key, facing=None):
        """Polygon in a swatch / tile, painted with a livery region ("paint:side") or glazed ("glass")."""
        if key == "glass":
            self.glass(pts, facing)
        elif key.startswith("paint:"):
            self.paint(pts, key[6:], facing)
        elif key == "roof":
            self.sw(pts, "white", facing, "TriMetSUV_Paint")
        else:
            self.sw(pts, key, facing)

    def fit(self, pts, key, uvs, facing=None, mat="TriMetSUV_Atlas"):
        """Polygon with its own 0..1 coordinates inside a tile or decal (v up)."""
        x, y, w, h = box_of(key)
        self.face(pts, [((x + 1.5 + u * (w - 3)) / ATLAS, 1 - (y + 1.5 + (1 - v) * (h - 3)) / ATLAS) for u, v in uvs], mat, facing)

    def decal(self, pts, key, facing):
        """pts: bottom left, bottom right, top right, top left as read."""
        self.fit(pts, key, [(0, 0), (1, 0), (1, 1), (0, 1)], facing)

    def box(self, lo, hi, key, bevel=0.0, skip=""):
        """Axis-aligned box by its corners; bevel cuts all twelve edges. skip (plain boxes only): faces left out, e.g. "-y"."""
        lo, hi = np.array(lo, float), np.array(hi, float)
        c, h = (lo + hi) / 2, np.abs(hi - lo) / 2

        def p(sgn, ax):
            k = np.array(sgn, float)
            return c + k * (h - bevel * (np.arange(3) != ax))
        for ax in range(3):
            a, b = [i for i in range(3) if i != ax]
            for s in (-1, 1):
                if "-+"[s > 0] + "xyz"[ax] in skip:
                    continue
                k = np.zeros(3)
                k[ax] = s
                ring = []
                for u, v in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                    q = k.copy()
                    q[a], q[b] = u, v
                    ring.append(p(q, ax))
                self.sw(ring, key, k)
        if bevel <= 0:
            return
        for ax in range(3):
            a, b = [i for i in range(3) if i != ax]
            for u in (-1, 1):
                for v in (-1, 1):
                    e0, e1 = np.zeros(3), np.zeros(3)
                    e0[[ax, a, b]], e1[[ax, a, b]] = (-1, u, v), (1, u, v)
                    self.sw([p(e0, a), p(e1, a), p(e1, b), p(e0, b)], key, (e0 + e1) / 2)
        for sx in (-1, 1):
            for sy in (-1, 1):
                for sz in (-1, 1):
                    q = (sx, sy, sz)
                    self.sw([p(q, 0), p(q, 1), p(q, 2)], key, q)

    def loft(self, rings, key, caps=(True, True), key_of=None):
        """Closed rings with equal point counts, skinned. key_of(i, j) overrides the material of a cell."""
        rings = [np.array(r, float) for r in rings]
        n = len(rings[0])
        for i, (A, B) in enumerate(zip(rings, rings[1:])):
            mid = (A.mean(0) + B.mean(0)) / 2
            for j in range(n):
                k = (j + 1) % n
                q = np.array([A[j], A[k], B[k], B[j]])
                self.put(q, key_of(i, j) if key_of else key, q.mean(0) - mid)
        for on, r, o in ((caps[0], rings[0], rings[1]), (caps[1], rings[-1], rings[-2])):
            if on:
                self.put(r, key, r.mean(0) - o.mean(0))

    def tube(self, pts, r, key, segs=6, caps=True, closed=False):
        p = [np.array(q, float) for q in pts]
        n = len(p)
        rings, up = [], None
        for i in range(n):
            a = p[(i - 1) % n] if closed or i else p[i]
            b = p[(i + 1) % n] if closed or i < n - 1 else p[i]
            d = unit(b - a)
            if up is None:
                up = np.cross(d, (0, 1, 0) if abs(d[1]) < 0.9 else (1, 0, 0))
            up = unit(up - d * (up @ d))
            w = np.cross(d, up)
            rings.append(np.array([p[i] + (up * math.cos(t) + w * math.sin(t)) * r for t in (2 * PI * j / segs for j in range(segs))]))
        self.loft(rings + ([rings[0]] if closed else []), key, (caps and not closed,) * 2)

    def lathe(self, prof, segs, key_of, o=(0, 0, 0), axis=(1, 0, 0), ref=(0, 0, 1), cell=None):
        """Revolves (h, r) points round `axis`. cell(i, j, pts, facing) may draw a cell itself and return True."""
        o, w = np.array(o, float), unit(axis)
        u = unit(np.array(ref, float) - w * (np.array(ref, float) @ w))
        v = np.cross(w, u)

        def at(h, r, a):
            return o + w * h + (u * math.cos(a) + v * math.sin(a)) * r
        for i, ((h0, r0), (h1, r1)) in enumerate(zip(prof, prof[1:])):
            for j in range(segs):
                a, b = -PI / 2 + 2 * PI * j / segs, -PI / 2 + 2 * PI * (j + 1) / segs
                q = [at(h0, r0, a), at(h0, r0, b), at(h1, r1, b), at(h1, r1, a)]
                if r0 < 1e-6:
                    q = [q[0], q[2], q[3]]
                elif r1 < 1e-6:
                    q = q[:3]
                m = (a + b) / 2
                f = (u * math.cos(m) + v * math.sin(m)) * (h1 - h0) - w * (r1 - r0)           # outward = right of the profile direction
                if cell is None or not cell(i, j, q, f):
                    self.sw(q, key_of(i), f)

    def tris(self):
        return sum(len(f) - 2 for f in self.f)

    def finish(self, mats, root):
        def g2b(p):
            return float(p[0]), float(-p[2]), float(p[1])
        bm = bmesh.new()
        uvl = bm.loops.layers.uv.new("UVMap")
        vs = [bm.verts.new(g2b(v - self.pivot)) for v in self.v]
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
        ob.location = g2b(self.pivot)
        ob.parent = root
        bpy.context.scene.collection.objects.link(ob)
        return ob


def flip(s, p):
    return np.array(p, float) * (s, 1, 1)


# =============================================================================
# LOWER BODY SURFACE S(t, y)
# =============================================================================
NOSE, TAIL = -2.494, 2.51                 # the front plate reaches -2.51


def _outline():
    """Half plan outline at the widest height as a dense Catmull-Rom polyline [(x, z)], with t = arc length 0..1."""
    c = np.array([(0, NOSE), (0.35, -2.478), (0.62, -2.436), (0.78, -2.375), (0.885, -2.26), (0.937, -2.10), (0.958, -1.85), (0.970, -1.5), (0.974, -0.8),
                  (0.976, 0.0), (0.976, 0.8), (0.971, 1.4), (0.958, 1.9), (0.937, 2.17), (0.885, 2.335), (0.77, 2.435), (0.60, 2.478), (0.30, 2.503), (0, TAIL)])
    c = np.vstack([c[1] * (-1, 1), c, c[-2] * (-1, 1)])
    out = []
    for p0, p1, p2, p3 in zip(c, c[1:], c[2:], c[3:]):
        for u in np.arange(40) / 40:
            out.append(0.5 * (2 * p1 + (p2 - p0) * u + (2 * p0 - 5 * p1 + 4 * p2 - p3) * u * u + (3 * p1 - p0 - 3 * p2 + p3) * u ** 3))
    out = np.array(out + [c[-2]])
    s = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(out, axis=0).T))])
    return out, s / s[-1]


LINE, LINE_T = _outline()
BELT = curve((-2.50, 0.945), (-2.38, 0.952), (-2.2, 0.970), (-1.975, 0.996), (-1.5, 1.050), (-0.9, 1.098), (0, 1.115), (1, 1.135), (2, 1.160), (2.51, 1.170))
# Half width over height. 0..1 = sill to waist, 1..2 = waist to belt; the shoulder crease sits at 1.6
SECTION = curve((0, 0.950), (0.10, 0.974), (0.2, 0.979), (0.34, 0.971), (0.48, 0.968), (0.65, 0.976), (0.83, 0.988), (1.0, 0.994), (1.35, 0.999), (1.6, 1.0), (1.78, 0.984), (2.0, 0.957))
NOSE_IN = curve((0.24, 0.15), (0.30, 0.055), (0.37, 0.016), (0.45, 0.003), (0.54, 0.0), (0.65, 0.010), (0.76, 0.026), (0.87, 0.050), (0.90, 0.062), (0.945, 0.092), (1.05, 0.18))
TAIL_IN = curve((0.24, 0.13), (0.30, 0.05), (0.37, 0.010), (0.47, 0.0), (0.60, 0.002), (0.65, 0.050), (0.70, 0.083), (0.87, 0.085), (0.98, 0.090), (1.06, 0.097), (1.17, 0.125))


def t_z(z):
    return float(np.interp(z, LINE[:, 1], LINE_T))


def t_x(x, rear=False):
    half = LINE[:, 1] > 0 if rear else LINE[:, 1] < 0
    xs, ts = LINE[half, 0], LINE_T[half]
    k = int(np.argmax(xs))
    return float(np.interp(x, xs[k:][::-1], ts[k:][::-1])) if rear else float(np.interp(x, xs[:k + 1], ts[:k + 1]))


def S(t, y):
    """Point of the skin on the +X side."""
    cx, cz = np.interp(t, LINE_T, LINE[:, 0]), np.interp(t, LINE_T, LINE[:, 1])
    belt = BELT(cz)
    v = (y - SILL) / (WAIST - SILL) if y < WAIST else 1 + (y - WAIST) / (belt - WAIST)
    x = cx * SECTION(v)
    for axle in (AXLE_F, AXLE_R):                                                          # haunches swell round the wheels
        d = max(math.hypot(cz - axle, y - WHEEL_R) - ARCH_R, 0.0)
        x += 0.016 * math.exp(-(d / 0.11) ** 2) * smooth(0.5, 0.9, cx)
    x -= 0.017 * math.exp(-((y - 0.52) / 0.085) ** 2) * smooth(-1.0, -0.6, cz) * smooth(0.95, 0.55, cz)      # scalloped lower doors
    z = cz + NOSE_IN(y) * smooth(-1.98, -2.34, cz) - TAIL_IN(y) * smooth(1.86, 2.28, cz)
    return np.array((x, y, z), float)


def normal(t, y):
    e = 2e-3
    a = S(min(t + e, 1), y) - S(max(t - e, 0), y)
    b = S(t, y + e) - S(t, y - e)
    n = np.cross(b, a)
    if t < 1e-9 or t > 1 - 1e-9:
        n[0] = 0.0                                                                         # both halves must meet on the centreline
    return unit(n if n @ np.array((1, 0, np.interp(t, LINE_T, LINE[:, 1]) * 0.4)) > 0 else -n)


def skin(t, y, d=0.0):
    return S(t, y) + normal(t, y) * d


LEG = 0.035


def arch_path(axle, n=10):
    """Wheel opening as [(z, y)], front to back: a short leg, the arc, a short leg."""
    arc = [(axle - ARCH_R * math.cos(PI * k / n), WHEEL_R + ARCH_R * math.sin(PI * k / n)) for k in range(n + 1)]
    return [(axle - ARCH_R - LEG, SILL), *arc, (axle + ARCH_R + LEG, SILL)]


class Shell:
    """The column / row grid over S(t, y) and the openings in it."""
    LOW_F = np.array((0.24, 0.30, 0.37, 0.45, 0.54, 0.65, 0.76, 0.87))
    LOW_R = np.array((0.24, 0.30, 0.37, 0.47, 0.60, 0.65, 0.70, 0.87))
    UP = (0.35, 0.60, 1.0)

    def __init__(self):
        cols = [(t_x(x), None) for x in (0, 0.14, 0.27, 0.40, 0.50, 0.535, 0.62, 0.70, 0.785)] + [(t_z(z), None) for z in (-2.27, -2.17, -2.07)]
        for axle, more in ((AXLE_F, (-0.93, -0.78, -0.42, -0.08, 0.275, 0.60)), (AXLE_R, (1.97, 2.11, 2.22))):
            cols += [(t_z(z), y) for z, y in arch_path(axle)] + [(t_z(z), None) for z in more]
        cols += [(t_x(x, True), None) for x in (0.865, 0.76, 0.62, 0.42, 0.19, 0.095, 0)]
        self.t = [c[0] for c in cols]
        assert all(a < b for a, b in zip(self.t, self.t[1:])), "columns out of order"
        self.n = len(cols)
        self.z = [float(np.interp(t, LINE_T, LINE[:, 1])) for t in self.t]
        self.y, self.p, self.nr = [], [], []
        for (t, y0), z in zip(cols, self.z):
            low = self.LOW_F + (self.LOW_R - self.LOW_F) * smooth(1.84, 2.2, z)
            base = SILL if y0 is None else y0
            ys = list(base + (WAIST - base) * (low - SILL) / (WAIST - SILL))
            if z < -2.0:                                                                    # slim lamps that taper towards the grille
                ys[6] += 0.022 + 0.022 * smooth(t_x(0.80), t_x(0.535), t)
            ys += [WAIST + (float(BELT(z)) - WAIST) * u for u in self.UP]
            self.y.append(ys)
            self.p.append([S(t, y) for y in ys])
            self.nr.append([normal(t, y) for y in ys])
        self.rows = len(self.y[0])

    def col(self, t):
        return int(np.argmin(np.abs(np.array(self.t) - t)))

    def cells(self, t0, t1, k0, k1):
        return {(i, k) for i in range(self.col(t0), self.col(t1)) for k in range(k0, k1)}

    def facet(self, t, y, d):
        """Point on the flat facets (not the ideal surface), lifted by d: decals placed here can never sink in."""
        i = min(max(int(np.searchsorted(self.t, t, side="right")) - 1, 0), self.n - 2)
        f = (t - self.t[i]) / (self.t[i + 1] - self.t[i])
        q = []
        for c in (i, i + 1):
            p = np.array(self.p[c])
            q.append(np.array([np.interp(y, self.y[c], p[:, 0]), y, np.interp(y, self.y[c], p[:, 2])]))
        return q[0] * (1 - f) + q[1] * f + normal(t, y) * d


SH = Shell()
T_CORNER_F, T_CORNER_R = t_z(-2.27), t_x(0.865, True)
K_WAIST = 7
GRILLE = SH.cells(0, t_x(0.50), 4, 7)
INTAKE = SH.cells(0, t_x(0.62), 1, 3)
LAMP = SH.cells(t_x(0.535), t_z(-2.07), 6, 8)
FOG = SH.cells(t_x(0.70), t_z(-2.27), 2, 4)
TAILLAMP = SH.cells(t_z(2.11), t_x(0.62, True), 7, 9) | SH.cells(t_x(0.62, True), 1, 8, 9)
PLATE = SH.cells(t_x(0.19, True), 1, 6, 7)


def pocket(b, s, cells, depth, back, wall, fit=False):
    """Recess: side walls round the outline of `cells` and a back panel that follows the skin."""
    def p(i, k, d):
        return flip(s, SH.p[i][k] - SH.nr[i][k] * d)
    i0, i1 = min(c[0] for c in cells), max(c[0] for c in cells) + 1
    for i, k in cells:
        mid = sum(SH.p[a][c] for a in (i, i + 1) for c in (k, k + 1)) / 4
        out = flip(s, SH.nr[i][k])
        if back:
            q = [p(i, k, depth), p(i + 1, k, depth), p(i + 1, k + 1, depth), p(i, k + 1, depth)]
            if fit:
                u0, u1 = (i - i0) / (i1 - i0), (i + 1 - i0) / (i1 - i0)
                v0 = 0.5 * (k % 2)
                b.fit(q, back, [(u0, v0), (u1, v0), (u1, v0 + 0.5), (u0, v0 + 0.5)], out)
            else:
                b.sw(q, back, out)
        for (di, dk), (e0, e1) in {(-1, 0): ((i, k), (i, k + 1)), (1, 0): ((i + 1, k), (i + 1, k + 1)), (0, -1): ((i, k), (i + 1, k)), (0, 1): ((i, k + 1), (i + 1, k + 1))}.items():
            if (i + di, k + dk) in cells or i + di < 0 or i + di >= SH.n - 1:               # the other half continues on the centreline
                continue
            edge = (SH.p[e0[0]][e0[1]] + SH.p[e1[0]][e1[1]]) / 2
            b.sw([p(*e0, 0), p(*e1, 0), p(*e1, depth), p(*e0, depth)], wall, flip(s, mid - edge))


def emit_lower(b):
    open_cells = GRILLE | INTAKE | LAMP | FOG | TAILLAMP | PLATE
    for s in (-1, 1):
        for i in range(SH.n - 1):
            tm = (SH.t[i] + SH.t[i + 1]) / 2
            region = "front" if tm < T_CORNER_F else "rear" if tm > T_CORNER_R else "side"
            for k in range(SH.rows - 1):
                if (i, k) in open_cells:
                    continue
                q = [SH.p[i][k], SH.p[i + 1][k], SH.p[i + 1][k + 1], SH.p[i][k + 1]]
                key = "clad" if k < 2 else "paint:" + region
                if k == 0 and (SH.p[i + 1][0][0] < 0.56):
                    key = "alloy" if region == "front" else "clad"                         # skid plate
                b.put([flip(s, p) for p in q], key, flip(s, SH.nr[i][k] + SH.nr[i + 1][k + 1]))
            # Gutter along the belt: hood and greenhouse stand in it, which leaves a real shut line
            lip = [SH.p[j][-1] - unit(SH.nr[j][-1] * (1, 0, 1)) * 0.070 - (0, 0.016, 0) for j in (i, i + 1)]
            b.sw([flip(s, p) for p in (SH.p[i][-1], SH.p[i + 1][-1], lip[1], lip[0])], "gloss", (0, 1, 0))
            # Belly pan between the arches
            a, c = SH.p[i][0], SH.p[i + 1][0]
            if SH.y[i][0] < SILL + 1e-6 and SH.y[i + 1][0] < SILL + 1e-6:
                ia, ic = [(min(p[0], 0.50), SILL, np.clip(p[2], -2.2, 2.2)) for p in (a, c)]
                b.sw([flip(s, p) for p in (a, c, ic, ia)], "void", (0, -1, 0))
        b.sw([(0, SILL, -2.2), (s * 0.5, SILL, -2.2), (s * 0.5, SILL, 2.2), (0, SILL, 2.2)], "void", (0, -1, 0))
        for axle in (AXLE_F, AXLE_R):
            emit_arch(b, s, axle)


def emit_arch(b, s, axle):
    path = arch_path(axle)
    deep = 0.50
    rim = [S(t_z(z), y) for z, y in path]
    for (z0, y0), (z1, y1), p0, p1 in zip(path, path[1:], rim, rim[1:]):                   # inner liner
        b.sw([flip(s, q) for q in (p0, p1, (deep, y1, z1), (deep, y0, z0))], "void", (0, WHEEL_R - (y0 + y1) / 2, axle - (z0 + z1) / 2))
    b.sw([(s * deep, y, z) for z, y in path], "void", (s, 0, 0))
    # Matte cladding flare: returns into the opening, stands 10 mm proud, chamfers back to the paint
    off = []
    for i, (z, y) in enumerate(path):
        a, c = np.array(path[max(i - 1, 0)]), np.array(path[min(i + 1, len(path) - 1)])
        d = unit(c - a)
        off.append(np.array((-d[1], d[0])))                                                # left of the travel direction = outwards
    prof = ((0.0, -0.030), (0.0, 0.010), (0.046, 0.010), (0.058, -0.003))
    rows = []
    for (z, y), o in zip(path, off):
        r = []
        for w, h in prof:
            zz, yy = np.array((z, y)) + o * w
            yy = max(yy, SILL)
            r.append((min(S(t_z(zz), yy)[0] + h, WIDTH / 2), yy, zz))
        rows.append(r)
    for i in range(len(path) - 1):
        mid = (np.array(path[i]) + path[i + 1]) / 2
        o = mid - (axle, WHEEL_R)
        for j in range(3):
            f = ((0, -o[1], -o[0]), (s, 0, 0), (s, o[1] * 2, o[0] * 2))[j]
            b.sw([flip(s, q) for q in (rows[i][j], rows[i + 1][j], rows[i + 1][j + 1], rows[i][j + 1])], "clad", f)
    # Brake caliper: stays with the body while the wheel turns
    zc = axle + 0.118
    b.box((min(s * 0.800, s * 0.856), 0.30, zc - 0.030), (max(s * 0.800, s * 0.856), 0.46, zc + 0.042), "caliper", 0.012)


def decal_on_skin(b, s, key, t0, t1, y0, y1, mat="TriMetSUV_Paint"):
    """Lettering on the facets, cut along the grid. Reads left to right from outside on either side."""
    ts = [t0] + [t for t in SH.t if t0 + 1e-6 < t < t1 - 1e-6] + [t1]
    c = SH.col((t0 + t1) / 2)
    ys = [y0] + [y for y in SH.y[c] if y0 + 0.004 < y < y1 - 0.004] + [y1]
    for a, c in zip(ts, ts[1:]):
        for lo, hi in zip(ys, ys[1:]):
            q = [flip(s, SH.facet(t, y, 0.004)) for t, y in ((a, lo), (c, lo), (c, hi), (a, hi))]
            uv = []
            for t, y in ((a, lo), (c, lo), (c, hi), (a, hi)):
                u = (t - t0) / (t1 - t0)
                uv.append((u if s < 0 else 1 - u, (y - y0) / (y1 - y0)))
            out = flip(s, normal((a + c) / 2, (lo + hi) / 2))
            if key in SWATCH:
                b.sw(q, key, out)
            else:
                b.fit(q, key, uv, out, mat)


def emit_front(b):
    for s in (-1, 1):
        pocket(b, s, GRILLE, 0.050, "honey", "gloss")
        pocket(b, s, INTAKE, 0.040, "mesh", "plastic")
        pocket(b, s, LAMP, 0.055, "void", "gloss")
        pocket(b, s, FOG, 0.030, "gloss", "plastic")
        # Lamp: clear cover, daytime running light along the top and the inner end, three projectors
        for i, k in LAMP:
            b.glass([flip(s, SH.p[a][c] - SH.nr[a][c] * 0.003) for a, c in ((i, k), (i + 1, k), (i + 1, k + 1), (i, k + 1))], flip(s, SH.nr[i][k]))
        ids = sorted({c[0] for c in LAMP}) + [max(c[0] for c in LAMP) + 1]
        top = [(skin(SH.t[i], SH.y[i][8] - 0.006, -0.012), skin(SH.t[i], SH.y[i][8] - 0.021, -0.014)) for i in ids]
        for (a, a2), (c, c2) in zip(top, top[1:]):
            b.sw([flip(s, q) for q in (a, c, c2, a2)], "drl", flip(s, normal(SH.t[ids[2]], 0.84)))
        x0, x1 = t_x(0.540), t_x(0.556)
        b.sw([flip(s, skin(t, y, -0.014)) for t, y in ((x0, 0.812), (x1, 0.812), (x1, 0.878), (x0, 0.878))], "drl", (0, 0, -1))
        for x in (0.625, 0.705, 0.785):
            t = t_x(x)
            n = unit(normal(t, 0.835) + (0, 0, -1.6))
            o = S(t, 0.834)
            b.lathe([(-0.055, 0.025), (-0.018, 0.025), (-0.024, 0.019), (-0.016, 0.0)], 10, lambda i: ("gunmetal", "chrome", "lens")[i], flip(s, o), flip(s, n), (0, 1, 0))
        # Corner intake with a vertical light blade
        t0, t1 = t_x(0.765), t_x(0.785)
        b.sw([flip(s, skin(t, y, -0.016)) for t, y in ((t0, 0.395), (t1, 0.395), (t1, 0.520), (t0, 0.520))], "drl", flip(s, normal(t0, 0.46)))
        # Chrome brow over the grille
        for xa, xc in ((0, 0.27), (0.27, 0.50)):
            pa, pc = (skin(t_x(x), 0.700, -0.010) for x in (xa, xc))
            b.loft([[flip(s, p + q) for q in ((0, -0.011, 0.012), (0, -0.007, -0.006), (0, 0.007, -0.006), (0, 0.011, 0.012))] for p in (pa, pc)], "alloy", (False, xc > 0.4))
    # Honeycomb: every cell is a dished hexagonal frame, clipped to the opening
    R = 0.050
    for c in range(-7, 8):
        for r in range(0, 6):
            cx, cy = c * 1.5 * R, 0.545 + (r + 0.5 * (c % 2)) * 1.732 * R
            if not (abs(cx) < 0.49 and 0.55 < cy < 0.862):
                continue
            ring = [(cx + R * math.cos(PI / 3 * k), cy + R * math.sin(PI / 3 * k)) for k in range(6)]
            outer, inner = [], []
            for x, y in ring:
                for lst, k, d in ((outer, 1.0, -0.010), (inner, 0.80, -0.017)):
                    px, py = np.clip(cx + (x - cx) * k, -0.498, 0.498), np.clip(cy + (y - cy) * k, 0.541, 0.868)
                    p = skin(t_x(abs(px)), py, d)
                    lst.append(np.array((px, py, p[2])))
            for k in range(6):
                j = (k + 1) % 6
                if np.linalg.norm(outer[k] - outer[j]) > 1e-4:
                    q = [outer[k], outer[j], inner[j], inner[k]]
                    b.sw(q, "gunmetal", (cx - (outer[k][0] + outer[j][0]) / 2, cy - (outer[k][1] + outer[j][1]) / 2, -0.03))
    # Oval badge on the brow, number plate on the bumper
    zb = S(0, 0.70)[2] - 0.012
    oval = [(0.070 * math.cos(a), 0.70 + 0.030 * math.sin(a)) for a in np.arange(12) * PI / 6]
    b.fit([(x, y, zb) for x, y in oval], "badge", [(0.5 - x / 0.150, 0.5 + (y - 0.70) / 0.075) for x, y in oval], (0, 0, -1))
    for (x0, y0), (x1, y1) in zip(oval, oval[1:] + oval[:1]):
        b.sw([(x0, y0, zb), (x1, y1, zb), (x1, y1, zb + 0.02), (x0, y0, zb + 0.02)], "chrome", (x0 + x1, y0 + y1 - 1.40, 0))
    zf = -LENGTH / 2
    b.box((-0.165, 0.378, zf + 0.002), (0.165, 0.540, zf + 0.030), "plastic", skip="+z")
    b.decal([(0.152, 0.383, zf), (-0.152, 0.383, zf), (-0.152, 0.535, zf), (0.152, 0.535, zf)], "plate", (0, 0, -1))


def emit_rear(b):
    for s in (-1, 1):
        pocket(b, s, TAILLAMP, 0.010, "tail", "gloss", fit=True)
        pocket(b, s, PLATE, 0.030, "plastic", "gloss")
        decal_on_skin(b, s, "red", t_x(0.80, True), t_x(0.64, True), 0.415, 0.450)         # bumper reflectors, exhaust tips
        b.lathe([(-0.06, 0.036), (0.012, 0.036), (0.012, 0.029), (-0.05, 0.028), (-0.05, 0.0)], 10, lambda i: ("chrome", "chrome", "void", "void")[i],
                (s * 0.60, 0.305, 2.440), (0, 0, 1), (0, 1, 0))
        decal_on_skin(b, s, "trimet_rev" if s < 0 else "sup14_rev", t_x(0.66, True), t_x(0.20, True), 1.066, 1.155)
    z = S(1, 0.78)[2] - 0.026
    b.decal([(-0.152, 0.708, z), (0.152, 0.708, z), (0.152, 0.862, z), (-0.152, 0.862, z)], "plate", (0, 0, 1))
    b.box((-0.10, 0.862, z - 0.004), (0.10, 0.872, z + 0.018), "drl")                      # plate lamp, doubles as the hatch grip
    # Rear wiper
    g = GH.point("rear", 0.0, 0.07, 0.014)
    tip = GH.point("rear", 0.34, 0.16, 0.014)
    b.lathe([(-0.02, 0.030), (0.010, 0.026), (0.016, 0.0)], 8, lambda i: "plastic", g, (0, 0.3, 1), (1, 0, 0))
    b.tube([g, tip], 0.008, "plastic", 4)
    b.tube([GH.point("rear", 0.10, 0.10, 0.008), GH.point("rear", 0.52, 0.20, 0.008)], 0.006, "rubber", 4)


def emit_sides(b):
    for s in (-1, 1):
        decal_on_skin(b, s, "trimet", t_z(-0.70), t_z(0.17), 0.765, 0.935)
        decal_on_skin(b, s, "supervisor", t_z(-0.70), t_z(0.17), 0.672, 0.746)
        decal_on_skin(b, s, "sup14_side", t_z(0.335), t_z(0.735), 0.826, 0.934)
        decal_on_skin(b, s, "org", t_z(1.875), t_z(2.09), 0.735, 0.780)
        for z0 in (0.045, 0.820):                                                          # door handles over a dark finger recess
            y = 0.972
            x = float(S(t_z(z0 + 0.09), y)[0])
            b.sw([(s * (x + 0.0035), y + dy, z0 + dz) for dz, dy in ((0.035, -0.020), (0.145, -0.020), (0.150, 0.0), (0.145, 0.018), (0.035, 0.018), (0.030, 0.0))], "gloss", (s, 0, 0))
            rings = [[(s * (x + o + 0.006 * math.cos(a)), y + 0.014 * k * math.sin(a), z0 + dz) for a in np.arange(6) * PI / 3] for dz, o, k in ((0.0, -0.004, 0.7), (0.022, 0.0075, 1.0), (0.158, 0.0075, 1.0), (0.18, -0.004, 0.7))]
            b.loft(rings, "roof", (False, False))
        decal_on_skin(b, s, "amberlamp", t_z(-2.15), t_z(-2.08), 0.600, 0.626)             # side markers
        emit_mirror(b, s)


def emit_mirror(b, s):
    c = np.array((1.055, 1.195, -0.655))
    rings = []
    for dx, k in ((-0.115, 0.62), (-0.085, 0.95), (0.03, 1.0), (0.095, 0.86), (0.120, 0.48)):
        rings.append([flip(s, c + (dx, y * k, z * k + 0.018 * (1 - k))) for y, z in ((-0.052, 0.045), (0.056, 0.045), (0.074, 0.030), (0.070, -0.030), (0.036, -0.072), (-0.030, -0.072), (-0.066, -0.034), (-0.070, 0.028))])
    b.loft(rings, "gloss", key_of=lambda i, j: "roof" if j in (1, 2, 3, 4) else "gloss")
    z = c[2] + 0.0475
    b.sw([flip(s, (c[0] + x, c[1] + y, z)) for x, y in ((-0.084, -0.046), (0.030, -0.049), (0.090, -0.040), (0.090, 0.044), (0.030, 0.053), (-0.084, 0.050))], "chrome", (0, 0, 1))
    b.sw([flip(s, (c[0] + x, c[1] + y, c[2] - 0.0735)) for x, y in ((-0.06, 0.002), (0.03, 0.002), (0.03, 0.016), (-0.06, 0.016))], "amberlamp", (0, 0, -1))
    b.tube([flip(s, (0.905, 1.122, -0.68)), flip(s, (0.960, 1.145, -0.665))], 0.026, "gloss", 6, caps=False)


# =============================================================================
# HOOD, GREENHOUSE, ROOF
# =============================================================================
COWL_Z = -0.905
F = (0.0, 0.25, 0.5, 0.75, 0.92, 1.0)     # fractions of the half width; the last strip is the pillar


def rim(t, inset, dy):
    """Point beside the belt edge, inside the gutter."""
    y = float(BELT(np.interp(t, LINE_T, LINE[:, 1])))
    return S(t, y) - unit(normal(t, y) * (1, 0, 1)) * inset + (0, dy, 0)


def hood_grid():
    """Coons patch between the nose, the fender tops and the cowl; [i along z][j across]."""
    ts = [t_x(x) for x in (0, 0.14, 0.30, 0.44, 0.58, 0.70, 0.80)]
    ts = ts + [t_z(-2.24)]
    front = np.array([rim(t, 0.008, 0.002) for t in ts])
    side = np.array([rim(t, 0.008, 0.002) for t in [ts[-1]] + [t_z(z) for z in (-2.12, -1.98, -1.80, -1.60, -1.40, -1.20, -1.04, COWL_Z)]])
    front[0, 0] = 0.0
    u = front[:, 0] / front[-1, 0]
    v = (side[:, 2] - side[0, 2]) / (side[-1, 2] - side[0, 2])
    mid_y = curve((0, front[0, 1]), (0.07, front[0, 1] + 0.032), (0.25, 1.028), (0.55, 1.083), (1.0, 1.112))
    zc = -1.115
    left = np.array([(0, mid_y(q), front[0, 2] + (zc - front[0, 2]) * q) for q in v])
    back = np.array([(side[-1, 0] * q, left[-1, 1] + (side[-1, 1] - left[-1, 1]) * q ** 3, zc + (side[-1, 2] - zc) * q ** 2.2) for q in u])
    g = np.zeros((len(v), len(u), 3))
    for i, vv in enumerate(v):
        for j, uu in enumerate(u):
            g[i, j] = (front[j] * (1 - vv) + back[j] * vv + left[i] * (1 - uu) + side[i] * uu
                       - front[0] * (1 - uu) * (1 - vv) - front[-1] * uu * (1 - vv) - back[0] * (1 - uu) * vv - back[-1] * uu * vv)
            x = g[i, j, 0]
            g[i, j, 1] += 0.016 * smooth(0.60, 0.44, x) * smooth(0.0, 0.16, vv) * smooth(1.02, 0.80, vv)      # power dome
    return g


def emit_hood(b):
    g = hood_grid()
    ni, nj = g.shape[:2]
    for s in (-1, 1):
        for i in range(ni - 1):
            for j in range(nj - 1):
                b.put([flip(s, p) for p in (g[i, j], g[i, j + 1], g[i + 1, j + 1], g[i + 1, j])], "paint:hood", (0, 1, 0))
        edge = [g[0, j] for j in range(nj)] + [g[i, -1] for i in range(1, ni)]
        for a, c in zip(edge, edge[1:]):                                                   # folded edge inside the gap
            o = np.cross(c - a, (0, 1, 0))
            o = o if o @ (a + c - (0, 0, -3.4)) > 0 else -o
            b.sw([flip(s, p) for p in (a, c, c - (0, 0.016, 0), a - (0, 0.016, 0))], "gloss", flip(s, o))
        # Cowl: from under the hood to the foot of the windshield
        for j in range(nj - 1):
            a, c = g[-1, j] - (0, 0.012, 0), g[-1, j + 1] - (0, 0.012, 0)
            q = [a, c] + [GH.point("front", min(p[0] / 0.86, 1.0), 0.055, 0.001) for p in (c, a)]
            b.sw([flip(s, p) for p in q], "plastic", (0, 1, -0.3))
    for x0, x1, x2 in ((-0.62, -0.50, 0.02), (0.06, 0.16, 0.66)):                          # wipers, parked
        def w(x, h, d):
            p = GH.point("front", min(abs(x) / 0.80, 1.0), h, d)
            return p * (math.copysign(1, x), 1, 1)
        b.tube([w(x0, 0.03, 0.012), w((x0 + x1) / 2, 0.07, 0.022), w((x1 + x2) / 2, 0.10, 0.018)], 0.008, "plastic", 4)
        b.tube([w(x1 - 0.08, 0.085, 0.008), w((x1 + x2) / 2, 0.095, 0.010), w(x2, 0.085, 0.008)], 0.006, "rubber", 4)


class Greenhouse:
    """Windshield, side glass and backlight as one band of columns from belt to roof edge."""
    W = (0.0, 0.05, 0.36, 0.67, 0.93, 1.0)
    SIDE = ((-0.84, -0.235), (-0.715, -0.140), (-0.30, 0.02), (0.10, 0.17), (0.225, 0.25), (0.315, 0.325), (0.66, 0.64), (1.00, 0.96),
            (1.090, 1.045), (1.45, 1.36), (1.80, 1.625), (2.05, 1.85), (2.19, 1.935))                     # z at the belt and at the roof
    TOP_X = staticmethod(curve((-0.24, 0.655), (0.0, 0.700), (0.5, 0.722), (1.0, 0.716), (1.5, 0.694), (1.85, 0.664), (2.0, 0.640)))
    TOP_Y = staticmethod(curve((-0.24, 1.566), (0.0, 1.600), (0.5, 1.622), (1.0, 1.618), (1.5, 1.598), (1.85, 1.574), (2.0, 1.560)))
    MID_Y = staticmethod(curve((-0.38, 1.628), (-0.15, 1.668), (0.1, 1.692), (0.4, 1.700), (1.0, 1.696), (1.5, 1.677), (2.08, 1.632)))

    def __init__(self):
        self.cols = []                                                                     # (base, top)
        a = rim(t_z(self.SIDE[0][0]), 0.014, -0.010)
        za = self.SIDE[0][1]
        xa, ya = float(self.TOP_X(za)), float(self.TOP_Y(za))
        for f in F[:-1]:
            z = -0.385 + (za + 0.385) * f ** 2.2
            self.cols.append((np.array((a[0] * f, 1.100 + (a[1] - 1.100) * f ** 2, -1.075 + (a[2] + 1.075) * f ** 2.2)),
                              np.array((xa * f, self.MID_Y(-0.38) + (ya - self.MID_Y(-0.38)) * f ** 2.5, z))))
        for zb, zt in self.SIDE:
            self.cols.append((rim(t_z(zb), 0.014, -0.010), np.array((self.TOP_X(zt), self.TOP_Y(zt), zt), float)))
        for f in F[::-1]:
            p = rim(t_x(0.80 * f, True), 0.014, -0.010)
            self.cols.append((p, np.array((0.640 * f, self.MID_Y(2.08) + (1.556 - self.MID_Y(2.08)) * f ** 2.5, 2.08 - 0.10 * f ** 2.2))))
        self.nf, self.ns = len(F), len(self.SIDE)
        self.g, self.nr = [], []
        n = len(self.cols)
        for i, (lo, hi) in enumerate(self.cols):
            p, q = self.cols[max(i - 1, 0)], self.cols[min(i + 1, n - 1)]
            along = (q[0] + q[1] - p[0] - p[1]) * ((1, 1, 1) if 0 < i < n - 1 else (1, 0, 0))
            nr = unit(np.cross(hi - lo, along))
            nr = nr if nr @ ((lo + hi) / 2 - (0, 1.2, 0.5)) > 0 else -nr
            bulge = 0.024 if i < self.nf or i > self.nf + self.ns - 2 else 0.018
            self.g.append([lo + (hi - lo) * w + nr * bulge * 4 * w * (1 - w) for w in self.W])
            self.nr.append(nr)

    def point(self, where, f, w, d):
        """Point on the windshield ("front") or backlight ("rear") at a fraction of the half width (sign = side) and height."""
        ids = list(range(self.nf)) if where == "front" else list(range(len(self.g) - 1, len(self.g) - 1 - self.nf, -1))
        af = abs(f)
        j = min(int(np.searchsorted(F, af, side="right")) - 1, len(F) - 2)
        u = (af - F[j]) / (F[j + 1] - F[j])
        k = min(int(np.searchsorted(self.W, w, side="right")) - 1, len(self.W) - 2)
        v = (w - self.W[k]) / (self.W[k + 1] - self.W[k])
        q = [self.g[i][k] * (1 - v) + self.g[i][k + 1] * v for i in (ids[j], ids[j + 1])]
        nr = self.nr[ids[j]] * (1 - u) + self.nr[ids[j + 1]] * u
        return (q[0] * (1 - u) + q[1] * u + nr * d) * (math.copysign(1, f), 1, 1)


GH = Greenhouse()


def emit_greenhouse(b):
    o = GH.nf - 1                                                                          # index of side column 0
    last = o + GH.ns                                                                       # rear corner column
    panes = [(0, o - 1), (o + 1, o + 4), (o + 5, o + 7), (o + 8, o + 10), (last + 1, len(GH.g) - 1)]
    nw = len(GH.W)
    for s in (-1, 1):
        for i in range(len(GH.g) - 1):
            pane = next((p for p in panes if p[0] <= i < p[1]), None)
            out = flip(s, GH.nr[i] + GH.nr[i + 1])
            for k in range(nw - 1):
                q = [flip(s, p) for p in (GH.g[i][k], GH.g[i + 1][k], GH.g[i + 1][k + 1], GH.g[i][k + 1])]
                if k == 0:
                    key = "gloss"
                elif pane and k < nw - 2:
                    continue
                elif i < o:
                    key = "roof"
                elif i >= last:
                    key = "gloss"                                                          # applique beside and above the backlight
                elif k == nw - 2 or i == o or i >= o + 10:
                    key = "paint:side"
                else:
                    key = "gloss"                                                          # B and C pillars
                b.put(q, key, out)
                if k and not pane:                                                         # trim on the cabin side
                    b.sw([p - flip(s, GH.nr[j]) * 0.022 for p, j in zip(q, (i, i + 1, i + 1, i))], "liner", -out)
        for i in range(len(GH.g) - 1):                                                     # cabin side of the belt: closes the gap down to the trims and the dash
            deep = 0.10 if i < o else 0.035
            q = [GH.g[j][1] - GH.nr[j] * 0.010 for j in (i, i + 1)]
            q += [GH.g[j][1] - unit(GH.nr[j] * (1, 0, 1)) * deep - (0, 0.080, 0) for j in (i + 1, i)]
            b.sw([flip(s, p) for p in q], "dash", flip(s, (0, 0.6, 0) - unit((GH.nr[i] + GH.nr[i + 1]) * (1, 0, 1))))
        for i0, i1 in panes:
            flush = i0 == 0 or i0 > last
            d = 0.0 if flush else 0.009
            k0, k1 = 1, nw - 2

            def at(i, k, dd):
                return flip(s, GH.g[i][k] - GH.nr[i] * dd)
            for i in range(i0, i1):
                for k in range(k0, k1):
                    b.glass([at(i, k, d), at(i + 1, k, d), at(i + 1, k + 1, d), at(i, k + 1, d)], flip(s, GH.nr[i]))
            if flush:
                continue
            mid = flip(s, (GH.g[i0][2] + GH.g[i1][3]) / 2)                                 # reveals: side glass sits 9 mm deep
            loop = [(i, k0) for i in range(i0, i1)] + [(i1, k) for k in range(k0, k1)] + [(i, k1) for i in range(i1, i0, -1)] + [(i0, k) for k in range(k1, k0, -1)]
            for a, c in zip(loop, loop[1:] + loop[:1]):
                q = [at(*a, 0), at(*c, 0), at(*c, d), at(*a, d)]
                b.sw(q, "gloss", mid - (q[0] + q[1]) / 2)


def roof_grid():
    o = GH.nf - 1
    rows = [[GH.cols[j][1] for j in range(GH.nf)]]
    for i in range(1, GH.ns):
        e = GH.cols[o + i][1]
        yc = GH.MID_Y(e[2])
        rows.append([np.array((e[0] * f, e[1] + (yc - e[1]) * (1 - f ** 3.2), e[2] + (1 - f * f) * (-0.06 if i < 3 else 0.04 if i > 8 else 0.0))) for f in F])
    rows.append([GH.cols[len(GH.cols) - 1 - j][1] for j in range(GH.nf)])
    return np.array(rows)


def roof_y(x, z):
    """Height of the roof facets."""
    g = ROOF_G
    for i in range(len(g) - 1):
        for j in range(len(F) - 1):
            q = (g[i, j], g[i, j + 1], g[i + 1, j + 1], g[i + 1, j])
            for tri in ((q[0], q[1], q[2]), (q[0], q[2], q[3])):
                m = np.array([[p[0], p[2], 1] for p in tri])
                if abs(np.linalg.det(m)) < 1e-9:
                    continue
                w = np.linalg.solve(m.T, (abs(x), z, 1))
                if w.min() > -1e-6:
                    return float(sum(k * p[1] for k, p in zip(w, tri)))
    raise ValueError((x, z))


ROOF_G = roof_grid()
RAIL_X = 0.575
BARS = (0.16, 1.18)                       # z of the two rack crossbars
BAR_Z = 0.16                              # the light bar rides on the front one


def emit_roof(b):
    g = ROOF_G
    for s in (-1, 1):
        for i in range(len(g) - 1):
            for j in range(len(F) - 1):
                b.put([flip(s, p) for p in (g[i, j], g[i, j + 1], g[i + 1, j + 1], g[i + 1, j])], "roof", (0, 1, 0))
        for i0, i1 in ((0, 3), (3, 6), (6, 9), (9, len(g) - 1)):                           # headliner
            for j0, j1 in ((0, 2), (2, 5)):
                b.sw([flip(s, g[i, j] - (0, 0.030, 0)) for i, j in ((i0, j0), (i0, j1), (i1, j1), (i1, j0))], "liner", (0, -1, 0))
        # Unit number for the helicopter and for dispatch cameras
        for j0, j1 in ((0, 1), (1, 2)):
            for i0 in (7, 8):
                q = [flip(s, g[i, j] + (0, 0.004, 0)) for i, j in ((i0 + 1, j0), (i0 + 1, j1), (i0, j1), (i0, j0))]
                z0, z1 = g[9, 0][2], g[7, 0][2]
                b.fit(q, "sup14", [(0.5 + s * fx * 0.5 / 0.5, min(max((p[2] - z0) / (z1 - z0), 0), 1)) for fx, p in zip((F[j0], F[j1], F[j1], F[j0]), q)], (0, 1, 0), "TriMetSUV_Paint")
        # Raised rails on four feet, two crossbars between them
        zs = (-0.02, 0.10, 0.70, 1.30, 1.58, 1.68)
        ys = [roof_y(RAIL_X, z) for z in zs]
        b.tube([(s * RAIL_X, y + h, z) for y, z, h in zip(ys, zs, (0.004, 0.040, 0.046, 0.044, 0.036, 0.002))], 0.0125, "gunmetal", 6)
        for z in (0.10, 0.70, 1.30):
            y = roof_y(RAIL_X, z)
            b.box((s * RAIL_X - 0.013, y - 0.004, z - 0.035), (s * RAIL_X + 0.013, y + 0.034, z + 0.035), "plastic", skip="-y+y")
    for z in BARS:
        b.box((-RAIL_X, 1.704, z - 0.022), (RAIL_X, 1.722, z + 0.022), "gunmetal")
        for s in (-1, 1):                                                                  # clamps down to the rails
            b.box((s * RAIL_X - 0.020, roof_y(RAIL_X, z) + 0.026, z - 0.030), (s * RAIL_X + 0.020, 1.726, z + 0.030), "plastic", skip="-y")
    emit_spoiler(b)
    emit_lightbar_housing(b)
    # Transit radio whip, raked back so that it clears the garage door; GPS puck
    y = roof_y(0.0, 1.52)
    b.lathe([(-0.004, 0.030), (0.012, 0.028), (0.024, 0.012), (0.024, 0.0)], 10, lambda i: "plastic", (0, y, 1.52), (0, 1, 0), (1, 0, 0))
    b.tube([(0, y + 0.020, 1.52), (0, y + 0.050, 1.545), (0, HEIGHT - 0.008, 1.80)], 0.0045, "plastic", 5)
    y = roof_y(0.26, 1.45)
    b.lathe([(-0.006, 0.042), (0.012, 0.040), (0.022, 0.026), (0.022, 0.0)], 10, lambda i: "gloss", (0.26, y, 1.45), (0, 1, 0), (1, 0, 0))


def emit_spoiler(b):
    """Rear roof spoiler with the third brake light in its trailing edge."""
    back = ROOF_G[-1]
    for s in (-1, 1):
        rows = []
        for j, f in enumerate(F):
            p = back[j]
            x = p[0] * (1.0 if f < 1 else 0.985)
            tip = np.array((x * 0.985, p[1] - 0.022 - 0.010 * f, 2.215 - 0.085 * f ** 3))
            rows.append([p + (0, 0.001, -0.02), tip, tip - (0, 0.024, 0.006), np.array((p[0] * 0.98, p[1] - 0.045, p[2] + 0.030))])
        for j in range(len(F) - 1):
            for k, (key, f) in enumerate((("roof", (0, 1, 0)), ("roof", (0, 0, 1)), ("gloss", (0, -1, 0)))):
                if k == 1 and j == 0:
                    key = "red"
                b.put([flip(s, p) for p in (rows[j][k], rows[j + 1][k], rows[j + 1][k + 1], rows[j][k + 1])], key, f)
        b.put([flip(s, p) for p in rows[-1]], "roof", (s, 0, 0))


# Lens modules across the light bar: (x0, x1, amber?)
MODULES = [(-0.535, -0.400, True), (-0.392, -0.268, True), (-0.260, -0.136, True), (-0.128, -0.004, False), (0.004, 0.128, False), (0.136, 0.260, True), (0.268, 0.392, True), (0.400, 0.535, True)]
LENS_Y = (1.772, HEIGHT)


def lens_module(b, x0, x1, key, fit):
    """One low-profile lens: a rounded ridge across Z."""
    y0, y1 = LENS_Y
    end = x0 < -0.5, x1 > 0.5
    prof = [(-0.128, 0.0), (-0.132, 0.45), (-0.105, 0.88), (-0.055, 1.0), (0.055, 1.0), (0.105, 0.88), (0.132, 0.45), (0.128, 0.0)]
    rings = []
    for x, squeeze in ((x0, end[0]), (x1, end[1])):
        k = 0.72 if squeeze else 1.0
        rings.append(np.array([(x, y0 + (y1 - y0) * h * (0.90 if squeeze else 1.0), BAR_Z + z * k) for z, h in prof]))
    A, B = rings
    mid = (A.mean(0) + B.mean(0)) / 2
    for j in range(len(prof) - 1):
        q = np.array([A[j], B[j], B[j + 1], A[j + 1]])
        if fit:
            v0, v1 = j / (len(prof) - 1), (j + 1) / (len(prof) - 1)
            b.fit(q, key, [(0, v0), (1, v0), (1, v1), (0, v1)], q.mean(0) - mid)
        else:
            b.sw(q, key, q.mean(0) - mid)
    b.sw(A, key, (-1, 0, 0))
    b.sw(B, key, (1, 0, 0))


def emit_lightbar_housing(b):
    y = (1.738, 1.760, LENS_Y[0])
    rings = []
    for yy, hx, hz in ((y[0], 0.50, 0.105), (y[1], 0.548, 0.138), (y[2], 0.545, 0.136)):
        rings.append([(sx * (hx - c * 0.10), yy, BAR_Z + sz * (hz - d * 0.035)) for sx, sz, c, d in ((-1, -1, 0, 1), (-1, -1, 1, 0), (1, -1, 1, 0), (1, -1, 0, 1), (1, 1, 0, 1), (1, 1, 1, 0), (-1, 1, 1, 0), (-1, 1, 0, 1))])
    b.loft(rings, "gloss")
    for x0, x1, amber in MODULES:
        if not amber:
            lens_module(b, x0, x1, "clearlens", False)
    for s in (-1, 1):                                                                       # rack clamps
        b.box((s * 0.44 - 0.02, 1.705, BAR_Z - 0.05), (s * 0.44 + 0.02, 1.742, BAR_Z + 0.05), "steel")
        y0 = S(t_x(0.33), 0.79)
        b.box((s * 0.33 - 0.066, 0.772, y0[2] - 0.002), (s * 0.33 + 0.066, 0.818, y0[2] + 0.040), "plastic", skip="+z")
        p = GH.point("rear", s * 0.50, 0.86, -0.040)
        b.box((p[0] - 0.100, p[1] - 0.022, p[2] - 0.040), (p[0] + 0.100, p[1] + 0.022, p[2]), "plastic", skip="+z")


def emit_strobes(b):
    for x0, x1, amber in MODULES:
        if amber:
            lens_module(b, x0, x1, "strobe", True)
    for s in (-1, 1):
        z = S(t_x(0.33), 0.79)[2] - 0.002
        strobe_face(b, s * 0.33, 0.795, z, 0.058, 0.017, -1)
        p = GH.point("rear", s * 0.50, 0.86, -0.040)
        strobe_face(b, p[0], p[1], p[2], 0.092, 0.016, 1)


def strobe_face(b, x, y, z, hx, hy, d):
    """Shallow bevelled lens on a surface strobe, facing d * Z."""
    out, back = z + d * 0.010, z
    q = [(-1, -1), (1, -1), (1, 1), (-1, 1)]
    f = [(x + u * (hx - 0.006), y + v * (hy - 0.006), out) for u, v in q]
    r = [(x + u * hx, y + v * hy, back) for u, v in q]
    b.fit(f, "strobe", [(0, 0), (1, 0), (1, 0.5), (0, 0.5)], (0, 0, d))
    for i in range(4):
        j = (i + 1) % 4
        b.fit([r[i], r[j], f[j], f[i]], "strobe", [(0, 0), (1, 0), (1, 0.1), (0, 0.1)], ((q[i][0] + q[j][0]) * 0.5, (q[i][1] + q[j][1]) * 0.5, d * 0.1))


# =============================================================================
# INTERIOR
# =============================================================================

def padded(b, stations, axis, key="fabric"):
    """Seat cushion or backrest. stations: (position along axis, centre of the other axis, width, thickness). The open side has bolsters."""
    sec = ((-0.50, -0.34), (-0.40, -0.66), (-0.24, -0.36), (0.24, -0.36), (0.40, -0.66), (0.50, -0.34), (0.50, 0.36), (0.38, 0.50), (-0.38, 0.50), (-0.50, 0.36))
    rings = []
    for a, c, w, d in stations:
        rings.append([(x * w, a, c + q * d) if axis == "y" else (x * w, c - q * d, a) for x, q in sec])
    b.loft(rings, key, key_of=lambda i, j: key if j in (1, 2, 3) else "trim")          # cloth insert, vinyl bolsters and back


def emit_seat(b, x, z):
    with b.at(move(x, 0, z)):
        b.box((-0.20, FLOOR, -0.20), (0.20, 0.56, 0.18), "plastic", skip="-y")
        padded(b, [(-0.27, 0.615, 0.44, 0.10), (-0.24, 0.625, 0.50, 0.15), (0.05, 0.615, 0.52, 0.16), (0.22, 0.60, 0.48, 0.15)], "z")
        padded(b, [(0.62, 0.215, 0.46, 0.13), (0.78, 0.225, 0.52, 0.16), (1.06, 0.275, 0.53, 0.15), (1.22, 0.310, 0.40, 0.10)], "y")
        b.box((-0.125, 1.255, 0.285), (0.125, 1.415, 0.375), "trim", 0.028)
        for s in (-1, 1):
            b.tube([(s * 0.05, 1.20, 0.315), (s * 0.05, 1.27, 0.325)], 0.007, "chrome", 4, caps=False)


def emit_dash(b):
    prof = ((-1.00, 1.055), (-0.74, 1.072), (-0.60, 1.035), (-0.565, 0.965), (-0.60, 0.84), (-0.69, 0.70), (-1.00, 0.66))
    rings = [[(x, y - dy, z + dz) for z, y in prof] for x, dz, dy in ((-0.84, -0.03, 0.012), (-0.45, 0.0, 0.0), (0.0, 0.015, 0.0), (0.45, 0.0, 0.0), (0.84, -0.03, 0.012))]
    b.loft(rings, "dash")
    b.sw([(-0.84, FLOOR, -0.80), (0.84, FLOOR, -0.80), (0.84, 0.72, -0.72), (-0.84, 0.72, -0.72)], "carpet", (0, 0, 1))
    b.box((-0.80, 0.895, -0.590), (0.80, 0.907, -0.560), "alloy", skip="-z")               # trim blade across the dash
    for x in (-0.74, -0.18, 0.18, 0.74):                                                   # air vents
        b.sw([(x - 0.055, 0.925, -0.566), (x + 0.055, 0.925, -0.566), (x + 0.055, 0.975, -0.561), (x - 0.055, 0.975, -0.561)], "mesh", (0, 0, 1))
    # Driver: binnacle, wheel, column
    b.box((-0.56, 1.035, -0.74), (-0.24, 1.135, -0.60), "dash", 0.022)
    b.decal([(-0.54, 1.045, -0.597), (-0.26, 1.045, -0.597), (-0.26, 1.125, -0.599), (-0.54, 1.125, -0.599)], "cluster", (0, 0, 1))
    b.tube([(-0.40, 0.90, -0.62), (-0.40, 0.965, -0.43)], 0.032, "plastic", 6, caps=False)
    with b.at(move(-0.40, 0.985, -0.395), turn("x", -24)):
        b.tube([(0.182 * math.cos(a), 0.182 * math.sin(a), 0) for a in np.arange(16) * PI / 8], 0.0145, "rubber", 5, closed=True)
        b.box((-0.062, -0.050, -0.022), (0.062, 0.048, 0.016), "plastic", 0.014)
        for a in (0, 180, 270):
            with b.at(turn("z", a)):
                b.box((0.055, -0.017, -0.010), (0.176, 0.017, 0.004), "gunmetal", skip="-x+x")
    for x, y in ((-0.33, 0.50), (-0.47, 0.50)):                                            # pedals
        b.box((x - 0.035, y, -0.735), (x + 0.035, y + 0.10, -0.715), "steel", skip="-z")
    # Console, selector, factory screen
    b.box((-0.125, FLOOR, -0.70), (0.125, 0.66, 0.02), "dash", 0.020)
    b.box((-0.115, 0.60, 0.00), (0.115, 0.76, 0.30), "trim", 0.025)
    b.lathe([(0, 0.022), (0.035, 0.020), (0.040, 0.0)], 10, lambda i: "alloy", (-0.05, 0.66, -0.22), (0, 1, 0), (1, 0, 0))
    b.box((-0.135, 1.030, -0.585), (0.135, 1.185, -0.560), "gloss", 0.006)
    b.decal([(-0.127, 1.038, -0.559), (0.127, 1.038, -0.559), (0.127, 1.177, -0.559), (-0.127, 1.177, -0.559)], "infotainment", (0, 0, 1))


def emit_dispatch(b):
    """Supervisor equipment: CAD tablet on a pedestal arm, transit radio with a corded handset."""
    b.tube([(0.16, 0.50, -0.50), (0.19, 0.78, -0.42), (0.145, 0.885, -0.375)], 0.014, "steel", 6, caps=False)
    with b.at(move(0.13, 0.925, -0.345), turn("y", -24), turn("x", -16)):
        b.box((-0.150, -0.108, -0.014), (0.150, 0.108, 0.012), "rubber", 0.010)
        b.decal([(-0.130, -0.092, 0.0128), (0.130, -0.092, 0.0128), (0.130, 0.092, 0.0128), (-0.130, 0.092, 0.0128)], "tablet", (0, 0, 1))
    with b.at(move(0.0, 0.715, -0.560), turn("x", -30)):
        b.box((-0.092, -0.032, -0.05), (0.092, 0.032, 0.030), "plastic", 0.006)
        b.decal([(-0.086, -0.028, 0.0308), (0.086, -0.028, 0.0308), (0.086, 0.028, 0.0308), (-0.086, 0.028, 0.0308)], "radio", (0, 0, 1))
    with b.at(move(-0.085, 0.745, -0.43), turn("z", 14), turn("x", -18)):                  # handset in its clip
        b.box((-0.024, -0.055, -0.016), (0.024, 0.055, 0.016), "rubber", 0.008)
        b.sw([(-0.014, 0.008, 0.0166), (0.014, 0.008, 0.0166), (0.014, 0.040, 0.0166), (-0.014, 0.040, 0.0166)], "mesh", (0, 0, 1))
    coil = []
    for k in range(13):
        u = k / 12
        a = u * 2 * PI * 4
        coil.append((-0.085 + 0.15 * u + 0.011 * math.cos(a), 0.690 - 0.085 * math.sin(PI * u) + 0.011 * math.sin(a), -0.425 - 0.085 * u))
    b.tube(coil, 0.0038, "rubber", 3, caps=False)


def emit_cargo(b):
    for k, (x, z) in enumerate(((0.47, 1.90), (0.47, 1.90), (0.16, 1.96))):                # safety cones, two of them stacked
        y = CARGO + (0.075 if k == 1 else 0.0)
        with b.at(move(x, y, z), turn("y", 8 * k)):
            b.box((-0.135, 0, -0.135), (0.135, 0.022, 0.135), "rubber", skip="-y")
            b.lathe([(0.020, 0.102), (0.165, 0.073), (0.255, 0.056), (0.300, 0.047), (0.350, 0.037), (0.430, 0.022), (0.430, 0.0)], 10,
                    lambda i: ("cone", "reflect", "cone", "reflect", "cone", "void")[i], (0, 0, 0), (0, 1, 0), (1, 0, 0))
    with b.at(move(-0.36, CARGO, 1.84), turn("y", 6)):                                     # hi-vis gear bag
        rings = []
        for x, k in ((-0.30, 0.82), (-0.27, 1.0), (0.27, 1.0), (0.30, 0.82)):
            rings.append([(x, 0.15 + (y - 0.15) * k, z * k) for y, z in ((0.0, -0.15), (0.20, -0.16), (0.29, -0.10), (0.31, 0.0), (0.29, 0.10), (0.20, 0.16), (0.0, 0.15))])
        b.loft(rings, "lime")
        for d in (-1, 1):
            q = [(-0.265, 0.055, d * 0.1565), (0.265, 0.055, d * 0.1565), (0.265, 0.150, d * 0.1620), (-0.265, 0.150, d * 0.1620)]
            b.decal(q, "hivis", (0, 0, d))
            b.tube([(-0.11, 0.20, d * 0.162), (-0.09, 0.335, d * 0.075), (0.09, 0.335, d * 0.075), (0.11, 0.20, d * 0.162)], 0.010, "rubber", 4, caps=False)


def emit_interior(b):
    for s in (-1, 1):
        b.sw([(0, FLOOR, -0.82), (s * 0.84, FLOOR, -0.82), (s * 0.84, FLOOR, 1.10), (0, FLOOR, 1.10)], "carpet", (0, 1, 0))
        b.sw([(0, CARGO, 1.10), (s * 0.86, CARGO, 1.10), (s * 0.84, CARGO, 2.30), (0, CARGO, 2.30)], "carpet", (0, 1, 0))
        b.sw([(0, FLOOR, 1.10), (s * 0.84, FLOOR, 1.10), (s * 0.86, CARGO, 1.10), (0, CARGO, 1.10)], "carpet", (0, 0, -1))
        # Door trims with an armrest, cargo side trims, hatch trim
        prof = ((0.830, FLOOR), (0.855, 0.62), (0.795, 0.700), (0.795, 0.735), (0.865, 0.760), (0.880, 1.00), (0.895, 1.088))
        stations = (-0.86, 0.27, 1.10)
        for z0, z1 in zip(stations, stations[1:]):
            for j, (p, q) in enumerate(zip(prof, prof[1:])):
                lift = [0.018 if zz > 0 and yy > 1.05 else 0 for zz, yy in ((z0, q[1]), (z1, q[1]))]
                b.sw([(s * p[0], p[1], z0), (s * p[0], p[1], z1), (s * q[0], q[1] + lift[1], z1), (s * q[0], q[1] + lift[0], z0)], ("dash", "trim", "trim", "trim", "dash", "dash")[j], (-s, 0.6 if j == 3 else 0, 0))
        b.sw([(s * 0.862, CARGO, 1.10), (s * 0.84, CARGO, 2.15), (s * 0.84, 1.130, 2.15), (s * 0.895, 1.106, 1.10)], "trim", (-s, 0, 0))
        b.sw([(s * 0.84, CARGO, 2.15), (s * 0.70, CARGO, 2.28), (s * 0.70, 1.135, 2.27), (s * 0.84, 1.130, 2.15)], "trim", (-s, 0, -1))
        b.sw([(0, CARGO, 2.33), (s * 0.70, CARGO, 2.28), (s * 0.70, 1.135, 2.27), (0, 1.135, 2.32)], "trim", (0, 0, -1))
        emit_seat(b, s * 0.415, -0.02)
    emit_dash(b)
    emit_dispatch(b)
    # Second row bench
    b.box((-0.62, FLOOR, 0.72), (0.62, 0.55, 1.05), "plastic", skip="-y")
    padded(b, [(0.60, 0.605, 1.26, 0.10), (0.63, 0.615, 1.34, 0.15), (0.90, 0.605, 1.36, 0.15), (1.06, 0.60, 1.34, 0.14)], "z")
    padded(b, [(0.62, 1.040, 1.30, 0.12), (0.76, 1.045, 1.36, 0.15), (1.04, 1.085, 1.36, 0.14), (1.19, 1.115, 1.26, 0.10)], "y")
    for x in (-0.42, 0.42):
        b.box((x - 0.12, 1.205, 1.085), (x + 0.12, 1.335, 1.165), "trim", 0.025)
    emit_cargo(b)
    b.box((-0.115, 1.505, -0.335), (0.115, 1.565, -0.310), "gloss", 0.008)                 # rear-view mirror
    b.sw([(-0.105, 1.511, -0.3093), (0.105, 1.511, -0.3093), (0.105, 1.559, -0.3093), (-0.105, 1.559, -0.3093)], "chrome", (0, 0, 1))


# =============================================================================
# WHEELS
# =============================================================================
SEGS = 24                                 # a multiple of 4: the tyre then touches the ground and measures the full radius


def emit_wheel(s):
    def go(b):
        b.xf = move(*b.pivot)
        r = WHEEL_R
        # Tyre, from the inner sidewall to the outer bead: shoulders, two circumferential grooves
        prof = [(-0.119, 0.300), (-0.110, 0.358), (-0.090, r - 0.002), (-0.040, r), (-0.033, r - 0.010), (-0.026, r), (0.026, r), (0.033, r - 0.010), (0.040, r),
                (0.090, r - 0.002), (0.110, 0.358), (0.119, 0.300), (0.106, 0.240)]
        wall = {0: (0.55, 1.0), 10: (1.0, 0.55), 11: (0.55, 0.0)}

        def cell(i, j, q, f):
            if s < 0:                                                                       # the profile runs backwards on the left
                i, q = len(prof) - 2 - i, [q[3], q[2], q[1], q[0]]
            u0, u1 = (j % 2) * 0.5, (j % 2) * 0.5 + 0.5
            if i in (3, 4, 6, 7):
                b.sw(q, "void", f)
                return True
            v0, v1 = wall.get(i) or [(h + 0.110) / 0.220 for h in (prof[i][0], prof[i + 1][0])]
            b.fit(q, "sidewall" if i in wall else "tread", [(u0, v0), (u1, v0), (u1, v1), (u0, v1)], f)
            return True
        b.lathe([(h * s, q) for h, q in prof][::s], SEGS, None, cell=cell)
        keys = ("alloy", "alloy", "gunmetal")
        face = [(0.106, 0.240), (0.116, 0.236), (0.104, 0.222), (-0.085, 0.212)]
        b.lathe([(h * s, q) for h, q in face][::s], SEGS, lambda i: keys[i if s > 0 else 2 - i])
        # Vented brake disc: swept face, slotted edge, hat
        x = -0.018
        ang = np.arange(SEGS) * 2 * PI / SEGS
        disc = [(s * x, 0.172 * math.sin(a), 0.172 * math.cos(a)) for a in ang]
        b.fit(disc, "rotor", [(0.5 + 0.5 * math.cos(a), 0.5 + 0.5 * math.sin(a)) for a in ang], (s, 0, 0))
        edge = [(x - 0.026, 0.172), (x, 0.172)]
        b.lathe([(h * s, q) for h, q in edge][::s], SEGS // 2, lambda i: "mesh")
        b.sw([(s * (x - 0.026), q[1], q[2]) for q in disc[::2]], "steel", (-s, 0, 0))
        for k in range(5):
            for d in (-1, 1):
                emit_spoke(b, s, 2 * PI * k / 5 + PI / 2, d)
        # Hub, centre cap, lug nuts
        hub = [(0.030, 0.082), (0.078, 0.076), (0.084, 0.066), (0.080, 0.034), (0.098, 0.031), (0.101, 0.0)]
        kh = ("gunmetal", "alloy", "gunmetal", "chrome", "blue")
        b.lathe([(h * s, q) for h, q in hub][::s], 10, lambda i: kh[i if s > 0 else 4 - i])
        for k in range(5):
            a = 2 * PI * (k + 0.5) / 5 + PI / 2
            o = np.array((s * 0.078, 0.053 * math.sin(a), 0.053 * math.cos(a)))
            b.lathe([(0, 0.0095), (0.018, 0.0085), (0.020, 0.0)], 6, lambda i: "chrome", o, (s, 0, 0), (0, 0, 1))
        b.xf = np.eye(4)
    return go


def emit_spoke(b, s, a, d):
    """Half of a twin spoke: machined face, charcoal flanks. Splays from the hub to the rim."""
    st = ((0.066, 0.016, 0.0120, 0.083), (0.140, 0.027, 0.0125, 0.098), (0.226, 0.050, 0.0155, 0.103))      # radius, offset from the spoke axis, half width, face x
    er, et = np.array((0, math.sin(a), math.cos(a))), np.array((0, math.cos(a), -math.sin(a)))
    rings = []
    for r, off, hw, x in st:
        c = er * r + et * off * d
        rings.append([c + et * w + (s * h, 0, 0) for w, h in ((-hw * 1.15, x - 0.040), (-hw, x - 0.006), (-hw * 0.62, x), (hw * 0.62, x), (hw, x - 0.006), (hw * 1.15, x - 0.040))])
    for A, B in zip(rings, rings[1:]):
        mid = (np.mean(A, 0) + np.mean(B, 0)) / 2 - (s * 0.01, 0, 0)
        for j in range(5):
            q = np.array([A[j], A[j + 1], B[j + 1], B[j]])
            b.sw(q, "alloy" if j == 2 else "gunmetal", q.mean(0) - mid if j != 2 else (s, 0, 0))


# =============================================================================
# BUILD
# =============================================================================
WHEELS = {"Wheel_FL": (-1, AXLE_F), "Wheel_FR": (1, AXLE_F), "Wheel_RL": (-1, AXLE_R), "Wheel_RR": (1, AXLE_R)}


def build_parts():
    parts = []

    def part(name, pivot, *emitters):
        m = Mesh(name, pivot)
        for e in emitters:
            e(m)
        parts.append(m)
    part("TriMet_SUV_Body", (0, 0, 0), emit_lower, emit_front, emit_rear, emit_sides, emit_hood, emit_greenhouse, emit_roof)
    part("TriMet_SUV_Interior", (0, 0, 0), emit_interior)
    part("Strobe_Amber", (0, 0, 0), emit_strobes)
    for name, (s, z) in WHEELS.items():
        part(name, (s * TRACK / 2, WHEEL_R, z), emit_wheel(s))
    return parts


def build():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    mats = build_materials()
    root = bpy.data.objects.new("v15_trimet_supervisor_suv", None)
    bpy.context.scene.collection.objects.link(root)
    for m in build_parts():
        print(f"    {m.name:20s} {m.tris():6,d} tris  {m.mats}")
        m.finish(mats, root)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", export_yup=True, export_materials="EXPORT", export_tangents=True)


# =============================================================================
# CHECKS: everything below is measured on the exported file
# =============================================================================

def check_file():
    data = OUT.read_bytes()
    jl = struct.unpack_from("<I", data, 12)[0]
    g = json.loads(data[20:20 + jl])
    blob = data[20 + jl + 8:]
    nodes = {n["name"]: n for n in g["nodes"]}
    missing = {"TriMet_SUV_Body", "TriMet_SUV_Interior", "Strobe_Amber", *WHEELS} - set(nodes)
    assert not missing, f"missing nodes {sorted(missing)}"
    tris, points = 0, {}
    for name, node in nodes.items():
        if "mesh" not in node:
            continue
        for p in g["meshes"][node["mesh"]]["primitives"]:
            tris += g["accessors"][p["indices"]]["count"] // 3
            a = g["accessors"][p["attributes"]["POSITION"]]
            v = g["bufferViews"][a["bufferView"]]
            xyz = np.frombuffer(blob, np.float32, a["count"] * 3, v.get("byteOffset", 0) + a.get("byteOffset", 0)).reshape(-1, 3)
            points.setdefault(name, []).append(xyz + np.array(node.get("translation", (0, 0, 0))))
    points = {k: np.vstack(v) for k, v in points.items()}
    every = np.vstack(list(points.values()))
    lo, hi = every.min(0), every.max(0)
    body = points["TriMet_SUV_Body"]
    body = body[~((body[:, 1] > 1.05) & (np.abs(body[:, 0]) > 0.90))]                       # without the door mirrors
    size = (np.ptp(body[:, 0]), hi[1], hi[2] - lo[2])
    print(f"\n  {OUT.name}: {len(data):,} bytes, {tris:,} tris, {len(g['materials'])} materials, {len(g['images'])} images")
    print(f"    width {size[0]:.3f} (over mirrors {hi[0] - lo[0]:.3f})  height {size[1]:.3f}  length {size[2]:.3f}  min_y {lo[1]:+.6f}")
    assert MIN_TRIS <= tris <= MAX_TRIS, tris
    assert abs(lo[1]) < 0.002, lo[1]
    for got, want in zip(size, (WIDTH, HEIGHT, LENGTH)):
        assert abs(got - want) < 0.006, (size, (WIDTH, HEIGHT, LENGTH))
    for name, (s, z) in WHEELS.items():
        at = np.array(nodes[name]["translation"])
        q = points[name]
        print(f"    {name} axle ({at[0]:+.3f}, {at[1]:.3f}, {at[2]:+.3f})  radius {np.ptp(q[:, 1]) / 2:.4f}  min_y {q[:, 1].min():+.6f}")
        assert np.allclose(at, (s * TRACK / 2, WHEEL_R, z), atol=1e-4), name
        assert abs(q[:, 1].min()) < 0.002 and abs(np.ptp(q[:, 1]) / 2 - WHEEL_R) < 0.002, name
    glass = next(m for m in g["materials"] if m["name"] == "TriMetSUV_Glass")
    assert glass["alphaMode"] == "BLEND" and abs(glass["pbrMetallicRoughness"]["baseColorFactor"][3] - 0.34) < 0.01
    strobe = g["meshes"][nodes["Strobe_Amber"]["mesh"]]["primitives"]
    assert len(strobe) == 1, "Strobe_Amber must be lenses only"
    names = " ".join(im["name"] for im in g["images"])
    assert all(k in names for k in ("albedo", "normal", "orm")), names
    for i, im in enumerate(g["images"]):
        bv = g["bufferViews"][im["bufferView"]]
        raw = blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]
        assert raw[:8] == b"\x89PNG\r\n\x1a\n", im["name"]
        png = kit.TMP / f"check_{i}.png"
        png.write_bytes(raw)
        img = bpy.data.images.load(str(png))
        img.colorspace_settings.name = "Non-Color"
        px = np.empty(len(img.pixels), np.float32)
        img.pixels.foreach_get(px)
        rgb = px.reshape(-1, img.channels)[:, :3] * 255
        print(f"    PNG {im['name']:22s} {img.size[0]}x{img.size[1]}  max RGB {rgb.max():5.1f}  mean {rgb.mean():5.1f}")
        assert rgb.max() >= MIN_PEAK, f"{im['name']} embedded black"
        assert img.size[0] == (ATLAS // 2 if "emission" in im["name"] else ATLAS), im["name"]
        bpy.data.images.remove(img)


# =============================================================================
# INSPECTION SHEET
# =============================================================================
VIEWS = (  # name, camera, target, lens (36 mm sensor)
    ("front_34", (-4.35, 1.75, -5.55), (0.0, 0.80, -0.25), 42),
    ("rear_34", (4.25, 1.95, 5.65), (0.0, 0.82, 0.25), 42),
    ("side_profile", (-9.2, 1.25, 0.0), (0.0, 0.90, 0.0), 58),
    ("interior_detail", (0.03, 1.46, 0.52), (-0.06, 0.92, -0.50), 20),
)


def cull_backfaces():
    """Cycles ignores backface culling; the game does not. Make the sheet show what the game shows."""
    for m in bpy.data.materials:
        if not (m.use_nodes and m.use_backface_culling):
            continue
        nt = m.node_tree
        out = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
        mx, tr, geo = (nt.nodes.new("ShaderNode" + k) for k in ("MixShader", "BsdfTransparent", "NewGeometry"))
        nt.links.new(geo.outputs["Backfacing"], mx.inputs[0])
        nt.links.new(out.inputs["Surface"].links[0].from_socket, mx.inputs[1])
        nt.links.new(tr.outputs[0], mx.inputs[2])
        nt.links.new(mx.outputs[0], out.inputs["Surface"])


def render(folder):
    folder.mkdir(parents=True, exist_ok=True)
    sc = bpy.context.scene
    cull_backfaces()

    def g2b(p):
        return Vector((p[0], -p[2], p[1]))

    def aim(ob, pos, at):
        ob.location = g2b(pos)
        ob.rotation_euler = (g2b(at) - g2b(pos)).to_track_quat("-Z", "Y").to_euler()
        sc.collection.objects.link(ob)
    w = bpy.data.worlds.new("studio")
    sc.world = w
    w.use_nodes = True
    bg = next(n for n in w.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs["Color"].default_value, bg.inputs["Strength"].default_value = (0.60, 0.66, 0.74, 1), 0.55
    for name, pos, size, power in (("top", (0, 5.5, 0), (3.0, 7.0), 420), ("left", (-6.5, 3.2, -3.5), (5.0, 2.2), 330), ("right", (6.5, 3.2, 3.5), (5.0, 2.2), 330)):
        light = bpy.data.lights.new(name, "AREA")
        light.shape, light.size, light.size_y, light.energy = "RECTANGLE", *size, power
        aim(bpy.data.objects.new(name, light), pos, (0, 0.7, 0))
    me = bpy.data.meshes.new("ground")
    me.from_pydata([(-40, -40, 0), (40, -40, 0), (40, 40, 0), (-40, 40, 0)], [], [(0, 1, 2, 3)])
    gm = bpy.data.materials.new("ground")
    gm.use_nodes = True
    p = next(n for n in gm.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    p.inputs["Base Color"].default_value, p.inputs["Roughness"].default_value = (0.16, 0.165, 0.175, 1), 0.45
    me.materials.append(gm)
    sc.collection.objects.link(bpy.data.objects.new("ground", me))
    cabin = bpy.data.lights.new("cabin", "AREA")                                           # dome lamp, for the interior view only
    cabin.size, cabin.energy = 0.5, 0.0
    aim(bpy.data.objects.new("cabin", cabin), (0, 1.60, 0.35), (0, 0.6, -0.1))
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    sc.render.engine = "CYCLES"
    sc.cycles.samples, sc.cycles.use_denoising = 32, True
    sc.cycles.transparent_max_bounces = 24
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 512, 384, 100
    sc.render.image_settings.file_format = "PNG"
    sc.view_settings.view_transform = "Standard"                                           # brand colours stay true
    sheet = np.zeros((768, 1024, 4), np.float32)
    for k, (name, pos, at, lens) in enumerate(VIEWS):
        cam.location = g2b(pos)
        cam.rotation_euler = (g2b(at) - cam.location).to_track_quat("-Z", "Y").to_euler()
        cam.data.lens, cam.data.clip_start = lens, 0.02
        cabin.energy = 9.0 if name == "interior_detail" else 0.0
        path = folder / (name + ".png")
        sc.render.filepath = str(path)
        bpy.ops.render.render(write_still=True)
        img = bpy.data.images.load(str(path))
        px = np.empty(len(img.pixels), np.float32)
        img.pixels.foreach_get(px)
        px = px.reshape(384, 512, img.channels)
        r, c = (1 - k // 2) * 384, (k % 2) * 512                                           # Blender images start at the bottom
        sheet[r:r + 384, c:c + 512, :3], sheet[r:r + 384, c:c + 512, 3] = px[..., :3], 1.0
        bpy.data.images.remove(img)
    img = bpy.data.images.new("sheet", 1024, 768, alpha=False)
    img.pixels.foreach_set(sheet.ravel())
    img.update()
    img.filepath_raw, img.file_format = str(folder / "sheet.png"), "PNG"
    img.save()
    print(f"  inspection sheet: {folder / 'sheet.png'}")


def main():
    try:
        build()
        check_file()
        if RENDER:
            render(RENDER)
    finally:
        shutil.rmtree(kit.TMP, ignore_errors=True)
    print("\n  v15_trimet_supervisor_suv.glb verified")


if __name__ == "__main__":
    main()
