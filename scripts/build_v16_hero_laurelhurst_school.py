#!/usr/bin/env python3
"""
V16  LAURELHURST SCHOOL HERO  (840 NE 41st Ave, 1N2E31BC-16400-B1: Portland Public Schools K-8, 1923)
------------------------------------------------------------------------------------------------------
Blender --background --python scripts/build_v16_hero_laurelhurst_school.py [-- --render /tmp/v16_hero_laurelhurst_school_sheet] [--out x.glb]
python3 scripts/build_v16_hero_laurelhurst_school.py --dry-run [--textures DIR]     geometry, budget, bounds, texture checks; no Blender

Measured:
  data/buildings.geojson            all 40 surveyed corners of B1, and B5 (the covered play structure), via LocalProjection
  data/buildings.geojson            lidar: 2 storeys, roof 9.42 m mean and 10.35 m maximum above grade at 62.22 m
  godot_sim/data/sim_runtime.json   the DEM every foundation, step and prop stands on
  PortlandMaps Summer 2024 ortho    C-shaped main block round two gabled gyms, low west annex and east service block, entrance bays
                                    standing proud of the west, north and south fronts, solar arrays, rooftop plant, play shelter
Read:
  laurelhurstpdx.org walking tour   Claussen & Claussen plans of 1923, dedicated 1924, one-storey annex 1951
  Oregon DOGAMI, Mult_sch90         two storeys, concrete shear walls, no basement

NOT SEEN: no street-level photograph of this school could be obtained, so every elevation is interpretation: window bays, portals,
buttresses, trim, brick colour, doors, interiors and the height of the annex, gyms, service block and play shelter. The Gothic
dress comes from the brief. Secondary listings call the building Colonial Revival, and the ortho shows a straight white coping with
no battlements, so the Gothic parts hang on one switch: BRIEF_GOTHIC = False gives round arches, flat pilasters and a plain
parapet. Battlements are kept to the five entrance bays either way. Flagpole, marquee, bike racks and benches are also from the
brief; their positions are chosen, not surveyed.

Geometry is authored in Godot world metres (x east, y up, z south) and exported 1:1, so the GLB mounts at Vector3.ZERO.
Collider volumes travel as empties under LaurelhurstSchool_Markers (BOX_, FLOOR_, PROP_, POLE_; scale = size, POLE_ origin = foot).
The play shelter is a separate survey building (B5), so the runtime entry must clip both shells.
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
    if _py and "LHS_REEXEC" not in os.environ:
        os.execve(str(_py[-1]), [str(_py[-1]), *sys.argv], {**os.environ, "LHS_REEXEC": "1"})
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
OUT = arg("--out", ROOT / "godot_sim" / "assets_v4" / "v16_hero_laurelhurst_school.glb").resolve()
RENDER = arg("--render")
BLDG_ID, SHELTER_ID = "1N2E31BC-16400-B1", "1N2E31BC-16400-B5"
MIN_TRIS, MAX_TRIS = 13000, 17500
BRIEF_GOTHIC = False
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


class LocalProjection:
    """WGS84 -> Station 9 world metres, with geo_utils.LocalProjection's constants."""
    def __init__(s, lat0=45.510639853548, lon0=-122.62234398286):
        r = math.radians(lat0); s.lat0, s.lon0 = lat0, lon0
        s.k_lat = 111132.92 - 559.82 * math.cos(2 * r) + 1.175 * math.cos(4 * r); s.k_lon = 111412.84 * math.cos(r) - 93.5 * math.cos(3 * r)

    def xz(s, lon, lat): return (lon - s.lon0) * s.k_lon, -(lat - s.lat0) * s.k_lat


_FEATURES = {f["properties"]["BLDG_ID"]: f for f in json.loads((ROOT / "data/buildings.geojson").read_text())["features"] if f["properties"]["BLDG_ID"] in (BLDG_ID, SHELTER_ID)}
surveyed_ring = lambda bid: [LocalProjection().xz(*c[:2]) for c in _FEATURES[bid]["geometry"]["coordinates"][0][:-1]]
RING, SHED = surveyed_ring(BLDG_ID), surveyed_ring(SHELTER_ID)          # anticlockwise on the map, so walls face outwards
assert len(RING) == 40 and len(SHED) == 4, "the survey polygons changed"
_t = math.atan2(RING[7][1] - RING[6][1], RING[7][0] - RING[6][0])       # the long south front sets the building's own axes
AX, BX = (math.cos(_t), math.sin(_t)), (-math.sin(_t), math.cos(_t))    # a runs east along the fronts, b runs south
xz = lambda a, b: (RING[4][0] + a * AX[0] + b * BX[0], RING[4][1] + a * AX[1] + b * BX[1])
local = lambda p: ((p[0] - RING[4][0]) * AX[0] + (p[1] - RING[4][1]) * AX[1], (p[0] - RING[4][0]) * BX[0] + (p[1] - RING[4][1]) * BX[1])
ab_dem = lambda a, b: dem(*xz(a, b))
DEM_MIN = min(dem(p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t) for p, q in zip(RING, RING[1:] + RING[:1]) for t in np.linspace(0, 1, 15))
Y_SKIRT = DEM_MIN - 1.20
_P = _FEATURES[BLDG_ID]["properties"]
GRADE, LIDAR_MEAN, LIDAR_MAX = _P["SURF_ELEV"] * .3048, _P["ROOF_ELEV"] * .3048, (_P["SURF_ELEV"] + _P["MAX_HEIGHT"]) * .3048
F, F2 = 62.55, 66.60                                    # ground floor clears the highest grade; upper floor
Y_BASE = F - .35                                        # brick starts here, on the stone water table
Y_DOOR = Y_BASE + .25                                   # service doors, on top of the water table
SILL1, HEAD1, SILL2, HEAD2 = F + .95, F + 3.35, F2 + .90, F2 + 3.15
Y_STR, Y_COR, Y_ROOF, Y_TOP, Y_MERLON = 70.00, 70.75, 71.25, 72.05, 72.53                # roof and coping straddle the lidar mean, battlements reach its maximum
Y_MID, Y_COURT, Y_EAVE, Y_RIDGE = 70.30, 69.30, 69.60, 71.98                             # inner flat roof, gym valley, gym roofs
Y_ATOP, Y_AROOF, Y_STOP, Y_SROOF = 67.20, 66.72, 66.70, 66.22                            # annex, service block


def srgb(r, g, b, k=1.0):
    f = lambda c: ((c / 255.0) / 12.92 if c <= 10.31 else ((c / 255.0 + 0.055) / 1.055) ** 2.4) * k
    return (f(r), f(g), f(b), 1.0)


WHITE = (1.0, 1.0, 1.0, 1.0)
BLACK, STEEL, GREYST, GALV = srgb(30, 31, 34), srgb(52, 55, 58), srgb(98, 102, 104), srgb(176, 180, 184)
SASH, OAK, BRONZE, COPPER = srgb(232, 228, 214), srgb(112, 70, 40), srgb(70, 54, 40), srgb(104, 132, 116)
OFFWHITE, MEMBRANE, NAVY, ORANGE = srgb(232, 230, 224), srgb(238, 240, 242), srgb(34, 48, 84), srgb(214, 84, 36)


def mul(c, k):
    return (c[0] * k, c[1] * k, c[2] * k, c[3])


def V(*a):
    return np.array(a, float)


def unit(v):
    return v / max(float(np.linalg.norm(v)), 1e-9)


def rot_y(t):
    c, s = math.cos(t), math.sin(t)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]], float)


UP, U3, S3 = V(0, 1, 0), V(AX[0], 0, AX[1]), V(BX[0], 0, BX[1])
YAW = math.atan2(-AX[1], AX[0])                         # turns a world-aligned box square to the building
at = lambda a, b, y: V(xz(a, b)[0], y, xz(a, b)[1])

# ------------------------------------------------------------------------------------------------ texture sheets
BRICK_M = 4.8                                           # the brick sheet tiles every 4.8 m: 72 courses of 24 bricks
# Trim bands run the full width and repeat along u. name: (pixel rows, metres tall, metres wide, repeats upwards)
TBANDS = {"STONE": (640, 2.5, 8.0, True), "CAST": (128, .30, 8.0, False), "SOLDIER": (128, .30, 4.8, False), "STEEL": (96, .30, 8.0, False), "METAL": (96, .30, 8.0, False),
          "PAINT": (96, .30, 8.0, False), "WOOD": (128, .40, 6.4, False), "LOUVER": (128, .60, 9.6, False), "PLINTH": (320, 1.6, 7.68, True), "DECK": (128, 4.0, 8.0, True), "PV": (160, 1.65, 8.24, False)}
GBANDS = {"CONC": (704, 3.0, 6.0, True), "ROOF": (832, 4.0, 9.84, True), "ASPHALT": (512, 4.0, 16.0, True)}
IBANDS = {"FLOOR": (256, 3.0, 24.0, False), "CEIL": (128, 3.0, 24.0, False), "PLASTER": (88, 3.6, 8.0, False), "CORK": (40, .6, 8.0, False)}


def _rows(bands, total):
    y, out = 0, {}
    for k, b in bands.items():
        out[k] = (y, y + b[0]); y += b[0]
    assert y == total, y
    return out


SHEETS = {"LH_TrimMetal": (TBANDS, _rows(TBANDS, N)), "LH_RoofGround": (GBANDS, _rows(GBANDS, N)), "LH_Interior": (IBANDS, _rows(IBANDS, 512))}
BAND_OF = {k: m for m, (b, _) in SHEETS.items() for k in b}
# Picture regions in pixels (x, y, w, h), y down. Interior pictures start below the interior bands.
IREG = {"CLASS0": (0, 512, 1024, 384), "CLASS1": (1024, 512, 1024, 384), "CLASS2": (0, 896, 1024, 384), "CLASS3": (1024, 896, 1024, 384), "GYM": (0, 1280, 1024, 384), "LOBBY": (1024, 1280, 1024, 384),
        "BOOKS": (0, 1664, 1024, 192), "ART0": (1024, 1664, 512, 192), "ART1": (1536, 1664, 512, 192), "ART2": (0, 1856, 1024, 192), "SPARE": (1024, 1856, 1024, 192)}
SREG = {"NAME": (0, 0, 2048, 192), "MARQUEE": (0, 192, 1024, 512), "FLAG": (1024, 192, 608, 320), "DATE": (1632, 192, 416, 160), "NUMBER": (1632, 352, 416, 160), "SHIELD": (1024, 512, 384, 448),
        "QUATRE": (1408, 512, 640, 192), "LEADED": (0, 704, 768, 384), "VENT": (768, 704, 256, 256), "NOTICE": (1664, 704, 384, 256), "DOOR": (0, 1088, 384, 768), "SDOOR": (384, 1088, 384, 768),
        "BACKBOARD": (768, 960, 512, 384), "BIKE": (1280, 960, 384, 256)}
SWATCH = {n: i for i, n in enumerate(["white", "warm", "red", "black", "amber"])}
SW_Y = 1936                                             # row of flat glowing swatches, 64 px each
REGIONS = {**{k: ("LH_Interior", r) for k, r in IREG.items()}, **{k: ("LH_Signage", r) for k, r in SREG.items()}}
MATS = ("LH_Brick", "LH_TrimMetal", "LH_RoofGround", "LH_Interior", "LH_Signage", "LH_GlassClear", "LH_GlassFrost")

# ------------------------------------------------------------------------------------------------ mesh buckets
BUCKETS, OBJ = {}, "LHS_Building"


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
        uv = np.array([(p @ s / BRICK_M, p @ t_ax / BRICK_M) for p in pts]); emit("LH_Brick", pts, uv - np.floor(uv.min(0)), cols); return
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
    emit("LH_Signage", pts, [((SWATCH[sw] * 64 + 32) / N, 1 - (SW_Y + 32) / N)] * len(pts), col, faces, smooth)


def glass(pts, out, mat="LH_GlassClear"):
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


W = [Wall(p, q) for p, q in zip(RING, RING[1:] + RING[:1])]             # one wall per surveyed edge
W_E = Wall(RING[11], RING[22])                          # corners 11, 12, 21 and 22 lie on one line to within 4 cm: the whole east wall
E_U = lambda b: (local(RING[11])[1] - b) * W_E.L / (local(RING[11])[1] - local(RING[22])[1])              # b -> u along it
B_S, B_N, A_W, A_G = -12.70, -38.60, 13.50, 20.80       # court: inner face of the south, north and west ranges, west end of the gyms
GYMS = ((-24.0, -13.3), (-38.0, -27.0))                 # north and south eaves of the two gym roofs
X1, X2, X3 = W_E.xz(E_U(B_S)), xz(A_W, B_S), xz(A_W, B_N)
W_M, W_U = Wall(RING[11], X1), Wall(RING[0], RING[3])   # east end of the south range; west wall above the annex roof
IN = [Wall(X1, X2), Wall(X2, X3), Wall(X3, RING[23])]   # parapet walls round the court
LOOP = [W_U, *W[3:11], W_M, *IN, *W[23:40]]             # the two-storey block's coping line, closed
LOWER = [*W[23:40], *W[0:11], W_M]                      # its outer walls at ground level, with the annex in the chain
UPPER = [*W[23:40], W_U, *W[3:11], W_M]
PORTALS = ((37, 1.35), (30, .95), (26, .95), (4, .95), (8, .95))                         # the five projecting entrance bays: ring edge, half-width of the arch


def mitred(chain, closed=False):
    """(wall, e0, e1): how far a profile grows at each end per metre of projection. Outside corners positive."""
    def e(a, b): return math.tan(math.atan2(a.u[2] * b.u[0] - a.u[0] * b.u[2], a.u @ b.u) / 2)
    n = len(chain); J = [e(chain[i - 1], chain[i]) if i or closed else 0.0 for i in range(n)]
    return [(w, J[i], J[(i + 1) % n] if i + 1 < n or closed else 0.0) for i, w in enumerate(chain)]


# ------------------------------------------------------------------------------------------------ markers
MARK = []


def mark(kind, pos, R=None, scale=(1, 1, 1)):
    MARK.append((f"{kind}_{len(MARK):03d}", tuple(map(float, pos)), np.eye(3) if R is None else np.array(R, float), tuple(map(float, scale))))


