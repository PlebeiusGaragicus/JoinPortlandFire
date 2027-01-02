#!/usr/bin/env python3
"""
V16  SE HAWTHORNE, 46TH TO 49TH, HERO  (4601-4825 SE Hawthorne Blvd: Zach's Shack, Por Que No?, Apizza Scholls, Bar of the Gods)
---------------------------------------------------------------------------------------------------------------------------------
Blender --background --python scripts/build_v16_hero_haw_apizza_porqueno.py [-- --render /tmp/v16_hero_haw_apizza_sheet] [--out x.glb]
python3 scripts/build_v16_hero_haw_apizza_porqueno.py --dry-run [--textures DIR]     geometry, budget, bounds, texture checks; no Blender

Sources (looked at, not invented):
  data/street_level_refs/bldg_1S2E06BD-27*.jpg    six street-level photographs, one per surveyed building
  data/buildings.geojson                          six surveyed footprints, projected with the repo's LocalProjection constants
  godot_sim/data/sim_runtime.json                 the DEM every foundation, doorway and prop stands on
  PortlandMaps Summer 2024 ortho                  roofs, solar rows, rear yards, Zach's patio, the street-seat shelter outside Bar of the Gods
  Wikimedia Commons, "Southeast Portland, Oregon (January 2021)" 044-075, "Por Que No, Hawthorne (2015)" 1-2, "Zach's Shack (2022)" 3,
  and Flickr (Apizza Scholls 2009-10, Por Que No? at night): every street front on the block and three of the interiors

Where the brief and the evidence disagree, the evidence wins:
  * the block is on the NORTH side of Hawthorne (odd numbers); every front faces south
  * 1S2E06BD-27900-B1 is not one brick block. It is JaCiva's bakery (cream and maroon), Apizza Scholls (orange clapboard over blue shop fronts,
    two storeys), Bar of the Gods (black painted brick behind a gilt temple porch) and the Quarterworld arcade (pilastered theatre, marquee)
  * Zach's Shack is the two-storey buff brick house with white bay windows; the white brick corner next door is The Cavern
  * 1S2E06BD-27500-B2 stands hard against Por Que No?. The survey, drawn from site plans, starts 4.4 m too far east; the ortho and two
    photographs agree, so the building is carried west to the party wall
Interpretation, because no picture shows them: rear walls, the west half of JaCiva's shop front, the back of 4703, and the interiors of The Cavern,
Toji, the 4703 shops, JaCiva's, Bar of the Gods and Quarterworld. Street trees, utility poles and signals are already placed by the game.

Geometry is authored in Godot world metres (x east, y up, z south) and exported 1:1, so the GLB mounts at Vector3.ZERO.
Collider volumes travel as empties under HawApizzaBlock_Markers (BOX_, FLOOR_, PROP_ centred; POLE_ at the foot; scale = size).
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
    if _py and "HAWAPZ_REEXEC" not in os.environ:
        os.execve(str(_py[-1]), [str(_py[-1]), *sys.argv], {**os.environ, "HAWAPZ_REEXEC": "1"})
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
OUT = arg("--out", ROOT / "godot_sim" / "assets_v4" / "v16_hero_haw_apizza_porqueno.glb").resolve()
RENDER = arg("--render")
LAT0, LON0 = 45.510639853548, -122.62234398286          # geo_utils.LocalProjection origin
MIN_TRIS, MAX_TRIS = 14500, 17500
N = 2048                                                # every texture is N x N
RNG = random.Random(4635)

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
IDS = {"A": "1S2E06BD-27100-B1", "B": "1S2E06BD-27200-B1", "C": "1S2E06BD-27300-B2", "D": "1S2E06BD-27400-B1", "E": "1S2E06BD-27500-B2", "F": "1S2E06BD-27900-B1"}
_WANT = {"A": (4, 567.3, 577.9, -182.4, -165.6), "B": (7, 577.9, 588.0, -184.9, -165.6), "C": (18, 587.7, 607.2, -199.9, -165.5), "D": (4, 618.6, 628.1, -181.9, -166.2), "E": (6, 632.5, 677.6, -191.1, -165.6), "F": (44, 677.6, 769.1, -195.7, -164.8)}
RINGS, OTHERS = {}, []                                  # survey rings, and neighbours within reach for the shell_cut check
for _f in json.loads((ROOT / "data/buildings.geojson").read_text())["features"]:
    for _p in ([_f["geometry"]["coordinates"]] if _f["geometry"]["type"] == "Polygon" else _f["geometry"]["coordinates"]):
        _q = project(_p[0]); _id = _f["properties"]["BLDG_ID"]; _k = next((k for k, v in IDS.items() if v == _id), None)
        if _k: RINGS[_k] = _q[:-1]
        elif 520 < _q[0][0] < 820 and -260 < _q[0][1] < -110: OTHERS.append((_id, _q))
for _k, (_n, *_w) in _WANT.items():
    _R = RINGS[_k]; _g = (min(p[0] for p in _R), max(p[0] for p in _R), min(p[1] for p in _R), max(p[1] for p in _R))
    assert len(_R) == _n and all(abs(a - b) < .15 for a, b in zip(_g, _w)), (IDS[_k], "the survey polygon changed", len(_R), _g)
EX0 = RINGS["D"][0][0] + .10                            # 4703 really starts at Por Que No?'s east wall (see the header)
BUILT = {**RINGS, "E": [(EX0 if p[0] < 640 else p[0], p[1]) for p in RINGS["E"]]}

WALK = .26                                              # pbot_sidewalks_v4 lies this far above the DEM
walk = lambda x, z: dem(x, z) + WALK


def curb(x):
    """North kerb of Hawthorne from PBOT, taken on the building side wherever a bulb-out tapers."""
    return -163.45 if x < 634.5 else -161.25 if x < 673.5 else -163.15 if x < 713.2 else -161.80 if x < 730.2 else -162.95


def dem_min(R):
    return min(dem(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t) for a, b in zip(R, R[1:] + R[:1]) for t in np.linspace(0, 1, 21))


DEM_MIN = min(dem_min(R) for R in BUILT.values()); Y_SKIRT = DEM_MIN - 1.20
# Shop floors: level with the walk outside each door, and above the terrain all the way back
FA, FB, FC, FD = 54.12, 54.33, 54.56, 54.92
FE1, FE2, FE3 = 55.13, 55.33, 55.58                     # 4703 steps up the hill in three
FJ, FP, FG, FQ = 55.98, 56.29, 56.46, 56.60             # JaCiva's, Apizza Scholls, Bar of the Gods, Quarterworld
# Front planes and party walls
ZA, ZB, ZC, ZD, ZE, ZJ, ZP, ZG, ZQ = -165.66, -165.61, -165.56, -166.17, -165.77, -165.17, -165.07, -164.98, -164.90
AX0, AX1, BX0, BX1, CX0, CX1, DX0, DX1, EX1 = 567.35, 577.90, 577.94, 587.90, 588.00, 602.08, 618.60, 627.98, 677.58
JX0, PX0, GX0, QX0, QX1 = 680.60, 711.05, 727.08, 742.10, 769.00
E_LV = (59.60, 62.60, 65.60); E_ROOF, E_TOP = 68.40, 68.90


def srgb(r, g, b, k=1.0):
    f = lambda c: ((c / 255.0) / 12.92 if c <= 10.31 else ((c / 255.0 + 0.055) / 1.055) ** 2.4) * k
    return (f(r), f(g), f(b), 1.0)


WHITE = (1.0, 1.0, 1.0, 1.0)
BLACK, STEEL, GREYST, GALV = srgb(30, 31, 34), srgb(50, 52, 56), srgb(98, 102, 104), srgb(176, 180, 184)
OFFWHITE, CREAM, COPING, CHROME, CHAR = srgb(238, 236, 231), srgb(240, 228, 196), srgb(66, 66, 62), srgb(222, 226, 230), srgb(72, 74, 78)
WAL, BRASS, TERRA, RATTAN, RED, GOLD = srgb(128, 84, 54), srgb(206, 164, 84), srgb(184, 104, 70), srgb(176, 128, 78), srgb(190, 30, 34), srgb(196, 140, 78)
BROWN, TAUPE, BUFF = srgb(66, 50, 46), srgb(128, 116, 106), srgb(230, 190, 130)                     # The Cavern; Zach's brick
SKY, ROYAL, TEAL, SIDEW = srgb(160, 206, 220), srgb(36, 66, 170), srgb(66, 188, 172), srgb(236, 232, 222)
PEACH, CORNICE = srgb(236, 190, 138), srgb(70, 54, 50)                                                # Toji
TURQ, TURQ2, STAPLE, PICNIC = srgb(74, 204, 192), srgb(54, 168, 158), srgb(34, 92, 178), srgb(186, 128, 78)   # Por Que No?
CHARW, RUST, BRONZE, PANELW, PANELG, PANELD = srgb(104, 98, 96), srgb(172, 118, 82), srgb(96, 68, 50), srgb(244, 244, 242), srgb(196, 197, 192), srgb(138, 139, 136)
MAROON, YELLOW, MAROON2 = srgb(150, 44, 62), srgb(246, 218, 142), srgb(112, 34, 48)                  # JaCiva's
ORANGE, SLATE, IVORY, SHUTR = srgb(240, 158, 72), srgb(74, 102, 146), srgb(240, 234, 216), srgb(126, 30, 50)  # Apizza Scholls
BLKBR, OXBLOOD, GILT = srgb(64, 65, 72), srgb(150, 52, 56), srgb(196, 132, 74)                        # Bar of the Gods
SAGE, PLUM, BLOCK = srgb(184, 190, 180), srgb(136, 84, 84), srgb(126, 128, 124)                       # Quarterworld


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
BRICK_M = 3.0                                           # the brick sheet tiles every 3 m: 40 courses of 14 bricks
# Trim bands run the full width and repeat along u. name: (pixel rows, metres tall, metres wide, repeats upwards)
TBANDS = {"STUCCO": (384, 3.0, 16.0, True), "PBRICK": (320, 2.4, 15.36, True), "LAP": (256, 1.2, 9.6, True), "PANEL": (256, 3.0, 24.0, True), "BOARD": (256, 2.1, 16.8, True), "VSIDE": (128, 2.7, 9.6, False),
          "CONCRETE": (192, 3.6, 14.4, False), "METAL": (64, .30, 8.0, False), "STEEL": (64, .30, 8.0, False), "PAINT": (64, .30, 8.0, False), "WOOD": (64, .45, 7.2, False)}
GBANDS = {"MEMB": (384, 4.0, 21.3, True), "GRIT": (384, 4.0, 21.3, True), "FLAG": (384, 3.0, 16.0, True), "SEAM": (256, 3.2, 12.8, False), "SOLAR": (256, 1.7, 8.0, False), "SOIL": (384, 3.0, 16.0, True)}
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
IREG = {"BARZ": (0, 512, 1024, 320), "ALTAR": (1024, 512, 1024, 320), "DINE": (0, 832, 1024, 320), "BAR": (1024, 832, 1024, 320), "ARCADE": (0, 1152, 1024, 320), "PASTRY": (1024, 1152, 1024, 256),
        "GRILL": (0, 1472, 512, 256), "RAMEN": (512, 1472, 512, 256), "LOBBY": (1024, 1472, 384, 256), "CURTAIN": (1408, 1472, 256, 256), "GAME": (1664, 1472, 128, 256), "CAFE": (0, 1728, 512, 320), "TILES": (512, 1728, 512, 320), **{f"APT{i}": (1024 + 256 * i, 1728, 256, 320) for i in range(4)}}
SREG = {"ZFASC": (0, 0, 832, 192), "ZBLADE": (832, 0, 640, 256), "PQN": (1472, 0, 576, 256), "TACOS": (0, 192, 320, 160), "SHACKB": (0, 352, 320, 768), "QWL": (320, 256, 640, 176), "QM1": (960, 256, 640, 176), "QM2": (320, 432, 640, 176),
        "SIDEC": (960, 432, 640, 320), "WATER": (1600, 256, 448, 192), "TANKER": (1600, 448, 256, 128), "TOJI": (320, 608, 640, 320), "CAVERN": (960, 752, 640, 192), "LOTTERY": (1600, 576, 192, 192), "OPEN": (1792, 576, 256, 128), "HOTDOG": (1792, 704, 256, 192),
        "BAKA": (320, 928, 448, 256), "DARS": (768, 944, 448, 160), "JNEON": (1216, 944, 384, 192), "POSTERS": (1600, 896, 448, 256), "MURALB": (0, 1120, 320, 512), "MURALG": (320, 1184, 896, 416), "SUNDOOR": (1216, 1136, 256, 512),
        "FRIEZE": (1472, 1152, 576, 96), "VIDA": (1472, 1248, 576, 48), "MENU": (1472, 1296, 320, 320), "BINART": (1792, 1296, 256, 320), "WEOPEN": (1216, 1648, 256, 272)}
SWATCH = {n: i for i, n in enumerate(["white", "warm", "red", "brass", "ink", "amber", "orange", "ice", "green", "blue", "pink", "gilt", "cream", "wine"])}
SW_Y = 1936                                             # row of flat glowing swatches, 64 px each
CREG = {"APZ": (0, 0, 768, 128), "VALB": (0, 128, 768, 48), "CHO": (0, 176, 640, 80), "JAC": (768, 0, 512, 256), "JBC": (1280, 0, 640, 96), "WED": (1280, 96, 640, 96), "TOJIW": (1280, 192, 256, 64), "N4601": (1536, 192, 192, 64), "N4603": (1728, 192, 192, 64),
        "GATE": (0, 256, 384, 512), "LATT": (384, 256, 512, 512), "IRON": (896, 256, 640, 128), "RAIL": (1536, 256, 512, 192), "BULBS": (896, 384, 640, 64), "BEER": (896, 448, 256, 256), "STAR": (1152, 448, 256, 256), "N4635": (1408, 448, 128, 64),
        "CANVB": (1536, 448, 256, 128), "CANVR": (1792, 448, 256, 128), "CANVW": (1536, 576, 256, 128), "CARVE": (1792, 576, 128, 320),
        **{f"LEAF{i}": (512 * i, 960, 512, 512) for i in range(4)}, "GRASS": (0, 1472, 512, 384), "FLOWER": (512, 1472, 512, 384), "IVY": (1024, 1472, 512, 384), "PALM": (1536, 1472, 512, 384), "TREST": (0, 1856, 256, 128), "CHAIR": (256, 1856, 96, 192)}
REGIONS = {**{k: ("HW_Interior", r) for k, r in IREG.items()}, **{k: ("HW_Signage", r) for k, r in SREG.items()}, **{k: ("HW_DecalCutouts", r) for k, r in CREG.items()}}
MATS = ("HW_Brick", "HW_Facade", "HW_RoofGround", "HW_Interior", "HW_Signage", "HW_DecalCutouts", "HW_GlassClear", "HW_GlassTint")

# ------------------------------------------------------------------------------------------------ mesh buckets
BUCKETS, REVEALS, OBJ = {}, [], "Haw_Cavern"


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
    if name == "BRICK":                                 # courses line up all round the building: v is world height
        uv = np.array([(p @ s / BRICK_M, p @ t_ax / BRICK_M) for p in pts]); emit("HW_Brick", pts, uv - np.floor(uv.min(0)), cols); return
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
        u0, u1, v0, v1 = h; b = BUCKETS.get((OBJ, "HW_Brick" if name == "BRICK" else BAND_OF[name])); i0 = len(b.f) if b else 0
        for u, o, d in ((u0, s.u, left or depth), (u1, -s.u, right or depth)): T(name, [s.p(u, v0, 0), s.p(u, v0, -d), s.p(u, v1, -d), s.p(u, v1, 0)], mul(col, .92), o)
        if head: T(name, [s.p(u0, v1, 0), s.p(u1, v1, 0), s.p(u1, v1, -depth), s.p(u0, v1, -depth)], mul(col, .8), -UP, s.u)
        if sill: T(name, [s.p(u0, v0, 0), s.p(u1, v0, 0), s.p(u1, v0, -depth), s.p(u0, v0, -depth)], col, UP, s.u)
        REVEALS.append((OBJ, "HW_Brick" if name == "BRICK" else BAND_OF[name], i0, len(BUCKETS[(OBJ, "HW_Brick" if name == "BRICK" else BAND_OF[name])].f), s.p((u0 + u1) / 2, (v0 + v1) / 2, -depth / 2)))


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
            _, i, j = min((math.hypot(ring[i][0] - c[j][0], ring[i][1] - c[j][1]), i, j) for i in range(len(ring)) for j in range(len(c)) if not any(seg(ring[i], c[j], a, b) for a, b in edges))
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
def box_ring(x0, x1, z0, z1):
    """South, east, north and west walls of a rectangle, all facing out."""
    return Wall((x0, z1), (x1, z1)), Wall((x1, z1), (x1, z0)), Wall((x1, z0), (x0, z0)), Wall((x0, z0), (x0, z1))


def flat(name, x0, x1, z0, z1, y, col=WHITE, up=True):
    T(name, [(x0, y, z1), (x1, y, z1), (x1, y, z0), (x0, y, z0)], col, UP if up else -UP)


def floor_mark(x0, x1, z0, z1, y, t=.30):
    assert x1 >= x0 and z1 >= z0, (x0, x1, z0, z1)
    if min(x1 - x0, z1 - z0) > .02: mark("FLOOR", ((x0 + x1) / 2, y - t / 2, (z0 + z1) / 2), None, (x1 - x0, t, z1 - z0))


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


def leaf(w, hinge, d, width, y, col, into=-1, hgt=2.30, pull=None, wood=False):
    """A door standing open at a right angle to the wall."""
    q = Wall(w.xz(hinge, d), w.xz(hinge, d + into * width)); t = .13 if wood else .07; frame(q, (0, width, y + .02, y + hgt), .025, col=col, t=t, both=True, mat="WOOD" if wood else "PAINT")
    for s in (.06, -.06):
        if pull == "bar": tube("METAL", q.p(.18, y + .80, s), q.p(width - .18, y + 1.42, s), .018, .018, 4, BRASS)
        else: tube("METAL", q.p(width - .14, y + .85, s), q.p(width - .14, y + 1.35, s), .014, .014, 4, CHROME)


def apt(w, h, k, us=(), vs=(), col=STEEL, dep=.20, mat=None, rc=WHITE, side=.42):
    """Apartment window: reveal, frame, tinted glass and a lit room or curtain behind it."""
    if mat: w.reveal(mat, h, dep, rc)
    frame(w, h, -dep, us, vs, col, g="HW_GlassTint"); u0, u1, v0, v1 = h; S(f"APT{k % 4}", w.r(u0 - side, u1 + side, v0 - .03, v1 + .28, -dep - .50), mul(WHITE, (1.0, .8, .92, .7)[k % 4]))


def room(x0, x1, z0, z1, y, top, fl="FLOORW", wc=WHITE, fc=WHITE, cc=OFFWHITE, sides="we"):
    """Shop interior open to the south."""
    flat(fl, x0, x1, z0, z1, y, fc); flat("PLASTER", x0, x1, z0, z1, top, cc, False)
    for k, w in (("w", Wall((x0, z1), (x0, z0))), ("e", Wall((x1, z0), (x1, z1))), ("n", Wall((x0, z0), (x1, z0)))):
        if k in sides + "n": w.q("PLASTER", 0, w.L, y, top, 0, wc)
    floor_mark(x0, x1, z0, z1, y); w = Wall((x0, z0), (x1, z0)); solid(w, 0, w.L, y - .2, top, -.25, .02); return w


def pendant(x, y, z, top, col=CHAR, r=.20, bulb="warm"):
    tube("PAINT", (x, y + .15, z), (x, top, z), .008, .008, 3, BLACK); tube("PAINT", (x, y, z), (x, y + .16, z), r, .05, 6, col); E(bulb, [(x + r * .8 * math.cos(a), y + .012, z + r * .8 * math.sin(a)) for a in np.arange(5) * math.pi * .4], -UP)


def counter(x0, x1, z0, z1, y, h=.95, front="WALNUT", col=WAL, top=OFFWHITE):
    """Serving counter facing south."""
    w = Wall((x0, z1), (x1, z1)); (S(front, w.r(0, w.L, y, y + h)) if front in IREG else w.q(front, 0, w.L, y, y + h, 0, col)); box("PAINT", ((x0 + x1) / 2, y + h + .02, (z0 + z1) / 2), (x1 - x0 + .08, .05, z1 - z0 + .10), top, skip="bn")
    for x, o in ((x0, (-1, 0, 0)), (x1, (1, 0, 0))): T("WALNUT", [(x, y, z0), (x, y, z1), (x, y + h, z1), (x, y + h, z0)], col, o)
    mark("PROP", ((x0 + x1) / 2, y + h / 2, (z0 + z1) / 2), None, (x1 - x0, h, z1 - z0)); return w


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


def planter(x0, x1, z0, z1, y, h, kinds=(0, 2), col=WHITE, top=.9, step=.85, fill=True):
    """Concrete trough with a row of planting."""
    c = ((x0 + x1) / 2, y + h / 2 - .1, (z0 + z1) / 2); box("CONCRETE", c, (x1 - x0, h + .2, z1 - z0), col, skip="bt")
    for a, b, p, q in ((x0, x1, z0, z0 + .09), (x0, x1, z1 - .09, z1), (x0, x0 + .09, z0 + .09, z1 - .09), (x1 - .09, x1, z0 + .09, z1 - .09)): flat("CONCRETE", a, b, p, q, y + h, col)
    flat("SOIL", x0 + .09, x1 - .09, z0 + .09, z1 - .09, y + h - .06); L = max(x1 - x0, z1 - z0); k = max(1, round(L / step)); mark("PROP", c, None, (x1 - x0, h + .2, z1 - z0))
    for i in range(k if fill else 0): t = (i + .5) / k; x, z = (x0 + (x1 - x0) * t, c[2]) if x1 - x0 > z1 - z0 else (c[0], z0 + (z1 - z0) * t); leaves(x, y + h - .10, z, .55 + .12 * RNG.random(), top * (.8 + .4 * RNG.random()), (kinds[i % len(kinds)], kinds[(i + 1) % len(kinds)]), 3, i * 1.3)


def canvas(w, a, b, top, low_, proj, skin, val, vh=.24, d0=.03, tri=RED):
    """Striped awning: one double-sided sheet, a valance and closed ends."""
    S(skin, [w.p(a, low_, proj), w.p(b, low_, proj), w.p(b, top, d0), w.p(a, top, d0)]); S(val, w.r(a, b, low_ - vh, low_ + .01, proj))
    for u, o in ((a + .01, -w.u), (b - .01, w.u)):
        t = [w.p(u, low_, proj), w.p(u, top, d0), w.p(u, low_, d0)]; T("PAINT", t, tri, o); T("PAINT", t, mul(tri, .7), -o)
        tube("STEEL", w.p(u, low_, d0), w.p(u, low_, proj), .014, .014, 3, BLACK)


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
    if fan: T("PAINT", [(x + min(sx, sz) * .38 * math.cos(a), y + h + .13, z + min(sx, sz) * .38 * math.sin(a)) for a in np.arange(7) * 2 * math.pi / 7], BLACK, UP)


def pipe(x, z, y, h=.55, r=.09, col=GALV): tube("METAL", (x, y, z), (x, y + h, z), r, r, 4, col, True)


# ------------------------------------------------------------------------------------------------ parts for this block
DOORS = []                                              # (name, x, front z, floor, inner z): walked by the checks


def front(x0, x1, z):
    """Street wall. u is metres east of x0."""
    return Wall((x0, z), (x1, z))


def solids(w, doors, top, d0=-.25, d1=.03, lo=None):
    """Wall colliders between and above the openings (u0, u1, head)."""
    ed = [0] + [v for a, b, _ in sorted(doors) for v in (a, b)] + [w.L]
    for a, b in zip(ed[::2], ed[1::2]):
        if b - a > .02: solid(w, a, b, lo or Y_SKIRT, top, d0, d1)
    for a, b, h in doors: solid(w, a, b, h, top, d0, d1)


def mass(x0, x1, z0, z1, lo, top, roof, mat, col, sides="enw", rm="MEMB", rc=WHITE, cop=COPING, caps="senw", hit="enw"):
    """Plain walls, parapet, roof and their colliders for one rectangular block; the street front is built separately."""
    for k, w in zip("senw", box_ring(x0, x1, z0, z1)):
        if k in sides: w.q(mat, 0, w.L, lo, top, 0, col)
        if k in hit: solid(w, 0, w.L, Y_SKIRT, top, -.25, .02)
        if k in caps: coping(w, top, .28, cop, back=roof, bc=mul(OFFWHITE, .9), h=.12)
    flat(rm, x0 + .2, x1 - .2, z0 + .2, z1 - .2, roof, rc); floor_mark(x0, x1, z0, z1, roof)


def entry(w, a, b, f, head, dep, door, name, mat="PAINT", col=WHITE, fcol=BLACK, dh=2.15, hinge=0, soff=OFFWHITE, wood=False, top=None, deep=3.2, tr=True):
    """Doorway set back by dep: cheeks, soffit, sloping threshold, glazed screen and a leaf standing open."""
    lo = f - .25; w.reveal(mat, (a, b, lo, head), dep, col, sill=False, head=False); T("PAINT", [w.p(a, head, 0), w.p(b, head, 0), w.p(b, head, -dep), w.p(a, head, -dep)], soff, -UP, w.u)
    q = lambda u, d, y=None: (lambda p: V(p[0], walk(*p) + .012 if y is None else y, p[1]))(w.xz(u, d)); P = [q(a, 0), q(b, 0), q(b, -dep, f), q(a, -dep, f)]; T("FLAG", P, WHITE, UP); slab4("FLOOR", *P, lap=.10)
    da, db = door; frame(w, (a, b, f, head), -dep, [u for u in (da, db) if a + .1 < u < b - .1], (f + dh,) if tr and head - f - dh > .15 else (), fcol, door=(da, db, f + dh), both=True)
    leaf(w, db - .02 if hinge else da + .02, -dep, db - da - .05, f, fcol, hgt=dh - .04, wood=wood)
    for u0, u1, v in ((a, da, f - .2), (db, b, f - .2), (da, db, f + dh)):
        if u1 - u0 > .05: solid(w, u0, u1, v, top or head, -dep - .08, -dep + .03)
    if dep > .3:
        for u0, u1 in ((a - .1, a), (b, b + .1)): solid(w, u0, u1, lo, head, -dep, 0)
    x, z = w.xz((da + db) / 2); DOORS.append((name, x, z, f, z - deep))


def hall(x0, x1, zb, zf, f, top, rec=(), fl="FLOORW", wc=WHITE, fc=WHITE, cc=OFFWHITE):
    """Interior behind a street front at zf. rec: (x0, x1, depth) of the doorways, which the floor leaves free."""
    dep = max([d for *_, d in rec], default=.06); z1 = zf - dep; flat("PLASTER", x0, x1, zb, zf - .06, top, cc, False); flat(fl, x0, x1, zb, z1, f, fc); floor_mark(x0, x1, zb, z1, f); ed = [x0]
    for a, b, d in sorted(rec): ed += [a, b]; (d < dep - .01) and flat(fl, a, b, z1, zf - d, f, fc); (d < dep - .01) and floor_mark(a, b, z1, zf - d, f)
    for a, b in zip(ed[::2], ed[1::2] + [x1]):
        if b - a > .05: flat(fl, a, b, z1, zf - .06, f, fc); floor_mark(a, b, z1, zf - .06, f)
    for w in (Wall((x0, zf - .06), (x0, zb)), Wall((x1, zb), (x1, zf - .06)), Wall((x0, zb), (x1, zb))): w.q("PLASTER", 0, w.L, f, top, 0, wc)
    w = Wall((x0, zb), (x1, zb)); solid(w, 0, w.L, f - .2, top, -.25, .02)
    for x in (x0, x1): mark("BOX", (x, (f + top) / 2, (zb + zf) / 2), None, (.12, top - f, zf - zb - .3))
    return w


def sash(w, h, k, us=(), vs=(), col=BRONZE, mat=None, rc=WHITE, dep=.10):
    """Flat window close to the face: optional reveal, frame, tinted glass and the lit or curtained room behind."""
    apt(w, h, k, us, vs, col, dep, mat, rc, .25)


def trim(w, h, t, col, d=.03, sill=True):
    """Flat casing round an opening."""
    a, b, lo, hi = h
    for q in ((a - t, b + t, hi, hi + t), (a - t, a, lo, hi), (b, b + t, lo, hi), *([(a - t, b + t, lo - t, lo)] if sill else [])): w.b("PAINT", *q, 0, d, col, ends=False, top=q[2] > lo, bottom=False)


def signbox(w, region, u0, u1, v0, v1, d0, d1, col=BLACK):
    """Lit sign cabinet lying against the wall."""
    w.b("PAINT", u0 - .03, u1 + .03, v0 - .03, v1 + .03, d0, d1, col, bottom=True); S(region, w.r(u0, u1, v0, v1, d1 + .006))


def awning(w, a, b, top, low_, proj, skin="CANVB", col=BLACK, val=True):
    """Plain canvas shed awning with closed ends and, if asked for, a scalloped valance."""
    S(skin, [w.p(a, low_, proj), w.p(b, low_, proj), w.p(b, top, .03), w.p(a, top, .03)])
    if val:
        n = max(1, round((b - a) / 7.0))
        for i in range(n): S("VALB", w.r(a + (b - a) * i / n, a + (b - a) * (i + 1) / n, low_ - .24, low_ + .01, proj))
    else: S(skin, w.r(a, b, low_ - .22, low_ + .01, proj))
    for u, o in ((a + .01, -w.u), (b - .01, w.u)): t = [w.p(u, low_, proj), w.p(u, top, .03), w.p(u, low_, .03)]; T("PAINT", t, col, o); T("PAINT", t, mul(col, .7), -o)
    for u in np.linspace(a + .4, b - .4, max(2, round((b - a) / 3))): tube("STEEL", w.p(u, low_ + .02, .03), w.p(u, low_ + .02, proj), .014, .014, 3, GALV)


def umbrella(x, z, y, col, r=1.30, h=2.45, n=8):
    """Market umbrella: one double-sided canopy, a hem and a pole."""
    R = [(x + r * math.cos(2 * math.pi * i / n), z + r * math.sin(2 * math.pi * i / n)) for i in range(n)]
    for i in range(n):
        (a, b), (c, d) = R[i], R[(i + 1) % n]; k = mul(col, .86 + .14 * (i % 2)); S("CANVW", [(a, y + h - .48, b), (c, y + h - .48, d), (x, y + h, z), (x, y + h, z)], k); S("CANVW", [(a, y + h - .64, b), (c, y + h - .64, d), (c, y + h - .47, d), (a, y + h - .47, b)], k)
    tube("PAINT", (x, y, z), (x, y + h + .08, z), .025, .025, 5, GREYST, True); tube("PAINT", (x, y, z), (x, y + .07, z), .24, .22, 7, BLACK, True); mark("POLE", (x, y, z), None, (.2, h, .2))


def picnic(x, z, y, yaw=0.0, col=PICNIC, L=1.34, hit=True):
    """Timber picnic table; its length runs along local z. The trestles are alpha cards."""
    R = rot_y(yaw); q = lambda a, b, c: V(x, y, z) + R @ V(a, b, c); box("WOOD", q(0, .74, 0), (.72, .05, L), col, yaw)
    for s in (-1, 1): box("WOOD", q(s * .60, .44, 0), (.25, .05, L), mul(col, .92), yaw)
    for e in (-1, 1): d = e * (L / 2 - .18); S("TREST", [q(-.71, 0, d), q(.71, 0, d), q(.71, .72, d), q(-.71, .72, d)], mul(col, .85))
    if hit: mark("PROP", q(0, .39, 0), R, (1.42, .78, L))


def seat(c, R, col):
    """Plain timber chair: seat and back modelled, legs and posts on two alpha cards."""
    q = lambda a, b, d: c + R @ V(a, b, d)
    for a in (-.17, .17): S("CHAIR", [q(a, 0, -.21), q(a, 0, .21), q(a, .88, .21), q(a, .88, -.21)], col)
    T("PAINT", [q(-.19, .46, -.19), q(.19, .46, -.19), q(.19, .46, .19), q(-.19, .46, .19)], col, UP)
    for d in (-.005, .005): T("PAINT", [q(-.18, .68, .19 + d), q(.18, .68, .19 + d), q(.18, .85, .20 + d), q(-.18, .85, .20 + d)], col, R @ V(0, 0, d))


def dining(x, z, y, yaw=0.0, col=BLACK, ch=RATTAN, L=1.15, seats=2):
    """Restaurant table with plain bentwood chairs."""
    R = rot_y(yaw); q = lambda a, b, c: V(x, y, z) + R @ V(a, b, c); box("PAINT", q(0, .74, 0), (L, .04, .68), col, yaw); tube("METAL", q(0, 0, 0), q(0, .72, 0), .045, .045, 3, BLACK); mark("PROP", q(0, .4, 0), R, (L, .8, .68))
    for i in range(seats):
        for s in (-1, 1): seat(q((i - (seats - 1) / 2) * .56, 0, s * .50), R @ (np.eye(3) if s > 0 else rot_y(math.pi)), ch)


def stool(x, z, y, col=RED, h=.74):
    tube("METAL", (x, y, z), (x, y + h - .07, z), .035, .03, 3, CHROME); tube("PAINT", (x, y + h - .07, z), (x, y + h, z), .17, .18, 6, col, True); tube("METAL", (x, y, z), (x, y + .05, z), .19, .03, 6, CHROME); mark("PROP", (x, y + h / 2, z), None, (.34, h, .34))


def rack(x, z, y, yaw=math.pi / 2, col=STAPLE):
    """Blue inverted-U bike staple."""
    u = rot_y(yaw) @ V(.36, 0, 0); c = V(x, y, z); a, b = c - u, c + u; p = [a - UP * .05, a + UP * .76, a + u * .25 + UP * .88, b - u * .25 + UP * .88, b + UP * .76, b - UP * .05]
    for i, j in zip(p, p[1:]): tube("PAINT", i, j, .030, .030, 3, col)
    mark("PROP", c + UP * .44, rot_y(yaw), (.80, .88, .10))


def bike(x, z, y, yaw, col):
    """City bike leaning on a staple: two wheels and a diamond frame."""
    y += .34; R = rot_y(yaw); q = lambda a, b: V(x, y, z) + R @ V(a, b, 0)
    for a in (-.52, .52):
        P_ = [q(a + .33 * math.cos(t), .33 * math.sin(t)) for t in np.arange(8) * math.pi / 4]
        for p, r in zip(P_, P_[1:] + P_[:1]): tube("PAINT", p, r, .018, .018, 3, BLACK)
    for a, b in (((-.52, 0), (-.02, -.02)), ((-.52, 0), (-.18, .42)), ((-.02, -.02), (-.22, .55)), ((-.18, .42), (.36, .46)), ((-.02, -.02), (.36, .40)), ((.52, 0), (.34, .58))): tube("PAINT", q(*a), q(*b), .018, .018, 3, col)
    box("PAINT", q(-.24, .58), (.24, .05, .12), BLACK, yaw); tube("PAINT", q(.34, .60) + R @ V(0, 0, -.24), q(.34, .60) + R @ V(0, 0, .24), .014, .014, 3, BLACK)


def meter(w, u, f, d=.16):
    """Gas meter with its riser."""
    box("PAINT", w.p(u, f + .55, d), (.26, .30, .18), GREYST); tube("METAL", w.p(u - .2, f - .1, d), w.p(u - .2, f + .78, d), .022, .022, 4, GREYST); tube("METAL", w.p(u - .2, f + .78, d), w.p(u + .05, f + .70, d), .022, .022, 4, GREYST); mark("PROP", w.p(u, f + .4, d), None, (.5, .8, .28))


def flood(w, u, v):
    """Small gooseneck lamp."""
    tube("STEEL", w.p(u, v, 0), w.p(u, v + .10, .30), .014, .014, 3, BLACK); tube("PAINT", w.p(u, v + .10, .30), w.p(u, v - .03, .36), .04, .09, 5, BLACK); E("warm", [w.p(u + .08 * math.cos(t), v - .035, .36 + .08 * math.sin(t)) for t in np.arange(4) * math.pi / 2], -UP)


def strings(a, b, n=1, h=.34):
    """Festoon lights: lit bulbs on a wire, as a double-sided strip."""
    a, b = V(*a), V(*b)
    for i in range(n): p, q = a + (b - a) * i / n, a + (b - a) * (i + 1) / n; S("BULBS", [p - UP * h, q - UP * h, q, p])


def board(w, region, u0, u1, v0, v1, d, col=WHITE):
    """Lettering or pattern cut out of the decal sheet."""
    S(region, w.r(u0, u1, v0, v1, d), col)


def solar(x0, x1, z, y, dep=1.55):
    """One tilted row of panels facing south."""
    a, b, c, d = (x0, y + .18, z + dep / 2), (x1, y + .18, z + dep / 2), (x1, y + .52, z - dep / 2), (x0, y + .52, z - dep / 2); T("SOLAR", [a, b, c, d], WHITE, UP); T("METAL", [d, c, (x1, y, z - dep / 2), (x0, y, z - dep / 2)], GREYST, (0, 0, -1))


# ------------------------------------------------------------------------------------------------ 4601-4603: The Cavern
def build_cavern():
    global OBJ
    OBJ = "Haw_Cavern"; f, lo, top = FA, FA - .25, FA + 4.85; z0 = RINGS["A"][0][1] + .02; s, w = front(AX0, AX1, ZA), Wall((AX0, z0), (AX0, ZA)); L = w.L
    mass(AX0, AX1, z0, ZA, lo, top, top - .55, "BRICK", WHITE, "n", hit="enw", cop=BROWN)
    # SE 46th Ave: white brick, dark band and base, and the corner window under its own awning
    a, b = L - 4.75, L - .50; h = (a, b, lo, f + 2.95); w.skin("BRICK", 0, L, lo, top, [h]); w.reveal("BRICK", h, .10, sill=False); g = (a + 1.55, b - .12, f + .95, f + 2.80)
    w.skin("VSIDE", a, b, lo, f + 2.95, [g], -.10, TAUPE); frame(w, g, -.12, ((g[0] + g[1]) / 2,), (), BROWN, both=True); S("CURTAIN", w.r(g[0] - .1, g[1] + .1, g[2] - .05, g[3] + .05, -.42)); awning(w, a - .25, b + .05, f + 3.55, f + 2.72, 1.05, val=False)
    signbox(w, "CAVERN", b - 2.75, b - .05, f + 3.62, f + 4.38, .03, .20)
    # Hawthorne front: one long awning over two shops
    d1, d2 = (4.15, 5.35), (8.55, 9.75); A, B = (.55, d1[0], lo, f + 2.95), (5.95, d2[0], lo, f + 2.95); hs = [A, (*d1, lo, f + 2.95), B, (*d2, lo, f + 2.95)]; s.skin("BRICK", 0, s.L, lo, top, hs)
    for h, g in ((A, (.80, 3.75, f + .95, f + 2.75)), (B, (6.15, 8.35, f + .85, f + 2.75))):
        s.reveal("BRICK", h, .10, sill=False, right=.001); s.skin("VSIDE", h[0], h[1], lo, h[3], [g], -.10, TAUPE); frame(s, g, -.12, ((g[0] + g[1]) / 2,), (), BROWN, both=True)
    S("CURTAIN", s.r(.75, 2.3, f + .9, f + 2.8, -.40)); S("BEER", s.r(2.5, 3.5, f + 1.5, f + 2.5, -.20)); S("OPEN", s.r(6.5, 7.3, f + 2.0, f + 2.4, -.20))
    entry(s, *d1, f, f + 2.95, 1.10, (d1[0] + .12, d1[1] - .10), "The Cavern", "VSIDE", TAUPE, BROWN); entry(s, *d2, f, f + 2.95, .35, (d2[0] + .12, d2[1] - .10), "4603 shop", "PAINT", BROWN, GALV, deep=2.6)
    solids(s, [(*d1, f + 2.95), (*d2, f + 2.95)], top); awning(s, .15, s.L - .1, f + 3.60, f + 2.78, 1.15, val=False); board(s, "N4601", 4.3, 5.2, f + 2.58, f + 2.80, 1.16); board(s, "N4603", 8.7, 9.6, f + 2.58, f + 2.80, 1.16); signbox(s, "CAVERN", 1.3, 4.0, f + 3.70, f + 4.46, .03, .20)
    for q in (s, w):                                    # dark band, base, and the row of projecting bricks under the coping
        q.b("PAINT", 0, q.L, f + 3.42 if q is w else f + 3.62, f + 3.68 if q is w else f + 3.66, 0, .015, BROWN, ends=False); q.b("BRICK", -.03, q.L + .03, top - .52, top - .44, 0, .04, WHITE, ends=False, bottom=True)
        for a, b in ([(0, L - 4.75), (L - .5, L)] if q is w else [(0, .55), (5.35, 5.95), (9.75, q.L)]): q.b("PAINT", a, b, lo, f + .72, 0, .02, BROWN)
    for u in np.arange(.4, L, .93): w.b("BRICK", u, u + .14, top - .44, top - .20, 0, .04, mul(WHITE, .84), ends=False, top=False)
    for u in np.arange(.4, s.L, .93): s.b("BRICK", u, u + .14, top - .44, top - .20, 0, .04, mul(WHITE, .84), ends=False, top=False)
    r = top - .55; vent(575.2, -179.4, r, 1.2, .8, .7, GALV); vent(570.5, -174.5, r, 1.2, 1.1, .8, GALV, True); vent(574.1, -174.5, r, 1.3, .9, .8, GALV, True)
    for x, z in ((570.5, -169.5), (574.9, -169.4), (572.7, -178.3)): pipe(x, z, r)
    OBJ = "Haw_Interior"; n = hall(AX0 + .3, AX0 + 7.2 - 1.5, -173.4, ZA, f, f + 3.3, [(AX0 + d1[0], AX0 + d1[1], 1.10)], wc=srgb(120, 70, 50), fc=srgb(150, 120, 100), cc=srgb(90, 70, 60)); S("BAR", n.r(.2, n.L - .2, f + .9, f + 2.9, .02), sub=(0, 0, .66, 1)); counter(AX0 + .8, AX0 + 3.6, -171.9, -171.3, f, 1.06, col=WAL, top=srgb(70, 44, 32))
    for i in range(3): stool(AX0 + 1.1 + .9 * i, -170.8, f, BROWN); pendant(AX0 + 1.1 + .9 * i, f + 2.3, -171.6, f + 3.3, BRASS, .12)
    hall(AX0 + 5.8, AX1 - .3, -170.5, ZA, f, f + 3.3, [(AX0 + d2[0], AX0 + d2[1], .35)], "FLOORC", srgb(220, 206, 190)); S("LOBBY", Wall((AX0 + 5.8, -170.5), (AX1 - .3, -170.5)).r(.2, 4.2, f, f + 2.9, .02))


# ------------------------------------------------------------------------------------------------ 4609-4615: Zach's Shack
def bay_window(w, a, b, v0, v1, d=.72):
    """White lapped bay on the upper floor with dark double-hung sash."""
    for u, o in ((a, -1), (b, 1)):
        q = Wall(w.xz(u, 0 if o < 0 else d), w.xz(u, d if o < 0 else 0)); h = (.14, d - .14, v0 + .85, v1 - .35); q.skin("LAP", 0, d, v0, v1, [h], 0, SIDEW); frame(q, h, -.03, (), ((h[2] + h[3]) / 2,), BLACK, g="HW_GlassTint"); S("APT1", q.r(h[0], h[1], h[2], h[3], -.08), mul(WHITE, .7))
    m = (a + b) / 2; hs = [(a + .22, m - .06, v0 + .85, v1 - .35), (m + .06, b - .22, v0 + .85, v1 - .35)]; w.skin("LAP", a, b, v0, v1, hs, d, SIDEW)
    for i, h in enumerate(hs):
        h2 = (h[0], h[1], h[2], h[3]); q = Wall(w.xz(0, d), w.xz(w.L, d)); sash(q, h2, i * 2 + int(a), (), ((h[2] + h[3]) / 2,), BLACK, "PAINT", SIDEW, .06); trim(q, h2, .07, WHITE, .025)
    T("PAINT", [w.p(a, v0, 0), w.p(b, v0, 0), w.p(b, v0, d), w.p(a, v0, d)], mul(SIDEW, .9), -UP, w.u); w.b("PAINT", a - .05, b + .05, v1 - .14, v1, 0, d + .05, WHITE); w.b("PAINT", a - .03, b + .03, v0, v0 + .12, d, d + .03, WHITE, ends=False, bottom=True)


def build_zachs():
    global OBJ
    OBJ = "Haw_ZachsShack"; f, lo = FB, FB - .25; z0, zl = RINGS["B"][2][1], RINGS["B"][0][1]; top = f + 6.95; s = front(BX0, BX1, ZB); S_, e, n, w = box_ring(BX0, BX1, z0, ZB); hd = f + 2.72
    shop, green, dr = (4.55, 9.48, lo, f + 3.86), (1.78, 4.30, lo, f + 3.60), (.52, 1.52, lo, f + 2.75); s.skin("BRICK", 0, s.L, lo, top, [shop, green, dr], 0, BUFF)
    for q in (e, n, w): q.q("BRICK", 0, q.L, lo, top, 0, mul(BUFF, .80)); solid(q, 0, q.L, Y_SKIRT, top, -.25, .02)
    # Zach's: pale blue timber front, royal blue knee wall, painted fascia with the hot dog
    a, b, d0, d1 = 4.55, 9.48, 6.20, 7.52
    for h, g in (((a, d0, lo, hd), (a + .14, d0 - .12, f + .82, hd - .10)), ((d1, b, lo, hd), (d1 + .12, b - .14, f + .82, hd - .10))):
        s.q("PAINT", h[0], h[1], lo, f + .74, -.03, ROYAL); frame(s, (h[0], h[1], f + .74, hd), -.03, (), (), SKY, .13, both=True); s.b("PAINT", h[0] - .03, h[1] + .03, f + .72, f + .80, -.03, .07, SKY, bottom=True)
    s.b("PAINT", a, b, hd, f + 3.86, -.10, .05, SKY, bottom=True); S("ZFASC", s.r(a + .03, b - .03, hd + .03, f + 3.84, .058)); entry(s, d0, d1, f, hd, 1.15, (d0 + .22, d1 - .16), "Zach's Shack", "PAINT", SKY, ROYAL, hinge=1)
    S("HOTDOG", s.r(d1 + .30, d1 + 1.45, f + 1.62, f + 2.46, -.14)); S("OPEN", s.r(a + .22, a + .78, f + 2.15, f + 2.45, -.14)); S("BEER", s.r(a + .62, a + 1.34, f + 1.30, f + 2.02, -.14)); blade(s, 4.42, f + 3.42, f + 4.30, .25, 1.98, "ZBLADE", th=.20, col=CREAM); flood(s, 7.1, f + 4.0)
    # the mint green shop front next door and the flats' door
    a, b = green[:2]; s.skin("VSIDE", a, b, lo, green[3], [(a + 1.42, b - .12, lo, f + 2.15)], -.04, TEAL); s.b("PAINT", a + .12, a + 1.25, f + .55, f + 2.45, -.04, .02, RED, bottom=True); s.b("PAINT", a, b, green[3] - .15, green[3], -.04, .05, TEAL, bottom=True)
    s.q("PAINT", a + 1.42, b - .12, lo, f + 2.15, -.22, BLACK); [s.b("PAINT", a + 1.42 + .2 * i, a + 1.45 + .2 * i, f + .05, f + 2.10, -.22, -.19, GREYST, ends=False, top=False) for i in range(6)]
    a, b = dr[:2]; s.reveal("PAINT", dr, .12, WHITE, sill=False); s.q("PAINT", a, b, lo, f + .05, -.12, WHITE); frame(s, (a, b, f, dr[3]), -.12, (), (f + 2.1,), WHITE, .12, g="HW_GlassTint"); S("APT2", s.r(a, b, f, dr[3], -.20), mul(WHITE, .6)); trim(s, dr, .10, WHITE, sill=False)
    solids(s, [(d0, d1, hd)], top); bay_window(s, 1.05, 3.85, f + 4.00, f + 6.75); bay_window(s, 5.55, 8.75, f + 4.00, f + 6.75); S("SHACKB", [s.p(9.36, f - .02, .30), s.p(10.28, f - .02, .30), s.p(10.28, f + 2.35, .07), s.p(9.36, f + 2.35, .07)]); S("SHACKB", [s.p(10.28, f - .02, .28), s.p(9.36, f - .02, .28), s.p(9.36, f + 2.35, .05), s.p(10.28, f + 2.35, .05)], mul(SKY, .3)); mark("PROP", s.p(9.82, f + 1.1, .16), None, (.95, 2.3, .32)); meter(s, 9.05, f)
    # hipped roof with deep white eaves
    x0, x1, za, zb = BX0 - .30, BX1 + .30, z0 - .3, ZB + .95; E4 = box_ring(x0, x1, za, zb); i = 2.1; flat("PAINT", x0, x1, ZB, zb, top, WHITE, False)
    for q in E4: q.b("PAINT", 0, q.L, top, top + .20, -.1, 0, BROWN, ends=False, top=False); T("GRIT", [q.p(0, top + .20, 0), q.p(q.L, top + .20, 0), q.p(q.L - i, top + .95, -i), q.p(i, top + .95, -i)], srgb(150, 152, 160), UP + q.n * .3)
    for q, k in ((E4[1], 1), (E4[2], 1), (E4[3], 1)): T("PAINT", [q.p(0, top, 0), q.p(q.L, top, 0), q.p(q.L, top, -.32), q.p(0, top, -.32)], WHITE, -UP)
    flat("GRIT", x0 + i, x1 - i, za + i, zb - i, top + .95, srgb(140, 142, 150)); floor_mark(x0 + .3, x1 - .3, za + .3, zb - 1.0, top + .9, .4)
    for x, z in ((581.0, -177.0), (582.1, -176.0), (584.0, -178.1), (582.4, -172.6), (580.9, -169.6), (583.8, -169.8)): pipe(x, z, top + .9, .5, .08, WHITE)
    # lean-to at the back
    l0, l1 = RINGS["B"][1][0], RINGS["B"][0][0]; W3 = box_ring(l0, l1, zl, z0)
    for q in W3[1:]: q.q("VSIDE", 0, q.L, lo - .3, f + 3.0, 0, CHAR); solid(q, 0, q.L, Y_SKIRT, f + 3.0, -.2, .02)
    T("SEAM", [(l0, f + 3.0, zl), (l1, f + 3.0, zl), (l1, f + 3.6, z0), (l0, f + 3.6, z0)], CHAR, UP); q = W3[2]; q.q("PAINT", 3.9, 4.9, f - .1, f + 2.05, .03, RED); flood(q, 4.4, f + 2.3)
    OBJ = "Haw_Interior"; x = lambda u: BX0 + u; n = hall(x(4.5), x(9.8), -175.2, ZB, f, f + 3.55, [(x(d0), x(d1), 1.15)], wc=srgb(44, 50, 128), fc=srgb(190, 150, 110), cc=srgb(150, 130, 176)); S("BARZ", n.r(.1, n.L - .1, f + .75, f + 2.85, .02)); counter(x(4.9), x(7.7), -173.2, -172.5, f, 1.07, col=WAL, top=srgb(110, 62, 40))
    for i in range(3): stool(x(5.2 + .95 * i), -172.0, f, RED); pendant(x(5.2 + .95 * i), f + 2.45, -172.8, f + 3.55, OFFWHITE, .18)
    strings((x(4.6), f + 3.35, -171.9), (x(9.7), f + 3.35, -171.9), 2); strings((x(9.7), f + 3.35, -166.6), (x(9.7), f + 3.35, -171.9), 1); dining(x(8.7), -168.9, f, 0, WAL, BLACK, .8, 1)
    OBJ = "Haw_Site"; build_patio()


def build_patio():
    """Zach's back patio, off the ortho: white corrugated shelter, pergola, umbrella, ping-pong table."""
    x0, x1, z0, z1 = 578.9, 587.5, -197.6, -184.95; g = lambda x, z: dem(x, z) + .07; P = [(x0, g(x0, z1), z1), (x1, g(x1, z1), z1), (x1, g(x1, z0), z0), (x0, g(x0, z0), z0)]; T("FLAG", P, mul(WHITE, .9), UP); slab4("FLOOR", *P)
    a, b, c, d = 581.7, 587.4, -197.2, -189.9; y = g(584, -193); m = (c + d) / 2
    for zz in (c, m, d):
        for xx in (a + .1, b - .1): tube("WOOD", (xx, y - .2, zz + (.1 if zz < m else -.1 if zz > m else 0)), (xx, y + 2.5, zz + (.1 if zz < m else -.1 if zz > m else 0)), .06, .06, 4, GREYST); mark("POLE", (xx, y, zz), None, (.2, 2.5, .2))
    for p, q in ((c, c + 1.85), (c + 1.85, m), (m, m + 1.85), (m + 1.85, d)): hi = (p in (c + 1.85, m + 1.85)); u, v = (y + 3.0, y + 2.5) if hi else (y + 2.5, y + 3.0); r = [(a, u, p), (b, u, p), (b, v, q), (a, v, q)]; T("SEAM", r, WHITE, UP); T("SEAM", r, mul(WHITE, .6), -UP)
    yy = g(583.8, -195.3); box("PAINT", (583.9, yy + .74, -195.3), (2.74, .04, 1.52), srgb(40, 110, 92)); box("PAINT", (583.9, yy + .84, -195.3), (.02, .15, 1.6), WHITE); [tube("METAL", (583.9 + s, yy, -195.3 + t), (583.9 + s, yy + .72, -195.3 + t), .025, .025, 4, BLACK) for s in (-1.1, 1.1) for t in (-.6, .6)]; mark("PROP", (583.9, yy + .4, -195.3), None, (2.74, .8, 1.52))
    for x, z in ((583.2, -191.4), (585.8, -191.4), (580.2, -188.4)): picnic(x, z, g(x, z), .1, PICNIC)
    umbrella(580.2, -188.4, g(580.2, -188.4), ROYAL, 1.2); strings((a, y + 2.5, d + .1), (b, y + 2.5, d + .1), 1); strings((579.0, y + 2.4, -185.4), (587.2, y + 2.4, -189.6), 2)
    w = Wall((x1, z0), (x0, z0)); w.b("BOARD", 0, w.L, y - .4, y + 1.85, -.05, .03, RUST); w.q("BOARD", 0, w.L, y - .4, y + 1.85, -.05, mul(RUST, .8), True); solid(w, 0, w.L, y - .4, y + 1.85, -.06, .06); v = Wall((x0, z0), (x0, z1)); v.b("BOARD", 0, v.L, y - .4, y + 1.85, -.05, .03, RUST); v.q("BOARD", 0, v.L, y - .4, y + 1.85, -.05, mul(RUST, .8), True); solid(v, 0, v.L, y - .4, y + 1.85, -.06, .06); leaves(579.5, y, -196.6, 1.1, 2.2, (0, 1), 3)


