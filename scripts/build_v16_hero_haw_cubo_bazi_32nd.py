#!/usr/bin/env python3
"""
V16  SE HAWTHORNE 31st - 33rd HERO  (El Cubo de Cuba 3106, Mud Bay 3130, the 1925 Hawthorne Building 3202-3210 with Bazi at 1522 SE 32nd; opposite: 3129, 3145, 3207)
--------------------------------------------------------------------------------------------------------------------------------------------------------
Blender --background --python scripts/build_v16_hero_haw_cubo_bazi_32nd.py [-- --render /tmp/v16_hero_haw_cubo_bazi_sheet] [--out x.glb]
python3 scripts/build_v16_hero_haw_cubo_bazi_32nd.py --dry-run [--textures DIR]     geometry, budget, bounds, texture checks; no Blender

Sources (looked at, not invented):
  data/street_level_refs/           bldg_1S1E01CA-4800-B2 (Cubo, west wall), -4800-B3 (pink block wall and roll-up door of 1505 SE 32nd), -3400-B1 (Hawthorne
                                    Cutlery bay), 1S1E01BD-21400-B1 (Backstory Books), -21300-B1 (take-out window on 32nd), -21200-B1 (the Tov bus)
  data/buildings.geojson            seven surveyed footprints with lidar heights, projected with the repo's LocalProjection constants
  godot_sim/data/sim_runtime.json   the DEM every foundation, apron and prop stands on
  PortlandMaps Summer / Winter 2024 ortho   every roof, skylight, duct, umbrella and cart; parapet heights and the three deco fins of 3130 from winter shadows
  Wikimedia Commons, Another Believer       Cubo: mural, sign, door, lamps at dusk, dining room (May and July 2022, January 2025); Khao Moo Dang front (January 2025);
                                    the Tov bus (July 2022, June 2025); the west wall of 1522 SE 32nd and the room behind it (November 2025)

Where the brief and the evidence disagree, the evidence wins:
  * Hawthorne runs along z -159. Cubo, 3130 and 3202-3210 stand on its SOUTH side and face north; 3129, 3145 and 3207 are the NORTH side.
  * 1S1E01CA-3400-B1 and -4800-B3 are not single buildings: lidar merged two attached houses into the first and two garages into the second. All are built.
  * The 1948 block on the corner of 32nd (1S1E01CA-4800-B1) shares a wall and an address with the 1972 one, so it is part of this hero.
  * Bazi closed; Master Kong has had its rooms since late 2022. The wall, roll-up door, round bulb sign, awning and tables are as photographed in 2025,
    with Bazi's name in the places where Master Kong's now is, because the brief asks for the Belgian tavern.
Interpretation, because no picture shows them: the Hawthorne fronts of 3130 and 1505, bays 3202, 3204 and 3210, Bazi's lettering style, all rear walls,
the colours of the attached houses, interior positions, the small print of menus and boards, the plain lettering of the food carts, and the end of the
word on the banner at 3206 (the picture stops at AMERI). Utility poles, street lights, street signs, street trees and the kerbside seating deck in the
Hawthorne roadway belong to the game or to the road, so they are not modelled.

Geometry is authored in Godot world metres (x east, y up, z south) and exported 1:1, so the GLB mounts at Vector3.ZERO.
Collider volumes travel as empties under HawCuboBazi_Markers (BOX_, FLOOR_, PROP_ centred; POLE_ at the foot; scale = size).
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
    if _py and "HAWCUBO_REEXEC" not in os.environ:
        os.execve(str(_py[-1]), [str(_py[-1]), *sys.argv], {**os.environ, "HAWCUBO_REEXEC": "1"})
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
OUT = arg("--out", ROOT / "godot_sim" / "assets_v4" / "v16_hero_haw_cubo_bazi_32nd.glb").resolve()
RENDER = arg("--render")
LAT0, LON0 = 45.510639853548, -122.62234398286          # geo_utils.LocalProjection origin
MIN_TRIS, MAX_TRIS = 14000, 17500
N = 2048                                                # every texture is N x N

# ------------------------------------------------------------------------------------------------ ground and footprints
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
SURVEY = {                                              # BLDG_ID: (corners, xmin, xmax, zmin, zmax) as the file has them today
    "1S1E01CA-4800-B2": (6, -883.28, -870.25, -148.15, -132.58), "1S1E01CA-4800-B3": (12, -860.89, -832.94, -148.50, -102.24), "1S1E01CA-4800-B1": (5, -833.13, -822.96, -148.41, -117.55),
    "1S1E01CA-3400-B1": (18, -805.25, -758.48, -148.71, -98.54), "1S1E01BD-21400-B1": (6, -847.84, -837.33, -190.21, -170.24), "1S1E01BD-21300-B1": (10, -834.31, -819.94, -193.07, -170.53),
    "1S1E01BD-21200-B1": (4, -792.58, -774.35, -185.89, -177.47)}
RINGS, OTHERS = {}, []                                  # OTHERS: neighbours within reach, for the shell_cut check
for _f in json.loads((ROOT / "data/buildings.geojson").read_text())["features"]:
    _id = _f["properties"]["BLDG_ID"]
    for _p in ([_f["geometry"]["coordinates"]] if _f["geometry"]["type"] == "Polygon" else _f["geometry"]["coordinates"]):
        _q = project(_p[0][:-1])
        if _id in SURVEY: RINGS[_id] = _q
        elif -930 < _q[0][0] < -710 and -235 < _q[0][1] < -55: OTHERS.append((_id, _q))
for _id, (_n, *_w) in SURVEY.items():
    _p = RINGS[_id]; _g = [min(p[0] for p in _p), max(p[0] for p in _p), min(p[1] for p in _p), max(p[1] for p in _p)]
    assert len(_p) == _n and all(abs(a - b) < .15 for a, b in zip(_g, _w)), (_id, "the survey polygon changed", len(_p), _g)

WALK = .26                                              # pbot_sidewalks_v4 lies this far above the DEM
walk = lambda x, z: dem(x, z) + WALK


def dem_min(R):
    return min(dem(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t) for a, b in zip(R, R[1:] + R[:1]) for t in np.linspace(0, 1, 21))


DEM_MIN = min(dem_min(R) for R in RINGS.values()); Y_SKIRT = DEM_MIN - 1.20
rect = lambda x0, x1, z0, z1: [(x0, z1), (x1, z1), (x1, z0), (x0, z0)]
# Walls follow the survey to 0.1 m. Every block is (west, east, north, south).
CU, CU_IX, CU_IZ = (-883.22, -870.26, -148.12, -132.60), -877.05, -141.88                         # Cubo is an L; (CU_IX, CU_IZ) is its inner corner
MB, PB = (-853.66, -832.95, -148.46, -117.62), (-832.95, -823.02, -148.38, -117.57)               # Mud Bay (1972) and the pink corner block (1948)
HW = (-805.18, -769.95, -148.63, -118.24)                                                         # the Hawthorne Building
BK, BK2 = (-847.80, -837.36, -175.46, -170.27), (-847.75, -839.60, -190.20, -175.46)              # Backstory Books: shop and the house behind
KM, KM2 = (-826.26, -819.96, -184.08, -170.54), (-834.30, -826.24, -193.00, -176.74)              # Khao Moo Dang and 3135 behind it
LOT = (-792.56, -774.37, -185.87, -177.50)                                                        # the low workshop at 3207
# Floors: a hand above the walk outside each front door and always above the terrain inside.
FC, FM, FP, FB, FK, FL = 47.46, 47.13, 46.99, 46.91, 46.88, 46.98
FBK = 47.38                                             # Backstory Books stands three steps up
C_SOF, C_EAVE, C_RIDGE = FC + 2.70, FC + 2.90, FC + 3.95
M_TOP, P_TOP, P_BACK, H_TOP = 53.12, 53.80, 53.00, 52.42
M_ROOF, P_ROOF, H_ROOF = M_TOP - .45, P_BACK - .40, H_TOP - .45


def srgb(r, g, b, k=1.0):
    f = lambda c: ((c / 255.0) / 12.92 if c <= 10.31 else ((c / 255.0 + 0.055) / 1.055) ** 2.4) * k
    return (f(r), f(g), f(b), 1.0)


WHITE = (1.0, 1.0, 1.0, 1.0)
BLACK, STEEL, GREYST, GALV = srgb(30, 31, 34), srgb(50, 52, 56), srgb(98, 102, 104), srgb(176, 180, 184)
OFFWHITE, CREAM, TEAL, CUBARED, PICNIC, YPOT = srgb(238, 236, 231), srgb(228, 206, 142), srgb(20, 158, 160), srgb(186, 50, 32), srgb(132, 66, 44), srgb(232, 214, 110)
RUST, TIN, NAVYB, BLUEG, PINK, MAROON = srgb(196, 132, 104), srgb(206, 212, 218), srgb(38, 62, 92), srgb(112, 132, 150), srgb(214, 178, 158), srgb(126, 42, 46)
ORANGE, CAPBL, AWNGR, STUCW = srgb(222, 150, 66), srgb(50, 64, 84), srgb(20, 62, 50), srgb(236, 238, 242)
AQUA, COPPER, CHARC, LAPW, TAUPE, SHGREY, SHDARK, SHTAN = srgb(74, 206, 200), srgb(206, 132, 82), srgb(66, 70, 80), srgb(240, 240, 234), srgb(158, 148, 150), srgb(178, 180, 184), srgb(106, 112, 122), srgb(196, 180, 152)
WOODD, CEDAR, FENCE, BUSRED, BUSRAIL, OAK, DARKW = srgb(112, 84, 62), srgb(184, 122, 72), srgb(190, 78, 50), srgb(206, 32, 48), srgb(226, 42, 44), srgb(198, 138, 80), srgb(86, 52, 36)
BRICKC, TERRA, REDPL, GREENP, GREENC = srgb(168, 84, 62), srgb(184, 104, 70), srgb(222, 24, 28), srgb(60, 142, 96), srgb(64, 176, 70)


# ------------------------------------------------------------------------------------------------ texture sheets
# Trim bands run the full width and repeat along u. name: (pixel rows, metres tall, metres wide, upwards: "world" keeps courses level, "free" starts at the
# foot of each face, None stretches once over the face)
FBANDS = {"STUCCO": (512, 4.0, 16.0, "free"), "CMU": (256, 2.0, 16.0, "world"), "LAP": (256, 1.6, 12.8, "world"), "SHAKE": (192, 1.2, 12.8, "world"), "CONCRETE": (192, 2.4, 25.6, None), "VBOARD": (160, 3.0, 12.8, None), "ROLLUP": (160, 3.0, 12.8, None),
          "WOOD": (128, .9, 7.2, None), "METAL": (64, .30, 8.0, None), "STEEL": (64, .30, 8.0, None), "PAINT": (64, .30, 8.0, None)}
GBANDS = {"MEMB": (384, 7.8, 32.0, "free"), "SHINGLE": (448, 4.6, 21.0, "free"), "CORR": (384, 4.0, 16.0, None), "FLAG": (320, 3.0, 19.2, "free"), "ASPH": (256, 4.0, 32.0, "free"), "POLY": (128, 3.0, 16.0, None), "SOIL": (128, 2.0, 32.0, "free")}
IBANDS = {"FLOORC": (160, 5.0, 32.0, "free"), "FLOORW": (160, 2.5, 16.0, "free"), "PLASTER": (64, .5, 8.0, None), "PLANK": (128, 1.1, 8.8, None)}


def _rows(bands, total):
    y, out = 0, {}
    for k, b in bands.items():
        out[k] = (y, y + b[0]); y += b[0]
    assert y == total, y
    return out


SHEETS = {"HB_Facade": (FBANDS, _rows(FBANDS, N)), "HB_RoofGround": (GBANDS, _rows(GBANDS, N)), "HB_Interior": (IBANDS, _rows(IBANDS, 512))}
BAND_OF = {k: m for m, (b, _) in SHEETS.items() for k in b}
# Picture regions in pixels (x, y, w, h), y down. Interior pictures start below the interior bands.
IREG = {"CUBOIN": (0, 512, 1024, 320), "CUBOW": (1024, 512, 1024, 320), "BAZIBAR": (0, 832, 1024, 320), "BAZIDIN": (1024, 832, 1024, 320), "KNIVES": (0, 1152, 1024, 320), "VINTAGE": (1024, 1152, 1024, 320),
        "PETS": (0, 1472, 1024, 320), "SHELVES": (1024, 1472, 1024, 320), "NOODLE": (0, 1792, 768, 256), "BUSIN": (768, 1792, 512, 256), **{f"WIN{i}": (1280 + 256 * i, 1792, 256, 256) for i in range(3)}}
MREG = {"MURALN": (0, 0, 2048, 896), "MURALS": (0, 896, 2048, 896), "REDWALL": (0, 1792, 2048, 256)}                      # the mural in two halves, and lamp-lit red stucco
SREG = {"CUBO": (0, 0, 768, 480), "KMD": (768, 0, 704, 320), "MUDBAY": (768, 320, 704, 160), "BAZIR": (1472, 0, 448, 448), "OPENV": (1920, 0, 128, 320), "EXIT": (1920, 320, 128, 64),
        "BAZID": (0, 480, 768, 336), "CUTBL": (768, 480, 256, 336), "CMENU": (1280, 480, 320, 336), "CHANG": (1600, 480, 320, 336), "HTG": (1920, 480, 128, 336),
        "BUSF": (0, 816, 416, 544), "BUSS": (416, 816, 1568, 544), "AFCUBO": (0, 1360, 224, 320), "AFBAZI": (224, 1360, 224, 320), "AFKMD": (448, 1360, 224, 320), "BOOKWIN": (672, 1360, 320, 320),
        "BLVINT": (992, 1360, 320, 160), "BL3210": (992, 1520, 320, 160), "CART1": (1312, 1360, 736, 320), "CART2": (0, 1680, 640, 256), "VALCUT": (640, 1680, 896, 64), "VALGRN": (640, 1744, 896, 64),
        "AMERI": (640, 1808, 448, 64), "TOV": (1088, 1808, 128, 128), "KMENU": (1216, 1808, 192, 128), "PLAID": (1408, 1808, 128, 128), "POSTER": (1536, 1680, 256, 256), "TAPLIST": (1792, 1680, 256, 256)}
SWATCH = {n: i for i, n in enumerate(["white", "warm", "red", "amber", "ink", "green", "blue", "gold"])}
SW_Y = 1936                                             # row of flat glowing swatches, 64 px each
CREG = {"AWNH": (0, 0, 1024, 256), "AWNB": (1024, 0, 1024, 256), "BOOKS": (0, 256, 768, 224), "CUTW": (0, 480, 384, 160), "KNIFE": (384, 480, 384, 96), "ADA": (384, 576, 64, 64), "N3106": (0, 640, 256, 128), "N3208": (256, 640, 256, 128), "N1522": (512, 640, 256, 128),
        "BOOKSV": (768, 256, 128, 512), "PALM": (896, 256, 512, 512), "BULBS": (1408, 448, 640, 64), "MUDWIN": (1408, 512, 640, 256), **{f"LEAF{i}": (512 * i, 768, 512, 512) for i in range(4)},
        "KMDW": (0, 1280, 512, 384), "FLOWER": (512, 1280, 512, 384), "BAMBOO": (1024, 1280, 512, 384), "BIKE": (1536, 1280, 512, 384), "CANV": (0, 1664, 256, 256), "CANV2": (256, 1664, 256, 256), "BAZIW": (512, 1664, 512, 192)}
REGIONS = {**{k: ("HB_Interior", r) for k, r in IREG.items()}, **{k: ("HB_Mural", r) for k, r in MREG.items()}, **{k: ("HB_Signage", r) for k, r in SREG.items()}, **{k: ("HB_DecalCutouts", r) for k, r in CREG.items()}}
MATS = ("HB_Facade", "HB_RoofGround", "HB_Mural", "HB_Interior", "HB_Signage", "HB_DecalCutouts", "HB_GlassClear", "HB_GlassTint")
OBJECTS = ("HawCuboBazi_Cubo", "HawCuboBazi_MudBay", "HawCuboBazi_HawthorneBuilding", "HawCuboBazi_NorthSide", "HawCuboBazi_Houses", "HawCuboBazi_Signage", "HawCuboBazi_Interior", "HawCuboBazi_Site")

# ------------------------------------------------------------------------------------------------ mesh buckets
BUCKETS, OBJ = {}, OBJECTS[0]


def on(name):
    """Following geometry goes to this object."""
    global OBJ
    OBJ = "HawCuboBazi_" + name; assert OBJ in OBJECTS, name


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
    mat = BAND_OF[name]; bands, rows = SHEETS[mat]; _, hm, wm, rep = bands[name]; y0, y1 = rows[name]
    U = [float(p @ s) / wm for p in pts]; off = math.floor(min(U)); tt = [float(p @ t_ax) for p in pts]
    vv = lambda t: 1 - (y1 - 1.5 - min(max(t, 0), 1) * (y1 - y0 - 3)) / N
    if rep:
        R = [np.r_[p, c, u - off] for p, c, u in zip(pts, cols, U)]; q0 = [(t - (min(tt) if rep == "free" else 0)) / hm for t in tt]
        for k in range(math.floor(min(q0) + 1e-6), math.ceil(max(q0) - 1e-6)):
            P, q = _split(R, q0, k, k + 1)
            if len(P) >= 3 and np.linalg.norm(normal([a[:3] for a in P])) > 2e-6:
                emit(mat, [a[:3] for a in P], [(a[7], vv(t - k)) for a, t in zip(P, q)], [a[3:7] for a in P])
    else:
        lo, hi = min(tt), max(tt); emit(mat, pts, [(u - off, vv((t - lo) / max(hi - lo, 1e-6))) for u, t in zip(U, tt)], cols)


def S(region, pts, col=WHITE, sub=(0, 0, 1, 1)):
    """Picture quad: pts bottom-left, bottom-right, top-right, top-left as read. sub: part of the picture, v up."""
    P(region, pts, [(sub[0], sub[1]), (sub[2], sub[1]), (sub[2], sub[3]), (sub[0], sub[3])], col)


def P(region, pts, uv, col=WHITE):
    """Any flat polygon in one picture; uv run 0..1 over the picture, v up."""
    mat, (x, y, w, h) = REGIONS[region]; m = 1.5; emit(mat, pts, [((x + m + (w - 2 * m) * a) / N, 1 - (y + h - m - (h - 2 * m) * b) / N) for a, b in uv], col)


def E(sw, pts, out=None, faces=None, smooth=False, col=WHITE):
    """Glowing polygon in one flat swatch colour."""
    pts = [V(*p) for p in pts]
    if out is not None and normal(pts) @ np.array(out, float) < 0: pts.reverse()
    emit("HB_Signage", pts, [((SWATCH[sw] * 64 + 32) / N, 1 - (SW_Y + 32) / N)] * len(pts), col, faces, smooth)


def glass(pts, out, mat="HB_GlassClear"):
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


# A wall named by the side it faces: u runs left to right for somebody standing outside.
def face(side, x0, x1, z0, z1):
    """One side of a block given as (west, east, north, south)."""
    return Wall(*{"n": ((x1, z0), (x0, z0)), "s": ((x0, z1), (x1, z1)), "w": ((x0, z0), (x0, z1)), "e": ((x1, z1), (x1, z0))}[side])


# ------------------------------------------------------------------------------------------------ markers
MARK = []


def mark(kind, pos, R=None, scale=(1, 1, 1)):
    MARK.append((f"{kind}_{len(MARK):03d}", tuple(map(float, pos)), np.eye(3) if R is None else np.array(R, float), tuple(map(float, scale))))


def solid(w, u0, u1, v0, v1, d0, d1, kind="BOX"):
    mark(kind, w.p((u0 + u1) / 2, (v0 + v1) / 2, (d0 + d1) / 2), np.c_[w.u, UP, w.n], (u1 - u0, v1 - v0, d1 - d0))


def flat(name, x0, x1, z0, z1, y, col=WHITE, up=True):
    T(name, [(x0, y, z1), (x1, y, z1), (x1, y, z0), (x0, y, z0)], col, UP if up else -UP)


def floor_mark(x0, x1, z0, z1, y, t=.30):
    mark("FLOOR", ((x0 + x1) / 2, y - t / 2, (z0 + z1) / 2), None, (x1 - x0, t, z1 - z0))


def slab4(kind, a, b, c, d, t=.30, lap=0):
    """Tilted slab collider whose top carries the corners a, b (one edge) and d, c (the opposite edge); lap runs it on past both."""
    a, b, c, d = (V(*p) for p in (a, b, c, d)); e1, e2 = (b - a + c - d) / 2, (d - a + c - b) / 2; s = unit(e1); up = np.cross(s, e2); up = unit(up if up[1] > 0 else -up); f = np.cross(s, up); m = (a + b + c + d) / 4
    mark(kind, m - up * t / 2, np.c_[s, up, f], (float(np.linalg.norm(e1)), t, abs(float(e2 @ f)) + 2 * lap))


def apron(w, u0, u1, d, y, name="FLAG", col=WHITE, d1=0.0, lap=.06):
    """Paving in front of a wall: public walk level at distance d, floor level y at distance d1, with its collider."""
    a, b = w.xz(u0, d), w.xz(u1, d); q = [V(a[0], walk(*a) + .012, a[1]), V(b[0], walk(*b) + .012, b[1]), w.p(u1, y, d1), w.p(u0, y, d1)]; T(name, q, col, UP); slab4("FLOOR", *q, lap=lap)


def skirt(R, top, d=.012, col=None):
    """Buried concrete foundation round a footprint ring, down to 1.2 m under the lowest grade of the whole site."""
    if sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(R, R[1:] + R[:1])) > 0: R = R[::-1]
    for a, b in zip(R, R[1:] + R[:1]):
        w = Wall(a, b); w.q("CONCRETE", -d, w.L + d, Y_SKIRT, top, d, col or mul(WHITE, .82))


# ------------------------------------------------------------------------------------------------ shared parts
def frame(w, h, d, us=(), vs=(), col=BLACK, t=.06, g="HB_GlassClear", door=None, mat="PAINT", both=False):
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
        if b - a > .08 and hi - lo > .08: glass(w.r(a, b, lo + .01, hi - .01, d - .025), w.n, g)


def leaf(w, hinge, d, width, y, col, hgt=2.15, t=.11):
    """A glazed door standing open at a right angle into the room."""
    q = Wall(w.xz(hinge, d), w.xz(hinge, d - width)); frame(q, (0, width, y + .02, y + hgt), .02, col=col, t=t, both=True)
    for s in (.06, -.06): tube("METAL", q.p(width - .14, y + .85, s), q.p(width - .14, y + 1.30, s), .014, .014, 3, GALV)


def win(w, h, k, trim=OFFWHITE, d=.0, t=.10, tint=WHITE, bars=True):
    """House window: painted surround, lit room or curtain, meeting rail."""
    u0, u1, v0, v1 = h; w.q("PAINT", u0 - t, u1 + t, v0 - t, v1 + t, d + .02, trim); S(f"WIN{k % 3}", w.r(u0, u1, v0, v1, d + .03), tint)
    w.b("PAINT", u0 - t - .04, u1 + t + .04, v0 - t - .05, v0 - t, d, d + .09, trim, bottom=True)
    if bars: w.q("PAINT", u0, u1, (v0 + v1) / 2 - .025, (v0 + v1) / 2 + .025, d + .04, trim)


def trim(w, h, col, t=.09, d=.03, sill=True):
    """Flat surround of an opening."""
    u0, u1, v0, v1 = h
    for a, b, lo, hi in ((u0 - t, u1 + t, v1, v1 + t), (u0 - t, u0, v0, v1), (u1, u1 + t, v0, v1)) + (((u0 - t, u1 + t, v0 - t, v0),) if sill else ()): w.q("PAINT", a, b, lo, hi, d, col)


def room(w, u0, u1, d0, d1, y, top, pic=None, fl="FLOORC", wc=WHITE, fc=WHITE, cc=OFFWHITE, side=None, pv=(0, 1), sides="lr"):
    """Interior behind wall w, from depth d0 to d1, open to the street. pic covers the back wall, side the two flanks."""
    T(fl, [w.p(u0, y, -d0), w.p(u1, y, -d0), w.p(u1, y, -d1), w.p(u0, y, -d1)], fc, UP); T("PLASTER", [w.p(u0, top, -d0), w.p(u1, top, -d0), w.p(u1, top, -d1), w.p(u0, top, -d1)], cc, -UP)
    if pic: S(pic, w.r(u0, u1, y, top, -d1), sub=(0, pv[0], 1, pv[1]))
    else: w.q("PLASTER", u0, u1, y, top, -d1, wc)
    for k, a, b in (("l", (u0, d1), (u0, d0)), ("r", (u1, d0), (u1, d1))):
        if k not in sides: continue
        q = Wall(w.xz(a[0], -a[1]), w.xz(b[0], -b[1])); q = q if q.n @ (w.u * (1 if k == "l" else -1)) > 0 else Wall(w.xz(b[0], -b[1]), w.xz(a[0], -a[1]))
        S(side, q.r(0, q.L, y, top)) if side else q.q("PLASTER", 0, q.L, y, top, 0, wc)
        solid(w, *((a[0] - .15, a[0]) if k == "l" else (a[0], a[0] + .15)), y - .2, top, -d1, -d0)
    solid(w, u0, u1, y - .2, top, -d1 - .25, -d1 + .02); solid(w, u0, u1, y - .30, y, -d1, -d0, "FLOOR")


def pendant(x, y, z, top, col=BLACK, r=.20, bulb="warm"):
    tube("PAINT", (x, y + .15, z), (x, top, z), .008, .008, 3, BLACK); tube("PAINT", (x, y, z), (x, y + .16, z), r, .05, 6, col); E(bulb, [(x + r * .8 * math.cos(a), y + .012, z + r * .8 * math.sin(a)) for a in np.arange(6) * math.pi / 3], -UP)


def table(x, z, y, sx=.75, sz=.75, col=OAK, h=.75):
    box("PAINT" if col in (BLACK, OFFWHITE) else "WOOD", (x, y + h - .025, z), (sx, .05, sz), col); tube("PAINT", (x, y, z), (x, y + h - .05, z), .04, .04, 4, BLACK); tube("PAINT", (x, y, z), (x, y + .03, z), .24, .2, 5, BLACK, True); mark("PROP", (x, y + h / 2, z), None, (sx, h, sz))


def chair(x, z, y, yaw, col=BLACK, seat=BLACK):
    """Ladder-back chair: seat, two splayed side frames, back."""
    R = rot_y(yaw); c = V(x, y, z); q = lambda a, b, d: c + R @ V(a, b, d); box("PAINT", c + UP * .45, (.40, .04, .40), seat, yaw)
    for lo, hi in ((.58, .68), (.78, .90)):
        pts = [q(-.19, lo, -.18), q(.19, lo, -.18), q(.19, hi, -.21), q(-.19, hi, -.21)]; T("PAINT", pts, col, R @ V(0, 0, 1)); T("PAINT", pts, mul(col, .8), R @ V(0, 0, -1))
    for a in (-.18, .18): tube("PAINT", q(a, 0, -.20), q(a, .92, -.21), .016, .016, 3, col); tube("PAINT", q(a, 0, .18), q(a, .44, .17), .016, .016, 3, col)


def stool(x, z, y, h=.72, col=REDPL, top=None, r=.17):
    tube("PAINT", (x, y, z), (x, y + h, z), r * 1.15, r * .85, 4, col); tube("PAINT", (x, y + h, z), (x, y + h + .04, z), r, r, 6, top or col, True); mark("PROP", (x, y + h / 2, z), None, (2 * r, h, 2 * r))


def barstool(x, z, y, w):
    """Bar stool on four wooden legs in a mustard slip cover, its back to wall w."""
    R = np.c_[w.u, UP, w.n]; c = V(x, y, z); q = lambda a, b, d: c + R @ V(a, b, d); mus = srgb(206, 176, 60); box("PAINT", q(0, .74, 0), (.40, .07, .38), mus, R=R); box("PAINT", q(0, .96, .18), (.40, .42, .05), mus, R=R)
    for a in (-.16, .16):
        for d in (-.15, .15): tube("WOOD", q(a * 1.15, 0, d * 1.15), q(a, .71, d), .018, .020, 3, OAK)
    mark("PROP", q(0, .58, 0), R, (.42, 1.16, .40))


def picnic(x, z, y, yaw=0.0, col=PICNIC, L=1.80):
    """Timber picnic table with attached benches, its length along local x."""
    R = rot_y(yaw); c = V(x, y, z); q = lambda a, b, d: c + R @ V(a, b, d); box("WOOD", q(0, .74, 0), (L, .05, .72), col, yaw)
    for s in (-1, 1): box("WOOD", q(0, .44, s * .62), (L, .05, .26), col, yaw)
    for a in (-L / 2 + .28, L / 2 - .28):
        box("WOOD", q(a, .40, 0), (.05, .09, 1.44), mul(col, .85), yaw)
        for s in (-1, 1):
            p0, p1 = q(a + .05, 0, s * .58), q(a + .05, .72, s * .18); e = R @ V(.045, 0, 0); f = R @ V(0, 0, .05)
            for o, sg in ((e, 1), (-e, -1)): T("WOOD", [p0 + o - f, p0 + o + f, p1 + o + f, p1 + o - f], mul(col, .8), o)
            for o in (f, -f): T("WOOD", [p0 + o - e, p0 + o + e, p1 + o + e, p1 + o - e], mul(col, .75), o)
    mark("PROP", c + UP * .39, R, (L, .78, 1.50))


def leaves(x, y, z, r, h, kind="LEAF0", n=3, yaw=0.0, col=WHITE):
    """Shrub from crossed leaf cards."""
    for i in range(n):
        a = yaw + math.pi * i / n; u = V(math.cos(a), 0, math.sin(a)) * r; c = V(x, y, z); S(kind, [c - u, c + u, c + u + UP * h, c - u + UP * h], mul(col, 1 - .12 * i))


def pot(x, z, y, r=.30, h=.48, col=YPOT, top=.55, kind="LEAF3", n=3):
    tube("PAINT", (x, y - .03, z), (x, y + h, z), r * .80, r, 8, col); T("SOIL", [(x + r * .92 * math.cos(a), y + h - .03, z + r * .92 * math.sin(a)) for a in np.arange(8) * math.pi / 4], WHITE, UP); leaves(x, y + h - .05, z, r * 1.35, top, kind, n, x * 3.1); mark("PROP", (x, y + (h + .3) / 2, z), None, (2 * r, h + .3, 2 * r))


def planter(x, z, y, s=1.16, h=.98, col=TEAL, sz=None):
    """Board planter with a cap rim, as Cubo's teal boxes."""
    sz = sz or s; box("WOOD", (x, y + h / 2 - .04, z), (s, h - .08, sz), col, skip="bt"); box("WOOD", (x, y + h - .10, z), (s + .08, .20, sz + .08), mul(col, 1.08), skip="bt")
    q = rect(x - s / 2, x + s / 2, z - sz / 2, z + sz / 2)
    for k in (.33, .66):
        for a, b in zip(q, q[1:] + q[:1]): Wall(a, b).q("PAINT", 0, math.dist(a, b), y + h * k - .012, y + h * k + .012, .004, mul(col, .45))
    flat("SOIL", x - s / 2 - .04, x + s / 2 + .04, z - sz / 2 - .04, z + sz / 2 + .04, y + h); mark("PROP", (x, y + h / 2, z), None, (s + .08, h, sz + .08))