def solid(w, u0, u1, v0, v1, d0, d1, kind="BOX"):
    mark(kind, w.p((u0 + u1) / 2, (v0 + v1) / 2, (d0 + d1) / 2), np.c_[w.u, UP, w.n], (u1 - u0, v1 - v0, d1 - d0))


def tilted(A, B, side, width, t=.30):
    """FLOOR slab whose top runs from A to B."""
    f = unit(B - A); s = unit(side); up = np.cross(f, s); s, up = (s, up) if up[1] > 0 else (-s, -up)
    mark("FLOOR", (A + B) / 2 - up * t / 2, np.c_[s, up, np.cross(s, up)], (width, t, np.linalg.norm(B - A)))


FRAME = np.c_[U3, UP, S3]
slab = lambda a0, a1, b0, b1, top, t=.30: mark("FLOOR", at((a0 + a1) / 2, (b0 + b1) / 2, top - t / 2), FRAME, (a1 - a0, t, b1 - b0))

# ------------------------------------------------------------------------------------------------ rooms behind the glass
ROOMS = []                                              # plan rectangles already taken, so corner rooms never run into each other


def room_depth(w, a, b, level, want):
    """Deepest room behind wall span a..b that stays clear of every room already built on that level."""
    def corners(d): return np.array([w.xz(a, -.3), w.xz(b, -.3), w.xz(b, -d), w.xz(a, -d)])
    def hit(P, Q):
        for S_ in (P, Q):
            for i in range(4):
                e = S_[(i + 1) % 4] - S_[i]; n = np.array([-e[1], e[0]]) / np.hypot(*e); p, q = P @ n, Q @ n
                if p.max() <= q.min() + .02 or q.max() <= p.min() + .02: return False
        return True
    d = want
    while d > 1.0 and any(l == level and hit(corners(d), Q) for l, Q in ROOMS): d -= .1
    assert d > 1.0, f"no space for a room behind {w.xz((a + b) / 2)}"
    ROOMS.append((level, corners(d))); return d


def room(w, h, floor, level, pic, k, want=3.3, lamps=True):
    """Lit room: picture wall, floor, ceiling with light panels, side walls, a real bookcase and a globe lamp."""
    global OBJ
    keep, OBJ = OBJ, "LHS_Interior"
    a, b, top = h[0] - .42, h[1] + .42, h[3] + .30; D = room_depth(w, a, b, level, want); z0, z = -.30, -D
    _, (_, _, RW, RH) = REGIONS[pic]; f = min(1.0, (b - a) / (top - floor) * RH / RW); t = (1 - f) * ((k * .37) % 1)
    S(pic, w.r(a, b, floor, top, z), sub=(t, 0, t + f, 1))
    q = lambda v: [w.p(a, v, z0), w.p(b, v, z0), w.p(b, v, z), w.p(a, v, z)]
    T("FLOOR", q(floor), WHITE, UP, w.u); T("CEIL", q(top), WHITE, -UP, w.u)
    for u, o in ((a, w.u), (b, -w.u)): T("PLASTER", [w.p(u, floor, z0), w.p(u, floor, z), w.p(u, top, z), w.p(u, top, z0)], WHITE, o)
    for x in ((.28, .72) if b - a > 4.6 else (.5,)):
        m = a + (b - a) * x; E("white", [w.p(m - .6, top - .012, z * .35), w.p(m + .6, top - .012, z * .35), w.p(m + .6, top - .012, z * .75), w.p(m - .6, top - .012, z * .75)], -UP)
        if lamps and x < .6: c = w.p((a + b) / 2, top - .62, max(z * .5, -1.3)); tube("PAINT", c + UP * .15, c + UP * .62, .015, .015, 3, BRONZE); tube(None, c - UP * .15, c, .07, .17, 5, sw="warm"); tube(None, c, c + UP * .15, .17, .07, 5, sw="warm")
    if D > 1.9 and pic.startswith("CLASS"):             # low bookcase under the chalkboard
        u = a + .25 + (k % 3) * .5; S("BOOKS", w.r(u, u + 2.1, floor + .05, floor + 1.25, z + .36), sub=(.1 * (k % 4), 0, .1 * (k % 4) + .33, 1)); T("WOOD", [w.p(u, floor + 1.25, z + .36), w.p(u + 2.1, floor + 1.25, z + .36), w.p(u + 2.1, floor + 1.25, z), w.p(u, floor + 1.25, z)], OAK, UP, w.u)
    OBJ = keep


# ------------------------------------------------------------------------------------------------ windows
def sash_window(w, h, n, d=-.24, stone=False, frost=False):
    """n tall lights: frame, mullions, transom, meeting rail, glazing bars, glass."""
    u0, u1, v0, v1 = h; H = v1 - v0; st = (u1 - u0) / n; tr, me_ = v0 + H * .68, v0 + H * .34
    nm, c = ("CAST", WHITE) if stone else ("PAINT", SASH)
    for i in range(n + 1):
        u, r = u0 + i * st, .085 if stone else .055; lo, hi, e = max(u0, u - r), min(u1, u + r), d + (.14 if stone else .09); w.q(nm, lo, hi, v0, v1, e, c)
        for x, o in ((lo, -w.u), (hi, w.u)):            # the outer cheeks are against the brick
            if u0 < x < u1: T(nm, [w.p(x, v0, d), w.p(x, v0, e), w.p(x, v1, e), w.p(x, v1, d)], mul(c, .94), o)
    for lo, hi, dd in ((v0, v0 + .09, .07), (me_ - .025, me_ + .025, .05), (tr - .05, tr + .05, .07), (v1 - .08, v1, .07)): w.b("PAINT", u0, u1, lo, hi, d, d + dd, SASH, ends=False, top=lo < v1 - .1, bottom=lo > v0)
    for i in range(n): w.q("PAINT", u0 + (i + .5) * st - .013, u0 + (i + .5) * st + .013, v0 + .09, v1 - .08, d + .015, SASH)
    for v in ((v0 + me_) / 2 + .04, (me_ + tr) / 2, (tr + v1) / 2 - .02): w.q("PAINT", u0, u1, v - .013, v + .013, d + .018, SASH)
    glass(w.r(u0, u1, v0, v1, d), w.n, "LH_GlassFrost" if frost else "LH_GlassClear")


def surround(w, h, plain=False):
    """Stone sill and, over the head, a hood mould with dropped ends (Gothic) or a soldier course and keystone."""
    u0, u1, v0, v1 = h; w.reveal("BRICK", h, .24, sill=False)
    w.b("CAST", u0 - .12, u1 + .12, v0 - .20, v0, -.24, .10, bottom=True)
    if plain: w.b("SOLDIER", u0 - .15, u1 + .15, v1, v1 + .24, 0, .014, ends=False, top=False); return
    if BRIEF_GOTHIC:
        w.b("CAST", u0 - .20, u1 + .20, v1 + .02, v1 + .18, 0, .11, bottom=True)
        for a, b in ((u0 - .20, u0 - .06), (u1 + .06, u1 + .20)): w.b("CAST", a, b, v1 - .34, v1 + .02, 0, .11, mul(WHITE, .97), top=False, bottom=True)
    else:
        w.b("SOLDIER", u0 - .15, u1 + .15, v1, v1 + .24, 0, .014, ends=False, top=False); c = (u0 + u1) / 2; w.b("CAST", c - .13, c + .13, v1 - .01, v1 + .30, 0, .07, bottom=True)


def slope(w, name, u0, u1, v0, v1, d0, d1, col=WHITE):
    """Weathered stone: leans from d0 at v0 back to d1 at v1, with its two side triangles."""
    T(name, [w.p(u0, v0, d0), w.p(u1, v0, d0), w.p(u1, v1, d1), w.p(u0, v1, d1)], col, w.n + UP * .5, w.u)
    for u, o in ((u0, -w.u), (u1, w.u)): T(name, [w.p(u, v0, d0), w.p(u, v0, d1), w.p(u, v1, d1)], mul(col, .94), o)


BUTTRESSES = []


def buttress(w, u, wd=.58):
    """Brick buttress in two stages with stone weatherings; a flat pilaster when the Gothic switch is off."""
    a, b = u - wd / 2, u + wd / 2; g = min(dem(*w.xz(u, 0)), dem(*w.xz(u, .5))) - .45; p0, p1 = (.42, .22) if BRIEF_GOTHIC else (.12, .12); top = Y_STR - .46
    w.b("PLINTH", a - .05, b + .05, g, Y_BASE, 0, p0 + .05, top=False); w.b("CAST", a - .05, b + .05, Y_BASE, Y_BASE + .25, 0, p0 + .09)
    if BRIEF_GOTHIC:
        w.b("BRICK", a, b, Y_BASE + .25, F2 - .15, 0, p0, top=False); w.b("CAST", a - .04, b + .04, F2 - .15, F2 - .03, 0, p0 + .05, top=False, bottom=True); slope(w, "CAST", a - .04, b + .04, F2 - .03, F2 + .42, p0 + .05, p1)
        w.b("BRICK", a, b, F2 + .2, top, 0, p1, top=False); w.b("CAST", a - .04, b + .04, top, top + .10, 0, p1 + .05, top=False, bottom=True); slope(w, "CAST", a - .04, b + .04, top + .10, Y_STR, p1 + .05, 0)
    else:
        w.b("BRICK", a, b, Y_BASE + .25, top, 0, p1, top=False); w.b("CAST", a - .05, b + .05, top, top + .30, 0, p1 + .05, bottom=True)
    BUTTRESSES.append((w, a, b, g, p0))


# ------------------------------------------------------------------------------------------------ arches
def arc_pts(half, rise, n=10):
    """Two-centred arch from springing to springing as (u, v) about its centre; rise == half is a semicircle."""
    R = (rise * rise + half * half) / (2 * half); xs = [-half * math.cos(math.pi * i / n) for i in range(n + 1)]
    return [(x, math.sqrt(max(0.0, R * R - (abs(x) + R - half) ** 2))) for x in xs]


def arch_face(w, name, c, half, vs, rise, u0, u1, v0, v1, d, n=10, col=WHITE):
    """Flat stone front with an arched hole: two piers and the spandrel strips."""
    if u0 < c - half - .01: w.q(name, u0, c - half, v0, v1, d, col); w.q(name, c + half, u1, v0, v1, d, col)
    P = arc_pts(half, rise, n)
    for (a, e), (b, f) in zip(P, P[1:]): T(name, [w.p(c + a, vs + e, d), w.p(c + b, vs + f, d), w.p(c + b, v1, d), w.p(c + a, v1, d)], col, w.n)


def arch_orders(w, name, c, half, vs, rise, v0, prof, n=10):
    """Mouldings round the arch: prof lists (set-in, depth), outermost first, jambs included."""
    def line(o, d): return [w.p(c - half + o, v0, d), *(w.p(c + a, vs + e, d) for a, e in arc_pts(half - o, rise - o, n)), w.p(c + half - o, v0, d)]
    for k, ((o0, d0), (o1, d1)) in enumerate(zip(prof, prof[1:])):
        A, B = line(o0, d0), line(o1, d1)
        for i in range(len(A) - 1):
            m = (A[i] + A[i + 1] + B[i] + B[i + 1]) / 4; T(name, [A[i], A[i + 1], B[i + 1], B[i]], mul(WHITE, 1 - .07 * (k % 2)), (w.p(c, vs, 0) - m) * (1, 1, 1) + w.n * .8 * (d0 - d1 + .1), w.n if abs(o1 - o0) < 1e-6 else None)


STEPS = []                                              # (wall, centre, width, landing depth, risers, riser height, toe level)
LANDING, TREAD, VEST = 1.50, .30, 1.70


