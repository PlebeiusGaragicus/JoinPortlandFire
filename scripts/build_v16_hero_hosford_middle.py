#!/usr/bin/env python3
"""
V16  HOSFORD MIDDLE SCHOOL HERO  (Portland Public Schools, 2303 SE 28th Pl, 1S1E01CC-4900-B1: 1925, north wing 1953)
--------------------------------------------------------------------------------------------------------------------
Blender --background --python scripts/build_v16_hero_hosford_middle.py [-- --render /tmp/v16_hero_hosford_middle_sheet] [--out x.glb]
python3 scripts/build_v16_hero_hosford_middle.py --dry-run [--textures DIR]     geometry, budget, bounds, texture checks; no Blender

Sources (looked at, not invented):
  data/buildings.geojson             66-corner surveyed footprint, projected with the repo's LocalProjection; lidar heights
  godot_sim/data/sim_runtime.json    the DEM every wall, stair, walk and prop stands on (the site falls 4.4 m to the north-west)
  DOGAMI RVS Mult_sch83 (2006)       colour photograph from the south-east: buff brick, cast-stone belt, cornice and bays, brick parapet
                                     above the cornice, groups of five white windows, vents under the sills, south stair door with its
                                     stone surround and round-headed stair window, blank auditorium flank on a stone base, flagpole
  PPS Historic Building Assessment   2009, Entrix: Hosford is "Georgian", 1925, U-shaped, three storeys, standard brick + cast stone; schools
                                     of its generation have "a projecting auditorium ... flanked by entrances with more modest cast stone"
  PortlandMaps orthos 2022, 2024     every roof level, the five auditorium windows between two stepped stoops, recessed side doors,
                                     two polygonal bays on 28th Place and one on the south side, solar arrays, skylights, gym roof,
                                     paved terrace with bike racks and benches, flagpole, sign on the lawn, covered ramp to the 1953 wing

Where the brief and the evidence disagree, the evidence wins (Rule of Evidence, V16 method, section 1.3). The brief asks for a red-brick
Collegiate Gothic front with pointed arches and brick pilasters. The building is buff brick and Classical Revival, with square-headed
cast-stone doorways and flat walls, so that is what stands here. Kept behind BRIEF_ADDITIONS because no source shows the wording: the
HOSFORD MIDDLE SCHOOL lettering cut into the two door friezes, and the face of the readerboard (the sign itself is in the orthos).
Interpretation, no photograph found: the auditorium front at eye level (openings, stoops and wall panels are placed from the orthos,
their mouldings and the book-and-torch relief are not), both light courts, the west ends, the 1953 wing's window bays, every interior.

Geometry is authored in Godot world metres (x east, y up, z south) and exported 1:1, so the GLB mounts at Vector3.ZERO.
Collider volumes travel as empties under HosfordMiddle_Markers (BOX_, FLOOR_, PROP_ centred, POLE_ at its foot; scale = size).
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
    if _py and "HOSFORD_REEXEC" not in os.environ:
        os.execve(str(_py[-1]), [str(_py[-1]), *sys.argv], {**os.environ, "HOSFORD_REEXEC": "1"})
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
OUT = arg("--out", ROOT / "godot_sim" / "assets_v4" / "v16_hero_hosford_middle.glb").resolve()
RENDER = arg("--render")
BLDG_ID = "1S1E01CC-4900-B1"
MIN_TRIS, MAX_TRIS = 13000, 17500
BRIEF_ADDITIONS = True
N = 2048                                                # every texture is N x N
RNG = random.Random(2303)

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
    """geo_utils.LocalProjection: WGS84 to metres east and south of Station 9."""
    lat0, lon0 = 45.510639853548, -122.62234398286
    r = math.radians(lat0)
    k_lat = 111132.92 - 559.82 * math.cos(2 * r) + 1.175 * math.cos(4 * r)
    k_lon = 111412.84 * math.cos(r) - 93.5 * math.cos(3 * r)

    @classmethod
    def xz(cls, lon, lat):
        return (lon - cls.lon0) * cls.k_lon, -(lat - cls.lat0) * cls.k_lat


def surveyed_ring():
    """The footprint corners in survey order: counter-clockwise on a north-up map, so walls read left to right from outside."""
    f = next(f for f in json.loads((ROOT / "data/buildings.geojson").read_text())["features"] if f["properties"]["BLDG_ID"] == BLDG_ID)
    P = [LocalProjection.xz(*c) for c in f["geometry"]["coordinates"][0][:-1]]
    assert len(P) == 66, "the survey polygon changed"
    return P, f["properties"]


SV, PROPS = surveyed_ring()
X0, X1, Z0, Z1 = min(p[0] for p in SV), max(p[0] for p in SV), min(p[1] for p in SV), max(p[1] for p in SV)
DEM_MIN = min(dem(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t) for a, b in zip(SV, SV[1:] + SV[:1]) for t in np.linspace(0, 1, 9))
Y_SKIRT = DEM_MIN - 1.20
LIDAR_MAX = (PROPS["SURF_ELEV"] + PROPS["MAX_HEIGHT"]) * .3048        # 54.8 m; the lidar's typical roof is 51.98 m
# Levels, scaled off the photograph with the south door as the ruler, then checked against the lidar roof
FF = (38.45, 42.55, 46.65)                              # three floors, 4.10 m apart; the first is half sunk on the street side
CEIL = (42.10, 46.20, 50.70)
WIN = ((40.00, 42.05), (43.75, 46.15), (47.80, 50.15))  # classroom window sills and heads
Y_BELT, Y_COR, Y_TOP, Y_DECK = 42.50, 50.85, 52.70, 51.35
Y_GYM, Y_GDECK, Y_CAF, Y_KIT, Y_LOW = 50.90, 50.05, 47.25, 48.35, 44.25
Y_AW, Y_AE, Y_AC = 42.95, 43.90, 42.70                  # 1953 wing: classrooms, east block, connecting passage
AUD = (43.80, 49.40)                                    # auditorium windows, off their lean in the 2022 ortho


def srgb(r, g, b, k=1.0):
    f = lambda c: ((c / 255.0) / 12.92 if c <= 10.31 else ((c / 255.0 + 0.055) / 1.055) ** 2.4) * k
    return (f(r), f(g), f(b), 1.0)


WHITE = (1.0, 1.0, 1.0, 1.0)
BLACK, STEEL, GREYST, GALV = srgb(30, 31, 34), srgb(52, 55, 58), srgb(98, 102, 104), srgb(176, 180, 184)
OFFW = srgb(232, 232, 226)
IVORY, CAST, MAROON, COPING = srgb(238, 234, 220), srgb(236, 226, 204), srgb(112, 30, 34), srgb(214, 216, 214)
ALU, RED53 = srgb(188, 192, 194), (.90, .68, .56, 1.0)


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
BRICK_M = 3.25                                          # the brick sheet tiles every 3.25 m: 48 courses of 16 standard bricks
# Trim bands run the full width and repeat along u. name: (pixel rows, metres tall, metres wide, repeats upwards)
TBANDS = {"STONE": (1152, 4.5, 8.0, True), "SOLDIER": (128, .22, 3.25, False), "STEEL": (96, .30, 8.0, False), "METAL": (96, .30, 8.0, False),
          "PAINT": (96, .30, 8.0, False), "PV": (320, 1.65, 7.92, False), "PLINTH": (160, .60, 7.68, False)}
GBANDS = {"CONC": (576, 3.0, 6.0, True), "ROOF": (704, 8.0, 19.68, True), "PAVER": (384, 2.0, 8.0, True), "HEDGE": (256, 1.5, 6.0, False), "MULCH": (128, 1.0, 8.0, True)}
IBANDS = {"FLOOR": (256, 6.0, 24.0, True), "CEIL": (128, 3.0, 24.0, True), "PLASTER": (32, .5, 8.0, False), "OAK": (96, .6, 10.0, False)}


def _rows(bands, total):
    y, out = 0, {}
    for k, b in bands.items():
        out[k] = (y, y + b[0]); y += b[0]
    assert y == total, y
    return out


SHEETS = {"HO_TrimStone": (TBANDS, _rows(TBANDS, N)), "HO_RoofGround": (GBANDS, _rows(GBANDS, N)), "HO_Interior": (IBANDS, _rows(IBANDS, 512))}
BAND_OF = {k: m for m, (b, _) in SHEETS.items() for k in b}
# Picture regions in pixels (x, y, w, h), y down. Interior pictures start below the interior bands.
IREG = {**{f"CLASS{i}": (512 * i, 512, 512, 320) for i in range(4)}, "AUD": (0, 832, 1024, 384), "CAFE": (1024, 832, 1024, 384), "HALL": (0, 1216, 1024, 352),
        "LIB": (1024, 1216, 1024, 352), "GYM": (0, 1568, 1024, 320), "ART": (1024, 1568, 512, 320), "OFFICE": (1536, 1568, 512, 320), "BLIND": (0, 1888, 2048, 160)}
SREG = {"FRIEZE": (0, 0, 1408, 160), "VENT": (1408, 0, 320, 192), "READER": (0, 192, 1152, 640), "RELIEF": (1152, 192, 768, 640), "FLAG": (0, 832, 896, 472),
        "DOOR": (896, 832, 384, 800), "DOOR53": (1280, 832, 384, 800), "NOTICE": (1664, 832, 320, 400)}
SWATCH = {n: i for i, n in enumerate(["white", "warm", "amber", "red", "black"])}
SW_Y = 1936                                             # row of flat glowing swatches, 64 px each
REGIONS = {**{k: ("HO_Interior", r) for k, r in IREG.items()}, **{k: ("HO_Signage", r) for k, r in SREG.items()}}
MATS = ("HO_Brick", "HO_TrimStone", "HO_RoofGround", "HO_Interior", "HO_Signage", "HO_GlassClear", "HO_GlassFrost")

# ------------------------------------------------------------------------------------------------ mesh buckets
BUCKETS, OBJ = {}, "Hosford_Building"


def part(name):
    global OBJ
    OBJ = f"Hosford_{name}"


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
        uv = np.array([(p @ s / BRICK_M, p @ t_ax / BRICK_M) for p in pts]); emit("HO_Brick", pts, uv - np.floor(uv.min(0)), cols); return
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
    emit("HO_Signage", pts, [((SWATCH[sw] * 64 + 32) / N, 1 - (SW_Y + 32) / N)] * len(pts), col, faces, smooth)


def glass(pts, out, mat="HO_GlassClear"):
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

# ------------------------------------------------------------------------------------------------ facade parts
ROOMS = []                                              # x0, x1, y0, y1, z0, z1 of every room shell, for the overlap check
G = lambda w, u, d=.3: dem(*w.xz(u, d))                 # ground just outside a wall
gmax = lambda w, u0, u1: max(G(w, u) for u in np.linspace(u0, u1, 5))
gmin = lambda w, u0, u1: min(G(w, u) for u in np.linspace(u0, u1, 5))


def plinth(w, u0, u1, lift=.20, d=.04, col=CAST):
    """Concrete footing from the buried skirt to just above the lawn: its top follows the survey ground, so a slope never shows a gap."""
    n = max(1, round((u1 - u0) / 11)); us = np.linspace(u0, u1, n + 1)
    for a, b in zip(us, us[1:]):
        ya, yb = G(w, a) + lift, G(w, b) + lift; k = min(ya, yb) - .6
        T("PLINTH", [w.p(a, k, d), w.p(b, k, d), w.p(b, yb, d), w.p(a, ya, d)], mul(col, .78), w.n); w.q("PLINTH", a, b, Y_SKIRT, k, d, mul(col, .6))
        T("PLINTH", [w.p(a, ya, d), w.p(b, yb, d), w.p(b, yb, 0), w.p(a, ya, 0)], mul(col, .8), UP, w.u)


def room(w, u0, u1, y0, y1, depth, reg, d=-.24, sub=(0, 0, 1, 1), lamps=2, floor="FLOOR"):
    """Lit room shell behind a window. Its floor never dips under the terrain."""
    y0 = max([y0] + [dem(*w.xz(u, -t)) + .06 for u in (u0, (u0 + u1) / 2, u1) for t in (0, depth / 2, depth)])
    if y1 - y0 < .5: return y0
    p, q = w.xz(u0), w.xz(u1, -depth); ROOMS.append((min(p[0], q[0]), max(p[0], q[0]), y0, y1, min(p[1], q[1]), max(p[1], q[1])))
    S(reg, w.r(u0, u1, y0, y1, -depth), sub=sub)
    T(floor, [w.p(u0, y0, d), w.p(u1, y0, d), w.p(u1, y0, -depth), w.p(u0, y0, -depth)], WHITE, UP, w.u); T("CEIL", [w.p(u0, y1, d), w.p(u1, y1, d), w.p(u1, y1, -depth), w.p(u0, y1, -depth)], WHITE, -UP, w.u)
    for u, o in ((u0, w.u), (u1, -w.u)): T("PLASTER", [w.p(u, y0, d), w.p(u, y0, -depth), w.p(u, y1, -depth), w.p(u, y1, d)], WHITE, o)
    for i in range(lamps):
        a = u0 + (u1 - u0) * (i + .5) / lamps; E("warm", [w.p(a - .6, y1 - .05, -depth * .42), w.p(a + .6, y1 - .05, -depth * .42), w.p(a + .6, y1 - .05, -depth * .42 - .3), w.p(a - .6, y1 - .05, -depth * .42 - .3)], -UP)
    return y0


def glazing(w, h, n, col=IVORY, rails=(.36, .74), d=-.17, mull=.13, blinds=True, name="BRICK", sill="STONE", tint=WHITE, deep=True):
    """Wooden school window: n units side by side, each two sashes under a transom light, set back in the brick."""
    u0, u1, v0, v1 = h; H = v1 - v0; st = (u1 - u0) / n; t = .07
    w.reveal(name, h, -d + .02, tint, sill=False)
    fr = lambda a, b, lo, hi, k=.05: w.b("PAINT", a, b, lo, hi, d - .02, d + k, col, ends=False, bottom=True)
    fr(u0, u1, v0, v0 + .09); w.q("PAINT", u0, u1, v1 - .09, v1, d + .05, col)
    for a, b in ((u0, u0 + t), (u1 - t, u1)): w.q("PAINT", a, b, v0 + .09, v1 - .09, d + .05, col)
    for i in range(1, n): u = u0 + i * st; w.b("PAINT", u - mull / 2, u + mull / 2, v0 + .09, v1 - .09, d, d + .09, col, ends=deep, top=False)
    for r in rails: w.q("PAINT", u0, u1, v0 + H * r - .032, v0 + H * r + .032, d + .045, col)
    glass(w.r(u0, u1, v0 + .05, v1 - .05, d), w.n)
    if blinds:
        for i in range(n):
            k = RNG.choice((.14, .26, .26, .45, .62)); a = u0 + i * st + .05; x = RNG.random() * .8
            S("BLIND", w.r(a, a + st - .10, v1 - H * k, v1 - .04, d - .09), sub=(x, 1 - k, x + .15, 1))
    if sill: w.b(sill, u0 - .07, u1 + .07, v0 - .13, v0 + .01, d - .02, .08, CAST, bottom=deep)
    return h


def group(w, c, n, k, holes, pitch=1.24, reg=None, wide=None, deep=True):
    """One classroom: a run of n window units on storey k, soldier course over it, vent under it, room behind it."""
    v0, v1 = WIN[k]; W = n * pitch; u0, u1 = c - W / 2, c + W / 2; v0 = max(v0, gmax(w, u0, u1) + .42)
    if v1 - v0 < .75: return
    h = glazing(w, (u0, u1, v0, v1), n, rails=(.36, .74) if v1 - v0 > 1.6 else (.60,), deep=deep); holes.append(h)
    w.b("SOLDIER", u0 - .10, u1 + .10, v1, v1 + .22, 0, .025, WHITE, ends=False, top=False, bottom=True)
    if v0 - .62 > gmax(w, c - .3, c + .3) + .1: S("VENT", w.r(c - .24, c + .24, v0 - .55, v0 - .26, .015))
    a, b = (c - wide / 2, c + wide / 2) if wide else (u0 - .45, u1 + .45)
    room(w, a, b, FF[k], CEIL[k], 3.1, reg or RNG.choice(("CLASS0", "CLASS1", "CLASS2", "CLASS3")), lamps=1 + deep)


def portal(w, c, yf, Wd, W, top, holes, frieze=False, stair=None, reg="DOOR", room_=True):
    """Cast-stone doorway: pilasters, entablature with a cornice, door leaves and transom set deep. stair: (sill, head) of the window in the stone panel above."""
    hd = yf + 2.22; tr = yf + 2.85; x0, x1 = c - Wd / 2, c + Wd / 2; a, b = c - W / 2, c + W / 2; D = .17; pw = (W - Wd) / 2; base = gmin(w, a, b) - .3
    h = (x0, x1, yf, tr); holes.append(h); w.reveal("STONE", h, .36, CAST, sill=False); T("CONC", [w.p(x0, yf, D), w.p(x1, yf, D), w.p(x1, yf, -.36), w.p(x0, yf, -.36)], WHITE, UP, w.u)
    if base < yf: w.b("STONE", a, b, base, yf, 0, D, CAST, top=False)
    for p, q in ((a, x0), (x1, b)):
        w.b("STONE", p, q, yf, tr, 0, D, CAST, top=False); w.b("STONE", p - .05, q + .05, yf, yf + .30, 0, D + .05, CAST); w.b("STONE", p - .05, q + .05, tr - .20, tr, D - .02, D + .06, CAST, bottom=True)
        if frieze: w.b("STONE", p + pw * .26, q - pw * .26, yf + .42, tr - .34, D - .02, D + .035, mul(CAST, .95), bottom=True)
    e = top - .42; w.b("STONE", a, b, tr, e, 0, D, CAST, top=False, bottom=True); w.b("STONE", a - .03, b + .03, tr + .18, tr + .25, D - .02, D + .05, CAST, bottom=True)
    for lo, hi, k in ((e, e + .12, .07), (e + .12, e + .30, .22), (e + .30, top, .29)): w.b("STONE", a - k, b + k, lo, hi, 0, D + k, CAST, bottom=True)
    if frieze:
        fw = W - .14; fh = fw * 160 / 1408; m = (tr + .25 + e) / 2; S("FRIEZE", w.r(c - fw / 2, c + fw / 2, m - fh / 2, m + fh / 2, D + .012))
    n = 2 if Wd > 1.5 else 1; lw = Wd / n
    for i in range(n): S(reg, w.r(x0 + i * lw, x0 + (i + 1) * lw, yf + .02, hd, -.33), sub=(0, 0, 1, 1) if i else (1, 0, 0, 1))
    w.b("PAINT", x0, x1, hd, hd + .09, -.36, -.26, IVORY, ends=False, bottom=True); glass(w.r(x0, x1, hd + .09, tr, -.31), w.n)
    for i in range(n):                                  # push bar
        u = x0 + (i + .5) * lw; w.b("METAL", u - lw * .34, u + lw * .34, yf + 1.02, yf + 1.09, -.33, -.25, GALV, bottom=True)
    if room_: room(w, x0 - .2, x1 + .2, yf, tr + .25, 1.9, "HALL", -.37, (.1, 0, .45, 1), 1)
    for u in (a - .42, b + .42):                        # wall lantern
        w.b("STEEL", u - .05, u + .05, yf + 2.30, yf + 2.42, 0, .20, BLACK, ends=False, bottom=True); box("STEEL", w.p(u, yf + 2.66, .20), (.24, .06, .24), BLACK, skip=""); q = w.p(u, yf + 2.46, .20); tube("STEEL", q + UP * -.10, q + UP * .17, .07, .10, 5, WHITE, sw="warm")
    if stair:
        s0, s1 = stair; g = .375; h2 = (c - g, c + g, s0, s1); holes.append(h2); t2 = s1 + .62
        glazing(w, h2, 1, rails=(.5,), blinds=False, name="STONE", sill=None, tint=CAST); room(w, c - .9, c + .9, s0 - 1.1, s1 + .5, 1.8, "HALL", sub=(.5, 0, .8, 1), lamps=1)
        for p, q in ((c - g - .30, c - g), (c + g, c + g + .30)): w.b("STONE", p, q, top, s1, 0, .12, CAST, top=False)
        w.b("STONE", c - g, c + g, top, s0, 0, .12, CAST, ends=False); w.b("STONE", c - g - .30, c + g + .30, s1, t2, 0, .12, CAST, top=False, bottom=True); w.b("STONE", c - g - .38, c + g + .38, t2, t2 + .14, 0, .20, CAST, bottom=True)
        for s in (-1, 1):                               # the scrolled shoulders in the photograph, as raked stone
            p = [(c + s * (g + .30), top), (c + s * (W / 2 - .08), top), (c + s * (g + .46), top + .55), (c + s * (g + .30), top + 1.15)]; T("STONE", [w.p(u, v, .10) for u, v in p], CAST, w.n)
            for (i, j), (k, l) in zip(p[1:], p[2:]): T("STONE", [w.p(i, j, 0), w.p(i, j, .10), w.p(k, l, .10), w.p(k, l, 0)], CAST, w.u * s + UP * .4)


def arched(w, c, v0, v1, W, holes):
    """Round-headed stair window on the top floor: brick arch, stone keystone."""
    r = W / 2; sp = v1 - r; n = 6; d = -.17; arc = [(c - r * math.cos(math.pi * i / n), sp + r * math.sin(math.pi * i / n)) for i in range(n + 1)]
    holes.append((c - r, c + r, v0, v1))
    for (a, b), (e, f) in zip(arc, arc[1:]):
        o = (c - r if (a + e) / 2 < c else c + r); T("BRICK", [w.p(o, v1, 0), w.p(a, b, 0), w.p(e, f, 0)], WHITE, w.n); T("BRICK", [w.p(a, b, 0), w.p(e, f, 0), w.p(e, f, d), w.p(a, b, d)], mul(WHITE, .75), V(0, sp - 9, 0) + w.u * (c - a))
        k = 1.30; m = lambda u, v: (c + (u - c) * k, sp + (v - sp) * k); p, q = m(a, b), m(e, f); T("SOLDIER", [w.p(a, b, .03), w.p(e, f, .03), w.p(*q, .03), w.p(*p, .03)], WHITE, w.n)
    w.b("STONE", c - .09, c + .09, v1 - .03, v1 + .26, 0, .09, CAST, bottom=True); w.b("STONE", c - r - .08, c + r + .08, v0 - .13, v0, d, .08, CAST, bottom=True)
    for u, o in ((c - r, w.u), (c + r, -w.u)): T("BRICK", [w.p(u, v0, 0), w.p(u, v0, d), w.p(u, sp, d), w.p(u, sp, 0)], mul(WHITE, .9), o)
    for u in (c - r + .035, c, c + r - .035): w.q("PAINT", u - .035, u + .035, v0, sp if u != c else v1 - .04, d + .05, IVORY)
    for v in (v0 + .04, (v0 + sp) / 2, sp): w.q("PAINT", c - r, c + r, v - .035, v + .035, d + .055, IVORY)
    for (a, b), (e, f) in zip(arc, arc[1:]): k = .86; T("PAINT", [w.p(a, b, d + .05), w.p(e, f, d + .05), w.p(c + (e - c) * k, sp + (f - sp) * k, d + .05), w.p(c + (a - c) * k, sp + (b - sp) * k, d + .05)], IVORY, w.n)
    glass(w.r(c - r, c + r, v0, v1, d), w.n); room(w, c - .9, c + .9, v0 - .55, v1 + .3, 1.8, "HALL", sub=(.5, 0, .8, 1), lamps=1)


def bay(w, c, hw, proj, holes, lib):
    """Two-storey polygonal cast-stone bay: straight cheeks, canted sides with one window, three windows in front."""
    s = 1.0; ret = proj - s; P = [(c - hw, 0), (c - hw, ret), (c - hw + s, proj), (c + hw - s, proj), (c + hw, ret), (c + hw, 0)]; X = [w.xz(u, d) for u, d in P]; F5 = [Wall(a, b) for a, b in zip(X, X[1:])]; k = math.tan(math.pi / 8)
    top, deck = 47.45, 46.95
    for i, f in enumerate(F5):
        e0, e1 = (0 if i == 0 else k), (0 if i == 4 else k); n = {2: 3}.get(i, 1 if i in (1, 3) else 0); hs = []; L = f.L; g = gmax(f, 0, L)
        for j, (v0, v1) in enumerate(((40.0, 42.0), (43.70, 45.95))):
            v0 = max(v0, g + .42); ww = .92
            if n == 0 or v1 - v0 < .7: continue
            for q in range(n): u = L * (q + .5) / n if n == 1 else L / 2 + (q - 1) * 1.16; hs.append(glazing(f, (u - ww / 2, u + ww / 2, v0, v1), 1, rails=(.36, .74) if v1 - v0 > 1.6 else (.6,), name="STONE", sill=None, tint=CAST, blinds=j == 1 and q != 1))
        f.skin("STONE", 0, L, gmin(f, 0, L) - .5, 46.45, hs, 0, CAST); f.q("PLINTH", 0, L, Y_SKIRT, gmin(f, 0, L) - .5, 0, mul(CAST, .6)); f.skin("PLASTER", 0, L, FF[0], CEIL[1], hs, -.20, WHITE, True)
        for prof in ([(0, g + .24), (.07, g + .18)][::-1] + [], [(0, 42.40), (.10, 42.48), (.10, 42.72), (0, 42.84)], [(0, 46.30), (.09, 46.42), (.09, 46.55), (.24, 46.72), (.24, 46.88), (.03, 46.95), (.03, 47.36), (.07, 47.38), (.07, top), (-.20, top), (-.20, deck)]): f.run("STONE", prof, e0, e1, CAST)
        f.run("STONE", [(.07, g - .6), (.07, g + .18)], e0, e1, CAST)
        for u in {0: [], 4: []}.get(i, [0, L]):         # slim pilaster at every turn
            a, b = (0, .15) if u == 0 else (L - .15, L)
            for lo, hi in ((g + .24, 42.40), (42.84, 46.30)): f.b("STONE", a, b, lo, hi, 0, .05, mul(CAST, .97), top=False)
    T("ROOF", [w.p(u, deck, d) for u, d in P], WHITE, UP)
    for j in (0, 1):
        y0 = max([FF[j]] + [dem(*q) + .06 for q in X]); y1 = CEIL[j]; a, b = c - hw + .25, c + hw - .25; holes.append((a, b, y0, y1)); Q = [(a, -.3), (a, ret), (c - hw + s, proj - .2), (c + hw - s, proj - .2), (b, ret), (b, -.3)]
        T("FLOOR", [w.p(u, y0, d) for u, d in Q], WHITE, UP); T("CEIL", [w.p(u, y1, d) for u, d in Q], WHITE, -UP); room(w, a, b, y0, y1, 2.3, lib[j], -.3, (.0, 0, .62, 1))
        if lib[j] == "LIB":                             # reading table and stools in the window
            q = w.p(c, y0, proj * .45); tube("OAK", q, q + UP * .70, .10, .08, 5, WHITE); tube("OAK", q + UP * .70, q + UP * .75, .62, .62, 9, WHITE, cap=True)
            for t in (.6, 2.9): p = q + V(math.cos(t), 0, math.sin(t)) * .95; tube("OAK", p, p + UP * .44, .17, .19, 5, (.9, .45, .30, 1), cap=True)
    for p, q in zip(F5[1:4], ((.0, .0),) * 3): solid(p, 0, p.L, Y_SKIRT, top, -1.0, 0)
    solid(w, c - hw, c + hw, Y_SKIRT, top, -.1, ret)


# ------------------------------------------------------------------------------------------------ the walls, corner by corner
def corner(w, other):
    """How a moulding grows at this end per metre of projection: +1 round an outside corner, -1 into an inside one."""
    return -float(np.sign(round(float(other.u @ w.n), 3))) if abs(float(other.u @ w.n)) > .5 else 0.0


_r = SV
NOTCH_N, NOTCH_S = (-1168.0, _r[10][1]), (-1168.0, 481.30)
GYM_NE, GYM_SE = (-1162.0, 481.30), (-1162.0, _r[27][1])
TALL = {                                                # the 1925 building, counter-clockwise from its south-west corner. name: (from, to)
    "S1": (_r[32], _r[33]), "S_ret": (_r[33], _r[34]), "S2": (_r[34], _r[35]), "E_s": (_r[35], _r[36]), "E_sr": (_r[36], _r[37]), "E1": (_r[37], _r[38]), "AUD_S": (_r[38], _r[39]), "AUD_E": (_r[39], _r[40]),
    "AUD_N": (_r[40], _r[41]), "E_link": (_r[41], _r[42]), "E_jog": (_r[42], _r[43]), "E2": (_r[43], _r[44]), "E_nr": (_r[44], _r[45]), "E_n": (_r[45], _r[46]), "N1": (_r[46], _r[47]), "N_ret": (_r[47], (_r[47][0], _r[0][1])), "N2": ((_r[47][0], _r[0][1]), _r[2]),
    "W_n": (_r[2], (_r[2][0], _r[7][1])), "CT_n": ((_r[2][0], _r[7][1]), (_r[10][0], _r[7][1])), "CT_r": ((_r[10][0], _r[7][1]), _r[10]), "CAF_r": (_r[10], NOTCH_N), "CAF_w": (NOTCH_N, NOTCH_S), "GY_n": (NOTCH_S, GYM_NE), "GY_e": (GYM_NE, GYM_SE), "GY_s": (GYM_SE, _r[27]),
    "CT_w": (_r[27], _r[28]), "CT_j": (_r[28], _r[29]), "CT_k": (_r[29], _r[30]), "CT_s": (_r[30], _r[31]), "W_s": (_r[31], _r[32])}
W = {k: Wall(*p) for k, p in TALL.items()}
_ks = list(TALL); ENDS = {k: (corner(W[k], Wall(*reversed(TALL[_ks[i - 1]]))), corner(W[k], W[_ks[(i + 1) % len(_ks)]])) for i, k in enumerate(_ks)}
LOW_BASE = {"CAF_r": Y_CAF - .60, "CAF_w": Y_CAF - .60, "GY_n": Y_GDECK - .15, "GY_e": Y_GDECK - .15, "GY_s": Y_GDECK - .15}     # walls that start on a lower roof
AC = W["AUD_E"].L / 2                                   # centre line of the auditorium front
AUD_W = [AC + 2.88 * i for i in (-2, -1, 0, 1, 2)]; AUD_D = (AC - 9.75, AC + 9.75)
YF_AUD = 42.58                                          # stoop landing, level with the second floor
STOOP = [W["AUD_E"].xz(u)[1] for u in AUD_D]
S_DOOR, S_ARCH = 18.78, (46.95, 49.45)
SIDE = {"E1": W["E1"].L - 2.60, "E_link": 1.90}         # doors tucked beside the auditorium
SIDE_Y = {k: gmax(W[k], u - 1, u + 1) + .24 for k, u in SIDE.items()}


def crown(k):
    """Cast-stone cornice, brick parapet above it, stone coping, and the membrane turned up behind."""
    w = W[k]; e0, e1 = ENDS[k]
    if k in ("GY_n", "GY_e", "GY_s"): w.run("METAL", [(0, Y_DECK), (.06, Y_DECK + .02), (.06, Y_DECK + .30), (-.25, Y_DECK + .30), (-.25, Y_DECK)], e0, e1, COPING); return
    w.run("STONE", [(0, Y_COR), (.10, Y_COR + .10), (.10, Y_COR + .24), (.34, Y_COR + .44), (.34, Y_COR + .62), (.02, Y_COR + .72)], e0, e1, CAST)
    w.run("BRICK", [(0, Y_COR + .70), (0, Y_TOP - .20)], e0, e1); w.run("STONE", [(0, Y_TOP - .20), (.07, Y_TOP - .18), (.07, Y_TOP), (-.32, Y_TOP)], e0, e1, CAST); w.run("ROOF", [(-.32, Y_TOP), (-.32, Y_DECK)], e0, e1, mul(WHITE, .92))


def build_school():
    part("Building"); H = {k: [] for k in W}; w = W["S1"]
    # --- south side: everything here is in the 2006 photograph
    for c, n, k in ((4.00, 5, 2), (13.25, 5, 2), (2.95, 3, 1), (2.95, 3, 0), (14.35, 4, 1), (14.35, 4, 0)): group(w, c, n, k, H["S1"], 1.24 if n == 5 else 1.12)
    bay(w, 8.90, 2.95, 1.90, H["S1"], ("CLASS2", "LIB")); portal(w, S_DOOR, 38.46, 1.30, 2.40, 42.22, H["S1"], stair=(43.35, 44.95)); arched(w, S_DOOR, *S_ARCH, .78, H["S1"])
    for k in (0, 1, 2): group(W["S2"], W["S2"].L / 2, 5, k, H["S2"], 1.28, wide=6.9)
    # --- 28th Place: two canted bays, two classrooms a floor on either side of the auditorium
    for k, lib in (("E_s", ("LIB", "CLASS1")), ("E_n", ("CLASS3", "LIB"))): bay(W[k], W[k].L / 2, 2.95, 2.90, H[k], lib)
    for k, cs in (("E1", (4.70, 13.90)), ("E2", (4.40, 13.40))):
        for c in cs: [group(W[k], c, 5, j, H[k], 1.22) for j in (0, 1, 2)]
    for k, u in SIDE.items(): portal(W[k], u, SIDE_Y[k], 1.30, 2.20, SIDE_Y[k] + 3.55, H[k], stair=(SIDE_Y[k] + 4.20, SIDE_Y[k] + 5.60))
    for k, u in SIDE.items(): arched(W[k], u, 48.30, 50.20, .78, H[k])
    # --- auditorium: five tall windows, a stone doorway with a relief panel above it at either end
    w = W["AUD_E"]; h = H["AUD_E"]
    for c in AUD_W:
        o = (c - .95, c + .95, *AUD); h.append(glazing(w, o, 3, rails=(.235, .49, .745), mull=.09, blinds=False)); w.b("STONE", c - 1.13, c + 1.13, AUD[1], AUD[1] + .26, 0, .07, CAST, bottom=True); w.b("STONE", c - .15, c + .15, AUD[1] - .02, AUD[1] + .38, .05, .13, CAST, bottom=True)
        for a in (c - 1.13, c + .95): w.b("STONE", a, a + .18, AUD[0] - .13, AUD[1], 0, .05, CAST, top=False)
    room(w, AUD_W[0] - 1.5, AUD_W[-1] + 1.5, YF_AUD, 50.55, 5.2, "AUD", lamps=5, floor="OAK")
    for c in AUD_D:
        portal(w, c, YF_AUD, 1.80, 2.90, YF_AUD + 3.85, h, frieze=BRIEF_ADDITIONS); a, b = 47.35, 49.55; r = w.r(c - 1.10, c + 1.10, a + .05, a + .05 + 2.2 * 640 / 768, .05); S("RELIEF", r)
        for p, q, lo, hi in ((c - 1.28, c + 1.28, a - .16, a + .05), (c - 1.28, c + 1.28, r[2][1], r[2][1] + .20)): w.b("STONE", p, q, lo, hi, 0, .12, CAST, bottom=True)
        for p in (c - 1.28, c + 1.10): w.b("STONE", p, p + .18, a + .05, r[2][1], 0, .09, CAST, top=False)
        for p in (c - 1.28, c + 1.28): T("STONE", [w.p(p, a, .0), w.p(p, a, .05), w.p(p, r[2][1], .05), w.p(p, r[2][1], 0)], CAST, w.u * (p - c))
    n = 29
    for i in range(n): u = w.L * (i + .5) / n; w.b("STONE", u - .12, u + .12, Y_COR - .16, Y_COR + .08, 0, .17, CAST, top=False, bottom=True)
    # --- north end, light courts and west ends: same windows, positions interpreted
    for k in (0, 1, 2):
        group(W["N1"], 5.90, 5, k, H["N1"], wide=7.0, deep=False); group(W["N2"], 9.6, 5, k, H["N2"], deep=False); group(W["N2"], 17.6, 5, k, H["N2"], deep=False)
        group(W["W_s"], 4.40, 4, k, H["W_s"], deep=False); group(W["W_s"], 10.60, 4, k, H["W_s"], deep=False); group(W["CT_s"], 5.90, 5, k, H["CT_s"], deep=False); group(W["CT_w"], 4.64, 4, k, H["CT_w"], deep=False); group(W["CT_n"], 4.50, 4, k, H["CT_n"], deep=False)
    group(W["W_n"], 6.20, 4, 2, H["W_n"], deep=False); group(W["W_n"], 12.40, 4, 2, H["W_n"], deep=False); group(W["CAF_w"], 4.85, 4, 2, H["CAF_w"], deep=False)
    # --- skins, footing, belt and crown
    for k, w in W.items():
        aud = k.startswith("AUD"); base = LOW_BASE.get(k); b = gmin(w, 0, w.L) - .35 if base is None else base; top = Y_DECK + .02 if k.startswith("GY_") else Y_COR + .02
        if aud: w.skin("STONE", 0, w.L, b, Y_BELT, H[k], 0, mul(CAST, .93)); b = Y_BELT
        w.skin("BRICK", 0, w.L, b, top, H[k]); crown(k); e0, e1 = ENDS[k]
        if base is None:
            plinth(w, 0, w.L)
            cuts = sorted((h[0], h[1]) for h in H[k] if h[2] < Y_BELT + .25 and h[3] > Y_BELT + .1); us = [0] + [v for c in cuts for v in c] + [w.L]
            for a, c in zip(us[::2], us[1::2]):
                if c - a > .05: f = Wall(w.xz(a), w.xz(c)); f.run("STONE", [(0, Y_BELT - .02), (.09, Y_BELT + .04), (.09, Y_BELT + .30), (0, Y_BELT + .38)], e0 if a == 0 else 0, e1 if c == w.L else 0, CAST)


# ------------------------------------------------------------------------------------------------ lower volumes
def low(segs, top, decks, feats={}, tint=WHITE, metal=True, drop=.42):
    """One-storey block. segs: name -> (from, to, base or None); joins with other blocks get no footing."""
    ws = {k: Wall(a, b) for k, (a, b, _) in segs.items()}; ks = list(segs)
    for i, k in enumerate(ks):
        w = ws[k]; P, Q = ks[i - 1], ks[(i + 1) % len(ks)]; near = lambda a, b: math.hypot(a[0] - b[0], a[1] - b[1]) < .3
        e0 = corner(w, Wall(segs[P][1], segs[P][0])) if near(segs[P][1], segs[k][0]) else 0; e1 = corner(w, ws[Q]) if near(segs[Q][0], segs[k][1]) else 0
        h = []; feats[k](w, h) if k in feats else None; base = segs[k][2]; b = gmin(w, 0, w.L) - .35 if base is None else base
        w.skin("BRICK", 0, w.L, b, top - .28, h, 0, tint)
        if base is None: plinth(w, 0, w.L, .16)
        c = COPING if metal else CAST; w.run("METAL" if metal else "STONE", [(0, top - .30), (.07, top - .28), (.07, top), (-.25, top)], e0, e1, c); w.run("ROOF", [(-.25, top), (-.25, top - drop)], e0, e1, mul(WHITE, .92))
    for x0, x1, z0, z1 in decks: deck(x0, x1, z0, z1, top - drop)


def deck(x0, x1, z0, z1, y, name="ROOF"):
    T(name, [(x0, y, z1), (x1, y, z1), (x1, y, z0), (x0, y, z0)], WHITE, UP)


def ribbon(cs, sill, head, n=4, pitch=1.62, floor=39.0, regs=("CLASS1", "ART", "CLASS3"), depth=3.0):
    """1953 classrooms: aluminium ribbon windows between brick piers."""
    def f(w, h):
        for i, c in enumerate(cs):
            W2 = n * pitch; u0, u1 = c - W2 / 2, c + W2 / 2; v0 = max(sill, gmax(w, u0, u1) + .45); h.append(glazing(w, (u0, u1, v0, head), n, ALU, (.36,), mull=.07, d=-.13, deep=False, sill="METAL", tint=RED53)); room(w, u0 - .5, u1 + .5, floor, head + .25, depth, regs[i % len(regs)], -.2)
    return f


def plain_door(c, yf, Wd=1.9, reg="DOOR53", roof=True):
    """Steel-framed 1953 door under a thin flat canopy."""
    def f(w, h):
        y = yf if yf else gmax(w, c - 1, c + 1) + .14; o = (c - Wd / 2, c + Wd / 2, y, y + 2.55); h.append(o); w.reveal("METAL", o, .18, ALU, sill=False); n = 2 if Wd > 1.4 else 1; lw = Wd / n
        for i in range(n): S(reg, w.r(o[0] + i * lw, o[0] + (i + 1) * lw, y, y + 2.15, -.16), sub=(0, 0, 1, 1) if i else (1, 0, 0, 1)); u = o[0] + (i + .5) * lw; w.b("METAL", u - lw * .32, u + lw * .32, y + 1.0, y + 1.06, -.16, -.09, GALV, bottom=True)
        w.b("METAL", o[0], o[1], y + 2.15, y + 2.23, -.18, -.10, ALU, ends=False, bottom=True); S("HALL", w.r(o[0], o[1], y + 2.23, y + 2.55, -.17), sub=(.2, .7, .3, .9))
        if gmin(w, *o[:2]) < y: w.b("CONC", o[0] - .3, o[1] + .3, gmin(w, *o[:2]) - .5, y, 0, 1.3, WHITE); solid(w, o[0] - .3, o[1] + .3, y - .6, y, 0, 1.3, "FLOOR")
        if roof: w.b("METAL", o[0] - .35, o[1] + .35, y + 2.68, y + 2.86, 0, 1.35, COPING, bottom=True)
    return f


def both(*fs):
    return lambda w, h: [f(w, h) for f in fs]


def build_low():
    part("Annexes"); r = SV; g = 481.30; gw = r[24][0]
    # --- 1920s gymnasium between the wings, its curved roof behind a low parapet
    def high(w, h):
        for c in (w.L - 5.6, w.L - 2.4): h.append(glazing(w, (c - 1.2, c + 1.2, 46.2, 48.9), 2, rails=(.33, .66), blinds=False)); room(w, c - 1.5, c + 1.5, 43.0, 49.4, 4.0, "GYM", sub=(.2, .2, .6, 1))
    def highs(w, h):
        for c in (5.6, 9.6): h.append(glazing(w, (c - 1.3, c + 1.3, 45.6, 48.6), 2, rails=(.33, .66), blinds=False)); room(w, c - 1.6, c + 1.6, 42.6, 49.2, 4.0, "GYM", sub=(.5, .2, .9, 1))
    low({"N": (NOTCH_S, (gw, g), Y_CAF - .6), "W": ((gw, g), r[25], None), "S": (r[25], r[27], None)}, Y_GYM, [], {"W": high, "S": highs}, metal=False, drop=Y_GYM - Y_GDECK)
    n, xa, xb = 8, gw + .25, GYM_NE[0]; sec = [(xa + (xb - xa) * i / n, Y_GDECK + 1.0 * math.sin(math.pi * i / n)) for i in range(n + 1)]
    for (a, ya), (b, yb) in zip(sec, sec[1:]): T("ROOF", [(a, ya, GYM_SE[1] - .25), (b, yb, GYM_SE[1] - .25), (b, yb, g + .2), (a, ya, g + .2)], WHITE, UP)
    for z, o in ((g + .2, (0, 0, -1)), (GYM_SE[1] - .25, (0, 0, 1))): T("ROOF", [(x, y, z) for x, y in sec] , WHITE, o)
    # --- cafeteria, kitchen, and the two small rooms on the playground side of the north wing
    def caf(w, h):
        for c in (4.4, 13.8): h.append(glazing(w, (c - 2.6, c + 2.6, 42.5, 45.6), 4, rails=(.33, .70))); room(w, c - 3.2, c + 3.2, 41.3, 46.3, 4.0, "CAFE", sub=(0, 0, .7, 1))
    def cafn(w, h): c = 16.5; h.append(glazing(w, (c - 3.2, c + 3.2, 42.5, 45.6), 5, rails=(.33, .70))); room(w, c - 3.8, c + 3.8, 41.3, 46.3, 4.0, "CAFE", sub=(.2, 0, 1, 1))
    low({"N": (r[10], r[13], None), "W": (r[13], r[16], None), "S": (r[16], r[17], None)}, Y_CAF, [(r[13][0] + .2, -1168.0, r[10][1] + .2, g + .1), (r[13][0] + .2, gw + .05, g + .05, r[16][1] - .2)], {"N": cafn, "W": both(caf, plain_door(9.1, None))})
    low({"W": (r[17], r[20], None), "S": (r[20], r[24], None)}, Y_KIT, [(r[17][0] + .2, gw + .02, r[17][1], r[20][1] - .2)], {"W": plain_door(3.2, None, 2.2), "S": lambda w, h: [h.append(glazing(w, (c - .9, c + .9, 44.6, 46.4), 2, rails=(.5,))) or room(w, c - 1.2, c + 1.2, 41.3, 46.9, 2.6, "CAFE", sub=(.7, .1, 1, 1)) for c in (3.0, 8.0)]})
    T("BRICK", [(r[17][0], Y_CAF - .5, r[17][1]), (gw, Y_CAF - .5, r[17][1]), (gw, Y_KIT, r[17][1]), (r[17][0], Y_KIT, r[17][1])], WHITE, (0, 0, -1))
    v = (-1186.0, -1179.75, 453.1, 461.10)              # in both orthos, built after the survey polygon was drawn
    low({"N": ((v[1], v[2]), (v[0], v[2]), None), "W": ((v[0], v[2]), (v[0], v[3]), None), "S": ((v[0], v[3]), (r[5][0], v[3]), None)}, Y_LOW - .35, [(v[0] + .2, v[1] + .05, v[2] + .2, v[3])], {"W": plain_door(4.0, None, 1.9)})
    low({"W": (r[5], r[6], None), "S": (r[6], r[7], None)}, Y_LOW, [(r[5][0] + .2, r[2][0] + .05, r[5][1], r[6][1] - .2)], {"W": lambda w, h: (h.append(glazing(w, (2.2, 5.1, 42.1, 43.6), 3, rails=(.4,))), room(w, 1.7, 5.6, 41.2, 43.8, 2.6, "OFFICE"))})
    T("BRICK", [(r[5][0], Y_LOW - .9, r[5][1]), (r[2][0], Y_LOW - .9, r[5][1]), (r[2][0], Y_LOW, r[5][1]), (r[5][0], Y_LOW, r[5][1])], WHITE, (0, 0, -1))
    # --- 1953 wing along SE Sherman Street
    low({"S": ((r[50][0] - 24.9, r[49][1]), r[49], None), "E": (r[49], r[50], None), "N": (r[50], r[51], None), "W": (r[51], (r[51][0], r[49][1]), None)}, Y_AE, [(r[51][0] + .2, r[50][0] - .2, r[50][1] + .2, r[49][1] - .2)],
        {"N": ribbon((4.3, 12.45, 20.6), 41.0, 43.15, floor=39.6, regs=("ART", "CLASS0", "CLASS2")), "S": both(ribbon((19.4,), 41.0, 43.15, 2, floor=39.6, regs=("ART",)), plain_door(23.2, None, 1.9, roof=False))}, RED53)
    low({"N": (r[54], r[55], None), "W": (r[55], r[58], None), "S1": (r[58], r[59], None), "J": (r[59], r[60], None), "S2": (r[60], r[62], None), "E1": (r[62], r[63], Y_AC - .5), "E2": ((r[53][0], r[53][1] + .1), r[54], None)}, Y_AW, [(r[55][0] + .2, r[53][0] - .2, r[54][1] + .2, r[60][1] - .2), (r[55][0] + .2, r[59][0] - .2, r[60][1] - .2, r[58][1] - .2)],
        {"N": ribbon([4.2 + 7.94 * i for i in range(8)], 40.15, 42.25), "S1": ribbon((5.0, 14.2), 40.15, 42.25), "S2": ribbon([4.6 + 8.2 * i for i in range(5)], 40.15, 42.25), "W": plain_door(12.0, None, 1.9)}, RED53)
    T("BRICK", [(r[62][0], Y_AC - .5, r[63][1]), (r[62][0], Y_AC - .5, r[53][1]), (r[62][0], Y_AW - .2, r[53][1]), (r[62][0], Y_AW - .2, r[63][1])], RED53, (1, 0, 0))
    low({"N": (r[52], r[53], None), "S": (r[63], r[64], None), "LW": (r[64], (r[64][0], r[0][1]), None), "LE": (r[47], r[48], None)}, Y_AC, [(r[53][0], r[48][0] - .1, r[52][1] + .2, r[63][1] - .2), (r[64][0] + .2, r[48][0] - .2, r[63][1] - .2, r[47][1])],
        {"N": plain_door(3.4, None, 2.4), "S": ribbon((4.2, 11.8), 40.9, 41.98, 4, floor=40.0, regs=("HALL",)), "LE": ribbon((3.6, 10.4), 40.9, 41.98, 2, floor=40.0, regs=("HALL",), depth=1.6), "LW": ribbon((5.0,), 40.9, 41.98, 3, floor=40.0, regs=("HALL",), depth=1.6)}, RED53)
    # --- covered ramp from the playground up to the passage
    a, b = V(-1176.4, 0, 446.0), V(-1161.3, 0, 440.9); u = unit(b - a); s = np.cross(UP, u); f = Wall((a[0], a[2]), (b[0], b[2])); L = f.L
    f.b("METAL", 0, L, 42.95, 43.13, -1.7, .1, COPING, bottom=True); f.q("METAL", 0, L, 42.95, 43.13, -1.7, COPING, True)
    for i in range(5):
        for d in (-.05, -1.55): x, z = f.xz(.4 + (L - .8) * i / 4, d); tube("STEEL", (x, dem(x, z) - .3, z), (x, 42.95, z), .05, .05, 6, GALV); mark("POLE", (x, dem(x, z), z), scale=(.2, 2.6, .2))


# ------------------------------------------------------------------------------------------------ roofs
TALL_RECTS = [(_r[32][0], _r[33][0], _r[30][1], _r[32][1]), (_r[33][0], _r[35][0], _r[36][1], _r[35][1]), (_r[33][0], _r[37][0], _r[28][1], _r[36][1]), (_r[30][0], _r[33][0], _r[28][1], _r[30][1]), (_r[27][0], _r[38][0], _r[27][1], _r[28][1]),       # x0, x1, z0, z1 of the three-storey mass
              (GYM_NE[0], _r[39][0], _r[40][1], _r[27][1]), (NOTCH_N[0], GYM_NE[0], _r[40][1], NOTCH_S[1]), (NOTCH_N[0], _r[42][0], _r[10][1], _r[40][1]), (_r[9][0], _r[43][0], _r[9][1], _r[10][1]), (_r[2][0], _r[43][0], _r[44][1], _r[9][1]), (_r[2][0], _r[46][0], _r[46][1], _r[44][1]), (_r[2][0], _r[47][0], _r[0][1], _r[46][1])]
OX = lambda px: -1179.2 + (px - 670) * .0489            # pixels of the 2024 winter ortho, corrected for the lean of the roofs
OZ = lambda py: 449.55 + (py - 172) * .0703
SOLAR = [(705, 1060, 205, 3), (705, 865, 300, 3), (905, 1085, 300, 2), (1070, 1225, 300, 3), (1145, 1240, 235, 2), (1030, 1225, 455, 2), (930, 1225, 517, 2), (1170, 1425, 650, 9), (968, 1125, 1012, 2), (1065, 1260, 1075, 5), (1120, 1260, 1235, 4), (700, 840, 1216, 3), (905, 980, 1247, 2), (697, 995, 1312, 3)]


def solar(x0, x1, z, y, tilt=.30, dep=1.60):
    """One row of panels facing south on a ballasted rack."""
    L = round((x1 - x0) / .99) * .99; x1 = x0 + L; a, b = y + .10, y + .10 + tilt; T("PV", [(x0, a, z + dep), (x1, a, z + dep), (x1, b, z), (x0, b, z)], WHITE, UP, (1, 0, 0)); T("METAL", [(x1, y, z), (x0, y, z), (x0, b, z), (x1, b, z)], GREYST, (0, 0, -1))
    for x, o in ((x0, -1), (x1, 1)): T("METAL", [(x, a, z + dep), (x, y, z), (x, b, z)], GREYST, (o, 0, 0))


def hood(px, py, y, w=1.6, d=3.0):
    """Rounded relief hood over a stair or fan room."""
    x, z = OX(px), OZ(py); n = 6; P = [(x - w / 2, y), (x - w / 2, y + .7)] + [(x - w / 2 * math.cos(math.pi * i / n), y + .7 + .45 * math.sin(math.pi * i / n)) for i in range(1, n)] + [(x + w / 2, y + .7), (x + w / 2, y)]
    for (a, b), (c, e) in zip(P, P[1:]): T("METAL", [(a, b, z + d / 2), (a, b, z - d / 2), (c, e, z - d / 2), (c, e, z + d / 2)], GALV, ((a + c) / 2 - x, (b + e) / 2 - y - .5, 0))
    for s in (-1, 1): T("METAL", [(a, b, z + s * d / 2) for a, b in P], mul(GALV, .9), (0, 0, s))


def build_roof():
    part("Roof")
    for x0, x1, z0, z1 in TALL_RECTS: deck(x0 + .01, x1 - .01, z0, z1, Y_DECK)
    for a, b, y, n in SOLAR:
        for i in range(n): solar(OX(a), OX(b), OZ(y) + 2.2 * i, Y_DECK)
    for i, (a, b) in enumerate(((370, 525), (370, 548), (370, 548))): solar(OX(a) - .9, OX(b) - .9, OZ(512 + 31 * i), Y_CAF - .42)
    for z, spans in ((423.6, ((297, 465), (500, 570), (600, 697), (720, 897))), (427.2, ((297, 547), (568, 677), (690, 895))), (432.1, ((297, 455),))):
        for a, b in spans: solar(-1269.2 + a * .1, -1269.2 + b * .1, z, Y_AW - .42, .24, 2.1)
    for px, py in ((1003, 447), (1000, 1145), (1228, 1010)): hood(px, py, Y_DECK)
    for px, py in ((920, 697), (920, 767), (920, 835), (920, 905), (828, 767), (828, 835)):        # gymnasium skylights
        x, z = OX(px), OZ(py); y = Y_GDECK + 1.0 * math.sin(math.pi * (x - _r[24][0]) / (GYM_NE[0] - _r[24][0])) - .15; box("METAL", (x, y + .22, z), (1.9, .44, 2.5), COPING, skip="bt"); glass([(x - .88, y + .46, z + 1.2), (x + .88, y + .46, z + 1.2), (x + .88, y + .46, z - 1.2), (x - .88, y + .46, z - 1.2)], UP, "HO_GlassFrost")
    for px, py, y, r, h in ((1030, 372, Y_DECK, .34, .7), (1043, 1252, Y_DECK, .34, .7), (1138, 1160, Y_DECK, .22, .9), (530, 662, Y_CAF - .42, .30, .6), (722, 508, Y_CAF - .42, .22, .6), (570, 508, Y_CAF - .42, .22, .6), (527, 762, Y_KIT - .42, .30, .7), (527, 842, Y_KIT - .42, .30, .7), (645, 842, Y_KIT - .42, .26, .9), (640, 765, Y_KIT - .42, .20, 2.6)):
        x, z = OX(px), OZ(py); tube("METAL", (x, y - .02, z), (x, y + h, z), r * .72, r * .72, 6, GALV); tube("METAL", (x, y + h, z), (x, y + h + .22, z), r, r * .45, 6, GALV, cap=True, cap0=True)
    x, z = OX(663), OZ(802); y = Y_KIT - .42; tube("STEEL", (x, y, z), (x, y + .9, z), .06, .06, 6, GREYST); tube("METAL", (x, y + .9, z), (x - .25, y + 1.25, z + .45), .12, .85, 12, GREYST); tube("METAL", (x - .24, y + 1.24, z + .44), (x, y + .92, z + .01), .84, .10, 12, mul(GREYST, .8)); box("METAL", (OX(505), y + .45, OZ(802)), (1.5, .9, 1.0), GALV)
    for x, z in ((-1151.5, 421.2), (-1151.5, 430.5), (-1163.0, 423.5)): box("METAL", (x, Y_AE + .02, z), (1.1, .9, 1.1), GALV)
    for i in range(5): x = -1236 + 12.4 * i; tube("METAL", (x, Y_AW - .44, 438.4), (x, Y_AW + .25, 438.4), .16, .16, 6, GALV); tube("METAL", (x, Y_AW + .25, 438.4), (x, Y_AW + .42, 438.4), .26, .10, 6, GALV, cap=True, cap0=True)


# ------------------------------------------------------------------------------------------------ the school grounds along 28th Place
lift = lambda x: .14 + .12 * min(1.0, max(0.0, (x + 1138.0) / 5.4))      # the walks rise to meet the city sidewalk, 26 cm over the DEM
paved = lambda x, z: dem(x, z) + lift(x)


def drape(name, x0, x1, z0, z1, cell=4.5, floor=True):
    """Paving laid on the survey ground, with an edge that reaches into the soil and one collider per cell."""
    nx, nz = max(1, round((x1 - x0) / cell)), max(1, round((z1 - z0) / cell)); xs, zs = np.linspace(x0, x1, nx + 1), np.linspace(z0, z1, nz + 1); P = lambda x, z, k=0: (x, paved(x, z) - k, z)
    for a, b in zip(xs, xs[1:]):
        for c, d in zip(zs, zs[1:]):
            T(name, [P(a, d), P(b, d), P(b, c), P(a, c)], WHITE, UP)
            if floor:
                m = V(*P((a + b) / 2, (c + d) / 2)); ex = V(*P(b, (c + d) / 2)) - V(*P(a, (c + d) / 2)); ez = V(*P((a + b) / 2, d)) - V(*P((a + b) / 2, c)); n = unit(np.cross(ez, ex)); ux = unit(ex); R = np.c_[ux, n, np.cross(ux, n)]; mark("FLOOR", m - n * .15, R, (np.linalg.norm(ex) + .02, .30, np.linalg.norm(ez) + .02))
    for a, b in zip(xs, xs[1:]):
        for z, o in ((z0, -1), (z1, 1)): T("CONC", [P(a, z), P(b, z), P(b, z, .45), P(a, z, .45)], mul(WHITE, .9), (0, 0, o))
    for c, d in zip(zs, zs[1:]):
        for x, o in ((x0, -1), (x1, 1)): T("CONC", [P(x, c), P(x, d), P(x, d, .45), P(x, c, .45)], mul(WHITE, .9), (o, 0, 0))


def flight(w, c, y1, width, land, treads, y0=None, run=.30):
    """Concrete stoop: a landing at the door and steps down to the walk. Returns its depth."""
    D = land + treads * run; y0 = paved(*w.xz(c, D + .15)) if y0 is None else y0; n = treads + 1; r = (y1 - y0) / n; a, b = c - width / 2, c + width / 2
    T("CONC", [w.p(a, y1, 0), w.p(b, y1, 0), w.p(b, y1, land), w.p(a, y1, land)], WHITE, UP, w.u)
    for i in range(n):
        d = land + i * run; lo = y1 - (i + 1) * r; w.q("CONC", a, b, lo - (.35 if i == n - 1 else 0), y1 - i * r, d, mul(WHITE, .86)); w.q("PAINT", a, b, y1 - i * r - .035, y1 - i * r, d + .004, srgb(206, 178, 60))
        if i < n - 1: T("CONC", [w.p(a, lo, d), w.p(b, lo, d), w.p(b, lo, d + run), w.p(a, lo, d + run)], WHITE, UP, w.u)
    solid(w, a, b, y1 - .30, y1, 0, land, "FLOOR")
    if treads:
        p, q = w.p(c, y1, land), w.p(c, y0, D); t = unit(q - p); m = np.cross(t, w.u); m = m if m[1] > 0 else -m; L = float(np.linalg.norm(q - p)); R = np.c_[w.u, m, np.cross(w.u, m)]; mark("FLOOR", (p + q) / 2 - m * .15, R, (width, .30, L + .04))
    return D, y0


def cheek(w, u0, u1, y, d1, low_y):
    """Side wall of a stoop with a cast cap."""
    w.b("STONE", u0, u1, low_y, y, 0, d1, mul(CAST, .9), top=False); w.b("STONE", u0 - .04, u1 + .04, y, y + .11, 0, d1 + .05, CAST, bottom=True); solid(w, u0, u1, low_y, y + .11, 0, d1)


def rail(w, u, pts, r=.022):
    """Pipe handrail on posts through (depth, foot height) points."""
    top = [w.p(u, y + .90, d) for d, y in pts]
    for (d, y), t in zip(pts, top): tube("STEEL", w.p(u, y, d), t, r, r, 5, BLACK)
    for a, b in zip(top, top[1:]): tube("STEEL", a, b, r, r, 5, BLACK)


def shrub(x, z, r, h, k=1.0):
    """Clipped foundation shrub."""
    m, n = 3, 8; y = dem(x, z) - .08; mat = "HO_RoofGround"; y0, y1 = SHEETS[mat][1]["HEDGE"]; P, uv = [], []; t0 = RNG.random() * 6
    for j in range(m):
        f = (.06, .52, .90)[j]; rr = r * (.88, 1.0, .58)[j]
        for i in range(n + 1): a = t0 + 2 * math.pi * (i % n) / n; q = rr * (1 + .10 * math.sin(3.1 * (i % n) + j * 2 + t0)); P.append((x + q * math.cos(a), y + h * f, z + q * math.sin(a))); uv.append((i / n * 2 * math.pi * r / 6.0, 1 - (y1 - 3 - (y1 - y0 - 6) * j / m) / N))
    P.append((x, y + h * 1.03, z)); uv.append((.1, 1 - (y0 + 3) / N)); e = n + 1; F = [(j * e + i + 1, j * e + i, (j + 1) * e + i, (j + 1) * e + i + 1) for j in range(m - 1) for i in range(n)] + [((m - 1) * e + i + 1, (m - 1) * e + i, len(P) - 1) for i in range(n)]
    emit(mat, P, uv, mul(WHITE, k), F, True)


def rack(x, z):
    """Inverted-U bike staple."""
    y = paved(x, z); w = .38; h = .84; P = [(z - w, y - .05), (z - w, y + h - .16), (z - w + .16, y + h), (z + w - .16, y + h), (z + w, y + h - .16), (z + w, y - .05)]
    for (a, b), (c, d) in zip(P, P[1:]): tube("METAL", (x, b, a), (x, d, c), .027, .027, 4, GALV)


def bike(x, z, col, s=1):
    """Student's bike leaned on a staple: two wheels, frame, bars and saddle."""
    y = paved(x, z); R = .33; C = [V(x, y + R, z - .52 * s), V(x, y + R, z + .52 * s)]; n = 9
    for c in C:
        for i in range(n): a, b = 2 * math.pi * i / n, 2 * math.pi * (i + 1) / n; p, q = c + R * V(0, math.sin(a), math.cos(a)), c + R * V(0, math.sin(b), math.cos(b)); tube("PAINT", p, q, .022, .022, 3, BLACK)
    bb, seat, head = V(x, y + .30, z - .08 * s), V(x, y + .78, z - .22 * s), V(x, y + .80, z + .36 * s)
    for p, q in ((bb, seat), (bb, head), (seat, head), (C[0], bb), (C[0], seat), (C[1], head)): tube("PAINT", p, q, .018, .018, 4, col)
    box("PAINT", seat + UP * .10, (.13, .05, .26), BLACK); tube("STEEL", head + UP * .14 + V(-.27, 0, 0), head + UP * .14 + V(.27, 0, 0), .014, .014, 4, BLACK); tube("STEEL", head, head + UP * .14, .014, .014, 4, BLACK)