# ------------------------------------------------------------------------------------------------ 4615: Toji Korean Grill House
def build_toji():
    global OBJ
    OBJ = "Haw_Toji"; f, lo = FC, FC - .25; R = RINGS["C"]; zm, zr = -189.0, R[11][1]; T0, T1, TN = 592.25, 599.95, -170.8; PX = 598.85; top, tt = f + 5.35, f + 7.65; cs, ct = f + 4.15, f + 5.20; s = front(CX0, T0, ZC); t = front(T0, T1, ZC)
    # main room, back kitchen and the low shop front on the west
    Y = top - .5; flat("MEMB", CX0 + .2, CX1 - .2, zm, TN, Y); flat("MEMB", CX0 + .2, T0, TN, ZC - .2, Y); flat("MEMB", T1, CX1 - .2, TN, ZC - .2, Y); floor_mark(CX0, CX1, zm, TN, Y); floor_mark(CX0, T0, TN, ZC, Y); floor_mark(T1, CX1, TN, ZC, Y); _, e, n, w = box_ring(CX0, CX1, zm, ZC)
    wins = [(e.L - 21.0, e.L - 19.0, f + 1.2, f + 2.5), (6.2, 8.2, f + 1.2, f + 2.5)]; e.skin("STUCCO", 2.85, e.L, lo, top, wins, 0, PEACH); [sash(e, h, i + 1, ((h[0] + h[1]) / 2,), (), BLACK, "STUCCO", PEACH) for i, h in enumerate(wins)]
    e.q("STUCCO", 0, 2.85, ct, top, 0, PEACH); e.b("PAINT", 2.85, e.L, lo, f + .35, 0, .02, BROWN, ends=False)
    for q in (n, w): q.q("STUCCO", 0, q.L, lo, top, 0, mul(PEACH, .9))
    solid(w, 0, w.L, Y_SKIRT, top, -.25, .02); solid(e, 2.85, e.L, Y_SKIRT, top, -.25, .02); solid(n, 0, n.L, Y_SKIRT, top, -.25, .02)
    for q in (e, n, w): coping(q, top, .28, CORNICE, back=Y, bc=OFFWHITE, h=.14)
    bx0, bx1 = R[14][0], R[7][0]; B = box_ring(bx0, bx1, zr, zm); tb = f + 4.35
    for q in B[1:]: q.q("STUCCO", 0, q.L, lo - .3, tb, 0, mul(PEACH, .9)); solid(q, 0, q.L, Y_SKIRT, tb, -.25, .02); coping(q, tb, .25, CORNICE, back=tb - .3)
    flat("MEMB", bx0 + .2, bx1 - .2, zr + .2, zm, tb - .3); floor_mark(bx0, bx1, zr, zm, tb - .3); B[1].q("PAINT", 3.0, 4.0, f - .2, f + 1.95, .03, CHAR)
    a, b = .95, 3.35; h = (a, b, f + .35, f + 3.05); s.skin("STUCCO", 0, s.L, lo, top, [h], 0, PEACH); s.reveal("STUCCO", h, .15, PEACH); frame(s, h, -.15, ((a + b) / 2,), (f + 1.05,), BLACK, both=True); S("CURTAIN", s.r(a, b, h[2], f + 1.05, -.19), mul(WHITE, .8)); awning(s, a - .2, b + .2, f + 3.75, f + 2.95, .95, val=False); board(s, "TOJIW", 1.75, 2.55, f + 2.73, f + 2.94, .96); coping(s, top, .28, CORNICE, back=Y, h=.38); solid(s, 0, s.L, Y_SKIRT, top, -.25, .02)
    # tower: big window, banner, hipped metal roof
    g = (1.65, 4.85, f + .30, f + 3.05); q = front(T0, PX, ZC); q.skin("STUCCO", 0, q.L, lo, cs, [g], 0, PEACH); q.reveal("STUCCO", g, .18, PEACH); frame(q, g, -.18, (2.72, 3.79), (f + 1.05,), BLACK, both=True); S("TILES", q.r(g[0], g[1], g[2], f + 1.05, -.22), srgb(190, 200, 200)); solid(q, 0, q.L, Y_SKIRT, cs, -.25, .03); q.b("STUCCO", -.15, .85, lo, cs, 0, .16, PEACH)
    awning(q, 1.45, 5.05, f + 3.85, f + 3.00, 1.0, val=False); board(q, "TOJIW", 3.85, 4.75, f + 2.78, f + 2.99, 1.01); [(box("PAINT", q.p(u, f + 2.95, .09), (.14, .42, .14), BLACK), E("warm", [q.p(u + .06 * i, f + 2.73, .09 + .06 * j) for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))], -UP)) for u in (1.15, 5.45, 6.35)]
    t.q("STUCCO", 0, t.L, ct, tt, 0, PEACH)
    for k, v in zip("enw", box_ring(T0, T1, TN, ZC)[1:]): v.q("STUCCO", 0, v.L, Y if k != "w" else top - .6, tt, 0, mul(PEACH, .95)); solid(v, 0, v.L, Y, tt, -.2, .02)
    solid(t, 0, t.L, cs, tt, -.2, .02); ov = .42; C4 = box_ring(T0 - ov, T1 + ov, TN - ov, ZC + ov)
    for v in C4: v.b("PAINT", 0, v.L, tt - .05, tt + .34, -.1, 0, CORNICE, ends=False, top=False); T("PAINT", [v.p(0, tt - .05, 0), v.p(v.L, tt - .05, 0), v.p(v.L - ov, tt - .05, -ov), v.p(ov, tt - .05, -ov)], mul(CORNICE, .8), -UP); v.q("PAINT", .1, v.L - .1, tt + .34, tt + .36, 0, CORNICE)
    flat("MEMB", T0 - ov, T1 + ov, TN - ov, ZC + ov, tt + .34); floor_mark(T0 - ov, T1 + ov, TN - ov, ZC + ov, tt + .34); k0, k1, k2, k3 = T0 + .5, T1 - .5, TN + .35, ZC - .35
    ap = ((k0 + k1) / 2, tt + 2.45, (k2 + k3) / 2)
    for v in box_ring(k0, k1, k2, k3): v.q("PAINT", 0, v.L, tt + .34, tt + .92, 0, WHITE); T("SEAM", [v.p(-.1, tt + .90, .1), v.p(v.L + .1, tt + .90, .1), ap], srgb(74, 78, 84), UP + v.n * .2)      # white upstand, then a pyramid of dark standing seam
    signbox(t, "TOJI", 2.35, 5.25, f + 5.75, f + 7.20, .02, .06, WHITE); flood(t, 3.8, f + 5.45)
    # the long canopy with its cut corner, the column and the recessed entrance
    zc = -164.15; P = [(CX0 + 3.0, ZC), (CX0 + 3.0, zc), (CX1 - .75, zc), (CX1 + .35, zc - 1.05), (CX1 + .35, -168.45), (CX1, -168.45)]
    for a, b in zip(P, P[1:]): v = Wall(a, b); v.q("STUCCO", 0, v.L, cs + .10, ct - .14, 0, PEACH); v.b("PAINT", -.02, v.L + .02, ct - .14, ct, -.1, .04, CORNICE, ends=False, bottom=True); v.b("PAINT", -.02, v.L + .02, cs, cs + .12, -.1, .03, CORNICE, ends=False, bottom=True)
    top_ = [(x, ct, z) for x, z in P[:-1]] + [(CX1 + .35, ct, -168.45), (CX1 - 2.1, ct, -168.45), (CX1 - 2.1, ct, ZC)]; top_ = [p for i, p in enumerate(top_) if p not in top_[:i]]
    T("MEMB", [(CX0 + 3.0, ct, ZC), (CX0 + 3.0, ct, zc), (CX1 - .75, ct, zc), (CX1 - .75, ct, ZC)], GREYST, UP); T("MEMB", [(CX1 - .75, ct, zc), (CX1 + .35, ct, zc - 1.05), (CX1 + .35, ct, -168.45), (CX1 - .75, ct, -168.45)], GREYST, UP)
    T("STUCCO", [(CX0 + 3.0, cs, ZC), (CX0 + 3.0, cs, zc), (CX1 - .75, cs, zc), (CX1 - .75, cs, ZC)], srgb(206, 176, 140), -UP); T("STUCCO", [(CX1 - .75, cs, zc), (CX1 + .35, cs, zc - 1.05), (CX1 + .35, cs, -168.45), (CX1 - .75, cs, -168.45)], srgb(206, 176, 140), -UP); T("STUCCO", [(PX, cs, ZC), (CX1 - .75, cs, ZC), (CX1 - .75, cs, -168.45), (PX, cs, -168.45)], srgb(206, 176, 140), -UP)
    cx, cz = 601.35, -165.95; y = walk(cx, cz); box("STUCCO", (cx, y + .50, cz), (.66, 1.10, .66), PEACH); tube("STUCCO", (cx, y + 1.05, cz), (cx, cs - .18, cz), .24, .22, 12, PEACH); box("PAINT", (cx, cs - .09, cz), (.62, .18, .62), CORNICE, skip="t"); mark("POLE", (cx, y, cz), None, (.66, cs - y, .66))
    v = Wall((PX, ZC), (PX, -168.45)); v.q("STUCCO", 0, v.L, lo, cs, 0, mul(PEACH, .9), True); solid(v, 0, v.L, Y_SKIRT, cs, -.05, .20); k = front(PX, CX1, -168.45); da, db = .35, 1.45; frame(k, (da - .1, db + 1.2, f, f + 3.05), 0, (da, db), (f + 2.3,), BLACK, door=(da, db, f + 2.3), both=True); k.skin("STUCCO", 0, k.L, lo, cs, [(da - .1, db + 1.2, lo, f + 3.05)], 0, PEACH); leaf(k, da + .02, 0, 1.0, f, BLACK, hgt=2.25)
    solids(k, [(da, db, f + 2.3)], cs); DOORS.append(("Toji", PX + .9, ZC - .05, f, -171.4)); p = [(PX, walk(PX, ZC) + .012, ZC), (CX1, walk(CX1, ZC) + .012, ZC), (CX1, f, -168.45), (PX, f, -168.45)]; T("FLAG", p, WHITE, UP); slab4("FLOOR", *p, lap=.1)
    vn = lambda x, z, *a, **kw: vent(x, z, Y, *a, **kw); vn(594.2, -186.5, .9, 2.6, .9, GALV); vn(598.4, -186.6, 1.1, .9, .8, GALV); vn(592.6, -178.9, 1.7, 1.3, 1.0, GALV, fan=True); vn(594.0, -175.0, 2.0, 1.5, 1.1, GALV, fan=True); vn(590.3, -177.5, .5, 3.6, .6, GALV)
    for x, z in ((591.0, -183.5), (593.4, -183.5), (595.2, -183.5), (596.8, -180.3), (591.0, -171.0), (591.0, -167.6)): pipe(x, z, Y, .5)
    # covered patio on the east lobe of the survey
    u0, u1, v0, v1 = bx1 + .12, R[9][0], zr, R[9][1]; y = dem(u0, v1) + .05; yr = y + 2.75
    for v, r in ((Wall((u0, v1), (u1, v1)), 1), (Wall((u1, v1), (u1, v0)), 1), (Wall((u1, v0), (u0, v0)), 1)): v.b("PAINT", 0, v.L, yr - .22, yr, -.06, 0, WHITE)
    mx = (u0 + u1) / 2
    for p in ([(u0, yr, v1), (mx, yr + .75, v1), (mx, yr + .75, v0), (u0, yr, v0)], [(u1, yr, v1), (mx, yr + .75, v1), (mx, yr + .75, v0), (u1, yr, v0)]): T("SEAM", p, WHITE, UP, axis=(0, 0, 1)); T("SEAM", p, mul(WHITE, .6), -UP, axis=(0, 0, 1))
    for z in (v1 - .1, (v0 + v1) / 2, v0 + .1): x = u1 - .1; tube("PAINT", (x, y - .2, z), (x, yr, z), .05, .05, 5, WHITE); mark("POLE", (x, y, z), None, (.15, 2.7, .15))
    p = [(u0, y + .01, v1), (u1, dem(u1, v1) + .06, v1), (u1, dem(u1, v0) + .06, v0), (u0, dem(u0, v0) + .06, v0)]; T("FLAG", p, mul(WHITE, .92), UP); slab4("FLOOR", *p); strings((u0 + .1, yr - .05, v1 - .05), (u1 - .1, yr - .05, v1 - .05), 1)
    for z in (-193.4, -197.2): dining(mx, z, dem(mx, z) + .07, 0, BLACK, RED, 1.15, 2)
    for x, c in ((603.9, srgb(232, 120, 104)), (606.1, srgb(96, 170, 176))): umbrella(x, -189.4, dem(x, -189.4) + .02, c, 1.15); table(x + .42, -189.4, dem(x, -189.4) + .02, .42, WHITE)
    OBJ = "Haw_Signage"; lw = Wall(P[1], P[2]); [word(lw, c, 0, cs + .22, .62, g_, k_, .07, .01, "hum", 2, .24, u, .03) for c, u, g_, k_ in (("T", .55, "wine", MAROON2), ("O", 1.17, "cream", OFFWHITE), ("J", 1.95, "wine", MAROON2), ("I", 2.52, "wine", MAROON2))]; board(Wall(P[2], P[3]), "TOJIW", .25, 1.25, cs + .42, cs + .74, .012)
    OBJ = "Haw_Interior"; n = hall(CX0 + .3, PX - .12, -174.6, ZC, f, f + 3.9, (), "FLOORC", srgb(120, 78, 56), srgb(120, 110, 104), srgb(60, 52, 50)); S("GRILL", n.r(.2, 5.2, f + .5, f + 3.0, .02)); S("GRILL", n.r(5.4, n.L - .2, f + .5, f + 3.0, .02))
    flat("FLOORC", PX - .12, CX1 - .3, -174.6, -168.5, f, srgb(120, 110, 104)); floor_mark(PX - .12, CX1 - .3, -174.6, -168.45, f); flat("PLASTER", PX - .12, CX1 - .3, -174.6, -168.5, f + 3.9, srgb(60, 52, 50), False); w2 = Wall((PX - .12, -174.6), (CX1 - .3, -174.6)); w2.q("PLASTER", 0, w2.L, f, f + 3.9, 0, srgb(120, 78, 56)); solid(w2, 0, w2.L, f, f + 3.9, -.2, .02); w3 = Wall((CX1 - .3, -174.6), (CX1 - .3, -168.5)); w3.q("PLASTER", 0, w3.L, f, f + 3.9, 0, srgb(120, 78, 56))
    for x in (590.0, 595.3):
        for z in (-167.7, -170.6): dining(x, z, f, 0, CHAR, BLACK, 1.25, 2); tube("METAL", (x, f + 1.55, z), (x, f + 3.9, z), .06, .06, 6, BRASS); tube("METAL", (x, f + 1.40, z), (x, f + 1.58, z), .19, .07, 8, BRASS); E("amber", [(x + .17 * math.cos(q), f + .775, z + .17 * math.sin(q)) for q in np.arange(8) * math.pi / 4], UP)


