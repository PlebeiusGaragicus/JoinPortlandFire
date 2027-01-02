#!/usr/bin/env python3
"""
V16  FRANKLIN HIGH SCHOOL HERO  (5405 SE Woodward St, tax lot 1S2E07AB-200: Floyd Naramore, 1915-17; modernised 2015-17)
----------------------------------------------------------------------------------------------------------------------------
Blender --background --python scripts/build_v16_hero_franklin_high.py [-- --render /tmp/v16_hero_franklin_high_sheet] [--out x.glb]
python3 scripts/build_v16_hero_franklin_high.py --dry-run [--textures DIR]     geometry, budget, bounds, texture checks; no Blender

Survey records on the lot (data/buildings.geojson, all seven read):
  B16  main building, U-shaped, 1915-16       B15  east wing: 1916 block (library) + 2017 commons / biomedical / culinary block
  B8   west wing: historic block + 2017 classrooms + Center for the Arts at SE 52nd and Woodward (the theatre is in this record)
  B17  2017 gymnasium beside the track        B3   old covered walk, retired; its 2017 replacement is drawn from the ortho
  B5   retired shed, not built                B18  field house west of the track, outside this hero, left to the city shell

Sources (looked at, not invented):
  data/buildings.geojson            every wall line; lidar eave 9.2 m above grade on B15/B16
  godot_sim/data/sim_runtime.json   the DEM every foundation, path and prop stands on
  PortlandMaps Summer 2024 ortho    roofs, wells, gablets, penthouses, solar arrays, canopy curve, paths, plaza, flagpole, statue
  Wikimedia Commons, 'Franklin HS, PDX, 2018' 01-13     sign wall, court front, north portico, arcaded wings, gym, statue
  Wikimedia Commons, 'Franklin High School (Portland, OR)' 1-4     court and tower, gym and mural, Center for the Arts, library
  Wikimedia Commons, 'Franklin High School - Portland Oregon'      wing end close up: sash 12 over 12, quoins, keystones, 5405
  Southeast Examiner, Sep 2017      arts centre at SE 52nd and Woodward in matching brick; library made from the old auditorium

Where the brief and the photographs disagree, the photographs win:
  * the style is Colonial Revival, not Collegiate Gothic, and the crown is a white clock tower with an octagonal belfry
  * the carved frieze is on the NORTH portico and reads BENJAMIN FRANKLIN HIGH SCHOOL; FRANKLIN HIGH SCHOOL is on the sign wall
  * the Woodward entrance is level with the court: three stone portals, no monumental stair. The broad steps are on the north
    portico, where the DEM falls away; the photographs hide that spot behind the terrace wall, so the riser count is a reading
Asked for in the brief but absent from the photographs, and kept behind BRIEF_ADDITIONS: the HOME OF THE LIGHTNING banners.
No photograph was found of the 2017 east block (commons): its plan, roof and umbrella terrace are from the survey and ortho,
its elevations follow the two photographed 2017 buildings, and all interiors except the library are interpretation.

Geometry is authored in Godot world metres (x east, y up, z south) and exported 1:1, so the GLB mounts at Vector3.ZERO.
Collider volumes travel as empties under FranklinHigh_Markers (BOX_, FLOOR_, PROP_, POLE_; scale = size).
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
    if _py and "FRANKLIN_REEXEC" not in os.environ:
        os.execve(str(_py[-1]), [str(_py[-1]), *sys.argv], {**os.environ, "FRANKLIN_REEXEC": "1"})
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
OUT = arg("--out", ROOT / "godot_sim" / "assets_v4" / "v16_hero_franklin_high.glb").resolve()
RENDER = arg("--render")
LOT = "1S2E07AB-200-"
MIN_TRIS, MAX_TRIS = 15000, 20000
BRIEF_ADDITIONS = True
N = 2048                                                # every texture is N x N
RNG = random.Random(5405)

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


class LocalProjection:
    """geo_utils.LocalProjection's constants: WGS84 to metres from Station 9 (x east, z south)."""
    lat0, lon0 = 45.510639853548, -122.62234398286
    _r = math.radians(lat0)
    k_lat = 111132.92 - 559.82 * math.cos(2 * _r) + 1.175 * math.cos(4 * _r)
    k_lon = 111412.84 * math.cos(_r) - 93.5 * math.cos(3 * _r)

    @classmethod
    def xz(cls, lon, lat):
        return (lon - cls.lon0) * cls.k_lon, -(lat - cls.lat0) * cls.k_lat


def surveyed_rings():
    """Every footprint on the lot, as surveyed: rings run so that walls read left to right from outside."""
    out = {}
    for f in json.loads((ROOT / "data/buildings.geojson").read_text())["features"]:
        b = f["properties"].get("BLDG_ID") or ""
        if b.startswith(LOT): out[b[len(LOT):]] = [LocalProjection.xz(*c[:2]) for c in f["geometry"]["coordinates"][0][:-1]]
    got = {k: len(v) for k, v in out.items()}
    assert got == {"B8": 21, "B18": 5, "B17": 4, "B15": 14, "B16": 34, "B3": 12, "B5": 4}, f"the survey polygons changed: {got}"
    return out


RINGS = surveyed_rings()
M, EW, WW, GY = RINGS["B16"], RINGS["B15"], RINGS["B8"], RINGS["B17"]      # main, east wing, west wing, gym


def ring_min(ring):
    return min(dem(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t) for a, b in zip(ring, ring[1:] + ring[:1]) for t in np.linspace(0, 1, 17))


SKIRT = {k: ring_min(RINGS[k]) - 1.20 for k in ("B16", "B15", "B8", "B17")}      # buried concrete foundations
LIFT = .08                                              # paving lies this far above the DEM
walk = lambda x, z: dem(x, z) + LIFT
F = 66.95                                               # ground floor of the old school: just above the highest grade round it
# Storey heights scaled off the court photograph with the surveyed 24.1 m between the wings as the ruler
S1, H1, S2, H2 = F + .78, F + 3.32, F + 4.88, F + 7.42  # sills and heads of the two rows of sash
Y_BR, Y_EAVE = F + 8.24, F + 9.02                       # top of brick, top of cornice
OVER = .52                                              # cornice projection
GF = 58.20                                              # gym, track level
Y_MOD, Y_ARTS = F + 11.2, F + 14.5                      # parapets of the 2017 classroom blocks and of the theatre


def srgb(r, g, b, k=1.0):
    f = lambda c: ((c / 255.0) / 12.92 if c <= 10.31 else ((c / 255.0 + 0.055) / 1.055) ** 2.4) * k
    return (f(r), f(g), f(b), 1.0)


WHITE = (1.0, 1.0, 1.0, 1.0)
BLACK, STEEL, BRONZE, GALV = srgb(30, 31, 34), srgb(58, 60, 64), srgb(74, 66, 58), srgb(184, 188, 192)
MAROON, SILVER, SLATE, BUFF = srgb(112, 26, 48), srgb(214, 218, 222), srgb(66, 70, 80), srgb(206, 190, 160)
SAFETY, RED, MULCH, GYMBRICK = srgb(244, 190, 32), srgb(190, 36, 44), srgb(120, 84, 62), (1.30, 1.75, 1.70, 1.0)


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
BRICK_M = 4.8                                           # the brick sheet tiles every 4.8 m: 72 courses of 24 stretchers
# Trim bands run the full width and repeat along u. name: (pixel rows, metres tall, metres wide, repeats upwards)
TBANDS = {"LIME": (224, 2.4, 9.6, False), "WHITE": (128, 1.2, 8.0, False), "DENTIL": (160, .50, 6.4, False), "PANEL": (320, 3.6, 12.0, True),
          "VRIB": (160, 1.8, 9.0, False), "CMU": (384, 3.2, 8.0, True), "CONC": (288, 4.8, 12.0, True), "STEEL": (96, .40, 8.0, False),
          "PAINT": (96, .40, 8.0, False), "WOOD": (96, .40, 6.4, False), "LOUVER": (96, .60, 9.6, False)}
GBANDS = {"SHINGLE": (512, 4.0, 16.0, True), "ROOF": (512, 16.0, 32.0, True), "PAVE": (512, 6.0, 12.0, True), "SOLAR": (256, 2.0, 12.0, False), "TURF": (256, 6.0, 24.0, True)}
IBANDS = {"FLOOR": (192, 6.0, 24.0, True), "CEIL": (128, 6.0, 24.0, True), "PLASTER": (64, 3.6, 8.0, False)}


def _rows(bands, total):
    y, out = 0, {}
    for k, b in bands.items():
        out[k] = (y, y + b[0]); y += b[0]
    assert y == total, y
    return out


SHEETS = {"FH_Trim": (TBANDS, _rows(TBANDS, N)), "FH_Ground": (GBANDS, _rows(GBANDS, N)), "FH_Windows": (IBANDS, _rows(IBANDS, 384))}
BAND_OF = {k: m for m, (b, _) in SHEETS.items() for k in b}
# Picture regions in pixels (x, y, w, h), y down. Window pictures start below the interior bands.
WREG = {**{f"SASH{i}": (184 * i, 384, 184, 352) for i in range(11)}, **{f"SQ{i}": (184 * i, 736, 184, 200) for i in range(11)},
        **{f"ARCH{i}": (216 * i, 936, 216, 448) for i in range(4)}, **{f"CURT{i}": (864 + 592 * i, 936, 592, 448) for i in range(2)},
        "LOBBY": (0, 1384, 768, 336), "CAFE": (768, 1384, 768, 336), "CLASS": (1536, 1384, 512, 336),
        "GYMINT": (0, 1720, 768, 328), "THEATRE": (768, 1720, 640, 328), "LIBRARY": (1408, 1720, 640, 328)}
SREG = {"FRIEZE": (0, 0, 1536, 112), "NUMBER": (1536, 0, 256, 96), "MURAL": (0, 112, 1536, 320), "CLOCK": (1536, 112, 384, 384), "SIGNWALL": (0, 432, 1024, 520),
        "LIGHTNING": (1024, 496, 1024, 208), "ARTS": (1024, 704, 768, 432), "CREST": (0, 952, 768, 256), "PLAQUE": (768, 1136, 384, 384), "QUOTE": (1152, 1136, 384, 256),
        "FLAGUS": (0, 1208, 384, 240), "FLAGOR": (384, 1208, 384, 240), "FLAGFHS": (0, 1448, 384, 240), "WREATH": (0, 1696, 384, 248), "DOORW": (384, 1448, 256, 352), "DOORP": (640, 1520, 288, 352),
        "DOORM": (928, 1520, 256, 352), "DOORG": (1184, 1520, 512, 352)}
SWATCH = {n: i for i, n in enumerate(["white", "warm", "red", "maroon", "ice", "black"])}
SW_Y = 1952                                             # row of flat glowing swatches, 64 px each
REGIONS = {**{k: ("FH_Windows", r) for k, r in WREG.items()}, **{k: ("FH_Signage", r) for k, r in SREG.items()}}
MATS = ("FH_Brick", "FH_Trim", "FH_Ground", "FH_Windows", "FH_Signage", "FH_Glass")
ONTO = {}                                               # letters fixed to a wall: region -> (band, s0, s1, y0, y1) of the wall behind

# ------------------------------------------------------------------------------------------------ mesh buckets
BUCKETS, OBJ = {}, "Franklin_Main"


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
        uv = np.array([(p @ s / BRICK_M, p @ t_ax / BRICK_M) for p in pts]); emit("FH_Brick", pts, uv - np.floor(uv.min(0)), cols); return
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
    emit("FH_Signage", pts, [((SWATCH[sw] * 64 + 32) / N, 1 - (SW_Y + 32) / N)] * len(pts), col, faces, smooth)


def glass(pts, out, mat="FH_Glass"):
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
        """Wall face with rectangular openings (u0, u1, v0, v1) really cut out of it, in as few pieces as the openings allow."""
        C = []                                          # columns of openings, then runs of columns that share their heights
        for h in sorted(holes):
            if C and h[0] < C[-1][1] - 1e-6: C[-1][1] = max(C[-1][1], h[1]); C[-1][2].append(h)
            else: C.append([h[0], h[1], [h]])
        R = []
        for a, b, hs in C:
            k = sorted({(round(h[2], 4), round(h[3], 4)) for h in hs})
            if R and R[-1][2] == k: R[-1][1] = b; R[-1][3] += hs
            else: R.append([a, b, k, list(hs)])
        cut = [u0] + [(p[1] + q[0]) / 2 for p, q in zip(R, R[1:])] + [u1]
        for x0, x1, hs in zip(cut, cut[1:], [r[3] for r in R] or [[]]):
            vs = sorted({v0, v1} | {v for h in hs for v in h[2:] if v0 < v < v1})
            for a, b in zip(vs, vs[1:]):
                m, x = (a + b) / 2, x0
                for h in sorted(h for h in hs if h[2] < m < h[3]):
                    if h[0] > x + 1e-6: s.q(name, x, h[0], a, b, d, col, back)
                    x = max(x, h[1])
                if x < x1 - 1e-6: s.q(name, x, x1, a, b, d, col, back)

    def reveal(s, name, h, depth, col=WHITE, sill=True, head=True, left=None, right=None, f=0.0):
        u0, u1, v0, v1 = h
        for u, o, d in ((u0, s.u, left or depth), (u1, -s.u, right or depth)): T(name, [s.p(u, v0, f), s.p(u, v0, -d), s.p(u, v1, -d), s.p(u, v1, f)], mul(col, .92), o)
        if head: T(name, [s.p(u0, v1, f), s.p(u1, v1, f), s.p(u1, v1, -depth), s.p(u0, v1, -depth)], mul(col, .8), -UP, s.u)
        if sill: T(name, [s.p(u0, v0, f), s.p(u1, v0, f), s.p(u1, v0, -depth), s.p(u0, v0, -depth)], col, UP, s.u)



OLD, NEW = (.63, .34, .38, 1.0), (.97, .92, .92, 1.0)   # one brick sheet: dark red of 1915, warmer brick of 2017
LIMEC, TAN = (1.0, .965, .90, 1.0), srgb(198, 178, 148)
AX = (M[9][0] + M[10][0]) / 2 + .2                       # north-south axis of court, portico, tower, flagpole and sign wall

# ------------------------------------------------------------------------------------------------ markers
MARK = []


def mark(kind, pos, R=None, scale=(1, 1, 1)):
    MARK.append((f"{kind}_{len(MARK):03d}", tuple(map(float, pos)), np.eye(3) if R is None else np.array(R, float), tuple(map(float, scale))))


def solid(w, u0, u1, v0, v1, d0, d1, kind="BOX"):
    mark(kind, w.p((u0 + u1) / 2, (v0 + v1) / 2, (d0 + d1) / 2), np.c_[w.u, UP, w.n], (u1 - u0, v1 - v0, d1 - d0))


def slab(x0, x1, z0, z1, top, t=.30):
    mark("FLOOR", ((x0 + x1) / 2, top - t / 2, (z0 + z1) / 2), None, (x1 - x0, t, z1 - z0))


def post(x, y, z, r, h):
    mark("POLE", (x, y + h / 2, z), None, (2 * r, h, 2 * r))


# ------------------------------------------------------------------------------------------------ shared facade parts
def turn(a, b):
    """Mitre growth where wall b follows wall a: +1 at an outside right angle, -1 inside, 0 when straight."""
    return -float(a.u[0] * b.u[2] - a.u[2] * b.u[0]) / (1 + float(a.u @ b.u))


def chain(walls, fn, closed=False):
    for i, w in enumerate(walls):
        p = walls[i - 1] if i or closed else None; q = walls[(i + 1) % len(walls)] if i + 1 < len(walls) or closed else None
        fn(w, turn(p, w) if p else 0, turn(w, q) if q else 0)


def walls_of(pts, closed=False):
    return [Wall(a, b) for a, b in zip(pts, pts[1:] + (pts[:1] if closed else []))]


def cornice(walls, y=None, closed=False):
    """White classical cornice: frieze board, dentil course, soffit, corona and gutter."""
    y = Y_BR if y is None else y

    def one(w, e0, e1):
        w.run("WHITE", [(0, y - .02), (.05, y - .02), (.05, y + .20), (.11, y + .20)], e0, e1); w.run("DENTIL", [(.11, y + .20), (.11, y + .50)], e0, e1)
        w.run("WHITE", [(.11, y + .50), (.42, y + .50), (.42, y + .64), (OVER, y + .78)], e0, e1)
    chain(walls, one, closed)


def coping(walls, top, roof, closed=True, col=SILVER):
    chain(walls, lambda w, a, b: w.run("PAINT", [(0, top - .28), (.07, top - .28), (.07, top), (-.35, top + .03), (-.35, roof - .02)], a, b, col), closed)


def arcs(u, half, spring, n):
    return [(u - half * math.cos(math.pi * i / n), spring + half * math.sin(math.pi * i / n)) for i in range(n + 1)]


def arch_fill(w, u, half, spring, name="BRICK", col=OLD, n=4, d=0.0, depth=.15, rev="WHITE", rcol=WHITE):
    """Turn the top of a square-headed hole (spring .. spring + half) into a round arch, with its soffit."""
    A = arcs(u, half, spring, n); top = spring + half
    for (a, b), (c, e) in zip(A, A[1:]):
        k = u - half if (a + c) / 2 < u else u + half
        T(name, [w.p(k, top, d), w.p(a, b, d), w.p(c, e, d)], col, w.n); T(rev, [w.p(a, b, d), w.p(c, e, d), w.p(c, e, d - depth), w.p(a, b, d - depth)], mul(rcol, .85), w.u * (u - (a + c) / 2) + UP * (spring - (b + e) / 2), w.u)


def arch_pic(reg, w, u, half, v0, spring, d, n=8, col=WHITE):
    """Round-headed picture; the picture's own spring line must be drawn for the same proportions."""
    P = [(u - half, v0), (u + half, v0)] + arcs(u, half, spring, n)[::-1]; mat, (X, Y, W, H) = REGIONS[reg]; h = spring + half - v0
    emit(mat, [w.p(a, b, d) for a, b in P], [((X + 2 + (W - 4) * (a - u + half) / (2 * half)) / N, 1 - (Y + 2 + (H - 4) * (1 - (b - v0) / h)) / N) for a, b in P], col)


def keystone(w, u, v, s=1.0, d=.06, col=LIMEC):
    a, b = .09 * s, .15 * s; h = .40 * s
    T("LIME", [w.p(u - a, v, d), w.p(u + a, v, d), w.p(u + b, v + h, d), w.p(u - b, v + h, d)], col, w.n)
    for k in (-1, 1) if s > .95 else (): T("LIME", [w.p(u + k * a, v, 0), w.p(u + k * a, v, d), w.p(u + k * b, v + h, d), w.p(u + k * b, v + h, 0)], mul(col, .9), w.u * k)


def sill(w, a, b, v, depth=.13, name="LIME", col=LIMEC, h=.15, flush=False):
    """Weathered stone sill: one sloping face from the drip edge back to the sash."""
    k = .05 if flush else .07; T(name, [w.p(a - k, v - h, k), w.p(b + k, v - h, k), w.p(b + k, v, .0 if flush else -depth), w.p(a - k, v, .0 if flush else -depth)], col, w.n, w.u)


def sash(w, u, v0, v1, half=.66, key=True, reg=None, depth=.13, proud=False):
    """Twelve-over-twelve white sash in a real opening, stone sill and keystone. Returns the hole to cut.
    proud: on the service sides the box frame stands just clear of the brick instead, and there is no hole."""
    h = (u - half, u + half, v0, v1); reg = reg or f"{'SASH' if (v1 - v0) / half > 2.9 else 'SQ'}{RNG.randrange(11)}"
    if proud: S(reg, w.r(*h, .03)); sill(w, h[0], h[1], v0 + .02, flush=True)
    else: w.reveal("WHITE", h, depth, sill=False); S(reg, w.r(*h, -depth)); sill(w, h[0], h[1], v0, depth)
    if key and not proud: keystone(w, u, v1, .95)
    return None if proud else h


def two_floors(w, us, **k):
    return [h for h in (sash(w, u, a, b, **k) for u in us for a, b in ((S1, H1), (S2, H2))) if h]


def recess(w, u, proud=False):
    """Arcaded bay of the old side wings: two windows and a stone panel set back under a brick arch."""
    half, v0, sp, d = .95, F + .52, F + 6.42, .17; A, B, C = F + 2.95, F + 4.42, F + 6.30
    if proud:                                           # service side: same parts, frames clear of the wall, a soldier arch in relief
        sash(w, u, v0, A, .93, False, proud=True); sash(w, u, B, C, .93, False, proud=True); w.q("LIME", u - half, u + half, A, B, .02, TAN); O, I = arcs(u, half + .24, sp, 4), arcs(u, half, sp, 4)
        for a, b, c, e in zip(O, O[1:], I[1:], I): T("BRICK", [w.p(*q, .035) for q in (a, b, c, e)], mul(OLD, .55), w.n)
        keystone(w, u, sp + half, .8); return []
    w.reveal("BRICK", (u - half, u + half, v0, sp), d, OLD, sill=False, head=False); arch_fill(w, u, half, sp, depth=d, rev="BRICK", rcol=OLD); sill(w, u - half, u + half, v0, d)
    S(f"SQ{RNG.randrange(11)}", w.r(u - half, u + half, v0, A, -d)); S(f"SQ{RNG.randrange(11)}", w.r(u - half, u + half, B, C, -d)); w.q("LIME", u - half, u + half, A, B, -d + .01, TAN)
    T("BRICK", [w.p(a, b, -d) for a, b in [(u - half, C), (u + half, C)] + arcs(u, half, sp, 4)[::-1]], mul(OLD, .9), w.n); keystone(w, u, sp + half, .8)
    return [(u - half, u + half, v0, sp + half)]


def library(w, u, proud=False):
    """Round-headed library window over a small square one."""
    half, v0, sp = .80, F + 4.50, F + 6.86
    if proud: arch_pic(f"ARCH{RNG.randrange(2)}", w, u, half, v0, sp, .03, 6); sill(w, u - half, u + half, v0 + .02, flush=True); keystone(w, u, sp + half, .9); sash(w, u, F + 1.30, F + 2.85, .76, True, proud=True); return []
    w.reveal("WHITE", (u - half, u + half, v0, sp), .15, sill=False, head=False); arch_fill(w, u, half, sp); arch_pic(f"ARCH{RNG.randrange(2)}", w, u, half, v0, sp, -.15); sill(w, u - half, u + half, v0, .15); keystone(w, u, sp + half, .9)
    return [(u - half, u + half, v0, sp + half), sash(w, u, F + 1.30, F + 2.85, .76, True)]


def quoins(w, u, s, v0, v1, under=False, d=.07, flat=False):
    """Toothed stone corner blocks running from u towards s."""
    n = max(2, round((v1 - v0) / .72)); p = (v1 - v0) / n
    for i in range(n):
        L = .64 if i % 2 else .40; a, b = sorted((u - s * d * .98, u + s * L)); y0, y1 = v0 + i * p + .02, v0 + (i + 1) * p - .03; e = u + s * L; d = .035 if flat else d
        w.q("LIME", a, b, y0, y1, d, LIMEC if i % 3 else mul(LIMEC, .94)); None if flat else T("LIME", [w.p(e, y0, 0), w.p(e, y0, d), w.p(e, y1, d), w.p(e, y1, 0)], mul(LIMEC, .9), w.u * s)
        if under: T("LIME", [w.p(a, y0, 0), w.p(b, y0, 0), w.p(b, y0, d), w.p(a, y0, d)], mul(LIMEC, .6), -UP, w.u)


