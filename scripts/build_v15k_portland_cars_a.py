"""
V16 PORTLAND CARS A (Blender 5.3 + NumPy, Opus 5.6)

Three sculpted Portland civilians, 10,000-12,500 triangles each, on the exact 19-node
contract traffic_manager.gd and vehicle_crash_physics.gd expect:

  godot_sim/assets_v4/v15_car_subaru_outback.glb   (2023-25 wagon,       4.87 x 1.88 x 1.68)
  godot_sim/assets_v4/v15_car_toyota_prius.glb     (2023-25 5th gen,     4.60 x 1.78 x 1.43)
  godot_sim/assets_v4/v15_car_honda_crv.glb        (2023-25 6th gen SUV, 4.69 x 1.87 x 1.68)

Run (pure offline, never launch Godot):
  /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 \
      --python scripts/build_v15k_portland_cars_a.py
      (plus a 1024 x 768 Cycles inspection sheet:  -- --render /tmp/v16_cars_a_sheet)

Conventions (Godot metres): +X right, +Y up, nose = -Z, car centred on the origin.
min_y = 0 at tire contact. Every node origin is the part's own pivot: Wheel_* at the axle
centre, Hood at the rear cowl edge, Trunk_Tailgate at the top roof hinge, Door_* at the
front edge of each door, bumpers at the centre of the outer face.

How the body works: each car is one continuous skin (a wrap grid nose-flank-tail, a hood
patch, a greenhouse side and a windshield-roof-backlight patch) evaluated from a handful
of profile curves. Normals are area-weighted over the WHOLE skin before it is cut into
panels, so reflections run unbroken across every shut line. Edges of each panel get a real
2.5 mm gap and an inward return flange.

Runtime note: traffic_manager.gd and night_city_life.gd swap every "glass" material for an
opaque one (dark panes, plain white / red lamp lenses). Lamp signatures (DRLs, tail bars)
therefore sit a few mm proud of their lenses on the emissive Car_LED material, so they survive
the swap as well as showing in this file's own renders.
"""
import json
import math
import struct
import sys
import tempfile
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "godot_sim" / "assets_v4"
TMP = Path(tempfile.mkdtemp(prefix="v15k_", dir="/tmp"))
RENDER = Path(sys.argv[sys.argv.index("--render") + 1]) if "--render" in sys.argv else None
MIN_TRIS, MAX_TRIS, MIN_PEAK = 10000, 12500, 200
N, T = 2048, 512                       # atlas and tile size in pixels
PI = math.pi

WANT = ["Chassis_Body", "Interior_Cabin", "Engine_Bay",
        "Bumper_Front", "Bumper_Rear", "Hood", "Trunk_Tailgate",
        "Door_FL", "Door_FR", "Door_RL", "Door_RR",
        "Windshield",
        "Wheel_FL", "Wheel_FR", "Wheel_RL", "Wheel_RR",
        "Airbag_Driver", "Airbag_Passenger", "Airbag_Curtain"]
WANT_MATS = ["Car_Paint", "Car_Glass", "Windshield_Glass", "Headlight_Glass", "Taillight_Glass"]

# Opaque atlas: key -> pixel rect (x, y, w, h), y down.
TILE = {"paint": (0, 0, T, T), "trim": (T, 0, T, T), "alloy": (2 * T, 0, T, T), "matte": (3 * T, 0, T, T),
        "tread": (0, T, T, T), "rotor": (T, T, T, T), "cloth": (2 * T, T, T, T), "carpet": (3 * T, T, T, T),
        "cast": (0, 2 * T, T, T), "radiator": (T, 2 * T, T, T), "nylon": (2 * T, 2 * T, T, T), "mesh": (3 * T, 2 * T, T, T),
        "plate": (0, 3 * T, T, 256), "gauge": (0, 3 * T + 256, T, 256),
        "screen": (T, 3 * T, T, 256), "badge": (T, 3 * T + 256, 256, 256), "sidewall": (T + 256, 3 * T + 256, 256, 256),
        "red": (2 * T, 3 * T, 256, 256), "amber": (2 * T + 256, 3 * T, 256, 256),
        "lens": (2 * T, 3 * T + 256, 256, 256), "white": (2 * T + 256, 3 * T + 256, 256, 256),
        "drl": (3 * T, 3 * T, 256, 256), "chrome": (3 * T + 256, 3 * T, 256, 256),
        "black": (3 * T, 3 * T + 256, 256, 256), "hose": (3 * T + 256, 3 * T + 256, 256, 256)}
TILE_M = {"trim": 0.35, "alloy": 0.45, "matte": 0.45, "tread": 0.24, "rotor": 0.30, "cloth": 0.45, "carpet": 0.45,
          "cast": 0.40, "radiator": 0.30, "nylon": 0.45, "mesh": 0.30, "hose": 0.30}    # others: one tile per 8 m (uniform)
# Glass atlas: key -> rect in fractions of the image, y down.
GLASS = {"shield": (0.0, 0.0, 1.0, 0.40), "rear": (0.0, 0.40, 0.70, 0.30), "side": (0.72, 0.42, 0.26, 0.26),
         "head": (0.02, 0.72, 0.44, 0.26), "tail": (0.54, 0.72, 0.44, 0.26)}


# =============================================================================
# TEXTURES
# =============================================================================

def grid(h, w):
    return np.mgrid[0:h, 0:w].astype(np.float64) + 0.5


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


def smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def mix(img, col, m):
    img += (np.array(col) - img) * np.clip(m, 0, 1)[..., None]


FONT = {"O": "0E11111111110E", "R": "1E11111E141211", "E": "1F10101E10101F", "G": "0E11101713110F", "N": "11191915131311",
        "K": "11121418141211", "M": "111B1515111111", "T": "1F040404040404", "P": "1E11111E101010", "L": "1010101010101F",
        "H": "1111111F111111", "D": "1E11111111111E", "W": "11111115151B11", "S": "0F10100E01011E", "B": "1E11111E11111E",
        "0": "0E11131519110E", "1": "040C040404040E", "2": "0E11010204081F", "3": "1F02040201110E", "4": "02060A121F0202",
        "5": "1F101E0101110E", "6": "0608101E11110E", "7": "1F010204080808", "8": "0E11110E11110E", "9": "0E11110F01020C"}


def text(img, s, cx, cy, px, col):
    """Centred 5 x 7 bitmap lettering, `px` screen pixels per font pixel."""
    w = len(s) * 6 * px - px
    x0, y0 = int(cx - w / 2), int(cy - 3.5 * px)
    for k, ch in enumerate(s):
        if ch == " ":
            continue
        bits = FONT[ch]
        for r in range(7):
            row = int(bits[r * 2:r * 2 + 2], 16)
            for c in range(5):
                if row >> (4 - c) & 1:
                    img[y0 + r * px:y0 + (r + 1) * px, x0 + (k * 6 + c) * px:x0 + (k * 6 + c + 1) * px] = col


def oregon_plate(number):
    """The blue-sky, Cascades and Douglas-fir passenger plate."""
    yy, xx = grid(256, 512)
    p = np.ones((256, 512, 3)) * (0.86, 0.91, 0.95)
    mix(p, (0.97, 0.93, 0.88), smooth(40, 170, yy))
    ridge = 168 - 34 * np.exp(-((xx - 120) / 46) ** 2) - 26 * np.exp(-((xx - 400) / 60) ** 2) + 5 * np.sin(xx / 17)
    mix(p, (0.66, 0.66, 0.80), smooth(-1, 2, yy - ridge))
    mix(p, (0.52, 0.66, 0.58), smooth(-2, 3, yy - 206 - 6 * np.sin(xx / 40)))
    fir = np.abs(xx - 256) < (yy - 62) * 0.19 * (0.72 + 0.28 * ((yy % 22) / 22))
    mix(p, (0.28, 0.52, 0.38), (fir & (yy > 62) & (yy < 206)) * 0.80)
    text(p, "OREGON", 256, 32, 5, (0.10, 0.16, 0.38))
    text(p, number, 256, 128, 11, (0.07, 0.10, 0.27))
    edge = np.minimum(np.minimum(xx, 512 - xx), np.minimum(yy, 256 - yy))
    mix(p, (0.10, 0.16, 0.38), (edge > 5) & (edge < 9))
    for bx in (70, 442):
        for by in (22, 234):
            mix(p, (0.35, 0.36, 0.38), np.hypot(xx - bx, yy - by) < 7)
    return p


def badge_art(kind):
    yy, xx = grid(256, 256)
    x, y = (xx - 128) / 128, (128 - yy) / 128
    b = np.ones((256, 256, 3)) * 0.035
    chrome = (0.90, 0.91, 0.93)

    def ring(cx, cy, rx, ry, w):
        d = np.hypot((x - cx) / rx, (y - cy) / ry)
        mix(b, chrome, np.abs(d - 1) < w)

    if kind == "subaru":
        mix(b, (0.05, 0.16, 0.52), np.hypot(x, y) < 0.90)
        ring(0, 0, 0.93, 0.93, 0.06)
        for sx, sy, r in ((-0.48, 0.12, 0.24), (0.05, 0.40, 0.13), (0.45, 0.34, 0.13), (0.10, -0.12, 0.13), (0.52, -0.08, 0.13), (-0.10, -0.46, 0.13)):
            a = np.arctan2(y - sy, x - sx)
            mix(b, chrome, np.hypot(x - sx, y - sy) < r * (0.45 + 0.55 * np.abs(np.cos(2 * a)) ** 3))
    elif kind == "toyota":
        ring(0, 0, 0.88, 0.80, 0.08)
        ring(0, 0.26, 0.56, 0.44, 0.13)
        ring(0, -0.02, 0.26, 0.68, 0.22)
    else:
        mix(b, chrome, (np.abs(x) < 0.86) & (np.abs(y) < 0.86))
        mix(b, (0.035,) * 3, (np.abs(x) < 0.76) & (np.abs(y) < 0.76))
        mix(b, chrome, (np.abs(np.abs(x) - 0.42 - 0.10 * y) < 0.12) & (np.abs(y) < 0.66))
        mix(b, chrome, (np.abs(x) < 0.42) & (np.abs(y) < 0.11))
    return b


