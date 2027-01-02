#!/usr/bin/env python3
"""
V16  TABORSPACE HERO  (Mt. Tabor Presbyterian Church, 5441 SE Belmont St at SE 55th Ave, 1S2E06AB-11800-B1, 1910 / 1929 / 1965)
------------------------------------------------------------------------------------------------------------------------------
Blender --background --python scripts/build_v16_hero_taborspace.py [-- --render /tmp/v16_hero_taborspace_sheet] [--out x.glb]
python3 scripts/build_v16_hero_taborspace.py --dry-run [--textures DIR]     geometry, budget, bounds, texture checks; no Blender

Sources (looked at, not invented):
  data/buildings.geojson            32-corner lidar footprint. It traces the eaves, not the walls: walls sit one overhang inside it
  godot_sim/data/sim_runtime.json   the DEM every foundation, stair and prop stands on
  bldg_1S2E06AB-11800-B1.jpg        55th Ave gable: buff rock-faced ashlar, blind scripture triptych, slate-roofed porch, pipe rail
  PortlandMaps ortho 2023 and 2024  roof plan: ridges, valleys, cross gables, flat aisles, crenellated tower, labyrinth position
  Walks and Hikes in Portland, 2015 whole church from the corner; camera solved on eight surveyed corners for every height below
  caffeinatedpdx.com, Aug 2011      Belmont gable, glass-block basement lights, tower stair, bronze letters, sandwich board, glass
  taborspace.org                    Copeland Commons and sanctuary interiors; Crema Coffee & Bakery "in our historic bell tower"
  labyrinthlocator.org              classical seven-circuit labyrinth, 33 ft, grass with cement paver outlines, June 2012
  southeastexaminer.com             stone church 1910, parish house 1929, Russell Wing 1965

Photo solve against lidar: tower 12.3 m against 12.0 m. Where the brief and the photographs disagree the photographs win: the
walls are stone, not shingle or clapboard; the arches are low Tudor ones; and the tower is a battlemented turret whose openings
are leaded lights, so there are no belfry louvres. Asked for in the brief but absent from the photographs, and kept behind
BRIEF_ADDITIONS: the lychgate-roofed monument signboard on the Belmont side. Not seen in any photograph, so interpretation: the
parish house's south, west and north windows, all of the Russell Wing's elevations, the tower's north and west faces, and the
layout of the coffee bar.

Geometry is authored in Godot world metres (x east, y up, z south) and exported 1:1, so the GLB mounts at Vector3.ZERO.
Collider volumes travel as empties under TaborSpace_Markers (BOX_, FLOOR_, PROP_, POLE_; scale = size; POLE origin = foot).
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
    if _py and "TABOR_REEXEC" not in os.environ:
        os.execve(str(_py[-1]), [str(_py[-1]), *sys.argv], {**os.environ, "TABOR_REEXEC": "1"})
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
OUT = arg("--out", ROOT / "godot_sim" / "assets_v4" / "v16_hero_taborspace.glb").resolve()
RENDER = arg("--render")
BLDG_ID = "1S2E06AB-11800-B1"
MIN_TRIS, MAX_TRIS = 13000, 17500
BRIEF_ADDITIONS = True
N = 2048                                                # every texture is N x N
RNG = random.Random(5441)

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
    """geo_utils.LocalProjection: WGS84 to Station 9 metres, x east and z south."""
    lat0, lon0 = 45.510639853548, -122.62234398286
    _r = math.radians(lat0)
    k_lat = 111132.92 - 559.82 * math.cos(2 * _r) + 1.175 * math.cos(4 * _r)
    k_lon = 111412.84 * math.cos(_r) - 93.5 * math.cos(3 * _r)

    @classmethod
    def xz(c, lon, lat):
        return (lon - c.lon0) * c.k_lon, -(lat - c.lat0) * c.k_lat


def surveyed_ring():
    f = next(f for f in json.loads((ROOT / "data/buildings.geojson").read_text())["features"] if f["properties"]["BLDG_ID"] == BLDG_ID)
    P = [LocalProjection.xz(*c[:2]) for c in f["geometry"]["coordinates"][0][:-1]]
    assert len(P) == 32, "the survey polygon changed"
    return P, f["properties"]


RING, PROPS = surveyed_ring()
LIDAR_MAX = (PROPS["SURF_ELEV"] + PROPS["MAX_HEIGHT"]) * .3048                # 96.81 m: the corner merlons of the tower
WALK = .26                                              # pbot_sidewalks_v4 lies this far above the DEM
walk = lambda x, z: dem(x, z) + WALK
DEM_MIN = min(dem(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t) for a, b in zip(RING, RING[1:] + RING[:1]) for t in np.linspace(0, 1, 21))
Y_SKIRT = DEM_MIN - 1.20

# Roof and wall outlines in plan (x0, x1, z0, z1), north to south. Together they reproduce the surveyed polygon.
PLAN = {"parish": (1152.95, 1168.05, -695.53, -668.87), "sanctuary": (1168.05, 1200.80, -696.50, -681.10), "aisle": (1168.05, 1182.35, -681.10, -678.15),
        "canopy": (1173.07, 1178.33, -678.15, -675.84), "chapel": (1182.35, 1196.28, -681.10, -667.70), "link": (1196.28, 1199.10, -681.10, -676.28), "tower": (1195.00, 1200.12, -676.28, -671.07),
        "porch": (1200.80, 1202.46, -696.50, -690.60), "russell": (1171.81, 1183.70, -724.64, -696.50), "annex": (1168.85, 1171.81, -706.13, -696.50), "annex2": (1168.03, 1168.85, -701.12, -695.50),
        "vestibule": (1183.70, 1186.58, -714.08, -708.65)}

F = 85.93                                               # main floor: the tower door, the commons and the sanctuary
CX, CH_R, CH_S = 1189.315, 95.40, .9835                 # chapel (Copeland Commons): ridge line x, ridge height, roof slope
SZ, SN_R, SN_S = -688.55, 95.50, .985                   # sanctuary: ridge line z, ridge height, roof slope
TX, TR_R, TR_H = 1175.70, 93.10, 3.57                   # cross gables: centre x, ridge height, half width at the eaves
ROOF_T = .26                                            # rafters and boarding below the slates
CW, CE, CS = 1182.95, 1195.68, -668.85                  # chapel walls
TW, TE, TS_, TN = 1195.10, 1200.00, -671.20, -676.20    # tower walls
SE_X, SS, SN = 1200.00, -681.70, -696.00                # sanctuary walls
PW, PE, PS, PN = 1153.35, 1167.65, -669.20, -695.20     # parish house walls
P_R, P_S, P_RZ, P_RX = 96.40, .745, -672.50, 1156.95    # parish house: ridge height, slope, front ridge z, rear ridge x
ch_y = lambda x: CH_R - CH_S * abs(x - CX)
sn_y = lambda z: SN_R - SN_S * abs(z - SZ)
tr_y = lambda x: TR_R - SN_S * abs(x - TX)
GB_SILL, GB_HEAD, W_SILL, W_HEAD = 84.45, 85.70, 87.15, 88.30                 # Belmont gable: glass block, then paired lights


def srgb(r, g, b, k=1.0):
    f = lambda c: ((c / 255.0) / 12.92 if c <= 10.31 else ((c / 255.0 + 0.055) / 1.055) ** 2.4) * k
    return (f(r), f(g), f(b), 1.0)


WHITE = (1.0, 1.0, 1.0, 1.0)
TRIMW, CREAM, SOFF, IRON = srgb(232, 234, 232), srgb(226, 218, 196), srgb(186, 192, 190), srgb(34, 35, 38)
OAKDOOR, TIMB, PURLIN, BRONZE = srgb(196, 112, 44), srgb(104, 62, 38), srgb(74, 78, 78), srgb(92, 74, 46)
GALV, CHROME, SLATE, STUCC = srgb(176, 180, 184), srgb(214, 218, 222), srgb(118, 122, 126), srgb(176, 170, 156)
TABLE, CHAIR, UMB_Y, UMB_G = srgb(148, 128, 104), srgb(112, 58, 32), srgb(236, 190, 44), srgb(40, 92, 80)
JUNIPER, SHRUB, GOLDEN, LAWN = srgb(96, 124, 92), srgb(112, 142, 78), srgb(208, 204, 84), srgb(150, 186, 104)
BUFFB, DKBRICK, MULCH = srgb(222, 200, 160), srgb(150, 84, 62), srgb(140, 84, 66)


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
STONE_M = 4.8                                           # the ashlar sheet tiles every 4.8 m, courses level all round the church
# Bands run the full width and repeat along u. name: (pixel rows, metres tall, metres wide, repeats upwards)
TBANDS = {"STUCCO": (512, 2.0, 8.0, True), "LIME": (224, .70, 6.4, True), "BOARD": (256, 1.0, 8.0, True), "PAINT": (96, .30, 8.0, False), "METAL": (96, .30, 8.0, False),
          "WOOD": (224, .70, 6.4, True), "BRICK": (640, 2.0, 6.4, True)}
GBANDS = {"SLATE": (560, 2.8, 10.24, True), "MEMBRANE": (288, 3.6, 25.6, True), "CONC": (320, 2.4, 15.36, True), "PAVER": (80, .15, 3.84, False), "GRASS": (400, 5.0, 25.6, True),
          "LEAF": (240, 1.5, 12.8, True), "TREAD": (160, 1.2, 15.36, True)}
IBANDS = {"IBRICK": (256, 1.6, 12.8, True), "CARPET": (160, 2.0, 25.6, True), "TIMBER": (144, 1.35, 19.2, True), "OAK": (96, .40, 8.0, False), "DARK": (112, .50, 8.0, False)}


def _rows(bands, total):
    y, out = 0, {}
    for k, b in bands.items():
        out[k] = (y, y + b[0]); y += b[0]
    assert y == total, y
    return out


SHEETS = {"TS_Trim": (TBANDS, _rows(TBANDS, N)), "TS_RoofGround": (GBANDS, _rows(GBANDS, N)), "TS_Interior": (IBANDS, _rows(IBANDS, 768))}
BAND_OF = {k: m for m, (b, _) in SHEETS.items() for k in b}
# Picture regions in pixels (x, y, w, h), y down. Interior pictures start below the interior bands.
IREG = {"ROOM0": (0, 768, 512, 448), "ROOM1": (512, 768, 512, 448), "ROOM2": (1024, 768, 512, 448), "CLASS": (1536, 768, 512, 448), "MENU": (0, 1216, 640, 384), "BARBACK": (640, 1216, 768, 384),
        "PASTRY": (1408, 1216, 640, 224), "GBLOCK": (0, 1600, 576, 384), "FOYER": (576, 1600, 512, 448)}
GREG = {"MEDAL0": (0, 0, 512, 640), "MEDAL1": (512, 0, 512, 640), "FIELD": (1024, 0, 512, 640), "LANCET": (1536, 0, 512, 896), "FIG0": (0, 640, 448, 1024), "FIG1": (448, 640, 448, 1024), "FIG2": (896, 640, 448, 1024), "SMALL": (1344, 896, 704, 704)}
SREG = {"TABLET": (0, 0, 1024, 960), "CHURCH": (1024, 0, 1024, 400), "SPACE": (1024, 400, 1024, 400), "AFRAME": (1024, 800, 448, 720), "CREMA": (1472, 800, 576, 192), "NUMBER": (1472, 992, 256, 128),
        "HOURS": (1472, 1120, 256, 352), "POSTER": (1728, 992, 320, 448), "WELCOME": (0, 960, 1024, 192), "LABYRINTH": (0, 1152, 640, 448), "HANG": (640, 1152, 384, 224)}
SWATCH = {n: i for i, n in enumerate(["white", "warm", "amber", "red", "green", "blue", "black", "cream"])}
SW_Y = 1936                                             # row of flat glowing swatches, 64 px each
REGIONS = {**{k: ("TS_Interior", r) for k, r in IREG.items()}, **{k: ("TS_Signage", r) for k, r in SREG.items()}, **{k: ("TS_StainedGlassWindow", r) for k, r in GREG.items()}}
LEAD = "TS_StainedGlassWindow"
MATS = ("TS_Stone", "TS_Trim", "TS_RoofGround", "TS_Interior", LEAD, "TS_Signage", "TS_GlassClear")

# ------------------------------------------------------------------------------------------------ mesh buckets
BUCKETS, OBJ = {}, "TaborSpace_Building"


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
    if name == "STONE":                                 # courses line up all round the building: v is world height
        uv = np.array([(p @ s / STONE_M, p @ t_ax / STONE_M) for p in pts]); emit("TS_Stone", pts, uv - np.floor(uv.min(0)), cols); return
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
    emit("TS_Signage", pts, [((SWATCH[sw] * 64 + 32) / N, 1 - (SW_Y + 32) / N)] * len(pts), col, faces, smooth)


def glass(pts, out, mat="TS_GlassClear"):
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


# ------------------------------------------------------------------------------------------------ masonry, windows, roofs
def below(P, A, B):
    """Keep the part of a convex (u, v) polygon under the line A -> B, A being the left end."""
    s = lambda p: (B[0] - A[0]) * (p[1] - A[1]) - (B[1] - A[1]) * (p[0] - A[0]); out = []
    for p, q in zip(P, P[1:] + P[:1]):
        a, b = s(p), s(q)
        if a <= 1e-9: out.append(p)
        if a * b < -1e-15: t = a / (a - b); out.append((p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t))
    return out


def gskin(w, name, u0, u1, v0, top, holes=(), d=0.0, col=WHITE, back=False, axis=None):
    """Gable wall with openings cut out. top: three (u, v) points, left foot, apex, right foot of the slopes."""
    vs = sorted({v0, top[1][1]} | {v for h in holes for v in h[2:4] if v0 < v < top[1][1]} | {v for v in (top[0][1], top[2][1]) if v > v0})
    for a, b in zip(vs, vs[1:]):
        m, x, runs = (a + b) / 2, u0, []
        for h in sorted(h for h in holes if h[2] < m < h[3]):
            if h[0] > x + 1e-6: runs.append((x, h[0]))
            x = max(x, h[1])
        if x < u1 - 1e-6: runs.append((x, u1))
        for l, r in runs:
            P = below(below([(l, a), (r, a), (r, b), (l, b)], top[0], top[1]), top[1], top[2])
            if len(P) >= 3: T(name, [w.p(u, v, d) for u, v in P], col, -w.n if back else w.n, axis)


def tudor(h, rise, n=3, inset=0.0):
    """Head of a low four-centred arch as (u, v) points, left springing to right springing."""
    u0, u1, _, v1 = h; c, r = (u0 + u1) / 2, (u1 - u0) / 2; t = [math.sin(math.pi / 2 * i / n) for i in range(n + 1)]; t = [-x for x in t[:0:-1]] + t
    return [(c + x * (r - inset), v1 - inset - rise * (.56 * abs(x) + .44 * (1 - math.sqrt(max(0.0, 1 - x * x))))) for x in t]


def head_at(A, u):
    for (a, b), (c, d) in zip(A, A[1:]):
        if a - 1e-6 <= u <= c + 1e-6: return b + (d - b) * (u - a) / max(c - a, 1e-9)
    return A[0][1]


def aperture(w, h, rise=0.0, depth=.20, name="STONE", col=WHITE, sill="LIME", lintel=None, ends=True):
    """Jambs, sill and soffit of an opening; below an arch also the stone spandrels that fill the square hole."""
    u0, u1, v0, v1 = h; A = tudor(h, rise) if rise else [(u0, v1), (u1, v1)]; vs = A[0][1]
    for u, o in ((u0, w.u), (u1, -w.u)): T(name, [w.p(u, v0, 0), w.p(u, v0, -depth), w.p(u, vs, -depth), w.p(u, vs, 0)], mul(col, .90), o)
    for (a, b), (c, d) in zip(A, A[1:]):
        T(name, [w.p(a, b, 0), w.p(c, d, 0), w.p(c, d, -depth), w.p(a, b, -depth)], mul(col, .74), -UP, w.u)
        if rise: T(name, [w.p(a, b), w.p(c, d), w.p(c, v1), w.p(a, v1)], col, w.n)
    if sill: w.b(sill, u0 - .10, u1 + .10, v0 - .15, v0, -depth, .07, CREAM if name == "STONE" else mul(STUCC, 1.05), ends=ends, bottom=True)
    if lintel: w.b(lintel, u0 - .16, u1 + .16, v1, v1 + .22, 0, .025, CREAM, bottom=True)


def picture(region, w, P, d, box=None):
    """Any polygon of the wall plane cut out of one picture; the picture spans box (u0, u1, v0, v1)."""
    u0, u1, v0, v1 = box or (min(p[0] for p in P), max(p[0] for p in P), min(p[1] for p in P), max(p[1] for p in P)); mat, (x, y, W, H) = REGIONS[region]; m = 2.0
    emit(mat, [w.p(u, v, d) for u, v in P], [((x + m + (W - 2 * m) * (u - u0) / (u1 - u0)) / N, 1 - (y + H - m - (H - 2 * m) * (v - v0) / (v1 - v0)) / N) for u, v in P], WHITE)


def lights(w, h, n, regs, rise=0.0, d=-.20, col=TRIMW, backed=True, fw=.085, mw=.075):
    """White-painted timber frame holding n leaded lights. regs: glass picture of each light."""
    u0, u1, v0, v1 = h; A = tudor(h, rise) if rise else [(u0, v1), (u1, v1)]; I = tudor(h, rise, inset=fw) if rise else [(u0 + fw, v1 - fw), (u1 - fw, v1 - fw)]; vs = A[0][1]; f = d + .07
    for a, b, o in ((u0, u0 + fw, w.u), (u1 - fw, u1, -w.u)):
        u = b if a == u0 else a; top = I[0][1]; w.q("PAINT", a, b, v0, top, f, col); T("PAINT", [w.p(u, v0, d), w.p(u, v0, f), w.p(u, top, f), w.p(u, top, d)], mul(col, .9), o)
    w.b("PAINT", u0 + fw, u1 - fw, v0, v0 + fw, d, f, col, ends=False)
    for (a, b), (c, e), (p, q), (r, s) in zip(A, A[1:], I, I[1:]):
        T("PAINT", [w.p(p, q, f), w.p(r, s, f), w.p(c, e, f), w.p(a, b, f)], col, w.n, w.u); T("PAINT", [w.p(p, q, d), w.p(r, s, d), w.p(r, s, f), w.p(p, q, f)], mul(col, .7), -UP, w.u)
    st = (u1 - u0 - 2 * fw + mw) / n
    for i in range(n):
        a = u0 + fw + i * st; b = a + st - mw; P = [(a, v0 + fw), (b, v0 + fw), (b, head_at(I, b))] + [q for q in reversed(I) if a + 1e-4 < q[0] < b - 1e-4] + [(a, head_at(I, a))]; picture(regs[i % len(regs)], w, P, d + .02)
        if i: T("PAINT", [w.p(a - mw, v0 + fw, f), w.p(a, v0 + fw, f), w.p(a, head_at(I, a), f), w.p(a - mw, head_at(I, a - mw), f)], col, w.n); [T("PAINT", [w.p(u, v0 + fw, d), w.p(u, v0 + fw, f), w.p(u, head_at(I, u), f), w.p(u, head_at(I, u), d)], mul(col, .88), o) for u, o in ((a - mw, -w.u), (a, w.u))]
        if i and not backed: w.q("OAK", a - mw, a, v0 + fw, head_at(I, a), d - .01, TIMB, True)
    if backed: T("IBRICK", [w.p(u, v, d - .30) for u, v in [(u0 - .1, v0 - .1), (u1 + .1, v0 - .1), (u1 + .1, vs)] + (A[1:-1][::-1] if rise else []) + [(u0 - .1, vs)]], WHITE, w.n)
    else: [w.q("OAK", *q, d - .01, TIMB, True) for q in ((u0, u0 + fw, v0, v1), (u1 - fw, u1, v0, v1), (u0 + fw, u1 - fw, v0, v0 + fw), (u0 + fw, u1 - fw, v1 - fw, v1))]       # dark inner face of the frame


def sash(w, h, room, n=2, d=-.14, transom=True, sub=None, wall="STUCCO", col=STUCC):
    """Painted double-hung windows with a transom light, and a furnished room behind clear glass."""
    u0, u1, v0, v1 = h; aperture(w, h, 0, -d, wall, col, ends=False); f = d + .05; fw = .07; t = v0 + (v1 - v0) * .68
    for a, b, u, o in ((u0, u0 + fw, u0 + fw, w.u), (u1 - fw, u1, u1 - fw, -w.u)): w.q("PAINT", a, b, v0, v1, f, TRIMW); T("PAINT", [w.p(u, v0, d), w.p(u, v0, f), w.p(u, v1, f), w.p(u, v1, d)], mul(TRIMW, .9), o)
    for a, b in ((v0, v0 + fw), (v1 - fw, v1)) + (((t - .035, t + .035),) if transom else ()): w.q("PAINT", u0 + fw, u1 - fw, a, b, f, TRIMW)
    w.q("PAINT", u0 + fw, u1 - fw, v0 + (v1 - v0) * .33, v0 + (v1 - v0) * .33 + .04, d + .025, TRIMW)
    for i in range(1, n): u = u0 + (u1 - u0) * i / n; w.b("PAINT", u - .045, u + .045, v0 + fw, v1 - fw, d, f + .004, TRIMW, top=False)
    glass(w.r(u0 + fw, u1 - fw, v0 + fw, v1 - fw, d + .01), w.n); S(room, w.r(u0 - .35, u1 + .35, v0 - .25, v1 + .25, d - .34), sub=sub or (0, 0, 1, 1))


def rake(w, uc, vc, ue, ve, D, face=.30, purlins=5, under=ROOF_T):
    """One half of a gable's overhang: soffit boards, white bargeboard and the purlin ends that carry it."""
    k = unit(w.p(ue, ve) - w.p(uc, vc)); lo = lambda u, v, d, t: w.p(u, v - t, d); T("BOARD", [lo(uc, vc, 0, under), lo(uc, vc, D, under), lo(ue, ve, D, under), lo(ue, ve, 0, under)], SOFF, -UP, k)
    for d, o in ((D, w.n), (D - .07, -w.n)): T("PAINT", [lo(uc, vc, d, face), lo(ue, ve, d, face), lo(ue, ve, d, 0), lo(uc, vc, d, 0)], TRIMW, o, k)
    T("PAINT", [lo(uc, vc, D - .07, face), lo(uc, vc, D, face), lo(ue, ve, D, face), lo(ue, ve, D - .07, face)], mul(TRIMW, .8), -UP, k); T("PAINT", [lo(ue, ve, 0, face), lo(ue, ve, D, face), lo(ue, ve, D, 0), lo(ue, ve, 0, 0)], TRIMW, V(k[0], 0, k[2]))
    for i in range(purlins):
        t = (i + .7) / (purlins + .25); a = .07 / max(abs(ue - uc), .1); q = lambda s, d, z: lo(uc + (ue - uc) * s, vc + (ve - vc) * s, d, z); A, B = (t - a, under), (t + a, under + .15)
        T("WOOD", [q(A[0], 0, B[1]), q(B[0], 0, B[1]), q(B[0], D - .07, B[1]), q(A[0], D - .07, B[1])], PURLIN, -UP); [T("WOOD", [q(s, 0, under), q(s, D - .07, under), q(s, D - .07, B[1]), q(s, 0, B[1])], PURLIN, k * g) for s, g in ((A[0], -1), (B[0], 1))]


