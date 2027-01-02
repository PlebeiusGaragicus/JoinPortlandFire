#!/usr/bin/env python3
"""
V16  BOLLYWOOD THEATER & THE 30TH-31ST SE DIVISION BLOCK HERO  (3010 SE Division St, 1S1E12BA-6000-B1, and three buildings across the street)
-------------------------------------------------------------------------------------------------------------------------------------------
Blender --background --python scripts/build_v16_hero_div_bollywood_block.py [-- --render /tmp/v16_hero_div_bollywood_block_sheet] [--out x.glb]
python3 scripts/build_v16_hero_div_bollywood_block.py --dry-run [--textures DIR]     geometry, budget, bounds, texture checks; no Blender

Sources (looked at, not invented):
  data/buildings.geojson            the four surveyed footprints; lidar heights where the survey has them (6000, 10000, 10300)
  godot_sim/data/sim_runtime.json   the DEM every foundation, floor and prop stands on
  telfordbrownstudio.com            "D-Street Village", architects of the 2013 conversion of the old Nature's Northwest grocery; Josh Partee's
                                    square-on day and night elevations of Bollywood Theater (every height and width of that front is scaled
                                    off them), the D STREET blade sign, the yellow window surrounds, the 31st Ave corner
  greenlighthousing.com             the same block: 3050 entry, blade sign from below
  Wikimedia Commons, Nov 2020 to October 2026, "Another Believer", some fifty geotagged street photographs of this block: timber pergola,
                                    marigold garlands, rust-steel trellises, MARKET and RESTAURANT doors, west windows; Esan Thai (3003), Rudy's
                                    Barbershop (3015), PDX Sliders / Kanji / Urban Waxx under the apartments (3105)
  reliableapts.com                  Reliable Apartments (3105), dusk photograph from SE 31st, and its courtyard
  wanderlog.com listing photograph  the real dining room: red steel, plank-front counter, tin lamps, banners, MARKET shelves, mango-tin cutlery
  PortlandMaps Winter/Summer 2024   every roof: units, skylights, courts, the five-bay pergola, 3105's twelve roof plates and courtyard

The block is shown as it stood in spring 2025, the theater's last weeks (Wikipedia: closed 19 April 2025). Where the brief and the evidence
disagree, the evidence wins: the theater is a white, single-storey stucco hall set back behind a garden patio, and only the grey and cream
halves of the former grocery to its east have two storeys; its patio had picnic tables under a timber pergola; 1S1E01CD-10800-B1 is 3105, not
3045-3055, SE Division; 1S1E01CD-10000-B1 has two storeys, whatever its record says.
Interpretation: the six film posters (invented titles), two bistro sets asked for in the brief, rear elevations, the spacing of the west
windows on SE 30th, window rhythm away from the streets, and the rooms behind every shop front but the theater's.

Geometry is authored in Godot world metres (x east, y up, z south) and exported 1:1, so the GLB mounts at Vector3.ZERO.
Collider volumes travel as empties under DivBollywood_Markers (BOX_, FLOOR_, PROP_, POLE_; scale = size; a POLE_ stands on its foot).
Nothing is placed on the roadway. Shell cuts, Rect2(x, z, width, depth), south and north of Division apart: see SHELL_CUTS.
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
    if _py and "DIVBOLLY_REEXEC" not in os.environ:
        os.execve(str(_py[-1]), [str(_py[-1]), *sys.argv], {**os.environ, "DIVBOLLY_REEXEC": "1"})
    sys.exit("numpy is required: run inside Blender, or use any python3 that has numpy")

try:
    import bpy
    from mathutils import Matrix, Vector
except ImportError:                                     # --dry-run
    bpy = None

ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]


def arg(flag, default=None):
    return Path(ARGS[ARGS.index(flag) + 1]) if flag in ARGS else default


ROOT = Path(__file__).resolve().parent.parent
OUT = arg("--out", ROOT / "godot_sim" / "assets_v4" / "v16_hero_div_bollywood_block.glb").resolve()
RENDER = arg("--render")
IDS = {"theater": "1S1E12BA-6000-B1", "thai": "1S1E01CD-10000-B1", "barber": "1S1E01CD-10300-B1", "lofts": "1S1E01CD-10800-B1"}
SHELL_CUTS = {"south": (-950.6, 656.7, 62.2, 31.5), "north_west": (-960.0, 620.5, 24.3, 18.4), "north_east": (-879.1, 610.3, 32.2, 29.0)}
ROAD_Z = (643.99, 651.9)                                # between the kerbs, pbot_curbs: nothing of this asset may stand here
MIN_TRIS, MAX_TRIS = 14000, 17500
N = 2048                                                # every texture is N x N
RNG = random.Random(3010)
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


class LocalProjection:
    """geo_utils.LocalProjection, returning Godot x and z."""
    def __init__(s, lat0=45.510639853548, lon0=-122.62234398286):
        r = math.radians(lat0); s.lat0, s.lon0 = lat0, lon0
        s.k_lat = 111132.92 - 559.82 * math.cos(2 * r) + 1.175 * math.cos(4 * r); s.k_lon = 111412.84 * math.cos(r) - 93.5 * math.cos(3 * r)

    def xz(s, lon, lat):
        return (lon - s.lon0) * s.k_lon, -(lat - s.lat0) * s.k_lat


PROJ = LocalProjection()
def surveyed():
    """Footprint rings of the four buildings, straight from the survey."""
    F = {f["properties"]["BLDG_ID"]: f for f in json.loads((ROOT / "data/buildings.geojson").read_text())["features"] if f["properties"]["BLDG_ID"] in IDS.values()}
    R = {k: np.array([PROJ.xz(*c[:2]) for c in F[i]["geometry"]["coordinates"][0][:-1]]) for k, i in IDS.items()}
    assert {k: len(r) for k, r in R.items()} == {"theater": 8, "thai": 12, "barber": 4, "lofts": 10}, "a survey polygon changed"
    return R


SURVEY = surveyed()
_edge = [(a + (b - a) * t) for R in SURVEY.values() for a, b in zip(R, np.roll(R, -1, 0)) for t in np.linspace(0, 1, 21)]
DEM_MIN = min(dem(*p) for p in _edge)
Y_SKIRT = DEM_MIN - 1.20                                # one foundation depth for the block: at least 1.2 m below the lowest grade, more uphill
WALK = .26                                              # pbot_sidewalks_v4 lies this far above the DEM
walk = lambda x, z: dem(x, z) + WALK
A_ = SURVEY["theater"]
NE, NW_, NOTCH, HALL_NW, HALL_SW, SE_, SE_IN, E_S = (tuple(map(float, p)) for p in A_)      # as surveyed: clockwise from 31st Ave
HX0, HX1, HZ0, HZ1 = HALL_NW[0], NOTCH[0], NOTCH[1], HALL_SW[1]                             # the theater hall
X_SEAM = -910.0                                         # grey half | cream half, from the ortho's parapet
ROOM_D = 6.9                                            # how deep the dining room is built; the terrain climbs behind it
P_Y = max(dem(x, z) for x in np.linspace(HX0, HX1, 9) for z in np.linspace(659, 667.4, 5)) + .07                     # patio slab
F_H = max(dem(x, z) for x in np.linspace(HX0, HX1, 9) for z in np.linspace(667.4, 667.4 + ROOM_D + .1, 9)) + .03     # dining room floor
Y_HALL = P_Y + 5.80                                     # Partee's night elevation: 18.06 m of wall at 72.6 px/m
Y_GREY, Y_CREAM = 49.20, 48.95                          # village elevation; lidar: 6.7 m mean over all roofs, 9.06 m at the tallest unit


def srgb(r, g, b, k=1.0):
    f = lambda c: ((c / 255.0) / 12.92 if c <= 10.31 else ((c / 255.0 + 0.055) / 1.055) ** 2.4) * k
    return (f(r), f(g), f(b), 1.0)


WHITE = (1.0, 1.0, 1.0, 1.0)
BLACK, STEEL, GREYST, GALV = srgb(30, 31, 34), srgb(52, 55, 58), srgb(98, 102, 104), srgb(176, 180, 184)
ALU, CHROME, OFFWHITE, RUBBER = srgb(196, 200, 200), srgb(226, 230, 234), srgb(232, 230, 224), srgb(24, 24, 26)
HALLW, PILAST, COPING = srgb(226, 221, 208), srgb(158, 172, 202), srgb(206, 206, 202)
SLATE, SLATE2, FOG, YELLOW, CREAM, NAVY = srgb(104, 105, 116), srgb(88, 90, 101), srgb(166, 174, 188), srgb(238, 184, 40), srgb(236, 226, 204), srgb(76, 100, 128)
RUST, CEDAR, FIR, OAK, TABLE, REDST = srgb(104, 62, 46), srgb(168, 96, 60), srgb(176, 112, 70), srgb(176, 120, 72), srgb(96, 54, 44), srgb(128, 44, 42)
CONCR, OLIVE, PALE, TAUPE, WEATHER, LAPG = srgb(140, 144, 136), srgb(60, 56, 47), srgb(178, 194, 198), srgb(186, 172, 150), srgb(176, 142, 114), srgb(112, 104, 102)
TEAL, ORANGE, MARI = srgb(40, 142, 150), srgb(224, 92, 48), srgb(244, 160, 32)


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
STUCCO_M = 6.0                                          # the stucco sheet tiles every 6 m
# Trim bands run the full width and repeat along u. name: (pixel rows, metres tall, metres wide, repeats upwards)
TBANDS = {"CEDAR": (704, 3.84, 7.68, True), "LAP": (384, 2.5, 6.4, True), "CORR": (256, 1.0, 8.0, True), "STEEL": (96, .30, 8.0, False), "METAL": (96, .30, 8.0, False), "PAINT": (96, .30, 8.0, False),
          "WOOD": (128, .40, 6.4, False), "PLINTH": (160, .60, 7.68, False), "LOUVER": (128, .60, 9.6, False)}
GBANDS = {"CONC": (576, 3.0, 6.0, True), "ROOFW": (448, 4.4, 20.0, True), "ROOFG": (448, 4.4, 20.0, True), "LEAF": (320, 1.6, 10.24, True), "MULCH": (256, 2.0, 16.0, True)}
IBANDS = {"FLOOR": (192, 3.0, 32.0, True), "CEIL": (160, 2.4, 30.7, True), "PLASTER": (64, 3.0, 24.0, False), "PLANK": (96, 1.0, 21.3, False)}


def _rows(bands, total):
    y, out = 0, {}
    for k, b in bands.items():
        out[k] = (y, y + b[0]); y += b[0]
    assert y == total, y
    return out


SHEETS = {"DB_TrimMetal": (TBANDS, _rows(TBANDS, N)), "DB_RoofGround": (GBANDS, _rows(GBANDS, N)), "DB_Interior": (IBANDS, _rows(IBANDS, 512))}
BAND_OF = {k: m for m, (b, _) in SHEETS.items() for k in b}
# Picture regions in pixels (x, y, w, h), y down. Interior pictures start below the interior bands.
IREG = {"BAZAAR": (0, 512, 2048, 512), "POSTERS": (0, 1024, 1152, 288), "MARKET": (1152, 1024, 896, 288), "YOGURT": (0, 1312, 512, 288), "TACOS": (512, 1312, 512, 288), "TAPROOM": (1024, 1312, 512, 288), "BARBER": (1536, 1312, 512, 288),
        "THAI": (0, 1600, 512, 288), "SLIDERS": (512, 1600, 512, 288), "KANJI": (1024, 1600, 512, 288), "LOFT": (1536, 1600, 512, 288), "OFFICE": (0, 1888, 512, 160), "BUNTING": (512, 1888, 1024, 160), "RUG": (1536, 1888, 512, 160)}
SREG = {"T_D": (0, 0, 256, 232), "T_S": (256, 0, 256, 168), "T_T": (512, 0, 256, 168), "T_R": (768, 0, 256, 168), "T_E": (1024, 0, 256, 168), "VILLAGE": (1280, 0, 384, 264), "N3010": (1664, 0, 256, 96), "N3050": (1664, 96, 256, 96), "N3111": (1664, 192, 256, 72),
        "EBBLADE": (0, 264, 256, 288), "EBSTRIP": (256, 264, 384, 112), "CHURCHGATE": (256, 376, 384, 112), "TACOSIGN": (640, 264, 288, 288), "IMPERIAL": (928, 264, 288, 320), "IMPWIN": (1216, 264, 512, 256), "BEAR": (1728, 264, 192, 192),
        "RUDYS": (0, 584, 832, 352), "ESAN": (832, 584, 288, 288), "ESANNEON": (1120, 584, 256, 256), "SLIDER": (1376, 520, 352, 352), "KANJISIGN": (0, 936, 704, 200), "WAXX": (704, 936, 352, 168), "MENU": (1056, 936, 256, 384),
        "AFRAME": (1312, 936, 256, 384), "RUDYA": (1568, 936, 256, 384), "SPECIALS": (1824, 936, 224, 320), "DIAMOND": (1728, 456, 128, 128), "TIN": (1856, 456, 192, 128), "CUTS": (1728, 584, 320, 32)}
SWATCH = {n: i for i, n in enumerate(["white", "warm", "black", "ice", "amber", "red", "cream", "neon", "green", "blue", "orange", "gold", "skyblue", "lamp", "sage", "mustard", "oxide"])}
SW_Y = 1936                                             # row of flat glowing swatches, 64 px each
REGIONS = {**{k: ("DB_Interior", r) for k, r in IREG.items()}, **{k: ("DB_Signage", r) for k, r in SREG.items()}}
MATS = ("DB_Stucco", "DB_TrimMetal", "DB_RoofGround", "DB_Interior", "DB_Signage", "DB_GlassClear", "DB_GlassRoof")
# ------------------------------------------------------------------------------------------------ mesh buckets
BUCKETS, OBJ = {}, "DivBollywood_Theater"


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
    if name == "STUCCO":                                # one sheet runs on across every wall: v is world height
        uv = np.array([(p @ s / STUCCO_M, p @ t_ax / STUCCO_M) for p in pts]); emit("DB_Stucco", pts, uv - np.floor(uv.min(0)), cols); return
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
    emit("DB_Signage", pts, [((SWATCH[sw] * 64 + 32) / N, 1 - (SW_Y + 32) / N)] * len(pts), col, faces, smooth)


def glass(pts, out, mat="DB_GlassClear"):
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


def slope_slab(A, B, width, t=.30, kind="FLOOR"):
    """Collider slab whose top face runs from A to B (centre line), level across."""
    A, B = V(*A), V(*B); f = unit(B - A); s = unit(np.cross(UP, f)); up = np.cross(f, s)
    mark(kind, (A + B) / 2 - up * t / 2, np.c_[s, up, np.cross(s, up)], (width, t, float(np.linalg.norm(B - A))))


# ------------------------------------------------------------------------------------------------ shared building parts
def inside(P, x, z):
    c = False
    for (a, b), (d, e) in zip(P, np.roll(P, -1, 0)):
        if (b > z) != (e > z) and x < a + (z - b) * (d - a) / (e - b): c = not c
    return c


def xwall(p0, p1):
    return Wall(tuple(map(float, p0)), tuple(map(float, p1)))


def low(w):
    return min(dem(*w.xz(w.L * t)) for t in np.linspace(0, 1, 13)) - .25


def skirt(w, cuts=()):
    """Concrete foundation: buried to Y_SKIRT, its visible edge following the ground."""
    T("PLINTH", w.r(0, w.L, Y_SKIRT, low(w) + .01, -.004), mul(WHITE, .85), w.n); g = lambda u: dem(*w.xz(u)) + .36; us = sorted({0.0, w.L} | {w.L * i / max(1, round(w.L / 9)) for i in range(max(1, round(w.L / 9)))} | {float(c) for q in cuts for c in q}); d = .025
    for a, b in zip(us, us[1:]):
        if b - a < .02 or any(q[0] - .01 <= a and b <= q[1] + .01 for q in cuts): continue
        T("PLINTH", [w.p(a, low(w) - .3, d), w.p(b, low(w) - .3, d), w.p(b, g(b), d), w.p(a, g(a), d)], WHITE, w.n); T("PLINTH", [w.p(a, g(a), d), w.p(b, g(b), d), w.p(b, g(b), 0), w.p(a, g(a), 0)], mul(WHITE, 1.2), UP, w.u)


def bar(w, u0, u1, v0, v1, upright, col, d0=-.15, d1=-.05, hide="", mat="STEEL"):
    """Glazing bar. hide: faces against the wall (l r t b), left out."""
    w.q(mat, u0, u1, v0, v1, d1, col)
    for k, pts, o in ((("l", [(u0, v0), (u0, v1)], -w.u), ("r", [(u1, v0), (u1, v1)], w.u)) if upright else (("t", [(u0, v1), (u1, v1)], UP), ("b", [(u0, v0), (u1, v0)], -UP))):
        if k not in hide: (a, b), (c, d) = pts; T(mat, [w.p(a, b, d0), w.p(c, d, d0), w.p(c, d, d1), w.p(a, b, d1)], mul(col, .85), o, None if upright else w.u)


def glazing(w, h, cols=2, rows=(), col=BLACK, t=.06, thin=.03, d=-.05, pane=True, deep=False):
    """Frame, mullions and transoms filling an opening. rows: heights of the transoms. Bars are flat unless deep: the glass sits 5 cm behind them."""
    u0, u1, v0, v1 = h
    bar(w, u0, u1, v0, v0 + t, False, col, d - .10, d, "b" if deep else "bt"); bar(w, u0, u1, v1 - t, v1, False, col, d - .10, d, "t" if deep else "bt")
    bar(w, u0, u0 + t, v0 + t, v1 - t, True, col, d - .10, d, "l" if deep else "lr"); bar(w, u1 - t, u1, v0 + t, v1 - t, True, col, d - .10, d, "r" if deep else "lr")
    for i in range(1, cols): u = u0 + (u1 - u0) * i / cols; w.q("STEEL", u - thin, u + thin, v0 + t, v1 - t, d - .01, col)
    for v in rows: w.q("STEEL", u0 + t, u1 - t, v - thin, v + thin, d - .015, col)
    if pane: glass(w.r(u0 + t, u1 - t, v0 + t, v1 - t, d - .05), w.n)


def backdrop(w, h, pic, back, sub=(0, 0, 1, 1), d=None, over=0.0):
    """Picture of a room behind an opening, larger than the opening, so that no daylight shows past its edges from the side."""
    global _LAYER
    _LAYER = (_LAYER + 1) % 7; e = back * 1.5; S(pic, w.r(max(.12, h[0] - e), min(w.L - .12 + over, h[1] + e), h[2] - back * .4, h[3] + back * .7, -(d or back) - .012 * _LAYER), sub=sub)


_LAYER = 0


def niche(w, h, back, col=CREAM):
    """Side walls, floor and ceiling between an opening and the picture behind it."""
    a, b, c, e = h; z = -.12
    for u, o in ((a, w.u), (b, -w.u)): T("PLASTER", [w.p(u, c, z), w.p(u, c, -back), w.p(u, e, -back), w.p(u, e, z)], col, o)
    for nm, v, o in (("FLOOR", c, UP), ("CEIL", e, -UP)): T(nm, [w.p(a, v, z), w.p(b, v, z), w.p(b, v, -back), w.p(a, v, -back)], WHITE, o, w.u)


def sash(w, h, cols=2, rows=(), col=BLACK, pic=None, sub=(0, 0, 1, 1), wallm="STUCCO", wallc=WHITE, back=.55, depth=.12, thin=.03):
    """A whole window: reveal, frame, glass and, when asked, a picture of the room behind it."""
    w.reveal(wallm, h, depth, wallc); glazing(w, h, cols, rows, col, thin=thin, d=-.05)
    if pic: backdrop(w, h, pic, back, sub)


def far_window(w, h, pic, sub, col=STEEL):
    """A window only seen from the air or from across a yard: frame and lit room as two flat panels."""
    w.q("STEEL", *h, .012, col); u0, u1, v0, v1 = h; m = (u0 + u1) / 2
    S(pic, w.r(u0 + .07, u1 - .07, v0 + .07, v1 - .07, .02), sub=sub); w.q("STEEL", m - .025, m + .025, v0 + .07, v1 - .07, .026, col)


def clear_floor(w, u0, u1, depth, want):
    """Floor height that stays above the terrain the game still draws inside the walls."""
    return max([want] + [dem(*w.xz(u, -d)) + .03 for u in np.linspace(u0, u1, 7) for d in np.linspace(0, depth, 7)])


def shop(w, u0, u1, f, top, pic, sub=(0, 0, 1, 1), depth=3.6, col=CREAM, lamps=2, corner=False):
    """Lit room behind a shop front: floor, ceiling, side walls, picture wall, pendant strip. corner: the left side is glass too."""
    f = clear_floor(w, u0, u1, depth, f); z = -depth; S(pic, w.r(u0, u1, f, top, z), sub=sub)
    for nm, v, o in (("FLOOR", f, UP), ("CEIL", top, -UP)): T(nm, [w.p(u0, v, -.06), w.p(u1, v, -.06), w.p(u1, v, z), w.p(u0, v, z)], WHITE, o, w.u)
    for u, o in ((u0, w.u), (u1, -w.u))[corner:]: T("PLASTER", [w.p(u, f, -.06), w.p(u, f, z), w.p(u, top, z), w.p(u, top, -.06)], col, o)
    for i in range(lamps):
        u = u0 + (u1 - u0) * (i + .5) / lamps; tube("PAINT", w.p(u, top - .62, z * .45), w.p(u, top - .42, z * .45), .20, .04, 6, BLACK); E("warm", [w.p(u + .17 * math.cos(t), top - .60, z * .45 + .17 * math.sin(t)) for t in np.arange(6) * math.pi / 3], -UP)
    FLOORS.append((w, u0, u1, f, depth)); return f


FLOORS = []                                             # (wall, u0, u1, height, depth): checked against the DEM and turned into FLOOR colliders


def door(w, u0, u1, f, head, col=OAK, mat="WOOD", d=-.10, lite=(.13, .28), pull=1, pane=True):
    """One glazed door leaf with its pull bar."""
    h = (u0 + lite[0], u1 - lite[0], f + lite[1], head - lite[0]); w.skin(mat, u0, u1, f + .01, head, [h], d, col)
    if pane: glass(w.r(*h, d - .02), w.n)
    u = u1 - .07 if pull > 0 else u0 + .07; w.b("METAL", u - .018, u + .018, f + .85, f + 1.30, d + .03, d + .065, CHROME, bottom=True)


def coping(w, v, col=COPING, back=.32, h=.10, e0=0.0, e1=0.0, over=.05):
    """Sheet-metal cap along a parapet, with the parapet's inner face below it."""
    w.b("METAL", -e0, w.L + e1, v - h, v + .03, -back, over, col, ends=True, bottom=False)


def roof(x0, x1, z0, z1, y, par, mat="ROOFG", sides="nsew", col=OFFWHITE, t=.30):
    """Membrane between parapets. sides: which edges have a parapet whose inner face shows."""
    T(mat, [(x0, y, z0), (x1, y, z0), (x1, y, z1), (x0, y, z1)], WHITE, UP)
    P = {"n": ((x0, z0 + t), (x1, z0 + t), (0, 0, 1)), "s": ((x0, z1 - t), (x1, z1 - t), (0, 0, -1)), "w": ((x0 + t, z0), (x0 + t, z1), (1, 0, 0)), "e": ((x1 - t, z0), (x1 - t, z1), (-1, 0, 0))}
    for s in sides: (a, b), (c, d), n = P[s]; T("PAINT", [(a, y, b), (c, y, d), (c, par, d), (a, par, b)], col, n)
    mark("FLOOR", ((x0 + x1) / 2, y - .1, (z0 + z1) / 2), None, (x1 - x0, .2, z1 - z0))


def post(x, z, y0, y1, s=.14, col=FIR):
    """Square timber with the grain running up it."""
    h = s / 2; Q = [(x - h, z + h), (x + h, z + h), (x + h, z - h), (x - h, z - h)]
    for i, n in enumerate(((0, 0, 1), (1, 0, 0), (0, 0, -1), (-1, 0, 0))): (a, b), (c, d) = Q[i], Q[(i + 1) % 4]; T("WOOD", [(a, y0, b), (c, y0, d), (c, y1, d), (a, y1, b)], col, n, UP)


def unit_box(x, z, y, sx, h, sz, col=GALV, fan=False, curb=True):
    """Rooftop unit on a curb, with a louvred side."""
    if curb and h >= .8: box("PAINT", (x, y + .12, z), (sx * .9, .24, sz * .9), OFFWHITE, skip="bt"); y += .24
    box("LOUVER" if h > .6 else "METAL", (x, y + h / 2, z), (sx, h, sz), col)
    if fan: tube("STEEL", (x, y + h, z), (x, y + h + .10, z), min(sx, sz) * .36, min(sx, sz) * .36, 8, BLACK, True)


def skylight(x, z, y, s=1.15):
    box("PAINT", (x, y + .14, z), (s, .28, s), OFFWHITE, skip="bt"); E("ice", [(x - s / 2, y + .28, z - s / 2), (x + s / 2, y + .28, z - s / 2), (x + s / 2, y + .28, z + s / 2), (x - s / 2, y + .28, z + s / 2)], UP, col=srgb(150, 165, 175))


# painted and cut-out lettering as real triangles, so that it never blurs and never shows a patch round it
def _area(p):
    x, y = p[:, 0], p[:, 1]; return float(x @ np.roll(y, -1) - y @ np.roll(x, -1)) / 2


