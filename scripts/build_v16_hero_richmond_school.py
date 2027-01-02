#!/usr/bin/env python3
"""
V16  RICHMOND ELEMENTARY SCHOOL HERO  (2276 SE 41st Ave: 1S2E06CC-19500-B3 school, 1S2E06CC-19500-B2 cafeteria and gym)
------------------------------------------------------------------------------------------------------------------------
Blender --background --python scripts/build_v16_hero_richmond_school.py [-- --render /tmp/v16_hero_richmond_school_sheet] [--out x.glb]
python3 scripts/build_v16_hero_richmond_school.py --dry-run [--textures DIR]     geometry, budget, bounds, texture checks; no Blender

Sources (looked at, not invented):
  data/buildings.geojson             both surveyed rings (40 and 8 corners); lidar mean 49.1 ft, maximum 59.5 ft above grade
  godot_sim/data/sim_runtime.json    the DEM every wall, step, planter and post stands on
  PortlandMaps orthos 2014-2024      hips, valleys, flat infill, chimney, vents; the 2014 frame leans far enough to show the west
                                     walls, winter 2024 the east walls; winter shadows give the gym and infill heights
  PPS Historic Building Assessment   1908 photograph (bays, window rhythm); Thomas J. Jones, central and south units 1908, wing 1914
  web-strider.com/richmondjmp        school front in bloom; 2009 flagpole work (brickwork, belt course, planters, rails); mural pages
  dearliza.blog, 14 Jul 2020         main door and lettering straight on; each mural panel close up
  lynntakata.com, The Oregonian      four season panels, 4 x 14 ft, Lynn Takata with the students, 2008, "west wall of the cafeteria"

Where the brief and the photographs disagree, the photographs win. The 1908 frame school was refaced in 1953 in long buff
brick over a darker flashed-brick base, and it has no limestone arch: the door is a square recess under a thin dark canopy.
The roof is brown shingle since the 2024 re-roof, not slate grey, and has a sheet-metal ventilator instead of a cupola.
Over the door the bronze letters read RICHMOND and, below, its Japanese name. Asked for in the brief but not seen in any
photograph, and kept behind BRIEF_ADDITIONS: the long-form welcome banner on the blank north-wing pier and the bike staples.
Interpretation, because no photograph shows them: the north and south elevations of the wings (1908 rhythm, 1953 sash), the
inner walls over the infill roof, the gym's north and east openings, the alley gate, the flags on the two documented poles,
and every room behind the glass. The street cherries are left to the world's own tree system.

Geometry is authored in Godot world metres (x east, y up, z south) and exported 1:1, so the GLB mounts at Vector3.ZERO.
Collider volumes travel as empties under RichmondSchool_Markers (BOX_, FLOOR_, PROP_, POLE_; scale = size).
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
    if _py and "RICHMOND_REEXEC" not in os.environ:
        os.execve(str(_py[-1]), [str(_py[-1]), *sys.argv], {**os.environ, "RICHMOND_REEXEC": "1"})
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
OUT = arg("--out", ROOT / "godot_sim" / "assets_v4" / "v16_hero_richmond_school.glb").resolve()
RENDER = arg("--render")
BLDG_SCHOOL, BLDG_GYM = "1S2E06CC-19500-B3", "1S2E06CC-19500-B2"
MIN_TRIS, MAX_TRIS = 13000, 17500
BRIEF_ADDITIONS = True
N = 2048                                                # every texture is N x N
RNG = random.Random(2276)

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


def surveyed_rings():
    """Both footprints straight from the survey, through geo_utils.LocalProjection's constants. Left to right seen from outside."""
    lat0, lon0 = 45.510639853548, -122.62234398286; r = math.radians(lat0)
    k_lat = 111132.92 - 559.82 * math.cos(2 * r) + 1.175 * math.cos(4 * r); k_lon = 111412.84 * math.cos(r) - 93.5 * math.cos(3 * r)
    F = {f["properties"]["BLDG_ID"]: f for f in json.loads((ROOT / "data/buildings.geojson").read_text())["features"] if f["properties"]["BLDG_ID"] in (BLDG_SCHOOL, BLDG_GYM)}
    ring = lambda k: [((c[0] - lon0) * k_lon, -(c[1] - lat0) * k_lat) for c in F[k]["geometry"]["coordinates"][0][:-1]]
    S, G = ring(BLDG_SCHOOL), ring(BLDG_GYM); area = lambda P: sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(P, P[1:] + P[:1])) / 2
    assert (len(S), len(G)) == (40, 8) and area(S) < 0 and area(G) < 0, "the survey polygons changed"
    assert math.dist(S[4], (162.63, 436.73)) < .05 and math.dist(G[5], (164.23, 409.33)) < .05, "the survey rings start somewhere else"
    return S, G


SR, GR = surveyed_rings()
WALK = .26                                              # pbot_sidewalks_v4 lies this far above the DEM
walk = lambda x, z: dem(x, z) + WALK
DEM_MIN = min(dem(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t) for R in (SR, GR) for a, b in zip(R, R[1:] + R[:1]) for t in np.linspace(0, 1, 21))
Y_SKIRT = DEM_MIN - 1.20
Y_TER, F0 = 49.50, 49.80                                # entrance terrace, ground floor
Y_BELT, Y_BELT1 = 51.95, 52.40                          # soldier-course belt between the flashed base and the buff wall
F1, F2 = 52.60, 56.70                                   # upper floors
Y_E = 60.75                                             # eaves soffit: 12.2 m over the court
Y_R, SLOPE, OH = Y_E + .28, .60, .45                    # roof planes start here; pitch off the lidar maximum and the ortho hips
Y_BAY = Y_R + .75                                       # flat tops of the three projecting bays
Y_CAN, Y_CAN1 = 55.05, 55.38                            # entrance canopy
Y_LOW = 52.30                                           # one-storey infill on the playground side
Y_GE, Y_GA, Y_GL, Y_GX = 54.00, 54.75, 52.40, 51.60     # gym eaves, gym apex, kitchen wing, kitchen annex
LIDAR_MAX = (160.16 + 59.55) * .3048
W0, W1, W2 = (50.35, 51.86), (53.25, 55.45), (57.35, 59.55)   # sill and head of the three window rows


def srgb(r, g, b, k=1.0):
    f = lambda c: ((c / 255.0) / 12.92 if c <= 10.31 else ((c / 255.0 + 0.055) / 1.055) ** 2.4) * k
    return (f(r), f(g), f(b), 1.0)


WHITE = (1.0, 1.0, 1.0, 1.0)
BLACK, BRONZE, DKSTEEL, GUTTER = srgb(30, 31, 34), srgb(62, 54, 50), srgb(58, 60, 62), srgb(64, 52, 46)
ALU, GALV, SASH, BLIND = srgb(190, 192, 190), srgb(176, 180, 184), srgb(238, 240, 238), srgb(206, 186, 158)
RAIL, CEDARW, OFFWHITE, GREYST = srgb(112, 46, 38), srgb(176, 128, 82), srgb(232, 230, 224), srgb(108, 112, 114)
ORANGE, POLEW = srgb(226, 96, 34), srgb(206, 210, 214)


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
BRICK_M = 4.8                                           # a brick sheet tiles every 4.8 m: 72 courses of 16 Norman bricks
COURSE = BRICK_M / 72
# Trim bands run the full width and repeat along u. name: (pixel rows, metres tall, metres wide, repeats upwards)
TBANDS = {"SOLDIER": (160, .45, 4.8, False), "STEEL": (128, .30, 8.0, False), "METAL": (128, .30, 8.0, False), "PAINT": (160, .40, 8.0, False),
          "WOOD": (192, .60, 6.4, False), "LOUVER": (192, .60, 6.4, False), "PLINTH": (320, 1.2, 7.68, False), "STONE": (256, .60, 4.8, False),
          "RIB": (256, 1.0, 8.0, True), "BLIND": (256, 1.1, 8.8, False)}
GBANDS = {"SHINGLE": (832, 4.0, 9.84, True), "ROOF": (416, 2.0, 9.84, True), "CONC": (448, 3.0, 13.7, True), "TURF": (192, 1.5, 16.0, True), "LEAF": (160, .8, 10.24, True)}
IBANDS = {"FLOOR": (256, 3.0, 24.0, True), "CEIL": (128, 1.5, 24.0, True), "HALL": (64, 3.0, 24.0, False), "PLASTER": (64, 1.0, 24.0, False)}


def _rows(bands, total):
    y, out = 0, {}
    for k, b in bands.items():
        out[k] = (y, y + b[0]); y += b[0]
    assert y == total, y
    return out


