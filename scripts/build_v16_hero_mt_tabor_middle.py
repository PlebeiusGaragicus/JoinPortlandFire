#!/usr/bin/env python3
"""
V16  MT. TABOR MIDDLE SCHOOL HERO  (5800 SE Ash St, 1N2E31DD-9500-B1: Glenn Stanton, 1952, enlarged later in the decade)
------------------------------------------------------------------------------------------------------------------------
Blender --background --python scripts/build_v16_hero_mt_tabor_middle.py [-- --render /tmp/v16_hero_mt_tabor_middle_sheet] [--out x.glb]
python3 scripts/build_v16_hero_mt_tabor_middle.py --dry-run [--textures DIR]     geometry, budget, bounds, texture checks; no Blender

Sources (looked at, not invented):
  data/buildings.geojson            surveyed 34-corner outline and courtyard; lidar roof elevations 73.14 / 75.08 / 76.88 m (min / mean / max)
  godot_sim/data/sim_runtime.json   the DEM every foundation, step and prop stands on
  PortlandMaps Summer 2024 ortho    every roof mass, ridge, white or grey membrane, skylight, vent and chimney; front steps, flagpole,
                                    courtyard trees and tables, planted swale
  flickr.com/photos/84977575@N00/5108367848   "Bike Parking & Bioswale at Mt. Tabor Middle School" (Greg Raisman), the south court at eye level:
                                    red brick, aluminium ribbon windows under a glass-block band, oxide-red eaves, chained swale, racks, flue
  PPS 2009 historic site form       "brick veneer", International style, front elevation north, additions to the south (search extract only)
  Wikipedia, Glenn Stanton          architect and the 1952 date (search extract only)

Where the brief and the evidence disagree, the evidence wins: the brick is ordinary red modular brick, not Roman; the clerestory band is glass
block; the roofs are very low gables with overhanging eaves, not flat; and it is a single storey with a taller gymnasium.
No photograph of the Ash Street front was found. Interpretation, therefore: the entrance canopy and its lettering (asked for in the brief; the
ortho only shows pale edges where its front would be), the doors, the gymnasium clerestories, the window rhythm away from the south court,
the second gymnasium's painted block, and every interior.

Geometry is authored in Godot world metres (x east, y up, z south) and exported 1:1, so the GLB mounts at Vector3.ZERO.
Collider volumes travel as empties under MtTaborMiddle_Markers (BOX_, FLOOR_, PROP_, POLE_; scale = size; a POLE_ stands on its foot).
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
    if _py and "MTTABOR_REEXEC" not in os.environ:
        os.execve(str(_py[-1]), [str(_py[-1]), *sys.argv], {**os.environ, "MTTABOR_REEXEC": "1"})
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
OUT = arg("--out", ROOT / "godot_sim" / "assets_v4" / "v16_hero_mt_tabor_middle.glb").resolve()
RENDER = arg("--render")
BLDG_ID = "1N2E31DD-9500-B1"
MIN_TRIS, MAX_TRIS = 13000, 17500
N = 2048                                                # every texture is N x N
RNG = random.Random(5800)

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


def surveyed_rings():
    """Outer outline and courtyard, straight from the survey."""
    f = next(f for f in json.loads((ROOT / "data/buildings.geojson").read_text())["features"] if f["properties"]["BLDG_ID"] == BLDG_ID)
    R = [np.array([PROJ.xz(*c[:2]) for c in r[:-1]]) for r in f["geometry"]["coordinates"]]
    assert [len(r) for r in R] == [34, 6], "the survey polygon changed"
    return R


SURVEY, COURT = surveyed_rings()
DEM_MIN = min(dem(*(a + (b - a) * t)) for a, b in zip(SURVEY, np.roll(SURVEY, -1, 0)) for t in np.linspace(0, 1, 21))
Y_SKIRT = DEM_MIN - 1.20
FN, FS = 68.90, 69.60                                   # floors: the Ash Street wing, and everything round the courtyard
Y_COURT = FS - .04
LIDAR_MIN, LIDAR_MEAN, LIDAR_MAX = (k * .3048 for k in (228.13 + 11.84, 246.33740424, 228.13 + 24.12))
EAVE_N, EAVE_S, Y_LINK = 73.50, 73.60, LIDAR_MIN        # roof edges; the flat links are the lidar minimum
FASCIA, OVER = .32, .75                                 # depth of the red roof edge, and how far it stands off the brick
PITCH = .125                                            # steep enough to bring the mean roof height up to the lidar's
WALK = .26                                              # pbot_sidewalks_v4 lies this far above the DEM
walk = lambda x, z: dem(x, z) + WALK


def srgb(r, g, b, k=1.0):
    f = lambda c: ((c / 255.0) / 12.92 if c <= 10.31 else ((c / 255.0 + 0.055) / 1.055) ** 2.4) * k
    return (f(r), f(g), f(b), 1.0)


WHITE = (1.0, 1.0, 1.0, 1.0)
BLACK, STEEL, GREYST, GALV = srgb(30, 31, 34), srgb(52, 55, 58), srgb(98, 102, 104), srgb(176, 180, 184)
ALU, OXIDE, SOFFIT, RED = srgb(178, 184, 182), srgb(118, 42, 34), srgb(208, 196, 178), srgb(190, 40, 36)
CREAM, CHROME, OFFWHITE, RUBBER, TIMBER = srgb(226, 218, 190), srgb(226, 230, 234), srgb(232, 230, 224), srgb(24, 24, 26), srgb(112, 74, 62)
TEAL, BLUE, MAPLE, TCOTTA = srgb(36, 116, 118), srgb(40, 78, 150), srgb(206, 164, 112), srgb(176, 84, 62)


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
BRICK_M = 4.8                                           # the brick sheet tiles every 4.8 m: 72 courses of 24 modular bricks
# Trim bands run the full width and repeat along u. name: (pixel rows, metres tall, metres wide, repeats upwards)
TBANDS = {"STUCCO": (640, 2.5, 8.0, True), "SOLDIER": (128, .20, 4.8, False), "STEEL": (96, .30, 8.0, False), "METAL": (96, .30, 8.0, False),
          "DECK": (256, 1.0, 8.0, True), "PAINT": (96, .30, 8.0, False), "WOOD": (128, .40, 6.4, False), "LOUVER": (128, .60, 9.6, False),
          "CMU": (320, 1.2, 7.68, True), "PLINTH": (160, .60, 7.68, False)}
GBANDS = {"CONC": (576, 3.0, 6.0, True), "ROOFW": (448, 4.4, 20.0, True), "ROOFG": (448, 4.4, 20.0, True), "LEAF": (320, 1.6, 10.24, True), "MULCH": (256, 2.0, 16.0, True)}
IBANDS = {"FLOOR": (192, 7.3, 77.9, True), "CEIL": (160, 7.3, 93.4, True), "PLASTER": (64, 3.0, 24.0, False), "MAPLE": (48, .5, 10.0, False), "GREY": (48, .5, 8.0, False)}


def _rows(bands, total):
    y, out = 0, {}
    for k, b in bands.items():
        out[k] = (y, y + b[0]); y += b[0]
    assert y == total, y
    return out


SHEETS = {"MT_TrimMetal": (TBANDS, _rows(TBANDS, N)), "MT_RoofGround": (GBANDS, _rows(GBANDS, N)), "MT_Interior": (IBANDS, _rows(IBANDS, 512))}
BAND_OF = {k: m for m, (b, _) in SHEETS.items() for k in b}
# Picture regions in pixels (x, y, w, h), y down. Interior pictures start below the interior bands.
IREG = {"CLASS0": (0, 512, 1024, 384), "CLASS1": (1024, 512, 1024, 384), "CLASS2": (0, 896, 1024, 384), "CLASS3": (1024, 896, 1024, 384), "HALL": (0, 1280, 1024, 320),
        "LIBRARY": (1024, 1280, 1024, 320), "GYM": (0, 1600, 1024, 320), "OFFICE": (1024, 1600, 512, 320), "TROPHY": (1536, 1600, 512, 320), "MURAL": (0, 1920, 1024, 128)}
SREG = {"BLOCK": (0, 0, 1024, 512), "FLAG": (1024, 0, 608, 320), "PLAQUE": (1024, 320, 768, 224), "NUMBER": (1632, 0, 384, 192), "NOTICE": (1792, 192, 256, 352), "WELCOME": (0, 512, 1024, 160),
        "EXIT": (1024, 544, 192, 96), "SHADE0": (1216, 544, 256, 256), "SHADE1": (1472, 544, 256, 256), "VENT": (1728, 544, 320, 320), "TACTILE": (0, 672, 512, 256)}
SWATCH = {n: i for i, n in enumerate(["white", "warm", "black", "ice", "amber"])}
SW_Y = 1936                                             # row of flat glowing swatches, 64 px each
REGIONS = {**{k: ("MT_Interior", r) for k, r in IREG.items()}, **{k: ("MT_Signage", r) for k, r in SREG.items()}}
MATS = ("MT_Brick", "MT_TrimMetal", "MT_RoofGround", "MT_Interior", "MT_Signage", "MT_GlassClear")

# ------------------------------------------------------------------------------------------------ mesh buckets
BUCKETS, OBJ = {}, "MtTabor_Building"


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
        uv = np.array([(p @ s / BRICK_M, p @ t_ax / BRICK_M) for p in pts]); emit("MT_Brick", pts, uv - np.floor(uv.min(0)), cols); return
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
    emit("MT_Signage", pts, [((SWATCH[sw] * 64 + 32) / N, 1 - (SW_Y + 32) / N)] * len(pts), col, faces, smooth)


def glass(pts, out, mat="MT_GlassClear"):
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


# ------------------------------------------------------------------------------------------------ plan: wall lines and roof masses
# Brick faces stand OVER inside the surveyed roof line. Each ring is walked so that outside is on the right-hand side of a viewer facing the wall.
OUTER = [("n_west", 1382.20, -1200.85), ("notch", 1382.20, -1177.40), ("d_west", 1385.60, -1177.40), ("jog", 1385.60, -1158.83), ("k_west", 1386.45, -1158.83), ("k_south", 1386.45, -1151.50),
         ("e_west", 1397.80, -1151.50), ("bar_north", 1397.80, -1138.70), ("sw_west", 1375.20, -1138.70), ("sw_south", 1375.20, -1097.75), ("sw_east", 1399.35, -1097.75), ("bar_south", 1399.35, -1115.25),
         ("se_west", 1426.05, -1115.25), ("se_south", 1426.05, -1100.85), ("se_east", 1448.35, -1100.85), ("c_jog_n", 1448.35, -1138.70), ("c_jog_e", 1446.90, -1138.70), ("c_south", 1446.90, -1141.28),
         ("c_east", 1468.35, -1141.28), ("gym2_south", 1468.35, -1154.70), ("gym2_east", 1487.30, -1154.70), ("annex_south", 1487.30, -1171.05), ("annex_east", 1491.40, -1171.05), ("annex_north", 1491.40, -1199.00),
         ("n_east", 1484.25, -1199.00), ("n_front", 1484.25, -1200.85)]
INNER = [("ct_west", 1416.65, -1138.70), ("ct_north", 1416.65, -1177.40), ("ct_east", 1432.35, -1177.40), ("ct_link", 1432.35, -1141.55), ("ct_link_w", 1426.90, -1141.55), ("ct_south", 1426.90, -1138.70)]
W = {}
for _ring in (OUTER, INNER):
    for (_n, *_a), (_, *_b) in zip(_ring, _ring[1:] + _ring[:1]): W[_n] = Wall(_a, _b)

# Gables: axis, along0, along1, across0, across1, eave, rise (None: PITCH)
GABLES = {"n": ("x", 1381.42, 1485.02, -1201.60, -1176.67, EAVE_N, None), "d": ("z", -1189.10, -1158.10, 1384.85, 1417.40, EAVE_S, None),
          "e": ("z", -1158.10, -1127.00, 1397.05, 1417.40, EAVE_S, None), "bar": ("x", 1374.45, 1449.10, -1139.45, -1114.50, EAVE_S, None),
          "sw": ("z", -1126.97, -1097.00, 1374.45, 1400.10, EAVE_S, 1.55), "se": ("z", -1126.97, -1100.10, 1425.30, 1449.10, EAVE_S, 1.48),
          "gym": ("x", 1437.00, 1466.70, -1186.90, -1168.40, 75.60, LIDAR_MAX - 75.60), "gym2": ("x", 1466.00, 1488.05, -1170.35, -1153.95, 74.90, 1.05)}
# Which slope carries the white coating and which the grey single ply, read off the ortho: (low side, high side), each a list of (up to, membrane)
_G, _W = [(1e9, "ROOFG")], [(1e9, "ROOFW")]
MEMBRANE = {"n": (_G, [(1437.0, "ROOFW"), (1e9, "ROOFG")]), "d": (_W, _W), "e": (_G, _W), "bar": ([(1405.5, "ROOFG"), (1437.3, "ROOFW"), (1e9, "ROOFG")], [(1387.3, "ROOFG"), (1437.3, "ROOFW"), (1e9, "ROOFG")]),
            "sw": (_G, _W), "se": (_W, _G), "gym": (_G, _G), "gym2": (_W, _W)}
VALLEY = {"sw": -1114.50, "se": -1114.50}                # their eaves only start where the cross wing's eave ends; the slopes run back to the ridge along the valleys
# Level or single-pitch roofs: x0, x1, z0, z1, height at the north edge, at the south edge, membrane
DECKS = {"kitchen": (1386.47, 1397.35, -1158.86, -1151.52, 73.15, 73.15, "ROOFG"), "corridor": (1431.60, 1437.30, -1176.67, -1139.40, Y_LINK, Y_LINK, "ROOFW"), "link": (1426.15, 1447.70, -1142.30, -1138.60, Y_LINK + .03, Y_LINK + .03, "ROOFW"),
         "stage": (1437.00, 1469.40, -1168.75, -1151.00, 74.55, 74.35, "ROOFG"), "shops": (1437.00, 1469.12, -1151.15, -1140.53, 75.05, 73.60, "ROOFG"), "n_back": (1466.00, 1485.02, -1176.80, -1169.55, EAVE_N, EAVE_N - .10, "ROOFG"),
         "annex": (1485.02, 1492.15, -1199.76, -1170.30, 73.45, 73.30, "ROOFG"), "annex_gap": (1485.02, 1487.35, -1170.35, -1169.55, 73.30, 73.30, "ROOFG")}


def rise(k):
    g = GABLES[k]; return PITCH * (g[4] - g[3]) / 2 if g[6] is None else g[6]


def gable_y(k, x, z):
    ax, a0, a1, c0, c1, e, _ = GABLES[k]; a, c = (x, z) if ax == "x" else (z, x); h = (c1 - c0) / 2
    return e + rise(k) * (1 - abs(c - (c0 + c1) / 2) / h) if a0 <= a <= a1 and c0 <= c <= c1 else -1e9


def roof_y(x, z):
    """Top of the highest roof over a plan point, or -1e9 outside the building."""
    y = max(gable_y(k, x, z) for k in GABLES)
    for x0, x1, z0, z1, yn, ys, _ in DECKS.values():
        if x0 <= x <= x1 and z0 <= z <= z1: y = max(y, yn + (ys - yn) * (z - z0) / (z1 - z0))
    return y


def along(w, *c):
    """World x or z positions -> u on an axis-aligned wall, sorted."""
    i = 0 if abs(w.u[0]) > .5 else 2; return sorted((q - w.o[i]) * w.u[i] for q in c)


def bays(w, a, b, n, pier=1.15):
    """n equal window groups between two world positions, with brick piers between them."""
    a, b = along(w, a, b); p = (b - a + pier) / n; return [(a + k * p, a + (k + 1) * p - pier) for k in range(n)]


# ------------------------------------------------------------------------------------------------ roofs
def build_roofs():
    global OBJ
    OBJ = "MtTabor_Roof"
    R = lambda *q: list(q)
    # which stretches of eave are outdoors: (gable, side -1 low / +1 high across, from, to); and which ends are free
    eaves = [("n", -1, 1381.42, 1485.02), ("n", 1, 1381.42, 1384.85), ("n", 1, 1417.40, 1437.0), ("d", -1, -1176.67, -1158.10), ("d", 1, -1176.67, -1158.10), ("e", -1, -1158.10, -1139.45), ("e", 1, -1158.10, -1139.45),
             ("bar", -1, 1374.45, 1397.05), ("bar", -1, 1417.40, 1449.10), ("bar", 1, 1400.10, 1425.30), ("sw", -1, -1114.50, -1097.00), ("sw", 1, -1114.50, -1097.00), ("se", -1, -1114.50, -1100.10), ("se", 1, -1114.50, -1100.10),
             ("gym", -1, 1437.0, 1466.7), ("gym", 1, 1437.0, 1466.7), ("gym2", -1, 1466.7, 1488.05), ("gym2", 1, 1469.4, 1488.05)]
    ends = {"n": (0, 1), "d": (1,), "bar": (0, 1), "sw": (1,), "se": (1,), "gym": (0, 1), "gym2": (0, 1), "e": ()}
    for k, (ax, a0, a1, c0, c1, e, _) in GABLES.items():
        P = (lambda a, c, y: (a, y, c)) if ax == "x" else (lambda a, c, y: (c, y, a)); m, r = (c0 + c1) / 2, rise(k); o = .30 if k == "gym" else OVER; top = lambda c: e + r * (1 - abs(c - m) / (m - c0))
        for c, strips in zip((c0, c1), MEMBRANE[k]):
            q0 = a0
            for lim, mat in strips: q1 = min(lim, a1); T(mat, R(P(VALLEY.get(k, q0), c, e), P(q1, c, e), P(q1, m, e + r), P(q0, m, e + r)), WHITE, UP); q0 = q1
        D = lambda a, c: V(*P(a, c, 0))                 # plan directions
        for kk, s, q0, q1 in eaves:
            if kk != k: continue
            c = c0 if s < 0 else c1; n = D(0, s)
            T("PAINT", R(P(q0, c, e - FASCIA), P(q1, c, e - FASCIA), P(q1, c, e + .03), P(q0, c, e + .03)), OXIDE, n)
            g = c + s * .11; T("STEEL", R(P(q0, g, e - .13), P(q1, g, e - .13), P(q1, g, e + .02), P(q0, g, e + .02)), mul(OXIDE, 1.15), n); T("STEEL", R(P(q0, g, e - .13), P(q1, g, e - .13), P(q1, c, e - .17), P(q0, c, e - .17)), mul(OXIDE, .8), -UP)      # gutter
            T("STEEL", R(P(q0, g, e + .02), P(q1, g, e + .02), P(q1, c, e + .02), P(q0, c, e + .02)), mul(OXIDE, .6), UP)
            T("STUCCO", R(P(q0, c, e - FASCIA), P(q1, c, e - FASCIA), P(q1, c - s * o, e - FASCIA), P(q0, c - s * o, e - FASCIA)), SOFFIT, -UP)
        for i in ends[k]:
            a = (a0, a1)[i]; s = -1 if i == 0 else 1; n = D(s, 0); w = a - s * o
            for c in (c0, c1):
                T("PAINT", R(P(a, c, e - FASCIA), P(a, m, e + r - FASCIA), P(a, m, e + r + .05), P(a, c, e + .05)), OXIDE, n)
                T("STUCCO", R(P(a, c, e - FASCIA), P(a, m, e + r - FASCIA), P(w, m, e + r - FASCIA), P(w, c, e - FASCIA)), SOFFIT, -UP)
            if k not in ("gym", "gym2"): T("BRICK", R(P(w, c0 + o, e - FASCIA - .01), P(w, c1 - o, e - FASCIA - .01), P(w, c1 - o, top(c1 - o) - FASCIA), P(w, m, e + r - FASCIA), P(w, c0 + o, top(c0 + o) - FASCIA)), WHITE, n)
    free = {"corridor": "w", "link": "nwe", "shops": "se", "stage": "e", "n_back": "e", "annex": "nse", "annex_gap": "", "kitchen": ""}
    for k, (x0, x1, z0, z1, yn, ys, mat) in DECKS.items():
        T(mat, R((x0, yn, z0), (x1, yn, z0), (x1, ys, z1), (x0, ys, z1)), WHITE, UP)
        for s, (A, B, n) in {"n": ((x0, yn, z0), (x1, yn, z0), (0, 0, -1)), "s": ((x0, ys, z1), (x1, ys, z1), (0, 0, 1)), "w": ((x0, yn, z0), (x0, ys, z1), (-1, 0, 0)), "e": ((x1, yn, z0), (x1, ys, z1), (1, 0, 0))}.items():
            if s not in free[k]: continue
            A, B, n = V(*A), V(*B), V(*n); d = UP * FASCIA; T("PAINT", R(A - d, B - d, B + UP * .04, A + UP * .04), OXIDE, n); T("STUCCO", R(A - d, B - d, B - d - n * OVER, A - d - n * OVER), SOFFIT, -UP)
    # kitchen block: a low brick parapet with a metal coping
    x0, x1, z0, z1, y, _, _ = DECKS["kitchen"]; q = [(x0 - .02, z0), (x0 - .02, z1 + .02), (x1 + .45, z1 + .02)]
    for a, b in zip(q, q[1:]): w = Wall(a, b); w.q("PLINTH", 0, w.L, y, y + .34, -.30, OFFWHITE, True); w.b("METAL", -.02, w.L, y + .34, y + .40, -.32, .05, OXIDE, bottom=True)
    # brick upstands where a lower roof runs in under a higher eave
    for p0, p1, v0, v1 in (((1397.30, -1158.85), (1397.30, -1151.50), 73.05, 73.60), ((1385.60, -1158.85), (1397.30, -1158.85), 73.05, 73.29), ((1447.00, -1138.72), (1426.80, -1138.72), 73.05, 73.29),
                           ((1437.30, -1141.28), (1446.90, -1141.28), 73.05, 73.29), ((1432.35, -1177.40), (1437.30, -1177.40), 73.00, 73.19)): w = Wall(p0, p1); w.q("BRICK", 0, w.L, v0, v1)
    # free-standing walls above the lower roofs: gymnasium, stage house, shops, second gymnasium
    lit = lambda w, h, n, reg="GYM", sub=(0, .35, 1, 1): clerestory(w, h, n, reg, sub)
    ge = GABLES["gym"][5] - FASCIA; gr = ge + rise("gym"); zm = (-1186.90 - 1168.40) / 2
    gw, gn, gs, gea = Wall((1437.30, -1186.60), (1437.30, -1168.70)), Wall((1466.40, -1186.60), (1437.30, -1186.60)), Wall((1437.30, -1168.70), (1466.40, -1168.70)), Wall((1466.40, -1168.70), (1466.40, -1186.60))
    H = [(u, u + 2.8, 74.36, 75.18) for u in (4.5, 7.7, 10.9, 14.1)]                    # clear of the front wing's roof, which climbs this wall
    gw.skin("BRICK", 0, gw.L, 72.9, ge, H); [lit(gw, h, 3, sub=(.05 + .17 * i, .1, .25 + .17 * i, .9)) for i, h in enumerate(H)]
    sl = rise("gym") / 9.25
    for w in (gw, gea): T("BRICK", R(w.p(0, ge - .01), w.p(w.L, ge - .01), w.p(w.L, ge + .3 * sl), w.p(w.L / 2, gr), w.p(0, ge + .3 * sl)), WHITE, w.n)
    gea.q("BRICK", 0, gea.L, 73.2, ge)
    for w, lo in ((gn, 74.68), (gs, 74.52)):
        H = [(.9 + i * 4.62, 5.0 + i * 4.62, lo + .14, ge - .05) for i in range(6)]; w.skin("BRICK", 0, w.L, lo - .3, ge, H); [lit(w, h, 4, sub=(.02 + .12 * i, .5, .36 + .12 * i, .8)) for i, h in enumerate(H)]
    w = Wall((1437.30, -1168.75), (1437.30, -1151.10)); w.q("BRICK", 0, w.L, 72.9, 74.5); w.b("PAINT", 0, w.L, 74.30, 74.60, 0, .08, OXIDE, bottom=True)
    w = Wall((1468.35, -1151.10), (1437.30, -1151.10)); H = [(1.2 + i * 5.0, 5.4 + i * 5.0, 74.52, 74.84) for i in range(6)]; w.skin("BRICK", 0, w.L, 74.2, 74.95, H); [lit(w, h, 4, "CLASS2", (.1, .7, .6, .9)) for h in H]; w.b("PAINT", -.5, w.L, 74.88, 75.09, 0, .25, OXIDE, bottom=True)
    w = Wall((1437.30, -1151.10), (1437.30, -1141.28)); T("BRICK", R(w.p(0, 72.9), w.p(w.L, 72.9), w.p(w.L, 73.5), w.p(0, 74.95)), WHITE, w.n); T("PAINT", R(w.p(0, 74.73, .05), w.p(w.L + .7, 73.32, .05), w.p(w.L + .7, 73.64, .05), w.p(0, 75.08, .05)), OXIDE, w.n)
    w = Wall((1487.30, -1169.60), (1466.70, -1169.60)); w.q("DECK", 0, w.L, 73.1, 74.60, 0, CREAM)
    w = Wall((1466.70, -1168.40), (1466.70, -1154.70)); w.q("DECK", 0, w.L, 74.2, 74.60, 0, CREAM); e2 = 74.90 - FASCIA
    for w in (w, Wall((1487.30, -1154.70), (1487.30, -1169.60))): T("DECK", R(w.p(0, e2 - .01), w.p(w.L, e2 - .01), w.p(w.L, e2 + .08), w.p(w.L / 2, e2 + 1.05), w.p(0, e2 + .08)), CREAM, w.n)
    w = W["c_east"]; z = w.L - 3.6; T("BRICK", R(w.p(0, 73.27), w.p(z, 73.27), w.p(z, 74.72), w.p(.02, 73.39)), WHITE, w.n); w.q("BRICK", z, w.L, 73.27, 74.06)
    roof_plant()


def clerestory(w, h, n, reg, sub):
    """High strip of aluminium lights with the lit hall behind."""
    u0, u1, v0, v1 = h; w.reveal("BRICK", h, .12, head=False); t = .045
    for a, b in ((v0, v0 + t), (v1 - t, v1)): w.b("METAL", u0, u1, a, b, -.11, -.03, ALU, ends=False, top=a == v0, bottom=a != v0)
    for i in range(1, n): u = u0 + (u1 - u0) * i / n; w.b("METAL", u - .025, u + .025, v0 + t, v1 - t, -.11, -.03, ALU, top=False)
    glass(w.r(u0, u1, v0 + t, v1 - t, -.08), w.n); S(reg, w.r(u0 - .3, u1 + .3, v0 - .15, v1 + .15, -.75), sub=sub)


# Pixel -> world for the three close-up ortho exports the roof plant was read from (1800 x 1300 px each): x0, dx, z0, dz
CROPS = {"front": (1378.76, .03690, -1231.70, .05248), "gym": (1425.65, .03907, -1199.80, .05557), "south": (1370.95, .04558, -1161.90, .06483)}
SKYLIGHTS = {"front": [(356, 775), (610, 776), (866, 773), (1120, 776), (1380, 776), (1645, 776)], "gym": [(586, 160), (830, 160), (1073, 160), (1310, 160), (1276, 323), (1438, 431), (552, 385), (803, 385), (455, 636), (447, 796)],
             "south": [(305, 511), (725, 516), (353, 621), (353, 772), (245, 912), (702, 203), (698, 327), (1472, 427), (1484, 568), (1483, 707), (1527, 834)]}
VENTS = {"front": [(360, 803), (707, 803), (1150, 803), (1190, 990)], "gym": [(755, 186), (1172, 188), (1424, 235), (488, 382), (867, 427), (485, 610), (662, 610), (838, 610), (345, 767), (478, 790), (650, 806), (825, 806), (393, 852), (600, 852), (705, 852), (910, 852),
         (1128, 476), (1183, 476), (1310, 476), (1434, 476)], "south": [(312, 537), (349, 952), (1585, 460), (1510, 577), (1656, 592), (1548, 740), (1535, 795), (1650, 843), (1650, 920), (719, 173), (615, 124), (1360, 413)]}
TILE_VENTS = {"front": [(910, 958)], "south": [(383, 637), (383, 712), (383, 740), (383, 769), (383, 863), (383, 882), (1449, 655), (1449, 720), (1449, 740), (1449, 798), (1449, 816), (1465, 642), (905, 513), (1305, 519), (1318, 582)]}


def on_roof(crop, px, py):
    x0, dx, z0, dz = CROPS[crop]; x, z = x0 + px * dx, z0 + py * dz; y = roof_y(x, z); assert y > 0, f"{crop} ({px}, {py}) is not over the building"; return V(x, y, z)


def roof_plant():
    for k, L in SKYLIGHTS.items():
        for p in L:
            c = on_roof(k, *p); box("METAL", c + UP * .06, (1.02, .34, 1.02), GALV, skip="bt"); Q = [c + V(a * .51, .23, b * .51) for a, b in ((-1, 1), (1, 1), (1, -1), (-1, -1))]; A = c + UP * .42
            emit("MT_TrimMetal", Q + [A], [(.1 * i, 1 - (SHEETS["MT_TrimMetal"][1]["PAINT"][0] + 40) / N) for i in range(5)], OFFWHITE, [(i, (i + 1) % 4, 4) for i in range(4)], True)
    for k, L in VENTS.items():
        for p in L: c = on_roof(k, *p); tube("METAL", c - UP * .1, c + UP * .42, .17, .17, 5, GALV); tube("METAL", c + UP * .40, c + UP * .62, .34, 0, 6, GALV)
    for k, L in TILE_VENTS.items():
        for p in L: c = on_roof(k, *p); box("PAINT", c + UP * .22, (.62, .64, .62), TCOTTA)
    for k, px, py, size in (("gym", 1478, 265, (2.35, 1.15, 1.5)), ("gym", 950, 578, (1.35, .95, 1.1)), ("south", 681, 457, (1.9, .95, 1.1))):
        c = on_roof(k, px, py) + UP * .12; sx, h, sz = size; box("METAL", c + UP * (h / 2 - .12), (sx, h + .1, sz), OFFWHITE); mark("PROP", c + UP * h / 2, None, size)
        S("VENT", [c + V(a * sx * .42, b, sz / 2 + .006) for a, b in ((-1, .2), (1, .2), (1, h * .85), (-1, h * .85))]); tube("METAL", c + UP * (h - .07), c + UP * (h + .05), .34, .34, 8, GREYST, True)
    # boiler stack: square brick shaft with the tall galvanised flue of the photograph; a second, shorter stack over the front wing
    for (k, px, py), s, h, fl in ((("south", 597, 708), 1.15, 1.55, 3.3), (("front", 882, 930), .95, 1.0, 0)):
        c = on_roof(k, px, py); y0 = c[1] - .3; box("BRICK", (c[0], y0 + (h + .3) / 2, c[2]), (s, h + .3, s), WHITE, skip="bt"); box("PLINTH", c + UP * (h + .06), (s + .14, .12, s + .14), OFFWHITE, skip=""); mark("PROP", c + UP * h / 2, None, (s, h, s))
        if fl: box("METAL", c + UP * (h + .12 + fl / 2), (.62, fl, .62), GALV); [box("METAL", c + UP * (h + .12 + v), (.68, .07, .68), GALV, skip="") for v in (1.1, 2.2, fl - .05)]
    c = on_roof("south", 545, 515); tube("METAL", c, c + V(0, 1.0, 0), .05, .05, 5, GALV); tube("PAINT", c + V(0, .95, 0), c + V(.16, 1.12, .22), .10, .78, 10, OFFWHITE, True)                 # satellite dish
    for a, b in (((375, 125), (455, 70)), ((510, 100), (535, 160)), ((420, 80), (420, 125))): p, q = (on_roof("south", *t) + UP * .28 for t in (a, b)); tube("METAL", p, q, .06, .06, 5, GALV)           # kitchen pipework


# ------------------------------------------------------------------------------------------------ windows, doors, rooms
def frame(w, u0, u1, v0, v1, upright, col=ALU, d0=-.13, d1=-.035, hide=""):
    """Aluminium bar. hide: faces that lie against the brick (l r t b) and are left out."""
    w.q("METAL", u0, u1, v0, v1, d1, col)
    for k, pts, o in ((("l", [(u0, v0), (u0, v1)], -w.u), ("r", [(u1, v0), (u1, v1)], w.u)) if upright else (("t", [(u0, v1), (u1, v1)], UP), ("b", [(u0, v0), (u1, v0)], -UP))):
        if k not in hide: (a, b), (c, d) = pts; T("METAL", [w.p(a, b, d0), w.p(c, d, d0), w.p(c, d, d1), w.p(a, b, d1)], mul(col, .9), o, None if upright else w.u)


def ribbon(w, h, mid, n=4, seed=0):
    """The school's window: a row of aluminium lights under a band of glass block, on a concrete sill."""
    u0, u1, v0, v1 = h; t = .055; w.reveal("BRICK", h, .13, sill=False, head=False)
    w.b("PLINTH", u0 - .06, u1 + .06, v0 - .10, v0 + .015, -.13, .05, OFFWHITE, ends=False, bottom=True)
    for a, b, k in ((v0 + .015, v0 + t + .015, "b"), (mid - .045, mid + .045, ""), (v1 - t, v1, "t")): frame(w, u0, u1, a, b, False, hide=k)
    for i in range(n + 1): u = u0 + (u1 - u0) * i / n; frame(w, max(u0, u - .032), min(u1, u + .032), v0 + t, mid - .045, True, hide="l" if i == 0 else "r" if i == n else "")
    m = (u0 + u1) / 2
    for a, b, k in ((u0, u0 + .05, "l"), (m - .035, m + .035, ""), (u1 - .05, u1, "r")): frame(w, a, b, mid + .045, v1 - t, True, hide=k)
    for a, b in ((u0 + .05, m - .035), (m + .035, u1 - .05)): S("BLOCK", w.r(a, b, mid + .045, v1 - t, -.085), sub=(0, 0, min(1.0, (b - a) / (2 * (v1 - mid - .1))), 1))
    glass(w.r(u0, u1, v0 + t, mid - .045, -.09), w.n)
    for i in range(n):                                  # roller shades, drawn to different heights
        q = (seed * 7 + i * 5) % 11; a, b = (u0 + (u1 - u0) * j / n for j in (i, i + 1)); drop = {0: 1.0, 4: .45, 7: .3}.get(q)
        if drop: S(f"SHADE{q % 2}", w.r(a + .03, b - .03, mid - .05 - (mid - v0 - .1) * drop, mid - .05, -.125), sub=(0, 1 - drop, 1, 1))