def gable(w, u, width, v, rise, d=.50, band=.34, tymp="WHITE", tcol=WHITE, back=None, tymp_d=.12, mod=0):
    """Pediment: tympanum, raking cornice and its own little roof running back into the main slope."""
    a, b = u - width / 2, u + width / 2; A, B, C = (a, v), (b, v), (u, v + rise); k = rise / (width / 2); L = math.hypot(1, k); back = OVER - rise / .5167 if back is None else back
    T(tymp, [w.p(*A, tymp_d), w.p(*B, tymp_d), w.p(*C, tymp_d)], tcol, w.n)
    for (x, y), s in ((A, 1), (B, -1)):
        q = band * L; m = x + s * q / k                                      # raking band, cut level at its foot
        T("WHITE", [w.p(x, y, d), w.p(m, y, d), w.p(u, v + rise - q, d), w.p(u, v + rise, d)], WHITE, w.n)
        T("WHITE", [w.p(m, y, d), w.p(u, v + rise - q, d), w.p(u, v + rise - q, tymp_d), w.p(m, y, tymp_d)], mul(WHITE, .75), w.u * s * k - UP, w.n)
        T("SHINGLE", [w.p(x, y + .03, d + .04), w.p(u, v + rise + .03, d + .04), w.p(u, v + rise + .03, back), w.p(x, y + .03, min(OVER, d))], SLATE, UP * 1.0 - w.u * s * k, w.n)
        for i in range(mod):                            # modillion blocks under the raking cornice
            t = (i + .7) / (mod + .4); x0, y0 = m + (u - m) * t, y + (rise - q) * t
            T("WHITE", [w.p(x0 - .09, y0 - .09 * s * k - .16, d - .05), w.p(x0 + .09, y0 + .09 * s * k - .16, d - .05), w.p(x0 + .09, y0 + .09 * s * k, d - .05), w.p(x0 - .09, y0 - .09 * s * k, d - .05)], mul(WHITE, .92), w.n)
            T("WHITE", [w.p(x0 - .09, y0 - .09 * s * k - .16, d - .05), w.p(x0 + .09, y0 + .09 * s * k - .16, d - .05), w.p(x0 + .09, y0 + .09 * s * k - .16, tymp_d), w.p(x0 - .09, y0 - .09 * s * k - .16, tymp_d)], mul(WHITE, .6), -UP, w.u)


def doorway(w, u, v0, reg="DOORW"):
    """White pedimented door case of the wing entrances."""
    h = (u - .88, u + .88, v0, v0 + 2.45); w.reveal("WHITE", h, .22, sill=False); S(reg, w.r(*h, -.22))
    for s in (-1, 1): w.b("WHITE", *sorted((u + s * .90, u + s * 1.28)), v0 - .3, v0 + 2.60, 0, .20, top=False)
    w.b("WHITE", u - 1.34, u + 1.34, v0 + 2.60, v0 + 3.02, 0, .26, bottom=True); w.b("WHITE", u - 1.50, u + 1.50, v0 + 3.02, v0 + 3.14, 0, .42, bottom=True)
    A, B, C = (u - 1.50, v0 + 3.14), (u + 1.50, v0 + 3.14), (u, v0 + 3.72); T("WHITE", [w.p(*q, .30) for q in (A, B, C)], WHITE, w.n)
    for P, s in ((A, -1), (B, 1)): T("WHITE", [w.p(*P, 0), w.p(*P, .42), w.p(*C, .42), w.p(*C, 0)], WHITE, UP + w.u * s * .4, w.n); T("WHITE", [w.p(*P, .42), w.p(P[0] - s * .34, P[1], .42), w.p(C[0], C[1] - .13, .42), w.p(*C, .42)], WHITE, w.n)
    return h


def pavilion(w, u, width, door, v0=None, flat=False):
    """Stair pavilion: quoins both sides, a tall round-headed stair window over a door, or paired broad windows, and a gablet."""
    a, b = u - width / 2, u + width / 2; lo = F + .1
    quoins(w, a, 1, lo, Y_BR - .05, flat=flat); quoins(w, b, -1, lo, Y_BR - .05, flat=flat); gable(w, u, width + .5, Y_EAVE - .06, 1.35)
    if door:
        half, v, sp = .66, F + 4.02, F + 7.05; w.reveal("WHITE", (u - half, u + half, v, sp), .15, sill=False, head=False); arch_fill(w, u, half, sp); arch_pic("ARCH3", w, u, half, v, sp, -.15); sill(w, u - half, u + half, v, .15); keystone(w, u, sp + half)
        g = F - .02 if v0 is None else v0; w.b("CONC", u - 1.5, u + 1.5, g - 1.0, g, 0, 1.15, bottom=False); solid(w, u - 1.5, u + 1.5, g - .3, g, 0, 1.15, "FLOOR")
        return [(u - half, u + half, v, sp + half), doorway(w, u, g)]
    return [sash(w, u, F + .95, F + 3.0, .98, True, f"SQ{RNG.randrange(11)}"), sash(w, u, F + 5.0, F + 7.05, .98, True, f"SQ{RNG.randrange(11)}")]


def base(w, skirt, top=None, d=.05, u0=0.0, u1=None):
    """Buried concrete foundation with a weathered water table; its ends run on by d so that outside corners close."""
    top = F + .12 if top is None else top; u1 = (w.L if u1 is None else u1) + d; u0 -= d
    w.q("CONC", u0, u1, skirt, top, d, mul(WHITE, .92)); T("CONC", [w.p(u0, top, d), w.p(u1, top, d), w.p(u1, top, 0), w.p(u0, top, 0)], WHITE, UP, w.u)


def basement(w, skirt, us=(), door=None):
    """Board-marked basement storey, with windows wherever the ground has fallen far enough away."""
    H = []                                      # the door is cut in; the small lights sit in frames flush with the concrete
    for u in us:
        if door is not None and abs(u - door) < 1.7: continue
        if walk(*w.xz(u, .5)) < F - 2.0: h = (u - .66, u + .66, F - 1.72, F - .55); S(f"SQ{RNG.randrange(11)}", w.r(*h, .075))
    if door is not None:
        g = walk(*w.xz(door, .8)) + .05
        if g < F - 2.6: h = (door - .9, door + .9, g, g + 2.2); w.reveal("CONC", h, .2, sill=False, f=.05); S("DOORW", w.r(*h, -.2)); H = [h]
    lo = min([h[2] for h in H] + [F - 1.72]); a, b = -.05, w.L + .05; w.q("CONC", a, b, skirt, lo, .05, mul(WHITE, .92)); w.skin("CONC", a, b, lo, F + .12, H, .05, mul(WHITE, .92)); T("CONC", [w.p(a, F + .12, .05), w.p(b, F + .12, .05), w.p(b, F + .12, 0), w.p(a, F + .12, 0)], WHITE, UP, w.u)


def offset(P, d):
    """Offset a convex polygon (x, z), ordered like the survey rings, outwards by d."""
    W = walls_of(list(P), True); out = []
    for a, b in zip([W[-1]] + W[:-1], W):
        e = turn(a, b); q = b.p(-d * e, 0, d); out.append((float(q[0]), float(q[2])))
    return out


def hip(P, run, rise, y=None, deck="ROOF", over=OVER):
    """Hipped roof on a quad: four slopes up to a flat deck. Overlapping hips of one pitch meet in true valleys."""
    y = Y_EAVE if y is None else y; A, B = offset(P, over), offset(P, over - run)
    for i in range(4):
        j = (i + 1) % 4; ax = unit(V(A[j][0] - A[i][0], 0, A[j][1] - A[i][1])); T("SHINGLE", [(A[i][0], y, A[i][1]), (A[j][0], y, A[j][1]), (B[j][0], y + rise, B[j][1]), (B[i][0], y + rise, B[i][1])], SLATE, UP, ax)
    T(deck, [(x, y + rise, z) for x, z in B], SLATE if deck == "SHINGLE" else WHITE, UP); return B, y + rise


def rtu(x, y, z, sx, sy, sz, fans=2):
    """Packaged rooftop unit: louvred box, curb and condenser fan rings."""
    box("LOUVER", (x, y + .12 + sy / 2, z), (sx, sy + .24, sz), GALV)
    for i in range(fans):
        t = (i + .5) / fans - .5; c = (x + (sx * t if sx >= sz else 0), y + .24 + sy, z + (sz * t if sz > sx else 0)); r = min(sx, sz, max(sx, sz) / fans) * .36
        T("STEEL", [(c[0] + r * math.cos(k * math.pi / 4), c[1] + .02, c[2] + r * math.sin(k * math.pi / 4)) for k in range(8)], BLACK, UP)


def screen(x0, x1, z0, z1, y, h, col=SILVER):
    """Mechanical screen: thin ribbed metal fence, both faces."""
    for w in walls_of([(x0, z1), (x1, z1), (x1, z0), (x0, z0)], True): w.q("VRIB", 0, w.L, y, y + h, .05, col); w.q("VRIB", 0, w.L, y, y + h, -.05, mul(col, .8), True); T("PAINT", [w.p(0, y + h, .05), w.p(w.L, y + h, .05), w.p(w.L, y + h, -.05), w.p(0, y + h, -.05)], col, UP, w.u)


def solar(x0, x1, z0, z1, y, tilt=.25):
    T("SOLAR", [(x0, y + .12, z1), (x1, y + .12, z1), (x1, y + .12 + tilt, z0), (x0, y + .12 + tilt, z0)], WHITE, UP, (1, 0, 0)); T("STEEL", [(x0, y, z0), (x1, y, z0), (x1, y + .12 + tilt, z0), (x0, y + .12 + tilt, z0)], GALV, (0, 0, -1))


def scene(w, h, reg, depth=3.5, d=-.2, sub=(0, 0, 1, 1), grow=.25):
    """A lit room behind real glass: picture wall, floor, ceiling and two sides."""
    a, b, lo, hi = h[0] - grow, h[1] + grow, h[2], h[3] + .1; z = d - depth; S(reg, w.r(a, b, lo, hi, z), WHITE, sub)
    T("FLOOR", [w.p(a, lo, d), w.p(b, lo, d), w.p(b, lo, z), w.p(a, lo, z)], WHITE, UP, w.u); T("CEIL", [w.p(a, hi, d), w.p(b, hi, d), w.p(b, hi, z), w.p(a, hi, z)], WHITE, -UP, w.u)
    for u, o in ((a, w.u), (b, -w.u)): T("PLASTER", [w.p(u, lo, d), w.p(u, lo, z), w.p(u, hi, z), w.p(u, hi, d)], WHITE, o)


def curtain(w, h, cols, rows, d=-.12, pic=None, col=STEEL, proud=.06, bar=.07, sub=None, deep=True):
    """Aluminium curtain wall: real glass (or a lit picture) behind projecting mullions. rows: heights of the rails."""
    u0, u1, v0, v1 = h
    if pic: S(pic, w.r(*h, d), WHITE, sub or (0, 0, 1, 1))
    else: glass(w.r(*h, d), w.n)
    for i in range(cols + 1): u = u0 + (u1 - u0) * i / cols; w.b("PAINT", max(u0, u - bar / 2), min(u1, u + bar / 2), v0, v1, d, d + proud + .05, col, top=False, ends=deep and not pic)
    for v in (v0 + bar / 2, *rows, v1 - bar / 2): w.b("PAINT", u0, u1, v - bar / 2, v + bar / 2, d, d + proud, col, ends=False, top=deep and not pic, bottom=deep and not pic)


def modwin(w, u, half, v0, v1, k=None):
    """2017 punched window: deep metal reveal and two or three lights."""
    h = (u - half, u + half, v0, v1); w.reveal("PAINT", h, .2, GALV, sill=v0 < F + 2); t = min(1.0, 2 * half / 4.8); a = RNG.choice((0, 1 - t)); S(f"CURT{RNG.randrange(2) if k is None else k}", w.r(*h, -.2), WHITE, (a, .1, a + t, .1 + min(.88, (v1 - v0) / 3.6)))
    return h


# ------------------------------------------------------------------------------------------------ main building, B16
SC = [M[2], *M[3:16], M[16], M[21]]                     # court side, west to east
OW, SWW, IW, N1, N2, N3, N4, CT, N5, N6, N7, N8, IE, SEW, OE = SOUTH = walls_of(SC)
NS_E, N_E, N_W, NS_W = Wall(M[24], M[25]), Wall(M[25], M[26]), Wall(M[29], M[30]), Wall(M[30], M[31])
PV = 963.1                                              # both wing pavilions centre here: the survey shows the east one
WELL = Y_EAVE + 3.1                                     # flat of the main roof


def build_main():
    global OBJ
    OBJ = "Franklin_Main"; sk = SKIRT["B16"]; br = lambda w, H, a=0.0, b=None: w.skin("BRICK", a, w.L if b is None else b, F + .1, Y_BR, H, 0, OLD)
    for w in SOUTH: base(w, sk)
    # wing ends facing Woodward: eleven sash to a floor
    for w in (SWW, SEW):
        m = (w.L - 3.5) / 10; br(w, two_floors(w, [1.75 + m * k for k in range(11)])); quoins(w, 0, 1, F + .15, Y_BR - .05); quoins(w, w.L, -1, F + .15, Y_BR - .05)
    # court faces: blank end, door pavilion, then eight windows to the corner. Outer faces: the same, unbroken
    for w, flip in ((IW, False), (IE, True)):
        U = lambda t: w.L - t if flip else t; c = abs(w.p(0, 0)[2] - PV); br(w, two_floors(w, [U((w.L - c if flip else c) + 4.15 + 1.95 * k) for k in range(8)]) + pavilion(w, c, 5.6, True)); quoins(w, U(0), -1 if flip else 1, F + .15, Y_BR - .05)
    for w, flip in ((OW, True), (OE, False)):
        U = lambda t: w.L - t if flip else t; c = abs(w.p(0, 0)[2] - PV); t = w.L - c if flip else c; br(w, two_floors(w, [U(t + 4.0 + 2.05 * k) for k in range(12)], proud=True) + pavilion(w, c, 5.2, True, flat=True)); quoins(w, U(0), -1 if flip else 1, F + .15, Y_BR - .05, flat=True)
    for w in (N1, N2, N3, N4, N5, N6, N7, N8): br(w, [])
    # --- court front: six windows each side of the projecting entrance bay
    w = CT; c = w.L / 2; half = 4.4; bay = Wall(w.xz(c - half, .25), w.xz(c + half, .25)); L = bay.L; b = L / 2
    H = two_floors(w, [c + s * (half + 1.2 + 1.82 * k) for s in (-1, 1) for k in range(6)]); br(w, [h for h in H if h[1] < c], 0, c - half); br(w, [h for h in H if h[0] > c], c + half)
    for u, o in ((c - half, -w.u), (c + half, w.u)): T("BRICK", [w.p(u, F - .1, 0), w.p(u, F - .1, .25), w.p(u, Y_BR, .25), w.p(u, Y_BR, 0)], OLD, o)
    base(bay, sk, F + .02); holes = []
    for k in (-1, 0, 1):                                # three stone portals under three tall round-headed windows
        u = b + 2.36 * k; p = (u - .82, u + .82, F + .0, F + 2.50); bay.reveal("LIME", p, .40, LIMEC, sill=False); S("DOORP", bay.r(*p, -.30)); holes.append(p)
        a = (u - .82, u + .82, F + 4.05, F + 7.76); sp = F + 6.94; bay.reveal("WHITE", (*a[:3], sp), .22, sill=False, head=False); arch_fill(bay, u, .82, sp, n=8, depth=.22); holes.append(a); sill(bay, a[0], a[1], a[2], .2); keystone(bay, u, a[3], 1.1)
        glass([bay.p(x, y, -.16) for x, y in ((u - .82, a[2]), (u + .82, a[2]), (u + .82, sp), (u - .82, sp))], bay.n); A = arcs(u, .82, sp, 8)
        for (x0, y0), (x1, y1) in zip(A, A[1:]): T_glass([bay.p(u, sp, -.16), bay.p(x0, y0, -.16), bay.p(x1, y1, -.16)], bay.n)
        for x in (-.41, 0, .41): bay.b("WHITE", u + x - .022, u + x + .022, a[2], sp, -.18, -.12, ends=False, top=False)
        for y in np.linspace(a[2], sp, 7)[1:]: bay.b("WHITE", u - .82, u + .82, y - .02, y + (.05 if y > sp - .1 else .02), -.18, -.115, ends=False, top=False)
        for t in (45, 90, 135): q = V(math.cos(math.radians(t)), math.sin(math.radians(t)), 0); n = V(-q[1], q[0], 0) * .022; T("WHITE", [bay.p(u + x * .8 + n[0] * s, sp + y * .8 + n[1] * s, -.125) for x, y, s in ((0, 0, 1), (q[0], q[1], 1), (q[0], q[1], -1), (0, 0, -1))], WHITE, bay.n)
    scene(bay, (b - 3.5, b + 3.5, F + 3.95, F + 7.8), "LIBRARY", 4.2, -.3)
    bay.skin("BRICK", 0, L, F - .05, Y_BR, holes, 0, OLD); doors = holes[::2]
    bay.skin("LIME", b - 3.62, b + 3.62, F + .0, F + 3.60, doors, .09, LIMEC)
    for s in (-1, 1): T("LIME", [bay.p(b + s * 3.62, F, 0), bay.p(b + s * 3.62, F, .09), bay.p(b + s * 3.62, F + 3.6, .09), bay.p(b + s * 3.62, F + 3.6, 0)], LIMEC, bay.u * s)
    bay.b("LIME", b - 3.80, b + 3.80, F + 3.60, F + 3.78, 0, .34, LIMEC, bottom=True); bay.b("LIME", b - 3.7, b + 3.7, F + 3.78, F + 3.92, 0, .22, LIMEC)
    for k in (-1, 0, 1):
        u = b + 2.36 * k; bay.b("LIME", u - .95, u + .95, F + 2.66, F + 2.86, .09, .20, LIMEC, bottom=True); bay.b("LIME", u - .52, u + .52, F + 2.98, F + 3.42, .09, .14, mul(LIMEC, .93)); keystone(bay, u, F + 2.46, 1.0, .24)
    for k in (-1.5, -.5, .5, 1.5): u = b + 2.36 * k; bay.b("LIME", u - .17, u + .17, F, F + 2.62, .09, .17, LIMEC, top=True); bay.b("LIME", u - .22, u + .22, F, F + .3, .09, .21, LIMEC)
    quoins(bay, 0, 1, F + .1, Y_BR - .05, True); quoins(bay, L, -1, F + .1, Y_BR - .05, True)
    gable(bay, b, L + .9, Y_EAVE - .04, 2.05, .50, .42, "BRICK", OLD, mod=7); onto("WREATH", "BRICK", bay, b - .85, Y_EAVE + .22, 1.7, OLD, .14)
    cornice([Wall(w.xz(0), w.xz(c - half))]); cornice([bay]); cornice([Wall(w.xz(c + half), w.xz(w.L))])
    cornice([OW, SWW, IW, N1, N2, N3, N4]); cornice([N5, N6, N7, N8, IE, SEW, OE])
    onto("NUMBER", "BRICK", SEW, .95, F + 4.05, 1.0, OLD)
    # --- north front: twelve windows each side of the portico; the ground falls, so more of the foundation shows
    for w, s in ((N_E, 1), (N_W, -1)):
        g = (w.L - 2.9) / 11; base(w, sk); br(w, two_floors(w, [1.45 + g * k for k in range(12)])); quoins(w, 0 if s > 0 else w.L, s, F + .15, Y_BR - .05)
    for w in (NS_E, NS_W): base(w, sk); br(w, [])
    cornice([NS_E, N_E]); cornice([N_W, NS_W])
    # --- two-storey links to the side wings
    for (a, b_), (c_, d) in (((M[0], M[2]), (M[31], M[33])), ((M[21], M[22]), (M[23], M[24]))):
        for w in (Wall(a, b_), Wall(c_, d)):
            mid = w.L / 2; n = 2 if w.L < 11 else 3; sk2 = sk - .2; base(w, sk2); lo = F + 7.3
            w.skin("BRICK", 0, w.L, F + .1, lo, [sash(w, mid + 2.3 * (k - (n - 1) / 2), p, q) for k in range(n) for p, q in ((S1, H1), (S2, F + 7.0))], 0, OLD); cornice([w], lo); solid(w, 0, w.L, sk2, lo + .7, -.5, .05)
        p, q = Wall(a, b_), Wall(c_, d); r = (V(*a) + V(*d)) / 2, (V(*b_) + V(*c_)) / 2; y = F + 7.3 + .78
        for w in (p, q):
            A, B = (w.p(-3.2, y, OVER), w.p(w.L + 3.2, y, OVER)); R0, R1 = ((r[0], r[1]) if w is p else (r[1], r[0])); T("SHINGLE", [A, B, V(R1[0], y + 1.85, R1[1]) + w.u * 3.2, V(R0[0], y + 1.85, R0[1]) - w.u * 3.2], SLATE, UP, w.u)


def T_glass(pts, out):
    if normal([V(*p) for p in pts]) @ np.array(out, float) < 0: pts = pts[::-1]
    emit("FH_Glass", pts, [(0, 0), (1, 0), (1, 1)], WHITE)


def onto(reg, band, w, u, v, width, col=WHITE, d=.02):
    """Letters fixed straight to a wall: the picture's background is sampled from the same courses it covers."""
    _, (_, _, W, H) = REGIONS[reg]; h = width * H / W; s0 = float(w.p(u, 0) @ w.u); ONTO[reg] = (band, s0, s0 + width, v, v + h); S(reg, w.r(u, u + width, v, v + h, d), col)


def on_line(a, b, z):
    t = (z - a[1]) / (b[1] - a[1]); return a[0] + (b[0] - a[0]) * t, z


def build_main_roof():
    global OBJ
    OBJ = "Franklin_Main"; run, rise = 6.0, 3.1; NL = lambda x: (x, M[30][1] + (M[25][1] - M[30][1]) * (x - M[30][0]) / (M[25][0] - M[30][0])); wl = lambda z: on_line(M[2], M[3], z); el = lambda z: on_line(M[16], M[21], z)
    x0, x1 = wl(M[30][1])[0], el(M[25][1])[0]
    hip([wl(932.8), el(933.4), NL(x1), NL(x0)], run, rise, deck="SHINGLE")                                              # bar
    hip([M[9], M[10], NL(M[10][0]), NL(M[9][0])], run, rise, deck="ROOF")                                               # centre block
    for P, inner in (([wl(956), (M[6][0], 956), NL(M[6][0]), NL(x0)], 0), ([(M[13][0], 956), el(956), NL(x1), NL(M[13][0])], 1)): hip(P, run, rise, deck="SHINGLE")
    for P in ([M[3], M[4], M[5], wl(942.6)], [M[15], M[16], el(943.1), M[14]]):
        B, y = hip(P, 7.0, 7.0 * rise / run, deck="ROOF"); x, z = np.mean(B, 0); rtu(x + 1.2, y, z - 5.0, 2.6, 1.0, 1.6, 2); tube("PAINT", (x - 1.4, y, z + 3), (x - 1.4, y + .9, z + 3), .16, .16, 6, GALV); box("LOUVER", (x - .4, y + .3, z + 6.2), (.9, .6, .9), GALV)
    for dx in (-6.8, 6.3): rtu(AX + dx, WELL, 929.2, 1.7, .7, 1.5, 1)