def _simplify(p, tol):
    """Drop the points a contour does not need."""
    p = [q for i, q in enumerate(p) if np.linalg.norm(q - p[i - 1]) > 1e-5]; go = True
    while go and len(p) > 4:
        d = []
        for i in range(len(p)):
            a, b, c = p[i - 1], p[i], p[(i + 1) % len(p)]; e = c - a; d.append(abs(e[0] * (b - a)[1] - e[1] * (b - a)[0]) / max(np.hypot(*e), 1e-9))
        k = int(np.argmin(d)); go = d[k] < tol
        if go: p.pop(k)
    return np.array(p)


def triangulate(outer, holes):
    """Ear clipping, holes bridged in first. Returns triangles of points, counter-clockwise."""
    P = list(outer if _area(outer) > 0 else outer[::-1]); X = lambda a, b, c: (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    cross = lambda a, b, c, d: X(a, b, c) * X(a, b, d) < -1e-15 and X(c, d, a) * X(c, d, b) < -1e-15
    for h in sorted(holes, key=lambda q: -q[:, 0].max()):
        H = list(h if _area(h) < 0 else h[::-1]); best = min(((float(np.hypot(*(a - b))), i, j) for i, a in enumerate(P) for j, b in enumerate(H) if not any(cross(a, b, c, d) for R in (P, H) for c, d in zip(R, R[1:] + R[:1]))), key=lambda t: t[0])
        _, i, j = best; P = P[:i + 1] + H[j:] + H[:j + 1] + P[i:]
    out, guard = [], 0
    while len(P) > 3 and guard < 4000:
        guard += 1; best = None
        for i in range(len(P)):
            a, b, c = P[i - 1], P[i], P[(i + 1) % len(P)]; s = X(a, b, c)
            if s <= 1e-12: continue
            if any(X(a, b, q) >= -1e-12 and X(b, c, q) >= -1e-12 and X(c, a, q) >= -1e-12 for q in P if not any(np.allclose(q, k, atol=1e-9) for k in (a, b, c))): continue
            e = min(np.hypot(*(a - b)), np.hypot(*(b - c)), np.hypot(*(c - a))); q = s / max(np.hypot(*(a - b)), np.hypot(*(b - c)), np.hypot(*(c - a))) ** 2
            if best is None or q > best[0]: best = (q, i)
        if best is None:                                # only slivers are left
            k = min(range(len(P)), key=lambda i: abs(X(P[i - 1], P[i], P[(i + 1) % len(P)]))); P.pop(k); continue
        i = best[1]; out.append((P[i - 1], P[i], P[(i + 1) % len(P)])); P.pop(i)
    out.append(tuple(P)); return [t for t in out if X(*t) > 1e-9]


_GLYPHS = {}


def glyph_tris(f, ch, tol):
    """Triangles of one letter in cap-height units, and its advance width."""
    if (f, ch) not in _GLYPHS:
        F = font(f); cap = max(p[1] for c in F.glyph(F.map[ord("H")]) for p in c) / F.em; C = [_simplify(c / cap, tol) for c in F.outline(ch)]; C = [c for c in C if len(c) > 2 and abs(_area(c)) > 1e-4]; big = max(C, key=lambda c: abs(_area(c))) if C else None; sg = np.sign(_area(big)) if C else 1
        outs, hs, T_ = [c for c in C if np.sign(_area(c)) == sg], [c for c in C if np.sign(_area(c)) != sg], []
        for o in outs: T_ += triangulate(o, [h for h in hs if inside(o, *h.mean(0))])
        _GLYPHS[f, ch] = (T_, F.adv(F.map.get(ord(ch), 0)) / F.em / cap)
    return _GLYPHS[f, ch]


def lettering(w, text, u, v, h, sw, f="slab", d=.012, track=.06, rise=0.0, stack=False, tol=.02, squash=1.0):
    """Letters of cap height h centred on u. rise: how far the middle of the line arches above its ends. stack: one letter under the other, from v down."""
    G = [glyph_tris(f, c, tol) for c in text]; W_ = [g[1] * h * squash for g in G]; tot = sum(W_) + track * h * (len(text) - 1); x = u - tot / 2; R = ((tot / 2) ** 2 + rise ** 2) / (2 * rise) if rise else 0
    for i, ((tr, _), a) in enumerate(zip(G, W_)):
        if stack: cu, cv, t = u, v - i * h * 1.42 - h, 0.0
        else: m = x + a / 2; t = math.asin((m - u) / R) if rise else 0.0; cu, cv = (u + R * math.sin(t), v + rise - R * (1 - math.cos(t))) if rise else (m, v); x += a + track * h
        for tri in tr: E(sw, [w.p(cu + (p[0] * h * squash - a / 2) * math.cos(t) + p[1] * h * math.sin(t), cv + p[1] * h * math.cos(t) - (p[0] * h * squash - a / 2) * math.sin(t), d) for p in tri], w.n)
    return tot


def pilaster(w, u0, u1, v0, v1, col=PILAST, d=.16, step=.17, base=0.0):
    """Streamline pilaster: a raised centre with lower shoulders, as all over this grocery."""
    m, h = (u0 + u1) / 2, (u1 - u0) / 2
    for k, (s, t) in enumerate(((1.0, 0.0), (.72, step), (.42, step * 1.35))): w.b("STUCCO", m - h * s, m + h * s, v0, v1 + t, d * k / 3, d * (k + 1) / 3, mul(col, 1 + .04 * k))
    if base: w.b("STUCCO", u0 - .07, u1 + .07, v0, v0 + base, 0, d + .07, col)


def picnic(x, y, z, yaw, L=1.85, col=TABLE):
    """A-frame picnic table."""
    R = rot_y(yaw); q = lambda a, h, s: V(x, y + h, z) + R @ V(a, 0, s); box("WOOD", q(0, .74, 0), (L, .05, .74), col, R=R); [box("WOOD", q(0, .44, s), (L, .05, .27), col, R=R) for s in (-.66, .66)]
    for a in (-L * .36, L * .36):
        box("WOOD", q(a, .395, 0), (.05, .09, 1.46), mul(col, .8), R=R, skip="bt")
        for s in (-1, 1):
            A, B = q(a, 0, s * .62), q(a, .72, s * .22); n = R @ V(1, 0, 0); t = unit(np.cross(B - A, n)) * .045
            for g in (-1, 1): T("WOOD", [A - t + n * .025 * g, A + t + n * .025 * g, B + t + n * .025 * g, B - t + n * .025 * g], mul(col, .8), n * g)
    mark("PROP", (x, y + .38, z), R, (L, .76, 1.55))


def bulb(p, sw, r=.042):
    p = V(*p); a = [p + V(r * math.cos(t), 0, r * math.sin(t)) for t in (0, 2.09, 4.19)]
    E(sw, a + [p + UP * .10, p - UP * .06], faces=[(1, 0, 3), (2, 1, 3), (0, 2, 3), (0, 1, 4), (1, 2, 4), (2, 0, 4)], smooth=True)


def festoon(A, B, n, sag=.35, seg=4, mix=("lamp", "lamp", "amber", "lamp", "orange"), k0=0):
    """Hanging string of bulbs."""
    A, B = V(*A), V(*B); P = lambda t: A + (B - A) * t - UP * sag * 4 * t * (1 - t)
    for i in range(seg): tube("PAINT", P(i / seg), P((i + 1) / seg), .012, .012, 3, BLACK)
    for i in range(n): bulb(P((i + .5) / n) - UP * .10, mix[(i + k0) % len(mix)])

def blob(c, rx, ry, col, n=6, under=False):
    """Irregular clump of leaves."""
    c = V(*c); y0, y1 = SHEETS["DB_RoofGround"][1]["LEAF"]; t0 = RNG.random() * 6; P, uv, cl = [], [], []; u0 = RNG.random()
    for h, k, sh in ((-.62, .74, .55), (.02, 1.0, .85), (.64, .74, 1.08)):
        for i in range(n): r = k * RNG.uniform(.84, 1.14); t = t0 + 2 * math.pi * i / n; P.append(c + V(rx * r * math.cos(t), ry * (h + RNG.uniform(-.1, .1)), rx * r * math.sin(t))); uv.append((u0 + abs(2 * i / n - 1) * rx * .28, 1 - (y0 + 8 + (y1 - y0 - 16) * (.5 - .42 * h)) / N)); cl.append(mul(col, sh))
    P.append(c + UP * ry); uv.append((u0 + .03, 1 - (y0 + 10) / N)); cl.append(mul(col, 1.2)); fs = [(a * n + i, (a + 1) * n + i, (a + 1) * n + (i + 1) % n, a * n + (i + 1) % n) for a in (0, 1) for i in range(n)] + [(2 * n + i, 3 * n, 2 * n + (i + 1) % n) for i in range(n)]
    if under: fs.append(tuple(range(n)))
    emit("DB_RoofGround", P, uv, cl, fs, True)


def bicycle(x, y, z, yaw, col):
    R = rot_y(yaw); q = lambda a, h, s=0: V(x, y + h, z) + R @ V(s, 0, a); n = 8
    for a in (-.52, .52):
        I, O_ = ([q(a + r * math.cos(t), .34 + r * math.sin(t)) for t in np.arange(n) * 2 * math.pi / n] for r in (.285, .34))
        for s in (1, -1): T_ = [(i, (i + 1) % n, n + (i + 1) % n, n + i)[::s] for i in range(n)]; emit("DB_TrimMetal", [p + R @ V(s * .016, 0, 0) for p in O_ + I], [(.1, 1 - (SHEETS["DB_TrimMetal"][1]["PAINT"][0] + 40) / N)] * (2 * n), RUBBER, T_)
    seat, bar, crank, head = (-.20, .86), (.36, .92), (-.05, .30), (.33, .76)
    for a, b in ((crank, (-.17, .78)), (crank, head), ((-.17, .76), head), (crank, (-.52, .34)), ((-.17, .76), (-.52, .34)), (head, (.52, .34)), (head, bar)): tube("PAINT", q(*a), q(*b), .017, .017, 3, col)
    box("PAINT", q(*seat), (.14, .05, .26), BLACK, R=R, skip="b"); tube("PAINT", q(bar[0], bar[1], -.27), q(bar[0], bar[1], .27), .016, .016, 4, BLACK)


# ------------------------------------------------------------------------------------------------ Bollywood Theater: the hall
W_HN, W_HW, W_HS = xwall(NOTCH, HALL_NW), xwall(HALL_NW, HALL_SW), xwall(HALL_SW, (NOTCH[0], HALL_SW[1] + .09))
# Openings of the front, u from the east corner, heights above the patio, all scaled off Partee's elevations
MKT, MID, RST = (1.65, 4.04), (7.67, 10.50), (13.72, 16.08)
DOOR_R = (14.37, 15.43)                                 # the restaurant leaf; it stands open
CANOPIES = ((1.35, 4.20), (13.42, 16.34))
CAN_D, CAN_V = 2.55, 2.72                               # the two steel canopies: depth, underside


def entry_bay(w, a, b, d0, d1, open_leaf):
    """Steel-sashed bay: glass up to the head, an oak door with sidelights under the canopy."""
    f, t = P_Y + .02, P_Y + 4.78; v = P_Y + 3.02; h = (a, b, f, t); w.reveal("STUCCO", h, .16, HALLW, sill=False)
    glazing(w, (a, b, v, t), 4, [v + (t - v) * k / 3 for k in (1, 2)], BLACK, .06, .024, deep=True); w.b("STEEL", a, b, P_Y + 2.62, v, -.16, -.02, BLACK, ends=False, bottom=True)
    for p, q in ((a, d0 - .09), (d1 + .09, b)): glazing(w, (p, q, f, P_Y + 2.62), 1, [f + 2.62 * k / 3 for k in (1, 2)], BLACK, .05, .022, deep=True)
    for p, q in ((d0 - .09, d0), (d1, d1 + .09)): w.b("WOOD", p, q, f, P_Y + 2.62, -.16, -.03, OAK, top=False)
    w.b("WOOD", d0, d1, P_Y + 2.50, P_Y + 2.62, -.16, -.03, OAK, ends=False, top=False, bottom=True); w.b("WOOD", d0, d1, P_Y + 2.12, P_Y + 2.19, -.16, -.04, OAK, ends=False, bottom=True); glass(w.r(d0, d1, P_Y + 2.19, P_Y + 2.50, -.10), w.n)
    if open_leaf:
        g = xwall(w.xz(d1, -.14), w.xz(d1 - .10, -1.16)); door(g, 0, g.L, F_H, P_Y + 2.12, OAK, d=.02, pull=1); g.skin("WOOD", 0, g.L, F_H + .01, P_Y + 2.12, [(.13, g.L - .13, F_H + .28, P_Y + 1.99)], -.02, OAK, True)
    else: door(w, d0, d1, f, P_Y + 2.12, OAK, d=-.09)
    S("N3010", w.r((d0 + d1) / 2 - .22, (d0 + d1) / 2 + .22, P_Y + 2.26, P_Y + 2.425, -.085))


def steel_canopy(w, a, b):
    """Black channel frame, board soffit, two posts at the front corners."""
    v = P_Y + CAN_V; w.b("STEEL", a, b, v, v + .30, 0, CAN_D, BLACK); w.q("STEEL", a, b, v + .24, v + .34, CAN_D + .05, BLACK); w.q("STEEL", a, b, v - .01, v + .05, CAN_D + .05, BLACK)
    T("CEDAR", [w.p(a, v + .04, 0), w.p(b, v + .04, 0), w.p(b, v + .04, CAN_D), w.p(a, v + .04, CAN_D)], CEDAR, -UP, w.n); T("STEEL", [w.p(a, v, CAN_D), w.p(b, v, CAN_D), w.p(b, v, CAN_D - .10), w.p(a, v, CAN_D - .10)], BLACK, -UP)
    for u in (a + .07, b - .07): p = w.p(u, 0, CAN_D - .09); tube("STEEL", V(p[0], P_Y, p[2]), V(p[0], v + .02, p[2]), .055, .055, 6, BLACK); mark("POLE", (p[0], P_Y, p[2]), None, (.14, CAN_V, .14))
    E("warm", [w.p((a + b) / 2 + .11 * math.cos(t), v + .03, CAN_D * .5 + .11 * math.sin(t)) for t in np.arange(6) * math.pi / 3], -UP); solid(w, a, b, v, v + .32, 0, CAN_D)


def gooseneck(w, u, v, reach=.62):
    """Barn light: an arm up and over, a black shade, a lit mouth."""
    P = [w.p(u, v, 0), w.p(u, v + .26, .16), w.p(u, v + .22, reach - .12), w.p(u, v + .02, reach)]
    for a, b in zip(P, P[1:]): tube("STEEL", a, b, .018, .018, 3, BLACK)
    tube("PAINT", P[3], P[3] - UP * .22, .045, .17, 7, BLACK); q = P[3] - UP * .21; E("warm", [q + V(.15 * math.cos(t), 0, .15 * math.sin(t)) for t in np.arange(7) * 2 * math.pi / 7], -UP)


def build_theater():
    global OBJ
    OBJ = "DivBollywood_Theater"
    w = W_HN; lo = low(w); H = [(a, b, P_Y + .02, P_Y + 4.78) for a, b in (MKT, RST)] + [(MID[0], MID[1], P_Y + .02, P_Y + 4.13)]
    w.skin("STUCCO", 0, w.L, lo, Y_HALL, H, 0, HALLW); skirt(w, [h[:2] for h in H]); coping(w, Y_HALL, e1=.05)
    m = sum(MKT) / 2; entry_bay(w, *MKT, m - .52, m + .52, False); entry_bay(w, *RST, *DOOR_R, True); [steel_canopy(w, *c) for c in CANOPIES]
    h = H[2]; w.reveal("WOOD", h, .18, CEDAR, sill=False); glazing(w, h, 5, [h[2] + (h[3] - h[2]) * k / 6 for k in range(1, 6)], BLACK, .07, .026, -.08, deep=True)     # the glazed overhead door to the patio
    for a, b in ((5.69, 6.31), (11.77, 12.39), (17.36, 18.00)): pilaster(w, a, b, lo + .1, P_Y + 4.86)
    for u in (8.06, 9.10, 10.14): gooseneck(w, u, Y_HALL - .22)
    c = 9.09; lettering(w, "BOLLYWOOD", c, P_Y + 4.76, .38, "red", track=.10, rise=.26); lettering(w, "THEATER", c, P_Y + 4.37, .345, "red", track=.10, rise=.12)
    for a, b in (MKT, MID, RST): T("CONC", [w.p(a, P_Y + .014, .01), w.p(b, P_Y + .014, .01), w.p(b, F_H + .002, -.18), w.p(a, F_H + .002, -.18)], WHITE, UP)      # worn ramped sills, patio to floor
    for k, (wd, y) in enumerate(((.25, .0), (.19, -.055), (.12, -.105))):                     # the blue emblem under the name: nested wings
        for s in (-1, 1): E("skyblue", [w.p(c + s * x * wd / .25, P_Y + 4.235 + y + q, .012) for x, q in ((0, -.03), (.13, -.045), (.25, .03), (.25, .055), (.13, -.01), (0, .0))][::-s], w.n)
    lettering(w, "MARKET", MKT[1] + .30, P_Y + 2.62, .175, "red", stack=True, tol=.04); lettering(w, "RESTAURANT", RST[0] - .33, P_Y + 2.62, .165, "red", stack=True, tol=.04)
    for u in (4.55, 13.16): gooseneck(w, u, P_Y + 2.80, .40)
    for u in (6.72, 11.42): w.b("STEEL", u - .07, u + .07, P_Y + 4.02, P_Y + 4.18, 0, .12, GALV, bottom=True)                     # floodlights that also anchor the festoons
    # --- SE 30th side: three tall windows, cast anchor plates, a service door further back
    w = W_HW; lo = low(w); H = [(u, u + .86, P_Y + .82, P_Y + 3.55) for u in (4.1, 6.35, 8.6)]; g = dem(*w.xz(16.4)) + .28; D = (15.9, 17.0, g, g + 2.15)
    w.skin("STUCCO", 0, w.L, lo, Y_HALL, H + [D], 0, HALLW); skirt(w, [D[:2]]); coping(w, Y_HALL, e0=.05)
    for i, hh in enumerate(H): sash(w, hh, 2, [hh[2] + 2.73 * k / 4 for k in (1, 2, 3)], BLACK, "BAZAAR", (.05 + .28 * i, .05, .15 + .28 * i, .98), wallc=HALLW, back=.50, thin=.02)
    w.reveal("STUCCO", D, .12, HALLW); w.q("PAINT", *D, -.10, SLATE2); w.b("METAL", 16.82, 16.88, g + 1.0, g + 1.05, -.10, -.03, CHROME)
    for i in range(5): u = 2.2 + 1.75 * i; S("DIAMOND", [w.p(u, P_Y + 5.02, .015), w.p(u + .15, P_Y + 5.20, .015), w.p(u, P_Y + 5.38, .015), w.p(u - .15, P_Y + 5.20, .015)])
    w = W_HS; w.skin("STUCCO", 0, w.L, low(w), Y_HALL, col=mul(HALLW, .9)); skirt(w); coping(w, Y_HALL)
    w = xwall((HX1, HZ1), (HX1, 681.4)); w.q("STUCCO", 0, w.L, 44.6, Y_HALL, 0, mul(HALLW, .9))      # where the hall rises above the old grocery's rear annexe
    OBJ = "DivBollywood_Roof"; yr = Y_HALL - .42; roof(HX0, HX1, HZ0, HZ1, yr, Y_HALL - .07, "ROOFG", "nsw")
    for x, z, sx, h, sz in ((-943.9, 674.6, 2.3, 1.15, 1.5), (-940.0, 674.6, 2.4, 1.15, 1.5), (-933.9, 682.0, 1.1, .8, 1.3)): unit_box(x, z, yr, sx, h, sz, GALV)
    box("METAL", (-946.2, yr + .62, 675.4), (.95, .62, 3.6), GALV); box("METAL", (-945.5, yr + .62, 680.6), (.95, .62, 3.4), GALV); box("METAL", (-944.3, yr + .5, 678.2), (2.6, .5, .6), GALV); tube("METAL", (-943.0, yr, 677.4), (-943.0, yr + 1.5, 677.4), .34, .34, 8, GALV); tube("METAL", (-943.0, yr + 1.5, 677.4), (-943.0, yr + 1.75, 677.4), .52, .30, 8, GALV, True)
    skylight(-936.3, 684.9, yr, 1.1); tube("METAL", (-947.9, yr, 682.0), (-947.9, yr + .8, 682.0), .12, .12, 6, GALV, True)


def lantern(p, drop, r=.15, k=0):
    """Hanging pierced-brass lamp: cap, lit body, finial."""
    p = V(*p); q = p - UP * drop; brass = srgb(196, 146, 62); tube("STEEL", p, q + UP * .17, .008, .008, 3, BLACK); tube("METAL", q + UP * .09, q + UP * .22, r * 1.02, .025, 6, brass); tube("METAL", q - UP * .13, q + UP * .10, r * .72, r, 6, sw=("lamp", "amber", "orange")[k % 3]); tube("METAL", q - UP * .13, q - UP * .25, r * .74, 0, 6, brass)


def chair(x, y, z, yaw, col, seat):
    R = rot_y(yaw); q = lambda a, h, s: V(x, y + h, z) + R @ V(a, 0, s); box("PAINT", q(0, .45, 0), (.40, .045, .40), seat, R=R); box("WOOD", q(0, .78, -.19), (.38, .26, .03), col, R=R, skip="b")
    for a in (-.17, .17):
        for s in (-.17, .17): tube("PAINT", q(a, 0, s), q(a, .43 if s > 0 else .66, s), .016, .016, 3, col)


def build_dining_room():
    """The room behind the glass, after the photograph of it: red steel, plank counter, tin lamps, banners, mixed chairs."""
    global OBJ
    OBJ = "DivBollywood_Interior"
    w = W_HN; a, b, z, f, c = .22, w.L - 1.05, -ROOM_D, F_H, P_Y + 4.95; flat = lambda nm, v, o: T(nm, [w.p(a, v, -.17), w.p(b, v, -.17), w.p(b, v, z), w.p(a, v, z)], WHITE, o, w.u); flat("FLOOR", f, UP); flat("CEIL", c, -UP)
    bw = xwall(w.xz(a, z), w.xz(b, z)); S("BAZAAR", bw.r(0, bw.L, f, c - .05)); H = [(MKT[0], MKT[1], f - .2, P_Y + 4.78), (RST[0], RST[1], f - .2, P_Y + 4.78), (MID[0], MID[1], f - .2, P_Y + 4.13)]; w.skin("PLASTER", a, b, f, c, H, -.17, srgb(214, 186, 120), True)
    E_, W_ = xwall(w.xz(a, z), w.xz(a, -.17)), xwall(w.xz(b, -.17), w.xz(b, z)); E_, W_ = (E_ if E_.n[0] < 0 else xwall(w.xz(a, -.17), w.xz(a, z))), (W_ if W_.n[0] > 0 else xwall(w.xz(b, z), w.xz(b, -.17)))
    E("sage", E_.r(0, E_.L, f, c), E_.n); E("mustard", W_.r(0, W_.L, f, c), W_.n); S("MARKET", E_.r(.5, 6.3, f + .05, f + 1.92, .02)); S("BUNTING", E_.r(.4, 6.4, f + 3.0, f + 3.94, .02)); S("POSTERS", W_.r(.5, 6.3, f + 1.15, f + 2.60, .02)); S("BUNTING", W_.r(.4, 6.4, f + 3.2, f + 4.14, .02))
    for d in (-2.3, -4.6): w.b("STEEL", a, b, P_Y + 3.86, P_Y + 4.14, d - .09, d + .09, REDST, ends=False, top=False, bottom=True); w.q("STEEL", a, b, P_Y + 3.86, P_Y + 4.14, d - .09, REDST, True)
    for u in (5.9, 12.1): p = w.p(u, f, -2.3); tube("PAINT", p, p + UP * (P_Y + 3.88 - f), .12, .12, 8, sw="oxide"); mark("POLE", p, None, (.26, 3.2, .26))
    # counter: reclaimed planks under a black top; behind it the lit kitchen of the picture wall
    g = (6.9, 13.0); w.b("PLANK", *g, f, f + 1.02, -5.55, -4.95, FIR, ends=True, top=False); w.b("PAINT", g[0] - .06, g[1] + .06, f + 1.02, f + 1.08, -5.60, -4.86, BLACK, bottom=True); solid(w, *g, f, f + 1.08, -5.6, -4.86, "PROP")
    for i, u in enumerate(np.linspace(7.4, 12.5, 6)): tube("METAL", w.p(u, f + 1.08, -5.2), w.p(u, f + (1.34, 1.22)[i % 2], -5.2), .11, .13, 6, (CHROME, MARI, srgb(200, 70, 60))[i % 3], True)
    w.b("WOOD", 9.4, 11.0, P_Y + 2.72, P_Y + 3.10, -4.70, -4.66, srgb(70, 52, 40), ends=True, bottom=True); S("MENU", w.r(7.3, 8.5, f + 1.85, f + 3.6, -5.70)); S("SPECIALS", w.r(11.6, 12.4, f + 1.95, f + 3.09, -5.70))
    seats = [srgb(60, 92, 140), srgb(150, 50, 44), srgb(120, 176, 196), srgb(222, 196, 140), srgb(40, 42, 46)]; n = 0
    for u, d in ((2.2, -3.3), (4.6, -2.0), (7.6, -2.9), (10.3, -2.2), (12.9, -3.6)):
        p = w.p(u, f, d); box("PLANK", p + UP * .74, (1.25, .05, .78), WHITE); tube("STEEL", p, p + UP * .72, .04, .04, 4, BLACK); box("STEEL", p + UP * .02, (.55, .03, .55), BLACK); tube("PAINT", p + UP * .765, p + UP * .90, .05, .05, 5, srgb(238, 204, 52), True); mark("PROP", p + UP * .39, None, (1.25, .78, .78))
        for s in (-1, 1): chair(p[0] + .12 * s, f, p[2] + s * .62, 0 if s < 0 else math.pi, seats[n % 5], seats[(n * 2 + 1) % 5]); n += 1
    for i, (u, d, q) in enumerate(((2.8, -1.1, 1.25), (5.0, -3.4, 1.4), (7.9, -1.2, 1.9), (9.1, -3.4, 1.2), (10.3, -1.2, 1.75), (12.9, -1.5, 1.35), (13.9, -2.6, 1.2), (15.9, -2.2, 1.55))): lantern(w.p(u, c, d), q, .15 + .03 * (i % 2), i)
    for d, k in ((-.95, 0), (-3.9, 2)): festoon(w.p(a + .3, P_Y + 4.35, d), w.p(b - .3, P_Y + 4.35, d), 10, .35, 3, k0=k)
    for u in (3.0, 9.1, 15.0): E("warm", [w.p(u - .9, c - .02, -5.8), w.p(u + .9, c - .02, -5.8), w.p(u + .9, c - .02, -6.2), w.p(u - .9, c - .02, -6.2)], -UP)
    FLOORS.append((w, a, b, f, ROOM_D)); [solid(q, 0, q.L, f - .2, c, -.12, 0) for q in (bw, E_, W_)]


# ------------------------------------------------------------------------------------------------ D-Street Village: the old grocery's two-storey halves
W_DN, W_CN = xwall((X_SEAM, NE[1] + (NW_[1] - NE[1]) * (NE[0] - X_SEAM) / (NE[0] - NW_[0])), NW_), xwall(NE, (X_SEAM, NE[1] + (NW_[1] - NE[1]) * (NE[0] - X_SEAM) / (NE[0] - NW_[0])))
W_DW, W_CE = xwall(NW_, NOTCH), xwall(E_S, NE)
GROOVE, GLASS_H = 5.02, 2.72                            # heights above the walk: fluted course, shop-front head
PIERS = ((0.0, .62), (7.02, 7.92), (14.32, 15.22), (21.28, 22.0))


def yellow_window(w, u0, u1, v0, v1, k):
    """Partee's yellow frames: a deep box proud of the wall round a dark aluminium sash."""
    t, p = .17, .20; o = (u0 - t, u1 + t, v0 - t, v1 + t)
    for a, b, c, d in ((o[0], o[1], o[2], v0), (o[0], o[1], v1, o[3]), (o[0], u0, v0, v1), (u1, o[1], v0, v1)): w.q("PAINT", a, b, c, d, p, YELLOW)
    for pts, n in (([(o[0], o[2]), (o[0], o[3])], -w.u), ([(o[1], o[2]), (o[1], o[3])], w.u), ([(o[0], o[3]), (o[1], o[3])], UP), ([(o[0], o[2]), (o[1], o[2])], -UP), ([(u0, v0), (u0, v1)], w.u), ([(u1, v0), (u1, v1)], -w.u), ([(u0, v1), (u1, v1)], -UP), ([(u0, v0), (u1, v0)], UP)):
        (a, b), (c, d) = pts; T("PAINT", [w.p(a, b, p), w.p(c, d, p), w.p(c, d, -.08), w.p(a, b, -.08)], mul(YELLOW, .88), n, None if a == c else w.u)
    h = (u0, u1, v0, v1); glazing(w, h, 2, [v0 + (v1 - v0) * .28, v0 + (v1 - v0) * .84], BLACK, .07, .03, 0); backdrop(w, h, "OFFICE", .5, sub=(.1 + .15 * (k % 3), 0, .1 + .15 * (k % 3) + .30, 1))


def diamonds(w, us, v, r=.17):
    for u in us: S("DIAMOND", [w.p(u, v - r, .015), w.p(u + r, v, .015), w.p(u, v + r, .015), w.p(u - r, v, .015)])


def blade(w, u, d0, d1, v0, v1, reg, col=BLACK, arm=True, t=.14):
    """Double-faced sign hung square to the wall."""
    a, b = w.xz(u, d0), w.xz(u, d1); q = xwall(a, b); q2 = xwall(b, a)
    for g in (q, q2): S(reg, g.r(0, g.L, v0, v1, t / 2))
    for p, n in (([(0, v0), (0, v1)], -q.u), ([(q.L, v0), (q.L, v1)], q.u), ([(0, v1), (q.L, v1)], UP), ([(0, v0), (q.L, v0)], -UP)): (x, y), (x2, y2) = p; T("STEEL", [q.p(x, y, -t / 2), q.p(x2, y2, -t / 2), q.p(x2, y2, t / 2), q.p(x, y, t / 2)], col, n)
    if arm: tube("STEEL", w.p(u, v1 + .12, 0), w.p(u, v1 + .12, d1), .03, .03, 4, BLACK, True); [tube("STEEL", w.p(u, v1, d), w.p(u, v1 + .12, d), .012, .012, 3, BLACK) for d in (d0 + .1, d1 - .1)]


def d_street_sign(g):
    """The tall blade at the corner: arched D, S T R E E T in six boxes, D Street Village, on an orange spine."""
    w = W_DN; u = PIERS[3][0] + .36; w_ = 1.10; d0, d1 = .62, .62 + w_; t = .36; q, r = xwall(w.xz(u, d0), w.xz(u, d1)), xwall(w.xz(u, d1), w.xz(u, d0)); v = g + 2.62
    w.b("PAINT", u - .07, u + .07, g + 3.55, g + 7.85, .15, d0 + .02, ORANGE, bottom=True)
    def bx(reg, h, grow=0.0):
        nonlocal v
        a, b = -grow, w_ + grow; [S(reg, s.r(a, b, v, v + h, t / 2)) for s in (q, r)]; k = BLACK
        for x, y in ((a, b), (b, a)): s = 1 if x > y else -1; T("STEEL", [q.p(x, v, -t / 2), q.p(x, v, t / 2), q.p(x, v + h, t / 2), q.p(x, v + h, -t / 2)], k, q.u * s)
        for y, n in ((v, -UP), (v + h, UP)): T("STEEL", [q.p(a, y, -t / 2), q.p(b, y, -t / 2), q.p(b, y, t / 2), q.p(a, y, t / 2)], k, n, q.u)
        v += h + .035
    bx("VILLAGE", .80, .03); [bx("T_" + c, .645) for c in "TEERTS"]
    n, sq, top = 8, .42, .56; arc = [(0.0, 0.0)] + [(w_ / 2 - w_ / 2 * math.cos(math.pi * k / n), sq + (top - 0.0) * math.sin(math.pi * k / n)) for k in range(n + 1)] + [(w_, 0.0)]; (x0, y0, ww, hh) = SREG["T_D"]; H = sq + top
    for s in (q, r): pts = [s.p(a, v + b, t / 2) for a, b in (arc if s is q else arc)][::-1]; emit("DB_Signage", pts, [((x0 + 2 + (ww - 4) * a / w_) / N, 1 - (y0 + hh - 2 - (hh - 4) * b / H) / N) for a, b in arc][::-1], WHITE)
    for (a, b), (c, d) in zip(arc[1:], arc[2:]): T("PAINT", [q.p(a, v + b, -t / 2), q.p(c, v + d, -t / 2), q.p(c, v + d, t / 2), q.p(a, v + b, t / 2)], YELLOW, q.u * ((a + c) / 2 - w_ / 2) + UP * .2)
    for h in (4.2, 5.9, 7.5): w.b("STEEL", u - .11, u + .11, g + h, g + h + .10, .15, d0 + .25, GREYST, bottom=True)
    solid(w, u - t / 2, u + t / 2, g + 2.62, v + H, .2, d1)


def build_grey_half():
    global OBJ
    OBJ = "DivBollywood_DStreet"
    w = W_DN; lo = low(w); g = walk(*w.xz(w.L / 2)); G = lambda u: walk(*w.xz(u)); top = Y_GREY
    bays = [(a[1], b[0]) for a, b in zip(PIERS, PIERS[1:])]; f0 = [G(sum(b) / 2) + .03 for b in bays]
    S1, D1 = (bays[0][0] + .10, bays[0][0] + 4.30, f0[0] + .52, g + GLASS_H), (bays[0][0] + 4.62, bays[0][1] - .12, f0[0], g + GLASS_H)      # Tight Tacos, 3060
    B2 = (bays[1][0] + .05, bays[1][1] - .05, f0[1], g + GLASS_H)                                        # 3050, the recessed common entry
    D3, S3 = (bays[2][0] + .10, bays[2][0] + 1.35, f0[2], g + GLASS_H), (bays[2][0] + 1.62, bays[2][1] - .12, f0[2] + .52, g + GLASS_H)   # Eb & Bean, 3040
    Y = []
    for a, b in bays:
        for t in (.24, .76): m = a + (b - a) * t; Y.append((m - .80, m + .80, g + 3.72, g + 6.34))
    w.skin("STUCCO", 0, w.L, lo, top, [S1, D1, B2, D3, S3] + Y, 0, SLATE); skirt(w, [D1[:2], B2[:2], D3[:2]]); coping(w, top)
    for i, y in enumerate(Y): yellow_window(w, *y, i)
    us = [0.0] + [u for y in Y for u in (y[0] - .17, y[1] + .17)] + [w.L]
    for a, b in zip(us[::2], us[1::2]):
        for k in range(3): w.q("STUCCO", a, b, g + GROOVE + .115 * k, g + GROOVE + .055 + .115 * k, .012, mul(SLATE2, .55))
    diamonds(w, [b[0] + (b[1] - b[0]) * t for b in bays for t in (.12, .37, .63, .88)], g + 7.35)
    for a, b in PIERS: pilaster(w, a, b, lo + .1, g + 5.75, FOG, .22, .20, base=1.15)
    w.b("STUCCO", PIERS[3][0] + .08, w.L, g + 5.75, top + .10, 0, .12, FOG, bottom=True)
    for h, n in ((S1, 3), (S3, 3)): w.reveal("STUCCO", h, .16, SLATE); glazing(w, h, n, [h[3] - .72], OFFWHITE, .07, .035); w.b("PAINT", h[0] - .05, h[1] + .05, h[2] - .09, h[2], -.10, .05, OFFWHITE, bottom=True)
    for h, dc, num in ((D1, BLACK, None), (D3, OAK, None)): w.reveal("STUCCO", h, .30, SLATE, sill=False); m = (h[0] + h[1]) / 2; glazing(w, h, 1, [h[2] + 2.18], dc, .07, .05, -.20, pane=False); glass(w.r(h[0] + .07, h[1] - .07, h[2] + 2.23, h[3] - .07, -.25), w.n); door(w, h[0] + .07, h[1] - .07, h[2], h[2] + 2.13, dc, d=-.22)
    shop(w, bays[0][0] + .03, bays[0][1] - .03, f0[0], g + GLASS_H + .28, "TACOS", (0, 0, 1, .88), col=srgb(226, 226, 190), lamps=3); shop(w, bays[2][0] + .03, bays[2][1] - .03, f0[2], g + GLASS_H + .28, "YOGURT", (0, 0, 1, .88), col=srgb(190, 222, 222), lamps=3)
    # 3050: orange-stained fir doors a metre and a half back, shop glass either side, corrugated canopy on black steel
    a, b, f, t = B2; z = 1.5; w.reveal("STUCCO", B2, z, SLATE, sill=False, head=False); T("CEDAR", [w.p(a, t, 0), w.p(b, t, 0), w.p(b, t, -z), w.p(a, t, -z)], CEDAR, -UP); T("CONC", [w.p(a, f, .02), w.p(b, f, .02), w.p(b, f, -z), w.p(a, f, -z)], WHITE, UP); q = xwall(w.xz(a, -z), w.xz(b, -z)); m = q.L / 2
    for h, n in (((.0, m - 1.35, f, t), 2), ((m + 1.35, q.L, f, t), 2), ((m - .95, m + .95, f + 2.25, t), 1)): glazing(q, h, n, [], FIR, .09, .05)
    for s in (-1, 1): q.b("WOOD", m + s * 1.15 - .20, m + s * 1.15 + .20, f, t, -.12, 0, FIR, top=False); door(q, *sorted((m, m + s * .95)), f, f + 2.25, FIR, d=-.05, pull=-s)
    S("N3050", q.r(m - .36, m + .36, t - .34, t - .07, .02)); shop(q, 0, q.L, f, t, "RUG", (0, 0, 1, 1), 3.0, srgb(210, 196, 172), 2)
    c0, c1, v = a - .35, b + .35, t + .10; w.b("STEEL", c0, c1, v - .02, v + .12, 1.34, 1.44, BLACK, bottom=True); T("CORR", [w.p(c0, v + .22, 0), w.p(c1, v + .22, 0), w.p(c1, v + .13, 1.55), w.p(c0, v + .13, 1.55)], GREYST, UP, w.u); T("CORR", [w.p(c0, v + .20, 0), w.p(c1, v + .20, 0), w.p(c1, v + .11, 1.55), w.p(c0, v + .11, 1.55)], GREYST, -UP, w.u); w.q("STEEL", c0, c1, v + .10, v + .15, 1.55, BLACK)
    for u in np.linspace(c0 + .1, c1 - .1, 6): w.b("STEEL", u - .035, u + .035, v, v + .12, 0, 1.36, BLACK, top=False, bottom=True)
    solid(w, c0, c1, v, v + .22, 0, 1.5); blade(w, bays[2][0] - .30, .30, 1.20, g + 3.05, g + 4.07, "EBBLADE"); blade(w, bays[2][0] - .30, .30, 1.48, g + 2.62, g + 2.96, "EBSTRIP", arm=False); blade(w, bays[0][1] + .30, .30, 1.20, g + 3.12, g + 4.02, "TACOSIGN"); blade(w, bays[0][1] + .30, .30, 1.48, g + 2.62, g + 2.96, "CHURCHGATE", arm=False); d_street_sign(g)
    # --- the return above the theater's patio
    w = W_DW; lo = low(w); g2 = P_Y; SF, S2 = (1.38, 6.90, g2 + .58, g2 + 2.95), (7.95, 10.12, g2 + .03, g2 + 2.75); U = [(4.40, 5.34, g2 + 4.20, g2 + 5.75), (6.02, 6.92, g2 + 4.20, g2 + 5.75), (8.28, 9.84, g2 + 4.20, g2 + 5.75)]
    w.skin("STUCCO", 0, w.L, lo, top, [SF, S2] + U, 0, SLATE); skirt(w, [S2[:2]]); coping(w, top); pilaster(w, .0, .98, lo + .1, g + 5.75, FOG, .22, .20, base=1.15); w.b("STUCCO", 0, .78, g + 5.75, top + .10, 0, .12, FOG, bottom=True); pilaster(w, 7.10, 7.82, lo + .1, g2 + 5.0, FOG, .18, .18); w.b("STUCCO", 7.22, 7.70, g2 + 5.0, top + .06, 0, .10, FOG, bottom=True)
    w.b("STUCCO", .98, w.L, g2 + 6.0, g2 + 6.07, 0, .03, mul(SLATE, .8), bottom=True); diamonds(w, [1.7 + 1.12 * i for i in range(8)], g2 + 7.45)
    w.reveal("STUCCO", SF, .14, SLATE); glazing(w, SF, 4, [], OFFWHITE, .08, .04); w.reveal("STUCCO", S2, .14, SLATE, sill=False); glazing(w, S2, 2, [S2[3] - .55], BLACK, .07, .04); S("YOGURT", w.r(SF[0], SF[1], SF[2] - .5, SF[3], -1.5), sub=(0, 0, 1, .82)); backdrop(w, S2, "OFFICE", .9, (.2, 0, .8, 1), over=1.5)
    for a, b in ((SF[0], w.u), (SF[1], -w.u)): T("PLASTER", [w.p(a, SF[2], -.1), w.p(a, SF[2], -1.5), w.p(a, SF[3], -1.5), w.p(a, SF[3], -.1)], CREAM, b)
    T("PLASTER", [w.p(SF[0], SF[2], -.1), w.p(SF[1], SF[2], -.1), w.p(SF[1], SF[2], -1.5), w.p(SF[0], SF[2], -1.5)], OAK, UP); T("PLASTER", [w.p(SF[0], SF[3], -.1), w.p(SF[1], SF[3], -.1), w.p(SF[1], SF[3], -1.5), w.p(SF[0], SF[3], -1.5)], CREAM, -UP)
    for i, h in enumerate(U): sash(w, h, 1 if i < 2 else 2, [h[2] + .55] if i < 2 else [], BLACK, "OFFICE", (.1 + .25 * i, 0, .35 + .25 * i, 1), wallc=SLATE, back=.4)
    lettering(w, "Eb & Bean", 3.05, g2 + 3.50, .46, "cream", "round", track=.03, tol=.035); S("BEAR", w.r(2.62, 3.02, g2 + 4.0, g2 + 4.40, .014)); lettering(w, "LOCAL ORGANIC FROZEN YOGURT", 3.05, g2 + 3.20, .12, "cream", "cond", track=.08, tol=.085)
    for k, (s, y) in enumerate((("HANDMADE", 2.55), ("FLAVORS", 2.36), ("TOP NOTCH", 1.95), ("TOPPINGS", 1.76))): lettering(w, s, SF[0] + .68, g2 + y, .125, "cream", "cond", d=-.085, track=.08, tol=.085)


def build_cream_half():
    """31st Ave corner: Imperial Bottle Shop under a belt of blue ribbed steel."""
    global OBJ
    OBJ = "DivBollywood_DStreet"
    for w, holes, doors, ups, belt in ((W_CN, ((.35, 4.25, 4), (8.0, 12.2, 4), (14.6, 19.4, 5)), ((4.55, 5.95), (12.6, 13.9)), ((1.10, 2.65, 2), (3.75, 4.55, 1), (8.3, 9.9, 2), (11.3, 12.1, 1), (14.5, 16.1, 2), (17.9, 18.7, 1)), (0, 21.26)),
                                       (W_CE, ((19.9, 23.9, 3), (14.6, 18.9, 3)), ((10.7, 11.9),), ((20.9, 22.7, 2), (18.1, 18.95, 1), (16.4, 16.75, 1), (14.2, 15.5, 2), (12.4, 12.75, 1), (9.4, 10.6, 2)), (7.6, 24.28))):
        lo, g = low(w), walk(*w.xz(w.L / 2)); top = Y_CREAM; B0, B1 = 44.25, 46.95; G = lambda u: walk(*w.xz(u)) + .03; head = 43.78; east = w is W_CE
        S_ = [(a, b, G((a + b) / 2) + .42, head) for a, b, _ in holes]; D_ = [(a, b, G((a + b) / 2), head) for a, b in doors]; U = [(a, b, B0 + .45, B1 - .38) for a, b, _ in ups]
        w.skin("STUCCO", 0, w.L, lo, B0, S_ + D_, 0, CREAM); skirt(w, [d[:2] for d in D_]); w.skin("STUCCO", 0, w.L, B1, top, (), 0, CREAM); p0, p1 = belt[0], min(belt[1], w.L); coping(w, top, mul(CREAM, .96), e1=0)
        if p0 > 0: w.q("STUCCO", 0, p0, B0, B1, 0, CREAM)
        c0, c1 = (.10, 0) if not east else (0, .10); w.skin("LAP", p0 - c0, p1 + c1, B0, B1, U, .10, NAVY)
        for v, t in ((B0 - .05, .07), (B1 - .02, .07)): w.b("STEEL", p0 - c0 * 1.4, p1 + c1 * 1.4, v, v + t, 0, .14, mul(NAVY, .85), bottom=True, ends=True)
        for i, (h, (_, _, n)) in enumerate(zip(U, ups)): w.reveal("PAINT", h, .12, mul(NAVY, .8)); glazing(w, h, n, [h[2] + .55], BLACK, .05, .03, .03); backdrop(w, h, "OFFICE", .45, (.08 * i, 0, .08 * i + (.45 if n == 2 else .22), 1))
        for h, (_, _, n) in zip(S_, holes): w.reveal("STUCCO", h, .14, CREAM); glazing(w, h, n, [h[2] + .55], ALU, .06, .035)
        for h in D_: w.reveal("STUCCO", h, .6, mul(CREAM, .8), sill=False); door(w, h[0], h[1], h[2], h[2] + 2.2, FIR, d=-.55); w.q("PAINT", h[0], h[1], h[2] + 2.2, h[3], -.5, FIR); T("CONC", [w.p(h[0], h[2], .02), w.p(h[1], h[2], .02), w.p(h[1], h[2], -.6), w.p(h[0], h[2], -.6)], WHITE, UP)
        if east: backdrop(w, D_[0], "OFFICE", 1.2, (.3, 0, .6, 1))
        diamonds(w, [1.2 + 1.9 * i for i in range(10 if not east else 12)], top - .62)
        if not east:
            shop(w, .3, 6.1, G(3.2), head + .2, "TAPROOM", (0, 0, 1, .9), 3.4, srgb(206, 168, 116), 2); shop(w, 7.95, 14.0, G(11), head + .2, "OFFICE", (0, 0, 1, 1), 3.0, OFFWHITE, 2); shop(w, 14.5, 19.5, G(17), head + .2, "YOGURT", (0, 0, 1, .9), 3.0, srgb(222, 214, 226), 2)
            S("IMPWIN", w.r(1.35, 2.55, 42.55, 43.16, -.088)); blade(w, 6.45, .35, 1.35, B0 + .55, B0 + 1.66, "IMPERIAL"); w.b("STEEL", 4.3, 6.9, B0 - .22, B0 - .08, 0, 1.15, BLACK, bottom=True); w.b("STUCCO", 6.55, 7.25, lo + .2, B0 - .05, 0, .10, mul(CREAM, .97)); w.b("STUCCO", 20.1, 20.8, lo + .2, B0 - .05, 0, .10, mul(CREAM, .97))
        else: shop(w, 14.5, 24.0, G(19), head + .2, "TAPROOM", (0, 0, 1, .9), 3.0, srgb(206, 168, 116), 3)


def build_grocery_rear():
    """South side and roofs, from the ortho: tall mass to z 681.4 with a tail, single-storey annexe round a small court."""
    global OBJ
    OBJ = "DivBollywood_DStreet"; zb = SE_[1]; xs = SE_[0]; x0 = HX1; y1 = 44.95; C0, C1 = -922.9, -916.5
    for a, b, v0, v1, c in (((E_S[0], E_S[1]), (xs, SE_IN[1]), None, Y_CREAM, CREAM), (SE_IN, SE_, None, Y_CREAM, CREAM), (SE_, (X_SEAM, zb), None, Y_CREAM, CREAM), ((X_SEAM, zb), (C1, zb), None, y1, SLATE), ((C0, zb), (x0, zb), None, y1, SLATE)):
        a, b = (a, b) if b[0] >= a[0] and abs(b[1] - a[1]) < .5 else (b, a) if abs(b[1] - a[1]) < .5 else (b, a); w = xwall(a, b); w.q("STUCCO", 0, w.L, low(w), v1, 0, c); skirt(w); coping(w, v1, h=.08); WALLS.append((w, v1))
    zi = 681.4
    for p, q, v0, v1, c in (((x0, zi), (X_SEAM, zi), y1 - .5, Y_GREY, SLATE), ((X_SEAM, zi), (X_SEAM, zb), y1 - .5, Y_CREAM, CREAM)): w = xwall(p, q) if c is SLATE else xwall(p, q); w = w if (w.n[2] > .5 or w.n[0] < -.5) else xwall(q, p); w.q("STUCCO", 0, w.L, v0, v1, 0, c)
    w = xwall((x0, HZ0), (x0, zi)); w = w if w.n[0] < 0 else xwall((x0, zi), (x0, HZ0)); w.q("STUCCO", 0, w.L, Y_HALL - .6, Y_GREY, 0, SLATE); coping(w, Y_GREY, h=.08)      # the grey half above the theater's roof
    gc = max(dem(x, z) for x in (C0, C1) for z in (zi, zb)) + .08; T("CONC", [(C0, gc, zi), (C1, gc, zi), (C1, gc, zb), (C0, gc, zb)], WHITE, UP)
    for p, q in (((C0, zb), (C0, zi)), ((C0, zi), (C1, zi)), ((C1, zi), (C1, zb))): w = xwall(p, q); w = w if inside(np.array([(C0, zi), (C1, zi), (C1, zb), (C0, zb)]), *w.xz(w.L / 2, .2)) else xwall(q, p); hh = (w.L / 2 - 1.3, w.L / 2 + 1.3, gc + .05, gc + 2.5); w.skin("STUCCO", 0, w.L, gc - .3, y1, [hh], 0, SLATE); sash(w, hh, 2, [], OFFWHITE, "OFFICE", (.2, 0, .8, 1), wallc=SLATE)
    OBJ = "DivBollywood_Roof"; yg, yc = Y_GREY - .62, Y_CREAM - .42
    roof(x0, X_SEAM, 657.05, zi, yg, Y_GREY - .07, "ROOFG", "nsw", mul(OFFWHITE, .9)); roof(X_SEAM, -888.8, 657.15, zi, yc, Y_CREAM - .07, "ROOFG", "nse", OFFWHITE); roof(X_SEAM, xs, zi, zb, yc, Y_CREAM - .07, "ROOFG", "sew", OFFWHITE); roof(x0, C0, zi, zb, y1 - .25, y1 - .05, "ROOFG", "s"); roof(C1, X_SEAM, zi, zb, y1 - .25, y1 - .05, "ROOFG", "s")
    T("PAINT", [(X_SEAM, yc - .1, 657.1), (X_SEAM, yc - .1, zi), (X_SEAM, Y_GREY, zi), (X_SEAM, Y_GREY, 657.1)], SLATE, (1, 0, 0)); T("METAL", [(X_SEAM - .3, Y_GREY + .02, 657.1), (X_SEAM, Y_GREY + .02, 657.1), (X_SEAM, Y_GREY + .02, zi), (X_SEAM - .3, Y_GREY + .02, zi)], COPING, UP); T("PAINT", [(X_SEAM - .3, yg, 657.1), (X_SEAM - .3, yg, zi), (X_SEAM - .3, Y_GREY, zi), (X_SEAM - .3, Y_GREY, 657.1)], OFFWHITE, (-1, 0, 0))
    for x, z, s, h, d, f in ((-927.9, 663.0, 1.7, .75, 1.1, 1), (-916.7, 663.3, 1.7, .75, 1.1, 1), (-917.2, 670.2, 1.5, 1.0, 1.5, 1), (-923.9, 671.5, 1.2, .9, 2.0, 0), (-911.3, 671.0, 1.3, 1.0, 2.1, 0), (-929.3, 669.6, 3.2, 1.05, 1.6, 0)): unit_box(x, z, yg, s, h, d, GALV, f)
    for x, z, s, h, d, f in ((-904.0, 662.5, 1.0, .9, 1.6, 0), (-907.0, 665.7, 1.1, .75, 1.1, 1), (-893.3, 663.4, .9, .7, .9, 1), (-893.0, 666.9, .9, .7, .9, 1), (-899.8, 671.0, 1.6, .75, 1.0, 1), (-892.6, 671.6, 2.4, .75, 1.0, 1), (-895.9, 669.3, 2.9, 1.0, 4.2, 0)): unit_box(x, z, yc, s, h, d, GALV if s != 2.9 else OFFWHITE, f)
    for x, z in ((-921.0, 667.0), (-914.2, 665.3), (-925.7, 671.0), (-930.3, 673.3), (-914.7, 675.2)): skylight(x, z, yg)
    for x, z in ((-900.0, 667.0), (-899.8, 672.9), (-908.0, 674.3), (-891.9, 668.7), (-908.0, 683.5)): skylight(x, z, yc)
    for x in (-927.8, -912.7): skylight(x, 684.5, y1 - .25)
    tube("METAL", (-927.6, yg, 672.6), (-927.6, yg + 1.6, 672.6), .42, .42, 8, GALV, True); box("METAL", (-929.6, yg + .9, 671.9), (3.4, .6, .6), GALV, .7)


WALLS = []                                              # (wall, top) plain solid walls, turned into BOX colliders


# ------------------------------------------------------------------------------------------------ north side: Esan Thai, 3003
B_ = SURVEY["thai"]; TXW, TXM, TXE, TZF, TZN = float(B_[6][0]), float(B_[8][0]), float(B_[0][0]), float(B_[9][1]), float(B_[3][1])      # west wall, entry corner, east wall, street front, rear
TZW0, TZW1, TXJ = float(B_[6][1]), float(B_[7][1]), float(B_[4][0]); TXG = TXM + 1.70                            # the ground floor steps back from the corner under the spandrel
T_G = walk((TXG + TXE) / 2, TZF); T_F = T_G + .04; T_TOP = T_G + 7.45
R_ = SURVEY["barber"]; RX0, RX1, RZ0, RZ1 = TXE + .02, float(R_[:, 0].max()), float(R_[:, 1].min()), float(R_[:, 1].max()); R_G = walk((RX0 + RX1) / 2, RZ1); R_TOP = R_G + 4.12


def shed_awning(w, a, b, v, h=.62, out=.95):
    """Dark standing-seam awning on a steel frame, open at the ends."""
    A, B = [w.p(a, v + h, .02), w.p(b, v + h, .02)], [w.p(b, v, out), w.p(a, v, out)]; n = UP * out + w.n * h; T("CORR", A + B, STEEL, n, w.u); T("CORR", [p - UP * .03 for p in A + B], STEEL, -n, w.u); w.b("STEEL", a, b, v - .09, v, out - .03, out, BLACK, bottom=True)
    for u in (a, b): tube("STEEL", w.p(u, v + h, .02), w.p(u, v, out), .02, .02, 3, BLACK); tube("STEEL", w.p(u, v, .02), w.p(u, v, out), .016, .016, 3, BLACK)
    solid(w, a, b, v - .05, v + h, 0, out)


def build_thai():
    global OBJ
    OBJ = "DivBollywood_North"; g = T_G
    w = xwall((TXM, TZF), (TXE, TZF)); off = TXG - TXM; lo = low(w); sp, led, hd = g + 2.83, g + 3.98, g + 6.22
    X = lambda px: (px - 95) / 720 * w.L                 # pixels of the March 2025 photograph, square-on
    L1, L2 = (X(266), X(434), g + .42, g + 2.62), (X(520), X(706), T_F, g + 2.62); CW, MW, EW = (X(186), X(272), led + .10, hd), (X(401), X(467), led + .12, g + 5.50), (X(612), X(685), led + .18, g + 5.62); PN = (X(272), X(686))
    w.skin("STUCCO", off, w.L, lo, sp, [L1, L2], 0, CONCR); w.skin("STUCCO", 0, w.L, sp, led, (), 0, CONCR); w.skin("STUCCO", PN[1], w.L, led, g + 7.0, (), 0, CONCR); w.q("STUCCO", 0, PN[1], hd, T_TOP, 0, CONCR); w.q("STUCCO", 0, CW[0], led, hd, 0, mul(CONCR, .95)); w.q("STUCCO", CW[0], CW[1], led, CW[2], 0, CONCR)
    sk = xwall((TXG, TZF), (TXE, TZF)); skirt(sk, [(L2[0] - off, L2[1] - off)])
    d = -.10; w.skin("CEDAR", *PN, led, hd, [(a, b, c, e) for a, b, c, e in (MW, EW)], d, CEDAR); w.reveal("STUCCO", (CW[0], PN[1], led, hd), .10, CONCR)
    for h, c, r in ((CW, 1, [CW[2] + .72]), (MW, 1, [MW[2] + .5]), (EW, 1, [EW[2] + .5])): glazing(w, h, c, r, BLACK, .07, .03, d + .08); backdrop(w, h, "OFFICE", .5, (.55, 0, .85, 1))
    w.b("STEEL", X(145), X(712), led - .05, led + .05, 0, .16, BLACK, bottom=True); w.b("METAL", X(166), X(709), hd - .04, hd + .30, 0, 1.05, COPING, bottom=True)      # the pale flat canopy over the upper floor
    w.b("METAL", -.04, X(650), T_TOP - .06, T_TOP + .04, -.3, .06, COPING); w.b("METAL", X(650), w.L, g + 6.96, g + 7.03, -.3, .05, COPING, top=True); w.b("STUCCO", X(798), w.L + .07, g + 7.0, T_TOP + .12, -.38, .07, CONCR, bottom=True)
    for v in (.15, .30, .45): tube("STEEL", w.p(X(652), g + 7.0 + v, -.12), w.p(X(798), g + 7.0 + v, -.12), .018, .018, 4, BLACK)
    for u in (X(655), X(725)): tube("STEEL", w.p(u, g + 7.0, -.12), w.p(u, g + 7.47, -.12), .02, .02, 4, BLACK)
    for h, n in ((L1, 4), (L2, 4)): w.reveal("STUCCO", h, .16, CONCR, sill=h is L1); glazing(w, h, n, [g + 2.05], BLACK, .07, .035)
    shop(w, off + .12, w.L - .12, T_F, g + 2.80, "THAI", depth=3.5, col=srgb(150, 92, 70), lamps=4); S("ESANNEON", w.r(X(360) - .02, X(392), g + 1.55, g + 2.05, -.085))
    for a, b in ((X(232), X(436)), (X(503), X(705))): shed_awning(w, a, b, g + 2.62)
    for u in (X(215), X(440), X(708)): gooseneck(w, u, g + 2.10, .30)
    w.b("PAINT", X(469), X(483), g + 2.30, g + 2.55, 0, .16, BLACK, bottom=True)
    for a, b, k in ((X(150), X(330), 0), (X(330), X(510), 1), (X(510), X(700), 2)): festoon(w.p(a, g + 2.50, 1.0), w.p(b, g + 2.50, 1.0), 8, .16, 2, k0=k)
    # recessed corner entry: door in the cut-back, a fir post carrying the spandrel
    q = xwall((TXG, TZW1), (TXG, TZF)); h = (.55, 1.60, T_F, g + 2.45); q.skin("STUCCO", 0, q.L, low(q), sp, [h], 0, CONCR); q.reveal("STUCCO", h, .1, CONCR, sill=False); door(q, *h, FIR); S("OFFICE", q.r(.1, q.L - .1, h[2] - .2, h[3] + .2, -.6), sub=(.3, 0, .6, 1)); T("CEDAR", [(TXM, sp, TZW1), (TXG, sp, TZW1), (TXG, sp, TZF), (TXM, sp, TZF)], CEDAR, -UP); skirt(q, [h[:2]])
    q = xwall((TXW, TZW1), (TXG, TZW1)); q.skin("STUCCO", 0, q.L, low(q), sp, (), 0, CONCR); skirt(q); e0 = TXM - TXW; q.q("STUCCO", 0, e0, sp, T_TOP, 0, CONCR)
    post(TXM + .12, TZF - .12, g, sp, .18); mark("POLE", (TXM + .12, g - .05, TZF - .12), None, (.2, 2.9, .2)); T("CONC", [(TXM, g + .02, TZW1), (TXG, g + .02, TZW1), (TXG, g + .02, TZF), (TXM, g + .02, TZF)], WHITE, UP)
    blade(w, .55, .15, .95, g + 2.95, g + 3.72, "ESAN"); q = xwall((TXM, TZW1), (TXM, TZF)); hh = (.5, q.L - .25, led + .1, hd); q.skin("STUCCO", 0, q.L, sp, T_TOP, [hh], 0, CONCR); sash(q, hh, 2, [hh[2] + .72], BLACK, "OFFICE", (.55, 0, .85, 1), wallc=CONCR)
    w = xwall((TXW, TZW0), (TXW, TZW1)); H = [(a, b, g + .95, g + 2.45) for a, b in ((1.4, 3.2), (5.0, 6.8), (9.2, 11.4))] + [(a, b, led + .2, hd - .1) for a, b in ((1.5, 2.7), (5.2, 7.0), (9.0, 11.0))]; w.skin("STUCCO", 0, w.L, low(w), T_TOP, H, 0, CONCR); skirt(w); coping(w, T_TOP)
    for i, h in enumerate(H): sash(w, h, 2, [h[2] + .5] if i > 2 else [], BLACK, "THAI" if i < 3 else "OFFICE", (.1 + .2 * (i % 3), .2, .35 + .2 * (i % 3), .9), wallc=CONCR, back=.5)
    w.b("METAL", 7.6, w.L, hd - .04, hd + .26, 0, .7, COPING, bottom=True)
    zj = float(B_[5][1]); rear = [xwall((TXJ, zj), (TXW, zj)), xwall((TXE, TZN), (TXJ, TZN)), xwall((TXJ, TZN), (TXJ, zj))]
    for w in rear: w.q("STUCCO", 0, w.L, low(w), T_TOP, 0, PALE); skirt(w); coping(w, T_TOP, h=.07); WALLS.append((w, T_TOP))
    w = xwall((TXE, TZF), (TXE, TZN)); w.q("STUCCO", 0, w.L, R_TOP - .6, T_TOP, 0, PALE); T("PLINTH", w.r(0, w.L, Y_SKIRT, R_TOP - .5), WHITE, w.n); coping(w, T_TOP, h=.07); WALLS.append((w, T_TOP))
    OBJ = "DivBollywood_Roof"; y = T_TOP - .55; roof(TXW, TXE, zj, TZW1, y, T_TOP - .05, "ROOFW", "nswe"); roof(TXM, TXE, TZW1, TZF, y, T_TOP - .05, "ROOFW", "s"); roof(TXJ, TXE, TZN, zj, y, T_TOP - .05, "ROOFG", "nwe")
    x0, x1, z0, z1, yh = TXJ + .5, TXE - .35, TZN + .4, TZN + 3.6, T_G - WALK + 8.63 - .12      # stair head house: the lidar maximum
    box("STUCCO", ((x0 + x1) / 2, (y + yh) / 2, (z0 + z1) / 2), (x1 - x0, yh - y, z1 - z0), CONCR, skip="bt"); T("ROOFG", [(x0, yh, z0), (x1, yh, z0), (x1, yh, z1), (x0, yh, z1)], WHITE, UP); mark("BOX", ((x0 + x1) / 2, (y + yh) / 2, (z0 + z1) / 2), None, (x1 - x0, yh - y, z1 - z0))
    for x, z, s, h, d, f in ((-956.0, 630.4, 1.9, .7, .8, 0), (-954.4, 632.4, .35, .45, 3.4, 0), (-949.3, 629.6, 1.3, .9, 1.0, 1), (-951.3, 631.2, .8, .6, .8, 1), (-951.3, 632.6, .8, .6, .8, 1), (-956.4, 634.4, 1.0, .35, 1.5, 0)): unit_box(x, z, y, s, h, d, GALV if f or s > 1.5 else OFFWHITE, f)


def build_barber():
    """Rudy's: olive-black painted masonry, a glazed roller door, an eyebrow canopy, the sign on its tripod."""
    global OBJ
    OBJ = "DivBollywood_North"; g = R_G; w = xwall((RX0, RZ1), (RX1, RZ1)); lo = low(w); f = g + .05; hd = g + 2.80
    GD, D, WN = (.75, 4.65, f, hd), (5.20, 6.40, f, hd), (6.95, 9.75, g + .58, hd); w.skin("STUCCO", 0, w.L, lo, R_TOP, [GD, D, WN], 0, OLIVE); skirt(w, [GD[:2], D[:2]]); coping(w, R_TOP, mul(OLIVE, 1.1), h=.14)
    for h, n, r in ((GD, 5, [f + (hd - f) * k / 4 for k in (1, 2, 3)]), (WN, 2, [])): w.reveal("STUCCO", h, .15, OLIVE); glazing(w, h, n, r, BLACK, .08, .035)
    w.reveal("STUCCO", D, .55, OLIVE, sill=False); door(w, D[0] + .12, D[1] - .12, f, f + 2.15, OAK, d=-.50); glass(w.r(D[0] + .12, D[1] - .12, f + 2.15, hd, -.52), w.n); lettering(w, "3015", sum(D) / 2, f + 2.27, .16, "cream", "sans", d=-.505, tol=.05)
    for a, b in ((D[0], D[0] + .12), (D[1] - .12, D[1])): w.q("WOOD", a, b, f, hd, -.49, OAK)
    shop(w, .5, w.L - .3, f, g + 3.0, "BARBER", (0, 0, 1, 1), 3.6, srgb(214, 210, 200), 4); w.b("PAINT", -.0, w.L, g + 2.98, g + 3.14, 0, .95, OLIVE, bottom=True); solid(w, 0, w.L, g + 2.98, g + 3.14, 0, .95)
    lettering(w, "RUDY'S", 8.35, g + 1.52, .46, "cream", "impact", d=-.085, track=.08, tol=.03); lettering(w, "Barbershop", 8.35, g + 1.22, .15, "cream", "script", d=-.085, track=.02, tol=.07)
    w.b("PAINT", 6.99, 9.71, g + .66, g + .86, -.10, -.082, BLACK, top=False, ends=False); S("CUTS", w.r(7.05, 9.65, g + .66, g + .86, -.079))
    u = .62; v = R_TOP + .10; blade(w, u, -1.45, .95, v, v + 1.0, "RUDYS", col=srgb(214, 208, 190), arm=False, t=.22); A = w.p(u + .15, R_TOP + 2.0, -1.5)
    for p in (w.p(u - .6, R_TOP - .2, -2.3), w.p(u + 1.1, R_TOP - .2, -2.3), w.p(u + .15, R_TOP - .2, -.5), w.p(u, v + 1.0, .55)): tube("STEEL", p, A, .032, .032, 4, RUST)
    for p0, p1, c in (((RX1, RZ1), (RX1, RZ0), OLIVE), ((RX1, RZ0), (RX0, RZ0), mul(OLIVE, 1.5))): w = xwall(p0, p1); w.q("STUCCO", 0, w.L, low(w), R_TOP, 0, c); skirt(w); coping(w, R_TOP, mul(OLIVE, 1.1), h=.10); WALLS.append((w, R_TOP))
    OBJ = "DivBollywood_Roof"; y = R_TOP - .5; roof(RX0, RX1, RZ0, RZ1, y, R_TOP - .05, "ROOFW", "nse"); unit_box(-942.9, 627.0, y, 2.4, .9, 1.1, GALV); unit_box(-940.9, 627.2, y, .8, .5, .8, OFFWHITE, True)
    for x, z in ((-943.6, 633.9), (-939.5, 633.9), (-939.5, 625.4)): tube("METAL", (x, y, z), (x, y + .45, z), .09, .09, 6, GALV, True)


# ------------------------------------------------------------------------------------------------ north side: Reliable Apartments over PDX Sliders and Kanji, 3105
C_ = SURVEY["lofts"]; LX0, LX1, LZ0, LZ1 = float(C_[:, 0].min()), float(C_[:, 0].max()) - .02, float(C_[:, 1].min()) + .25, float(C_[:, 1].max()) - .08
LGX, LGZ = LX0 + 1.05, LZ1 - 1.30                       # ground-floor walls stand back under the upper floors
L_W = walk(LX0, LZ1)
SOF, DECK, LOWT, TOWT = L_W + 3.62, L_W + 4.20, L_W + 7.02, L_W + 9.50                                               # soffit, upper floor, low roofs, tower roofs
PLATES = ((LX0, -872.6, 1), (-872.6, -867.6, 0), (-867.6, -862.0, 1), (-862.0, -857.0, 0), (-857.0, -851.4, 1), (-851.4, LX1, 0))      # roof plates in the winter ortho; 1: tower
COURT_Z = (622.7, 629.0)


def railing(w, u0, u1, v, d=-.05, n=4, h=1.05, ends=True):
    for k in range(n): y = v + h * (k + 1) / n; tube("METAL", w.p(u0, y, d), w.p(u1, y, d), .014 if k < n - 1 else .022, .014 if k < n - 1 else .022, 3, ALU)
    for u in (u0 + .03, u1 - .03, *([(u0 + u1) / 2] if u1 - u0 > 1.9 else [])): w.b("METAL", u - .02, u + .02, v, v + h, d - .02, d + .02, ALU, top=False)
    solid(w, u0, u1, v, v + h, d - .05, d + .05)


def recess(w, a, b, v0, v1, depth, wood, glaze, west=True):
    """Balcony cut into the front: back wall with a tall glazed door, side walls, soffit, deck."""
    z = -depth; h = (b - .95, b - .12, v0 + .04, glaze); w.skin("CEDAR", a, b, v0, v1, [h], z, wood); glazing(w, h, 1, [v0 + 2.2] if glaze - v0 > 2.6 else [], BLACK, .07, .03, z + .02); backdrop(w, h, "LOFT", .5, (.55, 0, .80, 1), .5 - z)
    if west: T("CEDAR", [w.p(a, v0, 0), w.p(a, v0, z), w.p(a, v1, z), w.p(a, v1, 0)], wood, w.u)
    T("CEDAR", [w.p(b, v0, 0), w.p(b, v0, z), w.p(b, v1, z), w.p(b, v1, 0)], mul(wood, .92), -w.u); T("CEDAR", [w.p(a, v1, 0), w.p(b, v1, 0), w.p(b, v1, z), w.p(a, v1, z)], mul(wood, .8), -UP); T("WOOD", [w.p(a, v0, 0), w.p(b, v0, 0), w.p(b, v0, z), w.p(a, v0, z)], GREYST, UP)


def build_lofts():
    global OBJ
    OBJ = "DivBollywood_North"; brown = srgb(84, 70, 64)
    for k, (x0, x1, tall) in enumerate(PLATES):
        w = xwall((x0, LZ1), (x1, LZ1)); L = w.L; top = TOWT if tall else LOWT; lim = top - .36
        if tall:
            b = 2.35 if k == 0 else 2.1; h = (b + .34, L - .26, DECK + .08, lim - .10); w.skin("CEDAR", 0, L, SOF, lim, [(0, b, DECK, lim), h], 0, WEATHER); recess(w, 0, b, DECK, lim, 1.75, WEATHER, lim - .15, west=k > 0); w.reveal("CEDAR", h, .12, WEATHER)
            niche(w, h, 1.3); glazing(w, h, 3, [DECK + .72, DECK + 2.62], brown, .09, .05, -.04); w.b("STEEL", h[0], h[1], DECK + 2.50, DECK + 2.74, -.10, -.02, brown, ends=False, bottom=True); S("LOFT", w.r(h[0], h[1], DECK + .08, DECK + 2.6, -1.3)); S("LOFT", w.r(h[0], h[1], DECK + 2.6, lim, -1.3), sub=(1, .25, 0, 1)); railing(w, .04, b, DECK)
            o = .32; zb = LZ1 - 10.0; box("STEEL", ((x0 + x1) / 2, top - .18, (zb + LZ1 + o) / 2), (L + o, .34, LZ1 + o - zb), brown, skip="t"); T("CEDAR", [w.p(-.1, lim - .012, .28), w.p(L + .1, lim - .012, .28), w.p(L + .1, lim - .012, 0), w.p(-.1, lim - .012, 0)], WEATHER, -UP)
        else:
            h = (.14, 2.75, DECK + .05, LOWT - .50); w.skin("METAL", 0, L, SOF - .06, LOWT, [h, (2.95, L, DECK, LOWT - .46)], .06, ALU); w.b("METAL", 0, L, LOWT - .46, LOWT + .03, .06, .62, ALU, bottom=True); w.reveal("PAINT", h, .12, ALU); niche(w, h, 1.3); glazing(w, h, 3, [DECK + .72], brown, .08, .045, .02); S("LOFT", w.r(*h, -1.3)); recess(w, 2.95, L, DECK, LOWT - .46, 1.5, WEATHER, LOWT - .6); railing(w, 2.98, L - .02, DECK, .0)
            for q in range(4): w.b("WOOD", 2.98, 3.75, DECK + 1.25 + .3 * q, DECK + 1.37 + .3 * q, -.62, -.56, WEATHER, top=False, ends=False)      # timber slats that screen neighbours
        zr = COURT_Z[1]
        if tall:                                        # the flanks that stand above the low roofs, or over 31st Ave
            for x, s in ((x0, -1), (x1, 1)):
                q = xwall((x, zr), (x, LZ1)) if s < 0 else xwall((x, LZ1), (x, zr)); west = k == 0 and s < 0; ql = q.L - (1.75 if west else 0)
                if west:
                    G_, W1, W2 = (ql - 2.75, ql - .12, DECK + .08, lim - .10), (1.1, 2.1, DECK + 3.0, DECK + 4.1), (2.6, 4.6, DECK + .9, DECK + 2.1); q.skin("LAP", 0, ql - 2.9, SOF, lim, [W1, W2], 0, LAPG); q.skin("CEDAR", ql - 2.9, ql, SOF, lim, [G_], 0, WEATHER); q.q("CEDAR", ql, q.L, SOF, DECK, 0, WEATHER); railing(q, ql, q.L - .03, DECK)
                    q.reveal("CEDAR", G_, .1, WEATHER); niche(q, G_, 1.0); glazing(q, G_, 3, [DECK + .72, DECK + 2.62], brown, .09, .05, -.04); S("LOFT", q.r(G_[0], G_[1], G_[2], DECK + 2.6, -1.0)); S("LOFT", q.r(G_[0], G_[1], DECK + 2.6, G_[3], -1.0), sub=(0, .25, 1, 1)); [sash(q, h_, n, [], brown, "LOFT", sb, "LAP", LAPG, .5) for h_, n, sb in ((W1, 2, (.1, .3, .4, .9)), (W2, 3, (.2, .2, .8, .8)))]
                elif tall: h_ = (q.L / 2 - .2, q.L / 2 + 1.6, LOWT + .7, LOWT + 1.8); q.q("LAP", 0, q.L, LOWT - .35, lim, 0, LAPG); far_window(q, h_, "LOFT", (.2, .3, .7, .9), brown)
        q = xwall((x1, zr), (x0, zr)); hd = (1.0, 1.95, DECK + .03, DECK + 2.2); h2 = (2.6, 4.2, DECK + 1.1, DECK + 2.2); q.q("LAP", 0, q.L, SOF, top - .3, 0, LAPG); q.q("WOOD", *hd, .012, FIR); far_window(q, h2, "LOFT", (.2, .2, .7, .8), brown)
        OBJ = "DivBollywood_Roof"; z1 = LZ1 + (.32 if tall else .6); ov = .16 if tall else .02; T("ROOFW", [(x0 - ov, top, zr - .1), (x1 + ov, top, zr - .1), (x1 + ov, top, z1), (x0 - ov, top, z1)], WHITE, UP); mark("FLOOR", ((x0 + x1) / 2, top - .15, (zr + z1) / 2), None, (x1 - x0, .3, z1 - zr)); unit_box(x0 + 2.4, 633.4 + .4 * (k % 2), top, .85, .7, .6, GALV, False, False)
        # north range over the alley: same plates, plain lap siding
        za, zc = LZ0, COURT_Z[0] - .2; tn = TOWT - .5 if tall else LOWT; T("ROOFW", [(x0, tn, za), (x1, tn, za), (x1, tn, zc), (x0, tn, zc)], WHITE, UP); mark("FLOOR", ((x0 + x1) / 2, tn - .15, (za + zc) / 2), None, (x1 - x0, .3, zc - za)); unit_box(x0 + 2.3, 616.6, tn, .85, .7, .6, GALV, False, False)
        OBJ = "DivBollywood_North"; q = xwall((x1, za), (x0, za)); H = [(1.2, 2.9, DECK + .8, DECK + 2.1)] + ([(1.2, 2.9, DECK + 3.1, DECK + 4.3)] if tall else []); q.q("LAP", 0, q.L, SOF, tn, 0, LAPG); [far_window(q, h_, "LOFT", (.2, .2, .6, .8), brown) for h_ in H]; coping(q, tn, brown, h=.14)
        q = xwall((x0, zc), (x1, zc)); hd = (.8, 1.75, DECK + .03, DECK + 2.2); h2 = (2.4, 4.2, DECK + 1.0, DECK + 2.2); q.q("LAP", 0, q.L, DECK - .1, tn, 0, LAPG); q.q("WOOD", *hd, .012, FIR); far_window(q, h2, "LOFT", (.3, .2, .8, .8), brown); coping(q, tn, brown, h=.14)
        if tall:
            for x, s in ((x0, -1), (x1, 1)):
                if k == 0 and s < 0: continue
                q = xwall((x, za), (x, zc)) if s < 0 else xwall((x, zc), (x, za)); q.q("LAP", 0, q.L, LOWT - .05, tn, 0, LAPG)
    q = xwall((LX0, LZ0), (LX0, COURT_Z[0] - .2)); H = [(7.9, 10.6, DECK + .1, DECK + 4.4), (4.4, 5.4, DECK + 2.9, DECK + 4.0), (2.2, 3.9, DECK + .9, DECK + 2.1)]; tn = TOWT - .5; q.skin("LAP", 0, 7.7, SOF, tn, H, 0, LAPG); q.skin("CEDAR", 7.7, q.L, SOF, tn, H, 0, WEATHER); coping(q, tn, brown, h=.14); [sash(q, h_, n, r, brown, "LOFT", (.1, 0, .8, 1), "LAP", LAPG, .6) for h_, n, r in zip(H, (3, 2, 3), ([DECK + 2.3], [], []))]
    # courtyard: planked deck over the shops, planters, the gate and balustrade on 31st Ave, a covered stair
    za, zb = COURT_Z[0] - .2, COURT_Z[1]; T("WOOD", [(LX0, DECK, za), (LX1, DECK, za), (LX1, DECK, zb), (LX0, DECK, zb)], srgb(150, 138, 126), UP); mark("FLOOR", ((LX0 + LX1) / 2, DECK - .15, (za + zb) / 2), None, (LX1 - LX0, .3, zb - za)); q = xwall((LX0, za), (LX0, zb)); q.q("CEDAR", 0, q.L, SOF, DECK + .05, 0, WEATHER); railing(q, .1, q.L - .1, DECK)
    box("METAL", (LX0 + 5.5, DECK + 2.75, 625.0), (9.6, .18, 1.9), OFFWHITE, skip=""); [post(LX0 + x, 625.0, DECK, DECK + 2.66, .16) for x in (1.0, 5.5, 10.0)]
    for i in range(4): x = -864.5 + 3.1 * i; tube("PAINT", (x, DECK, 625.6), (x, DECK + .62, 625.6), .22, .32, 5, BLACK, True); blob((x, DECK + .95, 625.6), .42, .42, mul(LEAVES["green"], .9), 5)
    w = xwall((LX1, LZ1), (LX1, LZ0)); w.q("LAP", 0, w.L, SOF, LOWT - .03, .0, LAPG); w.q("STUCCO", 0, w.L, low(w), SOF, 0, TAUPE); skirt(w); WALLS.append((w, LOWT)); n_ = xwall((LX1, LZ0), (LX0 + .5, LZ0)); n_.q("STUCCO", 0, n_.L, low(n_), SOF, 0, TAUPE); skirt(n_); WALLS.append((n_, LOWT))
    # --- street level: aluminium shop fronts in taupe stucco, timber-clad piers, doors set back
    w = xwall((LGX, LGZ), (LX1, LGZ)); lo = low(w); G = lambda u: walk(*w.xz(u)) + .03; hd = L_W + 2.92
    F_ = [(.12, 6.55, 4), (6.95, 9.55, 2), (11.35, 13.75, 2), (17.35, 21.1, 3), (22.9, 26.9, 3)]; D_ = [(14.05, 15.45), (16.05, 17.15), (27.5, 28.6)]; P_ = [(9.75, 11.2), (21.3, 22.75)]; Fh = [(a, b, G((a + b) / 2) + .20, hd) for a, b, _ in F_]; Dh = [(a, b, G((a + b) / 2), hd - .25 * (i == 1)) for i, (a, b) in enumerate(D_)]
    w.skin("STUCCO", 0, w.L, lo, SOF, Fh + Dh, 0, TAUPE); skirt(w, [d[:2] for d in Dh])
    for h, (_, _, n) in zip(Fh, F_): w.reveal("STUCCO", h, .12, TAUPE); glazing(w, h, n, [h[2] + .48], ALU, .07, .04)
    for a, b in P_: w.b("CEDAR", a, b, G(a) - .1, SOF, 0, .05, WEATHER, top=False)
    for i, h in enumerate(Dh): dp = .9 if i == 0 else .12; w.reveal("STUCCO", h, dp, mul(TAUPE, .8), sill=False); door(w, h[0] + .05, h[1] - .05, h[2], h[2] + 2.2, ALU if i else BLACK, "METAL", d=-dp + .03, lite=(.10, .12)); w.q("LOUVER" if i == 1 else "STEEL", h[0], h[1], h[2] + 2.2, h[3], -dp + .04, GREYST if i == 1 else BLACK)
    S("N3111", w.r(14.45, 15.05, G(14.7) + 2.28, G(14.7) + 2.45, -.84)); T("CONC", [w.p(14.05, G(14.7), .02), w.p(15.45, G(14.7), .02), w.p(15.45, G(14.7), -.9), w.p(14.05, G(14.7), -.9)], WHITE, UP)
    shop(w, .1, 15.6, G(7), hd + .25, "SLIDERS", depth=5.8, col=srgb(150, 110, 84), lamps=5, corner=True); shop(w, 15.7, 28.8, G(22), hd + .25, "KANJI", depth=3.6, col=srgb(214, 190, 150), lamps=4)
    for u in (.95, 2.5, 4.1, 12.5): lettering(w, "PDX", u, G(u) + 1.28, .13, "cream", "impact", d=-.085, tol=.08); lettering(w, "SLIDERS", u, G(u) + 1.08, .13, "cream", "impact", d=-.085, tol=.08)
    w.b("PAINT", 16.1, 20.6, hd + .12, hd + .68, 0, .10, BLACK, bottom=True); S("KANJISIGN", w.r(16.25, 18.22, hd + .12, hd + .68, .106)); blade(w, 10.45, .12, 1.0, SOF - .98, SOF - .10, "SLIDER", t=.2); blade(w, .55, .12, 1.15, SOF - .66, SOF - .17, "WAXX", t=.16)
    for u in (8.3, 13.0, 19.2): w.q("LOUVER", u - .4, u + .4, SOF - .42, SOF - .18, .012, STEEL)
    q = xwall((LGX, LZ0 + .3), (LGX, LGZ)); L = q.L; G2 = lambda u: walk(*q.xz(u)) + .03; Fh = [(L - 5.6, L - .12, G2(L - 3) + .20, hd), (L - 11.0, L - 8.6, G2(L - 10) + .6, hd), (L - 15.6, L - 12.6, G2(L - 14) + .6, hd)]; Dh = [(L - 7.0, L - 5.9, G2(L - 6.5), hd)]
    q.skin("STUCCO", 0, L, low(q), SOF, Fh + Dh, 0, TAUPE); skirt(q, [Dh[0][:2]]); [(q.reveal("STUCCO", h, .12, TAUPE), glazing(q, h, n, [h[2] + .48], ALU, .07, .04)) for h, n in zip(Fh, (5, 3, 4))]; h = Dh[0]; backdrop(q, h, "OFFICE", .7, (.3, 0, .6, 1)); q.reveal("STUCCO", h, .12, TAUPE, sill=False); door(q, h[0] + .05, h[1] - .05, h[2], h[2] + 2.15, ALU, "METAL", lite=(.1, .12)); q.q("LOUVER", h[0], h[1], h[2] + 2.15, hd, -.08, GREYST); [backdrop(q, h_, "SLIDERS", 1.0, (.1 + .25 * i, .1, .5 + .25 * i, .9)) for i, h_ in enumerate(Fh[1:])]
    T("PAINT", [(LX0, SOF, LZ0), (LGX, SOF, LZ0), (LGX, SOF, LZ1), (LX0, SOF, LZ1)], mul(TAUPE, .8), -UP); T("PAINT", [(LGX, SOF, LGZ), (LX1, SOF, LGZ), (LX1, SOF, LZ1), (LGX, SOF, LZ1)], mul(TAUPE, .8), -UP)
    for x, z in [(LX0 + .6 + 4.2 * i, LZ1 - .62) for i in range(8)] + [(LX0 + .52, LZ1 - 4.0 - 4.8 * i) for i in range(4)]: E("warm", [(x + .10 * math.cos(t), SOF - .008, z + .10 * math.sin(t)) for t in np.arange(6) * math.pi / 3], -UP)


# ------------------------------------------------------------------------------------------------ the patio: pergola, trellises, tables, planting
LEAVES = {"green": srgb(92, 124, 58), "dark": srgb(56, 88, 50), "lime": srgb(150, 158, 66), "straw": srgb(214, 184, 120), "reed": srgb(140, 152, 84), "rock": srgb(122, 118, 110), "flower": srgb(150, 120, 196)}
PX = (-946.45, -934.05); PZ = (658.95, 664.75)          # pergola in the winter ortho, less the lean of its roof; five bays
PH = (2.62, 3.24)                                       # it rises from the street towards the theater


def patio_y(x, z):
    """Slab height: the sidewalk at its edge, the patio level from z 659.6 in."""
    t = min(1.0, max(0.0, (z - 656.75) / 2.85)); return walk(x, 656.75) * (1 - t) + P_Y * t


def tuft(x, z, h, kind="reed", n=7, plume=False):
    """Ornamental grass: a fan of leaning blades, some carrying a plume."""
    y = patio_y(x, z) - .06; col = LEAVES[kind]; y0, y1 = SHEETS["DB_TrimMetal"][1]["WOOD"]; v0, v1 = 1 - (y1 - 8) / N, 1 - (y0 + 8) / N
    for i in range(n):
        t = i * 2.4 + x; r = h * RNG.uniform(.22, .50); k = RNG.uniform(.78, 1.08) * h; a = V(x + .09 * math.cos(t), y, z + .09 * math.sin(t)); m = a + V(r * .42 * math.cos(t), k * .66, r * .42 * math.sin(t)); b = a + V(r * math.cos(t), k * .90, r * math.sin(t)); s = V(-math.sin(t), 0, math.cos(t)) * .055
        emit("DB_TrimMetal", [a - s * .7, a + s * .7, m + s, m - s, b], [(.1, v0), (.12, v0), (.12, .5 * (v0 + v1)), (.1, .5 * (v0 + v1)), (.11, v1)], [mul(col, .55), mul(col, .55), col, col, mul(col, 1.25)], [(0, 1, 2, 3), (3, 2, 4), (1, 0, 3, 2), (2, 3, 4)], True)
    if plume:
        for i in range(3): t = i * 2.1 + z; a = V(x + .12 * math.cos(t), y + h * .55, z + .12 * math.sin(t)); tube("WOOD", a, a + V(.10 * math.cos(t), h * .78, .10 * math.sin(t)), .055, 0, 3, LEAVES["straw"])


def stone(c, rx, ry, n=7):
    """Basalt boulder."""
    c = V(*c); y0, y1 = SHEETS["DB_RoofGround"][1]["CONC"]; v = lambda h: 1 - (y0 + 20 + (y1 - y0 - 40) * (.5 - .4 * h)) / N; P, uv, cl = [], [], []; col = srgb(136, 132, 128)
    for h, k, sh in ((-.62, .96, .6), (.10, 1.0, .9), (.66, .62, 1.1)):
        for i in range(n): r = k * RNG.uniform(.82, 1.14); t = 2 * math.pi * i / n; P.append(c + V(rx * r * math.cos(t), ry * (h + RNG.uniform(-.12, .12)), rx * .72 * r * math.sin(t))); uv.append((.3 + abs(2 * i / n - 1) * rx * .3, v(h))); cl.append(mul(col, sh))
    P.append(c + UP * ry * .9); uv.append((.32, v(1.0))); cl.append(mul(col, 1.2)); emit("DB_RoofGround", P, uv, cl, [(a * n + i, (a + 1) * n + i, (a + 1) * n + (i + 1) % n, a * n + (i + 1) % n) for a in (0, 1) for i in range(n)] + [(2 * n + i, 3 * n, 2 * n + (i + 1) % n) for i in range(n)])


def garland(x, z0, z1, y, drop, k=0):
    """Marigold swag, three strands deep in the photograph, two here."""
    for j, (d, c) in enumerate(((drop, MARI), (drop * .72, srgb(248, 226, 168)))):
        P = [V(x + .05 * j, y - d * 4 * t * (1 - t), z0 + (z1 - z0) * t) for t in np.linspace(0, 1, 6)]
        for i, (a, b) in enumerate(zip(P, P[1:])): tube("LEAF", a, b, .06, .06, 3, mul(c, 1.9 if (i + k) % 2 else 1.5))


def trellis(p0, p1, h, n, vine=False):
    """Rust-steel screen: posts and flat rails, as either side of the theater's west entry."""
    w = xwall(p0, p1); y = patio_y(*w.xz(w.L / 2)) - .05
    for i in range(n + 1): u = w.L * i / n; tube("STEEL", w.p(u, y, 0), w.p(u, y + h, 0), .034, .034, 4, RUST)
    for k in range(3): v = y + h * (k + 1) / 3 - .03; [T("STEEL", w.r(0, w.L, v - .02, v + .02, .027 * g), RUST, w.n * g) for g in (-1, 1)]
    if vine:
        for i in range(n + 1): u = w.L * i / n; [blob(w.p(u + RNG.uniform(-.1, .1), y + v, RNG.uniform(-.08, .08)), .19 - .03 * j, .66, LEAVES["green" if (i + j) % 2 else "dark"], 4) for j, v in enumerate((.55, 1.6))]
    solid(w, 0, w.L, y, y + h, -.05, .05)


def bike_rail(x, z, yaw=0.0):
    """Bent square-bar stand in rusted steel."""
    R = rot_y(yaw); y = dem(x, z) + WALK; q = lambda a, h: V(x, y + h, z) + R @ V(a, 0, 0); tube("STEEL", q(-.36, -.05), q(-.36, .86), .028, .028, 4, RUST); tube("STEEL", q(.36, -.05), q(.36, .70), .028, .028, 4, RUST); tube("STEEL", q(-.36, .86), q(.36, .70), .028, .028, 4, RUST); mark("PROP", q(0, .42), R, (.76, .86, .08))


def pergola():
    """Fir posts in three rows, rafters running up to the theater, braces, purlins, clear sheets."""
    F, n = FIR, 5; xs = np.linspace(PX[0], PX[1], n + 1); zs = (PZ[0] + .12, sum(PZ) / 2, PZ[1] - .12); Y = lambda z: P_Y + PH[0] + (PH[1] - PH[0]) * (z - PZ[0]) / (PZ[1] - PZ[0])
    for x in xs:
        for z in zs: post(x, z, P_Y, Y(z)); mark("POLE", (x, P_Y - .05, z), None, (.16, 2.7, .16)); tube("STEEL", (x, P_Y, z), (x, P_Y + .16, z), .115, .115, 4, BLACK)
        a, b = V(x, Y(PZ[0] - .25), PZ[0] - .25), V(x, Y(PZ[1] + .2), PZ[1] + .2); up = UP * .20
        for g in (-.05, .05): T("WOOD", [a + V(g, 0, 0), b + V(g, 0, 0), b + V(g, 0, 0) + up, a + V(g, 0, 0) + up], F, (g, 0, 0), (0, 0, 1))
        T("WOOD", [a + V(-.05, 0, 0), a + V(.05, 0, 0), b + V(.05, 0, 0), b + V(-.05, 0, 0)], mul(F, .8), -UP, (0, 0, 1))
        for e, o in ((a, (0, 0, -1)), (b, (0, 0, 1))): T("WOOD", [e + V(-.05, 0, 0), e + V(.05, 0, 0), e + V(.05, 0, 0) + up, e + V(-.05, 0, 0) + up], F, o)
        for z, s in ((zs[0], 1), (zs[1], -1), (zs[1], 1), (zs[2], -1)): tube("WOOD", (x, Y(z) - .62, z + s * .06), (x, Y(z + s * .62) + .02, z + s * .62), .055, .055, 3, F)
    for z in zs: box("WOOD", ((PX[0] + PX[1]) / 2, Y(z) - .09, z), (PX[1] - PX[0] + .5, .18, .09), F, skip="")
    for z in np.linspace(PZ[0] - .15, PZ[1] + .1, 9): box("WOOD", ((PX[0] + PX[1]) / 2, Y(z) + .235, z), (PX[1] - PX[0] + .6, .07, .05), F, skip="t")
    p = [(PX[0] - .3, Y(PZ[0] - .25) + .285, PZ[0] - .25), (PX[1] + .3, Y(PZ[0] - .25) + .285, PZ[0] - .25), (PX[1] + .3, Y(PZ[1] + .2) + .285, PZ[1] + .2), (PX[0] - .3, Y(PZ[1] + .2) + .285, PZ[1] + .2)]; glass(p, UP, "DB_GlassRoof")
    c = (V(*p[0]) + V(*p[2])) / 2; s = unit(V(*p[3]) - V(*p[0])); mark("BOX", c - UP * .12, np.c_[V(1, 0, 0), np.cross(s, V(1, 0, 0)), s], (PX[1] - PX[0] + .6, .30, float(np.linalg.norm(V(*p[3]) - V(*p[0])))))
    for i, x in enumerate((xs[0] + .06, xs[2], xs[3], xs[4])):
        for z0, z1 in ((zs[1] + .25, zs[1] + 1.35), (zs[1] + 1.45, zs[2] - .2)) if i == 0 else ((zs[0] + .3, zs[1] - .3),): garland(x + .09, z0, z1, Y(z0) - .02, 1.0 - .2 * (i % 2), i)
    for i, x in enumerate((xs[:-1] + xs[1:]) / 2): festoon((x, Y(PZ[0]) + .12, PZ[0]), (x, Y(PZ[1]) + .12, PZ[1]), 8, .22, 3, k0=i)
    return xs, zs, Y


def build_patio():
    global OBJ
    OBJ = "DivBollywood_Patio"
    X, Z = np.linspace(HX0 + .02, HX1 - .02, 7), (656.75, 658.2, 659.6, 667.38)
    for a, b in zip(X, X[1:]):
        for c, d in zip(Z, Z[1:]): T("CONC", [(x, patio_y(x, z) + .012, z) for x, z in ((a, d), (b, d), (b, c), (a, c))], (WHITE, mul(WHITE, .93))[int(c * 2 + a * 3) % 2], UP)
    for a, b in zip(Z, Z[1:]): xm = (HX0 + HX1) / 2; slope_slab((xm, patio_y(xm, a) + .012, a), (xm, patio_y(xm, b) + .012, b), HX1 - HX0)
    w = xwall((HX0, 667.35), (HX0, 656.75)); w = w if w.n[0] < 0 else xwall((HX0, 656.75), (HX0, 667.35)); n = 8
    for i in range(n): a, b = w.L * i / n, w.L * (i + 1) / n; T("PLINTH", [w.p(a, dem(*w.xz(a)) - .3, 0), w.p(b, dem(*w.xz(b)) - .3, 0), w.p(b, patio_y(*w.xz(b)) + .012, 0), w.p(a, patio_y(*w.xz(a)) + .012, 0)], WHITE, w.n)
    mz = 657.55; M = np.linspace(-946.7, -933.3, 6)     # planting strip along the sidewalk
    for a, b in zip(M, M[1:]): T("MULCH", [(a, patio_y(a, mz + .62) + .05, mz + .62), (b, patio_y(b, mz + .62) + .05, mz + .62), (b, patio_y(b, mz - .62) + .05, mz - .62), (a, patio_y(a, mz - .62) + .05, mz - .62)], WHITE, UP)
    xs, zs, Y = pergola()
    for i in range(5):                                  # long tables between the frames; one bay is left open on the theater side
        x = (xs[i] + xs[i + 1]) / 2
        for k, z in enumerate((660.55, 663.20)):
            if (i, k) == (0, 1): continue
            picnic(x, P_Y, z, math.pi / 2, 2.1); tube("PAINT", (x + .1, P_Y + .765, z + .4), (x + .1, P_Y + .90, z + .4), .05, .05, 5, srgb(238, 204, 52), True); [tube("METAL", (x + .1 + .02 * s, P_Y + .88, z + .4), (x + .1 + .05 * s, P_Y + .99, z + .4 + .02 * s), .008, .008, 3, CHROME) for s in (-1, 1)]
    for x, k in ((-938.3, 0), (-936.9, 1)):             # bistro sets in front of the glazed overhead door (the brief's; not in the photographs)
        z = 666.0; p = V(x, P_Y, z); tube("PAINT", p + UP * .71, p + UP * .74, .33, .33, 9, (TEAL, ORANGE)[k], True); tube("STEEL", p, p + UP * .71, .03, .03, 4, BLACK); tube("STEEL", p, p + UP * .03, .22, .20, 6, BLACK, True); tube("PAINT", p + UP * .74, p + UP * .83, .035, .03, 5, MARI, True); mark("PROP", p + UP * .37, None, (.66, .74, .66))
    for x, y_, c in ((-938.85, math.pi / 2, MARI), (-937.68, -math.pi / 2, TEAL), (-936.35, -math.pi / 2, MARI)): chair(x, P_Y, 666.0, y_, c, mul(c, .8))
    # rusted picket rail with its leaning bars, from the 2013 elevation; gap at the west end, where people walk in
    f = xwall((-933.1, 658.25), (-946.9, 658.25)); y = lambda u: patio_y(*f.xz(u))
    for i in range(28): u = .1 + (f.L - .2) * i / 27; l = RNG.uniform(-.10, .10); A, B = f.p(u, y(u) - .05, 0), f.p(u + l, y(u) + .98, 0); tube("STEEL", A, B, .016, .016, 3, RUST)
    for v in (.98,): [tube("STEEL", f.p(a, y(a) + v, 0), f.p(b, y(b) + v, 0), .024, .024, 4, RUST) for a, b in zip(np.linspace(0, f.L, 4), np.linspace(0, f.L, 4)[1:])]
    solid(f, 0, f.L, P_Y - .3, P_Y + 1.0, -.06, .06)
    for x, z, r, h in ((-944.6, 657.55, .85, .62), (-937.3, 657.5, .95, .72), (-934.4, 657.6, .6, .5)): stone((x, patio_y(x, z) + h * .35, z), r, h); mark("PROP", (x, patio_y(x, z) + h * .5, z), None, (r * 1.5, h * 1.3, 1.0))
    for i, (x, h) in enumerate(((-946.2, 1.25), (-943.3, 1.5), (-942.3, 1.3), (-941.1, 1.55), (-939.9, 1.35), (-938.7, 1.5), (-935.6, 1.5), (-933.6, 1.3))): tuft(x, 657.6 + .15 * (i % 2), h, "reed" if i % 3 else "lime", 7, i % 2 == 1)
    for x, k in ((-945.6, "flower"), (-941.7, "green"), (-940.5, "flower"), (-939.3, "green"), (-936.2, "dark")): blob((x, patio_y(x, 657.15) + .18, 657.15), .30, .28, LEAVES[k], 5)
    trellis((-948.45, 657.9), (-948.45, 661.0), 2.95, 6, True); trellis((-948.72, 664.95), (-948.72, 667.1), 2.75, 5); [bike_rail(-949.75, z, math.pi / 2) for z in (657.9, 659.2, 660.5)]
    # two leaning A-frames carry the festoons across to the lamps on the wall
    hooks = [W_HN.p(u, P_Y + 4.08, .12) for u in (6.72, 11.42)]; tops = []
    for x in (-944.9, -936.0):
        t = V(x, P_Y + 4.15, 658.45); [tube("STEEL", (x + s, patio_y(x, 658.45) - .05, 658.45), t + V(s * .1, 0, 0), .035, .03, 4, RUST) for s in (-.42, .42)]; tube("STEEL", t - V(.12, 0, 0), t + V(.12, 0, 0), .035, .035, 4, RUST, True, None, True); tops.append(t); mark("POLE", (x, P_Y - .2, 658.45), None, (.5, 4.2, .12))
    for i, (a, b) in enumerate(((tops[1], hooks[0]), (tops[0], hooks[0]), (tops[1], hooks[1]), (tops[0], hooks[1]))): festoon(a, b, 11, .45, 4, k0=i)
    for x, z, s in ((-945.2, 666.75, 0), (-935.95, 666.85, 1), (-933.1, 664.0, 2)): box("STEEL", (x, P_Y + .24, z), (.62, .48, .46), RUST); blob((x, P_Y + .66, z), .36, .34, LEAVES["green" if s else "dark"], 6); mark("PROP", (x, P_Y + .3, z), None, (.62, .6, .46))
    menu_board(-945.45, 659.0)


def menu_board(x, z):
    a = xwall((x - .30, z), (x + .30, z)); b = xwall((x + .30, z - .02), (x - .30, z - .02)); y = P_Y; [S("MENU", q.r(.03, .57, y + .82, y + 1.63, .012)) for q in (a, b)]; box("WOOD", (x, y + 1.22, z - .01), (.66, .90, .02), FIR, skip=""); [box("WOOD", (x + s, y + .60, z - .01), (.06, 1.2, .06), FIR, skip="b") for s in (-.30, .30)]


def sandwich_board(x, z, yaw, reg):
    """A-board on the sidewalk, a picture on either side."""
    R = rot_y(yaw); y = walk(x, z); q = lambda a, h, s: V(x, y + h, z) + R @ V(a, 0, s)
    for s in (1, -1): S(reg, [q(-.30 * s, .02, .24 * s), q(.30 * s, .02, .24 * s), q(.30 * s, .92, .03 * s), q(-.30 * s, .92, .03 * s)]); T("PAINT", [q(.30 * s, .02, .235 * s), q(-.30 * s, .02, .235 * s), q(-.30 * s, .92, .025 * s), q(.30 * s, .92, .025 * s)], BLACK, R @ V(0, 0, -s))
    for a in (-.30, .30): T("PAINT", [q(a, .02, .24), q(a, .92, .03), q(a, .92, -.03), q(a, .02, -.24)], BLACK, R @ V(a, 0, 0))
    mark("PROP", (x, y + .46, z), R, (.6, .92, .5))


def build_sidewalk():
    """Furniture that stands on the sidewalks in the photographs, clear of the kerbs."""
    global OBJ
    OBJ = "DivBollywood_Patio"
    sandwich_board(-930.9, 655.7, math.pi / 2 + .2, "AFRAME"); sandwich_board(-915.2, 655.6, math.pi / 2 - .1, "AFRAME"); sandwich_board(-938.0, 640.3, .5, "RUDYA")
    for x in (-954.4, -952.2, -950.0): picnic(x, walk(x, 639.95), 639.95, 0, 1.35, srgb(70, 62, 58))
    w = xwall((-956.1, 641.35), (-949.2, 641.35)); g = walk(*w.xz(w.L / 2)); w.b("PLINTH", 0, w.L, g - .35, g + .52, -.42, 0, WHITE); w.q("PLINTH", 0, w.L, g - .35, g + .52, -.42, WHITE, True); solid(w, 0, w.L, g - .3, g + .52, -.42, 0, "PROP")      # cast seat wall in front of Esan Thai
    for x in (-874.9, -872.6, -868.6): z = LGZ + 1.05; picnic(x, walk(x, z), z, 0, 1.6, srgb(140, 104, 74))
    for x, z in ((TXM - .35, TZF + .35), (TXG - .35, TZF + .45)): y = walk(x, z); box("PAINT", (x, y + .24, z), (.44, .50, .44), srgb(40, 42, 46)); blob((x, y + .92, z), .30, .55, LEAVES["dark"], 6); mark("PROP", (x, y + .4, z), None, (.44, .8, .44))
    for i in range(3): x = (-905.6, -903.3, -894.6)[i]; picnic(x, walk(x, 655.55), 655.55, 0, 1.6, srgb(160, 122, 86))
    bicycle(-950.05, walk(-950.05, 659.55), 659.55, math.pi / 2 - .06, srgb(226, 224, 214))


# ------------------------------------------------------------------------------------------------ colliders
def colliders():
    w = W_HN; d0, d1 = DOOR_R; top = Y_HALL; solid(w, 0, d0, Y_SKIRT, top, -.3, 0); solid(w, d1, w.L, Y_SKIRT, top, -.3, 0); solid(w, d0, d1, P_Y + 2.13, top, -.3, 0); [solid(q, 0, q.L, Y_SKIRT, top, -.3, 0) for q in (W_HW, W_HS)]
    for q, t in ((W_DN, Y_GREY), (W_DW, Y_GREY), (W_CN, Y_CREAM), (W_CE, Y_CREAM)): solid(q, 0, q.L, Y_SKIRT, t, -.3, 0)
    for q, t in WALLS: solid(q, 0, q.L, Y_SKIRT, t, -.3, 0)
    w = xwall((HX1, HZ1), (HX1, HZ0)); solid(w, 0, w.L, Y_SKIRT, Y_HALL, -.15, .15)
    for p0, p1, v0, t in (((TXG, TZF), (TXE, TZF), Y_SKIRT, T_TOP), ((TXM, TZF), (TXG, TZF), T_G + 2.83, T_TOP), ((TXW, TZW1), (TXG, TZW1), Y_SKIRT, T_TOP), ((TXG, TZW1), (TXG, TZF), Y_SKIRT, T_TOP), ((TXW, TZW0), (TXW, TZW1), Y_SKIRT, T_TOP), ((RX0, RZ1), (RX1, RZ1), Y_SKIRT, R_TOP), ((LGX, LGZ), (LX1, LGZ), Y_SKIRT, SOF), ((LGX, LZ0), (LGX, LGZ), Y_SKIRT, SOF),
                          ((LX0, COURT_Z[1]), (LX0, LZ1 - 1.75), SOF, TOWT), ((LX0, LZ0), (LX0, COURT_Z[0]), SOF, TOWT)): w = xwall(p0, p1); solid(w, 0, w.L, v0, t, -.3, 0)
    for x0, x1, tall in PLATES: w = xwall((x0, LZ1), (x1, LZ1)); b = 2.35 if tall else w.L - 2.95; t = TOWT if tall else LOWT; a0, a1, r0, r1 = (b, w.L, 0, b) if tall else (0, 2.95, 2.95, w.L); solid(w, a0, a1, SOF, t, -.3, 0); solid(w, r0, r1, SOF, DECK, -1.9, 0, "FLOOR"); solid(w, r0, r1, DECK, t, -2.1, -1.8)
    for w, a, b, f, d in FLOORS: solid(w, a, b, f - .3, f, -d, .05, "FLOOR")
    mark("FLOOR", ((C_COURT[0] + C_COURT[1]) / 2, C_COURT[2] - .1, 684.65), None, (C_COURT[1] - C_COURT[0], .2, 6.4))


C_COURT = (-922.9, -916.5, max(dem(x, z) for x in (-922.9, -916.5) for z in (681.4, 687.8)) + .08)


def build():
    build_theater(); build_dining_room(); build_grey_half(); build_cream_half(); build_grocery_rear(); build_thai(); build_barber(); build_lofts(); build_patio(); build_sidewalk(); colliders(); clean(); return check_geometry()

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

    def outline(s, text, track=0.0):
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
                    else: m, b = np.array(q[j + 1][:2], float), np.array(q[j + 2][:2], float); P += [a * (1 - t) ** 2 + 2 * m * t * (1 - t) + b * t * t for t in np.linspace(0, 1, 9)[:-1]]; j += 2
                out.append(np.array(P) / s.em + (pen, 0))
            pen += s.adv(g) / s.em + track
        return out
FONTS = {"slab": (["Rockwell.ttc", "Georgia Bold.ttf", "DejaVuSerif-Bold.ttf"], 2), "heavy": (["Arial Black.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "ariblk.ttf"], 0), "sans": (["Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"], 0), "cond": (["DIN Condensed Bold.ttf", "Arial Narrow Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"], 0),
         "round": (["Arial Rounded Bold.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"], 0), "script": (["Brush Script.ttf", "Georgia Bold Italic.ttf", "DejaVuSans-Bold.ttf", "ariali.ttf"], 0), "impact": (["Impact.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "impact.ttf"], 0), "futura": (["Futura.ttc", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"], 2)}


def font(k):
    if isinstance(FONTS[k], tuple): FONTS[k] = Font(*FONTS[k])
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


# ------------------------------------------------------------------------------------------------ signage sheet
def ring(s, x, y, r0, r1, sx=1.0):
    return np.clip(s.disc(x, y, r1 * sx, r1) - s.disc(x, y, r0 * sx, r0), 0, 1)


def tex_signage():
    s = Sheet(SREG); g = np.random.default_rng(3010); gold, char = (246, 190, 50), (52, 52, 58); t = lambda f, b, x, y, w, h, c, e=.3, up=False, track=0.0, fit=True: s.paint(s.text(f, b, x, y, w, h, track, fit, up), c, e, .9)
    # D STREET blade: gold letters on charcoal, a coral shadow behind the D, glowing as they do at dusk
    for c in "STRE": s.use("T_" + c, char, .10); s.rect(0, 0, 256, 6, (26, 26, 30)); s.rect(0, 162, 256, 6, (26, 26, 30)); t("cond", c, 60, 22, 136, 124, gold, .85)
    s.use("T_D", char, .10); t("round", "D", 66, 62, 150, 142, (226, 96, 62), .6); t("round", "D", 54, 52, 150, 142, gold, .9)
    s.use("VILLAGE", char, .10); t("round", "D", 34, 48, 70, 84, (226, 96, 62), .6); t("round", "D", 28, 42, 70, 84, gold, .9); t("cond", "STREET", 116, 50, 220, 72, gold, .9); t("script", "Village", 104, 130, 236, 96, gold, .9)
    for k, n in (("N3010", "3010"), ("N3050", "3050"), ("N3111", "3111")): s.use(k, (30, 32, 36)); t("sans", n, 30, 14, 196, s.ht - 28, (242, 242, 238), .45)
    # Eb & Bean: the bear in a bobble hat
    def bear(x, y, r, hat):
        for q in (-1, 1): s.ball(x + q * r * .74, y - r * .50, r * .26, r * .26, (232, 236, 234), .3, 0, .8)
        s.ball(x, y, r, r * .92, (246, 248, 246), .35, 0, .85); s.ball(x, y + r * .34, r * .46, r * .36, (226, 232, 232), .35, 0, .9); s.ball(x, y + r * .20, r * .17, r * .12, (36, 38, 42), 0, .1, .9); [s.ball(x + q * r * .36, y - r * .10, r * .09, r * .09, (36, 38, 42), 0, .1, .9) for q in (-1, 1)]
        yy, xx = np.mgrid[0:s.ht, 0:s.w] + .5; m = np.clip(1.5 - np.maximum(np.hypot((xx - x) / (r * .78), (yy - y + r * .42) / (r * 1.0)) * 8 - 7, (yy - y + r * .42) / 3), 0, 1); s.paint(m, hat, .4); s.rect(x - r * .84, y - r * .60, r * 1.68, r * .24, np.array(hat) * .82, .35); s.ball(x, y - r * 1.44, r * .22, r * .22, np.clip(np.array(hat) * 1.1, 0, 255), .4, 0, .8)
    s.use("EBBLADE", (44, 150, 158), .30); bear(128, 138, 64, (236, 142, 74)); t("round", "Eb & Bean", 24, 222, 208, 44, (250, 250, 246), .6); s.use("BEAR", (104, 105, 116)); bear(96, 116, 56, (240, 214, 110))
    s.use("EBSTRIP", (44, 150, 158), .30); t("cond", "LOCAL ORGANIC", 24, 16, 336, 38, (250, 250, 246), .6); t("cond", "FROZEN YOGURT", 24, 60, 336, 38, (250, 250, 246), .6)
    s.use("CHURCHGATE", (232, 220, 190), .30); t("slab", "Churchgate Station", 18, 18, 348, 44, (54, 42, 38), 0); t("cond", "INDIAN SUPPER CLUB", 90, 72, 204, 20, (150, 60, 50), 0)
    s.use("TACOSIGN", (238, 236, 228), .35); s.rect(0, 0, 288, 288, (40, 40, 42)); s.rect(8, 8, 272, 272, (240, 238, 230), .35); t("script", "Tight", 40, 44, 208, 96, (34, 34, 36), 0); t("script", "Tacos", 40, 146, 208, 90, (34, 34, 36), 0); s.rect(60, 244, 168, 5, (34, 34, 36))
    def shield(k, w, h):
        s.use(k, (150, 44, 34), .25); s.grain(.3, 9); s.paint(s.rrect(w * .08, h * .22, w * .84, h * .46, 18), (232, 172, 50), .45); s.paint(s.rrect(w * .11, h * .26, w * .78, h * .38, 14), (34, 56, 92), .3); t("impact", "IMPERIAL", w * .14, h * .32, w * .72, h * .26, (250, 244, 226), .6); t("cond", "BOTTLE SHOP & TAPROOM", w * .12, h * .74, w * .76, h * .12, (250, 236, 200), .5)
    shield("IMPERIAL", 288, 320); shield("IMPWIN", 512, 256)
    # Rudy's roof sign: white enamel, rust running from every seam
    s.use("RUDYS", (236, 232, 220), .28); n = noise(352, 832, 1.0, 2.36, 1.2, .5, seed=71); e = np.minimum(np.minimum(np.mgrid[0:352, 0:832][1], 831 - np.mgrid[0:352, 0:832][1]), np.minimum(np.mgrid[0:352, 0:832][0], 351 - np.mgrid[0:352, 0:832][0])); t("impact", "RUDY'S", 60, 34, 560, 200, (28, 28, 30), 0); t("script", "Barbershop", 400, 222, 390, 104, (28, 28, 30), 0)
    m = np.clip((n - .40 - e / 190.0) * 7, 0, 1); s.paint(m * .8, (140, 72, 36), 0); s.R[:] = .5 + .4 * m
    s.use("RUDYA", (244, 244, 240), .10); s.rect(0, 0, 256, 26, (60, 150, 90)); t("cond", "OPEN", 60, 46, 136, 44, (60, 150, 90), 0); t("cond", "FOR BUSINESS", 40, 96, 176, 26, (60, 150, 90), 0); t("impact", "RUDY'S", 24, 156, 208, 80, (30, 30, 32), 0); s.rect(24, 262, 208, 54, (196, 60, 52)); t("cond", "CUTS & COLOR", 40, 274, 176, 30, (250, 250, 246), 0); t("sans", "WALK-INS WELCOME", 34, 336, 188, 16, (60, 60, 64), 0)
    s.use("ESAN", (22, 22, 24), .05); s.paint(ring(s, 144, 144, 124, 132), (240, 236, 224), .5); t("script", "Esan", 50, 62, 190, 84, (250, 246, 236), .9); t("script", "Thai", 80, 146, 140, 78, (250, 246, 236), .9)
    s.use("ESANNEON", (16, 14, 16)); glow = blur(ring(s, 128, 128, 98, 104) + s.text("script", "Esan", 48, 60, 160, 66) + s.text("script", "Thai", 66, 130, 124, 62), 7); s.M[:] += glow[..., None] * np.array([.9, .12, .06]); s.paint(ring(s, 128, 128, 98, 104), (255, 92, 60), 1.0); t("script", "Esan", 48, 60, 160, 66, (255, 110, 74), 1.0); t("script", "Thai", 66, 130, 124, 62, (255, 110, 74), 1.0)
    s.use("SLIDER", (18, 18, 20), .03); s.paint(s.disc(176, 176, 164), (24, 24, 26), .03); s.paint(ring(s, 176, 176, 152, 160), (240, 238, 230), .55); s.paint(s.disc(176, 176, 112), (240, 238, 230), .55)
    t("impact", "PDX", 120, 22, 112, 38, (240, 238, 230), .55); t("impact", "SLIDERS", 96, 294, 160, 36, (240, 238, 230), .55); s.ball(176, 142, 66, 42, (40, 40, 42), .05, 0, .9); s.rect(104, 150, 144, 22, (240, 238, 230), .55); s.rect(112, 158, 128, 30, (40, 40, 42), .05); t("impact", "DIVISION", 118, 160, 116, 26, (240, 238, 230), .6); s.rect(116, 196, 120, 12, (40, 40, 42), .05); s.rect(122, 214, 108, 22, (40, 40, 42), .05)
    s.use("KANJISIGN", (20, 22, 24), .03); s.ball(104, 100, 66, 66, (240, 238, 230), .5, 0, .95); s.ball(104, 100, 54, 54, (20, 22, 24), 0, 0, .95); s.rect(40, 62, 128, 16, (240, 238, 230), .5); [s.ball(104 + 22 * q, 98, 6, 6, (240, 238, 230), .5, 0, .95) for q in (-1, 1)]; s.rect(86, 122, 36, 6, (240, 238, 230), .5); t("futura", "KANJI", 192, 48, 262, 100, (244, 242, 236), .7); t("cond", "FUSION", 482, 58, 190, 38, (244, 242, 236), .7); t("cond", "RESTAURANT", 482, 104, 190, 38, (244, 242, 236), .7)
    s.use("WAXX", (26, 26, 28), .03); t("futura", "URBAN", 30, 24, 292, 52, (250, 250, 250), 1.0); t("futura", "WAXX", 30, 90, 292, 54, (250, 250, 250), 1.0)
    # menus and boards
    s.use("MENU", (246, 236, 214), .32); s.rect(0, 0, 256, 78, (196, 52, 44), .35); t("slab", "BOLLYWOOD", 24, 14, 208, 26, (250, 240, 214), .6); t("slab", "THEATER", 50, 46, 156, 22, (250, 240, 214), .6)
    for k, b in enumerate(("VADA PAV", "KATI ROLL", "BHEL PURI", "DAHI PAPRI", "GOAN SHRIMP", "PORK VINDALOO", "SAAG PANEER", "THALI MEALS", "MANGO LASSI")): y = 96 + 31 * k; t("cond", b, 18, y, min(168, 15 * len(b)), 19, (70, 36, 34), 0); s.rect(206, y + 3, 30, 12, (196, 52, 44), .2)
    s.use("SPECIALS", (34, 42, 38), .08); s.rect(0, 0, 224, 10, (140, 96, 60)); s.rect(0, 310, 224, 10, (140, 96, 60)); [t("script", b, 26, 34 + 54 * k, 172, 36, ((250, 240, 200), (244, 176, 80), (170, 214, 210))[k % 3], .5) for k, b in enumerate(("Chai & Lassi", "Frankies", "Pav Bhaji", "Biryani", "Gulab Jamun"))]
    s.use("AFRAME", (244, 246, 244), .06)
    for i in range(46): x, y = g.uniform(0, 256), g.uniform(0, 384); c = ((70, 150, 226), (246, 196, 60), (238, 110, 90), (120, 200, 190), (150, 110, 200))[i % 5]; a = g.uniform(0, 3.14); s.line(x, y, x + 50 * math.cos(a), y + 50 * math.sin(a), 11, c, .05)
    s.paint(s.disc(128, 190, 92, 150), (250, 250, 246), .08); cone = [(84, 196), (172, 196), (132, 330), (124, 330)]; s.paint(fill((384, 256), [cone]), (216, 158, 92), .05); [s.line(84 + 15 * k, 196, 128 + (k - 3) * 3, 322, 2, (176, 118, 60)) for k in range(7)]; [s.ball(128 + 4 * (-1) ** k, 190 - 27 * k, 46 - 9 * k, 22 - 2 * k, (252, 250, 244), .15, .2, .8) for k in range(5)]
    # small parts
    s.use("DIAMOND", (70, 72, 78)); yy, xx = np.mgrid[0:128, 0:128] + .5; d = np.abs(xx - 64) + np.abs(yy - 64); s.H[:] = np.clip((62 - d) / 8, 0, 1) - .6 * np.clip(1 - np.abs(d - 34) / 6, 0, 1); s.A[:] *= (.7 + .5 * s.H)[..., None]; s.R[:] = .6; s.line(64, 40, 64, 88, 5, (40, 42, 46)); s.line(64, 64, 46, 50, 5, (40, 42, 46)); s.line(64, 64, 82, 50, 5, (40, 42, 46))
    s.use("TIN", (236, 206, 50), .2); s.ball(120, 66, 34, 26, (244, 142, 40), .3); t("slab", "MANGO", 20, 12, 90, 26, (30, 110, 60), .2)
    s.use("CUTS", (24, 24, 26), .03); t("cond", "CUTS & COLOR FOR EVERYONE", 8, 7, 304, 18, (240, 232, 212), .5)
    for n_, i in SWATCH.items():
        c, e = {"white": ((250, 250, 246), 1), "warm": ((255, 226, 176), 1), "black": ((14, 14, 16), 0), "ice": ((200, 226, 246), .10), "amber": ((255, 150, 40), 1), "red": ((214, 58, 46), .62), "cream": ((246, 242, 230), .30), "neon": ((255, 80, 50), 1), "green": ((60, 190, 110), .9), "blue": ((60, 130, 230), .9), "orange": ((255, 96, 36), .95), "gold": ((246, 190, 50), .8), "skyblue": ((74, 132, 204), .55), "lamp": ((255, 206, 128), 1), "sage": ((132, 158, 112), .24), "mustard": ((226, 176, 84), .26), "oxide": ((138, 46, 42), .22)}[n_]
        k = (slice(SW_Y, SW_Y + 64), slice(i * 64, i * 64 + 64)); s.a[k] = np.array(c) / 255; s.e[k] = np.array(c) / 255 * e; s.r[k] = .6
    return np.clip(s.a, .004, 1), normal_from(s.h, 2.0), np.dstack([np.ones((N, N)), s.r, np.zeros((N, N))]), np.clip(s.e, 0, 1)


# ------------------------------------------------------------------------------------------------ interior sheet
SPICE = [(206, 74, 40), (240, 176, 44), (150, 48, 40), (236, 224, 196), (64, 120, 66), (226, 122, 44), (110, 62, 44), (70, 120, 160), (244, 214, 90)]
FILMS = (("MIDNIGHT IN BOMBAY", (150, 30, 44), (246, 190, 70)), ("DIL KA RASTA", (24, 86, 110), (250, 214, 150)), ("MONSOON EXPRESS", (176, 74, 24), (250, 206, 120)), ("THE LAST SITAR", (70, 36, 96), (246, 150, 110)), ("CHAI & THUNDER", (30, 110, 70), (250, 226, 120)), ("RANI OF THE RAILS", (196, 44, 96), (250, 220, 190)))      # invented titles


def shelf(s, g, x0, x1, y1, hmax, em=.5, tall=.5):
    """A row of tins, jars, boxes and bottles standing on a line."""
    x = x0
    while x < x1 - 8:
        w = int(g.integers(9, 22)); h = int(hmax * g.uniform(tall, .95)); c = np.array(SPICE[int(g.integers(len(SPICE)))]); w = min(w, x1 - x); k = g.random()
        s.rect(x, y1 - h, w - 2, h, c, em, .7); s.rect(x, y1 - h, max(1, w * .22), h, np.clip(c * 1.25, 0, 255), em, .8); s.rect(x + 1, y1 - h * .66, max(1, w - 4), h * .32, (246, 238, 214) if k > .4 else np.clip(c * .55, 0, 255), em)
        if k > .7: s.rect(x + w * .25, y1 - h - 5, w * .4, 6, (60, 54, 50), em * .6)
        x += w


def film_poster(s, g, x, y, w, h, k):
    """Hand-painted film one-sheet: sunburst, two figures, a title across the foot."""
    title, c0, c1 = FILMS[k % 6]; c0, c1 = np.array(c0), np.array(c1); X, Y = int(x), int(y); w, h = int(w), int(h); s.rect(X - 4, Y - 4, w + 8, h + 8, (34, 26, 24), .1); yy, xx = np.mgrid[0:h, 0:w] + .5; a = np.arctan2(yy - h * .42, xx - w / 2); ray = (np.sin(a * 11) > 0) * np.clip(np.hypot(xx - w / 2, yy - h * .42) / h * 2, 0, 1)
    A = (c0 * (1 - .55 * ray[..., None]) + c1 * .55 * ray[..., None]) / 255 * (1.1 - .35 * yy / h)[..., None]; q = (slice(Y, Y + h), slice(X, X + w)); s.A[q] = np.clip(A, 0, 1); s.M[q] = np.clip(A, 0, 1) * .5; s.ball(X + w * .5, Y + h * .30, w * .30, w * .30, np.clip(c1 * 1.05, 0, 255), .55, 0, .9)
    for dx, sk, cl, hr in ((-.17, (196, 132, 92), (30, 40, 70), (24, 18, 18)), (.17, (214, 152, 110), (206, 40, 70), (34, 20, 20))):
        cx = X + w * (.5 + dx); s.ball(cx, Y + h * .66, w * .20, h * .22, cl, .45, 0, .5); s.ball(cx, Y + h * .36, w * .125, h * .115, hr, .2, .1, .7); s.ball(cx, Y + h * .39, w * .095, h * .095, sk, .5, .05, .6); s.rect(cx - w * .05, Y + h * .375, w * .035, 2, (30, 20, 20)); s.rect(cx + w * .02, Y + h * .375, w * .035, 2, (30, 20, 20))
    s.rect(X, Y + h * .76, w, h * .24, c0 * .55, .35); s.paint(s.text("slab", title, X + w * .06, Y + h * .79, w * .88, h * .11), np.clip(c1 * 1.1, 0, 255), .8); s.rect(X + w * .2, Y + h * .93, w * .6, 2, c1, .5)


def bulbs(s, g, x0, x1, y, n, sag=14):
    px = None
    for i in range(n + 1):
        t = i / n; x, q = x0 + (x1 - x0) * t, y + sag * 4 * ((t * 4) % 1) * (1 - (t * 4) % 1)
        if px: s.line(*px, x, q, 2, (30, 26, 24), .05)
        px = (x, q); s.ball(x, q + 5, 4, 5, ((255, 214, 140), (255, 150, 60), (255, 226, 170))[i % 3], 1.0, .5, .9)


def bazaar(s, g):
    """The dining room's far wall, 118 px to the metre, after the photograph: green market alcove with velvet curtains at the east (left),
    mezzanine rail hung with shirts, flags and banners, lit open kitchen in the middle, posters and family photographs to the west."""
    s.use("BAZAAR", (70, 52, 40), .22); W_, H = s.w, s.ht; yy = np.mgrid[0:H, 0:W_][0] / H; s.grain(.5, 21); s.rect(0, 0, W_, 150, (38, 30, 28), .12)
    for x in range(0, W_, 64): s.rect(x, 0, 5, 150, (54, 44, 40), .14)
    # market alcove
    s.rect(0, 190, 640, 300, (118, 146, 104), .42); s.A[190:490, 0:640] *= (1.1 - .3 * yy[190:490, 0:640])[..., None]
    for x in (40, 236): [s.rect(x + 9 * k, 204, 8, 252, np.array((136, 26, 40)) * (.7 + .4 * (k % 3) / 2), .36, .6) for k in range(7)]
    s.rect(40, 198, 260, 20, (150, 32, 46), .42); [s.ball(104 + i * 38, 262 + 62 * (i % 2), 17, 22, SPICE[(i * 2) % 9], .5, .05, .7) for i in range(4)]; s.rect(108, 360, 126, 96, (226, 214, 180), .55); s.paint(s.text("script", "Chai", 122, 380, 98, 50), (150, 40, 44), .2)
    for j in range(4): s.rect(326, 262 + 56 * j, 300, 7, (70, 48, 34), .3); shelf(s, g, 332, 620, 262 + 56 * j, 46, .60)
    s.rect(372, 178, 200, 34, (60, 44, 34), .25); s.paint(s.text("slab", "MARKET", 392, 182, 160, 26), (226, 190, 100), .8)
    # lit kitchen: steel, tile, pots, tickets, two cooks
    s.rect(660, 190, 760, 300, (236, 220, 186), .72); [s.rect(660, y, 760, 2, (190, 172, 140), .5) for y in range(206, 400, 16)]; [s.rect(x, 190, 2, 210, (190, 172, 140), .5) for x in range(660, 1420, 30)]; s.rect(660, 190, 760, 40, (170, 174, 174), .55); s.rect(660, 228, 760, 6, (90, 92, 94), .3)
    for i in range(15): x = 690 + 48 * i; s.line(x, 234, x, 250, 2, (70, 70, 72), .2); s.ball(x, 262, 15 + 4 * (i % 3), 12 + 3 * (i % 2), ((206, 210, 212), (200, 126, 70), (150, 154, 156))[i % 3], .5, .4, .5)
    s.rect(660, 318, 760, 8, (150, 154, 156), .5); shelf(s, g, 668, 1412, 318, 34, .66, .4); s.rect(660, 386, 760, 104, (160, 164, 166), .46)
    for x, c in ((860, (34, 48, 74)), (1210, (232, 232, 226))): s.ball(x, 364, 32, 50, c, .5, 0, .6); s.ball(x, 300, 17, 20, (176, 116, 82), .55, .05, .6); s.ball(x, 287, 18, 12, (30, 28, 30), .2, 0, .8)
    [s.ball(720 + 110 * i, 380, 30, 13, SPICE[i % 9], .6, .2, .6) for i in range(7)]; [s.rect(700 + 26 * i, 236, 15, 22, (250, 248, 238), .8) for i in range(6)]
    # mezzanine: mesh rail hung with what the photograph shows
    s.rect(0, 150, W_, 14, (126, 42, 40), .34); s.rect(0, 164, W_, 8, (84, 28, 28), .22); s.rect(0, 40, W_, 5, (60, 54, 52), .2); [s.rect(x, 40, 2, 110, (58, 52, 50), .18) for x in range(0, W_, 16)]; [s.rect(0, y, W_, 2, (58, 52, 50), .18) for y in range(52, 150, 16)]
    for i, c in enumerate(((30, 92, 62), (52, 96, 176), (196, 44, 48), (236, 200, 60))): x = 40 + 96 * i; s.rect(x + 14, 58, 44, 72, c, .46, .7); s.rect(x, 58, 72, 24, c, .46, .7); s.rect(x + 20, 84, 32, 8, (246, 244, 236), .55)
    x = 452; [s.rect(x, 54 + 24 * k, 130, 24, c, .55) for k, c in enumerate(((244, 142, 46), (248, 246, 240), (40, 132, 62)))]; s.paint(ring(s, x + 65, 90, 7, 10), (28, 46, 120), .5)
    s.rect(640, 50, 560, 92, (196, 44, 48), .50, .7); s.ball(704, 96, 37, 37, (246, 240, 224), .6, 0, .95); s.ball(704, 96, 29, 29, (34, 40, 52), .2, 0, .95); [s.line(704, 108, 704 + 24 * math.cos(a), 108 - 30 * math.sin(a), 3, (120, 200, 190), .6) for a in np.linspace(.4, 2.74, 7)]; s.paint(s.text("heavy", "STANDARD", 764, 62, 410, 44), (246, 206, 70), .8); s.paint(s.text("cond", "TRADING CO.  BOMBAY & PORTLAND", 764, 114, 410, 20), (250, 244, 226), .6)
    s.rect(1236, 62, 330, 62, (246, 240, 224), .55, .7); s.rect(1236, 62, 330, 7, (40, 110, 170), .6); s.rect(1236, 117, 330, 7, (214, 50, 50), .6); s.paint(s.text("heavy", "HORN OK PLEASE", 1254, 76, 294, 34), (214, 50, 50), .5)
    [s.rect(1600 + 66 * i, 56, 54, 82, SPICE[(i * 4 + 1) % 9], .46, .7) for i in range(6)]; [s.ball(1627 + 66 * i, 97, 15, 15, SPICE[(i * 4 + 3) % 9], .5, 0, .9) for i in range(6)]
    # west wall: posters over wainscot, a run of small family frames
    s.rect(1440, 190, 608, 300, (224, 168, 66), .46); s.rect(1440, 410, 608, 80, (96, 62, 42), .28); [s.rect(x, 410, 2, 80, (60, 38, 28), .15) for x in range(1440, 2048, 22)]; [film_poster(s, g, 1456 + 146 * i, 206, 124, 178, i) for i in range(4)]
    for i in range(18): x = 1462 + 32 * i; s.rect(x, 390, 24, 18, (40, 32, 28), .1); s.rect(x + 3, 392, 18, 14, (206, 190, 164), .5); s.ball(x + 12, 399, 4, 5, (96, 78, 66), .4)
    s.rect(0, 488, W_, 24, (44, 36, 32), .12); bulbs(s, g, 0, W_, 20, 56)


def tex_interior():
    s = Sheet(IREG); g = np.random.default_rng(1941); rows = SHEETS["DB_Interior"][1]
    for k, (h, hm, wm, _) in IBANDS.items():
        r = slice(*rows[k]); fine, mid = noise(h, N, hm, wm, .3, 4, seed=41 + h), noise(h, N, hm, wm, 1.3, .1, seed=42 + h); y, x = np.mgrid[0:h, 0:N]
        if k == "FLOOR": a = np.array([.40, .34, .29]) * (.62 + .60 * mid + .14 * fine)[..., None]; cr = np.clip(1 - np.abs(noise(h, N, hm, wm, 1.5, .2, 3, seed=5) - .5) / .006, 0, 1); a *= (1 - .5 * cr)[..., None]; e, ro = .55, .20 + .14 * mid      # polished concrete
        elif k == "CEIL": b = (y // 20); gr = noise(h, N, hm * 12, wm * .6, 1.0, .5, seed=44); a = np.array([.42, .28, .18]) * (.55 + .5 * gr + .25 * np.random.default_rng(2).random(8)[b])[..., None]; a[(y % 20) < 2] *= .35; e, ro = .50, .8                                  # fir decking
        elif k == "PLASTER": a = np.dstack([.90 + .06 * mid] * 3) * (1.02 - .12 * (y / h))[..., None]; a[-3:] *= .4; e, ro = .48, .85
        else: b = y // 24; q = np.random.default_rng(3).random((4, 12))[b, ((x + 91 * b) // 171) % 12]; gr = noise(h, N, hm * 14, wm * .5, 1.0, .5, seed=45); a = np.array([.60, .46, .36]) * (.50 + .45 * q + .5 * (gr - .3))[..., None]; a[(y % 24) < 2] *= .3; a[((x + 91 * b) % 171) < 2] *= .4; e, ro = .50, .7                # reclaimed planks
        s.a[r] = np.clip(a, 0, 1); s.e[r] = s.a[r] * e; s.r[r] = ro; s.h[r] = .5 + .2 * (fine - .5)
    bazaar(s, g)
    s.use("POSTERS", (224, 168, 66), .44); [film_poster(s, g, 14 + 191 * i, 14, 172, 258, i) for i in range(6)]
    s.use("MARKET", (84, 62, 46), .24); W_, H = s.w, s.ht
    for j in range(5): s.rect(0, 52 + 56 * j, W_, 7, (54, 38, 28), .2); shelf(s, g, 6, W_ - 6, 52 + 56 * j, 45, .56)
    for x in (0, 292, 592, W_ - 10): s.rect(x, 0, 10, H, (62, 44, 32), .2)
    def base(k, wall, floor, em=.46): s.use(k, wall, em); s.A[:] *= (1.1 - .3 * np.linspace(0, 1, s.ht))[:, None, None]; s.M[:] *= (1.1 - .35 * np.linspace(0, 1, s.ht))[:, None, None]; s.rect(0, s.ht - 26, s.w, 26, floor, .14); return s.w, s.ht
    W_, H = base("YOGURT", (206, 226, 222), (150, 142, 130)); s.rect(20, 60, 250, 88, (246, 248, 246), .7); [s.rect(34 + 60 * i, 72, 46, 64, ((244, 160, 120), (120, 200, 206), (246, 214, 110), (226, 130, 150))[i], .6, .7) for i in range(4)]; s.rect(0, 190, 300, 72, (44, 150, 158), .44); s.rect(0, 182, 306, 9, (246, 246, 242), .6); [s.ball(40 + 50 * i, 174, 15, 11, SPICE[i], .6, .2) for i in range(5)]
    [(s.rect(330 + 58 * i, 96, 50, 120, (196, 202, 204), .5, .7), s.rect(338 + 58 * i, 106, 34, 26, (60, 66, 72), .3), s.ball(355 + 58 * i, 158, 6, 9, (246, 246, 240), .8)) for i in range(3)]; s.ball(440, 52, 34, 30, (246, 214, 90), .8, .1, .8); [s.ball(60 + 90 * i, 24, 20, 9, (255, 240, 200), 1.0, 0, .9) for i in range(5)]
    W_, H = base("TACOS", (178, 190, 120), (74, 48, 36)); s.rect(0, 150, 512, 56, (244, 244, 238), .6); [s.rect(x, 150, 2, 56, (190, 190, 184), .4) for x in range(0, 512, 20)]; s.rect(0, 206, 512, 56, (120, 76, 46), .34); s.rect(0, 200, 512, 8, (190, 150, 100), .5)
    gl = blur(s.text("script", "Tight", 300, 44, 130, 46) + s.text("script", "Tacos", 320, 92, 130, 46), 6); s.M[:] += gl[..., None] * np.array([1.0, .1, .7]) * .9; [s.paint(s.text("script", b, x, y, 130, 46), (255, 120, 220), 1.0) for b, x, y in (("Tight", 300, 44), ("Tacos", 320, 92))]
    [s.rect(6 + 42 * i, 14 + 5 * (i % 3), 34, 30, ((60, 160, 210), (230, 70, 60), (250, 190, 50), (70, 170, 90), (240, 120, 180))[i % 5], .7, .6) for i in range(12)]; shelf(s, g, 20, 270, 146, 34, .6); [(s.rect(40 + 120 * i, 214, 80, 6, (206, 150, 96), .5), s.rect(76 + 120 * i, 220, 6, 42, (30, 30, 32), .1)) for i in range(4)]
    W_, H = base("TAPROOM", (120, 80, 52), (60, 44, 34), .36); s.rect(20, 40, 300, 150, (40, 32, 28), .2)
    for j in range(3): s.rect(20, 86 + 50 * j, 300, 5, (120, 84, 54), .3); shelf(s, g, 26, 314, 86 + 50 * j, 40, .55, .7)
    s.rect(340, 50, 150, 190, (210, 226, 232), .75); [shelf(s, g, 346, 484, 92 + 48 * j, 36, .8, .7) for j in range(4)]; s.rect(412, 50, 5, 190, (60, 62, 66), .2); s.rect(0, 196, 330, 66, (160, 104, 62), .36); s.rect(0, 190, 336, 8, (60, 42, 32), .3); [s.rect(60 + 22 * i, 150, 7, 42, SPICE[i % 9], .6, .8) for i in range(10)]; [s.ball(50 + 100 * i, 26, 14, 14, (255, 200, 110), 1.0, 0, .9) for i in range(5)]
    W_, H = base("BARBER", (222, 220, 212), (70, 66, 62))
    for i in range(4): x = 24 + 122 * i; s.rect(x, 54, 84, 106, (60, 46, 38), .2); s.rect(x + 5, 59, 74, 96, (176, 198, 206), .72, .9); s.rect(x - 4, 168, 92, 8, (96, 64, 44), .3); shelf(s, g, x, x + 84, 168, 16, .6); s.rect(x + 22, 196, 42, 32, (36, 36, 40), .12, .7); s.rect(x + 26, 172, 34, 30, (150, 40, 40), .3, .8); s.rect(x + 39, 228, 8, 30, (190, 194, 196), .4); [s.ball(x + 42, 40, 9, 9, (255, 236, 200), 1.0, 0, .9)]
    for j in range(7): s.rect(500, 60 + 14 * j, 12, 14, ((214, 50, 50), (248, 246, 240), (50, 80, 170))[j % 3], .7)
    W_, H = base("THAI", (110, 52, 40), (52, 38, 32), .36); [s.rect(x, 0, 3, 262, (70, 34, 28), .2) for x in range(0, 512, 42)]; s.rect(30, 50, 130, 86, (226, 176, 70), .5); [s.ball(95, 100 - 9 * k, 30 - 5 * k, 14, (176, 110, 40), .5, .2) for k in range(4)]; s.rect(200, 60, 280, 96, (40, 30, 28), .2); [shelf(s, g, 206, 474, 104 + 46 * j, 36, .6, .7) for j in range(2)]; s.rect(190, 176, 322, 86, (150, 96, 58), .36); s.rect(184, 170, 328, 8, (40, 30, 26), .2)
    [(s.rect(20 + 84 * i, 206, 62, 6, (170, 110, 64), .45), s.rect(46 + 84 * i, 212, 6, 50, (30, 28, 28), .1)) for i in range(2)]; [s.ball(60 + 98 * i, 30, 20, 15, (255, 170, 80), 1.0, .1, .9) for i in range(5)]
    W_, H = base("SLIDERS", (150, 104, 72), (70, 56, 48), .42); s.rect(150, 40, 210, 110, (28, 28, 30), .1); s.paint(s.text("impact", "PDX SLIDERS", 166, 54, 178, 34), (246, 240, 224), .9); [s.rect(168, 98 + 12 * k, 150 - 22 * (k % 3), 5, (236, 226, 200), .7) for k in range(4)]; s.rect(0, 176, 512, 86, (104, 66, 44), .32); s.rect(0, 168, 512, 9, (206, 190, 170), .5); [s.rect(x, 176, 2, 86, (70, 44, 30), .2) for x in range(0, 512, 26)]
    shelf(s, g, 380, 506, 120, 44, .6, .7); shelf(s, g, 10, 136, 120, 44, .6, .7); [s.ball(40 + 62 * i, 24, 15, 11, (255, 206, 130), 1.0, 0, .9) for i in range(8)]; [s.ball(70 + 90 * i, 190, 13, 24, SPICE[(i * 3) % 9], .4, 0, .6) for i in range(5)]
    W_, H = base("KANJI", (224, 198, 150), (90, 66, 48)); [s.rect(16 + 100 * i, 40, 78, 112, (196, 50, 44) if i % 2 else (30, 36, 44), .5, .7) for i in range(5)]; [s.ball(55 + 100 * i, 96, 24, 24, (246, 240, 224), .7, 0, .95) for i in range(5)]; s.rect(0, 180, 512, 82, (110, 66, 40), .34); s.rect(0, 174, 512, 7, (60, 38, 28), .3); [s.ball(50 + 102 * i, 22, 17, 17, (230, 60, 46), .9, .2, .7) for i in range(5)]
    W_, H = base("LOFT", (232, 214, 182), (150, 104, 66), .50); s.rect(30, 90, 90, 130, (120, 84, 60), .3); [shelf(s, g, 34, 116, 128 + 42 * j, 32, .5, .6) for j in range(3)]; s.rect(170, 176, 170, 62, (72, 96, 116), .36); s.rect(170, 150, 170, 34, (84, 110, 130), .38); s.rect(206, 60, 100, 64, (60, 90, 96), .45); s.ball(256, 96, 34, 18, (226, 170, 96), .6, 0, .8); s.line(410, 110, 410, 250, 4, (40, 38, 38), .1); s.ball(410, 100, 30, 20, (255, 224, 160), 1.0, 0, .95); s.ball(466, 190, 24, 40, (70, 110, 66), .4); s.rect(0, 0, 512, 12, (200, 184, 156), .4)
    W_, H = base("OFFICE", (206, 206, 200), (110, 104, 98), .34); s.rect(0, 0, 512, 10, (250, 248, 240), .8); [(s.rect(30 + 122 * i, 92, 92, 6, (170, 124, 80), .36), s.rect(44 + 122 * i, 58, 40, 30, (50, 70, 90), .5), s.rect(96 + 122 * i, 74, 16, 18, SPICE[i + 2], .4)) for i in range(4)]; [s.rect(20 + 90 * i, 18, 56, 30, SPICE[(i * 2 + 3) % 9], .4, .6) for i in range(6)]; s.rect(244, 10, 24, 124, (120, 124, 126), .3)
    # prayer-flag-bright paper bunting and family photographs over painted plaster
    s.use("BUNTING", (160, 150, 96), .36); [(s.rect(x, 30 + 6 * (i % 3), 30, 34, ((230, 70, 60), (250, 190, 50), (60, 160, 200), (70, 170, 90), (236, 110, 170), (246, 240, 224))[i % 6], .6, .7)) for i, x in enumerate(range(6, 1010, 36))]; bulbs(s, g, 0, 1024, 12, 34, 10); [(s.rect(14 + 50 * i, 92 + 8 * (i % 2), 38, 46, (44, 32, 26), .1), s.rect(18 + 50 * i, 96 + 8 * (i % 2), 30, 38, (212, 196, 168), .5), s.ball(33 + 50 * i, 112 + 8 * (i % 2), 7, 9, (110, 84, 68), .4)) for i in range(20)]
    W_, H = base("RUG", (176, 124, 84), (120, 110, 100), .40); [s.rect(x, 0, 3, 134, (130, 86, 56), .3) for x in range(0, 512, 32)]; s.rect(40, 24, 130, 84, (28, 30, 34), .1); s.paint(s.text("round", "D STREET", 52, 36, 106, 20), (246, 190, 50), .8); [s.rect(54, 64 + 9 * k, 90 - 14 * (k % 3), 4, (226, 220, 206), .6) for k in range(4)]; s.rect(210, 20, 90, 114, (70, 46, 34), .2); s.rect(216, 26, 78, 108, (226, 204, 160), .55); s.ball(400, 92, 30, 40, (80, 120, 74), .4); s.rect(330, 30, 30, 104, (190, 84, 46), .4)
    return np.clip(s.a, .004, 1), normal_from(s.h, 1.6), np.dstack([np.ones((N, N)), np.clip(s.r, .05, 1), np.zeros((N, N))]), np.clip(s.e, 0, 1)

def tex_stucco():
    """Painted stucco over board-formed concrete: trowel marks, hairline cracks, rain streaks. Neutral; the vertex colour paints it."""
    fine, mid, big = noise(N, N, 6, 6, .25, 25, seed=1), noise(N, N, 6, 6, 1.1, 1.0, 12, seed=2), noise(N, N, 6, 6, 1.5, .16, 1.5, seed=3); drag, drip = noise(N, N, 6, 36, .7, 1, seed=4), noise(N, N, 60, 6, .8, .4, seed=6)
    cr = np.clip(1 - np.abs(noise(N, N, 6, 6, 1.5, .25, 5, seed=5) - .5) / .0035, 0, 1) * np.clip((big - .56) * 9, 0, 1); y = np.mgrid[0:N, 0:N][0]; form = np.clip(1 - np.abs(y % 512 - 256) / 2.2, 0, 1) * np.clip((mid - .35) * 3, 0, 1)
    a = .90 + .07 * (fine - .5) + .10 * (big - .5) + .07 * (mid - .5) - .10 * np.clip((drip - .58) * 4, 0, 1) - .30 * cr - .05 * form; h = .50 * fine + .55 * mid + .25 * drag - 1.0 * cr - .5 * form
    return np.dstack([a, a * .995, a * .98]), h, .86 + .10 * (fine - .5), np.zeros((N, N))


def trim_band(k, h, hm, wm):
    """albedo, height, roughness, metal for one trim band."""
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 100 + 17 * s + len(k) * 7 + ord(k[0])); fine, mid = n(.3, 20, s=1), n(1.2, .4, s=2); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N))
    if k == "CEDAR":                                    # tight horizontal boards, 12 cm, butt joints and a little silvering
        B = 32; p = h / B; b = (y / p).astype(int); fy = y / p - b; r = np.random.default_rng(4); off = r.integers(0, 2048, B)[b]; j = ((x + off) % 683) < 2.5; tone = r.random((B, 3))[b, ((x + off) % 2048) // 683]; gr = noise(h, N, hm * 16, wm * .6, 1.0, .5, seed=63); gap = np.clip(1 - fy * p / 3.0, 0, 1)
        a = (.66 + .34 * tone * .8 + .42 * (gr - .5) + .08 * (fine - .5)) * (1 - .62 * gap) * np.where(j, .55, 1); return np.dstack([a, a * (.97 + .03 * mid), a * (.92 + .10 * mid)]), np.clip(fy * 6, 0, 1) * .8 + .15 * gr, .72 * one, 0
    if k == "LAP":                                      # lapped boards: each overhangs the next, so the lower edge throws a line
        B = 20; p = h / B; fy = (y / p) % 1; gr = noise(h, N, hm * 12, wm * .6, 1.0, .5, seed=64); sh = np.clip((fy - .86) / .10, 0, 1); a = (.88 + .08 * (gr - .5) + .05 * (mid - .5)) * (1 - .50 * sh) * (1 + .05 * (1 - fy)); return np.dstack([a] * 3), np.clip(1 - sh, 0, 1) * (.5 + .5 * fy), .58 + .08 * mid, 0
    if k == "CORR": w = .5 + .5 * np.cos(x / N * 2 * math.pi * 80); a = (.62 + .34 * w) * (.94 + .1 * mid); return np.dstack([a] * 3), w, .46 + .1 * mid, .55
    if k == "STEEL": a = one * (.90 + .14 * (mid - .3)); return np.dstack([a] * 3), .5 + .1 * fine, .50 + .16 * mid, .35
    if k == "METAL": a = one * (.90 + .12 * mid); return np.dstack([a] * 3), .5 * one, .34 + .18 * mid, .65
    if k == "PAINT": a = .92 + .08 * mid + .04 * (fine - .5); return np.dstack([a] * 3), .5 + .1 * fine, .50 + .12 * mid, 0
    if k == "WOOD": gr = noise(h, N, hm * 14, wm * .6, 1.0, .5, seed=61); a = .72 + .5 * (gr - .1) * .9; return np.dstack([a, a * .97, a * .93]), gr, .70 * one, 0
    if k == "LOUVER": p = (y / h * 6) % 1; a = (.55 + .45 * p) * (.94 + .1 * mid); return np.dstack([a] * 3), p, .5 * one, .4
    a = (.60 + .10 * mid + .12 * (fine - .5)) * (1 - .22 * np.clip(y / h * 2 - 1.1, 0, 1)); return np.dstack([a, a * .985, a * .95]), .5 * fine + .3 * mid, .92 * one, 0      # PLINTH


def ground_band(k, h, hm, wm):
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 300 + 13 * s + ord(k[0]) + len(k)); fine, mid = n(.25, 30, s=1), n(1.3, .3, s=2); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N))
    if k == "CONC":                                     # 1.5 m flags with tooled joints, gum and stains
        g = np.maximum(np.clip(1 - (np.minimum(x % 512, 512 - x % 512) - 2) / 2, 0, 1), np.clip(1 - (np.minimum(y % (h / 2), h / 2 - y % (h / 2)) - 1.5) / 1.5, 0, 1)); a = .62 + .12 * (mid - .5) + .14 * (fine - .5); a = np.where(n(.0, 6, 13, 3) > .96, a * .8, a) * (1 - .45 * g); return np.dstack([a, a * .98, a * .94]), .4 * fine + .3 * mid - .9 * g, .90 - .06 * mid, 0
    if k in ("ROOFW", "ROOFG"):                         # white single ply on the north side, pale grey on the old grocery
        d = np.clip((n(1.3, .15, 4, 3) - .55) * 3.0, 0, 1); st = 204.8 if k == "ROOFW" else 102.4; lap = np.clip(1 - np.abs(x % st - st / 2) / 2.0, 0, 1); base = .86 if k == "ROOFW" else .66
        a = base - (.14 * d * (.6 + .6 * fine) + .07 * lap) + .04 * (fine - .5) + .05 * (mid - .5); return np.dstack([a * .985, a, a]), .2 * fine + .5 * lap - .2 * d, .62 + .25 * d, 0
    if k == "LEAF":                                     # overlapping leaves, neutral so the vertex colour sets the species
        s = Sheet({"Z": (0, 0, N, h)}); s.use("Z", (104, 108, 92)); g = np.random.default_rng(12)
        for i in range(5200): x0, y0, t, v = g.uniform(0, N), g.uniform(0, h), g.uniform(0, 6.28), 132 + 100 * (i / 5200) * g.uniform(.75, 1.0); L = g.uniform(7, 13); s.line(x0, y0, x0 + L * math.cos(t), y0 + L * math.sin(t), g.uniform(4, 7), (v, v, v * .9))
        a = s.A.copy(); return a, blur(a.mean(2), .8), .78 * one, 0
    a = np.array([.27, .20, .14]) * (.55 + .5 * fine + .45 * mid)[..., None]; return a, fine, .95 * one, 0      # MULCH