def portal(w, half):
    """Entrance bay: arched stone portal, vestibule with lit doors, steps, traceried window, battlements."""
    global OBJ
    OBJ = "LHS_Building"
    main = half > 1; c = w.L / 2; rise = half * 1.28 if BRIEF_GOTHIC else half; vs = F + (2.02 if main else 2.10); apex = vs + rise; pw = half + (.72 if main else .58); top = F + (4.42 if main else 3.98); d = .30
    wh, n2 = (1.90, 4) if main else (1.18, 3); h2 = (c - wh, c + wh, SILL2, HEAD2); hole = (c - half - .05, c + half + .05, F, apex + .05)
    w.skin("BRICK", 0, w.L, Y_BASE, Y_TOP - .08, [hole, h2])
    arch_face(w, "STONE", c, half, vs, rise, c - pw, c + pw, F - .02, top, d)
    for u, o in ((c - pw, -w.u), (c + pw, w.u)): T("STONE", [w.p(u, F - .02, 0), w.p(u, F - .02, d), w.p(u, top, d), w.p(u, top, 0)], mul(WHITE, .94), o)
    w.b("CAST", c - pw - .06, c + pw + .06, top, top + .12, 0, d + .07, top=False, bottom=True); slope(w, "CAST", c - pw - .06, c + pw + .06, top + .12, top + .36, d + .07, 0)
    arch_orders(w, "STONE", c, half, vs, rise, F, [(0, d), (.09, d - .10), (.09, .06), (.20, -.05), (.20, -.45)])
    nw = 2 * pw - .24; nh = nw * 192 / 2048; S("NAME", w.r(c - nw / 2, c + nw / 2, (apex + top - nh) / 2 + .03, (apex + top + nh) / 2 + .03, d + .006))
    # vestibule
    a, b, ce = c - half - .10, c + half + .10, apex + .10; z0, z1 = -.45, -VEST
    T("CONC", [w.p(a, F, d), w.p(b, F, d), w.p(b, F, z1), w.p(a, F, z1)], WHITE, UP, w.u); T("WOOD", [w.p(a, ce, z0), w.p(b, ce, z0), w.p(b, ce, z1), w.p(a, ce, z1)], OAK, -UP, w.u)
    for u, o in ((a, w.u), (b, -w.u)): T("STONE", [w.p(u, F, z0), w.p(u, F, z1), w.p(u, ce, z1), w.p(u, ce, z0)], mul(WHITE, .9), o)
    dw = min(half + .02, 1.05); dt = F + 2.20; w.q("STONE", a, b, F, ce, z1, mul(WHITE, .86))
    for s in (-1, 1):
        u0, u1 = sorted((c, c + s * dw)); S("DOOR", w.r(u0 + .03, u1 - .03, F + .02, dt, z1 + .05), sub=(0, 0, 1, 1) if s < 0 else (1, 0, 0, 1)); w.b("WOOD", *sorted((c + s * dw, c + s * (dw + .09))), F, ce - .05, z1, z1 + .12, OAK, top=False)
        m = c + s * .12; w.b("METAL", m - .015, m + .015, F + .95, F + 1.35, z1 + .05, z1 + .11, BRONZE, bottom=True)
    w.b("WOOD", c - .03, c + .03, F, dt, z1, z1 + .09, OAK, top=False); w.b("WOOD", c - dw, c + dw, dt, dt + .12, z1, z1 + .12, OAK, ends=False, bottom=True); S("LEADED", w.r(c - dw, c + dw, dt + .12, ce - .06, z1 + .04))
    p = w.p(c, ce - .62, -.95); tube("STEEL", p + UP * .16, p + UP * .62, .015, .015, 3, BLACK); tube(None, p - UP * .16, p + UP * .16, .13, .16, 4, sw="warm"); tube("STEEL", p + UP * .16, p + UP * .30, .19, 0, 4, BLACK)
    # window over the door, its lights headed with tracery
    surround(w, h2); sash_window(w, h2, n2, stone=True); st = 2 * wh / n2; hl = st / 2 - .07; rl = hl * 1.28 if BRIEF_GOTHIC else hl
    for i in range(n2): tracery(w, h2[0] + (i + .5) * st, hl, rl)
    room(w, h2, F2, 2, "LOBBY", 1, 2.6 if main else 1.8)
    for u in (.33, w.L - .33): buttress(w, u, .56)
    # parapet: shield between battlements
    S("SHIELD", w.r(c - .34, c + .34, Y_COR + .34, Y_COR + .34 + .68 * 448 / 384, .055)); w.b("CAST", c - .38, c + .38, Y_COR + .31, Y_COR + 1.16, 0, .05, bottom=True)
    if main: S("NAME", w.r(c - 2.35, c + 2.35, Y_STR + .22, Y_STR + .22 + 4.7 * 192 / 2048, .045)); w.b("CAST", c - 2.42, c + 2.42, Y_STR + .17, Y_COR - .05, 0, .04, bottom=True)
    if BRIEF_GOTHIC:
        m = 2 * round(w.L / 1.9) + 1; pitch = w.L / m                                    # merlon, gap, ... , merlon
        for i in range(0, m, 2): a, b = i * pitch, (i + 1) * pitch; w.b("BRICK", a, b, Y_TOP, Y_MERLON - .11, -.30, .04, top=False); w.q("BRICK", a, b, Y_TOP, Y_MERLON - .11, -.30, back=True); w.b("CAST", a - .03, b + .03, Y_MERLON - .11, Y_MERLON, -.34, .09); w.q("CAST", a - .03, b + .03, Y_MERLON - .11, Y_MERLON, -.34, back=True)
    steps(w, c, half + (.75 if main else .62))


def tracery(w, c, half, rise):
    """Arched head of one light, in the plane of the stone mullions."""
    P = arc_pts(half, rise, 6); vs = HEAD2 - rise - .05
    for (a, e), (b, f) in zip(P, P[1:]): T("CAST", [w.p(c + a, vs + e, -.125), w.p(c + b, vs + f, -.125), w.p(c + b, HEAD2, -.125), w.p(c + a, HEAD2, -.125)], WHITE, w.n)


def steps(w, c, hw):
    """Landing and flight down to the real grade between stone cheek walls, a middle handrail, two lamps."""
    global OBJ
    OBJ = "LHS_Site"
    n = 3
    for _ in range(6): g = dem(*w.xz(c, LANDING + n * TREAD)) + .03; n = max(2, math.ceil((F - g) / .168))
    h = (F - g) / n; toe = LANDING + (n - 1) * TREAD; a, b = c - hw, c + hw
    T("CONC", [w.p(a, F, .30), w.p(b, F, .30), w.p(b, F, LANDING), w.p(a, F, LANDING)], WHITE, UP, w.u)
    for k in range(n):
        y, d = F - k * h, LANDING + k * TREAD; w.q("CAST", a, b, y - h - (.25 if k == n - 1 else 0), y, d, mul(WHITE, .86))
        if k < n - 1: T("CAST", [w.p(a, y - h, d), w.p(b, y - h, d), w.p(b, y - h, d + TREAD), w.p(a, y - h, d + TREAD)], WHITE, UP, w.u)
    lo, t1, t2, e = min(g, dem(*w.xz(a, toe)), dem(*w.xz(b, toe))) - .45, F + .42, g + .50, toe + .12
    for u0, u1 in ((a - .36, a), (b, b + .36)):
        for u, o in ((u0, -w.u), (u1, w.u)):
            P = lambda d, v: w.p(u, v, d)
            T("STONE", [P(0, lo), P(LANDING, lo), P(LANDING, t1), P(0, t1)], WHITE, o); T("STONE", [P(LANDING, lo), P(e, lo), P(e, t2), P(LANDING, t1)], WHITE, o)
        Q = lambda d, v: [w.p(u0, v, d), w.p(u1, v, d)]
        for (d0, v0), (d1, v1) in (((0, t1), (LANDING, t1)), ((LANDING, t1), (e, t2)), ((e, t2), (e + .001, lo))): A, B = Q(d0, v0), Q(d1, v1); T("CAST", [A[0], A[1], B[1], B[0]], WHITE, w.n + UP, w.u)
        m = (u0 + u1) / 2; p = w.p(m, t1, LANDING - .25)
        if w is W[37]: tube("STEEL", p, p + UP * .62, .05, .035, 5, BLACK); q = p + UP * .80; tube(None, q - UP * .18, q, .07, .16, 6, sw="warm"); tube(None, q, q + UP * .15, .16, .05, 6, sw="warm"); tube("STEEL", q + UP * .14, q + UP * .24, .10, 0, 6, BLACK)
        solid(w, u0, u1, lo, t1, 0, LANDING); solid(w, u0, u1, lo, (t1 + t2) / 2, LANDING, e)
    r0, r1 = w.p(c, F + .92, LANDING - .9), w.p(c, F + .92, LANDING); r2 = w.p(c, g + .92 + h, toe)
    for p, q in ((r0, r1), (r1, r2)): tube("METAL", p, q, .024, .024, 5, GALV)
    for p, y in ((r0, F), (r1, F), (r2, g)): tube("METAL", V(p[0], y, p[2]), p, .022, .022, 5, GALV)
    STEPS.append((w, c, hw, n, h, g))


# ------------------------------------------------------------------------------------------------ the school
def bays(w, n, wd, lights, levels=(1, 2), v=None, first=0, plain=False, m0=0.0, m1=0.0, butts=True, deep=3.3):
    """n equal window bays along a wall; returns the openings and builds everything in and behind them."""
    p = (w.L - m0 - m1) / n; H = []
    for i in range(n):
        for l in levels:
            lo, hi = v or ((SILL1, HEAD1) if l == 1 else (SILL2, HEAD2)); c = m0 + (i + .5) * p; h = (c - wd / 2, c + wd / 2, lo, hi); H.append(h); k = first + i * 2 + l
            surround(w, h, plain); sash_window(w, h, lights); room(w, h, F if l == 1 else F2, l, f"CLASS{k % 4}", k, deep, lamps=wd > 4)
            if k % 2: S(f"ART{k // 2 % 2}", w.r(h[0] + .12, h[0] + .12 + 1.6, lo + .10, lo + .70, -.275))             # children's work taped inside the glass
        if i and butts: buttress(w, m0 + i * p)
    return H


def door(w, h, region="SDOOR", leaves=2):
    """Steel doors in a shallow reveal under a flat canopy."""
    u0, u1, v0, v1 = h; w.reveal("BRICK", h, .16); st = (u1 - u0) / leaves
    for i in range(leaves): S(region, w.r(u0 + i * st + .02, u0 + (i + 1) * st - .02, v0, v1, -.15))
    w.b("STEEL", u0 - .25, u1 + .25, v1 + .15, v1 + .30, 0, 1.0, STEEL, bottom=True)
    g = min(dem(*w.xz(u, d)) for u in (u0, u1) for d in (0, 1.7)); n = max(1, math.ceil((v0 - g - .02) / .18)); h_ = (v0 - g) / n       # concrete stoop down to grade
    for k in range(n): w.b("PLINTH", u0 - .2, u1 + .2, g - .3, v0 - k * h_, 1.2 + (k - 1) * .30 if k else 0, 1.2 + k * .30)
    solid(w, u0 - .2, u1 + .2, g - .3, v0, -.15, 1.2, "FLOOR")
    if n > 1: tilted(w.p((u0 + u1) / 2, v0, 1.2), w.p((u0 + u1) / 2, g, 1.2 + n * .30), w.u, u1 - u0 + .4)


def build_school():
    global OBJ
    OBJ = "LHS_Building"
    top = Y_TOP - .08
    for i, half in PORTALS: portal(W[i], half)
    OBJ = "LHS_Building"
    # edge, bays, opening width, lights, clear wall before and after, room depth: one side of each corner stays shallow and the other keeps clear of it
    for k, (i, n, wd, lights, m0, m1, deep) in enumerate(((28, 4, 5.2, 5, 0, 0, 3.3), (6, 5, 5.2, 5, 0, 0, 3.3), (35, 1, 5.2, 5, 0, 0, 3.3), (39, 1, 4.4, 4, 0, 0, 3.3), (32, 1, 4.4, 4, 0, 0, 1.95), (24, 1, 4.4, 4, 0, 0, 1.95),
                                                          (33, 2, 3.3, 3, 2, 0, 3.3), (10, 2, 3.3, 3, 0, 0, 1.95), (23, 2, 3.3, 3, 0, 2, 3.3))):
        W[i].skin("BRICK", 0, W[i].L, Y_BASE, top, bays(W[i], n, wd, lights, first=k, m0=m0, m1=m1, deep=deep))
    W_M.skin("BRICK", 0, W_M.L, Y_BASE, top, bays(W_M, 2, 5.2, 5, first=3, m0=2.0)); W_U.skin("BRICK", 0, W_U.L, Y_AROOF - .05, top, bays(W_U, 2, 5.2, 5, (2,), first=1, m1=1.6, butts=False))
    done = {28, 6, 35, 39, 32, 24, 33, 10, 23, *(p[0] for p in PORTALS)}
    for i in (*range(3, 11), *range(23, 40)):
        if i not in done: W[i].q("BRICK", 0, W[i].L, Y_BASE, top)
    for w, lo in zip(IN, (Y_COURT, Y_MID, Y_COURT)): w.q("BRICK", 0, w.L, lo - .05, top, col=mul(WHITE, .9))
    # --- annex: one storey, plain heads, its own door on the south side
    w = W[0]; w.skin("BRICK", 0, w.L, Y_BASE, Y_ATOP - .08, bays(w, 4, 5.2, 5, (1,), (SILL1, F + 3.15), 1, True, .8, .8, False, 2.9)); w = W[1]; w.skin("BRICK", 0, w.L, Y_BASE, Y_ATOP - .08, bays(w, 2, 3.3, 3, (1,), (SILL1, F + 3.15), 2, True, 3.0, 3.0, False))
    w = W[2]; e = (w.L - 4.6, w.L - 2.6, Y_DOOR, F + 2.05); sub = Wall(w.xz(0), w.xz(w.L - 5.4)); H = bays(sub, 3, 5.2, 5, (1,), (SILL1, F + 3.15), 0, True, .6, .6, False, 2.9); w.skin("BRICK", 0, w.L, Y_BASE, Y_ATOP - .08, [*H, e]); door(w, e)
    # --- service block: boiler-room louvre, doors, one lit window
    top = Y_STOP - .08
    for i in (13, 14, 16, 17, 18): W[i].q("BRICK", 0, W[i].L, Y_BASE, top)
    e = (1.4, 3.4, Y_DOOR, F + 2.05); W[12].skin("BRICK", 0, W[12].L, Y_BASE, top, [e]); door(W[12], e); e = (1.2, 3.0, Y_DOOR, F + 2.05); W[20].skin("BRICK", 0, W[20].L, Y_BASE, top, [e]); door(W[20], e)
    e = (1.5, 4.7, Y_DOOR, F + 2.5); W[15].skin("BRICK", 0, W[15].L, Y_BASE, top, [e]); W[15].reveal("BRICK", e, .16); W[15].q("LOUVER", *e, -.15, GREYST); W[15].b("SOLDIER", e[0] - .15, e[1] + .15, e[3], e[3] + .24, 0, .014, ends=False, top=False)
    W[19].skin("BRICK", 0, W[19].L, Y_BASE, top, bays(W[19], 1, 3.3, 3, (1,), (SILL1, F + 3.05), 2, True))
    # --- gym gables on the east wall
    w = W_E; u0 = W_M.L; holes = []
    for k, (bn, bs) in enumerate(GYMS):
        c = E_U((bn + bs) / 2); h = (c - 1.65, c + 1.65, 66.95, 69.05); holes.append(h); surround(w, h); sash_window(w, h, 3, frost=True); room(w, h, 66.3, 3, "GYM", k, 3.0, lamps=False)
        a, b, r = E_U(bs) - .25, E_U(bn) + .25, Y_RIDGE + .22; T("BRICK", [w.p(a, Y_EAVE, 0), w.p(b, Y_EAVE, 0), w.p(b, Y_EAVE + .25, 0), w.p(c, r, 0), w.p(a, Y_EAVE + .25, 0)], WHITE, w.n)
        S("VENT", w.r(c - .32, c + .32, 70.25, 70.89, .02))
        for p, q in (((a, Y_EAVE + .25), (c, r)), ((c, r), (b, Y_EAVE + .25))):           # raking coping
            A = lambda d, dv: [w.p(p[0], p[1] + dv, d), w.p(q[0], q[1] + dv, d)]
            for X, Y, o in ((A(.08, 0), A(.08, .12), w.n), (A(.08, .12), A(-.34, .12), UP), (A(-.34, .12), A(-.34, -.15), -w.n), (A(0, 0), A(.08, 0), -UP)): T("CAST", [X[0], X[1], Y[1], Y[0]], MEMBRANE, o, w.u)
    w.skin("BRICK", u0, w.L, Y_BASE, Y_EAVE, holes)
    for a, b in ((u0, E_U(GYMS[0][1]) - .25), (E_U(GYMS[0][0]) + .25, E_U(GYMS[1][1]) - .25), (E_U(GYMS[1][0]) + .25, w.L)): w.b("CAST", a, b, Y_EAVE, Y_EAVE + .12, -.34, .08, MEMBRANE, ends=False, bottom=True)
    W[22].q("BRICK", 0, W[22].L, Y_BASE, Y_EAVE); W[22].b("CAST", 0, W[22].L, Y_EAVE, Y_EAVE + .12, -.34, .08, MEMBRANE, ends=False, bottom=True)
    # --- stone courses, cornice and coping carried round every corner
    water, string, cornice = [(0, Y_BASE), (.10, Y_BASE), (.10, Y_BASE + .15), (.0, Y_BASE + .25)], [(0, Y_STR), (.09, Y_STR), (.09, Y_STR + .10), (0, Y_STR + .17)], [(0, Y_COR), (.17, Y_COR + .10), (.17, Y_COR + .20), (0, Y_COR + .30)]
    for w, e0, e1 in mitred(LOWER): w.run("CAST", water, e0, e1)
    for prof in (string, cornice):
        for w, e0, e1 in mitred(UPPER): w.run("CAST", prof, e0, e1)
    cap = lambda t: [(0, t - .08), (.09, t - .08), (.09, t), (-.34, t + .005)]
    for chain, closed, t, r in ((LOOP, True, Y_TOP, Y_ROOF), (W[0:3], False, Y_ATOP, Y_AROOF), (W[12:21], False, Y_STOP, Y_SROOF)):
        for w, e0, e1 in mitred(chain, closed): w.run("CAST", cap(t), e0, e1, MEMBRANE); w.run("CAST", [(-.34, t + .005), (-.34, r - .03)], e0, e1, mul(MEMBRANE, .9))
    for w, e0, e1 in mitred(W[11:22])[1:]: w.run("CAST", water, e0, e1)
    W_E.b("CAST", W_M.L, W[11].L, Y_BASE, Y_BASE + .2, 0, .10, ends=False)
    # --- buried foundation round all forty edges
    for w, e0, e1 in mitred(W, True): w.run("PLINTH", [(.03, Y_SKIRT), (.03, Y_BASE + .01)], e0, e1)
    # --- leaders with cast heads, date stone, street number
    for i, u in ((28, W[28].L - .30), (28, .30), (6, .30), (6, W[6].L - .30), (33, .35), (23, W[23].L - .35), (35, W[35].L - .25)):
        w = W[i]; g = dem(*w.xz(u)); tube("METAL", w.p(u, g - .05, .17), w.p(u, Y_STR - .55, .17), .055, .055, 5, COPPER); w.b("METAL", u - .15, u + .15, Y_STR - .55, Y_STR - .20, .02, .30, COPPER, bottom=True)
    w = W[35]; S("DATE", w.r(w.L - 1.75, w.L - .65, F + .32, F + .32 + 1.1 * 160 / 416, .035)); w.b("CAST", w.L - 1.80, w.L - .60, F + .27, F + .79, 0, .03, bottom=True)
    w = W[37]; S("NUMBER", w.r(w.L - 1.36 + .28, w.L - .66, F + 2.55, F + 2.55 + .42 * 160 / 416, .02))


