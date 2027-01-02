#!/usr/bin/env python3
"""
V16  WESTERN SE HAWTHORNE GATEWAY HERO  (SE 20th - 23rd: Jam on Hawthorne, Santa Barbara Apartments, Caldwell Apartments, 7-Eleven)
-----------------------------------------------------------------------------------------------------------------------------------
Blender --background --python scripts/build_v16_hero_haw_jam_22nd_gateway.py [-- --render /tmp/v16_hero_haw_jam_sheet] [--out x.glb]
python3 scripts/build_v16_hero_haw_jam_22nd_gateway.py --dry-run [--textures DIR]     geometry, budget, bounds, texture checks; no Blender

Sources (looked at, not invented):
  data/buildings.geojson            four surveyed footprints, projected with the repo's LocalProjection constants
  godot_sim/data/sim_runtime.json   the DEM every foundation, apron and prop stands on
  data/street_level_refs            1S1E02DA-4600-B1 (7-Eleven, north), -3700-B1 (2052, tower and fire escape on SE 21st), -3600-B1 (2128, SE 21st side
                                    and its low annex), -90000-B2 (taken of the neighbour, but it shows the Hawthorne front of 2128 at its east end)
  PortlandMaps Summer 2024 ortho    roofs, red tile caps, light well of 2128, green awnings, red umbrellas, the parklet in front of Jam
  Wikimedia Commons, 2022           Jam on Hawthorne: whole corner, front elevation with the sign, corner door, sandwich board, picket fence
  National Register 89000105        2052 is the Santa Barbara Apartments (1928): written description and two photographs; Commons has the yard in colour
  Portland Street Art Alliance      "Ladd's Circle" (Allison McClay, 2024), the mural round the north-east corner of the 7-Eleven, and its gable sign

Where the brief and the evidence disagree, the evidence wins. Jam's 1926 block is sage green stucco with black caps and awnings, and its signs
read "jam on HAWTHORNE". 2128 is terracotta painted stucco over a dark base, not exposed brick. Of the two apartment houses only 2052 is brick,
and neither has shops at street level. In 2022 the tables stood on a closed SE 23rd; the 2024 ortho shows that street open, so it stays clear here.
Interpretation, because no picture shows them: the shop fronts on Jam's parking lot, the middle of 2128's front with its entrance, all rear walls,
the south-east wall of the 7-Eleven, and interior positions. Street trees, signals and the TriMet stop are placed by the game, not here.

Geometry is authored in Godot world metres (x east, y up, z south) and exported 1:1, so the GLB mounts at Vector3.ZERO.
Collider volumes travel as empties under HawJam22nd_Markers (BOX_, FLOOR_, PROP_ centred; POLE_ at the foot; scale = size).
"""
import json
import math
import os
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
    if _py and "HAWJAM_REEXEC" not in os.environ:
        os.execve(str(_py[-1]), [str(_py[-1]), *sys.argv], {**os.environ, "HAWJAM_REEXEC": "1"})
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
OUT = arg("--out", ROOT / "godot_sim" / "assets_v4" / "v16_hero_haw_jam_22nd_gateway.glb").resolve()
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
IDS = {"jam": "1S1E02AD-22500-B1", "sb": "1S1E02DA-3700-B1", "cal": "1S1E02DA-3600-B1", "sev": "1S1E02DA-4600-B1"}
RJ, BJ = surveyed(IDS["jam"], 16, (-1646.44, -1586.03, -217.19, -171.27))
RB, BB = surveyed(IDS["sb"], 6, (-1741.34, -1713.55, -150.17, -124.01))
RC, BC = surveyed(IDS["cal"], 8, (-1697.82, -1668.90, -150.69, -127.65))
R7, B7 = surveyed(IDS["sev"], 6, (-1840.19, -1815.06, -160.92, -137.22))
RINGS = {"jam": RJ, "sb": RB, "cal": RC, "sev": R7}
OTHERS = []                                             # neighbours within reach, for the shell_cut check
for _f in _GJ["features"]:
    for _p in ([_f["geometry"]["coordinates"]] if _f["geometry"]["type"] == "Polygon" else _f["geometry"]["coordinates"]):
        _q = project(_p[0]); _id = _f["properties"]["BLDG_ID"]
        if -1900 < _q[0][0] < -1530 and -270 < _q[0][1] < -80 and _id not in IDS.values(): OTHERS.append((_id, _q))
del _GJ

WALK = .26                                              # pbot_sidewalks_v4 lies this far above the DEM
walk = lambda x, z: dem(x, z) + WALK


def dem_min(R):
    return min(dem(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t) for a, b in zip(R, R[1:] + R[:1]) for t in np.linspace(0, 1, 21))


YS = {k: dem_min(R) - 1.25 for k, R in RINGS.items()}   # the hill climbs 8 m over the site, so each building has its own foundation depth
# Jam on Hawthorne: three shop floors stepping up the hill, heads and parapets level
JW, JM, JC = 37.36, 37.50, 37.80                        # Hawthorne Hideaway, Jam's west room, Jam's corner room
J_LO, J_HEAD, J_ROOF, J_TOP, J_PEAK, J_TWR = 36.80, 40.50, 42.05, 42.82, 43.92, 43.62
JV, W_ROOF, W_TOP, X_ROOF = 37.70, 41.10, 41.55, 40.40  # floor of the clinic on SE 23rd; the parking-lot wing; the little rear extension
# Santa Barbara Apartments
BF = [34.62, 37.62, 40.62]; B_LO, B_ROOF, B_TOP, B_EAVE, B_APEX, YARD = 33.95, 43.50, 44.35, 46.35, 47.75, 34.42
# Caldwell Apartments: dark base, maroon band, three floors of flats
C_BAND, CF, C_ROOF, C_TOP, C_ANX = 37.55, [37.95, 40.85, 43.75], 46.65, 47.20, 41.95
# 7-Eleven
F7, S_LO, S_HEAD, S_ROOF, S_TOP, S_SHO, S_PEAK, MUR = 30.30, 28.95, 32.55, 33.75, 34.35, 34.50, 35.70, (30.30, 32.95)
DEPTH_Z = -179.4                                        # back wall of Jam's rooms


def srgb(r, g, b, k=1.0):
    f = lambda c: ((c / 255.0) / 12.92 if c <= 10.31 else ((c / 255.0 + 0.055) / 1.055) ** 2.4) * k
    return (f(r), f(g), f(b), 1.0)


WHITE = (1.0, 1.0, 1.0, 1.0)
BLACK, STEEL, GREYST, GALV, CHROME = srgb(30, 31, 34), srgb(50, 52, 56), srgb(98, 102, 104), srgb(176, 180, 184), srgb(222, 226, 230)
SAGE, INK_, CANV = srgb(160, 178, 142), srgb(38, 38, 46), srgb(34, 34, 40)
CASTC, YBRICK, WINW, BRONZE = srgb(226, 216, 196), srgb(206, 176, 120), srgb(240, 240, 236), srgb(64, 54, 48)
TERRA, DARKB, MAROON, CREAM, TAUPE7 = srgb(182, 116, 94), srgb(66, 58, 62), srgb(104, 34, 38), srgb(238, 231, 214), srgb(196, 176, 160)
GREEN7, TEAL, REDW, OAK, WAL, OFFWHITE, RED, NAVY = srgb(18, 122, 86), srgb(64, 190, 166), srgb(178, 66, 48), srgb(206, 150, 92), srgb(112, 72, 46), srgb(238, 236, 231), srgb(196, 30, 36), srgb(36, 50, 62)
LIME, STAPLE, BRASS = srgb(186, 200, 142), srgb(34, 92, 158), srgb(206, 164, 84)
CHAR, RATTAN, COPING = srgb(52, 50, 52), srgb(176, 128, 78), srgb(208, 204, 196)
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
BRICK_M = 3.3                                           # the brick sheet tiles every 3.3 m: 48 courses of 15 bricks
# Trim bands run the full width and repeat along u. name: (pixel rows, metres tall, metres wide, repeats upwards)
TBANDS = {"STUCCO": (512, 4.0, 16.0, True), "CAST": (320, 2.5, 16.0, True), "CONCRETE": (384, 3.6, 14.4, False), "CLAY": (384, 2.64, 14.08, True), "WOOD": (160, .9, 7.2, False),
          "METAL": (64, .30, 8.0, False), "STEEL": (64, .30, 8.0, False), "PAINT": (64, .30, 8.0, False), "CORR": (96, 2.7, 6.4, False)}
GBANDS = {"MEMB": (448, 4.6, 21.0, True), "LAWN": (384, 3.0, 16.0, True), "FLAG": (384, 3.0, 16.0, True), "HEDGE": (320, 1.6, 10.24, True), "SOIL": (256, 2.0, 16.0, True), "HEXT": (256, 1.6, 12.8, True)}
IBANDS = {"FLOORW": (128, 2.0, 16.0, True), "FLOORC": (128, 2.0, 16.0, True), "PLASTER": (64, .5, 8.0, False), "WALNUT": (96, 1.1, 8.8, False), "SUBWAY": (96, .9, 9.6, True)}


def _rows(bands, total):
    y, out = 0, {}
    for k, b in bands.items():
        out[k] = (y, y + b[0]); y += b[0]
    assert y == total, y
    return out


SHEETS = {"HJ_Facade": (TBANDS, _rows(TBANDS, N)), "HJ_RoofGround": (GBANDS, _rows(GBANDS, N)), "HJ_Interior": (IBANDS, _rows(IBANDS, 512))}
BAND_OF = {k: m for m, (b, _) in SHEETS.items() for k in b}
# Picture regions in pixels (x, y, w, h), y down. Interior pictures start below the interior bands.
IREG = {"JAMBAR": (0, 512, 1024, 320), "JAMDINE": (1024, 512, 1024, 320), "HIDEBAR": (0, 832, 1024, 320), "COOLER": (1024, 832, 1024, 320), "SNACK": (0, 1152, 1024, 320), "COFFEE": (1024, 1152, 512, 320), "CHECK": (1536, 1152, 512, 320),
        "VET": (0, 1472, 512, 320), "SHOPW": (512, 1472, 512, 320), "FOYER": (1024, 1472, 512, 320), "PASTRY": (1536, 1472, 512, 320), **{f"APT{i}": (256 * i, 1792, 256, 256) for i in range(6)}, "WIN0": (1536, 1792, 256, 256), "WIN1": (1792, 1792, 256, 256)}