SHEETS = {"RS_TrimMetal": (TBANDS, _rows(TBANDS, N)), "RS_RoofGround": (GBANDS, _rows(GBANDS, N)), "RS_Interior": (IBANDS, _rows(IBANDS, 512))}
BAND_OF = {k: m for m, (b, _) in SHEETS.items() for k in b}
BRICKS = {"BUFF": "RS_BrickBuff", "BASE": "RS_BrickFlashed"}
# Picture regions in pixels (x, y, w, h), y down. Interior pictures start below the interior bands.
IREG = {**{f"CLASS{i}": (1024 * (i % 2), 512 + 384 * (i // 2), 1024, 384) for i in range(4)}, "LOBBY": (0, 1280, 1024, 384), "STAGE": (1024, 1280, 1024, 384),
        "HALLMURAL": (0, 1664, 1024, 384), "OFFICE": (1024, 1664, 512, 384), "LIBRARY": (1536, 1664, 512, 384)}
SREG = {**{f"MURAL{i}": (352 * i, 0, 352, 1232) for i in range(4)}, "CRANE": (1408, 0, 320, 224), "HERON": (1728, 0, 320, 224), "LYNX": (1408, 224, 320, 224), "EAGLE": (1728, 224, 320, 224),
        "FLAG_US": (1408, 448, 416, 224), "FLAG_JP": (1408, 672, 320, 224), "BANNER": (1824, 448, 224, 784), "ADA": (1408, 896, 192, 192), "RULES": (1600, 896, 160, 208), "NOTICE": (1408, 1088, 160, 144),
        "DOORPAPER": (0, 1232, 256, 256), "BACKBOARD": (256, 1232, 352, 256), "VENT": (608, 1232, 320, 256), "POSTER0": (928, 1232, 192, 256), "POSTER1": (1120, 1232, 192, 256)}
SWATCH = {n: i for i, n in enumerate(["white", "warm", "black", "amber"])}
SW_Y = 1936                                             # row of flat glowing swatches, 64 px each
REGIONS = {**{k: ("RS_Interior", r) for k, r in IREG.items()}, **{k: ("RS_Signage", r) for k, r in SREG.items()}}
MATS = ("RS_BrickBuff", "RS_BrickFlashed", "RS_TrimMetal", "RS_RoofGround", "RS_Interior", "RS_Signage", "RS_GlassClear", "RS_ChainLink")
TILING = ("RS_BrickBuff", "RS_BrickFlashed", "RS_ChainLink")

# ------------------------------------------------------------------------------------------------ mesh buckets
BUCKETS, OBJ = {}, "Richmond_School"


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
    if name in BRICKS:                                  # courses line up all round the building: v is world height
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


def cutout(region, pts, uv, out, col=WHITE):
    """Flat picture on any simple outline. pts: 3D corners; uv: their place in the picture, 0..1, v up."""
    mat, (x, y, w, h) = REGIONS[region]; tri = earclip(uv); m = 1.5
    if normal([pts[i] for i in tri[0]]) @ np.array(out, float) < 0: tri = [t[::-1] for t in tri]
    emit(mat, pts, [((x + m + (w - 2 * m) * a) / N, 1 - (y + h - m - (h - 2 * m) * b) / N) for a, b in uv], col, tri)


def E(sw, pts, out=None, faces=None, smooth=False, col=WHITE):
    """Glowing polygon in one flat swatch colour."""
    pts = [V(*p) for p in pts]
    if out is not None and normal(pts) @ np.array(out, float) < 0: pts.reverse()
    emit("RS_Signage", pts, [((SWATCH[sw] * 64 + 32) / N, 1 - (SW_Y + 32) / N)] * len(pts), col, faces, smooth)


def glass(pts, out, mat="RS_GlassClear"):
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


# ------------------------------------------------------------------------------------------------ plan: walls and the roof frame
def turn(a, b):
    """+1 where wall b bends away from the viewer of wall a (outer corner), -1 at an inner corner, 0 when they run on."""
    k = float(b.u @ a.n); return 0 if abs(k) < .3 else (1 if k < 0 else -1)


SW_ = [Wall(a, b) for a, b in zip(SR, SR[1:] + SR[:1])]
GW_ = [Wall(a, b) for a, b in zip(GR, GR[1:] + GR[:1])]
ENDS = {id(w): (turn(R[i - 1], w), turn(w, R[(i + 1) % len(R)])) for R in (SW_, GW_) for i, w in enumerate(R)}
_O = V(*SR[4]); _X = unit(V(*SR[35]) - _O); _Z = V(-_X[1], _X[0])        # the whole school sits 1.2 degrees off the grid
ab = lambda p: (float((V(*p) - _O) @ _X), float((V(*p) - _O) @ _Z))
xz = lambda a, b: tuple(float(c) for c in _O + _X * a + _Z * b)
R3 = lambda a, b, y: V(xz(a, b)[0], y, xz(a, b)[1])
A = [ab(p) for p in SR]
NB = (A[6][0] - OH, A[32][0] + OH, A[1][1] - OH, A[7][1] + OH)            # eaves rectangles: north wing, its two end pavilions ...
NPW, NPE = (A[4][0] - OH, A[3][0] + OH, A[4][1] - OH, A[5][1] + OH), (A[36][0] - OH, A[35][0] + OH, A[35][1] - OH, A[34][1] + OH)
SB = (A[14][0] - OH, A[28][0] + OH, A[14][1] - OH, A[19][1] + OH)
SPW, SPE = (A[16][0] - OH, A[18][0] + OH, A[16][1] - OH, A[17][1] + OH), (A[25][0] - OH, A[26][0] + OH, A[27][1] - OH, A[26][1] + OH)
CW, CR, CE, CX = A[8][0] - OH, ab((185.35, 466))[0], ab((192.6, 466))[0], ab((200.4, 466))[0]      # centre block: west eave, ridge, flat roof edge, east wall
CB0, CB1 = ab((203.7, 461.6))[1], ab((203.7, 469.6))[1]; CBX = CX + 3.3                            # its stair bay over the infill
BN, BS = A[7][1], A[14][1]                                                # courtyard faces of the two wings


def roof_h(a, b):
    """Height of the hipped roofs above Y_R at a plan point: the highest of the overlapping hips."""
    h = max(min(a - r[0], r[1] - a, b - r[2], r[3] - b) for r in (NB, NPW, NPE, SB, SPW, SPE))
    if NB[3] - 7 < b < SB[2] + 7 and CW < a < CE: h = max(h, min(a - CW, CE - a))
    return max(h, 0) * SLOPE


# ------------------------------------------------------------------------------------------------ markers
MARK = []


def mark(kind, pos, R=None, scale=(1, 1, 1)):
    MARK.append((f"{kind}_{len(MARK):03d}", tuple(map(float, pos)), np.eye(3) if R is None else np.array(R, float), tuple(map(float, scale))))


def solid(w, u0, u1, v0, v1, d0, d1, kind="BOX"):
    mark(kind, w.p((u0 + u1) / 2, (v0 + v1) / 2, (d0 + d1) / 2), np.c_[w.u, UP, w.n], (u1 - u0, v1 - v0, d1 - d0))


# ------------------------------------------------------------------------------------------------ outlines: ear clipping and raised letters
def area2(p): return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(p, list(p[1:]) + [p[0]])) / 2


def earclip(P):
    """Triangles (counter-clockwise index triples) of a simple polygon."""
    I = list(range(len(P))); out = []; I = I[::-1] if area2(P) < 0 else I; X = lambda a, b, c: (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    while len(I) > 3:
        best = None
        for k in range(len(I)):
            i, j, l = I[k - 1], I[k], I[(k + 1) % len(I)]; a, b, c = P[i], P[j], P[l]; s = X(a, b, c)
            if s <= 1e-12: continue
            if any(X(a, b, P[q]) >= 0 and X(b, c, P[q]) >= 0 and X(c, a, P[q]) >= 0 for q in I if q not in (i, j, l) and min(math.dist(P[q], t) for t in (a, b, c)) > 1e-9): continue
            quality = s / max(math.dist(a, b), math.dist(b, c), math.dist(c, a)) ** 2
            if best is None or quality > best[0]: best = (quality, k, (i, j, l))
        if best is None: k = min(range(len(I)), key=lambda k: abs(X(P[I[k - 1]], P[I[k]], P[I[(k + 1) % len(I)]]))); I.pop(k); continue
        out.append(best[2]); I.pop(best[1])
    return out + [tuple(I)]


def _inside(q, P):
    c = False
    for (x0, y0), (x1, y1) in zip(P, P[1:] + P[:1]):
        if (y0 > q[1]) != (y1 > q[1]) and q[0] < (x1 - x0) * (q[1] - y0) / (y1 - y0) + x0: c = not c
    return c


def _cross(a, b, c, d):
    o = lambda p, q, r: (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]); return o(a, b, c) * o(a, b, d) < -1e-15 and o(c, d, a) * o(c, d, b) < -1e-15


def shapes(polys):
    """Group outlines into solids: [(outer, [holes])], outers counter-clockwise, near-collinear points dropped."""
    Q = []
    for p in polys:
        p = [tuple(map(float, q)) for q in p]; p = [q for i, q in enumerate(p) if math.dist(q, p[i - 1]) > 1e-4]
        p = [q for i, q in enumerate(p) if abs(area2([p[i - 1], q, p[(i + 1) % len(p)]])) > 4e-6]
        if len(p) > 2 and abs(area2(p)) > 1e-5: Q.append(p)
    depth = [sum(_inside(p[0], q) for q in Q if q is not p) for p in Q]; ccw = lambda p, s: p if area2(p) * s > 0 else p[::-1]
    return [(ccw(p, 1), [ccw(h, -1) for h, e in zip(Q, depth) if e == d + 1 and _inside(h[0], p)]) for p, d in zip(Q, depth) if d % 2 == 0]


def bridge(outer, holes):
    """One simple outline running out to every hole and back."""
    P = list(outer)
    for n, h in enumerate(sorted(holes, key=lambda h: -max(q[0] for q in h))):
        rest = [q for k in sorted(holes, key=lambda h: -max(q[0] for q in h))[n:] for q in zip(k, k[1:] + k[:1])]; edges = list(zip(P, P[1:] + P[:1])) + rest
        _, i, j = min((math.dist(a, b), i, j) for i, a in enumerate(P) for j, b in enumerate(h) if not any(_cross(a, b, c, d) for c, d in edges)); P = P[:i + 1] + h[j:] + h[:j + 1] + P[i:]
    return P


def raised(key, text, w, c, vmid, height, width, d0, d1, col, steps=3):
    """Cast letters standing off a wall: real outlines, extruded from depth d0 to d1."""
    f = font(key); P = f.outline(text, 0, steps); q = np.concatenate(P); k = height / (q[:, 1].max() - q[:, 1].min()); tr = (width / k - (q[:, 0].max() - q[:, 0].min())) / max(len(text) - 1, 1)
    P = f.outline(text, tr, steps); q = np.concatenate(P); mid = (q.max(0) + q.min(0)) / 2; at = lambda p, d: w.p(c + (p[0] - mid[0]) * k, vmid + (p[1] - mid[1]) * k, d)
    for outer, holes in shapes(P):
        B = bridge(outer, holes)
        for t in earclip(B): T("PAINT", [at(B[i], d1) for i in t], col, w.n)
        for ring in [outer, *holes]:
            for a, b in zip(ring, ring[1:] + ring[:1]): T("PAINT", [at(a, d0), at(b, d0), at(b, d1), at(a, d1)], mul(col, .8), w.u * (b[1] - a[1]) - UP * (b[0] - a[0]))


# ------------------------------------------------------------------------------------------------ facade parts
def grade(w, n=6): g = [walk(*w.xz(w.L * i / n)) for i in range(n + 1)]; return min(g), max(g)


def room(w, u0, u1, v0, v1, z, region, sub=None, d=-.16):
    """Lit room behind a window: picture wall, floor, ceiling with its light strips, two side walls."""
    if sub is None: k = min(1.0, (u1 - u0) / (v1 - v0) * 384 / 1024); o = RNG.uniform(0, 1 - k); sub = (o, 0, o + k, 1)
    S(region, w.r(u0, u1, v0, v1, -z), sub=sub)
    T("FLOOR", [w.p(u0, v0, d), w.p(u1, v0, d), w.p(u1, v0, -z), w.p(u0, v0, -z)], WHITE, UP); T("CEIL", [w.p(u0, v1, d), w.p(u1, v1, d), w.p(u1, v1, -z), w.p(u0, v1, -z)], WHITE, -UP)
    for u, o in ((u0, w.u), (u1, -w.u)): T("PLASTER", [w.p(u, v0, d), w.p(u, v0, -z), w.p(u, v1, -z), w.p(u, v1, d)], WHITE, o)


def window(w, h, n=1, brick="BUFF", panel=.46, vents=()):
    """The 1953 sash seen in every photograph: white frame, opaque tan panel above, two-light sash below, n units in a ribbon."""
    u0, u1, v0, v1 = h; d, f = -.15, .07; w.reveal(brick, h, .17, mul(WHITE, .94), sill=False); ub = (u1 - u0) / n
    w.b("PAINT", u0 - .05, u1 + .05, v0 - .06, v0 + .02, -.17, .05, SASH, ends=False, bottom=True)
    q = lambda a, b, lo, hi, e=.045, col=SASH: w.q("PAINT", a, b, lo, hi, d + e, col)
    q(u0, u0 + f, v0, v1); q(u1 - f, u1, v0, v1); q(u0 + f, u1 - f, v1 - f, v1); q(u0 + f, u1 - f, v0 + .02, v0 + f)
    vp = v1 - (v1 - v0) * panel
    if panel: w.q("BLIND", u0 + f, u1 - f, vp, v1 - f, d + .01, BLIND); w.b("PAINT", u0 + f, u1 - f, vp - .05, vp + .02, d, d + .05, SASH, ends=False, top=False, bottom=True)
    glass(w.r(u0 + f, u1 - f, v0 + f, vp - .05 if panel else v1 - f, d), w.n); vm = v0 + (vp - v0) * .52; q(u0 + f, u1 - f, vm - .02, vm + .025, .02)
    for i in range(1, n): w.b("PAINT", u0 + i * ub - .06, u0 + i * ub + .06, v0 + .02, v1 - .02, d - .02, d + .07, SASH, top=False)
    for i in range(n): c = u0 + (i + .5) * ub; q(c - .018, c + .018, v0 + f, vm - .02, .018)
    for i in vents: a = u0 + i * ub + .10; S("VENT", w.r(a, a + ub - .2, v1 - f - .40, v1 - f - .03, d + .03))


def doors(w, c, v0, width=1.9, h=2.25, brick="BASE", col=BRONZE, region="LOBBY", deep=2.2):
    """Glazed double doors in a shallow reveal. Returns the opening."""
    a, b, t = c - width / 2, c + width / 2, v0 + h; o = (a, b, v0, t); d = -.20; w.reveal(brick, o, .22, sill=False); f = .06
    for u in (a, c - f / 2, b - f): w.b("METAL", u, u + f, v0, t, d - .04, d + .03, col, top=False)
    w.q("METAL", a, b, t - .08, t, d + .032, col); w.q("METAL", a, b, v0, v0 + .85, d + .005, col); w.q("METAL", a + f, b - f, v0 + 1.02, v0 + 1.08, d + .04, ALU); glass(w.r(a + f, b - f, v0 + .85, t - .08, d), w.n)
    room(w, a - .4, b + .4, v0, t + .3, deep, region, d=d - .05); return o


def eaves(w, e0, e1):
    w.run("PAINT", [(0, Y_E), (OH, Y_E)], e0, e1, mul(OFFWHITE, .8)); w.run("STEEL", [(OH, Y_E), (OH + .09, Y_E + .05), (OH + .09, Y_R), (OH - .03, Y_R)], e0, e1, GUTTER)


def belt(w, e0, e1):
    w.run("BASE", [(0, Y_BELT), (.05, Y_BELT)], e0, e1, mul(WHITE, .7)); w.run("SOLDIER", [(.05, Y_BELT), (.05, Y_BELT1)], e0, e1); w.run("BASE", [(.05, Y_BELT1), (0, Y_BELT1 + .01)], e0, e1)


def plinth(w, e0, e1, h=.12):
    g = grade(w)[1] + h; w.run("PLINTH", [(.03, Y_SKIRT), (.03, g), (0, g + .01)], e0, e1)


ROOMS = iter([f"CLASS{k}" for k in (0, 1, 2, 3)] * 99)


def facade(w, rows, depth=3.0, top=Y_E, extra=(), lo=None, ends=None, skirt=True, room_lim=None):
    """Flashed base, belt course and buff wall with every window really cut out. rows: {floor: [(centre, width, units)]}."""
    lo = grade(w)[0] - .06 if lo is None else lo; e = ENDS[id(w)] if ends is None else ends; H = {k: [(c - b / 2, c + b / 2, *(W0, W1, W2)[k]) for c, b, n in r] for k, r in rows.items()}
    if lo < Y_BELT: w.skin("BASE", 0, w.L, lo, Y_BELT, H.get(0, []) + list(extra)); belt(w, *e)
    w.skin("BUFF", 0, w.L, max(Y_BELT1, lo) if lo < Y_BELT else lo, top, H.get(1, []) + H.get(2, []))
    if skirt: plinth(w, *e)
    for k, r in rows.items():
        for (c, b, n), h in zip(r, H[k]): window(w, h, n, "BASE" if k == 0 else "BUFF", .46 if k else .40)
        v0, v1 = ((F0, 52.5), (F1, F1 + 3.35), (F2, F2 + 3.35))[k]; single = [h for h, (c, b, n) in zip(H[k], r) if n == 1]
        groups = [(h[0], h[1]) for h, (c, b, n) in zip(H[k], r) if n > 1] + ([(min(h[0] for h in single), max(h[1] for h in single))] if single else [])
        for a, b in groups: a, b = a - .35, b + .35; a, b = (max(a, room_lim[0]), min(b, room_lim[1])) if room_lim else (a, b); room(w, a, b, v0, v1, depth, next(ROOMS))


def bay(i0, i1, i2, rows, back, extra=(), belted=True, lower=None):
    """Projecting flat-topped bay. Its side walls run on into the hipped roof behind."""
    f = SW_[i1]; s0, s1 = Wall(tuple(V(*SR[i0]) - SW_[i0].u[[0, 2]] * 1.4), SR[i0 + 1]), Wall(SR[i2], tuple(V(*SR[(i2 + 1) % 40]) + SW_[i2].u[[0, 2]] * 1.4)); t = Y_BAY - .36
    facade(f, rows, top=t, extra=extra, ends=(1, 1)) if lower is None else lower(f, t)
    for s, e, lo in ((s0, (0, 1), (1.4, s0.L)), (s1, (1, 0), (0, s1.L - 1.4))):
        g = Wall(s.xz(lo[0]), s.xz(lo[1])); split = Y_CAN1 if lower else Y_BELT1; g.skin("BASE", 0, g.L, grade(g)[0] - .06, split if lower else Y_BELT); g.skin("BUFF", 0, g.L, split, t); s.q("BUFF", *((0, 1.4) if s is s0 else (s.L - 1.4, s.L)), Y_E - .05, t)
        plinth(g, *e)
        if belted: belt(g, *e)
        s.run("PAINT", [(0, t), (.34, t)], *e, mul(OFFWHITE, .7)); s.run("STEEL", [(.34, t), (.34, Y_BAY), (-.12, Y_BAY + .02)], *e, GUTTER)
    f.run("PAINT", [(0, t), (.34, t)], 1, 1, mul(OFFWHITE, .7)); f.run("STEEL", [(.34, t), (.34, Y_BAY), (-.12, Y_BAY + .02)], 1, 1, GUTTER)
    T("ROOF", [f.p(.1, Y_BAY, -.1), f.p(f.L - .1, Y_BAY, -.1), f.p(f.L - .1, Y_BAY, -back), f.p(.1, Y_BAY, -back)], WHITE, UP)


def vestibule(w, u0, u1, proj, top, door=True, col=BRONZE, region="LOBBY"):
    """Small flat-roofed brick porch against a wall, doors on its outer face."""
    f, l, r = Wall(w.xz(u0, proj), w.xz(u1, proj)), Wall(w.xz(u0), w.xz(u0, proj)), Wall(w.xz(u1, proj), w.xz(u1)); v = walk(*f.xz(f.L / 2)) + .06; g = min(grade(k)[0] for k in (f, l, r)) - .06
    o = doors(f, f.L / 2, v, min(1.9, f.L - .7), 2.25, col=col, region=region, deep=proj - .1); f.skin("BASE", 0, f.L, g, top - .3, [(o[0], o[1], g, o[3])])
    for k, e in ((f, (1, 1)), (l, (0, 1)), (r, (1, 0))):
        if k is not f: k.skin("BASE", 0, k.L, g, top - .3)
        k.run("STEEL", [(0, top - .3), (.16, top - .3), (.16, top), (-.1, top + .02)], *e, GUTTER); k.run("PLINTH", [(.02, Y_SKIRT), (.02, v - .03), (-.25, v - .01)], *e)
    T("ROOF", [w.p(u0 + .05, top, 0), w.p(u1 - .05, top, 0), w.p(u1 - .05, top, proj - .05), w.p(u0 + .05, top, proj - .05)], WHITE, UP)
    solid(w, u0, u1, Y_SKIRT, top, -.1, proj); return f


# ------------------------------------------------------------------------------------------------ the school
def entrance(w, top):
    """West bay: flashed piers, recessed buff portal, thin dark canopy, four-light ribbon window above."""
    c, L = w.L / 2, w.L; lo = Y_TER - .10; a, b = c - 2.08, c + 2.08; ra, rb, rh = c - 1.68, c + 1.68, 53.15; g = grade(w)[0] - .06
    w.skin("BASE", 0, L, g, Y_CAN, [(a, b, lo, Y_CAN)]); w.reveal("BASE", (a, b, lo, Y_CAN), .22, sill=False, head=False); w.skin("BUFF", a, b, lo, Y_CAN, [(ra, rb, lo, rh)], d=-.22)
    T("PAINT", [w.p(a, Y_CAN, -.22), w.p(b, Y_CAN, -.22), w.p(b, Y_CAN, 0), w.p(a, Y_CAN, 0)], mul(DKSTEEL, .6), -UP)
    D = -1.70                                           # the porch: brick returns, plaster soffit, two steps
    for u, o in ((ra, w.u), (rb, -w.u)): T("BUFF", [w.p(u, lo, -.22), w.p(u, lo, D), w.p(u, rh, D), w.p(u, rh, -.22)], mul(WHITE, .85), o)
    T("PAINT", [w.p(ra, rh, -.22), w.p(rb, rh, -.22), w.p(rb, rh, D), w.p(ra, rh, D)], mul(OFFWHITE, .55), -UP); E("warm", [w.p(c + x, rh - .03, -.95 + z) for x, z in ((-.18, -.18), (.18, -.18), (.18, .18), (-.18, .18))], -UP)
    w.b("STONE", a - .05, b + .05, lo, Y_TER + .15, -.2, .36, WHITE); w.b("STONE", ra, rb, lo, F0, D, -.10, WHITE, ends=False)
    f = lambda u0, u1, v0, v1, e=True: w.b("METAL", u0, u1, v0, v1, D - .05, D + .06, ALU, ends=e, top=not e, bottom=not e); t0 = F0 + 2.18; sl = .50; x = [ra, ra + sl, c, rb - sl, rb]
    for u, k in ((ra, .06), (x[1] - .04, .08), (x[3] - .04, .08), (rb - .06, .06)): f(u, u + k, F0, rh)
    f(ra, rb, t0, t0 + .09, False); f(ra, rb, rh - .07, rh, False); glass(w.r(ra, rb, t0 + .09, rh - .07, D), w.n)
    for p, q in ((ra + .06, x[1] - .04), (x[3] + .04, rb - .06)): w.q("METAL", p, q, F0, F0 + .92, D + .02, ALU); glass(w.r(p, q, F0 + .92, t0, D), w.n)
    for p, q in ((x[1] + .04, c - .01), (c + .01, x[3] - .04)):
        w.q("METAL", p, q, F0 + .02, F0 + .95, D + .03, mul(ALU, .9)); w.q("METAL", p, p + .10, F0 + .95, t0, D + .03, mul(ALU, .9)); w.q("METAL", q - .10, q, F0 + .95, t0, D + .03, mul(ALU, .9)); w.q("METAL", p + .1, q - .1, t0 - .10, t0, D + .03, mul(ALU, .9)); glass(w.r(p + .10, q - .10, F0 + .95, t0 - .10, D + .01), w.n)
        m = (p + q) / 2; S("DOORPAPER", w.r(m - .27, m + .27, F0 + .26, F0 + .80, D + .04)); h = c - .10 if p < c - .5 else c + .10; w.b("METAL", h - .02, h + .02, F0 + .95, F0 + 1.15, D + .03, D + .09, DKSTEEL)
    for p, q, reg in ((ra + .10, ra + .36, "POSTER0"), (rb - .36, rb - .10, "POSTER1")): S(reg, w.r(p, q, F0 + 1.15, F0 + 1.50, D + .012))
    # the hall behind the doors: tiled floor, green dado, students' mural and a glazed trophy case
    z, h0, h1, v1 = -8.2, c - 3.0, c + 3.0, 53.4
    S("LOBBY", w.r(h0, h1, F0, v1, z), sub=(.1, 0, .72, 1)); T("FLOOR", [w.p(h0, F0, D), w.p(h1, F0, D), w.p(h1, F0, z), w.p(h0, F0, z)], WHITE, UP); T("CEIL", [w.p(h0, v1, D), w.p(h1, v1, D), w.p(h1, v1, z), w.p(h0, v1, z)], WHITE, -UP)
    S("HALLMURAL", [w.p(h1, F0, z), w.p(h1, F0, D - .05), w.p(h1, v1, D - .05), w.p(h1, v1, z)]); T("HALL", [w.p(h0, F0, D), w.p(h0, F0, z), w.p(h0, v1, z), w.p(h0, v1, D)], WHITE, w.u)
    for p, q, o in ((h0, ra, 1), (rb, h1, 1)): w.q("PLASTER", p, q, F0, v1, D - .05, back=True)
    w.b("WOOD", h0 + .02, h0 + .5, F0, F0 + .7, z + 1.6, z + 4.4, CEDARW); T("WOOD", [w.p(h0 + .5, F0, z + 1.6), w.p(h0 + .5, F0, z + 4.4), w.p(h0 + .5, F0 + .7, z + 4.4), w.p(h0 + .5, F0 + .7, z + 1.6)], CEDARW, w.u)
    S("LIBRARY", [w.p(h0 + .1, F0 + .7, z + 4.4), w.p(h0 + .1, F0 + .7, z + 1.6), w.p(h0 + .1, F0 + 2.2, z + 1.6), w.p(h0 + .1, F0 + 2.2, z + 4.4)])
    for k in (.35, .65): S("POSTER1" if k < .5 else "POSTER0", w.r(h0 + 6 * k - .3, h0 + 6 * k + .3, F0 + 1.3, F0 + 2.1, z + .03))
    # canopy, window, lettering
    w.run("PAINT", [(0, Y_CAN), (.55, Y_CAN)], 1, 1, mul(DKSTEEL, .6)); w.run("STEEL", [(.55, Y_CAN), (.55, Y_CAN + .12), (.60, Y_CAN + .12), (.60, Y_CAN1), (0, Y_CAN1 + .06)], 1, 1, BLACK)
    h = (c - 2.75, c + 2.75, W2[0], W2[1] + .15); w.skin("BUFF", 0, L, Y_CAN1, top, [h]); window(w, h, 4, vents=(0, 3)); room(w, h[0] - .3, h[1] + .3, F2, F2 + 3.4, 2.8, "CLASS1"); plinth(w, 1, 1)
    raised("deco", "RICHMOND", w, c, 54.06, .30, 2.44, -.205, -.15, BRONZE); raised("jp", "リッチモンド小学校", w, c, 53.62, .27, 2.94, -.205, -.165, BRONZE, 2); raised("deco", "2276", w, c + 3.35, 52.72, .21, .74, .015, .05, BRONZE, 2)
    S("RULES", w.r(ra - .36, ra - .06, F0 + 2.10, F0 + 2.49, -.205)); S("NOTICE", w.r(rb + .08, rb + .36, F0 + 1.80, F0 + 2.05, -.205))


def build_school():
    global OBJ
    OBJ = "Richmond_School"
    quad, pair, tri = (4.2, 6.2, 4), (10.55, 2.9, 2), (4.75, 5.5, 3); mir = lambda r, L: [(L - c, b, n) for c, b, n in r]; all3 = lambda r: {0: [(c, b * .88, n) for c, b, n in r], 1: r, 2: r}
    for i, r in ((1, [quad, pair]), (23, [quad, pair]), (19, mir([quad, pair], SW_[19].L)), (37, mir([quad, pair], SW_[37].L))): facade(SW_[i], all3(r))
    for i in (3, 35, 17, 25): facade(SW_[i], all3([(SW_[i].L / 2, 5.5, 3)]), depth=1.35)
    facade(SW_[4], all3([(5.6, 7.6, 4)])); facade(SW_[16], all3([(5.55, 7.0, 4)]))                                  # the two ends facing 41st
    single = lambda ks: [(1.7 + 2.93 * k, 1.35, 1) for k in ks]
    facade(SW_[7], all3(single(range(5)))); facade(SW_[13], {0: single(range(1, 5)), 1: single(range(5)), 2: single(range(5))}, room_lim=(.5, 14.1))     # courtyard faces of the wings
    for i, c, low in ((8, 3.95, [(2.2, 1.35, 1), (5.7, 1.35, 1)]), (12, 4.15, [(1.9, 1.35, 1)])): facade(SW_[i], {0: low, 1: [(c, 6.2, 4)], 2: [(c, 6.2, 4)]})
    for i in (26, 34): facade(SW_[i], all3([(SW_[i].L / 2 + 2.15 * (k - 1.5), 1.4, 1) for k in range(4)]))                                             # playground ends
    for i in (28, 32): facade(SW_[i], {1: [(2.2, 1.2, 1)], 2: [(2.2, 1.2, 1)]}, depth=.8)
    facade(SW_[14], {0: [(1.3, .8, 1), (3.05, .8, 1)], 1: [(1.3, .8, 1), (3.05, .8, 1)]}, depth=.7); facade(SW_[6], {})
    for i in (2, 5, 15, 18, 24, 27, 33, 36): facade(SW_[i], {})
    bay(9, 10, 11, None, 3.25, belted=False, lower=entrance)
    n, s = SW_[39], SW_[21]; gn, gs = grade(n)[1] + .06, grade(s)[1] + .06; u = (n.L / 2, s.L / 2)
    o = doors(n, u[0], gn, region="OFFICE"); bay(38, 39, 0, {1: [(u[0], 5.4, 4)], 2: [(u[0], 5.4, 4)]}, 2.35, [(o[0], o[1], grade(n)[0] - .06, o[3])])
    o = doors(s, u[1], gs); bay(20, 21, 22, {1: [(u[1], 5.4, 4)], 2: [(u[1], 5.4, 4)]}, 2.75, [(o[0], o[1], grade(s)[0] - .06, o[3])])
    s.b("STEEL", u[1] - 2.9, u[1] + 2.9, gs + 2.55, gs + 2.80, 0, 2.0, GUTTER, bottom=True)                                                            # flat canopy over the field door
    for k in (-2.7, 2.7): p = s.p(u[1] + k, gs - .1, 1.85); tube("METAL", p, p + UP * 2.66, .05, .05, 6, BRONZE); mark("POLE", p, None, (.2, 2.6, .2))
    for w, k in ((n, u[0]), (s, u[1])): w.b("STONE", k - 1.2, k + 1.2, Y_SKIRT, grade(w)[1] + .05, 0, 1.3 if w is n else 2.0, WHITE)
    # walls over the infill: wings, centre block with its stair bay
    cn, cs = xz(CX, BN), xz(CX, BS); ni, si = Wall(cn, SR[32]), Wall(SR[29], cs); facade(ni, {2: [(2.6 + 3.4 * k, 1.35, 1) for k in range(4)]}, lo=Y_LOW - .14, ends=(0, 1), skirt=False); facade(si, {2: [(2.6 + 3.4 * k, 1.35, 1) for k in range(4)]}, lo=Y_LOW - .14, ends=(1, 0), skirt=False)
    P = [cs, xz(CX, CB1), xz(CBX, CB1), xz(CBX, CB0), xz(CX, CB0), cn]; E_ = [Wall(a, b) for a, b in zip(P, P[1:])]; ks = lambda L, n: [(L / 2 + (k - (n - 1) / 2) * 1.62, 1.05, 1) for k in range(n)]; t = Y_R + .30
    for i, w in enumerate(E_):
        e = (0 if i == 0 else turn(E_[i - 1], w), 0 if i == 4 else turn(w, E_[i + 1])); r = ks(w.L, {0: 5, 2: 4, 4: 5}.get(i, 0)); facade(w, {1: r, 2: r} if r else {}, top=t, lo=Y_LOW - .14, ends=e, skirt=False, depth=2.4)
        w.run("STEEL", [(0, t), (.06, t), (.06, t + .14), (-.28, t + .16), (-.28, Y_R)], *e, OFFWHITE)
    T("ROOF", [R3(CE, NB[3], Y_R + .02), R3(CX - .2, NB[3], Y_R + .02), R3(CX - .2, SB[2], Y_R + .02), R3(CE, SB[2], Y_R + .02)], WHITE, UP); T("ROOF", [R3(CX - .2, CB0 + .2, Y_R + .02), R3(CBX - .2, CB0 + .2, Y_R + .02), R3(CBX - .2, CB1 - .2, Y_R + .02), R3(CX - .2, CB1 - .2, Y_R + .02)], WHITE, UP)
    # one-storey infill facing the playground: brick piers and nine bays, doors in the middle
    w = SW_[30]; L = w.L; p = L / 9; lo = grade(w)[0] - .06; H = [(p * (k + .5) - 1.1, p * (k + .5) + 1.1, 49.95, 51.62) for k in range(9) if k != 4]; v = grade(w)[1] + .05; o = doors(w, L / 2, v, region="STAGE")
    w.skin("BASE", 0, L, lo, Y_LOW, H + [(o[0], o[1], lo, o[3])]); plinth(w, 0, 0, .04); [window(w, h, 2, "BASE", .0) for h in H]; room(w, .4, 4 * p - .2, 49.3, 52.1, 4.5, "STAGE", (0, 0, 1, 1)); room(w, 5 * p + .2, L - .4, 49.3, 52.1, 4.5, "CLASS2", (0, 0, 1, 1))
    for k in range(10): u0 = min(max(k * p - .22, .0), L - .44); w.b("BASE", u0, u0 + .44, lo, Y_LOW + .1, 0, .22, mul(WHITE, .96), top=False)
    w.run("STEEL", [(0, Y_LOW), (.28, Y_LOW), (.28, Y_LOW + .18), (-.3, Y_LOW + .2), (-.3, Y_LOW - .2)], 0, 0, OFFWHITE)
    for i in (29, 31): SW_[i].skin("BASE", 0, SW_[i].L, grade(SW_[i])[0] - .06, Y_LOW + .18); plinth(SW_[i], *ENDS[id(SW_[i])], .04)
    a1 = (A[30][0] + A[31][0]) / 2 - .25; T("ROOF", [R3(CX - .3, BN - .35, Y_LOW - .1), R3(a1, BN - .35, Y_LOW - .1), R3(a1, BS + .35, Y_LOW - .1), R3(CX - .3, BS + .35, Y_LOW - .1)], WHITE, UP)
    c = R3(*ab((207.55, 465.85)), Y_LOW + .3); box("METAL", c, (3.3, .9, 9.3), OFFWHITE, R=np.c_[V(_X[0], 0, _X[1]), UP, V(_Z[0], 0, _Z[1])], skip="bt"); T("ROOF", [c + V(x, .452, z) for x, z in ((-1.65, 4.65), (1.65, 4.65), (1.65, -4.65), (-1.65, -4.65))], WHITE, UP)
    # low porches: accessible entrance in the court, two playground stair doors
    vestibule(SW_[12], 4.55, SW_[12].L - .02, 2.62, 52.25, region="OFFICE"); vestibule(SW_[32], .15, SW_[32].L - .15, 2.35, 52.35); vestibule(SW_[28], .15, SW_[28].L - .15, 2.35, 52.35)
    f = Wall(SW_[12].xz(4.55, 2.62), SW_[12].xz(SW_[12].L - .02, 2.62)); S("ADA", f.r(.12, .40, 50.35, 50.63, .012))
    for i, u in ((4, .35), (6, 4.1), (7, 6.1), (14, .3), (16, 11.3), (26, .3), (34, 11.2), (19, 12.6), (1, 12.7)):                                      # dark downspouts, as on every photographed corner
        w = SW_[i]; x = w.p(u, 0, .09); tube("STEEL", x + UP * (grade(w)[0] + .05), x + UP * (Y_E + .05), .05, .05, 5, GUTTER)


def hip(r):
    """Hipped roof over an eaves rectangle in the building frame: four planes and a ridge cap."""
    a0, a1, b0, b1 = r; k = min(a1 - a0, b1 - b0) / 2; h = Y_R + k * SLOPE; P = lambda a, b, y=Y_R: R3(a, b, y)
    q0, q1 = ((a0 + k, (b0 + b1) / 2), (a1 - k, (b0 + b1) / 2)) if a1 - a0 > b1 - b0 else (((a0 + a1) / 2, b0 + k), ((a0 + a1) / 2, b1 - k)); C = [(a0, b0), (a1, b0), (a1, b1), (a0, b1)]; long = a1 - a0 > b1 - b0
    faces = ([C[0], C[1], q1, q0], [C[1], C[2], q1], [C[2], C[3], q0, q1], [C[3], C[0], q0]) if long else ([C[0], C[1], q0], [C[1], C[2], q1, q0], [C[2], C[3], q1], [C[3], C[0], q0, q1])
    for f in faces: T("SHINGLE", [P(*p, h if p in (q0, q1) else Y_R) for p in f], WHITE, UP)
    tube("PAINT", P(*q0, h), P(*q1, h), .07, .07, 4, srgb(104, 80, 68))
    for c, q in zip(C, (q0, q1, q1, q0) if long else (q0, q0, q1, q1)): tube("PAINT", P(*c), P(*q, h), .05, .05, 3, srgb(112, 86, 74))


def build_roof():
    global OBJ
    OBJ = "Richmond_Roof"
    flat = {9, 10, 11, 38, 39, 0, 20, 21, 22, 29, 30, 31}
    for i, w in enumerate(SW_):
        if i in flat: continue
        e0, e1 = ENDS[id(w)]; eaves(w, 1 if i == 32 else 0 if (i - 1) % 40 in flat else e0, 1 if i == 28 else 0 if (i + 1) % 40 in flat else e1)      # 28 and 32 turn the corner onto the infill
    eaves(Wall(xz(CX, BN), SR[32]), 0, 1); eaves(Wall(SR[29], xz(CX, BS)), 1, 0)
    for r in (NB, NPW, NPE, SB, SPW, SPE): hip(r)
    h, kw, ke = Y_R, CR - CW, CE - CR; top = h + kw * SLOPE; n, s = R3(CR, NB[3] - kw, top), R3(CR, SB[2] + kw, top)
    T("SHINGLE", [R3(CW, NB[3], h), n, s, R3(CW, SB[2], h)], WHITE, UP); T("SHINGLE", [n, R3(CE, NB[3], top - ke * SLOPE), R3(CE, SB[2], top - ke * SLOPE), s], WHITE, UP); tube("PAINT", n, s, .07, .07, 4, srgb(104, 80, 68))
    y = lambda x, z: Y_R + roof_h(*ab((x, z)))
    # brick boiler chimney with its two flues, and the sheet-metal ventilator that shows over the front of the school
    x, z = 193.8, 450.8; yb = y(x, z) - 1.1; box("BASE", (x, (yb + 66.4) / 2, z), (1.35, 66.4 - yb, 1.35), WHITE, skip="bt"); box("STONE", (x, 66.48, z), (1.6, .18, 1.6), WHITE, skip="")
    for k in (-.3, .3): tube("METAL", (x + k, 66.5, z), (x + k, 66.86, z), .17, .17, 7, GALV, True)
    solid(Wall((x - .7, z), (x + .7, z)), 0, 1.4, yb, 66.6, -.7, .7, "PROP")
    x, z = 188.5, 449.7; yb = y(x, z); box("RIB", (x, yb + .15, z), (2.1, 1.5, 2.1), GALV, skip="bt"); T("METAL", [(x + a, yb + .9, z + b) for a, b in ((-1.12, 1.12), (1.12, 1.12), (1.12, -1.12), (-1.12, -1.12))], GALV, UP)
    tube("METAL", (x, yb + .9, z), (x, yb + 1.35, z), .62, .55, 10, GALV); tube("METAL", (x, yb + 1.30, z), (x, yb + 1.42, z), 1.0, 1.0, 10, mul(GALV, .8)); tube("METAL", (x, yb + 1.42, z), (x, yb + 1.75, z), 1.0, .18, 10, GALV, True); solid(Wall((x - 1.1, z), (x + 1.1, z)), 0, 2.2, yb - .6, yb + 1.6, -1.1, 1.1, "PROP")
    for x, z in ((206.8, 440.7), (215.0, 442.2), (165.0, 443.6), (165.3, 448.5), (180.7, 466.2), (190.9, 466.2), (165.6, 485.3), (186.9, 491.0), (207.6, 491.6)): tube("PAINT", (x, y(x, z) - .1, z), (x, y(x, z) + .45, z), .07, .07, 6, OFFWHITE, True)
    x, z = 194.6, 486.0; tube("METAL", (x, y(x, z) - .1, z), (x, y(x, z) + 1.25, z), .16, .16, 7, GALV); tube("METAL", (x, y(x, z) + 1.20, z), (x, y(x, z) + 1.48, z), .30, .05, 7, OFFWHITE, True)
    x, z = 198.2, 477.2; box("METAL", (x, Y_R + .45, z), (1.2, .85, .9), GALV); S("VENT", [(x - .5, Y_R + .15, z + .456), (x + .5, Y_R + .15, z + .456), (x + .5, Y_R + .78, z + .456), (x - .5, Y_R + .78, z + .456)])
    for x, z in ((204.3, 456.0), (212.5, 458.0), (212.0, 473.5), (204.6, 475.0)): tube("METAL", (x, Y_LOW - .12, z), (x, Y_LOW + .30, z), .18, .18, 7, GALV); tube("METAL", (x, Y_LOW + .28, z), (x, Y_LOW + .45, z), .34, .10, 7, GALV, True)


# ------------------------------------------------------------------------------------------------ cafeteria, kitchen and gym, with the mosaics
def build_gym():
    global OBJ
    OBJ = "Richmond_Gym"
    w, n, e, s = GW_[5], GW_[4], GW_[3], GW_[6]; uh = 15.0; hw, hl = Wall(GR[5], w.xz(uh)), Wall(w.xz(uh), GR[6]); hs = Wall(w.xz(uh), GR[3]); lo = lambda k: grade(k)[0] - .06
    hw.skin("BASE", 0, uh, lo(hw), Y_GE, [lv := (12.35, 14.15, 48.75, 49.52)]); hw.reveal("BASE", lv, .10); hw.q("LOUVER", *lv, -.10, srgb(206, 184, 166))
    for k in (hw, e): T("BASE", [k.p(0, Y_GE, 0), k.p(k.L, Y_GE, 0), k.p(k.L / 2, Y_GA, 0)], WHITE, k.n)
    cl = [(2.9 + 5.85 * k, 4.2, 3) for k in range(5)]; H = [(c - b / 2, c + b / 2, 52.15, 53.35) for c, b, _ in cl]; g = grade(n)[1] + .05; o = doors(n, 2.6, g, region="STAGE"); n.skin("BASE", 0, n.L, lo(n), Y_GE, H + [(o[0], o[1], lo(n), o[3])]); [window(n, h, 3, "BASE", 0.) for h in H]
    room(n, .5, n.L - .5, 48.6, 53.9, 5.5, "STAGE", (0, 0, 1, 1), -.3); n.b("STONE", 1.3, 3.9, Y_SKIRT, g - .01, 0, 1.6, WHITE); n.b("STEEL", 1.1, 4.1, g + 2.55, g + 2.75, 0, 1.4, GUTTER, bottom=True)
    g = grade(e)[1] + .05; o = doors(e, 10.8, g, region="STAGE"); e.skin("BASE", 0, e.L, lo(e), Y_GE, [(o[0], o[1], lo(e), o[3])]); GW_[2].skin("BASE", 0, GW_[2].L, lo(GW_[2]), Y_GE); hs.skin("BASE", 0, hs.L, Y_GL - .2, Y_GE)
    hl.skin("BASE", 0, hl.L, lo(hl), Y_GL, [h := (2.2, 6.4, 49.85, 51.45)]); window(hl, h, 3, "BASE", .0); room(hl, 1.8, 6.8, 48.72, 52.08, 3.0, "OFFICE", (0, 0, 1, 1))
    H = [(3.2 + 4.6 * k, 5.4 + 4.6 * k, 50.0, 51.45) for k in range(3)]; o = doors(s, 18.6, grade(s)[1] + .05, region="OFFICE"); s.skin("BASE", 0, s.L, lo(s), Y_GL, H + [(o[0], o[1], lo(s), o[3])]); [window(s, h, 2, "BASE", .0) for h in H]; room(s, 2.8, 15.2, 48.7, 52.1, 3.0, "STAGE", (0, 0, 1, 1))
    x = GW_[1]; a = 3.55; x.skin("BASE", 0, a, lo(x), Y_GX); x.skin("BASE", a, x.L, lo(x), Y_GL); s2 = Wall(GR[7], x.xz(a)); s2.skin("BASE", 0, s2.L, Y_GX - .2, Y_GL)
    for k in (GW_[7], GW_[0]): k.skin("BASE", 0, k.L, lo(k), Y_GX)
    r = (2.0, 5.6, 48.75, 51.15); GW_[0].q("RIB", *r, .012, GALV); GW_[0].b("STEEL", r[0] - .1, r[1] + .1, r[3], r[3] + .25, 0, .22, GREYST, bottom=True)                       # kitchen delivery shutter
    for k in GW_:
        plinth(k, *ENDS[id(k)], .22)
    # low-pitched roof behind a two-step metal fascia, flat kitchen roofs
    ridge = [hw.p(uh / 2, Y_GA + .12, .15), e.p(e.L / 2, Y_GA + .12, .15)]; eN, eS = [hw.p(0, Y_GE + .12, .15), e.p(e.L, Y_GE + .12, .15)], [hw.p(uh, Y_GE + .12, .15), e.p(0, Y_GE + .12, .15)]
    T("ROOF", [eN[0], eN[1], ridge[1], ridge[0]], mul(WHITE, .92), UP); T("ROOF", [eS[0], eS[1], ridge[1], ridge[0]], mul(WHITE, .92), UP)
    for k in (hw, e):
        for (a, va), (b, vb) in (((-.02, Y_GE), (k.L / 2, Y_GA)), ((k.L / 2, Y_GA), (k.L + .02, Y_GE))):
            for d, v0, v1 in ((.09, -.28, -.06), (.17, -.06, .14)): T("STEEL", [k.p(a, va + v0, d), k.p(b, vb + v0, d), k.p(b, vb + v1, d), k.p(a, va + v1, d)], DKSTEEL, k.n); T("STEEL", [k.p(a, va + v0, 0), k.p(b, vb + v0, 0), k.p(b, vb + v0, d), k.p(a, va + v0, d)], mul(DKSTEEL, .6), -UP)
    for k in (n, hs): k.run("STEEL", [(0, Y_GE - .22), (.15, Y_GE - .22), (.17, Y_GE + .14), (-.05, Y_GE + .14)], 0, 0, DKSTEEL)
    for k, v, e0, e1 in ((hl, Y_GL, 0, 1), (s, Y_GL, 1, 0), (Wall(x.xz(a := 3.55), GR[2]), Y_GL, 1, 0), (s2, Y_GL, 0, 1), (GW_[7], Y_GX, 0, 1), (GW_[0], Y_GX, 1, 1), (Wall(GR[1], x.xz(a)), Y_GX, 1, 0)): k.run("STEEL", [(0, v - .25), (.10, v - .25), (.10, v + .06), (-.2, v + .08), (-.2, v - .1)], e0, e1, OFFWHITE)
    for P, v in (([w.xz(uh), GR[3], GR[2], x.xz(a), GR[7], GR[6]], Y_GL), ([GR[7], x.xz(a), GR[1], GR[0]], Y_GX)): T("ROOF", [(p[0], v, p[1]) for p in P], mul(WHITE, .9), UP)
    for px, pz in ((169.0, 423.6), (176.9, 426.8), (181.7, 426.7), (184.2, 424.9), (184.2, 427.1), (186.9, 426.5), (186.9, 428.8)): box("METAL", (px, Y_GL + .12, pz), (.5, .25, .5), GALV, skip="bt"); tube("METAL", (px, Y_GL + .24, pz), (px, Y_GL + .55, pz), .32, .12, 7, GALV, True)
    px, pz = 180.6, 428.7; box("METAL", (px, Y_GL + .42, pz), (1.1, .8, .9), OFFWHITE); box("RIB", (px - .2, Y_GL + .22, pz + 1.3), (.35, .35, 1.8), GALV)
    build_murals(hw)


# Season panels: 4 x 14 ft each, north to south as they hang. Irregular lower edges as (across, up), in panel widths and heights.
MURAL_C, MURAL_W, MURAL_H, MURAL_V = (2.95, 5.98, 9.02, 12.05), 1.22, 4.27, 49.22
FOOT = [[(0, .060), (.16, .034), (.38, .008), (.60, .0), (.84, .022), (1, .034)], [(0, .040), (.20, .012), (.42, .004), (.66, .026), (.82, .020), (1, .016)], [(0, .020), (.18, .004), (.42, .012), (.66, .0), (.86, .016), (1, .024)], [(0, .012), (.22, .0), (.42, .010), (.58, .040), (.74, .072), (1, .086)]]
CRANE = [(.02, .50), (.13, .54), (.20, .57), (.30, .52), (.42, .47), (.44, .68), (.52, .93), (.68, .96), (.64, .80), (.60, .62), (.58, .48), (.72, .42), (.86, .36), (.98, .24), (.94, .20), (.80, .30), (.66, .32), (.50, .30), (.38, .36), (.28, .44), (.20, .49), (.12, .49)]
HERON = [(.01, .60), (.16, .66), (.24, .70), (.32, .62), (.46, .58), (.50, .80), (.62, .97), (.86, .99), (.80, .76), (.72, .56), (.84, .46), (.99, .36), (.97, .31), (.80, .38), (.66, .36), (.50, .10), (.28, .02), (.26, .20), (.40, .44), (.28, .54), (.20, .60)]
LYNX = [(.01, .20), (.16, .28), (.04, .62), (.10, .66), (.24, .32), (.34, .36), (.32, .56), (.30, .72), (.34, .94), (.42, .84), (.50, .94), (.56, .76), (.60, .68), (.82, .66), (.92, .52), (.90, .36), (.99, .30), (.96, .24), (.60, .26), (.30, .18), (.10, .10)]
EAGLE = [(.02, .30), (.20, .34), (.24, .52), (.16, .74), (.10, .84), (.20, .96), (.32, .94), (.42, .78), (.54, .56), (.60, .34), (.80, .30), (.98, .36), (.96, .26), (.72, .20), (.50, .18), (.46, .06), (.36, .18), (.10, .22)]


def build_murals(w):
    """Lynn Takata's four mosaic and clay panels (2008), with the birds, bobcat and leaves that break out of their frames."""
    global OBJ
    OBJ = "Richmond_Signage"; d = .045; at = lambda c, x, y, e=d: w.p(c + (x - .5) * MURAL_W, MURAL_V + y * MURAL_H, e)
    for i, c in enumerate(MURAL_C):
        uv = FOOT[i] + [(1, 1), (0, 1)]; cutout(f"MURAL{i}", [at(c, *p) for p in uv], uv, w.n)
        for a, b in zip(uv, uv[1:] + uv[:1]): T("STONE", [at(c, *a, 0), at(c, *b, 0), at(c, *b), at(c, *a)], srgb(188, 190, 186), w.u * (b[1] - a[1]) * MURAL_H - UP * (b[0] - a[0]) * MURAL_W)
    for reg, uv, c, v, s in (("CRANE", CRANE, MURAL_C[0] + .98, 51.05, 1.02), ("HERON", HERON, MURAL_C[2] - .66, 52.95, .95), ("LYNX", LYNX, MURAL_C[3] - .72, 51.25, 1.10), ("EAGLE", EAGLE, MURAL_C[3] + .80, 52.05, .68)): cutout(reg, [w.p(c + (a - .5) * s, v + (b - .5) * s * .7, .085) for a, b in uv], uv, w.n)
    star = lambda u, v, r, col, n=5, k=.45, e=.05: [T("PAINT", [w.p(u, v, e), w.p(u + r * (k if j % 2 else 1) * math.cos(math.pi * j / n + .3), v + r * (k if j % 2 else 1) * math.sin(math.pi * j / n + .3), e * .6), w.p(u + r * (1 if j % 2 else k) * math.cos(math.pi * (j + 1) / n + .3), v + r * (1 if j % 2 else k) * math.sin(math.pi * (j + 1) / n + .3), e * .6)], mul(col, .9 + .1 * (j % 2)), w.n) for j in range(2 * n)]
    for u, v, r, col in ((9.86, 51.62, .06, (150, 170, 70)), (9.98, 51.42, .06, (150, 170, 70)), (10.30, 51.05, .13, (214, 176, 116)), (9.95, 50.82, .09, (150, 170, 70)), (9.80, 50.60, .10, (206, 168, 84)), (9.93, 50.24, .13, (214, 176, 116)), (10.55, 51.15, .06, (190, 190, 80))): star(u, v, r, srgb(*col))
    for u, v, col in ((7.05, 51.05, (110, 128, 146)), (8.10, 50.15, (40, 130, 176)), (2.28, 52.35, (60, 56, 60))): star(u, v, .11, srgb(*col), 2, .35)
    S("ADA", w.r(.55, .85, 50.15, 50.45, .012))


# ------------------------------------------------------------------------------------------------ court, play yard and signs
def rail(P, r=.024, col=RAIL, n=5):
    for a, b in zip(P, P[1:]): tube("PAINT", a, b, r, r, n, col)


def pave(name, w, us, ds, y, col=WHITE):
    """Paving patch on wall coordinates; y(x, z) gives its height."""
    for a, b in zip(us, us[1:]):
        for c, e in zip(ds, ds[1:]): T(name, [(x, y(x, z), z) for x, z in (w.xz(a, e), w.xz(b, e), w.xz(b, c), w.xz(a, c))], col, UP)


def fence(p0, p1, h, kind="PROP"):
    """Chain-link panel run: posts, top rail, woven mesh on its own see-through sheet."""
    w = Wall(p0, p1); n = max(1, round(w.L / 3.0)); g = lambda u: walk(*w.xz(u))
    for i in range(n + 1): u = w.L * i / n; tube("METAL", w.p(u, g(u) - .15, 0), w.p(u, g(u) + h + .05, 0), .032, .032, 6, GALV, True)
    for i in range(n):
        a, b = w.L * i / n, w.L * (i + 1) / n; tube("METAL", w.p(a, g(a) + h, 0), w.p(b, g(b) + h, 0), .022, .022, 5, GALV); emit("RS_ChainLink", [w.p(a, g(a) + .03, 0), w.p(b, g(b) + .03, 0), w.p(b, g(b) + h, 0), w.p(a, g(a) + h, 0)], [(a / 1.6, 0), (b / 1.6, 0), (b / 1.6, h / 1.6), (a / 1.6, h / 1.6)], WHITE)
    solid(w, 0, w.L, min(g(0), g(w.L)), max(g(0), g(w.L)) + h, -.05, .05, kind); return w


def planter(w, u0, u1, d0, d1, top, front=True, sides=(True, True), back=False):
    """Raised bed behind a low brick wall with a rowlock cap."""
    t = .30; lo = Y_SKIRT + .9; c = lambda a, b, e, f: w.b("BASE", a, b, lo, top, e, f, WHITE, top=False) or w.b("SOLDIER", a - .02, b + .02, top, top + .09, e - .02, f + .02, mul(WHITE, .95))
    if front: c(u0, u1, d1 - t, d1)
    for k, (a, b) in zip(sides, ((u0, u0 + t), (u1 - t, u1))):
        if k: T("BASE", [w.p(a if k and a == u0 else b, lo, d0), w.p(a if a == u0 else b, lo, d1 - t), w.p(a if a == u0 else b, top, d1 - t), w.p(a if a == u0 else b, top, d0)], WHITE, -w.u if a == u0 else w.u); w.b("SOLDIER", a, b, top, top + .09, d0, d1 - t, mul(WHITE, .95))
    T("TURF", [w.p(u0 + .1, top - .05, d0), w.p(u1 - .1, top - .05, d0), w.p(u1 - .1, top - .05, d1 - .1), w.p(u0 + .1, top - .05, d1 - .1)], WHITE, UP); solid(w, u0, u1, lo, top + .09, d0, d1, "PROP")


def shrub(x, y, z, r, h, col, n=7):
    """Rounded leafy shrub."""
    t = RNG.random() * 3; ring = lambda k, v: [(x + r * k * math.cos(t + 2 * math.pi * i / n), y + h * v, z + r * k * math.sin(t + 2 * math.pi * i / n)) for i in range(n)]; L = [ring(.72, 0), ring(1, .38), ring(.74, .80)]; y0, y1 = SHEETS["RS_RoofGround"][1]["LEAF"]; vv = (1 - (y1 - 3) / N, 1 - (y0 + y1) / 2 / N, 1 - (y0 + 3) / N)
    P = [p for q in L for p in q] + [(x, y + h, z)]; uv = [(.045 * i * 2 * r % 1, vv[k]) for k in range(3) for i in range(n)] + [(.1, vv[2])]; emit("RS_RoofGround", P, uv, [mul(col, k) for k in (.55, .85, 1.1) for _ in range(n)] + [mul(col, 1.2)], [(n * k + i, n * k + n + i, n * k + n + (i + 1) % n, n * k + (i + 1) % n) for k in (0, 1) for i in range(n)] + [(2 * n + i, 3 * n, 2 * n + (i + 1) % n) for i in range(n)], True)


def flag(x, z, region, h=8.6):
    """Aluminium pole with a gold ball and a softly hanging flag."""
    y = walk(x, z); tube("METAL", (x, y - .1, z), (x, y + h, z), .065, .040, 8, POLEW); tube("METAL", (x, y - .02, z), (x, y + .12, z), .16, .13, 8, POLEW, True); tube("PAINT", (x, y + h, z), (x, y + h + .14, z), .07, .03, 6, srgb(214, 170, 60), True); mark("POLE", (x, y, z), None, (.2, h, .2))
    n = 6; P = lambda i, v: V(x + .06 + .15 * math.sin(i * 1.5) * (i / n), y + h - .25 - 1.0 * v - .07 * (i / n) ** 2 * 3, z + .05 + 1.55 * i / n * .93)
    for i in range(n):
        q = [P(i, 1), P(i + 1, 1), P(i + 1, 0), P(i, 0)]; f = (i / n, 0, (i + 1) / n, 1); S(region, q, mul(WHITE, .9 + .1 * (i % 2)), f); S(region, [q[1], q[0], q[3], q[2]], mul(WHITE, .85), (f[2], 0, f[0], 1))


def hoop(x, z, yaw):
    """Playground basketball goal on a gooseneck post."""
    y = walk(x, z); R = rot_y(yaw); q = lambda a, h, b=0.0: V(x, y + h, z) + R @ V(a, 0, b); col = DKSTEEL
    rail([q(0, -.1), q(0, 2.55), q(.35, 3.05), q(1.02, 3.28)], .055, col, 7); w = Wall((q(1.08, 0, .9)[0], q(1.08, 0, .9)[2]), (q(1.08, 0, -.9)[0], q(1.08, 0, -.9)[2]))
    S("BACKBOARD", w.r(0, 1.8, y + 2.88, y + 3.95, .045)); w.b("PAINT", 0, 1.8, y + 2.88, y + 3.95, -.02, .025, OFFWHITE, bottom=True); w.q("PAINT", 0, 1.8, y + 2.88, y + 3.95, -.02, OFFWHITE, back=True)
    c = w.p(.9, y + 3.05, .28); rim = [c + .23 * (math.cos(t) * w.u + math.sin(t) * w.n) for t in np.arange(11) * math.pi / 5]; rail(rim, .012, ORANGE, 3); w.b("PAINT", .84, .96, y + 3.0, y + 3.06, .03, .08, ORANGE)
    for t in range(0, 10, 2): tube("PAINT", rim[t], c - UP * .42 + (rim[t + 1] - c) * .55, .006, .006, 3, OFFWHITE); tube("PAINT", rim[t + 1], c - UP * .42 + (rim[t] - c) * .55, .006, .006, 3, OFFWHITE)
    mark("POLE", (x, y, z), None, (.2, 3.0, .2))


STEP_D0, STEP_N, STEP_T = 6.00, 5, .34                  # court steps: start, count, tread
STEP_U = (1.30, 8.35)


def build_site():
    global OBJ
    OBJ = "Richmond_Site"
    w = SW_[10]; L = w.L; u0, u1 = STEP_U; dd = STEP_D0; court = lambda x, z: walk(x, z) + .03; foot = dd + STEP_N * STEP_T; rim = 12.9
    # terrace, its front walls and the five steps down to the court
    pave("CONC", w, (.15, u0, u1, L), (.0, dd), lambda x, z: Y_TER); w.b("BASE", .15, u0, Y_SKIRT, Y_TER + .25, dd - .3, dd, WHITE, top=False); w.b("SOLDIER", .13, u0 + .02, Y_TER + .25, Y_TER + .34, dd - .32, dd + .02)
    w.b("BASE", u1, L, Y_SKIRT, Y_TER + .25, dd - .3, dd, WHITE, top=False); w.b("SOLDIER", u1 - .02, L + .02, Y_TER + .25, Y_TER + .34, dd - .32, dd + .02)
    for u, o in ((.15, -w.u), (L, w.u)): T("PLINTH", [w.p(u, Y_SKIRT, 0), w.p(u, Y_SKIRT, dd), w.p(u, Y_TER, dd), w.p(u, Y_TER, 0)], WHITE, o)
    low = min(court(*w.xz(u, foot)) for u in (u0, u1)); rise = (Y_TER - low) / STEP_N
    for k in range(STEP_N): w.b("STONE", u0, u1, Y_TER - (k + 1) * rise - (.4 if k == STEP_N - 1 else .02), Y_TER - k * rise - (rise if 0 else 0) if k == 0 else Y_TER - k * rise, dd + (k - 1) * STEP_T if k else dd - .02, dd + k * STEP_T if k else dd, WHITE)
    w.b("STONE", u0, u1, low - .4, low + rise * 0 + .02, dd + (STEP_N - 1) * STEP_T, foot, WHITE, ends=False)
    pave("CONC", w, (.3, 2.7, 5.5, 8.3, L - .1), np.linspace(foot - .02, rim + .3, 4), court); pave("CONC", w, (.3, u0), (dd, foot), court); pave("CONC", w, (u1, L - .1), (dd, foot), court)
    for u in (3.35, 6.45):                              # painted rails on the court steps and beside the door
        a, b = w.p(u, Y_TER, dd - .25), w.p(u, low, foot + .15); m = (a * .62 + b * .38); rail([b, b + UP * .88, a + UP * .88, a]); rail([b + UP * .45, a + UP * .45], .018); mark("PROP", m + UP * .45, np.c_[w.u, UP, w.n], (.06, .9, 1.9))
    for u in (L / 2 - 1.52, L / 2 + 1.52): rail([w.p(u, Y_TER, .62), w.p(u, Y_TER + .86, .62), w.p(u, F0 + .88, -.55), w.p(u, F0, -.55)], .022, BRONZE)
    # planted beds north and south of the court, the slatted fence over the basement windows, the walk to the accessible door
    n = SW_[7]; top = 49.28; planter(n, 1.1, 13.0, .9, 8.0, top, sides=(True, True)); s = SW_[13]; planter(s, 4.2, 14.4, 4.75, 7.95, 49.30, sides=(True, True)); s.b("BASE", 4.2, 14.4, Y_SKIRT + .9, 49.30, 4.75, 4.95, WHITE, ends=False, top=False); T("BASE", [s.p(4.2, Y_SKIRT + .9, 4.75), s.p(14.4, Y_SKIRT + .9, 4.75), s.p(14.4, 49.3, 4.75), s.p(4.2, 49.3, 4.75)], WHITE, -s.n); n.b("SOLDIER", 1.1, 13.0, top - .1, top + .02, .88, .98)
    T("BASE", [n.p(1.1, Y_SKIRT + .9, .9), n.p(13.0, Y_SKIRT + .9, .9), n.p(13.0, top, .9), n.p(1.1, top, .9)], WHITE, -n.n)
    for k in range(5): n.b("WOOD", 1.3, 12.8, top + .02 + .17 * k, top + .15 + .17 * k, 1.28, 1.31, CEDARW, top=True, bottom=False)
    for k in range(6): u = 1.35 + 2.27 * k; n.b("WOOD", u - .05, u + .05, top - .1, top + .95, 1.18, 1.28, mul(CEDARW, .8))
    pave("CONC", s, np.linspace(2.62, 14.6, 5), (.9, 4.75), lambda x, z: walk(x, z) + .04)
    for d, u, r, h in ((2.6, 11.9, .55, .9), (3.3, 9.4, .7, 1.15), (2.4, 7.3, .5, .8), (5.2, 11.6, .6, .9), (4.6, 4.4, .45, .7), (2.8, 3.0, .6, 1.2)): x, z = n.xz(u, d); shrub(x, top - .07, z, r, h, srgb(96, 128, 62))
    for u, d, r, h in ((5.6, 6.3, .65, 1.1), (7.6, 6.0, .5, .75), (9.9, 6.5, .6, .85), (12.6, 6.1, .55, .8)): x, z = s.xz(u, d); shrub(x, 49.24, z, r, h, srgb(84, 122, 60))
    for w2, d, a, b, t in ((n, 7.45, 1.8, 7.6, top), (s, 7.4, 5.0, 11.5, 49.30)):                                                                       # daffodils along both walls
        for k in range(9): x, z = w2.xz(a + (b - a) * k / 8, d); shrub(x, t - .08, z, .22, .34, srgb(232, 200, 52) if k % 3 else srgb(150, 170, 60), 5)
    bx, bz = w.xz(-.05 + L, -.0); shrub(w.xz(L - .9, 1.0)[0], Y_TER, w.xz(L - .9, 1.0)[1], .75, 2.6, srgb(118, 150, 66)); shrub(w.xz(.9, .9)[0], Y_TER, w.xz(.9, .9)[1], .6, 1.7, srgb(118, 150, 66))                     # bamboo clumps beside the door
    flag(*w.xz(.85, 10.55), "FLAG_US"); flag(*w.xz(L - 1.05, 10.55), "FLAG_JP")
    if BRIEF_ADDITIONS:                                 # bike staples on the court
        for k in range(4):
            c = w.p(1.75, 0, 8.9 + .75 * k) if k < 2 else w.p(9.15, 0, 8.15 + .75 * k); y = court(c[0], c[2]); P = [c + w.u * e + UP * (y + h) for e, h in ((-.36, -.05), (-.36, .70), (-.24, .82), (.24, .82), (.36, .70), (.36, -.05))]; rail(P, .026, GREYST); mark("PROP", c + UP * (y + .41), np.c_[w.u, UP, w.n], (.80, .84, .08))
    # ball court beside the gym, chain-link along the car park and across the service alley
    hoop(196.0, 416.2, 0.0); hoop(217.3, 414.6, math.pi); e = (195.2, 404.2); fence(e, (206.4, 403.9), 1.8); fence((206.4, 403.9), (217.6, 403.6), 1.8); fence((217.6, 403.6), (217.6, 409.6), 1.8); gx = 170.2; fence((gx, GR[6][1] - .1), (gx, SR[3][1] + .05), 1.8, "BOX")
    OBJ = "Richmond_Signage"
    if BRIEF_ADDITIONS: p = SW_[6]; S("BANNER", p.r(1.45, 2.90, 53.35, 58.42, .07)); p.b("PAINT", 1.42, 2.93, 58.40, 58.46, 0, .09, BRONZE, bottom=True); p.b("PAINT", 1.42, 2.93, 53.30, 53.36, 0, .09, BRONZE, bottom=True); [T("PAINT", [p.p(u, 53.35, 0), p.p(u, 53.35, .07), p.p(u, 58.42, .07), p.p(u, 58.42, 0)], srgb(28, 44, 92), o) for u, o in ((1.45, -p.u), (2.90, p.u))]


def colliders():
    w = SW_[10]; L = w.L
    for i, k in enumerate(SW_):
        if i in (29, 30, 31): solid(k, 0, k.L, Y_SKIRT, Y_LOW + .15, -.40, .05); continue
        if i == 10:                                     # the porch stays open as far as the doors
            c = L / 2; solid(k, 0, c - 1.68, Y_SKIRT, Y_R, -.40, .02); solid(k, c + 1.68, L, Y_SKIRT, Y_R, -.40, .02); solid(k, c - 1.68, c + 1.68, 53.15, Y_R, -.40, .02); solid(k, c - 1.9, c + 1.9, Y_SKIRT, 53.4, -2.1, -1.66)
            for a, b in ((c - 2.0, c - 1.68), (c + 1.68, c + 2.0)): solid(k, a, b, Y_SKIRT, 53.2, -1.9, -.3)
            continue
        if k.L > .3: solid(k, 0, k.L, Y_SKIRT, Y_R, -.40, .05)
    P = [xz(CX, BS), xz(CX, CB1), xz(CBX, CB1), xz(CBX, CB0), xz(CX, CB0), xz(CX, BN)]
    for a, b in zip(P, P[1:]): k = Wall(a, b); solid(k, 0, k.L, Y_LOW - .3, Y_R + .3, -.35, .03)
    for k in (Wall(xz(CX, BN), SR[32]), Wall(SR[29], xz(CX, BS))): solid(k, 0, k.L, Y_LOW - .3, Y_R, -.35, .03)
    g = GW_[5]; hw = Wall(GR[5], g.xz(15.0)); hl = Wall(g.xz(15.0), GR[6]); x = GW_[1]
    for k, t in ((hw, Y_GE), (GW_[4], Y_GE), (GW_[3], Y_GE), (GW_[2], Y_GE), (Wall(g.xz(15.0), GR[3]), Y_GE), (hl, Y_GL), (GW_[6], Y_GL), (Wall(x.xz(3.55), GR[2]), Y_GL), (GW_[7], Y_GX), (GW_[0], Y_GX), (Wall(GR[1], x.xz(3.55)), Y_GX)): solid(k, 0, k.L, Y_SKIRT, t, -.35, .05)
    F = np.c_[V(_X[0], 0, _X[1]), UP, V(_Z[0], 0, _Z[1])]; slab = lambda a0, a1, b0, b1, top, t=.3: mark("FLOOR", R3((a0 + a1) / 2, (b0 + b1) / 2, top - t / 2), F, (a1 - a0, t, b1 - b0))
    slab(NB[0], NB[1], A[1][1], A[7][1], Y_R); slab(SB[0], SB[1], A[14][1], A[19][1], Y_R); slab(A[8][0], CX, BN, BS, Y_R); slab(CX, A[30][0], BN, BS, Y_LOW - .1)
    for c0, c1, c2, c3, v in ((GR[5], GR[4], GR[3], g.xz(15.0), Y_GA - .2), (g.xz(15.0), GR[2], x.xz(3.55), GR[6], Y_GL), (GR[7], x.xz(3.55), GR[1], GR[0], Y_GX)):
        q = [ab(c) for c in (c0, c1, c2, c3)]; slab(min(a[0] for a in q), max(a[0] for a in q), min(a[1] for a in q), max(a[1] for a in q), v)
    R = np.c_[w.u, UP, w.n]; flat = lambda u0, u1, d0, d1, top, t=.3: mark("FLOOR", w.p((u0 + u1) / 2, top - t / 2, (d0 + d1) / 2), R, (u1 - u0, t, d1 - d0))
    flat(.15, L, .55, STEP_D0, Y_TER); flat(.15, L / 2 - 2.1, 0, .55, Y_TER); flat(L / 2 + 2.1, L, 0, .55, Y_TER); flat(L / 2 - 1.68, L / 2 + 1.68, -1.70, -.15, F0)
    lean(w, L / 2 - 2.1, L / 2 + 2.1, .62, Y_TER, -.15, F0)                                                       # two door steps
    foot = STEP_D0 + STEP_N * STEP_T + .16; lean(w, *STEP_U, foot, walk(*w.xz(L / 2, foot)) + .03, STEP_D0, Y_TER)  # five court steps
    for a, b in ((foot - .1, 10.2), (10.2, 13.2)): lean(w, .3, L - .1, b, walk(*w.xz(L / 2, b)) + .03, a, walk(*w.xz(L / 2, a)) + .03)
    s = SW_[13]; lean(Wall(s.xz(2.6, .9), s.xz(2.6, 4.75)), 0, 3.85, 0, walk(*s.xz(2.6, 2.8)) + .04, -12.0, walk(*s.xz(14.6, 2.8)) + .04)
    for u0, u1, a, b in ((.15, STEP_U[0], STEP_D0 - .3, STEP_D0), (STEP_U[1], L, STEP_D0 - .3, STEP_D0)): solid(w, u0, u1, Y_SKIRT, Y_TER + .34, a, b)


def lean(w, u0, u1, d0, y0, d1, y1, t=.3):
    """FLOOR slab whose top runs from height y0 at depth d0 to y1 at depth d1."""
    a, b = w.p((u0 + u1) / 2, y0, d0), w.p((u0 + u1) / 2, y1, d1); f = unit(b - a); up = unit(np.cross(f, w.u)); up = up if up[1] > 0 else -up
    mark("FLOOR", (a + b) / 2 - up * t / 2, np.c_[w.u, up, np.cross(w.u, up)], (u1 - u0, t, float(np.linalg.norm(b - a))))


def build():
    build_school(); build_roof(); build_gym(); build_site(); colliders(); clean(); return check_geometry()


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
        for p in [Path(r) / n for n in names for r in ("/System/Library/Fonts/Supplemental", "/System/Library/Fonts", "/Library/Fonts", "/usr/share/fonts/truetype/dejavu", "C:/Windows/Fonts")]:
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
                    for ch in range(st, min(e, 0xFFFE) + 1):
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
        """Flattened polygons in em units; steps: chords per curve."""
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


FONTS = {"sans": ["Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"], "narrow": ["Arial Narrow Bold.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"],
         "hand": ["Chalkboard.ttc", "Comic Sans MS Bold.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"], "deco": ["Futura.ttc", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"],
         "jp": ["Arial Unicode.ttf", "msgothic.ttc"]}              # TrueType outlines only: Hiragino is CFF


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


# ------------------------------------------------------------------------------------------------ mosaics
def mosaic(s, cell, seed, grout=(196, 198, 190), width=1.5, jitter=.22):
    """Break the picture on the canvas into hand-nipped tesserae: jittered Voronoi chips, each one flat colour, pale grout between."""
    g = np.random.default_rng(seed); H, W = s.ht, s.w; nh, nw = H // cell + 3, W // cell + 3; off = g.random((nh, nw, 2)); sy, sx = (np.arange(nh)[:, None] - 1 + off[..., 0]) * cell, (np.arange(nw)[None] - 1 + off[..., 1]) * cell
    tint = 1 + jitter * (g.random((nh, nw)) - .5) * 2; yy, xx = np.mgrid[0:H, 0:W] + .5; cy, cx = (yy // cell).astype(int) + 1, (xx // cell).astype(int) + 1; d1, d2 = np.full((H, W), 1e9), np.full((H, W), 1e9); iy, ix = cy.copy(), cx.copy()
    for a in (-1, 0, 1):
        for b in (-1, 0, 1):
            j, i = np.clip(cy + a, 0, nh - 1), np.clip(cx + b, 0, nw - 1); d = np.hypot(yy - sy[j, i], xx - sx[j, i]); near = d < d1; d2 = np.where(near, d1, np.minimum(d2, d)); d1 = np.where(near, d, d1); iy, ix = np.where(near, j, iy), np.where(near, i, ix)
    c = s.A[np.clip(sy[iy, ix], 0, H - 1).astype(int), np.clip(sx[iy, ix], 0, W - 1).astype(int)] * tint[iy, ix][..., None]; e = np.clip((d2 - d1) / 2 - width / 2 + .5, 0, 1)[..., None]
    s.A[:] = np.clip(c * e + np.array(grout) / 255 * (1 - e), 0, 1); s.H[:] = .30 + .25 * e[..., 0]; s.R[:] = .22 + .6 * (1 - e[..., 0])


class Clay:
    """Glazed clay relief on one canvas, in fractions of the picture (x across, y down)."""
    def __init__(c, s, seed): c.s, c.g, c.W, c.H = s, np.random.default_rng(seed), s.w, s.ht

    def poly(c, pts, col, z=.85):
        m = fill((c.H, c.W), [[(x * c.W, y * c.H) for x, y in pts]]); edge = np.clip(blur(np.pad(m, 12), 3)[12:-12, 12:-12] * 2 - 1, 0, 1); c.s.paint(m, col, 0, z); c.s.A[:] *= (1 - .38 * m * (1 - edge))[..., None]; c.s.R[:] = c.s.R * (1 - m) + .34 * m

    def line(c, pts, w, col):
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]): c.s.line(x0 * c.W, y0 * c.H + 2, x1 * c.W, y1 * c.H + 2, w * c.W + 2, np.array(col) * .45); c.s.line(x0 * c.W, y0 * c.H, x1 * c.W, y1 * c.H, w * c.W, col); c.s.line(x0 * c.W - w * c.W * .2, y0 * c.H, x1 * c.W - w * c.W * .2, y1 * c.H, max(1.2, w * c.W * .28), np.clip(np.array(col) * 1.3, 0, 255))

    def ball(c, x, y, r, col, sq=1.0): c.s.ball(x * c.W, y * c.H, r * c.W, r * c.W * sq, col, 0, .22, .45)

    def flower(c, x, y, r, col, eye=(240, 214, 120)):
        for k in range(5): a = k * 1.257 + c.g.uniform(0, 1); c.ball(x + .58 * r * math.cos(a), y + .58 * r * math.sin(a) * c.W / c.H, r * .56, np.array(col) * c.g.uniform(.9, 1.1))
        c.ball(x, y, r * .30, eye)

    def leaf(c, x, y, a, L, col, w=.20):
        dx, dy = math.cos(a) * L, math.sin(a) * L * c.W / c.H; nx, ny = -math.sin(a) * L * w, math.cos(a) * L * w * c.W / c.H; c.poly([(x, y), (x + dx * .45 + nx, y + dy * .45 + ny), (x + dx, y + dy), (x + dx * .45 - nx, y + dy * .45 - ny)], col)

    def cloud(c, x, y, r, col=(238, 240, 242)):
        for a, b, k in ((-.9, .1, .55), (-.4, -.25, .7), (.2, -.35, .8), (.75, -.05, .6), (0, .15, .8)): c.ball(x + a * r, y + b * r * c.W / c.H, r * k, col, .8)


def bands(s, rows):
    """Wavy colour fields from top to bottom: (lower edge, wave height, phase, colour, second colour)."""
    yy, xx = np.mgrid[0:s.ht, 0:s.w]; y, x = yy / s.ht, xx / s.w; n = noise(s.ht, s.w, 3.5, 1, .6, 1, 14, seed=int(rows[0][0] * 1e4) + s.w); top = np.zeros_like(x)
    for edge, wave, ph, c1, c2 in rows:
        low = edge + wave * np.sin(x * 4.2 + ph); m = (y >= top) & (y < low); t = np.clip((n - .5) * 2.2 + .5, 0, 1)[..., None]; col = np.array(c1) / 255 * (1 - t) + np.array(c2) / 255 * t; s.A[m] = col[m]; top = low


SKY, LILAC, NAVY, TEAL, WATER, PINE, LEAFG = ((132, 164, 222), (164, 186, 232)), ((196, 168, 214), (212, 188, 222)), ((34, 62, 132), (52, 92, 162)), ((28, 96, 104), (48, 128, 126)), ((66, 104, 190), (122, 160, 220)), ((26, 62, 52), (44, 88, 68)), ((60, 134, 78), (92, 164, 96))
ROCKS = ((70, 72, 78), (122, 96, 78), (158, 150, 140), (196, 190, 180), (96, 58, 46))


def stones(c, y, n, r=(.03, .06), x=(0, 1), dy=.012):
    for _ in range(n): c.ball(c.g.uniform(*x), y + c.g.uniform(-dy, dy), c.g.uniform(*r), ROCKS[int(c.g.integers(5))], .8)


def bird(c, x, y, r, col): c.leaf(x, y, .2, r, col, .28); c.leaf(x, y, 3.6, r, col, .28); c.leaf(x + r * .2, y, -1.0, r * .9, np.array(col) * .8, .3)


def deer(c, pts_body, col=(184, 92, 44)): c.poly(pts_body, col)


def paint_bamboo(s):
    bands(s, [(.16, .012, 2, *SKY), (.255, .015, 1, (146, 158, 220), (168, 176, 226)), (.30, .012, 0, *LILAC), (.50, .02, 2, *NAVY), (.665, .015, 1, *TEAL), (.80, .012, 3, *WATER), (.895, .015, 1, *PINE), (1.1, 0, 0, *LEAFG)]); mosaic(s, 13, 1); c = Clay(s, 11)
    c.cloud(.40, .065, .15); bird(c, .07, .17, .09, (40, 50, 80)); stones(c, .815, 60, dy=.022); c.ball(.62, .815, .085, (44, 50, 58), .8); c.ball(.80, .835, .11, (52, 62, 74), .7)
    def stalk(x0, y0, x1, y1, w):                       # jointed culm with drooping leaf sprays
        col = (72, 128, 78); c.line([(x0, y0), (x1, y1)], w, col)
        for k in range(1, 9): t = k / 9; x, y = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t; c.line([(x - w * .7, y), (x + w * .7, y)], .012, (150, 172, 96))
        for k in range(11): t = .04 + .075 * k; x, y = x1 + (x0 - x1) * t, y1 + (y0 - y1) * t; sgn = 1 if k % 2 else -1; [c.leaf(x, y, math.pi / 2 - sgn * (.35 + .38 * j), c.g.uniform(.13, .20), ((112, 168, 74), (146, 190, 92), (88, 146, 70))[j % 3], .15) for j in range(3)]
    stalk(.12, .80, .24, .28, .045); stalk(.40, .82, .50, .22, .042); stalk(.56, .80, .66, .11, .05)
    c.poly([(.02, .47), (.10, .415), (.20, .385), (.28, .352), (.33, .360), (.36, .345), (.40, .365), (.52, .405), (.55, .418), (.50, .432), (.38, .425), (.28, .440), (.18, .470), (.06, .498)], (196, 98, 46)); c.ball(.37, .388, .022, (24, 18, 16)); c.poly([(.30, .360), (.27, .322), (.35, .345)], (214, 120, 66)); c.poly([(.44, .424), (.55, .416), (.50, .434)], (240, 226, 206))
    stalk(.80, .74, .80, .26, .065)
    for x, r in ((.80, .085), (.91, .065)): c.ball(x, .222, r, (206, 196, 178)); c.ball(x, .196, r * .62, (216, 206, 190)); c.ball(x, .199, r * .36, (222, 150, 130)); [c.ball(x + e * r * .2, .195, .010, (30, 20, 20)) for e in (-1, 1)]
    for x, y, r, col in ((.11, .925, .075, (40, 142, 190)), (.33, .945, .075, (232, 164, 160)), (.52, .965, .06, (226, 130, 130)), (.68, .952, .05, (190, 190, 230)), (.80, .962, .05, (226, 220, 236)), (.91, .945, .045, (176, 180, 226))): c.flower(x, y, r, col)


def paint_fuji(s):
    bands(s, [(.115, .012, 1, *SKY), (.20, .018, 2, *LILAC), (.325, .01, 0, *NAVY), (.385, .012, 1, (74, 128, 84), (104, 154, 96)), (.625, .015, 2, *PINE), (.70, .018, 1, *LEAFG), (.865, .015, 2, *WATER), (1.1, 0, 0, (46, 62, 58), (74, 92, 82))]); mosaic(s, 13, 2); c = Clay(s, 12)
    c.poly([(.10, .205), (.28, .135), (.40, .104), (.58, .104), (.72, .138), (.92, .205)], (52, 78, 156)); c.poly([(.26, .142), (.40, .104), (.58, .104), (.74, .142), (.68, .158), (.62, .140), (.56, .168), (.50, .142), (.42, .170), (.38, .142), (.31, .160)], (240, 240, 236))
    for x in (.10, .26, .42, .60, .76, .90): c.cloud(x, .212, .11)
    for x, y in ((.20, .188), (.30, .196), (.48, .196), (.10, .240), (.22, .246), (.52, .240), (.64, .248)): c.poly([(x, y - .018), (x + .05, y + .014), (x - .05, y + .014)], (70, 112, 84))
    for x, y in ((.80, .196), (.72, .222)): c.poly([(x - .07, y), (x, y - .016), (x + .08, y), (x + .06, y + .016), (x - .05, y + .016)], (202, 160, 92))
    for x, top, h, hair, coat, leg in ((.24, .305, .075, (226, 190, 80), (206, 92, 92), (230, 190, 160)), (.43, .265, .125, (70, 44, 34), (126, 146, 172), (40, 46, 66)), (.60, .335, .055, (40, 30, 28), (60, 160, 170), (206, 80, 70)), (.76, .285, .105, (34, 28, 28), (44, 76, 168), (74, 96, 130))):  # the family on the bridge
        c.poly([(x - .065, top + h * .30), (x + .065, top + h * .30), (x + .07, top + h * .68), (x - .07, top + h * .68)], coat); c.poly([(x - .05, top + h * .66), (x + .05, top + h * .66), (x + .045, top + h), (x - .045, top + h)], leg); c.ball(x, top + h * .16, .050, hair); c.ball(x + .008, top + h * .20, .040, (232, 190, 160))
    for x in (.09, .50, .90): c.line([(x, .318), (x, .404)], .045, (206, 166, 110)); c.ball(x, .313, .032, (176, 112, 66))
    for y in (.340, .376): c.line([(.09, y + .012), (.30, y - .002), (.50, y - .006), (.70, y - .002), (.90, y + .012)], .030, (214, 176, 122))
    c.poly([(.20, .452), (.30, .452), (.27, .430), (.25, .412), (.22, .430)], (78, 104, 110)); c.line([(.04, .60), (.40, .555), (.86, .622)], .016, (112, 66, 50))
    for k in range(46): c.leaf(c.g.uniform(.05, .95), c.g.uniform(.45, .62), c.g.uniform(0, 6), .07, ((86, 142, 82), (122, 168, 96))[k % 2], .3)
    for x, y in ((.07, .425), (.14, .460), (.46, .452)): c.flower(x, y, .062, (206, 62, 50), (230, 150, 60))
    for x, y in ((.60, .445), (.84, .452), (.14, .505), (.34, .520), (.50, .495), (.66, .482), (.16, .545), (.42, .540), (.76, .518), (.92, .565), (.08, .592), (.30, .588), (.44, .604), (.58, .625), (.62, .580), (.78, .600), (.96, .622), (.88, .665)): c.flower(x, y, .052, (236, 146, 134), (250, 216, 150))
    c.poly([(.18, .690), (.14, .672), (.24, .685), (.30, .702), (.28, .745), (.27, .790), (.36, .808), (.30, .842), (.20, .826), (.18, .78), (.20, .725)], (34, 34, 38)); c.poly([(.27, .800), (.38, .772), (.56, .796), (.66, .812), (.46, .846), (.30, .845)], (238, 238, 234)); c.poly([(.44, .785), (.52, .730), (.70, .722), (.64, .765), (.56, .800)], (38, 40, 46)); c.line([(.12, .662), (.20, .690)], .018, (226, 190, 70)); c.ball(.22, .688, .02, (200, 50, 44))
    for x, y in ((.84, .808), (.90, .834), (.94, .858)): c.leaf(x - .07, y, .15, .16, (224, 176, 110), .22)
    stones(c, .892, 26, (.025, .05), (.62, 1), .018); c.line([(.34, .846), (.30, .905), (.24, .975)], .010, (190, 196, 196)); c.line([(.38, .846), (.36, .91), (.33, .985)], .010, (190, 196, 196)); c.leaf(.06, .905, .2, .14, (104, 142, 96), .3); c.leaf(.80, .962, -.3, .15, (104, 150, 86), .3)


def paint_fall(s):
    bands(s, [(.14, .015, 2, *SKY), (.225, .03, 2.6, *LILAC), (.42, .02, 1, *NAVY), (.66, .015, 2, *PINE), (.82, .03, 2.4, *LEAFG), (1.1, 0, 0, *WATER)]); mosaic(s, 13, 3); c = Clay(s, 13)
    c.cloud(.72, .035, .13); c.cloud(.48, .092, .30, (226, 232, 244)); c.cloud(.50, .125, .18, (150, 184, 228))
    for x, y, r in ((.20, .33, .24), (.42, .26, .30), (.64, .30, .26), (.30, .42, .22), (.10, .38, .16), (.72, .38, .20)): s.paint(s.disc(x * s.w, y * s.ht, r * s.w), (92, 152, 92))
    b = s.A.copy(); mosaic(s, 13, 33); k = (np.abs(b - s.A).sum(2) * 0 + (np.mgrid[0:s.ht, 0:s.w][0] > .18 * s.ht) * (np.mgrid[0:s.ht, 0:s.w][0] < .48 * s.ht))[..., None]; s.A[:] = s.A * k + b * (1 - k)
    bark = (150, 148, 138); c.poly([(.24, .590), (.16, .612), (.10, .602), (.22, .560), (.27, .500), (.28, .410), (.24, .330), (.33, .335), (.38, .378), (.44, .330), (.52, .335), (.45, .410), (.44, .500), (.48, .560), (.62, .600), (.50, .600), (.40, .585), (.34, .612), (.30, .585)], bark)
    for p, w in (([(.28, .36), (.18, .295), (.08, .262)], .045), ([(.30, .35), (.28, .270), (.20, .222)], .05), ([(.38, .36), (.42, .265), (.38, .205)], .05), ([(.45, .35), (.58, .275), (.62, .218)], .05), ([(.46, .38), (.64, .345), (.80, .325)], .042), ([(.52, .31), (.70, .285), (.76, .258)], .03)): c.line(p, w, bark)
    c.ball(.345, .430, .040, (34, 34, 42), 1.3)
    for k in range(42): x, y = c.g.uniform(.03, .82), c.g.uniform(.20, .43); [c.leaf(x, y, a + c.g.uniform(-.2, .2), .05, ((208, 196, 96), (224, 184, 110), (126, 160, 84), (196, 112, 60))[k % 4], .35) for a in (0, 1.26, 2.5, 3.8, 5.0)]
    for p in ([(.80, .560), (.78, .48), (.92, .40)], [(.78, .50), (.64, .45), (.54, .42)], [(.79, .47), (.86, .43), (.84, .38)]): c.line(p, .035, (196, 124, 84))
    c.ball(.66, .455, .085, (146, 104, 66), .4); c.ball(.66, .448, .045, (226, 220, 200), .5); bird(c, .10, .46, .10, (130, 50, 46)); bird(c, .92, .445, .10, (40, 56, 110))
    c.ball(.68, .565, .100, (126, 80, 50), 1.1); c.ball(.63, .520, .062, (136, 88, 56)); c.leaf(.74, .590, .25, .20, (70, 52, 44), .32); c.line([(.52, .485), (.54, .575)], .035, (222, 200, 160))
    for k in range(60): a, r = c.g.uniform(0, 6.28), c.g.uniform(0, 1) ** .5; c.ball(.76 + .20 * r * math.cos(a), .648 + .032 * r * math.sin(a), .022, ((206, 96, 50), (112, 146, 70), (150, 170, 84))[k % 3])
    for x, y in ((.46, .628), (.15, .735)): [c.leaf(x, y, a, .12, (52, 92, 66), .26) for a in np.arange(7) * .9]; c.flower(x, y, .035, (226, 150, 150))
    for x, y in ((.14, .795), (.34, .790)): [c.leaf(x, y, -math.pi / 2 + t, .16, (92, 148, 86), .16) for t in np.linspace(-1, 1, 7)]
    f = (190, 96, 44); c.poly([(.26, .742), (.34, .725), (.36, .705), (.34, .672), (.41, .695), (.46, .690), (.44, .712), (.52, .728), (.62, .722), (.84, .722), (.94, .745), (.92, .790), (.80, .800), (.66, .795), (.54, .790), (.48, .765), (.40, .748), (.30, .756)], f); c.ball(.385, .722, .015, (20, 16, 14))
    for x, y in ((.54, .780), (.63, .788), (.82, .786), (.90, .780)): c.poly([(x - .035, y), (x + .035, y), (x + .018, y + .088), (x - .012, y + .088)], f); c.poly([(x - .020, y + .012), (x + .010, y + .012), (x + .006, y + .078), (x - .010, y + .078)], (236, 218, 190))
    for x, y in ((.16, .868), (.40, .890), (.80, .918), (.56, .942)): c.leaf(x - .08, y, .12, .30, (62, 92, 88), .17); c.line([(x - .02, y + .004), (x + .16, y + .008)], .016, (206, 104, 96)); c.leaf(x + .22, y + .010, .5, .07, (62, 92, 88), .3); c.leaf(x + .22, y + .008, -.4, .07, (62, 92, 88), .3)
    c.line([(.06, .895), (.24, .945), (.36, .985)], .03, (200, 180, 146)); c.line([(.16, .922), (.30, .915)], .018, (200, 180, 146)); stones(c, .985, 34, (.035, .065), dy=.012)


def paint_winter(s):
    bands(s, [(.055, .008, 1, *SKY), (.085, .010, 2, *LILAC), (.215, .02, 1.2, (62, 92, 56), (96, 116, 70)), (.52, .02, 2, *NAVY), (.69, .02, 1, (70, 104, 66), (120, 140, 76)), (.875, .01, 1, (34, 40, 52), (58, 66, 82)), (1.1, 0, 0, (226, 230, 232), (246, 246, 244))]); mosaic(s, 13, 4); c = Clay(s, 14)
    for x, r in ((.30, .05), (.34, .03), (.27, .03)): c.line([(x, .075), (x - .01, .205)], r, ((84, 168, 224), (176, 214, 238), (60, 130, 206))[int(x * 100) % 3])
    for k in range(16): c.ball(.17 + .02 * (k % 2), .085 + .008 * k, .032, ROCKS[k % 5]); c.ball(.44 - .02 * (k % 2), .085 + .008 * k, .032, ROCKS[(k + 2) % 5])
    c.cloud(.30, .225, .20, (232, 224, 204)); c.cloud(.68, .055, .15)
    for x, y in ((.20, .035), (.48, .030), (.86, .022), (.72, .105), (.14, .115), (.56, .135), (.90, .190), (.40, .285), (.14, .365), (.92, .345), (.16, .545), (.42, .555)): [c.line([(x - .045 * math.cos(a), y - .045 * math.sin(a) * s.w / s.ht), (x + .045 * math.cos(a), y + .045 * math.sin(a) * s.w / s.ht)], .012, (232, 238, 240)) for a in (0, 1.05, 2.09)]
    c.poly([(.64, .515), (.92, .515), (.96, .870), (.60, .870)], (138, 86, 44)); [c.line([(.66 + .05 * k, .525), (.64 + .055 * k, .865)], .010, (92, 54, 30)) for k in range(6)]
    for row in range(13):
        y = .205 + .026 * row; w = .10 + .30 * (row / 12) ** .8
        for k in range(7): x = .74 + w * (k / 3 - 1); c.leaf(x, y, math.pi / 2 + (k - 3) * .22, .15, ((72, 124, 92), (98, 150, 108), (54, 104, 82))[(k + row) % 3], .30)
    for x, y in ((.60, .600), (.74, .585), (.70, .620)): c.leaf(x, y, .8, .10, (88, 130, 84), .4); c.leaf(x, y, 2.3, .10, (88, 130, 84), .4)
    c.ball(.33, .775, .335, (30, 32, 38), .95)
    for k in range(15): a = math.pi * (1 + k / 14); c.ball(.33 + .35 * math.cos(a), .768 + .100 * math.sin(a), .060, ROCKS[k % 5])
    for k in range(9): a = math.pi * (1.06 + .80 * k / 8); c.cloud(.33 + .36 * math.cos(a), .752 + .108 * math.sin(a), .070, (244, 246, 246))
    c.ball(.34, .800, .25, (70, 56, 50), .95); [c.ball(x, .738, .052, (78, 62, 54)) for x in (.18, .50)]; c.ball(.34, .785, .170, (84, 68, 58), .95); c.ball(.34, .820, .080, (150, 110, 84), .8); c.ball(.34, .806, .032, (24, 20, 22)); [c.ball(x, .770, .018, (16, 14, 14)) for x in (.26, .42)]; [c.ball(x, .862, .085, (64, 52, 46), .7) for x in (.14, .54)]
    for x in (.16, .36): [c.leaf(x, .975, -math.pi / 2 + t, .22, (70, 122, 70), .13) for t in np.linspace(-.9, .9, 7)]
    for x, y in ((.88, .890), (.92, .905), (.60, .910), (.52, .965), (.66, .955)): c.ball(x, y, .045, ROCKS[int(x * 50) % 5])


def feathers(c, x0, y0, x1, y1, n, L, a, col):
    for k in range(n): t = k / max(n - 1, 1); c.leaf(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, a + .3 * t, L, np.array(col) * (.85 + .3 * (k % 2)), .16)


def paint_creatures(s):
    """Glazed clay birds and the bobcat that stand proud of the brick beside the panels. Their outlines are cut in the mesh."""
    s.use("CRANE", (236, 236, 230)); c = Clay(s, 21); c.poly([(.0, .44), (.16, .40), (.20, .46), (.16, .52), (.0, .54)], (226, 190, 66)); c.poly([(.14, .42), (.44, .50), (.44, .62), (.30, .56), (.16, .54)], (38, 40, 46)); c.ball(.18, .44, .03, (196, 44, 40)); feathers(c, .50, .12, .64, .40, 7, .22, -.1, (52, 56, 66)); c.poly([(.64, .58), (1, .74), (1, .86), (.64, .70)], (50, 50, 56)); [c.line([(.40 + .05 * k, .34), (.46 + .04 * k, .62)], .01, (196, 198, 198)) for k in range(4)]
    s.use("HERON", (70, 92, 128)); c = Clay(s, 22); c.poly([(0, .36), (.16, .32), (.16, .42), (0, .42)], (214, 180, 80)); c.poly([(.12, .28), (.30, .28), (.44, .40), (.40, .46), (.24, .40)], (186, 196, 206)); c.ball(.20, .32, .018, (20, 20, 20)); feathers(c, .48, .24, .74, .40, 9, .30, -1.1, (44, 66, 128)); feathers(c, .30, .62, .66, .58, 10, .28, 1.9, (44, 62, 120)); c.poly([(.76, .52), (1, .60), (1, .72), (.76, .62)], (198, 166, 96))
    s.use("LYNX", (196, 156, 110)); c = Clay(s, 23); g = c.g; c.poly([(0, .84), (.16, .70), (.30, .74), (.62, .72), (1, .68), (1, .80), (.6, .80), (.30, .90), (.10, .94)], (104, 62, 42)); c.line([(.03, .36), (.14, .76)], .05, (104, 62, 42)); [c.ball(g.uniform(.36, .88), g.uniform(.34, .64), .010, (96, 62, 40)) for _ in range(60)]; c.ball(.42, .28, .085, (212, 176, 132)); c.ball(.42, .33, .04, (238, 226, 206)); [c.ball(x, .26, .016, (50, 90, 60)) for x in (.385, .455)]; c.ball(.42, .31, .012, (150, 80, 70))
    s.use("EAGLE", (54, 42, 38)); c = Clay(s, 24); c.poly([(0, .62), (.5, .70), (1, .58), (1, .84), (.5, .88), (0, .84)], (120, 76, 50)); feathers(c, .28, .30, .56, .62, 9, .18, 1.2, (74, 58, 52)); c.ball(.22, .12, .11, (240, 240, 236)); c.poly([(.06, .14), (.16, .11), (.16, .20), (.09, .22)], (228, 186, 60)); c.ball(.20, .11, .014, (20, 18, 16)); c.poly([(.50, .62), (.62, .60), (.62, .76), (.48, .76)], (236, 236, 230)); [c.ball(x, .68, .03, (226, 180, 60)) for x in (.36, .46)]


# ------------------------------------------------------------------------------------------------ signage sheet
def tex_signage():
    s = Sheet(SREG); met = np.zeros((N, N))
    for i, f in enumerate((paint_bamboo, paint_fuji, paint_fall, paint_winter)): s.use(f"MURAL{i}"); f(s)
    paint_creatures(s); s.r[:672, 1408:] = .36
    s.use("FLAG_US", (238, 238, 236)); W, H = s.w, s.ht; [s.rect(0, H * k / 13, W, H / 13 + 1, (178, 34, 52)) for k in range(0, 13, 2)]; s.rect(0, 0, W * .4, H * 7 / 13, (46, 52, 104))
    for r in range(9):
        for q in range(6 - r % 2): x, y = (q + .5 + .5 * (r % 2)) * W * .4 / 6, (r + .8) * H * 7 / 13 / 9.6; s.paint(fill((H, W), [[(x + 5.2 * (1 if j % 2 == 0 else .4) * math.sin(j * math.pi / 5), y - 5.2 * (1 if j % 2 == 0 else .4) * math.cos(j * math.pi / 5)) for j in range(10)]], 2), (244, 244, 244))
    s.use("FLAG_JP", (244, 244, 242)); s.paint(s.disc(160, 112, 67), (188, 12, 46)); s.r[448:896, 1408:1824] = .85
    # vertical welcome banner
    s.use("BANNER", (28, 44, 92)); W, H = s.w, s.ht; s.rect(8, 8, W - 16, 4, (236, 232, 220)); s.rect(8, H - 12, W - 16, 4, (236, 232, 220)); s.rect(8, 8, 4, H - 16, (236, 232, 220)); s.rect(W - 12, 8, 4, H - 16, (236, 232, 220)); s.paint(s.disc(W / 2, 84, 56), (206, 40, 52)); s.paint(s.text("jp", "学", W / 2 - 34, 48, 68, 70), (248, 246, 240))
    for k, ch in enumerate("ようこそ"): s.paint(s.text("jp", ch, 64, 164 + 96 * k, 96, 80), (248, 246, 240))
    s.rect(28, 552, W - 56, 3, (206, 40, 52)); [s.paint(s.text("sans", t, 22, 572 + 38 * k, W - 44, 27), (248, 246, 240)) for k, t in enumerate(("RICHMOND", "ELEMENTARY", "SCHOOL"))]; s.paint(s.text("jp", "日本語イマージョン", 22, 698, W - 44, 30), (240, 200, 96)); s.paint(s.text("sans", "JAPANESE IMMERSION", 22, 742, W - 44, 18), (240, 200, 96)); s.r[448:1232, 1824:] = .6
    s.use("ADA", (28, 88, 168)); s.paint(s.rrect(4, 4, 184, 184, 14) - s.rrect(10, 10, 172, 172, 10), (244, 246, 248)); w = (246, 248, 250); s.paint(s.disc(84, 34, 10), w); s.line(84, 46, 88, 84, 11, w); s.line(86, 60, 112, 62, 8, w); s.line(88, 84, 116, 86, 10, w); s.line(116, 86, 126, 112, 10, w); s.paint(np.clip(s.disc(90, 92, 34) - s.disc(90, 92, 26), 0, 1) * (np.mgrid[0:192, 0:192][1] < 104), w); s.paint(s.text("sans", "ENTRANCE", 24, 132, 144, 20), w); s.line(52, 168, 128, 168, 7, w); s.paint(fill((192, 192), [[(122, 156), (146, 168), (122, 180)]]), w)
    s.use("RULES", (244, 244, 240)); s.paint(s.rrect(3, 3, 154, 202, 8) - s.rrect(7, 7, 146, 194, 6), (60, 60, 64)); [s.paint(s.text("sans", t, 16, 20 + 24 * k, 128, 15), (50, 50, 54)) for k, t in enumerate(("SKATEBOARDS", "ROLLER BLADES", "BIKE RIDING", "PROHIBITED", "ON", "SCHOOL GROUNDS"))]; [s.rect(24, 168 + 9 * k, 112, 3, (150, 150, 152)) for k in range(3)]
    s.use("NOTICE", (246, 246, 242)); s.paint(s.text("sans", "RICHMOND SCHOOL", 12, 12, 136, 13), (40, 40, 44)); [s.rect(16, 36 + 11 * k, 128 - 20 * (k % 3 == 2), 4, (130, 130, 134)) for k in range(9)]
    s.use("DOORPAPER", (196, 212, 240)); g = np.random.default_rng(5); [s.paint(s.text("hand", t, 24, 24 + 72 * k, 208, 50), c) for k, (t, c) in enumerate((("WELCOME", (70, 90, 170)), ("BACK TO", (206, 74, 66)), ("SCHOOL!", (70, 130, 84))))]
    s.use("BACKBOARD", (236, 238, 238)); [s.rect(*r, (206, 70, 44)) for r in ((0, 0, 352, 9), (0, 247, 352, 9), (0, 0, 9, 256), (343, 0, 9, 256), (106, 104, 140, 8), (106, 104, 8, 104), (238, 104, 8, 104), (106, 200, 140, 8))]
    s.use("VENT", (150, 152, 152)); [(s.rect(8, y, 304, 9, (198, 200, 200), 0, .9), s.rect(8, y + 9, 304, 10, (58, 60, 62), 0, .1)) for y in range(10, 240, 20)]
    for reg, hd, col in (("POSTER0", "TAIKO", (196, 50, 46)), ("POSTER1", "READ!", (40, 104, 150))):
        s.use(reg, (246, 240, 224), .12); s.rect(0, 0, 192, 46, col, .12); s.paint(s.text("sans", hd, 22, 10, 148, 27), (250, 248, 240), .15); s.ball(96, 132, 56, 56, col, .12, .1, .7); s.ball(96, 132, 38, 38, (244, 230, 196), .12, 0, .9); s.paint(s.text("jp", "太鼓" if hd == "TAIKO" else "読書", 62, 112, 68, 38), (40, 34, 34)); [s.rect(26, 206 + 13 * k, 140, 5, (120, 116, 110)) for k in range(3)]
    for n, i in SWATCH.items():
        c = {"white": (250, 250, 246), "warm": (255, 226, 176), "black": (14, 14, 16), "amber": (255, 170, 70)}[n]; s.a[SW_Y:SW_Y + 64, i * 64:i * 64 + 64] = np.array(c) / 255; s.e[SW_Y:SW_Y + 64, i * 64:i * 64 + 64] = np.array(c) / 255 * (0 if n == "black" else 1)
    return np.clip(s.a, .004, 1), normal_from(s.h, 2.4), np.dstack([np.ones((N, N)), np.clip(s.r, .05, 1), met]), np.clip(s.e, 0, 1)


# ------------------------------------------------------------------------------------------------ interior sheet
BRIGHT = ((206, 64, 56), (236, 176, 60), (70, 140, 84), (56, 110, 176), (226, 122, 60), (140, 90, 160), (240, 236, 224), (60, 160, 170))


def books(s, g, x0, y0, w, h, rows, em=.42):
    s.rect(x0, y0, w, h, (150, 104, 62), .28); rh = h / rows
    for r in range(rows):
        s.rect(x0 + 5, y0 + r * rh + 5, w - 10, rh - 9, (70, 48, 34), .15); x = x0 + 7
        while x < x0 + w - 14: k = int(g.integers(4, 10)); b = int(g.integers(int(rh * .5), max(int(rh * .5) + 1, int(rh - 12)))); s.rect(x, y0 + (r + 1) * rh - 5 - b, k, b, BRIGHT[int(g.integers(8))], em); x += k + 1


def classroom(s, g, v):
    """Back wall of a lit classroom: whiteboard, hiragana chart, students' calligraphy, cubbies, desks in the foreground."""
    W, H = s.w, s.ht; wall = ((236, 226, 196), (226, 232, 214), (240, 222, 196), (222, 230, 234))[v]; s.rect(0, 0, W, H, wall, .52); yy = np.mgrid[0:H, 0:W][0] / H; s.A[:] *= (1.05 - .22 * yy)[..., None]; s.M[:] *= (1.10 - .45 * yy)[..., None]; s.rect(0, 236, W, 6, (150, 112, 74), .3); s.rect(0, H - 14, W, 14, (92, 74, 60), .2)
    bx = (300, 90, 420, 250)[v]; s.rect(bx - 7, 82, 434, 148, (170, 130, 84), .35); s.rect(bx, 89, 420, 134, ((246, 248, 246), (52, 92, 72))[v % 2], (.72, .28)[v % 2]); ink = ((50, 70, 150), (240, 240, 226))[v % 2]
    s.paint(s.text("jp", ("おはようございます", "今日は月曜日", "わたしの町", "春夏秋冬")[v], bx + 24, 104, 300, 40), ink, .6); s.paint(s.text("hand", ("Good morning!", "Today is Monday", "My neighborhood", "Four seasons")[v], bx + 24, 160, 220, 30), ink, .6); [s.ball(bx + 350 + 14 * k, 196, 5, 5, BRIGHT[k], .5) for k in range(4)]
    s.rect(bx, 52, 420, 22, (250, 246, 226), .55); [s.paint(s.text("jp", ch, bx + 8 + 41 * k, 54, 26, 18), (60, 50, 50), .2) for k, ch in enumerate("あいうえおかきくけこ")]
    x = 24 if bx > 200 else 560                         # hiragana chart or world map, calligraphy sheets
    s.rect(x, 64, 178, 150, (250, 248, 238), .6); [[s.rect(x + 8 + 33 * a, 72 + 28 * b, 29, 24, BRIGHT[(a + b) % 8] if v in (1, 3) else (236, 216, 190), .45) for a in range(5)] for b in range(5)]
    for k in range(4):
        px = (x + 200 if x < 200 else x + 190) + 62 * k if x > 200 or k < 1 else W - 250 + 62 * (k - 1)
        if px + 50 < W and not bx - 60 < px < bx + 430: s.rect(px, 70, 50, 104, (252, 250, 244), .62); s.paint(s.text("jp", "友夢空花"[k], px + 8, 84, 34, 34), (24, 22, 24), .1); s.paint(s.text("jp", "山川日月"[k], px + 8, 126, 34, 32), (24, 22, 24), .1)
    books(s, g, 30 if bx > 200 else W - 230, 246, 200, 96, 2); s.rect(W - 130 if bx < 400 else 250, 120, 84, 216, (128, 86, 54), .3); s.rect(W - 104 if bx < 400 else 276, 142, 32, 60, (190, 210, 220), .6)
    for k in range(9):                                  # desks and chairs
        dx = 40 + k * 112 + int(g.integers(-10, 10)); s.rect(dx, 300, 84, 9, (226, 190, 132), .42); s.rect(dx + 4, 309, 5, 62, (120, 124, 128), .2); s.rect(dx + 75, 309, 5, 62, (120, 124, 128), .2); s.rect(dx + 22, 318, 42, 30, BRIGHT[(k + v) % 6], .30); s.rect(dx + 14, 292, 24, 8, BRIGHT[(k * 3 + v) % 8], .4)
    for k in range(3): s.rect(100 + 320 * k, 8, 190, 11, (255, 252, 238), 1.0)
    for k in range(12): px = 20 + k * 84; s.line(px, 30, px + 30, 40, 2, (150, 140, 120), .2); s.paint(fill((H, W), [[(px + 4, 32), (px + 26, 38), (px + 14, 50)]], 2), BRIGHT[k % 8], .5)   # paper bunting


def tex_interior():
    s = Sheet(IREG); g = np.random.default_rng(2276); rows = SHEETS["RS_Interior"][1]
    for k, (h, hm, wm, _) in IBANDS.items():
        r = slice(*rows[k]); fine, mid = noise(h, N, hm, wm, .3, 6, seed=41 + h), noise(h, N, hm, wm, 1.3, .2, seed=42 + h + len(k)); y, x = np.mgrid[0:h, 0:N]; cm = np.ones((h, N, 3)); tx, ty = (x * wm / N / .305).astype(int), (y * hm / h / .305).astype(int)
        if k == "FLOOR": t = g.random((16, 90))[ty % 16, tx % 90]; a = np.where((t > .93)[..., None], np.array([.58, .48, .24]), np.array([.68, .62, .50]) * (.94 + .12 * t)[..., None]) * (.9 + .2 * mid)[..., None]; e, ro = .26, .25      # cream vinyl tile with ochre accents, as in the hallway photographs
        elif k == "CEIL": a = cm * .74 * (.94 + .1 * fine)[..., None]; lamp = (x % 512 > 120) & (x % 512 < 300) & (y > 40) & (y < 72); j = (x % 102 < 2) | (y % 51 < 2); a[j] *= .8; a[lamp] = (1.0, .97, .88); e, ro = np.where(lamp, 1.0, .30)[..., None], .9
        elif k == "HALL": q = y / h; a = np.where((q < .55)[..., None], np.array([.86, .82, .66]), np.array([.66, .76, .62])); a[(q > .55) & (q < .60)] = (.22, .40, .32); a[q > .95] = (.28, .22, .18); e, ro = .40, .7
        else: a = np.array([.84, .80, .70]) * (.96 + .08 * mid)[..., None]; e, ro = .44, .85
        s.a[r] = a; s.e[r] = a * e; s.r[r] = ro; s.h[r] = .5 + .2 * (fine - .5)
    for v in range(4): s.use(f"CLASS{v}"); classroom(s, g, v)
    s.use("LOBBY", (224, 214, 176), .46); W, H = s.w, s.ht; s.rect(0, 200, W, H - 200, (150, 180, 146), .36); s.rect(0, 196, W, 8, (52, 92, 72), .25); s.rect(0, H - 16, W, 16, (74, 56, 44), .2)                                          # end of the hall: office door, stair, notice boards
    s.rect(120, 90, 250, 282, (120, 78, 48), .28); [s.rect(x, 110, 96, 130, (206, 220, 214), .75) for x in (134, 256)]; s.rect(242, 90, 6, 282, (70, 46, 30), .1); s.rect(420, 70, 300, 120, (176, 130, 84), .3); [s.rect(432 + 48 * (k % 6), 80 + 52 * (k // 6), 40, 44, BRIGHT[k % 8], .48) for k in range(12)]; s.rect(430, 220, 280, 120, (128, 84, 52), .25); s.rect(440, 230, 260, 84, (214, 222, 214), .6); [s.ball(460 + 30 * k, 300, 9, 13, (226, 186, 80), .5) for k in range(8)]
    s.rect(780, 60, 200, 312, (92, 76, 62), .15); [s.rect(780, 340 - 30 * k, 200, 10, (186, 176, 156), .3) for k in range(9)]; s.line(790, 320, 970, 110, 8, (150, 104, 62), .3); s.paint(s.text("sans", "OFFICE", 180, 62, 130, 20), (60, 46, 36), .1); s.paint(s.text("jp", "ようこそ リッチモンドへ", 430, 30, 280, 30), (160, 40, 40), .3); [s.rect(140 + 330 * k, 6, 180, 12, (255, 252, 238), 1.) for k in range(3)]
    s.use("STAGE", (196, 160, 96), .34); W, H = s.w, s.ht; s.rect(0, 150, W, 120, (178, 132, 76), .30); s.rect(150, 40, 724, 226, (110, 66, 36), .25); xs = np.arange(700); fold = .62 + .38 * np.abs(np.sin(xs / 11.0 + .6 * np.sin(xs / 47))); k = (slice(54, 262), slice(162, 862)); s.A[k] = np.array([.70, .20, .13]) * fold[None, :, None]; s.M[k] = s.A[k] * .55; s.rect(162, 54, 700, 30, (150, 40, 30), .4)      # cafeteria stage: rust-red curtain, oak front with pierced grilles
    s.rect(140, 262, 744, 12, (226, 178, 104), .5); s.rect(140, 274, 744, 66, (190, 132, 70), .36); [(s.rect(160 + 120 * q, 282, 96, 50, (206, 206, 200), .4), [s.rect(164 + 120 * q + 8 * a, 286 + 8 * b, 4, 4, (70, 66, 60), .1) for a in range(11) for b in range(6)]) for q in range(6)]; s.rect(0, 340, W, 44, (170, 122, 74), .30)
    for x0 in (14, 900): s.rect(x0, 180, 110, 9, (206, 212, 214), .4); [s.ball(x0 + 14 + 27 * q, 204, 10, 7, BRIGHT[q], .4) for q in range(4)]; s.rect(x0 + 50, 189, 6, 150, (120, 124, 128), .2)
    [s.rect(90 + 220 * q, 6, 150, 14, (255, 250, 232), 1.) for q in range(4)]
    s.use("HALLMURAL", (150, 176, 214), .40); W, H = s.w, s.ht; s.rect(0, 210, W, H, (96, 150, 92), .36); c = Clay(s, 9); em = lambda: None                  # painted hallway jungle: trees, butterflies, black cat
    for x in (150, 520, 860): s.rect(x, 90, 56, 260, (128, 84, 54), .34); [s.ball(x + 28 + 74 * math.cos(a), 92 + 46 * math.sin(a), 52, 40, (70, 134, 76), .38, 0, .8) for a in np.arange(7) * .9]
    for q in range(60): x = g.uniform(0, W); s.line(x, 330, x + g.uniform(-14, 14), g.uniform(230, 290), 5, (60 + int(g.integers(50)), 140, 70), .36)
    for x, y, q in ((300, 110, 5), (420, 170, 3), (700, 120, 1), (980, 150, 0)): [s.ball(x + a * 20, y + b * 15, 19, 15, BRIGHT[q], .45, 0, .85) for a, b in ((-1, -1), (1, -1), (-.8, .8), (.8, .8))]; s.line(x, y - 20, x, y + 20, 4, (40, 36, 40), .1)
    s.ball(360, 268, 62, 34, (34, 32, 36), .15, 0, .9); s.ball(424, 236, 26, 24, (34, 32, 36), .15, 0, .9); s.ball(700, 60, 34, 34, (236, 140, 90), .5, 0, .9); s.rect(0, 344, W, 40, (60, 110, 84), .25)
    s.use("OFFICE", (230, 224, 204), .48); s.rect(40, 70, 170, 120, (190, 208, 216), .7); s.rect(122, 70, 5, 120, (160, 130, 90), .2); books(s, g, 300, 60, 180, 220, 4); s.rect(30, 250, 250, 12, (190, 140, 88), .4); s.rect(40, 262, 230, 90, (150, 104, 62), .3); s.rect(110, 196, 70, 50, (40, 44, 50), .2); s.rect(115, 200, 60, 40, (120, 170, 210), .8); s.rect(150, 8, 200, 12, (255, 252, 238), 1.); s.rect(0, 366, 512, 18, (90, 70, 56), .2)
    s.use("LIBRARY", (232, 220, 190), .45); books(s, g, 10, 40, 492, 330, 5, .5); s.rect(0, 0, 512, 10, (255, 250, 232), .8)
    return np.clip(s.a, .004, 1), normal_from(s.h, 1.6), np.dstack([np.ones((N, N)), s.r, np.zeros((N, N))]), np.clip(s.e, 0, 1)


# ------------------------------------------------------------------------------------------------ brick, trim and ground sheets
def ramp(t, *cols):
    """Blend through sRGB byte colours with t in 0..1."""
    C = np.array(cols, float) / 255; t = np.clip(t, 0, 1) * (len(C) - 1); i = np.minimum(t.astype(int), len(C) - 2); f = (t - i)[..., None]; return C[i] * (1 - f) + C[i + 1] * f


BUFF_TONES = ((166, 118, 96), (182, 138, 112), (192, 153, 126), (202, 168, 138), (186, 136, 114))          # sampled from sunlit photographs of the entrance bay
BASE_TONES = ((106, 90, 84), (128, 108, 98), (148, 122, 104), (154, 108, 90), (162, 92, 72), (166, 134, 112))     # and of the brick around the mosaics


def tex_brick(tones, seed, mortar, spread):
    """72 courses of long Norman brick, 16 to the row, half bond, with raked joints. spread: how lively the mix is."""
    g = np.random.default_rng(seed); R, C = 72, 16; y, x = np.mgrid[0:N, 0:N] + .5; r = (y / N * R).astype(int); xs = (x / N * C + (r % 2) * .5) % C; c = xs.astype(int); fx, fy = xs - c, y / N * R - r
    ex, ey = np.minimum(fx, 1 - fx) * N / C, np.minimum(fy, 1 - fy) * N / R; e = np.minimum(ex - 1.7, ey - 2.0); j = np.clip(1 - e, 0, 1); r1, r2 = g.random((R, C))[r, c], g.random((R, C))[r, c]
    fine, mid, drag = noise(N, N, 4.8, 4.8, .3, 30, seed=seed + 1), noise(N, N, 4.8, 4.8, 1.2, .3, seed=seed + 2), noise(N, N, 4.8 * 6, 4.8, .6, 6, seed=seed + 3)
    a = ramp(.5 + spread * (r1 - .5) + .35 * (mid - .5), *tones) * (.86 + .18 * fine + .10 * drag)[..., None]; a[r2 > .95] *= np.array([.80, .74, .72]); a[r2 < .04] *= 1.10
    a = a * (1 - j[..., None]) + np.array(mortar) / 255 * (.82 + .30 * fine)[..., None] * j[..., None]; a *= (.95 + .10 * mid)[..., None]
    h = np.clip(e / 3.5, 0, 1) * (.72 + .12 * r2) + .20 * drag + .10 * fine; return np.clip(a, .004, 1), normal_from(h, 2.8), np.dstack([np.clip(.68 + .42 * blur(h, 2), .6, 1), np.clip(.80 + .12 * j + .06 * (fine - .5), .05, 1), np.zeros((N, N))])


def trim_band(k, h, hm, wm):
    """albedo, height, roughness, metal for one trim band."""
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 100 + 17 * s + len(k) * 7 + ord(k[0])); fine, mid = n(.3, 20, s=1), n(1.2, .4, s=2); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N))
    if k == "SOLDIER":                                  # bricks on end
        g = np.random.default_rng(9); xs = x / N * 72; c = xs.astype(int); e = np.minimum(np.minimum(xs - c, 1 - xs + c) * N / 72 - 1.9, np.minimum(y, h - y) - 1.5); j = np.clip(1 - e, 0, 1); a = ramp(.1 + .8 * g.random(72)[c] + .3 * (mid - .5), *BASE_TONES) * (.86 + .26 * fine)[..., None]
        return a * (1 - j[..., None]) + np.array([.50, .45, .39]) * j[..., None], np.clip(e / 3.5, 0, 1) * .8 + .15 * fine, .82 + .1 * j, 0
    if k == "STEEL": a = one * (.90 + .14 * (mid - .3)); return np.dstack([a] * 3), .5 + .1 * fine, .46 + .16 * mid, .35
    if k == "METAL": a = one * (.90 + .12 * mid); return np.dstack([a] * 3), .5 * one, .32 + .18 * mid, .70
    if k == "PAINT": a = .92 + .08 * mid + .04 * (fine - .5); return np.dstack([a] * 3), .5 + .1 * fine, .50 + .12 * mid, 0
    if k == "BLIND": a = .88 + .10 * mid + .05 * (fine - .5) - .10 * np.clip(1 - y / h * 6, 0, 1); return np.dstack([a] * 3), .5 + .12 * fine, .72 * one, 0                                       # painted infill panels
    if k == "WOOD": gr = noise(h, N, hm * 14, wm * .6, 1.0, .5, seed=61); a = (.72 + .46 * gr) * np.where(x % 341 < 3, .6, 1); return np.dstack([a, a * .97, a * .93]), gr, .78 * one, 0
    if k == "LOUVER": p = (y / h * 6) % 1; a = (.42 + .58 * p) * (.94 + .1 * mid); return np.dstack([a] * 3), p, .5 * one, .3
    if k == "RIB": w = .5 + .5 * np.cos(x / N * 2 * math.pi * 52); p = np.clip(w * 2.4 - .7, 0, 1); a = (.58 + .40 * p) * (.94 + .1 * mid); return np.dstack([a] * 3), p, .46 + .1 * mid, .5
    if k == "STONE": a = (.72 + .10 * mid + .12 * (fine - .5)) * (1 - .07 * np.clip((n(1.4, .3, 4, 5) - .58) * 4, 0, 1)); return np.dstack([a, a * .985, a * .945]), .5 * fine + .3 * mid, .90 * one, 0      # cast concrete
    a = (.60 + .10 * mid + .12 * (fine - .5)) * (1 - .22 * np.clip(y / h * 2 - 1.1, 0, 1)); return np.dstack([a, a * .985, a * .95]), .5 * fine + .3 * mid, .92 * one, 0      # PLINTH


def ground_band(k, h, hm, wm):
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 300 + 13 * s + ord(k[0])); fine, mid = n(.25, 30, s=1), n(1.3, .3, s=2); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N))
    if k == "SHINGLE":                                  # brown architectural shingle, 28 courses of .143 m
        g = np.random.default_rng(24); q = y / h * 28; r = q.astype(int); f = q - r; off = g.random(28); u = (x / N * 41 + off[r] * 41) % 41; c = u.astype(int); t, t2 = g.random((28, 41))[r, c], g.random((28, 41))[r, c]; cut = np.clip(1 - np.minimum(u - c, 1 - u + c) * 49.9 / 1.6, 0, 1); lip = np.clip((f - .84) / .16, 0, 1)
        a = ramp(.15 + .7 * t + .4 * (mid - .5), (104, 78, 66), (132, 102, 86), (150, 120, 102), (122, 90, 76)) * (.80 + .36 * fine)[..., None] * (1 - .30 * cut * (t2 > .3) - .34 * lip)[..., None]; return a, .5 * (1 - f) * .8 + .22 * fine - .4 * lip - .2 * cut, .93 * one, 0
    if k == "ROOF":                                     # white single-ply membrane: welded laps, ponding marks
        d = np.clip((n(1.3, .15, 4, 3) - .55) * 3.0, 0, 1); lap = np.clip(1 - np.abs(x % 409.6 - 204) / 2.5, 0, 1); streak = np.clip((noise(h, N, hm * .4, wm * 4, 1.2, .4, 8, 77) - .68) * 4, 0, 1); a = .80 - .08 * d * (.6 + .6 * fine) - .10 * lap - .07 * streak + .04 * (fine - .5); return np.dstack([a, a * .995, a * .98]), .2 * fine + .5 * lap - .2 * d, .62 + .25 * d, 0
    if k == "CONC":                                     # 1.5 m flags with tooled joints, gum and stains
        pw = N / 9; g = np.maximum(np.clip(1 - (np.minimum(x % pw, pw - x % pw) - 1.2) / 1.2, 0, 1), np.clip(1 - (np.minimum(y % (h / 2), h / 2 - y % (h / 2)) - 1.2) / 1.2, 0, 1)); a = .62 + .12 * (mid - .5) + .14 * (fine - .5); a = np.where(n(.0, 6, 13, 3) > .96, a * .84, a) * (1 - .42 * g); return np.dstack([a, a * .985, a * .94]), .4 * fine + .3 * mid - .9 * g, .90 - .06 * mid, 0
    if k == "TURF": b = n(.1, 14, 1e9, 4); a = ramp(.5 * fine + .6 * b - .05, (48, 62, 30), (78, 104, 46), (110, 138, 64)) * (.8 + .4 * mid)[..., None]; return a, .6 * b + .3 * fine, .95 * one, 0
    b = n(.5, 9, 40, 5); a = np.dstack([.55 + .55 * np.clip((b - .35) * 1.8, 0, 1)] * 3) * (.85 + .3 * fine)[..., None] * (.55 + .45 * np.clip((n(.4, 6, 26, 6) - .30) * 3, 0, 1))[..., None]; return a, b, .85 * one, 0      # LEAF: a pale clump the vertex colour dyes