def eave(p, q, out, wall_d, wall_y, gutter=True):
    """Eaves edge from p to q: fascia, white gutter and boarded soffit back to the wall."""
    p, q, o = V(*p), V(*q), V(*out); up = UP * .24
    T("PAINT", [p - up, q - up, q, p], TRIMW, o); a, b = p - o * wall_d, q - o * wall_d; a[1] = b[1] = wall_y; T("BOARD", [p - up, q - up, b, a], SOFF, -UP)
    if gutter: g = o * .12; T("PAINT", [p + g - UP * .15, q + g - UP * .15, q + g, p + g], TRIMW, o); T("PAINT", [p - UP * .15, q - UP * .15, q + g - UP * .15, p + g - UP * .15], mul(TRIMW, .8), -UP); [T("PAINT", [e - UP * .15, e + g - UP * .15, e + g, e], TRIMW, s) for e, s in ((p, p - q), (q, q - p))]; T("METAL", [p - UP * .03, q - UP * .03, q + g - UP * .03, p + g - UP * .03], mul(SLATE, .7), UP)


def slab(pts, name="SLATE", col=WHITE):
    T(name, pts, col, UP)


def stair(w, u0, u1, d0, y0, n, run, rise, band="TREAD", cheek=.28, col=WHITE, cheek_h=.32, kind="FLOOR"):
    """n risers going down and outward from a landing edge at depth d0, height y0. Solid cheek walls and one sloping collider."""
    for i in range(n):
        y, d = y0 - i * rise, d0 + i * run; w.q("CONC", u0, u1, y - rise, y, d, mul(col, .86))
        if i < n - 1: T(band, [w.p(u0, y - rise, d), w.p(u1, y - rise, d), w.p(u1, y - rise, d + run), w.p(u0, y - rise, d + run)], col, UP)
    D, Y = d0 + (n - 1) * run, y0 - n * rise
    if cheek:
        for a, b in ((u0 - cheek, u0), (u1, u1 + cheek)):
            P = [(d0 - .02, Y - .6), (D + .25, Y - .6), (D + .25, Y + cheek_h), (D, Y + rise + cheek_h), (d0 - .02, y0 + cheek_h)]
            for u, o in ((a, -w.u), (b, w.u)): T("CONC", [w.p(u, v, d) for d, v in P], mul(col, .95), o)
            for (d, v), (e, x) in zip(P[1:], P[2:]): T("CONC", [w.p(a, v, d), w.p(b, v, d), w.p(b, x, e), w.p(a, x, e)], WHITE, w.n if e - d > -.01 and abs(x - v) > abs(e - d) * 3 else UP)
            c = (a + b) / 2; A, B = w.p(c, y0 + cheek_h, d0), w.p(c, Y + cheek_h, D + .25); lean(A, B, w.u, cheek, .55, "BOX")
    A, B = w.p((u0 + u1) / 2, y0, d0), w.p((u0 + u1) / 2, Y, d0 + n * run); lean(A, B, w.u, u1 - u0, .30, kind); return D, Y


def lean(A, B, side, width, thick, kind="FLOOR"):
    """Sloping box collider whose top face runs from A to B."""
    t = unit(V(*B) - V(*A)); s = unit(V(*side)); up = np.cross(t, s); s, up = (s, up) if up[1] > 0 else (-s, -up); mark(kind, (V(*A) + V(*B)) / 2 - up * thick / 2, np.c_[s, up, np.cross(s, up)], (width, thick, float(np.linalg.norm(V(*B) - V(*A)))))


def rail(P, h=.92, name="METAL", col=IRON, r=.022, bars=True, mid=True):
    """Pipe handrail along a list of ground points, with posts, a lower rail and optional balusters."""
    P = [V(*p) for p in P]
    for p in P: tube(name, p - UP * .05, p + UP * h, r * 1.1, r * 1.1, 4, col)
    for a, b in zip(P, P[1:]):
        tube(name, a + UP * h, b + UP * h, r, r, 4, col)
        if mid: tube(name, a + UP * .14, b + UP * .14, r * .7, r * .7, 3, col)
        if bars:
            k = max(1, int(np.linalg.norm(b - a) / .30)); [tube(name, a + (b - a) * i / k + UP * .14, a + (b - a) * i / k + UP * h, .009, .009, 3, col) for i in range(1, k)]


def pipe(w, u, v0, v1, d=.07, col=TRIMW, r=.045):
    tube("METAL", w.p(u, v0, d), w.p(u, v1, d), r, r, 5, col); [w.b("METAL", u - .07, u + .07, v, v + .05, 0, d + .04, col, top=False) for v in (v0 + (v1 - v0) * .3, v0 + (v1 - v0) * .75)]


# Letters for the tower, as strokes in a 1 m high box: (x0, y0, x1, y1), plus advance
_O = [(.14, 0, .48, 0), (.55, .12, .55, .88), (.48, 1, .14, 1), (.07, .88, .07, .12)]
STROKES = {"M": ([(.07, 0, .07, 1), (.07, 1, .40, .30), (.40, .30, .73, 1), (.73, 1, .73, 0)], .80), "T": ([(0, .94, .62, .94), (.31, 0, .31, .90)], .62), "A": ([(.05, 0, .33, 1), (.33, 1, .61, 0), (.17, .32, .49, .32)], .66),
           "B": ([(.07, 0, .07, 1), (.07, .94, .44, .94), (.07, .52, .46, .52), (.07, .06, .46, .06), (.48, .58, .46, .88), (.52, .12, .52, .46)], .58), "O": (_O, .62), "R": ([(.07, 0, .07, 1), (.07, .94, .46, .94), (.07, .48, .46, .48), (.51, .56, .51, .88), (.28, .48, .56, 0)], .60),
           "P": ([(.07, 0, .07, 1), (.07, .94, .46, .94), (.07, .46, .46, .46), (.51, .54, .51, .88)], .56), "E": ([(.07, 0, .07, 1), (.07, .94, .52, .94), (.07, .52, .44, .52), (.07, .06, .52, .06)], .54), "S": ([(.50, .94, .12, .94), (.07, .88, .07, .58), (.10, .52, .46, .52), (.51, .46, .51, .12), (.46, .06, .06, .06)], .58),
           "Y": ([(.04, 1, .31, .48), (.58, 1, .31, .48), (.31, 0, .31, .48)], .62), "I": ([(.07, 0, .07, 1)], .14), "N": ([(.07, 0, .07, 1), (.07, 1, .55, 0), (.55, 0, .55, 1)], .62), "C": ([(.54, .94, .14, .94), (.07, .86, .07, .14), (.14, .06, .54, .06)], .58),
           "H": ([(.07, 0, .07, 1), (.55, 0, .55, 1), (.07, .52, .55, .52)], .62), "U": ([(.07, 1, .07, .12), (.12, .06, .50, .06), (.55, .12, .55, 1)], .62)}


def bronze(w, text, c, v, h, gap=.13, t=.115):
    """Raised bronze lettering centred at u = c."""
    adv = lambda ch: .36 if ch == " " else STROKES[ch][1] + gap; u = c - (sum(map(adv, text)) - gap) * h / 2
    for ch in text:
        for x0, y0, x1, y1 in STROKES.get(ch, ((),))[0]:
            a, b = np.array([u + x0 * h, v + y0 * h]), np.array([u + x1 * h, v + y1 * h]); k = (b - a) / np.linalg.norm(b - a); n = np.array([-k[1], k[0]]) * t * h / 2; Q = [a - n, b - n, b + n, a + n]
            T("METAL", [w.p(*q, .045) for q in Q], BRONZE, w.n)
            p, q = (Q[0], Q[1]) if k[0] >= 0 else (Q[2], Q[3]); e = q - p; T("METAL", [w.p(*p, 0), w.p(*q, 0), w.p(*q, .045), w.p(*p, .045)], mul(BRONZE, .6), w.u * e[1] - UP * e[0])      # only the shadowed edge
        u += adv(ch) * h


def drape(band, x0, x1, z0, z1, lift, step, col=WHITE, drop=.45):
    """Ground patch that follows the DEM, with skirts so its edge never shows a gap."""
    xs, zs = (np.linspace(a, b, max(1, round((b - a) / step)) + 1) for a, b in ((x0, x1), (z0, z1))); y = lambda x, z: dem(x, z) + lift
    for a, b in zip(xs, xs[1:]):
        for c, d in zip(zs, zs[1:]): T(band, [(a, y(a, d), d), (b, y(b, d), d), (b, y(b, c), c), (a, y(a, c), c)], col, UP)
    for (a, c), (b, d), o in (((x0, z1), (x1, z1), (0, 0, 1)), ((x1, z1), (x1, z0), (1, 0, 0)), ((x1, z0), (x0, z0), (0, 0, -1)), ((x0, z0), (x0, z1), (-1, 0, 0))): T("CONC" if band in ("CONC", "TREAD") else "GRASS", [(a, y(a, c) - drop, c), (b, y(b, d) - drop, d), (b, y(b, d), d), (a, y(a, c), c)], mul(col, .7), o)


def bush(x, y, z, r, h, col, n=7, cone=False):
    """Clipped shrub or columnar juniper in the leaf band."""
    t0 = RNG.random() * 6; rings = ((.72, 0), (1.0, .22), (.62, .62), (.0, 1.0)) if cone else ((.80, 0), (1.0, .42), (.66, .82), (.0, 1.0)); y0, y1 = SHEETS["TS_RoofGround"][1]["LEAF"]; P, uv, c = [], [], []
    for j, (k, v) in enumerate(rings):
        for i in range(n + 1 if k else 1):
            i0 = i; i %= n; a = t0 + 2 * math.pi * (i + .5 * (j % 2)) / n; w = (.93, 1.09, .98, 1.12, .89, 1.03, .95, 1.07)[(i * 3 + j) % 8]; P.append((x + r * k * w * math.cos(a), y + h * v, z + r * k * w * math.sin(a))); uv.append(((i0 + .5 * (j % 2)) * 2 * math.pi * r / n / 12.8 + t0 * .1, 1 - (y1 - 4 - (y1 - y0 - 8) * v) / N)); c.append(mul(col, .62 + .42 * v))
    m = n + 1; fs = [(j * m + i, (j + 1) * m + i, (j + 1) * m + i + 1, j * m + i + 1) for j in range(2) for i in range(n)] + [(2 * m + i, 3 * m, 2 * m + i + 1) for i in range(n)]
    emit("TS_RoofGround", P, uv, c, fs, True)


# ------------------------------------------------------------------------------------------------ walls by name
W_CS, W_CW, W_CE = Wall((CW, CS), (CE, CS)), Wall((CW, -678.15), (CW, CS)), Wall((CE, CS), (CE, TS_))
W_TS, W_TE, W_TN, W_TW = Wall((TW, TS_), (TE, TS_)), Wall((TE, TS_), (TE, TN)), Wall((TE, TN), (TW, TN)), Wall((TW, TN), (TW, TS_))
W_LE, W_SS, W_SE, W_SN = Wall((1199.0, TN), (1199.0, SS)), Wall((1199.0, SS), (SE_X, SS)), Wall((SE_X, SS), (SE_X, SN)), Wall((SE_X, SN), (1183.5, SN))
W_AS = Wall((1168.20, -678.15), (CW, -678.15))          # aisle and south cross gable, facing the entry court
PAIR_U = [CX - CW + d for d in (-4.15, -1.55, 1.55, 4.15)]                    # the four paired lights of the Belmont gable
PAIRS = [(u - .91, u + .91, W_SILL, W_HEAD) for u in PAIR_U]; GBS = [(u - .95, u + .95, GB_SILL, GB_HEAD) for u in PAIR_U]; TRIO = (CX - CW - 1.46, CX - CW + 1.46, 90.40, 91.85)
WEST_PAIRS = [(W_CW.L - t - .91, W_CW.L - t + .91, W_SILL, W_HEAD) for t in (3.0, 6.4)]
DOOR = (1.58, 3.22, F, 88.36)
TOWER_W = {"low": (1.985, 2.915, 89.45, 90.95), "three": (1.57, 3.33, 92.70, 94.00), "trio": (1.48, 3.42, 86.95, 87.90)}
COURT_U = TX - 1168.20; COURT_DOOR = (COURT_U - .98, COURT_U + .98, F, 88.02); TRANSEPT = (COURT_U - 1.65, COURT_U + 1.65, 88.80, 91.70)
SIDE_L = [(u - .46, u + .46, 86.35, 87.95) for u in (1.95, 13.35)]
TABLET_U = SS + 689.05; TABLET = (TABLET_U - 2.0, TABLET_U + 2.0, 86.35, 90.15)
Y_PARAPET, Y_AISLE, Y_LINK, Y_DECK = 89.75, 89.30, 89.02, 95.30


# ------------------------------------------------------------------------------------------------ Copeland Commons: the Belmont gable
def build_chapel():
    global OBJ
    OBJ = "TaborSpace_Building"
    w = W_CS; top = [(0, ch_y(CW) - ROOF_T), (CX - CW, CH_R - ROOF_T), (w.L, ch_y(CE) - ROOF_T)]; gskin(w, "STONE", 0, w.L, Y_SKIRT, top, PAIRS + GBS + [TRIO])
    for h in PAIRS: aperture(w, h, lintel="LIME"); lights(w, h, 2, ("MEDAL0", "MEDAL1"), backed=False)
    aperture(w, TRIO, lintel="LIME"); lights(w, TRIO, 3, ("FIELD", "MEDAL1", "FIELD"), backed=False)
    for h in GBS: aperture(w, h, 0, .12, sill=None, lintel="LIME"); S("GBLOCK", w.r(*h, -.10))
    for a, b in ((-.05, .55), (w.L - .55, w.L + .05)): w.b("STONE", a, b, Y_SKIRT + .4, 86.2, 0, .07, mul(WHITE, .97)); w.b("LIME", a - .03, b + .03, 86.2, 86.32, 0, .10, CREAM, bottom=True)
    w.b("STONE", CX - CW - .15, CX - CW + .15, 88.75, 88.98, 0, .03, mul(WHITE, .7), bottom=True)
    for s, ue in ((-1, PLAN["chapel"][0] - CW), (1, PLAN["chapel"][1] - CW)): rake(w, CX - CW, CH_R, ue, ch_y(CW + ue), PLAN["chapel"][3] - CS, purlins=6)
    w = W_CW; w.skin("STONE", 0, w.L, Y_SKIRT, ch_y(CW) - ROOF_T, WEST_PAIRS); [(aperture(w, h, lintel="LIME"), lights(w, h, 2, ("MEDAL1", "MEDAL0"), backed=False)) for h in WEST_PAIRS]
    w = W_CE; w.skin("STONE", 0, w.L, Y_SKIRT, ch_y(CE) - ROOF_T); pipe(w, .92, 84.75, 88.0); tube("METAL", w.p(.92, 88.0, .07), w.p(.92, 88.38, .55), .045, .045, 5, TRIMW)
    S("HANG", [w.p(.18, 87.98, .09), w.p(1.10, 87.98, .09), w.p(1.10, 88.30, .09), w.p(.18, 88.30, .09)]); w.b("WOOD", .15, 1.13, 87.95, 88.33, 0, .085, CREAM, bottom=True)


# ------------------------------------------------------------------------------------------------ bell tower
def leaf(hinge, yaw, width, flip):
    """Golden-oak door leaf with a leaded upper light, swung about its hinge. flip: the free edge points to -u."""
    R = rot_y(yaw); s = -1 if flip else 1; q = lambda x, v, z: V(hinge[0], 0, hinge[1]) + R @ V(s * x, 0, z) + UP * v; y0, y1, y2 = F + .03, F + .98, F + 1.98; shade = lambda k: mul(OAKDOOR, k)
    top = lambda x: 88.36 - .34 * (1 - (x / width)) ** 1.3 - .03; n = R @ V(0, 0, 1)
    for z, o in ((.028, n), (-.028, -n)):
        for x0, x1, a, b, c in ((0, width, y0, y1, 1), (0, .13, y1, y2, 1), (width - .13, width, y1, y2, 1)): T("WOOD", [q(x0, a, z), q(x1, a, z), q(x1, b, z), q(x0, b, z)], shade(c), o)
        T("WOOD", [q(0, y2, z), q(width, y2, z), q(width, top(width), z), q(width / 2, top(width / 2), z), q(0, top(0), z)], OAKDOOR, o)
        for x0, x1 in ((.11, width / 2 - .04), (width / 2 + .04, width - .11)): T("WOOD", [q(x0, y0 + .16, z * 1.25), q(x1, y0 + .16, z * 1.25), q(x1, y1 - .12, z * 1.25), q(x0, y1 - .12, z * 1.25)], shade(.72), o)
        T("METAL", [q(width - .09, y1 - .12, z * 1.5), q(width - .04, y1 - .12, z * 1.5), q(width - .04, y1 + .12, z * 1.5), q(width - .09, y1 + .12, z * 1.5)], BRONZE, o)
    glass([q(.13, y1, 0), q(width - .13, y1, 0), q(width - .13, y2, 0), q(.13, y2, 0)], n)
    box("WOOD", q(width / 2, y1 + .5, 0), (width - .26, .035, .03), OAKDOOR, R=R, skip="ew")
    for x, o in ((0, -s), (width, s)): T("WOOD", [q(x, y0, -.028), q(x, y0, .028), q(x, top(x), .028), q(x, top(x), -.028)], shade(.8), R @ V(o, 0, 0))


def build_tower():
    global OBJ
    OBJ = "TaborSpace_Building"
    low, three, trio = TOWER_W["low"], TOWER_W["three"], TOWER_W["trio"]; yc = 94.42
    W_TS.skin("STONE", 0, W_TS.L, Y_SKIRT, yc, [DOOR, low, three]); W_TE.skin("STONE", 0, W_TE.L, Y_SKIRT, yc, [trio, low, three]); W_TN.skin("STONE", 0, W_TN.L, 88.4, yc, [three]); W_TW.skin("STONE", 0, W_TW.L, 88.9, yc, [three])
    for w in (W_TS, W_TE, W_TN, W_TW): aperture(w, three, .30); lights(w, three, 3, ("LANCET",), .30)
    for w in (W_TS, W_TE): aperture(w, low, .24); lights(w, low, 1, ("LANCET",), .24)
    aperture(W_TE, trio, lintel="LIME"); lights(W_TE, trio, 3, ("SMALL",), backed=False)
    aperture(W_TS, DOOR, .36, .34, sill=None); A = tudor(DOOR, .36); I = tudor(DOOR, .36, inset=.07)
    for (a, b), (c, d), (p, q), (r, s) in zip(A, A[1:], I, I[1:]): T("WOOD", [W_TS.p(p, q, -.20), W_TS.p(r, s, -.20), W_TS.p(c, d, -.20), W_TS.p(a, b, -.20)], OAKDOOR, W_TS.n, W_TS.u); T("WOOD", [W_TS.p(p, q, -.32), W_TS.p(r, s, -.32), W_TS.p(r, s, -.20), W_TS.p(p, q, -.20)], mul(OAKDOOR, .7), -UP, W_TS.u)
    for a, b in ((DOOR[0], DOOR[0] + .07), (DOOR[1] - .07, DOOR[1])): W_TS.b("WOOD", a, b, F, A[0][1], -.32, -.20, OAKDOOR, top=False)
    wd = (DOOR[1] - DOOR[0]) / 2 - .075                 # both leaves stand open, as in the 2011 photograph
    leaf(W_TS.xz(DOOR[0] + .05, -.14), math.radians(-102), wd, False); leaf(W_TS.xz(DOOR[1] - .05, -.14), math.radians(100), wd, True)
    T("LIME", [W_TS.p(DOOR[0], F, 0), W_TS.p(DOOR[1], F, 0), W_TS.p(DOOR[1], F, -.36), W_TS.p(DOOR[0], F, -.36)], CREAM, UP)
    c = W_TS.p(2.40, 88.86, 0); tube("METAL", c, c + V(0, .10, .30), .018, .018, 4, IRON); tube("METAL", c + V(0, .14, .30), c + V(0, -.06, .30), .035, .13, 7, IRON); E("warm", [c + V(.11 * math.cos(t), -.055, .30 + .11 * math.sin(t)) for t in np.arange(6) * math.pi / 3], -UP)
    S("NUMBER", W_TS.r(3.50, 3.86, 87.35, 87.53, .012))
    # two-stage buttresses with weathered caps, on the east face and the exposed south-west corner
    for w, a, b in ((W_TE, 0, .56), (W_TE, W_TE.L - .56, W_TE.L), (W_TS, 0, .42)):
        for v0, v1, d in ((Y_SKIRT + .3, 89.05, .30), (89.05, 92.20, .15)):
            if w is W_TS and v0 < 89: continue             # below this the commons roof covers the corner
            w.b("STONE", a, b, v0, v1, 0, d, top=False); T("LIME", [w.p(a - .03, v1 - .05, d + .05), w.p(b + .03, v1 - .05, d + .05), w.p(b + .03, v1 + .24, 0), w.p(a - .03, v1 + .24, 0)], CREAM, UP, w.u); w.q("LIME", a - .03, b + .03, v1 - .16, v1 - .05, d + .05, CREAM)
            for u, o in ((a - .03, -w.u), (b + .03, w.u)): T("LIME", [w.p(u, v1 - .16, 0), w.p(u, v1 - .16, d + .05), w.p(u, v1 - .05, d + .05), w.p(u, v1 + .24, 0)], CREAM, o)
            T("LIME", [w.p(a - .03, v1 - .16, 0), w.p(b + .03, v1 - .16, 0), w.p(b + .03, v1 - .16, d + .05), w.p(a - .03, v1 - .16, d + .05)], mul(CREAM, .7), -UP, w.u)
    bronze(W_TE, "MT TABOR", 2.49, 88.96, .25); bronze(W_TE, "PRESBYTERIAN", 2.49, 88.58, .25); bronze(W_TE, "CHURCH", 2.49, 88.20, .25)
    # string course, battered parapet and battlements: a stout merlon on each corner, three between
    yb, cm = 96.03, .98
    for w in (W_TS, W_TE, W_TN, W_TW):
        w.run("LIME", [(0, yc), (.15, yc + .13), (.15, yc + .28), (.06, yc + .38)], 1, 1, CREAM); w.run("STONE", [(.06, yc + .38), (.06, yb)], 1, 1); w.run("LIME", [(.06, yb), (-.30, yb)], 1, 1, CREAM); w.run("STONE", [(-.30, yb), (-.30, Y_DECK)], 1, 1, mul(WHITE, .8))
        a, b = -.06 + cm, w.L + .06 - cm; m = .70; g = (b - a - 3 * m) / 4
        for i in range(3):
            u = a + g + i * (m + g); w.b("STONE", u, u + m, yb, 96.44, -.30, .06, top=False); w.q("STONE", u, u + m, yb, 96.44, -.30, mul(WHITE, .8), True); w.b("LIME", u - .04, u + m + .04, 96.44, 96.52, -.34, .10, CREAM, bottom=True)
    x0, x1, z0, z1 = TW - .06, TE + .06, TN - .06, TS_ + .06
    for sx in (0, 1):
        for sz in (0, 1):
            c = (x0 + cm / 2 if sx == 0 else x1 - cm / 2, z0 + cm / 2 if sz == 0 else z1 - cm / 2); box("STONE", (c[0], (yb + 96.72) / 2, c[1]), (cm, 96.72 - yb, cm), skip="tb"); box("LIME", (c[0], 96.76, c[1]), (cm + .10, .09, cm + .10), CREAM, skip="")
    for w, u in ((W_TE, .75), (W_TS, W_TS.L - .75)): w.b("LIME", u - .17, u + .17, yc - .34, yc, 0, .24, mul(CREAM, .9), bottom=True)       # scupper blocks under the string
    slab([(TW, Y_DECK, TS_), (TE, Y_DECK, TS_), (TE, Y_DECK, TN), (TW, Y_DECK, TN)], "MEMBRANE")


