"""
V16 PHASE 2 TESLA CYBERCAB AUTONOMOUS ROBOTAXI (Blender 5.3 + NumPy)

Run:
  /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 \
      --python scripts/build_v16_tesla_cybercab.py
      (adds a 2 x 2 Cycles inspection sheet:  -- --render /tmp/v16_cybercab_sheet)

Writes ONLY godot_sim/assets_v4/v15_car_tesla_cybercab.glb

Conventions (Godot space, metres): nose = -Z, right = +X, up = +Y, tyres on Y = 0, origin under the middle of the car.
Body 4.35 x 1.88 x 1.44 m, wheel radius 0.365, wheelbase 2.75, track 1.62.

Nodes: the exact 19-node v15_car_* crash contract (NODE_NAMES). Materials: Car_Paint, Car_Body_Parts, Car_Glass,
Headlight_Glass, Taillight_Glass.

How the shell works
  S(t, y)   lower body. t runs along the plan outline from the middle of the nose, down the side, to the middle of the tail.
  U(a, q)   everything above the shoulder crease. a = z at the shoulder; q = 0 shoulder, 1 foot of the side glass,
            2 roof rail, 3 centreline. Hood, windshield, roof, fastback and side glass are all cut out of this one surface.
Panels are windows on those two functions and take their normals from them, so reflections run unbroken over the shut lines.
Everything is built for +X and mirrored. There is no steering wheel, pedal or stalk anywhere in this file, on purpose.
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
from build_v8_pfr_gear import FONT_BLACK, FONT_SANS, raster_text  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "godot_sim/assets_v4/v15_car_tesla_cybercab.glb"
RENDER = Path(sys.argv[sys.argv.index("--render") + 1]) if "--render" in sys.argv else None
TMP = Path(tempfile.mkdtemp(prefix="v16_cybercab_", dir="/tmp"))
MIN_TRIS, MAX_TRIS, MIN_PEAK = 9500, 14500, 200
PI = math.pi

NODE_NAMES = [
    "Chassis_Body", "Interior_Cabin", "Engine_Bay", "Bumper_Front", "Bumper_Rear", "Hood", "Trunk_Tailgate",
    "Door_FL", "Door_FR", "Door_RL", "Door_RR", "Windshield",
    "Wheel_FL", "Wheel_FR", "Wheel_RL", "Wheel_RR", "Airbag_Driver", "Airbag_Passenger", "Airbag_Curtain",
]
MATERIALS = ("Car_Paint", "Car_Body_Parts", "Car_Glass", "Headlight_Glass", "Taillight_Glass")

# --- Dimensions ---------------------------------------------------------------------------------------------------
LENGTH, WIDTH, HEIGHT = 4.35, 1.88, 1.44
WHEEL_R, WHEELBASE, TRACK = 0.365, 2.75, 1.62
AXLE_F = -1.395
AXLE_R = AXLE_F + WHEELBASE
ARCH_R = 0.405
SILL, ROCK = 0.165, 0.265                 # bottom of the black skirt, bottom of the paint
FLOOR = 0.30
GAP = 0.0025                              # half a shut line
Z_BF, Z_FD, Z_DR, Z_RF, Z_BR = -1.85, -0.93, 0.47, 0.90, 1.81     # bumper | fender | door | quarter | rear fender | bumper
Z_COWL, Z_HEAD, Z_ROOF, Z_HATCH = -1.0, -0.20, 0.68, 0.72
TAIL_CUT = 0.62                           # the clamshell hatch ends here, the rear bumper begins


def hex3(s):
    return tuple(int(s[i:i + 2], 16) / 255 for i in (1, 3, 5))


GOLD = hex3("#CBB585")


# =============================================================================
# SMALL MATHS
# =============================================================================

def smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def lerp(a, b, t):
    return a + (b - a) * t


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
        q = min(max(float(q), x[0]), x[-1])
        i = min(max(int(np.searchsorted(x, q, side="right")) - 1, 0), len(x) - 2)
        t = (q - x[i]) / h[i]
        return float((1 + 2 * t) * (1 - t) ** 2 * y[i] + t * (1 - t) ** 2 * h[i] * m[i]
                     + t * t * (3 - 2 * t) * y[i + 1] + t * t * (t - 1) * h[i] * m[i + 1])
    return f


def turn(ax, deg, at=(0, 0, 0)):
    """Rotation about an axis through `at`, as a 4 x 4 matrix."""
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    i, j = {"x": (1, 2), "y": (2, 0), "z": (0, 1)}[ax]
    m = np.eye(4)
    m[i, i], m[i, j], m[j, i], m[j, j] = c, -s, s, c
    m[:3, 3] = np.array(at, float)
    return m


# =============================================================================
# ATLAS (2048 px)
# =============================================================================
ATLAS = 2048
TILE_PX = 256
TILE = ("tread", "sidewall", "cream", "grey", "carpet", "grain", "mesh", "fins")           # row 1, y = 512
TILE_M = {"cream": 0.30, "grey": 0.30, "carpet": 0.35, "grain": 0.40, "mesh": 0.16, "fins": 0.14}
SWATCH_PX = 128
SWATCH = {  # row 2, y = 768. name: (colour, roughness, metallic, emission)
    "gloss": ((0.022, 0.023, 0.026), 0.10, 0.0, 0.0), "void": ((0.016, 0.016, 0.018), 0.90, 0.0, 0.0),
    "rubber": ((0.055, 0.056, 0.060), 0.88, 0.0, 0.0), "alloy": ((0.80, 0.81, 0.83), 0.26, 0.92, 0.0),
    "steel": ((0.50, 0.51, 0.53), 0.40, 0.88, 0.0), "gunmetal": ((0.17, 0.175, 0.185), 0.38, 0.60, 0.0),
    "liner": ((0.80, 0.78, 0.74), 0.88, 0.0, 0.0), "dash": ((0.68, 0.66, 0.62), 0.66, 0.0, 0.0),
    "trim": ((0.36, 0.35, 0.34), 0.72, 0.0, 0.0), "bronze": ((0.72, 0.61, 0.42), 0.28, 0.85, 0.0),
    "orange": ((0.95, 0.36, 0.04), 0.45, 0.0, 0.0), "ambient": ((1.0, 0.90, 0.72), 0.30, 0.0, 0.85),
    "lens": ((0.05, 0.07, 0.12), 0.04, 0.2, 0.0), "nylon": ((0.93, 0.93, 0.91), 0.82, 0.0, 0.0),
    "belt": ((0.30, 0.295, 0.285), 0.80, 0.0, 0.0), "blue": ((0.10, 0.32, 0.62), 0.45, 0.0, 0.0),
}
DECAL = {  # name: (x, y, w, h)
    "screen": (512, 0, 1024, 512), "script": (1536, 0, 512, 96), "plate": (1536, 96, 256, 128), "compute": (1792, 96, 256, 128),
    "srs": (1536, 224, 128, 128), "doorpad": (1664, 224, 128, 128),
}
PAINT = (0, 0, 512, 512)
PAINT_M = 0.90


def box_of(key):
    """Pixel rectangle of a tile, swatch, decal or the paint."""
    if key == "paint":
        return PAINT
    if key in TILE:
        return TILE.index(key) * TILE_PX, 512, TILE_PX, TILE_PX
    if key in SWATCH:
        return list(SWATCH).index(key) * SWATCH_PX, 768, SWATCH_PX, SWATCH_PX
    return DECAL[key]


def grid(h, w):
    return np.mgrid[0:h, 0:w].astype(np.float64) + 0.5


def noise(n, cells, seed):
    """Tiling value noise, 0..1."""
    g = np.random.default_rng(seed).random((cells, cells))
    t = np.arange(n) / n * cells
    i = t.astype(int)
    f = t - i
    f = f * f * (3 - 2 * f)
    j = (i + 1) % cells
    a = g[np.ix_(i, i)] * (1 - f)[None] + g[np.ix_(i, j)] * f[None]
    b = g[np.ix_(j, i)] * (1 - f)[None] + g[np.ix_(j, j)] * f[None]
    return a * (1 - f)[:, None] + b * f[:, None]


def mix(img, col, m):
    img += (np.array(col, float) - img) * np.clip(m, 0, 1)[..., None]


class Maps:
    def __init__(self):
        n = ATLAS
        self.alb = np.full((n, n, 3), 0.5)
        self.nrm = np.ones((n, n, 3)) * (0.5, 0.5, 1.0)
        self.orm = np.ones((n, n, 3)) * (1.0, 0.5, 0.0)
        self.emi = np.zeros((n, n, 3))

    def view(self, key):
        x, y, w, h = box_of(key)
        s = np.s_[y:y + h, x:x + w]
        return self.alb[s], self.nrm[s], self.orm[s], self.emi[s]

    @staticmethod
    def relief(nrm, height, k):
        """Heights in pixels to a tangent space normal map (OpenGL, +Y up), one region at a time so borders stay clean."""
        gy, gx = np.gradient(height)
        n = np.dstack([-gx * k, gy * k, np.ones_like(height)])
        nrm[:] = n / np.linalg.norm(n, axis=2, keepdims=True) * 0.5 + 0.5


def paint_surfaces(m):
    for key, (rgb, ro, me, em) in SWATCH.items():
        a, _, o, e = m.view(key)
        a[:], o[:], e[:] = rgb, (1.0, ro, me), np.array(rgb) * em
    # Champagne clearcoat: a fine metallic flake in the base coat, nothing that could read as a pattern
    a, _, o, _ = m.view("paint")
    flake = np.random.default_rng(5).random((512, 512))
    a[:] = np.array(GOLD) * (1 + 0.030 * (flake - 0.5))[..., None]
    o[:] = 1.0, 0.16, 0.68
    n = TILE_PX
    y, x = grid(n, n)
    fine = noise(n, 128, 7)
    gray = np.ones((n, n, 3))

    def tile(key, alb, rough, metal=0.0, height=None, k=1.0, ao=None):
        a, nr, o, _ = m.view(key)
        a[:] = np.clip(alb, 0, 1)
        o[..., 0], o[..., 1], o[..., 2] = 1.0 if ao is None else ao, rough, metal
        if height is not None:
            m.relief(nr, height, k)
    # Tread: u runs round the tyre, v across it. Low rolling resistance blocks with sipes
    u, v = x / n * 4, y / n
    shift, skew = np.floor(v * 4) * 0.41, (v * 4 % 1 - 0.5) * 0.30
    groove = smooth(0.44, 0.47, np.abs((u + shift + skew) % 1 - 0.5))
    rib = smooth(0.045, 0.025, np.abs((v * 4 + 0.5) % 1 - 0.5)) * (v > 0.1) * (v < 0.9)
    sipe = 0.5 * smooth(0.03, 0.012, np.abs(((u + shift + skew) * 3) % 1 - 0.5))
    low = np.maximum.reduce([groove, rib, sipe])
    tile("tread", gray * (0.064 - 0.044 * low + 0.012 * fine)[..., None], 0.90, 0.0, -4 * low, 0.8, 1 - 0.6 * low)
    rings = sum(smooth(0.014, 0.005, np.abs(v - q)) for q in (0.16, 0.52, 0.86))           # v from bead to shoulder
    tile("sidewall", gray * (0.050 + 0.020 * rings + 0.008 * fine)[..., None], 0.82, 0.0, 1.5 * rings, 0.8)
    # Vegan leather, cream and warm grey, with a soft pebble grain
    grain = noise(n, 64, 21) + 0.5 * noise(n, 128, 22)
    tile("cream", np.array((0.905, 0.875, 0.815)) * (0.97 + 0.03 * grain)[..., None], 0.56, 0.0, grain, 0.35)
    pin = smooth(3.0, 1.6, np.hypot(x % 16 - 8, y % 16 - 8))
    tile("grey", np.array((0.60, 0.575, 0.54)) * (0.97 + 0.04 * grain)[..., None] * (1 - 0.45 * pin)[..., None], 0.66, 0.0, -1.5 * pin, 0.5)
    pile = np.random.default_rng(3).random((n, n))
    tile("carpet", np.array((0.54, 0.52, 0.485)) * (0.80 + 0.40 * pile)[..., None], 0.97, 0.0, pile, 0.5)
    tile("grain", gray * (0.050 + 0.014 * grain)[..., None], 0.66, 0.0, grain, 0.40)
    cell = np.maximum(np.abs((x + y) / 16 % 1 - 0.5), np.abs((x - y) / 16 % 1 - 0.5))
    web = smooth(0.36, 0.42, cell)
    tile("mesh", gray * (0.012 + 0.070 * web)[..., None], 0.55, 0.0, web * 2, 0.8)
    fin = smooth(0.18, 0.28, np.abs(x / 32 % 1 - 0.5))
    tile("fins", gray * (0.16 + 0.46 * fin)[..., None], 0.40, 0.80, fin * 4, 0.7, 0.5 + 0.5 * fin)


def text(img, s, cx, cy, col, width=None, height=None, font=FONT_SANS, emit=None, glow=0.9):
    """Anti-aliased text centred on (cx, cy) pixels."""
    h, w, _ = img.shape
    k = 3
    m = raster_text((h * k, w * k), s, cx * k, cy * k, font, width=width * k if width else None, height=height * k if height else None)
    m = m.reshape(h, k, w, k).mean((1, 3))
    mix(img, col, m)
    if emit is not None:
        mix(emit, tuple(c * glow for c in col), m)


def segment(xx, yy, p, q):
    """Distance from every pixel to a line segment."""
    dx, dy = q[0] - p[0], q[1] - p[1]
    t = np.clip(((xx - p[0]) * dx + (yy - p[1]) * dy) / (dx * dx + dy * dy), 0, 1)
    return np.hypot(xx - p[0] - t * dx, yy - p[1] - t * dy)


def paint_screen(m):
    """The 21 inch lounge display: route map on the left, trip card on the right."""
    a, _, o, e = m.view("screen")
    h, w, _ = a.shape
    yy, xx = grid(h, w)
    white, dim, gold, teal = (0.96, 0.97, 0.98), (0.56, 0.60, 0.66), (0.96, 0.80, 0.50), (0.20, 0.80, 0.95)
    a[:], e[:], o[:] = (0.030, 0.036, 0.048), (0.020, 0.025, 0.036), (1.0, 0.07, 0.0)

    def both(col, k, glow=0.85):
        mix(a, col, k)
        mix(e, tuple(c * glow for c in col), k)

    def card(x0, y0, x1, y1, col, r=14, glow=0.85):
        d = np.hypot(np.maximum(np.abs(xx - (x0 + x1) / 2) - (x1 - x0) / 2 + r, 0), np.maximum(np.abs(yy - (y0 + y1) / 2) - (y1 - y0) / 2 + r, 0)) - r
        both(col, smooth(0.8, -0.8, d), glow)

    def label(s, cx, cy, col, width=None, height=None, font=FONT_SANS):
        text(a, s, cx, cy, col, width, height, font, emit=e)
    card(0, 0, w, 64, (0.075, 0.088, 0.112), 0)
    label("CYBERCAB AUTONOMOUS \u2022 PORTLAND SE HAWTHORNE ETA 4 MIN", w / 2, 32, white, width=w * 0.95)
    # Map: the SE Portland street grid, the river, the route along Hawthorne
    inside = (xx > 16) & (xx < 624) & (yy > 80) & (yy < 496)
    both((0.085, 0.105, 0.125), inside * 1.0, 0.6)
    river = np.abs(xx - 96 - 18 * np.sin(yy / 90)) < 42
    both((0.07, 0.24, 0.38), (inside & river) * 1.0, 0.7)
    for k in range(11):
        both((0.20, 0.235, 0.27), inside * smooth(2.0, 1.0, np.abs(xx - 172 - k * 44)) * 1.0, 0.6)
    for k in range(9):
        both((0.20, 0.235, 0.27), inside * smooth(2.0, 1.0, np.abs(yy - 104 - k * 46)) * (~river | (k % 3 == 1)), 0.6)
    both((0.13, 0.30, 0.20), (inside & (np.abs(xx - 500) < 42) & (np.abs(yy - 404) < 44)) * 1.0, 0.6)              # Mt Tabor side park
    path = [(60, 426), (172, 426), (172, 288), (560, 288)]
    d = np.minimum.reduce([segment(xx, yy, p, q) for p, q in zip(path, path[1:])])
    both((0.10, 0.36, 0.52), inside * smooth(11, 9, d), 0.8)
    both(teal, inside * smooth(6, 4.5, d), 1.0)
    car = np.hypot(xx - 300, yy - 288)
    both(white, smooth(17, 15.5, car))
    both(gold, smooth(12, 10.5, car), 1.0)
    pin = np.hypot(xx - 560, yy - 288)
    both((0.98, 0.34, 0.26), smooth(14, 12.5, pin), 1.0)
    both(white, smooth(6, 4.5, pin), 1.0)
    label("SE HAWTHORNE BLVD", 440, 262, white, width=220)
    label("WILLAMETTE", 96, 470, (0.45, 0.68, 0.85), width=110)
    # Trip card
    card(640, 80, 1008, 300, (0.085, 0.100, 0.128))
    label("ETA", 690, 112, dim, height=20)
    label("4 MIN", 824, 190, white, width=300, font=FONT_BLACK)
    label("SE HAWTHORNE & 37TH", 824, 270, gold, width=300)
    for k, (s, t) in enumerate((("SPEED", "24 MPH"), ("CABIN", "70 F"))):
        x0 = 640 + 190 * k
        card(x0, 314, x0 + 178, 400, (0.085, 0.100, 0.128))
        label(s, x0 + 89, 336, dim, height=14)
        label(t, x0 + 89, 371, white, height=24)
    card(640, 414, 1008, 496, (0.10, 0.42, 0.30))
    label("AUTONOMOUS", 824, 455, white, width=270, font=FONT_BLACK)


def paint_decals(m):
    a, _, o, _ = m.view("script")                                                          # tail lettering on the paint
    a[:], o[:] = GOLD, (1.0, 0.16, 0.68)
    text(a, "CYBERCAB", 256, 48, (0.05, 0.05, 0.055), width=480, font=FONT_BLACK)
    a, _, o, _ = m.view("plate")
    h, w, _ = a.shape
    yy, xx = grid(h, w)
    a[:], o[:] = (0.74, 0.84, 0.91), (1.0, 0.35, 0.0)
    mix(a, (0.56, 0.71, 0.81), (yy > h * (0.60 - 0.10 * np.abs(np.sin(xx / w * 9)))) * 1.0)
    mix(a, (0.24, 0.50, 0.34), 0.55 * ((np.abs(xx - w / 2) < (yy - h * 0.2) * 0.24) & (yy > h * 0.2) & (yy < h * 0.84)))
    text(a, "OREGON", w / 2, h * 0.13, (0.06, 0.12, 0.30), width=w * 0.34, height=h * 0.14)
    text(a, "AV 2 042", w / 2, h * 0.55, (0.03, 0.07, 0.20), width=w * 0.84, height=h * 0.46)
    text(a, "AUTONOMOUS", w / 2, h * 0.90, (0.06, 0.12, 0.30), width=w * 0.44, height=h * 0.09)
    a, _, o, _ = m.view("compute")
    a[:], o[:] = (0.05, 0.052, 0.058), (1.0, 0.35, 0.3)
    text(a, "AUTONOMY COMPUTE", w / 2, 40, (0.92, 0.93, 0.95), width=w * 0.86)
    text(a, "HIGH VOLTAGE  400 V", w / 2, 88, (1.0, 0.66, 0.10), width=w * 0.80)
    a, _, o, _ = m.view("srs")
    a[:], o[:] = SWATCH["nylon"][0], (1.0, 0.82, 0.0)
    text(a, "SRS", 64, 48, (0.35, 0.36, 0.38), width=84, font=FONT_BLACK)
    text(a, "AIRBAG", 64, 88, (0.35, 0.36, 0.38), width=84)
    a, _, o, e = m.view("doorpad")                                                         # door release and help buttons
    a[:], o[:] = (0.05, 0.052, 0.056), (1.0, 0.20, 0.0)
    for cy, s in ((40, "OPEN"), (88, "HELP")):
        text(a, s, 64, cy, (0.95, 0.95, 0.93), width=74, emit=e, glow=0.6)


def packed_image(name, rgb, data):
    """Blender 5.3 embeds a black PNG when a generated image is packed directly: save -> reload -> pack."""
    path = TMP / f"{name}.png"
    h, w, _ = rgb.shape
    gen = bpy.data.images.new(name + "_gen", w, h, alpha=False)
    px = np.ones((h, w, 4), np.float32)
    px[..., :3] = np.flipud(np.clip(rgb, 0, 1))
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


def build_maps():
    m = Maps()
    paint_surfaces(m)
    paint_screen(m)
    paint_decals(m)
    used = 1024                                                                            # the lower half of the square is free: crop it
    return {"albedo": m.alb[:used], "normal": m.nrm[:used], "orm": np.clip(m.orm[:used], 0, 1), "emission": m.emi[:used]}


def build_materials():
    img = {k: packed_image("cybercab_" + k, v, k in ("normal", "orm")) for k, v in build_maps().items()}
    grp = bpy.data.node_groups.new("glTF Material Output", "ShaderNodeTree")
    grp.interface.new_socket("Occlusion", in_out="INPUT", socket_type="NodeSocketFloat")
    mats = {}
    for name in MATERIALS:
        mt = mats[name] = bpy.data.materials.new(name)
        mt.use_nodes = True
        mt.use_backface_culling = True
        nt = mt.node_tree
        b = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")

        def tex(k):
            t = nt.nodes.new("ShaderNodeTexImage")
            t.image = img[k]
            return t.outputs["Color"]

        def put(**kw):
            for k, v in kw.items():
                b.inputs[k.replace("_", " ")].default_value = v
        if name in ("Car_Paint", "Car_Body_Parts"):
            nt.links.new(tex("albedo"), b.inputs["Base Color"])
            sep = nt.nodes.new("ShaderNodeSeparateColor")
            nt.links.new(tex("orm"), sep.inputs["Color"])
            nt.links.new(sep.outputs["Green"], b.inputs["Roughness"])
            nt.links.new(sep.outputs["Blue"], b.inputs["Metallic"])
        if name == "Car_Paint":
            put(Coat_Weight=1.0, Coat_Roughness=0.03)
        elif name == "Car_Body_Parts":
            ao = nt.nodes.new("ShaderNodeGroup")
            ao.node_tree = grp
            nt.links.new(sep.outputs["Red"], ao.inputs["Occlusion"])
            bump = nt.nodes.new("ShaderNodeNormalMap")
            nt.links.new(tex("normal"), bump.inputs["Color"])
            nt.links.new(bump.outputs["Normal"], b.inputs["Normal"])
            nt.links.new(tex("emission"), b.inputs["Emission Color"])
            put(Emission_Strength=1.6)
        elif name == "Car_Glass":                                                          # one flat tint: no texture, so nothing can stripe
            put(Base_Color=(0.020, 0.025, 0.028, 1), Alpha=0.34, Roughness=0.04, Metallic=0.0)
            mt.surface_render_method = "BLENDED"
            mt.use_backface_culling = False
        elif name == "Headlight_Glass":
            put(Base_Color=(0.97, 0.98, 1.0, 1), Roughness=0.05, Emission_Color=(1, 1, 1, 1), Emission_Strength=2.2)
        else:
            put(Base_Color=(0.42, 0.004, 0.012, 1), Roughness=0.05, Coat_Weight=1.0, Coat_Roughness=0.02,
                Emission_Color=(1.0, 0.012, 0.022, 1), Emission_Strength=0.9)
    return mats


# =============================================================================
# MESH BUILDER (Godot space)
# =============================================================================

def newell(p):
    return np.cross(p, np.roll(p, -1, 0)).sum(0)


class Mesh:
    def __init__(self, name, pivot=(0, 0, 0)):
        self.name, self.pivot = name, np.array(pivot, float)
        self.v, self.f, self.uv, self.m, self.n, self.mats = [], [], [], [], [], []
        self.xf = np.eye(4)

    @contextmanager
    def at(self, *mats):
        old = self.xf
        for mt in mats:
            self.xf = self.xf @ mt
        yield self
        self.xf = old

    def face(self, pts, uvs, mat, facing, nrm=None):
        """Adds a polygon that looks along `facing`. Coincident corners are dropped. nrm: exact surface normals per corner."""
        p = np.array(pts, float)
        keep = [i for i in range(len(p)) if np.abs(p[i] - p[i - 1]).max() > 1e-6]
        if len(keep) < 3:
            return
        p, uvs = p[keep], [uvs[i] for i in keep]
        nrm = None if nrm is None else [nrm[i] for i in keep]
        area = newell(p)
        if np.linalg.norm(area) < 1e-9:
            return
        if area @ np.asarray(facing, float) < 0:
            p, uvs, nrm = p[::-1], uvs[::-1], nrm[::-1] if nrm is not None else None
        p = p @ self.xf[:3, :3].T + self.xf[:3, 3]
        if mat not in self.mats:
            self.mats.append(mat)
        i = len(self.v)
        self.v.extend(p)
        self.f.append(list(range(i, i + len(p))))
        self.uv.append(uvs)
        self.m.append(self.mats.index(mat))
        self.n.append([(0.0, 0.0, 0.0)] * len(p) if nrm is None else [tuple(self.xf[:3, :3] @ np.asarray(q, float)) for q in nrm])

    def put(self, pts, key, facing, nrm=None):
        """Polygon in any surface: paint, glass, headlight, taillight, or an atlas tile / swatch projected along its main axis."""
        if key in ("glass", "headlight", "taillight"):
            self.face(pts, [((i % 4 in (1, 2)) * 0.8 + 0.1, (i % 4 > 1) * 0.8 + 0.1) for i in range(len(pts))], {"glass": "Car_Glass", "headlight": "Headlight_Glass", "taillight": "Taillight_Glass"}[key], facing, nrm)
            return
        x0, y0, w, _ = box_of(key)
        pad = 24 if key in SWATCH else 5
        p = np.array(pts, float)
        q = p[:, [(2, 1), (0, 2), (0, 1)][int(np.argmax(np.abs(newell(p))))]]
        q = (q - q.min(0)) / (PAINT_M if key == "paint" else TILE_M.get(key, 0.6))
        q = q / np.maximum(1.0, q.max(0))
        span = w - 2 * pad
        self.face(p, [((x0 + pad + u * span) / ATLAS, 1 - (y0 + pad + (1 - v) * span) / 1024) for u, v in q],
                  "Car_Paint" if key == "paint" else "Car_Body_Parts", facing, nrm)

    def fit(self, pts, key, uvs, facing, mat="Car_Body_Parts", nrm=None):
        """Polygon with its own 0..1 coordinates inside a tile or decal (v up)."""
        x, y, w, h = box_of(key)
        self.face(pts, [((x + 1.5 + u * (w - 3)) / ATLAS, 1 - (y + 1.5 + (1 - v) * (h - 3)) / 1024) for u, v in uvs], mat, facing, nrm)

    def decal(self, pts, key, facing, mat="Car_Body_Parts"):
        """pts: bottom left, bottom right, top right, top left as read."""
        self.fit(pts, key, [(0, 0), (1, 0), (1, 1), (0, 1)], facing, mat)

    def box(self, lo, hi, key, bevel=0.0, skip=""):
        """Axis-aligned box by its corners; bevel cuts all twelve edges. skip (plain boxes only): faces left out, e.g. "-y"."""
        lo, hi = np.array(lo, float), np.array(hi, float)
        c, h = (lo + hi) / 2, np.abs(hi - lo) / 2

        def p(sgn, ax):
            return c + np.array(sgn, float) * (h - bevel * (np.arange(3) != ax))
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
                self.put(ring, key, k)
        if bevel <= 0:
            return
        for ax in range(3):
            a, b = [i for i in range(3) if i != ax]
            for u in (-1, 1):
                for v in (-1, 1):
                    e0, e1 = np.zeros(3), np.zeros(3)
                    e0[[ax, a, b]], e1[[ax, a, b]] = (-1, u, v), (1, u, v)
                    self.put([p(e0, a), p(e1, a), p(e1, b), p(e0, b)], key, (e0 + e1) / 2)
        for sx in (-1, 1):
            for sy in (-1, 1):
                for sz in (-1, 1):
                    q = (sx, sy, sz)
                    self.put([p(q, 0), p(q, 1), p(q, 2)], key, q)

    def loft(self, rings, key, caps=(True, True), key_of=None):
        """Closed rings with equal point counts, skinned. key_of(i, j) overrides the surface of a cell."""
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

    def tube(self, pts, r, key, segs=6, caps=True):
        p = [np.array(q, float) for q in pts]
        rings, up = [], None
        for i in range(len(p)):
            d = unit(p[min(i + 1, len(p) - 1)] - p[max(i - 1, 0)])
            if up is None:
                up = np.cross(d, (0, 1, 0) if abs(d[1]) < 0.9 else (1, 0, 0))
            up = unit(up - d * (up @ d))
            w = np.cross(d, up)
            rings.append([p[i] + (up * math.cos(t) + w * math.sin(t)) * r for t in (2 * PI * j / segs for j in range(segs))])
        self.loft(rings, key, (caps, caps))

    def tris(self):
        return sum(len(f) - 2 for f in self.f)

    def finish(self, mats, root):
        def g2b(p):
            return float(p[0]), float(-p[2]), float(p[1])
        bm = bmesh.new()
        uvl = bm.loops.layers.uv.new("UVMap")
        nl = bm.loops.layers.float_vector.new("exact_normal")
        vs = [bm.verts.new(g2b(v - self.pivot)) for v in self.v]
        for idx, uvs, mi, nn in zip(self.f, self.uv, self.m, self.n):
            f = bm.faces.new([vs[i] for i in idx])
            f.material_index, f.smooth = mi, True
            for lp, uv, n in zip(f.loops, uvs, nn):
                lp[uvl].uv = uv
                lp[nl] = g2b(n)
        bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=2e-5)
        bmesh.ops.dissolve_degenerate(bm, edges=bm.edges[:], dist=1e-5)
        bmesh.ops.triangulate(bm, faces=bm.faces[:])
        bm.normal_update()
        for e in bm.edges:
            e.smooth = len(e.link_faces) == 2 and e.calc_face_angle(0.0) < math.radians(38)
        me = bpy.data.meshes.new(self.name)
        bm.to_mesh(me)
        bm.free()
        # Body panels take the normals of the surface they were cut from; everything else keeps Blender's own
        exact, auto = (np.empty(len(me.loops) * 3, np.float32) for _ in range(2))
        layer = me.attributes["exact_normal"]
        layer.data.foreach_get("vector", exact)
        me.corner_normals.foreach_get("vector", auto)
        exact, auto = exact.reshape(-1, 3), auto.reshape(-1, 3)
        size = np.linalg.norm(exact, axis=1, keepdims=True)
        if (size > 0.5).any():
            me.normals_split_custom_set(np.where(size > 0.5, exact / np.maximum(size, 1e-6), auto).tolist())
        me.attributes.remove(me.attributes["exact_normal"])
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

def _outline():
    """Half plan outline at the widest height as a dense Catmull-Rom polyline [(x, z)], with t = arc length 0..1."""
    c = np.array([(0, -2.175), (0.34, -2.160), (0.60, -2.112), (0.755, -2.030), (0.858, -1.890), (0.908, -1.700), (0.928, -1.400), (0.922, -1.000),
                  (0.910, -0.400), (0.910, 0.200), (0.918, 0.800), (0.929, 1.250), (0.922, 1.550), (0.882, 1.800), (0.800, 1.980), (0.680, 2.080),
                  (0.48, 2.137), (0.24, 2.163), (0, 2.169)], float)
    c = np.vstack([c[1] * (-1, 1), c, c[-2] * (-1, 1)])
    out = []
    for p0, p1, p2, p3 in zip(c, c[1:], c[2:], c[3:]):
        for u in np.arange(40) / 40:
            out.append(0.5 * (2 * p1 + (p2 - p0) * u + (2 * p0 - 5 * p1 + 4 * p2 - p3) * u * u + (3 * p1 - p0 - 3 * p2 + p3) * u ** 3))
    out = np.array(out + [c[-2]])
    s = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(out, axis=0).T))])
    return out, s / s[-1]


LINE, LINE_T = _outline()
BELT = curve((-2.175, 0.662), (-2.0, 0.700), (-1.8, 0.756), (-1.4, 0.840), (-0.9, 0.876), (0, 0.897), (0.8, 0.914), (1.4, 0.924), (1.85, 0.916), (2.175, 0.905))
SECTION = curve((0, 0.935), (0.10, 0.962), (0.22, 0.978), (0.48, 0.982), (0.72, 0.998), (0.84, 1.0), (1.0, 0.972))      # half width, sill to shoulder
SHOULDER = SECTION(1.0)
NOSE_IN = curve((0.165, 0.090), (0.22, 0.040), (0.30, 0.010), (0.42, 0.0), (0.54, 0.006), (0.62, 0.020), (0.76, 0.048))
TAIL_IN = curve((0.165, 0.170), (0.25, 0.075), (0.33, 0.022), (0.45, 0.0), (0.62, 0.014), (0.76, 0.042), (0.86, 0.050), (0.905, 0.034), (0.93, 0.032))


def t_z(z):
    return float(np.interp(z, LINE[:, 1], LINE_T))


def t_x(x, rear):
    """t of the nose (or tail) outline at half width x."""
    half = LINE[:, 1] > 0 if rear else LINE[:, 1] < 0
    xs, ts = LINE[half, 0], LINE_T[half]
    k = int(np.argmax(xs))
    return float(np.interp(x, xs[k:][::-1], ts[k:][::-1])) if rear else float(np.interp(x, xs[:k + 1], ts[:k + 1]))


def S(t, y):
    """Point of the lower skin on the +X side."""
    cx, cz = float(np.interp(t, LINE_T, LINE[:, 0])), float(np.interp(t, LINE_T, LINE[:, 1]))
    x = cx * SECTION((y - SILL) / (BELT(cz) - SILL))
    for axle in (AXLE_F, AXLE_R):                                                          # the skin swells round the wheels
        d = max(math.hypot(cz - axle, y - WHEEL_R) - ARCH_R, 0.0)
        x += 0.012 * math.exp(-(d / 0.09) ** 2) * smooth(0.5, 0.85, cx) * smooth(0.82, 0.74, y)
    x -= 0.016 * math.exp(-((y - 0.48) / 0.10) ** 2) * smooth(-0.95, -0.55, cz) * smooth(0.92, 0.50, cz)      # scalloped lower doors
    z = cz + NOSE_IN(y) * smooth(-1.72, -2.06, cz) - TAIL_IN(y) * smooth(1.68, 2.04, cz)
    return np.array((x, y, z), float)


def S_n(t, y):
    e = 2e-3
    n = np.cross(S(t, y + e) - S(t, y - e), S(min(t + e, 1), y) - S(max(t - e, 0), y))
    if t < 1e-9 or t > 1 - 1e-9:
        n[0] = 0.0                                                                         # both halves must meet on the centreline
    return unit(n if n @ np.array((1, 0, np.interp(t, LINE_T, LINE[:, 1]) * 0.4)) > 0 else -n)


# =============================================================================
# UPPER SURFACE U(a, q)
# =============================================================================
ZC = curve((-2.0, -2.143), (-1.85, -1.985), (-1.6, -1.745), (-1.3, -1.475), (-1.0, -1.215), (-0.6, -0.755), (-0.2, -0.305), (0.1, 0.050), (0.25, 0.220),
           (0.47, 0.465), (0.7, 0.710), (1.1, 1.130), (1.5, 1.555), (1.81, 1.905), (2.02, 2.135))      # z on the centreline
TOP = curve((-2.145, 0.668), (-1.9, 0.768), (-1.6, 0.852), (-1.3, 0.930), (-1.15, 0.980), (-0.8, 1.136), (-0.4, 1.305), (-0.05, 1.405), (0.22, 1.440),
            (0.60, 1.414), (1.0, 1.326), (1.4, 1.196), (1.8, 1.040), (2.05, 0.934), (2.135, 0.905))    # the single bow of the silhouette
FOOT_X = curve((-2.15, 0.60), (-1.4, 0.83), (-1.0, 0.846), (-0.5, 0.836), (0, 0.826), (0.5, 0.790), (1.0, 0.705), (1.5, 0.575), (1.9, 0.450), (2.15, 0.370))
FOOT_UP = curve((-1.0, 0.010), (0.5, 0.018), (1.2, 0.038), (1.7, 0.030), (2.1, 0.002))
RAIL_X = curve((-2.15, 0.50), (-1.5, 0.66), (-1.0, 0.748), (-0.7, 0.716), (-0.3, 0.650), (0.1, 0.606), (0.6, 0.564), (1.0, 0.512), (1.5, 0.420), (1.95, 0.320), (2.15, 0.28))
RAIL_Y = curve((-1.0, 0.902), (-0.7, 1.012), (-0.3, 1.176), (0.0, 1.276), (0.25, 1.316), (0.6, 1.296), (1.0, 1.212), (1.5, 1.068), (1.9, 0.960), (2.15, 0.905))


def U(a, q):
    """Point of the upper skin on the +X side."""
    t = t_z(a)
    ze, yb = a, BELT(a)
    edge = S(t, yb)                                                                        # shared with the lower body, to the last bit
    if q <= 0:
        return edge
    xe = edge[0]
    zc = ZC(a)
    zr = lerp(ze, zc, 0.35)
    foot, rail = np.array((min(FOOT_X(a), xe - 0.03), yb + FOOT_UP(a))), np.array((min(RAIL_X(zr), xe - 0.10), RAIL_Y(zr)))
    top = TOP(zc)
    if q <= 1:
        x, y = np.array((xe, yb)) * (1 - q) + foot * q
        y += 0.006 * math.sin(PI * q)
    elif q <= 2:
        k = q - 1
        x, y = foot * (1 - k) + rail * k
        x += 0.10 * (rail[1] - foot[1]) * math.sin(PI * k)                                 # curved side glass
    else:
        k = 3 - q
        x, y = rail[0] * k, top + (rail[1] - top) * k ** 2.3
    flat = 1 - smooth(-1.25, -0.90, a)                                                     # the hood is a plain crown from crease to crease
    y = lerp(y, yb + (top - yb) * (1 - (x / xe) ** 2), flat)
    p = np.array((x, y, ze + (zc - ze) * (1 - (x / xe) ** 2) + (edge[2] - a) * (x / xe) ** 2))
    end = max((-1.70 - a) / 0.30, (a - 1.66) / 0.36, 0.0) ** 2                             # no flat spot at the edge: rows would bunch up there
    if end > 0:                                                                            # settle on the nose or tail edge of the lower body
        te = t_x(x / SHOULDER, a > 0)
        e = S(te, BELT(float(np.interp(te, LINE_T, LINE[:, 1]))))
        p = lerp(p, np.array((x, e[1], e[2])), end)
    return p


A0, A1 = -2.0, 2.02


def U_n(a, q, lo=0.0, hi=3.0):
    """Normal; differences stay within [lo, hi] so a crease at either end stays crisp."""
    e, d = 4e-3, 0.02
    qa, qb = max(q - d, lo), min(q + d, hi)
    n = np.cross(U(min(a + e, A1), min(q, 3 - 1e-9)) - U(max(a - e, A0), min(q, 3 - 1e-9)), U(a, qb) - U(a, qa))
    if q > 3 - 1e-6:
        n[0] = 0.0
    return unit(n if n[1] + n[0] > 0 else -n)


# Every panel samples the same stations, so neighbours share their edge points exactly
STATION = (-2.0, -1.93, Z_BF, -1.74, -1.62, -1.50, -1.38, -1.25, -1.12, Z_COWL, -0.965, Z_FD, -0.86, -0.74, -0.60, -0.46, -0.32, Z_HEAD, -0.165, -0.05, 0.07,
           0.16, 0.25, 0.36, Z_DR, 0.58, Z_ROOF, Z_HATCH, 0.81, Z_RF, 1.02, 1.15, 1.28, 1.41, 1.54, 1.67, Z_BR, 1.88, 1.95, 2.02)
SIDE_Q = curve((-1.0, 1.84), (-0.6, 1.89), (0.30, 1.90), (Z_DR, 1.87), (Z_HATCH, 1.66), (0.95, 1.34), (1.15, 1.0))      # upper edge of the side glass: a teardrop
ROOF_Q = (2.0, 2.06, 2.12, 2.34, 2.56, 2.78, 3.0)


def span(z0, z1):
    return [a for a in STATION if z0 - 1e-9 <= a <= z1 + 1e-9]


def inset(v, lo=True, hi=True, g=GAP):
    """Pull the ends of a sample list in by half a shut line."""
    v = list(v)
    v[0] += g * lo
    v[-1] -= g * hi
    return v


def sheet(b, P, N, key_of, sides=(-1, 1), flipped=False):
    """Skins a grid of points P[i][j] with normals N[i][j] on both sides of the car. key_of(i, j) -> surface or None."""
    for s in sides:
        for i in range(len(P) - 1):
            for j in range(len(P[0]) - 1):
                key = key_of(i, j)
                if key is None:
                    continue
                c = ((i, j), (i, j + 1), (i + 1, j + 1), (i + 1, j))
                n = [flip(s, N[u][v]) * (-1 if flipped else 1) for u, v in c]
                b.put([flip(s, P[u][v]) for u, v in c], key, np.sum(n, 0), n)


def upper(b, stations, qs_of, key_of, lo=0.0, hi=3.0, sides=(-1, 1), depth=0.0, flipped=False):
    """Panel cut from U. qs_of: list of q, or a function of the station."""
    P, N = [], []
    for a in stations:
        qs = qs_of(a) if callable(qs_of) else qs_of
        n = [U_n(a, q, lo, hi) for q in qs]
        P.append([U(a, q) - d * (depth[k] if isinstance(depth, tuple) else depth) for k, (q, d) in enumerate(zip(qs, n))])
        N.append(n)
    sheet(b, P, N, key_of if callable(key_of) else lambda i, j: key_of, sides, flipped)


def lower(b, ts, ys_of, key_of, sides=(-1, 1), depths=None):
    """Panel cut from S. ys_of(z) -> heights; depths: recess of each row."""
    P, N = [], []
    for t in ts:
        ys = ys_of(float(np.interp(t, LINE_T, LINE[:, 1])))
        n = [S_n(t, y) for y in ys]
        P.append([S(t, y) - d * (depths[k] if depths else 0.0) for k, (y, d) in enumerate(zip(ys, n))])
        N.append(n)
    sheet(b, P, N, key_of if callable(key_of) else lambda i, j: key_of, sides)


def backing(b, pts, nrms, wide, depth=0.010, sides=(-1, 1)):
    """Dark ribbon under a shut line. pts run along the gap, wide: half width across it."""
    for s in sides:
        for p, q, n, m in zip(pts, pts[1:], nrms, nrms[1:]):
            w = unit(np.cross(q - p, n)) * wide
            b.put([flip(s, v) for v in (p - n * depth - w, p - n * depth + w, q - m * depth + w, q - m * depth - w)], "void", flip(s, n))


# =============================================================================
# SHUT LINES OF THE BUTTERFLY DOOR
# =============================================================================

def rise(y, z):
    return (y - ROCK) / (BELT(z) - ROCK)


def door_front(v):
    return Z_FD + 0.085 * (1 - min(max(v, 0), 1)) ** 2


def door_rear(v):
    return Z_DR - 0.170 * (1 - min(max(v, 0), 1)) ** 1.5


ROWS_V = (0.0, 0.12, 0.28, 0.44, 0.60, 0.76, 0.89, 1.0)


def side_panel(b, cols, lo, hi):
    """Flank between two edges that are functions of the height. cols: z along the shoulder."""
    z0, z1 = cols[0], cols[-1]
    P, N = [], []
    for z in cols:
        k = (z - z0) / (z1 - z0)
        p, n = [], []
        for v in ROWS_V:
            zz = lerp(lo(v), hi(v), k) if v < 1 else z
            t = t_z(zz)
            y = lerp(ROCK, BELT(zz), v)
            p.append(S(t, y))
            n.append(S_n(t, y if v < 1 else y - 3e-3))
        P.append(p)
        N.append(n)
    sheet(b, P, N, lambda i, j: "paint")


# =============================================================================
# CHASSIS: fenders, skirts, rails, roof, underbody
# =============================================================================

def emit_arch(b, axle, z0, z1, lo=None, hi=None):
    """Fender flank with a round opening: rays from the arch to the edge of the panel, then the lip and the wheel well."""
    top = span(z0, z1)
    top[0], top[-1] = top[0] + GAP, top[-1] - GAP
    lo, hi = lo or (lambda v: z0), hi or (lambda v: z1)
    edge = [(lo(v) + GAP, v) for v in ROWS_V[:-1]] + [(z, 1.0) for z in top] + [(hi(v) - GAP, v) for v in ROWS_V[-2::-1]]
    a0 = -math.asin((WHEEL_R - ROCK) / ARCH_R)
    P, N, arc = [], [], []
    for k, (z, v) in enumerate(edge):
        ang = a0 + (PI - 2 * a0) * k / (len(edge) - 1)
        c, s = -math.cos(ang), math.sin(ang)
        yb = lerp(ROCK, BELT(z), v)
        row = []
        for r, f in ((ARCH_R, 0), (ARCH_R + 0.016, 0), (None, 0.45), (None, 1)):
            z2, y2 = axle + c * (r or ARCH_R + 0.016), max(WHEEL_R + s * (r or ARCH_R + 0.016), ROCK)
            row.append((lerp(z2, z, f), lerp(y2, yb, f)))
        P.append([S(t_z(zz), yy) for zz, yy in row])
        N.append([S_n(t_z(zz), yy if yy < BELT(zz) - 3e-3 else yy - 3e-3) for zz, yy in row])
        arc.append((P[-1][0], np.array((0, -s, -c))))
    sheet(b, P, N, lambda i, j: "paint")
    for sd in (-1, 1):                                                                     # lip, wheel well, inner wall
        for (p, n), (q, m) in zip(arc, arc[1:]):
            p1, q1 = p - (0.022, 0, 0), q - (0.022, 0, 0)
            p2, q2 = np.array((0.60, p[1], p[2])), np.array((0.60, q[1], q[2]))
            b.put([flip(sd, v) for v in (p, q, q1, p1)], "grain", flip(sd, n + m))
            b.put([flip(sd, v) for v in (p1, q1, q2, p2)], "void", flip(sd, n + m))
            b.put([flip(sd, v) for v in (p2, q2, (0.60, WHEEL_R - 0.1, axle))], "void", (sd, 0, 0))


def emit_skirt(b, z0, z1, n, cut0=None, cut1=None):
    """Matte black aero skirt below the paint. cut0 / cut1: axle whose arch trims that end."""
    def end(z, axle, sign, y):
        return z if axle is None else axle + sign * math.sqrt(ARCH_R ** 2 - (WHEEL_R - y) ** 2)
    ys = (SILL, 0.205, ROCK)
    P, N = [], []
    for k in range(n + 1):
        row = [(lerp(end(z0, cut0, 1, y), end(z1, cut1, -1, y), k / n), y) for y in ys]
        N.append([S_n(t_z(z), y) for z, y in row])
        P.append([S(t_z(z), y) + d * (0.006 if y < ROCK else 0.0) for (z, y), d in zip(row, N[-1])])
    sheet(b, P, N, lambda i, j: "grain")
    for s in (-1, 1):                                                                      # blade edge turned under the floor
        for A, B in zip(P, P[1:]):
            b.put([flip(s, v) for v in (A[0], B[0], B[0] - (0.10, 0, 0), A[0] - (0.10, 0, 0))], "grain", (0, -1, 0))


def emit_chassis(b):
    emit_arch(b, AXLE_F, Z_BF, Z_FD, hi=door_front)
    emit_arch(b, AXLE_R, Z_RF, Z_BR)
    side_panel(b, inset(span(Z_DR, Z_RF)), lambda v: door_rear(v) + GAP, lambda v: Z_RF - GAP)
    emit_skirt(b, Z_BF, None, 2, None, AXLE_F)
    emit_skirt(b, None, None, 8, AXLE_F, AXLE_R)
    emit_skirt(b, None, Z_BR, 2, AXLE_R, None)
    # Fender crowns beside the hood, cowl corners, rear haunches
    upper(b, span(-2.0, Z_COWL), (0, 0.5, 1.0, 1.5, 2 - 0.006), "paint")
    upper(b, inset(span(Z_COWL, Z_FD), False), (0, 0.5, 1.0), "paint", hi=1.0)
    upper(b, inset(span(Z_COWL, Z_FD), False), (1.0, 1.42, 1.84), "gloss", lo=1.0)
    upper(b, inset(span(Z_DR, Z_BR)), (0, 0.33, 0.67, 1.0), "paint", hi=1.0)
    # Painted rails from the cowl to the hatch, then the panoramic roof with its black border
    upper(b, inset(span(Z_COWL, Z_HATCH), False), lambda a: (SIDE_Q(a), 2.0, 2.06), "paint", lo=1.0)
    upper(b, span(Z_COWL, Z_ROOF), lambda a: (2.125, 2.0, SIDE_Q(a) - 0.02), "liner", depth=(0.004, 0.034, 0.004), flipped=True, lo=1.0)
    for z0, z1 in ((-0.255, -0.125), (Z_ROOF - 0.03, Z_HATCH + 0.02)):                     # cross-bows, seen from the seats
        upper(b, (z0, (z0 + z1) / 2, z1), ROOF_Q[2:], "liner", depth=0.006, flipped=True)
    roof = span(Z_HEAD, Z_HATCH)
    roof[0] += 0.004
    roof[-1] -= GAP
    upper(b, roof, ROOF_Q[1:], lambda i, j: "gloss" if j == 0 or i in (0, len(roof) - 2) else "glass")
    # Dark backing under the shut lines

    def flank(f):
        pts = [(f(v), v) for v in ROWS_V]
        ts = [(t_z(z), lerp(ROCK, BELT(z), v) - (0.004 if v == 1 else 0)) for z, v in pts]
        if abs(pts[0][0]) > 1.8:                                                           # bumper joints run on through the black skirt
            ts.insert(0, (ts[0][0], SILL + 0.004))
        backing(b, [S(*q) for q in ts], [S_n(*q) for q in ts], 0.012)
    for f in (lambda v: Z_BF, door_front, door_rear, lambda v: Z_RF, lambda v: Z_BR):
        flank(f)
    seam = span(-1.93, Z_COWL)
    backing(b, [U(a, 2) for a in seam], [U_n(a, 2) for a in seam], 0.012)
    for a in (Z_FD, Z_DR, Z_BR):
        q = [0.02, 0.5, 0.98]
        backing(b, [U(a, v) for v in q], [U_n(a, v, hi=1.0) for v in q], 0.012)
    for a, q in ((Z_COWL, [2.0, 2.25, 2.5, 2.75, 3.0]), (Z_HEAD, [2.06, 2.25, 2.5, 2.75, 3.0]), (Z_HATCH, [SIDE_Q(Z_HATCH), 1.83, 2.0, 2.25, 2.5, 2.75, 3.0])):
        backing(b, [U(a, v) for v in q], [U_n(a, v, lo=1.0) for v in q], 0.014)
    ts = end_ts(True)
    backing(b, [S(t, TAIL_CUT) for t in ts], [S_n(t, TAIL_CUT) for t in ts], 0.012)
    emit_camera_pods(b)
    emit_underbody(b)


def emit_camera_pods(b):
    """Flush aero side cameras in place of door mirrors: a slim black teardrop low on the front fender, lens looking back."""
    for s in (-1, 1):
        rings = []
        for z, w, h in ((-1.115, 0.002, 0.006), (-1.085, 0.014, 0.016), (-1.045, 0.021, 0.021), (-1.005, 0.020, 0.019), (-0.985, 0.014, 0.014)):
            y = 0.800
            p, n = S(t_z(z), y), S_n(t_z(z), y)
            rings.append([flip(s, p + n * (w * math.sin(k) - 0.003) + np.array((0, h * math.cos(k), 0))) for k in np.linspace(-0.25, PI + 0.25, 8)])
        b.loft(rings, "gloss")
        p = S(t_z(-0.984), 0.800) + (0.005, 0, 0)
        b.put([flip(s, p + (0.008 * math.cos(k), 0.008 * math.sin(k), 0.002)) for k in np.arange(6) * PI / 3], "lens", (0, 0, 1))


def emit_underbody(b):
    y = SILL + 0.012
    for s in (-1, 1):                                                                      # flat aero floor and battery pack
        b.put([(0, y, -1.95), (s * 0.60, y, -1.95), (s * 0.60, y, 1.95), (0, y, 1.95)], "grain", (0, -1, 0))
        b.put([(s * 0.60, y, -1.02), (s * 0.86, y, -1.02), (s * 0.86, y, 0.98), (s * 0.60, y, 0.98)], "grain", (0, -1, 0))
        b.put([(s * 0.845, SILL, -0.98), (s * 0.845, SILL, 0.94), (s * 0.845, 0.40, 0.94), (s * 0.845, 0.40, -0.98)], "gunmetal", (s, 0, 0))      # sill beam
        for axle in (AXLE_F, AXLE_R):                                                      # half shaft and lower arm
            b.tube([(s * 0.56, WHEEL_R, axle), (s * 0.72, WHEEL_R, axle)], 0.026, "steel", 6, caps=False)
            b.tube([(s * 0.56, 0.245, axle + 0.12), (s * 0.72, 0.265, axle)], 0.018, "gunmetal", 4, caps=False)
    # Inner structure behind the bumpers, seen once they are torn off
    for z, d in ((-1.84, -1), (1.80, 1)):
        b.box((-0.66, 0.34, min(z, z + d * 0.07)), (0.66, 0.50, max(z, z + d * 0.07)), "alloy")
        b.put([(-0.80, 0.18, z), (0.80, 0.18, z), (0.80, 0.66, z), (-0.80, 0.66, z)], "void", (0, 0, d))


# =============================================================================
# BUMPERS AND LIGHT BARS
# =============================================================================
BAR_F, BAR_R = (0.590, 0.628), (0.800, 0.842)                                              # heights of the two light bars


def end_ts(rear):
    """Columns shared by a bumper, its light bar and the edge of the hood or hatch above it: outboard to centre."""
    a = (Z_BR, 1.88, 1.95, 2.02) if rear else (Z_BF, -1.93, -2.0)
    xs = [U(A1 if rear else A0, q)[0] for q in ((0.33, 0.67, 1.0, 1.35, 1.70, *ROOF_Q) if rear else (0.5, 1.0, 1.5, *ROOF_Q))]
    ts = [t_z(z) for z in a] + [t_x(x / SHOULDER, rear) for x in xs]
    ts[0] += GAP / 5.0 * (1 if rear else -1)
    return ts


def emit_bumper_front(b):
    ts = end_ts(False)
    def low(z):                                                                            # the black band tapers out towards the corners
        return SILL, 0.205, ROCK, ROCK + 0.006 + 0.076 * smooth(-2.02, -2.14, z), 0.43, 0.51, 0.580

    y0, y1 = BAR_F
    lower(b, ts, low, lambda i, j: ("grain", "grain", "gloss")[j] if j < 3 else "paint")
    lower(b, ts, lambda z: (0.580, y0, y1, y1 + 0.010), lambda i, j: "headlight" if j == 1 else "gloss", depths=(0, 0.007, 0.007, 0))
    lower(b, ts, lambda z: (y1 + 0.010, lerp(y1 + 0.010, BELT(z), 0.5), BELT(z)), "paint")
    # Splitter blade along the lower edge
    for s in (-1, 1):
        edge = [(S(t, SILL), S_n(t, SILL) * (1, 0, 1)) for t in ts]
        for (p, n), (q, m) in zip(edge, edge[1:]):
            po, qo = p + unit(n) * 0.045, q + unit(m) * 0.045
            b.put([flip(s, v) for v in (p + (0, 0.014, 0), q + (0, 0.014, 0), qo + (0, 0.006, 0), po + (0, 0.006, 0))], "grain", (0, 1, 0))
            b.put([flip(s, v) for v in (po, qo, qo + (0, 0.006, 0), po + (0, 0.006, 0))], "gloss", flip(s, n))
            b.put([flip(s, v) for v in (p - unit(n) * 0.12, q - unit(m) * 0.12, qo, po)], "grain", (0, -1, 0))
    # Front camera under the bar, two radar windows in the black band
    for x in (0.0, -0.34, 0.34):
        t = t_x(abs(x), False)
        p, n = flip(1 if x >= 0 else -1, S(t, 0.305)), flip(1 if x >= 0 else -1, S_n(t, 0.305))
        w = unit(np.cross((0, 1, 0), n))
        u = np.cross(n, w)
        r = 0.017 if x == 0 else 0.012
        ring = [p + n * 0.004 + (w * math.cos(k) + u * math.sin(k)) * r for k in np.arange(10) * PI / 5]
        b.put(ring, "lens", n)
        for k in range(10):
            A, B = ring[k], ring[(k + 1) % 10]
            b.put([A, B, p + (B - p) * 1.35 - n * 0.004, p + (A - p) * 1.35 - n * 0.004], "gunmetal", n + unit((A + B) / 2 - p))


def emit_bumper_rear(b):
    ts = end_ts(True)
    low = (SILL, 0.215, 0.275, 0.325, 0.40, 0.475, 0.55, TAIL_CUT - GAP)
    lower(b, ts, lambda z: low, lambda i, j: "grain" if j < 3 else "paint")
    # Diffuser: a ramp under the tail and five strakes
    for s in (-1, 1):
        for t, u in zip(ts, ts[1:]):
            p, q = S(t, SILL), S(u, SILL)
            b.put([flip(s, v) for v in (p, q, (q[0], SILL + 0.012, 1.55), (min(p[0], 0.60), SILL + 0.012, 1.55))], "grain", (0, -1, 0))
        for x in (0.0, 0.20, 0.40, 0.58)[0 if s > 0 else 1:]:
            p, q = S(t_x(x, True), 0.185), S(t_x(x, True), 0.300)
            fin = [(1.80, 0.150), (p[2] + 0.004, 0.158), (q[2] + 0.006, 0.285), (q[2] - 0.05, 0.300), (1.80, 0.19)]
            for d in (-1, 1):
                b.put([(s * x + d * 0.006, y, z) for z, y in fin], "gloss", (d, 0, 0))
            for (za, ya), (zb, yb) in zip(fin[:3], fin[1:4]):
                b.put([(s * x - 0.006, ya, za), (s * x + 0.006, ya, za), (s * x + 0.006, yb, zb), (s * x - 0.006, yb, zb)], "gloss", (0, za - zb + 0.02, yb - ya + 0.02))
    # Number plate in a shallow black frame, and a slim red reflector at each corner
    z = S(1.0, 0.475)[2]
    b.box((-0.165, 0.390, z - 0.03), (0.165, 0.560, z + 0.004), "gloss", 0.003)
    b.decal([(-0.152, 0.399, z + 0.0055), (0.152, 0.399, z + 0.0055), (0.152, 0.551, z + 0.0055), (-0.152, 0.551, z + 0.0055)], "plate", (0, 0, 1))
    for s in (-1, 1):
        q = [(t_x(x, True), y) for x, y in ((0.52, 0.338), (0.66, 0.338), (0.66, 0.352), (0.52, 0.352))]
        b.put([flip(s, S(*v) + S_n(*v) * 0.003) for v in q], "taillight", flip(s, S_n(*q[0])))


# =============================================================================
# HOOD, HATCH, WINDSHIELD, DOORS
# =============================================================================

def emit_hood(b):
    a = inset(span(-2.0, Z_COWL), False, True, 0.004)
    q = (2 + 0.006, *ROOF_Q[1:])
    upper(b, a, q, "paint")
    upper(b, a[::2] + a[-1:] * (len(a) % 2 == 0), (2.02, 2.5, 3.0), "gunmetal", depth=0.022, flipped=True)                 # stamped inner panel


def emit_hatch(b):
    """One solid painted clamshell from the roof to the bumper: no rear window."""
    a = inset(span(Z_HATCH, A1), True, False)
    upper(b, a, lambda z: (SIDE_Q(z), lerp(SIDE_Q(z), 2, 0.35), lerp(SIDE_Q(z), 2, 0.70), *ROOF_Q), "paint", lo=1.0)
    upper(b, inset(span(Z_BR, A1), True, False), (0, 0.33, 0.67, 1.0), "paint", hi=1.0)
    ts, (y0, y1) = end_ts(True), BAR_R
    lower(b, ts, lambda z: (TAIL_CUT + GAP, 0.665, 0.71, 0.755, 0.790), "paint")
    lower(b, ts, lambda z: (0.790, y0, y1, y1 + 0.010), lambda i, j: "taillight" if j == 1 else "gloss", depths=(0, 0.008, 0.008, 0))
    lower(b, ts, lambda z: (y1 + 0.010, lerp(y1 + 0.010, BELT(z), 0.5), BELT(z)), "paint")
    upper(b, span(Z_HATCH, 1.28), (2.0, 2.34, 2.67, 3.0), "liner", depth=0.030, flipped=True)                             # headliner
    z = [S(1.0, y)[2] + 0.0015 for y in (0.690, 0.728)]                                    # tail lettering
    b.decal([(-0.15, 0.690, z[0]), (0.15, 0.690, z[0]), (0.15, 0.728, z[1]), (-0.15, 0.728, z[1])], "script", (0, 0, 1), "Car_Paint")


def emit_windshield(b):
    a = span(Z_COWL, Z_HEAD)
    a[0] += 0.004
    a[-1] -= 0.004
    upper(b, a, ROOF_Q[1:], lambda i, j: "gloss" if i == 0 or j == 0 else "glass")
    for s, q0, q1 in ((1, 2.20, 2.97), (-1, 2.97, 2.20)):                                  # one concealed wiper blade either side of the centre
        qs = np.linspace(q0, q1, 4)
        pts = [flip(s, U(-0.945, q) + U_n(-0.945, q) * 0.007) for q in qs]
        b.tube(pts, 0.006, "rubber", 4)


def emit_door(s):
    def go(b):
        flank = Mesh("tmp")
        side_panel(flank, inset(span(Z_FD, Z_DR)), lambda v: door_front(v) + GAP, lambda v: door_rear(v) - GAP)
        # side_panel draws both sides; keep the faces of this door
        for idx, uvs, mi, nn in zip(flank.f, flank.uv, flank.m, flank.n):
            p = np.array([flank.v[i] for i in idx])
            if p[:, 0].mean() * s > 0:
                b.face(p, uvs, flank.mats[mi], np.sum(nn, 0), nn)
        a = inset(span(Z_FD, Z_DR))
        upper(b, a, (0, 0.5, 1.0), "paint", hi=1.0, sides=(s,))
        upper(b, a, lambda z: (1.0, 1.05, *(lerp(1.05, SIDE_Q(z), k) for k in (0.34, 0.68, 1.0))),
              lambda i, j: "gloss" if j == 0 or i == 0 else "glass", lo=1.0, sides=(s,))
        # Inner card: sill, padded middle, belt roll
        zs = (-0.88, -0.50, -0.14, 0.20, 0.44)
        prof = ((0.800, FLOOR + 0.01, "trim"), (0.815, 0.50, "cream"), (0.775, 0.60, "cream"), (0.775, 0.655, "grey"), (0.812, 0.690, "cream"), (0.822, 0.860, "dash"))
        for z0, z1 in zip(zs, zs[1:]):
            for (x0, y0, k), (x1, y1, _) in zip(prof, prof[1:]):
                b.put([(s * x0, y0, z0), (s * x0, y0, z1), (s * x1, y1, z1), (s * x1, y1, z0)], k, (-s, 0.3 if y1 > 0.66 and x1 > x0 else 0, 0))
            b.put([(s * 0.822, 0.860, z0), (s * 0.822, 0.860, z1), flip(s, U(z1, 1.05) - (0.004, 0, 0)), flip(s, U(z0, 1.05) - (0.004, 0, 0))], "dash", (-s, 1, 0))
        b.box((min(s * 0.772, s * 0.800), 0.63, -0.42), (max(s * 0.772, s * 0.800), 0.64, 0.38), "ambient")
        # Door release pad; the outside has no handle, only a flush touch button
        d = [(s * 0.768, 0.700, 0.02), (s * 0.768, 0.700, 0.10), (s * 0.768, 0.780, 0.10), (s * 0.768, 0.780, 0.02)]
        b.box((min(s * 0.770, s * 0.822), 0.694, 0.014), (max(s * 0.770, s * 0.822), 0.786, 0.106), "gloss")
        b.decal(d if s > 0 else [d[1], d[0], d[3], d[2]], "doorpad", (-s, 0, 0))
        t, y = t_z(0.36), 0.835
        p, n = S(t, y), S_n(t, y)
        b.put([flip(s, p + n * 0.0015 + (0, 0.012 * math.sin(k), 0.020 * math.cos(k))) for k in np.arange(10) * PI / 5], "gloss", flip(s, n))
    return go


def emit_quarter(s):
    """Door_RL / Door_RR: a two-door coupe has no rear doors, so these hold the flush black quarter trim that ends the side glass."""
    def go(b):
        a = inset(span(Z_DR, 1.15), True, False)
        upper(b, a, lambda z: tuple(lerp(1.0, SIDE_Q(z), k) for k in (0, 0.5, 1.0)), "gloss", lo=1.0, sides=(s,))
        upper(b, a, lambda z: (1.0, SIDE_Q(z)), "liner", lo=1.0, sides=(s,), depth=0.006, flipped=True)
        n = [flip(s, U_n(z, 1.02, lo=1.0)) for z in a[:-1]]                                # slim bronze finisher along its foot
        line = [flip(s, U(z, 1.03)) + m * 0.002 for z, m in zip(a, n)]
        b.tube(line, 0.0035, "bronze", 4)
    return go


# =============================================================================
# INTERIOR: a two-seat lounge. No wheel, no pedals, no stalks
# =============================================================================

def padded(b, rings, axis, key_of, n=16, power=3.2):
    """Upholstery. rings: (position along the axis, centre u, centre v, half width, half thickness, dish). u = x, v = the other axis."""
    out = []
    for at, cu, cv, hw, ht, dish in rings:
        r = []
        for k in range(n):
            a = 2 * PI * (k + 0.5) / n
            c, s = math.cos(a), math.sin(a)
            u, v = math.copysign(abs(c) ** (2 / power), c) * hw, math.copysign(abs(s) ** (2 / power), s) * ht
            if s > 0:
                v -= dish * (1 - min(abs(u / hw) ** 3, 1))                                  # bolsters stand proud of the middle
            r.append((cu + u, at, cv - v) if axis == "y" else (cu + u, cv + v, at))
        out.append(r)
    b.loft(out, None, (False, False), key_of)
    for r, o in ((out[0], out[1]), (out[-1], out[-2])):
        b.put(r, "cream", np.mean(r, 0) - np.mean(o, 0))


def emit_seat(b, x):
    n = 16

    def two_tone(i, j):
        return "grey" if 2 <= j <= 4 else "cream"                                          # the insert sits in the middle of the upper side
    # Cushion, front to back
    padded(b, [(-0.075, x, 0.455, 0.215, 0.050, 0.0), (-0.045, x, 0.470, 0.250, 0.085, 0.012), (0.10, x, 0.470, 0.262, 0.098, 0.030),
               (0.28, x, 0.455, 0.262, 0.098, 0.036), (0.42, x, 0.440, 0.250, 0.090, 0.030)], "z", two_tone, n)
    # Reclined backrest, bottom to top
    padded(b, [(0.440, x, 0.455, 0.235, 0.070, 0.010), (0.560, x, 0.480, 0.262, 0.090, 0.040), (0.720, x, 0.520, 0.266, 0.090, 0.044),
               (0.880, x, 0.566, 0.252, 0.080, 0.034), (0.990, x, 0.598, 0.215, 0.066, 0.016), (1.030, x, 0.610, 0.160, 0.044, 0.0)], "y", two_tone, n)
    # Headrest
    padded(b, [(1.045, x, 0.610, 0.110, 0.036, 0.0), (1.070, x, 0.614, 0.138, 0.050, 0.006), (1.150, x, 0.630, 0.138, 0.050, 0.008), (1.185, x, 0.638, 0.105, 0.032, 0.0)],
           "y", lambda i, j: "cream", 12)
    for d in (-0.05, 0.05):
        b.tube([(x + d, 1.01, 0.606), (x + d, 1.06, 0.614)], 0.007, "alloy", 5, caps=False)
    b.box((x - 0.20, FLOOR, 0.02), (x + 0.20, 0.385, 0.42), "trim", skip="-y")              # plinth: the seat floats over a shadow gap
    # Belt, worn by the seat: shoulder to buckle
    s = 1 if x > 0 else -1
    line = [(x + s * 0.17, 0.965, 0.500), (x + s * 0.10, 0.82, 0.462), (x - s * 0.05, 0.68, 0.425), (x - s * 0.20, 0.565, 0.380)]
    for p, q in zip(line, line[1:]):
        b.put([(p[0] - 0.022, p[1], p[2]), (p[0] + 0.022, p[1], p[2]), (q[0] + 0.022, q[1], q[2]), (q[0] - 0.022, q[1], q[2])], "belt", (0, 0.4, -1))
    b.box((x - s * 0.235 - 0.018, 0.50, 0.345), (x - s * 0.235 + 0.018, 0.575, 0.395), "gloss", 0.005)


DASH = ((-1.215, 0.900), (-0.90, 0.872), (-0.78, 0.862), (-0.735, 0.845), (-0.725, 0.815), (-0.745, 0.785), (-0.86, 0.770))      # (z, y) of the shelf


def emit_interior(b):
    for s in (-1, 1):
        # Flat lounge floor, toe board, bulkhead, parcel shelf, side trims behind the doors
        b.put([(0, FLOOR, -0.98), (s * 0.84, FLOOR, -0.98), (s * 0.84, FLOOR, 0.80), (0, FLOOR, 0.80)], "carpet", (0, 1, 0))
        b.put([(0, FLOOR, -0.84), (s * 0.84, FLOOR, -0.84), (s * 0.82, 0.55, -0.97), (0, 0.55, -0.97)], "carpet", (0, 0.4, 1))
        b.put([(0, 0.55, -0.97), (s * 0.82, 0.55, -0.97), (s * 0.82, 0.80, -0.97), (0, 0.80, -0.97)], "trim", (0, 0, 1))
        b.put([(0, FLOOR, 0.72), (s * 0.84, FLOOR, 0.72), (s * 0.80, 0.93, 0.80), (0, 0.93, 0.80)], "cream", (0, 0, -1))
        b.put([(0, 0.93, 0.80), (s * 0.74, 0.93, 0.80), (s * 0.62, 0.95, 1.30), (0, 0.95, 1.30)], "dash", (0, 1, 0))
        b.put([(s * 0.84, FLOOR, 0.42), (s * 0.84, FLOOR, 0.74), (s * 0.80, 0.915, 0.80), (s * 0.80, 0.905, 0.42)], "cream", (-s, 0, 0))
        b.put([(s * 0.826, FLOOR, -1.00), (s * 0.826, FLOOR, -0.78), (s * 0.826, 0.875, -0.78), (s * 0.826, 0.875, -1.00)], "trim", (-s, 0, 0))      # kick panel
        # Dash shelf, swept back at the ends
        xs = (0.0, 0.30, 0.58, 0.80)
        rows = [[(s * x * (1 if j else 0.88), y - (0 if j else 0.035) * (x / 0.80) ** 2, z + 0.07 * (x / 0.80) ** 2) for j, (z, y) in enumerate(DASH)]
                for x in xs]                                                               # the front edge tucks in under the windshield
        for A, B in zip(rows, rows[1:]):
            for j in range(len(DASH) - 1):
                f = np.cross((1, 0, 0), np.array(DASH[j + 1] + (0,))[[2, 1, 0]] - np.array(DASH[j] + (0,))[[2, 1, 0]])
                b.put([A[j], B[j], B[j + 1], A[j + 1]], ("dash", "dash", "dash", "bronze", "dash", "dash")[j], -f)
            b.put([np.array(v) + (0, d, 0.012) for v, d in ((A[5], -0.004), (B[5], -0.004), (B[5], 0.003), (A[5], 0.003))], "ambient", (0, 0, 1))
        emit_seat(b, s * 0.365)
    emit_screen(b)
    # Centre armrest: soft top, two cup holders, wireless charging tray
    b.box((-0.072, FLOOR, 0.02), (0.072, 0.500, 0.60), "trim", 0.010)
    b.box((-0.080, 0.500, 0.20), (0.080, 0.560, 0.60), "cream", 0.016)
    b.box((-0.068, 0.500, 0.03), (0.068, 0.508, 0.19), "gloss", 0.003)
    for z in (0.07, 0.15):
        ring = [(0.030 * math.cos(k), 0.5085, z + 0.030 * math.sin(k)) for k in np.arange(12) * PI / 6]
        b.put([(x, 0.5090, zz) for x, _, zz in ring], "void", (0, 1, 0))
        for p, q in zip(ring, ring[1:] + ring[:1]):
            c = np.array((0, 0.5085, z))
            b.put([p, q, c + (np.array(q) - c) * 1.16 + (0, 0.003, 0), c + (np.array(p) - c) * 1.16 + (0, 0.003, 0)], "bronze", (0, 1, 0))
    # Roof console: cabin camera and dome light on the header
    p = U(-0.165, 3.0)
    b.box((-0.07, p[1] - 0.045, p[2] - 0.02), (0.07, p[1] - 0.020, p[2] + 0.09), "dash", 0.006)
    b.put([(-0.045, p[1] - 0.0455, p[2] + 0.01), (0.045, p[1] - 0.0455, p[2] + 0.01), (0.045, p[1] - 0.0455, p[2] + 0.06), (-0.045, p[1] - 0.0455, p[2] + 0.06)], "ambient", (0, -1, 0))


SCREEN_W, SCREEN_H = 0.478, 0.239                                                          # 2:1, 0.534 m corner to corner = 21 inches
SCREEN_AT, SCREEN_TILT = (0.0, 1.010, -0.660), -9.0


def emit_screen(b):
    """The giant display floats clear of the shelf on a single slim post."""
    w, h = SCREEN_W / 2, SCREEN_H / 2
    with b.at(turn("x", SCREEN_TILT, SCREEN_AT)):
        b.box((-w - 0.009, -h - 0.009, -0.016), (w + 0.009, h + 0.009, 0.0), "gloss", 0.004)
        b.decal([(-w, -h, 0.0008), (w, -h, 0.0008), (w, h, 0.0008), (-w, h, 0.0008)], "screen", (0, 0, 1))
        b.box((-0.07, -0.05, -0.030), (0.07, 0.05, -0.016), "gunmetal", 0.004)
    b.tube([(0, 0.845, -0.800), (0, 0.900, -0.760), (0, 0.975, -0.695)], 0.016, "alloy", 8)
    b.box((-0.075, 0.862, -0.845), (0.075, 0.872, -0.755), "alloy", 0.003)


# =============================================================================
# ENGINE BAY: autonomy computer, cooling and high voltage
# =============================================================================

def emit_bay(b):
    for s in (-1, 1):                                                                      # tub
        b.put([(0, 0.24, -1.90), (s * 0.56, 0.24, -1.90), (s * 0.56, 0.24, -1.04), (0, 0.24, -1.04)], "gunmetal", (0, 1, 0))
        b.put([(s * 0.56, 0.24, -1.90), (s * 0.56, 0.24, -1.04), (s * 0.60, 0.80, -1.04), (s * 0.60, 0.66, -1.90)], "gunmetal", (-s, 0, 0))
        b.put([(0, 0.24, -1.04), (s * 0.56, 0.24, -1.04), (s * 0.60, 0.80, -1.04), (0, 0.82, -1.04)], "trim", (0, 0, -1))
        b.tube([(s * 0.50, 0.30, AXLE_F), (s * 0.50, 0.70, AXLE_F)], 0.034, "steel", 8)      # damper
        b.tube([(s * 0.50, 0.70, AXLE_F), (s * 0.50, 0.735, AXLE_F)], 0.058, "gunmetal", 8)
    b.box((-0.52, 0.27, -1.87), (0.52, 0.56, -1.80), "mesh")                                 # radiator
    b.box((-0.54, 0.56, -1.88), (0.54, 0.585, -1.79), "gunmetal", 0.006)
    # Twin redundant computers under one cold plate
    b.box((-0.31, 0.40, -1.62), (0.31, 0.56, -1.26), "gunmetal", 0.012)
    b.box((-0.29, 0.56, -1.60), (0.29, 0.600, -1.28), "fins", 0.004)
    b.decal([(-0.13, 0.6012, -1.37), (0.13, 0.6012, -1.37), (0.13, 0.6012, -1.50), (-0.13, 0.6012, -1.50)], "compute", (0, 1, 0))
    for x in (-0.24, -0.12, 0.12, 0.24):                                                    # camera harness plugs
        b.box((x - 0.030, 0.47, -1.262), (x + 0.030, 0.52, -1.225), "blue", 0.005)
        b.tube([(x, 0.495, -1.225), (x, 0.50, -1.14), (x * 1.3, 0.62, -1.07)], 0.010, "rubber", 5, caps=False)
    for s in (-1, 1):                                                                      # coolant hoses
        b.tube([(s * 0.40, 0.50, -1.80), (s * 0.40, 0.53, -1.70), (s * 0.36, 0.53, -1.58), (s * 0.305, 0.50, -1.52)], 0.020, "rubber", 7, caps=False)
    b.tube([(-0.42, 0.36, -1.07), (-0.43, 0.42, -1.22), (-0.42, 0.42, -1.42), (-0.315, 0.45, -1.46)], 0.016, "orange", 7, caps=False)
    b.tube([(-0.46, 0.36, -1.07), (-0.47, 0.40, -1.22), (-0.46, 0.38, -1.50), (-0.315, 0.43, -1.56)], 0.016, "orange", 7, caps=False)
    b.box((0.37, 0.26, -1.66), (0.53, 0.47, -1.50), "gloss", 0.010)                          # low-voltage battery
    b.box((0.35, 0.28, -1.28), (0.47, 0.50, -1.12), "nylon", 0.016)                          # washer bottle for the cameras


# =============================================================================
# WHEELS
# =============================================================================
SEGS = 32                                 # a multiple of 4: the tyre then touches the ground and measures the full radius
BLADES = 8


def emit_wheel(s):
    """Low-drag tyre and the solid champagne aero disc: eight shallow swept facets that run out into a flat rim."""
    def go(b):
        r, o = WHEEL_R, b.pivot
        prof = [(-0.1075, 0.292), (-0.088, r - 0.003), (-0.045, r), (0.045, r), (0.088, r - 0.003), (0.106, 0.335), (0.1075, 0.292)]

        def ring(h, q, a):
            return o + (s * h, q * math.sin(a), q * math.cos(a))
        ang = [-PI / 2 + 2 * PI * j / SEGS for j in range(SEGS + 1)]
        for i, ((h0, r0), (h1, r1)) in enumerate(zip(prof, prof[1:])):
            wall = {0: (0.0, 1.0), 4: (1.0, 0.6), 5: (0.6, 0.0)}.get(i)
            v0, v1 = wall or ((h0 + 0.088) / 0.176, (h1 + 0.088) / 0.176)
            for j in range(SEGS):
                a, c = ang[j], ang[j + 1]
                m = (a + c) / 2
                u0 = (j % 2) * 0.5
                b.fit([ring(h0, r0, a), ring(h0, r0, c), ring(h1, r1, c), ring(h1, r1, a)], "sidewall" if wall else "tread",
                      [(u0, v0), (u0 + 0.5, v0), (u0 + 0.5, v1), (u0, v1)], (-s * (r1 - r0), (h1 - h0) * math.sin(m), (h1 - h0) * math.cos(m)))
        # Face of the disc, rim to centre. Each facet falls away behind its leading edge
        rings = ((0.292, 0.1075, 0.0, 0.0), (0.284, 0.1125, 0.0, 0.0), (0.262, 0.1120, 0.0, 0.0), (0.246, 0.1100, 1.0, 0.00), (0.170, 0.1085, 1.0, 0.16), (0.088, 0.1090, 0.5, 0.38), (0.074, 0.1100, 0.0, 0.42))
        fall = (0.0, 0.0035, 0.0070, 0.0105)
        per = SEGS // BLADES

        def face(k, j, low=False):
            q, h, dep, sweep = rings[k]
            d = fall[j % per] if not low else fall[-1] + 0.0035
            return ring(h - dep * d, q, ang[0] + 2 * PI * j / SEGS + s * sweep)
        for k in range(len(rings) - 1):
            for j in range(SEGS):
                end = (j + 1) % per == 0
                q = [face(k, j), face(k, j + 1, end), face(k + 1, j + 1, end), face(k + 1, j)]
                b.put(q, "gloss" if k == 0 else "paint", (s, 0, 0))
                if end and k >= 2:                                                          # step up to the next facet
                    a = ang[0] + 2 * PI * (j + 1) / SEGS
                    b.put([face(k, j + 1, True), face(k, j + 1), face(k + 1, j + 1), face(k + 1, j + 1, True)], "gloss", (0, -math.cos(a), math.sin(a)))
        b.put([face(len(rings) - 1, j) for j in range(0, SEGS, 2)], "paint", (s, 0, 0))
        cap = [ring(0.1112, 0.034, k * PI / 8) for k in range(16)]                           # centre cap
        b.put(cap, "gloss", (s, 0, 0))
        for p, q in zip(cap, cap[1:] + cap[:1]):
            c = ring(0.1112, 0, 0)
            b.put([p, q, c + (q - c) * 1.18 - (s * 0.0015, 0, 0), c + (p - c) * 1.18 - (s * 0.0015, 0, 0)], "bronze", (s, 0, 0))
        # Inboard side: rim barrel and brake disc
        ra = [-PI / 2 + PI * k / 8 for k in range(16)]
        for p, q in zip(ra, ra[1:] + ra[:1]):
            m = q - PI / 16
            b.put([ring(-0.1075, 0.292, p), ring(-0.1075, 0.292, q), ring(0.02, 0.262, q), ring(0.02, 0.262, p)], "gunmetal", (0, -math.sin(m), -math.cos(m)))
        b.put([ring(0.02, 0.262, a) for a in ra], "void", (-s, 0, 0))
        b.put([ring(-0.02, 0.170, a) for a in ra], "steel", (-s, 0, 0))
        b.put([ring(-0.045, 0.070, a) for a in ra[::2]], "gunmetal", (-s, 0, 0))
    return go


# =============================================================================
# AIRBAGS (stowed by the game until a crash)
# =============================================================================

def emit_pillow(rx, ry, rz, label):
    """Inflated cushion round the pivot, pleated where the seam pulls."""
    def go(b):
        nu, nv = 14, 8

        def p(i, j):
            u, v = 2 * PI * i / nu, PI * j / nv
            q = math.sin(v) ** 0.7 if 0 < j < nv else 0.0
            k = 1 + 0.045 * math.sin(4 * u) * q
            return b.pivot + (rx * q * math.cos(u) * k, ry * q * math.sin(u) * k, rz * math.cos(v))
        for j in range(nv):
            for i in range(nu):
                q = np.array([p(i, j), p(i + 1, j), p(i + 1, j + 1), p(i, j + 1)])
                b.put(q, "nylon", q.mean(0) - b.pivot)
        w = rx * 0.34
        c = b.pivot + (0, 0, rz * 1.004)
        b.decal([c + (-w, -w, 0), c + (w, -w, 0), c + (w, w, 0), c + (-w, w, 0)], "srs", (0, 0, 1))
    return go


def emit_curtain(b):
    """Side curtains hanging from both roof rails, quilted in six chambers."""
    zs = np.linspace(-0.60, 0.62, 13)
    for s in (-1, 1):
        rings = []
        for k, z in enumerate(zs):
            top = U(z, 1.90)
            x, puff = top[0] - 0.045, 0.030 if k % 2 else 0.046
            puff *= 0.35 if k in (0, len(zs) - 1) else 1.0
            drop = min(0.34, top[1] - 0.90)
            lean = 0.55 * drop
            rings.append([(s * (x + lean * f + puff * d), top[1] - 0.02 - drop * f, z) for f, d in ((0, 0), (0.25, 0.9), (0.7, 1.0), (1, 0), (0.7, -1.0), (0.25, -0.9))])
        b.loft(rings, "nylon")


# =============================================================================
# BUILD
# =============================================================================
WHEELS = {"Wheel_FL": (-1, AXLE_F), "Wheel_FR": (1, AXLE_F), "Wheel_RL": (-1, AXLE_R), "Wheel_RR": (1, AXLE_R)}


def build_parts():
    """Pivots: hinges for everything that swings, axles for the wheels, inflators for the airbags."""
    parts = []

    def part(name, pivot, emit):
        m = Mesh(name, pivot)
        emit(m)
        parts.append(m)
    part("Chassis_Body", (0, 0, 0), emit_chassis)
    part("Interior_Cabin", (0, 0, 0), emit_interior)
    part("Engine_Bay", (0, 0, 0), emit_bay)
    part("Bumper_Front", (0, 0, 0), emit_bumper_front)
    part("Bumper_Rear", (0, 0, 0), emit_bumper_rear)
    part("Hood", U(Z_COWL, 3.0), emit_hood)
    part("Trunk_Tailgate", U(Z_HATCH, 3.0), emit_hatch)
    for name, s in (("Door_FL", -1), ("Door_FR", 1)):
        part(name, flip(s, (U(Z_FD, 0)[0], 0.60, Z_FD)), emit_door(s))
    for name, s in (("Door_RL", -1), ("Door_RR", 1)):
        part(name, flip(s, U(Z_DR, 1.0)), emit_quarter(s))
    part("Windshield", (0, 0, 0), emit_windshield)
    for name, (s, z) in WHEELS.items():
        part(name, (s * TRACK / 2, WHEEL_R, z), emit_wheel(s))
    part("Airbag_Driver", (-0.365, 0.92, -0.44), emit_pillow(0.24, 0.22, 0.17, "srs"))
    part("Airbag_Passenger", (0.365, 0.92, -0.44), emit_pillow(0.24, 0.22, 0.17, "srs"))
    part("Airbag_Curtain", (0, 1.20, 0.0), emit_curtain)
    assert [m.name for m in parts] == NODE_NAMES, [m.name for m in parts]
    return parts


def build():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    mats = build_materials()
    root = bpy.data.objects.new(OUT.stem, None)
    bpy.context.scene.collection.objects.link(root)
    for m in build_parts():
        print(f"    {m.name:18s} {m.tris():6,d} tris  {m.mats}")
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
    missing = [n for n in NODE_NAMES if n not in nodes or "mesh" not in nodes[n]]
    assert not missing, f"missing nodes {missing}"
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
    print(f"\n  {OUT.name}: {len(data):,} bytes, {tris:,} tris, {len(g['materials'])} materials, {len(g['images'])} images")
    print(f"    width {hi[0] - lo[0]:.3f}  height {hi[1]:.3f}  length {hi[2] - lo[2]:.3f}  min_y {lo[1]:+.6f}")
    assert MIN_TRIS <= tris <= MAX_TRIS, tris
    assert abs(lo[1]) < 0.002, lo[1]
    for got, want in zip((hi[0] - lo[0], hi[1], hi[2] - lo[2]), (WIDTH, HEIGHT, LENGTH)):
        assert abs(got - want) < 0.008, (got, want)
    for name, (s, z) in WHEELS.items():
        at, q = np.array(nodes[name]["translation"]), points[name]
        print(f"    {name} axle ({at[0]:+.3f}, {at[1]:.3f}, {at[2]:+.3f})  radius {np.ptp(q[:, 1]) / 2:.4f}  min_y {q[:, 1].min():+.6f}")
        assert np.allclose(at, (s * TRACK / 2, WHEEL_R, z), atol=1e-4), name
        assert abs(q[:, 1].min()) < 0.002 and abs(np.ptp(q[:, 1]) / 2 - WHEEL_R) < 0.002, name
    mats = {m["name"]: m for m in g["materials"]}
    assert set(mats) == set(MATERIALS), sorted(mats)
    glass = mats["Car_Glass"]
    assert glass["alphaMode"] == "BLEND" and abs(glass["pbrMetallicRoughness"]["baseColorFactor"][3] - 0.34) < 0.01, glass
    assert "baseColorTexture" not in glass["pbrMetallicRoughness"], "the glass must stay one flat tint"
    used = {g["materials"][p["material"]]["name"] for p in g["meshes"][nodes["Trunk_Tailgate"]["mesh"]]["primitives"]}
    assert "Car_Glass" not in used and "Taillight_Glass" in used, "the tail is solid: no rear window"
    names = " ".join(im["name"] for im in g["images"])
    assert all(k in names for k in ("albedo", "normal", "orm")), names
    for i, im in enumerate(g["images"]):
        bv = g["bufferViews"][im["bufferView"]]
        raw = blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]
        assert raw[:8] == b"\x89PNG\r\n\x1a\n", im["name"]
        png = TMP / f"check_{i}.png"
        png.write_bytes(raw)
        img = bpy.data.images.load(str(png))
        img.colorspace_settings.name = "Non-Color"
        px = np.empty(len(img.pixels), np.float32)
        img.pixels.foreach_get(px)
        rgb = px.reshape(-1, img.channels)[:, :3] * 255
        print(f"    PNG {im['name']:22s} {img.size[0]}x{img.size[1]}  max RGB {rgb.max():5.1f}  mean {rgb.mean():5.1f}")
        assert rgb.max() >= MIN_PEAK, f"{im['name']} embedded black"
        bpy.data.images.remove(img)


# =============================================================================
# INSPECTION SHEET: renders the exported GLB, not the scene it came from
# =============================================================================
VIEWS = (  # name, camera, target, lens (36 mm sensor)
    ("front_34", (-3.55, 1.45, -5.05), (0.02, 0.62, -0.20), 42),
    ("rear_34", (3.45, 1.75, 5.05), (-0.02, 0.64, 0.20), 42),
    ("side_profile", (-8.2, 1.05, 0.0), (0.0, 0.70, 0.0), 60),
    ("interior_detail", (0.0, 1.235, 0.74), (0.0, 0.76, -0.50), 21),
)


def cull_backfaces():
    """Cycles ignores backface culling; the game does not. Make the sheet show what the game shows."""
    for m in bpy.data.materials:
        if not (m.use_nodes and m.use_backface_culling):
            continue
        nt = m.node_tree
        out = next((n for n in nt.nodes if n.type == "OUTPUT_MATERIAL"), None)
        if out is None or not out.inputs["Surface"].links:
            continue
        mx, tr, geo = (nt.nodes.new("ShaderNode" + k) for k in ("MixShader", "BsdfTransparent", "NewGeometry"))
        nt.links.new(geo.outputs["Backfacing"], mx.inputs[0])
        nt.links.new(out.inputs["Surface"].links[0].from_socket, mx.inputs[1])
        nt.links.new(tr.outputs[0], mx.inputs[2])
        nt.links.new(mx.outputs[0], out.inputs["Surface"])


def render(folder):
    folder.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(OUT))
    sc = bpy.context.scene
    for ob in bpy.data.objects:
        ob.hide_render = ob.name.startswith("Airbag_")
    cull_backfaces()

    def g2b(p):
        return Vector((p[0], -p[2], p[1]))

    def aim(ob, pos, at):
        ob.location = g2b(pos)
        ob.rotation_euler = (g2b(at) - g2b(pos)).to_track_quat("-Z", "Y").to_euler()
        sc.collection.objects.link(ob)
    # A graded dome: metallic paint needs a horizon to reflect
    w = bpy.data.worlds.new("studio")
    sc.world = w
    w.use_nodes = True
    nt = w.node_tree
    bg = next(n for n in nt.nodes if n.type == "BACKGROUND")
    co, sep, ramp = (nt.nodes.new("ShaderNode" + k) for k in ("TexCoord", "SeparateXYZ", "ValToRGB"))
    nt.links.new(co.outputs["Generated"], sep.inputs[0])
    nt.links.new(sep.outputs["Z"], ramp.inputs[0])
    nt.links.new(ramp.outputs[0], bg.inputs["Color"])
    el = ramp.color_ramp.elements
    el[0].position, el[0].color = 0.0, (0.30, 0.31, 0.33, 1)
    el[1].position, el[1].color = 0.85, (0.95, 0.97, 1.0, 1)
    bg.inputs["Strength"].default_value = 0.55
    for name, pos, size, power in (("top", (0, 5.0, 0), (2.6, 7.0), 380), ("left", (-6.0, 2.8, -4.0), (5.0, 1.8), 300), ("right", (6.0, 2.8, 4.0), (5.0, 1.8), 300)):
        light = bpy.data.lights.new(name, "AREA")
        light.shape, light.size, light.size_y, light.energy = "RECTANGLE", *size, power
        aim(bpy.data.objects.new(name, light), pos, (0, 0.6, 0))
    me = bpy.data.meshes.new("ground")
    me.from_pydata([(-40, -40, 0), (40, -40, 0), (40, 40, 0), (-40, 40, 0)], [], [(0, 1, 2, 3)])
    gm = bpy.data.materials.new("ground")
    gm.use_nodes = True
    p = next(n for n in gm.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    p.inputs["Base Color"].default_value, p.inputs["Roughness"].default_value = (0.13, 0.135, 0.145, 1), 0.40
    me.materials.append(gm)
    sc.collection.objects.link(bpy.data.objects.new("ground", me))
    cabin = bpy.data.lights.new("cabin", "AREA")                                           # fill for the interior view only
    cabin.size, cabin.energy = 0.4, 0.0
    aim(bpy.data.objects.new("cabin", cabin), (0, 1.34, 0.30), (0, 0.5, -0.3))
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    sc.render.engine = "CYCLES"
    sc.cycles.samples, sc.cycles.use_denoising = 32, True
    sc.cycles.transparent_max_bounces = 24
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 512, 384, 100
    sc.render.image_settings.file_format = "PNG"
    sc.view_settings.view_transform = "Standard"                                           # the champagne stays true to its hex value
    sheet_px = np.zeros((768, 1024, 4), np.float32)
    for k, (name, pos, at, lens) in enumerate(VIEWS):
        cam.location = g2b(pos)
        cam.rotation_euler = (g2b(at) - cam.location).to_track_quat("-Z", "Y").to_euler()
        cam.data.lens, cam.data.clip_start = lens, 0.02
        cabin.energy = 5.0 if name == "interior_detail" else 0.0
        path = folder / (name + ".png")
        sc.render.filepath = str(path)
        bpy.ops.render.render(write_still=True)
        img = bpy.data.images.load(str(path))
        px = np.empty(len(img.pixels), np.float32)
        img.pixels.foreach_get(px)
        px = px.reshape(384, 512, img.channels)
        r, c = (1 - k // 2) * 384, (k % 2) * 512                                           # Blender images start at the bottom
        sheet_px[r:r + 384, c:c + 512, :3], sheet_px[r:r + 384, c:c + 512, 3] = px[..., :3], 1.0
        bpy.data.images.remove(img)
    img = bpy.data.images.new("sheet", 1024, 768, alpha=False)
    img.pixels.foreach_set(sheet_px.ravel())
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
        shutil.rmtree(TMP, ignore_errors=True)
    print(f"\n  {OUT.name} verified")


if __name__ == "__main__":
    main()