def palm(x, z, y, h=1.9, n=13, size=1.25, seed=1):
    """Windmill palm: shaggy trunk and a head of folded fan leaves."""
    g = random.Random(seed); a = V(x, y, z); b = a + V(g.uniform(-.1, .1), h * .55, g.uniform(-.1, .1)); c = b + V(g.uniform(-.12, .12), h * .45, g.uniform(-.12, .12))
    tube("WOOD", a, b, .11, .13, 6, srgb(96, 78, 60)); tube("WOOD", b, c, .13, .17, 6, srgb(122, 100, 74))
    for i in range(n):
        t = 2 * math.pi * i / n + g.uniform(-.2, .2); el = (.95, .45, -.05, .25)[i % 4] + g.uniform(-.12, .12); f = V(math.cos(t) * math.cos(el), math.sin(el), math.sin(t) * math.cos(el)); s = unit(np.cross(f, UP)) * size * .5; up = unit(np.cross(s, f)); p0 = c + f * .28; p1 = c + f * (.28 + size); dr = UP * -.22 * (1.2 - el)
        e = f * size * .05 - up * .10; t_ = dr - up * .14
        for q, k in ((-s, 0), (s, 1)): S("PALM", [p0, p0 + q + e, p1 + q + t_, p1 + dr], mul(WHITE, .9 + .1 * k), (.5, 0, k, 1))
    mark("POLE", a, None, (.34, h, .34))


def umbrella(x, z, y, region="CANV", r=1.25, h=2.35, n=6, shut=False):
    tube("METAL", (x, y, z), (x, y + h, z), .022, .022, 4, GALV); ring = [V(x + r * math.cos(t), y + h - .42, z + r * math.sin(t)) for t in (np.arange(n) + .5) * 2 * math.pi / n]; top = V(x, y + h + .02, z)
    for a, b in zip(ring, ring[1:] + ring[:1]): P(region, [b, a, top], [(0, 0), (1, 0), (.5, 1)]); S(region, [b - UP * .14, a - UP * .14, a, b], mul(WHITE, .9), (0, 0, 1, .12))
    mark("POLE", (x, y, z), None, (.10, h, .10))


def canvas(w, a, b, top, low_, proj, skin, val, vh=.30, d0=.03, tri=AWNGR, rep=1.0, both=True):
    """Shed awning: one double-sided sheet, a lettered valance and closed ends."""
    S(skin, [w.p(a, low_, proj), w.p(b, low_, proj), w.p(b, top, d0), w.p(a, top, d0)], sub=(0, 0, rep, 1)); S(val, w.r(a, b, low_ - vh, low_ + .01, proj)); w.q("PAINT", a, b, low_ - vh, low_, proj - .01, mul(tri, .7), back=True)
    for u, o in ((a + .01, -w.u), (b - .01, w.u)):
        t = [w.p(u, low_ - vh, proj), w.p(u, low_, proj), w.p(u, top, d0), w.p(u, low_ - vh, d0)]; T("PAINT", t, tri, o)
        if both: T("PAINT", t, mul(tri, .7), -o)


def blade(w, u, v0, v1, d0, d1, region, arm=True, th=.08, col=BLACK):
    """Sign hung at a right angle to the wall, read from both directions."""
    a, b = w.p(u, 0, d0), w.p(u, 0, d1)
    for s in (-1, 1): o = w.u * s * (th / 2 + .004); l, r = (b, a) if s > 0 else (a, b); S(region, [l + o + UP * v0, r + o + UP * v0, r + o + UP * v1, l + o + UP * v1])
    box("PAINT", (a + b) / 2 + UP * (v0 + v1) / 2, (th, v1 - v0 + .05, d1 - d0 + .05), col, skip="", R=np.c_[w.u, UP, w.n])
    if arm:
        for v in (v0 + .15, v1 - .15): tube("STEEL", w.p(u, v, 0), w.p(u, v, d0), .02, .02, 3, BLACK)


def coping(w, top, t=.30, col=CAPBL, e0=1, e1=1, back=None, bc=OFFWHITE, h=.12):
    """Metal cap on a parapet, and the face behind it down to the roof."""
    w.run("PAINT", [(.03, top - h), (.03, top), (-t, top)], e0, e1, col)
    if back is not None: T("STUCCO", [w.p(t * e0, back, -t), w.p(w.L - t * e1, back, -t), w.p(w.L - t * e1, top, -t), w.p(t * e0, top, -t)], bc, -w.n)


def vent(x, z, y, sx, sz, h, col=GALV, fan=False, lift=.10):
    box("METAL", (x, y + h / 2 + lift, z), (sx, h, sz), col)
    if fan: tube("PAINT", (x, y + h + lift, z), (x, y + h + lift + .08, z), min(sx, sz) * .38, min(sx, sz) * .38, 8, BLACK, True)


def pipe(x, z, y, h=.55, r=.07, col=GALV): tube("METAL", (x, y - .1, z), (x, y + h, z), r, r, 4, col, True)


def skylight(x, z, y, sx, sz):
    box("METAL", (x, y + .12, z), (sx, .24, sz), GALV, skip="bt"); glass([(x - sx / 2, y + .26, z + sz / 2), (x + sx / 2, y + .26, z + sz / 2), (x + sx / 2, y + .26, z - sz / 2), (x - sx / 2, y + .26, z - sz / 2)], UP, "HB_GlassTint"); flat("PAINT", x - sx / 2, x + sx / 2, z - sz / 2, z + sz / 2, y + .20, STEEL)


def mushroom(x, z, y, r=.34, h=.62):
    """Kitchen exhaust fan: spun aluminium bowl on a curb."""
    tube("METAL", (x, y, z), (x, y + h * .45, z), r * .62, r * .62, 8, GALV); tube("METAL", (x, y + h * .45, z), (x, y + h * .72, z), r, r, 8, GALV, False); tube("METAL", (x, y + h * .72, z), (x, y + h, z), r, r * .55, 8, GALV, True); tube("METAL", (x, y + h * .44, z), (x, y + h * .46, z), r * .62, r, 8, GREYST)


def aframe(x, z, region, yaw=0.0, y=None):
    y = walk(x, z) if y is None else y; R = rot_y(yaw); q = lambda a, b, d: V(x, y, z) + R @ V(a, b, d)
    for s in (-1, 1): S(region, [q(-s * .31, .02, s * .24), q(s * .31, .02, s * .24), q(s * .31, .88, s * .03), q(-s * .31, .88, s * .03)])
    mark("PROP", (x, y + .45, z), R, (.62, .9, .48))


def lamp(w, u, v, d=.32):
    """Bullet spot under an eave, aimed at the wall."""
    a, b = w.p(u, v, d), w.p(u, v - .16, d - .10); tube("PAINT", a, b, .035, .065, 5, OFFWHITE); c = b + unit(b - a) * .004; r = .055; e1 = w.u; e2 = np.cross(unit(b - a), e1); E("warm", [c + r * (math.cos(t) * e1 + math.sin(t) * e2) for t in np.arange(5) * 2 * math.pi / 5], b - a)


def festoon(a, b, n=1, drop=.0):
    """String of lit bulbs as a cutout strip between two points."""
    a, b = V(*a), V(*b); L = float(np.linalg.norm(b - a)); n = max(n, math.ceil(L / 5.2)); pts = [a + (b - a) * k / n - UP * drop * 4 * (k / n) * (1 - k / n) for k in range(n + 1)]
    for p, q in zip(pts, pts[1:]): S("BULBS", [p - UP * .20, q - UP * .20, q, p], sub=(0, 0, min(1, max(1, round(L / n / .42)) / 12), 1))


def strip_fence(w, y, h, col, posts=0, name="VBOARD", d=0.0):
    """Board fence seen from both sides, with its collider."""
    w.q(name, 0, w.L, y, y + h, d + .03, col); w.q(name, 0, w.L, y, y + h, d - .03, mul(col, .8), back=True); T("WOOD", [w.p(0, y + h, d + .03), w.p(w.L, y + h, d + .03), w.p(w.L, y + h, d - .03), w.p(0, y + h, d - .03)], col, UP, w.u); solid(w, 0, w.L, y, y + h, d - .05, d + .05)
    for k in range(posts): u = w.L * k / max(posts - 1, 1); box("WOOD", w.p(u, y + h / 2 + .03, d), (.11, h + .12, .11), mul(col, .9))


# ------------------------------------------------------------------------------------------------ roofs
def hip(x0, x1, z0, z1, eave, ridge, over=.40, col=SHGREY, fas=OFFWHITE, name="SHINGLE", fh=.16):
    """Hipped roof over a rectangle, with fascia and soffit."""
    x0, x1, z0, z1 = x0 - over, x1 + over, z0 - over, z1 + over; lx, lz = x1 - x0, z1 - z0; h = min(lx, lz) / 2; mx, mz = (x0 + x1) / 2, (z0 + z1) / 2
    a, b = ((x0 + h, ridge, mz), (x1 - h, ridge, mz)) if lx >= lz else ((mx, ridge, z0 + h), (mx, ridge, z1 - h)); A, B, C, D = (x0, eave, z1), (x1, eave, z1), (x1, eave, z0), (x0, eave, z0)
    for P_, o in (((A, B, b, a), (0, 1, 1)), ((C, D, a, b), (0, 1, -1)), ((B, C, b), (1, 1, 0)), ((D, A, a), (-1, 1, 0))) if lx >= lz else (((B, C, a, b), (1, 1, 0)), ((D, A, b, a), (-1, 1, 0)), ((A, B, b), (0, 1, 1)), ((C, D, a), (0, 1, -1))): T(name, P_, col, o)
    eaves(x0, x1, z0, z1, eave, fas, fh)


def eaves(x0, x1, z0, z1, y, col, fh=.16):
    for s in "nsew": w = face(s, x0, x1, z0, z1); w.q("PAINT", 0, w.L, y - fh, y + .01, 0, col)
    flat("PAINT", x0, x1, z0, z1, y - fh, mul(col, .7), False)


def gable(x0, x1, z0, z1, eave, ridge, along="z", over=.35, rake=.30, col=SHGREY, wall=None, wc=WHITE, fas=OFFWHITE, name="SHINGLE", ends=(1, 1)):
    """Two-slope roof. wall: band for the end triangles; ends: which ends overhang (south or east first)."""
    if along == "z": e = lambda s, t, y: (x0 - over if s < 0 else x1 + over, y, t); lo, hi, mid, hw = z0 - rake * ends[1], z1 + rake * ends[0], (x0 + x1) / 2, (x1 - x0) / 2; top = lambda t: (mid, ridge, t)
    else: e = lambda s, t, y: (t, y, z0 - over if s < 0 else z1 + over); lo, hi, mid, hw = x0 - rake * ends[1], x1 + rake * ends[0], (z0 + z1) / 2, (z1 - z0) / 2; top = lambda t: (t, ridge, mid)
    dr = (ridge - eave) / hw * over; ye = eave - dr
    for s in (-1, 1):
        o = (s, 1, 0) if along == "z" else (0, 1, s); q = [e(s, lo, ye), e(s, hi, ye), top(hi), top(lo)]; T(name, q, col, o); T("PAINT", [V(*p) - UP * .10 for p in q], mul(fas, .6), -V(*o)); a, b = V(*e(s, lo, ye)), V(*e(s, hi, ye)); T("PAINT", [a - UP * .12, b - UP * .12, b, a], fas, (s, 0, 0) if along == "z" else (0, 0, s))
        for t, oo in ((lo, -1), (hi, 1)): a, b = V(*e(s, t, ye)), V(*top(t)); T("PAINT", [a - UP * .18, b - UP * .18, b + UP * .01, a + UP * .01], fas, (0, 0, oo) if along == "z" else (oo, 0, 0))
    if wall:
        for t, oo in ((z0 if along == "z" else x0, -1), (z1 if along == "z" else x1, 1)):
            q = [(x0, eave, t), (x1, eave, t), (mid, ridge - .02, t)] if along == "z" else [(t, eave, z0), (t, eave, z1), (t, ridge - .02, mid)]; T(wall, q, wc, (0, 0, oo) if along == "z" else (oo, 0, 0))


def walls(B, y0, y1, name, col, sides="nsew", holes={}, block=True):
    """Plain outer walls of a block, with colliders down to the foundation."""
    out = {}
    for s in sides:
        w = out[s] = face(s, *B); w.skin(name, 0, w.L, y0, y1, holes.get(s, ()), 0, col)
        if block: solid(w, 0, w.L, Y_SKIRT, y1, -.28, .02)
    return out


# ------------------------------------------------------------------------------------------------ 3106: El Cubo de Cuba
CN, CW_ = face("n", *CU), face("w", *CU)                # Hawthorne front (u from the east) and the mural wall on 31st (u from the north)
C_DOOR = (9.02, 9.98)                                   # the teal street door
C_WINS = ((.38, 1.92), (2.10, 3.62), (3.80, 5.05))      # black-framed dining room glazing
C_SASH = ((7.45, 8.68), (10.45, 11.88))                 # cream casements
C_MUR = (2.98, 15.40)                                   # the mural starts at the trim of the double doors
C_LAMPS = [3.5 + 1.32 * k for k in range(9)]            # bullet spots over the mural, 1.32 m apart (the glow is painted into the emission map)


def red_wall(w, a, b, v0, v1, holes=(), d=0.0):
    """Red stucco with the pools of lamp light that the eave spots throw on it: one picture, cut round the openings."""
    for lo, hi in zip(vs := sorted({v0, v1, *(v for h in holes for v in h[2:] if v0 < v < v1)}), vs[1:]):
        m, x = (lo + hi) / 2, a
        for h in [*sorted(h for h in holes if h[2] < m < h[3]), (b, b, 0, 0)]:
            if h[0] > x + 1e-6: k = math.floor(x / 15.9); S("REDWALL", w.r(x, h[0], lo, hi, d), sub=(x / 15.9 - k, (lo - v0) / (v1 - v0), min(1, h[0] / 15.9 - k), (hi - v0) / (v1 - v0)))
            x = max(x, h[1])


def casement(w, h, lo=3):
    """Cream-trimmed pair of casements with small panes."""
    w.reveal("PAINT", h, .10, CREAM); trim(w, h, CREAM, .11); a, b, v0, v1 = h; m = (a + b) / 2; frame(w, h, -.09, (m, (a + m) / 2, (b + m) / 2), (v1 - .55,), CREAM, .055)


def build_cubo():
    on("Cubo"); w, L, base = CN, CN.L, FC - .30
    hs = [(a, b, FC + .42, FC + 2.36) for a, b in C_WINS] + [(*C_SASH[0], FC + .78, FC + 2.24), (*C_DOOR, base, FC + 2.16), (*C_SASH[1], FC + .72, FC + 2.28)]
    red_wall(w, 0, L, base, C_SOF, hs)
    for h in hs[:3]: w.reveal("PAINT", h, .10, BLACK); frame(w, h, -.09, (), (), BLACK, .08)
    for h in (hs[3], hs[5]): casement(w, h)
    h = hs[4]; w.reveal("PAINT", h, .14, TEAL, sill=False); trim(w, (h[0], h[1], FC, h[3]), TEAL, .07, sill=False); leaf(w, h[0] + .03, -.14, .90, FC, TEAL); apron(w, h[0] - .1, h[1] + .1, .7, FC, d1=-.14)
    for a, b in ((0, C_DOOR[0]), (C_DOOR[1], L)): solid(w, a, b, Y_SKIRT, C_SOF, -.22, .02)
    solid(w, *C_DOOR, FC + 2.2, C_SOF, -.22, .02); w.q("PAINT", 0, C_DOOR[0], base, FC + .10, .018, NAVYB); w.q("PAINT", C_DOOR[1], L, base, FC + .10, .018, NAVYB)
    # the mural wall: double doors, then twelve metres of sunset
    w = CW_; d = (.52, 2.86, FC + .06, FC + 2.24); red_wall(w, 0, d[0], base, C_SOF); red_wall(w, d[0], C_MUR[0], base, C_SOF, [(d[0], d[1], base, d[3])]); trim(w, d, CREAM, .11, sill=False); w.q("CONCRETE", d[0] - .2, d[1] + .2, base, d[2], .02)
    w.b("CONCRETE", d[0] - .25, d[1] + .25, base, FC + .05, 0, .42); m = (d[0] + d[1]) / 2; solid(w, d[0] - .25, d[1] + .25, base, FC + .05, 0, .42, "FLOOR")
    for a, b in ((d[0], m - .01), (m + .01, d[1])):
        w.q("PAINT", a, b, d[2], d[3], -.03, TEAL); c = (a + b) / 2
        for u in (c - .36, c + .02):
            for v in (FC + 1.33, FC + 1.69): w.q("PAINT", u, u + .34, v, v + .33, -.02, srgb(222, 220, 206))
            for v in (FC + .22, FC + .74): w.q("PAINT", u, u + .34, v, v + .46, -.022, mul(TEAL, .80))
    tube("METAL", w.p(m + .09, FC + 1.0, .0), w.p(m + .09, FC + 1.22, .05), .018, .018, 4, GALV)
    half = (C_MUR[0] + C_MUR[1]) / 2; v0 = FC + .16
    for r, a, b in (("MURALN", C_MUR[0], half), ("MURALS", half, C_MUR[1])): S(r, w.r(a, b, v0, C_SOF))
    w.q("PAINT", C_MUR[0], w.L, base, v0, .008, NAVYB); red_wall(w, C_MUR[1], w.L, v0, C_SOF); solid(w, 0, w.L, Y_SKIRT, C_SOF, -.25, .02)
    for u in C_LAMPS: lamp(w, u, C_SOF - .02, .40)
    for u in (1.2, 2.3, 4.6, 8.1, 9.5, 10.7, 12.2): lamp(CN, u, C_SOF - .02, .40)
    # the glazed north-east corner, then plain walls round the court
    x0, x1, z0, z1 = CU; e = Wall((x1, CU_IZ), (x1, z0)); h = (2.55, 5.90, FC + .42, FC + 2.36); red_wall(e, 0, e.L, base, C_SOF, [h]); e.reveal("PAINT", h, .10, BLACK); frame(e, h, -.09, (4.2,), (), BLACK, .08); solid(e, 0, e.L, Y_SKIRT, C_SOF, -.22, .02)
    s = Wall((CU_IX, CU_IZ), (x1, CU_IZ)); dd = (4.55, 5.50, base, FC + 2.16); h2 = (.9, 4.1, FC + .42, FC + 2.3); red_wall(s, 0, s.L, base, C_SOF, [dd, h2]); s.reveal("PAINT", dd, .14, BLACK, sill=False); frame(s, dd, -.13, (), (FC + .9,), BLACK, .09); s.reveal("PAINT", h2, .1, BLACK); frame(s, h2, -.09, (2.5,), (), BLACK, .08)
    solid(s, 0, s.L, Y_SKIRT, C_SOF, -.22, .02)
    q = Wall((CU_IX, z1), (CU_IX, CU_IZ)); red_wall(q, 0, q.L, base, C_SOF); solid(q, 0, q.L, Y_SKIRT, C_SOF, -.25, .02); h = (6.2, 7.15, FC, FC + 2.1); trim(q, h, OFFWHITE, sill=False); q.q("PAINT", *h, .02, TEAL); S("WIN2", q.r(6.35, 7.0, FC + 1.1, FC + 1.95, .03)); win(q, (3.6, 4.6, FC + 1.0, FC + 2.0), 1, CREAM)
    b = Wall((x0, z1), (CU_IX, z1)); red_wall(b, 0, b.L, base, C_SOF); solid(b, 0, b.L, Y_SKIRT, C_SOF, -.25, .02); h = (3.9, 4.9, FC, FC + 2.05); trim(b, h, CREAM, sill=False); b.q("PAINT", *h, .02, GREYST)
    cubo_roof(); skirt([(x0, z1), (CU_IX, z1), (CU_IX, CU_IZ), (x1, CU_IZ), (x1, z0), (x0, z0)], base + .02)
    cubo_room(); cubo_patio()


def cubo_roof():
    """Corrugated iron: two wings meeting at a hip over the street corner and a valley over the court, then the low flat kitchen roof."""
    x0, x1, z0, _ = CU; o = .55; W_, E_, N_, SI, EI, ZG = x0 - o, x1 + o, z0 - o, CU_IZ + o, CU_IX + o, -135.55; mx, mz = (W_ + EI) / 2, (N_ + SI) / 2; r, e = C_RIDGE, C_EAVE
    A, B, D, C = (W_, e, N_), (E_, e, N_), (mx, r, mz), (E_ - 2.5, r, mz); rst = mul(RUST, .92); mid = lambda a, b, k=.5: tuple(p + (q - p) * k for p, q in zip(a, b))
    a1, d1 = mid(A, B, .26), mid(D, C, .16)             # rustier sheets over the corner, newer ones along the boulevard
    T("CORR", [A, a1, d1, D], [rst, TIN, TIN, rst], (0, 1, -1)); T("CORR", [a1, B, C, d1], TIN, (0, 1, -1)); T("CORR", [B, (E_, e, SI), C], TIN, (1, 1, 0)); T("CORR", [(E_, e, SI), (EI, e, SI), D, C], [OFFWHITE, mul(RUST, 1.1), rst, OFFWHITE], (0, 1, 1))
    k = .40; w0, w1 = (W_, e, ZG), (mx, r, ZG); m0, m1 = mid(A, w0, k), mid(D, w1, k); T("CORR", [A, m0, m1, D], [rst, mul(TIN, .95), mul(RUST, 1.1), rst], (-1, 1, 0)); T("CORR", [m0, w0, w1, m1], [mul(TIN, .95), TIN, TIN, mul(RUST, 1.1)], (-1, 1, 0)); T("CORR", [(EI, e, SI), (EI, e, ZG), w1, D], [mul(RUST, 1.1), TIN, TIN, rst], (1, 1, 0))
    T("LAP", [(x0, e - .1, ZG), (CU_IX, e - .1, ZG), (mx, r - .06, ZG)], mul(TIN, .8), (0, 0, 1))
    for p, q in (((W_, ZG), (mx, ZG)), ((mx, ZG), (EI, ZG))): ya, yb = (e, r) if p[0] == W_ else (r, e); T("PAINT", [(p[0], ya - .16, ZG + .02), (q[0], yb - .16, ZG + .02), (q[0], yb + .01, ZG + .02), (p[0], ya + .01, ZG + .02)], srgb(96, 124, 146), (0, 0, 1))
    for p, q in (((W_, ZG), (W_, N_)), ((W_, N_), (E_, N_)), ((E_, N_), (E_, SI)), ((E_, SI), (EI, SI)), ((EI, SI), (EI, ZG))):
        t = [(p[0], e - .17, p[1]), (q[0], e - .17, q[1]), (q[0], e + .005, q[1]), (p[0], e + .005, p[1])]; n = V(p[0] + q[0], 0, p[1] + q[1]) / 2 - V(mx if p[0] == q[0] else 0, 0, mz if p[1] == q[1] else 0); n = V(n[0], 0, 0) if p[0] == q[0] else V(0, 0, n[2]); T("PAINT", t, CREAM, n)
    for q in (rect(W_, E_, N_, SI), rect(W_, EI, SI, ZG)): T("PAINT", [(a, e - .16, b) for a, b in q], mul(CREAM, .72), -UP)
    for p, q in (((W_ + .03, N_ + .03), (E_ - .03, N_ + .03)), ((W_ + .03, N_ + .03), (W_ + .03, N_ + 2.6))): festoon((p[0], e - .15, p[1]), (q[0], e - .15, q[1]), 2 if abs(p[0] - q[0]) > 5 else 1)
    for p, q in ((D, C), (D, w1)): a, b = V(*p), V(*q); s = (V(0, 0, .16) if abs(p[0] - q[0]) > 1 else V(.16, 0, 0)); [T("METAL", [a + sg * s - UP * .03, b + sg * s - UP * .03, b + UP * .03, a + UP * .03], mul(RUST, 1.15), sg * s + UP * .1) for sg in (-1, 1)]
    # the little vented gablet on the boulevard side
    gx, gz = -880.0, -147.1; y = e + (gz - N_) / (mz - N_) * (r - e); T("LAP", [(gx + .75, y, gz), (gx - .75, y, gz), (gx, y + .52, gz)], srgb(200, 214, 226), (0, 0, -1)); S("EXIT", [(gx + .13, y + .12, gz - .01), (gx - .13, y + .12, gz - .01), (gx - .13, y + .33, gz - .01), (gx + .13, y + .33, gz - .01)], srgb(60, 60, 60)); zb = gz + .52 / (r - e) * (mz - N_)
    for s in (-1, 1): T("CORR", [(gx + s * .85, y - .04, gz - .08), (gx, y + .56, gz - .08), (gx, y + .52, zb)], TIN, (s, 1, 0))
    # flat kitchen roof with the big condenser, ducts and fans
    yk = C_SOF + .34; zk = CU[3]; flat("MEMB", x0 - .25, CU_IX + .1, ZG - .1, zk + .30, yk, mul(WHITE, .72)); [Wall(a, b).q("PAINT", 0, math.dist(a, b), C_SOF - .02, yk + .05, 0, CREAM) for a, b in (((x0 - .25, ZG), (x0 - .25, zk + .30)), ((x0 - .25, zk + .30), (CU_IX + .1, zk + .30)), ((CU_IX + .1, zk + .30), (CU_IX + .1, ZG)))]; T("PAINT", [(a, C_SOF, b) for a, b in rect(x0 - .25, CU_IX + .1, ZG, zk + .30)], mul(CREAM, .7), -UP)
    vent(-880.3, -134.1, yk, 2.1, 1.5, .95, srgb(150, 156, 160), True); box("METAL", (-878.4, yk + .35, -134.0), (.9, .5, .7), GALV)
    ys = lambda x: e + (1 - abs(x - mx) / (mx - W_)) * (r - e)
    for x, z, h in ((-881.35, -144.3, 1.15), (-881.35, -139.9, .85)):
        y = ys(x) - .25; box("METAL", (x, y + h / 2, z), (.82, h, .82), GALV); box("METAL", (x, y + h + .22, z + .15), (.50, .46, .80), mul(GALV, .95)); box("METAL", (x, y + h + .62, z + .95), (.46, .40, 1.25), mul(GALV, .95), skip="", R=rot_y(0) @ np.array([[1, 0, 0], [0, .94, -.34], [0, .34, .94]])); mushroom(x, z + 1.75, y + h + .55, .34)
        pts = [V(x + a, ys(x + a), z + b) for a, b in ((-.9, -1.1), (.9, -1.1), (.9, 1.9), (-.9, 1.9))]; top = max(p[1] for p in pts) + 1.15          # guard rail of pipe
        for p in pts: tube("METAL", p, (p[0], top, p[2]), .022, .022, 3, GALV)
        for p, q in zip(pts, pts[1:]): tube("METAL", (p[0], top, p[2]), (q[0], top, q[2]), .022, .022, 3, GALV)
    pipe(-878.2, -139.6, ys(-878.2), 1.35, .11); pipe(-882.0, -137.4, ys(-882.0), .55); pipe(-881.9, -136.6, yk, 1.0, .1)


def cubo_room():
    """Dining room under red trusses: yellow walls written over by guests, ordering counter of old boards, flag, black chairs."""
    on("Interior"); w = CN; zb = 6.02; room(w, .22, 12.74, .12, zb, FC, C_SOF + .10, "CUBOIN", wc=srgb(236, 190, 72), cc=srgb(112, 34, 24), fc=srgb(150, 130, 112), sides="r", pv=(0, .97), side="CUBOW")
    y = C_SOF - .12
    for u in (1.9, 3.9, 5.9, 7.9): box("WOOD", w.p(u, y, -zb / 2), (.09, .16, zb - .3), srgb(140, 46, 30), skip="ns")
    X = lambda u: w.xz(u)[0]; Z = CU[2]
    for u, d, yaw in ((1.75, 1.35, 0), (4.35, 1.35, 0), (1.75, 4.35, 0), (6.6, 3.1, 0)):
        x, z = X(u), Z + d; table(x, z, FC, 1.15, .72, srgb(176, 112, 62)); chair(x - .32, z - .58, FC, 0); chair(x + .32, z + .58, FC, math.pi)
        pendant(x, FC + 1.95, z, C_SOF, srgb(90, 84, 78), .13)
    w.b("PLANK", 7.6, 11.4, FC, FC + 1.06, -5.9, -5.0, srgb(226, 172, 112)); solid(w, 7.6, 11.4, FC, FC + 1.06, -5.9, -5.0, "PROP")
    for u in (.75, 1.45, 2.6, 3.2): x = X(u); stool(x, Z + .55, FC, .68, srgb(36, 96, 160), OAK)


