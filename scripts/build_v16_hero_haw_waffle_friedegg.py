#!/usr/bin/env python3
"""
V16  SE HAWTHORNE 35th-37th VINTAGE & FOOD BLOCK
------------------------------------------------
Douglas Building 3525-3541, Fried Egg I'm In Love 3549 and its neighbours, Umpqua Bank 3557 (north side);
Communion 3556, Little Griddle 3566, Jackpot Records 3574, The Red Light 3590, Bread and Ink / Waffle Window 3610,
Mee Gin + Mochinut 3616 and the two-storey corner at 3632-3646 (south side).

Blender --background --python scripts/build_v16_hero_haw_waffle_friedegg.py [-- --render /tmp/v16_hero_haw_sheet] [--out x.glb]
python3 scripts/build_v16_hero_haw_waffle_friedegg.py --dry-run [--textures DIR]     geometry, budget, bounds, texture checks; no Blender

Sources (looked at, not invented):
  data/buildings.geojson               surveyed footprints, projected with the repo's LocalProjection constants
  data/pbot_curbs.geojson              kerb lines, including the bulb-out in front of the Fried Egg
  godot_sim/data/sim_runtime.json      the DEM every foundation, apron and prop stands on
  data/street_level_refs/bldg_1S1E01{AC-12300,AC-12400,AC-12500,DB-7700-B1,DB-7700-B2,DB-7600,DB-7400,DB-2700,DB-2600}*.jpg
  PortlandMaps Summer 2024 ortho       roofs, skylights, plant, corner turret, rear mansard, Jackpot's sign, WAFFLES awning
  National Register 89000096 (1989)    Douglas Building: written description and the August 1988 photograph of the whole south front
  Wikimedia Commons, 2012 and 2022     Bread and Ink's corner and 36th Ave wall; Cup & Saucer and Jackpot; the Fried Egg close up
  hawthorneblvd.com directory (2026)   who is behind which door

Where the brief and the evidence disagree, the evidence wins:
  * Odd numbers are on the NORTH side of Hawthorne (z < -168) and face south; even numbers are on the south side and face north.
  * The Douglas Building is from 1929 by its permit, not 1926, and 2700/2600 are two different houses: a one-storey tile-roofed brick
    block on 36th and a two-storey cream brick one on 37th. The Waffle Window is a hatch in the 36th Ave wall, not a shop front.
  * 3557 is shown as Umpqua Bank, as photographed; the 2026 directory lists it under its new name, Columbia Bank.
Interpretation, because no picture shows them: the Hawthorne front of 3556, all rear walls, the upper east wall of 3646, the lettering on
Red Light's and the Douglas shops' boards, both faces of Little Griddle's sign, and the interiors. Jade Rabbit at 3632 was announced for
August 2026; its opening was not confirmed.

Geometry is authored in Godot world metres (x east, y up, z south) and exported 1:1, so the GLB mounts at Vector3.ZERO.
Collider volumes travel as empties under HawWaffleFriedEgg_Markers (BOX_, FLOOR_, PROP_ centred; POLE_ at the foot; scale = size).
"""
import json
import math
import os
import random
import shutil
import struct
import sys
import tempfile
import zlib
from pathlib import Path

try:
    import numpy as np
except ImportError:                                     # the system python3 has no numpy: borrow the interpreter Blender ships
    _py = sorted(Path("/Applications/Blender.app/Contents/Resources").glob("*/python/bin/python3.*"))
    if _py and "HAWWAFFLE_REEXEC" not in os.environ:
        os.execve(str(_py[-1]), [str(_py[-1]), *sys.argv], {**os.environ, "HAWWAFFLE_REEXEC": "1"})
    sys.exit("numpy is required: run inside Blender, or use any python3 that has numpy")

try:
    import bpy
    from mathutils import Matrix, Vector
except ImportError:                                     # --dry-run
    bpy = None

ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]


def arg(flag, default=None, kind=Path):
    return kind(ARGS[ARGS.index(flag) + 1]) if flag in ARGS else default


ROOT = Path(__file__).resolve().parent.parent
OUT = arg("--out", ROOT / "godot_sim" / "assets_v4" / "v16_hero_haw_waffle_friedegg.glb").resolve()
RENDER = arg("--render")
LAT0, LON0 = 45.510639853548, -122.62234398286          # geo_utils.LocalProjection origin
MIN_TRIS, MAX_TRIS = 14500, 17500
N = 2048                                                # every texture is N x N

# ------------------------------------------------------------------------------------------------ ground and footprint
_rt = json.loads((ROOT / "godot_sim/data/sim_runtime.json").read_text())["dem"]
_D = np.array(_rt["heights"], float).reshape(_rt["ny"], _rt["nx"])


def dem(x, z):
    """Same bilinear sample as WorldData._sample_dem()."""
    fx = (x - _rt["xmin"]) / (_rt["xmax"] - _rt["xmin"]) * (_rt["nx"] - 1)
    fy = (-z - _rt["ymin"]) / (_rt["ymax"] - _rt["ymin"]) * (_rt["ny"] - 1)
    i, j = int(fx), int(fy)
    a, b = fx - i, fy - j
    return float((_D[j, i] * (1 - a) + _D[j, i + 1] * a) * (1 - b) + (_D[j + 1, i] * (1 - a) + _D[j + 1, i + 1] * a) * b)


_r = math.radians(LAT0); K_LAT = 111132.92 - 559.82 * math.cos(2 * _r) + 1.175 * math.cos(4 * _r); K_LON = 111412.84 * math.cos(_r) - 93.5 * math.cos(3 * _r)
project = lambda ring: [((c[0] - LON0) * K_LON, -(c[1] - LAT0) * K_LAT) for c in ring]                                        # geo_utils.LocalProjection


def surveyed(bldg, n, want):
    """Footprint corners of one building, checked against the surveyed extent."""
    P = project(next(f for f in _GJ["features"] if f["properties"]["BLDG_ID"] == bldg)["geometry"]["coordinates"][0][:-1])
    got = (min(p[0] for p in P), max(p[0] for p in P), min(p[1] for p in P), max(p[1] for p in P))
    assert len(P) == n and all(abs(a - b) < .15 for a, b in zip(got, want)), (bldg, "the survey polygon changed", len(P), got); return P, got


_GJ = json.loads((ROOT / "data/buildings.geojson").read_text())
MINE = {"1S1E01AC-12300-B1": (12, (-453.0, -422.5, -197.0, -168.6)), "1S1E01AC-12400-B1": (8, (-423.0, -406.9, -197.1, -168.5)), "1S1E01AC-12500-B1": (13, (-407.1, -388.5, -210.4, -168.4)),
        "1S1E01DB-7700-B1": (4, (-403.0, -388.2, -148.2, -127.0)), "1S1E01DB-7700-B2": (8, (-388.1, -375.8, -147.8, -122.5)), "1S1E01DB-7600-B1": (6, (-375.7, -367.7, -147.7, -121.6)), "1S1E01DB-7400-B1": (4, (-367.4, -344.0, -148.1, -117.3)),
        "1S1E01DB-2700-B1": (5, (-331.3, -303.9, -147.8, -129.3)), "1S1E01DB-2600-B2": (9, (-304.8, -275.3, -147.7, -117.2))}
RINGS = {k: surveyed(k, *v)[0] for k, v in MINE.items()}
TWIN = "1S1E01DB-2600-B1"                               # the survey also carries 2700-B1 and 2600-B2 once more as one outline
OTHERS = []                                             # neighbours within reach, for the shell_cut check
for _f in _GJ["features"]:
    for _p in ([_f["geometry"]["coordinates"]] if _f["geometry"]["type"] == "Polygon" else _f["geometry"]["coordinates"]):
        _q = project(_p[0]); _id = _f["properties"]["BLDG_ID"]
        if -520 < _q[0][0] < -170 and -260 < _q[0][1] < -80 and _id not in MINE and _id != TWIN: OTHERS.append((_id, _q))
del _GJ
BUILT = {"Hawthorne Game Exchange": (-346.02, -306.30, -196.07, -167.51), "Powell's block": (-272.0, -190.0, -211.0, -167.0), "Bagdad Theater": (-260.0, -228.0, -148.0, -95.0)}   # heroes that already stand here

WALK = .26                                              # pbot_sidewalks_v4 lies this far above the DEM
walk = lambda x, z: dem(x, z) + WALK
CURB_N, CURB_BULB, CURB_S = -166.05, -164.4, -149.95    # kerb faces: north side, bulb-out by the Fried Egg, south side
# Building boxes x0, x1, z0, z1 (survey corners, squared up)
D, EG, K = (-452.90, -422.55, -192.90, -168.62), (-422.55, -407.05, -191.80, -168.55), (-407.05, -391.05, -210.35, -168.46)
C, G, J, R = (-402.97, -388.12, -148.20, -127.00), (-388.12, -375.80, -147.83, -126.74), (-375.68, -367.68, -147.65, -125.28), (-367.35, -344.00, -147.95, -117.35)
B, M = (-331.28, -304.78, -147.72, -129.38), (-304.78, -275.35, -147.65, -129.36)
rect = lambda q: [(q[0], q[2]), (q[1], q[2]), (q[1], q[3]), (q[0], q[3])]


def dem_min(R_):
    return min(dem(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t) for a, b in zip(R_, R_[1:] + R_[:1]) for t in np.linspace(0, 1, 21))


DEM_MIN = min(dem_min(r) for r in RINGS.values()); Y_SKIRT = DEM_MIN - 1.25
FD, FE, FK, FC, FG, FJ, FR, FB, FM = 49.36, 49.335, 49.335, 49.215, 49.265, 49.285, 49.30, 49.36, 49.45                     # floors: level with the walk outside each front
D_TOP, D_ROOF, E_TOP, E_ROOF, K_TOP, K_ROOF = FD + 8.70, FD + 7.70, FE + 4.30, FE + 3.95, FK + 5.35, FK + 4.85
C_TOP, G_TOP, J_TOP, R_TOP, M_TOP, M_ROOF = FC + 7.70, FG + 5.35, FJ + 5.50, FR + 5.75, FM + 9.05, FM + 8.45
CH = 3.08                                               # Bread and Ink's corner is cut back this far along both streets


def srgb(r, g, b, k=1.0):
    f = lambda c: ((c / 255.0) / 12.92 if c <= 10.31 else ((c / 255.0 + 0.055) / 1.055) ** 2.4) * k
    return (f(r), f(g), f(b), 1.0)

WHITE = (1.0, 1.0, 1.0, 1.0)
BLACK, STEEL, GREYST, GALV, OFFWHITE, CREAM = srgb(28, 29, 32), srgb(50, 52, 56), srgb(120, 122, 126), srgb(176, 180, 184), srgb(238, 236, 231), srgb(232, 220, 190)
DGREY, CHAR, EGGY, EGGYD, ALU, TEAL, REDP, RED = srgb(66, 69, 78), srgb(74, 77, 84), srgb(248, 214, 112), srgb(246, 196, 40), srgb(172, 176, 178), srgb(64, 196, 196), srgb(196, 40, 52), srgb(186, 30, 36)
TAUPE, SLATE, LIME, SKYB, OLIVE, NAVY, JYEL, ORANGE = srgb(142, 136, 128), srgb(60, 62, 72), srgb(118, 178, 62), srgb(74, 138, 204), srgb(196, 186, 74), srgb(40, 48, 62), srgb(244, 208, 82), srgb(240, 142, 30)
MAROON, TURRET, MOCHY, NAVYK, TERRA, WAL, OAK, EIFFEL = srgb(104, 30, 36), srgb(158, 46, 48), srgb(246, 202, 40), srgb(44, 56, 74), srgb(184, 104, 70), srgb(128, 84, 54), srgb(206, 150, 90), srgb(214, 110, 98)
TAPES, BANKB, ROMAN = (.66, .56, .54, 1.0), (1.30, .98, .80, 1.0), srgb(176, 158, 132)
COPING, CHROME, RATTAN = srgb(66, 66, 62), srgb(222, 226, 230), srgb(176, 128, 78)


def mul(c, k):
    return (c[0] * k, c[1] * k, c[2] * k, c[3])


def V(*a):
    return np.array(a, float)


def unit(v):
    return v / max(float(np.linalg.norm(v)), 1e-9)


def rot_y(t):
    c, s = math.cos(t), math.sin(t)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]], float)


UP = V(0, 1, 0)
# ------------------------------------------------------------------------------------------------ texture sheets
BRICKS = {"BRICK": "HW_BrickRed", "PBRICK": "HW_BrickPaint"}; BRICK_M = 3.2                       # both brick sheets tile every 3.2 m: 42 courses
# Trim bands run the full width and repeat along u. name: (pixel rows, metres tall, metres wide, repeats upwards)
TBANDS = {"STUCCO": (352, 3.0, 17.5, True), "CONCRETE": (320, 3.6, 14.4, False), "LAP": (256, 2.4, 19.2, True), "BTILE": (128, .6, 9.6, True), "LOUVER": (96, .9, 9.6, False), "METAL": (64, .30, 8.0, False), "STEEL": (64, .30, 8.0, False),
          "PAINT": (64, .30, 8.0, False), "WOOD": (128, .9, 7.2, False), "CORR": (96, 2.7, 6.4, False), "CLAY": (480, 2.4, 10.24, True)}
GBANDS = {"MEMB": (384, 4.0, 21.3, True), "SHINGLE": (384, 3.2, 17.0, True), "ROLL": (384, 4.0, 21.3, True), "FLAG": (384, 3.0, 16.0, True), "SOIL": (256, 2.0, 16.0, True), "DECK": (256, 2.0, 16.0, True)}
IBANDS = {"FLOORW": (128, 2.0, 16.0, True), "FLOORC": (128, 2.0, 16.0, True), "PLASTER": (64, .5, 8.0, False), "WALNUT": (96, 1.1, 8.8, False), "SUBWAY": (96, .9, 9.6, True)}


def _rows(bands, total):
    y, out = 0, {}
    for k, b in bands.items():
        out[k] = (y, y + b[0]); y += b[0]
    assert y == total, y
    return out