# ------------------------------------------------------------------------------------------------ roofs
MAIN_ROOF = ((.1, A_W, -38.4, -.95), (-.55, .1, -29.25, -23.05), (.1, 4.68, -.95, -.05), (2.15, 52.4, -49.1, -38.4), (9.1, 45.4, -49.6, -49.1), (9.1, 13.45, -50.4, -49.6), (40.55, 45.35, -50.65, -49.6),
             (A_W, 54.5, B_S, -.95), (40.15, 44.6, -.95, 0.0), (44.6, 54.5, -.95, 3.15))
MID_ROOF = ((A_W, A_G, B_N, B_S),)
COURT_ROOF = ((A_G, 54.4, B_N, GYMS[1][0] + .1), (A_G, 54.4, GYMS[1][1] - .1, GYMS[0][0] + .1), (A_G, 54.4, GYMS[0][1] - .1, B_S))
SERVICE_ROOF = ((54.7, 60.55, -31.7, -19.6), (60.55, 63.5, -31.7, -16.8), (63.5, 65.65, -23.05, -16.8), (63.5, 64.7, -24.9, -23.05))
ANNEX_ROOF = ((-29.7, .05, -15.7, -1.1),)
# Solar rows read off the ortho: west and east end of each run, and the row lines
PV_RUNS = ([((4.6, 14.3), b) for b in (-45.3, -43.4, -41.5, -39.6)] + [((8.0, 28.0), -47.3)] + [((14.9, 27.0), b) for b in (-45.3, -43.4, -41.5, -39.6)] + [((30.3, 44.6), -47.3)] + [((30.3, 41.0), b) for b in (-45.3, -43.4, -41.5, -39.6)]
           + [((42.6, 51.4), b) for b in (-46.3, -44.4, -42.5, -40.6)] + [((8.8, 19.8), b) for b in (-10.9, -9.0, -7.1, -5.2, -3.3)] + [((22.4, 31.6), b) for b in (-10.9, -9.0, -7.1, -5.2, -3.3)] + [((34.6, 42.6), b) for b in (-10.9, -9.0, -7.1, -5.2)]
           + [((1.0, 10.2), -36.9)] + [((1.0, 6.2), b) for b in (-35.0, -33.1, -31.2, -29.3, -27.4, -25.5)] + [((1.0, 8.2), -23.6), ((1.0, 10.0), -21.7), ((1.0, 11.4), -19.8)] + [((1.0, 4.8), b) for b in (-17.9, -16.0, -14.1, -12.2)] + [((1.0, 7.0), b) for b in (-10.3, -8.4, -6.5)])


def roof_rect(nm, r, y, col=WHITE): a0, a1, b0, b1 = r; T(nm, [at(a0, b1, y), at(a1, b1, y), at(a1, b0, y), at(a0, b0, y)], col, UP, U3)


def unit_box(a, b, y, sx, sy, sz, fans=1, vent=True):
    """Packaged plant on a curb: casing, grille, fan rings."""
    box("PAINT", at(a, b, y + .09), (sx + .12, .18, sz + .12), GREYST, YAW, skip="b"); box("METAL", at(a, b, y + .18 + sy / 2), (sx, sy, sz), OFFWHITE, YAW); q = Wall(xz(a - sx / 2, b + sz / 2), xz(a + sx / 2, b + sz / 2))
    if vent: S("VENT", q.r(.08, sx - .08, y + .28, y + .08 + sy, .006))
    for i in range(fans): c = at(a, b + (i + .5 - fans / 2) * sz / fans, y + .18 + sy); tube("METAL", c, c + UP * .10, .34, .34, 8, GREYST); E("black", [c + V(.33 * math.cos(t), .08, .33 * math.sin(t)) for t in np.arange(8) * math.pi / 4], UP)
    mark("PROP", at(a, b, y + (sy + .18) / 2), FRAME, (sx, sy + .18, sz))


def vent_cap(a, b, y, r=.17):
    c = at(a, b, y); tube("METAL", c, c + UP * .42, r, r, 6, GALV); tube("METAL", c + UP * .40, c + UP * .60, r * 2, r * .6, 6, GALV, True)


def build_roof():
    global OBJ
    OBJ = "LHS_Roof"
    for R, y in ((MAIN_ROOF, Y_ROOF), (MID_ROOF, Y_MID), (COURT_ROOF, Y_COURT), (SERVICE_ROOF, Y_SROOF), (ANNEX_ROOF, Y_AROOF)):
        for r in R: roof_rect("ROOF", r, y); slab(*r, y)
    w = Wall(xz(A_G, B_S), xz(A_G, B_N)); w.q("PAINT", 0, w.L, Y_COURT - .02, Y_MID, col=MEMBRANE)
    for bn, bs in GYMS:                                 # standing-seam gym roofs
        m = (bn + bs) / 2
        for b, o in ((bs, 1), (bn, -1)): T("DECK", [at(A_G, b, Y_EAVE), at(54.3, b, Y_EAVE), at(54.3, m, Y_RIDGE), at(A_G, m, Y_RIDGE)], MEMBRANE, UP + S3 * o * .2, U3); T("PAINT", [at(A_G, b, Y_COURT - .02), at(54.3, b, Y_COURT - .02), at(54.3, b, Y_EAVE), at(A_G, b, Y_EAVE)], MEMBRANE, S3 * o); tilted(at(37.5, b, Y_EAVE), at(37.5, m, Y_RIDGE), U3, 33.4)
        T("PAINT", [at(A_G, bn, Y_EAVE), at(A_G, bs, Y_EAVE), at(A_G, m, Y_RIDGE)], MEMBRANE, -U3); box("METAL", at(37.5, m, Y_RIDGE + .015), (33.4, .05, .36), MEMBRANE, YAW, skip="be")
    for (a0, a1), b in PV_RUNS:                         # tilted rows: glass face, closed back and ends
        lo, hi, s = Y_ROOF + .10, Y_ROOF + .34, .78; A, B, C, D = at(a0, b + s, lo), at(a1, b + s, lo), at(a1, b - s, hi), at(a0, b - s, hi); T("PV", [A, B, C, D], WHITE, UP, U3)
        g = lambda p: V(p[0], Y_ROOF, p[2]); T("STEEL", [D, C, g(C), g(D)], GALV, -S3)
        for p, q, o in ((D, A, -U3), (B, C, U3)): T("STEEL", [p, q, g(q), g(p)], GALV, o)
    # plant, in the places the ortho shows it
    unit_box(9.3, -27.0, Y_ROOF, 1.5, .95, 3.0, 2); unit_box(11.6, -31.0, Y_ROOF, 1.3, .9, 1.7); unit_box(28.6, -43.6, Y_ROOF, 1.3, .7, 1.3); unit_box(21.0, -2.0, Y_ROOF, 2.1, .55, .9, 0); unit_box(23.4, -25.5, Y_COURT, 2.3, 1.5, 2.6, 2); unit_box(62.0, -21.5, Y_SROOF, 1.9, .9, 1.4)
    for a, b in ((50.6, -25.1), (50.6, -23.1)): tube("METAL", at(a - 2.2, b, Y_COURT + 1.75), at(a + 2.2, b, Y_COURT + 1.75), .42, .42, 8, GALV, True, None, True)
    for s in (-1, 1): box("STEEL", at(50.6 + s * 1.7, -24.1, Y_COURT + .68), (.12, 1.4, 2.6), STEEL, YAW)
    for a in (8.3, 9.0, 10.0): tube("METAL", at(a + 2.4, -28.6, Y_ROOF + .22), at(a + 2.4, -18.6, Y_ROOF + .22), .05, .05, 5, GALV)
    for a, b, y in ((15.6, -33, Y_MID), (16.8, -26, Y_MID), (17.6, -20.5, Y_MID), (31, -25.5, Y_COURT), (42, -25.5, Y_COURT), (27.5, -38.3, Y_COURT + .0), (32.8, -4.0, Y_ROOF), (32.8, -8.2, Y_ROOF), (47.4, -2.2, Y_ROOF), (50.8, -9.5, Y_ROOF), (62.4, -29.4, Y_SROOF), (57.6, -25.0, Y_SROOF), (-6.4, -9.4, Y_AROOF), (-3.0, -8.0, Y_AROOF), (-4.4, -6.2, Y_AROOF)): vent_cap(a, b, y)
    unit_box(-3.6, -11.0, Y_AROOF, 1.2, .7, 1.2)