def sheet(mat, fn, ks):
    al, nr, om = np.zeros((N, N, 3)), np.zeros((N, N, 3)), np.ones((N, N, 3)); bands, rows = SHEETS[mat]
    for k, (h, hm, wm, _) in bands.items():
        r = slice(*rows[k]); t = fn(k, h, hm, wm); al[r] = np.clip(t[0], .004, 1); nr[r] = normal_from(t[1], ks.get(k, 1.6)); om[r, :, 0] = np.clip(.72 + .5 * blur(t[1], 2), .6, 1); om[r, :, 1] = np.clip(t[2], .05, 1); om[r, :, 2] = t[3]
    return al, nr, om
def textures():
    """Material -> (albedo, normal, ORM[, emission]), every sheet 2048 x 2048."""
    a, h, r, m = tex_stucco(); stucco = (np.clip(a, .004, 1), normal_from(h, 1.5), np.dstack([np.clip(.74 + .36 * blur(h, 2), .6, 1), np.clip(r, .05, 1), m]))
    return {"DB_Stucco": stucco, "DB_TrimMetal": sheet("DB_TrimMetal", trim_band, {"PAINT": .4, "STEEL": .5, "METAL": .4, "CEDAR": 2.4, "LAP": 2.6, "CORR": 3.0, "LOUVER": 3.0}), "DB_RoofGround": sheet("DB_RoofGround", ground_band, {"LEAF": 3.0, "MULCH": 2.5}), "DB_Interior": tex_interior(), "DB_Signage": tex_signage()}