FLAG, SIGN = (-1137.95, 472.1), (-1134.6, 511.9)        # both off the orthos
TERRACE = (-1137.55,)                                   # the paved terrace starts here, behind it a planting bed
Z_N, Z_S = min(STOOP), max(STOOP)


def build_site():
    part("Site"); w = W["AUD_E"]; face = _r[39][0]
    for c in AUD_D:                                     # the two stepped stoops in front of the auditorium doors
        D, y0 = flight(w, c, YF_AUD, 2.35, 1.20, 8); lo = gmin(w, c - 1.6, c + 1.6) - .9
        for s in (-1, 1): u = c + s * 1.35; cheek(w, u - .175, u + .175, YF_AUD + .04, D - .05, lo); rail(w, c + s * 1.06, ((.15, YF_AUD), (1.20, YF_AUD), (D - .05, y0)))
        rail(w, c, ((1.25, YF_AUD), (D - .05, y0)))
    for k, u in SIDE.items():                           # level terraces to the side doors
        v = W[k]; y = SIDE_Y[k]; D = 6.0 if k == "E1" else 2.6; f = Wall(v.xz(u - 1.75), v.xz(u + 1.75)); D, y0 = flight(f, 1.75, y, 3.5, D, 1, run=.34); f.b("CONC", 0, 3.5, y - 1.3, y - .005, 0, D - .34, mul(WHITE, .85), top=False)
        if k == "E1": cheek(f, -.25, .0, y + .42, D - .1, y - 1.5)
    x1 = -1132.62; drape("CONC", face + 3.62, x1, Z_N - 5.6, Z_N + 1.9); drape("CONC", -1146.15, face + 3.62, Z_N - 6.55, Z_N - 3.15); drape("PAVER", TERRACE[0], x1, Z_N + 1.9, Z_S - 1.75); drape("CONC", face + 3.62, x1, Z_S - 1.75, Z_S + 7.1); drape("CONC", -1142.05, face + 3.62, Z_S + 3.35, Z_S + 7.1)
    P = lambda x, z: (x, dem(x, z) + .07, z); zs = np.linspace(Z_N + 1.56, Z_S - 1.56, 5)
    for a, b in zip(zs, zs[1:]): T("MULCH", [P(face + .05, b), P(TERRACE[0], b), P(TERRACE[0], a), P(face + .05, a)], WHITE, UP)
    for i, z in enumerate(np.linspace(Z_N + 2.6, Z_S - 2.6, 6)): shrub(face + 1.35 + .25 * (i % 2), z, .78 + .12 * (i % 3), 1.15 + .25 * (i % 2), .9 + .1 * (i % 3))
    for x, z, r, h in ((-1148.0, 460.6, .85, 1.5), (-1148.0, 463.4, .8, 1.2), (-1148.2, 466.9, .95, 1.5), (-1148.1, 470.1, .8, 1.2), (-1148.1, 473.6, .9, 1.4), (-1146.8, 513.4, .9, 1.3), (-1146.8, 517.0, .8, 1.1), (-1146.8, 523.6, .95, 1.4), (-1146.7, 526.9, .8, 1.1), (-1156.7, 537.7, 1.0, 2.4), (-1148.4, 537.6, .95, 1.7)): shrub(x, z, r, h); mark("PROP", (x, dem(x, z) + h / 2, z), scale=(1.3 * r, h, 1.3 * r))
    # --- bike racks and concrete benches, where the 2024 winter ortho has them
    for i in range(8): x, z = -1136.3 + 1.9 * (i // 4), 488.9 + 1.25 * (i % 4); rack(x, z); mark("PROP", (x, paved(x, z) + .42, z), scale=(.12, .84, .82))
    for x, z, c, s in ((-1136.18, 489.0, srgb(40, 96, 160), 1), (-1134.28, 491.5, srgb(176, 42, 40), -1)): bike(x, z, c, s)
    for x, z, sx, sz in ((-1135.0, 495.7, 1.9, .55), (-1136.4, 497.9, .55, 1.7), (-1135.0, 500.2, 1.9, .55)): y = paved(x, z); box("CONC", (x, y + .41, z), (sx, .11, sz), WHITE, skip=""); [box("CONC", (x + (sx * .36 * s if sx > sz else 0), y + .16, z + (sz * .36 * s if sz > sx else 0)), (.24, .40, .40) if sx > sz else (.40, .40, .24), mul(WHITE, .85), skip="bt") for s in (-1, 1)]; mark("PROP", (x, y + .23, z), scale=(sx, .46, sz))
    # --- flagpole: 11.6 m, from the length of its winter shadow
    x, z = FLAG; y = dem(x, z); tube("CONC", (x, y - .2, z), (x, y + .22, z), .55, .50, 10, WHITE, cap=True); tube("METAL", (x, y + .2, z), (x, y + 11.6, z), .075, .035, 8, OFFW); tube("METAL", (x, y + 11.58, z), (x, y + 11.68, z), .05, .11, 8, srgb(206, 168, 70)); tube("METAL", (x, y + 11.68, z), (x, y + 11.80, z), .11, .02, 8, srgb(206, 168, 70), cap=True); mark("POLE", (x, y, z), scale=(.3, 11.6, .3)); part("Signage"); n = 7; L, Hh = 2.28, 1.20
    Q = [(x + .06 + L * i / n * .97, .16 * math.sin(i * 1.15) * (i / n) ** .6, -.10 * (i / n) ** 1.5) for i in range(n + 1)]
    for i in range(n):
        (a, da, sa), (b, db, sb) = Q[i], Q[i + 1]; t = y + 11.45; q = [(a, t - Hh + sa, z + da), (b, t - Hh + sb, z + db), (b, t + sb, z + db), (a, t + sa, z + da)]; S("FLAG", q, sub=(i / n, 0, (i + 1) / n, 1)); S("FLAG", [q[1], q[0], q[3], q[2]], mul(WHITE, .85), sub=((i + 1) / n, 0, i / n, 1))
    # --- readerboard on the lawn, set at an angle to the street as its shadow shows
    x, z = SIGN; u = unit(V(.65, 0, .76)); a, b = V(x, 0, z) + u * 1.25, V(x, 0, z) - u * 1.25; f = Wall((a[0], a[2]), (b[0], b[2])); y = max(dem(*f.xz(t)) for t in (0, 2.5)) + .72; h = 2.5 * 640 / 1152
    f.b("PAINT", -.07, 2.57, y - .07, y + h + .07, -.15, .15, MAROON, bottom=True); g = Wall(f.xz(2.5), f.xz(0)); g.q("PAINT", -.07, 2.57, y - .07, y + h + .07, .15, MAROON); [S("READER", k.r(0, 2.5, y, y + h, .158)) for k in (f, g) if BRIEF_ADDITIONS]
    for t in (.35, 2.15): f.b("STONE", t - .20, t + .20, y - 1.6, y - .07, -.17, .17, CAST, top=False); g.q("STONE", 2.5 - t - .20, 2.5 - t + .20, y - 1.6, y - .07, .17, CAST)
    f.b("STONE", -.2, 2.7, y + h + .07, y + h + .17, -.22, .22, CAST, bottom=True); g.q("STONE", -.2, 2.7, y + h + .07, y + h + .17, .22, CAST); solid(f, -.1, 2.6, y - .9, y + h + .17, -.2, .2, "PROP")
    for k, u in SIDE.items(): v = W[k]; S("NOTICE", v.r(u + 1.55, u + 1.95, SIDE_Y[k] + 1.25, SIDE_Y[k] + 1.75, .012))


# ------------------------------------------------------------------------------------------------ colliders
def colliders():
    bx = lambda x0, x1, z0, z1, y: mark("BOX", ((x0 + x1) / 2, (Y_SKIRT + y) / 2, (z0 + z1) / 2), scale=(x1 - x0, y - Y_SKIRT, z1 - z0)); r = SV
    for q in TALL_RECTS: bx(*q, Y_TOP)
    bx(r[24][0], GYM_NE[0], NOTCH_S[1], r[25][1], Y_GYM); bx(r[13][0], NOTCH_N[0], r[10][1], NOTCH_S[1], Y_CAF); bx(r[13][0], r[24][0], NOTCH_S[1], r[16][1], Y_CAF); bx(r[17][0], r[24][0], r[17][1], r[20][1], Y_KIT); bx(r[5][0], r[2][0], r[5][1], r[6][1], Y_LOW); bx(-1186.0, r[2][0], 453.1, r[5][1], Y_LOW - .35)
    bx(r[51][0], r[50][0], r[50][1], r[49][1], Y_AE); bx(r[55][0], r[53][0], r[54][1], r[60][1], Y_AW); bx(r[55][0], r[59][0], r[60][1], r[58][1], Y_AW); bx(r[53][0], r[48][0], r[52][1], r[63][1], Y_AC); bx(r[64][0], r[47][0], r[63][1], r[0][1], Y_AC)


def build():
    build_school(); build_low(); build_roof(); build_site(); colliders(); clean(); return check_geometry()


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


FONTS = {"sans": ["Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"], "narrow": ["Arial Narrow Bold.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"],
         "serif": ["Times New Roman Bold.ttf", "Georgia Bold.ttf", "DejaVuSerif-Bold.ttf", "timesbd.ttf"]}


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
        """Shaded round thing: globe lamp, clock, stool, bowl."""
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
    s = Sheet(SREG); stone = (226, 216, 194)
    # --- frieze: letters cut into cast stone, so they live in the height field as much as in the colour
    s.use("FRIEZE", stone); s.grain(.16, 5); s.rect(0, 0, s.w, 5, (176, 166, 146), 0, .2); s.rect(0, s.ht - 5, s.w, 5, (176, 166, 146), 0, .2); m = s.text("serif", "HOSFORD MIDDLE SCHOOL", 50, 32, s.w - 100, 96, .07); s.H[:] = .62; s.paint(np.roll(np.roll(m, 3, 0), 3, 1) * (1 - m), (246, 240, 224)); s.paint(m, (104, 94, 78), 0, .08); s.R[:] = .85
    s.use("VENT", (70, 66, 60)); [(s.rect(14, y, 292, 11, (112, 104, 92), 0, .9), s.rect(14, y + 11, 292, 11, (22, 20, 20), 0, .1)) for y in range(12, 176, 22)]
    # --- readerboard: maroon header, changeable black letters on lit white rails
    s.use("READER", (112, 30, 34), .35); W, H = s.w, s.ht; s.paint(s.text("serif", "HOSFORD MIDDLE SCHOOL", 50, 44, W - 100, 92, .03), (250, 246, 236), .9); s.paint(s.text("sans", "PORTLAND PUBLIC SCHOOLS", 320, 148, W - 640, 30, .08), (236, 214, 180), .7); s.rect(36, 204, W - 72, H - 244, (246, 244, 234), .85)
    for i, t in enumerate(("WELCOME", "2303 SE 28TH PL", "GRADES 6 - 8")): y = 222 + 124 * i; s.rect(36, y + 104, W - 72, 4, (196, 194, 186), .5); s.paint(s.text("narrow", t, 90, y + 8, W - 180, 84, .05), (24, 24, 26), .02)
    # --- relief panel over the auditorium doors: open book, torch and laurel in a shield
    s.use("RELIEF", stone); W, H = s.w, s.ht; s.grain(.14, 6); s.H[:] = .30; s.R[:] = .85
    def raised(m, k=1.0, z=.8): s.paint(np.roll(np.roll(m, 7, 0), 7, 1) * (1 - m), (150, 140, 120)); s.paint(m, np.array(stone) * k, 0, z)
    fl = lambda *p: fill((H, W), [p]); raised(np.clip(s.rrect(24, 24, W - 48, H - 48, 18) - s.rrect(48, 48, W - 96, H - 96, 10), 0, 1), 1.04, .7)
    raised(fl((W / 2 - 150, 120), (W / 2 + 150, 120), (W / 2 + 150, 350), (W / 2 + 96, 450), (W / 2, 520), (W / 2 - 96, 450), (W / 2 - 150, 350)), 1.02, .55)
    for q in (-1, 1):
        raised(fl((W / 2, 300), (W / 2 + q * 116, 270), (W / 2 + q * 116, 376), (W / 2, 406)), 1.10, .85); [s.line(W / 2 + q * 18, 322 + 20 * i - 2, W / 2 + q * 100, 300 + 20 * i, 3, (176, 164, 140)) for i in range(4)]
        for i in range(11): a = .25 + i * .24; x, y = W / 2 + q * (70 + 190 * math.sin(a)), 560 - 190 * (1 - math.cos(a)); t = a + .5; raised(fl(*[(x + q * (26 * math.cos(t) * u - 9 * math.sin(t) * v), y - 26 * math.sin(t) * u - 9 * math.cos(t) * v) for u, v in ((-1, 0), (0, 1), (1, 0), (0, -1))]), 1.08, .8)
    raised(fl((W / 2 - 15, 276), (W / 2 + 15, 276), (W / 2 + 9, 206), (W / 2 - 9, 206)), 1.06, .85); raised(fl((W / 2 - 22, 206), (W / 2 + 22, 206), (W / 2 + 15, 176), (W / 2 + 3, 138), (W / 2 - 4, 170), (W / 2 - 17, 158)), 1.14, .95)
    # --- flag
    s.use("FLAG", (246, 244, 240)); W, H = s.w, s.ht; [s.rect(0, H * i / 13, W, H / 13 + 1, (178, 34, 52) if i % 2 == 0 else (246, 244, 240)) for i in range(13)]; cw, ch = W * .40, H * 7 / 13; s.rect(0, 0, cw, ch, (44, 48, 96))
    for r in range(9):
        for c in range(6 if r % 2 == 0 else 5): x, y = cw * (2 * c + 1 + r % 2) / 12, ch * (r + 1) / 10; s.paint(fill((H, W), [[(x + (13 if k % 2 == 0 else 5.2) * math.sin(k * math.pi / 5), y - (13 if k % 2 == 0 else 5.2) * math.cos(k * math.pi / 5)) for k in range(10)]], 2), (250, 250, 248))
    # --- doors: maroon panelled leaf of 1925 with a wired, warm-lit light, and the glazed steel leaf of 1953
    s.use("DOOR", (112, 30, 34)); W, H = s.w, s.ht; s.grain(.10, 8); s.rect(0, 0, 6, H, (52, 14, 16), 0, .1); s.rect(W - 6, 0, 6, H, (52, 14, 16), 0, .1)
    for x in (56, 206): s.rect(x - 8, 62, 138, 326, (82, 20, 24), 0, .2); s.rect(x, 70, 122, 310, (232, 200, 144), .75, .3); [s.rect(x, 70 + 62 * i, 122, 2, (160, 130, 90), .4) for i in range(1, 5)]; [s.rect(x + 30 * i, 70, 2, 310, (160, 130, 90), .4) for i in range(1, 4)]
    s.rect(48, 486, 288, 180, (84, 22, 26), 0, .2); s.rect(60, 498, 264, 156, (120, 34, 38), 0, .6); s.rect(20, H - 92, W - 40, 72, (176, 160, 110), 0, .6); s.rect(330, 400, 30, 64, (196, 176, 120), 0, .9); s.R[:] = .42
    s.use("DOOR53", (150, 154, 156)); s.rect(0, 0, 6, H, (70, 72, 74), 0, .1); s.rect(42, 48, W - 84, H - 190, (40, 44, 46)); s.rect(50, 56, W - 100, H - 206, (226, 206, 160), .6); s.rect(50, 360, W - 100, 190, (196, 176, 136), .45); s.line(70, 90, 210, H - 190, 12, (244, 232, 200), .75); s.rect(20, H - 110, W - 40, 88, (186, 190, 192), 0, .7); s.R[:] = .35
    s.use("NOTICE", (246, 246, 242)); s.rect(0, 0, s.w, 84, (112, 30, 34)); s.paint(s.text("sans", "VISITORS", 30, 20, 260, 44), (250, 248, 242)); [s.paint(s.text("sans", t, 30, 116 + 56 * i, 260, 32), (30, 30, 34)) for i, t in enumerate(("PLEASE CHECK IN", "AT THE OFFICE", "TOBACCO FREE", "GUN FREE", "SCHOOL ZONE"))]
    for n, i in SWATCH.items():
        c = {"white": (250, 250, 246), "warm": (255, 226, 176), "amber": (255, 170, 70), "red": (236, 28, 40), "black": (14, 14, 16)}[n]; k = (slice(SW_Y, SW_Y + 64), slice(i * 64, i * 64 + 64)); s.a[k] = np.array(c) / 255; s.e[k] = np.array(c) / 255 * (n != "black")
    return np.clip(s.a, .004, 1), normal_from(s.h, 2.5), np.dstack([np.ones((N, N)), s.r, np.zeros((N, N))]), np.clip(s.e, 0, 1)


# ------------------------------------------------------------------------------------------------ interior sheet
LABELS = [(206, 60, 48), (236, 186, 60), (52, 128, 84), (238, 232, 216), (40, 92, 160), (232, 126, 50), (110, 76, 150), (150, 54, 60), (84, 62, 48), (90, 168, 176)]
pick = lambda g: LABELS[int(g.integers(len(LABELS)))]


def pinboard(s, g, x, y, w, h, n, em=.5):
    """Cork board with a border and student work pinned to it."""
    s.rect(x, y, w, h, pick(g), em); s.rect(x + 5, y + 5, w - 10, h - 10, (198, 160, 112), em)
    for _ in range(n):
        a, b = int(g.integers(20, 40)), int(g.integers(22, 44)); u, v = x + 8 + g.random() * max(1, w - a - 16), y + 8 + g.random() * max(1, h - b - 16); s.rect(u, v, a, b, (246, 244, 236), em); s.rect(u + 3, v + 3, a - 6, b * .5, pick(g), em); s.rect(u + 3, v + b * .66, a - 8, 2, (90, 90, 94), em)


def books(s, g, x, y, w, h, rows, em=.42):
    s.rect(x, y, w, h, (112, 76, 46), .25); rh = h / rows
    for r in range(rows):
        s.rect(x + 4, y + r * rh + 4, w - 8, rh - 9, (48, 34, 26), .12); u = x + 6
        while u < x + w - 14: a = int(g.integers(4, 10)); b = int(g.integers(int(rh * .5), max(int(rh * .5) + 1, int(rh - 10)))); s.rect(u, y + (r + 1) * rh - 5 - b, a, b, np.array(pick(g)) * g.uniform(.6, 1.0), em); u += a + 1


def desks(s, g, y, h, n, em=.34):
    """A row of desks and chairs seen from the window side."""
    for i in range(n): w = s.w / n; x = i * w + w * .12; s.rect(x, y, w * .70, h * .14, (206, 172, 122), em); [s.rect(u, y + h * .14, 3, h * .8, (120, 122, 126), em * .6) for u in (x + 4, x + w * .66)]; s.rect(x + w * .16, y - h * .32, w * .34, h * .30, ((44, 84, 142), (150, 52, 48), (52, 110, 78))[i % 3], em); s.rect(x + w * .2, y + h * .36, w * .30, h * .10, ((44, 84, 142), (150, 52, 48), (52, 110, 78))[i % 3], em)


def classroom(s, g, v):
    W, H = s.w, s.ht; wall = ((238, 226, 196), (222, 230, 216), (240, 220, 190), (226, 228, 224))[v]; yy = np.mgrid[0:H, 0:W][0] / H; s.rect(0, 0, W, H, wall, .52); s.A[:] *= (1.05 - .16 * yy)[..., None]; s.rect(0, H - 104, W, 8, (126, 86, 52), .3); s.rect(0, H - 12, W, 12, (96, 66, 42), .25)
    bx, bw = (96, 250) if v % 2 == 0 else (160, 270); green = v in (0, 3); s.rect(bx - 6, 82, bw + 12, 112, (150, 108, 66), .35); s.rect(bx, 88, bw, 98, (44, 78, 62) if green else (248, 250, 250), .35 if green else .7); ink = (226, 232, 222) if green else (36, 72, 150)
    for i in range(5): s.line(bx + 14, 102 + 17 * i, bx + bw * g.uniform(.35, .8), 102 + 17 * i + g.uniform(-2, 2), 3, ink if i % 2 else pick(g), .5)
    s.rect(bx, 190, bw, 5, (176, 136, 90), .4); pinboard(s, g, 8, 70, 76, 120, 6); pinboard(s, g, bx + bw + 16, 70, W - bx - bw - 26, 120, 9)
    s.ball(bx + bw / 2, 46, 18, 18, (250, 250, 246), .7, 0, .95); s.line(bx + bw / 2, 46, bx + bw / 2, 34, 2, (20, 20, 20), .1); s.line(bx + bw / 2, 46, bx + bw / 2 + 9, 50, 2, (20, 20, 20), .1)
    if v == 1: books(s, g, 20, H - 132, 130, 118, 3)
    if v == 2: [s.rect(20 + 62 * i, 20, 54, 38, pick(g), .5) for i in range(7)]; s.rect(W - 128, H - 150, 108, 136, (206, 178, 132), .36); s.line(W - 74, H - 150, W - 74, H - 14, 2, (120, 92, 60), .2)
    if v == 3: s.ball(44, H - 126, 24, 24, (60, 130, 190), .5, .3, .6); s.ball(50, H - 132, 9, 7, (110, 160, 80), .5, 0, .7); s.rect(40, H - 102, 8, 12, (90, 70, 50), .2)
    s.rect(W * .58, H - 96, 110, 10, (150, 104, 62), .34); s.rect(W * .60, H - 86, 100, 56, (128, 88, 54), .28); desks(s, g, H - 58, 54, 6)


def tex_interior():
    s = Sheet(IREG); g = np.random.default_rng(2303); rows = SHEETS["HO_Interior"][1]
    for k, (h, hm, wm, _) in IBANDS.items():
        r = slice(*rows[k]); fine, mid = noise(h, N, hm, wm, .3, 6, seed=41 + h), noise(h, N, hm, wm, 1.3, .2, seed=42 + h); y, x = np.mgrid[0:h, 0:N]
        if k == "FLOOR": a = np.array([.60, .52, .40]) * (.82 + .26 * mid + .12 * fine)[..., None]; j = (x % 32 < 1) | (y % 16 < 1); a[j] *= .78; a[((x // 32 + y // 16) % 2) == 0] *= .93; e, ro = .24, .28
        elif k == "CEIL": a = np.array([.84, .82, .76]) * (.94 + .10 * fine)[..., None]; a[(x % 52 < 2) | (y % 26 < 1)] *= .72; e, ro = .55, .9
        elif k == "PLASTER": a = np.array([.86, .79, .64]) * (.96 + .08 * mid)[..., None]; e, ro = .46, .85
        else: gr = noise(h, N, hm * 14, wm * .6, 1.0, .5, seed=44); a = np.array([.60, .40, .22]) * (.72 + .5 * gr)[..., None]; a[(x % 170) < 2] *= .6; e, ro = .30, .45
        s.a[r] = a; s.e[r] = a * e; s.r[r] = ro; s.h[r] = .5 + .2 * (fine - .5)
    for v in range(4): s.use(f"CLASS{v}"); classroom(s, g, v)
    # --- auditorium: proscenium, maroon curtain, raked seats, wall sconces
    s.use("AUD", (224, 200, 158), .50); W, H = s.w, s.ht; yy, xx = np.mgrid[0:H, 0:W]; s.rect(0, 0, W, 26, (190, 160, 116), .5); s.rect(262, 62, 500, 210, (196, 158, 92), .5); k = (slice(78, 262), slice(280, 744)); fold = .62 + .38 * np.cos(xx[k] / 7.5); s.A[k] = np.array([.50, .09, .11]) * fold[..., None]; s.M[k] = s.A[k] * .55
    s.rect(280, 78, 464, 26, (176, 132, 60), .5); s.rect(400, 104, 224, 158, (246, 224, 176), .7); s.rect(400, 226, 224, 36, (150, 104, 62), .5); s.rect(470, 176, 84, 50, (36, 30, 30), .2); s.rect(262, 262, 500, 16, (136, 92, 54), .35)
    for x in (60, 140, 200, 824, 884, 964): s.rect(x - 15, 84, 30, 150, (236, 214, 174), .55); s.ball(x, 128, 9, 16, (255, 226, 166), 1.0, 0, .95)
    for r in range(5):
        for i in range(34 - r * 2): w = W / (34 - r * 2); y = 284 + r * 20; s.rect(i * w + 2, y, w - 4, 24, np.array((132, 44, 42)) * (.7 + .09 * r), .30); s.rect(i * w + 2, y, w - 4, 4, (176, 128, 76), .32)
    # --- cafeteria: long tables with round stools, serving line behind
    s.use("CAFE", (236, 226, 200), .52); W, H = s.w, s.ht; s.rect(0, 0, W, 20, (250, 244, 226), .8); s.rect(0, 190, W, 10, (112, 30, 34), .4); s.rect(60, 84, 420, 96, (178, 182, 184), .5); s.rect(70, 94, 400, 46, (250, 232, 190), .9); [s.ball(100 + 42 * i, 132, 15, 9, pick(g), .6, .2, .7) for i in range(9)]; pinboard(s, g, 540, 60, 300, 120, 22); s.rect(880, 54, 100, 150, (150, 110, 70), .35); s.rect(892, 66, 76, 56, (250, 226, 170), .8)
    for r in range(3):
        for i in range(3): x, y, w = 24 + i * 340 + r * 22, 236 + r * 48, 280; s.rect(x, y, w, 10, (206, 190, 160), .42); [s.ball(x + 18 + 41 * k, y + 24, 13, 7, ((44, 84, 142), (150, 52, 48), (210, 160, 50))[r], .36, .2, .7) for k in range(7)]; [s.rect(x + k, y + 10, 4, 34, (90, 92, 96), .2) for k in (30, w - 34)]
    # --- corridor: steel lockers, classroom doors, a row of schoolhouse globes
    s.use("HALL", (238, 222, 184), .55); W, H = s.w, s.ht; s.rect(0, 0, W, 30, (248, 240, 220), .7); s.rect(0, H - 26, W, 26, (134, 96, 60), .3)
    for i in range(44): x = i * W / 44; s.rect(x + 1, 130, W / 44 - 2, 194, (92, 40, 42) if (i // 11) % 2 == 0 else (60, 88, 110), .36); [s.rect(x + 6, 140 + 5 * q, 11, 2, (36, 24, 26), .1) for q in range(4)]; s.rect(x + 16, 222, 3, 12, (196, 196, 190), .4)
    for x in (236, 740): s.rect(x - 6, 92, 92, 234, (122, 82, 48), .32); s.rect(x, 98, 80, 228, (156, 108, 64), .34); s.rect(x + 12, 110, 56, 80, (252, 232, 186), .85)
    [s.ball(64 + 128 * i, 62, 19, 17, (255, 240, 206), 1.0, 0, .95) for i in range(8)]; pinboard(s, g, 380, 62, 200, 56, 9); [s.rect(20 + 60 * i, 96, 40, 24, pick(g), .5) for i in range(3)]
    # --- library bay: shelves, reading posters
    s.use("LIB", (238, 224, 190), .52); W, H = s.w, s.ht; s.rect(0, 0, W, 20, (250, 244, 226), .7); s.rect(0, H - 22, W, 22, (122, 84, 52), .28); [books(s, g, 20 + 200 * i, 130, 184, 196, 4) for i in range(5)]; [pinboard(s, g, 40 + 250 * i, 32, 150, 84, 5) for i in range(4)]
    s.use("GYM", (226, 206, 168), .48); W, H = s.w, s.ht; s.rect(0, 196, W, 8, (112, 30, 34), .4); s.rect(0, 204, W, 76, (112, 30, 34), .22); s.rect(0, H - 40, W, 40, (206, 158, 96), .42); s.rect(440, 40, 150, 92, (248, 248, 244), .6); s.rect(486, 76, 58, 42, (206, 50, 40), .5); s.rect(491, 81, 48, 32, (248, 248, 244), .6); s.rect(484, 128, 62, 6, (226, 96, 40), .6); [s.line(488 + 9 * i, 134, 496 + 6.5 * i, 168, 2, (246, 246, 242), .5) for i in range(7)]; [s.rect(x, 20, 90, 54, pick(g), .45) for x in (60, 180, 740, 860)]
    s.use("ART", (232, 232, 222), .52); W, H = s.w, s.ht; [pinboard(s, g, 14 + 166 * i, 36, 150, 130, 11) for i in range(3)]; s.rect(0, 190, W, 12, (176, 142, 98), .4); s.rect(0, 202, W, 62, (206, 196, 176), .34); [s.rect(12 + 22 * i, 190 - 10 - i % 4 * 5, 13, 10 + i % 4 * 5, pick(g), .5) for i in range(22)]; desks(s, g, H - 46, 42, 5)
    s.use("OFFICE", (236, 226, 204), .55); W, H = s.w, s.ht; s.rect(30, 60, 130, 96, (150, 110, 70), .3); s.rect(38, 68, 114, 80, (90, 140, 170), .6); books(s, g, 330, 60, 160, 210, 4); s.rect(0, 214, 300, 12, (176, 132, 84), .4); s.rect(0, 226, 300, 80, (146, 104, 64), .3); s.rect(190, 166, 62, 44, (26, 28, 32), .1); s.rect(195, 171, 52, 34, (130, 190, 220), .8)
    # --- roller blind: pale linen with the daylight showing its slats
    s.use("BLIND", (236, 226, 200), .34); y, x = np.mgrid[0:s.ht, 0:s.w]; k = (.94 + .06 * noise(s.ht, s.w, 1, 12, .5, 4, seed=91)) * np.where(y > s.ht - 8, .72, 1); s.A[:] *= k[..., None]; s.M[:] *= k[..., None]; s.R[:] = .9
    return np.clip(s.a, .004, 1), normal_from(s.h, 1.6), np.dstack([np.ones((N, N)), s.r, np.zeros((N, N))]), np.clip(s.e, 0, 1)


# ------------------------------------------------------------------------------------------------ brick, trim and ground sheets
def ramp(t, *cols):
    """Blend through sRGB byte colours with t in 0..1."""
    C = np.array(cols, float) / 255; t = np.clip(t, 0, 1) * (len(C) - 1); i = np.minimum(t.astype(int), len(C) - 2); f = (t - i)[..., None]; return C[i] * (1 - f) + C[i + 1] * f




BRICK_TONES = ((154, 110, 74), (186, 140, 96), (204, 160, 112), (218, 176, 128), (232, 198, 152))


def tex_brick():
    """48 courses of buff wire-cut brick, 16 to the row, a few flashed dark, in pale lime-grey joints."""
    g = np.random.default_rng(1925); R, C = 48, 16; y, x = np.mgrid[0:N, 0:N] + .5; r = (y / N * R).astype(int); xs = (x / N * C + (r % 2) * .5) % C; c = xs.astype(int); fx, fy = xs - c, y / N * R - r
    ex, ey = np.minimum(fx, 1 - fx) * N / C, np.minimum(fy, 1 - fy) * N / R; e = np.minimum(ex, ey) - 2.9; j = np.clip(1 - e, 0, 1); r1, r2 = g.random((R, C))[r, c], g.random((R, C))[r, c]
    fine, mid, drag = noise(N, N, 3.25, 3.25, .3, 30, seed=1), noise(N, N, 3.25, 3.25, 1.2, .3, seed=2), noise(N, N, 3.25, 3.25 * 7, .6, 6, seed=3)
    a = ramp(.14 + .70 * r1 + .40 * (mid - .5), *BRICK_TONES) * (.84 + .20 * fine + .12 * drag)[..., None]; a[r2 > .96] *= np.array([.76, .70, .68]); a[r2 < .03] *= 1.10
    a = a * (1 - j[..., None]) + np.array([.60, .55, .46]) * (.82 + .30 * fine)[..., None] * j[..., None]; a *= (.95 + .10 * mid)[..., None]
    h = np.clip(e / 4, 0, 1) * (.72 + .12 * r2) + .16 * drag + .10 * fine; return a, h, .80 + .12 * j + .06 * (fine - .5), np.zeros((N, N))


def trim_band(k, h, hm, wm):
    """albedo, height, roughness, metal for one trim band."""
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 100 + 17 * s + len(k) * 7 + ord(k[0])); fine, mid = n(.3, 20, s=1), n(1.2, .4, s=2); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N))
    if k == "STONE":                                    # cast-stone ashlar: blocks 1 m by 560 mm, fine aggregate, faint joints
        c = y // 144; xs = (x + 128 * (c % 2)) % 256; jt = np.clip(1.8 - np.minimum(np.minimum(xs, 256 - xs), np.minimum(y % 144, 144 - y % 144)), 0, 1); tone = np.random.default_rng(7).random((8, 8))[c, ((x + 128 * (c % 2)) // 256) % 8]; a = (.91 + .05 * mid + .08 * (fine - .5) + .05 * tone) * (1 - .20 * jt); return np.dstack([a, a * .995, a * .98]), .6 * fine + .3 * mid - .6 * jt, .84 + .06 * mid, 0
    if k == "SOLDIER":                                  # bricks on end
        g = np.random.default_rng(9); xs = x / N * 48; c = xs.astype(int); e = np.minimum(np.minimum(xs - c, 1 - xs + c) * N / 48 - 2.9, np.minimum(y, h - y) - 3.5); j = np.clip(1 - e, 0, 1); a = ramp(.14 + .70 * g.random(48)[c] + .4 * (mid - .5), *BRICK_TONES) * (.84 + .3 * fine)[..., None]
        return a * (1 - j[..., None]) + np.array([.58, .53, .44]) * j[..., None], np.clip(e / 4, 0, 1) * .8 + .15 * fine, .82 + .1 * j, 0
    if k == "STEEL": a = one * (.90 + .14 * (mid - .3)); return np.dstack([a] * 3), .5 + .1 * fine, .46 + .16 * mid, .35
    if k == "METAL": a = one * (.90 + .12 * mid); return np.dstack([a] * 3), .5 * one, .36 + .18 * mid, .55
    if k == "PAINT": a = .92 + .08 * mid + .04 * (fine - .5); return np.dstack([a] * 3), .5 + .1 * fine, .48 + .12 * mid, 0
    if k == "PV":                                       # eight framed modules of 6 x 10 dark cells
        px, py = x % 256, y; fr = (np.minimum(px, 256 - px) < 5) | (np.minimum(py, h - py) < 6); cx, cy = (px - 8) % 40, (py - 10) % 30; cell = (np.minimum(cx, 40 - cx) > 1) & (np.minimum(cy, 30 - cy) > 1); bus = np.abs(cx - 13) < .6; bus |= np.abs(cx - 27) < .6
        a = np.where(cell[..., None], np.array([.028, .045, .105]) * (.8 + .5 * mid)[..., None], np.array([.16, .18, .22])); a[bus & cell] = (.14, .16, .20); a[fr] = (.62, .63, .65); return a, np.where(fr, .8, .4), np.where(fr, .4, .16), np.where(fr, .6, 0)
    a = (.66 + .10 * mid + .14 * (fine - .5)) * (1 - .18 * np.clip(y / h * 2 - 1.1, 0, 1)); return np.dstack([a, a * .985, a * .95]), .5 * fine + .3 * mid, .92 * one, 0      # PLINTH


def ground_band(k, h, hm, wm):
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 300 + 13 * s + ord(k[0])); fine, mid = n(.25, 30, s=1), n(1.3, .3, s=2); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N))
    if k == "CONC":                                     # 1.5 m flags with tooled joints, gum and stains
        g = np.maximum(np.clip(1 - (np.minimum(x % 512, 512 - x % 512) - 2) / 2, 0, 1), np.clip(1 - (np.minimum(y % (h / 2), h / 2 - y % (h / 2)) - 1.5) / 1.5, 0, 1)); a = .60 + .10 * (mid - .5) + .14 * (fine - .5); a = np.where(n(.0, 6, 13, 3) > .96, a * .8, a) * (1 - .45 * g); return np.dstack([a, a * .97, a * .91]), .4 * fine + .3 * mid - .9 * g, .90 - .06 * mid, 0
    if k == "ROOF":                                     # white-grey single-ply membrane: welded laps, ponding marks
        d = np.clip((n(1.3, .10, 3, 3) - .55) * 3.0, 0, 1); lap = np.clip(1 - np.abs(x % 204.8 - 102) / 1.5, 0, 1); a = .76 - .08 * d * (.6 + .6 * fine) - .10 * lap + .04 * (fine - .5); return np.dstack([a, a, a * .985]), .2 * fine + .5 * lap - .2 * d, .62 + .25 * d, 0
    if k == "HEDGE":                                    # clipped evergreen: leaf clusters, dark gaps
        lf, cl = n(.15, 9, 60, 4), n(.8, 2, 9, 5); t = np.clip(.5 + 1.5 * (lf - .5) + 1.1 * (cl - .5), 0, 1); a = ramp(t, (22, 34, 16), (48, 74, 32), (78, 108, 48), (118, 142, 72)); return a, t, .88 * one, 0
    if k == "MULCH": t = np.clip(.5 + 1.7 * (n(.1, 14, 70, 6) - .5) + .6 * (mid - .5), 0, 1); return ramp(t, (44, 30, 22), (86, 60, 42), (128, 94, 66)), t, .96 * one, 0
    xs, ys = x / N * 20, y / h * 10; row = ys.astype(int) % 2; u = (xs + .5 * row) % 1; v = ys % 1; c = np.minimum(np.minimum(u, 1 - u) * 102, np.minimum(v, 1 - v) * 38); j = np.clip(2 - c, 0, 1); a = (.58 + .14 * mid + .12 * fine) * (1 - .42 * j); return np.dstack([a, a * .94, a * .84]), .5 * fine - .8 * j, .92 * one, 0      # PAVER


