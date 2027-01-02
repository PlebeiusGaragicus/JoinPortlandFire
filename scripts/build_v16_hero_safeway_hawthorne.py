#!/usr/bin/env python3
"""
V16  SAFEWAY ON HAWTHORNE HERO  (2800 SE Hawthorne Blvd, 1S1E01CB-200-B1, Safeway #3134, rebuilt 2011, opened 21 March 2012)
----------------------------------------------------------------------------------------------------------------------------
Blender --background --python scripts/build_v16_hero_safeway_hawthorne.py [-- --render /tmp/v16_hero_safeway_hawthorne_sheet] [--out x.glb]
python3 scripts/build_v16_hero_safeway_hawthorne.py --dry-run [--textures DIR]     geometry, budget, bounds, texture checks; no Blender
  --shift-x M   move the whole store M metres east of the survey (default 0; see "Alignment")

Sources (looked at, not invented):
  data/buildings.geojson            surveyed sixteen-corner footprint, projected with the repo's LocalProjection constants
  godot_sim/data/sim_runtime.json   the DEM every foundation, apron and prop stands on
  local.safeway.com store page      AS-BUILT photo of the NE corner: dark red-brown brick, tan stucco, bronze cornices, standing-seam
                                    awnings, tile-roofed tower turned 45 degrees over a cut corner, red S emblem over black SAFEWAY,
                                    Starbucks roundel on the east wall, Pharmacy letters over the east entrance, PARKING on the low wall
  handpdx.org, Jul 2010             Safeway's coloured Hawthorne elevation (every bay, height and awning below is scaled off it) and the
                                    site and garage plans XC-101/102, 3 May 2010: store floor 171.66 ft, garage floor 157.66 ft
  PortlandMaps Summer 2024 ortho    tower roofs, pavilion returns, tile mansard, solar rows, condensers, ducts, NW terrace, ramp, docks
  OpenStreetMap                     garage lanes: one way in along the east wall, out through the west wall at SE 27th
  Portland Mercury, 21 Mar 2012     opening day; the garage empties at SE 27th and Clay

Where the brief and the evidence disagree, the evidence wins. The block runs from SE 27th to the 28th Ave drive, not 28th to 30th.
The NW corner is not a curved atrium: both front corners are cut at 45 degrees and carry a glazed bay, the S emblem and a tower. The
SAFEWAY letters are black beside a red emblem (WORDMARK_RED turns them red). The drawing put SAFEWAY over the east door and Pharmacy
in the middle; the photo shows Pharmacy over the east door, so SAFEWAY is placed over the west door, by inference.
Interpretation, because no picture shows them: the west and south walls, interior positions, which window carries which decal.

Alignment: the survey polygon lies 6.9 m west of the same walls on the 2024 ortho and of the OSM streets. The brief fixes the surveyed
position, so that is the default; the real 4.5 m deep west arm of the corner terrace then has no room before the SE 27th sidewalk and is
left out. It comes back by itself with --shift-x 6.9.
The terrain cannot be dug, so the east ramp is paved at grade and ends in a headhouse instead of dipping under the loading yard.

Geometry is authored in Godot world metres (x east, y up, z south) and exported 1:1, so the GLB mounts at Vector3.ZERO.
Collider volumes travel as empties under SafewayHawthorne_Markers (BOX_, FLOOR_, BOLLARD_, PROP_, CORRAL_; scale = size).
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
    if _py and "SAFEWAY_REEXEC" not in os.environ:
        os.execve(str(_py[-1]), [str(_py[-1]), *sys.argv], {**os.environ, "SAFEWAY_REEXEC": "1"})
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
OUT = arg("--out", ROOT / "godot_sim" / "assets_v4" / "v16_hero_safeway_hawthorne.glb").resolve()
RENDER = arg("--render")
SHIFT_X = arg("--shift-x", 0.0, float)
BLDG_ID = "1S1E01CB-200-B1"
MIN_TRIS, MAX_TRIS = 13000, 17500
WORDMARK_RED = False
N = 2048                                                # every texture is N x N
RNG = random.Random(2800)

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
    """Footprint corners in survey order, NE first and anticlockwise, through geo_utils.LocalProjection's constants."""
    st9 = json.loads((ROOT / "data/station9_location.json").read_text()); lat0, lon0 = st9["lat"], st9["lon"]
    r = math.radians(lat0); k_lat = 111132.92 - 559.82 * math.cos(2 * r) + 1.175 * math.cos(4 * r); k_lon = 111412.84 * math.cos(r) - 93.5 * math.cos(3 * r)
    f = next(f for f in json.loads((ROOT / "data/buildings.geojson").read_text())["features"] if f["properties"]["BLDG_ID"] == BLDG_ID)
    P = [((c[0] - lon0) * k_lon, -(c[1] - lat0) * k_lat) for c in f["geometry"]["coordinates"][0][:-1]]
    box_ = (min(p[0] for p in P), max(p[0] for p in P), min(p[1] for p in P), max(p[1] for p in P))
    assert len(P) == 16 and all(abs(a - b) < .15 for a, b in zip(box_, (-1227.9, -1138.1, -149.1, -82.1))), ("the survey polygon changed", box_)
    return [(x + SHIFT_X, z) for x, z in P]


SURVEY = surveyed_ring()
XE, XW, ZN, ZS = max(p[0] for p in SURVEY), min(p[0] for p in SURVEY), min(p[1] for p in SURVEY), max(p[1] for p in SURVEY)
IN_N, IN_E, IN_W = .60, .80, .50                        # the brick walls stand this far inside the survey line, which the pavilions touch
CNE, CNW = 3.70, 4.20                                   # corner cuts; the tower behind each is a square of side c * sqrt 2
xe, xw, zn = XE - IN_E, XW + IN_W, ZN + IN_N
_a, _b = SURVEY[3], SURVEY[5]; _t = (xw - _a[0]) / (_b[0] - _a[0])
SOUTH = [(xw, _a[1] + (_b[1] - _a[1]) * _t)] + SURVEY[5:14] + [(xe, SURVEY[14][1])]                # rear wall, SE 27th to the east ramp
RING = SOUTH + [(xe, zn + CNE), (xe - CNE, zn), (xw + CNW, zn), (xw, zn + CNW)]
WALK = .26                                              # pbot_sidewalks_v4 lies this far above the DEM
walk = lambda x, z: dem(x, z) + WALK
DEM_MIN = min(dem(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t) for a, b in zip(RING, RING[1:] + RING[:1]) for t in np.linspace(0, 1, 21))
Y_SKIRT = DEM_MIN - 1.20
F = 52.96                                               # store floor: 171.66 ft City datum + 0.64 m; level with the walk at the east door (garage floor 4.27 m lower)
Y_SILL, Y_HEAD, Y_AWN = F + 1.35, F + 4.70, F + 2.90    # shop windows; the awnings hang over their upper half
Y_BRK, Y_TOP = F + 6.70, F + 8.60                       # top of brick, coping of the brick walls
Y_EAST, Y_WEST, Y_MID = F + 10.20, F + 9.60, F + 8.50   # entrance pavilions, mansard eave
Y_EAVE, Y_APEX, Y_REAR = F + 10.75, F + 13.15, F + 7.70 # tower eave and apex, plain rear parapet
Y_ROOF, Y_CEIL = F + 7.00, F + 4.95
KERB_W = -1228.0                                        # building side of the SE 27th sidewalk in pbot_sidewalks_v4


def srgb(r, g, b, k=1.0):
    f = lambda c: ((c / 255.0) / 12.92 if c <= 10.31 else ((c / 255.0 + 0.055) / 1.055) ** 2.4) * k
    return (f(r), f(g), f(b), 1.0)


WHITE = (1.0, 1.0, 1.0, 1.0)
BLACK, STEEL, GREYST, GALV = srgb(30, 31, 34), srgb(52, 55, 58), srgb(98, 102, 104), srgb(176, 180, 184)
BRONZE, AWNING, TAN, CREAM, KHAKI = srgb(74, 66, 58), srgb(126, 120, 110), srgb(206, 178, 138), srgb(222, 206, 176), srgb(178, 160, 130)
RED, SAFETY, CASTC, OFFWHITE = srgb(214, 24, 38), srgb(244, 190, 32), srgb(214, 204, 186), srgb(232, 230, 224)
CHROME, RUBBER, SBGREEN = srgb(226, 230, 234), srgb(24, 24, 26), srgb(0, 98, 65)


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
BRICK_M = 3.2                                           # the brick sheet tiles every 3.2 m: 42 courses of 16 modular bricks
# Trim bands run the full width and repeat along u. name: (pixel rows, metres tall, metres wide, repeats upwards)
TBANDS = {"STUCCO": (640, 2.5, 8.0, True), "SEAM": (192, 2.2, 8.0, False), "STEEL": (96, .30, 8.0, False), "METAL": (96, .30, 8.0, False), "PAINT": (96, .30, 8.0, False),
          "CAST": (128, .40, 6.4, False), "LOUVER": (128, .60, 9.6, False), "CMU": (384, 1.2, 7.68, True), "PLINTH": (160, .60, 7.68, False), "WOOD": (128, .40, 6.4, False)}
GBANDS = {"CONC": (576, 3.0, 6.0, True), "ROOF": (576, 4.0, 9.84, True), "ASPH": (256, 2.0, 8.0, True), "TILE": (384, 1.6, 6.4, True), "SOLAR": (256, 1.0, 8.0, False)}
IBANDS = {"FLOOR": (256, 3.0, 24.0, True), "CEIL": (128, 1.5, 24.0, True), "GREY": (40, .5, 8.0, False), "PLASTER": (32, .5, 8.0, False), "MAPLE": (56, .4, 10.0, False)}


def _rows(bands, total):
    y, out = 0, {}
    for k, b in bands.items():
        out[k] = (y, y + b[0]); y += b[0]
    assert y == total, y
    return out