# ------------------------------------------------------------------------------------------------ Blender: materials, objects, export
def load_img(tmp, name, a, data):
    """Write the PNG to disk, load it, reload it from disk, then pack: generated buffers can embed black in 5.3."""
    p = tmp / f"{name}.png"; write_png(p, a); im = bpy.data.images.load(str(p)); im.name = name; im.colorspace_settings.name = "Non-Color" if data else "sRGB"; im.reload(); im.pack(); return im
GLASS = {"DB_GlassClear": ((.050, .062, .066), .22, .05), "DB_GlassRoof": ((.62, .68, .72), .34, .22)}      # shop glass; the pergola's clear sheets

def make_materials(tmp, tex):
    mats = {}
    for name in MATS:
        m = bpy.data.materials.new(name); m.use_nodes = True; nt = m.node_tree; bs = nt.nodes["Principled BSDF"]; L = nt.links.new; mats[name] = m
        if name in GLASS:
            c, a, r = GLASS[name]; bs.inputs["Base Color"].default_value = (*c, 1); bs.inputs["Alpha"].default_value = a; bs.inputs["Roughness"].default_value = r
            if hasattr(m, "surface_render_method"): m.surface_render_method = "BLENDED"
            continue
        t = tex[name]

        def node(im): q = nt.nodes.new("ShaderNodeTexImage"); q.image = im; return q.outputs["Color"]
        vc = nt.nodes.new("ShaderNodeVertexColor"); vc.layer_name = "Color"; mx = nt.nodes.new("ShaderNodeMix"); mx.data_type = "RGBA"; mx.blend_type = "MULTIPLY"; mx.inputs[0].default_value = 1.0
        L(node(load_img(tmp, name + "_albedo", t[0], False)), mx.inputs[6]); L(vc.outputs["Color"], mx.inputs[7]); L(mx.outputs[2], bs.inputs["Base Color"])
        nm = nt.nodes.new("ShaderNodeNormalMap"); L(node(load_img(tmp, name + "_normal", t[1], True)), nm.inputs["Color"]); L(nm.outputs["Normal"], bs.inputs["Normal"])
        sp = nt.nodes.new("ShaderNodeSeparateColor"); L(node(load_img(tmp, name + "_orm", t[2], True)), sp.inputs[0]); L(sp.outputs[1], bs.inputs["Roughness"]); L(sp.outputs[2], bs.inputs["Metallic"])
        if len(t) > 3: L(node(load_img(tmp, name + "_emission", t[3], False)), bs.inputs["Emission Color"]); bs.inputs["Emission Strength"].default_value = 1.8 if name == "DB_Signage" else 1.4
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
    root = bpy.data.objects.new("DivBollywood_Markers", None); sc.objects.link(root)
    for n, p, R, sca in MARK:
        e = bpy.data.objects.new(n, None); sc.objects.link(e); e.parent = root; r = TO_B @ Matrix(R.tolist()) @ TO_B.transposed(); e.matrix_world = Matrix.Translation(TO_B @ Vector(p)) @ r.to_4x4() @ Matrix.Diagonal((sca[0], sca[2], sca[1], 1))