# ------------------------------------------------------------------------------------------------ 4635: Por Que No? Taqueria
def capstrip(w, a, b, t=.30, h=.11, col=OFFWHITE, ends=True):
    """Coping along a straight, possibly sloping, run from (u, v) to (u, v)."""
    (u0, v0), (u1, v1) = a, b; T("PAINT", [w.p(u0, v0 - h, .05), w.p(u1, v1 - h, .05), w.p(u1, v1, .05), w.p(u0, v0, .05)], col, w.n); T("PAINT", [w.p(u0, v0, .05), w.p(u1, v1, .05), w.p(u1, v1, -t), w.p(u0, v0, -t)], col, UP); T("PAINT", [w.p(u0, v0 - h, -t), w.p(u1, v1 - h, -t), w.p(u1, v1, -t), w.p(u0, v0, -t)], col, -w.n)
    for (u, v), o in (((u0, v0), -w.u), ((u1, v1), w.u)) if ends else (): T("PAINT", [w.p(u, v - h, .05), w.p(u, v, .05), w.p(u, v, -t), w.p(u, v - h, -t)], col, o)


def build_pqn():
    global OBJ
    OBJ = "Haw_PorQueNo"; f, lo = FD, FD - .25; z0 = RINGS["D"][0][1]; s = front(DX0, DX1, ZD); L = s.L; side, sh, pk = f + 4.95, f + 5.32, f + 5.70; a0, a1, a2 = 2.05, 4.55, 6.85; roof = f + 4.45
    _, e, n, w = box_ring(DX0, DX1, z0, ZD)
    for q in (e, n, w): q.q("PBRICK", 0, q.L, lo - .3, side, 0, TURQ); solid(q, 0, q.L, Y_SKIRT, side, -.25, .02); coping(q, side, .28, OFFWHITE, back=roof, bc=OFFWHITE)
    flat("MEMB", DX0 + .2, DX1 - .2, z0 + .2, ZD - .2, roof); floor_mark(DX0, DX1, z0, ZD, roof)
    A, D, B = (.72, 3.98, f + .95, f + 3.32), (4.55, 5.72, lo, f + 2.90), (5.98, 8.55, f + .85, f + 3.32); s.skin("STUCCO", 0, L, lo, side, [A, D, B], 0, TURQ); g = [(a0, side), (a2, side), (a2, sh), (a1, pk), (a0, sh)]; T("STUCCO", [s.p(*p) for p in g], TURQ, s.n); T("STUCCO", [s.p(*p, -.25) for p in g], OFFWHITE, -s.n); s.q("STUCCO", 0, L, roof, side, -.25, OFFWHITE, True)
    capstrip(s, (-.05, side), (a0, side)); capstrip(s, (a2, side), (L + .05, side)); capstrip(s, (a0 - .05, sh), (a1, pk)); capstrip(s, (a1, pk), (a2 + .05, sh))
    for u, o in ((a0, -1), (a2, 1)): T("STUCCO", [s.p(u, side, 0), s.p(u, side, -.25), s.p(u, sh, -.25), s.p(u, sh, 0)], TURQ, s.u * o)
    for h in (A, B):                                    # two roll-up garage doors, three lights wide and four high
        s.reveal("STUCCO", h, .16, TURQ2); frame(s, h, -.16, [h[0] + (h[1] - h[0]) * k / 3 for k in (1, 2)], [h[2] + (h[3] - h[2]) * k / 4 for k in (1, 2, 3)], OFFWHITE, .075, both=True); s.b("WOOD", h[0] - .05, h[1] + .05, h[2] - .09, h[2], 0, .10, TURQ2, bottom=True)
    entry(s, D[0], D[1], f, D[3], .55, (D[0] + .10, D[1] - .10), "Por Que No?", "PAINT", TURQ2, TURQ2, hinge=0, soff=TURQ2); solids(s, [(D[0], D[1], D[3])], side)
    # the street-facing bric-a-brac: lettered band, scroll iron, tin canopy, carved panels, frames, lantern, conduit
    for a, b, q in ((.25, 3.75, (0, 0, .5, 1)), (4.75, 9.1, (.5, 0, 1, 1))): s.b("PAINT", a, b, f + 4.16, f + 4.34, 0, .03, OFFWHITE, bottom=True); S("VIDA", s.r(a, b, f + 4.165, f + 4.335, .034), sub=q)
    board(s, "IRON", 1.35, 3.75, f + 3.42, f + 3.72, .05); q = [s.p(D[0] - .22, f + 2.62, .78), s.p(D[1] + .22, f + 2.62, .78), s.p(D[1] + .22, f + 2.86, .02), s.p(D[0] - .22, f + 2.86, .02)]; T("SEAM", q, srgb(196, 176, 160), UP); T("WOOD", q, mul(WAL, .6), -UP); s.b("WOOD", D[0] - .24, D[1] + .24, f + 2.48, f + 2.62, .70, .78, mul(WAL, .7), bottom=True); S("N4635", s.r(4.90, 5.35, f + 2.28, f + 2.46, -.49))
    board(s, "CARVE", 4.12, 4.42, f + .15, f + 1.35, .03); s.b("WOOD", 4.10, 4.42, f + 1.45, f + 2.75, .01, .06, RUST, bottom=True)
    for a, b, c, d, k in ((.85, 1.45, 4.40, 4.66, RUST), (2.3, 3.0, 4.42, 4.86, srgb(190, 170, 150)), (1.72, 1.90, 4.38, 4.74, TERRA), (6.15, 6.75, 4.52, 4.84, GREYST), (7.0, 8.2, 3.62, 3.90, srgb(150, 150, 146)), (6.2, 8.4, 3.36, 3.48, RUST)): s.b("WOOD", a, b, f + c, f + d, 0, .05, k, bottom=True)
    for u in (.18, .34): tube("METAL", s.p(u, f - .1, .06), s.p(u, f + 4.5, .06), .035, .035, 5, TURQ2)
    box("PAINT", s.p(.28, f + 1.15, .12), (.38, .75, .22), TURQ2); board(s, "IRON", 8.78, 9.12, f + 1.2, f + 3.3, .04); box("PAINT", s.p(8.95, f + 3.55, .16), (.17, .34, .17), BLACK); E("amber", s.r(8.89, 9.01, f + 3.42, f + 3.66, .25)); meter(s, 8.75, f)
    # the two-tier cabinet sign: TACOS over the name, with chasing bulbs
    OBJ = "Haw_Signage"; u = 4.28; blade(s, u, f + 3.02, f + 3.86, .30, 2.12, "PQN", arm=False, th=.30, col=srgb(146, 190, 196)); blade(s, u, f + 4.02, f + 4.56, .22, 1.22, "TACOS", arm=False, th=.30, col=srgb(146, 190, 196)); a = [s.p(u, f + 3.86, .1), s.p(u, f + 5.35, .1), s.p(u, f + 4.56, 1.15), s.p(u, f + 3.86, 1.15)]
    for o in (-1, 1): T("PAINT", [p + s.u * o * .10 for p in a], srgb(146, 190, 196), s.u * o)
    T("PAINT", [a[1] - s.u * .1, a[1] + s.u * .1, a[2] + s.u * .1, a[2] - s.u * .1], srgb(146, 190, 196), UP + s.n); tube("STEEL", s.p(u, f + 4.9, 0), s.p(u, f + 3.9, 1.9), .008, .008, 3, BLACK); tube("STEEL", s.p(u - .9, f + 4.5, 0), s.p(u, f + 3.9, 1.9), .008, .008, 3, BLACK)
    for i in range(11): c = s.p(u, f + 2.95, .42 + .16 * i); tube("PAINT", c, c - UP * .09, .045, .02, 5, sw="warm")
    for i in range(5): c = s.p(u, f + 3.14 + .15 * i, 2.16); tube("PAINT", c, c + s.n * .08, .045, .02, 5, sw="warm")
    OBJ = "Haw_Interior"; x = lambda u: DX0 + u; c = f + 4.1; n = hall(x(.3), x(L - .3), -177.2, ZD, f, c, [(x(D[0]), x(D[1]), .55)], "FLOORC", srgb(40, 92, 104), srgb(168, 110, 84), srgb(70, 44, 36)); S("ALTAR", n.r(.15, n.L - .15, f + .95, f + 3.3, .02)); counter(x(4.6), x(8.9), -174.6, -173.8, f, 1.05, "TILES", OFFWHITE, srgb(150, 70, 44))
    e = Wall((x(L - .3), -177.2), (x(L - .3), ZD - .1)); S("ALTAR", e.r(4.2, 10.6, f + 1.1, f + 3.2, .02), sub=(.0, 0, 1, 1)); w = Wall((x(.3), ZD - .1), (x(.3), -177.2)); S("ALTAR", w.r(.6, 7.0, f + 1.1, f + 3.2, .02)); S("MENU", n.r(6.4, 8.4, f + 2.0, f + 3.6, .05))
    for a, z in ((1.5, -168.3), (1.5, -170.6), (3.3, -169.4), (3.3, -172.0), (7.4, -168.3), (7.4, -170.7)): dining(x(a), z, f, 0, (RED, TEAL, GOLD)[int(a * 7 + z) % 3], WAL, 1.1, 2); pendant(x(a), f + 2.55, z, c, (BRASS, TERRA)[int(z) % 2], .15)
    for z in (-167.2, -169.9, -172.6): strings((x(.35), c - .15, z), (x(L - .35), c - .15, z), 2)