# ------------------------------------------------------------------------------------------------ covered play structure
def build_shelter():
    """Steel gable canopy on its surveyed rectangle, with a basketball court under it."""
    global OBJ
    OBJ = "LHS_Shelter"
    w, e = Wall(SHED[0], SHED[1]), Wall(SHED[2], SHED[3]); L = w.L; g = max(dem(*p) for p in SHED); ye, yr = g + 5.10, g + 6.50; mid = lambda u: ((V(*w.p(u, 0)) + V(*e.p(L - u, 0))) / 2)
    west, east = w, e; W0 = np.linalg.norm(west.p(L / 2, 0) - east.p(L / 2, 0))
    X = lambda u, k, y: west.p(u, 0) * (1 - k) + east.p(e.L * (1 - u / L), 0) * k + UP * y                                 # k runs 0..1 from the west edge to the east
    for i in range(3):
        for j in range(7):
            P = [X(L * a / 7, k, 0) for a, k in ((j, i / 3), (j + 1, i / 3), (j + 1, (i + 1) / 3), (j, (i + 1) / 3))]; T("ASPHALT", [V(p[0], dem(p[0], p[2]) + .045, p[2]) for p in P], WHITE, UP, west.u)
    for i in range(7):
        u = .45 + (L - .9) * i / 6
        for k in (.025, .975):
            p = X(u, k, 0); y = dem(p[0], p[2]); box("PLINTH", p + UP * (y + .18), (.55, .56, .55), WHITE, YAW); box("STEEL", p + UP * ((y + .4 + ye) / 2), (.24, ye - y - .4, .24), NAVY, YAW, skip="bt"); tube("STEEL", X(u, k, ye - .10), X(u, .5, yr - .10), .15, .12, 4, NAVY); mark("POLE", V(p[0], y, p[2]), None, (.42, ye - y, .42))
    for k in (.14, .32, .5, .68, .86): y = ye + (yr - ye) * (1 - abs(k - .5) * 2) - .03; tube("STEEL", X(.1, k, y), X(L - .1, k, y), .07, .07, 3, GALV)
    for s, (k0, k1) in ((-1, (-.012, .5)), (1, (1.012, .5))):
        P = [X(-.25, k0, ye + .06), X(L + .25, k0, ye + .06), X(L + .25, k1, yr + .06), X(-.25, k1, yr + .06)]; T("DECK", P, MEMBRANE, UP, west.u); T("DECK", [p - UP * .05 for p in P], mul(MEMBRANE, .8), -UP, west.u)
        a, b = P[0], P[1]; T("PAINT", [a - UP * .28, b - UP * .28, b, a], NAVY, west.n * -s); T("PAINT", [a - UP * .28, b - UP * .28, b, a], NAVY, west.n * s)
        for a, b, o in ((P[0], P[3], -west.u), (P[1], P[2], west.u)): T("PAINT", [a - UP * .28, b - UP * .28, b, a], NAVY, o); T("PAINT", [a - UP * .28, b - UP * .28, b, a], NAVY, -o)
        for i in range(4): u = L * (i + .5) / 4; k = .5 + s * .25; y = (ye + yr) / 2 - .22; E("white", [X(u - .5, k - .012, y), X(u + .5, k - .012, y), X(u + .5, k + .012, y), X(u - .5, k + .012, y)], -UP)
        tilted(X(L / 2, k0, ye + .06), X(L / 2, k1, yr + .06), west.u, L + .5, .2)
    def line(u0, u1, k0, k1, c=WHITE):
        n = max(1, round(abs(u1 - u0) / 9))
        for i in range(n):
            P = [X(u0 + (u1 - u0) * t, k, 0) for t, k in ((i / n, k0), ((i + 1) / n, k0), ((i + 1) / n, k1), (i / n, k1))]; T("PAINT", [V(p[0], dem(p[0], p[2]) + .062, p[2]) for p in P], c, UP, west.u)
    t = .05 / W0; ka, kb, ua, ub = .11, .89, 4.0, L - 4.0
    for k in (ka, kb): line(ua, ub, k - t, k + t)
    for u in (ua, L / 2, ub): line(u - .05, u + .05, ka, kb)
    for s, u in ((1, ua), (-1, ub)):
        v = u + s * 5.8; line(v - .05, v + .05, .5 - 2.44 / W0, .5 + 2.44 / W0)
        for k in (-1, 1): line(min(u, v), max(u, v), .5 + k * 2.44 / W0 - t, .5 + k * 2.44 / W0 + t)
        p = X(u - s * .9, .5, 0); y = dem(p[0], p[2]); q = X(u + s * .25, .5, 0); tube("STEEL", p + UP * y, p + UP * (y + 3.1), .08, .08, 6, BLACK); tube("STEEL", p + UP * (y + 3.05), q + UP * (y + 3.3), .06, .06, 5, BLACK); mark("POLE", V(p[0], y, p[2]), None, (.20, 3.2, .20))
        f = Wall(*(((q + x * west.n * .92)[0], (q + x * west.n * .92)[2]) for x in ((1, -1) if s > 0 else (-1, 1)))); f = f if f.n @ west.u * s > 0 else Wall(f.xz(f.L), f.xz(0))
        S("BACKBOARD", f.r(0, f.L, y + 2.9, y + 4.0, .03)); f.q("PAINT", 0, f.L, y + 2.9, y + 4.0, -.01, OFFWHITE, back=True); c = f.p(f.L / 2, y + 3.05, .30)
        tube("PAINT", c, c + UP * .03, .23, .23, 8, ORANGE); tube("PAINT", c + UP * .03, c, .225, .225, 8, ORANGE)


# ------------------------------------------------------------------------------------------------ forecourt
def drape(nm, a0, a1, b0, b1, na, nb, lift=.05, col=WHITE):
    for i in range(na):
        for j in range(nb): P = [(a0 + (a1 - a0) * (i + x) / na, b0 + (b1 - b0) * (j + y) / nb) for x, y in ((0, 1), (1, 1), (1, 0), (0, 0))]; T(nm, [at(a, b, ab_dem(a, b) + lift) for a, b in P], col, UP, U3)


def bench(a, b, yaw):
    c = at(a, b, ab_dem(a, b)); R = rot_y(YAW + yaw); q = lambda x, y, z: c + R @ V(x, y, z)
    for z, y in ((-.16, .46), (.02, .46), (.20, .46)): box("WOOD", q(0, y, z), (1.8, .05, .15), OAK, YAW + yaw, skip="")
    for y in (.66, .84): box("WOOD", q(0, y, -.28), (1.8, .13, .04), OAK, YAW + yaw, skip="")
    for x in (-.7, .7): box("STEEL", q(x, .22, 0), (.06, .44, .46), BLACK, YAW + yaw, skip="b"); box("STEEL", q(x, .68, -.25), (.05, .5, .04), BLACK, YAW + yaw, skip="b")
    mark("PROP", q(0, .45, -.05), R, (1.8, .9, .6))