# ------------------------------------------------------------------------------------------------ clock tower
def octo(name, y0, r0, y1, r1, c, col=WHITE, n=8, rot=math.pi / 8):
    """Flat-sided ring of a polygonal turret."""
    for i in range(n):
        a, b = rot + 2 * math.pi * i / n, rot + 2 * math.pi * (i + 1) / n; P = lambda r, t, y: (c[0] + r * math.cos(t), y, c[1] + r * math.sin(t)); m = (a + b) / 2
        if abs(y1 - y0) < 1e-6: T(name, [P(r0, a, y0), P(r0, b, y0), P(r1, b, y1), P(r1, a, y1)], col, (0, 1 if r1 < r0 else -1, 0), (-math.sin(m), 0, math.cos(m)))
        else: T(name, [P(r0, a, y0), P(r0, b, y0), P(r1, b, y1), P(r1, a, y1)], col, (math.cos(m), (r0 - r1) / (y1 - y0), math.sin(m)))


def stage(name, half, y0, y1, c, col=WHITE, top=None):
    for w in square(half, c): w.q(name, 0, w.L, y0, y1, 0, col)
    if top is not None: T(name, [(c[0] + a * half, y1, c[1] + b * half) for a, b in ((-1, 1), (1, 1), (1, -1), (-1, -1))], col, UP)


def square(half, c):
    return walls_of([(c[0] - half, c[1] + half), (c[0] + half, c[1] + half), (c[0] + half, c[1] - half), (c[0] - half, c[1] - half)], True)


def build_tower():
    """White timber clock tower: balustraded base, rusticated stage, four clocks, octagonal belfry, slate-grey spire, weather vane."""
    global OBJ
    OBJ = "Franklin_Main"; c = (AX, 929.4); y = WELL; moulding = lambda half, prof: chain(square(half, c), lambda w, a, b: w.run("WHITE", prof, a, b), True)
    stage("WHITE", 3.10, y - .4, y + 1.0, c, top=1); moulding(3.10, [(0, y + .82), (.12, y + .88), (.12, y + 1.0), (0, y + 1.02)])
    for w in square(3.02, c):                           # balustrade
        w.b("WHITE", .2, w.L - .2, y + 1.98, y + 2.10, -.16, 0, ends=False, bottom=True); w.q("WHITE", .2, w.L - .2, y + 1.98, y + 2.1, -.16, back=True); w.b("WHITE", .2, w.L - .2, y + 1.0, y + 1.14, -.14, -.02, ends=False)
        for i in range(6): u = .70 + (w.L - 1.40) * i / 5; tube("WHITE", w.p(u, y + 1.14, -.08), w.p(u, y + 1.98, -.08), .075, .055, 3)
    for sx in (-1, 1):
        for sz in (-1, 1): q = (c[0] + sx * 2.90, c[1] + sz * 2.90); box("WHITE", (q[0], y + 1.65, q[1]), (.42, 1.3, .42)); tube("WHITE", (q[0], y + 2.3, q[1]), (q[0], y + 2.62, q[1]), .08, .20, 6); tube("WHITE", (q[0], y + 2.62, q[1]), (q[0], y + 3.0, q[1]), .20, 0, 6)
    y1 = y + 4.15; stage("WHITE", 2.0, y + 1.0, y1, c)
    for k in range(1, 6): v = y + 1.0 + k * .56; moulding(2.0, [(.05, v), (.05, v + .40), (0, v + .42)]) if k < 5 else None
    moulding(2.0, [(.0, y1 - .30), (.10, y1 - .24), (.28, y1 - .10), (.28, y1), (-.25, y1 + .06)])
    y2 = y1 + 2.45; stage("WHITE", 1.72, y1, y2, c)
    for w in square(1.72, c):                           # clock faces under broken pediments, with console blocks at the corners
        m = w.L / 2; v = y1 + 1.22; n = 12; R = [(m + .76 * math.cos(2 * math.pi * i / n), v + .76 * math.sin(2 * math.pi * i / n)) for i in range(n)]; mat, (X, Y, W, H) = REGIONS["CLOCK"]
        emit(mat, [w.p(a, b, .10) for a, b in R], [((X + W * (.5 + (a - m) / 1.52 * .98)) / N, 1 - (Y + H * (.5 - (b - v) / 1.52 * .98)) / N) for a, b in R], WHITE)
        for i in range(n): a, b = R[i], R[(i + 1) % n]; o = lambda q, k: (m + (q[0] - m) * k, v + (q[1] - v) * k); T("WHITE", [w.p(*a, .15), w.p(*b, .15), w.p(*o(b, 1.13), .15), w.p(*o(a, 1.13), .15)], WHITE, w.n); T("WHITE", [w.p(*o(a, 1.13), .15), w.p(*o(b, 1.13), .15), w.p(*o(b, 1.13), 0), w.p(*o(a, 1.13), 0)], WHITE, w.u * (a[0] - m) + UP * (a[1] - v))
        for s in (-1, 1): w.b("WHITE", *sorted((m + s * 1.30, m + s * 1.72)), y1 + .06, y1 + 1.5, 0, .20, bottom=False); T("WHITE", [w.p(m + s * 1.72, y2 - .05, .22), w.p(m + s * 1.72, y2 + .1, .22), w.p(m + s * .25, y2 + .62, .22), w.p(m + s * .25, y2 + .42, .22)], WHITE, w.n); T("WHITE", [w.p(m + s * 1.72, y2 + .1, .22), w.p(m + s * .25, y2 + .62, .22), w.p(m + s * .25, y2 + .62, -.5), w.p(m + s * 1.72, y2 + .1, -.5)], WHITE, UP, w.n)
    moulding(1.72, [(0, y2 - .22), (.22, y2 - .05), (.22, y2 + .06), (-.5, y2 + .16)]); r = 1.38
    octo("WHITE", y2 + .1, r + .16, y2 + .62, r + .16, c); octo("WHITE", y2 + .62, r + .16, y2 + .62, r - .05, c); y3 = y2 + 2.75; octo("WHITE", y2 + .6, r, y3, r, c)
    P = [(c[0] + r * math.cos(math.pi / 8 + i * math.pi / 4), c[1] + r * math.sin(math.pi / 8 + i * math.pi / 4)) for i in range(8)]
    for a, b in zip(P, P[1:] + P[:1]):
        w = Wall(b, a); m = w.L / 2; arch_pic("ARCH2", w, m, .33, y2 + .78, y2 + 1.98, .012, 6); w.b("WHITE", m - .06, m + .06, y2 + 2.28, y2 + 2.52, 0, .07, bottom=True)
        tube("WHITE", (a[0], y2 + .62, a[1]), (a[0], y3 - .12, a[1]), .105, .09, 5)
    for a, b, d, e in ((y3 - .18, r + .05, y3, r + .30), (y3, r + .30, y3 + .14, r + .34), (y3 + .14, r + .34, y3 + .24, r - .25)): octo("WHITE", a, b, d, e, c)
    for p in P: q = (c[0] + (p[0] - c[0]) * 1.14, c[1] + (p[1] - c[1]) * 1.14); tube("WHITE", (q[0], y3 + .12, q[1]), (q[0], y3 + .62, q[1]), .12, 0, 4)
    for a, b, d, e in ((y3 + .2, 1.12, y3 + .55, .82), (y3 + .55, .82, y3 + 1.05, .46), (y3 + 1.05, .46, y3 + 1.75, .20), (y3 + 1.75, .20, y3 + 2.0, .10)): octo("STEEL", a, b, d, e, c, SLATE)
    z = y3 + 2.0; tube("STEEL", (c[0], z, c[1]), (c[0], z + 1.7, c[1]), .045, .02, 5, BLACK); octo("STEEL", z + .14, .05, z + .28, .17, c, BLACK, 6); octo("STEEL", z + .28, .17, z + .42, .05, c, BLACK, 6)
    for d in ((1, 0), (0, 1)): box("STEEL", (c[0], z + .78, c[1]), (.9 if d[0] else .035, .035, .035 if d[0] else .9), BLACK, skip="")
    for s in (1, -1): T("STEEL", [(c[0] + s * a, z + b, c[1] + s * .01) for a, b in ((-.48, 1.18), (.18, 1.15), (.18, 1.05), (.52, 1.22), (.18, 1.39), (.18, 1.29), (-.48, 1.34))][:7], BLACK, (0, 0, s))
    TOWER_TOP[0] = z + 1.7


TOWER_TOP = [0.0]


# ------------------------------------------------------------------------------------------------ north portico
YT = F - .45                                            # terrace in front of the portico, three risers down


def column(x, z, y0, y1, r=.33):
    box("LIME", (x, y0 + .09, z), (r * 2.9, .18, r * 2.9), LIMEC); tube("WHITE", (x, y0 + .18, z), (x, y0 + .36, z), r * 1.34, r * 1.08, 12); n = 14; tube("WHITE", (x, y0 + .36, z), (x, y1 - .42, z), r, r * .84, n)
    tube("WHITE", (x, y1 - .42, z), (x, y1 - .16, z), r * .88, r * 1.22, 12); box("WHITE", (x, y1 - .08, z), (r * 2.75, .16, r * 2.75), skip="")


def pier(x, z, y0, y1, s=.66):
    box("LIME", (x, y0 + .15, z), (s + .16, .30, s + .16), LIMEC); box("WHITE", (x, (y0 + .3 + y1 - .3) / 2, z), (s, y1 - y0 - .6, s), skip="tb"); box("WHITE", (x, y1 - .15, z), (s + .14, .30, s + .14), skip="t")


def build_portico():
    global OBJ
    OBJ = "Franklin_Main"; x0, x1 = M[28][0], M[27][0]; zb, zf = (M[29][1] + M[26][1]) / 2, (M[28][1] + M[27][1]) / 2 - .35; c = (x0 + x1) / 2; top = F + 7.45; sk = SKIRT["B16"]
    w = Wall((x1, zb), (x0, zb)); L = w.L; m = L / 2; holes = []
    for k in (-1, 0, 1):                                # stone door cases below, arched French doors with iron balconies above
        u = m + 2.72 * k; p = (u - .86, u + .86, F, F + 2.95); w.reveal("LIME", p, .3, LIMEC, sill=False); S("DOORP", w.r(*p, -.25)); holes.append(p); w.b("LIME", u - 1.24, u + 1.24, F + 3.30, F + 3.52, 0, .26, LIMEC, bottom=True); keystone(w, u, F + 2.95, .9, .14)
        v, sp = F + 4.05, F + 6.25; holes.append((u - .82, u + .82, v, sp + .82)); w.reveal("WHITE", (u - .82, u + .82, v, sp), .2, sill=True, head=False); arch_fill(w, u, .82, sp, n=8, depth=.2)
        glass(w.r(u - .82, u + .82, v, sp, -.16), w.n); A = arcs(u, .82, sp, 8)
        for a, b in zip(A, A[1:]): T_glass([w.p(u, sp, -.16), w.p(*a, -.16), w.p(*b, -.16)], w.n)
        for x, t in ((-.78, .05), (-.41, .02), (0, .05), (.41, .02), (.78, .05)): w.b("WHITE", u + x - t, u + x + t, v, sp, -.19, -.11, ends=False, top=False)
        for y in (v + .30, v + .95, v + 1.55, sp): w.b("WHITE", u - .82, u + .82, y - .03, y + .03, -.19, -.115, ends=False, top=False)
        for t in (36, 72, 108, 144): q = (math.cos(math.radians(t)), math.sin(math.radians(t))); T("WHITE", [w.p(u + a * .8 - q[1] * .02 * s, sp + b * .8 + q[0] * .02 * s, -.12) for a, b, s in ((0, 0, 1), (*q, 1), (*q, -1), (0, 0, -1))], WHITE, w.n)
        w.b("LIME", u - 1.15, u + 1.15, v - .20, v, 0, .62, LIMEC, bottom=True); keystone(w, u, sp + .82, 1.0, .1)                            # balconette
        w.b("STEEL", u - 1.08, u + 1.08, v + .92, v + .98, .52, .57, BLACK, bottom=True)
        for i in range(10): x = u - 1.06 + 2.12 * i / 9; w.b("STEEL", x - .012, x + .012, v, v + .92, .53, .555, BLACK, ends=False, top=False)
        for s in (-1, 1): w.b("STEEL", *sorted((u + s * 1.03, u + s * 1.08)), v + .92, v + .98, 0, .55, BLACK, ends=True)
    scene(w, (m - 4.0, m + 4.0, F + 3.95, F + 7.2), "LOBBY", 4.5, -.3)
    w.skin("LIME", m - 4.05, m + 4.05, F, F + 3.30, holes[::2], .07, LIMEC); w.skin("BRICK", 0, L, F - .1, Y_BR + .3, holes, 0, OLD)
    for s in (-1, 1): T("LIME", [w.p(m + s * 4.05, F, 0), w.p(m + s * 4.05, F, .07), w.p(m + s * 4.05, F + 3.3, .07), w.p(m + s * 4.05, F + 3.3, 0)], LIMEC, w.u * s)
    # stylobate, three broad risers to the terrace, columns
    d = zb - zf; fl = Wall((x1 + .25, zf - .45), (x0 - .25, zf - .45)); T("PAVE", [(x0 - .25, F, zb), (x1 + .25, F, zb), (x1 + .25, F, zf - .45), (x0 - .25, F, zf - .45)], WHITE, UP); fl.q("LIME", 0, fl.L, F - .15, F, 0, LIMEC)
    for s, x in ((-1, x0 - .25), (1, x1 + .25)): T("CONC", [(x, sk, zb), (x, sk, zf - 1.3), (x, F - .3, zf - 1.3), (x, F, zf - .45), (x, F, zb)], WHITE, (s, 0, 0))
    for i in (1, 2): a = (i - 1) * .40; T("LIME", [fl.p(0, F - .15 * i, a), fl.p(fl.L, F - .15 * i, a), fl.p(fl.L, F - .15 * i, a + .40), fl.p(0, F - .15 * i, a + .40)], LIMEC, UP, fl.u); fl.q("LIME", 0, fl.L, F - .15 * (i + 1), F - .15 * i, a + .40, LIMEC)
    zc = zf + .10; e = (x1 - x0) / 2 - .42
    for s in (-1, 1): pier(c + s * e, zc, F, top); column(c + s * (e - .98), zc, F, top); column(c + s * 1.46, zc, F, top); pier(c + s * e, zb - .30, F, top)
    # entablature with the carved name, flat ceiling, pediment
    en = walls_of([(x1 + .02, zb), (x1 + .02, zf - .28), (x0 - .02, zf - .28), (x0 - .02, zb)]); inn = .74
    for q in en: q.q("WHITE", 0, q.L, top, Y_BR + .22, 0)
    q = en[1]; onto("FRIEZE", "WHITE", q, q.L / 2 - 4.35, top + .16, 8.7); T("WHITE", [(x0, top, zb), (x1, top, zb), (x1, top, zf - .28), (x0, top, zf - .28)], mul(WHITE, .9), -UP)
    for v in (top + .06, ): chain(en, lambda w_, a, b: w_.run("WHITE", [(0, v - .06), (.05, v - .06), (.05, v + .03), (0, v + .05)], a, b))
    cornice(en, Y_BR + .02); q = en[1]; gable(q, q.L / 2, q.L + 2 * OVER, Y_EAVE, 2.95, OVER, .50, "WHITE", WHITE, back=-(930.0 - zf), tymp_d=.06, mod=11); onto("CREST", "WHITE", q, q.L / 2 - 2.1, Y_EAVE + .34, 4.2, d=.085)
    solid(w, 0, L, sk, Y_EAVE, -.5, .1); slab(x0 - .25, x1 + .25, zf - .45, zb, F)
    for i in (1, 2): slab(x0 - .25, x1 + .25, zf - .45 - .4 * i, zf - .45 - .4 * (i - 1), F - .15 * i)
    for s in (-1, 1): mark("PROP", (c + s * e, F + 1.5, zc), None, (.8, 3.0, .8)); post(c + s * (e - .98), F, zc, .36, 7.4); post(c + s * 1.46, F, zc, .36, 7.4)
    # terrace with a curved concrete wall and two benches
    xs = np.linspace(-5.75, 5.75, 8); zt = lambda t: 907.3 + 1.5 * (t / 5.75) ** 2; E0 = [(AX + t, zt(t)) for t in xs]; zs = zf - 1.25
    for a, b in zip(E0, E0[1:]):
        T("PAVE", [(a[0], YT, zs), (b[0], YT, zs), (b[0], YT, b[1]), (a[0], YT, a[1])], WHITE, UP); g = Wall(b, a); lo = ring_min([a, b]) - 1.2; g.q("CONC", 0, g.L, lo, YT + .62); g.q("CONC", 0, g.L, YT, YT + .62, -.28, back=True)
        T("CONC", [g.p(0, YT + .62, 0), g.p(g.L, YT + .62, 0), g.p(g.L, YT + .62, -.28), g.p(0, YT + .62, -.28)], WHITE, UP, g.u); solid(g, 0, g.L, lo, YT + .62, -.28, 0)
    for s in (-1, 1): x = AX + s * 5.75; T("CONC", [(x, 62.4, zt(5.75)), (x, 62.4, zs), (x, YT, zs), (x, YT, zt(5.75))], WHITE, (s, 0, 0)); bench(AX + s * 3.4, YT, 910.2, 1.9, .5)
    slab(AX - 5.75, AX + 5.75, 908.2, zs, YT)


def bench(x, y, z, sx, sz, kind="CONC"):
    box(kind, (x, y + .41, z), (sx, .10, sz), WHITE, skip="" if kind != "CONC" else "b")
    box("CONC" if kind == "CONC" else "STEEL", (x, y + .18, z), (sx * .72, .36, sz * .72), GALV if kind == "CONC" else BLACK, skip="bt")
    mark("PROP", (x, y + .23, z), None, (sx, .46, sz))