# ------------------------------------------------------------------------------------------------ 4703: charred timber and white panels, four storeys
def build_4703():
    global OBJ
    OBJ = "Haw_4703"; X1 = EX1; z0 = RINGS["E"][0][1]; U = lambda x: x - EX0; s = front(EX0, X1, ZE); lo = 54.70; B1, B2, B3 = E_LV; r0, r1, dr = 658.05, 661.05, 1.30; tx, tz = 633.45, -170.9     # recess; terrace corner
    # upper floors, white half. Windows were read off one photograph through its perspective: (west, east, kind), t = timber infill
    W2 = [(629.1, 630.7, 1), (632.0, 634.9, 2), (635.3, 637.6, 2), (637.6, 638.5, "t"), (638.5, 639.5, 0), (640.1, 641.1, 0), (642.7, 644.9, 2), (645.8, 648.1, 2), (649.3, 650.3, 0), (650.3, 651.9, "t"), (651.9, 653.1, 0), (654.9, 657.7, 2)]
    W3 = [(629.0, 629.8, 0), (629.8, 631.5, "t"), (631.5, 634.4, 2), (635.2, 637.5, 2), (637.5, 638.7, "t"), (638.7, 639.7, 0), (640.1, 641.1, 0), (641.1, 642.7, "t"), (642.7, 644.9, 2), (645.7, 648.1, 2), (649.5, 650.7, 0), (652.2, 653.3, 0), (653.3, 655.1, "t"), (655.1, 657.7, 2)]
    W4 = [(634.1, 636.2, 2), (637.6, 638.6, 0), (638.6, 640.0, "t"), (640.0, 641.0, 0), (642.6, 644.9, 2), (645.7, 648.0, 2), (649.5, 650.6, 0), (650.6, 652.2, "t"), (652.2, 653.4, 0), (655.2, 657.7, 2)]
    k = 0; hs = []
    for y, row in ((B1, W2), (B2, W3), (B3, W4)):
        for a, b, q in row:
            h = (U(a), U(b), y + .62, y + 2.42)
            if q == "t": s.q("BOARD", *h, .012, RUST if k % 2 else mul(CHARW, 1.5)); continue
            hs.append(h); k += 1; sash(s, h, k * 3 + int(y), [h[0] + (h[1] - h[0]) * i / (q + 1) for i in range(1, q + 1)], (y + 1.15,) if q else (), BRONZE, "PANEL", PANELW, .09)
    s.skin("PANEL", 0, U(r0), B1, B3 + .92, hs, 0, PANELW); s.skin("PANEL", U(tx), U(r0), B3 + .92, E_TOP, [h for h in hs if h[2] > B3], 0, PANELW)
    # timber slot with the flats' entrance
    b = front(r0, r1, ZE - dr); hb = [(.95, 2.15, y + .35, y + 2.45) for y in E_LV]; b.skin("BOARD", 0, b.L, FE3 + 3.3, E_TOP, hb, 0, CHARW); [sash(b, h, i + 2, (), (), BRONZE, "BOARD", CHARW, .08) for i, h in enumerate(hb)]
    for x, o in ((r0, 1), (r1, -1)): T("PANEL", [(x, FE3 + 3.3, ZE), (x, FE3 + 3.3, ZE - dr), (x, E_TOP, ZE - dr), (x, E_TOP, ZE)], PANELW if o > 0 else PANELG, (o, 0, 0))
    # grey half with the garage
    G2 = [(666.3, 667.7), (669.7, 672.5), (673.8, 677.0)]; hg = [(U(a), U(c), y + (.35 if i == 0 else .62), y + 2.42) for y in E_LV for i, (a, c) in enumerate(G2)]; ga = (U(669.6), U(674.4), lo, FE3 + 3.05); s.skin("PANEL", U(r1), s.L, lo, E_TOP, hg + [ga], 0, PANELG)
    for i, h in enumerate(hg): sash(s, h, i * 7 + 1, () if i % 3 == 0 else (h[0] + (h[1] - h[0]) * .5,), (), BRONZE, "PANEL", PANELG, .09)
    for a, c, v in ((661.05, 662.0, B2 + .2), (662.2, 665.4, B3 - .1), (667.9, 669.5, B1 + .7), (674.0, 677.4, B1 - .35), (672.7, 673.7, B2 + .6)): s.q("PANEL", U(a), U(c), v, v + .75, .012, PANELD)
    s.reveal("CONCRETE", ga, 5.5, GREYST, sill=False); g = front(EX0, X1, ZE - 5.5); g.q("PAINT", ga[0], ga[1], lo, ga[3], 0, CHAR); E("amber", [s.p(ga[0] + .3, ga[3] - .02, -1.2), s.p(ga[1] - .3, ga[3] - .02, -1.2), s.p(ga[1] - .3, ga[3] - .02, -1.05), s.p(ga[0] + .3, ga[3] - .02, -1.05)], -UP)
    p = [(669.6, walk(669.6, ZE) + .012, ZE), (674.4, walk(674.4, ZE) + .012, ZE), (674.4, FE3 - .05, ZE - 5.5), (669.6, FE3 - .05, ZE - 5.5)]; T("FLAG", p, mul(WHITE, .8), UP); slab4("FLOOR", *p); solid(g, ga[0], ga[1], lo - .3, ga[3], -.2, .02); [solid(s, u - .1, u + .1, lo, ga[3], -5.5, 0) for u in (ga[0] - .1, ga[1] + .1)]
    # the other three sides, parapet, terrace
    _, e, n, w = box_ring(EX0, X1, z0, ZE); hn = [(3.2 + 10.0 * i, 6.4 + 10.0 * i, y + .6, y + 2.35) for i in range(5) for y in E_LV]; n.skin("PANEL", 0, n.L, B1, E_TOP, hn, 0, PANELW); n.q("BOARD", 0, n.L, lo - .6, B1, 0, CHARW)
    for i, h in enumerate(hn): frame(n, h, -.05, ((h[0] + h[1]) / 2,), (), BRONZE, g="HW_GlassTint"); S(f"APT{(i * 5 + i // 3) % 4}", n.r(h[0], h[1], h[2], h[3], -.12), mul(WHITE, (.9, .5, .7)[i % 3]))
    he = [(5.0 + 7.0 * i, 6.6 + 7.0 * i, y + .6, y + 2.35) for i in range(3) for y in E_LV]; e.skin("PANEL", 0, e.L, lo, E_TOP, he, 0, PANELG)
    for i, h in enumerate(he): frame(e, h, -.05, (), (), BRONZE, g="HW_GlassTint"); S(f"APT{(i * 3) % 4}", e.r(h[0], h[1], h[2], h[3], -.12), mul(WHITE, .6))
    v = w.L - (ZE - tz); w.q("PANEL", 0, w.L, B1, B3 + .92, 0, PANELG); w.q("PANEL", 0, v, B3 + .92, E_TOP, 0, PANELG); w.q("PANEL", v - 6.0, v - 3.2, B2 + .4, B2 + 1.9, .012, PANELD); w.q("PANEL", 3.0, 6.0, B3 + .5, B3 + 2.0, .012, PANELD); w.q("BOARD", 0, w.L, lo - .6, B1, 0, CHARW)
    for q, t in ((e, E_TOP), (n, E_TOP), (w, E_TOP)): solid(q, 0, q.L if q is not w else v, Y_SKIRT, t, -.25, .02); coping(q if q is not w else Wall(w.xz(0), w.xz(v)), t, .25, PANELD, back=E_ROOF, bc=PANELW, e1=1 if q is not w else 0, e0=1)
    solid(w, v, w.L, Y_SKIRT, B3 + .92, -.25, .02); tw, tn = Wall((tx, ZE), (tx, tz)), Wall((EX0, tz), (tx, tz))  # walls round the terrace
    tw.q("PANEL", 0, tw.L, B3, E_TOP, 0, PANELW); tn.skin("PANEL", 0, tn.L, B3, E_TOP, [(1.2, 3.9, B3 + .05, B3 + 2.35)], 0, PANELW); frame(tn, (1.2, 3.9, B3 + .05, B3 + 2.35), -.05, (2.55,), (), BRONZE, g="HW_GlassTint"); S("APT0", tn.r(1.2, 3.9, B3 + .05, B3 + 2.35, -.12)); solid(tw, 0, tw.L, B3, E_TOP, -.2, .02); solid(tn, 0, tn.L, B3, E_TOP, -.2, .02)
    flat("BOARD", EX0 + .15, tx, tz, ZE - .15, B3 + .03, mul(RUST, 1.2)); floor_mark(EX0, tx, tz, ZE, B3 + .03)
    for q in (front(EX0, tx, ZE), Wall((EX0, tz), (EX0, ZE))): coping(q, B3 + .92, .15, PANELD, back=B3, bc=PANELW)
    for a, c in (((EX0 + .1, tz), (EX0 + .1, ZE - .1)), ((EX0 + .1, ZE - .1), (tx, ZE - .1))): tube("PAINT", (a[0], B3 + 2.85, a[1]), (c[0], B3 + 2.85, c[1]), .09, .09, 4, BRONZE)
    tube("PAINT", (EX0 + .1, B3, ZE - .1), (EX0 + .1, B3 + 2.9, ZE - .1), .08, .08, 4, BRONZE); strings((EX0 + .2, B3 + 2.8, tz + .3), (tx, B3 + 2.8, ZE - .2), 1); dining(630.6, -168.4, B3 + .03, .4, RUST, CHAR, 1.1, 1); planter(EX0 + .5, tx - .3, ZE - .75, ZE - .35, B3 + .03, .45, (1, 2), CHAR)
    flat("MEMB", tx, r0, tz, ZE - .1, E_ROOF); flat("MEMB", r0, r1, tz, ZE - dr - .1, E_ROOF); flat("MEMB", r1, X1, tz, ZE - .1, E_ROOF); flat("MEMB", EX0, X1, z0, tz, E_ROOF); floor_mark(EX0, X1, z0, tz, E_ROOF); floor_mark(tx, X1, tz, ZE, E_ROOF)
    for a, c, z in ((tx, r0, ZE), (r0, r1, ZE - dr), (r1, X1, ZE)): coping(front(a, c, z), E_TOP, .25, PANELD, e0=0, e1=1 if c == X1 else 0, back=E_ROOF, bc=PANELW)
    solid(s, U(tx), s.L, B1, E_TOP, -.25, .02); solid(s, 0, U(tx), B1, B3 + .92, -.25, .02); solid(s, U(r1), ga[0], Y_SKIRT, B1, -.25, .02); solid(s, ga[1], s.L, Y_SKIRT, B1, -.25, .02)
    b2 = box_ring(660.6, 663.6, -175.9, -171.8)                                                        # stair head, condensers and vents, off the ortho
    for q in b2: q.q("PANEL", 0, q.L, E_ROOF, E_ROOF + 2.3, 0, PANELW)
    flat("MEMB", 660.6, 663.6, -175.9, -171.8, E_ROOF + 2.3); mark("BOX", (662.1, E_ROOF + 1.15, -173.85), None, (3.0, 2.3, 4.1))
    for x, z, a, c in ((632.5, -181.5, 1.4, 1.0), (641.6, -178.8, 1.5, 1.6), (651.4, -178.8, 1.5, 1.6), (661.4, -182.8, 1.5, 1.6), (639.6, -171.4, 1.3, 1.8), (651.8, -171.4, 1.3, 1.8), (659.6, -178.1, 1.5, 1.7), (671.1, -178.8, .9, 1.5)): vent(x, z, E_ROOF, a, c, .8, GALV, True)
    for x, z in ((645.0, -172.6), (656.0, -172.8), (667.5, -172.5), (634.6, -176.5), (643.0, -186.0), (669.0, -185.2), (651.0, -183.0)): pipe(x, z, E_ROOF, .6, .11)
    # ground floor: charred boards on a concrete base, steel canopies, five shop bays
    BAYS = [("win", 629.75, 632.10, FE1), ("win", 633.45, 636.45, FE1), ("win", 639.55, 644.95, FE2), ("win", 647.55, 651.95, FE2), ("win", 652.85, 655.35, FE2)]; drs = [(628.35, 629.45, FE1, "4703 flats, west", .25), (636.95, 638.35, FE1, "Baka Umai", 1.1), (645.95, 647.35, FE2, "DarSalam", 1.0), (655.75, 657.55, FE2, "4703 corner shop", 1.1)]
    hh = [(U(a), U(c), f + .42, f + 3.25) for _, a, c, f in BAYS]; dh = [(U(a), U(c), lo, f + 3.25) for a, c, f, *_ in drs]; s.skin("BOARD", 0, U(r0), lo, B1, hh + dh, 0, CHARW)
    for i, h in enumerate(hh): s.reveal("BOARD", h, .22, CHARW); n_ = max(2, round((h[1] - h[0]) / 1.15)); frame(s, h, -.22, [h[0] + (h[1] - h[0]) * j / n_ for j in range(1, n_)], (h[2] + .75, h[2] + 2.05) if i in (1, 2, 3) else (), BRONZE); s.b("CONCRETE", h[0] - .05, h[1] + .05, lo - .2, h[2], 0, .05, OFFWHITE)
    for (a, c, f, nm, d) in drs: entry(s, U(a), U(c), f, f + 3.25, d, (U(a) + .10, min(U(a) + 1.15, U(c) - .08)), nm, "BOARD", CHARW, BRONZE, dh=2.3, top=B1, soff=CHARW)
    for a, c in ((U(632.15), U(633.40)), (U(638.4), U(639.5)), (U(645.0), U(645.9))): s.q("BOARD", a, c, lo + .6, lo + 1.9, .012, RUST)
    solids(Wall(s.xz(0), s.xz(U(r0))), [(U(a), U(c), f + 3.25) for a, c, f, *_ in drs], B1, lo=Y_SKIRT)
    for a, c, f in ((629.5, 632.4, FE1), (633.2, 638.6, FE1), (639.3, 645.2, FE2), (645.6, 652.2, FE2), (652.6, 657.9, FE2)): s.b("PAINT", U(a), U(c), f + 3.32, f + 3.50, 0, 1.25, BRONZE, bottom=True); [E("warm", [s.p(U(a) + t * (c - a) + .07 * math.cos(q), f + 3.315, .6 + .07 * math.sin(q)) for q in np.arange(4) * math.pi / 2], -UP) for t in (.25, .75)]
    b = front(r0, r1, ZE - dr); f = FE3; p = [(r0, walk(r0, ZE) + .012, ZE), (r1, walk(r1, ZE) + .012, ZE), (r1, f, ZE - dr), (r0, f, ZE - dr)]; T("FLAG", p, WHITE, UP); slab4("FLOOR", *p, lap=.1); frame(b, (.15, b.L - .15, f, f + 2.95), 0, (1.62, 2.72), (f + 2.3,), BLACK, door=(1.62, 2.72, f + 2.3), both=True); leaf(b, 2.70, 0, 1.0, f, BLACK, hgt=2.25); b.b("PAINT", 0, b.L, f + 2.95, f + 3.3, -.1, .05, BRONZE, bottom=True); S("LOBBY", b.r(.25, 1.55, f + .1, f + 2.2, -.05), srgb(60, 120, 170))
    for x, o, m, k in ((r0, 1, "BOARD", CHARW), (r1, -1, "PANEL", PANELG)): T(m, [(x, lo, ZE), (x, lo, ZE - dr), (x, f + 3.3, ZE - dr), (x, f + 3.3, ZE)], k, (o, 0, 0)); v = Wall((x, ZE), (x, ZE - dr)); solid(v, 0, v.L, lo, f + 3.3, -.06, .06)
    solids(b, [(1.62, 2.72, f + 2.3)], E_TOP, d1=.02); DOORS.append(("4703 lobby", r0 + 2.17, ZE - .05, f, ZE - 4.2)); b.b("PAINT", -.1, b.L + .1, f + 3.30, f + 3.46, 0, dr + .5, BRONZE, bottom=True)
    OBJ = "Haw_Signage"; S("BAKA", s.r(U(629.85), U(632.0), FE1 + 1.55, FE1 + 2.75, -.20)); S("DARS", s.r(U(648.4), U(651.1), FE2 + 2.35, FE2 + 3.15, -.20)); blade(s, U(645.55), FE2 + 2.55, FE2 + 3.15, .2, 1.1, "DARS", arm=False, th=.14, col=BRONZE); S("OPEN", s.r(U(653.2), U(653.9), FE2 + 2.2, FE2 + 2.55, -.20)); S("OPEN", s.r(U(640.1), U(640.7), FE2 + 2.6, FE2 + 2.9, -.20))
    OBJ = "Haw_Interior"
    for x0, x1, f, rec, pic, wc, fl in ((628.35, 639.0, FE1, [(628.35, 629.45, .25), (636.95, 638.35, 1.1)], "RAMEN", srgb(96, 50, 42), "FLOORC"), (639.1, 652.35, FE2, [(645.95, 647.35, 1.0)], "CAFE", srgb(206, 170, 124), "FLOORW"), (652.45, 657.9, FE2, [(655.75, 657.55, 1.1)], "LOBBY", srgb(220, 216, 208), "FLOORC")):
        c = f + 3.9; n = hall(x0, x1, -173.0, ZE, f, c, rec, fl, wc, WHITE, srgb(96, 92, 88)); m = max(1, round(n.L / 5.0)); [S(pic, n.r(n.L * i / m + .05, n.L * (i + 1) / m - .05, f + .4, f + 3.1, .02)) for i in range(m)]
        for i in range(m): x = x0 + (n.L - 2.4) * (i + .35) / m + .9; pendant(x, f + 2.5, -169.2, c, (CHAR, BRASS)[i % 2], .2); dining(x, -169.4, f, 0, WAL, BLACK, 1.15, 2) if pic != "LOBBY" else box("WOOD", (x, f + .5, -170.4), (1.3, 1.0, .5), WAL)
    hall(658.2, 661.0, -171.6, ZE - 1.3, FE3, FE3 + 3.2, (), "FLOORC", OFFWHITE); S("LOBBY", Wall((658.2, -171.6), (661.0, -171.6)).r(.05, 2.75, FE3, FE3 + 2.6, .02))


# ------------------------------------------------------------------------------------------------ 4717-4739: JaCiva's bakery
def build_jacivas():
    global OBJ
    OBJ = "Haw_JaCivas"; f, lo = FJ, FJ - .30; s = front(JX0, PX0, ZJ); U = lambda x: x - JX0; xa, xb = 695.2, 703.4; xe = PX0 - .05; R = RINGS["F"]; zs = -180.66; zr = R[1][1]; hd = f + 2.70; t1, t2, tt, tw = f + 4.35, f + 4.60, f + 7.35, f + 5.0
    # low west shop, middle shop with the bell, two-storey house on the east
    mass(JX0, xa, zs, ZJ, lo, t1, t1 - .45, "PBRICK", YELLOW, "nw", cop=MAROON, caps="nw", hit="nw"); mass(xa, xb, zs, ZJ, lo, t2, t2 - .45, "PBRICK", YELLOW, "", cop=MAROON, caps="", hit=""); w = Wall((xa, zs), (xa, ZJ)); w.q("PBRICK", 0, w.L, t1 - .45, t2, 0, MAROON); coping(w, t2, .28, MAROON, back=t2 - .45)
    hi = box_ring(xb, xe, -178.4, ZJ); hi[3].q("VSIDE", 0, hi[3].L, t2 - .45, tt, 0, MAROON2); hi[2].q("PBRICK", 0, hi[2].L, t2 - .45, tt, 0, MAROON); hi[1].q("PBRICK", 0, hi[1].L, lo, tt, 0, MAROON); [solid(q, 0, q.L, t2 - .45, tt, -.2, .02) for q in hi[1:]]; solid(hi[1], 0, hi[1].L, Y_SKIRT, tt, -.25, .02)
    for q in (hi[1], hi[2], hi[3]): coping(q, tt, .25, MAROON2, back=tt - .5)
    T("SEAM", [(xb, tt - .5, ZJ - .1), (xe, tt - .5, ZJ - .1), (xe, tt - 1.0, -178.3), (xb, tt - 1.0, -178.3)], srgb(168, 172, 174), UP); floor_mark(xb, xe, -178.4, ZJ, tt - .55); sash(hi[3], (9.3, 10.2, f + 5.2, f + 6.3), 2, (), (), BLACK, "VSIDE", MAROON2); box("METAL", hi[3].p(10.9, f + 6.15, .25), (.6, .45, .7), GREYST)
    hs = [(U(704.75), U(705.95), f + 4.95, f + 6.65), (U(707.35), U(708.5), f + 4.95, f + 6.65)]; s.skin("PBRICK", U(xb), s.L, t2 - .5, tt, hs, 0, MAROON); [(sash(s, h, i, ((h[0] + h[1]) / 2,), (), BLACK, "PBRICK", MAROON), s.b("PBRICK", h[0] - .08, h[1] + .08, h[2] - .1, h[2], 0, .06, MAROON2, bottom=True)) for i, h in enumerate(hs)]
    for a, b, t in ((JX0, xa, t1), (xa, xb, t2), (xb, xe, tt)): coping(front(a, b, ZJ), t, .28, MAROON, back=t - .45, e0=1 if a == JX0 else 0, e1=0, h=.28 if t < tt else .12)
    s.q("PBRICK", 0, U(xa), hd, t1, 0, MAROON); s.q("PBRICK", U(xa), U(xb), hd, t2, 0, MAROON); s.q("PBRICK", U(xb), s.L, hd, t2 - .5, 0, MAROON)
    # shop fronts: cream painted brick piers and knee walls, maroon frames
    wins = [(681.6, 685.2), (688.0, 691.2), (692.9, 694.7), (695.25, 696.25), (698.0, 702.2), (703.95, 709.55)]; drs = [(685.9, 687.3, .25, "JaCiva's west"), (691.45, 692.65, .2, "JaCiva's cakes"), (696.32, 697.52, .95, "JaCiva's Bakery")]; gates = [(702.6, 703.45), (709.85, 710.55)]
    hh = [(U(a), U(b), f + (.95 if a > 695 else .55), hd - .12) for a, b in wins]; hd_ = [(U(a), U(b), lo, hd - .02) for a, b, *_ in drs] + [(U(a), U(b), lo, f + 2.2) for a, b in gates]; s.skin("PBRICK", 0, s.L, lo, hd, hh + hd_, 0, YELLOW)
    for h in hh: n_ = max(1, round((h[1] - h[0]) / 1.5)); s.reveal("PBRICK", h, .12, YELLOW); frame(s, h, -.12, [h[0] + (h[1] - h[0]) * j / n_ for j in range(1, n_)], (), MAROON, .09, both=True); s.b("PAINT", h[0] - .06, h[1] + .06, h[2] - .12, h[2], 0, .08, MAROON, bottom=True)
    for a, b, d, nm in drs: entry(s, U(a), U(b), f, hd - .02, d, (U(a) + .10, U(b) - .10), nm, "PBRICK", YELLOW, MAROON if d < .9 else MAROON2, dh=2.2, top=t1)
    for a, b in gates: s.reveal("PBRICK", (U(a), U(b), lo, f + 2.2), .25, YELLOW, sill=False); s.q("PAINT", U(a), U(b), lo, f + 2.2, -.25, MAROON2 if a < 705 else CHAR); board(s, "LATT" if a < 705 else "RAIL", U(a), U(b), f + .02, f + 2.15, -.05)
    solids(s, [(U(a), U(b), hd) for a, b, *_ in drs], t1); solid(s, U(xb), s.L, t2 - .5, tt, -.25, .02)
    # the long barrel awning, 30 m of it
    a, b = U(681.3), s.L - .02; prof = [(.03, f + 4.05), (.42, f + 3.98), (.86, f + 3.62), (1.12, f + 3.05), (1.16, f + 2.72)]
    for (d0, v0), (d1, v1) in zip(prof, prof[1:]):
        for i in range(4): p, q = a + (b - a) * i / 4, a + (b - a) * (i + 1) / 4; S("CANVR", [s.p(p, v1, d1), s.p(q, v1, d1), s.p(q, v0, d0), s.p(p, v0, d0)])
    for u, o in ((a + .01, -s.u), (b - .01, s.u)): P = [s.p(u, v, d) for d, v in prof] + [s.p(u, prof[-1][1], .03)]; T("PAINT", P, MAROON, o); T("PAINT", P, mul(MAROON, .7), -o)
    for u in np.arange(a + 1, b, 2.95): tube("STEEL", s.p(u, f + 2.76, .03), s.p(u, f + 2.76, 1.12), .016, .016, 3, GALV)
    OBJ = "Haw_Signage"

    def face(r, a, b, h):
        """Lettering centred on the steep facet of the awning."""
        m, k = V(f + 3.325, 1.012), V(.909, -.415) * h / 2; S(r, [s.p(U(a), *(m - k)), s.p(U(b), *(m - k)), s.p(U(b), *(m + k)), s.p(U(a), *(m + k))])
    face("WED", 688.6, 693.4, .52); face("JAC", 696.9, 698.5, .60); face("JBC", 698.8, 702.4, .46); face("CHO", 705.9, 709.3, .42); face("JAC", 682.6, 684.2, .60); face("JBC", 684.4, 687.4, .40)
    for r, h, k in (("JNEON", hh[3], (.08, .92, .72, .98)), ("JNEON", hh[4], (.72, .98, .60, .98)), ("OPEN", hh[5], (.06, .18, .55, .85)), ("OPEN", hh[1], (.06, .22, .6, .85))): S(r, s.r(h[0] + (h[1] - h[0]) * k[0], h[0] + (h[1] - h[0]) * k[1], h[2] + (h[3] - h[2]) * k[2], h[2] + (h[3] - h[2]) * k[3], -.20))
    # the bell on the roof, off the 2021 photograph
    OBJ = "Haw_JaCivas"; x, y, z = 696.5, t2 - .1, -166.6; box("WOOD", (x, y, z), (1.5, .14, .9), WAL)
    for p, q, r0, r1 in ((.30, .38, .40, .36), (.38, .62, .36, .24), (.62, .88, .24, .20), (.88, .96, .20, .05)): tube("METAL", (x, y + p, z), (x, y + q, z), r0, r1, 10, BRASS)
    tube("METAL", (x - .55, y + .95, z), (x + .6, y + .95, z), .035, .035, 5, BLACK, True)
    for sx in (-.48, .48):
        for sz in (-.32, .32): tube("PAINT", (x + sx, y + .05, z + sz), (x + sx, y + .95, z), .035, .035, 4, BLACK)
    for i in range(10): a0, a1 = 2 * math.pi * i / 10, 2 * math.pi * (i + 1) / 10; tube("PAINT", (x - .58, y + .95 + .46 * math.sin(a0), z + .46 * math.cos(a0)), (x - .58, y + .95 + .46 * math.sin(a1), z + .46 * math.cos(a1)), .02, .02, 3, BLACK)
    for a0 in (0, math.pi / 2): tube("PAINT", (x - .58, y + .95 - .46 * math.cos(a0), z - .46 * math.sin(a0)), (x - .58, y + .95 + .46 * math.cos(a0), z + .46 * math.sin(a0)), .016, .016, 3, BLACK)
    for x, z in ((685.9, -169.7), (690.4, -169.8), (698.7, -168.9)): vent(x, z, t1 - .45, 1.2, 1.1, .8, GALV, True)
    vent(700.9, -172.7, t2 - .45, 1.9, 1.3, 1.1, srgb(170, 186, 182), True); vent(687.3, -173.3, t1 - .45, .6, 3.8, .5, GALV)
    # bakery behind the shops, and the carport arm round the parking court
    x0, x1 = R[14][0], R[0][0]; B = box_ring(x0, x1, zr, zs); ra = tw - .4
    for q, a, b in ((B[1], 2.0, B[1].L), (B[2], 0, B[2].L), (B[3], 0, B[3].L)): q.q("STUCCO", a, b, lo - .8, tw, 0, srgb(226, 214, 186)); coping(q, tw, .25, GREYST, back=ra)
    for q in B[1:]: solid(q, 0, q.L, Y_SKIRT, tw, -.25, .02)
    q = B[0]; q.q("STUCCO", 0, q.L, t1 - .45, tw, 0, srgb(226, 214, 186)); B[1].q("STUCCO", 0, 2.0, lo - .8, tw, 0, srgb(226, 214, 186)); flat("MEMB", x0 + .2, x1 - .2, zr + .2, zs, ra); floor_mark(x0, x1, zr, zs, ra); B[3].q("VSIDE", 8.0, 10.6, lo - .2, f + 2.6, .03, GREYST)
    c0, c2, c3 = R[9][0], R[9][1], R[10][1]; yc = f + 2.85; C4 = box_ring(c0 + .05, x0, c2, c3); [q.q("STUCCO", 0, q.L, lo - .9, yc, 0, srgb(214, 206, 186)) for q in (C4[2], C4[3])]; [solid(q, 0, q.L, Y_SKIRT, yc, -.2, .02) for q in (C4[2], C4[3], C4[0])]; C4[0].skin("STUCCO", 0, C4[0].L, lo - .9, yc, [(.8, 4.6, lo - .9, f + 2.2), (6.0, 9.8, lo - .9, f + 2.2)], 0, srgb(214, 206, 186)); [C4[0].q("SEAM", a, a + 3.8, lo - .9, f + 2.2, -.12, OFFWHITE) for a in (.8, 6.0)]; [C4[0].reveal("PAINT", (a, a + 3.8, lo - .9, f + 2.2), .12, OFFWHITE, sill=False) for a in (.8, 6.0)]
    flat("MEMB", c0 - .1, x0, c2 - .1, c3 + .25, yc + .02); [q.b("PAINT", -.1, q.L + .1, yc - .18, yc + .02, 0, .12 if i != 0 else .25, OFFWHITE, ends=False, top=False, bottom=True) for i, q in enumerate((C4[0], C4[2], C4[3]))]; floor_mark(c0, x0, c2, c3, yc + .02)
    for x, z in ((697.0, -192.8), (707.7, -191.0), (707.5, -184.2), (705.3, -186.5), (695.9, -184.6)): vent(x, z, ra, 1.1, .8, .5, GALV)
    OBJ = "Haw_Interior"; c = f + 3.7; x0, x1 = JX0 + .3, 695.1; n = hall(x0, x1, -171.8, ZJ, f, c, [(a, b, d) for a, b, d, _ in drs[:2]], "FLOORC", srgb(240, 206, 196)); S("LOBBY", n.r(.4, 4.6, f + .02, f + 2.8, .02)); S("PASTRY", n.r(5.2, 9.8, f + .9, f + 2.3, .02)); counter(690.0, 694.2, -170.6, -169.9, f, .95, col=WAL, top=OFFWHITE)
    for x in (682.6, 684.2, 689.4):              # wedding cakes in the windows
        for i, r in enumerate((.26, .19, .12)): tube("PAINT", (x, f + .75 + .2 * i, -165.75), (x, f + .95 + .2 * i, -165.75), r, r, 7, OFFWHITE, True)
        tube("WOOD", (x, f, -165.75), (x, f + .75, -165.75), .22, .30, 6, WAL, True)
    x0, x1 = 695.3, 710.7; n = hall(x0, x1, -172.6, ZJ, f, c, [(a, b, d) for a, b, d, _ in drs[2:]], "FLOORC", srgb(240, 206, 196)); S("PASTRY", n.r(.3, 5.3, f + 1.0, f + 2.4, .02)); S("PASTRY", n.r(9.0, 14.6, f + 1.0, f + 2.4, .02)); S("LOBBY", n.r(5.5, 8.8, f + .02, f + 2.6, .02)); q = counter(698.2, 702.6, -169.9, -169.1, f, .92, col=MAROON, top=OFFWHITE); S("PASTRY", q.r(.05, q.L - .05, f + .96, f + 1.42, -.05), sub=(0, .5, 1, 1)); counter(704.6, 709.4, -169.9, -169.1, f, .92, col=MAROON, top=OFFWHITE)
    for x in (698.6, 700.4, 702.2, 705.6, 708.4): pendant(x, f + 2.5, -169.4, c, BRASS, .16)