def build_site():
    global OBJ
    OBJ = "LHS_Site"
    a_m, b_m = local(W[37].xz(W[37].L / 2))
    for w, c, hw, n, h, g in STEPS:                     # paved walks from the foot of every flight; the main one runs out toward 41st
        a, b = local(w.xz(c, LANDING + (n - 1) * TREAD)); d = (w.n @ U3, w.n @ S3); far = 13.0 if w is W[37] else 2.6
        if abs(d[0]) > .5: drape("CONC", a - far, a, b - 1.9, b + 1.9, 5, 1)
        else: drape("CONC", a - hw, a + hw, *sorted((b, b + far * np.sign(d[1]))), 1, 1)
    drape("CONC", -12.6, -6.0, b_m - 8.4, b_m - 1.9, 2, 2); drape("CONC", -9.0, -5.4, b_m + 1.9, b_m + 7.6, 1, 2)
    # flagpole on its stone base
    a, b = -7.2, b_m + 5.4; y = ab_dem(a, b); p = at(a, b, y); tube("CAST", p - UP * .2, p + UP * .42, .55, .48, 8, WHITE, True); tube("METAL", p + UP * .42, p + UP * 9.0, .075, .04, 8, OFFWHITE); tube("METAL", p + UP * 9.0, p + UP * 9.16, .10, .02, 6, srgb(206, 166, 70), True); mark("POLE", p, None, (.9, 9.1, .9))
    o, k = p + UP * 7.35, 6; X = [o + U3 * (.06 + 2.3 * i / k) + S3 * (.13 * math.sin(i * 1.25) * i / k) - UP * (.05 * (i / k) ** 2) for i in range(k + 1)]
    for i in range(k):
        q = [X[i], X[i + 1], X[i + 1] + UP * 1.21, X[i] + UP * 1.21]; S("FLAG", q, sub=(i / k, 0, (i + 1) / k, 1)); S("FLAG", [q[1], q[0], q[3], q[2]], sub=((i + 1) / k, 0, i / k, 1))
    # marquee board: brick piers, stone cap, lit cabinet readable from both sides of the walk
    a, b = -13.6, b_m - 4.6; y = ab_dem(a, b); f, r = Wall(xz(a, b - 1.55), xz(a, b + 1.55)), Wall(xz(a, b + 1.55), xz(a, b - 1.55))
    for s in (-1, 1): c = at(a, b + s * 1.55, y); box("BRICK", c + UP * .90, (.50, 2.2, .50), WHITE, YAW); box("CAST", c + UP * 2.07, (.64, .14, .64), WHITE, YAW, skip=""); tube("CAST", c + UP * 2.14, c + UP * 2.34, .30, 0, 4)
    box("BRICK", at(a, b, y + .22), (.40, .84, 2.6), WHITE, YAW); box("CAST", at(a, b, y + .68), (.50, .10, 2.6), WHITE, YAW); box("STEEL", at(a, b, y + 1.36), (.24, 1.26, 2.56), BLACK, YAW, skip="")
    for q in (f, r): S("MARQUEE", q.r(.37, 2.73, y + .78, y + 1.95, .128))
    mark("PROP", at(a, b, y + 1.05), FRAME, (.55, 2.1, 3.6))
    # bike racks in two rows, with a sign
    for i in range(8):
        a, b = -11.9 + (i % 4) * 1.5, b_m - 6.9 + (i // 4) * 2.3; y = ab_dem(a, b) + .05; P = [at(a, b + e, y + h) for e, h in ((-.40, -.05), (-.40, .66), (-.24, .84), (.24, .84), (.40, .66), (.40, -.05))]
        for p, q in zip(P, P[1:]): tube("METAL", p, q, .027, .027, 5, GALV)
        mark("PROP", at(a, b, y + .41), FRAME, (.08, .84, .86))
    a, b = -6.4, b_m - 8.0; p = at(a, b, ab_dem(a, b)); tube("METAL", p, p + UP * 2.1, .03, .03, 5, GALV); q = Wall(xz(a - .3, b + .04), xz(a + .3, b + .04)); S("BIKE", q.r(0, .6, p[1] + 1.65, p[1] + 2.05)); q.q("METAL", 0, .6, p[1] + 1.65, p[1] + 2.05, -.01, GALV, back=True); mark("POLE", p, None, (.2, 2.1, .2))
    bench(-5.9, b_m + 3.1, 0); bench(-8.4, b_m + 7.1, math.pi)
    for a, b in ((-4.2, b_m - 2.9), (66.4, -14.6)): y = ab_dem(a, b); p = at(a, b, y); tube("METAL", p, p + UP * .88, .27, .30, 8, STEEL); tube("METAL", p + UP * .88, p + UP * 1.0, .33, .18, 8, BLACK, True); mark("PROP", p + UP * .5, None, (.62, 1.0, .62))
    # notice case on the brick beside the main doors
    w = W[35]; g = dem(*w.xz(w.L - 1.2)); w.b("STEEL", w.L - 1.70, w.L - .70, F + 1.02, F + 1.72, 0, .09, BRONZE, bottom=True); S("NOTICE", w.r(w.L - 1.64, w.L - .76, F + 1.07, F + 1.67, .094))


# ------------------------------------------------------------------------------------------------ colliders
def colliders():
    halves = dict(PORTALS)
    for i, w in enumerate(W):
        t = Y_ATOP if i < 3 else Y_STOP if 12 <= i < 21 else Y_EAVE if i in (21, 22) else Y_TOP
        if i == 11 or i == 21: continue                 # both are part of W_E
        if i not in halves: solid(w, 0, w.L, Y_SKIRT, t, -.40, .03); continue
        half = halves[i]; c = w.L / 2; rise = half * 1.28 if BRIEF_GOTHIC else half; a, b, ap = c - half + .20, c + half - .20, F + (2.02 if half > 1 else 2.10) + rise - .20
        solid(w, 0, a, Y_SKIRT, Y_TOP, -.45, .30); solid(w, b, w.L, Y_SKIRT, Y_TOP, -.45, .30); solid(w, a, b, ap, Y_TOP, -.45, .30)
        solid(w, a - .30, b + .30, F - .3, ap + .3, -VEST - .25, -VEST + .05)            # closed doors at the back of the vestibule
        for p, q in ((a - .40, a - .30), (b + .30, b + .40)): solid(w, p, q, F - .3, ap, -VEST, -.45)
    solid(W_M, 0, W_M.L, Y_SKIRT, Y_TOP, -.40, .03); solid(W_E, W_M.L, W_E.L, Y_SKIRT, Y_EAVE, -.40, .03); solid(W_U, 0, W_U.L, Y_AROOF - .3, Y_TOP, -.40, .03)
    for w in IN: solid(w, 0, w.L, Y_COURT - .3, Y_TOP, -.35, .03)
    for w, a, b, g, p in BUTTRESSES: solid(w, a, b, g, Y_STR, 0, p)
    for w, c, hw, n, h, g in STEPS:
        mark("FLOOR", w.p(c, F - .15, (LANDING - VEST) / 2), np.c_[w.u, UP, w.n], (2 * hw, .30, LANDING + VEST)); tilted(w.p(c, F, LANDING), w.p(c, g, LANDING + n * TREAD), w.u, 2 * hw)


def build():
    build_school(); build_roof(); build_shelter(); build_site(); colliders(); clean(); return check_geometry()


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


FONTS = {"roman": ["Times New Roman Bold.ttf", "Georgia Bold.ttf", "DejaVuSerif-Bold.ttf", "timesbd.ttf"], "sans": ["Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"],
         "narrow": ["Arial Narrow Bold.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"], "script": ["Comic Sans MS.ttf", "Arial Bold Italic.ttf", "DejaVuSerif-Bold.ttf", "comic.ttf"]}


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
def carved(s, body, x, y, w, h, track=.06, f="roman"):
    """Letters cut into stone: dark floor, a lit lower edge, a real step in the height field."""
    m = s.text(f, body, x, y, w, h, track); lit = np.clip(np.roll(np.roll(m, 3, 0), 3, 1) - m, 0, 1); s.paint(lit, (236, 226, 204)); s.paint(m, (92, 80, 64), 0, .12); return m


def stone(s, seed, k=.16):
    s.rect(0, 0, s.w, s.ht, (206, 194, 168)); n = noise(s.ht, s.w, 1, s.w / s.ht, .7, 2, seed=seed); s.A[:] *= (1 - k / 2 + k * n)[..., None]; s.H[:] = .62 + .10 * n; s.R[:] = .86


def tex_signage():
    s = Sheet(SREG); g = np.random.default_rng(1923)
    s.use("NAME"); stone(s, 1); carved(s, "LAURELHURST SCHOOL", 60, 40, 1928, 112, .10)
    for x, y, w, h in ((14, 14, 2020, 5), (14, 173, 2020, 5), (14, 14, 5, 164), (2029, 14, 5, 164)): s.rect(x, y, w, h, (132, 120, 98), 0, .2)
    s.use("DATE"); stone(s, 2); carved(s, "1923", 60, 30, 296, 100, .08); s.use("NUMBER", (34, 36, 40)); s.paint(s.text("roman", "840", 50, 24, 316, 112, .06), (226, 196, 120), .5, .8)
    # shield: an open book over three laurel sprigs, plain enough not to pretend to be a real crest
    s.use("SHIELD"); stone(s, 3); W, H = s.w, s.ht; edge = lambda k: [(192 + (x - 192) * k, 210 + (y - 210) * k) for x, y in ((40, 40), (344, 40), (344, 230), (322, 300), (270, 366), (192, 414), (114, 366), (62, 300), (40, 230))]
    s.paint(fill((H, W), [edge(1)]), (186, 172, 144), 0, .95); s.paint(fill((H, W), [edge(.88)]), (214, 202, 176), 0, .55); s.paint(fill((H, W), [[(96, 110), (186, 126), (186, 214), (96, 196)], [(288, 110), (198, 126), (198, 214), (288, 196)]]), (238, 230, 210), 0, 1.0)
    for i in range(5): s.line(108, 128 + 14 * i, 176, 140 + 14 * i, 3, (150, 136, 110)); s.line(208, 140 + 14 * i, 276, 128 + 14 * i, 3, (150, 136, 110))
    for cx, a0 in ((192, -math.pi / 2), (150, -2.1), (234, -1.04)):
        x1, y1 = cx + 88 * math.cos(a0), 340 + 88 * math.sin(a0); s.line(cx, 344, x1, y1, 5, (150, 136, 110))
        for t in (.3, .5, .7, .9): [s.ball(cx + (x1 - cx) * t + k * 13, 344 + (y1 - 344) * t, 12, 7, (226, 214, 188), 0, .05, .6) for k in (-1, 1)]
    s.use("QUATRE"); stone(s, 4)
    for i in range(4): cx = 80 + 160 * i; [s.paint(s.disc(cx + dx, 96 + dy, 30), (128, 114, 90), 0, .15) for dx, dy in ((-24, 0), (24, 0), (0, -24), (0, 24))]
    # marquee face: only facts about the school on it
    s.use("MARQUEE", (246, 244, 234), .85); s.rect(0, 0, 1024, 138, (34, 60, 52), .55); s.paint(s.text("roman", "LAURELHURST SCHOOL", 50, 32, 924, 76, .05), (250, 248, 238), .95)
    for i, t in enumerate(("GRADES K - 8", "PORTLAND PUBLIC SCHOOLS", "840 NE 41ST AVE")): s.rect(30, 166 + 110 * i, 964, 96, (238, 236, 224), .80); s.rect(30, 262 + 110 * i, 964, 4, (150, 150, 144), .3); s.paint(s.text("narrow", t, 70, 184 + 110 * i, 884, 60, .04), (26, 26, 30), .03)
    s.use("FLAG", (244, 244, 240)); [s.rect(0, 320 * i / 13, 608, 320 / 13 + 1, (178, 34, 52)) for i in range(0, 13, 2)]; s.rect(0, 0, 243, 320 * 7 / 13, (46, 52, 104))
    for r in range(9):
        for c in range(6 - r % 2):
            x, y = 20 + 40.5 * c + 20 * (r % 2), 17 + 17.3 * r; s.paint(fill((320, 608), [[(x + (8 if k % 2 == 0 else 3.2) * math.sin(k * math.pi / 5), y - (8 if k % 2 == 0 else 3.2) * math.cos(k * math.pi / 5)) for k in range(10)]]), (250, 250, 248))
    # leaded transom: diamond quarries with a lamp-lit hall behind
    s.use("LEADED", (238, 206, 148), .80); W, H = s.w, s.ht; n = noise(H, W, 1, 2, 1.2, .5, seed=9); s.A[:] *= (.78 + .44 * n)[..., None]; s.M[:] *= (.78 + .44 * n)[..., None]; yy, xx = np.mgrid[0:H, 0:W]; q = lambda sg: np.abs(((xx + sg * yy * .72) % 64) - 32); m = np.clip(2.6 - np.minimum(q(1), q(-1)), 0, 1); s.paint(m, (44, 42, 40), 0, .9)
    for x in (0, W // 3, 2 * W // 3, W - 10): s.rect(x - (4 if 0 < x < W - 10 else 0), 0, 10, H, (70, 46, 28), .02)
    s.use("VENT", (150, 154, 156)); [(s.rect(8, y, 240, 8, (196, 200, 202), 0, .9), s.rect(8, y + 8, 240, 9, (54, 56, 60), 0, .1)) for y in range(10, 240, 18)]
    s.use("NOTICE", (246, 244, 236), .35); s.rect(0, 0, 384, 54, (34, 60, 52), .3); s.paint(s.text("sans", "WELCOME", 90, 12, 204, 30, .05), (250, 248, 240), .6); [s.paint(s.text("sans", t, 30, 80 + 50 * i, 324, 30), (30, 32, 36), .03) for i, t in enumerate(("VISITORS PLEASE", "CHECK IN AT THE", "MAIN OFFICE"))]
    # oak entrance leaf with a lit upper light
    s.use("DOOR", (122, 76, 42)); gr = noise(768, 384, 30, 2.2, 1.0, .5, seed=31); s.A[:] *= (.70 + .55 * gr)[..., None]; s.R[:] = .55
    for x, y, w, h in ((40, 40, 304, 400),): s.rect(x - 8, y - 8, w + 16, h + 16, (70, 42, 24), 0, .2); s.rect(x, y, w, h, (244, 214, 158), .75, .4); s.A[y:y + h, x:x + w] *= np.linspace(1.05, .70, h)[:, None, None]; s.M[y:y + h, x:x + w] *= np.linspace(1.05, .55, h)[:, None, None]
    [s.rect(40 + 304 * i / 3 - 4, 40, 8, 400, (96, 58, 32), .0, .7) for i in (1, 2)]; [s.rect(40, 40 + 100 * i - 4, 304, 8, (96, 58, 32), 0, .7) for i in (1, 2, 3)]
    for y in (480, 610): s.rect(40, y, 304, 104, (72, 44, 26), 0, .2); s.rect(50, y + 10, 284, 84, (128, 82, 46), 0, .7)
    s.rect(8, 728, 368, 34, (168, 140, 78), 0, .8)
    s.use("SDOOR", (74, 88, 84)); s.grain(.08, 33); s.R[:] = .5; s.rect(0, 0, 384, 8, (48, 56, 54), 0, .2); s.rect(0, 0, 8, 768, (48, 56, 54), 0, .2); s.rect(376, 0, 8, 768, (48, 56, 54), 0, .2); s.rect(230, 90, 90, 250, (40, 46, 46), 0, .2); s.rect(238, 98, 74, 234, (250, 226, 170), .7, .4); [s.line(238, 98 + k, 312, 98 + k, 1.5, (120, 110, 90), .1) for k in range(20, 234, 20)]; s.rect(40, 400, 300, 26, (176, 180, 184), 0, .95); s.rect(8, 690, 368, 70, (150, 154, 156), 0, .7)
    s.use("BACKBOARD", (242, 244, 244)); [s.rect(*r, (206, 60, 34)) for r in ((0, 0, 512, 12), (0, 372, 512, 12), (0, 0, 12, 384), (500, 0, 12, 384), (176, 190, 160, 10), (176, 190, 10, 130), (326, 190, 10, 130), (176, 310, 160, 10))]
    s.use("BIKE", (30, 104, 70)); s.rect(10, 10, 364, 5, (244, 246, 244)); s.rect(10, 241, 364, 5, (244, 246, 244)); s.paint(s.text("sans", "BIKE PARKING", 34, 178, 316, 42), (244, 246, 244))
    for x in (130, 254): s.paint(s.disc(x, 116, 42) - s.disc(x, 116, 35), (244, 246, 244))
    for a, b in (((130, 116), (166, 62)), ((166, 62), (228, 62)), ((228, 62), (254, 116)), ((166, 62), (192, 116)), ((130, 116), (192, 116)), ((192, 116), (228, 62)), ((228, 62), (222, 44)), ((222, 44), (244, 44)), ((156, 48), (180, 48))): s.line(*a, *b, 7, (244, 246, 244))
    for n, i in SWATCH.items():
        c = {"white": (250, 248, 236), "warm": (255, 222, 166), "red": (236, 28, 40), "black": (14, 14, 16), "amber": (255, 170, 70)}[n]; k = (slice(SW_Y, SW_Y + 64), slice(i * 64, i * 64 + 64)); s.a[k] = np.array(c) / 255; s.e[k] = np.array(c) / 255 * (n != "black")
    return np.clip(s.a, .004, 1), normal_from(s.h, 2.5), np.dstack([np.ones((N, N)), s.r, np.zeros((N, N))]), np.clip(s.e, 0, 1)


# ------------------------------------------------------------------------------------------------ interior sheet
PAPER = [(226, 76, 60), (244, 190, 60), (70, 150, 90), (64, 120, 190), (240, 236, 222), (236, 130, 60), (150, 90, 160), (110, 190, 200), (250, 220, 130), (200, 70, 120)]


def spines(s, g, x0, y0, w, h, em=.45):
    """A shelf of books."""
    x = x0
    while x < x0 + w - 6: b = int(g.integers(6, 15)); t = int(h * g.uniform(.62, .96)); b = min(b, int(x0 + w - x)); c = np.array(PAPER[int(g.integers(len(PAPER)))]) * g.uniform(.55, 1.0); s.rect(x, y0 + h - t, b - 1, t, c, em, .8); s.rect(x + 1, y0 + h - t * .7, b - 3, 4, np.minimum(c * 1.5, 255), em); x += b


def artwork(s, g, x, y, w, h, em=.5):
    """One sheet of a child's painting: ground, sky, a house, a tree or a sun."""
    sky = PAPER[(3, 7, 8, 4)[int(g.integers(4))]]; s.rect(x - 3, y - 3, w + 6, h + 6, (248, 246, 238), em, .8); s.rect(x, y, w, h, sky, em); s.rect(x, y + h * .68, w, h * .32, (84, 160, 84), em); k = int(g.integers(3)); cx = x + w * g.uniform(.35, .65)
    if k == 0: s.rect(cx - w * .18, y + h * .42, w * .36, h * .34, PAPER[int(g.integers(3))], em); s.paint(fill((s.ht, s.w), [[(cx - w * .24, y + h * .42), (cx, y + h * .18), (cx + w * .24, y + h * .42)]]), (120, 60, 50), em)
    elif k == 1: s.rect(cx - w * .04, y + h * .45, w * .08, h * .32, (110, 74, 46), em); s.ball(cx, y + h * .36, w * .20, h * .22, (60, 140, 70), em, 0, .8)
    else: s.ball(cx, y + h * .34, w * .17, w * .17, (250, 206, 60), em, 0, .9); [s.line(cx, y + h * .34, cx + w * .28 * math.cos(a), y + h * .34 + w * .28 * math.sin(a), 2, (250, 206, 60), em) for a in np.arange(8) * math.pi / 4]


def classroom(s, g, v):
    """Back wall of a lit classroom: board, alphabet frieze, pinned work, clock, flag, rows of desks."""
    W, H = s.w, s.ht; wall = ((236, 222, 190), (214, 226, 216), (238, 226, 204), (216, 224, 232))[v]; s.rect(0, 0, W, H, wall, .52); yy = np.mgrid[0:H, 0:W][0] / H; s.A[:] *= (1.05 - .22 * yy)[..., None]; s.M[:] *= (1.10 - .45 * yy)[..., None]
    s.rect(0, 276, W, 108, np.array(wall) * .74, .30); s.rect(0, 270, W, 8, (150, 104, 62), .35, .8); s.rect(0, H - 12, W, 12, (96, 66, 42), .2, .8)
    s.rect(210, 66, 420, 24, (250, 248, 238), .6); [s.paint(s.text("sans", ch, 218 + 31.5 * i, 70, 22, 16), PAPER[i % 4], .5) for i, ch in enumerate("ABCDEFGHIJKLM")]
    board = (36, 74, 58) if v % 2 == 0 else (246, 248, 248); s.rect(202, 96, 436, 150, (146, 100, 60), .35, .9); s.rect(210, 104, 420, 134, board, .30 if v % 2 == 0 else .62, .4); ink = (232, 236, 226) if v % 2 == 0 else (40, 70, 150); s.rect(202, 244, 436, 8, (168, 120, 74), .4, 1.0)
    for i, t in enumerate((("GOOD MORNING", "7 x 8 = 56"), ("READING  9:00", "RECESS  10:15"), ("SPELLING LIST", "FIELD TRIP FRIDAY"), ("SCIENCE: RIVERS", "3/4 + 1/8 = 7/8"))[v]): s.paint(s.text("script", t, 226, 116 + 52 * i, 300, 34), ink, .5)
    s.line(552, 130, 600, 210, 3, ink, .5); s.line(600, 210, 548, 212, 3, ink, .5); s.line(552, 130, 548, 212, 3, ink, .5)
    for x0 in (22, 668):                                # cork boards of pinned work
        s.rect(x0, 92, 168, 160, (150, 104, 62), .3, .9); s.rect(x0 + 7, 99, 154, 146, (196, 152, 100), .40, .5); [artwork(s, g, x0 + 15 + 50 * i, 106 + 70 * j, 40, 56) for i in range(3) for j in range(2)]
    s.ball(100, 52, 25, 25, (250, 250, 246), .6, 0, .9); s.line(100, 52, 100, 34, 3, (30, 30, 30)); s.line(100, 52, 113, 58, 3, (30, 30, 30))
    s.line(868, 34, 930, 92, 4, (150, 104, 62), .3); [s.rect(880 + 8 * i, 54 + 7 * i, 8, 62, (190, 50, 56) if i % 2 else (244, 242, 236), .5) for i in range(7)]; s.rect(880, 54, 24, 30, (50, 60, 120), .5)
    s.rect(858, 128, 150, 148, (132, 88, 54), .30, .9); [(s.rect(864, 134 + 47 * r, 138, 41, (70, 46, 30), .1, .3), spines(s, g, 866, 134 + 47 * r, 134, 41)) for r in range(3)]
    if v in (1, 3): s.ball(754, 52, 30, 30, (70, 130, 190), .5, .1, .7); s.ball(746, 44, 13, 10, (90, 160, 90), .5, 0, .8)
    for i in range(9):                                  # desks and chair backs in front of the wall
        x = 30 + 112 * i; s.rect(x + 16, 286, 46, 32, PAPER[(0, 3, 2, 5)[(i + v) % 4]], .36, .8); s.rect(x, 314, 86, 9, (206, 164, 110), .42, 1.0); s.rect(x + 4, 323, 5, 52, (110, 114, 118), .2); s.rect(x + 77, 323, 5, 52, (110, 114, 118), .2)


def tex_interior():
    s = Sheet(IREG); g = np.random.default_rng(840); rows = SHEETS["LH_Interior"][1]; met = np.zeros((N, N))
    for k, (h, hm, wm, _) in IBANDS.items():
        r = slice(*rows[k]); fine, mid = noise(h, N, hm, wm, .3, 6, seed=41 + h), noise(h, N, hm, wm, 1.3, .2, seed=42 + h); y, x = np.mgrid[0:h, 0:N]
        if k == "FLOOR": b = (y // 8).astype(int); t = g.random((32, 8))[b % 32, ((x + b * 97) // 256) % 8]; a = np.array([.62, .42, .24]) * (.72 + .30 * t + .22 * fine)[..., None] * (1 - .4 * (y % 8 == 0))[..., None]; e, ht, ro = .20, .3 * fine + .5 * (y % 8 > 0), .32
        elif k == "CEIL": j = np.maximum(x % 51.2 < 2, y % 25.6 < 1.5); a = np.array([.93, .91, .86]) * (.90 + .14 * fine - .18 * j)[..., None]; e, ht, ro = .42, .5 - .3 * j, .9
        elif k == "PLASTER": a = np.array([.90, .84, .72]) * (.92 + .08 * mid + .05 * fine)[..., None] * np.where(y > h * .72, .78, 1)[..., None]; e, ht, ro = .38, .5 + .1 * fine, .8
        else: a = np.array([.74, .58, .38]) * (.7 + .5 * fine)[..., None]; e, ht, ro = .3, .6 * fine, .95
        s.a[r] = np.clip(a, 0, 1); s.e[r] = np.clip(a, 0, 1) * e; s.h[r] = ht; s.r[r] = ro
    for v in range(4): classroom(s.use(f"CLASS{v}"), g, v)
    # gym: maple wainscot, wall pads, a hoop and a banner-free wall
    s.use("GYM", (232, 220, 192), .50); W, H = s.w, s.ht; s.rect(0, 190, W, 194, (196, 142, 84), .36); [s.rect(x, 190, 2, 194, (130, 88, 48), .2) for x in range(0, W, 32)]; [s.rect(x, 228, 96, 140, (40, 84, 70), .30, .9) for x in range(16, W, 128)]
    for x in (256, 768): s.rect(x - 66, 52, 132, 90, (60, 60, 62), .2); s.rect(x - 62, 56, 124, 82, (246, 246, 242), .62, .9); s.rect(x - 24, 96, 48, 4, (206, 60, 34), .5); s.rect(x - 24, 140, 48, 6, (226, 100, 40), .6); [s.line(x - 22 + 11 * i, 146, x - 13 + 6.5 * i, 178, 2, (244, 244, 240), .5) for i in range(5)]
    # stair hall: trophy case, pinned notices, the newel and rail of the stair
    s.use("LOBBY", (238, 218, 178), .55); s.rect(0, 250, W, 134, (150, 102, 60), .28); s.rect(0, 244, W, 9, (112, 72, 42), .3, .9); s.rect(70, 84, 300, 176, (112, 72, 42), .3, .9); s.rect(80, 94, 280, 156, (250, 228, 176), .7, .4); [s.rect(80, 94 + 52 * r, 280, 5, (112, 72, 42), .3) for r in (1, 2)]
    for r in range(3):
        for i in range(7): x = 104 + 38 * i; y = 140 + 52 * r; s.ball(x, y - 26, 9, 11, (226, 180, 70), .6, .3); s.rect(x - 2, y - 18, 4, 12, (190, 146, 56), .5); s.rect(x - 8, y - 6, 16, 7, (70, 46, 30), .3)
    s.rect(430, 92, 180, 140, (150, 104, 62), .3, .9); s.rect(438, 100, 164, 124, (196, 152, 100), .4); [artwork(s, g, 448 + 52 * i, 108 + 60 * j, 40, 48) for i in range(3) for j in range(2)]
    for i in range(11): s.rect(660 + 32 * i, 360 - 26 * i, 400, 26, np.array((190, 150, 104)) * (1 - .02 * i), .36); s.rect(660 + 32 * i, 360 - 26 * i, 32, 4, (120, 80, 48), .2); s.rect(674 + 32 * i, 270 - 26 * i, 4, 92, (60, 52, 46), .1)
    s.line(660, 276, 1020, -18, 9, (112, 72, 42), .3)
    s.use("BOOKS", (118, 78, 46), .26)
    for r in range(2): s.rect(0, 8 + 92 * r, W, 78, (62, 40, 26), .08, .3); spines(s, g, 0, 8 + 92 * r, W, 78, .5)
    for x in range(0, W, 256): s.rect(x, 0, 9, 192, (136, 92, 56), .28, .9)
    for reg, n in (("ART0", 5), ("ART1", 5), ("ART2", 10), ("SPARE", 10)): s.use(reg, (250, 240, 214), .34); [artwork(s, g, 14 + 101 * i, 20, 72, 150, .46) for i in range(n)]
    return np.clip(s.a, .004, 1), normal_from(s.h, 1.6), np.dstack([np.ones((N, N)), s.r, met]), np.clip(s.e, 0, 1)


# ------------------------------------------------------------------------------------------------ brick, trim and ground sheets
def ramp(t, *cols):
    """Blend through sRGB byte colours with t in 0..1."""
    C = np.array(cols, float) / 255; t = np.clip(t, 0, 1) * (len(C) - 1); i = np.minimum(t.astype(int), len(C) - 2); f = (t - i)[..., None]; return C[i] * (1 - f) + C[i + 1] * f


BRICK_TONES = ((84, 42, 36), (108, 53, 42), (124, 63, 48), (136, 75, 57), (150, 91, 69))


def tex_brick():
    """72 courses of red-brown brick, 24 to the row in running bond, some flashed dark, with pale weathered joints."""
    g = np.random.default_rng(1923); R, C = 72, 24; y, x = np.mgrid[0:N, 0:N] + .5; r = (y / N * R).astype(int); xs = (x / N * C + (r % 2) * .5) % C; c = xs.astype(int); fx, fy = xs - c, y / N * R - r
    ex, ey = np.minimum(fx, 1 - fx) * N / C, np.minimum(fy, 1 - fy) * N / R; e = np.minimum(ex, ey) - 1.9; j = np.clip(1 - e, 0, 1); r1, r2 = g.random((R, C))[r, c], g.random((R, C))[r, c]
    fine, mid, drag = noise(N, N, 4.8, 4.8, .3, 30, seed=1), noise(N, N, 4.8, 4.8, 1.2, .3, seed=2), noise(N, N, 4.8 * 6, 4.8, .6, 6, seed=3)
    a = ramp(.10 + .74 * r1 + .40 * (mid - .5), *BRICK_TONES) * (.84 + .22 * fine + .12 * drag)[..., None]; a[r2 > .92] *= np.array([.62, .60, .64]); a[r2 < .04] *= 1.14
    a = a * (1 - j[..., None]) + np.array([.56, .51, .44]) * (.80 + .30 * fine)[..., None] * j[..., None]; a *= (.94 + .12 * mid)[..., None]
    h = np.clip(e / 3.5, 0, 1) * (.72 + .12 * r2) + .16 * drag + .10 * fine; return a, h, .82 + .12 * j + .06 * (fine - .5), np.zeros((N, N))


CREAM = np.array([.83, .775, .665])


def trim_band(k, h, hm, wm):
    """albedo, height, roughness, metal for one trim band."""
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 100 + 17 * s + len(k) * 7 + ord(k[0])); fine, mid = n(.3, 20, s=1), n(1.2, .4, s=2); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N)); grey = lambda a: np.dstack([a] * 3)
    if k == "STONE":                                    # cream cast-stone ashlar: five courses of eight blocks, rain streaks
        rw = np.minimum((y / h * 5).astype(int), 4); fy = y / h * 5 - rw; xs = (x / N * 8 + .5 * (rw % 2)) % 8; c = xs.astype(int); e = np.minimum(np.minimum(xs - c, 1 - xs + c) * N / 8, np.minimum(fy, 1 - fy) * h / 5); j = np.clip(2.6 - e, 0, 1); t = np.random.default_rng(7).random((5, 8))[rw, c]; streak = np.clip((noise(h, N, hm * .3, wm * 3, 1.1, .4, 9, 71) - .60) * 2.4, 0, 1)
        a = (.90 + .10 * t + .10 * (mid - .5) + .12 * (fine - .5)) * (1 - .40 * j) * (1 - .18 * streak); return CREAM * a[..., None], .5 * fine + .25 * mid + .6 * np.clip(e / 4, 0, 1), .88 * one, 0
    if k == "CAST": j = np.clip(2.2 - np.minimum(x % 341.34, 341.34 - x % 341.34), 0, 1); a = (.98 + .10 * (mid - .5) + .12 * (fine - .5)) * (1 - .32 * j) * (1 - .10 * np.clip(y / h * 2 - 1.2, 0, 1)); return CREAM * a[..., None], .5 * fine + .2 * mid - .5 * j, .86 * one, 0
    if k == "SOLDIER": g = np.random.default_rng(9); xs = x / N * 72; c = xs.astype(int); e = np.minimum(np.minimum(xs - c, 1 - xs + c) * N / 72 - 1.9, np.minimum(y, h - y) - 1.5); j = np.clip(1 - e, 0, 1); a = ramp(.1 + .75 * g.random(72)[c] + .4 * (mid - .5), *BRICK_TONES) * (.84 + .3 * fine)[..., None]; return a * (1 - j[..., None]) + np.array([.54, .49, .42]) * j[..., None], np.clip(e / 3.5, 0, 1) * .8 + .15 * fine, .82 + .1 * j, 0
    if k == "STEEL": return grey(one * (.90 + .14 * (mid - .3))), .5 + .1 * fine, .46 + .16 * mid, .35
    if k == "METAL": return grey(one * (.90 + .12 * mid)), .5 * one, .32 + .18 * mid, .70
    if k == "PAINT": return grey(.92 + .08 * mid + .04 * (fine - .5)), .5 + .1 * fine, .50 + .12 * mid, 0
    if k == "WOOD": gr = noise(h, N, hm * 14, wm * .6, 1.0, .5, seed=61); a = (.72 + .5 * gr) * np.where(x % 341 < 3, .6, 1); return np.dstack([a, a * .97, a * .93]), gr, .62 * one, 0
    if k == "LOUVER": p = (y / h * 6) % 1; return grey((.55 + .45 * p) * (.94 + .1 * mid)), p, .5 * one, .4
    if k == "DECK": p = np.clip(3.2 - np.abs(x % 102.4 - 51), 0, 1); a = .90 + .06 * mid - .20 * np.clip(6 - np.abs(x % 102.4 - 58), 0, 1) + .06 * p; return grey(a), p + .05 * mid, .42 + .1 * mid, .25
    if k == "PV":                                       # eight portrait modules: dark cells, silver busbars, frames
        fx = x % 256; fr = np.minimum(np.minimum(fx, 256 - fx), np.minimum(y, h - y) * 1.5) < 5; cell = np.minimum(np.minimum((fx - 5) % 41, 41 - (fx - 5) % 41), np.minimum(y % 15.5, 15.5 - y % 15.5) * 1.3) < 1.1; t = np.random.default_rng(3).random((12, 50))[np.minimum((y / 15.5).astype(int), 11), (x // 41).astype(int) % 50]
        a = np.array([.075, .115, .215]) * (.85 + .35 * t + .2 * mid)[..., None]; a = np.where(cell[..., None], np.array([.34, .38, .44]), a); a = np.where(fr[..., None], np.array([.72, .73, .74]), a); return a, .4 + .5 * fr, np.where(fr, .4, .14), np.where(fr, .6, 0)
    b = np.clip(2.0 - np.minimum(y % 40, 40 - y % 40), 0, 1); tie = np.clip(5 - np.hypot(x % 292.6 - 146, y % 160 - 80), 0, 1); a = (.58 + .14 * (mid - .3) + .12 * (fine - .5)) * (1 - .12 * b) * (1 - .35 * tie); return np.dstack([a, a * .985, a * .94]), .5 * fine + .3 * mid + .2 * b - .5 * tie, .92 * one, 0      # PLINTH, board-marked


def ground_band(k, h, hm, wm):
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 300 + 13 * s + ord(k[0])); fine, mid = n(.25, 30, s=1), n(1.3, .3, s=2); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N))
    if k == "CONC":                                     # 1.5 m flags with tooled joints, gum and stains
        g = np.maximum(np.clip(1 - (np.minimum(x % 512, 512 - x % 512) - 2) / 2, 0, 1), np.clip(1 - (np.minimum(y % (h / 2), h / 2 - y % (h / 2)) - 1.5) / 1.5, 0, 1)); a = .62 + .10 * (mid - .5) + .14 * (fine - .5); a = np.where(n(.0, 6, 13, 3) > .96, a * .8, a) * (1 - .45 * g); return np.dstack([a, a * .985, a * .95]), .4 * fine + .3 * mid - .9 * g, .90 - .06 * mid, 0
    if k == "ROOF":                                     # pale grey single-ply membrane: welded laps, ponding marks
        d = np.clip((n(1.3, .15, 4, 3) - .55) * 3.0, 0, 1); lap = np.clip(1 - np.abs(x % 409.6 - 204) / 2.5, 0, 1); a = .70 - .07 * d * (.6 + .6 * fine) - .10 * lap + .04 * (fine - .5); return np.dstack([a * .985, a, a * 1.005]), .2 * fine + .5 * lap - .2 * d, .62 + .25 * d, 0
    cr = np.clip(1 - np.abs(n(1.5, .1, 3, 4) - .5) * 60, 0, 1) * (n(1.2, .1, 1, 5) > .56); a = (.235 + .09 * (fine - .5) + .07 * (mid - .5)) * (1 - .35 * cr); return np.dstack([a, a * 1.01, a * 1.03]), .8 * fine - .5 * cr, .93 * one, 0      # ASPHALT