# ------------------------------------------------------------------------------------------------ old side wings (north parts of B8 and B15)
def old_wing(ring_pts, name, sk, court, link):
    """Hipped two-storey block on a concrete basement. ring_pts: NW, SW, SE, NE. court: which long side looks on the lawn."""
    global OBJ
    OBJ = name; nw, sw, se, ne = ring_pts; W, E_, NN = Wall(nw, sw), Wall(se, ne), Wall(ne, nw); bay = recess if name == "Franklin_West" else library
    for w, side in ((W, "W"), (E_, "E")):
        north = (lambda t, w=w: t) if side == "W" else (lambda t, w=w: w.L - t); H = []; pv = 11.8
        H += two_floors(w, [north(1.9 + 2.25 * k) for k in range(3)], proud=side != court); H += pavilion(w, north(pv), 5.4, False, flat=side != court); quoins(w, north(0), 1 if side == "W" else -1, F + .15, Y_BR - .05, flat=True)
        lawn = side == court; end = abs(link[0] - w.p(north(0), 0)[2]) - 1.3 if lawn else w.L - (1.2 if name == "Franklin_West" else 1.2)
        start = pv + 2.7 + 1.6; n = int((end - start) // 3.02) + 1; us = [start + (end - start - 1.0) * k / (n - 1) for k in range(n)]
        if not lawn:                                    # the survey and ortho put a second pavilion near the south end of the outer faces
            p2 = 932.0 if name == "Franklin_West" else 930.8; t2 = abs(p2 - w.p(north(0), 0)[2]); us = [u for u in us if abs(u - t2) > 3.8]; H += pavilion(w, north(t2), 5.4, True, max(F - .02, walk(*w.xz(north(t2), 1)) + .03), flat=True)
        for u in us: H += bay(w, north(u), not lawn)
        if lawn and abs(link[1] - w.p(north(w.L), 0)[2]) > 4: H += two_floors(w, [north(abs(link[1] - w.p(north(0), 0)[2]) + 2.6 + 2.2 * k) for k in range(2)])
        w.skin("BRICK", 0, w.L, F + .1, Y_BR, H, 0, OLD); basement(w, sk, [north(1.9 + 2.25 * k) for k in range(3)] + [north(u) for u in us[::2]], north(pv)); solid(w, 0, w.L, sk, Y_EAVE, -.5, .07)
    m = (NN.L - 3.6) / 8; us = [1.8 + m * k for k in range(9)]; NN.skin("BRICK", 0, NN.L, F + .1, Y_BR, two_floors(NN, us, proud=True), 0, OLD); basement(NN, sk, us[::2]); quoins(NN, 0, 1, F + .15, Y_BR - .05, flat=True); quoins(NN, NN.L, -1, F + .15, Y_BR - .05, flat=True); solid(NN, 0, NN.L, sk, Y_EAVE, -.5, .07)
    cornice([E_, NN, W]); S_ = Wall(sw, se); cornice([S_]); S_.q("BRICK", 0, S_.L, F + 7.0, Y_BR, 0, OLD)
    B, y = hip([sw, se, ne, nw], 7.3, 7.3 * .5167); x, z = np.mean(B, 0); z0, z1 = B[2][1], B[0][1]
    for k in range(4): zz = z0 + 9 + k * 7.4; box("PAINT", (x, y + .22, zz), (1.5, .44, 1.8), GALV, skip="bt"); E("ice", [(x - .68, y + .46, zz + .82), (x + .68, y + .46, zz + .82), (x + .68, y + .46, zz - .82), (x - .68, y + .46, zz - .82)], UP)
    tube("PAINT", (x + 2, y, z1 - 4), (x + 2, y + .8, z1 - 4), .2, .2, 6, GALV); slab(B[0][0], B[1][0], z0, z1, y)


# ------------------------------------------------------------------------------------------------ 2017 east block: commons, biomedical and culinary
def banner(w, u, v, width, d=.10):
    """HOME OF THE LIGHTNING in maroon and grey: asked for in the brief, not in any photograph."""
    if not BRIEF_ADDITIONS: return
    h = width * 208 / 1024; w.b("PAINT", u - width / 2 - .05, u + width / 2 + .05, v - .05, v + h + .05, 0, d - .02, STEEL, bottom=True); S("LIGHTNING", w.r(u - width / 2, u + width / 2, v, v + h, d))


def build_east_new():
    global OBJ
    OBJ = "Franklin_East"; sk = SKIRT["B15"]; a, b, c, d = EW[13], EW[0], EW[1], EW[2]; zn = 944.2; top = Y_MOD; mid = F + 8.0
    W, So, E_ = Wall(a, b), Wall(b, c), Wall(c, d)
    for w in (W, So, E_): base(w, sk, F + .02); solid(w, 0, w.L, sk, top, -.5, .05) if w is not W else None
    # --- west face: double-height commons on the umbrella terrace, then classrooms
    A0, A1 = 3.4, 23.0; v1 = F + 7.4; at = (A0, A1, F + .05, v1); H = [at]
    for k in range(5): u = 26.2 + 4.55 * k; H += [modwin(W, u, 1.5, F + .9, F + 3.3), modwin(W, u, 1.5, F + 4.9, F + 7.3)]
    W.skin("BRICK", 0, W.L, F, mid, H, 0, NEW); W.reveal("PAINT", at, .30, GALV, sill=False); W.q("PANEL", 2.9, W.L, mid, top - .25, 0, SILVER); W.b("PAINT", A0 - .3, A1 + .3, v1, v1 + .22, 0, 1.5, GALV, bottom=True)
    n = 10; glass(W.r(A0, A1, F + .05, v1, -.24), W.n)
    for i in range(n + 1): u = A0 + (A1 - A0) * i / n; W.b("PAINT", max(A0, u - .05), min(A1, u + .05), F, v1, -.26, -.06, STEEL, top=False)
    for v in (F + .12, F + 2.55, F + 3.75, F + 5.6, v1 - .06): W.b("PAINT", A0, A1, v - .05, v + .05, -.26, -.14, STEEL, ends=False, bottom=True)
    for k in (3, 6): u = A0 + (A1 - A0) * (k + .5) / n; S("DOORG", W.r(u - .93, u + .93, F + .06, F + 2.5, -.20))
    # inside: lit servery wall, mezzanine rail, pendants, tables
    D = 11.5; z = -.3 - D; S("CAFE", W.r(A0 - .3, (A0 + A1) / 2, F, v1, z)); S("CAFE", W.r((A0 + A1) / 2, A1 + .3, F, v1, z), sub=(1, 0, 0, 1))
    T("FLOOR", [W.p(A0 - .3, F, -.2), W.p(A1 + .3, F, -.2), W.p(A1 + .3, F, z), W.p(A0 - .3, F, z)], WHITE, UP, W.u); T("CEIL", [W.p(A0 - .3, v1, -.2), W.p(A1 + .3, v1, -.2), W.p(A1 + .3, v1, z), W.p(A0 - .3, v1, z)], WHITE, -UP, W.u)
    for u, o in ((A0 - .3, W.u), (A1 + .3, -W.u)): T("PLASTER", [W.p(u, F, -.2), W.p(u, F, z), W.p(u, v1, z), W.p(u, v1, -.2)], srgb(206, 208, 206), o)
    for i in range(6):
        for j in range(2):
            q = W.p(A0 + 2.1 + 3.1 * i, F, -3.0 - 4.2 * j); tube("PAINT", q + UP * 4.05, q + UP * 4.75, .11, .11, 5, sw="warm", cap0=False); tb = q + W.u * .9
            if (i + j) % 2: continue
            box("WOOD", tb + UP * .74, (.85, .05, 2.0), BUFF, skip="b"); box("STEEL", tb + UP * .36, (.10, .72, 1.2), BLACK, skip="bt")
            for s in (-1, 1): box("PAINT", tb + V(s * .66, .28, 0), (.34, .38, 1.8), MAROON)
            mark("PROP", tb + UP * .4, None, (1.7, .8, 2.0))
    solid(W, 0, A0, sk, top, -.5, .05); solid(W, A1, W.L, sk, top, -.5, .05); solid(W, A0, A1, F, v1, -.3, -.1); solid(W, A0, A1, v1, top, -.5, .05); banner(W, (A0 + A1) / 2, F + 8.35, 9.6)
    # --- south face to Woodward: glazed stair corner, brick, metal attic; east face: science rooms over the service drive
    g1, g2 = (.9, 7.9, F + .1, F + 3.55), (.9, 7.9, F + 4.35, F + 7.8); H = [g1, g2]
    for k in range(3): u = 10.9 + 3.9 * k; H += [modwin(So, u, 1.35, F + .9, F + 3.3), modwin(So, u, 1.35, F + 4.9, F + 7.3)]
    So.skin("BRICK", 0, So.L, F, mid, H, 0, NEW); So.q("PANEL", 0, So.L, mid, top - .25, 0, SILVER)
    for g, r in ((g1, "CURT0"), (g2, "CURT1")): So.reveal("PAINT", g, .2, GALV); curtain(So, g, 6, (g[2] + 1.15, ), -.18, r)
    So.b("PAINT", .7, 8.1, F + 3.62, F + 3.78, 0, 1.2, GALV, bottom=True); banner(So, So.L - 6.0, F + 8.35, 9.0)
    H = [modwin(E_, 3.6 + 4.55 * k, 1.5, p, q) for k in range(9) for p, q in ((F + .9, F + 3.3), (F + 4.9, F + 7.3))]; dr = (44.2, 46.2, F + .02, F + 2.4); E_.reveal("PAINT", dr, .15, GALV, sill=False); S("DOORM", E_.r(*dr, -.15)); H.append(dr)
    E_.skin("BRICK", 0, E_.L, F, mid, H, 0, NEW); E_.q("PANEL", 0, E_.L - 2.9, mid, top - .25, 0, SILVER); E_.b("PAINT", 43.9, 46.5, F + 2.55, F + 2.67, 0, 1.0, GALV, bottom=True)
    # roofs: low link strip against the old hip, then the main deck with its screened plant
    p0, p1 = on_line(a, b, zn), on_line(d, c, zn); NN = Wall(p1, p0); NN.q("PANEL", 0, NN.L, mid - .8, top - .25, 0, SILVER); R = [b, c, p1, p0]; T("ROOF", [(x, mid - .6, z) for x, z in (p0, p1, d, a)], WHITE, UP)
    for w in (Wall(a, p0), Wall(p1, d)): w.run("PAINT", [(0, mid - .2), (.06, mid - .2), (.06, mid + .03), (-.3, mid + .05), (-.3, mid - .62)], 0, 0, SILVER)
    coping(walls_of(R, True), top, top - .7); T("ROOF", [(x, top - .7, z) for x, z in R], WHITE, UP); slab(a[0] + .4, c[0] - .4, zn + .4, b[1] - .4, top - .7); x = 1264.3
    screen(x - 5.1, x + 5.4, 949.5, 983.5, top - .7, 2.0); rtu(x + 1.8, top - .7, 958.5, 3.2, 1.8, 7.0, 3); rtu(x + 1.5, top - .7, 969.5, 2.4, 1.5, 4.2, 3); box("PAINT", (x - 2.2, top - .25, 976.0), (1.1, .8, 9.0), GALV); box("PAINT", (x - .4, top - .25, 979.5), (4.0, .7, .9), GALV)


# ------------------------------------------------------------------------------------------------ 2017 west block and Center for the Arts
def build_west_new():
    global OBJ
    OBJ = "Franklin_West"; sk = SKIRT["B8"]; top, mid = Y_MOD, F + 8.0; P = WW; zc = P[1][1]
    E_, So, W1, Wn, W2 = Wall(P[17], P[19]), Wall(P[16], P[17]), Wall(P[1], P[2]), Wall(P[2], P[5]), None
    for w in (E_, So, W1, Wn): base(w, sk, F + .02); solid(w, 0, w.L, sk, top, -.5, .05)
    H = [modwin(E_, 3.2 + 4.72 * k, 1.55, p, q) for k in range(13) for p, q in ((F + .9, F + 3.3), (F + 4.9, F + 7.3))]; E_.skin("BRICK", 0, E_.L, F, mid, H, 0, NEW); E_.q("PANEL", 0, E_.L, mid, top - .25, 0, SILVER)
    H = [modwin(So, 3.4 + 5.1 * k, 1.75, p, q) for k in range(8) for p, q in ((F + .9, F + 3.3), (F + 4.9, F + 7.3))]; So.skin("BRICK", 0, So.L, F, mid, H, 0, NEW); So.q("PANEL", 0, So.L, mid, top - .25, 0, SILVER)
    H = [modwin(Wn, 3.0 + 4.9 * k, 1.5, F + 4.9, F + 7.3) for k in range(6)]; dr = [(u - 1.7, u + 1.7, F + .02, F + 3.2) for u in (8.0, 14.0)]
    for h in dr: Wn.reveal("PAINT", h, .2, GALV, sill=False); Wn.q("LOUVER", *h, -.2, GALV)                             # shop roll-up doors on the service drive
    Wn.skin("BRICK", 0, Wn.L, F, mid, H + dr, 0, NEW); Wn.q("PANEL", 0, Wn.L, mid, top - .25, 0, SILVER); W1.q("BRICK", 0, W1.L, F, mid, 0, NEW); W1.q("PANEL", 0, W1.L, mid, top - .25, 0, SILVER)
    q0, q1 = P[1], P[19]; old = (P[0][0] + .0, 942.2); NN = Wall(q1, q0); NN.q("PANEL", 0, NN.L, mid - .8, top - .25, 0, SILVER); R = [P[16], P[17], P[19], P[1], P[2], P[5]]; R[0] = (P[5][0], P[16][1])
    coping(walls_of(R, True), top, top - .7)
    for rc in ((R[5][0], R[1][0], P[2][1], R[1][1]),): T("ROOF", [(rc[0], top - .7, rc[3]), (rc[1], top - .7, rc[3]), (rc[1], top - .7, zc), (rc[0], top - .7, zc)], WHITE, UP)
    slab(R[5][0] + .4, R[1][0] - .4, zc + .4, R[1][1] - .4, top - .7); y = top - .7; x = 1148.0; screen(x - 6.0, x + 6.4, 950.5, 991.0, y, 2.0); rtu(x + 2.6, y, 956.5, 2.6, 1.6, 6.0, 3); rtu(x + 3.0, y, 970.0, 2.4, 1.3, 3.0, 2); rtu(x + 3.0, y, 975.5, 2.4, 1.3, 3.0, 2); rtu(x + 1.2, y, 985.5, 3.0, 2.0, 7.0, 3)
    for k, (a, b) in enumerate(((x - 9.6, x + .8), (x + 3.0, x + 12.2))):
        for j in range(3): solar(a + (6 if j == 0 and k == 0 else 0), b, 994.2 + 4.6 * j, 996.6 + 4.6 * j, y)
    # connector between the old hip and the new block
    for a, b in ((old, P[1]), (P[19], (P[20][0], 942.2))): w = Wall(a, b); base(w, sk, F + .02); w.q("BRICK", 0, w.L, F, mid - .2, 0, NEW); w.run("PAINT", [(0, mid - .2), (.06, mid - .2), (.06, mid + .03), (-.3, mid + .05), (-.3, mid - .62)], 0, 0, SILVER); solid(w, 0, w.L, sk, mid, -.5, .05)
    T("ROOF", [(old[0], mid - .6, zc), (P[19][0], mid - .6, zc), (P[20][0], mid - .6, 942.0), (old[0], mid - .6, 942.0)], WHITE, UP)
    # --- theatre: block plinth, ribbed metal above, flush with Woodward
    AT = Y_ARTS; xw, xe, zn, zs = P[12][0], P[5][0], P[9][1], P[15][1]; lo = F + 4.1; SA = Wall(P[15], P[16]); SA2 = Wall(P[16], (xe, P[16][1])); NA = walls_of([P[5], P[6], P[7], P[8], P[9], (xw, zn)])
    base(SA, sk, F + .02, u0=3.9); solid(SA, 3.9, SA.L, sk, AT, -.5, .05); solid(SA2, 0, SA2.L, top, AT, -.5, .05)
    u = 13.6; H = [(a, a + .9, F + .5, F + 3.7) for a in (4.9, 7.6, 10.3, 16.0, 20.5, 25.0, 29.5)]
    for h in H: SA.reveal("PAINT", h, .2, GALV); S("CURT1", SA.r(*h, -.2), sub=(.02, .1, .2, .95))
    rt = Wall((xw, zs - .7), (xw, zs)); rt.q("CMU", 0, rt.L, sk, lo)                                                         # return of the plinth beside the entrance
    SA.skin("CMU", 3.9, SA.L, F, lo, H); SA.b("PAINT", 0, SA.L, lo, lo + .35, 0, .10, GALV, bottom=True)
    SA.q("PANEL", u, SA.L, lo + .35, AT - .25, 0, SILVER); SA2.q("PANEL", 0, SA2.L, top - .5, AT - .25, -.02, SILVER)
    for k in range(8): a = u + 7 + 4.3 * k; SA.b("PAINT", a - .09, a + .09, lo + .35, AT - .3, 0, .22, WHITE, top=False)           # light vertical fins
    G = [(.35, u - .3, lo + .75, lo + 4.0), (.35, u - .3, lo + 4.9, lo + 8.1)]; SA.skin("PANEL", 0, u, lo + .35, AT - .25, G, 0, SILVER)
    for g in G:
        SA.reveal("PAINT", g, .12, GALV); S("CURT0", SA.r(g[0], (g[0] + g[1]) / 2, g[2], g[3], -.12)); S("CURT1", SA.r((g[0] + g[1]) / 2, g[1], g[2], g[3], -.12))
        for k in range(7): a = g[0] + (g[1] - g[0]) * k / 6; SA.b("PAINT", a - .04, a + .04, g[2], g[3], 0, .52, GALV, top=False)
        for k in range(6): v = g[2] + .25 + k * (g[3] - g[2] - .2) / 6; T("PAINT", [SA.p(g[0], v, .58), SA.p(g[1], v, .58), SA.p(g[1], v + .12, .06), SA.p(g[0], v + .12, .06)], SILVER, UP, SA.u); T("PAINT", [SA.p(g[0], v - .02, .58), SA.p(g[1], v - .02, .58), SA.p(g[1], v + .10, .06), SA.p(g[0], v + .10, .06)], mul(SILVER, .6), -UP, SA.u)
    for w in NA: base(w, sk, F + .02); w.q("CMU", 0, w.L, F, lo + 1.0); w.q("PANEL", 0, w.L, lo + 1.0, AT - .25, 0, SILVER); solid(w, 0, w.L, sk, AT, -.5, .05)
    dh = (20.0, 23.4); NA[0].q("LOUVER", *dh, F + .02, F + 3.9, .03, GALV); NA[0].b("PAINT", dh[0] - .3, dh[1] + .3, F + 4.0, F + 4.15, 0, 1.6, GALV, bottom=True)           # scene dock
    ew = Wall((xe, P[16][1]), (xe, P[5][1])); ew.q("PANEL", 0, ew.L, top - .7, AT - .25, 0, SILVER)
    ww = Wall((xw, zn), (xw, P[14][1])); ww.q("PANEL", 0, ww.L, F + 9.0, AT - .25, 0, SILVER); R = [(xw, zs), (xe, zs), (xe, zn), (xw, zn)]; coping(walls_of(R, True), AT, AT - .7); T("ROOF", [(a, AT - .7, b) for a, b in R], WHITE, UP); slab(xw, xe, zn, zs, AT - .7)
    screen(1076.5, 1084.7, 980.8, 998.5, AT - .7, 1.7); rtu(1081.2, AT - .7, 985.5, 2.2, 1.5, 4.4, 2); rtu(1081.2, AT - .7, 993.3, 2.2, 1.5, 4.6, 2); rtu(1121.5, AT - .7, 989.0, 2.6, 1.6, 4.0, 3); rtu(1121.5, AT - .7, 1000.6, 2.2, 1.6, 5.4, 2)
    for k in range(3): box("PAINT", (1110.8, AT - .45, 988.3 + 3.0 * k), (2.6, .5, 1.2), GALV)
    # block-faced stage volume with the name
    v = walls_of([P[9], P[10], P[11], P[12]]); ct = F + 9.5
    v[0].q("CMU", 0, v[0].L, F, ct - .2)
    for w in v: base(w, sk, F + .02); solid(w, 0, w.L, sk, ct, -.5, .05); (w.q("CMU", 0, w.L, F, ct - .2) if w is not v[0] else None)
    chain(v, lambda w, a, b: w.run("PAINT", [(0, ct - .2), (.05, ct - .2), (.05, ct), (-.35, ct + .03), (-.35, ct - .5)], a, b, SILVER)); T("ROOF", [(P[10][0], ct - .45, P[11][1]), (xw, ct - .45, P[11][1]), (xw, ct - .45, zn), (P[10][0], ct - .45, zn)], WHITE, UP)
    onto("ARTS", "CMU", v[1], v[1].L - 5.9, F + 6.0, 4.7)
    # recessed lobby wall and the glazed box over the entrance
    w = Wall(P[12], P[13]); base(w, sk, F + .02); solid(w, 0, w.L, sk, AT, -.5, .05); L = w.L
    for a, b, r in ((F + .05, F + 2.9, 2), (F + 3.3, F + 4.5, 1), (F + 5.3, F + 8.5, 2), (F + 9.1, F + 12.2, 2)):
        g = (0, L, a, b); curtain(w, g, 5, tuple(a + (b - a) * i / r for i in range(1, r)), -.10)
    scene(w, (0, L, F + .05, F + 12.3), "THEATRE", 3.6, -.3, grow=0)
    for a, b in ((F + 2.9, F + 3.3), (F + 4.5, F + 5.3), (F + 8.5, F + 9.1), (F + 12.2, AT - .25)): w.q("VRIB", 0, L, a, b, .0, SILVER)
    bt = AT + .5; bx = walls_of([P[13], P[14], P[15], (P[15][0] + 4.0, P[15][1])]); k = lo
    bx[0].q("PANEL", 0, bx[0].L, k, bt - .2, 0, SILVER); w = bx[1]; L = w.L; G = [(.45, L - .45, k + .75, k + 4.0), (.45, L - .45, k + 4.9, k + 8.1)]; w.skin("PANEL", 0, L, k, bt - .2, G, 0, SILVER)
    for g, r in zip(G, ("LOBBY", "CLASS")):
        w.reveal("PAINT", g, .12, GALV); curtain(w, g, 6, (g[2] + 1.9, ), -.12); S(r, w.r(g[0], g[1], g[2], g[3], -2.6)); T("FLOOR", [w.p(g[0], g[2], -.15), w.p(g[1], g[2], -.15), w.p(g[1], g[2], -2.6), w.p(g[0], g[2], -2.6)], WHITE, UP, w.u); T("CEIL", [w.p(g[0], g[3], -.15), w.p(g[1], g[3], -.15), w.p(g[1], g[3], -2.6), w.p(g[0], g[3], -2.6)], WHITE, -UP, w.u)
    for i in range(7): a = G[0][0] + (G[0][1] - G[0][0]) * i / 6; w.b("PAINT", a - .035, a + .035, k + .5, k + 8.4, 0, .34, SILVER)
    x0, x1 = P[14][0], xw; T("PANEL", [(x0, k, P[14][1]), (x1, k, P[14][1]), (x1, k, zs), (x0, k, zs)], SILVER, -UP); s_ = bx[2]; s_.q("PANEL", 0, 4.0, AT - .25, bt - .2, 0, SILVER); bk = Wall((xw + .1, zs), (xw + .1, P[14][1])); bk.q("PANEL", 0, bk.L, AT - .1, bt - .2, 0, SILVER); coping([bx[0], bx[1], s_, bk], bt, bt - .5); T("ROOF", [(x0, bt - .45, zs), (xw + .1, bt - .45, zs), (xw + .1, bt - .45, P[14][1]), (x0, bt - .45, P[14][1])], WHITE, UP)
    for u_ in (1.8, 4.6): E("warm", [V(x0 + 2.0 + a, k - .01, P[14][1] + u_ + b) for a, b in ((-.14, .14), (.14, .14), (.14, -.14), (-.14, -.14))], -UP)
    dw = Wall((x0 + 2.1, P[14][1] - .0), (x0 + 2.1, zs - .7)); L = dw.L; base(dw, sk, F + .02); curtain(dw, (0, L, F + 2.75, k), 4, (), -.1); scene(dw, (0, L, F + .02, k), "LOBBY", 1.7, -.2, grow=0)
    for i in range(2): S("DOORG", dw.r(.55 + 2.55 * i, 3.0 + 2.55 * i, F + .03, F + 2.7, -.08))
    for a, b in ((0, .55), (3.0, 3.1), (5.55, L)): dw.q("PAINT", a, b, F, F + 2.75, -.07, GALV)
    sg = Wall((x0 + 2.1, zs - .7), (xw, zs - .7)); base(sg, sk, F + .02); curtain(sg, (0, sg.L, F + .05, k), 2, (F + 2.7, ), -.1); solid(dw, 0, L, sk, k, -.3, 0); solid(sg, 0, sg.L, sk, k, -.3, 0); box("PAINT", (x0 + .35, (F + k) / 2, zs - .35), (.36, k - F + .4, .36), SILVER, skip="bt"); mark("PROP", (x0 + .35, F + 1.5, zs - .35), None, (.4, 3.0, .4)); solid(w, 0, w.L, k, bt, -.4, .05)
    # entry plaza, low concrete walls and bike hoops
    gx, gz = np.linspace(1058.5, 1070.9, 5), (994.5, 998.5, 1002.5, 1008.8); ph = lambda x, z: walk(x, z) * (1 - t_(x)) + (F - .03) * t_(x); t_ = lambda x: min(1, max(0, (x - 1060.5) / 6.5)); grid("PAVE", gx, gz, ph); slab(1066.9, 1070.9, 995.9, 1007.8, F - .03)
    for a, b in zip(gx, gx[1:]):
        if b < 1067.2: s = V(b - a, ph(b, 1001) - ph(a, 1001), 0); up = unit(V(-s[1], s[0], 0)); mark("FLOOR", V((a + b) / 2, (ph(a, 1001) + ph(b, 1001)) / 2, 1001.6) - up * .15, np.c_[unit(s), up, V(0, 0, 1)], (float(np.linalg.norm(s)), .3, 14.2))
    for a, b in (((1057.6, 992.8), (1064.3, 994.8)), ((1066.4, 1010.3), (1059.6, 1009.2))): g = Wall(a, b); y = max(walk(*a), walk(*b)) + .62; lo_ = ring_min([a, b]) - .6; box("CONC", g.p(g.L / 2, (y + lo_) / 2, 0), (g.L, y - lo_, .35), WHITE, yaw=-math.atan2(g.u[2], g.u[0])); solid(g, 0, g.L, lo_, y, -.18, .18)
    for i in range(3): hoop(1065.3 + .0, ph(1065.3, 997.4), 996.9 + .9 * i, 0)


# ------------------------------------------------------------------------------------------------ 2017 gymnasium, B17
def block_letter(w, ch, u, v, h, d0, d1, col):
    """Upright sheet-metal capitals built from bars: F, H and S for the vertical FHS."""
    a, t = h * .58, h * .17; B = {"F": [(0, 0, t, h), (t, h - t, a, h), (t, h * .46, a * .86, h * .46 + t)], "H": [(0, 0, t, h), (a - t, 0, a, h), (t, h * .5 - t / 2, a - t, h * .5 + t / 2)],
        "S": [(0, 0, a, t), (a - t, t, a, h * .5 - t / 2), (0, h * .5 - t / 2, a, h * .5 + t / 2), (0, h * .5 + t / 2, t, h - t), (0, h - t, a, h)]}[ch]
    for x0, y0, x1, y1 in B: w.b("PAINT", u + x0, u + x1, v + y0, v + y1, d0, d1, col, bottom=True)


def build_gym():
    global OBJ
    OBJ = "Franklin_Gym"; sk = SKIRT["B17"]; nw, sw, se, ne = GY; W, So, E_, NN = walls_of(list(GY), True); G1, B1, B2, TOP = GF + 4.25, GF + 4.85, GF + 16.3, GF + 18.9; cu = W.L - 5.2
    for w in (W, So, E_, NN): solid(w, 0, w.L, sk, TOP, -.5, .05)
    # --- west face over the track: block base, brick with tall metal slots, metal attic with a window ribbon
    H = []; lo = lambda u: walk(*W.xz(u, 1))
    for k in range(13):
        u = 24.0 + 3.35 * k
        if lo(u) < GF + 1.6 and u < cu - 1: H.append((u - .75, u + .75, GF + 1.75, GF + 3.45))
    for h in H: W.reveal("PAINT", h, .2, GALV); S("CURT0", W.r(*h, -.2), sub=(.1, .1, .45, .5))
    W.skin("CMU", 0, cu, sk, B1, H, 0, mul(WHITE, .94)); slots = [3.2, 5.4, 15.6, 17.8, 22.5, 24.7, 26.9, 34.5, 40.0, 42.4, 48.0, 50.4, 56.5, 59.0]; BH = [(u - .42, u + .42, B1 + .7, B2 - 1.2) for u in slots]
    W.skin("BRICK", 0, cu, B1, B2, BH, 0, NEW)
    for i, h in enumerate(BH):
        W.reveal("PAINT", h, .16, GALV, sill=False); v = h[2] + (5.0 if i > 8 else 0)
        if i == 7: curtain(W, h, 1, (h[2] + 3, h[2] + 6), -.16, "CURT1", sub=(.1, 0, .3, 1))
        else: W.q("VRIB", h[0], h[1], v, h[3], -.14, SILVER); (S("CURT1", W.r(h[0], h[1], h[2], v, -.15), sub=(.1, .1, .28, .95)) if v > h[2] else None)
    RB = [(4.0 + 6.9 * k, 7.4 + 6.9 * k, B2 + .55, B2 + 1.75) for k in range(9)]
    for h in RB: W.reveal("PAINT", h, .12, GALV, sill=False); S("CURT0", W.r(*h, -.12), sub=(0, .2, .7, .5))
    W.skin("PANEL", 0, cu, B2, TOP - .25, RB, 0, SILVER); W.b("PAINT", 0, cu, B1 - .1, B1 + .1, 0, .08, GALV, bottom=True)
    for i, ch in enumerate("FHS"): block_letter(W, ch, cu - 2.35, B2 - 3.2 - 2.45 * i, 1.95, .06, .22, WHITE)
    for u in (10.0, 62.0): W.b("PAINT", u - 1.6, u + 1.6, lo(u) + 2.75, lo(u) + 2.9, 0, 1.4, GALV, bottom=True); S("DOORM", W.r(u - .9, u + .9, lo(u), lo(u) + 2.35, .02))
    # --- glazed south-west corner: three storeys of curtain wall round the lobby stair
    gl = [(GF + 4.45, GF + 7.45), (GF + 9.15, GF + 12.05), (GF + 12.95, GF + 16.1)]; g0 = max(walk(*So.xz(3, 1)), GF) + .02; wg = 13.1
    for w, a, b, n in ((W, cu, W.L, 4), (So, 0, wg, 8)):
        holes = [(a + .2, b - (.2 if w is W else .35), p, q) for p, q in gl]; w.skin("PANEL", a, b, B1 - .6, TOP - .25, holes, 0, SILVER); w.skin("CMU", a, b, sk, B1 - .6, (), 0, mul(WHITE, .94))
        for h in holes:
            w.reveal("PAINT", h, .16, GALV); curtain(w, h, n, (h[2] + (h[3] - h[2]) * .33, h[2] + (h[3] - h[2]) * .67), -.14, deep=False)
            if w is So: scene(w, h, "GYMINT", 4.8, -.2, grow=0)
            else: S("CLASS", w.r(h[0], h[1], h[2], h[3], -1.6))
    # --- south face: brick with four slots, then ribbed metal; balcony, stair and entrance canopy
    a, b = wg, wg + 11.3; BH = [(u - .5, u + .5, GF + 7.8, B2 - 1.5) for u in (wg + 2.1, wg + 4.2, wg + 7.1, wg + 9.2)]; gy = lambda u: walk(*So.xz(u, 1.0)); dr = (wg + 1.5, wg + 3.5, gy(wg + 2.5) + .02, gy(wg + 2.5) + 2.4)
    for h in BH: So.reveal("PAINT", h, .16, GALV, sill=False); So.q("VRIB", h[0], h[1], h[2], h[3] - 2.3, -.14, SILVER); S("CURT1", So.r(h[0], h[1], h[3] - 2.3, h[3], -.15), sub=(.1, .1, .3, .8))
    So.reveal("PAINT", dr, .2, GALV, sill=False); S("DOORM", So.r(*dr, -.2)); So.skin("BRICK", a, b, sk + .8, B2, BH + [dr], 0, NEW); So.q("PANEL", a, b, B2, TOP - .25, 0, SILVER); So.q("PANEL", b, So.L, sk + .8, TOP - .25, 0, SILVER); So.b("PAINT", dr[0] - .3, dr[1] + .3, dr[3] + .15, dr[3] + .3, 0, 1.5, GALV, bottom=True)
    So.q("CMU", a, So.L, sk, sk + .85, .02); bz = 2.6; fl = G1 + .18; T("CONC", [So.p(0, fl, 0), So.p(wg, fl, 0), So.p(wg, fl, bz), So.p(0, fl, bz)], WHITE, UP, So.u); T("PAINT", [So.p(0, fl - .3, 0), So.p(wg, fl - .3, 0), So.p(wg, fl - .3, bz), So.p(0, fl - .3, bz)], GALV, -UP, So.u)
    So.b("PAINT", 0, wg, fl - .3, fl, bz - .06, bz, GALV, top=False); S("DOORG", So.r(1.2, 4.0, fl, fl + 2.5, -.05)); mark("FLOOR", So.p(wg / 2, fl - .15, bz / 2), np.c_[So.u, UP, So.n], (wg, .3, bz))
    for v in (fl + .55, fl + 1.05): So.b("STEEL", 0, wg, v, v + .05, bz - .08, bz - .03, STEEL, ends=False)
    for i in range(8): u = .05 + (wg - .1) * i / 7; So.b("STEEL", u - .025, u + .025, fl, fl + 1.05, bz - .08, bz - .03, STEEL, top=False)
    for u in (.4, wg / 2, wg - .4): So.b("PAINT", u - .1, u + .1, GF - .6, fl - .3, bz - .3, bz - .1, STEEL, top=False); q = So.p(u, 0, bz - .2); post(q[0], GF - .2, q[2], .12, fl - GF)
    ud = Wall(So.xz(.0, .03), So.xz(wg, .03)); S("DOORG", ud.r(.8, 3.6, g0, g0 + 2.45)); S("CURT0", ud.r(5.0, 8.6, g0 + .9, g0 + 2.7))
    h0 = gy(wg + 1.0); n = max(3, round((fl - h0) / .165)) if fl > h0 else 0                                             # stair from the balcony up or down to grade
    for i in range(n): y = fl - (fl - h0) * (i + 1) / n; u = wg + .32 * i; T("CONC", [So.p(u, y, .9), So.p(u + .32, y, .9), So.p(u + .32, y, bz), So.p(u, y, bz)], WHITE, UP, So.u); T("CONC", [So.p(u, y, .9), So.p(u, y, bz), So.p(u, y + (fl - h0) / n, bz), So.p(u, y + (fl - h0) / n, .9)], GALV, So.u)
    banner(So, wg + 5.65, B2 + .42, 9.0)
    # --- east and north: brick with high lights, metal attic
    for w, n in ((E_, 10), (NN, 3)):
        p = w.L / n; base(w, sk, B1 - 1.0); H = [(p * (k + .5) - 1.7, p * (k + .5) + 1.7, B2 - 3.6, B2 - 1.4) for k in range(n)]
        for h in H: w.reveal("PAINT", h, .16, GALV, sill=False); S("CURT0", w.r(*h, -.16), sub=(0, .2, .7, .7))
        w.skin("BRICK", 0, w.L, B1 - 1.0, B2, H, 0, NEW); w.q("PANEL", 0, w.L, B2, TOP - .25, 0, SILVER)
        for k in range(1, n): w.b("PAINT", p * k - .16, p * k + .16, B1 - .9, B2, 0, .12, SILVER, top=False)
    u = E_.L - 30; g = walk(*E_.xz(u, 1)) + .02; S("DOORM", E_.r(u - .95, u + .95, g, g + 2.35, .07)); E_.b("PAINT", u - 1.3, u + 1.3, g + 2.6, g + 2.75, 0, 1.3, GALV, bottom=True)
    # --- roof: nine solar arrays north, penthouse south
    y = TOP - .7; coping([W, So, E_, NN], TOP, y); T("ROOF", [(a, y, b) for a, b in GY], WHITE, UP); slab(nw[0] + .5, ne[0] - .5, nw[1] + .5, sw[1] - .5, y); x = (nw[0] + ne[0]) / 2
    for j in range(5):
        for s in (-1, 1): a = x + (-11.0 if s < 0 else 1.9); solar(a, a + (5.6 if j == 4 and s < 0 else 9.4), 726.5 + 7.5 * j, 729.4 + 7.5 * j, y)
    z0, z1, h = 764.0, 789.3, 3.0; xa, xb = x - 10.9, x + 10.4; screen(xa, xb, z0, z1, y, h); rtu(x - 4.6, y, 776.0, 2.4, 1.6, 6.4, 2); rtu(x + 6.0, y, 771.5, 3.4, 2.0, 8.5, 4); box("PAINT", (x + .6, y + .6, 777.0), (1.0, .9, 15.0), GALV); box("PAINT", (x + 3.4, y + .5, 781.5), (.9, .8, 9.0), GALV)


# ------------------------------------------------------------------------------------------------ grounds
def grid(name, xs, zs, h, col=WHITE):
    for a, b in zip(xs, xs[1:]):
        for c, d in zip(zs, zs[1:]): T(name, [(x, h(x, z), z) for x, z in ((a, d), (b, d), (b, c), (a, c))], col, UP)


def ribbon(P, width, h=walk, step=4.0, col=WHITE, skirt=.35, floor=None):
    """Concrete path draped along a polyline. floor: collider pieces wherever h leaves the terrain by more than this."""
    Q = [V(*P[0])]
    for a, b in zip(P, P[1:]): n = max(1, round(math.dist(a, b) / step)); Q += [V(*a) + (V(*b) - V(*a)) * i / n for i in range(1, n + 1)]
    D = [unit(Q[min(i + 1, len(Q) - 1)] - Q[max(i - 1, 0)]) for i in range(len(Q))]; L = [q + V(d[1], -d[0]) * width / 2 for q, d in zip(Q, D)]; R = [q - V(d[1], -d[0]) * width / 2 for q, d in zip(Q, D)]; p = lambda q, k=0.0: V(q[0], h(*q) - k, q[1])
    for i in range(len(Q) - 1):
        T("PAVE", [p(L[i]), p(L[i + 1]), p(R[i + 1]), p(R[i])], col, UP)
        for A, s in ((L, 1), (R, -1)) if floor is not None else (): d = D[i]; T("CONC", [p(A[i]), p(A[i + 1]), p(A[i + 1], skirt), p(A[i], skirt)], GALV, V(d[1], 0, -d[0]) * s)
        m = (Q[i] + Q[i + 1]) / 2
        if floor is not None and h(*m) - dem(*m) > floor:
            A, B = p(Q[i]), p(Q[i + 1]); t = unit(B - A); s = unit(np.cross(UP, t)); up = np.cross(t, s); mark("FLOOR", (A + B) / 2 - up * .15, np.c_[s, up, t], (width, .30, float(np.linalg.norm(B - A)) + .05))
    return Q


def hoop(x, y, z, yaw):
    c, s = math.cos(yaw), math.sin(yaw); P = [(-.38, 0), (-.34, .84), (.34, .84), (.38, 0)]
    for a, b in zip(P, P[1:]): tube("PAINT", (x + a[0] * c, y + a[1], z + a[0] * s), (x + b[0] * c, y + b[1], z + b[0] * s), .03, .03, 3, GALV)
    mark("PROP", (x, y + .42, z), rot_y(-yaw), (.82, .84, .08))


def lamp(x, z, h=None):
    """Black post with a ring lantern, as along the court walks."""
    y = (h or walk)(x, z); H = 4.3; tube("CONC", (x, y - .5, z), (x, y + .12, z), .24, .20, 5, WHITE, cap=True); tube("STEEL", (x, y + .1, z), (x, y + H, z), .065, .05, 4, BLACK)
    box("STEEL", (x, y + H + .05, z), (.60, .05, .05), BLACK, skip="bt")
    tube("STEEL", (x, y + H + .14, z), (x, y + H + .22, z), .36, .30, 6, BLACK, cap=True); E("warm", [(x + .33 * math.cos(k * math.pi / 3), y + H + .135, z + .33 * math.sin(k * math.pi / 3)) for k in range(6)], -UP); post(x, y, z, .10, H)


def court_h(x, z):
    """Court paving: level with the door sills at the entrance, on the ground eight metres out."""
    t = min(1.0, max(0.0, (z - 941.0) / 8.0)); return (F - .03) * (1 - t) + walk(x, z) * t


def terrace_h(x, z):
    """North paths climb to the portico terrace over their last fourteen metres."""
    t = min(1.0, max(0.0, (abs(x - AX) - 6.0) / 15.0)); return YT * (1 - t) + walk(x, z) * t


def flag(reg, x, y, z, w, h, sag):
    n = 4; P = [(x + w * i / n, y - sag * (i / n) ** 1.5, z + .12 * math.sin(i * 1.7)) for i in range(n + 1)]
    for i in range(n):
        a, b = P[i], P[i + 1]; Q = [(a[0], a[1] - h, a[2]), (b[0], b[1] - h, b[2]), b, a]; S(reg, Q, WHITE, (i / n, 0, (i + 1) / n, 1)); S(reg, [(p[0], p[1], p[2] - .008) for p in (Q[1], Q[0], Q[3], Q[2])], WHITE, ((i + 1) / n, 0, i / n, 1))


def shrub(x, y, z, r, col):
    n = 6; a0 = RNG.random(); R = lambda k, h: [(x + r * k * math.cos(a0 + 2 * math.pi * i / n), y + r * h, z + r * k * math.sin(a0 + 2 * math.pi * i / n)) for i in range(n)]; P = R(.8, 0) + R(1, .55) + [(x, y + r * 1.15, z)]; y0, y1 = SHEETS["FH_Ground"][1]["TURF"]
    emit("FH_Ground", P, [((p[0] * .9 % 2.0) / 24 + .3, 1 - (y0 + 20 + 200 * ((p[2] + p[1]) * .9 % 1)) / N) for p in P], col, [(i, n + i, n + (i + 1) % n, (i + 1) % n) for i in range(n)] + [(n + i, 2 * n, n + (i + 1) % n) for i in range(n)], True)


def statue(x, z):
    """Benjamin Franklin, WPA Oregon Art Project, 1942: cast stone figure facing the field, on a pedestal with side benches."""
    y = walk(x, z); col = srgb(206, 190, 160); grid("PAVE", np.linspace(x - 3.1, x + 3.1, 3), np.linspace(z - 2.1, z + 3.2, 3), walk)
    box("LIME", (x, y + .55, z), (2.05, 2.7, 1.75), col); box("LIME", (x, y + 2.10, z), (1.55, .42, 1.35), col)
    for s in (-1, 1): box("LIME", (x + s * 1.75, y + .30, z), (1.5, 1.6, .42), col); box("LIME", (x + s * 1.75, y + .10, z - .52), (1.5, .75, .66), col); box("LIME", (x + s * 1.75, y + .10, z + .52), (1.5, .75, .66), col)
    nf, sf = Wall((x + .95, z - .875), (x - .95, z - .875)), Wall((x - .95, z + .875), (x + .95, z + .875)); onto("PLAQUE", "LIME", nf, .25, y + .45, 1.4, col, .006); onto("QUOTE", "LIME", sf, .25, y + .90, 1.4, col, .006)
    b = y + 2.31; n = 8; prof = [(.00, .52, .40, 0, 0), (.10, .46, .36, 0, 0), (.55, .44, .33, 0, .02), (1.15, .50, .37, 0, .02), (1.55, .55, .40, 0, 0), (2.05, .46, .34, 0, 0), (2.55, .55, .36, 0, 0), (2.85, .56, .33, 0, 0), (3.02, .34, .25, 0, 0), (3.10, .17, .17, 0, -.02), (3.20, .19, .22, 0, -.05), (3.42, .225, .26, 0, -.06), (3.60, .17, .20, 0, -.05), (3.68, 0.03, .03, 0, -.04)]
    P = [(x + dx + rx * math.cos(2 * math.pi * i / n), b + h, z + dz + rz * math.sin(2 * math.pi * i / n)) for h, rx, rz, dx, dz in prof for i in range(n)]; k = len(prof); y0, y1 = SHEETS["FH_Trim"][1]["LIME"]
    emit("FH_Trim", P, [(abs(2 * (j % n) / n - 1) * .1, 1 - (y1 - 6 - (y1 - y0 - 12) * (j // n) / (k - 1)) / N) for j in range(len(P))], col, [(r * n + i, (r + 1) * n + i, (r + 1) * n + (i + 1) % n, r * n + (i + 1) % n) for r in range(k - 1) for i in range(n)], True)
    for s in (-1, 1): sh, el, ha = (x + s * .52, b + 2.78, z), (x + s * .66, b + 2.12, z - .10), (x + s * .06, b + 2.20, z - .50); tube("LIME", sh, el, .17, .23, 7, col); tube("LIME", el, ha, .24, .11, 7, col, cap=True)           # wide cuffs, hands together
    tube("LIME", (x + .05, b + 2.42, z - .50), (x + .12, b + 1.92, z - .52), .05, .05, 6, col, cap=True, cap0=True)                                            # the scroll
    for s in (-1, 1): box("LIME", (x + s * .20, b + .07, z - .44), (.26, .16, .46), col)
    tube("LIME", (x, b + 3.48, z + .10), (x, b + 2.86, z + .20), .22, .28, 7, col)                                                                            # long hair at the back
    mark("PROP", (x, y + 1.15, z), None, (2.1, 2.5, 1.8))
    for s in (-1, 1): mark("PROP", (x + s * 1.75, y + .35, z), None, (1.5, 1.2, 1.7))


def umbrella(x, y, z, open_):
    """Picnic table, with a red umbrella where the ortho shows one."""
    box("WOOD", (x, y + .74, z), (1.5, .06, 1.5), BUFF, skip="b"); tube("STEEL", (x, y, z), (x, y + .72, z), .06, .06, 5, BLACK)
    for s in (-1, 1): box("WOOD", (x + s * 1.0, y + .22, z), (.36, .44, 1.5), BUFF)
    if open_: tube("STEEL", (x, y + .7, z), (x, y + 2.7, z), .025, .025, 4, GALV); tube("PAINT", (x, y + 2.15, z), (x, y + 2.68, z), 1.35, 0, 8, RED); T("PAINT", [(x + 1.33 * math.cos(k * math.pi / 4), y + 2.16, z + 1.33 * math.sin(k * math.pi / 4)) for k in range(8)], mul(RED, .6), -UP)
    mark("PROP", (x, y + .4, z), None, (2.2, .8, 2.2))


def canopy(P, width, lift, step):
    """Solar-topped covered walk: paving, steel Y-posts, a thin roof on beams."""
    Q = ribbon(P, width + .6, walk, step); hs = [walk(*q) for q in Q]; k = np.polyfit(range(len(Q)), hs, 1); top = [max(np.polyval(k, i), hs[i] - .35) + lift for i in range(len(Q))]
    D = [unit(Q[min(i + 1, len(Q) - 1)] - Q[max(i - 1, 0)]) for i in range(len(Q))]; nrm = [V(d[1], -d[0]) for d in D]; at = lambda i, o, y: V(Q[i][0] + nrm[i][0] * o, top[i] + y, Q[i][1] + nrm[i][1] * o); h = width / 2
    for i in range(len(Q) - 1):
        d = V(D[i][0], 0, D[i][1]); n = V(nrm[i][0], 0, nrm[i][1]); T("PAINT", [at(i, h, .16), at(i + 1, h, .16), at(i + 1, -h, .0), at(i, -h, .0)], SILVER, UP, d); T("VRIB", [at(i, h, .0), at(i + 1, h, .0), at(i + 1, -h, -.16), at(i, -h, -.16)], STEEL, -UP, d)
        for s, y in ((1, .0), (-1, -.16)): T("PAINT", [at(i, s * h, y), at(i + 1, s * h, y), at(i + 1, s * h, y + .16), at(i, s * h, y + .16)], STEEL, n * s)
        g = lambda i_, o, t: at(i_, o, .22) + (at(i_ + 1, o, .22) - at(i_, o, .22)) * t; T("SOLAR", [g(i, h * .72, .16), g(i, h * .72, .84), g(i, -h * .72, .84), g(i, -h * .72, .16)], WHITE, UP, d)
    for i in range(0, len(Q), 1 if step > 4 else 2):
        for s in (1, -1): a = at(i, s * h * .55, -.06); g = walk(a[0], a[2]); tube("STEEL", (a[0], g - .3, a[2]), a, .09, .09, 4, BLACK); post(a[0], g, a[2], .11, float(a[1] - g))
    for s, e in ((1, 0), (-1, len(Q) - 1)): T("PAINT", [at(e, h, 0), at(e, -h, -.16), at(e, -h, 0), at(e, h, .16)], STEEL, V(D[e][0], 0, D[e][1]) * -s)
    return Q


def build_site():
    global OBJ
    OBJ = "Franklin_Site"
    # --- entrance court: paving, planting beds, benches, walks either side of the lawn panel, bike hoops, lamps
    zc = M[9][1] + .30; rows = (zc, 943.5, 947.0, 951.0, 955.5, 960.0, 965.2); grid("PAVE", (AX - 7.3, AX - 4.4, AX, AX + 4.4, AX + 7.3), rows, court_h)
    for a, b in zip(rows, rows[1:3]): A, B = court_h(AX, a), court_h(AX, b); t = unit(V(0, B - A, b - a)); up = np.cross(t, V(1, 0, 0)); mark("FLOOR", V(AX, (A + B) / 2, (a + b) / 2) - up * .15, np.c_[V(1, 0, 0), up, t], (14.6, .3, float(math.hypot(b - a, B - A)) + .03))
    for s in (-1, 1):
        x0, x1 = sorted((AX + s * 7.3, AX + s * 11.55)); grid("TURF", (x0, x1), (943.3, 948.5, 954.0, 959.4), lambda x, z: court_h(x, z) - .03, MULCH); grid("PAVE", (x0, x1), (959.4, 965.2), court_h)
        for k in range(5): shrub(AX + s * RNG.uniform(8.2, 10.8), walk(AX + s * 9.5, 945 + 3.0 * k) - .05, 944.8 + 3.0 * k, RNG.uniform(.45, .75), srgb(52 + RNG.randrange(24), 84 + RNG.randrange(20), 44))
        for k in range(4): z = 946.6 + 3.7 * k; bench(AX + s * 6.85, court_h(AX + s * 6.85, z), z, .5, 1.8, "WOOD")
        for k in range(4): hoop(AX + s * 9.4, court_h(AX + s * 9.4, 960.7 + 1.1 * k), 960.7 + 1.1 * k, 0)
        ribbon([(AX + s * 5.9, 965.2), (AX + s * 5.9, 989.0)], 3.7); ribbon([(AX + s * 7.7, 978.6), (AX + s * 33.5, 978.6)], 1.9, step=6.5)
        R = 16.0; ribbon([(AX + s * (4.2 + R * math.sin(t)), 1006.6 - R * math.cos(t)) for t in np.linspace(0, math.pi / 2 - .04, 8)], 3.0, step=5)
        for x, z in ((7.9, 950.5), (8.3, 972.5), (15.5, 995.5)): lamp(AX + s * x, z, court_h if z < 960 else None)
    grid("PAVE", (AX - 4.2, AX, AX + 4.2), (988.9, 992.1), walk); ribbon([(AX, 992.0), (AX, 1008.6)], 3.0, step=5.5)
    # --- FRANKLIN HIGH SCHOOL sign wall with its low seat walls
    zs = 988.9; y = walk(AX, zs); w = Wall((AX - 1.42, zs + .22), (AX + 1.42, zs + .22)); box("CONC", (AX, y + .32, zs), (2.84, 2.20, .44)); onto("SIGNWALL", "CONC", w, .02, y - .02, 2.80, d=.008)
    for s in (-1, 1): box("CONC", (AX + s * 2.47, y - .07, zs + .05), (2.10, 1.0, .50)); mark("PROP", (AX + s * 2.47, y + .2, zs + .05), None, (2.1, .5, .5))
    mark("PROP", (AX, y + .7, zs), None, (2.84, 1.44, .44))
    # --- flagpole at the head of the lawn panel
    z = 965.7; y = walk(AX, z); tube("CONC", (AX, y - .4, z), (AX, y + .22, z), .48, .48, 10, WHITE, cap=True); tube("PAINT", (AX, y + .2, z), (AX, y + 10.6, z), .085, .045, 8, SILVER); octo("PAINT", y + 10.58, .03, y + 10.68, .10, (AX, z), srgb(214, 176, 70), 6); octo("PAINT", y + 10.68, .10, y + 10.80, .02, (AX, z), srgb(214, 176, 70), 6)
    for reg, h in (("FLAGUS", 10.45), ("FLAGOR", 9.1), ("FLAGFHS", 7.8)): flag(reg, AX + .07, y + h, z, 1.75, 1.08, .42)
    post(AX, y, z, .12, 10.6)
    # --- north lawn: arcs up to the portico terrace, the lower arc, the statue
    for s in (-1, 1): ribbon([(AX + s * a, b) for a, b in ((5.6, 911.4), (14.6, 909.4), (22.0, 905.4), (29.5, 898.6), (35.5, 889.6), (38.9, 880.0), (39.6, 874.5))], 2.5, terrace_h, 5.0, skirt=1.1, floor=.22); lamp(AX + s * 16.2, 912.2, terrace_h); lamp(AX + s * 33.9, 893.8)
    ribbon([(AX + a, b) for a, b in ((-38.4, 873.6), (-29.3, 882.0), (-15.3, 887.4), (0, 889.0), (15.3, 887.4), (29.3, 882.0), (37.6, 876.0))], 2.3, step=5.5); statue(AX, 885.6)
    # --- umbrella terrace between the main building and the commons
    x0, x1 = OE.xz(20)[0] + 2.0, EW[13][0] - .05; yt = F - .05; T("PAVE", [(x0, yt, 965.5), (x1, yt, 965.5), (x1, yt, 942.5), (x0, yt, 942.5)], WHITE, UP); g = walls_of([(x0, 942.5), (x0, 965.5), (x1, 965.5)])
    for w in g + [Wall((x1, 942.5), (x0, 942.5))]: w.q("CONC", 0, w.L, 64.9, yt)
    slab(x0, x1, 942.5, 965.5, yt)
    for i, (dx, dz, o) in enumerate(((2.1, 946.5, 0), (5.6, 948.3, 0), (1.9, 950.4, 1), (4.9, 952.0, 0), (1.9, 955.2, 1), (5.2, 957.6, 0), (2.6, 960.4, 0), (5.5, 962.8, 0))): umbrella(x0 + dx, yt, dz, o)
    lamp(x0 + .5, 954.5, lambda x, z: yt)
    # --- covered walk to the gym, and the painted retaining wall under it
    canopy([(1253.6, 873.6), (1252.9, 863.1), (1253.1, 857.5), (1254.3, 851.9), (1256.3, 846.3), (1258.5, 839.5), (1259.0, 830.5), (1259.0, 826.2)], 3.5, 3.15, 6.0)
    canopy([(1261.2, 830.6), (1265.5, 828.9), (1272.3, 826.8), (1277.9, 824.0), (1281.8, 819.8), (1283.5, 814.8), (1283.8, 806.9), (1283.8, 800.6)], 2.4, 2.95, 5.6)
    Q = [(1256.1, 824.5), (1255.9, 833.5), (1254.4, 842.0), (1250.9, 851.0)]
    for i, (a, b) in enumerate(zip(Q, Q[1:])):
        w = Wall(a, b); g = [walk(*a), walk(*b)]; top = max(walk(q[0] + 1.5, q[1]) for q in (a, b)) + 1.40; lo = ring_min([a, b]) - 1.2; w.q("CONC", 0, w.L, lo, top); w.q("CONC", 0, w.L, lo, top, -.35, back=True); T("CONC", [w.p(0, top, 0), w.p(w.L, top, 0), w.p(w.L, top, -.35), w.p(0, top, -.35)], WHITE, UP, w.u)
        for u, o in ((0, -w.u), (w.L, w.u)): T("CONC", [w.p(u, lo, 0), w.p(u, lo, -.35), w.p(u, top, -.35), w.p(u, top, 0)], WHITE, o)
        solid(w, 0, w.L, lo, top, -.35, 0); w.b("STEEL", 0, w.L, top + .53, top + .58, -.2, -.15, BLACK, ends=False, bottom=True); w.b("STEEL", 0, w.L, top + .25, top + .28, -.19, -.16, BLACK, ends=False)
        for k in range(5): u = .1 + (w.L - .2) * k / 4; w.b("STEEL", u - .02, u + .02, top, top + .55, -.2, -.15, BLACK, top=False)
        if i == 1:                                      # as large as the exposed face allows: the DEM smooths away most of the real drop to the track
            h = min((w.L - .3) * 320 / 1536, top - .12 - max(dem(*w.xz(w.L * k / 12, .1)) for k in range(13))); m = h * 768 / 320; S("MURAL", w.r(w.L / 2 - m, w.L / 2 + m, top - .06 - h, top - .06, .015))


def build_colliders():
    """The main building's walls; every other builder marks its own."""
    sk = SKIRT["B16"]
    for w in (*SOUTH, NS_E, N_E, N_W, NS_W): solid(w, 0, w.L, sk, Y_EAVE, -.5, .07)
    c = CT.L / 2; solid(CT, c - 4.4, c + 4.4, sk, Y_EAVE, 0, .35)
    for w in (SWW, SEW): a, b = w.xz(7), w.xz(w.L - 7); slab(a[0], b[0], 950.5, a[1] - 7, Y_EAVE + 7 * .5167)
    slab(AX - 10.5, AX + 10.5, 925.6, 933.2, WELL); mark("BOX", (AX, WELL + 6.0, 929.4), None, (4.0, 12.0, 4.0))


def build():
    build_main(); build_main_roof(); build_tower(); build_portico()
    old_wing([WW[0], (WW[0][0], 942.2), (WW[20][0], 942.2), WW[20]], "Franklin_West", SKIRT["B8"], "E", (M[33][1], M[0][1]))
    old_wing([EW[8], EW[13], EW[2], EW[7]], "Franklin_East", SKIRT["B15"], "W", (M[23][1], M[22][1]))
    build_east_new(); build_west_new(); build_gym(); build_site(); build_colliders(); clean(); return check_geometry()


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


FONTS = {"sans": ["Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"], "helv": ["Arial.ttf", "DejaVuSans.ttf", "arial.ttf"], "heavy": ["Arial Black.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "ariblk.ttf"],
         "ital": ["Arial Bold Italic.ttf", "DejaVuSans-Bold.ttf", "arialbi.ttf"], "serif": ["Times New Roman Bold.ttf", "DejaVuSerif-Bold.ttf", "timesbd.ttf"], "roman": ["Copperplate.ttc", "Times New Roman Bold.ttf", "DejaVuSerif-Bold.ttf", "timesbd.ttf"]}
TRIM = {}                                               # finished wall sheets, kept so that fixed lettering can sit on its own wall


def poly(s, x, y, w, h, *P):
    return fill((s.ht, s.w), [[(x + a * w, y + b * h) for a, b in q] for q in P])


# ------------------------------------------------------------------------------------------------ signage sheet
def behind(reg):
    """Albedo, normal and roughness of the wall behind a sign, resampled onto the sign's own pixels."""
    band, s0, s1, v0, v1 = ONTO[reg]; _, (X, Y, W, H) = REGIONS[reg]; u = s0 + (s1 - s0) * (np.arange(W) + .5) / W; v = v1 - (v1 - v0) * (np.arange(H) + .5) / H
    if band == "BRICK": al, nr, om = TRIM["FH_Brick"]; c = (u / BRICK_M % 1) * N; r = (1 - v / BRICK_M % 1) * N
    else: al, nr, om = TRIM["FH_Trim"]; _, hm, wm, _ = TBANDS[band]; y0, y1 = SHEETS["FH_Trim"][1][band]; c = (u / wm % 1) * N; r = y1 - 1.5 - (v / hm % 1) * (y1 - y0 - 3)
    c, r = c - .5, r - .5; ci, ri = np.floor(c).astype(int), np.floor(r).astype(int); fc, fr = (c - ci)[None, :, None], (r - ri)[:, None, None]; g = lambda t, i, j: t[np.clip(i, 0, N - 1) if band != "BRICK" else i % N][:, j % N]
    return [(g(t, ri, ci) * (1 - fc) + g(t, ri, ci + 1) * fc) * (1 - fr) + (g(t, ri + 1, ci) * (1 - fc) + g(t, ri + 1, ci + 1) * fc) * fr for t in (al, nr, om)]


def raised(s, m, col, em=0.0, px=3):
    """Cut metal or stone letters standing off the wall, with the shadow they throw."""
    s.A[:] *= (1 - .45 * np.roll(np.roll(blur(m, 1.6), px, 0), px, 1))[..., None]; s.paint(m, col, em, .95)


def tower_mark(s, x, y, w, h, col):
    """The school mark on the sign wall: clock tower, clouds, clock and two lightning bolts."""
    P = lambda *q: poly(s, x, y, w, h, *q); ring = lambda cx, cy, a, b: s.disc(x + cx * w, y + cy * h, a * h, a * h) * (1 - s.disc(x + cx * w, y + cy * h, b * h, b * h))
    raised(s, np.clip(P([(.345, .0), (.385, .0), (.40, .12), (.455, .235), (.31, .235), (.335, .12)], [(.235, .26), (.53, .27), (.565, .33), (.22, .33)], [(.24, .355), (.555, .355), (.545, .44), (.25, .44)]) + P([(.25, .44), (.285, .44), (.30, .52), (.315, .74), (.285, .74)],
           [(.345, .46), (.375, .46), (.395, .71), (.36, .72)], [(.43, .44), (.46, .44), (.49, .63), (.455, .635)], [(.52, .44), (.55, .44), (.575, .61), (.545, .62)]), 0, 1), col)
    raised(s, np.clip(P([(.0, .84), (.03, .72), (.10, .64), (.155, .63), (.17, .48), (.215, .33), (.20, .50), (.235, .64), (.16, .66), (.26, .74), (.10, .82)], [(.59, .32), (.66, .45), (.80, .50), (.90, .62), (.995, .645), (.56, .72), (.60, .66), (.64, .52)]), 0, 1), col)
    raised(s, np.clip(P([(.03, 1.0), (.19, .88), (.12, .83), (.40, .74), (.36, .82), (.22, .86), (.30, .90), (.16, .96)], [(.53, .86), (.80, .83), (.62, .77), (.99, .645), (.72, .76), (.81, .82)]) + ring(.445, .82, .115, .085), 0, 1), col)
    for a in range(12): t = a * math.pi / 6; s.line(x + .445 * w + .070 * h * math.sin(t), y + .82 * h - .070 * h * math.cos(t), x + .445 * w + .080 * h * math.sin(t), y + .82 * h - .080 * h * math.cos(t), 2, col)
    s.line(x + .445 * w, y + .82 * h, x + .445 * w - .05 * h, y + .82 * h + .01 * h, 3, col); s.line(x + .445 * w, y + .82 * h, x + .445 * w + .03 * h, y + .82 * h - .05 * h, 3, col)


BOLT = [(.60, 0), (.16, .56), (.44, .54), (.30, 1.0), (.86, .36), (.56, .39), (.80, 0)]


def tex_signage():
    s = Sheet(SREG); walls = {}; grey, mar, ivory = (150, 154, 154), (112, 24, 44), (238, 234, 224)

    def on(reg):
        s.use(reg); t = behind(reg); walls[reg] = t; s.A[:] = t[0]; s.R[:] = t[2][..., 1]; s.H[:] = .5; return s
    on("FRIEZE"); m = s.text("roman", "BENJAMIN FRANKLIN HIGH SCHOOL", 150, 24, 1236, 64, .045); s.paint(m, (58, 56, 54), 0, .15)
    for x in (70, 1466):                                # wreath at each end of the name
        for k in range(14): a = 2 * math.pi * k / 14; s.ball(x + 30 * math.cos(a), 56 + 24 * math.sin(a), 10, 8, (226, 222, 212), 0, 0, .55)
    on("NUMBER"); raised(s, s.text("helv", "5405", 24, 20, 208, 56, .10), (206, 208, 210), .05, 2)
    on("CREST"); W, H = s.w, s.ht; rel = (232, 229, 220)
    for sx in (-1, 1):                                  # low-relief ribbons and scrolls either side of the shield
        Q = [(W / 2 + sx * (70 + 190 * t), 120 - 46 * math.sin(t * 5.2) * (1 - .3 * t)) for t in np.linspace(0, 1, 26)]
        for (a, b), (c, d) in zip(Q, Q[1:]): s.line(a, b + 5, c, d + 5, 15, (150, 146, 138)); s.line(a, b, c, d, 13, rel)
        for t in np.linspace(0, 4.6, 22): r = 34 - 6 * t; s.ball(W / 2 + sx * (272 + r * math.cos(t)), 112 - r * math.sin(t), 8, 8, rel, 0, 0, .5)
        for k in range(7): s.ball(W / 2 + sx * (82 + 24 * k), 150 + 26 * math.sin(k * .5), 15, 9, rel, 0, 0, .5)
    sh = [(.5 - .075, .16), (.5, .22), (.5 + .075, .16), (.5 + .07, .58), (.5, .86), (.5 - .07, .58)]; s.paint(poly(s, -6, -4, W + 12, H + 8, sh), rel, 0, 1.0); s.paint(poly(s, 0, 0, W, H, [(.5 + (a - .5) * .82, .5 + (b - .5) * .84) for a, b in sh]), (64, 62, 62), 0, .6)
    s.paint(s.text("serif", "F", W / 2 - 26, 84, 52, 74), (176, 172, 164), 0, .9)
    on("WREATH")
    for k in range(24): a = 2 * math.pi * k / 24; s.ball(192 + 76 * math.cos(a), 124 + 70 * math.sin(a), 20, 15, ivory, 0, 0, .5)
    for sx in (-1, 1): [s.ball(192 + sx * (104 + 9 * k), 150 + 26 * math.sin(k * .8), 13, 10, ivory, 0, 0, .5) for k in range(8)]
    on("SIGNWALL"); W, H = s.w, s.ht; tower_mark(s, 46, 126, 400, 300, grey)
    for i, t in enumerate(("FRANKLIN", "HIGH", "SCHOOL")): w = (540, 246, 440)[i]; raised(s, s.text("sans", t, 462, 46 + 142 * i, w, 88, .02, False), grey, 0, 4)
    s.A[:, 508:512] *= .72
    on("ARTS"); raised(s, s.text("sans", "Center for", 16, 74, 630, 124, .01), (228, 234, 242), .55, 5); raised(s, s.text("sans", "the Arts", 16, 248, 490, 116, .01), (228, 234, 242), .55, 5)
    on("PLAQUE"); cut = lambda t, x, y, w, h, k=.62: s.paint(s.text("helv", t, x, y, w, h, .06) * .8, tuple(np.array((196, 186, 166)) * k), 0, .1)
    cut("BENJAMIN FRANKLIN", 26, 44, 332, 30); cut("STATESMAN  SCIENTIST", 50, 96, 284, 20); cut("GIFT OF THE ALUMNI AND STUDENTS", 40, 158, 304, 15, .75); cut("EXECUTED BY THE OREGON ART PROJECT", 36, 196, 312, 14, .75); cut("WORK PROJECTS ADMINISTRATION. 1942.", 36, 222, 312, 14, .75)
    on("QUOTE"); cut("ONE TODAY IS WORTH", 40, 60, 304, 28, .7); cut("TWO TOMORROWS", 74, 116, 236, 28, .7)
    # --- painted mural on the retaining wall
    s.use("MURAL", (236, 234, 230)); W, H = s.w, s.ht; s.rect(0, 196, W, H - 196, (38, 34, 62)); s.rect(0, 150, W, 22, mar); m = s.text("ital", "FRANKLIN", 120, 34, 900, 150, .02, False); s.paint(np.clip(blur(m, 5) * 3, 0, 1), (246, 244, 240)); s.paint(m, mar)
    m = s.text("ital", "STRONG", 560, 222, 420, 70, .04, False); s.paint(np.clip(blur(m, 3) * 2.4, 0, 1), (246, 244, 240)); s.paint(m, (38, 34, 62))
    s.paint(poly(s, 1120, 14, 300, 292, [(0, .0), (1, .0), (1, .58), (.5, 1), (0, .58)]), (246, 244, 240)); s.paint(poly(s, 1138, 32, 264, 250, [(0, .0), (1, .0), (1, .58), (.5, 1), (0, .58)]), mar); s.paint(s.text("heavy", "F", 1196, 52, 130, 150), (246, 244, 240)); s.paint(poly(s, 1290, 60, 170, 230, BOLT), (246, 244, 240)); s.paint(poly(s, 1302, 76, 146, 198, BOLT), (140, 142, 150)); s.grain(.10, 31)
    # --- HOME OF THE LIGHTNING
    s.use("LIGHTNING", (110, 24, 46), .30); W, H = s.w, s.ht; s.rect(0, 0, W, 10, (176, 180, 186), .4); s.rect(0, H - 10, W, 10, (176, 180, 186), .4); s.paint(poly(s, 22, 20, 120, 168, BOLT), (196, 200, 206), .8); s.paint(poly(s, W - 142, 20, 120, 168, BOLT), (196, 200, 206), .8)
    s.paint(s.text("sans", "HOME OF THE", 330, 24, 364, 40, .10, False), (200, 204, 210), .8); m = s.text("ital", "LIGHTNING", 166, 76, 692, 104, .03, False); s.paint(np.roll(np.roll(m, 4, 0), 4, 1), (54, 10, 22), .1); s.paint(m, (250, 248, 246), .95)
    # --- clock: white dial, black Roman numerals
    s.use("CLOCK", (246, 244, 238), .55); c = 192; d = s.disc(c, c, 186, 186) * (1 - s.disc(c, c, 178, 178)); s.paint(d, (30, 30, 32)); s.paint(s.disc(c, c, 142, 142) * (1 - s.disc(c, c, 139, 139)), (60, 60, 62))
    for k in range(60): t = k * math.pi / 30; a = 170 if k % 5 else 164; s.line(c + a * math.sin(t), c - a * math.cos(t), c + 177 * math.sin(t), c - 177 * math.cos(t), 2 if k % 5 else 5, (30, 30, 32))
    for k, t in enumerate(("XII", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI")): a = k * math.pi / 6; q = s.text("serif", t, c + 122 * math.sin(a) - 24, c - 122 * math.cos(a) - 17, 48, 34); s.paint(q, (24, 24, 26))
    s.line(c - 12, c + 8, c + 74, c - 46, 11, (20, 20, 22)); s.line(c - 6, c + 22, c + 30, c - 132, 7, (20, 20, 22)); s.paint(s.disc(c, c, 13, 13), (20, 20, 22))
    # --- flags
    s.use("FLAGUS", (236, 234, 230)); W, H = s.w, s.ht; [s.rect(0, H * k / 13, W, H / 13, (178, 34, 52)) for k in range(0, 13, 2)]; s.rect(0, 0, W * .4, H * 7 / 13, (40, 42, 92))
    for r in range(9): [s.paint(s.disc(W * .4 * (i + .5 + .5 * (r % 2)) / 6, H * 7 / 13 * (r + .7) / 9.4, 4.5, 4.5), (244, 244, 242)) for i in range(6 - r % 2)]
    gold = (222, 178, 58); s.use("FLAGOR", (22, 36, 92)); s.paint(s.text("serif", "STATE OF OREGON", 52, 20, 280, 26), gold); s.paint(s.text("serif", "1859", 150, 198, 84, 26), gold); sh = [(.0, .0), (1, .0), (.98, .55), (.5, 1), (.02, .55)]; s.paint(poly(s, 136, 62, 112, 122, sh), gold); s.paint(poly(s, 142, 68, 100, 110, sh), (22, 36, 92))
    s.rect(150, 112, 84, 5, gold); s.ball(214, 90, 12, 12, gold, 0, 0, .9); s.line(156, 106, 196, 90, 6, gold); s.line(162, 142, 222, 134, 7, gold); [s.paint(s.disc(104 + 176 * (i % 2), 70 + 22 * (i // 2), 4, 4), gold) for i in range(10)]
    s.use("FLAGFHS", mar); tower_mark(s, 82, 30, 220, 130, (240, 238, 234)); s.paint(s.text("sans", "FRANKLIN", 92, 180, 200, 30), (240, 238, 234))
    for r in ("FLAGUS", "FLAGOR", "FLAGFHS"): s.use(r); s.R[:] = .85; x = np.arange(s.w) / s.w; s.A[:] *= (1 + .10 * np.sin(x * 14))[None, :, None]
    # --- doors
    s.use("DOORW", (238, 236, 230)); W, H = s.w, s.ht                                          # white panelled pair with lights over
    for k in (0, 1):
        x = 10 + 120 * k; s.rect(x, 12, 116, H - 16, (246, 244, 238), 0, .7); s.rect(x + 18, 32, 80, 150, (210, 206, 196), 0, .5); [s.rect(x + 22 + 26 * i, 36 + 36 * j, 23, 33, (52, 62, 70) if (i + j) % 3 else (150, 140, 112), .5 if (i + j) % 3 == 0 else .18, .2) for i in range(3) for j in range(4)]
        s.rect(x + 18, 206, 80, 54, (224, 221, 212), 0, .3); s.rect(x + 18, 274, 80, 54, (224, 221, 212), 0, .3); s.rect(x + (100 if k == 0 else 8), 196, 8, 26, (60, 58, 54), 0, 1.0)
    s.rect(W // 2 - 2, 10, 4, H, (120, 116, 108), 0, 0)
    s.use("DOORP", (236, 233, 226)); W, H = s.w, s.ht                                          # portal: fanned transom over a glazed pair
    s.rect(16, 14, W - 32, 78, (255, 214, 148), .75, .2)
    for a in np.linspace(.35, math.pi - .35, 6): s.line(W / 2, 96, W / 2 + 190 * math.cos(a), 96 - 190 * math.sin(a), 5, (238, 236, 230))
    s.rect(0, 0, W, 14, (236, 233, 226)); s.rect(0, 92, W, 12, (238, 236, 230), 0, .8); [s.line(W / 2 + 92 * math.cos(a), 92 - 50 * math.sin(a), W / 2 + 92 * math.cos(a + .3), 92 - 50 * math.sin(a + .3), 5, (238, 236, 230)) for a in np.arange(0, math.pi - .2, .3)]
    for k in (0, 1):
        x = 12 + 134 * k; s.rect(x, 106, 130, H - 108, (244, 242, 236), 0, .7); [s.rect(x + 20 + 31 * i, 124 + 42 * j, 28, 39, (250, 206, 140) if (i * 2 + j) % 4 else (120, 108, 90), .65 if (i * 2 + j) % 4 else .25, .2) for i in range(3) for j in range(4)]; s.rect(x + 20, 302, 90, 36, (222, 219, 210), 0, .3); s.rect(x + (112 if k == 0 else 10), 230, 8, 30, (70, 62, 50), 0, 1.0)
    s.rect(0, 92, 10, H, (232, 229, 221)); s.rect(W - 10, 92, 10, H, (232, 229, 221)); s.rect(W // 2 - 2, 106, 4, H, (110, 106, 98), 0, 0)
    s.use("DOORM", (126, 130, 134)); s.rect(8, 8, 118, 340, (150, 154, 158), 0, .7); s.rect(130, 8, 118, 340, (150, 154, 158), 0, .7); s.rect(104, 180, 12, 34, (206, 208, 210), 0, 1.0); s.rect(140, 180, 12, 34, (206, 208, 210), 0, 1.0); s.rect(84, 60, 26, 90, (60, 70, 76), .2); s.rect(146, 60, 26, 90, (60, 70, 76), .2); s.grain(.06, 40)
    s.use("DOORG", (70, 73, 78)); W, H = s.w, s.ht                                             # storefront: two leaves and sidelights
    for x, w in ((8, 96), (112, 140), (260, 140), (408, 96)):
        s.rect(x, 10, w, 60, (150, 150, 132), .5, .2); s.rect(x, 82, w, H - 96, (214, 184, 134), .55, .2); g = np.linspace(0, 1, H - 96)[:, None, None]; k = (slice(82, H - 14), slice(x, x + w)); s.A[k] *= 1.05 - .55 * g; s.M[k] *= 1.05 - .6 * g
    for x in (232, 272): s.rect(x - 4, 196, 8, 70, (206, 208, 212), 0, 1.0)
    s.rect(130, 150, 50, 64, (240, 240, 236), .5); s.rect(286, 150, 44, 56, (240, 240, 236), .5); s.rect(256 - 2, 76, 4, H, (30, 31, 34), 0, 0)
    for n, i in SWATCH.items():
        c = np.array({"white": (250, 250, 246), "warm": (255, 226, 176), "red": (220, 40, 44), "maroon": (112, 24, 44), "ice": (206, 228, 240), "black": (14, 14, 16)}[n]) / 255; k = (slice(SW_Y, SW_Y + 64), slice(i * 64, i * 64 + 64)); s.a[k] = c; s.e[k] = c * {"black": 0, "maroon": .3, "ice": .35}.get(n, 1.0)
    nr = normal_from(s.h, 2.5); om = np.dstack([np.ones((N, N)), s.r, np.zeros((N, N))])
    for reg, t in walls.items(): x, y, w, h = SREG[reg]; k = (slice(y, y + h), slice(x, x + w)); m = (np.abs(nr[k] - (.5, .5, 1)).sum(2) < .02)[..., None]; nr[k] = np.where(m, t[1], nr[k]); om[k][..., 0] = t[2][..., 0]
    return np.clip(s.a, .004, 1), nr, om, np.clip(s.e, 0, 1)


# ------------------------------------------------------------------------------------------------ windows and rooms
BOOKS = [(150, 44, 40), (206, 170, 74), (44, 84, 120), (70, 110, 70), (226, 220, 204), (110, 54, 92), (190, 104, 50), (52, 52, 58), (120, 150, 170)]


def room_behind(s, x, y, w, h, g, lit):
    """What a passer-by sees through a classroom window: ceiling lights above, dim wall and furniture below."""
    t = np.linspace(0, 1, h)[:, None, None]; k = (slice(y, y + h), slice(x, x + w)); c = np.array((96, 100, 96) if lit else (44, 52, 60)) / 255; s.A[k] = c * (1.15 - .75 * t); s.M[k] = c * (1.15 - .75 * t) * (.95 if lit else .10)
    for i in range(3): s.rect(x + w * (.08 + .32 * i), y + h * (.07 + .05 * (i % 2)), w * .20, max(3, h * .018), (255, 248, 226), 1.0 if lit else .15)
    s.rect(x, y + h * .44, w, h * .16, (70, 92, 82), .30 if lit else .03); s.rect(x + w * g.uniform(.05, .5), y + h * .40, w * .28, h * .14, (226, 222, 206), .55 if lit else .05)
    for i in range(4): a = g.uniform(0, .85); s.rect(x + w * a, y + h * g.uniform(.70, .78), w * .16, h * .26, [(112, 62, 40), (60, 62, 70), (120, 30, 48)][int(g.integers(3))], .22 if lit else .02)
    s.H[k] = .2; s.R[k] = .10


def sash_art(s, reg, cols, rows, g, blind, lit):
    s.use(reg, (240, 238, 231)); W, H = s.w, s.ht; s.H[:] = .8; s.R[:] = .55; m = 11; room_behind(s, m, m, W - 2 * m, H - 2 * m, g, lit)
    if blind > 0:
        b = int((H - 2 * m) * blind); k = (slice(m, m + b), slice(m, W - m)); y = np.arange(b)[:, None, None]; c = np.array((222, 216, 198)) / 255 * (.88 + .12 * ((y // 3) % 2)); s.A[k] = c; s.M[k] = c * (.42 if lit else .05); s.R[k] = .6; s.rect(m, m + b - 4, W - 2 * m, 4, (190, 184, 168), .1)
    mid = H // 2
    for i in range(1, cols): x = m + (W - 2 * m) * i / cols; s.rect(x - 2, m, 5, H - 2 * m, (240, 238, 231), 0, .7); s.rect(x + 3, m, 1, H - 2 * m, (90, 92, 92), 0, .3)
    for j in range(1, rows):
        y = m + (H - 2 * m) * j / rows
        if 2 * j != rows: s.rect(m, y - 2, W - 2 * m, 5, (240, 238, 231), 0, .7); s.rect(m, y + 3, W - 2 * m, 1, (90, 92, 92), 0, .3)
    s.rect(m, mid - 6, W - 2 * m, 12, (244, 242, 235), 0, 1.0); s.rect(m, mid + 6, W - 2 * m, 2, (70, 72, 74), 0, .1); s.rect(m - 2, m - 2, W - 2 * m + 4, 3, (120, 118, 112)); s.rect(0, H - 9, W, 9, (228, 226, 218), 0, .9)


def arch_art(s, reg, fan, g, kind):
    """Round-headed sash. fan: share of the height taken by the half circle; kind: room, belfry or stair."""
    s.use(reg, (240, 238, 231)); W, H = s.w, s.ht; s.H[:] = .8; s.R[:] = .5; sp = H * fan; m = 12; yy, xx = np.mgrid[0:H, 0:W] + .5; r = np.hypot((xx - W / 2) / (W / 2 - m), np.minimum(yy - sp, 0) / (sp - m)); inside = ((yy >= sp) & (np.abs(xx - W / 2) < W / 2 - m) | (yy < sp) & (r < 1)) & (yy < H - m)
    A, M_, H_, R_ = s.A.copy(), s.M.copy(), s.H.copy(), s.R.copy(); room_behind(s, 0, 0, W, H, g, kind != "belfry")
    if kind == "belfry": s.A[:] = np.array((26, 32, 38)) / 255; s.M[:] = np.array((255, 196, 120)) / 255 * .10
    if kind == "stair": s.A[:] = np.array((214, 196, 160)) / 255 * (1.0 - .5 * yy / H)[..., None]; s.M[:] = s.A * .55; [s.line(0, H * (.95 - .4 * k), W, H * (.70 - .4 * k), 14, (96, 84, 70), .3) for k in range(3)]
    o = ~inside; s.A[o], s.M[o], s.H[o], s.R[o] = A[o], M_[o], H_[o], R_[o]; w = (240, 238, 231); bar = lambda *a, t=5: s.line(*a, t, w); cols, rows = (3, 5) if kind == "belfry" else (4, 7 if kind == "stair" else 6)
    for i in range(1, cols): x = W * i / cols; bar(x, sp, x, H - m)
    for j in range(1, rows): y = sp + (H - sp) * j / rows; bar(m, y, W - m, y)
    bar(m, sp, W - m, sp, t=9)
    for a in (36, 72, 108, 144) if kind != "belfry" else (60, 120): a = math.radians(a); bar(W / 2, sp, W / 2 + (W / 2 - m) * math.cos(a), sp - (sp - m) * math.sin(a))
    Q = [(W / 2 + W * .22 * math.cos(a), sp - sp * .44 * math.sin(a)) for a in np.linspace(0, math.pi, 15)]; [bar(*p, *q) for p, q in zip(Q, Q[1:])]


def curtain_art(s, reg, g, v):
    """2017 glazing: slim grey mullions, sky in the upper lights, lit teaching spaces behind."""
    s.use(reg, (176, 180, 184)); W, H = s.w, s.ht; s.H[:] = .8; yy = np.mgrid[0:H, 0:W][0] / H; top = np.array((98, 128, 142) if v else (84, 116, 124)) / 255; low = np.array((70, 74, 70)) / 255; s.A[:] = top * (1 - yy[..., None]) + low * yy[..., None]; s.M[:] = np.array((236, 214, 168)) / 255 * (.34 - .16 * yy)[..., None]; s.R[:] = .07; s.H[:] = .3
    for i in range(5): s.rect(20 + 118 * i, 34 + 12 * (i % 2), 74, 7, (255, 250, 232), 1.0)
    s.rect(0, H * .52, W, 3, (180, 176, 160), .3)
    for i in range(12): x = g.uniform(0, W - 50); h = g.uniform(40, 110); s.rect(x, H - 10 - h, g.uniform(22, 50), h, [(112, 30, 50), (70, 74, 82), (150, 120, 84), (196, 192, 180), (52, 84, 92)][int(g.integers(5))], .22)
    s.rect(60 + 200 * v, 190, 150, 66, (232, 236, 234), .55)
    for i in range(7): x = (W - 9) * i / 6; s.rect(x, 0, 9, H, (172, 176, 180), 0, .9); s.rect(x + 9, 0, 2, H, (40, 44, 48), 0, .2)
    for y in (0, H * .32, H * .68, H - 9): s.rect(0, y, W, 9, (172, 176, 180), 0, .9); s.rect(0, y + 9, W, 2, (40, 44, 48), 0, .2)


def people(s, g, n, y, h, em=.35, lo=0, hi=None):
    for _ in range(n):
        x = g.uniform(lo + 10, (hi or s.w) - 20); c = [(112, 26, 48), (60, 66, 84), (196, 192, 184), (44, 44, 50), (150, 60, 50), (70, 100, 120)][int(g.integers(6))]; k = g.uniform(.9, 1.05) * h; sk = [(206, 160, 130), (150, 104, 76), (104, 70, 52), (226, 184, 154)][int(g.integers(4))]
        s.rect(x + k * .05, y - k * .46, k * .17, k * .46, (48, 52, 66), em * .7); s.rect(x, y - k * .84, k * .27, k * .42, c, em); s.ball(x + k * .135, y - k * .92, k * .075, k * .09, sk, em, 0, .7); s.ball(x + k * .135, y - k * .965, k * .08, k * .06, (48, 34, 26), em * .5, 0, .8)


def tex_windows():
    s = Sheet(WREG); g = np.random.default_rng(5405); rows = SHEETS["FH_Windows"][1]
    for k, (h, hm, wm, _) in IBANDS.items():
        r = slice(*rows[k]); fine, mid = noise(h, N, hm, wm, .3, 6, seed=41 + h), noise(h, N, hm, wm, 1.3, .2, seed=42 + h); y, x = np.mgrid[0:h, 0:N]
        if k == "FLOOR": a = np.array([.56, .53, .48]) * (.86 + .22 * mid + .08 * fine)[..., None]; a[(x % 102.4 < 1.2) | (y % 51 < 1.2)] *= .75; a[(x // 102.4 + y // 51) % 7 == 0] *= np.array([.80, .42, .48]); e, ro = .26, .22
        elif k == "CEIL": a = np.array([.80, .79, .76]) * (.95 + .08 * mid)[..., None]; a[(x % 51.2 < 1.2) | (y % 25.6 < 1.2)] *= .7; e, ro = .36, .9
        else: a = np.array([.80, .775, .72]) * (.96 + .08 * mid)[..., None]; a[-7:] = (.42, .34, .26); e, ro = .40, .85
        s.a[r] = a; s.e[r] = a * e; s.r[r] = ro; s.h[r] = .5 + .2 * (fine - .5)
        if k == "CEIL": q = (x % 341 > 90) & (x % 341 < 210) & (y % 64 > 24) & (y % 64 < 38); s.a[r][q] = (1, .97, .88); s.e[r][q] = (1, .95, .82)
    blinds = (.42, 0, 1.0, .55, .28, .97, 0, .66, .5, .97, .15); lit = (1, 1, 0, 1, 0, 0, 1, 1, 0, 1, 1)
    for i in range(11): sash_art(s, f"SASH{i}", 4, 6, g, blinds[i], lit[i]); sash_art(s, f"SQ{i}", 4, 4, g, blinds[(i * 3 + 1) % 11], lit[(i * 2) % 11])
    for i, (fan, kind) in enumerate(((.80 / 3.16, "room"), (.80 / 3.16, "room"), (.33 / 1.53, "belfry"), (.66 / 3.69, "stair"))): arch_art(s, f"ARCH{i}", fan, g, kind)
    curtain_art(s, "CURT0", g, 0); curtain_art(s, "CURT1", g, 1)
    # --- entrance lobby: cream walls, trophy cases, banner, stair
    s.use("LOBBY", (226, 214, 188), .55); W, H = s.w, s.ht; s.rect(0, 0, W, 26, (250, 246, 232), .9); s.rect(0, H - 30, W, 30, (120, 96, 72), .3); s.rect(0, 210, W, 8, (176, 150, 112), .4)
    for x in (30, 520): s.rect(x, 90, 216, 190, (74, 48, 32), .25); s.rect(x + 8, 98, 200, 174, (236, 210, 150), .75); [(s.rect(x + 8, 98 + 58 * r, 200, 5, (90, 60, 40), .2), [s.ball(x + 26 + 30 * i, 98 + 58 * r + 36, 8, 18, (222, 178, 70), .7, .4, .6) for i in range(6)]) for r in range(3)]
    s.rect(290, 60, 190, 74, (112, 24, 44), .6); s.paint(s.text("sans", "FRANKLIN", 304, 80, 162, 32), (246, 242, 234), .9); [s.rect(300 + 14 * k, 250 - 14 * k, 170 - 14 * k, 14, (164 - 6 * k, 146 - 6 * k, 120 - 6 * k), .35) for k in range(8)]; people(s, g, 7, 312, 118)
    # --- commons servery: menu boards, counter, stools
    s.use("CAFE", (196, 198, 194), .42); W, H = s.w, s.ht; s.rect(0, 0, W, 104, (158, 116, 74), .40); [s.rect(x, 0, 3, 104, (110, 76, 46), .25) for x in range(0, W, 32)]; s.rect(40, 20, 260, 58, (112, 24, 44), .75); s.paint(s.text("sans", "COMMONS", 62, 34, 216, 30), (248, 246, 240), 1.0)
    for i in range(3): s.rect(380 + 122 * i, 18, 108, 66, (24, 26, 30), .2); [s.rect(390 + 122 * i, 28 + 12 * j, 30 + int(g.integers(56)), 5, (244, 232, 190), .95) for j in range(4)]
    s.rect(20, 112, 480, 92, (226, 222, 208), .70); [s.rect(20 + 60 * i, 112, 4, 92, (120, 122, 124), .3) for i in range(9)]; [s.ball(40 + 22 * i, 190, 11, 9, [(206, 90, 40), (226, 186, 70), (90, 140, 60), (200, 60, 50)][i % 4], .6, .2, .6) for i in range(20)]
    s.rect(0, 204, 520, 14, (210, 212, 212), .5); s.rect(0, 218, 520, 76, (112, 26, 46), .32); s.rect(540, 116, 216, 176, (150, 196, 206), .35); [s.rect(540 + 54 * i, 116, 5, 176, (90, 94, 98), .2) for i in range(5)]; people(s, g, 12, 322, 124)
    # --- classroom / laboratory
    s.use("CLASS", (210, 208, 198), .45); W, H = s.w, s.ht; [s.rect(30 + 160 * i, 16, 120, 10, (255, 252, 240), 1.0) for i in range(3)]; s.rect(70, 82, 250, 110, (250, 252, 250), .8); [s.rect(84, 98 + 18 * j, 60 + int(g.integers(150)), 4, (60, 90, 150), .3) for j in range(4)]; s.rect(360, 70, 130, 130, (168, 128, 84), .35)
    for r in range(4): x = 364; [(s.rect(x := x + 9, 74 + 32 * r, 8, 26, BOOKS[int(g.integers(9))], .35)) for _ in range(12)]
    [s.rect(20 + 124 * i, 246, 104, 10, (70, 72, 76), .3) for i in range(4)]; [s.rect(30 + 124 * i, 256, 6, 60, (60, 62, 66), .2) for i in range(4)]; people(s, g, 6, 318, 112)
    # --- gymnasium: maple floor, bleachers, scoreboard, hoops
    s.use("GYMINT", (222, 220, 212), .45); W, H = s.w, s.ht; [s.rect(20 + 96 * i, 10, 60, 9, (255, 252, 240), 1.0) for i in range(8)]; s.rect(0, 226, W, H - 226, (206, 156, 92), .45); s.rect(0, 222, W, 6, (112, 26, 46), .4); [s.line(0, 250 + 30 * k, W, 246 + 30 * k, 4, (246, 244, 238), .4) for k in range(3)]
    for r in range(6): s.rect(250, 130 + 16 * r, 400, 12, (112, 26, 46) if r % 2 else (88, 90, 96), .35)
    s.rect(330, 34, 210, 66, (24, 24, 28), .2); s.paint(s.text("sans", "FRANKLIN", 352, 42, 166, 18), (246, 244, 240), .9); [s.rect(356 + 90 * i, 66, 62, 26, (230, 60, 40), .9) for i in range(2)]; people(s, g, 10, 222, 50, .35, 260, 640)
    for x in (90, 690): s.rect(x - 38, 64, 76, 50, (246, 246, 244), .6); s.rect(x - 14, 84, 28, 20, (200, 50, 40), .5); s.rect(x - 12, 104, 24, 5, (236, 96, 30), .7); s.line(x, 40, x, 64, 6, (70, 72, 76), .2)
    people(s, g, 5, 308, 96)
    # --- theatre lobby: block wall, warm timber, lit doors to the house
    s.use("THEATRE", (158, 154, 146), .36); W, H = s.w, s.ht; [s.rect(0, y, W, 2, (120, 117, 110), .2) for y in range(0, H, 22)]; s.rect(0, 0, W, 60, (168, 112, 62), .50); [s.rect(x, 0, 3, 60, (110, 70, 38), .3) for x in range(0, W, 26)]; [s.ball(40 + 80 * i, 72, 10, 9, (255, 236, 190), 1.0, 0, 1) for i in range(8)]
    for x in (90, 400): s.rect(x, 130, 140, 160, (96, 46, 34), .35); s.rect(x + 66, 130, 6, 160, (40, 22, 18), .1); s.rect(x + 10, 104, 120, 18, (252, 232, 180), .9); s.paint(s.text("sans", "THEATER", x + 32, 107, 76, 11), (70, 30, 30), .2)
    [(s.rect(270 + 44 * i, 140, 34, 50, c, .5)) for i, c in enumerate(((180, 50, 46), (50, 96, 130), (226, 190, 90)))]; s.rect(0, H - 22, W, 22, (70, 66, 64), .25); people(s, g, 8, 316, 112)
    # --- library in the former auditorium: barrel ceiling, tube pendants, oak shelves
    s.use("LIBRARY", (232, 230, 224), .50); W, H = s.w, s.ht; [s.line(0, 70 + 14 * k, W, 30 + 14 * k, 3, (176, 174, 168), .3) for k in range(3)]; [(s.line(60 + 92 * i, 0, 60 + 92 * i, 34, 2, (90, 90, 90)), s.rect(55 + 92 * i, 34, 11, 60, (255, 250, 236), 1.0)) for i in range(7)]; s.rect(0, 196, W, 7, (50, 48, 48), .1); [s.rect(x, 168, 3, 30, (50, 48, 48), .1) for x in range(0, W, 12)]; s.rect(0, 164, W, 5, (50, 48, 48), .1)
    for b in range(4):
        x0 = 14 + 158 * b; s.rect(x0, 214, 142, 104, (206, 160, 100), .42)
        for r in range(3):
            s.rect(x0 + 6, 219 + 32 * r, 130, 28, (92, 66, 42), .2); x = x0 + 8
            while x < x0 + 128: w = int(g.integers(4, 9)); h = int(g.integers(18, 27)); s.rect(x, 247 + 32 * r - h, w, h, BOOKS[int(g.integers(9))], .42); x += w + 1
    return np.clip(s.a, .004, 1), normal_from(s.h, 1.8), np.dstack([np.ones((N, N)), np.clip(s.r, .05, 1), np.zeros((N, N))]), np.clip(s.e, 0, 1)


# ------------------------------------------------------------------------------------------------ brick, trim and ground sheets
def ramp(t, *cols):
    """Blend through sRGB byte colours with t in 0..1."""
    C = np.array(cols, float) / 255; t = np.clip(t, 0, 1) * (len(C) - 1); i = np.minimum(t.astype(int), len(C) - 2); f = (t - i)[..., None]; return C[i] * (1 - f) + C[i + 1] * f


def tex_brick():
    """72 courses of stretcher-bond face brick, 24 to the row; every sixth bed is raked deeper, as on the 1915 fronts."""
    g = np.random.default_rng(1915); R, C = 72, 24; y, x = np.mgrid[0:N, 0:N] + .5; r = np.minimum((y / N * R).astype(int), R - 1); xs = (x / N * C + (r % 2) * .5) % C; c = np.minimum(xs.astype(int), C - 1); fx, fy = xs - c, y / N * R - r
    deep = (r % 6 == 0); ex, ey = np.minimum(fx, 1 - fx) * N / C, np.where(deep, np.minimum(fy * 1.0, 1 - fy), np.minimum(fy, 1 - fy)) * N / R; e = np.minimum(ex - 1.5, ey - np.where(deep & (fy < .5), 5.5, 1.7)); j = np.clip(1 - e, 0, 1); r1, r2 = g.random((R, C))[r, c], g.random((R, C))[r, c]
    fine, mid, drag = noise(N, N, 4.8, 4.8, .3, 30, seed=1), noise(N, N, 4.8, 4.8, 1.2, .3, seed=2), noise(N, N, 4.8 * 6, 4.8, .6, 6, seed=3)
    a = ramp(.15 + .62 * r1 + .40 * (mid - .5), (148, 74, 54), (166, 84, 60), (180, 94, 66), (192, 106, 76)) * (.86 + .18 * fine + .10 * drag)[..., None]; a[r2 > .95] *= np.array([.74, .70, .72])
    a = a * (1 - j[..., None]) + np.array([.56, .46, .40]) * (.80 + .28 * fine)[..., None] * j[..., None]; a *= np.where(deep & (fy < .5), 1 - .55 * j, 1)[..., None] * (.95 + .10 * mid)[..., None]
    h = np.clip(e / 3.5, 0, 1) * (.72 + .12 * r2) + .12 * drag + .10 * fine - .25 * (deep & (fy < .5)) * j; return a, h, .78 + .14 * j + .06 * (fine - .5), np.zeros((N, N))


def trim_band(k, h, hm, wm):
    """albedo, height, roughness, metal for one trim band."""
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 100 + 17 * s + len(k) * 7 + ord(k[0])); fine, mid = n(.3, 20, s=1), n(1.2, .4, s=2); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N)); g3 = lambda a: np.dstack([a] * 3)
    if k == "LIME": a = one * (.80 + .12 * (mid - .5) + .10 * (fine - .5)) * (1 - .10 * np.clip((n(1.4, .2, 3, 5) - .58) * 4, 0, 1)); return np.dstack([a, a * .955, a * .865]), .6 * fine + .3 * mid, .86 * one, 0
    if k == "WHITE": a = one * (.90 + .05 * (mid - .5) + .03 * (fine - .5)); return np.dstack([a, a * .992, a * .965]), .5 + .1 * fine, .50 + .1 * mid, 0
    if k == "DENTIL":                                   # bed mould, dentil blocks, fillet; lit from above
        t = y / h; p = (x / N * 32) % 1; blk = (p < .62) & (t > .22) & (t < .80); a = np.where(blk, .92, np.where((t > .18) & (t < .84), .46 + .18 * t, .90)) * (.97 + .05 * mid); a = np.where(blk & (t > .76), .70, a); return np.dstack([a, a * .992, a * .965]), np.where(blk, .9, np.where(t < .2, 1.0, .25)) * one, .55 * one, 0
    if k == "PANEL":                                    # flat interlocking metal panels with shadow gaps
        q = (y / h * 6) % 1; gap = (q < .05) | ((x % (N / 4)) < 2); a = np.where(gap, .44, .80 + .05 * (mid - .5) + .05 * q); return np.dstack([a * .985, a * .995, a]), np.where(gap, .1, .6 + .2 * q), .42 + .1 * mid, .45
    if k == "VRIB": p = np.clip((.5 + .5 * np.cos(x / N * 2 * math.pi * 60)) * 2.6 - .8, 0, 1); a = (.58 + .26 * p) * (.96 + .08 * mid); return np.dstack([a * .985, a * .995, a]), p, .42 + .1 * mid, .45
    if k == "CMU":                                      # ground-face block, 200 x 400
        g = np.random.default_rng(17); R, C = 16, 20; rw = np.minimum((y / h * R).astype(int), R - 1); xs = (x / N * C + .5 * (rw % 2)) % C; c = np.minimum(xs.astype(int), C - 1); fy = y / h * R - rw; e = np.minimum(np.minimum(xs - c, 1 - xs + c) * N / C, np.minimum(fy, 1 - fy) * h / R) - .9; j = np.clip(1 - e, 0, 1)
        a = (.60 + .13 * (g.random((R, C))[rw, c] - .5) + .22 * (fine - .5) + .06 * (mid - .5)); a = a * (1 - j) + .50 * j; return np.dstack([a, a * .985, a * .945]), np.clip(e / 2, 0, 1) * .7 + .2 * fine, .84 * one, 0
    if k == "CONC":                                     # cast in place: pour joints, tie holes, rain streaks
        st = np.clip((noise(h, N, hm * .25, wm * 3, 1.1, .4, 9, 77) - .60) * 3, 0, 1); pan = (x % (N / 5) < 2) | (y % (h / 2) < 1.5); a = .60 + .13 * (mid - .5) + .10 * (fine - .5) - .10 * st; tie = np.hypot(x % (N / 10) - N / 20, y % (h / 4) - h / 8) < 2.6; a = np.where(pan, a * .78, np.where(tie, a * .62, a)); return np.dstack([a, a * .985, a * .95]), np.where(pan | tie, .1, .5 + .25 * fine), .88 * one, 0
    if k == "STEEL": a = one * (.90 + .14 * (mid - .3)); return g3(a), .5 + .1 * fine, .46 + .16 * mid, .35
    if k == "PAINT": a = .92 + .08 * mid + .04 * (fine - .5); return g3(a), .5 + .1 * fine, .44 + .12 * mid, .10
    if k == "WOOD": gr = noise(h, N, hm * 14, wm * .6, 1.0, .5, seed=61); pl = (y % 32 < 2); a = (.70 + .5 * gr) * np.where(pl, .55, 1); return np.dstack([a, a * .97, a * .93]), gr, .74 * one, 0
    p = (y / h * 6) % 1; a = (.50 + .45 * p) * (.94 + .1 * mid); return g3(a), p, .5 * one, .4                                                                # LOUVER


def ground_band(k, h, hm, wm):
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 300 + 13 * s + ord(k[0])); fine, mid = n(.25, 30, s=1), n(1.3, .3, s=2); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N))
    if k == "SHINGLE":                                  # laminated asphalt shingle, 145 mm to the weather; tint comes from the vertices
        g = np.random.default_rng(28); R, C = 28, 96; r = np.minimum((y / h * R).astype(int), R - 1); xs = (x / N * C + g.random(R)[r] * 7) % C; c = np.minimum(xs.astype(int), C - 1); fy = y / h * R - r; a = .74 + .22 * (g.random((R, C))[r, c] - .5) + .22 * (fine - .5) + .08 * (mid - .5); a *= np.where(fy > .86, .55, 1) * np.where(xs - c < .05, .8, 1); return np.dstack([a] * 3), (1 - fy) * .3 + .3 * fine + .25 * (g.random((R, C))[r, c] > .5), .93 * one, 0
    if k == "ROOF":                                     # white single-ply membrane with welded laps and ponding marks
        d = np.clip((n(1.3, .05, 2, 3) - .56) * 3, 0, 1); lap = np.clip(1 - np.abs(x % 128 - 64) / 1.2, 0, 1); a = .83 - .08 * d - .10 * lap + .04 * (fine - .5); return np.dstack([a, a * .995, a * .975]), .5 + .3 * lap + .1 * fine, .72 * one, 0
    if k == "PAVE":                                     # broom-finished concrete flags, 1.5 m
        q = np.maximum(np.clip(1.6 - np.minimum(x % 256, 256 - x % 256) / 1.3, 0, 1), np.clip(1.6 - np.minimum(y % 128, 128 - y % 128) / 1.0, 0, 1)); g = np.random.default_rng(5); t = g.random((4, 8))[(y // 128) % 4, (x // 256) % 8]; a = .70 + .05 * (t - .5) + .09 * (mid - .5) + .10 * (fine - .5); a = a * (1 - .38 * q); return np.dstack([a, a * .985, a * .95]), (1 - q) * .5 + .2 * fine, .90 * one, 0
    if k == "SOLAR":                                    # monocrystalline modules: 12 across, two high, silver frames
        fx, fy = np.minimum(x % (N / 12), N / 12 - x % (N / 12)), np.minimum(y % (h / 2), h / 2 - y % (h / 2)); fr = (fx < 3) | (fy < 3); cell = (x % (N / 72) < 1.2) | (y % (h / 20) < 1.0); base_ = np.array([.055, .075, .145]) * (.9 + .3 * mid)[..., None]; a = np.where(fr[..., None], .74, np.where(cell[..., None], base_ * 1.9, base_)); return a, np.where(fr, 1.0, .4), np.where(fr, .4, .12), np.where(fr, .6, 0)
    a = .62 + .5 * (fine - .5) + .3 * (mid - .5); return np.dstack([a, a * .98, a * .92]), fine, .96 * one, 0                                                 # TURF: bark, leaf; tinted by the vertices


def sheet(mat, fn, ks):
    al, nr, om = np.zeros((N, N, 3)), np.zeros((N, N, 3)), np.ones((N, N, 3)); bands, rows = SHEETS[mat]
    for k, (h, hm, wm, _) in bands.items():
        r = slice(*rows[k]); t = fn(k, h, hm, wm); al[r] = np.clip(t[0], .004, 1); nr[r] = normal_from(t[1], ks.get(k, 1.6)); om[r, :, 0] = np.clip(.72 + .5 * blur(t[1], 2), .6, 1); om[r, :, 1] = np.clip(t[2], .05, 1); om[r, :, 2] = t[3]
    return al, nr, om


def textures():
    """Material -> (albedo, normal, ORM[, emission]), every sheet 2048 x 2048. Run after build(): fixed lettering samples its wall."""
    a, h, r, m = tex_brick(); TRIM["FH_Brick"] = (np.clip(a, .004, 1), normal_from(h, 2.8), np.dstack([np.clip(.68 + .42 * blur(h, 2), .6, 1), np.clip(r, .05, 1), m])); TRIM["FH_Trim"] = sheet("FH_Trim", trim_band, {"PAINT": .4, "STEEL": .5, "DENTIL": 3.0, "VRIB": 2.6, "PANEL": 2.2, "CMU": 2.0, "LOUVER": 3.0, "WHITE": .6})
    return {**TRIM, "FH_Ground": sheet("FH_Ground", ground_band, {"SOLAR": 1.2, "ROOF": .8}), "FH_Windows": tex_windows(), "FH_Signage": tex_signage()}




# ------------------------------------------------------------------------------------------------ Blender: materials, objects, export
def load_img(tmp, name, a, data):
    """Write the PNG to disk, load it, reload it from disk, then pack: generated buffers can embed black in 5.3."""
    p = tmp / f"{name}.png"; write_png(p, a); im = bpy.data.images.load(str(p)); im.name = name; im.colorspace_settings.name = "Non-Color" if data else "sRGB"; im.reload(); im.pack(); return im


GLASS = {"FH_Glass": ((.055, .070, .078), .30, .05)}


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
        if len(t) > 3: L(node(load_img(tmp, name + "_emission", t[3], False)), bs.inputs["Emission Color"]); bs.inputs["Emission Strength"].default_value = 1.6 if name == "FH_Signage" else 1.0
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
    root = bpy.data.objects.new("FranklinHigh_Markers", None); sc.objects.link(root)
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
OBJECTS = ("Franklin_Main", "Franklin_East", "Franklin_West", "Franklin_Gym", "Franklin_Site")
KINDS = {"BOX_": 60, "FLOOR_": 30, "PROP_": 40, "POLE_": 30}


def check_geometry():
    """Everything that can be proved without Blender. Returns the triangle count."""
    tris, stats, mats = 0, {}, {}; lo, hi = np.full(3, 1e9), np.full(3, -1e9); by = {}
    for (o, m), b in BUCKETS.items():
        v = np.array(b.v); assert np.isfinite(v).all() and np.isfinite(np.array(b.uv)).all() and np.isfinite(np.array(b.c)).all(), (o, m); assert len(b.v) == len(b.uv) == len(b.c) and len(b.f) == len(b.s), (o, m)
        t = sum(len(f) - 2 for f in b.f); tris += t; stats[o] = stats.get(o, 0) + t; mats[m] = mats.get(m, 0) + t; lo, hi = np.minimum(lo, v.min(0)), np.maximum(hi, v.max(0)); q = by.setdefault(o, [v.min(0), v.max(0)]); q[0], q[1] = np.minimum(q[0], v.min(0)), np.maximum(q[1], v.max(0))
        assert min(np.linalg.norm(normal([v[i] for i in f])) for f in b.f) > 1e-7, (o, m, "degenerate face"); assert 0 <= np.array(b.c).min() and np.array(b.c).max() <= 1, (o, m, "vertex colour leaves 0..1")
        if m not in ("FH_Brick", "FH_Glass"): vv = np.array(b.uv)[:, 1]; assert vv.min() >= 0 and vv.max() <= 1, (o, m, "v leaves the sheet")
    print(f"ground floor {F:.2f}, eaves {Y_EAVE:.2f}, tower {TOWER_TOP[0]:.2f}; foundations", {k: round(v, 2) for k, v in SKIRT.items()}); print("triangles", stats, "total", tris); print("by material", mats)
    for o, (a, b) in by.items(): print(f"  {o:<14} x {a[0]:8.1f} .. {b[0]:8.1f}   y {a[1]:6.1f} .. {b[1]:6.1f}   z {a[2]:7.1f} .. {b[2]:7.1f}")
    kinds = {k: sum(m[0].startswith(k) for m in MARK) for k in KINDS}; print("markers", len(MARK), kinds); print("bounds", lo.round(3), hi.round(3))
    assert set(stats) == set(OBJECTS) and set(mats) == set(MATS), (stats, mats); check_bounds(lo, hi); assert MIN_TRIS <= tris <= MAX_TRIS, f"{tris} triangles"; assert sum(kinds.values()) == len(MARK) and all(kinds[k] >= n for k, n in KINDS.items()), kinds
    assert set(ONTO) == {"FRIEZE", "NUMBER", "CREST", "WREATH", "SIGNWALL", "ARTS", "PLAQUE", "QUOTE"}; check_markers(); return tris


def check_bounds(lo, hi):
    """The campus stays on its lot: B8 in the west, B17 in the north-east, the Woodward sidewalk in the south."""
    w, e, n, s = min(p[0] for p in WW), max(p[0] for p in GY), min(p[1] for p in GY), max(p[1] for p in WW)
    for got, a, b, what in ((lo[0], w - 8.5, w, "west"), (hi[0], e, e + 1.6, "east"), (lo[2], n - .6, n, "north"), (hi[2], s, s + 3.2, "south"), (hi[1], F + 24.0, F + 26.5, "weather vane")): assert a <= got <= b, f"{what}: {got:.3f} outside {a:.3f} .. {b:.3f}"
    for k in SKIRT: assert SKIRT[k] <= ring_min(RINGS[k]) - 1.19, k
    assert lo[1] <= min(SKIRT.values()) + .01 and lo[1] > min(SKIRT.values()) - 1.6, f"foundation {lo[1]:.3f}"


def check_markers():
    """Every collider is a right-handed, unsheared box with real size, and the ways up to the doors are clear."""
    for n, p, R, s in MARK: assert np.allclose(R.T @ R, np.eye(3), atol=1e-6) and np.linalg.det(R) > .999 and min(s) > .01, n
    def clear(path, what):
        for x, y, z in path:                            # a walker 1.7 m tall, 0.5 m wide
            for n, p, R, s in MARK:
                if not n.startswith("FLOOR"): l = np.abs(R.T @ (V(x, y + 1.05, z) - np.array(p))) - np.array(s) / 2; assert not (l[0] < .25 and l[1] < .6 and l[2] < .25), f"{n} blocks {what} at ({x:.1f}, {z:.1f})"
    clear([(AX + 5.9 * (1 if z > 966 else 0.0) + (1.2 if z <= 966 else 0), court_h(AX, z), z) for z in np.linspace(988, M[9][1] + .9, 80)], "the court entrance")
    clear([(x, terrace_h(x, 911.4), 911.4) for x in np.linspace(AX + 12, AX + .5, 40)] + [(AX, YT + .2, z) for z in np.linspace(911, M[29][1] - .6, 24)], "the north portico")
    clear([(x, F, 1004.4) for x in np.linspace(1060, 1068.2, 30)], "the Center for the Arts doors")


def verify_glb(path):
    data = path.read_bytes(); n = struct.unpack_from("<I", data, 12)[0]; g = json.loads(data[20:20 + n]); blob = data[28 + n:]; tris, lo, hi = 0, np.full(3, 1e9), np.full(3, -1e9); names = {q["name"]: q for q in g["nodes"]}
    for q in (*OBJECTS, "FranklinHigh_Markers"): assert q in names, f"missing node {q}"
    kids = [g["nodes"][i]["name"] for i in names["FranklinHigh_Markers"]["children"]]; assert len(kids) == len(MARK) and all(sum(k.startswith(p) for k in kids) >= q for p, q in KINDS.items())
    for m in g["meshes"]:
        for p in m["primitives"]:
            a = g["accessors"][p["attributes"]["POSITION"]]; tris += g["accessors"][p["indices"]]["count"] // 3; lo, hi = np.minimum(lo, a["min"]), np.maximum(hi, a["max"]); mat = g["materials"][p["material"]]["name"]
            assert "TEXCOORD_0" in p["attributes"] and ("COLOR_0" in p["attributes"] or mat in GLASS), mat
    check_bounds(lo, hi); assert MIN_TRIS <= tris <= MAX_TRIS, tris; mats = {m["name"]: m for m in g["materials"]}; assert set(mats) == set(MATS), sorted(mats)
    for k, (_, al, _) in GLASS.items(): assert mats[k]["alphaMode"] == "BLEND" and abs(mats[k]["pbrMetallicRoughness"]["baseColorFactor"][3] - al) < .01
    for k, m in mats.items():
        if k not in GLASS: assert "baseColorTexture" in m["pbrMetallicRoughness"] and "metallicRoughnessTexture" in m["pbrMetallicRoughness"] and "normalTexture" in m and "occlusionTexture" in m, f"{k} lost a map"
    for k in ("FH_Windows", "FH_Signage"): assert "emissiveTexture" in mats[k], k
    assert len(g["images"]) == 17, len(g["images"]); tmp = Path(tempfile.mkdtemp(prefix="franklin_verify_"))
    try:
        for i, im in enumerate(g["images"]):
            bv = g["bufferViews"][im["bufferView"]]; raw = blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]; assert raw[:8] == b"\x89PNG\r\n\x1a\n", im.get("name"); p = tmp / f"{i}.png"; p.write_bytes(raw)
            q = bpy.data.images.load(str(p)); q.colorspace_settings.name = "Non-Color"; a = np.empty(len(q.pixels), np.float32); q.pixels.foreach_get(a); a = a.reshape(-1, q.channels)[:, :3]
            print(f"  PNG {im.get('name', i):<26} {q.size[0]}x{q.size[1]}  max {a.max() * 255:.0f}  mean {a.mean() * 255:.0f}  {len(raw) / 1e6:.2f} MB"); assert tuple(q.size) == (N, N) and a.max() > .5 and a.std() > .005, f"{im.get('name')} is black, flat or the wrong size"; bpy.data.images.remove(q)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    print(f"RESULT {path.name}: {tris} tris, {len(mats)} materials, {len(g['images'])} PNGs, {len(kids)} markers, {len(data) / 1e6:.1f} MB, bounds {lo.round(2)} .. {hi.round(2)}")


# ------------------------------------------------------------------------------------------------ inspection sheets
# name, eye, target, lens, daylight. The first four make sheet.png, the other four details.png.
VIEWS = [("court_front", (1208.9, 69.4, 1006.5), (1208.9, 74.6, 940.0), 28, 1.0), ("north_portico_statue", (1228.0, 62.6, 874.0), (1203.0, 72.0, 920.0), 24, 1.0),
         ("arts_centre_corner", (1043.0, 68.6, 1022.0), (1076.0, 73.4, 998.0), 24, 1.0), ("dusk_commons_terrace", (1239.5, 69.6, 968.5), (1256.0, 70.0, 950.0), 22, .10),
         ("gym_from_field", (1222.0, 61.5, 838.0), (1268.0, 67.5, 780.0), 26, 1.0), ("campus_from_south", (1168.0, 112.0, 1082.0), (1190.0, 68.0, 940.0), 26, 1.0),
         ("east_wing_library_side", (1232.0, 65.0, 884.0), (1254.0, 69.5, 905.0), 22, 1.0), ("portal_close_up", (1211.5, 68.5, 951.5), (1208.6, 71.0, 940.0), 26, 1.0)]


def render_sheet(out):
    """Re-import the exported file into an empty scene and render what the game will get."""
    bpy.ops.wm.read_factory_settings(use_empty=True); bpy.ops.import_scene.gltf(filepath=str(OUT)); out.mkdir(parents=True, exist_ok=True); sc = bpy.context.scene; B = lambda p: Vector((p[0], -p[2], p[1]))
    xs, zs = np.arange(1010, 1351, 6.0), np.arange(680, 1101, 6.0); v = [B((x, dem(x, z), z)) for z in zs for x in xs]; w = len(xs); f = [(j * w + i, (j + 1) * w + i, (j + 1) * w + i + 1, j * w + i + 1) for j in range(len(zs) - 1) for i in range(w - 1)]   # bare terrain, render only
    me = bpy.data.meshes.new("Terrain"); me.from_pydata(v, [], f); m = bpy.data.materials.new("Terrain"); m.use_nodes = True; bs = m.node_tree.nodes["Principled BSDF"]; bs.inputs["Base Color"].default_value = (.075, .125, .035, 1); bs.inputs["Roughness"].default_value = .95; me.materials.append(m); sc.collection.objects.link(bpy.data.objects.new("Terrain", me))
    w = bpy.data.worlds.new("Sky"); w.use_nodes = True; bg = w.node_tree.nodes["Background"]; sc.world = w; sun = bpy.data.lights.new("Sun", "SUN"); sun.color = (1, .94, .85); sun.angle = math.radians(2); so = bpy.data.objects.new("Sun", sun); sc.collection.objects.link(so)
    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam")); cam.data.clip_end = 900; sc.collection.objects.link(cam); sc.camera = cam; sc.render.engine = "CYCLES"; sc.cycles.samples = 64; sc.cycles.use_denoising = True; sc.cycles.transparent_max_bounces = 16
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 960, 640, 100; sc.render.image_settings.file_format = "PNG"; sc.view_settings.view_transform = "AgX"; tiles = []
    for name, at, to, lens, day in VIEWS:
        cam.location = B(at); cam.rotation_euler = (B(to) - B(at)).to_track_quat("-Z", "Y").to_euler(); cam.data.lens = lens; north = at[2] < to[2]
        so.rotation_euler = Vector(B((.55, -.70, .62) if north else (.50, -.72, -.55))).to_track_quat("-Z", "Y").to_euler(); sun.energy = 3.4 if day > .5 else 0.0; bg.inputs[0].default_value = (.42, .55, .78, 1) if day > .5 else (.16, .20, .42, 1); bg.inputs[1].default_value = .9 if day > .5 else .35
        p = out / f"{name}.png"; sc.render.filepath = str(p); bpy.ops.render.render(write_still=True); im = bpy.data.images.load(str(p)); a = np.empty(len(im.pixels), np.float32); im.pixels.foreach_get(a); tiles.append(a.reshape(im.size[1], im.size[0], im.channels)[::-1, :, :3].copy()); bpy.data.images.remove(im)
    for k, n in ((0, "sheet.png"), (4, "details.png")): write_png(out / n, np.vstack([np.hstack(tiles[k:k + 2]), np.hstack(tiles[k + 2:k + 4])])); print(f"inspection sheet: {out / n} (1920x1280)")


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
    bpy.ops.wm.read_factory_settings(use_empty=True); build(); tmp = Path(tempfile.mkdtemp(prefix="franklin_tex_"))
    try:
        to_objects(make_materials(tmp, textures())); OUT.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", export_yup=True, export_apply=False, export_image_format="AUTO", export_tangents=True, export_vertex_color="ACTIVE", export_all_vertex_colors=False, export_animations=False, export_cameras=False, export_lights=False)
        patch_glb(OUT); verify_glb(OUT)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    if RENDER: render_sheet(RENDER)


if __name__ == "__main__":
    main()