def cubo_patio():
    """Court behind the restaurant: dark translucent roof on posts, tables, two teal umbrellas and a planted fence."""
    on("Site"); x0, x1, z0, z1 = CU_IX, -868.75, CU_IZ, -131.30; y = FC - .04; flat("FLAG", x0, x1, z0, z1, y); floor_mark(x0, x1, z0, z1, y); skirt(rect(x0 + .01, x1, z0 + .01, z1), y - .01, 0)
    a, b = z0 + .02, -135.80; ya, yb = C_SOF - .22, C_SOF - .48; q = [(x0, yb, b), (-869.6, yb, b), (-869.6, ya, a), (x0, ya, a)]; T("POLY", q, srgb(70, 84, 92), UP); T("POLY", [V(*p) - UP * .02 for p in q], srgb(96, 108, 112), -UP)
    for x in (-869.75, -873.3, -876.85): box("WOOD", (x, (y + yb) / 2, b - .1), (.11, yb - y, .11), DARKW); t = math.atan2(ya - yb, b - a); box("WOOD", (x, (ya + yb) / 2 - .11, (a + b) / 2), (.08, .14, b - a), DARKW, skip="ns", R=np.array([[1, 0, 0], [0, math.cos(t), -math.sin(t)], [0, math.sin(t), math.cos(t)]])); mark("POLE", (x, y, b - .1), None, (.14, yb - y, .14))
    festoon((x0 + .1, yb - .02, b), (-869.7, yb - .02, b), 2, .05)
    for x, z in ((-875.1, -139.9), (-871.6, -139.9), (-873.2, -137.3)): table(x, z, y, 1.3, .75, srgb(150, 96, 58)); chair(x, z - .62, y, 0); chair(x, z + .62, y, math.pi)
    for x in (-874.6, -872.2): umbrella(x, -133.9, y); table(x, -133.9, y, .8, .8, CREAM)
    f = Wall((x1, z1), (x1, z0 - .1)); strip_fence(f, y, 1.15, srgb(120, 74, 48)); g = Wall((x0 + 1.5, z1), (x1, z1)); strip_fence(g, y, 1.15, srgb(120, 74, 48))
    for k in range(6): leaves(x1 - .30, y, z0 + 1.0 + 1.75 * k, .85, 1.75, ("LEAF0", "BAMBOO")[k % 2], 2, k)
    for k in range(3): leaves(-874.2 + 2.0 * k, y, z1 - .3, .8, 1.5, "LEAF0", 2, k + .5)


def cubo_site():
    """Sign pole, palms in teal boxes, yellow pots, picnic tables and bike loops, where the 2022 and 2025 pictures have them."""
    on("Signage"); x, z = -884.02, -147.95; y = walk(x, z); box("STEEL", (x, y + 2.35, z), (.20, 4.70, .20), BLACK); mark("POLE", (x, y, z), None, (.28, 4.7, .28)); a, b, v0, v1 = z - 1.34, z + 1.34, y + 4.55, y + 6.28
    box("PAINT", (x, (v0 + v1) / 2, z), (.34, v1 - v0, b - a), NAVYB, skip=""); [S("CUBO", r) for r in ([(x - .175, v0 + .05, a + .05), (x - .175, v0 + .05, b - .05), (x - .175, v1 - .05, b - .05), (x - .175, v1 - .05, a + .05)], [(x + .175, v0 + .05, b - .05), (x + .175, v0 + .05, a + .05), (x + .175, v1 - .05, a + .05), (x + .175, v1 - .05, b - .05)])]
    w = CN; S("CHANG", w.r(5.22, 6.98, FC + .72, FC + 2.52, .035)); S("CMENU", w.r(10.52, 11.82, FC + .82, FC + 2.02, .06)); w.b("PAINT", 10.49, 11.85, FC + .79, FC + 2.05, 0, .055, BLACK); S("N3106", w.r(9.26, 9.74, FC + 2.24, FC + 2.44, .02))
    on("Site"); xs = -884.78
    for x, z, s in ((xs - .14, -148.02, 1.2), (xs + .02, -140.55, 1.12)): planter(x, z, walk(x, z), s); palm(x, z, walk(x, z) + .95, 1.95 if z < -145 else 1.55, 13, 1.25, int(-z)); leaves(x, walk(x, z) + .96, z, .5, .28, "FLOWER", 2)
    x, z = -870.95, -149.25; planter(x, z, walk(x, z), .95, .85); palm(x, z, walk(x, z) + .82, 1.5, 11, 1.1, 5)
    for u in (8.06, 10.55): x, z = CN.xz(u, .48); pot(x, z, walk(x, z))
    x, z = CW_.xz(1.70, .85); pot(x, z, walk(x, z), top=.35, kind="FLOWER")
    for z in (-144.95, -142.75, -136.35, -134.05): picnic(xs + .35, z, walk(xs, z), math.pi / 2)
    for x in (-874.4, -872.55): umbrella(x, -149.35, walk(x, -149.35), r=1.05); picnic(x, -149.28, walk(x, -149.28), L=1.45)
    for z in (-139.35, -138.75, -138.15, -137.55):      # black bike loops in a row
        x = xs + .62; y = walk(x, z); P_ = [(x - .26, y - .05, z), (x - .26, y + .66, z), (x - .15, y + .84, z), (x + .15, y + .84, z), (x + .26, y + .66, z), (x + .26, y - .05, z)]; [tube("PAINT", p, q, .028, .028, 4, BLACK) for p, q in zip(P_, P_[1:])]
    mark("PROP", (xs + .62, walk(xs, -138.4) + .42, -138.45), None, (.60, .86, 2.0)); S("BIKE", [(xs + .34, y, -139.62), (xs + .34, y, -137.9), (xs + .34, y + 1.05, -137.9), (xs + .34, y + 1.05, -139.62)])
    x, z = -884.5, -132.3; planter(x, z, walk(x, z), .9, .7); leaves(x, walk(x, z) + .68, z, .8, 1.9, "BAMBOO", 3); aframe(-886.9, -149.9, "AFCUBO", .5)


# ------------------------------------------------------------------------------------------------ 3130 and 1505: Mud Bay and the pink corner block
MN, PN, PE = face("n", *MB), face("n", *PB), face("e", *PB)
M_FINS = (.45, 5.55, 19.85)                             # deco fins: at the joint with the corner block, at x -838.5 and on the west corner
M_WINS = ((6.5, 9.0), (9.25, 11.75), (14.35, 16.75), (16.95, 19.0)); M_DOOR = (12.05, 14.05); M_SHOP2 = (1.3, 4.8)
P_WINS = ((.9, 3.3), (5.4, 7.0), (7.25, 9.1)); P_DOOR = (3.75, 4.75)


def fin(w, u, top, base, k=1.0):
    """White-edged blue pylon with two round lights, as seen past Cubo's window."""
    w.b("STUCCO", u - .52 * k, u + .52 * k, base, top, 0, .30, OFFWHITE); w.q("STUCCO", u - .30 * k, u + .30 * k, base + .4, top - .22, .312, NAVYB); w.q("PAINT", u - .035, u + .035, base + 1.4, top - 1.1, .322, OFFWHITE)
    for s in (-.13, .13): E("white", [w.p(u + s + .09 * math.cos(t), top - .62 + .09 * math.sin(t), .325) for t in np.arange(8) * math.pi / 4])


def door_pair(w, a, b, head, F, col, d=-.16):
    """Two glazed leaves standing open, transom above."""
    frame(w, (a, b, F, head), d, (), (F + 2.2,), col, door=(a + .06, b - .06, F + 2.2)); leaf(w, a + .09, d, (b - a) / 2 - .1, F, col); leaf(w, b - .09, d, (b - a) / 2 - .1, F, col)


def shopwall(w, F, top, holes, doors, band, col):
    """Front wall with openings, sills, colliders; doors are left clear up to 2.2 m."""
    base = F - .35; w.skin(band, 0, w.L, base, top, holes, 0, col); edges = [0, *(v for d in doors for v in d), w.L]
    for a, b in zip(edges[::2], edges[1::2]): solid(w, a, b, Y_SKIRT, top, -.28, .02)
    for a, b in doors: solid(w, a, b, F + 2.35, top, -.28, .02); apron(w, a - .1, b + .1, .75, F, d1=-.2)


def build_mudbay():
    on("MudBay"); w, F, base = MN, FM, FM - .35; hw = [(a, b, F + .50, F + 3.05) for a, b in M_WINS]; hd = (*M_DOOR, base, F + 3.05); hs = (M_SHOP2[0], M_SHOP2[1], base, F + 3.05)
    shopwall(w, F, M_TOP, [*hw, hd, hs], [M_DOOR], "STUCCO", BLUEG)
    for h in hw: w.reveal("STUCCO", h, .18, OFFWHITE); frame(w, h, -.16, ((h[0] + h[1]) / 2,), (F + 2.3,), STEEL); w.b("CONCRETE", h[0] - .05, h[1] + .05, F + .38, F + .50, 0, .08)
    w.reveal("STUCCO", hd, .18, OFFWHITE, sill=False); door_pair(w, *M_DOOR, F + 3.05, F, STEEL); w.reveal("STUCCO", hs, .18, OFFWHITE, sill=False); w.q("PAINT", hs[0], hs[1], base, F + .5, -.15, NAVYB); frame(w, (hs[0], hs[1], F + .5, F + 3.05), -.16, (2.3, 3.6), (F + 2.3,), STEEL)
    for u in M_FINS: fin(w, u, M_TOP + .45, base)
    w.b("PAINT", 6.1, 19.3, F + 3.25, F + 3.45, 0, 1.15, NAVYB, bottom=True); w.q("STUCCO", 6.1, 19.3, F + 3.45, F + 3.62, .01, OFFWHITE)
    for u in (7.7, 10.5, 13.05, 15.6, 18.0): E("warm", [w.p(u + .08 * math.cos(t), F + 3.245, .6 + .08 * math.sin(t)) for t in np.arange(6) * math.pi / 3], -UP)
    v = face("w", *MB); v.q("STUCCO", 0, v.L, base, M_TOP, 0, BLUEG); solid(v, 0, v.L, Y_SKIRT, M_TOP, -.28, .02); v.q("PAINT", 0, v.L, base, F + .25, .018, NAVYB)
    for u in (8.6, 22.4): fin(v, u, M_TOP - .15, base, .9)
    for u in (4.2, 13.0, 17.6): win(v, (u, u + .75, F + 2.9, F + 4.2), 2, OFFWHITE, bars=False)
    for u in (2.0, 11.0, 20.0, 27.0): box("PAINT", v.p(u, F + 3.3, .10), (.16, .30, .16), BLACK); E("warm", [v.p(u + a, F + 3.14, .10 + b) for a, b in ((-.06, -.06), (-.06, .06), (.06, .06), (.06, -.06))], -UP)
    S("ADA", v.r(1.2, 1.55, F + 1.5, F + 1.85, .02)); s = face("s", *MB); s.q("CMU", 0, s.L, base, M_TOP, 0, GREYST); solid(s, 0, s.L, Y_SKIRT, M_TOP, -.28, .02); s.q("PAINT", 15.0, 16.1, F, F + 2.1, .012, STEEL)
    for q, e in ((w, (1, 0)), (v, (1, 1)), (s, (0, 1))): coping(q, M_TOP, e0=e[1] if q is w else 1, e1=1 if q is not s else 0, back=M_ROOF)
    x0, x1, z0, z1 = MB; flat("MEMB", x0 + .28, x1, z0 + .28, z1 - .28, M_ROOF, mul(WHITE, 1.05)); floor_mark(x0, x1, z0, z1, M_ROOF)
    at = lambda px, py: (-890 + px / 20, -154 + py / 20)                                           # straight off the summer 2024 ortho, 20 pixels to the metre
    for p in ((790, 213), (790, 305), (985, 210), (985, 305), (1093, 305), (810, 452), (988, 445), (1093, 415), (1093, 540)): skylight(*at(*p), M_ROOF, .85, 1.7)
    for p in ((1063, 245), (1063, 365), (1063, 480), (1063, 597)): vent(*at(*p), M_ROOF, 1.5, 1.4, .95, srgb(186, 190, 192), True)
    pipe(*at(848, 648), M_ROOF, .7, .12); pipe(*at(806, 577), M_ROOF); skirt(rect(*MB), base + .02)
    # the corner block: painted concrete block, maroon trim, roll-up door on 32nd
    w, F, base = PN, FP, FP - .35; hw = [(a, b, F + .6, F + 2.95) for a, b in P_WINS]; hd = (*P_DOOR, base, F + 2.95); shopwall(w, F, P_TOP, [*hw, hd], [P_DOOR], "CMU", PINK)
    for h in hw: w.reveal("PAINT", h, .16, MAROON); trim(w, h, MAROON, .10); frame(w, h, -.14, ((h[0] + h[1]) / 2,), (F + 2.3,), MAROON)
    w.reveal("PAINT", hd, .16, MAROON, sill=False); trim(w, hd, MAROON, .10, sill=False); frame(w, (*P_DOOR, F, F + 2.95), -.14, (), (F + 2.2,), MAROON, door=(P_DOOR[0] + .06, P_DOOR[1] - .06, F + 2.2)); leaf(w, P_DOOR[0] + .09, -.14, .84, F, MAROON)
    w.b("PAINT", .5, 9.5, F + 3.25, F + 3.42, 0, .9, MAROON, bottom=True)
    e, Le = PE, PE.L; roll = (1.0, 4.9, F - .30, F + 3.1); ws = [(8.2 + 4.6 * k, 10.6 + 4.6 * k, F + 1.1, F + 2.7) for k in range(4)] + [(26.9, 29.6, F + .6, F + 2.95)]; e.skin("CMU", 0, Le, base, P_BACK, [roll, *ws], 0, PINK); solid(e, 0, Le, Y_SKIRT, P_BACK, -.28, .02)
    e.reveal("CMU", roll, .22, PINK); e.q("ROLLUP", *roll, -.20, srgb(206, 176, 150)); e.b("PAINT", .78, 1.0, base, F + 3.3, 0, .06, MAROON); e.b("PAINT", 4.9, 5.12, base, F + 3.3, 0, .06, MAROON); e.b("PAINT", .78, 5.12, F + 3.1, F + 3.32, 0, .07, MAROON)
    for k, h in enumerate(ws): e.reveal("PAINT", h, .14, MAROON); frame(e, h, -.12, ((h[0] * 2 + h[1]) / 3, (h[0] + h[1] * 2) / 3), (), MAROON, g="HB_GlassTint"); S(f"WIN{k % 3}", e.r(h[0] - .1, h[1] + .1, h[2], h[3], -.5), srgb(210, 200, 190))
    s = face("s", *PB); s.q("CMU", 0, s.L, base, P_BACK, 0, PINK); solid(s, 0, s.L, Y_SKIRT, P_BACK, -.28, .02); s.q("PAINT", 5.3, 6.25, F, F + 2.1, .012, srgb(90, 104, 128))
    coping(w, P_TOP, col=MAROON, back=P_ROOF, bc=PINK); coping(e, P_BACK, col=MAROON, back=P_ROOF, bc=PINK); coping(s, P_BACK, col=MAROON, back=P_ROOF, bc=PINK); x0, x1, z0, z1 = PB
    T("CMU", [(x1, P_BACK, z0), (x1, P_BACK, z0 + .3), (x1, P_TOP, z0 + .3), (x1, P_TOP, z0)], PINK, (1, 0, 0)); T("CMU", [(x0, M_TOP, z0), (x0, M_TOP, z0 + .3), (x0, P_TOP, z0 + .3), (x0, P_TOP, z0)], PINK, (-1, 0, 0)); v = face("w", *PB); v.q("CMU", 0, v.L, P_ROOF, M_TOP, .01, PINK, back=True)
    flat("MEMB", x0, x1 - .28, z0 + .28, z1 - .28, P_ROOF, srgb(170, 168, 158)); floor_mark(x0, x1, z0, z1, P_ROOF); flat("PAINT", x0 - .05, x0 + .16, z0 + .3, z1, M_TOP + .01, OFFWHITE)
    for py in (380, 440, 505, 562): [skylight(*at(px, py), P_ROOF, .95, 1.5) for px in (1203, 1296)]
    vent(*at(1242, 292), P_ROOF, 1.2, 1.1, .7); skirt(rect(*PB), base + .02)
    # rooms
    on("Interior"); room(MN, 5.9, 19.6, .18, 7.5, FM, FM + 3.15, "PETS", wc=srgb(226, 214, 190)); room(MN, 1.1, 5.0, .18, 5.0, FM, FM + 3.1, "VINTAGE"); room(PN, .7, 9.3, .16, 6.0, FP, FP + 3.05, "SHELVES", wc=srgb(222, 206, 190))
    for u in (8.0, 10.3, 15.4, 17.7): x, z = MN.xz(u, -3.9); box("PAINT", (x, FM + .65, z), (1.0, 1.3, 2.6), srgb(206, 196, 178)); S("PETS", Wall((x + .5, z - 1.31), (x - .5, z - 1.31)).r(0, 1, FM, FM + 1.3), sub=(.1 * (u % 7), .1, .1 * (u % 7) + .2, .6)); mark("PROP", (x, FM + .65, z), None, (1.0, 1.3, 2.6))
    on("Signage"); S("MUDBAY", MN.r(10.6, 15.5, FM + 3.95, FM + 5.05, .12)); MN.b("PAINT", 10.55, 15.55, FM + 3.90, FM + 5.10, 0, .11, NAVYB); S("MUDWIN", MN.r(9.4, 11.6, FM + .8, FM + 1.9, -.12)); S("MUDWIN", MN.r(14.5, 16.6, FM + .8, FM + 1.85, -.12)); S("POSTER", PN.r(5.6, 6.4, FP + 1.2, FP + 2.0, -.12))


# ------------------------------------------------------------------------------------------------ 3202 - 3210: the Hawthorne Building, and Bazi round the corner
RH = RINGS["1S1E01CA-3400-B1"]; HN, HWW = Wall(RH[4], RH[5]), Wall(RH[5], RH[6])                   # boulevard front (u from the east), 32nd Avenue wall (u from the north)
H_PITCH = HN.L / 5; H_BAY = [(H_PITCH * k + .36, H_PITCH * (k + 1) - .36) for k in range(5)]       # 3210, 3208 Cutlery, 3206, 3204, 3202
H_LW, H_REC, H_RD = 1.78, 2.35, 1.0                     # left window, recess, recess depth, measured off the Hawthorne Cutlery picture


def _bay_floor(w, a, b, depth):
    return round(max([walk(*w.xz((a + b) / 2, .3)) + .015] + [dem(*w.xz(u, -d)) + .03 for u in np.linspace(a, b, 5) for d in np.linspace(0, depth, 5)]), 3)


H_FL = [_bay_floor(HN, a, b, 5.6) for a, b in H_BAY]
B_FRONT, B_ROLL, B_MAN, B_METER, B_SIDE = (25.10, 29.15), (21.62, 24.20), (20.25, 21.15), (15.7, 20.1), (7.6, 12.6)                      # along the 32nd Avenue wall


def bay(w, a, b, F, lw, rec, rd, head=3.0, bulk=.45, col=BLACK, glassmull=1, door=1.0, leafcol=BLACK):
    """Recessed shop entrance between two display windows with splayed returns. The wall opening is (a, b, F - .35, F + head)."""
    base, top, L_, R_ = F - .35, F + head, a + lw, a + lw + rec; s = .34 * rd; w.reveal("PAINT", (a, b, base, top), .10, mul(col, 1.2), sill=False)
    for u0, u1 in ((a, L_), (R_, b)):
        w.q("PAINT", u0, u1, base, F + bulk, -.05, col); w.q("PAINT", u0, u1, F, F + bulk, -.10, col, back=True); frame(w, (u0, u1, F + bulk, top), -.05, [u0 + (u1 - u0) * k / (glassmull + 1) for k in range(1, glassmull + 1)], (), col); solid(w, u0, u1, Y_SKIRT, top, -.16, .0)
    for p0, p1 in ((w.xz(L_, -.05), w.xz(L_ + s, -.05 - rd)), (w.xz(R_ - s, -.05 - rd), w.xz(R_, -.05))): q = Wall(p0, p1); q.q("PAINT", 0, q.L, base, F + bulk, 0, col); frame(q, (0, q.L, F + bulk, top), 0, (), (), col); solid(q, 0, q.L, F - .2, top, -.08, .0)
    da = L_ + s + .10; db = da + door; d = -.05 - rd; frame(w, (L_ + s, R_ - s, F, top), d, [u for u in (da, db)], (F + 2.3,), col, door=(da, db, F + 2.3)); leaf(w, db - .03, d, door - .08, F, leafcol); solid(w, L_ + s, da, F - .2, top, d - .08, d); solid(w, db, R_ - s, F - .2, top, d - .08, d); solid(w, da, db, F + 2.35, top, d - .08, d)
    T("PAINT", [w.p(L_, top, -.10), w.p(R_, top, -.10), w.p(R_ - s, top, d), w.p(L_ + s, top, d)], mul(OFFWHITE, .8), -UP); T("FLAG", [w.p(L_, F + .006, -.02), w.p(R_, F + .006, -.02), w.p(R_ - s, F + .006, d), w.p(L_ + s, F + .006, d)], srgb(176, 166, 156), UP); solid(w, L_, R_, F - .3, F, d, 0, "FLOOR"); apron(w, L_, R_, .8, F); return da, db


def build_hawthorne():
    on("HawthorneBuilding"); w, top = HN, H_TOP; lowest = min(H_FL) - .35; holes = [(a, b, lowest, F + 3.0) for (a, b), F in zip(H_BAY, H_FL)]; w.skin("STUCCO", 0, w.L, lowest, top, holes, 0, ORANGE)
    for (a, b), F in zip(H_BAY, H_FL): bay(w, a, b, F, H_LW, H_REC, H_RD)
    for k in range(6): a, b = (0 if k == 0 else H_BAY[k - 1][1]), (w.L if k == 5 else H_BAY[k][0]); solid(w, a, b, Y_SKIRT, top, -.28, .02)
    solid(w, 0, w.L, max(H_FL) + 3.0, top, -.28, .02); q = min(H_FL)
    for k in range(5):
        a, b = H_BAY[k]; F = H_FL[k]; u = b + .36                                                # awning, pier lamp, tile diamond, attic vent
        canvas(w, a - .06, b + .06, F + 4.15, F + 3.02, 1.20, "AWNH", "VALCUT" if k == 1 else "VALGRN")
        if k < 4: tube("PAINT", w.p(u, F + 2.55, .12), w.p(u, F + 3.0, .12), .085, .085, 7, srgb(104, 112, 124), True, cap0=True); tube("PAINT", w.p(u, F + 3.0, .03), w.p(u, top - .5, .03), .012, .012, 3, mul(ORANGE, .8)); E("warm", [w.p(u + .07 * math.cos(t), F + 2.545, .12 + .07 * math.sin(t)) for t in np.arange(6) * math.pi / 3], -UP); T("PAINT", [w.p(u + x, F + 2.15 + y, .012) for x, y in ((0, -.13), (.13, 0), (0, .13), (-.13, 0))], AWNGR, w.n)
        w.q("PAINT", b - .42, b - .12, F + 4.62, F + 4.92, .01, CAPBL)
    coping(w, top, h=.26, back=H_ROOF)
    w, F, base = HWW, FB, FB - .35; h1, hr, hb = (*B_SIDE, F + .5, F + 2.95), (*B_ROLL, base, F + 3.25), (*B_FRONT, base, F + 2.95); w.skin("STUCCO", 0, w.L, base, top, [h1, hr, hb], 0, STUCW)
    w.reveal("PAINT", h1, .12, BLACK); frame(w, h1, -.10, (B_SIDE[0] + 1.67, B_SIDE[0] + 3.34), (), BLACK); canvas(w, B_SIDE[0] - .1, B_SIDE[1] + .1, F + 4.0, F + 2.95, 1.1, "AWNH", "VALGRN", rep=.8)
    bay(w, *B_FRONT, F, 1.15, 1.75, .70, 2.95, .55, glassmull=0); canvas(w, B_FRONT[0] - .12, B_FRONT[1] + .12, F + 4.05, F + 2.98, 1.25, "AWNB", "VALGRN", rep=.62)
    w.reveal("STUCCO", hr, .30, STUCW); w.q("ROLLUP", B_ROLL[0], B_ROLL[1], F - .1, F + 3.25, -.28, OFFWHITE); S("BAZID", w.r(B_ROLL[0] + .06, B_ROLL[1] - .06, F + .95, F + 2.07, -.265)); w.b("PAINT", B_ROLL[0], B_ROLL[1], F + 3.05, F + 3.25, -.28, -.06, srgb(200, 202, 206))
    for u in (B_ROLL[0] - .14, B_ROLL[1] + .14): x, z = w.xz(u, .20); tube("PAINT", (x, F - .2, z), (x, F + .28, z), .15, .15, 7, OFFWHITE); tube("PAINT", (x, F + .28, z), (x, F + .58, z), .15, .0, 7, OFFWHITE); mark("PROP", (x, F + .2, z), None, (.3, .8, .3))
    w.q("PAINT", *B_MAN, F - .05, F + 2.10, .02, BLACK); trim(w, (*B_MAN, F - .05, F + 2.10), CHARC, .06, sill=False)
    for v in (.25, .80, 1.45): [w.q("PAINT", B_MAN[0] + a, B_MAN[0] + a + .30, F + v, F + v + .42, .026, CHARC) for a in (.11, .49)]
    w.b("VBOARD", *B_METER, F + .55, F + 3.35, 0, .05, STUCW); w.b("VBOARD", *B_METER, F + 3.40, F + 4.7, 0, .05, STUCW); w.b("CONCRETE", *B_METER, base, F + .55, 0, .14, STUCW)
    w.b("PAINT", 16.1, 18.3, F + 1.25, F + 1.85, .05, .22, srgb(196, 200, 204), bottom=True); w.b("PAINT", 18.35, 18.95, F + .95, F + 1.95, .05, .24, srgb(206, 208, 210), bottom=True)
    for k in range(7): u = 16.3 + .33 * k; tube("METAL", w.p(u, F + 1.55, .22), w.p(u, F + 1.55, .34), .11, .10, 7, srgb(206, 212, 204), True); tube("METAL", w.p(u, F + 1.85, .12), w.p(u, F + 4.55, .12), .032, .032, 4, GREYST)
    for v in (2.2, 3.35): w.b("STEEL", 16.1, 18.5, F + v, F + v + .05, .05, .16, STEEL)
    for a, b in ((16.2, 24.2), (24.2, 29.9)): tube("STEEL", w.p(a, F + 4.55 + .15 * (a > 20), .08), w.p(b, F + 4.55 + .15 * (a > 20), .08), .03, .03, 4, STEEL)
    for u, v in ((14.6, 2.7), (21.38, 2.4), (24.65, 2.2), (29.65, 2.2)): T("PAINT", [w.p(u + x, F + v + y, .012) for x, y in ((0, -.20), (.11, 0), (0, .20), (-.11, 0))], BLACK, w.n)
    for a, b in zip((0, B_FRONT[1]), (B_FRONT[0], w.L)): solid(w, a, b, Y_SKIRT, top, -.28, .02)
    solid(w, *B_FRONT, F + 2.95, top, -.28, .02); tube("METAL", w.p(14.9, F - .1, .25), w.p(14.9, F + .55, .25), .03, .03, 4, GREYST); box("METAL", w.p(14.9, F + .62, .25), (.22, .30, .30), GREYST); tube("METAL", w.p(15.5, F - .1, .75), w.p(15.5, F + 1.0, .75), .07, .07, 6, GREYST, True); mark("POLE", w.p(15.5, F, .75), None, (.16, 1.0, .16))
    coping(w, top, h=.26, back=H_ROOF)
    s1, s2 = Wall(RH[6], (RH[14][0], RH[6][1])), Wall((RH[14][0], RH[15][1]), RH[15]); jog = Wall((RH[14][0], RH[6][1]), (RH[14][0], RH[15][1]))
    e = Wall(RH[15], RH[4])
    for q in (e, s1, s2): q.q("STUCCO", 0, q.L, FB - .35, top, 0, STUCW); solid(q, 0, q.L, Y_SKIRT, top, -.28, .02); coping(q, top, h=.2, back=H_ROOF, e0=0 if q is s2 else 1, e1=0 if q is s1 else 1)
    jog.q("STUCCO", 0, jog.L, FB - .35, top, 0, STUCW)
    R = [RH[5], RH[6], (RH[14][0], RH[6][1]), (RH[14][0], RH[15][1]), RH[15], RH[4]]; x0, x1, z0, z1 = HW; grey = srgb(206, 206, 200); flat("MEMB", x0 + .25, x1 - .2, z0 + .25, z1 - .2, H_ROOF, grey); flat("MEMB", RH[14][0], x1 - .2, z1 - .2, RH[15][1] - .2, H_ROOF, grey); floor_mark(x0, x1, z0, z1, H_ROOF); skirt(R[::-1], FB - .33)
    at = lambda px, py: (-810 + px / 25.45, -154 + py / 25.45)                                    # summer 2024 ortho
    for p, sx, sz in (((215, 437), 2.0, 1.4), ((362, 448), 2.0, 1.4), ((507, 440), 2.0, 1.4), ((648, 418), 2.0, 1.4), ((798, 448), 2.0, 1.4), ((940, 720), 2.5, 3.5), ((750, 770), 1.8, 2.6)): skylight(*at(*p), H_ROOF, sx, sz)
    for p in ((945, 452), (323, 577)): x, z = at(*p); box("PAINT", (x, H_ROOF + .2, z), (2.1, .4, 1.6), OFFWHITE)
    for p in ((242, 210), (176, 568), (445, 487), (243, 548), (560, 650), (760, 476), (880, 525), (822, 600), (680, 742), (832, 700), (355, 785), (845, 788)): pipe(*at(*p), H_ROOF)
    a, b = at(520, 815), at(640, 855); box("METAL", ((a[0] + b[0]) / 2, H_ROOF + .45, (a[1] + b[1]) / 2), (math.dist(a, b), .4, .4), GALV, math.atan2(-(b[1] - a[1]), b[0] - a[0])); mushroom(*a, H_ROOF + .2); mushroom(*at(575, 880), H_ROOF); vent(*at(645, 775), H_ROOF, 2.0, 1.3, .8, OFFWHITE)
    T("MEMB", [(x, H_ROOF + .012, z) for x, z in (at(515, 485), at(600, 500), at(625, 600), at(512, 600))], srgb(150, 146, 136), UP)
    hawthorne_rooms(); hawthorne_signs()


