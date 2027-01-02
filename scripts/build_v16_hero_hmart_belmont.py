#!/usr/bin/env python3
"""
V16  H MART BELMONT HERO  (3301 SE Belmont St / 3342 SE Morrison St, 1S1E01AB-23100-B3: the Belmont Dairy, 1929, rebuilt 1996)
----------------------------------------------------------------------------------------------------------------------------
Blender --background --python scripts/build_v16_hero_hmart_belmont.py [-- --render /tmp/v16_hero_hmart_belmont_sheet] [--out x.glb]
python3 scripts/build_v16_hero_hmart_belmont.py --dry-run [--textures DIR]     geometry, budget, bounds, texture checks; no Blender

Sources (looked at, not invented):
  data/buildings.geojson            surveyed four-corner footprint, projected with the repo's LocalProjection
  godot_sim/data/sim_runtime.json   the DEM every foundation, porch and prop stands on
  PortlandMaps Summer 2024 ortho    tall L-shaped block + lower SE annex, skylight rows, exhaust fans, rooftop units
  bldg_1S1E01AB-23100-B3.jpg        Norman brick, projecting courses, steel canopy on tie rods, louvred Juliet rail, yellow banner
  Portland Mercury, 10 Apr 2019     H Mart opening day from the corner: open brick corner porch, blade sign, window rhythm
  bridgetownbites.com, Apr 2019     blade sign close up (cow, red H tile, blue MART, neon Asian, GROCERY); DELI KITCHEN, K-TOWN
  wweek.com, 17 Apr 2019            freezer doors, can shelves, black carts with yellow handles, globe lamps, blue-tiled seafood
  urbanworksrealestate.com          33rd Ave bays, two-storey-high storefront openings; 21,124 sq ft leased
  shielsobletzjohnsen.com, place.la whole block from the corner; terracotta stucco rear wall with louvred loft windows
  EPA Smart Growth, Belmont Dairy   grocery on the first floor, nineteen lofts on the second

Where the brief and the photographs disagree, the photographs win: this is a brick two-storey block with lofts above the
store, not a free-standing supermarket, and the real sign is a terracotta blade with a red H and blue MART. Asked for in the
brief but absent from the photographs, and kept behind BRIEF_ADDITIONS: the red and green H MART channel letters on both
porch canopies, the cart corral, and the bollards. Interior positions, the lower annex storefront and the lower rear wall
are interpretation: no photograph shows them.

Geometry is authored in Godot world metres (x east, y up, z south) and exported 1:1, so the GLB mounts at Vector3.ZERO.
Collider volumes travel as empties under HMartBelmont_Markers (BOX_, FLOOR_, BOLLARD_, PROP_, CORRAL_; scale = size).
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
    if _py and "HMART_REEXEC" not in os.environ:
        os.execve(str(_py[-1]), [str(_py[-1]), *sys.argv], {**os.environ, "HMART_REEXEC": "1"})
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
OUT = arg("--out", ROOT / "godot_sim" / "assets_v4" / "v16_hero_hmart_belmont.glb").resolve()
RENDER = arg("--render")
BLDG_ID = "1S1E01AB-23100-B3"
MIN_TRIS, MAX_TRIS = 12000, 16500
BRIEF_ADDITIONS = True
N = 2048                                                # every texture is N x N
RNG = random.Random(3301)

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


def surveyed_ring():
    """Footprint corners SW, SE, NE, NW straight from the survey, through geo_utils.LocalProjection's constants."""
    lat0, lon0 = 45.510639853548, -122.62234398286; r = math.radians(lat0)
    k_lat = 111132.92 - 559.82 * math.cos(2 * r) + 1.175 * math.cos(4 * r); k_lon = 111412.84 * math.cos(r) - 93.5 * math.cos(3 * r)
    f = next(f for f in json.loads((ROOT / "data/buildings.geojson").read_text())["features"] if f["properties"]["BLDG_ID"] == BLDG_ID)
    P = [((c[0] - lon0) * k_lon, -(c[1] - lat0) * k_lat) for c in f["geometry"]["coordinates"][0][:-1]]
    assert len(P) == 4, "the survey polygon changed"
    pick = lambda sx, sz: max(P, key=lambda p: sx * p[0] + sz * p[1])
    return pick(-1, 1), pick(1, 1), pick(1, -1), pick(-1, -1)


SW, SE, NE, NW = surveyed_ring()
WALK = .26                                              # pbot_sidewalks_v4 lies this far above the DEM
walk = lambda x, z: dem(x, z) + WALK
DEM_MIN = min(dem(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t) for a, b in ((SW, SE), (SE, NE), (NE, NW), (NW, SW)) for t in np.linspace(0, 1, 41))
Y_SKIRT = DEM_MIN - 1.10
F = 47.30                                               # store floor: level with the Belmont sidewalk at the east end
Y_CAN, Y_HEAD = F + 2.95, F + 4.15                      # sidewalk canopy, storefront opening
Y_SILL2, Y_TRANS2, Y_UCAN, Y_HEAD2, Y_ANCH = F + 5.05, F + 7.35, F + 8.02, F + 8.55, F + 9.25
Y_STR, Y_COR, Y_TOP = F + 10.25, F + 11.05, F + 11.55   # string course, corbelled cornice, coping (11.9 m; lidar mean 11.74 m)
Y_ATOP = F + 8.75                                       # lower SE annex
Y_ROOF, Y_AROOF = Y_TOP - .75, Y_ATOP - .60
Y_CEIL = F + 4.22
LIDAR_MAX = 154.75 * .3048 + 43.19 * .3048


def srgb(r, g, b, k=1.0):
    f = lambda c: ((c / 255.0) / 12.92 if c <= 10.31 else ((c / 255.0 + 0.055) / 1.055) ** 2.4) * k
    return (f(r), f(g), f(b), 1.0)


WHITE = (1.0, 1.0, 1.0, 1.0)
BLACK, STEEL, GREYST, GALV = srgb(30, 31, 34), srgb(52, 55, 58), srgb(98, 102, 104), srgb(176, 180, 184)
TERRA, BLUE, RED, GREEN = srgb(178, 92, 60), srgb(44, 62, 140), srgb(206, 32, 44), srgb(22, 138, 70)
YELLOW, SAFETY, MUSTARD, DUCT = srgb(244, 200, 40), srgb(244, 190, 32), srgb(150, 122, 58), srgb(206, 198, 180)
CHROME, OFFWHITE, RUBBER = srgb(226, 230, 234), srgb(232, 230, 224), srgb(24, 24, 26)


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
BRICK_M = 4.8                                           # the brick sheet tiles every 4.8 m: 72 courses of 16 Norman bricks
COURSE = BRICK_M / 72
# Trim bands run the full width and repeat along u. name: (pixel rows, metres tall, metres wide, repeats upwards)
TBANDS = {"STUCCO": (640, 2.5, 8.0, True), "SOLDIER": (128, .30, 4.8, False), "STEEL": (96, .30, 8.0, False), "METAL": (96, .30, 8.0, False),
          "DECK": (256, 1.0, 8.0, True), "PAINT": (96, .30, 8.0, False), "WOOD": (128, .40, 6.4, False), "LOUVER": (128, .60, 9.6, False),
          "CMU": (320, 1.2, 7.68, True), "PLINTH": (160, .60, 7.68, False)}
GBANDS = {"CONC": (704, 3.0, 6.0, True), "ROOF": (832, 4.0, 9.84, True), "PAVER": (512, 2.0, 8.0, True)}
IBANDS = {"FLOOR": (256, 3.0, 24.0, True), "CEIL": (128, 1.5, 24.0, True), "GREY": (40, .5, 8.0, False), "PLASTER": (32, .5, 8.0, False), "CEDAR": (56, .4, 10.0, False)}


def _rows(bands, total):
    y, out = 0, {}
    for k, b in bands.items():
        out[k] = (y, y + b[0]); y += b[0]
    assert y == total, y
    return out