def sheet(mat, fn, ks):
    al, nr, om = np.zeros((N, N, 3)), np.zeros((N, N, 3)), np.ones((N, N, 3)); bands, rows = SHEETS[mat]
    for k, (h, hm, wm, _) in bands.items():
        r = slice(*rows[k]); t = fn(k, h, hm, wm); al[r] = np.clip(t[0], .004, 1); nr[r] = normal_from(t[1], ks.get(k, 1.6)); om[r, :, 0] = np.clip(.72 + .5 * blur(t[1], 2), .6, 1); om[r, :, 1] = np.clip(t[2], .05, 1); om[r, :, 2] = t[3]
    return al, nr, om



def textures():
    """Material -> (albedo, normal, ORM[, emission]), every sheet 2048 x 2048."""
    a, h, r, m = tex_brick(); brick = (np.clip(a, .004, 1), normal_from(h, 2.8), np.dstack([np.clip(.68 + .42 * blur(h, 2), .6, 1), np.clip(r, .05, 1), m]))
    return {"HO_Brick": brick, "HO_TrimStone": sheet("HO_TrimStone", trim_band, {"PAINT": .4, "STEEL": .5, "METAL": .4, "SOLDIER": 2.6, "STONE": 1.0, "PV": .8}), "HO_RoofGround": sheet("HO_RoofGround", ground_band, {"HEDGE": 4.0, "MULCH": 3.0}), "HO_Interior": tex_interior(), "HO_Signage": tex_signage()}