def hawthorne_rooms():
    on("Interior")
    for k, (pic, wc) in enumerate((("SHELVES", srgb(226, 214, 190)), ("KNIVES", srgb(206, 184, 150)), ("VINTAGE", srgb(214, 206, 196)), ("SHELVES", srgb(200, 206, 206)), ("VINTAGE", srgb(226, 206, 170)))):
        a, b = H_BAY[k]; F = H_FL[k]; room(HN, a - .1, b + .1, .05, 5.5, F, F + 3.05, pic, "FLOORW", wc); u = b - 1.35; HN.b("PLANK", u - .8, u + .9, F, F + .95, -3.6, -3.0, srgb(190, 140, 96)); solid(HN, u - .8, u + .9, F, F + .95, -3.6, -3.0, "PROP"); S(pic, HN.r(a + .2, a + 1.5, F + .45, F + 2.1, -.75), sub=(.05, .05, .25, .6))
        for q in (a + 1.6, b - 1.6): E("warm", [HN.p(q + x, F + 3.03, -2.4 + z) for x, z in ((-.6, -.1), (-.6, .1), (.6, .1), (.6, -.1))], -UP)
    # Bazi: one long warm room behind both the roll-up door and the shop front
    w, F = HWW, FB; u0, u1, D = 21.3, 29.95, 7.6; room(w, u0, u1, .32, D, F, F + 3.55, "BAZIBAR", fc=srgb(150, 116, 92), cc=srgb(64, 58, 56), side="BAZIDIN"); w.b("PLANK", 22.6, 28.9, F, F + 1.02, -6.3, -5.6, srgb(206, 196, 170)); w.b("WOOD", 22.5, 29.0, F + 1.02, F + 1.09, -6.4, -5.4, srgb(214, 132, 62)); w.q("PAINT", 22.6, 28.9, F + .88, F + 1.0, -5.59, OFFWHITE); E("green", w.r(22.6, 28.9, F + .93, F + .98, -5.58)); solid(w, 22.5, 29.0, F, F + 1.09, -6.4, -5.4, "PROP")
    for k in range(5): x, z = w.xz(23.2 + 1.3 * k, -5.0); barstool(x, z, F, w)
    for k in range(4): x, z = w.xz(23.3 + 1.55 * k, -5.8); pendant(x, F + 2.15, z, F + 3.5, srgb(40, 38, 38), .23)
    for u, d in ((22.6, 2.3), (25.0, 3.5), (28.9, 2.2)): x, z = w.xz(u, -d); table(x, z, F, .75, 1.2, srgb(122, 72, 46)); chair(x - .62, z, F, math.pi / 2, srgb(150, 150, 150)); chair(x + .62, z, F, -math.pi / 2, srgb(150, 150, 150)); pendant(x, F + 2.3, z, F + 3.5, BLACK, .07, "amber")


def hawthorne_signs():
    on("Signage"); w = HN; F = H_FL[1]; b = H_BAY[1][1]; blade(w, b - 3.35, F + 4.27, F + 5.35, .18, 1.10, "CUTBL"); u = b - .2
    S("KNIFE", w.r(u - 1.75, u - .05, F + 2.20, F + 2.62, -.04)); a = H_BAY[1][0]; S("CUTW", w.r(a + .12, a + 1.66, F + 1.35, F + 2.0, -.04)); S("N3208", w.r(a + 2.5, a + 2.95, F + 2.42, F + 2.64, -1.0)); S("POSTER", w.r(u - .62, u - .14, F + .55, F + 1.1, -.04))
    a, b = H_BAY[2]; S("AMERI", w.r(a + .1, a + 1.7, F + 2.42, F + 2.72, -.04)); S("POSTER", w.r(b - 1.3, b - .5, F + 1.2, F + 2.0, -.04)); blade(w, H_BAY[4][1] - 1.6, F + 4.35, F + 5.15, .18, 1.55, "BLVINT"); blade(w, H_BAY[0][0] + .55, F + 4.35, F + 5.1, .18, 1.45, "BL3210"); aframe(*w.xz(H_BAY[1][0] + 4.5, 1.15), "POSTER", .12)
    # Bazi: the round bulb sign on the white wall, tap list, neon, number, lettered glass and the black-yellow-red
    w, F = HWW, FB; u, v, d, r = 24.66, F + 4.05, .98, .64
    for s in (-1, 1):
        t = np.arange(20) * math.pi / 10; pts = [w.p(u + s * .075, v + r * math.sin(a), d + s * -r * math.cos(a)) for a in t]; P("BAZIR", pts, [(.5 + .5 * math.cos(a), .5 + .5 * math.sin(a)) for a in t])
    tube("PAINT", w.p(u - .074, v, d), w.p(u + .074, v, d), r, r, 20, srgb(176, 44, 34)); [tube("STEEL", w.p(u, v + k, 0), w.p(u, v + k, d - r * .75), .022, .022, 4, BLACK) for k in (-.34, .34)]
    a = B_FRONT[0]; S("TAPLIST", w.r(a + .15, a + 1.0, F + .95, F + 1.95, -.04)); S("OPENV", w.r(B_FRONT[1] - .42, B_FRONT[1] - .14, F + 1.95, F + 2.72, -.04)); S("N1522", w.r(a + 1.62, a + 2.22, F + 2.40, F + 2.68, -.70)); S("BAZIW", w.r(B_FRONT[1] - 1.12, B_FRONT[1] - .02, F + 1.05, F + 1.48, -.04))
    for u in (20.72, 24.62):                            # Belgian flags on raked poles
        p, q = w.p(u, F + 2.75, .02), w.p(u, F + 3.45, .78); tube("PAINT", p, q, .016, .012, 4, OFFWHITE); o = unit(q - p)
        for k, c in enumerate(("ink", "gold", "red")): a0, a1 = p + o * (.42 + .20 * k), p + o * (.62 + .20 * k); [E(c, [a0 - UP * .62, a1 - UP * .62, a1, a0], sg * w.u) for sg in (-1, 1)]
    for u in (2.6, 5.2): S("POSTER", w.r(u, u + .85, F + 1.1, F + 2.1, .015))
    on("Site")
    for u in (16.65, 18.9): x, z = w.xz(u, .98); picnic(x, z, walk(x, z), math.pi / 2, DARKW)
    x, z = w.xz(29.9, .45); tube("WOOD", (x, walk(x, z), z), (x, walk(x, z) + .8, z), .27, .27, 9, srgb(150, 104, 66), True); mark("PROP", (x, walk(x, z) + .4, z), None, (.56, .8, .56)); leaves(x, walk(x, z) + .8, z, .42, .5, "FLOWER", 2); aframe(-807.3, -126.3, "AFBAZI", math.pi / 2 - .2)
    for x, z in ((-804.3, -117.3), (-804.3, -116.2)): box("WOOD", (x, dem(x, z) + 1.2, z), (.12, 2.5, .12), CEDAR); mark("POLE", (x, dem(x, z), z), None, (.14, 2.4, .14))
    for k in range(4): box("WOOD", (-804.3, dem(-804.3, -117) + 2.5, -117.5 + .5 * k), (1.1, .10, .05), CEDAR, skip="")
    f = Wall((-804.5, -116.1), (-804.5, -107.0)); strip_fence(f, dem(-804.5, -112) - .1, 1.15, CEDAR)


# ------------------------------------------------------------------------------------------------ north side: Backstory Books, Khao Moo Dang, the Tov bus lot
def build_books():
    """3129: a white low-gabled shop front with BOOKS across it, aqua shingles below, and the old house behind."""
    on("NorthSide"); w = face("s", *BK); F, G, base = FBK, FBK - .52, FBK - .90; L = w.L; px = lambda a: a / 49.5                                                            # the street picture scales 49.5 pixels to the metre on this wall
    hl, hm, hr, hd = (px(8), px(108), G + 1.07, G + 2.70), (px(252), px(328), G + 1.58, G + 2.70), (px(406), px(514), G + 1.02, G + 2.70), (px(148), px(213), base, G + 2.66); top = G + 2.92
    w.skin("SHAKE", 0, L, base, top, [hl, hm, hr, hd], 0, AQUA)
    for h, us in ((hl, (px(78),)), (hm, ((hm[0] + hm[1]) / 2,)), (hr, (px(430),))): w.reveal("PAINT", h, .10, COPPER); trim(w, h, COPPER, .08); frame(w, h, -.08, us, (), OFFWHITE, .08)
    D = .85; w.reveal("SHAKE", hd, D, mul(AQUA, .9), sill=False); frame(w, (hd[0], hd[1], F, hd[3]), -D, (), (F + 2.05,), BLACK, .09, door=(hd[0] + .14, hd[1] - .14, F + 2.05)); leaf(w, hd[0] + .17, -D, .92, F, BLACK, 2.0)
    for a, b in ((0, hd[0]), (hd[1], L)): solid(w, a, b, Y_SKIRT, top, -.22, .02)
    solid(w, hd[0], hd[1], F + 2.1, top, -.22, .02); T("CONCRETE", [w.p(hd[0], F + .008, 0), w.p(hd[1], F + .008, 0), w.p(hd[1], F + .008, -D), w.p(hd[0], F + .008, -D)], srgb(176, 168, 158), UP)
    for k in range(3): w.b("CONCRETE", hd[0] - .12, hd[1] + .12, base, F - .15 * k - .002, .30 * k, .30 * (k + 1), srgb(186, 178, 168))          # three steps; the collider is a short ramp
    a, b = w.xz(hd[0] - .1, 1.25), w.xz(hd[1] + .1, 1.25); slab4("FLOOR", V(a[0], walk(*a), a[1]), V(b[0], walk(*b), b[1]), w.p(hd[1] + .1, F, 0), w.p(hd[0] - .1, F, 0), lap=.04); solid(w, hd[0], hd[1], F - .3, F, -D, .02, "FLOOR")
    x0, x1, z0, z1 = BK; xm, yr = w.xz(px(262))[0], top + 1.68; o = .28
    for s, xe in ((-1, x0 - o), (1, x1 + o)):           # asymmetrical low gable, ridge running back to the house
        ye = top + .02; T("SHINGLE", [(xe, ye, z1 + .25), (xe, ye, z0 - .1), (xm, yr, z0 - .1), (xm, yr, z1 + .25)], SHGREY, (s, 2, 0)); T("PAINT", [(xe, ye - .20, z1 + .25), (xm, yr - .20, z1 + .25), (xm, yr + .01, z1 + .25), (xe, ye + .01, z1 + .25)], LAPW, (0, 0, 1)); T("PAINT", [(xe, ye - .08, z1 + .25), (xe, ye - .08, z0), (xm, yr - .08, z0), (xm, yr - .08, z1 + .25)], LAPW, (-s, -2, 0)); T("PAINT", [(xe, ye - .18, z1 + .25), (xe, ye - .18, z0), (xe, ye, z0), (xe, ye, z1 + .25)], LAPW, (s, 0, 0))
    T("LAP", [(x0, top, z1 + .02), (x1, top, z1 + .02), (xm, yr - .05, z1 + .02)], LAPW, (0, 0, 1)); w.b("PAINT", 0, L, top - .06, top + .03, 0, .05, LAPW); ws = {s: face(s, *BK) for s in "ew"}
    for q in ws.values(): q.q("SHAKE", 0, q.L, base, top, 0, AQUA); solid(q, 0, q.L, Y_SKIRT, top, -.22, .02); win(q, (1.6, 3.0, G + 1.1, G + 2.4), 1, COPPER)
    skirt(rect(*BK), base + .02); on("Signage"); S("BOOKS", w.r(px(166), px(346), top + .06, top + .96, .05)); S("BOOKSV", w.r(px(411), px(429), G + 1.1, G + 2.6, -.04)); S("BOOKWIN", w.r(px(16), px(72), G + 1.2, G + 2.55, -.04)); S("SHELVES", w.r(px(436), px(508), G + 1.1, G + 2.6, -.5), sub=(.1, .1, .5, .95))
    on("NorthSide"); w.q("LAP", px(252), px(266), top + 1.0, top + 1.34, .03, srgb(150, 156, 160)); on("Interior"); room(w, .12, L - .12, .09, 4.9, F, G + 2.88, "SHELVES", "FLOORW", srgb(226, 214, 190))
    for u in (4.9, 7.6): x, z = w.xz(u, -2.7); box("WOOD", (x, F + .55, z), (.7, 1.1, 2.2), OAK); S("SHELVES", Wall((x - .35, z + 1.11), (x + .35, z + 1.11)).r(0, .7, F, F + 1.1), sub=(.3, 0, .42, .5)); mark("PROP", (x, F + .55, z), None, (.7, 1.1, 2.2))
    for u in (2.4, 5.9, 8.9): E("warm", [w.p(u + .2 * math.cos(t), G + 2.87, -2.0 + .2 * math.sin(t)) for t in np.arange(8) * math.pi / 4], -UP)
    on("Houses"); ev, rg = G + 6.15, G + 9.0; B = BK2; h = walls(B, base, ev, "LAP", LAPW); hip(*B, ev, rg, .50, srgb(150, 152, 156), LAPW); s = h["s"]; mid = s.L / 2
    for u in (1.55, 5.55): win(s, (u, u + 1.05, G + 4.55, G + 5.95), 2, LAPW)
    win(s, (mid - .45, mid + .45, G + 5.25, G + 5.90), 0, LAPW)
    for q, us in ((h["w"], (2.0, 6.5, 11.0)), (h["e"], (2.5, 7.5, 11.5)), (h["n"], (1.5, 5.2))): [win(q, (u, u + 1.0, G + y, G + y + 1.4), k, LAPW) for k, u in enumerate(us) for y in (1.3, 4.3)]
    c = (B[0] + B[1]) / 2; z = B[3] - .35; yd = ev + (B[3] + .5 - z) / (c - B[0] + .5) * (rg - ev); d = face("s", c - 1.15, c + 1.15, z - 2.2, z); d.q("LAP", 0, d.L, yd - .1, yd + 1.0, 0, LAPW); win(d, (.35, 1.95, yd + .25, yd + .78), 2, LAPW, bars=False); [face(k, c - 1.15, c + 1.15, z - 2.2, z).q("LAP", 0, 2.2, yd - .1, yd + 1.0, 0, LAPW) for k in "ew"]; hip(c - 1.15, c + 1.15, z - 2.2, z, yd + 1.0, yd + 1.75, .3, srgb(150, 152, 156), LAPW)
    box("CMU", (B[0] + .95, G + 6.6, -177.6), (.62, 6.5, .62), BRICKC); box("CONCRETE", (B[0] + .95, G + 9.9, -177.6), (.74, .14, .74), GREYST); skirt(rect(*B), base + .02)
    on("Site"); w = face("s", *BK)
    for a, b in ((.1, 2.6), (4.6, L - .2)): flat("SOIL", w.xz(a)[0], w.xz(b)[0], z1 + .01, z1 + .95, dem(w.xz(a)[0], z1 + .5) + .20)
    for k, u in enumerate((.6, 1.6, 2.3, 4.9, 5.9, 6.9, 7.9, 8.9, 9.8)): x, z = w.xz(u, .50); leaves(x, dem(x, z) + .18, z, .46, .50 + .14 * (k % 3), ("LEAF0", "FLOWER", "LEAF3")[k % 3], 2, k)


def build_kmd():
    """3145: Khao Moo Dang in its little two-tone corner shop, the take-out hatch on 32nd, the fenced deck, and 3135 behind."""
    on("NorthSide"); w, e = face("s", *KM), face("e", *KM); F, base, mid, top = FK, FK - .45, FK + 2.66, FK + 4.15; x0, x1, z0, z1 = KM; WN, DR, WN2 = (.30, 1.92), (2.32, 3.24), (3.52, 5.92)
    hs = [(*WN, F + .72, F + 2.34), (*DR, base, F + 2.16), (*WN2, F + .72, F + 2.42)]; w.skin("LAP", 0, w.L, base, mid, hs, 0, LAPW); w.q("LAP", 0, w.L, mid, top, .0, CHARC)
    for h in (hs[0], hs[2]): w.reveal("PAINT", h, .10, TAUPE); trim(w, h, TAUPE, .13); frame(w, h, -.08, (), (), BLACK, .05); S("PLAID", w.r(h[0] + .5 * (h[1] - h[0]), h[1] - .06, h[2] + .5, h[3] - .05, -.16), srgb(178, 156, 160), (.45, .45, .5, .5))
    w.reveal("PAINT", hs[1], .12, TAUPE, sill=False); trim(w, (*DR, F, hs[1][3]), TAUPE, .10, sill=False); leaf(w, DR[1] - .03, -.12, .86, F, GREYST)
    for a, b in ((0, DR[0]), (DR[1], w.L)): solid(w, a, b, Y_SKIRT, top, -.22, .02)
    solid(w, *DR, F + 2.2, top, -.22, .02); apron(w, DR[0] - .1, DR[1] + .1, .7, F, d1=-.12)
    w.b("WOOD", 1.95, 3.75, F + 2.50, F + 2.66, 0, .95, TAUPE, bottom=True); he = [(1.05, 3.55, F + .72, F + 2.42), (6.2, 7.9, F + 1.05, F + 2.15)]; cu = 5.6                                   # east wall: lettered window, then the hatch in its dark panel
    e.skin("LAP", 0, e.L, base, mid, he, 0, LAPW); e.q("LAP", 0, e.L, mid, top, 0, CHARC); [e.q("LAP", *q, .012, CHARC) for q in ((cu, 6.2, F + .6, mid), (7.9, 8.45, F + .6, mid), (6.2, 7.9, F + 2.15, mid), (6.2, 7.9, F + .6, F + 1.05))]
    e.reveal("PAINT", he[0], .10, TAUPE); trim(e, he[0], TAUPE, .13); frame(e, he[0], -.08, (), (), BLACK, .05); e.reveal("PAINT", he[1], .14, BLACK); frame(e, he[1], -.12, (7.05,), (), BLACK, .07); e.b("WOOD", 6.1, 8.0, F + .95, F + 1.05, 0, .32, CEDAR, bottom=True); solid(e, 0, e.L, Y_SKIRT, top, -.22, .02)
    T("CORR", [e.p(5.5, F + 2.55, 1.0), e.p(8.6, F + 2.55, 1.0), e.p(8.6, F + 2.85, .02), e.p(5.5, F + 2.85, .02)], CHARC, UP); T("WOOD", [e.p(5.5, F + 2.53, 1.0), e.p(8.6, F + 2.53, 1.0), e.p(8.6, F + 2.83, .02), e.p(5.5, F + 2.83, .02)], DARKW, -UP); e.q("PAINT", 5.5, 8.6, F + 2.44, F + 2.56, 1.0, BLACK)
    for u in (5.6, 8.5): tube("WOOD", e.p(u, F + 1.75, .03), e.p(u, F + 2.5, .92), .035, .035, 4, BLACK)
    for u, v, s in ((9.1, 1.9, .5), (9.7, 1.9, .5)): e.b("METAL", u, u + s, F + v, F + v + .75, 0, .18, srgb(206, 208, 208))
    for a, b in (((10.3, 2.1), (10.3, 4.0)), ((3.9, 3.1), (10.3, 3.1)), ((3.9, .5), (3.9, 3.1))): tube("PAINT", e.p(a[0], F + a[1], .06), e.p(b[0], F + b[1], .06), .03, .03, 4, LAPW)
    v, n = face("w", *KM), face("n", *KM)
    for q in (v, n): q.q("LAP", 0, q.L, base, top, 0, CHARC); solid(q, 0, q.L, Y_SKIRT, top, -.22, .02)
    for q in (w, e, n, v): coping(q, top, col=srgb(150, 156, 160), h=.10, back=top - .30)
    flat("MEMB", x0 + .25, x1 - .25, z0 + .25, z1 - .25, top - .30, srgb(74, 76, 80)); floor_mark(x0, x1, z0, z1, top - .30); yr = top - .30; vent(-823.4, -181.6, yr, 1.1, .9, .55); mushroom(-820.9, -181.6, yr, .42, .9); vent(-821.8, -176.4, yr, 1.4, 1.2, .9); vent(-823.5, -174.2, yr, 1.1, .7, .55, GALV, True); box("METAL", (-820.9, yr + .30, -177.2), (.40, .40, 8.0), GALV); skirt(rect(*KM), base + .02)
    on("Interior"); room(w, .12, w.L - .12, .12, 6.2, F, F + 2.7, "NOODLE", wc=srgb(226, 206, 180)); [(table(w.xz(u)[0], z1 - 1.5, F, .7, .7, CEDAR), stool(w.xz(u)[0], z1 - 2.2, F, .44), pendant(w.xz(u)[0], F + 1.9, z1 - 1.5, F + 2.7, REDPL, .14)) for u in (1.1, 4.9)]
    room(e, 6.30, 9.6, .14, 2.9, F, F + 2.7, "NOODLE", wc=srgb(206, 208, 206), pv=(.1, 1)); on("Signage"); blade(w, 2.72, F + 2.92, F + 3.82, .22, 2.02, "KMD", th=.22); S("KMENU", w.r(WN2[0] + .1, WN2[0] + .68, F + 1.18, F + 2.26, -.06), sub=(0, 0, 1, 1)); S("KMDW", e.r(1.55, 3.10, F + 1.05, F + 2.20, -.06)); blade(e, 6.75, F + 2.95, F + 4.05, .15, .60, "HTG", th=.12)
    on("Site")
    for a, b in ((.32, 2.2), (3.45, 6.25)): w.b("WOOD", a, b, F + .02, F + .46, .03, .53, srgb(140, 104, 74)); solid(w, a, b, F, F + .46, .03, .53, "PROP")
    for u in (.75, 5.2): x, z = w.xz(u, 1.02); y = walk(x, z); box("PAINT", (x, y + .735, z), (.72, .03, .62), OFFWHITE); S("PLAID", [(x - .36, y + .757, z + .31), (x + .36, y + .757, z + .31), (x + .36, y + .757, z - .31), (x - .36, y + .757, z - .31)]); [tube("PAINT", (x + s * .28, y, z + .2), (x - s * .28, y + .72, z - .2), .014, .014, 3, BLACK) for s in (-1, 1)]; mark("PROP", (x, y + .37, z), None, (.72, .75, .62)); stool(x - .25, z + .52, y, .45, REDPL); stool(x + .22, z + .55, y, .45, REDPL)
    festoon(w.p(.1, mid + .12, .10), w.p(w.L - .05, mid + .12, .10), 2, .05); festoon(e.p(.05, mid + .12, .10), e.p(5.2, mid + .12, .10), 1); aframe(-818.7, -168.95, "AFKMD", -.5)
    G = dem(-830.5, -173.5) + .22; X0, X1, Z0, Z1 = -834.2, -826.35, -176.6, -170.95; flat("VBOARD", X0, X1, Z0, Z1, G, WOODD); floor_mark(X0, X1, Z0, Z1, G); skirt(rect(X0, X1 - .02, Z0, Z1), G - .01, 0); f = Wall((X0, Z1), (-828.3, Z1)); strip_fence(f, G - .05, 1.30, FENCE, 4); g = Wall((-828.3, Z1), (X1, Z1)); strip_fence(g, G - .05, 2.0, srgb(150, 118, 88)); strip_fence(Wall((X0, Z0), (X0, Z1)), G - .05, 1.5, FENCE)
    ya, yb = G + 2.95, G + 2.60; zr = Z1 - .9; q = [(X0 + .1, yb, zr), (X1, yb, zr), (X1, ya, Z0 + .2), (X0 + .1, ya, Z0 + .2)]; T("POLY", q, srgb(214, 206, 180), UP); T("POLY", [V(*p) - UP * .03 for p in q], srgb(206, 176, 130), -UP); w2 = Wall((X0 + .1, zr), (X1, zr)); w2.b("WOOD", 0, w2.L, yb - .24, yb - .04, -.06, .06, CEDAR, bottom=True)
    for x in (X0 + .2, -830.3, X1 - .1): box("WOOD", (x, (G + yb) / 2, zr), (.12, yb - G, .12), CEDAR); mark("POLE", (x, G, zr), None, (.14, yb - G, .14))
    festoon((X0 + .1, yb - .2, zr), (X1, yb - .2, zr), 2, .06); picnic(-832.1, -173.6, G, 0, CEDAR); picnic(-829.0, -174.3, G, 0, CEDAR)
    on("Houses"); B = KM2; ev, rg = G + 5.2, G + 8.35; c = srgb(206, 196, 182); h = walls(B, G - .5, ev, "LAP", c); gable(*B, ev, rg, "z", .40, .35, SHTAN, "LAP", c); s = h["s"]
    for u in (1.2, 4.9): win(s, (u, u + 1.2, G + .9, G + 2.3), 0, OFFWHITE)
    win(s, (3.1, 4.0, G + .05, G + 2.1), 1, srgb(70, 84, 96), bars=False); [win(s, (u, u + .9, G + 3.3, G + 4.7), k, OFFWHITE) for k, u in enumerate((1.6, 5.2))]; win(s, (3.55, 4.45, G + 5.6, G + 6.9), 2, OFFWHITE)
    for q in (h["w"], h["e"]): [win(q, (u, u + 1.0, G + y, G + y + 1.3), k, OFFWHITE) for k, u in enumerate((2.0, 7.0, 12.0)) for y in ((1.0, 3.5) if q is h["w"] else (3.5,))]
    win(h["n"], (2, 3.2, G + 3.4, G + 4.7), 1, OFFWHITE); skirt(rect(*B), G - .48)


def build_bus():
    """The Tov bus: a red Bristol double-decker with its top deck cut open, nose towards 32nd, door and steps on the south side."""
    on("NorthSide"); c, f = V(-797.95, 0, -182.25), unit(V(-.972, 0, .235)); G = dem(c[0], c[2]) + .03; lf = V(-f[2], 0, f[0]) if V(-f[2], 0, f[0])[2] > 0 else V(f[2], 0, -f[0])                       # lf: towards the door side, south
    HL, HW_, lo, hi = 4.75, 1.22, G + .38, G + 3.62; q = lambda a, b, y=0.0: c + f * a + lf * b + UP * y; r = .24                                   # a forward, b to the south
    P2 = lambda a, b: (float(q(a, b)[0]), float(q(a, b)[2])); sd = Wall(P2(HL - r, HW_), P2(-HL, HW_)); S("BUSS", sd.r(0, sd.L, lo, hi)); no = Wall(P2(-HL, -HW_), P2(HL - r, -HW_)); S("BUSS", no.r(0, no.L * .62, lo, hi), sub=(1, 0, .38, 1)); no.q("PAINT", no.L * .62, no.L, lo, hi, 0, BUSRED)
    fr = [(HL - r, -HW_), (HL, -HW_ + r), (HL, HW_ - r), (HL - r, HW_)]; ln = [math.dist(a, b) for a, b in zip(fr, fr[1:])]; u = 0
    for a, b, l in zip(fr, fr[1:], ln): S("BUSF", Wall(P2(*a), P2(*b)).r(0, l, lo, hi), sub=(u / sum(ln), 0, (u + l) / sum(ln), 1)); u += l
    sd.b("PAINT", 4.86, 5.86, lo + .98, lo + 1.98, 0, .05, BLACK); S("TOV", sd.r(4.90, 5.82, lo + 1.02, lo + 1.94, .058))
    bk = Wall(P2(-HL, HW_), P2(-HL, -HW_)); bk.q("PAINT", 0, bk.L, lo, hi, 0, BUSRED); S("BUSIN", bk.r(.4, bk.L - .4, lo + 1.0, lo + 1.7, .01))
    deck = [(-HL, -HW_), (-HL, HW_), (HL - r, HW_), (HL, HW_ - r), (HL, -HW_ + r), (HL - r, -HW_)]; T("PAINT", [q(a, b, hi - .75) for a, b in deck], srgb(120, 116, 110), UP); T("PAINT", [q(a, b, lo) for a, b in deck], BLACK, -UP)
    for (a, b), (a2, b2) in zip(deck, deck[1:] + deck[:1]): T("PAINT", [q(a, b, hi - .75), q(a2, b2, hi - .75), q(a2, b2, hi), q(a, b, hi)], mul(BUSRED, .8), -(q((a + a2) / 2, (b + b2) / 2) - c))
    rail = [(-HL + .05, -HW_ + .05), (-HL + .05, HW_ - .05), (HL - .1, HW_ - .05), (HL - .1, -HW_ + .05)]
    for (a, b), (a2, b2) in zip(rail, rail[1:] + rail[:1]):
        n = max(1, round(math.dist((a, b), (a2, b2)) / 1.55)); tube("METAL", q(a, b, hi + .62), q(a2, b2, hi + .62), .024, .024, 4, GALV)
        for k in range(n): t = k / n; p = q(a + (a2 - a) * t, b + (b2 - b) * t); tube("METAL", p + UP * hi, p + UP * (hi + .62), .022, .022, 3, GALV)
    for a in (HL - 2.55, -HL + 2.0):
        for s in (-1, 1): p = q(a, s * (HW_ - .12), G + .47); tube("PAINT", p, p + lf * s * .15, .47, .47, 12, BLACK, True); tube("PAINT", p + lf * s * .15, p + lf * s * .17, .24, .20, 8, srgb(110, 90, 170), True)
    for s in (-1, 1): tube("PAINT", q(HL - .1, s * HW_ * .98, lo + 2.0), q(HL + .12, s * (HW_ + .10), lo + 2.0), .014, .014, 3, BLACK); box("PAINT", q(HL + .12, s * (HW_ + .12), lo + 1.95), (.10, .28, .18), BLACK); E("white", [q(HL + .012, s * .78 + .09 * math.cos(t), lo + .62 + .09 * math.sin(t)) for t in np.arange(8) * math.pi / 4], f)
    M = np.c_[f, UP, np.cross(f, UP)]; mark("BOX", q(0, 0, (G + hi) / 2), M, (2 * HL, hi - G, 2 * HW_)); da, db = HL - 1.75, HL - .55
    for k in range(3): box("WOOD", q((da + db) / 2, HW_ + .18 + .30 * k, G + .17 * (2.5 - k) - .03), (1.15, .06, .32), srgb(70, 66, 62), R=M)
    for a in (da, db):                                  # red timber handrails
        for d, y in ((.10, 1.45), (1.02, 1.0)): box("WOOD", q(a, HW_ + d, G + y / 2), (.09, y, .09), BUSRAIL, R=M)
        p0, p1 = q(a, HW_ + .02, G + 1.52), q(a, HW_ + 1.14, G + .98); o = UP * .07
        for s in (-1, 1): T("WOOD", [p0 + f * s * .05 - o, p1 + f * s * .05 - o, p1 + f * s * .05 + o, p0 + f * s * .05 + o], BUSRAIL, f * s)
        T("WOOD", [p0 - f * .05 + o, p1 - f * .05 + o, p1 + f * .05 + o, p0 + f * .05 + o], BUSRAIL, UP, f)
    mark("PROP", q((da + db) / 2, HW_ + .55, G + .5), M, (1.3, 1.0, 1.1)); p = q(.4, HW_ + 2.0); yaw = math.atan2(-f[2], f[0]); picnic(p[0], p[2], dem(p[0], p[2]) + .03, yaw, GREENP)


def cart(x0, x1, z0, z1, y, h, region, side, col, roof=OFFWHITE):
    """Food cart on blocks: lettered service side, plain other sides, roof vent."""
    for s in "nsew":
        w = face(s, x0, x1, z0, z1)
        if s == side: S(region, w.r(0, w.L, y + .42, y + h)); w.b("WOOD", w.L * .28, w.L * .72, y + 1.20, y + 1.26, 0, .32, CEDAR)
        else: w.q("ROLLUP", 0, w.L, y + .42, y + h, 0, col)
    flat("PAINT", x0, x1, z0, z1, y + h, roof); pipe((x0 + x1) / 2 + .3, (z0 + z1) / 2, y + h, .55, .12); [box("PAINT", ((x0 + x1) / 2, y + .21, z), (x1 - x0 - .3, .42, .3), BLACK, skip="bt") for z in (z0 + .8, z1 - .8)]; mark("BOX", ((x0 + x1) / 2, y + h / 2, (z0 + z1) / 2), None, (x1 - x0, h, z1 - z0))


