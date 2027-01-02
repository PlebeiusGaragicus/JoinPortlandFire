#!/usr/bin/env python3
"""
V16  DA VINCI ARTS MIDDLE SCHOOL HERO  (2508 NE Everett St, 1N1E36CB-6200-B4: Girls Polytechnic High School, George H. Jones, 1928)
----------------------------------------------------------------------------------------------------------------------------
Blender --background --python scripts/build_v16_hero_davinci_school.py [-- --render /tmp/v16_hero_davinci_school_sheet] [--out x.glb]
python3 scripts/build_v16_hero_davinci_school.py --dry-run [--textures DIR]     geometry, budget, bounds, texture checks; no Blender

Sources (looked at, not invented):
  data/buildings.geojson            surveyed 40-corner ring; every wall below is checked against it
  godot_sim/data/sim_runtime.json   the DEM every foundation, stair and prop stands on
  PortlandMaps Summer 2024 ortho    massing: front bar, two end wings, raised centre pavilion, auditorium, gym, portables, roof plant
  Wikimedia Commons, 21 Jan 2015    Everett front: portico, gilt inscription, slate doors, window lights, painted board, snowflakes
  PPS Historic Building Assessment  Oregon Historic Site Form photographs, 2009: front, east wing, gym and chimney, portable, hall banners,
                                    cafeteria, auditorium, library ("Classical Revival, standard brick, glazed terra-cotta trim")
  DOGAMI rapid visual screening     2006: both rear views, the side entrance with its framed blank brick panel, the front stair
  PPS da Vinci school map 2017-18   three levels (Lower, Main, Upper), Main / East / West entrances, room uses

Where the brief and the photographs disagree, the photographs win:
  * it was never Washington, Benson or Fernwood; it opened as Girls Polytechnic and was later Monroe High School
  * the three storeys are a raised lower level and two classroom floors, and the front door stands half a flight below the main floor
  * the inscription reads DA VINCI ARTS MIDDLE SCHOOL in gilt capitals on the portico frieze; there is no banner on the wall
  * the lidar maximum (16.04 m) is the crest of the centre pavilion; the roof deck averages 13.1 m
Asked for in the brief but absent from every photograph, and kept behind BRIEF_ADDITIONS: the flagpole, the banner poles and the
student mural panels on the front lawn. Their artwork is invented, after the quilted banners in the 2009 hall photograph.
Interpretation: the west wing's north projection (on the ortho, missing from the survey ring), window positions on the rear walls,
room interiors away from the photographed library, hall and auditorium, and the small enclosure between west wing and portable.

Geometry is authored in a building frame (x east along Everett, y up, z south, origin on the front wall), turned by the quarter degree
the survey shows, and exported in Godot world metres, so the GLB mounts 1:1 at Vector3.ZERO. Collider volumes travel as empties under
DaVinciSchool_Markers (BOX_, FLOOR_, PROP_, POLE_; scale = size; a POLE_ stands on its origin).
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
    if _py and "DAVINCI_REEXEC" not in os.environ:
        os.execve(str(_py[-1]), [str(_py[-1]), *sys.argv], {**os.environ, "DAVINCI_REEXEC": "1"})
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
OUT = arg("--out", ROOT / "godot_sim" / "assets_v4" / "v16_hero_davinci_school.glb").resolve()
RENDER = arg("--render")
BLDG_ID = "1N1E36CB-6200-B4"
MIN_TRIS, MAX_TRIS = 13000, 17500
BRIEF_ADDITIONS = True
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
    """WGS84 -> Station 9 world metres, geo_utils.LocalProjection's constants. x east, z south."""
    lat0, lon0 = 45.510639853548, -122.62234398286
    _r = math.radians(lat0)
    k_lat = 111132.92 - 559.82 * math.cos(2 * _r) + 1.175 * math.cos(4 * _r)
    k_lon = 111412.84 * math.cos(_r) - 93.5 * math.cos(3 * _r)

    @classmethod
    def xz(c, lon, lat):
        return (lon - c.lon0) * c.k_lon, -(lat - c.lat0) * c.k_lat


_feat = next(f for f in json.loads((ROOT / "data/buildings.geojson").read_text())["features"] if f["properties"]["BLDG_ID"] == BLDG_ID)
RING = [LocalProjection.xz(*c[:2]) for c in _feat["geometry"]["coordinates"][0][:-1]]
assert len(RING) == 40, "the survey polygon changed"
# The long front wall is the longest survey edge; it fixes the building frame.
_A, _B = max(((a, b) for a, b in zip(RING, RING[1:] + RING[:1])), key=lambda e: math.dist(*e))
if _A[0] > _B[0]: _A, _B = _B, _A
_ang = math.atan2(_B[1] - _A[1], _B[0] - _A[0]); _c, _s = math.cos(_ang), math.sin(_ang)
ORIGIN = ((min(p[0] for p in RING) + max(p[0] for p in RING)) / 2, 0.0)
ORIGIN = (ORIGIN[0], _A[1] + (ORIGIN[0] - _A[0]) * _s / _c)
RW = np.array([[_c, 0, -_s], [0, 1, 0], [_s, 0, _c]])   # building frame -> world


def world(x, z):
    return ORIGIN[0] + _c * x - _s * z, ORIGIN[1] + _s * x + _c * z


def local(p):
    dx, dz = p[0] - ORIGIN[0], p[1] - ORIGIN[1]
    return _c * dx + _s * dz, -_s * dx + _c * dz


g = lambda x, z: dem(*world(x, z))                      # ground height in the building frame
LRING = [local(p) for p in RING]
DEM_MIN = min(dem(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t) for a, b in zip(RING, RING[1:] + RING[:1]) for t in np.linspace(0, 1, 9))
Y_SKIRT = DEM_MIN - 1.20                                # buried foundation
SURF, LIDAR_MAX = (_feat["properties"][k] * .3048 for k in ("SURF_ELEV", "MAX_HEIGHT")); LIDAR_MAX += SURF

# Plan, in the building frame. Each number is a survey edge (asserted in check_plan) or an ortho measurement (marked o).
XW0, XW1, ZW0, ZW1 = -45.15, -38.34, -2.55, 21.88       # west wing; north projection o
XE0, XE1, ZE0, ZE1, XE0S = 38.46, 45.23, -2.61, 20.16, 37.56       # east wing; its inner wall steps in behind the bar
ZB = 17.42                                              # back of the front bar (surveyed 17.66 west, 17.16 east)
XC0, XC1, ZC = -9.40, 11.78, 29.20                      # auditorium block with its side corridors
XG0, XG1, ZG = -11.35, 12.07, 52.48                     # gym
XS0, XS1, ZS0, ZS1 = -15.53, 16.78, 29.20, 45.05        # stair shoulders either side of the gym
XA0, XA1, ZA0, ZA1 = -7.75, 10.05, 11.4, 36.9           # o: the tall auditorium roof rides over the bar and the gym
XP, ZP, XQ = 10.60, -.75, 5.75                          # o: centre pavilion half width, its front, its middle bay's half width
PE = (17.02, 26.66, 32.12, 46.40)                       # portable against the east shoulder
PW = (-43.14, -27.72, 27.90, 40.30)                     # twin-gabled portable
LINK = (-38.34, -33.23, ZB, 27.90)                      # low enclosure between wing and portable

# Levels: scaled off the 2015 front photograph against the 0.95 m door leaves, then pinned to lidar (crest = maximum, deck = mean)
F1, F2, F3 = 43.75, 47.05, 51.35                        # lower, main and upper floors
Y_PL, Y_WT = 44.02, 47.20                               # concrete plinth, terracotta water table
B_SILL, B_HEAD, M_SILL, M_HEAD, U_SILL, U_HEAD, T_HEAD = 44.38, 46.50, 48.02, 50.62, 52.52, 55.10, 55.98
Y_BAR, Y_PAV, Y_AUD, Y_GYM, Y_COR = 57.55, 59.00, 58.25, 56.25, 52.05       # copings
Y_ROOF, Y_AROOF, Y_GROOF, Y_CROOF = 56.68, 57.55, 55.45, 51.60
Y_BELT0, Y_BELT1 = 51.58, 52.45                         # balustraded belt across the pavilion
Y_CREST = LIDAR_MAX - .02
PAD = .12                                               # front walk above the DEM at the stair; it meets the PBOT sidewalk at +.26
STAIR_D, STAIR_RUN, RISERS = 2.45, 3.20, 10             # landing depth, then ten risers
Z_FOOT = ZP - STAIR_D - STAIR_RUN
Y_L = g(0, Z_FOOT) + PAD + RISERS * .158                # portico landing


def srgb(r, g, b, k=1.0):
    f = lambda c: ((c / 255.0) / 12.92 if c <= 10.31 else ((c / 255.0 + 0.055) / 1.055) ** 2.4) * k
    return (f(r), f(g), f(b), 1.0)


WHITE = (1.0, 1.0, 1.0, 1.0)
CREAM, FRAME, SLATE = srgb(238, 224, 210), srgb(186, 174, 166), srgb(58, 66, 76)            # glazed terracotta, taupe sash paint, 2015 door paint
BLACK, STEEL, GALV, GREYB = srgb(30, 31, 34), srgb(84, 88, 92), srgb(178, 184, 188), srgb(96, 112, 128)
SIDE, GREEN, WHITEP, BRONZE = srgb(132, 140, 130), srgb(36, 92, 70), srgb(232, 232, 228), srgb(120, 84, 50)
LEAF_T = (srgb(214, 226, 196), srgb(196, 214, 180), srgb(228, 226, 190))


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
BRICK_M = 4.2                                           # the brick sheet tiles every 4.2 m: 60 courses of 20 standard bricks
# Trim bands run the full width and repeat along u. name: (pixel rows, metres tall, metres wide, repeats upwards)
TBANDS = {"TERRA": (512, 1.6, 6.4, True), "MOULD": (96, .30, 6.4, False), "MOSS": (96, .30, 6.4, False), "SOLDIER": (128, .24, 4.2, False), "PAINT": (96, .30, 6.4, False),
          "STEEL": (96, .30, 6.4, False), "METAL": (96, .30, 6.4, False), "CONC": (256, 2.75, 6.4, True), "SIDING": (384, 1.2, 6.4, True), "LOUVER": (96, .40, 6.4, False), "STEP": (192, .60, 6.4, True)}
GBANDS = {"ROOF": (832, 4.0, 9.84, True), "WALK": (512, 3.0, 12.0, True), "LEAF": (448, 1.4, 6.4, True), "RIB": (256, 1.6, 12.8, True)}
IBANDS = {"FLOOR": (128, 5.2, 24.0, False), "CEIL": (128, 5.2, 24.0, False), "PLASTER": (64, .5, 8.0, False), "WAINSCOT": (128, 3.6, 24.0, False), "BLIND": (64, .8, 12.8, False)}


def _rows(bands, total):
    y, out = 0, {}
    for k, b in bands.items():
        out[k] = (y, y + b[0]); y += b[0]
    assert y == total, y
    return out