def patch_glb(path):
    """Set outright the material flags the exporter guesses at, and share each ORM map as occlusion."""
    b = path.read_bytes(); n = struct.unpack_from("<I", b, 12)[0]; j = json.loads(b[20:20 + n]); rest = b[20 + n:]
    for m in j["materials"]:
        g = m["name"] in GLASS; m.pop("alphaCutoff", None); m["alphaMode"] = "BLEND" if g else "OPAQUE"; m["doubleSided"] = g; t = m["pbrMetallicRoughness"].get("metallicRoughnessTexture")
        if t: m["occlusionTexture"] = {"index": t["index"]}
    s = json.dumps(j, separators=(",", ":")).encode(); s += b" " * (-len(s) % 4); path.write_bytes(struct.pack("<4sII", b"glTF", 2, 20 + len(s) + len(rest)) + struct.pack("<I4s", len(s), b"JSON") + s + rest)
# ------------------------------------------------------------------------------------------------ checks
OBJECTS = ("DivBollywood_Theater", "DivBollywood_Interior", "DivBollywood_DStreet", "DivBollywood_Roof", "DivBollywood_North", "DivBollywood_Patio")
KINDS = {"BOX_": 60, "FLOOR_": 30, "PROP_": 30, "POLE_": 20}


def edge_distance(P, x, z):
    q = np.array([x, z]); return min(float(np.linalg.norm(q - a - (b - a) * np.clip((q - a) @ (b - a) / ((b - a) @ (b - a)), 0, 1))) for a, b in zip(P, np.roll(P, -1, 0)))