# ------------------------------------------------------------------------------------------------ Blender: materials, objects, export
def load_img(tmp, name, a, data):
    """Write the PNG to disk, load it, reload it from disk, then pack: generated buffers can embed black in 5.3."""
    p = tmp / f"{name}.png"; write_png(p, a); im = bpy.data.images.load(str(p)); im.name = name; im.colorspace_settings.name = "Non-Color" if data else "sRGB"; im.reload(); im.pack(); return im


GLASS = {"HO_GlassClear": ((.050, .060, .062), .26, .05), "HO_GlassFrost": ((.40, .45, .44), .84, .50)}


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
        if len(t) > 3: L(node(load_img(tmp, name + "_emission", t[3], False)), bs.inputs["Emission Color"]); bs.inputs["Emission Strength"].default_value = 1.8 if name == "HO_Signage" else .9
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
    root = bpy.data.objects.new("HosfordMiddle_Markers", None); sc.objects.link(root)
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
OBJECTS = ("Hosford_Building", "Hosford_Annexes", "Hosford_Roof", "Hosford_Site", "Hosford_Signage")
KINDS = ("BOX_", "FLOOR_", "PROP_", "POLE_")


def check_geometry():
    """Everything that can be proved without Blender. Returns the triangle count."""
    tris, stats, mats = 0, {}, {}; lo, hi = np.full(3, 1e9), np.full(3, -1e9)
    for (o, m), b in BUCKETS.items():
        v = np.array(b.v); assert np.isfinite(v).all() and np.isfinite(np.array(b.uv)).all(), (o, m); assert len(b.v) == len(b.uv) == len(b.c) and len(b.f) == len(b.s), (o, m)
        t = sum(len(f) - 2 for f in b.f); tris += t; stats[o] = stats.get(o, 0) + t; mats[m] = mats.get(m, 0) + t; lo, hi = np.minimum(lo, v.min(0)), np.maximum(hi, v.max(0)); assert min(np.linalg.norm(normal([v[i] for i in f])) for f in b.f) > 1e-7, (o, m, "degenerate face")
        if m != "HO_Brick": vv = np.array(b.uv)[:, 1]; assert vv.min() >= 0 and vv.max() <= 1, (o, m, "v leaves the sheet")
    print(f"survey X {X0:.2f} .. {X1:.2f}  Z {Z0:.2f} .. {Z1:.2f}, lowest ground {DEM_MIN:.2f}, skirt {Y_SKIRT:.2f}, coping {Y_TOP:.2f}, lidar maximum {LIDAR_MAX:.2f}"); print("triangles", stats, "total", tris); print("by material", mats)
    kinds = {k: sum(m[0].startswith(k) for m in MARK) for k in KINDS}; print("markers", len(MARK), kinds); print("bounds", lo.round(3), hi.round(3))
    assert set(stats) == set(OBJECTS) and set(mats) == set(MATS); check_bounds(lo, hi); assert MIN_TRIS <= tris <= MAX_TRIS, f"{tris} triangles"; assert sum(kinds.values()) == len(MARK) and kinds["BOX_"] >= 24 and kinds["FLOOR_"] >= 20 and kinds["PROP_"] >= 12 and kinds["POLE_"] >= 1; check_rooms(); check_markers(); return tris