def build_lot():
    """3207: the low workshop, two carts, the timber shelter along the boulevard, the pergola on the corner, and the bus."""
    on("NorthSide"); B = LOT; F, top = FL, FL + 3.45; w = face("s", *B); hs = [(2.0, 4.4, F + .9, F + 2.3), (11.5, 14.2, F + .9, F + 2.3)]; w.skin("VBOARD", 0, w.L, F - .4, top, hs, 0, srgb(196, 150, 72)); solid(w, 0, w.L, Y_SKIRT, top, -.22, .02)
    for h in hs: trim(w, h, DARKW); frame(w, h, -.05, ((h[0] + h[1]) / 2,), (), DARKW, g="HB_GlassTint"); S("WIN0", w.r(*h, -.5))
    w.q("PAINT", 7.2, 8.2, F, F + 2.1, .02, DARKW); walls(B, F - .4, top, "VBOARD", srgb(120, 108, 92), "new"); x0, x1, z0, z1 = B; [coping(face(s, *B), top, col=OFFWHITE, t=.2, h=.16) for s in "nsew"]; flat("MEMB", x0 + .2, x1 - .2, z0 + .2, z1 - .2, top - .02, srgb(96, 96, 92)); floor_mark(x0, x1, z0, z1, top); skirt(rect(*B), F - .38); vent(-791.0, -179.9, top, .8, .8, .5); pipe(-785.9, -180.3, top, .5, .2); vent(-778.5, -182.0, top, 1.6, 1.2, .7)
    S("MURALS", face("w", *B).r(.4, 7.6, F + .3, F + 3.1, .02), srgb(255, 220, 190), (.45, 0, .98, .95))
    build_bus(); on("Site"); y = lambda x, z: dem(x, z) + .03
    xs, zs = (-804.9, -800.6, -796.3, -792.0, -785.4, -778.8, -774.4), (-185.5, -181.0, -177.5, -173.5, -169.75)                                     # asphalt, draped on the terrain
    for a, b in zip(xs, xs[1:]):
        for c, d in zip(zs, zs[1:]):
            if b > -792.3 and d <= -177.4: continue
            q = [(a, y(a, d), d), (b, y(b, d), d), (b, y(b, c), c), (a, y(a, c), c)]; T("ASPH", q[:3], WHITE, UP); T("ASPH", [q[0], q[2], q[3]], WHITE, UP); slab4("FLOOR", *q)
    cart(-799.75, -797.25, -176.9, -171.9, y(-798.5, -174), 2.75, "CART1", "w", GREENC, srgb(190, 196, 200)); cart(-796.05, -793.35, -176.0, -170.6, y(-794.7, -173), 2.7, "CART2", "w", OFFWHITE); cart(-790.7, -786.2, -176.9, -174.7, y(-788, -175.5), 2.5, "CART2", "s", srgb(226, 190, 80))
    X0, X1, Z0, Z1 = -792.0, -776.9, -174.4, -169.9; G = y(-784, -172); ya, yb = G + 2.75, G + 3.10                                                                # shelter with its orange gabled entrance
    for a, b, c in ((X0, -786.8, srgb(196, 176, 160)), (-786.8, X1, srgb(120, 128, 134))): q = [(a, ya, Z1), (b, ya, Z1), (b, yb, Z0), (a, yb, Z0)]; T("POLY", q, c, UP); T("POLY", [V(*p) - UP * .03 for p in q], mul(c, .9), -UP)
    for z, v in ((Z1 - .1, ya), (Z0 + .1, yb)):
        box("WOOD", ((X0 + X1) / 2, v - .14, z), (X1 - X0, .18, .08), CEDAR, skip="")
        for k in range(5): x = X0 + .1 + (X1 - X0 - .2) * k / 4; box("WOOD", (x, (G + v) / 2 - .1, z), (.12, v - G, .12), CEDAR); mark("POLE", (x, G, z), None, (.14, v - G, .14))
    xm = -781.7
    for s in (-1, 1): T("SHINGLE", [(xm + s * 1.75, ya + .05, Z1 + .75), (xm + s * 1.75, ya + .05, Z1 - 1.0), (xm, ya + 1.25, Z1 - 1.0), (xm, ya + 1.25, Z1 + .75)], srgb(226, 120, 70), (s, 1.4, 0)); box("WOOD", (xm + s * 1.6, (G + ya) / 2, Z1 + .6), (.12, ya - G, .12), CEDAR); mark("POLE", (xm + s * 1.6, G, Z1 + .6), None, (.14, ya - G, .14))
    for zz, oo in ((Z1 + .74, 1), (Z1 - .99, -1)): T("VBOARD", [(xm - 1.7, ya + .05, zz), (xm + 1.7, ya + .05, zz), (xm, ya + 1.2, zz)], srgb(226, 146, 84), (0, 0, oo))
    festoon((X0, ya - .2, Z1 + .02), (X1, ya - .2, Z1 + .02), 3, .08)
    for x, c in ((-789.6, CEDAR), (-786.6, GREENP), (-779.0, CEDAR)): picnic(x, -172.2, y(x, -172.2), 0, c)
    for x in (-802.5, -800.05): [(box("WOOD", (x, y(x, z) + 1.3, z), (.12, 2.6, .12), WOODD), mark("POLE", (x, y(x, z), z), None, (.14, 2.6, .14))) for z in (-177.3, -174.3, -171.3)]; box("WOOD", (x, y(x, -174) + 2.66, -174.3), (.08, .18, 6.6), WOODD, skip="")
    for k in range(9): box("WOOD", (-801.3, y(-801.3, -174) + 2.80, -177.3 + .75 * k), (3.3, .10, .05), WOODD, skip="n")
    picnic(-801.3, -173.0, y(-801.3, -173), math.pi / 2, GREENP); strip_fence(Wall((-804.6, -185.3), (-793.0, -185.3)), y(-799, -185.3), 1.8, srgb(140, 104, 74)); box("VBOARD", (-803.7, y(-803.7, -184) + 1.05, -184.1), (1.3, 2.1, 1.5), srgb(44, 122, 116)); gable(-804.35, -803.05, -184.85, -183.35, y(-803.7, -184) + 2.1, y(-803.7, -184) + 2.65, "x", .12, .10, srgb(44, 122, 116), "VBOARD", srgb(44, 122, 116), srgb(44, 122, 116)); mark("BOX", (-803.7, y(-803.7, -184) + 1.1, -184.1), None, (1.3, 2.2, 1.5))


# ------------------------------------------------------------------------------------------------ houses and garages the lidar merged into the shop footprints
def build_attached():
    on("Houses"); B = (-769.85, -758.60, -145.55, -130.20); G = dem(-764, -145.5) + .12; F = G + .6; ev, rg = G + 5.9, G + 8.1; c = srgb(214, 206, 190); h = walls(B, G - .4, ev, "LAP", c, "nse"); walls(B, G - .4, ev, "LAP", c, "w"); hip(*B, ev, rg, .30, SHDARK, OFFWHITE)
    n = h["n"]                                          # 3224-3226, tucked against the east wall of the shops, with its porch to the boulevard
    for k, u in enumerate((1.1, 4.9, 8.7)): win(n, (u, u + 1.3, G + 3.7, G + 5.2), k, OFFWHITE)
    for k, u in enumerate((1.0, 8.4)): win(n, (u, u + 1.7, F + .7, F + 2.2), k + 1, OFFWHITE)
    n.q("PAINT", 5.1, 6.1, F, F + 2.05, .03, srgb(124, 52, 44)); n.b("CONCRETE", 2.0, 9.3, G - .5, F, 0, 1.25, GREYST); solid(n, 2.0, 9.3, G - .5, F, 0, 1.25, "FLOOR"); n.b("PAINT", 1.9, 9.4, F + 2.35, F + 2.55, 0, 1.4, OFFWHITE, bottom=True); T("SHINGLE", [n.p(1.8, F + 2.56, 1.5), n.p(9.5, F + 2.56, 1.5), n.p(9.5, F + 3.0, 0), n.p(1.8, F + 3.0, 0)], SHDARK, UP)
    for u in (2.1, 4.6, 6.7, 9.2): box("PAINT", n.p(u, F + 1.17, 1.2), (.14, 2.35, .14), OFFWHITE); mark("POLE", n.p(u, F, 1.2), None, (.16, 2.3, .16))
    for k in range(3): n.b("CONCRETE", 5.0, 6.2, G - .5, F - .18 * (k + 1), 1.25 + .28 * k, 1.53 + .28 * k, GREYST)
    c_ = (B[0] + B[1]) / 2; gable(c_ - 1.9, c_ + 1.9, B[2] + .15, B[2] + 4.0, ev + .05, ev + 1.5, "z", .25, .30, SHDARK, "LAP", c, OFFWHITE)
    for q in (h["s"], h["e"]): [win(q, (u, u + 1.1, G + y, G + y + 1.4), k, OFFWHITE) for k, u in enumerate((1.8, 6.2)) for y in (1.4, 3.8)]
    skirt(rect(*B), G - .38); [leaves(-761 - 1.4 * k, dem(-761 - 1.4 * k, -147.2) + .1, -147.25, .75, 1.0, "LEAF0", 2, k) for k in range(5) if k != 2]; pipe(-766.4, -135.5, rg - 1.0, .9); pipe(-761.5, -135.5, rg - 1.0, .9)
    B = (-799.95, -787.10, -118.10, -106.85); G = dem(-800, -112) + .15; ev, rg = G + 3.4, G + 6.1; c = srgb(150, 166, 160); h = walls(B, G - .4, ev, "LAP", c); hip(B[0], B[1], B[2] + .35, B[3], ev, rg, .33, SHDARK, OFFWHITE); w = h["w"]
    for k, u in enumerate((1.0, 8.0)): win(w, (u, u + 1.6, G + 1.0, G + 2.5), k, OFFWHITE)                                                                          # the house behind Bazi, and the long low one after it
    w.q("PAINT", 5.0, 6.0, G + .2, G + 2.3, .03, srgb(60, 84, 110)); w.b("CONCRETE", 4.7, 6.3, G - .5, G + .18, 0, .9, GREYST); [win(h["e"], (u, u + 1.1, G + 1.0, G + 2.3), 2, OFFWHITE) for u in (2.0, 7.5)]; skirt(rect(*B), G - .38)
    B = (-800.15, -786.00, -106.70, -98.60); G = dem(-800, -102) + .15; ev = G + 2.9; c = srgb(196, 188, 170); h = walls(B, G - .4, ev, "LAP", c); gable(*B, ev, G + 5.0, "x", .35, .30, SHDARK, "LAP", c, OFFWHITE); [win(h[s], (u, u + 1.3, G + .9, G + 2.3), k, OFFWHITE) for s, us in (("w", (1.2, 5.4)), ("s", (2.0, 7.0, 11.0)), ("e", (2.0, 5.0))) for k, u in enumerate(us)]
    D = (-795.0, -790.2, -106.3, -98.95); walls(D, ev, G + 5.3, "LAP", c, block=False); flat("MEMB", D[0] - .2, D[1] + .2, D[2] - .2, D[3] + .2, G + 5.32, srgb(150, 138, 120)); eaves(D[0] - .2, D[1] + .2, D[2] - .2, D[3] + .2, G + 5.31, OFFWHITE); win(face("s", *D), (1.2, 3.6, G + 3.6, G + 4.8), 0, OFFWHITE); skirt(rect(*B), G - .38)
    for B, side in (((-853.72, -846.55, -117.55, -109.80), "e"), ((-860.85, -853.86, -112.82, -102.30), "s")):                                                       # two garages behind Mud Bay, white with grey hips
        G = dem((B[0] + B[1]) / 2, (B[2] + B[3]) / 2) + .10; h = walls(B, G - .4, G + 2.45, "LAP", OFFWHITE); hip(*B, G + 2.45, G + 4.1, .30, srgb(140, 144, 150), OFFWHITE); w = h[side]; w.q("ROLLUP", w.L / 2 - 1.3, w.L / 2 + 1.3, G, G + 2.1, .02, srgb(226, 226, 222)); w.q("PAINT", w.L / 2 - 1.42, w.L / 2 + 1.42, G, G + 2.2, .012, BLACK); skirt(rect(*B), G - .38)


# ------------------------------------------------------------------------------------------------ small things seen in the pictures
def polyline(name, pts, r, n=3, col=BLACK):
    for a, b in zip(pts, pts[1:]): tube(name, a, b, r, r, n, col)


def hang(a, b, sag, n=5):
    """Points of a slack cable."""
    return [V(*a) + (V(*b) - V(*a)) * t - UP * sag * 4 * t * (1 - t) for t in np.linspace(0, 1, n + 1)]


def corner_boards(B, y0, y1, col, w_=.13):
    for s in "nsew":
        w = face(s, *B)
        for a, b in ((0, w_), (w.L - w_, w.L)): w.q("PAINT", a, b, y0, y1, .018, col)


def pickets(w, y, h, col, step=.147):
    """Dog-eared fence boards standing proud of their backing."""
    n = round(w.L / step)
    for k in range(n):
        a, b = w.L * k / n + .006, w.L * (k + 1) / n - .006; c = mul(col, .88 + .07 * (k * 7 % 4)); T("WOOD", [w.p(a, y, .048), w.p(b, y, .048), w.p(b, y + h - .03, .048), w.p((b * 3 + a) / 4, y + h + .04, .048), w.p((a * 3 + b) / 4, y + h + .04, .048), w.p(a, y + h - .03, .048)], c, w.n, UP); T("WOOD", [w.p(a, y + h - .03, .048), w.p(b, y + h - .03, .048), w.p(b, y + h - .03, .03), w.p(a, y + h - .03, .03)], c, UP)


def bottle(x, z, y, r=.19, h=1.0):
    """White propane cylinder beside a cart."""
    tube("PAINT", (x, y, z), (x, y + h * .78, z), r, r, 8, OFFWHITE); tube("PAINT", (x, y + h * .78, z), (x, y + h * .88, z), r, r * .5, 8, OFFWHITE, True); tube("METAL", (x, y + h * .86, z), (x, y + h, z), .07, .07, 6, GALV, True); mark("PROP", (x, y + h / 2, z), None, (2 * r, h, 2 * r))


def build_details():
    on("Cubo"); w = CW_                                # two red rainwater pipes and the electricity meter on the mural
    for u in (C_MUR[0] + 2.95, C_MUR[0] + 5.86): polyline("PAINT", [w.p(u, C_SOF + .10, .50), w.p(u, C_SOF - .22, .09), w.p(u, FC - .05, .09), w.p(u, FC - .16, .24)], .045, 5, CUBARED); [w.b("PAINT", u - .07, u + .07, FC + v, FC + v + .03, .02, .14, mul(CUBARED, .8), top=False) for v in (.7, 1.8)]
    u = C_MUR[0] + 5.30; w.b("PAINT", u - .12, u + .12, FC + 1.45, FC + 1.85, 0, .09, mul(CUBARED, .9)); tube("METAL", w.p(u, FC + 1.72, .08), w.p(u, FC + 1.72, .20), .095, .085, 8, srgb(214, 220, 216), True); polyline("PAINT", [w.p(u, FC + 1.85, .05), w.p(u, C_SOF, .05)], .025, 4, CUBARED)
    on("HawthorneBuilding")
    for (a, b), F in zip(H_BAY, H_FL):                  # awning arms
        for u in (a + .05, (a + b) / 2, b - .05): tube("STEEL", HN.p(u, F + 3.06, .02), HN.p(u, F + 3.03, 1.17), .014, .014, 3, GALV)
    for u in (B_FRONT[0], B_FRONT[1]): tube("STEEL", HWW.p(u, FB + 3.02, .02), HWW.p(u, FB + 3.0, 1.22), .014, .014, 3, GALV)
    a, F = H_BAY[1][0], H_FL[1]; L_, s = a + H_LW, .34 * H_RD; q = Wall(HN.xz(L_ + .02, -.07), HN.xz(L_ + s + .02, -.05 - H_RD))             # the cutler's window bars and folded gate
    for k in range(7): u = q.L * (k + .5) / 7; tube("PAINT", q.p(u, F + .46, .03), q.p(u, F + 2.96, .03), .009, .009, 3, BLACK)
    for v in (.9, 1.7, 2.5): q.q("PAINT", 0, q.L, F + v, F + v + .03, .04, BLACK)
    for k in range(6): u = L_ + H_REC - s - .06 + .03 * k; tube("PAINT", HN.p(u, F + .05, -.95 + .13 * k), HN.p(u, F + 2.2, -.95 + .13 * k), .010, .010, 3, BLACK)
    w = HWW; top = FB + 4.62                            # service cables over the meters, as photographed in 2025
    for a, b, g_ in (((16.3, .3), (18.5, .55), .35), ((16.9, .25), (19.6, .2), .50), ((17.5, .2), (21.0, .15), .30), ((18.0, .3), (24.6, .1), .28), ((16.2, .45), (17.6, .5), .55)): polyline("PAINT", hang(w.p(a[0], top + .15, a[1]), w.p(b[0], top + .05, b[1]), g_), .016)
    for v in (.1, .45): w.b("METAL", 16.0, 16.5, top + v, top + v + .05, 0, .5, GALV); [tube("PAINT", w.p(16.1 + .3 * k, top + v + .05, .4), w.p(16.1 + .3 * k, top + v + .17, .4), .04, .03, 5, OFFWHITE, True) for k in (0, 1)]
    on("MudBay"); w = MN
    for u in (7.0, 8.0): x, z = w.xz(u, 1.25); y = walk(x, z); polyline("PAINT", [(x - .32, y - .03, z), (x - .32, y + .70, z), (x - .18, y + .86, z), (x + .18, y + .86, z), (x + .32, y + .70, z), (x + .32, y - .03, z)], .025, 5, STEEL); mark("PROP", (x, y + .43, z), None, (.68, .86, .08))
    for u in (5.0, 7.1): x, z = PN.xz(u, .42); planter(x, z, walk(x, z), .8, .55, MAROON, .5); leaves(x, walk(x, z) + .53, z, .45, .55, "FLOWER", 2)
    on("Houses")
    for B, y0, y1, c in ((BK2, FBK - .9, FBK + 5.5, LAPW), (KM2, FK - .6, FK + 5.0, OFFWHITE), ((-769.85, -758.60, -145.55, -130.20), 46.8, 52.5, OFFWHITE), ((-799.95, -787.10, -118.10, -106.85), 46.5, 49.9, OFFWHITE), ((-800.15, -786.00, -106.70, -98.60), 46.5, 49.4, OFFWHITE)): corner_boards(B, y0, y1, c)
    n = face("n", -769.85, -758.60, -145.55, -130.20); F = dem(-764, -145.5) + .72           # balustrade of the porch at 3224
    for a, b in ((2.15, 4.95), (6.25, 9.15)):
        n.b("PAINT", a, b, F + .82, F + .90, 1.17, 1.25, OFFWHITE, bottom=True); n.b("PAINT", a, b, F + .08, F + .14, 1.19, 1.23, OFFWHITE, bottom=True); solid(n, a, b, F, F + .9, 1.16, 1.26); m = round((b - a) / .22)
        for k in range(1, m): u = a + (b - a) * k / m; T("PAINT", n.r(u - .02, u + .02, F + .12, F + .84, 1.22), OFFWHITE, n.n); T("PAINT", n.r(u - .02, u + .02, F + .12, F + .84, 1.20), OFFWHITE, -n.n)
    on("Site"); X0, X1, Z0, Z1 = -834.2, -826.35, -176.6, -170.95; G = dem(-830.5, -173.5) + .22; pickets(Wall((X0, Z1), (-828.3, Z1)), G - .05, 1.30, FENCE); pickets(Wall((-828.3, Z1), (X1, Z1)), G - .05, 2.0, srgb(150, 118, 88)); pickets(Wall((X0, Z0), (X0, Z1)), G - .05, 1.5, FENCE)
    y = lambda x, z: dem(x, z) + .03                     # pod: gas bottles, grill, lavatory, lights from the pergola to the shelter
    for x, z in ((-796.85, -171.2), (-796.75, -176.6), (-791.3, -176.9)): bottle(x, z, y(x, z))
    x, z = -803.6, -181.2; tube("PAINT", (x, y(x, z) + .62, z), (x, y(x, z) + .92, z), .26, .34, 8, BLACK); tube("PAINT", (x, y(x, z) + .92, z), (x, y(x, z) + 1.14, z), .34, .12, 8, BLACK, True); [tube("PAINT", (x + a, y(x, z), z + b), (x + a * .7, y(x, z) + .66, z + b * .7), .018, .018, 3, BLACK) for a, b in ((-.25, -.2), (.25, -.2), (0, .28))]; mark("PROP", (x, y(x, z) + .57, z), None, (.7, 1.14, .7))
    x, z = -793.9, -179.2; yy = y(x, z); box("PAINT", (x, yy + 1.08, z), (1.1, 2.16, 1.1), srgb(196, 200, 202), .2); tube("PAINT", (x, yy + 2.16, z), (x, yy + 2.34, z), .74, .45, 4, srgb(226, 228, 228), True); mark("BOX", (x, yy + 1.1, z), rot_y(.2), (1.1, 2.2, 1.1))
    for a, b in (((-799.8, -171.3), (-792.0, -170.2)), ((-799.8, -177.3), (-792.0, -174.3))): festoon((a[0], y(*a) + 2.62, a[1]), (b[0], y(*b) + 2.75, b[1]), 3, .22)
    picnic(-797.6, -169.35, y(-797.6, -169.4), 0, CEDAR, 1.6)
    on("Interior"); F = FB                              # the rest of the chairs, and bottles on the bar
    for u, d in ((22.6, 2.3), (25.0, 3.5), (28.9, 2.2)):
        for k in (-.36, .36): x, z = HWW.xz(u + k, -d); chair(x - .60, z, F, math.pi / 2, srgb(150, 150, 150), srgb(190, 160, 110)) if k > 0 else chair(x + .60, z, F, -math.pi / 2, srgb(150, 150, 150), srgb(190, 160, 110))
    for k in range(9): u = 22.9 + .7 * k; p = HWW.p(u, F + 1.09, -5.75); tube("PAINT", p, p + UP * .16, .035, .035, 5, (TERRA, srgb(60, 84, 40), srgb(70, 40, 24))[k % 3]); tube("PAINT", p + UP * .16, p + UP * .27, .030, .012, 5, srgb(60, 50, 34))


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


# ------------------------------------------------------------------------------------------------ all together
def build():
    build_cubo(); cubo_site(); build_mudbay(); build_hawthorne(); build_books(); build_kmd(); build_lot(); build_attached(); build_details(); clean(); return check_geometry()


# ------------------------------------------------------------------------------------------------ drawing tools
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
                    for ch in range(st, min(e, 0xFFFF) + 1):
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