def check_survey():
    """Street walls stand on the surveyed outlines, every foundation is deep enough, every floor hides the terrain."""
    for k, w, tol in (("theater", W_HN, .05), ("theater", W_HW, .05), ("theater", W_HS, .15), ("theater", W_DN, .05), ("theater", W_DW, .05), ("theater", W_CN, .05), ("theater", W_CE, .05), ("thai", xwall((TXM, TZF), (TXE, TZF)), .55), ("barber", xwall((RX0, RZ1), (RX1, RZ1)), .30), ("lofts", xwall((LX0, LZ1), (LX1, LZ1)), .30), ("lofts", xwall((LX1, LZ1), (LX1, LZ0)), .30)):
        for t in (.1, .5, .9): d = edge_distance(SURVEY[k], *w.xz(w.L * t)); assert d < tol, f"{k}: wall {d:.2f} m off the survey at {w.xz(w.L * t)}"
    V_ = np.array([p for (o, m), b in BUCKETS.items() for p in b.v if m == "DB_TrimMetal"])
    for k, R in SURVEY.items():
        near = V_[(V_[:, 0] > R[:, 0].min() - .2) & (V_[:, 0] < R[:, 0].max() + .2) & (V_[:, 2] > R[:, 1].min() - .2) & (V_[:, 2] < R[:, 1].max() + .2)]; deep = min(dem(*(a + (b - a) * t)) for a, b in zip(R, np.roll(R, -1, 0)) for t in np.linspace(0, 1, 21)) - near[:, 1].min(); assert deep >= 1.15, f"{k}: foundation only {deep:.2f} m deep"
    for w, a, b, f, d in FLOORS:
        gap = min(f - dem(*w.xz(u, -q)) for u in np.linspace(a, b, 15) for q in np.linspace(0, d, 15)); assert gap > .005, f"terrain shows {-gap:.2f} m above the floor at {w.xz(a)}"