def check_bounds(lo, hi):
    """Walls stay on the survey. Only bays, mouldings and the paved forecourt reach past it, and nothing stands on the city sidewalk."""
    for got, a, b, what in ((lo[0], X0 - 1.5, X0 - .05, "west"), (hi[0], X1 + 7.0, -1132.55, "east"), (lo[2], Z0 - .50, Z0 - .05, "north"), (hi[2], Z1 + 1.8, Z1 + 2.6, "south"), (lo[1], Y_SKIRT - .01, Y_SKIRT + .01, "foundation"), (hi[1], Y_TOP, LIDAR_MAX, "top, lidar maximum")): assert a <= got <= b, f"{what}: {got:.3f} outside {a:.3f} .. {b:.3f}"
    assert abs(X0 + 1241.3) < .1 and abs(X1 + 1140.5) < .1 and abs(Z0 - 417.6) < .1 and abs(Z1 - 538.2) < .1, "the survey moved"


def check_rooms():
    """No lit room may run into another one or come up through the roof over it."""
    for i, a in enumerate(ROOMS):
        for b in ROOMS[i + 1:]:
            o = [min(a[k + 1], b[k + 1]) - max(a[k], b[k]) for k in (0, 2, 4)]; assert min(o) < .06, ("rooms overlap", [round(v, 2) for v in a], [round(v, 2) for v in b])
    for f in BUCKETS["Hosford_Annexes", "HO_RoofGround"].f:
        P = np.array([BUCKETS["Hosford_Annexes", "HO_RoofGround"].v[k] for k in f]); n = normal(list(P))
        if n[1] < .99 * np.linalg.norm(n) or P[:, 1].min() < 41.9: continue
        for r in ROOMS: assert not (min(r[1], P[:, 0].max()) - max(r[0], P[:, 0].min()) > .3 and min(r[5], P[:, 2].max()) - max(r[4], P[:, 2].min()) > .3 and r[2] < P[:, 1].min() < r[3] + .02), ("room through a roof", r, P.round(2).tolist())