def sheet(mat, fn, ks):
    al, nr, om = np.zeros((N, N, 3)), np.zeros((N, N, 3)), np.ones((N, N, 3)); bands, rows = SHEETS[mat]
    for k, (h, hm, wm, _) in bands.items():
        r = slice(*rows[k]); t = fn(k, h, hm, wm); al[r] = np.clip(t[0], .004, 1); nr[r] = normal_from(t[1], ks.get(k, 1.6)); om[r, :, 0] = np.clip(.72 + .5 * blur(t[1], 2), .6, 1); om[r, :, 1] = np.clip(t[2], .05, 1); om[r, :, 2] = t[3]
    return al, nr, om


def textures():
    """Material -> (albedo, normal, ORM[, emission]), every sheet 2048 x 2048."""
    a, h, r, m = tex_brick(); brick = (np.clip(a, .004, 1), normal_from(h, 2.8), np.dstack([np.clip(.68 + .42 * blur(h, 2), .6, 1), np.clip(r, .05, 1), m]))
    return {"LH_Brick": brick, "LH_TrimMetal": sheet("LH_TrimMetal", trim_band, {"PAINT": .4, "STEEL": .5, "METAL": .4, "SOLDIER": 2.6, "DECK": 2.6, "LOUVER": 3.0, "PV": 1.0}), "LH_RoofGround": sheet("LH_RoofGround", ground_band, {}), "LH_Interior": tex_interior(), "LH_Signage": tex_signage()}