def tex_chainlink():
    """Woven 50 mm mesh, 32 diamonds to the 1.6 m tile, wire in the alpha channel."""
    y, x = np.mgrid[0:N, 0:N] + .5; p = N / 32; a, b = (x + y) % p, (x - y) % p; w = 2.6; da, db = np.minimum(a, p - a) * .7071, np.minimum(b, p - b) * .7071; m = np.clip(w - np.minimum(da, db) + .5, 0, 1); z = np.where(da < db, 1 - (da / w).clip(0, 1) ** 2, (1 - (db / w).clip(0, 1) ** 2) * .8)
    c = (.52 + .22 * z * m)[..., None] * np.array([.97, 1.0, 1.02]); return np.dstack([c, m]), normal_from(z * m, 1.2), np.dstack([np.ones((N, N)), np.full((N, N), .42), .6 * m])


def sheet(mat, fn, ks):
    al, nr, om = np.zeros((N, N, 3)), np.zeros((N, N, 3)), np.ones((N, N, 3)); bands_, rows = SHEETS[mat]
    for k, (h, hm, wm, _) in bands_.items():
        r = slice(*rows[k]); t = fn(k, h, hm, wm); al[r] = np.clip(t[0], .004, 1); nr[r] = normal_from(t[1], ks.get(k, 1.6)); om[r, :, 0] = np.clip(.72 + .5 * blur(t[1], 2), .6, 1); om[r, :, 1] = np.clip(t[2], .05, 1); om[r, :, 2] = t[3]
    return al, nr, om