def check_markers():
    """Every collider is a right-handed, unsheared box with real size, and both stoops can be climbed from the walk to the doors."""
    for n, p, R, s in MARK: assert np.allclose(R.T @ R, np.eye(3), atol=1e-6) and np.linalg.det(R) > .999 and min(s) > .01, n
    w = W["AUD_E"]
    for c in AUD_D:
        last = None
        for d in np.arange(6.0, .30, -.10):
            q = w.p(c + .5, 0, d); y = -1e9
            for n, p, R, s in MARK:
                if n.startswith("FLOOR"):
                    up = R[:, 1]; h = p[1] + (s[1] / 2 - (q - np.array(p)) @ (up * (1, 0, 1))) / up[1]; l = np.abs(R.T @ (V(q[0], h, q[2]) - np.array(p))) - np.array(s) / 2
                    if max(l) < 1e-6: y = max(y, h)
            assert y > 40 and (last is None or abs(y - last) < .12), f"stoop at {c:.2f}: floor jumps from {last} to {y:.2f} at {d:.1f} m from the door"; last = y
            for n, p, R, s in MARK:
                if n.startswith(("BOX_", "PROP_")): l = np.abs(R.T @ (V(q[0], y + 1.0, q[2]) - np.array(p))) - np.array(s) / 2; assert not (l[0] < .25 and l[1] < .7 and l[2] < .25), f"{n} blocks the stoop at {d:.1f} m"
        assert abs(last - YF_AUD) < .02, last