def check_cuts():
    """The shell cuts swallow our four footprints, stay within 7 cm of every neighbour's (10100-B3 abuts Esan Thai), and leave the roadway alone."""
    hit = lambda r, p: r[0] < p[0] < r[0] + r[2] and r[1] < p[1] < r[1] + r[3]
    for k, R in SURVEY.items(): assert any(all(hit(r, p) for p in R) for r in SHELL_CUTS.values()), f"{k} is not inside one cut"
    for r in SHELL_CUTS.values(): assert r[1] > ROAD_Z[1] or r[1] + r[3] < ROAD_Z[0], "a cut reaches into Division Street"
    for f in json.loads((ROOT / "data/buildings.geojson").read_text())["features"]:
        if f["properties"]["BLDG_ID"] in IDS.values(): continue
        g = f["geometry"]; P = g["coordinates"] if g["type"] == "Polygon" else [q for p in g["coordinates"] for q in p]; ring = np.array([PROJ.xz(*c[:2]) for c in P[0]])
        if ring[:, 0].max() < -975 or ring[:, 0].min() > -830 or ring[:, 1].max() < 600 or ring[:, 1].min() > 700: continue
        for a, b in zip(ring, ring[1:]):
            for t in np.linspace(0, 1, 25): p = a + (b - a) * t; assert not any(hit((r[0] + .07, r[1] + .07, r[2] - .14, r[3] - .14), p) for r in SHELL_CUTS.values()), f"{f['properties']['BLDG_ID']} would be cut at {p.round(2)}"