SHEETS = {"DV_Trim": (TBANDS, _rows(TBANDS, N)), "DV_RoofGround": (GBANDS, _rows(GBANDS, N)), "DV_Interior": (IBANDS, _rows(IBANDS, 512))}
BAND_OF = {k: m for m, (b, _) in SHEETS.items() for k in b}
# Picture regions in pixels (x, y, w, h), y down. Interior pictures start below the interior bands.
IREG = {**{f"CLASS{i}": (1024 * (i % 2), 512 + 384 * (i // 2), 1024, 384) for i in range(4)}, "LIBRARY": (0, 1280, 1024, 384), "HALL": (1024, 1280, 512, 384), "GYM": (1536, 1280, 512, 384),
        "AUD": (0, 1664, 1024, 384), "CAFE": (1024, 1664, 1024, 384)}
SREG = {"INSCR": (0, 0, 1536, 192), "NUM": (1536, 0, 192, 72), "ACCESS": (1728, 0, 128, 128), "NOTICE": (1856, 0, 128, 128), "BOARD": (0, 192, 768, 448), "RINCEAU": (768, 192, 768, 256),
        "CREST": (1536, 192, 512, 448), "FLAG_US": (768, 448, 384, 192), "FLAG_OR": (1152, 448, 384, 192), **{f"MURAL{i}": (512 * i, 640, 512, 640) for i in range(4)},
        **{f"BANNER{i}": (256 * i, 1280, 256, 640) for i in range(4)}, **{f"FLAKE{i}": (1024 + 128 * i, 1280, 128, 128) for i in range(8)}, "QUILT0": (1024, 1408, 512, 320), "QUILT1": (1536, 1408, 512, 320),
        "VENT": (1024, 1728, 256, 128), "SHIELD": (1280, 1728, 256, 192)}
SWATCH = {n: i for i, n in enumerate(["white", "warm", "amber", "green", "red"])}
SW_Y = 1936                                             # row of flat glowing swatches, 64 px each
REGIONS = {**{k: ("DV_Interior", r) for k, r in IREG.items()}, **{k: ("DV_Signage", r) for k, r in SREG.items()}}
MATS = ("DV_Brick", "DV_Trim", "DV_RoofGround", "DV_Interior", "DV_Signage", "DV_GlassClear")

# ------------------------------------------------------------------------------------------------ mesh buckets
BUCKETS, OBJ = {}, "DaVinci_Building"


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
        uv = np.array([(p @ s / BRICK_M, p @ t_ax / BRICK_M) for p in pts]); emit("DV_Brick", pts, uv - np.floor(uv.min(0)), cols); return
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
    emit("DV_Signage", pts, [((SWATCH[sw] * 64 + 32) / N, 1 - (SW_Y + 32) / N)] * len(pts), col, faces, smooth)


def glass(pts, out, mat="DV_GlassClear"):
    pts = [V(*p) for p in pts]
    if normal(pts) @ np.array(out, float) < 0: pts.reverse()
    emit(mat, pts, [(0, 0), (1, 0), (1, 1), (0, 1)] if len(pts) == 4 else [(.5, .5)] * len(pts), WHITE)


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


    def face(s, name, pts, d, col=WHITE):
        """Polygon given as (u, v) at depth d, facing out."""
        T(name, [s.p(u, v, d) for u, v in pts], col, s.n)


# ------------------------------------------------------------------------------------------------ markers
MARK = []


def mark(kind, pos, R=None, scale=(1, 1, 1)):
    x, z = world(pos[0], pos[2])
    MARK.append((f"{kind}_{len(MARK):03d}", (float(x), float(pos[1]), float(z)), RW @ (np.eye(3) if R is None else np.array(R, float)), tuple(map(float, scale))))


def block(x0, x1, y0, y1, z0, z1, kind="BOX"):
    mark(kind, ((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2), None, (x1 - x0, y1 - y0, z1 - z0))


def slab(a, b, width, kind="FLOOR", t=.30):
    """Walkable slab whose top runs from point a to point b."""
    a, b = V(*a), V(*b); w = unit(b - a); s = unit(np.cross(UP, w)); up = np.cross(w, s)
    mark(kind, (a + b) / 2 - up * t / 2, np.c_[s, up, w], (width, t, float(np.linalg.norm(b - a))))


# ------------------------------------------------------------------------------------------------ turned and swept parts
def lathe(name, c, prof, n, col=WHITE, arc=None, sw=None):
    """Turn a (radius, height) profile about a vertical axis. arc: (start, sweep) in radians for engaged work."""
    c = V(*c); a0, sweep = arc or (0.0, 2 * math.pi); k = n + 1; P, UVs, F = [], [], []
    mat = None if sw else BAND_OF[name]; y0, y1 = (0, 1) if sw else SHEETS[mat][1][name]; wm = 1 if sw else SHEETS[mat][0][name][2]
    rm = max(r for r, _ in prof); lo, hi = prof[0][1], prof[-1][1]; reps = max(1, round(sweep * rm / wm)) if arc is None and sweep * rm > wm * .8 else sweep * rm / wm
    for r, h in prof:
        for i in range(k):
            t = a0 + sweep * i / n; P.append(c + V(r * math.sin(t), h, r * math.cos(t))); UVs.append((reps * i / n, 1 - (y1 - 2 - (h - lo) / (hi - lo) * (y1 - y0 - 4)) / N))
    for j in range(len(prof) - 1): F += [(j * k + i, j * k + i + 1, (j + 1) * k + i + 1, (j + 1) * k + i) for i in range(n)]
    if sw: E(sw, P, faces=F, smooth=True)
    else: emit(mat, P, UVs, col, F, True)


BALUSTER = [(.060, 0), (.088, .24), (.038, .66), (.066, 1)]


def baluster(c, h, r=1.0, arc=None, n=4, col=CREAM):
    lathe("MOULD", c, [(a * r, b * h) for a, b in BALUSTER], n, col, arc)


def beam(name, a, b, w, h, col=WHITE, skip="b", base=None):
    """Rectangular bar with its top centre line from a to b; side faces stay vertical. base: a level bottom instead of a parallel one."""
    a, b = V(*a), V(*b); s = unit(np.cross(UP, b - a)) * w / 2; d = UP * h
    T(name, [a - s, a + s, b + s, b - s], col, UP, b - a)
    low = lambda p: p - d if base is None else V(p[0], base, p[2])
    for o in (s, -s): T(name, [low(a + o), low(b + o), b + o, a + o], col, o)
    if "e" not in skip:
        for p, o in ((a, a - b), (b, b - a)): T(name, [low(p - s), low(p + s), p + s, p - s], col, o)
    if "b" not in skip: T(name, [a - s - d, a + s - d, b + s - d, b - s - d], mul(col, .8), -UP, b - a)


def pier(x, z, y0, y1, w, ball=False, yaw=0.0):
    """Terracotta pedestal: base block, die, cap, and a ball finial on the portico."""
    box("TERRA", (x, (y0 + y1) / 2 - .02, z), (w, y1 - y0 - .10, w), CREAM, yaw, skip="tb"); box("MOULD", (x, y1 - .05, z), (w + .14, .12, w + .14), mul(CREAM, .96), yaw)
    if w > .5: box("MOULD", (x, y0 + .13, z), (w + .10, .26, w + .10), mul(CREAM, .9), yaw)
    if ball: lathe("MOSS", (x, y1 + .01, z), [(.10, 0), (.05, .07), (.17, .20), (.14, .35), (.002, .42)], 8, CREAM)


def shrub(x, z, r, h, seed):
    """Lumpy evergreen: a closed, jittered globe cut off at the lawn. The leaf band runs up and down alternate rings."""
    q = random.Random(seed); n, rings = 8, 4; y = g(x, z) - .15; P, UVs, C, F = [], [], [], []; r0, r1 = SHEETS["DV_RoofGround"][1]["LEAF"]; t = LEAF_T[seed % 3]; a0 = -.60
    for j in range(rings + 1):
        a = a0 + (math.pi / 2 - a0) * j / rings; R, v = r * math.cos(a) ** .85 if j < rings else 0, (math.sin(a) - math.sin(a0)) / (1 - math.sin(a0))
        for i in range(n + 1):
            k = q.uniform(.86, 1.14) if i < n else k0
            if i == 0: k0 = k
            b = 2 * math.pi * (i + .5 * (j % 2)) / n; P.append((x + R * k * math.cos(b), y + h * v * (.90 + .10 * k), z + R * k * math.sin(b)))
            UVs.append((i / n * max(1, round(r)) + seed * .17, 1 - (r1 - 4 - (j % 2) * (r1 - r0 - 8)) / N)); C.append(mul(t, .42 + .62 * v))
    for j in range(rings): F += [(j * (n + 1) + i, (j + 1) * (n + 1) + i, (j + 1) * (n + 1) + i + 1, j * (n + 1) + i + 1) for i in range(n)]
    emit("DV_RoofGround", P, UVs, C, F, True); mark("PROP", (x, y + h / 2, z), None, (r * 1.5, h, r * 1.5))


# ------------------------------------------------------------------------------------------------ walls, cornices, windows
def entab(w, e0, e1, top, rich=1.0):
    """Terracotta frieze, cornice and coping. rich: 1 = bar and wings, 1.3 = pavilion, 0 = the plain rear version."""
    c = top - 1.05 * (rich or 1)                        # top of the cornice
    if rich:
        f = c - .80 * rich; w.run("MOULD", [(0, f), (.05, f + .03), (.05, f + .11), (.02, f + .14)], e0, e1, CREAM)
        a, b = f + .14, c - .27; T("TERRA", [w.p(-.02 * e0, a, .02), w.p(w.L + .02 * e1, a, .02), w.p(w.L + .02 * e1, b, .02), w.p(-.02 * e0, b, .02)], CREAM, w.n)
        w.run("MOULD", [(.02, c - .27), (.13, c - .18), (.30, c - .15), (.34, c)], e0, e1, CREAM); w.run("MOSS", [(.34, c), (0, c + .07)], e0, e1, CREAM)
    else: w.run("MOULD", [(0, c - .22), (.12, c - .12), (.14, c), (0, c + .05)], e0, e1, mul(CREAM, .92))
    w.run("MOULD", [(0, top - .27), (.08, top - .22), (.08, top)], e0, e1, CREAM)


def parapet(w, e0, e1, top, roof, t=.36):
    """Coping top and the inside face of the parapet, down to the roof."""
    T("MOULD", [w.p(-.08 * e0, top, .08), w.p(w.L + .08 * e1, top, .08), w.p(w.L - t * e1, top, -t), w.p(t * e0, top, -t)], mul(CREAM, .9), UP, w.u)
    T("ROOF", [w.p(t * e0, roof, -t), w.p(w.L - t * e1, roof, -t), w.p(w.L - t * e1, top, -t), w.p(t * e0, top, -t)], mul(WHITE, .86), -w.n)


def window(w, c, v0, v1, W=2.50, units=2, cols=3, split=(2, 2), transom=0.0, col=FRAME, blind=None, sill=True, lintel=True, brick="BRICK", lite=False):
    """Double-hung sashes in a real opening: brick reveal, mullions, meeting rail, muntins, sill and soldier course. lite: no cross bars."""
    a, b = c - W / 2, c + W / 2; h = (a, b, v0, v1); w.reveal(brick, h, .15, mul(WHITE, .82), sill=False)
    if sill: w.b("MOULD", a - .07, b + .07, v0 - .13, v0, -.15, .07, CREAM, ends=False)
    if lintel: w.q("SOLDIER", a - .11, b + .11, v1, v1 + .235, .012)
    fr = lambda x0, x1, y0, y1, d=-.085, k=1.0: w.q("PAINT", x0, x1, y0, y1, d, mul(col, k))
    fr(a, a + .08, v0, v1); fr(b - .08, b, v0, v1)
    if not lite: fr(a + .08, b - .08, v1 - .09, v1); fr(a + .08, b - .08, v0, v0 + .10)
    top = v1 - .09; st = (W - .16) / units; mw = .20 if units > 1 else 0
    if transom: w.b("PAINT", a + .08, b - .08, v1 - transom - .07, v1 - transom + .07, -.14, -.06, col, ends=False, top=False, bottom=True); top = v1 - transom - .07
    for i in range(1, units): x = a + .08 + st * i; w.b("PAINT", x - mw / 2, x + mw / 2, v0, v1, -.14, -.055, col, top=False, ends=not lite)
    lo = v0 + .10; rows = sum(split); y = lambda k: lo + (top - lo) * k / rows
    for i in range(units):
        x0, x1 = a + .08 + st * i + (mw / 2 if i else 0), a + .08 + st * (i + 1) - (mw / 2 if i < units - 1 else 0)
        for k in range(1, cols): x = x0 + (x1 - x0) * k / cols; fr(x - .016, x + .016, lo, v1 - .09, -.118, 1.06)
    k = 0
    for s in split:
        for j in range(1, 1 if lite else s): fr(a + .08, b - .08, y(k + j) - .015, y(k + j) + .015, -.120, 1.06)
        k += s
        if k < rows: fr(a + .08, b - .08, y(k) - .035, y(k) + .035, -.100, .92)
    glass(w.r(a + .08, b - .08, v0, v1, -.132), w.n)
    if blind: w.q("BLIND", a + .02, b - .02, v1 - (v1 - v0) * blind, v1, -.24)     # roller blinds stop where somebody left them
    return h


def skin(w, holes, v0, v1, u0=0.0, u1=None):
    w.skin("BRICK", u0, w.L if u1 is None else u1, v0, v1, holes)


def plinth(w, e0, e1, ends=(0, 0)):
    """Concrete foundation, 1.2 m below the lowest grade, and the terracotta water table."""
    o = .05; T("CONC", [w.p(-o * e0, Y_SKIRT, o), w.p(w.L + o * e1, Y_SKIRT, o), w.p(w.L + o * e1, Y_PL - .03, o), w.p(-o * e0, Y_PL - .03, o)], WHITE, w.n); w.run("CONC", [(o, Y_PL - .03), (0, Y_PL)], e0, e1)
    w.run("MOULD", [(0, Y_WT - .27), (.07, Y_WT - .22), (.08, Y_WT - .05), (0, Y_WT)], e0, e1, CREAM)


def room(w, u0, u1, v0, v1, pic, depth=5.2, lights=2, sub=(0, 0, 1, 1), sides=True):
    """A lit room behind the glass: picture back wall, floor, ceiling, party walls and hanging fluorescent runs."""
    d0 = -.26; S(pic, w.r(u0, u1, v0, v1, -depth), sub=sub)
    T("FLOOR", [w.p(u0, v0, d0), w.p(u1, v0, d0), w.p(u1, v0, -depth), w.p(u0, v0, -depth)], WHITE, UP, w.u); T("CEIL", [w.p(u0, v1, d0), w.p(u1, v1, d0), w.p(u1, v1, -depth), w.p(u0, v1, -depth)], WHITE, -UP, w.u)
    if sides:
        for u, o in ((u0, w.u), (u1, -w.u)): T("WAINSCOT", [w.p(u, v0, d0), w.p(u, v0, -depth), w.p(u, v1, -depth), w.p(u, v1, d0)], WHITE, o)
    for i in range(lights):
        d = -depth * (i + .5) / lights - .15; y = v1 - .62; m = min(1.0, (u1 - u0) * .12)
        E("warm", [w.p(u0 + m, y, d), w.p(u1 - m, y, d), w.p(u1 - m, y, d - .24), w.p(u0 + m, y, d - .24)], -UP)


def vent(w, c, v, W=.62, H=.32):
    S("VENT", w.r(c - W / 2, c + W / 2, v, v + H, .014))


def blind_for(i):
    return (None, .42, None, .55, .30, None, None, .68, .42, None)[i % 10]


PAIR = 1.36                                             # half the spacing inside a pair of classroom windows
LEVELS = ((B_SILL, B_HEAD), (M_SILL, M_HEAD), (U_SILL, U_HEAD))
STOREY = ((F1, F2 - .25), (F2, F3 - .40), (F3, 55.60))


def build_front():
    """Everett Street: two classroom bars either side of the pavilion."""
    pics = iter((0, 2, 1, 3, 1, 0, 2, 3, 2, 1, 0, 3))
    for side in (1, -1):                                # east, then west
        w = Wall((XE0, 0), (XP, 0)) if side > 0 else Wall((-XP, 0), (XW1, 0)); L = w.L
        C = [1.62 + PAIR + 5.85 * k + s * PAIR for k in range(4) for s in (-1, 1)]; C = [c if side < 0 else L - c for c in C]; ent = 36.15 - XP; ent = ent if side < 0 else L - ent
        holes = []
        for lv, (a, b) in enumerate(LEVELS):
            for i, c in enumerate(C): holes.append(window(w, c, a, b, blind=blind_for(i * 3 + lv + (side > 0)), cols=3 if lv else 2, lite=lv == 0))
        door = (ent - 1.0, ent + 1.0, Y_PL, 47.55)
        holes += [window(w, ent, 51.55, 54.95, 2.1, 3, 2, (2, 2), .72, blind=None), door]
        skin(w, holes, Y_PL - .1, Y_BAR - .25); e = (-1, 0) if side > 0 else (0, -1); entab(w, *e, Y_BAR); parapet(w, *e, Y_BAR, Y_ROOF)
        # the plinth and the water table stop at the side door
        for p, q, e0, e1 in (((0, ent - 1.75, -1, 0), (ent + 1.75, L, 0, 0)) if side > 0 else ((0, ent - 1.75, 0, 0), (ent + 1.75, L, 0, -1))): plinth(Wall(w.xz(p), w.xz(q)), e0, e1)
        w.q("CONC", ent - 1.75, ent + 1.75, Y_SKIRT, Y_PL - .1, .02)
        for k in range(0, 4, 2): vent(w, (C[2 * k] + C[2 * k + 1]) / 2, M_SILL - .52); vent(w, (C[2 * k] + C[2 * k + 1]) / 2, U_SILL - .58)
        # three rooms to a floor between the front hall and the side stair
        X = [XP + .05, XP + 11.72, 34.25]; span = lambda x0, x1: (x0 - XP, x1 - XP) if side < 0 else (XE0 - x1, XE0 - x0)
        for lv, (a, b) in enumerate(STOREY):
            for x0, x1 in zip(X, X[1:]): room(w, *span(x0, x1), a, b, "CAFE" if lv == 0 and side < 0 else f"CLASS{next(pics)}")
        room(w, *span(34.35, 38.3), 44.0, 50.7, "HALL", 3.4, 1); room(w, *span(34.35, 38.3), F3, 55.6, "HALL", 3.4, 1, (.1, .1, .9, 1))
        side_portico(w, ent, True, "WEST" if side < 0 else "EAST")


def build_pavilion():
    """Raised centre: paired sashes in the outer bays, tall triple lights to the library, balustraded belt, tablet and crest."""
    d = .10; east, mid, west = Wall((XP, ZP - d), (XQ, ZP - d)), Wall((XQ, ZP), (-XQ, ZP)), Wall((-XQ, ZP - d), (-XP, ZP - d)); par = Y_PAV
    for w, c in ((east, 2.42), (west, east.L - 2.42)):
        H = [window(w, c, *LEVELS[0], cols=2, lite=True), window(w, c, M_SILL, M_HEAD, blind=.5 if w is west else .36), window(w, c, U_SILL, U_HEAD, sill=False, blind=.40 if w is west else None)]
        skin(w, H, Y_PL - .1, par - .2); vent(w, c, M_SILL - .52); S("RINCEAU", w.r(c - 1.18, c + 1.18, par - 1.16, par - .34, .035)); w.b("MOULD", c - 1.27, c + 1.27, par - 1.25, par - .27, 0, .03, CREAM, top=False)
    c = mid.L / 2; H = [window(mid, c + x, U_SILL, T_HEAD, 2.50, 3, 2, (2, 2), .80, sill=False, blind=.45 if x > 0 else None) for x in (-4.10, 0, 4.10)]
    H += [window(mid, c + x, M_SILL, M_HEAD, 1.62, 1, 4, blind=.5 if x < 0 else .22) for x in (-4.35, 4.35)] + [window(mid, c + x, *LEVELS[0], W=1.62, units=1, cols=3, lite=True) for x in (-4.35, 4.35)]
    skin(mid, H + [(c - 1.55, c + 1.55, Y_PL, Y_L + 5.2)], Y_PL - .1, par - .2)
    for i, (u, v) in enumerate(((.42, .30), (.02, .42), (.44, .78), (-.48, .88), (-.02, .86), (-.40, .30))): S(f"FLAKE{i}", mid.r(c + 4.35 + u - .13, c + 4.35 + u + .13, M_SILL + .1 + v, M_SILL + .36 + v, -.20))       # paper snowflakes, 2015
    ret = [Wall((XP, 0), (XP, ZP - d)), Wall((XQ, ZP - d), (XQ, ZP)), Wall((-XQ, ZP), (-XQ, ZP - d)), Wall((-XP, ZP - d), (-XP, 0))]
    for w, e0, e1 in ((east, 1, 1), (mid, -1, -1), (west, 1, 1), (ret[1], 1, -1), (ret[2], -1, 1), (ret[0], 0, 1), (ret[3], 1, 0)):
        if w in ret: skin(w, [], Y_PL - .1, par - .2)
        entab(w, e0, e1, par, 1.30); belt(w, e0, e1)
        if w is mid:
            for a, b, x0, x1 in ((0, c - 2.75, 1, 0), (c + 2.75, mid.L, 0, 1)): plinth(Wall(mid.xz(a), mid.xz(b)), -x0, -x1)
            mid.q("CONC", c - 2.75, c + 2.75, Y_SKIRT, Y_PL, .02)
        else: plinth(w, e0, e1)
    # the high parapet turns back 4 m over the roof and stops
    for w in (Wall((XP, 4.0), (XP, 0)), Wall((-XP, 0), (-XP, 4.0))):
        skin(w, [], Y_ROOF, par - .2); entab(w, 0, 0, par, 1.30); parapet(w, 0, 0, par, Y_ROOF); T("BRICK", [w.p(0 if w.o[0] > 0 else w.L, v, q) for v, q in ((Y_ROOF, 0), (Y_ROOF, -.36), (par, -.36), (par, 0))], WHITE, (0, 0, 1))
    for w, e0, e1 in ((east, 1, 0), (mid, 0, 0), (west, 0, 1), (ret[0], 0, 1), (ret[3], 1, 0)): parapet(w, e0, e1, par, Y_ROOF)
    # blind balustrades under the windows, between terracotta dies
    for w, c0, W in ((east, 2.42, 2.66), (west, east.L - 2.42, 2.66), (mid, c - 4.10, 2.5), (mid, c + 4.10, 2.5)):
        w.q("TERRA", c0 - W / 2, c0 + W / 2, Y_BELT0 + .30, Y_BELT1 - .16, .062, mul(CREAM, .52))
        for i in range(7): x = c0 - W / 2 + W * (i + .5) / 7; q = w.p(x, Y_BELT0 + .30, .06); a = math.atan2(w.n[0], w.n[2]); baluster(q, Y_BELT1 - Y_BELT0 - .46, 1.25, (a - math.pi / 2, math.pi), 3)
    # centre tablet and crest
    mid.b("TERRA", c - 1.62, c + 1.62, par - 1.33, par + .22, 0, .10, CREAM); mid.b("MOULD", c - 1.72, c + 1.72, par + .14, par + .27, -.30, .18, CREAM, bottom=True)
    T("MOULD", [mid.p(c + x, v, -.02) for x, v in ((-1.62, par), (-1.62, par + .22), (1.62, par + .22), (1.62, par))], CREAM, -mid.n)
    P = [(-.78, .27), (.78, .27), (.66, .36), (.34, .42), (.16, Y_CREST - par), (-.16, Y_CREST - par), (-.34, .42), (-.66, .36)]; mid.face("MOULD", [(c + x, par + y) for x, y in P], .14, CREAM); T("MOULD", [mid.p(c + x, par + y, .02) for x, y in P], CREAM, -mid.n)
    for (a, b), (x, y) in zip(P[1:], P[2:] + P[:1]): T("MOULD", [mid.p(c + a, par + b, .02), mid.p(c + a, par + b, .14), mid.p(c + x, par + y, .14), mid.p(c + x, par + y, .02)], CREAM, mid.u * (a + x) + UP * .8)
    S("CREST", mid.r(c - .34, c + .34, par - .06, Y_CREST - .01, .19)); mid.b("MOULD", c - .30, c + .30, par - .02, Y_CREST - .05, .1, .18, CREAM)
    # rooms: offices and classroom on the main floor, the library across the top
    u = lambda x: c - x                                 # building x -> u on the middle wall
    room(mid, u(XP - .1), u(-XP + .1), F3, 56.25, "LIBRARY", 5.4, 3)
    for x0, x1, p in ((3.1, XP - .1, "CLASS1"), (-XP + .1, -3.1, "CLASS2")):
        room(mid, u(x1), u(x0), F2, F3 - .4, p, 5.2, 2, (.1, 0, .9, 1)); room(mid, u(x1), u(x0), F1, F2 - .25, "CAFE", 5.2, 2, (.1, 0, .9, 1))
    room(mid, c - 3.0, c + 3.0, Y_L - .02, F3 - .35, "HALL", 6.4, 0)
    for q, x0, x1, d in (("QUILT0", -2.7, -.9, -3.4), ("QUILT1", .9, 2.7, -4.4)): S(q, mid.r(c + x0, c + x1, Y_L + 4.15, Y_L + 5.28, d))     # hall quilts, 2009
    main_portico(mid, c)


def belt(w, e0, e1):
    """Broad terracotta belt at the upper floor."""
    w.run("TERRA", [(0, Y_BELT0), (.06, Y_BELT0 + .02), (.06, Y_BELT1 - .14)], e0, e1, CREAM); w.run("MOULD", [(.06, Y_BELT1 - .14), (.15, Y_BELT1 - .08), (.15, Y_BELT1), (0, Y_BELT1 + .05)], e0, e1, CREAM)


# ------------------------------------------------------------------------------------------------ doorways
def arched_wall(w, c, hw, v0, v1, r, spring, d, n=14, name="TERRA"):
    """Flat wall with a round-headed opening through it, as convex pieces."""
    w.q(name, c - hw, c - r, v0, v1, d, CREAM); w.q(name, c + r, c + hw, v0, v1, d, CREAM)
    A = [(c - r * math.cos(math.pi * i / n), spring + r * math.sin(math.pi * i / n)) for i in range(n + 1)]
    for (a, b), (x, y) in zip(A, A[1:]): w.face(name, [(a, b), (x, y), (x, v1), (a, v1)], d, CREAM)
    return A


def archivolt(w, c, r, t, spring, v0, d0, d1, din, n=14):
    """Moulded arch ring standing d0 -> d1 proud, with the deep soffit running back to the door screen at din."""
    for i in range(n):
        q = [(math.pi * k / n) for k in (i, i + 1)]; P = lambda R, a: (c - R * math.cos(a), spring + R * math.sin(a)); m = sum(q) / 2; out = -w.u * math.cos(m) + UP * math.sin(m)
        w.face("MOULD", [P(r, q[0]), P(r, q[1]), P(r + t, q[1]), P(r + t, q[0])], d1, CREAM)
        for R, a, b, o in ((r + t, d0, d1, out), (r, din, d1, -out)): T("TERRA" if R == r else "MOULD", [w.p(*P(R, q[0]), a), w.p(*P(R, q[0]), b), w.p(*P(R, q[1]), b), w.p(*P(R, q[1]), a)], mul(CREAM, .88), o)
    for s in (-1, 1):
        w.q("MOULD", *sorted((c + s * r, c + s * (r + t))), v0, spring, d1, CREAM)
        for R, a, b, o in ((r, din, d1, -s), (r + t, d0, d1, s)): T("TERRA", [w.p(c + s * R, v0, a), w.p(c + s * R, v0, b), w.p(c + s * R, spring, b), w.p(c + s * R, spring, a)], mul(CREAM, .92), w.u * o)


def door_leaf(w, a, b, v0, v1, d, col, cols=4):
    """Panelled door: glazed top half with muntins, two raised panels below."""
    m = v0 + (v1 - v0) * .46; w.q("PAINT", a, b, v0, m, d, col); w.q("PAINT", a, a + .13, m, v1, d, col); w.q("PAINT", b - .13, b, m, v1, d, col); w.q("PAINT", a + .13, b - .13, v1 - .14, v1, d, col)
    for i in range(2): x = a + .12 + (b - a - .20) / 2 * i; w.b("PAINT", x, x + (b - a) / 2 - .16, v0 + .22, m - .14, d, d + .022, mul(col, 1.25), ends=True, bottom=True)
    glass(w.r(a + .13, b - .13, m, v1 - .14, d - .03), w.n); x0, W = a + .13, b - a - .26
    for i in range(1, cols): w.q("PAINT", x0 + W * i / cols - .011, x0 + W * i / cols + .011, m, v1 - .14, d - .012, col)
    for i in (1, 2): y = m + (v1 - .14 - m) * i / 3; w.q("PAINT", a + .13, b - .13, y - .011, y + .011, d - .010, col)


def column(w, c, d, y0, y1, r, n=12):
    """Tuscan column in terracotta drums: plinth, torus, swelling shaft, echinus and abacus."""
    q = w.p(c, 0, d); H = y1 - y0; k = r / .42; box("TERRA", q + UP * (y0 + .09 * k), (2.5 * r, .18 * k, 2.5 * r), CREAM); at = lambda y: (q[0], y, q[2])
    lathe("MOULD", at(y0 + .18 * k), [(1.20 * r, 0), (1.22 * r, .08 * k), (1.03 * r, .17 * k)], n, CREAM)
    s0, s1 = y0 + .35 * k, y1 - .44 * k; R = lambda t: r * (1 - .15 * t ** 1.7)
    m = 3 if r > .3 else 2
    for i in range(m): lathe("TERRA", at(s0 + (s1 - s0) * i / m), [(R(i / m), 0), (R((i + 1) / m), (s1 - s0) / m)], n, CREAM)
    lathe("MOULD", at(s1), [(R(1), 0), (.97 * r, .05 * k), (.89 * r, .12 * k), (1.16 * r, .28 * k)], n, CREAM); box("MOULD", q + UP * (y1 - .08 * k), (2.44 * r, .16 * k, 2.44 * r), CREAM, skip="")


def entablature(w, c, hw, y0, y1, dep, cornice=.34):
    """Free-standing beam over the columns: soffit, frieze, and a weathered cornice round three sides."""
    f, s0, s1 = Wall(w.xz(c - hw, dep), w.xz(c + hw, dep)), Wall(w.xz(c - hw, 0), w.xz(c - hw, dep)), Wall(w.xz(c + hw, dep), w.xz(c + hw, 0)); k = cornice
    T("TERRA", [w.p(c - hw, y0, 0), w.p(c + hw, y0, 0), w.p(c + hw, y0, dep), w.p(c - hw, y0, dep)], mul(CREAM, .78), -UP, w.u)
    for q, e0, e1 in ((f, 1, 1), (s0, 0, 1), (s1, 1, 0)):
        q.q("TERRA", 0, q.L, y0, y1 - k, 0, CREAM); q.run("MOULD", [(0, y0 + .20), (.035, y0 + .22), (.035, y0 + .29), (0, y0 + .31)], e0, e1, CREAM)
        q.run("MOULD", [(0, y1 - k), (k * .35, y1 - k * .7), (k * .9, y1 - k * .55), (k, y1 - .10)], e0, e1, CREAM); q.run("MOSS", [(k, y1 - .10), (k, y1), (0, y1 + .05)], e0, e1, CREAM)
    T("MOSS", [w.p(c - hw, y1 + .05, 0), w.p(c + hw, y1 + .05, 0), w.p(c + hw, y1 + .05, dep), w.p(c - hw, y1 + .05, dep)], mul(CREAM, .9), UP, w.u)
    return f


def main_portico(w, c):
    global OBJ
    OBJ = "DaVinci_Portico"; L = Y_L; hw, r, sp, top = 2.78, 1.50, L + 3.42, L + 5.50; din = -.62; cx = 2.30
    arched_wall(w, c, hw, L, top, r, sp, .22); archivolt(w, c, r, .34, sp, L, .22, .30, din)
    for s in (-1, 1): T("TERRA", [w.p(c + s * hw, L - .6, 0), w.p(c + s * hw, L - .6, .22), w.p(c + s * hw, top, .22), w.p(c + s * hw, top, 0)], CREAM, w.u * s)
    # --- door screen: slate double doors, leaded sidelights, and the big fanlight above the transom beam
    d, t0, t1 = din, L + 2.28, L + 2.78; n = 14; A = [(c - r * math.cos(math.pi * i / n), sp + r * math.sin(math.pi * i / n)) for i in range(n + 1)]
    glass([w.p(u, v, d - .05) for u, v in ((c - r, t1), (c + r, t1))] + [w.p(u, v, d - .05) for u, v in A[::-1]], w.n)
    w.b("PAINT", c - r, c + r, t0, t1, d - .06, d + .05, FRAME, ends=False, bottom=True); w.b("PAINT", c - r, c + r, t1 - .10, t1, d + .05, d + .11, FRAME, ends=False, bottom=True); S("NUM", w.r(c - .16, c + .16, t0 + .14, t0 + .27, d + .056))
    chord = lambda y: math.sqrt(max(r * r - max(y - sp, 0) ** 2, 0)); rise = lambda x: sp + math.sqrt(max(r * r - x * x, 0))
    for x in (-1.0, 1.0): w.b("PAINT", c + x - .09, c + x + .09, L, rise(1.09), d - .06, d + .06, FRAME, top=False)
    for i in range(1, 9): x = -.91 + 1.82 * i / 9; w.q("PAINT", c + x - .013, c + x + .013, t1, rise(x), d - .030, mul(FRAME, .8))
    for i in range(1, 8):
        y = t1 + (L + 4.92 - t1) * i / 8; x = chord(y); w.q("PAINT", c - x, c + x, y - .012, y + .012, d - .026, mul(FRAME, .8))
    for s in (-1, 1):
        a, b = sorted((c + s * 1.09, c + s * r)); w.q("PAINT", a, b, L, L + .32, d, FRAME); glass(w.r(a, b, L + .32, t0, d - .05), w.n); w.q("PAINT", (a + b) / 2 - .012, (a + b) / 2 + .012, L + .32, rise(1.30), d - .028, mul(FRAME, .8))
        for i in range(1, 7): y = L + .32 + (t0 - L - .32) * i / 7; w.q("PAINT", a, b, y - .011, y + .011, d - .024, mul(FRAME, .8))
        w.q("PAINT", *sorted((c + s * (r - .05), c + s * r)), L, sp, d - .005, FRAME)
    for a, b in ((-.91, -.008), (.008, .91)): door_leaf(w, c + a, c + b, L + .02, t0, d - .02, SLATE)
    for s in (-1, 1): w.b("METAL", c + s * .085 - .03, c + s * .085 + .03, L + .92, L + 1.26, d - .02, d + .03, BRONZE, bottom=True)
    # --- columns, inscription, balcony balustrade
    for s in (-1, 1): column(w, c + s * cx, .90, L, top, .42)
    y1 = top + 1.22; dep = 1.34; f = entablature(w, c, hw + .04, top, y1, dep); m = f.L / 2
    S("INSCR", f.r(m - 2.36, m + 2.36, top + .33, top + .80, .012)); [f.b("MOULD", a, b, lo, hi, 0, .03, CREAM, bottom=True) for a, b, lo, hi in ((m - 2.46, m + 2.46, top + .80, top + .84), (m - 2.46, m + 2.46, top + .29, top + .33))]
    yb = y1 + .05; h = .82; P = lambda x, dd: w.p(c + x, 0, dd); D = dep - .22
    for s in (-1, 1): q = P(s * 2.52, D); pier(q[0], q[2], yb, yb + h + .08, .46, True)
    f.b("TERRA", m - .95, m + .95, yb, yb + h, -.36, -.10, CREAM)
    for a, b in ((-2.29, -.95), (.95, 2.29)):
        A0, B0 = P(a, D), P(b, D); beam("MOSS", A0 + UP * (yb + h), B0 + UP * (yb + h), .26, .12, CREAM, "e"); beam("MOSS", A0 + UP * (yb + .13), B0 + UP * (yb + .13), .26, .13, CREAM, "be")
        for i in range(4): q = A0 + (B0 - A0) * (i + .5) / 4; baluster(q + UP * (yb + .13), h - .25, 1.15)
    for s in (-1, 1):
        A0, B0 = P(s * 2.52, D - .23), P(s * 2.52, .05); beam("MOSS", A0 + UP * (yb + h), B0 + UP * (yb + h), .26, .12, CREAM, "be"); beam("MOSS", A0 + UP * (yb + .13), B0 + UP * (yb + .13), .26, .13, CREAM, "be")
        for i in range(2): q = A0 + (B0 - A0) * (i + .5) / 2; baluster(q + UP * (yb + .13), h - .25, 1.15)
    q = w.p(c, L + 4.05, -.16); tube("STEEL", q + UP * .30, q + UP * .84, .015, .015, 4, BLACK); lathe(None, q, [(.03, 0), (.16, .07), (.19, .17), (.11, .27), (.05, .31)], 9, sw="warm")       # schoolhouse pendant
    S("NOTICE", w.r(c + 2.95, c + 3.27, Y_WT + .1, Y_WT + .52, .012)); S("ACCESS", w.r(c - 3.28, c - 2.98, Y_WT - .72, Y_WT - .42, .012))
    stair(w, c, Y_L, 0, STAIR_D, RISERS, STAIR_RUN, 3.55, 4.60, 6)
    OBJ = "DaVinci_Building"


def side_portico(w, c, columns, tag):
    """Street entrances beside each wing (columns) and the plainer pair beside the gym (flat piers)."""
    global OBJ
    OBJ = "DaVinci_Portico"; x, z = w.xz(c, 2.2); L = max(g(x, z), g(*w.xz(c, .2))) + PAD + (5 * .155 if columns else 2 * .15); n = 5 if columns else 2
    hw, r, h = (1.62, .96, 3.70) if columns else (1.45, .95, 3.10); top = L + h; sp = top - r - .42; din = -.40; door = L + 2.16
    if columns: arched_wall(w, c, hw, L - .2, top, r, sp, .16, 8); archivolt(w, c, r, .22, sp, L, .16, .22, din, 8)
    else:
        for s in (-1, 1): w.b("TERRA", *sorted((c + s * .95, c + s * hw)), L - .4, top, din, .22, CREAM)
        sp = top
    for s in (-1, 1): T("TERRA", [w.p(c + s * hw, L - .7, 0), w.p(c + s * hw, L - .7, .16), w.p(c + s * hw, top, .16), w.p(c + s * hw, top, 0)], CREAM, w.u * s)
    w.b("PAINT", c - r, c + r, door, door + .22, din - .05, din + .05, FRAME, ends=False, bottom=True)
    for a, b in ((-r + .02, -.006), (.006, r - .02)): door_leaf(w, c + a, c + b, L + .02, door, din - .02, SLATE if columns else GREEN)
    if columns:
        A = [(c - r * math.cos(math.pi * i / 8), sp + r * math.sin(math.pi * i / 8)) for i in range(9)]; glass([w.p(u, v, din - .04) for u, v in ((c - r, door + .22), (c + r, door + .22))] + [w.p(u, v, din - .04) for u, v in A[::-1]], w.n)
        for i in range(1, 7): x = -r + 2 * r * i / 7; w.q("PAINT", c + x - .013, c + x + .013, door + .22, sp + math.sqrt(r * r - x * x), din - .02, FRAME)
        for i in (1, 2): y = door + .22 + i * .36; x = math.sqrt(max(r * r - max(0, y - sp) ** 2, 0)); w.q("PAINT", c - x, c + x, y - .012, y + .012, din - .016, FRAME)
        for s in (-1, 1): column(w, c + s * 1.34, .55, L, top, .25, 8)
        f = entablature(w, c, hw + .04, top, top + .80, .84, .24); m = f.L / 2
        f.b("TERRA", m - 1.50, m + 1.50, top + .85, top + 1.40, -.50, -.18, CREAM); f.b("MOULD", m - 1.60, m + 1.60, top + 1.34, top + 1.45, -.52, -.10, CREAM, bottom=True); S("SHIELD", f.r(m - .42, m + .42, top + .86, top + 1.50, -.085)); f.b("MOULD", m - .36, m + .36, top + .86, top + 1.45, -.18, -.10, CREAM)
        d1, run = 1.45, n * .32
    else:
        glass(w.r(c - r, c + r, door + .22, top - .05, din - .04), w.n); [w.q("PAINT", c - r + 2 * r * i / 6 - .013, c - r + 2 * r * i / 6 + .013, door + .22, top, din - .02, FRAME) for i in range(1, 6)]
        f = entablature(w, c, hw + .06, top, top + .72, .30, .22); m = f.L / 2; f.b("TERRA", m - 1.2, m + 1.2, top + .77, top + 1.12, -.25, -.02, CREAM); d1, run = 1.25, n * .32
        S("HALL", w.r(c - 1.3, c + 1.3, L, top, -2.0), sub=(.2, 0, .8, .9)); T("FLOOR", [w.p(c - 1.3, L, 0), w.p(c + 1.3, L, 0), w.p(c + 1.3, L, -2), w.p(c - 1.3, L, -2)], WHITE, UP); T("CEIL", [w.p(c - 1.3, top, din), w.p(c + 1.3, top, din), w.p(c + 1.3, top, -2), w.p(c - 1.3, top, -2)], WHITE, -UP)
    stair(w, c, L, 0, d1, n, run, 1.62 if columns else 1.55, 1.78 if columns else 1.55, 2 if columns else 0)
    OBJ = "DaVinci_Building"


def stair(w, c, L, d0, d1, n, run, h0, h1, bal):
    """Landing, risers that splay from h0 to h1, cheek walls with balustrades, and the walkable colliders."""
    foot = g(*w.xz(c, d1 + run)) + PAD; rise = (L - foot) / n; tr = run / n
    T("STEP", [w.p(c - h0, L, d0 - .7), w.p(c + h0, L, d0 - .7), w.p(c + h0, L, d1), w.p(c - h0, L, d1)], WHITE, UP, w.u)
    for i in range(n):
        y1, y0 = L - i * rise, L - (i + 1) * rise; d = d1 + i * tr; a, b = (h0 + (h1 - h0) * (i + k) / n for k in (0, 1)); T("STEP", [w.p(c - a, y0 - .02, d), w.p(c + a, y0 - .02, d), w.p(c + a, y1, d), w.p(c - a, y1, d)], mul(WHITE, .80), w.n)
        if i < n - 1: T("STEP", [w.p(c - a, y0, d), w.p(c + a, y0, d), w.p(c + b, y0, d + tr), w.p(c - b, y0, d + tr)], WHITE, UP, w.u)
    lo = max(foot - .7, Y_SKIRT + .2); t = .34
    for s in (-1, 1):
        P = lambda x, y, d: w.p(c + s * x, y, d)
        beam("TERRA", P(h0 + .17, L + .22, d0 + .02), P(h0 + .17, L + .22, d1 + .1), t, L + .22 - lo, CREAM, "be")        # landing edge
        beam("TERRA", P(h0 + .17, L + .22, d1), P(h1 + .17, foot + .34, d1 + run), t, 0, CREAM, "be" if bal else "b", lo)          # raking cheek, buried at the foot
        if bal:
            big = bal > 3; ped = .74 if big else .50; H = 1.02 if big else .86; u0, u1 = P(h0 + .17, 0, d1 + .05), P(h1 + .17, 0, d1 + run + .05); pier(u0[0], u0[2], lo + .2, L + H + .10, ped); pier(u1[0], u1[2], lo + .2, foot + H + .16, ped)
            A, B = P(h0 + .17, L + .22, d1 + ped * .5), P(h1 + .17, foot + .34, d1 + run - ped * .45); hh = H - .36
            beam("MOULD", A + UP * (hh + .14), B + UP * (hh + .14), t, .14, CREAM, "e")
            for i in range(bal): q = A + (B - A) * (i + .5) / bal; baluster(q - UP * .03, hh + .05, 1.1)
            A, B = P(h0 + .17, L + .22, d0 + .06), P(h0 + .17, L + .22, d1 - ped * .35); beam("MOULD", A + UP * (hh + .14), B + UP * (hh + .14), t, .14, CREAM, "e")
            k = 3 if big else 1
            for i in range(k): q = A + (B - A) * (i + .5) / k; baluster(q - UP * .02, hh + .04, 1.1)
        if bal > 3:                                     # galvanised pipe rails
            a, b = P(h0 - .30, L + .92, d1 - .25), P(h1 - .42, foot + .92, d1 + run + .05); tube("METAL", a, b, .024, .024, 4, GALV); tube("METAL", a - UP * .92, a, .024, .024, 4, GALV); tube("METAL", b - UP * .96, b, .024, .024, 4, GALV); m = (a + b) / 2; tube("METAL", m - UP * .95, m, .024, .024, 4, GALV)
        mid = P(h0 + .17, 0, (d0 + d1) / 2); R = np.c_[w.u, UP, w.n]; mark("BOX", (mid[0], (lo + L + 1.0) / 2, mid[2]), R, (t, L + 1.0 - lo, d1 - d0))
        a, b = P(h0 + .17, 0, d1), P(h1 + .17, 0, d1 + run + .2); v = unit(b - a); side = unit(np.cross(UP, v)); m = (a + b) / 2; top = (L + foot) / 2 + .8; mark("BOX", (m[0], (lo + top) / 2, m[2]), np.c_[side, UP, v], (t, top - lo, float(np.linalg.norm(b - a))))
    a, b = w.p(c, L, d0 - .3), w.p(c, L, d1 + .02); slab(a, b, 2 * h0); slab(w.p(c, L, d1), w.p(c, foot, d1 + run), h0 + h1)
    STAIRS.append((w, c, L, foot, d0, d1, run))


STAIRS = []


# ------------------------------------------------------------------------------------------------ wings, rear, auditorium, gym
def build_wings():
    """Six paired windows a floor on the outer faces; north and south ends are blank brick, the north ones with a framed panel."""
    for side in (1, -1):
        x0, x1, z0, z1, xi = (XE0, XE1, ZE0, ZE1, XE0S) if side > 0 else (XW1, XW0, ZW0, ZW1, XW1)
        w = Wall((x1, z1), (x1, z0)) if side > 0 else Wall((x1, z0), (x1, z1)); L = w.L; C = [L * f + s * PAIR for f in (.172, .5, .828) for s in (-1, 1)]; H = []
        for lv, (a, b) in enumerate(LEVELS):
            for i, c in enumerate(C): H.append(window(w, c, a, b, blind=blind_for(i * 7 + lv * 2 + side), cols=3 if lv else 2, lite=lv == 0))
            for k in range(2): room(w, .25 + (L - .5) * k / 2, .25 + (L - .5) * (k + 1) / 2, *STOREY[lv], f"CLASS{(lv + k * 2 + (side > 0)) % 4}", 5.4)
            if lv: vent(w, L * .172, a - .55); vent(w, L * .5, a - .55)
        north = Wall((x1, z0), (x0, z0)) if side > 0 else Wall((x0, z0), (x1, z0)); south = Wall((xi, z1), (x1, z1)) if side > 0 else Wall((x1, z1), (xi, z1))
        nin = Wall((x0, z0), (x0, 0)) if side > 0 else Wall((x0, 0), (x0, z0)); sin = Wall((xi, ZB), (xi, z1)) if side > 0 else Wall((xi, z1), (xi, ZB))
        for q, e0, e1, hs in ((w, 1, 1, H), (north, 1, 1, []), (south, 1, 1, []), (nin, 1 if side > 0 else -1, -1 if side > 0 else 1, []), (sin, -1 if side > 0 else 1, 1 if side > 0 else -1, [])):
            skin(q, hs, Y_PL - .1, Y_BAR - .25); entab(q, e0, e1, Y_BAR, 0 if q is sin else 1.0); parapet(q, e0, e1, Y_BAR, Y_ROOF); plinth(q, e0, e1)
        for d, k in ((.85, .24), (1.30, .12)):          # the framed panel, two bands of bricks on end
            a, b, lo, hi = d, north.L - d, 47.25 + d, 55.75 - d * .8
            for r in ((a, b, lo, lo + k), (a, b, hi - k, hi), (a, a + k, lo + k, hi - k), (b - k, b, lo + k, hi - k)): north.b("SOLDIER", *r, 0, .035, mul(WHITE, .86), bottom=True)


def build_rear():
    """Courtyard side of the bar: short triple lights to the upper corridor, sashes below, a thin cornice."""
    for x0, x1, e0, e1, low in ((XW1, XC0, -1, 0, 5.4), (XC1, XE0S, 0, -1, 0)):
        w = Wall((x0, ZB), (x1, ZB)); n = 5; H = []; p = (w.L - 3.0) / n; C = [1.5 + p * (i + .5) for i in range(n)]
        for i, c in enumerate(C):
            H += [window(w, c, 53.75, U_HEAD, 2.3, 3, 2, (2,), lite=True, lintel=False), window(w, c, M_SILL + .1, M_HEAD, 2.2, 2, 2, (2, 2), blind=blind_for(i * 3 + 1), lite=True)]
            if c > low and i % 2 == 0: H.append(window(w, c, B_SILL, B_HEAD, 2.2, 2, 2, (2, 2), lite=True))
        skin(w, H, Y_PL - .1, Y_BAR - .25); entab(w, e0, e1, Y_BAR, 0); parapet(w, e0, e1, Y_BAR, Y_ROOF); plinth(w, e0, e1)
        q = Wall((XC0, ZB), (XA0, ZB)) if x0 == XW1 else Wall((XA1, ZB), (XC1, ZB)); skin(q, [], Y_CROOF, Y_BAR - .25); entab(q, 0, 0, Y_BAR, 0); parapet(q, 0, 0, Y_BAR, Y_ROOF)       # over the side corridor, up to the auditorium
        for lv, pic in enumerate(("CAFE", "HALL", "HALL")):
            for k in range(3): room(w, .2 + (w.L - .4) * k / 3, .2 + (w.L - .4) * (k + 1) / 3, *STOREY[lv], pic, 3.3, 1, sides=k == 1)


def build_auditorium():
    for side in (1, -1):
        x, xa = (XC1, XA1) if side > 0 else (XC0, XA0)
        w = Wall((x, ZC), (x, ZB)) if side > 0 else Wall((x, ZB), (x, ZC)); H = [window(w, w.L * f, a, b, 1.9, 2, 2, (2, 2), lite=True) for f in (.27, .73) for a, b in LEVELS[:2]]
        skin(w, H, Y_PL - .1, Y_COR - .2); w.run("MOULD", [(0, Y_COR - .25), (.07, Y_COR - .2), (.07, Y_COR)], -1, -1, CREAM); parapet(w, -1, -1, Y_COR, Y_CROOF, .25); plinth(w, -1, -1)
        for a, b in STOREY[:2]: room(w, .2, w.L - .2, a, b, "HALL", 1.5, 1)
        # the tall box above: blank over the other roofs, three curtained windows over the corridor
        w = Wall((xa, ZA1), (xa, ZA0)) if side > 0 else Wall((xa, ZA0), (xa, ZA1)); u = (lambda z: ZA1 - z) if side > 0 else (lambda z: z - ZA0); m0, m1 = sorted((u(ZC), u(ZB)))
        H = [window(w, m0 + (m1 - m0) * f, 52.75, 55.95, 2.3, 2, 2, (2, 2, 2)) for f in (.2, .5, .8)]; skin(w, H, Y_CROOF, Y_AUD - .25, m0, m1); lo = (Y_GROOF, Y_ROOF) if side > 0 else (Y_ROOF, Y_GROOF); skin(w, [], lo[0], Y_AUD - .25, 0, m0); skin(w, [], lo[1], Y_AUD - .25, m1, w.L)
        entab(w, 1, 1, Y_AUD, 0); parapet(w, 1, 1, Y_AUD, Y_AROOF); room(w, m0 + .1, m1 - .1, 51.7, 56.9, "AUD", 5.0, 1)
    for w, lo in ((Wall((XA1, ZA0), (XA0, ZA0)), Y_ROOF), (Wall((XA0, ZA1), (XA1, ZA1)), Y_GROOF)): skin(w, [], lo, Y_AUD - .25); entab(w, 1, 1, Y_AUD, 0); parapet(w, 1, 1, Y_AUD, Y_AROOF)


def steel_window(w, c, v0, v1, W): return window(w, c, v0, v1, W, 1, 5, (3, 3), col=srgb(206, 200, 186))


def build_gym():
    """South block: big steel windows, the boiler chimney, and a stair shoulder with its own door on either side."""
    w = Wall((XG0, ZG), (XG1, ZG)); L = w.L; m = 11.50; C = (3.1, 7.1, L - 7.1, L - 3.1); H = [steel_window(w, c, 48.9, 53.1, 2.9) for c in C] + [window(w, c, 44.25, 46.35, 2.6, 1, 5, (1, 1), col=srgb(206, 200, 186), lite=True) for c in C]
    skin(w, H, Y_PL - .1, Y_GYM - .25); entab(w, 1, 1, Y_GYM, 0); parapet(w, 1, 1, Y_GYM, Y_GROOF); plinth(w, 1, 1)
    d0 = .26; gz0, gz1 = 47.3, 54.9; S("GYM", w.r(.3, L / 2, gz0, gz1, -7.0)); S("GYM", w.r(L / 2, L - .3, gz0, gz1, -7.0))
    T("FLOOR", [w.p(.3, gz0, -d0), w.p(L - .3, gz0, -d0), w.p(L - .3, gz0, -7), w.p(.3, gz0, -7)], srgb(240, 206, 150), UP); T("CEIL", [w.p(.3, gz1, -d0), w.p(L - .3, gz1, -d0), w.p(L - .3, gz1, -7), w.p(.3, gz1, -7)], WHITE, -UP)
    for s in (-1, 1): S("GYM", [w.p(m + s * .05, v, d) for d, v in (((-7, gz0), (-.3, gz0), (-.3, gz1), (-7, gz1)) if s < 0 else ((-.3, gz0), (-7, gz0), (-7, gz1), (-.3, gz1)))])
    for i in range(3): E("warm", w.r(1, L - 1, gz1 - .5, gz1 - .38, -1.5 - 2 * i), w.n)
    room(w, .3, L - .3, F1, F2 - .2, "CAFE", 4.0, 1)
    for s, u in ((-1, m - 2.15), (1, m + 2.15)): w.b("LOUVER", u - .38, u + .38, 48.9, 51.7, 0, .05, FRAME, bottom=True)
    # chimney breast and stack
    for q, e0, e1 in ((Wall(w.xz(m - 1.6, .8), w.xz(m + 1.6, .8)), 1, 1), (Wall(w.xz(m - 1.6, 0), w.xz(m - 1.6, .8)), -1, 1), (Wall(w.xz(m + 1.6, .8), w.xz(m + 1.6, 0)), 1, -1)):
        skin(q, [], Y_PL - .1, Y_GYM - .25); entab(q, e0, e1, Y_GYM, 0); parapet(q, e0, e1, Y_GYM, Y_GROOF); plinth(q, e0, e1)
    cx, cz = w.xz(m, -.05); box("BRICK", (cx, (Y_GROOF + 58.75) / 2, cz), (1.62, 58.75 - Y_GROOF, 1.5), WHITE); [box("MOULD", (cx, y, cz), (1.62 + o, h, 1.5 + o), c, skip="") for y, h, o, c in ((57.25, .12, .12, CREAM), (58.35, .50, .10, CREAM), (58.68, .22, .30, mul(CREAM, .7)))]; box("STEEL", (cx, 58.80, cz), (1.1, .06, 1.0), BLACK)
    for side in (1, -1):
        gx, x = (XG1, XS1) if side > 0 else (XG0, XS0)
        q = Wall((gx, ZG), (gx, ZS1)) if side > 0 else Wall((gx, ZS1), (gx, ZG)); skin(q, [steel_window(q, q.L / 2, 48.9, 53.1, 2.9)], Y_PL - .1, Y_GYM - .25); e = (1, -1) if side > 0 else (-1, 1); entab(q, *e, Y_GYM, 0); parapet(q, *e, Y_GYM, Y_GROOF); plinth(q, *e); q.skin("PLASTER", .27, q.L - .02, gz0, gz1, [(q.L / 2 - 1.45, q.L / 2 + 1.45, 48.9, 53.1)], -.26, WHITE, True)
        s = Wall((gx, ZS1), (x, ZS1)) if side > 0 else Wall((x, ZS1), (gx, ZS1)); c = s.L / 2; e = (-1, 1) if side > 0 else (1, -1); H = [window(s, c, 49.15, 52.65, 2.2, 3, 2, (2, 2), .76), (c - .95, c + .95, Y_PL - .1, 47.0)]
        skin(s, H, Y_PL - .1, Y_GYM - .25); entab(s, *e, Y_GYM); parapet(s, *e, Y_GYM, Y_GROOF); s.b("MOULD", 0, s.L, 48.72, 49.0, 0, .08, CREAM, ends=False); room(s, .2, s.L - .2, F2 + 1.0, 54.2, "HALL", 3.0, 1, (.1, 0, .6, 1))
        for a, b in ((0, c - 1.5), (c + 1.5, s.L)): plinth(Wall(s.xz(a), s.xz(b)), 0, 0)
        s.q("CONC", c - 1.5, c + 1.5, Y_SKIRT, Y_PL - .1, .02); side_portico(s, c, False, "GYM")
        q = Wall((x, ZS1), (x, ZS0)) if side > 0 else Wall((x, ZS0), (x, ZS1)); u = (lambda z: ZS1 - z) if side > 0 else (lambda z: z - ZS0)
        H = [window(q, u(43.2), a, b, .95, 1, 3, (2, 2)) for a, b in ((49.6, 51.4), (52.3, 54.1)) + (((45.0, 46.6),) if side < 0 else ())]; skin(q, H, Y_PL - .1, Y_GYM - .25); entab(q, 1, 1, Y_GYM); parapet(q, 1, 1, Y_GYM, Y_GROOF); plinth(q, 1, 1)
        a, b = H[0][:2]; q.q("PLASTER", a - .3, b + .3, 44.5, 54.5, -.9, mul(WHITE, .9))    # lit stair wall behind the slit windows
        n = Wall((x, ZS0), (XA1, ZS0)) if side > 0 else Wall((XA0, ZS0), (x, ZS0)); e = (1, 0) if side > 0 else (0, 1); skin(n, [], Y_PL - .1, Y_GYM - .25); entab(n, *e, Y_GYM, 0); parapet(n, *e, Y_GYM, Y_GROOF); plinth(n, *e)


def portable(x0, x1, z0, z1, gables, metal, faces):
    """Wooden classroom: lap siding, green ribbon windows, low gables facing north and south."""
    y0 = min(g(x, z) for x in (x0, x1) for z in (z0, z1)) - .5; yf = max(g(x, z) for x in (x0, x1) for z in (z0, z1)) + .35; yt = yf + 2.95; W = (x1 - x0) / gables; rise = W * .17
    for k, (p, q) in {"s": ((x0, z1), (x1, z1)), "n": ((x1, z0), (x0, z0)), "e": ((x1, z1), (x1, z0)), "w": ((x0, z0), (x0, z1))}.items():
        w = Wall(p, q); H = []
        for u, units in faces.get(k, ()):
            H.append(window(w, u, yf + .95, yf + 2.55, units * .98 + .12, units, 2, (2, 2), col=GREEN, lintel=False, sill=False, brick="SIDING", lite=True))
        w.skin("SIDING", 0, w.L, y0, yt, H, 0, SIDE); w.b("PAINT", 0, .12, y0, yt, 0, .03, mul(SIDE, 1.15), top=False); w.b("PAINT", w.L - .12, w.L, y0, yt, 0, .03, mul(SIDE, 1.15), top=False)
        if H: room(w, max(.2, min(h[0] for h in H) - .4), min(w.L - .2, max(h[1] for h in H) + .4), yf, yt - .1, "CLASS3", 1.6, 1)
        if k in "sn":
            for i in range(gables):
                a = W * i; w.face("SIDING", [(a, yt), (a + W, yt), (a + W / 2, yt + rise)], 0, SIDE); w.b("LOUVER", a + W / 2 - .3, a + W / 2 + .3, yt + .35, yt + .75, 0, .04, mul(SIDE, 1.2), bottom=True)
    o = .35; sl = rise / (W / 2)
    for i in range(gables):
        xm = x0 + W * (i + .5)
        for s in (-1, 1):
            xe = xm + s * (W / 2 + (o if (i == 0 and s < 0) or (i == gables - 1 and s > 0) else 0)); ye = yt + rise - abs(xe - xm) * sl + .08
            T("RIB" if metal else "ROOF", [(xm, yt + rise + .08, z0 - o), (xm, yt + rise + .08, z1 + o), (xe, ye, z1 + o), (xe, ye, z0 - o)], srgb(206, 210, 204) if metal else mul(WHITE, .62), UP, (0, 0, 1))
            for z, n in ((z0 - o, (0, 0, -1)), (z1 + o, (0, 0, 1))): T("PAINT", [(xm, yt + rise - .12, z), (xe, ye - .20, z), (xe, ye, z), (xm, yt + rise + .08, z)], GREEN if metal else SIDE, n)
            T("PLASTER", [(xm, yt + rise - .10, z0 - o), (xm, yt + rise - .10, z1 + o), (xe, ye - .18, z1 + o), (xe, ye - .18, z0 - o)], srgb(110, 116, 108), -UP)
            if (i == 0 and s < 0) or (i == gables - 1 and s > 0): T("METAL", [(xe, ye - .20, z0 - o), (xe, ye - .20, z1 + o), (xe, ye, z1 + o), (xe, ye, z0 - o)], GALV, (s, 0, 0))
    block(x0, x1, y0, yt, z0, z1)


def build_annexes():
    portable(*PE, 1, True, {"e": ((7.1, 8),), "s": ((2.4, 1), (7.2, 2))}); portable(*PW, 2, False, {"w": ((6.2, 7),), "s": ((11.5, 2),), "e": ((6.2, 4),)})
    x0, x1, z0, z1 = LINK; y0, y1 = g(x0, z1) - .6, g(x0, z1) + 3.1
    for p, q in (((x1, z1), (x1, z0)),): w = Wall(p, q); w.q("SIDING", 0, w.L, y0, y1, 0, SIDE); door_leaf(w, 2.0, 2.95, y0 + .9, y0 + 3.0, .02, GREEN); w.b("PAINT", 1.9, 2.0, y0 + .9, y0 + 3.1, 0, .05, WHITEP); w.b("PAINT", 2.95, 3.05, y0 + .9, y0 + 3.1, 0, .05, WHITEP)
    w = Wall((x0, ZW1), (x0, z1)); w.q("SIDING", 0, w.L, y0, y1, 0, SIDE)
    T("ROOF", [(x0 - .2, y1 + .12, z0), (x1 + .25, y1 + .12, z0), (x1 + .25, y1 + .12, z1), (x0 - .2, y1 + .12, z1)], WHITE, UP)
    for a, b, n in (((x1 + .25, z0), (x1 + .25, z1), (1, 0, 0)), ((x0 - .2, ZW1), (x0 - .2, z1), (-1, 0, 0))): T("METAL", [(a[0], y1 - .1, a[1]), (b[0], y1 - .1, b[1]), (b[0], y1 + .12, b[1]), (a[0], y1 + .12, a[1])], GALV, n)
    block(x0, x1, y0, y1, z0, z1)


# ------------------------------------------------------------------------------------------------ roofs
def ortho(px, py, lean=5.6):
    """Pixel of the 2024 orthophoto (1800 x 1468, 125 m across) -> building frame, taking out the lean of a 13 m roof."""
    return local((-1455 + px * 125 / 1800 - lean, -1561 + (py - 734) * .09888 + 1.9))


def deck(x0, x1, z0, z1, y, k=1.0): T("ROOF", [(x0, y, z0), (x1, y, z0), (x1, y, z1), (x0, y, z1)], mul(WHITE, k), UP)


def unit_box(x, z, y, w, d, h, kind="curb"):
    """Rooftop plant: cabinet, louvred end, or a capped exhaust fan."""
    box("METAL", (x, y + .1 + h / 2, z), (w, h + .2, d), GALV if kind != "curb" else mul(GALV, .9))
    if kind == "hvac":
        for s in (-1, 1): T("LOUVER", [(x - w * .42, y + .35, z + s * (d / 2 + .012)), (x + w * .42, y + .35, z + s * (d / 2 + .012)), (x + w * .42, y + .1 + h, z + s * (d / 2 + .012)), (x - w * .42, y + .1 + h, z + s * (d / 2 + .012))], GREYB, (0, 0, s))
        lathe("STEEL", (x, y + .2 + h, z), [(min(w, d) * .34, 0), (min(w, d) * .36, .14), (min(w, d) * .30, .16), (.01, .12)], 8, STEEL)
    elif kind == "fan": lathe("METAL", (x, y + .2 + h, z), [(.16, 0), (.16, .12), (.44, .16), (.40, .34), (.002, .44)], 8, GALV)


def build_roof():
    global OBJ
    OBJ = "DaVinci_Roof"; t = .30
    deck(XW0 + t, XE1 - t, t, ZB - t, Y_ROOF); deck(XW0 + t, XW1 - t, ZW0 + t, t, Y_ROOF); deck(XE0 + t, XE1 - t, ZE0 + t, t, Y_ROOF); deck(XW0 + t, XW1 - t, ZB - t, ZW1 - t, Y_ROOF); deck(XE0S + t, XE1 - t, ZB - t, ZE1 - t, Y_ROOF); deck(-XP + t, XP - t, ZP + .2, t, Y_ROOF)
    deck(XA0 + t, XA1 - t, ZA0 + t, ZA1 - t, Y_AROOF); deck(XA1, XC1 - .2, ZB, ZC, Y_CROOF, .9); deck(XC0 + .2, XA0, ZB, ZC, Y_CROOF, .9); deck(XS0 + t, XS1 - t, ZS0 + t, ZS1 - t, Y_GROOF); deck(XG0 + t, XG1 - t, ZS1 - t, ZG - t, Y_GROOF)
    d = ZG - .3; deck(-1.45 + .3, 1.75 - .3, d, d + .75, Y_GROOF)
    for px, py, w, dd, h, kind in ((400, 632, 1.2, 1.5, .8, "fan"), (462, 625, .9, .9, .5, "curb"), (511, 637, 1.7, .9, .45, "curb"), (633, 639, 3.0, .9, .45, "curb"), (723, 639, 1.9, .9, .45, "curb"), (769, 698, 1.0, 1.2, .6, "curb"), (903, 660, 1.5, .9, .5, "curb"), (1080, 660, 1.9, 1.0, .5, "curb"),
                                   (1147, 640, 1.9, .9, .45, "curb"), (1240, 627, 1.3, 1.1, .7, "fan"), (1335, 641, 3.6, .9, .45, "curb"), (1441, 629, 1.1, .9, .5, "curb"), (1505, 645, 1.2, 1.9, .7, "fan"), (1505, 702, 1.1, 1.3, .7, "curb"), (400, 695, 1.0, 1.3, .6, "curb")): x, z = ortho(px, py); unit_box(x, z, Y_ROOF, w, dd, h, kind)
    for px, py, w, dd, h in ((878, 866, 2.1, 2.4, 1.1), (1055, 862, 2.2, 1.6, 1.0)): x, z = ortho(px, py); unit_box(x, z, Y_AROOF, w, dd, h, "hvac")
    for px, py in ((773, 982), (1122, 982)): x, z = ortho(px, py); unit_box(x, z, Y_GROOF, 1.2, 2.2, .9, "hvac")
    for px, py, w in ((950, 966, 4.9), (822, 986, 3.6), (1075, 986, 3.6)):      # ridge skylights over the gym
        x, z = ortho(px, py); y = Y_GROOF; box("METAL", (x, y + .16, z), (w, .34, 2.1), GALV)
        for s in (-1, 1): T("PAINT", [(x - w / 2, y + .33, z + s * 1.0), (x + w / 2, y + .33, z + s * 1.0), (x + w / 2, y + .95, z), (x - w / 2, y + .95, z)], srgb(120, 150, 160), (0, .8, s)); T("METAL", [(x + s * w / 2, y + .33, z - 1), (x + s * w / 2, y + .33, z + 1), (x + s * w / 2, y + .95, z)], GALV, (s, 0, 0))
        for i in range(1, 4): beam("METAL", (x - w / 2 + w * i / 4, y + .38, z + 1.0), (x - w / 2 + w * i / 4, y + .99, z), .05, .04, WHITEP, "be")
    for px, py in ((880, 597), (1025, 597), (545, 600), (1372, 605), (345, 595), (1563, 607)): x, z = ortho(px, py); tube("METAL", (x, Y_ROOF - .02, z), (x, Y_ROOF + .55, z), .06, .06, 6, GALV, True)
    for px, py in ((900, 732), (1022, 732), (905, 820), (1022, 820)): x, z = ortho(px, py); tube("METAL", (x, Y_AROOF - .02, z), (x, Y_AROOF + .5, z), .07, .07, 6, GALV, True)


# ------------------------------------------------------------------------------------------------ site
SIDEWALK = -13.15                                       # back edge of the Everett sidewalk


def walkway(x0, x1, z0, z1, flare=0.0):
    """Concrete walk from the stair foot (z0) out to the sidewalk (z1), easing from PAD to the sidewalk's +0.26 m."""
    n = 3; h = lambda x, z, t: g(x, z) + PAD + (.26 - PAD) * t
    R = [(z0 + (z1 - z0) * i / n, i / n) for i in range(n + 1)]; w = lambda t: flare * max(0, 1 - 2.2 * t); X = lambda t: [x0 - w(t), (x0 + x1) / 2, x1 + w(t)]
    for (a, s), (b, t) in zip(R, R[1:]):
        P, Q = X(s), X(t)
        for i in range(2): T("WALK", [(P[i], h(P[i], a, s), a), (P[i + 1], h(P[i + 1], a, s), a), (Q[i + 1], h(Q[i + 1], b, t), b), (Q[i], h(Q[i], b, t), b)], WHITE, UP)
        for i in (0, 2): T("CONC", [(P[i], h(P[i], a, s) - .4, a), (Q[i], h(Q[i], b, t) - .4, b), (Q[i], h(Q[i], b, t), b), (P[i], h(P[i], a, s), a)], WHITE, (i - 1, 0, 0))
        xm = (x0 + x1) / 2; slab((xm, h(xm, a, s), a), (xm, h(xm, b, t), b), x1 - x0 + w(s) + w(t), t=.25)


def bike_loop(x, z, r=.30, h=.88):
    y = g(x, z) + PAD; P = [(-r, 0), (-r, h - r)] + [(-r * math.cos(a), h - r + r * math.sin(a)) for a in (math.pi / 3, 2 * math.pi / 3)] + [(r, h - r), (r, 0)]
    for (a, b), (c, d) in zip(P, P[1:]): tube("METAL", (x + a, y + b, z), (x + c, y + d, z), .03, .03, 4, GALV)


def both(region, pts, d):
    """Picture on both sides of a thin sheet; d: half thickness along its normal. Each side reads correctly."""
    P = [V(*p) for p in pts]; n = unit(normal(P)) * d; S(region, [p + n for p in P]); S(region, [p - n for p in (P[1], P[0], P[3], P[2])])


def flag(region, x, y, z, W, H):
    """Cloth in a light breeze: five bays, both faces."""
    n = 5; w = lambda t: (x + W * t, .16 * t * math.sin(5.6 * t + .5), -.10 * t * t)
    for i in range(n):
        a, b = i / n, (i + 1) / n; (xa, za, ya), (xb, zb, yb) = w(a), w(b)
        for s in (1, -1):
            o = .006 * s; P = [(xa, y + ya - H, z + za + o), (xb, y + yb - H, z + zb + o), (xb, y + yb, z + zb + o), (xa, y + ya, z + za + o)]
            m = (a, 0, b, 1) if s > 0 else (b, 0, a, 1) if region == "FLAG_US" else (1 - b, 0, 1 - a, 1); S(region, P if s > 0 else [P[1], P[0], P[3], P[2]], sub=m)      # the canton stays at the hoist, lettering reads on both faces


def build_site():
    global OBJ
    OBJ = "DaVinci_Site"; z0 = Z_FOOT + .02; walkway(-4.35, 4.35, z0, SIDEWALK, .55)
    for w, c, L, foot, d0, d1, run in STAIRS:
        x, z = w.xz(c, d1 + run)
        if z < 0 and abs(x) > 20: walkway(x - 1.35, x + 1.35, z + .02, SIDEWALK)
    # painted school board on the lawn (2009 and 2015 photographs)
    x, z = 9.4, -8.9; y = g(x, z); W, H = 1.75, 1.0
    for s in (-1, 1): box("PAINT", (x + s * (W / 2 + .04), y + .75, z), (.09, 1.9, .09), BLACK)
    box("PAINT", (x, y + 1.10, z), (W, H + .10, .07), BLACK, skip=""); S("BOARD", [(x + W / 2 - .03, y + .62, z - .042), (x - W / 2 + .03, y + .62, z - .042), (x - W / 2 + .03, y + 1.58, z - .042), (x + W / 2 - .03, y + 1.58, z - .042)]); mark("PROP", (x, y + .8, z), None, (W + .2, 1.7, .25))
    for sx in (-1, 1):                                  # wave racks either side of the walk
        for i in range(4): bike_loop(sx * 5.55, -8.3 - i * .95)
        mark("PROP", (sx * 5.55, g(sx * 5.55, -9.7) + .5, -9.7), None, (.75, .95, 3.1))
    x, z = -3.25, ZP - 1.35; lathe("STEEL", (x, Y_L, z), [(.26, 0), (.29, .74), (.30, .77), (.25, .96), (.002, 1.06)], 9, GREYB); mark("PROP", (x, Y_L + .5, z), None, (.56, 1.0, .56))
    for i, (x, z, r, h) in enumerate(((7.1, -3.3, 2.0, 3.5), (-7.0, -3.3, 2.1, 3.4), (10.6, -2.6, 1.6, 2.5), (-10.9, -2.5, 1.6, 2.6), (15.4, -1.9, 1.35, 1.9), (-15.0, -1.9, 1.4, 2.1), (21.3, -1.8, 1.3, 1.8), (-21.6, -1.8, 1.3, 1.9), (28.2, -1.8, 1.35, 2.0), (-28.4, -1.8, 1.3, 1.8), (47.0, 9.8, 1.35, 2.1))): shrub(x, z, r, h, i + 3)
    if not BRIEF_ADDITIONS: return
    x, z = 5.9, -11.9; y = g(x, z); lathe("CONC", (x, y - .2, z), [(.42, 0), (.42, .38), (.34, .42), (.002, .44)], 10); tube("METAL", (x, y, z), (x, y + 9.2, z), .065, .035, 8, WHITEP); lathe("METAL", (x, y + 9.18, z), [(.03, 0), (.085, .06), (.085, .12), (.002, .19)], 8, srgb(206, 166, 70)); mark("POLE", (x, y, z), None, (.24, 9.2, .24))
    flag("FLAG_US", x + .05, y + 9.0, z, 1.85, 1.05); flag("FLAG_OR", x + .05, y + 7.75, z, 1.60, .92)
    for k, x in enumerate((-7.9, 12.4)):                # banner poles along the sidewalk
        z = -12.5; y = g(x, z); tube("STEEL", (x, y - .2, z), (x, y + 4.0, z), .05, .04, 7, BLACK, True); mark("POLE", (x, y, z), None, (.20, 4.0, .20))
        for j, s in enumerate((-1, 1)):
            a, b = x + s * .08, x + s * .74; lo, hi = sorted((a, b)); both(f"BANNER{2 * k + j}", [(hi, y + 2.22, z), (lo, y + 2.22, z), (lo, y + 3.87, z), (hi, y + 3.87, z)], .006)
            for v in (2.20, 3.89): tube("STEEL", (x, y + v, z), (b + s * .04, y + v, z), .018, .018, 4, BLACK)
    for i in range(4):                                  # student mural panels along the west lawn
        x, z = -10.2 - 2.15 * i, -10.6 + .12 * (i % 2); y = g(x, z); W, H = 1.72, 2.15
        for s in (-1, 1): box("STEEL", (x + s * (W / 2 + .05), y + 1.25, z), (.08, 2.9, .08), BLACK, skip="b")
        S(f"MURAL{i}", [(x + W / 2, y + .45, z - .03), (x - W / 2, y + .45, z - .03), (x - W / 2, y + .45 + H, z - .03), (x + W / 2, y + .45 + H, z - .03)]); S(f"MURAL{(i + 2) % 4}", [(x - W / 2, y + .45, z + .03), (x + W / 2, y + .45, z + .03), (x + W / 2, y + .45 + H, z + .03), (x - W / 2, y + .45 + H, z + .03)])
        for v in (.42, .45 + H): box("STEEL", (x, y + v, z), (W, .07, .08), BLACK, skip="ew")
        mark("PROP", (x, y + 1.35, z), None, (W + .2, 2.7, .22))


# ------------------------------------------------------------------------------------------------ colliders
def colliders():
    """Solid volumes: nobody walks inside, so each block of the building is one box. The door recess under the portico stays open."""
    lo = Y_SKIRT
    block(XW0, XW1, lo, Y_BAR, ZW0, ZW1); block(XE0, XE1, lo, Y_BAR, ZE0, 0); block(XE0S, XE1, lo, Y_BAR, 0, ZE1)
    block(XW1, XC0, lo, Y_BAR, 0, ZB); block(XC0, XC1, lo, Y_BAR, 0, ZB); block(XC1, XE0S, lo, Y_BAR, 0, ZB)
    block(-XP, -1.5, lo, Y_PAV, ZP, 0); block(1.5, XP, lo, Y_PAV, ZP, 0); block(-1.5, 1.5, lo, Y_PAV, ZP + .62, 0); block(-1.5, 1.5, Y_L + 5.0, Y_PAV, ZP, 0)
    block(XC0, XC1, lo, Y_COR, ZB, ZS0); block(XA0, XA1, Y_COR - .5, Y_AUD, ZA0, ZA1); block(XS0, XS1, lo, Y_GYM, ZS0, ZS1); block(XG0, XG1, lo, Y_GYM, ZS1, ZG); block(-1.45, 1.75, lo, Y_GYM, ZG, ZG + .8); block(-.66, .96, Y_GYM - .8, 58.8, ZG - .8, ZG + .7)
    for s in (-1, 1): mark("POLE", (s * 2.30, Y_L, ZP - .90), None, (.90, 5.5, .90))
    for w, c, L, foot, d0, d1, run in STAIRS:
        if abs(c) > 0 and d1 < 2 and w.n[2] < 0:
            for s in (-1, 1): mark("POLE", w.p(c + s * 1.34, L, .55), None, (.54, 3.7, .54))


def to_world():
    """Turn every vertex from the building frame into Godot world metres."""
    o = V(ORIGIN[0], 0, ORIGIN[1])
    for b in BUCKETS.values(): b.v = [tuple(p) for p in np.array(b.v) @ RW.T + o]


def build():
    build_front(); build_pavilion(); build_wings(); build_rear(); build_auditorium(); build_gym(); build_annexes(); build_roof(); build_site(); colliders(); to_world(); split_interior(); clean(); return check_geometry()


def split_interior():
    """Rooms, lamps and pictures behind the glass get their own node, so a runtime can fade them by distance."""
    for (o, m) in list(BUCKETS):
        if m == "DV_Interior": b = BUCKETS.pop((o, m)); t = BUCKETS.setdefault(("DaVinci_Interior", m), Bucket()); i = len(t.v); t.v += b.v; t.uv += b.uv; t.c += b.c; t.s += b.s; t.f += [tuple(k + i for k in f) for f in b.f]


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


FONTS = {"serif": ["Times New Roman Bold.ttf", "Georgia Bold.ttf", "DejaVuSerif-Bold.ttf", "timesbd.ttf"], "sans": ["Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"], "narrow": ["Arial Narrow Bold.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"],
         "comic": ["Comic Sans MS Bold.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"]}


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


# ------------------------------------------------------------------------------------------------ signage and art sheet
INK, GILT, BONE = (24, 26, 44), (196, 156, 84), (242, 234, 214)
ART = [(214, 62, 54), (240, 176, 44), (44, 118, 178), (52, 150, 104), (132, 78, 156), (236, 122, 60), (238, 226, 196), (40, 54, 110)]


def curve(s, pts, w, col, em=0.0, n=10):
    """Catmull-Rom stroke through pixel points."""
    P = [np.array(p, float) for p in pts]; P = [2 * P[0] - P[1]] + P + [2 * P[-1] - P[-2]]; prev = P[1]
    for a, b, c, d in zip(P, P[1:], P[2:], P[3:]):
        for k in range(1, n + 1): t = k / n; q = .5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t + (3 * b - a - 3 * c + d) * t ** 3); s.line(prev[0], prev[1], q[0], q[1], w, col, em); prev = q


def poly(s, pts, col, em=0.0, h=None): s.paint(fill((s.ht, s.w), [pts]), col, em, h)


def spiral(s, x, y, r, turns, w, col, flip=1, a0=0.0):
    curve(s, [(x + flip * r * (1 - t) * math.cos(a0 + t * turns * 2 * math.pi), y + r * (1 - t) * math.sin(a0 + t * turns * 2 * math.pi)) for t in np.linspace(0, .94, int(9 * turns) + 3)], w, col, n=5)


def figure(s, x, y, h, col, arms=(-.5, .5), legs=(-.25, .25), w=.055, em=0.0):
    """A stick-and-muscle figure, head at the top, for the dancers and the Vitruvian man."""
    s.ball(x, y + h * .08, h * .065, h * .080, col, em, 0, .9); a, b, c = y + h * .19, y + h * .52, y + h; W = h * w
    poly(s, [(x - h * .10, a), (x + h * .10, a), (x + h * .065, b), (x - h * .065, b)], col, em)
    for k in arms: s.line(x + math.copysign(h * .09, k), a + W * .5, x + k * h, a + h * (.02 if abs(k) > .45 else -.16), W * .8, col, em)
    for k in legs: s.line(x + math.copysign(h * .035, k), b - W * .3, x + k * h, c - abs(k) * h * .12, W, col, em)


def note(s, x, y, k, col, em=0.0):
    s.ball(x, y, 15 * k, 11 * k, col, em, 0, 1); s.ball(x + 46 * k, y - 10 * k, 15 * k, 11 * k, col, em, 0, 1); s.line(x + 13 * k, y, x + 13 * k, y - 78 * k, 5 * k, col, em); s.line(x + 59 * k, y - 10 * k, x + 59 * k, y - 88 * k, 5 * k, col, em); s.line(x + 13 * k, y - 74 * k, x + 59 * k, y - 84 * k, 14 * k, col, em)


def mask(s, x, y, r, col, smile, dark=INK):
    poly(s, [(x - r, y - r), (x + r, y - r), (x + r * .92, y + r * .3), (x + r * .5, y + r * 1.05), (x, y + r * 1.3), (x - r * .5, y + r * 1.05), (x - r * .92, y + r * .3)], col)
    for k in (-1, 1): s.ball(x + k * r * .42, y - r * .28, r * .24, r * .15, dark, 0, 0, 1)
    curve(s, [(x - r * .5, y + r * (.42 if smile else .80)), (x, y + r * (.82 if smile else .46)), (x + r * .5, y + r * (.42 if smile else .80))], r * .13, dark)


def vitruvian(s, x, y, r, line, body):
    for k in range(48): a, b = 2 * math.pi * k / 48, 2 * math.pi * (k + 1) / 48; s.line(x + r * math.cos(a), y + r * math.sin(a), x + r * math.cos(b), y + r * math.sin(b), max(3, r * .02), line)
    q = r * .84; [s.line(*e, max(3, r * .02), line) for e in ((x - q, y - q * .68, x + q, y - q * .68), (x + q, y - q * .68, x + q, y + r), (x + q, y + r, x - q, y + r), (x - q, y + r, x - q, y - q * .68))]
    figure(s, x, y - r * .74, r * 1.72, body, (-.50, .50, -.44, .44), (-.07, .07, -.30, .30), .05)


def flyer(s, x, y, k, col, strut):
    """Leonardo's ornithopter: two ribbed bat wings either side of a small car."""
    for d in (-1, 1):
        tip = [(x, y), (x + d * 70 * k, y - 46 * k), (x + d * 190 * k, y - 30 * k), (x + d * 150 * k, y + 8 * k), (x + d * 112 * k, y + 6 * k), (x + d * 82 * k, y + 30 * k), (x + d * 42 * k, y + 22 * k)]; poly(s, tip, col)
        for p in tip[2:]: s.line(x + d * 20 * k, y - 8 * k, *p, 3 * k, strut)
        curve(s, tip[:3], 5 * k, strut)
    poly(s, [(x - 20 * k, y), (x + 20 * k, y), (x + 10 * k, y + 44 * k), (x - 10 * k, y + 44 * k)], strut)


def tex_signage():
    s = Sheet(SREG); g0 = np.random.default_rng(1452); ter = np.array((208, 190, 178)); stone = lambda: s.grain(.16, int(g0.integers(1e6)))
    # --- incised capitals with worn gilding, as on the frieze
    s.use("INSCR", ter); stone(); m = s.text("serif", "DA VINCI ARTS MIDDLE SCHOOL", 40, 46, 1456, 100, .045, False); s.paint(np.roll(np.roll(m, -3, 0), -3, 1), (132, 112, 100)); s.paint(np.roll(np.roll(m, 2, 0), 2, 1), (232, 216, 202)); s.paint(m, GILT, .06, .25); s.R[m > .5] = .38
    for x in range(0, 1536, 256): s.rect(x, 0, 2, 192, (176, 158, 146), 0, .3)
    s.use("NUM", (240, 238, 232), .05); s.paint(s.text("sans", "2508", 24, 12, 144, 48), (30, 30, 34))
    s.use("ACCESS", (28, 84, 168), .05); s.paint(s.disc(56, 30, 11), (250, 250, 250)); curve(s, [(58, 42), (60, 66), (84, 68), (96, 96)], 9, (250, 250, 250)); curve(s, [(48, 56), (34, 76), (46, 102), (72, 102), (82, 86)], 7, (250, 250, 250))
    s.use("NOTICE", (240, 240, 236)); s.rect(8, 8, 112, 24, (176, 40, 40)); [s.rect(14, y, 60 + (y * 7) % 40, 5, (90, 90, 96)) for y in range(44, 118, 12)]
    # --- the painted board by the walk: white letters on midnight blue among instruments, brushes and swirls
    s.use("BOARD", (28, 34, 66), .04); W, H = s.w, s.ht; s.grain(.3, 5)
    for i in range(16):
        x, y = g0.uniform(20, W - 20), g0.choice([g0.uniform(20, 130), g0.uniform(320, 428)]); c = [(206, 54, 62), (70, 140, 190), (226, 146, 60), (120, 170, 110), (176, 96, 150)][i % 5]; spiral(s, x, y, g0.uniform(36, 74), 1.3, 9, c, g0.choice([-1, 1]), g0.uniform(0, 6))
    for x, y, a in ((90, 380, -.7), (680, 90, .6), (620, 360, -.9)): dx, dy = math.cos(a), math.sin(a); s.line(x - 70 * dx, y - 70 * dy, x + 40 * dx, y + 40 * dy, 9, (198, 148, 84)); s.line(x + 40 * dx, y + 40 * dy, x + 62 * dx, y + 62 * dy, 17, (224, 70, 60))
    note(s, 120, 130, 1.1, (236, 196, 70)); note(s, 560, 400, .9, (236, 196, 70)); poly(s, [(30, 30), (74, 18), (92, 60), (58, 92), (36, 76)], (226, 178, 150))
    for t, y, h in (("DA VINCI", 148, 74), ("ARTS MIDDLE SCHOOL", 240, 64)): m = s.text("sans", t, 60, y, 648, h, .02); s.paint(np.clip(blur(m, 5) * 2.2, 0, 1), (22, 26, 52)); s.paint(m, (250, 250, 246), .15, .8)
    # --- terracotta reliefs: height does the work, tone follows the hollows
    def relief(reg, draw, bg=None):
        s.use(reg, ter if bg is None else bg); s.H[:] = .25; stone(); tmp = Sheet({reg: s.reg[reg]}); tmp.use(reg, (0, 0, 0)); draw(tmp); k = np.clip(blur(np.pad(tmp.A[..., 0], 24), 2.0)[24:-24, 24:-24], 0, 1); s.H[:] = .25 + .65 * k; ao = blur(np.pad(k, 24), 7)[24:-24, 24:-24]; s.A[:] = np.clip(s.A * (1 + .10 * k - .42 * np.clip(ao - k, 0, 1) - .10 * (1 - k))[..., None], 0, 1)
    def rinceau(t):
        L = (255, 255, 255); W, H = t.w, t.ht
        for a in ((8, 8, W - 16, 6), (8, H - 14, W - 16, 6), (8, 8, 6, H - 16), (W - 14, 8, 6, H - 16)): t.rect(*a, L)
        t.ball(W / 2, H / 2, 52, 52, L, 0, 0, 1); t.ball(W / 2, H / 2, 36, 36, (0, 0, 0), 0, 0, 1); t.ball(W / 2, H / 2, 19, 19, L, 0, 0, 1)
        for d in (-1, 1):
            curve(t, [(W / 2 + d * 50, H / 2 + 56), (W / 2 + d * 130, H / 2 - 54), (W / 2 + d * 220, H / 2 + 50), (W / 2 + d * 330, H / 2 - 30)], 9, L); spiral(t, W / 2 + d * 168, H / 2 - 8, 62, 1.5, 9, L, d); spiral(t, W / 2 + d * 288, H / 2 + 6, 60, 1.5, 9, L, -d); t.ball(W / 2 + d * 168, H / 2 - 8, 15, 15, L, 0, 0, 1); t.ball(W / 2 + d * 288, H / 2 + 6, 15, 15, L, 0, 0, 1)
            for k in range(7): x = W / 2 + d * (66 + 44 * k); y = H / 2 + 70 * math.sin(k * 1.35 + .6); t.ball(x, y, 17, 9, L, 0, 0, 1)
    relief("RINCEAU", rinceau)
    def crest(t):
        L = (255, 255, 255); W, H = t.w, t.ht; c = W / 2; poly(t, [(c - 130, 90), (c + 130, 90), (c + 130, 250), (c + 86, 352), (c, 412), (c - 86, 352), (c - 130, 250)], L); poly(t, [(c - 108, 112), (c + 108, 112), (c + 108, 246), (c + 70, 334), (c, 384), (c - 70, 334), (c - 108, 246)], (70, 70, 70))
        t.ball(c, 62, 34, 40, L, 0, 0, 1); t.ball(c, 236, 62, 74, L, 0, 0, 1); t.ball(c, 236, 40, 50, (110, 110, 110), 0, 0, 1)
        for d in (-1, 1): spiral(t, c + d * 176, 130, 56, 1.4, 15, L, -d); curve(t, [(c + d * 150, 190), (c + d * 205, 270), (c + d * 150, 360), (c + d * 70, 428)], 17, L); [t.ball(c + d * (186 - 12 * k), 226 + 46 * k, 26, 13, L, 0, 0, 1) for k in range(5)]
    relief("CREST", crest)
    def shield(t):
        L = (255, 255, 255); c = t.w / 2; poly(t, [(c - 44, 26), (c + 44, 26), (c + 48, 104), (c, 168), (c - 48, 104)], L); poly(t, [(c - 30, 42), (c + 30, 42), (c + 32, 100), (c, 144), (c - 32, 100)], (90, 90, 90)); [spiral(t, c + d * 80, 84, 40, 1.3, 11, L, -d) for d in (-1, 1)]; [curve(t, [(c + d * 56, 130), (c + d * 90, 150), (c + d * 112, 176)], 10, L) for d in (-1, 1)]
    relief("SHIELD", shield)
    s.use("VENT", (70, 72, 74)); [s.line(x, 128, x + 128, 0, 5, (196, 190, 182)) for x in range(-128, 256, 16)]; [s.line(x, 0, x + 128, 128, 5, (182, 176, 168)) for x in range(-128, 256, 16)]
    # --- flags
    s.use("FLAG_US", (244, 244, 242)); [s.rect(0, round(i * 192 / 13), 384, round((i + 1) * 192 / 13) - round(i * 192 / 13), (178, 34, 52)) for i in range(0, 13, 2)]; s.rect(0, 0, 154, 103, (46, 52, 104))
    for r in range(9): [s.ball(13 + 25.6 * q + (12.8 if r % 2 else 0), 10.4 + 10.3 * r, 4, 4, (248, 248, 248), 0, 0, 1) for q in range(5 if r % 2 else 6)]
    s.use("FLAG_OR", (24, 42, 104)); au = (236, 190, 60); s.paint(s.text("sans", "STATE OF OREGON", 62, 14, 260, 22), au); s.paint(s.text("sans", "1859", 148, 160, 88, 22), au); poly(s, [(150, 56), (234, 56), (234, 112), (192, 148), (150, 112)], au); poly(s, [(157, 63), (227, 63), (227, 109), (192, 139), (157, 109)], (24, 42, 104)); s.ball(192, 84, 18, 15, au, 0, 0, 1); [s.line(160, y, 224, y, 3, au) for y in (106, 116)]
    # --- four student murals: flight, music, garden, city
    s.use("MURAL0", (52, 120, 172)); yy = np.mgrid[0:640, 0:512][0] / 640; s.A[:] = ramp(yy, (30, 62, 124), (84, 154, 190), (244, 196, 120), (236, 124, 70)); s.ball(396, 130, 62, 62, (248, 216, 96), 0, 0, 1)
    for i, c in enumerate(((60, 116, 92), (40, 92, 84), (28, 62, 70))): poly(s, [(0, 640)] + [(x, 500 + 40 * i - 46 * math.sin(x / (70 + 24 * i) + i * 2)) for x in range(0, 540, 24)] + [(512, 640)], c)
    flyer(s, 236, 300, 1.15, (246, 232, 196), (96, 58, 40)); flyer(s, 130, 130, .5, (238, 220, 180), (96, 58, 40)); s.paint(s.text("comic", "IMAGINE", 60, 560, 392, 56), (250, 244, 226))
    s.use("MURAL1", (70, 40, 104)); [curve(s, [(-10, y), (140, y - 60), (330, y + 50), (522, y - 30)], 7, (240, 200, 90)) for y in range(210, 340, 28)]; [spiral(s, *p, r, 1.5, 15, ART[c], f) for p, r, c, f in (((92, 92), 70, 0, 1), ((410, 110), 84, 3, -1), ((90, 520), 86, 2, -1), ((420, 530), 78, 5, 1))]
    [note(s, x, y, k, c) for x, y, k, c in ((90, 300, 1.3, BONE), (250, 250, 1.7, (240, 110, 80)), (390, 330, 1.2, (120, 214, 190)))]; poly(s, [(236, 400), (286, 400), (300, 470), (286, 520), (308, 590), (262, 622), (214, 590), (236, 520), (222, 470)], (196, 104, 44)); s.ball(261, 508, 17, 17, INK, 0, 0, 1); s.line(261, 372, 261, 596, 9, INK)
    s.use("MURAL2", (238, 222, 180)); s.rect(0, 470, 512, 170, (92, 136, 78)); [(curve(s, [(x, 620), (x + d, 480), (x + d * .3, y)], 9, (46, 104, 60)), [s.ball(x + d * .3 + 46 * r * math.cos(a), y + 46 * r * math.sin(a), 30 * r, 30 * r, c, 0, .1, .7) for a in np.arange(0, 6.2, 1.047)], s.ball(x + d * .3, y, 25 * r, 25 * r, (110, 66, 36), 0, .1, .7)) for x, d, y, r, c in ((96, 30, 250, 1.3, (238, 170, 40)), (262, -36, 150, 1.5, (214, 70, 60)), (416, 20, 280, 1.25, (126, 84, 168)), (180, 20, 410, .8, (232, 120, 150)), (346, -20, 430, .8, (70, 130, 186)))]
    s.ball(408, 92, 40, 15, (60, 60, 66), 0, 0, 1); [s.ball(408 + k * 24, 72, 27, 12, (190, 216, 226), 0, 0, 1) for k in (-1, 1)]
    s.use("MURAL3", (34, 46, 88)); s.ball(110, 110, 52, 52, (246, 236, 200), 0, 0, 1)
    for i in range(9): x = i * 60 - 10; h = 150 + (i * 97) % 190; c = ART[(i * 3 + 1) % 6]; s.rect(x, 420 - h, 54, h + 30, c); [s.rect(x + 8 + 15 * q, 432 - h + 24 * r, 9, 13, (250, 226, 140) if (q + r + i) % 3 else np.array(c) * .6) for q in range(3) for r in range(int(h / 24))]
    s.rect(0, 446, 512, 194, (52, 110, 150)); [curve(s, [(0, y), (130, y - 12), (260, y + 12), (390, y - 12), (520, y + 8)], 6, (150, 206, 220)) for y in range(480, 640, 32)]; curve(s, [(-10, 440), (120, 330), (256, 440)], 13, BONE); curve(s, [(256, 440), (392, 330), (522, 440)], 13, BONE); [s.line(x, 440, x, 440 - 100 * (1 - abs((x % 256) - 122) / 134) ** .7, 4, BONE) for x in range(20, 512, 26)]; s.line(0, 444, 512, 444, 13, (206, 60, 50)); s.paint(s.text("comic", "PDX", 340, 46, 150, 70), BONE)
    # --- banners: one for each of the school's arts
    for i, (word, bg) in enumerate((("VISUAL ARTS", (190, 52, 46)), ("MUSIC", (32, 92, 150)), ("DANCE", (226, 150, 40)), ("THEATER", (84, 48, 116)))):
        s.use(f"BANNER{i}", bg); W, H = s.w, s.ht; [s.rect(*r, BONE) for r in ((10, 10, W - 20, 5), (10, H - 15, W - 20, 5), (10, 10, 5, H - 20), (W - 15, 10, 5, H - 20))]; s.paint(s.text("serif", "da Vinci", 38, 34, W - 76, 60), BONE); s.paint(s.text("sans", word, 28, 556, W - 56, 44, .02), BONE)
        if i == 0: vitruvian(s, 128, 250, 92, BONE, (246, 206, 160)); poly(s, [(62, 420), (150, 392), (206, 430), (186, 486), (122, 482), (106, 508), (66, 486)], (214, 168, 110)); [s.ball(x, y, 13, 11, c, 0, .1, .7) for x, y, c in ((92, 440, ART[2]), (124, 424, ART[1]), (158, 424, ART[3]), (178, 450, ART[4]))]
        elif i == 1: [curve(s, [(20, y), (90, y - 26), (166, y + 20), (236, y - 8)], 4, BONE) for y in range(200, 290, 18)]; note(s, 80, 250, 1.5, (244, 196, 70)); note(s, 110, 430, 1.9, BONE); spiral(s, 60, 480, 40, 1.4, 9, (110, 190, 210)); spiral(s, 200, 150, 36, 1.4, 9, (110, 190, 210), -1)
        elif i == 2: figure(s, 92, 140, 200, INK, (-.34, .42), (-.05, .42)); figure(s, 160, 310, 210, (150, 40, 46), (-.46, .34), (-.40, .06)); curve(s, [(40, 360), (120, 300), (210, 380), (150, 520), (50, 500)], 8, BONE)
        else: mask(s, 96, 210, 62, (244, 210, 120), True); mask(s, 164, 400, 62, (150, 200, 216), False); [curve(s, [(x, 120), (x + 14 * d, 190), (x, 250)], 7, (214, 60, 70)) for x, d in ((34, 1), (216, -1))]
    for i in range(8):                                  # cut-paper snowflakes taped inside the office window
        s.use(f"FLAKE{i}", (226, 222, 206), .25); c = [(250, 250, 252), (96, 150, 214), (250, 250, 252), (150, 196, 226)][i % 4]; s.paint(s.disc(64, 64, 58), c, .25)
        for k in range(8): a = k * math.pi / 4; [s.ball(64 + r * math.cos(a + o), 64 + r * math.sin(a + o), q, q, (176, 176, 170), .15, 0, 1) for r, q, o in ((28, 6, 0), (46, 8, .39), (56, 7, 0))]
    # --- the two quilted hall banners of 2009
    s.use("QUILT0", (126, 26, 40), .22); [s.rect(*r, (190, 120, 60), .22) for r in ((8, 8, 496, 5), (8, 307, 496, 5))]; s.paint(s.text("sans", "ITALIAN ARCHITECTURE", 96, 268, 320, 26), (226, 190, 120), .25)
    for i in range(8):
        x, y = 50 + 112 * (i % 4), 40 + 112 * (i // 4); c = [(214, 196, 160), (196, 160, 110)][i % 2]; s.rect(x, y + 40, 76, 44, c, .22); [s.rect(x + 7 + 17 * k, y + 50, 9, 34, (72, 30, 36), .1) for k in range(4)]; poly(s, [(x - 4, y + 40), (x + 80, y + 40), (x + 38, y + (4 if i % 3 else 16))], c, .22)
    s.use("QUILT1", (40, 50, 104), .22); s.rect(40, 50, 240, 200, (214, 180, 120), .22); s.line(50, 130, 160, 150, 24, (176, 112, 82), .22); s.line(270, 120, 180, 150, 22, (196, 130, 96), .22); figure(s, 400, 50, 210, (226, 200, 160), (-.3, .3), (-.08, .08), em=.22); [s.rect(310 + 24 * i, 276, 14, 14, ART[i % 6], .22) for i in range(8)]
    for n, i in SWATCH.items(): c = np.array({"white": (250, 250, 246), "warm": (255, 226, 158), "amber": (255, 180, 84), "green": (60, 220, 110), "red": (230, 50, 50)}[n]) / 255; s.a[SW_Y:SW_Y + 64, i * 64:i * 64 + 64] = c; s.e[SW_Y:SW_Y + 64, i * 64:i * 64 + 64] = c
    return np.clip(s.a, .004, 1), normal_from(s.h, 5.0), np.dstack([np.ones((N, N)), np.clip(s.r + .25, 0, 1), np.zeros((N, N))]), np.clip(s.e, 0, 1)


# ------------------------------------------------------------------------------------------------ interior sheet
BOOKS = [(150, 44, 40), (36, 78, 130), (40, 104, 70), (206, 166, 70), (96, 60, 110), (220, 210, 190), (60, 60, 66), (186, 96, 48)]
TEAL, OXBLOOD, OAK, WALL = (96, 148, 130), (126, 52, 36), (172, 116, 64), (236, 218, 176)


def bookcase(s, q, x, y, w, h, rows, em=.42):
    s.rect(x, y, w, h, (120, 78, 44), em); rh = h / rows
    for r in range(rows):
        s.rect(x + 5, y + r * rh + 5, w - 10, rh - 8, (64, 42, 28), em * .5); t = x + 6
        while t < x + w - 14:
            k = int(q.integers(4, 11)); b = q.uniform(.55, .88) * rh; s.rect(t, y + (r + 1) * rh - 4 - b, k, b, BOOKS[int(q.integers(8))], em); t += k + (1 if q.random() > .1 else 12)


def picture(s, q, x, y, w, h, em=.5):
    """A piece of student work: paper, a couple of shapes, sometimes a frame."""
    s.rect(x - 2, y - 2, w + 4, h + 4, (40, 36, 34) if q.random() > .5 else (250, 246, 236), em); c = [ART[int(q.integers(8))] for _ in range(4)]; s.rect(x + 2, y + 2, w - 4, h - 4, c[0], em); k = int(q.integers(3))
    if k == 0: s.rect(x + 2, y + h * .6, w - 4, h * .4 - 2, c[1], em); s.ball(x + w * .65, y + h * .35, w * .17, w * .17, c[2], em, 0, 1)
    elif k == 1: s.ball(x + w * .5, y + h * .42, w * .22, h * .24, (226, 180, 146), em, 0, 1); s.rect(x + w * .2, y + h * .7, w * .6, h * .3 - 2, c[1], em)
    else: [s.line(x + q.uniform(4, w - 4), y + q.uniform(4, h - 4), x + q.uniform(4, w - 4), y + q.uniform(4, h - 4), 4, c[1 + j % 3], em) for j in range(5)]


def chair(s, x, y, c, k=1.0, em=.34): s.rect(x, y, 26 * k, 20 * k, c, em); s.rect(x, y + 28 * k, 30 * k, 5 * k, c, em); [s.line(x + d * k, y + 30 * k, x + (d * 1.15 - 1) * k, y + 62 * k, 2.5 * k, (120, 122, 126), em) for d in (3, 27)]


def desk(s, x, y, w, em=.4): s.rect(x, y, w, 7, (206, 166, 110), em); [s.rect(t, y + 7, 4, 46, (96, 98, 104), em * .8) for t in (x + 6, x + w - 10)]


def tex_interior():
    s = Sheet(IREG); q = np.random.default_rng(1928); rows = SHEETS["DV_Interior"][1]
    for k, (h, hm, wm, _) in IBANDS.items():
        r = slice(*rows[k]); fine, mid = noise(h, N, hm, wm, .3, 6, seed=41 + h), noise(h, N, hm, wm, 1.3, .2, seed=42 + h); y, x = np.mgrid[0:h, 0:N]
        if k == "FLOOR": a = np.array([.36, .235, .15]) * (.78 + .34 * mid + .12 * fine)[..., None]; e, ro = .30, .16
        elif k == "CEIL": a = np.array([.86, .82, .74]) * (.95 + .08 * mid)[..., None]; a[(x % 52 < 1) | (y % 15 < 1)] *= .88; e, ro = .46, .9
        elif k == "PLASTER": a = np.array([.90, .83, .67]) * (.96 + .08 * mid)[..., None]; e, ro = .48, .85
        elif k == "WAINSCOT": a = np.where((y > h * .62)[..., None], np.array(TEAL) / 255, np.array(WALL) / 255) * (.96 + .08 * mid)[..., None]; a[(y > h * .59) & (y <= h * .62)] = np.array(OXBLOOD) / 255; a[y > h * .95] = np.array(OXBLOOD) / 255; e, ro = .46, .7
        else: a = np.array([.90, .85, .72]) * (.94 + .10 * fine)[..., None]; a *= (1 - .10 * (np.abs(x % 9 - 4) < 1))[..., None]; e, ro = .36, .9
        s.a[r] = a; s.e[r] = a * e; s.r[r] = ro; s.h[r] = .5 + .2 * (fine - .5)

    def walls(reg, dado=True):
        s.use(reg, WALL, .55); W, H = s.w, s.ht; yy = np.mgrid[0:H, 0:W][0] / H; s.A[:] *= (1.05 - .16 * yy)[..., None]; s.M[:] *= (1.15 - .45 * yy)[..., None]; s.rect(0, 0, W, 10, (252, 244, 222), .7)
        if dado: s.rect(0, H * .60, W, H * .40, TEAL, .40); s.rect(0, H * .58, W, 9, OXBLOOD, .4)
        s.rect(0, H - 16, W, 16, OXBLOOD, .3); return W, H
    door = lambda x, y, w, h: (s.rect(x - 6, y - 6, w + 12, h + 6, (120, 74, 40), .36), s.rect(x, y, w, h, OAK, .42), s.rect(x + w * .3, y + h * .12, w * .4, h * .3, (236, 226, 190), .6), s.ball(x + w * .88, y + h * .56, 4, 4, (220, 190, 110), .6, 0, 1))
    clock = lambda x, y: (s.ball(x, y, 19, 19, (40, 40, 44), .4, 0, 1), s.ball(x, y, 16, 16, (248, 248, 240), .7, 0, 1), s.line(x, y, x + 8, y - 6, 2, (20, 20, 20)), s.line(x, y, x - 3, y - 12, 2, (20, 20, 20)))
    # --- four classrooms: language arts, 2D art studio, science, music and textiles
    W, H = walls("CLASS0"); s.rect(180, 84, 360, 132, (120, 84, 54), .4); s.rect(188, 92, 344, 116, (246, 248, 244), .78); [s.line(210, 112 + 18 * i, 210 + int(q.integers(120, 290)), 112 + 18 * i, 3, [(40, 60, 140), (170, 40, 50), (40, 40, 44)][i % 3], .5) for i in range(5)]; clock(590, 60); door(930, 96, 74, 272); [picture(s, q, 586 + 62 * (i % 5), 96 + 70 * (i // 5), 50, 58) for i in range(10)]; bookcase(s, q, 20, 150, 140, 200, 4)
    for i in range(5): desk(s, 190 + 145 * i, 286, 118); chair(s, 226 + 145 * i, 268, [(50, 84, 140), (40, 40, 44)][i % 2])
    W, H = walls("CLASS1"); [picture(s, q, 24 + 84 * (i % 9), 34 + 92 * (i // 9), 70, 78) for i in range(18)]; door(930, 96, 74, 272); s.rect(0, 262, 900, 12, (200, 158, 104), .45); s.rect(0, 274, 900, 94, (150, 104, 62), .34); [s.rect(x, 274, 3, 94, (90, 60, 36), .2) for x in range(0, 900, 90)]
    for i in range(16): x = 20 + 54 * i; c = ART[(i * 5) % 8]; s.rect(x, 262 - 26 - (i % 3) * 7, 18, 26 + (i % 3) * 7, c, .5); [s.line(x + 5 + 4 * j, 240 - (i % 3) * 7, x + 1 + 8 * j, 212 - (i % 3) * 7, 2.5, (206, 176, 120), .5) for j in range(3)] if i % 2 else None
    for x in (330, 620): s.line(x, 376, x + 36, 196, 6, (150, 100, 56), .45); s.line(x + 76, 376, x + 40, 196, 6, (150, 100, 56), .45); picture(s, q, x - 8, 210, 92, 104)
    W, H = walls("CLASS2"); s.rect(60, 70, 330, 140, (52, 84, 70), .45); [s.line(80, 92 + 22 * i, 80 + int(q.integers(90, 280)), 92 + 22 * i, 3, (232, 236, 226), .5) for i in range(5)]; s.rect(430, 56, 200, 150, (238, 232, 212), .6)
    for r in range(6): [s.rect(442 + 18 * c, 70 + 20 * r, 15, 16, ART[(r * 2 + c // 3) % 8], .55) for c in range(10) if not (r == 0 and 1 < c < 8)]
    clock(680, 60); bookcase(s, q, 720, 90, 180, 270, 5); door(930, 96, 74, 272); s.rect(40, 268, 640, 12, (40, 42, 46), .4); s.rect(40, 280, 640, 86, (186, 146, 98), .36); [s.rect(70 + 76 * i, 244, 16, 24, [(120, 200, 220), (230, 120, 90), (140, 210, 120)][i % 3], .6) for i in range(8)]; [s.ball(108 + 152 * i, 250, 17, 17, (60, 130, 180), .5, .2, .6) for i in range(4)]
    W, H = walls("CLASS3"); s.rect(40, 60, 420, 150, (150, 104, 62), .4); [s.rect(52 + 58 * i, 70, 50, 130, ART[(i * 3 + 2) % 8], .5) for i in range(7)]; [s.rect(52 + 58 * i, 86 + 26 * (j % 5), 50, 8, ART[(i + j) % 8], .5) for i in range(7) for j in range(4)]; clock(510, 60); [picture(s, q, 560 + 74 * (i % 4), 70 + 80 * (i // 4), 60, 66) for i in range(8)]; door(930, 96, 74, 272)
    for i in range(7): x = 70 + 120 * i; s.line(x, 250, x, 362, 4, (40, 40, 44), .3); poly(s, [(x - 30, 230), (x + 30, 230), (x + 26, 268), (x - 26, 268)], (34, 34, 38), .3); s.rect(x - 18, 234, 36, 24, (246, 244, 234), .6); chair(s, x + 40, 288, (150, 50, 40))
    # --- library, photographed in 2009: oak cases, teal panels, a flag
    W, H = walls("LIBRARY", False); s.rect(0, 120, W, H - 136, (150, 100, 58), .38); [s.rect(14 + 84 * i, 132, 68, 92, TEAL if i % 3 else (232, 214, 170), .45) for i in range(12)]; [bookcase(s, q, x, 190, 178, 178, 4) for x in (20, 214, 408, 800)]; door(630, 140, 78, 228); clock(560, 60); s.line(760, 60, 790, 150, 4, (190, 150, 70), .5); poly(s, [(764, 66), (806, 90), (800, 160), (776, 140)], (176, 40, 52), .5); s.rect(764, 66, 18, 30, (44, 54, 110), .5)
    for i in range(5): desk(s, 60 + 190 * i, 306, 130); chair(s, 90 + 190 * i, 286, (70, 46, 34)); s.ball(150 + 190 * i, 296, 9, 11, ART[i], .5, .1, .7)
    # --- main hall: columns with teal dado, quilts, painted lockers
    W, H = walls("HALL"); s.rect(150, 96, 212, 272, (206, 176, 120), .55); s.rect(196, 168, 120, 200, OAK, .5); s.rect(214, 190, 34, 80, (252, 240, 200), .85); s.rect(264, 190, 34, 80, (252, 240, 200), .85); s.rect(255, 168, 3, 200, (80, 50, 30), .3)
    x, y, w, h = 124, 14, 264, 78; s.rect(x, y, w, h, (126, 26, 40), .5); [(s.rect(x + 14 + 62 * i, y + 26, 44, 26, (224, 200, 156), .5), poly(s, [(x + 10 + 62 * i, y + 26), (x + 62 + 62 * i, y + 26), (x + 36 + 62 * i, y + 8)], (224, 200, 156), .5)) for i in range(4)]; s.paint(s.text("sans", "ITALIAN ARCHITECTURE", x + 30, y + 57, 204, 14), (236, 204, 130), .6)
    for x in (70, 400): s.rect(x, 0, 42, H * .60, (244, 236, 214), .62); s.rect(x, H * .60, 42, H * .4 - 16, (70, 130, 112), .45); s.rect(x - 4, H * .58, 50, 9, OXBLOOD, .4)
    for i, x in enumerate((0, 32, 448, 480)): c = [(232, 120, 150), (244, 242, 236), (244, 242, 236), (90, 150, 210)][i]; s.rect(x, 168, 30, 200, c, .5); spiral(s, x + 15, 220, 11, 1.3, 4, [(200, 40, 90), (40, 70, 180), (214, 60, 50), (250, 240, 120)][i]); s.ball(x + 15, 290, 8, 8, ART[i], .5, 0, 1)
    W, H = walls("GYM", False); s.rect(0, 150, W, H - 166, (196, 146, 88), .42); [s.rect(0, y, W, 2, (150, 104, 60), .3) for y in range(150, 368, 18)]; s.rect(0, 300, W, 68, (60, 92, 150), .4); [s.rect(x, 20, 8, 130, (214, 196, 160), .4) for x in range(60, 512, 128)]
    s.rect(200, 76, 112, 72, (246, 246, 242), .75); s.rect(236, 108, 40, 30, (206, 60, 40), .6); s.rect(241, 113, 30, 20, (246, 246, 242), .75); s.line(236, 148, 276, 148, 5, (232, 90, 40), .7); poly(s, [(238, 150), (274, 150), (266, 182), (246, 182)], (236, 236, 236), .5); [s.rect(20 + 100 * i, 210, 66, 88, (190, 222, 232), .55) for i in (0, 4)]; s.paint(s.text("sans", "DA VINCI", 150, 226, 212, 40), (40, 60, 120), .5)
    # --- auditorium: balcony front, pink plaster, curtained proscenium, sconces
    s.use("AUD", (226, 190, 158), .46); W, H = s.w, s.ht; s.rect(0, 0, W, 9, (88, 140, 118), .4); [s.rect(x, 0, 26, H, (206, 170, 140), .42) for x in range(0, W, 200)]; s.rect(330, 60, 364, 250, (70, 24, 30), .3); [s.rect(330 + 14 * i, 60, 7, 250, (150, 40, 46), .42) for i in range(26)]; s.rect(310, 44, 404, 18, (196, 160, 90), .55); [s.rect(x, 44, 20, 266, (196, 160, 90), .5) for x in (310, 694)]; s.rect(0, 310, W, 74, (60, 40, 32), .2)
    for r in range(3): [s.ball(16 + 32 * i + 16 * (r % 2), 326 + 20 * r, 13, 12, (150, 84, 44), .34, .1, .7) for i in range(33)]
    for x in (110, 220, 800, 910): s.ball(x, 160, 13, 20, (255, 216, 140), 1.0, 0, 1)
    # --- cafeteria and lower-level shops: blue dado, steel columns, folded tables
    W, H = walls("CAFE", False); s.rect(0, H * .62, W, H * .38, (40, 92, 156), .40); [s.rect(x, 0, 34, H, (226, 222, 210), .5) for x in (210, 560, 860)]; [s.rect(x, 0, 34, H * .5, (34, 84, 150), .42) for x in (210, 560, 860)]; door(60, 104, 78, 264); s.rect(300, 90, 130, 100, (246, 244, 238), .65); s.rect(300, 90, 130, 20, (170, 40, 44), .55); [s.rect(312, 120 + 12 * i, 80 + (i * 31) % 30, 5, (80, 80, 90), .4) for i in range(5)]
    for i in range(4): x = 290 + 170 * i; s.rect(x, 262, 140, 10, (206, 190, 160), .45); [s.line(x + a, 272, x + b, 362, 4, (120, 124, 130), .35) for a, b in ((20, 8), (120, 132))]; s.rect(x - 6, 304, 152, 8, (60, 84, 130), .4)
    [picture(s, q, 630 + 56 * i, 96, 46, 60) for i in range(4)]; s.rect(930, 60, 60, 24, (244, 250, 244), .9); s.paint(s.text("sans", "EXIT", 938, 65, 44, 14), (30, 150, 70), 1.0)
    return np.clip(s.a, .004, 1), normal_from(s.h, 1.6), np.dstack([np.ones((N, N)), s.r, np.zeros((N, N))]), np.clip(s.e, 0, 1)


# ------------------------------------------------------------------------------------------------ brick, trim and ground sheets
def ramp(t, *cols):
    """Blend through sRGB byte colours with t in 0..1."""
    C = np.array(cols, float) / 255; t = np.clip(t, 0, 1) * (len(C) - 1); i = np.minimum(t.astype(int), len(C) - 2); f = (t - i)[..., None]; return C[i] * (1 - f) + C[i + 1] * f


BRICK_TONES = ((88, 50, 50), (118, 60, 50), (138, 70, 56), (150, 80, 63), (164, 94, 74))


def tex_brick():
    """60 courses of red-brown brick, 20 to the row; every sixth course is headers, with scattered plum-dark clinkers and pale joints."""
    q = np.random.default_rng(1928); R, C = 60, 20; y, x = np.mgrid[0:N, 0:N] + .5; r = (y / N * R).astype(int); head = r % 6 == 5; k = np.where(head, 2, 1)
    xs = (x / N * C * k + np.where(head, .5, (r % 2) * .5)) % (C * k); c = xs.astype(int); fx, fy = xs - c, y / N * R - r; px = N / (C * k)
    ex, ey = np.minimum(fx, 1 - fx) * px, np.minimum(fy, 1 - fy) * N / R; e = np.minimum(ex - 2.3, ey - 2.3); j = np.clip(1 - e, 0, 1); r1, r2 = q.random((R, 2 * C))[r, c], q.random((R, 2 * C))[r, c]
    fine, mid, drag = noise(N, N, 4.2, 4.2, .3, 30, seed=1), noise(N, N, 4.2, 4.2, 1.2, .3, seed=2), noise(N, N, 4.2 * 6, 4.2, .6, 6, seed=3)
    a = ramp(.20 + .62 * r1 + .40 * (mid - .5), *BRICK_TONES) * (.86 + .18 * fine + .12 * drag)[..., None]; a[r2 > .90] *= np.array([.64, .62, .74]); a[r2 < .04] *= 1.14
    a = a * (1 - j[..., None]) + np.array([.60, .535, .47]) * (.84 + .28 * fine)[..., None] * j[..., None]; a *= (.95 + .10 * mid)[..., None]
    h = np.clip(e / 3.0, 0, 1) * (.74 + .10 * r2) + .14 * drag + .10 * fine; return a, h, .82 + .10 * j + .06 * (fine - .5), np.zeros((N, N))


def trim_band(k, h, hm, wm):
    """albedo, height, roughness, metal for one trim band."""
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 100 + 17 * s + len(k) * 7 + ord(k[0])); fine, mid = n(.3, 20, s=1), n(1.2, .4, s=2); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N))
    if k == "TERRA":                                    # glazed blocks, 0.8 x 0.4 m, each fired a little differently, dark hairline joints
        q = np.random.default_rng(7); rw = (y * 4 // h); xs = (x / N * 8 + .5 * (rw % 2)) % 8; c = xs.astype(int); ex = np.minimum(xs - c, 1 - xs + c) * N / 8; yy = y % (h / 4); ey = np.minimum(yy, h / 4 - yy); j = np.clip(2.4 - np.minimum(ex, ey), 0, 1); t = q.random((4, 8))[rw, c]
        a = (.86 + .09 * (t - .5) + .07 * (mid - .5) + .05 * (fine - .5)) * (1 - .42 * j); f = .035 * (t - .5); return np.dstack([a * (1 + f), a * .975, a * (.955 - f)]), .45 + .12 * fine - .4 * j + .1 * t, .40 + .18 * mid + .2 * j, 0
    if k in ("MOULD", "MOSS"):
        j = np.clip(2.2 - np.minimum(x % 256, 256 - x % 256), 0, 1); dirt = np.clip((noise(h, N, hm * .25, wm * 3, 1.0, .4, 20, 55) - .50) * 3.2, 0, 1); a = (.84 + .07 * (mid - .5) + .05 * (fine - .5)) * (1 - .38 * j); a = np.dstack([a, a * .975, a * .95]); d = (dirt * (.30 if k == "MOULD" else .88) + (.18 if k == "MOSS" else 0))[..., None]
        return a * (1 - d) + np.array([.17, .17, .125]) * d, .5 + .12 * fine - .3 * j + .2 * dirt * (k == "MOSS"), .46 + .4 * d[..., 0], 0
    if k == "SOLDIER":                                  # bricks on end
        q = np.random.default_rng(9); xs = x / N * 60; c = xs.astype(int); e = np.minimum(np.minimum(xs - c, 1 - xs + c) * N / 60 - 2.3, np.minimum(y, h - y) - 2.0); j = np.clip(1 - e, 0, 1); a = ramp(.16 + .66 * q.random(60)[c] + .4 * (mid - .5), *BRICK_TONES) * (.84 + .28 * fine)[..., None]
        return a * (1 - j[..., None]) + np.array([.58, .52, .46]) * j[..., None], np.clip(e / 3.0, 0, 1) * .8 + .15 * fine, .84 + .1 * j, 0
    if k == "PAINT": a = .92 + .08 * mid + .04 * (fine - .5); return np.dstack([a] * 3), .5 + .1 * fine, .48 + .12 * mid, 0
    if k == "STEEL": a = one * (.90 + .14 * (mid - .3)); return np.dstack([a] * 3), .5 + .1 * fine, .46 + .16 * mid, .35
    if k == "METAL": a = one * (.90 + .12 * mid); return np.dstack([a] * 3), .5 * one, .34 + .18 * mid, .70
    if k == "CONC": a = (.62 + .14 * mid + .14 * (fine - .5)) * (1 - .18 * (np.abs(y % 64 - 32) < 1)); return np.dstack([a, a * .98, a * .94]), .5 * fine + .3 * mid, .92 * one, 0
    if k == "SIDING": p = (y / h * 8) % 1; a = (.80 + .16 * p + .08 * (mid - .5) + .05 * (fine - .5)) * np.where(p < .09, .55, 1); return np.dstack([a] * 3), 1 - p, .72 * one, 0
    if k == "LOUVER": p = (y / h * 6) % 1; a = (.40 + .60 * p) * (.94 + .1 * mid); return np.dstack([a] * 3), p, .6 * one, .1
    w = np.clip((n(1.2, .4, 6, 5) - .46) * 2, 0, 1); a = (.36 + .16 * (fine - .5) + .08 * mid) * (1 - .14 * w); return np.dstack([a, a * .985, a * .95]), .6 * fine + .2 * mid, .93 * one, 0        # STEP: dark, weathered cast concrete


def ground_band(k, h, hm, wm):
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 300 + 13 * s + ord(k[0])); fine, mid = n(.25, 30, s=1), n(1.3, .3, s=2); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N))
    if k == "WALK":                                     # 1.5 m flags with tooled joints and stains
        q = np.maximum(np.clip(1 - (np.minimum(x % 256, 256 - x % 256) - 1.5) / 1.5, 0, 1), np.clip(1 - (np.minimum(y % (h / 2), h / 2 - y % (h / 2)) - 1.5) / 1.5, 0, 1)); a = .58 + .14 * (mid - .5) + .14 * (fine - .5); a = np.where(n(.0, 6, 13, 3) > .96, a * .8, a) * (1 - .45 * q); return np.dstack([a, a * .985, a * .94]), .4 * fine + .3 * mid - .9 * q, .90 - .06 * mid, 0
    if k == "ROOF":                                     # white single-ply membrane: welded laps, ponding marks, soot
        d = np.clip((n(1.3, .15, 4, 3) - .55) * 3.0, 0, 1); lap = np.clip(1 - np.abs(x % 409.6 - 204) / 2.5, 0, 1); streak = np.clip((noise(h, N, hm * .4, wm * 4, 1.2, .4, 8, 77) - .68) * 4, 0, 1); a = .80 - .08 * d * (.6 + .6 * fine) - .10 * lap - .07 * streak + .04 * (fine - .5); return np.dstack([a, a * .998, a * .985]), .2 * fine + .5 * lap - .2 * d, .62 + .25 * d, 0
    if k == "RIB": p = np.clip(1 - np.abs(x % 64 - 32) / 5, 0, 1); a = (.84 + .12 * p + .08 * (mid - .5)) * np.where(np.abs(x % 64 - 39) < 2, .7, 1); return np.dstack([a] * 3), p, .42 + .15 * mid, .35
    a = np.zeros((h, N, 3)); z = np.full((h, N), .1); a[:] = np.array([.045, .075, .035]); q = np.random.default_rng(11)        # LEAF: layered camellia leaves, lighter towards the light
    yy, xx = np.mgrid[-11:12, -11:12].astype(float)
    for i in range(15000):
        t = q.uniform(0, math.pi); u, v = xx * math.cos(t) + yy * math.sin(t), -xx * math.sin(t) + yy * math.cos(t); L = q.uniform(6.0, 10.5); m = (np.abs(v) < .40 * L * (1 - (u / L) ** 2)); cx, cy = int(q.integers(N)), int(q.integers(h)); up = i / 15000
        c = np.array([.21, .34, .13]) * (.35 + .95 * up * q.uniform(.7, 1.15)) * (1 + .25 * np.array([q.uniform(-.4, 1), 0, -.3])); k2 = (np.arange(cy - 11, cy + 12)[:, None] % h, np.arange(cx - 11, cx + 12)[None] % N); sh = np.where(np.abs(v) < .9, 1.22, 1 - .25 * (v > 0))
        a[k2] = np.where(m[..., None], c * sh[..., None], a[k2]); z[k2] = np.where(m, .2 + .7 * up + .1 * (1 - np.abs(v) / 5), z[k2])
    return a, z, .55 * one, 0


def sheet(mat, fn, ks):
    al, nr, om = np.zeros((N, N, 3)), np.zeros((N, N, 3)), np.ones((N, N, 3)); bands, rows = SHEETS[mat]
    for k, (h, hm, wm, _) in bands.items():
        r = slice(*rows[k]); t = fn(k, h, hm, wm); al[r] = np.clip(t[0], .004, 1); nr[r] = normal_from(t[1], ks.get(k, 1.6)); om[r, :, 0] = np.clip(.72 + .5 * blur(t[1], 2), .6, 1); om[r, :, 1] = np.clip(t[2], .05, 1); om[r, :, 2] = t[3]
    return al, nr, om


def textures():
    """Material -> (albedo, normal, ORM[, emission]), every sheet 2048 x 2048."""
    a, h, r, m = tex_brick(); brick = (np.clip(a, .004, 1), normal_from(h, 2.6), np.dstack([np.clip(.68 + .42 * blur(h, 2), .6, 1), np.clip(r, .05, 1), m]))
    return {"DV_Brick": brick, "DV_Trim": sheet("DV_Trim", trim_band, {"PAINT": .4, "STEEL": .5, "METAL": .4, "SOLDIER": 2.4, "TERRA": 1.8, "LOUVER": 3.0, "SIDING": 2.2}), "DV_RoofGround": sheet("DV_RoofGround", ground_band, {"LEAF": 2.5, "RIB": 3.0}), "DV_Interior": tex_interior(), "DV_Signage": tex_signage()}


# ------------------------------------------------------------------------------------------------ Blender: materials, objects, export
def load_img(tmp, name, a, data):
    """Write the PNG to disk, load it, reload it from disk, then pack: generated buffers can embed black in 5.3."""
    p = tmp / f"{name}.png"; write_png(p, a); im = bpy.data.images.load(str(p)); im.name = name; im.colorspace_settings.name = "Non-Color" if data else "sRGB"; im.reload(); im.pack(); return im


GLASS = {"DV_GlassClear": ((.055, .070, .080), .28, .05)}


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
        if len(t) > 3: L(node(load_img(tmp, name + "_emission", t[3], False)), bs.inputs["Emission Color"]); bs.inputs["Emission Strength"].default_value = 1.8 if name == "DV_Signage" else .9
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
    root = bpy.data.objects.new("DaVinciSchool_Markers", None); sc.objects.link(root)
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
OBJECTS = ("DaVinci_Building", "DaVinci_Portico", "DaVinci_Interior", "DaVinci_Roof", "DaVinci_Site")
KINDS = ("BOX_", "FLOOR_", "PROP_", "POLE_")


def check_plan():
    """Every one of the forty surveyed corners lies on a modelled wall."""
    rects = ((XW0, XW1, 0, ZW1), (XE0, XE1, ZE0, 0), (XE0S, XE1, 0, ZE1), (XW1, XE0S, 0, ZB), (XC0, XC1, ZB, ZC), (XS0, XS1, ZS0, ZS1), (XG0, XG1, ZS1, ZG), (PE[0], PE[1], PE[2], PE[3]), (PW[0], PW[1], PW[2], PW[3]), LINK); worst = 0
    for p in LRING:
        d = min(max(abs(max(x0 - p[0], 0, p[0] - x1)), abs(max(z0 - p[1], 0, p[1] - z1)), min(abs(p[0] - x0), abs(p[0] - x1), abs(p[1] - z0), abs(p[1] - z1))) for x0, x1, z0, z1 in rects); worst = max(worst, d); assert d < .32, f"survey corner {p} is {d:.2f} m off the model"
    print(f"survey: {len(LRING)} corners, worst {worst:.2f} m off a modelled wall; frame turned {math.degrees(_ang):.2f} degrees")


def check_geometry():
    """Everything that can be proved without Blender. Returns the triangle count."""
    check_plan(); tris, stats, mats = 0, {}, {}; lo, hi = np.full(3, 1e9), np.full(3, -1e9)
    for (o, m), b in BUCKETS.items():
        v = np.array(b.v); assert np.isfinite(v).all() and np.isfinite(np.array(b.uv)).all(), (o, m); assert len(b.v) == len(b.uv) == len(b.c) and len(b.f) == len(b.s), (o, m)
        t = sum(len(f) - 2 for f in b.f); tris += t; stats[o] = stats.get(o, 0) + t; mats[m] = mats.get(m, 0) + t; lo, hi = np.minimum(lo, v.min(0)), np.maximum(hi, v.max(0)); assert min(np.linalg.norm(normal([v[i] for i in f])) for f in b.f) > 1e-7, (o, m, "degenerate face")
        if m != "DV_Brick": vv = np.array(b.uv)[:, 1]; assert vv.min() >= 0 and vv.max() <= 1, (o, m, "v leaves the sheet")
    print(f"grade {DEM_MIN:.2f}, skirt {Y_SKIRT:.2f}, landing {Y_L:.2f}, bar {Y_BAR:.2f}, pavilion {Y_PAV:.2f}, crest {Y_CREST:.2f}, lidar maximum {LIDAR_MAX:.2f}"); print("triangles", stats, "total", tris); print("by material", mats)
    kinds = {k: sum(m[0].startswith(k) for m in MARK) for k in KINDS}; print("markers", len(MARK), kinds); print("bounds", lo.round(3), hi.round(3))
    assert set(stats) == set(OBJECTS) and set(mats) == set(MATS), (set(stats), set(mats)); check_bounds(lo, hi); assert MIN_TRIS <= tris <= MAX_TRIS, f"{tris} triangles"; assert sum(kinds.values()) == len(MARK) and kinds["BOX_"] >= 20 and kinds["FLOOR_"] >= 10 and kinds["PROP_"] >= 10 and kinds["POLE_"] >= 2; check_markers(); return tris


def check_bounds(lo, hi):
    """Walls stay on the survey; cornices, shrubs, stairs and lawn furniture may lean out, and nothing reaches the kerb."""
    w, e, n, s = min(p[0] for p in RING), max(p[0] for p in RING), min(p[1] for p in RING), max(p[1] for p in RING)
    for got, a, b, what in ((lo[0], w - .6, w - .1, "west"), (hi[0], e + .2, e + 4.0, "east"), (lo[2], n - 11.5, n - 9.5, "north"), (hi[2], s + .7, s + 1.5, "south"), (lo[1], Y_SKIRT - .01, Y_SKIRT + .01, "foundation"), (hi[1], Y_CREST - .01, LIDAR_MAX + .01, "crest, lidar maximum")): assert a <= got <= b, f"{what}: {got:.3f} outside {a:.3f} .. {b:.3f}"


def check_markers():
    """Every collider is a right-handed, unsheared box with real size, and each stair can be walked from the lawn to its door."""
    for n, p, R, s in MARK: assert np.allclose(R.T @ R, np.eye(3), atol=1e-6) and np.linalg.det(R) > .999 and min(s) > .01, n
    def surface(x, z, near):
        best = -1e9
        for n, p, R, s in MARK:
            if n.startswith("FLOOR"): up = R[:, 1]; y = p[1] + (s[1] / 2 - (x - p[0]) * up[0] - (z - p[2]) * up[2]) / up[1]; l = np.abs(R.T @ (V(x, y, z) - np.array(p))) - np.array(s) / 2; best = max(best, y) if y < near + .6 and max(l) < 1e-6 else best
        return best
    assert len(STAIRS) == 5
    for w, c, L, foot, d0, d1, run in STAIRS:
        last = None
        for d in np.linspace(d1 + run - .02, .30, 60):
            q = w.p(c, 0, d); x, z = world(q[0], q[2]); want = L if d < d1 else L + (foot - L) * (d - d1) / run; y = surface(x, z, want); assert abs(y - want) < .05, f"stair at {c:.1f}: collider {y:.2f}, stair {want:.2f} at depth {d:.2f}"; assert last is None or abs(y - last) < .12; last = y
            for n, p, R, s in MARK:
                if not n.startswith("FLOOR"): h = np.array(s) / 2; l = np.abs(R.T @ (V(x, y + .95, z) - np.array(p) - (UP * s[1] / 2 if n.startswith("POLE") else 0))) - h; assert not (l[0] < .28 and l[1] < .7 and l[2] < .28), f"{n} blocks the stair at depth {d:.2f}"


def verify_glb(path):
    data = path.read_bytes(); n = struct.unpack_from("<I", data, 12)[0]; j = json.loads(data[20:20 + n]); blob = data[28 + n:]; tris, lo, hi = 0, np.full(3, 1e9), np.full(3, -1e9); names = {q["name"]: q for q in j["nodes"]}
    for q in (*OBJECTS, "DaVinciSchool_Markers"): assert q in names, f"missing node {q}"
    kids = [j["nodes"][i]["name"] for i in names["DaVinciSchool_Markers"]["children"]]; assert len(kids) == len(MARK) and all(sum(k.startswith(p) for k in kids) for p in KINDS)
    for m in j["meshes"]:
        for p in m["primitives"]:
            a = j["accessors"][p["attributes"]["POSITION"]]; tris += j["accessors"][p["indices"]]["count"] // 3; lo, hi = np.minimum(lo, a["min"]), np.maximum(hi, a["max"]); mat = j["materials"][p["material"]]["name"]; assert "TEXCOORD_0" in p["attributes"] and ("COLOR_0" in p["attributes"] or mat in GLASS), mat
    check_bounds(lo, hi); assert MIN_TRIS <= tris <= MAX_TRIS, tris; mats = {m["name"]: m for m in j["materials"]}; assert set(mats) == set(MATS), sorted(mats)
    for k, (_, al, _) in GLASS.items(): assert mats[k]["alphaMode"] == "BLEND" and abs(mats[k]["pbrMetallicRoughness"]["baseColorFactor"][3] - al) < .01
    for k, m in mats.items():
        if k not in GLASS: assert "baseColorTexture" in m["pbrMetallicRoughness"] and "metallicRoughnessTexture" in m["pbrMetallicRoughness"] and "normalTexture" in m and "occlusionTexture" in m, f"{k} lost a map"
    for k in ("DV_Interior", "DV_Signage"): assert "emissiveTexture" in mats[k], k
    assert len(j["images"]) == 17, len(j["images"]); tmp = Path(tempfile.mkdtemp(prefix="davinci_verify_"))
    try:
        for i, im in enumerate(j["images"]):
            bv = j["bufferViews"][im["bufferView"]]; raw = blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]; assert raw[:8] == b"\x89PNG\r\n\x1a\n", im.get("name"); p = tmp / f"{i}.png"; p.write_bytes(raw); q = bpy.data.images.load(str(p)); q.colorspace_settings.name = "Non-Color"; a = np.empty(len(q.pixels), np.float32); q.pixels.foreach_get(a); a = a.reshape(-1, q.channels)[:, :3]
            print(f"  PNG {im.get('name', i):<26} {q.size[0]}x{q.size[1]}  max {a.max() * 255:.0f}  mean {a.mean() * 255:.0f}  {len(raw) / 1e6:.2f} MB"); assert tuple(q.size) == (N, N) and a.max() > .5 and a.std() > .005, f"{im.get('name')} is black, flat or the wrong size"; bpy.data.images.remove(q)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    print(f"RESULT {path.name}: {tris} tris, {len(mats)} materials, {len(j['images'])} PNGs, {len(kids)} markers, {len(data) / 1e6:.1f} MB, bounds {lo.round(2)} .. {hi.round(2)}")


# ------------------------------------------------------------------------------------------------ inspection sheet
VIEWS = [("everett_front", (1.5, 45.3, -27.0), (0.0, 50.6, 0.0), 24, 1.0), ("corner_northeast", (66.0, 47.0, -27.0), (18.0, 50.2, 6.0), 26, 1.0),      # name, eye and target in the building frame, lens, daylight
         ("rear_southwest", (-52.0, 68.0, 88.0), (-1.0, 49.0, 26.0), 32, 1.0), ("dusk_portico", (-4.6, 45.1, -15.5), (-.2, 48.8, -1.0), 22, .10)]


def studio_ground():
    """Lawn, street and sidewalk for the render only, draped on the DEM in the building frame."""
    out = []; cut = lambda a, b, n: np.linspace(a, b, n + 1)
    for name, xs, zs, lift in (("Lawn", cut(-110, 110, 44), cut(SIDEWALK, 130, 40), .0), ("Street", cut(-110, 110, 44), cut(-60, -16.6, 10), .05), ("Sidewalk", cut(-110, 110, 44), cut(-16.9, SIDEWALK, 1), .26)):
        out += [(name, [(*(world(x, z)[:1]), g(x, z) + lift, world(x, z)[1]) for x, z in ((a, d), (b, d), (b, c), (a, c))]) for a, b in zip(xs, xs[1:]) for c, d in zip(zs, zs[1:])]
    return out


def render_sheet(out):
    """Re-import the exported file into an empty scene and render what the game will get."""
    bpy.ops.wm.read_factory_settings(use_empty=True); bpy.ops.import_scene.gltf(filepath=str(OUT)); out.mkdir(parents=True, exist_ok=True); sc = bpy.context.scene; B = lambda p: Vector((p[0], -p[2], p[1])); W = lambda p: (world(p[0], p[2])[0], p[1], world(p[0], p[2])[1])
    for name, c in (("Lawn", (.075, .12, .045, 1)), ("Street", (.065, .065, .07, 1)), ("Sidewalk", (.34, .33, .31, 1))):
        Q = [q for n, q in studio_ground() if n == name]; me = bpy.data.meshes.new(name); me.from_pydata([B(p) for q in Q for p in q], [], [tuple(range(4 * i, 4 * i + 4)) for i in range(len(Q))]); m = bpy.data.materials.new(name); m.use_nodes = True
        m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = c; m.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = .9; me.materials.append(m); sc.collection.objects.link(bpy.data.objects.new(name, me))
    w = bpy.data.worlds.new("Sky"); w.use_nodes = True; bg = w.node_tree.nodes["Background"]; sc.world = w; sun = bpy.data.lights.new("Sun", "SUN"); sun.color = (1, .94, .85); sun.angle = math.radians(2); so = bpy.data.objects.new("Sun", sun); sc.collection.objects.link(so)
    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam")); cam.data.clip_end = 600; sc.collection.objects.link(cam); sc.camera = cam; sc.render.engine = "CYCLES"; sc.cycles.samples = 64; sc.cycles.use_denoising = True; sc.cycles.transparent_max_bounces = 16
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 960, 640, 100; sc.render.image_settings.file_format = "PNG"; sc.view_settings.view_transform = "AgX"; tiles = []
    for name, at, to, lens, day in VIEWS:
        at, to = B(W(at)), B(W(to)); cam.location = at; cam.rotation_euler = (to - at).to_track_quat("-Z", "Y").to_euler(); cam.data.lens = lens; rear = name.startswith("rear")
        so.rotation_euler = Vector(B((.55, -.70, -.62) if rear else (-.52, -.66, .60))).to_track_quat("-Z", "Y").to_euler(); sun.energy = 3.4 if day > .5 else 0.0; bg.inputs[0].default_value = (.42, .55, .78, 1) if day > .5 else (.16, .20, .42, 1); bg.inputs[1].default_value = .9 if day > .5 else .35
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
    bpy.ops.wm.read_factory_settings(use_empty=True); build(); tmp = Path(tempfile.mkdtemp(prefix="davinci_tex_"))
    try:
        to_objects(make_materials(tmp, textures())); OUT.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", export_yup=True, export_apply=False, export_image_format="AUTO", export_tangents=True, export_vertex_color="ACTIVE", export_all_vertex_colors=False, export_animations=False, export_cameras=False, export_lights=False)
        patch_glb(OUT); verify_glb(OUT)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    if RENDER: render_sheet(RENDER)


if __name__ == "__main__":
    main()