def verify_glb(path):
    """Reopen the exported file: nodes, markers, bounds, budget, materials, and every packed texture decoded and looked at."""
    data = path.read_bytes(); n = struct.unpack_from("<I", data, 12)[0]; g = json.loads(data[20:20 + n]); blob = data[28 + n:]; tris, lo, hi = 0, np.full(3, 1e9), np.full(3, -1e9); names = {q["name"]: q for q in g["nodes"]}
    for q in (*OBJECTS, "HosfordMiddle_Markers"): assert q in names, f"missing node {q}"
    kids = [g["nodes"][i]["name"] for i in names["HosfordMiddle_Markers"]["children"]]; assert len(kids) == len(MARK) and all(sum(k.startswith(p) for k in kids) for p in KINDS)
    for m in g["meshes"]:
        for p in m["primitives"]:
            a = g["accessors"][p["attributes"]["POSITION"]]; tris += g["accessors"][p["indices"]]["count"] // 3; lo, hi = np.minimum(lo, a["min"]), np.maximum(hi, a["max"]); mat = g["materials"][p["material"]]["name"]; assert "TEXCOORD_0" in p["attributes"] and ("COLOR_0" in p["attributes"] or mat in GLASS), mat
    check_bounds(lo, hi); assert MIN_TRIS <= tris <= MAX_TRIS, tris; mats = {m["name"]: m for m in g["materials"]}; assert set(mats) == set(MATS), sorted(mats)
    for k, (_, al, _) in GLASS.items(): assert mats[k]["alphaMode"] == "BLEND" and abs(mats[k]["pbrMetallicRoughness"]["baseColorFactor"][3] - al) < .01
    for k, m in mats.items():
        if k not in GLASS: assert "baseColorTexture" in m["pbrMetallicRoughness"] and "metallicRoughnessTexture" in m["pbrMetallicRoughness"] and "normalTexture" in m and "occlusionTexture" in m, f"{k} lost a map"
    for k in ("HO_Interior", "HO_Signage"): assert "emissiveTexture" in mats[k], k
    assert len(g["images"]) == 17, len(g["images"]); tmp = Path(tempfile.mkdtemp(prefix="hosford_verify_"))
    try:
        for i, im in enumerate(g["images"]):
            bv = g["bufferViews"][im["bufferView"]]; raw = blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]; assert raw[:8] == b"\x89PNG\r\n\x1a\n", im.get("name"); p = tmp / f"{i}.png"; p.write_bytes(raw); q = bpy.data.images.load(str(p)); q.colorspace_settings.name = "Non-Color"; a = np.empty(len(q.pixels), np.float32); q.pixels.foreach_get(a); a = a.reshape(-1, q.channels)[:, :3]
            print(f"  PNG {im.get('name', i):<26} {q.size[0]}x{q.size[1]}  max {a.max() * 255:.0f}  mean {a.mean() * 255:.0f}  {len(raw) / 1e6:.2f} MB"); assert tuple(q.size) == (N, N) and a.max() > .5 and a.std() > .005, f"{im.get('name')} is black, flat or the wrong size"; bpy.data.images.remove(q)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    print(f"RESULT {path.name}: {tris} tris, {len(mats)} materials, {len(g['images'])} PNGs, {len(kids)} markers, {len(data) / 1e6:.1f} MB, bounds {lo.round(2)} .. {hi.round(2)}")