SHEETS = {"HW_Facade": (TBANDS, _rows(TBANDS, N)), "HW_RoofGround": (GBANDS, _rows(GBANDS, N)), "HW_Interior": (IBANDS, _rows(IBANDS, 512))}
BAND_OF = {k: m for m, (b, _) in SHEETS.items() for k in b}
# Picture regions in pixels (x, y, w, h), y down. Interior pictures start below the interior bands.
ROOMS = ["EGGK", "RAMEN", "KIMBAP", "BANK", "METRO", "OPTIC", "TWILL", "TLE", "WINE", "COMM", "ORO", "DINER", "VINYL", "RACKA", "RACKB", "CAFE", "THAI", "MOCHI", "JADE", "CIDER"]
IREG = {**{n: (400 * (i % 5), 512 + 320 * (i // 5), 400, 320) for i, n in enumerate(ROOMS)}, **{f"APT{i}": (208 * i, 1792, 208, 256) for i in range(4)}, "MOBERI": (832, 1792, 400, 256), "KITCH": (1232, 1792, 400, 256), "BLIND": (1632, 1792, 208, 256), "LACE": (1840, 1792, 208, 256)}
SREG = {"BNI": (0, 0, 640, 400), "ATM": (640, 0, 704, 400), "JACK": (1344, 0, 704, 400), "REDL": (0, 400, 1024, 160), "MOCHIS": (1024, 400, 1024, 160), "AWEGG": (0, 560, 1536, 96), "AWWOK": (1536, 560, 512, 96),
        "METROS": (0, 656, 704, 96), "REYN": (704, 656, 704, 96), "TWILLS": (1408, 656, 640, 96), "TLES": (0, 752, 768, 96), "THAIS": (768, 752, 640, 96), "COMMS": (1408, 752, 640, 96), "OROS": (0, 848, 640, 96), "CIDERS": (640, 848, 768, 96), "MOBERS": (1408, 848, 640, 96),
        "DOUG": (0, 944, 512, 96), "AW1430": (512, 944, 640, 96), "AWWAF": (1152, 944, 448, 96), "JADES": (1600, 944, 448, 96), "WAFB": (0, 1040, 320, 384), "JADEB": (320, 1040, 256, 384), "GRID": (576, 1040, 448, 384), "WMENU": (1024, 1040, 320, 384),
        "AF1": (1344, 1040, 240, 384), "AF2": (1584, 1040, 240, 384), "AF3": (1824, 1040, 224, 384), **{f"PO{i}": (192 * i, 1424, 192, 256) for i in range(8)}, "OPEN": (1536, 1424, 256, 128), "WOKD": (1536, 1552, 512, 128), "CLOSED": (1792, 1424, 256, 128),
        "STRIPE": (0, 1680, 512, 256), "CORRG": (512, 1680, 512, 256), "PEEL": (1024, 1680, 512, 256), "GOODS": (1536, 1680, 512, 256)}
SWATCH = {n: i for i, n in enumerate(["white", "warm", "red", "teal", "ink", "amber", "pink", "green"])}
SW_Y = 1936                                             # row of flat glowing swatches, 64 px each
CREG = {"EGG": (0, 0, 768, 480), "KORE": (768, 0, 512, 256), "JBAND": (1280, 0, 768, 96), "BIW": (1280, 96, 384, 256), "EGGD": (1664, 96, 384, 256), "BLM": (768, 256, 256, 224), "EGGL": (1024, 256, 256, 224), "FRESH": (1280, 352, 512, 128), "SIZE": (1792, 352, 256, 128),
        "GARM": (0, 480, 1280, 416), "RAZOR": (1280, 480, 768, 192), "LEAD": (1280, 672, 256, 224), "LEADN": (1536, 672, 256, 224), "BASKET": (1792, 672, 256, 224), "IVY": (0, 896, 768, 512), "IVYF": (768, 896, 768, 512), "LEAF0": (1536, 896, 512, 512),
        "MAPLE": (0, 1408, 512, 512), "CEDAR": (512, 1408, 384, 512), "LEAF1": (896, 1408, 512, 512), "LAV": (1408, 1408, 384, 256), "GAUGE": (1408, 1664, 384, 256), "DONUT": (1792, 1408, 256, 256), "SPARE": (1792, 1664, 256, 256),
        **{f"N{t}": (160 * i, 1920, 160, 128) for i, t in enumerate(("3541", "3549", "3557", "3566", "3574", "3590", "3610", "3638"))}, "STR": (1280, 1920, 768, 96)}
REGIONS = {**{k: ("HW_Interior", r) for k, r in IREG.items()}, **{k: ("HW_Signage", r) for k, r in SREG.items()}, **{k: ("HW_DecalCutouts", r) for k, r in CREG.items()}}
MATS = ("HW_BrickRed", "HW_BrickPaint", "HW_Facade", "HW_RoofGround", "HW_Interior", "HW_Signage", "HW_DecalCutouts", "HW_GlassClear", "HW_GlassTint")

# ------------------------------------------------------------------------------------------------ mesh buckets
BUCKETS, OBJ = {}, "HawWaffle_Douglas"


class Bucket:
    def __init__(self):
        self.v, self.f, self.uv, self.c, self.s = [], [], [], [], []


def emit(mat, pts, uvs, col, faces=None, smooth=False):
    b = BUCKETS.setdefault((OBJ, mat), Bucket()); i = len(b.v)
    b.v += [tuple(map(float, p)) for p in pts]; b.uv += [tuple(map(float, q)) for q in uvs]
    b.c += [tuple(col)] * len(pts) if isinstance(col[0], (int, float)) else [tuple(c) for c in col]
    for f in faces or [range(len(pts))]:                # fans, not n-gons: Blender has no tangents for n-gons
        for q in [f] if len(f) <= 4 else [(f[0], f[k], f[k + 1]) for k in range(1, len(f) - 1)]:
            b.f.append(tuple(i + k for k in q)); b.s.append(smooth)


def normal(p):
    """Newell normal; its length is twice the area."""
    n = np.zeros(3)
    for a, b in zip(p, list(p[1:]) + [p[0]]):
        n += np.cross(a, b)
    return n


def _split(P, t, lo, hi):
    """Clip a convex polygon (rows of xyz + rgba) to lo <= t <= hi."""
    for sgn, lim in ((1, lo), (-1, hi)):
        Q, q = [], []
        for i in range(len(P)):
            j = (i + 1) % len(P); a, b = sgn * (t[i] - lim), sgn * (t[j] - lim)
            if a >= 0: Q.append(P[i]); q.append(t[i])
            if a * b < 0:
                k = a / (a - b); Q.append(P[i] + (P[j] - P[i]) * k); q.append(t[i] + (t[j] - t[i]) * k)
        P, t = Q, q
        if len(P) < 3: return [], []
    return P, t


def T(name, pts, col=WHITE, out=None, axis=None):
    """Flat convex polygon in a tiling material. out: a vector the visible side must face, otherwise counter-clockwise is trusted."""
    pts = [V(*p) for p in pts]; n = normal(pts)
    if np.linalg.norm(n) < 2e-6: return
    if out is not None and n @ np.array(out, float) < 0:
        pts.reverse(); n = -n
        if not isinstance(col[0], (int, float)): col = list(col)[::-1]
    n = unit(n)
    if axis is not None: s = unit(V(*axis) - n * (V(*axis) @ n))
    elif abs(n[1]) > .8: s = V(1, 0, 0)
    else: s = unit(np.cross(UP, n))
    t_ax = np.cross(n, s); cols = [col] * len(pts) if isinstance(col[0], (int, float)) else col
    if name in BRICKS:                                 # courses line up all round the building: v is world height
        uv = np.array([(p @ s / BRICK_M, p @ t_ax / BRICK_M) for p in pts]); emit(BRICKS[name], pts, uv - np.floor(uv.min(0)), cols); return
    mat = BAND_OF[name]; bands, rows = SHEETS[mat]; _, hm, wm, rep = bands[name]; y0, y1 = rows[name]
    U = [float(p @ s) / wm for p in pts]; off = math.floor(min(U)); tt = [float(p @ t_ax) for p in pts]
    vv = lambda t: 1 - (y1 - 1.5 - min(max(t, 0), 1) * (y1 - y0 - 3)) / N
    if rep:
        R = [np.r_[p, c, u - off] for p, c, u in zip(pts, cols, U)]; q0 = [t / hm for t in tt]
        for k in range(math.floor(min(q0) + 1e-6), math.ceil(max(q0) - 1e-6)):
            P, q = _split(R, q0, k, k + 1)
            if len(P) >= 3 and np.linalg.norm(normal([a[:3] for a in P])) > 2e-6:
                emit(mat, [a[:3] for a in P], [(a[7], vv(t - k)) for a, t in zip(P, q)], [a[3:7] for a in P])
    else:
        lo, hi = min(tt), max(tt); emit(mat, pts, [(u - off, vv((t - lo) / max(hi - lo, 1e-6))) for u, t in zip(U, tt)], cols)


def S(region, pts, col=WHITE, sub=(0, 0, 1, 1)):
    """Picture quad: pts bottom-left, bottom-right, top-right, top-left as read. sub: part of the picture, v up."""
    mat, (x, y, w, h) = REGIONS[region]; m = 1.5
    u = lambda a: (x + m + (w - 2 * m) * a) / N; v = lambda b: 1 - (y + h - m - (h - 2 * m) * b) / N
    emit(mat, pts, [(u(sub[0]), v(sub[1])), (u(sub[2]), v(sub[1])), (u(sub[2]), v(sub[3])), (u(sub[0]), v(sub[3]))], col)


def E(sw, pts, out=None, faces=None, smooth=False, col=WHITE):
    """Glowing polygon in one flat swatch colour."""
    pts = [V(*p) for p in pts]
    if out is not None and normal(pts) @ np.array(out, float) < 0: pts.reverse()
    emit("HW_Signage", pts, [((SWATCH[sw] * 64 + 32) / N, 1 - (SW_Y + 32) / N)] * len(pts), col, faces, smooth)


def glass(pts, out, mat="HW_GlassClear"):
    pts = [V(*p) for p in pts]
    if normal(pts) @ np.array(out, float) < 0: pts.reverse()
    emit(mat, pts, [(0, 0), (1, 0), (1, 1), (0, 1)], WHITE)


def box(name, c, size, col=WHITE, yaw=0.0, skip="b", R=None):
    """Box at centre c. skip: any of b t n(-z) s(+z) w(-x) e(+x)."""
    R = rot_y(yaw) if R is None else R; h = np.array(size) / 2; c = V(*c)
    q = lambda *a: c + R @ (np.array(a) * h)
    sides = {"s": [(-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)], "n": [(1, -1, -1), (-1, -1, -1), (-1, 1, -1), (1, 1, -1)],
             "e": [(1, -1, 1), (1, -1, -1), (1, 1, -1), (1, 1, 1)], "w": [(-1, -1, -1), (-1, -1, 1), (-1, 1, 1), (-1, 1, -1)],
             "t": [(-1, 1, 1), (1, 1, 1), (1, 1, -1), (-1, 1, -1)], "b": [(-1, -1, -1), (1, -1, -1), (1, -1, 1), (-1, -1, 1)]}
    nrm = {"s": (0, 0, 1), "n": (0, 0, -1), "e": (1, 0, 0), "w": (-1, 0, 0), "t": (0, 1, 0), "b": (0, -1, 0)}
    for k, p in sides.items():
        if k not in skip: T(name, [q(*a) for a in p], col, out=R @ V(*nrm[k]), axis=R @ V(1, 0, 0) if k in "tb" else None)


def tube(name, a, b, r0, r1, n, col=WHITE, cap=False, sw=None, cap0=False):
    """Round or polygonal bar with shared side vertices. sw: a glowing swatch instead of a trim band."""
    a, b = V(*a), V(*b); w = unit(b - a); u = unit(np.cross(V(1, 0, 0) if abs(w[0]) < .9 else UP, w)); v = np.cross(w, u)
    ring = lambda c, r: [c + r * (math.cos(2 * math.pi * i / n) * u + math.sin(2 * math.pi * i / n) * v) for i in range(n)]
    A, C = ring(a, r0), ring(b, r1)
    if r1 <= 0: P, fs = A + [b], [(i, (i + 1) % n, n) for i in range(n)]
    else: P, fs = A + C, [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)]
    if sw: E(sw, P, faces=fs, smooth=True)
    else:
        mat = BAND_OF[name]; y0, y1 = SHEETS[mat][1][name]; wm = SHEETS[mat][0][name][2]; ys = [1 - (y1 - 3) / N, 1 - (y0 + 3) / N]; per = 2 * math.pi * max(r0, r1) / wm
        emit(mat, P, [(abs(2 * (i % n) / n - 1) * per * .5, ys[i // n]) for i in range(len(P))], col, fs, n > 4)
    if cap and r1 > 0: E(sw, C, w) if sw else T(name, C, col, w)
    if cap0: T(name, A, col, -w)


class Wall:
    """p0 -> p1 runs left to right as seen from outside. u along the wall, v in world height, d outward."""
    def __init__(s, p0, p1):
        s.o = V(p0[0], 0, p0[1]); d = V(p1[0] - p0[0], 0, p1[1] - p0[1])
        s.L = float(np.linalg.norm(d)); s.u = d / s.L; s.n = V(-s.u[2], 0, s.u[0])

    def p(s, u, v, d=0.0):
        return s.o + s.u * u + s.n * d + V(0, v, 0)

    def xz(s, u, d=0.0):
        q = s.p(u, 0, d); return float(q[0]), float(q[2])

    def r(s, u0, u1, v0, v1, d=0.0):
        return [s.p(u0, v0, d), s.p(u1, v0, d), s.p(u1, v1, d), s.p(u0, v1, d)]

    def q(s, name, u0, u1, v0, v1, d=0.0, col=WHITE, back=False):
        T(name, s.r(u0, u1, v0, v1, d), col, -s.n if back else s.n)

    def b(s, name, u0, u1, v0, v1, d0, d1, col=WHITE, ends=True, top=True, bottom=False):
        s.q(name, u0, u1, v0, v1, d1, col)
        if ends:
            for u, o in ((u0, -s.u), (u1, s.u)): T(name, [s.p(u, v0, d0), s.p(u, v0, d1), s.p(u, v1, d1), s.p(u, v1, d0)], mul(col, .94), o)
        if top: T(name, [s.p(u0, v1, d1), s.p(u1, v1, d1), s.p(u1, v1, d0), s.p(u0, v1, d0)], col, UP, s.u)
        if bottom: T(name, [s.p(u0, v0, d1), s.p(u1, v0, d1), s.p(u1, v0, d0), s.p(u0, v0, d0)], mul(col, .85), -UP, s.u)

    def run(s, name, prof, e0, e1, col=WHITE):
        """Sweep a (d, v) profile, bottom to top, along the wall. e0/e1: how far each end grows per metre of d, for mitres."""
        for (d0, v0), (d1, v1) in zip(prof, prof[1:]):
            T(name, [s.p(-d0 * e0, v0, d0), s.p(s.L + d0 * e1, v0, d0), s.p(s.L + d1 * e1, v1, d1), s.p(-d1 * e0, v1, d1)], col, axis=s.u)

    def skin(s, name, u0, u1, v0, v1, holes=(), d=0.0, col=WHITE, back=False):
        """Wall face with rectangular openings (u0, u1, v0, v1) really cut out of it."""
        vs = sorted({v0, v1} | {v for h in holes for v in h[2:] if v0 < v < v1})
        for a, b in zip(vs, vs[1:]):
            m, x = (a + b) / 2, u0
            for h in sorted(h for h in holes if h[2] < m < h[3]):
                if h[0] > x + 1e-6: s.q(name, x, h[0], a, b, d, col, back)
                x = max(x, h[1])
            if x < u1 - 1e-6: s.q(name, x, u1, a, b, d, col, back)

    def reveal(s, name, h, depth, col=WHITE, sill=True, head=True, left=None, right=None):
        u0, u1, v0, v1 = h
        for u, o, d in ((u0, s.u, left or depth), (u1, -s.u, right or depth)): T(name, [s.p(u, v0, 0), s.p(u, v0, -d), s.p(u, v1, -d), s.p(u, v1, 0)], mul(col, .92), o)
        if head: T(name, [s.p(u0, v1, 0), s.p(u1, v1, 0), s.p(u1, v1, -depth), s.p(u0, v1, -depth)], mul(col, .8), -UP, s.u)
        if sill: T(name, [s.p(u0, v0, 0), s.p(u1, v0, 0), s.p(u1, v0, -depth), s.p(u0, v0, -depth)], col, UP, s.u)


# ------------------------------------------------------------------------------------------------ markers
MARK = []


def mark(kind, pos, R=None, scale=(1, 1, 1)):
    MARK.append((f"{kind}_{len(MARK):03d}", tuple(map(float, pos)), np.eye(3) if R is None else np.array(R, float), tuple(map(float, scale))))


def solid(w, u0, u1, v0, v1, d0, d1, kind="BOX"):
    mark(kind, w.p((u0 + u1) / 2, (v0 + v1) / 2, (d0 + d1) / 2), np.c_[w.u, UP, w.n], (u1 - u0, v1 - v0, d1 - d0))

# ------------------------------------------------------------------------------------------------ outline lettering as real geometry
def _ear_clip(P):
    """Triangulate a simple anticlockwise polygon (list of 2D points)."""
    I, out = list(range(len(P))), []; cr = lambda a, b, c: (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    while len(I) > 3:
        best = None
        for k in range(len(I)):
            i, j, l = I[k - 1], I[k], I[(k + 1) % len(I)]; a, b, c = P[i], P[j], P[l]; A = cr(a, b, c)
            if A <= 1e-12: continue
            if any(P[m] not in (a, b, c) and cr(a, b, P[m]) >= -1e-12 and cr(b, c, P[m]) >= -1e-12 and cr(c, a, P[m]) >= -1e-12 for m in I): continue
            q = A / max((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2, (b[0] - c[0]) ** 2 + (b[1] - c[1]) ** 2, (c[0] - a[0]) ** 2 + (c[1] - a[1]) ** 2)
            if best is None or q > best[0]: best = (q, k, (i, j, l))
        if best is None:                                # only slivers along the bridges are left
            k = min(range(len(I)), key=lambda k: abs(cr(P[I[k - 1]], P[I[k]], P[I[(k + 1) % len(I)]]))); I.pop(k); continue
        out.append(best[2]); I.pop(best[1])
    return out + [tuple(I)]


def _thin(p, tol):
    """Douglas-Peucker: drop outline points that bend less than tol."""
    if len(p) < 3: return p
    (x0, y0), (x1, y1) = p[0], p[-1]; L = max(math.hypot(x1 - x0, y1 - y0), 1e-9); d = [abs((x1 - x0) * (y - y0) - (y1 - y0) * (x - x0)) / L for x, y in p]; i = max(range(len(p)), key=d.__getitem__)
    return [p[0], p[-1]] if d[i] < tol else _thin(p[:i + 1], tol)[:-1] + _thin(p[i:], tol)


def glyphs(f, text, steps, track=0.0, tol=.012):
    """[(loops, points, triangles)] per solid shape and the overall box, in units of cap height. Outer loops clockwise, as in TrueType."""
    fo = font(f); cap = max(y for c in fo.glyph(fo.map[ord("H")]) for _, y, _ in c) / fo.em; area = lambda p: sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(p, p[1:] + p[:1])) / 2; L = []
    for p in fo.outline(text, track, steps):
        q = [(float(x) / cap, float(y) / cap) for x, y in p]; q = [a for a, b in zip(q, q[-1:] + q[:-1]) if math.hypot(a[0] - b[0], a[1] - b[1]) > .004]
        k = max(range(len(q)), key=lambda i: math.hypot(q[i][0] - q[0][0], q[i][1] - q[0][1])) if len(q) > 2 else 0
        if k: q = _thin(q[:k + 1], tol)[:-1] + _thin(q[k:] + q[:1], tol)[:-1]; L.append(q)
    inside = lambda pt, p: sum(((a[1] > pt[1]) != (b[1] > pt[1])) and pt[0] < (b[0] - a[0]) * (pt[1] - a[1]) / (b[1] - a[1]) + a[0] for a, b in zip(p, p[1:] + p[:1])) % 2 == 1
    outers, holes, out = [p for p in L if area(p) < 0], [p for p in L if area(p) > 0], []
    for o in outers:
        mine = [h for h in holes if inside(h[0], o)]; ring = o[::-1]
        for h in sorted(mine, key=lambda h: -max(x for x, _ in h)):                               # bridge each counter to the nearest visible corner
            c = h[::-1]; seg = lambda a, b, c_, d: (lambda s: s(a, b, c_) * s(a, b, d) < -1e-15 and s(c_, d, a) * s(c_, d, b) < -1e-15)(lambda p, q, r: (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]))
            edges = list(zip(ring, ring[1:] + ring[:1])) + list(zip(c, c[1:] + c[:1]))
            _, i, j = min((math.hypot(ring[i][0] - c[j][0], ring[i][1] - c[j][1]), i, j) for i in range(len(ring)) for j in range(len(c)) if ring.count(ring[i]) == 1 and not any(seg(ring[i], c[j], a, b) for a, b in edges))
            ring = ring[:i + 1] + c[j:] + c[:j + 1] + ring[i:]
        tri = [t for t in _ear_clip(ring) if len(set(t)) == 3]; got = sum(area([ring[k] for k in t]) for t in tri); want = -area(o) - sum(area(h) for h in mine); assert abs(got - want) < .02 * want, (text, got, want)
        out.append(([o] + mine, ring, tri))
    X = [x for p in L for x, _ in p]; return out, min(X), max(X)


def word(w, text, uc, v0, cap, face, side, depth=.10, d0=.03, f="hum", steps=3, track=0.02, left=None, tol=.012, sides=True):
    """Channel letters on wall w, centred at uc (or starting at left). face: glowing swatch. Returns the two ends."""
    G, lo, hi = glyphs(f, text, steps, track, tol); u0 = (uc - (hi - lo) * cap / 2 if left is None else left) - lo * cap; at = lambda p, d: w.p(u0 + p[0] * cap, v0 + p[1] * cap, d)
    for loops, pts, tri in G:
        E(face, [at(p, d0 + depth) for p in pts], faces=tri)
        for l in loops if sides else ():
            for a, b in zip(l, l[1:] + l[:1]): T("PAINT", [at(a, d0), at(b, d0), at(b, d0 + depth), at(a, d0 + depth)], side, w.u * (a[1] - b[1]) + UP * (b[0] - a[0]))
    return u0 + lo * cap, u0 + hi * cap



# ------------------------------------------------------------------------------------------------ shared parts


def flat(name, x0, x1, z0, z1, y, col=WHITE, up=True):
    T(name, [(x0, y, z1), (x1, y, z1), (x1, y, z0), (x0, y, z0)], col, UP if up else -UP)


def floor_mark(x0, x1, z0, z1, y, t=.30):
    mark("FLOOR", ((x0 + x1) / 2, y - t / 2, (z0 + z1) / 2), None, (x1 - x0, t, z1 - z0))


def slab4(kind, a, b, c, d, t=.30, lap=0):
    """Tilted slab collider whose top carries the corners a, b (one edge) and d, c (the opposite edge); lap runs it on past both."""
    a, b, c, d = (V(*p) for p in (a, b, c, d)); e1, e2 = (b - a + c - d) / 2, (d - a + c - b) / 2; s = unit(e1); up = np.cross(s, e2); up = unit(up if up[1] > 0 else -up); f = np.cross(s, up); m = (a + b + c + d) / 4
    mark(kind, m - up * t / 2, np.c_[s, up, f], (float(np.linalg.norm(e1)), t, abs(float(e2 @ f)) + 2 * lap))


def skirt(R, top, d=.012):
    """Buried concrete foundation round a footprint ring (survey order or any other), down to 1.2 m under the lowest grade."""
    if sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(R, R[1:] + R[:1])) > 0: R = R[::-1]
    for a, b in zip(R, R[1:] + R[:1]):
        w = Wall(a, b); w.q("CONCRETE", -d, w.L + d, Y_SKIRT, top, d, mul(WHITE, .82))


def frame(w, h, d, us=(), vs=(), col=STEEL, t=.06, g="HW_GlassClear", door=None, both=False, mat="PAINT"):
    """Glazing in plane d: outer frame, mullions at us, transoms at vs. door = (u0, u1, head) leaves a real opening."""
    u0, u1, v0, v1 = h

    def q(a, b, lo, hi, e=0.0):
        if b - a < .01 or hi - lo < .01: return
        w.q(mat, a, b, lo, hi, d + e, col)
        if both: w.q(mat, a, b, lo, hi, d - .05 - e, col, back=True)
    cuts = [(u0, u1, v0, v1)] if not door else [(u0, door[0], v0, v1), (door[1], u1, v0, v1), (door[0], door[1], door[2], v1)]; q(u0, u1, v1 - t, v1)
    for a, b in [(u0, u1)] if not door else [(u0, door[0]), (door[1], u1)]: q(a, b, v0, v0 + t)
    for u in (u0 + t / 2, *us, u1 - t / 2): q(u - t / 2, u + t / 2, (door[2] if door and door[0] + .02 < u < door[1] - .02 else v0 + t), v1 - t)
    for v in vs: q(u0 + t, u1 - t, v - t / 2, v + t / 2, .003)
    for a, b, lo, hi in cuts:
        if b - a > .08: glass(w.r(a, b, lo + .01, hi - .01, d - .025), w.n, g)


def leaf(w, hinge, d, width, y, col, into=-1, hgt=2.30):
    """A door standing open at a right angle to the wall."""
    q = Wall(w.xz(hinge, d), w.xz(hinge, d + into * width)); frame(q, (0, width, y + .02, y + hgt), .025, col=col, t=.07, both=True)
    for s in (.06, -.06):
        tube("METAL", q.p(width - .14, y + .85, s), q.p(width - .14, y + 1.35, s), .014, .014, 4, CHROME)


def table(x, z, y, r=.34, col=WAL, h=.74, n=8):
    tube("METAL", (x, y, z), (x, y + h - .03, z), .03, .03, 4, BLACK); tube("PAINT", (x, y + h - .04, z), (x, y + h, z), r, r, n, col, True); tube("PAINT", (x, y, z), (x, y + .03, z), .20, .17, 6, BLACK, True); mark("PROP", (x, y + h / 2, z), None, (2 * r, h, 2 * r))


def chair(x, z, y, yaw, col=RATTAN, seat=BLACK):
    """Bistro chair: seat, curved back in two panels, splayed legs."""
    R = rot_y(yaw); c = V(x, y, z); q = lambda a, b, d: c + R @ V(a, b, d); box("PAINT", c + UP * .45, (.40, .04, .40), seat, yaw)
    for a, b in ((-.20, 0.0), (0.0, .20)):
        pa, pb = (a, -.15 - .07 * (a == 0)), (b, -.15 - .07 * (b == 0)); pts = [q(pa[0], .52, pa[1]), q(pb[0], .52, pb[1]), q(pb[0], .90, pb[1] - .06), q(pa[0], .90, pa[1] - .06)]; T("PAINT", pts, col, R @ V(0, 0, 1)); T("PAINT", pts, mul(col, .8), R @ V(0, 0, -1))
    for a in (-.17, .17):
        for d in (-.17, .17): tube("PAINT", q(a * 1.1, 0, d * 1.1), q(a, .44, d), .015, .015, 3, col)


def leaves(x, y, z, r, h, kinds=(0, 1), n=3, yaw=0.0, col=WHITE):
    """Shrub from crossed leaf cards."""
    for i in range(n):
        a = yaw + math.pi * i / n; u = V(math.cos(a), 0, math.sin(a)) * r; c = V(x, y, z); S(f"LEAF{kinds[i % len(kinds)]}", [c - u, c + u, c + u + UP * h, c - u + UP * h], mul(col, 1 - .12 * i))


def pot(x, z, y, r=.26, h=.42, col=TERRA, top=1.1, kinds=(0, 1), lc=WHITE, n=3):
    tube("PAINT", (x, y - .03, z), (x, y + h, z), r * .74, r, 8, col); flat("SOIL", x - r * .68, x + r * .68, z - r * .68, z + r * .68, y + h - .03); leaves(x, y + h - .06, z, r * 1.9, top, kinds, n, x * 3.1, lc); mark("PROP", (x, y + (h + .4) / 2, z), None, (2 * r, h + .4, 2 * r))


def blade(w, u, v0, v1, d0, d1, region, arm=True, th=.06, col=BLACK):
    """Sign hung at a right angle to the wall, read from both directions."""
    a, b = w.p(u, 0, d0), w.p(u, 0, d1)
    for s in (-1, 1):
        o = w.u * s * th / 2; l, r = (a, b) if s < 0 else (b, a)                                   # facing west, the street is on the reader's right
        S(region, [l + o + UP * v0, r + o + UP * v0, r + o + UP * v1, l + o + UP * v1])
    box("PAINT", (a + b) / 2 + UP * (v0 + v1) / 2, (th * .96, v1 - v0 + .03, d1 - d0 + .03), col, skip="we" if abs(w.u[0]) > .5 else "ns")
    if arm:
        tube("STEEL", w.p(u, v1 + .12, 0), w.p(u, v1 + .12, d1 + .06), .022, .022, 4, BLACK)
        for d in (d0 + .15, d1 - .15): tube("STEEL", w.p(u, v1, d), w.p(u, v1 + .12, d), .01, .01, 3, BLACK)


def coping(w, top, t=.34, col=COPING, e0=1, e1=1, back=None, bc=OFFWHITE, h=.10):
    """Metal cap on a parapet, and the face behind it down to the roof."""
    w.run("PAINT", [(.03, top - h), (.03, top), (-t, top)], e0, e1, col)
    if back is not None: T("STUCCO", [w.p(t * e0, back, -t), w.p(w.L - t * e1, back, -t), w.p(w.L - t * e1, top, -t), w.p(t * e0, top, -t)], bc, -w.n)


def vent(x, z, y, sx, sz, h, col=GALV, fan=False):
    box("METAL", (x, y + h / 2 + .12, z), (sx, h, sz), col)
    if fan: tube("PAINT", (x, y + h + .12, z), (x, y + h + .20, z), min(sx, sz) * .38, min(sx, sz) * .38, 8, BLACK, True)


def pipe(x, z, y, h=.55, r=.09, col=GALV): tube("METAL", (x, y, z), (x, y + h, z), r, r, 5, col, True)


def aframe(x, z, region, yaw=0.0):
    y = walk(x, z); R = rot_y(yaw); q = lambda a, b, d: V(x, y, z) + R @ V(a, b, d)
    for s in (-1, 1): S(region, [q(s * .31, .02, -s * .24), q(-s * .31, .02, -s * .24), q(-s * .31, .88, -s * .03), q(s * .31, .88, -s * .03)])
    mark("PROP", (x, y + .45, z), R, (.62, .9, .48))


def awning(w, a, b, top, low_, proj, col, val=None, vh=.30, skin=None, d0=.03, vcol=None):
    """Canvas awning, both sides visible, with a valance and closed ends. val / skin: pictures instead of plain canvas."""
    q = [w.p(a, low_, proj), w.p(b, low_, proj), w.p(b, top, d0), w.p(a, top, d0)]; o = w.n + UP
    if skin: S(skin, q)
    else: T("PAINT", q, col, o)
    T("PAINT", q, mul(col, .55), -o)
    if val: S(val, w.r(a, b, low_ - vh, low_, proj))
    else: w.q("PAINT", a, b, low_ - vh, low_, proj, vcol or col)
    w.q("PAINT", a, b, low_ - vh, low_, proj - .015, mul(col, .5), back=True)
    for u, s in ((a, -w.u), (b, w.u)):
        t = [w.p(u, low_ - vh, proj), w.p(u, low_, proj), w.p(u, top, d0), w.p(u, low_ - vh * .2, d0)]; T("PAINT", t, mul(col, .85), s); T("PAINT", t, mul(col, .5), -s)


def board(w, reg, a, b, v0, v1, d=.05, col=BLACK, back=0.0):
    """Flat sign board on a wall."""
    w.b("PAINT", a - .03, b + .03, v0 - .03, v1 + .03, back, d, col, bottom=True); S(reg, w.r(a, b, v0, v1, d + .006))


def fq(name, w, pts, y, col=WHITE, up=True):
    """Level polygon given as (u, d) on wall w."""
    T(name, [w.p(u, y, d) for u, d in pts], col, UP if up else -UP)


def fmark(w, u0, u1, d0, d1, y, t=.30):
    mark("FLOOR", w.p((u0 + u1) / 2, y - t / 2, (d0 + d1) / 2), np.c_[w.u, UP, w.n], (u1 - u0, t, d1 - d0))


def wbox(name, w, u0, u1, v0, v1, d0, d1, col=WHITE, skip="b", prop=False):
    """Box in wall coordinates; with prop it also gets a collider."""
    R_ = np.c_[w.u, UP, w.n]; c = w.p((u0 + u1) / 2, (v0 + v1) / 2, (d0 + d1) / 2); s = (u1 - u0, v1 - v0, d1 - d0); box(name, c, s, col, skip=skip, R=R_)
    if prop: mark("PROP", c, R_, s)


def wcounter(w, u0, u1, d, y, h=1.0, dep=.6, front="WALNUT", col=WAL, top=OFFWHITE):
    """Serving counter facing the street, front at plane d."""
    wbox(front, w, u0, u1, y, y + h, d - dep, d, col, "bnt", True); wbox("PAINT", w, u0 - .04, u1 + .04, y + h, y + h + .05, d - dep - .04, d + .05, top, "bn")


def lamp(w, u, d, v, top, col=BLACK, r=.17, sw="warm"):
    """Pendant: cord, shade and a glowing underside."""
    x, y, z = w.p(u, v, d); tube("PAINT", (x, y + .14, z), (x, top, z), .008, .008, 3, BLACK)
    if col is None: tube("PAINT", (x, y, z), (x, y + .16, z), r, .05, 6, sw=sw); E(sw, [(x + r * math.cos(a), y, z + r * math.sin(a)) for a in np.arange(6) * math.pi / 3], -UP); return
    tube("PAINT", (x, y, z), (x, y + .16, z), r, .05, 6, col); E(sw, [(x + r * .85 * math.cos(a), y + .012, z + r * .85 * math.sin(a)) for a in np.arange(6) * math.pi / 3], -UP)


def wtable(w, u, d, y, r=.33, col=WAL, h=.74, n=7): x, _, z = w.p(u, 0, d); table(x, z, y, r, col, h, n)


def stool(x, z, y, h=.74, col=EGGYD, s=.15):
    """Square metal cafe stool with splayed legs."""
    box("PAINT", (x, y + h - .02, z), (2 * s, .04, 2 * s), col)
    for a in (-1, 1):
        for b in (-1, 1): tube("PAINT", (x + a * s * 1.35, y, z + b * s * 1.35), (x + a * s * .85, y + h - .04, z + b * s * .85), .018, .018, 3, col)
    mark("PROP", (x, y + h / 2, z), None, (.36, h, .36))


def hightop(x, z, y, h=1.05, r=.30, col=EGGYD):
    """Tall yellow table on four legs, as outside the Fried Egg."""
    tube("PAINT", (x, y + h - .05, z), (x, y + h, z), r, r, 9, col, True)
    for a in (-1, 1):
        for b in (-1, 1): tube("PAINT", (x + a * r * .85, y, z + b * r * .85), (x + a * r * .5, y + h - .05, z + b * r * .5), .03, .03, 3, col)
    mark("PROP", (x, y + h / 2, z), None, (2 * r, h, 2 * r))


# ------------------------------------------------------------------------------------------------ parametric shop front
def mids(a, b, pane):
    n = max(1, round((b - a) / pane)); return [a + (b - a) * k / n for k in range(1, n)]


def street_wall(p0, p1, lo, mat, col=WHITE):
    """Wall that collects its openings first and is skinned once, by face()."""
    w = Wall(p0, p1); w.lo, w.mat, w.col, w.holes = lo, mat, col, []; return w


def face(w, top, zones=None, rd=.12, d=0.0):
    """Skin with all openings cut, and their reveals. zones: (u0, u1, material, colour) where the paint changes."""
    for a, b, m, c in zones or [(0, w.L, w.mat, w.col)]: w.skin(m, a, b, w.lo, top, [(max(h[0], a), min(h[1], b), h[2], h[3]) for h in w.holes if h[0] < b and h[1] > a], d, c)
    for h in w.holes:
        m, c = next(((m, c) for a, b, m, c in zones or () if a <= (h[0] + h[1]) / 2 <= b), (w.mat, w.col)); w.reveal(m, h, rd, c, sill=h[2] > w.lo + .05)


def seg(q, a, b, lo, sill, top, d, pane, col, bulk, t=.06):
    """One stretch of display glass on its bulkhead, closed and solid."""
    if b - a < .05: return
    if sill > lo + .02: q.q(bulk[0], a, b, lo, sill, d, bulk[1]); q.q("PLASTER", a, b, lo, sill, d - .05, OFFWHITE, back=True); T("PAINT", [q.p(a, sill, d), q.p(b, sill, d), q.p(b, sill, d - .28), q.p(a, sill, d - .28)], mul(OFFWHITE, .8), UP, q.u)
    if b - a > .2: frame(q, (a, b, sill, top), d, mids(a, b, pane), (), col, t)
    else: q.q("PAINT", a, b, sill, top, d, col)
    solid(q, a, b, lo - .2, top, d - .10, d + .03)


def store(w, u0, u1, fl, head, col, bulk, pic=None, door=None, rec=0.0, splay=0.0, side=0.0, sill=.5, tr=None, nt=4, pane=1.5, dh=2.2, leafc=None, shut=False, deep=5.4, rx=None, sides="lr", flo="FLOORW", fc=WHITE, wc=OFFWHITE, lead=None, beam=None, slats=False, name=None):
    """Shop front in one opening of wall w: bulkheads, display glass, recessed or flush entrance, transom lights and the lit room behind.
    Heights are above floor fl. door: (u0, u1) of the leaf. splay: how far the recess widens toward the street. rx: room extent along u."""
    lo, dp, top = w.lo, -.12, fl + (tr or head); w.holes.append((u0, u1, lo, fl + head)); ia = ib = ra = rb = None
    if door:
        a, b = door; ia, ib = a - side, b + side; ra, rb = ia - splay, ib + splay; zd = -rec if rec > .2 else dp; seg(w, u0, ra, lo, fl + sill, top, dp, pane, col, bulk); seg(w, rb, u1, lo, fl + sill, top, dp, pane, col, bulk)
        if rec > .2:
            for s in (Wall(w.xz(ra, dp), w.xz(ia, -rec)), Wall(w.xz(ib, -rec), w.xz(rb, dp))): seg(s, 0, s.L, lo, fl + sill, top, 0, 9, col, bulk)
            fq("PAINT", w, [(ra, dp), (rb, dp), (ib, -rec), (ia, -rec)], top, mul(col, .9), False)
            at = lambda u, d, y: V(w.xz(u, d)[0], y, w.xz(u, d)[1]); P = [at(ra, 0, walk(*w.xz(ra)) + .012), at(rb, 0, walk(*w.xz(rb)) + .012), at(ib, -rec, fl), at(ia, -rec, fl)]; T("FLAG", P, mul(WHITE, .9), UP); slab4("FLOOR", *P, lap=.06)
        else: fq("FLAG", w, [(a, 0), (b, 0), (b, zd), (a, zd)], fl, mul(WHITE, .9)); fmark(w, a, b, zd - .05, 0, fl)
        frame(w, (ia, ib, fl, top), zd, [a, b] if side else (), (fl + dh,) if top - fl - dh > .15 else (), col, door=(a + (0 if side else .06), b - (0 if side else .06), min(fl + dh, top - .07)), both=not shut)
        if shut: frame(w, (a + .05, b - .05, fl, fl + dh), zd - .02, (), (fl + .75,), leafc or col, .13); solid(w, a, b, fl - .2, fl + dh, zd - .1, zd + .02)
        else: leaf(w, a + .08, zd, b - a - .14, fl, leafc or col, hgt=dh - .06); DOORS.append((name or pic, w, (a + b) / 2 + .03, fl, max(rec, .12) + 1.5))
        for p, q in ((ia, a), (b, ib)):
            if q - p > .05: solid(w, p, q, fl - .2, top, zd - .1, zd + .03)
        if top > fl + dh + .05: solid(w, a, b, fl + dh, top, zd - .1, zd + .03)
    else: seg(w, u0, u1, lo, fl + sill, top, dp, pane, col, bulk)
    if tr:
        w.b("PAINT", u0, u1, top - .02, top + .12, dp, dp + .08, beam or col, ends=False, bottom=True); solid(w, u0, u1, top, fl + head, dp - .1, dp + .03)
        if slats: w.q("LOUVER", u0, u1, top + .12, fl + head, dp + .01, BLACK)
        else:
            us = [u0 + (u1 - u0) * k / nt for k in range(nt + 1)]; frame(w, (u0, u1, top + .12, fl + head), dp, us[1:-1], (), col, .055)
            for i, (p, q) in enumerate(zip(us, us[1:])) if lead else (): S("LEADN" if i % 2 == lead - 1 else "LEAD", w.r(p + .03, q - .03, top + .17, fl + head - .05, dp - .012))
    if pic is None: return
    r0, r1 = rx or (u0 - .2, u1 + .2); ce = fl + head + .05; cut = bool(door) and rec > .2; z = -rec if cut else dp
    if cut:
        for p in ([(r0, dp), (ra, dp), (ia, -rec), (r0, -rec)], [(rb, dp), (r1, dp), (r1, -rec), (ib, -rec)]): fq(flo, w, p, fl, fc)
        fmark(w, r0, ra, -rec, dp, fl); fmark(w, rb, r1, -rec, dp, fl)
    fq(flo, w, [(r0, z), (r1, z), (r1, -deep), (r0, -deep)], fl, fc); fmark(w, r0, r1, -deep, z, fl); fq("PLASTER", w, [(r0, dp), (r1, dp), (r1, -deep), (r0, -deep)], ce, OFFWHITE, False)
    k = Wall(w.xz(r0, -deep), w.xz(r1, -deep)); S(pic, k.r(0, k.L, fl, ce)); solid(k, 0, k.L, fl - .2, ce, -.2, .02)
    for s, q in (("l", Wall(w.xz(r0, dp), w.xz(r0, -deep))), ("r", Wall(w.xz(r1, -deep), w.xz(r1, dp)))):
        if s in sides: q.q("PLASTER", 0, q.L, fl, ce, 0, wc); solid(q, 0, q.L, fl - .2, ce, -.12, .01)


def windows(w, cs, v0, v1, wd=1.0, k=0, col=DGREY, us=False, dep=.14, reg=None, sill=None):
    """Row of one-over-one sashes, centred at cs; the wall keeps the openings for face()."""
    for i, c in enumerate(cs):
        h = (c - wd / 2, c + wd / 2, v0, v1); w.holes.append(h); frame(w, h, -dep, (c,) if us else (), ((v0 + v1) / 2,), col, .07, "HW_GlassTint"); S(reg or ("BLIND", "APT0", "APT2", "BLIND", "APT1", "APT3")[(i * 5 + k) % 6], w.r(c - wd / 2 - .1, c + wd / 2 + .1, v0 - .05, v1 + .05, -dep - .25))
        if sill: w.b("CONCRETE", c - wd / 2 - .06, c + wd / 2 + .06, v0 - .10, v0, 0, .07, sill, ends=False)


def plain(p0, p1, lo, top, mat, col, roof=None, cap=CHAR, t=.25, bc=OFFWHITE, e0=0, e1=0):
    """Blank outer wall with its coping and collider."""
    w = Wall(p0, p1); w.q(mat, 0, w.L, lo, top, 0, col); solid(w, 0, w.L, lo, top, -.25, .02)
    if roof: coping(w, top, t, cap, e0, e1, roof, bc)
    return w


def roof(q, y, mat="MEMB", col=WHITE, e=.02): flat(mat, q[0] + e, q[1] - e, q[2] + e, q[3] - e, y, col); floor_mark(q[0], q[1], q[2], q[3], y)


def barrels(w, u0, u1, lo, hi, step=.58, r=.10, col=WHITE):
    """Clay tile slope from lo = (d, v) up to hi, with real barrel rows so the eave line is scalloped."""
    (d0, v0), (d1, v1) = lo, hi; T("CLAY", [w.p(u0, v0, d0), w.p(u1, v0, d0), w.p(u1, v1, d1), w.p(u0, v1, d1)], mul(col, .8), axis=w.u); n = max(1, round((u1 - u0) / step)); o = unit(w.n * (v1 - v0) + UP * (d0 - d1))
    for i in range(n):
        u = u0 + (u1 - u0) * (i + .5) / n; c = col if i % 3 else mul(col, .86); A = [w.p(u + r * s, v0, d0 + .05) + o * h for s, h in ((-1, .0), (-.5, r), (.5, r), (1, .0))]; Z = [w.p(u + r * s, v1, d1) + o * h for s, h in ((-1, .0), (-.5, r), (.5, r), (1, .0))]
        for j, s in enumerate((-w.u + o, o, w.u + o)): T("CLAY", [A[j], A[j + 1], Z[j + 1], Z[j]], c, s, axis=w.u)
        T("PAINT", A, mul(TERRA, .45), w.n)
    w.q("PAINT", u0, u1, v0 - .14, v0, d0, BLACK); T("PAINT", [w.p(u0, v0 - .14, d0), w.p(u1, v0 - .14, d0), w.p(u1, v0 - .14, 0), w.p(u0, v0 - .14, 0)], MAROON, -UP, w.u)
    for u, o in ((u0, -w.u), (u1, w.u)): T("PAINT", [w.p(u, v0 - .14, d0), w.p(u, v0, d0), w.p(u, v1, d1), w.p(u, v0 - .14, d1)], MAROON, o)


DOORS = []                                              # (name, wall, u, floor, how far to walk in), filled by store()

# ------------------------------------------------------------------------------------------------ 3525-3541: the Douglas Building, 1929
DS, DW = street_wall((D[0], D[3]), (D[1], D[3]), FD - .40, "BRICK"), street_wall((D[0], D[2]), (D[0], D[3]), FD - .40, "BRICK")
D_WIN = [1.64, 3.37, 5.03, 6.69, 9.26, 11.07, 17.35, 19.08, 21.83, 23.37, 25.80, 27.40, 28.97]                            # measured on the 1988 photograph
DP0, DP1 = 12.10, 16.35                                 # the projecting entrance bay


def build_douglas():
    global OBJ
    OBJ = "HawWaffle_Douglas"; w = DS; L = w.L; G_ = (CHAR, ("PAINT", CHAR)); kw = dict(tr=2.55, sill=.55, pane=1.7)
    store(w, .45, 7.50, FD, 3.35, *G_, "METRO", (3.55, 4.50), 1.10, .45, sides="r", rx=(.25, 7.75), nt=6, leafc=BLACK, name="Metro Boutique", **kw)
    store(w, 8.15, 11.75, FD, 3.35, *G_, "TWILL", (9.50, 10.45), .95, .35, nt=3, leafc=BLACK, rx=(7.85, 11.95), name="Douglas west shop", **kw)
    store(w, 16.65, 20.25, FD, 3.35, *G_, "OPTIC", (17.95, 18.90), .95, .35, nt=3, leafc=BLACK, rx=(16.5, 20.45), name="Reynolds Optical", **kw)
    store(w, 20.85, 24.30, FD, 3.35, *G_, "TWILL", (22.95, 23.90), .95, .25, nt=3, leafc=BLACK, rx=(20.6, 24.5), name="Twill", **kw)
    store(w, 24.95, 29.95, FD, 3.35, *G_, "TLE", (26.95, 27.90), 1.10, .45, nt=5, leafc=REDP, rx=(24.7, 30.1), name="Tender Loving Empire", **kw)
    store(w, 12.85, 15.60, FD, 2.95, CHAR, ("PAINT", CHAR), "APT0", (13.75, 14.70), .90, 0, .62, sill=.5, leafc=CREAM, shut=True, deep=3.0)
    windows(w, D_WIN, FD + 5.20, FD + 6.62, 1.0, 0, DGREY); w.skin(w.mat, 0, L, w.lo, FD + 7.78, w.holes)
    for h in w.holes: w.reveal("BRICK", h, .12, WHITE, sill=h[2] > FD)
    for c in D_WIN: w.b("CONCRETE", c - .54, c + .54, FD + 6.88, FD + 7.24, 0, .04, GREYST)
    for a, b in ((0, .45), (7.50, 8.15), (11.75, 12.10), (16.35, 16.65), (20.25, 20.85), (24.30, 24.95), (29.95, L)):       # raised brick pilasters with small concrete capitals
        w.b("BRICK", a, b, w.lo, FD + 3.30, 0, .07, top=False); w.b("CONCRETE", a - .03, b + .03, FD + 3.30, FD + 3.48, 0, .11, GREYST); solid(w, a, b, Y_SKIRT, FD + 3.4, -.25, .07)
    w.run("PAINT", [(.03, FD + 3.50), (.06, FD + 3.50), (.06, FD + 4.36), (.34, FD + 4.46), (.34, FD + 4.66), (0, FD + 4.74)], 1, 0, CHAR)
    for i in range(28):
        u = .45 + 1.09 * i
        if not DP0 - .1 < u < DP1 + .1: w.b("PAINT", u - .07, u + .07, FD + 4.17, FD + 4.42, .06, .28, GREYST, top=False)
    for a, b in ((0, DP0), (DP1, L)):                   # modest cornice and the dark painted parapet
        q = Wall(w.xz(a), w.xz(b)); q.run("PAINT", [(0, FD + 7.68), (.16, FD + 7.76), (.16, FD + 7.88), (.02, FD + 7.92)], 1 if a == 0 else 0, 0, BLACK); q.q("PAINT", 0, q.L, FD + 7.90, D_TOP, .012, SLATE); coping(q, D_TOP, .28, BLACK, 1 if a == 0 else 0, 0, D_ROOF)
    solid(w, 0, L, FD + 3.35, D_TOP, -.25, .05); solid(w, 12.1, 12.85, Y_SKIRT, FD + 3.4, -.25, .14); solid(w, 15.6, 16.35, Y_SKIRT, FD + 3.4, -.25, .14)
    # entrance bay: quoins, lunette, pedimented parapet
    p = Wall(w.xz(DP0, .13), w.xz(DP1, .13)); l = p.L; m = l / 2; h = (m - 1.02, m + 1.02, FD + 5.20, FD + 6.62); hg = (.75, l - .75, w.lo, FD + 2.95); p.skin("BRICK", 0, l, w.lo, FD + 8.55, [h, hg]); p.reveal("BRICK", h, .2); p.reveal("BRICK", hg, .14, sill=False)
    frame(p, h, -.14, (m,), (FD + 5.9,), DGREY, .07, "HW_GlassTint"); S("APT2", p.r(m - 1.1, m + 1.1, FD + 5.15, FD + 6.7, -.5)); arc = [math.pi * k / 10 for k in range(11)]; T("CONCRETE", [p.p(m + 1.05 * math.cos(t), FD + 6.66 + 1.05 * math.sin(t), .015) for t in arc], srgb(176, 170, 160), p.n)
    pts = lambda r, t, c=FD + 6.66: (m + r * math.cos(t), c + r * math.sin(t))
    for a, b in zip(arc, arc[1:]): T("BRICK", [p.p(*pts(1.06, a), .05), p.p(*pts(1.34, a + .02), .05), p.p(*pts(1.34, b - .02), .05), p.p(*pts(1.06, b), .05)], (1.2, 1.1, 1.1, 1), p.n)
    T("BRICK", [p.p(m + .22 * s, FD + 7.15 + .22 * t, .03) for s, t in ((0, -1), (1, 0), (0, 1), (-1, 0))], (.8, .75, .75, 1), p.n)
    for k in range(13):                                 # sunburst brickwork over the flat-arched doorway
        t = math.pi * (.16 + .68 * k / 12); e = .09; T("BRICK", [p.p(m + x * 1.25, FD + 2.45 + y, .03) for x, y in ((1.02 * math.cos(t - e / 2), .5 + .15 * math.sin(t)), (1.5 * math.cos(t - e / 2), .55 + .62 * math.sin(t)), (1.5 * math.cos(t + e / 2), .55 + .62 * math.sin(t + e / 2)), (1.02 * math.cos(t + e / 2), .5 + .15 * math.sin(t)))], (1.15, 1.0, 1.0, 1), p.n)
    board(p, "DOUG", .75, l - .75, FD + 3.82, FD + 4.22, .05, GREYST)
    for k in range(9):
        y = FD + 4.85 + .40 * k; d = .30 if k % 2 else .18
        for a, b in ((0, d), (l - d, l)): p.q("CONCRETE", a, b, y, y + .24, .025, GREYST)
    G_P = [(0, 8.55), (l, 8.55), (l, 8.72), (l - .5, 8.80), (m, D_TOP - FD + .95), (.5, 8.80), (0, 8.72)]; T("BRICK", [p.p(u, FD + v, 0) for u, v in G_P], WHITE, p.n); T("STUCCO", [p.p(u, FD + v, -.45) for u, v in [(0, 7.7), (l, 7.7)] + G_P[2:]], OFFWHITE, -p.n)
    for (a, va), (b, vb) in zip(G_P[2:], G_P[3:]): T("PAINT", [p.p(a, FD + va + .05, .07), p.p(b, FD + vb + .05, .07), p.p(b, FD + vb + .05, -.48), p.p(a, FD + va + .05, -.48)], BLACK, UP, p.u); T("PAINT", [p.p(a, FD + va - .09, .07), p.p(a, FD + va + .05, .07), p.p(b, FD + vb + .05, .07), p.p(b, FD + vb - .09, .07)], CHAR, p.n)
    for u, o in ((0, -p.u), (l, p.u)): T("BRICK", [p.p(u, FD + 4.7, 0), p.p(u, FD + 4.7, -.45), p.p(u, FD + 8.75, -.45), p.p(u, FD + 8.75, 0)], WHITE, o); T("BRICK", [p.p(u, w.lo, 0), p.p(u, w.lo, -.14), p.p(u, FD + 3.5, -.14), p.p(u, FD + 3.5, 0)], WHITE, o)
    # 35th Ave: the corner window, the closed wine shop under its rusty awning, a painted shop front between
    v = DW; fw = walk(D[0], -190.5); hd = 3.80 - (fw - FD)
    v.holes.append((19.30, 23.85, FD - .40, FD + 3.35)); seg(v, 19.30, 23.85, FD - .40, FD + .55, FD + 3.35, -.12, 1.6, CHAR, ("PAINT", CHAR))
    v.holes.append((.40, 4.40, fw, FD + 3.60)); seg(v, .40, 4.40, fw, fw + .45, FD + 3.60, -.12, 1.4, BLACK, ("PAINT", BLACK)); S("WINE", v.r(.3, 4.5, fw + .3, FD + 3.6, -1.0)); S("CLOSED", v.r(2.9, 3.7, fw + 1.5, fw + 1.9, -.10)); S("PO6", v.r(1.8, 2.5, fw + .9, fw + 1.75, -.10))
    awning(v, .30, 4.50, FD + 3.75, FD + 2.95, .85, srgb(150, 140, 60), "AW1430", .28, "CORRG")
    fd2 = walk(D[0], -184.6); v.holes.append((5.05, 10.0, fd2 - .1, FD + 3.60)); seg(v, 5.05, 7.45, fd2 - .1, fd2 + .5, FD + 3.60, -.12, 1.2, DGREY, ("PAINT", DGREY)); seg(v, 8.55, 10.0, fd2 - .1, fd2 + .5, FD + 3.60, -.12, 2, DGREY, ("PAINT", DGREY)); S("RACKB", v.r(5.0, 10.05, fd2, FD + 3.65, -1.3))
    frame(v, (7.45, 8.55, fd2, FD + 3.60), -.14, (), (fd2 + .8, fd2 + 2.2), DGREY, .11); solid(v, 7.45, 8.55, fd2 - .1, FD + 3.6, -.25, 0)
    windows(v, [1.3, 3.8, 5.7, 8.1, 10.6, 13.2, 15.8, 18.4, 21.0, 23.0], FD + 5.20, FD + 6.62, 1.0, 2, DGREY); face(v, FD + 7.78)
    for c in (1.3, 3.8, 5.7, 8.1, 10.6, 13.2, 15.8, 18.4, 21.0, 23.0): v.b("CONCRETE", c - .54, c + .54, FD + 6.88, FD + 7.18, 0, .04, GREYST, ends=False)
    v.run("PAINT", [(0, FD + 7.68), (.16, FD + 7.76), (.16, FD + 7.88), (.02, FD + 7.92)], 0, 1, BLACK); v.q("PAINT", 0, v.L, FD + 7.90, D_TOP, .012, SLATE); coping(v, D_TOP, .28, BLACK, 1, 1, D_ROOF); solid(v, 0, v.L, Y_SKIRT, D_TOP, -.25, .02); v.q("BRICK", 0, v.L, FD + 3.62, FD + 3.84, .03, (1.15, 1.0, 1.0, 1)); v.b("METAL", 9.1, 9.5, FD + 4.0, FD + 4.3, 0, .2, GALV)
    # the other sides: two-storey L, single-storey kitchen behind, and the small brick annex on 35th
    xm, zb = -438.0, -186.45; lo = FD - .4; PG = ("PBRICK", srgb(112, 114, 120)); plain((D[1], D[3]), (D[1], zb), FE + 3.5, D_TOP, *PG, D_ROOF, BLACK); nr = plain((D[1], zb), (xm, zb), lo, D_TOP, "BRICK", mul(WHITE, .9), D_ROOF, BLACK); plain((xm, zb), (xm, D[2]), lo, D_TOP, "BRICK", mul(WHITE, .9), D_ROOF, BLACK); plain((xm, D[2]), (D[0], D[2]), lo, D_TOP, "BRICK", mul(WHITE, .9), D_ROOF, BLACK)
    for a in (3.0, 7.0, 11.0): S("BLIND", nr.r(a, a + 1, FD + 5.2, FD + 6.6, .012))
    roof((D[0], xm, D[2], D[3]), D_ROOF); roof((xm, D[1], zb, D[3]), D_ROOF); low = FD + 4.45; roof((xm, D[1], -196.0, zb), low - .3)
    for a, b in (((D[1], zb), (D[1], -196.0)), ((D[1], -196.0), (xm, -196.0)), ((xm, -196.0), (xm, D[2]))): plain(a, b, lo, low, "PBRICK", srgb(176, 172, 164), low - .3, GALV)
    an = (D[0], xm, -196.84, D[2]); at = FD + 5.0; roof(an, at - .3, "ROLL"); q = street_wall((an[0], an[2]), (an[0], an[3]), FD + .2, "BRICK"); q.holes.append((.55, 3.35, FD + .45, FD + 3.4)); q.q("PAINT", .55, 3.35, FD + .45, FD + 3.4, -.5, BLACK); S("LACE", q.r(1.5, 2.4, FD + 1.5, FD + 2.7, -.49)); face(q, at, rd=.5); coping(q, at, .25, BLACK, 0, 0, at - .3); solid(q, 0, q.L, Y_SKIRT, at, -.6, .02); plain((xm, an[2]), (an[0], an[2]), FD + .2, at, "BRICK", mul(WHITE, .85), at - .3, BLACK)
    for x, z, a, b, h in ((-449.5, -179.5, .9, 1.9, .5), (-435.3, -174.5, 2.0, 4.0, .45), (-432.6, -178.0, 1.1, 1.9, .6)): vent(x, z, D_ROOF - .1, a, b, h, srgb(96, 98, 100))                                                    # skylight, hatches and plant off the ortho
    vent(-429.5, -189.7, low - .35, 2.0, 1.5, 1.0, GALV, True); vent(-423.8, -176.2, D_ROOF, 2.2, 1.2, 1.1, GALV); tube("METAL", (-423.2, D_ROOF + .6, -176.8), (-422.9, D_ROOF + .6, -180.2), .28, .28, 6, GALV)
    for x, z in ((-445.9, -188.0), (-442.5, -181.9), (-434.9, -182.2), (-428.3, -182.2), (-444.1, -173.5), (-429.0, -173.4)): pipe(x, z, D_ROOF)
    box("BRICK", (D[0] + 1.0, D_TOP + .3, D[2] + .9), (.8, 1.4, .8), mul(WHITE, .9)); skirt(rect(D), FD - .22); skirt(rect((xm, D[1], -196.0, zb)), FD + 1.0); skirt(rect(an), FD + .75)
    OBJ = "HawWaffle_Signage"
    for r, a, b in (("METROS", 1.3, 6.7), ("REYN", 16.9, 20.0), ("TWILLS", 21.1, 24.0), ("TLES", 25.2, 29.7)): h_ = (b - a) * SREG[r][3] / SREG[r][2]; board(w, r, a, b, FD + 3.93 - h_ / 2, FD + 3.93 + h_ / 2, .09, CHAR, .06)
    S("N3541", w.r(27.1, 27.7, FD + 2.28, FD + 2.52, -1.085)); S("OPEN", w.r(25.4, 26.0, FD + 1.9, FD + 2.2, -.16)); S("AF3", [q.p(-.02, FD + 2.7, .1), q.p(-.02, FD + 2.7, .8), q.p(-.02, FD + 3.7, .8), q.p(-.02, FD + 3.7, .1)][::-1])
    OBJ = "HawWaffle_Interior"
    for u in (2.2, 5.9): wcounter(w, u - .9, u + .9, -2.9, FD, 1.0, .6, col=OFFWHITE)
    wcounter(w, 18.6, 20.2, -3.4, FD, 1.0); wcounter(w, 28.3, 29.9, -3.6, FD, 1.0, col=OAK); wcounter(w, 8.1, 9.6, -3.6, FD, 1.0); wcounter(w, 20.8, 22.4, -3.6, FD, 1.0)
    for u in (1.6, 6.3, 10.9, 19.6, 21.6, 25.8, 28.9): lamp(w, u, -1.7, FD + 2.55, FD + 3.4, OFFWHITE)


# ------------------------------------------------------------------------------------------------ 3545-3553: ramen, Fried Egg I'm In Love, Wok Dong Kimbap
ES = street_wall((EG[0], EG[3]), (EG[1], EG[3]), FE - .40, "PBRICK"); E1, E2 = 5.35, 11.62


def build_egg():
    global OBJ
    OBJ = "HawWaffle_FriedEgg"; w = ES; L = w.L; YB = ("PBRICK", EGGY)
    store(w, .40, 4.75, FE, 2.85, BLACK, ("PAINT", BLACK), "RAMEN", (3.55, 4.50), .0, sill=.55, leafc=RED, pane=1.6, rx=(.2, 5.2), name="ramen shop", flo="FLOORC")
    store(w, 5.72, 11.28, FE, 2.72, ALU, YB, "EGGK", (8.07, 9.07), .0, sill=.42, pane=1.06, leafc=ALU, dh=2.18, rx=(5.5, 11.5), name="Fried Egg I'm In Love", flo="FLOORC", fc=srgb(206, 200, 190), wc=srgb(246, 236, 200))
    store(w, 12.02, 15.15, FE, 2.62, BLACK, ("PBRICK", OFFWHITE), "KIMBAP", (12.12, 13.07), .0, sill=.78, leafc=BLACK, pane=2, rx=(11.8, 15.3), name="Wok Dong Kimbap")
    face(w, E_TOP - .30, [(0, E1, "PBRICK", BLACK), (E1, E2, *YB), (E2, L, "PBRICK", OFFWHITE)])
    for a, b, c in ((0, E1, BLACK), (E1, E2, EGGY), (E2, L, OFFWHITE)): q = Wall(w.xz(a), w.xz(b)); q.run("PAINT", [(0, E_TOP - .52), (.05, E_TOP - .50), (.05, E_TOP - .28), (.11, E_TOP - .22), (.11, E_TOP), (-.3, E_TOP)], 0, 0, c)
    w.q("STUCCO", 0, L, E_ROOF, E_TOP, -.3, OFFWHITE, back=True); solid(w, 0, L, FE + 2.72, E_TOP, -.3, .05)
    for a, b in ((0, .40), (4.75, 5.72), (11.28, 12.02), (15.15, L)): solid(w, a, b, Y_SKIRT, FE + 2.8, -.3, .03)
    awning(w, .15, 4.95, FE + 3.62, FE + 2.90, 1.0, srgb(44, 46, 46), None, .30, "PEEL"); awning(w, 5.28, 11.42, FE + 3.72, FE + 2.98, 1.05, BLACK, "AWEGG", 6.14 / 16); awning(w, 11.98, L - .08, FE + 3.66, FE + 2.96, 1.0, BLACK, "AWWOK", .34)
    for i in range(3): S("RAZOR", w.r(L * i / 3, L * (i + 1) / 3, E_TOP - .02, E_TOP + .52, -.12))
    # rest of the block
    lo = FE - .4; plain((EG[1], -191.8), (EG[0], EG[2]), lo, E_TOP - .1, "PBRICK", srgb(186, 182, 174), E_ROOF, GALV); an = (-411.80, -407.05, -197.02, -191.80); at = FE + 3.3
    for a, b in (((an[1], an[3]), (an[1], an[2])), ((an[1], an[2]), (an[0], an[2])), ((an[0], an[2]), (an[0], an[3]))): plain(a, b, lo, at, "CORR", srgb(150, 156, 158))
    flat("CORR", an[0] - .1, an[1], an[2] - .1, an[3], at + .01, srgb(196, 200, 200)); floor_mark(*an, at); roof(EG, E_ROOF); skirt(rect(EG), FE - .24); skirt(rect(an), FE + 1.15)
    for x, z in ((-419.0, -184.6), (-413.75, -184.6), (-408.4, -184.4), (-419.0, -176.3), (-413.75, -176.7), (-408.4, -176.2)):                            # six pairs of brown skylights
        for s in (-.47, .47): box("METAL", (x + s, E_ROOF + .16, z), (.80, .36, 2.3 if abs(x + 413.75) > .1 else 2.7), srgb(132, 110, 94))
    vent(-417.5, -181.6, E_ROOF, 2.0, 1.4, .9, GALV, True); vent(-409.5, -173.0, E_ROOF, 1.9, 1.7, 1.0, GALV, True); vent(-416.2, -179.0, E_ROOF - .1, 3.6, .7, .5); tube("METAL", (-412.1, E_ROOF, -170.8), (-412.1, E_ROOF + 2.3, -170.8), .16, .16, 7, BLACK, True)
    eiffel(w, 13.45, -1.9, E_ROOF)
    OBJ = "HawWaffle_Signage"; u = 8.38; a, b, lo_, hi = u - 1.02, u + 1.02, E_TOP + .05, E_TOP + 1.325                # ribbon-and-egg roof sign on two posts
    S("EGG", w.r(a, b, lo_, hi, -.20)); S("EGG", [w.p(b, lo_, -.24), w.p(a, lo_, -.24), w.p(a, hi, -.24), w.p(b, hi, -.24)])
    for x in (u - .5, u + .5): tube("STEEL", w.p(x, E_ROOF, -.30), w.p(x, hi - .5, -.30), .03, .03, 4, BLACK); tube("STEEL", w.p(x, hi - .6, -.30), w.p(x, E_ROOF, -1.1), .02, .02, 3, BLACK)
    S("EGGD", w.r(6.05, 6.95, FE + 1.10, FE + 1.70, -.11)); S("EGGL", w.r(9.35, 10.0, FE + 1.2, FE + 1.77, -.11)); S("BLM", w.r(10.55, 11.15, FE + .62, FE + 1.14, -.11)); S("FRESH", w.r(9.45, 11.05, FE - .02, FE + .36, -.112)); S("SIZE", w.r(6.95, 7.65, FE + .02, FE + .36, -.112)); S("N3549", w.r(8.35, 8.79, FE + 2.28, FE + 2.60, -.11))
    S("KORE", w.r(13.35, 15.0, FE + 1.55, FE + 2.35, -.11)); S("WOKD", w.r(12.1, 13.3, FE + 2.66, FE + 2.90, .012)); S("OPEN", w.r(1.0, 1.7, FE + 1.35, FE + 1.7, -.11)); S("PO7", w.r(2.0, 2.6, FE + 1.1, FE + 1.9, -.11)); w.q("METAL", 12.25, 12.95, FE + .05, FE + .32, .004, GALV)
    for x, c in ((13.22, REDP), (15.1, REDP)): w.b("PAINT", x - .09, x + .09, FE + 1.35, FE + 2.5, 0, .03, c); w.q("PAINT", x - .09, x - .03, FE + 1.35, FE + 2.5, .035, SKYB)
    OBJ = "HawWaffle_Interior"; wcounter(w, 6.9, 11.1, -3.2, FE, 1.05, .6, "SUBWAY", WHITE, OAK); wcounter(w, .5, 3.0, -3.3, FE, 1.05); wcounter(w, 13.4, 15.1, -2.9, FE, 1.05)
    for x in (6.5, 7.5, 9.7, 10.7): lamp(w, x, -1.3, FE + 2.15, FE + 2.77, None, .09)
    for x in (1.6, 3.0, 13.8): lamp(w, x, -1.6, FE + 2.1, FE + 2.7, RED)
    wbox("WOOD", w, 9.4, 11.1, FE + .98, FE + 1.03, -.75, -.40, OAK); wtable(w, 2.1, -1.5, FE); wtable(w, 14.3, -1.5, FE)


def eiffel(w, u, d, y):
    """The little pink Eiffel Tower over 3553, left from its days as a French cafe."""
    lv = [(0, .80), (.75, .50), (1.35, .30), (3.05, .05)]; c = [(-1, -1), (1, -1), (1, 1), (-1, 1)]; at = lambda k, i: w.p(u + c[i][0] * lv[k][1], y + .12 + lv[k][0], d + c[i][1] * lv[k][1])
    for k in range(3):
        for i in range(4):
            tube("PAINT", at(k, i), at(k + 1, i), .045 - .01 * k, .035 - .01 * k, 3, EIFFEL); j = (i + 1) % 4; tube("PAINT", at(k + 1, i), at(k + 1, j), .025, .025, 3, EIFFEL)
            if k < 2: tube("PAINT", at(k, i), at(k + 1, j), .018, .018, 3, EIFFEL); tube("PAINT", at(k, j), at(k + 1, i), .018, .018, 3, EIFFEL)
            else: m = (at(2, i) * 2 + at(3, i)) / 3; n_ = (at(2, j) + at(3, j) * 2) / 3; tube("PAINT", at(2, i), (at(2, j) + at(3, j)) / 2, .014, .014, 3, EIFFEL)
    for v, h in ((.87, .56), (1.47, .36)): box("PAINT", w.p(u, y + v, d), (2 * h, .07, 2 * h), EIFFEL)
    tube("PAINT", w.p(u, y + 3.1, d), w.p(u, y + 3.6, d), .03, .0, 4, EIFFEL); mark("BOX", w.p(u, y + .8, d), None, (1.3, 1.6, 1.3))


# ------------------------------------------------------------------------------------------------ 3557: the bank
KS, KE = street_wall((K[0], K[3]), (K[1], K[3]), FK - .40, "BRICK", BANKB), street_wall((K[1], K[3]), (K[1], K[2]), FK - .40, "BRICK", BANKB)


def steel_canopy(w, a, b, v, proj, braces):
    w.b("STEEL", a, b, v, v + .20, 0, proj, SLATE, bottom=True); solid(w, a, b, v, v + .2, 0, proj)
    for u in braces: tube("WOOD", w.p(u, v - .95, .05), w.p(u, v, proj - .2), .07, .07, 4, srgb(140, 74, 48)); w.b("WOOD", u - .07, u + .07, v - 1.05, v, 0, .08, srgb(140, 74, 48), top=False)


def build_bank():
    global OBJ
    OBJ = "HawWaffle_Bank"; w = KS; L = w.L; CONC = ("CONCRETE", srgb(206, 198, 180))
    store(w, 8.20, 15.50, FK, 3.05, BLACK, CONC, "BANK", (8.48, 9.45), 1.25, 0, sill=.50, pane=1.45, dh=2.25, leafc=BLACK, rx=(7.9, 15.75), name="Umpqua Bank", flo="FLOORC", fc=srgb(190, 186, 178), wc=srgb(226, 222, 212))
    w.holes.append((2.62, 6.18, FK - .05, FK + 3.10)); w.q("PAINT", 2.62, 6.18, FK - .05, FK + .52, -.18, srgb(216, 206, 200)); w.q("PAINT", 2.62, 6.18, FK + 2.02, FK + 3.10, -.18, srgb(190, 176, 164)); S("ATM", w.r(2.62, 6.18, FK + .50, FK + 2.03, -.175)); wbox("PAINT", w, 3.55, 4.20, FK + .68, FK + 1.52, -.17, -.06, BLACK); S("OPEN", w.r(3.62, 4.13, FK + 1.05, FK + 1.35, -.052)); wbox("METAL", w, 4.72, 5.25, FK + .66, FK + 1.25, -.17, -.08, GALV)
    face(w, K_TOP, rd=.18); coping(w, K_TOP, .28, BLACK, 1, 1, K_ROOF)
    for v in (3.75, 4.55): w.b("BRICK", 0, L, FK + v, FK + v + .08, 0, .03, mul(BANKB, .92), ends=False)
    for a, b in ((0, 2.62), (6.18, 8.20), (15.50, L)): solid(w, a, b, Y_SKIRT, FK + 3.1, -.3, .03)
    solid(w, 2.62, 6.18, FK - .2, FK + 3.1, -.3, -.05); solid(w, 0, L, FK + 3.05, K_TOP, -.3, .03); steel_canopy(w, 2.45, 6.30, FK + 3.18, 1.10, (2.65, 6.10)); steel_canopy(w, 7.95, L + .35, FK + 3.18, 1.10, (8.10, 11.9, 15.75))
    e = KE; es = [(1.0, 4.6), (5.8, 9.4), (10.2, 13.0), (26.0, 28.5), (31.0, 33.5)]
    for i, (a, b) in enumerate(es): f0 = walk(*e.xz((a + b) / 2, .3)); e.holes.append((a, b, f0 + .55, FK + 3.05)); frame(e, (a, b, f0 + .55, FK + 3.05), -.14, mids(a, b, 1.3), (), BLACK, .07, "HW_GlassTint"); S("BANK", e.r(a - .1, b + .1, f0 + .4, FK + 3.1, -.9))
    a, b = 16.6, 19.8; f0 = walk(*e.xz(18.2, .3)); e.holes.append((a, b, f0, FK + 3.05)); frame(e, (a, b, f0, FK + 3.05), -.14, (17.4, 18.2, 19.0), (f0 + 2.2,), BLACK, .08, "HW_GlassTint"); S("BANK", e.r(a, b, f0, FK + 3.1, -.9))
    face(e, K_TOP, rd=.18); coping(e, K_TOP, .28, BLACK, 1, 1, K_ROOF); solid(e, 0, e.L, Y_SKIRT, K_TOP, -.3, .03)
    for a, b in es[:3]: e.b("STEEL", a - .15, b + .15, FK + 3.18, FK + 3.34, 0, .95, SLATE, bottom=True)
    e.b("STEEL", 13.9, 22.95, FK + 3.35, FK + 3.75, 0, 2.50, OFFWHITE, bottom=True); solid(e, 13.9, 22.95, FK + 3.35, FK + 3.75, 0, 2.5)                                                          # big white side canopy on posts
    for u in (14.2, 18.4, 22.65): x, z = e.xz(u, 2.3); y = walk(x, z); tube("STEEL", (x, y - .3, z), (x, FK + 3.35, z), .07, .07, 6, SLATE); mark("POLE", (x, y, z), None, (.16, 2.9, .16))
    plain((K[1], K[2]), (K[0], K[2]), FK - .4, K_TOP, "BRICK", BANKB, K_ROOF, BLACK); plain((K[0], K[2]), (K[0], K[3]), FK - .4, K_TOP, "BRICK", mul(BANKB, .9), K_ROOF, BLACK); roof(K, K_ROOF); skirt(rect(K), FK - .22)
    q = [(K[1], K[2] - .02), (K[1], K[3])]; e.q("CONCRETE", 12.0, e.L, FK - .3, FK + 1.25, .012, srgb(200, 194, 180))
    for x, z, a, b, h in ((-399.5, -204.8, 1.6, 1.7, .9), (-401.2, -195.0, 2.0, 2.6, .7), (-400.0, -179.7, 1.5, 1.7, .9), (-395.8, -177.8, 1.1, 1.3, .7)): vent(x, z, K_ROOF, a, b, h, srgb(190, 186, 176), a > 1.4)
    for x, z in ((-402.1, -207.0), (-393.2, -189.0), (-404.0, -172.5)): pipe(x, z, K_ROOF)
    OBJ = "HawWaffle_Signage"
    for k in range(2): v = FK + 3.72 + .40 * k; c = 9.30; E("teal", [w.p(c - .40, v, .10), w.p(c, v + .34, .10), w.p(c, v + .66, .10), w.p(c - .40, v + .32, .10)], w.n); E("teal", [w.p(c, v + .34, .10), w.p(c + .40, v, .10), w.p(c + .40, v + .32, .10), w.p(c, v + .66, .10)], w.n)
    word(w, "UMPQUA BANK", 0, FK + 3.93, .44, "white", CHAR, .09, .03, "hum", 3, .05, left=10.0, tol=.024)
    tube("STEEL", w.p(8.9, FK + 4.86, .22), w.p(15.3, FK + 4.86, .22), .025, .025, 4, BLACK); [tube("STEEL", w.p(u, FK + 4.86, 0), w.p(u, FK + 4.86, .36), .03, .05, 5, BLACK, True) for u in (9.3, 11.3, 13.3, 15.2)]
    S("N3557", w.r(8.68, 9.24, FK + 2.36, FK + 2.72, -1.235))
    OBJ = "HawWaffle_Interior"; wcounter(w, 10.6, 14.6, -4.2, FK, 1.1, .6, col=OAK); [lamp(w, 9.0 + 1.5 * i, -2.2, FK + 2.45, FK + 3.1, None, .15) for i in range(5)]; wbox("PAINT", w, 11.0, 12.6, FK, FK + .45, -2.0, -1.3, TEAL, "b", True)


# ------------------------------------------------------------------------------------------------ 3556: grey two-storey corner at 35th Place
CN, CW = street_wall((C[1], C[2]), (C[0], C[2]), FC - .40, "LAP", TAUPE), street_wall((C[0], C[2]), (C[0], C[3]), FC - .40, "LAP", TAUPE)


def oriel(w, u0, u1, k):
    """Shallow bay window with panelled apron and a hipped shingle roof."""
    v0, v1, d = FC + 4.15, FC + 6.45, .55; q = Wall(w.xz(u0, d), w.xz(u1, d)); L = q.L; h = (.55, L - .55, FC + 4.85, FC + 6.20); q.skin("LAP", 0, L, v0, v1, [h], 0, TAUPE); q.reveal("PAINT", h, .08, SLATE); frame(q, h, -.08, (L / 2,), (FC + 5.5,), SLATE, .09, "HW_GlassTint"); S("BLIND", q.r(.45, L - .45, h[2] - .05, h[3] + .05, -.35))
    for a, b in ((.6, L / 2 - .06), (L / 2 + .06, L - .6)): q.q("PAINT", a, b, FC + 4.38, FC + 4.66, .012, SLATE); q.q("PAINT", a + .05, b - .05, FC + 4.43, FC + 4.61, .018, TAUPE)
    for u, s in ((u0, -w.u), (u1, w.u)): T("LAP", [w.p(u, v0, 0), w.p(u, v0, d), w.p(u, v1, d), w.p(u, v1, 0)], mul(TAUPE, .9), s)
    fq("PAINT", w, [(u0, 0), (u1, 0), (u1, d), (u0, d)], v0, SLATE, False); a, b, e, t = u0 - .2, u1 + .2, d + .2, v1 + .42; P = [w.p(a, v1, 0), w.p(a, v1, e), w.p(b, v1, e), w.p(b, v1, 0), w.p(a + .6, t, 0), w.p(b - .6, t, 0)]
    T("SHINGLE", [P[1], P[2], P[5], P[4]], WHITE, w.n + UP); T("SHINGLE", [P[0], P[1], P[4]], WHITE, UP - w.u); T("SHINGLE", [P[2], P[3], P[5]], WHITE, UP + w.u); fq("PAINT", w, [(a, 0), (b, 0), (b, e), (a, e)], v1, SLATE, False); solid(w, u0, u1, v0, v1, 0, d)


def build_communion():
    global OBJ
    OBJ = "HawWaffle_Communion"; w, v = CN, CW; kw = dict(sill=.55, pane=1.6, flo="FLOORW"); DK = ("PAINT", BLACK)
    store(w, .50, 4.75, FC, 2.85, BLACK, DK, "RACKB", (2.15, 3.10), .90, .35, rx=(.2, 4.95), name="3562 west neighbour", leafc=BLACK, **kw); store(w, 5.25, 9.60, FC, 2.85, BLACK, DK, "TLE", (6.95, 7.90), .90, .35, rx=(5.0, 9.8), name="3558", leafc=SKYB, **kw)
    store(w, 10.15, 14.35, FC, 2.85, BLACK, DK, "COMM", (11.75, 12.70), .90, .35, rx=(9.9, 14.62), sides="l", name="Communion", leafc=BLACK, **kw)
    windows(w, [7.45], FC + 4.85, FC + 6.20, 1.1, 1, SLATE); oriel(w, 1.9, 4.9, 0); oriel(w, 9.95, 12.95, 1)
    v.holes.append((.50, 2.10, FC - .4, FC + 2.85)); seg(v, .50, 2.10, FC - .4, FC + .55, FC + 2.85, -.12, 2, BLACK, DK); v.holes.append((2.50, 4.95, FC - .4, FC + 2.85)); seg(v, 2.50, 4.95, FC - .4, FC + .55, FC + 2.85, -.12, 1.6, BLACK, DK)
    v.holes.append((5.60, 7.60, FC - .4, FC + 2.60)); seg(v, 5.60, 7.60, FC - .4, FC + .7, FC + 2.60, -.12, 1.0, BLACK, DK); S("LACE", v.r(5.5, 7.7, FC + .5, FC + 2.7, -.6)); windows(v, [7.2, 10.2, 13.2, 16.2, 19.2], FC + 4.85, FC + 6.20, 1.0, 3, SLATE); oriel(v, 1.5, 4.5, 2)
    for q, k in ((w, 0), (v, 1)): face(q, C_TOP - .6); q.b("PAINT", 0, q.L, FC + 3.90, FC + 4.05, 0, .09, SLATE, ends=False); solid(q, 0, q.L, FC + 2.85, C_TOP - .3, -.25, .02)
    for a, b in ((0, .5), (4.75, 5.25), (9.6, 10.15), (14.35, w.L)): solid(w, a, b, Y_SKIRT, FC + 2.9, -.25, .02)
    solid(v, 0, v.L, Y_SKIRT, FC + 2.9, -.25, .02); S("GAUGE", v.r(8.1, 9.9, FC + .15, FC + 1.35, .03)); v.b("METAL", 8.2, 9.8, FC + 1.22, FC + 1.32, 0, .18, GALV)
    awning(w, .05, 14.8, FC + 3.72, FC + 2.95, .95, srgb(24, 24, 28), None, .28); awning(v, .05, 5.25, FC + 3.72, FC + 2.95, .95, srgb(24, 24, 28), None, .28)
    e = plain((C[1], C[3]), (C[1], C[2]), FG + 3.6, C_TOP - .5, "LAP", mul(TAUPE, .95)); s = plain((C[0], C[3]), (C[1], C[3]), FC - .4, C_TOP - .5, "LAP", mul(TAUPE, .95))
    for c in (3.0, 7.4, 11.6): S("BLIND", s.r(c - .5, c + .5, FC + 4.9, FC + 6.2, .012)); s.b("PAINT", c - .6, c + .6, FC + 4.78, FC + 4.9, 0, .05, SLATE)
    for q in (w, v, e, s): q.run("PAINT", [(.01, C_TOP - .95), (.05, C_TOP - .92), (.07, C_TOP - .48), (.62, C_TOP - .36), (.62, C_TOP - .12), (-.55, C_TOP)], 1, 1, srgb(70, 64, 62)); T("PAINT", [q.p(.55, C_TOP - .3, -.55), q.p(q.L - .55, C_TOP - .3, -.55), q.p(q.L - .55, C_TOP, -.55), q.p(.55, C_TOP, -.55)], OFFWHITE, -q.n)
    roof((C[0] + .5, C[1] - .5, C[2] + .5, C[3] - .5), C_TOP - .3); skirt(rect(C), FC - .22); vent(-395.8, -138.0, C_TOP - .4, 2.8, 1.6, .5, srgb(150, 128, 106)); vent(-398.0, -134.5, C_TOP - .3, 1.2, 1.8, .9, GALV, True); vent(-394.0, -141.0, C_TOP - .3, 1.0, 1.8, .7, GALV); pipe(-402.0, -142.5, C_TOP - .3); pipe(-388.9, -142.5, C_TOP - .3, .9, .15, BLACK)
    OBJ = "HawWaffle_Signage"; S("COMMS", w.r(11.3, 13.1, FC + 2.68, FC + 2.94, .957))
    blade(v, .35, FC + 2.95 + .9, FC + 2.95 + 1.8, .35, 1.05, "AF3"); S("OPEN", w.r(13.1, 13.7, FC + 1.9, FC + 2.2, -.11))
    OBJ = "HawWaffle_Interior"
    for u in (1.3, 8.9, 13.6): lamp(w, u, -1.9, FC + 2.15, FC + 2.9, OFFWHITE)
    wcounter(w, .4, 1.9, -3.4, FC); wcounter(w, 8.1, 9.6, -3.4, FC); wcounter(w, 12.9, 14.4, -3.4, FC, col=BLACK)


# ------------------------------------------------------------------------------------------------ 3562-3566: Little Griddle and the dark shop beside it
GN = street_wall((G[1], G[2]), (G[0], G[2]), FG - .40, "LAP", LIME); G1 = 8.42


def build_griddle():
    global OBJ
    OBJ = "HawWaffle_Griddle"; w = GN; L = w.L; GB = ("PAINT", LIME); kw = dict(tr=2.72, sill=.62)
    store(w, .32, 3.72, FG, 3.55, LIME, GB, nt=6, pane=1.7, **kw); store(w, 4.00, 8.22, FG, 3.55, LIME, GB, "DINER", (7.18, 8.12), .90, 0, nt=8, pane=1.1, leafc=SKYB, rx=(.15, 8.4), name="Little Griddle", fc=srgb(210, 180, 150), **kw)
    store(w, 8.72, 11.95, FG, 3.55, NAVY, ("PAINT", NAVY), "ORO", (9.95, 10.85), .90, .25, nt=5, pane=1.5, leafc=NAVY, rx=(8.5, 12.1), name="Oro and Starflower", **kw)
    face(w, FG + 4.30, [(0, G1, "PAINT", LIME), (G1, L, "PAINT", NAVY)])
    for a, b in ((.32, 3.72), (4.0, 8.22)):             # apron panels under the glass, blue rail, olive frieze panels
        e = b if b < 5 else 7.1; w.q("PAINT", a + .05, e - .05, FG + .50, FG + .58, -.11, SKYB); w.q("PAINT", a + .15, e - .15, FG + .12, FG + .42, -.11, OLIVE); w.q("PAINT", a - .2, b + .1, FG + 3.64, FG + 4.28, .02, SKYB)
        n = 2 if b - a < 3.6 else 3
        for k in range(n): p = a - .1 + (b - a + .1) * k / n; w.b("PAINT", p + .05, p + (b - a + .1) / n - .05, FG + 3.78, FG + 4.10, .02, .05, OLIVE)
    for a, b, c, m in ((0, G1, LIME, WHITE), (G1, L, NAVY, mul(WHITE, .7))):
        q = Wall(w.xz(a), w.xz(b)); q.run("PAINT", [(.0, FG + 4.28), (.55, FG + 4.34), (.55, FG + 4.48)], 0, 0, c); T("SHINGLE", [q.p(0, FG + 4.48, .55), q.p(q.L, FG + 4.48, .55), q.p(q.L, FG + 4.78, 0), q.p(0, FG + 4.78, 0)], m, w.n + UP); q.q("LAP", 0, q.L, FG + 4.70, G_TOP, 0, c); coping(q, G_TOP, .25, GALV, 0, 0, FG + 4.6)
        for s, o in ((0, -w.u), (q.L, w.u)): T("PAINT", [q.p(s, FG + 4.30, 0), q.p(s, FG + 4.34, .55), q.p(s, FG + 4.48, .55), q.p(s, FG + 4.78, 0)], c, o)
        for k in range(int(q.L / 1.1)): w.b("PAINT", a + .5 + 1.1 * k, a + .62 + 1.1 * k, FG + 4.20, FG + 4.31, .02, .45, c, top=False)
    for u in (5.0, 10.6): w.q("LOUVER", u, u + .35, FG + 4.84, FG + 5.02, .012, mul(WHITE, .5))
    solid(w, 0, L, FG + 3.55, G_TOP, -.25, .03)
    for a, b in ((0, .32), (3.72, 4.0), (8.22, 8.72), (11.95, L)): solid(w, a, b, Y_SKIRT, FG + 3.6, -.25, .03)
    T("PAINT", [w.p(8.11, FG, -.16), w.p(8.11, FG, -.88), w.p(8.11, FG + 2.7, -.88), w.p(8.11, FG + 2.7, -.16)], OLIVE, -w.u)
    plain((G[1], G[3]), (G[1], G[2]), FG - .4, G_TOP, "LAP", mul(OFFWHITE, .8), FG + 4.6, GALV); s = plain((G[0], G[3]), (G[1], G[3]), FG - .4, FG + 4.9, "LAP", mul(OFFWHITE, .8), FG + 4.6, GALV); roof((G[0], G[1], G[2], G[3]), FG + 4.6, "ROLL")
    an = (-381.44, -376.39, G[3], -122.46)
    for a, b in (((an[0], an[2]), (an[0], an[3])), ((an[0], an[3]), (an[1], an[3])), ((an[1], an[3]), (an[1], an[2]))): plain(a, b, FG - .4, FG + 3.0, "LAP", mul(OFFWHITE, .75))
    flat("CORR", an[0], an[1], an[2], an[3] + .1, FG + 3.01, srgb(190, 196, 200)); floor_mark(*an, FG + 3.0); skirt(rect(G), FG - .22); skirt(rect(an), FG - .15)
    for x, z, a, b, h, f in ((-386.5, -139.0, 1.5, 2.2, .5, 0), (-383.4, -139.6, 1.0, 1.7, .5, 0), (-382.3, -136.4, 1.1, 1.5, 1.0, 1), (-385.4, -134.1, 1.7, 1.6, 1.0, 1), (-379.0, -134.0, 2.3, 2.4, .9, 1), (-383.3, -131.8, .9, .9, 1.2, 0)): vent(x, z, FG + 4.6, a, b, h, srgb(188, 184, 172), bool(f))
    pipe(-383.9, -129.9, FG + 4.6, .9, .2); pipe(-380.0, -130.0, FG + 4.6, .8)
    OBJ = "HawWaffle_Signage"; blade(w, 6.35, FG + 3.02, FG + 4.40, .30, 1.91, "GRID", False, .30, SKYB)
    for s in (.45, 1.7): tube("STEEL", w.p(6.35, FG + 4.4, s), w.p(6.35, G_TOP, .0), .015, .015, 3, BLACK)
    S("N3566", w.r(7.40, 7.90, FG + 2.24, FG + 2.50, -.885)); board(w, "OROS", 8.95, 11.75, FG + 3.72, FG + 4.14, .05, NAVY); S("STR", w.r(8.5, 12.1, FG + 3.30, FG + 3.68, .03)); S("PO3", w.r(6.3, 6.75, FG + 1.1, FG + 1.7, -.11))
    for a, b in ((4.06, 4.7), (6.55, 7.12)): w.q("PAINT", a, b, FG + .68, FG + 1.0, -.112, TEAL); w.q("PAINT", a, b, FG + 2.42, FG + 2.68, -.112, TEAL)
    OBJ = "HawWaffle_Interior"; wcounter(w, 1.0, 5.2, -4.0, FG, 1.0, .6, "SUBWAY", WHITE, RED)
    for x in (1.2, 2.9, 5.2): wtable(w, x, -1.5, FG, .38, OAK); lamp(w, x, -1.5, FG + 2.5, FG + 3.6, None, .17)
    for x in (.9, 2.6, 4.9): wbox("PAINT", w, x - .4, x + .5, FG, FG + .95, -2.35, -2.1, srgb(46, 112, 116), "b", True)
    pot(*[w.xz(11.5, -.6)[i] for i in (0, 1)], FG, .2, .36, OFFWHITE, 1.0, n=2); wcounter(w, 8.8, 10.0, -3.5, FG, 1.0)


# ------------------------------------------------------------------------------------------------ 3574: Jackpot Records
JN = street_wall((J[1], J[2]), (J[0], J[2]), FJ - .40, "STUCCO", JYEL)


def build_jackpot():
    global OBJ
    OBJ = "HawWaffle_Jackpot"; w = JN; L = w.L; WH = srgb(226, 228, 232)
    store(w, .42, 1.58, FJ, 2.42, WH, ("PAINT", WH), None, (.50, 1.50), .0, dh=2.15, leafc=ORANGE, name="Jackpot Records"); store(w, 2.05, 7.45, FJ, 3.05, WH, ("PAINT", JYEL), "VINYL", None, sill=.38, pane=1.35, rx=(.15, 7.75), deep=6.2, flo="FLOORC", fc=srgb(120, 120, 126), wc=srgb(226, 214, 180))
    face(w, J_TOP, rd=.14); coping(w, J_TOP, .25, mul(JYEL, .9), 1, 1, FJ + 4.8)
    for v in (1.22, 2.12): w.b("PAINT", 2.1, 7.4, FJ + v - .04, FJ + v + .04, -.12, -.08, srgb(132, 92, 74), ends=False)
    for v0, v1, u0, u1 in ((0, 2.5, .28, .42), (0, 2.5, 1.58, 1.72), (2.42, 2.56, .28, 1.72)): w.b("PAINT", u0, u1, FJ + v0, FJ + v1, 0, .04, WH)
    w.b("CONCRETE", 1.75, L, FJ + 3.22, FJ + 3.48, 0, 1.05, OFFWHITE, bottom=True); solid(w, 1.75, L, FJ + 3.22, FJ + 3.48, 0, 1.05); solid(w, 0, L, FJ + 3.05, J_TOP, -.25, .03)
    for a, b in ((0, .42), (1.58, 2.05), (7.45, L)): solid(w, a, b, Y_SKIRT, FJ + 3.1, -.25, .03)
    lo = FJ - .4; plain((J[1], J[3]), (J[1], J[2]), lo, J_TOP, "STUCCO", mul(JYEL, .9), FJ + 4.8, GALV); plain((J[0], J[2]), (J[0], J[3]), FG + 4.4, J_TOP, "STUCCO", mul(JYEL, .9), FJ + 4.8, GALV); plain((J[0], J[3]), (J[1], J[3]), lo, J_TOP - .2, "PBRICK", srgb(200, 194, 180), FJ + 4.8, GALV); roof(J, FJ + 4.8)
    an = (-373.80, -367.68, J[3], -121.60)
    for a, b in (((an[0], an[2]), (an[0], an[3])), ((an[0], an[3]), (an[1], an[3])), ((an[1], an[3]), (an[1], an[2]))): plain(a, b, lo, FJ + 3.4, "PBRICK", srgb(200, 194, 180), FJ + 3.2, GALV, .15)
    roof(an, FJ + 3.2); skirt(rect(J), FJ - .22); skirt(rect(an), FJ - .15)
    for z in (-139.1, -133.5): box("METAL", (-371.2, FJ + 5.05, z), (3.6, .55, 2.4), srgb(112, 118, 116)); mark("BOX", (-371.2, FJ + 5.05, z), None, (3.6, .55, 2.4))
    pipe(-372.7, -137.0, FJ + 4.8, .7, .22); vent(-369.3, -126.6, FJ + 4.8, .9, 1.7, .9, srgb(140, 86, 70))
    OBJ = "HawWaffle_Signage"; blade(w, 7.02, FJ + 4.05, FJ + 5.14, .25, 2.17, "JACK", False, .36, JYEL); tube("STEEL", w.p(7.02, FJ + 5.14, 1.9), w.p(7.02, J_TOP + .9, -.2), .02, .02, 3, BLACK); tube("METAL", w.p(7.02, FJ + 4.8, -.2), w.p(7.02, J_TOP + 1.0, -.2), .05, .05, 5, GALV, True)
    S("JBAND", w.r(2.12, 7.38, FJ + 1.28, FJ + 1.28 + 5.26 / 8 * .62, -.112)); S("N3574", w.r(.75, 1.25, FJ + 2.30, FJ + 2.54, .046)); S("OPEN", w.r(6.3, 7.0, FJ + 1.72, FJ + 2.07, -.16))
    for i, (u, s) in enumerate(((2.35, .95), (3.6, .62), (4.35, .5), (5.05, .78), (6.3, .55), (6.95, .42))): S(f"PO{i}", w.r(u, u + s, FJ + .44, FJ + .44 + min(.74, s * 1.25), -.17))
    for u in (3.4, 5.4, 6.6): x = w.p(u, FJ + 2.6, -.2); E("amber" if u < 6 else "red", [x + w.u * .21 * math.cos(t) + UP * .21 * math.sin(t) for t in np.arange(10) * math.pi / 5], w.n)
    OBJ = "HawWaffle_Interior"
    for d in (-2.1, -3.9): wbox("WALNUT", w, 2.6, 7.0, FJ, FJ + .82, d - .9, d, OAK, "bt", True); S("GOODS", [w.p(2.6, FJ + .83, d), w.p(7.0, FJ + .83, d), w.p(7.0, FJ + .98, d - .9), w.p(2.6, FJ + .98, d - .9)])
    for u in (2.8, 4.8, 6.8): lamp(w, u, -1.6, FJ + 2.3, FJ + 3.1, None, .11)


# ------------------------------------------------------------------------------------------------ 3590: The Red Light Clothing Exchange
RN = street_wall((R[1], R[2]), (R[0], R[2]), FR - .40, "PBRICK", REDP); R_BAY = [(.75 + 5.65 * k, 5.65 + 5.65 * k) for k in range(4)]


def ivy(w, u0, u1, v0, v1, n, m, fringe=1.1, seed=0):
    """Boston ivy: a bulging sheet of leaf cards, with a loose fringe hanging over the windows and a ragged top."""
    g = random.Random(seed); D_ = [[.10 + .16 * g.random() * (0 < j) for j in range(m + 1)] for i in range(n + 1)]; P = lambda i, j: w.p(u0 + (u1 - u0) * i / n, v0 + (v1 - v0) * j / m, D_[i][j])
    k = max(1, round((u1 - u0) / 3.9)); q = n // k; wide = min(1, (u1 - u0) / k / 3.9); assert q * k == n            # q cards to each repeat of the picture
    for i in range(n):
        a, b = i % q * wide / q, (i % q + 1) * wide / q
        for j in range(m): S("IVY", [P(i, j), P(i + 1, j), P(i + 1, j + 1), P(i, j + 1)], mul(WHITE, .88 + .12 * (j / m)), (a, j / m, b, (j + 1) / m))
    for i in range(k):
        a, b = u0 + (u1 - u0) * i / k, u0 + (u1 - u0) * (i + 1) / k; drop = fringe * (.8 + .4 * g.random()); S("IVYF", [w.p(a, v0 - drop, .10), w.p(b, v0 - drop, .10), w.p(b, v0 + .5, .24), w.p(a, v0 + .5, .24)]); S("IVYF", [w.p(b, v1 + .28, .16), w.p(a, v1 + .28, .16), w.p(a, v1 - .6, .26), w.p(b, v1 - .6, .26)], mul(WHITE, 1.05)); S("IVY", [w.p(a, v1 - .1, .2), w.p(b, v1 - .1, .2), w.p(b, v1 + .05, -.45), w.p(a, v1 + .05, -.45)], WHITE, (0, .5, 1, .7))


def build_redlight():
    global OBJ
    OBJ = "HawWaffle_RedLight"; w = RN; L = w.L; kw = dict(tr=2.95, slats=True, sill=.50, pane=1.63, beam=BLACK, deep=6.6)
    for k, (a, b) in enumerate(R_BAY):
        d = (a + 1.95, a + 2.95) if k in (1, 2) else None
        store(w, a, b, FR, 3.85, BLACK, ("BTILE", WHITE), ("RACKA", "RACKB", "RACKA", "RACKB")[k], d, 1.20 if d else 0, .55 if d else 0, leafc=REDP, shut=k == 2, rx=(a - .37 if k else .2, b + .38 if k < 3 else L - .2), sides="l" if k == 0 else "r" if k == 3 else "", name="The Red Light", fc=srgb(190, 150, 120), wc=srgb(206, 88, 92), **kw)
    face(w, R_TOP, [(0, .75, "PBRICK", TEAL), (.75, L, "PBRICK", REDP)]); coping(w, R_TOP, .28, REDP, 1, 1, R_TOP - .7); solid(w, 0, L, FR + 3.8, R_TOP, -.28, .03)
    for a, b in zip([0] + [q[1] for q in R_BAY], [q[0] for q in R_BAY] + [L]): solid(w, a, b, Y_SKIRT, FR + 3.9, -.28, .03)
    lo = FR - .4; e = plain((R[1], R[3]), (R[1], R[2]), lo, R_TOP, "PBRICK", REDP, R_TOP - .7, REDP); plain((R[0], R[3]), (R[1], R[3]), lo, R_TOP, "PBRICK", srgb(190, 186, 178), R_TOP - .7, GALV); plain((R[0], R[2]), (R[0], R[3]), lo, R_TOP, "PBRICK", srgb(190, 186, 178), R_TOP - .7, GALV)
    ivy(w, -.16, L, FR + 3.55, R_TOP, 18, 3, 1.0, 3); ivy(e, e.L - 7.8, e.L + .16, FR + 2.9, R_TOP, 6, 3, 1.2, 5); ivy(w, .02, .74, FR + 1.9, FR + 3.6, 1, 1, .6, 8)
    for u in (4.0, 11.0, 17.0): e.b("PBRICK", u, u + .5, lo, R_TOP - .5, 0, .09, mul(REDP, .92), top=False)
    e.b("PAINT", 7.0, 8.0, FR, FR + 2.15, 0, .04, BLACK); e.b("METAL", 21.0, 21.5, FR + .8, FR + 1.6, 0, .2, GALV); roof(R, R_TOP - .7); xm = (R[0] + R[1]) / 2 + .6; box("PAINT", (xm, R_TOP - .6, (R[2] + R[3]) / 2), (.25, .2, R[3] - R[2] - .8), OFFWHITE); skirt(rect(R), FR - .22)
    vent(-358.2, -144.1, R_TOP - .7, .9, .9, .9, GALV, True); vent(-348.3, -126.6, R_TOP - .7, 1.5, .8, .7, GALV, True)
    for x, z in ((-362.9, -145.2), (-351.9, -142.7), (-359.3, -128.3), (-355.4, -122.8), (-351.9, -121.3), (-359.4, -118.6)): pipe(x, z, R_TOP - .7)
    OBJ = "HawWaffle_Signage"; a, b = R_BAY[1]; board(w, "REDL", a + .25, b - .25, FR + 3.05, FR + 3.05 + 4.4 * 160 / 1024, .30, BLACK); S("N3590", w.r(a + 2.2, a + 2.7, FR + 2.34, FR + 2.60, -1.185)); S("OPEN", w.r(R_BAY[0][0] + .3, R_BAY[0][0] + 1.0, FR + 2.3, FR + 2.65, -.16))
    OBJ = "HawWaffle_Interior"                          # shirts hang in every window, rails and round racks behind
    for k, (a, b) in enumerate(R_BAY):
        for p, q, s in ([(a + .1, b - .1, (0, 0, 1, 1))] if k in (0, 3) else [(a + .05, a + 1.35, (.02, 0, .30, 1)), (a + 3.55, b - .05, (.66, 0, .94, 1))]): S("GARM", w.r(p, q, FR + .62, FR + 2.55, -.42), WHITE, s)
        wbox("WALNUT", w, a + .4, a + 1.7, FR, FR + .9, -5.0, -4.3, WAL, "b", True); S("GARM", w.r(a + 2.9, b - .2, FR + .2, FR + 1.7, -3.2), mul(WHITE, .9), (.3, 0, .7, .75)); mark("PROP", w.p(b - 1.1, FR + .8, -3.2), None, (1.7, 1.6, .5)); tube("METAL", w.p(a + 2.9, FR + 1.68, -3.2), w.p(b - .2, FR + 1.68, -3.2), .02, .02, 4, CHROME)
        for u in (a + 1.0, b - 1.0): lamp(w, u, -2.0, FR + 2.9, FR + 3.9, None, .12)


# ------------------------------------------------------------------------------------------------ 3610-3616: Bread and Ink, the Waffle Window, Mee Gin and Mochinut
BN, BW = street_wall((B[1], B[2]), (B[0] + CH, B[2]), FB - .40, "BRICK", TAPES), street_wall((B[0], B[2] + CH), (B[0], B[3]), FB - .40, "BRICK", TAPES)
BC = Wall((B[0] + CH, B[2]), (B[0], B[2] + CH))         # the cut corner
WW = (12.45, 14.35)                                     # the waffle hatch on 36th, metres south of the corner face


def build_bread():
    global OBJ
    OBJ = "HawWaffle_BreadInk"; w, v, c = BN, BW, BC; L = w.L; F2 = FB + .05; MR = (MAROON, ("PAINT", MAROON)); ce = FB + 3.90; top = FB + 5.15
    store(w, .45, 5.00, F2 + .03, 3.62, MOCHY, ("PAINT", MOCHY), "MOCHI", (3.62, 4.62), .0, sill=.42, tr=2.50, nt=6, pane=2.9, leafc=MOCHY, lead=1, name="Mochinut", rx=(.2, 5.25), flo="FLOORC", wc=srgb(250, 226, 140))
    store(w, 5.55, 10.00, F2, 3.65, *MR, "THAI", (7.28, 8.23), 1.35, .70, sill=.62, tr=2.50, nt=5, pane=1.2, leafc=MAROON, lead=1, name="Mee Gin", rx=(5.3, 10.25), deep=5.6)
    store(w, 10.55, 17.40, FB, 3.70, MAROON, ("CONCRETE", ROMAN), None, (13.35, 14.30), 1.00, .25, sill=.62, tr=2.55, nt=8, pane=2.4, leafc=MAROON, lead=2, name="Bread and Ink, side door"); store(w, 18.25, 22.65, FB, 3.70, MAROON, ("CONCRETE", ROMAN), sill=.62, tr=2.55, nt=5, pane=1.5, lead=1)
    v.holes.append((.80, 3.20, FB + .55, FB + 2.95)); seg(v, .80, 3.20, FB + .55, FB + .55, FB + 2.95, -.12, 1.3, MAROON, ("PAINT", MAROON)); v.holes.append((*WW, FB + 1.0, FB + 2.40))
    top1 = top + .35
    for q, a in ((w, 17.40), (v, 0)):                   # the brickwork steps up a course towards the corner
        face(q, top); b = L if q is w else 4.55; q.q("BRICK", a, b, top, top1, 0, TAPES)
        for s in (a, b): T("BRICK", [q.p(s, top, 0), q.p(s, top, -.3), q.p(s, top1, -.3), q.p(s, top1, 0)], TAPES, -q.u if s == a else q.u)
        for p, e, h in ((0, a, top), (a, b, top1)) if q is w else ((a, b, top1), (b, q.L, top)): barrels(q, p, e, (.45, h + .14), (-.55, h + .92), col=srgb(226, 148, 112)); q.q("PAINT", p, e, h - .16, h, .03, MAROON); T("STUCCO", [q.p(p, FB + 5.0, -.55), q.p(e, FB + 5.0, -.55), q.p(e, h + .92, -.55), q.p(p, h + .92, -.55)], srgb(170, 162, 152), -q.n)
        solid(q, 0, q.L, FB + 3.6, top + .9, -.5, .05)
    for a, b in ((0, .45), (5.0, 5.55), (10.0, 10.55), (17.40, 18.25), (22.65, L)): w.b("BRICK", a, b, w.lo, top, 0, .09, mul(TAPES, 1.06), top=False); solid(w, a, b, Y_SKIRT, FB + 3.7, -.3, .09)
    for a, b in ((0, .55), (4.0, 4.55), (14.75, v.L)): v.b("BRICK", a, b, v.lo, top, 0, .09, mul(TAPES, 1.06), top=False)
    for a, b in ((0, .8), (3.2, WW[0]), (WW[1], v.L)): solid(v, a, b, Y_SKIRT, FB + 3.7, -.3, .03)
    solid(v, .8, 3.2, Y_SKIRT, FB + .6, -.3, .03); solid(v, *WW, Y_SKIRT, FB + 1.0, -.3, .03); solid(v, *WW, FB + 2.4, FB + 3.7, -.3, .03)
    w.q("BRICK", .45, 5.0, FB + 3.7, FB + 3.82, .02, TAPES)
    # the red corner: arched entrance in stepped brick, pyramid roof
    l = c.L; m = l / 2; rr = .98; sp = FB + 2.12; TT = FB + 6.75; dd = -1.05; lo = FB - .4; col = TURRET; arc = [math.pi * k / 8 for k in range(9)]; at = lambda r, t: (m + r * math.cos(t), sp + r * math.sin(t))
    for a, b in ((0, m - rr), (m + rr, l)): c.q("STUCCO", a, b, lo, TT, 0, col); solid(c, a, b, Y_SKIRT, FB + 3.3, -1.0, .03)
    for s, t in zip(arc, arc[1:]): (x0, y0), (x1, y1) = at(rr, s), at(rr, t); T("STUCCO", [c.p(x0, y0), c.p(x1, y1), c.p(x1, TT), c.p(x0, TT)], col, c.n); T("BRICK", [c.p(x0, y0), c.p(x1, y1), c.p(x1, y1, dd), c.p(x0, y0, dd)], mul(TAPES, .8), -UP * .3 - c.u * (x0 + x1 - 2 * m))
    for s, o in ((m - rr, c.u), (m + rr, -c.u)): T("BRICK", [c.p(s, lo), c.p(s, lo, dd), c.p(s, sp, dd), c.p(s, sp)], mul(TAPES, .8), o)
    for k in range(15):                                 # brick voussoirs, every other one long
        t = math.pi * k / 14; r1 = 1.58 if k % 2 == 0 else 1.40; e = .088; T("BRICK", [c.p(*at(rr, t - e), .07), c.p(*at(r1, t - e), .07), c.p(*at(r1, t + e), .07), c.p(*at(rr, t + e), .07)], mul(TAPES, 1.35), c.n); T("BRICK", [c.p(*at(r1, t - e), 0), c.p(*at(r1, t - e), .07), c.p(*at(r1, t + e), .07), c.p(*at(r1, t + e), 0)], TAPES, c.u * math.cos(t) + UP * math.sin(t))
    for s in (-1, 1):
        for k in range(6): e = .42 if k % 2 == 0 else .28; a, b = sorted((m + s * rr, m + s * (rr + e))); c.q("BRICK", a, b, FB + .36 * k - .06, FB + .36 * k + .28, .05, mul(TAPES, 1.3))
        a, b = sorted((m + s * (l / 2 - .32), m + s * l / 2)); c.b("BRICK", a, b, lo, TT - 1.2, 0, .10, TAPES)
    T("PAINT", [c.p(m - rr, sp, dd), c.p(m + rr, sp, dd)] + [c.p(*at(rr, t), dd) for t in arc[1:-1]], MAROON, c.n); S("BLIND", [c.p(m - .75, sp + .08, dd + .02), c.p(m + .75, sp + .08, dd + .02), c.p(m + .5, sp + .62, dd + .02), c.p(m - .5, sp + .62, dd + .02)])
    for t in (.6, 1.2, 1.94, 2.54): tube("PAINT", c.p(m, sp + .06, dd + .04), c.p(m + .85 * math.cos(t), sp + .85 * math.sin(t), dd + .04), .02, .02, 3, MAROON)
    frame(c, (m - rr, m + rr, FB, sp), dd, (m - .5, m + .5), (), MAROON, .09, door=(m - .5, m + .5, sp - .05), both=True); leaf(c, m - .46, dd, .92, FB, MAROON, hgt=2.05); DOORS.append(("Bread and Ink", c, m + .05, FB, 2.6))
    for a, b in ((m - rr, m - .5), (m + .5, m + rr)): solid(c, a, b, FB - .2, sp, dd - .08, dd + .04)
    solid(c, m - rr, m + rr, sp, TT, -1.1, .03); q0, q1 = c.xz(m - rr), c.xz(m + rr); P = [V(q0[0], walk(*q0) + .012, q0[1]), V(q1[0], walk(*q1) + .012, q1[1]), c.p(m + rr, FB, dd), c.p(m - rr, FB, dd)]; T("FLAG", P, mul(WHITE, .9), UP); slab4("FLOOR", *P, lap=.06)
    fl = lambda q: V(q[0], walk(*q) + .012, q[1]); T("FLAG", [fl(c.xz(0)), fl((B[0], B[2])), fl(c.xz(l))], mul(WHITE, .9), UP); slab4("FLOOR", *[fl(c.xz(u, d)) for u, d in ((0, 0), (l, 0), (l, l / 2), (0, l / 2))])      # the cut-off corner is paved too
    hx = [c.xz(0), c.xz(l), c.xz(l, -l), c.xz(0, -l)]   # square prism set at 45 degrees
    for a, b in zip(hx[1:], hx[2:] + hx[:1]): q = Wall(a, b); q.q("STUCCO", 0, q.L, FB + 4.9, TT, 0, col)
    ct = V(*[sum(p[0] for p in hx) / 4], FB + 8.15, sum(p[1] for p in hx) / 4)
    for a, b in zip(hx, hx[1:] + hx[:1]):
        q = Wall(a, b); E0, E1 = q.p(-.34, TT + .02, .34), q.p(q.L + .34, TT + .02, .34); T("CLAY", [E0, E1, ct], srgb(226, 148, 112), q.n + UP, q.u); T("PAINT", [q.p(-.34, TT - .12, .34), q.p(q.L + .34, TT - .12, .34), E1, E0], BLACK, q.n); T("PAINT", [q.p(0, TT - .12, 0), q.p(q.L, TT - .12, 0), q.p(q.L + .34, TT - .12, .34), q.p(-.34, TT - .12, .34)], MAROON, -UP)
        for k in range(1, 10):                          # barrel rows running up to the hips
            f = k / 10; g_ = 1 - abs(2 * f - 1); A = E0 + (E1 - E0) * f; Z = A + (ct - (E0 + E1) / 2) * g_; o = unit(np.cross(E1 - E0, ct - E0)); o = o if o[1] > 0 else -o
            for s0, h0, s1, h1 in ((-.11, 0, 0, .11), (0, .11, .11, 0)): T("CLAY", [A + q.u * s0 + o * h0, A + q.u * s1 + o * h1, Z + q.u * s1 * .8 + o * h1, Z + q.u * s0 * .8 + o * h0], srgb(232, 156, 120) if k % 3 else srgb(190, 116, 90), o + q.u * (s0 + s1) * 3, axis=q.u)
    mark("BOX", (ct[0], FB + 5.9, ct[2]), rot_y(math.pi / 4), (l, 1.9, l))
    # dining room behind the corner: one floor for all the windows
    x0, x1, z0, z1 = B[0] + .15, w.xz(10.45)[0], B[2] + .12, -141.3; a = c.xz(0, dd); b = c.xz(l, dd); qz = [(x1, z0), (x1, z1), (x0, z1), (x0, b[1]), b, a, (a[0], z0)]
    rec = [w.xz(13.1, -.12), w.xz(13.35, -1.0), w.xz(14.30, -1.0), w.xz(14.55, -.12)]
    for p in ([(x1, z0), rec[0], rec[1], (x1, rec[1][1])], [rec[3], (a[0], z0), (a[0], rec[2][1]), rec[2]], [(x1, rec[1][1]), (a[0], rec[1][1]), a, (a[0], b[1]), (a[0], z1), (x1, z1)], [a, b, (x0, b[1]), (x0, z1), (a[0], z1)]): T("FLOORW", [(x, FB, z) for x, z in p], WHITE, UP)
    floor_mark(x0, a[0] + .01, b[1], z1, FB); floor_mark(a[0], x1, rec[1][1], z1, FB); floor_mark(rec[0][0], x1, z0, rec[1][1], FB); floor_mark(a[0], rec[3][0], z0, rec[1][1], FB); mark("FLOOR", c.p(m, FB - .15, dd - 1.0), np.c_[c.u, UP, c.n], (2.6, .3, 2.0))
    T("PLASTER", [(x, ce, z) for x, z in [(x1, z0), (x1, z1), (x0, z1), (x0, B[2] + CH), (B[0] + CH, z0)]], OFFWHITE, -UP); bk = Wall((x1, z1), (x0, z1)); e = bk.L / 2
    for i in range(2): S("CAFE", bk.r(e * i, e * (i + 1), FB, ce))
    solid(bk, 0, bk.L, FB - .2, ce, -.2, .02); q = Wall((x1, z0), (x1, z1)); q.q("PLASTER", 0, q.L, FB, ce, 0, srgb(240, 220, 170)); solid(q, 0, q.L, FB - .2, ce, -.12, .01)
    # the waffle hatch: blue frame, counter, lit kitchen, red awning
    frame(v, (*WW, FB + 1.0, FB + 2.40), -.10, (), (), SKYB, .10, door=(WW[0] + .10, WW[1] - .10, FB + 2.30)); v.b("PAINT", WW[0] - .12, WW[1] + .12, FB + .92, FB + 1.0, -.3, .34, OAK, bottom=True); S("KITCH", v.r(WW[0] - .5, WW[1] + .5, FB + .7, FB + 2.75, -1.3)); fq("WALNUT", v, [(WW[0] - .4, -.1), (WW[1] + .4, -.1), (WW[1] + .4, -1.3), (WW[0] - .4, -1.3)], FB + .98, OAK)
    awning(v, WW[0] - .30, WW[1] + .30, FB + 3.30, FB + 2.62, 1.05, RED, "AWWAF", 2.5 * 96 / 448 * .62, "STRIPE"); S("STR", v.r(WW[0] - .3, WW[1] + .3, FB + 2.05, FB + 2.45, .98)); S("WMENU", v.r(WW[0] - 1.10, WW[0] - .25, FB + 1.05, FB + 2.07, .03)); v.b("PAINT", WW[0] - 1.14, WW[0] - .21, FB + 1.01, FB + 2.11, 0, .024, BLACK)
    # back wall, roof, plant, and the bare tripod that once held a roof sign
    s = plain((B[0], B[3]), (B[1], B[3]), FB - .4, FB + 5.5, "BRICK", mul(TAPES, .95), FB + 5.0, BLACK); e = plain((B[1], B[3]), (B[1], B[2]), FB - .4, FB + 5.5, "BRICK", mul(TAPES, .9), FB + 5.0, BLACK)
    for a in (8.0, 15.5, 21.5): s.b("PAINT", a, a + 1.0, FB - .05, FB + 2.1, 0, .05, CHAR)
    hz = [(B[0] + .5, B[3] - .02), (B[1] - .02, B[3] - .02), (B[1] - .02, B[2] + .5), (B[0] + CH, B[2] + .5), (B[0] + .5, B[2] + CH)]; T("ROLL", [(x, FB + 5.0, z) for x, z in hz], srgb(232, 226, 216), UP); floor_mark(B[0], B[1], B[2], B[3], FB + 5.0); skirt([(B[0] + CH, B[2]), (B[1], B[2]), (B[1], B[3]), (B[0], B[3]), (B[0], B[2] + CH)], FB - .22)
    for x, z, a, b, h, f in ((-323.4, -142.9, 2.7, 1.9, 1.0, 1), (-317.5, -140.5, 1.6, 1.0, .5, 0), (-315.3, -135.5, 2.5, 2.9, 1.1, 1), (-311.5, -135.6, 1.0, 1.7, .8, 0), (-308.1, -134.9, 1.2, 1.8, .9, 1), (-320.5, -132.9, 1.1, 1.1, .8, 1), (-327.0, -132.3, 2.3, 1.5, .8, 0)): vent(x, z, FB + 5.0, a, b, h, srgb(196, 190, 176), bool(f))
    for x, z in ((-324.5, -133.5), (-306.7, -131.0), (-319.0, -141.6), (-311.1, -144.8)): pipe(x, z, FB + 5.0, .8, .16)
    ap = w.p(13.3, FB + 8.1, -1.6)
    for a, b in ((11.4, -1.1), (15.0, -1.1), (13.3, -3.6)): tube("STEEL", w.p(a, FB + 5.0, b), ap, .05, .05, 4, BLACK)
    tube("STEEL", w.p(13.3, FB + 5.0, -1.2), ap, .05, .05, 4, BLACK); tube("STEEL", w.p(10.9, FB + 6.0, -.9), w.p(15.4, FB + 6.0, -.9), .04, .04, 4, BLACK)
    OBJ = "HawWaffle_Signage"; board(c, "BNI", m - 1.18, m + 1.18, FB + 4.62, FB + 6.10, .24, TURRET); S("BIW", w.r(19.9, 21.9, FB + .85, FB + 2.05, -.112)); S("OPEN", w.r(18.4, 19.1, FB + 2.05, FB + 2.40, -.112)); S("STR", w.r(10.6, 17.4, FB + 2.15, FB + 2.62, .05)); S("STR", w.r(18.2, 22.7, FB + 2.15, FB + 2.62, .05)); S("N3610", c.r(m - .25, m + .25, sp + .02, sp + .2, dd + .03))
    board(w, "MOCHIS", .42, 5.03, FB + 3.84, FB + 3.84 + 4.61 * 160 / 1024 + .02, .10, MOCHY, .0); S("DONUT", [w.p(5.28, FB + 2.75, .15), w.p(5.28, FB + 2.75, .85), w.p(5.28, FB + 3.45, .85), w.p(5.28, FB + 3.45, .15)]); tube("STEEL", w.p(5.28, FB + 3.5, 0), w.p(5.28, FB + 3.5, .8), .02, .02, 3, BLACK)
    board(w, "THAIS", 6.1, 9.45, FB + 4.05, FB + 4.05 + 3.35 * 96 / 640, .05, MAROON); board(v, "WAFB", 8.0, 8.85, FB + 2.95, FB + 3.97, .05, SKYB); S("BASKET", w.r(12.5, 13.1, FB + 1.9, FB + 2.43, .25))
    OBJ = "HawWaffle_Interior"; wcounter(w, .5, 3.4, -2.9, F2 + .03, 1.05, .6, "SUBWAY", WHITE, MOCHY); wtable(w, 6.3, -2.3, F2); wtable(w, 9.3, -2.3, F2)
    for u in (11.5, 15.9, 18.9, 21.3): wtable(w, u, -1.9, FB, .38, OFFWHITE); lamp(w, u, -1.9, FB + 2.75, FB + 3.8, None, .17)
    for u in (1.4, 2.7): lamp(w, u, -1.6, FB + 2.6, FB + 3.7, None, .13)
    for u in (6.4, 9.2): lamp(w, u, -2.0, FB + 2.5, FB + 3.7, RED)
    wcounter(w, 12.0, 17.0, -4.9, FB, 1.05, .6); wtable(v, 2.0, -1.2, FB, .36, OFFWHITE)


# ------------------------------------------------------------------------------------------------ 3632-3646: cream brick over dark shop fronts, 37th corner
MN, ME = street_wall((M[1], M[2]), (M[0], M[2]), FM - .40, "BRICK"), street_wall((M[1], M[3]), (M[1], M[2]), FM - .40, "BRICK"); M_BAY = [(.68 + 5.74 * k, 5.66 + 5.74 * k) for k in range(5)]; GLAZED = srgb(216, 206, 178)


def build_corner():
    global OBJ
    OBJ = "HawWaffle_Corner37th"; w, e = MN, ME; L = w.L; NK = ("PBRICK", NAVYK); band = FM + 4.62
    for k, (a, b) in enumerate(M_BAY):
        d = (a + 2.02, a + 3.0) if k != 2 else None; d = d if k != 1 else (a + 3.2, a + 4.18)
        store(w, a, b, FM, 3.95, NAVYK, NK, ("MOBERI", "CIDER", "CIDER", "JADE", "JADE")[k], d, .45 if d else 0, 0, tr=2.45, nt=5, sill=.48, pane=1.9, dh=2.18, leafc=NAVYK, shut=k == 3, deep=5.4 if k else 5.7, rx=(a - .36 if k else .13, b + .38 if k < 4 else L - .2), sides={0: "r", 1: "l", 2: "r", 3: "l", 4: "r"}[k], name=("Moberi", "Portland Cider House", "", "", "3632 Jade Rabbit")[k], fc=mul(WHITE, .8), wc=(srgb(246, 236, 226), srgb(212, 170, 110), srgb(212, 170, 110), srgb(120, 150, 136), srgb(120, 150, 136))[k])
    e.holes.append((12.75, 17.55, FM - .4, FM + 3.95)); seg(e, 12.75, 17.55, FM - .4, FM + .48, FM + 3.95, -.12, 1.6, NAVYK, NK); g = list(w.holes), list(e.holes)
    windows(w, [1.55 + 2.917 * k for k in range(10)], FM + 5.32, FM + 7.25, 1.22, 0, NAVYK, dep=.18); windows(e, [1.6, 4.6, 7.6, 10.6, 13.6, 16.6], FM + 5.32, FM + 7.25, 1.22, 3, NAVYK, dep=.18)
    for q, h in ((w, g[0]), (e, g[1])):
        up = [x for x in q.holes if x not in h]; q.skin("PBRICK", 0, q.L, q.lo, band, h, 0, NAVYK); q.skin("PBRICK", 0, q.L, band, M_TOP, up, 0, GLAZED)
        for x in q.holes: q.reveal("PBRICK", x, .12 if x in h else .18, NAVYK if x in h else GLAZED, sill=x in up)
        q.run("PAINT", [(0, FM + 4.05), (.05, FM + 4.08), (.05, FM + 4.20), (.02, FM + 4.22), (.02, FM + 4.52), (.07, FM + 4.56), (.07, FM + 4.74), (.16, FM + 4.86), (.16, FM + 5.04), (0, FM + 5.10)], 1, 1, NAVYK); q.run("PAINT", [(0, M_TOP - .62), (.10, M_TOP - .56), (.10, M_TOP - .46), (0, M_TOP - .42)], 1, 1, GLAZED); coping(q, M_TOP, .30, NAVYK, 1, 1, M_ROOF); solid(q, 0, q.L, FM + 3.95, M_TOP, -.28, .05)
    for a, b in zip([0] + [q[1] for q in M_BAY], [q[0] for q in M_BAY] + [L]):
        solid(w, a, b, Y_SKIRT, FM + 4.0, -.28, .06); [w.b("PBRICK", a, b, FM - .1 + .52 * i, FM + .34 + .52 * i, 0, .05, NAVYK, top=i == 7) for i in range(8) if b - a > .3 and (i % 2 == 0)]
    solid(e, 0, e.L, Y_SKIRT, FM + 4.0, -.28, .03); plain((M[0], M[2]), (M[0], M[3]), FB + 4.9, M_TOP, "BRICK", mul(TAPES, 1.1), M_ROOF, NAVYK); plain((M[0], M[3]), (M[1], M[3]), FM + 5.0, M_TOP, "BRICK", TAPES, M_ROOF, NAVYK); roof(M, M_ROOF)
    # rear house under its slate mansard
    a0, a1, c0, c1 = -304.05, -275.43, M[3], -117.27; ev, tp, lo = FM + 5.5, FM + 8.05, FM - .5; q0 = (a0 + 4.5, a1 - 4.5, c0 + 3.9, c1 - 4.3)
    for p, q, cs in (((a1, c1), (a1, c0), (2.0, 5.0, 9.0)), ((a0, c1), (a1, c1), (3, 8, 13, 18, 23.5)), ((a0, c0), (a0, c1), (4.0, 8.0))):
        s = street_wall(p, q, lo, "PBRICK", srgb(206, 198, 176)); [windows(s, cs, FM + v, FM + v + 1.4, 1.0, int(v), NAVYK, dep=.12) for v in (1.0, 3.7)]; face(s, ev); solid(s, 0, s.L, Y_SKIRT, ev, -.25, .02); s.b("PAINT", -.25, s.L + .25, ev - .12, ev + .04, 0, .28, BLACK, bottom=True)
    O, I = [(a0 - .25, c0), (a1 + .25, c0), (a1 + .25, c1 + .28), (a0 - .25, c1 + .28)], [(q0[0], q0[2]), (q0[1], q0[2]), (q0[1], q0[3]), (q0[0], q0[3])]
    for i in range(4): j = (i + 1) % 4; n_ = V(*((0, 1, -1), (1, 1, 0), (0, 1, 1), (-1, 1, 0))[i]); P = [(O[i][0], ev + .05, O[i][1]), (O[j][0], ev + .05, O[j][1]), (I[j][0], tp, I[j][1]), (I[i][0], tp, I[i][1])]; T("SHINGLE", P, srgb(196, 200, 210), n_); slab4("BOX", *P)
    flat("MEMB", *q0, tp + .01); floor_mark(*q0, tp); skirt(rect((a0, a1, c0, c1)), FM - .3); skirt(rect(M), FM - .22)
    for x, z, a, b, h, f in ((-297.0, -124.0, 2.0, 1.6, .7, 0), (-285.3, -124.9, 1.1, 1.1, .7, 1), (-285.3, -122.4, 1.1, 1.1, .7, 1)): vent(x, z, tp, a, b, h, GALV, bool(f))
    for x, z, a, b, h, f in ((-299.8, -145.3, .9, .9, .8, 1), (-298.2, -145.3, .9, .9, .8, 1), (-298.5, -136.0, .9, 1.4, .7, 0), (-290.8, -136.0, .9, 1.3, .7, 0), (-286.2, -133.0, 2.3, 4.6, 1.2, 1), (-294.5, -132.8, 1.5, 1.5, .9, 1), (-279.9, -144.9, 1.9, 1.7, .9, 1), (-280.0, -138.5, 1.4, 1.6, .9, 1), (-280.0, -134.1, 1.4, 1.1, .8, 1), (-303.2, -138.6, 1.6, 1.8, 2.2, 0)): vent(x, z, M_ROOF, a, b, h, srgb(190, 190, 186), bool(f))
    OBJ = "HawWaffle_Signage"
    for r, k, wd in (("MOBERS", 0, 3.4), ("CIDERS", 1, 4.1), ("JADES", 4, 2.6)): a, b = M_BAY[k]; m = (a + b) / 2; h = wd * SREG[r][3] / SREG[r][2]; board(w, r, m - wd / 2, m + wd / 2, FM + 4.38 - h / 2, FM + 4.38 + h / 2, .07, NAVYK, .02)
    blade(w, M_BAY[4][0] - .38, FM + 2.55, FM + 3.65, .30, 1.03, "JADEB"); a = M_BAY[1][0]; S("N3638", w.r(a + 3.45, a + 3.95, FM + 2.24, FM + 2.42, -.435)); S("OPEN", w.r(a + .5, a + 1.3, FM + 1.85, FM + 2.25, -.16)); S("PO5", w.r(M_BAY[3][0] + .3, M_BAY[3][0] + .9, FM + .9, FM + 1.7, -.112))
    OBJ = "HawWaffle_Interior"; wcounter(w, .6, 2.3, -3.6, FM, 1.05, .6, col=OFFWHITE); wcounter(w, 7.0, 15.8, -4.1, FM, 1.1, .6, col=WAL, top=OAK); wcounter(w, 24.6, 28.2, -4.0, FM, 1.1, .6, col=CHAR, top=OAK)
    for u in (7.2, 13.6, 16.4, 18.9, 24.6, 27.9): wtable(w, u, -1.7, FM, .36)
    for u in (1.6, 4.7, 7.6, 13.0, 16.0, 19.4, 24.7, 27.7): lamp(w, u, -1.9, FM + 2.9, FM + 4.0, CHAR if u > 6 else OFFWHITE)


# ------------------------------------------------------------------------------------------------ pavement furniture
def staple(x, z, yaw=0.0, col=STEEL):
    """Inverted-U bike rack."""
    y = walk(x, z); u = rot_y(yaw) @ V(.36, 0, 0); c = V(x, y, z); a, b = c - u, c + u; P = [a - UP * .05, a + UP * .72, a + u * .3 + UP * .86, b - u * .3 + UP * .86, b + UP * .72, b - UP * .05]
    for p, q in zip(P, P[1:]): tube("METAL", p, q, .027, .027, 4, col)
    for p in (a, b): mark("POLE", p, None, (.08, .86, .08))


def barrel(x, z, y, maple=False):
    """Half wine barrel planter."""
    tube("WOOD", (x, y, z), (x, y + .42, z), .30, .36, 9, srgb(168, 146, 118)); tube("METAL", (x, y + .30, z), (x, y + .35, z), .355, .362, 9, GREYST); flat("SOIL", x - .25, x + .25, z - .25, z + .25, y + .40); mark("PROP", (x, y + .4, z), None, (.72, .8, .72))
    for i in range(2): u = V(math.cos(1.57 * i + .4), 0, math.sin(1.57 * i + .4)) * .42; p = V(x, y + .36, z); S("LAV", [p - u, p + u, p + u + UP * .5, p - u + UP * .5])
    if maple:
        tube("WOOD", (x, y + .4, z), (x + .05, y + 1.15, z), .025, .018, 4, srgb(120, 92, 74))
        for i in range(3): u = V(math.cos(1.05 * i), 0, math.sin(1.05 * i)) * .62; p = V(x + .05, y + .85, z); S("MAPLE", [p - u, p + u, p + u + UP * 1.1, p - u + UP * 1.1])


def picnic(x, z, yaw=0.0):
    """Wooden picnic table in the yard behind the Waffle Window."""
    y = max(dem(x + a, z + b) for a in (-.9, .9) for b in (-.7, .7)) + .01; R_ = rot_y(yaw); at = lambda a, b, c: V(x, y, z) + R_ @ V(a, b, c)
    box("WOOD", at(0, .74, 0), (1.8, .05, .76), OAK, yaw, ""); [box("WOOD", at(0, .44, s * .66), (1.8, .05, .28), OAK, yaw, "") for s in (-1, 1)]
    for a in (-.65, .65): [tube("WOOD", at(a, 0, s * .62), at(a, .74, s * .22), .04, .04, 4, OAK) for s in (-1, 1)]; tube("WOOD", at(a, .40, -.75), at(a, .40, .75), .035, .035, 4, OAK)
    mark("PROP", at(0, .38, 0), R_, (1.8, .76, 1.55))


def build_site():
    global OBJ
    OBJ = "HawWaffle_Site"; w = ES; X = lambda u: w.xz(u)[0]
    for u, d in ((6.35, .85), (7.7, 2.65), (10.75, .85)):                                     # the Fried Egg's yellow high tables and stools
        x, z = w.xz(u, d); hightop(x, z, walk(x, z))
    for u, d in ((6.95, .75), (5.78, .95), (7.15, 2.85), (8.3, 2.8), (10.15, .8), (11.35, .9)): x, z = w.xz(u, d); stool(x, z, walk(x, z))
    staple(X(9.3), -165.0, 0); x, z = w.xz(11.66, .42); barrel(x, z, walk(x, z), True)
    for u in (13.9, 14.95): x, z = w.xz(u, .48); chair(x, z, walk(x, z), math.pi / 2 * (1 if u < 14.4 else -1), RED, RED)
    x, z = w.xz(14.42, .48); table(x, z, walk(x, z), .28, RED, .74); aframe(X(13.9), -165.35, "AF1", .1)
    b, v = BN, BW
    for u in (11.3, 16.3, 19.6, 21.5):                  # cafe tables along Hawthorne and 36th
        x, z = b.xz(u, .44); y = walk(x, z); table(x, z, y, .28, BLACK, .74, 7); chair(x - .56, z, y, math.pi / 2, BLACK)
    for u in (1.2, 3.0): x, z = v.xz(u, .55); y = walk(x, z); table(x, z, y, .30, BLACK, .74, 7); chair(x, z + .6, y, math.pi, BLACK)
    for u in (5.3, 6.5, 9.6):                           # clipped cedars in tubs on 36th
        x, z = v.xz(u, .36); y = walk(x, z); tube("PAINT", (x, y, z), (x, y + .42, z), .22, .28, 8, BLACK); mark("PROP", (x, y + 1.0, z), None, (.55, 2.0, .55))
        for i in range(3): q = V(math.cos(1.05 * i), 0, math.sin(1.05 * i)) * .36; p = V(x, y + .36, z); S("CEDAR", [p - q, p + q, p + q + UP * 1.85, p - q + UP * 1.85], mul(WHITE, 1 - .1 * i))
    for z in (-141.9, -140.4, -138.9): staple(-334.05, z, math.pi / 2)
    aframe(-333.95, -133.6, "AF2", math.pi / 2); picnic(-328.6, -127.0, .05); picnic(-325.2, -126.9, -.04)
    staple(JN.xz(2.6)[0], -149.55)
    x, z = DS.xz(12.45, .48); pot(x, z, walk(x, z), .22, .40, CHAR, .9, n=2); x, z = DS.xz(16.0, .48); pot(x, z, walk(x, z), .22, .40, CHAR, .9, n=2); x, z = DW.xz(.1, .42); pot(x, z, walk(x, z), .24, .45, GREYST, 1.5, (1, 0), n=3)
    for u in (2.0, 27.4): x, z = MN.xz(u, .40); bench_(MN, u - .7, u + .7, .18)


def bench_(w, u0, u1, d):
    """Plain black bench against a shop front."""
    y = walk(*w.xz((u0 + u1) / 2, d)); wbox("PAINT", w, u0, u1, y + .42, y + .47, d, d + .36, BLACK, ""); [wbox("PAINT", w, u, u + .06, y, y + .42, d + .03, d + .33, BLACK, "bt") for u in (u0 + .08, u1 - .14)]; mark("PROP", w.p((u0 + u1) / 2, y + .24, d + .18), np.c_[w.u, UP, w.n], (u1 - u0, .47, .36))


def build():
    global OBJ
    for f in (build_douglas, build_egg, build_bank, build_communion, build_griddle, build_jackpot, build_redlight, build_bread, build_corner, build_site): f()
    clean(); return check_geometry()


def clean():
    """Drop degenerate and duplicate faces: from_pydata + custom data on them can crash Blender 5.3."""
    gone = 0
    for b in BUCKETS.values():
        seen, keep = set(), []
        for i, f in enumerate(b.f):
            P = [tuple(round(c, 5) for c in b.v[k]) for k in f]; f2 = tuple(k for j, k in enumerate(f) if P[j] != P[j - 1]); n = normal([np.array(b.v[k]) for k in f2]) if len(f2) > 2 else np.zeros(3)
            key = (tuple(sorted(set(P))), tuple(np.sign(n.round(7)).astype(int)))
            if len(set(f2)) < 3 or np.linalg.norm(n) < 1e-7 or key in seen: gone += 1; continue
            seen.add(key); keep.append((f2, b.s[i]))
        b.f, b.s = [k[0] for k in keep], [k[1] for k in keep]; used = sorted({k for f in b.f for k in f}); m = {k: i for i, k in enumerate(used)}
        b.v, b.uv, b.c = [b.v[k] for k in used], [b.uv[k] for k in used], [b.c[k] for k in used]; b.f = [tuple(m[k] for k in f) for f in b.f]
    print(f"filtered {gone} degenerate or duplicate faces")


# ------------------------------------------------------------------------------------------------ texture tools
def noise(h, w, hm, wm, beta=1.0, lo=0.0, hi=1e9, seed=0):
    """Tileable isotropic noise around 0.5 for a band hm x wm metres; lo/hi in cycles per metre."""
    g = np.random.default_rng(seed); f = np.hypot(np.fft.fftfreq(h)[:, None] * h / hm, np.fft.rfftfreq(w)[None] * w / wm)
    amp = np.where((f >= max(lo, 1e-6)) & (f <= hi), 1 / np.maximum(f, 1e-3) ** beta, 0); a = np.fft.irfft2(amp * np.exp(2j * np.pi * g.random(f.shape)), (h, w))
    return np.clip((a - a.mean()) / (a.std() + 1e-12) * .18 + .5, 0, 1)


def blur(a, r):
    """Gaussian-like blur, wrapping."""
    fy, fx = np.fft.fftfreq(a.shape[0])[:, None], np.fft.rfftfreq(a.shape[1])[None]
    return np.fft.irfft2(np.fft.rfft2(a) * np.exp(-2 * (math.pi * r) ** 2 * (fx ** 2 + fy ** 2)), a.shape)


def normal_from(h, k):
    """Sobel normals of a height field. Image rows run down; green points up."""
    r = lambda y, x: np.roll(np.roll(h, y, 0), x, 1)
    dx = (r(-1, -1) + 2 * r(0, -1) + r(1, -1) - r(-1, 1) - 2 * r(0, 1) - r(1, 1)) / 8 * k; dy = (r(-1, -1) + 2 * r(-1, 0) + r(-1, 1) - r(1, -1) - 2 * r(1, 0) - r(1, 1)) / 8 * k
    n = np.dstack([-dx, dy, np.ones_like(h)]); return n / np.linalg.norm(n, axis=2, keepdims=True) * .5 + .5


def write_png(path, a):
    a = (np.clip(a, 0, 1) * 255 + .5).astype(np.uint8); h, w, c = a.shape; raw = np.zeros((h, w * c + 1), np.uint8)
    raw[:, 1:] = a.reshape(h, -1); raw[1:, 1:] -= a[:-1].reshape(h - 1, -1); raw[1:, 0] = 2
    ch = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + ch(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, {3: 2, 4: 6}[c], 0, 0, 0)) + ch(b"IDAT", zlib.compress(raw.tobytes(), 7)) + ch(b"IEND", b""))


# ------------------------------------------------------------------------------------------------ lettering: a small TrueType outline reader
class Font:
    def __init__(s, names, idx=0):
        for p in [Path(r) / n for n in names for r in ("/System/Library/Fonts/Supplemental", "/System/Library/Fonts", "/usr/share/fonts/truetype/dejavu", "C:/Windows/Fonts")]:
            if p.exists(): break
        else: raise FileNotFoundError(f"none of the fonts {names} is installed")
        b = s.b = p.read_bytes(); o = 0
        if b[:4] == b"ttcf": n = struct.unpack(">I", b[8:12])[0]; o = struct.unpack(f">{n}I", b[12:12 + 4 * n])[min(idx, n - 1)]
        s.t = {b[o + 12 + 16 * i:o + 16 + 16 * i].decode("latin1"): struct.unpack(">I", b[o + 20 + 16 * i:o + 24 + 16 * i])[0] for i in range(struct.unpack(">H", b[o + 4:o + 6])[0])}
        s.em, s.long = s.u("H", s.t["head"] + 18), s.u("h", s.t["head"] + 50); s.nh = s.u("H", s.t["hhea"] + 34); c = s.t["cmap"]; s.map = {}
        for i in range(s.u("H", c + 2)):
            q = c + s.u("I", c + 8 + 8 * i)
            if s.u("H", q) == 4:
                n = s.u("H", q + 6) // 2; a = lambda k: struct.unpack(f">{n}H", b[q + 14 + 2 * n * k + (2 if k else 0):q + 14 + 2 * n * (k + 1) + (2 if k else 0)])
                for k, (e, st, dl, ro) in enumerate(zip(a(0), a(1), a(2), a(3))):
                    for ch in range(st, min(e, 0x2200) + 1):
                        g = (ch + dl) & 65535 if ro == 0 else s.u("H", q + 16 + 6 * n + 2 * k + ro + 2 * (ch - st))
                        s.map.setdefault(ch, g if ro == 0 or g == 0 else (g + dl) & 65535)

    def u(s, f, o): return struct.unpack_from(">" + f, s.b, o)[0]

    def adv(s, g): return s.u("H", s.t["hmtx"] + 4 * min(g, s.nh - 1))

    def glyph(s, g):
        """Contours as [(x, y, on-curve)] in font units."""
        l = s.t["loca"]; a, b = (s.u("I", l + 4 * g), s.u("I", l + 4 * g + 4)) if s.long else (2 * s.u("H", l + 2 * g), 2 * s.u("H", l + 2 * g + 2))
        if a == b: return []
        p = s.t["glyf"] + a; n = s.u("h", p); p += 10; out = []
        if n < 0:
            while True:
                fl, gi = s.u("H", p), s.u("H", p + 2); p += 4
                if fl & 1: dx, dy = s.u("h", p), s.u("h", p + 2); p += 4
                else: dx, dy = s.u("b", p), s.u("b", p + 1); p += 2
                m = [1.0, 0.0, 0.0, 1.0]
                if fl & 8: m[0] = m[3] = s.u("h", p) / 16384; p += 2
                elif fl & 64: m[0], m[3] = s.u("h", p) / 16384, s.u("h", p + 2) / 16384; p += 4
                elif fl & 128: m = [s.u("h", p + 2 * k) / 16384 for k in range(4)]; p += 8
                out += [[(x * m[0] + y * m[2] + dx, x * m[1] + y * m[3] + dy, c) for x, y, c in k] for k in s.glyph(gi)]
                if not fl & 32: return out
        ends = [s.u("H", p + 2 * i) for i in range(n)]; p += 2 * n; p += 2 + s.u("H", p); fl = []
        while len(fl) <= ends[-1]:
            f = s.b[p]; p += 1; fl.append(f)
            if f & 8: fl += [f] * s.b[p]; p += 1
        ax = []
        for sh, same in ((2, 16), (4, 32)):
            v, c = 0, []
            for f in fl:
                if f & sh: v += s.b[p] if f & same else -s.b[p]; p += 1
                elif not f & same: v += s.u("h", p); p += 2
                c.append(v)
            ax.append(c)
        i = 0
        for e in ends: out.append([(ax[0][k], ax[1][k], fl[k] & 1) for k in range(i, e + 1)]); i = e + 1
        return out

    def outline(s, text, track=0.0, steps=8):
        """Flattened polygons in em units."""
        pen, out = 0.0, []
        for ch in text:
            g = s.map.get(ord(ch), 0)
            for c in s.glyph(g):
                q = []
                for (x0, y0, a), (x1, y1, b) in zip(c, c[1:] + c[:1]):
                    q.append((x0, y0, a))
                    if not a and not b: q.append(((x0 + x1) / 2, (y0 + y1) / 2, 1))
                k = next((j for j, t in enumerate(q) if t[2]), 0); q = q[k:] + q[:k]; q.append(q[0]); P = []; j = 0
                while j < len(q) - 1:
                    a = np.array(q[j][:2], float)
                    if q[j + 1][2]: P.append(a); j += 1
                    else: m, b = np.array(q[j + 1][:2], float), np.array(q[j + 2][:2], float); P += [a * (1 - t) ** 2 + 2 * m * t * (1 - t) + b * t * t for t in np.linspace(0, 1, steps + 1)[:-1]]; j += 2
                out.append(np.array(P) / s.em + (pen, 0))
            pen += s.adv(g) / s.em + track
        return out


FONTS = {"hum": ["Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"], "geo": ["Futura.ttc", "Century Gothic.ttf", "Arial.ttf", "DejaVuSans.ttf", "arial.ttf"], "serif": ["Georgia Bold.ttf", "Times New Roman Bold.ttf", "DejaVuSerif-Bold.ttf", "timesbd.ttf"],
         "narrow": ["Arial Narrow Bold.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"], "script": ["Brush Script.ttf", "Georgia Bold Italic.ttf", "DejaVuSerif-Bold.ttf", "georgiaz.ttf"], "round": ["Arial Rounded Bold.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"], "chalk": ["Chalkduster.ttf", "Comic Sans MS Bold.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "comicbd.ttf"]}


def font(k):
    if isinstance(FONTS[k], list): FONTS[k] = Font(FONTS[k])
    return FONTS[k]


def fill(shape, polys, ss=3):
    """Antialiased non-zero fill of pixel-space polygons (x right, y down)."""
    H, W = shape; m = np.zeros((H * ss, W * ss + 1), np.int32)
    for p in polys:
        p = np.asarray(p, float) * ss; q = np.roll(p, -1, 0)
        for (x0, y0), (x1, y1) in zip(p, q):
            if y0 == y1: continue
            s = 1 if y1 > y0 else -1
            if s < 0: x0, y0, x1, y1 = x1, y1, x0, y0
            a, b = max(0, math.ceil(y0 - .5)), min(H * ss, math.ceil(y1 - .5))
            if b > a: r = np.arange(a, b); x = np.clip(np.ceil(x0 + (r + .5 - y0) * (x1 - x0) / (y1 - y0) - .5), 0, W * ss).astype(int); np.add.at(m, (r, x), s)
    return (np.cumsum(m, 1)[:, :-1] != 0).reshape(H, ss, W, ss).mean((1, 3))


class Sheet:
    """Picture canvas: albedo, emission, height, roughness. Coordinates are local to one region."""
    def __init__(s, regions):
        s.reg = regions; s.a, s.e = np.full((N, N, 3), .5), np.zeros((N, N, 3)); s.h = np.full((N, N), .5); s.r = np.full((N, N), .45)

    def use(s, reg, col=None, em=0.0):
        x, y, w, h = s.reg[reg]; k = (slice(y, y + h), slice(x, x + w)); s.A, s.M, s.H, s.R = s.a[k], s.e[k], s.h[k], s.r[k]; s.w, s.ht = w, h
        if col is not None: s.rect(0, 0, w, h, col, em)
        return s

    def paint(s, m, col, em=0.0, h=None):
        c = np.array(col, float) / 255; m = m[..., None]; s.A[:] = s.A * (1 - m) + c * m; s.M[:] = s.M * (1 - m) + c * em * m
        if h is not None: s.H[:] = s.H * (1 - m[..., 0]) + h * m[..., 0]

    def rect(s, x, y, w, h, col, em=0.0, z=None):
        k = (slice(max(0, int(y)), max(0, int(y + h))), slice(max(0, int(x)), max(0, int(x + w)))); c = np.array(col, float) / 255; s.A[k] = c; s.M[k] = c * em
        if z is not None: s.H[k] = z

    def line(s, x0, y0, x1, y1, w, col, em=0.0):
        a, b, c, d = int(max(0, min(x0, x1) - w - 1)), int(max(0, min(y0, y1) - w - 1)), int(max(x0, x1) + w + 2), int(max(y0, y1) + w + 2); k = (slice(b, d), slice(a, c)); sub = s.A[k]
        if 0 in sub.shape[:2]: return
        yy, xx = np.mgrid[b:b + sub.shape[0], a:a + sub.shape[1]] + .5; L2 = max((x1 - x0) ** 2 + (y1 - y0) ** 2, 1e-6); t = np.clip(((xx - x0) * (x1 - x0) + (yy - y0) * (y1 - y0)) / L2, 0, 1)
        m = np.clip(w / 2 + .5 - np.hypot(xx - x0 - t * (x1 - x0), yy - y0 - t * (y1 - y0)), 0, 1)[..., None]; col = np.array(col, float) / 255; s.A[k] = sub * (1 - m) + col * m; s.M[k] = s.M[k] * (1 - m) + col * em * m

    def ball(s, x, y, rx, ry, col, em=.5, gloss=.25, flat=.35):
        """Shaded fruit, flower or bowl."""
        a, b, c, d = int(max(0, x - rx - 1)), int(max(0, y - ry - 1)), int(x + rx + 2), int(y + ry + 2); k = (slice(b, d), slice(a, c)); sub = s.A[k]
        if 0 in sub.shape[:2]: return
        yy, xx = np.mgrid[b:b + sub.shape[0], a:a + sub.shape[1]] + .5; u, v = (xx - x) / rx, (yy - y) / ry; r = np.hypot(u, v); m = np.clip((1 - r) * min(rx, ry) + .5, 0, 1)[..., None]
        z = np.sqrt(np.clip(1 - r * r, 0, 1)); L = np.clip(flat + (1 - flat) * (.60 * z - .38 * u - .55 * v), .12, 1.15)[..., None]; c2 = np.array(col, float) / 255 * L + gloss * np.clip(1 - np.hypot(u + .32, v + .42) * 3.2, 0, 1)[..., None]
        s.A[k] = sub * (1 - m) + np.clip(c2, 0, 1) * m; s.M[k] = s.M[k] * (1 - m) + np.clip(c2, 0, 1) * em * m; s.H[k] = s.H[k] * (1 - m[..., 0]) + (.3 + .7 * z) * m[..., 0]

    def disc(s, x, y, rx, ry=None):
        yy, xx = np.mgrid[0:s.ht, 0:s.w] + .5; ry = ry or rx; d = np.hypot((xx - x) / rx, (yy - y) / ry); return np.clip((1 - d) * min(rx, ry) + .5, 0, 1)

    def rrect(s, x, y, w, h, r):
        yy, xx = np.mgrid[0:s.ht, 0:s.w] + .5; qx, qy = np.abs(xx - x - w / 2) - w / 2 + r, np.abs(yy - y - h / 2) - h / 2 + r; return np.clip(r + .5 - np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) - np.minimum(np.maximum(qx, qy), 0), 0, 1)

    def text(s, f, body, x, y, w, h, track=0.0, fit=True, up=False):
        """Mask of a string fitted in the box x, y, w, h. fit: keep proportions and centre. up: read from bottom to top."""
        P = font(f).outline(body, track); A = np.concatenate(P); lo, hi = A.min(0), A.max(0); sz = hi - lo; a, b = (h, w) if up else (w, h)
        if fit:
            k = min(a / sz[0], b / sz[1]); na, nb = sz[0] * k, sz[1] * k; x, y = (x + (b - nb) / 2, y + (a - na) / 2) if up else (x + (a - na) / 2, y + (b - nb) / 2); a, b = na, nb
        Q = [(p - lo) / sz for p in P]
        return fill((s.ht, s.w), [np.c_[x + (1 - q[:, 1]) * b, y + (1 - q[:, 0]) * a] if up else np.c_[x + q[:, 0] * a, y + (1 - q[:, 1]) * b] for q in Q])

    def grain(s, k, seed):
        n = noise(s.ht, s.w, 1, s.w / s.ht, .9, 1, seed=seed) - .5; s.A[:] = np.clip(s.A * (1 + k * n)[..., None], 0, 1); return n

# ------------------------------------------------------------------------------------------------ picture helpers
W_ = (252, 250, 244)


def arc_text(s, f, body, cx, cy, r, size, col, em=0.0, mid=-math.pi / 2, track=.06, h=None):
    """Letters set round a circle; mid: where the word is centred. Words on the lower half stay upright."""
    fo = font(f); adv = [fo.adv(fo.map.get(ord(c), 0)) / fo.em + track for c in body]; tot = sum(adv); sg = 1 if mid < 0 else -1; pen, P = -tot / 2, []; rb = r if sg > 0 else r + size * .72
    for ch, a in zip(body, adv):
        t = mid + sg * (pen + a / 2) * size / r; pen += a; q = t + math.pi / 2 if sg > 0 else t - math.pi / 2; C, S_ = math.cos(q), math.sin(q); ox, oy = cx + rb * math.cos(t), cy + rb * math.sin(t)
        for o in fo.outline(ch): P.append([(ox + size * ((p[0] - (a - track) / 2) * C + p[1] * S_), oy + size * ((p[0] - (a - track) / 2) * S_ - p[1] * C)) for p in o])
    s.paint(fill((s.ht, s.w), P), col, em, h)


def ring_line(s, x, y, rx, ry, w, col, em=0.0, h=None):
    yy, xx = np.mgrid[0:s.ht, 0:s.w] + .5; d = np.abs(np.hypot((xx - x) / rx, (yy - y) / ry) - 1) * min(rx, ry); s.paint(np.clip(w / 2 + .5 - d, 0, 1), col, em, h)


def leaf_shape(s, x, y, L, wd, a, col):
    """One pointed leaf with a pale midrib, painted opaque into the cutout (height doubles as alpha)."""
    R = int(L) + 2; x0, y0 = int(x) - R, int(y) - R; k = (slice(max(0, y0), min(s.ht, y0 + 2 * R)), slice(max(0, x0), min(s.w, x0 + 2 * R)))
    if k[0].start >= k[0].stop or k[1].start >= k[1].stop: return                                    # wholly off the picture
    yy, xx = np.mgrid[k[0].start:k[0].stop, k[1].start:k[1].stop] + .5; c, n = math.cos(a), math.sin(a); u, v = ((xx - x) * c + (yy - y) * n) / L, (-(xx - x) * n + (yy - y) * c) / wd; lim = np.sqrt(np.clip(1 - u * u, 0, 1)) * (1 - .35 * u); m = np.clip((lim - np.abs(v)) * wd + .5, 0, 1) * (np.abs(u) < 1)
    shade = (.82 + .22 * (v > 0) + .25 * np.clip(1 - np.abs(v) * 5, 0, 1))[..., None]; s.A[k] = s.A[k] * (1 - m[..., None]) + np.clip(np.array(col) / 255 * shade, 0, 1) * m[..., None]; s.H[k] = np.maximum(s.H[k], m)


def frame_rect(s, x, y, w, h, t, col, em=0.0):
    for q in ((x, y, w, t), (x, y + h - t, w, t), (x, y, t, h), (x + w - t, y, t, h)): s.rect(*q, col, em)


# ------------------------------------------------------------------------------------------------ signage sheet
def tex_signage():
    s = Sheet(SREG); s.a[:] = .08; g = np.random.default_rng(3549); CRM, YEL, PINKN, CYN = (246, 236, 208), (248, 208, 70), (255, 84, 110), (110, 226, 255)
    s.use("BNI", (128, 34, 38), .10); frame_rect(s, 0, 0, 640, 400, 6, (96, 24, 28), .05); s.paint(s.text("script", "Bread and Ink", 40, 48, 560, 150), (255, 150, 150), 1.0); s.paint(s.text("geo", "CAFE", 150, 244, 340, 92, .10), (216, 250, 214), .95)                        # neon script over neon capitals
    s.use("ATM", (206, 200, 178), .16); gr = noise(s.ht, s.w, 2, 4, 1.0, 1, seed=8); s.A[:] *= (.90 + .2 * (gr - .5))[..., None]; GRN, CRT = (150, 152, 120), (226, 222, 204)
    for x, y, w, h in ((0, 0, 230, 96), (474, 0, 230, 96), (0, 110, 150, 190), (160, 110, 150, 290), (480, 110, 224, 70)): s.rect(x, y, w, h, tuple(int(c * .93) for c in GRN), .14)
    for t, f, x, y, w, h, c in (("HAWTHORNE", "serif", 180, 24, 400, 62, (92, 92, 74)), ("URBAN FAMILY HOME", "narrow", 486, 124, 210, 40, CRT), ("1", "serif", 30, 128, 90, 150, CRT), ("GROW", "serif", 560, 200, 130, 60, (92, 92, 74)), ("NATURE", "serif", 20, 314, 250, 36, (92, 92, 74)), ("CULTURE", "serif", 20, 356, 250, 34, (92, 92, 74)), ("GROW", "serif", 500, 330, 180, 54, CRT)): s.paint(s.text(f, t, x, y, w, h), c, .16)
    for i in range(18): s.rect(486, 272 + 3 * i, int(g.integers(120, 210)), 1, (110, 110, 92), .1)
    s.use("JACK", (246, 196, 52), .42); [s.ball(20 + 44 * i + 22 * (j % 2), 18 + 40 * j, 4, 4, (255, 246, 210), .6, 0, 1) for i in range(16) for j in range(10)]; K_ = (62, 62, 68); pt = [(96, 120), (170, 176), (214, 76), (282, 160), (352, 50), (422, 160), (490, 76), (534, 176), (608, 120), (566, 336), (138, 336)]
    s.paint(fill((400, 704), [pt]), W_, .7); cx, cy = 352, 214; s.paint(fill((400, 704), [[(cx + (x - cx) * .94, cy + (y - cy) * .93) for x, y in pt]]), K_, .1); [s.ball(x, y, 15, 15, W_, .7, 0, 1) for x, y in ((96, 112), (214, 66), (352, 40), (490, 66), (608, 112))]; s.paint(s.text("script", "Fabulous", 262, 140, 180, 50), W_, .9); s.paint(s.text("narrow", "JACKPOT", 176, 196, 352, 78, .03), W_, .95); s.paint(s.text("geo", "RECORDS", 218, 286, 268, 32, .28), W_, .9)
    s.use("REDL", (34, 14, 16), .05); frame_rect(s, 8, 8, 1008, 144, 5, (226, 60, 60), .8); s.paint(s.text("serif", "THE RED LIGHT", 40, 26, 944, 72, .05), (255, 76, 70), 1.0); s.paint(s.text("geo", "CLOTHING EXCHANGE", 250, 112, 524, 26, .20), CRM, .9)
    s.use("MOCHIS", (244, 206, 66), .34); x = np.arange(1024); edge = 26 + 12 * np.sin(x / 40.0) + 10 * np.sin(x / 23.0 + 1); yy = np.arange(160)[:, None]; s.paint(np.clip(edge[None] - yy + .5, 0, 1) * np.ones((160, 1)), W_, .5)
    for k in range(7): a = k * 2 * math.pi / 7; s.ball(300 + 34 * math.cos(a), 92 + 34 * math.sin(a), 22, 22, (238, 150, 130), .45, .15, .7)
    s.paint(s.disc(300, 92, 15), (244, 206, 66), .34); s.paint(s.text("round", "MOCHINUT", 366, 54, 480, 78, .03), (66, 42, 34), .1)
    s.use("AWEGG", (26, 26, 28), .02); [s.paint(s.text("narrow", t, x, 26, w, 46, .05), W_, .5) for t, x, w in (("COFFEE", 90, 190), ("BREAKFAST SANDWICHES", 400, 620), ("MIMOSAS", 1180, 230))]
    s.use("AWWOK", (30, 30, 32), .02); s.paint(s.text("serif", "FROG & SNAIL", 110, 26, 300, 44, .08), (56, 56, 58), .03)                                                                    # ghost of the previous tenant, as in the photo
    for reg, bg, fg, f, t, em in (("METROS", (40, 40, 46), W_, "geo", "METRO BOUTIQUE", .9), ("REYN", (236, 236, 232), (36, 60, 110), "serif", "REYNOLDS OPTICAL", .15), ("TWILLS", (52, 64, 62), CRM, "geo", "TWILL", .8), ("TLES", (238, 230, 208), (216, 70, 52), "round", "TENDER LOVING EMPIRE", .3),
                                  ("THAIS", (98, 28, 34), (250, 214, 130), "serif", "MEE GIN THAI SOUL KITCHEN", .8), ("COMMS", (24, 24, 28), (226, 222, 212), "geo", "COMMUNION", .7), ("OROS", (36, 42, 54), (232, 196, 120), "geo", "ORO  +  STARFLOWER", .8), ("CIDERS", (38, 48, 64), (246, 200, 92), "narrow", "PORTLAND CIDER HOUSE", .9),
                                  ("MOBERS", (246, 244, 238), (214, 80, 120), "round", "MOBERI", .5), ("JADES", (38, 50, 60), (132, 226, 180), "serif", "JADE RABBIT", .95), ("DOUG", (150, 146, 138), (70, 66, 62), "serif", "DOUGLAS BLDG", 0), ("AW1430", (118, 104, 48), W_, "hum", "1430", .2), ("AWWAF", (150, 26, 32), W_, "narrow", "WAFFLES", .5)):
        s.use(reg, bg, .10 if em else 0); s.paint(s.text(f, t, 24, 20, s.w - 48, 56, .04), fg, em)
    s.use("WAFB", (70, 130, 206), .30); yy = np.arange(384)[:, None] / 384; s.A[:] = s.A * (1 - .5 * (1 - yy))[..., None] + np.array([.1, .2, .42]) * (.5 * (1 - yy))[..., None]; s.M[:] = s.A * .3
    for dx, dy, c in ((4, 5, (40, 44, 60)), (0, 0, (250, 222, 90))): s.paint(s.text("round", "The Waffle", 30 + dx, 120 + dy, 260, 70), c, .6); s.paint(s.text("round", "Window", 44 + dx, 206 + dy, 232, 70), c, .6)
    s.rect(112, 34, 96, 66, (226, 164, 74), .5); [s.rect(112 + 24 * i, 34, 4, 66, (170, 106, 40), .3) for i in range(5)]; [s.rect(112, 34 + 21 * i, 96, 4, (170, 106, 40), .3) for i in range(4)]; s.paint(s.text("hum", "BREAD AND INK", 50, 318, 220, 24), W_, .6)
    s.use("JADEB", (30, 40, 46), .05); s.paint(s.disc(128, 128, 92), (122, 220, 174), .7); s.ball(128, 150, 40, 36, (246, 248, 244), .8, 0, .9); [s.ball(128 + 16 * k, 92, 10, 34, (246, 248, 244), .8, 0, .9) for k in (-1, 1)]; s.paint(s.text("serif", "JADE", 48, 248, 160, 50), (122, 220, 174), .95); s.paint(s.text("serif", "RABBIT", 36, 312, 184, 46), (122, 220, 174), .95)
    s.use("GRID", (60, 132, 208), .30); yy, xx = np.mgrid[0:384, 0:448] + .5; d = np.hypot((xx - 224) / 206, (yy - 192) / 170); s.paint(np.clip((1 - d) * 170, 0, 1), (28, 50, 96), .2); ring_line(s, 224, 192, 206, 170, 9, (255, 92, 78), 1.0); ring_line(s, 224, 192, 186, 150, 5, (255, 140, 120), .9); s.paint(s.text("script", "Little", 120, 74, 208, 92), W_, .95); s.paint(s.text("round", "GRIDDLE", 66, 176, 316, 76), (255, 104, 84), 1.0); s.paint(s.text("geo", "BREAKFAST", 126, 276, 196, 26, .14), W_, .85)
    s.use("WMENU", (38, 36, 36), .08); frame_rect(s, 0, 0, 320, 384, 9, (150, 104, 62), .15); s.paint(s.text("chalk", "WAFFLES", 50, 22, 220, 44), YEL, .8); DISH = ("Sugar Liege", "Berries & Cream", "Banana Nutella", "Brie & Basil", "Three Bs", "Ham & Cheese", "Farm Fresh", "Coffee")
    for i, t in enumerate(DISH): P = font("hum").outline(t); w = max(p[:, 0].max() for p in P); s.paint(fill((384, 320), [np.c_[28 + p[:, 0] * 24, 104 + 33 * i - p[:, 1] * 24] for p in P]), (240, 236, 224), .7); s.rect(262, 90 + 33 * i, 30, 8, YEL, .6)
    for reg, bg, fg, ls in (("AF1", (34, 34, 36), W_, ("KOREAN", "KIMBAP", "BOWLS", "OPEN")), ("AF2", (40, 38, 38), (250, 222, 90), ("WAFFLES", "TO GO", "AROUND", "BACK")), ("AF3", (236, 230, 214), (40, 60, 90), ("SHOP", "LOCAL", "HAW-", "THORNE"))):
        s.use(reg, (70, 50, 36), .02); s.rect(12, 12, s.w - 24, 360, bg, .14); [s.paint(s.text("round" if reg != "AF2" else "chalk", t, 28, 34 + 82 * i, s.w - 56, 54), fg, .35) for i, t in enumerate(ls)]
    PO = (((40, 40, 48), "DUNE", (230, 120, 90)), ((246, 222, 60), "SURF", (30, 30, 30)), ((210, 60, 60), "SOUL", W_), ((60, 110, 160), "LIVE", YEL), ((236, 234, 226), "JAZZ", (190, 40, 44)), ((90, 50, 110), "NITE", (120, 230, 220)), ((240, 240, 236), "WE SHIP", (180, 30, 34)), ((44, 104, 72), "MENU", W_))
    for i, (bg, t, fg) in enumerate(PO):
        s.use(f"PO{i}", bg, .30); yy, xx = np.mgrid[0:256, 0:192] + .5; r = noise(256, 192, 4, 3, 1.2, .3, seed=40 + i); s.A[:] *= (.7 + .6 * r)[..., None]; s.M[:] = s.A * .3; s.ball(96, 104, 50, 50, tuple(int(c * .7 + 50) for c in fg), .35, .1, .6); s.ball(96, 96, 22, 28, bg, .3, 0, .6); s.paint(s.text("narrow", t, 20, 186, 152, 44), fg, .6); frame_rect(s, 0, 0, 192, 256, 4, W_, .3)
    s.use("OPEN", (14, 14, 18), 0); ring_line(s, 128, 64, 112, 52, 7, CYN, 1.0); s.paint(s.text("round", "OPEN", 52, 38, 152, 50), (255, 70, 60), 1.0); s.use("CLOSED", (238, 234, 224), .2); frame_rect(s, 6, 6, 244, 116, 5, (190, 36, 36), .3); s.paint(s.text("hum", "CLOSED", 28, 34, 200, 60), (190, 36, 36), .3)
    s.use("WOKD", (238, 238, 234), .1); s.paint(s.text("geo", "WOK DONG KIMBAP", 20, 42, 472, 42, .22), (40, 40, 42), 0)
    s.use("STRIPE", (168, 28, 34), .04); xx = np.arange(512); k = (xx % 32) < 4; s.A[:, k] = np.array((236, 190, 170)) / 255; s.A[:] *= (.88 + .2 * noise(256, 512, 2, 4, .8, 1, seed=6))[..., None]; s.M[:] = s.A * .05
    s.use("CORRG", (176, 168, 70)); xx = np.arange(512); rib = .72 + .28 * np.abs(np.sin(xx * math.pi / 32)); rust = np.clip((noise(256, 512, 2, 4, 1.2, .5, seed=7) - .48) * 4, 0, 1)[..., None]; s.A[:] = (s.A * (1 - rust) + np.array((140, 84, 40)) / 255 * rust) * rib[None, :, None]
    s.use("PEEL", (46, 48, 48)); p = noise(256, 512, 2, 4, 1.1, .6, seed=17); yy = np.mgrid[0:256, 0:512][0] / 256; m = np.clip((p - .60 + .10 * (yy - .5)) * 14, 0, 1); s.paint(m, (40, 168, 116), .02)
    s.use("GOODS", (54, 48, 44), .25)
    for i in range(64):                                 # record sleeves seen from above, packed front to back
        x = i * 8; c = np.clip(g.uniform(40, 245, 3), 0, 255); s.rect(x, 12, 7, 232, c, .35); s.rect(x, 12, 7, 20, np.clip(c * .6, 0, 255), .3)
    [s.rect(128 * k, 0, 6, 256, (150, 104, 62), .2) for k in range(5)]
    for n, i in SWATCH.items():
        c, e = {"white": ((250, 250, 246), 1.0), "warm": ((255, 220, 164), 1.0), "red": ((206, 44, 40), .6), "teal": ((70, 190, 206), .8), "ink": ((26, 24, 24), .1), "amber": ((244, 196, 96), .8), "pink": ((255, 90, 170), 1.0), "green": ((120, 255, 150), 1.0)}[n]; k = (slice(SW_Y, SW_Y + 64), slice(i * 64, i * 64 + 64)); s.a[k] = np.array(c) / 255; s.e[k] = np.array(c) / 255 * e
    return np.clip(s.a, .004, 1), normal_from(s.h, 2.0), np.dstack([np.ones((N, N)), s.r, np.zeros((N, N))]), np.clip(s.e, 0, 1)


# ------------------------------------------------------------------------------------------------ cutout sheet: decals, ivy, lettering on glass
def tex_cutouts():
    """Albedo with alpha, and emission. The height channel of the canvas is the alpha."""
    s = Sheet(CREG); s.h[:] = 0; s.a[:] = .5; g = np.random.default_rng(36)
    K_, YO, CR = (28, 26, 26), (246, 206, 98), (250, 240, 214)
    s.use("EGG", K_)                                    # ribbon behind a fried egg, three bars, FRIED EGG / I'M IN LOVE
    t = np.linspace(0, 2 * math.pi, 60, endpoint=False); blob = [(430 + (168 + 12 * math.sin(3 * a + 1)) * math.cos(a), 236 + (222 + 10 * math.sin(4 * a)) * math.sin(a)) for a in t]; rib = [(14, 148), (120, 124), (150, 168), (640, 84), (630, 60), (754, 44), (716, 112), (752, 176), (660, 196), (90, 300), (18, 262), (58, 206)]
    for P, c in ((rib, CR), ([(384 + (x - 384) * .965, 170 + (y - 170) * .92) for x, y in rib], YO)): s.paint(fill((480, 768), [P]), c, .5, 1)
    s.paint(fill((480, 768), [blob]), YO, .5, 1); s.paint(fill((480, 768), [[(430 + (x - 430) * .95, 236 + (y - 236) * .96) for x, y in blob]]), (252, 250, 244), .75, 1); s.paint(s.disc(430, 120, 78, 58), YO, .7, 1)
    s.rect(84, 190, 606, 118, CR, .6, 1); s.paint(s.text("narrow", "FRIED EGG", 96, 200, 582, 98, .04), K_, 0, 1); [s.rect(x, 322 + 24 * i, 132, 14, K_, 0, 1) for x in (84, 560) for i in range(3)]; s.rect(226, 316, 322, 66, CR, .6, 1); s.paint(s.text("narrow", "I'M IN LOVE", 236, 324, 302, 50, .04), K_, 0, 1)
    s.use("KORE", W_); s.paint(s.text("script", "Korean", 16, 10, 480, 150), W_, .5, 1); s.paint(s.text("script", "Kim-bap", 130, 168, 300, 76), W_, .5, 1)
    s.use("JBAND", (206, 210, 204)); [s.paint(s.text("narrow", t_, 12 + 192 * i, 22, 168, 52), (206, 210, 204), .35, 1) for i, t_ in enumerate(("VINYL AND CD", "OPEN DAILY", "NEW AND USED", "BUYING DAILY"))]; [s.paint(s.disc(192 * i + 2, 48, 4), (206, 210, 204), .3, 1) for i in range(1, 4)]
    s.use("BIW", W_); s.paint(s.text("script", "Bread and Ink", 10, 8, 364, 84), (226, 96, 90), .5, 1); s.paint(s.text("narrow", "CAFE", 100, 100, 184, 62, .08), W_, .5, 1); s.paint(s.text("hum", "BREAKFAST  LUNCH", 80, 180, 224, 22), W_, .4, 1); s.paint(s.text("hum", "DINNER  ESPRESSO", 80, 212, 224, 22), W_, .4, 1)
    s.use("EGGD", CR); s.paint(s.text("narrow", "NOW OPEN", 60, 20, 264, 70), CR, .5, 1); s.paint(s.text("narrow", "7:30 A.M.", 40, 110, 304, 84), YO, .5, 1)
    s.use("BLM", W_); [s.paint(s.text("narrow", t_, 12, 14 + 70 * i, 230, 54), W_, .4, 1) for i, t_ in enumerate(("BLACK", "LIVES", "MATTER"))]
    s.use("EGGL", CR); s.paint(s.disc(128, 112, 104), K_, .0, 1); ring_line(s, 128, 112, 98, 98, 5, CR, .5, 1); s.ball(128, 112, 52, 48, (252, 250, 244), .6, 0, .95); s.ball(132, 108, 22, 21, (248, 190, 50), .6, .2, .8); arc_text(s, "narrow", "FRIED EGG", 128, 112, 66, 24, CR, .5, track=.06, h=1); arc_text(s, "narrow", "I'M IN LOVE", 128, 112, 66, 22, CR, .5, math.pi / 2, .06, 1)
    s.use("FRESH", K_); s.paint(s.text("script", "fresh eggs", 10, 6, 490, 116), K_, 0, 1); s.use("SIZE", K_); s.paint(s.text("narrow", "SIZE: ___", 10, 10, 220, 46), K_, 0, 1); s.paint(s.text("narrow", "GRADE: __", 10, 70, 220, 46), K_, 0, 1)
    s.use("GARM", (200, 200, 200)); s.M[:] = 0          # vintage shirts on hangers along a rail
    s.rect(0, 20, 1280, 6, (70, 66, 64), .05, 1); COL = ((236, 232, 226), (200, 60, 54), (70, 110, 160), (226, 176, 74), (120, 150, 96), (230, 130, 90), (240, 214, 200), (84, 66, 120), (40, 42, 50), (176, 90, 120)); x = 10
    for i in range(13):
        w = 90; c = np.array(COL[int(g.integers(10))], float); cx = x + w / 2; tail = 330 + int(g.integers(-50, 60)); s.line(cx, 24, cx, 44, 4, (60, 58, 56)); s.H[22:46, int(cx) - 2:int(cx) + 3] = 1
        shp = [(cx - 14, 48), (cx + 14, 48), (cx + 42, 66), (cx + 47, 200), (cx + 32, 204), (cx + 29, 112), (cx + 33, tail), (cx - 33, tail), (cx - 29, 112), (cx - 32, 204), (cx - 47, 200), (cx - 42, 66)]; m = fill((416, 1280), [shp]); pat = int(g.integers(4)); yy, xx = np.mgrid[0:416, 0:1280]
        tone = {0: np.ones((416, 1280)), 1: .8 + .2 * (((xx - cx) // 7) % 2), 2: .78 + .22 * ((yy // 12) % 2), 3: .7 + .6 * noise(416, 1280, 6, 18, .6, .8, seed=90 + i)}[pat] * (.86 + .14 * np.cos((xx - cx) / 6.5)); k = m > .4; s.A[k] = np.clip(c / 255 * tone[k][:, None], 0, 1); s.M[k] = s.A[k] * .42; s.H[k] = 1; s.line(cx, 52, cx, tail - 6, 2, tuple(c * .6), .1); x += 97
    s.use("RAZOR", (186, 190, 194)); [ring_line(s, 24 + 30 * i, 112, 46, 74, 3.2, (186, 190, 194), 0, 1) for i in range(25)]; s.line(0, 150, 768, 150, 3, (150, 154, 158)); s.H[148:153] = 1
    for reg, mode in (("LEAD", 0), ("LEADN", 1)):       # leaded transom lights: square quarries below a pointed or round arch
        s.use(reg, (96, 100, 98)); n = 4 if mode == 0 else 3
        for i in range(1, n): s.rect(256 * i / n - 1.5, 0 if mode else 74, 4, 224, (96, 100, 98), 0, 1)
        for j in range(1, 5): s.rect(0, 224 * j / 5 + 20, 256, 4, (96, 100, 98), 0, 1)
        if mode == 0: [ring_line(s, c_, 74, 64, 64, 4, (96, 100, 98), 0, 1) for c_ in (64, 192)]; s.H[80:, :] = np.where((np.arange(256)[None] % 64 < 4) | ((np.arange(144)[:, None] + 15) % 45 < 4), 1, 0)
        else: ring_line(s, 128, 90, 112, 82, 4, (96, 100, 98), 0, 1)
    FOL = ((96, 146, 44), (74, 122, 36), (122, 170, 58), (58, 98, 34)); s.use("BASKET", FOL[1]); [leaf_shape(s, 128 + g.normal(0, 46), 90 + g.normal(0, 34), 18, 8, g.uniform(0, 6.3), np.array(FOL[int(g.integers(4))])) for _ in range(150)]; [s.ball(128 + g.normal(0, 44), 92 + g.normal(0, 30), 9, 9, c_, 0, .1, .7) for c_ in ((206, 60, 110), (240, 120, 150), (250, 230, 240)) * 9]; s.line(128, 0, 70, 80, 3, (50, 50, 50)); s.line(128, 0, 186, 80, 3, (50, 50, 50))

    def ivyleaf(x, y, r, c):                            # three-lobed Boston ivy leaf, pointing down
        for a, L in ((math.pi / 2, 1.0), (math.pi / 2 - .75, .78), (math.pi / 2 + .75, .78)): leaf_shape(s, x + .45 * r * math.cos(a), y + .45 * r * math.sin(a), r * .62 * L, r * .34, a, c)
    for reg in ("IVY", "IVYF"):
        s.use(reg, FOL[3]); W, H = s.w, s.ht
        if reg == "IVY": s.H[:] = 1; s.A[:] *= (.35 + .5 * noise(H, W, 2.6, 3.9, .6, 2, seed=12))[..., None]
        depth = H * (.34 + .34 * noise(4, W, .05, 3.9, 1.0, .3, seed=13)[0]) + 40; pts_ = []
        for _ in range(1250 if reg == "IVY" else 700):
            x = g.uniform(0, W); y = g.uniform(-8, H) if reg == "IVY" else g.uniform(-8, 1) + depth[int(x) % W] * math.sqrt(g.random()); pts_.append((y, x))
        if reg == "IVYF":
            for _ in range(16): x = g.uniform(10, W - 10); L = depth[int(x)] + g.uniform(60, 190); pts_ += [(y, x + 7 * math.sin(y / 17)) for y in np.arange(depth[int(x)] - 30, min(L, H - 16), 17)]
        for y, x in sorted(pts_): c = np.array(FOL[int(g.integers(4))]) * g.uniform(.75, 1.3); c = np.array((176, 78, 46)) if g.random() < .012 else c; [ivyleaf(x + o, y, g.uniform(15, 22), c) for o in ((0,) if 24 < x < W - 24 else (0, W if x < W / 2 else -W))]
    for i, (tone, L, wd, n) in enumerate((((74, 104, 48), 30, 11, 260), ((58, 86, 46), 22, 12, 330))):
        s.use(f"LEAF{i}", tone); c = 256
        for k in range(7): a = -math.pi / 2 + (k - 3) * .2; x1, y1 = c + 230 * math.cos(a), 512 + 320 * math.sin(a); s.line(c, 512, x1, y1, 5, (84, 66, 46)); yy, xx = np.mgrid[0:512, 0:512] + .5; dx, dy = x1 - c, y1 - 512; t = np.clip(((xx - c) * dx + (yy - 512) * dy) / (dx * dx + dy * dy), 0, 1); s.H[np.hypot(xx - c - t * dx, yy - 512 - t * dy) < 2.5] = 1
        for _ in range(n): r, a = math.sqrt(g.random()), g.uniform(0, 2 * math.pi); x, y = c + 208 * r * math.cos(a), 264 + 216 * r * math.sin(a); leaf_shape(s, x, y, L * g.uniform(.7, 1.2), wd * g.uniform(.8, 1.2), math.atan2(y - 420, x - c) + g.normal(0, .5), np.array(tone) * g.uniform(.65, 1.45))
    s.use("MAPLE", (150, 36, 56))                       # weeping red Japanese maple
    for _ in range(420): a = g.uniform(math.pi, 2 * math.pi); r = math.sqrt(g.random()); x, y = 256 + 236 * r * math.cos(a), 300 + 260 * r * math.sin(a) + 120 * r * r * abs(math.cos(a)); leaf_shape(s, x, y, 24 * g.uniform(.7, 1.2), 5, math.pi / 2 + (x - 256) / 300 + g.normal(0, .5), np.array((168, 40, 62)) * g.uniform(.6, 1.4))
    s.use("CEDAR", (46, 76, 40)); yy, xx = np.mgrid[0:512, 0:384] + .5; half = 128 * np.sqrt(np.clip(yy / 150, 0, 1)) * (1 - .12 * np.clip((yy - 330) / 180, 0, 1)) + 16 * (noise(512, 384, 4, 3, .8, 1, seed=71) - .5) * 2; s.H[:] = np.clip(half - np.abs(xx - 192), 0, 1) * (yy > 6); s.A[:] *= (.55 + .9 * noise(512, 384, 4, 3, .4, 4, seed=72))[..., None]; [leaf_shape(s, 192 + g.uniform(-1, 1) * 118 * min(1, math.sqrt(y / 150)), y, 20, 4, -math.pi / 2 + g.normal(0, .35), np.array((62, 98, 50)) * g.uniform(.6, 1.5)) for y in g.uniform(24, 505, 420)]
    s.use("LAV", (92, 120, 76)); [leaf_shape(s, 192 + g.normal(0, 74), 256 - (L := g.uniform(50, 112)), L, 3.5, -math.pi / 2 + g.normal(0, .25), np.array((98, 128, 84)) * g.uniform(.7, 1.3)) for _ in range(150)]; [s.ball(192 + g.normal(0, 84), g.uniform(30, 110), 5, 11, (128, 104, 170), 0, 0, .8) for _ in range(40)]
    s.use("GAUGE", (120, 124, 126)); [s.rect(20 + 92 * i, 60, 66, 120, (132, 136, 138), 0, 1) for i in range(4)]; [s.ball(53 + 92 * i, 96, 26, 26, (206, 210, 210), 0, .2, .7) for i in range(4)]; s.rect(0, 196, 384, 9, (96, 100, 102), 0, 1); [s.rect(48 + 92 * i, 180, 9, 76, (96, 100, 102), 0, 1) for i in range(4)]
    s.use("DONUT", (214, 150, 90)); [s.ball(128 + 72 * math.cos(k * math.pi / 4), 128 + 72 * math.sin(k * math.pi / 4), 44, 44, (226, 160, 92), .2, .2, .6) for k in range(8)]; s.H[np.hypot(*(np.mgrid[0:256, 0:256] - 128.0)) < 34] = 0
    for t_ in ("3541", "3549", "3557", "3566", "3574", "3590", "3610", "3638"): dark = t_ == "3574"; c = (70, 70, 74) if dark else W_; s.use(f"N{t_}", c); s.paint(s.text("geo", t_, 8, 30, 144, 68), c, 0 if dark else .4, 1)
    s.use("STR", (40, 38, 36)); xs = np.arange(0, 768, 2.0); ys = 20 + 34 * np.abs(np.sin(xs * math.pi / 192)) ** 1.0; [(s.line(a, b, a + 2.2, d, 2.5, (40, 38, 36)), s.H.__setitem__((slice(int(b) - 1, int(d) + 3 if d > b else int(b) + 2), slice(int(a), int(a) + 3)), 1)) for a, b, d in zip(xs, ys, np.r_[ys[1:], ys[-1]])]; [s.ball(x, 20 + 34 * abs(math.sin(x * math.pi / 192)) + 12, 8, 10, (255, 222, 150), 1.0, .2, .95) for x in range(16, 768, 32)]
    return np.dstack([np.clip(s.a, .004, 1), np.clip(s.h, 0, 1)]), np.clip(s.e, 0, 1)


# ------------------------------------------------------------------------------------------------ interior sheet
def ramp(t, *cols):
    """Blend through sRGB byte colours with t in 0..1."""
    C_ = np.array(cols, float) / 255; t = np.clip(t, 0, 1) * (len(C_) - 1); i = np.minimum(t.astype(int), len(C_) - 2); f = (t - i)[..., None]; return C_[i] * (1 - f) + C_[i + 1] * f


def tex_interior():
    s = Sheet(IREG); g = np.random.default_rng(3590); bands, rows = SHEETS["HW_Interior"]
    for k, (h, hm, wm, _) in bands.items():
        y0, y1 = rows[k]; fine, mid = noise(h, N, hm, wm, .3, 12, seed=21), noise(h, N, hm, wm, 1.3, .3, seed=22); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N)); em = .30
        if k == "FLOORW": pl = (y // 16).astype(int); gr = noise(h, N, hm * 9, wm, 1.0, .4, seed=23); t = g.random((8, 8))[pl % 8, ((x + pl * 611) // 256) % 8]; a = np.array([.58, .40, .26]) * (.72 + .30 * t + .34 * (gr - .5))[..., None]; a[(y % 16 < 1) | ((x + pl * 611) % 256 < 2)] *= .55; h_, r_ = gr, .42
        elif k == "FLOORC": a = (np.array([.60, .58, .55]) * (.86 + .34 * (mid - .5) + .14 * (fine - .5))[..., None]); h_, r_ = .2 * fine, .32
        elif k == "PLASTER": a = (one * (.90 + .06 * mid))[..., None] * np.array([1, .985, .96]); h_, r_, em = .2 * fine, .9, np.array([.66, .55, .37])
        elif k == "WALNUT": gr = noise(h, N, hm * .5, wm * 9, 1.1, .4, seed=25); pn = x % 128; fr = (pn < 12) | (y < 10) | (y > h - 12); a = np.array([.86, .80, .74]) * (.62 + .62 * gr)[..., None]; a[fr] *= 1.12; a[(np.abs(pn - 12) < 1.5) | (np.abs(y - 10) < 1)] *= .5; h_, r_ = .3 * gr + .5 * fr, .40
        else: cw, ch = 32, 16; rw = y // ch; xs = (x + (rw % 2) * 16) % cw; j = np.minimum(np.minimum(xs, cw - xs), np.minimum(y % ch, ch - y % ch)) < 1.2; a = (one * (.93 + .06 * (mid - .5)))[..., None] * np.array([1, 1, .98]); a[j] = (.66, .65, .62); h_, r_, em = (~j) * .8, .18, .40
        s.a[y0:y1], s.e[y0:y1], s.h[y0:y1], s.r[y0:y1] = np.clip(a, .004, 1), np.clip(a, 0, 1) * em, h_, r_
    WOODS, DARKW = (150, 100, 62), (84, 56, 40)

    def base(reg, wall, em=.52, floor=(120, 84, 56), rail=None):
        """Room seen from the street: wall, ceiling light, skirting."""
        s.use(reg, wall, em); W, H = s.w, s.ht; yy, xx = np.mgrid[0:H, 0:W] + .5; f = .82 + .30 * np.exp(-((yy - 60) / 110) ** 2); s.A[:] *= f[..., None]; s.M[:] = s.A * em; s.rect(0, 0, W, 10, (255, 244, 222), .9); s.rect(0, H - 26, W, 26, floor, .25)
        if rail: s.rect(0, H - 116, W, 90, rail, .28); s.rect(0, H - 120, W, 5, tuple(min(255, int(c * 1.3)) for c in rail), .35)

    def shelves(x, y, w, h, n, pal, kind="box", wood=WOODS, em=.5):
        """Stocked shelves; kind sets the silhouette of the goods."""
        s.rect(x, y, w, h, tuple(int(c * .55) for c in wood), .2); st = h / n
        for r in range(n):
            b = y + st * (r + 1) - 5; s.rect(x, b, w, 5, wood, .4); p = x + 4
            while p < x + w - 8:
                c = np.clip(np.array(pal[int(g.integers(len(pal)))]) * g.uniform(.8, 1.15), 0, 255); q = {"box": g.uniform(8, 22), "bottle": 9, "book": g.uniform(3, 7), "ball": 16, "shoe": 22}[kind]; hh = st * g.uniform(.45, .8); q = min(q, x + w - 3 - p)
                if kind == "ball": s.ball(p + q / 2, b - q * .45, q * .48, q * .45, c, em, .2, .5)
                elif kind == "bottle": s.rect(p, b - hh * .68, q - 2, hh * .68, c, em); s.rect(p + 2, b - hh, q - 6, hh * .35, c, em)
                elif kind == "shoe": s.ball(p + q * .5, b - 5, q * .5, 5, c, em, .1, .6); s.rect(p, b - 13, q * .4, 10, c, em)
                else: s.rect(p, b - hh, q - 1.5, hh, c, em)
                p += q + (1 if kind == "book" else 3)

    def art(x, y, w, h, c, fr=(60, 44, 34)): s.rect(x, y, w, h, fr, .2); s.rect(x + 4, y + 4, w - 8, h - 8, c, .5); s.ball(x + w * .5, y + h * .58, w * .24, h * .22, np.clip(np.array(c) * .6 + 30, 0, 255), .45, 0, .7)

    def bulbs(n, y, r=8, c=(255, 226, 168)): [(s.rect(s.w * (i + .5) / n - 1, 0, 2, y, (40, 38, 36)), s.ball(s.w * (i + .5) / n, y + r, r, r, c, 1.0, .1, .95)) for i in range(n)]

    def rail(x, y, w, h, n):
        s.rect(x, y, w, 4, (180, 180, 184), .4); [s.rect(x + w * i / n + 1, y + 5, w / n - 1, h * g.uniform(.75, 1), np.clip(g.uniform(40, 235, 3), 0, 255), .42) for i in range(n)]

    def menu(x, y, w, h, title, n, bg=(36, 34, 34), fg=(250, 214, 110)):
        s.rect(x, y, w, h, bg, .1); s.paint(s.text("narrow", title, x + 6, y + 6, w - 12, 20), fg, .9); [(s.rect(x + 8, y + 34 + 9 * i, int(g.integers(int(w * .4), int(w * .65))), 3, (226, 222, 212), .6), s.rect(x + w - 20, y + 34 + 9 * i, 12, 3, fg, .6)) for i in range(n)]
    JAR, CLO, DRK = [(206, 170, 90), (170, 60, 50), (90, 120, 70), (230, 220, 196), (70, 90, 120)], [(200, 60, 60), (60, 90, 140), (236, 226, 206), (70, 70, 76), (214, 160, 70), (120, 150, 120)], [(70, 120, 70), (150, 80, 40), (200, 170, 90), (90, 30, 34), (206, 214, 216)]
    base("EGGK", (250, 232, 170), .62); [s.rect(x, 206, 19, 88, (252, 250, 244), .5) for x in range(0, 400, 20)]; menu(36, 36, 96, 120, "YOLKO ONO", 9); menu(146, 36, 96, 120, "EGG ZEPPELIN", 9); s.ball(320, 92, 52, 46, (254, 252, 246), .8, 0, .95); s.ball(324, 88, 21, 20, (250, 186, 40), .8, .3, .8); s.rect(0, 190, 400, 12, (196, 200, 202), .5); bulbs(6, 22, 6)
    base("RAMEN", (150, 46, 42), .45, rail=DARKW); menu(30, 50, 120, 120, "RAMEN", 9); [s.ball(210 + 64 * i, 84, 20, 24, (240, 90, 60), .95, .1, .8) for i in range(3)]; shelves(176, 130, 200, 56, 1, JAR, "ball")
    base("KIMBAP", (232, 226, 214), .55, rail=(186, 160, 126)); menu(24, 44, 130, 120, "KIM-BAP", 9); [art(180 + 70 * i, 56, 56, 74, c) for i, c in enumerate(((196, 60, 60), (70, 110, 170), (230, 190, 80)))]; bulbs(4, 20)
    base("BANK", (214, 212, 202), .55, (150, 146, 138)); s.rect(40, 70, 150, 110, (60, 170, 180), .5); s.rect(210, 60, 160, 150, (130, 92, 60), .35); [s.rect(210 + 20 * i, 60, 2, 150, (100, 70, 46), .2) for i in range(8)]; s.paint(s.text("geo", "UMPQUA", 60, 104, 110, 30), W_, .9); s.rect(20, 220, 360, 74, (196, 180, 156), .35); bulbs(5, 26, 11)
    base("METRO", (236, 222, 226), .6); shelves(20, 60, 170, 180, 4, [(230, 190, 90), (200, 80, 120), (80, 160, 170), (236, 236, 236), (120, 80, 150)], "ball", (232, 226, 218)); shelves(210, 60, 170, 180, 5, CLO, "box", (232, 226, 218)); bulbs(5, 18)
    base("OPTIC", (236, 240, 242), .66)
    for r in range(6): s.rect(24, 62 + 32 * r, 352, 3, (200, 206, 210), .7); [(ring_line(s, 42 + 36 * i, 52 + 32 * r, 7, 6, 2.5, (50, 44, 44), .1), ring_line(s, 57 + 36 * i, 52 + 32 * r, 7, 6, 2.5, (50, 44, 44), .1)) for i in range(9)]
    base("TWILL", (222, 212, 196), .55); rail(24, 84, 150, 120, 16); rail(224, 84, 150, 120, 16); art(180, 70, 38, 60, (120, 140, 130)); shelves(24, 220, 350, 50, 1, CLO, "box"); bulbs(4, 20)
    base("TLE", (240, 232, 214), .6); [art(20 + 62 * (i % 6), 40 + 64 * (i // 6), 52, 56, np.clip(g.uniform(70, 240, 3), 0, 255)) for i in range(12)]; shelves(20, 176, 360, 100, 2, CLO + JAR, "box"); bulbs(5, 14, 6)
    base("WINE", (120, 84, 60), .22); shelves(16, 50, 368, 230, 5, DRK, "bottle", em=.25); base("COMM", (52, 52, 58), .4); rail(30, 90, 140, 130, 12); shelves(210, 70, 160, 160, 4, [(200, 190, 170), (180, 150, 90), (110, 110, 116)], "ball", (90, 70, 54)); bulbs(4, 20)
    base("ORO", (216, 222, 210), .58); shelves(24, 70, 200, 190, 4, [(196, 120, 80), (236, 230, 220), (90, 130, 120), (214, 180, 100)], "ball"); [s.ball(250 + g.uniform(0, 130), 90 + g.uniform(0, 180), 14, 9, np.array((80, 130, 60)) * g.uniform(.7, 1.4), .4, .05, .6) for _ in range(90)]; [s.ball(260 + g.uniform(0, 116), 140 + g.uniform(0, 90), 7, 7, c, .5, .1, .7) for c in ((226, 90, 120), (246, 200, 90), (250, 240, 240)) * 7]
    base("DINER", (206, 186, 130), .58, rail=(44, 112, 118)); [art(30 + 90 * i, 60, 66, 54, c) for i, c in enumerate(((196, 90, 60), (90, 140, 150), (226, 180, 90), (110, 150, 90)))]; menu(150, 132, 110, 62, "GRIDDLE", 3); bulbs(4, 24, 12)
    base("VINYL", (222, 206, 166), .55); [art(10 + 48 * (i % 8), 34 + 48 * (i // 8), 44, 44, np.clip(g.uniform(30, 245, 3), 0, 255), (20, 20, 22)) for i in range(24)]; shelves(8, 188, 384, 96, 2, CLO, "book"); bulbs(7, 10, 5)
    base("RACKA", (176, 60, 64), .5); rail(14, 60, 372, 90, 40); rail(14, 176, 372, 100, 40); bulbs(4, 16); base("RACKB", (196, 92, 84), .5); shelves(14, 50, 176, 220, 5, CLO, "shoe"); rail(210, 84, 176, 140, 18); [s.ball(230 + 34 * i, 60, 15, 8, np.clip(g.uniform(60, 220, 3), 0, 255), .5, .1, .6) for i in range(5)]
    base("CAFE", (238, 208, 146), .62, rail=(112, 62, 44)); [art(24 + 92 * i, 54, 72, 90, c, (90, 54, 34)) for i, c in enumerate(((150, 70, 60), (70, 110, 120), (200, 150, 70), (110, 90, 130)))]; [s.ball(40 + 80 * i, 212, 22, 7, (250, 248, 240), .5, .1, .9) for i in range(5)]; bulbs(5, 22, 12)
    base("THAI", (206, 130, 60), .5, rail=(96, 40, 36)); [s.ball(60 + 92 * i, 74, 20, 26, (250, 200, 90), .95, .1, .85) for i in range(4)]; [art(36 + 112 * i, 116, 88, 62, c, (190, 150, 60)) for i, c in enumerate(((150, 50, 44), (60, 110, 90), (210, 160, 60)))]
    base("MOCHI", (252, 228, 130), .66); s.rect(20, 70, 360, 92, (255, 250, 236), .7)
    for r in range(2):
        for i in range(9): x, y = 44 + 39 * i, 92 + 44 * r; c = ((236, 130, 150), (110, 66, 46), (246, 216, 150), (150, 196, 120), (250, 246, 240))[(i + r) % 5]; [s.ball(x + 9 * math.cos(k * math.pi / 3), y + 9 * math.sin(k * math.pi / 3), 6.5, 6.5, c, .65, .2, .7) for k in range(6)]
    menu(30, 176, 340, 46, "MOCHI DONUTS + BOBA", 1); bulbs(5, 16, 7)
    base("JADE", (74, 104, 92), .42, rail=(52, 42, 38)); yy, xx = np.mgrid[0:s.ht, 0:s.w]; k = (np.hypot((xx % 40) - 20, (yy % 40) - 40) % 13 < 2) & (yy < 190) & (yy > 12); s.A[k] = (.50, .76, .62); s.M[k] = s.A[k] * .5; [s.ball(70 + 130 * i, 70, 24, 20, (250, 226, 170), 1.0, .1, .9) for i in range(3)]
    base("CIDER", (190, 130, 70), .5, rail=DARKW); shelves(20, 120, 360, 64, 1, DRK, "bottle"); s.rect(30, 40, 340, 62, (36, 34, 34), .1); s.paint(s.text("narrow", "CIDER ON TAP", 50, 48, 300, 24), (250, 206, 100), .9); [(s.rect(44 + 26 * i, 78, 18, 4, W_, .6), s.rect(50 + 26 * i, 186, 6, 22, (210, 180, 90), .6)) for i in range(12)]
    base("MOBERI", (250, 240, 236), .68); [s.ball(50 + 60 * i, 86, 23, 23, c, .7, .2, .7) for i, c in enumerate(((150, 60, 140), (226, 80, 120), (250, 190, 80), (120, 180, 90), (90, 60, 130), (240, 120, 90)))]; menu(60, 124, 280, 60, "BOWLS  SMOOTHIES", 2, (214, 80, 120), W_); bulbs(6, 14, 6)
    base("KITCH", (236, 226, 200), .8, (150, 150, 150)); s.rect(20, 120, 360, 60, (186, 190, 194), .5); [(s.ball(60 + 70 * i, 116, 26, 9, (60, 60, 64), .2, .3, .6), s.rect(44 + 70 * i, 92, 34, 14, (222, 160, 76), .7)) for i in range(5)]; shelves(20, 26, 360, 52, 1, JAR, "ball"); bulbs(3, 12, 8)
    s.use("BLIND", (226, 222, 212), .20); yy = np.arange(256)[:, None, None]; s.A[:] *= np.where(yy % 9 < 2, .80, 1.0); s.M[:] = s.A * np.array([.24, .20, .13]); s.rect(0, 150, 208, 106, (70, 74, 84), .05)
    s.use("LACE", (206, 198, 182), .16); yy, xx = np.mgrid[0:256, 0:208] + .5; s.A[:] *= (.74 + .22 * np.abs(np.sin(xx / 11)) + .08 * ((xx // 5 + yy // 5) % 2))[..., None]; s.M[:] = s.A * .16
    for i, (wall, cur, L_) in enumerate((((238, 206, 156), (246, 232, 206), 1.0), ((186, 190, 196), (222, 222, 220), .22), ((226, 190, 140), (190, 120, 84), .85), ((96, 104, 116), (176, 180, 184), .10))):                                   # flats upstairs: lit, curtained, warm, dark
        s.use(f"APT{i}", wall, .62 * L_ + .03); W, H = s.w, s.ht; yy, xx = np.mgrid[0:H, 0:W] + .5; s.paint(np.exp(-((xx - 146) / 56) ** 2 - ((yy - 84) / 56) ** 2) * .6 * L_, (255, 226, 166), 1.0); s.rect(0, 0, W, 10, W_, .5 * L_); s.rect(40, 66, 46, 38, (70, 92, 100), .3 * L_); s.rect(143, 98, 5, 90, (60, 54, 50), .2); s.paint(fill((H, W), [[(128, 100), (164, 100), (156, 72), (136, 72)]]), (255, 232, 180), 1.0 * L_)
        for a, b in ((0, 30), (W - 34, W)) if i != 1 else ((0, 96), (120, W)): k = (slice(0, H), slice(a, b)); f = .74 + .26 * np.abs(np.sin(np.arange(b - a) / 6.0)); s.A[k] = np.array(cur) / 255 * f[None, :, None]; s.M[k] = s.A[k] * (.42 * L_ + .02)
    return np.clip(s.a, .004, 1), normal_from(s.h, 1.4), np.dstack([np.ones((N, N)), s.r, np.zeros((N, N))]), np.clip(s.e, 0, 1)


# ------------------------------------------------------------------------------------------------ brick, facade and ground sheets
def tex_brick(paint):
    """42 courses of 14 bricks in common bond: wire-combed red brick, or the same wall under old masonry paint."""
    g = np.random.default_rng(1929); R_, C_ = 42, 14; y, x = np.mgrid[0:N, 0:N] + .5; r = np.minimum((y / N * R_).astype(int), R_ - 1); head = (r % 6 == 0); n = np.where(head, C_ * 2, C_); xs = (x / N * n + (r % 2) * .5) % n; c = xs.astype(int); fx, fy = xs - c, y / N * R_ - r
    e = np.minimum(np.minimum(fx, 1 - fx) * N / n, np.minimum(fy, 1 - fy) * N / R_) - 3.4; j = np.clip(1 - e, 0, 1); r1, r2 = g.random((R_, C_ * 2))[r, c], g.random((R_, C_ * 2))[r, c]; fine, mid = noise(N, N, 3.2, 3.2, .3, 30, seed=1), noise(N, N, 3.2, 3.2, 1.2, .3, seed=2); comb = .5 + .5 * np.sin(x * .62 + 2.5 * (fine - .5))
    if paint:
        a = (.90 + .07 * (r1 - .5) + .09 * (mid - .5) + .05 * (fine - .5)) * (1 - .16 * j); chip = np.clip((noise(N, N, 3.2, 3.2, .9, 3, seed=5) - .74) * 9, 0, 1) * .35; return np.dstack([a * (1 - chip * .4), a * (1 - chip * .5), a * (1 - chip * .55)]), np.clip(e / 5, 0, 1) * .55 + .08 * fine + .1 * r2, .62 + .12 * j + .1 * (fine - .5), 0
    a = ramp(.04 + .80 * r1 ** 1.15 + .40 * (mid - .5), (86, 40, 36), (122, 54, 44), (146, 66, 52), (164, 80, 62), (184, 104, 80)) * (.84 + .16 * fine + .10 * comb)[..., None]; a[r2 > .94] *= np.array([.58, .58, .66]); a = a * (1 - j[..., None]) + np.array([.56, .52, .47]) * (.8 + .3 * fine)[..., None] * j[..., None]
    return a, np.clip(e / 4, 0, 1) * (.70 + .14 * r2) + .10 * comb + .10 * fine, .74 + .18 * j + .10 * (fine - .5), 0


def facade_band(k, h, hm, wm):
    """albedo, height, roughness, metal for one band of the facade sheet."""
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 100 + 17 * s + len(k) * 7 + ord(k[0])); fine, mid = n(.3, 20, s=1), n(1.2, .4, s=2); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N)); tri = lambda a, t=(1, 1, 1): a[..., None] * np.array(t, float)
    if k == "STUCCO": a = one * (.92 + .10 * (mid - .3) + .10 * (fine - .5)) * (1 - .08 * np.clip((n(1.4, .2, 3, 5) - .55) * 4, 0, 1)); return tri(a), .6 * fine + .3 * mid, .88 * one, 0
    if k == "CONCRETE": bug = n(0, 14, 60, 6) > .93; st = np.clip((noise(h, N, hm * .25, wm * 2, 1.2, .3, seed=9) - .55) * 3, 0, 1); a = (.84 + .22 * (mid - .5) + .12 * (fine - .5) - .09 * st) * np.where(bug, .86, 1); return tri(a, (1, .985, .955)), .4 * fine + .3 * mid, .86 - .08 * mid, 0
    if k == "LAP": p = (y / h * 20) % 1; a = (.82 + .18 * p) * (.93 + .14 * (mid - .5) + .07 * (fine - .5)); a = np.where(p < .14, a * .48, a); return tri(a), 1 - p, .62 * one, 0
    if k == "BTILE": cw = h / 4; u, v = x % cw, y % cw; j = np.clip(2.0 - np.minimum(np.minimum(u, cw - u), np.minimum(v, cw - v)), 0, 1); a = one * (.055 + .03 * mid); return tri(a * (1 - j) + .62 * j), .8 * (1 - j), np.where(j > .5, .8, .14), 0
    if k == "LOUVER": p = (y / h * 16) % 1; a = (.34 + .66 * np.clip(p * 1.5, 0, 1)) * (.95 + .08 * (mid - .5)); return tri(a), p, .42 * one, .2
    if k == "CORR": p = (x % 32) / 32; rib = np.clip(np.sin(2 * math.pi * p) * 2, -1, 1) * .5 + .5; a = (.70 + .30 * rib) * (.94 + .1 * (mid - .5)); return tri(a), rib, .48 * one, .45
    if k == "WOOD": gr = noise(h, N, hm * 9, wm * .7, 1.0, .5, seed=61); pl = y % 21 < 1.5; a = (.68 + .55 * gr) * np.where(pl, .55, 1) * (.92 + .16 * np.random.default_rng(3).random(8)[np.minimum(y // 21, 7)]); return tri(a, (1, .97, .92)), gr * .5 - pl, .55 * one, 0
    if k == "CLAY":                                     # two-piece clay barrel tile: rounded rows, overlapping every 40 cm
        g = np.random.default_rng(6); cw, ch = N / 32, h / 6; c, r = (x // cw).astype(int), (y // ch).astype(int); u, v = (x % cw) / cw, (y % ch) / ch; brl = np.sqrt(np.clip(1 - (2 * u - 1) ** 2, 0, 1)); t = g.random((6, 32))[r % 6, c % 32]; lap = np.clip((v - .90) * 12, 0, 1); a = (.62 + .34 * brl) * (.74 + .32 * t + .26 * (mid - .5) + .10 * (fine - .5)) * (1 - .45 * lap); moss = np.clip((n(1.1, .5, 8, 7) - .62) * 5, 0, 1)[..., None]
        return np.clip(tri(a, (1, .97, .94)) * (1 - .35 * moss) + np.array((.26, .28, .20)) * .35 * moss, 0, 1), .8 * brl + .2 * (1 - lap), .86 * one, 0
    if k == "METAL": return tri(one * (.90 + .12 * mid)), .5 * one, .30 + .18 * mid, .75
    if k == "STEEL": return tri(one * (.90 + .14 * (mid - .3))), .5 + .1 * fine, .46 + .16 * mid, .35
    return tri(.92 + .08 * mid + .04 * (fine - .5)), .5 + .1 * fine, .48 + .12 * mid, 0                # PAINT


def ground_band(k, h, hm, wm):
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 300 + 13 * s + ord(k[0]) + len(k)); fine, mid = n(.25, 30, s=1), n(1.3, .3, s=2); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N)); g = np.random.default_rng(8); tri = lambda a, t=(1, 1, 1): a[..., None] * np.array(t, float)
    if k == "MEMB": d = np.clip((n(1.3, .15, 4, 3) - .55) * 3, 0, 1); lap = np.clip(1 - np.abs(x % 256 - 128) / 2.5, 0, 1); a = .86 - .09 * d * (.6 + .6 * fine) - .10 * lap + .05 * (fine - .5); return tri(a, (.99, 1, .99)), .2 * fine + .5 * lap - .2 * d, .62 + .25 * d, 0
    if k == "ROLL": lap = np.clip(1 - np.abs(y % 96 - 48) / 1.5, 0, 1); d = np.clip((n(1.3, .15, 4, 3) - .5) * 3, 0, 1); a = .46 + .12 * (mid - .5) + .22 * (fine - .5) - .10 * d - .12 * lap; return tri(a, (1, 1, 1.01)), .6 * fine + .5 * lap, .95 * one, 0
    if k == "SHINGLE": ch = h / 24; r = (y // ch).astype(int); cw = N / 64; c = ((x + (r % 2) * cw / 2) // cw).astype(int) % 64; t = g.random((24, 64))[r % 24, c]; v = (y % ch) / ch; e = ((x + (r % 2) * cw / 2) % cw < 1.5) | (v > .90); a = (.30 + .12 * t + .22 * (fine - .5) + .10 * (mid - .5)) * np.where(e, .6, 1); return tri(a, (1, 1, 1.01)), .6 * fine + .6 * v - .6 * e, .95 * one, 0
    if k == "FLAG": q = np.maximum(np.clip(1 - (np.minimum(x % 192.0, 192 - x % 192.0) - 1.5) / 2, 0, 1) * (x < 2040), np.clip(1 - (np.minimum(y % (h / 2), h / 2 - y % (h / 2)) - 1.5) / 1.5, 0, 1)); a = np.where(n(0, 6, 13, 3) > .96, .84, 1) * (.64 + .10 * (mid - .5) + .14 * (fine - .5)) * (1 - .42 * q); return tri(a, (1, .985, .95)), .4 * fine + .3 * mid - .9 * q, .90 - .06 * mid, 0
    if k == "DECK": pl = y % 32; gr = noise(h, N, hm * 9, wm, 1.0, .4, seed=33); a = (.50 + .26 * gr) * np.where(pl < 2, .35, 1); return tri(a, (1, .92, .82)), gr * .4 - (pl < 2), .8 * one, 0
    return ramp(.2 + .8 * (fine - .1), (48, 36, 28), (78, 60, 46), (116, 94, 74)), fine, .96 * one, 0       # SOIL


def sheet(mat, fn, ks):
    al, nr, om = np.zeros((N, N, 3)), np.zeros((N, N, 3)), np.ones((N, N, 3)); bands, rows = SHEETS[mat]
    for k, (h, hm, wm, _) in bands.items():
        r = slice(*rows[k]); t = fn(k, h, hm, wm); ht = np.broadcast_to(t[1], (h, N)).astype(float); al[r] = np.clip(t[0], .004, 1); nr[r] = normal_from(ht, ks.get(k, 1.6)); om[r, :, 0] = np.clip(.72 + .5 * blur(ht, 2), .6, 1); om[r, :, 1] = np.clip(t[2], .05, 1); om[r, :, 2] = t[3]
    return al, nr, om


def textures():
    """Material -> (albedo, normal, ORM[, emission]); the cutouts are (RGBA albedo, emission). Every sheet is 2048 x 2048."""
    bk = {}
    for name, paint in (("HW_BrickRed", False), ("HW_BrickPaint", True)): a, h, r, m = tex_brick(paint); bk[name] = (np.clip(a, .004, 1), normal_from(h, 1.9 if paint else 2.8), np.dstack([np.clip(.68 + .42 * blur(h, 2), .6, 1), np.clip(r, .05, 1), np.full((N, N), float(m))]))
    return {**bk, "HW_Facade": sheet("HW_Facade", facade_band, {"PAINT": .4, "STEEL": .5, "METAL": .4, "LOUVER": 2.6, "CORR": 2.4, "LAP": 2.0, "CLAY": 3.0}), "HW_RoofGround": sheet("HW_RoofGround", ground_band, {"SHINGLE": 2.2}), "HW_Interior": tex_interior(), "HW_Signage": tex_signage(), "HW_DecalCutouts": tex_cutouts()}


# ------------------------------------------------------------------------------------------------ Blender: materials, objects, export
def load_img(tmp, name, a, data):
    """Write the PNG to disk, load it, reload it from disk, then pack: generated buffers can embed black in 5.3."""
    p = tmp / f"{name}.png"; write_png(p, a); im = bpy.data.images.load(str(p)); im.name = name; im.colorspace_settings.name = "Non-Color" if data else "sRGB"; im.reload(); im.pack(); return im


GLASS = {"HW_GlassClear": ((.050, .060, .062), .22, .05), "HW_GlassTint": ((.030, .038, .046), .48, .06)}
CUTOUT, CUTOFF = "HW_DecalCutouts", .45


def make_materials(tmp, tex):
    mats = {}
    for name in MATS:
        m = bpy.data.materials.new(name); m.use_nodes = True; nt = m.node_tree; bs = nt.nodes["Principled BSDF"]; L = nt.links.new; mats[name] = m
        if name in GLASS:
            c, a, r = GLASS[name]; bs.inputs["Base Color"].default_value = (*c, 1); bs.inputs["Alpha"].default_value = a; bs.inputs["Roughness"].default_value = r
            if hasattr(m, "surface_render_method"): m.surface_render_method = "BLENDED"
            continue
        t = tex[name]

        def node(im): q = nt.nodes.new("ShaderNodeTexImage"); q.image = im; return q
        vc = nt.nodes.new("ShaderNodeVertexColor"); vc.layer_name = "Color"; mx = nt.nodes.new("ShaderNodeMix"); mx.data_type = "RGBA"; mx.blend_type = "MULTIPLY"; mx.inputs[0].default_value = 1.0; alb = node(load_img(tmp, name + "_albedo", t[0], False))
        L(alb.outputs["Color"], mx.inputs[6]); L(vc.outputs["Color"], mx.inputs[7]); L(mx.outputs[2], bs.inputs["Base Color"]); emi = t[3] if len(t) > 3 else None
        if name == CUTOUT: L(alb.outputs["Alpha"], bs.inputs["Alpha"]); bs.inputs["Roughness"].default_value = .8; emi = t[1]
        else:
            nm = nt.nodes.new("ShaderNodeNormalMap"); L(node(load_img(tmp, name + "_normal", t[1], True)).outputs["Color"], nm.inputs["Color"]); L(nm.outputs["Normal"], bs.inputs["Normal"])
            sp = nt.nodes.new("ShaderNodeSeparateColor"); L(node(load_img(tmp, name + "_orm", t[2], True)).outputs["Color"], sp.inputs[0]); L(sp.outputs[1], bs.inputs["Roughness"]); L(sp.outputs[2], bs.inputs["Metallic"])
        if emi is not None: L(node(load_img(tmp, name + "_emission", emi, False)).outputs["Color"], bs.inputs["Emission Color"]); bs.inputs["Emission Strength"].default_value = {"HW_Signage": 1.7, "HW_Interior": 1.1}.get(name, 1.3)
    return mats


def to_objects(mats):
    sc = bpy.context.scene.collection; TO_B = Matrix(((1, 0, 0), (0, 0, -1), (0, 1, 0)))
    for name in sorted({k[0] for k in BUCKETS}):
        keys = [k for k in BUCKETS if k[0] == name]; v, f, uv, c, s, mi = [], [], [], [], [], []
        for n, k in enumerate(keys): b = BUCKETS[k]; o = len(v); v += b.v; f += [tuple(i + o for i in q) for q in b.f]; uv += b.uv; c += b.c; s += b.s; mi += [n] * len(b.f)
        me = bpy.data.meshes.new(name); me.from_pydata([(p[0], -p[2], p[1]) for p in v], [], f)
        for k in keys: me.materials.append(mats[k[1]])
        me.polygons.foreach_set("material_index", mi); me.polygons.foreach_set("use_smooth", s); li = np.empty(len(me.loops), np.int32); me.loops.foreach_get("vertex_index", li)
        me.uv_layers.new(name="UVMap").data.foreach_set("uv", np.array(uv, np.float32)[li].ravel()); ca = me.color_attributes.new("Color", "FLOAT_COLOR", "POINT"); ca.data.foreach_set("color", np.array(c, np.float32).ravel()); me.color_attributes.active_color = ca
        me.update(); sc.objects.link(bpy.data.objects.new(name, me))
    root = bpy.data.objects.new("HawWaffleFriedEgg_Markers", None); sc.objects.link(root)
    for n, p, R, sca in MARK:
        e = bpy.data.objects.new(n, None); sc.objects.link(e); e.parent = root; r = TO_B @ Matrix(R.tolist()) @ TO_B.transposed(); e.matrix_world = Matrix.Translation(TO_B @ Vector(p)) @ r.to_4x4() @ Matrix.Diagonal((sca[0], sca[2], sca[1], 1))


def patch_glb(path):
    """Set outright the material flags the exporter guesses at, and share each ORM map as occlusion."""
    b = path.read_bytes(); n = struct.unpack_from("<I", b, 12)[0]; j = json.loads(b[20:20 + n]); rest = b[20 + n:]
    for m in j["materials"]:
        k = m["name"]; m.pop("alphaCutoff", None); m["alphaMode"] = "BLEND" if k in GLASS else "MASK" if k == CUTOUT else "OPAQUE"; m["doubleSided"] = k in GLASS or k == CUTOUT; t = m["pbrMetallicRoughness"].get("metallicRoughnessTexture")
        if k == CUTOUT: m["alphaCutoff"] = CUTOFF; m["pbrMetallicRoughness"].update(metallicFactor=0.0, roughnessFactor=.8)
        if t: m["occlusionTexture"] = {"index": t["index"]}
    s = json.dumps(j, separators=(",", ":")).encode(); s += b" " * (-len(s) % 4); path.write_bytes(struct.pack("<4sII", b"glTF", 2, 20 + len(s) + len(rest)) + struct.pack("<I4s", len(s), b"JSON") + s + rest)


# ------------------------------------------------------------------------------------------------ checks
OBJECTS = ("HawWaffle_Douglas", "HawWaffle_FriedEgg", "HawWaffle_Bank", "HawWaffle_Communion", "HawWaffle_Griddle", "HawWaffle_Jackpot", "HawWaffle_RedLight", "HawWaffle_BreadInk", "HawWaffle_Corner37th", "HawWaffle_Signage", "HawWaffle_Interior", "HawWaffle_Site")
KINDS = {"BOX_": 150, "FLOOR_": 60, "PROP_": 50, "POLE_": 8}                                       # least number of each marker kind
# What to cut out of the old city shell: each rectangle holds one old building and nothing of anybody else's. (x, z, width, depth)
# 12300: the house behind it stands on the same rear wall line, z -197.03, x -447.0 .. -432.2. The cut stops 8 cm short, so the house keeps that wall.
SHELL_CUTS = {"1S1E01AC-12300-B1": (-453.3, -196.95, 31.0, 28.7), "1S1E01AC-12400-B1": (-423.1, -197.3, 16.4, 29.1), "1S1E01AC-12500-B1": (-407.2, -210.6, 19.0, 42.5), "1S1E01DB-7700-B1": (-403.3, -148.5, 15.4, 21.8), "1S1E01DB-7700-B2": (-388.3, -148.1, 12.6, 25.9),
              "1S1E01DB-7600-B1": (-375.9, -147.9, 8.4, 26.6), "1S1E01DB-7400-B1": (-367.5, -148.3, 23.8, 31.2), "1S1E01DB-2700-B1": (-331.6, -148.0, 27.9, 18.9), "1S1E01DB-2600-B2": (-305.0, -148.0, 30.0, 31.0)}


def check_geometry():
    """Everything that can be proved without Blender. Returns the triangle count."""
    tris, stats, mats = 0, {}, {}; lo, hi = np.full(3, 1e9), np.full(3, -1e9)
    for m, regs in (("HW_Interior", IREG), ("HW_Signage", SREG), ("HW_DecalCutouts", CREG)):         # pictures must not overlap each other
        seen = np.zeros((N // 16, N // 16), int)
        for n, (x, y, w, h) in regs.items(): assert not any(q % 16 for q in (x, y, w, h)) and x + w <= N and y + h <= (SW_Y if m == "HW_Signage" else N) and (m != "HW_Interior" or y >= 512), n; seen[y // 16:(y + h) // 16, x // 16:(x + w) // 16] += 1
        assert seen.max() == 1, f"{m} pictures overlap"
    for (o, m), b in BUCKETS.items():
        v = np.array(b.v); assert np.isfinite(v).all() and np.isfinite(np.array(b.uv)).all(), (o, m); assert len(b.v) == len(b.uv) == len(b.c) and len(b.f) == len(b.s), (o, m)
        t = sum(len(f) - 2 for f in b.f); tris += t; stats[o] = stats.get(o, 0) + t; mats[m] = mats.get(m, 0) + t; lo, hi = np.minimum(lo, v.min(0)), np.maximum(hi, v.max(0)); assert min(np.linalg.norm(normal([v[i] for i in f])) for f in b.f) > 1e-7, (o, m, "degenerate face")
        for n, (x0, x1, z0, z1) in BUILT.items(): assert not ((v[:, 0] > x0) & (v[:, 0] < x1) & (v[:, 2] > z0) & (v[:, 2] < z1)).any(), f"{o} reaches into {n}"
        if m not in BRICKS.values(): vv = np.array(b.uv)[:, 1]; assert vv.min() >= 0 and vv.max() <= 1, (o, m, "v leaves the sheet")
    print(f"grade {DEM_MIN:.2f}, foundations to {Y_SKIRT:.2f}; tops: Douglas {D_TOP:.2f}, Fried Egg {E_TOP:.2f}, bank {K_TOP:.2f}, Red Light {R_TOP:.2f}, 37th corner {M_TOP:.2f}"); print("triangles", stats, "total", tris); print("by material", mats)
    kinds = {k: sum(m[0].startswith(k) for m in MARK) for k in KINDS}; print("markers", len(MARK), kinds); print("bounds", lo.round(3), hi.round(3))
    print("shell_cuts (Rect2 x, z, w, d):"); [print(f"  {k:<18} Rect2({', '.join(f'{q:g}' for q in r)})") for k, r in SHELL_CUTS.items()]
    assert set(stats) == set(OBJECTS) and set(mats) == set(MATS), (stats, mats); check_bounds(lo, hi); assert sum(kinds.values()) == len(MARK) and all(kinds[k] >= v for k, v in KINDS.items()); check_markers(); check_shell_cuts(); assert MIN_TRIS <= tris <= MAX_TRIS, f"{tris} triangles"; return tris


def check_bounds(lo, hi):
    """Walls stay on the surveys; only eaves, awnings, signs and pavement furniture may reach past them."""
    for got, a, b, what in ((lo[0], D[0] - 1.2, D[0], "west"), (hi[0], M[1], M[1] + .5, "east"), (lo[2], K[2] - .15, K[2], "north"), (hi[2], R[3], R[3] + .5, "south"), (lo[1], Y_SKIRT - .01, Y_SKIRT + .01, "foundation"), (hi[1], M_TOP, M_TOP + 1.75, "top")): assert a - .01 <= got <= b + .01, f"{what}: {got:.3f} outside {a:.3f} .. {b:.3f}"
    for k, r in RINGS.items(): assert dem_min(r) - Y_SKIRT >= 1.20, f"{k}: foundation too shallow"
    for q, k in ((D, 0), (EG, 1), (K, 2), (C, 3), (G, 4), (J, 5), (R, 6), (B, 7), (M, 8)): P = RINGS[list(RINGS)[k]]; assert min(p[0] for p in P) - .35 < q[0] and q[1] < max(p[0] for p in P) + .35 and min(p[1] for p in P) - .35 < q[2] and q[3] < max(p[1] for p in P) + .35, f"{list(RINGS)[k]}: model leaves the survey"


def check_markers():
    """Every collider is a right-handed, unsheared box with real size, and every way in is level, clear and above the terrain."""
    for n, p, R_, s in MARK: assert np.allclose(R_.T @ R_, np.eye(3), atol=1e-6) and np.linalg.det(R_) > .999 and min(s) > .004, (n, s)

    def ground(x, z, f):
        best = -1e9                                     # highest walkable surface below head height
        for n, p, R_, s in MARK:
            if n.startswith("FLOOR"):
                up = R_[:, 1]; q = V(x, f + .8, z); y = q[1] - ((q - np.array(p)) @ up - s[1] / 2) / up[1]; l = np.abs(R_.T @ (V(x, y, z) - np.array(p))) - np.array(s) / 2
                if y < f + .5 and max(l) < 1e-3: best = max(best, y)
        return best
    hits = lambda x, y, z, r, kinds: [n for n, p, R_, s in MARK if n.startswith(kinds) and (lambda l: l[0] < r and l[1] < .6 and l[2] < r)(np.abs(R_.T @ (V(x, y + 1.0, z) - np.array(p))) - np.array(s) / 2)]
    for name, w, u, f, deep in DOORS:                   # a walker 1.7 m tall steps in from the pavement
        last = walk(*w.xz(u, .05))
        for d in np.linspace(.55, .02, 6): x, z = w.xz(u, d); b = hits(x, walk(x, z), z, .25, ("BOX_", "PROP_", "POLE_")); assert not b, f"{b} stands in front of {name}"
        for d in np.linspace(.02, deep, 50):
            x, z = w.xz(u, -d); y = ground(x, z, f); assert y > -1e8, f"{name}: no floor {d:.2f} m in"; assert abs(y - last) < .09, f"{name}: step of {y - last:.3f} m {d:.2f} m in"; last = y; b = hits(x, y, z, .25, ("BOX_", "PROP_")); assert not b, f"{b} blocks {name} {d:.2f} m in"; assert dem(x, z) < y - .01, f"{name}: terrain breaks through {d:.2f} m in"
        assert abs(last - f) < .03, f"{name}: ends {last - f:+.3f} m off the floor"
    for a, b, z in ((D[0] + .2, K[1], -166.90), (C[0], J[1] + 23.0, -149.00), (B[0] + .5, M[1], -149.25)):                                                                     # the public walks stay open from end to end
        for x in np.arange(a, b, .2): h = hits(x, walk(x, z), z, .28, ("BOX_", "PROP_", "POLE_")); assert not h, f"{h} blocks the sidewalk at x {x:.1f}, z {z}"
    for z in np.arange(-144.0, -129.5, .2): h = hits(-332.95, walk(-332.95, z), z, .28, ("BOX_", "PROP_", "POLE_")); assert not h, f"{h} blocks the 36th Ave walk at z {z:.1f}"
    for n, p, R_, s in MARK:                            # level shop floors lie above the ground everywhere
        if n.startswith("FLOOR") and abs(R_[1, 1]) > .9999 and p[1] < 50.0:
            for a in (-.5, 0, .5):
                for b in (-.5, 0, .5): q = np.array(p) + R_ @ V(a * s[0], 0, b * s[2]); assert dem(q[0], q[2]) < p[1] + s[1] / 2 - .01, f"terrain breaks through {n} at {q.round(1)}"
    print(f"{len(DOORS)} entrances walked, sidewalks clear, floors above grade")


def check_shell_cuts():
    """Each rectangle covers its own footprint, keeps clear of every other surveyed building, and stays off the finished heroes even when grown by 1.5 m."""
    own = {**RINGS}
    for i, (x, z, w, d) in SHELL_CUTS.items():
        assert all(x - .02 < a < x + w + .02 and z - .10 < b < z + d + .02 for a, b in own[i]), (i, "does not cover its footprint")
        for o, ring in OTHERS: assert not any(x < a + (c - a) * t < x + w and z < b + (e - b) * t < z + d for (a, b), (c, e) in zip(ring, ring[1:]) for t in np.linspace(0, 1, 81)), f"shell_cut {i} reaches {o}"
        for n, (x0, x1, z0, z1) in BUILT.items(): gap = max(x0 - x - w, x - x1, z0 - z - d, z - z1); assert gap > 1.5, f"shell_cut {i} is {gap:.2f} m from {n}"
    print("shell_cuts clear of " + ", ".join(BUILT) + f"; nearest gap {min(max(x0 - x - w, x - x1, z0 - z - d, z - z1) for x, z, w, d in SHELL_CUTS.values() for x0, x1, z0, z1 in BUILT.values()):.2f} m")


def verify_glb(path):
    data = path.read_bytes(); n = struct.unpack_from("<I", data, 12)[0]; g = json.loads(data[20:20 + n]); blob = data[28 + n:]; tris, lo, hi = 0, np.full(3, 1e9), np.full(3, -1e9); names = {q["name"]: q for q in g["nodes"]}
    for q in (*OBJECTS, "HawWaffleFriedEgg_Markers"): assert q in names, f"missing node {q}"
    for q in OBJECTS: assert not any(k in names[q] for k in ("translation", "rotation", "scale", "matrix")), f"{q} is not at the origin"
    kids = [g["nodes"][i]["name"] for i in names["HawWaffleFriedEgg_Markers"]["children"]]; assert len(kids) == len(MARK) and all(sum(k.startswith(p) for k in kids) >= v for p, v in KINDS.items())
    for m in g["meshes"]:
        for p in m["primitives"]:
            a = g["accessors"][p["attributes"]["POSITION"]]; tris += g["accessors"][p["indices"]]["count"] // 3; lo, hi = np.minimum(lo, a["min"]), np.maximum(hi, a["max"]); mat = g["materials"][p["material"]]["name"]; assert "TEXCOORD_0" in p["attributes"] and ("COLOR_0" in p["attributes"] or mat in GLASS), mat
    check_bounds(lo, hi); assert MIN_TRIS <= tris <= MAX_TRIS, tris; mats = {m["name"]: m for m in g["materials"]}; assert set(mats) == set(MATS), sorted(mats)
    for k, (_, al, _) in GLASS.items(): assert mats[k]["alphaMode"] == "BLEND" and abs(mats[k]["pbrMetallicRoughness"]["baseColorFactor"][3] - al) < .01
    for k, m in mats.items():
        if k in GLASS: continue
        assert "baseColorTexture" in m["pbrMetallicRoughness"], f"{k} lost its albedo"
        if k != CUTOUT: assert "metallicRoughnessTexture" in m["pbrMetallicRoughness"] and "normalTexture" in m and "occlusionTexture" in m, f"{k} lost a map"
    assert mats[CUTOUT]["alphaMode"] == "MASK"
    for k in ("HW_Interior", "HW_Signage", CUTOUT): assert "emissiveTexture" in mats[k], k
    alpha = g["textures"][mats[CUTOUT]["pbrMetallicRoughness"]["baseColorTexture"]["index"]]["source"]; assert len(g["images"]) == 22, len(g["images"]); tmp = Path(tempfile.mkdtemp(prefix="hawwaffle_verify_"))
    try:
        for i, im in enumerate(g["images"]):
            bv = g["bufferViews"][im["bufferView"]]; raw = blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]; assert raw[:8] == b"\x89PNG\r\n\x1a\n", im.get("name"); assert i != alpha or raw[25] == 6, "the cutout sheet lost its alpha"
            p = tmp / f"{i}.png"; p.write_bytes(raw); q = bpy.data.images.load(str(p)); q.colorspace_settings.name = "Non-Color"; a = np.empty(len(q.pixels), np.float32); q.pixels.foreach_get(a); a = a.reshape(-1, q.channels)[:, :3]
            print(f"  PNG {im.get('name', i):<28} {q.size[0]}x{q.size[1]}  max {a.max() * 255:.0f}  mean {a.mean() * 255:.0f}  {len(raw) / 1e6:.2f} MB"); assert tuple(q.size) == (N, N) and a.max() > .5 and a.std() > .005, f"{im.get('name')} is black, flat or the wrong size"; bpy.data.images.remove(q)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    print(f"RESULT {path.name}: {tris} tris, {len(mats)} materials, {len(g['images'])} PNGs, {len(kids)} markers, {len(data) / 1e6:.1f} MB, bounds {lo.round(2)} .. {hi.round(2)}")


# ------------------------------------------------------------------------------------------------ inspection sheet
VIEWS = [("north_side_fried_egg", (-409.5, FE + 2.2, -150.8), (-418.5, FE + 3.3, -168.6), 29, 1.0), ("bread_ink_corner", (-344.5, FB + 2.1, -160.5), (-322.5, FB + 3.2, -144.5), 32, 1.0),                                      # name, eye, target, lens, daylight
         ("south_side_roofs", (-352.0, FB + 40.0, -205.0), (-345.0, FB, -140.0), 30, 1.0), ("dusk_red_light_jackpot", (-357.5, FR + 2.1, -162.0), (-374.0, FR + 2.5, -147.0), 28, .10)]


def studio_ground():
    """Street, sidewalks and yards for the render only: quads draped on the DEM, with the kerbs where the game has them."""
    cut = lambda a, b, n: np.linspace(a, b, n + 1); out = []
    for name, xs, zs, lift in (("Street", cut(-500, -250, 60), cut(CURB_N, CURB_S, 4), .05), ("Street", cut(-464.0, -454.9, 2), cut(-215, CURB_N, 10), .05), ("Street", cut(-355.1, -348.2, 2), cut(-215, CURB_N, 10), .05), ("Street", cut(-420.1, -409.1, 2), cut(CURB_S, -100, 10), .05), ("Street", cut(-341.9, -334.6, 2), cut(CURB_S, -100, 10), .05), ("Street", cut(-272.7, -262, 2), cut(CURB_S, -100, 10), .05),
                               ("Sidewalk", cut(-454.8, -355.1, 24), cut(D[3], CURB_N, 1), WALK - .01), ("Sidewalk", cut(-427.0, -402.0, 6), cut(CURB_N, CURB_BULB, 1), WALK - .01), ("Sidewalk", cut(-454.8, D[0], 1), cut(-205, D[3], 8), WALK - .01), ("Sidewalk", cut(-409.1, -341.9, 16), cut(C[2], CURB_S, 1), WALK - .01), ("Sidewalk", cut(-334.6, -272.7, 16), cut(M[2], CURB_S, 1), WALK - .01), ("Sidewalk", cut(-409.1, C[0], 2), cut(C[2], -110, 8), WALK - .01), ("Sidewalk", cut(-334.6, B[0], 1), cut(C[2], -110, 8), WALK - .01), ("Sidewalk", cut(R[1], -341.9, 1), cut(C[2], -110, 8), WALK - .01), ("Sidewalk", cut(M[1], -272.7, 1), cut(C[2], -110, 8), WALK - .01),
                               ("Yard", cut(D[0], -355.1, 24), cut(-240, D[3], 16), 0), ("Yard", cut(C[0], R[1], 16), cut(C[2], -100, 12), 0), ("Yard", cut(B[0], M[1], 16), cut(B[2], -100, 12), 0)):
        out += [(name, [(x, dem(x, z) + lift, z) for x, z in ((a, d), (b, d), (b, c), (a, c))]) for a, b in zip(xs, xs[1:]) for c, d in zip(*(lambda q: (q, q[1:]))(np.sort(zs)))]
        if name == "Sidewalk":                          # kerb faces all round each strip
            E4 = [((x, zs[k]), (y, zs[k])) for x, y in zip(xs, xs[1:]) for k in (0, -1)] + [((xs[k], x), (xs[k], y)) for x, y in zip(zs, zs[1:]) for k in (0, -1)]
            out += [(name, [(*(p[0], dem(*p) + h, p[1]),) for p, h in ((q, 0), (r, 0), (r, lift), (q, lift))]) for q, r in E4]
    return out


def render_sheet(out):
    """Re-import the exported file into an empty scene and render what the game will get."""
    bpy.ops.wm.read_factory_settings(use_empty=True); bpy.ops.import_scene.gltf(filepath=str(OUT)); out.mkdir(parents=True, exist_ok=True); sc = bpy.context.scene; B = lambda p: Vector((p[0], -p[2], p[1]))
    for name, c in (("Street", (.065, .065, .07, 1)), ("Sidewalk", (.34, .33, .31, 1)), ("Yard", (.10, .13, .06, 1))):
        Q = [q for n, q in studio_ground() if n == name]; me = bpy.data.meshes.new(name); me.from_pydata([B(p) for q in Q for p in q], [], [tuple(range(4 * i, 4 * i + 4)) for i in range(len(Q))]); m = bpy.data.materials.new(name); m.use_nodes = True
        m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = c; m.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = .9; me.materials.append(m); sc.collection.objects.link(bpy.data.objects.new(name, me))
    w = bpy.data.worlds.new("Sky"); w.use_nodes = True; bg = w.node_tree.nodes["Background"]; sc.world = w; sun = bpy.data.lights.new("Sun", "SUN"); sun.color = (1, .94, .85); sun.angle = math.radians(2); so = bpy.data.objects.new("Sun", sun); sc.collection.objects.link(so)
    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam")); cam.data.clip_end = 500; sc.collection.objects.link(cam); sc.camera = cam; sc.render.engine = "CYCLES"; sc.cycles.samples = 64; sc.cycles.use_denoising = True; sc.cycles.transparent_max_bounces = 16
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 960, 640, 100; sc.render.image_settings.file_format = "PNG"; sc.view_settings.view_transform = "AgX"; tiles = []
    for name, at, to, lens, day in VIEWS:
        cam.location = B(at); cam.rotation_euler = (B(to) - B(at)).to_track_quat("-Z", "Y").to_euler(); cam.data.lens = lens
        so.rotation_euler = Vector(B((.45, -.70, -.60))).to_track_quat("-Z", "Y").to_euler(); sun.energy = 3.4 if day > .5 else 0.0; bg.inputs[0].default_value = (.42, .55, .78, 1) if day > .5 else (.16, .20, .42, 1); bg.inputs[1].default_value = .9 if day > .5 else .35
        p = out / f"{name}.png"; sc.render.filepath = str(p); bpy.ops.render.render(write_still=True); im = bpy.data.images.load(str(p)); a = np.empty(len(im.pixels), np.float32); im.pixels.foreach_get(a); tiles.append(a.reshape(im.size[1], im.size[0], im.channels)[::-1, :, :3].copy()); bpy.data.images.remove(im)
    write_png(out / "sheet.png", np.vstack([np.hstack(tiles[:2]), np.hstack(tiles[2:])])); print(f"inspection sheet: {out / 'sheet.png'} (1920x1280)")


def main():
    if "--dry-run" in ARGS:
        build(); keep = arg("--textures")
        if keep: keep.mkdir(parents=True, exist_ok=True)
        for name, t in textures().items():
            for k, a in zip(("albedo", "emission") if name == CUTOUT else ("albedo", "normal", "orm", "emission"), t):
                assert a.shape[:2] == (N, N) and a.shape[2] == (4 if name == CUTOUT and k == "albedo" else 3) and np.isfinite(a).all() and a[..., :3].max() > .5 and a.std() > .005, (name, k, a.max()); print(f"  {name}_{k:<9} {a.shape[1]}x{a.shape[0]}x{a.shape[2]}  max {a.max():.2f} mean {a.mean():.2f}")
                if keep: write_png(keep / f"{name}_{k}.png", a)
        print("DRY RUN OK: nothing exported"); return
    if bpy is None: sys.exit("run this inside Blender, or pass --dry-run")
    bpy.ops.wm.read_factory_settings(use_empty=True); build(); tmp = Path(tempfile.mkdtemp(prefix="hawwaffle_tex_"))
    try:
        to_objects(make_materials(tmp, textures())); OUT.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", export_yup=True, export_apply=False, export_image_format="AUTO", export_tangents=True, export_vertex_color="ACTIVE", export_all_vertex_colors=False, export_animations=False, export_cameras=False, export_lights=False)
        patch_glb(OUT); verify_glb(OUT)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    if RENDER: render_sheet(RENDER)


if __name__ == "__main__":
    main()