def textures():
    """Material -> (albedo, normal, ORM[, emission]), every sheet 2048 x 2048."""
    return {"RS_BrickBuff": tex_brick(BUFF_TONES, 1953, (132, 117, 104), .80), "RS_BrickFlashed": tex_brick(BASE_TONES, 1955, (120, 109, 98), 1.0), "RS_TrimMetal": sheet("RS_TrimMetal", trim_band, {"PAINT": .4, "STEEL": .5, "METAL": .4, "BLIND": .4, "SOLDIER": 2.6, "RIB": 3.0, "LOUVER": 3.0}),
            "RS_RoofGround": sheet("RS_RoofGround", ground_band, {"SHINGLE": 2.4}), "RS_Interior": tex_interior(), "RS_Signage": tex_signage(), "RS_ChainLink": tex_chainlink()}


# ------------------------------------------------------------------------------------------------ Blender: materials, objects, export
def load_img(tmp, name, a, data):
    """Write the PNG to disk, load it, reload it from disk, then pack: generated buffers can embed black in 5.3."""
    p = tmp / f"{name}.png"; write_png(p, a); im = bpy.data.images.load(str(p)); im.name = name; im.colorspace_settings.name = "Non-Color" if data else "sRGB"; im.reload(); im.pack(); return im


GLASS = {"RS_GlassClear": ((.050, .060, .064), .28, .05)}
SEE_THROUGH = (*GLASS, "RS_ChainLink")