# ------------------------------------------------------------------------------------------------ 4741: Apizza Scholls
def build_apizza():
    global OBJ
    OBJ = "Haw_ApizzaScholls"; f, lo = FP, FP - .32; x0, x1 = PX0, GX0 - .06; s = front(x0, x1, ZP); L = s.L; U = lambda x: x - x0; R = RINGS["F"]; zb, zr = -181.0, R[40][1]; top, tb = f + 8.05, f + 3.72; roof = top - .9
    _, e, n, w = box_ring(x0, x1, zb, ZP); hn = [(2.6 + 7.0 * i, 4.1 + 7.0 * i, f + 4.9, f + 6.4) for i in range(2)]; w.q("LAP", 0, w.L, lo, top, 0, mul(ORANGE, .9)); e.q("PBRICK", 0, e.L, lo, top, 0, BLKBR); n.skin("LAP", 0, n.L, lo - .3, top, hn, 0, ORANGE); [(sash(n, h, i, ((h[0] + h[1]) / 2,), (), WHITE, "LAP", ORANGE), trim(n, h, .09, WHITE)) for i, h in enumerate(hn)]
    for q in (e, n, w): solid(q, 0, q.L, Y_SKIRT, top, -.25, .02); coping(q, top, .28, OFFWHITE, back=roof)
    flat("MEMB", x0 + .2, x1 - .2, zb + .2, ZP - .2, roof); floor_mark(x0, x1, zb, ZP, roof)
    # orange clapboard, maroon shutters, white cornice
    up = [(712.35, 713.8, 1), (715.8, 717.85, 1), (720.15, 722.25, 1), (724.25, 725.75, 1)]; hs = [(U(a), U(b), f + 4.95, f + 6.50) for a, b, _ in up]; s.skin("LAP", 0, L, tb, f + 7.10, hs, 0, ORANGE)
    for i, h in enumerate(hs):
        m = (h[0] + h[1]) / 2; s.reveal("PAINT", h, .07, WHITE); q = [h[0] + (h[1] - h[0]) * j / 6 for j in range(1, 6)]; frame(s, h, -.07, (m,), (), WHITE, .055, g="HW_GlassTint"); [s.q("PAINT", u - .012, u + .012, h[2], h[3], -.085, WHITE) for u in q if abs(u - m) > .1]; [s.q("PAINT", h[0], h[1], h[2] + (h[3] - h[2]) * j / 4 - .012, h[2] + (h[3] - h[2]) * j / 4 + .012, -.085, WHITE) for j in (1, 2, 3)]; S(f"APT{(i * 3 + 1) % 4}", s.r(h[0] - .1, h[1] + .1, h[2] - .02, h[3] + .1, -.45)); trim(s, h, .13, WHITE, .035)
        for a, b in ((h[0] - .62, h[0] - .15), (h[1] + .15, h[1] + .62)): s.b("PAINT", a, b, h[2] - .06, h[3] + .06, 0, .035, SHUTR); [s.q("PAINT", a + .05, b - .05, h[2] + .10 + .42 * j, h[2] + .14 + .42 * j, .039, mul(SHUTR, .55)) for j in range(4)]
    for a, b in ((-.02, .12), (L - .12, L + .02)): s.b("PAINT", a, b, tb, f + 7.1, 0, .03, WHITE)
    s.run("PAINT", [(.03, f + 7.05), (.03, f + 7.45), (.12, f + 7.52), (.12, f + 7.62), (.05, f + 7.64), (.05, top - .12), (.30, top - .05), (.30, top + .02), (-.28, top + .02)], 1, 1, WHITE); T("STUCCO", s.r(.2, L - .2, roof, top + .02, -.28), OFFWHITE, -s.n); solid(s, 0, L, tb - .3, top, -.25, .03)
    for u in np.arange(.3, L, .84): s.b("PAINT", u, u + .20, top - .30, top - .08, .05, .24, WHITE, top=False, bottom=True)
    for u in (U(721.9), U(723.5)): flood(s, u, f + 4.25)
    # blue and ivory shop fronts under the long black awning
    hd = f + 3.38; s.b("PAINT", 0, L, hd, tb - .06, -.1, .02, SLATE, ends=False); s.b("PAINT", -.02, L + .02, tb - .08, tb + .10, 0, .09, IVORY, bottom=True); awning(s, U(711.95), U(726.45), f + 3.52, f + 2.66, 1.22)
    OBJ = "Haw_Signage"; [board(s, "APZ", U(x) - 1.02, U(x) + 1.02, f + 2.70, f + 3.04, 1.14) for x in (716.0, 724.2)]; OBJ = "Haw_ApizzaScholls"
    for a, b in ((711.05, 711.72), (726.42, x1)): s.q("PAINT", U(a), U(b), lo, hd, 0, SLATE); s.b("PAINT", U(a), U(a) + .09, lo, hd, 0, .04, IVORY); s.b("PAINT", U(b) - .09, U(b), lo, hd, 0, .04, IVORY)
    box("PAINT", s.p(U(711.38), f + 1.55, .10), (.30, .85, .2), SLATE); tube("METAL", s.p(U(711.38), f + 1.95, .08), s.p(U(711.38), hd, .08), .03, .03, 5, SLATE)
    for a, b in ((711.72, 712.2), (717.3, 717.75), (719.82, 720.35), (726.02, 726.42)): s.q("PAINT", U(a), U(b), lo, hd, -.02, IVORY); s.b("VSIDE", U(a) + .03, U(b) - .03, f + .05, f + 2.62, -.02, .09, OFFWHITE)     # folded security gates
    a, b = U(718.02), U(719.62); h = (a, b, lo, f + 2.55); s.q("PAINT", U(717.75), U(719.82), f + 2.55, hd, 0, IVORY); [s.q("PAINT", p, q, lo, f + 2.55, 0, IVORY if q - p < .2 else SLATE) for p, q in ((U(717.75), a), (b, U(719.82)))]; s.reveal("PAINT", h, .45, IVORY, sill=False); s.q("PAINT", a, b, lo, f + 2.55, -.45, srgb(112, 36, 32)); s.b("PAINT", a + .35, b - .35, f, f + 2.1, -.45, -.41, srgb(124, 40, 34))
    drs = [(714.30, 715.72, "Apizza Scholls dining room", 0), (722.42, 723.78, "Apizza Scholls", 1)]; d_ = 1.05
    for (a, b, nm, k), (w0, w1, w2, w3), lite in ((drs[0], (712.2, 714.30, 715.72, 717.30), False), (drs[1], (720.35, 722.42, 723.78, 726.02), True)):
        entry(s, U(a), U(b), f, f + 2.62, d_, (U(a) + .18, U(b) - .14), nm, "PAINT", IVORY, BLACK, hinge=k, top=hd, soff=IVORY)
        for p, q in ((w0, w1), (w2, w3)):
            p, q = U(p), U(q); m = (p + q) / 2; s.q("PAINT", p, q, lo, f + .74, -.03, IVORY); [s.b("PAINT", i + .07, j - .07, f + .12, f + .62, -.03, -.015, SLATE, ends=False, top=False) for i, j in ((p, m), (m, q))]; s.b("PAINT", p, q, f + .72, f + .80, -.03, .05, IVORY); frame(s, (p, q, f + .78, f + 2.62), -.03, (), (), IVORY, .09, both=True); board(s, "APZ", m - .62, m + .62, f + 1.72, f + 1.93, -.02)
        p, q = U(w0), U(w3); n_ = 4 if not lite else 6  # transom row: solid blue panels on the west shop, small panes on the east one
        s.q("PAINT", p, q, f + 2.62, hd, -.03, IVORY)
        for i in range(n_):
            a_, b_ = p + (q - p) * i / n_ + .06, p + (q - p) * (i + 1) / n_ - .06; s.q("PAINT", a_, b_, f + 2.72, hd - .08, -.015, SLATE if not lite else BLACK)
            if lite: [s.q("PAINT", t - .012, t + .012, f + 2.72, hd - .08, -.008, IVORY) for t in (a_ + (b_ - a_) / 3, a_ + (b_ - a_) * 2 / 3)]; s.q("PAINT", a_, b_, f + 3.0, f + 3.025, -.008, IVORY)
    solids(s, [(U(a), U(b), f + 2.62) for a, b, *_ in drs], tb)
    l0, l1 = R[41][0], R[40][0]; Q = box_ring(l0, l1, zr, zb)
    for q in Q[1:]: q.q("VSIDE", 0, q.L, lo - .6, f + 2.7, 0, OFFWHITE); solid(q, 0, q.L, Y_SKIRT, f + 2.7, -.2, .02)
    T("SEAM", [(l0 - .1, f + 2.65, zr - .15), (l1 + .1, f + 2.65, zr - .15), (l1 + .1, f + 3.3, zb), (l0 - .1, f + 3.3, zb)], GREYST, UP)
    for x, z, a, b in ((718.6, -178.9, .9, .9), (713.9, -180.0, .8, .7), (721.4, -175.0, 1.5, .6), (712.1, -173.3, 1.0, 1.4)): vent(x, z, roof, a, b, .7, GALV)
    OBJ = "Haw_Interior"; c = f + 3.6; xm = 718.9; B_ = srgb(238, 206, 140); n = hall(x0 + .3, xm, -177.4, ZP, f, c, [(drs[0][0], drs[0][1], d_)], "FLOORC", B_, srgb(84, 92, 110), srgb(226, 216, 196)); S("DINE", n.r(.05, n.L - .05, f, f + 2.75, .02)); w = Wall((xm, -177.4), (xm, ZP - .1)); S("DINE", w.r(1.0, w.L - 1.4, f, f + 2.75, .02))
    m = hall(xm + .15, x1 - .3, -177.4, ZP, f, c, [(drs[1][0], drs[1][1], d_)], "FLOORW", B_, WHITE, srgb(226, 216, 196)); S("DINE", m.r(3.2, m.L - .05, f, f + 2.75, .02)); S("BAR", m.r(.1, 3.1, f + .9, f + 2.7, .02), sub=(0, 0, .4, 1)); counter(xm + .5, xm + 3.3, -175.4, -174.7, f, 1.06, col=srgb(206, 140, 84), top=srgb(214, 140, 76))
    for x, z in ((712.9, -168.0), (712.9, -170.6), (716.7, -168.0), (716.7, -170.6), (716.7, -173.2), (725.2, -168.0), (725.2, -170.6), (721.0, -168.8)): dining(x, z, f, 0, srgb(58, 40, 36), srgb(222, 178, 118), 1.2, 2)
    for i in range(3): x = xm + .9 + .95 * i; tube("PAINT", (x, f + 2.45, -174.8), (x, f + 2.85, -174.8), .17, .07, 8, srgb(96, 138, 176)); E("warm", [(x + .15 * math.cos(q), f + 2.46, -174.8 + .15 * math.sin(q)) for q in np.arange(6) * math.pi / 3], -UP); tube("PAINT", (x, f + 2.85, -174.8), (x, c, -174.8), .01, .01, 3, WHITE)
    for i, (x, z) in enumerate(((713.4, -167.5), (716.3, -169.6), (725.0, -167.6), (721.6, -169.6))):   # paper star lamps
        for k in range(2): a = math.pi / 2 * k; d = V(math.cos(a), 0, math.sin(a)); P = [V(x, f + 2.75, z) + (d * math.cos(t) + UP * math.sin(t)) * (.34 if j % 2 == 0 else .13) for j, t in enumerate(np.arange(10) * math.pi / 5)]; [E(("amber", "ice", "warm")[i % 3], [V(x, f + 2.75, z), p, q][::o]) for p, q in zip(P, P[1:] + P[:1]) for o in (1, -1)]
        tube("PAINT", (x, f + 3.05, z), (x, c, z), .008, .008, 3, WHITE)


# ------------------------------------------------------------------------------------------------ 4801-4807: Bar of the Gods and Side Chick
def build_bog():
    global OBJ
    OBJ = "Haw_BarOfTheGods"; f, lo = FG, FG - .32; x0, x1 = GX0, QX0 - .02; s = front(x0, x1, ZG); L = s.L; U = lambda x: x - x0; zb = -180.3; top = f + 5.05; roof = top - .5; R = RINGS["F"]
    mass(x0, x1, zb, ZG, lo, top, roof, "PBRICK", BLKBR, "nw", cop=srgb(56, 54, 56), rc=srgb(206, 208, 208)); dv, dr = (730.05, 731.40), (736.35, 737.85); hd = f + 3.42
    red, pan, rec, sm, big = (U(727.72), U(733.50), lo, hd), (U(734.15), U(736.20), lo, hd), (U(dr[0]), U(dr[1]), lo, f + 2.62), (U(738.95), U(739.75), f + .95, f + 2.25), (U(740.05), U(741.55), f + .90, f + 2.30)
    s.skin("PBRICK", 0, L, lo, top, [red, pan, rec, sm, big], 0, BLKBR); pc = (U(dv[0]), U(dv[1]), lo, f + 2.62); s.skin("VSIDE", red[0], red[1], f + .75, hd, [pc], -.04, OXBLOOD); [s.b("PBRICK", a, b, lo, f + .78, -.06, .04, BLKBR) for a, b in ((red[0], pc[0]), (pc[1], red[1]))]
    s.reveal("VSIDE", pc, .95, OXBLOOD, sill=False, head=False); T("PAINT", [s.p(pc[0], pc[3], 0), s.p(pc[1], pc[3], 0), s.p(pc[1], pc[3], -.95), s.p(pc[0], pc[3], -.95)], BLACK, -UP); s.q("PAINT", pc[0], pc[1], lo, pc[3], -.95, CHAR); P = [(dv[0], walk(dv[0], ZG) + .012, ZG), (dv[1], walk(dv[1], ZG) + .012, ZG), (dv[1], f, ZG - .95), (dv[0], f, ZG - .95)]; T("FLAG", P, WHITE, UP); slab4("FLOOR", *P, lap=.1); S("SUNDOOR", s.r(pc[0] + .14, pc[1] - .14, f + .02, f + 2.2, -.93))
    s.q("PAINT", pan[0], pan[1], lo, f + 2.62, -.05, srgb(44, 45, 50)); s.q("VSIDE", pan[0], pan[1], f + 2.62, hd, -.04, OXBLOOD); s.b("VSIDE", rec[0] - .15, U(738.0), f + 2.66, hd, -.04, .012, OXBLOOD, ends=False); entry(s, rec[0], rec[1], f, rec[3], 1.45, (rec[0] + .12, rec[0] + 1.20), "Bar of the Gods", "PBRICK", BLKBR, BLACK, soff=BLACK, hinge=1, deep=4.4)
    for h in (sm, big): s.reveal("PBRICK", h, .12, BLKBR); frame(s, h, -.12, (((h[0] + h[1]) / 2,) if h is big else ()), [h[2] + (h[3] - h[2]) * k / 3 for k in (1, 2)], WHITE, .07, both=True)
    s.b("PAINT", U(738.15), U(738.75), lo, f + 2.3, 0, .03, RED); solids(s, [(rec[0], rec[1], f + 2.62)], top); S("OPEN", s.r(sm[0] + .1, sm[1] - .1, f + 1.75, f + 2.05, -.2))
    # the temple porch: two gilt Ionic columns, frieze, pediment and the three big letters
    for x in (729.0, 732.45):
        z = ZG + .62; y = walk(x, z); box("PAINT", (x, y + .07, z), (.52, .18, .52), GILT); tube("PAINT", (x, y + .16, z), (x, y + .26, z), .24, .21, 9, GILT); tube("PAINT", (x, y + .26, z), (x, f + 2.42, z), .19, .155, 9, GILT); box("PAINT", (x, f + 2.60, z), (.56, .07, .46), GILT, skip="")
        for q in (-.20, .20): tube("PAINT", (x + q, f + 2.49, z - .2), (x + q, f + 2.49, z + .22), .095, .095, 8, GILT, True); E("gilt", [(x + q + .04 * math.cos(t), f + 2.49 + .04 * math.sin(t), z + .226) for t in np.arange(6) * math.pi / 3], (0, 0, 1))
        mark("POLE", (x, y, z), None, (.46, 2.6, .46))
    a, b = U(728.45), U(733.05); d = .92; s.b("PAINT", a + .12, b - .12, f + 2.64, f + 3.06, 0, d - .05, BLACK, bottom=True); s.b("PAINT", a, b, f + 3.06, f + 3.16, 0, d + .05, GILT, bottom=True); m = (a + b) / 2; pk = f + 4.12
    T("VSIDE", [s.p(a + .1, f + 3.16, d - .2), s.p(b - .1, f + 3.16, d - .2), s.p(m, pk - .05, d - .2)], BLKBR, s.n); T("PAINT", [s.p(a, f + 3.16, 0), s.p(b, f + 3.16, 0), s.p(m, pk, 0)], BLKBR, -s.n)
    for p, q in (((a - .05, f + 3.16), (m, pk)), ((m, pk), (b + .05, f + 3.16))):
        hh, dd, k = .12, d + .05, GILT; T("PAINT", [s.p(p[0], p[1], dd), s.p(q[0], q[1], dd), s.p(q[0], q[1] + hh, dd), s.p(p[0], p[1] + hh, dd)], k, s.n); T("PAINT", [s.p(p[0], p[1] + hh, dd), s.p(q[0], q[1] + hh, dd), s.p(q[0], q[1] + hh, 0), s.p(p[0], p[1] + hh, 0)], k, UP); T("PAINT", [s.p(p[0], p[1], dd), s.p(q[0], q[1], dd), s.p(q[0], q[1], d - .2), s.p(p[0], p[1], d - .2)], mul(k, .7), -UP)
    OBJ = "Haw_Signage"; S("FRIEZE", s.r(a + .15, b - .15, f + 2.67, f + 3.04, d - .044)); word(s, "BOG", m, f + 3.14, .82, "gilt", GILT, .10, d + .06, "serif", 3, .16, tol=.02); signbox(s, "SIDEC", U(738.75), U(741.95), f + 2.52, f + 4.10, .03, .22, BLACK); blade(s, .35, f + 3.95, f + 4.72, .18, .95, "LOTTERY", arm=False, th=.14, col=WHITE)
    OBJ = "Haw_BarOfTheGods"; [flood(s, u, f + 4.5) for u in (U(733.8), U(738.4))]; [s.b("PBRICK", a_, b_, lo, top + .02, 0, .07, BLKBR) for a_, b_ in ((U(733.52), U(734.12)), (U(737.9), U(738.12)))]; s.b("PBRICK", 0, L, top - .42, top - .34, 0, .05, BLKBR, ends=False, bottom=True)
    # rear wing and the covered back patio, off the ortho
    w0, w1, n0, n1 = x0 + .05, x1, R[25][1], R[27][1] - .2; tr = f + 4.1; W4 = box_ring(w0, w1, n0, n1)
    for q in (W4[0], W4[2], W4[3]): q.q("PBRICK", 0, q.L, lo - .7, tr, 0, BLKBR); solid(q, 0, q.L, Y_SKIRT, tr, -.25, .02); coping(q, tr, .25, GREYST, back=tr - .35)
    q = W4[1]; q.q("PBRICK", 0, q.L, tr - .36, tr, 0, BLKBR); flat("GRIT", w0 + .2, w1, n0 + .2, n1 - .2, tr - .35, srgb(200, 200, 198)); floor_mark(w0, w1, n0, n1, tr - .35); y = f - .05; p = [(w0, y, zb), (w1, y, zb), (w1, y, n1), (w0, y, n1)]; T("FLAG", p, mul(WHITE, .85), UP); floor_mark(w0, w1, n1, zb, y)
    T("SEAM", [(731.8, f + 2.55, n1), (736.2, f + 2.55, n1), (736.2, f + 3.0, zb), (731.8, f + 3.0, zb)], RUST, UP); T("SEAM", [(731.8, f + 2.55, n1), (736.2, f + 2.55, n1), (736.2, f + 3.0, zb), (731.8, f + 3.0, zb)], mul(RUST, .6), -UP); picnic(733.0, (zb + n1) / 2, y, math.pi / 2); picnic(735.2, (zb + n1) / 2, y, math.pi / 2); umbrella(739.0, (zb + n1) / 2, y, ROYAL, 1.1); table(739.4, (zb + n1) / 2, y, .4, WAL); strings((727.6, f + 2.9, zb - .3), (741.0, f + 2.9, n1 + .3), 3)
    wf = Wall((w0, n1), (w0, zb)); wf.b("BOARD", 0, wf.L, y - .6, y + 2.0, -.04, .03, CHAR); solid(wf, 0, wf.L, y - .6, y + 2.0, -.1, .05)
    for z in (-171.5, -169.4, -167.5): solar(731.2, 736.6 if z > -170 else 735.0, z, roof, 1.45)
    solar(730.2, 735.8, -189.6, tr - .35, 1.45); solar(730.2, 735.8, -187.7, tr - .35, 1.45)
    for x, z, a_, b_ in ((730.3, -176.2, 2.4, 1.8), (738.1, -176.2, 4.2, 1.5), (733.6, -177.6, 1.0, 1.0), (739.0, -173.6, 2.6, .8)): vent(x, z, roof, a_, b_, 1.0, GALV, True)
    OBJ = "Haw_Interior"; c = f + 4.0; n = hall(x0 + .3, 738.3, -177.4, ZG, f, c, [(dv[0], dv[1], 1.0), (dr[0], dr[1], 1.45)], "FLOORW", srgb(104, 40, 44), srgb(120, 86, 66), srgb(54, 36, 44)); S("BAR", n.r(.1, n.L - .1, f + .7, f + 3.3, .02)); counter(728.6, 734.4, -174.5, -173.7, f, 1.08, col=srgb(96, 54, 36), top=srgb(60, 34, 26))
    for i in range(5): stool(729.1 + 1.15 * i, -173.15, f, OXBLOOD)
    for x in (729.0, 731.5, 734.0): tube("PAINT", (x, f + 2.3, -174.0), (x, f + 2.5, -174.0), .16, .05, 8, OXBLOOD); E("amber", [(x + .14 * math.cos(q), f + 2.31, -174.0 + .14 * math.sin(q)) for q in np.arange(6) * math.pi / 3], -UP); tube("PAINT", (x, f + 2.5, -174.0), (x, c, -174.0), .01, .01, 3, BLACK)
    box("WALNUT", (731.0, f + .62, -170.0), (2.3, .36, 1.25), srgb(110, 62, 40)); box("PAINT", (731.0, f + .81, -170.0), (2.06, .03, 1.02), srgb(24, 110, 84)); [tube("WOOD", (731 + i, f, -170 + j), (731 + i, f + .5, -170 + j), .07, .08, 5, srgb(110, 62, 40)) for i in (-.95, .95) for j in (-.45, .45)]; mark("PROP", (731.0, f + .42, -170.0), None, (2.3, .84, 1.25)); E("green", [(730.3, f + 2.0, -169.8), (731.7, f + 2.0, -169.8), (731.7, f + 2.0, -170.2), (730.3, f + 2.0, -170.2)], -UP); box("PAINT", (731.0, f + 2.1, -170.0), (1.5, .18, .46), srgb(20, 84, 60)); strings((x0 + .4, c - .2, -168.0), (738.2, c - .2, -168.0), 2); game(728.0, -168.3, f, -math.pi / 2, ROYAL)
    k = hall(738.45, x1 - .1, -170.2, ZG, f, c, (), "FLOORC", srgb(226, 206, 170)); S("CAFE", k.r(.1, k.L - .1, f + .6, f + 2.7, .02)); counter(738.9, 741.6, -168.0, -167.4, f, 1.0, col=CHAR, top=GALV)


def game(x, z, y, yaw, col):
    """Upright arcade cabinet with a lit screen and marquee."""
    R = rot_y(yaw); q = lambda a, b, c: V(x, y, z) + R @ V(a, b, c); box("PAINT", q(0, .50, 0), (.66, 1.0, .74), col, yaw, skip="bn"); box("PAINT", q(0, 1.38, -.14), (.66, .76, .46), col, yaw, skip="bnt"); box("PAINT", q(0, 1.84, -.02), (.66, .18, .70), BLACK, yaw); S("GAME", [q(-.30, 1.02, .30), q(.30, 1.02, .30), q(.30, 1.74, .10), q(-.30, 1.74, .10)]); E("pink", [q(-.31, 1.77, .336), q(.31, 1.77, .336), q(.31, 1.91, .336), q(-.31, 1.91, .336)], R @ V(0, 0, 1)); mark("PROP", q(0, .96, 0), R, (.66, 1.92, .74))


# ------------------------------------------------------------------------------------------------ 4811-4825: Quarterworld, the old Alhambra theatre
def build_quarterworld():
    global OBJ
    OBJ = "Haw_Quarterworld"; f, lo = FQ, FQ - .32; x0, x1 = QX0, QX1; s = front(x0, x1, ZQ); L = s.L; U = lambda x: x - x0; z0 = RINGS["F"][21][1] + .05; top = f + 6.75; roof = top - .7; zm = -180.9; _, e, n, w = box_ring(x0, x1, z0, ZQ)
    for q, c in ((e, SAGE), (n, SAGE), (w, BLKBR)): q.q("PBRICK", 0, q.L, f + 3.3 if q is e else lo - .5, top, 0, c); solid(q, 0, q.L, Y_SKIRT, top, -.25, .02); coping(q, top, .28, srgb(56, 54, 56), back=roof)
    e.q("PBRICK", 0, e.L, f + 2.15, f + 3.3, 0, PLUM); e.q("PBRICK", 0, e.L, lo - .5, f + 2.15, 0, BLKBR); [e.b("PBRICK", u, u + .6, lo - .5, top + .12, 0, .10, BLKBR) for u in (-.05, 5.0, 10.1, 15.2, 20.3, 25.4, e.L - .55)]; [(e.b("PAINT", u, u + 1.1, f - .2, f + 2.05, 0, .04, CHAR), flood(e, u + .55, f + 2.4)) for u in (12.0, 22.0)]; S("MURALG", e.r(.8, 4.8, f + .15, f + 2.1, .012), srgb(190, 190, 230))
    flat("GRIT", x0 + .2, x1 - .2, zm, ZQ - .2, roof, srgb(206, 206, 202)); flat("GRIT", x0 + .2, x1 - .2, z0 + .2, zm, roof, srgb(196, 196, 194)); floor_mark(x0, x1, zm, ZQ, roof); floor_mark(x0, x1, z0, zm, roof); box("PAINT", ((x0 + x1) / 2, roof + .12, zm), (L - .6, .24, .25), GREYST)
    # five bays: sage brick over a plum band over grey block, black piers between
    piers = [(742.10, 742.60), (747.85, 748.45), (751.95, 752.45), (756.00, 756.60), (762.30, 762.95), (768.45, 769.00)]; lob, sal, door5 = (U(742.62), U(745.45), lo, f + 2.62), (U(752.6), U(755.85), lo, f + 2.35), (U(767.15), U(768.35), lo, f + 2.25); pat = (U(756.75), U(759.3), f + .95, f + 2.15)
    s.q("PBRICK", 0, L, f + 3.3, top, 0, SAGE); s.q("PBRICK", 0, L, f + 2.62, f + 3.3, 0, PLUM); s.skin("PBRICK", 0, L, f + 2.10, f + 2.62, [lob, sal, door5, pat], 0, PLUM); s.skin("PBRICK", U(745.45), L, lo, f + 2.10, [sal, door5, pat], 0, BLOCK); s.skin("PBRICK", 0, U(745.45), lo, f + 2.10, [lob], 0, BLKBR)
    for a, b in piers: s.b("PBRICK", U(a), U(b), lo, top + .12, 0, .10, BLKBR)
    s.b("PAINT", U(742.6), L - .5, f + 3.27, f + 3.35, 0, .04, MAROON2, ends=False, bottom=True); coping(s, top, .28, srgb(56, 54, 56), back=roof)
    entry(s, lob[0], lob[1], f, lob[3], .55, (lob[0] + 1.48, lob[0] + 2.56), "Quarterworld", "PAINT", CHAR, GALV, top=f + 3.3, dh=2.2, deep=4.6); q = s.r(lob[0], lob[1], f, f + 2.2, -.52); [s.q("PAINT", lob[0] + u - .045, lob[0] + u + .045, f, f + 2.2, -.54, GALV) for u in (.75,)]
    a, b = U(745.5), U(746.15); s.b("PAINT", a, b, f + .1, f + 1.95, 0, .12, GREYST); E("ice", s.r(a + .12, b - .12, f + 1.15, f + 1.5, .125)); s.b("PAINT", U(746.25), U(747.8), lo, f + 2.10, 0, .03, MAROON); S("POSTERS", s.r(U(746.4), U(747.65), f + .95, f + 1.72, .036))
    s.reveal("PBRICK", sal, .30, PLUM, sill=False); s.q("PAINT", sal[0], sal[1], lo, f + .8, -.30, CHAR); frame(s, (sal[0], sal[1] - 1.1, f + .8, sal[3]), -.30, (), (), BLACK, g="HW_GlassTint"); S("BAR", s.r(sal[0], sal[1] - 1.1, f + .8, sal[3], -.6), sub=(0, 0, .6, 1)); s.b("PAINT", sal[1] - 1.1, sal[1], lo, sal[3], -.30, -.25, MAROON2, ends=True); s.reveal("PBRICK", pat, .12, PLUM); frame(s, pat, -.12, ((pat[0] + pat[1]) / 2,), (), BLACK, g="HW_GlassTint"); S("CURTAIN", s.r(pat[0], pat[1], pat[2], pat[3], -.3), srgb(220, 180, 60)); s.reveal("PBRICK", door5, .5, PLUM, sill=False); s.q("PAINT", door5[0], door5[1], lo, door5[3], -.5, CHAR)
    S("MURALB", s.r(U(760.1), U(761.6), f + .15, f + 2.35, .03)); S("MURALG", s.r(U(763.05), U(767.05), f + .05, f + 2.3, .03)); solids(s, [(lob[0], lob[1], lob[3])], top)
    OBJ = "Haw_Signage"; signbox(s, "WATER", U(752.75), U(755.15), f + 2.45, f + 3.45, .03, .35, BLACK); S("TANKER", s.r(U(764.9), U(766.7), f + 2.42, f + 3.25, .05))
    # V marquee with the restored fin
    m0, m1, m2, m3, d0, d1 = U(742.2), U(744.80), U(745.55), U(748.30), .12, 1.42; v0, vm, v1 = f + 2.68, f + 3.72, f + 4.72; gp = lambda u, d: (float(s.p(u, 0, d)[0]), float(s.p(u, 0, d)[2])); l, c_, r = Wall(gp(m0, d0), gp(m1, d1)), Wall(gp(m1, d1), gp(m2, d1)), Wall(gp(m2, d1), gp(m3, d0))
    for q, k in ((l, "QM1"), (r, "QM2")): q.q("PAINT", 0, q.L, v0, v1, 0, MAROON2); S("QWL", q.r(.05, q.L - .05, vm + .04, v1 - .07, .012)); S(k, q.r(.05, q.L - .05, v0 + .08, vm - .02, .012)); [q.b("PAINT", 0, q.L, v, v + .07, 0, .05, MAROON2, ends=False, bottom=True) for v in (v0, v1 - .05)]
    c_.q("PAINT", 0, c_.L, v0, v1, 0, MAROON2); P = [s.p(m0, v0, 0), s.p(m0, v0, d0), s.p(m1, v0, d1), s.p(m2, v0, d1), s.p(m3, v0, d0), s.p(m3, v0, 0)]; T("PAINT", P, OFFWHITE, -UP); T("PAINT", [p + UP * (v1 - v0) for p in P], GREYST, UP)
    for u in (m0, m3): T("PAINT", [s.p(u, v0, 0), s.p(u, v0, d0), s.p(u, v1, d0), s.p(u, v1, 0)], MAROON2, s.u * (-1 if u == m0 else 1))
    for i in range(8): u = m0 + .5 + .75 * i; d = .55 if 1 < i < 7 else .2; E("warm", [s.p(u + .07 * math.cos(q), v0 - .012, d + .07 * math.sin(q)) for q in np.arange(6) * math.pi / 3], -UP)
    u = (m1 + m2) / 2; fin = [(d1 + .02, f + 3.55), (d1 + .24, f + 3.75), (d1 + .24, f + 5.35), (d1 - .1, f + 5.75), (d1 - .75, f + 5.95), (d1 - .45, f + 3.55)]
    for o in (-1, 1): T("SEAM", [s.p(u + o * .17, v, d) for d, v in fin], srgb(214, 76, 40), s.u * o)
    for (d, v), (d2, v2) in zip(fin, fin[1:] + fin[:1]): T("PAINT", [s.p(u - .17, v, d), s.p(u + .17, v, d), s.p(u + .17, v2, d2), s.p(u - .17, v2, d2)], srgb(214, 76, 40), s.n * (v2 - v) + UP * (d - d2))
    for k in (-.10, -.033, .033, .10): tube("PAINT", s.p(u + k, f + 3.80, d1 + .265), s.p(u + k, f + 5.34, d1 + .265), .016, .016, 3, sw=("red", "orange")[int(abs(k) < .05)])
    for o in (-1, 1): [tube("PAINT", s.p(u + o * .19, f + 3.75 + .28 * i, d1 - .40), s.p(u + o * .19, f + 3.9 + .28 * i, d1 + .2), .014, .014, 3, sw="red") for i in range(6)]
    OBJ = "Haw_Quarterworld"; [flood(s, U(x), top - .35) for x in (742.35, 748.15, 756.3)]
    for xa, xb, zz in ((743.7, 753.4, (-171.6, -169.5, -167.5)), (755.4, 765.2, (-171.6, -169.5, -167.5)), (745.3, 753.0, (-193.2, -191.2)), (755.2, 765.0, (-193.2, -191.2)), (745.7, 759.2, (-184.2, -182.3))): [solar(xa, xb, z, roof) for z in zz]
    for x, z, a, b in ((751.5, -186.0, 2.8, 2.4), (755.2, -187.4, 2.4, 3.2), (759.0, -185.6, 3.0, 1.8), (746.4, -177.3, 1.5, 2.6), (760.3, -174.9, 4.2, 1.7), (766.0, -176.5, 2.0, 2.0)): vent(x, z, roof, a, b, 1.1, GALV, True)
    for x, z in ((757.1, -177.4), (749.1, -174.8), (760.4, -178.8), (766.6, -190.0)): pipe(x, z, roof, .7, .12)
    tube("METAL", (742.9, roof, -166.6), (742.9, top + 1.6, -166.6), .035, .035, 5, WHITE); tube("PAINT", (742.9, top + 1.45, -166.6), (742.9, top + 1.5, -166.2), .05, .28, 8, WHITE, True)
    OBJ = "Haw_Interior"; c = f + 4.2; n = hall(x0 + .3, 752.3, -178.0, ZQ, f, c, [(742.62, 745.45, .55)], "FLOORC", srgb(44, 40, 84), srgb(70, 60, 110), srgb(30, 28, 44)); S("ARCADE", n.r(.05, n.L - .05, f, f + 2.9, .02)); w = Wall((x0 + .3, ZQ - .6), (x0 + .3, -178.0)); S("ARCADE", w.r(.6, 9.6, f, f + 2.7, .02)); e = Wall((752.3, -178.0), (752.3, ZQ - .6)); S("ARCADE", e.r(.6, 9.6, f, f + 2.7, .02))
    for i in range(5): game(746.6 + .95 * i, -168.6, f, 0, (ROYAL, RED, CHAR, TEAL, MAROON, GOLD)[i]); game(746.6 + .95 * i, -172.6, f, 0, (TEAL, CHAR, ROYAL, GOLD, RED, MAROON)[i])
    for i in range(4): x = 743.4 + 2.4 * i; E(("pink", "blue", "ice", "pink")[i], [(x, c - .02, -167.0), (x + .12, c - .02, -167.0), (x + .12, c - .02, -176.5), (x, c - .02, -176.5)], -UP)