def check_geometry():
    """Everything that can be proved without Blender. Returns the triangle count."""
    tris, stats, mats = 0, {}, {}; lo, hi = np.full(3, 1e9), np.full(3, -1e9)
    for (o, m), b in BUCKETS.items():
        v = np.array(b.v); assert np.isfinite(v).all() and np.isfinite(np.array(b.uv)).all(), (o, m); assert len(b.v) == len(b.uv) == len(b.c) and len(b.f) == len(b.s), (o, m)
        t = sum(len(f) - 2 for f in b.f); tris += t; stats[o] = stats.get(o, 0) + t; mats[m] = mats.get(m, 0) + t; lo, hi = np.minimum(lo, v.min(0)), np.maximum(hi, v.max(0)); assert min(np.linalg.norm(normal([v[i] for i in f])) for f in b.f) > 1e-7, (o, m, "degenerate face")
        if m != "DB_Stucco": vv = np.array(b.uv)[:, 1]; assert vv.min() >= 0 and vv.max() <= 1, (o, m, "v leaves the sheet")
        on = v[(v[:, 2] > ROAD_Z[0]) & (v[:, 2] < ROAD_Z[1])]; assert not len(on), f"{o} {m}: {len(on)} vertices over the roadway, first {on[:1].round(2)}"
    print(f"lowest grade {DEM_MIN:.2f}, skirt {Y_SKIRT:.2f} ({DEM_MIN - Y_SKIRT:.2f} m below), patio {P_Y:.2f}, dining room {F_H:.2f}"); print("triangles", stats, "total", tris); print("by material", mats)
    kinds = {k: sum(m[0].startswith(k) for m in MARK) for k in KINDS}; print("markers", len(MARK), kinds); print("bounds", lo.round(3), hi.round(3)); [print(f"shell cut {k:<11} Rect2({r[0]}, {r[1]}, {r[2]}, {r[3]})") for k, r in SHELL_CUTS.items()]
    assert set(stats) == set(OBJECTS), sorted(stats); assert set(mats) == set(MATS), sorted(mats); check_survey(); check_cuts(); check_bounds(lo, hi); assert sum(kinds.values()) == len(MARK) and all(kinds[k] >= n for k, n in KINDS.items()), kinds; check_markers(); assert MIN_TRIS <= tris <= MAX_TRIS, f"{tris} triangles"; return tris


def check_bounds(lo, hi):
    """The block stays on its surveys; only signs, canopies and sidewalk furniture reach past them."""
    A = np.vstack(list(SURVEY.values())); (w, n), (e, s) = A.min(0), A.max(0)
    for got, a, b, what in ((lo[0], w - 1.2, w + .1, "west"), (hi[0], e - .2, e + 1.2, "east"), (lo[2], n - .2, n + .5, "north"), (hi[2], s - .2, s + .3, "south"), (lo[1], Y_SKIRT - .01, Y_SKIRT + .01, "foundation"), (hi[1], TOWT - .01, TOWT + 1.2, "top")): assert a <= got <= b, f"{what}: {got:.3f} outside {a:.3f} .. {b:.3f}"
    assert Y_SKIRT <= DEM_MIN - 1.15


def check_markers():
    """Every collider is a right-handed, unsheared box with real size, none stands on the roadway, and people can walk from SE 30th into the restaurant."""
    for n, p, R, s in MARK:
        assert np.allclose(R.T @ R, np.eye(3), atol=1e-6) and np.linalg.det(R) > .999 and min(s) > .01, n; hz = float(np.abs(R[2]) @ np.array(s)) / 2; assert p[2] + hz < ROAD_Z[0] or p[2] - hz > ROAD_Z[1], f"{n} reaches over the roadway"
    door_x = W_HN.xz(sum(DOOR_R) / 2)[0]; route = [(HX0 - .9, 662.9), (HX0 + .9, 662.9), (door_x, 664.2), (door_x, 669.0)]; prev = None; R_ = .25
    for a, b in zip(route, route[1:]):
        for t in np.linspace(0, 1, max(2, round(math.dist(a, b) / .12))):
            x, z = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t; best = walk(x, z) if x < HX0 else dem(x, z)
            for n, p, R, s in MARK:
                if n.startswith("FLOOR"):
                    up = R[:, 1]; c = np.array(p) + up * s[1] / 2; y = c[1] - ((x - c[0]) * up[0] + (z - c[2]) * up[2]) / up[1]; l = np.abs(R.T @ (V(x, y, z) - np.array(p))) - np.array(s) / 2
                    if y < F_H + 1 and l.max() < 1e-6: best = max(best, y)
            assert prev is None or abs(best - prev) < .22, f"the way in jumps from {prev:.2f} to {best:.2f} at {x:.2f}, {z:.2f}"; prev = best; h = V(x, best + 1.05, z)
            for n, p, R, s in MARK:
                if not n.startswith("FLOOR"): l = np.abs(R.T @ (h - np.array(p))) - np.array(s) / 2; assert not (l[0] < R_ and l[1] < .7 and l[2] < R_), f"{n} blocks the way in at {x:.2f}, {z:.2f}"

def verify_glb(path):
    data = path.read_bytes(); n = struct.unpack_from("<I", data, 12)[0]; g = json.loads(data[20:20 + n]); blob_ = data[28 + n:]; tris, lo, hi = 0, np.full(3, 1e9), np.full(3, -1e9); names = {q["name"]: q for q in g["nodes"]}
    for q in (*OBJECTS, "DivBollywood_Markers"): assert q in names, f"missing node {q}"
    kids = [g["nodes"][i]["name"] for i in names["DivBollywood_Markers"]["children"]]; assert len(kids) == len(MARK) and all(sum(k.startswith(p) for k in kids) >= q for p, q in KINDS.items())
    for m in g["meshes"]:
        for p in m["primitives"]:
            a = g["accessors"][p["attributes"]["POSITION"]]; tris += g["accessors"][p["indices"]]["count"] // 3; lo, hi = np.minimum(lo, a["min"]), np.maximum(hi, a["max"]); mat = g["materials"][p["material"]]["name"]; assert "TEXCOORD_0" in p["attributes"] and ("COLOR_0" in p["attributes"] or mat in GLASS), mat
    check_bounds(lo, hi); assert MIN_TRIS <= tris <= MAX_TRIS, tris; mats = {m["name"]: m for m in g["materials"]}; assert set(mats) == set(MATS), sorted(mats)
    for k, (_, al, _) in GLASS.items(): assert mats[k]["alphaMode"] == "BLEND" and abs(mats[k]["pbrMetallicRoughness"]["baseColorFactor"][3] - al) < .01
    for k, m in mats.items():
        if k not in GLASS: assert "baseColorTexture" in m["pbrMetallicRoughness"] and "metallicRoughnessTexture" in m["pbrMetallicRoughness"] and "normalTexture" in m and "occlusionTexture" in m, f"{k} lost a map"
    for k in ("DB_Interior", "DB_Signage"): assert "emissiveTexture" in mats[k], k
    assert len(g["images"]) == 17, len(g["images"]); tmp = Path(tempfile.mkdtemp(prefix="divbolly_verify_"))
    try:
        for i, im in enumerate(g["images"]):
            bv = g["bufferViews"][im["bufferView"]]; raw = blob_[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]; assert raw[:8] == b"\x89PNG\r\n\x1a\n", im.get("name"); p = tmp / f"{i}.png"; p.write_bytes(raw); q = bpy.data.images.load(str(p)); q.colorspace_settings.name = "Non-Color"; a = np.empty(len(q.pixels), np.float32); q.pixels.foreach_get(a); a = a.reshape(-1, q.channels)[:, :3]
            print(f"  PNG {im.get('name', i):<26} {q.size[0]}x{q.size[1]}  max {a.max() * 255:.0f}  mean {a.mean() * 255:.0f}  {len(raw) / 1e6:.2f} MB"); assert tuple(q.size) == (N, N) and a.max() > .5 and a.std() > .005, f"{im.get('name')} is black, flat or the wrong size"; bpy.data.images.remove(q)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    print(f"RESULT {path.name}: {tris} tris, {len(mats)} materials, {len(g['images'])} PNGs, {len(kids)} markers, {len(data) / 1e6:.1f} MB, bounds {lo.round(2)} .. {hi.round(2)}")
# ------------------------------------------------------------------------------------------------ inspection sheet
VIEWS = [("division_street_theater", (-941.5, P_Y + 1.9, 645.8), (-940.6, P_Y + 2.3, 667.4), 21, 1.0), ("d_street_corner", (-951.0, P_Y + 3.0, 640.5), (-914.0, P_Y + 2.6, 660.0), 22, 1.0),            # name, eye, target, lens, daylight
         ("north_side_from_southwest", (-978.0, P_Y + 15.0, 660.0), (-914.0, P_Y - 1.0, 640.0), 27, 1.0), ("dusk_bazaar", (-943.6, P_Y + 1.75, 656.2), (-940.3, P_Y + 2.35, 667.4), 18, .10)]


def studio_ground():
    """Lawn, streets and sidewalks for the render only, draped on the DEM."""
    out = []; cut = lambda a, b, s: np.linspace(a, b, max(1, round(abs(b - a) / s)) + 1)
    for name, x0, x1, z0, z1, lift in (("Lawn", -1010, -790, 590, 740, -.02), ("Street", -1010, -790, *ROAD_Z, .05), ("Sidewalk", -950.5, -888.5, ROAD_Z[1], 656.75, WALK), ("Sidewalk", -960.2, -934.5, TZF, ROAD_Z[0], WALK), ("Sidewalk", -879.0, -846.0, LZ1 - 1.3, ROAD_Z[0], WALK)):
        X, Z = cut(x0, x1, 5), cut(z0, z1, 5); out += [(name, [(x, dem(x, z) + lift, z) for x, z in ((a, d), (b, d), (b, c), (a, c))]) for a, b in zip(X, X[1:]) for c, d in zip(Z, Z[1:])]
    return out


def render_sheet(out):
    """Re-import the exported file into an empty scene and render what the game will get."""
    bpy.ops.wm.read_factory_settings(use_empty=True); bpy.ops.import_scene.gltf(filepath=str(OUT)); out.mkdir(parents=True, exist_ok=True); sc = bpy.context.scene; B = lambda p: Vector((p[0], -p[2], p[1]))
    for name, c in (("Lawn", (.085, .14, .045, 1)), ("Street", (.065, .065, .07, 1)), ("Sidewalk", (.34, .33, .31, 1))):
        Q = [q for n, q in studio_ground() if n == name]; me = bpy.data.meshes.new(name); me.from_pydata([B(p) for q in Q for p in q], [], [tuple(range(4 * i, 4 * i + 4)) for i in range(len(Q))]); m = bpy.data.materials.new(name); m.use_nodes = True
        m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = c; m.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = .9; me.materials.append(m); sc.collection.objects.link(bpy.data.objects.new(name, me))
    w = bpy.data.worlds.new("Sky"); w.use_nodes = True; bg = w.node_tree.nodes["Background"]; sc.world = w; sun = bpy.data.lights.new("Sun", "SUN"); sun.color = (1, .94, .85); sun.angle = math.radians(2); so = bpy.data.objects.new("Sun", sun); sc.collection.objects.link(so)
    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam")); cam.data.clip_end = 500; sc.collection.objects.link(cam); sc.camera = cam; sc.render.engine = "CYCLES"; sc.cycles.samples = 64; sc.cycles.use_denoising = True; sc.cycles.transparent_max_bounces = 16
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 960, 640, 100; sc.render.image_settings.file_format = "PNG"; sc.view_settings.view_transform = "AgX"; tiles = []
    for name, at, to, lens, day in VIEWS:
        cam.location = B(at); cam.rotation_euler = (B(to) - B(at)).to_track_quat("-Z", "Y").to_euler(); cam.data.lens = lens; south = name.startswith("north")
        so.rotation_euler = Vector(B((.50, -.72, -.55) if south else (.55, -.70, .62))).to_track_quat("-Z", "Y").to_euler(); sun.energy = 3.4 if day > .5 else 0.0; bg.inputs[0].default_value = (.42, .55, .78, 1) if day > .5 else (.16, .20, .42, 1); bg.inputs[1].default_value = .9 if day > .5 else .35
        p = out / f"{name}.png"; sc.render.filepath = str(p); bpy.ops.render.render(write_still=True); im = bpy.data.images.load(str(p)); a = np.empty(len(im.pixels), np.float32); im.pixels.foreach_get(a); tiles.append(a.reshape(im.size[1], im.size[0], im.channels)[::-1, :, :3].copy()); bpy.data.images.remove(im)
    write_png(out / "sheet.png", np.vstack([np.hstack(tiles[:2]), np.hstack(tiles[2:])])); print(f"inspection sheet: {out / 'sheet.png'} (1920x1280)")


def main():
    if "--dry-run" in ARGS:
        build(); keep = arg("--textures")
        if keep: keep.mkdir(parents=True, exist_ok=True)
        for name, t in textures().items():
            for k, a in zip(("albedo", "normal", "orm", "emission"), t):
                assert a.shape == (N, N, 3) and np.isfinite(a).all() and a.max() > .5 and a.std() > .005, (name, k, a.max()); print(f"  {name}_{k:<9} max {a.max():.2f} mean {a.mean():.2f}")
                if keep: write_png(keep / f"{name}_{k}.png", a)
        print("DRY RUN OK: nothing exported"); return
    if bpy is None: sys.exit("run this inside Blender, or pass --dry-run")
    bpy.ops.wm.read_factory_settings(use_empty=True); build(); tmp = Path(tempfile.mkdtemp(prefix="divbolly_tex_"))
    try:
        to_objects(make_materials(tmp, textures())); OUT.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", export_yup=True, export_apply=False, export_image_format="AUTO", export_tangents=True, export_vertex_color="ACTIVE", export_all_vertex_colors=False, export_animations=False, export_cameras=False, export_lights=False)
        patch_glb(OUT); verify_glb(OUT)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    if RENDER: render_sheet(RENDER)


if __name__ == "__main__":
    main()