FONTS = {"hum": ["Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"], "serif": ["Rockwell.ttc", "Georgia Bold.ttf", "DejaVuSerif-Bold.ttf", "timesbd.ttf"], "narrow": ["Arial Narrow Bold.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"],
         "impact": ["Impact.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "impact.ttf"], "script": ["Brush Script.ttf", "Georgia Bold Italic.ttf", "DejaVuSerif-Bold.ttf", "georgiaz.ttf"], "round": ["Arial Rounded Bold.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"],
         "chalk": ["Chalkduster.ttf", "Comic Sans MS Bold.ttf", "DejaVuSans-Bold.ttf", "comicbd.ttf"], "world": ["Arial Unicode.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialuni.ttf"], "mono": ["Andale Mono.ttf", "Courier New Bold.ttf", "DejaVuSansMono.ttf", "consola.ttf"]}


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
    def __init__(s, regions, W=N, H=N):
        s.reg = regions; s.a, s.e = np.full((H, W, 3), .5), np.zeros((H, W, 3)); s.h = np.full((H, W), .5); s.r = np.full((H, W), .45)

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

    def poly(s, polys, col, em=0.0, h=None):
        """Fill one or more outlines (pixel points) as a single shape."""
        polys = [np.asarray(p, float) for p in polys if len(p) > 2]; A = np.concatenate(polys); x0, y0 = np.maximum(np.floor(A.min(0)) - 1, 0).astype(int); x1, y1 = np.minimum(np.ceil(A.max(0)) + 1, (s.w, s.ht)).astype(int)
        if x1 <= x0 or y1 <= y0: return
        m = fill((y1 - y0, x1 - x0), [p - (x0, y0) for p in polys]); k = (slice(y0, y1), slice(x0, x1)); c = np.array(col, float) / 255; q = m[..., None]; s.A[k] = s.A[k] * (1 - q) + c * q; s.M[k] = s.M[k] * (1 - q) + c * em * q
        if h is not None: s.H[k] = s.H[k] * (1 - m) + h * m

    def oval(s, x, y, rx, ry, col, em=0.0, h=None, a0=0.0, a1=2 * math.pi):
        t = np.linspace(a0, a1, 40); s.poly([np.c_[x + rx * np.cos(t), y + ry * np.sin(t)]], col, em, h)

    def rr(s, x, y, w, h, r, col, em=0.0):
        r = min(r, w / 2, h / 2); s.poly([[(cx + r * math.cos(t), cy + r * math.sin(t)) for cx, cy, a in ((x + w - r, y + h - r, 0), (x + r, y + h - r, 1), (x + r, y + r, 2), (x + w - r, y + r, 3)) for t in np.linspace(a, a + 1, 7) * math.pi / 2]], col, em)

    def write(s, f, body, x, y, w, h, col, em=0.0, track=0.0, fit=True, up=False, z=None):
        """A string fitted in the box x, y, w, h. fit: keep proportions and centre. up: read from bottom to top."""
        P_ = [p for p in font(f).outline(body, track) if len(p) > 2]; A = np.concatenate(P_); lo, hi = A.min(0), A.max(0); sz = hi - lo; a, b = (h, w) if up else (w, h)
        if fit: k = min(a / sz[0], b / sz[1]); na, nb = sz * k; x, y = (x + (b - nb) / 2, y + (a - na) / 2) if up else (x + (a - na) / 2, y + (b - nb) / 2); a, b = na, nb
        Q = [(p - lo) / sz for p in P_]; s.poly([np.c_[x + (1 - q[:, 1]) * b, y + (1 - q[:, 0]) * a] if up else np.c_[x + q[:, 0] * a, y + (1 - q[:, 1]) * b] for q in Q], col, em, z)

    def grain(s, k, seed):
        n = noise(s.ht, s.w, 1, s.w / s.ht, .9, 1, seed=seed) - .5; s.A[:] = np.clip(s.A * (1 + k * n)[..., None], 0, 1); return n


def arc_text(s, f, body, cx, cy, r, size, col, em=0.0, mid=-math.pi / 2, track=.06, h=None):
    """Letters set round a circle; mid: where the word is centred. Words on the lower half stay upright."""
    fo = font(f); adv = [fo.adv(fo.map.get(ord(c), 0)) / fo.em + track for c in body]; tot = sum(adv); sg = 1 if mid < 0 else -1; pen, P = -tot / 2, []; rb = r if sg > 0 else r + size * .72
    for ch, a in zip(body, adv):
        t = mid + sg * (pen + a / 2) * size / r; pen += a; q = t + math.pi / 2 if sg > 0 else t - math.pi / 2; C, S_ = math.cos(q), math.sin(q); ox, oy = cx + rb * math.cos(t), cy + rb * math.sin(t)
        for o in fo.outline(ch): P.append([(ox + size * ((p[0] - (a - track) / 2) * C + p[1] * S_), oy + size * ((p[0] - (a - track) / 2) * S_ - p[1] * C)) for p in o])
    s.poly(P, col, em, h)


def leaf_shape(s, x, y, L, wd, a, col):
    """One pointed leaf with a pale midrib, painted opaque into the cutout (height doubles as alpha)."""
    R = int(L) + 2; x0, y0 = int(x) - R, int(y) - R; k = (slice(max(0, y0), min(s.ht, y0 + 2 * R)), slice(max(0, x0), min(s.w, x0 + 2 * R)))
    if s.A[k].size == 0: return
    yy, xx = np.mgrid[k[0].start:k[0].stop, k[1].start:k[1].stop] + .5; c, n = math.cos(a), math.sin(a); u, v = ((xx - x) * c + (yy - y) * n) / L, (-(xx - x) * n + (yy - y) * c) / wd; lim = np.sqrt(np.clip(1 - u * u, 0, 1)) * (1 - .35 * u); m = np.clip((lim - np.abs(v)) * wd + .5, 0, 1) * (np.abs(u) < 1)
    shade = (.82 + .22 * (v > 0) + .25 * np.clip(1 - np.abs(v) * 5, 0, 1))[..., None]; s.A[k] = s.A[k] * (1 - m[..., None]) + np.clip(np.array(col) / 255 * shade, 0, 1) * m[..., None]; s.H[k] = np.maximum(s.H[k], m)


def frame_rect(s, x, y, w, h, t, col, em=0.0):
    for q in ((x, y, w, t), (x, y + h - t, w, t), (x, y, t, h), (x + w - t, y, t, h)): s.rect(*q, col, em)


def ramp(t, *cols):
    """Blend through sRGB byte colours with t in 0..1."""
    C = np.array(cols, float) / 255; t = np.clip(t, 0, 1) * (len(C) - 1); i = np.minimum(t.astype(int), len(C) - 2); f = (t - i)[..., None]; return C[i] * (1 - f) + C[i + 1] * f


# ------------------------------------------------------------------------------------------------ tiling trim bands: each returns colour, height, roughness, metal
def tone(h, k, seed, hm, wm, beta=1.0, lo=0.0, hi=1e9):
    return 1 + k * (noise(h, N, hm, wm, beta, lo, hi, seed) - .5)


def grid(h, hm, wm):
    """Metres above the foot of the band and metres along it, for every pixel."""
    return np.broadcast_to(((h - np.arange(h) - .5) / h * hm)[:, None], (h, N)), np.broadcast_to(((np.arange(N) + .5) / N * wm)[None], (h, N))


def cells(u, n, seed, lo=.9, hi=1.05):
    """One random brightness per cell number (wraps at n)."""
    return np.random.default_rng(seed).uniform(lo, hi, n)[np.asarray(u).astype(int) % n]


def facade_band(k, h, hm, wm):
    y, x = grid(h, hm, wm); c = np.full((h, N, 3), .92); r, m = .82, 0.0; ht = noise(h, N, hm, wm, .5, 2, seed=3)
    if k == "STUCCO":
        c *= (tone(h, .15, 5, hm, wm, 1.3) * tone(h, .06, 6, hm, wm, .3, 4))[..., None]; ht = noise(h, N, hm, wm, .25, 3, seed=8)
    elif k == "CMU":
        co = np.floor(y / .2); u = (x + .2 * (co % 2)) / .4; fy, fx = (y / .2) % 1, u % 1; j = np.minimum(np.minimum(fy, 1 - fy) * .2, np.minimum(fx, 1 - fx) * .4) / .012; j = np.clip(j, 0, 1); c *= (cells(np.floor(u) % 40 + co * 40, 400, 9, .97, 1.02) * tone(h, .10, 10, hm, wm, .6) * (.86 + .14 * j))[..., None]; ht = .25 + .55 * j + .2 * noise(h, N, hm, wm, .4, 3, seed=11)
    elif k == "LAP":
        f = (y / .2) % 1; co = np.floor(y / .2); joint = np.abs((x + co * 1.37) % 3.2 - 1.6) < .006; c *= (cells(co, 8, 12, .96, 1.02) * tone(h, .07, 13, hm, wm, 1.0) * (1 - .42 * np.clip(1 - f / .10, 0, 1)) * (1 - .15 * joint))[..., None]; ht = np.where(f < .08, 0, 1 - .75 * f)
    elif k == "SHAKE":
        co = np.floor(y / .24); f = (y / .24) % 1; g = np.random.default_rng(14); c2 = np.ones((h, N)); ht = np.zeros((h, N))
        for q in range(5):
            e = np.cumsum(g.uniform(.10, .24, 90)); e = e[e < wm - .08]; i = np.searchsorted(e, x[0]); d = np.min(np.abs(x[0][:, None] - np.r_[0, e, wm][None]), 1); b = g.uniform(.86, 1.05, len(e) + 1)[i]; lip = .02 + .06 * g.random(len(e) + 1)[i]; row = co == q; c2 = np.where(row, b * (1 - .45 * (d < .006)) * (1 - .45 * np.clip(1 - (f - lip) / .08, 0, 1)), c2); ht = np.where(row, np.where((f < lip) | (d < .006), 0, 1 - .6 * f), ht)
        c *= (c2 * tone(h, .10, 15, hm, wm, .9))[..., None]
    elif k == "CONCRETE": c *= (.90 * tone(h, .22, 16, hm, wm, 1.1) * tone(h, .10, 17, hm, wm, .2, 3) * (1 - .18 * np.clip(1 - y / .5, 0, 1)))[..., None]; c[..., 2] *= .97; r = .9
    elif k in ("VBOARD", "WOOD", "PLANK"):
        if k == "VBOARD": n, p = 90, x / (wm / 90)
        else: n = 5 if k == "WOOD" else 7; p = y / hm * n
        f = p % 1; gap = np.clip(np.minimum(f, 1 - f) / .05, 0, 1); g = noise(h, N, hm * (.07 if k == "VBOARD" else 1), wm * (1 if k == "VBOARD" else .07), .9, 1, seed=18); kn = noise(h, N, hm, wm, 1.2, 1, 9, seed=19); s = .30 if k != "VBOARD" else .16
        c *= (cells(np.floor(p), n, 20, .84, 1.06) * (1 - s * .5 + s * g) * (1 - .25 * np.clip(kn - .78, 0, 1) * 4) * (.55 + .45 * gap))[..., None]; ht = .7 * gap + .3 * g; r = .7
    elif k == "ROLLUP": f = (y / .15) % 1; c *= ((.70 + .30 * np.clip(f / .18, 0, 1)) * tone(h, .07, 21, hm, wm, 1.1) * (.97 + .05 * f))[..., None]; ht = np.where(f < .12, 0, .6 + .4 * np.sin(f * math.pi)); r = .5
    elif k == "METAL": c *= (.96 * tone(h, .16, 22, hm * .2, wm, .8))[..., None]; ht = .5 + .2 * noise(h, N, hm * .2, wm, .8, seed=23); r, m = .42, .55
    elif k == "STEEL": c *= (.95 * tone(h, .12, 24, hm, wm, .8))[..., None]; r, m = .5, .35
    else: c *= (1.02 * tone(h, .05, 25, hm, wm, 1.0))[..., None]; r = .48; ht = ht * .2
    return c, ht, r, m


def ground_band(k, h, hm, wm):
    y, x = grid(h, hm, wm); c = np.full((h, N, 3), .88); r, m = .88, 0.0; ht = noise(h, N, hm, wm, .4, 2, seed=30)
    if k == "MEMB":
        sm = np.minimum(np.abs((y % 2.6) - 1.3), np.abs((x % 8.0) - 4.0)); pond = np.clip(noise(h, N, hm, wm, 1.9, .03, 1, seed=31) - .52, 0, 1); c *= (tone(h, .16, 32, hm, wm, 1.3) * (1 - .5 * pond) * (1 - .16 * np.clip(1 - sm / .05, 0, 1)))[..., None]; c[..., 2] *= 1 - .10 * pond / .3; ht = .4 + .5 * np.clip(1 - sm / .07, 0, 1); r = .78
    elif k == "SHINGLE":
        p = hm / 32; co = np.floor(y / p); u = (x + .163 * (co % 2) + .05 * (co % 3)) / (wm / 64); f, g = (y / p) % 1, u % 1; c *= (cells(np.floor(u) % 64 + 64 * co, 2048, 33, .74, 1.05) * tone(h, .14, 34, hm, wm, 1.1) * (1 - .45 * np.clip(1 - f / .22, 0, 1)) * (1 - .35 * (g < .05)))[..., None]; ht = np.where((f < .14) | (g < .05), 0, 1 - .6 * f); r = .93
    elif k == "CORR":
        w = np.cos(2 * math.pi * x / (wm / 204)); st = noise(h, N, hm * 9, wm, .9, 1, seed=35); c *= ((.90 + .16 * w) * (.86 + .28 * st))[..., None]; rust = np.clip((noise(h, N, hm * 4, wm, 1.1, .3, seed=36) - .60) * 4, 0, 1)[..., None]; c = c * (1 - .55 * rust) + np.array([.62, .40, .26]) * .55 * rust; lap = np.clip(1 - np.abs(y - 2.0) / .03, 0, 1); c *= (1 - .3 * lap)[..., None]; ht = .5 + .5 * w; r, m = .48 + .3 * rust[..., 0], .35
    elif k == "FLAG":
        d = np.minimum(np.minimum(y % 1.5, 1.5 - y % 1.5), np.minimum(x % 1.6, 1.6 - x % 1.6)); c *= (.90 * cells(np.floor(x / 1.6) + 12 * np.floor(y / 1.5), 24, 37, .92, 1.04) * tone(h, .18, 38, hm, wm, 1.1) * tone(h, .08, 39, hm, wm, .2, 4) * (.62 + .38 * np.clip(d / .018, 0, 1)))[..., None]; c[..., 2] *= .965; ht = .4 * np.clip(d / .03, 0, 1) + .2 * ht
    elif k == "ASPH":
        cr = np.abs(noise(h, N, hm, wm, 1.5, .1, 3, seed=40) - .5) < .006; c[:] = .30; c *= (tone(h, .35, 41, hm, wm, 1.2) * tone(h, .30, 42, hm, wm, .1, 4) * (1 - .4 * cr))[..., None]; r = .95
    elif k == "POLY": w = np.cos(2 * math.pi * x / (wm / 160)); c *= ((.92 + .12 * w) * tone(h, .18, 43, hm * 4, wm, 1.0))[..., None]; ht = .5 + .5 * w; r = .35
    else: n = noise(h, N, hm, wm, .7, .5, seed=44); c = ramp(n, (52, 38, 26), (86, 64, 44), (124, 98, 70)); ht = n; r = .97
    return c, ht, r, m


def inside_band(k, h, hm, wm):
    if k == "PLANK": return facade_band(k, h, hm, wm)
    y, x = grid(h, hm, wm); c = np.full((h, N, 3), .9); r = .8; ht = noise(h, N, hm, wm, .5, 2, seed=50)
    if k == "FLOORC": cr = np.abs(noise(h, N, hm, wm, 1.7, .1, 2, seed=51) - .5) < .004; c = ramp(noise(h, N, hm, wm, 1.4, seed=52), (96, 80, 66), (150, 130, 110), (190, 172, 150)) * (1 - .4 * cr)[..., None]; r = .32; ht = ht * .2
    elif k == "FLOORW": n = 20; p = y / hm * n; f = p % 1; c = ramp(noise(h, N, hm, wm * .06, .9, 1, seed=53), (132, 88, 52), (176, 124, 78), (206, 156, 104)) * (cells(np.floor(p) * 7 + np.floor((x + np.floor(p) * .7) / 2), 160, 54, .8, 1.08) * (.6 + .4 * np.clip(np.minimum(f, 1 - f) / .08, 0, 1)))[..., None]; r = .4
    else: c *= tone(h, .08, 55, hm, wm, 1.0)[..., None]
    return c, ht, r, 0.0


def sheet(mat, fn, ks, H=N):
    al, nr, om = np.zeros((N, N, 3)), np.zeros((N, N, 3)), np.ones((N, N, 3)); nr[:] = (.5, .5, 1); bands, rows = SHEETS[mat]
    for k, (h, hm, wm, _) in bands.items():
        r = slice(*rows[k]); t = fn(k, h, hm, wm); ht = np.broadcast_to(t[1], (h, N)).astype(float); al[r] = np.clip(t[0], .004, 1); nr[r] = normal_from(ht, ks.get(k, 1.6)); om[r, :, 0] = np.clip(.72 + .5 * blur(ht, 2), .6, 1); om[r, :, 1] = np.clip(t[2], .05, 1); om[r, :, 2] = t[3]
    return al, nr, om


def finish(s, k=1.5, metal=0.0):
    """Normal and ORM maps of a picture canvas."""
    return normal_from(s.h, k), np.dstack([np.clip(.75 + .4 * blur(s.h, 2), .6, 1), np.clip(s.r, .05, 1), np.full_like(s.h, metal)])


# ------------------------------------------------------------------------------------------------ the mural on 31st
def bez(p, n=26):
    t = np.linspace(0, 1, n)[:, None]; a, b, c, d = (np.array(q, float) for q in p); return a * (1 - t) ** 3 + 3 * b * t * (1 - t) ** 2 + 3 * c * t * t * (1 - t) + d * t ** 3


M_W, M_H = C_MUR[1] - C_MUR[0], C_SOF - FC - .16        # metres


def mural():
    """Painted on one 4096 pixel canvas and cut in two. Coordinates below are metres from the top left corner; left is the boulevard end."""
    s = Sheet({"M": (0, 0, 4096, 896)}, 4096, 896).use("M"); kx, ky = 4096 / M_W, 896 / M_H; g = random.Random(31); Q = lambda P_: np.asarray(P_, float) * (kx, ky); hz = 1.52
    yy, xx = np.mgrid[0:896, 0:4096]; mx, my = xx / kx, yy / ky; s.A[:] = ramp(my / hz, (132, 26, 16), (176, 34, 18), (206, 52, 20), (232, 92, 26)); glow = np.exp(-(((mx - 4.13) / 1.5) ** 2 + ((my - 1.2) / .55) ** 2))[..., None]; s.A[:] = s.A * (1 - .55 * glow) + np.array([250, 150, 40]) / 255 * .55 * glow
    YEL, ORA, RED, TEA, BLU, INK, NAV, LEM = (252, 196, 60), (240, 140, 34), (196, 40, 18), (22, 190, 184), (22, 70, 178), (18, 16, 26), (14, 44, 120), (255, 226, 96)
    P_ = lambda pts, c: s.poly([Q(pts)], c)

    def cloud(x, y, L, c=YEL, lo=ORA):                  # flat-bottomed cumulus with a darker belly and streaks below
        n = max(3, int(L / .16)); R = [(x - L / 2 + L * (i + .5) / n, g.uniform(.05, .12) * (1.5 - abs(2 * (i + .5) / n - 1)) * min(1, L / .7)) for i in range(n)]
        for dy, k, q in ((.035, 1.0, lo), (0, .92, c)):
            for a, r in R: t = np.linspace(0, math.pi, 14); P_(np.r_[np.c_[a + r * 1.35 * np.cos(t), y + dy - .03 - r * 1.15 * np.sin(t)], [(a - r * 1.35, y + dy), (a + r * 1.35, y + dy)]], q)
            P_([(x - L / 2 * k, y + dy - .05), (x + L / 2 * k, y + dy - .05), (x + L / 2 * k + .14, y + dy), (x - L / 2 * k - .10, y + dy)], q)
        for _ in range(2): a = x + g.uniform(-.4, .4) * L; w = g.uniform(.2, .45) * L; yb = y + g.uniform(.07, .13); P_([(a - w / 2, yb), (a, yb - .02), (a + w / 2, yb), (a, yb + .018)], lo)
    for x, y, L in ((.55, .30, .9), (1.75, .52, 1.1), (.9, .78, .8), (2.5, .30, .9), (2.35, .86, .9), (3.05, .62, 1.0), (1.55, 1.08, .6), (2.75, 1.16, .9), (3.35, 1.02, .6), (3.4, .24, 1.1), (4.9, .36, 1.1), (5.75, .55, .8), (5.9, .25, .9), (6.1, .98, .5), (9.0, .42, 1.6), (8.75, .98, .5), (10.9, .30, 1.3), (11.9, .68, .9), (10.5, .72, .5)): cloud(x, y, L)
    for r, c in ((.52, ORA), (.47, YEL), (.40, LEM)): s.oval(4.13 * kx, 1.16 * ky, r * kx, r * 1.25 * ky, c)
    cloud(4.62, .92, .8, ORA, (226, 104, 26)); cloud(4.55, .70, .6, ORA, (226, 104, 26))
    # sea: teal under the skyline, fire under the sun, teal again and then deep blue
    sea = ramp((mx - 0) / M_W, TEA, TEA, (214, 66, 22), (222, 74, 22), (206, 50, 20), (206, 50, 20), TEA, BLU, BLU, BLU, BLU); rows_ = my > hz; s.A[rows_] = (np.array(TEA) / 255)
    edge = lambda a, j: a + .55 * np.sin(j * 2.1) * .5 + .25 * np.sin(j * 5.3); j = np.floor((my - hz) / .055)
    f = (mx > edge(1.55, j) + .35 * (my - hz)) & rows_; s.A[f] = np.array((214, 58, 20)) / 255; f = (mx > edge(5.95, j + 4) + .15 * (my - hz)) & rows_; s.A[f] = np.array(TEA) / 255; f = (mx > edge(8.35, j + 9) + .5 * (hz + 1 - my)) & rows_; s.A[f] = np.array(BLU) / 255; del sea
    for _ in range(330):                                # dashes of reflected light
        y = hz + .03 + (M_H - hz - .06) * g.random() ** 1.1; d = (y - hz); q = g.random()
        if q < .45: x = 4.13 + g.gauss(0, .24 + .22 * d); c = g.choice((LEM, YEL, YEL)); w = g.uniform(.12, .42)
        elif q < .72: x = g.uniform(1.6, 6.2); c = g.choice((YEL, ORA, ORA, (240, 110, 30))); w = g.uniform(.08, .36)
        elif q < .80: x = g.uniform(.1, 1.9); c = g.choice((BLU, (20, 140, 160), BLU, RED)); w = g.uniform(.1, .4)
        elif q < .90: x = g.uniform(5.6, 7.6); c = g.choice((RED, ORA, YEL, BLU)); w = g.uniform(.1, .3)
        else: x = g.uniform(8.4, 12.3); c = TEA; w = g.uniform(.2, .7)
        s.rr((x - w / 2) * kx, (y - .018) * ky, w * kx, .036 * ky, 9, c)
    P_([(3.55, hz - .012), (4.7, hz - .012), (5.2, hz + .03), (3.0, hz + .03)], LEM)
    # skyline, then two people fishing in front of it
    x = 0.0; sk = [(0, hz)]
    while x < 1.95: w = g.uniform(.05, .13); t = (.14 + .30 * math.exp(-((x - .95) / .5) ** 2)) * g.uniform(.55, 1.1); sk += [(x, hz - t), (min(x + w, 2.0), hz - t)]; x += w
    P_(sk + [(2.45, hz - .03), (2.7, hz + .012), (0, hz + .03)], INK)
    for x, H, fl in ((.34, .86, 1), (1.66, .74, -1)):
        b = 2.42; U = lambda a, c: (x + fl * a * H, b - c * H); s.oval(*Q(U(0, .91)), .065 * H * kx, .075 * H * ky, INK); P_([U(-.13, .80), U(.10, .82), U(.15, .55), U(.11, .42), U(.13, 0), U(.02, 0), U(-.01, .36), U(-.05, 0), U(-.16, 0), U(-.12, .45)], INK); P_([U(.05, .78), U(.34, .62), U(.33, .56), U(.05, .66)], INK); s.line(*Q(U(.28, .58)), *Q(U(.88, 1.16)), 4, INK); s.line(*Q(U(.88, 1.16)), *Q(U(.95, .25)), 2, INK)
    P_([(0, 2.35), (.9, 2.42), (2.2, 2.40), (2.6, M_H), (0, M_H)], INK)

    def wave(x, base, H, blue=True, fire=1.0):          # one breaking wave, tip to the left: strands between an inner and an outer curve
        I, O = bez([(-.74, .03), (-.18, .05), (-.02, .55), (-.30, .84)]), bez([(-.16, -.03), (.86, .02), (.84, 1.16), (-.10, 1.00)]); at = lambda u: I + (O - I) * u; M = lambda q: Q(np.c_[x + q[:, 0] * H, base - q[:, 1] * H])

        def strand(a, b, c, t0=0.0, t1=1.0):            # tapered at both ends
            n = len(I); i = np.arange(int(t0 * (n - 1)), int(t1 * (n - 1)) + 1); m = (a + b) / 2; w = np.sin(np.linspace(.05, .95, len(i)) * math.pi)[:, None] ** .5 * (b - a) / 2; A = lambda u: I[i] + (O[i] - I[i]) * u; s.poly([M(np.r_[A(m - w), A(m + w)[::-1]])], c)
        s.poly([M(np.r_[at(0), at(1.10 if blue else 1.0)[::-1]])], BLU); s.poly([M(np.r_[at(0), at(.90)[::-1]])], TEA); s.poly([M(np.r_[at(0), at(.34 * fire)[::-1]])], YEL)
        for a, b, c, t0, t1 in ((.02, .07, ORA, 0, .9), (.11, .16, RED, 0, .75), (.19, .24, LEM, .1, 1), (.27 * fire, .33 * fire, ORA, 0, .85), (.37 * fire, .42 * fire, RED, .05, .6), (.47, .53, BLU, .35, .95), (.58, .62, NAV, .15, .7), (.66, .73, BLU, .4, 1), (.78, .82, RED, .1, .5), (.84, .90, BLU, .3, .9), (.70, .74, TEA, .1, .5)): strand(a, b, c, t0, t1)
        for a, b, r, c in ((-.16, .93, .13, BLU), (-.05, .95, .12, TEA), (-.28, .86, .10, YEL), (-.36, .80, .07, YEL), (-.22, .80, .09, ORA), (-.40, .74, .045, LEM), (-.13, .88, .08, LEM), (-.33, .72, .04, YEL)): s.oval(*Q((x + a * H, base - b * H)), r * H * kx, r * .8 * H * ky, c)
        s.poly([M(bez([(-.42, .80), (-.30, 1.04), (.05, 1.08), (.30, .92)])).tolist() + M(bez([(.30, .92), (.02, 1.0), (-.22, .98), (-.42, .80)])).tolist()], ORA if fire > .8 else TEA)
        for _ in range(7): s.oval(*Q((x + g.uniform(-.50, -.34) * H, base - g.uniform(.52, .72) * H)), .016 * H * kx, .018 * H * ky, LEM)
    for a in ((11.55, 1.72, 1.02), (9.05, 1.66, 1.38), (10.45, 1.72, 1.24), (7.55, 1.72, 1.66)): wave(*a)
    wave(9.72, 1.78, .62, False, .5); wave(6.35, 1.56, .78, False, 1.1); wave(5.12, 1.50, .52, False, 2.2); wave(3.52, 1.50, .24, False, 2.4)
    for k in range(9): y = 1.66 + .06 * k; x = 6.55 + .22 * k; w = 2.2 - .14 * k; P_([(x, y), (x + w * .5, y - .025), (x + w, y), (x + w * .5, y + .02)], (TEA, BLU, TEA)[k % 3] if k > 5 else TEA)
    bx, by = 10.05, 2.06; P_([(bx - .36, by - .03), (bx - .30, by + .07), (bx + .24, by + .07), (bx + .38, by - .06), (bx + .2, by), (bx - .2, by)], INK); s.rr((bx + .4) * kx, (by + .05) * ky, .7 * kx, .05 * ky, 9, TEA)       # two in a rowing boat
    for a, H in ((-.14, .12), (.12, .22)): s.oval((bx + a) * kx, (by - H) * ky, .026 * kx, .03 * ky, INK); P_([(bx + a - .035, by), (bx + a + .035, by), (bx + a + .025, by - H + .02), (bx + a - .025, by - H + .02)], INK)
    s.line((bx + .13) * kx, (by - .15) * ky, (bx + .36) * kx, (by - .28) * ky, 3, INK); s.line((bx + .36) * kx, (by - .28) * ky, (bx + .44) * kx, (by - .05) * ky, 2, INK)
    return s


def lamp_cone(x, d, at, w0=.10, k=.62):
    """Brightness of the eave spots on a wall: x along it, d metres below the soffit."""
    out = np.zeros(np.broadcast(x, d).shape)
    for a in at: q = (x - a) / (w0 + k * np.maximum(d, 0)); out += np.exp(-q * q * 2.2) * np.exp(-d / .75) * np.clip(d / .10, 0, 1)
    return np.clip(out, 0, 1)


def tex_mural():
    s = Sheet(MREG); m = mural(); x, d = np.arange(4096)[None] / 4096 * M_W + C_MUR[0], np.arange(896)[:, None] / 896 * M_H; L = (.10 + 1.0 * lamp_cone(x, d, C_LAMPS))[..., None]; e = np.clip(m.A * L * (1.15, 1.0, .72), 0, 1); stain = (1 - .10 * noise(896, 4096, M_H, M_W, 1.3, seed=60) * np.clip(d / M_H, 0, 1))[..., None]
    for k, a in (("MURALN", 0), ("MURALS", 2048)): s.use(k); s.A[:] = (m.A * stain)[:, a:a + 2048]; s.M[:] = e[:, a:a + 2048]; s.H[:] = noise(896, 2048, M_H, M_W / 2, .25, 4, seed=61); s.R[:] = .62
    s.use("REDWALL"); x, d = np.arange(2048)[None] / 2048 * 15.9, np.arange(256)[:, None] / 256 * 3.0; s.A[:] = np.array((198, 52, 30)) / 255 * tone(256, .12, 62, 3.0, 15.9, 1.2)[..., None]; s.M[:] = s.A * (.05 + .85 * lamp_cone(x, d, np.arange(1.2, 15.9, 1.35)))[..., None] * (1.1, 1, .7); s.H[:] = noise(256, N, 3, 15.9, .25, 4, seed=63); s.R[:] = .75
    return s.a, *finish(s, 1.2), np.clip(s.e, 0, 1)


# ------------------------------------------------------------------------------------------------ signs
def star(x, y, r, a=-math.pi / 2):
    return [(x + (r if k % 2 == 0 else r * .40) * math.cos(a + k * math.pi / 5), y + (r if k % 2 == 0 else r * .40) * math.sin(a + k * math.pi / 5)) for k in range(10)]


def beer(s, x, y, h, c=(226, 150, 40), em=0.0, line=(70, 40, 24)):
    """Tulip glass with a head of foam; x, y is the middle of the foot."""
    w = h * .30; B = [(-.55, 0), (.55, 0), (.50, -.05), (.10, -.10), (.10, -.28), (.75, -.45), (.92, -.66), (.66, -.98), (-.66, -.98), (-.92, -.66), (-.75, -.45), (-.10, -.28), (-.10, -.10), (-.50, -.05)]; Q = lambda P_, k=1: [(x + a * w * k, y + b * h) for a, b in P_]
    s.poly([Q(B, 1.10)], line, em); s.poly([Q([(-.60, -.46), (.60, -.46), (.80, -.66), (.66, -.84), (-.66, -.84), (-.80, -.66)])], c, em); [s.oval(x + a * w, y - .90 * h, .28 * w, .10 * h, (252, 244, 224), em) for a in (-.5, -.15, .2, .5)]; s.poly([Q([(-.5, -.5), (-.36, -.5), (-.5, -.80), (-.62, -.72)])], (255, 226, 140), em)


def cuban_flag(s, x, y, w, h, em=0.0):
    for k in range(5): s.rect(x, y + h * k / 5, w, h / 5 + 1, (34, 62, 142) if k % 2 == 0 else (244, 242, 236), em)
    s.poly([[(x, y), (x + h * .87, y + h / 2), (x, y + h)]], (206, 32, 40), em); s.poly([star(x + h * .28, y + h / 2, h * .15)], (250, 250, 246), em)


def lines(s, x, y, w, rows, dy, col, seed, em=0.0, t=3, lo=.45):
    """Small print: rows of word-length strokes."""
    g = random.Random(seed)
    for r in range(rows):
        a = x; end = x + w * g.uniform(lo, 1)
        while a < end - 6: b = min(end, a + g.uniform(.05, .20) * w); s.rect(a, y + r * dy, max(2, b - a), t, col, em); a = b + w * .025


def brush(s, x0, y0, x1, y1, w, col, n, seed, em=0.0):
    g = random.Random(seed)
    for _ in range(n): a, b = g.random(), g.uniform(-.5, .5) * w; L = g.uniform(.1, .35); nx, ny = -(y1 - y0), x1 - x0; m = math.hypot(nx, ny); s.line(x0 + (x1 - x0) * a + nx / m * b, y0 + (y1 - y0) * a + ny / m * b, x0 + (x1 - x0) * min(1, a + L) + nx / m * b, y0 + (y1 - y0) * min(1, a + L) + ny / m * b, g.uniform(1.5, 4), col, em)


def tex_signage():
    s = Sheet(SREG); WH, IN, RD = (244, 242, 236), (24, 24, 28), (198, 38, 40); g = random.Random(5)
    # Cubo: a cube draped in the Cuban flag, and CUBO between two rules
    s.use("CUBO", (126, 200, 228), .55); frame_rect(s, 0, 0, s.w, s.ht, 12, (24, 44, 74), .1); A, B, C, D_, E_, F_, G_ = (62, 176), (190, 92), (318, 132), (196, 226), (78, 350), (206, 416), (322, 300)
    s.poly([[(a + 8, b + 10) for a, b in (A, B, C, G_, F_, E_)]], (40, 70, 110), .2); s.poly([[A, B, C, D_]], (214, 44, 42), .6); s.poly([[D_, C, G_, F_]], (236, 120, 40), .6); s.poly([[A, D_, F_, E_]], WH, .6)
    for k in range(3): a, b = .04 + .36 * k, .20 + .36 * k; I = lambda P_, Q_, t: (P_[0] + (Q_[0] - P_[0]) * t, P_[1] + (Q_[1] - P_[1]) * t); s.poly([[I(A, D_, a), I(A, D_, b), (I(E_, F_, b)[0] - 14, I(E_, F_, b)[1] + 4), (I(E_, F_, a)[0] - 14, I(E_, F_, a)[1] + 4)]], (34, 66, 150), .6)
    for x in (92, 128, 168): s.poly([[(x - 16, 350 + (x - 78) * .5), (x + 16, 364 + (x - 78) * .5), (x + 4, 392 + (x - 78) * .5), (x - 22, 384 + (x - 78) * .5)]], WH if x != 128 else (34, 66, 150), .6)
    s.poly([[(148 + (x - 190) * 1.25 + (y - 150) * .55 + 46, y * .9 + (x - 190) * .10 + 18) for x, y in star(190, 150, 46)]], WH, .8); brush(s, 214, 250, 310, 330, 120, (252, 190, 60), 26, 1, .6); brush(s, 220, 300, 300, 330, 110, (180, 60, 24), 14, 2, .5); brush(s, 90, 200, 180, 380, 90, (190, 206, 226), 18, 3, .5)
    for a, b in ((A, B), (B, C), (C, D_), (D_, A), (A, E_), (E_, F_), (F_, G_), (G_, C), (D_, F_)): s.line(*a, *b, 5, IN)
    s.rect(352, 112, 378, 12, IN); s.rect(352, 346, 378, 12, IN); s.write("impact", "CUBO", 356, 138, 370, 192, IN, fit=False); s.write("hum", "DE CUBA", 590, 372, 138, 28, IN)
    for _ in range(260): x, y = g.uniform(356, 726), g.uniform(138, 330); s.line(x, y, x + g.uniform(-9, 9), y + g.uniform(-3, 3), g.uniform(1, 3), (126, 200, 228), .55)
    s.use("KMD", (240, 242, 244), .75); frame_rect(s, 10, 10, s.w - 20, s.ht - 20, 5, RD, .5); frame_rect(s, 22, 22, s.w - 44, s.ht - 44, 2, (34, 50, 110), .3); s.write("world", "ข้าวหมูแดง", 190, 36, 324, 84, (34, 50, 110), .3); s.write("serif", "KHAO MOO DANG", 44, 130, 616, 76, RD, .5, fit=False); s.write("world", "叉 烧 肉 饭", 220, 226, 264, 62, (34, 50, 110), .3)
    s.use("MUDBAY", (30, 50, 78), .2); s.write("hum", "MUD BAY", 180, 34, 480, 92, WH, .9, .04); s.oval(104, 96, 34, 28, WH, .9); [s.oval(104 + a, 52 + b, 11, 15, WH, .9) for a, b in ((-38, 16), (-15, 0), (15, 0), (38, 16))]
    # Bazi: round bulb sign with a tulip glass
    s.use("BAZIR", (176, 44, 34), .35); s.oval(224, 224, 186, 186, (246, 236, 214), .9); s.oval(224, 224, 174, 174, (28, 24, 24), .1); s.oval(224, 224, 168, 168, (246, 236, 214), .9)
    for k in range(28): t = 2 * math.pi * k / 28; s.oval(224 + 205 * math.cos(t), 224 + 205 * math.sin(t), 12, 12, (255, 226, 150), 1.0)
    beer(s, 224, 184, 116, em=.8); s.write("serif", "BAZI", 92, 194, 264, 74, (150, 34, 28), .7, .04, fit=False); arc_text(s, "hum", "BIERBRASSERIE", 224, 224, 126, 30, IN, .2, mid=math.pi / 2); [s.rect(149 + 50 * k, 284, 50, 10, c, .8) for k, c in enumerate((IN, (250, 200, 40), (214, 40, 44)))]
    s.use("OPENV", (22, 20, 28), .0); frame_rect(s, 12, 10, 104, 300, 6, (70, 120, 255), 1.0); [s.write("round", c, 38, 28 + 68 * k, 52, 58, (255, 110, 40), 1.0) for k, c in enumerate("OPEN")]; s.use("EXIT", (190, 196, 200)); [s.rect(6, 6 + 11 * k, 116, 5, (90, 96, 102)) for k in range(5)]
    s.use("BAZID", (196, 200, 200), .28); A_ = (128, 132, 136)
    for x in (0, 262, 518, 758): s.rect(x, 0, 10, s.ht, A_)
    for y in (0, 196, 326): s.rect(0, y, s.w, 10, A_)
    s.write("serif", "BAZI", 30, 28, 212, 150, (150, 44, 26), .2, .02, fit=False); s.write("serif", "BIERBRASSERIE", 284, 70, 462, 78, (176, 84, 34), .2, fit=False)
    beer(s, 130, 286, 72); s.write("hum", "BIER", 88, 294, 84, 26, (150, 44, 26)); [s.poly([[(390 + a + 34 * math.cos(t), 262 + b - 20 * math.sin(t) * (1 if math.sin(t) > 0 else .5)) for t in np.linspace(0, 2 * math.pi, 20)]], c) for a, b, c in ((-36, 0, (40, 44, 66)), (6, -12, (56, 60, 86)), (38, 2, (34, 38, 58)), (0, 10, (238, 168, 84)))]; s.write("hum", "MOULES", 322, 294, 140, 26, (150, 44, 26))
    [s.line(620 + 9 * k, 250, 612 + 11 * k, 214 + 7 * (k % 3), 8, (240, 190, 70)) for k in range(5)]; s.poly([[(606, 244), (668, 244), (656, 286), (618, 286)]], (206, 48, 40)); s.write("hum", "FRITES", 580, 294, 118, 26, (150, 44, 26))
    s.use("CUTBL", (22, 22, 26)); frame_rect(s, 8, 8, 240, 320, 4, (150, 150, 156), .1); s.write("serif", "HAWTHORNE", 24, 40, 208, 34, WH, .3, fit=False); s.write("serif", "CUTLERY", 24, 84, 208, 48, WH, .3, fit=False); s.poly([[(40, 212), (160, 168), (206, 190), (150, 216), (44, 226)]], (206, 210, 216), .2); s.poly([[(150, 196), (232, 222), (224, 246), (146, 218)]], (110, 60, 36)); s.write("narrow", "KNIVES  ·  SHARPENING", 30, 268, 196, 24, WH, .3)
    # the two menu frames, and the string of banners and little boards beside Cubo's door
    s.use("CMENU", IN)
    for k in (0, 1): x = 12 + 154 * k; s.rect(x, 12, 142, 312, (236, 240, 240), .22); s.write("chalk", ("COMIDA", "BEBIDAS")[k], x + 16, 20, 110, 24, (150, 40, 30)); lines(s, x + 12, 56, 118, 20, 13, (70, 76, 84), 7 + k, t=3)
    s.use("CHANG", (186, 48, 28))
    for k, (w, c) in enumerate((("PATIO", (206, 54, 66)), ("BRUNCH", (30, 124, 74)), ("TAKE OUT", (44, 84, 170)), ("BEER & WINE", (190, 44, 74)), ("CATERING", (46, 52, 140)))): s.rect(4, 4 + 66 * k, 148, 64, c, .12); s.rect(4, 4 + 66 * k, 148, 3, mulb(c, .6)); s.write("serif", w, 14, 20 + 66 * k, 128, 32, WH, .2, fit=False)
    for k, w in enumerate(("CUBANO", "LECHON", "MADUROS", "YUCA", "MOJO", "CAFE CUBANO")): s.rect(190, 20 + 52 * k, 112, 34, (66, 44, 34)); s.rect(190, 20 + 52 * k, 112, 3, (110, 76, 56)); s.write("chalk", w, 198, 28 + 52 * k, 96, 18, (238, 216, 160), .15)
    s.use("HTG", (236, 240, 244), .7); frame_rect(s, 0, 0, 128, 336, 7, IN); s.write("narrow", "HERE", 14, 18, 40, 240, (40, 70, 150), .6, .04, False, True); s.write("narrow", "TO GO", 70, 18, 44, 240, (206, 40, 40), .6, .04, False, True); s.write("narrow", "PICK UP", 16, 276, 96, 36, (206, 40, 40), .6)
    # the Bristol double-decker: nose, then its door side
    R_ = (204, 36, 50); DK = (26, 30, 36); s.use("BUSF", R_); w = s.w; s.A[:] *= tone_s(s, .10, 71)[..., None]; s.rr(120, 26, 150, 86, 8, IN); s.write("narrow", "SPECIAL", 130, 44, 130, 48, (206, 210, 210), .25); s.rr(286, 26, 62, 58, 8, IN); s.write("narrow", "06", 296, 36, 42, 38, (206, 210, 210), .25); s.rr(122, 122, 150, 34, 6, IN); s.write("narrow", "BOSCOMBE", 130, 128, 134, 20, (200, 204, 204), .2); s.rr(286, 94, 62, 60, 8, (120, 160, 150))
    s.rr(40, 186, 336, 176, 26, IN); s.rr(48, 194, 156, 160, 20, (70, 90, 104), .05); s.rr(212, 194, 156, 160, 20, (78, 98, 110), .05); [s.poly([[(a, 196), (a + 40, 196), (a - 20, 352), (a - 60, 352)]], (128, 150, 162), .05) for a in (150, 300)]; s.rect(50, 320, 316, 34, (30, 32, 36)); s.line(150, 352, 90, 300, 4, IN); s.line(310, 352, 250, 300, 4, IN); s.rect(0, 372, w, 5, (140, 18, 30)); s.rr(184, 384, 52, 10, 4, IN)
    for x in (104, 314): [(s.oval(x + a, y, 24, 24, IN), s.oval(x + a, y, 20, 20, (214, 224, 226), .35), s.oval(x + a - 4, y - 4, 8, 8, (250, 252, 250), .5)) for a, y in ((0, 426), (-12 if x < 200 else 12, 488))]; s.rr(x - 50 if x < 200 else x + 30, 410, 20, 34, 4, (236, 130, 40), .15)
    s.rr(154, 408, 108, 52, 8, (176, 24, 38)); s.write("round", "THE TOV", 162, 414, 92, 18, WH, .25); s.write("round", "BUS", 176, 436, 64, 18, WH, .25); s.rect(0, 524, w, 20, (120, 16, 28)); s.rr(160, 486, 96, 24, 4, (190, 176, 130))
    s.use("BUSS", R_); px = s.w / 9.26; s.A[:] *= tone_s(s, .12, 72)[..., None]; X = lambda u: u * px; Y = lambda v: s.ht * (1 - v / 3.24)
    for u in (1.66, 2.95, 4.25, 5.55, 6.85, 8.1): s.line(X(u), 0, X(u), s.ht, 2, (150, 22, 34)); [s.oval(X(u) + 7, 14 + 30 * k, 1.8, 1.8, (236, 120, 120)) for k in range(18)]
    s.rect(0, Y(2.05), s.w, 4, (150, 22, 34)); s.rect(0, 0, s.w, 7, (150, 22, 34)); s.write("serif", "SHAMROCK", X(.35), Y(2.95), X(1.35), 46, (214, 156, 100), fit=False)
    for _ in range(46): x, y = g.uniform(0, s.w), g.uniform(20, s.ht - 30); s.oval(x, y, g.uniform(2, 13), g.uniform(2, 7), g.choice(((228, 206, 170), (236, 160, 150), (150, 24, 36))))
    s.rect(X(.30), Y(2.02), X(1.22), s.ht, (150, 116, 62)); [(s.rr(X(u), Y(1.90), X(.46), X(1.45), 10, DK, .0), s.rr(X(u) + 6, Y(1.90) + 6, X(.46) - 12, X(1.45) - 12, 8, c, .12)) for u, c in ((.38, (110, 92, 60)), (.94, (150, 80, 130)))]; s.rect(X(1.0), Y(1.5), 44, 60, WH)
    for v, t in ((2.55, "COLUMBIA ROAD"), (2.28, "VIA RICHMOND")): s.rr(X(1.98), Y(v), X(.92), X(.21), 8, IN); s.write("narrow", t, X(2.03), Y(v) + 7, X(.82), X(.21) - 14, (206, 220, 214), .2, fit=False)
    for a, b in ((1.90, 2.95), (3.05, 3.92), (4.02, 4.66), (6.62, 7.55), (7.68, 8.6)): s.rr(X(a), Y(1.92), X(b - a), X(.86), 20, IN); s.rr(X(a) + 7, Y(1.92) + 7, X(b - a) - 14, X(.86) - 14, 15, (74, 92, 100), .0); s.rect(X(a) + 9, Y(1.30), X(b - a) - 18, X(.20), (196, 142, 84), .25); s.poly([[(X(a) + 30, Y(1.86)), (X(a) + 62, Y(1.86)), (X(a) + 34, Y(1.14)), (X(a) + 10, Y(1.20))]], (150, 170, 176), .1)
    s.oval(X(1.75), Y(.88), 15, 15, WH); s.oval(X(1.75), Y(.88), 6, 6, (206, 60, 50)); s.rr(X(2.0), Y(.90), 20, 22, 5, (240, 150, 40), .2)
    for u in (2.31, 7.26): s.oval(X(u), s.ht + 8, X(.62), X(.66), (16, 16, 18)); s.oval(X(u), s.ht + 8, X(.50), X(.53), (32, 32, 36))
    for k, (u, v) in enumerate(((3.2, .62), (4.2, .66), (5.1, .50), (8.1, .7))): [s.line(X(u) + 16 * i, Y(v) + 14 * math.sin(i * 2.1 + k), X(u) + 16 * i + 14, Y(v) + 14 * math.sin(i * 2.1 + 2 + k), 2.5, (236, 196, 196)) for i in range(7)]
    s.use("TOV", (84, 62, 140), .25); frame_rect(s, 0, 0, 128, 128, 5, IN); s.write("serif", "TOV", 16, 30, 96, 66, (238, 196, 60), .5, fit=False)
    # boards on the pavement and papers in the windows
    for r, bg, c, t in (("AFCUBO", (34, 30, 30), (250, 206, 90), ("EL", "CUBO", "DE CUBA", "OPEN", "PATIO")), ("AFBAZI", (28, 30, 30), (244, 232, 206), ("BAZI", "BIER", "MOULES", "FRITES", "HAPPY HOUR")), ("AFKMD", (20, 24, 40), (232, 234, 240), ("RICE + BBQ PORK", "NOODLE SOUP", "DUMPLINGS", "CRISPY PORK", "KHAO MOO DANG"))):
        s.use(r, bg, .0); frame_rect(s, 0, 0, s.w, s.ht, 8, (110, 76, 48) if r != "AFKMD" else IN); [s.write("narrow" if r == "AFKMD" else "chalk", q, 20, 22 + 46 * k, s.w - 40, 34, c if k % 2 == 0 or r == "AFKMD" else (120, 206, 190), .15) for k, q in enumerate(t)]; s.line(40, 276, 184, 276, 7, c, .15); s.poly([[(24, 276), (54, 256), (54, 296)]] if r != "AFBAZI" else [[(200, 276), (170, 256), (170, 296)]], c, .15)
    s.use("BOOKWIN", (30, 34, 40)); frame_rect(s, 34, 30, 252, 86, 5, (200, 206, 210), .3); s.write("mono", "BOOKS", 50, 44, 220, 58, (236, 240, 244), .9, fit=False); s.write("serif", "Backstory", 60, 138, 200, 42, (244, 190, 80), .6); s.write("serif", "books & yarn", 70, 186, 180, 28, (244, 190, 80), .6)
    for k in range(13): h = g.randint(40, 78); s.rect(14 + 23 * k, 312 - h, 20, h, g.choice(((60, 110, 160), (190, 70, 60), (220, 200, 160), (70, 130, 100), (210, 150, 70))), .25)
    s.use("BLVINT", (196, 214, 206)); frame_rect(s, 6, 6, 308, 148, 4, (40, 70, 66)); s.write("script", "Vintage", 30, 22, 260, 84, (150, 44, 52), .15); s.write("hum", "3202 HAWTHORNE", 60, 118, 200, 20, (40, 70, 66)); s.use("BL3210", (38, 66, 72)); frame_rect(s, 6, 6, 308, 148, 4, (232, 206, 150)); s.write("serif", "3210", 60, 24, 200, 82, (240, 226, 190), .25); s.write("hum", "SE HAWTHORNE BLVD", 50, 120, 220, 18, (240, 226, 190), .2)
    for r, c, t in (("CART1", (70, 184, 74), "ORDER HERE"), ("CART2", (236, 234, 226), "FOOD CART")):
        s.use(r, c, .04); s.A[:] *= tone_s(s, .10, 73)[..., None]; W, H = s.w, s.ht; [s.rect(W * k / 9, 0, 2, H, mulb(c, .8)) for k in range(1, 9)]; s.rect(W * .28, H * .20, W * .44, H * .42, IN); s.rect(W * .29, H * .22, W * .42, H * .38, (196, 140, 76), .55); [s.rect(W * (.31 + .065 * k), H * .46, W * .04, H * .13, q, .4) for k, q in enumerate(((206, 210, 210), (150, 60, 50), (206, 210, 210), (90, 130, 90), (226, 190, 90), (120, 90, 70)))]; s.rect(W * .29, H * .28, W * .42, 4, (90, 70, 50)); s.write("round", t, W * .30, H * .05, W * .40, H * .12, WH if r == "CART1" else (170, 50, 44), .3)
        s.rect(W * .77, H * .20, W * .14, H * .46, (34, 34, 36)); lines(s, W * .78, H * .26, W * .12, 9, H * .042, (236, 226, 200), 74, .2, 3); s.rect(W * .07, H * .16, W * .13, H * .84, mulb(c, .82)); s.rect(W * .085, H * .22, W * .10, H * .28, (70, 90, 96)); s.rect(0, H * .94, W, H * .06, (60, 62, 64))
    for r in ("VALCUT", "VALGRN"): s.use(r, (20, 58, 46)); s.rect(0, 56, s.w, 3, (60, 110, 92)); s.rect(0, 0, s.w, 3, (12, 36, 30))
    s.use("VALCUT"); s.write("hum", "HAWTHORNE CUTLERY", 196, 12, 500, 36, WH, .25, fit=False)
    s.use("AMERI", (240, 238, 232), .15); s.write("hum", "AMERICAN", 20, 10, 408, 44, (206, 30, 40), .2, .03, fit=False); s.use("KMENU", (240, 240, 236), .3); [lines(s, 10 + 62 * c, 10, 52, 11, 10, (90, 90, 96), 80 + c, t=3) for c in range(3)]
    s.use("PLAID", (226, 228, 232), .03); [s.rect(16 * k, 0, 8, 128, (126, 134, 164)) for k in range(8)]; A_ = s.A.copy(); [s.A.__setitem__(slice(16 * k, 16 * k + 8), A_[16 * k:16 * k + 8] * (.60, .62, .72)) for k in range(8)]
    s.use("POSTER", (236, 226, 200), .10); s.rect(0, 0, 128, 128, (206, 84, 54), .1); s.oval(64, 64, 42, 42, (250, 214, 110), .15); s.rect(128, 0, 128, 128, (50, 92, 112), .1); s.write("impact", "LIVE", 142, 22, 100, 50, WH, .15); lines(s, 142, 84, 100, 3, 12, WH, 81, t=5); lines(s, 14, 150, 100, 7, 13, (60, 60, 70), 82, t=5); s.rect(128, 128, 128, 128, (232, 190, 70), .1); s.poly([star(192, 192, 46)], (170, 44, 50), .1)
    s.use("TAPLIST", (26, 28, 28)); frame_rect(s, 0, 0, 256, 256, 9, (120, 80, 48)); s.write("chalk", "ON TAP", 50, 18, 156, 34, (250, 208, 100), .3); [(s.write("chalk", q, 24, 62 + 30 * k, 130, 20, WH, .2, fit=True), s.write("chalk", "%d.5" % (6 + k % 4), 196, 62 + 30 * k, 36, 18, (150, 214, 196), .2)) for k, q in enumerate(("TRIPEL", "DUBBEL", "SAISON", "LAMBIC", "WITBIER", "QUAD"))]
    for n, i in SWATCH.items(): c = dict(white=(255, 250, 240), warm=(255, 206, 130), red=(226, 36, 40), amber=(255, 170, 70), ink=(20, 20, 22), green=(70, 230, 140), blue=(60, 130, 255), gold=(252, 206, 40))[n]; s.a[SW_Y:SW_Y + 64, 64 * i:64 * i + 64] = np.array(c) / 255; s.e[SW_Y:SW_Y + 64, 64 * i:64 * i + 64] = np.array(c) / 255 * (1.0 if n not in ("ink", "red", "gold") else .0 if n == "ink" else .25)
    return s.a, *finish(s, 1.0), np.clip(s.e, 0, 1)


def mulb(c, k): return tuple(min(255, q * k) for q in c)


def tone_s(s, k, seed): return 1 + k * (noise(s.ht, s.w, 1, s.w / s.ht, 1.2, .5, seed=seed) - .5) * 2


# ------------------------------------------------------------------------------------------------ cutouts: the height channel is the alpha
def tex_cutouts():
    s = Sheet(CREG); s.h[:] = 0; s.a[:] = .12; g = random.Random(8); WH, IN, GR = (244, 244, 240), (22, 22, 26), (64, 104, 48)
    for r, a, b, n in (("AWNH", (26, 56, 44), (96, 122, 104), 28), ("AWNB", (20, 66, 50), (206, 214, 200), 13)):                                                  # old striped canvas
        s.use(r, a); s.H[:] = 1; p = s.w / n; [s.rect(p * (k + .38), 0, p * (.16 if n > 20 else .5), s.ht, b) for k in range(n)]; s.A[:] = np.clip(s.A * tone_s(s, .22, 90)[..., None] * np.linspace(1.08, .80, s.ht)[:, None, None], 0, 1)
    s.use("BOOKS", IN); s.H[:] = 0
    for k, c in enumerate("BOOKS"): s.write("mono", c, 18 + 150 * k, 14, 128, 196, IN, fit=False, z=1)
    s.use("BOOKSV", (230, 228, 220)); s.H[:] = 1; frame_rect(s, 0, 0, s.w, s.ht, 6, IN); [s.write("mono", c, 26, 24 + 96 * k, 76, 80, IN, fit=False) for k, c in enumerate("BOOKS")]
    s.use("CUTW", WH); s.H[:] = 0; s.write("serif", "HAWTHORNE CUTLERY & GIFTS", 8, 20, 368, 46, WH, .25, fit=False, z=1); s.write("hum", "KNIVES · SWORDS · RAZORS", 50, 88, 284, 24, WH, .2, fit=False, z=1); s.use("KNIFE", IN); s.H[:] = 1; s.write("serif", "KNIFE SHARPENING", 14, 24, 356, 48, WH, .4, fit=False)
    s.use("ADA", (34, 84, 176)); s.H[:] = 1; s.oval(32, 13, 5, 5, WH); s.line(31, 20, 31, 36, 6, WH); s.line(31, 36, 44, 36, 5, WH); s.line(44, 36, 49, 50, 5, WH); [s.line(29 + 14 * math.cos(t), 42 + 14 * math.sin(t), 29 + 14 * math.cos(t + .3), 42 + 14 * math.sin(t + .3), 4, WH) for t in np.arange(.2, 4.2, .25)]
    for r, c in (("N3106", (250, 240, 214)), ("N3208", (236, 226, 190)), ("N1522", (244, 244, 240))): s.use(r, c); s.H[:] = 0; s.write("serif", r[1:], 10, 14, 236, 100, c, .35, fit=False, z=1)
    # palm fan: stiff folded blades spreading from the leaf stalk, drooping at the tips
    s.use("PALM", (70, 100, 48)); s.H[:] = 0
    for k in range(25):
        t = math.radians(-172 + 164 * k / 24); L = 300 + 190 * (1 - abs(k - 12) / 12) * .9; L = min(L, 250 / max(abs(math.cos(t)), .02)); x0, y0 = 256, 500; w = 15; c = tuple(int(q * g.uniform(.75, 1.25)) for q in (74, 108, 52)); d = (math.cos(t), math.sin(t)); n = (-d[1], d[0]); e = lambda a, b: (x0 + d[0] * a + n[0] * b, y0 + d[1] * a + n[1] * b)
        s.poly([[e(0, -3), e(L * .45, -w), e(L * .80, -w * .5), e(L, 0), e(L * .80, w * .5), e(L * .45, w), e(0, 3)]], c, h=1); s.line(*e(20, 0), *e(L * .92, 0), 2.5, tuple(int(q * 1.45) for q in c))
    s.use("BULBS", (40, 36, 30)); s.H[:] = 0; s.rect(0, 2, 640, 6, (30, 30, 32), z=1); p = 640 / 12
    for k in range(12): x = p * (k + .5); s.rect(x - 3, 4, 6, 20, (30, 30, 32), z=1); s.oval(x, 40, 7, 20, (255, 196, 96), 1.0, 1); s.oval(x, 40, 4, 12, (255, 240, 200), 1.0)
    s.use("MUDWIN", WH); s.H[:] = 0; s.write("hum", "HEALTHY FOOD", 20, 30, 600, 74, WH, .25, fit=False, z=1); s.write("script", "for dogs & cats", 90, 124, 460, 96, WH, .25, fit=False, z=1)
    for i, (c, lo, hi, n, el) in enumerate((((74, 112, 52), 34, 60, 330, .46), ((112, 138, 66), 30, 52, 300, .46), ((150, 58, 62), 30, 50, 300, .5), ((66, 104, 50), 60, 130, 120, .16))):
        s.use(f"LEAF{i}", tuple(q * .7 for q in c)); s.H[:] = 0                                  # shrubs; the last one is a rosette of blades for the pots
        for k in range(n):
            if i < 3: r, t = 226 * g.random() ** .55, g.uniform(0, 2 * math.pi); x, y = 256 + r * math.cos(t), 280 + r * .94 * math.sin(t); a = g.uniform(0, 6.28)
            else: a = g.uniform(-math.pi + .1, -.1); q = g.uniform(.3, 1) * 190; x, y = 256 + q * math.cos(a), 480 + q * 1.5 * math.sin(a)
            L = g.uniform(lo, hi) * (.6 if i < 3 else 1); leaf_shape(s, x, y, L, L * el, a, tuple(min(255, q * g.uniform(.62, 1.30)) for q in c))
        if i < 3: [s.line(256, 511, 256 + g.uniform(-90, 90), 340, 5, (70, 52, 38)) for _ in range(5)]; s.H[440:512, 240:272] = 1
    s.use("KMDW", WH); s.H[:] = 0; s.write("serif", "KHAO MOO DANG", 60, 24, 392, 52, WH, .35, fit=False, z=1); s.write("world", "ข้าวหมูแดง", 30, 92, 452, 150, WH, .35, z=1); s.write("world", "叉 烧 肉 饭", 90, 262, 332, 90, WH, .35, z=1)
    s.use("FLOWER", (70, 100, 48)); s.H[:] = 0
    for k in range(210): x, y = g.uniform(30, 482), 384 - 330 * g.random() ** 1.3; leaf_shape(s, x, y, g.uniform(20, 42), g.uniform(5, 10), g.uniform(-2.6, -.5), tuple(q * g.uniform(.7, 1.3) for q in (78, 116, 54)))
    for k in range(90): x, y = g.uniform(30, 482), 360 - 300 * g.random(); r = g.uniform(7, 15); c = g.choice(((222, 52, 48), (240, 150, 60), (246, 216, 90), (214, 90, 150), (240, 236, 226))); [s.oval(x + r * .7 * math.cos(t), y + r * .7 * math.sin(t), r * .6, r * .6, c, h=1) for t in np.arange(5) * 1.2566]; s.oval(x, y, r * .4, r * .4, (246, 200, 70))
    s.use("BAMBOO", (96, 120, 50)); s.H[:] = 0
    for k in range(15): x = 30 + 32 * k + g.uniform(-8, 8); x1 = x + g.uniform(-40, 40); s.poly([[(x - 3, 384), (x + 3, 384), (x1 + 2, 30), (x1 - 2, 30)]], (132, 140, 66), h=1); [leaf_shape(s, x + (x1 - x) * t + g.uniform(-16, 16), 384 - 350 * t, g.uniform(18, 34), g.uniform(3.5, 6), g.uniform(.2, 2.9), tuple(q * g.uniform(.7, 1.35) for q in (110, 138, 56))) for t in np.linspace(.15, 1, 16)]
    s.use("BIKE", (40, 90, 150)); s.H[:] = 0; FR = (40, 92, 150)

    def bar(a, b, w, c): s.poly([[(a[0] - (b[1] - a[1]) / math.dist(a, b) * w / 2, a[1] + (b[0] - a[0]) / math.dist(a, b) * w / 2), (b[0] - (b[1] - a[1]) / math.dist(a, b) * w / 2, b[1] + (b[0] - a[0]) / math.dist(a, b) * w / 2), (b[0] + (b[1] - a[1]) / math.dist(a, b) * w / 2, b[1] - (b[0] - a[0]) / math.dist(a, b) * w / 2), (a[0] + (b[1] - a[1]) / math.dist(a, b) * w / 2, a[1] - (b[0] - a[0]) / math.dist(a, b) * w / 2)]], c, h=1)
    for x in (110, 400):
        for r, c in ((98, IN), (90, (150, 152, 156))): t = np.linspace(0, 2 * math.pi, 49); s.poly([np.c_[x + r * np.cos(t), 274 + r * np.sin(t)], np.c_[x + (r - 8) * np.cos(t), 274 + (r - 8) * np.sin(t)][::-1]], c, h=1)
        [bar((x, 274), (x + 84 * math.cos(t), 274 + 84 * math.sin(t)), 2.6, (170, 172, 176)) for t in np.arange(12) * math.pi / 6]
    for a, b in (((110, 274), (212, 280)), ((212, 280), (180, 130)), ((180, 148), (350, 138)), ((212, 280), (352, 156)), ((110, 274), (184, 150)), ((400, 274), (344, 104))): bar(a, b, 11, FR)
    bar((150, 118), (214, 118), 15, IN); bar((344, 104), (322, 92), 9, IN); bar((322, 92), (372, 80), 9, IN); s.oval(212, 280, 22, 22, IN, h=1)
    for r, c in (("CANV", (30, 118, 140)), ("CANV2", (34, 128, 150))): s.use(r, c); s.H[:] = 1; s.A[:] = np.clip(s.A * tone_s(s, .10, 91)[..., None] * np.linspace(1.1, .85, 256)[:, None, None], 0, 1); [s.line(a, 256, 128, 0, 3, mulb(c, .7)) for a in (0, 256)]
    s.use("BAZIW", WH); s.H[:] = 0; s.write("serif", "BAZI", 20, 10, 472, 110, (250, 214, 120), .5, fit=False, z=1); s.write("hum", "BIERBRASSERIE · 1522", 30, 138, 452, 36, WH, .35, fit=False, z=1)
    al = np.clip(s.h, 0, 1); return np.dstack([s.a, al]), np.clip(s.e * al[..., None], 0, 1)


# ------------------------------------------------------------------------------------------------ rooms behind the glass
def shelves(s, x, y, w, h, rows, kind, seed, em=.5, back=(96, 70, 48)):
    """A wall of stock. kind: books, pets, knives, vintage, bottles."""
    g = random.Random(seed); s.rect(x, y, w, h, back, em * .7); rh = h / rows; PAL = {"books": ((150, 60, 52), (52, 96, 140), (220, 204, 168), (66, 120, 92), (206, 148, 66), (92, 62, 104), (200, 196, 190)), "pets": ((40, 110, 150), (206, 90, 50), (240, 226, 196), (100, 150, 70), (226, 180, 70), (150, 60, 70)), "vintage": ((196, 80, 60), (60, 120, 130), (226, 190, 110), (120, 80, 120), (220, 214, 200), (70, 90, 70)), "bottles": ((110, 66, 30), (70, 100, 50), (190, 120, 40), (60, 40, 30), (210, 180, 110))}.get(kind, ())
    for r in range(rows):
        b = y + rh * (r + 1) - 4; a = x + 4
        while a < x + w - 8 and PAL:
            c = g.choice(PAL); k = g.random()
            if kind == "books": q = g.uniform(4, 11); t = rh * g.uniform(.55, .86); s.rect(a, b - t, q, t, c, em); s.rect(a + 1, b - t * .8, q - 2, 3, mulb(c, 1.5), em)
            elif kind == "pets": q = g.uniform(20, 38); t = rh * g.uniform(.6, .85); s.rr(a, b - t, q, t, 4, c, em); s.oval(a + q / 2, b - t * .55, q * .28, t * .18, (246, 240, 226), em); s.rect(a + q * .2, b - t * .26, q * .6, 3, (246, 240, 226), em)
            elif kind == "bottles": q = 11; t = rh * g.uniform(.66, .84); s.rect(a, b - t * .62, q, t * .62, c, em); s.rect(a + 3, b - t, 5, t * .4, c, em); s.rect(a, b - t * .42, q, t * .2, (238, 226, 190), em)
            else: q = g.uniform(14, 40); t = rh * g.uniform(.35, .82); (s.oval(a + q / 2, b - t / 2, q / 2, t / 2, c, em) if k < .4 else s.rect(a, b - t, q, t, c, em)); s.rect(a + q * .2, b - t * .6, q * .5, 2, mulb(c, 1.4), em)
            a += q + g.uniform(1, 5 if kind == "books" else 9)
        s.rect(x, b, w, 5, mulb(back, 1.5), em)
    for q in range(1, max(2, round(w / 260))): s.rect(x + w * q / max(2, round(w / 260)) - 3, y, 6, h, mulb(back, 1.3), em)


def scrawl(s, x, y, w, h, n, seed, em=.4):
    """Guests' names all over the yellow plaster."""
    g = random.Random(seed)
    for _ in range(n):
        a, b = g.uniform(x, x + w - 26), g.uniform(y, y + h); c = g.choice(((60, 52, 44), (60, 52, 44), (60, 52, 44), (196, 70, 50), (60, 130, 130))); p = (a, b)
        for _ in range(g.randint(4, 9)): q = (p[0] + g.uniform(1, 6), b + g.uniform(-5, 5)); s.line(*p, *q, 1.3, c, em); p = q


def figure(s, x, y, h, c, em=.5, skin=(196, 146, 112), hair=(50, 36, 28)):
    """Somebody in the background, seen to the waist or whole."""
    s.oval(x, y - .90 * h, .065 * h, .08 * h, skin, em); s.oval(x, y - .94 * h, .07 * h, .05 * h, hair, em); s.rr(x - .13 * h, y - .81 * h, .26 * h, .42 * h, .06 * h, c, em); s.rect(x - .10 * h, y - .42 * h, .20 * h, .42 * h, mulb(c, .45), em)


def tex_interior():
    al, nr, om = sheet("HB_Interior", inside_band, {"PLANK": 2.0, "FLOORW": 1.6}); s = Sheet(IREG); WH, IN = (240, 236, 224), (28, 26, 26); Yl = (226, 172, 62); Wd = (150, 88, 48)
    # the dining room of Cubo: kitchen hatch left, plank counter and plates right, as in the May 2022 photograph
    s.use("CUBOIN", Yl, .62); s.A[:] *= tone_s(s, .10, 100)[..., None]; s.rect(0, 0, 1024, 34, (112, 36, 26), .4); scrawl(s, 8, 48, 1000, 250, 330, 101)
    s.rect(40, 92, 128, 228, (96, 44, 30), .4); s.rect(50, 102, 108, 218, (62, 48, 40), .35); s.rect(64, 116, 80, 58, (250, 226, 180), .9); figure(s, 104, 300, 176, (34, 36, 40)); s.rect(62, 68, 88, 20, (30, 76, 100), .5); s.write("narrow", "CUBA", 72, 70, 68, 16, WH, .6)
    for x, y, w, h, c in ((196, 92, 52, 76, (196, 150, 90)), (262, 120, 34, 44, WH), (262, 74, 34, 36, (60, 90, 110)), (198, 190, 46, 34, WH)): s.rect(x - 4, y - 4, w + 8, h + 8, IN, .3); s.rect(x, y, w, h, c, .55); s.oval(x + w / 2, y + h / 2, w * .28, h * .26, mulb(c, .55), .5)
    s.rect(316, 60, 420, 260, Wd, .45); s.rect(330, 72, 392, 92, (38, 92, 104), .55); [s.rect(330, y, 392, 7, (186, 116, 66), .55) for y in (98, 130, 160)]
    for k in range(9): [s.oval(352 + 42 * k, 158 - 5 * j, 17, 4, (232, 238, 240), .7) for j in range(3 + k % 4)]
    [s.rect(340 + 62 * k, 78, 48, 20, c, .5) for k, c in enumerate(((190, 196, 200), (150, 160, 164), (200, 206, 208), (110, 130, 140), (190, 196, 200), (130, 140, 146)))]
    s.rect(330, 168, 392, 152, (196, 122, 68), .5); [s.rect(330, 168 + 22 * k, 392, 2, (130, 74, 40), .4) for k in range(7)]; s.write("serif", "I", 452, 196, 14, 50, IN, .1, fit=False); s.write("serif", "CU", 540, 184, 68, 40, IN, .1, fit=False); s.write("serif", "BO", 540, 230, 68, 40, IN, .1, fit=False); [s.oval(492 + a, 214, 12, 12, (214, 60, 56), .5) for a in (-9, 9)]; s.poly([[(473, 218), (511, 218), (492, 246)]], (214, 60, 56), .5)
    s.rect(736, 60, 96, 260, (44, 116, 124), .5); s.rect(748, 84, 72, 236, (190, 226, 230), .7); cuban_flag(s, 856, 58, 150, 78, .6); [(s.rect(x - 4, y - 4, 60, 44, IN, .3), s.rect(x, y, 52, 36, c, .55), s.oval(x + 20, y + 20, 10, 12, mulb(c, .5), .5)) for x, y, c in ((856, 154, (110, 150, 120)), (930, 158, (150, 170, 110)), (856, 212, (206, 190, 150)), (930, 216, (120, 146, 170)))]
    s.write("chalk", "PATIO", 196, 44, 84, 20, WH, .6); s.write("chalk", "BANOS", 612, 66, 80, 22, WH, .6)
    for x in (120, 430, 700, 930): s.oval(x, 30, 26, 14, (255, 226, 160), 1.0)
    # the wall towards 31st: big flag, baseball pictures, hot sauce shelf
    s.use("CUBOW", Yl, .60); s.A[:] *= tone_s(s, .10, 102)[..., None]; s.rect(0, 0, 1024, 30, (112, 36, 26), .4); scrawl(s, 8, 44, 1000, 260, 420, 103); cuban_flag(s, 60, 46, 250, 116, .6)
    for k, (x, y, w, h, c) in enumerate(((350, 56, 110, 84, (96, 140, 120)), (478, 66, 120, 84, (176, 150, 96)), (350, 158, 76, 92, (220, 196, 150)), (444, 166, 104, 76, (110, 150, 90)), (566, 166, 92, 80, (196, 110, 80)), (720, 54, 150, 200, (60, 150, 170)))): s.rect(x - 6, y - 6, w + 12, h + 12, IN if k < 5 else (124, 78, 44), .4); s.rect(x, y, w, h, c, .6); s.rect(x, y + h * .62, w, h * .38, mulb(c, .7), .5); figure(s, x + w * .4, y + h * .95, h * .8, ((206, 60, 50), WH)[k % 2], .5)
    s.rect(50, 250, 620, 12, (110, 62, 36), .4); [(s.rect(70 + 17 * k, 226, 10, 24, c, .6), s.rect(73 + 17 * k, 218, 4, 9, (60, 150, 70), .6)) for k, c in enumerate([(206, 40, 34), (206, 40, 34), (230, 150, 40), (120, 60, 30)] * 5)]; s.rr(440, 204, 60, 46, 6, WH, .7); s.rect(900, 60, 100, 260, (34, 110, 116), .5); s.rect(912, 74, 76, 110, (190, 220, 226), .7)
    # Bazi: taps, shelves of Belgian bottles, chalk board; then its orange dining wall with the red bicycle
    s.use("BAZIBAR", (196, 108, 34), .55); shelves(s, 250, 46, 520, 158, 3, "bottles", 104, .6, (70, 44, 30)); s.rect(250, 208, 520, 112, (44, 34, 30), .3); [(s.rect(330 + 30 * k, 190, 6, 34, (210, 210, 206), .6), s.rr(326 + 30 * k, 164, 14, 30, 5, c, .7)) for k, c in enumerate([(206, 50, 44), (240, 190, 60), IN, (60, 110, 80), WH, (150, 80, 40)] * 2)]
    s.rect(40, 54, 170, 130, IN, .2); frame_rect(s, 40, 54, 170, 130, 6, (130, 84, 48), .5); s.write("chalk", "BELGIAN", 58, 68, 134, 24, (250, 210, 100), .8); s.write("chalk", "BEER LIST", 58, 96, 134, 20, WH, .8); lines(s, 60, 124, 130, 5, 11, WH, 105, .7, 3); [s.rect(820 + 60 * k, 70, 60, 84, c, .6) for k, c in enumerate((IN, (246, 200, 50), (206, 44, 48)))]; figure(s, 560, 320, 190, (40, 42, 48)); figure(s, 700, 320, 180, (130, 44, 40))
    for x in (130, 330, 510, 690, 900): s.oval(x, 26, 22, 12, (255, 220, 150), 1.0); s.rect(x - 1, 0, 2, 18, IN)
    s.use("BAZIDIN", (224, 124, 32), .62); s.A[:] *= (tone_s(s, .08, 106) * (.82 + .3 * np.exp(-((np.arange(320) - 60) / 110.) ** 2))[:, None])[..., None]; s.rect(0, 222, 1024, 98, (214, 132, 56), .5); [s.rect(0, 222 + 24 * k, 1024, 3, (140, 78, 34), .4) for k in range(5)]
    for x in (560, 654): t = np.linspace(0, 2 * math.pi, 41); s.poly([np.c_[x + 36 * np.cos(t), 138 + 36 * np.sin(t)], np.c_[x + 32 * np.cos(t), 138 + 32 * np.sin(t)][::-1]], IN, .1); [s.line(x, 138, x + 33 * math.cos(a), 138 + 33 * math.sin(a), 1, (90, 60, 40), .3) for a in np.arange(12) * .5236]
    for a, b in (((560, 138), (598, 138)), ((598, 138), (586, 92)), ((588, 98), (638, 94)), ((598, 138), (640, 100)), ((560, 138), (588, 98)), ((654, 138), (636, 84)), ((636, 84), (650, 78))): s.line(*a, *b, 5, (196, 40, 34), .5)
    s.line(578, 90, 598, 90, 6, IN); [(s.rect(x - 4, 74, w + 8, 88, IN, .3), s.rect(x, 78, w, 80, c, .55), beer(s, x + w / 2, 150, 60, em=.6)) for x, w, c in ((120, 60, WH), (210, 60, (246, 206, 90)), (330, 90, (206, 196, 170)), (800, 70, WH))]
    for x in (90, 300, 480, 740, 930): s.rect(x - 1, 0, 2, 26, IN); s.oval(x, 38, 11, 14, (255, 240, 200), 1.0)
    s.use("KNIVES", (150, 116, 82), .5); shelves(s, 0, 210, 1024, 110, 2, "vintage", 107, .5); g = random.Random(108)
    for k in range(5):                                  # glass cases of blades
        x = 14 + 204 * k; s.rect(x, 30, 188, 164, (40, 38, 40), .2); frame_rect(s, x, 30, 188, 164, 6, (176, 128, 80), .5)
        for j in range(7): L = g.uniform(70, 150) if k != 2 else 166; y = 50 + 20 * j; s.rect(x + 12, y, L * .34, 7, g.choice(((120, 70, 40), IN, (150, 150, 150))), .4); s.poly([[(x + 12 + L * .34, y - 1), (x + 8 + L, y + 2), (x + 12 + L * .34, y + 8)]], (216, 220, 224), .7)
    s.use("VINTAGE", (206, 190, 166), .5); s.rect(0, 84, 1024, 8, (120, 120, 124), .4); g = random.Random(109)
    for k in range(44): x = 10 + 23 * k; c = g.choice(((196, 80, 60), (60, 110, 130), (226, 180, 90), (110, 70, 110), (226, 220, 206), (60, 80, 60), (200, 120, 140))); h = g.uniform(90, 150); s.poly([[(x + 4, 92), (x + 18, 92), (x + 25, 110), (x + 22, 92 + h), (x, 92 + h), (x - 3, 110)]], c, .5); s.rect(x + 8, 108, 3, h - 22, mulb(c, .75), .45)
    s.rect(0, 246, 1024, 74, (120, 84, 56), .4); [s.rr(14 + 92 * k, 218 + 6 * (k % 2), 70, 30, 6, c, .5) for k, c in enumerate([(150, 90, 50), (60, 90, 100), (190, 70, 60), (210, 190, 150)] * 3) if k < 11]; [s.rect(40 + 250 * k, 16, 150, 46, c, .55) for k, c in enumerate(((60, 120, 130), (206, 100, 60), (226, 190, 100), (120, 90, 130)))]
    s.use("PETS"); shelves(s, 0, 40, 1024, 280, 4, "pets", 110, .6, (176, 160, 130)); s.rect(0, 0, 1024, 40, (40, 62, 90), .4); [s.write("hum", t, 40 + 250 * k, 9, 190, 22, WH, .8) for k, t in enumerate(("DOG", "CAT", "RAW + FROZEN", "TREATS"))]
    s.use("SHELVES"); shelves(s, 0, 0, 1024, 320, 6, "books", 111, .55)
    s.use("NOODLE", (206, 180, 146), .55); s.rect(0, 150, 768, 106, (120, 74, 44), .4); s.rect(210, 46, 330, 92, (56, 46, 42), .4); [s.rect(226 + 50 * k, 52, 4, 30, (190, 190, 190), .5) for k in range(7)]; [s.rr(216 + 50 * k, 80, 26, 50, 8, (176, 60, 34), .6) for k in range(7)]; figure(s, 300, 232, 140, WH); figure(s, 460, 232, 134, (40, 42, 46)); s.rect(24, 30, 150, 100, WH, .7); lines(s, 34, 42, 130, 7, 12, (150, 40, 40), 112, .5); s.rect(590, 30, 150, 100, (196, 44, 40), .6); s.write("world", "叉烧", 606, 44, 118, 72, (250, 226, 170), .8); [s.oval(x, 20, 20, 10, (255, 226, 170), 1.0) for x in (120, 384, 650)]
    s.use("BUSIN", (74, 50, 40), .2); [s.rr(14 + 84 * k, 110, 66, 130, 12, (150, 44, 50), .35) for k in range(6)]; s.rect(0, 30, 512, 6, (255, 210, 140), .8); [s.oval(50 + 84 * k, 60, 12, 12, (255, 206, 120), 1.0) for k in range(6)]
    for k, (w, c) in enumerate((((206, 168, 110), (236, 214, 170)), ((190, 140, 90), (226, 220, 210)), ((120, 98, 78), (170, 158, 140)))):               # house and cart windows
        s.use(f"WIN{k}", w, (.55, .45, .18)[k]); s.A[:] *= (.7 + .5 * np.exp(-(((np.mgrid[0:256, 0:256][1] - 150) / 90.) ** 2 + ((np.mgrid[0:256, 0:256][0] - 90) / 80.) ** 2)))[..., None]
        if k == 0: [s.rect(0, 10 * j, 256, 6, c, .5) for j in range(11)]
        else: [s.poly([[(a, 0), (a + 34, 0), (a + (26 if a < 128 else 44), 256), (a - (0 if a < 128 else -12), 256)]], mulb(c, 1 - .08 * (j % 2)), (.4, .12)[k - 1]) for j, a in enumerate((0, 26, 188, 216))]
        if k != 2: s.rect(150, 150, 50, 106, mulb(w, .5), .2); s.oval(174, 128, 26, 20, (255, 236, 190), 1.0)
    al[512:], nr2, om2 = np.clip(s.a[512:], .004, 1), *finish(s, .6); nr[512:], om[512:] = nr2[512:], om2[512:]; em = np.clip(s.e, 0, 1); em[:512] = al[:512] * .22; return al, nr, om, em


def textures():
    return {"HB_Facade": sheet("HB_Facade", facade_band, {"STUCCO": 1.1, "CMU": 1.6, "LAP": 1.5, "SHAKE": 1.6, "VBOARD": 1.6, "ROLLUP": 1.5, "PAINT": .4, "STEEL": .5, "METAL": .6}), "HB_RoofGround": sheet("HB_RoofGround", ground_band, {"CORR": 2.0, "POLY": 1.6, "SHINGLE": 1.6, "FLAG": 1.4}),
            "HB_Mural": tex_mural(), "HB_Interior": tex_interior(), "HB_Signage": tex_signage(), "HB_DecalCutouts": tex_cutouts()}


# ------------------------------------------------------------------------------------------------ Blender side
def load_img(tmp, name, a, data):
    """Write the PNG to disk, load it, reload it from disk, then pack: generated buffers can embed black in 5.3."""
    p = tmp / f"{name}.png"; write_png(p, a); im = bpy.data.images.load(str(p)); im.name = name; im.colorspace_settings.name = "Non-Color" if data else "sRGB"; im.reload(); im.pack(); return im


CUTOUT, CUTOFF = "HB_DecalCutouts", .45
GLASS = {"HB_GlassClear": ((.050, .060, .062), .18, .05), "HB_GlassTint": ((.030, .038, .046), .48, .06)}                                                                # colour, opacity, roughness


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
        if emi is not None: L(node(load_img(tmp, name + "_emission", emi, False)).outputs["Color"], bs.inputs["Emission Color"]); bs.inputs["Emission Strength"].default_value = {"HB_Signage": 1.7, "HB_Interior": 1.1}.get(name, 1.3)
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
    root = bpy.data.objects.new("HawCuboBazi_Markers", None); sc.objects.link(root)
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
KINDS = {"BOX": 60, "FLOOR": 30, "PROP": 40, "POLE": 20}
SHELL_CUTS = [                                          # (survey footprint, x, z, width, depth): one Rect2 per building volume, kept apart because the yards between them are real
    ("1S1E01CA-4800-B2", -883.40, -148.30, 13.25, 15.85), ("1S1E01CA-4800-B3", -853.75, -148.60, 20.90, 31.20), ("1S1E01CA-4800-B3", -853.85, -117.75, 7.40, 8.05), ("1S1E01CA-4800-B3", -861.00, -113.00, 7.30, 10.90), ("1S1E01CA-4800-B1", -833.25, -148.55, 10.40, 31.15),
    ("1S1E01CA-3400-B1", -805.40, -148.85, 35.60, 31.45), ("1S1E01CA-3400-B1", -770.30, -145.75, 11.95, 15.70), ("1S1E01CA-3400-B1", -800.40, -118.30, 14.60, 19.90),
    ("1S1E01BD-21400-B1", -848.00, -190.35, 10.80, 20.20), ("1S1E01BD-21300-B1", -834.45, -193.20, 14.60, 22.75), ("1S1E01BD-21200-B1", -792.70, -186.00, 18.45, 8.65)]
DOORS = [("El Cubo de Cuba", CN, 9.50, FC, 2.6), ("Mud Bay", MN, 13.05, FM, 3.0), ("1505 corner shop", PN, 4.27, FP, 2.6), *((f"Hawthorne Building {n}", HN, a + H_LW + .34 * H_RD + .60, f, 2.6) for n, (a, _), f in zip((3210, 3208, 3206, 3204, 3202), H_BAY, H_FL)),
         ("Bazi", HWW, B_FRONT[0] + 1.15 + .34 * .70 + .60, FB, 1.9), ("Backstory Books", face("s", *BK), 180.5 / 49.5, FBK, 2.2), ("Khao Moo Dang", face("s", *KM), 2.78, FK, 2.2)]           # name, wall, u, floor, how far in
WALKS = (((-886.4, -150.55), (-823.3, -150.55)), ((-807.9, -150.55), (-758.6, -150.55)), ((-886.45, -148.0), (-886.45, -131.2)), ((-808.2, -149.0), (-808.2, -106.0)), ((-847.9, -168.2), (-820.0, -168.2)), ((-804.8, -168.2), (-774.6, -168.2)))


def check_geometry():
    """Everything that can be proved without Blender. Returns the triangle count."""
    tris, stats, mats = 0, {}, {}; lo, hi = np.full(3, 1e9), np.full(3, -1e9)
    for m, regs in (("HB_Interior", IREG), ("HB_Mural", MREG), ("HB_Signage", SREG), ("HB_DecalCutouts", CREG)):                                                    # pictures must not overlap each other
        seen = np.zeros((N // 16, N // 16), int)
        for n, (x, y, w, h) in regs.items(): assert not any(q % 16 for q in (x, y, w, h)) and x + w <= N and y + h <= (SW_Y if m == "HB_Signage" else N) and (m != "HB_Interior" or y >= 512), n; seen[y // 16:(y + h) // 16, x // 16:(x + w) // 16] += 1
        assert seen.max() == 1, f"{m} pictures overlap"
    for (o, m), b in BUCKETS.items():
        v = np.array(b.v); assert np.isfinite(v).all() and np.isfinite(np.array(b.uv)).all(), (o, m); assert len(b.v) == len(b.uv) == len(b.c) and len(b.f) == len(b.s), (o, m)
        t = sum(len(f) - 2 for f in b.f); tris += t; stats[o] = stats.get(o, 0) + t; mats[m] = mats.get(m, 0) + t; lo, hi = np.minimum(lo, v.min(0)), np.maximum(hi, v.max(0)); assert min(np.linalg.norm(normal([v[i] for i in f])) for f in b.f) > 1e-7, (o, m, "degenerate face"); vv = np.array(b.uv)[:, 1]; assert vv.min() >= 0 and vv.max() <= 1, (o, m, "v leaves the sheet")
    print(f"lowest grade {DEM_MIN:.2f}, foundations to {Y_SKIRT:.2f}; floors: Cubo {FC:.2f}, Mud Bay {FM:.2f}, 1505 {FP:.2f}, Hawthorne {H_FL}, Bazi {FB:.2f}, Books {FBK:.2f}, Khao Moo Dang {FK:.2f}"); print("triangles", stats, "total", tris); print("by material", mats)
    kinds = {k: sum(m[0].startswith(k + "_") for m in MARK) for k in KINDS}; print("markers", len(MARK), kinds); print("bounds", lo.round(3), hi.round(3)); print("shell_cuts:"); [print(f"  Rect2({x:.2f}, {z:.2f}, {w:.2f}, {d:.2f})  {i}") for i, x, z, w, d in SHELL_CUTS]
    assert set(stats) == set(OBJECTS) and set(mats) == set(MATS), (stats, mats); check_bounds(lo, hi); assert MIN_TRIS <= tris <= MAX_TRIS, f"{tris} triangles"; assert sum(kinds.values()) == len(MARK) and all(kinds[k] >= v for k, v in KINDS.items()); check_markers(); check_shell_cuts(); return tris


def check_bounds(lo, hi):
    """Only overhangs and things that stand on the walks may reach past the surveyed walls."""
    for got, a, b, what in ((lo[0], CU[0] - 4.2, CU[0] - .5, "west"), (hi[0], -758.48, -757.9, "east"), (lo[2], -193.6, -193.0, "north"), (hi[2], -98.6, -98.0, "south"), (lo[1], Y_SKIRT - .01, Y_SKIRT + .01, "foundation"), (hi[1], 55.0, 57.5, "top")): assert a - .01 <= got <= b + .01, f"{what}: {got:.3f} outside {a:.3f} .. {b:.3f}"
    for i, R in RINGS.items(): assert dem_min(R) - Y_SKIRT >= 1.20 - 1e-6, (i, "foundation too shallow")
    for (x0, x1, z0, z1), f in (((CU[0], CU[1], CU[2], CU_IZ), FC), ((MB[0], MB[1], MB[2], MB[2] + 7.5), FM), ((PB[0], PB[1], PB[2], PB[2] + 6), FP), ((HW[0], HW[0] + 7.6, HW[3] - 9, HW[3]), FB), ((BK[0], BK[1], BK[2], BK[3]), FBK), ((KM[0], KM[1], KM[3] - 6.2, KM[3]), FK), (LOT, FL)):
        assert max(dem(x, z) for x in np.linspace(x0, x1, 12) for z in np.linspace(z0, z1, 12)) < f - .005, (f, "terrain breaks through a floor")


def check_markers():
    """Every collider is a right-handed, unsheared box with real size, and every way in is level and clear."""
    for n, p, R, s in MARK: assert np.allclose(R.T @ R, np.eye(3), atol=1e-6) and np.linalg.det(R) > .999 and min(s) > .01, n

    def ground(x, z, f):                                # highest walkable surface below head height
        best = -1e9
        for n, p, R, s in MARK:
            if n.startswith("FLOOR"):
                up = R[:, 1]; q = V(x, f + .8, z); y = q[1] - ((q - np.array(p)) @ up - s[1] / 2) / up[1]; l = np.abs(R.T @ (V(x, y, z) - np.array(p))) - np.array(s) / 2
                if y < f + .5 and max(l) < 1e-3: best = max(best, y)
        return best
    hits = lambda x, y, z, r, kinds: [n for n, p, R, s in MARK if n.startswith(kinds) and (lambda l: l[0] < r and l[1] < .6 and l[2] < r)(np.abs(R.T @ (V(x, y + 1.0, z) - np.array(p))) - np.array(s) / 2)]
    for name, w, u, f, deep in DOORS:                   # a walker 1.7 m tall going straight in from the sidewalk
        last = None
        for d in np.linspace(1.4, -deep, 90):
            x, z = w.xz(u, d); y = max(ground(x, z, f), walk(x, z) if d > 0 else -1e9); assert y > -1e8, f"{name}: no floor {d:.2f} m out"; assert last is None or abs(y - last) < .09, f"{name}: step of {y - last:.3f} m, {d:.2f} m out"; last = y; b = hits(x, y, z, .25, ("BOX_", "PROP_")); assert not b, f"{b} blocks {name}, {d:.2f} m out"
        assert abs(last - f) < .03, f"{name}: ends {last - f:+.3f} m off the floor"
    for a, b in WALKS:                                  # the public walks stay open from end to end
        for t in np.linspace(0, 1, round(math.dist(a, b) / .2)): x, z = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t; h = hits(x, walk(x, z), z, .28, ("BOX_", "PROP_", "POLE_")); assert not h, f"{[m for m in MARK if m[0] in h]} blocks the sidewalk at {x:.1f}, {z:.1f}"
    print(f"{len(DOORS)} entrances walked, {len(WALKS)} sidewalk runs clear")


def check_shell_cuts():
    """The rectangles of each footprint cover it completely and keep clear of every other surveyed building."""
    def inside(R, x, z):
        c = False
        for (a, b), (e, f) in zip(R, R[1:] + R[:1]):
            if (b > z) != (f > z) and x < a + (z - b) / (f - b) * (e - a): c = not c
        return c
    for i, R in RINGS.items():
        cuts = [q[1:] for q in SHELL_CUTS if q[0] == i]; xs, zs = zip(*R); hit = lambda x, z: any(a < x < a + w and b < z < b + d for a, b, w, d in cuts)
        bad = [(x, z) for x in np.arange(min(xs), max(xs), .25) for z in np.arange(min(zs), max(zs), .25) if inside(R, x, z) and not hit(x, z)] + [p for p in R if not hit(*p)]; assert not bad, (i, "is not covered at", bad[:3], len(bad))
        for o, ring in OTHERS: assert not any(hit(a + (c - a) * t, b + (e - b) * t) for (a, b), (c, e) in zip(ring, ring[1:] + ring[:1]) for t in np.linspace(0, 1, 41)), f"a shell_cut of {i} reaches {o}"


def verify_glb(path):
    data = path.read_bytes(); n = struct.unpack_from("<I", data, 12)[0]; g = json.loads(data[20:20 + n]); blob = data[28 + n:]; tris, lo, hi = 0, np.full(3, 1e9), np.full(3, -1e9); names = {q["name"]: q for q in g["nodes"]}
    for q in (*OBJECTS, "HawCuboBazi_Markers"): assert q in names, f"missing node {q}"
    for q in OBJECTS: assert not any(k in names[q] for k in ("translation", "rotation", "scale", "matrix")), f"{q} is not at the origin"
    kids = [g["nodes"][i]["name"] for i in names["HawCuboBazi_Markers"]["children"]]; assert len(kids) == len(MARK) and all(sum(k.startswith(p) for k in kids) >= v for p, v in KINDS.items())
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
    for k in ("HB_Mural", "HB_Interior", "HB_Signage", CUTOUT): assert "emissiveTexture" in mats[k], k
    alpha = g["textures"][mats[CUTOUT]["pbrMetallicRoughness"]["baseColorTexture"]["index"]]["source"]; assert len(g["images"]) == 20, len(g["images"]); tmp = Path(tempfile.mkdtemp(prefix="hawcubo_verify_"))
    try:
        for i, im in enumerate(g["images"]):
            bv = g["bufferViews"][im["bufferView"]]; raw = blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]; assert raw[:8] == b"\x89PNG\r\n\x1a\n", im.get("name"); assert i != alpha or raw[25] == 6, "the cutout sheet lost its alpha"
            p = tmp / f"{i}.png"; p.write_bytes(raw); q = bpy.data.images.load(str(p)); q.colorspace_settings.name = "Non-Color"; a = np.empty(len(q.pixels), np.float32); q.pixels.foreach_get(a); a = a.reshape(-1, q.channels)[:, :3]
            print(f"  PNG {im.get('name', i):<28} {q.size[0]}x{q.size[1]}  max {a.max() * 255:.0f}  mean {a.mean() * 255:.0f}  {len(raw) / 1e6:.2f} MB"); assert tuple(q.size) == (N, N) and a.max() > .5 and a.std() > .005, f"{im.get('name')} is black, flat or the wrong size"; bpy.data.images.remove(q)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    print(f"RESULT {path.name}: {tris} tris, {len(mats)} materials, {len(g['images'])} PNGs, {len(kids)} markers, {len(data) / 1e6:.1f} MB, bounds {lo.round(2)} .. {hi.round(2)}")


# ------------------------------------------------------------------------------------------------ inspection sheet
VIEWS = [("cubo_mural_corner", (-896.5, 49.2, -148.5), (-883.0, 49.5, -142.4), 24, 1.0), ("hawthorne_building_bazi", (-815.5, 48.9, -119.0), (-805.2, 49.5, -124.8), 22, 1.0),      # name, eye, target, lens, daylight
         ("block_from_above", (-846.0, 96.0, -228.0), (-826.0, 46.0, -152.0), 28, 1.0), ("dusk_cubo", (-892.5, 48.8, -155.5), (-881.0, 49.2, -145.5), 22, .10)]


def studio_ground():
    """Street, sidewalks and yards for the render only: quads draped on the DEM."""
    def kind(x, z):
        if -167.2 < z < -151.5 or -818.2 < x < -809.5 or -897.0 < x < -888.2: return "Street", .05
        return ("Sidewalk", WALK - .01) if -171.0 < z < -148.0 or -823.5 < x < -805.0 or -900.5 < x < -883.0 else ("Yard", -.02)
    xs, zs = sorted({*np.linspace(-940, -700, 49), -900.5, -897.0, -888.2, -883.0, -823.5, -818.2, -809.5, -805.0}), sorted({*np.linspace(-240, -60, 37), -171.0, -167.2, -151.5, -148.0}); out = []
    for a, b in zip(xs, xs[1:]):
        for c, d in zip(zs, zs[1:]): k, h = kind((a + b) / 2, (c + d) / 2); out.append((k, [(x, dem(x, z) + h, z) for x, z in ((a, d), (b, d), (b, c), (a, c))]))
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
    bpy.ops.wm.read_factory_settings(use_empty=True); build(); tmp = Path(tempfile.mkdtemp(prefix="hawcubo_tex_"))
    try:
        to_objects(make_materials(tmp, textures())); OUT.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", export_yup=True, export_apply=False, export_image_format="AUTO", export_tangents=True, export_vertex_color="ACTIVE", export_all_vertex_colors=False, export_animations=False, export_cameras=False, export_lights=False)
        patch_glb(OUT); verify_glb(OUT)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    if RENDER: render_sheet(RENDER)


if __name__ == "__main__":
    main()