def room(w, u0, u1, f, depth, k, ceil, desks=True):
    """A lit classroom behind a pair of window groups. The floor clears the terrain the game draws inside the walls."""
    f = max([f] + [dem(*w.xz(u, d)) + .06 for u in np.linspace(u0, u1, 5) for d in (-.2, -depth / 2, -depth)]); z = -depth; d0 = -.14; m = (u0 + u1) / 2
    for i, (a, b) in enumerate(((u0, m), (m, u1))):
        reg = "LIBRARY" if k % 9 == 7 else f"CLASS{(k + 2 * i) % 4}"; kk = min(1.0, (b - a) / (2.9 * 1024 / 384)); o = (1 - kk) * ((k * 3 + i) % 4) / 3; S(reg, w.r(a, b, f, f + 2.9, z), sub=(o, 0, o + kk, 1))
    flat = lambda nm, v, out: T(nm, [w.p(u0, v, d0), w.p(u1, v, d0), w.p(u1, v, z), w.p(u0, v, z)], WHITE, out, w.u)
    flat("FLOOR", f, UP); flat("CEIL", ceil, -UP)
    for u, o in ((u0, w.u), (u1, -w.u)): T("PLASTER", [w.p(u, f, d0), w.p(u, f, z), w.p(u, ceil, z), w.p(u, ceil, d0)], (srgb(206, 222, 214), srgb(236, 224, 196), srgb(206, 216, 232))[k % 3], o)
    for d in (-1.9, -4.4): E("white", [w.p(u0 + 1, ceil - .03, d), w.p(u1 - 1, ceil - .03, d), w.p(u1 - 1, ceil - .03, d - .28), w.p(u0 + 1, ceil - .03, d - .28)], -UP)
    if desks:
        for i in range(2):
            u = u0 + (u1 - u0) * (i + .5 + .2 * ((k + i) % 3 - 1)) / 2; c = w.p(u, f, -1.55 - .5 * ((k + i) % 2)); R = np.c_[w.u, UP, w.n]; box("PAINT", c + UP * .73, (1.5, .05, .62), MAPLE, R=R, skip="bn" if w.n[2] > 0 else "b")
            for s in (-1, 1): T("STEEL", [c + w.u * s * .62 + w.n * .22 + UP * y + w.u * a for a, y in ((-.03, 0), (.03, 0), (.03, .71), (-.03, .71))], STEEL, w.n); T("PAINT", [c + w.u * (s * .38 + a) - w.n * .55 + UP * y for a, y in ((-.2, .45), (.2, .45), (.2, .84), (-.2, .84))], (BLUE, TEAL, RED)[(k + i) % 3], w.n)