def opaque_atlas(s):
    """Albedo, ORM and normal maps for every opaque tile."""
    alb = np.full((N, N, 3), 0.5)
    orm = np.ones((N, N, 3)) * (1.0, 0.5, 0.0)
    nrm = np.ones((N, N, 3)) * (0.5, 0.5, 1.0)
    rng = np.random.default_rng(2027)
    fine, mid, big = noise(T, 190, 11), noise(T, 44, 12), noise(T, 5, 13)
    yy, xx = grid(T, T)
    one = np.ones((T, T, 3))

    def tile(key, rgb, ro, me, h=None):
        x, y, w, hh = TILE[key]
        sl = np.s_[y:y + hh, x:x + w]
        alb[sl] = np.clip(rgb[:hh, :w], 0, 1)
        orm[sl + (1,)] = ro if np.isscalar(ro) else ro[:hh, :w]
        orm[sl + (2,)] = me if np.isscalar(me) else me[:hh, :w]
        if h is not None:
            h = h[:hh, :w]
            gx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * 0.5
            gy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * 0.5
            nn = np.stack([-gx, gy, np.full_like(gx, 1.6)], -1)
            nrm[sl] = nn / np.linalg.norm(nn, axis=-1, keepdims=True) * 0.5 + 0.5

    # Paint: flat neutral near-white with no dirt and no bump, so the runtime tint stays vivid and mirror-smooth.
    tile("paint", one * 0.965, 0.22 + 0.03 * fine, 0.35)
    m = one * 0.070 * (0.90 + 0.24 * fine)[..., None]
    mix(m, (0.045, 0.045, 0.048), smooth(0.60, 0.95, mid) * 0.5)
    tile("matte", m, 0.82, 0.0, fine * 0.55)
    tile("trim", one * 0.055 * (0.92 + 0.18 * fine)[..., None], 0.50, 0.0, fine * 0.30)
    tile("alloy", one * (0.80, 0.81, 0.83) * (0.97 + 0.05 * fine)[..., None], 0.24 + 0.06 * mid, 0.90)
    # Tread: four circumferential grooves and angled sipes. u runs round the tire, v across it.
    groove = np.zeros((T, T), bool)
    for c in (96, 200, 312, 416):
        groove |= np.abs(yy - c) < 13
    sipe = ((xx + np.abs((yy % 104) - 52) * 0.6) % 64) < 9
    cut = np.maximum(groove, sipe)
    tr_ = one * 0.062 * (0.90 + 0.22 * fine)[..., None]
    mix(tr_, (0.016, 0.016, 0.018), cut)
    tile("tread", tr_, 0.90, 0.0, -5.0 * cut + fine * 0.3)
    # Sidewall: v runs bead to shoulder, with rim-protector and lettering ribs.
    y2, x2 = grid(256, 256)
    rib = (np.abs(y2 - 40) < 4) | (np.abs(y2 - 200) < 3) | ((np.abs(y2 - 112) < 20) & ((x2 % 36) < 22) & (x2 < 190))
    sw_ = np.ones((256, 256, 3)) * 0.050
    mix(sw_, (0.090, 0.090, 0.094), rib)
    tile("sidewall", sw_, 0.78, 0.0, rib * 2.2)
    # Rotor: a full ventilated disc face, mapped planar. Swept rings, drilled holes, darker hat.
    dx, dy = (xx - T / 2) / (T / 2), (yy - T / 2) / (T / 2)
    rr, aa = np.hypot(dx, dy), np.arctan2(dy, dx)
    swept = 0.5 + 0.5 * np.sin(rr * 260)
    ro = one * (0.66, 0.665, 0.67) * (0.84 + 0.18 * swept)[..., None]
    hole = np.zeros((T, T), bool)
    for k in range(3):
        rad = 0.60 + 0.13 * k
        q = (aa + k * 0.11 + PI) % (2 * PI / 14) - PI / 14
        hole |= np.hypot(q * rad, rr - rad) < 0.026
    mix(ro, (0.05, 0.05, 0.055), hole)
    mix(ro, (0.30, 0.22, 0.17), smooth(0.50, 0.44, rr))
    mix(ro, (0.34, 0.25, 0.19), smooth(0.955, 0.985, rr))
    tile("rotor", ro, 0.32, 0.88, swept * 0.5 - 3.0 * hole)
    weave = 0.5 + 0.5 * np.sin(xx * PI / 4) * np.sin(yy * PI / 4)
    pleat = np.abs((yy % 102.4) - 51.2) / 51.2
    c = one * (0.20, 0.205, 0.215) * (0.82 + 0.30 * weave + 0.12 * fine)[..., None]
    c *= (1 - 0.45 * smooth(0.90, 1.0, pleat))[..., None]
    stitch = (np.minimum(np.abs(xx - 92), np.abs(xx - 420)) < 2.5) & ((yy % 12) < 8)
    mix(c, (0.62, 0.63, 0.65), stitch)
    tile("cloth", c, 0.88, 0.0, weave * 0.6 - 4.0 * pleat ** 8)
    spk = rng.random((T, T))
    tile("carpet", one * (0.085, 0.087, 0.092) * (0.70 + 0.70 * spk)[..., None], 0.97, 0.0, spk)
    cs = one * (0.40, 0.405, 0.415) * (0.80 + 0.40 * mid + 0.10 * fine)[..., None]
    mix(cs, (0.10, 0.08, 0.07), smooth(0.60, 0.90, big))
    tile("cast", cs, 0.54, 0.62, fine * 1.2 + mid * 1.4)
    fin, row = (xx % 12) < 5, (yy % 48) < 11
    rd = one * (0.16, 0.165, 0.17)
    mix(rd, (0.50, 0.51, 0.52), fin * 0.9)
    mix(rd, (0.62, 0.63, 0.64), row * 1.0)
    tile("radiator", rd, 0.44, 0.75, fin * 1.4 + row * 2.8)
    seam = np.minimum(np.abs(xx - 256), np.abs(yy - 256)) < 3.0
    tile("nylon", one * (0.93, 0.925, 0.905) * (0.93 + 0.07 * big)[..., None] * (1 - 0.18 * seam)[..., None],
         0.82, 0.0, -2.0 * seam + 0.4 * weave)
    # Grille: elongated honeycomb, deep black cells behind satin webs.
    hx, hy = xx / T * 16, yy / T * 16 * 0.866
    best = np.full((T, T), 9.0)
    sec = np.full((T, T), 9.0)
    for oy in range(-1, 18):
        cy = oy * 0.866
        near = np.round(hx - 0.5 * (oy % 2)) + 0.5 * (oy % 2)
        for k in (-1, 0, 1):
            d = np.hypot(hx - near - k, hy - cy)
            sec = np.where(d < best, best, np.minimum(sec, d))
            best = np.minimum(best, d)
    web = smooth(0.24, 0.12, sec - best)
    g = one * 0.010
    mix(g, (0.115, 0.118, 0.125), web)
    tile("mesh", g, 0.62 - 0.34 * web, 0.0, web * 5.0)

    q = np.ones((256, 512, 3))
    tile("plate", oregon_plate(s["plate"]), 0.45, 0.0)
    y3, x3 = grid(256, 512)
    ga = q * 0.018
    for cx in (136, 376):
        rad, ang = np.hypot(x3 - cx, y3 - 128), np.arctan2(y3 - 128, x3 - cx)
        on = (ang < 0.8) | (ang > 2.35)
        mix(ga, (0.75, 0.80, 0.86), (np.abs(rad - 92) < 3) & on)
        mix(ga, (0.90, 0.92, 0.95), (rad > 74) & (rad < 88) & ((ang * 20 / PI) % 1 < 0.16) & on)
        mix(ga, (0.95, 0.20, 0.12), (rad < 70) & (np.abs(ang + 2.3) < 0.05))
    text(ga, "35", 136, 168, 6, (0.92, 0.95, 1.0))
    text(ga, "D", 376, 168, 6, (0.35, 0.80, 1.0))
    tile("gauge", ga, 0.12, 0.0)
    sc = q * (0.035, 0.060, 0.095)
    for a, b_, w in ((0.35, 40, 5), (-0.6, 300, 4), (0.05, 120, 7), (2.2, -260, 4)):
        mix(sc, (0.30, 0.42, 0.55), (np.abs(y3 - a * x3 - b_) < w) & (x3 < 330))
    mix(sc, (0.15, 0.62, 0.98), (np.abs(y3 - 0.05 * x3 - 120) < 5) & (x3 > 90) & (x3 < 330))
    mix(sc, (0.10, 0.13, 0.17), x3 > 336)
    for k, col in enumerate(((0.20, 0.72, 0.42), (0.95, 0.55, 0.16), (0.90, 0.25, 0.30), (0.30, 0.55, 0.95))):
        mix(sc, col, (np.abs(x3 - (386 + 78 * (k % 2))) < 26) & (np.abs(y3 - (74 + 100 * (k // 2))) < 30))
    tile("screen", sc, 0.08, 0.0)
    tile("badge", badge_art(s["badge"]), 0.14, 0.55)
    tile("red", one * (0.84, 0.020, 0.030), 0.12, 0.0)
    tile("amber", one * (0.95, 0.46, 0.04), 0.14, 0.0)
    tile("lens", one * (0.93, 0.955, 0.98), 0.06, 0.20)
    tile("white", one * 0.97, 0.30, 0.0)
    tile("drl", one * (0.95, 0.975, 1.0), 0.10, 0.0)
    tile("chrome", one * (0.86, 0.87, 0.89), 0.10, 0.96)
    tile("black", one * 0.022, 0.10, 0.0)
    tile("hose", one * 0.050, 0.66, 0.0)
    return alb, orm, nrm


def glass_atlas():
    """RGBA laminated glass: smoked green-grey tint at alpha 0.32-0.38, painted frit bands, defroster wires, lamp lenses."""
    img = np.ones((N, N, 4)) * (0.090, 0.120, 0.125, 0.36)

    def rect(key):
        x, y, w, h = GLASS[key]
        return np.s_[int(y * N):int((y + h) * N), int(x * N):int((x + w) * N)]

    def frit(key, alpha, top, rest):
        sl = rect(key)
        h, w = img[sl].shape[:2]
        yy, xx = grid(h, w)
        img[sl + (3,)] = alpha
        edge = np.minimum(np.minimum(xx, w - xx) / w * 1.5, (h - yy) / h * 0.7)
        e = np.minimum(edge / rest, yy / h * 0.7 / top)
        dots = np.hypot(xx % 20 - 10, yy % 20 - 10) < 10 * np.clip(1.75 - e, 0, 1)
        m = (e < 1) | ((e < 1.75) & dots)
        img[sl] = np.where(m[..., None], (0.012, 0.012, 0.014, 0.97), img[sl])
        return sl, yy / h, xx / w

    sl, v, u = frit("shield", 0.32, 0.030, 0.030)
    cam = (np.abs(u - 0.5) < 0.055 * (1.25 - v)) & (v < 0.17)                   # camera / mirror mount shade
    img[sl] = np.where(cam[..., None], (0.012, 0.012, 0.014, 0.97), img[sl])
    sl, v, u = frit("rear", 0.38, 0.050, 0.045)
    wire = (np.abs((v * 15) % 1 - 0.5) < 0.030) & (v > 0.14) & (v < 0.90) & (u > 0.06) & (u < 0.94)
    img[sl] = np.where(wire[..., None], (0.30, 0.17, 0.09, 0.72), img[sl])
    img[rect("head")] = (0.90, 0.93, 0.96, 0.20)
    img[rect("tail")] = (0.66, 0.015, 0.025, 0.58)
    return img


def packed_image(name, px4, data):
    """Save->reload->pack, the only path that embeds non-black PNGs in 5.3."""
    h, w, c = px4.shape
    gen = bpy.data.images.new(name + "_gen", w, h, alpha=c == 4)
    px = np.ones((h, w, 4), np.float32)
    px[..., :c] = np.flipud(np.clip(px4, 0, 1))
    gen.pixels.foreach_set(px.ravel())
    gen.update()
    path = TMP / f"{name}.png"
    gen.filepath_raw, gen.file_format = str(path), "PNG"
    gen.save()
    bpy.data.images.remove(gen)
    img = bpy.data.images.load(str(path))
    img.name = name
    if data:
        img.colorspace_settings.name = "Non-Color"
    img.pack()
    return img


def build_materials(s):
    alb, orm, nrm = opaque_atlas(s)
    img = {
        "alb": packed_image("car_albedo", alb, False),
        "orm": packed_image("car_orm", orm, True),
        "nrm": packed_image("car_normal", nrm, True),
        "glass": packed_image("car_glass", glass_atlas(), False),
    }
    mats = {}

    def new(name, cull):
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        m.use_backface_culling = cull
        mats[name] = m
        nt = m.node_tree
        return m, nt, next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")

    def tex(nt, key):
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = img[key]
        return t

    def opaque(name, cull=True):
        _, nt, b = new(name, cull)
        ta = tex(nt, "alb")
        nt.links.new(ta.outputs["Color"], b.inputs["Base Color"])
        sep = nt.nodes.new("ShaderNodeSeparateColor")
        nt.links.new(tex(nt, "orm").outputs["Color"], sep.inputs["Color"])
        nt.links.new(sep.outputs["Green"], b.inputs["Roughness"])
        nt.links.new(sep.outputs["Blue"], b.inputs["Metallic"])
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nt.links.new(tex(nt, "nrm").outputs["Color"], nm.inputs["Color"])
        nt.links.new(nm.outputs["Normal"], b.inputs["Normal"])
        return nt, b, ta

    # Car_Paint: neutral bright clearcoat base (runtime tints albedo_color).
    _, b, _ = opaque("Car_Paint")
    b.inputs["Coat Weight"].default_value = 1.0
    b.inputs["Coat Roughness"].default_value = 0.04
    opaque("Car_Body")
    opaque("Car_Nylon", cull=False)
    nt, b, ta = opaque("Car_LED")
    nt.links.new(ta.outputs["Color"], b.inputs["Emission Color"])
    b.inputs["Emission Strength"].default_value = 1.0
    for name in ("Car_Glass", "Windshield_Glass", "Headlight_Glass", "Taillight_Glass"):
        m, nt, b = new(name, name in ("Headlight_Glass", "Taillight_Glass"))
        t = tex(nt, "glass")
        nt.links.new(t.outputs["Color"], b.inputs["Base Color"])
        nt.links.new(t.outputs["Alpha"], b.inputs["Alpha"])
        b.inputs["Roughness"].default_value = 0.06
        m.surface_render_method = "BLENDED"
    return mats


# =============================================================================
# MESH BUILDER (Godot metres, world space; pivot subtracted in finish())
# =============================================================================

MX = np.diag([-1.0, 1.0, 1.0, 1.0])            # mirror to the left side
ID = np.eye(4)
CREASE = math.cos(math.radians(50))


def vec(*p):
    return np.array(p, float)


def unit(v):
    v = np.asarray(v, float)
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


def tr(x, y, z):
    m = np.eye(4)
    m[:3, 3] = x, y, z
    return m


def rot(ax, deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    m = np.eye(4)
    i, j = {"X": (1, 2), "Y": (2, 0), "Z": (0, 1)}[ax]
    m[i, i], m[i, j], m[j, i], m[j, j] = c, -s, s, c
    return m


def tile_uv(key, uv):
    """0..1 tile coordinates (v up) -> atlas UV, 3 px inside the tile."""
    x, y, w, h = TILE[key]
    uv = np.clip(np.asarray(uv, float), 0, 1)
    return np.stack([(x + 3 + uv[:, 0] * (w - 6)) / N, 1 - (y + 3 + (1 - uv[:, 1]) * (h - 6)) / N], -1)


def glass_uv(key, uv):
    x, y, w, h = GLASS[key]
    uv = np.clip(np.asarray(uv, float), 0, 1)
    return np.stack([x + w * (0.002 + 0.996 * uv[:, 0]), 1 - (y + h * (0.002 + 0.996 * (1 - uv[:, 1])))], -1)


def auto_uv(key, p, n):
    ax = int(np.argmax(np.abs(n)))
    q = p[:, ((2, 1), (0, 2), (0, 1))[ax]]
    if key not in TILE_M:
        return tile_uv(key, q / 8.0 + 0.5)
    q = q / TILE_M[key]
    q = q - np.floor(q.min(0) + 1e-6)
    span = q.max(0) - q.min(0)
    q = np.where(span > 1, (q - q.min(0)) / np.maximum(span, 1e-9), q - np.maximum(q.max(0) - 1, 0))
    return tile_uv(key, q)


class Mesh:
    def __init__(self, name):
        self.name = name
        self.M = np.eye(4)
        self.p, self.n, self.uv, self.mat = [], [], [], []      # per triangle: (3,3), (3,3) or None, (3,2), name

    @staticmethod
    def material(key):
        return {"paint": "Car_Paint", "nylon": "Car_Nylon"}.get(key, "Car_Body")

    def face(self, pts, key, facing=None, nrm=None, uv=None, mat=None):
        """One convex polygon. Orientation follows `facing` (or the supplied vertex normals), never the winding."""
        p = np.asarray(pts, float)
        R = self.M[:3, :3]
        loc = p
        p = p @ R.T + self.M[:3, 3]
        if nrm is not None:
            nrm = np.asarray(nrm, float) @ R.T
            f = nrm.sum(0)
        else:
            f = R @ np.asarray(facing, float)
        a = np.cross(p, np.roll(p, -1, 0)).sum(0)
        if np.linalg.norm(a) < 2e-8:
            return
        if uv is None:
            uv = auto_uv(key, loc, a @ R)
        uv = np.asarray(uv, float)
        if a @ f < 0:
            p, uv = p[::-1], uv[::-1]
            nrm = None if nrm is None else nrm[::-1]
        k = len(p)
        fan = [(0, i, i + 1) for i in range(1, k - 1)]
        if k == 4 and np.linalg.norm(p[0] - p[2]) > np.linalg.norm(p[1] - p[3]) + 1e-6:
            fan = [(0, 1, 3), (1, 2, 3)]
        for t in fan:
            t = list(t)
            q = p[t]
            if np.linalg.norm(np.cross(q[1] - q[0], q[2] - q[0])) < 2e-8:
                continue
            self.p.append(q)
            self.n.append(None if nrm is None else nrm[t])
            self.uv.append(uv[t])
            self.mat.append(mat or self.material(key))

    # --- primitives -----------------------------------------------------------------------------------------------

    def at(self, m):
        """Context-free transform push: returns the old matrix so callers can restore it."""
        old = self.M
        self.M = old @ m
        return old

    def box(self, c, s, key, bevel=0.0, xf=None, skip="", mat=None):
        """Box, or (bevel > 0) a 44-triangle chamfered box whose weighted normals read as a soft radius."""
        old = self.at(tr(*c) @ (ID if xf is None else xf))
        h = np.array(s, float) / 2
        q = min(bevel, h.min() * 0.9)
        for ax in range(3):
            i, j = [k for k in range(3) if k != ax]
            for d in (-1, 1):
                if "-+"[d > 0] + "xyz"[ax] in skip:
                    continue
                pts = np.zeros((4, 3))
                pts[:, ax] = d * h[ax]
                pts[:, i] = np.array([-1, 1, 1, -1]) * (h[i] - q)
                pts[:, j] = np.array([-1, -1, 1, 1]) * (h[j] - q)
                f = np.zeros(3)
                f[ax] = d
                self.face(pts, key, f, mat=mat)
        if q > 0:
            for ax in range(3):
                i, j = [k for k in range(3) if k != ax]
                for a in (-1, 1):
                    for b in (-1, 1):
                        pts = np.zeros((4, 3))
                        pts[:, ax] = np.array([-1, 1, 1, -1]) * (h[ax] - q)
                        pts[:, i] = a * (h[i] - np.array([0, 0, q, q]))
                        pts[:, j] = b * (h[j] - np.array([q, q, 0, 0]))
                        f = np.zeros(3)
                        f[i], f[j] = a, b
                        self.face(pts, key, f, mat=mat)
            for sg in np.array(np.meshgrid((-1, 1), (-1, 1), (-1, 1))).T.reshape(-1, 3):
                self.face([sg * (h - q * (1 - np.eye(3)[k])) for k in range(3)], key, sg, mat=mat)
        self.M = old

    def tube(self, pts, r, key, segs=6, closed=False, mat=None, caps=True):
        p = np.asarray(pts, float)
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
            t = 2 * PI * np.arange(segs) / segs
            rings.append(p[i] + (np.outer(np.cos(t), up) + np.outer(np.sin(t), w)) * r)
        for i in range(n if closed else n - 1):
            A, B = rings[i], rings[(i + 1) % n]
            c = (p[i] + p[(i + 1) % n]) / 2
            for j in range(segs):
                q = np.array([A[j], A[(j + 1) % segs], B[(j + 1) % segs], B[j]])
                self.face(q, key, q.mean(0) - c, mat=mat)
        if caps and not closed:
            self.face(rings[0], key, p[0] - p[1], mat=mat)
            self.face(rings[-1], key, p[-1] - p[-2], mat=mat)

    def lathe(self, prof, segs, keys, uvf=None):
        """Revolves (x, r) points round X. Walking +x faces outward, walking outward in r faces -x."""
        ang = 2 * PI * np.arange(segs + 1) / segs
        for i in range(len(prof) - 1):
            (x0, r0), (x1, r1) = prof[i], prof[i + 1]
            key = keys if isinstance(keys, str) else keys[i]
            for j in range(segs):
                a, b = ang[j], ang[j + 1]
                q = [(x0, r0 * math.sin(a), r0 * math.cos(a)), (x0, r0 * math.sin(b), r0 * math.cos(b)),
                     (x1, r1 * math.sin(b), r1 * math.cos(b)), (x1, r1 * math.sin(a), r1 * math.cos(a))]
                uv = None
                if uvf:
                    uv = uvf(i, j)
                if r0 < 1e-6:
                    q.pop(1)
                    uv = None if uv is None else np.delete(uv, 1, 0)
                elif r1 < 1e-6:
                    q.pop(3)
                    uv = None if uv is None else np.delete(uv, 3, 0)
                m = (a + b) / 2
                self.face(q, key, (-(r1 - r0), (x1 - x0) * math.sin(m), (x1 - x0) * math.cos(m)), uv=uv)

    def decal(self, c, n, right, w, h, key, mat=None):
        """Flat textured card facing n, `right` = the reader's right-hand direction."""
        n, right = unit(n), np.asarray(right, float)
        right = unit(right - n * (right @ n))
        up = np.cross(n, right)
        c = np.asarray(c, float)
        pts = [c + right * w / 2 * a + up * h / 2 * b for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        self.face(pts, key, n, uv=tile_uv(key, [(0, 0), (1, 0), (1, 1), (0, 1)]), mat=mat)

    def strip(self, P, Nn, w, h, key, mat=None, sink=0.003, taper=0.0):
        """Raised moulding draped along surface points P with normals Nn: top face, two flanks, end caps."""
        P, Nn = np.asarray(P, float), unit(Nn)
        k = len(P)
        t = unit(np.gradient(P, axis=0))
        sd = unit(np.cross(t, Nn))
        ww = np.full(k, w / 2)
        if taper:
            ww *= 1 - taper * np.abs(np.linspace(-1, 1, k)) ** 3
        ww = ww[:, None]
        rows = [P - sd * ww - Nn * sink, P - sd * ww * 0.72 + Nn * h, P + sd * ww * 0.72 + Nn * h, P + sd * ww - Nn * sink]
        for i in range(k - 1):
            for a, f in ((0, -sd[i] + 0.5 * Nn[i]), (1, Nn[i]), (2, sd[i] + 0.5 * Nn[i])):
                self.face([rows[a][i], rows[a][i + 1], rows[a + 1][i + 1], rows[a + 1][i]], key, f, mat=mat)
        for i, sg in ((0, -1), (-1, 1)):
            self.face([r[i] for r in rows], key, sg * t[i], mat=mat)

    # --- skin panels ----------------------------------------------------------------------------------------------

    def skin(self, P, Nn, cells, key, mat=None, uvg=None, off=0.0, flip=False):
        """Draw grid cells with the skin's own smooth normals. key: str or f(r, c)."""
        Q = P + Nn * off
        for r, c in sorted(cells):
            k = key if isinstance(key, str) else key(r, c)
            if k is None:
                continue
            ix = ((r, c), (r, c + 1), (r + 1, c + 1), (r + 1, c))
            nn = np.array([Nn[i] for i in ix])
            self.face([Q[i] for i in ix], k, nrm=-nn if flip else nn, mat=mat,
                      uv=None if uvg is None else np.array([uvg[i] for i in ix]))

    def panel(self, P, Nn, cells, key, gap=0.0025, depth=0.014, flange="trim", keep=(), mat=None, lip=None, tuck=0.004):
        """A body panel: skin cells whose outline is pulled back by `gap` and turned inwards by `depth`.
        keep: predicate f(r0, c0, r1, c1) -> True for outline edges that are not shut lines.
        The flange leans `tuck` past the nominal edge, so no daylight shows through a gap.
        lip: optional predicate choosing which outline edges get the return flange (default: all of them)."""
        cells = set(cells)
        edges, around = {}, {}
        for r, c in cells:
            q = P[r:r + 2, c:c + 2].reshape(-1, 3).mean(0)
            for e in (((r, c), (r, c + 1)), ((r + 1, c), (r + 1, c + 1)), ((r, c), (r + 1, c)), ((r, c + 1), (r + 1, c + 1))):
                edges.setdefault(e, []).append(q)
        rim = [(e, q[0]) for e, q in edges.items() if len(q) == 1 and not (keep and keep(*e[0], *e[1]))]
        for (a, b), q in rim:
            d = P[b] - P[a]
            ln = np.linalg.norm(d)
            if ln < 1e-5:
                continue
            inw = q - P[a]
            inw = inw - d * (inw @ d) / ln ** 2
            for v in (a, b):
                inw_t = inw - Nn[v] * (inw @ Nn[v])
                if np.linalg.norm(inw_t) > 1e-5:
                    around.setdefault(v, []).append(unit(inw_t))
        Q, I = P.copy(), P - Nn * depth
        for v, ds in around.items():
            s = np.sum(ds, 0)
            m = np.linalg.norm(s)
            if m > 0.2:
                Q[v] = P[v] + s / m * gap
                I[v] = I[v] - s / m * tuck
        self.skin(Q, Nn, cells, key, mat)
        if depth > 0:
            for (a, b), q in rim:
                if lip and not lip(*a, *b):
                    continue
                self.face([Q[a], Q[b], I[b], I[a]], flange, (P[a] + P[b]) / 2 - q)

    def recess(self, P, Nn, cells, depth, key, wall="trim", fit=None):
        """A pocket behind the skin: floor at `depth`, walls facing in. fit: map the whole floor to one tile (rx, ry repeats)."""
        cells = set(cells)
        vs = sorted({(r + i, c + j) for r, c in cells for i in (0, 1) for j in (0, 1)})
        Q = P - Nn * depth
        uvg = None
        if fit:
            pts = np.array([Q[v] for v in vs])[:, :2]
            lo, hi = pts.min(0), pts.max(0)
            uvg = np.zeros(P.shape[:2] + (2,))
            uvs = tile_uv(key, (pts - lo) / (hi - lo) * np.array(fit))
            for v, t in zip(vs, uvs):
                uvg[v] = t
        self.skin(Q, Nn, cells, key, uvg=uvg)
        edges = {}
        for r, c in cells:
            q = P[r:r + 2, c:c + 2].reshape(-1, 3).mean(0)
            for e in (((r, c), (r, c + 1)), ((r + 1, c), (r + 1, c + 1)), ((r, c), (r + 1, c)), ((r, c + 1), (r + 1, c + 1))):
                edges.setdefault(e, []).append(q)
        for (a, b), q in edges.items():
            if len(q) == 1:
                self.face([P[a], P[b], Q[b], Q[a]], wall, q[0] - (P[a] + P[b]) / 2)

    # --- output ---------------------------------------------------------------------------------------------------

    def tris(self):
        return len(self.p)

    def arrays(self):
        """Welded positions, triangle indices, per-corner weighted normals, UVs and material slots."""
        P = np.array(self.p)
        cr = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
        un = unit(cr)
        ids, V, F = {}, [], np.zeros((len(P), 3), int)
        near = {}
        for t in range(len(P)):
            for k in range(3):
                q = tuple(np.round(P[t, k] / 2e-5).astype(int))
                i = ids.setdefault(q, len(V))
                if i == len(V):
                    V.append(P[t, k])
                F[t, k] = i
                near.setdefault(i, []).append(t)
        nn = np.zeros((len(P), 3, 3))
        for t in range(len(P)):
            if self.n[t] is not None:
                nn[t] = unit(self.n[t])
                continue
            for k in range(3):
                ts = [u for u in near[F[t, k]] if self.n[u] is None]
                ts = [u for u in ts if un[u] @ un[t] > CREASE]
                nn[t, k] = unit(cr[ts].sum(0))
        names = list(dict.fromkeys(self.mat))
        return np.array(V), F, nn, np.array(self.uv), names, np.array([names.index(m) for m in self.mat])

    def finish(self, mats, root, pivot):
        """Godot Y-up -> Blender Z-up, origin at the pivot, custom split normals straight from the skin."""
        V, F, nn, uv, names, mi = self.arrays()

        def g2b(a):
            return np.stack([a[..., 0], -a[..., 2], a[..., 1]], -1)

        me = bpy.data.meshes.new(self.name)
        me.from_pydata(g2b(V - np.asarray(pivot, float)).tolist(), [], F.tolist())
        for n in names:
            me.materials.append(mats[n])
        me.polygons.foreach_set("material_index", mi.astype(np.int32))
        me.polygons.foreach_set("use_smooth", np.ones(len(F), bool))
        layer = me.uv_layers.new(name="UVMap")
        layer.data.foreach_set("uv", uv.reshape(-1).astype(np.float32))
        me.update()
        me.normals_split_custom_set(g2b(nn).reshape(-1, 3).tolist())
        me.update()
        ob = bpy.data.objects.new(self.name, me)
        ob.parent = root
        ob.location = tuple(g2b(np.asarray(pivot, float)))
        bpy.context.scene.collection.objects.link(ob)
        return ob


# =============================================================================
# VEHICLE SPECS  (d = metres behind the nose, y = metres above the road, xf = fraction of half width)
# =============================================================================

XF = (0, .14, .28, .42, .53, .63, .73, .81, .88, .93, .965, .988, .998, 1.0)      # wrap columns, centre -> flank

SPECS = [
    {
        "slug": "subaru_outback", "name": "2024 Subaru Outback", "badge": "subaru", "plate": "482 NKR",
        "L": 4.87, "W": 1.855, "wb": 2.745, "fo": 0.93, "wr": 0.355, "ww": 0.225, "arch": 0.412, "flare": 0.016,
        "rocker": 0.235, "clad": 0.425, "proud": 0.014, "clad_key": "matte", "ring": 0.066,
        "top": [(0.10, .895), (0.50, .935), (0.93, .965), (1.42, 1.000), (2.50, 1.030), (3.60, 1.065), (4.87, 1.090)],
        "plan": [(0.5, .965), (1.5, .992), (2.5, 1.0), (3.4, .995), (4.3, .970)],
        "n": (2.7, 3.5), "corner": (.93, .93), "dip": (.015, .020),
        "nose": [(.20, .075), (.40, .020), (.55, .000), (.70, .012), (.84, .040), (.93, .095)],
        "tail": [(.25, .085), (.42, .012), (.55, .000), (.68, .018), (.72, .050), (.95, .070), (1.11, .115)],
        "front": [[(0, .245), (1, .245)], [(0, .300), (1, .300)], None, None, [(0, .525), (.63, .525), (.80, .470), (.95, .580), (1, .560)], [(0, .575), (.7, .580), (.95, .635), (1, .635)],
                  [(0, .700), (.5, .700), (1, .725)], [(0, .755), (.5, .752), (1, .785)], [(0, .815), (.5, .812), (1, .838)],
                  [(0, .868), (.5, .872), (1, .885)]],
        "rear": [[(0, .290), (1, .260)], [(0, .345), (1, .315)], None, None, [(0, .600), (.74, .600), (.87, .480), (.95, .620), (1, .600)], [(0, .690), (1, .690)],
                 [(0, .815), (.7, .815), (1, .865)], [(0, .890), (1, .910)], [(0, .965), (1, .972)], [(0, 1.045), (1, 1.040)]],
        "grille": (4, 5, 9), "lamp": (4, 11, 6, 8), "hex": {4: {5: -.07, 6: -.015, 7: .02, 8: .0, 9: -.05}},
        "tlamp": (5, 11, 6, 9), "gate": (6, 5),
        "gh": [(1.42, 1.42, "sail"), (1.66, 1.66, "fg"), (1.86, 1.86, "fg"), (2.06, 2.06, "fg"), (2.28, 2.30, "fg"),
               (2.44, 2.50, "bp"), (2.53, 2.58, "rg"), (2.86, 2.88, "rg"), (3.20, 3.16, "cp"), (3.27, 3.22, "qg"),
               (3.64, 3.56, "qg"), (4.02, 3.92, "qg"), (4.27, 4.16, "dp"), (None, 4.46, "end")],
        "header": 2.30, "rail": [(1.42, 1.000), (1.75, 1.250), (2.05, 1.440), (2.30, 1.535), (2.70, 1.590), (3.20, 1.598), (3.80, 1.572), (4.46, 1.505)],
        "crown": .042, "bow": (.20, .085, .075), "lean": .27, "curve": .22, "dbulge": .030,
        "doors": (1.475, 2.485, 3.205), "wheel_d": 2.00, "seat_d": 2.36, "rear_d": 3.30, "seat_y": .640,
        "spoke": ("split", 5), "rim": "alloy", "molding": "trim", "ridge": .012,
    },
    {
        "slug": "toyota_prius", "name": "2024 Toyota Prius", "badge": "toyota", "plate": "617 MPG",
        "L": 4.60, "W": 1.765, "wb": 2.750, "fo": 0.935, "wr": 0.339, "ww": 0.195, "arch": 0.380, "flare": 0.022,
        "rocker": 0.185, "clad": 0.275, "proud": -0.012, "clad_key": "trim", "ring": 0.0,
        "top": [(0.05, .695), (0.40, .785), (0.93, .862), (1.20, .885), (2.40, .935), (3.50, 1.000), (4.60, 1.045)],
        "plan": [(0.5, .955), (1.5, .985), (2.5, .990), (3.5, 1.0), (4.2, .960)],
        "n": (2.3, 2.9), "corner": (.93, .93), "dip": (-.006, .012),
        "nose": [(.15, .100), (.28, .045), (.45, .020), (.60, .000), (.66, .012), (.72, .060), (.80, .16)],
        "tail": [(.20, .140), (.34, .055), (.50, .012), (.66, .000), (.84, .022), (.97, .010), (1.03, .000), (1.08, .030)],
        "front": [[(0, .175), (1, .185)], [(0, .215), (1, .225)], None, None, [(0, .400), (.66, .400), (.82, .325), (.96, .450), (1, .430)], [(0, .470), (.7, .475), (.96, .510), (1, .510)],
                  [(0, .585), (.5, .590), (1, .665)], [(0, .622), (.5, .628), (1, .705)], [(0, .655), (.5, .662), (1, .745)],
                  [(0, .676), (.5, .685), (1, .775)]],
        "rear": [[(0, .220), (1, .205)], [(0, .250), (1, .240)], None, None, [(0, .460), (.74, .460), (.87, .325), (.95, .480), (1, .460)], [(0, .735), (1, .735)],
                 [(0, .870), (1, .880)], [(0, .935), (1, .935)], [(0, .985), (1, .980)], [(0, 1.020), (1, 1.012)]],
        "grille": None, "lamp": (4, 11, 6, 8), "hex": {},
        "tlamp": (5, 11, 7, 8), "gate": (6, 5),
        "gh": [(1.12, 1.12, "sail"), (1.44, 1.44, "fg"), (1.68, 1.68, "fg"), (1.92, 1.92, "fg"), (2.14, 2.16, "fg"),
               (2.38, 2.42, "bp"), (2.47, 2.51, "rg"), (2.80, 2.82, "rg"), (3.12, 3.10, "rg"), (3.38, 3.34, "cp"), (3.58, 3.52, "dp"), (None, 3.72, "end")],
        "header": 2.16, "rail": [(1.12, .879), (1.44, 1.046), (1.80, 1.222), (2.16, 1.340), (2.42, 1.374), (2.70, 1.376), (3.10, 1.345), (3.72, 1.245)],
        "crown": .048, "bow": (.26, .100, .050), "lean": .30, "curve": .30, "dbulge": .016,
        "doors": (1.345, 2.425, 3.270), "wheel_d": 1.86, "seat_d": 2.24, "rear_d": 3.08, "seat_y": .450,
        "spoke": ("fan", 10), "rim": "alloy", "molding": "trim", "ridge": .016,
    },
    {
        "slug": "honda_crv", "name": "2024 Honda CR-V", "badge": "honda", "plate": "935 LTH",
        "L": 4.69, "W": 1.845, "wb": 2.700, "fo": 0.910, "wr": 0.360, "ww": 0.230, "arch": 0.416, "flare": 0.020,
        "rocker": 0.240, "clad": 0.400, "proud": 0.010, "clad_key": "matte", "ring": 0.052,
        "top": [(0.08, .935), (0.50, .985), (0.91, 1.010), (1.34, 1.035), (2.50, 1.060), (3.60, 1.100), (4.69, 1.130)],
        "plan": [(0.5, .965), (1.5, .990), (2.5, .995), (3.4, 1.0), (4.1, .975)],
        "n": (3.0, 3.8), "corner": (.93, .93), "dip": (.012, .018),
        "nose": [(.20, .070), (.38, .012), (.55, .000), (.74, .008), (.88, .030), (.96, .085)],
        "tail": [(.25, .080), (.40, .012), (.55, .000), (.70, .020), (.74, .045), (.95, .060), (1.15, .110)],
        "front": [[(0, .245), (1, .250)], [(0, .305), (1, .305)], None, None, [(0, .505), (.63, .505), (.80, .445), (.95, .560), (1, .540)], [(0, .535), (.7, .560), (.95, .620), (1, .620)],
                  [(0, .735), (.5, .728), (1, .775)], [(0, .780), (.5, .772), (1, .815)], [(0, .830), (.5, .822), (1, .852)],
                  [(0, .890), (.5, .892), (1, .915)]],
        "rear": [[(0, .290), (1, .265)], [(0, .345), (1, .320)], None, None, [(0, .600), (.74, .600), (.87, .455), (.95, .600), (1, .580)], [(0, .705), (1, .705)],
                 [(0, .800), (1, .800)], [(0, .880), (1, .880)], [(0, .985), (1, .985)], [(0, 1.075), (1, 1.070)]],
        "grille": (4, 5, 8), "lamp": (4, 11, 6, 8), "hex": {4: {5: -.09, 6: -.01, 7: .02, 8: .01}},
        "tlamp": (6, 11, 7, 9), "gate": (6, 5),
        "gh": [(1.34, 1.34, "sail"), (1.56, 1.56, "fg"), (1.74, 1.74, "fg"), (1.94, 1.94, "fg"), (2.12, 2.14, "fg"),
               (2.37, 2.43, "bp"), (2.46, 2.51, "rg"), (2.80, 2.82, "rg"), (3.14, 3.11, "cp"), (3.21, 3.17, "qg"),
               (3.50, 3.44, "qg"), (3.76, 3.68, "dp"), (4.00, 3.92, "dp"), (None, 4.19, "end")],
        "header": 2.14, "rail": [(1.34, 1.035), (1.60, 1.255), (1.88, 1.452), (2.14, 1.560), (2.50, 1.615), (3.00, 1.625), (3.60, 1.600), (4.19, 1.535)],
        "crown": .040, "bow": (.18, .080, .060), "lean": .24, "curve": .22, "dbulge": .028,
        "doors": (1.395, 2.415, 3.165), "wheel_d": 1.92, "seat_d": 2.28, "rear_d": 3.20, "seat_y": .660,
        "spoke": ("split", 5), "rim": "alloy", "molding": "chrome", "ridge": .010,
    },
]


# =============================================================================
# BODY SURFACE
# =============================================================================

def curve(pts):
    """Monotone cubic (Fritsch-Carlson) through (x, y) points, flat outside the ends."""
    x, y = np.array(pts, float).T
    h, d = np.diff(x), np.diff(y) / np.diff(x)
    m = np.zeros_like(x)
    m[0], m[-1] = d[0], d[-1]
    for i in range(1, len(x) - 1):
        if d[i - 1] * d[i] > 0:
            w1, w2 = 2 * h[i] + h[i - 1], h[i] + 2 * h[i - 1]
            m[i] = (w1 + w2) / (w1 / d[i - 1] + w2 / d[i])

    def f(q):
        q = np.clip(np.asarray(q, float), x[0], x[-1])
        i = np.clip(np.searchsorted(x, q, side="right") - 1, 0, len(h) - 1)
        t = (q - x[i]) / h[i]
        return ((1 + 2 * t) * (1 - t) ** 2 * y[i] + t * (1 - t) ** 2 * h[i] * m[i]
                + t * t * (3 - 2 * t) * y[i + 1] + t * t * (t - 1) * h[i] * m[i + 1])
    return f


# Flank section: inset from the widest point against height (0 = rocker, 1 = shoulder). Peak at 0.72 = the character line.
FLANK = curve([(-.5, .060), (0, .030), (.14, .012), (.34, .020), (.52, .016), (.66, .006), (.72, .000), (.77, .006), (.90, .020), (.97, .034), (1.0, .050), (1.3, .060)])
CHAR = .72


def grid_normals(P):
    """Area-weighted vertex normals of an (R, C, 3) grid, pointing away from the car's core."""
    q = np.cross(P[1:, 1:] - P[:-1, :-1], P[1:, :-1] - P[:-1, 1:])
    n = np.zeros_like(P)
    n[:-1, :-1] += q
    n[1:, :-1] += q
    n[:-1, 1:] += q
    n[1:, 1:] += q
    mid = (P[1:, 1:] + P[:-1, :-1]) / 2
    core = np.stack([mid[..., 0] * 0, np.full(mid.shape[:2], 0.6), mid[..., 2] * 0.80], -1)
    if (q * (mid - core)).sum() < 0:
        n = -n
    return unit(n)


class Body:
    """Every sculpted surface of one car. All outputs are Godot world coordinates."""

    def __init__(self, s):
        self.s = s
        L = s["L"]
        self.zn, self.zt = -L / 2, L / 2
        self.fz = self.zn + s["fo"]
        self.rz = self.fz + s["wb"]
        self.half = s["W"] / 2
        self.R, self.wr = s["arch"], s["wr"]
        self.zf0, self.zr1 = self.fz - self.R, self.rz + self.R
        tc, pc = curve(s["top"]), curve(s["plan"])
        self.top = lambda z: tc(np.asarray(z) - self.zn)
        self.plan = lambda z: pc(np.asarray(z) - self.zn) * self.half
        self.nose, self.tail = curve(s["nose"]), curve(s["tail"])
        rc = curve(s["rail"])
        self.rail_y = lambda d: rc(d)
        self.y0 = s["rocker"]
        self.wrap()
        self.greenhouse()
        self.bonnet()

    # --- flank and nose / tail wrap -------------------------------------------------------------------------------

    def char(self, z):
        """Height of the character line: a steady wedge that swells over each wheel arch."""
        z = np.asarray(z, float)
        ch = self.y0 + CHAR * (self.top(z) - self.y0)
        for az in (self.fz, self.rz):
            lift = self.wr + self.R + 0.056 - (self.y0 + CHAR * (float(self.top(az)) - self.y0))
            ch = ch + max(lift, 0) * np.exp(-((z - az) / 0.62) ** 4)
        return ch

    def width(self, y, z, step=True):
        """Half width of the flank (valid between the outer arch edges). step=False leaves the cladding ledge out."""
        s = self.s
        y, z = np.asarray(y, float), np.asarray(z, float)
        ch, top = self.char(z), self.top(z)
        hh = np.where(y < ch, CHAR * (y - self.y0) / (ch - self.y0), CHAR + (1 - CHAR) * (y - ch) / (top - ch))
        x = self.plan(z) - FLANK(hh)
        x = x + step * s["proud"] * np.clip((s["clad"] + 0.008 - y) / 0.008, 0, 1)
        for az in (self.fz, self.rz):
            d = np.hypot(y - self.wr, z - az) - self.R
            x = x + s["flare"] * np.exp(-(np.maximum(d, 0) / 0.085) ** 2)
            x = x + 0.012 * np.exp(-((z - az) / 0.42) ** 2 - ((hh - 0.84) / 0.16) ** 2)        # haunches
        zd = (z - (self.fz + self.rz) / 2) / 0.95
        x = x - 0.016 * np.exp(-zd ** 4) * np.exp(-((hh - 0.40) / 0.17) ** 2)                 # door scallop
        return x

    def depth(self, y, front):
        return (self.zf0 - self.zn - self.nose(y)) if front else (self.zt - self.tail(y) - self.zr1)

    def halfwidth(self, y, z, step=True):
        """Half width anywhere along the car, including the rounded nose and tail."""
        y, z = np.broadcast_arrays(np.asarray(y, float), np.asarray(z, float))
        x = self.width(y, np.clip(z, self.zf0, self.zr1), step)
        for front, n, u in ((True, self.s["n"][0], self.zf0 - z), (False, self.s["n"][1], z - self.zr1)):
            q = np.clip(u / self.depth(y, front), 0, 1)
            x = np.where(u > 0, x * (1 - q ** n) ** (1 / n), x)
        return x

    def fascia(self, front, xf, y, off=0.0, normal=False):
        """Point (and normal) on the nose or tail wrap, right-hand side for xf > 0."""
        xf, y = np.broadcast_arrays(np.asarray(xf, float), np.asarray(y, float))

        def at(a, h):
            n = self.s["n"][0 if front else 1]
            z0 = self.zf0 if front else self.zr1
            q = np.maximum(1 - np.abs(a) ** n, 0) ** (1 / n) * self.depth(h, front)
            return np.stack([a * self.width(h, z0), h, z0 - q if front else z0 + q], -1)

        p = at(xf, y)
        if not normal and off == 0:
            return p
        e = np.minimum(0.004, (1 - np.abs(xf)) * 0.5)
        du = at(xf + e, y) - at(xf - e, y)
        dv = at(xf, y + 0.006) - at(xf, y - 0.006)
        n = unit(np.cross(du, dv))
        n = np.where(((n[..., 2] > 0) == front)[..., None], -n, n)
        return (p + n * off, n) if normal else p + n * off

    def side_rows(self, z, yb):
        """Eleven row heights on the flank: sill, door bottom, cladding step, mid door, character line, shoulder."""
        top, y0, c = float(self.top(z)), self.y0, self.s["clad"]
        ch = float(self.char(z))
        r = [y0, y0 + 0.05, c, c + 0.008, 0, 0, ch - 0.026, ch, ch + 0.4 * (top - ch), top - 0.016, top]
        r[4] = r[3] + (r[6] - r[3]) * 0.36
        r[5] = r[3] + (r[6] - r[3]) * 0.72
        if yb > y0:
            for k in range(6):
                r[k] = yb + (r[k] - y0) * (r[6] - yb) / (r[6] - y0)
        return np.array(r)

    def wrap_rows(self, front, xf):
        """Row heights at a nose / tail column: styled by the spec, easing into the flank rows at the arch."""
        s = self.s
        z0 = self.zf0 if front else self.zr1
        side = self.side_rows(z0, 0)
        t = s["front" if front else "rear"]
        i = 0 if front else 1
        q = (1 - xf ** s["n"][i]) ** (1 / s["n"][i])
        w = 1 - smooth(0.0, 0.62, q)
        y = np.zeros(11)
        for k in range(10):
            base = [s["clad"], s["clad"] + 0.008][k - 2] if t[k] is None else float(curve(t[k])(xf))
            y[k] = base + (side[k] - base) * w
        xc = s["corner"][i]
        h = 1.0
        for _ in range(6):                                             # shoulder height depends on where it lands in z
            a = max(xf, xc)
            h = float(self.top(self.fascia(front, a, h)[2])) + s["dip"][i] * max(0.0, 1 - (xf / xc) ** 2)
        y[10] = h
        y[9] = min(y[9], h - 0.010)
        return y

    def wrap(self):
        """Right half of the skin from nose centre round the flank to tail centre: P[row, column]."""
        s = self.s
        cols, tag = [], []
        for c, xf in enumerate(XF):
            y = self.wrap_rows(True, xf)
            sk = np.array([s["hex"].get(c, {}).get(r, 0.0) for r in range(11)])
            cols.append(self.fascia(True, np.minimum(xf + sk, 1), y))
            tag.append(("f", c))

        def flank(z, yb, t):
            y = self.side_rows(z, yb)
            cols.append(np.stack([self.width(y, z), y, np.full(11, float(z))], -1))
            tag.append(t)

        def arch(az, t):
            for k, a in enumerate(np.linspace(0, PI, 11)):
                flank(az - self.R * math.cos(a), self.wr + self.R * math.sin(a), (t, k))

        d0, d1, d2 = (self.zn + d for d in s["doors"])
        arch(self.fz, "af")
        flank(self.fz + self.R, 0, ("s", 0))
        for k, z in enumerate(np.linspace(d0, d1, 5)):
            flank(z, 0, ("d", k))
        for k, z in enumerate(np.linspace(d1, d2, 4)[1:]):
            flank(z, 0, ("d", 5 + k))
        if self.rz - self.R - d2 > 0.004:
            flank(self.rz - self.R, 0, ("s", 1))
        arch(self.rz, "ar")
        for c in range(len(XF) - 1, -1, -1):
            cols.append(self.fascia(False, XF[c], self.wrap_rows(False, XF[c])))
            tag.append(("r", c))
        self.P = np.stack(cols, 1)
        self.tag = tag
        self.col = {t: i for i, t in enumerate(tag)}
        C = self.P.shape[1]
        flip = np.array([-1, 1, 1.0])
        # Full-width copies: nose-centred (column C-1+c) and tail-centred (column c; mirrored side beyond C-1).
        self.PF = np.concatenate([self.P[:, :0:-1] * flip, self.P], 1)
        self.NF = grid_normals(self.PF)
        self.PR = np.concatenate([self.P, self.P[:, -2::-1] * flip], 1)
        self.NR = grid_normals(self.PR)
        self.Nn = self.NF[:, C - 1:].copy()
        self.Nn[:, C - 8:] = self.NR[:, C - 8:C]
        self.C = C
        # The flank is an exact function, so take its normals from the function: no kink where columns bunch at the arches.
        e = 0.005
        for c, (kind, k) in enumerate(tag):
            if kind in "fr" and k < len(XF) - 2:
                continue
            y, z = self.P[:, c, 1], self.P[:, c, 2]
            dy = (self.halfwidth(y + e, z, False) - self.halfwidth(y - e, z, False)) / (2 * e)
            dz = (self.halfwidth(y, z + e, False) - self.halfwidth(y, z - e, False)) / (2 * e)
            n = unit(np.stack([np.ones(11), -dy, -dz], -1))
            self.Nn[:, c] = self.NF[:, C - 1 + c] = self.NR[:, c] = n
            self.NF[:, C - 1 - c] = self.NR[:, 2 * (C - 1) - c] = n * flip

    # --- greenhouse -----------------------------------------------------------------------------------------------

    def cabin_x(self, y, z):
        """Side glass / pillar plane: leans in above the belt with a little barrel."""
        yb = self.top(z)
        h = np.maximum(np.asarray(y, float) - yb, 0)
        ledge = 0.024 * (1 - smooth(self.zc - 0.35, self.zc, z))
        return self.halfwidth(yb, z) - ledge - self.s["lean"] * h - self.s["curve"] * h * h

    def greenhouse(self):
        s = self.s
        xc = s["corner"][1]
        yc = self.wrap_rows(False, xc)[10]
        corner = self.fascia(False, xc, yc)
        self.zc = corner[2]
        dts = [g[1] for g in s["gh"]]
        rail = [np.array([self.cabin_x(self.rail_y(d), self.zn + d), self.rail_y(d), self.zn + d]) for d in dts]
        rail[0][1] = float(self.top(rail[0][2])) + 0.003
        last = rail[-1]
        self.kh = dts.index(s["header"])
        self.kr = len(rail) - 1
        for t in (0.25, 0.5, 0.75, 1.0):
            p = last + (corner - last) * t
            p[1:] += s["dbulge"] * 4 * t * (1 - t) * unit(vec(corner[2] - last[2], last[1] - corner[1]))
            rail.append(p)
        self.rail = np.array(rail)
        K = len(rail)
        # Windshield-roof-backlight skin. Rows follow the rail, columns cross the car.
        half_u = np.array([0, .24, .48, .70, .84, .93, 1.0])
        self.U = np.concatenate([-half_u[:0:-1], half_u])
        end = np.stack([self.fascia(False, abs(u) * xc, self.wrap_rows(False, abs(u) * xc)[10]) for u in self.U])
        b0, b1, b2 = s["bow"]
        S = np.zeros((K, len(self.U), 3))
        u2 = 1 - np.abs(self.U) ** 2.0
        u26 = 1 - np.abs(self.U) ** 2.6
        zr = self.rail[:, 2]
        for k in range(K):
            E = self.rail[k]
            if k <= self.kh:
                t = smooth(zr[0], zr[self.kh], zr[k])
                bow, rise = -(b0 + (b1 - b0) * t), 0.018 + (s["crown"] - 0.018) * t
            elif k <= self.kr:
                t = (zr[k] - zr[self.kh]) / (zr[self.kr] - zr[self.kh])
                bow, rise = -b1 * (1 - smooth(0, .6, t)) + b2 * smooth(.4, 1, t), s["crown"]
            else:
                t = (k - self.kr) / (K - 1 - self.kr)
                S[k, :, 0] = E[0] * self.U
                S[k, :, 1] = E[1] + s["crown"] * u26 * (1 - t) + (end[:, 1] - E[1]) * (t == 1)
                S[k, :, 2] = E[2] + b2 * u2 * (1 - t) + (end[:, 2] - corner[2]) * t
                if t == 1:
                    S[k] = end
                    S[k, :, 0] *= np.sign(self.U)
                continue
            S[k] = np.stack([E[0] * self.U, E[1] + rise * u26, E[2] + bow * u2], -1)
        self.S, self.SN = S, grid_normals(S)
        # Side glass and pillars: [shoulder edge, belt, glass sill, glass head, rail] x columns.
        G, kind = [], []
        zb = [self.zc if g[0] is None else self.zn + g[0] for g in s["gh"]] + [self.zc] * 4
        for j, z in enumerate(zb):
            yt = float(self.top(z)) if j < len(s["gh"]) - 1 else float(yc)
            e = np.array([float(self.halfwidth(yt, z)), yt, z])
            if j >= len(s["gh"]) - 1:
                e = corner.copy()
            a = np.array([float(self.cabin_x(yt, z)), yt + 0.003, z])
            if j >= len(s["gh"]) - 1:
                a = corner.copy()
            b = self.rail[j]
            ln = np.linalg.norm(b - a)
            f0, f1 = min(0.014, 0.2 * ln), ln - min(0.042, 0.45 * ln)
            col = [e, a]
            for f in (f0, f1, ln):
                p = a + (b - a) * (f / max(ln, 1e-9))
                if f < ln and ln > 0.02:
                    p[0] = float(self.cabin_x(p[1], p[2])) if p[2] < self.zc - 0.02 else p[0]
                col.append(p)
            G.append(col)
            kind.append(s["gh"][j][2] if j < len(s["gh"]) - 1 else "dp")
        self.G = np.transpose(np.array(G), (1, 0, 2))
        self.GN = self.side_normals(self.G)
        self.kind = kind[:-1]                       # one entry per cell between columns

    @staticmethod
    def side_normals(G):
        n = grid_normals(G)
        sgn = np.sign((n[1:-1, :, 0]).sum())
        n = n * (sgn if sgn else 1)
        bad = np.linalg.norm(n, axis=-1) < 0.5
        n[bad] = (1, 0, 0)
        n[:2] = unit(n[:2] * 0 + (0.94, 0.34, 0))
        return n

    # --- bonnet and fender tops -----------------------------------------------------------------------------------

    def bonnet(self):
        """Hood + fender-top skin between the nose edge, the two shoulder lines and the cowl."""
        s = self.s
        xc = s["corner"][0]
        C0 = self.P[10]
        a = self.col[("f", XF.index(xc))]
        zA = self.zn + s["gh"][0][0]
        ze = [p[2] for p in C0[a:] if p[2] < zA - 0.05] + [zA]
        ze = np.array(sorted(set(np.round(ze, 5))))
        hu = np.array([x / xc for x in XF[:XF.index(xc) + 1]])
        self.hood_u = np.concatenate([-hu[:0:-1], hu])
        self.hood_fender = self.bonnet_at(self.hood_u, ze)
        self.hood_ze = ze
        self.zA = zA

    def bonnet_at(self, u, ze):
        s = self.s
        xc = s["corner"][0]
        zA = self.zn + s["gh"][0][0]
        F = np.stack([self.fascia(True, abs(q) * xc, self.wrap_rows(True, abs(q) * xc)[10]) for q in u])
        F1 = self.fascia(True, xc, self.wrap_rows(True, xc)[10])
        out = np.zeros((len(ze), len(u), 3))
        au = np.abs(u)
        for i, z in enumerate(ze):
            q = np.clip((z - F1[2]) / (zA - F1[2]), 0, 1)
            yt = float(self.top(z))
            x = float(self.halfwidth(yt, z)) if i else F1[0]
            bow = -s["bow"][0] * (1 - au ** 2)
            y = yt + (F[:, 1] - F1[1]) * (1 - q) ** 2 + self.hood_crown(q) * (1 - au ** 2.6)
            y = y + s["ridge"] * math.sin(PI * min(1, q * 1.05) ** 0.8) * np.exp(-((au - 0.60) / 0.11) ** 2)
            out[i] = np.stack([x * u, y, z + (F[:, 2] - F1[2]) * (1 - q) + bow * q], -1)
        return out

    def hood_crown(self, q):
        h = {"toyota_prius": 0.030}.get(self.s["slug"], 0.045)
        return h * (1 - (1 - q) ** 2.2) * (1 - 0.62 * smooth(0.6, 1.0, q))

    def on_side(self, y, z, off=0.0):
        """Point and normal on the right flank."""
        e = 0.006
        p = vec(float(self.width(y, z)), y, z)
        dy = (float(self.width(y + e, z)) - float(self.width(y - e, z))) / (2 * e)
        dz = (float(self.width(y, z + e)) - float(self.width(y, z - e))) / (2 * e)
        n = unit(vec(1, -dy, -dz))
        return p + n * off, n

    def on_top(self, u, k, off=0.0):
        """Point and normal on the windshield-roof-backlight skin at column fraction u, fractional row k."""
        i = min(int(k), len(self.S) - 2)
        j = int(np.clip(np.searchsorted(self.U, u, side="right") - 1, 0, len(self.U) - 2))
        a, b = k - i, (u - self.U[j]) / (self.U[j + 1] - self.U[j])

        def lerp(A):
            return (A[i, j] * (1 - b) + A[i, j + 1] * b) * (1 - a) + (A[i + 1, j] * (1 - b) + A[i + 1, j + 1] * b) * a
        n = unit(lerp(self.SN))
        return lerp(self.S) + n * off, n


# =============================================================================
# EXTERIOR PARTS
# =============================================================================

def align(p, n):
    """Frame at p whose local +X points along n."""
    n = unit(n)
    a = np.cross(n, (0, 1, 0))
    a = unit(a) if np.linalg.norm(a) > 1e-3 else vec(0, 0, 1)
    m = np.eye(4)
    m[:3, 0], m[:3, 1], m[:3, 2], m[:3, 3] = n, np.cross(a, n), a, p
    return m


def both(cells, width):
    """Mirror a set of right-hand grid cells across a full-width grid of `width` cells."""
    return set(cells) | {(r, width - 1 - c) for r, c in cells}


def rim_of(cells):
    """Every grid edge (r0, c0, r1, c1) touching a set of cells."""
    return {e for r, c in cells for e in ((r, c, r, c + 1), (r + 1, c, r + 1, c + 1), (r, c, r + 1, c), (r, c + 1, r + 1, c + 1))}


def flat_uv(shape, key):
    return np.broadcast_to(glass_uv(key, [(0.5, 0.5)])[0], shape[:2] + (2,))


def front_line(B, pts, off=0.0):
    a = np.array(pts, float)
    return B.fascia(True, a[:, 0], a[:, 1], off, normal=True)


def rear_line(B, pts, off=0.0):
    a = np.array(pts, float)
    return B.fascia(False, a[:, 0], a[:, 1], off, normal=True)


def round_path(pts, r=0.35):
    """Chaikin-style corner cut so LED signatures turn instead of snapping."""
    p = np.array(pts, float)
    out = [p[0]]
    for a, b, c in zip(p, p[1:], p[2:]):
        out += [b + (a - b) * r, b + (c - b) * r]
    return np.array(out + [p[-1]])


def chassis_body(B):
    """Fenders, quarters, sills, pillars, roof, lamps, cladding, wheel wells, brakes and undertray."""
    s, b, C = B.s, Mesh("Chassis_Body"), B.C
    o, w = C - 1, 2 * (C - 1)                   # PF: column o + c; w cells across the loop
    lc0, lc1, lr0, lr1 = s["lamp"]
    tc0, tc1, tr0, tr1 = s["tlamp"]
    gate = s["gate"][0]
    door0, door1 = B.col[("d", 0)], B.col[("d", 7)]
    lamp = {(r, c) for r in range(lr0, lr1) for c in range(lc0, lc1)}
    tail = {(r, C - 2 - c) for r in range(tr0, tr1) for c in range(max(tc0, gate), tc1)}
    cells = {(r, c) for r in range(6, 10) for c in range(lc0, 13)} - lamp
    cells |= {(r, c) for r in range(10) for c in range(13, door0)}
    cells |= {(0, c) for c in range(door0, door1)}
    cells |= {(r, c) for r in range(10) for c in range(door1, B.col[("r", 13)])}
    cells |= {(r, C - 2 - c) for r in range(5, 10) for c in range(gate, 13)} - tail

    def key(r, c):
        y = B.PF[r:r + 2, c:c + 2, 1].mean()
        return s["clad_key"] if y < s["clad"] + 0.004 else "paint"

    def full(cs):
        return both({(r, o + c) for r, c in cs}, w)

    bezel = rim_of(full(lamp | tail))
    b.panel(B.PF, B.NF, full(cells), key, keep=lambda *e: e[0] == e[2] == 10 or e in bezel,
            lip=lambda r0, c0, r1, c1: r0 == r1 == 0, depth=0.030, tuck=0.0)

    # --- lamps: black bowl, projectors, clear lens, LED signature standing proud of the lens
    b.recess(B.PF, B.NF, full(lamp), 0.045, "black", "black")
    b.skin(B.PF, B.NF, full(lamp), "lens", mat="Headlight_Glass", uvg=flat_uv(B.PF.shape, "head"), off=-0.002)
    b.skin(B.PF, B.NF, full(tail), "red", off=-0.012)
    b.skin(B.PF, B.NF, full(tail), "lens", mat="Taillight_Glass", uvg=flat_uv(B.PF.shape, "tail"), off=-0.001)
    for M in (ID, MX):
        b.M = M
        for xf in (0.645, 0.755):
            y = B.wrap_rows(True, xf)
            p, n = front_line(B, [(xf, (y[lr0] + y[lr1]) / 2)], -0.032)
            r = min(0.030, (y[lr1] - y[lr0]) * 0.36)
            old = b.at(align(p[0], unit(n[0] + (0, 0, -1.5))))
            b.lathe([(0.0, r), (0.014, r * 0.96), (0.020, 0)], 8, ["chrome", "lens"])
            b.M = old
        for path, h in drl_paths(B):
            P, n = front_line(B, path)
            b.strip(P, n, h, 0.0035, "drl", mat="Car_LED")
        y = B.wrap_rows(True, 0.975)
        P, n = front_line(B, [(0.967, y[6] + 0.008), (0.984, y[6] + 0.008)])
        b.strip(P, n, 0.012, 0.003, "amber")
        for path, h in tail_paths(B, outer=True):
            P, n = rear_line(B, path)
            b.strip(P, n, h, 0.0035, "red", mat="Car_LED")
    b.M = ID

    # --- fender tops, cowl, roof, pillars
    U, H = B.hood_u, B.hood_fender
    HN = grid_normals(H)
    out = [j for j in range(len(U) - 1) if abs(U[j] + U[j + 1]) / 2 > 0.872]
    b.panel(H, HN, {(i, j) for i in range(len(H) - 1) for j in out}, "paint",
            keep=lambda r0, c0, r1, c1: r0 == r1 or c0 in (0, len(U) - 1), lip=lambda *e: False)
    Cw = B.bonnet_at(U, np.array([B.zA - 0.065, B.zA + 0.004]))
    b.skin(Cw, grid_normals(Cw), {(0, j) for j in range(1, len(U) - 2)}, "trim")
    K, kh, kr = len(B.S), B.kh, B.kr
    nu = len(B.U) - 1
    edge = {0, nu - 1}
    vlamp = {(k, j) for k in range(kr + 1, K - 1) for j in edge} if s["slug"] == "honda_crv" else set()
    skin = {(k, j) for k in range(K - 1) for j in range(nu) if kh <= k < kr or j in edge} - vlamp
    b.panel(B.S, B.SN, skin, "paint", keep=lambda r0, c0, r1, c1: c0 == c1 and c0 in (0, nu), depth=0.010,
            lip=lambda r0, c0, r1, c1: max(r0, r1) <= kh or r0 == r1 == kr)
    if vlamp:
        b.skin(B.S, B.SN, vlamp, "red", off=-0.008)
        b.skin(B.S, B.SN, vlamp, "lens", mat="Taillight_Glass", uvg=flat_uv(B.S.shape, "tail"))
        for M, u in ((ID, 0.965), (MX, 0.965)):                       # the LED climbs the pillar
            b.M = M
            q = [B.on_top(u, k) for k in np.linspace(kr + 1.15, K - 1.05, 5)]
            b.strip([a for a, _ in q], [n for _, n in q], 0.022, 0.004, "red", mat="Car_LED")
        b.M = ID
    head = B.S[kh:kr + 1:2]
    if (kr - kh) % 2:
        head = np.concatenate([head, B.S[kr:kr + 1]])
    head = head[:, ::2] - (0, 0.035, 0)
    b.skin(head, grid_normals(head), {(i, j) for i in range(len(head) - 1) for j in range(head.shape[1] - 1)}, "carpet", flip=True)
    pillar = {"sail": "trim", "fg": "trim", "rg": "trim", "qg": "trim", "bp": "black", "cp": "black", "dp": "paint"}
    for M in (ID, MX):
        b.M = M
        b.skin(B.G, B.GN, {(3, j) for j in range(len(B.kind))}, lambda r, j: pillar[B.kind[j]])
        solid = {(r, j) for r in range(3) for j, k in enumerate(B.kind) if k in ("bp", "cp", "dp")}
        b.skin(B.G, B.GN, solid | {(r, j) for r in (0, 1) for j, k in enumerate(B.kind) if k == "qg"},
               lambda r, j: "paint" if B.kind[j] == "dp" else (s["molding"] if r == 0 else pillar[B.kind[j]]))
        b.skin(B.S, B.SN, {(k, nu - 1) for k in range(kh)}, "trim", off=-0.014, flip=True)
        for j, k in enumerate(B.kind[:len(s["gh"]) - 1]):                # shoulder fillet: the tail curves, the pillar foot is straight
            a, c = B.G[0, j], B.G[0, j + 1]
            arc = [q for q in B.P[10] if a[2] + 1e-4 < q[2] < c[2] - 1e-4 and q[0] > 0.3]
            if k == "dp" and arc:
                b.face([a] + arc + [c], "paint", nrm=np.tile(unit(vec(0.55, 0.83, 0)), (len(arc) + 2, 1)))
        quarter = {(2, j) for j, k in enumerate(B.kind) if k == "qg"}
        b.skin(B.G, B.GN, quarter, "lens", mat="Car_Glass", uvg=side_uv(B))
        # Pillar backs and quarter trim: the cabin side of everything solid
        n = len(s["gh"]) - 2
        b.skin(B.G, B.GN, {(2, j) for j, k in enumerate(B.kind[:n]) if k in ("sail", "bp", "cp", "dp")} | {(3, j) for j in range(n)},
               "trim", off=-0.014, flip=True)
        x = float(B.halfwidth(0.7, B.rz)) - 0.10
        zq = [B.zn + s["doors"][2] - 0.02, B.rz, B.zr1 - 0.05, B.zt - 0.30]
        xs = [x, x, x, x - 0.10]
        for i in range(3):
            b.face([(xs[i], 0.34, zq[i]), (xs[i + 1], 0.34, zq[i + 1]),
                    (xs[i + 1], float(B.top(zq[i + 1])) + 0.005, zq[i + 1]), (xs[i], float(B.top(zq[i])) + 0.005, zq[i])], "trim", (-1, 0, 0))
        for az, rear in ((B.fz, False), (B.rz, True)):
            wheel_arch(b, B, az, rear)
    b.M = ID
    roof_gear(b, B)
    wipers(b, B)

    # --- undertray, exhaust, suspension beams
    fl = B.y0 + 0.02
    b.box((0, fl, (B.zf0 + B.zn) / 2 + 0.09), (B.half * 1.40, 0.03, B.zf0 - B.zn - 0.12), "matte")
    b.box((0, fl, 0), (B.half * 1.24, 0.03, B.zr1 - B.zf0 + 0.02), "matte")
    zm0, zm1 = B.fz + B.R + 0.01, B.rz - B.R - 0.01
    b.box((0, fl, (zm0 + zm1) / 2), (B.half * 1.86, 0.03, zm1 - zm0), "matte")
    b.box((0, fl + 0.03, (B.zr1 + B.zt) / 2 - 0.10), (B.half * 1.40, 0.03, B.zt - B.zr1 - 0.14), "matte")
    for az in (B.fz, B.rz):
        b.box((0, B.wr - 0.06, az), (B.half * 1.30, 0.07, 0.10), "cast")
    b.tube([(-0.30, fl - 0.012, 0.2), (-0.34, fl - 0.008, B.rz + 0.1), (-0.50, fl - 0.01, B.zt - 0.22)], 0.028, "cast", 5)
    return b


def side_uv(B):
    """Side glass maps to its plain tinted tile."""
    R, Cc = B.G.shape[:2]
    u, v = np.meshgrid(np.linspace(0, 1, Cc), np.linspace(0, 1, R))
    return glass_uv("side", np.stack([u.ravel(), v.ravel()], -1)).reshape(R, Cc, 2)


def drl_paths(B):
    """Daytime-running signature per car: (points in (xf, y), strip height)."""
    lo = {xf: B.wrap_rows(True, xf) for xf in (0.57, 0.64, 0.70, 0.78, 0.86, 0.92, 0.95, 0.968)}
    a, c = B.s["lamp"][2], B.s["lamp"][3]
    if B.s["slug"] == "subaru_outback":                  # the "C" hugging the outer end of each lamp
        return [(round_path([(0.70, lo[0.70][c] - .013), (0.86, lo[0.86][c] - .013), (0.95, lo[0.95][c] - .014),
                             (0.95, lo[0.95][a] + .016), (0.86, lo[0.86][a] + .014), (0.70, lo[0.70][a] + .013)]), 0.017)]
    if B.s["slug"] == "toyota_prius":                    # slim hammerhead blade that hooks down into the cheek
        return [(round_path([(0.57, lo[0.57][c] - .010), (0.70, lo[0.70][c] - .010), (0.86, lo[0.86][c] - .012), (0.962, lo[0.968][c] - .016),
                             (0.950, lo[0.95][a] - .050), (0.90, lo[0.92][a] - .105), (0.83, lo[0.86][a] - .130)]), 0.016)]
    return [(np.array([(xf, lo[xf][c] - .012) for xf in (0.57, 0.64, 0.70, 0.78, 0.86, 0.92, 0.968)]), 0.015),
            (np.array([(xf, lo[xf][a] + .012) for xf in (0.78, 0.86, 0.92)]), 0.010)]


def tail_paths(B, outer):
    """Tail signature per car. outer: the body-mounted half; otherwise the piece that rides on the hatch."""
    edge = XF[B.s["gate"][0]]
    y = {xf: B.wrap_rows(False, xf) for xf in (0.66, 0.70, 0.75, 0.86, 0.94, 0.968)}
    if B.s["slug"] == "subaru_outback":                  # C-clamps
        if not outer:
            return [(np.array([(0.650, y[0.66][9] - .018), (edge - .012, y[0.70][9] - .018)]), 0.020),
                    (np.array([(0.650, y[0.66][6] + .018), (edge - .012, y[0.70][6] + .018)]), 0.020)]
        return [(round_path([(edge + .012, y[0.75][9] - .018), (0.86, y[0.86][9] - .018), (0.955, y[0.94][9] - .022), (0.955, y[0.94][6] + .022),
                             (0.86, y[0.86][6] + .018), (edge + .012, y[0.75][6] + .018)]), 0.020)]
    if B.s["slug"] == "toyota_prius":                    # one uninterrupted blade
        ym = lambda q: (q[7] + q[8]) / 2
        if not outer:
            return []
        return [(np.array([(edge + .010, ym(y[0.75])), (0.80, ym(y[0.75])), (0.86, ym(y[0.86])), (0.94, ym(y[0.94])), (0.972, ym(y[0.968]))]), 0.022)]
    if not outer:
        return []
    return [(round_path([(edge + .012, y[0.75][7] + .024), (0.86, y[0.86][7] + .024), (0.945, y[0.94][7] + .030), (0.955, y[0.94][9] - .008)]), 0.024)]


def wheel_arch(b, B, az, rear):
    """Cladding flare, wheel-well liner, caliper, hub carrier and damper for one right-hand corner."""
    s, R, wr = B.s, B.R, B.wr
    path = [(az - R, B.y0, -1, 0)]
    path += [(az - R * math.cos(a), wr + R * math.sin(a), -math.cos(a), math.sin(a)) for a in np.linspace(0, PI, 11)]
    path += [(az + R, B.y0, 1, 0)]
    if s["ring"]:
        prof = [(0.0, -0.030), (0.0, s["proud"] + 0.003), (s["ring"] * 0.84, s["proud"] + 0.003), (s["ring"], -0.008)]
        rows = []
        for rho, h in prof:
            rows.append([vec(float(B.halfwidth(y + dy * rho, z + dz * rho)) + h, y + dy * rho, z + dz * rho) for z, y, dz, dy in path])
        for i in range(3):
            for j in range(len(path) - 1):
                _, _, dz, dy = path[j]
                f = [(0, -dy, -dz), (1, 0, 0), (0.7, dy, dz)][i]
                b.face([rows[i][j], rows[i][j + 1], rows[i + 1][j + 1], rows[i + 1][j]], "matte", f)
    xo, xi = float(B.width(wr + R, az)) - 0.012, B.half * 0.645
    R2 = R + 0.004
    arc = [(B.y0, az - R2)] + [(wr + R2 * math.sin(a), az - R2 * math.cos(a)) for a in np.linspace(0, PI, 9)] + [(B.y0, az + R2)]
    for (y0, z0), (y1, z1) in zip(arc, arc[1:]):
        b.face([(xo, y0, z0), (xo, y1, z1), (xi, y1, z1), (xi, y0, z0)], "matte", (0, wr - (y0 + y1) / 2 - 0.02, az - (z0 + z1) / 2))
    b.face([(xi, y, z) for y, z in arc], "matte", (1, 0, 0))
    # Caliper clasping the disc; it stays put while the wheel turns.
    xw = wheel_x(B, rear)
    side = -1 if rear else 1
    a = math.radians(38)
    r = wr * 0.475
    b.box((xw + s["ww"] * 0.11, wr + r * math.sin(a), az + side * r * math.cos(a)), (0.085, 0.066, 0.150), "alloy", 0.014,
          rot("X", 90 + side * 38))
    b.box((xw - 0.07, wr, az), (0.10, 0.11, 0.11), "cast")
    b.tube([(xw - 0.09, wr + 0.05, az), (xi + 0.05, wr + R * 0.90, az + 0.02)], 0.028, "cast", 5, caps=False)


def wheel_x(B, rear):
    az = B.rz if rear else B.fz
    return float(B.width(B.wr + B.R, az)) + B.s["proud"] * bool(B.s["ring"]) - 0.016 - B.s["ww"] / 2


def roof_gear(b, B):
    """Roof rails, crossbars and the shark-fin antenna."""
    s = B.s
    kh, kr = B.kh, B.kr
    if s["slug"] != "toyota_prius":
        tall = 0.036 if s["slug"] == "subaru_outback" else 0.030
        ks = np.linspace(kh + 0.25, kr - 0.12, 9)
        pts = {}
        for M in (ID, MX):
            b.M = M
            P, Nn = [], []
            for i, k in enumerate(ks):
                p, n = B.on_top(0.895, k)
                P.append(p + vec(0, tall * (0 if i in (0, 8) else 1), 0))
                Nn.append(vec(0.18, 1, 0))
            pts = P
            b.strip(P, Nn, 0.040, 0.014, "matte", sink=0.012)
            for i in (1, 4, 7):
                q = P[i]
                b.box((q[0], q[1] - tall / 2, q[2]), (0.030, tall + 0.01, 0.13 if i != 4 else 0.08), "matte", skip="+y-y")
        b.M = ID
        if s["slug"] == "subaru_outback":
            for i in (2, 6):
                q = pts[i]
                b.box((0, q[1] + 0.008, q[2]), (2 * q[0] - 0.02, 0.018, 0.058), "matte", skip="-x+x")
    p, _ = B.on_top(0.0, kr - 0.55)
    y, z = p[1] - 0.006, p[2]
    prof = [(-0.085, 0.0), (-0.030, 0.030), (0.035, 0.066), (0.070, 0.064), (0.078, 0.0)]
    for side in (-1, 1):
        for (z0, h0), (z1, h1) in zip(prof, prof[1:]):
            b.face([(side * 0.024, y, z + z0), (side * 0.024, y, z + z1), (side * 0.004, y + h1, z + z1), (side * 0.004, y + h0, z + z0)],
                   "paint", (side, 0.35, 0))
    for (z0, h0), (z1, h1) in zip(prof, prof[1:]):
        b.face([(-0.004, y + h0, z + z0), (0.004, y + h0, z + z0), (0.004, y + h1, z + z1), (-0.004, y + h1, z + z1)],
               "paint", (0, 1, -0.4 if z1 < 0.05 else 0.6))


def wipers(b, B):
    """Two front arms and blades lying on the glass."""
    for u0, u1, pu in ((-0.80, -0.06, -0.48), (-0.02, 0.68, 0.16)):
        blade = [B.on_top(u, 0.30 + 0.16 * t, 0.014)[0] for t, u in zip((0, .5, 1), (u0, (u0 + u1) / 2, u1))]
        b.tube(blade, 0.0075, "hose", 4)
        piv = B.on_top(pu + 0.20, 0.0, 0.020)[0] + vec(0, 0.0, -0.030)
        b.tube([piv, (piv + blade[1]) / 2 + vec(0, 0.016, 0), blade[1] + vec(0, 0.010, 0)], 0.0085, "trim", 4)


def bumper_front(B):
    s, b, C = B.s, Mesh("Bumper_Front"), B.C
    o, w = C - 1, 2 * (C - 1)
    lc0 = s["lamp"][0]
    cells = {(r, c) for r in range(6) for c in range(13)} | {(r, c) for r in range(6, 10) for c in range(lc0)}
    prius = s["slug"] == "toyota_prius"
    grille = set() if prius else {(r, c) for r in range(s["grille"][1], s["grille"][2]) for c in range(s["grille"][0])}
    intake = {(r, c) for r in ((3, 4) if prius else (3,)) for c in range(6 if prius else 5)}
    fog = {(3, c) for c in range(7, 11)} if not prius else {(3, c) for c in range(8, 11)}

    def full(cs):
        return both({(r, o + c) for r, c in cs}, w)

    def key(r, c):
        return s["clad_key"] if r < 3 else "paint"

    pocket = rim_of(full(grille | intake | fog))
    b.panel(B.PF, B.NF, full(cells - grille - intake - fog), key, depth=0.020, lip=lambda *e: e not in pocket, keep=lambda *e: e in pocket)
    b.recess(B.PF, B.NF, full(intake), 0.045, "mesh", "trim", fit=(1.0, 0.16 if not prius else 0.26))
    b.recess(B.PF, B.NF, full(fog), 0.024, "trim", "trim")
    if grille:
        b.recess(B.PF, B.NF, full(grille), 0.034, "mesh", "black", fit=(1.0, 0.42))
        # Hexagonal surround
        g, r0, r1 = s["grille"]
        loop = [B.PF[r0, o + c] for c in range(-g, g + 1)] + [B.PF[r, o + g] for r in range(r0 + 1, r1)]
        loop += [B.PF[r1, o + c] for c in range(g, -g - 1, -1)] + [B.PF[r, o - g] for r in range(r1 - 1, r0, -1)]
        b.tube(np.array(loop) + (0, 0, 0.002), 0.011, "chrome" if s["slug"] == "subaru_outback" else "black", 4, closed=True)
    for M in (ID, MX):
        b.M = M
        if not prius:
            xf = 0.905
            y = (B.wrap_rows(True, xf)[3] + B.wrap_rows(True, xf)[4]) / 2
            p, n = front_line(B, [(xf, y)], -0.022)
            old = b.at(align(p[0], unit(n[0] + (0, 0, -1.0))))
            b.lathe([(0, 0.032), (0.014, 0.028), (0.019, 0)], 8, ["chrome", "lens"])
            b.M = old
    b.M = ID
    yc = B.wrap_rows(True, 0.0)
    if s["slug"] == "subaru_outback":                                       # chrome wing with the Pleiades oval
        ym = (yc[6] + yc[8]) / 2 + 0.006
        xs = np.array([-.47, -.36, -.24, -.12, 0, .12, .24, .36, .47])
        P, n = front_line(B, [(x, ym + 0.022 * (abs(x) / .47) ** 2) for x in xs], -0.004)
        b.strip(P, n, 0.034, 0.014, "chrome", sink=0.024, taper=0.45)
        emblem(b, *[q[0] for q in front_line(B, [(0, ym)], 0.012)], 0.070, 0.042)
    elif prius:
        emblem(b, *[q[0] for q in front_line(B, [(0, (yc[7] + yc[8]) / 2)], 0.002)], 0.056, 0.038)
    else:
        for r in (6, 7):
            P, n = front_line(B, [(x, B.wrap_rows(True, abs(x))[r] - 0.02) for x in (-.50, -.3, -.12, .12, .3, .50)], -0.016)
            b.strip(P, n, 0.012, 0.008, "black", sink=0.018)
        p, n = front_line(B, [(0, (yc[6] + yc[7]) / 2)], 0.004)
        b.box(p[0], (0.125, 0.100, 0.020), "chrome", 0.006)
        b.decal(p[0] + vec(0, 0, -0.0108), (0, 0, -1), (-1, 0, 0), 0.112, 0.088, "badge")
    yp = (yc[4] + yc[5]) / 2 if not prius else yc[5] + 0.010
    p, n = front_line(B, [(0, yp)], 0.006)
    plate(b, p[0], n[0], (-1, 0, 0))
    # Bar and foam behind the skin, seen once the cover is torn off
    b.box((0, yc[5], B.zn + 0.20), (B.half * 1.36, 0.11, 0.05), "cast")
    return b


def emblem(b, p, n, rx, ry):
    """Oval enamel badge: chrome-rimmed disc with the maker's artwork."""
    f = align(p, n)
    a = np.linspace(0, 2 * PI, 15)[:-1]
    ring = [f[:3, :3] @ vec(0, ry * math.sin(t), rx * math.cos(t)) for t in a]
    top = [np.asarray(p) + q + np.asarray(n) * 0.006 for q in ring]
    uv = tile_uv("badge", [(0.5 + 0.47 * math.cos(t) * (1 if n[2] > 0 else 1), 0.5 + 0.47 * math.sin(t)) for t in a])
    b.face(top, "badge", n, uv=uv)
    for i in range(14):
        j = (i + 1) % 14
        b.face([top[i], top[j], np.asarray(p) + ring[j] * 1.08 - np.asarray(n) * 0.006, np.asarray(p) + ring[i] * 1.08 - np.asarray(n) * 0.006],
               "chrome", ring[i] + ring[j] + np.asarray(n) * 0.01)


def plate(b, p, n, right):
    """Stamped Oregon plate (12 x 6 in) in a slim black frame."""
    n = unit(vec(0, n[1] * 0.4, n[2]))
    m = np.eye(4)
    up = np.cross(n, unit(right))
    m[:3, 0], m[:3, 1], m[:3, 2], m[:3, 3] = right, up, n, p
    old = b.at(m)
    b.box((0, 0, 0), (0.325, 0.172, 0.014), "trim", skip="-z")
    b.M = old
    b.decal(np.asarray(p) + n * 0.0085, n, right, 0.305, 0.1525, "plate")


def bumper_rear(B):
    s, b, C = B.s, Mesh("Bumper_Rear"), B.C
    w = 2 * (C - 1)
    cells = {(r, C - 2 - c) for r in range(5) for c in range(13)}
    prius = s["slug"] == "toyota_prius"
    duct = {(3, C - 2 - c) for c in range(8, 11)}
    pocket = rim_of(both(duct, w))
    b.panel(B.PR, B.NR, both(cells - duct, w), lambda r, c: s["clad_key"] if r < 3 else "paint", depth=0.020,
            lip=lambda *e: e not in pocket, keep=lambda *e: e in pocket)
    b.recess(B.PR, B.NR, both(duct, w), 0.014, "trim", "trim")
    for M in (ID, MX):
        b.M = M
        P, n = rear_line(B, [(x, s["clad"] + 0.042) for x in (0.66, 0.72, 0.78)])
        b.strip(P, n, 0.026, 0.004, "red")
        P, n = rear_line(B, [(x, B.wrap_rows(False, x)[0] + 0.020) for x in (0.12, 0.34)], 0.0)
        for q in P:
            b.box(q + vec(0, 0, -0.02), (0.014, 0.07, 0.07), "trim")
    b.M = ID
    if s["slug"] != "toyota_prius":
        for x in (-0.56, 0.56) if s["slug"] == "subaru_outback" else (-0.56,):
            p = B.fascia(False, abs(x), B.wrap_rows(False, abs(x))[0] + 0.03)
            old = b.at(tr(math.copysign(p[0], x), p[1] - 0.035, p[2] - 0.085) @ rot("Y", -90))
            b.lathe([(0, 0.040), (0.095, 0.042), (0.096, 0.035), (0.03, 0.034), (0.03, 0)], 8, ["chrome", "chrome", "black", "black"])
            b.M = old
    if prius:
        y = B.wrap_rows(False, 0.0)
        p, n = rear_line(B, [(0, (y[4] + y[5]) / 2 - 0.075)], 0.006)
    b.box((0, 0.52, B.zt - 0.20), (B.half * 1.36, 0.11, 0.05), "cast")
    return b


def hood_panel(B):
    """Sculpted bonnet on its cowl hinge, with power creases, inner frame and hinges."""
    b = Mesh("Hood")
    z0, z1 = B.hood_ze[0], B.zA - 0.067
    hu = np.array([0, .22, .45, .55, .62, .74, .871])
    U = np.concatenate([-hu[:0:-1], hu])
    ze = z0 + (z1 - z0) * np.array([0, .05, .14, .27, .42, .57, .72, .87, 1.0])
    H = B.bonnet_at(U, ze)
    cells = {(i, j) for i in range(len(ze) - 1) for j in range(len(U) - 1)}
    b.panel(H, grid_normals(H), cells, "paint", depth=0.020)
    I = B.bonnet_at(np.array([-.84, -.45, 0, .45, .84]), ze[[0, 2, 4, 6, 8]])
    I[0, :, 2] += 0.012
    b.skin(I, grid_normals(I), {(i, j) for i in range(4) for j in range(4)}, "trim", off=-0.019, flip=True)
    for side in (-1, 1):
        p = H[-1, 1 if side < 0 else -2]
        b.box((p[0], p[1] - 0.030, p[2] - 0.05), (0.035, 0.022, 0.10), "cast")
    return b, vec(0, H[-1, len(hu) - 1][1], float(H[-1, 1][2]))


def trunk_tailgate(B):
    """Liftgate: backlight, lower skin, hatch-side lamps, spoiler, wiper, plate, latch trim."""
    s, b, C = B.s, Mesh("Trunk_Tailgate"), B.C
    w = 2 * (C - 1)
    K, kr = len(B.S), B.kr
    nu = len(B.U) - 1
    glass = {(k, j) for k in range(kr, K - 2) for j in range(2, nu - 2)}
    b.panel(B.S, B.SN, {(k, j) for k in range(kr, K - 1) for j in range(1, nu - 1)} - glass, "paint",
            keep=lambda r0, c0, r1, c1: r0 == r1 == K - 1 or (r0 == r1 == kr))
    u, v = np.meshgrid((B.U + 0.84) / 1.68, (K - 2 - np.arange(K)) / (K - 2 - kr))
    b.skin(B.S, B.SN, glass, "lens", mat="Windshield_Glass", off=-0.003,
           uvg=glass_uv("rear", np.stack([u.ravel(), v.ravel()], -1)).reshape(K, nu + 1, 2))
    gate = s["gate"][0]
    prius = s["slug"] == "toyota_prius"
    tc0, _, tr0, tr1 = s["tlamp"]
    lamp = {(r, C - 2 - c) for r in range(tr0, tr1) for c in range(0 if prius else tc0, gate)}
    lower = {(r, C - 2 - c) for r in range(5, 10) for c in range(gate)}
    b.panel(B.PR, B.NR, both(lower - lamp, w), "paint", depth=0.020, keep=lambda r0, c0, r1, c1: r0 == r1 == 10)
    if lamp:
        b.skin(B.PR, B.NR, both(lamp, w), "red", off=-0.010)
        b.skin(B.PR, B.NR, both(lamp, w), "lens", mat="Taillight_Glass", uvg=flat_uv(B.PR.shape, "tail"), off=-0.001)
    for M in (ID, MX):
        b.M = M
        for path, h in tail_paths(B, outer=False):
            P, n = rear_line(B, path)
            b.strip(P, n, h, 0.0035, "red", mat="Car_LED")
    b.M = ID
    y = B.wrap_rows(False, 0.0)
    if prius:
        e = XF[gate] - 0.010
        xs = np.linspace(-e, e, 11)
        P, n = rear_line(B, [(x, (B.wrap_rows(False, abs(x))[7] + B.wrap_rows(False, abs(x))[8]) / 2) for x in xs])
        b.strip(P, n, 0.022, 0.0035, "red", mat="Car_LED")
    # Roof spoiler: a wing section swept across the trailing edge of the roof
    reach = {"toyota_prius": 0.035}.get(s["slug"], 0.110)
    xs = np.linspace(-0.90, 0.90, 9)
    rows = [[], [], [], []]
    for x in xs:
        p, _ = B.on_top(x, kr + 0.001)
        tip = reach * (1 - 0.35 * abs(x) ** 3)
        rows[0].append(p + vec(0, 0.003, -0.03))
        rows[1].append(p + vec(0, 0.006 - tip * 0.10, tip))
        rows[2].append(p + vec(0, -0.014 - tip * 0.10, tip - 0.004))
        rows[3].append(p + vec(0, -0.022, 0.030))
    for i, f in enumerate(((0, 1, 0), (0, 0, 1), (0, -1, 0))):
        for j in range(8):
            b.face([rows[i][j], rows[i][j + 1], rows[i + 1][j + 1], rows[i + 1][j]], "paint" if i < 2 else "trim", f)
    for j, sg in ((0, -1), (8, 1)):
        b.face([r[j] for r in rows], "paint", (sg, 0, 0))
    a = (rows[2][3] + rows[2][5]) / 2 + vec(0, 0.010, 0.004)
    b.box(a, (0.30, 0.012, 0.010), "red", mat="Car_LED")
    if not prius:                                                            # rear wiper
        q = [B.on_top(u, K - 2.15 - 0.35 * t, 0.014)[0] for t, u in zip((0, .5, 1), (0.02, -0.22, -0.46))]
        b.tube(q, 0.008, "hose", 4)
        b.box(B.on_top(0.02, K - 1.95, 0.012)[0], (0.05, 0.04, 0.03), "trim", 0.008)
    # Plate, garnish with release handle, badge
    yp = y[6] + 0.005 if not prius else (y[5] + y[6]) / 2 - 0.005
    p, n = rear_line(B, [(0, yp)], 0.006)
    plate(b, p[0], n[0], (1, 0, 0))
    P, n = rear_line(B, [(x, yp + 0.108) for x in (-.32, -.16, 0, .16, .32)])
    b.strip(P, n, 0.026, 0.014, "chrome" if s["slug"] != "toyota_prius" else "black", taper=0.3)
    ye = (y[8] + y[9]) / 2 + 0.006 if not prius else (y[8] + y[9]) / 2 + 0.006
    pe, n = rear_line(B, [(0, ye)], 0.003)
    emblem(b, pe[0], n[0], 0.052 if not prius else 0.030, 0.034 if not prius else 0.016)
    # Inner trim and struts
    ins = [(x, yy) for yy in (y[5] + 0.02, y[10] - 0.03) for x in (-0.66, 0.66)]
    q = [B.fascia(False, x, yy) - vec(0, 0, 0.085) for x, yy in ins]
    b.face([q[0], q[1], q[3], q[2]], "trim", (0, 0, -1))
    for side in (-1, 1):
        t0, t1 = B.on_top(side * 0.90, kr + 0.3, -0.03)[0], B.on_top(side * 0.90, K - 1.4, -0.04)[0]
        b.tube([t0, t1], 0.010, "hose", 4, caps=False)
    return b, B.S[kr, nu // 2].copy()


def door(B, name, side, rear):
    """Door skin with flanges, window glass, belt moulding, handle, inner card; front doors carry the mirror."""
    s, b = B.s, Mesh(name)
    b.M = MX if side < 0 else ID
    c0 = B.col[("d", 4 if rear else 0)]
    cells = {(r, c) for r in range(1, 10) for c in range(c0, c0 + (3 if rear else 4))}
    b.panel(B.P, B.Nn, cells, lambda r, c: s["clad_key"] if r < 3 else "paint", depth=0.022, keep=lambda r0, c0, r1, c1: r0 == r1 == 10)
    mine = ("rg",) if rear else ("sail", "fg")
    js = [j for j, k in enumerate(B.kind) if k in mine]
    b.skin(B.G, B.GN, {(r, j) for r in (0, 1) for j in js}, lambda r, j: s["molding"] if r == 0 else "trim")
    b.skin(B.G, B.GN, {(2, j) for j in js if B.kind[j] == "sail"}, "trim")
    b.skin(B.G, B.GN, {(2, j) for j in js if B.kind[j] != "sail"}, "lens", mat="Car_Glass", uvg=side_uv(B), off=-0.003)
    z0, z1 = B.zn + s["doors"][1 if rear else 0], B.zn + s["doors"][2 if rear else 1]
    ln = z1 - z0
    zh = z0 + ln * (0.80 if not rear else 0.74)
    y_char = float(B.char(zh))
    yh = y_char + 0.052
    if rear and s["slug"] == "toyota_prius":                                # flush handle hidden beside the glass
        j = max(js)
        p = B.G[2, j + 1] * 0.42 + B.G[3, j + 1] * 0.58 + vec(0.004, 0, 0.035)
        b.box(p, (0.010, 0.095, 0.034), "black", 0.004, rot("Z", 18))
    else:
        p, n = B.on_side(yh, zh, 0.024)
        b.box(p, (0.020, 0.030, 0.200), "paint", 0.008, rot("Z", 8))
        for dz in (-0.080, 0.080):
            q, _ = B.on_side(yh, zh + dz, 0.008)
            b.box(q, (0.026, 0.022, 0.026), "paint", skip="+x-x")
        cup = [B.on_side(yh + dy, zh + dz, 0.0015)[0] for dy, dz in ((-.026, -.070), (-.026, .050), (.024, .050), (.024, -.070))]
        b.face(cup, "trim", (1, 0, 0))
    if not rear:
        mirror(b, B)
    # Inner card: armrest, switch pod, speaker, pull
    xi = float(B.width(0.62, (z0 + z1) / 2)) - 0.085
    yb, yt = B.y0 + 0.075, float(B.top((z0 + z1) / 2)) + 0.012
    xt = float(B.cabin_x(yt, (z0 + z1) / 2)) - 0.045
    za, zb = z0 - (0.0 if rear else 0.03), z1 + 0.002
    mid = (yb * 0.45 + yt * 0.55)
    for (x0, y0_), (x1, y1_), k in (((xi, yb), (xi, mid), "trim"), ((xi, mid), (xt, yt), "cloth")):
        b.face([(x0, y0_, za), (x0, y0_, zb), (x1, y1_, zb), (x1, y1_, za)], k, (-1, 0.1, 0))
    b.face([(xt, yt, za), (xt, yt, zb), (xt + 0.05, yt, zb), (xt + 0.05, yt, za)], "trim", (0, 1, 0))
    b.box((xi - 0.030, mid, (za + zb) / 2 + 0.06), (0.075, 0.050, ln * 0.52), "trim", skip="+x")
    b.box((xi - 0.030, mid + 0.027, (za + zb) / 2 - 0.02), (0.045, 0.006, 0.12), "chrome", skip="-y")
    old = b.at(tr(xi + 0.004, yb + 0.13, za + 0.19) @ rot("Y", 180))
    b.lathe([(0.007, 0.072), (0.003, 0)], 10, "hose")
    b.M = old
    return b


def mirror(b, B):
    """Sculpted door mirror: domed painted cap, black base, real reflective glass."""
    s = B.s
    z = B.zn + s["gh"][1][0] + 0.04
    yb = float(B.top(z))
    prius = s["slug"] == "toyota_prius"
    hw, hh = (0.100, 0.060) if prius else (0.108, 0.074)
    cx, cy = float(B.halfwidth(yb, z)) + hw + 0.030, yb + (0.075 if prius else 0.092)
    a = np.linspace(0, 2 * PI, 11)[:-1]
    sup = np.stack([np.sign(np.cos(a)) * np.abs(np.cos(a)) ** 0.70, np.sign(np.sin(a)) * np.abs(np.sin(a)) ** 0.70], -1)
    rings = []
    for k, dz in ((0.52, -0.066), (0.86, -0.040), (1.0, 0.010), (0.97, 0.046)):
        rings.append(np.stack([cx + sup[:, 0] * hw * k, cy + sup[:, 1] * hh * k - 0.10 * dz, z + dz + 0.14 * sup[:, 0] * hw], -1))
    c = vec(cx, cy, z)
    b.face(rings[0], "paint", nrm=unit((rings[0] - c) / (hw ** 2, hh ** 2, 0.085 ** 2)))
    for A, Z in zip(rings, rings[1:]):
        for i in range(10):
            j = (i + 1) % 10
            q = np.array([A[i], A[j], Z[j], Z[i]])
            b.face(q, "paint" if sup[i, 1] + sup[j, 1] > -0.9 else "trim", nrm=unit((q - c - (0.14 * (q[:, :1] - cx) * (0, 0, 1))) / (hw ** 2, hh ** 2, 0.085 ** 2)))
    inner = c + (rings[3] - c) * (0.88, 0.86, 1.0)
    for i in range(10):
        j = (i + 1) % 10
        b.face([rings[3][i], rings[3][j], inner[j], inner[i]], "trim", (0, 0, 1))
    b.face(inner - (0, 0, 0.004), "chrome", (0, 0, 1))
    b.box((cx - hw - 0.005, cy - hh * 0.80, z + 0.004), (0.105, 0.026, 0.070), "trim", xf=rot("Z", 14), skip="+x-x")


def windshield(B):
    b = Mesh("Windshield")
    nu = len(B.U) - 1
    kh = B.kh
    K = len(B.S)
    u, v = np.meshgrid((B.U + 0.93) / 1.86, np.clip(np.arange(K) / kh, 0, 1))
    uvg = glass_uv("shield", np.stack([u.ravel(), v.ravel()], -1)).reshape(K, nu + 1, 2)
    b.skin(B.S, B.SN, {(k, j) for k in range(kh) for j in range(1, nu - 1)}, "lens", mat="Windshield_Glass", uvg=uvg, off=-0.003)
    return b, B.S[0, nu // 2].copy()


def wheel(B, name, side, rear):
    """Tyre with real tread and sidewall, dished alloy with sculpted spokes, ventilated disc. Origin at the axle centre."""
    s, b = B.s, Mesh(name)
    b.M = MX if side < 0 else ID
    wr, hw = s["wr"], s["ww"] / 2
    S = 28                                        # multiple of 4: a vertex sits exactly at the contact patch
    rim = wr * 0.735

    def rubber(i, j):
        v0, v1 = ((0, 1), (0, 1), (0.94, 1), (1, .45), (.45, 0))[i]
        u0, u1 = (j % 7) / 7, (j % 7 + 1) / 7
        return tile_uv("tread" if i in (1, 2) else "sidewall", [(u0, v0), (u1, v0), (u1, v1), (u0, v1)])

    b.lathe([(-hw * .96, rim), (-hw * .76, wr), (hw * .70, wr), (hw * .90, wr * .972), (hw, wr * .865), (hw * .84, rim)],
            S, ["sidewall", "tread", "tread", "sidewall", "sidewall"], rubber)
    b.lathe([(hw * .84, rim), (hw * .80, rim * .935), (-hw * .55, rim * .88)], S, ["alloy", "trim"])
    # Ventilated disc: drilled face, finned edge, hat
    rr, xr = wr * 0.545, hw * 0.24
    ang = 2 * PI * np.arange(19) / 18
    f = lambda i, j: tile_uv("rotor", [(0.5 + 0.49 * q * math.cos(t), 0.5 + 0.49 * q * math.sin(t))
                                       for q, t in ((1, ang[j]), (1, ang[j + 1]), (.42, ang[j + 1]), (.42, ang[j]))])
    b.lathe([(xr, rr), (xr, rr * .42)], 18, "rotor", f)
    b.lathe([(xr - 0.026, rr), (xr, rr)], 18, "radiator")
    b.lathe([(xr, rr * .44), (xr + .030, rr * .40)], 8, "cast")
    # Spokes
    kind, n = s["spoke"]
    x_hub, x_rim = hw * 0.66, hw * 0.82

    def arm(a0, a1, w0, w1, key):
        secs = []
        for t in (0.0, 0.5, 1.0):
            r = wr * 0.13 + (rim * 0.965 - wr * 0.13) * t
            a = a0 + (a1 - a0) * t
            x = x_hub + (x_rim - x_hub) * t ** 1.6
            w = w0 + (w1 - w0) * t
            c, sn = math.cos(a), math.sin(a)
            rad, tan = vec(0, sn, c), vec(0, c, -sn)
            secs.append([rad * r - tan * w * .78 + (x - .030, 0, 0), rad * r - tan * w * .5 + (x, 0, 0),
                         rad * r + tan * w * .5 + (x, 0, 0), rad * r + tan * w * .78 + (x - .030, 0, 0)])
        for A, Z in zip(secs, secs[1:]):
            tan = unit(A[2] - A[1])
            for i, fc in enumerate((-tan + (0.5, 0, 0), (1, 0, 0), tan + (0.5, 0, 0))):
                b.face([A[i], A[i + 1], Z[i + 1], Z[i]], key if i == 1 else "trim", fc)

    step = 2 * PI / n
    for k in range(n):
        a = k * step + PI / 2
        if kind == "split":
            arm(a - 0.055, a - 0.235, 0.036, 0.030, "alloy")
            arm(a + 0.055, a + 0.235, 0.036, 0.030, "alloy")
        else:
            arm(a - 0.05, a + 0.09, 0.034, 0.046, "alloy")
    b.lathe([(x_hub - .030, wr * .215), (x_hub + .002, wr * .190), (x_hub + .004, wr * .085), (x_hub + .014, 0)], 10,
            ["trim", "alloy", "black"])
    for k in range(5):
        a = 2 * PI * k / 5 + PI / 2
        old = b.at(tr(x_hub + .002, wr * .135 * math.sin(a), wr * .135 * math.cos(a)))
        b.lathe([(0, .0110), (.016, 0)], 5, "chrome")
        b.M = old
    return b


# =============================================================================
# CABIN, ENGINE BAY, AIRBAGS
# =============================================================================

def seat_shell(b, x, y, z, half, bolster, lean, n_across=7, height=0.60):
    """One upholstered surface from knee roll to shoulder with raised bolsters, closed at the back."""
    path = [(-.290, -.070), (-.250, .022), (-.080, .004), (.110, -.008), (.190, .030), (.215, .170), (.250, height * .62), (.300, height * .93), (.325, height)]
    path = np.array([(dz + max(dy, 0) * lean, dy) for dz, dy in path])
    t = np.linspace(-1, 1, n_across)
    d = unit(np.gradient(path, axis=0))
    nr = np.stack([-d[:, 1], d[:, 0]], -1)                      # towards the occupant
    lift = bolster * np.exp(-((np.abs(t) - 0.80) / 0.20) ** 2) - 0.020 * (np.abs(t) > 0.99)
    P = np.zeros((len(path), n_across, 3))
    for i, (dz, dy) in enumerate(path):
        f = 1.0 if 0 < i < len(path) - 1 else 0.55
        narrow = 1 - 0.14 * max(0, (dy - height * .5) / (height * .5)) ** 2
        P[i] = np.stack([x + t * half * narrow, y + dy + nr[i, 1] * lift * f, z + dz + nr[i, 0] * lift * f], -1)
    Nn = grid_normals(P)
    if (Nn[2, n_across // 2] @ vec(0, 1, 0)) < 0:
        Nn = -Nn
    R, Cn = P.shape[:2]
    u, v = np.meshgrid(np.linspace(0, 1, Cn), np.linspace(0, 1, R))
    uvg = tile_uv("cloth", np.stack([u.ravel(), v.ravel()], -1)).reshape(R, Cn, 2)
    b.skin(P, Nn, {(i, j) for i in range(R - 1) for j in range(Cn - 1)}, "cloth", uvg=uvg)
    Q = P[:, [0, -1]].copy()
    Q[:, :, 1] += nr[:, None, 1] * -0.10
    Q[:, :, 2] += nr[:, None, 0] * -0.10
    for j, c, sg in ((0, 0, -1), (1, -1, 1)):
        for i in range(R - 1):
            b.face([P[i, c], P[i + 1, c], Q[i + 1, j], Q[i, j]], "trim", (sg, 0, 0))
    for i in (3, 5, 7):
        k = min(i + 2, R - 1)
        b.face([Q[i, 0], Q[i, 1], Q[k, 1], Q[k, 0]], "trim", (0, -nr[i, 1], -nr[i, 0]))
    b.face([P[-1, 0], P[-1, -1], Q[-1, 1], Q[-1, 0]], "trim", (0, 1, 0))
    return vec(x, y + path[-1, 1], z + path[-1, 0] + 0.045)


def headrest(b, p, w=0.25):
    b.box(p + (0, 0.02, 0), (0.12, 0.07, 0.012), "trim", skip="+y-y-x+x")
    b.box(p + (0, 0.108, 0.004), (w, 0.155, 0.095), "cloth", 0.034, rot("X", 8))


def cabin_frame(B):
    """Shared cabin anchor points: dash, wheel hub, seats."""
    s = B.s
    zA, zw = B.zA, B.zn + s["wheel_d"]
    bt = float(B.top(zA))
    return {"zA": zA, "zw": zw, "bt": bt, "xd": -B.half * 0.415, "hub": vec(-B.half * 0.415, bt - 0.045, zw), "tilt": 24,
            "floor": B.y0 + 0.045, "ci": float(B.cabin_x(bt + 0.05, zw)) - 0.055}


def interior_cabin(B):
    """Dash, wheel, screens, console, contoured seats front and rear, belts, carpets, cargo deck, rearview mirror."""
    s, b = B.s, Mesh("Interior_Cabin")
    q = cabin_frame(B)
    zA, zw, bt, xd, fl, ci = (q[k] for k in ("zA", "zw", "bt", "xd", "floor", "ci"))
    zg = B.zt - 0.24
    b.face([(-ci, fl, zA), (ci, fl, zA), (ci, fl, B.rz - 0.42), (-ci, fl, B.rz - 0.42)], "carpet", (0, 1, 0))
    zf, xk = zA - 0.055, float(B.width(0.62, B.zn + s["doors"][0])) - 0.086       # toe board and kick panels
    b.face([(-xk, fl, zf), (xk, fl, zf), (xk, bt - .06, zf), (-xk, bt - .06, zf)], "carpet", (0, 0, 1))
    for sg in (-1, 1):
        b.face([(sg * xk, fl, zf), (sg * xk, fl, B.zn + s["doors"][0]), (sg * xk, bt - .02, B.zn + s["doors"][0]), (sg * xk, bt - .06, zf)], "carpet", (-sg, 0, 0))
    yd = s["seat_y"] + (0.02 if s["slug"] != "toyota_prius" else 0.20)
    zr = B.zn + s["rear_d"]
    xg = B.half * 0.80
    b.face([(-xg, yd, zr + 0.28), (xg, yd, zr + 0.28), (xg * 0.94, yd, zg), (-xg * 0.94, yd, zg)], "carpet", (0, 1, 0))
    # Dash: lofted section, scooped in front of the passenger
    prof = [(zA + 0.09, bt - 0.030), (zA + 0.26, bt + 0.018), (zw - 0.28, bt + 0.040), (zw - 0.185, bt + 0.018), (zw - 0.165, bt - 0.060),
            (zw - 0.205, bt - 0.150), (zw - 0.235, bt - 0.290), (zw - 0.300, bt - 0.400)]
    xs = np.array([-1, -.72, -.40, -.16, .16, .40, .72, 1]) * ci
    P = np.array([[(x, y, z - 0.055 * (abs(x) / ci) ** 3 + (0.020 if 0.16 * ci < x < ci and 3 < i < 6 else 0)) for x in xs] for i, (z, y) in enumerate(prof)])
    Nn = grid_normals(P)
    Nn = Nn if Nn[2, 3, 1] > 0 else -Nn
    b.skin(P, Nn, {(i, j) for i in range(len(prof) - 1) for j in range(7)}, lambda i, j: "cloth" if i == 4 else "trim")
    P2, n2 = P[4, 1:-1] + (0, 0.010, 0.003), np.tile((0, 0.1, 1.0), (6, 1))
    b.strip(P2, n2, 0.012, 0.004, "chrome")
    # Binnacle, gauges, touchscreen, vents
    b.box((xd, bt + 0.045, zw - 0.205), (0.33, 0.115, 0.10), "trim", 0.022, skip="-z-y")
    b.decal((xd, bt + 0.045, zw - 0.1535), (0, 0.10, 1), (1, 0, 0), 0.27, 0.082, "gauge", mat="Car_LED")
    wide, tall = (0.300, 0.175) if s["slug"] != "subaru_outback" else (0.200, 0.270)
    yc = bt + 0.060 if s["slug"] != "subaru_outback" else bt - 0.045
    b.box((0.02, yc, zw - 0.168), (wide, tall, 0.022), "black", xf=rot("X", -8))
    b.decal((0.02, yc + 0.002, zw - 0.1555), (0, 0.14, 1), (1, 0, 0), wide - 0.022, tall - 0.022, "screen", mat="Car_LED")
    for x in (-ci * 0.86, ci * 0.86):
        b.box((x, bt - 0.018, zw - 0.205), (0.12, 0.055, 0.03), "black", skip="-z-y")
    # Steering wheel: thick rim, airbag boss, three spokes
    hub = q["hub"]
    old = b.at(tr(*hub) @ rot("X", -q["tilt"]))
    a = 2 * PI * np.arange(16) / 16
    b.tube(np.stack([0.182 * np.cos(a), 0.176 * np.sin(a), 0 * a], -1), 0.0160, "hose", 4, closed=True)
    b.box((0, -0.005, -0.016), (0.145, 0.105, 0.040), "trim", 0.016)
    for deg in (4, 176, 270):
        c = vec(math.cos(math.radians(deg)), math.sin(math.radians(deg)), 0)
        b.box(c * 0.118 + (0, 0, -0.012), (0.120, 0.030, 0.014), "chrome" if deg != 270 else "trim", 0.0, rot("Z", deg))
    b.tube([(0, 0, -0.03), (0, 0, -0.22)], 0.034, "trim", 5, caps=False)
    b.box((0, 0.02, -0.065), (0.30, 0.014, 0.012), "hose")
    b.M = old
    # Console, shifter, cup holders, armrest
    ys = s["seat_y"]
    zs = B.zn + s["seat_d"]
    b.box((0, (fl + ys) / 2 + 0.01, (zw + zs) / 2 - 0.02), (0.215, ys - fl + 0.02, zs - zw + 0.42), "trim")
    b.box((0, ys + 0.055, zs + 0.08), (0.190, 0.075, 0.30), "cloth", 0.022, skip="-y")
    b.face([(-.085, ys + .0215, zw - .06), (.085, ys + .0215, zw - .06), (.085, ys + .0215, zs - .10), (-.085, ys + .0215, zs - .10)], "black", (0, 1, 0))
    b.tube([(-0.02, ys + 0.02, zw + 0.04), (-0.02, ys + 0.085, zw + 0.03)], 0.016, "chrome", 4, caps=False)
    b.box((-0.02, ys + 0.105, zw + 0.028), (0.045, 0.050, 0.055), "black", 0.014)
    for dz in (0.14, 0.23):
        old = b.at(tr(0.035, ys + 0.023, zw + dz) @ rot("Z", 90))
        b.lathe([(0, 0.038), (0.004, 0.032), (0.001, 0)], 8, ["chrome", "hose"])
        b.M = old
    # Seats
    for x in (-B.half * 0.415, B.half * 0.415):
        top = seat_shell(b, x, ys, zs, 0.245, 0.050, 0.30, 7, 0.60)
        headrest(b, top)
        b.box((x, (fl + ys) / 2 - 0.05, zs - 0.03), (0.40, ys - fl - 0.10, 0.40), "trim", skip="-y")
    roof_room = 0.52 if s["slug"] == "toyota_prius" else 0.56
    top = seat_shell(b, 0, ys + 0.015, zr, B.half * 0.715, 0.022, 0.34, 9, roof_room)
    for x in (-B.half * 0.44, 0, B.half * 0.44):
        headrest(b, top + (x, -0.022, 0), 0.22)
    b.face([(-.6, fl, zr - .27), (.6, fl, zr - .27), (.6, ys - .10, zr - .28), (-.6, ys - .10, zr - .28)], "carpet", (0, 0, -1))
    # Belts on the B-pillars and the rearview mirror
    j = B.kind.index("bp")
    for sg in (-1, 1):
        p = (B.G[3, j] + B.G[3, j + 1]) / 2 + (-0.045, -0.04, 0)
        e = vec(B.half * 0.72, ys - 0.05, zs + 0.24)
        for A, Z in (((p * (sg, 1, 1)), (e * (sg, 1, 1))),):
            b.face([A - (0, 0, .024), A + (0, 0, .024), Z + (0, 0, .024), Z - (0, 0, .024)], "hose", (-sg, 0, 0))
    p = B.on_top(0.0, B.kh - 0.62, -0.055)[0]
    b.box(p + (0, -0.030, 0.030), (0.235, 0.066, 0.028), "trim", 0.012, rot("X", 8))
    b.decal(p + (0, -0.030, 0.0450), (0, -0.14, 1), (1, 0, 0), 0.212, 0.048, "chrome")
    b.tube([p + (0, 0.045, -0.01), p + (0, -0.02, 0.02)], 0.012, "trim", 4, caps=False)
    return b


def engine_bay(B):
    """Tub, engine with cover and runners, radiator pack, battery, strut towers, reservoirs, hoses."""
    b = Mesh("Engine_Bay")
    zA = B.zA - 0.07
    z0 = B.zn + 0.26
    w = B.half * 0.645
    fl = B.y0 + 0.06
    hy = float(B.top(B.fz)) - 0.085                     # clear of the bonnet frame
    zc = (z0 + zA) / 2
    hc = float(B.top(B.zn + 0.28)) - 0.075
    b.face([(-w, fl, zA), (w, fl, zA), (w, hy - .03, zA), (-w, hy - .03, zA)], "trim", (0, 0, -1))
    xo, yo = float(B.halfwidth(hy, zA)) - 0.012, float(B.top(zA))
    b.face([(-xo, hy - .03, zA), (xo, hy - .03, zA), (xo - .02, yo - .006, zA), (0, yo + .012, zA), (-xo + .02, yo - .006, zA)], "trim", (0, 0, -1))
    b.face([(-w, fl, z0), (w, fl, z0), (w, fl, zA), (-w, fl, zA)], "matte", (0, 1, 0))
    for sg in (-1, 1):
        b.face([(sg * w, fl, z0), (sg * w, fl, zA), (sg * w, hy, zA), (sg * w, hc, z0)], "trim", (-sg, 0, 0))
        old = b.at(tr(sg * (w - 0.09), hy - 0.085, B.fz + 0.06) @ rot("Z", 90))
        b.lathe([(-0.16, .095), (0.0, .085), (.022, .026), (.040, 0)], 8, ["cast", "trim", "chrome"])
        b.M = old
    # Slam panel and inner fenders: a deck from the tub out to the skin all the way round
    out = [B.fascia(True, x, hc - 0.02) + (0, 0, 0.03) for x in (0, .30, .58, .80, .93)]
    inn = [vec(min(x * B.half, w), hc - 0.02, z0) for x in (0, .30, .58, .80, .93)]
    for z in np.linspace(z0, zA, 5):
        y = hc + (hy - hc) * (z - z0) / (zA - z0) - 0.02
        out.append(vec(float(B.halfwidth(y, z)) - 0.02, y, z))
        inn.append(vec(w, y, z))
    for M in (ID, MX):
        b.M = M
        for i in range(len(out) - 1):
            b.face([out[i], out[i + 1], inn[i + 1], inn[i]], "trim", (0, 1, 0))
    b.M = ID
    et = hy - 0.055
    b.box((0.02, (fl + et) / 2, zc + 0.05), (0.56, et - fl - 0.10, 0.36), "cast", skip="-y")
    b.box((0.02, et - 0.022, zc + 0.05), (0.52, 0.060, 0.33), "trim", 0.022)
    b.box((0.02, et + 0.010, zc + 0.05), (0.20, 0.010, 0.05), "chrome")
    for k in range(4):
        b.box((-0.17 + 0.125 * k, et - 0.085, zc - 0.165), (0.048, 0.050, 0.10), "alloy", skip="+z-y")
    old = b.at(tr(0.30, (fl + et) / 2, zc + 0.02))
    b.lathe([(0, .080), (.030, .080), (.034, 0)], 10, ["hose", "cast"])
    b.M = old
    b.box((0, (fl + hc) / 2, z0 + 0.02), (w * 1.80, hc - fl - 0.04, 0.045), "radiator")
    b.box((0, hc - 0.005, z0 + 0.03), (w * 1.92, 0.030, 0.10), "trim", skip="-y")
    for x in (-0.20, 0.20):
        old = b.at(tr(x, (fl + hc) / 2, z0 + 0.046) @ rot("Y", -90))
        b.lathe([(0, .145), (.018, .140), (.010, 0)], 10, ["trim", "hose"])
        b.M = old
    b.box((-w + 0.14, et - 0.095, zc + 0.20), (0.18, 0.17, 0.22), "black", skip="-y")
    for dz, k in ((-0.07, "red"), (0.07, "hose")):
        b.box((-w + 0.14, et - 0.002, zc + 0.20 + dz), (0.04, 0.022, 0.035), k, skip="-y")
    b.box((w - 0.14, et - 0.090, zc - 0.17), (0.20, 0.15, 0.20), "trim", 0.022)
    b.tube([(w - 0.16, et - 0.06, zc - 0.07), (w - 0.20, et - 0.03, zc + 0.02), (0.24, et - 0.05, zc + 0.03)], 0.036, "hose", 5, caps=False)
    b.box((-w + 0.13, et - 0.070, zc - 0.17), (0.13, 0.13, 0.14), "white", skip="-y")
    old = b.at(tr(-w + 0.13, et - 0.004, zc - 0.17) @ rot("Z", 90))
    b.lathe([(0, .026), (.018, .024), (.018, 0)], 8, "amber")
    b.M = old
    b.tube([(-0.24, hc - 0.05, z0 + 0.05), (-0.27, et - 0.07, zc - 0.12), (-0.20, et - 0.09, zc - 0.02)], 0.021, "hose", 4, caps=False)
    b.tube([(0.26, fl + 0.07, z0 + 0.05), (0.30, fl + 0.09, zc - 0.10), (0.24, fl + 0.14, zc)], 0.021, "hose", 4, caps=False)
    return b


def pillow(b, c, r, nu, nv, seed):
    """Inflated, seam-puckered airbag cushion."""
    ph = np.random.default_rng(seed).uniform(0, 6, 3)
    P = []
    for j in range(nv + 1):
        v = PI * j / nv
        row = []
        for i in range(nu):
            u = 2 * PI * i / nu
            k = 1 + 0.045 * math.sin(3 * u + ph[0]) * math.sin(v) + 0.05 * abs(math.sin(5 * u + ph[1])) * math.sin(v) ** 2 - 0.04 * abs(math.cos(4 * v + ph[2]))
            sq = max(math.sin(v), 0) ** 0.7
            row.append(vec(r[0] * sq * math.cos(u) * k, r[1] * sq * math.sin(u) * k, r[2] * math.cos(v)) + c)
        P.append(row)
    for j in range(nv):
        for i in range(nu):
            k = (i + 1) % nu
            q = [P[j][i], P[j][k], P[j + 1][k], P[j + 1][i]]
            b.face(q[1:] if j == 0 else (q[:3] if j == nv - 1 else q), "nylon", np.mean(q, 0) - c)


def airbags(B):
    """Fully inflated SRS bags; the runtime hides them until a crash and scales them out of their pivots."""
    q = cabin_frame(B)
    hub = q["hub"] + vec(0, 0.02, 0.02)
    d = Mesh("Airbag_Driver")
    pillow(d, hub + vec(0, 0.035, 0.115), (0.27, 0.26, 0.120), 10, 6, 31)
    pv = vec(B.half * 0.415, q["bt"] - 0.02, q["zw"] - 0.20)
    p = Mesh("Airbag_Passenger")
    pillow(p, pv + vec(0, 0.09, 0.20), (0.33, 0.24, 0.19), 10, 6, 32)
    c = Mesh("Airbag_Curtain")
    js = [j for j, k in enumerate(B.kind) if k in ("fg", "bp", "rg", "cp")]
    top = B.G[3, js[0] + 1:js[-1] + 2]
    for M in (ID, MX):
        c.M = M
        secs = []
        for i, t in enumerate(top):
            puff = 0.050 if 0 < i < len(top) - 1 else 0.022
            o = t + vec(-0.085, 0.0, 0)
            secs.append([o + vec(puff * math.cos(a), -0.19 + 0.19 * math.sin(a), 0) for a in np.linspace(0, 2 * PI, 7)[:-1]])
        for A, Z in zip(secs, secs[1:]):
            mid = (np.mean(A, 0) + np.mean(Z, 0)) / 2
            for i in range(6):
                f = [A[i], A[(i + 1) % 6], Z[(i + 1) % 6], Z[i]]
                c.face(f, "nylon", np.mean(f, 0) - mid)
        c.face(secs[0], "nylon", (0, 0, -1))
        c.face(secs[-1], "nylon", (0, 0, 1))
    c.M = ID
    return (d, hub), (p, pv), (c, vec(0, top[:, 1].mean(), top[:, 2].mean()))


# =============================================================================
# BUILD
# =============================================================================

def build_parts(s):
    """All 19 meshes of one car as (Mesh, pivot). Pure NumPy: no Blender calls."""
    B = Body(s)
    hood, hp = hood_panel(B)
    gate, gp = trunk_tailgate(B)
    shield, sp = windshield(B)
    o = vec(0, 0, 0)
    parts = [(chassis_body(B), o), (interior_cabin(B), o), (engine_bay(B), o),
             (bumper_front(B), vec(0, 0.50, B.zn)), (bumper_rear(B), vec(0, 0.50, B.zt)), (hood, hp), (gate, gp), (shield, sp)]
    for name, side, rear in (("Door_FL", -1, False), ("Door_FR", 1, False), ("Door_RL", -1, True), ("Door_RR", 1, True)):
        z = B.zn + s["doors"][1 if rear else 0]
        y = float(B.top(z))
        parts.append((door(B, name, side, rear), vec(side * (float(B.width(y, z)) - 0.02), y, z)))
    for name, side, rear in (("Wheel_FL", -1, False), ("Wheel_FR", 1, False), ("Wheel_RL", -1, True), ("Wheel_RR", 1, True)):
        m = wheel(B, name, side, rear)
        pv = vec(side * wheel_x(B, rear), B.wr, B.rz if rear else B.fz)
        m.p = [q + pv for q in m.p]
        parts.append((m, pv))
    parts += airbags(B)
    return parts


def clear_scene():
    for coll in (bpy.data.objects, bpy.data.meshes, bpy.data.materials, bpy.data.lights, bpy.data.cameras):
        for item in list(coll):
            coll.remove(item)
    for img in list(bpy.data.images):
        if img.name not in ("Render Result", "Viewer Node"):
            bpy.data.images.remove(img)


def build_vehicle(s):
    """Build one GLB from a clean scene."""
    clear_scene()
    mats = build_materials(s)
    root = bpy.data.objects.new(f"v15_car_{s['slug']}", None)
    bpy.context.scene.collection.objects.link(root)
    for m, pivot in build_parts(s):
        print(f"    {m.name:18s} {m.tris():5,d} tris")
        m.finish(mats, root, pivot)
    out = OUT_DIR / f"v15_car_{s['slug']}.glb"
    bpy.ops.export_scene.gltf(filepath=str(out), export_format="GLB",
                              export_yup=True, export_materials="EXPORT",
                              export_tangents=True)
    return out


# =============================================================================
# VERIFY
# =============================================================================

def verify(path):
    data = path.read_bytes()
    jl = struct.unpack_from("<I", data, 12)[0]
    g = json.loads(data[20:20 + jl])
    blob = data[20 + jl + 8:]
    nodes = {n["name"]: n for n in g["nodes"]}
    missing = set(WANT) - set(nodes)
    assert not missing, f"{path.name}: missing nodes {sorted(missing)}"
    tris, low, box = 0, 1e9, {}
    for name, node in nodes.items():
        if "mesh" not in node:
            continue
        t = np.array(node.get("translation", (0, 0, 0)))
        lo, hi = np.full(3, 1e9), np.full(3, -1e9)
        for p in g["meshes"][node["mesh"]]["primitives"]:
            tris += g["accessors"][p["indices"]]["count"] // 3
            a = g["accessors"][p["attributes"]["POSITION"]]
            lo, hi = np.minimum(lo, a["min"]), np.maximum(hi, a["max"])
        box[name] = (t, lo, hi)
        low = min(low, lo[1] + t[1])
    print(f"  {path.name}: {path.stat().st_size:,} bytes, {tris:,} tris, "
          f"{len(g.get('materials', []))} mats, {len(g.get('images', []))} imgs, min_y {low:+.5f}")
    assert MIN_TRIS <= tris <= MAX_TRIS, f"{path.name}: {tris} tris outside {MIN_TRIS}-{MAX_TRIS}"
    assert abs(low) < 5e-4, f"{path.name}: min_y {low:+.5f} not 0.000"
    for k in ("FL", "FR", "RL", "RR"):                                    # axle-centred, correct corner, -Z forward
        t, lo, hi = box["Wheel_" + k]
        assert abs(lo[1] + hi[1]) < 1e-3 and abs(lo[2] + hi[2]) < 1e-3, f"{path.name}: Wheel_{k} is not axle-centred"
        assert (t[0] < 0) == (k[1] == "L") and (t[2] < 0) == (k[0] == "F"), f"{path.name}: Wheel_{k} on the wrong corner"
    vol = {k: float(np.prod(hi - lo)) for k, (_, lo, hi) in box.items()}
    assert max(vol, key=vol.get) == "Chassis_Body", "the runtime measures the car by its largest mesh"
    mats = {m["name"]: m for m in g.get("materials", [])}
    for rm in WANT_MATS:
        assert rm in mats, f"{path.name}: missing material {rm}"
        assert "Glass" not in rm or mats[rm].get("alphaMode") == "BLEND", f"{path.name}: {rm} is not transparent"
    for i, im in enumerate(g.get("images", [])):
        bv = g["bufferViews"][im["bufferView"]]
        png = TMP / f"check_{path.stem}_{i}.png"
        offset = bv.get("byteOffset", 0)
        png.write_bytes(blob[offset:offset + bv["byteLength"]])
        img = bpy.data.images.load(str(png))
        img.colorspace_settings.name = "Non-Color"
        px = np.empty(len(img.pixels), np.float32)
        img.pixels.foreach_get(px)
        rgb = px.reshape(-1, img.channels)[:, :3] * 255
        print(f"    PNG {im.get('name', '?'):14s} {img.size[0]}x{img.size[1]}  max RGB {rgb.max():5.1f}  mean {rgb.mean():5.1f}")
        assert rgb.max() >= MIN_PEAK, f"{path.name}: PNG {im.get('name', '?')} max {rgb.max()} < {MIN_PEAK}"
        assert max(img.size) == N, f"{path.name}: PNG {im.get('name', '?')} is not 2K"
        bpy.data.images.remove(img)
    return tris, low


# =============================================================================
# INSPECTION SHEET (-- --render <outdir>)
# =============================================================================

TINT = {"subaru_outback": (0.022, 0.105, 0.050), "toyota_prius": (0.300, 0.430, 0.560), "honda_crv": (0.400, 0.010, 0.018)}    # linear


def g2b(p):
    return Vector((p[0], -p[2], p[1]))


def import_car(path, slug):
    """Bring one exported GLB back, tint Car_Paint as the game does, and honour backface culling in Cycles."""
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(path))
    obs = [o for o in bpy.data.objects if o not in before]
    root = bpy.data.objects.new("car_" + slug, None)
    bpy.context.scene.collection.objects.link(root)
    done = set()
    for o in obs:
        if o.parent is None:
            o.parent = root
        # Everything renders except the airbags, which stay stowed exactly as in the game.
        o.hide_render = o.name.startswith("Airbag_")
        for slot in o.material_slots:
            m = slot.material
            if m is None or m.name in done:
                continue
            done.add(m.name)
            nt = m.node_tree
            bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
            if m.name.split(".")[0] == "Car_Paint":
                sock = bsdf.inputs["Base Color"]
                mul = nt.nodes.new("ShaderNodeVectorMath")
                mul.operation = "MULTIPLY"
                if sock.is_linked:
                    nt.links.new(sock.links[0].from_socket, mul.inputs[0])
                else:
                    mul.inputs[0].default_value = tuple(sock.default_value)[:3]
                mul.inputs[1].default_value = TINT[slug]
                nt.links.new(mul.outputs[0], sock)
            if m.use_backface_culling:
                out = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
                mx, clear, geo = (nt.nodes.new(k) for k in ("ShaderNodeMixShader", "ShaderNodeBsdfTransparent", "ShaderNodeNewGeometry"))
                surf = out.inputs["Surface"].links[0].from_socket
                nt.links.new(geo.outputs["Backfacing"], mx.inputs[0])
                nt.links.new(surf, mx.inputs[1])
                nt.links.new(clear.outputs[0], mx.inputs[2])
                nt.links.new(mx.outputs[0], out.inputs["Surface"])
    return root


def studio(sc):
    sc.render.engine = "CYCLES"
    sc.cycles.samples, sc.cycles.use_denoising = 32, True
    sc.cycles.transparent_max_bounces = 24
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGB"
    sc.view_settings.view_transform = "AgX"
    w = bpy.data.worlds.new("studio")
    sc.world = w
    w.use_nodes = True
    bg = next(n for n in w.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs[0].default_value, bg.inputs[1].default_value = (0.55, 0.60, 0.68, 1), 0.45

    def card(name, pos, at, size, watts):
        l = bpy.data.lights.new(name, "AREA")
        l.shape, l.size, l.size_y, l.energy = "RECTANGLE", size[0], size[1], watts
        o = bpy.data.objects.new(name, l)
        sc.collection.objects.link(o)
        o.location = g2b(pos)
        o.rotation_euler = (g2b(at) - o.location).to_track_quat("-Z", "Y").to_euler()

    card("overhead", (0, 6.5, 0), (0, 0, 0), (11, 7), 900)
    card("front", (-3, 3.2, -9), (0, 0.6, 0), (9, 2.2), 420)
    card("back", (3, 3.2, 9), (0, 0.6, 0), (9, 2.2), 420)
    card("left", (-10, 2.6, 0), (0, 0.7, 0), (9, 1.6), 420)
    card("right", (10, 2.6, 0), (0, 0.7, 0), (9, 1.6), 420)
    me = bpy.data.meshes.new("floor")
    me.from_pydata([(-40, -40, 0), (40, -40, 0), (40, 40, 0), (-40, 40, 0)], [], [(0, 1, 2, 3)])
    gm = bpy.data.materials.new("floor")
    gm.use_nodes = True
    fb = next(n for n in gm.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    fb.inputs["Base Color"].default_value, fb.inputs["Roughness"].default_value = (0.16, 0.165, 0.175, 1), 0.35
    me.materials.append(gm)
    sc.collection.objects.link(bpy.data.objects.new("floor", me))


def render_sheet(folder, files):
    """1024 x 768 contact sheet: front 3/4 | rear 3/4 over side profiles | wheel, headlight and cabin close-ups."""
    folder.mkdir(parents=True, exist_ok=True)
    clear_scene()
    sc = bpy.context.scene
    studio(sc)
    cars = {s["slug"]: import_car(f, s["slug"]) for s, f in zip(SPECS, files)}
    sub, pri, crv = (cars[s["slug"]] for s in SPECS)
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    cam.data.clip_start = 0.02
    row = {sub: (-2.75, 0.5), pri: (0.0, -0.4), crv: (2.75, 0.5)}
    away = (0, 60)

    def solo(car):
        return {c: (0, 0) if c is car else away for c in cars.values()}

    # name, tile rect (x, y from the top, w, h), car placement, camera, target, lens (mm; negative = ortho width in m)
    shots = [
        ("front34", (0, 0, 512, 384), row, (-5.9, 2.5, -9.6), (0.05, 0.62, -0.2), 42),
        ("rear34", (512, 0, 512, 384), row, (5.9, 2.6, 9.6), (-0.05, 0.66, 0.2), 42),
        ("side_outback", (0, 384, 512, 128), solo(sub), (-12, 0.95, 0), (0, 0.80, 0), -6.0),
        ("side_prius", (0, 512, 512, 128), solo(pri), (-12, 0.95, 0), (0, 0.80, 0), -6.0),
        ("side_crv", (0, 640, 512, 128), solo(crv), (-12, 0.95, 0), (0, 0.80, 0), -6.0),
        ("wheel", (512, 384, 256, 192), solo(sub), (-2.35, 0.62, -2.15), (-0.86, 0.42, -1.47), 48),
        ("headlight", (768, 384, 256, 192), solo(pri), (-1.75, 1.02, -3.55), (-0.58, 0.62, -1.98), 50),
        ("cabin", (512, 576, 256, 192), solo(crv), (-1.95, 1.72, -0.95), (0.10, 0.92, 0.05), 36),
        ("taillight", (768, 576, 256, 192), solo(crv), (1.95, 1.38, 3.55), (0.48, 0.98, 2.0), 46),
    ]
    sheet = np.ones((768, 1024, 4), np.float32)
    for name, (x, y, w, h), place, pos, at, lens in shots:
        for car, (cx, cz) in place.items():
            car.location = g2b((cx, 0, cz))
        cam.location = g2b(pos)
        cam.rotation_euler = (g2b(at) - cam.location).to_track_quat("-Z", "Y").to_euler()
        if lens < 0:
            cam.data.type, cam.data.ortho_scale = "ORTHO", -lens
        else:
            cam.data.type, cam.data.lens = "PERSP", lens
        sc.render.resolution_x, sc.render.resolution_y = w, h
        fp = folder / f"{name}.png"
        sc.render.filepath = str(fp)
        bpy.ops.render.render(write_still=True)
        img = bpy.data.images.load(str(fp))
        px = np.empty(len(img.pixels), np.float32)
        img.pixels.foreach_get(px)
        px = px.reshape(h, w, img.channels)
        sheet[768 - y - h:768 - y, x:x + w, :3] = px[..., :3]            # Blender images run bottom-up
        bpy.data.images.remove(img)
    out = bpy.data.images.new("sheet", 1024, 768)
    out.pixels.foreach_set(sheet.ravel())
    out.update()
    out.filepath_raw, out.file_format = str(folder / "sheet.png"), "PNG"
    out.save()
    print(f"  wrote {folder / 'sheet.png'} (1024x768)")


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    built = []
    try:
        for s in SPECS:
            print(f"\n[ {s['name']} ]")
            built.append(build_vehicle(s))
        print("\n== verify ==")
        rows = [(path.name, *verify(path)) for path in built]
        print("\n| file | tris | min_y |")
        print("|------|-----:|------:|")
        for name, t, low in rows:
            print(f"| {name} | {t:,} | {low:+.5f} |")
        if RENDER:
            render_sheet(RENDER, built)
    finally:
        for f in TMP.iterdir():
            f.unlink()
        TMP.rmdir()
    print("\nOK: v15k_portland_cars_a verified.")


if __name__ == "__main__":
    main()