SHEETS = {"SW_TrimMetal": (TBANDS, _rows(TBANDS, N)), "SW_RoofGround": (GBANDS, _rows(GBANDS, N)), "SW_Interior": (IBANDS, _rows(IBANDS, 512))}
BAND_OF = {k: m for m, (b, _) in SHEETS.items() for k in b}
# Picture regions in pixels (x, y, w, h), y down. Interior pictures start below the interior bands.
IREG = {"CANS": (0, 512, 1024, 384), "DRINKS": (1024, 512, 1024, 384), "FREEZER": (0, 896, 1024, 320), "DELI": (1024, 896, 1024, 320),
        "BAKERY": (0, 1216, 768, 224), "RX": (768, 1216, 768, 224), "ESPRESSO": (1536, 1216, 512, 224), "GARAGE": (0, 1440, 768, 288), "LIFT": (768, 1440, 256, 288),
        **{f"PROD{i}": (1024 + 256 * (i % 4), 1440 + 144 * (i // 4), 256, 144) for i in range(8)}, **{f"FLOWER{i}": (256 * i, 1728, 256, 160) for i in range(4)},
        "CHECKOUT": (1024, 1728, 512, 160), "WATER": (1536, 1728, 512, 160), "WINE": (0, 1888, 1024, 160), "MAGS": (1024, 1888, 1024, 160)}
HEADS = ("PHARMACY", "BAKERY", "DELI", "PRODUCE", "FLORAL", "STARBUCKS", "DAIRY", "SEAFOOD")
DECALS = ("PHARMACY", "BAKERY", "STARBUCKS", "FLORAL", "DELI", "WINE")
SREG = {"EMBLEM": (0, 0, 512, 512), "ROUNDEL": (512, 0, 384, 384), **{"HD_" + k: (896 + 576 * (i % 2), 112 * (i // 2), 576, 112) for i, k in enumerate(HEADS)},
        **{"DC_" + k: (512 * (i % 4), 512 + 160 * (i // 4), 512, 160) for i, k in enumerate(DECALS)}, "HOURS": (1024, 672, 256, 320), **{f"POSTER{i}": (1280 + 256 * i, 672, 256, 320) for i in range(3)},
        "PARKIN": (0, 832, 1024, 160), "PARKOUT": (0, 992, 1024, 160), "CLEAR": (1024, 992, 1024, 128), "WELCOME": (1024, 1120, 1024, 128), **{f"AISLE{i}": (256 * i, 1152, 256, 160) for i in range(4)},
        "LANE": (1024, 1248, 256, 160), "CARTS": (1280, 1248, 384, 160), "NUMBER": (1664, 1248, 384, 160), "EXIT": (0, 1312, 192, 96), "AUTODOOR": (192, 1312, 192, 192), "DOCK": (384, 1312, 512, 128),
        "PROPANE": (0, 1504, 512, 288), "AFRAME": (512, 1472, 320, 384), "TACTILE": (896, 1440, 512, 128), "VENT": (1408, 1440, 320, 320), "FAN": (1728, 1440, 256, 256)}
SWATCH = {n: i for i, n in enumerate(["white", "warm", "red", "green", "ink", "amber", "black", "ice"])}
SW_Y = 1936                                             # row of flat glowing swatches, 64 px each
REGIONS = {**{k: ("SW_Interior", r) for k, r in IREG.items()}, **{k: ("SW_Signage", r) for k, r in SREG.items()}}
MATS = ("SW_Brick", "SW_TrimMetal", "SW_RoofGround", "SW_Interior", "SW_Signage", "SW_GlassClear", "SW_GlassTint")

# ------------------------------------------------------------------------------------------------ mesh buckets
BUCKETS, OBJ = {}, "Safeway_Building"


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
        uv = np.array([(p @ s / BRICK_M, p @ t_ax / BRICK_M) for p in pts]); emit("SW_Brick", pts, uv - np.floor(uv.min(0)), cols); return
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
    emit("SW_Signage", pts, [((SWATCH[sw] * 64 + 32) / N, 1 - (SW_Y + 32) / N)] * len(pts), col, faces, smooth)


def glass(pts, out, mat="SW_GlassClear"):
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


# ------------------------------------------------------------------------------------------------ layout
def nw(a, b, d=0.0):
    """North-facing wall between a and b metres west of the survey's east line, d metres in front of the brick wall (north positive)."""
    return Wall((XE - a, zn - d), (XE - b, zn - d))


def P(u, y, d):
    """Interior point: u metres west of the east line, d metres south of the survey's north line."""
    return V(XE - u, y, ZN + d)


# Bays along Hawthorne, metres west of the survey's east line, scaled off the 2010 elevation (24.7 px per metre)
U0, U1 = IN_E + CNE, XE - xw - CNW                      # ends of the straight north wall
PAV_E, MID, PAV_W = (11.9, 23.6), (38.4, 57.0), (69.4, 78.5)
DOOR_E, DOOR_W = (15.4, 21.7), (71.5, 76.2)
PAV_D, RECESS = .58, 1.50                               # how far the pavilions step forward, how deep their doors stand
WIN_A, WIN_B, WIN_D, WIN_F = [(5.3, 11.3)], [(25.0, 28.8), (30.2, 34.1)], [(57.9, 62.0), (63.8, 68.1)], [(79.3, 83.4)]
WIN_M = [(39.8, 42.8), (44.0, 47.0), (48.4, 51.4), (52.6, 55.6)]
NICHE = (35.9, 38.0)                                    # recessed egress bay beside the mansard
# East and west returns, as z ranges (north, south) off the ortho
E_PAV, W_PAV = (-136.0, -123.8), (-132.0, -122.7)
GATE = (-102.8, -97.6)                                  # garage exit in the west wall
RAMP_X, RAMP_Z = (XE + 3.70, XE + 8.50), (-96.0, -123.6)                          # east ramp lane: the OSM service way, 4.8 m wide
if SHIFT_X: RAMP_X = (XE + .9, XE + 5.5)
RAMP_H = 2.35
# Corner terrace (ortho): north edge, west edge, east end
PAT_N, PAT_W, PAT_E = ZN - 1.15, max(XW - 4.5, KERB_W), 80.4


# ------------------------------------------------------------------------------------------------ outline lettering as real geometry
def _ear_clip(P):
    """Triangulate a simple anticlockwise polygon (list of 2D points)."""
    I, out = list(range(len(P))), []; cr = lambda a, b, c: (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    while len(I) > 3:
        best = None
        for k in range(len(I)):
            i, j, l = I[k - 1], I[k], I[(k + 1) % len(I)]; a, b, c = P[i], P[j], P[l]; A = cr(a, b, c)
            if A <= 1e-12: continue
            if any(P[m] not in (a, b, c) and cr(a, b, P[m]) >= -1e-12 and cr(b, c, P[m]) >= -1e-12 and cr(c, a, P[m]) >= -1e-12 for m in I): continue
            q = A / max((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2, (b[0] - c[0]) ** 2 + (b[1] - c[1]) ** 2, (c[0] - a[0]) ** 2 + (c[1] - a[1]) ** 2)
            if best is None or q > best[0]: best = (q, k, (i, j, l))
        if best is None:                                # only slivers along the bridges are left
            k = min(range(len(I)), key=lambda k: abs(cr(P[I[k - 1]], P[I[k]], P[I[(k + 1) % len(I)]]))); I.pop(k); continue
        out.append(best[2]); I.pop(best[1])
    return out + [tuple(I)]


def _thin(p, tol):
    """Douglas-Peucker: drop outline points that bend less than tol."""
    if len(p) < 3: return p
    (x0, y0), (x1, y1) = p[0], p[-1]; L = max(math.hypot(x1 - x0, y1 - y0), 1e-9); d = [abs((x1 - x0) * (y - y0) - (y1 - y0) * (x - x0)) / L for x, y in p]; i = max(range(len(p)), key=d.__getitem__)
    return [p[0], p[-1]] if d[i] < tol else _thin(p[:i + 1], tol)[:-1] + _thin(p[i:], tol)


def glyphs(f, text, steps, track=0.0, tol=.012):
    """[(loops, points, triangles)] per solid shape and the overall box, in units of cap height. Outer loops clockwise, as in TrueType."""
    fo = font(f); cap = max(y for c in fo.glyph(fo.map[ord("H")]) for _, y, _ in c) / fo.em; area = lambda p: sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(p, p[1:] + p[:1])) / 2; L = []
    for p in fo.outline(text, track, steps):
        q = [(float(x) / cap, float(y) / cap) for x, y in p]; q = [a for a, b in zip(q, q[-1:] + q[:-1]) if math.hypot(a[0] - b[0], a[1] - b[1]) > .004]
        k = max(range(len(q)), key=lambda i: math.hypot(q[i][0] - q[0][0], q[i][1] - q[0][1])) if len(q) > 2 else 0
        if k: q = _thin(q[:k + 1], tol)[:-1] + _thin(q[k:] + q[:1], tol)[:-1]; L.append(q)
    inside = lambda pt, p: sum(((a[1] > pt[1]) != (b[1] > pt[1])) and pt[0] < (b[0] - a[0]) * (pt[1] - a[1]) / (b[1] - a[1]) + a[0] for a, b in zip(p, p[1:] + p[:1])) % 2 == 1
    outers, holes, out = [p for p in L if area(p) < 0], [p for p in L if area(p) > 0], []
    for o in outers:
        mine = [h for h in holes if inside(h[0], o)]; ring = o[::-1]
        for h in sorted(mine, key=lambda h: -max(x for x, _ in h)):                               # bridge each counter to the nearest visible corner
            c = h[::-1]; seg = lambda a, b, c_, d: (lambda s: s(a, b, c_) * s(a, b, d) < -1e-15 and s(c_, d, a) * s(c_, d, b) < -1e-15)(lambda p, q, r: (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]))
            edges = list(zip(ring, ring[1:] + ring[:1])) + list(zip(c, c[1:] + c[:1]))
            _, i, j = min((math.hypot(ring[i][0] - c[j][0], ring[i][1] - c[j][1]), i, j) for i in range(len(ring)) for j in range(len(c)) if not any(seg(ring[i], c[j], a, b) for a, b in edges))
            ring = ring[:i + 1] + c[j:] + c[:j + 1] + ring[i:]
        tri = [t for t in _ear_clip(ring) if len(set(t)) == 3]; got = sum(area([ring[k] for k in t]) for t in tri); want = -area(o) - sum(area(h) for h in mine); assert abs(got - want) < .02 * want, (text, got, want)
        out.append(([o] + mine, ring, tri))
    X = [x for p in L for x, _ in p]; return out, min(X), max(X)


def word(w, text, uc, v0, cap, face, side, depth=.10, d0=.03, f="hum", steps=3, track=0.02, left=None, tol=.012, sides=True):
    """Channel letters on wall w, centred at uc (or starting at left). face: glowing swatch. Returns the two ends."""
    G, lo, hi = glyphs(f, text, steps, track, tol); u0 = (uc - (hi - lo) * cap / 2 if left is None else left) - lo * cap; at = lambda p, d: w.p(u0 + p[0] * cap, v0 + p[1] * cap, d)
    for loops, pts, tri in G:
        E(face, [at(p, d0 + depth) for p in pts], faces=tri)
        for l in loops if sides else ():
            for a, b in zip(l, l[1:] + l[:1]): T("PAINT", [at(a, d0), at(b, d0), at(b, d0 + depth), at(a, d0 + depth)], side, w.u * (a[1] - b[1]) + UP * (b[0] - a[0]))
    return u0 + lo * cap, u0 + hi * cap


def medallion(w, region, u, v, r, depth=.14, d0=.03, side=RED, n=24, sq=2.0):
    """Extruded sign with a picture face; sq above 2 squares the circle off, as on the Safeway emblem."""
    C = [(math.copysign(abs(math.cos(t)) ** (2 / sq), math.cos(t)), math.copysign(abs(math.sin(t)) ** (2 / sq), math.sin(t))) for t in (2 * math.pi * (k + .5) / n for k in range(n))]
    mat, (X, Y, W, H) = REGIONS[region]; at = lambda c, d: w.p(u + r * c[0], v + r * c[1], d)
    emit(mat, [at(c, d0 + depth) for c in C], [((X + W * (.5 + .49 * a)) / N, 1 - (Y + H * (.5 - .49 * b)) / N) for a, b in C], WHITE, [(0, k, k + 1) for k in range(1, n - 1)])
    for a, b in zip(C, C[1:] + C[:1]): T("PAINT", [at(a, d0), at(b, d0), at(b, d0 + depth), at(a, d0 + depth)], side, w.u * (a[0] + b[0]) + UP * (a[1] + b[1]))


# ------------------------------------------------------------------------------------------------ facade parts
def rod(a, b, r=.016):
    tube("STEEL", a, b, r, r, 3, GREYST)


def awning(w, a, b, top=Y_HEAD + .18, low=Y_AWN, proj=1.05, pitch=.68):
    """Standing-seam metal awning with returns, a valance and raised seams."""
    dv, slope = .12, V(0, top - low, 0) - w.n * (proj - .05); n = unit(np.cross(w.u, slope)); n = n if n[1] > 0 else -n
    T("SEAM", [w.p(a, low, proj), w.p(b, low, proj), w.p(b, top, .05), w.p(a, top, .05)], AWNING, n); T("STEEL", [w.p(a, low, proj - .01), w.p(b, low, proj - .01), w.p(b, top - .03, .04), w.p(a, top - .03, .04)], mul(AWNING, .6), -n)
    w.q("STEEL", a, b, low - dv, low, proj, AWNING); w.q("STEEL", a, b, low - dv, low, proj - .02, mul(AWNING, .6), back=True)
    for u, o in ((a, -w.u), (b, w.u)): T("STEEL", [w.p(u, low - dv, .0), w.p(u, low - dv, proj), w.p(u, low, proj), w.p(u, top, .05), w.p(u, top, .0)], mul(AWNING, .85), o)
    k = max(2, round((b - a) / pitch))
    for i in range(k + 1):
        u = a + .02 + (b - a - .04) * i / k; A, B = w.p(u, low, proj), w.p(u, top, .05); h = n * .045
        for s in (-1, 1): T("PAINT", [A + w.u * s * .022, B + w.u * s * .022, B + h, A + h], AWNING, n + w.u * s * 2)


def shop_window(w, h, lights=2, decal=None, blind=False, sill=True):
    """Bronze-framed shop window set .18 m into the wall. blind: a stucco panel instead of glass."""
    u0, u1, v0, v1 = h; d = -.18
    if blind: w.q("STUCCO", u0, u1, v0, v1, d, KHAKI); return
    fr = lambda a, b, lo, hi, e=True: w.b("STEEL", a, b, lo, hi, d - .05, d + .05, BRONZE, ends=e, top=not e, bottom=not e)
    for lo, hi in ((v0, v0 + .08), (v1 - .08, v1)): fr(u0, u1, lo, hi, False)
    for i in range(lights + 1): u = u0 + (u1 - u0) * i / lights; fr(max(u0, u - .035), min(u1, u + .035), v0 + .08, v1 - .08)
    glass(w.r(u0, u1, v0 + .08, v1 - .08, d), w.n)
    if sill: w.b("CAST", u0 - .10, u1 + .10, v0 - .14, v0, 0, .07, CASTC, bottom=True)
    if decal: c = (u0 + u1) / 2; W = min(1.9, (u1 - u0) / lights * .86); c += 0 if lights % 2 else (u1 - u0) / lights / 2; S("DC_" + decal, w.r(c - W / 2, c + W / 2, v0 + .22, v0 + .22 + W * 160 / 512, d + .012))


def lantern(w, u, v=F + 3.05):
    """Brushed cylinder sconce, lit up and down, as on every pier in the photograph."""
    c = w.p(u, v, .16); w.b("METAL", u - .05, u + .05, v - .05, v + .05, 0, .10, GALV, ends=False); tube("METAL", c - UP * .20, c + UP * .20, .08, .08, 5, GALV)
    for s in (-1, 1): E("warm", [c + UP * s * .20 + .075 * (a * w.u + b * w.n) for a, b in ((-1, 0), (0, -1), (1, 0), (0, 1))], UP * s)


def low(w):
    """Bottom of the visible wall: just under grade all along it."""
    return min([F - .45] + [dem(*w.xz(u)) - .15 for u in np.linspace(0, w.L, 9)])


def cornice(w, top, e0=0, e1=0, deep=.30, h=.75, back=Y_ROOF):
    """Bronze metal cornice in three steps with a coping, and the membrane flashing behind it."""
    w.run("STEEL", [(0, top - h), (.10, top - h), (.10, top - h * .68), (.16, top - h * .60), (deep, top - h * .24), (deep, top), (-.35, top + .03)], e0, e1, BRONZE); w.run("ROOF", [(-.35, top + .03), (-.35, back - .02)], e0, e1)


def bracket(w, u, v, h=.34, d=.26, t=.13, col=BRONZE):
    """Scrolled corbel reduced to a wedge."""
    for s, o in ((u - t / 2, -w.u), (u + t / 2, w.u)): T("STEEL", [w.p(s, v - h, 0), w.p(s, v - h * .45, d * .55), w.p(s, v, d), w.p(s, v, 0)], col, o)
    T("STEEL", [w.p(u - t / 2, v - h, 0), w.p(u + t / 2, v - h, 0), w.p(u + t / 2, v - h * .45, d * .55), w.p(u - t / 2, v - h * .45, d * .55)], col, w.n - UP); T("STEEL", [w.p(u - t / 2, v - h * .45, d * .55), w.p(u + t / 2, v - h * .45, d * .55), w.p(u + t / 2, v, d), w.p(u - t / 2, v, d)], col, w.n - UP * .5)


def brick_bay(w, holes=(), e0=0, e1=0, top=Y_TOP, back=Y_ROOF):
    """The ordinary street wall: brick, two precast courses, a stucco frieze with tabs, the cornice."""
    lo = low(w); w.skin("BRICK", 0, w.L, lo, Y_BRK, holes)
    for h in holes: w.reveal("BRICK", h, .32)
    w.b("CAST", 0, w.L, F + .42, F + .56, 0, .045, CASTC, ends=True, bottom=True); w.b("CAST", 0, w.L, F + 5.08, F + 5.22, 0, .045, CASTC, ends=True, bottom=True)
    w.b("CAST", 0, w.L, Y_BRK - .05, Y_BRK + .12, 0, .07, CASTC, ends=True, bottom=True); w.q("STUCCO", 0, w.L, Y_BRK + .12, top - .60, 0, TAN)
    n = max(1, round(w.L / 2.6))
    for i in range(n): u = w.L * (i + .5) / n; w.b("STEEL", u - .11, u + .11, top - .98, top - .74, 0, .09, BRONZE, bottom=True)
    cornice(w, top, e0, e1, back=back)


def skirt(w, lo, depth):
    """Foundation of a block that stands forward of the ring wall."""
    T("PLINTH", w.r(0, w.L, Y_SKIRT, lo + .02, -.01), mul(WHITE, .8), w.n)
    for u, o in ((0, -w.u), (w.L, w.u)): T("PLINTH", [w.p(u, Y_SKIRT, -.01), w.p(u, Y_SKIRT, -depth), w.p(u, lo + .02, -depth), w.p(u, lo + .02, -.01)], mul(WHITE, .8), o)


def pavilion(w, top, holes=(), depth=PAV_D, back=3.2, brackets=5, brick=F + 4.62, blind=(), base=Y_ROOF):
    """Taller stucco block standing forward of the brick wall on brick piers. back: how far its parapet returns over the roof."""
    lo = low(w); skirt(w, lo, depth); up = [h for h in holes if h[3] > brick]; w.skin("BRICK", 0, w.L, lo, brick, holes); w.skin("STUCCO", 0, w.L, brick, top - .9, holes, 0, TAN)
    for h in holes:
        if h not in blind: w.reveal("BRICK", h, .32 if h[2] > F + .5 else RECESS, sill=False, head=h[2] > F + .5)
    cuts = [0.0] + [u for h in up for u in h[:2]] + [w.L]
    for a, b in zip(cuts[::2], cuts[1::2]): w.b("CAST", a, b, brick - .08, brick + .10, 0, .06, CASTC, bottom=True)
    gaps = [0.0] + [u for h in sorted(holes) if h[2] < F + .5 for u in h[:2]] + [w.L]
    for a, b in zip(gaps[::2], gaps[1::2]): w.b("CAST", a, b, F + .42, F + .56, 0, .045, CASTC, bottom=True)
    for u, o in ((0, -w.u), (w.L, w.u)):                # returns to the brick wall, then back over the roof
        T("BRICK", [w.p(u, lo, 0), w.p(u, lo, -depth), w.p(u, brick, -depth), w.p(u, brick, 0)], mul(WHITE, .93), o); T("STUCCO", [w.p(u, brick, 0), w.p(u, brick, -depth), w.p(u, top - .5, -depth), w.p(u, top - .5, 0)], TAN, o)
        T("STUCCO", [w.p(u, base - .05, -depth), w.p(u, base - .05, -back), w.p(u, top - .5, -back), w.p(u, top - .5, -depth)], TAN, o)
        s = Wall(w.xz(u, -back), w.xz(u, 0)) if u == 0 else Wall(w.xz(u, 0), w.xz(u, -back)); cornice(s, top, 0 if u == 0 else 1, 1 if u == 0 else 0, .42, .9, base)
        T("STEEL", [s.p(0 if u == 0 else s.L, top - .9, 0), s.p(0 if u == 0 else s.L, top - .9, .10), s.p(0 if u == 0 else s.L, top, .42), s.p(0 if u == 0 else s.L, top + .03, -.35), s.p(0 if u == 0 else s.L, base, -.35), s.p(0 if u == 0 else s.L, base, 0)], BRONZE, -w.n)
    cornice(w, top, 1, 1, .42, .9, base)
    for i in range(brackets): bracket(w, .55 + (w.L - 1.1) * i / (brackets - 1), top - .86)


def entrance(w, a, b, half):
    """Recessed sliding doors, steel canopy and the shallow arch above it. w: pavilion front; a..b: opening."""
    c, top, q = (a + b) / 2, F + 4.0, Wall(w.xz(a, -RECESS), w.xz(b, -RECESS)); L = q.L; dh = F + 2.45
    T("STUCCO", [w.p(a, top, 0), w.p(b, top, 0), w.p(b, top, -RECESS), w.p(a, top, -RECESS)], CREAM, -UP)
    for k in range(3): u = a + (b - a) * (k + .5) / 3; E("white", [w.p(u + .17 * math.cos(t), top - .004, -.75 + .17 * math.sin(t)) for t in np.arange(8) * math.pi / 4], -UP)
    fr = lambda u0, u1, v0, v1, e=True: q.b("STEEL", u0, u1, v0, v1, -.06, .06, BRONZE, ends=e, top=not e, bottom=not e)
    for v0, v1 in ((dh, dh + .22), (top - .10, top)): fr(0, L, v0, v1, False)
    n = 4; glass(q.r(0, L, dh + .22, top - .10, 0), q.n)
    for i in range(n + 1): u = L * i / n; fr(max(0, u - .035), min(L, u + .035), dh + .22, top - .10)
    pw = L / 4
    for s in (-1, 1):                                   # fixed light at each side; the sliding leaf is parked open in front of it
        for o0, o1, d in ((1.0, 2.0, 0.0), (.86, 1.86, .07)):
            u0, u1 = sorted((L / 2 + s * o0 * pw, L / 2 + s * o1 * pw))
            for e in (u0, u1 - .055): q.b("METAL", e, e + .055, F + .01, dh, d - .025, d + .025, GALV, top=False)
            q.b("METAL", u0, u1, F + .01, F + .20, d - .025, d + .025, GALV, ends=False); glass(q.r(u0 + .05, u1 - .05, F + .20, dh, d), q.n)
        m = L / 2 + s * 1.36 * pw; S("AUTODOOR", q.r(m - .13, m + .13, F + 1.45, F + 1.71, .10))
    q.b("PAINT", L / 2 - .17, L / 2 + .17, dh + .05, dh + .17, .06, .13, BLACK, bottom=True); S("HOURS", q.r(.18, .50, F + 1.25, F + 1.65, .03))
    W = min(3.6, L - .4); S("WELCOME", q.r(L / 2 - W / 2, L / 2 + W / 2, dh + .40, dh + .40 + W / 8, .03))
    # canopy: deep bronze fascia, lit soffit, rods
    ca, cb, v, pr = c - half, c + half, F + 4.0, 1.55
    w.b("STEEL", ca, cb, v, v + .62, 0, pr, BRONZE); w.b("STEEL", ca - .10, cb + .10, v + .62, v + .82, 0, pr + .12, BRONZE, bottom=True); w.b("STEEL", ca - .04, cb + .04, v + .12, v + .20, pr, pr + .04, mul(BRONZE, 1.5), ends=True, bottom=True)
    T("METAL", [w.p(ca, v, 0), w.p(cb, v, 0), w.p(cb, v, pr), w.p(ca, v, pr)], OFFWHITE, -UP)
    for k in range(4): u = ca + (cb - ca) * (k + .5) / 4; E("white", [w.p(u - .45, v - .006, .70), w.p(u + .45, v - .006, .70), w.p(u + .45, v - .006, .88), w.p(u - .45, v - .006, .88)], -UP)
    # arch: a precast ring over a darker stucco tympanum
    r, rise, v0, n = half - .75, 1.62, v + .82, 12; arc = lambda k, e: (c + (r + e) * math.cos(math.pi * (1 - k / n)), v0 + (rise + e) * math.sin(math.pi * (1 - k / n)))
    T("STUCCO", [w.p(*arc(k, 0), .015) for k in range(n + 1)], KHAKI, w.n)
    for k in range(n):
        i0, i1, o0, o1 = arc(k, 0), arc(k + 1, 0), arc(k, .30), arc(k + 1, .30); T("CAST", [w.p(*i0, .10), w.p(*i1, .10), w.p(*o1, .10), w.p(*o0, .10)], CASTC, w.n, w.u)
        for (p, q2), sg in (((o0, o1), 1), ((i0, i1), -1)): T("CAST", [w.p(*p, 0), w.p(*q2, 0), w.p(*q2, .10), w.p(*p, .10)], CASTC, (w.u * ((p[0] + q2[0]) / 2 - c) + UP * ((p[1] + q2[1]) / 2 - v0 + .01)) * sg)


def tile_slope(pts, out, ribs=True):
    """Clay-tile roof plane. pts: eave left, eave right, then the top right to left. Raised rolls run up the slope."""
    pts = [V(*p) for p in pts]; T("TILE", pts, WHITE, out)
    if not ribs: return
    a, b = pts[:2]; s = unit(b - a); n = normal(pts); n = unit(n if n @ V(*out) > 0 else -n); up = np.cross(n, s); up = up if up[1] > 0 else -up; L = float((b - a) @ s); q = [(float((p - a) @ s), float((p - a) @ up)) for p in pts]
    for i in range(int(L / .74)):
        x = (i + .5) * L / int(L / .74); ys = [p[1] + (x - p[0]) * (r[1] - p[1]) / (r[0] - p[0]) for p, r in zip(q, q[1:] + q[:1]) if (p[0] - x) * (r[0] - x) < 0]; t = max(ys)
        if t < .35: continue
        A, B, h = a + s * x, a + s * x + up * (t - .04), n * .075
        for g in (-1, 1): T("TILE", [A + s * g * .095, B + s * g * .095, B + h, A + h], mul(WHITE, 1.05), n + s * g * 1.5)


def tower(w, c):
    """Corner tower: the cut corner wall w carries the shop front and the emblem; the square shaft turns 45 degrees above the roof."""
    s = w.L; lo, mid = low(w), F + 5.0; h = (s / 2 - 1.15, s / 2 + 1.15, Y_SILL, Y_HEAD)
    w.skin("BRICK", 0, s, lo, mid, [h]); w.reveal("BRICK", h, .32); shop_window(w, h, 2, None, sill=False); w.b("STUCCO", h[0], h[1], F + .56, Y_SILL, 0, .03, KHAKI, bottom=True); awning(w, h[0] - .14, h[1] + .14, low=Y_AWN, proj=1.05)
    w.b("CAST", 0, s, F + .42, F + .56, 0, .045, CASTC, ends=True, bottom=True); w.b("CAST", 0, s, mid - .02, mid + .14, 0, .07, CASTC, bottom=True); w.q("STUCCO", 0, s, mid + .14, Y_TOP - .6, 0, TAN)
    for u in (.58, s - .58): lantern(w, u)
    V0, V1 = w.p(0, 0), w.p(s, 0); xz = lambda p: (float(p[0]), float(p[2])); B0, B1 = V0 - w.n * s, V1 - w.n * s; faces = [w, Wall(xz(V1), xz(B1)), Wall(xz(B1), xz(B0)), Wall(xz(B0), xz(V0))]
    for k, f in enumerate(faces):
        y0 = Y_TOP - .6 if k == 0 else Y_ROOF - .05; H = [(s * (.5 + .27 * i) - .42, s * (.5 + .27 * i) + .42, F + 9.0, F + 10.15) for i in (-1, 0, 1)]
        f.skin("STUCCO", 0, s, y0, Y_EAVE, H, 0, TAN); f.q("PAINT", .3, s - .3, F + 8.9, F + 10.25, -.35, srgb(28, 30, 34))
        for hh in H: f.reveal("STUCCO", hh, .14, TAN); glass(f.r(*hh, -.10), f.n, "SW_GlassTint"); f.b("STEEL", (hh[0] + hh[1]) / 2 - .02, (hh[0] + hh[1]) / 2 + .02, hh[2], hh[3], -.10, -.05, BRONZE, top=False)
        f.b("CAST", 0, s, F + 8.82, F + 8.96, 0, .06, CASTC, ends=False, bottom=True); f.b("STEEL", 0, s, Y_EAVE - .30, Y_EAVE - .02, 0, .10, BRONZE, ends=True, bottom=True)
        for i in range(4): bracket(f, .35 + (s - .7) * i / 3, Y_EAVE - .02, .42, .55, .16)
        # the cornice line of the street walls carries on round the cut corner only
        if k == 0: f.run("STEEL", [(0, Y_TOP - .75), (.10, Y_TOP - .75), (.10, Y_TOP - .51), (.16, Y_TOP - .45), (.30, Y_TOP - .18), (.30, Y_TOP), (0, Y_TOP + .03)], +.414, +.414, BRONZE)
    m = (V0 + B1) / 2; o = .72; e = s / 2 + o; C = [m + w.u * a * e + w.n * b * e for a, b in ((-1, 1), (1, 1), (1, -1), (-1, -1))]; at = lambda p, y: V(p[0], y, p[2])
    for a, b in zip(C, C[1:] + C[:1]):
        n = unit((a + b) / 2 - m); T("STEEL", [at(a, Y_EAVE - .04), at(b, Y_EAVE - .04), at(b, Y_EAVE + .16), at(a, Y_EAVE + .16)], BRONZE, n); tile_slope([at(a, Y_EAVE + .16), at(b, Y_EAVE + .16), at(m, Y_APEX)], n + UP)
        tube("TILE", at(a, Y_EAVE + .18), at(m, Y_APEX), .11, .09, 5, mul(WHITE, .95))
    T("STEEL", [at(p, Y_EAVE - .04) for p in C], mul(BRONZE, .8), -UP); tube("TILE", at(m, Y_APEX - .1), at(m, Y_APEX + .22), .17, 0, 6)
    return m


# ------------------------------------------------------------------------------------------------ the street fronts
WALLS = []                                              # (wall, u0, u1, v0, v1) solid stretches, turned into BOX colliders
W_CNE, W_CNW = Wall((xe, zn + CNE), (xe - CNE, zn)), Wall((xw + CNW, zn), (xw, zn + CNW))


def win(a, b, off): return (a - off, b - off, Y_SILL, Y_HEAD)


def build_north():
    global OBJ
    OBJ = "Safeway_Building"
    for (a, b), W, lights, dec, e0, e1 in (((U0, PAV_E[0]), WIN_A, 3, ("STARBUCKS",), +.414, 0), ((PAV_E[1], NICHE[0]), WIN_B, 2, ("PHARMACY", "FLORAL"), 0, 0), ((MID[1], PAV_W[0]), WIN_D, 2, ("WINE", "DELI"), 0, 0), ((PAV_W[1], U1), WIN_F, 2, (None,), 0, +.414)):
        w = nw(a, b); H = [win(*q, a) for q in W]; brick_bay(w, H, e0, e1); WALLS.append((w, 0, w.L, None, Y_TOP))
        for h, d in zip(H, dec): shop_window(w, h, lights, d); awning(w, h[0] - .12, h[1] + .12)
        if W is WIN_B:                                  # the drawing gives this pair segmental arches
            for h in H:
                c, r, n, v0 = (h[0] + h[1]) / 2, (h[1] - h[0]) / 2 + .1, 8, Y_HEAD + .20; A = lambda k, e: (c + (r + e) * math.cos(math.pi * (1 - k / n)), v0 + (.62 + e) * math.sin(math.pi * (1 - k / n)))
                T("STUCCO", [w.p(*A(k, 0), .055) for k in range(n + 1)], KHAKI, w.n)
                for k in range(n): T("CAST", [w.p(*A(k, 0), .085), w.p(*A(k + 1, 0), .085), w.p(*A(k + 1, .16), .085), w.p(*A(k, .16), .085)], CASTC, w.n, w.u); T("CAST", [w.p(*A(k, .16), 0), w.p(*A(k + 1, .16), 0), w.p(*A(k + 1, .16), .085), w.p(*A(k, .16), .085)], CASTC, UP, w.u)
        for u in [(p[1] + q[0]) / 2 for p, q in zip(H, H[1:])] + [H[0][0] - .55, H[-1][1] + .55]:
            if .2 < u < w.L - .2: lantern(w, u)
    for (a, b), door, top, half in ((PAV_E, DOOR_E, Y_EAST, 4.35), (PAV_W, DOOR_W, Y_WEST, 3.5)):
        w = nw(a, b, PAV_D); h = (door[0] - a, door[1] - a, low(w), F + 4.0); pavilion(w, top, [h]); entrance(w, h[0], h[1], half)
        for u in (h[0] - .95, h[1] + .95): lantern(w, u)
        WALLS.extend([(w, 0, h[0], None, top), (w, h[1], w.L, None, top), (w, h[0], h[1], F + 4.0, top)])
    # niche with the egress door
    w = nw(NICHE[0], MID[0]); h = (.25, w.L - .35, low(w), F + 3.1); lo = low(w); w.skin("STUCCO", 0, w.L, lo, Y_MID - .5, [h], 0, KHAKI); w.reveal("STUCCO", h, .9, KHAKI, sill=False); q = Wall(w.xz(h[0], -.9), w.xz(h[1], -.9)); q.q("STUCCO", 0, q.L, F, F + 3.1, 0, KHAKI)
    q.b("PAINT", .28, q.L - .28, F + .02, F + 2.2, 0, .05, BRONZE); q.b("METAL", .38, q.L - .38, F + 1.0, F + 1.06, .05, .11, CHROME, bottom=True); S("EXIT", q.r(q.L / 2 - .2, q.L / 2 + .2, F + 2.4, F + 2.6, .02)); w.b("STEEL", .1, w.L - .1, F + 3.1, F + 3.32, 0, .5, BRONZE, bottom=True)
    T("CONC", [w.p(h[0], F + .01, 0), w.p(h[1], F + .01, 0), w.p(h[1], F + .01, -.9), w.p(h[0], F + .01, -.9)], WHITE, UP); cornice(w, Y_MID, h=.5); WALLS.append((w, 0, w.L, None, Y_MID))
    # middle pavilion: four awnings between brick piers under a clay-tile mansard
    w = nw(*MID, PAV_D); H = [win(*q, MID[0]) for q in WIN_M]; lo = low(w); skirt(w, lo, PAV_D); br = F + 3.7; w.skin("BRICK", 0, w.L, lo, br, H); w.skin("STUCCO", 0, w.L, br, Y_MID, H, 0, TAN); WALLS.append((w, 0, w.L, None, Y_MID))
    for h, d in zip(H, ("PHARMACY", "BAKERY", "FLORAL", "DELI")):
        w.reveal("BRICK", h, .32); shop_window(w, h, 2, d); awning(w, h[0] - .12, h[1] + .12, top=Y_HEAD + .55); w.b("STUCCO", h[0], h[1], F + .56, Y_SILL - .14, 0, .03, KHAKI)
    cuts = [0.0] + [u for h in H for u in h[:2]] + [w.L]
    for a, b in zip(cuts[::2], cuts[1::2]): w.b("CAST", a, b, br - .08, br + .08, 0, .06, CASTC, bottom=True); lantern(w, (a + b) / 2)
    w.b("CAST", 0, w.L, F + .42, F + .56, 0, .045, CASTC, bottom=True)
    for i in range(7): bracket(w, .5 + (w.L - 1) * i / 6, Y_MID - .02, .5, .55, .16)
    bk, o, y0, y1, run_ = 3.6, .70, Y_MID + .14, F + 10.0, 1.75; E0 = [w.p(-o, 0, -bk), w.p(-o, 0, o), w.p(w.L + o, 0, o), w.p(w.L + o, 0, -bk)]; R0 = [w.p(run_ - o, 0, -bk), w.p(run_ - o, 0, o - run_), w.p(w.L + o - run_, 0, o - run_), w.p(w.L + o - run_, 0, -bk)]; at = lambda p, y: V(p[0], y, p[2])
    for k, n in ((0, -w.u), (1, w.n), (2, w.u)):
        T("STEEL", [at(E0[k], Y_MID - .04), at(E0[k + 1], Y_MID - .04), at(E0[k + 1], y0), at(E0[k], y0)], BRONZE, n); tile_slope([at(E0[k], y0), at(E0[k + 1], y0), at(R0[k + 1], y1), at(R0[k], y1)], n + UP)
        T("STUCCO", [at(R0[k], Y_ROOF - .05), at(R0[k + 1], Y_ROOF - .05), at(R0[k + 1], y1), at(R0[k], y1)], CREAM, -n); tube("TILE", at(R0[k], y1), at(R0[k + 1], y1), .12, .12, 5)
    for k in (1, 2): tube("TILE", at(E0[k], y0 + .02), at(R0[k], y1), .11, .11, 5)
    for k, g in ((0, 1), (3, -1)):
        e, r0, i0 = at(E0[k], y0), at(R0[k], y1), at(E0[k] + w.u * g * o, y0 - .1); T("STUCCO", [e, r0, i0], CREAM, -w.n); T("STUCCO", [i0, r0, at(R0[k], Y_ROOF - .05), at(E0[k] + w.u * g * o, Y_ROOF - .05)], CREAM, -w.n)
    T("STEEL", [at(p, Y_MID - .04) for p in (E0[1], E0[2], w.p(w.L + o, 0, 0), w.p(-o, 0, 0))], mul(BRONZE, .8), -UP)
    for u, n in ((0, -w.u), (w.L, w.u)):
        T("BRICK", [w.p(u, lo, 0), w.p(u, lo, -PAV_D), w.p(u, br, -PAV_D), w.p(u, br, 0)], mul(WHITE, .93), n); T("STUCCO", [w.p(u, br, 0), w.p(u, br, -PAV_D), w.p(u, Y_MID, -PAV_D), w.p(u, Y_MID, 0)], TAN, n); g = -1 if u == 0 else 1
        T("STUCCO", [w.p(u, Y_ROOF - .05, -PAV_D), w.p(u, Y_ROOF - .05, -bk), w.p(u, Y_MID, -bk), w.p(u, Y_MID, -PAV_D)], TAN, n); T("STEEL", [w.p(u, Y_MID - .04, 0), w.p(u + g * o, Y_MID - .04, 0), w.p(u + g * o, Y_MID - .04, -bk), w.p(u, Y_MID - .04, -bk)], mul(BRONZE, .8), -UP)
    tower(W_CNE, CNE); tower(W_CNW, CNW); WALLS.extend([(W_CNE, 0, W_CNE.L, None, Y_TOP), (W_CNW, 0, W_CNW.L, None, Y_TOP)])


def rear_wall(w, e0=0, e1=0, holes=(), base=F - .30, piers=True, top=Y_REAR):
    """Plain back of the store: block base, cream stucco with reveals, simple metal coping."""
    lo = low(w); lowh, uph = [h for h in holes if h[2] < base], [h for h in holes if h[3] > base]
    w.skin("CMU", 0, w.L, lo, base, lowh, 0, srgb(214, 200, 180)); w.skin("STUCCO", 0, w.L, base, top - .22, uph, 0, CREAM); cuts = [0.0] + [u for h in sorted(uph) if h[2] <= base for u in h[:2]] + [w.L]
    for a, b in zip(cuts[::2], cuts[1::2]): w.b("CAST", a, b, base - .06, base + .08, 0, .05, CASTC, bottom=True)
    w.run("STUCCO", [(0, F + 5.0), (.018, F + 5.0), (.018, F + 5.07), (0, F + 5.07)], 0, 0, mul(CREAM, .72)); w.run("STEEL", [(0, top - .22), (.06, top - .22), (.06, top), (-.30, top + .02)], e0, e1, BRONZE); w.run("ROOF", [(-.30, top + .02), (-.30, Y_ROOF - .02)], e0, e1)
    if piers and w.L > 9:
        n = round(w.L / 7.5)
        for i in range(1, n):
            u = w.L * i / n
            if not any(h[0] - .5 < u < h[1] + .5 for h in holes): w.b("STUCCO", u - .35, u + .35, base + .08, top - .5, 0, .08, TAN); w.b("CMU", u - .35, u + .35, lo, base - .06, 0, .08, srgb(214, 200, 180), top=False)


def downspout(w, u, y0=None):
    g = (dem(*w.xz(u)) if y0 is None else y0) + .15; tube("METAL", w.p(u, g, .12), w.p(u, Y_REAR - .35, .12), .06, .06, 5, BRONZE); w.b("METAL", u - .16, u + .16, Y_REAR - .5, Y_REAR - .22, 0, .22, BRONZE, bottom=True)


def build_returns():
    """SE 27th side, the drive side, the rear and the garage mouth."""
    global OBJ
    OBJ = "Safeway_Building"
    ew = lambda a, b, d=0: Wall((xe + d, b), (xe + d, a)); ww = lambda a, b, d=0: Wall((xw - d, a), (xw - d, b)); zs = SOUTH[-1][1]     # a north, b south
    # east: brick bay with the Starbucks roundel, stucco pavilion with two blind bays, low wall along the ramp
    w = ew(zn + CNE, E_PAV[0]); h = (w.L - 7.2, w.L - 1.5, Y_SILL, Y_HEAD); brick_bay(w, [h], 0, +.414); shop_window(w, h, 3, "STARBUCKS"); awning(w, h[0] - .12, h[1] + .12); WALLS.append((w, 0, w.L, None, Y_TOP))
    for u in (h[0] - .7, h[1] + .7): lantern(w, u)
    w = ew(*E_PAV, IN_E - .02); H = [(c - 2.0, c + 2.0, Y_SILL - .6, Y_HEAD) for c in (w.L * .27, w.L * .73)]; pavilion(w, Y_EAST, H, IN_E - .02, blind=H, brackets=5); WALLS.append((w, 0, w.L, None, Y_EAST))
    for hh in H: w.reveal("BRICK", hh, .18); shop_window(w, hh, blind=True); awning(w, hh[0] - .12, hh[1] + .12)
    for u in (.55, w.L / 2, w.L - .55): lantern(w, u)
    w = ew(E_PAV[1], zs); rear_wall(w, 1, 0); downspout(w, 10.5); downspout(w, 22.0); WALLS.append((w, 0, w.L, None, Y_REAR))
    # west: cafe window over the terrace, pavilion, then the garage mouth under the rear stretch
    w = ww(zn + CNW, W_PAV[0]); h = (1.6, 5.4, Y_SILL, Y_HEAD); h2 = (7.3, 11.1, Y_SILL, Y_HEAD); brick_bay(w, [h, h2], +.414, 0); WALLS.append((w, 0, w.L, None, Y_TOP))
    for hh, d in ((h, "DELI"), (h2, "BAKERY")): shop_window(w, hh, 2, d); awning(w, hh[0] - .12, hh[1] + .12)
    for u in (.8, 6.35): lantern(w, u)
    w = ww(*W_PAV, IN_W - .02); hh = (w.L / 2 - 2.0, w.L / 2 + 2.0, Y_SILL - .6, Y_HEAD); pavilion(w, Y_WEST, [hh], IN_W - .02, blind=[hh], brackets=5); w.reveal("BRICK", hh, .18); shop_window(w, hh, blind=True); awning(w, hh[0] - .12, hh[1] + .12); WALLS.append((w, 0, w.L, None, Y_WEST))
    for u in (.6, w.L - .6): lantern(w, u)
    w = ww(W_PAV[1], SOUTH[0][1]); g0, g1 = GATE[0] - W_PAV[1], GATE[1] - W_PAV[1]; gy = min(dem(*w.xz(u)) for u in (g0, g1)) - .1; gt = F - .62; gate = (g0, g1, gy, gt); man = (g0 - 3.4, g0 - 2.3, dem(*w.xz(g0 - 2.8)) + .05, dem(*w.xz(g0 - 2.8)) + 2.2)
    rear_wall(w, 0, 0, [gate, man]); WALLS.extend([(w, 0, g0, None, Y_REAR), (w, g1, w.L, None, Y_REAR), (w, g0, g1, gt, Y_REAR)]); downspout(w, 6.2); w.reveal("CMU", man, .12); w.q("PAINT", *man, -.12, BRONZE); w.b("STEEL", man[0] - .2, man[1] + .2, man[3] + .06, man[3] + .16, 0, .7, BRONZE, bottom=True)
    gar = srgb(190, 188, 182); D = 6.2; fl = lambda u, d: dem(*w.xz(u, d)) + .11                      # garage mouth: a lit concrete bay with the deck beyond as a picture
    T("CONC", [w.p(g0, fl(g0, .4), .4), w.p(g1, fl(g1, .4), .4), w.p(g1, fl(g1, -D), -D), w.p(g0, fl(g0, -D), -D)], mul(gar, 1.2), UP); T("CONC", [w.p(g0, gt, 0), w.p(g1, gt, 0), w.p(g1, gt, -D), w.p(g0, gt, -D)], gar, -UP)
    for u, n in ((g0, w.u), (g1, -w.u)): T("CMU", [w.p(u, gy, 0), w.p(u, gy, -D), w.p(u, gt, -D), w.p(u, gt, 0)], gar, n)
    S("GARAGE", w.r(g0, g1, fl(g0, -D), gt, -D + .02), sub=(0, 0, .93, .93)); w.b("CAST", g0 - .3, g1 + .3, gt, gt + .34, 0, .10, CASTC, bottom=True); W = 4.4; c = (g0 + g1) / 2; S("PARKOUT", w.r(c - W / 2, c + W / 2, gt + .42, gt + .42 + W * .15625, .06)); w.b("PAINT", c - W / 2 - .05, c + W / 2 + .05, gt + .38, gt + .46 + W * .15625, 0, .05, BRONZE, bottom=True)
    for u in (g0 + .25, g1 - .25): w.b("PAINT", u - .25, u + .25, gy, gy + 1.15, -.5, .05, SAFETY, ends=True)                                     # painted jamb guards
    tube("PAINT", w.p(g0 + .3, gt - .22, .25), w.p(g1 - .3, gt - .22, .25), .07, .07, 6, SAFETY, True, None, True); [rod(w.p(u, gt - .15, .25), w.p(u, gt + .3, .05)) for u in (g0 + 1, g1 - 1)]
    for d in (1.6, 4.2): E("white", [w.p(g0 + 1.2, gt - .02, -d), w.p(g1 - 1.2, gt - .02, -d), w.p(g1 - 1.2, gt - .02, -d - .16), w.p(g0 + 1.2, gt - .02, -d - .16)], -UP)
    for u in (g0 - .15, g1 + .15): solid(w, u - .15, u + .15, gy - .5, gt, -D, -.3)
    solid(w, g0, g1, gy - .5, gt, -D - .3, -D)
    # rear, SE 27th corner to the yard
    for k, (a, b) in enumerate(zip(SOUTH, SOUTH[1:])):
        w = Wall(a, b); holes = []
        if k == 6:                                      # the jog that faces the yard holds two dock doors
            holes = [(.7, 3.5, F - .02, F + 2.95), (4.5, 7.3, F - .02, F + 2.95)]
        if k == 9: holes = [(3.2, 4.3, F - .02, F + 2.2), (8.0, 11.0, F + 2.9, F + 4.3), (24.0, 25.1, F - .02, F + 2.2)]
        cv = lambda p, q, r: math.tan(math.asin(max(-1, min(1, float(np.cross(unit(V(q[0] - p[0], 0, q[1] - p[1])), unit(V(r[0] - q[0], 0, r[1] - q[1])))[1])))) / 2); pv, nx = (SOUTH[k - 1] if k else (xw, zn + CNW)), (SOUTH[k + 2] if k + 2 < len(SOUTH) else (xe, zn + CNE))
        rear_wall(w, cv(pv, a, b), cv(a, b, nx), holes); WALLS.append((w, 0, w.L, None, Y_REAR))
        for h in holes:
            w.reveal("STUCCO", h, .15, CREAM)
            if h[1] - h[0] > 2.9: w.q("LOUVER", *h, -.13, GREYST)
            elif h[1] - h[0] > 2: w.q("LOUVER", *h, -.13, OFFWHITE); S("DOCK", w.r(h[0] + .3, h[1] - .3, h[3] + .55, h[3] + 1.1, .02)); w.b("PAINT", h[0] - .12, h[0], h[2], h[3] + .15, 0, .3, RUBBER); w.b("PAINT", h[1], h[1] + .12, h[2], h[3] + .15, 0, .3, RUBBER); w.b("PAINT", h[0] - .12, h[1] + .12, h[3] + .02, h[3] + .42, 0, .34, RUBBER, bottom=True); [w.b("PAINT", u - .15, u + .15, F - .55, F - .12, 0, .16, RUBBER, bottom=True) for u in (h[0] + .3, h[1] - .3)]
            else:                                       # steel door over a concrete landing with two steps
                w.q("PAINT", *h, -.12, BRONZE); y = F - .03; g = min(dem(*w.xz(u, 1.3)) for u in (h[0] - .3, h[1] + .3)); w.b("CONC", h[0] - .3, h[1] + .3, g - .2, y, 0, 1.3, WHITE)
                n = max(1, math.ceil((y - g) / .18)); [w.b("CONC", h[1] + .3 + .3 * i, h[1] + .6 + .3 * i, g - .2, y - (y - g) * (i + 1) / n, 0, 1.3, WHITE) for i in range(n - 1)]; mark("FLOOR", w.p((h[0] + h[1]) / 2, y - .15, .65), np.c_[w.u, UP, w.n], (h[1] - h[0] + .6, .30, 1.3))
            w.b("STEEL", h[0] - .1, h[1] + .1, h[3], h[3] + .05, 0, .06, BRONZE, bottom=True)
        if w.L > 14: [downspout(w, u) for u in np.linspace(2.0, w.L - 2.0, 3)]
        elif w.L > 7.5: downspout(w, w.L - .9)
    # skirts: concrete down to 1.2 m under the lowest grade, all the way round
    for k, (a, b) in enumerate(zip(RING, RING[1:] + RING[:1])):
        w = Wall(a, b)
        if abs(a[0] - xw) < .01 and abs(b[0] - xw) < .01: gs = (zn + CNW, GATE[0], GATE[1], SOUTH[0][1]); parts = [(0, gs[1] - gs[0], low(w) + .02), (gs[1] - gs[0], gs[2] - gs[0], gy + .01), (gs[2] - gs[0], w.L, low(w) + .02)]
        else: parts = [(0, w.L, F - .46 if k >= len(SOUTH) - 1 else low(w) + .02)]
        for p, q, y in parts: T("PLINTH", w.r(p, q, Y_SKIRT, y, -.01), mul(WHITE, .8), w.n)



def build_ramp():
    """Garage entrance along the east wall: planter, guard walls, paving at grade and a headhouse over the mouth."""
    global OBJ
    OBJ = "Safeway_Site"
    (x0, x1), (zs, zt) = RAMP_X, RAMP_Z; n = 7; Z = np.linspace(zs, zt, n + 1); pave = lambda x, z: dem(x, z) + .12
    for a, b in zip(Z, Z[1:]): T("CONC", [(x0, pave(x0, a), a), (x1, pave(x1, a), a), (x1, pave(x1, b), b), (x0, pave(x0, b), b)], mul(WHITE, .86), UP)
    for s, x in ((-1, x0), (1, x1)):
        a, b = (x + s * .25, x) if s < 0 else (x, x + s * .25); g = min(dem(x, z) for z in Z) - .3; end = zt + (0 if s < 0 else 2.6)
        for p, q in zip((zs, (zs + end) / 2), ((zs + end) / 2, end)):                              # stepped guard wall with a steel rail
            t = max(dem(x, p), dem(x, q)) + .62; box("CMU", ((a + b) / 2, (g + t) / 2, (p + q) / 2), (b - a, t - g, abs(q - p)), srgb(214, 200, 180)); box("CAST", ((a + b) / 2, t + .05, (p + q) / 2), (b - a + .1, .10, abs(q - p)), CASTC, skip="")
            tube("METAL", ((a + b) / 2, t + .50, p), ((a + b) / 2, t + .50, q), .025, .025, 5, GALV); [tube("METAL", ((a + b) / 2, t + .1, z), ((a + b) / 2, t + .50, z), .022, .022, 4, GALV) for z in np.linspace(p - .2, q + .2, 4)]
            mark("BOX", ((a + b) / 2, (g + t + .55) / 2, (p + q) / 2), None, (b - a, t + .55 - g, abs(q - p)))
    # planted strip between the store and the ramp
    px0, px1 = xe + .02, x0 - .25
    if px1 - px0 > 1:
        box("CMU", ((px0 + px1) / 2, dem(px1, zt) - .05, zt + .12), (px1 - px0, 1.1, .24), srgb(214, 200, 180)); q = [(px0, dem(px0, z) + .30, z) for z in (zs, (zs + zt) / 2, zt)], [(px1, dem(px1, z) + .30, z) for z in (zs, (zs + zt) / 2, zt)]
        for k in (0, 1): T("ASPH", [q[0][k], q[1][k], q[1][k + 1], q[0][k + 1]], srgb(104, 74, 52, 1.6), UP)
        for i in range(9): blossom((px0 + px1) / 2 + RNG.uniform(-.7, .7), dem(px1, zs + (zt - zs) * (i + .5) / 9) + .28, zs + (zt - zs) * (i + .5) / 9, RNG.uniform(.42, .62), i % 4, pot=False)
        mark("PROP", ((px0 + px1) / 2, dem(px1, -110) + .3, (zs + zt) / 2), None, (px1 - px0, 1.3, abs(zt - zs)))
    # headhouse
    d, w = 4.9, Wall((x1 + .30, zs), (x0 - .30, zs)); y = max(pave(x0, zs), pave(x1, zs)); gy = min(dem(x0, zs), dem(x1, zs), dem(x0, zs + d), dem(x1, zs + d)) - .5; t = y + RAMP_H; top = t + 1.15; L = w.L; h = (.30, L - .30, gy, t); col = CREAM
    w.skin("STUCCO", 0, L, gy, top, [h], 0, col); w.b("CAST", 0, L, t, t + .22, 0, .08, CASTC, bottom=True)
    for a, b in ((Wall((x0 - .30, zs), (x0 - .30, zs + d)), 0), (Wall((x0 - .30, zs + d), (x1 + .30, zs + d)), 0), (Wall((x1 + .30, zs + d), (x1 + .30, zs)), 0)): a.q("STUCCO", 0, a.L, gy, top, 0, col); a.run("STEEL", [(0, top - .12), (.05, top - .12), (.05, top + .04), (-.25, top + .05)], 1, 1, BRONZE)
    w.run("STEEL", [(0, top - .12), (.05, top - .12), (.05, top + .04), (-.25, top + .05)], 1, 1, BRONZE); T("ROOF", [w.p(0, top + .02, 0), w.p(L, top + .02, 0), w.p(L, top + .02, -d), w.p(0, top + .02, -d)], WHITE, UP); gar = srgb(190, 188, 182)
    for u, o in ((h[0], w.u), (h[1], -w.u)): T("CMU", [w.p(u, gy, 0), w.p(u, gy, -d + .3), w.p(u, t, -d + .3), w.p(u, t, 0)], gar, o)
    T("CONC", [w.p(h[0], t, 0), w.p(h[1], t, 0), w.p(h[1], t, -d + .3), w.p(h[0], t, -d + .3)], gar, -UP); T("CONC", [w.p(h[0], y, .0), w.p(h[1], y, .0), w.p(h[1], y, -d + .3), w.p(h[0], y, -d + .3)], gar, UP); S("GARAGE", w.r(h[0], h[1], y, t, -d + .32), sub=(.05, 0, .95, .93))
    for dd in (1.4, 3.2): E("white", [w.p(1.2, t - .02, -dd), w.p(L - 1.2, t - .02, -dd), w.p(L - 1.2, t - .02, -dd - .16), w.p(1.2, t - .02, -dd - .16)], -UP)
    W = 4.5; S("PARKIN", w.r(L / 2 - W / 2, L / 2 + W / 2, t + .30, t + .30 + W * .15625, .05)); w.b("PAINT", L / 2 - W / 2 - .05, L / 2 + W / 2 + .05, t + .26, t + .34 + W * .15625, 0, .04, BRONZE, bottom=True)
    b0, b1 = w.p(.5, t - .28, .55), w.p(L - .5, t - .28, .55); tube("PAINT", b0, b1, .08, .08, 6, SAFETY, True, None, True); S("CLEAR", w.r(L / 2 - 1.3, L / 2 + 1.3, t - .44, t - .115, .64)); [rod(w.p(u, t - .2, .55), w.p(u, t + .24, .08)) for u in (1.0, L - 1.0)]
    solid(w, 0, .30, gy, top, -d, 0); solid(w, L - .30, L, gy, top, -d, 0); solid(w, .30, L - .30, gy, top, -d, -d + .3); solid(w, .30, L - .30, t, top, -d + .3, 0)
    q = Wall((xe, zt + 6.5), (xe, zt - .2)); word(q, "PARKING", q.L / 2, F + 4.1, .62, "ink", mul(BRONZE, .5), .04, track=.05, sides=False)      # on the store's low wall, as in the photograph


# ------------------------------------------------------------------------------------------------ signs
def build_signs():
    global OBJ
    OBJ = "Safeway_Signage"
    ink, side = ("red", mul(RED, .5)) if WORDMARK_RED else ("ink", srgb(22, 20, 20))
    for w, r in ((W_CNE, 1.08), (W_CNW, 1.16)): medallion(w, "EMBLEM", w.L / 2, F + 6.85, r, sq=3.0); word(w, "SAFEWAY", w.L / 2, F + 5.27, .34, ink, side, .03, tol=.022, sides=False)
    w = nw(*PAV_E, PAV_D); a, b = word(w, "Pharmacy", w.L / 2 - .62, F + 7.95, .80, "ink", srgb(22, 20, 20), .10)
    # mortar and pestle outline beside the word
    c, v, k = b + .72, F + 7.86, .58; bowl = [(c + k * math.cos(t), v + .62 + k * .95 * math.sin(t)) for t in np.linspace(math.pi, 2 * math.pi, 9)]; inner = [(c + (k - .13) * math.cos(t), v + .55 + (k - .13) * .86 * math.sin(t)) for t in np.linspace(math.pi, 2 * math.pi, 9)]
    for i in range(8): strip(w, [bowl[i], bowl[i + 1], inner[i + 1], inner[i]])
    strip(w, [(c - k - .04, v + .55), (c + k + .04, v + .55), (c + k + .04, v + .66), (c - k - .04, v + .66)]); strip(w, [(c + .02, v + .66), (c + .20, v + .66), (c + .86, v + 1.22), (c + .74, v + 1.34)])
    w = nw(*PAV_W, PAV_D); h, r = .86, .66; G, lo, hi = glyphs("hum", "SAFEWAY", 3, .02); W = (hi - lo) * h; tot = W + .22 + 2 * r; u = w.L / 2 - tot / 2; word(w, "SAFEWAY", 0, F + 7.18, h, ink, side, .12, left=u); medallion(w, "EMBLEM", u + tot - r, F + 7.18 + h / 2, r, sq=3.0)
    q = Wall((xe, E_PAV[0]), (xe, zn + CNE)); medallion(q, "ROUNDEL", q.L - 4.35, F + 5.95, .62, .12, side=SBGREEN)
    q = Wall((xw, zn + CNW), (xw, W_PAV[0])); medallion(q, "ROUNDEL", 3.5, F + 5.95, .62, .12, side=SBGREEN)
    for w, u in ((nw(*PAV_E, PAV_D), 1.2), (nw(*PAV_W, PAV_D), .8)): S("NUMBER", w.r(u - .45, u + .45, F + 3.42, F + 3.42 + .375, .02))
    for i, (w, u) in enumerate(((nw(PAV_E[1], NICHE[0]), .65), (nw(MID[1], PAV_W[0]), 5.95), (nw(*MID, PAV_D), 9.3))): w.b("PAINT", u - .36, u + .36, F + 1.1, F + 1.98, 0, .05, BRONZE, bottom=True); S(f"POSTER{i}", w.r(u - .31, u + .31, F + 1.15, F + 1.93, .056))


def strip(w, q, d0=.03, d1=.13):
    """Small extruded convex piece in the dark letter colour."""
    E("ink", [w.p(*p, d1) for p in q], w.n); c = np.mean(q, 0)
    for a, b in zip(q, q[1:] + q[:1]): T("PAINT", [w.p(*a, d0), w.p(*b, d0), w.p(*b, d1), w.p(*a, d1)], srgb(22, 20, 20), w.u * ((a[0] + b[0]) / 2 - c[0]) + UP * ((a[1] + b[1]) / 2 - c[1]))

# ------------------------------------------------------------------------------------------------ the store
def blossom(x, y, z, r, kind, n=6, pot=True):
    """Domed head of flowers or a low shrub, with or without its pot."""
    mat, (X, Y, W, H) = REGIONS[f"FLOWER{kind}"]; t0 = RNG.random(); base = .55 if pot else 0; ring = lambda k, h: [(x + r * k * math.cos(t0 + 2 * math.pi * i / n), y + h * r, z + r * k * math.sin(t0 + 2 * math.pi * i / n)) for i in range(n)]
    Q = ring(1, base) + ring(.72, 1.15) + [(x, y + r * 1.42, z)]; pos = [(.5 + .46 * k * math.cos(2 * math.pi * i / n), .5 + .46 * k * math.sin(2 * math.pi * i / n)) for k in (1, .6) for i in range(n)] + [(.5, .5)]
    emit(mat, Q, [((X + 2 + (W - 4) * a) / N, 1 - (Y + 2 + (H - 4) * b) / N) for a, b in pos], WHITE, [(i, n + i, n + (i + 1) % n, (i + 1) % n) for i in range(n)] + [(n + i, 2 * n, n + (i + 1) % n) for i in range(n)], True)
    if pot: tube("PAINT", (x, y, z), (x, y + r * .7, z), r * .5, r * .66, 5, srgb(60, 58, 56))


def hang(region, u, d, v, width, drop=.5):
    """Two-sided hanging sign on rods, across the store."""
    h = width * REGIONS[region][1][3] / REGIONS[region][1][2]; f, g = Wall((XE - u + width / 2, ZN + d), (XE - u - width / 2, ZN + d)), Wall((XE - u - width / 2, ZN + d + .03), (XE - u + width / 2, ZN + d + .03))
    for w in (f, g): S(region, w.r(0, width, v, v + h, .002))
    for x in (.12, width - .12): rod(f.p(x, v + h, -.015), f.p(x, min(v + h + drop, Y_CEIL), -.015), .01)


def produce(u, d, L, W, kinds):
    """Two-sided produce table, long side to the street: black base, maple rim, six heaped bins."""
    c = P(u, F, d); box("MAPLE", c + UP * .36, (L, .72, W), mul(WHITE, .7), skip="bt"); n, ridge, rim = 3, F + 1.22, F + .74; f = Wall((c[0] + L / 2, c[2]), (c[0] - L / 2, c[2]))
    for s in (1, -1):
        for i in range(n):
            mat, (X, Y, RW, RH) = REGIONS[f"PROD{kinds[(i + (0 if s > 0 else 3)) % len(kinds)]}"]; a, b = L * i / n + .02, L * (i + 1) / n - .02; G = []
            for j, (k, y) in enumerate(((1.0, rim), (.52, (rim + ridge) / 2 + .10), (0.0, ridge))):
                for m in range(4): G.append((f.p(a + (b - a) * m / 3, y + (.07 if 0 < m < 3 and j < 2 else 0) + RNG.uniform(0, .03), s * W / 2 * k), ((X + 3 + (RW - 6) * m / 3) / N, 1 - (Y + 3 + (RH - 6) * (1 - j / 2)) / N)))
            fs = [(r * 4 + m, r * 4 + m + 1, r * 4 + m + 5, r * 4 + m + 4) for r in range(2) for m in range(3)]; emit(mat, [g[0] for g in G], [g[1] for g in G], WHITE, [q if s > 0 else q[::-1] for q in fs], True)
        T("MAPLE", [f.p(0, rim - .09, s * (W / 2 + .03)), f.p(L, rim - .09, s * (W / 2 + .03)), f.p(L, rim + .05, s * (W / 2 + .03)), f.p(0, rim + .05, s * (W / 2 + .03))], WHITE, f.n * s)
    for u_, o in ((0, -f.u), (L, f.u)): T("MAPLE", [f.p(u_, rim - .05, W / 2), f.p(u_, rim - .05, -W / 2), f.p(u_, ridge + .02, 0)], WHITE, o)
    mark("PROP", c + UP * .6, None, (L, 1.2, W))


def gondola(u, d0, d1, a, b, h=1.95):
    """Shelf run at right angles to Hawthorne, with end caps."""
    w = .95; L = d1 - d0; x, z0, z1 = XE - u, ZN + d0, ZN + d1; f, g = Wall((x - w / 2, z0), (x - w / 2, z1)), Wall((x + w / 2, z1), (x + w / 2, z0))
    for wl, reg in ((f, a), (g, b)):
        for k in range(2): S(reg, wl.r(L * k / 2, L * (k + 1) / 2, F + .1, F + h), sub=(.02 + .1 * k, 0, .88 + .1 * k, 1))
    for wl in (Wall((x + w / 2, z0), (x - w / 2, z0)), Wall((x - w / 2, z1), (x + w / 2, z1))): S(b if wl.n[2] < 0 else a, wl.r(0, w, F + .1, F + h), sub=(.3, 0, .46, 1)); wl.b("PAINT", -.02, w + .02, F, F + .12, 0, .05, BLACK)
    T("GREY", [(x - w / 2, F + h, z0), (x + w / 2, F + h, z0), (x + w / 2, F + h, z1), (x - w / 2, F + h, z1)], WHITE, UP); mark("PROP", (x, F + h / 2, (z0 + z1) / 2), None, (w, h, L))


def case(w, u0, u1, d, region, h=1.30, back=.85):
    """Service counter in front of wall w: lit display front, steel top."""
    _, (_, _, RW, RH) = REGIONS[region]; full = h * RW / RH; n = max(1, round((u1 - u0) / full)); k = min(1.0, (u1 - u0) / n / full)
    for i in range(n): S(region, w.r(u0 + (u1 - u0) * i / n, u0 + (u1 - u0) * (i + 1) / n, F + .12, F + h, d), sub=(0, 0, k, 1))
    w.b("PAINT", u0, u1, F, F + .14, d - back, d + .02, BLACK, ends=False, top=False); T("METAL", [w.p(u0, F + h, d), w.p(u1, F + h, d), w.p(u1, F + h, d - back), w.p(u0, F + h, d - back)], CHROME, UP, w.u)
    for u, o in ((u0, -w.u), (u1, w.u)): T("PAINT", [w.p(u, F, d), w.p(u, F, d - back), w.p(u, F + h, d - back), w.p(u, F + h, d)], BLACK, o)
    E("white", w.r(u0 + .05, u1 - .05, F + h - .05, F + h - .02, d + .012), w.n); solid(w, u0, u1, F, F + h, d - back, d, "PROP")


DEPTH = 25.5                                            # back-of-house partition, metres south of the survey's north line


def build_store():
    global OBJ
    OBJ = "Safeway_Interior"
    c0, c1, e, s_ = xe - .30, xw + .30, CNE - .12, ZN + DEPTH; c2 = CNW - .12; n0 = zn + .30
    for v, nm, o in ((F, "FLOOR", UP), (Y_CEIL, "CEIL", -UP)):
        for poly in ([(c0, n0 + e), (c0 - e, n0), (xe - 11.9, n0), (xe - 11.9, s_), (c0, s_)], [(xe - 11.9, n0), (xw + 11.0, n0), (xw + 11.0, s_), (xe - 11.9, s_)], [(xw + 11.0, n0), (c1 + c2, n0), (c1, n0 + c2), (c1, s_), (xw + 11.0, s_)]): T(nm, [(x, v, z) for x, z in poly], WHITE, o)
    T("FLOOR", [P(MID[0], F, IN_N - PAV_D + .2), P(MID[1], F, IN_N - PAV_D + .2), P(MID[1], F, IN_N + .3), P(MID[0], F, IN_N + .3)], WHITE, UP)                    # the middle pavilion steps forward
    # plain backs of the outside walls
    inner = lambda w, holes=(): w.skin("PLASTER", 0, w.L, F, Y_CEIL, holes, -.30, WHITE, True)
    for (a, b), W_ in (((U0, PAV_E[0]), WIN_A), ((PAV_E[1], NICHE[0]), WIN_B), ((MID[1], PAV_W[0]), WIN_D), ((PAV_W[1], U1), WIN_F)): inner(nw(a, b), [win(*q, a) for q in W_])
    for (a, b), d in ((PAV_E, DOOR_E), (PAV_W, DOOR_W)): inner(nw(a, b), [(d[0] - a, d[1] - a, F - .1, F + 4.0)])
    inner(nw(*NICHE)); inner(nw(*MID, PAV_D), [win(*q, MID[0]) for q in WIN_M])
    for w in (W_CNE, W_CNW): inner(w, [(w.L / 2 - 1.15, w.L / 2 + 1.15, Y_SILL, Y_HEAD)])
    q = Wall((xe, ZN + DEPTH), (xe, zn + CNE)); inner(q, [(q.L - 7.2, q.L - 1.5, Y_SILL, Y_HEAD)]); q = Wall((xw, zn + CNW), (xw, ZN + DEPTH)); inner(q, [(1.6, 5.4, Y_SILL, Y_HEAD), (7.3, 11.1, Y_SILL, Y_HEAD)])
    b = Wall((c0, s_), (c1, s_)); b.q("PLASTER", 0, b.L, F, Y_CEIL); bu = lambda u: u - (XE - c0)                                # faces the street; bu: metres west of the east line -> along it
    head = lambda w, k, u, v, W, d=.03: S("HD_" + k, w.r(u - W / 2, u + W / 2, v, v + W * 112 / 576, d))
    # back wall: dairy doors, meat and seafood, freezer
    for i in range(4): S("FREEZER", b.r(bu(38.0 + i * 7.3), bu(45.3 + i * 7.3), F + .05, F + 2.35, .75))
    b.b("PAINT", bu(38.0), bu(67.2), F + 2.35, F + 2.62, 0, .80, RED, ends=True); head(b, "DAIRY", bu(46.0), F + 3.0, 4.2); head(b, "SEAFOOD", bu(74.0), F + 3.0, 4.6); case(b, bu(70.0), bu(78.0), 1.6, "DELI", 1.30); S("DELI", b.r(bu(69.4), bu(78.6), F + 1.2, F + 2.6, .03), sub=(0, .2, 1, 1))
    for i in range(2): S("WINE", b.r(bu(24.0 + i * 6.4), bu(30.4 + i * 6.4), F + .1, F + 2.3, .4), sub=(.0, 0, .5, 1))
    # coffee kiosk behind the NE corner, pharmacy beside the east door
    k = nw(4.6, 10.6, -7.2); k.q("MAPLE", 0, k.L, F, F + 3.3); S("ESPRESSO", k.r(.3, 5.7, F + .9, F + 3.1, .03)); head(k, "STARBUCKS", 3.0, F + 3.35, 3.6); k.b("PAINT", 0, 6, F + 3.3, F + 4.1, -.3, 0, SBGREEN, bottom=True); case(k, .2, 5.8, 2.2, "BAKERY", 1.15); solid(k, 0, k.L, F, F + 3.3, -.3, 0)
    for i in range(3): p = k.p(1.2 + 1.8 * i, F + 2.3, 2.0); rod(p + UP * .3, p + UP * (Y_CEIL - F - 2.3), .01); tube(None, p, p + UP * .30, .17, .05, 6, sw="warm")
    k = nw(24.5, 36.5, -12.5); k.q("PLASTER", 0, k.L, F + 2.5, Y_CEIL); S("RX", k.r(0, 6, F, F + 2.5, -.9)); S("RX", k.r(6, 12, F, F + 2.5, -.9), sub=(.1, 0, 1, 1)); head(k, "PHARMACY", 6.0, F + 3.0, 5.4); case(k, .3, 11.7, .25, "MAGS", 1.10, .6); solid(k, 0, k.L, F, Y_CEIL, -1.0, -.4); E("white", k.r(.1, 11.9, F + 2.44, F + 2.50, .02), k.n)
    k = nw(11.9, 17.9, -14.5); k.q("PLASTER", 0, k.L, F, F + 3.4); k.b("STEEL", 0, k.L, F + 3.4, F + 3.5, -3.0, .02, BRONZE, bottom=True); solid(k, 0, k.L, F, F + 3.4, -3.0, 0)          # lift lobby down to the garage
    for i in range(2): S("LIFT", k.r(.6 + 2.7 * i, 2.7 + 2.7 * i, F, F + 2.36, .02))
    S("PARKIN", k.r(1.2, 4.8, F + 2.62, F + 3.18, .02))
    # bakery and deli along the west wall
    k = Wall((c1 + .05, s_), (c1 + .05, zn + CNW + 11.4)); k.q("PLASTER", 0, k.L, F, Y_CEIL); L = k.L; S("ESPRESSO", k.r(.4, L / 2 - .3, F + .9, F + 2.7, .03)); S("BAKERY", k.r(L / 2 + .3, L - .3, F + .9, F + 2.6, .03)); head(k, "DELI", L * .25, F + 3.1, 3.4); head(k, "BAKERY", L * .75, F + 3.1, 3.4); case(k, .4, L / 2 - .2, 2.0, "DELI", 1.35); case(k, L / 2 + .2, L - .2, 2.0, "BAKERY", 1.35)
    # floral stands at the east door, produce by the west door
    for i in range(4):
        for j in range(3): blossom(XE - (24.9 + i * .62), F + .18 + .26 * j, ZN + 2.4 + .55 * j, .25, (i + j) % 4)
    for j in range(3): box("MAPLE", P(25.83, F + .10 + .13 * j, 2.4 + .55 * j), (2.6, .20 + .26 * j, .55))
    mark("PROP", P(25.83, F + .5, 2.95), None, (2.6, 1.0, 1.7)); hang("HD_FLORAL", 26.6, 4.4, F + 3.0, 2.4, 1.6)
    for i, (u, d) in enumerate(((59.6, 3.6), (65.6, 3.6), (59.6, 7.4), (65.6, 7.4))): produce(u, d, 4.2, 1.9, [(0, 1, 2, 3, 4, 5), (6, 2, 7, 1, 5, 0), (3, 4, 1, 7, 0, 6), (5, 7, 3, 0, 2, 6)][i])
    hang("HD_PRODUCE", 62.6, 5.5, F + 3.1, 3.2, 1.4)
    # seven checkouts behind the middle windows
    for i in range(7):
        u = 39.6 + i * 2.55; x = XE - u; z0, z1 = ZN + 4.6, ZN + 7.8; f, g = Wall((x - .42, z0), (x - .42, z1)), Wall((x + .42, z1), (x + .42, z0))
        for w in (f, g): S("CHECKOUT", w.r(0, 3.2, F + .02, F + .95))
        T("PAINT", [(x - .42, F + .95, z0), (x + .42, F + .95, z0), (x + .42, F + .95, z1), (x - .42, F + .95, z1)], RUBBER, UP)
        for z, o in ((z0, -1), (z1, 1)): T("PAINT", [(x - .42, F, z), (x + .42, F, z), (x + .42, F + .95, z), (x - .42, F + .95, z)], RED, (0, 0, o))
        box("PAINT", (x + .15, F + 1.17, z0 + 1.0), (.38, .34, .07), BLACK); tube("STEEL", (x - .3, F + .95, z0 + .3), (x - .3, F + 2.45, z0 + .3), .025, .025, 4, GALV)
        for a, zz in ((1, z0 + .27), (-1, z0 + .33)): w = Wall((x - .3 + a * .28, zz), (x - .3 - a * .28, zz)); S("LANE", w.r(0, .56, F + 2.1, F + 2.45)) if i % 3 != 2 else S("LANE", w.r(0, .56, F + 2.1, F + 2.45), mul(WHITE, .25))
        S("MAGS", Wall((x + .42, z1 + .32), (x - .42, z1 + .32)).r(0, .84, F + .1, F + 1.45), sub=(.1 * i, 0, .1 * i + .1, 1)); mark("PROP", (x, F + .5, (z0 + z1) / 2), None, (.84, 1.0, 3.2))
    # aisles
    for i in range(9):
        u = 38.6 + i * 3.35; gondola(u, 10.6, 22.6, ("CANS", "DRINKS")[i % 2], ("DRINKS", "CANS")[i // 2 % 2])
        if i < 8: hang(f"AISLE{i % 4}", u + 1.67, 11.2, F + 2.75, 1.35, 1.6)
    # columns on the garage grid, strip lights
    for u in (19.5, 37.7, 56.0, 74.3):
        for d in (9.3, 23.9): box("PAINT", P(u, (F + Y_CEIL) / 2, d), (.30, Y_CEIL - F, .30), OFFWHITE, skip="bt"); mark("BOX", P(u, (F + Y_CEIL) / 2, d), None, (.30, Y_CEIL - F, .30))
    for i in range(12):
        for d in (2.6, 8.6, 14.6, 20.6): u = 7.0 + i * 6.7; E("white", [P(u, Y_CEIL - .10, d), P(u + 4.2, Y_CEIL - .10, d), P(u + 4.2, Y_CEIL - .10, d + .22), P(u, Y_CEIL - .10, d + .22)], -UP)


# ------------------------------------------------------------------------------------------------ roof
def ortho(px, py):
    """Pixel of the 2024 ortho crop (10 per metre) -> world x, z on the survey footprint."""
    return XW + (px - 295) / 888 * (XE - XW), ZN + (py - 272) / 570 * (SURVEY[14][1] - ZN)


SOLAR = [(y, a, b) for y, runs in {372: ((472, 523), (625, 675)), **{y: ((472, 675),) for y in (396, 420, 443, 467, 490)}, **{y: ((803, 1040),) for y in (340.5, 363.5, 387, 410.5)}, **{y: ((742, 1040),) for y in (434, 457.5)}, **{y: ((742, 1120),) for y in (481, 504.5)},
         **{y: ((338, 438), (513, 665)) for y in (528.5, 551.5)}, 575.5: ((338, 388), (513, 665)), 599: ((338, 388), (615, 665)), **{y: ((338, 388), (470, 532), (615, 665)) for y in (622.5, 646)}, 669.5: ((338, 532),), 693: ((338, 640),), 717: ((410, 640),), 740: ((410, 545),), 763: ((470, 545),),
         **{y: ((828, 1157),) for y in (534.5, 558, 581.5)}, 605: ((888, 1157),), 628.5: ((888, 1003), (1105, 1157)), **{y: ((888, 942), (1105, 1157)) for y in (652, 675, 698.5, 721.5)}, 745: ((735, 942), (990, 1157)), 768.5: ((735, 888), (990, 1157)), 792: ((735, 888), (1042, 1157)), 814: ((735, 787),)}.items() for a, b in runs]


def fan(c, r, y):
    """Condenser fan grille."""
    S("FAN", [V(c[0] + a * r, y + .02, c[2] + b * r) for a, b in ((-.92, .92), (.92, .92), (.92, -.92), (-.92, -.92))])


def unit_box(px, py, sx, sz, h, fans=(), vent=True, col=OFFWHITE, lift=.30):
    """Packaged rooftop unit on a curb."""
    x, z = ortho(px, py); y = Y_ROOF; box("METAL", (x, y + lift / 2, z), (sx * .92, lift, sz * .92), GREYST, skip="bt"); box("METAL", (x, y + lift + h / 2, z), (sx, h, sz), col, skip="b")
    if vent:
        for s in (-1, 1): S("VENT", [(x - s * sx * .42, y + lift + .15, z + s * (sz / 2 + .006)), (x + s * sx * .42, y + lift + .15, z + s * (sz / 2 + .006)), (x + s * sx * .42, y + lift + h * .85, z + s * (sz / 2 + .006)), (x - s * sx * .42, y + lift + h * .85, z + s * (sz / 2 + .006))])
    for a, b, r in fans: fan(V(x + a * sx, 0, z + b * sz), r, y + lift + h)
    mark("PROP", (x, y + (lift + h) / 2, z), None, (sx, lift + h, sz))


def duct(pts, w=.85, h=.60, lift=.45):
    """Insulated duct on sleepers along ortho pixels."""
    Q = [ortho(*p) for p in pts]
    for i, (a, b) in enumerate(zip(Q, Q[1:])):
        L = math.hypot(b[0] - a[0], b[1] - a[1]) + w * .9; yaw = math.atan2(-(b[1] - a[1]), b[0] - a[0]); c = ((a[0] + b[0]) / 2, Y_ROOF + lift + h / 2 + .012 * i, (a[1] + b[1]) / 2); box("METAL", c, (L, h, w), GALV, yaw, skip="")
        for s in np.linspace(-.35, .35, 2): d = rot_y(yaw) @ V(L * s, 0, 0); box("WOOD", (c[0] + d[0], Y_ROOF + lift / 2, c[2] + d[2]), (.12, lift, w * 1.1), srgb(140, 120, 96), yaw, skip="bt")


def build_roof():
    global OBJ
    OBJ = "Safeway_Roof"
    zs = SOUTH[-1][1]; i_ = .32; y = Y_ROOF
    top = [(xe - i_, zs - i_), (xe - i_, zn + CNE), (xe - CNE, zn + i_), (xw + CNW, zn + i_), (xw + i_, zn + CNW), (xw + i_, SOUTH[0][1]), (SOUTH[1][0] + .1, SOUTH[1][1] - i_), (SOUTH[2][0], SOUTH[2][1] - i_)]
    x3 = SOUTH[2][0]; T("ROOF", [(a, y, b) for a, b in top[4:] + [(x3, zn + CNW)]], WHITE, UP); T("ROOF", [(a, y, b) for a, b in ((x3, zn + CNW), (x3, zs - i_), (xe - i_, zs - i_), (xe - i_, zn + CNW))], WHITE, UP); T("ROOF", [(a, y, b) for a, b in ((xw + i_, zn + CNW), (xe - i_, zn + CNW), (xe - i_, zn + CNE), (xe - CNE, zn + i_), (xw + CNW, zn + i_))], WHITE, UP)
    for poly in ([SOUTH[2], SOUTH[3], SOUTH[4]], [SOUTH[4], SOUTH[5], SOUTH[6], SOUTH[7]], [SOUTH[2], SOUTH[4], SOUTH[7], (SOUTH[7][0], zs - i_), (x3, zs - i_)], [SOUTH[7], SOUTH[8], SOUTH[9], (SOUTH[9][0], zs - i_), (SOUTH[7][0], zs - i_)]): T("ROOF", [(a, y - .004, b) for a, b in poly], WHITE, UP)
    for yy, a, b in SOLAR:                              # tilted modules facing south, with a wind deflector behind
        (x0, z), (x1, _) = ortho(a, yy), ortho(b, yy); T("SOLAR", [(x0, y + .14, z + .62), (x1, y + .14, z + .62), (x1, y + .38, z - .62), (x0, y + .38, z - .62)], WHITE, UP); T("METAL", [(x0, y + .02, z - .78), (x1, y + .02, z - .78), (x1, y + .38, z - .62), (x0, y + .38, z - .62)], GALV, (0, .3, -1))
        for x, o in ((x0, -1), (x1, 1)): T("METAL", [(x, y + .02, z - .78), (x, y + .38, z - .62), (x, y + .14, z + .62), (x, y + .02, z + .62)], GREYST, (o, 0, 0))
    for a, b in (((340, 518), (683, 518)), ((697, 522), (1172, 522)), ((692, 377), (696, 620)), ((555, 731), (735, 731))):                                                     # expansion-joint curbs
        (x0, z0), (x1, z1) = ortho(*a), ortho(*b); box("ROOF", ((x0 + x1) / 2, y + .16, (z0 + z1) / 2), (max(abs(x1 - x0), .34), .32, max(abs(z1 - z0), .34)), mul(WHITE, .86))
    one = ((.18, 0, .36),)
    for px, py in ((395, 388), (623, 331), (425, 616), (420, 780), (583, 781), (680, 717)): unit_box(px, py, 1.9, 1.5, 1.05, one)
    unit_box(762, 640, 2.9, 9.6, 2.1, ((-.2, .36, .42), (.2, .36, .42), (-.2, .44, .42), (.2, .44, .42)), lift=.4)
    unit_box(712, 665, 1.25, 8.4, 1.5, [(0, -.38 + .19 * i, .46) for i in range(5)], False, GALV); unit_box(818, 672, 2.6, 7.4, 1.5, [(s, -.38 + .19 * i, .46) for i in range(5) for s in (-.25, .25)], False, GALV)
    unit_box(856, 677, 1.25, 6.0, 1.5, [(0, -.36 + .24 * i, .46) for i in range(4)], False, GALV); unit_box(1028, 699, 7.4, 2.6, 1.5, [(-.38 + .19 * i, s, .46) for i in range(5) for s in (-.25, .25)], False, GALV)
    unit_box(722, 385, 2.0, 2.0, 1.3, (), True); unit_box(1068, 385, 1.9, 1.8, 1.3, (), True); unit_box(395, 418, 1.7, 1.7, 1.2, (), True)
    duct([(320, 433), (395, 430)], .9); duct([(404, 412), (462, 397)], .7); duct([(720, 372), (720, 300), (806, 298)], 1.0); duct([(735, 388), (798, 378)], .9); duct([(1072, 400), (1080, 452)], .8); duct([(1082, 382), (1118, 388), (1138, 405), (1178, 405)], .9)
    for px, py in ((483, 527), (483, 553), (483, 585), (370, 715), (385, 740), (365, 757), (460, 646), (706, 557), (963, 785), (1026, 787)): x, z = ortho(px, py); tube("METAL", (x, y, z), (x, y + .55, z), .10, .10, 6, GALV); tube("METAL", (x, y + .55, z), (x, y + .72, z), .19, .05, 6, GALV, True)
    x, z = ortho(395, 788); tube("METAL", (x, y, z), (x, y + .8, z), .45, .45, 9, OFFWHITE); tube("METAL", (x, y + .8, z), (x, y + 1.05, z), .62, .2, 9, OFFWHITE, True)                                       # kitchen exhaust
    x, z = ortho(578, 655); tube("STEEL", (x, y, z), (x, y + .9, z), .05, .05, 5, GALV); tube("METAL", (x + .1, y + 1.05, z + .1), (x + .22, y + 1.14, z + .24), .10, .55, 9, OFFWHITE, True)                       # dish


# ------------------------------------------------------------------------------------------------ sidewalk, terrace, furniture
def cart(c, yaw):
    """Wire cart with the red handle."""
    R = rot_y(yaw); q = lambda x, h, z: V(*c) + R @ V(x, h, z); b = lambda a, e, r=.012, col=GALV: tube("STEEL", q(*a), q(*e), r, r, 3, col)
    T0 = [(-.40, .98, -.26), (.42, .88, -.20), (.42, .88, .20), (-.40, .98, .26)]; B0 = [(-.34, .55, -.22), (.36, .55, -.16), (.36, .55, .16), (-.34, .55, .22)]
    for i in range(4): b(T0[i], T0[(i + 1) % 4])
    for i in range(4): T("LOUVER", [q(*B0[i]), q(*B0[(i + 1) % 4]), q(*[(m + n) / 2 for m, n in zip(T0[(i + 1) % 4], B0[(i + 1) % 4])]), q(*[(m + n) / 2 for m, n in zip(T0[i], B0[i])])], GREYST, R @ V(*[(-1, 0, 0), (0, 0, -1), (1, 0, 0), (0, 0, 1)][(i + 1) % 4]))
    for z in (1, -1):
        for a, e in ((B0[0], T0[0]), (B0[1], T0[1])): b((a[0], a[1], a[2] * z), (e[0], e[1], e[2] * z), .012)
        b((-.44, .14, -.24 * z), (.40, .13, -.18 * z), .016); b((-.44, .14, -.24 * z), (-.42, 1.0, -.25 * z), .016)
        for x in (-.40, .38): tube("PAINT", q(x, .06, -.22 * z - .015), q(x, .06, -.22 * z + .015), .06, .06, 4, RUBBER)
    tube("PAINT", q(-.47, 1.02, -.27), q(-.47, 1.02, .27), .024, .024, 5, RED)


def corral(w, u0, u1, d, count):
    """Cart bay against wall w: rails, hoops, sign, nested carts."""
    g = lambda u: walk(*w.xz(u, .5)) + .012; y = (g(u0) + g(u1)) / 2
    for i in range(count): c = w.p(u0 + .60 + i * .36, 0, d / 2); cart((c[0], g(u0 + .6 + i * .36), c[2]), math.atan2(-w.u[2], w.u[0]))
    for v in (.45, .95): tube("METAL", w.p(u0, y + v, d), w.p(u1, y + v, d), .024, .024, 5, CHROME)
    for u in (u0, (u0 + u1) / 2, u1): tube("METAL", w.p(u, y - .15, d), w.p(u, y + 1.02, d), .03, .03, 6, CHROME, True)
    tube("METAL", w.p(u1, y + .95, .03), w.p(u1, y + .95, d), .024, .024, 5, CHROME); tube("METAL", w.p(u0, y - .05, d), w.p(u0, y + 1.5, d), .03, .03, 6, CHROME)
    S("CARTS", w.r(u0, u0 + .62, y + 1.24, y + 1.50, d + .036)); w.b("PAINT", u0 - .01, u0 + .63, y + 1.23, y + 1.51, d + .01, d + .031, BLACK, bottom=True); solid(w, u0, u1, y, y + 1.05, .05, d + .03, "CORRAL")


def apron_y(u, z):
    """Paving in front of the store: meets the public walk, and rises to the store floor at each pair of doors."""
    x = XE - u; y = walk(x, z) + .012
    for a, b in (DOOR_E, DOOR_W): k = max(0.0, 1 - max(a - u, u - b, 0) / 1.5); t = min(1.0, max(0.0, (z - (ZN - 1.45)) / (RECESS + 1.30))); y += k * t * (F - y)
    return y


def slab4(kind, a, b, c, d, t=.30):
    """Tilted slab collider whose top carries the corners a, b (one edge) and d, c (the opposite edge)."""
    a, b, c, d = (V(*p) for p in (a, b, c, d)); e1, e2 = (b - a + c - d) / 2, (d - a + c - b) / 2; s = unit(e1); up = np.cross(s, e2); up = unit(up if up[1] > 0 else -up); f = np.cross(s, up); m = (a + b + c + d) / 4
    mark(kind, m - up * t / 2, np.c_[s, up, f], (float(np.linalg.norm(e1)), t, abs(float(e2 @ f))))


def build_site():
    global OBJ
    OBJ = "Safeway_Site"
    # apron between the store and the public sidewalk, one strip per bay, graded to the doors
    U = sorted({0.3, U0, PAV_E[0], DOOR_E[0] - 1.5, *DOOR_E, DOOR_E[1] + 1.5, PAV_E[1], 27.0, 31.0, NICHE[0], MID[0], 43.0, 47.7, 52.4, MID[1], 61.0, 65.2, PAV_W[0], DOOR_W[0] - 1.5, *DOOR_W, DOOR_W[1] + 1.5, PAV_W[1], 81.6, U1, XE - xw - .3})
    zf = ZN - 1.45
    for a, b in zip(U, U[1:]):
        m = (a + b) / 2; door = any(p < m < q for p, q in (DOOR_E, DOOR_W)); pav = any(p < m < q for p, q in (PAV_E, MID, PAV_W)); corner = m < U0 or m > U1; zb = zn - PAV_D + RECESS if door else (zn - PAV_D if pav else zn)
        zi = lambda u: zb + (0 if not corner else (U0 - u if m < U0 else u - U1)); rows = [0, .5, 1] if door else [0, 1]
        for r0, r1 in zip(rows, rows[1:]):
            Q = [(XE - u, apron_y(u, zf + (zi(u) - zf) * r), zf + (zi(u) - zf) * r) for u, r in ((a, r0), (b, r0), (b, r1), (a, r1))]
            for tri in ((0, 1, 2), (0, 2, 3)): T("CONC", [Q[i] for i in tri], WHITE, UP)
            slab4("FLOOR", *Q)
        for d in ([DOOR_E, DOOR_W] if door else []):
            if d[0] < m < d[1]: T("FLOOR", [P(a, F + .008, RECESS + .30), P(b, F + .008, RECESS + .30), P(b, F + .008, RECESS + 2.5), P(a, F + .008, RECESS + 2.5)], mul(WHITE, .22), UP)        # entrance mat
    X = np.linspace(-1164.25, -1147.25, 6); zk = -153.50  # pbot_sidewalks_v4 stops at SE 28th; the ortho shows one unbroken walk in front of the east door
    for a, b in zip(X, X[1:]):
        y = lambda x, z: walk(x, z) + (.012 if z > ZN - 2 else .004); Q = [(b, y(b, zk), zk), (a, y(a, zk), zk), (a, y(a, zf), zf), (b, y(b, zf), zf)]
        for tri in ((0, 1, 2), (0, 2, 3)): T("CONC", [Q[i] for i in tri], WHITE, UP)
        T("CAST", [(b, dem(b, zk) - .15, zk), (a, dem(a, zk) - .15, zk), Q[1], Q[0]], CASTC, (0, 0, -1)); slab4("FLOOR", *Q)
    for (a, b) in (DOOR_E, DOOR_W):                     # bollards guard both entrances, tactile strip at the top of each grade
        n = 4
        for i in range(n):
            u = a + .3 + (b - a - .6) * i / (n - 1); z = ZN - 1.72; y = walk(XE - u, z); c = V(XE - u, y - .05, z); tube("PAINT", c, c + UP * 1.0, .085, .085, 7, BRONZE); tube("PAINT", c + UP * 1.0, c + UP * 1.06, .085, .03, 7, BRONZE, True); tube("PAINT", c + UP * .78, c + UP * .92, .089, .089, 7, SAFETY); mark("BOLLARD", (c[0], y, z), None, (.18, 1.05, .18))
    for z in (ZN - .75, ZN - 1.95, ZN - 3.15): x = XE + .55; y = max(dem(x, z), dem(x, z - 1.2)) + .275; S("TACTILE", [(x - .3, y, z), (x - .3, y, z - 1.2), (x + .3, y, z - 1.2), (x + .3, y, z)][::-1])                          # domes where the walk meets the drive
    # bike staples between the awnings, as photographed; cart bays; propane cage; bins; sandwich board
    for u in (5.6, 6.9, 8.2, 9.5, 33.2, 34.4, 58.0, 59.1, 67.4):
        z = ZN - .55; y = apron_y(u, z); Q = [(XE - u, y + h, z + e) for e, h in ((-.38, -.05), (-.38, .70), (-.26, .84), (.26, .84), (.38, .70), (.38, -.05))]
        for a, b in zip(Q, Q[1:]): tube("METAL", a, b, .028, .028, 4, BRONZE)
        mark("PROP", (XE - u, y + .42, z), None, (.08, .86, .82))
    corral(nw(PAV_E[1], NICHE[0]), 1.5, 4.5, .98, 3); corral(nw(MID[1], PAV_W[0]), 2.9, 5.5, .98, 3)
    w = nw(*PAV_E, PAV_D); u, g = 10.76, walk(*w.xz(10.76, .4)) + .01; box("LOUVER", w.p(u, g + .95, .42), (1.7, 1.9, .74), GREYST); S("PROPANE", w.r(u - .84, u + .84, g + .98, g + 1.86, .80)); solid(w, u - .85, u + .85, g, g + 1.9, .05, .80, "PROP")
    z, x = ZN - 1.3, XE - 4.2; y = walk(x, z); R = [Wall((x + .34, z - .22), (x - .34, z - .22)), Wall((x - .34, z + .22), (x + .34, z + .22))]
    for f in R: S("AFRAME", [f.p(0, y + .02, 0), f.p(.68, y + .02, 0), f.p(.68, y + .84, -.20), f.p(0, y + .84, -.20)])
    mark("PROP", (x, y + .42, z), None, (.68, .84, .44))
    for u in (13.0, 69.0): z = ZN - 1.05; y = walk(XE - u, z); c = V(XE - u, y, z); tube("METAL", c, c + UP * .88, .27, .29, 9, BRONZE); tube("METAL", c + UP * .88, c + UP * 1.0, .32, .18, 9, BLACK, True); mark("PROP", c + UP * .5, None, (.6, 1.0, .6))
    for i, u in enumerate((14.0, 24.2, 70.1, 77.9)): z = ZN - .55; y = apron_y(u, z); c = V(XE - u, y - .04, z); tube("CAST", c, c + UP * .62, .30, .42, 8, CASTC); blossom(c[0], c[1] + .50, z, .42, (0, 2, 1, 3)[i], 7, False); mark("PROP", c + UP * .5, None, (.8, 1.0, .8))
    build_terrace()


def build_terrace():
    """Brick-walled corner terrace at SE 27th, level with the store floor, with cafe tables under umbrellas."""
    xn, r = xw + CNW, .9; E_, zp, xp = XE - PAT_E, PAT_N, PAT_W; zc = zn + CNW; deep = xw - xp > 1.2; ze = zc + 4.6 if deep else zc + .02
    path = [(E_, zp), (xp + r, zp), (xp, zp + r), (xp, ze), (xw, ze)]; y = F
    for poly in ([(E_, zp), (xn, zp), (xn, zn), (E_, zn)], [(xn, zn), (xn, zp), (xp + r, zp), (xp, zp + r), (xp, zc), (xw, zc)]) + (([(xw, zc), (xp, zc), (xp, ze), (xw, ze)],) if deep else ()): T("CONC", [(a, y, b) for a, b in poly], mul(WHITE, .95), UP)
    for p, q in zip(path, path[1:]):
        w = Wall(p, q); lo = low(w)
        if w.L < .2: continue
        for a, b in ((0, w.L),): w.q("BRICK", a, b, lo, F + .92); w.q("BRICK", a, b, F - .02, F + .92, -.25, mul(WHITE, .9), back=True); T("PLINTH", w.r(a, b, Y_SKIRT, lo + .02, -.01), mul(WHITE, .8), w.n)
        w.run("CAST", [(0, F + .90), (.04, F + .90), (.04, F + 1.02), (-.29, F + 1.02), (-.29, F + .90), (-.25, F + .90)], .41, .41, CASTC); tube("METAL", w.p(0, F + 1.30, -.12), w.p(w.L, F + 1.30, -.12), .026, .026, 5, BRONZE)
        for u in np.linspace(.15, w.L - .15, max(2, round(w.L / 1.5) + 1)): tube("METAL", w.p(u, F + 1.0, -.12), w.p(u, F + 1.30, -.12), .02, .02, 4, BRONZE)
        solid(w, 0, w.L, lo, F + 1.32, -.25, .02); w.b("CAST", 0, w.L, F - .16, F - .02, 0, .04, CASTC, ends=False, bottom=True)
    w = Wall((E_, zn), (E_, zp)); w.q("BRICK", 0, w.L, low(w) - .1, F); g = apron_y(PAT_E - 1.0, (zn + zp) / 2); n = max(1, math.ceil((F - g) / .17))                   # steps down to the door apron
    for i in range(n - 1): x0 = E_ + .34 * i; y1 = F - (F - g) * (i + 1) / n; box("CONC", (x0 + .17, (y1 + g) / 2 - .1, (zn + zp) / 2), (.34, y1 - g + .2, zn - zp - .02)); E("amber", [(x0 + .29, y1 + .003, zn - .03), (x0 + .335, y1 + .003, zn - .03), (x0 + .335, y1 + .003, zp + .03), (x0 + .29, y1 + .003, zp + .03)], UP)
    L = .34 * n; slab4("FLOOR", (E_ + L, g, zn), (E_ + L, g, zp), (E_, F, zp), (E_, F, zn)); mark("FLOOR", ((E_ + xn) / 2, F - .15, (zn + zp) / 2), None, (E_ - xn, .30, zn - zp)); tube("METAL", (E_ + L, g + .9, zp + .06), (E_, F + .95, zp + .06), .024, .024, 5, BRONZE); tube("METAL", (E_ + L, g - .05, zp + .06), (E_ + L, g + .9, zp + .06), .024, .024, 5, BRONZE)
    mark("FLOOR", ((xn + xp) / 2, F - .15, (zp + ze) / 2), None, (xn - xp, .30, ze - zp))
    spots = [(xw + 1.25, zn + .62, True), (xw + 3.1, zp + .85, False)] + ([(xp + 1.5, zc + .6, True), (xp + 1.5, zc + 3.1, True)] if deep else [(E_ - 1.9, zp + .80, False)])
    for k, (x, z, big) in enumerate(spots):
        tube("METAL", (x, F, z), (x, F + .72, z), .035, .035, 5, BRONZE); tube("METAL", (x, F + .71, z), (x, F + .745, z), .36, .36, 10, GALV, True); tube("METAL", (x, F, z), (x, F + .03, z), .24, .22, 8, BRONZE, True); mark("PROP", (x, F + .37, z), None, (.72, .74, .72))
        for s in (-1, 1): a = (0, s * .68) if big and k else (s * .68, 0); box("PAINT", (x + a[0], F + .45, z + a[1]), (.40, .04, .40), BRONZE, skip=""); box("PAINT", (x + a[0] * 1.28, F + .68, z + a[1] * 1.28), (.04 if a[0] else .40, .38, .40 if a[0] else .04), BRONZE, skip=""); tube("STEEL", (x + a[0], F, z + a[1]), (x + a[0], F + .44, z + a[1]), .16, .03, 4, BRONZE)
        tube("METAL", (x, F + .74, z), (x, F + 2.62, z), .024, .024, 5, GALV); R_, h0, h1 = (1.15 if big else .92), F + 2.10, F + 2.62; C = [V(x + R_ * math.cos(t), h0, z + R_ * math.sin(t)) for t in (np.arange(8) + .5) * math.pi / 4]; tip = V(x, h1, z)
        for i, (a, b) in enumerate(zip(C, C[1:] + C[:1])): o = (a + b) / 2 - V(x, h0, z); c = SBGREEN if k == 0 or i % 2 == 0 else OFFWHITE; T("PAINT", [a, b, tip], c, o + UP * 2); T("PAINT", [a, b, tip], mul(c, .55), -o - UP * 2); T("PAINT", [a - UP * .14, b - UP * .14, b, a], c, o);


def colliders():
    for w, a, b, v0, v1 in WALLS: solid(w, a, b, Y_SKIRT if v0 is None else v0, v1, -.38, .04)
    for (a, b), d in ((PAV_E, DOOR_E), (PAV_W, DOOR_W)):  # door walls: the sliding leaves stand open
        q = nw(*d, PAV_D - RECESS); L = q.L; g = L / 4
        solid(q, 0, L / 2 - g * .86, F - .2, F + 4.0, -.10, .10); solid(q, L / 2 + g * .86, L, F - .2, F + 4.0, -.10, .10); solid(q, L / 2 - g * .86, L / 2 + g * .86, F + 2.45, F + 4.0, -.10, .10)
        for u in (0, L): solid(q, u - .12, u + .12, F - .5, F + 4.0, -.10, RECESS)
    w = Wall((xe - .3, ZN + DEPTH + .2), (xw + .3, ZN + DEPTH + .2)); solid(w, 0, w.L, F - .2, Y_CEIL, -.1, .2)
    flat = lambda x0, x1, z0, z1, y, t=.30: mark("FLOOR", ((x0 + x1) / 2, y - t / 2, (z0 + z1) / 2), None, (x1 - x0, t, z1 - z0)); zs = SOUTH[-1][1]
    flat(xw + .3, xe - .3, zn + CNW, ZN + DEPTH, F); flat(xw + CNW, xe - CNE, zn + .3, zn + CNW, F)
    for d in (DOOR_E, DOOR_W): flat(XE - d[1], XE - d[0], zn - PAV_D + RECESS - .05, zn + .35 + RECESS, F)
    flat(xw + .3, xe - .3, zn + .3, zs - .3, Y_ROOF); flat(SOUTH[5][0], SOUTH[6][0] - .3, zs - .3, ZS - .3, Y_ROOF); flat(xw + .3, xe - .3, zn + .3, ZN + DEPTH, Y_CEIL + .35, .3)


def build():
    build_north(); build_returns(); build_ramp(); build_signs(); build_store(); build_roof(); build_site(); colliders(); clean(); return check_geometry()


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


FONTS = {"hum": ["Tahoma Bold.ttf", "Trebuchet MS Bold.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "tahomabd.ttf"], "heavy": ["Arial Black.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "ariblk.ttf"], "sans": ["Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"], "ital": ["Arial Bold Italic.ttf", "DejaVuSans-Bold.ttf", "arialbi.ttf"],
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


# ------------------------------------------------------------------------------------------------ signage sheet
def emblem(s, x, y, w, h, em=.95):
    """The Safeway mark: a white S ribbon through a red, squared-off disc."""
    yy, xx = np.mgrid[0:s.ht, 0:s.w] + .5; a, b = np.abs((xx - x - w / 2) / (w / 2)), np.abs((yy - y - h / 2) / (h / 2)); s.paint(np.clip((1 - (a ** 3 + b ** 3) ** (1 / 3)) * min(w, h) / 2 + .5, 0, 1), (218, 22, 36), em)
    t = np.linspace(0, 1, 49); c = .5 + .085 * np.cos(math.pi * t) - .165 * np.sin(2 * math.pi * t); k = .178 * np.sin(math.pi * t) ** .85 + .004; v = .07 + .86 * t
    s.paint(fill((s.ht, s.w), [[(x + w * (c[i] - k[i]), y + h * v[i]) for i in range(49)] + [(x + w * (c[i] + k[i]), y + h * v[i]) for i in range(48, -1, -1)]]), (252, 250, 248), em)


def tex_signage():
    s = Sheet(SREG); W_ = (252, 250, 246); INK = (30, 28, 28)
    s.use("EMBLEM", (218, 22, 36), .95); emblem(s, 2, 2, s.w - 4, s.ht - 4)
    s.use("ROUNDEL", (0, 98, 65), .7); c = s.w / 2; s.paint(s.disc(c, c, 190), W_, .9); s.paint(s.disc(c, c, 182), (0, 98, 65), .7); s.paint(s.disc(c, c, 118), W_, .9); s.paint(s.disc(c, c, 111), (0, 98, 65), .7)
    for word_, a0, sg in (("STARBUCKS", -math.pi / 2, 1), ("COFFEE", math.pi / 2, -1)):                 # letters set round the ring
        for i, ch in enumerate(word_):
            a = a0 + sg * (i - (len(word_) - 1) / 2) * .285; O = font("sans").outline(ch); A = np.concatenate(O); m = (A.min(0) + A.max(0)) / 2; m[1] = .358; r = a + math.pi / 2 if sg > 0 else a - math.pi / 2; C, Q = math.cos(r), math.sin(r)
            s.paint(fill((s.ht, s.w), [[(c + 150 * math.cos(a) + 58 * ((p[0] - m[0]) * C + (p[1] - m[1]) * Q), c + 150 * math.sin(a) + 58 * ((p[0] - m[0]) * Q - (p[1] - m[1]) * C)) for p in o] for o in O]), W_, .9)
    s.paint(s.disc(c, c - 18, 34, 40), W_, .9); s.paint(s.disc(c, c - 12, 21, 27), (0, 98, 65), .7); s.paint(s.disc(c, c - 10, 17, 23), W_, .9)                      # simplified siren: head, crown, hair, tails
    s.paint(fill((s.ht, s.w), [[(c - 26, c - 58), (c - 30, c - 82), (c - 13, c - 70), (c, c - 92), (c + 13, c - 70), (c + 30, c - 82), (c + 26, c - 58)]]), W_, .9)
    for sg in (-1, 1):
        for k in range(4): s.line(c + sg * (30 + 9 * k), c - 20 + 8 * k, c + sg * (38 + 12 * k), c + 70 - 6 * k, 5, W_, .9)
        s.line(c + sg * 8, c + 26, c + sg * 30, c + 92, 9, W_, .9)
    cols = {"PHARMACY": (28, 92, 150), "BAKERY": (150, 84, 40), "DELI": (176, 42, 36), "PRODUCE": (52, 122, 58), "FLORAL": (150, 52, 112), "STARBUCKS": (0, 98, 65), "DAIRY": (36, 104, 168), "SEAFOOD": (26, 70, 122), "WINE": (96, 28, 48)}; say = {"SEAFOOD": "MEAT & SEAFOOD", "WINE": "BEER & WINE"}
    for k in HEADS:
        s.use("HD_" + k, cols[k], .55); s.rect(0, s.ht - 10, s.w, 10, W_, .7); s.paint(s.text("hum", say.get(k, k), 30, 20, s.w - 60, 66, .03), W_, .95, .9)
    for k in DECALS:                                    # frosted vinyl bands on the shop windows
        s.use("DC_" + k, (236, 238, 234), .42); s.rect(0, 0, 150, s.ht, cols[k], .6); s.paint(s.text("hum", {"WINE": "Beer & Wine"}.get(k, k.title()), 172, 40, 320, 72, .01), cols[k], .35); x, y = 75, 80
        if k == "PHARMACY": s.rect(x - 14, y - 46, 28, 92, W_, .9); s.rect(x - 46, y - 14, 92, 28, W_, .9)
        elif k == "BAKERY": s.ball(x, y + 6, 54, 32, (238, 190, 118), .6, .1, .8); [s.line(x - 26 + 22 * i, y - 14, x - 12 + 22 * i, y + 14, 6, (168, 104, 50), .4) for i in range(3)]
        elif k == "STARBUCKS": s.paint(fill((s.ht, s.w), [[(x - 34, y - 36), (x + 34, y - 36), (x + 24, y + 50), (x - 24, y + 50)]]), W_, .9); s.rect(x - 40, y - 48, 80, 13, W_, .9); s.paint(s.disc(x, y + 4, 17), (0, 98, 65), .6)
        elif k == "FLORAL": [s.paint(s.disc(x + 26 * math.cos(a), y - 8 + 26 * math.sin(a), 18), W_, .9) for a in np.arange(5) * 2 * math.pi / 5]; s.paint(s.disc(x, y - 8, 14), (246, 200, 70), .8); s.line(x, y + 20, x, y + 66, 6, W_, .9)
        elif k == "DELI": s.ball(x, y - 12, 52, 22, (238, 190, 118), .6, .1, .8); s.rect(x - 52, y + 2, 104, 10, (110, 170, 70), .6); s.rect(x - 52, y + 12, 104, 10, (224, 90, 80), .6); s.rect(x - 52, y + 22, 104, 16, (238, 190, 118), .6)
        else: s.paint(s.disc(x, y - 22, 26, 32), W_, .9); s.rect(x - 3, y, 6, 48, W_, .9); s.rect(x - 22, y + 46, 44, 6, W_, .9)
    s.use("HOURS", (246, 246, 244), .25); emblem(s, 84, 14, 88, 88, .5); s.paint(s.text("hum", "SAFEWAY", 44, 110, 168, 30), INK); s.paint(s.text("hum", "STORE HOURS", 48, 164, 160, 22), INK); s.paint(s.text("hum", "OPEN DAILY", 40, 202, 176, 28), (214, 24, 38), .3); s.paint(s.text("hum", "2800 SE HAWTHORNE", 26, 262, 204, 18), INK)
    s.use("POSTER0", (244, 240, 230), .2); s.rect(14, 14, 228, 62, (214, 24, 38), .3); s.paint(s.text("hum", "WEEKLY AD", 28, 28, 200, 34), W_, .4); [s.ball(52 + 76 * (i % 3), 128 + 80 * (i // 3), 30, 29, c_, .15) for i, c_ in enumerate(((232, 128, 30), (206, 40, 40), (120, 170, 50), (236, 200, 60), (150, 60, 120), (232, 226, 200)))]; [s.rect(34 + 76 * (i % 3), 162 + 80 * (i // 3), 38, 10, (40, 40, 44)) for i in range(6)]; s.rect(14, 292, 228, 14, (214, 24, 38), .3)
    s.use("POSTER1", (36, 92, 52), .2); s.paint(s.text("hum", "FRESH", 28, 24, 200, 48), W_, .4); s.paint(s.text("hum", "LOCAL PRODUCE", 28, 82, 200, 22), (236, 214, 120), .4); [s.ball(58 + 46 * (i % 4), 158 + 46 * (i // 4), 27, 25, c_, .15) for i, c_ in enumerate(((226, 60, 40), (240, 180, 50), (120, 170, 60), (236, 120, 40)) * 3)]
    s.use("POSTER2", (28, 92, 150), .2); s.rect(112, 40, 32, 104, W_, .5); s.rect(76, 76, 104, 32, W_, .5); s.paint(s.text("hum", "FLU SHOTS", 26, 178, 204, 40), W_, .5); s.paint(s.text("hum", "TODAY", 66, 236, 124, 32), (250, 214, 90), .5)
    blue = (20, 84, 156)
    s.use("PARKIN", blue, .55); s.paint(s.rrect(24, 18, 124, 124, 18), W_, .9); s.paint(s.text("hum", "P", 44, 30, 84, 100), blue, .6); s.paint(s.text("hum", "CUSTOMER PARKING", 180, 42, 690, 76), W_, .9); s.line(950, 30, 950, 112, 16, W_, .9); s.paint(fill((s.ht, s.w), [[(908, 92), (992, 92), (950, 138)]]), W_, .9)
    s.use("PARKOUT", (38, 40, 44), .3); s.paint(s.text("hum", "EXIT ONLY", 40, 40, 420, 80), W_, .9); s.paint(s.rrect(500, 24, 484, 112, 14), (214, 24, 38), .7); s.paint(s.text("hum", "DO NOT ENTER", 526, 50, 432, 60), W_, .9)
    s.use("CLEAR", (244, 190, 32), .35); s.paint(s.text("hum", "CLEARANCE 7'-0\"", 90, 26, 844, 76, .03), INK); [s.paint(fill((s.ht, s.w), [[(x, 0), (x + 30, 0), (x + 8, 128), (x - 22, 128)]]), INK) for x in (24, 1000)]
    s.use("WELCOME", (40, 40, 42), .1); emblem(s, 40, 14, 100, 100, .9); s.paint(s.text("hum", "SAFEWAY", 166, 34, 320, 60, .02), W_, .9); s.rect(520, 22, 4, 84, (200, 200, 200), .5); s.paint(s.text("hum", "Welcome to Hawthorne", 552, 36, 440, 58), W_, .8)
    for i, (t1, t2) in enumerate((("CEREAL", "COFFEE"), ("SOUP", "PASTA"), ("SNACKS", "SODA"), ("PAPER", "CLEANING"))): s.use(f"AISLE{i}", (246, 246, 242), .5); s.rect(0, 0, 84, 160, (214, 24, 38), .7); s.paint(s.text("hum", str(3 + 2 * i), 14, 38, 56, 84), W_, .95); s.paint(s.text("hum", t1, 98, 34, 146, 34), INK, .2); s.paint(s.text("hum", t2, 98, 92, 146, 34), INK, .2)
    s.use("LANE", (250, 250, 246), .9); s.paint(s.disc(128, 80, 74), (214, 24, 38), .9); s.paint(s.text("hum", "OPEN", 72, 56, 112, 48), W_, 1.0)
    s.use("CARTS", (214, 24, 38), .2); s.paint(s.text("hum", "CART RETURN", 20, 54, 344, 52), W_, .4); s.use("NUMBER", tuple(int(255 * v) for v in (.50, .28, .22))); s.rect(0, 0, s.w, s.ht, (62, 56, 50)); s.paint(s.text("hum", "2800", 50, 28, 284, 104), (240, 236, 226), .5)
    s.use("EXIT", (236, 240, 238), .8); s.paint(s.text("hum", "EXIT", 20, 16, 152, 64), (22, 150, 70), 1.0)
    s.use("AUTODOOR", (232, 236, 236), .15); s.paint(s.disc(96, 96, 90), (30, 90, 170), .2); s.paint(s.disc(96, 96, 80), (244, 246, 246), .2); s.paint(s.text("hum", "AUTOMATIC", 30, 62, 132, 26), (30, 90, 170), .2); s.paint(s.text("hum", "DOOR", 46, 100, 100, 32), (30, 90, 170), .2)
    s.use("DOCK", (236, 236, 230), .1); s.paint(s.text("hum", "RECEIVING", 40, 30, 432, 68), INK)
    s.use("PROPANE", (52, 54, 56)); s.rect(0, 0, s.w, 70, (20, 70, 150), .15); s.paint(s.text("hum", "PROPANE EXCHANGE", 30, 16, 452, 40), W_, .3)
    for r in range(2):
        for i in range(8): s.ball(34 + 64 * i, 132 + 104 * r, 25, 40, (206, 210, 212), .02, .2, .6); s.rect(24 + 64 * i, 86 + 104 * r, 20, 10, (150, 154, 158))
    [s.rect(x, 70, 3, 218, (120, 124, 128)) for x in range(0, 512, 16)]; [s.rect(0, y, 512, 4, (120, 124, 128)) for y in (70, 178, 284)]
    s.use("AFRAME", (246, 206, 50), .1); s.rect(14, 14, 292, 356, (250, 248, 240), .1); s.rect(14, 14, 292, 96, (214, 24, 38), .2); s.paint(s.text("hum", "TODAY", 54, 36, 212, 52), W_, .3); s.ball(160, 196, 84, 56, (226, 150, 60), .05, .2, .5); s.ball(160, 184, 60, 34, (206, 110, 40), .05, .3, .5); s.paint(s.text("hum", "HOT DELI", 50, 284, 220, 50), (214, 24, 38), .1)
    s.use("TACTILE", (232, 176, 34)); yy, xx = np.mgrid[0:128, 0:512] + .5; d = np.hypot((xx % 32) - 16, (yy % 32) - 16); s.H[:] = np.clip((11 - d) / 4, 0, 1); s.A[:] *= (.86 + .14 * np.clip((12 - d) / 3, 0, 1))[..., None]; s.R[:] = .7
    s.use("VENT", (150, 154, 156)); [(s.rect(10, y, 300, 9, (196, 200, 202), 0, .9), s.rect(10, y + 9, 300, 11, (54, 56, 60), 0, .1)) for y in range(12, 300, 22)]
    s.use("FAN", (120, 124, 126)); s.paint(s.disc(128, 128, 124), (32, 34, 36), 0, .1)
    for k in range(5): a = k * 2 * math.pi / 5; s.paint(fill((256, 256), [[(128 + 20 * math.cos(a), 128 + 20 * math.sin(a)), (128 + 112 * math.cos(a + .1), 128 + 112 * math.sin(a + .1)), (128 + 112 * math.cos(a + .75), 128 + 112 * math.sin(a + .75)), (128 + 20 * math.cos(a + .9), 128 + 20 * math.sin(a + .9))]]), (92, 96, 98), 0, .5)
    yy, xx = np.mgrid[0:256, 0:256] + .5; d = np.hypot(xx - 128, yy - 128); s.paint((np.abs((d % 16) - 8) < 1.3) * (d < 124) * 1.0, (168, 172, 174), 0, .9); s.paint(s.disc(128, 128, 22), (150, 154, 156), 0, 1.0)
    for n, i in SWATCH.items():
        c, e = {"white": ((250, 250, 246), 1.0), "warm": ((255, 222, 168), 1.0), "red": ((226, 24, 38), .9), "green": ((26, 150, 84), .8), "ink": ((26, 24, 24), .5), "amber": ((240, 190, 50), .15), "black": ((14, 14, 16), 0), "ice": ((200, 232, 255), 1.0)}[n]
        s.a[SW_Y:SW_Y + 64, i * 64:i * 64 + 64] = np.array(c) / 255; s.e[SW_Y:SW_Y + 64, i * 64:i * 64 + 64] = np.array(c) / 255 * e
    i = SWATCH["ink"]; s.e[SW_Y:SW_Y + 64, i * 64:i * 64 + 64] = (.205, .198, .182)                # day-and-night letters: black by day, a soft white after dark
    return np.clip(s.a, .004, 1), normal_from(s.h, 2.5), np.dstack([np.ones((N, N)), s.r, np.zeros((N, N))]), np.clip(s.e, 0, 1)


# ------------------------------------------------------------------------------------------------ interior sheet
LABELS = [(206, 40, 38), (240, 190, 40), (40, 130, 60), (240, 236, 224), (30, 84, 160), (236, 120, 36), (130, 190, 60), (170, 40, 90), (70, 50, 40), (250, 220, 120), (60, 160, 170)]


def shelves(s, g, rows, kinds, em=.62, back=(206, 202, 192), edge=(214, 24, 38)):
    """Lit grocery shelving: pale uprights, red shelf edges with price tags, goods in straight facings."""
    W, H = s.w, s.ht; s.rect(0, 0, W, H, back, .25); rh = H / rows
    for r in range(rows):
        y1 = (r + 1) * rh - 17; s.rect(0, r * rh, W, 20, (110, 106, 100), .12); x = 4
        while x < W - 12:
            k = kinds[int(g.integers(len(kinds)))]; c = np.array(LABELS[int(g.integers(len(LABELS)))]); c2 = np.array(LABELS[int(g.integers(len(LABELS)))]); n = int(g.integers(3, 7)); w, h = {"can": (22, 30), "bottle": (15, 62), "bag": (40, 60), "box": (26, 54), "cup": (26, 28), "pill": (13, 22), "mag": (48, 64)}[k]; h = min(h, rh - 26)
            for i in range(n):
                if x + w > W - 4: break
                if k == "mag": c, c2 = (np.array(LABELS[int(q)]) for q in g.integers(len(LABELS), size=2))
                for st in range(2 if k in ("can", "cup", "pill") and rh > 2 * h + 24 else 1):
                    b = y1 - st * (h + 2); s.rect(x, b - h, w - 1, h, c, em, .8); s.rect(x, b - h, 2, h, c * .55, em, .6); s.rect(x + w - 4, b - h, 3, h, c * .6, em, .6)
                    if k == "bottle": s.rect(x, b - h, w, h * .30, (110, 106, 100), .15, .2); s.rect(x + w * .3, b - h, w * .4, h * .32, c * .8, em, .7); s.rect(x + w * .25, b - h - 2, w * .5, 6, c2, em)
                    s.rect(x + 3, b - h * .62, w - 7, h * .34, c2 if k != "bottle" else (244, 240, 228), em, .85); s.rect(x + 5, b - h * .50, max(1, w - 11), 3, c * .5, em * .6)
                    if k in ("can", "cup"): s.rect(x, b - h, w - 1, 3, (206, 208, 210), em)
                x += w
            x += int(g.integers(2, 7))
        s.rect(0, y1, W, 17, edge, .25, 1.0)
        for x in range(12, W, 58): s.rect(x + g.integers(0, 12), y1 + 3, 30, 11, (244, 244, 236) if g.random() > .35 else (250, 214, 60), .6)
    for x in range(0, W, 256): s.rect(x, 0, 5, H, (226, 224, 218), .3)


def tex_interior():
    s = Sheet(IREG); g = np.random.default_rng(2800); rows = SHEETS["SW_Interior"][1]; met = np.zeros((N, N))
    for k, (h, hm, wm, _) in IBANDS.items():
        r = slice(*rows[k]); fine, mid = noise(h, N, hm, wm, .3, 6, seed=41 + h), noise(h, N, hm, wm, 1.3, .2, seed=42 + h); y, x = np.mgrid[0:h, 0:N]
        if k == "FLOOR": a = np.array([.66, .62, .55]) * (.86 + .22 * mid + .08 * fine)[..., None]; a[((x // 256) + (y // 128)) % 4 == 0] *= np.array([.84, .80, .76]); a[(x % 128 < 2) | (y % 128 < 2)] *= .80; e, ro = .24, .20
        elif k == "CEIL": a = np.array([.80, .79, .75]) * (.9 + .12 * mid)[..., None]; a[(y % 64 < 3) | (x % 102 < 2)] *= .62; e, ro = .30, .9                                # lay-in ceiling grid
        elif k == "GREY": a = np.array([.30, .29, .28]) * (.94 + .12 * mid)[..., None]; e, ro = .30, .7
        elif k == "PLASTER": a = np.array([.82, .77, .66]) * (.96 + .08 * mid)[..., None]; e, ro = .36, .85
        else: gr = noise(h, N, hm * 14, wm * .6, 1.0, .5, seed=44); a = np.array([.66, .45, .26]) * (.76 + .45 * gr)[..., None]; a[(x % 683) < 3] *= .5; e, ro = .32, .5
        s.a[r] = a; s.e[r] = a * e; s.r[r] = ro; s.h[r] = .5 + .2 * (fine - .5)
    s.use("CANS"); shelves(s, g, 4, ("can", "can", "cup", "box", "bag")); s.use("DRINKS"); shelves(s, g, 4, ("bottle", "bottle", "box", "bag"))
    s.use("FREEZER", (22, 24, 28)); W, H = s.w, s.ht     # glass doors, cold white light inside
    for i in range(8):
        x0 = i * 128; s.rect(x0 + 6, 20, 116, H - 50, (206, 224, 232), .75)
        for r in range(5):
            b = 74 + r * 52; x = x0 + 10
            while x < x0 + 112: w = int(g.integers(16, 28)); h = int(g.integers(26, 42)); s.rect(x, b - h, min(w, x0 + 118 - x), h, LABELS[int(g.integers(len(LABELS)))], .7); s.rect(x + 3, b - h * .6, max(2, min(w, x0 + 118 - x) - 6), h * .3, (246, 246, 242), .7); x += w + 2
            s.rect(x0 + 6, b, 116, 5, (236, 240, 242), .8)
        s.rect(x0, 0, 7, H, (18, 18, 20)); s.rect(x0 + 112, 120, 6, 90, (40, 40, 44)); s.line(x0 + 20, 40, x0 + 60, H - 60, 5, (240, 248, 252), .8)
    s.rect(0, H - 30, W, 30, (24, 24, 26)); s.rect(0, 0, W, 14, (24, 24, 26))
    s.use("DELI", (20, 22, 24)); W, H = s.w, s.ht         # service case: trays of salads, sliced meat, fish on ice
    for r in range(4):
        y = 30 + r * 66; s.rect(0, y - 12, W, 8, (250, 252, 246), 1.0); s.rect(0, y - 4, W, 46, (222, 230, 232), .45)
        for i in range(16): x = 32 + i * 64 + g.uniform(-3, 3); c = [(196, 60, 46), (226, 170, 90), (110, 150, 60), (236, 226, 200), (222, 120, 100), (150, 96, 54)][int(g.integers(6))]; s.rect(x - 27, y + 6, 54, 28, (250, 250, 248), .6); [s.ball(x + g.uniform(-17, 17), y + 20 + g.uniform(-7, 7), 9, 6, np.array(c) * g.uniform(.85, 1.1), .7, .2, .6) for _ in range(6)]
        s.rect(0, y + 40, W, 12, (30, 30, 32), .1); [s.rect(x, y + 42, 26, 8, (244, 244, 236), .6) for x in range(20, W, 64)]
    s.rect(0, H - 34, W, 34, (150, 40, 36), .25)
    s.use("BAKERY", (250, 236, 208), .55); W, H = s.w, s.ht
    for r in range(3):
        y = 70 * (r + 1); s.rect(0, y - 68, W, 6, (255, 240, 204), 1.0)
        for i in range(17): x = 24 + i * 45; c = [(196, 120, 50), (226, 168, 84), (150, 84, 38), (240, 214, 160), (206, 90, 80), (110, 60, 34)][(i // 3 + r * 2) % 6]; s.ball(x, y - 18, 20, 13 + 5 * (i // 3 % 2), c, .7, .3, .5); s.line(x - 8, y - 25, x + 6, y - 16, 2, np.array(c) * 1.15, .6)
        s.rect(0, y - 4, W, 9, (126, 80, 46), .3); [s.rect(x, y - 3, 30, 7, (250, 250, 244), .6) for x in range(30, W, 135)]
    s.use("RX"); shelves(s, g, 5, ("pill", "pill", "box", "pill"), .6, (232, 236, 238), (28, 92, 150)); s.rect(330, 60, 150, 164, (214, 220, 224), .5); s.ball(404, 96, 17, 20, (206, 156, 124), .5, 0, .7); s.rect(376, 116, 58, 108, (248, 248, 250), .6); s.rect(398, 116, 12, 40, (90, 130, 170), .5)           # a pharmacist at the gap in the shelves
    s.use("ESPRESSO", (74, 52, 38), .25); W, H = s.w, s.ht; s.rect(0, 0, W, 12, (255, 232, 190), .9); s.rect(14, 22, 484, 66, (22, 44, 36), .3); [s.rect(26 + 122 * i, 32 + 11 * r, 100 - 18 * ((i + r) % 3), 5, (236, 232, 216), .7) for i in range(4) for r in range(5)]; s.rect(0, 150, W, 74, (116, 78, 50), .25); s.rect(0, 144, W, 8, (210, 200, 184), .5); s.rect(70, 100, 130, 46, (176, 180, 184), .5); s.rect(84, 110, 102, 14, (40, 42, 44), .2); s.rect(236, 104, 44, 42, (40, 42, 46), .25); s.rect(300, 96, 26, 50, (150, 40, 36), .4); [s.rect(350 + 22 * i, 118, 17, 28, W3, .6) for i, W3 in enumerate([(246, 246, 242), (0, 98, 65), (246, 246, 242), (196, 150, 90), (246, 246, 242), (0, 98, 65)])]
    s.use("GARAGE", (96, 96, 92), .28); W, H = s.w, s.ht; yy, xx = np.mgrid[0:H, 0:W] + .5; cx, cy = W * .5, H * .42       # one-point view down the parking deck
    fl = yy > cy; s.A[:] = np.where(fl[..., None], np.array([.40, .39, .37]) * (.55 + .5 * np.clip((yy - cy) / (H - cy), 0, 1))[..., None], np.array([.46, .45, .42]) * (.5 + .5 * np.clip((cy - yy) / cy, 0, 1))[..., None]); s.M[:] = s.A * .55
    for k in range(7):
        t = .78 ** k; [s.rect(cx + sg * W * .44 * t - 11 * t, cy - cy * t, 22 * t, cy * t + (H - cy) * t * .82, np.array((226, 222, 210)) * (.5 + .5 * t), .55) for sg in (-1, 1)]; [s.rect(cx + sg * W * .44 * t - 12 * t, cy + (H - cy) * t * .36, 24 * t, (H - cy) * t * .46, np.array((244, 190, 32)) * (.5 + .5 * t), .5) for sg in (-1, 1)]; s.rect(cx - W * .15 * t, cy - cy * .93 * t, W * .30 * t, max(2, 9 * t), (255, 250, 232), 1.0)
    for k, c in enumerate(((150, 30, 34), (190, 194, 198), (40, 66, 110), (60, 64, 66), (220, 220, 216), (36, 84, 64))):
        t = .80 ** (k // 2 * 1.7 + .4); sg = -1 if k % 2 else 1; x, y = cx + sg * W * .30 * t, cy + (H - cy) * .62 * t; w = W * .15 * t; s.rect(x - w / 2, y - w * .36, w, w * .36, c, .35); s.rect(x - w * .38, y - w * .62, w * .76, w * .30, np.array(c) * .8, .3); s.rect(x - w * .33, y - w * .58, w * .66, w * .22, (36, 44, 52), .3); [s.rect(x + q * w * .36 - w * .07, y - w * .26, w * .14, w * .08, (236, 40, 36), .8) for q in (-1, 1)]; [s.rect(x + q * w * .34 - w * .07, y - w * .04, w * .14, w * .12, (14, 14, 16)) for q in (-1, 1)]
    s.line(cx, H, cx, cy, 4, (240, 214, 90), .5)
    s.use("LIFT", (206, 196, 176), .36); s.rect(28, 30, 200, 258, (70, 72, 76), .2); s.rect(40, 42, 87, 246, (196, 200, 204), .42); s.rect(129, 42, 87, 246, (188, 192, 196), .40); s.rect(127, 42, 2, 246, (40, 42, 44)); s.rect(96, 8, 64, 18, (20, 20, 22)); s.paint(s.text("hum", "1", 120, 10, 14, 14), (255, 90, 50), 1.0); s.rect(236, 150, 12, 30, (150, 154, 158), .4); s.paint(s.disc(242, 160, 4), (255, 220, 150), 1.0)
    cols = [((232, 124, 24), 15), ((196, 30, 34), 14), ((120, 176, 48), 14), ((240, 206, 62), 13), ((206, 214, 150), 20), ((40, 124, 46), 17), ((196, 130, 70), 16), ((108, 44, 110), 12)]     # oranges, apples, limes, lemons, lettuce, greens, pears, plums
    for i, (c, r) in enumerate(cols):
        s.use(f"PROD{i}", np.array(c) * .30, .2); W, H = s.w, s.ht
        for row in range(int(H / (r * 1.25)) + 2):
            for q in range(int(W / (r * 1.8)) + 2): x, y = (q + .5 * (row % 2)) * r * 1.8 + g.uniform(-2, 2), row * r * 1.25 + g.uniform(-2, 2); s.ball(x, y, r * g.uniform(.95, 1.1), r * (1.3 if i in (4, 6) else 1), np.array(c) * g.uniform(.82, 1.12), .55, .30 if i not in (4, 5) else .05)
        if i in (4, 5): [s.line(x := g.uniform(0, W), y := g.uniform(0, H), x + g.uniform(-16, 16), y + g.uniform(-16, 16), 3, np.array(c) * g.uniform(.6, 1.3), .45) for _ in range(140)]
        for x in (W // 3, 2 * W // 3): s.rect(x - 15, 4, 30, 20, (248, 246, 232), .6)
    for i, c in enumerate(((206, 60, 110), (240, 190, 50), (236, 232, 222), (120, 70, 150))):
        s.use(f"FLOWER{i}", (46, 84, 40), .04); W, H = s.w, s.ht
        for _ in range(420): s.ball(g.uniform(0, W), g.uniform(0, H), 9, 6, np.array((62, 104, 50)) * g.uniform(.6, 1.3), .04, .05, .5)
        for _ in range(170): x, y = g.uniform(0, W), g.uniform(0, H); k = g.uniform(.7, 1.15); s.ball(x, y, 9, 9, np.array(c) * k, .12, .1, .5); s.ball(x, y, 3, 3, np.array((236, 190, 70)) * k, .12, 0)
    s.use("CHECKOUT", (176, 166, 148), .25); s.rect(0, 0, 512, 20, (30, 30, 32), .1); s.rect(0, 20, 512, 9, (214, 24, 38), .6); s.rect(20, 50, 220, 92, (246, 244, 238), .40); emblem(s, 34, 58, 76, 76, .6); s.paint(s.text("hum", "SAFEWAY", 118, 80, 112, 32), (30, 28, 28), .2); [s.rect(270 + 30 * i, 44 + 50 * r, 27, 44, LABELS[(i * 3 + r) % len(LABELS)], .5) for i in range(8) for r in range(2)]
    s.use("WATER", (120, 180, 214), .05); [(s.ball(8 + 16 * i, 20 + 40 * r, 8, 20, (150, 206, 236), .08, .5, .6), s.rect(3 + 16 * i, 14 + 40 * r, 11, 12, (40, 96, 180), .06), s.rect(4 + 16 * i, 40 * r, 8, 5, (246, 248, 250), .08)) for i in range(32) for r in range(4)]
    s.use("WINE"); shelves(s, g, 2, ("bottle",), .5, (120, 84, 54), (92, 60, 38)); s.use("MAGS"); shelves(s, g, 2, ("mag", "mag", "box"), .55)
    return np.clip(s.a, .004, 1), normal_from(s.h, 1.6), np.dstack([np.ones((N, N)), s.r, met]), np.clip(s.e, 0, 1)


# ------------------------------------------------------------------------------------------------ brick, trim and ground sheets
def ramp(t, *cols):
    """Blend through sRGB byte colours with t in 0..1."""
    C = np.array(cols, float) / 255; t = np.clip(t, 0, 1) * (len(C) - 1); i = np.minimum(t.astype(int), len(C) - 2); f = (t - i)[..., None]; return C[i] * (1 - f) + C[i + 1] * f


BRICK_TONES = ((70, 38, 32), (96, 48, 38), (116, 58, 44), (134, 70, 52), (150, 86, 64))


def tex_brick():
    """42 courses of dark red-brown modular brick, 16 to the row, with grey-tan joints."""
    g = np.random.default_rng(2011); R, C = 42, 16; y, x = np.mgrid[0:N, 0:N] + .5; r = (y / N * R).astype(int); xs = (x / N * C + (r % 2) * .5) % C; c = xs.astype(int); fx, fy = xs - c, y / N * R - r
    ex, ey = np.minimum(fx, 1 - fx) * N / C, np.minimum(fy, 1 - fy) * N / R; e = np.minimum(ex, ey) - 3.0; j = np.clip(1 - e, 0, 1); r1, r2 = g.random((R, C))[r, c], g.random((R, C))[r, c]
    fine, mid, drag = noise(N, N, 3.2, 3.2, .3, 30, seed=1), noise(N, N, 3.2, 3.2, 1.2, .3, seed=2), noise(N, N, 3.2 * 6, 3.2, .6, 6, seed=3)
    a = ramp(.10 + .72 * r1 + .40 * (mid - .5), *BRICK_TONES) * (.82 + .22 * fine + .14 * drag)[..., None]; a[r2 > .94] *= np.array([.66, .64, .66]); a[r2 < .04] *= 1.14
    a = a * (1 - j[..., None]) + np.array([.43, .385, .33]) * (.82 + .30 * fine)[..., None] * j[..., None]; a *= (.95 + .10 * mid)[..., None]
    h = np.clip(e / 4, 0, 1) * (.72 + .12 * r2) + .16 * drag + .10 * fine; return a, h, .80 + .12 * j + .06 * (fine - .5), np.zeros((N, N))


def trim_band(k, h, hm, wm):
    """albedo, height, roughness, metal for one trim band."""
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 100 + 17 * s + len(k) * 7 + ord(k[0])); fine, mid = n(.3, 20, s=1), n(1.2, .4, s=2); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N))
    if k == "STUCCO": a = one * (.94 + .05 * mid + .10 * (fine - .5)) * (1 - .05 * np.clip((n(1.4, .2, 3, 5) - .55) * 4, 0, 1)); return np.dstack([a] * 3), .6 * fine + .3 * mid, .90 * one, 0
    if k == "SEAM": p = np.abs(x % 64 - 32) < 2; a = one * (.88 + .12 * mid) * (.90 + .10 * (1 - y / h)); a = np.where(p, a * .82, a); return np.dstack([a] * 3), p * .8 + .05 * fine, .44 + .14 * mid, .30
    if k == "STEEL": a = one * (.90 + .14 * (mid - .3)); return np.dstack([a] * 3), .5 + .1 * fine, .46 + .16 * mid, .25
    if k == "METAL": a = one * (.90 + .12 * mid); return np.dstack([a] * 3), .5 * one, .32 + .18 * mid, .70
    if k == "PAINT": a = .92 + .08 * mid + .04 * (fine - .5); return np.dstack([a] * 3), .5 + .1 * fine, .48 + .12 * mid, 0
    if k == "CAST": jt = np.clip(1.5 - np.abs(x % 384 - 192), 0, 1); a = one * (.88 + .10 * mid + .14 * (fine - .5)) * (1 - .35 * jt) * (1 - .10 * (y > h * .86)); return np.dstack([a, a * .99, a * .97]), .5 * fine - .6 * jt, .86 * one, 0
    if k == "WOOD": gr = noise(h, N, hm * 14, wm * .6, 1.0, .5, seed=61); pl = (x % 341 < 3); a = (.70 + .5 * gr) * np.where(pl, .6, 1); return np.dstack([a, a * .97, a * .93]), gr, .78 * one, 0
    if k == "LOUVER": p = (y / h * 6) % 1; a = (.55 + .45 * p) * (.94 + .1 * mid); return np.dstack([a] * 3), p, .5 * one, .4
    if k == "CMU": cw, ch = N / 19, h / 6; rw = (y // ch).astype(int); xs = x + .5 * cw * (rw % 2); ex, ey = np.minimum(xs % cw, cw - xs % cw), np.minimum(y % ch, ch - y % ch); j = np.clip(2.5 - np.minimum(ex, ey), 0, 1); a = (.78 + .22 * (fine - .5) + .14 * (mid - .5)) * (1 - .3 * j); return np.dstack([a, a * .98, a * .95]), .7 * fine * (1 - j) - .5 * j, .95 * one, 0
    a = (.60 + .10 * mid + .12 * (fine - .5)) * (1 - .22 * np.clip(y / h * 2 - 1.1, 0, 1)); return np.dstack([a, a * .985, a * .95]), .5 * fine + .3 * mid, .92 * one, 0      # PLINTH


def ground_band(k, h, hm, wm):
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 300 + 13 * s + ord(k[0])); fine, mid = n(.25, 30, s=1), n(1.3, .3, s=2); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N))
    if k == "CONC":                                     # 1.5 m flags with tooled joints, gum and stains
        g = np.maximum(np.clip(1 - (np.minimum(x % 512, 512 - x % 512) - 2) / 2, 0, 1), np.clip(1 - (np.minimum(y % (h / 2), h / 2 - y % (h / 2)) - 1.5) / 1.5, 0, 1)); a = .62 + .10 * (mid - .5) + .14 * (fine - .5); a = np.where(n(.0, 6, 13, 3) > .96, a * .8, a) * (1 - .45 * g); return np.dstack([a, a * .985, a * .95]), .4 * fine + .3 * mid - .9 * g, .90 - .06 * mid, 0
    if k == "ROOF":                                     # white single-ply membrane: welded laps, ponding marks, soot
        d = np.clip((n(1.3, .15, 4, 3) - .55) * 3.0, 0, 1); lap = np.clip(1 - np.abs(x % 409.6 - 204) / 2.5, 0, 1); streak = np.clip((noise(h, N, hm * .4, wm * 4, 1.2, .4, 8, 77) - .68) * 4, 0, 1); a = .84 - .07 * d * (.6 + .6 * fine) - .10 * lap - .06 * streak + .04 * (fine - .5); return np.dstack([a * .99, a, a * .99]), .2 * fine + .5 * lap - .2 * d, .62 + .25 * d, 0
    if k == "TILE":                                     # two-piece clay tile: rolls every .32 m, courses every .40 m
        g = np.random.default_rng(7); px, py = N / 20, h / 4; c, r = (x / px).astype(int), (y / py).astype(int); u, v = (x / px) % 1, (y / py) % 1; roll = np.sin(math.pi * u) ** .8; t = g.random((4, 20))[r % 4, c % 20]; a = ramp(.15 + .7 * t + .35 * (mid - .5), (118, 62, 48), (144, 78, 58), (162, 94, 70), (180, 116, 90)) * ((.50 + .50 * roll) * (.72 + .28 * np.clip((1 - v) * 7, 0, 1)) * (.90 + .2 * fine))[..., None]; return a, roll * .8 + .5 * v, .84 * one, 0
    if k == "SOLAR":                                    # eight framed mono modules with cell lines and busbars
        u, v = x % 256, y; fr = (np.minimum(u, 256 - u) < 5) | (np.minimum(v, h - v) < 6); cu, cv = (u - 5) % 41, (v - 6) % 40.7; cell = (cu < 1.6) | (cv < 1.6); bus = np.abs(cu % 13.6 - 6.8) < .6; a = np.array([.085, .100, .150]) * (1 + .5 * (mid - .5))[..., None]; a[bus] = (.20, .22, .27); a[cell] = (.26, .28, .33); a[fr] = (.62, .64, .66); return a, .4 * one + .4 * fr, np.where(fr, .4, .16), np.where(fr, .6, 0)
    a = .30 + .10 * (mid - .5) + .22 * (fine - .5); return np.dstack([a, a * .99, a * .97]), .8 * fine, .94 * one, 0                                                           # ASPH


def sheet(mat, fn, ks):
    al, nr, om = np.zeros((N, N, 3)), np.zeros((N, N, 3)), np.ones((N, N, 3)); bands, rows = SHEETS[mat]
    for k, (h, hm, wm, _) in bands.items():
        r = slice(*rows[k]); t = fn(k, h, hm, wm); al[r] = np.clip(t[0], .004, 1); nr[r] = normal_from(t[1], ks.get(k, 1.6)); om[r, :, 0] = np.clip(.72 + .5 * blur(t[1], 2), .6, 1); om[r, :, 1] = np.clip(t[2], .05, 1); om[r, :, 2] = t[3]
    return al, nr, om


def textures():
    """Material -> (albedo, normal, ORM[, emission]), every sheet 2048 x 2048."""
    a, h, r, m = tex_brick(); brick = (np.clip(a, .004, 1), normal_from(h, 2.8), np.dstack([np.clip(.68 + .42 * blur(h, 2), .6, 1), np.clip(r, .05, 1), m]))
    return {"SW_Brick": brick, "SW_TrimMetal": sheet("SW_TrimMetal", trim_band, {"PAINT": .4, "STEEL": .5, "METAL": .4, "SEAM": 2.2, "LOUVER": 3.0}), "SW_RoofGround": sheet("SW_RoofGround", ground_band, {"TILE": 4.0}), "SW_Interior": tex_interior(), "SW_Signage": tex_signage()}


# ------------------------------------------------------------------------------------------------ Blender: materials, objects, export
def load_img(tmp, name, a, data):
    """Write the PNG to disk, load it, reload it from disk, then pack: generated buffers can embed black in 5.3."""
    p = tmp / f"{name}.png"; write_png(p, a); im = bpy.data.images.load(str(p)); im.name = name; im.colorspace_settings.name = "Non-Color" if data else "sRGB"; im.reload(); im.pack(); return im


GLASS = {"SW_GlassClear": ((.050, .060, .062), .26, .05), "SW_GlassTint": ((.030, .036, .042), .72, .06)}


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
        if len(t) > 3: L(node(load_img(tmp, name + "_emission", t[3], False)), bs.inputs["Emission Color"]); bs.inputs["Emission Strength"].default_value = 1.8 if name == "SW_Signage" else .9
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
    root = bpy.data.objects.new("SafewayHawthorne_Markers", None); sc.objects.link(root)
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
OBJECTS = ("Safeway_Building", "Safeway_Roof", "Safeway_Signage", "Safeway_Interior", "Safeway_Site")


def check_geometry():
    """Everything that can be proved without Blender. Returns the triangle count."""
    tris, stats, mats = 0, {}, {}; lo, hi = np.full(3, 1e9), np.full(3, -1e9)
    for m, regs in (("SW_Interior", IREG), ("SW_Signage", SREG)):                                   # pictures must not overlap each other
        seen = np.zeros((N // 16, N // 16), int)
        for n, (x, y, w, h) in regs.items(): assert x + w <= N and y + h <= (N if m == "SW_Interior" else SW_Y), n; seen[y // 16:(y + h) // 16, x // 16:(x + w) // 16] += 1
        assert seen.max() == 1, f"{m} pictures overlap"
    for (o, m), b in BUCKETS.items():
        v = np.array(b.v); assert np.isfinite(v).all() and np.isfinite(np.array(b.uv)).all(), (o, m); assert len(b.v) == len(b.uv) == len(b.c) and len(b.f) == len(b.s), (o, m)
        t = sum(len(f) - 2 for f in b.f); tris += t; stats[o] = stats.get(o, 0) + t; mats[m] = mats.get(m, 0) + t; lo, hi = np.minimum(lo, v.min(0)), np.maximum(hi, v.max(0)); assert min(np.linalg.norm(normal([v[i] for i in f])) for f in b.f) > 1e-7, (o, m, "degenerate face")
        if m != "SW_Brick": vv = np.array(b.uv)[:, 1]; assert vv.min() >= 0 and vv.max() <= 1, (o, m, "v leaves the sheet")
    print(f"footprint X {XW:.2f} .. {XE:.2f}, Z {ZN:.2f} .. {ZS:.2f}; grade {DEM_MIN:.2f}, skirt {Y_SKIRT:.2f}, floor {F:.2f}, coping {Y_TOP:.2f}, tower {Y_APEX:.2f}"); print("triangles", stats, "total", tris); print("by material", mats)
    kinds = {k: sum(m[0].startswith(k) for m in MARK) for k in ("BOX_", "FLOOR_", "BOLLARD_", "PROP_", "CORRAL_")}; print("markers", len(MARK), kinds); print("bounds", lo.round(3), hi.round(3))
    assert set(stats) == set(OBJECTS) and set(mats) == set(MATS); check_bounds(lo, hi); assert MIN_TRIS <= tris <= MAX_TRIS, f"{tris} triangles"; assert kinds["BOX_"] >= 30 and kinds["FLOOR_"] >= 20 and kinds["BOLLARD_"] >= 8 and kinds["CORRAL_"] >= 2; check_markers(); return tris


def check_bounds(lo, hi):
    """Walls stay on the survey; only cornices, the terrace, canopies, the public walk and the ramp may reach past it."""
    for got, a, b, what in ((lo[0], min(XW - 1.15, PAT_W - .2), XW - .05, "west"), (hi[0], RAMP_X[1], RAMP_X[1] + .6, "east"), (lo[2], min(ZN - 2.5, -153.6), ZN - 1.5, "north"), (hi[2], ZS, ZS + .6, "south"), (lo[1], Y_SKIRT - .01, Y_SKIRT + .01, "foundation"), (hi[1], Y_APEX, Y_APEX + .5, "top")): assert a - .01 <= got <= b + .01, f"{what}: {got:.3f} outside {a:.3f} .. {b:.3f}"
    assert max(dem(x, z) for x in np.arange(xw + .5, xe - .5, 1.5) for z in np.arange(zn + 4.5, ZN + DEPTH, 1.5)) < F, "terrain breaks through the store floor"


def check_markers():
    """Every collider is a right-handed, unsheared box with real size, and both ways in are level and clear."""
    for n, p, R, s in MARK: assert np.allclose(R.T @ R, np.eye(3), atol=1e-6) and np.linalg.det(R) > .999 and min(s) > .01, n
    def ground(x, z):
        """Highest walkable surface below head height at a plan point."""
        best = -1e9
        for n, p, R, s in MARK:
            if n.startswith("FLOOR"): up = R[:, 1]; q = V(x, F + .8, z); y = q[1] - ((q - np.array(p)) @ up - s[1] / 2) / up[1]; l = np.abs(R.T @ (V(x, y, z) - np.array(p))) - np.array(s) / 2; best = max(best, y) if y < F + .5 and max(l) < 1e-3 else best
        return best
    for name, d in (("east", DOOR_E), ("west", DOOR_W)):
        x = XE - (d[0] + d[1]) / 2 + .15; last = None
        for z in np.linspace(ZN - 1.40, ZN + 8.0, 64):  # a walker 1.7 m tall going south from the Hawthorne sidewalk
            y = ground(x, z); want = apron_y(XE - x, z) if z < ZN + RECESS else F; assert abs(y - want) < .07, f"{name} entrance: collider {y - want:+.3f} m off the paving at depth {z - ZN:.2f}"
            assert last is None or abs(y - last) < .09, f"{name} entrance: step of {y - last:.3f} m at depth {z - ZN:.2f}"; last = y
            for n, p, R, s in MARK:
                if n.startswith(("BOX_", "PROP_", "CORRAL_")): l = np.abs(R.T @ (V(x, y + 1.0, z) - np.array(p))) - np.array(s) / 2; assert not (l[0] < .25 and l[1] < .6 and l[2] < .25), f"{n} blocks the {name} entrance at depth {z - ZN:.1f}"
    for x, zs in (((RAMP_X[0] + RAMP_X[1]) / 2, np.linspace(RAMP_Z[1] - 1, RAMP_Z[0] + 3.5, 20)),):                                                                     # an SUV 2.0 m wide down the ramp
        for z in zs:
            for n, p, R, s in MARK:
                if n.startswith(("BOX_", "PROP_")): l = np.abs(R.T @ (V(x, dem(x, z) + 1.15, z) - np.array(p))) - np.array(s) / 2; assert not (l[0] < 1.0 and l[1] < .9 and l[2] < .3), f"{n} blocks the ramp at z {z:.1f}"


def verify_glb(path):
    data = path.read_bytes(); n = struct.unpack_from("<I", data, 12)[0]; g = json.loads(data[20:20 + n]); blob = data[28 + n:]; tris, lo, hi = 0, np.full(3, 1e9), np.full(3, -1e9); names = {q["name"]: q for q in g["nodes"]}
    for q in (*OBJECTS, "SafewayHawthorne_Markers"): assert q in names, f"missing node {q}"
    for q in OBJECTS: assert not any(k in names[q] for k in ("translation", "rotation", "scale", "matrix")), f"{q} is not at the origin"
    kids = [g["nodes"][i]["name"] for i in names["SafewayHawthorne_Markers"]["children"]]; assert len(kids) == len(MARK) and all(sum(k.startswith(p) for k in kids) for p in ("BOX_", "FLOOR_", "BOLLARD_", "PROP_", "CORRAL_"))
    for m in g["meshes"]:
        for p in m["primitives"]:
            a = g["accessors"][p["attributes"]["POSITION"]]; tris += g["accessors"][p["indices"]]["count"] // 3; lo, hi = np.minimum(lo, a["min"]), np.maximum(hi, a["max"]); mat = g["materials"][p["material"]]["name"]; assert "TEXCOORD_0" in p["attributes"] and ("COLOR_0" in p["attributes"] or mat in GLASS), mat
    check_bounds(lo, hi); assert MIN_TRIS <= tris <= MAX_TRIS, tris; mats = {m["name"]: m for m in g["materials"]}; assert set(mats) == set(MATS), sorted(mats)
    for k, (_, al, _) in GLASS.items(): assert mats[k]["alphaMode"] == "BLEND" and abs(mats[k]["pbrMetallicRoughness"]["baseColorFactor"][3] - al) < .01
    for k, m in mats.items():
        if k not in GLASS: assert "baseColorTexture" in m["pbrMetallicRoughness"] and "metallicRoughnessTexture" in m["pbrMetallicRoughness"] and "normalTexture" in m and "occlusionTexture" in m, f"{k} lost a map"
    for k in ("SW_Interior", "SW_Signage"): assert "emissiveTexture" in mats[k], k
    assert len(g["images"]) == 17, len(g["images"]); tmp = Path(tempfile.mkdtemp(prefix="safeway_verify_"))
    try:
        for i, im in enumerate(g["images"]):
            bv = g["bufferViews"][im["bufferView"]]; raw = blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]; assert raw[:8] == b"\x89PNG\r\n\x1a\n", im.get("name"); p = tmp / f"{i}.png"; p.write_bytes(raw); q = bpy.data.images.load(str(p)); q.colorspace_settings.name = "Non-Color"; a = np.empty(len(q.pixels), np.float32); q.pixels.foreach_get(a); a = a.reshape(-1, q.channels)[:, :3]
            print(f"  PNG {im.get('name', i):<26} {q.size[0]}x{q.size[1]}  max {a.max() * 255:.0f}  mean {a.mean() * 255:.0f}  {len(raw) / 1e6:.2f} MB"); assert tuple(q.size) == (N, N) and a.max() > .5 and a.std() > .005, f"{im.get('name')} is black, flat or the wrong size"; bpy.data.images.remove(q)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    print(f"RESULT {path.name}: {tris} tris, {len(mats)} materials, {len(g['images'])} PNGs, {len(kids)} markers, {len(data) / 1e6:.1f} MB, bounds {lo.round(2)} .. {hi.round(2)}")


# ------------------------------------------------------------------------------------------------ inspection sheet
VIEWS = [("hawthorne_ne", (XE + 17.0, F + 2.6, ZN - 21.0), (XE - 13.0, F + 4.4, ZN + 2.0), 27, 1.0), ("nw_corner_terrace", (XW - 8.5, F + 1.6, ZN - 15.5), (XW + 11.5, F + 4.6, ZN + 1.5), 24, 1.0),      # name, eye, target, lens, daylight
         ("rear_ramp_and_roof", (XE + 34.0, F + 27.0, ZS + 30.0), (XE - 30.0, F + 1.0, ZN + 32.0), 30, 1.0), ("dusk_east_entrance", (XE - 15.0, F + 1.75, ZN - 9.5), (XE - 19.5, F + 3.2, ZN + 3.0), 21, .10)]


def studio_ground():
    """Street and sidewalk for the render only: rows of (x, y, z) quads draped on the DEM, with the kerbs where the game has them."""
    out = []; cut = lambda a, b, n: np.linspace(a, b, n + 1)
    for name, xs, zs, lift in (("Street", cut(-1275, -1085, 38), cut(-190, -35, 31), .05), ("Sidewalk", cut(-1230.9, -1135.6, 18), cut(-153.5, ZN - 1.0, 2), WALK - .01), ("Sidewalk", cut(-1230.9, XW - .1, 1), cut(ZN - 1.0, -105, 9), WALK - .01)):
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
    bpy.ops.wm.read_factory_settings(use_empty=True); build(); tmp = Path(tempfile.mkdtemp(prefix="safeway_tex_"))
    try:
        to_objects(make_materials(tmp, textures())); OUT.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", export_yup=True, export_apply=False, export_image_format="AUTO", export_tangents=True, export_vertex_color="ACTIVE", export_all_vertex_colors=False, export_animations=False, export_cameras=False, export_lights=False)
        patch_glb(OUT); verify_glb(OUT)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    if RENDER: render_sheet(RENDER)


if __name__ == "__main__":
    main()