# ------------------------------------------------------------------------------------------------ Blender: materials, objects, export
def load_img(tmp, name, a, data):
    """Write the PNG to disk, load it, reload it from disk, then pack: generated buffers can embed black in 5.3."""
    p = tmp / f"{name}.png"; write_png(p, a); im = bpy.data.images.load(str(p)); im.name = name; im.colorspace_settings.name = "Non-Color" if data else "sRGB"; im.reload(); im.pack(); return im


GLASS = {"LH_GlassClear": ((.050, .060, .062), .26, .05), "LH_GlassFrost": ((.40, .45, .44), .84, .50)}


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
        if len(t) > 3: L(node(load_img(tmp, name + "_emission", t[3], False)), bs.inputs["Emission Color"]); bs.inputs["Emission Strength"].default_value = 1.8 if name == "LH_Signage" else .9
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
    root = bpy.data.objects.new("LaurelhurstSchool_Markers", None); sc.objects.link(root)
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
OBJECTS, ROOT_NODE = ("LHS_Building", "LHS_Roof", "LHS_Interior", "LHS_Shelter", "LHS_Site"), "LaurelhurstSchool_Markers"
MARKER_MIN = {"BOX_": 60, "FLOOR_": 25, "PROP_": 15, "POLE_": 16}


def check_geometry():
    """Everything that can be proved without Blender. Returns the triangle count."""
    tris, stats, mats = 0, {}, {}; lo, hi = np.full(3, 1e9), np.full(3, -1e9)
    for (o, m), b in BUCKETS.items():
        v = np.array(b.v); assert np.isfinite(v).all() and np.isfinite(np.array(b.uv)).all(), (o, m); assert len(b.v) == len(b.uv) == len(b.c) and len(b.f) == len(b.s), (o, m)
        t = sum(len(f) - 2 for f in b.f); tris += t; stats[o] = stats.get(o, 0) + t; mats[m] = mats.get(m, 0) + t; lo, hi = np.minimum(lo, v.min(0)), np.maximum(hi, v.max(0)); assert min(np.linalg.norm(normal([v[i] for i in f])) for f in b.f) > 1e-7, (o, m, "degenerate face")
        if m != "LH_Brick": vv = np.array(b.uv)[:, 1]; assert vv.min() >= 0 and vv.max() <= 1, (o, m, "v leaves the sheet")
    print(f"survey ring: {len(RING)} corners, x {min(p[0] for p in RING):.2f}..{max(p[0] for p in RING):.2f}, z {min(p[1] for p in RING):.2f}..{max(p[1] for p in RING):.2f}; lowest grade {DEM_MIN:.2f}, skirt {Y_SKIRT:.2f}, floor {F:.2f}, roof {Y_ROOF:.2f}, coping {Y_TOP:.2f}, lidar mean {LIDAR_MEAN:.2f} max {LIDAR_MAX:.2f}")
    print("triangles", stats, "total", tris); print("by material", mats)
    kinds = {k: sum(m[0].startswith(k) for m in MARK) for k in MARKER_MIN}; print("markers", len(MARK), kinds); print("bounds", lo.round(3), hi.round(3))
    assert set(stats) == set(OBJECTS) and set(mats) == set(MATS), (sorted(stats), sorted(mats)); check_bounds(lo, hi); assert MIN_TRIS <= tris <= MAX_TRIS, f"{tris} triangles"
    assert sum(kinds.values()) == len(MARK) and all(kinds[k] >= n for k, n in MARKER_MIN.items()), kinds; check_markers(); return tris


def check_bounds(lo, hi):
    """Nothing but steps, walks, buttresses and the play shelter's eaves may leave the two survey polygons, and the roof stays under the lidar maximum."""
    X, Z = [p[0] for p in RING + SHED], [p[1] for p in RING + SHED]
    for got, a, b, what in ((lo[0], min(X) - .7, min(X), "west"), (hi[0], max(X), max(X) + .7, "east"), (lo[2], min(Z) - 8.5, min(Z), "north"), (hi[2], max(Z), max(Z) + 6.5, "south"), (lo[1], Y_SKIRT - .01, Y_SKIRT + .01, "foundation"), (hi[1], Y_TOP, LIDAR_MAX, "top, lidar maximum")): assert a <= got <= b, f"{what}: {got:.3f} outside {a:.3f} .. {b:.3f}"


def check_markers():
    """Every collider is a right-handed, unsheared box with real size, and every flight of steps can be walked up to its doors."""
    for n, p, R, s in MARK: assert np.allclose(R.T @ R, np.eye(3), atol=1e-6) and np.linalg.det(R) > .999 and min(s) > .01, n
    near = lambda q, r: [m for m in MARK if np.hypot(m[1][0] - q[0], m[1][2] - q[2]) < np.hypot(m[3][0], m[3][2]) / 2 + r]
    for w, c, hw, n, h, g in STEPS:
        last = None
        for d in np.linspace(LANDING + n * TREAD - .02, -VEST + .40, 60):
            q = w.p(c, F + .8, d); best = -1e9
            for name, p, R, s in near(q, .5):
                if name.startswith("FLOOR"):
                    up = R[:, 1]; y = q[1] - ((q - np.array(p)) @ up - s[1] / 2) / up[1]; l = np.abs(R.T @ (V(q[0], y, q[2]) - np.array(p))) - np.array(s) / 2; best = max(best, y) if y < F + .5 and max(l) < 1e-6 else best
            tread = F if d <= LANDING else F - h * min(n, math.ceil((d - LANDING) / TREAD - 1e-9)); assert -.03 < best - tread < h + .03, f"{h:.2f} m steps, collider {best - tread:+.3f} m off the tread at depth {d:.2f}"
            assert last is None or -.01 <= best - last < .12, "a jump in the walkway"; last = best; q = V(q[0], best + 1.05, q[2])
            for name, p, R, s in near(q, .5):
                if name.startswith(("BOX_", "PROP_")): l = np.abs(R.T @ (q - np.array(p))) - np.array(s) / 2; assert not (l[0] < .25 and l[1] < .7 and l[2] < .25), f"{name} blocks the way in at depth {d:.2f}"


def verify_glb(path):
    """Read the exported file back: nodes, bounds, budget, material flags, every texture map, no black images."""
    data = path.read_bytes(); n = struct.unpack_from("<I", data, 12)[0]; g = json.loads(data[20:20 + n]); blob = data[28 + n:]; tris, lo, hi = 0, np.full(3, 1e9), np.full(3, -1e9); names = {q["name"]: q for q in g["nodes"]}
    for q in (*OBJECTS, ROOT_NODE): assert q in names, f"missing node {q}"
    kids = [g["nodes"][i]["name"] for i in names[ROOT_NODE]["children"]]; assert len(kids) == len(MARK) and all(sum(k.startswith(p) for k in kids) >= c for p, c in MARKER_MIN.items()), "markers lost"
    for m in g["meshes"]:
        for p in m["primitives"]:
            a = g["accessors"][p["attributes"]["POSITION"]]; tris += g["accessors"][p["indices"]]["count"] // 3; lo, hi = np.minimum(lo, a["min"]), np.maximum(hi, a["max"]); mat = g["materials"][p["material"]]["name"]; assert "TEXCOORD_0" in p["attributes"] and ("COLOR_0" in p["attributes"] or mat in GLASS), mat
    check_bounds(lo, hi); assert MIN_TRIS <= tris <= MAX_TRIS, tris; mats = {m["name"]: m for m in g["materials"]}; assert set(mats) == set(MATS), sorted(mats)
    for k, (_, al, _) in GLASS.items(): assert mats[k]["alphaMode"] == "BLEND" and abs(mats[k]["pbrMetallicRoughness"]["baseColorFactor"][3] - al) < .01
    for k, m in mats.items():
        if k not in GLASS: assert "baseColorTexture" in m["pbrMetallicRoughness"] and "metallicRoughnessTexture" in m["pbrMetallicRoughness"] and "normalTexture" in m and "occlusionTexture" in m, f"{k} lost a map"
    for k in ("LH_Interior", "LH_Signage"): assert "emissiveTexture" in mats[k], k
    assert len(g["images"]) == 17, len(g["images"]); tmp = Path(tempfile.mkdtemp(prefix="lhs_verify_"))
    try:
        for i, im in enumerate(g["images"]):
            bv = g["bufferViews"][im["bufferView"]]; raw = blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]; assert raw[:8] == b"\x89PNG\r\n\x1a\n", im.get("name"); p = tmp / f"{i}.png"; p.write_bytes(raw); q = bpy.data.images.load(str(p)); q.colorspace_settings.name = "Non-Color"; a = np.empty(len(q.pixels), np.float32); q.pixels.foreach_get(a); a = a.reshape(-1, q.channels)[:, :3]
            print(f"  PNG {im.get('name', i):<26} {q.size[0]}x{q.size[1]}  max {a.max() * 255:.0f}  mean {a.mean() * 255:.0f}  {len(raw) / 1e6:.2f} MB"); assert tuple(q.size) == (N, N) and a.max() > .5 and a.std() > .005, f"{im.get('name')} is black, flat or the wrong size"; bpy.data.images.remove(q)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    print(f"RESULT {path.name}: {tris} tris, {len(mats)} materials, {len(g['images'])} PNGs, {len(kids)} markers, {len(data) / 1e6:.1f} MB, bounds {lo.round(2)} .. {hi.round(2)}")


# ------------------------------------------------------------------------------------------------ inspection sheet
VIEWS = [("west_entrance", at(-24.0, -30.0, 64.6), at(0.0, -25.0, 66.6), 27, 1.0), ("north_front", at(22.0, -80.0, 63.6), at(26.0, -50.0, 65.9), 22, 1.0),       # name, eye, target, lens, daylight
         ("aerial_south_east", at(102.0, 44.0, 96.0), at(40.0, -14.0, 62.0), 28, 1.0), ("dusk_entrance", at(-12.5, -28.4, 63.6), at(0.0, -25.8, 65.7), 24, .10)]


def studio_ground():
    """Lawn for the render only, draped on the DEM just below the walks."""
    A, B = np.linspace(-60, 120, 37), np.linspace(-90, 60, 31); return [[at(a, b, ab_dem(a, b)) for a, b in ((a0, b1), (a1, b1), (a1, b0), (a0, b0))] for a0, a1 in zip(A, A[1:]) for b0, b1 in zip(B, B[1:])]


def render_sheet(out):
    """Re-import the exported file into an empty scene and render what the game will get."""
    bpy.ops.wm.read_factory_settings(use_empty=True); bpy.ops.import_scene.gltf(filepath=str(OUT)); out.mkdir(parents=True, exist_ok=True); sc = bpy.context.scene; B = lambda p: Vector((p[0], -p[2], p[1]))
    Q = studio_ground(); me = bpy.data.meshes.new("Lawn"); me.from_pydata([B(p) for q in Q for p in q], [], [tuple(range(4 * i, 4 * i + 4)) for i in range(len(Q))]); m = bpy.data.materials.new("Lawn"); m.use_nodes = True
    m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (.055, .095, .032, 1); m.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = .95; me.materials.append(m); sc.collection.objects.link(bpy.data.objects.new("Lawn", me))
    w = bpy.data.worlds.new("Sky"); w.use_nodes = True; bg = w.node_tree.nodes["Background"]; sc.world = w; sun = bpy.data.lights.new("Sun", "SUN"); sun.color = (1, .94, .85); sun.angle = math.radians(2); so = bpy.data.objects.new("Sun", sun); sc.collection.objects.link(so)
    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam")); cam.data.clip_end = 800; sc.collection.objects.link(cam); sc.camera = cam; sc.render.engine = "CYCLES"; sc.cycles.samples = 64; sc.cycles.use_denoising = True; sc.cycles.transparent_max_bounces = 16
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 960, 640, 100; sc.render.image_settings.file_format = "PNG"; sc.view_settings.view_transform = "AgX"; tiles = []
    light = {"west_entrance": (.75, -.62, -.25), "north_front": (.45, -.62, .65), "aerial_south_east": (-.55, -.72, -.42), "dusk_entrance": (.6, -.7, -.3)}         # the north front gets a studio sun, not a real one
    for name, eye, to, lens, day in VIEWS:
        cam.location = B(eye); cam.rotation_euler = (B(to) - B(eye)).to_track_quat("-Z", "Y").to_euler(); cam.data.lens = lens
        so.rotation_euler = B(light[name]).to_track_quat("-Z", "Y").to_euler(); sun.energy = 3.4 if day > .5 else 0.0; bg.inputs[0].default_value = (.42, .55, .78, 1) if day > .5 else (.16, .20, .42, 1); bg.inputs[1].default_value = .9 if day > .5 else .35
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
    bpy.ops.wm.read_factory_settings(use_empty=True); build(); tmp = Path(tempfile.mkdtemp(prefix="lhs_tex_"))
    try:
        to_objects(make_materials(tmp, textures())); OUT.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", export_yup=True, export_apply=False, export_image_format="AUTO", export_tangents=True, export_vertex_color="ACTIVE", export_all_vertex_colors=False, export_animations=False, export_cameras=False, export_lights=False)
        patch_glb(OUT); verify_glb(OUT)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    if RENDER: render_sheet(RENDER)


if __name__ == "__main__":
    main()