SREG = {"MURG": (0, 0, 1216, 352), "MURN": (1216, 0, 832, 352), "JAMBL": (0, 352, 320, 416), "JAMFK": (320, 352, 320, 416), "SEVEN": (640, 352, 416, 416), "AFJAM": (1056, 352, 288, 416), **{f"POST{i}": (1344 + 176 * (i % 2), 352 + 208 * (i // 2), 176, 208) for i in range(4)},
        "VETB": (1696, 352, 352, 208), "HIDE": (1696, 560, 352, 208), "JAMBIG": (0, 768, 768, 256), "JAMCOL": (768, 768, 128, 256), "ESPR": (896, 768, 256, 128), "OPEN": (896, 896, 256, 128), "BOARD": (1152, 768, 256, 256), "ICE": (1408, 768, 256, 256), "PROPANE": (1664, 768, 256, 256)}
SWATCH = {n: i for i, n in enumerate(["white", "warm", "red", "green", "orange", "amber", "ice", "ink"])}
SW_Y = 1936                                             # row of flat glowing swatches, 64 px each
CREG = {"VALJ": (0, 0, 1024, 64), "VALV": (1024, 0, 1024, 64), "PICK": (0, 64, 1024, 192), "RAIL": (1024, 64, 512, 192), "DIAM": (1536, 64, 512, 64), "SCROLL": (1536, 128, 256, 128), "LEAD": (1792, 128, 256, 128),
        "CROWNG": (0, 256, 512, 192), "CROWNN": (512, 256, 512, 192), "N2239": (1024, 256, 96, 192), "N2052": (1120, 256, 192, 96), "N2128": (1120, 352, 192, 96), "N1505": (1312, 256, 192, 96), "N1930": (1312, 352, 192, 96), "MEDAL": (1504, 256, 128, 192),
        **{f"LEAF{i}": (512 * i, 448, 512, 512) for i in range(4)}, "IRIS": (0, 960, 512, 384), "MAPLE": (1024, 960, 512, 384), "QUOIN": (1536, 960, 128, 768), "JARCH": (1664, 960, 256, 384), "JGAB": (0, 1344, 1024, 240), "SLOTS": (1024, 1344, 512, 240)}
REGIONS = {**{k: ("HJ_Interior", r) for k, r in IREG.items()}, **{k: ("HJ_Signage", r) for k, r in SREG.items()}, **{k: ("HJ_DecalCutouts", r) for k, r in CREG.items()}}
MATS = ("HJ_Brick", "HJ_Facade", "HJ_RoofGround", "HJ_Interior", "HJ_Signage", "HJ_DecalCutouts", "HJ_GlassClear", "HJ_GlassTint")

# ------------------------------------------------------------------------------------------------ mesh buckets
BUCKETS, OBJ = {}, "HawJam_Jam"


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
        uv = np.array([(p @ s / BRICK_M, p @ t_ax / BRICK_M) for p in pts]); emit("HJ_Brick", pts, uv - np.floor(uv.min(0)), cols); return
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
    emit("HJ_Signage", pts, [((SWATCH[sw] * 64 + 32) / N, 1 - (SW_Y + 32) / N)] * len(pts), col, faces, smooth)


def glass(pts, out, mat="HJ_GlassClear"):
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

# ------------------------------------------------------------------------------------------------ shared parts
def box_ring(x0, x1, z0, z1):
    """South, east, north and west walls of a rectangle, all facing out."""
    return Wall((x0, z1), (x1, z1)), Wall((x1, z1), (x1, z0)), Wall((x1, z0), (x0, z0)), Wall((x0, z0), (x0, z1))


def flat(name, x0, x1, z0, z1, y, col=WHITE, up=True):
    T(name, [(x0, y, z1), (x1, y, z1), (x1, y, z0), (x0, y, z0)], col, UP if up else -UP)


def floor_mark(x0, x1, z0, z1, y, t=.30):
    mark("FLOOR", ((x0 + x1) / 2, y - t / 2, (z0 + z1) / 2), None, (x1 - x0, t, z1 - z0))


def slab4(kind, a, b, c, d, t=.30, lap=0):
    """Tilted slab collider whose top carries the corners a, b (one edge) and d, c (the opposite edge); lap runs it on past both."""
    a, b, c, d = (V(*p) for p in (a, b, c, d)); e1, e2 = (b - a + c - d) / 2, (d - a + c - b) / 2; s = unit(e1); up = np.cross(s, e2); up = unit(up if up[1] > 0 else -up); f = np.cross(s, up); m = (a + b + c + d) / 4
    mark(kind, m - up * t / 2, np.c_[s, up, f], (float(np.linalg.norm(e1)), t, abs(float(e2 @ f)) + 2 * lap))


def apron(x0, x1, z_in, z_out, y_in, name="FLAG", cuts=1, col=WHITE):
    """Paving from the public walk (south edge) up to a floor level (north edge), with its collider."""
    xs = np.linspace(x0, x1, cuts + 1)
    for a, b in zip(xs, xs[1:]):
        p = [(a, walk(a, z_out) + .012, z_out), (b, walk(b, z_out) + .012, z_out), (b, y_in, z_in), (a, y_in, z_in)]; T(name, p, col, UP); slab4("FLOOR", *p)

def skirt(R, top, ys, d=.012):
    """Buried concrete foundation round a footprint ring (survey order or any other), down to ys."""
    if sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(R, R[1:] + R[:1])) > 0: R = R[::-1]
    for a, b in zip(R, R[1:] + R[:1]):
        w = Wall(a, b); w.q("CONCRETE", -d, w.L + d, ys, top, d, mul(WHITE, .82))


def frame(w, h, d, us=(), vs=(), col=STEEL, t=.06, g="HJ_GlassClear", door=None, both=False, mat="PAINT"):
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

def room(x0, x1, z0, z1, y, top, fl="FLOORW", wc=WHITE, fc=WHITE, cc=OFFWHITE, sides="we"):
    """Shop interior open to the south."""
    flat(fl, x0, x1, z0, z1, y, fc); flat("PLASTER", x0, x1, z0, z1, top, cc, False)
    for k, w in (("w", Wall((x0, z1), (x0, z0))), ("e", Wall((x1, z0), (x1, z1))), ("n", Wall((x0, z0), (x1, z0)))):
        if k in sides + "n": w.q("PLASTER", 0, w.L, y, top, 0, wc)
    floor_mark(x0, x1, z0, z1, y); w = Wall((x0, z0), (x1, z0)); solid(w, 0, w.L, y - .2, top, -.25, .02); return w


def pendant(x, y, z, top, col=CHAR, r=.20, bulb="warm"):
    tube("PAINT", (x, y + .15, z), (x, top, z), .008, .008, 3, BLACK); tube("PAINT", (x, y, z), (x, y + .16, z), r, .05, 7, col); E(bulb, [(x + r * .8 * math.cos(a), y + .012, z + r * .8 * math.sin(a)) for a in np.arange(6) * math.pi / 3], -UP)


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

def blade(w, u, v0, v1, d0, d1, region, arm=True, th=.06, col=BLACK):
    """Sign hung at a right angle to the wall, read from both directions."""
    a, b = w.p(u, 0, d0), w.p(u, 0, d1)
    for s in (-1, 1):
        o = w.u * s * th / 2; l, r = (a, b) if s < 0 else (b, a)                                   # facing west, the street is on the reader's right
        S(region, [l + o + UP * v0, r + o + UP * v0, r + o + UP * v1, l + o + UP * v1])
    box("PAINT", (a + b) / 2 + UP * (v0 + v1) / 2, (th * .96, v1 - v0 + .03, d1 - d0 + .03), col, skip="we", R=np.c_[w.u, UP, w.n])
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
    for s in (-1, 1): S(region, [q(-s * .31, .02, -s * .24), q(s * .31, .02, -s * .24), q(s * .31, .88, -s * .03), q(-s * .31, .88, -s * .03)][::1])
    mark("PROP", (x, y + .45, z), R, (.62, .9, .48))

def arch(w, name, u0, u1, vs, top, d=0.0, col=WHITE, depth=.2, n=6, back=False, rc=None):
    """Fill a rectangular hole above its springing line vs so that a round arch is left, with the curved reveal."""
    r, c = (u1 - u0) / 2, (u0 + u1) / 2; P = [(c - r * math.cos(math.pi * k / n), vs + r * math.sin(math.pi * k / n)) for k in range(n + 1)]
    for (a, va), (b, vb) in zip(P, P[1:]):
        T(name, [w.p(a, va, d), w.p(b, vb, d), w.p(b, top, d), w.p(a, top, d)], col, -w.n if back else w.n)
        if depth: T(name, [w.p(a, va, d), w.p(b, vb, d), w.p(b, vb, d - depth), w.p(a, va, d - depth)], mul(rc or col, .8), w.u * (c - (a + b) / 2) + UP * (vs - (va + vb) / 2))


def poly(name, pts, y, col=WHITE, up=True):
    """Level polygon from (x, z) corners; y may be a function of (x, z)."""
    T(name, [(x, y(x, z) if callable(y) else y, z) for x, z in pts], col, UP if up else -UP)


def strips(R, y, step, t=.30, grow=0.0):
    """Cover a footprint with level FLOOR boxes that never reach outside it (grow = 0), or reach it everywhere (grow > 0)."""
    z0, z1 = min(p[1] for p in R), max(p[1] for p in R); n = math.ceil((z1 - z0) / step)
    def span(z):
        X = sorted(a[0] + (b[0] - a[0]) * (z - a[1]) / (b[1] - a[1]) for a, b in zip(R, R[1:] + R[:1]) if (a[1] > z) != (b[1] > z)); return X[0], X[-1]
    for i in range(n):
        a, b = z0 + (z1 - z0) * i / n, z0 + (z1 - z0) * (i + 1) / n; S_ = [span(min(max(z, z0 + 1e-3), z1 - 1e-3)) for z in np.linspace(a, b, 5)]; x0, x1 = max(s[0] for s in S_) - grow, min(s[1] for s in S_) + grow
        if x1 - x0 > .1: floor_mark(x0, x1, a, b, y, t)


def awn(w, a, b, top, low, proj, val=None, vh=.30, col=CANV, sub=(0, 0, 1, 1), mat="PAINT", arms=True):
    """Shed awning with open ends, as on the whole Jam block: sheet, underside, valance and the pale frame arms."""
    q = [w.p(a, low, proj), w.p(b, low, proj), w.p(b, top, .03), w.p(a, top, .03)]; T(mat, q, col, UP + w.n, w.u); T(mat, [p - UP * .015 for p in q], mul(col, .6), -UP - w.n, w.u)
    if val: S(val, w.r(a, b, low - vh, low + .01, proj), sub=sub)
    elif vh: w.q("PAINT", a, b, low - vh, low + .01, proj, col)
    if vh: w.q("PAINT", a, b, low - vh, low + .01, proj - .01, mul(col, .7), back=True)
    for u in ((a + .04, b - .04) if arms else ()): tube("STEEL", w.p(u, low - .02, .02), w.p(u, low - .02, proj), .018, .018, 3, GALV); tube("STEEL", w.p(u, low - .02, proj), w.p(u, top, .03), .018, .018, 3, GALV)


def win(w, h, k, kind="DH", sill=YBRICK, mat="BRICK", rc=WHITE, lintel=True, dep=.13):
    """Apartment window: reveal, white frame, tinted glass, a room or blind behind it, sill and soldier course."""
    u0, u1, v0, v1 = h; us = {"PAIR": ((u0 + u1) / 2,)}.get(kind, ()); vs = {"DH": ((v0 + v1) / 2,), "PAIR": ((v0 + v1) / 2,)}.get(kind, ()); w.reveal(mat, h, dep, rc, sill=False)
    frame(w, h, -dep, us, vs, WINW, .075, "HJ_GlassTint"); S(f"APT{k % 6}", w.r(u0 - .32, u1 + .32, v0 - .03, v1 + .3, -dep - .13), mul(WHITE, (1.0, .8, .92, .7)[k % 4]))
    w.b("CAST" if mat == "BRICK" else mat, u0 - .07, u1 + .07, v0 - .11, v0, -dep, .07, sill, ends=False)
    if lintel: T("BRICK", w.r(u0 - .07, u1 + .07, v1, v1 + .23, .005), srgb(246, 226, 214), w.n, UP)


def flatwin(w, h, k, mat="BRICK"):
    """Painted window for walls nobody gets close to: one picture and a sill."""
    u0, u1, v0, v1 = h; S(f"WIN{k % 2}", w.r(u0, u1, v0, v1, .015)); w.q("CAST", u0 - .06, u1 + .06, v0 - .1, v0, .02, YBRICK if mat == "BRICK" else mul(TERRA, .8))


def picnic(x, z, y, yaw=0.0, col=REDW, L=1.8):
    """Picnic table: red boards on raw timber A-frames."""
    R = rot_y(yaw); q = lambda a, b, d: V(x, y, z) + R @ V(a, b, d); box("WOOD", q(0, .74, 0), (L, .05, .74), col, yaw)
    for s in (-1, 1):
        box("WOOD", q(0, .44, s * .66), (L, .05, .27), col, yaw); box("WOOD", q(s * L * .33, .40, 0), (.05, .09, 1.44), OAK, yaw)
        for t in (-1, 1): tube("WOOD", q(s * L * .33, 0, t * .62), q(s * L * .33, .72, t * .24), .05, .05, 4, OAK)
    mark("PROP", q(0, .39, 0), R, (L, .78, 1.58))


def barrel(x, z, y, col=TEAL, h=.92, r=.30):
    tube("WOOD", (x, y, z), (x, y + h / 2, z), r * .84, r, 9, col); tube("WOOD", (x, y + h / 2, z), (x, y + h, z), r, r * .84, 9, col, True); mark("PROP", (x, y + h / 2, z), None, (2 * r, h, 2 * r))


def umbrella(x, z, y, col, r=1.35, n=8, h=2.35):
    """Market umbrella: n gores over a pole, pale underside."""
    tube("WOOD", (x, y, z), (x, y + h + .45, z), .03, .03, 5, OAK); top = V(x, y + h + .5, z); P = [V(x + r * math.cos(2 * math.pi * k / n), y + h, z + r * math.sin(2 * math.pi * k / n)) for k in range(n)]
    for k, (a, b) in enumerate(zip(P, P[1:] + P[:1])): o = (a + b) / 2 - V(x, y + h, z); c = mul(col, 1 - .07 * (k % 2)); T("PAINT", [a, b, top], c, o + UP * 3); T("PAINT", [a, b, top], mul(c, .55), -o - UP * 3)
    mark("POLE", (x, y, z), None, (.14, h, .14))


def bush(x, z, y, rx, h, rz=None, col=WHITE, sq=.62, nu=8, nv=4):
    """Clipped shrub: a rounded, slightly boxy blob in the hedge texture."""
    rz = rz or rx; P, U = [], []
    for j in range(nv + 1):
        f = math.pi * (.10 + .90 * j / nv); ry, rr = -math.cos(f), max(math.sin(f), 0) ** sq
        for i in range(nu + 1): a = 2 * math.pi * i / nu; P.append((x + rx * rr * math.cos(a), y + h * (.5 + .5 * ry), z + rz * rr * math.sin(a))); U.append((i / nu * math.ceil(2 * math.pi * rx / 10.24 * 4) / 4, j / nv))
    y0, y1 = SHEETS["HJ_RoofGround"][1]["HEDGE"]; uv = [(u, 1 - (y1 - 2 - v * (y1 - y0 - 4)) / N) for u, v in U]; k = nu + 1
    emit("HJ_RoofGround", P, uv, [mul(col, .55 + .45 * (i // k) / nv) for i in range(len(P))], [(j * k + i, (j + 1) * k + i, (j + 1) * k + i + 1, j * k + i + 1) for j in range(nv) for i in range(nu)], True); mark("PROP", (x, y + h / 2, z), None, (1.5 * rx, h, 1.5 * rz))


def bay(w, u0, u1, f, head, n, lo, rec=None, door=None, depth=1.2, wc=SAGE, val=None):
    """Shop bay of the Jam block: stucco bulkhead with a row of diamond tiles, black timber window wall, optional recessed entrance rec = (u0, u1)."""
    h = (u0, u1, lo, head); w.reveal("STUCCO", h, .14, wc, sill=False, left=depth if rec and rec[0] <= u0 else None, right=depth if rec and rec[1] >= u1 else None)
    for a, b in ((u0, u1),) if not rec else ((u0, rec[0]), (rec[1], u1)):
        if b - a > .2: window_wall(w, a, b, f, head, max(1, round((b - a) / (u1 - u0) * n)), lo, -.14, wc); solid(w, a, b, lo, f + .7, -.34, -.02); solid(w, a, b, f + .7, head, -.24, -.08)
    if not rec: return
    a, b = rec; flat_c = [w.p(a, head, 0), w.p(b, head, 0), w.p(b, head, -depth), w.p(a, head, -depth)]; T("STUCCO", flat_c, mul(wc, .85), -UP, w.u)
    if a > u0: q = Wall(w.xz(a, -.14), w.xz(a, -depth)); window_wall(q, 0, q.L, f, head, 1, lo, 0, wc); solid(q, 0, q.L, lo, head, -.12, .02)
    if b < u1: q = Wall(w.xz(b, -depth), w.xz(b, -.14)); window_wall(q, 0, q.L, f, head, 1, lo, 0, wc); solid(q, 0, q.L, lo, head, -.12, .02)
    P4 = [V(*w.p(u, walk(*w.xz(u, d)) + .012 if d == 0 else f, d)) for u, d in ((a, 0), (b, 0), (b, -depth), (a, -depth))]; T("FLAG", P4, mul(WHITE, .9), UP); slab4("FLOOR", *P4, lap=.08)
    frame(w, (a, b, f, head), -depth, [u for u in door if a + .1 < u < b - .1], (f + 2.32,), INK_, .07, door=(*door, f + 2.32), both=True); leaf(w, door[0] + .02, -depth, door[1] - door[0] - .04, f, INK_, hgt=2.26)
    for p, q in ((a, door[0]), (door[1], b)):
        if q - p > .05: solid(w, p, q, f - .2, head, -depth - .08, -depth + .04)
    solid(w, *door, f + 2.36, head, -depth - .08, -depth + .04)


def window_wall(w, a, b, f, head, n, lo, d, wc=SAGE, sill=.64):
    w.q("STUCCO", a, b, lo, f + sill, d, wc); w.q("PLASTER", a, b, f, f + sill, d - .06, LIME, back=True); S("DIAM", w.r(a + .08, b - .08, f + sill - .24, f + sill - .06, d + .008), sub=(0, 0, min(1, (b - a) / 2.9), 1)) if b - a < 3 else [S("DIAM", w.r(p, p + (b - a) / 2, f + sill - .24, f + sill - .06, d + .008), sub=(0, 0, min(1, (b - a) / 5.8), 1)) for p in (a, (a + b) / 2)]
    frame(w, (a, b, f + sill, head), d, [a + (b - a) * k / n for k in range(1, n)], (head - .50,), INK_, .08, both=True); w.b("PAINT", a, b, f + sill - .03, f + sill + .03, d, d + .05, INK_, ends=False)


def niche(w, a, b, f, head, d0, d1, col=OFFWHITE):
    """Ceiling and side walls between a window and the picture of the room behind it, so nobody looks past its edge."""
    T("PLASTER", [w.p(a, head, d0), w.p(b, head, d0), w.p(b, head, d1), w.p(a, head, d1)], col, -UP, w.u)
    for u, n in ((a, w.u), (b, -w.u)): T("PLASTER", [w.p(u, f, d0), w.p(u, f, d1), w.p(u, head, d1), w.p(u, head, d0)], mul(col, .9), n)


def crown(w, segs, base, t=.34, wc=SAGE, roof=None, cap=.17):
    """Stepped parapet: (u0, u1, top at u0, top at u1). Stucco face, black cap, and the face behind it down to the roof."""
    for i, (a, b, va, vb) in enumerate(segs):
        T("STUCCO", [w.p(a, base), w.p(b, base), w.p(b, vb), w.p(a, va)], wc, w.n); T("STUCCO", [w.p(a, roof or base, -t), w.p(b, roof or base, -t), w.p(b, vb, -t), w.p(a, va, -t)], mul(wc, .9), -w.n); e = .05
        q = lambda u, v, d: w.p(u, v, d); T("PAINT", [q(a, va - cap, e), q(b, vb - cap, e), q(b, vb + .02, e), q(a, va + .02, e)], INK_, w.n); T("PAINT", [q(a, va + .02, e), q(b, vb + .02, e), q(b, vb + .02, -t - .03), q(a, va + .02, -t - .03)], INK_, UP, w.u)
        for u, v, o, j in ((a, va, -w.u, i - 1), (b, vb, w.u, i + 1)):                             # returns where the next step is lower
            nv = (segs[j][3] if j < i else segs[j][2]) if 0 <= j < len(segs) else roof or base
            if v - nv > .02: m = max(nv, v - cap); T("PAINT", [q(u, m, e), q(u, v + .02, e), q(u, v + .02, -t), q(u, m, -t)], INK_, o); m > nv + .01 and T("STUCCO", [q(u, nv, 0), q(u, m, 0), q(u, m, -t), q(u, nv, -t)], wc, o)


# ------------------------------------------------------------------------------------------------ 2211-2239: the Jam block, 1926
JS, JE = Wall(RJ[10], RJ[11]), Wall(RJ[11], RJ[14])     # Hawthorne front, west to east; SE 23rd front, south to north
XE, ZS = RJ[11]
J_BAY = [(.60, 6.25), (6.70, 11.0), (11.45, 15.75), (16.25, 20.55), (21.0, 25.2)]
J_S, J_E = (25.7, 29.60), (2.30, 5.30)                  # corner room windows on the two streets; the door stands diagonally between them
J_GAB = (12.4, 16.0, 19.6)
V_BAY = [(20.6, 24.0), (24.5, 27.7), (28.2, 31.4)]      # clinic on SE 23rd


def build_jam():
    global OBJ
    OBJ = "HawJam_Jam"; w, e = JS, JE; lo, H = J_LO, J_HEAD; COL = .55
    s_holes = [(a, b, lo, H) for a, b in J_BAY] + [(J_S[0], w.L - COL, lo, H)]; w.skin("STUCCO", 0, w.L, lo, 42.30, s_holes, 0, SAGE)
    e_holes = [(COL, J_E[1], lo, H), (15.55, 16.55, lo, 39.9), (18.3, 19.4, lo, 40.1)] + [(a, b, lo, H) for a, b in V_BAY]; e.skin("STUCCO", 0, e.L, lo, 42.30, e_holes, 0, SAGE)
    bay(w, *J_BAY[0], JW, H, 5, lo, (4.50, 6.25), (4.85, 5.85)); bay(w, *J_BAY[1], JW, H, 4, lo); bay(w, *J_BAY[2], JM, H, 4, lo, (11.45, 13.10), (11.75, 12.75))
    bay(w, *J_BAY[3], JM, H, 4, lo); bay(w, *J_BAY[4], JM, H, 4, lo, (23.45, 25.2), (23.85, 24.85))
    # corner entrance: free column, glazed returns, diagonal door
    f = JC; w.reveal("STUCCO", (J_S[0], J_S[1], lo, H), .14, SAGE, sill=False, right=.01); e.reveal("STUCCO", (J_E[0], J_E[1], lo, H), .14, SAGE, sill=False, left=.01)
    window_wall(w, *J_S, f, H, 3, lo, -.14); window_wall(e, *J_E, f, H, 2, lo, -.14); pw, pe = w.xz(J_S[1], -1.3), e.xz(J_E[0], -1.3); c = (XE - COL / 2, ZS - COL / 2)
    for q in (Wall(w.xz(J_S[1], -.14), pw), Wall(pe, e.xz(J_E[0], -.14))): window_wall(q, 0, q.L, f, H, 1, lo, 0); solid(q, 0, q.L, lo, H, -.12, .02)
    d = Wall(pw, pe); m = d.L / 2; frame(d, (0, d.L, f, H), 0, (m - .52, m + .52), (f + 2.32,), INK_, .07, door=(m - .52, m + .52, f + 2.32), both=True); leaf(d, m - .50, 0, 1.0, f, INK_, hgt=2.26); solid(d, 0, m - .54, f, H, -.1, .02); solid(d, m + .54, d.L, f, H, -.1, .02); solid(d, m - .54, m + .54, f + 2.36, H, -.1, .02)
    box("STUCCO", (c[0], (lo + H) / 2, c[1]), (COL, H - lo, COL), SAGE, skip="tb"); mark("BOX", (c[0], (lo + H) / 2, c[1]), None, (COL, H - lo, COL)); poly("STUCCO", [w.xz(J_S[1], 0), (XE, ZS), e.xz(J_E[0], 0), pe, pw], H, mul(SAGE, .85), False); S("N2239", Wall(pe, e.xz(J_E[0], -.14)).r(.12, .30, f + 1.35, f + 1.80, .012))
    for a, b, q in ((*J_S, w), (*J_E, e)): solid(q, a, b, lo, f + .7, -.34, -.02); solid(q, a, b, f + .7, H, -.24, -.08)
    # clinic fronts, doors and the blind arch on SE 23rd
    for i, (a, b) in enumerate(V_BAY):
        h = (a, b, lo, H); e.reveal("STUCCO", h, .16, SAGE, sill=False); window_wall(e, a, b, JV, H, 3, lo, -.16, sill=.64) if i != 1 else frame(e, (a, b, JV, H), -.16, (a + 1.05, a + 2.1), (JV + 2.3,), INK_, .08); i == 1 and e.q("STUCCO", a, b, lo, JV, -.16, GREYST); S("VET" if i < 2 else "SHOPW", e.r(a - .5, b + .5, JV, H, -1.5))
    niche(e, 20.3, 31.7, JV, H + .01, -.1, -1.5); T("FLOORC", [e.p(20.4, JV, -.2), e.p(31.6, JV, -.2), e.p(31.6, JV, -1.5), e.p(20.4, JV, -1.5)], WHITE, UP)
    for a, b, v, c in ((15.55, 16.55, 39.9, srgb(96, 90, 76)), (18.3, 19.4, 40.1, srgb(44, 44, 50))): e.reveal("STUCCO", (a, b, lo, v), .18, SAGE, sill=False); e.q("WOOD", a, b, lo, v, -.18, c)
    S("JARCH", e.r(14.95, 17.15, 38.6, 41.9, .012)); tube("METAL", e.p(18.6, 38.75, -.18), e.p(18.6, 38.75, -.10), .03, .03, 5, BRASS)
    # parapets: black-capped steps, the shallow gable over the sign, the corner tower
    R, TP, G0, GM, G1 = J_ROOF, J_TOP, *J_GAB; B_ = TP + .36
    crown(w, [(0, .8, B_, B_), (.8, 5.9, TP, TP), (5.9, 6.9, B_, B_), (6.9, 11.3, TP, TP), (11.3, G0, B_, B_), (G0, GM, TP + .12, J_PEAK), (GM, G1, J_PEAK, TP + .12), (G1, 21.2, B_, B_), (21.2, 27.4, TP, TP), (27.4, 28.35, B_, B_), (28.35, 28.95, J_TWR + .30, J_TWR + .30), (28.95, 31.2, J_TWR, J_TWR), (31.2, w.L, J_TWR + .42, J_TWR + .42)], 42.30, roof=R)
    L = e.L; crown(e, [(0, .62, J_TWR + .42, J_TWR + .42), (.62, 2.75, J_TWR, J_TWR), (2.75, 3.35, J_TWR + .30, J_TWR + .30), (3.35, 8.6, TP, TP), (8.6, 11.0, B_, B_), (11.0, 14.3, TP + .05, TP + .05), (14.3, 15.0, B_, B_), (15.0, 17.3, TP, TP), (17.3, 18.0, B_, B_), (18.0, 23.9, TP - .1, TP - .1), (23.9, 24.6, B_ - .1, B_ - .1), (24.6, 31.3, TP - .1, TP - .1), (31.3, 32.0, B_ - .1, B_ - .1), (32.0, L - .7, TP - .1, TP - .1), (L - .7, L, B_ - .1, B_ - .1)], 42.30, roof=R)
    for a, b, v in ((3.0, 4.2, 41.30), (8.3, 9.5, 41.30), (12.35, 13.50, 41.28), (18.5, 19.6, 41.28), (22.5, 23.7, 41.42)): w.b("PAINT", a, b, v, v + .20, 0, .07, INK_, bottom=True)
    for a, b, v in ((6.5, 7.6, 41.45), (11.9, 13.0, 41.45), (14.9, 17.2, 41.95), (19.0, 19.9, 41.45), (27.9, 28.7, 41.45), (33.5, 34.6, 41.45)): e.b("PAINT", a, b, v, v + .20, 0, .07, INK_, bottom=True)
    T("PAINT", [e.p(9.8, 41.12, .02), e.p(10.1, 41.52, .02), e.p(9.8, 41.92, .02), e.p(9.5, 41.52, .02)], INK_, e.n); S("JGAB", w.r(12.2, 19.8, 41.72, 43.50, .012)); S("SLOTS", w.r(28.95, 31.35, 42.05, 43.25, .012)); S("SLOTS", e.r(.55, 2.75, 42.05, 43.25, .012))
    for q, a, b, v in ((w, .3, 6.45, None), (w, 6.6, 11.15, None), (w, 11.35, 15.85, None), (w, 16.15, 20.65, None), (w, 20.9, 25.35, None), (w, 25.55, 31.85, "VALJ"), (e, .12, 5.60, "VALJ"), (e, 20.3, 24.2, None), (e, 24.3, 27.9, "VALV"), (e, 28.0, 31.6, None)):
        awn(q, a, b, 40.80 + (.1 if q is e else 0), 40.10 + (.1 if q is e else 0), 1.25, v, sub=(.5 - (b - a) / 10, 0, .5 + (b - a) / 10, 1) if b - a < 5 else (0, 0, 1, 1))
    for u in (5.75, 15.95, 20.75, 25.4): tube("PAINT", w.p(u, 41.06, .02), w.p(u, 41.18, .24), .05, .09, 6, INK_); E("warm", [w.p(u + .07 * math.cos(t), 41.05, .22 + .07 * math.sin(t)) for t in np.arange(6) * math.pi / 3], -UP)
    rest_of_jam(); rooms_jam()


def rest_of_jam():
    """Plain walls of the survey ring, the parking-lot wing with its shop fronts, roofs and plant."""
    w, e = JS, JE; lo = J_LO - .3; G = mul(SAGE, .94)
    for i, j, top, rf in ((14, 15, J_TOP, J_ROOF), (15, 0, X_ROOF + .25, X_ROOF), (0, 1, X_ROOF + .25, X_ROOF), (1, 2, X_ROOF + .25, X_ROOF), (2, 3, W_TOP, W_ROOF), (3, 4, W_TOP, W_ROOF), (4, 5, W_TOP, W_ROOF), (5, 6, W_TOP, W_ROOF), (6, 7, W_TOP, W_ROOF), (7, 8, W_TOP, W_ROOF), (9, 10, J_TOP, J_ROOF)):
        q = Wall(RJ[i], RJ[j]); q.q("STUCCO", 0, q.L, lo - (.9 if i in range(2, 8) else 0), top, 0, G); solid(q, 0, q.L, YS["jam"], top, -.3, .02); coping(q, top, .3, INK_, 0, 0, rf, G)
    q = Wall((RJ[2][0], RJ[15][1]), RJ[9]); q.q("STUCCO", 0, q.L, W_ROOF - .1, J_TOP, 0, G); coping(q, J_TOP, .3, INK_, 0, 0, J_ROOF, G); solid(q, 0, q.L, W_ROOF, J_TOP, -.3, .02); q = Wall(RJ[15], (RJ[2][0], RJ[15][1])); q.q("STUCCO", 0, q.L, X_ROOF - .1, J_TOP, 0, G); coping(q, J_TOP, .3, INK_, 0, 0, J_ROOF, G)
    solid(w, 0, w.L, J_HEAD, J_TOP, -.3, .03); solid(e, 0, e.L, J_HEAD, J_TOP, -.3, .03); solid(w, 28.35, w.L, J_TOP, J_TWR, -.3, .03)
    for q, holes in ((w, [*J_BAY, (J_S[0], w.L)]), (e, [(0, J_E[1]), (15.55, 16.55), (18.3, 19.4), *V_BAY])):
        ed = [0] + [v for h in holes for v in h] + [q.L]
        for a, b in zip(ed[::2], ed[1::2]):
            if b - a > .05: solid(q, a, b, YS["jam"], J_HEAD, -.3, .02)
    for a, b in ((15.55, 16.55), (18.3, 19.4), *V_BAY): solid(e, a, b, YS["jam"], J_HEAD, -.3, -.12)
    # parking-lot wing: five shop fronts under black awnings, stepping down with the lot
    q = Wall(RJ[8], RJ[9]); n = 5; W_ = (q.L - .5) / n; lo = 35.9; bays = [(.5 + W_ * i, W_ * (i + 1)) for i in range(n)]; fl = [36.45, 36.60, 36.78, 36.90, 37.02]; H = 39.75; q.skin("STUCCO", 0, q.L, lo, W_TOP, [(a, b, lo, H) for a, b in bays], 0, SAGE); coping(q, W_TOP, .3, INK_, 0, 0, W_ROOF, G); solid(q, 0, q.L, YS["jam"], W_TOP, -1.1, .02)
    for i, (a, b) in enumerate(bays):
        f = fl[i]; q.reveal("STUCCO", (a, b, lo, H), .14, SAGE, sill=False); d = b - 1.35; window_wall(q, a, d, f, H, 3, lo, -.14); q.q("STUCCO", d, b, lo, f, -.14, GREYST); frame(q, (d, b, f, H), -.14, (b - .2,), (f + 2.3,), INK_, .08); S("SHOPW" if i % 2 else "HIDEBAR", q.r(a - .2, b + .2, f, H, -1.0), sub=(0, 0, .5 if not i % 2 else 1, 1)); awn(q, a - .15, b + .15, 40.15, 39.50, 1.05, arms=i == 4)
    niche(q, .3, q.L - .1, 36.4, H + .01, -.1, -1.0)
    # roofs and plant, off the ortho
    zn, x0, x1 = RJ[14][1] + .3, RJ[9][0] + .3, XE - .3; flat("MEMB", x0, x1, zn, ZS - .33, J_ROOF, srgb(226, 228, 230)); floor_mark(x0, x1, zn, ZS - .3, J_ROOF); flat("MEMB", RJ[1][0] + .2, RJ[0][0] - .2, RJ[0][1] + .2, RJ[15][1], X_ROOF); floor_mark(RJ[1][0], RJ[0][0], RJ[0][1], RJ[15][1], X_ROOF)
    for a, b, c, d in ((RJ[5][0] + .3, RJ[2][0], RJ[3][1] + 1.6, RJ[6][1]), (RJ[7][0] + .3, RJ[9][0], RJ[6][1], RJ[8][1] - .3), (RJ[3][0] + .3, RJ[2][0], RJ[2][1] + .3, RJ[3][1] + 1.6)): flat("MEMB", a, b, c, d, W_ROOF, srgb(214, 216, 216)); floor_mark(a, b, c, d, W_ROOF)
    A = lambda px, py: (-1654.0 + .0475 * px, -194 + (py - 631.5) * .0677)
    for px, py, sx, sz, h in ((870, 465, 1.2, 1.1, .8), (1205, 460, 1.6, 1.1, .9), (1325, 470, 1.8, 1.1, .9), (975, 535, 1.3, 1.4, .9), (1310, 640, 1.5, 1.4, .9), (975, 660, 1.3, 1.1, .8), (1070, 880, 1.5, 1.5, 1.2), (850, 855, 1.3, .9, .7), (1300, 775, 1.3, .9, .8), (1145, 762, 3.6, 1.3, .7)): vent(*A(px, py), J_ROOF - .12, sx, sz, h, OFFWHITE, sx == 1.5)
    for px, py in ((845, 517), (1000, 493), (950, 750), (1345, 875), (880, 760), (1230, 770), (1340, 812), (1005, 798), (980, 775)): pipe(*A(px, py), J_ROOF - .02, .7, .14, CHROME)
    for px, py, sx, sz, h in ((270, 675, 1.2, .9, .7), (425, 675, 1.3, .9, .7), (620, 585, 1.7, 1.6, 1.0), (690, 435, 1.9, .8, .7)): vent(*A(px, py), W_ROOF - .12, sx, sz, h, OFFWHITE)
    for px, py in ((590, 515), (680, 625), (535, 440), (420, 400), (672, 652)): pipe(*A(px, py), W_ROOF - .02, .7, .14, CHROME)
    flat("PAINT", *(A(1200, 0)[0], A(1245, 0)[0]), *(A(0, 706)[1], A(0, 731)[1]), J_ROOF + .12, WHITE); skirt(RJ, J_LO + .01, YS["jam"])


def rooms_jam():
    """Hawthorne Hideaway, Jam's west room and Jam's corner room."""
    global OBJ
    OBJ = "HawJam_Interior"; w = JS; X = lambda u: w.xz(u)[0]; z = ZS - .24; c = J_HEAD - .02; y = JW; P0, P1, P2 = .35, 11.22, 25.45; GR = srgb(176, 192, 132)
    r = room(X(P0), X(P1), DEPTH_Z, z, y, c, "FLOORW", srgb(120, 92, 70), srgb(150, 116, 90), srgb(96, 84, 76)); S("HIDEBAR", r.r(1.0, 10.0, y + .2, y + 3.0, .03)); counter(X(1.8), X(9.0), DEPTH_Z + 1.5, DEPTH_Z + 2.1, y, 1.08, col=WAL, top=WAL)
    for i in range(6): stool(X(2.4 + 1.15 * i), DEPTH_Z + 2.6, y, RED if i % 2 else BLACK)
    for i in range(4): pendant(X(2.6 + 1.9 * i), y + 2.15, DEPTH_Z + 1.8, c, srgb(150, 40, 34), .20)
    for u in (1.9, 7.9, 10.0): table(X(u), -173.4, y, .36, WAL); chair(X(u) - .64, -173.4, y, math.pi / 2, BLACK); chair(X(u) + .64, -173.4, y, -math.pi / 2, BLACK)
    y = JM; r = room(X(P1), X(P2), DEPTH_Z, z, y, c, "FLOORW", GR, srgb(190, 150, 116)); S("JAMBAR", r.r(.3, 7.1, y + .1, y + 2.95, .03)); S("JAMDINE", r.r(7.4, 14.1, y + .1, y + 2.95, .03)); k = counter(X(P1 + 1.2), X(P1 + 6.2), DEPTH_Z + 1.4, DEPTH_Z + 2.0, y, 1.05, col=WAL); S("PASTRY", k.r(.3, 2.3, y + 1.08, y + 1.62, -.12))
    for i in range(3): stool(X(P1 + 3.7 + .9 * i), DEPTH_Z + 2.5, y, TEAL)
    for u, zz in ((16.9, -173.0), (18.9, -173.0), (20.9, -173.0), (19.3, -175.6), (21.9, -175.6), (14.4, -173.0)): dine(X(u), zz, y)
    for i in range(7): pendant(X(P1 + 1.3 + 1.95 * i), y + 2.2, -174.4 - 1.7 * (i % 2), c, srgb(238, 170, 70), .15)
    y = JC; x0, x1 = X(P2), XE - .30; zb = DEPTH_Z; flat("FLOORW", x0, x1, zb, z, y, srgb(190, 150, 116)); poly("FLAG", [w.xz(J_S[1], .03), (XE + .02, ZS + .02), JE.xz(J_E[0], .03), JE.xz(J_E[0], -1.3), w.xz(J_S[1], -1.3)], y + .006, mul(WHITE, .85)); floor_mark(x0, XE, zb, ZS, y); flat("PLASTER", x0, x1, zb, z, c, OFFWHITE, False)
    q = Wall((x0, z), (x0, zb)); q.q("PLASTER", 0, q.L, y, c, 0, GR); S("JAMDINE", q.r(.3, q.L - .1, y + .1, y + 2.6, .03)); r = Wall((x0, zb), (x1, zb)); r.q("PLASTER", 0, r.L, y, c, 0, GR); solid(r, 0, r.L, y - .2, c, -.25, .02); S("JAMDINE", r.r(.2, r.L - .2, y + .1, y + 2.6, .03)); JE.skin("PLASTER", .3, ZS - zb, y, c, [(J_E[0] - .1, J_E[1], y, c)], -.30, GR, True)
    for px, zz in ((X(26.6), -173.0), (X(28.5), -176.0), (X(26.6), -176.2), (XE - 1.5, -175.3), (XE - 1.6, -177.6)): dine(px, zz, y)
    for px, zz in ((X(27.4), -173.6), (X(29.4), -176.0), (XE - 2.2, -176.8)): pendant(px, y + 2.15, zz, c, srgb(238, 170, 70), .17)


def stool(x, z, y, col):
    tube("METAL", (x, y, z), (x, y + .72, z), .03, .03, 4, CHROME); tube("PAINT", (x, y + .72, z), (x, y + .78, z), .17, .17, 7, col, True); tube("PAINT", (x, y, z), (x, y + .03, z), .19, .16, 6, BLACK)


def dine(x, z, y):
    table(x, z, y, .37, srgb(46, 42, 42)); chair(x - .66, z, y, math.pi / 2, WAL); chair(x + .66, z, y, -math.pi / 2, WAL)


def signs_jam():
    w, e = JS, JE; v = 40.98
    w.b("METAL", 14.16, 17.84, v - .04, v + 1.28, .04, .32, srgb(170, 172, 168), bottom=True); S("JAMBIG", w.r(14.22, 17.78, v + .02, v + 1.22, .326))
    for q, u, reg, hi in ((w, 20.80, "JAMBL", 42.25), (w, 11.25, "JAMFK", 42.25)):
        blade(q, u, hi - 1.34, hi, .38, 1.40, reg, arm=False, col=OFFWHITE); tube("STEEL", q.p(u, hi - 1.3, .03), q.p(u, hi + .42, .03), .025, .025, 4, BLACK); tube("STEEL", q.p(u, hi + .08, .03), q.p(u, hi + .08, 1.46), .02, .02, 4, BLACK); S("SCROLL", [q.p(u, hi + .08, .04), q.p(u, hi + .08, .74), q.p(u, hi + .43, .74), q.p(u, hi + .43, .04)])
    blade(w, 6.47, 41.05, 41.85, .30, 1.66, "HIDE", col=BLACK); blade(e, 20.25, 41.10, 42.0, .25, 1.30, "VETB", col=srgb(84, 62, 48)); blade(e, 27.95, 41.25, 41.85, .25, 1.25, "POST3", col=OFFWHITE); tube("STEEL", w.p(25.45, 41.2, .03), w.p(25.45, 42.35, .03), .025, .025, 4, BLACK); S("SCROLL", [w.p(25.45, 41.95, .04), w.p(25.45, 41.95, .74), w.p(25.45, 42.3, .74), w.p(25.45, 42.3, .04)])
    e.b("PAINT", .05, .50, JC + 1.30, JC + 2.30, 0, .05, BLACK, bottom=True); S("JAMCOL", e.r(.06, .49, JC + 1.31, JC + 2.29, .056)); S("ESPR", w.r(27.2, 28.1, JC + 1.95, JC + 2.40, -.25)); S("OPEN", w.r(21.4, 22.2, JM + 1.95, JM + 2.35, -.25)); S("OPEN", w.r(3.0, 3.8, JW + 1.95, JW + 2.35, -.25)); q = Wall(JE.xz(J_E[0], -1.3), JE.xz(J_E[0], -.14)); S("BOARD", q.r(.42, 1.02, JC + .85, JC + 1.5, .012)); aframe(-1589.4, -168.74, "AFJAM", .1)


# ------------------------------------------------------------------------------------------------ 2052: Santa Barbara Apartments, 1928
BN, BY_, BX, BE, BS, BW = Wall(RB[4], RB[5]), Wall(RB[3], RB[4]), Wall(RB[2], RB[3]), Wall(RB[1], RB[2]), Wall(RB[0], RB[1]), Wall(RB[5], RB[0])
TW, TP_ = 2.75, .22                                     # tower width inside the wall line, and how far it stands proud
DG = 2.60                                               # the diagonal entrance wall cuts this far into both wings
BD = Wall(BX.xz(BX.L - DG), BY_.xz(DG))


def tower(cx, cz):
    """Corner tower on the north-east corner (cx, cz): quoined brick shaft, twin-arched belfry, corbelled eaves and a tile pyramid."""
    x0, x1, z0, z1 = cx - TW, cx + TP_, cz - TP_, cz + TW; s, e, n, v = box_ring(x0, x1, z0, z1); L = n.L; bv = (44.62, 45.25); r = .34; top = bv[1] + r + .04
    for w in (n, e):
        hs = [(L / 2 - .62, L / 2 + .62, f + .85, f + 2.3) for f in BF]; w.skin("BRICK", 0, L, B_LO, B_TOP, hs); [win(w, h, i * 2 + (w is e), "DH") for i, h in enumerate(hs)]; solid(w, 0, L, YS["sb"], B_EAVE, -.3, .02)
        for y0, y1 in zip((B_LO, 37.5, 41.0), (37.5, 41.0, B_EAVE - .45)): S("QUOIN", w.r(.0, .58, y0, y1, .03)); S("QUOIN", [w.p(L - .58, y0, .03), w.p(L, y0, .03), w.p(L, y1, .03), w.p(L - .58, y1, .03)], sub=(1, 0, 0, 1))
    for w, a, b in ((s, L - TP_, L), (v, 0, TP_)): w.q("BRICK", a, b, B_LO, B_TOP)                  # the narrow returns where the shaft stands proud
    for w in (s, e, n, v):
        hs = [(L / 2 + o - r, L / 2 + o + r, bv[0], top) for o in (-.45, .45)]; w.skin("BRICK", 0, L, B_TOP if w in (n, e) else B_ROOF, B_EAVE, hs)
        for a, b, _, t in hs: arch(w, "BRICK", a, b, bv[1], t, 0, srgb(255, 236, 226), .26); w.reveal("BRICK", (a, b, bv[0], bv[1]), .26, head=False)
        w.skin("BRICK", .26, L - .26, bv[0], B_EAVE, [(a, b, bv[0], top) for a, b, _, _ in hs], -.26, mul(WHITE, .7), True); [arch(w, "BRICK", a, b, bv[1], t, -.26, mul(WHITE, .7), 0, 6, True) for a, b, _, t in hs]
        for k in range(5): u = L * (k + .5) / 5; w.b("BRICK", u - .11, u + .11, B_EAVE - .34, B_EAVE, 0, .09, top=False)
        w.b("PAINT", -.12, L + .12, B_EAVE, B_EAVE + .12, 0, .24, BRONZE, ends=False, top=False, bottom=True)
    flat("MEMB", x0 + .26, x1 - .26, z0 + .26, z1 - .26, bv[0]); a, b, c, d = x0 - .26, x1 + .26, z0 - .26, z1 + .26; y = B_EAVE + .11; tip = V((x0 + x1) / 2, B_APEX, (z0 + z1) / 2)
    for p, q, ax in (((a, d), (b, d), (1, 0, 0)), ((b, d), (b, c), (0, 0, -1)), ((b, c), (a, c), (-1, 0, 0)), ((a, c), (a, d), (0, 0, 1))): T("CLAY", [(p[0], y, p[1]), (q[0], y, q[1]), tip], WHITE, UP, ax)
    flat("PAINT", a, b, c, d, B_EAVE + .10, BRONZE, False); mark("BOX", ((x0 + x1) / 2, (B_ROOF + B_EAVE) / 2, (z0 + z1) / 2), None, (x1 - x0, B_EAVE - B_ROOF, z1 - z0))


def hood(w, a, b, lo=.02, e=.34):
    """Sloping clay-tile hood between two parapet piers."""
    y0, y1 = B_TOP + lo, B_TOP + .72; T("CLAY", [w.p(a, y0, .20), w.p(b, y0, .20), w.p(b, y1, -.72), w.p(a, y1, -.72)], WHITE, UP, w.u); w.b("PAINT", a, b, y0 - .10, y0 + .01, 0, .22, BRONZE, bottom=True); T("BRICK", [w.p(a, B_ROOF, -.72), w.p(b, B_ROOF, -.72), w.p(b, y1, -.72), w.p(a, y1, -.72)], WHITE, -w.n)
    for u, o in ((a, -w.u), (b, w.u)): T("BRICK", [w.p(u, B_TOP, .0), w.p(u, B_TOP, -.72), w.p(u, y1, -.72), w.p(u, y0, .0)], WHITE, o)


def pier(w, u, h=.62):
    w.b("BRICK", u - .31, u + .31, B_TOP - .55, B_TOP + h, -.34, .06, bottom=True); w.b("PAINT", u - .36, u + .36, B_TOP + h, B_TOP + h + .11, -.38, .11, BRONZE, bottom=True); S("MEDAL", w.r(u - .2, u + .2, B_TOP - .05, B_TOP + .55, .075)); T("BRICK", w.r(u - .31, u + .31, B_ROOF, B_TOP + h, -.34), WHITE, -w.n)


def scroll(w, u0, u1):
    """Volute that carries the parapet up to the tower. u0 touches the tower."""
    P = [(u0 + (u1 - u0) * k / 6, B_TOP + 1.05 * (1 - math.sin(math.pi / 2 * k / 6)) + (.12 if k == 6 else 0)) for k in range(7)]
    for (a, va), (b, vb) in zip(P, P[1:]):
        for d, o in ((0, 1), (-.34, -1)): T("BRICK", [w.p(a, B_TOP - .02, d), w.p(b, B_TOP - .02, d), w.p(b, vb, d), w.p(a, va, d)], WHITE, w.n * o)
        T("PAINT", [w.p(a, va, .05), w.p(b, vb, .05), w.p(b, vb, -.38), w.p(a, va, -.38)], BRONZE, UP, w.u); T("PAINT", [w.p(a, va - .11, .05), w.p(b, vb - .11, .05), w.p(b, vb, .05), w.p(a, va, .05)], BRONZE, w.n)


def front_wall(w, a, b, cols, ground, k0, doors=()):
    """One brick elevation: (u0, u1, kind) columns on the upper floors, ground-floor windows, and round-arched doors."""
    K = {"DH": (.95, 2.25), "BIG": (.80, 2.35), "SM": (.95, 2.20)}; hs = [((u0, u1, f + K[k][0], f + K[k][1]), k) for f in BF[1:] for u0, u1, k in cols] + [((u0, u1, BF[0] + K[k][0], BF[0] + K[k][1]), k) for u0, u1, k in ground]; ar = [(u0, u1, y, vs + (u1 - u0) / 2 + .04) for u0, u1, y, vs in doors]; w.skin("BRICK", a, b, B_LO, B_TOP, [h for h, _ in hs] + ar)
    for i, (h, k) in enumerate(hs): win(w, h, k0 + i * 5 + i // 3, "DH" if k != "BIG" else "BIG")
    for (u0, u1, y, vs), h in zip(doors, ar):
        arch(w, "BRICK", u0, u1, vs, h[3], 0, srgb(255, 236, 226), .24); w.reveal("BRICK", (u0, u1, y, vs), .24, head=False, sill=True); w.q("WOOD", u0, u1, y, h[3], -.24, srgb(232, 232, 228)); w.q("PAINT", u0 + .17, u1 - .17, y + 1.0, vs + .12, -.232, srgb(60, 74, 84)); E("warm", w.r(u1 + .12, u1 + .24, vs - .05, vs + .15, .08), w.n); w.b("PAINT", u1 + .10, u1 + .26, vs - .09, vs - .05, 0, .12, BLACK)


def build_santa_barbara():
    global OBJ
    OBJ = "HawJam_SantaBarbara"; w = BN; c = B_ROOF
    tower(*RB[4]); tower(*RB[2])
    front_wall(BN, TW, BN.L, [(3.45, 5.05, "BIG"), (6.20, 7.80, "BIG"), (8.95, 10.35, "BIG"), (10.85, 11.75, "DH")], [(3.45, 5.05, "BIG"), (8.95, 10.35, "BIG"), (10.85, 11.75, "DH")], 1, [(5.95, 7.25, 33.96, 35.75)])
    front_wall(BY_, DG, BY_.L - TW, [(3.15, 4.25, "DH"), (5.15, 6.75, "BIG"), (7.65, 8.20, "SM"), (9.35, 10.85, "BIG")], [(3.15, 4.25, "DH"), (5.15, 6.75, "BIG")], 3, [(7.95, 8.80, YARD + .10, 36.35), (9.65, 10.50, YARD + .10, 36.35)])
    front_wall(BX, TW, BX.L - DG, [(4.13, 5.75, "BIG"), (7.15, 8.66, "BIG"), (9.45, 10.0, "SM"), (10.7, 12.0, "BIG")], [(7.15, 8.66, "BIG"), (9.45, 10.0, "SM"), (10.7, 12.0, "BIG")], 2, [(3.25, 4.05, YARD + .10, 36.35), (4.60, 5.40, YARD + .10, 36.35), (5.85, 6.65, YARD + .10, 36.35)])
    front_wall(BE, 0, BE.L - TW, [(.9, 2.1, "DH"), (4.2, 5.1, "DH"), (6.8, 8.0, "DH")], [(.9, 2.1, "DH"), (6.8, 8.0, "DH")], 4)
    for q, n in ((BS, 7), (BW, 7)):
        q.q("BRICK", 0, q.L, B_LO, B_TOP); [flatwin(q, (q.L * (i + .5) / n - .6, q.L * (i + .5) / n + .6, f + .9, f + 2.3), i * 3 + j) for i in range(n) for j, f in enumerate(BF)]
    for q, a, b in ((BN, TW, BN.L), (BY_, DG, BY_.L - TW), (BX, TW, BX.L - DG), (BE, 0, BE.L - TW), (BS, 0, BS.L), (BW, 0, BW.L), (BD, 0, BD.L)): p = Wall(q.xz(a), q.xz(b)); coping(p, B_TOP, .34, BRONZE, 0, 0, c, srgb(206, 130, 100), .12); solid(p, 0, p.L, YS["sb"], B_TOP, -.3, .02) if q is not BD else None
    for q, us, hs, sc in ((BY_, (DG + .35, 5.75, 8.55), (6.06, 8.24), (BY_.L - TW, BY_.L - TW - 1.1)), (BX, (BX.L - DG - .35, 9.55, 6.75), (7.06, 9.24), (TW, TW + 1.1)), (BN, (BN.L - .35,), None, (TW, TW + 1.1)), (BE, (.35,), None, (BE.L - TW, BE.L - TW - 1.1))):
        for u in us: pier(q, u)
        if hs: hood(q, *hs)
        scroll(q, *sc)
    hood(BD, .12, BD.L - .12); entrance()
    # roof: two wings and the diagonal corner; stair head and vents off the ortho
    R = [RB[0], RB[1], RB[2], BX.xz(BX.L - DG), BY_.xz(DG), RB[4], RB[5]]; i = .32
    for x0, x1, z0, z1 in ((RB[5][0] + i, RB[4][0] - i, RB[4][1] + i, RB[3][1]), (RB[0][0] + i, RB[1][0] - i, RB[3][1] + i, RB[0][1] - i)): flat("MEMB", x0, x1, z0, z1, c, srgb(226, 228, 230)); floor_mark(x0, x1, z0, z1, c)
    flat("MEMB", RB[5][0] + i, RB[4][0], RB[3][1], RB[3][1] + i, c, srgb(226, 228, 230)); poly("MEMB", [BX.xz(BX.L - DG), BY_.xz(DG), (RB[3][0] - .4, RB[3][1] + .35)], c, srgb(226, 228, 230)); vent(-1733.0, -126.9, c - .12, 3.4, 4.0, 1.7, OFFWHITE)
    for x, z in ((-1739.4, -149.0), (-1737.4, -149.1), (-1731.3, -147.4), (-1737.9, -142.0), (-1733.6, -140.2), (-1730.7, -139.6), (-1734.4, -136.9), (-1727.9, -132.3), (-1738.3, -127.2), (-1727.0, -129.0), (-1724.6, -127.4), (-1720.2, -127.5), (-1714.9, -131.6), (-1716.2, -133.4)): pipe(x, z, c - .02, .55, .09)
    skirt([RB[0], RB[1], RB[2], BX.xz(BX.L - DG), BY_.xz(DG), RB[4], RB[5]], B_LO + .01, YS["sb"]); x, z = RB[4]; [skirt(box4(a - TW, a + TP_, b - TP_, b + TW), B_LO + .01, YS["sb"]) for a, b in (RB[4], RB[2])]; fire_escape(); yard()


def box4(x0, x1, z0, z1): return [(x0, z1), (x1, z1), (x1, z0), (x0, z0)]


def entrance():
    """Cast-stone frontispiece on the diagonal wall, tiled porch and leaded door; the window above it stands in the same surround."""
    w = BD; L = w.L; m = L / 2; y = BF[0]; a, b, vs = m - .64, m + .64, 36.05; top = vs + .68; h2 = (m - .62, m + .62, 38.15, 39.85); C = srgb(246, 243, 235)
    w.skin("BRICK", 0, L, B_LO, B_TOP, [(a, b, B_LO, top), h2]); o = Wall(w.xz(0, .20), w.xz(L, .20)); o.skin("CAST", m - 1.45, m + 1.45, B_LO, 37.35, [(a, b, B_LO, top)], 0, C); arch(o, "CAST", a, b, vs, top, 0, C, .2, 8)
    for u, n in ((m - 1.45, -w.u), (m + 1.45, w.u)): T("CAST", [w.p(u, B_LO, 0), w.p(u, B_LO, .2), w.p(u, 37.35, .2), w.p(u, 37.35, 0)], mul(C, .94), n)
    for s in (-1, 1):
        u = m + s * 1.24; w.b("CAST", u - .25, u + .25, B_LO, 37.15, .2, .36, C); w.b("CAST", u - .29, u + .29, 36.55, 36.67, .2, .42, C, bottom=True); w.b("CAST", u - .31, u + .31, 37.15, 37.30, .0, .44, C, bottom=True); w.b("CAST", u - .22, u + .22, 37.30, 38.02, .0, .30, C); w.b("CAST", u - .28, u + .28, 38.02, 38.10, .0, .36, C, bottom=True); S("MEDAL", w.r(u - .13, u + .13, 37.40, 37.95, .31)); tube("CAST", w.p(u, 38.10, .15), w.p(u, 38.22, .15), .07, .13, 7, C); tube("CAST", w.p(u, 38.22, .15), w.p(u, 38.62, .15), .13, .0, 7, C)
        for q in (.80, .99)[:1] + (.97,): tube("CAST", w.p(m + s * q, y, .34), w.p(m + s * q, vs, .34), .075, .065, 7, C); w.b("CAST", m + s * q - .09, m + s * q + .09, vs, vs + .11, .2, .44, C, bottom=True)
        tube("PAINT", w.p(u, 35.98, .38), w.p(u, 36.10, .50), .03, .03, 4, BLACK); tube("PAINT", w.p(u, 36.10, .50), w.p(u, 36.22, .50), .05, .10, 7, sw="warm"); tube("PAINT", w.p(u, 36.22, .50), w.p(u, 36.36, .50), .10, .03, 7, sw="warm", cap=True)
    w.b("CAST", m - 1.0, m + 1.0, 36.95, 37.12, .2, .40, C, bottom=True); w.b("CAST", m - 1.45, m + 1.45, 37.35, 37.50, .0, .34, C, bottom=True)
    for v, hw, ht, d in ((37.12, 1.0, .42, .30), (40.10, 1.02, .46, .24)):                            # two pediments: over the arch, and over the window
        T("CAST", [w.p(m - hw, v, d - .06), w.p(m + hw, v, d - .06), w.p(m, v + ht, d - .06)], mul(C, .92), w.n)
        for s in (-1, 1): p, q = (m + s * hw, v), (m, v + ht); n = unit(UP * hw + w.u * s * ht); g = lambda t, e, d_: w.p(*t, d_) + n * e; T("CAST", [g(p, 0, d), g(q, 0, d), g(q, .09, d), g(p, .09, d)], C, w.n); T("CAST", [g(p, .09, d), g(q, .09, d), g(q, .09, 0), g(p, .09, 0)], C, UP)
    w.b("CAST", m - .95, m + .95, 37.50, 38.10, .0, .12, C); w.b("CAST", m - .88, m - .62, 38.10, 39.95, .0, .12, C); w.b("CAST", m + .62, m + .88, 38.10, 39.95, .0, .12, C); w.b("CAST", m - 1.0, m + 1.0, 39.95, 40.11, .0, .26, C, bottom=True); w.reveal("CAST", h2, .14, C); frame(w, h2, -.12, (m,), (), WINW, .07, "HJ_GlassTint"); S("LEAD", w.r(m - .55, m, h2[2] + .07, h2[3] - .07, -.118)); S("LEAD", w.r(m, m + .55, h2[2] + .07, h2[3] - .07, -.118)); S("APT0", w.r(m - .9, m + .9, h2[2], h2[3] + .2, -.5))
    D = 1.15                                            # the porch
    for u, n in ((a, w.u), (b, -w.u)): T("CAST", [w.p(u, B_LO, 0), w.p(u, B_LO, -D), w.p(u, 36.9, -D), w.p(u, 36.9, 0)], mul(C, .9), n)
    T("CAST", [w.p(a, 36.75, 0), w.p(b, 36.75, 0), w.p(b, 36.75, -D), w.p(a, 36.75, -D)], mul(C, .8), -UP, w.u); T("HEXT", [w.p(a, y, .2), w.p(b, y, .2), w.p(b, y, -D), w.p(a, y, -D)], WHITE, UP, w.u); w.q("CAST", a, b, B_LO, y, .2, C); frame(w, (a, b, y, 36.75), -D, (m - .42, m + .42), (y + 2.05,), srgb(96, 62, 42), .07, mat="WOOD"); S("FOYER", w.r(a - .2, b + .2, y, 36.9, -D - .6)); niche(w, a - .05, b + .05, y, 36.8, -D, -D - .6); E("warm", [w.p(m + .11 * math.cos(t), 36.74, -.5 + .11 * math.sin(t)) for t in np.arange(8) * math.pi / 4], -UP); S("N2052", w.r(m - 1.42, m - 1.06, 35.45, 35.63, .372))
    for p, q in ((0, a), (b, L)): solid(w, p, q, YS["sb"], B_TOP, -.3, .2)
    solid(w, a, b, top, B_TOP, -.3, .2); solid(w, a, b, YS["sb"], 36.8, -D - .2, -D)
    for u in (a, b): solid(w, u - .06, u + .06, B_LO, 36.8, -D, 0)
    mark("FLOOR", w.p(m, y - .15, (.2 - D) / 2), np.c_[w.u, UP, w.n], (b - a, .3, D + .2))


def fire_escape():
    """Black iron balconies, stairs and the counterweighted ladder over the SE 21st sidewalk."""
    w = BE; a, b = 3.1, 6.3; g = .95
    for i, y in enumerate((BF[1] + .12, BF[2] + .12)):
        w.b("STEEL", a, b, y - .07, y, .05, g, BLACK, bottom=True); S("RAIL", w.r(a, b, y, y + 1.0, g)); [S("RAIL", [w.p(u, y, .05), w.p(u, y, g), w.p(u, y + 1.0, g), w.p(u, y + 1.0, .05)], sub=(0, 0, .3, 1)) for u in (a, b)]; mark("FLOOR", w.p((a + b) / 2, y - .05, g / 2), np.c_[w.u, UP, w.n], (b - a, .1, g))
        for u in (a + .1, b - .1): tube("STEEL", w.p(u, y - .8, .02), w.p(u, y - .05, g - .05), .025, .025, 4, BLACK)
    y0, y1 = BF[1] + .12, BF[2] + .12
    for d in (.16, .66): tube("STEEL", w.p(a + .4, y0, d), w.p(b - .4, y1, d), .05, .05, 4, BLACK)
    for k in range(1, 12): t = k / 12; w.b("STEEL", a + .4 + (b - a - .8) * t - .1, a + .4 + (b - a - .8) * t + .1, y0 + (y1 - y0) * t, y0 + (y1 - y0) * t + .03, .16, .66, BLACK, ends=False)
    for d in (.30, .72): tube("STEEL", w.p(a - 2.2, y0 - .95, d), w.p(a + .5, y0 - .1, d), .045, .045, 4, BLACK)
    for u in (a + .35, a + .75): tube("STEEL", w.p(u, y1, .12), w.p(u, B_TOP + .8, .12), .02, .02, 3, BLACK)
    for k in range(9): w.b("STEEL", a + .35, a + .75, y1 + .4 + .42 * k, y1 + .43 + .42 * k, .11, .13, BLACK, ends=False)


def yard():
    """Lawn on its low bank, the walk with four steps from Hawthorne, and the planting of the ortho and the Commons photograph."""
    global OBJ
    OBJ = "HawJam_Site"; x0, x1 = -1727.20, -1712.95; zn, zs = -150.10, RB[3][1]; gr = lambda x, z: YARD + .09 * (x - x0) / (x1 - x0); X = np.linspace(x0, x1, 6); zb = zn + 1.3
    for a, b in zip(X, X[1:]):
        T("LAWN", [(a, walk(a, zn) + .01, zn), (b, walk(b, zn) + .01, zn), (b, gr(b, 0), zb), (a, gr(a, 0), zb)], WHITE, UP); T("LAWN", [(a, gr(a, 0), zb), (b, gr(b, 0), zb), (b, gr(b, 0), zs), (a, gr(a, 0), zs)], WHITE, UP)
    slab4("FLOOR", (x0, walk(x0, zn), zn), (x1, walk(x1, zn), zn), (x1, gr(x1, 0), zb), (x0, gr(x0, 0), zb)); slab4("FLOOR", (x0, gr(x0, 0), zb), (x1, gr(x1, 0), zb), (x1, gr(x1, 0), zs), (x0, gr(x0, 0), zs)); q = Wall((x1, zs), (x1, zn)); q.q("CONCRETE", 0, q.L, 33.9, gr(x1, 0), 0)
    a, b = RB[4][0] + .24, x0; n = 4; z1 = zn + 1.4; y0 = walk(a, zn) + .01; x2 = BX.xz(BX.L - DG)[0]      # the walk
    for i in range(n):
        za, zb_, ya, yb = zn + 1.4 * i / n, zn + 1.4 * (i + 1) / n, y0 + (YARD - y0) * i / n, y0 + (YARD - y0) * (i + 1) / n; T("FLAG", [(b, ya, za), (a, ya, za), (a, yb, za), (b, yb, za)], mul(WHITE, .85), (0, 0, -1)); flat("FLAG", a, b, za, zb_, yb)
    slab4("FLOOR", (a, y0, zn), (b, y0, zn), (b, YARD, z1), (a, YARD, z1)); d = BD; p, q = d.p(0, 0, .2), d.p(d.L, 0, .2); zc = -139.9; flat("FLAG", a, b, z1, zc, YARD); floor_mark(a, b, z1, zc, YARD); floor_mark(a, b + 1.8, zc, zc + 2.1, YARD); y = BF[0]; poly("FLAG", [(a, zc), (b, zc), (b + .9, zc + 2.2), (p[0], p[2]), (q[0], q[2])], lambda x, z: YARD + (y - .03 - YARD) * min(1, max(0, (z - zc) / (-137.1 - zc))), mul(WHITE, .96))
    k = V(*(p + q) / 2); u_, n_ = d.u * 1.6, d.n; o = k + n_ * 2.6; slab4("FLOOR", o - u_ + UP * (YARD + .01), o + u_ + UP * (YARD + .01), k + u_ + UP * (y - .005), k - u_ + UP * (y - .005))
    for s in (a + .06, b - .06): tube("STEEL", (s, y0, zn + .1), (s, y0 + .9, zn + .1), .02, .02, 4, BLACK); tube("STEEL", (s, YARD, z1), (s, YARD + .9, z1), .02, .02, 4, BLACK); tube("STEEL", (s, y0 + .9, zn + .1), (s, YARD + .9, z1), .02, .02, 4, BLACK)
    G, DK, MP = srgb(196, 214, 130), srgb(128, 158, 92), srgb(176, 84, 84)
    bush(-1714.6, -144.6, 34.5, 1.15, 1.75, col=G); bush(-1715.3, -137.6, 34.5, 1.0, 2.1, .85, DK); bush(-1716.2, -148.0, 34.45, .9, 1.3, col=DK); bush(-1724.5, -137.3, YARD, .6, 1.5, col=DK); bush(-1725.6, -141.6, YARD, .9, 1.0, col=DK); bush(-1720.4, -137.0, 34.45, 1.1, 1.2, .8, DK); bush(-1727.3 + .6, -146.3, YARD, .5, .9, col=G)
    for x, z, r, h in ((-1724.0, -142.8, 1.8, 1.9), (-1719.7, -143.7, 1.6, 1.8)):
        for i in range(5): t = math.pi * i / 5 + x; u = V(math.cos(t), 0, math.sin(t)) * r; c = V(x, 34.42, z); S("MAPLE", [c - u, c + u, c + u + UP * h, c - u + UP * h], mul(WHITE, 1 - .07 * i))
        mark("PROP", (x, 34.42 + h / 2, z), None, (r * 1.2, h, r * 1.2))
    for x, z in ((-1721.9, -140.5), (-1723.6, -140.2), (-1720.4, -141.2), (-1717.8, -141.4), (-1722.6, -145.0)): [S("IRIS", [V(x, 34.42, z) + V(math.cos(t), 0, math.sin(t)) * s + UP * v for s, v in ((-.9, 0), (.9, 0), (.9, 1.15), (-.9, 1.15))]) for t in (x, x + 1.05, x + 2.1)]
    for x, z in ((-1725.0, -144.4), (-1718.4, -145.2), (-1722.0, -138.6)): leaves(x, 34.42, z, .9, .9, (0, 3), 3, x)
    for i in range(9): t = 2 * math.pi * i / 9; x, z = -1721.9 + 3.9 * math.cos(t), -142.3 + 2.5 * math.sin(t); box("CONCRETE", (x, 34.50, z), (.62, .34, .44), srgb(150, 140, 126), t, skip="b")


# ------------------------------------------------------------------------------------------------ 2128: Caldwell Apartments, 1928
CN, CE, CW = Wall(RC[6], RC[7]), Wall(RC[5], RC[6]), Wall(RC[7], RC[0])
NCH, NCD = (13.2, 15.7), 1.20                           # light well in the front, as cut into the roof edge on the ortho
C_STEP = (-1671.25, -142.45)                            # the south-east corner steps in above the base


def build_caldwell():
    global OBJ
    OBJ = "HawJam_Caldwell"; w = CN; lo = 34.6; P = [(1.15, 3.25), (5.2, 7.3), (9.6, 11.7), (17.1, 19.2), (21.5, 23.6), (25.55, 27.65)]; v0, v1 = .55, 2.05; u0, u1 = NCH; L = w.L; B2 = C_BAND + .40; PR = dict(sill=mul(TERRA, .86), mat="STUCCO", rc=mul(TERRA, .95), lintel=False, dep=.10)
    hs = [(a, b, f + v0, f + v1) for a, b in P for f in CF]; w.skin("STUCCO", 0, u0, B2, C_TOP, hs[:9], 0, TERRA); w.skin("STUCCO", u1, L, B2, C_TOP, hs[9:], 0, TERRA); [win(w, h, i * 7 + i // 4, "PAIR", **PR) for i, h in enumerate(hs)]
    for a, b in ((0, u0), (u1, L)): w.q("STUCCO", a, b, lo, C_BAND, 0, DARKB); w.b("PAINT", a, b, C_BAND, B2, 0, .05, MAROON, ends=False, bottom=True); solid(w, a, b, YS["cal"], C_TOP, -.3, .05)
    for u in (2.2, 6.3, 10.6, 18.1, 22.6, 26.6): w.b("PAINT", u - .2, u + .2, C_BAND - .5, C_BAND - .28, 0, .02, BLACK)
    n = Wall(w.xz(u0, -NCD), w.xz(u1, -NCD)); yd = 35.78; m = n.L / 2; nh = [(m - .55, m + .55, f + v0, f + v1) for f in CF]; n.skin("STUCCO", 0, n.L, C_BAND, C_TOP, [*nh, (m - .95, m + .95, C_BAND, 38.15)], 0, mul(TERRA, .95)); n.skin("STUCCO", 0, n.L, lo, C_BAND, [(m - .95, m + .95, lo, C_BAND)], 0, DARKB); [win(n, h, i * 3, "DH", **PR) for i, h in enumerate(nh)]                                    # recessed entrance
    for q in (Wall(w.xz(u0), w.xz(u0, -NCD)), Wall(w.xz(u1, -NCD), w.xz(u1))): q.q("STUCCO", 0, q.L, B2, C_TOP, 0, mul(TERRA, .92)); q.q("STUCCO", 0, q.L, lo, C_BAND, 0, DARKB); q.q("PAINT", 0, q.L, C_BAND, B2, 0, MAROON); solid(q, 0, q.L, YS["cal"], C_TOP, -.2, .02)
    n.reveal("STUCCO", (m - .95, m + .95, yd, 38.15), .18, DARKB, sill=False); frame(n, (m - .95, m + .95, yd, 38.15), -.18, (m - .48, m + .48), (yd + 2.05,), srgb(122, 34, 38), .08, mat="WOOD"); S("FOYER", n.r(m - 1.1, m + 1.1, yd, 38.2, -.8)); niche(n, m - 1.0, m + 1.0, yd, 38.16, -.18, -.8); solid(n, 0, n.L, YS["cal"], C_TOP, -.3, -.1); S("N2128", n.r(m - .3, m + .3, yd + 2.10, yd + 2.34, -.15)); E("warm", [n.p(m + .1 * math.cos(t), 38.14, -.08 + .07 * math.sin(t)) for t in np.arange(6) * math.pi / 3], -UP)
    p = [V(*w.p(u, walk(*w.xz(u, d)) + .012 if d > -1 else yd, d)) for u, d in ((u1, 0), (u0, 0), (u0, -NCD - .18), (u1, -NCD - .18))]; T("FLAG", p, mul(WHITE, .85), UP); slab4("FLOOR", *p)
    # SE 21st side: garage-height base with the red door of 1505, flats above, and the two-storey annex
    g = 34.98; q = CW; L = q.L; wh = [(a, a + 1.15, f + v0, f + v1) for a in (1.35, 5.4, 9.5, L - 2.35) for f in CF]; bh = [(1.5, 3.1, g + .95, g + 2.1), (L - 2.45, L - 1.25, lo, g + 2.25)]; q.skin("STUCCO", 0, L, B2, C_TOP, wh, 0, TERRA); q.skin("STUCCO", 0, L, lo, C_BAND, bh, 0, DARKB); q.b("PAINT", 0, L, C_BAND, B2, 0, .05, MAROON, ends=False, bottom=True); [win(q, h, i * 5 + 2, "DH", **PR) for i, h in enumerate(wh)]; win(q, bh[0], 1, "PAIR", **{**PR, "rc": DARKB, "sill": WINW})
    a, b, _, t = bh[1]; q.reveal("STUCCO", bh[1], .2, DARKB, sill=False); q.q("PAINT", a, b, lo, g + .75, -.2, MAROON); frame(q, (a, b, g + .75, t), -.2, (), (), BLACK, .08, "HJ_GlassTint"); q.q("PAINT", a, b, g + .75, t, -.5, BLACK); solid(q, 0, L, YS["cal"], C_TOP, -.3, .05)
    for u, d in ((4.9, 1.45), (L - .75, .5)): q.b("METAL", u - .17, u + .17, g + d, g + d + .55, 0, .03, BLACK)
    x = Wall(RC[0], RC[1]); xs, xe = Wall(RC[1], RC[2]), Wall(RC[2], RC[3]); xh = [(1.15, 2.35, CF[0] + .95, CF[0] + 2.35), (3.9, 5.1, CF[0] + .95, CF[0] + 2.35)]; dr = (.55, 1.50, lo, g + 2.12); bw = (2.75, 4.95, g + .95, g + 2.2); x.skin("STUCCO", 0, x.L, B2, C_ANX, xh, 0, TERRA); x.skin("STUCCO", 0, x.L, lo, C_BAND, [dr, bw], 0, DARKB); x.b("PAINT", 0, x.L, C_BAND, B2, 0, .05, MAROON, ends=False, bottom=True); x.b("STUCCO", 0, x.L, CF[0] + .52, CF[0] + .66, 0, .05, mul(TERRA, .9), ends=False, bottom=True)
    [win(x, h, i + 3, "DH", **PR) for i, h in enumerate(xh)]; win(x, bw, 0, "PAIR", **{**PR, "rc": DARKB, "sill": WINW}); x.reveal("STUCCO", dr, .1, WINW, sill=False); x.q("WOOD", dr[0], dr[1], lo, dr[3], -.1, srgb(132, 28, 34)); [x.b("PAINT", a, b, c, d, 0, .03, WINW) for a, b, c, d in ((.47, .55, g, g + 2.2), (1.5, 1.58, g, g + 2.2), (.47, 1.58, g + 2.12, g + 2.2))]; S("N1505", x.r(.86, 1.19, g + 1.72, g + 1.885, -.09)); x.q("METAL", .88, 1.17, g + .95, g + 1.02, -.09, BRASS); tube("METAL", x.p(1.38, g + 1.0, -.1), x.p(1.38, g + 1.0, -.03), .03, .03, 5, BRASS)
    tube("PAINT", x.p(.9, C_BAND + .62, .0), x.p(.9, C_BAND + .55, .2), .05, .08, 6, BLACK); E("warm", [x.p(.9 + .07 * math.cos(t), C_BAND + .54, .2 + .05 * math.sin(t)) for t in np.arange(6) * math.pi / 3], -UP)
    for s in (xs, xe): s.q("STUCCO", 0, s.L, B2, C_ANX, 0, TERRA); s.q("STUCCO", 0, s.L, lo, C_BAND, 0, DARKB); s.q("PAINT", 0, s.L, C_BAND, B2, .0, MAROON)
    [flatwin(xs, (a, a + 1.3, CF[0] + .9, CF[0] + 2.3), i, "") for i, a in enumerate((1.2, 5.4))]
    for s in (x, xs, xe): solid(s, 0, s.L, YS["cal"], C_ANX, -.3, .05); coping(s, C_ANX, .3, mul(TERRA, .8), 0, 0, C_ANX - .5, TERRA)
    flat("MEMB", RC[1][0] + .3, RC[2][0] - .3, RC[0][1], RC[1][1] - .3, C_ANX - .5); floor_mark(RC[1][0], RC[2][0], RC[0][1], RC[1][1], C_ANX - .5)
    # east and south walls; above the base the south-east corner stands back
    sx, sz = C_STEP; z1 = RC[5][1]; xe_ = RC[5][0]
    for s, n_ in ((Wall((xe_, sz), RC[6]), 2), (Wall((sx, z1), (sx, sz)), 2), (Wall((RC[3][0], z1 - .07), (sx, z1)), 4)): s.q("STUCCO", 0, s.L, B2, C_TOP, 0, TERRA); solid(s, 0, s.L, B2, C_TOP, -.3, .02); coping(s, C_TOP, .3, OFFWHITE, 0, 0, C_ROOF, TERRA); [flatwin(s, (s.L * (i + .5) / n_ - .6, s.L * (i + .5) / n_ + .6, f + v0, f + v1), i + j, "") for i in range(n_) for j, f in enumerate(CF)]
    s = Wall((sx, sz), (xe_, sz)); s.q("STUCCO", 0, s.L, B2, C_TOP, 0, TERRA); coping(s, C_TOP, .3, OFFWHITE, 0, 0, C_ROOF, TERRA); flat("MEMB", sx, xe_, sz, z1, B2); floor_mark(sx, xe_, sz, z1, B2)
    for s in (CE, Wall(RC[3], RC[5])): s.q("STUCCO", 0, s.L, lo, C_BAND, 0, DARKB); s.q("PAINT", 0, s.L, C_BAND, B2, 0, MAROON); solid(s, 0, s.L, YS["cal"], B2, -.3, .02)
    s = Wall(RC[0], RC[3]); s.q("STUCCO", 0, s.L, C_ANX - .5, C_TOP, 0, TERRA); coping(s, C_TOP, .3, OFFWHITE, 0, 0, C_ROOF, TERRA); solid(s, 0, s.L, C_ANX - .5, C_TOP, -.3, .02)
    for p in (Wall(w.xz(0), w.xz(u0)), n, Wall(w.xz(u1), w.xz(w.L)), CW): coping(p, C_TOP, .3, OFFWHITE, 0, 0, C_ROOF, TERRA)
    for p in (Wall(w.xz(u0), w.xz(u0, -NCD)), Wall(w.xz(u1, -NCD), w.xz(u1))): coping(p, C_TOP, .3, OFFWHITE, 0, 0, C_ROOF, TERRA)
    x0, x1 = RC[7][0] + .3, xe_ - .3; z0 = RC[7][1] + .3; xa, xb = w.xz(u1)[0] - .3, w.xz(u0)[0] + .3; gr = srgb(206, 208, 208)
    for a, b, c, d in ((x0, xa, z0, z1 - .3), (xa, xb, z0 + NCD, z1 - .3), (xb, sx - .3, z0, z1 - .3), (sx - .3, x1, z0, sz - .3)): flat("MEMB", a, b, c, d, C_ROOF, gr); floor_mark(a, b, c, d, C_ROOF)
    flat("MEMB", x0, sx - .3, z1 - .3, z1 - .29, C_ROOF, gr); vent(-1684.0, -144.9, C_ROOF - .12, 3.7, 3.4, 2.3, OFFWHITE); A = lambda px, py: (-1697.7 + .0282 * (px - 370), -139 + (py - 700) * .04274)
    for px, py, sx_, sz_, h, c in ((595, 530, 2.6, 1.2, .9, srgb(190, 190, 188)), (1150, 530, 3.1, 1.2, 1.0, OFFWHITE), (1085, 675, 2.7, 1.0, 1.0, CASTC), (660, 685, 2.0, 1.5, .8, srgb(150, 152, 156)), (520, 672, 2.0, .9, .9, srgb(180, 180, 178))): vent(*A(px, py), C_ROOF - .12, sx_, sz_, h, c)
    for px, py in ((488, 728), (1222, 720)): frame_tower(*A(px, py))
    skirt([RC[0], RC[1], RC[2], RC[3], RC[5], RC[6], RC[7]], lo + .01, YS["cal"]); skirt_notch(); apron21()


def skirt_notch():
    for a, b in (((NCH[0], 0), (NCH[0], -NCD)), ((NCH[0], -NCD), (NCH[1], -NCD)), ((NCH[1], -NCD), (NCH[1], 0))): q = Wall(CN.xz(*a), CN.xz(*b)); q.q("CONCRETE", 0, q.L, YS["cal"], 34.62, .012, mul(WHITE, .82))


def frame_tower(x, z, s=1.25, h=3.0):
    """Open steel frame on the roof, seen from above in the ortho."""
    y = C_ROOF; C = [(x - s, z - s), (x + s, z - s), (x + s, z + s), (x - s, z + s)]
    for (a, b), (c, d) in zip(C, C[1:] + C[:1]):
        tube("STEEL", (a, y, b), (a, y + h, b), .06, .06, 4, GALV); tube("STEEL", (a, y + .1, b), (c, y + h * .5, d), .035, .035, 3, GALV); tube("STEEL", (c, y + h * .5, d), (a, y + h, b), .035, .035, 3, GALV)
        for v in (.5, 1): tube("STEEL", (a, y + h * v, b), (c, y + h * v, d), .045, .045, 3, GALV)
    tube("STEEL", (*C[0][:1], y + h, C[0][1]), (C[2][0], y + h, C[2][1]), .035, .035, 3, GALV); tube("STEEL", (C[1][0], y + h, C[1][1]), (C[3][0], y + h, C[3][1]), .035, .035, 3, GALV); mark("BOX", (x, y + h / 2, z), None, (2 * s, h, 2 * s))


def apron21():
    """Paved strip between the SE 21st sidewalk and the building."""
    xo = -1700.3; Z = np.linspace(RC[7][1], RC[1][1], 5)
    for a, b in zip(Z, Z[1:]): x = RC[1][0] + .1; T("FLAG", [(xo, walk(xo, b) + .012, b), (x, 34.98, b), (x, 34.98, a), (xo, walk(xo, a) + .012, a)], WHITE, UP); slab4("FLOOR", (xo, walk(xo, b), b), (x, 34.98, b), (x, 34.98, a), (xo, walk(xo, a), a))


# ------------------------------------------------------------------------------------------------ 1930: 7-Eleven, 1985
S7 = [Wall(R7[i], R7[(i + 1) % 6]) for i in range(6)]   # south-east, gable, Hawthorne, west, north-west (entrance), rear
S_MG, S_MN, S_WIN = (.75, S7[1].L), (0, 5.90), (6.25, 9.15)
S_DOOR = (1.60, 3.60)
S_PLAT, S_RUN = 1.60, 5.0                               # depth of the entrance platform, and where its ramp meets the lot


def build_seven():
    global OBJ
    OBJ = "HawJam_SevenEleven"; se, g, n, v, nw, sw = S7; lo, T7, f, H = S_LO, S_TOP, F7, S_HEAD; wc = CREAM; cap = BRONZE
    gl = [(.35, v.L - .35, f + .05, H)]; nh = [(.25, S_DOOR[0] - .2, f + .05, H), (*S_DOOR, f - .4, H), (S_DOOR[1] + .2, 6.20, f + .05, H)]; sh = [(7.6, 10.2, f + .9, H), (13.4, 16.0, f + .9, H)]
    def wains(w, a, b, holes=()): w.skin("STUCCO", a, b, lo, f + .72, holes, 0, TAUPE7); w.skin("STUCCO", a, b, f + .72, T7, holes, 0, wc)
    wh = (*S_WIN, f + .62, f + 2.12); wains(se, 0, se.L, sh); wains(g, 0, g.L); wains(n, 0, n.L, [wh]); wains(v, 0, v.L, gl); wains(nw, 0, nw.L, nh); wains(sw, 0, sw.L)
    L = g.L; gp = [(0, S_SHO), (.95, S_SHO), (L / 2, S_PEAK), (L - .95, S_SHO), (L, S_SHO)]; T("STUCCO", [g.p(0, T7), g.p(L, T7), *(g.p(*q) for q in gp[::-1])], wc, g.n); T("STUCCO", [g.p(0, S_ROOF, -.3), g.p(L, S_ROOF, -.3), *(g.p(*q, -.3) for q in gp[::-1])], mul(wc, .9), -g.n)
    for (a, va), (b, vb) in zip(gp, gp[1:]): T("PAINT", [g.p(a, va - .13, .05), g.p(b, vb - .13, .05), g.p(b, vb + .03, .05), g.p(a, va + .03, .05)], cap, g.n); T("PAINT", [g.p(a, va + .03, .05), g.p(b, vb + .03, .05), g.p(b, vb + .03, -.34), g.p(a, va + .03, -.34)], cap, UP, g.u)
    for u, o in ((0, -g.u), (L, g.u)): T("STUCCO", [g.p(u, T7, 0), g.p(u, T7, -.3), g.p(u, S_SHO, -.3), g.p(u, S_SHO, 0)], wc, o)
    for w in (se, n, v, nw, sw): coping(w, T7, .32, cap, 0, 0, S_ROOF, wc, .13)
    n.reveal("STUCCO", wh, .16, wc); frame(n, wh, -.14, [S_WIN[0] + 2.9 * k / 4 for k in (1, 2, 3)], (), BRONZE, .07, both=True)
    for h, w, us in ((gl[0], v, (1.5, 2.95, 4.4)), (nh[0], nw, ()), (nh[2], nw, (4.6, 5.4))): w.reveal("STUCCO", h, .12, wc); frame(w, h, -.12, us, (H - .55,), GALV, .06, both=True, mat="METAL")
    for h in sh: se.reveal("STUCCO", h, .14, wc); frame(se, h, -.14, ((h[0] + h[1]) / 2,), (), BRONZE, .07, "HJ_GlassTint"); S("COOLER", se.r(h[0] - .2, h[1] + .2, h[2], h[3], -.20), sub=(.1, .2, .55, .9)); awn(se, h[0] - .3, h[1] + .3, H + .62, H - .02, .95, None, .18, GREEN7, mat="CORR")
    a, b = S_DOOR; m = (a + b) / 2; nw.reveal("STUCCO", nh[1], .12, wc, sill=False); frame(nw, (a, b, f, H), -.12, (m - .55, m + .55), (f + 2.25,), GALV, .06, door=(m - .55, m + .55, f + 2.25), both=True, mat="METAL"); leaf(nw, m - .53, -.12, 1.06, f, GALV); se.b("PAINT", 19.2, 20.2, f - .1, f + 2.1, 0, .05, srgb(150, 140, 128))
    # entrance platform along both glazed walls, with a ramp down to the parking lot
    d = S_PLAT; c4 = R7[4]; A = V(v.n[0], 0, v.n[2]); B = V(nw.n[0], 0, nw.n[2]); M = np.array([[A[0], A[2]], [B[0], B[2]]]); s = np.linalg.solve(M, [d, d]); I = (c4[0] + s[0], c4[1] + s[1]); E_ = 9.2
    poly("FLAG", [R7[3], v.xz(0, d), I, c4], f); poly("FLAG", [c4, I, nw.xz(E_, d), nw.xz(E_)], f); strips([R7[3], v.xz(0, d), I, c4], f, .8); ui = float((V(I[0], 0, I[1]) - nw.o) @ nw.u); mark("FLOOR", nw.p((ui + E_) / 2, f - .15, d / 2), np.c_[nw.u, UP, nw.n], (E_ - ui, .3, d)); yl = lambda u, d_: dem(*nw.xz(u, d_)) + .07; r0, r1 = ui + .15, ui + 3.4
    for q, a_, b_ in ((Wall(v.xz(0, d), I), 0, None), (nw, r1, E_), (Wall(nw.xz(E_, 0), nw.xz(E_, d)), 0, None), (Wall(R7[3], v.xz(0, d)), 0, None)): q.q("CONCRETE", a_, q.L if b_ is None else b_, 28.9, f, d if q is nw else 0)
    P = [nw.p(r0, yl(r0, S_RUN), S_RUN), nw.p(r1, yl(r1, S_RUN), S_RUN), nw.p(r1, f, d), nw.p(r0, f, d)]; T("FLAG", P, mul(WHITE, .92), UP); slab4("FLOOR", *P, lap=.05); T("CONCRETE", [nw.p(r1, 29.0, d), nw.p(r1, 29.0, S_RUN), P[1], P[2]], WHITE, nw.u); T("CONCRETE", [nw.p(r0, 29.0, d), nw.p(r0, 29.0, S_RUN), P[0], P[3]], WHITE, -nw.u)
    awn(v, .05, v.L - .6, H + .85, H + .12, 1.15, None, .22, GREEN7, mat="CORR"); awn(nw, .9, 6.9, H + .85, H + .12, 1.15, None, .22, GREEN7, mat="CORR")
    for q, u in ((v, 1.6), (v, 4.2), (nw, 1.9), (nw, 3.4), (nw, 5.6)): E("white", [q.p(u - .3, H + .10, .35), q.p(u + .3, H + .10, .35), q.p(u + .3, H + .10, .6), q.p(u - .3, H + .10, .6)], -UP)
    for q, x in ((nw.p(7.45, f + .9, .42), "ICE"), (nw.p(8.55, f + .8, .42), "PROPANE")): h = .9 if x == "ICE" else .8; Rm = np.c_[nw.u, UP, nw.n]; box("PAINT", q, (1.0, 2 * h, .72), OFFWHITE if x == "ICE" else RED, R=Rm); S(x, [q + nw.n * .366 + nw.u * a_ + UP * b_ for a_, b_ in ((-.48, -h + .04), (.48, -h + .04), (.48, h - .04), (-.48, h - .04))]); mark("PROP", q, Rm, (1.0, 2 * h, .72))
    for u in (4.9, 5.7): x, z = v.xz(u, .38); tube("PAINT", (x, f, z), (x, f + .95, z), .26, .28, 8, srgb(150, 120, 92)); tube("PAINT", (x, f + .95, z), (x, f + 1.05, z), .30, .2, 8, BLACK, True); mark("PROP", (x, f + .52, z), None, (.58, 1.05, .58))
    # roof and colliders
    i = .31; RR = [R7[0], R7[1], R7[2], R7[3], R7[4], R7[5]]; poly("MEMB", RR[:5], S_ROOF); poly("MEMB", [RR[0], RR[4], RR[5]], S_ROOF); strips(RR, S_ROOF, 1.5); A = lambda px, py: (-1850 + .03 * px - 1.6, -150 + (py - 666.5) * .04274)
    for px, py, sx, sz, h in ((718, 590, 1.9, 2.0, 1.0), (905, 660, 2.0, 2.2, 1.1), (1005, 500, 1.5, 1.4, .8), (555, 738, 1.3, 1.1, .35)): vent(*A(px, py), S_ROOF - .12, sx, sz, h, GALV, sx == 2.0)
    for px, py in ((845, 745), (912, 710), (808, 797), (748, 850), (693, 842), (693, 895), (925, 455), (865, 575), (890, 600)): pipe(*A(px, py), S_ROOF - .02, .5, .1)
    for w, hs in ((se, sh), (g, []), (n, [wh]), (sw, []), (v, gl), (nw, [(S_DOOR[0] - .01, S_DOOR[1] + .01, 0, 0)])):
        if w is nw: [solid(w, a_, b_, YS["sev"], T7, -.3, .02) for a_, b_ in ((0, a), (b, w.L))]; solid(w, a, b, f + 2.3, T7, -.3, .02); solid(w, a, m - .57, f, f + 2.3, -.2, -.05); solid(w, m + .57, b, f, f + 2.3, -.2, -.05)
        else: solid(w, 0, w.L, YS["sev"], T7, -.3, .02)
    for q in (se, g, nw, sw):                           # the strips above are square to the map: these close the wedges along the slanting walls
        for y, wd in ((f, .95), (S_ROOF, 1.7)): mark("FLOOR", q.p(q.L / 2, y - .15, -wd / 2), np.c_[q.u, UP, q.n], (q.L, .3, wd))
    skirt(R7, lo + .01, YS["sev"]); room_seven()
    OBJ = "HawJam_Signage"; MV = MUR; S("MURG", g.r(*S_MG, *MV, .012)); S("MURN", n.r(*S_MN, *MV, .012)); S("CROWNG", g.r(L - 3.6, L, MV[1], MV[1] + 1.0, .012)); S("CROWNN", n.r(0, 2.7, MV[1], MV[1] + 1.0, .012))
    c, vc, r, k = L / 2, 34.28, 1.02, 24; C = [(c + r * math.cos(2 * math.pi * j / k), vc + r * math.sin(2 * math.pi * j / k)) for j in range(k)]; mt, (x, y, wd, ht) = REGIONS["SEVEN"]                                   # the round gable sign: green drum, lit face
    emit(mt, [g.p(*q, .30) for q in C], [((x + wd / 2 + (wd / 2 - 3) * math.cos(2 * math.pi * j / k)) / N, 1 - (y + ht / 2 - (ht / 2 - 3) * math.sin(2 * math.pi * j / k)) / N) for j in range(k)], WHITE)
    for p, q in zip(C, C[1:] + C[:1]): T("PAINT", [g.p(*p, .0), g.p(*q, .0), g.p(*q, .30), g.p(*p, .30)], GREEN7, g.p(*p) + g.p(*q) - 2 * g.p(c, vc))
    for j, u in enumerate((6.42, 7.10)): S(f"POST{j}", n.r(u, u + .58, f + .95, f + 1.75, -.125))
    S("POST2", nw.r(4.0, 4.6, f + .9, f + 1.6, -.105)); S("POST1", nw.r(5.5, 6.1, f + .9, f + 1.6, -.105)); S("N1930", nw.r(m - .35, m + .35, H - .30, H - .05, -.105)); S("POST0", v.r(3.05, 3.65, f + .9, f + 1.6, -.105))


def room_seven():
    """Sales floor: lit ceiling, cooler wall on the south-east side, checkout by the door, two gondolas."""
    global OBJ
    OBJ = "HawJam_Interior"; f, c = F7, S_HEAD + .12; c5 = np.mean(R7, 0); se, g, n, v, nw, sw = S7
    for R in ([R7[0], R7[1], R7[2], R7[3], R7[4]], [R7[0], R7[4], R7[5]]): poly("FLOORC", R, f, srgb(244, 240, 232)); poly("PLASTER", R, c, WHITE, False)
    strips(R7, f, .75); back = lambda w, holes=(): w.skin("PLASTER", 0, w.L, f, c, holes, -.24, srgb(250, 248, 240), True); back(se); back(g); back(n, [(*S_WIN, f + .62, f + 2.12)]); back(v, [(.35, v.L - .35, f, S_HEAD)]); back(nw, [(.25, 6.2, f, S_HEAD)]); back(sw)
    i = Wall(se.xz(16.6, -.30), se.xz(3.6, -.30)); S("COOLER", i.r(0, i.L / 2, f, f + 2.3)); S("COOLER", i.r(i.L / 2, i.L, f, f + 2.3)); i.b("PAINT", 0, i.L, f + 2.3, c, -.02, .25, GREEN7, bottom=True); i = Wall(g.xz(8.6, -.32), g.xz(1.2, -.32)); S("SNACK", i.r(0, i.L, f, f + 2.1))
    i = Wall(sw.xz(sw.L - .6, -.3), sw.xz(5.0, -.3)); S("COFFEE", i.r(.3, 4.3, f, f + 2.3)); S("CHECK", i.r(4.6, i.L, f, f + 2.3)) if i.L > 6 else None
    for u in (5.2, 8.6):                                # gondolas stand square to the long walls
        M = np.c_[nw.u, UP, nw.n]; q = nw.p(u, f + .70, -6.3); box("PAINT", q, (.9, 1.4, 5.0), OFFWHITE, R=M)
        for s in (-1, 1): o = q + nw.u * s * .456; e_ = nw.n * s; S("SNACK", [o + e_ * 2.45 - UP * .66, o - e_ * 2.45 - UP * .66, o - e_ * 2.45 + UP * .66, o + e_ * 2.45 + UP * .66], sub=(0, 0, .8, 1))
        mark("PROP", q, M, (.9, 1.4, 5.0))
    M = np.c_[nw.u, UP, nw.n]; q = v.p(2.6, f + .52, -2.6); M = np.c_[v.u, UP, v.n]; box("WALNUT", q, (3.6, 1.04, .8), srgb(190, 150, 110), R=M); box("PAINT", q + UP * .54, (3.7, .05, .9), OFFWHITE, R=M); mark("PROP", q, M, (3.6, 1.04, .8)); S("CHECK", Wall(v.xz(4.6, -3.9), v.xz(.6, -3.9)).r(0, 4.0, f, f + 2.3), sub=(0, 0, 1, 1)); S("CHECK", Wall(v.xz(.6, -3.88), v.xz(4.6, -3.88)).r(0, 4.0, f, f + 2.3))
    for a in range(5):
        for b in range(2): p = nw.p(2.2 + 2.2 * a, c - .012, -2.6 - 3.6 * b); E("white", [p + nw.u * s + nw.n * t for s, t in ((-.18, -.7), (.18, -.7), (.18, .7), (-.18, .7))], -UP)


# ------------------------------------------------------------------------------------------------ Jam's sidewalk, parklet and the red umbrellas
KERB = -168.30                                          # north kerb of Hawthorne along the Jam block
road = lambda x, z: dem(x, z) + .055


def staple(x, z, yaw=0.0, col=STAPLE):
    """Blue inverted-U bike staple."""
    y = walk(x, z); u = rot_y(yaw) @ V(.38, 0, 0); c = V(x, y, z); a, b = c - u, c + u
    for p in (a, b): tube("METAL", p - UP * .05, p + UP * .74, .028, .028, 5, col)
    tube("METAL", a + UP * .74, a + u * .3 + UP * .87, .028, .028, 5, col); tube("METAL", a + u * .3 + UP * .87, b - u * .3 + UP * .87, .028, .028, 5, col); tube("METAL", b - u * .3 + UP * .87, b + UP * .74, .028, .028, 5, col); mark("PROP", c + UP * .44, rot_y(yaw), (.84, .88, .10))


def fence(a, b, kind="PICK", h=1.15):
    """Weathered picket fence between two points in the street, on concrete feet."""
    w = Wall(a, b); n = max(1, round(w.L / 2.7))
    for i in range(n):
        p, q = w.L * i / n, w.L * (i + 1) / n; ya, yb = road(*w.xz(p)), road(*w.xz(q)); k = min(1, (q - p) / 2.9); S(kind, [w.p(p, ya + .05), w.p(q, yb + .05), w.p(q, yb + .05 + h), w.p(p, ya + .05 + h)], sub=(0, 0, k, 1)); x, z = w.xz(p, -.06); box("WOOD", (x, ya + .6, z), (.09, 1.25, .09), srgb(170, 160, 146)); box("CONCRETE", (x, ya + .1, z), (.34, .2, .34), srgb(190, 188, 182))
    mark("BOX", w.p(w.L / 2, (road(*a) + road(*b)) / 2 + .55, 0), np.c_[w.u, UP, w.n], (w.L, 1.1, .14))


def build_site():
    global OBJ
    OBJ = "HawJam_Site"; w = JS; X = lambda u: w.xz(u)[0]; zf = -166.15; a, b = X(7.2), X(23.6)
    fence((a, zf), (b, zf)); fence((b, zf), (b, KERB + .1)); fence((a, KERB + .1), (a, zf))
    for i, (u, c) in enumerate(((9.0, NAVY), (11.9, NAVY), (14.8, srgb(112, 170, 176)), (17.8, NAVY), (21.2, NAVY))):                                                   # parklet: tables under the umbrellas of the ortho
        x = X(u); y = road(x, -167.25); picnic(x, -167.22, y, 0, REDW, 1.75); umbrella(x + 1.25, -167.25, y, c, 1.22)
    for u in (1.6, 4.3): x = X(u); picnic(x, -167.25, road(x, -167.25), 0, srgb(170, 92, 62), 1.9)
    fence((X(.2), zf), (X(6.4), zf), h=.95)
    for i, u in enumerate((8.0, 10.2, 14.0, 17.3, 19.8, 22.3)):                                        # turquoise barrels with bistro chairs against the front
        x = X(u); z = ZS + .42; y = walk(x, z); barrel(x, z, y, TEAL if i % 3 else OAK); c1, c2 = (srgb(190, 26, 40), TEAL) if i % 2 else (TEAL, srgb(190, 26, 40)); chair(x - .62, z, y, math.pi / 2, c1, c1); chair(x + .62, z, y, -math.pi / 2, c2, c2)
    pot(XE + .55, ZS - 1.15 - 4.6, walk(XE + .55, ZS - 5.7), .27, .5, srgb(150, 196, 60), 1.0, (1, 2)); box("PAINT", (XE + .55, walk(XE + .55, -175.9) + .5, -175.4), (.55, 1.0, .55), srgb(44, 120, 62)); mark("PROP", (XE + .55, walk(XE + .55, -175.4) + .5, -175.4), None, (.55, 1.0, .55))
    box("PAINT", (X(24.6), walk(X(24.6), -168.75) + .55, -168.72), (.50, 1.1, .46), srgb(52, 92, 170)); mark("PROP", (X(24.6), walk(X(24.6), -168.7) + .55, -168.72), None, (.5, 1.1, .46))                                # paper box and its parking sign
    for i, (x, z) in enumerate(((-1625.0, -183.6), (-1622.2, -184.3), (-1619.8, -184.4), (-1624.6, -180.9), (-1621.9, -181.4))):                                        # Hideaway patio on the lot
        y = road(x, z); umbrella(x, z, y, (srgb(206, 40, 40), srgb(226, 84, 74), srgb(200, 34, 38), srgb(214, 52, 50), srgb(204, 38, 40))[i], 1.30); picnic(x + .1, z + .75 if z < -183 else z + .8, y, 0, OAK, 1.6)
    q = Wall((-1627.0, -179.0), (-1618.6, -179.0)); fence(q.xz(0), q.xz(q.L), h=.9); fence((-1627.0, -184.9), (-1627.0, -179.0), h=.9)
    for i in range(3): x, z = S7[1].xz(1.2, 4.2 + .9 * i); staple(x, z, .9)
    leaves(S7[1].xz(-.6, .4)[0], 30.35, S7[1].xz(-.6, .4)[1], 1.1, 1.3, (0, 1), 4, .3)


# name, floor, way in as (x, z) corners: the last leg ends inside
DOORS = [("Hawthorne Hideaway", JW, [JS.xz(5.35, 1.35), JS.xz(5.35, -3.6)]), ("Jam, 2229 door", JM, [JS.xz(24.35, 1.0), JS.xz(24.35, -3.2)]), ("Jam, west door", JM, [JS.xz(12.25, 1.35), JS.xz(12.25, -4.6)]), ("Jam corner door, 2239", JC, [(XE - 1.35, ZS + 1.3), (XE - 1.35, ZS - .9), (XE - 1.8, ZS - 1.8), (XE - 2.8, ZS - 2.9)]),
         ("Santa Barbara porch", BF[0], [(RB[4][0] + 1.05, -151.6), (RB[4][0] + 1.05, -140.2), tuple(BD.xz(BD.L / 2, 1.9)), tuple(BD.xz(BD.L / 2, -.75))]), ("7-Eleven", F7, [S7[4].xz(2.6, 6.2), S7[4].xz(2.6, -2.6)]), ("Caldwell entrance", 35.78, [CN.xz(14.45, 1.2), CN.xz(14.45, -.95)])]


def build():
    build_jam(); build_santa_barbara(); build_caldwell(); build_seven(); build_site()
    global OBJ
    OBJ = "HawJam_Signage"; signs_jam(); clean(); return check_geometry()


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


FONTS = {"hum": ["Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"], "book": ["Georgia.ttf", "Times New Roman.ttf", "DejaVuSerif.ttf", "times.ttf"], "geo": ["Futura.ttc", "Century Gothic.ttf", "Arial.ttf", "DejaVuSans.ttf", "arial.ttf"], "serif": ["Georgia Bold.ttf", "Times New Roman Bold.ttf", "DejaVuSerif-Bold.ttf", "timesbd.ttf"],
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


def ring_line(s, x, y, rx, ry, w, col, em=0.0, h=None):
    yy, xx = np.mgrid[0:s.ht, 0:s.w] + .5; d = np.abs(np.hypot((xx - x) / rx, (yy - y) / ry) - 1) * min(rx, ry); s.paint(np.clip(w / 2 + .5 - d, 0, 1), col, em, h)


def leaf_shape(s, x, y, L, wd, a, col):
    """One pointed leaf with a pale midrib, painted opaque into the cutout (height doubles as alpha)."""
    R = int(L) + 2; x0, y0 = int(x) - R, int(y) - R; k = (slice(max(0, y0), max(0, min(s.ht, y0 + 2 * R))), slice(max(0, x0), max(0, min(s.w, x0 + 2 * R))))
    if s.A[k].size == 0: return
    yy, xx = np.mgrid[k[0].start:k[0].stop, k[1].start:k[1].stop] + .5; c, n = math.cos(a), math.sin(a); u, v = ((xx - x) * c + (yy - y) * n) / L, (-(xx - x) * n + (yy - y) * c) / wd; lim = np.sqrt(np.clip(1 - u * u, 0, 1)) * (1 - .35 * u); m = np.clip((lim - np.abs(v)) * wd + .5, 0, 1) * (np.abs(u) < 1)
    shade = (.82 + .22 * (v > 0) + .25 * np.clip(1 - np.abs(v) * 5, 0, 1))[..., None]; s.A[k] = s.A[k] * (1 - m[..., None]) + np.clip(np.array(col) / 255 * shade, 0, 1) * m[..., None]; s.H[k] = np.maximum(s.H[k], m)


def frame_rect(s, x, y, w, h, t, col, em=0.0):
    for q in ((x, y, w, t), (x, y + h - t, w, t), (x, y, t, h), (x + w - t, y, t, h)): s.rect(*q, col, em)

# ------------------------------------------------------------------------------------------------ signage sheet
VIO, SUNY, AUTUMN = (146, 110, 196), (252, 212, 40), ((246, 156, 40), (238, 116, 38), (250, 190, 64), (222, 96, 46))


def tree(s, x, y, r, tone, g, n=420, trunk=(104, 58, 44), base=None):
    """Autumn crown of dabs over a forked trunk."""
    base = base or y + r * 1.9
    for a in (-.75, -.35, .1, .5, .9): s.line(x, y + r * .9, x + r * .8 * math.sin(a), y + r * .2 - r * .5 * math.cos(a), max(2, r * .07), trunk, .22)
    s.line(x, base, x + r * .03, y + r * .7, max(4, r * .2), trunk, .22)
    for _ in range(n): q, a = math.sqrt(g.random()), g.uniform(0, 2 * math.pi); c = np.array(tone[int(g.integers(len(tone)))]) * g.uniform(.82, 1.12); s.ball(x + r * 1.25 * q * math.cos(a), y + r * .85 * q * math.sin(a), r * .085, r * .062, np.clip(c, 0, 255), .42, 0, .8)


def autumn(s, cx, cy, rx, ry, n, g, em=.42, h=None):
    """Leafy crown of the big street tree: the same leaves on the wall and in the cut-out above it. h: height to put back where it is painted on the wall."""
    for _ in range(n):
        a, q = g.uniform(0, 2 * math.pi), g.random() ** .5; x, y = cx + rx * q * math.cos(a), cy + ry * q * math.sin(a)
        if -14 < x < s.w + 14 and -14 < y < s.ht + 14: leaf_shape(s, x, y, 15, 8, g.uniform(0, 6.3), np.clip(np.array(AUTUMN[int(g.integers(4))]) * g.uniform(.84, 1.1) * (.9 + .14 * (cx - x) / rx), 0, 255))
    k = (slice(0, int(max(0, cy + ry + 16))), slice(int(max(0, cx - rx - 16)), int(cx + rx + 16))); s.M[k] = s.A[k] * em
    if h is not None: s.H[k] = h


def roses(s, x0, x1, y0, y1, n, g):
    for _ in range(n * 7): x, y = g.uniform(x0, x1), g.uniform(y0, y1); s.ball(x, y, 13, 7, np.array((34, 96, 66)) * g.uniform(.6, 1.3), .3, 0, .7)
    for _ in range(n):
        x, y, r = g.uniform(x0, x1), g.uniform(y0, y1), g.uniform(8, 15); c = np.array(((214, 40, 60), (244, 160, 150), (250, 226, 170), (226, 90, 120), (246, 150, 80))[int(g.integers(5))], float); s.ball(x, y, r, r * .92, c, .42, .1, .6)
        for k, t in ((.68, .82), (.36, 1.05)): s.ball(x + r * .1, y - r * .06, r * k, r * k * .9, np.clip(c * t, 0, 255), .42, 0, .75)


def house(s, x, y, w, h, wall, roof, g, wins=6):
    """Gabled house with lit windows."""
    s.rect(x, y - h, w, h, wall, .34); s.paint(fill((s.ht, s.w), [[(x - w * .07, y - h), (x + w * .5, y - h * 1.75), (x + w * 1.07, y - h)]]), roof, .32); s.paint(fill((s.ht, s.w), [[(x + w * .14, y - h), (x + w * .5, y - h * 1.52), (x + w * .86, y - h)]]), wall, .36); n = max(2, wins // 2)
    for r in range(2):
        for i in range(n): a = x + w * (i + .5) / n; s.rect(a - w * .055, y - h * (.86 - .44 * r), w * .11, h * .26, (250, 244, 226), .5); s.rect(a - w * .04, y - h * (.84 - .44 * r), w * .08, h * .22, (255, 214, 84), .85)
    s.rect(x + w * .44, y - h * 1.28, w * .12, h * .2, (255, 206, 80), .85)


def cyclist(s, x, y, k, shirt, pants, bike, face, helmet):
    """Rider in profile, k = height in pixels."""
    for a in (-.34, .34): ring_line(s, x + a * k, y - .21 * k, .21 * k, .21 * k, max(2, k * .022), (54, 50, 78), .25)
    for p, q in (((-.34, .21), (-.05, .24)), ((-.34, .21), (-.12, .52)), ((-.05, .24), (.26, .55)), ((.34, .21), (.25, .60)), ((-.12, .52), (.25, .55))): s.line(x + p[0] * k, y - p[1] * k, x + q[0] * k, y - q[1] * k, max(2, k * .026), bike, .3)
    s.line(x - .12 * k, y - .60 * k, x + .07 * k, y - .42 * k, k * .085, pants, .3); s.line(x + .07 * k, y - .42 * k, x - .01 * k, y - .17 * k, k * .065, pants, .3); s.line(x - .11 * k, y - .62 * k, x + .03 * k, y - .90 * k, k * .125, shirt, .36); s.line(x + .03 * k, y - .84 * k, x + .24 * k, y - .62 * k, k * .05, shirt, .36); s.ball(x + .07 * k, y - 1.0 * k, k * .062, k * .075, face, .4, 0, .8); s.ball(x + .06 * k, y - 1.055 * k, k * .075, k * .05, helmet, .4, .2, .7)


def sky(s, seed, cols):
    """Sunset bands broken up with long noise."""
    yy = np.mgrid[0:s.ht, 0:s.w][0] / s.ht; n = noise(s.ht, s.w, 4, 4, 1.3, .2, seed=seed); s.A[:] = ramp(yy * 1.5 + .5 * (n - .5), *cols); s.M[:] = s.A * .42


def tex_signage():
    s = Sheet(SREG); s.a[:] = .08; g = np.random.default_rng(2239); LAV, PNK, AUT = (190, 152, 214), (244, 128, 140), ((246, 150, 40), (236, 110, 36), (250, 190, 70), (212, 84, 44)); SKY = ((252, 208, 24), (252, 200, 44), (250, 164, 96), PNK, (214, 140, 196), LAV)
    def ground(W, H, path):
        yy, xx = np.mgrid[0:H, 0:W] + .5; n = noise(H, W, 3, 9, 1.0, .4, seed=8); k = np.clip((yy - H * .62 - 8 * (n - .5)) / 4, 0, 1); s.A[:] = s.A * (1 - k[..., None]) + ramp(n * .9 + .1, (60, 104, 62), (104, 150, 70), (150, 184, 84)) * k[..., None]; s.M[:] = s.A * .36; p = fill((H, W), [path]); s.paint(p * .92, (140, 104, 150), .36)
    # the mural round the corner: church, big house and riders on the gable side, more houses and riders on the Hawthorne side
    s.use("MURG"); W, H = s.w, s.ht; sky(s, 3, SKY); ground(W, H, [(250, H), (330, H * .80), (430, H * .70), (640, H * .66), (860, H * .70), (760, H * .84), (720, H)])
    s.rect(150, 96, 74, 160, (112, 78, 100), .28); s.rect(142, 86, 90, 20, (146, 104, 104), .3); s.rect(224, 130, 120, 126, (104, 72, 94), .28); s.paint(fill((H, W), [[(216, 132), (284, 66), (352, 132)]]), (124, 84, 104), .3); s.rect(346, 76, 30, 180, (122, 84, 92), .28); s.ball(284, 128, 26, 26, (252, 236, 190), .6, 0, .95); s.ball(284, 128, 20, 20, (250, 160, 50), .8, 0, .9)
    for k in range(10): s.line(284, 128, 284 + 20 * math.cos(k * .628), 128 + 20 * math.sin(k * .628), 2, (252, 236, 190), .6)
    for x, y in ((186, 138), (186, 210), (246, 212)): s.rect(x - 11, y - 14, 22, 34, (250, 236, 200), .5); s.ball(x, y - 14, 11, 13, (250, 236, 200), .5, 0, .9); s.rect(x - 7, y - 12, 14, 30, (124, 128, 196), .5); s.ball(x, y - 12, 7, 9, (124, 128, 196), .5, 0, .9)
    s.ball(330, 214, 36, 38, (246, 232, 206), .45, 0, .9); s.ball(330, 218, 25, 30, (78, 52, 92), .2, 0, .8); s.rect(298, 218, 66, 40, (92, 62, 98), .2); [s.rect(x, 216, 7, 42, (246, 236, 214), .45) for x in (296, 318, 340, 362)]
    house(s, 430, 250, 190, 86, (170, 134, 160), (150, 104, 120), g, 8); s.rect(520, 60, 14, 190, (150, 84, 66), .3); tree(s, 690, 150, 50, ((246, 180, 70), (214, 170, 70), (236, 140, 60)), g, 160)
    for x, r in ((140, 30), (400, 26), (438, 22), (600, 26), (640, 20), (250, 26)): [s.ball(x + g.uniform(-r, r), 254 + g.uniform(-r * .5, r * .5), r * .45, r * .32, np.array((66, 122, 66)) * g.uniform(.7, 1.3), .32, 0, .7) for _ in range(16)]
    yy, xx = np.mgrid[0:H, 0:W]; u, v = np.clip(128 + (xx - 118) / 1.3, 0, W - 2), np.clip(256 - (290 - yy) / 1.25, 0, H - 2); i, j = v.astype(int), u.astype(int); p, q = (v - i)[..., None], (u - j)[..., None]      # bring the church and the house up to their painted size
    for Z in (s.A, s.M): Z[:] = (Z[i, j] * (1 - p) + Z[i + 1, j] * p) * (1 - q) + (Z[i, j + 1] * (1 - p) + Z[i + 1, j + 1] * p) * q
    s.H[:] = .5
    s.ball(560, 318, 30, 12, (240, 218, 170), .42, 0, .85); s.ball(594, 302, 13, 11, (244, 222, 176), .42, 0, .85); [s.line(x, 322, x - 2, 344, 5, (236, 212, 164), .4) for x in (540, 550, 574, 582)]; s.line(532, 314, 516, 296, 5, (240, 218, 170), .4); s.line(606, 300, 664, 232, 2, (40, 36, 44), .1)
    s.line(700, 300, 696, 342, 11, (36, 34, 50), .2); s.line(690, 300, 684, 342, 11, (44, 40, 58), .2); s.line(695, 236, 695, 296, 28, (232, 238, 240), .45); s.line(682, 236, 664, 256, 9, (200, 140, 108), .4); s.ball(696, 214, 11, 14, (206, 148, 116), .42, 0, .85); s.ball(696, 205, 14, 8, (40, 36, 40), .2, 0, .8); s.rect(672, 342, 56, 5, (60, 110, 90), .3)
    cyclist(s, 800, 318, 104, (96, 90, 168), (150, 116, 84), (70, 92, 130), (198, 146, 120), (76, 92, 120)); cyclist(s, 872, 322, 108, (62, 130, 190), (76, 58, 96), (60, 100, 180), (166, 108, 84), (226, 130, 130)); cyclist(s, 976, 314, 96, (96, 142, 102), (84, 110, 170), (70, 100, 140), (214, 166, 140), (232, 230, 226))
    s.line(1184, H, 1176, 120, 40, (118, 62, 44), .24); [s.line(a, b, c, d, w_, (118, 62, 44), .24) for a, b, c, d, w_ in ((1172, 220, 1100, 120, 18), (1120, 150, 1030, 90, 11), (1176, 160, 1140, 20, 16), (1100, 120, 1080, 30, 10), (1150, 70, 1200, 10, 10))]; autumn(s, W - 104, 50, 200, 150, 560, g, h=.5)
    [s.line(a, b, c, d, w_, (110, 54, 40), .24) for a, b, c, d, w_ in ((1160, 200, 1104, 124, 9), (1110, 132, 1046, 96, 6), (1172, 130, 1148, 50, 8))]; roses(s, 770, 1190, 300, 350, 44, g); roses(s, 930, 1196, 266, 312, 30, g)
    for x, y in ((470, 40), (530, 62), (560, 74)): s.line(x - 15, y - 5, x, y, 5, (26, 20, 30), .05); s.line(x + 15, y - 8, x, y, 5, (26, 20, 30), .05); s.ball(x + 2, y + 2, 9, 5, (26, 20, 30), .05, 0, .9)
    s.rect(0, 0, W - 300, 22, (238, 240, 90), .5); s.rect(0, 0, 40, H, (238, 240, 90), .5); s.rect(40, 22, 7, H, VIO, .45); s.rect(40, 22, W - 330, 6, VIO, .45); k = s.A[:, 47:118]; k[:] = k * .35 + np.array(SUNY) / 255 * .65; s.M[:, 47:118] = s.A[:, 47:118] * .5; s.rect(118, 40, 6, H - 60, VIO, .45); s.rect(47, H - 34, 460, 7, VIO, .45); frame_rect(s, 262, 50, 184, 206, 5, VIO, .45); s.line(92, 54, 262, 50, 5, VIO, .45); s.ball(52, 26, 50, 50, VIO, .45, 0, 1); s.ball(52, 26, 44, 44, (252, 170, 44), .7, 0, 1)
    s.use("MURN"); W, H = s.w, s.ht; sky(s, 5, SKY); ground(W, H, [(200, H), (360, H * .86), (440, H * .74), (420, H * .68), (500, H * .68), (600, H * .80), (560, H)])
    [s.paint(fill((H, W), [[(x - 15, 130), (x, 60), (x + 15, 130)]]), (62, 104, 92), .3) for x in (330, 530, 560, 592, 690)]; house(s, 350, 226, 124, 66, (170, 140, 176), (116, 84, 128), g, 6); house(s, 520, 226, 196, 76, (232, 200, 150), (164, 122, 168), g, 10); s.rect(524, 184, 92, 5, (250, 240, 224), .5); [s.rect(526 + 15 * i, 184, 4, 42, (250, 240, 224), .45) for i in range(7)]
    tree(s, 664, 196, 36, ((188, 104, 44), (150, 70, 40), (110, 128, 56)), g, 220, (120, 64, 46), 262); frame_rect(s, 618, 138, 92, 100, 5, VIO, .45); s.line(710, 138, 770, 50, 5, VIO, .45); s.rect(0, 226, 250, 20, (150, 170, 110), .3); s.rect(120, 150, 130, 60, (184, 152, 204), .34)
    cyclist(s, 196, 320, 150, (70, 92, 124), (116, 88, 72), (236, 214, 150), (196, 140, 108), (40, 30, 34)); cyclist(s, 330, 320, 108, (70, 112, 190), (120, 92, 80), (196, 50, 56), (208, 150, 124), (120, 190, 220)); cyclist(s, 450, 318, 78, (206, 44, 56), (214, 130, 150), (74, 110, 180), (166, 110, 84), (246, 244, 236)); [s.ball(414 + g.uniform(-12, 12), 276 + g.uniform(-9, 9), 5, 5, (250, 220, 70), .5, 0, .9) for _ in range(9)]
    roses(s, 46, 420, 306, 350, 42, g); s.line(18, H, 34, 120, 52, (112, 60, 44), .24); s.line(34, 150, 130, 64, 18, (118, 62, 44), .24); autumn(s, 70, 50, 156, 150, 440, g, h=.5); [s.line(a, b, c, d, w_, (110, 54, 40), .24) for a, b, c, d, w_ in ((34, 190, 90, 110, 9), (80, 124, 150, 84, 6), (30, 140, 56, 50, 8))]; s.rect(230, 0, W - 230, 22, (238, 240, 90), .5); s.rect(W - 40, 0, 40, H, (238, 240, 90), .5); s.rect(W - 47, 22, 7, H, VIO, .45); s.rect(250, 22, W - 290, 6, VIO, .45); k = s.A[:, W - 118:W - 47]; k[:] = k * .35 + np.array(SUNY) / 255 * .65; s.M[:, W - 118:W - 47] = s.A[:, W - 118:W - 47] * .5; s.rect(W - 124, 40, 6, H - 60, VIO, .45); s.rect(480, H - 30, W - 527, 7, VIO, .45); s.ball(W - 50, 24, 50, 50, VIO, .45, 0, 1); s.ball(W - 50, 24, 44, 44, (252, 170, 44), .7, 0, 1)
    # Jam: the lightbox, two hanging signs, the column plaque and the sandwich board
    def jam(x, y, w, col=INK, e=.06, sub=True): s.paint(s.text("book", "jam", x, y, w, w * .56), col, e); sub and s.paint(s.text("book", "on HAWTHORNE", x + w * .24, y + w * .47, w * .76, w * .08, .05), col, e)
    def flower(x, y, r, c=(216, 44, 40)):
        for k in range(6): a = k * 1.047 + .3; s.ball(x + r * .55 * math.cos(a), y + r * .5 * math.sin(a), r * .5, r * .42, np.array(c) * (.84 + .05 * k), .5, .05, .7)
        s.ball(x, y, r * .26, r * .24, (60, 24, 24), .2, 0, .8); [s.ball(x + r * .2 * math.cos(k), y + r * .2 * math.sin(k), 2, 2, (244, 206, 70), .6, 0, 1) for k in range(7)]
    def glasses(x, y, k):
        P = lambda *q: [(x + a * k, y + b * k) for a, b in q]; C = lambda p, c, e=.5: s.paint(fill((s.ht, s.w), [P(*p)]), c, e); C(((-.17, -.62), (.17, -.62), (.12, .02), (-.12, .02)), INK, .05); C(((-.14, -.52), (.14, -.52), (.10, -.01), (-.10, -.01)), (226, 84, 34)); C(((.2, -.56), (.44, -.56), (.37, -.3), (.43, 0), (.21, 0), (.27, -.3)), INK, .05); C(((.23, -.46), (.41, -.46), (.345, -.3), (.40, -.03), (.24, -.03), (.295, -.3)), (240, 184, 40)); C(((-.56, -.36), (-.2, -.36), (-.28, .06), (-.48, .06)), INK, .05); C(((-.53, -.33), (-.23, -.33), (-.30, .03), (-.46, .03)), (240, 238, 226)); C(((-.02, -.95), (.06, -.95), (.05, -.5), (0, -.5)), (176, 206, 70)); flower(x - .48 * k, y - .72 * k, .2 * k); flower(x + .52 * k, y - .74 * k, .17 * k)
        for q in (-1, 1): [s.line(x + q * k * (.56 + .06 * math.sin(t)), y - k * (.5 - .09 * t), x + q * k * (.56 + .06 * math.sin(t + .6)), y - k * (.5 - .09 * (t + 1)), .035 * k, (150, 178, 50), .4) for t in range(6)]
    s.use("JAMBIG", (150, 208, 200), .62); n = noise(s.ht, s.w, 2, 6, 1.5, .5, seed=12); s.paint(np.clip(1 - np.abs((n * 7) % 1 - .5) * 9, 0, 1) * .8, (222, 236, 222), .78); frame_rect(s, 0, 0, 768, 256, 9, (70, 70, 74), .05); frame_rect(s, 15, 15, 738, 226, 3, INK, .05); s.paint(s.text("book", "jam", 112, 28, 372, 178), INK, .03); s.paint(s.text("book", "on HAWTHORNE", 206, 190, 300, 32, .05), INK, .03); s.rect(516, 184, 2, 42, INK); s.paint(s.text("script", "Established 2002", 528, 184, 200, 20), INK, .03); s.paint(s.text("script", "Portland, OR", 528, 208, 160, 20), INK, .03)
    s.use("JAMBL", (250, 248, 240), .55); frame_rect(s, 6, 6, 308, 404, 3, (150, 150, 146), .2); glasses(160, 222, 190); jam(44, 262, 232)
    s.use("JAMFK", (250, 248, 240), .55); frame_rect(s, 10, 10, 300, 396, 4, INK, .05); [s.line(160 + 5 * i, 50, 160 + 5 * i, 120, 3, INK, .05) for i in range(-3, 4, 2)]; s.line(160, 120, 160, 300, 12, (196, 196, 196), .4); s.line(206, 46, 206, 300, 15, (240, 190, 60), .5); s.ball(240, 90, 17, 30, (206, 206, 206), .45, .2, .8); s.line(240, 120, 240, 300, 9, (196, 196, 196), .4); flower(96, 100, 56); flower(258, 176, 34)
    [s.line(112 + 34 * math.sin(t * .8), 150 + 22 * t, 112 + 34 * math.sin((t + 1) * .8), 172 + 22 * t, 9, (142, 178, 52), .45) for t in range(7)]; [leaf_dab(s, x, y, 44, 15, a, (160, 196, 60)) for x, y, a in ((70, 200, 1.1), (196, 236, -.8), (82, 280, 2.2), (222, 296, 2.6))]; s.paint(s.text("book", "jam", 86, 318, 148, 70), INK, .05)
    s.use("AFJAM", (84, 190, 168), .22); s.rect(26, 24, 236, 340, (250, 248, 240), .25); glasses(144, 166, 122); s.paint(s.text("book", "jam", 52, 178, 184, 84), INK); s.paint(s.text("book", "on HAWTHORNE", 62, 262, 164, 16, .05), INK); s.paint(s.text("serif", "BRUNCH", 44, 288, 200, 30, .05), INK); s.paint(s.text("serif", "COCKTAILS", 44, 326, 200, 28, .03), INK)
    s.use("JAMCOL", (250, 248, 240), .40); frame_rect(s, 20, 16, 88, 224, 3, INK, .05); flower(36, 44, 22); flower(100, 92, 13); s.line(62, 40, 62, 150, 7, (196, 196, 196), .4); s.line(78, 34, 78, 150, 7, (240, 190, 60), .5); s.line(92, 56, 92, 150, 5, (196, 196, 196), .4); [leaf_dab(s, x, y, 24, 8, a, (160, 196, 60)) for x, y, a in ((38, 100, 1.2), (54, 136, .4), (90, 138, 2.5))]; s.paint(s.text("book", "jam", 34, 156, 60, 30), INK); s.paint(s.text("book", "CAFE", 30, 196, 68, 16, .05), INK); s.paint(s.text("book", "& arthouse", 30, 218, 68, 12), INK)
    # 7-Eleven roundel
    s.use("SEVEN", (18, 128, 88), .55); W = s.w; s.paint(s.disc(208, 208, 176), (252, 252, 250), 1.0); O, Rr = (244, 130, 32), (226, 36, 40); q = lambda *p: fill((W, W), [list(p)])
    s.paint(q((112, 84), (304, 84), (304, 128), (112, 128)), O, 1.0); s.paint(q((304, 84), (304, 128), (248, 214), (200, 214), (252, 128)), Rr, 1.0); s.paint(q((196, 250), (244, 250), (226, 330), (176, 330)), Rr, 1.0); s.rect(84, 204, 248, 60, (252, 252, 250), 1.0); s.paint(s.text("hum", "ELEVEn", 92, 210, 232, 46, .02), (0, 112, 74), .9); ring_line(s, 208, 208, 176, 176, 4, (230, 246, 238), .8)
    for i, (bg, a, b, c) in enumerate((((238, 196, 40), "$1", "COFFEE", "ANY SIZE"), ((250, 250, 250), "2/$4", "DRINKS", "MIX & MATCH"), ((36, 104, 190), "HOT", "PIZZA", "WHOLE $7"))): s.use(f"POST{i}", bg, .34); fg = W_ if i == 2 else ((200, 30, 34) if i else INK); s.paint(s.text("hum", a, 16, 16, 144, 76), fg, .4); s.paint(s.text("hum", b, 16, 104, 144, 36), fg, .4); s.paint(s.text("narrow", c, 24, 158, 128, 24), fg, .35)
    s.use("POST3", (246, 246, 244), .30); s.rect(0, 62, 176, 22, RED_, .3); s.rect(0, 124, 176, 22, BLUE_, .3); [s.rect(18, y, w, 9, (70, 70, 78)) for y, w in ((24, 130), (98, 138), (170, 110))]
    s.use("VETB", (92, 70, 52), .16); frame_rect(s, 8, 8, 336, 192, 4, (196, 160, 110), .3); s.ball(176, 98, 46, 46, (226, 146, 66), .4, 0, .95); [s.ball(176 + 26 * math.sin(t), 86 - 20 * math.cos(t), 8, 11, (60, 40, 34), .1, 0, .9) for t in (-1.2, -.42, .42, 1.2)]; s.ball(176, 112, 20, 16, (60, 40, 34), .1, 0, .9); s.paint(s.text("serif", "HAWTHORNE", 60, 22, 232, 24, .05), W_, .5); s.paint(s.text("serif", "VETERINARY CLINIC", 36, 158, 280, 26), W_, .5)
    s.use("HIDE", (26, 22, 22), .05); frame_rect(s, 6, 6, 340, 196, 4, (236, 130, 40), .7); s.paint(s.text("serif", "HAWTHORNE", 36, 28, 280, 52, .04), (250, 232, 200), .95); s.paint(s.text("serif", "HIDEAWAY", 28, 100, 296, 76, .02), (244, 140, 44), 1.0)
    for r, t, c in (("ESPR", "Espresso", (255, 66, 44)), ("OPEN", "OPEN", (255, 60, 50))): s.use(r, (14, 14, 18), 0); s.paint(s.text("script" if r == "ESPR" else "round", t, *((26, 26, 204, 76) if r == "ESPR" else (46, 36, 164, 56))), c, 1.0); r == "OPEN" and ring_line(s, 128, 64, 116, 54, 7, (60, 130, 255), 1.0)
    s.use("BOARD", (30, 30, 30), .05); frame_rect(s, 0, 0, 256, 256, 14, (204, 150, 80), .25); [s.paint(s.text("narrow", t, 30, y, 196, 15, .04), W_, .5) for y, t in ((32, "WELCOME TO JAM"), (59, "OPEN DAILY FOR"), (86, "DELICIOUS BREAKFAST"), (136, "CHECK IN WITH HOST"), (163, "OUTSIDE FOR SEATING"), (206, "THANK YOU"))]
    s.use("ICE", (232, 242, 250), .45); s.paint(s.text("hum", "ICE", 28, 22, 200, 84), (30, 90, 190), .7); [s.rect(20 + 112 * i, 126, 104, 118, (190, 212, 228), .4) for i in range(2)]; [s.rect(28 + 112 * i, 134, 88, 102, (226, 238, 246), .55) for i in range(2)]
    s.use("PROPANE", (196, 36, 38), .22); s.rect(14, 60, 228, 184, (60, 60, 62), .05); [s.ball(44 + 56 * (i % 4), 112 + 88 * (i // 4), 23, 32, (236, 236, 232), .2, .1, .6) for i in range(8)]; [s.rect(14 + 19 * i, 60, 3, 184, (150, 40, 40), .1) for i in range(13)]; s.paint(s.text("hum", "PROPANE", 24, 14, 208, 34), W_, .5)
    for nme, i in SWATCH.items():
        c, e = {"white": ((250, 250, 246), 1.0), "warm": ((255, 216, 156), 1.0), "red": ((226, 36, 40), .8), "green": ((18, 128, 88), .6), "orange": ((244, 130, 32), .8), "amber": ((240, 190, 50), .5), "ice": ((200, 232, 255), 1.0), "ink": ((26, 24, 24), .1)}[nme]; k = (slice(SW_Y, SW_Y + 64), slice(i * 64, i * 64 + 64)); s.a[k] = np.array(c) / 255; s.e[k] = np.array(c) / 255 * e
    return np.clip(s.a, .004, 1), normal_from(s.h, 1.0), np.dstack([np.ones((N, N)), s.r, np.zeros((N, N))]), np.clip(s.e, 0, 1)


RED_, BLUE_ = (206, 44, 50), (40, 80, 170)


def leaf_dab(s, x, y, L, wd, a, col):
    """Flat leaf for printed artwork."""
    c, n = math.cos(a), math.sin(a); P = [(x + L * .5 * t * c - v * wd * .5 * math.cos(t * math.pi / 2) * n, y + L * .5 * t * n + v * wd * .5 * math.cos(t * math.pi / 2) * c) for v, R in ((1, np.linspace(-1, 1, 9)), (-1, np.linspace(1, -1, 9))) for t in R]; s.paint(fill((s.ht, s.w), [P]), col, .45)


# ------------------------------------------------------------------------------------------------ cutout sheet: decals, fence, railings, leaves
def tex_cutouts():
    """Albedo with alpha, and emission. The height channel of the canvas is the alpha."""
    s = Sheet(CREG); s.h[:] = 0; s.a[:] = .5; g = np.random.default_rng(77); DG_ = (122, 140, 108)
    for reg, t, f in (("VALJ", "jam", "book"), ("VALV", "Hawthorne Veterinary Clinic", "hum")):
        s.use(reg, (30, 30, 36)); s.H[:] = 1; s.rect(0, 0, 1024, 3, (196, 196, 196)); yy, xx = np.mgrid[0:64, 0:1024]; s.A[:] *= (.9 + .2 * np.abs(np.sin(xx / 41)))[..., None]
        if t == "jam": s.paint(s.text("book", "jam", 392, 6, 92, 54), W_, .35); s.paint(s.text("geo", "cafe & arthouse", 494, 20, 160, 26), W_, .35)
        else: s.paint(s.text(f, t, 300, 16, 424, 34), W_, .35)
    s.use("PICK", (176, 164, 146)); W, H = s.w, s.ht; gr = noise(H, W, 9, 6, 1.0, .4, seed=4); yy, xx = np.mgrid[0:H, 0:W] + .5; u = xx % 42.667; top = 26 * np.abs(u - 15) / 15; s.H[(u < 30) & (yy > top)] = 1
    for y in (62, 136): s.H[y:y + 17] = 1; s.A[y:y + 17] *= np.where(u[y:y + 17] < 30, 1, .72)[..., None]
    s.A[:] *= (.72 + .5 * gr + .16 * g.random(25)[np.minimum((xx // 42.667).astype(int), 24)])[..., None]; s.A[(np.abs(u - 15) < 2.5) & ((np.abs(yy - 70) < 2.5) | (np.abs(yy - 144) < 2.5))] *= .5
    s.use("RAIL", (30, 31, 34)); x = np.arange(s.w); s.H[:, (x % 24) < 4] = 1; s.H[:9] = 1; s.H[92:98] = 1; s.H[-10:] = 1; s.H[:, :6] = 1; s.H[:, -6:] = 1
    s.use("DIAM", TILEC); [s.paint(fill((s.ht, s.w), [[(20 + 32 * i - 15, 32), (20 + 32 * i, 4), (20 + 32 * i + 15, 32), (20 + 32 * i, 60)]]), np.array(TILEC) * g.uniform(.86, 1.1), 0, 1) for i in range(16)]
    s.use("SCROLL", (24, 24, 28))
    for cx, cy, r0, sg in ((60, 78, 44, 1), (150, 92, 32, -1), (214, 104, 20, 1)):
        for k in range(184): t = k * .05; r, r2 = r0 * (1 - k / 208), r0 * (1 - (k + 1) / 208); s.line(cx + r * math.cos(t) * sg, cy - r * math.sin(t), cx + r2 * math.cos(t + .05) * sg, cy - r2 * math.sin(t + .05), 7, (24, 24, 28)); q = s.disc(cx + r * math.cos(t) * sg, cy - r * math.sin(t), 4); s.H[:] = np.maximum(s.H, q)
    s.H[120:] = 1; s.H[:, :7] = 1
    s.use("LEAD", (244, 244, 240)); yy, xx = np.mgrid[0:s.ht, 0:s.w]; s.H[(xx % 84 < 8) | (yy % 25 < 3)] = 1; s.H[:, -6:] = 1
    for reg, flip in (("CROWNG", 0), ("CROWNN", 1)):    # the painted autumn tree runs up past the top edge of the mural
        s.use(reg, (246, 150, 40)); autumn(s, *((95, 265, 211) if flip else (406, 265, 213)), 217, 760, g, .14)
    s.use("N2239", INK); [s.paint(s.text("hum", c, 20, 4 + 47 * i, 56, 42), INK, 0, 1) for i, c in enumerate("2239")]
    for r, t, c in (("N2052", "2052", INK), ("N2128", "2128", W_), ("N1505", "1505", W_), ("N1930", "1930", W_)): s.use(r, c); s.paint(s.text("hum", t, 12, 14, 168, 68), c, .6 if r == "N1930" else .2 if c is W_ else 0, 1)
    s.use("MEDAL", (224, 214, 194)); yy, xx = np.mgrid[0:192, 0:128] + .5; r = np.hypot((xx - 64) / (40 - .10 * (yy - 96)), (yy - 92) / 70); s.H[:] = (r < 1.16); s.A[:] *= (.62 + .42 * np.clip(1 - np.abs(r - .96) * 9, 0, 1) + .34 * np.clip(.78 - r, 0, 1) * (1.2 - (xx - 20) / 128))[..., None]; s.A[(np.hypot(xx - 64, (yy - 92) / 1.5) < 13)] *= 1.22
    for i, (tone, L, wd, n) in enumerate((((74, 104, 48), 30, 11, 260), ((58, 86, 46), 22, 12, 330), ((112, 128, 58), 44, 6, 230), ((92, 118, 66), 26, 8, 300))):                   # four shrubs
        s.use(f"LEAF{i}", tone); c = 256
        for k in range(9): a = -math.pi / 2 + (k - 4) * .17; s.line(c, 512, c + 250 * math.cos(a), 512 + 330 * math.sin(a), 5, (84, 66, 46)); yy, xx = np.mgrid[0:512, 0:512] + .5; dx, dy = 250 * math.cos(a), 330 * math.sin(a); t = np.clip(((xx - c) * dx + (yy - 512) * dy) / (dx * dx + dy * dy), 0, 1); s.H[np.hypot(xx - c - t * dx, yy - 512 - t * dy) < 2.5] = 1
        for _ in range(n): r, a = math.sqrt(g.random()), g.uniform(0, 2 * math.pi); x, y = c + 208 * r * math.cos(a), 244 + 216 * r * math.sin(a) + 20; q = math.atan2(y - 420, x - c) + g.normal(0, .5); leaf_shape(s, x, y, L * g.uniform(.7, 1.2), wd * g.uniform(.8, 1.2), q, np.array(tone) * g.uniform(.65, 1.45))
        if i == 3: [s.ball(c + 200 * r * math.cos(a), 240 + 190 * r * math.sin(a), 9, 9, k, 0, .1, .6) for r, a, k in zip(np.sqrt(g.random(46)), g.uniform(0, 6.28, 46), [(206, 92, 116), (236, 190, 80)] * 23)]
    s.use("IRIS", (110, 150, 60)); [leaf_shape(s, 256 + g.normal(0, 110), 384 - (L := g.uniform(90, 180)), L, 6, -math.pi / 2 + g.normal(0, .20), np.array((116, 154, 62)) * g.uniform(.65, 1.3)) for _ in range(150)]
    s.use("MAPLE", (110, 40, 38)); yy, xx = np.mgrid[0:384, 0:512] + .5                              # low weeping Japanese maple
    for k in range(7): a = -math.pi / 2 + (k - 3) * .36; s.line(256, 384, 256 + 190 * math.cos(a), 384 + 250 * math.sin(a), 7, (70, 48, 40)); dx, dy = 190 * math.cos(a), 250 * math.sin(a); t = np.clip(((xx - 256) * dx + (yy - 384) * dy) / (dx * dx + dy * dy), 0, 1); s.H[np.hypot(xx - 256 - t * dx, yy - 384 - t * dy) < 3.5] = 1
    for _ in range(900): a, r = g.uniform(-.15, math.pi + .15), g.random() ** .45; x, y = 256 + 226 * r * math.cos(a), 290 - 250 * r * math.sin(a) + 46 * abs(math.cos(a)); leaf_shape(s, x, y, 17, 5, math.pi / 2 + .7 * math.cos(a) + g.normal(0, .4), np.array((124, 44, 42)) * g.uniform(.6, 1.5))
    s.use("QUOIN", (222, 206, 176)); W, H = s.w, s.ht; k = np.arange(H) // 64; gr = noise(H, W, 9, 1.5, 1.0, .3, seed=14)                                                          # long and short cast-stone blocks
    for i in range(12): s.H[i * 64:(i + 1) * 64, :126 if i % 2 == 0 else 84] = 1; s.A[i * 64:(i + 1) * 64] *= g.uniform(.84, 1.06); s.A[i * 64:i * 64 + 3] *= .55; s.A[i * 64 + 3:i * 64 + 6] *= 1.1
    s.A[:] *= (.80 + .4 * gr)[..., None]
    s.use("JARCH", DG_); ring = lambda r, w: np.abs(np.hypot(xx - 128, np.minimum(yy - 176, 0)) - r) < w; yy, xx = np.mgrid[0:384, 0:256] + .5; m = (ring(96, 4) | ring(74, 2.5)); s.H[m] = 1; s.paint(fill((384, 256), [[(128, 128), (150, 166), (128, 204), (106, 166)]]), (38, 38, 46), 0, 1); [s.rect(x, 8, 22, 44, DG_, 0, 1) for x in range(20, 236, 32)]
    s.use("JGAB", DG_); W, H = s.w, s.ht; yy, xx = np.mgrid[0:H, 0:W] + .5                            # relief of the gable: pediment lines, roundel, the frieze of little squares
    for a, b in (((206, 92), (488, 14)), ((560, 14), (842, 92))):
        dx, dy = b[0] - a[0], b[1] - a[1]; t = np.clip(((xx - a[0]) * dx + (yy - a[1]) * dy) / (dx * dx + dy * dy), 0, 1); m = np.hypot(xx - a[0] - t * dx, yy - a[1] - t * dy) < 2.6; s.H[m] = 1; s.A[m] = np.array((60, 64, 58)) / 255
    r = np.hypot(xx - 512, yy - 114); m = (np.abs(r - 57) < 2.5) | (np.abs(r - 47) < 2); s.H[m] = 1; s.paint(fill((H, W), [[(512, 72), (552, 114), (512, 156), (472, 114)]]), (38, 38, 46), 0, 1)
    for i in range(12):
        x = 26 + 64 * i if i < 6 else 648 + 64 * (i - 6)
        q = (slice(122, 178), slice(int(x), int(x) + 54)); s.H[q] = 1; s.A[q] = np.array((150, 168, 134)) / 255; frame_rect(s, x, 122, 54, 56, 3, DG_); s.paint(fill((H, W), [[(x + 27, 137), (x + 38, 150), (x + 27, 163), (x + 16, 150)]]), (38, 38, 46), 0, 1)
    s.rect(0, 190, 380, 4, DG_, 0, 1); s.rect(644, 190, 380, 4, DG_, 0, 1)
    s.use("SLOTS", DG_)
    for i in range(6): x = 30 + 80 * i; m = s.rrect(x, 14, 40, 212, 20); s.H[:] = np.maximum(s.H, m); yy, xx = np.mgrid[0:s.ht, 0:s.w] + .5; k = m > .5; s.A[k] = (np.array((150, 168, 134)) / 255 * (.70 + .40 * np.clip((xx - x) / 40, 0, 1))[..., None])[k]
    return np.dstack([np.clip(s.a, .004, 1), np.clip(s.h, 0, 1)]), np.clip(s.e, 0, 1)


TILEC = (214, 186, 174)


# ------------------------------------------------------------------------------------------------ interior sheet
def tex_interior():
    s = Sheet(IREG); met = np.zeros((N, N)); g = np.random.default_rng(1926); bands, rows = SHEETS["HJ_Interior"]
    for k, (h, hm, wm, _) in bands.items():
        y0, y1 = rows[k]; fine, mid = noise(h, N, hm, wm, .3, 12, seed=21), noise(h, N, hm, wm, 1.3, .3, seed=22); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N)); em = .30
        if k == "FLOORW": pl = (y // 16).astype(int); gr = noise(h, N, hm * 9, wm, 1.0, .4, seed=23); t = g.random((8, 8))[pl % 8, ((x + pl * 611) // 256) % 8]; a = np.array([.62, .44, .29]) * (.72 + .30 * t + .34 * (gr - .5))[..., None]; a[(y % 16 < 1) | ((x + pl * 611) % 256 < 2)] *= .55; h_, r_ = gr, .42
        elif k == "FLOORC": c = ((x // 64 + y // 64) % 2); a = np.array([.70, .69, .66]) * (.90 + .05 * c + .24 * (mid - .5) + .10 * (fine - .5))[..., None]; a[(x % 64 < 1) | (y % 64 < 1)] *= .8; h_, r_ = .2 * fine, .26
        elif k == "PLASTER": a = (one * (.90 + .06 * mid))[..., None] * np.array([1, .985, .96]); h_, r_, em = .2 * fine, .9, .13
        elif k == "WALNUT": gr = noise(h, N, hm * .5, wm * 9, 1.1, .4, seed=25); pn = x % 128; fr = (pn < 12) | (y < 10) | (y > h - 12); a = np.array([.86, .80, .74]) * (.62 + .62 * gr)[..., None]; a[fr] *= 1.12; a[(np.abs(pn - 12) < 1.5) | (np.abs(y - 10) < 1)] *= .5; h_, r_, em = .3 * gr + .5 * fr, .40, .10
        else: cw, ch = 32, 16; rw = y // ch; xs = (x + (rw % 2) * 16) % cw; j = np.minimum(np.minimum(xs, cw - xs), np.minimum(y % ch, ch - y % ch)) < 1.2; a = (one * (.93 + .06 * (mid - .5)))[..., None] * np.array([1, 1, .98]); a[j] = (.66, .65, .62); h_, r_, em = (~j) * .8, .18, .40
        s.a[y0:y1], s.e[y0:y1], s.h[y0:y1], s.r[y0:y1] = np.clip(a, .004, 1), np.clip(a, 0, 1) * em, h_, r_
    KEYS = np.array(((206, 44, 44), (226, 120, 40), (238, 196, 60), (70, 140, 70), (40, 90, 170), (120, 180, 210), (120, 70, 50), (240, 236, 224), (90, 50, 110), (40, 44, 52)), float)
    goods = lambda: np.clip(KEYS[int(g.integers(10))] * g.uniform(.8, 1.1) + g.uniform(-14, 14, 3), 0, 255)          # packaging colours
    BOT = ((60, 90, 50), (120, 60, 30), (226, 190, 120), (150, 30, 30), (210, 220, 214), (60, 40, 30), (196, 130, 40), (40, 90, 170))

    def bottles(x0, x1, b, hh, e=.5):
        x = x0
        while x < x1 - 14: w, h = int(g.integers(10, 17)), int(g.integers(int(hh * .65), hh)); c = BOT[int(g.integers(8))]; s.rect(x, b - h * .68, w, h * .68, c, e, .8); s.rect(x + w * .34, b - h, w * .32, h * .36, c, e, .7); s.rect(x + 1, b - h * .46, w - 2, h * .24, (244, 236, 214), e); x += w + int(g.integers(2, 7))
    s.use("JAMBAR", (172, 188, 122), .36); W, H = s.w, s.ht; s.A[:] *= (.92 + .16 * noise(H, W, 3, 9, 1.2, .2, seed=31))[..., None]; s.M[:] = s.A * .36; s.rect(0, 226, W, 94, (74, 50, 36), .22)                       # coffee bar and the kitchen pass
    s.rect(60, 40, 420, 150, (60, 42, 32), .2); s.rect(70, 50, 400, 130, (255, 236, 190), .85); s.rect(70, 130, 400, 50, (196, 200, 202), .5); [s.ball(110 + 52 * i, 124, 20, 9, ((250, 244, 230), (232, 176, 90), (210, 90, 60))[i % 3], .7, .1, .8) for i in range(7)]; [s.line(96 + 44 * i, 56, 96 + 44 * i, 92, 4, (90, 90, 96), .3) for i in range(9)]
    for b in (96, 168): s.rect(560, b, 420, 7, (122, 78, 48), .35); bottles(566, 760, b, 48); [s.ball(790 + 27 * i, b - 12, 11, 12, (250, 248, 240), .5, .2, .7) for i in range(7)]
    s.rect(580, 190, 150, 52, (196, 200, 204), .4); [s.rect(592 + 36 * i, 226, 20, 18, (40, 40, 44), .1) for i in range(4)]; s.rect(800, 196, 90, 46, (60, 60, 64), .2); s.paint(s.text("chalk", "mimosas  $9", 760, 12, 200, 26), W_, .7)
    s.use("JAMDINE", (176, 192, 126), .38); s.A[:] *= (.92 + .16 * noise(H, W, 3, 9, 1.2, .2, seed=32))[..., None]; s.M[:] = s.A * .38; s.rect(0, 236, W, 84, (96, 60, 40), .24); s.rect(0, 228, W, 9, (60, 40, 30), .2)   # framed art and fairy lights
    for i in range(8):
        x, w, h = 30 + 124 * i, int(g.integers(64, 104)), int(g.integers(70, 124)); y = 52 + int(g.integers(0, 34)); s.rect(x, y, w, h, (44, 34, 30), .15); s.rect(x + 7, y + 7, w - 14, h - 14, ((236, 224, 196), (120, 160, 180), (226, 150, 110), (190, 120, 150))[i % 4], .45)
        for _ in range(9): s.ball(x + g.uniform(18, w - 18), y + g.uniform(18, h - 18), g.uniform(5, 14), g.uniform(5, 14), goods(), .45, .05, .8)
    for i in range(52): s.ball(12 + 20 * i, 24 + 12 * math.sin(i * .55), 4, 4, (255, 232, 170), 1.0, 0, 1)
    for i in range(5): x = 12 + 206 * i; s.rect(x, 246, 188, 48, (110, 44, 38), .24); s.rect(x, 292, 188, 28, (60, 38, 28), .2)
    s.use("HIDEBAR", (74, 44, 32), .20); s.A[:] *= (.7 + .6 * noise(H, W, 9, 3, 1.1, .4, seed=61))[..., None]; s.M[:] = s.A * .24                                                                # dark tavern back bar
    for q in range(3):
        x0 = 24 + 340 * q; s.rect(x0, 14, 300, 232, (96, 56, 36), .25); s.rect(x0 + 12, 26, 276, 208, (196, 130, 70), .45); yy, xx = np.mgrid[0:H, 0:W] + .5; s.paint(np.exp(-((xx - x0 - 150) / 120) ** 2 - ((yy - 90) / 90) ** 2) * .5, (255, 214, 140), .9)
        for b in (104, 166, 228): s.rect(x0 + 12, b, 276, 6, (150, 96, 54), .5); bottles(x0 + 18, x0 + 284, b, 62)
    for x, t, c in ((60, "COLD BEER", (255, 70, 50)), (420, "TAPS", (90, 200, 255)), (760, "HIDEAWAY", (255, 160, 50))): s.rect(x - 10, 248, 220, 50, (20, 16, 18), 0); s.paint(s.text("round", t, x, 256, 200, 34), c, 1.0)
    s.use("COOLER", (226, 232, 236), .6); s.rect(0, 0, W, 34, (250, 252, 252), .95); s.rect(0, 34, W, 7, (226, 60, 40), .7); s.rect(0, 300, W, 20, (60, 62, 66), .1)                                 # eight glass doors, lit inside
    for d in range(8):
        x0 = 128 * d; s.rect(x0 + 3, 44, 122, 254, (54, 58, 62), .1); s.rect(x0 + 10, 50, 108, 242, (222, 236, 244), .85)
        for r in range(6):
            b = 88 + 40 * r; s.rect(x0 + 10, b, 108, 3, (170, 180, 188), .6); x = x0 + 12; c = goods()
            while x < x0 + 108:
                if g.random() < .25: c = goods()
                w = 8 if r < 3 else 11; s.rect(x, b - 30, w, 30, c, .7); s.rect(x, b - 20, w, 9, np.clip(c * .5 + 120, 0, 255), .75); s.rect(x + w * .3, b - 34, w * .4, 5, (240, 240, 240), .7); x += w + 2
        s.rect(x0 + 110, 130, 5, 90, (190, 194, 198), .4)
    s.use("SNACK", (214, 216, 216), .45)
    for r in range(5):
        b = 60 + 64 * r; s.rect(0, b, W, 7, (236, 238, 238), .6); s.rect(0, b + 7, W, 9, (250, 226, 90), .6); x = 2; c = goods()
        while x < W:
            if g.random() < .22: c = goods()
            w, h = int(g.integers(15, 26)), int(g.integers(34, 46)); s.rect(x, b - h, w, h, c, .5); s.rect(x + 2, b - h * .72, w - 4, h * .3, np.clip(255 - c * .6, 0, 255), .55); x += w + 2
    s.use("COFFEE", (70, 62, 58), .25); W2 = s.w; s.rect(0, 0, W2, 52, (18, 128, 88), .6); s.paint(s.text("hum", "FRESH COFFEE", 60, 12, 260, 30), W_, .95); s.rect(0, 190, W2, 12, (200, 196, 190), .5); s.rect(0, 202, W2, 118, (96, 68, 50), .25)
    for i in range(5): s.rect(14 + 58 * i, 92, 48, 98, (176, 180, 184), .4); s.rect(22 + 58 * i, 100, 32, 26, (40, 44, 46), .2); s.ball(38 + 58 * i, 164, 17, 20, (50, 30, 22), .2, .4, .6)
    for i, c in enumerate(((226, 40, 50), (40, 120, 220), (240, 130, 40), (120, 200, 60))): s.rect(316 + 48 * i, 64, 44, 126, (236, 238, 240), .5); s.rect(320 + 48 * i, 70, 36, 50, c, .85); s.ball(338 + 48 * i, 150, 12, 12, c, .7, .3, .6)
    s.use("CHECK", (236, 236, 232), .45); s.rect(0, 0, 512, 40, (18, 128, 88), .6); s.paint(s.text("hum", "7-ELEVEn", 170, 6, 172, 28), W_, .95)
    for r in range(5): s.rect(20, 82 + 34 * r, 472, 4, (150, 152, 156), .4); [s.rect(24 + 19 * i, 54 + 34 * r, 16, 27, goods(), .5) for i in range(24)]
    s.rect(0, 232, 512, 88, (150, 116, 84), .3); s.rect(150, 196, 74, 48, (44, 46, 50), .2); s.rect(156, 202, 62, 30, (120, 190, 230), .8); s.rect(330, 206, 60, 38, (226, 40, 40), .4)
    s.use("VET", (226, 232, 220), .58); s.rect(0, 232, 512, 88, (150, 130, 110), .35); s.rect(0, 0, 512, 22, (255, 252, 240), .95); s.rect(190, 168, 250, 90, (120, 84, 58), .35); s.rect(182, 160, 266, 10, (236, 232, 224), .5); s.rect(300, 120, 54, 40, (40, 42, 46), .2); s.paint(s.text("serif", "Veterinary Clinic", 206, 60, 220, 28), (72, 96, 80), .3); [s.rect(20, 70 + 40 * r, 140, 5, (180, 160, 130), .4) for r in range(4)]; [s.rect(24 + 20 * (i % 7), 44 + 40 * (i // 7), 15, 25, goods(), .45) for i in range(28)]; s.ball(80, 250, 30, 16, (196, 140, 80), .35, 0, .8); s.ball(104, 234, 13, 12, (196, 140, 80), .35, 0, .8)
    s.use("SHOPW", (222, 206, 180), .45); s.rect(0, 250, 512, 70, (130, 92, 64), .3); s.rect(0, 0, 512, 18, (255, 244, 220), .9); [s.rect(20 + 124 * i, 50 + 62 * r, 106, 5, (110, 76, 50), .3) for i in range(4) for r in range(4)]; 
    for i in range(4):
        for r in range(4):
            for j in range(6): q = int(g.integers(20, 40)); s.rect(26 + 124 * i + 17 * j, 50 + 62 * r - q, 13, q, goods(), .4)
    s.use("FOYER", (226, 196, 146), .62); yy, xx = np.mgrid[0:320, 0:512] + .5; s.A[:] *= (.82 + .30 * noise(320, 512, 3, 5, .8, .6, seed=71))[..., None]; s.M[:] = s.A * .6; s.rect(0, 262, 512, 58, (120, 64, 40), .35); s.rect(40, 130, 150, 134, (214, 200, 176), .5); s.rect(66, 168, 98, 96, (44, 32, 28), .1); s.ball(115, 250, 30, 16, (255, 150, 50), .95, 0, .9); s.rect(32, 122, 166, 12, (120, 76, 46), .4)
    for i in range(9): s.rect(300 + 22 * i, 250 - 22 * i, 230, 7, (96, 58, 38), .35); s.line(306 + 22 * i, 250 - 22 * i, 306 + 22 * i, 186 - 22 * i, 3, (40, 32, 30), .15)
    for x in (230, 270): s.ball(x, 110, 9, 14, (255, 226, 160), 1.0, 0, 1)
    s.use("PASTRY", (252, 236, 206), .72)
    for b in (150, 290):
        s.rect(0, b - 140, 512, 10, (255, 244, 220), 1.0); s.rect(0, b, 512, 10, (196, 200, 202), .5)
        for i in range(11): s.ball(30 + 45 * i, b - 20, 20, 18, ((206, 140, 74), (232, 176, 104), (150, 88, 50))[i % 3], .6, .2, .5); s.ball(30 + 45 * i, b - 34, 13, 8, ((196, 40, 60), (250, 240, 220), (240, 190, 80))[(i * 2) % 3], .6, .3, .6)
    for i, (wall, cur, lamp) in enumerate((((240, 204, 150), (246, 228, 196), 1.0), ((186, 190, 196), (222, 222, 220), .22), ((232, 186, 130), (196, 130, 84), .85), ((96, 104, 116), (176, 180, 184), .10), ((246, 214, 160), (240, 232, 214), .95), ((150, 146, 150), (206, 200, 190), .18))):    # flats: lamps on, blinds down, dark
        s.use(f"APT{i}", wall, .62 * lamp + .03); W, H = s.w, s.ht; yy, xx = np.mgrid[0:H, 0:W] + .5; s.rect(0, 196, W, 60, (110, 78, 54), .30 * lamp + .02); glow = np.exp(-((xx - 180) / 70) ** 2 - ((yy - 84) / 60) ** 2); s.paint(glow * .6 * lamp, (255, 220, 156), 1.0); s.rect(0, 0, W, 12, W_, .6 * lamp); s.rect(24, 152, 112, 50, (96, 104, 112), .25 * lamp); s.rect(60, 66, 56, 40, (70, 92, 100), .3 * lamp); s.rect(176, 100, 6, 92, (60, 54, 50), .2); s.paint(fill((H, W), [[(160, 102), (198, 102), (190, 74), (168, 74)]]), (255, 228, 172), 1.0 * lamp)
        if i in (1, 4): y = np.arange(H); k = slice(0, 150 if i == 1 else 88); f = .80 + .2 * ((y[k] % 7) < 5); s.A[k] = np.array(cur) / 255 * f[:, None, None]; s.M[k] = s.A[k] * (.5 * lamp + .03)
        for a, b in ((0, 34), (W - 38, W)) if i in (0, 2, 3, 5) else (): k = (slice(0, H), slice(a, b)); f = .74 + .26 * np.abs(np.sin(np.arange(b - a) / 6.0)); s.A[k] = np.array(cur) / 255 * f[None, :, None]; s.M[k] = s.A[k] * (.45 * lamp + .03)
    for i, (c, e) in enumerate((((60, 70, 82), .03), ((250, 206, 140), .62))):                       # whole windows for the rear walls
        s.use(f"WIN{i}", (238, 238, 234), .03); s.rect(18, 16, 220, 108, c, e); s.rect(18, 134, 220, 106, tuple(int(v * .9) for v in c), e); s.rect(18, 16, 220, 46, (214, 214, 208), .10 + .4 * i); yy, xx = np.mgrid[0:256, 0:256]; k = (np.abs(xx - yy * .5 - 60) < 16) & (s.M[..., 0] < .04) & (xx > 18) & (xx < 238) & (yy > 62) & (yy < 240); s.A[k] += .08
    return np.clip(s.a, .004, 1), normal_from(s.h, 1.4), np.dstack([np.ones((N, N)), s.r, met]), np.clip(s.e, 0, 1)


# ------------------------------------------------------------------------------------------------ brick, facade and ground sheets
def ramp(t, *cols):
    """Blend through sRGB byte colours with t in 0..1."""
    C = np.array(cols, float) / 255; t = np.clip(t, 0, 1) * (len(C) - 1); i = np.minimum(t.astype(int), len(C) - 2); f = (t - i)[..., None]; return C[i] * (1 - f) + C[i + 1] * f


BRICK_TONES = ((142, 66, 42), (174, 84, 52), (196, 102, 63), (212, 120, 77), (226, 142, 95))


def tex_brick():
    """48 courses of the warm orange-red face brick of 1928, lightly blended, with grey-brown joints."""
    g = np.random.default_rng(1928); R, C = 48, 15; y, x = np.mgrid[0:N, 0:N] + .5; r = (y / N * R).astype(int); xs = (x / N * C + (r % 2) * .5) % C; c = xs.astype(int); fx, fy = xs - c, y / N * R - r
    e = np.minimum(np.minimum(fx, 1 - fx) * N / C, np.minimum(fy, 1 - fy) * N / R) - 2.9; j = np.clip(1 - e, 0, 1); r1, r2 = g.random((R, C))[r, c], g.random((R, C))[r, c]; fine, mid, drag = noise(N, N, 3.3, 3.3, .3, 30, seed=1), noise(N, N, 3.3, 3.3, 1.2, .3, seed=2), noise(N, N, 3.3, 19, .6, 6, seed=3)
    a = ramp(.10 + .70 * r1 + .34 * (mid - .5), *BRICK_TONES) * (.84 + .18 * fine + .16 * drag)[..., None]; a[r2 > .94] *= np.array([.74, .70, .72]); a = a * (1 - j[..., None]) + np.array([.50, .44, .39]) * (.8 + .3 * fine)[..., None] * j[..., None]
    h = np.clip(e / 4, 0, 1) * (.70 + .16 * r2) + .18 * drag + .10 * fine; return a, h, .66 + .24 * j + .10 * (fine - .5), np.zeros((N, N))


def facade_band(k, h, hm, wm):
    """albedo, height, roughness, metal for one band of the facade sheet."""
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 100 + 17 * s + len(k) * 7 + ord(k[0])); fine, mid = n(.3, 20, s=1), n(1.2, .4, s=2); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N)); tri = lambda a, t=(1, 1, 1): a[..., None] * np.array(t, float)
    if k == "STUCCO": tr = n(.9, 1.2, 9, 5); a = one * (.93 + .07 * (mid - .3) + .09 * (fine - .5) + .07 * (tr - .5)) * (1 - .06 * np.clip((n(1.4, .2, 3, 6) - .55) * 4, 0, 1)); return tri(a), .4 * fine + .7 * tr, .88 * one, 0                                  # trowelled and painted
    if k == "CAST": a = .92 + .10 * (mid - .5) + .12 * (fine - .5) - .05 * np.clip((n(1.2, .3, 4, 7) - .55) * 4, 0, 1); return tri(a, (1, .985, .95)), .5 * fine + .3 * mid, .84 * one, 0
    if k == "CONCRETE": jt = np.clip(1.6 - np.minimum(x % 341.3, 341.3 - x % 341.3), 0, 1); st = np.clip((noise(h, N, hm * .25, wm * 2, 1.2, .3, seed=9) - .55) * 3, 0, 1); bug = n(0, 14, 60, 6) > .93; a = (.60 + .20 * (mid - .5) + .10 * (fine - .5) - .07 * st) * (1 - .30 * jt) * np.where(bug, .86, 1); return tri(a, (1, .985, .955)), .3 * fine + .3 * mid - .8 * jt, .84 - .08 * mid, 0
    if k == "CLAY": ch, cw = h // 8, 32; r, c = y // ch, x // cw; u, v = (x % cw) / cw, (y % ch) / ch; t = np.random.default_rng(5).random((8, 64))[r, c]; rib = np.sin(math.pi * u) ** .7; a = ramp(.1 + .7 * t + .5 * (mid - .5), (150, 62, 50), (184, 84, 66), (206, 108, 84), (220, 136, 108)) * ((.50 + .50 * rib) * np.where(v > .90, .55, 1) * (.92 + .16 * (fine - .5)))[..., None]; return a, rib + .5 * v - (v > .92), .78 * one, 0                                # barrel tile
    if k == "CORR": p = (x % 32) / 32; rib = np.clip(np.sin(2 * math.pi * p) * 2, -1, 1) * .5 + .5; a = (.78 + .22 * rib) * (.94 + .1 * (mid - .5)); return tri(a), rib, .48 * one, .25
    if k == "WOOD": gr = noise(h, N, hm * 9, wm * .7, 1.0, .5, seed=61); pl = y % 32 < 1.5; a = (.80 + .30 * gr) * np.where(pl, .62, 1) * (.92 + .16 * np.random.default_rng(3).random(6)[np.minimum(y // 32, 5)]); return tri(a, (1, .97, .92)), gr * .5 - pl, .60 * one, 0
    if k == "METAL": return tri(one * (.90 + .12 * mid)), .5 * one, .30 + .18 * mid, .75
    if k == "STEEL": return tri(one * (.90 + .14 * (mid - .3))), .5 + .1 * fine, .46 + .16 * mid, .35
    return tri(.92 + .08 * mid + .04 * (fine - .5)), .5 + .1 * fine, .48 + .12 * mid, 0                # PAINT


def ground_band(k, h, hm, wm):
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 300 + 13 * s + ord(k[0]) + len(k)); fine, mid = n(.25, 30, s=1), n(1.3, .3, s=2); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N)); g = np.random.default_rng(8); tri = lambda a, t=(1, 1, 1): a[..., None] * np.array(t, float)
    if k == "MEMB": d = np.clip((n(1.3, .15, 4, 3) - .55) * 3, 0, 1); lap = np.clip(1 - np.abs(x % 256 - 128) / 2.5, 0, 1); a = .86 - .09 * d * (.6 + .6 * fine) - .10 * lap + .05 * (fine - .5); return tri(a, (.99, 1, .99)), .2 * fine + .5 * lap - .2 * d, .62 + .25 * d, 0
    if k == "LAWN": bl = noise(h, N, hm * 2, wm * .4, .4, 10, seed=33); return ramp(.15 + .5 * bl + .5 * (mid - .3), (48, 74, 30), (78, 110, 46), (112, 140, 62), (146, 156, 84)) * (.80 + .4 * fine)[..., None], bl, .95 * one, 0
    if k == "FLAG": q = np.maximum(np.clip(1 - (np.minimum(x % 192.0, 192 - x % 192.0) - 1.5) / 2, 0, 1) * (x < 2040), np.clip(1 - (np.minimum(y % (h / 2), h / 2 - y % (h / 2)) - 1.5) / 1.5, 0, 1)); a = np.where(n(0, 6, 13, 3) > .96, .84, 1) * (.62 + .10 * (mid - .5) + .14 * (fine - .5)) * (1 - .42 * q); return tri(a, (1, .985, .95)), .4 * fine + .3 * mid - .9 * q, .90 - .06 * mid, 0
    if k == "HEDGE": lf = n(.3, 7, 26, 4); return ramp(.05 + .75 * lf + .35 * (mid - .4), (34, 52, 26), (70, 100, 44), (112, 146, 66), (160, 186, 96)) * (.85 + .3 * fine)[..., None], lf, .92 * one, 0
    if k == "HEXT":                                     # red hexagonal porch tile
        s_ = N / 128; X_, Y_ = x / s_, y / s_ * 1.0; q = []
        for o in (0, .5): cx = np.round(X_ - o) + o; cy = np.round((Y_ - o * 1.732) / 1.732) * 1.732 + o * 1.732; q.append(np.maximum(np.abs(X_ - cx), np.abs(X_ - cx) * .5 + np.abs(Y_ - cy) * .866))
        e = np.minimum(*q); j = np.clip((e - .43) * 16, 0, 1); a = ramp(.5 * mid + .5 * fine, (120, 48, 38), (156, 70, 52), (178, 92, 70)); return a * (1 - j[..., None]) + np.array((.42, .38, .34)) * j[..., None], 1 - j, .5 + .4 * j, 0
    return ramp(.2 + .8 * (fine - .1), (48, 36, 28), (78, 60, 46), (116, 94, 74)), fine, .96 * one, 0       # SOIL


def sheet(mat, fn, ks):
    al, nr, om = np.zeros((N, N, 3)), np.zeros((N, N, 3)), np.ones((N, N, 3)); bands, rows = SHEETS[mat]
    for k, (h, hm, wm, _) in bands.items():
        r = slice(*rows[k]); t = fn(k, h, hm, wm); ht = np.broadcast_to(t[1], (h, N)).astype(float); al[r] = np.clip(t[0], .004, 1); nr[r] = normal_from(ht, ks.get(k, 1.6)); om[r, :, 0] = np.clip(.72 + .5 * blur(ht, 2), .6, 1); om[r, :, 1] = np.clip(t[2], .05, 1); om[r, :, 2] = t[3]
    return al, nr, om


def textures():
    """Material -> (albedo, normal, ORM[, emission]); the cutouts are (RGBA albedo, emission). Every sheet is 2048 x 2048."""
    a, h, r, m = tex_brick(); brick = (np.clip(a, .004, 1), normal_from(h, 2.6), np.dstack([np.clip(.68 + .42 * blur(h, 2), .6, 1), np.clip(r, .05, 1), m]))
    return {"HJ_Brick": brick, "HJ_Facade": sheet("HJ_Facade", facade_band, {"PAINT": .4, "STEEL": .5, "METAL": .4, "CORR": 2.4, "CLAY": 3.0}), "HJ_RoofGround": sheet("HJ_RoofGround", ground_band, {"HEDGE": 2.6, "LAWN": 2.0}), "HJ_Interior": tex_interior(), "HJ_Signage": tex_signage(), "HJ_DecalCutouts": tex_cutouts()}


# ------------------------------------------------------------------------------------------------ Blender: materials, objects, export
def load_img(tmp, name, a, data):
    """Write the PNG to disk, load it, reload it from disk, then pack: generated buffers can embed black in 5.3."""
    p = tmp / f"{name}.png"; write_png(p, a); im = bpy.data.images.load(str(p)); im.name = name; im.colorspace_settings.name = "Non-Color" if data else "sRGB"; im.reload(); im.pack(); return im


GLASS = {"HJ_GlassClear": ((.050, .060, .062), .22, .05), "HJ_GlassTint": ((.030, .038, .046), .48, .06)}
CUTOUT, CUTOFF = "HJ_DecalCutouts", .45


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
        if emi is not None: L(node(load_img(tmp, name + "_emission", emi, False)).outputs["Color"], bs.inputs["Emission Color"]); bs.inputs["Emission Strength"].default_value = {"HJ_Signage": 1.5, "HJ_Interior": 1.1}.get(name, 1.3)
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
    root = bpy.data.objects.new("HawJam22nd_Markers", None); sc.objects.link(root)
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
OBJECTS = ("HawJam_Jam", "HawJam_SantaBarbara", "HawJam_Caldwell", "HawJam_SevenEleven", "HawJam_Signage", "HawJam_Interior", "HawJam_Site")
KINDS = {"BOX_": 90, "FLOOR_": 50, "PROP_": 50, "POLE_": 8}                                        # least number of each marker kind
# What to cut out of the old city shell: each rectangle holds one old building and nothing of its neighbours. (x, z, width, depth)
SHELL_CUTS = {IDS["jam"]: (-1646.8, -217.6, 61.2, 46.8), IDS["sb"]: (-1741.7, -150.5, 28.5, 26.8), IDS["cal"]: (-1698.2, -151.0, 29.7, 23.7), IDS["sev"]: (-1840.6, -161.3, 25.9, 24.4)}


def check_geometry():
    """Everything that can be proved without Blender. Returns the triangle count."""
    tris, stats, mats = 0, {}, {}; lo, hi = np.full(3, 1e9), np.full(3, -1e9)
    for m, regs in (("HJ_Interior", IREG), ("HJ_Signage", SREG), ("HJ_DecalCutouts", CREG)):         # pictures must not overlap each other
        seen = np.zeros((N // 16, N // 16), int)
        for n, (x, y, w, h) in regs.items(): assert not any(q % 16 for q in (x, y, w, h)) and x + w <= N and y + h <= (SW_Y if m == "HJ_Signage" else N) and (m != "HJ_Interior" or y >= 512), n; seen[y // 16:(y + h) // 16, x // 16:(x + w) // 16] += 1
        assert seen.max() == 1, f"{m} pictures overlap"
    for (o, m), b in BUCKETS.items():
        v = np.array(b.v); assert np.isfinite(v).all() and np.isfinite(np.array(b.uv)).all(), (o, m); assert len(b.v) == len(b.uv) == len(b.c) and len(b.f) == len(b.s), (o, m)
        t = sum(len(f) - 2 for f in b.f); tris += t; stats[o] = stats.get(o, 0) + t; mats[m] = mats.get(m, 0) + t; lo, hi = np.minimum(lo, v.min(0)), np.maximum(hi, v.max(0)); assert min(np.linalg.norm(normal([v[i] for i in f])) for f in b.f) > 1e-7, (o, m, "degenerate face")
        if m != "HJ_Brick": vv = np.array(b.uv)[:, 1]; assert vv.min() >= 0 and vv.max() <= 1, (o, m, "v leaves the sheet")
    print("foundations", {k: f"grade {dem_min(RINGS[k]):.2f} -> {v:.2f}" for k, v in YS.items()}); print("triangles", stats, "total", tris); print("by material", mats)
    kinds = {k: sum(m[0].startswith(k) for m in MARK) for k in KINDS}; print("markers", len(MARK), kinds); print("bounds", lo.round(3), hi.round(3)); print("suggested shell_cuts (x, z, width, depth):"); [print(f"  {k}: {v}") for k, v in SHELL_CUTS.items()]
    assert set(stats) == set(OBJECTS) and set(mats) == set(MATS), (stats, mats); check_bounds(lo, hi); assert MIN_TRIS <= tris <= MAX_TRIS, f"{tris} triangles"; assert sum(kinds.values()) == len(MARK) and all(kinds[k] >= v for k, v in KINDS.items()), kinds; check_foundations(); check_markers(); check_shell_cuts(); return tris


def check_bounds(lo, hi):
    """Walls stay on the surveys; only awnings, ramps, eaves and sidewalk furniture may reach past them."""
    for got, a, b, what in ((lo[0], B7[0] - 2.2, B7[0], "west"), (hi[0], BJ[1], BJ[1] + 1.6, "east"), (lo[2], BJ[2] - .10, BJ[2], "north"), (hi[2], BB[3], BB[3] + .45, "south"), (lo[1], YS["sev"] - .01, YS["sev"] + .01, "foundation"), (hi[1], B_APEX, C_ROOF + 3.3, "top")): assert a - .01 <= got <= b + .01, f"{what}: {got:.3f} outside {a:.3f} .. {b:.3f}"


def check_foundations():
    """Each skirt reaches 1.20 m under its own lowest grade, really exists in the mesh, and no terrain breaks through a floor."""
    obj = {"jam": "HawJam_Jam", "sb": "HawJam_SantaBarbara", "cal": "HawJam_Caldwell", "sev": "HawJam_SevenEleven"}
    for k, R in RINGS.items(): got = min(v[1] for v in BUCKETS[(obj[k], "HJ_Facade")].v); assert dem_min(R) - got >= 1.20, f"{k}: foundation only {dem_min(R) - got:.2f} m below grade"
    inside = lambda x, z, R: sum(((a[1] > z) != (b[1] > z)) and x < (b[0] - a[0]) * (z - a[1]) / (b[1] - a[1]) + a[0] for a, b in zip(R, R[1:] + R[:1])) % 2 == 1
    for x0, x1, f in ((JS.xz(.3)[0], JS.xz(11.2)[0], JW), (JS.xz(11.2)[0], JS.xz(25.4)[0], JM), (JS.xz(25.4)[0], XE, JC)): assert max(dem(x, z) for x in np.linspace(x0, x1, 20) for z in np.linspace(DEPTH_Z, ZS, 9)) < f - .01, "terrain breaks through a Jam floor"
    assert max(dem(x, z) for x in np.arange(B7[0], B7[1], .5) for z in np.arange(B7[2], B7[3], .5) if inside(x, z, R7)) < F7 - .01, "terrain breaks through the 7-Eleven floor"


def check_markers():
    """Every collider is a right-handed, unsheared box with real size, and every way in is level and clear."""
    for n, p, R, s in MARK: assert np.allclose(R.T @ R, np.eye(3), atol=1e-6) and np.linalg.det(R) > .999 and min(s) > .01, n

    def ground(x, z, f):
        best = walk(x, z) if f is None else -1e9        # highest walkable surface below head height
        for n, p, R, s in MARK:
            if n.startswith("FLOOR"):
                up = R[:, 1]; q = V(x, last + .8, z); y = q[1] - ((q - np.array(p)) @ up - s[1] / 2) / up[1]; l = np.abs(R.T @ (V(x, y, z) - np.array(p))) - np.array(s) / 2
                if y < last + .5 and max(l) < 1e-3: best = max(best, y)
        return best
    hits = lambda x, y, z, r, kinds: [n for n, p, R, s in MARK if n.startswith(kinds) and (lambda l: l[0] < r and l[1] < .6 and l[2] < r)(np.abs(R.T @ (V(x, y + 1.0, z) - np.array(p))) - np.array(s) / 2)]
    for name, f, way in DOORS:                          # a walker 1.7 m tall follows each way in from the street
        x, z = way[0]; last = dem(x, z) + (.055 if name == "7-Eleven" else WALK)
        for a, b in zip(way, way[1:]):
            for t in np.linspace(0, 1, 70)[1:]:
                x, z = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t; y = ground(x, z, 1); y = y if y > -1e8 else dem(x, z) + (.055 if name == "7-Eleven" else WALK); assert abs(y - last) < .13, f"{name}: step of {y - last:.3f} m at ({x:.2f}, {z:.2f})"; last = y; h = hits(x, y, z, .25, ("BOX_", "PROP_")); assert not h, f"{[(k, *m[1:2], m[3]) for k in h for m in MARK if m[0] == k]} blocks {name} at ({x:.2f}, {z:.2f})"
        assert abs(last - f) < .03, f"{name}: ends {last - f:+.3f} m off the floor"
    for a, b, z, what in ((BJ[0] + 2, BJ[1] - .2, -169.55, "north walk"), (BB[0], BC[1], -152.25, "south walk")):                                                                     # both Hawthorne sidewalks stay open from end to end
        for x in np.arange(a, b, .2): h = hits(x, walk(x, z), z, .28, ("BOX_", "PROP_", "POLE_")); assert not h, f"{h} blocks the {what} at x {x:.1f}"
    print(f"{len(DOORS)} entrances walked, both Hawthorne sidewalks clear")


def check_shell_cuts():
    """Each suggested rectangle covers its own survey footprint and keeps clear of every other surveyed building, and of the other three."""
    for k, R in RINGS.items():
        x, z, w, d = SHELL_CUTS[IDS[k]]; assert all(x < a < x + w and z < b < z + d for a, b in R), k
        for o, ring in OTHERS + [(IDS[j], q + q[:1]) for j, q in RINGS.items() if j != k]: assert not any(x < a + (c - a) * t < x + w and z < b + (e - b) * t < z + d for (a, b), (c, e) in zip(ring, ring[1:]) for t in np.linspace(0, 1, 41)), f"shell_cut {k} reaches {o}"


def verify_glb(path):
    data = path.read_bytes(); n = struct.unpack_from("<I", data, 12)[0]; g = json.loads(data[20:20 + n]); blob = data[28 + n:]; tris, lo, hi = 0, np.full(3, 1e9), np.full(3, -1e9); names = {q["name"]: q for q in g["nodes"]}
    for q in (*OBJECTS, "HawJam22nd_Markers"): assert q in names, f"missing node {q}"
    for q in OBJECTS: assert not any(k in names[q] for k in ("translation", "rotation", "scale", "matrix")), f"{q} is not at the origin"
    kids = [g["nodes"][i]["name"] for i in names["HawJam22nd_Markers"]["children"]]; assert len(kids) == len(MARK) and all(sum(k.startswith(p) for k in kids) >= v for p, v in KINDS.items())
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
    for k in ("HJ_Interior", "HJ_Signage", CUTOUT): assert "emissiveTexture" in mats[k], k
    alpha = g["textures"][mats[CUTOUT]["pbrMetallicRoughness"]["baseColorTexture"]["index"]]["source"]; assert len(g["images"]) == 19, len(g["images"]); tmp = Path(tempfile.mkdtemp(prefix="hawjam_verify_"))
    try:
        for i, im in enumerate(g["images"]):
            bv = g["bufferViews"][im["bufferView"]]; raw = blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]; assert raw[:8] == b"\x89PNG\r\n\x1a\n", im.get("name"); assert i != alpha or raw[25] == 6, "the cutout sheet lost its alpha"
            p = tmp / f"{i}.png"; p.write_bytes(raw); q = bpy.data.images.load(str(p)); q.colorspace_settings.name = "Non-Color"; a = np.empty(len(q.pixels), np.float32); q.pixels.foreach_get(a); a = a.reshape(-1, q.channels)[:, :3]
            print(f"  PNG {im.get('name', i):<28} {q.size[0]}x{q.size[1]}  max {a.max() * 255:.0f}  mean {a.mean() * 255:.0f}  {len(raw) / 1e6:.2f} MB"); assert tuple(q.size) == (N, N) and a.max() > .5 and a.std() > .005, f"{im.get('name')} is black, flat or the wrong size"; bpy.data.images.remove(q)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    print(f"RESULT {path.name}: {tris} tris, {len(mats)} materials, {len(g['images'])} PNGs, {len(kids)} markers, {len(data) / 1e6:.1f} MB, bounds {lo.round(2)} .. {hi.round(2)}")


# ------------------------------------------------------------------------------------------------ inspection sheet
VIEWS = [("jam_hawthorne_front", (-1590.0, JC + 2.6, -151.0), (-1600.5, JC + 2.3, -172.0), 23, 1.0), ("santa_barbara_caldwell", (-1702.5, BF[0] + 4.5, -163.0), (-1719.5, BF[0] + 4.4, -138.5), 24, 1.0),      # name, eye, target, lens, daylight
         ("dusk_seven_eleven", (-1811.0, F7 + 1.8, -170.5), (-1821.0, F7 + 2.6, -158.0), 25, .10), ("dusk_jam_corner", (-1579.5, JC + 1.8, -161.5), (-1591.5, JC + 2.4, -172.5), 22, .10)]


def studio_ground():
    """Streets, sidewalks and lots for the render only: quads draped on the DEM."""
    out = []; cut = lambda a, b, n: np.linspace(a, b, n + 1)
    drape = lambda name, xs, zs, lift: out.extend((name, [(x, dem(x, z) + lift, z) for x, z in ((a, d), (b, d), (b, c), (a, c))]) for a, b in zip(xs, xs[1:]) for c, d in zip(zs, zs[1:]))
    drape("Yard", cut(-1880, -1540, 68), cut(-260, -70, 38), 0); drape("Street", cut(-1880, -1540, 68), cut(KERB, -153.7, 4), .05); drape("Street", cut(-1880, -1812, 14), cut(-181.0, -164.0, 5), .055); drape("Street", cut(-1582.5, -1572.0, 3), cut(-250, KERB, 18), .05); drape("Street", cut(-1711.0, -1702.6, 2), cut(-153.7, -80, 14), .05); drape("Street", cut(-1808, -1772, 8), cut(-181, KERB, 4), .05); drape("Street", cut(-1645.5, -1618.3, 6), cut(-185.9, -171.3, 4), .045)
    for xs, zs in ((cut(-1660, -1582.5, 20), cut(-171.5, KERB, 2)), (cut(-1584.9 - 1.1, -1582.5, 2), cut(-215, -171.5, 10)), (cut(-1745, -1711, 10), cut(-153.7, -150.0, 2)), (cut(-1713.6, -1711, 1), cut(-150.0, -90, 14)), (cut(-1702.6, -1640, 18), cut(-153.7, -150.5, 2)), (cut(-1702.6, -1700.2, 1), cut(-150.5, -90, 14)), (cut(-1834, -1808, 8), cut(-164.0, -155.0, 4))): drape("Sidewalk", xs, zs, WALK - .012)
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
    bpy.ops.wm.read_factory_settings(use_empty=True); build(); tmp = Path(tempfile.mkdtemp(prefix="hawjam_tex_"))
    try:
        to_objects(make_materials(tmp, textures())); OUT.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", export_yup=True, export_apply=False, export_image_format="AUTO", export_tangents=True, export_vertex_color="ACTIVE", export_all_vertex_colors=False, export_animations=False, export_cameras=False, export_lights=False)
        patch_glb(OUT); verify_glb(OUT)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    if RENDER: render_sheet(RENDER)


if __name__ == "__main__":
    main()