# ------------------------------------------------------------------------------------------------ inspection sheet
VIEWS = [("front_28th_place", (-1098.0, 45.4, 498.0), (-1146.0, 51.0, 494.0), 24, 1.0), ("south_east_as_2006_photo", (-1136.0, 40.6, 569.0), (-1159.0, 45.4, 530.0), 30, 1.0),      # name, eye, target, lens, daylight
         ("rear_courts_and_1953_wing", (-1243.0, 84.0, 556.0), (-1193.0, 37.0, 474.0), 27, 1.0), ("dusk_auditorium_door", (-1126.0, 42.4, 511.0), (-1141.0, 45.6, 499.0), 24, .10)]


def studio_ground():
    """Lawn, playground, drive and street for the render only: rows of (name, quad) draped on the DEM."""
    out = []; cut = lambda a, b, s: np.linspace(a, b, round((b - a) / s) + 1)
    def kind(x, z): return "Street" if x > -1126.5 or z < 403 else "Sidewalk" if -1132.6 < x < -1130.0 else "Asphalt" if (-1210 < x < -1180 and 462 < z < 510) or (-1186 < x < -1134 and 539.5 < z < 548) or (-1145 < x < -1134 and z < 454) else "Lawn"
    xs, zs = cut(-1290, -1080, 2.5), cut(380, 620, 2.5)
    for a, b in zip(xs, xs[1:]):
        for c, d in zip(zs, zs[1:]):
            k = kind((a + b) / 2, (c + d) / 2); q = lambda y: [(x, dem(x, z) + y, z) for x, z in ((a, d), (b, d), (b, c), (a, c))]; walk = k == "Sidewalk"; out.append(("Lawn" if walk else k, q(0))); t = q(.26)
            if walk: out.append((k, t)); out += [(k, [(x, y - .3, z), (x, y2 - .3, z2), (x, y2, z2), (x, y, z)]) for (x, y, z), (_, y2, z2) in ((t[1], t[2]), (t[3], t[0]))]
    return out


def render_sheet(out):
    """Re-import the exported file into an empty scene and render what the game will get."""
    bpy.ops.wm.read_factory_settings(use_empty=True); bpy.ops.import_scene.gltf(filepath=str(OUT)); out.mkdir(parents=True, exist_ok=True); sc = bpy.context.scene; B = lambda p: Vector((p[0], -p[2], p[1])); ground = studio_ground()
    for name, c in (("Street", (.065, .065, .07, 1)), ("Sidewalk", (.34, .33, .31, 1)), ("Asphalt", (.11, .11, .11, 1)), ("Lawn", (.075, .13, .035, 1))):
        Q = [q for n, q in ground if n == name]; me = bpy.data.meshes.new(name); me.from_pydata([B(p) for q in Q for p in q], [], [tuple(range(4 * i, 4 * i + 4)) for i in range(len(Q))]); m = bpy.data.materials.new(name); m.use_nodes = True
        m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = c; m.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = .9; me.materials.append(m); sc.collection.objects.link(bpy.data.objects.new(name, me))
    w = bpy.data.worlds.new("Sky"); w.use_nodes = True; bg = w.node_tree.nodes["Background"]; sc.world = w; sun = bpy.data.lights.new("Sun", "SUN"); sun.color = (1, .94, .85); sun.angle = math.radians(2); so = bpy.data.objects.new("Sun", sun); sc.collection.objects.link(so)
    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam")); cam.data.clip_end = 600; sc.collection.objects.link(cam); sc.camera = cam; sc.render.engine = "CYCLES"; sc.cycles.samples = 64; sc.cycles.use_denoising = True; sc.cycles.transparent_max_bounces = 16
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 960, 640, 100; sc.render.image_settings.file_format = "PNG"; sc.view_settings.view_transform = "AgX"; tiles = []
    for name, at, to, lens, day in VIEWS:
        cam.location = B(at); cam.rotation_euler = (B(to) - B(at)).to_track_quat("-Z", "Y").to_euler(); cam.data.lens = lens; rear = name.startswith("rear")
        so.rotation_euler = Vector(B((.62, -.70, -.42) if rear else (-.62, -.70, -.42))).to_track_quat("-Z", "Y").to_euler(); sun.energy = 3.4 if day > .5 else 0.0; bg.inputs[0].default_value = (.42, .55, .78, 1) if day > .5 else (.16, .20, .42, 1); bg.inputs[1].default_value = .9 if day > .5 else .35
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
    bpy.ops.wm.read_factory_settings(use_empty=True); build(); tmp = Path(tempfile.mkdtemp(prefix="hosford_tex_"))
    try:
        to_objects(make_materials(tmp, textures())); OUT.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", export_yup=True, export_apply=False, export_image_format="AUTO", export_tangents=True, export_vertex_color="ACTIVE", export_all_vertex_colors=False, export_animations=False, export_cameras=False, export_lights=False)
        patch_glb(OUT); verify_glb(OUT)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    if RENDER: render_sheet(RENDER)


if __name__ == "__main__":
    main()