def make_materials(tmp, tex):
    mats = {}
    for name in MATS:
        m = bpy.data.materials.new(name); m.use_nodes = True; nt = m.node_tree; bs = nt.nodes["Principled BSDF"]; L = nt.links.new; mats[name] = m
        if name in SEE_THROUGH and hasattr(m, "surface_render_method"): m.surface_render_method = "BLENDED"
        if name in GLASS:
            c, a, r = GLASS[name]; bs.inputs["Base Color"].default_value = (*c, 1); bs.inputs["Alpha"].default_value = a; bs.inputs["Roughness"].default_value = r; continue
        t = tex[name]

        def node(im): q = nt.nodes.new("ShaderNodeTexImage"); q.image = im; return q
        al = node(load_img(tmp, name + "_albedo", t[0], False))
        if name == "RS_ChainLink": L(al.outputs["Color"], bs.inputs["Base Color"]); L(al.outputs["Alpha"], bs.inputs["Alpha"])
        else:
            vc = nt.nodes.new("ShaderNodeVertexColor"); vc.layer_name = "Color"; mx = nt.nodes.new("ShaderNodeMix"); mx.data_type = "RGBA"; mx.blend_type = "MULTIPLY"; mx.inputs[0].default_value = 1.0; L(al.outputs["Color"], mx.inputs[6]); L(vc.outputs["Color"], mx.inputs[7]); L(mx.outputs[2], bs.inputs["Base Color"])
        nm = nt.nodes.new("ShaderNodeNormalMap"); L(node(load_img(tmp, name + "_normal", t[1], True)).outputs["Color"], nm.inputs["Color"]); L(nm.outputs["Normal"], bs.inputs["Normal"])
        sp = nt.nodes.new("ShaderNodeSeparateColor"); L(node(load_img(tmp, name + "_orm", t[2], True)).outputs["Color"], sp.inputs[0]); L(sp.outputs[1], bs.inputs["Roughness"]); L(sp.outputs[2], bs.inputs["Metallic"])
        if len(t) > 3: L(node(load_img(tmp, name + "_emission", t[3], False)).outputs["Color"], bs.inputs["Emission Color"]); bs.inputs["Emission Strength"].default_value = 1.6 if name == "RS_Signage" else .9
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
    root = bpy.data.objects.new("RichmondSchool_Markers", None); sc.objects.link(root)
    for n, p, R, sca in MARK:
        e = bpy.data.objects.new(n, None); sc.objects.link(e); e.parent = root; r = TO_B @ Matrix(R.tolist()) @ TO_B.transposed(); e.matrix_world = Matrix.Translation(TO_B @ Vector(p)) @ r.to_4x4() @ Matrix.Diagonal((sca[0], sca[2], sca[1], 1))