def entry(w, u0, u1, f, leaves=2, head=2.55, depth=2.6, hall=True, stoop=True):
    """Aluminium doors with a transom, a lit passage behind them, and steps down to the real grade."""
    h = (u0, u1, f, f + head); t = .06; w.reveal("BRICK", h, .16, sill=False); d = -.12; fr = lambda a, b, c, e, up: frame(w, a, b, c, e, up, ALU, -.16, -.05)
    fr(u0, u1, f + head - t, f + head, False); fr(u0, u1, f + 2.08, f + 2.16, False); [fr(a, b, f, f + head - t, True) for a, b in ((u0, u0 + t), (u1 - t, u1))]; glass(w.r(u0 + t, u1 - t, f + 2.16, f + head - t, d), w.n)
    p = (u1 - u0 - 2 * t) / leaves
    for i in range(leaves):
        a = u0 + t + i * p; b = a + p; w.skin("PAINT", a + .012, b - .012, f + .02, f + 2.07, [(a + .13, b - .13, f + .95, f + 1.94)], -.07, OXIDE); glass(w.r(a + .13, b - .13, f + .95, f + 1.94, -.09), w.n)
        w.b("METAL", a + .10, b - .10, f + .86, f + .91, -.07, -.015, CHROME, bottom=True)
    if hall:
        S("HALL", w.r(u0 - .2, u1 + .2, f, f + head, -depth), sub=(.3, 0, .3 + (u1 - u0 + .4) / (head * 3.2), 1)); T("FLOOR", [w.p(u0 - .2, f, -.16), w.p(u1 + .2, f, -.16), w.p(u1 + .2, f, -depth), w.p(u0 - .2, f, -depth)], WHITE, UP); [T("PLASTER", [w.p(u, f, -.16), w.p(u, f, -depth), w.p(u, f + head, -depth), w.p(u, f + head, -.16)], CREAM, o) for u, o in ((u0 - .2, w.u), (u1 + .2, -w.u))]; E("warm", [w.p(a, f + head - .02, b) for a, b in ((u0 + .2, -.8), (u1 - .2, -.8), (u1 - .2, -1.1), (u0 + .2, -1.1))], -UP); m = (u0 + u1) / 2; S("EXIT", w.r(m - .19, m + .19, f + 2.24, f + 2.43, -1.5))
    if stoop: steps(w, u0 - .35, u1 + .35, f - .02, 1.5)


def steps(w, u0, u1, top, landing, tread=.32, riser=.16, rails=True):
    """Concrete landing and a flight that finds the ground by itself."""
    m = (u0 + u1) / 2; n = 0
    while n < 14 and top - (n + 1) * riser > dem(*w.xz(m, landing + n * tread)) + .02: n += 1
    end = landing + n * tread; lo = min(dem(*w.xz(u, d)) for u in (u0, u1) for d in (0, end)) - .45
    T("CONC", [w.p(u0, top, 0), w.p(u1, top, 0), w.p(u1, top, landing), w.p(u0, top, landing)], WHITE, UP)
    for i in range(n + 1):
        v1, d = top - i * riser, landing + i * tread; v0 = v1 - riser if i < n else lo; w.q("PLINTH", u0, u1, v0, v1, d, OFFWHITE)
        if i < n: T("PLINTH", [w.p(u0, v0, d), w.p(u1, v0, d), w.p(u1, v0, d + tread), w.p(u0, v0, d + tread)], mul(WHITE, 1.25), UP, w.u)
    for u, o in ((u0, -w.u), (u1, w.u)):                # sides follow the flight
        T("PLINTH", [w.p(u, lo, 0), w.p(u, lo, landing), w.p(u, top, landing), w.p(u, top, 0)], WHITE, o)
        for i in range(n): d = landing + i * tread; T("PLINTH", [w.p(u, lo, d), w.p(u, lo, d + tread), w.p(u, top - (i + 1) * riser, d + tread), w.p(u, top - (i + 1) * riser, d)], WHITE, o)
        if rails and n > 2:
            s = .06 if o @ w.u < 0 else -.06; A, B = w.p(u + s, top, landing - .1), w.p(u + s, top - n * riser, end - .1); tube("METAL", A + UP * .9, B + UP * .9, .022, .022, 5, GREYST); [tube("METAL", q, q + UP * .9, .022, .022, 5, GREYST) for q in (A, B)]
            tube("METAL", w.p(u + s, top + .9, .08), A + UP * .9, .022, .022, 5, GREYST)
    a, b = w.p(m, top, 0), w.p(m, top, landing); mark("FLOOR", (a + b) / 2 - UP * .2, np.c_[w.u, UP, w.n], (u1 - u0, .4, landing))
    if n: slope_slab(b, w.p(m, top - (n + .4) * riser, end + .4 * tread), u1 - u0)
    return end


def skirt(w, lo, cuts=()):
    """Concrete foundation: buried 1.2 m below the lowest grade, its visible edge following the ground."""
    T("PLINTH", w.r(0, w.L, Y_SKIRT, lo + .01, -.004), mul(WHITE, .85), w.n); n = max(1, round(w.L / 9)); g = lambda u: dem(*w.xz(u)) + .16; us = sorted({w.L * i / n for i in range(n + 1)} | {c for q in cuts for c in q}); d = .03
    for a, b in zip(us, us[1:]):
        if any(q[0] - .01 <= a and b <= q[1] + .01 for q in cuts): continue
        T("PLINTH", [w.p(a, lo - .5, d), w.p(b, lo - .5, d), w.p(b, g(b), d), w.p(a, g(a), d)], WHITE, w.n); T("PLINTH", [w.p(a, g(a), d), w.p(b, g(b), d), w.p(b, g(b), 0), w.p(a, g(a), 0)], mul(WHITE, 1.2), UP, w.u)