# ------------------------------------------------------------------------------------------------ sidewalk, kerb and street seats
def build_site():
    global OBJ
    OBJ = "Haw_Site"; st = lambda x, z: dem(x, z) + .04
    for k in RINGS: skirt(BUILT[k], {"A": FA, "B": FB, "C": FC, "D": FD, "E": FE1 - .4, "F": FJ - .3}[k] - .24)
    for x in (583.15, 586.75): picnic(x, -164.72, walk(x, -164.7))                                 # Zach's Shack
    for x, c in ((619.95, srgb(176, 206, 60)), (622.25, srgb(206, 60, 44))): y = walk(x, -165.1); picnic(x, -165.18, y); umbrella(x, -165.05, y, c, 1.22)   # Por Que No?
    for i, x in enumerate((619.6, 620.9, 622.2, 624.3, 625.5)): rack(x, -162.75, st(x, -162.75))
    bike(624.46, -162.72, st(624.4, -162.7), math.pi / 2, srgb(226, 96, 40)); x, z = 627.1, -164.42; pot(x, z, walk(x, z), .34, .55, srgb(70, 120, 96), 1.5, (0, 1), WHITE, 4)
    P = [(624.55, -164.25), (626.2, -164.75), (627.6, -165.5)]; ys = [walk(*p) for p in P]                # rope line to the door
    for (x, z), y in zip(P, ys): tube("WOOD", (x, y, z), (x, y + .95, z), .055, .05, 6, WAL, True); tube("METAL", (x, y, z), (x, y + .03, z), .19, .16, 8, BRASS, True); mark("POLE", (x, y, z), None, (.2, .95, .2))
    for (p, a), (q, b) in zip(zip(P, ys), zip(P[1:], ys[1:])): m = ((p[0] + q[0]) / 2, (a + b) / 2 + .55, (p[1] + q[1]) / 2); tube("PAINT", (p[0], a + .85, p[1]), m, .02, .02, 4, RATTAN); tube("PAINT", m, (q[0], b + .85, q[1]), .02, .02, 4, RATTAN)
    x, z = 627.55, -166.0 + .28; y = walk(x, z); box("WOOD", (x, y + .45, z), (.62, .9, .42), RUST, skip="b"); T("SEAM", [(x - .4, y + 1.12, z + .32), (x + .4, y + 1.12, z + .32), (x + .4, y + 1.42, z - .24), (x - .4, y + 1.42, z - .24)], GREYST, UP); [tube("WOOD", (x + a, y + .9, z), (x + a, y + 1.24, z), .03, .03, 4, WAL) for a in (-.26, .26)]; mark("PROP", (x, y + .7, z), None, (.7, 1.4, .5))
    for x in (630.9, 640.9, 643.6): picnic(x, -164.93, walk(x, -164.9), 0, srgb(232, 140, 54))        # Baka Umai and DarSalam
    for x in (648.3, 649.9, 651.5):
        y = walk(x, -164.8); box("WOOD", (x, y + .72, -164.8), (.62, .03, .62), srgb(222, 180, 110)); mark("PROP", (x, y + .4, -164.8), None, (1.3, .8, .66))
        S("TREST", [(x - .31, y, -164.8), (x + .31, y, -164.8), (x + .31, y + .71, -164.8), (x - .31, y + .71, -164.8)], srgb(222, 180, 110))
        for o in (-1, 1): seat(V(x + .58 * o, y, -164.8), rot_y(o * math.pi / 2), srgb(222, 180, 110))
    for x in (653.6, 654.4, 655.2): rack(x, -162.6, walk(x, -162.6), math.pi / 2, BLACK)
    x, z = 659.6, -162.35; y = walk(x, z); w = Wall((x - .38, z + .30), (x + .38, z + .30)); box("PAINT", (x, y + .60, z), (.76, 1.2, .60), BLACK, skip="b"); S("BINART", w.r(.03, .73, y + .05, y + 1.02, .005)); S("BINART", Wall((x + .38, z - .30), (x - .38, z - .30)).r(.03, .73, y + .05, y + 1.02, .005)); mark("PROP", (x, y + .6, z), None, (.76, 1.2, .60))
    for x in (653.0, 662.6): y = walk(x, ZE + .5); planter(x - .45, x + .45, ZE + .18, ZE + .72, y, .55, (1, 3), GREYST, .9)
    x, z = 702.2, -164.45; y = walk(x, z); [S("WEOPEN", [(x - .3 * k, y + .02, z + .24 * k), (x + .3 * k, y + .02, z + .24 * k), (x + .3 * k, y + .95, z + .03 * k), (x - .3 * k, y + .95, z + .03 * k)]) for k in (1, -1)]; mark("PROP", (x, y + .47, z), None, (.6, .94, .46))
    # street-seat shelter in the parking lane outside Side Chick: deck, rails, clear roof
    x0, x1, z0, z1 = 734.1, 740.9, -162.75, -160.6; y = walk(737.5, -163.0); box("WOOD", ((x0 + x1) / 2, y - .17, (z0 + z1) / 2), (x1 - x0, .34, z1 - z0), PICNIC, skip="b"); flat("WOOD", x0, x1, z0, z1, y + .002, PICNIC); floor_mark(x0, x1, z0 - .35, z1, y)
    for v in (.40, .72, 1.04): box("WOOD", ((x0 + x1) / 2, y + v, z1 - .06), (x1 - x0, .14, .05), srgb(226, 176, 110)); [box("WOOD", (x, y + v, (z0 + z1) / 2), (.05, .14, z1 - z0), srgb(226, 176, 110)) for x in (x0 + .05, x1 - .05)]
    for x in np.linspace(x0 + .07, x1 - .07, 4):
        for z, h in ((z0 + .07, 2.75), (z1 - .07, 2.45)): tube("WOOD", (x, y - .3, z), (x, y + h, z), .055, .055, 4, srgb(206, 156, 96)); mark("POLE", (x, y, z), None, (.14, h, .14))
    glass([(x0 - .15, y + 2.44, z1 + .1), (x1 + .15, y + 2.44, z1 + .1), (x1 + .15, y + 2.80, z0 - .1), (x0 - .15, y + 2.80, z0 - .1)], UP); [tube("WOOD", (x, y + 2.76, z0), (x, y + 2.43, z1), .04, .04, 4, srgb(206, 156, 96)) for x in np.linspace(x0 + .07, x1 - .07, 7)]
    mark("PROP", ((x0 + x1) / 2, y + .6, z1 - .06), None, (x1 - x0, 1.2, .12)); [mark("PROP", (x, y + .6, (z0 + z1) / 2), None, (.12, 1.2, z1 - z0)) for x in (x0 + .05, x1 - .05)]; strings((x0, y + 2.45, z1 - .1), (x1, y + 2.45, z1 - .1), 2)
    for x in (735.8, 739.2): picnic(x, -161.65, y, math.pi / 2, PICNIC, 1.3)
    for x in (734.55, 740.45): pot(x, -162.35, y, .22, .42, OFFWHITE, .9, (0, 1), WHITE, 1); S("PALM", [(x - .6, y + .35, -162.3), (x + .6, y + .35, -162.3), (x + .6, y + 1.75, -162.3), (x - .6, y + 1.75, -162.3)]); S("PALM", [(x, y + .35, -161.8), (x, y + .35, -162.8), (x, y + 1.75, -162.8), (x, y + 1.75, -161.8)])
    for x0, x1, z in ((612.4, 617.6, -165.2),): planter(x0, x1, z - .5, z + .5, walk((x0 + x1) / 2, z), .18, (0, 1), GREYST, .95, .8)                                                      # hedge beside Por Que No?'s lot


def build():
    build_cavern(); build_zachs(); build_toji(); build_pqn(); build_4703(); build_jacivas(); build_apizza(); build_bog(); build_site(); check_reveals(); clean(); return check_geometry()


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