def patch_glb(path):
    """Set outright the material flags the exporter guesses at, and share each ORM map as occlusion."""
    b = path.read_bytes(); n = struct.unpack_from("<I", b, 12)[0]; j = json.loads(b[20:20 + n]); rest = b[20 + n:]
    for m in j["materials"]:
        g = m["name"] in SEE_THROUGH; m.pop("alphaCutoff", None); m["alphaMode"] = "BLEND" if g else "OPAQUE"; m["doubleSided"] = g; t = m["pbrMetallicRoughness"].get("metallicRoughnessTexture")
        if t: m["occlusionTexture"] = {"index": t["index"]}
    s = json.dumps(j, separators=(",", ":")).encode(); s += b" " * (-len(s) % 4); path.write_bytes(struct.pack("<4sII", b"glTF", 2, 20 + len(s) + len(rest)) + struct.pack("<I4s", len(s), b"JSON") + s + rest)


# ------------------------------------------------------------------------------------------------ checks
OBJECTS = ("Richmond_School", "Richmond_Roof", "Richmond_Gym", "Richmond_Signage", "Richmond_Site")
PNGS = 3 * 7 + 2                                        # seven textured materials, two of them with an emission map


def check_geometry():
    """Everything that can be proved without Blender. Returns the triangle count."""
    tris, stats, mats = 0, {}, {}; lo, hi = np.full(3, 1e9), np.full(3, -1e9)
    for (o, m), b in BUCKETS.items():
        v = np.array(b.v); assert np.isfinite(v).all() and np.isfinite(np.array(b.uv)).all(), (o, m); assert len(b.v) == len(b.uv) == len(b.c) and len(b.f) == len(b.s), (o, m)
        t = sum(len(f) - 2 for f in b.f); tris += t; stats[o] = stats.get(o, 0) + t; mats[m] = mats.get(m, 0) + t; lo, hi = np.minimum(lo, v.min(0)), np.maximum(hi, v.max(0)); assert min(np.linalg.norm(normal([v[i] for i in f])) for f in b.f) > 1e-7, (o, m, "degenerate face")
        if m not in TILING: vv = np.array(b.uv)[:, 1]; assert vv.min() >= 0 and vv.max() <= 1, (o, m, "v leaves the sheet")
    print(f"grade {DEM_MIN:.2f}, skirt {Y_SKIRT:.2f}, ground floor {F0:.2f}, eaves {Y_E:.2f}, ridge {Y_R + roof_h(20, (NB[2] + NB[3]) / 2):.2f}, lidar maximum {LIDAR_MAX:.2f}"); print("triangles", stats, "total", tris); print("by material", mats)
    kinds = {k: sum(m[0].startswith(k) for m in MARK) for k in ("BOX_", "FLOOR_", "PROP_", "POLE_")}; print("markers", len(MARK), kinds); print("bounds", lo.round(3), hi.round(3)); assert sum(kinds.values()) == len(MARK)
    assert set(stats) == set(OBJECTS) and set(mats) == set(MATS), (set(MATS) ^ set(mats)); check_bounds(lo, hi); assert MIN_TRIS <= tris <= MAX_TRIS, f"{tris} triangles"; assert kinds["BOX_"] >= 40 and kinds["FLOOR_"] >= 12 and kinds["PROP_"] >= 8 and kinds["POLE_"] >= 4; check_markers(); return tris