# ------------------------------------------------------------------------------------------------ sanctuary, link bay, porch, entry court
def build_sanctuary():
    global OBJ
    OBJ = "TaborSpace_Building"
    # link bay between tower and nave: three-light window, slit light, corbelled parapet
    w = W_LE; a, b = (3.05, 4.65, 86.80, 87.88), (1.05, 1.60, 86.80, 87.88); w.skin("STONE", 0, w.L, Y_SKIRT, 89.30, [a, b]); aperture(w, a, .24); lights(w, a, 3, ("SMALL",), .24); aperture(w, b, .14); lights(w, b, 1, ("LANCET",), .14)
    w.b("LIME", 0, w.L, 89.30, 89.43, -.30, .16, CREAM, ends=True, bottom=True); [w.b("LIME", u, u + .20, 88.98, 89.30, 0, .15, CREAM, bottom=True) for u in (.5, 1.7, 2.9, 4.1, 5.15)]; w.q("STONE", 0, w.L, Y_LINK - .1, 89.30, -.30, mul(WHITE, .8), True)
    W_SS.skin("STONE", 0, W_SS.L, Y_SKIRT, sn_y(SS) - ROOF_T)
    # 55th Avenue gable: organ wall, so a blind carved triptych instead of a window
    w = W_SE; uc = SS - SZ; top = [(0, sn_y(SS) - ROOF_T), (uc, SN_R - ROOF_T), (w.L, sn_y(SN) - ROOF_T)]; slit = (.62, 1.12, 86.9, 88.0); cream = (TABLET_U - 2.35, TABLET_U + .40, 84.95, 85.62)
    gskin(w, "STONE", 0, w.L, Y_SKIRT, top, [TABLET, slit, cream]); aperture(w, TABLET, .58, .10, sill=None); picture("TABLET", w, [(TABLET[0], TABLET[2]), (TABLET[1], TABLET[2])] + tudor(TABLET, .58)[::-1], -.09, TABLET)
    w.b("LIME", TABLET[0] - .15, TABLET[1] + .12, TABLET[2] - .18, TABLET[2], -.1, .09, srgb(176, 150, 122), bottom=True); aperture(w, slit); lights(w, slit, 1, ("LANCET",)); A = tudor((TABLET[0] - .30, TABLET[1] + .30, 0, TABLET[3] + .32), .60); B = tudor(TABLET, .58)
    for (p, q), (r, s), (t, x), (y, z) in zip(A, A[1:], B, B[1:]): T("STONE", [w.p(t, x, .025), w.p(y, z, .025), w.p(r, s, .025), w.p(p, q, .025)], mul(WHITE, .88), w.n, w.u); T("STONE", [w.p(t, x, 0), w.p(y, z, 0), w.p(y, z, .025), w.p(t, x, .025)], mul(WHITE, .6), -UP, w.u)
    aperture(w, cream, 0, .10, sill=None, lintel="LIME"); w.q("PAINT", *cream, -.09, CREAM); [w.b("PAINT", u - .04, u + .04, cream[2], cream[3], -.09, -.04, TRIMW, top=False) for u in (cream[0] + .04, (cream[0] + cream[1]) / 2, cream[1] - .04)]
    for ze in (PLAN["sanctuary"][3], PLAN["sanctuary"][2]): rake(w, uc, SN_R, SS - ze, sn_y(ze), PLAN["sanctuary"][1] - SE_X, purlins=6)
    w.b("METAL", 2.05, 2.55, 85.2, 86.15, 0, .22, GALV, bottom=True); tube("METAL", w.p(2.3, 86.15, .1), w.p(2.3, 88.5, .1), .03, .03, 4, GALV)      # electric meter cabinet by the corner
    # north nave wall: four small triple lights
    w = W_SN; H = [(u - 1.0, u + 1.0, 86.62, 87.52) for u in (2.7, 6.1, 9.5, 12.9)]; w.skin("STONE", 0, w.L, Y_SKIRT, sn_y(SN) - ROOF_T, H); [(aperture(w, h, lintel=None), lights(w, h, 3, ("MEDAL0", "FIELD", "MEDAL1"))) for h in H]
    for u in (4.4, 11.2): w.b("STONE", u - .3, u + .3, Y_SKIRT + .3, 86.5, 0, .30, top=False); T("LIME", [w.p(u - .33, 86.45, .34), w.p(u + .33, 86.45, .34), w.p(u + .33, 86.95, 0), w.p(u - .33, 86.95, 0)], CREAM, UP)
    W_SN2 = Wall((1183.5, SN), (1168.4, SN)); W_SN2.q("STONE", 0, W_SN2.L, 83.0, sn_y(SN) - ROOF_T)       # behind the Russell Wing and its annexe
    w = Wall((1168.4, SN), (1168.4, SS)); uc = SZ - SN; gskin(w, "STONE", 0, w.L, 85.0, [(0, sn_y(SN) - ROOF_T), (uc, SN_R - ROOF_T), (w.L, sn_y(SS) - ROOF_T)])
    # cross gables with the big three-light windows
    w = W_AS; r = TR_H - .22; gs = (COURT_U - r, COURT_U + r); w.skin("STONE", 0, gs[0], Y_SKIRT, Y_PARAPET - .12, [SIDE_L[0]]); w.skin("STONE", gs[1], w.L, Y_SKIRT, Y_PARAPET - .12, [SIDE_L[1]])
    gskin(w, "STONE", *gs, Y_SKIRT, [(gs[0], tr_y(TX - r) - ROOF_T), (COURT_U, TR_R - ROOF_T), (gs[1], tr_y(TX + r) - ROOF_T)], [COURT_DOOR, TRANSEPT]); aperture(w, TRANSEPT, .62); lights(w, TRANSEPT, 3, ("FIG0", "FIG1", "FIG2"), .62)
    for h in SIDE_L: aperture(w, h); lights(w, h, 1, ("LANCET",))
    for a, b in ((0, gs[0]), (gs[1], w.L)):             # dark-capped aisle parapet
        w.b("LIME", a, b, Y_PARAPET - .12, Y_PARAPET, -.32, .07, PURLIN, bottom=True); w.q("STONE", a, b, Y_AISLE - .1, Y_PARAPET - .12, -.28, mul(WHITE, .8), True)
    for u in (COURT_U - TR_H, COURT_U + TR_H): rake(w, COURT_U, TR_R, u, TR_R - SN_S * TR_H, .36, purlins=3)
    n = Wall((TX + r, -696.25), (TX - r, -696.25)); h = (r - 1.65, r + 1.65, 89.55, 91.70); gskin(n, "STONE", 0, 2 * r, 86.0, [(0, tr_y(TX + r) - ROOF_T), (r, TR_R - ROOF_T), (2 * r, tr_y(TX - r) - ROOF_T)], [h]); aperture(n, h, .62); lights(n, h, 3, ("FIG2", "FIG0", "FIG1"), .62)
    for u in (r - TR_H, r + TR_H): rake(n, r, TR_R, u, TR_R - SN_S * TR_H, .36, purlins=3)
    # west entrance under its flat canopy, sixteen steps above Belmont
    u0, u1, v0, v1 = COURT_DOOR; aperture(w, COURT_DOOR, .26, .24, sill=None); A = tudor(COURT_DOOR, .26); w.b("WOOD", u0, u1, 87.56, 87.68, -.22, -.12, OAKDOOR, ends=False, bottom=True); picture("LANCET", w, [(u0, 87.68), (u1, 87.68)] + A[::-1], -.18)
    for s in (0, 1):
        a, b = (u0 + .02, COURT_U - .01) if s == 0 else (COURT_U + .01, u1 - .02); w.b("WOOD", a, b, F + .02, F + .95, -.22, -.14, OAKDOOR, top=False); [w.b("WOOD", p, q, F + .95, 87.56, -.22, -.14, OAKDOOR, top=False) for p, q in ((a, a + .12), (b - .12, b))]
        w.q("WOOD", a + .14, b - .14, F + .18, F + .84, -.132, mul(OAKDOOR, .74)); glass(w.r(a + .12, b - .12, F + .95, 87.56, -.17), w.n); w.b("METAL", (b - .1 if s == 0 else a + .05), (b - .05 if s == 0 else a + .10), F + .85, F + 1.25, -.14, -.07, BRONZE, bottom=True)
    S("FOYER", w.r(u0 - .5, u1 + .5, F - .1, 88.2, -1.4)); S("CREMA", w.r(COURT_U - .88, COURT_U - .28, F + 1.18, F + 1.38, -.160))
    x0, x1, z0, z1 = PLAN["canopy"]; a, b = x0 - 1168.20, x1 - 1168.20; D = z1 - z0; w.b("PAINT", a, b, 88.26, 88.52, 0, D, TRIMW, bottom=True); T("MEMBRANE", [w.p(a, 88.525, .02), w.p(b, 88.525, .02), w.p(b, 88.525, D - .02), w.p(a, 88.525, D - .02)], WHITE, UP)
    S("WELCOME", w.r(COURT_U - 1.15, COURT_U + 1.15, 88.28, 88.50, D + .006))
    for u in (a + .22, b - .22): w.b("WOOD", u - .09, u + .09, F - .02, 88.26, D - .30, D - .12, TIMB, top=False); w.q("WOOD", u - .09, u + .09, F, 88.26, D - .30, TIMB, True); q = w.p(u, F, D - .21); mark("POLE", q, None, (.22, 2.3, .22)); [T("WOOD", [w.p(u + s * .09, 87.62, D - .21), w.p(u + s * .62, 88.26, D - .21), w.p(u + s * .45, 88.26, D - .21), w.p(u + s * .09, 87.84, D - .21)], TIMB, w.n) for s in (-1, 1)]
    E("warm", [w.p(COURT_U + .17 * math.cos(t), 88.255, 1.1 + .17 * math.sin(t)) for t in np.arange(8) * math.pi / 4], -UP)
    cu0, cu1, land = 5.0, 10.0, 2.25; g = dem(1168.2 + COURT_U, -671.0) + .10; n = round((F - g) / .170); T("TREAD", [w.p(cu0 - .3, F, 0), w.p(cu1 + .3, F, 0), w.p(cu1 + .3, F, land), w.p(cu0 - .3, F, land)], CREAM, UP, w.u)
    for u, o in ((cu0 - .3, -w.u), (cu1 + .3, w.u)): T("CONC", [w.p(u, Y_SKIRT, 0), w.p(u, Y_SKIRT, land), w.p(u, F, land), w.p(u, F, 0)], WHITE, o)
    D, Y = stair(w, cu0, cu1, land, F, n, .300, (F - g) / n, col=CREAM); mark("FLOOR", w.p(COURT_U, F - .15, land / 2), np.c_[w.u, UP, w.n], (cu1 - cu0 + .6, .30, land))
    for u in (cu0 - .15, COURT_U, cu1 + .15):
        e = 0 if u == COURT_U else .32; P = [w.p(u, F + e, .25 if u != COURT_U else land), w.p(u, F + e, land), w.p(u, (F + Y) / 2 + e, (land + D) / 2), w.p(u, Y + e, D + .12)]; rail(P[1:] if u == COURT_U else P, .92 - e * .9, bars=False)
    # slate-roofed porch on 55th: panelled white door in its south side, steps climbing north along the wall, pipe rail
    fl = 85.56; s = Wall((SE_X, -691.20), (1201.95, -691.20)); e = Wall((1201.95, -691.20), (1201.95, SN)); n_ = Wall((1201.95, SN), (SE_X, SN)); rz, ry, rs = -693.55, 90.72, .90; py = lambda z: ry - rs * abs(z - rz); d = (.40, 1.36, fl, 87.66)
    s.skin("STONE", 0, s.L, Y_SKIRT, py(-691.2) - .2, [d]); aperture(s, d, 0, .14, sill=None); s.q("PAINT", d[0], d[1], fl, fl + 1.20, -.12, TRIMW); s.b("PAINT", d[0], d[1], fl + 1.20, fl + 1.28, -.12, -.06, TRIMW, ends=False); [s.b("PAINT", a, b, fl + 1.28, d[3], -.12, -.07, TRIMW, top=False) for a, b in ((d[0], d[0] + .1), (d[1] - .1, d[1]), ((d[0] + d[1]) / 2 - .04, (d[0] + d[1]) / 2 + .04))]
    S("FOYER", s.r(d[0] - .1, d[1] + .1, fl + 1.2, d[3], -.30), sub=(.2, .5, .7, .9)); glass(s.r(d[0] + .1, d[1] - .1, fl + 1.28, d[3], -.10), s.n); w3 = (e.L / 2 - .85, e.L / 2 + .85, 86.55, 87.75)
    gskin(e, "STONE", 0, e.L, Y_SKIRT, [(0, py(-691.2) - .2), (-691.2 - rz, ry - .2), (e.L, py(SN) - .2)], [w3]); aperture(e, w3, lintel="LIME"); lights(e, w3, 3, ("SMALL",)); n_.skin("STONE", 0, n_.L, Y_SKIRT, py(SN) - .2)
    for ze in (PLAN["porch"][3], PLAN["porch"][2]): rake(e, -691.2 - rz, ry, -691.2 - ze, py(ze), .51, .24, 3, .11); slab([(SE_X - .02, ry, rz), (1202.46, ry, rz), (1202.46, py(ze), ze), (SE_X - .02, py(ze), ze)]); o = 1 if ze > rz else -1; eave((SE_X, py(ze), ze), (1202.46, py(ze), ze), (0, 0, o), abs(ze - (-691.2 if o > 0 else SN)), py(ze) - .24, False)
    u = s.L - .12; s.b("WOOD", u - .10, u + .06, F + .55, 88.05, .02, .16, TIMB, top=False); s.b("STONE", u - .42, u + .12, Y_SKIRT + .5, F + .42, .02, .50, top=False); T("LIME", [s.p(u - .46, F + .42, .56), s.p(u + .16, F + .42, .56), s.p(u + .16, F + .74, .02), s.p(u - .46, F + .74, .02)], CREAM, UP); s.b("LIME", u - .46, u + .16, F + .30, F + .42, .02, .56, CREAM, top=False, bottom=True); [T("LIME", [s.p(v, F + .42, .02), s.p(v, F + .42, .56), s.p(v, F + .74, .02)], CREAM, o) for v, o in ((u - .46, -s.u), (u + .16, s.u))]
    g = dem(1200.9, -689.2) + .16; n = 4; r_ = (fl - g) / n; T("CONC", [s.p(.02, fl, 0), s.p(1.5, fl, 0), s.p(1.5, fl, .75), s.p(.02, fl, .75)], WHITE, UP); stair(s, .02, 1.5, .75, fl, n, .30, r_, "CONC", 0); T("CONC", [s.p(1.5, g - .5, 0), s.p(1.5, g - .5, .75), s.p(1.5, fl, .75), s.p(1.5, fl, 0)], mul(WHITE, .9), s.u)
    for i in range(n - 1): a = .75 + i * .30; T("CONC", [s.p(1.5, g - .5, a), s.p(1.5, g - .5, a + .3), s.p(1.5, fl - (i + 1) * r_, a + .3), s.p(1.5, fl - (i + 1) * r_, a)], mul(WHITE, .9), s.u)
    rail([s.p(1.44, fl, .12), s.p(1.44, fl, .75), s.p(1.44, g, 1.95)], .90, col=TRIMW, bars=False); mark("FLOOR", s.p(.76, fl - .15, .375), np.c_[s.u, UP, s.n], (1.48, .30, .75))


def build_roofs():
    """Slate-grey shingle roofs; every ridge and valley comes from the survey outline and the 2023 ortho."""
    global OBJ
    OBJ = "TaborSpace_Roof"
    x0, x1, _, zs = PLAN["chapel"]; X0, X1, ZN, ZS = PLAN["sanctuary"]; zr = SZ + (SN_R - CH_R) / SN_S; zv = SZ + (SN_R - ch_y(x0)) / SN_S; ye = ch_y(x0)                # chapel ridge dies into the nave roof at zr, its eaves at zv
    slab([(CX, CH_R, zs), (CX, CH_R, zr), (x0, ye, zv), (x0, ye, zs)])
    yt = ch_y(TW); slab([(CX, CH_R, zs), (x1, ye, zs), (x1, ye, TS_), (CX, CH_R, TS_)]); slab([(CX, CH_R, TS_), (TW, yt, TS_), (TW, yt, TN), (CX, CH_R, TN)]); slab([(CX, CH_R, TN), (x1, ye, TN), (x1, ye, zv), (CX, CH_R, zr)])   # notched round the tower
    eave((x1, ye, zs), (x1, ye, TS_), (1, 0, 0), x1 - CE, ch_y(CE) - ROOF_T); eave((x0, ye, -678.15), (x0, ye, zs), (-1, 0, 0), CW - x0, ch_y(CW) - ROOF_T)
    za = -682.70; ya = sn_y(za); R = lambda x, z: (x, sn_y(z), z); slab([R(X0, SZ), R(X0, za), R(x0, za), R(x0, SZ)]); slab([R(x0, SZ), R(x0, zv), (CX, CH_R, zr), R(CX, SZ)]); slab([R(CX, SZ), (CX, CH_R, zr), R(x1, zv), R(x1, SZ)]); slab([R(x1, SZ), R(x1, ZS), R(X1, ZS), R(X1, SZ)])
    slab([R(X0, SZ), R(X1, SZ), R(X1, ZN), R(X0, ZN)]); eave(R(1199.1, ZS), R(X1, ZS), (0, 0, 1), ZS - SS, sn_y(SS) - ROOF_T); eave(R(X1, ZN), R(1183.7, ZN), (0, 0, -1), SN - ZN, sn_y(SN) - ROOF_T)
    for zf, sg in ((-677.79, 1), (-696.61, -1)):        # cross gables
        yl = TR_R - SN_S * TR_H; zi, zj = SZ + sg * (SN_R - TR_R) / SN_S, SZ + sg * (SN_R - yl) / SN_S
        for s in (-1, 1): e = TX + s * TR_H; slab([(TX, TR_R, zi), (TX, TR_R, zf), (e, yl, zf), (e, yl, zj)]); eave((e, yl, zf), (e, yl, zj), (s, 0, 0), .22, yl - .03, False)
    for a, b in ((X0, TX - TR_H + .25), (TX + TR_H - .25, 1183.60)): slab([(a, Y_AISLE, -678.40), (b, Y_AISLE, -678.40), (b, Y_AISLE, za - .1), (a, Y_AISLE, za - .1)], "MEMBRANE"); T("BOARD", [(a, Y_AISLE, za), (b, Y_AISLE, za), (b, ya, za), (a, ya, za)], SOFF, (0, 0, 1))
    slab([(1195.6, Y_LINK, TN), (1198.75, Y_LINK, TN), (1198.75, Y_LINK, SS - .3), (1195.6, Y_LINK, SS - .3)], "MEMBRANE")
    for a, b in (((CX, CH_R, zs), (CX, CH_R, zr)), ((X0, SN_R, SZ), (X1, SN_R, SZ)), ((TX, TR_R, -677.8), (TX, TR_R, -686.1)), ((TX, TR_R, -696.6), (TX, TR_R, -691.0))):                    # ridge caps
        a, b = V(*a), V(*b); s = unit(np.cross(UP, b - a)) * .17
        for k in (-1, 1): T("SLATE", [a + UP * .035, b + UP * .035, b + s * k - UP * .125, a + s * k - UP * .125], mul(WHITE, .82), UP + s * k)
    chim = lambda x, z, y0, y1, a=.62, b=.62: (box("BRICK", (x, (y0 + y1) / 2, z), (a, y1 - y0, b), DKBRICK, skip="tb"), box("LIME", (x, y1 + .05, z), (a + .14, .10, b + .14), CREAM, skip=""), tube("METAL", (x, y1 + .1, z), (x, y1 + .42, z), .13, .13, 7, DKBRICK, True))
    chim(1183.25, -679.15, 88.9, 91.7); chim(1168.75, -694.75, 88.0, 95.2, .75, .75)
    for x, z in ((1197.4, -684.6), (1186.6, -692.6), (1193.6, -692.0), (1171.6, -685.2)): y = sn_y(z); tube("METAL", (x, y - .1, z), (x, y + .42, z), .055, .055, 6, TRIMW, True)
    for x in (1192.4, 1172.6): box("METAL", (x, SN_R + .05, SZ), (1.1, .14, .46), GALV, skip="b")