FONTS = {"slab": ["Rockwell.ttc", "Georgia Bold.ttf", "DejaVuSerif-Bold.ttf", "georgiab.ttf"], "wide": ["Arial Black.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "ariblk.ttf"],
         "hum": ["Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"], "geo": ["Futura.ttc", "Century Gothic.ttf", "Arial.ttf", "DejaVuSans.ttf", "arial.ttf"], "serif": ["Georgia Bold.ttf", "Times New Roman Bold.ttf", "DejaVuSerif-Bold.ttf", "timesbd.ttf"],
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
W_, INK = (252, 250, 244), (30, 28, 28)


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
    if s.A[k].size == 0: return
    yy, xx = np.mgrid[k[0].start:k[0].stop, k[1].start:k[1].stop] + .5; c, n = math.cos(a), math.sin(a); u, v = ((xx - x) * c + (yy - y) * n) / L, (-(xx - x) * n + (yy - y) * c) / wd; lim = np.sqrt(np.clip(1 - u * u, 0, 1)) * (1 - .35 * u); m = np.clip((lim - np.abs(v)) * wd + .5, 0, 1) * (np.abs(u) < 1)
    shade = (.82 + .22 * (v > 0) + .25 * np.clip(1 - np.abs(v) * 5, 0, 1))[..., None]; s.A[k] = s.A[k] * (1 - m[..., None]) + np.clip(np.array(col) / 255 * shade, 0, 1) * m[..., None]; s.H[k] = np.maximum(s.H[k], m)


def frame_rect(s, x, y, w, h, t, col, em=0.0):
    for q in ((x, y, w, t), (x, y + h - t, w, t), (x, y, t, h), (x + w - t, y, t, h)): s.rect(*q, col, em)


# ------------------------------------------------------------------------------------------------ signage sheet
def boards(s, n, col, vert=True, k=.10, em=0.0, seed=1):
    """Painted boards with dark joints over the whole region."""
    g = np.random.default_rng(seed); L = s.w if vert else s.ht; w = L / n; q = (np.arange(L) / w).astype(int); t = (1 - k + 2 * k * g.random(n + 1))[q] * np.where(np.arange(L) % w < 2.2, .55, 1); t = t[None, :, None] if vert else t[:, None, None]
    s.A[:] = np.clip(np.array(col) / 255 * t * (.92 + .16 * noise(s.ht, s.w, 1, s.w / s.ht, .9, 1, seed=seed))[..., None], 0, 1); s.M[:] = s.A * em


def strokes(s, L, x, y, k, w, col, em=0.0):
    """Hand-built characters from straight strokes on a unit square."""
    for a, b, c, d in L: s.line(x + a * k, y + b * k, x + c * k, y + d * k, w, col, em)


HANJA = {"TO": ((.22, .42, .78, .42), (.5, .12, .5, .9), (.08, .9, .92, .9)), "JI": ((.04, .42, .40, .42), (.22, .14, .22, .78), (.02, .82, .42, .70), (.46, .46, .94, .32), (.52, .22, .52, .82), (.52, .84, .96, .84), (.96, .84, .96, .70), (.72, .10, .72, .68), (.90, .34, .88, .60))}
HANGUL = {"TO": ((.22, .12, .78, .12), (.22, .12, .22, .58), (.22, .35, .74, .35), (.22, .58, .78, .58), (.5, .62, .5, .84), (.06, .86, .94, .86)), "JI": ((.10, .18, .62, .18), (.36, .18, .08, .78), (.36, .34, .64, .78), (.84, .06, .84, .94))}


def sun(s, x, y, r, col, em, rays=10):
    """Wavy-rayed sun from Bar of the Gods' door."""
    P = []
    for i in range(rays * 8): t = 2 * math.pi * i / (rays * 8); u = (i % 8) / 8; q = r * (.56 + .50 * max(0, 1 - abs(u - .5) * 2.6)); a = t + .16 * math.sin(u * math.pi * 2); P.append((x + q * math.cos(a), y + q * math.sin(a)))
    s.paint(fill((s.ht, s.w), [P]), col, em); ring_line(s, x, y, r * .36, r * .36, r * .07, (40, 38, 42), 0)


def letterboard(s, rows, em=.95):
    """Cream changeable-letter board; rows: (x, y, w, h, text), one or more panels."""
    s.rect(0, 0, s.w, s.ht, (244, 228, 166), em); [s.rect(x, 0, 2, s.ht, (206, 188, 126), em * .7) for x in range(0, s.w, 16)]
    for x, y, w, h, t in rows: s.paint(s.text("narrow", t, x, y, w, h), INK, .02)


def tex_signage():
    s = Sheet(SREG); s.a[:] = .08; g = np.random.default_rng(4611)
    s.use("ZFASC"); boards(s, 26, (160, 206, 220), True, .05, .34); W, H = s.w, s.ht; frame_rect(s, 0, 0, W, H, 7, (132, 186, 204), .3); R_ = (206, 40, 46)
    s.paint(s.text("slab", "ZACH'S SHACK", 74, 24, W - 148, 88), (120, 24, 30), .3); s.paint(s.text("slab", "ZACH'S SHACK", 70, 19, W - 148, 88), R_, .62)
    for sx in (-1, 1): s.paint(fill((H, W), [[(W / 2 + sx * 128, 128), (W / 2 + sx * 350, 150), (W / 2 + sx * 128, 176)]]), (38, 110, 170), .4)
    s.paint(s.rrect(W / 2 - 104, 126, 208, 54, 27), (232, 190, 120), .55); s.paint(s.rrect(W / 2 - 112, 118, 224, 40, 20), (206, 92, 62), .55); s.paint(s.rrect(W / 2 - 96, 124, 180, 8, 4), (240, 170, 130), .6)
    s.use("ZBLADE", (244, 232, 178), .95); W, H = s.w, s.ht; frame_rect(s, 0, 0, W, H, 9, (226, 210, 150), .6); s.paint(s.text("slab", "ZACH'S SHACK", 70, 26, W - 140, 72), INK, .05); s.paint(s.text("narrow", "HOT DOGS", 42, 110, W - 84, 122), (222, 96, 104), .95)
    s.use("PQN", (252, 244, 216), 1.0); W, H = s.w, s.ht; frame_rect(s, 0, 0, W, H, 10, (140, 186, 194), .25); s.paint(s.text("script", "¿por qué no?", 44, 26, W - 88, 140), (196, 24, 44), .9); s.paint(s.text("serif", "TAQUERIA", 296, 188, 236, 36), INK, .05)
    s.use("TACOS", (252, 244, 216), 1.0); frame_rect(s, 0, 0, s.w, s.ht, 9, (140, 186, 194), .25); s.paint(s.text("hum", "TACOS", 30, 32, 260, 96), INK, .05)
    # Zach's plywood board: brush lettering on blue
    s.use("SHACKB", (70, 158, 196)); W, H = s.w, s.ht; s.A[:] *= (.72 + .5 * noise(H, W, 9, 3, 1.1, .5, seed=9))[..., None]; s.M[:] = s.A * .22
    for i, ch in enumerate("SHACK"): s.paint(s.text("chalk", ch, 22, 22 + 84 * i, 62, 74), (18, 30, 44), .02)
    for t, x, y, w, h, c in (("Chicago", 118, 24, 180, 34, INK), ("Dogs", 130, 66, 110, 34, INK), ("& FRENCH FRIES", 110, 112, 196, 30, INK), ("Chili Dogs", 112, 156, 150, 30, INK), ("Beer & Booze", 118, 200, 184, 30, INK), ("PACMAN", 190, 248, 110, 26, W_), ("PING", 116, 300, 180, 52, INK), ("PONG", 116, 362, 180, 52, INK), ("PATIO", 130, 430, 150, 38, W_), ("IN BACK", 148, 478, 120, 26, W_), ("Chilifries", 128, 524, 168, 34, INK), ("OPEN TILL 2AM", 20, 706, 200, 30, INK)): s.paint(s.text("chalk", t, x, y, w, h), c, .25 if c == W_ else .02)
    s.ball(72, 524, 34, 40, W_, .25, 0, .9); s.ball(74, 534, 24, 28, (120, 188, 216), .25, 0, .9); s.rect(44, 572, 62, 84, W_, .25); s.rect(46, 636, 58, 56, INK); s.ball(232, 628, 46, 46, INK, 0, 0, .9); s.ball(232, 628, 39, 39, W_, .3, 0, .95); s.line(232, 628, 232, 600, 4, INK); s.line(232, 628, 254, 628, 4, INK)
    # Quarterworld and its neighbours
    s.use("QWL", (244, 246, 248), .95); W, H = s.w, s.ht; [s.rect(x, 0, 2, H, (206, 212, 218), .7) for x in range(0, W, 14)]; s.paint(s.text("wide", "QUARTERWORLD", 24, 44, W - 48, 88), (22, 60, 120), .25); s.paint(s.text("wide", "QUARTERWORLD", 20, 38, W - 48, 88), (34, 150, 226), 1.0)
    s.use("QM1"); letterboard(s, [(40, 18, 240, 40, "PRESS"), (40, 66, 240, 40, "START TO"), (40, 114, 290, 40, "PLAY AGAIN"), (430, 36, 160, 40, "STAY"), (430, 92, 160, 40, "SAFE")]); s.rect(362, 0, 12, s.ht, (112, 34, 48))
    s.use("QM2"); letterboard(s, [(50, 18, 190, 40, "BLACK"), (50, 66, 190, 40, "LIVES"), (50, 114, 190, 40, "MATTER"), (318, 20, 300, 34, "WATCH US LIVE"), (318, 68, 300, 34, "TWITCH.TV/"), (318, 116, 300, 34, "QUARTERWORLD")]); s.rect(290, 0, 12, s.ht, (112, 34, 48))
    s.use("SIDEC", (34, 42, 52), .30); W, H = s.w, s.ht; [s.paint(s.text("round", t, x, 32, w, 84), c, e) for t, x, w in (("Side", 50, 226), ("Chick", 356, 244)) for c, e in (((244, 248, 250), 1.0),)]; s.rect(316, 10, 4, 124, (170, 176, 182), .5); s.rect(0, 148, W, 172, (246, 230, 170), .92); [s.rect(0, y, W, 2, (206, 188, 126), .6) for y in range(160, 320, 22)]; s.rect(226, 148, 196, 172, (36, 44, 54), .2)
    for i in range(3): s.paint(s.text("narrow", "WINGS", 14 + 40 * i, 160 + 52 * i, 104, 38), INK, .02); s.paint(s.text("narrow", ("WINGS", "WINGS", "FRIES")[i], (440, 476, 500)[i], 160 + 52 * i, 124, 38), INK, .02)
    for x, y, rx, ry in ((318, 250, 42, 34), (290, 224, 22, 26), (286, 196, 15, 16), (350, 226, 22, 18), (316, 292, 10, 16)): s.ball(x, y, rx, ry, (246, 250, 255), .95, 0, .95)
    s.use("WATER", (40, 44, 40), .2); s.rect(8, 8, s.w - 16, s.ht - 16, (226, 222, 156), .85); s.paint(s.text("slab", "WATERTROUGH", 26, 26, s.w - 52, 62), INK, .03); s.paint(s.text("slab", "SALOON", 110, 102, s.w - 220, 62), INK, .03)
    s.use("TANKER", (136, 84, 84), .02); s.paint(s.disc(128, 64, 122, 56), (246, 240, 230), .5); s.paint(s.disc(128, 64, 114, 49), (142, 24, 40), .4); s.paint(s.text("slab", "Tanker", 42, 38, 172, 52), W_, .9)
    s.use("TOJI", (250, 250, 248), .55); W, H = s.w, s.ht; s.paint(s.text("hum", "Korean Grill House", 32, 26, W - 64, 62), INK, .02); s.paint(s.text("hum", "TOJI", 262, 106, 116, 22, .22), INK, .02); frame_rect(s, 272, 138, 96, 96, 7, (206, 40, 40), .6); strokes(s, HANJA["TO"], 288, 146, 44, 5, (206, 40, 40), .6); strokes(s, HANJA["JI"], 308, 190, 44, 4, (206, 40, 40), .6); strokes(s, HANGUL["TO"], 264, 250, 50, 8, INK); strokes(s, HANGUL["JI"], 324, 250, 50, 8, INK)
    s.use("CAVERN", (24, 24, 26)); W, H = s.w, s.ht; GL = (240, 176, 40); frame_rect(s, 0, 0, W, H, 7, (60, 50, 44)); s.paint(s.text("slab", "THE CAVERN", 40, 26, W - 80, 84), (184, 60, 40), .5); s.paint(s.text("slab", "THE CAVERN", 36, 22, W - 80, 84), GL, .95)
    for q in (-1, 1): [s.line(W / 2 + q * (20 + 9 * i), 148 + 12 * math.sin(i * .55), W / 2 + q * (29 + 9 * i), 148 + 12 * math.sin((i + 1) * .55), 5, GL, .8) for i in range(25)]
    s.use("LOTTERY", (250, 250, 250), .9); s.paint(fill((192, 192), [[(34, 108), (52, 34), (92, 58), (128, 26), (158, 100), (118, 88), (96, 112), (70, 84)]]), (214, 36, 44), .9); s.paint(s.text("hum", "OREGON", 24, 120, 144, 26), INK, .05); s.paint(s.text("hum", "LOTTERY", 24, 152, 144, 24), INK, .05)
    s.use("OPEN", (16, 16, 20)); frame_rect(s, 8, 10, 240, 108, 5, (70, 130, 255), 1.0); s.paint(s.text("round", "OPEN", 34, 32, 188, 64), (255, 56, 52), 1.0)
    s.use("HOTDOG", (20, 18, 26)); s.paint(s.rrect(20, 52, 216, 52, 26), (255, 90, 60), 1.0); s.paint(s.rrect(32, 62, 192, 14, 7), (255, 190, 130), 1.0); s.paint(s.rrect(30, 86, 196, 44, 20), (255, 200, 70), 1.0); [s.rect(44 + 14 * i, 144 + 10 * j, 7, 10, W_ if (i + j) % 2 else (30, 30, 30), .9) for i in range(12) for j in range(3)]; s.paint(s.text("slab", "RED HOT", 48, 90, 160, 28), (160, 20, 30), .4)
    s.use("BAKA", (20, 20, 24)); s.paint(s.text("script", "Baka Umai", 24, 38, 400, 110), (232, 44, 54), 1.0); s.paint(s.text("geo", "Ramen  House", 90, 166, 270, 44), W_, .9)
    s.use("DARS", (22, 18, 16)); GD = (240, 184, 70); s.paint(s.text("script", "DarSalam", 30, 46, 320, 84), GD, 1.0); s.paint(s.text("serif", "Taste of the Middle East", 60, 16, 260, 20), GD, .8); s.line(394, 136, 394, 60, 5, GD, 1.0); [s.line(394, 60, 394 + 40 * math.cos(a), 60 + 30 * math.sin(a) + 8, 4, GD, 1.0) for a in np.linspace(-3.4, .25, 7)]
    s.use("JNEON", (20, 18, 20)); s.paint(s.text("script", "JaCiva's", 20, 18, 344, 92), (255, 120, 60), 1.0); s.paint(s.text("geo", "BAKERY  CHOCOLATES", 24, 130, 336, 34), (190, 226, 255), .95)
    s.use("POSTERS", (26, 20, 24)); PC = ((40, 130, 170), (226, 200, 60), (206, 60, 60), (230, 230, 226), (90, 60, 150), (60, 150, 90), (232, 120, 50), (40, 40, 60))
    for i in range(5):
        for j in range(2): x, y = 14 + 86 * i, 10 + 120 * j; c = PC[(3 * i + 5 * j) % 8]; s.rect(x, y, 78, 112, c, .45); s.ball(x + 39, y + 46, 25, 28, PC[(i + 4 * j + 3) % 8], .4, 0, .7); [s.rect(x + 8, y + 84 + 8 * k, 62 - 12 * k, 4, (16, 16, 18), .1) for k in range(3)]; s.rect(x + 8, y + 6, 62, 8, PC[(i + j + 1) % 8], .5)
    # murals on the old theatre: a blue character, and wild-style letters
    s.use("MURALB", (28, 30, 36), .05); W, H = s.w, s.ht; s.A[:] *= (.7 + .6 * noise(H, W, 2, 1.3, 1, .6, seed=3))[..., None]
    for x, y, rx, ry, c in ((160, 330, 118, 150, (30, 150, 176)), (160, 210, 92, 104, (58, 190, 220)), (160, 130, 108, 44, (30, 34, 46)), (160, 104, 74, 46, (40, 46, 62)), (124, 206, 30, 24, W_), (200, 206, 30, 24, W_), (128, 208, 10, 12, INK), (196, 208, 10, 12, INK), (160, 262, 52, 18, W_), (160, 250, 18, 22, (40, 160, 190)), (62, 380, 40, 36, (58, 190, 220)), (262, 400, 42, 38, (58, 190, 220)), (60, 470, 60, 26, (214, 60, 120))): s.ball(x, y, rx, ry, c, .12, .05, .7)
    [s.line(112 + 16 * i, 254, 112 + 16 * i, 272, 2, INK) for i in range(7)]; [s.line(20 + 56 * i, 500, 70 + 50 * i, 420, 6, (120, 214, 236), .15) for i in range(5)]
    s.use("MURALG", (30, 30, 34), .04); W, H = s.w, s.ht; s.A[:] *= (.7 + .6 * noise(H, W, 3, 6.5, 1, .5, seed=5))[..., None]; yy, xx = np.mgrid[0:H, 0:W] + .5
    for i in range(9):                                  # tubes of yellow over blue, each with a dark keyline
        x0 = 70 + 92 * i; am, ph, sl = g.uniform(70, 120), g.uniform(0, 6), g.uniform(-.5, .5); t = np.linspace(0, 1, 15); X = x0 + am * np.sin(t * 6.3 + ph) + sl * (t - .5) * 160; Y = 60 + t * (H - 130)
        for w, c, e in ((46, (18, 18, 24), 0), (36, (226, 190, 44) if i % 2 else (60, 96, 176), .14), (12, (250, 234, 150) if i % 2 else (150, 186, 236), .18)): [s.line(X[k], Y[k], X[k + 1], Y[k + 1], w, c, e) for k in range(14)]
    for _ in range(26): x, y = g.uniform(20, W - 20), g.uniform(20, H - 20); s.ball(x, y, 9, 9, ((240, 220, 90), (120, 160, 230), (230, 230, 230))[int(g.integers(3))], .15, .1, .8)
    s.use("SUNDOOR", (44, 44, 50), .03); W, H = s.w, s.ht; s.A[:] *= (.9 + .2 * noise(H, W, 2, 1, 1, .6, seed=7))[..., None]; frame_rect(s, 0, 0, W, H, 8, (26, 26, 30)); sun(s, 128, 118, 84, (214, 160, 60), .55); s.paint(s.text("serif", "4801", 84, 232, 88, 30), (214, 170, 90), .5); s.rect(96, 288, 70, 92, (236, 234, 226), .2); [s.rect(104, 300 + 12 * i, 54, 3, INK) for i in range(6)]; s.rect(222, 250, 12, 52, (176, 150, 96), .1)
    s.use("FRIEZE", (26, 34, 34), .10); W, H = s.w, s.ht; frame_rect(s, 0, 0, W, H, 4, (196, 132, 74), .3); s.paint(s.text("serif", "BAR OF THE GODS", 90, 24, W - 180, 48), (240, 190, 110), 1.0); [(ring_line(s, x, 48, 20, 20, 5, (86, 150, 110), .5), ring_line(s, x + 2, 50, 9, 9, 4, (86, 150, 110), .5)) for x in (48, W - 48)]
    s.use("VIDA", (236, 236, 228), .06); [s.paint(s.text("chalk", t, x, 10, w, 28), (60, 66, 70)) for t, x, w in (("por la vida", 90, 150), ("el amor por la vida", 320, 230))]
    s.use("MENU", (28, 30, 30), .10); frame_rect(s, 0, 0, 320, 320, 10, (120, 74, 44), .2); s.paint(s.text("chalk", "TACOS", 60, 22, 200, 34), (250, 210, 90), .9); M_ = ("CARNITAS", "BARBACOA", "AL PASTOR", "PESCADO", "CAMARONES", "BRYAN'S BOWL", "HORCHATA")
    for i, t in enumerate(M_): s.paint(s.text("chalk", t, 24, 70 + 34 * i, 190, 22), (W_, (150, 220, 200), (250, 170, 130))[i % 3], .8); s.rect(252, 78 + 34 * i, 40, 7, W_, .7)
    s.use("BINART", (26, 26, 30)); W, H = s.w, s.ht
    for i in range(7): [s.line(128 + q * 10 * i, 300 - 20 * i, 128 + q * (20 + 15 * i), 40 + 24 * i, 9, ((226, 70, 50), (60, 190, 190), (240, 190, 70), (230, 230, 226))[i % 4], .12) for q in (-1, 1)]
    s.ball(128, 96, 34, 34, (226, 70, 50), .15, .1, .8); s.ball(128, 96, 18, 18, (244, 220, 150), .2, .1, .9)
    s.use("WEOPEN", (250, 250, 246), .25); s.rect(20, 50, 216, 196, (26, 32, 30), .05); s.paint(s.text("geo", "WE'RE", 50, 92, 156, 44), W_, .5); s.paint(s.text("geo", "OPEN!", 50, 148, 156, 44), W_, .5); [s.ball(x, y, 22, 9, (60, 130, 70), .2, 0, .7) for x, y in ((44, 64), (74, 58), (210, 226), (180, 234))]
    for n, i in SWATCH.items(): c = {"white": (255, 255, 255), "warm": (255, 214, 150), "red": (255, 48, 40), "brass": (236, 180, 90), "ink": (20, 20, 22), "amber": (255, 176, 84), "orange": (255, 130, 40), "ice": (150, 210, 255), "green": (150, 255, 180), "blue": (70, 110, 255), "pink": (255, 80, 190), "gilt": (222, 156, 92), "cream": (240, 226, 190), "wine": (150, 40, 54)}[n]; k = (slice(SW_Y, SW_Y + 64), slice(64 * i, 64 * i + 64)); s.a[k] = np.array(c) / 255; s.e[k] = np.array(c) / 255 * {"ink": 0, "gilt": .30, "cream": .35, "wine": .2}.get(n, 1.0)
    return np.clip(s.a, .004, 1), normal_from(s.h, 1.0), np.dstack([np.ones((N, N)), s.r, np.zeros((N, N))]), np.clip(s.e, 0, 1)


# ------------------------------------------------------------------------------------------------ cutout decals: lettering, canvas, ironwork, leaves
def tex_cutouts():
    """Albedo with alpha, and emission. The height channel of the canvas is the alpha."""
    s = Sheet(CREG); s.h[:] = 0; s.a[:] = .5; g = np.random.default_rng(77)
    for r, f, t, c, e, m in (("APZ", "serif", "Apizza Scholls", W_, .85, 10), ("CHO", "serif", "CHOCOLATES", W_, .55, 8), ("JAC", "script", "JaCiva's", W_, .6, 12), ("JBC", "serif", "Bakery & Chocolatier", W_, .55, 8), ("WED", "serif", "WEDDING CAKES", W_, .55, 8), ("TOJIW", "serif", "TOJI", W_, .5, 6), ("N4601", "hum", "4601", W_, .35, 6), ("N4603", "hum", "4603", W_, .35, 6), ("N4635", "hum", "4635", (246, 200, 90), .4, 4)):
        s.use(r, c); s.paint(s.text(f, t, m, m, s.w - 2 * m, s.ht - 2 * m), c, e, 1)
    for r, c in (("CANVB", (34, 34, 38)), ("CANVR", (166, 36, 54)), ("CANVW", (238, 236, 230))): s.use(r, c); s.H[:] = 1; s.A[:] *= (.90 + .16 * noise(s.ht, s.w, 1, 2, .7, 1.5, seed=3))[..., None]; s.A[:, (np.arange(s.w) % 64) < 1.5] *= .72; s.M[:] = s.A * (.05 if r != "CANVW" else .03)
    s.use("VALB", (34, 34, 38)); yy, xx = np.mgrid[0:s.ht, 0:s.w] + .5; edge = 30 + 14 * np.abs(np.sin(math.pi * xx / 32)); s.H[:] = np.clip(edge - yy + .5, 0, 1); s.A[np.abs(edge - yy - 2) < 2.2] = .92
    s.use("RAIL", (36, 36, 38)); xx = np.arange(s.w); s.H[:, (xx % 32) < 6] = 1; s.H[:10] = 1; s.H[-10:] = 1; s.H[:, :5] = 1; s.H[:, -5:] = 1
    for r, c, p, w in (("LATT", (48, 50, 52), 64, 10), ("GATE", (232, 230, 224), 96, 11)): s.use(r, c); yy, xx = np.mgrid[0:s.ht, 0:s.w]; s.H[((xx + yy) % p < w) | ((xx - yy) % p < w)] = 1; [s.rect(*q, c, 0, 1) for q in ((0, 0, s.w, 14), (0, s.ht - 14, s.w, 14), (0, 0, 14, s.ht), (s.w - 14, 0, 14, s.ht))]
    s.use("IRON", (40, 42, 44)); [s.rect(*q, (40, 42, 44), 0, 1) for q in ((0, 0, 640, 9), (0, 119, 640, 9), (0, 0, 9, 128), (631, 0, 9, 128))]
    for i in range(5):
        for q, y in ((-1, 46), (1, 82)): a = np.linspace(0, 4.6, 24); X, Y = 66 + 127 * i + q * (34 - 6 * a) * np.cos(a), y + q * (34 - 6 * a) * np.sin(a) * .8; [(s.line(X[k], Y[k], X[k + 1], Y[k + 1], 7, (40, 42, 44)), s.H.__setitem__((slice(max(0, int(Y[k]) - 4), int(Y[k]) + 4), slice(max(0, int(X[k]) - 4), int(X[k]) + 4)), 1)) for k in range(23)]
    s.use("BULBS", (40, 40, 40)); yy, xx = np.mgrid[0:64, 0:640] + .5; sag = 10 + 14 * np.sin(math.pi * xx / 640); m = np.abs(yy - sag) < 2; s.H[m] = 1
    for i in range(12): x = 27 + 53.3 * i; y = 10 + 14 * math.sin(math.pi * x / 640) + 15; c = ((255, 216, 140), (255, 190, 110), (255, 226, 170), (255, 120, 90), (150, 220, 255))[i % 5 if i % 3 == 0 else i % 3]; s.ball(x, y, 9, 11, c, 1.0, .3, 1.0); s.M[int(y) - 10:int(y) + 11, int(x) - 9:int(x) + 10] = np.array(c) / 255
    s.use("BEER", (255, 90, 60)); ring_line(s, 128, 128, 112, 112, 12, (80, 150, 255), 1.0, 1); s.paint(s.text("script", "Cold", 50, 62, 156, 62), (255, 236, 190), 1.0, 1); s.paint(s.text("round", "BEER", 46, 136, 164, 50), (255, 70, 60), 1.0, 1)
    s.use("STAR", (255, 196, 90)); P = [(128 + (118 if i % 2 == 0 else 48) * math.cos(i * math.pi / 8), 128 + (118 if i % 2 == 0 else 48) * math.sin(i * math.pi / 8)) for i in range(16)]; s.paint(fill((256, 256), [P]), (255, 196, 90), .9, 1)
    s.use("CARVE", (196, 186, 164)); W, H = s.w, s.ht; yy, xx = np.mgrid[0:H, 0:W] + .5; v = np.sin(xx / 128 * math.pi * 4 + 2.2 * np.sin(yy / 320 * math.pi * 5)) * np.sin(yy / 320 * math.pi * 9); s.H[:] = (v > -.22) * 1.0; s.A[:] *= (.62 + .38 * np.clip(v + .4, 0, 1))[..., None]; [s.rect(*q, (186, 176, 150), 0, 1) for q in ((0, 0, W, 10), (0, H - 10, W, 10), (0, 0, 8, H), (W - 8, 0, 8, H))]
    for i, (tone, L, wd, n) in enumerate((((74, 104, 48), 30, 11, 260), ((58, 86, 46), 22, 12, 330), ((112, 128, 58), 44, 6, 230), ((92, 118, 66), 26, 8, 300))):                   # four shrubs
        s.use(f"LEAF{i}", tone); c = 256
        for k in range(9): a = -math.pi / 2 + (k - 4) * .17; s.line(c, 512, c + 250 * math.cos(a), 512 + 330 * math.sin(a), 5, (84, 66, 46)); yy, xx = np.mgrid[0:512, 0:512] + .5; dx, dy = 250 * math.cos(a), 330 * math.sin(a); t = np.clip(((xx - c) * dx + (yy - 512) * dy) / (dx * dx + dy * dy), 0, 1); s.H[np.hypot(xx - c - t * dx, yy - 512 - t * dy) < 2.5] = 1
        for _ in range(n): r, a = math.sqrt(g.random()), g.uniform(0, 2 * math.pi); x, y = c + 208 * r * math.cos(a), 264 + 216 * r * math.sin(a); q = math.atan2(y - 420, x - c) + g.normal(0, .5); leaf_shape(s, x, y, L * g.uniform(.7, 1.2), wd * g.uniform(.8, 1.2), q, np.array(tone) * g.uniform(.65, 1.45))
        if i == 3: [s.ball(c + 200 * r * math.cos(a), 240 + 190 * r * math.sin(a), 9, 9, k, 0, .1, .6) for r, a, k in zip(np.sqrt(g.random(46)), g.uniform(0, 6.28, 46), [(206, 92, 116), (236, 190, 80)] * 23)]
    s.use("GRASS", (126, 134, 70)); [leaf_shape(s, 256 + g.normal(0, 90), 384 - (L := g.uniform(60, 150)), L, 3.5, -math.pi / 2 + g.normal(0, .22), np.array((126, 134, 70)) * g.uniform(.7, 1.3)) for _ in range(170)]
    s.use("FLOWER", (70, 98, 48)); [leaf_shape(s, g.uniform(40, 472), g.uniform(170, 372), 24, 10, g.uniform(0, 6.3), np.array((70, 98, 48)) * g.uniform(.6, 1.4)) for _ in range(300)]; [s.ball(g.uniform(40, 472), g.uniform(60, 300), 15, 14, ((226, 170, 50), (214, 96, 60), (240, 226, 196), (180, 70, 110))[int(g.integers(4))], 0, .08, .6) for _ in range(90)]
    s.use("IVY", (132, 140, 56)); [leaf_shape(s, g.uniform(20, 492), 384 * g.random() ** .8, 20, 10, g.uniform(.6, 2.5), np.array((150, 146, 54) if g.random() > .5 else (84, 112, 50)) * g.uniform(.7, 1.3)) for _ in range(430)]
    s.use("PALM", (70, 130, 60)); [leaf_shape(s, 256 + 118 * math.cos(a), 384 + 170 * math.sin(a) * k, 150 * k, 34 * k, a, np.array((70, 136, 62)) * q) for a, k, q in ((-2.7, .8, .7), (-.5, .8, .75), (-2.3, 1, .9), (-.85, 1, 1.0), (-1.9, 1.15, 1.15), (-1.25, 1.15, 1.05), (-1.57, 1.2, 1.25))]; s.rect(248, 260, 16, 124, (96, 130, 66), 0, 1)

    def bars(r, c, L):
        """Silhouette of square timbers: (x0, y0, x1, y1, width)."""
        s.use(r, c); yy, xx = np.mgrid[0:s.ht, 0:s.w] + .5
        for a, b, d, e, w in L: t = np.clip(((xx - a) * (d - a) + (yy - b) * (e - b)) / ((d - a) ** 2 + (e - b) ** 2), 0, 1); m = np.hypot(xx - a - t * (d - a), yy - b - t * (e - b)) < w / 2; s.H[m] = 1; s.A[m] *= .9
    bars("TREST", W_, ((36, 128, 92, 4, 17), (220, 128, 164, 4, 17), (14, 56, 242, 56, 15), (70, 6, 186, 6, 13), (92, 56, 128, 6, 9))); bars("CHAIR", W_, ((12, 192, 15, 96, 9), (84, 192, 80, 96, 9), (80, 96, 86, 4, 9), (12, 96, 84, 96, 9), (13, 142, 82, 142, 6), (13, 160, 82, 160, 5)))
    return np.dstack([np.clip(s.a, .004, 1), np.clip(s.h, 0, 1)]), np.clip(s.e, 0, 1)


# ------------------------------------------------------------------------------------------------ interior sheet
BOT = ((60, 90, 50), (120, 60, 30), (226, 190, 120), (150, 30, 30), (210, 220, 214), (60, 40, 30), (196, 130, 40), (60, 110, 160))


def bottles(s, g, x0, x1, b, em=.55, hi=66):
    """One shelf of bottles standing on row b."""
    s.rect(x0, b, x1 - x0, 6, (226, 196, 140), em + .2); x = x0 + 6
    while x < x1 - 14:
        w, h = int(g.integers(11, 18)), int(g.integers(int(hi * .62), hi)); c = BOT[int(g.integers(8))]; s.rect(x, b - h * .68, w, h * .68, c, em, .8); s.rect(x + w * .34, b - h, w * .32, h * .36, c, em, .7); s.rect(x + 1, b - h * .46, w - 2, h * .24, (244, 236, 214), em); s.rect(x + 2, b - h * .66, 2, h * .6, np.clip(np.array(c) * 1.8 + 40, 0, 255), em + .1); x += w + int(g.integers(3, 8))


def fairy(s, pts, n, em=1.0, cols=((255, 200, 110), (255, 120, 90), (160, 220, 255), (255, 230, 170))):
    """Tiny lights along a polyline."""
    P = np.array(pts, float); t = np.linspace(0, len(P) - 1.001, n); i = t.astype(int); Q = P[i] + (P[i + 1] - P[i]) * (t - i)[:, None]; [s.ball(x, y, 4, 4, cols[k % len(cols)], em, .3, 1.0) for k, (x, y) in enumerate(Q)]


def glow(s, x, y, rx, ry, col, k=.6, em=.9):
    yy, xx = np.mgrid[0:s.ht, 0:s.w] + .5; s.paint(np.exp(-((xx - x) / rx) ** 2 - ((yy - y) / ry) ** 2) * k, col, em)


def tex_interior():
    s = Sheet(IREG); met = np.zeros((N, N)); g = np.random.default_rng(4635); bands, rows = SHEETS["HW_Interior"]
    for k, (h, hm, wm, _) in bands.items():
        y0, y1 = rows[k]; fine, mid = noise(h, N, hm, wm, .3, 12, seed=21), noise(h, N, hm, wm, 1.3, .3, seed=22); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N)); em = .30
        if k == "FLOORW": pl = (y // 16).astype(int); gr = noise(h, N, hm * 9, wm, 1.0, .4, seed=23); t = g.random((8, 8))[pl % 8, ((x + pl * 611) // 256) % 8]; a = np.array([.62, .44, .29]) * (.72 + .30 * t + .34 * (gr - .5))[..., None]; a[(y % 16 < 1) | ((x + pl * 611) % 256 < 2)] *= .55; h_, r_ = gr, .42
        elif k == "FLOORC": a = (np.array([.60, .58, .55]) * (.86 + .34 * (mid - .5) + .14 * (fine - .5))[..., None]); h_, r_ = .2 * fine, .32
        elif k == "PLASTER": a = (one * (.90 + .06 * mid))[..., None] * np.array([1, .985, .96]); h_, r_, em = .2 * fine, .9, np.array([.34, .25, .15])
        elif k == "WALNUT": gr = noise(h, N, hm * .5, wm * 9, 1.1, .4, seed=25); pn = x % 128; fr = (pn < 12) | (y < 10) | (y > h - 12); a = np.array([.86, .80, .74]) * (.62 + .62 * gr)[..., None]; a[fr] *= 1.12; a[(np.abs(pn - 12) < 1.5) | (np.abs(y - 10) < 1)] *= .5; h_, r_ = .3 * gr + .5 * fr, .40
        else: cw, ch = 32, 16; rw = y // ch; xs = (x + (rw % 2) * 16) % cw; j = np.minimum(np.minimum(xs, cw - xs), np.minimum(y % ch, ch - y % ch)) < 1.2; a = (one * (.93 + .06 * (mid - .5)))[..., None] * np.array([1, 1, .98]); a[j] = (.66, .65, .62); h_, r_, em = (~j) * .8, .18, .40
        s.a[y0:y1], s.e[y0:y1], s.h[y0:y1], s.r[y0:y1] = np.clip(a, .004, 1), np.clip(a, 0, 1) * em, h_, r_
    # Zach's Shack, 2022: indigo walls, chalk menu, string lights, liquor shelves, the round logo
    s.use("BARZ", (52, 48, 140), .40); W, H = s.w, s.ht; glow(s, 330, 60, 260, 120, (150, 110, 230), .5, .8); s.rect(14, 40, 150, 170, (40, 36, 34), .1); frame_rect(s, 14, 40, 150, 170, 6, (150, 96, 54), .3); s.paint(s.text("chalk", "HOT DOGS", 30, 54, 118, 22), (250, 150, 120), .8); [s.rect(30, 92 + 18 * i, 60 + 9 * ((i * 5) % 7), 5, W_, .6) for i in range(6)]
    s.rect(196, 24, 190, 96, (34, 34, 38), .1); frame_rect(s, 196, 24, 190, 96, 6, (110, 70, 50), .3); s.paint(s.text("chalk", "OFF MENU DOGS", 210, 36, 162, 20), W_, .8); [s.rect(212, 66 + 15 * i, 150 - 18 * i, 4, (250, 190, 150), .6) for i in range(3)]
    s.paint(s.disc(452, 84, 44, 52), (226, 120, 60), .7); s.paint(s.text("slab", "Beer", 418, 66, 68, 34), (96, 30, 30), .2); s.rect(210, 140, 400, 150, (92, 54, 36), .25); [bottles(s, g, 220, 600, 202 + 76 * r, .5, 58) for r in range(2)]; fairy(s, [(200, 130), (612, 130), (612, 300)], 44); fairy(s, [(0, 14), (200, 26), (640, 12), (1020, 20)], 60)
    s.rect(690, 46, 210, 190, (196, 206, 226), .55); arc_text(s, "slab", "ZACH'S", 795, 150, 74, 34, (206, 40, 50), .8, -math.pi / 2, .04); arc_text(s, "slab", "SHACK", 795, 138, 74, 34, (206, 40, 50), .8, math.pi / 2, .06); s.ball(795, 156, 56, 16, (226, 170, 90), .6, .1, .7); s.rect(762, 112, 66, 32, (150, 50, 46), .5)
    s.rect(624, 20, 96, 20, (230, 240, 255), .0); s.rect(930, 60, 84, 240, (40, 110, 84), .35); glow(s, 972, 160, 30, 70, (255, 196, 110), .7, .9); s.paint(s.text("round", "WELCOME", 926, 36, 92, 16), (250, 210, 140), .8); s.rect(620, 250, 60, 50, (200, 210, 216), .4); [s.ball(640 + 90 * i, 300, 24, 12, (190, 30, 40), .4, .4, .6) for i in range(4)]
    # Por Que No?, 2015: dark teal wall crowded with frames, a mirror-backed altar, wrought lamp
    s.use("ALTAR", (36, 78, 88), .36); W, H = s.w, s.ht; s.A[:] *= (.75 + .5 * noise(H, W, 2, 6.4, 1.2, .4, seed=33))[..., None]; s.M[:] = s.A * .36; s.rect(0, 284, W, 36, (84, 48, 34), .28); s.rect(0, 278, W, 8, (140, 92, 58), .35)
    FR = (((120, 80, 44), (176, 160, 120)), ((196, 150, 70), (150, 120, 84)), ((60, 36, 26), (196, 184, 156)), ((170, 50, 40), (70, 120, 110)), ((90, 60, 40), (196, 90, 66)))
    for i, (x, y, w, h) in enumerate(((18, 30, 110, 60), (26, 110, 74, 92), (116, 104, 96, 130), (230, 24, 92, 120), (236, 160, 86, 60), (338, 40, 160, 82), (344, 140, 60, 84), (420, 138, 84, 104), (742, 30, 92, 70), (744, 116, 130, 110), (848, 26, 78, 78), (892, 120, 110, 136), (944, 30, 66, 76))):
        c, d = FR[i % 5]; s.rect(x, y, w, h, c, .42); s.rect(x + 7, y + 7, w - 14, h - 14, d, .45); s.ball(x + w * .5, y + h * .54, w * .24, h * .28, FR[(i + 2) % 5][0], .35, 0, .7); s.rect(x + 7, y + h * .74, w - 14, h * .14, FR[(i + 1) % 5][1], .3)
    s.paint(s.rrect(530, 70, 190, 176, 40), (130, 44, 36), .42); s.paint(s.rrect(556, 92, 138, 118, 50), (90, 130, 140), .5); s.rect(520, 232, 210, 12, (120, 42, 34), .45); [s.ball(x, 218, 9, 17, c, .6, .3, .7) for x, c in zip(range(548, 716, 22), ((230, 130, 60), (80, 160, 180), (240, 220, 180), (200, 50, 60), (90, 150, 80), (240, 190, 80), (120, 80, 160), (230, 110, 120)))]
    for x in (216, 512, 824): glow(s, x, 110, 74, 90, (255, 176, 80), .62, 1.0); s.ball(x, 104, 8, 20, (255, 236, 190), 1.0, .2, 1.0)
    fairy(s, [(0, 12), (256, 22), (512, 10), (768, 22), (1020, 10)], 50, 1.0, ((255, 190, 90), (110, 230, 140), (255, 90, 110), (255, 226, 160)))
    # Apizza Scholls: slate and maroon dado with gold fabric panels, cream above a ledge, star lamps
    s.use("DINE", (240, 210, 146), .50); W, H = s.w, s.ht; s.rect(0, 96, W, 224, (84, 34, 42), .32); s.rect(0, 86, W, 12, (246, 232, 196), .6); s.rect(0, 84, 300, 236, (96, 108, 112), .32); s.rect(0, 84, 300, 12, (246, 232, 196), .6)
    [(s.rect(x, 124, 84, 112, (226, 190, 76), .58), [s.ball(x + 10 + 16 * i, 134 + 16 * j, 3, 3, (170, 132, 50), .3, 0, .9) for i in range(5) for j in range(7)]) for x in (340, 470, 600, 730, 860)]; s.rect(40, 20, 170, 54, (78, 44, 34), .2); s.rect(330, 16, 150, 60, (112, 92, 80), .25); s.paint(s.text("serif", "Apizza Scholls", 40, 128, 216, 42), W_, .9)
    for x, c in ((540, (255, 214, 120)), (690, (160, 240, 226)), (900, (255, 220, 130))): glow(s, x, 46, 70, 50, c, .7, 1.0); s.paint(fill((H, W), [[(x + (34 if i % 2 == 0 else 13) * math.cos(i * math.pi / 8), 46 + (34 if i % 2 == 0 else 13) * math.sin(i * math.pi / 8)) for i in range(16)]]), c, 1.0)
    for i in range(7): x = 310 + 102 * i; s.rect(x, 262, 92, 10, (58, 40, 36), .25); [s.rect(x + 8 + 42 * k, 246, 34, 8, (224, 180, 120), .5) for k in (0, 1)]; [s.rect(x + 8 + 42 * k + q, 246, 5, 74, (210, 164, 104), .45) for k in (0, 1) for q in (0, 29)]; s.ball(x + 46, 258, 24, 5, (214, 120, 60), .6, .1, .8)
    s.rect(30, 200, 240, 120, (210, 138, 78), .42); s.rect(22, 192, 256, 12, (232, 166, 96), .6)
    # bar back with arched mirrors, shared by the taverns
    s.use("BAR", (78, 40, 34), .26); W, H = s.w, s.ht; s.A[:] *= (.75 + .5 * noise(H, W, 9, 3, 1.1, .4, seed=61))[..., None]; s.M[:] = s.A * .3
    for q in range(3): x0 = 24 + 340 * q; s.rect(x0, 14, 300, 292, (122, 70, 44), .32); s.rect(x0 + 12, 26, 276, 268, (210, 130, 76), .5); glow(s, x0 + 150, 90, 120, 90, (255, 206, 130), .6, .95); [bottles(s, g, x0 + 12, x0 + 288, 110 + 88 * r, .5, 68) for r in range(3)]
    for x, t, c in ((70, "BAR", (255, 70, 60)), (760, "GODS", (255, 190, 80))): s.paint(s.text("round", t, x, 34, 190, 38), c, 1.0)
    # Quarterworld: two dozen cabinets in the dark
    s.use("ARCADE", (22, 20, 44), .30); W, H = s.w, s.ht; glow(s, 260, 40, 300, 60, (190, 50, 200), .7, .9); glow(s, 780, 40, 300, 60, (40, 110, 255), .7, .9); s.rect(0, 286, W, 34, (54, 36, 90), .3); NE = ((255, 70, 170), (70, 220, 255), (255, 210, 60), (110, 255, 130), (255, 110, 50), (150, 110, 255))
    for i in range(12):
        x = 10 + 85 * i; c = NE[i % 6]; s.rect(x, 74, 74, 236, np.array(NE[(i * 5 + 2) % 6]) * .30, .3); s.rect(x + 5, 80, 64, 26, c, 1.0); s.rect(x + 9, 118, 56, 66, (10, 12, 24), .2); [s.rect(x + 12 + 9 * int(g.integers(6)), 122 + 9 * int(g.integers(6)), 8, 8, NE[int(g.integers(6))], 1.0) for _ in range(16)]; s.rect(x + 2, 196, 70, 16, (40, 40, 50), .2); [s.ball(x + 20 + 12 * k, 203, 4, 4, NE[(i + k) % 6], .9, .2, 1.0) for k in range(4)]; s.rect(x + 24, 240, 26, 34, (200, 200, 206), .2)
    s.paint(s.text("wide", "QUARTERWORLD", 300, 14, 424, 42), (90, 190, 255), 1.0); fairy(s, [(0, 66), (1020, 66)], 64, 1.0, NE)
    CR = ((214, 150, 78), (196, 126, 58), (230, 176, 104), (176, 104, 50)); s.use("PASTRY", (252, 236, 206), .72); W, H = s.w, s.ht     # JaCiva's: two lit shelves of tarts, truffles and cakes
    for r in range(2):
        b = 118 + 126 * r; s.rect(0, b - 118, W, 12, (255, 244, 220), 1.0); s.rect(0, b - 8, W, 10, (196, 200, 202), .5); x = 26
        while x < W - 30:
            kind = int(g.integers(5)); n = int(g.integers(4, 7)); s.rect(x - 16, b - 14, n * 42 + 2, 8, (246, 246, 244), .7)
            for i in range(n):
                xx = x + 42 * i
                if xx > W - 24: break
                if kind == 0: [s.ball(xx, b - 20 - 24 * q, 18 - 5 * q, 13, (250, 246, 238), .7, .2, .7) for q in range(3)]; s.ball(xx, b - 76, 6, 6, (206, 40, 60), .7, .3, .7)
                elif kind == 1: s.ball(xx, b - 22, 19, 9, (206, 150, 84), .6, .1, .6); s.ball(xx, b - 29, 15, 8, ((196, 30, 50), (240, 190, 60), (90, 40, 90))[i % 3], .6, .5, .5)
                elif kind == 2: [s.ball(xx, b - 20 - 15 * q, 14, 6, ((232, 150, 170), (168, 206, 140), (240, 214, 140), (130, 84, 60))[(i + q) % 4], .65, .2, .65) for q in range(4)]
                elif kind == 3: s.rect(xx - 17, b - 46, 34, 32, (92, 52, 36), .5); s.rect(xx - 17, b - 36, 34, 6, (246, 232, 206), .6); s.rect(xx - 17, b - 50, 34, 5, (60, 30, 22), .5)
                else: s.ball(xx, b - 28, 19, 15, CR[3], .6, .3, .5); s.ball(xx, b - 41, 11, 9, (252, 246, 234), .7, .2, .7)
            s.rect(x, b - 8, 46, 9, (40, 36, 34), .2); x += n * 42 + 20
    s.use("GRILL", (116, 70, 48), .34); W, H = s.w, s.ht; [s.rect(0, 28 * i, W, 2, (70, 42, 30), .2) for i in range(9)]; [(s.rect(x, 40, 96, 120, (226, 200, 150), .62), [s.rect(x + 32 * i, 40, 3, 120, (60, 36, 26), .1) for i in range(4)], s.rect(x, 98, 96, 3, (60, 36, 26), .1)) for x in (20, 208, 396)]; s.rect(0, 186, W, 70, (60, 34, 30), .2)
    for x in (160, 350): glow(s, x, 80, 40, 70, (255, 180, 90), .8, 1.0); s.rect(x - 8, 0, 16, 60, (190, 130, 70), .5); s.ball(x, 64, 24, 10, (206, 146, 80), .7, .3, .6); s.ball(x, 214, 40, 8, (40, 34, 34), .1, 0, .8); s.ball(x, 212, 22, 5, (255, 120, 50), 1.0, .1, 1.0)
    s.use("RAMEN", (110, 44, 38), .34); W, H = s.w, s.ht; s.rect(0, 0, W, 38, (40, 32, 32), .15); [(s.ball(40 + 86 * i, 58, 24, 28, (240, 70, 54), .95, .1, .9), s.rect(34 + 86 * i, 28, 12, 5, INK)) for i in range(6)]; s.rect(20, 106, 210, 100, (30, 30, 32), .1); [s.rect(34, 120 + 15 * i, 90 + 12 * ((i * 3) % 6), 5, W_, .7) for i in range(5)]
    for i in range(4): x = 276 + 62 * i; s.ball(x, 150, 27, 15, (236, 226, 206), .6, .1, .8); s.ball(x, 143, 23, 8, (226, 160, 80), .7, .1, .9); s.ball(x + 6, 141, 6, 5, (255, 240, 200), .8, 0, 1)
    s.rect(0, 210, W, 46, (70, 46, 36), .25); s.rect(0, 206, W, 6, (190, 130, 80), .5)
    s.use("LOBBY", (240, 222, 190), .66); W, H = s.w, s.ht; yy, xx = np.mgrid[0:H, 0:W] + .5; s.paint(np.clip((yy - 196) / 2, 0, 1), (150, 124, 98), .40); s.rect(0, 0, W, 22, (255, 246, 226), .95); s.rect(20, 120, 150, 46, (52, 50, 50), .12); [s.rect(24 + 18 * i, 124, 15, 38, (72, 70, 70), .15) for i in range(8)]; s.rect(16, 112, 158, 9, (170, 112, 64), .5); s.paint(s.disc(236, 92, 36), (48, 46, 46), .1); s.paint(s.disc(236, 92, 31), (226, 222, 206), .7); s.rect(300, 50, 60, 146, (150, 84, 52), .5); frame_rect(s, 300, 50, 60, 146, 5, (90, 50, 30), .2)
    s.use("CURTAIN", (206, 178, 130), .34); yy, xx = np.mgrid[0:s.ht, 0:s.w] + .5; s.A[:] *= (.64 + .30 * np.abs(np.sin(xx / 11 + .6 * np.sin(yy / 70))) + .10 * yy / 256)[..., None]; s.M[:] = s.A * .34
    s.use("GAME", (12, 14, 30), .2); [s.rect(8 + 14 * int(g.integers(8)), 12 + 14 * int(g.integers(16)), 12, 12, NE[int(g.integers(6))], 1.0) for _ in range(58)]; s.paint(s.text("wide", "1UP", 30, 104, 68, 34), W_, 1.0)
    s.use("CAFE", (214, 176, 122), .46); W, H = s.w, s.ht; s.rect(0, 196, W, 124, (112, 66, 42), .28); s.rect(0, 188, W, 9, (190, 140, 80), .45)
    for i in range(3): x = 26 + 166 * i; s.paint(s.rrect(x, 30, 126, 190, 60), (70, 116, 122), .45); s.paint(s.rrect(x + 10, 42, 106, 166, 50), (236, 206, 150), .6); [s.line(x + 63, 126, x + 63 + 46 * math.cos(a), 126 + 62 * math.sin(a), 4, (150, 70, 50), .4) for a in np.arange(8) * math.pi / 4]; s.ball(x + 63, 126, 13, 13, (206, 140, 50), .7, .2, .8)
    for i in range(4): glow(s, 20 + 158 * i, 60, 40, 60, (255, 200, 120), .6, 1.0); s.ball(20 + 158 * i, 54, 14, 18, (255, 216, 140), 1.0, .2, .9); s.ball(66 + 126 * i, 240, 42, 7, (244, 238, 226), .5, .1, .9)
    TC = ((26, 120, 140), (226, 170, 50), (196, 60, 44), (240, 232, 210), (40, 90, 150)); s.use("TILES", (236, 228, 206), .34)          # hand-painted tile counter front
    for j in range(5):
        for i in range(8): x, y = 64 * i, 64 * j; a, b = TC[(i + 2 * j) % 5], TC[(i * 3 + j + 1) % 5]; s.rect(x + 2, y + 2, 60, 60, (240, 232, 210), .36); s.ball(x + 32, y + 32, 25, 25, a, .34, 0, .95); s.ball(x + 32, y + 32, 13, 13, (240, 232, 210), .36, 0, .95); s.ball(x + 32, y + 32, 7, 7, b, .36, 0, .95); [s.ball(x + p, y + q, 10, 10, b, .34, 0, .95) for p in (4, 60) for q in (4, 60)]; frame_rect(s, x, y, 64, 64, 1.5, (150, 140, 124), .2)
    for i, (wall, cur, lamp) in enumerate((((238, 206, 156), (246, 232, 206), 1.0), ((186, 190, 196), (222, 222, 220), .30), ((226, 190, 140), (190, 120, 84), .85), ((96, 104, 116), (176, 180, 184), .12))):                                 # flats: lit, curtained, warm, dark
        s.use(f"APT{i}", wall, .62 * lamp + .04); W, H = s.w, s.ht; s.rect(0, 244, W, 76, (110, 78, 54), .30 * lamp + .02); glow(s, 180, 104, 70, 70, (255, 226, 166), .6 * lamp, 1.0); s.rect(0, 0, W, 16, W_, .6 * lamp)
        s.rect(20, 190, 116, 62, (96, 104, 112), .25 * lamp); s.rect(28, 174, 100, 26, (120, 128, 136), .25 * lamp); s.rect(60, 84, 56, 44, (70, 92, 100), .3 * lamp); s.rect(176, 122, 6, 110, (60, 54, 50), .2); s.paint(fill((H, W), [[(160, 124), (198, 124), (190, 92), (168, 92)]]), (255, 232, 180), 1.0 * lamp)
        for a, b in ((0, 34), (W - 38, W)) if i != 1 else ((0, 120), (150, W)): k = (slice(0, H), slice(a, b)); f = .74 + .26 * np.abs(np.sin(np.arange(b - a) / 6.0)); s.A[k] = np.array(cur) / 255 * f[None, :, None]; s.M[k] = s.A[k] * (.45 * lamp + .03)
    return np.clip(s.a, .004, 1), normal_from(s.h, 1.4), np.dstack([np.ones((N, N)), s.r, met]), np.clip(s.e, 0, 1)


# ------------------------------------------------------------------------------------------------ brick, facade and ground sheets
def ramp(t, *cols):
    """Blend through sRGB byte colours with t in 0..1."""
    C = np.array(cols, float) / 255; t = np.clip(t, 0, 1) * (len(C) - 1); i = np.minimum(t.astype(int), len(C) - 2); f = (t - i)[..., None]; return C[i] * (1 - f) + C[i + 1] * f


BRICK_TONES = ((176, 164, 146), (206, 196, 178), (222, 214, 198), (234, 228, 214), (242, 238, 228))


def tex_brick():
    """40 courses of pale face brick in struck dark mortar, as on The Cavern; Zach's buff brick is the same sheet, tinted."""
    g = np.random.default_rng(1926); R, C = 40, 14; y, x = np.mgrid[0:N, 0:N] + .5; r = (y / N * R).astype(int); xs = (x / N * C + (r % 2) * .5) % C; c = xs.astype(int); fx, fy = xs - c, y / N * R - r
    e = np.minimum(np.minimum(fx, 1 - fx) * N / C, np.minimum(fy, 1 - fy) * N / R) - 4.2; j = np.clip(1 - e, 0, 1); r1, r2 = g.random((R, C))[r, c], g.random((R, C))[r, c]; fine, mid, drag = noise(N, N, 3, 3, .3, 30, seed=1), noise(N, N, 3, 3, 1.2, .3, seed=2), noise(N, N, 18, 3, .6, 6, seed=3)
    a = ramp(.10 + .80 * r1 ** .8 + .30 * (mid - .5), *BRICK_TONES) * (.84 + .18 * fine + .16 * drag)[..., None]; a[r2 > .95] *= .80; a = a * (1 - j[..., None]) + np.array([.24, .215, .195]) * (.8 + .3 * fine)[..., None] * j[..., None]
    h = np.clip(e / 4, 0, 1) * (.70 + .16 * r2) + .18 * drag + .10 * fine; return a, h, .56 + .34 * j + .10 * (fine - .5), np.zeros((N, N))


def facade_band(k, h, hm, wm):
    """albedo, height, roughness, metal for one band of the facade sheet."""
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 100 + 17 * s + len(k) * 7 + ord(k[0])); fine, mid = n(.3, 20, s=1), n(1.2, .4, s=2); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N)); tri = lambda a, t=(1, 1, 1): a[..., None] * np.array(t, float)
    if k == "STUCCO": lump = n(.6, 3, 14, 7); a = one * (.93 + .06 * (mid - .3) + .10 * (fine - .5) + .10 * (lump - .5)) * (1 - .06 * np.clip((n(1.4, .2, 3, 5) - .55) * 4, 0, 1)); return tri(a), .4 * fine + .9 * lump, .90 * one, 0
    if k == "PBRICK":                                   # brick under many coats of paint
        ch, cw = 10, N / 72; r = y // ch; xs = (x + (r % 2) * cw / 2) % N; c = (xs // cw).astype(int) % 72; u, v = xs % cw, y % ch; j = np.clip(1.9 - np.minimum(np.minimum(u, cw - u), np.minimum(v, ch - v)), 0, 1); t = np.random.default_rng(12).random((32, 72))[r % 32, c]; a = (.90 + .09 * (t - .5) + .12 * (mid - .5) + .06 * (fine - .5)) * (1 - .34 * j); return tri(a), .9 * (1 - j) + .12 * t + .2 * fine, .66 + .15 * j, 0
    if k == "LAP": p = (y / h * 8) % 1; a = (.80 + .20 * p) * (.94 + .12 * (mid - .5) + .05 * (fine - .5)); a = np.where(p < .09, a * .42, a); return tri(a), 1 - p, .58 * one, 0
    if k == "PANEL":                                    # fibre-cement sheets 3.0 x 1.5 m with open joints
        pw, ph = N / 8, h / 2; u, v = x % pw, y % ph; j = np.clip(1.5 - np.minimum(np.minimum(u, pw - u), np.minimum(v, ph - v)), 0, 1); tone = np.random.default_rng(4).random((2, 8))[(y // ph).astype(int) % 2, (x // pw).astype(int) % 8]; a = (.93 + .035 * (tone - .5) + .05 * (mid - .5)) * (1 - .55 * j); return tri(a), 1 - j, .62 * one, 0
    if k == "BOARD":                                    # weathered and charred boards, 15 cm
        bh = h / 14; r = (y // bh).astype(int); gr = noise(h, N, hm * 8, wm * .8, 1.0, .5, seed=61); q = np.random.default_rng(3); off = q.random(14) * N; seg = ((x + off[r % 14]) // (N / 5)).astype(int) % 5; t = q.random((14, 5))[r % 14, seg]; e = (y % bh < 1.6) | (((x + off[r % 14]) % (N / 5)) < 2); a = (.46 + .42 * t + .55 * (gr - .5) + .12 * (fine - .5)) * np.where(e, .35, 1); return ramp(a, (22, 20, 20), (120, 114, 110), (236, 226, 214)), gr * .7 - 1.0 * e, .80 * one, 0
    if k == "VSIDE": p = (x % 32) / 32; e = p < .09; a = (.92 + .08 * (mid - .5)) * np.where(e, .48, 1) * (.97 + .05 * np.random.default_rng(6).random(64)[(x // 32).astype(int) % 64]); return tri(a), 1.0 - e, .58 * one, 0
    if k == "CONCRETE":                                 # foundation: pour lines, tie holes, stains
        pw, ph = N / 6, h / 3; u, v = x % pw, y % ph; jt = np.clip(1.6 - np.minimum(np.minimum(u, pw - u), np.minimum(v, ph - v)), 0, 1); st = np.clip((noise(h, N, hm * .25, wm * 2, 1.2, .3, seed=9) - .55) * 3, 0, 1); a = (.60 + .20 * (mid - .5) + .12 * (fine - .5) - .07 * st) * (1 - .30 * jt); return tri(a, (1, .985, .955)), .3 * fine + .3 * mid - .8 * jt, .84 * one, 0
    if k == "WOOD": gr = noise(h, N, hm * 9, wm * .7, 1.0, .5, seed=61); pl = y % 21 < 1.5; a = (.68 + .55 * gr) * np.where(pl, .6, 1); return tri(a, (1, .97, .92)), gr * .5 - pl, .55 * one, 0
    if k == "METAL": return tri(one * (.90 + .12 * mid)), .5 * one, .30 + .18 * mid, .75
    if k == "STEEL": return tri(one * (.90 + .14 * (mid - .3))), .5 + .1 * fine, .46 + .16 * mid, .35
    return tri(.92 + .08 * mid + .04 * (fine - .5)), .5 + .1 * fine, .48 + .12 * mid, 0                # PAINT


def ground_band(k, h, hm, wm):
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 300 + 13 * s + ord(k[0]) + len(k)); fine, mid = n(.25, 30, s=1), n(1.3, .3, s=2); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N)); tri = lambda a, t=(1, 1, 1): a[..., None] * np.array(t, float)
    if k == "MEMB": d = np.clip((n(1.3, .15, 4, 3) - .55) * 3, 0, 1); lap = np.clip(1 - np.abs(x % 256 - 128) / 2.5, 0, 1); a = .86 - .09 * d * (.6 + .6 * fine) - .10 * lap + .05 * (fine - .5); return tri(a, (.99, 1, .99)), .2 * fine + .5 * lap - .2 * d, .62 + .25 * d, 0
    if k == "GRIT": lap = np.clip(1 - np.abs(y % 96 - 48) / 1.6, 0, 1); a = .56 + .22 * (fine - .5) + .22 * (mid - .5) - .16 * lap; return tri(a, (1, 1, .99)), .7 * fine + .5 * lap, .93 * one, 0
    if k == "FLAG": q = np.maximum(np.clip(1 - (np.minimum(x % 192.0, 192 - x % 192.0) - 1.5) / 2, 0, 1) * (x < 2040), np.clip(1 - (np.minimum(y % (h / 2), h / 2 - y % (h / 2)) - 1.5) / 1.5, 0, 1)); a = np.where(n(0, 6, 13, 3) > .96, .84, 1) * (.64 + .10 * (mid - .5) + .14 * (fine - .5)) * (1 - .42 * q); return tri(a, (1, .985, .95)), .4 * fine + .3 * mid - .9 * q, .90 - .06 * mid, 0
    if k == "SEAM": p = x % 64; rib = np.clip(1 - np.abs(p - 32) / 4, 0, 1); a = (.84 + .12 * (mid - .5)) * (1 - .30 * np.clip(1 - np.abs(p - 39) / 3, 0, 1)) + .08 * rib; return tri(a), rib, .42 * one, .35
    if k == "SOLAR":                                    # blue-black modules, 1.0 m wide, white frames and busbars
        u, v = x % 256, y % 128; f = (np.minimum(u, 256 - u) < 4) | (np.minimum(v, 128 - v) < 3); cell = ((u - 4) % 41.3 < 1.6) | ((v - 3) % 40.6 < 1.4); a = tri(.9 + .2 * (mid - .5), (.055, .075, .15)); a[cell] = (.16, .19, .27); a[f] = (.66, .68, .70); return a, f * .8, np.where(f, .4, .16), np.where(f, .6, .1)
    return ramp(.2 + .8 * (fine - .1), (48, 36, 28), (78, 60, 46), (116, 94, 74)), fine, .96 * one, 0       # SOIL


def sheet(mat, fn, ks):
    al, nr, om = np.zeros((N, N, 3)), np.zeros((N, N, 3)), np.ones((N, N, 3)); bands, rows = SHEETS[mat]
    for k, (h, hm, wm, _) in bands.items():
        r = slice(*rows[k]); t = fn(k, h, hm, wm); ht = np.broadcast_to(t[1], (h, N)).astype(float); al[r] = np.clip(t[0], .004, 1); nr[r] = normal_from(ht, ks.get(k, 1.6)); om[r, :, 0] = np.clip(.72 + .5 * blur(ht, 2), .6, 1); om[r, :, 1] = np.clip(t[2], .05, 1); om[r, :, 2] = t[3]
    return al, nr, om


def textures():
    """Material -> (albedo, normal, ORM[, emission]); the cutouts are (RGBA albedo, emission). Every sheet is 2048 x 2048."""
    a, h, r, m = tex_brick(); brick = (np.clip(a, .004, 1), normal_from(h, 2.8), np.dstack([np.clip(.68 + .42 * blur(h, 2), .6, 1), np.clip(r, .05, 1), m]))
    return {"HW_Brick": brick, "HW_Facade": sheet("HW_Facade", facade_band, {"PAINT": .4, "STEEL": .5, "METAL": .4, "LAP": 2.0, "VSIDE": 2.0, "BOARD": 2.2, "STUCCO": 2.0}), "HW_RoofGround": sheet("HW_RoofGround", ground_band, {"SEAM": 2.4}), "HW_Interior": tex_interior(), "HW_Signage": tex_signage(), "HW_DecalCutouts": tex_cutouts()}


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
    root = bpy.data.objects.new("HawApizzaBlock_Markers", None); sc.objects.link(root)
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
OBJECTS = ("Haw_Cavern", "Haw_ZachsShack", "Haw_Toji", "Haw_PorQueNo", "Haw_4703", "Haw_JaCivas", "Haw_ApizzaScholls", "Haw_BarOfTheGods", "Haw_Signage", "Haw_Interior", "Haw_Site")
KINDS = {"BOX_": 120, "FLOOR_": 60, "PROP_": 80, "POLE_": 20}                                      # least number of each marker kind
# What to cut out of the old city shell: each rectangle holds one survey footprint (4703 as really built) and nothing of any other building. (x, z, width, depth)
SHELL_CUTS = {"1S2E06BD-27100-B1": (566.90, -182.80, 11.40, 17.60), "1S2E06BD-27200-B1": (577.50, -185.30, 10.90, 20.10), "1S2E06BD-27300-B2": (587.30, -200.30, 20.30, 35.20),
              "1S2E06BD-27400-B1": (618.20, -182.25, 10.25, 16.50), "1S2E06BD-27500-B2": (627.75, -191.55, 50.25, 26.40), "1S2E06BD-27900-B1": (677.25, -196.10, 92.25, 31.70)}
OLD_OBBS = {"1S2E06BD-27100-B1": (572.6, -174.0), "1S2E06BD-27200-B1": (582.8, -175.2), "1S2E06BD-27300-B2": (597.6, -182.7), "1S2E06BD-27400-B1": (623.3, -174.0), "1S2E06BD-27500-B2": (655.1, -178.5), "1S2E06BD-27900-B1": (723.3, -180.3)}   # centres in sim_v4_instances.json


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
        if m not in ("HW_Brick", *GLASS): vv = np.array(b.uv)[:, 1]; assert vv.min() >= 0 and vv.max() <= 1, (o, m, "v leaves the sheet")
    print(f"lowest grade {DEM_MIN:.2f}, foundations to {Y_SKIRT:.2f}"); print("triangles", stats, "total", tris); print("by material", mats)
    kinds = {k: sum(m[0].startswith(k) for m in MARK) for k in KINDS}; print("markers", len(MARK), kinds); print("bounds", lo.round(3), hi.round(3)); [print(f"  {i}  shell_cut Rect2({x:.2f}, {z:.2f}, {w:.2f}, {d:.2f})  old_obb Vector2({OLD_OBBS[i][0]}, {OLD_OBBS[i][1]})") for i, (x, z, w, d) in SHELL_CUTS.items()]
    assert set(stats) == set(OBJECTS) and set(mats) == set(MATS), (stats, mats); check_bounds(lo, hi); assert MIN_TRIS <= tris <= MAX_TRIS, f"{tris} triangles"; assert sum(kinds.values()) == len(MARK) and all(kinds[k] >= v for k, v in KINDS.items()); check_markers(); check_shell_cuts(); return tris


def check_reveals():
    """Window and door linings must face into their opening, never into the wall."""
    bad = 0
    for o, m, i, j, c in REVEALS:
        b = BUCKETS[(o, m)]
        for f in b.f[i:j]: P = [np.array(b.v[k]) for k in f]; bad += float(normal(P) @ (c - sum(P) / len(P))) <= 0
    assert not bad, f"{bad} reveal faces look into the wall"; print(f"{len(REVEALS)} reveals face inward to their openings")


def check_bounds(lo, hi):
    """Walls stay on the surveys; only awnings, signs, the hedge and the street seats reach past them."""
    for got, a, b, what in ((lo[0], AX0 - 1.15, AX0 - .9, "west"), (hi[0], QX1 - .4, QX1 + .45, "east"), (lo[2], -200.0, -199.8, "north"), (hi[2], -160.7, -160.4, "south"), (lo[1], Y_SKIRT - .01, Y_SKIRT + .01, "foundation"), (hi[1], E_TOP, E_TOP + 2.1, "top")): assert a - .01 <= got <= b + .01, f"{what}: {got:.3f} outside {a:.3f} .. {b:.3f}"
    for k, R in BUILT.items(): assert dem_min(R) - Y_SKIRT >= 1.199, f"foundation of {k} too shallow"
    for n, p, R, s in MARK:                             # no indoor floor may have terrain coming through it
        if n.startswith("FLOOR") and abs(R[1, 1]) > .9999 and p[1] - dem(p[0], p[2]) < 1.2:
            m = max(dem(x, z) for x in np.linspace(p[0] - s[0] / 2, p[0] + s[0] / 2, 9) for z in np.linspace(p[2] - s[2] / 2, p[2] + s[2] / 2, 9)); assert m < p[1] + s[1] / 2 - .01, f"terrain at {m:.2f} breaks through floor {n} at {np.round(p, 2)}, top {p[1] + s[1] / 2:.2f}"


def check_markers():
    """Every collider is a right-handed, unsheared box with real size, and every way in is level and clear."""
    for n, p, R, s in MARK: assert np.allclose(R.T @ R, np.eye(3), atol=1e-6) and np.linalg.det(R) > .999 and min(s) > .01, n

    def ground(x, z, f):
        best = -1e9                                     # highest walkable surface below head height
        for n, p, R, s in MARK:
            if n.startswith("FLOOR"):
                up = R[:, 1]; q = V(x, f + .8, z); y = q[1] - ((q - np.array(p)) @ up - s[1] / 2) / up[1]; l = np.abs(R.T @ (V(x, y, z) - np.array(p))) - np.array(s) / 2
                if y < f + .5 and max(l) < 1e-3: best = max(best, y)
        return best
    hits = lambda x, y, z, r, kinds: [n for n, p, R, s in MARK if n.startswith(kinds) and (lambda l: l[0] < r and l[1] < .6 and l[2] < r)(np.abs(R.T @ (V(x, y + 1.0, z) - np.array(p))) - np.array(s) / 2)]
    for name, x, z0, f, z1 in DOORS:                    # a walker 1.7 m tall going north from the Hawthorne sidewalk
        last = walk(x, z0 + .05)
        for z in np.linspace(z0 - .02, z1, 60):
            y = ground(x, z, f); assert y > -1e8, f"{name}: no floor at z {z:.2f}"; assert abs(y - last) < .09, f"{name}: step of {y - last:.3f} m at z {z:.2f}"; last = y; b = hits(x, y, z, .25, ("BOX_", "PROP_")); assert not b, f"{b} blocks {name} at z {z:.2f}"
        assert abs(last - f) < .03, f"{name}: ends {last - f:+.3f} m off the floor"
    for x in np.arange(AX0 + .3, QX0 - .3, .15):       # the public walk stays open from end to end, just inside the kerb
        z = curb(x) - .32; h = hits(x, walk(x, z), z, .26, ("BOX_", "PROP_", "POLE_")); assert not h, f"{h} blocks the sidewalk at x {x:.1f}"
    print(f"{len(DOORS)} entrances walked, sidewalk clear")


def check_shell_cuts():
    """Each suggested rectangle covers its own survey footprint and keeps clear of every other surveyed building."""
    for (i, (x, z, w, d)), R in ((c, BUILT[next(k for k, v in IDS.items() if v == c[0])]) for c in SHELL_CUTS.items()):
        assert all(x < a < x + w and z < b < z + d for a, b in R), i
        for o, ring in OTHERS: assert not any(x < a + (c - a) * t < x + w and z < b + (e - b) * t < z + d for (a, b), (c, e) in zip(ring, ring[1:]) for t in np.linspace(0, 1, 41)), f"shell_cut {i} reaches {o}"


def verify_glb(path):
    data = path.read_bytes(); n = struct.unpack_from("<I", data, 12)[0]; g = json.loads(data[20:20 + n]); blob = data[28 + n:]; tris, lo, hi = 0, np.full(3, 1e9), np.full(3, -1e9); names = {q["name"]: q for q in g["nodes"]}
    for q in (*OBJECTS, "HawApizzaBlock_Markers"): assert q in names, f"missing node {q}"
    for q in OBJECTS: assert not any(k in names[q] for k in ("translation", "rotation", "scale", "matrix")), f"{q} is not at the origin"
    kids = [g["nodes"][i]["name"] for i in names["HawApizzaBlock_Markers"]["children"]]; assert len(kids) == len(MARK) and all(sum(k.startswith(p) for k in kids) >= v for p, v in KINDS.items())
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
    alpha = g["textures"][mats[CUTOUT]["pbrMetallicRoughness"]["baseColorTexture"]["index"]]["source"]; assert len(g["images"]) == 19, len(g["images"]); tmp = Path(tempfile.mkdtemp(prefix="hawapz_verify_"))
    try:
        for i, im in enumerate(g["images"]):
            bv = g["bufferViews"][im["bufferView"]]; raw = blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]; assert raw[:8] == b"\x89PNG\r\n\x1a\n", im.get("name"); assert i != alpha or raw[25] == 6, "the cutout sheet lost its alpha"
            p = tmp / f"{i}.png"; p.write_bytes(raw); q = bpy.data.images.load(str(p)); q.colorspace_settings.name = "Non-Color"; a = np.empty(len(q.pixels), np.float32); q.pixels.foreach_get(a); a = a.reshape(-1, q.channels)[:, :3]
            print(f"  PNG {im.get('name', i):<28} {q.size[0]}x{q.size[1]}  max {a.max() * 255:.0f}  mean {a.mean() * 255:.0f}  {len(raw) / 1e6:.2f} MB"); assert tuple(q.size) == (N, N) and a.max() > .5 and a.std() > .005, f"{im.get('name')} is black, flat or the wrong size"; bpy.data.images.remove(q)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    print(f"RESULT {path.name}: {tris} tris, {len(mats)} materials, {len(g['images'])} PNGs, {len(kids)} markers, {len(data) / 1e6:.1f} MB, bounds {lo.round(2)} .. {hi.round(2)}")


# ------------------------------------------------------------------------------------------------ inspection sheet
VIEWS = [("zachs_toji_porqueno", (568.5, 57.6, -146.5), (598.0, 58.4, -168.0), 23, 1.0), ("apizza_bar_of_the_gods", (742.5, 58.6, -145.0), (726.5, 59.4, -165.0), 24, 1.0),      # name, eye, target, lens, daylight
         ("rear_roofs", (668.0, 98.0, -250.0), (668.0, 50.0, -184.0), 16, 1.0), ("dusk_porqueno_4703", (613.0, 57.0, -153.5), (627.5, 58.6, -166.5), 22, .10)]


def studio_ground():
    """Street, sidewalks and yards for the render only: quads draped on the DEM, with the kerbs where the game has them."""
    out = []; cut = lambda a, b, n: np.linspace(a, b, n + 1); RUNS = ((540, 634.5), (634.5, 673.5), (673.5, 713.2), (713.2, 730.2), (730.2, 800))
    out += [("Street", [(x, dem(x, z) - .02, z) for x, z in ((a, d), (b, d), (b, c), (a, c))]) for xs, zs in ((cut(540, 800, 52), cut(-164.5, -135, 6)),) for a, b in zip(xs, xs[1:]) for c, d in zip(zs, zs[1:])]
    out += [("Yard", [(x, dem(x, z) - .02, z) for x, z in ((a, d), (b, d), (b, c), (a, c))]) for xs, zs in ((cut(540, 800, 52), cut(-240, -165.9, 14)),) for a, b in zip(xs, xs[1:]) for c, d in zip(zs, zs[1:])]
    for p, q in RUNS:
        k = curb((p + q) / 2) + .02
        for a, b in zip(cut(p, q, 8), cut(p, q, 8)[1:]): out += [("Sidewalk", [(a, walk(a, k) - .01, k), (b, walk(b, k) - .01, k), (b, walk(b, -166.3) - .01, -166.3), (a, walk(a, -166.3) - .01, -166.3)]), ("Sidewalk", [(a, dem(a, k) - .05, k), (b, dem(b, k) - .05, k), (b, walk(b, k) - .01, k), (a, walk(a, k) - .01, k)])]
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
        so.rotation_euler = Vector(B((.40, -.70, -.60))).to_track_quat("-Z", "Y").to_euler(); sun.energy = 3.4 if day > .5 else 0.0; bg.inputs[0].default_value = (.42, .55, .78, 1) if day > .5 else (.16, .20, .42, 1); bg.inputs[1].default_value = .9 if day > .5 else .35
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
    bpy.ops.wm.read_factory_settings(use_empty=True); build(); tmp = Path(tempfile.mkdtemp(prefix="hawapz_tex_"))
    try:
        to_objects(make_materials(tmp, textures())); OUT.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", export_yup=True, export_apply=False, export_image_format="AUTO", export_tangents=True, export_vertex_color="ACTIVE", export_all_vertex_colors=False, export_animations=False, export_cameras=False, export_lights=False)
        patch_glb(OUT); verify_glb(OUT)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    if RENDER: render_sheet(RENDER)


if __name__ == "__main__":
    main()