def check_bounds(lo, hi):
    """The blocks stay on the survey; only eaves, porches, the court and the ball-court fence reach past it."""
    R = np.array(SR + GR); w, n = R.min(0); e, s = R.max(0)
    for got, a, b, what in ((lo[0], w - .60, w - .40, "west"), (hi[0], e + .5, e + 2.0, "east"), (lo[2], n - 5.3, n - 4.8, "north"), (hi[2], s + .40, s + 1.9, "south"), (lo[1], Y_SKIRT - .01, Y_SKIRT + .01, "foundation"), (hi[1], Y_R + 4.5, LIDAR_MAX + .15, "top, lidar maximum")): assert a <= got <= b, f"{what}: {got:.3f} outside {a:.3f} .. {b:.3f}"
    assert Y_SKIRT <= DEM_MIN - 1.2 + 1e-6, "foundation skirt"


def check_markers():
    """Every collider is a right-handed, unsheared box with real size, and the way from 41st up to the doors is clear and smooth."""
    for n, p, R, s in MARK: assert np.allclose(R.T @ R, np.eye(3), atol=1e-6) and np.linalg.det(R) > .999 and min(s) > .01, n
    w = SW_[10]; prev = None
    for d in np.arange(12.6, -1.25, -.15):              # a walker 1.7 m tall going east from the sidewalk to the front doors
        q = w.p(w.L / 2, 0, d); best = -1e9
        for n, p, R, s in MARK:
            if n.startswith("FLOOR"):
                up = R[:, 1]; y = p[1] + (s[1] / 2 - (V(q[0], p[1], q[2]) - np.array(p)) @ up) / up[1]; l = np.abs(R.T @ (V(q[0], y, q[2]) - np.array(p))) - np.array(s) / 2
                if max(l) < 1e-6 and y < F0 + .6: best = max(best, y)
        assert best > 48, f"no floor collider {d:.1f} m from the front wall"; assert prev is None or abs(best - prev) < .16, f"step of {best - prev:+.2f} m at {d:.1f} m"; prev = best; q[1] = best + 1.05
        for n, p, R, s in MARK:
            if n.startswith(("BOX_", "PROP_")): l = np.abs(R.T @ (q - np.array(p))) - np.array(s) / 2; assert not (l[0] < .25 and l[1] < .6 and l[2] < .25), f"{n} blocks the entrance {d:.1f} m out"
            if n.startswith("POLE_"): assert math.hypot(q[0] - p[0], q[2] - p[2]) > .4, f"{n} blocks the entrance"
    assert abs(prev - F0) < .02, prev