def wall(name, f, top, groups=(), doors=(), depth=6.4, k0=0, sill=1.0, mid=2.0, head=3.38, n=4, pair=2, extra=(), mat="BRICK", col=WHITE, desks=True):
    """One outside wall: brick with real openings, its windows and rooms, doors, foundation and collider."""
    w = W[name]; lo = min(dem(*w.xz(w.L * t)) for t in np.linspace(0, 1, 13)) - .25; H = [(a, b, f + sill, f + head) for a, b in groups]; D = [(a, b, f, f + 2.55) for a, b in doors]
    w.skin(mat, 0, w.L, lo, top, H + D + list(extra), col=col); skirt(w, lo, [d[:2] for d in D])
    for i, h in enumerate(H): ribbon(w, h, f + mid, n, k0 * 3 + i)
    for i in range(0, len(H), pair): q = H[i:i + pair]; room(w, q[0][0] - .5, q[-1][1] + .5, f, depth, k0 + i // pair, f + head + .05, desks)
    for d in D: entry(w, d[0], d[1], f, 2 if d[1] - d[0] > 1.5 else 1)
    return w


def build_walls():
    global OBJ
    OBJ = "MtTabor_Building"
    TN, TS, TL = EAVE_N - FASCIA, EAVE_S - FASCIA, Y_LINK - FASCIA
    # --- SE Ash Street front
    w = W["n_front"]; e0, e1 = along(w, ENTRY[0], ENTRY[1])
    wall("n_front", FN, TN, bays(w, 1482.9, 1411.6, 12) + bays(w, 1400.0, 1383.2, 3), k0=0, sill=1.05, mid=2.10, head=3.70, extra=[(e0, e1, FN, FN + 3.25)])
    w.b("SOLDIER", 0, e0 - .2, FN + 3.74, FN + 3.94, 0, .012, ends=False, top=False); w.b("SOLDIER", e1 + .2, w.L, FN + 3.74, FN + 3.94, 0, .012, ends=False, top=False)
    w = W["n_west"]; wall("n_west", FN, TN); [w.b("SOLDIER", 0, w.L, v, v + .2, 0, .02, ends=False, bottom=True) for v in (FN + .85, FN + 3.74)]
    wall("notch", FN, TN, doors=[along(W["notch"], 1383.2, 1385.1)]); wall("n_east", FN, TN); wall("annex_north", FS, 73.13, doors=[along(W["annex_north"], 1486.0, 1487.9)])
    # --- west side: classrooms over the car court, kitchen, and the gable with its own door
    w = W["d_west"]; wall("d_west", FS, TS, bays(w, -1176.2, -1160.0, 3), k0=8, pair=3); wall("jog", FS, TS)
    wall("k_west", FS, 73.49); w = W["k_south"]; a, b = along(w, 1388.0, 1391.2); wall("k_south", FS, 73.49, doors=[along(w, 1393.6, 1394.7)], extra=[(a, b, FS + 1.5, FS + 2.7)]); w.reveal("BRICK", (a, b, FS + 1.5, FS + 2.7), .10); w.q("LOUVER", a, b, FS + 1.5, FS + 2.7, -.10, GALV)
    wall("e_west", FS, TS, bays(W["e_west"], -1150.4, -1140.6, 2), k0=11); wall("bar_north", FS, TS, bays(W["bar_north"], 1396.6, 1379.0, 3), k0=12, pair=3)
    w = W["sw_west"]; wall("sw_west", FS, TS, bays(w, -1116.6, -1099.0, 3), doors=[along(w, -1128.4, -1126.5)], k0=14, pair=3); entry_hood(w, *along(w, -1129.2, -1125.7), FS + 2.72)
    wall("sw_south", FS, TS); w = W["sw_south"]; [w.b("SOLDIER", 0, w.L, v, v + .2, 0, .02, ends=False, bottom=True) for v in (FS + .8, FS + 3.45)]
    wall("sw_east", FS, TS, bays(W["sw_east"], -1099.0, -1114.0, 3), k0=16, pair=3)
    # --- the south court of the photograph
    wall("bar_south", FS, TS, bays(W["bar_south"], 1400.7, 1425.0, 4), k0=18)
    w = W["se_west"]; wall("se_west", FS, TS, bays(w, -1114.2, -1106.0, 1), doors=[along(w, -1104.4, -1102.5)], k0=21, pair=1); wall("se_south", FS, TS); w = W["se_south"]; [w.b("SOLDIER", 0, w.L, v, v + .2, 0, .02, ends=False, bottom=True) for v in (FS + .8, FS + 3.45)]
    # --- playground side
    w = W["se_east"]; wall("se_east", FS, TS, bays(w, -1102.2, -1124.0, 4) + bays(w, -1129.4, -1137.6, 1), doors=[along(w, -1125.6, -1127.9)], k0=22); wall("c_jog_n", FS, TS); wall("c_jog_e", FS, TL)
    w = W["c_south"]; wall("c_south", FS, 73.28, bays(w, 1448.2, 1465.0, 3), doors=[along(w, 1466.0, 1467.8)], k0=26, pair=3); wall("c_east", FS, 73.28); w.b("SOLDIER", 0, w.L, FS + 3.42, FS + 3.62, 0, .012, ends=False, top=False)
    w = W["gym2_south"]; wall("gym2_south", FS, 74.58, mat="CMU", col=CREAM); w.b("PAINT", 0, w.L, FS + 3.2, FS + 3.5, 0, .012, TEAL, ends=False, top=False)
    w = W["gym2_east"]; wall("gym2_east", FS, 74.58, mat="CMU", col=CREAM); w.b("PAINT", 0, w.L, FS + 3.2, FS + 3.5, 0, .012, TEAL, ends=False, top=False)
    wall("annex_south", FS, 72.98); wall("annex_east", FS, 72.98); w = W["annex_east"]; T("BRICK", [w.p(0, 72.97), w.p(w.L, 72.97), w.p(w.L, 73.13), w.p(0, 72.99)], WHITE, w.n)
    # --- courtyard: classrooms to the west and north, glazed corridor to the east
    wall("ct_west", FS, TS, bays(W["ct_west"], -1140.2, -1175.9, 6), k0=28); wall("ct_north", FS, EAVE_N - FASCIA, bays(W["ct_north"], 1418.0, 1431.2, 2), k0=33)
    wall("ct_link", FS, TL); wall("ct_link_w", FS, TL); wall("ct_south", FS, TS, bays(W["ct_south"], 1425.6, 1418.2, 1), k0=34, pair=1); corridor()


def entry_hood(w, u0, u1, v):
    """Small flat concrete hood over a side door."""
    w.b("PLINTH", u0, u1, v, v + .18, 0, 1.25, OFFWHITE, bottom=True); w.b("PAINT", u0 - .02, u1 + .02, v + .14, v + .22, 0, 1.28, OXIDE)


def corridor():
    """The courtyard's glazed hallway: full-height aluminium lights, lockers and doors along the far side."""
    w = W["ct_east"]; f, top = FS, Y_LINK - FASCIA; lo = min(dem(*w.xz(u)) for u in (0, w.L / 2, w.L)) - .25; a0, a1 = .9, w.L - .9; n = 8; p = (a1 - a0) / n; v0, v1 = f + .42, f + 3.02; DP = 4.55
    w.skin("BRICK", 0, w.L, lo, top, [(a0, a1, v0, v1)]); skirt(w, lo); w.reveal("BRICK", (a0, a1, v0, v1), .13, sill=False); w.b("PLINTH", a0, a1, v0 - .09, v0 + .02, -.13, .05, OFFWHITE, ends=False, bottom=True)
    for a, b in ((v0 + .02, v0 + .08), (f + 2.14, f + 2.22), (v1 - .06, v1)): frame(w, a0, a1, a, b, False)
    for i in range(3 * n + 1): u = a0 + (a1 - a0) * i / (3 * n); r = .055 if i % 3 == 0 else .028; frame(w, max(a0, u - r), min(a1, u + r), v0 + .08, v1 - .06, True)
    for i in range(n): glass(w.r(a0 + i * p, a0 + (i + 1) * p, v0 + .08, v1 - .06, -.09), w.n); S("HALL", w.r(a0 + i * p - .1 * (i == 0), a0 + (i + 1) * p, f, f + 2.72, -DP), sub=(.02 + .09 * (i % 5), 0, .02 + .09 * (i % 5) + .5, 1)); E("white", [w.p(a0 + i * p + e, f + 3.0, d) for e, d in ((.9, -2.1), (2.6, -2.1), (2.6, -2.4), (.9, -2.4))], -UP)
    w.q("PLASTER", a0 - .1, a1, f + 2.72, f + 3.06, -DP); T("FLOOR", [w.p(u, f, d) for u, d in ((.1, -.14), (w.L - .1, -.14), (w.L - .1, -DP), (.1, -DP))], WHITE, UP); T("CEIL", [w.p(u, f + 3.04, d) for u, d in ((.1, -.14), (w.L - .1, -.14), (w.L - .1, -DP), (.1, -DP))], WHITE, -UP)
    for u, o in ((a0 - .1, w.u), (a1 + .1, -w.u)): T("PLASTER", [w.p(u, f, -.14), w.p(u, f, -DP), w.p(u, f + 3.04, -DP), w.p(u, f + 3.04, -.14)], WHITE, o)


# ------------------------------------------------------------------------------------------------ main entrance
ENTRY = (1403.20, 1409.40)                              # x of the glazed opening; the walk in the ortho arrives at 1405.0 .. 1408.3
CANOPY = (1400.50, 1410.00, -1203.40)                   # pale edges in the ortho: west end, east end, front
LOBBY = (1400.60, 1411.00, 8.6)
STAIR = (1404.60, 1408.60, -1215.90)                    # the broad steps, and where they leave the sidewalk


def _arc(cx, cy, r0, r1, n, a0=-90, a1=90, kx=1.0):
    a = [math.radians(a0 + (a1 - a0) * i / n) for i in range(n + 1)]; P = lambda r, t: (cx + kx * r * math.cos(t), cy + r * math.sin(t))
    return [[P(r0, s), P(r1, s), P(r1, t), P(r0, t)] for s, t in zip(a, a[1:])]


_mir = lambda p, w: [(w - x, y) for x, y in reversed(p)]
_box = lambda a, b, c, d: [(a, b), (c, b), (c, d), (a, d)]
_legA, _armM, _stem = [(0, 0), (.24, 0), (.45, .70), (.45, 1), (.32, 1)], [(.22, .55), (.42, .05), (.49, .05), (.49, .42), (.22, 1)], _box(0, 0, .22, 1)
LETTERS = {                                             # convex pieces in units of cap height, and the advance width
    "M": ([_stem, _box(.76, 0, .98, 1), _armM, _mir(_armM, .98)], .98), "T": ([_box(0, .78, .78, 1), _box(.28, 0, .50, .78)], .78), ".": ([_box(0, 0, .22, .22)], .22),
    "A": ([_legA, _mir(_legA, .90), [(.294, .18), (.606, .18), (.552, .36), (.348, .36)]], .90), "I": ([_stem], .22), "L": ([_stem, _box(.22, 0, .64, .21)], .64), "H": ([_stem, _box(.56, 0, .78, 1), _box(.22, .40, .56, .61)], .78),
    "B": ([_stem, _box(.22, .81, .42, 1), _box(.22, .42, .46, .59), _box(.22, 0, .46, .19), *_arc(.42, .73, .08, .27, 4), *_arc(.46, .295, .105, .295, 5)], .755),
    "O": ([*_arc(.43, .57, .21, .43, 6, 0, 180), *_arc(.43, .43, .21, .43, 6, 180, 360), _box(0, .43, .22, .57), _box(.64, .43, .86, .57)], .86), "E": ([_stem, _box(.22, .80, .68, 1), _box(.22, .41, .60, .60), _box(.22, 0, .68, .20)], .68),
    "R": ([_stem, _box(.22, .80, .44, 1), _box(.22, .42, .44, .62), *_arc(.44, .71, .09, .29, 5), [(.34, .42), (.60, 0), (.86, 0), (.60, .46), (.36, .46)]], .86), "D": ([_stem, _box(.22, .79, .38, 1), _box(.22, 0, .38, .21), *_arc(.38, .50, .29, .50, 7, kx=.94)], .85),
    "S": ([*_arc(.345, .695, .085, .305, 7, 25, 270, 1.13), *_arc(.345, .305, .085, .305, 7, -155, 90, 1.13)], .69), "C": ([*_arc(.43, .57, .21, .43, 5, 28, 180), *_arc(.43, .43, .21, .43, 5, 180, 332), _box(0, .43, .22, .57)], .82)}


def letter(ch, w, u0, v0, h, d0, d1, face, side, back=False):
    """Extruded letter. face: swatch of the lit face; side: paint of the metal returns."""
    P = LETTERS[ch][0]; inside = lambda x, y, p: all((c - a) * (y - b) - (d - b) * (x - a) > 0 for (a, b), (c, d) in zip(p, p[1:] + p[:1]))
    for i, p in enumerate(P):
        E(face, [w.p(u0 + x * h, v0 + y * h, d1) for x, y in p], w.n)
        if back: T("PAINT", [w.p(u0 + x * h, v0 + y * h, d0) for x, y in p], side, -w.n)
        for (a, b), (c, d) in zip(p, p[1:] + p[:1]):
            L = math.hypot(c - a, d - b); nx, ny = (d - b) / L, (a - c) / L; mx, my = (a + c) / 2 + nx * .006, (b + d) / 2 + ny * .006
            if any(inside(mx, my, q) for j, q in enumerate(P) if j != i): continue
            T("PAINT", [w.p(u0 + a * h, v0 + b * h, d0), w.p(u0 + c * h, v0 + d * h, d0), w.p(u0 + c * h, v0 + d * h, d1), w.p(u0 + a * h, v0 + b * h, d1)], side, w.u * nx + UP * ny)


def build_entrance():
    global OBJ
    OBJ = "MtTabor_Building"
    w = W["n_front"]; f = FN; e0, e1 = along(w, *ENTRY); top = f + 3.25; c0, c1 = along(w, *CANOPY[:2]); cp = -1200.85 - CANOPY[2]; X = lambda x: along(w, x)[0]
    w.reveal("BRICK", (e0, e1, f, top), .30, sill=False); fr = lambda a, b, lo, hi, up: frame(w, a, b, lo, hi, up, ALU, -.30, -.17); d = -.235
    st = [e0, e0 + 1.14, e0 + 3.10, e0 + 5.06, e1]; rail = f + 2.18                                       # sidelight, two pairs of doors, sidelight; the western pair stands open
    fr(e0, e1, top - .08, top, False); fr(e0, e1, rail - .05, rail + .07, False); glass(w.r(e0 + .05, e1 - .05, rail + .07, top - .08, d), w.n); [fr(max(e0, u - .05), min(e1, u + .05), f, top - .08, True) for u in st]
    for a, b in ((st[0], st[1]), (st[3], st[4])): w.b("METAL", a + .05, b - .05, f, f + .34, -.28, -.19, ALU, ends=False); glass(w.r(a + .05, b - .05, f + .34, rail - .05, d), w.n)
    for k in (1, 2):
        a, b = st[k] + .05, st[k + 1] - .05; m = (a + b) / 2
        for s, (p, q) in ((1, (a, m)), (-1, (b, m))):
            hinge = w.xz(p, d); far = w.xz(q, d) if k == 1 else w.xz(p + s * .09, d - (b - a) / 2); dw = Wall(hinge, far) if s > 0 else Wall(far, hinge); L = dw.L; h = (.10, L - .10, f + .26, rail - .17)
            for back in (False, True): dw.skin("PAINT", 0, L, f + .02, rail - .05, [h], -.022 if back else .022, OXIDE, back)
            glass(dw.r(*h, 0), dw.n); x = L - .16 if s > 0 else .16; [dw.b("METAL", x - .02, x + .02, f + .85, f + 1.35, *q2, CHROME, bottom=True) for q2 in ((.022, .07),)]
    S("NOTICE", w.r(st[0] + .32, st[0] + .76, f + 1.15, f + 1.755, d + .012)); S("NUMBER", w.r(X(1402.9), X(1401.98), f + 2.12, f + 2.58, .02))
    # --- flat cantilevered canopy, lit from its soffit, with the name standing on the front edge
    v = top + .02; w.b("PLINTH", c0, c1, v, v + .24, 0, cp, OFFWHITE, bottom=False); T("STUCCO", [w.p(a, v, b) for a, b in ((c0, 0), (c1, 0), (c1, cp), (c0, cp))], SOFFIT, -UP)
    w.b("PAINT", c0 - .025, c1 + .025, v + .17, v + .29, 0, cp + .03, OXIDE, bottom=True)
    for u in np.linspace(c0 + 1.0, c1 - 1.0, 5): E("warm", [w.p(u + .15 * math.cos(t), v - .006, cp * .55 + .15 * math.sin(t)) for t in np.arange(6) * math.pi / 3], -UP)
    text = "MT. TABOR MIDDLE SCHOOL"; h = .40; adv = lambda c: .20 if c == " " else LETTERS[c][1] * h + .055; tot = sum(map(adv, text)) - .055; u = (c0 + c1) / 2 - tot / 2; assert tot < c1 - c0 - .3, tot
    w.b("METAL", u - .05, u + tot + .05, v + .29, v + .33, cp - .15, cp - .04, GREYST)
    for ch in text:
        if ch != " ": letter(ch, w, u, v + .33, h, cp - .14, cp - .05, "warm", GREYST, back=True)
        u += adv(ch)
    S("PLAQUE", w.r(X(1402.9), X(1400.9), f + 1.35, f + 1.35 + 2.0 * 224 / 768, .035)); w.b("METAL", X(1402.9) - .03, X(1400.9) + .03, f + 1.32, f + 1.38 + 2.0 * 224 / 768, 0, .03, GREYST, bottom=True)
    lobby(w, f, e0, e1, top)


def lobby(w, f, e0, e1, top):
    """Front hall: terrazzo-pale tile, lockers, trophy case, office counter, mural band."""
    global OBJ
    OBJ = "MtTabor_Interior"
    a, b = along(w, LOBBY[0], LOBBY[1]); z = -LOBBY[2]; c = f + 3.32; R = np.c_[w.u, UP, w.n]; bw = Wall(w.xz(a, z), w.xz(b, z))
    for nm, v, o in (("FLOOR", f, UP), ("CEIL", c, -UP)): T(nm, [w.p(a, v, 0), w.p(b, v, 0), w.p(b, v, z), w.p(a, v, z)], WHITE, o, w.u)
    w.skin("PLASTER", a, b, f, c, [(e0, e1, f - .1, top)], -.305, CREAM, True); k = (b - a) / 2
    for i in range(2): S("HALL", bw.r(i * k, (i + 1) * k, f, f + 2.4, 0), sub=(.1 + .2 * i, 0, .1 + .2 * i + k / (2.4 * 3.2), 1))
    S("MURAL", bw.r(0, b - a, f + 2.4, c, .01)); L, Rr = Wall(w.xz(a, 0), w.xz(a, z)), Wall(w.xz(b, z), w.xz(b, 0))       # east and west walls seen from inside
    for q in (L, Rr): q.q("PLASTER", 0, q.L, f, c, 0, CREAM, back=(q.n @ (w.p((a + b) / 2, 0, z / 2) - q.p(q.L / 2, 0))) < 0)
    for q, reg in ((L, "TROPHY"), (Rr, "OFFICE")):
        s = 1 if q.n @ (w.p((a + b) / 2, 0, z / 2) - q.p(q.L / 2, 0)) > 0 else -1; A, B = q.xz(2.2, .45 * s), q.xz(6.4, .45 * s); g = Wall(A, B) if s > 0 else Wall(B, A); S(reg, g.r(0, g.L, f + .1, f + .1 + g.L * 320 / 512 * .82, -.06), sub=(0, 0, 1, .82)); y1 = f + .1 + g.L * .5125
        g.b("MAPLE", 0, g.L, f, f + .5, -.45, .03, MAPLE, ends=True); [g.b("MAPLE", u, u + .08, f + .5, y1, -.45, .03, MAPLE, top=False) for u in (0, g.L - .08)]; g.b("MAPLE", 0, g.L, y1, y1 + .12, -.45, .03, MAPLE, bottom=True); glass(g.r(.08, g.L - .08, f + .5, y1, 0), g.n); solid(g, 0, g.L, f, y1, -.45, .03, "PROP")
    for i in range(3): E("white", [w.p(a + 1.2, c - .03, -1.6 - 2.5 * i), w.p(b - 1.2, c - .03, -1.6 - 2.5 * i), w.p(b - 1.2, c - .03, -1.9 - 2.5 * i), w.p(a + 1.2, c - .03, -1.9 - 2.5 * i)], -UP)
    m = (e0 + e1) / 2; T("GREY", [w.p(m - 2.1, f + .012, -.4), w.p(m + 2.1, f + .012, -.4), w.p(m + 2.1, f + .012, -2.6), w.p(m - 2.1, f + .012, -2.6)], mul(WHITE, .5), UP); S("WELCOME", bw.r(k - 2.3, k + 2.3, f + 2.46, f + 2.46 + 4.6 * 160 / 1024, .03))
    for u in (m - 2.2, m + 2.2): c2 = w.p(u, f, -5.6); box("MAPLE", c2 + UP * .44, (1.6, .07, .45), MAPLE, R=R); [box("STEEL", c2 + w.u * s * .6 + UP * .2, (.06, .42, .38), BLACK, R=R, skip="bt") for s in (-1, 1)]; mark("PROP", c2 + UP * .24, R, (1.6, .48, .45))
    for q, d in ((L, 1), (Rr, 1)): solid(q, 0, q.L, f - .2, c, -.12, .0)
    solid(bw, 0, bw.L, f - .2, c, -.15, .0); mark("FLOOR", w.p((a + b) / 2, f - .15, z / 2 + .1), R, (b - a, .30, LOBBY[2] + .2))


# ------------------------------------------------------------------------------------------------ planting and site furniture
LEAVES = {"green": srgb(92, 124, 58), "dark": srgb(52, 84, 48), "lime": srgb(150, 158, 66), "gold": srgb(190, 158, 62), "red": srgb(140, 46, 36), "straw": srgb(176, 158, 104)}


def blob(c, rx, ry, col, n=6, under=False):
    """Irregular clump of leaves."""
    c = V(*c); y0, y1 = SHEETS["MT_RoofGround"][1]["LEAF"]; t0 = RNG.random() * 6; P, uv, cl = [], [], []; u0 = RNG.random()
    for h, k, sh in ((-.62, .74, .55), (.02, 1.0, .85), (.64, .74, 1.08)):
        for i in range(n): r = k * RNG.uniform(.84, 1.14); t = t0 + 2 * math.pi * i / n; P.append(c + V(rx * r * math.cos(t), ry * (h + RNG.uniform(-.1, .1)), rx * r * math.sin(t))); uv.append((u0 + abs(2 * i / n - 1) * rx * .28, 1 - (y0 + 8 + (y1 - y0 - 16) * (.5 - .42 * h)) / N)); cl.append(mul(col, sh))
    P.append(c + UP * ry); uv.append((u0 + .03, 1 - (y0 + 10) / N)); cl.append(mul(col, 1.2)); fs = [(a * n + i, (a + 1) * n + i, (a + 1) * n + (i + 1) % n, a * n + (i + 1) % n) for a in (0, 1) for i in range(n)] + [(2 * n + i, 3 * n, 2 * n + (i + 1) % n) for i in range(n)]
    if under: fs.append(tuple(range(n)))
    emit("MT_RoofGround", P, uv, cl, fs, True)


def shrub(x, z, r, kind, y=None):
    y = dem(x, z) + .05 if y is None else y; blob((x, y + r * .42, z), r, r * .85, LEAVES[kind])


def tree(x, z, h, kind, y=None, r=1.5, bark=(150, 140, 126)):
    y = dem(x, z) if y is None else y; c = V(x, y - .1, z); top = c + V(.1, h * .78, .05); tube("WOOD", c, top, .10 + h * .008, .035, 5, srgb(*bark))
    for i in range(5):                                  # overlapping masses on a rising spiral, widest at the second
        t, k = i * 2.4 + x, .44 + .10 * i; s = (.86, 1.0, .92, .78, .62)[i] * r; q = c + V(math.cos(t) * r * .34, h * k, math.sin(t) * r * .34); blob(q, s, h * .165, mul(LEAVES[kind], RNG.uniform(.88, 1.12)), under=i < 2)
    blob(c + V(.1, h * .93, .05), r * .40, h * .11, LEAVES[kind]); mark("POLE", (x, y, z), None, (.24, 3.0, .24))


def pave(name, x0, x1, z0, z1, nx, nz, lift, col=WHITE):
    """Paving draped on the DEM."""
    X, Z = np.linspace(x0, x1, nx + 1), np.linspace(z0, z1, nz + 1)
    for a, b in zip(X, X[1:]):
        for c, d in zip(Z, Z[1:]): T(name, [(x, dem(x, z) + lift, z) for x, z in ((a, d), (b, d), (b, c), (a, c))], col, UP)


def rail(pts, h=1.0, mids=(.5,), r=.022, posts=True):
    """Pipe guard rail along a list of points at floor level."""
    for a, b in zip(pts, pts[1:]): [tube("METAL", V(*a) + UP * v, V(*b) + UP * v, r, r, 5, GREYST) for v in (h, *(h * m for m in mids))]
    if posts: [tube("METAL", V(*p) - UP * .05, V(*p) + UP * h, r, r, 5, GREYST) for p in pts]


def bicycle(x, y, z, yaw, col):
    R = rot_y(yaw); q = lambda a, h, s=0: V(x, y + h, z) + R @ V(s, 0, a); n = 8
    for a in (-.52, .52):
        I, O_ = ([q(a + r * math.cos(t), .34 + r * math.sin(t)) for t in np.arange(n) * 2 * math.pi / n] for r in (.285, .34))
        for s in (1, -1): T_ = [(i, (i + 1) % n, n + (i + 1) % n, n + i)[::s] for i in range(n)]; emit("MT_TrimMetal", [p + R @ V(s * .016, 0, 0) for p in O_ + I], [(.1, 1 - (SHEETS["MT_TrimMetal"][1]["PAINT"][0] + 40) / N)] * (2 * n), RUBBER, T_)
    seat, bar, crank, head = (-.20, .86), (.36, .92), (-.05, .30), (.33, .76)
    for a, b in ((crank, (-.17, .78)), (crank, head), ((-.17, .76), head), (crank, (-.52, .34)), ((-.17, .76), (-.52, .34)), (head, (.52, .34)), (head, bar)): tube("PAINT", q(*a), q(*b), .017, .017, 3, col)
    box("PAINT", q(*seat), (.14, .05, .26), BLACK, R=R, skip="b"); tube("PAINT", q(bar[0], bar[1], -.27), q(bar[0], bar[1], .27), .016, .016, 4, BLACK)


def build_front_site():
    """Podium, broad steps and flagpole between the sidewalk and the doors."""
    w = W["n_front"]; f = FN; a, b = along(w, *CANOPY[:2]); s0, s1 = along(w, *STAIR[:2]); D = lambda z: -1200.85 - z; xm = (STAIR[0] + STAIR[1]) / 2; y0 = walk(xm, STAIR[2]); n = math.ceil((f - y0) / .158); rs = (f - y0) / n; tr = .42; dz = D(STAIR[2]); dt = dz - n * tr; dp = 5.60
    lo = min(dem(*w.xz(u, d)) for u in (a, b) for d in (0, dp)) - .5
    for p, q, d0, d1 in ((a, b, 0, dp), (s0 - .22, s1 + .22, dp, dt)): T("CONC", [w.p(p, f, d0), w.p(q, f, d0), w.p(q, f, d1), w.p(p, f, d1)], WHITE, UP)
    for p, q in ((a, s0 - .22), (s1 + .22, b)): w.q("BRICK", p, q, lo, f - .16, dp); w.b("PLINTH", p, q, f - .16, f + .01, dp - .3, dp + .04, OFFWHITE, bottom=True)
    for u, o in ((a, -w.u), (b, w.u)): T("BRICK", [w.p(u, lo, 0), w.p(u, lo, dp), w.p(u, f - .1, dp), w.p(u, f - .1, 0)], WHITE, o); T("PLINTH", [w.p(u, f - .16, 0) + o * .02, w.p(u, f - .16, dp) + o * .02, w.p(u, f + .01, dp) + o * .02, w.p(u, f + .01, 0) + o * .02], OFFWHITE, o)
    for i in range(n):                                  # risers and treads, counted down from the landing
        v, d = f - i * rs, dt + i * tr; w.q("PLINTH", s0, s1, v - rs, v, d, OFFWHITE); T("PLINTH", [w.p(s0, v - rs, d), w.p(s1, v - rs, d), w.p(s1, v - rs, d + tr), w.p(s0, v - rs, d + tr)], mul(WHITE, 1.25), UP, w.u)
    for p, q in ((s0 - .22, s0), (s1, s1 + .22)):       # raking cheek walls
        L = [(dp, f - 2.6), (dz, y0 - .5), (dz, y0 + .10), (dt, f + .10), (dp, f + .10)]
        for u, o in ((p, -w.u), (q, w.u)): T("PLINTH", [w.p(u, v, d) for d, v in L], WHITE, o)
        for (d0, v0), (d1, v1) in zip(L[2:], L[3:]): T("PLINTH", [w.p(p, v0, d0), w.p(q, v0, d0), w.p(q, v1, d1), w.p(p, v1, d1)], OFFWHITE, UP, w.u)
        w.q("PLINTH", p, q, y0 - .5, y0 + .10, dz, OFFWHITE); u = (p + q) / 2; rail([w.p(u, f + .08, dp + .1), w.p(u, f + .08, dt), w.p(u, (f + y0) / 2 + .08, (dt + dz) / 2), w.p(u, y0 + .10, dz - .1)], .88, ()); mark("BOX", w.p(u, (f + lo) / 2 - .2, (dp + dt) / 2), np.c_[w.u, UP, w.n], (.22, f - lo + .5, dt - dp))
    for P in ([w.p(a + .1, f, .3), w.p(a + .1, f, dp - .12), w.p(s0 - .11, f, dp - .12)], [w.p(b - .1, f, .3), w.p(b - .1, f, dp - .12), w.p(s1 + .11, f, dp - .12)]):
        rail(P, 1.02, (.36, .68)); q = [V(*p) for p in P]
        for m, k in zip(q, q[1:]): h = Wall((m[0], m[2]), (k[0], k[2])); solid(h, 0, h.L, lo, f + 1.02, -.05, .05)
    R = np.c_[w.u, UP, w.n]; mark("FLOOR", w.p((a + b) / 2, f - .2, dp / 2), R, (b - a, .4, dp)); mark("FLOOR", w.p((s0 + s1) / 2, f - .2, (dp + dt) / 2), R, (s1 - s0, .4, dt - dp + .02)); slope_slab(w.p((s0 + s1) / 2, f, dt), w.p((s0 + s1) / 2, y0, dz), s1 - s0)
    # brick planter on the west side of the podium
    p, q = along(w, 1401.0, 1403.4); w.b("BRICK", p, q, f, f + .52, 3.6, 5.1); w.b("PLINTH", p - .03, q + .03, f + .50, f + .58, 3.57, 5.13, OFFWHITE, bottom=True); T("MULCH", [w.p(x, f + .585, d) for x, d in ((p + .12, 3.72), (q - .12, 3.72), (q - .12, 4.98), (p + .12, 4.98))], WHITE, UP); solid(w, p, q, f, f + .58, 3.6, 5.1, "PROP")
    for i, k in enumerate(("red", "green", "lime", "dark")): x, z = w.xz(p + .35 + .57 * i, 4.35); shrub(x, z, .36, k, f + .54)
    # flagpole, where the ortho shows its foot and its shadow
    x, z = 1399.9, -1205.4; y = dem(x, z); c = V(x, y, z); H = 8.4; tube("PLINTH", c - UP * .3, c + UP * .16, .42, .42, 8, OFFWHITE, True); tube("METAL", c, c + UP * H, .075, .04, 8, GALV); tube("METAL", c + UP * H, c + UP * (H + .16), .075, .075, 6, srgb(206, 170, 80), True, cap0=True); mark("POLE", (x, y, z), None, (.30, H, .30))
    fw, fh, k = 2.3, 1.21, 5
    for i in range(k):                                  # flag with a slow ripple, both sides
        a, b = i / k, (i + 1) / k; g = lambda t: c + V(.06 + fw * t, H - .25 - .10 * t, .16 * math.sin(t * 6.0) * t); Q = [g(a) - UP * fh, g(b) - UP * fh, g(b), g(a)]; S("FLAG", Q, sub=(a, 0, b, 1)); S("FLAG", [Q[1], Q[0], Q[3], Q[2]], sub=(b, 0, a, 1))


def build_site():
    global OBJ
    OBJ = "MtTabor_Site"
    build_front_site()
    for x, z, r, k in ((1412.4, -1203.6, .75, "dark"), (1415.4, -1204.2, 1.1, "green"), (1418.0, -1205.0, 1.1, "dark"), (1421.5, -1202.6, .6, "lime"), (1433.0, -1202.6, .7, "green"), (1446.0, -1202.6, .7, "dark"), (1380.6, -1198.8, .85, "green"), (1380.5, -1193.0, .9, "dark"), (1380.6, -1187.5, 1.0, "green"),
                       (1380.6, -1183.0, 1.0, "dark"), (1373.5, -1137.4, .9, "green"), (1373.6, -1134.0, .8, "dark"), (1373.5, -1121.5, .9, "green"), (1373.5, -1107.9, .9, "dark"), (1373.6, -1100.0, .8, "green")): shrub(x, z, r, k)
    # --- south court: planted swale, chained posts, scored walk with brick strips, racks under the windows
    pave("MULCH", 1400.3, 1421.3, -1114.7, -1101.6, 4, 2, .07); pave("CONC", 1421.3, 1426.05, -1115.25, -1099.4, 1, 3, .15); pave("CONC", 1412.6, 1430.7, -1099.4, -1095.5, 3, 1, .15)
    for z in (-1111.0, -1105.2, -1099.5): pave("BRICK", 1421.3, 1426.0, z, z + .22, 1, 1, .16)
    edge = lambda x, z: T("PLINTH", [(x[0], dem(x[0], z[0]) - .2, z[0]), (x[1], dem(x[1], z[1]) - .2, z[1]), (x[1], dem(x[1], z[1]) + .15, z[1]), (x[0], dem(x[0], z[0]) + .15, z[0])], WHITE)
    for x, z in (((1412.6, 1430.7), (-1095.5, -1095.5)), ((1430.7, 1430.7), (-1095.5, -1099.4)), ((1412.6, 1412.6), (-1099.4, -1095.5)), ((1421.3, 1421.3), (-1115.25, -1099.4)), ((1430.7, 1426.05), (-1099.4, -1099.4))): edge(x, z)
    g = lambda x, z: dem(x, z) + .17; S("TACTILE", [(1417.0, g(1417.0, -1095.6), -1095.6), (1419.4, g(1419.4, -1095.6), -1095.6), (1419.4, g(1419.4, -1096.8), -1096.8), (1417.0, g(1417.0, -1096.8), -1096.8)])
    P = [(1400.9 + 2.9 * i, -1101.8) for i in range(8)] + [(1421.2, -1104.6 - 2.9 * i) for i in range(4)]
    for x, z in P: y = dem(x, z); box("WOOD", (x, y + .32, z), (.14, .90, .14), TIMBER); mark("PROP", (x, y + .38, z), None, (.16, .76, .16))
    for (a, b), (c, d) in zip(P, P[1:]):
        A, B = V(a, dem(a, b) + .64, b), V(c, dem(c, d) + .64, d); m = [A + (B - A) * t - UP * .17 * (1 - (2 * t - 1) ** 2) for t in (0, .33, .67, 1)]; [tube("METAL", p, q, .016, .016, 3, GALV) for p, q in zip(m, m[1:])]
    for i in range(20):
        x, z = 1401.5 + 18.9 * ((i * .7549 + .3) % 1), -1113.3 + 10.7 * ((i * .5698 + .1) % 1); shrub(x, z, RNG.uniform(.38, .78), ("straw", "lime", "green", "dark", "straw", "red")[i % 6])
    for x, z, h, k, r in ((1403.4, -1107.0, 6.2, "green", 1.6), (1408.3, -1110.4, 5.0, "gold", 1.3), (1411.2, -1105.0, 7.0, "gold", 1.7), (1415.2, -1111.2, 4.6, "lime", 1.2), (1418.6, -1107.6, 4.2, "red", 1.1)): tree(x, z, h, k, r=r)
    for i in range(6):
        x = 1421.9 + i * .68; z = -1113.55; y = dem(x, z) + .15; Q = [V(x, y + h, z + e) for e, h in ((-.38, -.05), (-.38, .70), (-.24, .82), (.24, .82), (.38, .70), (.38, -.05))]; [tube("METAL", a, b, .024, .024, 4, GALV) for a, b in zip(Q, Q[1:])]
        if i != 3: bicycle(x + .14, y, z + .05 * (i % 3), math.pi * (i % 2) + .05 * i, (srgb(40, 70, 140), srgb(190, 190, 194), srgb(150, 34, 34), BLACK, srgb(36, 96, 84), srgb(206, 120, 40))[i])
    mark("PROP", (1423.65, dem(1423.65, -1113.5) + .7, -1113.55), None, (4.0, 1.1, 1.8))
    # --- courtyard: concrete paving level with the floors, raised beds, trees and tables where the ortho has them
    y = Y_COURT; x0, x1, z0, z1 = 1416.65, 1432.35, -1177.40, -1138.70; T("CONC", [(x0, y, z1), (1426.90, y, z1), (1426.90, y, z0), (x0, y, z0)], WHITE, UP); T("CONC", [(1426.90, y, -1141.55), (x1, y, -1141.55), (x1, y, z0), (1426.90, y, z0)], WHITE, UP); mark("FLOOR", ((x0 + x1) / 2, y - .2, (z0 + z1) / 2), None, (x1 - x0, .4, z1 - z0))
    for a, b, c, d in ((1418.3, 1430.9, -1176.3, -1173.7), (1417.9, 1421.3, -1151.0, -1146.6), (1421.3, 1426.2, -1145.9, -1140.4), (1428.3, 1431.2, -1150.4, -1143.6)):
        m = ((a + b) / 2, (c + d) / 2); box("PLINTH", (m[0], y + .19, m[1]), (b - a, .40, d - c), OFFWHITE, skip="bt"); T("MULCH", [(a, y + .36, d), (b, y + .36, d), (b, y + .36, c), (a, y + .36, c)], WHITE, UP); mark("PROP", (m[0], y + .19, m[1]), None, (b - a, .40, d - c))
        for i in range(3): shrub(RNG.uniform(a + .5, b - .5), RNG.uniform(c + .5, d - .5), RNG.uniform(.35, .6), ("green", "dark", "lime", "red")[i], y + .34)
    for x, z, h, k, r in ((1421.2, -1175.0, 4.4, "green", 1.5), (1428.0, -1175.0, 4.4, "dark", 1.5), (1423.3, -1143.3, 6.8, "dark", 2.0), (1419.4, -1149.2, 4.0, "green", 1.2)): tree(x, z, h, k, y + .3, r)
    for x in (1421.5, 1423.9):
        z = -1153.6; box("WOOD", (x, y + .74, z), (1.8, .06, .75), srgb(168, 132, 92), skip=""); mark("PROP", (x, y + .38, z), None, (1.8, .76, 1.5)); [box("WOOD", (x, y + .44, z + s * .68), (1.8, .05, .26), srgb(168, 132, 92), skip="") for s in (-1, 1)]; [box("STEEL", (x + s * .62, y + .36, z), (.06, .72, 1.3), GREYST, skip="bt") for s in (-1, 1)]


# ------------------------------------------------------------------------------------------------ colliders
def colliders():
    w = W["n_front"]; e0, e1 = along(w, *ENTRY); g0, g1 = e0 + 3.15, e0 + 5.01; t = FN + 3.25
    for a, b, lo, hi in ((0, e0, Y_SKIRT, EAVE_N), (e1, w.L, Y_SKIRT, EAVE_N), (e0, e1, t, EAVE_N), (e0, g0, Y_SKIRT, t), (g1, e1, Y_SKIRT, t), (g0, g1, FN + 2.13, t)): solid(w, a, b, lo, hi, -.35, 0)
    for k, q in W.items():
        if k != "n_front": solid(q, 0, q.L, Y_SKIRT, EAVE_S - .1, -.35, 0)
    a, b = along(w, *CANOPY[:2]); solid(w, a, b, t + .02, t + .31, 0, -1200.85 - CANOPY[2])
    for (x0, x1, z0, z1), y in (((1437.3, 1466.4, -1186.6, -1168.7), 75.0), ((1466.7, 1487.3, -1169.6, -1154.7), 74.6), ((1437.3, 1466.4, -1168.7, -1151.1), 74.2)): mark("BOX", ((x0 + x1) / 2, (y + 72.9) / 2, (z0 + z1) / 2), None, (x1 - x0, y - 72.9, z1 - z0))       # upper storeys
    for k, (ax, a0, a1, c0, c1, e, _) in GABLES.items():
        P = (lambda a, c, y: (a, y, c)) if ax == "x" else (lambda a, c, y: (c, y, a)); m = (c0 + c1) / 2; [slope_slab(P((a0 + a1) / 2, c, e), P((a0 + a1) / 2, m, e + rise(k)), a1 - a0, .22) for c in (c0, c1)]
    for x0, x1, z0, z1, yn, ys, _ in DECKS.values(): slope_slab(((x0 + x1) / 2, yn, z0), ((x0 + x1) / 2, ys, z1), x1 - x0, .22)


def build():
    build_walls(); build_entrance(); build_roofs(); build_site(); colliders(); clean(); return check_geometry()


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


FONTS = {"heavy": ["Arial Black.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "ariblk.ttf"], "sans": ["Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"], "narrow": ["Arial Narrow Bold.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"]}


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


# ------------------------------------------------------------------------------------------------ signage sheet
def tex_signage():
    s = Sheet(SREG); g = np.random.default_rng(58)
    # glass block: 12 x 6 units, each with a bevelled rim, a rippled face and a little light coming through
    s.use("BLOCK"); H, Wd = s.ht, s.w; yy, xx = np.mgrid[0:H, 0:Wd] + .5; cx, cy = xx / Wd * 12, yy / H * 6; fx, fy = cx % 1, cy % 1; e = np.minimum(np.minimum(fx, 1 - fx), np.minimum(fy, 1 - fy)); t = g.random((6, 12))[cy.astype(int).clip(0, 5), cx.astype(int).clip(0, 11)]
    rim, joint = np.clip(1 - np.abs(e - .10) / .05, 0, 1), np.clip(1 - (e - .025) / .02, 0, 1); rip = .5 + .5 * np.sin((fx + .25 * np.sin(fy * 9 + t * 6)) * 30); a = .60 + .10 * t + .06 * rip - .14 * (fy - .5) + .12 * rim; a = a * (1 - joint) + .56 * joint
    s.A[:] = np.clip(a[..., None] * np.array([.94, .98, .90]), 0, 1); s.M[:] = (np.clip(a - .30, 0, 1) * (1 - .7 * joint))[..., None] * np.array([.42, .38, .28]); s.H[:] = np.clip((e - .03) * 7, 0, 1) * .8 + .12 * rip * (e > .14); s.R[:] = .16 + .6 * joint
    # flag of the United States
    s.use("FLAG"); w, h = s.w, s.ht
    for i in range(13): s.rect(0, i * h / 13, w, h / 13 + 1, (178, 34, 52) if i % 2 == 0 else (246, 246, 244), .03)
    cw, ch = int(w * .40), int(h * 7 / 13); s.rect(0, 0, cw, ch, (44, 48, 104), .03); st = []
    for r in range(9):
        for c in range(6 - r % 2): x, y = cw * (1 + 2 * c + r % 2) / 12, ch * (r + 1) / 10; st.append([(x + q * math.sin(k * math.pi / 5), y - q * math.cos(k * math.pi / 5)) for k in range(10) for q in ((10.5 if k % 2 == 0 else 4.2),)])
    s.paint(fill((h, w), st), (250, 250, 250), .03); s.R[:] = .8
    s.use("PLAQUE", (40, 44, 46)); s.rect(8, 8, s.w - 16, 4, (196, 200, 200)); s.rect(8, s.ht - 12, s.w - 16, 4, (196, 200, 200)); [s.paint(s.text("sans", t, 40, y, s.w - 80, hh), (228, 230, 226), .12, .9) for t, y, hh in (("MT. TABOR MIDDLE SCHOOL", 34, 54), ("5800 SE ASH STREET", 112, 36), ("PORTLAND PUBLIC SCHOOLS", 166, 30))]
    s.use("NUMBER", (26, 28, 30)); s.paint(s.text("sans", "5800", 40, 36, 304, 120), (240, 240, 236), .35)
    s.use("NOTICE", (244, 244, 238), .12); s.rect(0, 0, 256, 70, (36, 92, 110), .1); s.paint(s.text("sans", "WELCOME", 24, 18, 208, 36), (250, 250, 246), .2); [s.paint(s.text("sans", t, 22, y, 212, 24), (34, 38, 42)) for t, y in (("ALL VISITORS", 100), ("PLEASE REPORT TO", 140), ("THE MAIN OFFICE", 180))]; s.rect(40, 236, 176, 4, (36, 92, 110)); s.paint(s.text("sans", "THANK YOU", 50, 264, 156, 26), (36, 92, 110))
    s.use("WELCOME", (30, 76, 92), .4); s.rect(0, 0, s.w, 8, (232, 196, 92), .6); s.rect(0, s.ht - 8, s.w, 8, (232, 196, 92), .6); s.paint(s.text("sans", "WELCOME TO MT. TABOR", 60, 42, 904, 78), (250, 248, 238), .9, .9)
    s.use("EXIT", (236, 240, 238), .8); s.paint(s.text("sans", "EXIT", 16, 14, 160, 68), (22, 150, 70), 1.0)
    for i, c in enumerate(((170, 160, 92), (206, 200, 180))): s.use(f"SHADE{i}", c, .30); s.A[:] *= (.90 + .10 * np.linspace(0, 1, 256))[:, None, None]; s.grain(.12, 70 + i); s.rect(0, 244, 256, 8, np.array(c) * .6, .1); s.R[:] = .8
    s.use("VENT", (150, 154, 156)); [(s.rect(10, y, 300, 9, (196, 200, 202), 0, .9), s.rect(10, y + 9, 300, 11, (54, 56, 60), 0, .1)) for y in range(12, 300, 22)]
    s.use("TACTILE", (226, 176, 36)); yy, xx = np.mgrid[0:256, 0:512] + .5; r = np.hypot(xx % 32 - 16, yy % 32 - 16); m = np.clip(8.5 - r, 0, 1); s.A[:] *= (1 - .18 * np.clip(1 - np.abs(r - 9.5) / 2.5, 0, 1) + .10 * m)[..., None]; s.H[:] = np.clip((11 - r) / 4, 0, 1); s.R[:] = .75
    for n, i in SWATCH.items():
        c = {"white": (250, 250, 246), "warm": (255, 232, 190), "black": (14, 14, 16), "ice": (200, 232, 255), "amber": (255, 170, 70)}[n]; k = (slice(SW_Y, SW_Y + 64), slice(i * 64, i * 64 + 64)); s.a[k] = np.array(c) / 255; s.e[k] = np.array(c) / 255 * (0 if n == "black" else 1)
    return np.clip(s.a, .004, 1), normal_from(s.h, 3.0), np.dstack([np.ones((N, N)), s.r, np.zeros((N, N))]), np.clip(s.e, 0, 1)


# ------------------------------------------------------------------------------------------------ interior sheet
BOOKS = [(176, 52, 44), (226, 180, 60), (48, 120, 74), (236, 230, 214), (44, 88, 150), (214, 120, 48), (120, 70, 120), (70, 60, 54), (60, 150, 160)]


def books(s, g, x0, x1, y1, hmax, em=.42):
    x = x0
    while x < x1 - 5:
        w, h = int(g.integers(5, 13)), int(hmax * g.uniform(.62, .96)); c = np.array(BOOKS[int(g.integers(len(BOOKS)))]); w = min(w, x1 - x)
        if g.random() > .08: s.rect(x, y1 - h, w - 1, h, c, em, .7); s.rect(x + 1, y1 - h * .8, max(1, w - 3), 3, np.clip(c * 1.4, 0, 255), em)
        x += w


def classroom(s, g, v):
    """Back wall of a classroom at 133 px to the metre: boards, posters, casework, a door, a clock. Everything is lit."""
    wall = ((222, 214, 194), (206, 218, 214), (230, 212, 184), (212, 216, 226))[v]; Wd, H = s.w, s.ht; yy = np.mgrid[0:H, 0:Wd][0] / H; s.rect(0, 0, Wd, H, wall, .46); s.A[:] *= (1.08 - .22 * yy)[..., None]; s.M[:] *= (1.15 - .4 * yy)[..., None]; s.rect(0, H - 14, Wd, 14, (70, 62, 56), .15)
    bx, px, dx = ((60, 560, 900), (420, 60, 20), (150, 720, 900), (380, 40, 900))[v]
    s.rect(bx - 8, 112, 376 if v != 2 else 456, 152, (170, 176, 176), .3); bw = 360 if v != 2 else 440                      # whiteboard, or a green chalkboard
    s.rect(bx, 120, bw, 136, (244, 247, 246) if v != 2 else (48, 86, 68), .46 if v != 2 else .30, .8); s.rect(bx, 258, bw, 8, (150, 152, 150), .3); ink = ((36, 60, 140), (30, 110, 70), (232, 236, 226), (170, 40, 40))[v]
    for r in range(4):
        x = bx + 16
        for _ in range(int(g.integers(4, 9))): w = int(g.integers(16, 46)); s.line(x, 142 + r * 27 + g.uniform(-2, 2), x + w, 142 + r * 27 + g.uniform(-2, 2), 3, ink, .5); x += w + 9; (x > bx + bw - 60) and (_ := 99)
    s.rect(px, 110, 250, 150, (186, 148, 98), .40); s.rect(px, 110, 250, 7, TEAL_B[v], .5); s.rect(px, 253, 250, 7, TEAL_B[v], .5)     # cork board with pupils' work
    for i in range(10): x, y = px + 12 + (i % 5) * 47, 124 + (i // 5) * 66; c = np.array([(244, 242, 232), (246, 222, 140), (176, 214, 226), (240, 186, 170), (200, 224, 170)][int(g.integers(5))]); s.rect(x, y, 39, 54, c, .55, .7); [s.rect(x + 5, y + 9 + 9 * k, int(g.integers(14, 29)), 3, c * .55, .4) for k in range(4)]; s.ball(x + 19, y + 3, 3, 3, (200, 40, 40), .5)
    s.rect(dx, 104, 104, 266, (150, 104, 66), .32); s.rect(dx + 6, 110, 92, 260, (174, 124, 80), .36); s.rect(dx + 62, 128, 24, 94, (226, 232, 222), .8); s.ball(dx + 14, 250, 5, 5, (210, 206, 190), .5)
    for x in range(0, Wd - 120, 128):                   # low casework with books and tubs on top
        if dx - 126 < x < dx + 104: continue
        s.rect(x, 294, 124, 76, (168, 122, 78), .32); s.rect(x + 4, 300, 56, 66, (192, 144, 94), .36); s.rect(x + 64, 300, 56, 66, (192, 144, 94), .36); s.rect(x, 288, 126, 7, (216, 212, 200), .45); books(s, g, x + 6, x + int(g.integers(50, 112)), 288, 26)
    s.ball(bx + bw + 30, 78, 19, 19, (40, 40, 42), .3, 0, .9); s.ball(bx + bw + 30, 78, 16, 16, (248, 248, 244), .8, 0, .95); s.line(bx + bw + 30, 78, bx + bw + 30, 67, 2, (20, 20, 20)); s.line(bx + bw + 30, 78, bx + bw + 38, 82, 2, (20, 20, 20))
    for i in range(6): x = 30 + i * 165 + int(g.integers(0, 40)); c = np.array(BOOKS[int(g.integers(len(BOOKS)))]); s.rect(x, 22, 62, 46, c, .45, .7); s.rect(x + 6, 29, 50, 6, (250, 248, 238), .6); s.ball(x + 31, 52, 15, 10, np.clip(c * 1.35, 0, 255), .5, 0)


TEAL_B = ((36, 116, 118), (190, 60, 50), (60, 90, 160), (226, 170, 50))


def tex_interior():
    s = Sheet(IREG); g = np.random.default_rng(5800); rows = SHEETS["MT_Interior"][1]
    for k, (h, hm, wm, _) in IBANDS.items():
        r = slice(*rows[k]); fine, mid = noise(h, N, hm, wm, .3, 4, seed=41 + h), noise(h, N, hm, wm, 1.3, .1, seed=42 + h); y, x = np.mgrid[0:h, 0:N]
        if k == "FLOOR": t = ((x // 8 + y // 8) % 2); q = np.random.default_rng(3).random((h // 8, N // 8))[y // 8, x // 8]; a = np.where(t[..., None] == 0, np.array([.66, .61, .51]), np.array([.57, .54, .47])) * (.93 + .12 * q + .06 * mid)[..., None]; e, ro = .26, .28
        elif k == "CEIL": a = np.array([.84, .83, .78]) * (.95 + .08 * fine)[..., None]; a[(x % 13.3 < 1) | (y % 13.3 < 1)] *= .78; e, ro = .36, .9
        elif k == "PLASTER": a = np.dstack([.90 + .06 * mid] * 3) * (1.02 - .12 * (y / h))[..., None]; a[-3:] *= .4; e, ro = .40, .85
        elif k == "MAPLE": gr = noise(h, N, hm * 14, wm * .6, 1.0, .5, seed=44); a = np.dstack([.72 + .36 * gr] * 3); a[(x % 683) < 3] *= .6; e, ro = .26, .45
        else: a = np.dstack([.34 + .10 * mid + .06 * fine] * 3); e, ro = .15, .95
        s.a[r] = np.clip(a, 0, 1); s.e[r] = s.a[r] * e; s.r[r] = ro; s.h[r] = .5 + .2 * (fine - .5)
    for v in range(4): s.use(f"CLASS{v}"); classroom(s, g, v)
    # hallway: two-tier lockers, classroom doors, drinking fountain; 125 px to the metre
    s.use("HALL", (216, 208, 186), .44); Wd, H = s.w, s.ht; s.rect(0, H - 16, Wd, 16, (64, 58, 54), .15)
    for x in range(0, Wd, 32):
        d = (x // 32) % 16
        if d in (6, 7, 8, 9): continue
        for y0, hh in ((70, 112), (184, 112)): s.rect(x, y0, 31, hh, (38, 104, 116), .30, .8); s.rect(x, y0, 2, hh, (22, 66, 76), .2, .3); s.rect(x + 29, y0, 2, hh, (60, 134, 146), .32, .6); [s.rect(x + 8, y0 + 9 + 6 * q, 15, 2, (18, 52, 60), .15, .2) for q in range(4)]; s.rect(x + 22, y0 + 54, 4, 13, (196, 200, 200), .45)
    for x0 in (192, 704): s.rect(x0 + 8, 40, 112, 264, (146, 100, 62), .30); s.rect(x0 + 14, 46, 100, 258, (176, 126, 80), .36); s.rect(x0 + 72, 66, 26, 100, (232, 236, 222), .85); s.ball(x0 + 22, 186, 5, 5, (214, 210, 196), .5); s.rect(x0 + 44, 14, 40, 18, (40, 50, 54), .3); s.paint(s.text("sans", "112" if x0 < 500 else "114", x0 + 48, 17, 32, 12), (246, 246, 240), .7)
    for i in range(9): x = 8 + i * 116; s.rect(x, 12, 74, 44, [(244, 240, 226), (240, 206, 120), (160, 206, 214), (232, 170, 150)][i % 4], .5); s.rect(x + 8, 20, 56, 5, (70, 74, 80), .3); s.ball(x + 36, 41, 20, 9, BOOKS[i % 9], .5, 0)
    s.use("LIBRARY", (222, 212, 190), .44); s.rect(0, s.ht - 14, s.w, 14, (64, 58, 54), .15)
    for c in range(8):
        x = c * 128; s.rect(x + 2, 44, 124, 264, (150, 104, 64), .30)
        for r in range(5): s.rect(x + 9, 52 + r * 51, 110, 45, (88, 60, 40), .16); books(s, g, x + 10, x + 118, 97 + r * 51, 42, .46)
    s.paint(s.text("sans", "LIBRARY", 400, 8, 224, 30), (60, 90, 110), .5)
    # gymnasium: maple wainscot, painted band, folded bleachers, high lit wall
    s.use("GYM", (234, 226, 204), .62); s.rect(0, 200, s.w, 120, (198, 148, 92), .42); [s.rect(x, 200, 2, 120, (150, 106, 62), .3) for x in range(0, s.w, 24)]; s.rect(0, 168, s.w, 26, (36, 116, 118), .5); s.rect(0, 160, s.w, 5, (232, 196, 92), .6)
    for x in range(64, s.w, 128): s.rect(x, 0, 14, 200, (206, 196, 172), .5); s.rect(x - 52, 8, 42, 9, (255, 250, 232), 1.0)
    for x in (230, 742): s.rect(x - 52, 76, 104, 66, (250, 250, 248), .7); s.rect(x - 20, 104, 40, 30, (206, 60, 44), .6); s.rect(x - 16, 108, 32, 22, (250, 250, 248), .7); s.line(x - 20, 144, x + 20, 144, 5, (226, 90, 40), .7)
    for i in range(5): x = 340 + i * 62; s.paint(fill((s.ht, s.w), [[(x, 40), (x + 44, 40), (x + 44, 118), (x + 22, 136), (x, 118)]]), [(36, 116, 118), (232, 196, 92), (190, 60, 50), (60, 90, 160), (236, 232, 220)][i], .6)
    s.use("OFFICE", (214, 220, 214), .5); s.rect(0, 40, 512, 170, (176, 204, 208), .55); [s.rect(x, 40, 6, 170, (186, 190, 188), .4) for x in (0, 168, 338, 506)]; s.rect(0, 206, 512, 14, (206, 164, 112), .5); s.rect(0, 220, 512, 100, (176, 130, 84), .36); s.rect(24, 60, 120, 90, (240, 240, 232), .7); s.rect(196, 120, 64, 46, (40, 44, 50), .3); s.rect(200, 124, 56, 36, (120, 176, 210), .8)
    for x, c in ((90, (120, 70, 60)), (420, (60, 84, 110))): s.ball(x, 166, 15, 18, (206, 156, 124), .55, 0, .7); s.rect(x - 24, 182, 48, 26, c, .5)
    s.rect(150, 6, 212, 30, (36, 92, 110), .5); s.paint(s.text("sans", "MAIN OFFICE", 164, 11, 184, 20), (250, 250, 246), .9)
    s.use("TROPHY", (64, 44, 34), .3); s.rect(0, 0, 512, 10, (255, 246, 220), 1.0)
    for r in range(3):
        y = 104 + r * 92; s.rect(0, y, 512, 7, (196, 204, 204), .6)
        for i in range(11):
            x = 26 + i * 46 + int(g.integers(-5, 6)); h = int(g.integers(30, 66)); c = np.array([(226, 180, 70), (206, 210, 214), (196, 130, 70)][int(g.integers(3))])
            if g.random() > .25: s.rect(x - 11, y - 12, 22, 12, (60, 36, 26), .3); s.rect(x - 2, y - 12 - h * .5, 5, h * .5, c, .7); s.ball(x, y - 10 - h * .72, 11, h * .26, c, .8, .5, .5)
            else: s.rect(x - 16, y - 50, 34, 46, (236, 232, 220), .6); s.rect(x - 12, y - 46, 26, 38, BOOKS[i % 9], .45)
    # mural band: Mt. Tabor's firs and the reservoir under a dawn sky
    s.use("MURAL"); Wd, H = s.w, s.ht; yy, xx = np.mgrid[0:H, 0:Wd]; s.A[:] = ramp(yy / H, (120, 176, 208), (236, 206, 160), (240, 180, 130)); hill = 62 + 26 * np.sin(xx / 210. + .6) + 9 * np.sin(xx / 61.); s.A[yy > hill] = np.array([.30, .47, .30]); lake = ((xx - 560) / 210.) ** 2 + ((yy - 110) / 15.) ** 2 < 1; s.A[lake] = np.array([.30, .56, .70])
    for i in range(54): x = g.uniform(0, Wd); b = 70 + 26 * math.sin(x / 210 + .6) + g.uniform(0, 30); h = g.uniform(26, 52); s.paint(fill((H, Wd), [[(x, b - h), (x + h * .24, b), (x - h * .24, b)]]), (22 + int(g.integers(20)), 68 + int(g.integers(30)), 48))
    s.M[:] = s.A * .5
    return np.clip(s.a, .004, 1), normal_from(s.h, 1.6), np.dstack([np.ones((N, N)), s.r, np.zeros((N, N))]), np.clip(s.e, 0, 1)


# ------------------------------------------------------------------------------------------------ brick, trim and ground sheets
def ramp(t, *cols):
    """Blend through sRGB byte colours with t in 0..1."""
    C = np.array(cols, float) / 255; t = np.clip(t, 0, 1) * (len(C) - 1); i = np.minimum(t.astype(int), len(C) - 2); f = (t - i)[..., None]; return C[i] * (1 - f) + C[i + 1] * f


BRICK_TONES = ((122, 48, 34), (154, 62, 42), (172, 74, 50), (186, 86, 58), (198, 104, 74))


def tex_brick():
    """72 courses of red modular brick in running bond, 24 to the row, with tight grey-buff joints."""
    g = np.random.default_rng(1952); R, C = 72, 24; y, x = np.mgrid[0:N, 0:N] + .5; r = (y / N * R).astype(int); xs = (x / N * C + (r % 2) * .5) % C; c = xs.astype(int); fx, fy = xs - c, y / N * R - r
    ex, ey = np.minimum(fx, 1 - fx) * N / C, np.minimum(fy, 1 - fy) * N / R; e = np.minimum(ex - 1.7, ey - 1.8); j = np.clip(1 - e, 0, 1); r1, r2 = g.random((R, C))[r, c], g.random((R, C))[r, c]
    fine, mid, drag = noise(N, N, 4.8, 4.8, .3, 30, seed=1), noise(N, N, 4.8, 4.8, 1.2, .3, seed=2), noise(N, N, 4.8 * 6, 4.8, .6, 6, seed=3)
    a = ramp(.14 + .68 * r1 + .36 * (mid - .5), *BRICK_TONES) * (.86 + .18 * fine + .10 * drag)[..., None]; a[r2 > .95] *= np.array([.68, .64, .66]); a[r2 < .03] *= 1.12
    a = a * (1 - j[..., None]) + np.array([.52, .46, .40]) * (.82 + .30 * fine)[..., None] * j[..., None]; a *= (.95 + .10 * mid)[..., None]
    h = np.clip(e / 3.5, 0, 1) * (.72 + .12 * r2) + .16 * drag + .10 * fine; return a, h, .80 + .12 * j + .06 * (fine - .5), np.zeros((N, N))


def trim_band(k, h, hm, wm):
    """albedo, height, roughness, metal for one trim band."""
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 100 + 17 * s + len(k) * 7 + ord(k[0])); fine, mid = n(.3, 20, s=1), n(1.2, .4, s=2); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N))
    if k == "STUCCO": a = one * (.92 + .10 * mid + .10 * (fine - .5)) * (1 - .08 * np.clip((n(1.4, .2, 3, 5) - .55) * 4, 0, 1)); return np.dstack([a] * 3), .6 * fine + .3 * mid, .90 * one, 0
    if k == "SOLDIER":                                  # bricks on end
        g = np.random.default_rng(9); xs = x / N * 72; c = xs.astype(int); e = np.minimum(np.minimum(xs - c, 1 - xs + c) * N / 72 - 1.9, np.minimum(y, h - y) - 1.5); j = np.clip(1 - e, 0, 1); a = ramp(.1 + .75 * g.random(72)[c] + .4 * (mid - .5), *BRICK_TONES) * (.84 + .3 * fine)[..., None]
        return a * (1 - j[..., None]) + np.array([.50, .43, .36]) * j[..., None], np.clip(e / 3.5, 0, 1) * .8 + .15 * fine, .82 + .1 * j, 0
    if k == "STEEL": a = one * (.90 + .14 * (mid - .3)); return np.dstack([a] * 3), .5 + .1 * fine, .46 + .16 * mid, .35
    if k == "METAL": a = one * (.90 + .12 * mid); return np.dstack([a] * 3), .5 * one, .30 + .18 * mid, .75
    if k == "DECK": w = .5 + .5 * np.cos(x / N * 2 * math.pi * 52); p = np.clip(w * 2.4 - .7, 0, 1); a = (.55 + .42 * p) * (.94 + .1 * mid); return np.dstack([a] * 3), p, .5 + .1 * mid, .5
    if k == "PAINT": a = .92 + .08 * mid + .04 * (fine - .5); return np.dstack([a] * 3), .5 + .1 * fine, .48 + .12 * mid, 0
    if k == "WOOD": gr = noise(h, N, hm * 14, wm * .6, 1.0, .5, seed=61); pl = (x % 341 < 3); a = (.70 + .5 * gr) * np.where(pl, .6, 1); return np.dstack([a, a * .97, a * .93]), gr, .78 * one, 0
    if k == "LOUVER": p = (y / h * 6) % 1; a = (.55 + .45 * p) * (.94 + .1 * mid); return np.dstack([a] * 3), p, .5 * one, .4
    if k == "CMU": rw = (y // 54).clip(0, 5); xs = (x / N * 19 + .5 * (rw % 2)) % 19; ex = np.minimum(xs % 1, 1 - xs % 1) * N / 19; ey = np.minimum(y % 53.4, 53.4 - y % 53.4); j = np.clip(2.5 - np.minimum(ex, ey), 0, 1); a = (.60 + .25 * fine + .1 * mid) * (1 - .3 * j); return np.dstack([a, a * .96, a * .90]), .8 * fine * (1 - j), .95 * one, 0
    a = (.60 + .10 * mid + .12 * (fine - .5)) * (1 - .22 * np.clip(y / h * 2 - 1.1, 0, 1)); return np.dstack([a, a * .985, a * .95]), .5 * fine + .3 * mid, .92 * one, 0      # PLINTH


def ground_band(k, h, hm, wm):
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 300 + 13 * s + ord(k[0]) + len(k)); fine, mid = n(.25, 30, s=1), n(1.3, .3, s=2); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N))
    if k == "CONC":                                     # 1.5 m flags with tooled joints, gum and stains
        g = np.maximum(np.clip(1 - (np.minimum(x % 512, 512 - x % 512) - 2) / 2, 0, 1), np.clip(1 - (np.minimum(y % (h / 2), h / 2 - y % (h / 2)) - 1.5) / 1.5, 0, 1)); a = .62 + .10 * (mid - .5) + .14 * (fine - .5); a = np.where(n(.0, 6, 13, 3) > .96, a * .8, a) * (1 - .45 * g); return np.dstack([a, a * .985, a * .95]), .4 * fine + .3 * mid - .9 * g, .90 - .06 * mid, 0
    if k in ("ROOFW", "ROOFG"):                         # white coating over the older wings, pale grey single ply on the rest
        d = np.clip((n(1.3, .15, 4, 3) - .55) * 3.0, 0, 1); st = 204.8 if k == "ROOFW" else 102.4; lap = np.clip(1 - np.abs(x % st - st / 2) / 2.0, 0, 1); base = .84 if k == "ROOFW" else .60
        a = base - (.10 * d * (.6 + .6 * fine) + .07 * lap) * (1.1 if k == "ROOFW" else .9) + .04 * (fine - .5) + .05 * (mid - .5); return np.dstack([a * .985, a, a * (1.0 if k == "ROOFW" else 1.01)]), .2 * fine + .5 * lap - .2 * d, .62 + .25 * d, 0
    if k == "LEAF":                                     # overlapping leaves, neutral so the vertex colour sets the species
        s = Sheet({"Z": (0, 0, N, h)}); s.use("Z", (70, 74, 60)); g = np.random.default_rng(12)
        for i in range(5200): x0, y0, t, v = g.uniform(0, N), g.uniform(0, h), g.uniform(0, 6.28), 110 + 130 * (i / 5200) * g.uniform(.75, 1.0); L = g.uniform(7, 13); s.line(x0, y0, x0 + L * math.cos(t), y0 + L * math.sin(t), g.uniform(4, 7), (v, v, v * .9))
        a = s.A.copy(); return a, blur(a.mean(2), .8), .78 * one, 0
    a = np.array([.27, .21, .15]) * (.55 + .5 * fine + .45 * mid)[..., None]; gs = np.clip((n(.8, .5, 9, 5) - .55) * 5, 0, 1)[..., None]; return a * (1 - .7 * gs) + np.array([.30, .36, .16]) * (.6 + .6 * fine)[..., None] * .7 * gs, fine, .95 * one, 0      # MULCH


def sheet(mat, fn, ks):
    al, nr, om = np.zeros((N, N, 3)), np.zeros((N, N, 3)), np.ones((N, N, 3)); bands, rows = SHEETS[mat]
    for k, (h, hm, wm, _) in bands.items():
        r = slice(*rows[k]); t = fn(k, h, hm, wm); al[r] = np.clip(t[0], .004, 1); nr[r] = normal_from(t[1], ks.get(k, 1.6)); om[r, :, 0] = np.clip(.72 + .5 * blur(t[1], 2), .6, 1); om[r, :, 1] = np.clip(t[2], .05, 1); om[r, :, 2] = t[3]
    return al, nr, om


def textures():
    """Material -> (albedo, normal, ORM[, emission]), every sheet 2048 x 2048."""
    a, h, r, m = tex_brick(); brick = (np.clip(a, .004, 1), normal_from(h, 2.8), np.dstack([np.clip(.68 + .42 * blur(h, 2), .6, 1), np.clip(r, .05, 1), m]))
    return {"MT_Brick": brick, "MT_TrimMetal": sheet("MT_TrimMetal", trim_band, {"PAINT": .4, "STEEL": .5, "METAL": .4, "SOLDIER": 2.6, "DECK": 3.0, "LOUVER": 3.0}), "MT_RoofGround": sheet("MT_RoofGround", ground_band, {"LEAF": 3.0, "MULCH": 2.5}), "MT_Interior": tex_interior(), "MT_Signage": tex_signage()}


# ------------------------------------------------------------------------------------------------ Blender: materials, objects, export
def load_img(tmp, name, a, data):
    """Write the PNG to disk, load it, reload it from disk, then pack: generated buffers can embed black in 5.3."""
    p = tmp / f"{name}.png"; write_png(p, a); im = bpy.data.images.load(str(p)); im.name = name; im.colorspace_settings.name = "Non-Color" if data else "sRGB"; im.reload(); im.pack(); return im


GLASS = {"MT_GlassClear": ((.050, .062, .060), .26, .05)}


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
        if len(t) > 3: L(node(load_img(tmp, name + "_emission", t[3], False)), bs.inputs["Emission Color"]); bs.inputs["Emission Strength"].default_value = 1.8 if name == "MT_Signage" else .9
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
    root = bpy.data.objects.new("MtTaborMiddle_Markers", None); sc.objects.link(root)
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
OBJECTS = ("MtTabor_Building", "MtTabor_Roof", "MtTabor_Interior", "MtTabor_Site")
KINDS = {"BOX_": 35, "FLOOR_": 25, "PROP_": 20, "POLE_": 8}


def inside(P, x, z):
    c = False
    for (a, b), (d, e) in zip(P, np.roll(P, -1, 0)):
        if (b > z) != (e > z) and x < a + (z - b) * (d - a) / (e - b): c = not c
    return c


def edge_distance(P, x, z):
    q = np.array([x, z]); return min(float(np.linalg.norm(q - a - (b - a) * np.clip((q - a) @ (b - a) / ((b - a) @ (b - a)), 0, 1))) for a, b in zip(P, np.roll(P, -1, 0)))


def check_survey():
    """The roof masses have to reproduce the surveyed outline and the lidar heights; the brick has to sit just inside both."""
    both = either = 0; Y = []
    for x in np.arange(1372.3, 1494, .5):
        for z in np.arange(-1203.3, -1095, .5):
            s = inside(SURVEY, x, z) and not inside(COURT, x, z); y = roof_y(x, z); both += s and y > 0; either += s or y > 0
            if y > 0: Y.append(y)
            elif s: assert min(edge_distance(SURVEY, x, z), edge_distance(COURT, x, z)) < .9, f"hole in the roof at {x:.1f}, {z:.1f}"
    iou = both / either; Y = np.array(Y); print(f"survey: outline overlap {iou:.4f}; roof min/mean/max {Y.min():.2f} {Y.mean():.2f} {Y.max():.2f}, lidar {LIDAR_MIN:.2f} {LIDAR_MEAN:.2f} {LIDAR_MAX:.2f}")
    assert iou > .985 and abs(Y.min() - LIDAR_MIN) < .05 and abs(Y.max() - LIDAR_MAX) < .05 and abs(Y.mean() - LIDAR_MEAN) < .75
    for k, c in (("n", 1382.20), ("n", 1484.25), ("bar", 1375.20), ("bar", 1448.35), ("d", -1158.83), ("sw", -1097.75), ("se", -1100.85)):
        assert min(abs(GABLES[k][1] + OVER - c), abs(GABLES[k][2] - OVER - c)) < .04, f"gable {k} stands off its wall"
    for k, w in W.items():
        for t in (.1, .5, .9):
            x, z = w.xz(w.L * t, -.06); a, b = edge_distance(SURVEY, x, z), edge_distance(COURT, x, z); assert inside(SURVEY, x, z) and not inside(COURT, x, z) and min(a, b) < 1.75, (k, t, a, b); assert roof_y(x, z) > 0, k


def check_geometry():
    """Everything that can be proved without Blender. Returns the triangle count."""
    tris, stats, mats = 0, {}, {}; lo, hi = np.full(3, 1e9), np.full(3, -1e9)
    for (o, m), b in BUCKETS.items():
        v = np.array(b.v); assert np.isfinite(v).all() and np.isfinite(np.array(b.uv)).all(), (o, m); assert len(b.v) == len(b.uv) == len(b.c) and len(b.f) == len(b.s), (o, m)
        t = sum(len(f) - 2 for f in b.f); tris += t; stats[o] = stats.get(o, 0) + t; mats[m] = mats.get(m, 0) + t; lo, hi = np.minimum(lo, v.min(0)), np.maximum(hi, v.max(0)); assert min(np.linalg.norm(normal([v[i] for i in f])) for f in b.f) > 1e-7, (o, m, "degenerate face")
        if m != "MT_Brick": vv = np.array(b.uv)[:, 1]; assert vv.min() >= 0 and vv.max() <= 1, (o, m, "v leaves the sheet")
    print(f"grade {DEM_MIN:.2f}, skirt {Y_SKIRT:.2f}, floors {FN:.2f} / {FS:.2f}, eaves {EAVE_N:.2f} / {EAVE_S:.2f}"); print("triangles", stats, "total", tris); print("by material", mats)
    kinds = {k: sum(m[0].startswith(k) for m in MARK) for k in KINDS}; print("markers", len(MARK), kinds); print("bounds", lo.round(3), hi.round(3))
    assert set(stats) == set(OBJECTS) and set(mats) == set(MATS); check_survey(); check_bounds(lo, hi); assert sum(kinds.values()) == len(MARK) and all(kinds[k] >= n for k, n in KINDS.items()); check_markers(); assert MIN_TRIS <= tris <= MAX_TRIS, f"{tris} triangles"; return tris


def check_bounds(lo, hi):
    """The building stays on its survey; only steps, shrubs and the south walk reach past it."""
    w, n = SURVEY.min(0); e, s = SURVEY.max(0)
    for got, a, b, what in ((lo[0], w - 3.8, w + .3, "west"), (hi[0], e - .2, e + .3, "east"), (lo[2], STAIR[2] - .2, n, "north"), (hi[2], s, s + 2.0, "south"), (lo[1], Y_SKIRT - .01, Y_SKIRT + .01, "foundation"), (hi[1], LIDAR_MAX, LIDAR_MAX + 3.0, "top of the flue")): assert a <= got <= b, f"{what}: {got:.3f} outside {a:.3f} .. {b:.3f}"
    assert Y_SKIRT <= DEM_MIN - 1.199


def check_markers():
    """Every collider is a right-handed, unsheared box with real size, and the way from the sidewalk into the front hall is clear."""
    for n, p, R, s in MARK: assert np.allclose(R.T @ R, np.eye(3), atol=1e-6) and np.linalg.det(R) > .999 and min(s) > .01, n
    w = W["n_front"]; u = along(w, *ENTRY)[0] + 4.08; prev = walk(*w.xz(u, -1200.85 - STAIR[2] + .1))
    for d in np.arange(-1200.85 - STAIR[2] - .1, -LOBBY[2] + .6, -.12):
        best = -1e9; q = w.p(u, 0, d)
        for n, p, R, s in MARK:
            if n.startswith("FLOOR"):
                up = R[:, 1]; c = np.array(p) + up * s[1] / 2; y = c[1] - ((q[0] - c[0]) * up[0] + (q[2] - c[2]) * up[2]) / up[1]; l = np.abs(R.T @ (V(q[0], y, q[2]) - np.array(p))) - s / np.array(2.0)
                if y < FN + 1 and l.max() < 1e-6: best = max(best, y)
        assert abs(best - prev) < .20, f"the walk in jumps from {prev:.2f} to {best:.2f} at d = {d:.2f}"; prev = best; h = V(q[0], best + 1.15, q[2])
        for n, p, R, s in MARK:
            if n.startswith(("BOX_", "PROP_")): l = np.abs(R.T @ (h - np.array(p))) - np.array(s) / 2; assert not (l[0] < .25 and l[1] < .6 and l[2] < .25), f"{n} blocks the entrance at d = {d:.1f}"


def verify_glb(path):
    data = path.read_bytes(); n = struct.unpack_from("<I", data, 12)[0]; g = json.loads(data[20:20 + n]); blob_ = data[28 + n:]; tris, lo, hi = 0, np.full(3, 1e9), np.full(3, -1e9); names = {q["name"]: q for q in g["nodes"]}
    for q in (*OBJECTS, "MtTaborMiddle_Markers"): assert q in names, f"missing node {q}"
    kids = [g["nodes"][i]["name"] for i in names["MtTaborMiddle_Markers"]["children"]]; assert len(kids) == len(MARK) and all(sum(k.startswith(p) for k in kids) >= q for p, q in KINDS.items())
    for m in g["meshes"]:
        for p in m["primitives"]:
            a = g["accessors"][p["attributes"]["POSITION"]]; tris += g["accessors"][p["indices"]]["count"] // 3; lo, hi = np.minimum(lo, a["min"]), np.maximum(hi, a["max"]); mat = g["materials"][p["material"]]["name"]; assert "TEXCOORD_0" in p["attributes"] and ("COLOR_0" in p["attributes"] or mat in GLASS), mat
    check_bounds(lo, hi); assert MIN_TRIS <= tris <= MAX_TRIS, tris; mats = {m["name"]: m for m in g["materials"]}; assert set(mats) == set(MATS), sorted(mats)
    for k, (_, al, _) in GLASS.items(): assert mats[k]["alphaMode"] == "BLEND" and abs(mats[k]["pbrMetallicRoughness"]["baseColorFactor"][3] - al) < .01
    for k, m in mats.items():
        if k not in GLASS: assert "baseColorTexture" in m["pbrMetallicRoughness"] and "metallicRoughnessTexture" in m["pbrMetallicRoughness"] and "normalTexture" in m and "occlusionTexture" in m, f"{k} lost a map"
    for k in ("MT_Interior", "MT_Signage"): assert "emissiveTexture" in mats[k], k
    assert len(g["images"]) == 17, len(g["images"]); tmp = Path(tempfile.mkdtemp(prefix="mttabor_verify_"))
    try:
        for i, im in enumerate(g["images"]):
            bv = g["bufferViews"][im["bufferView"]]; raw = blob_[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]; assert raw[:8] == b"\x89PNG\r\n\x1a\n", im.get("name"); p = tmp / f"{i}.png"; p.write_bytes(raw); q = bpy.data.images.load(str(p)); q.colorspace_settings.name = "Non-Color"; a = np.empty(len(q.pixels), np.float32); q.pixels.foreach_get(a); a = a.reshape(-1, q.channels)[:, :3]
            print(f"  PNG {im.get('name', i):<26} {q.size[0]}x{q.size[1]}  max {a.max() * 255:.0f}  mean {a.mean() * 255:.0f}  {len(raw) / 1e6:.2f} MB"); assert tuple(q.size) == (N, N) and a.max() > .5 and a.std() > .005, f"{im.get('name')} is black, flat or the wrong size"; bpy.data.images.remove(q)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    print(f"RESULT {path.name}: {tris} tris, {len(mats)} materials, {len(g['images'])} PNGs, {len(kids)} markers, {len(data) / 1e6:.1f} MB, bounds {lo.round(2)} .. {hi.round(2)}")


# ------------------------------------------------------------------------------------------------ inspection sheet
VIEWS = [("ash_street_front", (1412.5, 69.6, -1224.5), (1404.5, 70.9, -1201.0), 24, 1.0), ("south_court", (1424.3, 71.3, -1097.6), (1411.5, 71.5, -1115.0), 21, 1.0),            # name, eye, target, lens, daylight; the second repeats the photograph
         ("aerial_southwest", (1345.0, 112.0, -1058.0), (1430.0, 69.0, -1152.0), 31, 1.0), ("dusk_entrance", (1408.2, 70.1, -1213.2), (1405.2, 71.2, -1201.0), 22, .10)]


def studio_ground():
    """Lawn, streets and sidewalk for the render only, draped on the DEM."""
    out = []; cut = lambda a, b, s: np.linspace(a, b, max(1, round(abs(b - a) / s)) + 1)
    for name, x0, x1, z0, z1, lift in (("Lawn", 1330, 1540, -1260, -1040, 0.0), ("Street", 1330, 1540, -1230, -1221, .05), ("Sidewalk", 1362, 1540, -1218, -1215.9, WALK), ("Street", 1376, 1496, -1096.2, -1068, .05), ("Street", 1449, 1491, -1140, -1096.2, .05)):
        X, Z = cut(x0, x1, 6), cut(z0, z1, 6); out += [(name, [(x, dem(x, z) + lift, z) for x, z in ((a, d), (b, d), (b, c), (a, c))]) for a, b in zip(X, X[1:]) for c, d in zip(Z, Z[1:])]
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
        cam.location = B(at); cam.rotation_euler = (B(to) - B(at)).to_track_quat("-Z", "Y").to_euler(); cam.data.lens = lens; rear = name.startswith("ash")
        so.rotation_euler = Vector(B((.55, -.70, .62) if rear else (.50, -.72, -.55))).to_track_quat("-Z", "Y").to_euler(); sun.energy = 3.4 if day > .5 else 0.0; bg.inputs[0].default_value = (.42, .55, .78, 1) if day > .5 else (.16, .20, .42, 1); bg.inputs[1].default_value = .9 if day > .5 else .35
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
    bpy.ops.wm.read_factory_settings(use_empty=True); build(); tmp = Path(tempfile.mkdtemp(prefix="mttabor_tex_"))
    try:
        to_objects(make_materials(tmp, textures())); OUT.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", export_yup=True, export_apply=False, export_image_format="AUTO", export_tangents=True, export_vertex_color="ACTIVE", export_all_vertex_colors=False, export_animations=False, export_cameras=False, export_lights=False)
        patch_glb(OUT); verify_glb(OUT)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    if RENDER: render_sheet(RENDER)


if __name__ == "__main__":
    main()