# ------------------------------------------------------------------------------------------------ parish house (1929) and Russell Wing (1965)
def build_parish():
    global OBJ
    OBJ = "TaborSpace_Building"
    y_f = lambda z: P_R - P_S * abs(z - P_RZ); y_r = lambda x: P_R - P_S * abs(x - P_RX); C = STUCC; eS = 93.68; flat_y, flat_x = 93.95, P_RX + (P_R - 93.95) / P_S
    rows = ((83.45, 84.75), (86.95, 88.87), (90.28, 92.20)); W_S, W_E, W_N, W_W = Wall((PW, PS), (PE, PS)), Wall((PE, PS), (PE, PN)), Wall((PE, PN), (PW, PN)), Wall((PW, PN), (PW, PS)); room = lambda i: f"ROOM{i % 3}"
    # Belmont front: centre gable over the entrance
    w = W_S; c = 1161.0 - PW; gw = 2.30; H = [(u - wd, u + wd, a, b) for u, wd in ((1.75, .72), (4.15, .72), (11.15, .72), (13.05, .42)) for a, b in rows]; door = (c - .95, c + .95, 84.40, 86.95); mid = (c - .92, c + .92, 88.0, 90.0); arch = (c - .36, c + .36, 92.55, 94.0); hi = (c - .72, c + .72, 90.55, 92.0)
    w.skin("STUCCO", 0, c - gw, Y_SKIRT, eS, H[:6], col=C); w.skin("STUCCO", c + gw, w.L, Y_SKIRT, eS, H[6:], col=C); gskin(w, "STUCCO", c - gw, c + gw, Y_SKIRT, [(c - gw, 93.75), (c, 95.55), (c + gw, 93.75)], [door, mid, arch], col=C)
    for i, h in enumerate(H): sash(w, h, room(i), 1 if h[1] - h[0] < 1 or h[2] < 84 else 2, transom=h[2] > 84)
    sash(w, mid, "ROOM1"); aperture(w, arch, .30, .14, "STUCCO", C); lights(w, arch, 1, ("LANCET",), .30, d=-.14)
    for s in (-1, 1): A, B = (c, 95.55), (c + s * gw, 93.75); w_ = lambda p, d, v=0: w.p(p[0], p[1] + v, d); T("LIME", [w_(A, .06, .12), w_(B, .06, .12), w_(B, .06, -.06), w_(A, .06, -.06)], CREAM, w.n, w.u); T("LIME", [w_(A, .06, .12), w_(B, .06, .12), w_(B, -.34, .12), w_(A, -.34, .12)], CREAM, UP); T("STUCCO", [w_(A, -.34, .12), w_(B, -.34, .12), w_(B, -.34, -1), w_(A, -.34, -1)], C, -w.n); w.b("LIME", c + s * gw - .16, c + s * gw + .16, 93.55, 94.25, -.34, .09, CREAM, bottom=True)
    aperture(w, door, .40, .32, "STUCCO", C, sill=None); w.b("WOOD", door[0], door[1], 86.28, 86.40, -.30, -.20, OAKDOOR, ends=False, bottom=True); picture("LANCET", w, [(door[0], 86.40), (door[1], 86.40)] + tudor(door, .40)[::-1], -.26)
    for a, b in ((door[0] + .03, c - .01), (c + .01, door[1] - .03)): w.q("WOOD", a, b, 84.42, 86.28, -.25, OAKDOOR); w.b("WOOD", a + .14, b - .14, 84.62, 85.25, -.25, -.235, mul(OAKDOOR, .75)); S("FOYER", w.r(a + .14, b - .14, 85.42, 86.12, -.24), sub=(.3, .4, .6, .8))
    for u in (door[0] - .26, door[1] + .06): w.b("LIME", u, u + .20, Y_SKIRT + .5, 86.90, 0, .14, CREAM, top=False)
    w.b("LIME", door[0] - .32, door[1] + .32, 86.98, 87.18, 0, .20, CREAM, bottom=True); gy = dem(1161.0, -666.6) + .14; n = round((84.40 - gy) / .178); T("CONC", [w.p(c - 1.9, 84.40, 0), w.p(c + 1.9, 84.40, 0), w.p(c + 1.9, 84.40, .6), w.p(c - 1.9, 84.40, .6)], WHITE, UP)
    D, Y = stair(w, c - 1.9, c + 1.9, .6, 84.40, n, .30, (84.40 - gy) / n, "CONC"); mark("FLOOR", w.p(c, 84.25, .3), np.c_[w.u, UP, w.n], (3.8, .30, .6)); [T("CONC", [w.p(u, Y_SKIRT, 0), w.p(u, Y_SKIRT, .6), w.p(u, 84.72, .6), w.p(u, 84.72, 0)], WHITE, o) for u, o in ((c - 2.18, -w.u), (c + 2.18, w.u))]
    rail([w.p(c, 84.40, .6), w.p(c, (84.40 + Y) / 2, (.6 + D) / 2), w.p(c, Y, D + .1)], .9, bars=False)
    # end gables of the front range, parapeted, with an arched attic light
    for w, near, far in ((W_E, PS, P_RZ), (W_W, None, None)):
        west = w is W_W; uc = w.L - (PS - P_RZ) if west else PS - P_RZ; f0, f1 = (uc - 3.60, w.L) if west else (0, uc + 3.60); top = [(f0, y_f(-676.1 if west else PS) + .22), (uc, P_R + .22), (f1, y_f(PS if west else -676.1) + .22)]; arch = (uc - .33, uc + .33, 93.25, 94.85)
        H = [(uc + s * 1.72 - .70, uc + s * 1.72 + .70, a, b) for s in (-1, 1) for a, b in rows]; gskin(w, "STUCCO", f0, f1, Y_SKIRT, top, H + [arch], col=C); [sash(w, h, room(i + 1), 2 if h[2] > 84 else 1, transom=h[2] > 84) for i, h in enumerate(H)]; aperture(w, arch, .28, .14, "STUCCO", C); lights(w, arch, 1, ("LANCET",), .28, d=-.14)
        for a, b in ((top[0], top[1]), (top[1], top[2])): k = unit(w.p(*b) - w.p(*a)); T("LIME", [w.p(a[0], a[1], .06), w.p(b[0], b[1], .06), w.p(b[0], b[1] + .11, .06), w.p(a[0], a[1] + .11, .06)], CREAM, w.n, k); T("LIME", [w.p(a[0], a[1] + .11, .06), w.p(b[0], b[1] + .11, .06), w.p(b[0], b[1] + .11, -.32), w.p(a[0], a[1] + .11, -.32)], CREAM, UP, k); T("STUCCO", [w.p(a[0], a[1] + .11, -.32), w.p(b[0], b[1] + .11, -.32), w.p(b[0], b[1] - .5, -.32), w.p(a[0], a[1] - .5, -.32)], C, -w.n)
        r0, r1 = (0, f0) if west else (f1, w.L); ev = y_r(PW) - .1 if west else 94.15; st = [(r0 + (r1 - r0) * (i + .5) / 7) for i in range(7)] if west else [r0 + 1.15]; H = [(u - (.72 if west else .40), u + (.72 if west else .40), a, b) for u in st for a, b in rows]; w.skin("STUCCO", r0, r1, Y_SKIRT, ev, H, col=C)
        for i, h in enumerate(H): sash(w, h, room(i * 2 + i // 3), 2 if west and h[2] > 84 else 1, transom=h[2] > 84)
        if not west: w.b("LIME", r0, r1, ev, ev + .10, -.30, .06, CREAM, bottom=True); pipe(w, r0 + .32, 83.6, 93.6, col=srgb(120, 104, 96)); w.b("METAL", r0 + .17, r0 + .47, 93.45, 93.75, 0, .2, srgb(120, 104, 96), bottom=True)
        else: [pipe(w, u, 83.0, ev - .1, col=mul(STUCC, .8)) for u in (r0 + .35, r1 - .25)]
    w = W_N; fu = PE - flat_x; H = [(u - .72, u + .72, a, b) for u in (2.4, 5.6, 8.9, 12.2) for a, b in rows]; w.skin("STUCCO", 0, fu, Y_SKIRT, flat_y + .2, [h for h in H if h[1] < fu], col=C); gskin(w, "STUCCO", fu, w.L, Y_SKIRT, [(fu, flat_y), (PE - P_RX, P_R), (w.L, y_r(PW))], [h for h in H if h[0] > fu], col=C)
    for i, h in enumerate(H): sash(w, h, room(i), 2 if h[2] > 84 else 1, transom=h[2] > 84)
    w.b("LIME", 0, fu, flat_y + .2, flat_y + .3, -.3, .06, CREAM, bottom=True)
    for w in (W_S, W_W, W_N): w.b("LIME", 0, w.L, 86.10, 86.24, 0, .05, mul(STUCC, 1.08), ends=True, bottom=True)
    OBJ = "TaborSpace_Roof"; x0, x1, z0, z1 = PLAN["parish"]; yS = y_f(z1); zb = P_RZ - (P_R - flat_y) / P_S; c = 1161.0
    slab([(PW + .3, P_R, P_RZ), (PE - .3, P_R, P_RZ), (PE - .3, yS, z1), (PW + .3, yS, z1)]); eave((PW, yS, z1), (c - gw, yS, z1), (0, 0, 1), .33, eS, True); eave((c + gw, yS, z1), (PE, yS, z1), (0, 0, 1), .33, eS, True)
    zi = P_RZ + (P_R - 95.55) / P_S
    for s in (-1, 1): slab([(c, 95.55, zi), (c, 95.55, PS - .3), (c + s * gw, 93.75, PS - .3), (c + s * gw, 93.75, P_RZ + (P_R - 93.75) / P_S)])
    zc = P_RZ - (P_R - y_r(x0)) / P_S; slab([(P_RX, P_R, P_RZ), (P_RX, P_R, z0), (x0, y_r(x0), z0), (x0, y_r(x0), zc)]); slab([(PW + .3, P_R, P_RZ), (P_RX, P_R, P_RZ), (x0 + .4, y_r(x0 + .4), zc + .3), (PW + .3, y_f(zc), zc)])      # west slope and its valley
    slab([(P_RX, P_R, P_RZ), (flat_x, flat_y, zb), (flat_x, flat_y, z0), (P_RX, P_R, z0)]); slab([(P_RX, P_R, P_RZ), (PE - .3, P_R, P_RZ), (PE - .3, flat_y, zb), (flat_x, flat_y, zb)]); slab([(flat_x, flat_y, zb), (PE - .25, flat_y, zb), (PE - .25, flat_y, PN + .28), (flat_x, flat_y, PN + .28)], "MEMBRANE")
    eave((x0, y_r(x0), z0), (x0, y_r(x0), zc), (-1, 0, 0), PW - x0, y_r(PW) - .1); rake(W_N, PE - P_RX, P_R, PE - x0, y_r(x0), .33, purlins=3)
    box("BRICK", (1159.8, 94.9, -693.6), (.8, 2.4, .8), DKBRICK, skip="tb"); box("LIME", (1159.8, 96.15, -693.6), (.94, .1, .94), CREAM, skip="")
    for x, z in ((1162.9, -683.0), (1162.9, -685.2), (1166.1, -686.4)): box("METAL", (x, flat_y + .14, z), (.5, .28, .5), GALV, skip="b"); tube("METAL", (x, flat_y + .28, z), (x, flat_y + .55, z), .26, .10, 7, GALV, True)
    box("METAL", (1164.8, flat_y + .22, -685.9), (1.5, .44, 1.5), GALV, skip="bt"); T("PAINT", [(1164.1, flat_y + .44, -685.2), (1165.5, flat_y + .44, -685.2), (1165.5, flat_y + .44, -686.6), (1164.1, flat_y + .44, -686.6)], srgb(206, 220, 226), UP)


def build_russell():
    """Education wing of 1965: brick piers, ribbon windows, flat roof with a raised spine. Elevations are interpretation."""
    global OBJ
    OBJ = "TaborSpace_Building"
    x0, x1, z0, z1 = PLAN["russell"]; zi = -696.3; yr, yu = 88.70, 89.70; C = BUFFB
    sides = [(Wall((x0, z0), (x0, -706.13)), 6, True), (Wall((x1, z0), (x0, z0)), 3, True), (Wall((x1, zi), (x1, PLAN["vestibule"][3])), 4, False), (Wall((x1, PLAN["vestibule"][2]), (x1, z0)), 4, False)]
    for w, n, _ in sides:
        st = w.L / n; H = [(i * st + .32, (i + 1) * st - .32, a, b) for i in range(n) for a, b in ((84.05, 85.35), (86.55, 87.95))]; w.skin("BRICK", 0, w.L, Y_SKIRT, yr - .35, H, col=C)
        for i, h in enumerate(H): u0, u1, a, b = h; aperture(w, h, 0, .16, "BRICK", C); S("CLASS", w.r(u0 - .3, u1 + .3, a - .3, b + .3, -.6), sub=(0, 0, 1, 1) if i % 3 else (.15, .05, .9, .95)); glass(w.r(u0, u1, a, b, -.12), w.n); w.b("METAL", (u0 + u1) / 2 - .025, (u0 + u1) / 2 + .025, a, b, -.15, -.08, GALV, top=False); [w.q("METAL", p, p + .05, a, b, -.085, GALV) for p in (u0, u1 - .05)]; w.q("METAL", u0, u1, a + .38, a + .43, -.085, GALV)
        for i in range(n): w.q("STUCCO", i * st + .32, (i + 1) * st - .32, 85.55, 86.35, .012, srgb(150, 168, 164))
        w.b("PAINT", 0, w.L, yr - .35, yr, 0, .10, TRIMW, bottom=True)
    w = Wall((x0, -706.13), (x0, zi + .8)); w.q("BRICK", 0, w.L, 86.5, yr - .35, 0, C); w.b("PAINT", 0, w.L, yr - .35, yr, 0, .10, TRIMW, bottom=True)        # clear of the annexe roof
    OBJ = "TaborSpace_Roof"; slab([(x0 - .1, yr, zi + .9), (x1 + .1, yr, zi + .9), (x1 + .1, yr, z0 - .1), (x0 - .1, yr, z0 - .1)], "MEMBRANE"); box("PAINT", ((x0 + x1) / 2 + .1, (yr + yu) / 2, -710.85), (8.4, yu - yr, 24.3), SOFF, skip="tb"); c = (x0 + x1) / 2 + .1
    for s in (-1, 1): slab([(c, yu + .24, -698.6), (c, yu + .24, -723.1), (c + s * 4.3, yu, -723.1), (c + s * 4.3, yu, -698.6)], "MEMBRANE"); T("PAINT", [(c, yu - .12, -698.6 if s > 0 else -723.1), (c + 4.3, yu - .12, -698.6 if s > 0 else -723.1), (c + 4.3, yu, -698.6 if s > 0 else -723.1), (c, yu + .24, -698.6 if s > 0 else -723.1), (c - 4.3, yu, -698.6 if s > 0 else -723.1), (c - 4.3, yu - .12, -698.6 if s > 0 else -723.1)], TRIMW, (0, 0, s)); T("PAINT", [(c + s * 4.3, yu - .12, -698.6), (c + s * 4.3, yu - .12, -723.1), (c + s * 4.3, yu, -723.1), (c + s * 4.3, yu, -698.6)], TRIMW, (s, 0, 0))
    chim = V(1178.6, 0, -724.1); box("BRICK", chim + UP * 89.3, (.9, 1.4, .6), DKBRICK, skip="tb"); box("LIME", chim + UP * 90.05, (1.0, .1, .7), CREAM, skip="")
    for z in (-697.6, -699.3, -701.2, -702.6): box("METAL", (1170.9, 87.05, z), (1.1, .5, .7), GALV, skip="b"); S("GBLOCK", [(1170.34, 86.86, z - .3), (1170.34, 86.86, z + .3), (1170.34, 87.24, z + .3), (1170.34, 87.24, z - .3)], mul(WHITE, .5))
    OBJ = "TaborSpace_Building"; ya = 86.80             # stepped service annexe on the labyrinth side, and the glazed 55th Avenue vestibule
    a0, a1, b0, b1 = PLAN["annex"]; c0, c1, d0, d1 = PLAN["annex2"]
    for p, q, hs in (((a0, b0), (a0, d0), [(1.2, 2.3, 83.55, 85.75)]), ((a1, b0), (a0, b0), []), ((c0, d0), (c0, d1), [(1.4, 3.4, 84.3, 85.6)]), ((c1, d0), (c0, d0), [])):
        w = Wall(p, q); w.skin("BRICK", 0, w.L, Y_SKIRT, ya - .2, hs, col=C); w.b("PAINT", 0, w.L, ya - .2, ya, 0, .08, TRIMW, bottom=True)
        for h in hs: aperture(w, h, 0, .12, "BRICK", C, sill="LIME" if h[2] > 84 else None); (sash(w, h, "CLASS", wall="BRICK", col=C) if h[2] > 84 else (w.q("PAINT", *h, -.10, srgb(70, 96, 92)), w.b("METAL", h[1] - .14, h[1] - .09, 84.5, 84.7, -.1, -.04, CHROME)))
    OBJ = "TaborSpace_Roof"; slab([(a0 - .05, ya, b0 - .05), (a1, ya, b0 - .05), (a1, ya, zi + .6), (a0 - .05, ya, zi + .6)], "MEMBRANE"); slab([(c0 - .05, ya, d0 - .05), (c1, ya, d0 - .05), (c1, ya, d1), (c0 - .05, ya, d1)], "MEMBRANE"); OBJ = "TaborSpace_Building"
    v0, v1, e0, e1 = PLAN["vestibule"]; yv = 87.10; w = Wall((v0, e1), (v0, e0)); w.q("BRICK", 0, w.L, yv - .1, yr - .35, 0, C); w.b("PAINT", 0, w.L, yr - .35, yr, 0, .10, TRIMW, ends=False, bottom=True); fl = dem(v1, (e0 + e1) / 2) + .12
    for w, hs in ((Wall((v0, e1), (v1, e1)), []), (Wall((v1, e1), (v1, e0)), [(1.05, 4.38, fl, 86.45)]), (Wall((v1, e0), (v0, e0)), [])):
        w.skin("BRICK", 0, w.L, Y_SKIRT, yv - .30, hs, col=C); w.b("PAINT", -.15, w.L + .15, yv - .30, yv, -.02, .18, TRIMW, bottom=True)
        for h in hs: T("TREAD", [(v0 - .2, fl, e1), (v1, fl, e1), (v1, fl, e0), (v0 - .2, fl, e0)], CREAM, UP); aperture(w, h, 0, .14, "BRICK", C, sill=None); S("FOYER", w.r(h[0] - .5, h[1] + .5, fl - .05, 86.9, -1.5)); glass(w.r(*h, -.10), w.n); [w.b("METAL", u - .035, u + .035, fl, 86.45, -.13, -.06, GALV, top=False) for u in np.linspace(h[0] + .035, h[1] - .035, 5)]; w.b("METAL", h[0], h[1], 86.0, 86.08, -.13, -.06, GALV, ends=False, bottom=True)
    OBJ = "TaborSpace_Roof"; slab([(v0, yv, e1 + .15), (v1 + .15, yv, e1 + .15), (v1 + .15, yv, e0 - .15), (v0, yv, e0 - .15)], "MEMBRANE")


# ------------------------------------------------------------------------------------------------ Copeland Commons and the bell-tower coffee bar
XI0, XI1, ZI0, ZI1 = 1183.30, 1195.06, -669.20, -680.95 # inside faces of the commons
BX0, BX1, BZ0, BZ1 = 1195.50, 1199.66, -671.54, -675.86 # inside faces of the tower room
Y_BAR = 88.72                                           # coffee bar ceiling, below the first leaded light
PASS = (-672.35, -675.35, 88.28)                        # wide opening between the tower and the commons: z south, z north, head


def chair(x, z, yaw, col=CHAIR, seat=.45, back=.90, y=F):
    """Mission-style slat-back chair from the commons photographs."""
    R = rot_y(yaw); q = lambda a, b, c: V(x, y, z) + R @ V(a, b, c); box("OAK", q(0, seat, 0), (.42, .05, .42), col, R=R)
    for a, c in ((-.18, -.18), (.18, -.18)): tube("OAK", q(a, 0, c), q(a * .95, seat, c * .95), .018, .022, 3, col)
    for a in (-.18, .18): tube("OAK", q(a, 0, .20), q(a, back, .25), .020, .020, 3, col)
    for g in (1, -1): T("OAK", [q(-.20, back - .10, .235), q(.20, back - .10, .235), q(.20, back + .02, .255), q(-.20, back + .02, .255)], col, R @ V(0, 0, g))
    for i in range(3): a = -.11 + i * .11; T("OAK", [q(a - .022, seat, .205), q(a + .022, seat, .205), q(a + .022, back - .09, .235), q(a - .022, back - .09, .235)], mul(col, .85), R @ V(0, 0, -1))


def round_table(x, z, r=.50, y=F, lamp=True):
    c = V(x, y, z); tube("OAK", c + UP * .71, c + UP * .745, r, r, 12, TABLE, True); tube("DARK", c + UP * .03, c + UP * .71, .045, .045, 6, IRON); [box("DARK", c + UP * .03, (.62, .05, .07), IRON, yaw=a) for a in (.4, .4 + math.pi / 2)]
    if lamp: tube("OAK", c + V(.1, .745, .1), c + V(.1, .93, .1), .03, .015, 5, IRON); tube("", c + V(.1, .92, .1), c + V(.1, 1.08, .1), .085, .055, 7, sw="warm", cap=True)


def pendant(x, z, y, drop):
    """Green-black glass shade on a chain, as over the commons tables."""
    c = V(x, y, z); tube("DARK", c, c - UP * drop, .008, .008, 3, IRON); tube("DARK", c - UP * (drop + .26), c - UP * drop, .24, .05, 6, IRON); E("warm", [c + V(.21 * math.cos(t), -drop - .245, .21 * math.sin(t)) for t in np.arange(6) * math.pi / 3], -UP)


def build_interior():
    global OBJ
    OBJ = "TaborSpace_Interior"
    d = -.35; yw = ch_y(XI0) - .36; W = lambda x: ch_y(x) - .36; T("CARPET", [(XI0, F, ZI0), (XI1, F, ZI0), (XI1, F, ZI1), (XI0, F, ZI1)], WHITE, UP)
    w = W_CS; gskin(w, "IBRICK", .35, w.L - .35, F, [(.35, 88.55), (CX - CW, 88.551), (w.L - .35, 88.55)], PAIRS, d, back=True); gskin(w, "TIMBER", .35, w.L - .35, 88.55, [(.35, yw), (CX - CW, CH_R - .36), (w.L - .35, yw)], [TRIO], d, back=True, axis=UP)
    w = W_CW; L = w.L; w.skin("IBRICK", -2.80, L - .35, F, yw, WEST_PAIRS, -.35, back=True)
    for w, hs in ((W_CS, PAIRS + [TRIO]), (W_CW, WEST_PAIRS), (W_TE, [TOWER_W["trio"]])):
        for h in hs:                                    # splayed inner reveals and brick sills
            for u, o in ((h[0], w.u), (h[1], -w.u)): T("IBRICK", [w.p(u, h[2], -.20), w.p(u, h[2], -.35), w.p(u, h[3], -.35), w.p(u, h[3], -.20)], mul(WHITE, .7), o)
            w.b("OAK", h[0] - .08, h[1] + .08, h[2] - .07, h[2], -.42, -.20, TIMB, ends=False, bottom=True); T("IBRICK", [w.p(h[0], h[3], -.20), w.p(h[1], h[3], -.20), w.p(h[1], h[3], -.35), w.p(h[0], h[3], -.35)], mul(WHITE, .6), -UP)
    e = Wall((XI1, ZI1), (XI1, ZI0)); hole = (PASS[1] - ZI1, PASS[0] - ZI1, F, PASS[2]); e.skin("IBRICK", 0, e.L, F, W(XI1) + .03, [hole])
    for z, o in ((PASS[0], (0, 0, -1)), (PASS[1], (0, 0, 1))): T("OAK", [(XI1, F, z), (BX0, F, z), (BX0, PASS[2], z), (XI1, PASS[2], z)], TIMB, o)
    T("OAK", [(XI1, PASS[2], PASS[0]), (BX0, PASS[2], PASS[0]), (BX0, PASS[2], PASS[1]), (XI1, PASS[2], PASS[1])], TIMB, -UP); T("CARPET", [(XI1, F, PASS[0]), (BX0, F, PASS[0]), (BX0, F, PASS[1]), (XI1, F, PASS[1])], WHITE, UP)
    n = Wall((XI0, ZI1), (XI1, ZI1)); gskin(n, "IBRICK", 0, n.L, F, [(0, 88.55), (n.L / 2, 88.551), (n.L, 88.55)], [(4.9, 7.1, F, 88.1)]); gskin(n, "TIMBER", 0, n.L, 88.55, [(0, yw), (CX - XI0, CH_R - .36), (n.L, W(XI1))], axis=UP); S("FOYER", n.r(4.9, 7.1, F, 88.1, -.9)); [T(b, [n.p(u, v, 0), n.p(s, t, 0), n.p(s, t, -.9), n.p(u, v, -.9)], c, o) for b, u, v, s, t, c, o in (("IBRICK", 4.9, F, 4.9, 88.1, WHITE, n.u), ("IBRICK", 7.1, F, 7.1, 88.1, WHITE, -n.u), ("TIMBER", 4.9, 88.1, 7.1, 88.1, WHITE, -UP), ("CARPET", 4.9, F, 7.1, F, WHITE, UP))]; S("CREMA", n.r(8.6, 10.4, 87.2, 87.8, .01))
    for s in (-1, 1): x = XI0 if s < 0 else XI1; T("TIMBER", [(CX, CH_R - .36, ZI0), (CX, CH_R - .36, ZI1), (x, W(x), ZI1), (x, W(x), ZI0)], mul(WHITE, .8), (-s, -1, 0), (0, 0, 1))
    for z in (-671.9, -675.0, -678.1):                  # scissor trusses on brick piers
        for s in (-1, 1):
            x = XI0 + .05 if s < 0 else XI1 - .05; A, B, M = V(x, W(x) - .14, z), V(CX, CH_R - .52, z), V(CX - s * 2.1, W(CX - s * 2.1) - .2, z)
            for p, q in ((A, B), (A + UP * .05, M)):
                k = unit(q - p); up = np.cross(V(0, 0, 1), k); up = up if up[1] > 0 else -up; box("OAK", (p + q) / 2, (float(np.linalg.norm(q - p)), .22, .16), TIMB, R=np.c_[k, up, np.cross(k, up)], skip="tew")
            box("IBRICK", (x - s * .10, (F + 88.9) / 2, z), (.30, 88.9 - F, .50), skip="tb")
    for u in (4.35, 8.05): W_CS.b("OAK", u - .11, u + .11, F, W(W_CS.xz(u)[0]) - .05, -.60, d, TIMB, top=False); W_CS.q("OAK", u - .11, u + .11, F, W(W_CS.xz(u)[0]) - .05, -.60, TIMB, True)        # posts carrying the gable boarding
    spots = [(1184.75, -670.8), (1187.35, -670.9), (1190.3, -670.8), (1193.1, -671.0), (1185.3, -674.3), (1188.7, -673.9), (1192.0, -674.4), (1186.9, -677.3), (1190.6, -677.6)]
    for i, (x, z) in enumerate(spots):
        round_table(x, z, .46 if i < 4 else .55, lamp=i != 5); k = 2 if i < 4 else (3 if i % 2 else 2)
        for j in range(k): a = (RNG.uniform(-.25, .25) + (math.pi / 2 if i < 4 else .6)) + j * 2 * math.pi / k; chair(x + .74 * math.sin(a), z + .74 * math.cos(a), a)
        mark("PROP", (x, F + .38, z), None, (.95, .76, .95))
    for x in (1186.6, 1192.0):
        for z in (-672.9, -677.0): pendant(x, z, W(x) - .05, 2.6)
    x, z = 1184.35, -679.7; box("DARK", (x + .35, F + .55, z), (1.55, 1.05, .62), IRON); box("OAK", (x + .35, F + .74, z + .42), (1.45, .06, .26), srgb(230, 226, 214)); box("DARK", (x + .35, F + .25, z + .95), (.8, .48, .34), IRON); mark("PROP", (x + .35, F + .55, z + .1), None, (1.55, 1.1, .9))      # the commons piano
    # --- bell tower: counter, pastry case, machine, back bar, chalk menu
    T("CARPET", [(BX0, F, BZ0), (BX1, F, BZ0), (BX1, F, BZ1), (BX0, F, BZ1)], srgb(200, 176, 150), UP); T("TIMBER", [(BX0, Y_BAR, BZ0), (BX1, Y_BAR, BZ0), (BX1, Y_BAR, BZ1), (BX0, Y_BAR, BZ1)], WHITE, -UP)
    W_TS.skin("IBRICK", BX0 - TW, W_TS.L - .34, F, Y_BAR, [DOOR], -.34, back=True); W_TE.skin("IBRICK", .34, W_TE.L - .34, F, Y_BAR, [TOWER_W["trio"]], -.34, back=True); b = Wall((BX0, BZ1), (BX1, BZ1)); b.q("IBRICK", 0, b.L, F, Y_BAR, 0)
    p = Wall((BX0, BZ0), (BX0, BZ1)); p.skin("IBRICK", 0, p.L, F, Y_BAR, [(BZ0 - PASS[0], BZ0 - PASS[1], F, PASS[2])])
    S("BARBACK", b.r(1.55, 4.05, F + .95, F + 2.20, .03)); S("MENU", b.r(.10, 1.45, F + 1.45, F + 2.26, .03)); b.b("OAK", 1.5, b.L, F, F + .92, 0, .50, TIMB); b.b("DARK", 1.45, b.L, F + .92, F + .96, 0, .54, srgb(60, 58, 60), bottom=True)
    z0 = BZ1 + 1.55; box("OAK", (1198.42, F + .50, z0), (2.45, 1.0, .58), srgb(150, 96, 56)); box("DARK", (1198.42, F + 1.02, z0), (2.55, .05, .70), srgb(66, 62, 62), skip=""); c = Wall((1197.2, z0 + .30), (1198.35, z0 + .30)); S("PASTRY", c.r(.05, 1.10, F + .28, F + .92, .015))
    glass(c.r(0, 1.15, F + 1.05, F + 1.42, .0), c.n); box("OAK", (1197.77, F + 1.435, z0 + .12), (1.2, .03, .40), srgb(150, 96, 56), skip=""); [tube("", (1197.35 + .2 * i, F + 1.05, z0 + .1), (1197.35 + .2 * i, F + 1.13, z0 + .1), .07, .055, 5, sw="amber", cap=True) for i in range(5)]
    box("METAL", (1198.95, F + 1.27, z0 - .02), (.78, .44, .48), CHROME); S("GBLOCK", [(1198.62, F + 1.1, z0 + .225), (1199.28, F + 1.1, z0 + .225), (1199.28, F + 1.2, z0 + .225), (1198.62, F + 1.2, z0 + .225)], mul(WHITE, .5)); [tube("METAL", (1198.75 + .2 * i, F + 1.49, z0), (1198.75 + .2 * i, F + 1.58, z0), .045, .04, 6, TRIMW, True) for i in range(3)]; tube("METAL", (1199.44, F + 1.05, z0), (1199.44, F + 1.52, z0), .09, .07, 6, IRON, True)
    for x in (1196.9, 1197.9, 1198.9): pendant(x, z0 + .2, Y_BAR, .45)
    mark("PROP", (1198.42, F + .55, z0), None, (2.5, 1.1, .66)); mark("PROP", (1198.35, F + .48, BZ1 + .25), None, (2.6, .96, .5))


# ------------------------------------------------------------------------------------------------ site: terrace, planting, signs, labyrinth
LAB_S, LAB_X, LAB_Z = 10.06 / 30, 1156.60 + 14 * 10.06 / 30, -707.40 + 19 * 10.06 / 30      # 33 ft across; placed by the ring seen in both orthos


def labyrinth_walls():
    """The eight paver lines of a classical seven-circuit labyrinth, from its seed: a cross, four angles, four dots. Units are half a path."""
    def arc(cx, cy, r, a0, a1):
        n = max(3, int(r * abs(a1 - a0) * LAB_S / .52)); return [(cx + r * math.cos(a0 + (a1 - a0) * i / n), cy + r * math.sin(a0 + (a1 - a0) * i / n)) for i in range(n + 1)]
    H = math.pi / 2; lines = [[(0, -4), (0, 4)], [(-4, 0), (4, 0)]] + [[(sx * 2, sy * 4), (sx * 2, sy * 2), (sx * 4, sy * 2)] for sx in (-1, 1) for sy in (-1, 1)]
    for i in range(8):                                  # arcs over the top, all centred between the cross and the first angle
        r = 1 + 2 * i; L, R = [], []
        if i >= 3: L = arc(-4, 4, 2 * (i - 2), math.pi, 3 * H)
        if i == 7: L = L + arc(-4, -4, 2, -H, 0)
        if i >= 2: R = arc(4, 4, 2 * (i - 1), 0, -H)
        if i == 6: R = R + arc(4, -4, 2, -H, -2 * H)
        if i == 7: R = R + arc(4, -4, 4, -H, -2 * H)
        lines.append(L[::-1] + arc(1, 4, r, math.pi, 0) + R)
    return lines


def build_labyrinth():
    w, y0, y1, run = .075, *SHEETS["TS_RoofGround"][1]["PAVER"], 0.0
    c, k = (LAB_X + LAB_S, LAB_Z - 5.5 * LAB_S), 20; g = lambda r, i: (c[0] + r * math.cos(2 * math.pi * i / k), c[1] + r * math.sin(2 * math.pi * i / k)); y = lambda p, h=.05: (p[0], dem(*p) + h, p[1])      # round mown lawn
    for i in range(k): T("GRASS", [y(g(2.8, i)), y(g(5.55, i)), y(g(5.55, i + 1)), y(g(2.8, i + 1))], LAWN, UP); T("GRASS", [y(g(5.55, i)), y(g(5.55, i + 1)), y(g(5.9, i + 1), -.08), y(g(5.9, i), -.08)], LAWN, UP)
    T("GRASS", [y(g(2.8, i)) for i in range(k)], LAWN, UP)
    for line in labyrinth_walls():
        P = [np.array([LAB_X + x * LAB_S, LAB_Z - y * LAB_S]) for x, y in line]; P = [p for i, p in enumerate(P) if i == 0 or np.linalg.norm(p - P[i - 1]) > 1e-4]; d = [q - p for p, q in zip(P, P[1:])]; d = [v / np.linalg.norm(v) for v in d]; n = []
        for i in range(len(P)):
            t = d[max(i - 1, 0)] + d[min(i, len(d) - 1)]; t = t / np.linalg.norm(t); k = np.array([-t[1], t[0]]); n.append(k * w / max(.6, float(k @ np.array([-d[min(i, len(d) - 1)][1], d[min(i, len(d) - 1)][0]]))))
        for i in range(len(P) - 1):
            L = float(np.linalg.norm(P[i + 1] - P[i])); Q = [P[i] - n[i], P[i + 1] - n[i + 1], P[i + 1] + n[i + 1], P[i] + n[i]]; pts = [V(q[0], dem(*q) + .075, q[1]) for q in Q]; uv = [(run / 3.84, 1 - (y1 - 2) / N), ((run + L) / 3.84, 1 - (y1 - 2) / N), ((run + L) / 3.84, 1 - (y0 + 2) / N), (run / 3.84, 1 - (y0 + 2) / N)]; run += L
            if normal(pts)[1] < 0: pts.reverse(); uv.reverse()
            emit("TS_RoofGround", pts, uv, WHITE)


def steel_chair(x, y, z, yaw):
    R = rot_y(yaw); q = lambda a, b, c: V(x, y, z) + R @ V(a, b, c); box("METAL", q(0, .44, 0), (.44, .03, .42), CHROME, R=R, skip=""); [tube("METAL", q(a, 0, c), q(a, .44 if c < 0 else .84, c), .013, .013, 3, CHROME) for a in (-.20, .20) for c in (-.19, .20)]
    for g in (1, -1): T("METAL", [q(-.20, .60, .205), q(.20, .60, .205), q(.20, .84, .205), q(-.20, .84, .205)], CHROME, R @ V(0, 0, g))


def umbrella(x, y, z, col, spread):
    c = V(x, y, z); tube("METAL", c, c + UP * 2.45, .022, .022, 5, GALV); n, r, h0, h1 = 8, 1.25 if spread else .17, 1.98 if spread else 1.15, 2.48; A = [c + V(r * math.cos(t), h0, r * math.sin(t)) for t in np.arange(n) * 2 * math.pi / n]
    for i in range(n):
        a, b = A[i], A[(i + 1) % n]; out = a + b - 2 * c; out[1] = 0; T("PAINT", [a, b, c + UP * h1], mul(col, 1 if i % 2 else .9), out * .1 + UP); T("PAINT", [a, b, c + UP * (h1 - .02)], mul(col, .6), -out * .1 - UP)
        if spread: T("PAINT", [a - UP * .16, b - UP * .16, b, a], col, out)
    mark("POLE", (x, y, z), None, (.20, 2.4, .20))


def monument():
    """Two-sided signboard under a little shingled roof. Not in the photographs: the brief asks for it."""
    x, z = 1180.55, -667.15; y = walk(x, z) - .02; L = 2.5; f, b = Wall((x - L / 2, z + .07), (x + L / 2, z + .07)), Wall((x + L / 2, z - .07), (x - L / 2, z - .07))
    for s in (-1, 1): box("WOOD", (x + s * (L / 2 + .09), y + 1.15, z), (.17, 2.6, .17), TIMB); box("STONE", (x + s * (L / 2 + .09), y + .10, z), (.42, .62, .42)); box("LIME", (x + s * (L / 2 + .09), y + .44, z), (.50, .07, .50), CREAM); mark("POLE", (x + s * (L / 2 + .09), y - .05, z), None, (.34, 2.4, .34))
    for w in (f, b):
        for r, v in (("CHURCH", 1.38), ("SPACE", .50)): w.b("WOOD", 0, L, y + v - .05, y + v + .87, -.07, -.005, TIMB, bottom=True); S(r, w.r(.06, L - .06, y + v, y + v + .82, .0))
    for v in (1.35, .45, 2.25): box("WOOD", (x, y + v, z), (L + .1, .06, .20), TIMB, skip="")
    ry, ey, hw = y + 2.84, y + 2.44, .52; X0, X1 = x - L / 2 - .42, x + L / 2 + .42
    for s in (-1, 1): slab([(X0, ry, z), (X1, ry, z), (X1, ey, z + s * hw), (X0, ey, z + s * hw)]); T("BOARD", [(X0, ry - .06, z), (X1, ry - .06, z), (X1, ey - .06, z + s * hw), (X0, ey - .06, z + s * hw)], SOFF, (0, -1, 0)); T("PAINT", [(X0, ey - .07, z + s * hw), (X1, ey - .07, z + s * hw), (X1, ey, z + s * hw), (X0, ey, z + s * hw)], TRIMW, (0, 0, s))
    for X, s in ((X0, -1), (X1, 1)):
        T("WOOD", [(X - s * .35, ey - .02, z - hw * .72), (X - s * .35, ey - .02, z + hw * .72), (X - s * .35, ry - .05, z)], TIMB, (s, 0, 0))
        for k in (-1, 1): T("PAINT", [(X, ry - .10, z), (X, ey - .10, z + k * hw), (X, ey, z + k * hw), (X, ry, z)], TRIMW, (s, 0, 0), (0, 0, 1))
    for w in (f, b): w.b("METAL", .5, L - .5, y + 2.30, y + 2.35, .10, .18, IRON, bottom=True); E("warm", [w.p(.52, y + 2.298, .11), w.p(L - .52, y + 2.298, .11), w.p(L - .52, y + 2.298, .17), w.p(.52, y + 2.298, .17)], -UP)
    mark("PROP", (x, y + 1.2, z), None, (L, 2.3, .22))


def build_site():
    global OBJ
    OBJ = "TaborSpace_Site"
    drape("CONC", 1183.0, 1196.3, -668.1, -665.9, WALK + .012, 3.4); drape("GRASS", 1182.6, 1196.2, CS, -668.1, WALK + .05, 3.5, MULCH)                     # cafe terrace and the bed under the gable
    drape("CONC", 1196.3, 1200.3, -668.9, -665.9, WALK + .012, 2.2); drape("GRASS", 1199.05, 1203.55, TS_ - .3, -668.9, WALK + .035, 2.4, LAWN); drape("GRASS", 1200.0, 1203.55, -688.3, TS_ - .3, WALK + .035, 4.2, mul(MULCH, 1.1)); drape("CONC", 1200.0, 1203.7, -690.95, -688.3, WALK + .012, 2)
    drape("GRASS", 1201.95, 1203.55, -698.2, -690.95, WALK + .035, 4, LAWN); drape("TREAD", 1172.9, 1178.5, -671.2, -665.9, WALK + .012, 2.7, CREAM); drape("GRASS", 1168.0, 1172.75, -678.1, -665.9, WALK + .035, 4.2, mul(MULCH, 1.2)); drape("GRASS", 1178.65, 1182.95, -678.1, -665.9, WALK + .035, 4.2, mul(MULCH, 1.2))
    drape("GRASS", 1153.3, 1158.5, PS, -666.2, WALK + .035, 3, mul(MULCH, 1.2)); drape("GRASS", 1163.5, 1168.0, PS, -666.2, WALK + .035, 3, mul(MULCH, 1.2)); drape("CONC", 1186.55, 1203.6, -712.5, -710.2, .12, 5.8)
    # tower stair: seven steps south from the open doors, iron rails
    w = W_TS; u0, u1, land = 1.32, 3.48, 1.05; g = walk(1197.5, -668.3) + .012; n = 7; T("CONC", [w.p(u0 - .28, F - .01, 0), w.p(u1 + .28, F - .01, 0), w.p(u1 + .28, F - .01, land), w.p(u0 - .28, F - .01, land)], CREAM, UP)
    D, Y = stair(w, u0, u1, land, F - .01, n, .29, (F - .01 - g) / n, "CONC", cheek_h=.05); mark("FLOOR", w.p((u0 + u1) / 2, F - .16, (land - .36) / 2), np.c_[w.u, UP, w.n], (u1 - u0 + .56, .30, land + .36)); [T("CONC", [w.p(u, Y_SKIRT, 0), w.p(u, Y_SKIRT, land), w.p(u, F - .01, land), w.p(u, F - .01, 0)], WHITE, o) for u, o in ((u0 - .28, -w.u), (u1 + .28, w.u))]
    for u in (u0 - .14, u1 + .14): rail([w.p(u, F, .12), w.p(u, F, land), w.p(u, Y + .05, D + .18)], .92)
    # cafe tables on the terrace; one yellow umbrella open (2015), two green ones (2011), one of them furled
    for x, z, c, o in ((1184.9, -667.25, UMB_G, True), (1188.05, -667.2, UMB_Y, True), (1191.15, -667.2, UMB_G, False)):
        y = walk(x, z) + .012; t = V(x, y, z); tube("METAL", t + UP * .70, t + UP * .73, .38, .38, 10, CHROME, True); umbrella(x, y, z, c, o); mark("PROP", (x, y + .37, z), None, (.76, .74, .76)); [steel_chair(x + s * .66, y, z + .05, s * math.pi / 2) for s in (-1, 1)]
    for u in (2.72, 6.37, 10.0): x, z = W_CS.xz(u, .42); bush(x, walk(x, z), z, .42, 2.35, JUNIPER, 7, True)                            # columnar junipers between the glass-block lights
    for x, z in ((1199.30, -670.55), (1200.9, -672.6), (1200.85, -677.6)): bush(x, walk(x, z), z, .46, 2.2, JUNIPER, 7, True)
    for x, z, r, h, c in ((1183.5, -668.45, .40, .5, GOLDEN), (1187.5, -668.3, .36, .45, GOLDEN), (1190.9, -668.3, .36, .45, GOLDEN), (1194.1, -668.3, .42, .5, GOLDEN), (1195.3, -668.35, .62, 1.0, SHRUB), (1201.0, -679.2, .8, 1.3, SHRUB), (1201.3, -681.6, .9, 1.1, SHRUB), (1201.2, -684.0, .75, .9, GOLDEN), (1201.4, -686.3, .7, .8, SHRUB),
                          (1202.8, -694.3, .55, 1.5, JUNIPER), (1169.4, -670.4, .9, 1.2, SHRUB), (1170.6, -674.2, .85, 1.5, SHRUB), (1169.3, -676.6, .8, 1.7, JUNIPER), (1180.4, -671.3, .9, 1.3, SHRUB), (1181.6, -674.6, .85, 1.6, SHRUB), (1180.0, -676.6, .8, 1.2, GOLDEN), (1155.0, -667.7, .8, 1.0, SHRUB), (1157.0, -667.6, .75, .9, GOLDEN), (1165.3, -667.7, .8, 1.1, SHRUB), (1166.9, -667.7, .6, .8, GOLDEN)):
        bush(x, walk(x, z) - .03, z, r, h, c)
    for z in (-672.0, -674.9, -677.7, -680.9, -683.2): r = RNG.uniform(.22, .34); bush(1203.1, walk(1203.1, z) - .1, z, r, r * 1.1, srgb(190, 176, 158), 6)        # edging boulders by the 55th Avenue walk
    # the sandwich board at the foot of the steps
    x, z = 1199.55, -667.55; y = walk(x, z) + .012; R = rot_y(.25); hh, sp, q = 1.02, .30, lambda a, v, c: V(x, y, z) + R @ V(a, v, c)
    for s in (1, -1): P = [q(-s * .31, .10, s * sp), q(s * .31, .10, s * sp), q(s * .31, hh, s * .03), q(-s * .31, hh, s * .03)]; S("AFRAME", P); T("WOOD", [p - R @ V(0, .012, s * .03) for p in P], TRIMW, R @ V(0, 0, -s)); [tube("WOOD", q(a, 0, s * (sp + .03)), q(a, .14, s * (sp - .01)), .025, .025, 4, IRON) for a in (-.26, .26)]
    mark("PROP", (x, y + .5, z), R, (.64, 1.0, .6))
    S("POSTER", W_TS.r(3.62, 3.94, 86.75, 87.20, .012)); S("HOURS", W_TS.r(.72, .98, 86.95, 87.30, .012))
    if BRIEF_ADDITIONS: monument()
    build_labyrinth(); x, z = 1167.2, -697.55; y = dem(x, z); [tube("WOOD", (x + a, y - .1, z), (x + a, y + .82, z), .035, .035, 4, TIMB) for a in (-.26, .26)]; S("LABYRINTH", [(x + .32, y + .62, z - .18), (x - .32, y + .62, z - .18), (x - .32, y + .92, z + .14), (x + .32, y + .92, z + .14)]); T("WOOD", [(x + .32, y + .60, z - .18), (x - .32, y + .60, z - .18), (x - .32, y + .90, z + .14), (x + .32, y + .90, z + .14)], TIMB, -UP); mark("PROP", (x, y + .45, z), None, (.64, .9, .34))


def colliders():
    lo = Y_SKIRT; B = lambda x0, x1, y0, y1, z0, z1, kind="BOX": mark(kind, ((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2), None, (x1 - x0, y1 - y0, z1 - z0))
    # commons and tower are hollow: you can walk in through the open bell-tower doors
    solid(W_CS, 0, W_CS.L, lo, 88.9, -.35, .03); solid(W_CS, 3.0, W_CS.L - 3.0, 88.9, 92.2, -.35, 0); solid(W_CW, 0, W_CW.L, lo, 88.9, -.35, 0); B(XI1, CE, lo, 88.5, TS_ - .02, CS); B(XI1, BX0, lo, 88.5, PASS[0], TS_); B(XI1, BX0, lo, 88.5, TN, PASS[1]); B(CW, TW + .4, lo, 94.0, ZI1 - .35, ZI1)
    L = W_TS.L; solid(W_TS, .25, DOOR[0], lo, 88.9, -.34, 0); solid(W_TS, DOOR[1], L, lo, 88.9, -.34, 0); solid(W_TS, DOOR[0], DOOR[1], DOOR[3] - .1, 88.9, -.34, 0); solid(W_TE, 0, W_TE.L, lo, 88.9, -.34, .15); B(BX0, TE, lo, 88.9, TN, BZ1); B(TW, TE, 88.9, 96.5, TN, TS_)
    for u, s in ((DOOR[0] + .05, 1), (DOOR[1] - .05, -1)): yaw = math.radians(-102 if s > 0 else 100); R = rot_y(yaw); c = V(W_TS.xz(u, -.14)[0], F + 1.15, W_TS.xz(u, -.14)[1]) + R @ V(s * .37, 0, 0); mark("BOX", c, R, (.74, 2.25, .07))
    B(1196.0, 1199.0, lo, 89.4, SS, TN); B(1168.2, CW, lo, Y_PARAPET, ZI1 - 1.0, -678.15); B(1168.2, SE_X, lo, 88.3, SN, SS); B(1168.2, SE_X, 88.3, 91.8, -692.2, -684.9); B(SE_X, 1201.95, lo, 88.2, SN, -691.2); B(PW, PE, lo, 93.7, PN, PS)
    x0, x1, z0, z1 = PLAN["russell"]; B(x0, x1, lo, 88.7, z0, -696.0); B(x0 + 1.6, x1 - 1.5, 88.7, 89.8, -723.1, -698.6); a = PLAN["annex"]; B(a[0], a[1], lo, 86.8, a[2], -696.0); v = PLAN["vestibule"]; B(v[0], v[1], lo, 87.1, v[2], v[3]); B(1168.03, 1168.85, lo, 86.8, -701.12, -695.6)
    f = lambda x0, x1, z0, z1, y, t=.30: mark("FLOOR", ((x0 + x1) / 2, y - t / 2, (z0 + z1) / 2), None, (x1 - x0, t, z1 - z0))
    f(CW, XI1 + .2, ZI1, CS, F); f(XI1, TE, TN, TS_ - .2, F); f(TW, TE, TN, TS_, Y_DECK); f(1168.2, TX - TR_H, -682.7, -678.2, Y_AISLE); f(TX + TR_H, 1183.2, -682.7, -678.2, Y_AISLE); f(1196.2, 1199.0, SS, TN, Y_LINK); f(P_RX + 3.3, PE, PN, -675.8, 93.95); f(x0, x1, z0, -696.0, 88.70)
    for s in (-1, 1):                                   # the big roof slopes, walkable for roof operations
        lean((CX, CH_R, -675.0), (CX + s * 6.95, ch_y(CX + 6.95), -675.0), (0, 0, 1), 14.4, .24); z = PLAN["sanctuary"][3] if s > 0 else PLAN["sanctuary"][2]; lean((1184.4, SN_R, SZ), (1184.4, sn_y(z), z), (1, 0, 0), 32.7, .24) if s < 0 else lean((1198.5, SN_R, SZ), (1198.5, sn_y(z), z), (1, 0, 0), 4.5, .24)


def build():
    build_chapel(); build_tower(); build_sanctuary(); build_roofs(); build_parish(); build_russell(); build_interior(); build_site(); colliders(); clean(); return check_geometry()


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


FONTS = {"heavy": ["Arial Black.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "ariblk.ttf"], "sans": ["Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"], "ital": ["Arial Bold Italic.ttf", "DejaVuSans-Bold.ttf", "arialbi.ttf"],
         "narrow": ["Arial Narrow Bold.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"], "script": ["Brush Script.ttf", "Arial Bold Italic.ttf", "DejaVuSerif-Bold.ttf", "arialbi.ttf"], "round": ["Arial Rounded Bold.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"]}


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


def ramp(t, *cols):
    """Blend through sRGB byte colours with t in 0..1."""
    C = np.array(cols, float) / 255; t = np.clip(t, 0, 1) * (len(C) - 1); i = np.minimum(t.astype(int), len(C) - 2); f = (t - i)[..., None]; return C[i] * (1 - f) + C[i + 1] * f


FONTS = {"serif": ["Georgia Bold.ttf", "DejaVuSerif-Bold.ttf", "georgiab.ttf"], "sans": ["Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"], "round": ["Trebuchet MS Bold.ttf", "Arial Rounded Bold.ttf", "DejaVuSans-Bold.ttf", "trebucbd.ttf"],
         "caps": ["Copperplate.ttc", "Georgia Bold.ttf", "DejaVuSerif-Bold.ttf", "georgiab.ttf"], "hand": ["Bradley Hand Bold.ttf", "Arial Bold Italic.ttf", "DejaVuSans-Bold.ttf", "arialbi.ttf"]}


def font(k):
    if isinstance(FONTS[k], list): FONTS[k] = Font(FONTS[k])
    return FONTS[k]


# ------------------------------------------------------------------------------------------------ stone
STONE_TONES = ((140, 124, 100), (164, 146, 116), (184, 165, 132), (200, 183, 150), (178, 167, 146), (154, 142, 122))


def tex_stone():
    """Rock-faced ashlar in broken courses: tan, buff and grey blocks, tooled margins, pale struck joints, weather streaks."""
    g = np.random.default_rng(1910); idx = np.zeros((N, N), int); ex = np.full((N, N), 1e3); ey = np.full((N, N), 1e3); ly = np.zeros((N, N)); lx = np.zeros((N, N)); blocks = []; y = 0
    while y < N:                                        # courses 150 to 380 mm high, about 427 pixels to the metre
        h = int(g.choice([72, 88, 104, 124, 150], p=[.16, .26, .28, .20, .10]))
        if N - y - h < 72: h = N - y
        x, off = 0, int(g.integers(0, N))
        while x < N:
            w = int(h * g.uniform(1.15, 3.1))
            if N - x - w < 90: w = N - x
            blocks += [(x + off, y, w, h)] if h < 120 or g.random() > .42 else [(x + off, y, w, h // 2), (x + off, y + h // 2, w, h - h // 2)]; x += w       # split some tall stones into a pair of thin ones
        y += h
    for i, (x, y, w, h) in enumerate(blocks):
        c = np.arange(x, x + w) % N; r = slice(y, y + h); a, b = np.arange(w) + .5, (np.arange(h) + .5)[:, None]
        idx[r, c] = i; ex[r, c] = np.broadcast_to(np.minimum(a, w - a), (h, w)); ey[r, c] = np.broadcast_to(np.minimum(b, h - b), (h, w)); lx[r, c] = np.broadcast_to(a / w - .5, (h, w)); ly[r, c] = np.broadcast_to(b / h - .5, (h, w))
    M = 4.8; rag = noise(N, N, M, M, .7, 3, 60, seed=5) - .5; e = np.minimum(ex, ey) + rag * 5 - 2.6; j = np.clip(1 - e / 1.6, 0, 1); fine, mid, rock = noise(N, N, M, M, .25, 25, seed=1), noise(N, N, M, M, 1.1, .25, 4, seed=2), noise(N, N, M, M, 1.35, 2.2, seed=3); K = len(blocks)
    r1, r2, r3 = g.random(K)[idx], g.random(K)[idx], g.random(K)[idx]; a = ramp(np.clip(r1 * .92 + .5 * (mid - .5), 0, 1), *STONE_TONES) * (.80 + .34 * rock + .14 * (fine - .5))[..., None]; a[r2 > .93] *= np.array([.74, .72, .72]); a[r2 < .05] *= np.array([1.05, .97, .86])
    a *= (1 - .16 * np.clip((noise(N, N, M * 7, M, 1.1, .6, 9, seed=8) - .56) * 4, 0, 1))[..., None]; mort = np.array([.60, .55, .46]) * (.82 + .3 * fine)[..., None]; a = a * (1 - j[..., None]) + mort * j[..., None]; a *= (1 - .20 * np.clip(1 - np.abs(e - 3.5) / 4, 0, 1))[..., None]
    dome = np.clip(e / 15, 0, 1) ** .6; h = dome * (.46 + .55 * rock + .22 * (r3 - .5) + .20 * ((r2 - .5) * lx + (r1 - .5) * ly)) + .05 * fine; return a, h, np.clip(.90 + .05 * j + .05 * (fine - .5), 0, 1), np.zeros((N, N))


# ------------------------------------------------------------------------------------------------ trim, roof, ground bands
def brickwork(h, rows, cols, tones, mortar, fine, mid, seed, joint=1.7):
    g = np.random.default_rng(seed); y, x = np.mgrid[0:h, 0:N] + .5; r = np.minimum((y / h * rows).astype(int), rows - 1); xs = (x / N * cols + (r % 2) * .5) % cols; c = xs.astype(int); e = np.minimum(np.minimum(xs - c, 1 - xs + c) * N / cols, np.minimum(y / h * rows - r, 1 - y / h * rows + r) * h / rows) - joint
    j = np.clip(1 - e, 0, 1); a = ramp(.08 + .8 * g.random((rows, cols))[r, c] + .4 * (mid - .5), *tones) * (.82 + .32 * fine)[..., None]; return a * (1 - j[..., None]) + np.array(mortar) * (.85 + .3 * fine)[..., None] * j[..., None], np.clip(e / 3, 0, 1) * .8 + .2 * fine, .84 + .1 * j


def planks(h, n, gr, gap=2.2):
    y = (np.arange(h) + .5)[:, None] / h * n; f = y % 1; e = np.minimum(f, 1 - f) * h / n; j = np.broadcast_to(np.clip(gap - e, 0, 1), gr.shape); t = np.random.default_rng(n).uniform(.86, 1.06, n)[np.minimum(y.astype(int), n - 1)]; return (.66 + .46 * gr) * t * (1 - .55 * j), .5 * gr - .7 * j


def trim_band(k, h, hm, wm):
    """albedo, height, roughness, metal for one trim band."""
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 100 + 17 * s + len(k) * 7 + ord(k[0])); fine, mid = n(.3, 20, s=1), n(1.2, .4, s=2); one = np.ones((h, N)); gr = lambda s=6: noise(h, N, hm * 12, wm * .55, 1.0, .5, seed=61 + s); G = lambda a: np.dstack([a] * 3)
    if k == "STUCCO": a = (.90 + .12 * mid + .14 * (fine - .5)) * (1 - .16 * np.clip((noise(h, N, hm * 5, wm, 1.1, .5, 8, 9) - .58) * 4, 0, 1)); return G(a), .7 * fine + .3 * mid, .92 * one, 0      # cast concrete with rain streaks
    if k == "LIME": a = .86 + .14 * mid + .12 * (fine - .5); return np.dstack([a, a * .985, a * .955]), .5 * fine + .3 * mid, .86 * one, 0
    if k == "BOARD": a, z = planks(h, 7, gr(1)); return G(a * 1.05), z, .68 * one, 0
    if k == "PAINT": a = .93 + .06 * mid + .04 * (fine - .5); return G(a), .5 + .08 * fine, .46 + .12 * mid, 0
    if k == "METAL": a = .90 + .12 * mid; return G(a), .5 * one, .32 + .18 * mid, .7
    if k == "WOOD": a = .68 + .5 * gr(2); return np.dstack([a, a * .97, a * .93]), gr(2), .50 + .12 * mid, 0
    if k == "BRICK": a, z, r = brickwork(h, 30, 30, ((206, 196, 180), (232, 222, 204), (246, 238, 222)), (.70, .67, .62), fine, mid, 65); return a, z, r, 0
    raise KeyError(k)


def ground_band(k, h, hm, wm):
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 300 + 13 * s + ord(k[0])); fine, mid = n(.25, 30, s=1), n(1.3, .3, s=2); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N)); g = np.random.default_rng(h)
    if k == "SLATE":                                    # architectural shingles: 20 courses, random tab widths and depths
        R = 20; r = np.minimum((y / h * R).astype(int), R - 1); xs = (x / N * 46 + g.random(R)[r]) % 46; c = xs.astype(int); fx, fy = (xs - c) * N / 46, (y / h * R - r) * h / R; t = g.random((R, 46))[r, c]; low = np.clip(1 - (h / R - fy) / 3.5, 0, 1); cut = np.clip(1 - np.minimum(fx, N / 46 - fx) / 1.4, 0, 1)
        a = (.36 + .15 * t + .10 * (mid - .5) + .16 * (fine - .5)) * (1 - .45 * low) * (1 - .32 * cut); return np.dstack([a * .985, a, a * 1.02]), fy / (h / R) * .8 + .2 * t - .4 * cut + .2 * fine, .93 * one, 0
    if k == "MEMBRANE": d = np.clip((n(1.3, .1, 3, 3) - .55) * 3, 0, 1); lap = np.clip(1 - np.abs(x % 146.3 - 70) / 1.6, 0, 1); a = .66 - .09 * d * (.6 + .6 * fine) - .10 * lap + .05 * (fine - .5); return np.dstack([a * .985, a, a]), .3 * fine + .4 * lap, .66 + .2 * d, 0
    if k == "CONC": e = np.minimum(np.minimum(x % 204.8, 204.8 - x % 204.8), np.minimum(y % (h / 2), h / 2 - y % (h / 2))); j = np.clip(2.2 - e, 0, 1); a = (.60 + .12 * (mid - .5) + .18 * (fine - .5)) * (1 - .42 * j); return np.dstack([a, a * .985, a * .95]), .4 * fine + .3 * mid - .8 * j, .92 * one, 0
    if k == "PAVER": c = (x / N * 19).astype(int); e = np.minimum(x % (N / 19), N / 19 - x % (N / 19)); j = np.clip(3.4 - e, 0, 1); a = (.62 + .16 * g.random(19)[np.minimum(c, 18)] + .2 * (fine - .5)) * (1 - j); return np.dstack([a + .20 * j, a * .985 + .27 * j, a * .94 + .12 * j]), .6 - .5 * j + .2 * fine, .93 * one, 0
    if k == "GRASS": b = noise(h, N, hm, wm * .5, .35, 8, seed=71); a = .46 + .52 * (b - .5) + .34 * (mid - .5) + .22 * (fine - .5) + .12; dry = np.clip((n(1.4, .1, 2, 4) - .58) * 3, 0, 1)[..., None]; c = np.dstack([a * .84, a, a * .55]); return c * (1 - dry) + np.dstack([a * 1.16, a * 1.02, a * .62]) * dry, b, .96 * one, 0
    if k == "LEAF": b = noise(h, N, hm, wm, .55, 5, 60, 72); a = np.clip(.52 + 1.5 * (b - .5) + .3 * (fine - .5), .1, 1.05); return np.dstack([a * .86, a, a * .70]), b, .9 * one, 0
    e = np.minimum(np.minimum(x % 102.4, 102.4 - x % 102.4), np.minimum(y % (h / 3), h / 3 - y % (h / 3))); j = np.clip(2 - e, 0, 1); a = (.50 + .18 * mid + .16 * fine) * (1 - .4 * j); return np.dstack([a, a * .93, a * .84]), .5 * fine - .7 * j, .92 * one, 0      # TREAD


# ------------------------------------------------------------------------------------------------ leaded glass
GREENS, BLUES, AMBERS = ((150, 176, 62), (196, 206, 84), (128, 168, 96), (206, 226, 168)), ((168, 212, 232), (146, 196, 222), (196, 226, 236)), ((206, 128, 44), (226, 154, 58), (184, 104, 36))
CAME = (26, 24, 24)


def opal(s, x, y, w, h, c, k, g):
    """One pane of streaky opalescent glass. k: strength of the streaks."""
    x0, y0, x1, y1 = (int(round(t)) for t in (x, y, x + w, y + h)); n = s.streak[y0:y1, x0:x1]; col = np.array(c, float) / 255 * g.uniform(.90, 1.06); s.A[y0:y1, x0:x1] = np.clip(col * (1 + k * (n - .5))[..., None], 0, 1); s.H[y0:y1, x0:x1] = .5 + .3 * n


def flower(s, x, y, r, c, core=(150, 62, 20)):
    for a in range(4): t = math.pi / 2 * a + math.pi / 4 * (c is AMBERS); u, v = x + .62 * r * math.cos(t), y + .62 * r * math.sin(t); s.paint(s.disc(u, v, r * .50 + 3), CAME); s.paint(s.disc(u, v, r * .46 - 1), c[a % len(c)] if c is not None else (206, 214, 206))
    s.paint(s.disc(x, y, r * .30 + 2), CAME); s.paint(s.disc(x, y, r * .28 - 1), core)


def came(s, *pts, w=5.0):
    for (a, b), (c, d) in zip(pts, pts[1:]): s.line(a, b, c, d, w, CAME)


def field_light(s, g, medal=None, motto=None, columns=4):
    """Commons pattern: green segmented border, pale blue strips with quatrefoils, amber fillets, milk-white field."""
    W, H = s.w, s.ht; b, q, a = .055 * W, .125 * W, .035 * W; i = b + q + a; s.rect(0, 0, W, H, CAME)
    for k in range(9):                                  # border segments
        y0, y1 = H * k / 9, H * (k + 1) / 9; [opal(s, x, y0, b, y1 - y0, GREENS[int(g.integers(4))], .5, g) for x in (0, W - b)]; came(s, (0, y0), (b, y0)); came(s, (W - b, y0), (W, y0))
    for k in range(6): x0, x1 = b + (W - 2 * b) * k / 6, b + (W - 2 * b) * (k + 1) / 6; [opal(s, x0, y, x1 - x0, b, GREENS[int(g.integers(4))], .5, g) for y in (0, H - b)]; came(s, (x0, 0), (x0, b)); came(s, (x0, H - b), (x0, H))
    for x in (b, W - b - q): [opal(s, x, b + (H - 2 * b) * k / 3, q, (H - 2 * b) / 3, BLUES[k % 3], .45, g) for k in range(3)]; came(s, (x + q / 2, b), (x + q / 2, H - b), w=3.5)
    opal(s, b + q, b, W - 2 * (b + q), q, BLUES[0], .45, g); opal(s, b + q, H - b - q, W - 2 * (b + q), q, (236, 226, 190), .3, g)
    for x in (b + q, W - b - q - a): [opal(s, x, b + q + (H - 2 * b - 2 * q) * k / 5, a, (H - 2 * b - 2 * q) / 5, AMBERS[k % 3], .5, g) for k in range(5)]
    x0, x1, y0, y1 = i, W - i, b + q, H - b - q; ym = y0 + (y1 - y0) * .56
    for k in range(columns): [opal(s, x0 + (x1 - x0) * k / columns, t0, (x1 - x0) / columns, t1 - t0, ((236, 236, 240), (224, 226, 244), (240, 232, 220), (214, 226, 246))[(k + r) % 4], .34, g) for r, (t0, t1) in enumerate(((y0, ym), (ym, y1)))]
    for x in (b, b + q, i, W - i, W - b - q, W - b): came(s, (x, 0), (x, H))
    for y in (b, H - b, b + q, H - b - q, ym): came(s, (0 if y in (b, H - b) else b, y), (W if y in (b, H - b) else W - b, y))
    for k in range(1, columns): x = x0 + (x1 - x0) * k / columns; came(s, (x, y0), (x, y1), w=4); s.paint(fill((s.ht, s.w), [[(x - 13, ym), (x, ym - 15), (x + 13, ym), (x, ym + 15)]]), CAME); s.paint(fill((s.ht, s.w), [[(x - 8, ym), (x, ym - 10), (x + 8, ym), (x, ym + 10)]]), (214, 206, 170))
    for x in (b + q / 2, W - b - q / 2): [flower(s, x, y, q * .56, AMBERS, (240, 200, 90)) for y in (b + q / 2, H - b - q / 2)]; flower(s, x, H * .5, q * .52, None, (186, 84, 34))
    if medal is not None:                               # oval medallion: a lamp, a book or a sheaf on a blue ground
        c, m, rx, ry = W / 2, H * .47, W * .175, H * .205; s.paint(s.disc(c, m, rx + 15, ry + 15), CAME); s.paint(s.disc(c, m, rx + 11, ry + 11), (186, 122, 48)); s.paint(s.disc(c, m, rx + 2, ry + 2), CAME); d = s.disc(c, m, rx - 1, ry - 1); s.paint(d, (96, 128, 176)); yy = np.mgrid[0:s.ht, 0:s.w][0]; s.paint(d * (yy > m + ry * .30), (98, 122, 70)); P = lambda *q: fill((s.ht, s.w), [[(c + u * rx, m + v * ry) for u, v in q]])
        if medal == 0: s.paint(P((-.5, .28), (.5, .28), (.3, .52), (-.3, .52)), (168, 112, 44)); s.paint(P((-.13, .28), (0, -.55), (.13, .28)), (252, 214, 96)); s.paint(P((-.62, .2), (-.4, .28), (-.5, .4)), (168, 112, 44))
        else: [s.paint(P((t - .05, .55), (t * 1.9 - .08, -.45), (t * 1.9 + .08, -.5), (t + .05, .55)), (214, 176, 78)) for t in (-.3, -.15, 0, .15, .3)]; s.paint(P((-.32, .08), (.32, .08), (.28, .22), (-.28, .22)), (150, 74, 40))
    if motto: s.paint(s.text("serif", motto, i + 10, H - b - q * .74, x1 - x0 - 20, q * .46), (60, 48, 36))


def figure(s, g, robe, cloak, left):
    """Sanctuary light: robed figure under a canopy, distant hills, jewel border, memorial panel at the foot."""
    W, H = s.w, s.ht; b = .065 * W; s.rect(0, 0, W, H, CAME); P = lambda *q: fill((s.ht, s.w), [[(u * W, v * H) for u, v in q]])
    for k in range(16): y0 = H * k / 16; [opal(s, x, y0, b, H / 16, (GREENS + AMBERS)[int(g.integers(7))], .5, g) for x in (0, W - b)]
    for r in range(13):
        for k in range(6): y = b + r * (H - b) / 13; v = y / H; c = (232, 214, 150) if v < .18 else ((172, 196, 206) if v < .44 else ((120, 142, 108) if v < .60 else (96, 112, 62))); opal(s, b + (W - 2 * b) * k / 6, y, (W - 2 * b) / 6, (H - b) / 13, c, .55, g)
    for r in range(1, 13): y = b + r * (H - b) / 13; came(s, (b, y), (W - b, y), w=3)
    for k in range(1, 6): x = b + (W - 2 * b) * k / 6; [came(s, (x + (r % 2) * 18 - 9, b + r * (H - b) / 13), (x + (r % 2) * 18 - 9, b + (r + 1) * (H - b) / 13), w=3) for r in range(13)]
    for q, c in ((((.08, .20), (.5, .03), (.92, .20), (.92, .25), (.5, .09), (.08, .25)), (206, 152, 58)), (((.10, .55), (.34, .43), (.60, .52), (.92, .42), (.92, .58), (.10, .62)), (98, 124, 112))): s.paint(np.clip(blur(np.pad(P(*q), 8), 3.0)[8:-8, 8:-8] * 3, 0, 1), CAME); s.paint(P(*q), c)
    m = -1 if left else 1; X = lambda u: .5 + m * (u - .5); shapes = [(((X(.30), .84), (X(.36), .42), (X(.42), .335), (X(.58), .335), (X(.66), .44), (X(.72), .84)), robe), (((X(.28), .82), (X(.33), .44), (X(.43), .34), (X(.50), .46), (X(.42), .83)), cloak), (((X(.60), .36), (X(.80), .50), (X(.77), .535), (X(.58), .47)), cloak), (((X(.785), .48), (X(.84), .50), (X(.82), .54), (X(.77), .53)), (226, 178, 132))]
    s.paint(s.disc(.5 * W, .275 * H, .135 * W + 5), CAME); s.paint(s.disc(.5 * W, .275 * H, .135 * W), (240, 200, 92))
    for q, c in shapes: e = P(*q); s.paint(np.clip(blur(np.pad(e, 8), 3.2)[8:-8, 8:-8] * 3.2, 0, 1), CAME); s.paint(e, c); s.A[:] = s.A * (1 - e[..., None]) + np.clip(s.A * (1 + .7 * (s.streak - .5))[..., None], 0, 1) * e[..., None]
    for u0, v0, u1, v1 in ((.46, .46, .44, .84), (.55, .40, .58, .84), (.50, .36, .51, .60)): came(s, (X(u0) * W, v0 * H), (X(u1) * W, v1 * H), w=3.5)
    s.paint(s.disc(.5 * W, .285 * H, .072 * W + 3, .046 * H + 3), CAME); s.paint(s.disc(.5 * W, .285 * H, .072 * W, .046 * H), (222, 172, 126)); s.paint(P((.42, .30), (.58, .30), (.55, .345), (.5, .36), (.45, .345)), (112, 72, 44)); s.paint(P((.425, .275), (.44, .235), (.56, .235), (.575, .275), (.5, .252)), (112, 72, 44))
    s.rect(b, .885 * H, W - 2 * b, .09 * H, (232, 220, 176)); s.paint(s.text("serif", "I AM THE LIGHT" if left is None else ("ABIDE IN ME" if left else "FOLLOW ME"), .14 * W, .905 * H, .72 * W, .045 * H), (70, 52, 36))
    for y in (.885 * H, .975 * H, b): came(s, (0, y), (W, y))
    for x in (b, W - b): came(s, (x, 0), (x, H))
    for k in range(1, 16): came(s, (0, H * k / 16), (b, H * k / 16), w=4); came(s, (W - b, H * k / 16), (W, H * k / 16), w=4)
    for x, y in ((.5 * W, .065 * H), (b * 1.9, .215 * H), (W - b * 1.9, .215 * H)): flower(s, x, y, .055 * W, AMBERS, (200, 60, 50))


def tex_glass():
    s = Sheet(GREG); s.a[:] = .1; s.r[:] = .16; g = np.random.default_rng(12); streak = noise(N, N, 2, 7, 1.25, .5, seed=31)
    for k, (x, y, w, h) in GREG.items():
        s.use(k); s.streak = streak[y:y + h, x:x + w]
        if k.startswith("MEDAL"): field_light(s, g, int(k[-1]), ("and this life", "is in his Son")[int(k[-1])])
        elif k == "FIELD": field_light(s, g)
        elif k == "LANCET": field_light(s, g, columns=3)
        elif k == "SMALL": field_light(s, g, columns=3)
        else: figure(s, g, *{"FIG0": ((150, 52, 48), (62, 92, 150), True), "FIG1": ((232, 226, 206), (168, 48, 52), None), "FIG2": ((84, 124, 92), (136, 84, 148), False)}[k])
    lit = s.a * np.array([1.0, .84, .58]) * .62; lit[s.a.max(2) < .16] *= .15; return np.clip(s.a * .60, .004, 1), normal_from(s.h + .5 * (s.a.max(2) < .16), 2.2), np.dstack([np.ones((N, N)), np.where(s.a.max(2) < .16, .55, .16), np.zeros((N, N))]), np.clip(lit, 0, 1)


# ------------------------------------------------------------------------------------------------ signs, scripture, swatches
TRIPTYCH = (("BUT NOW", "ABIDETH FAITH", "HOPE LOVE", "THESE THREE", "AND THE", "GREATEST OF", "THESE IS", "LOVE"), ("JESUS", "CHRIST", "THE SAME", "YESTER-", "DAY", "TODAY", "AND", "FOR EVER"), ("COME UNTO", "ME ALL YE", "THAT LABOR", "AND ARE", "HEAVY LADEN", "AND I WILL", "GIVE YOU", "REST"))


def carve(s, m, depth=.55):
    """Cut lettering into pale stone: dark upper lip, lit lower lip."""
    s.A[:] = np.clip(s.A * (1 - .30 * m)[..., None] - .16 * np.clip(m - np.roll(m, 2, 0), 0, 1)[..., None] + .10 * np.clip(np.roll(m, -2, 0) - m, 0, 1)[..., None], 0, 1); s.H[:] -= depth * m


def tex_signage():
    s = Sheet(SREG); W, H = s.use("TABLET", (214, 204, 182)).w, s.ht; s.grain(.22, 4); [s.rect(0, H * k / 7.5, W, 2, (168, 156, 134)) for k in range(1, 8)]     # slab joints
    for (x0, x1, top, sp), lines, cite in zip(((.060, .330, .150, .215), (.380, .630, .070, .150), (.685, .945, .155, .220)), TRIPTYCH, ("1ST COR XIII", "HEB XIII 8", "MATT XI 28")):
        c = (x0 + x1) / 2; P = lambda e: fill((s.ht, s.w), [[((x0 + e) * W, .93 * H), ((x0 + e) * W, sp * H), ((x0 + .18 * (x1 - x0)) * W, (top + .018) * H + e * W), (c * W, top * H + e * W), ((x1 - .18 * (x1 - x0)) * W, (top + .018) * H + e * W), ((x1 - e) * W, sp * H), ((x1 - e) * W, .93 * H)]]); a, b = P(0), P(.009); s.A[:] *= (1 - .34 * np.clip(a - b, 0, 1))[..., None]; s.H[:] -= .35 * b; s.A[:] *= (1 - .05 * b)[..., None]
        for i, t in enumerate(lines): w_ = min((x1 - x0) * .90, .0215 * len(t) + .012); carve(s, s.text("caps", t, (c - w_ / 2) * W, (sp + .035 + i * .0775) * H, w_ * W, .040 * H, .03))
        carve(s, s.text("caps", cite, (c - .065) * W, .885 * H, .13 * W, .022 * H), .3)
    for k, lines, em in (("CHURCH", (("MT. TABOR", 44, 120), ("PRESBYTERIAN CHURCH", 190, 88), ("EST. 1892  \u00b7  5441 SE BELMONT ST", 310, 42)), .85), ("SPACE", (("TABORSPACE \u00b7 COFFEEHOUSE", 62, 104), ("COPELAND COMMONS  \u00b7  CREMA COFFEE & BAKERY", 206, 44), ("ALL ARE WELCOME", 288, 62)), .85)):
        bg, fg = ((58, 30, 26), (248, 236, 204)) if k == "CHURCH" else ((24, 62, 58), (250, 240, 212)); s.use(k, bg, .12); s.grain(.12, 7); [s.rect(x, y, w, h, fg, .5) for x, y, w, h in ((14, 14, 996, 5), (14, 381, 996, 5), (14, 14, 5, 372), (1005, 14, 5, 372))]
        for t, y, h in lines: m = 120 if t in ("MT. TABOR", "ALL ARE WELCOME") else 44; s.paint(s.text("serif", t, m, y, 1024 - 2 * m, h, .02), fg, em, .9)
        for x in (70, 954): petal = (196, 62, 44) if k == "SPACE" else (222, 170, 70); [s.paint(s.disc(x + 13 * math.cos(a), (318 if k == "SPACE" else 106) + 13 * math.sin(a), 11), petal, .7) for a in (0, math.pi / 2, math.pi, 3 * math.pi / 2)]
    # the hand-painted sandwich board of 2011
    s.use("AFRAME", (240, 240, 236), .05); s.paint(s.text("round", "TaborSpace", 24, 22, 400, 84), (48, 44, 40)); s.paint(s.text("round", "CoffeeHouse", 40, 630, 368, 64), (120, 92, 58)); s.rect(20, 596, 408, 5, (44, 78, 132)); s.rect(20, 606, 408, 5, (44, 78, 132)); s.rect(20, 122, 408, 460, (30, 28, 26))
    for x, y, w, h, c in [(30, 132, 388, 440, (104, 116, 56)), (64, 168, 320, 368, (214, 196, 150)), (64, 168, 36, 368, (232, 206, 140)), (348, 168, 36, 368, (232, 206, 140)), (100, 168, 30, 368, (168, 188, 206)), (318, 168, 30, 368, (168, 188, 206))]: s.rect(x, y, w, h, c)
    for x in (30, 358): [(s.rect(x, y, 60, 60, (176, 62, 34)), s.line(x, y, x + 60, y + 60, 4, CAME), s.line(x + 60, y, x, y + 60, 4, CAME)) for y in (136, 508)]
    for p in ((64, 132, 64, 572), (100, 132, 100, 572), (130, 132, 130, 572), (318, 132, 318, 572), (348, 132, 348, 572), (384, 132, 384, 572), (30, 168, 418, 168), (30, 536, 418, 536), (30, 350, 418, 350)): s.line(*p, 4, CAME)
    s.paint(s.disc(224, 350, 122, 164), CAME); s.paint(s.disc(224, 350, 117, 159), (74, 124, 184)); s.paint(s.disc(224, 296, 92, 78), (206, 200, 176)); [s.line(224, 190, 224 + dx, 246 + dy, 30, (44, 92, 50)) for dx, dy in ((-64, 20), (64, 8), (-44, -40), (48, -44))]; s.line(224, 184, 224, 400, 6, (50, 84, 44)); [s.paint(s.disc(x, y, 11), (190, 36, 32)) for x, y in ((212, 262), (236, 258), (222, 280), (240, 282))]
    s.rect(166, 388, 104, 104, (244, 242, 236)); s.paint(s.disc(282, 436, 34, 36) - s.disc(282, 436, 21, 23), (244, 242, 236)); s.rect(166, 388, 104, 104, (244, 242, 236)); s.rect(182, 406, 20, 66, (120, 92, 58)); s.rect(188, 414, 8, 20, (244, 242, 236)); s.rect(188, 444, 8, 20, (244, 242, 236))
    for side in (-1, 1): [s.line(224 + side * (34 + 11 * i), 380 - 26 * i, 224 + side * (58 + 7 * i), 360 - 26 * i, 8, (246, 244, 238)) for i in range(3)]
    s.use("CREMA", (246, 240, 226), .35); s.paint(s.text("serif", "CREMA", 40, 28, 496, 84, .08), (92, 52, 32), .25); s.paint(s.text("sans", "COFFEE + BAKERY", 70, 130, 436, 34, .06), (92, 52, 32), .25); s.use("NUMBER", (40, 40, 42)); s.paint(s.text("serif", "5441", 24, 26, 208, 76), (222, 196, 130), .3)
    s.use("HOURS", (248, 246, 240), .15); s.paint(s.text("serif", "TABORSPACE", 20, 30, 216, 34), (36, 62, 58)); s.paint(s.text("sans", "COFFEEHOUSE", 36, 84, 184, 24), (60, 54, 48)); s.paint(s.text("sans", "OPEN", 62, 140, 132, 48), (176, 58, 38), .3); s.paint(s.text("sans", "COME ON IN", 46, 226, 164, 26), (60, 54, 48)); s.rect(20, 286, 216, 4, (36, 62, 58)); s.paint(s.text("serif", "MT. TABOR PRES. CHURCH", 20, 306, 216, 18), (60, 54, 48))
    s.use("POSTER", (232, 222, 198)); s.rect(14, 14, 292, 92, (58, 30, 26)); s.paint(s.text("serif", "LABYRINTH", 28, 38, 264, 44), (248, 236, 204)); [s.paint(np.clip(s.disc(160, 250, r + 3) - s.disc(160, 250, r - 3), 0, 1), (88, 104, 66)) for r in range(20, 130, 18)]; s.paint(s.text("sans", "WALK IT ANY TIME", 40, 396, 240, 26), (58, 30, 26))
    s.use("WELCOME", (236, 236, 230), .25); s.paint(s.text("serif", "MT. TABOR PRESBYTERIAN CHURCH  \u00b7  TABORSPACE", 40, 52, 944, 88), (46, 44, 42), .1)
    s.use("LABYRINTH", (206, 196, 168)); s.rect(10, 10, 620, 428, (70, 84, 56)); s.rect(18, 18, 604, 412, (222, 214, 190)); s.paint(s.text("serif", "MT. TABOR LABYRINTH", 60, 40, 520, 46), (60, 72, 48)); [s.paint(s.text("serif", t, 60, 128 + 62 * i, 520, 32), (70, 60, 50)) for i, t in enumerate(("CLASSICAL SEVEN CIRCUITS", "GRASS AND PAVERS, 33 FEET", "INSTALLED JUNE 2, 2012", "OPEN TO ALL WHO WISH TO WALK"))]
    s.use("HANG", (236, 226, 198), .1); s.paint(s.text("serif", "TABORSPACE", 26, 34, 332, 70), (60, 40, 30)); s.paint(s.text("sans", "COFFEEHOUSE", 66, 136, 252, 44), (140, 62, 36))
    for n, i in SWATCH.items(): c = {"white": (250, 250, 246), "warm": (255, 222, 164), "amber": (255, 176, 84), "red": (226, 50, 40), "green": (60, 160, 90), "blue": (80, 120, 210), "black": (14, 14, 16), "cream": (246, 236, 208)}[n]; s.a[SW_Y:SW_Y + 64, i * 64:i * 64 + 64] = np.array(c) / 255; s.e[SW_Y:SW_Y + 64, i * 64:i * 64 + 64] = np.array(c) / 255 * (0 if n == "black" else 1.0)
    return np.clip(s.a, .004, 1), normal_from(s.h, 2.5), np.dstack([np.ones((N, N)), np.where(s.h < .45, .9, s.r), np.zeros((N, N))]), np.clip(s.e, 0, 1)


# ------------------------------------------------------------------------------------------------ interior sheet
def interior_band(k, h, hm, wm):
    """albedo, height, roughness, self-light: the rooms carry their own lamplight, so dusk needs no extra lamps."""
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 500 + 11 * s + ord(k[0])); fine, mid = n(.3, 15, s=1), n(1.2, .2, s=2); one = np.ones((h, N)); G = lambda a: np.dstack([a] * 3)
    if k == "IBRICK": a, z, r = brickwork(h, 22, 52, ((166, 112, 62), (190, 134, 76), (206, 152, 92), (176, 124, 74)), (.46, .36, .25), fine, mid, 31, 1.3); return a, z, r, .34
    if k == "CARPET": a = .40 + .24 * (fine - .5) + .12 * (mid - .5); return np.dstack([a * 1.02, a * .80, a * .58]), fine, .97 * one, .22
    if k == "TIMBER": a, z = planks(h, 9, noise(h, N, hm * 12, wm * .5, 1, .4, seed=91)); return np.dstack([a * .46, a * .25, a * .15]), z, .6 * one, .26
    if k == "OAK": gr = noise(h, N, hm * 14, wm * .6, 1.0, .5, seed=92); return G(.66 + .5 * gr), gr, .42 * one, .22
    return G(.86 + .1 * mid), .5 * one, .5 * one, .12     # DARK


def furnished(s, g, kind):
    """A lit room seen through a window: wall, lamp glow, shelves, curtains."""
    W, H = s.w, s.ht; wall = ((214, 196, 160), (196, 206, 196), (222, 208, 184))[kind % 3]; yy, xx = np.mgrid[0:H, 0:W] / np.array([H, W])[:, None, None]; s.rect(0, 0, W, H, wall, .45); s.rect(0, H * .80, W, H * .2, (112, 78, 50), .28); s.rect(0, 0, W, H * .10, (236, 230, 216), .6); s.rect(0, H * .78, W, 7, (240, 234, 220), .4)
    if kind == 0:
        for r in range(4):
            s.rect(60, H * (.28 + .13 * r) + 44, 220, 6, (120, 80, 48), .3); x = 64
            while x < 268: w = int(g.integers(7, 17)); k = int(g.integers(24, 44)); s.rect(x, H * (.28 + .13 * r) + 44 - k, w - 1, k, [(150, 56, 44), (48, 80, 110), (196, 160, 90), (70, 100, 70), (226, 216, 196)][int(g.integers(5))], .35); x += w
        s.rect(330, H * .56, 150, H * .24, (136, 92, 56), .3)
    elif kind == 1: s.rect(90, H * .30, 210, 130, (92, 66, 44), .3); s.rect(100, H * .30 + 10, 190, 110, (146, 176, 190), .5); s.rect(60, H * .64, 300, 26, (150, 104, 62), .35); [s.rect(x, H * .64, 12, H * .2, (110, 76, 46), .3) for x in (80, 330)]; [s.ball(x, H * .61, 15, 13, c, .5) for x, c in ((140, (200, 70, 50)), (200, (230, 180, 70)))]
    else: [s.rect(x, H * .52, 70, H * .30, (150, 92, 54), .35) for x in (70, 180, 290)]; [s.rect(x + 8, H * .55, 54, 40, (184, 120, 74), .35) for x in (70, 180, 290)]; s.rect(120, H * .22, 230, 90, (40, 62, 52), .3)
    lamp = np.exp(-(((xx - .78) / .30) ** 2 + ((yy - .36) / .34) ** 2)); s.M[:] = np.clip(s.M * (.55 + 1.2 * lamp)[..., None] * np.array([1.05, .90, .66]), 0, 1); s.A[:] = np.clip(s.A * (.72 + .5 * lamp)[..., None], 0, 1); s.paint(fill((H, W), [[(368, 130), (420, 130), (440, 182), (348, 182)]]), (255, 236, 190), 1.0); s.rect(391, 182, 6, 90, (70, 56, 44), .2)
    for x in (0, W - 62): [s.rect(x + 8 * i, 0, 8, H, tuple(int(c * (.84 + .16 * math.sin(i * 1.9))) for c in (226, 214, 190)), .34) for i in range(8)]


def tex_interior():
    al, nr, om, em = np.zeros((N, N, 3)), np.zeros((N, N, 3)) + (.5, .5, 1), np.ones((N, N, 3)), np.zeros((N, N, 3)); g = np.random.default_rng(1910)
    for k, (h, hm, wm, _) in IBANDS.items(): r = slice(*SHEETS["TS_Interior"][1][k]); a, z, ro, e = interior_band(k, h, hm, wm); al[r] = np.clip(a, .004, 1); nr[r] = normal_from(z, 1.8); om[r, :, 0] = np.clip(.7 + .5 * blur(z, 2), .6, 1); om[r, :, 1] = np.clip(ro, .05, 1); om[r, :, 2] = 0; em[r] = np.clip(a, 0, 1) * np.array([1.0, .80, .54]) * e
    s = Sheet(IREG)
    for i in range(3): furnished(s.use(f"ROOM{i}"), g, i)
    s.use("CLASS", (226, 222, 206), .45); s.rect(0, 0, s.w, 52, (244, 242, 234), .6); [s.rect(x, 14, 96, 22, (255, 252, 240), 1.0) for x in (40, 208, 376)]; s.rect(46, 110, 250, 132, (44, 82, 64), .3); s.rect(330, 104, 140, 140, (196, 160, 112), .4); [s.rect(342 + 42 * (i % 3), 116 + 42 * (i // 3), 34, 34, c, .5) for i, c in enumerate(((214, 84, 60), (240, 200, 80), (90, 150, 190), (120, 170, 90), (230, 226, 210), (170, 100, 150), (240, 150, 60), (80, 120, 170), (220, 210, 120)))]; s.rect(0, 340, s.w, 108, (150, 138, 116), .3); [s.rect(30 + 120 * i, 292, 92, 14, (190, 142, 88), .4) for i in range(4)]; [s.rect(36 + 120 * i, 306, 8, 60, (120, 124, 126), .2) for i in range(4)]
    # chalk menu, back bar, pastry case
    s.use("MENU", (34, 36, 36), .10); s.grain(.25, 5); [s.rect(x, y, w, h, (146, 100, 58), .3) for x, y, w, h in ((0, 0, 640, 14), (0, 370, 640, 14), (0, 0, 14, 384), (626, 0, 14, 384))]; s.paint(s.text("hand", "Crema at TaborSpace", 50, 30, 540, 58), (250, 238, 204), .9)
    for i, t in enumerate(("Espresso", "Cappuccino", "Latte", "Mocha", "Drip Coffee", "Chai", "Hot Cocoa", "Loose-leaf Tea")): s.paint(s.text("hand", t, 50 + 290 * (i // 4), 118 + 58 * (i % 4), 32 * 7.6 if len(t) > 9 else 24 * len(t), 38), [(248, 246, 236), (250, 216, 130)][i % 2], .8)
    s.use("BARBACK", (104, 66, 40), .25); s.grain(.3, 6)
    for r in range(3):
        y = 30 + 118 * r; s.rect(10, y, 748, 100, (70, 44, 28), .22); s.rect(10, y + 92, 748, 12, (168, 112, 66), .4); x = 22
        while x < 726:
            w = int(g.integers(24, 44)); k = int(g.integers(46, 82)); c = [(238, 232, 218), (196, 92, 54), (60, 94, 90), (226, 180, 90), (88, 56, 36), (210, 214, 210)][int(g.integers(6))]
            s.rect(x, y + 92 - k, w - 5, k, c, .5); s.rect(x + 3, y + 92 - k * .68, w - 11, k * .28, (250, 244, 228), .55); x += w
    s.use("PASTRY", (250, 232, 196), .75); s.rect(0, 108, 640, 8, (200, 206, 206), .5); s.rect(0, 206, 640, 18, (120, 76, 46), .3)
    for r in range(2):
        for i in range(11): x, y = 32 + 57 * i, 84 + 102 * r; c = ((206, 138, 66), (168, 96, 44), (226, 178, 102), (116, 66, 40), (232, 200, 150))[(i * 3 + r) % 5]; s.ball(x, y, 24, 14, c, .6); s.rect(x - 24, y + 13, 48, 4, (244, 242, 236), .6); [s.line(x + t, y - 9, x + t - 4, y + 6, 2.5, tuple(int(v * .7) for v in c), .5) for t in (-10, 0, 10)]
    s.use("GBLOCK", (70, 86, 84), .10); g2 = np.random.default_rng(4); n = noise(s.ht, s.w, 1, 1.5, .8, 2, seed=41); yy, xx = np.mgrid[0:s.ht, 0:s.w] + .5; fx, fy = xx % 64, yy % 64; e = np.minimum(np.minimum(fx, 64 - fx), np.minimum(fy, 64 - fy)); t = g2.uniform(.72, 1.04, (6, 9))[(yy // 64).astype(int), (xx // 64).astype(int)]; c = (np.array([.70, .80, .78]) * (t * (.72 + .55 * n))[..., None]); m = np.clip(e - 4.0, 0, 1)[..., None]; rim = np.clip(1 - np.abs(e - 9) / 3, 0, 1)[..., None]; s.A[:] = np.clip(np.array([.80, .80, .77]) * (1 - m) + (c + .18 * rim) * m, 0, 1); s.M[:] = np.clip(c * np.array([1.0, .84, .58]) * .55, 0, 1) * m; s.H[:] = m[..., 0] * (.5 + .4 * n)     # pressed glass blocks, 200 mm, grey-white mortar
    s.use("FOYER", (206, 160, 104), .45); s.rect(0, 330, 512, 118, (118, 74, 46), .3); s.rect(0, 0, 512, 60, (104, 62, 38), .3); [s.rect(x, 60, 18, 280, (104, 62, 38), .3) for x in (70, 420)]; s.rect(170, 120, 172, 230, (250, 214, 150), .85); s.rect(250, 120, 10, 230, (104, 62, 38), .3); [s.ball(x, 104, 15, 15, (255, 236, 190), 1.0, .2, .9) for x in (40, 130, 384, 470)]; s.rect(20, 230, 44, 70, (236, 228, 206), .5)
    y0 = 768; al[y0:] = s.a[y0:]; em[y0:] = s.e[y0:]; nr[y0:] = normal_from(s.h, 1.5)[y0:]; om[y0:, :, 1] = .5; om[y0:, :, 2] = 0; return np.clip(al, .004, 1), nr, om, np.clip(em, 0, 1)


def sheet(mat, fn, ks):
    al, nr, om = np.zeros((N, N, 3)), np.zeros((N, N, 3)), np.ones((N, N, 3)); bands, rows = SHEETS[mat]
    for k, (h, hm, wm, _) in bands.items():
        r = slice(*rows[k]); t = fn(k, h, hm, wm); al[r] = np.clip(t[0], .004, 1); nr[r] = normal_from(t[1], ks.get(k, 1.6)); om[r, :, 0] = np.clip(.72 + .5 * blur(t[1], 2), .6, 1); om[r, :, 1] = np.clip(t[2], .05, 1); om[r, :, 2] = t[3]
    return al, nr, om


def textures():
    """Material -> (albedo, normal, ORM[, emission]), every sheet 2048 x 2048."""
    a, h, r, m = tex_stone(); stone = (np.clip(a, .004, 1), normal_from(h, 6.5), np.dstack([np.clip(.55 + .62 * blur(h, 3), .5, 1), np.clip(r, .05, 1), m]))
    return {"TS_Stone": stone, "TS_Trim": sheet("TS_Trim", trim_band, {"PAINT": .4, "METAL": .4, "BRICK": 2.4, "BOARD": 2.4}), "TS_RoofGround": sheet("TS_RoofGround", ground_band, {"SLATE": 2.6, "LEAF": 4.0, "GRASS": 2.6, "PAVER": 2.4}), "TS_Interior": tex_interior(), LEAD: tex_glass(), "TS_Signage": tex_signage()}


# ------------------------------------------------------------------------------------------------ Blender: materials, objects, export
def load_img(tmp, name, a, data):
    """Write the PNG to disk, load it, reload it from disk, then pack: generated buffers can embed black in 5.3."""
    p = tmp / f"{name}.png"; write_png(p, a); im = bpy.data.images.load(str(p)); im.name = name; im.colorspace_settings.name = "Non-Color" if data else "sRGB"; im.reload(); im.pack(); return im


GLASS = {"TS_GlassClear": ((.050, .060, .062), .26, .05)}
LEAD_ALPHA = .88                                        # opalescent glass: the lamplit commons glows through it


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
        if len(t) > 3: L(node(load_img(tmp, name + "_emission", t[3], False)), bs.inputs["Emission Color"]); bs.inputs["Emission Strength"].default_value = {"TS_Signage": 1.6, LEAD: 1.5}.get(name, .9)
        if name == LEAD:
            bs.inputs["Alpha"].default_value = LEAD_ALPHA
            if hasattr(m, "surface_render_method"): m.surface_render_method = "BLENDED"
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
    root = bpy.data.objects.new(ROOT_NAME, None); sc.objects.link(root)
    for n, p, R, sca in MARK:
        e = bpy.data.objects.new(n, None); sc.objects.link(e); e.parent = root; r = TO_B @ Matrix(R.tolist()) @ TO_B.transposed(); e.matrix_world = Matrix.Translation(TO_B @ Vector(p)) @ r.to_4x4() @ Matrix.Diagonal((sca[0], sca[2], sca[1], 1))


def patch_glb(path):
    """Set outright the material flags the exporter guesses at, and share each ORM map as occlusion."""
    b = path.read_bytes(); n = struct.unpack_from("<I", b, 12)[0]; j = json.loads(b[20:20 + n]); rest = b[20 + n:]
    for m in j["materials"]:
        g = m["name"] in GLASS or m["name"] == LEAD; m.pop("alphaCutoff", None); m["alphaMode"] = "BLEND" if g else "OPAQUE"; m["doubleSided"] = g; t = m["pbrMetallicRoughness"].get("metallicRoughnessTexture")
        if m["name"] == LEAD: m["pbrMetallicRoughness"]["baseColorFactor"] = [1, 1, 1, LEAD_ALPHA]
        if t: m["occlusionTexture"] = {"index": t["index"]}
    s = json.dumps(j, separators=(",", ":")).encode(); s += b" " * (-len(s) % 4); path.write_bytes(struct.pack("<4sII", b"glTF", 2, 20 + len(s) + len(rest)) + struct.pack("<I4s", len(s), b"JSON") + s + rest)


# ------------------------------------------------------------------------------------------------ checks
OBJECTS = ("TaborSpace_Building", "TaborSpace_Roof", "TaborSpace_Interior", "TaborSpace_Site")
ROOT_NAME = "TaborSpace_Markers"


def check_geometry():
    """Everything that can be proved without Blender. Returns the triangle count."""
    tris, stats, mats = 0, {}, {}; lo, hi = np.full(3, 1e9), np.full(3, -1e9)
    for (o, m), b in BUCKETS.items():
        v = np.array(b.v); assert np.isfinite(v).all() and np.isfinite(np.array(b.uv)).all(), (o, m); assert len(b.v) == len(b.uv) == len(b.c) and len(b.f) == len(b.s), (o, m)
        t = sum(len(f) - 2 for f in b.f); tris += t; stats[o] = stats.get(o, 0) + t; mats[m] = mats.get(m, 0) + t; lo, hi = np.minimum(lo, v.min(0)), np.maximum(hi, v.max(0)); assert min(np.linalg.norm(normal([v[i] for i in f])) for f in b.f) > 1e-7, (o, m, "degenerate face")
        if m != "TS_Stone": vv = np.array(b.uv)[:, 1]; assert vv.min() >= 0 and vv.max() <= 1, (o, m, "v leaves the sheet")
    print(f"survey: DEM minimum {DEM_MIN:.2f}, skirt {Y_SKIRT:.2f}, main floor {F:.2f}, lidar maximum {LIDAR_MAX:.2f}, plan overlap {check_plan():.3f}"); print("triangles", stats, "total", tris); print("by material", mats)
    kinds = {k: sum(m[0].startswith(k) for m in MARK) for k in ("BOX_", "FLOOR_", "PROP_", "POLE_")}; print("markers", len(MARK), kinds); print("bounds", lo.round(3), hi.round(3)); assert sum(kinds.values()) == len(MARK)
    assert set(stats) == set(OBJECTS) and set(mats) == set(MATS), (set(stats), set(mats)); check_bounds(lo, hi); assert MIN_TRIS <= tris <= MAX_TRIS, f"{tris} triangles"; assert kinds["BOX_"] >= 20 and kinds["FLOOR_"] >= 12 and kinds["PROP_"] >= 10 and kinds["POLE_"] >= 5; check_markers(); return tris


def check_plan():
    """Intersection over union of the modelled outlines and the surveyed polygon, on a 0.2 m grid."""
    X, Z = np.meshgrid(np.arange(1150, 1206, .2), np.arange(-728, -664, .2)); ins = np.zeros(X.shape, bool); mod = ins.copy()
    for (x0, z0), (x1, z1) in zip(RING, RING[1:] + RING[:1]):
        if z0 != z1: ins ^= ((z0 > Z) != (z1 > Z)) & (X < x0 + (Z - z0) * (x1 - x0) / (z1 - z0))
    for x0, x1, z0, z1 in PLAN.values(): mod |= (X >= x0) & (X <= x1) & (Z >= z0) & (Z <= z1)
    iou = float((ins & mod).sum() / (ins | mod).sum()); assert iou > .97, f"plan overlaps the survey by only {iou:.3f}"; return iou


def check_bounds(lo, hi):
    """Roofs stay on the survey and under the lidar maximum; only planting, terrace, stairs and the labyrinth reach beyond."""
    for got, a, b, what in ((lo[0], 1152.7, 1153.0, "west eaves"), (hi[0], 1203.5, 1203.9, "55th Avenue planting"), (lo[2], -725.0, -724.5, "north wing"), (hi[2], -666.4, -665.5, "terrace"), (lo[1], Y_SKIRT - .25, Y_SKIRT + .01, "foundation"), (hi[1], LIDAR_MAX - .05, LIDAR_MAX + .05, "corner merlons against lidar")): assert a <= got <= b, f"{what}: {got:.3f} outside {a:.3f} .. {b:.3f}"


def check_markers():
    """Every collider is a right-handed, unsheared box of real size, and a visitor can walk from Belmont to a commons table."""
    for n, p, R, s in MARK: assert np.allclose(R.T @ R, np.eye(3), atol=1e-6) and np.linalg.det(R) > .999 and min(s) > .01, n
    y = walk(1197.5, -666.2); route = [(1197.5, -666.2 - .1 * i) for i in range(71)] + [(1197.5 - .1 * i, -673.2) for i in range(1, 32)]
    for x, z in route:
        best = walk(x, z) if z > TS_ else -1e9
        for n, p, R, s in MARK:
            if n.startswith("FLOOR"):
                up = R[:, 1]; c = np.array(p) + up * s[1] / 2
                if up[1] > .3: t = c[1] - ((x - c[0]) * up[0] + (z - c[2]) * up[2]) / up[1]; l = np.abs(R.T @ (V(x, t, z) - np.array(p))) - np.array(s) / 2; best = max(best, t) if max(l) < 1e-6 and t < y + .36 else best
        assert abs(best - y) < .36, f"step of {best - y:+.2f} m at ({x:.1f}, {z:.1f})"; y = best
        for h in (.5, 1.0, 1.65):
            for n, p, R, s in MARK:
                if n.startswith("FLOOR"): continue
                q = V(p[0], p[1] + s[1] / 2, p[2]) if n.startswith("POLE") else V(*p); l = np.abs(R.T @ (V(x, y + h, z) - q)) - np.array(s) / 2; assert not (l[0] < .25 and l[1] < 0 and l[2] < .25), f"{n} blocks the way in at ({x:.1f}, {z:.1f})"
    assert abs(y - F) < .02, f"the walk ends at {y:.2f}, not on the commons floor"


def verify_glb(path):
    data = path.read_bytes(); n = struct.unpack_from("<I", data, 12)[0]; g = json.loads(data[20:20 + n]); blob = data[28 + n:]; tris, lo, hi = 0, np.full(3, 1e9), np.full(3, -1e9); names = {q["name"]: q for q in g["nodes"]}
    for q in (*OBJECTS, ROOT_NAME): assert q in names, f"missing node {q}"
    kids = [g["nodes"][i]["name"] for i in names[ROOT_NAME]["children"]]; assert len(kids) == len(MARK) and all(sum(k.startswith(p) for k in kids) for p in ("BOX_", "FLOOR_", "PROP_", "POLE_"))
    for m in g["meshes"]:
        for p in m["primitives"]:
            a = g["accessors"][p["attributes"]["POSITION"]]; tris += g["accessors"][p["indices"]]["count"] // 3; lo, hi = np.minimum(lo, a["min"]), np.maximum(hi, a["max"]); mat = g["materials"][p["material"]]["name"]; assert "TEXCOORD_0" in p["attributes"] and ("COLOR_0" in p["attributes"] or mat in GLASS), mat
    check_bounds(lo, hi); assert MIN_TRIS <= tris <= MAX_TRIS, tris; mats = {m["name"]: m for m in g["materials"]}; assert set(mats) == set(MATS), sorted(mats)
    for k, al in {**{k: v[1] for k, v in GLASS.items()}, LEAD: LEAD_ALPHA}.items(): assert mats[k]["alphaMode"] == "BLEND" and abs(mats[k]["pbrMetallicRoughness"]["baseColorFactor"][3] - al) < .01, k
    for k, m in mats.items():
        if k not in GLASS: assert "baseColorTexture" in m["pbrMetallicRoughness"] and "metallicRoughnessTexture" in m["pbrMetallicRoughness"] and "normalTexture" in m and "occlusionTexture" in m, f"{k} lost a map"
    for k in ("TS_Interior", "TS_Signage", LEAD): assert "emissiveTexture" in mats[k], k
    assert len(g["images"]) == 21, len(g["images"]); tmp = Path(tempfile.mkdtemp(prefix="tabor_verify_"))
    try:
        for i, im in enumerate(g["images"]):
            bv = g["bufferViews"][im["bufferView"]]; raw = blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]; assert raw[:8] == b"\x89PNG\r\n\x1a\n", im.get("name"); p = tmp / f"{i}.png"; p.write_bytes(raw); q = bpy.data.images.load(str(p)); q.colorspace_settings.name = "Non-Color"; a = np.empty(len(q.pixels), np.float32); q.pixels.foreach_get(a); a = a.reshape(-1, q.channels)[:, :3]
            print(f"  PNG {im.get('name', i):<32} {q.size[0]}x{q.size[1]}  max {a.max() * 255:.0f}  mean {a.mean() * 255:.0f}  {len(raw) / 1e6:.2f} MB"); assert tuple(q.size) == (N, N) and a.max() > .5 and a.std() > .005, f"{im.get('name')} is black, flat or the wrong size"; bpy.data.images.remove(q)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    print(f"RESULT {path.name}: {tris} tris, {len(mats)} materials, {len(g['images'])} PNGs, {len(kids)} markers, {len(data) / 1e6:.1f} MB, bounds {lo.round(2)} .. {hi.round(2)}")


# ------------------------------------------------------------------------------------------------ inspection sheet
VIEWS = [("belmont_front", (1184.5, 86.4, -637.5), (1180.5, 89.0, -670.0), 21, 1.0), ("corner_55th_belmont", (1216.5, 87.2, -647.5), (1193.5, 89.6, -677.0), 25, 1.0),      # name, eye, target, lens, daylight
         ("labyrinth_and_rear", (1143.5, 97.5, -727.0), (1171.0, 86.2, -694.0), 24, 1.0), ("dusk_bell_tower", (1202.2, 86.5, -659.6), (1195.4, 88.3, -671.5), 23, .10)]


def studio_ground():
    """Street and sidewalk for the render only: rows of (name, quad) draped on the DEM."""
    out = []; cut = lambda a, b, n: np.linspace(a, b, n + 1)
    for name, xs, zs, lift in (("Lawn", cut(1120, 1204, 14), cut(-745, -666, 14), .0), ("Street", cut(1120, 1240, 20), cut(-661.5, -625, 7), .06), ("Street", cut(1207, 1240, 6), cut(-745, -661.5, 14), .06), ("Sidewalk", cut(1120, 1207, 16), cut(-666, -661.5, 1), WALK), ("Sidewalk", cut(1203.9, 1207, 1), cut(-745, -666, 14), WALK)):
        out += [(name, [(x, dem(x, z) + lift, z) for x, z in ((a, d), (b, d), (b, c), (a, c))]) for a, b in zip(xs, xs[1:]) for c, d in zip(zs, zs[1:])]
    return out


def render_sheet(out):
    """Re-import the exported file into an empty scene and render what the game will get."""
    bpy.ops.wm.read_factory_settings(use_empty=True); bpy.ops.import_scene.gltf(filepath=str(OUT)); out.mkdir(parents=True, exist_ok=True); sc = bpy.context.scene; B = lambda p: Vector((p[0], -p[2], p[1]))
    for name, c in (("Street", (.065, .065, .07, 1)), ("Sidewalk", (.34, .33, .31, 1)), ("Lawn", (.07, .12, .035, 1))):
        Q = [q for n, q in studio_ground() if n == name]; me = bpy.data.meshes.new(name); me.from_pydata([B(p) for q in Q for p in q], [], [tuple(range(4 * i, 4 * i + 4)) for i in range(len(Q))]); m = bpy.data.materials.new(name); m.use_nodes = True
        m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = c; m.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = .9; me.materials.append(m); sc.collection.objects.link(bpy.data.objects.new(name, me))
    w = bpy.data.worlds.new("Sky"); w.use_nodes = True; bg = w.node_tree.nodes["Background"]; sc.world = w; sun = bpy.data.lights.new("Sun", "SUN"); sun.color = (1, .94, .85); sun.angle = math.radians(2); so = bpy.data.objects.new("Sun", sun); sc.collection.objects.link(so)
    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam")); cam.data.clip_end = 500; sc.collection.objects.link(cam); sc.camera = cam; sc.render.engine = "CYCLES"; sc.cycles.samples = 64; sc.cycles.use_denoising = True; sc.cycles.transparent_max_bounces = 16
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 960, 640, 100; sc.render.image_settings.file_format = "PNG"; sc.view_settings.view_transform = "AgX"; tiles = []
    for name, at, to, lens, day in VIEWS:
        cam.location = B(at); cam.rotation_euler = (B(to) - B(at)).to_track_quat("-Z", "Y").to_euler(); cam.data.lens = lens; rear = name.startswith("labyrinth")
        so.rotation_euler = Vector(B((.60, -.62, .50) if rear else (-.52, -.70, -.50))).to_track_quat("-Z", "Y").to_euler(); sun.energy = 3.4 if day > .5 else 0.0; bg.inputs[0].default_value = (.42, .55, .78, 1) if day > .5 else (.16, .20, .42, 1); bg.inputs[1].default_value = .9 if day > .5 else .35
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
    bpy.ops.wm.read_factory_settings(use_empty=True); build(); tmp = Path(tempfile.mkdtemp(prefix="tabor_tex_"))
    try:
        to_objects(make_materials(tmp, textures())); OUT.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", export_yup=True, export_apply=False, export_image_format="AUTO", export_tangents=True, export_vertex_color="ACTIVE", export_all_vertex_colors=False, export_animations=False, export_cameras=False, export_lights=False)
        patch_glb(OUT); verify_glb(OUT)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    if RENDER: render_sheet(RENDER)


if __name__ == "__main__":
    main()