def verify_glb(path):
    data = path.read_bytes(); n = struct.unpack_from("<I", data, 12)[0]; g = json.loads(data[20:20 + n]); blob = data[28 + n:]; tris, lo, hi = 0, np.full(3, 1e9), np.full(3, -1e9); names = {q["name"]: q for q in g["nodes"]}
    for q in (*OBJECTS, "RichmondSchool_Markers"): assert q in names, f"missing node {q}"
    kids = [g["nodes"][i]["name"] for i in names["RichmondSchool_Markers"]["children"]]; assert len(kids) == len(MARK) and all(any(k.startswith(p) for k in kids) for p in ("BOX_", "FLOOR_", "PROP_", "POLE_"))
    for m in g["meshes"]:
        for p in m["primitives"]:
            a = g["accessors"][p["attributes"]["POSITION"]]; tris += g["accessors"][p["indices"]]["count"] // 3; lo, hi = np.minimum(lo, a["min"]), np.maximum(hi, a["max"]); mat = g["materials"][p["material"]]["name"]; assert "TEXCOORD_0" in p["attributes"] and ("COLOR_0" in p["attributes"] or mat in SEE_THROUGH), mat
    check_bounds(lo, hi); assert MIN_TRIS <= tris <= MAX_TRIS, tris; mats = {m["name"]: m for m in g["materials"]}; assert set(mats) == set(MATS), sorted(mats)
    for k, (_, al, _) in GLASS.items(): assert mats[k]["alphaMode"] == "BLEND" and abs(mats[k]["pbrMetallicRoughness"]["baseColorFactor"][3] - al) < .01
    for k, m in mats.items():
        if k not in GLASS: assert "baseColorTexture" in m["pbrMetallicRoughness"] and "metallicRoughnessTexture" in m["pbrMetallicRoughness"] and "normalTexture" in m and "occlusionTexture" in m, f"{k} lost a map"
    for k in ("RS_Interior", "RS_Signage"): assert "emissiveTexture" in mats[k], k
    assert len(g["images"]) == PNGS, len(g["images"]); link = g["textures"][mats["RS_ChainLink"]["pbrMetallicRoughness"]["baseColorTexture"]["index"]]["source"]; tmp = Path(tempfile.mkdtemp(prefix="richmond_verify_"))
    try:
        for i, im in enumerate(g["images"]):
            bv = g["bufferViews"][im["bufferView"]]; raw = blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]; assert raw[:8] == b"\x89PNG\r\n\x1a\n", im.get("name"); assert i != link or raw[25] == 6, "the chain-link sheet lost its alpha channel"; p = tmp / f"{i}.png"; p.write_bytes(raw); q = bpy.data.images.load(str(p)); q.colorspace_settings.name = "Non-Color"; a = np.empty(len(q.pixels), np.float32); q.pixels.foreach_get(a); a = a.reshape(-1, q.channels)[:, :3]
            print(f"  PNG {im.get('name', i):<28} {q.size[0]}x{q.size[1]}  max {a.max() * 255:.0f}  mean {a.mean() * 255:.0f}  {len(raw) / 1e6:.2f} MB"); assert tuple(q.size) == (N, N) and a.max() > .5 and a.std() > .005, f"{im.get('name')} is black, flat or the wrong size"; bpy.data.images.remove(q)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    print(f"RESULT {path.name}: {tris} tris, {len(mats)} materials, {len(g['images'])} PNGs, {len(kids)} markers, {len(data) / 1e6:.1f} MB, bounds {lo.round(2)} .. {hi.round(2)}")


# ------------------------------------------------------------------------------------------------ inspection sheet
VIEWS = [("front_41st", (146.5, 51.2, 467.5), (178.0, 54.6, 465.3), 24, 1.0), ("gym_mosaics_corner", (148.5, 51.0, 424.0), (170.0, 52.8, 424.5), 20, 1.0),                 # name, eye, target, lens, daylight
         ("playground_rear_aerial", (250.0, 76.0, 400.0), (196.0, 51.0, 457.0), 30, 1.0), ("dusk_entrance", (163.0, 50.5, 468.3), (177.0, 53.0, 465.6), 24, .10)]


def studio_ground():
    """Street, sidewalk and yard for the render only: (name, quad) pairs draped on the DEM."""
    out = []; cut = lambda a, b, n: np.linspace(a, b, n + 1)
    for name, xs, zs, lift in (("Street", cut(110, 290, 30), cut(370, 540, 30), .06), ("Sidewalk", cut(156.2, 159.9, 1), cut(385, 525, 24), WALK), ("Yard", cut(159.9, 246, 20), cut(396, 515, 24), WALK)):
        out += [(name, [(x, dem(x, z) + lift, z) for x, z in ((a, d), (b, d), (b, c), (a, c))]) for a, b in zip(xs, xs[1:]) for c, d in zip(zs, zs[1:])]
    return out


def render_sheet(out):
    """Re-import the exported file into an empty scene and render what the game will get."""
    bpy.ops.wm.read_factory_settings(use_empty=True); bpy.ops.import_scene.gltf(filepath=str(OUT)); out.mkdir(parents=True, exist_ok=True); sc = bpy.context.scene; B = lambda p: Vector((p[0], -p[2], p[1]))
    for name, c in (("Street", (.065, .065, .07, 1)), ("Sidewalk", (.34, .33, .31, 1)), ("Yard", (.15, .16, .12, 1))):
        Q = [q for n, q in studio_ground() if n == name]; me = bpy.data.meshes.new(name); me.from_pydata([B(p) for q in Q for p in q], [], [tuple(range(4 * i, 4 * i + 4)) for i in range(len(Q))]); m = bpy.data.materials.new(name); m.use_nodes = True
        m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = c; m.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = .9; me.materials.append(m); sc.collection.objects.link(bpy.data.objects.new(name, me))
    w = bpy.data.worlds.new("Sky"); w.use_nodes = True; bg = w.node_tree.nodes["Background"]; sc.world = w; sun = bpy.data.lights.new("Sun", "SUN"); sun.color = (1, .94, .85); sun.angle = math.radians(2); so = bpy.data.objects.new("Sun", sun); sc.collection.objects.link(so)
    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam")); cam.data.clip_end = 600; sc.collection.objects.link(cam); sc.camera = cam; sc.render.engine = "CYCLES"; sc.cycles.samples = 64; sc.cycles.use_denoising = True; sc.cycles.transparent_max_bounces = 16
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 960, 640, 100; sc.render.image_settings.file_format = "PNG"; sc.view_settings.view_transform = "AgX"; tiles = []
    for name, at, to, lens, day in VIEWS:
        cam.location = B(at); cam.rotation_euler = (B(to) - B(at)).to_track_quat("-Z", "Y").to_euler(); cam.data.lens = lens; rear = "rear" in name
        so.rotation_euler = Vector(B((-.60, -.72, .35) if rear else (.66, -.66, -.36))).to_track_quat("-Z", "Y").to_euler(); sun.energy = 3.4 if day > .5 else 0.0; bg.inputs[0].default_value = (.42, .55, .78, 1) if day > .5 else (.16, .20, .42, 1); bg.inputs[1].default_value = .9 if day > .5 else .35
        p = out / f"{name}.png"; sc.render.filepath = str(p); bpy.ops.render.render(write_still=True); im = bpy.data.images.load(str(p)); a = np.empty(len(im.pixels), np.float32); im.pixels.foreach_get(a); tiles.append(a.reshape(im.size[1], im.size[0], im.channels)[::-1, :, :3].copy()); bpy.data.images.remove(im)
    write_png(out / "sheet.png", np.vstack([np.hstack(tiles[:2]), np.hstack(tiles[2:])])); print(f"inspection sheet: {out / 'sheet.png'} (1920x1280)")


def main():
    if "--dry-run" in ARGS:
        build(); keep = arg("--textures"); count = 0
        if keep: keep.mkdir(parents=True, exist_ok=True)
        for name, t in textures().items():
            for k, a in zip(("albedo", "normal", "orm", "emission"), t):
                assert a.shape[:2] == (N, N) and a.shape[2] == (4 if (name, k) == ("RS_ChainLink", "albedo") else 3) and np.isfinite(a).all() and a.max() > .5 and a.std() > .005, (name, k, a.shape, a.max()); count += 1; print(f"  {name}_{k:<9} max {a.max():.2f} mean {a.mean():.2f}")
                if keep: write_png(keep / f"{name}_{k}.png", a)
        assert count == PNGS, count; print("DRY RUN OK: nothing exported"); return
    if bpy is None: sys.exit("run this inside Blender, or pass --dry-run")
    bpy.ops.wm.read_factory_settings(use_empty=True); build(); tmp = Path(tempfile.mkdtemp(prefix="richmond_tex_"))
    try:
        to_objects(make_materials(tmp, textures())); OUT.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", export_yup=True, export_apply=False, export_image_format="AUTO", export_tangents=True, export_vertex_color="ACTIVE", export_all_vertex_colors=False, export_animations=False, export_cameras=False, export_lights=False)
        patch_glb(OUT); verify_glb(OUT)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    if RENDER: render_sheet(RENDER)


if __name__ == "__main__":
    main()