SHEETS = {"HM_TrimMetal": (TBANDS, _rows(TBANDS, N)), "HM_RoofGround": (GBANDS, _rows(GBANDS, N)), "HM_Interior": (IBANDS, _rows(IBANDS, 512))}
BAND_OF = {k: m for m, (b, _) in SHEETS.items() for k in b}
# Picture regions in pixels (x, y, w, h), y down. Interior pictures start below the interior bands.
IREG = {"CANS": (0, 512, 1024, 384), "DRINKS": (1024, 512, 1024, 384), "FREEZER": (0, 896, 1024, 320), "DELI": (1024, 896, 1024, 320),
        "BAKERY": (0, 1216, 768, 224), "SEAFOOD": (768, 1216, 768, 224), "KITCHEN": (1536, 1216, 512, 224), "LOFT0": (0, 1440, 512, 288), "LOFT1": (512, 1440, 512, 288),
        **{f"PROD{i}": (1024 + 256 * (i % 4), 1440 + 144 * (i // 4), 256, 144) for i in range(8)}, **{f"FLOWER{i}": (256 * i, 1728, 256, 160) for i in range(4)},
        "CHECKOUT": (1024, 1728, 512, 160), "WATER": (1536, 1728, 512, 160), "RICE": (0, 1888, 1024, 160)}
SREG = {"HTILE": (0, 0, 384, 384), "COW": (384, 0, 512, 384), "ASIAN": (896, 0, 640, 256), "GROCERY": (896, 256, 768, 192), "BANNER": (0, 384, 320, 896), "LOGO": (320, 384, 448, 384),
        "DELIKITCHEN": (768, 448, 1280, 144), "BESTQUALITY": (768, 592, 1280, 144), "KTOWN": (320, 768, 1024, 448), "HD_PRODUCE": (1344, 736, 704, 128), "HD_BAKERY": (1344, 864, 704, 128),
        "HD_SEAFOOD": (1344, 992, 704, 128), "HD_BEER": (1344, 1120, 704, 128), "AUTODOOR": (0, 1280, 192, 192), "HOURS": (192, 1280, 256, 320), "POSTER0": (448, 1280, 256, 320),
        "POSTER1": (704, 1280, 256, 320), "WELCOME": (960, 1280, 1088, 160), "CARTS": (960, 1440, 384, 160), "NUMBER": (1344, 1440, 320, 160), "LANE": (1664, 1440, 384, 160),
        "EXIT": (0, 1472, 192, 96), "VENT": (0, 1600, 320, 320)}
SWATCH = {n: i for i, n in enumerate(["white", "warm", "red", "green", "blue", "violet", "yellow", "black", "ice", "amber"])}
SW_Y = 1936                                             # row of flat glowing swatches, 64 px each
REGIONS = {**{k: ("HM_Interior", r) for k, r in IREG.items()}, **{k: ("HM_Signage", r) for k, r in SREG.items()}}
MATS = ("HM_Brick", "HM_TrimMetal", "HM_RoofGround", "HM_Interior", "HM_Signage", "HM_GlassClear", "HM_GlassFrost")

# ------------------------------------------------------------------------------------------------ mesh buckets
BUCKETS, OBJ = {}, "HMart_Building"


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
        uv = np.array([(p @ s / BRICK_M, p @ t_ax / BRICK_M) for p in pts]); emit("HM_Brick", pts, uv - np.floor(uv.min(0)), cols); return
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
    emit("HM_Signage", pts, [((SWATCH[sw] * 64 + 32) / N, 1 - (SW_Y + 32) / N)] * len(pts), col, faces, smooth)


def glass(pts, out, mat="HM_GlassClear"):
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


W_S, W_E, W_N, W_W = Wall(SW, SE), Wall(SE, NE), Wall(NE, NW), Wall(NW, SW)
LM, DA = W_S.L * 769 / 873.5, 17.10                     # tall block along Belmont, annex depth (both off the 2024 ortho)
P1 = W_S.xz(LM); P3 = W_E.xz(DA); P2 = (P1[0] + (W_E.u[0] * DA), P1[1] + (W_E.u[2] * DA))
W_A1, W_A2, W_SM, W_SA, W_E2, W_EA = Wall(P1, P2), Wall(P2, P3), Wall(SW, P1), Wall(P1, SE), Wall(P3, NE), Wall(SE, P3)
DW = lambda t: W_W.L - t                                # distance from the corner -> u on the 33rd Avenue wall

# Bay rhythm, measured by cross-ratio on the corner photograph: eight bays on Belmont, five on 33rd
S_PITCH, W_PITCH = LM / 8.09, W_W.L / 5.37
S_C = [(.57 + k) * S_PITCH for k in range(8)]; W_C = [DW((.53 + k) * W_PITCH) for k in range(5)]
S_OPEN, S_WIN, W_OPEN, W_WIN = 4.30, 3.66, 3.75, 2.40
PORCH_U, PORCH_D = 6.35, 5.95                           # the open corner porch, inside faces
A_C = [LM + 1.95, LM + 5.35]; A_OPEN = 2.75

# ------------------------------------------------------------------------------------------------ markers
MARK = []


def mark(kind, pos, R=None, scale=(1, 1, 1)):
    MARK.append((f"{kind}_{len(MARK):03d}", tuple(map(float, pos)), np.eye(3) if R is None else np.array(R, float), tuple(map(float, scale))))


def solid(w, u0, u1, v0, v1, d0, d1, kind="BOX"):
    mark(kind, w.p((u0 + u1) / 2, (v0 + v1) / 2, (d0 + d1) / 2), np.c_[w.u, UP, w.n], (u1 - u0, v1 - v0, d1 - d0))


# ------------------------------------------------------------------------------------------------ channel letters
def _arc(cx, cy, r0, r1, n):
    a = [-math.pi / 2 + math.pi * i / n for i in range(n + 1)]; P = lambda r, t: (cx + r * math.cos(t), cy + r * math.sin(t))
    return [[P(r0, s), P(r1, s), P(r1, t), P(r0, t)] for s, t in zip(a, a[1:])]


_mir = lambda p, w: [(w - x, y) for x, y in reversed(p)]
_box = lambda a, b, c, d: [(a, b), (c, b), (c, d), (a, d)]
_legA, _armM = [(0, 0), (.24, 0), (.45, .70), (.45, 1), (.32, 1)], [(.22, .55), (.42, .05), (.49, .05), (.49, .42), (.22, 1)]
LETTERS = {                                             # convex pieces in units of cap height, and the advance width
    "H": ([_box(0, 0, .25, 1), _box(.53, 0, .78, 1), _box(.25, .40, .53, .62)], .78),
    "M": ([_box(0, 0, .22, 1), _box(.76, 0, .98, 1), _armM, _mir(_armM, .98)], .98),
    "A": ([_legA, _mir(_legA, .90), [(.294, .18), (.606, .18), (.552, .36), (.348, .36)]], .90),
    "R": ([_box(0, 0, .24, 1), _box(.24, .80, .46, 1), _box(.24, .42, .46, .62), *_arc(.46, .71, .09, .29, 5), [(.34, .42), (.60, 0), (.88, 0), (.60, .46), (.36, .46)]], .88),
    "T": ([_box(0, .78, .82, 1), _box(.29, 0, .53, .78)], .82)}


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


# ------------------------------------------------------------------------------------------------ facade parts
def courses(w, u0, u1, v0, v1, step=6, e0=0, e1=0, ends=False):
    """Projecting brick courses: the shadow lines that stripe every pier."""
    k0 = math.ceil(v0 / (COURSE * step)); d = .045
    for k in range(k0, int(v1 / (COURSE * step)) + 1):
        a = k * COURSE * step; b = a + COURSE
        if b > v1: break
        x0, x1 = u0 - d * e0, u1 + d * e1
        w.q("BRICK", x0, x1, a, b, d, mul(WHITE, 1.05))
        T("BRICK", [w.p(x0, b, d), w.p(x1, b, d), w.p(u1, b, 0), w.p(u0, b, 0)], WHITE, UP, w.u); T("BRICK", [w.p(x0, a, d), w.p(x1, a, d), w.p(u1, a, 0), w.p(u0, a, 0)], mul(WHITE, .5), -UP, w.u)
        if ends:
            for u, o in ((u0, -w.u), (u1, w.u)): T("BRICK", [w.p(u, a, 0), w.p(u, a, d), w.p(u, b, d), w.p(u, b, 0)], WHITE, o)


def rod(a, b, r=.016):
    tube("STEEL", a, b, r, r, 3, GREYST)


def plate(w, u, v, s=.20):
    w.b("STEEL", u - s / 2, u + s / 2, v - s / 2, v + s / 2, 0, .07, STEEL, bottom=True)


def canopy(w, c, width, v, proj, anchor, link=None):
    """Steel canopy: channel edge, corrugated soffit, two tie rods back to wall plates."""
    a, b = c - width / 2, c + width / 2; t = .17
    w.b("STEEL", a, b, v, v + t, proj - .05, proj, STEEL, top=True)
    for u, o in ((a, -w.u), (b, w.u)): T("STEEL", [w.p(u, v + .05, .02), w.p(u, v, proj), w.p(u, v + t, proj), w.p(u, v + t, .02)], STEEL, o)
    T("DECK", [w.p(a, v + t - .03, 0), w.p(b, v + t - .03, 0), w.p(b, v + t - .03, proj - .05), w.p(a, v + t - .03, proj - .05)], GALV, UP, w.u)
    T("DECK", [w.p(a, v + .05, 0), w.p(b, v + .05, 0), w.p(b, v + .05, proj - .05), w.p(a, v + .05, proj - .05)], STEEL, -UP, w.u)
    for u in (c - width * .33, c + width * .33):
        rod(w.p(u, v + t, proj - .15), w.p(u, anchor, .07)); plate(w, u, anchor)
        w.b("STEEL", u - .04, u + .04, v - .04, v + .05, .03, proj - .06, STEEL, top=False, ends=False, bottom=True)
    if link: w.b("STEEL", link[0], link[1], v + .03, v + .14, .01, .12, STEEL, ends=False, bottom=True)


def juliet(w, c, width, bars=7):
    """Louvred steel guard in front of the loft doors."""
    a, b, d = c - width / 2 - .12, c + width / 2 + .12, .40
    for i in range(bars):
        v = Y_SILL2 - .06 + i * .175; w.b("STEEL", a, b, v, v + .055, d - .03, d, STEEL, ends=False, bottom=True)
        for u, o in ((a, -w.u), (b, w.u)): T("STEEL", [w.p(u, v, 0), w.p(u, v, d), w.p(u, v + .055, d), w.p(u, v + .055, 0)], STEEL, o)
    for u in (c - width * .30, c + width * .30):        # posts run down to the brackets
        w.b("STEEL", u - .045, u + .045, Y_SILL2 - .36, Y_SILL2 + 1.10, d - .005, d + .03, BLACK, bottom=True); w.b("STEEL", u - .07, u + .07, Y_SILL2 - .36, Y_SILL2 - .10, 0, d, BLACK, ends=True, bottom=True)


def loft_window(w, h, kind=0, doors=True):
    """French doors and sidelights under a tall transom, with a furnished room behind."""
    u0, u1, v0, v1 = h; c = (u0 + u1) / 2; d = -.26; W = u1 - u0
    fr = lambda a, b, lo, hi, e=True: w.b("STEEL", a, b, lo, hi, d - .05, d + .06, GREYST, ends=e, top=not e, bottom=not e)
    for a, b in ((u0, u0 + .07), (u1 - .07, u1)): fr(a, b, v0, v1)
    for lo, hi in ((v0, v0 + .09), (Y_TRANS2 - .07, Y_TRANS2 + .07), (v1 - .07, v1)): fr(u0 + .07, u1 - .07, lo, hi, False)
    dw = min(.88, W * .27)
    for x in ((c - dw, c, c + dw) if doors else (c,)): fr(x - .05, x + .05, v0 + .09, Y_TRANS2 - .07)
    for x in ((c - W * .17, c + W * .17) if W > 2.6 else (c,)): fr(x - .03, x + .03, Y_TRANS2 + .07, v1 - .07)
    glass(w.r(u0 + .07, u1 - .07, v0 + .09, Y_TRANS2 - .07, d), w.n); glass(w.r(u0 + .07, u1 - .07, Y_TRANS2 + .07, v1 - .07, d), w.n)
    a, b, z = u0 - .5, u1 + .5, -3.3                    # room shell
    S(f"LOFT{kind % 2}", w.r(a, b, v0 - .05, v1 + .35, z), sub=(0, 0, 1, 1) if kind % 3 else (.12, 0, .94, .92))
    T("CEDAR", [w.p(a, v0 - .05, d), w.p(b, v0 - .05, d), w.p(b, v0 - .05, z), w.p(a, v0 - .05, z)], WHITE, UP); T("PLASTER", [w.p(a, v1 + .35, d), w.p(b, v1 + .35, d), w.p(b, v1 + .35, z), w.p(a, v1 + .35, z)], WHITE, -UP)
    for u, o in ((a, w.u), (b, -w.u)): T("PLASTER", [w.p(u, v0 - .05, d), w.p(u, v0 - .05, z), w.p(u, v1 + .35, z), w.p(u, v1 + .35, d)], WHITE, o)


def storefront(w, h, frost=False, logo=True):
    """Full-height black steel glazing: bulkhead, three lights, a rail at canopy height and a transom."""
    u0, u1, v0, v1 = h; d = -.24; n = 3 if u1 - u0 > 3.2 else 2; sill = max(F + .30, max(walk(*w.xz(u)) for u in (u0, u1)) + .22); rail = Y_CAN + .02; st = (u1 - u0) / n
    fr = lambda a, b, lo, hi, e=True: w.b("STEEL", a, b, lo, hi, d - .06, d + .07, BLACK, ends=e, top=not e, bottom=not e)
    w.b("STEEL", u0, u1, v0, sill, d - .06, d + .10, BLACK, ends=False); fr(u0, u1, rail - .07, rail + .09, False); fr(u0, u1, v1 - .10, v1, False)
    for i in range(n + 1): u = u0 + i * st; fr(max(u0, u - .045), min(u1, u + .045), sill, v1)
    glass(w.r(u0, u1, sill, rail - .07, d), w.n, "HM_GlassFrost" if frost else "HM_GlassClear"); glass(w.r(u0, u1, rail + .09, v1 - .10, d), w.n)
    if frost and logo:
        c = u0 + st * (n // 2 + .5); S("LOGO", w.r(c - .46, c + .46, F + 1.35, F + 2.14, d + .012))
    return (u0, u1, v0, v1)


def porch_h(x, z):
    """Porch paving: meets the sidewalk at both openings and the store floor three metres in. Behind the pier the two slopes meet in a diagonal one."""
    q = V(x, 0, z) - V(SW[0], 0, SW[1]); u, d = float(q @ W_S.u), float(-(q @ W_S.n)); t = min(1.0, max(0.0, (u + d) / 3 - 1 if u < 3 and d < 3 else min(u, d) / 3))
    return walk(x, z) * (1 - t) + F * t


def opening(w, c, width): return (c - width / 2, c + width / 2, F - .34, Y_HEAD)


def upper(c, width): return (c - width / 2, c + width / 2, Y_SILL2, Y_HEAD2)


# ------------------------------------------------------------------------------------------------ the two street fronts
def build_fronts():
    global OBJ
    OBJ = "HMart_Building"
    lo = F - .34
    for w, C, op, win, L in ((W_SM, S_C, S_OPEN, S_WIN, LM), (W_W, W_C, W_OPEN, W_WIN, W_W.L)):
        south = w is W_SM; H1, H2 = [opening(w, c, op) for c in C], [upper(c, win) for c in C]
        slot = (W_C[4] - W_WIN / 2 - 1.25, W_C[4] - W_WIN / 2 - .45, Y_SILL2 + .75, Y_TRANS2 - .1)       # the small extra light at the 33rd Ave end
        w.skin("BRICK", 0, L, lo, Y_COR, H1 + H2 + ([] if south else [slot]))
        for k, (h1, h2) in enumerate(zip(H1, H2)):
            porch = k == 0
            if not porch: w.reveal("BRICK", h1, .24, sill=False)
            elif south: w.reveal("BRICK", h1, .45, sill=False, left=DW(W_C[0] + W_OPEN / 2))                            # the jamb on the corner is the solid pier itself
            else: w.reveal("BRICK", h1, .45, sill=False, right=S_C[0] - S_OPEN / 2)
            w.reveal("BRICK", h2, .24, mul(WHITE, .9))
            w.b("SOLDIER", h2[0] - .30, h2[1] + .30, Y_SILL2 - .42, Y_SILL2 - .12, 0, .012, ends=False, top=False)      # soldier course under each window
            w.b("STEEL", h1[0] - .10, h1[1] + .10, Y_HEAD, Y_HEAD + .10, 0, .025, BLACK, bottom=True)                   # exposed steel lintel
            loft_window(w, h2, k + (0 if south else 1)); juliet(w, C[k], win); canopy(w, C[k], win + .55, Y_UCAN, 1.40, Y_ANCH)
            if not porch: storefront(w, h1, frost=k >= (6 if south else 3))
            if not south and k >= 3:                    # stock rooms: a lit blind wall behind the filmed glass
                w.q("PLASTER", h1[0] - .6, h1[1] + .6, F - .3, Y_HEAD + .1, -1.8, WHITE); T("PLASTER", [w.p(h1[0] - .6, Y_HEAD + .05, -.3), w.p(h1[1] + .6, Y_HEAD + .05, -.3), w.p(h1[1] + .6, Y_HEAD + .05, -1.8), w.p(h1[0] - .6, Y_HEAD + .05, -1.8)], WHITE, -UP)
            nxt = C[k + 1] if k + 1 < len(C) else None; cw = op + (.95 if south else 1.05); s = 1 if south else -1
            canopy(w, C[k], cw, Y_CAN, 1.55, Y_HEAD + .55, None if nxt is None else tuple(sorted((C[k] + s * cw / 2, nxt - s * cw / 2))))
        if not south:
            w.reveal("BRICK", slot, .24); w.b("STEEL", slot[0], slot[1], slot[2], slot[2] + .06, -.28, -.18, GREYST, ends=False); glass(w.r(*slot, -.22), w.n); S("LOFT1", w.r(slot[0] - .2, slot[1] + .2, slot[2] - .1, slot[3] + .1, -.9), sub=(.1, .2, .3, .8))
        # projecting courses on the piers, full height at the corner
        U = sorted((h[0], h[1]) for h in H1); X = sorted((h[0], h[1]) for h in H2); ends_ = [0] + [u for h in U for u in h] + [L]; ends2 = [0] + [u for h in X for u in h] + [L]
        for i, (a, b) in enumerate(zip(ends_[::2], ends_[1::2])):
            corner = a == 0 if south else b == L
            if corner: courses(w, a, b, walk(*w.xz(a if south else b)) + .15, Y_STR, e0=south, e1=not south); continue
            courses(w, a + .04, b - .04, max(walk(*w.xz(a)), walk(*w.xz(b))) + .2, Y_HEAD - .05)
        for a, b in zip(ends2[::2], ends2[1::2]):
            if (a == 0 if south else b == L): continue
            b = min(b - .32, slot[0] - .08) if not south and a == 0 else (b - .32 if b < L else b); courses(w, a + .32 if a else 0, b, Y_HEAD + .35, Y_HEAD2 + .05)
    # annex: storefront pair, steel canopy and five narrow lights above
    w = W_S; a, b = LM, W_S.L; H1 = [opening(w, c, A_OPEN) for c in A_C]; H2 = [(LM + .95 + i * 1.18, LM + 1.55 + i * 1.18, F + 5.45, F + 7.05) for i in range(5)]
    w.skin("BRICK", a, b, lo, Y_ATOP - .42, H1 + H2)
    for h in H1: w.reveal("BRICK", h, .24, sill=False); storefront(w, h, True, False); w.b("STEEL", h[0] - .08, h[1] + .08, Y_HEAD, Y_HEAD + .10, 0, .025, BLACK, bottom=True)
    for h in H2:
        w.reveal("BRICK", h, .20); glass(w.r(*h, -.18), w.n); S("LOFT0", w.r(h[0] - .15, h[1] + .15, h[2] - .1, h[3] + .1, -1.1), sub=(.3, .2, .5, .8))
        w.b("STEEL", (h[0] + h[1]) / 2 - .025, (h[0] + h[1]) / 2 + .025, h[2], h[3], -.2, -.13, GREYST, top=False)
    w.b("SOLDIER", LM + .7, W_S.L - .5, F + 5.10, F + 5.40, 0, .012, ends=False, top=False)
    canopy(w, (A_C[0] + A_C[1]) / 2, 6.3, Y_CAN, 1.35, Y_HEAD + .55)
    # foundation skirts, buried 1.1 m below the lowest grade, with a drip edge that follows the sidewalk
    for w, hs in ((W_S, [opening(W_S, c, S_OPEN) for c in S_C] + [opening(W_S, c, A_OPEN) for c in A_C]), (W_W, [opening(W_W, c, W_OPEN) for c in W_C][::-1]), (W_N, []), (W_E, [])):
        porch = {W_S: (hs[0] if hs else None), W_W: (hs[-1] if hs else None)}.get(w)
        T("PLINTH", w.r(0, w.L, Y_SKIRT, lo + .005, .004), mul(WHITE, .8), w.n)
        cuts = [0.0] + [u for h in hs for u in h[:2]] + [w.L]
        for i, (a, b) in enumerate(zip(cuts, cuts[1:])):
            hole = i % 2 == 1 and hs
            if b - a < .05 or hole and porch and abs(a - porch[0]) < .01: continue
            g0, g1 = (walk(*w.xz(u)) + .10 for u in (a, b)); d = .004 if hole else .035
            if hole: continue
            T("PLINTH", [w.p(a, lo - .3, d), w.p(b, lo - .3, d), w.p(b, g1, d), w.p(a, g0, d)], WHITE, w.n); T("PLINTH", [w.p(a, g0, d), w.p(b, g1, d), w.p(b, g1, 0), w.p(a, g0, 0)], WHITE, UP, w.u)


def build_sides():
    """Terracotta stucco courtyard wall, party walls, parapets and cornices."""
    lo = F - .34; w = W_N
    C = [4.3 + 7.55 * k for k in range(8)]; H = [upper(c, 3.2 if k % 2 == 0 else 2.2) for k, c in enumerate(C)]; door = (w.L - 3.1, w.L - 2.0, F + .1, F + 2.35); roll = (w.L - 8.2, w.L - 4.9, F + .1, F + 3.1)
    w.skin("STUCCO", 0, w.L, lo, Y_COR + .1, H + [door, roll], col=TERRA)
    for k, h in enumerate(H): w.reveal("STUCCO", h, .24, TERRA); loft_window(w, h, k, doors=k % 2 == 0); juliet(w, C[k], h[1] - h[0], 6)
    for h, n in ((door, "STEEL"), (roll, "LOUVER")):
        w.reveal("STUCCO", h, .16, TERRA); w.q(n, *h, -.16, GREYST)
        w.b("STEEL", h[0] - .1, h[1] + .1, h[3], h[3] + .10, 0, .12, STEEL, bottom=True)
    w.b("METAL", door[1] - .18, door[1] - .14, F + 1.0, F + 1.25, -.16, -.10, CHROME)
    w.b("STUCCO", 0, w.L, Y_SILL2 - .95, Y_SILL2 - .80, 0, .10, mul(TERRA, .9), ends=False, bottom=True)                  # set-off where the wall thickens
    for u in np.linspace(.5, w.L - .5, 9): w.b("STUCCO", u - .32, u + .32, lo, Y_SILL2 - .95, 0, .10, TERRA, top=False)
    for u in (7.9, 30.9, 53.6): tube("METAL", w.p(u, F - .2, .10), w.p(u, Y_COR, .10), .055, .055, 6, srgb(120, 66, 46)); w.b("METAL", u - .15, u + .15, Y_COR - .05, Y_COR + .2, 0, .2, srgb(120, 66, 46), bottom=True)
    W_E2.q("BRICK", 0, W_E2.L, lo, Y_COR, col=mul(WHITE, .86)); W_EA.q("BRICK", 0, W_EA.L, lo, Y_ATOP - .42, col=mul(WHITE, .86))
    W_A1.q("BRICK", 0, W_A1.L, Y_AROOF - .05, Y_COR); W_A2.q("BRICK", 0, W_A2.L, Y_AROOF - .05, Y_COR)
    # string course, two-step corbelled cornice and black metal coping round the tall block
    ring = ((W_SM, 1, 1), (W_A1, 1, -1), (W_A2, -1, 1), (W_E2, 1, 1), (W_N, 1, 1), (W_W, 1, 1))
    for w, e0, e1 in ring:
        mat, c = ("STUCCO", TERRA) if w is W_N else ("BRICK", WHITE); cap = lambda prof, name="STEEL", col=STEEL: w.run(name, prof, e0, e1, col)
        if w is not W_N and w is not W_E2:
            for v, dv in ((Y_STR, COURSE), (Y_COR - .28, COURSE)): w.run("BRICK", [(0, v), (.035, v), (.035, v + dv), (0, v + dv)], e0, e1)
        w.run(mat, [(0, Y_COR), (.05, Y_COR), (.05, Y_COR + .2), (.09, Y_COR + .2), (.09, Y_TOP - .08)], e0, e1, c)
        cap([(.09, Y_TOP - .08), (.13, Y_TOP - .08), (.13, Y_TOP), (-.34, Y_TOP + .03)]); w.run("ROOF", [(-.34, Y_TOP + .03), (-.34, Y_ROOF - .02)], e0, e1)
    for w, e0, e1 in ((W_SA, 0, 1), (W_EA, 1, 0)):
        w.run("BRICK", [(0, Y_ATOP - .42), (.05, Y_ATOP - .42), (.05, Y_ATOP - .08)], e0, e1); w.run("STEEL", [(.05, Y_ATOP - .08), (.09, Y_ATOP - .08), (.09, Y_ATOP), (-.34, Y_ATOP + .03)], e0, e1, STEEL); w.run("ROOF", [(-.34, Y_ATOP + .03), (-.34, Y_AROOF - .02)], e0, e1)


# ------------------------------------------------------------------------------------------------ corner porch
def build_porch():
    global OBJ
    OBJ = "HMart_Building"
    o = W_S; U0, U1, D0, D1 = .45, PORCH_U, .45, PORCH_D; q = lambda u, d: o.xz(u, -d)
    gu, gd = (0, 1.2, 3.0, U1), (0, 1.2, 3.0, D1)
    for a, b in zip(gu, gu[1:]):
        for c, d in zip(gd, gd[1:]): T("CONC", [(x, porch_h(x, z), z) for x, z in (q(a, c), q(b, c), q(b, d), q(a, d))], mul(WHITE, .92), UP)
    T("STUCCO", [o.p(U0 - .4, Y_HEAD + .02, -D0 + .4), o.p(U1, Y_HEAD + .02, -D0 + .4), o.p(U1, Y_HEAD + .02, -D1), o.p(U0 - .4, Y_HEAD + .02, -D1)], srgb(226, 218, 204), -UP)
    for u in (1.9, 4.6):
        for d in (1.9, 4.3): E("warm", [o.p(u + .16 * math.cos(t), Y_HEAD - .002, -d + .16 * math.sin(t)) for t in np.arange(6) * math.pi / 3], -UP)
    # returns beside the openings
    lo = F - .34; u2 = S_C[0] + S_OPEN / 2; d2 = DW(W_C[0] - W_OPEN / 2)
    T("BRICK", [o.p(u2, lo, -.45), o.p(U1, lo, -.45), o.p(U1, Y_HEAD, -.45), o.p(u2, Y_HEAD, -.45)], mul(WHITE, .8), -o.n); T("BRICK", [o.p(.45, lo, -d2), o.p(.45, lo, -D1), o.p(.45, Y_HEAD, -D1), o.p(.45, Y_HEAD, -d2)], mul(WHITE, .8), o.u)
    # north wall: sliding doors, parked open; east wall: glazed produce window
    n = Wall(q(U0, D1), q(U1, D1)); L = n.L; top = F + 2.45
    for a, b in ((0, .42), (L - .42, L)): n.q("BRICK", a, b, F - .02, Y_HEAD + .02); courses(n, a, b, F + .2, Y_HEAD)
    fr = lambda w, a, b, lo_, hi, e=True, c=BLACK: w.b("STEEL", a, b, lo_, hi, -.12, .03, c, ends=e, top=not e, bottom=not e)
    x0, x1 = .42, L - .42; c = L / 2; pw = (x1 - x0) / 4
    for u in (x0, x1 - .07): fr(n, u, u + .07, F, Y_HEAD)
    fr(n, x0 + .07, x1 - .07, top, top + .24, False, GREYST); fr(n, x0 + .07, x1 - .07, Y_HEAD - .09, Y_HEAD + .02, False); glass(n.r(x0 + .07, x1 - .07, top + .24, Y_HEAD - .09, -.05), n.n)
    for s in (-1, 1):
        for k, dd in ((1, -.10), (.82, -.03)):          # fixed light, and the sliding leaf parked just in front of it
            a, b = sorted((c + s * 2 * pw * k - s * .05 * (k == 1), c + s * (2 * pw * k - pw)))
            for e0, e1 in ((a, a + .05), (b - .05, b)): n.b("METAL", e0, e1, F + .02, top, dd - .03, dd + .02, GREYST, top=False)
            n.b("METAL", a, b, F + .02, F + .22, dd - .03, dd + .02, GREYST, ends=False); glass(n.r(a + .05, b - .05, F + .22, top, dd), n.n)
        m = c + s * pw * 1.25; S("AUTODOOR", n.r(m - .13, m + .13, F + 1.45, F + 1.71, .0))
    n.b("PAINT", c - .16, c + .16, top + .05, top + .17, .03, .10, BLACK, bottom=True); S("WELCOME", n.r(c - 1.25, c + 1.25, top + .42, top + .42 + 2.5 * 160 / 1088, -.03))
    S("HOURS", n.r(x0 + .30, x0 + .30 + .30, F + 1.35, F + 1.725, .002))
    e = Wall(q(U1, D1), q(U1, D0)); L = e.L; e.q("BRICK", 0, .5, F - .05, Y_HEAD + .02); e.q("BRICK", L - 1.15, L, lo, Y_HEAD + .02); courses(e, L - 1.15, L, F + .2, Y_HEAD); gl = (.5, L - 1.15)
    e.b("STEEL", *gl, F - .05, F + .30, -.12, .05, BLACK, ends=False); fr(e, *gl, top, top + .14, False); fr(e, *gl, Y_HEAD - .09, Y_HEAD + .02, False)
    for k in range(4): u = gl[0] + (gl[1] - gl[0]) * k / 3; fr(e, max(gl[0], u - .04), min(gl[1], u + .04), F + .30, Y_HEAD)
    glass(e.r(*gl, F + .30, top, -.04), e.n); glass(e.r(*gl, top + .14, Y_HEAD - .09, -.04), e.n); S("LOGO", e.r(gl[0] + 1.5, gl[0] + 2.1, F + 1.5, F + 2.01, -.02))
    for w in (n, e):                                    # plain backs seen from the sales floor
        w.q("GREY", 0, .42, F, Y_CEIL, -.13, back=True); w.q("GREY", w.L - (.42 if w is n else 1.15), w.L, F, Y_CEIL, -.13, back=True)
    # framed notices on both faces of the corner pier, as on opening day
    for w, u in ((W_S, .78), (W_W, W_W.L - .60)):
        g = walk(*w.xz(u)); w.b("STEEL", u - .20, u + .20, g + 1.30, g + 1.86, .03, .08, BLACK, bottom=True); S("POSTER0" if w is W_S else "POSTER1", w.r(u - .16, u + .16, g + 1.35, g + 1.81, .083))
        S("NUMBER", w.r(u - .22, u + .22, g + 2.25, g + 2.47, .036))
    # water-pack pallets and tiered flowers, where the opening-day photo has them
    for u, d in ((5.45, 1.55), (5.45, 2.85)):
        x, z = q(u, d); y = porch_h(x, z); box("WOOD", (x, y + .07, z), (1.1, .14, 1.0), srgb(190, 150, 104)); crate("WATER", x, y + .14, z, 1.05, .92, .95)
        mark("PROP", (x, y + .55, z), None, (1.1, 1.1, 1.0))
    for i in range(3):
        for j in range(4): x, z = q(.85 + .34 * i, 2.0 + j * .62); blossom(x, porch_h(x, z) + .16 + .24 * (2 - i), z, .24, (i + j) % 4)
        x, z = q(.85 + .34 * i, 2.93); box("WOOD", (x, porch_h(x, z) + .08 + .12 * (2 - i), z), (.33, .16 + .24 * (2 - i), 2.5), srgb(120, 84, 56))
    x, z = q(1.2, 2.93); mark("PROP", (x, porch_h(x, z) + .45, z), None, (1.0, .9, 2.5))


def crate(region, x, y, z, w, d, h, col=WHITE):
    """Stacked goods: one picture on four sides and the top, cropped to the right proportions."""
    _, (_, _, RW, RH) = REGIONS[region]; k = min(.95, w / h * RH / RW); t = RNG.uniform(0, 1 - k)
    for i, (a, b) in enumerate((((-1, 1), (1, 1)), ((1, 1), (1, -1)), ((1, -1), (-1, -1)), ((-1, -1), (-1, 1)))):
        P = [(x + a[0] * w / 2, y, z + a[1] * d / 2), (x + b[0] * w / 2, y, z + b[1] * d / 2)]; S(region, [P[0], P[1], (P[1][0], y + h, P[1][2]), (P[0][0], y + h, P[0][2])], mul(col, 1 - .08 * (i % 2)), (t, 0, t + k, 1))
    S(region, [(x - w / 2, y + h, z + d / 2), (x + w / 2, y + h, z + d / 2), (x + w / 2, y + h, z - d / 2), (x - w / 2, y + h, z - d / 2)], col, (t, .55, t + k, .95))


def blossom(x, y, z, r, kind, n=6):
    """Potted chrysanthemum: terracotta pot and a domed head of flowers."""
    mat, (X, Y, W, H) = REGIONS[f"FLOWER{kind}"]; t0 = RNG.random(); ring = lambda k, h: [(x + r * k * math.cos(t0 + 2 * math.pi * i / n), y + h * r, z + r * k * math.sin(t0 + 2 * math.pi * i / n)) for i in range(n)]
    P = ring(1, .55) + ring(.72, 1.15) + [(x, y + r * 1.42, z)]; pos = [(.5 + .46 * k * math.cos(2 * math.pi * i / n), .5 + .46 * k * math.sin(2 * math.pi * i / n)) for k in (1, .6) for i in range(n)] + [(.5, .5)]
    emit(mat, P, [((X + 2 + (W - 4) * a) / N, 1 - (Y + 2 + (H - 4) * b) / N) for a, b in pos], WHITE, [(i, n + i, n + (i + 1) % n, (i + 1) % n) for i in range(n)] + [(n + i, 2 * n, n + (i + 1) % n) for i in range(n)], True)
    tube("PAINT", (x, y, z), (x, y + r * .7, z), r * .5, r * .66, 5, srgb(168, 88, 58))


# ------------------------------------------------------------------------------------------------ signs
def build_signs():
    global OBJ
    OBJ = "HMart_Signage"
    # --- terracotta blade on the Belmont side of the corner pier: cow, red H tile, blue MART, neon Asian, GROCERY
    ub, t, d0, d1 = 1.02, .30, .34, 1.40; faces = (Wall(W_S.xz(ub - t / 2, d0), W_S.xz(ub - t / 2, d1)), Wall(W_S.xz(ub + t / 2, d1), W_S.xz(ub + t / 2, d0))); W = d1 - d0; lo, hi = F + 4.85, F + 8.75
    for w in faces:
        w.q("PAINT", 0, W, lo, hi, 0, TERRA); z = w.r(.20, .86, hi - 1.17, hi - .51, .07); w.b("PAINT", .20, .86, hi - 1.17, hi - .51, 0, .066, RED, bottom=True); S("HTILE", z)
        cow = [(.30, .12), (.42, .04), (.60, .06), (.70, .15), (.92, .10), (.98, .22), (.80, .34), (.76, .54), (.66, .76), (.60, .92), (.42, .97), (.30, .88), (.28, .70), (.22, .48), (.20, .32), (.04, .28), (.02, .14), (.18, .12)]
        k = .92; P = [(.07 + k * x, hi + .26 - k * .75 * y) for x, y in cow]; mat, (X, Y, RW, RH) = REGIONS["COW"]
        emit(mat, [w.p(a, b, .05) for a, b in P] + [w.p(.07 + k * .5, hi + .26 - k * .75 * .5, .05)], [((X + RW * x) / N, 1 - (Y + RH * y) / N) for x, y in cow] + [((X + RW * .5) / N, 1 - (Y + RH * .5) / N)], WHITE, [((i + 1) % len(P), i, len(P)) for i in range(len(P))])
        for (a, b), (c, d) in zip(P, P[1:] + P[:1]): T("PAINT", [w.p(a, b, -t / 2), w.p(c, d, -t / 2), w.p(c, d, .05), w.p(a, b, .05)], BLACK, w.u * (b - d) + UP * (c - a))
        for i, ch in enumerate("MART"): h = .50; letter(ch, w, (W - LETTERS[ch][1] * h) / 2, hi - 1.75 - i * .545, h, .0, .085, "blue", mul(BLUE, .6))
        S("ASIAN", w.r(.13, .93, lo + .06, lo + .38, .02))
        for u in (.025, W - .025): w.b("PAINT", u - .012, u + .012, lo + .05, hi - .04, 0, .02, BLACK, top=False); E("violet", w.r(u - .012, u + .012, lo + .05, hi - .04, .024), w.n)
    w = faces[0]; P = lambda u, v, d: w.p(u, v, d)
    for u, o in ((0, -w.u), (W, w.u)): T("PAINT", [P(u, lo, 0), P(u, lo, -t), P(u, hi, -t), P(u, hi, 0)], STEEL, o)
    T("PAINT", [P(0, hi, 0), P(W, hi, 0), P(W, hi, -t), P(0, hi, -t)], STEEL, UP)
    E("violet", [P(W + .012, lo + .05, -t / 2 - .02), P(W + .012, lo + .05, -t / 2 + .02), P(W + .012, hi - .05, -t / 2 + .02), P(W + .012, hi - .05, -t / 2 - .02)], w.u)
    T("STEEL", [P(-.10, lo, .11), P(W + .10, lo, .11), P(W + .10, lo, -t - .11), P(-.10, lo, -t - .11)], STEEL, UP)
    g0, g1 = lo - .40, lo - .02; x0, x1 = -.06, W + .06; n = 6
    for w in faces: w.b("STEEL", -.10, W + .10, lo - .03, lo + .02, -t / 2, .11, STEEL, bottom=True); w.q("PAINT", x0, x1, g0, g1, .07, TERRA); S("GROCERY", w.r(x0 + .04, x1 - .04, g0 + .05, g0 + .05 + (x1 - x0 - .08) / 4, .075))
    w = faces[0]
    for u, o in ((x0, -w.u), (x1, w.u)): T("PAINT", [P(u, g0, .07), P(u, g0, -t - .07), P(u, g1, -t - .07), P(u, g1, .07)], TERRA, o)
    T("PAINT", [P(x0, g0, .07), P(x1, g0, .07), P(x1, g0, -t - .07), P(x0, g0, -t - .07)], mul(TERRA, .8), -UP)
    arc = [(.12 + (W - .24) * i / n, g0 - .20 * math.sin(math.pi * i / n) ** .7) for i in range(n + 1)]                    # curved keel under the rider
    for w in faces: T("PAINT", [w.p(u, v, .0) for u, v in arc], TERRA, w.n)
    for (a, b), (c, d) in zip(arc, arc[1:]): T("PAINT", [P(a, b, 0), P(c, d, 0), P(c, d, -t), P(a, b, -t)], mul(TERRA, .85), -UP)
    for v in (lo + .05, lo + 1.5, hi - .75): W_S.b("STEEL", ub - .07, ub + .07, v, v + .14, .0, d0, BLACK, ends=True, bottom=True); W_S.b("STEEL", ub - .17, ub + .17, v - .08, v + .22, 0, .05, BLACK, bottom=True)
    # --- red and green channel letters standing on the two porch canopies, between the tie rods
    if BRIEF_ADDITIONS:
        h, gap = .54, .10; word = [("H", "red", RED), (" ", 0, 0), ("M", "green", GREEN), ("A", "green", GREEN), ("R", "green", GREEN), ("T", "green", GREEN)]; adv = lambda c: .26 if c == " " else LETTERS[c][1] * h + gap
        for w, c in ((W_S, S_C[0]), (W_W, W_C[0])):
            tot = sum(adv(a[0]) for a in word) - gap; u = c - tot / 2; v = Y_CAN + .17; w.b("STEEL", u - .06, u + tot + .06, v, v + .07, 1.35, 1.50, BLACK)
            for ch, sw, col in word:
                if ch != " ": letter(ch, w, u, v + .07, h, 1.36, 1.49, sw, mul(col, .45), back=True)
                u += adv(ch)
    # --- yellow Belmont Dairy banners, square to the wall
    for w, u in [(W_S, (S_C[k] + S_C[k + 1]) / 2) for k in (0, 2, 4, 6)] + [(W_W, (W_C[1] + W_C[2]) / 2)]:
        v1, a, b = Y_SILL2 + 1.05, .16, .92; v0 = v1 - 2.13
        for s in (-1, 1):
            f = Wall(w.xz(u + s * .006, a if s < 0 else b), w.xz(u + s * .006, b if s < 0 else a)); S("BANNER", f.r(0, b - a, v0, v1))
        for v in (v0 - .02, v1 + .02): tube("STEEL", w.p(u, v, .03), w.p(u, v, b + .05), .022, .022, 5, BLACK); plate(w, u, v, .24)


# ------------------------------------------------------------------------------------------------ the store
def hang(region, u, d, v, width, drop=.5):
    """Two-sided aisle header on rods."""
    h = width * REGIONS[region][1][3] / REGIONS[region][1][2]; f, g = Wall(W_S.xz(u - width / 2, -d), W_S.xz(u + width / 2, -d)), Wall(W_S.xz(u + width / 2, -d - .02), W_S.xz(u - width / 2, -d - .02))
    for w in (f, g): S(region, w.r(0, width, v, v + h, .004))
    for x in (.12, width - .12): rod(f.p(x, v + h, -.01), f.p(x, v + h + drop, -.01), .01)


def island(u, d, L, W, kinds, head=None):
    """Two-sided produce table: black base, timber rim, six heaped bins."""
    c = W_S.p(u, F, -d); box("CEDAR", c + UP * .36, (L, .72, W), mul(WHITE, .8), skip="bt"); box("PAINT", c + UP * .04, (L + .02, .09, W + .02), BLACK, skip="bt")
    n = 3; ridge = F + 1.22; rim = F + .74
    for s in (1, -1):
        for i in range(n):
            mat, (X, Y, RW, RH) = REGIONS[f"PROD{kinds[(i + (0 if s > 0 else 3)) % len(kinds)]}"]; a, b = -L / 2 + L * i / n + .02, -L / 2 + L * (i + 1) / n - .02; G = []
            for j, (k, y) in enumerate(((1.0, rim), (.52, (rim + ridge) / 2 + .10), (0.0, ridge))):
                for m in range(4): x = a + (b - a) * m / 3; G.append((W_S.p(u + x, y + (.07 if 0 < m < 3 and j < 2 else 0) + RNG.uniform(0, .03), -d + s * W / 2 * k), ((X + 3 + (RW - 6) * m / 3) / N, 1 - (Y + 3 + (RH - 6) * (1 - j / 2)) / N)))
            fs = [(r * 4 + m, r * 4 + m + 1, r * 4 + m + 5, r * 4 + m + 4) for r in range(2) for m in range(3)]
            emit(mat, [g[0] for g in G], [g[1] for g in G], WHITE, [f if s > 0 else f[::-1] for f in fs], True)
        T("CEDAR", [W_S.p(u - L / 2, rim - .09, -d + s * (W / 2 + .03)), W_S.p(u + L / 2, rim - .09, -d + s * (W / 2 + .03)), W_S.p(u + L / 2, rim + .05, -d + s * (W / 2 + .03)), W_S.p(u - L / 2, rim + .05, -d + s * (W / 2 + .03))], WHITE, W_S.n * s)
    for s in (-1, 1): T("CEDAR", [W_S.p(u + s * L / 2, rim - .05, -d + W / 2), W_S.p(u + s * L / 2, rim - .05, -d - W / 2), W_S.p(u + s * L / 2, ridge + .02, -d)], WHITE, W_S.u * s)
    if head: hang(head, u, d, F + 2.55, 2.3, Y_CEIL - F - 3.0)
    mark("PROP", W_S.p(u, F + .6, -d), np.c_[W_S.u, UP, W_S.n], (L, 1.2, W))


def gondola(u, d0, d1, a, b, h=1.95):
    """Shelf run at right angles to Belmont, with end caps."""
    w = .86; L = d1 - d0; f = Wall(W_S.xz(u - w / 2, -d1), W_S.xz(u - w / 2, -d0)); g = Wall(W_S.xz(u + w / 2, -d0), W_S.xz(u + w / 2, -d1))
    for wl, reg in ((f, a), (g, b)):
        for k in range(2): S(reg, wl.r(L * k / 2, L * (k + 1) / 2, F + .1, F + h), sub=(.02 + .1 * k, 0, .88 + .1 * k, 1))
    for wl in (Wall(W_S.xz(u - w / 2, -d0), W_S.xz(u + w / 2, -d0)), Wall(W_S.xz(u + w / 2, -d1), W_S.xz(u - w / 2, -d1))): S(b if wl.n @ W_S.n > 0 else a, wl.r(0, w, F + .1, F + h), sub=(.3, 0, .45, 1)); wl.b("PAINT", -.02, w + .02, F, F + .12, 0, .05, BLACK)
    T("GREY", [W_S.p(u - w / 2, F + h, -d0), W_S.p(u + w / 2, F + h, -d0), W_S.p(u + w / 2, F + h, -d1), W_S.p(u - w / 2, F + h, -d1)], WHITE, UP)
    mark("PROP", W_S.p(u, F + h / 2, -(d0 + d1) / 2), np.c_[W_S.u, UP, W_S.n], (w, h, L))


def case(w, u0, u1, d, region, h=1.30):
    """Service counter along a wall frame: lit display front, sloped glass, steel top."""
    _, (_, _, RW, RH) = REGIONS[region]; full = h * RW / RH; n = max(1, round((u1 - u0) / full)); k = min(1.0, (u1 - u0) / n / full)
    for i in range(n): S(region, w.r(u0 + (u1 - u0) * i / n, u0 + (u1 - u0) * (i + 1) / n, F + .12, F + h, d), sub=(0, 0, k, 1))
    w.b("PAINT", u0, u1, F, F + .14, d - .8, d + .02, BLACK, ends=False, top=False)
    T("METAL", [w.p(u0, F + h, d), w.p(u1, F + h, d), w.p(u1, F + h, d - .8), w.p(u0, F + h, d - .8)], CHROME, UP, w.u)
    for u, o in ((u0, -w.u), (u1, w.u)): T("PAINT", [w.p(u, F, d), w.p(u, F, d - .8), w.p(u, F + h, d - .8), w.p(u, F + h, d)], BLACK, o)
    E("white", w.r(u0 + .05, u1 - .05, F + h - .05, F + h - .02, d + .012), w.n)
    solid(w, u0, u1, F, F + h, d - .8, d, "PROP")


def build_store():
    global OBJ
    OBJ = "HMart_Interior"
    o = W_S; E_ = o.L - .45; BD = 17.0                  # back-of-house partition
    flat = lambda nm, u0, u1, d0, d1, v, up, col=WHITE: T(nm, [o.p(u0, v, -d0), o.p(u1, v, -d0), o.p(u1, v, -d1), o.p(u0, v, -d1)], col, UP if up else -UP)
    for v, nm, up in ((F, "FLOOR", True), (Y_CEIL, "CEIL", False)): flat(nm, PORCH_U, E_, .25, PORCH_D, v, up); flat(nm, .25, E_, PORCH_D, BD, v, up)
    back = Wall(o.xz(.25, -BD), o.xz(E_, -BD)); back.q("GREY", 0, back.L, F, Y_CEIL, 0)
    hs = [(c - W_OPEN / 2, c + W_OPEN / 2, F - .4, Y_HEAD) for c in W_C]; W_W.skin("GREY", W_W.L - BD, W_W.L - PORCH_D, F, Y_CEIL, hs, -.30, mul(WHITE, 2.2), True)
    hs = [opening(W_S, c, S_OPEN) for c in S_C] + [opening(W_S, c, A_OPEN) for c in A_C]; W_S.skin("GREY", PORCH_U, E_, F, Y_CEIL, hs, -.30, mul(WHITE, 2.2), True)
    W_E.q("GREY", .3, BD, F, Y_CEIL, -.40, mul(WHITE, 2.2), True)
    # --- produce hall behind the Belmont glass, fresh flowers by the door
    island(10.4, 2.5, 4.4, 1.9, (0, 1, 2, 3, 4, 5), "HD_PRODUCE"); island(17.0, 2.5, 4.4, 1.9, (6, 2, 7, 1, 5, 0), "HD_PRODUCE"); island(23.7, 2.5, 4.4, 1.9, (3, 4, 1, 7, 0, 6))
    island(13.7, 6.4, 4.4, 1.9, (5, 7, 3, 0, 2, 6)); island(20.4, 6.4, 4.4, 1.9, (1, 6, 0, 4, 7, 2))
    for i in range(3): x, z = o.xz(7.35, -(2.0 + i * 1.15)); crate("RICE", x, F, z, .9, .95, .85); mark("PROP", (x, F + .43, z), None, (.9, .85, .95))
    # --- dry goods, drinks and beer toward the annex
    for i in range(8): gondola(29.0 + i * 2.95, 2.6, 12.6, ("CANS", "DRINKS")[i % 2], ("CANS", "DRINKS")[i // 2 % 2])
    hang("HD_BEER", 50.2, 2.0, F + 2.6, 2.3, .9)
    # --- back wall: deli kitchen under its cedar trellis, seafood on blue tile, freezer doors
    b = back; S("KITCHEN", b.r(6.6, 12.9, F, F + 2.55, .02)); S("KITCHEN", b.r(12.9, 19.2, F, F + 2.55, .02), sub=(.05, 0, .95, 1))
    b.b("CEDAR", 6.4, 19.4, F + 2.55, F + 3.45, 0, .22, bottom=True); S("DELIKITCHEN", b.r(6.8, 12.6, F + 2.67, F + 2.67 + 5.8 * 144 / 1280, .23)); S("BESTQUALITY", b.r(13.2, 19.0, F + 2.67, F + 2.67 + 5.8 * 144 / 1280, .23))
    for i in range(14): u = 6.6 + i * .97; b.b("CEDAR", u - .05, u + .05, F + 3.52, F + 3.66, .2, 2.5, ends=True, bottom=True)
    for d in (.5, 2.2): b.b("CEDAR", 6.4, 19.4, F + 3.36, F + 3.52, d - .06, d + .06, ends=True, bottom=True)
    case(b, 6.8, 19.0, 1.9, "DELI", 1.35); S("SEAFOOD", b.r(20.2, 29.4, F, F + 2.7, .02)); b.b("CEDAR", 20.2, 29.4, F + 2.7, F + 3.3, 0, .15, bottom=True); S("HD_SEAFOOD", b.r(23.2, 26.4, F + 2.72, F + 2.72 + 3.2 * 128 / 704, .16)); case(b, 20.6, 29.0, 1.6, "SEAFOOD", 1.05)
    for i in range(3): S("FREEZER", b.r(30.4 + i * 7.4, 37.8 + i * 7.4, F + .05, F + 2.30, .75))
    b.b("PAINT", 30.4, 52.6, F + 2.30, F + 2.55, 0, .80, BLACK, ends=True); S("DRINKS", b.r(53.2, 59.8, F + .1, F + 2.3, .4))
    # --- 33rd Avenue side: bakery case, then the K-TOWN food hall and its tables
    k = Wall(o.xz(5.9, -16.6), o.xz(5.9, -7.2))         # faces west, toward the street windows
    k.q("GREY", 0, k.L, F + 2.45, Y_CEIL, .0); k.q("GREY", 0, k.L, F, F + 2.45, -.9); S("KTOWN", k.r(.5, 5.2, F + 2.3, F + 2.3 + 4.7 * 448 / 1024 * .9, .05)); S("KITCHEN", k.r(.3, 5.2, F + .9, F + 2.4, -.88)); case(k, .3, 5.2, .35, "DELI", 1.1)
    S("HD_BAKERY", k.r(6.1, 8.9, F + 2.75, F + 2.75 + 2.8 * 128 / 704, .05)); case(k, 5.7, 9.2, .35, "BAKERY", 1.35); S("BAKERY", k.r(5.7, 9.2, F + 1.4, F + 2.42, -.88))
    for d in (9.0, 11.6, 14.2):                         # food-hall tables
        x, z = o.xz(2.6, -d); tube("WOOD", (x, F + .71, z), (x, F + .75, z), .42, .42, 8, srgb(206, 164, 112), True); tube("STEEL", (x, F, z), (x, F + .71, z), .05, .05, 5, BLACK); mark("PROP", (x, F + .38, z), None, (.8, .76, .8))
        for s in (-1, 1): box("PAINT", (x, F + .44, z + s * .78), (.40, .06, .40), YELLOW); box("PAINT", (x, F + .68, z + s * .97), (.40, .42, .05), YELLOW); box("STEEL", (x, F + .2, z + s * .78), (.07, .42, .07), BLACK, skip="bt")
    # --- checkouts between the doors and the deli
    for i in range(3):
        u = 8.6 + i * 2.6; c = o.p(u, F, -11.0); f = Wall(o.xz(u - .45, -12.3), o.xz(u - .45, -9.7)); g = Wall(o.xz(u + .45, -9.7), o.xz(u + .45, -12.3))
        for w in (f, g): S("CHECKOUT", w.r(0, 2.6, F + .02, F + .95))
        T("PAINT", [o.p(u - .45, F + .95, -9.7), o.p(u + .45, F + .95, -9.7), o.p(u + .45, F + .95, -12.3), o.p(u - .45, F + .95, -12.3)], RUBBER, UP); box("PAINT", c + V(0, .48, 1.3), (.9, .95, .02), RED, skip="bnt"); box("PAINT", c + V(.2, 1.15, -.4), (.34, .32, .08), BLACK)
        tube("STEEL", c + V(-.3, .95, .9), c + V(-.3, 2.2, .9), .025, .025, 4, GALV); S("LANE", [c + V(-.52, 2.2, .93), c + V(-.08, 2.2, .93), c + V(-.08, 2.38, .93), c + V(-.52, 2.38, .93)]); mark("PROP", c + UP * .5, np.c_[o.u, UP, o.n], (.9, 1.0, 2.6))
    # --- structure overhead: mustard columns, spiral ducts, globe lamps and strip lights
    for i in range(1, 9): box("PAINT", o.p((i + .08) * S_PITCH, (F + Y_CEIL) / 2, -8.5), (.26, Y_CEIL - F, .26), MUSTARD, skip="bt"); solid(o, (i + .08) * S_PITCH - .13, (i + .08) * S_PITCH + .13, F, Y_CEIL, -8.63, -8.37)
    for d in (4.6, 10.6): tube("METAL", o.p(7.0, F + 3.72, -d), o.p(52.0, F + 3.72, -d), .30, .30, 8, DUCT, True, None, True)
    for i in range(7): box("METAL", o.p(10.5 + i * 6.3, F + 3.52, -4.1), (.6, .34, .40), DUCT, skip="t")
    for c in S_C[1:]:
        p = o.p(c, F + 3.10, -1.35); rod(p + UP * .2, p + UP * (Y_CEIL - F - 3.1), .012); tube(None, p - UP * .17, p, .09, .21, 6, sw="white"); tube(None, p, p + UP * .17, .21, .09, 6, sw="white")
        E("white", [p + V(a * .09, -.17, b * .09) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))], -UP)
    for i in range(7):
        for d in (3.4, 7.6, 12.6): u = 8.6 + i * 6.64; E("white", [o.p(u, Y_CEIL - .14, -d), o.p(u + 3.0, Y_CEIL - .14, -d), o.p(u + 3.0, Y_CEIL - .14, -d - .22), o.p(u, Y_CEIL - .14, -d - .22)], -UP)
    for d in (8.2, 10.9, 13.6): E("warm", [o.p(1.6, Y_CEIL - .1, -d), o.p(3.8, Y_CEIL - .1, -d), o.p(3.8, Y_CEIL - .1, -d - .25), o.p(1.6, Y_CEIL - .1, -d - .25)], -UP)


# ------------------------------------------------------------------------------------------------ roof
def ortho(px, py):
    """Pixel of the 2024 ortho crop -> footprint metres (u east from the west wall, d north from Belmont)."""
    return (px - 313.5) / 873.5 * W_S.L, (904.5 - py) / 444.0 * W_E.L


def build_roof():
    global OBJ
    OBJ = "HMart_Roof"
    o = W_S; i_ = .34; p = lambda u, d, v: o.p(u, v, -d); deep = W_E.L
    for nm, (u0, u1, d0, d1), v in (("ROOF", (i_, LM - i_, i_, DA + i_), Y_ROOF), ("ROOF", (i_, o.L - i_ + .3, DA + i_, deep - i_ + .1), Y_ROOF), ("ROOF", (LM, o.L - i_, i_, DA), Y_AROOF)):
        T(nm, [p(u0, d0, v), p(u1, d0, v), p(u1, d1, v), p(u0, d1, v)], WHITE, UP)
    roof_y = lambda u, d: Y_AROOF if u > LM and d < DA else Y_ROOF
    for px, py in [(x, 562) for x in (480, 540, 632, 717, 800, 862, 958, 1019, 1116)] + [(x, 803) for x in (450, 540, 631, 717, 838, 919, 1042, 1107)]:
        u, d = ortho(px, py); y = roof_y(u, d); c = p(u, d, y); box("METAL", c + UP * .17, (1.55, .34, 1.55), GREYST, skip="bt")       # curb-mounted skylight with a white dome
        Q = [(c + V(a * .74, .34, b * .74), c + V(a * .42, .60, b * .42)) for a, b in ((-1, 1), (1, 1), (1, -1), (-1, -1))]; T("METAL", [c + V(a * .775, .34, b * .775) for a, b in ((-1, 1), (1, 1), (1, -1), (-1, -1))], GREYST, UP)
        emit("HM_TrimMetal", [q[0] for q in Q] + [q[1] for q in Q], [(.1 * k % 1, 1 - (SHEETS["HM_TrimMetal"][1]["PAINT"][0] + 40) / N) for k in range(8)], OFFWHITE, [(k, (k + 1) % 4, 4 + (k + 1) % 4, 4 + k) for k in range(4)] + [(4, 5, 6, 7)], True)
    for px, py in ((512, 582), (672, 588), (825, 590), (988, 590), (432, 604), (1140, 603), (490, 737), (588, 735), (680, 735), (783, 735), (883, 735), (985, 735), (395, 682), (418, 530), (1150, 703), (1098, 748)):
        u, d = ortho(px, py); c = p(u, d, roof_y(u, d)); box("METAL", c + UP * .14, (.56, .28, .56), GALV, skip="bt"); tube("METAL", c + UP * .28, c + UP * .46, .17, .17, 6, GALV); tube("METAL", c + UP * .44, c + UP * .62, .36, .10, 7, GALV, True)
    for px, py, sx, sz, h in ((588, 495, .95, 3.5, 1.05), (436, 488, 2.2, 1.3, 1.25), (827, 672, 1.3, 1.3, .95), (1158, 741, 1.1, 1.1, .8)):                                                        # packaged units on sleepers
        u, d = ortho(px, py); y = roof_y(u, d); c = p(u, d, y)
        for s in (-1, 1): box("WOOD", c + V(s * sx * .36, .07, 0), (.10, .14, sz + .1), srgb(140, 120, 96))
        box("METAL", c + UP * (.14 + h / 2), (sx, h, sz), OFFWHITE, skip="b"); S("VENT", [c + V(-sx * .42, .25, sz / 2 + .006), c + V(sx * .42, .25, sz / 2 + .006), c + V(sx * .42, h * .85, sz / 2 + .006), c + V(-sx * .42, h * .85, sz / 2 + .006)])
        for k in range(2 if sz > 2 or sx > 2 else 1):
            o2 = V(0, 0, (k - .5) * sz * .5) if sz > 2 else (V((k - .5) * sx * .5, 0, 0) if sx > 2 else V(0, 0, 0)); tube("METAL", c + o2 + UP * (.14 + h), c + o2 + UP * (.24 + h), .36, .36, 8, GREYST); E("black", [c + o2 + V(.35 * math.cos(t), .22 + h, .35 * math.sin(t)) for t in np.arange(8) * math.pi / 4], UP)
        solid(Wall((c[0] - sx / 2, c[2]), (c[0] + sx / 2, c[2])), 0, sx, y, y + h + .14, -sz / 2, sz / 2, "PROP")
    pts = [ortho(a, b) for a, b in ((470, 510), (520, 510), (575, 510))]
    for (a, b), (c, d) in zip(pts, pts[1:]): tube("METAL", p(a, b, Y_ROOF + .22), p(c, d, Y_ROOF + .22), .045, .045, 5, GALV)
    a, b = ortho(414, 481); tube("METAL", p(a, b, Y_ROOF), p(a, b, Y_ROOF + 1.5), .14, .14, 7, GALV); tube("METAL", p(a, b, Y_ROOF + 1.5), p(a, b, Y_ROOF + 1.75), .24, 0, 7, GALV)
    a, b = ortho(832, 622); box("METAL", p((a + LM) / 2 + 3.0, b, Y_ROOF + .10), (LM - a + 4.0, .08, .08), GALV)


# ------------------------------------------------------------------------------------------------ sidewalk furniture
def cart(u, d, y, yaw):
    """Black wire cart with the yellow handle and child seat seen in the store photographs."""
    c = W_S.p(u, 0, d); R = rot_y(yaw); q = lambda x, h, z: V(c[0], y + h, c[2]) + R @ V(x, 0, z); b = lambda a, e, r=.012, col=BLACK: tube("STEEL", q(*a), q(*e), r, r, 3, col)
    T0 = [(-.40, .98, -.26), (.42, .88, -.20), (.42, .88, .20), (-.40, .98, .26)]; B0 = [(-.34, .58, -.22), (.36, .58, -.16), (.36, .58, .16), (-.34, .58, .22)]
    for L in (T0, B0): [b(L[i], L[(i + 1) % 4]) for i in range(4)]
    for s in (0, 1):
        lo, hi = (B0[0], B0[1]), (T0[0], T0[1]); z = 1 if s == 0 else -1
        for t in (.0, .33, .66, 1.0): b(*[tuple(a[k] + (e[k] - a[k]) * t if k < 2 else (a[k] + (e[k] - a[k]) * t) * z for k in range(3)) for a, e in (lo, hi)], .009)
        b((-.44, .15, -.24 * z), (.40, .13, -.18 * z), .016); b((-.44, .15, -.24 * z), (-.42, 1.0, -.25 * z), .016); b((.40, .13, -.18 * z), (.36, .58, -.16 * z), .014)
        for x in (-.40, .38): tube("PAINT", q(x, .06, -.22 * z - .015), q(x, .06, -.22 * z + .015), .06, .06, 5, RUBBER, True)
    tube("PAINT", q(-.47, 1.02, -.27), q(-.47, 1.02, .27), .022, .022, 5, YELLOW); T("PAINT", [q(-.36, .74, -.2), q(-.36, .74, .2), q(-.36, .93, .2), q(-.36, .93, -.2)], YELLOW, R @ V(-1, 0, 0))


def build_site():
    global OBJ
    OBJ = "HMart_Site"
    g = lambda u, d, w=W_S: walk(*w.xz(u, d))
    if BRIEF_ADDITIONS:
        # cart corral against the brick pier between the porch and the first shop window
        u0, u1, d = 5.98, 8.32, .98; y = g((u0 + u1) / 2, .6)
        for i in range(4): cart(u0 + .62 + i * .40, .52, y, 0)
        for v in (.45, .95): tube("METAL", W_S.p(u0, y + v, d), W_S.p(u1, y + v, d), .024, .024, 5, CHROME)
        for u in (u0, (u0 + u1) / 2, u1): tube("METAL", W_S.p(u, y - .05, d), W_S.p(u, y + 1.02, d), .03, .03, 6, CHROME, True)
        tube("METAL", W_S.p(u1, y + .95, .03), W_S.p(u1, y + .95, d), .024, .024, 5, CHROME); tube("METAL", W_S.p(u0, y - .05, d), W_S.p(u0, y + 1.5, d), .03, .03, 6, CHROME)
        S("CARTS", W_S.r(u0, u0 + .62, y + 1.24, y + 1.50, d + .035)); W_S.b("PAINT", u0 - .01, u0 + .63, y + 1.23, y + 1.51, d + .01, d + .031, BLACK, bottom=True)
        solid(W_S, u0, u1, y, y + 1.05, .05, d + .03, "CORRAL")
        spots = [(W_S, u, 2.75) for u in (1.9, 3.3, 4.7, 6.1)] + [(W_W, W_W.L - t, 1.72) for t in (1.5, 2.9, 4.3)]
        for w, u, dd in spots:                          # steel bollards guarding both porch openings
            y = g(u, dd, w); a = w.p(u, y - .05, dd); tube("PAINT", a, a + UP * 1.0, .085, .085, 8, STEEL); tube("PAINT", a + UP * 1.0, a + UP * 1.06, .085, .03, 8, STEEL, True)
            tube("PAINT", a + UP * .78, a + UP * .92, .089, .089, 8, SAFETY); mark("BOLLARD", (a[0], y, a[2]), None, (.18, 1.05, .18))
    for u in (13.4, 14.5, 27.0):                        # bike staples by the kerb, as in the block photograph
        y = g(u, 2.95); P = [W_S.p(u, y + h, 2.95 + e) for e, h in ((-.36, -.05), (-.36, .70), (-.24, .82), (.24, .82), (.36, .70), (.36, -.05))]
        for a, b in zip(P, P[1:]): tube("METAL", a, b, .026, .026, 5, GREYST)
        mark("PROP", W_S.p(u, y + .41, 2.95), np.c_[W_S.u, UP, W_S.n], (.08, .84, .80))
    u, d = 8.9, 2.9; y = g(u, d); tube("METAL", W_S.p(u, y, d), W_S.p(u, y + .86, d), .27, .30, 9, BLACK); tube("METAL", W_S.p(u, y + .86, d), W_S.p(u, y + .98, d), .33, .20, 9, BLACK, True); mark("PROP", W_S.p(u, y + .5, d), None, (.62, 1.0, .62))


def colliders():
    lo = Y_SKIRT; u2, d2 = S_C[0] + S_OPEN / 2, DW(W_C[0] - W_OPEN / 2); a, b = S_C[0] - S_OPEN / 2, DW(W_C[0] + W_OPEN / 2)
    solid(W_S, 0, a, lo, Y_HEAD, -b, 0)                                                            # corner pier
    solid(W_S, 0, u2, Y_HEAD, Y_TOP, -.40, .05); solid(W_S, u2, LM, lo, Y_TOP, -.40, .05); solid(W_S, LM, W_S.L, lo, Y_ATOP, -.40, .05)
    solid(W_W, W_W.L - d2, W_W.L, Y_HEAD, Y_TOP, -.40, .05); solid(W_W, 0, W_W.L - d2, lo, Y_TOP, -.40, .05)
    solid(W_N, 0, W_N.L, lo, Y_TOP, -.40, .10); solid(W_E2, 0, W_E2.L, lo, Y_TOP, -.40, .05); solid(W_EA, 0, W_EA.L, lo, Y_ATOP, -.40, .05)
    solid(W_A1, 0, W_A1.L, Y_AROOF - .3, Y_TOP, -.35, .05); solid(W_A2, 0, W_A2.L, Y_AROOF - .3, Y_TOP, -.35, .05)
    w = Wall(W_S.xz(.45, -PORCH_D), W_S.xz(PORCH_U, -PORCH_D)); g = (w.L - .84) / 4; c = w.L / 2                     # the sliding doors stand open
    solid(w, 0, c - g * .75, F - .2, Y_HEAD, -.15, .05); solid(w, c + g * .75, w.L, F - .2, Y_HEAD, -.15, .05); solid(w, c - g * .75, c + g * .75, F + 2.45, Y_HEAD, -.15, .05)
    w = Wall(W_S.xz(PORCH_U, -PORCH_D), W_S.xz(PORCH_U, 0)); solid(w, 0, w.L, F - .3, Y_HEAD, -.15, .05)
    w = Wall(W_S.xz(.25, -17.0), W_S.xz(W_S.L - .3, -17.0)); solid(w, 0, w.L, F - .2, Y_CEIL, -.2, .0)
    w = Wall(W_S.xz(5.9, -16.6), W_S.xz(5.9, -7.2)); solid(w, 0, w.L, F, Y_CEIL, -.95, -.05)
    R = np.c_[W_S.u, UP, W_S.n]; slab = lambda u0, u1, d0, d1, top, t=.30: mark("FLOOR", W_S.p((u0 + u1) / 2, top - t / 2, -(d0 + d1) / 2), R, (u1 - u0, t, d1 - d0))
    slab(PORCH_U, W_S.L - .3, .1, PORCH_D, F); slab(.1, W_S.L - .3, PORCH_D, 17.2, F); slab(3.0, PORCH_U, 3.0, PORCH_D, F)
    slab(0, LM, 0, DA, Y_ROOF); slab(0, W_S.L, DA, W_E.L, Y_ROOF); slab(LM, W_S.L, 0, DA, Y_AROOF); slab(.1, W_S.L - .3, 5.95, 17.0, Y_CEIL + .5, .35)
    # porch: a tilted slab behind each opening, four short strips up the diagonal between them, and a level one behind the pier
    def tilted(c, run, across, length, width):
        """FLOOR slab through plan point c (u, d), climbing along run as the paving does."""
        at = lambda k: (lambda u, d: W_S.p(u, porch_h(*W_S.xz(u, -d)), -d))(c[0] + run[0] * k, c[1] + run[1] * k); A, B = at(-length / 2 + .01), at(length / 2 - .01); t = unit(B - A)
        s = unit(W_S.u * across[0] - W_S.n * across[1]); up = np.cross(s, t); s, up = (s, up) if up[1] > 0 else (-s, -up); mark("FLOOR", (A + B) / 2 - up * .15, np.c_[s, up, np.cross(s, up)], (width, .30, length))
    k = math.sqrt(.5); tilted(((3.0 + PORCH_U) / 2, 1.5), (0, 1), (1, 0), 3.0, PORCH_U - 3.0); tilted((1.5, (3.0 + PORCH_D) / 2), (1, 0), (0, 1), 3.0, PORCH_D - 3.0)
    L = 3 * k; n = 4
    for i in range(n): m = L * (i + .5) / n; tilted((1.5 + m * k, 1.5 + m * k), (k, k), (k, -k), L / n, 2 * L * (1 - i / n))
    slab(0, 3.0, 0, 3.0, min(porch_h(*W_S.xz(u, -d)) for u, d in ((1.7, 1.2), (.1, 2.9), (2.9, .1))))


def build():
    build_fronts(); build_sides(); build_porch(); build_signs(); build_store(); build_roof(); build_site(); colliders(); clean(); return check_geometry()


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


COW = [(.30, .12), (.42, .04), (.60, .06), (.70, .15), (.92, .10), (.98, .22), (.80, .34), (.76, .54), (.66, .76), (.60, .92), (.42, .97), (.30, .88), (.28, .70), (.22, .48), (.20, .32), (.04, .28), (.02, .14), (.18, .12)]


def cow(s, x, y, w, h, white=(238, 236, 228), em=0.0):
    """The Belmont Dairy cow: a black and white Holstein head."""
    P = lambda pts: fill((s.ht, s.w), [[(x + a * w, y + b * h) for a, b in pts]]); head = P(COW); s.paint(head, (26, 26, 28), em * .3)
    for pts in ([(.33, .12), (.43, .07), (.50, .10), (.52, .34), (.50, .58), (.60, .70), (.62, .80), (.58, .90), (.43, .94), (.32, .86), (.31, .70), (.36, .56), (.40, .36)], [(.24, .30), (.33, .24), (.34, .38), (.28, .46)], [(.72, .20), (.90, .14), (.94, .20), (.79, .29)], [(.06, .17), (.18, .16), (.20, .24), (.08, .25)], [(.66, .44), (.73, .40), (.70, .58), (.63, .66)]): s.paint(P(pts), white, em)
    s.paint(P([(.34, .76), (.58, .74), (.60, .88), (.43, .93), (.33, .86)]), (196, 170, 160), em)
    for a in (.39, .53): s.paint(s.disc(x + a * w, y + .83 * h, .028 * w, .022 * h), (40, 30, 30))
    for a in (.34, .66): s.paint(s.disc(x + a * w, y + .40 * h, .035 * w, .030 * h), (238, 236, 228), em); s.paint(s.disc(x + a * w, y + .405 * h, .024 * w, .022 * h), (14, 12, 12))


def h_tile(s, x, y, w, h, em=.9):
    """H Mart's mark: white brush-italic H on a red tile."""
    s.paint(s.rrect(x, y, w, h, w * .10), (206, 26, 40), em)
    P = lambda *q: [(x + a * w, y + b * h) for a, b in q]
    s.paint(fill((s.ht, s.w), [P((.30, .15), (.45, .15), (.40, .42), (.58, .40), (.66, .15), (.81, .15), (.71, .62), (.72, .74), (.80, .72), (.76, .84), (.62, .87), (.54, .78), (.56, .54), (.37, .56), (.30, .86), (.15, .86), (.25, .42), (.27, .28), (.20, .30), (.23, .18))]), (252, 250, 246), em)


# ------------------------------------------------------------------------------------------------ signage sheet
def tex_signage():
    s = Sheet(SREG); terra = (178, 92, 60)
    s.use("HTILE", (206, 26, 40), .8); h_tile(s, 0, 0, s.w, s.ht, .9)
    s.use("COW", (26, 26, 28)); cow(s, 0, 0, s.w, s.ht, em=.25)
    s.use("ASIAN", terra, .05); m = s.text("script", "Asian", 50, 26, 540, 204); halo = np.clip(blur(np.pad(m, 40), 14)[40:-40, 40:-40] * 1.1, 0, 1); s.M[:] += halo[..., None] * np.array([.75, .05, .08]); s.A[:] = np.clip(s.A + halo[..., None] * np.array([.20, .0, .02]), 0, 1)
    s.paint(m, (255, 54, 66), 1.0, .9); s.paint(np.clip(blur(m, 3.0) * 2.4 - 1.5, 0, 1) * m, (255, 120, 116), 1.0)
    s.use("GROCERY", terra, .10); s.paint(s.text("sans", "GROCERY", 40, 36, 688, 120, .02, False), (250, 248, 242), .95, .9)
    # --- yellow banner: Belmont DAIRY reading upwards, the cow at the foot
    s.use("BANNER", (238, 172, 44)); W, H = s.w, s.ht; s.grain(.10, 3); s.rect(0, 0, W, 14, (196, 136, 30)); s.rect(0, H - 14, W, 14, (196, 136, 30))
    s.paint(s.text("narrow", "Belmont", 34, 40, 128, 560, .01, False, True), (26, 24, 24)); s.paint(s.text("sans", "DAIRY", 186, 40, 72, 430, .10, False, True), (26, 24, 24)); cow(s, 40, 622, 240, 236)
    s.use("LOGO", (244, 246, 246), .35); h_tile(s, 136, 26, 176, 176, .7); s.paint(s.text("heavy", "MART", 40, 222, 368, 120, .0, False), (30, 44, 104), .4)
    for reg, t in (("DELIKITCHEN", "DELI KITCHEN"), ("BESTQUALITY", "BEST QUALITY")):
        s.use(reg, (150, 92, 48), .30); gr = noise(s.ht, s.w, 6, 12, 1.0, .5, seed=21); s.A[:] *= (.72 + .5 * gr)[..., None]; s.M[:] *= (.72 + .5 * gr)[..., None]; s.rect(0, 70, s.w, 3, (80, 46, 24), .1)
        m = s.text("narrow", t, 110, 16, 1060, 112, .03, False); s.paint(np.roll(np.roll(m, 5, 0), 5, 1), (70, 38, 20), .1); s.paint(m, (248, 206, 52), 1.0, .9)
    # --- K-TOWN fascia with its two menu screens
    s.use("KTOWN", (66, 64, 62), .16); m = s.text("narrow", "K-TOWN", 210, 30, 560, 128, .16, False); s.paint(np.roll(m, 4, 0), (30, 28, 26)); s.paint(m, (240, 178, 52), .9, .9); s.paint(s.disc(140, 104, 46, 44) * (np.mgrid[0:s.ht, 0:s.w][0] > 100), (240, 206, 130), .8); s.line(126, 96, 148, 40, 5, (240, 206, 130), .8); s.line(138, 96, 164, 44, 5, (240, 206, 130), .8)
    s.rect(70, 186, 440, 244, (12, 12, 14)); s.rect(80, 196, 420, 224, (38, 156, 206), .9); s.ball(230, 320, 62, 54, (246, 246, 240), .8, 0); s.ball(230, 312, 34, 26, (226, 186, 110), .8, 0); s.ball(386, 306, 86, 86, (240, 206, 40), .9, 0); s.ball(386, 306, 70, 70, (248, 248, 244), .9, 0)
    s.rect(520, 186, 440, 244, (12, 12, 14)); s.rect(530, 196, 420, 224, (232, 226, 216), .85)
    for i, (t, c, p) in enumerate((("VEGGIE", (70, 170, 70), "9.00"), ("BEEF", (214, 50, 40), "12.00"), ("TOFU", (50, 150, 200), "11.00"))):
        x, y = 536 + 212 * (i % 2), 202 + 110 * (i // 2); s.ball(x + 48, y + 54, 46, 44, (244, 244, 240), .8, 0); [s.ball(x + 48 + 24 * math.cos(a), y + 54 + 22 * math.sin(a), 15, 14, c2, .8, 0) for a, c2 in zip((0, 1.3, 2.5, 3.8, 5.0), ((214, 60, 40), (80, 150, 60), (240, 150, 50), (236, 226, 200), (110, 70, 40)))]
        s.rect(x + 100, y + 22, 100, 76, (34, 32, 34), .4); s.paint(s.text("narrow", t, x + 106, y + 40, 88, 20), c, 1.0); s.paint(s.text("narrow", "BIBIMBAP", x + 106, y + 66, 88, 20), (250, 250, 248), 1.0); s.paint(s.text("ital", p, x + 116, y + 2, 76, 22), (90, 86, 84), .6)
    s.rect(748, 312, 196, 98, (34, 32, 34), .4); [s.paint(s.text("narrow", t, 758, 320 + 22 * i, 176, 15), (246, 244, 240), .9) for i, t in enumerate(("WHITE RICE", "BROWN RICE", "HOT PEPPER SAUCE", "SOY SAUCE"))]
    for reg, t, bg, fg in (("HD_PRODUCE", "FRESH PRODUCE", (40, 112, 58), (252, 250, 240)), ("HD_BAKERY", "BAKERY", (128, 74, 40), (252, 226, 170)), ("HD_SEAFOOD", "FRESH SEAFOOD", (24, 66, 132), (240, 248, 252)), ("HD_BEER", "BEER & WINE", (58, 44, 42), (246, 206, 90))):
        s.use(reg, bg, .55); s.rect(0, 0, s.w, 6, fg, .5); s.rect(0, s.ht - 6, s.w, 6, fg, .5); s.paint(s.text("sans", t, 40, 28, s.w - 80, 72, .03), fg, .95, .9)
    s.use("AUTODOOR", (232, 236, 236), .15); s.paint(s.disc(96, 96, 90), (30, 90, 170), .2); s.paint(s.disc(96, 96, 80), (244, 246, 246), .2); s.paint(s.text("sans", "AUTOMATIC", 30, 62, 132, 26), (30, 90, 170), .2); s.paint(s.text("sans", "DOOR", 46, 100, 100, 32), (30, 90, 170), .2)
    s.use("HOURS", (248, 248, 246), .25); h_tile(s, 88, 18, 80, 80, .4); s.paint(s.text("heavy", "MART", 50, 106, 156, 34), (30, 44, 104), .2); s.paint(s.text("sans", "STORE HOURS", 40, 164, 176, 24), (30, 30, 34)); s.paint(s.text("sans", "OPEN DAILY", 40, 204, 176, 28), (206, 26, 40), .3); s.paint(s.text("sans", "3301 SE BELMONT", 34, 262, 188, 20), (30, 30, 34))
    s.use("POSTER0", (244, 240, 230)); s.rect(16, 16, 224, 60, (206, 26, 40)); s.paint(s.text("heavy", "WEEKLY SALE", 26, 30, 204, 34), (252, 250, 246)); [s.ball(52 + 76 * (i % 3), 128 + 80 * (i // 3), 30, 29, c, 0) for i, c in enumerate(((232, 128, 30), (206, 40, 40), (120, 170, 50), (236, 200, 60), (150, 60, 120), (232, 226, 200)))]; [s.rect(34 + 76 * (i % 3), 160 + 80 * (i // 3), 38, 10, (40, 40, 44)) for i in range(6)]
    s.use("POSTER1", (236, 176, 48)); cow(s, 54, 20, 148, 140); s.paint(s.text("narrow", "BELMONT DAIRY", 20, 180, 216, 40), (30, 26, 24)); s.paint(s.text("sans", "LOFT APARTMENTS", 24, 236, 208, 22), (30, 26, 24)); s.rect(24, 276, 208, 3, (30, 26, 24))
    s.use("WELCOME", (34, 36, 40), .1); h_tile(s, 40, 22, 116, 116, .95); s.paint(s.text("heavy", "MART", 176, 42, 290, 76), (246, 246, 244), .95); s.rect(500, 26, 4, 108, (200, 200, 200), .5); s.paint(s.text("sans", "ASIAN GROCERY", 536, 48, 512, 64), (246, 246, 244), .8)
    s.use("CARTS", (244, 200, 40)); s.paint(s.text("sans", "CART RETURN", 20, 54, 344, 52), (26, 26, 28))
    s.use("NUMBER", (40, 42, 46)); s.paint(s.text("sans", "3301", 30, 26, 260, 108), (236, 238, 240), .3)
    s.use("LANE", (22, 138, 70), .9); s.paint(s.text("sans", "OPEN", 40, 36, 300, 88), (252, 252, 250), 1.0); s.use("EXIT", (236, 240, 238), .8); s.paint(s.text("sans", "EXIT", 16, 14, 160, 68), (22, 150, 70), 1.0)
    s.use("VENT", (150, 154, 156)); [(s.rect(10, y, 300, 9, (196, 200, 202), 0, .9), s.rect(10, y + 9, 300, 11, (54, 56, 60), 0, .1)) for y in range(12, 300, 22)]
    for n, i in SWATCH.items():
        c = {"white": (250, 250, 246), "warm": (255, 226, 176), "red": (236, 28, 40), "green": (26, 178, 84), "blue": (42, 70, 190), "violet": (132, 112, 255), "yellow": (250, 204, 50), "black": (14, 14, 16), "ice": (200, 232, 255), "amber": (255, 170, 70)}[n]
        s.a[SW_Y:SW_Y + 64, i * 64:i * 64 + 64] = np.array(c) / 255; s.e[SW_Y:SW_Y + 64, i * 64:i * 64 + 64] = np.array(c) / 255 * {"black": 0, "blue": .55}.get(n, 1.0)
    return np.clip(s.a, .004, 1), normal_from(s.h, 2.5), np.dstack([np.ones((N, N)), s.r, np.zeros((N, N))]), np.clip(s.e, 0, 1)


# ------------------------------------------------------------------------------------------------ interior sheet
LABELS = [(206, 40, 38), (240, 190, 40), (40, 130, 60), (240, 236, 224), (30, 84, 160), (236, 120, 36), (130, 190, 60), (170, 40, 90), (70, 50, 40), (250, 220, 120), (60, 160, 170)]


def shelves(s, g, rows, kinds, em=.62):
    """Lit grocery shelving: white uprights, black shelf edges with price tags, goods in straight facings."""
    W, H = s.w, s.ht; s.rect(0, 0, W, H, (190, 186, 176), .25); rh = H / rows
    for r in range(rows):
        y1 = (r + 1) * rh - 17; s.rect(0, r * rh, W, 20, (110, 106, 100), .12); x = 4
        while x < W - 12:
            k = kinds[int(g.integers(len(kinds)))]; c = np.array(LABELS[int(g.integers(len(LABELS)))]); c2 = np.array(LABELS[int(g.integers(len(LABELS)))]); n = int(g.integers(3, 7)); w, h = {"can": (22, 30), "bottle": (15, 62), "bag": (40, 60), "box": (26, 54), "cup": (26, 28)}[k]; h = min(h, rh - 26)
            for i in range(n):
                if x + w > W - 4: break
                for st in range(2 if k in ("can", "cup") and rh > 70 else 1):
                    b = y1 - st * (h + 2); s.rect(x, b - h, w - 1, h, c, em, .8); s.rect(x, b - h, 2, h, c * .55, em, .6); s.rect(x + w - 4, b - h, 3, h, c * .6, em, .6)
                    if k == "bottle": s.rect(x, b - h, w, h * .30, (110, 106, 100), .15, .2); s.rect(x + w * .3, b - h, w * .4, h * .32, c * .8, em, .7); s.rect(x + w * .25, b - h - 2, w * .5, 6, c2, em)
                    s.rect(x + 3, b - h * .62, w - 7, h * .34, c2 if k != "bottle" else (244, 240, 228), em, .85); s.rect(x + 5, b - h * .50, w - 11, 3, c * .5, em * .6)
                    if k in ("can", "cup"): s.rect(x, b - h, w - 1, 3, (206, 208, 210), em)
                x += w
            x += int(g.integers(2, 7))
        s.rect(0, y1, W, 17, (34, 32, 34), .12, 1.0)
        for x in range(12, W, 58): s.rect(x + g.integers(0, 12), y1 + 3, 30, 11, (238, 240, 226) if g.random() > .4 else (214, 226, 60), .6)
    for x in range(0, W, 256): s.rect(x, 0, 5, H, (210, 208, 202), .3)


def loft(s, g, v):
    W, H = s.w, s.ht; wall = ((214, 200, 178), (198, 206, 204))[v]; yy = np.mgrid[0:H, 0:W][0] / H; s.rect(0, 0, W, H, wall, .40); s.A[:] *= (1.06 - .22 * yy)[..., None]; s.rect(0, H - 14, W, 14, (238, 234, 226), .35)
    if v == 0:                                          # kitchen wall: cabinets, pendant lights, a fridge
        s.rect(20, 60, 210, 62, (120, 82, 52), .30); [s.rect(20 + 52 * i, 60, 2, 62, (60, 40, 28), .1) for i in range(5)]; s.rect(20, 122, 210, 46, (226, 226, 220), .5); s.rect(20, 168, 230, 8, (70, 70, 74), .2); s.rect(20, 176, 230, 98, (136, 94, 60), .28); s.rect(250, 66, 62, 208, (186, 190, 194), .32); s.line(262, 120, 262, 210, 3, (90, 92, 96))
        for x in (84, 168): s.line(x, 0, x, 30, 2, (40, 40, 40)); s.ball(x, 40, 15, 13, (255, 222, 160), 1.0, 0, .9)
        s.rect(352, 70, 120, 92, (60, 56, 54)); s.rect(358, 76, 108, 80, (206, 120, 70), .5); s.ball(412, 120, 30, 30, (240, 206, 120), .6, 0, .9); s.rect(346, 214, 140, 46, (74, 92, 112), .25); s.rect(340, 188, 152, 34, (86, 106, 128), .28)
    else:                                               # living room: bookcase, floor lamp, sofa, plant
        s.rect(24, 40, 132, 234, (96, 66, 44), .2)
        for r in range(5):
            s.rect(30, 46 + r * 45, 120, 38, (52, 38, 28), .12); x = 32
            while x < 140: w = int(g.integers(5, 12)); h = int(g.integers(20, 36)); s.rect(x, 84 + r * 45 - h, w, h, LABELS[int(g.integers(len(LABELS)))], .35); x += w + 1
        s.line(212, 96, 212, 272, 4, (50, 46, 44)); s.paint(fill((H, W), [[(190, 58), (234, 58), (246, 104), (178, 104)]]), (255, 226, 172), 1.0); s.rect(252, 194, 176, 44, (150, 76, 52), .28); s.rect(244, 220, 192, 42, (170, 88, 60), .28); s.rect(290, 60, 110, 84, (40, 38, 38)); s.rect(296, 66, 98, 72, (90, 130, 150), .45); s.rect(296, 104, 98, 34, (60, 96, 70), .4)
        for i in range(26): a = g.uniform(-2.9, -.25); r = g.uniform(30, 78); s.line(470, 222, 470 + r * math.cos(a) * .55, 222 + r * math.sin(a) * 1.5, 6, (50 + int(g.integers(40)), 110, 58), .3)
        s.rect(450, 222, 42, 50, (206, 200, 190), .3)


def tex_interior():
    s = Sheet(IREG); g = np.random.default_rng(3301); rows = SHEETS["HM_Interior"][1]; met = np.zeros((N, N))
    for k, (h, hm, wm, _) in IBANDS.items():
        r = slice(*rows[k]); fine, mid = noise(h, N, hm, wm, .3, 6, seed=41 + h), noise(h, N, hm, wm, 1.3, .2, seed=42 + h); y, x = np.mgrid[0:h, 0:N]
        if k == "FLOOR": a = np.array([.60, .575, .54]) * (.84 + .26 * mid + .10 * fine)[..., None]; j = (x % 512 < 2) | (y % 256 < 2); a[j] *= .62; e, ro = .26, .22
        elif k == "CEIL": a = np.array([.34, .325, .30]) * (.8 + .3 * mid)[..., None]; rib = (y % 32 < 5); a[rib] *= .5; a[(x % 341) < 9] *= .55; e, ro = .30, .9                            # open deck, joists and conduit
        elif k == "GREY": a = np.array([.215, .205, .195]) * (.94 + .12 * mid)[..., None]; e, ro = .34, .8
        elif k == "PLASTER": a = np.array([.80, .765, .70]) * (.96 + .08 * mid)[..., None]; e, ro = .42, .85
        else: gr = noise(h, N, hm * 14, wm * .6, 1.0, .5, seed=44); a = np.array([.64, .40, .215]) * (.72 + .5 * gr)[..., None]; a[(x % 683) < 3] *= .5; e, ro = .34, .6
        s.a[r] = a; s.e[r] = a * e; s.r[r] = ro; s.h[r] = .5 + .2 * (fine - .5)
    s.use("CANS"); shelves(s, g, 4, ("can", "can", "cup", "box", "bag")); s.use("DRINKS"); shelves(s, g, 4, ("bottle", "bottle", "box", "bag"))
    s.use("FREEZER", (22, 24, 28)); W, H = s.w, s.ht     # glass freezer doors, cold white light inside
    for i in range(8):
        x0 = i * 128; s.rect(x0 + 6, 20, 116, H - 50, (206, 224, 232), .75)
        for r in range(5):
            b = 74 + r * 52; x = x0 + 10
            while x < x0 + 112: w = int(g.integers(16, 28)); h = int(g.integers(26, 42)); s.rect(x, b - h, min(w, x0 + 118 - x), h, LABELS[int(g.integers(len(LABELS)))], .7); s.rect(x + 3, b - h * .6, max(2, min(w, x0 + 118 - x) - 6), h * .3, (246, 246, 242), .7); x += w + 2
            s.rect(x0 + 6, b, 116, 5, (236, 240, 242), .8)
        s.rect(x0, 0, 7, H, (18, 18, 20)); s.rect(x0 + 112, 120, 6, 90, (40, 40, 44)); s.line(x0 + 20, 40, x0 + 60, H - 60, 5, (240, 248, 252), .8)
    s.rect(0, H - 30, W, 30, (24, 24, 26)); s.rect(0, 0, W, 14, (24, 24, 26))
    s.use("DELI", (20, 22, 24)); W, H = s.w, s.ht         # open deli case: green liners, clear tubs of banchan
    for r in range(4):
        y = 30 + r * 66; s.rect(0, y - 12, W, 8, (250, 252, 246), 1.0); s.rect(0, y - 4, W, 46, (26, 74, 62), .35)
        for i in range(21): x = 24 + i * 48 + g.uniform(-4, 4); c = [(214, 70, 34), (226, 146, 50), (120, 150, 60), (236, 226, 200), (170, 50, 40), (150, 100, 50)][int(g.integers(6))]; s.ball(x, y + 22, 21, 13, (234, 236, 232), .6, .1, .8); s.ball(x, y + 20, 17, 9, c, .75, .25, .6)
        s.rect(0, y + 40, W, 12, (30, 30, 32), .1); [s.rect(x, y + 42, 26, 8, (244, 244, 236), .6) for x in range(20, W, 70)]
    s.rect(0, H - 34, W, 34, (20, 20, 22))
    s.use("BAKERY", (250, 236, 208), .55); W, H = s.w, s.ht
    for r in range(3):
        y = 70 * (r + 1); s.rect(0, y - 68, W, 6, (255, 240, 204), 1.0)
        for i in range(17): x = 24 + i * 45; c = [(196, 120, 50), (226, 168, 84), (150, 84, 38), (240, 214, 160), (206, 90, 80), (110, 60, 34)][(i // 3 + r * 2) % 6]; s.ball(x, y - 18, 20, 13 + 5 * (i // 3 % 2), c, .7, .3, .5); s.line(x - 8, y - 25, x + 6, y - 16, 2, np.array(c) * 1.15, .6)
        s.rect(0, y - 4, W, 9, (126, 80, 46), .3); [s.rect(x, y - 3, 30, 7, (250, 250, 244), .6) for x in range(30, W, 135)]
    s.use("SEAFOOD"); W, H = s.w, s.ht; yy, xx = np.mgrid[0:H, 0:W]; t = g.random((8, 24))[yy // 28, xx // 32]; s.A[:] = np.array([.10, .20, .46]) * (.75 + .5 * t)[..., None]; s.A[(yy % 28 < 2) | (xx % 32 < 2)] = (.45, .50, .58); s.M[:] = s.A * .45    # blue tile, lobster tank, fish on ice
    s.rect(30, 30, 300, 110, (30, 32, 36)); s.rect(38, 38, 284, 94, (70, 168, 214), .9); [s.line(60 + 30 * i, 128 - g.uniform(0, 20), 74 + 30 * i, 112 - g.uniform(0, 26), 9, (150, 70, 36), .5) for i in range(8)]; s.rect(0, 150, W, 74, (226, 238, 244), .8)
    for i in range(22): x = 20 + i * 34; y = 172 + 26 * (i % 2); c = [(170, 184, 196), (226, 110, 84), (196, 150, 130), (120, 140, 156)][int(g.integers(4))]; s.ball(x, y, 24, 8, c, .7, .3, .6); s.ball(x + 24, y, 7, 7, np.array(c) * .8, .6, 0)
    s.use("KITCHEN", (196, 200, 200), .40); W, H = s.w, s.ht; [s.rect(0, y, W, 2, (160, 164, 164), .3) for y in range(0, 120, 20)]; s.rect(0, 0, W, 16, (252, 250, 240), .95); s.rect(20, 26, 190, 40, (176, 180, 184), .5); s.rect(240, 30, 250, 6, (150, 152, 156), .3); s.rect(0, 140, W, 84, (150, 154, 158), .30); s.rect(0, 136, W, 7, (222, 224, 226), .5)
    for i in range(12): x = 246 + i * 20; h = 12 + (i * 7) % 16; s.rect(x, 30 - h + 2, 16, h - 2, [(232, 232, 228), (200, 70, 50), (150, 120, 90)][i % 3], .5)
    for x, c in ((40, (60, 62, 66)), (110, (60, 62, 66)), (190, (196, 198, 202)), (300, (206, 90, 50)), (380, (70, 72, 76))): s.rect(x, 104, 50, 32, c, .35)
    for x in (150, 430): s.ball(x, 84, 13, 15, (206, 156, 124), .5, 0, .7); s.rect(x - 20, 98, 40, 44, (244, 244, 242), .5); s.rect(x - 14, 62, 28, 12, (36, 36, 40), .1)
    for v in (0, 1): s.use(f"LOFT{v}"); loft(s, g, v)
    cols = [((232, 124, 24), 15), ((196, 30, 34), 14), ((120, 176, 48), 14), ((240, 206, 62), 13), ((206, 214, 150), 20), ((40, 124, 46), 17), ((196, 130, 70), 16), ((108, 44, 110), 12)]     # oranges, apples, limes, lemons, napa, greens, pears, plums
    for i, (c, r) in enumerate(cols):
        s.use(f"PROD{i}", np.array(c) * .30, .2); W, H = s.w, s.ht
        for row in range(int(H / (r * 1.25)) + 2):
            for q in range(int(W / (r * 1.8)) + 2): x, y = (q + .5 * (row % 2)) * r * 1.8 + g.uniform(-2, 2), row * r * 1.25 + g.uniform(-2, 2); s.ball(x, y, r * g.uniform(.95, 1.1), r * (1.3 if i in (4, 6) else 1), np.array(c) * g.uniform(.82, 1.12), .55, .30 if i not in (4, 5) else .05)
        if i in (4, 5): [s.line(x := g.uniform(0, W), y := g.uniform(0, H), x + g.uniform(-16, 16), y + g.uniform(-16, 16), 3, np.array(c) * g.uniform(.6, 1.3), .45) for _ in range(140)]
        for x in (W // 3, 2 * W // 3): s.rect(x - 15, 4, 30, 20, (248, 246, 232), .6)
    for i, c in enumerate(((206, 60, 110), (240, 190, 50), (236, 232, 222), (170, 50, 60))):
        s.use(f"FLOWER{i}", (46, 84, 40), .05); W, H = s.w, s.ht
        for _ in range(330): x, y = g.uniform(0, W), g.uniform(0, H); k = g.uniform(.7, 1.15); s.ball(x, y, 9, 9, np.array(c) * k, .12, .1, .5); s.ball(x, y, 3, 3, np.array((236, 190, 70)) * k, .12, 0)
    s.use("CHECKOUT", (52, 54, 58), .12); s.rect(0, 0, 512, 22, (30, 30, 32), .1); s.rect(0, 22, 512, 7, (206, 32, 44), .6); s.rect(20, 50, 220, 92, (206, 32, 44), .30); h_tile(s, 42, 60, 70, 70, .6); s.paint(s.text("heavy", "MART", 122, 78, 104, 32), (250, 250, 246), .6); [s.rect(270 + 30 * i, 44 + 50 * r, 27, 44, LABELS[(i * 3 + r) % len(LABELS)], .5) for i in range(8) for r in range(2)]
    s.use("WATER", (120, 180, 214), .05); [(s.ball(8 + 16 * i, 20 + 40 * r, 8, 20, (150, 206, 236), .08, .5, .6), s.rect(3 + 16 * i, 14 + 40 * r, 11, 12, (40, 96, 180), .06), s.rect(4 + 16 * i, 40 * r, 8, 5, (246, 248, 250), .08)) for i in range(32) for r in range(4)]; [s.rect(128 * i, 0, 3, 160, (220, 236, 246), .1) for i in range(5)]
    s.use("RICE", (190, 170, 140), .2)
    for r in range(4):
        for i in range(12): x = i * 86 - 40 * (r % 2); c = [(238, 234, 220), (232, 212, 168), (206, 60, 50), (244, 244, 240)][(i + r) % 4]; s.rect(x, r * 40, 84, 38, c, .5, .8); s.rect(x + 20, r * 40 + 9, 44, 20, [(206, 32, 44), (40, 110, 60), (246, 240, 226), (30, 70, 150)][(i + r) % 4], .5); s.rect(x, r * 40 + 36, 84, 3, (110, 96, 78), .1)
    return np.clip(s.a, .004, 1), normal_from(s.h, 1.6), np.dstack([np.ones((N, N)), s.r, met]), np.clip(s.e, 0, 1)


# ------------------------------------------------------------------------------------------------ brick, trim and ground sheets
def ramp(t, *cols):
    """Blend through sRGB byte colours with t in 0..1."""
    C = np.array(cols, float) / 255; t = np.clip(t, 0, 1) * (len(C) - 1); i = np.minimum(t.astype(int), len(C) - 2); f = (t - i)[..., None]; return C[i] * (1 - f) + C[i + 1] * f


BRICK_TONES = ((138, 80, 52), (172, 104, 66), (192, 124, 80), (202, 138, 92), (214, 156, 110))


def tex_brick():
    """72 courses of orange-buff Norman brick, 16 to the row, with the odd dark flashed brick and raked tan joints."""
    g = np.random.default_rng(1929); R, C = 72, 16; y, x = np.mgrid[0:N, 0:N] + .5; r = (y / N * R).astype(int); xs = (x / N * C + (r % 2) * .5) % C; c = xs.astype(int); fx, fy = xs - c, y / N * R - r
    ex, ey = np.minimum(fx, 1 - fx) * N / C, np.minimum(fy, 1 - fy) * N / R; e = np.minimum(ex - 1.6, ey - 1.9); j = np.clip(1 - e, 0, 1); r1, r2 = g.random((R, C))[r, c], g.random((R, C))[r, c]
    fine, mid, drag = noise(N, N, 4.8, 4.8, .3, 30, seed=1), noise(N, N, 4.8, 4.8, 1.2, .3, seed=2), noise(N, N, 4.8 * 6, 4.8, .6, 6, seed=3)
    a = ramp(.12 + .74 * r1 + .40 * (mid - .5), *BRICK_TONES) * (.84 + .20 * fine + .12 * drag)[..., None]; a[r2 > .94] *= np.array([.66, .60, .60]); a[r2 < .03] *= 1.12
    a = a * (1 - j[..., None]) + np.array([.52, .45, .375]) * (.82 + .30 * fine)[..., None] * j[..., None]; a *= (.95 + .10 * mid)[..., None]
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
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 300 + 13 * s + ord(k[0])); fine, mid = n(.25, 30, s=1), n(1.3, .3, s=2); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N))
    if k == "CONC":                                     # 1.5 m flags with tooled joints, gum and stains
        g = np.maximum(np.clip(1 - (np.minimum(x % 512, 512 - x % 512) - 2) / 2, 0, 1), np.clip(1 - (np.minimum(y % (h / 2), h / 2 - y % (h / 2)) - 1.5) / 1.5, 0, 1)); a = .62 + .10 * (mid - .5) + .14 * (fine - .5); a = np.where(n(.0, 6, 13, 3) > .96, a * .8, a) * (1 - .45 * g); return np.dstack([a, a * .985, a * .95]), .4 * fine + .3 * mid - .9 * g, .90 - .06 * mid, 0
    if k == "ROOF":                                     # pale grey single-ply membrane: welded laps, ponding marks, soot round the fans
        d = np.clip((n(1.3, .15, 4, 3) - .55) * 3.0, 0, 1); lap = np.clip(1 - np.abs(x % 409.6 - 204) / 2.5, 0, 1); streak = np.clip((noise(h, N, hm * .4, wm * 4, 1.2, .4, 8, 77) - .68) * 4, 0, 1); a = .73 - .07 * d * (.6 + .6 * fine) - .10 * lap - .06 * streak + .04 * (fine - .5); return np.dstack([a * .985, a, a * 1.005]), .2 * fine + .5 * lap - .2 * d, .62 + .25 * d, 0
    xs, ys = x / N * 40, y / h * 20; c = np.minimum(np.minimum(xs % 1, 1 - xs % 1) * 51, np.minimum((ys + .5 * (xs.astype(int) % 2)) % 1, 1 - (ys + .5 * (xs.astype(int) % 2)) % 1) * 25); j = np.clip(2 - c, 0, 1); a = (.50 + .16 * mid + .12 * fine) * (1 - .45 * j); return np.dstack([a, a * .95, a * .88]), .5 * fine - .8 * j, .92 * one, 0


def sheet(mat, fn, ks):
    al, nr, om = np.zeros((N, N, 3)), np.zeros((N, N, 3)), np.ones((N, N, 3)); bands, rows = SHEETS[mat]
    for k, (h, hm, wm, _) in bands.items():
        r = slice(*rows[k]); t = fn(k, h, hm, wm); al[r] = np.clip(t[0], .004, 1); nr[r] = normal_from(t[1], ks.get(k, 1.6)); om[r, :, 0] = np.clip(.72 + .5 * blur(t[1], 2), .6, 1); om[r, :, 1] = np.clip(t[2], .05, 1); om[r, :, 2] = t[3]
    return al, nr, om


def textures():
    """Material -> (albedo, normal, ORM[, emission]), every sheet 2048 x 2048."""
    a, h, r, m = tex_brick(); brick = (np.clip(a, .004, 1), normal_from(h, 2.8), np.dstack([np.clip(.68 + .42 * blur(h, 2), .6, 1), np.clip(r, .05, 1), m]))
    return {"HM_Brick": brick, "HM_TrimMetal": sheet("HM_TrimMetal", trim_band, {"PAINT": .4, "STEEL": .5, "METAL": .4, "SOLDIER": 2.6, "DECK": 3.0, "LOUVER": 3.0}), "HM_RoofGround": sheet("HM_RoofGround", ground_band, {}), "HM_Interior": tex_interior(), "HM_Signage": tex_signage()}


# ------------------------------------------------------------------------------------------------ Blender: materials, objects, export
def load_img(tmp, name, a, data):
    """Write the PNG to disk, load it, reload it from disk, then pack: generated buffers can embed black in 5.3."""
    p = tmp / f"{name}.png"; write_png(p, a); im = bpy.data.images.load(str(p)); im.name = name; im.colorspace_settings.name = "Non-Color" if data else "sRGB"; im.reload(); im.pack(); return im


GLASS = {"HM_GlassClear": ((.050, .060, .062), .26, .05), "HM_GlassFrost": ((.40, .45, .44), .84, .50)}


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
        if len(t) > 3: L(node(load_img(tmp, name + "_emission", t[3], False)), bs.inputs["Emission Color"]); bs.inputs["Emission Strength"].default_value = 1.8 if name == "HM_Signage" else .9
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
    root = bpy.data.objects.new("HMartBelmont_Markers", None); sc.objects.link(root)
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
OBJECTS = ("HMart_Building", "HMart_Roof", "HMart_Signage", "HMart_Interior", "HMart_Site")


def check_geometry():
    """Everything that can be proved without Blender. Returns the triangle count."""
    tris, stats, mats = 0, {}, {}; lo, hi = np.full(3, 1e9), np.full(3, -1e9)
    for (o, m), b in BUCKETS.items():
        v = np.array(b.v); assert np.isfinite(v).all() and np.isfinite(np.array(b.uv)).all(), (o, m); assert len(b.v) == len(b.uv) == len(b.c) and len(b.f) == len(b.s), (o, m)
        t = sum(len(f) - 2 for f in b.f); tris += t; stats[o] = stats.get(o, 0) + t; mats[m] = mats.get(m, 0) + t; lo, hi = np.minimum(lo, v.min(0)), np.maximum(hi, v.max(0)); assert min(np.linalg.norm(normal([v[i] for i in f])) for f in b.f) > 1e-7, (o, m, "degenerate face")
        if m != "HM_Brick": vv = np.array(b.uv)[:, 1]; assert vv.min() >= 0 and vv.max() <= 1, (o, m, "v leaves the sheet")
    print("footprint", [tuple(round(c, 2) for c in p) for p in (SW, SE, NE, NW)], f"grade {DEM_MIN:.2f}, floor {F:.2f}, coping {Y_TOP:.2f}"); print("triangles", stats, "total", tris); print("by material", mats)
    kinds = {k: sum(m[0].startswith(k) for m in MARK) for k in ("BOX_", "FLOOR_", "BOLLARD_", "PROP_", "CORRAL_")}; print("markers", len(MARK), kinds); print("bounds", lo.round(3), hi.round(3))
    assert set(stats) == set(OBJECTS) and set(mats) == set(MATS); check_bounds(lo, hi); assert MIN_TRIS <= tris <= MAX_TRIS, f"{tris} triangles"; assert kinds["BOX_"] >= 15 and kinds["FLOOR_"] >= 7 and (kinds["BOLLARD_"] >= 6 or not BRIEF_ADDITIONS); check_markers(); return tris


def check_bounds(lo, hi):
    """Walls stay on the survey; only canopies, signs and sidewalk furniture may lean out, and nothing crosses the kerb."""
    w, e, n, s = min(SW[0], NW[0]), max(SE[0], NE[0]), min(NE[1], NW[1]), max(SW[1], SE[1])
    for got, a, b, what in ((lo[0], w - 2.0, w - 1.0, "west"), (hi[0], e, e + .20, "east"), (lo[2], n - .50, n - .05, "north"), (hi[2], s + 1.5, s + 3.5, "south"), (lo[1], Y_SKIRT - .01, Y_SKIRT + .01, "foundation"), (hi[1], Y_TOP, LIDAR_MAX, "top, lidar maximum")): assert a <= got <= b, f"{what}: {got:.3f} outside {a:.3f} .. {b:.3f}"
    for wl, L in ((W_S, 60.99), (W_E, 30.30), (W_N, 61.58), (W_W, 30.62)): assert abs(wl.L - L) < .02, wl.L


def check_markers():
    """Every collider is a right-handed, unsheared box with real size, and the way in through the sliding doors is clear."""
    for n, p, R, s in MARK: assert np.allclose(R.T @ R, np.eye(3), atol=1e-6) and np.linalg.det(R) > .999 and min(s) > .01, n
    def ground(u, d):
        """Highest walkable surface below head height at a plan point."""
        best = -1e9; q = W_S.p(u, F + .8, -d)
        for n, p, R, s in MARK:
            if n.startswith("FLOOR"): up = R[:, 1]; y = q[1] - ((q - np.array(p)) @ up - s[1] / 2) / up[1]; l = np.abs(R.T @ (V(q[0], y, q[2]) - np.array(p))) - np.array(s) / 2; best = max(best, y) if y < F + .5 and max(l) < 1e-6 else best
        return best
    for u in np.arange(.15, PORCH_U, .31):
        for d in np.arange(.15, PORCH_D, .31):
            if u > S_C[0] - S_OPEN / 2 or d > DW(W_C[0] + W_OPEN / 2): e = ground(u, d) - porch_h(*W_S.xz(u, -d)); assert abs(e) < .06, f"porch collider is {e:+.3f} m off the paving at ({u:.2f}, {d:.2f})"
    for d in np.linspace(-.4, 9.0, 48):                 # a walker 1.7 m tall going north from the Belmont sidewalk
        u = .45 + (PORCH_U - .45) / 2 + .3; q = W_S.p(u, F + 1.1, -d)
        for n, p, R, s in MARK:
            if n.startswith(("BOX_", "PROP_", "CORRAL_")): l = np.abs(R.T @ (q - np.array(p))) - np.array(s) / 2; assert not (l[0] < .25 and l[1] < .6 and l[2] < .25), f"{n} blocks the entrance at depth {d:.1f}"


def verify_glb(path):
    data = path.read_bytes(); n = struct.unpack_from("<I", data, 12)[0]; g = json.loads(data[20:20 + n]); blob = data[28 + n:]; tris, lo, hi = 0, np.full(3, 1e9), np.full(3, -1e9); names = {q["name"]: q for q in g["nodes"]}
    for q in (*OBJECTS, "HMartBelmont_Markers"): assert q in names, f"missing node {q}"
    kids = [g["nodes"][i]["name"] for i in names["HMartBelmont_Markers"]["children"]]; assert len(kids) == len(MARK) and all(sum(k.startswith(p) for k in kids) for p in ("BOX_", "FLOOR_") + (("BOLLARD_",) if BRIEF_ADDITIONS else ()))
    for m in g["meshes"]:
        for p in m["primitives"]:
            a = g["accessors"][p["attributes"]["POSITION"]]; tris += g["accessors"][p["indices"]]["count"] // 3; lo, hi = np.minimum(lo, a["min"]), np.maximum(hi, a["max"]); mat = g["materials"][p["material"]]["name"]; assert "TEXCOORD_0" in p["attributes"] and ("COLOR_0" in p["attributes"] or mat in GLASS), mat
    check_bounds(lo, hi); assert MIN_TRIS <= tris <= MAX_TRIS, tris; mats = {m["name"]: m for m in g["materials"]}; assert set(mats) == set(MATS), sorted(mats)
    for k, (_, al, _) in GLASS.items(): assert mats[k]["alphaMode"] == "BLEND" and abs(mats[k]["pbrMetallicRoughness"]["baseColorFactor"][3] - al) < .01
    for k, m in mats.items():
        if k not in GLASS: assert "baseColorTexture" in m["pbrMetallicRoughness"] and "metallicRoughnessTexture" in m["pbrMetallicRoughness"] and "normalTexture" in m and "occlusionTexture" in m, f"{k} lost a map"
    for k in ("HM_Interior", "HM_Signage"): assert "emissiveTexture" in mats[k], k
    assert len(g["images"]) == 17, len(g["images"]); tmp = Path(tempfile.mkdtemp(prefix="hmart_verify_"))
    try:
        for i, im in enumerate(g["images"]):
            bv = g["bufferViews"][im["bufferView"]]; raw = blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]; assert raw[:8] == b"\x89PNG\r\n\x1a\n", im.get("name"); p = tmp / f"{i}.png"; p.write_bytes(raw); q = bpy.data.images.load(str(p)); q.colorspace_settings.name = "Non-Color"; a = np.empty(len(q.pixels), np.float32); q.pixels.foreach_get(a); a = a.reshape(-1, q.channels)[:, :3]
            print(f"  PNG {im.get('name', i):<26} {q.size[0]}x{q.size[1]}  max {a.max() * 255:.0f}  mean {a.mean() * 255:.0f}  {len(raw) / 1e6:.2f} MB"); assert tuple(q.size) == (N, N) and a.max() > .5 and a.std() > .005, f"{im.get('name')} is black, flat or the wrong size"; bpy.data.images.remove(q)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    print(f"RESULT {path.name}: {tris} tris, {len(mats)} materials, {len(g['images'])} PNGs, {len(kids)} markers, {len(data) / 1e6:.1f} MB, bounds {lo.round(2)} .. {hi.round(2)}")


# ------------------------------------------------------------------------------------------------ inspection sheet
VIEWS = [("belmont_front", (-635.0, 50.6, -621.5), (-635.0, 52.6, -656.4), 19, 1.0), ("corner_33rd_belmont", (-677.0, 48.6, -643.0), (-663.0, 52.2, -658.0), 29, 1.0),      # name, eye, target, lens, daylight
         ("rear_and_33rd", (-688.0, 60.5, -709.0), (-648.0, 51.0, -676.5), 32, 1.0), ("dusk_entrance", (-671.2, 48.9, -646.4), (-661.2, 51.0, -658.6), 22, .10)]


def studio_ground():
    """Street and sidewalk for the render only: rows of (x, y, z) quads draped on the DEM, with the kerb where PBOT has it."""
    out = []; kerb_w, kerb_s = SW[0] - 2.15, SW[1] + 3.75; cut = lambda a, b, n: np.linspace(a, b, n + 1)
    for name, xs, zs, lift in (("Street", cut(-730, -560, 34), cut(-735, -600, 27), .06), ("Sidewalk", cut(kerb_w, -590, 18), cut(SW[1] + .05, kerb_s, 2), WALK), ("Sidewalk", cut(kerb_w, SW[0] - .05, 1), cut(-700, SW[1] + .05, 10), WALK)):
        out += [(name, [(x, dem(x, z) + lift, z) for x, z in ((a, d), (b, d), (b, c), (a, c))]) for a, b in zip(xs, xs[1:]) for c, d in zip(zs, zs[1:])]
    return out


def render_sheet(out):
    """Re-import the exported file into an empty scene and render what the game will get."""
    bpy.ops.wm.read_factory_settings(use_empty=True); bpy.ops.import_scene.gltf(filepath=str(OUT)); out.mkdir(parents=True, exist_ok=True); sc = bpy.context.scene; B = lambda p: Vector((p[0], -p[2], p[1]))
    for name, c in (("Street", (.065, .065, .07, 1)), ("Sidewalk", (.34, .33, .31, 1))):
        Q = [q for n, q in studio_ground() if n == name]; me = bpy.data.meshes.new(name); me.from_pydata([B(p) for q in Q for p in q], [], [tuple(range(4 * i, 4 * i + 4)) for i in range(len(Q))]); m = bpy.data.materials.new(name); m.use_nodes = True
        m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = c; m.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = .9; me.materials.append(m); sc.collection.objects.link(bpy.data.objects.new(name, me))
    w = bpy.data.worlds.new("Sky"); w.use_nodes = True; bg = w.node_tree.nodes["Background"]; sc.world = w; sun = bpy.data.lights.new("Sun", "SUN"); sun.color = (1, .94, .85); sun.angle = math.radians(2); so = bpy.data.objects.new("Sun", sun); sc.collection.objects.link(so)
    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam")); cam.data.clip_end = 500; sc.collection.objects.link(cam); sc.camera = cam; sc.render.engine = "CYCLES"; sc.cycles.samples = 64; sc.cycles.use_denoising = True; sc.cycles.transparent_max_bounces = 16
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 960, 640, 100; sc.render.image_settings.file_format = "PNG"; sc.view_settings.view_transform = "AgX"; tiles = []
    for name, at, to, lens, day in VIEWS:
        cam.location = B(at); cam.rotation_euler = (B(to) - B(at)).to_track_quat("-Z", "Y").to_euler(); cam.data.lens = lens; rear = name.startswith("rear")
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
    bpy.ops.wm.read_factory_settings(use_empty=True); build(); tmp = Path(tempfile.mkdtemp(prefix="hmart_tex_"))
    try:
        to_objects(make_materials(tmp, textures())); OUT.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", export_yup=True, export_apply=False, export_image_format="AUTO", export_tangents=True, export_vertex_color="ACTIVE", export_all_vertex_colors=False, export_animations=False, export_cameras=False, export_lights=False)
        patch_glb(OUT); verify_glb(OUT)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    if RENDER: render_sheet(RENDER)


if __name__ == "__main__":
    main()
