#!/usr/bin/env python3
"""
V16  SE HAWTHORNE 43RD-44TH NEIGHBORHOOD COFFEE & RETAIL BLOCK HERO  (4300-4351 SE Hawthorne Blvd)
--------------------------------------------------------------------------------------------------
Blender --background --python scripts/build_v16_hero_haw_common_grounds_43rd.py [-- --render /tmp/v16_hero_haw_common_grounds_sheet] [--out x.glb]
python3 scripts/build_v16_hero_haw_common_grounds_43rd.py --dry-run [--textures DIR] [--preview DIR]     geometry, budget, bounds, texture checks; no Blender

  4307  1S2E06BC-18800-B1  Hawthorne Auto Clinic, NE corner of 43rd        4343  1S2E06BC-18300-B1  Steely's (Gigantic Brewing, Hawthorne Fish House before it)
  4321  1S2E06BC-18500-B1  Common Grounds Coffeehouse                      4351  1S2E06BC-18200-B1  glass-block brick clinic, NW corner of 44th
  4325  1S2E06BC-18400-B1  the orange cottage court, 4325-4337             4300  1S2E06CB-9800-B1   Barberworks, Hawthorne Cannabis, Taborly Wines (4316)

Sources (looked at, not invented):
  data/buildings.geojson            six surveyed footprints, projected with the repo's LocalProjection constants
  godot_sim/data/sim_runtime.json   the DEM every foundation, apron and prop stands on;  data/pbot_curbs.geojson  the kerb lines
  data/street_level_refs/           18800 (43rd Ave side, 2024-09), 18500, 18400, 18300, 18200 (2025-04), 9800 (43rd Ave side, 2024-09)
  PortlandMaps 2023 + winter 2024   roofs: solar rows, skylights, cross gables, plant, patio tables, awning outlines
  4351 SE Hawthorne sale flyer 2021 (commercialblack.com)   the 4351 front head on, its north wall and waiting room; drone views of all six roofs,
                                    the 4307 mural, the aqua flank of 4321, the 4300 front with its piers, doors, long awning and orange sign
  hawthorneauto.com                 the 4307 Hawthorne front: awning with logo and number, red door and windows, tile diamond; garage, mural, office
  newschoolbeer.com, brewpublic.com (Nov 2022)   the 4343 front: blue split-face block, narrow windows, blade sign, gate, patio, interior

Where the brief and the evidence disagree, the evidence wins:
  z grows southward here, so the five "south side" lots are on the NORTH side of Hawthorne and face south, and 4300-4316 is on the south side, facing north.
  18400 is a cedar-orange cottage court, not a storefront. Photo 18300 was taken from 44th Ave and shows the flank of 18200; 4343 itself is blue block.
Interpretation, because no picture shows them: the artwork on the Steely's blade, the western half of the 4307 front, the 4351 front being painted
green like its flank, the tenant lettering on 4300-4316 apart from BARBERWORKS, the flanks hidden by planting, and interior positions.
The sidewalk bistro tables are there because the brief asks for them; the photographs show only the red benches and the concrete one.
The bus shelter, street trees, utility poles and parked cars are real, but the game places its own, so they are not modelled here.

Geometry is authored in Godot world metres (x east, y up, z south) and exported 1:1, so the GLB mounts at Vector3.ZERO.
Collider volumes travel as empties under HawCommonGrounds_Markers (BOX_, FLOOR_, PROP_ centred; POLE_ at the foot; scale = size).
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
    if _py and "HAWCOMMON_REEXEC" not in os.environ:
        os.execve(str(_py[-1]), [str(_py[-1]), *sys.argv], {**os.environ, "HAWCOMMON_REEXEC": "1"})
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
OUT = arg("--out", ROOT / "godot_sim" / "assets_v4" / "v16_hero_haw_common_grounds_43rd.glb").resolve()
RENDER = arg("--render")
LAT0, LON0 = 45.510639853548, -122.62234398286          # geo_utils.LocalProjection origin
MIN_TRIS, MAX_TRIS = 13500, 17000
N = 2048                                                # every texture is N x N
RNG = random.Random(4321)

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


_r = math.radians(LAT0); K_LAT = 111132.92 - 559.82 * math.cos(2 * _r) + 1.175 * math.cos(4 * _r); K_LON = 111412.84 * math.cos(_r) - 93.5 * math.cos(3 * _r)
project = lambda ring: [((c[0] - LON0) * K_LON, -(c[1] - LAT0) * K_LAT) for c in ring]                                        # geo_utils.LocalProjection


def surveyed(bldg, n, want):
    """Footprint corners of one building, checked against the surveyed extent."""
    P = project(next(f for f in _GJ["features"] if f["properties"]["BLDG_ID"] == bldg)["geometry"]["coordinates"][0][:-1])
    got = (min(p[0] for p in P), max(p[0] for p in P), min(p[1] for p in P), max(p[1] for p in P))
    assert len(P) == n and all(abs(a - b) < .15 for a, b in zip(got, want)), (bldg, "the survey polygon changed", len(P), got); return P


_GJ = json.loads((ROOT / "data/buildings.geojson").read_text())
RINGS = {"1S2E06BC-18800-B1": surveyed("1S2E06BC-18800-B1", 6, (317.6, 336.4, -196.2, -166.5)), "1S2E06BC-18500-B1": surveyed("1S2E06BC-18500-B1", 4, (346.1, 356.9, -197.4, -167.3)),
         "1S2E06BC-18400-B1": surveyed("1S2E06BC-18400-B1", 4, (358.9, 367.6, -201.2, -167.2)), "1S2E06BC-18300-B1": surveyed("1S2E06BC-18300-B1", 8, (375.0, 386.0, -195.7, -167.3)),
         "1S2E06BC-18200-B1": surveyed("1S2E06BC-18200-B1", 4, (388.3, 401.1, -191.9, -167.5)), "1S2E06CB-9800-B1": surveyed("1S2E06CB-9800-B1", 4, (331.2, 346.5, -145.5, -128.6))}
RING_A, RING_B, RING_C, RING_D, RING_E, RING_F = RINGS.values()
OTHERS = []                                             # neighbours within reach, for the shell_cut check
for _f in _GJ["features"]:
    for _p in ([_f["geometry"]["coordinates"]] if _f["geometry"]["type"] == "Polygon" else _f["geometry"]["coordinates"]):
        _q = project(_p[0])
        if 290 < _q[0][0] < 440 and -240 < _q[0][1] < -95: OTHERS.append((_f["properties"]["BLDG_ID"], _q))
del _GJ

WALK = .26                                              # pbot_sidewalks_v4 lies this far above the DEM
walk = lambda x, z: dem(x, z) + WALK
CURB_N, CURB_S = -164.0, -147.55                        # PBOT kerb lines on the two sides of Hawthorne


def dem_min(R):
    return min(dem(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t) for a, b in zip(R, R[1:] + R[:1]) for t in np.linspace(0, 1, 21))


DEM_MIN = min(dem_min(R) for R in RINGS.values()); Y_SKIRT = DEM_MIN - 1.25
FA, FB, FC, FD, FE = 51.35, 51.50, 51.62, 51.68, 51.80  # floors: just above the walk outside each door and above all terrain indoors
F1, F2, F3 = 51.28, 51.23, 51.17                        # 4316, 4308 and 4300 step down with the sidewalk
FF = F1
A_TOP, A_ROOF, B_TOP, B_ROOF, D_TOP, D_ROOF, E_TOP, E_ROOF, F_TOP, F_ROOF = FA + 4.75, FA + 4.42, FB + 4.10, FB + 3.84, FD + 3.95, FD + 3.62, FE + 3.80, FE + 3.52, FF + 3.78, FF + 3.55


def srgb(r, g, b, k=1.0):
    f = lambda c: ((c / 255.0) / 12.92 if c <= 10.31 else ((c / 255.0 + 0.055) / 1.055) ** 2.4) * k
    return (f(r), f(g), f(b), 1.0)


WHITE = (1.0, 1.0, 1.0, 1.0)
BLACK, STEEL, GREYST, GALV = srgb(30, 31, 34), srgb(50, 52, 56), srgb(98, 102, 104), srgb(176, 180, 184)
OFFWHITE, CREAM, COPING, CHAR, CHROME = srgb(238, 236, 231), srgb(240, 226, 196), srgb(58, 60, 66), srgb(72, 74, 78), srgb(222, 226, 230)
PEACH, CGREEN, OXBLOOD, CANVAS_G = srgb(234, 192, 156), srgb(50, 104, 84), srgb(132, 46, 44), srgb(14, 104, 82)                    # 4307: stucco, cornice, parapet band and frames, awning
MAUVE, BENCHRED, DOORRED, AQUA = srgb(146, 138, 146), srgb(196, 50, 54), srgb(156, 48, 40), srgb(190, 216, 212)                     # 4321: painted brick, benches, entry panel, flanks
CEDAR, TRIMW, ROOFC = srgb(226, 132, 66), srgb(240, 240, 236), srgb(196, 190, 190)                                                   # 4325: siding, trim, shingles
BLUE, TANROOF, CEDARFENCE, PICNIC = srgb(40, 92, 176), srgb(222, 190, 152), srgb(214, 164, 112), srgb(196, 92, 50)                   # 4343
DGREEN, DBAND, STONE = srgb(44, 82, 74), srgb(40, 42, 50), srgb(206, 184, 168)                                                       # 4351: painted brick, black band, entry slab
REDBRICK, AWNF, PALE = srgb(190, 108, 76), srgb(44, 70, 54), srgb(226, 228, 224)                                                     # 4300-4316
WAL, BRASS, TERRA, RATTAN, RED, TILEBLK = srgb(128, 84, 54), srgb(206, 164, 84), srgb(184, 104, 70), srgb(176, 128, 78), srgb(190, 30, 34), srgb(46, 48, 54)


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
BRICK_M = 3.2                                           # the brick sheet tiles every 3.2 m: 48 courses of 15 bricks, pale so that paint colours tint it
# Trim bands run the full width and repeat along u. name: (pixel rows, metres tall, metres wide, repeats upwards)
TBANDS = {"STUCCO": (384, 3.0, 16.0, True), "CMU": (384, 2.4, 12.8, True), "BLOCK": (320, 1.6, 12.8, True), "LAPW": (320, 1.8, 10.24, True), "FENCE": (224, 1.9, 17.4, False),
          "CANVAS": (64, 1.5, 16.0, False), "RIBBED": (64, 1.5, 16.0, False), "METAL": (64, .30, 8.0, False), "STEEL": (64, .30, 8.0, False), "PAINT": (64, .30, 8.0, False), "WOOD": (96, .7, 7.2, False)}
GBANDS = {"MEMB": (384, 4.0, 21.3, True), "SHINGLE": (384, 3.2, 17.0, True), "FLAG": (384, 3.0, 16.0, True), "ASPHALT": (384, 3.0, 16.0, True), "PAVER": (256, 1.6, 12.8, True), "SOIL": (256, 2.0, 16.0, True)}
IBANDS = {"FLOORW": (128, 2.0, 16.0, True), "FLOORC": (128, 2.0, 16.0, True), "PLASTER": (64, .5, 8.0, False), "WALNUT": (96, 1.1, 8.8, False), "SUBWAY": (96, .9, 9.6, True)}


def _rows(bands, total):
    y, out = 0, {}
    for k, b in bands.items():
        out[k] = (y, y + b[0]); y += b[0]
    assert y == total, y
    return out


SHEETS = {"HC_Facade": (TBANDS, _rows(TBANDS, N)), "HC_RoofGround": (GBANDS, _rows(GBANDS, N)), "HC_Interior": (IBANDS, _rows(IBANDS, 512))}
BAND_OF = {k: m for m, (b, _) in SHEETS.items() for k in b}
# Picture regions in pixels (x, y, w, h), y down. Interior pictures start below the interior bands.
IREG = {"CAFE": (0, 512, 1024, 320), "PASTRY": (1024, 512, 1024, 160), "ART": (1024, 672, 1024, 160), "WINE": (0, 832, 1024, 320), "WINE2": (1024, 832, 1024, 320), "GARAGE": (0, 1152, 1024, 384), "PUB": (1024, 1152, 1024, 384),
        "OFFICE": (0, 1536, 1024, 256), "CLINIC": (1024, 1536, 1024, 256), "BARBER": (0, 1792, 512, 256), "CANN": (512, 1792, 512, 256), "COTT0": (1024, 1792, 256, 256), "COTT1": (1280, 1792, 256, 256), "MENUB": (1536, 1792, 256, 256), "BLINDS": (1792, 1792, 256, 256)}
SREG = {"MURAL": (0, 0, 1280, 512), "CGSIGN": (1280, 0, 768, 240), "FUSE": (1280, 240, 768, 48), "VALL": (1280, 288, 768, 64), "VALR": (1280, 352, 768, 64), "PARK": (1280, 416, 256, 160), "CUST": (1536, 416, 256, 160), "OPENRED": (1792, 416, 256, 96), "OPENNEON": (1792, 512, 256, 128),
        "CHIRO": (0, 512, 640, 416), "STEELY": (640, 512, 640, 320), "TABORLY": (640, 832, 640, 96), "BARBERW": (1280, 640, 448, 64), "CANNB": (1280, 704, 448, 224), "GBLK": (1728, 704, 192, 576), "TWOHR": (1920, 704, 128, 192), "HAWC": (0, 1632, 640, 96),
        "FLYERS": (0, 928, 512, 256), "CLINICP": (512, 928, 384, 240), "NEON": (896, 928, 256, 256), "SOLAR": (1152, 928, 576, 96), "AFCG": (0, 1184, 320, 448), "AFWINE": (320, 1184, 320, 448), "MENU": (640, 1184, 256, 384), "TV": (896, 1184, 320, 192)}
SWATCH = {n: i for i, n in enumerate(["white", "warm", "red", "brass", "ink", "amber", "orange", "ice"])}
SW_Y = 1936                                             # row of flat glowing swatches, 64 px each
CREG = {"HACLOGO": (0, 0, 512, 320), "HACVAL": (512, 0, 1024, 112), "HACWALL": (512, 112, 512, 208), "N4321": (1024, 112, 256, 96), "N4351": (1280, 112, 256, 96), "N4307": (1024, 208, 256, 96), "PICKET": (1536, 0, 512, 320), "IRON": (0, 320, 512, 384), "SLATS": (512, 320, 384, 384), "LATTICE": (896, 320, 256, 384),
        **{f"LEAF{i}": (512 * i, 704, 512, 512) for i in range(4)}, "GRASS": (0, 1216, 512, 384), "RHODO": (512, 1216, 512, 384), "BAMBOO": (1024, 1216, 512, 640), "IVY": (1536, 1216, 512, 384)}
REGIONS = {**{k: ("HC_Interior", r) for k, r in IREG.items()}, **{k: ("HC_Signage", r) for k, r in SREG.items()}, **{k: ("HC_DecalCutouts", r) for k, r in CREG.items()}}
MATS = ("HC_Brick", "HC_Facade", "HC_RoofGround", "HC_Interior", "HC_Signage", "HC_DecalCutouts", "HC_GlassClear", "HC_GlassTint")

# ------------------------------------------------------------------------------------------------ mesh buckets
BUCKETS, OBJ = {}, "HawCommon_AutoClinic4307"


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
        uv = np.array([(p @ s / BRICK_M, p @ t_ax / BRICK_M) for p in pts]); emit("HC_Brick", pts, uv - np.floor(uv.min(0)), cols); return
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
    emit("HC_Signage", pts, [((SWATCH[sw] * 64 + 32) / N, 1 - (SW_Y + 32) / N)] * len(pts), col, faces, smooth)


def glass(pts, out, mat="HC_GlassClear"):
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


# ------------------------------------------------------------------------------------------------ shared parts
def box_ring(x0, x1, z0, z1):
    """South, east, north and west walls of a rectangle, all facing out."""
    return Wall((x0, z1), (x1, z1)), Wall((x1, z1), (x1, z0)), Wall((x1, z0), (x0, z0)), Wall((x0, z0), (x0, z1))


def flat(name, x0, x1, z0, z1, y, col=WHITE, up=True):
    T(name, [(x0, y, z1), (x1, y, z1), (x1, y, z0), (x0, y, z0)], col, UP if up else -UP)


def floor_mark(x0, x1, z0, z1, y, t=.30):
    mark("FLOOR", ((x0 + x1) / 2, y - t / 2, (z0 + z1) / 2), None, (x1 - x0, t, z1 - z0))


def slab4(kind, a, b, c, d, t=.30, lap=0):
    """Tilted slab collider whose top carries the corners a, b (one edge) and d, c (the opposite edge); lap runs it on past both."""
    a, b, c, d = (V(*p) for p in (a, b, c, d)); e1, e2 = (b - a + c - d) / 2, (d - a + c - b) / 2; s = unit(e1); up = np.cross(s, e2); up = unit(up if up[1] > 0 else -up); f = np.cross(s, up); m = (a + b + c + d) / 4
    mark(kind, m - up * t / 2, np.c_[s, up, f], (float(np.linalg.norm(e1)), t, abs(float(e2 @ f)) + 2 * lap))


def skirt(R, top, d=.012):
    """Buried concrete foundation round a footprint ring (survey order or any other), down to 1.2 m under the lowest grade."""
    if sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(R, R[1:] + R[:1])) > 0: R = R[::-1]
    for a, b in zip(R, R[1:] + R[:1]):
        w = Wall(a, b); w.q("STUCCO", -d, w.L + d, Y_SKIRT, top, d, srgb(150, 148, 142))


def frame(w, h, d, us=(), vs=(), col=STEEL, t=.06, g="HC_GlassClear", door=None, both=False, mat="PAINT"):
    """Glazing in plane d: outer frame, mullions at us, transoms at vs. door = (u0, u1, head) leaves a real opening."""
    u0, u1, v0, v1 = h

    def q(a, b, lo, hi, e=0.0):
        if b - a < .01 or hi - lo < .01: return
        w.q(mat, a, b, lo, hi, d + e, col)
        if both: w.q(mat, a, b, lo, hi, d - .05 - e, col, back=True)
    cuts = [(u0, u1, v0, v1)] if not door else [(u0, door[0], v0, v1), (door[1], u1, v0, v1), (door[0], door[1], door[2], v1)]; q(u0, u1, v1 - t, v1)
    for a, b in [(u0, u1)] if not door else [(u0, door[0]), (door[1], u1)]: q(a, b, v0, v0 + t)
    for u in (u0 + t / 2, *us, u1 - t / 2): q(u - t / 2, u + t / 2, (door[2] if door and door[0] + .02 < u < door[1] - .02 else v0 + t), v1 - t)
    for v in vs: q(u0 + t, u1 - t, v - t / 2, v + t / 2, .003)
    for a, b, lo, hi in cuts:
        if b - a > .08: glass(w.r(a, b, lo + .01, hi - .01, d - .025), w.n, g)


def leaf(w, hinge, d, width, y, col, into=-1, hgt=2.30, pull=None, wood=False):
    """A door standing open at a right angle to the wall."""
    q = Wall(w.xz(hinge, d), w.xz(hinge, d + into * width)); t = .13 if wood else .07; frame(q, (0, width, y + .02, y + hgt), .025, col=col, t=t, both=True, mat="WOOD" if wood else "PAINT")
    for s in (.06, -.06):
        if pull == "bar": tube("METAL", q.p(.18, y + .80, s), q.p(width - .18, y + 1.42, s), .018, .018, 4, BRASS)
        else: tube("METAL", q.p(width - .14, y + .85, s), q.p(width - .14, y + 1.35, s), .014, .014, 4, CHROME)


def pendant(x, y, z, top, col=CHAR, r=.20, bulb="warm"):
    tube("PAINT", (x, y + .15, z), (x, top, z), .008, .008, 3, BLACK); tube("PAINT", (x, y, z), (x, y + .16, z), r, .05, 7, col); E(bulb, [(x + r * .8 * math.cos(a), y + .012, z + r * .8 * math.sin(a)) for a in np.arange(6) * math.pi / 3], -UP)


def table(x, z, y, r=.34, col=WAL, h=.74, n=8):
    tube("METAL", (x, y, z), (x, y + h - .03, z), .03, .03, 4, BLACK); tube("PAINT", (x, y + h - .04, z), (x, y + h, z), r, r, n, col, True); tube("PAINT", (x, y, z), (x, y + .03, z), .20, .17, 6, BLACK, True); mark("PROP", (x, y + h / 2, z), None, (2 * r, h, 2 * r))


def chair(x, z, y, yaw, col=RATTAN, seat=BLACK):
    """Bistro chair: seat, curved back in two panels, splayed legs."""
    R = rot_y(yaw); c = V(x, y, z); q = lambda a, b, d: c + R @ V(a, b, d); box("PAINT", c + UP * .45, (.40, .04, .40), seat, yaw)
    for a, b in ((-.20, 0.0), (0.0, .20)):
        pa, pb = (a, -.15 - .07 * (a == 0)), (b, -.15 - .07 * (b == 0)); pts = [q(pa[0], .52, pa[1]), q(pb[0], .52, pb[1]), q(pb[0], .90, pb[1] - .06), q(pa[0], .90, pa[1] - .06)]; T("PAINT", pts, col, R @ V(0, 0, 1)); T("PAINT", pts, mul(col, .8), R @ V(0, 0, -1))
    for a in (-.17, .17):
        for d in (-.17, .17): tube("PAINT", q(a * 1.1, 0, d * 1.1), q(a, .44, d), .015, .015, 3, col)


def leaves(x, y, z, r, h, kinds=(0, 1), n=3, yaw=0.0, col=WHITE):
    """Shrub from crossed leaf cards."""
    for i in range(n):
        a = yaw + math.pi * i / n; u = V(math.cos(a), 0, math.sin(a)) * r; c = V(x, y, z); S(f"LEAF{kinds[i % len(kinds)]}", [c - u, c + u, c + u + UP * h, c - u + UP * h], mul(col, 1 - .12 * i))


def pot(x, z, y, r=.26, h=.42, col=TERRA, top=1.1, kinds=(0, 1), lc=WHITE, n=3):
    tube("PAINT", (x, y - .03, z), (x, y + h, z), r * .74, r, 8, col); flat("SOIL", x - r * .68, x + r * .68, z - r * .68, z + r * .68, y + h - .03); leaves(x, y + h - .06, z, r * 1.9, top, kinds, n, x * 3.1, lc); mark("PROP", (x, y + (h + .4) / 2, z), None, (2 * r, h + .4, 2 * r))


def blade(w, u, v0, v1, d0, d1, region, arm=True, th=.06, col=BLACK):
    """Sign hung at a right angle to the wall, read from both directions."""
    a, b = w.p(u, 0, d0), w.p(u, 0, d1)
    for s in (-1, 1):
        o = w.u * s * th / 2; l, r = (a, b) if s < 0 else (b, a)                                   # facing west, the street is on the reader's right
        S(region, [l + o + UP * v0, r + o + UP * v0, r + o + UP * v1, l + o + UP * v1])
    box("PAINT", (a + b) / 2 + UP * (v0 + v1) / 2, (th * .96, v1 - v0 + .03, d1 - d0 + .03), col, skip="we" if abs(w.u[0]) > .5 else "ns")
    if arm:
        tube("STEEL", w.p(u, v1 + .12, 0), w.p(u, v1 + .12, d1 + .06), .022, .022, 4, BLACK)
        for d in (d0 + .15, d1 - .15): tube("STEEL", w.p(u, v1, d), w.p(u, v1 + .12, d), .01, .01, 3, BLACK)


def coping(w, top, t=.34, col=COPING, e0=1, e1=1, back=None, bc=OFFWHITE, h=.10):
    """Metal cap on a parapet, and the face behind it down to the roof."""
    w.run("PAINT", [(.03, top - h), (.03, top), (-t, top)], e0, e1, col)
    if back is not None: T("STUCCO", [w.p(t * e0, back, -t), w.p(w.L - t * e1, back, -t), w.p(w.L - t * e1, top, -t), w.p(t * e0, top, -t)], bc, -w.n)


def vent(x, z, y, sx, sz, h, col=GALV, fan=False):
    box("METAL", (x, y + h / 2 + .12, z), (sx, h, sz), col)
    if fan: tube("PAINT", (x, y + h + .12, z), (x, y + h + .20, z), min(sx, sz) * .38, min(sx, sz) * .38, 8, BLACK, True)


def pipe(x, z, y, h=.55, r=.09, col=GALV): tube("METAL", (x, y, z), (x, y + h, z), r, r, 5, col, True)


def aframe(x, z, region, yaw=0.0):
    y = walk(x, z); R = rot_y(yaw); q = lambda a, b, d: V(x, y, z) + R @ V(a, b, d)
    for s in (-1, 1): S(region, [q(s * .31, .02, -s * .24), q(-s * .31, .02, -s * .24), q(-s * .31, .88, -s * .03), q(s * .31, .88, -s * .03)])
    mark("PROP", (x, y + .45, z), R, (.62, .9, .48))


def apron(w, u0, u1, d_out, d_in, y_in, name="FLAG", col=WHITE):
    """Paving from the public walk (d_out in front of wall w) up to a floor level at d_in, with its collider."""
    a, b = w.xz(u0, d_out), w.xz(u1, d_out); c, d = w.xz(u1, d_in), w.xz(u0, d_in)
    p = [(a[0], walk(*a) + .012, a[1]), (b[0], walk(*b) + .012, b[1]), (c[0], y_in, c[1]), (d[0], y_in, d[1])]; T(name, p, col, UP); slab4("FLOOR", *p, lap=.03)


def bar(w, doors, head, top, d0=-.28, d1=.03, lo=None):
    """Wall colliders that leave every doorway open."""
    x = 0.0
    for a, b in [*sorted(doors), (w.L, w.L)]:
        if a > x + .02: solid(w, x, a, lo or Y_SKIRT, top, d0, d1)
        if b > a: solid(w, a, b, head, top, d0, d1)
        x = b


def lit(w, h, dep, region, us=(), vs=(), col=TRIMW, mat=None, rc=WHITE, sub=(0, 0, 1, 1), k=1.0, g="HC_GlassTint", t=.06, side=.25):
    """Window with a real reveal and a lit picture of the room behind it."""
    if mat: w.reveal(mat, h, dep, rc)
    u0, u1, v0, v1 = h; frame(w, h, -dep, us, vs, col, t, g); S(region, w.r(u0 - side, u1 + side, v0 - .05, v1 + .20, -dep - .40), mul(WHITE, k), sub)


def awning(w, a, b, top, low_, proj, skin, col, vh=.27, ends=(1, 1), d0=.03):
    """Canvas awning: slope, valance and closed ends, all visible from below as well."""
    sl = [w.p(a, low_, proj), w.p(b, low_, proj), w.p(b, top, d0), w.p(a, top, d0)]; T(skin, sl, col, w.n + UP, w.u); T("CANVAS", sl, mul(col, .55), -w.n - UP, w.u)
    w.q("CANVAS", a, b, low_ - vh, low_, proj, col); w.q("CANVAS", a, b, low_ - vh, low_, proj - .01, mul(col, .6), back=True)
    for u, o, on in ((a, -w.u, ends[0]), (b, w.u, ends[1])):
        if not on: continue
        P = [w.p(u, low_ - vh, d0), w.p(u, low_ - vh, proj), w.p(u, low_, proj), w.p(u, top, d0)]; T("CANVAS", P, mul(col, .9), o); T("CANVAS", P, mul(col, .5), -o)
        tube("STEEL", w.p(u, low_ - .02, d0), w.p(u, low_ - .02, proj), .014, .014, 3, BLACK)


def room(p0, p1, D, y, top, fl="FLOORW", wc=WHITE, fc=WHITE, cc=OFFWHITE, sides="lr"):
    """Shop interior seen from its front. p0 -> p1 is the back wall, left to right as seen from the street; D is the depth. Returns that wall."""
    r = Wall(p0, p1); L = r.L; q = lambda u, d, v: r.p(u, v, d); T(fl, [q(0, D, y), q(L, D, y), q(L, 0, y), q(0, 0, y)], fc, UP); T("PLASTER", [q(0, D, top), q(L, D, top), q(L, 0, top), q(0, 0, top)], cc, -UP)
    r.q("PLASTER", 0, L, y, top, 0, wc)
    if "l" in sides: Wall(r.xz(0, D), r.xz(0, 0)).q("PLASTER", 0, D, y, top, 0, wc)
    if "r" in sides: Wall(r.xz(L, 0), r.xz(L, D)).q("PLASTER", 0, D, y, top, 0, wc)
    a, b = r.xz(0, 0), r.xz(L, D); floor_mark(*sorted((a[0], b[0])), *sorted((a[1], b[1])), y); solid(r, 0, L, y - .2, top, -.20, .02); return r


def counter(r, u0, u1, d0, d1, y, h=1.02, front="WALNUT", col=WAL, top=OFFWHITE):
    """Serving counter parallel to the back wall r, its face at depth d1."""
    (S(front, r.r(u0, u1, y, y + h, d1)) if front in IREG else r.q(front, u0, u1, y, y + h, d1, col)); r.b("PAINT", u0 - .04, u1 + .04, y + h, y + h + .05, d0, d1 + .05, top)
    for u, o in ((u0, -r.u), (u1, r.u)): T("WALNUT", [r.p(u, y, d0), r.p(u, y, d1), r.p(u, y + h, d1), r.p(u, y + h, d0)], col, o)
    solid(r, u0, u1, y, y + h, d0, d1, "PROP")


def stool(x, z, y, h=.72, col=BLACK, seat=WAL, back=None):
    """Bar stool. back: yaw of the side its backrest is on."""
    if back is not None:
        R = rot_y(back); q = lambda a, b, d: V(x, y + h, z) + R @ V(a, b, d); box("WOOD", q(0, .36, .19), (.36, .15, .03), seat, back, skip="")
        for s in (-.15, .15): tube("METAL", q(s * .8, .02, .13), q(s, .42, .17), .012, .012, 3, col)
    tube("METAL", (x, y, z), (x, y + h, z), .03, .03, 4, col); tube("PAINT", (x, y + h, z), (x, y + h + .05, z), .17, .17, 6, seat, True); tube("PAINT", (x, y, z), (x, y + .03, z), .19, .17, 6, col, True)


def ribs(w, a, b, top, low_, proj, n, col, d0=.03):
    """Standing ribs of a folded-metal awning, one small ridge each."""
    k = unit(w.n * (top - low_) + UP * (proj - d0)) * .035
    for i in range(n):
        u = a + (b - a) * (i + .5) / n; e = lambda du, o: [w.p(u + du, low_, proj) + o, w.p(u + du, top, d0) + o]; m = e(0, k)
        for s in (-1, 1): g = e(s * .035, 0 * k); T("CANVAS", [g[0], m[0], m[1], g[1]], mul(col, 1.0 if s < 0 else .72), k + w.u * s * .035)


def bottle(c, col, h=.30):
    tube("PAINT", c, c + UP * h * .62, .037, .037, 6, col); tube("PAINT", c + UP * h * .62, c + UP * h, .037, .012, 6, mul(col, .9), True)


def car(c, yaw, col, tail=-2.28, roof=(-2.02, .22), h=1.47):
    """Parked car, nose along local +x: lofted body, raked cabin with dark glass, wheels. c is the point on the ground beneath it."""
    R = rot_y(yaw); c = V(*c); q = lambda l, y, s: c + R @ V(l, y, s); D = srgb(26, 30, 36)
    st = [(tail - .06, .46, .74, .76), (tail + .06, .27, .96, .86), (.95, .24, .96, .88), (1.98, .25, .85, .86), (2.20, .28, .76, .80), (2.27, .36, .62, .74)]; ring = lambda l, a, b, w: [q(l, a, -w), q(l, a, w), q(l, b, w), q(l, b, -w)]; G = [ring(*t) for t in st]
    for A, B_ in zip(G, G[1:]):
        for i, o in enumerate((-UP, R @ V(0, 0, 1), UP, R @ V(0, 0, -1))): j = (i + 1) % 4; T("PAINT", [A[i], B_[i], B_[j], A[j]], mul(col, .5) if i == 0 else col, o)
    T("PAINT", G[0], col, R @ V(-1, 0, 0)); T("PAINT", G[-1], mul(col, .7), R @ V(1, 0, 0)); b0, b1 = tail + .10, 1.00; lo = [q(b0, .95, -.80), q(b0, .95, .80), q(b1, .95, .80), q(b1, .95, -.80)]; hi = [q(roof[0], h, -.60), q(roof[0], h, .60), q(roof[1], h, .60), q(roof[1], h, -.60)]; T("PAINT", hi, col, UP)
    for i, o in enumerate((V(-1, .3, 0), V(0, .3, 1), V(1, .3, 0), V(0, .3, -1))):
        j = (i + 1) % 4; o = R @ unit(o); P = lambda s, t: (lo[i] * (1 - s) + lo[j] * s) * (1 - t) + (hi[i] * (1 - s) + hi[j] * s) * t; T("PAINT", [P(0, 0), P(1, 0), P(1, 1), P(0, 1)], col, o)
        for a, b in ((.06, .94),) if i % 2 == 0 else ((.05, .30), (.33, .62), (.65, .95)): T("PAINT", [P(a, .10) + o * .012, P(b, .10) + o * .012, P(b, .88) + o * .012, P(a, .88) + o * .012], D, o)
    for l in (-1.42, 1.38):
        for s in (-1, 1): tube("PAINT", q(l, .33, s * .68), q(l, .33, s * .90), .33, .33, 10, BLACK, True); tube("METAL", q(l, .33, s * .90), q(l, .33, s * .915), .21, .19, 7, CHROME, True)
    for s in (-1, 1): E("red", [q(tail + .05, y, s * w) + R @ V(-.03, 0, 0) for y, w in ((.74, .62), (.74, .80), (.92, .80), (.92, .62))], R @ V(-1, 0, 0), col=mul(WHITE, .45)); T("PAINT", [q(2.285, .62, s * .44), q(2.285, .62, s * .73), q(2.215, .75, s * .78), q(2.215, .75, s * .44)], CHROME, R @ V(1, .5, 0))
    mark("PROP", c + UP * .75, R, (4.6, 1.45, 1.78))


def bike(x, z, yaw, col):
    """Bicycle locked to a staple rack."""
    y = walk(x, z); R = rot_y(yaw); q = lambda l, h, s=0.0: V(x, y, z) + R @ V(l, h, s)
    for l in (-.52, .52):
        P = [q(l + .33 * math.cos(a), .34 + .33 * math.sin(a)) for a in np.arange(12) * math.pi / 6]
        for a, b in zip(P, P[1:] + P[:1]): tube("PAINT", a, b, .018, .018, 3, BLACK)
        for a in (0, 1, 2): tube("METAL", P[a * 2], P[a * 2 + 6], .004, .004, 3, CHROME)
    bb, seat, head, rear, fore = q(-.08, .30), q(-.22, .86), q(.36, .84), q(-.52, .34), q(.52, .34)
    for a, b in ((bb, seat), (seat - UP * .06, head), (bb, head - UP * .10), (rear, bb), (rear, seat - UP * .08), (head + UP * .10, fore)): tube("PAINT", a, b, .017, .017, 4, col)
    tube("METAL", q(.34, .96, -.27), q(.34, .96, .27), .012, .012, 4, BLACK); box("PAINT", q(-.24, .90), (.25, .05, .13), BLACK, yaw); tube("METAL", bb + R @ V(0, 0, -.06), bb + R @ V(0, 0, .06), .09, .09, 7, CHROME, True, cap0=True)
    for a, b in ((q(-.30, 0, .12), q(-.30, .84, .12)), (q(.30, 0, .12), q(.30, .84, .12)), (q(-.30, .84, .12), q(.30, .84, .12))): tube("METAL", a, b, .024, .024, 5, GALV, True)
    mark("PROP", q(0, .48, .04), R, (1.7, .96, .5))


def diamond(w, u, v, s=.21):
    """Four small tiles set as a diamond in the stucco, with a pale one in the middle."""
    q = lambda r, d: [w.p(u, v - r, d), w.p(u + r, v, d), w.p(u, v + r, d), w.p(u - r, v, d)]; T("PAINT", q(s, .014), TILEBLK, w.n); T("PAINT", q(s * .36, .018), srgb(224, 196, 150), w.n)


def cap(w, top, t=.28, col=COPING, e0=1, e1=1, back=None, bc=OFFWHITE, h=.12):
    """Metal cap on a parapet, and the face behind it down to the roof."""
    w.run("PAINT", [(.03, top - h), (.03, top), (-t, top)], e0, e1, col)
    if back is not None: T("STUCCO", [w.p(t * e0, back, -t), w.p(w.L - t * e1, back, -t), w.p(w.L - t * e1, top, -t), w.p(t * e0, top, -t)], bc, -w.n)


def roof(x0, x1, z0, z1, y, col=WHITE):
    flat("MEMB", x0, x1, z0, z1, y, col); floor_mark(x0, x1, z0, z1, y)


# ------------------------------------------------------------------------------------------------ 4307: Hawthorne Auto Clinic, 1910
AF, AE, AN, AW = Wall(RING_A[2], RING_A[3]), Wall(RING_A[3], (RING_A[3][0], RING_A[1][1] + .02)), Wall((RING_A[3][0], RING_A[1][1] + .02), RING_A[1]), Wall(RING_A[1], RING_A[2])
AX0, AX1, AZ0, AZ1 = RING_A[1][0], RING_A[3][0], RING_A[1][1], RING_A[2][1]
A_GAR = (7.70, 11.30)                                   # garage door on 43rd, metres south of the NW corner


def build_4307():
    global OBJ
    OBJ = "HawCommon_AutoClinic4307"; f = FA; lo = dem_min(RING_A) - .12; top = A_TOP - .10
    # Hawthorne front: red shop door and window pair under the lettered awning; two more shop windows further west
    fh = [(1.10, 4.70, f + .62, f + 2.48), (5.50, 8.10, f + .62, f + 2.48), (8.78, 9.76, lo, f + 2.48), (9.84, 12.30, f + .62, f + 2.48)]
    AF.skin("STUCCO", 0, AF.L, lo, top, fh, 0, PEACH)
    for h in fh: AF.reveal("STUCCO", h, .12, PEACH, sill=h[2] > lo)
    frame(AF, fh[0], -.12, (2.3, 3.5), (), OXBLOOD, .08); frame(AF, fh[1], -.12, (6.8,), (), OXBLOOD, .08); frame(AF, fh[3], -.12, (11.04,), (), OXBLOOD, .08)
    for h in (fh[0], fh[1], fh[3]): AF.b("PAINT", h[0] - .03, h[1] + .03, h[2] - .07, h[2], -.10, .04, OXBLOOD)
    frame(AF, (8.78, 9.76, f, f + 2.48), -.12, (), (), OXBLOOD, .08, door=(8.86, 9.68, f + 2.15)); leaf(AF, 8.90, -.12, .80, f, OXBLOOD, hgt=2.12); apron(AF, 8.60, 9.94, .95, -.14, f, col=mul(WHITE, .8))
    bar(AF, [(8.86, 9.68)], f + 2.2, A_TOP)
    # 43rd Avenue flank: the big garage door, pilasters, a blocked opening with the meters, a shop window under a plain awning
    gh = (*A_GAR, lo, f + 3.10); wh = (12.15, 18.10, f + .92, f + 2.40); nh = (4.85, 6.90, lo, f + 2.95)
    AW.skin("STUCCO", 0, AW.L, lo, top, [gh, wh, nh], 0, PEACH); AW.reveal("STUCCO", gh, .32, mul(PEACH, .9), sill=False); AW.reveal("STUCCO", wh, .12, PEACH); AW.reveal("STUCCO", nh, .10, PEACH, sill=False); AW.q("STUCCO", *nh, -.10, mul(PEACH, .97)); AW.q("STUCCO", 4.95, 5.85, f, f + 2.1, -.085, mul(PEACH, .90))
    frame(AW, wh, -.12, (13.64, 15.13, 16.62), (), OXBLOOD, .08); AW.b("PAINT", 12.12, 18.13, f + .85, f + .92, -.10, .04, OXBLOOD)
    for a, b in ((6.98, 7.68), (11.32, 12.02), (0, .6)): AW.b("STUCCO", a, b, lo, A_TOP - .85, 0, .07, PEACH)
    for u in (7.62, 11.38): tube("STUCCO", AW.p(u, lo, .16), AW.p(u, f + .18, .16), .19, .17, 7, mul(PEACH, .95), True)
    AW.b("PAINT", A_GAR[0], A_GAR[0] + .07, f, f + 3.10, -.32, -.24, OXBLOOD); AW.b("PAINT", A_GAR[1] - .07, A_GAR[1], f, f + 3.10, -.32, -.24, OXBLOOD); AW.b("METAL", *A_GAR, f + 2.86, f + 3.10, -.34, -.22, srgb(150, 150, 146), top=False, bottom=True)
    apron(AW, *A_GAR, .95, -.34, f, col=mul(WHITE, .7)); bar(AW, [A_GAR], f + 3.10, A_TOP)
    S("PARK", AW.r(7.02, 7.64, f + 1.15, f + 1.55, .085)); S("CUST", AW.r(11.36, 11.98, f + 1.12, f + 1.52, .085))
    for w, u in ((AW, 7.33), (AW, 11.67), (AF, 12.62), (AF, .45)): diamond(w, u, f + 3.72)
    for u, v, s in ((6.12, 1.45, .30), (6.12, .98, .20), (6.55, 1.10, .32)): AW.b("METAL", u - s / 2, u + s / 2, f + v, f + v + s * 1.35, -.10, .06, srgb(170, 174, 170))
    M = [AW.p(u, v, d) for u, v, d in ((6.12, f + 1.85, .05), (6.12, A_TOP - 1.0, .05), (6.12, A_TOP - .82, .22), (6.12, A_TOP + .62, .22), (6.20, A_TOP + .70, .34))]; L = [AW.p(u, v, d) for u, v, d in ((6.55, f + 1.5, .06), (6.55, A_TOP - 1.35, .06), (6.60, A_TOP - 1.12, .10), (6.78, A_TOP - 1.0, .16))]      # service mast past the parapet, and the conduit that bends over below the cornice
    for Q, r_ in ((M, .028), (L, .045)): [tube("METAL", a, b, r_, r_, 5, GALV) for a, b in zip(Q, Q[1:])]
    tube("METAL", M[-1], M[-1] + AW.n * .08 - UP * .10, .06, .05, 6, GREYST, True); tube("PAINT", L[-1], L[-1] + AW.n * .07 - UP * .08, .07, .07, 6, CHAR, True); [tube("STEEL", AW.p(6.06, v, .04), AW.p(6.18, v, .04), .035, .035, 4, GREYST) for v in (f + 2.4, f + 3.2)]
    AW.b("PAINT", 12.98, 13.36, f + .04, f + .38, 0, .02, srgb(150, 132, 112)); S("LATTICE", AW.r(13.0, 13.34, f + .06, f + .36, .024), srgb(60, 56, 52), (0, 0, .7, .5))      # cast vent low in the wall
    # parapet: green cornice, raked oxblood band and dark cap on the two street fronts; plain cap on the lot and alley sides
    for w, e0, e1 in ((AF, 1, 0), (AW, 0, 1)):
        w.run("PAINT", [(.01, A_TOP - .86), (.10, A_TOP - .78), (.16, A_TOP - .60), (.16, A_TOP - .48), (.08, A_TOP - .48)], e0, e1, CGREEN); w.run("PAINT", [(.09, A_TOP - .48), (.015, A_TOP - .09)], e0, e1, OXBLOOD)
    for w, u, o in ((AF, AF.L, AF.u), (AW, 0, -AW.u)): T("PAINT", [w.p(u, A_TOP - .86, 0), w.p(u, A_TOP - .78, .10), w.p(u, A_TOP - .60, .16), w.p(u, A_TOP - .48, .16), w.p(u, A_TOP - .48, 0)], CGREEN, o); T("PAINT", [w.p(u, A_TOP - .48, 0), w.p(u, A_TOP - .48, .09), w.p(u, A_TOP - .09, 0)], OXBLOOD, o)
    for w in (AF, AE, AN, AW): cap(w, A_TOP, .28, back=A_ROOF)
    # parking-lot flank: painted street mural and shop name, louvre, oxblood door, meters
    AE.skin("STUCCO", 0, AE.L, lo, top, [], 0, mul(PEACH, 1.04)); S("MURAL", AE.r(4.50, 12.85, f + .42, f + 3.80, .014)); S("HACWALL", AE.r(1.05, 3.75, f + 2.25, f + 3.35, .012)); bar(AE, [], 0, A_TOP)
    AE.b("PAINT", 15.5, 16.7, f + 2.75, f + 3.70, 0, .05, CHAR); [AE.b("METAL", 15.58, 16.62, f + 2.85 + .2 * k, f + 2.95 + .2 * k, .05, .10, GALV, bottom=True) for k in range(4)]
    AE.b("PAINT", 22.5, 23.5, f + .10, f + 2.35, 0, .05, OXBLOOD); S("COTT1", AE.r(22.72, 23.28, f + 1.45, f + 2.15, .056), sub=(.3, .3, .7, .8)); [AE.b("METAL", u, u + .35, f + 1.0, f + 1.65, 0, .14, srgb(170, 174, 170)) for u in (21.1, 21.6)]
    AN.skin("STUCCO", 0, AN.L, lo, top, [], 0, mul(PEACH, .95)); bar(AN, [], 0, A_TOP); skirt([(AX0, AZ0), (AX0, AZ1), (AX1, AZ1), (AX1, AZ0)], lo + .01)
    # roof: white membrane, solar rows read off the ortho, plant, the low step across the rear third
    roof(AX0 + .2, AX1 - .2, AZ0 + .2, AZ1 - .2, A_ROOF); box("METAL", ((AX0 + AX1) / 2, A_ROOF + .10, -188.2), (12.3, .22, .18), OFFWHITE)
    rows = [(319.0, 329.5, -186.75 + 1.57 * k, 7) for k in range(1, 8)] + [(319.0, 328.0, -186.75, 6), (319.1, 323.6, -170.2, 3), (319.1, 323.6, -168.55, 3), (326.0, 330.0, -170.2, 3), (326.0, 330.0, -168.55, 3), (318.7, 327.6, -195.3, 6), (318.7, 323.1, -193.8, 3), (318.7, 321.6, -192.3, 2)]
    for a, b, z, n in rows:
        y = A_ROOF + .14; P = [(a, y, z + .50), (b, y, z + .50), (b, y + .22, z - .50), (a, y + .22, z - .50)]; S("SOLAR", P, sub=(0, 0, n / 7, 1)); T("PAINT", [(b, y - .1, z - .50), (a, y - .1, z - .50), (a, y + .22, z - .50), (b, y + .22, z - .50)], GALV, (0, 0, -1))
    for x, z, sx, sz, h in ((322.7, -190.3, 2.3, 1.7, .5), (325.4, -190.9, 1.0, 1.5, .9), (327.7, -172.6, 1.7, 1.5, 1.0)): vent(x, z, A_ROOF, sx, sz, h, srgb(206, 206, 196), h > .8)
    for x in (320.0, 322.8): pipe(x, -172.6, A_ROOF, .8, .16)
    # the small green storage shed that fills the survey's north-east leg
    a, b, c, d = AX1, RING_A[0][0], RING_A[0][1], RING_A[4][1]; h = walk(333, -193) + 2.35; s, e, n, _ = box_ring(a, b, c, d); g = srgb(60, 92, 76)
    for w in (s, e, n): w.q("STUCCO", 0, w.L, lo, h, 0, g); bar(w, [], 0, h)
    s.b("PAINT", 1.2, 3.9, f + .05, f + 2.05, 0, .04, srgb(44, 70, 58)); T("SHINGLE", [(a, h + .32, d + .25), (b + .15, h, d + .25), (b + .15, h, c - .05), (a, h + .32, c - .05)], mul(WHITE, .7), UP); T("STUCCO", [(a, h, d), (b, h, d), (a, h + .30, d)], g, (0, 0, 1)); T("STUCCO", [(a, h, c), (b, h, c), (a, h + .30, c)], g, (0, 0, -1)); skirt([(a, d), (b, d), (b, c), (a, c)], lo + .01)
    OBJ = "HawCommon_Signage"
    awning(AF, 8.55, 12.62, f + 3.52, f + 2.52, 1.15, "CANVAS", CANVAS_G); awning(AF, 5.25, 8.35, f + 3.52, f + 2.52, 1.15, "CANVAS", CANVAS_G); awning(AF, .85, 4.95, f + 3.52, f + 2.52, 1.15, "CANVAS", CANVAS_G); awning(AW, 11.95, 18.30, f + 3.42, f + 2.22, 1.05, "CANVAS", CANVAS_G)
    S("HACVAL", AF.r(9.15, 12.30, f + 2.265, f + 2.50, 1.165)); sl = lambda u, t: AF.p(u, f + 2.52 + 1.0 * t, 1.15 - 1.12 * t) + (AF.n + UP) * .012; S("HACLOGO", [sl(9.75, .22), sl(11.95, .22), sl(11.95, .88), sl(9.75, .88)])
    S("FLYERS", AF.r(11.10, 12.20, f + .72, f + 1.80, -.20)); S("FLYERS", AF.r(9.95, 10.95, f + .72, f + 1.22, -.20), sub=(0, 0, .6, .5)); S("OPENRED", AF.r(6.0, 6.6, f + 1.1, f + 1.33, -.20))
    OBJ = "HawCommon_Interior"                          # front office with the wood-plank wall, and the working garage behind it
    r = room((AX0 + .3, -172.6), (AX1 - .3, -172.6), 172.6 - 166.75, f, f + 3.1, "FLOORC", CREAM, srgb(160, 130, 106)); S("OFFICE", r.r(6.6, 12.3, f + .9, f + 2.9, .02)); S("FLYERS", r.r(1.2, 5.2, f + 1.1, f + 2.7, .02)); counter(r, 7.6, 11.6, 1.5, 2.15, f, 1.05, col=srgb(170, 120, 76))
    for u in (1.4, 2.1, 2.8, 4.6, 5.3): chair(*r.xz(u, .55), f, 0, STEEL, CHAR)
    for u in (8.2, 9.6, 10.9): q = r.p(u, f + 1.36, 1.72); box("PAINT", q, (.56, .34, .03), BLACK, skip=""); box("PAINT", q - UP * .20, (.06, .14, .05), BLACK); box("PAINT", q + V(0, -.25, -.12), (.42, .02, .14), CHAR)
    for u in (3.0, 7.0, 10.6): pendant(*(lambda q: (q[0], f + 2.45, q[1]))(r.xz(u, 3.2)), f + 3.1, srgb(236, 196, 120), .16)
    pot(*r.xz(6.3, .6), f, .22, .40, CHAR, 1.3, (1, 3))
    r = room((AX1 - .32, -192.6), (AX1 - .32, -173.0), 12.4, f, f + 4.1, "FLOORC", srgb(214, 210, 200), srgb(112, 110, 108), srgb(200, 200, 196)); S("GARAGE", r.r(.6, 11.2, f + .02, f + 3.95, .02))
    for u in (3.4, 9.4):                                # two-post lift, as in the shop photograph
        for d in (5.0, 7.9): x, z = r.xz(u, d); box("PAINT", (x, f + 1.75, z), (.30, 3.5, .30), srgb(40, 84, 160)); mark("PROP", (x, f + 1.75, z), None, (.3, 3.5, .3))
    for u, d, s, c in ((4.1, 11.0, (.62, 1.45, .9), srgb(226, 186, 30)), (4.0, 9.6, (.6, 1.0, 1.1), srgb(40, 90, 170)), (8.7, 11.3, (.6, 1.15, 1.2), srgb(180, 34, 34)), (8.9, 9.2, (.6, 1.5, .8), srgb(190, 40, 36))): x, z = r.xz(u, d); box("PAINT", (x, f + s[1] / 2, z), s, c); mark("PROP", (x, f + s[1] / 2, z), None, s)
    car((*r.xz(9.4, 6.45)[:1], f + 1.62, r.xz(9.4, 6.45)[1]), math.pi / 2, srgb(226, 228, 228)); x, z = r.xz(3.1, 6.45); car((x, f, z), -math.pi / 2, srgb(150, 24, 30), -2.18, (-1.55, .10), 1.46)        # the white wagon up on the lift, the red hatchback waiting
    for u, y_ in ((9.4, 1.80), (3.4, .18)):
        for s in (-1, 1):                               # lift carriages and their swing arms
            p = r.p(u, f + y_, 6.45 + s * 1.33); box("PAINT", p, (.20, .34, .36), srgb(34, 70, 138), skip="")
            for t in (-1, 1): tube("STEEL", p - UP * .05, r.p(u + t * .95, f + y_ - .02, 6.45 + s * .62), .05, .04, 4, srgb(34, 70, 138), True)
    for k in range(5):                                  # exhaust hoses looped from the ceiling
        a, g_ = 11.9 + .62 * k, .75 + .30 * (k % 3); P = [r.p(a + .52 * t, f + 3.75 - g_ * (1 - (2 * t - 1) ** 4), 8.2 + .1 * (k % 2)) for t in np.linspace(0, 1, 9)]; [tube("PAINT", p, q, .035, .035, 4, BLACK) for p, q in zip(P, P[1:])]
    tube("STEEL", r.p(11.6, f + 3.78, 8.25), r.p(15.2, f + 3.78, 8.25), .03, .03, 4, GREYST)
    for v in (.12, .95):                                # tyre rack on the north wall
        for d in (.22, .58): tube("STEEL", r.p(d, f + v, 7.6), r.p(d, f + v, 10.4), .02, .02, 3, GREYST)
        for k in range(8): tube("PAINT", r.p(.40, f + v + .31, 7.75 + .32 * k), r.p(.40, f + v + .31, 7.97 + .32 * k), .32, .32, 9, srgb(36, 36, 38), True, cap0=True)
    for d in (7.6, 10.4): [tube("STEEL", r.p(u, f, d), r.p(u, f + 1.55, d), .02, .02, 3, GREYST) for u in (.2, .6)]
    solid(r, .05, .75, f, f + 1.6, 7.5, 10.5, "PROP")
    for k in range(4): x, z = r.xz(3.9, 12.0); tube("PAINT", (x, f + .22 * k, z), (x, f + .22 * k + .19, z), .31, .31, 8, BLACK, k == 3)
    for u in (3.0, 6.2, 9.4):
        for d in (3.0, 8.5): a, b = r.p(u, f + 3.62, d - .9), r.p(u, f + 3.62, d + .9); tube("PAINT", a, b, .05, .05, 4, sw="white")


# ------------------------------------------------------------------------------------------------ 4321: Common Grounds Coffeehouse, 1947
BF, BE, BN, BW = Wall(RING_B[2], RING_B[3]), Wall(RING_B[3], RING_B[0]), Wall(RING_B[0], RING_B[1]), Wall(RING_B[1], RING_B[2])
B_REC = (3.84, 6.70); B_DOOR = (5.68, 6.62)             # recessed entry, and the door that stands open in the photograph


def build_4321():
    global OBJ
    OBJ = "HawCommon_Coffeehouse4321"; f = FB; w = BF; lo = dem_min(RING_B) - .12; top = B_TOP - .08; d = .95
    hs = [(.66, 3.30, f + .72, f + 2.50), (*B_REC, lo, f + 2.95), (7.36, 9.96, f + .72, f + 2.50)]; w.skin("BRICK", 0, w.L, lo, top, hs, 0, MAUVE)
    for h in (hs[0], hs[2]): w.reveal("PAINT", h, .14, BLACK); frame(w, h, -.14, ((h[0] + h[1]) / 2,), (), BLACK, .08); w.b("BRICK", h[0] - .06, h[1] + .06, h[2] - .08, h[2], -.05, .05, mul(MAUVE, .85))
    w.reveal("PAINT", hs[1], d, DOORRED, sill=False); apron(w, *B_REC, .30, -d, f, col=mul(WHITE, .85)); T("PAVER", [w.p(B_REC[0], f + .012, -d + .55), w.p(B_REC[1], f + .012, -d + .55), w.p(B_REC[1], f + .012, -d), w.p(B_REC[0], f + .012, -d)], REDBRICK, UP)
    frame(w, (3.90, 5.02, f, f + 2.90), -d, (), (f + .95, f + 2.38), BLACK, .09, both=True); w.b("PAINT", 5.02, 5.66, f, f + 2.95, -d, -d + .24, DOORRED, top=False); frame(w, (5.66, 6.66, f, f + 2.90), -d, (), (), BLACK, .07, door=(*B_DOOR, f + 2.34), both=True)
    leaf(w, B_DOOR[0] + .03, -d, .90, f, BLACK); S("N4321", w.r(5.06, 5.62, f + 2.06, f + 2.27, -d + .25)); S("MENU", w.r(5.14, 5.52, f + 1.05, f + 1.62, -d + .25)); S("FLYERS", w.r(5.12, 5.56, f + .45, f + .95, -d + .25), sub=(0, 0, .4, 1)); S("ART", w.r(3.95, 6.60, f + 2.44, f + 2.84, -d + .06), mul(WHITE, .55), (0, .3, 1, .62))
    for a, b in ((0, B_REC[0]), (B_REC[1], w.L)): solid(w, a, b, Y_SKIRT, B_TOP, -.28, .03)
    solid(w, *B_REC, f + 2.95, B_TOP, -.28, .03); solid(w, B_REC[0], B_DOOR[0], f - .2, f + 2.95, -d - .06, -d + .05); solid(w, *B_DOOR, f + 2.36, f + 2.95, -d - .06, -d + .05)
    # flanks and rear: pale aqua, with the small lot-side windows; the brick chimney on the east wall
    cafe = lambda k: (.02 + .22 * k, .2, .22 + .22 * k, .9)
    for s, hh in ((BE, [(3.0, 4.1), (6.1, 7.2), (14.2, 15.6), (20.2, 21.4)]), (BW, [(5.2, 6.6), (12.6, 14.0), (20.0, 21.4), (24.6, 25.8)])):
        q = [(a, b, f + 1.15, f + 2.45) for a, b in hh]; s.skin("STUCCO", 0, s.L, lo, top, q, 0, AQUA); bar(s, [], 0, B_TOP)
        for k, h in enumerate(q): lit(s, h, .12, "CAFE", ((h[0] + h[1]) / 2,), (), mul(AQUA, .8), "STUCCO", AQUA, cafe(k), .9 if k < 2 else .25)
    BN.skin("STUCCO", 0, BN.L, lo, top, [], 0, srgb(150, 150, 146)); BN.b("PAINT", 1.5, 2.5, f + .1, f + 2.2, 0, .05, CHAR); bar(BN, [], 0, B_TOP); skirt(RING_B, lo + .01)
    for s in (BF, BE, BN, BW): cap(s, B_TOP, .26, COPING, back=B_ROOF)
    roof(BN.xz(BN.L)[0] + .2, BF.xz(BF.L)[0], RING_B[1][1] + .2, RING_B[2][1] - .2, B_ROOF)
    x, z = BE.xz(7.9, -.34); box("BRICK", (x, B_ROOF + .62, z), (.62, 1.7, .62), srgb(190, 110, 78)); tube("STUCCO", (x, B_ROOF + 1.47, z), (x, B_ROOF + 1.75, z), .14, .11, 6, TERRA, True)
    for x, z in ((352.5, -193.8), (355.2, -190.9), (351.1, -192.2), (348.8, -192.6), (353.6, -182.0), (355.6, -181.9), (350.0, -177.6), (354.6, -174.6)): pipe(x, z, B_ROOF - .02, .5, .11)
    tube("PAINT", (350.9, B_ROOF, -189.2), (350.9, B_ROOF + .6, -189.2), .03, .03, 4, GREYST); tube("PAINT", (350.9, B_ROOF + .62, -189.3), (351.05, B_ROOF + .85, -189.0), .38, .30, 8, srgb(190, 190, 186), True)
    OBJ = "HawCommon_Signage"                           # ribbed black awnings with their lettered valances, and the painted sign over the door
    for a, b, t in ((.14, 3.52, "VALL"), (7.16, 10.48, "VALR")): awning(w, a, b, f + 3.40, f + 2.38, .95, "RIBBED", srgb(58, 58, 62)); ribs(w, a, b, f + 3.40, f + 2.38, .95, 22, srgb(58, 58, 62)); S(t, w.r(a, b, f + 2.11, f + 2.385, .962))
    w.b("PAINT", 3.60, 7.24, f + 3.02, f + 4.16, .02, .11, srgb(150, 140, 136), bottom=True); S("CGSIGN", w.r(3.62, 7.22, f + 3.035, f + 4.145, .115)); w.b("PAINT", 3.84, 6.70, f + 2.80, f + 3.00, -.02, .05, DOORRED, bottom=True); S("FUSE", w.r(3.90, 6.66, f + 2.815, f + 2.985, .056))
    S("OPENNEON", w.r(1.15, 1.80, f + 1.76, f + 2.085, -.24)); S("FLYERS", w.r(7.50, 8.30, f + .82, f + 1.22, -.24), sub=(0, 0, .9, .5)); S("FLYERS", w.r(9.20, 9.60, f + .82, f + 1.25, -.24), sub=(.5, .4, .8, 1)); tube("METAL", w.p(3.50, f + 4.10, .05), w.p(3.50, f + 2.9, .05), .02, .02, 4, GALV)
    OBJ = "HawCommon_Interior"                          # warm coffeehouse: back bar, pastry case, art wall, mismatched tables
    r = room((RING_B[2][0] + .3, -177.3), (RING_B[3][0] - .3, -177.3), 177.3 - 167.3 - .18, f, f + 3.45, "FLOORW", srgb(214, 168, 118), srgb(190, 140, 100), srgb(190, 172, 150)); D = r.L
    S("CAFE", r.r(0, D, f + .9, f + 3.42, .02)); r.q("WALNUT", 0, D, f, f + .9, .02, WAL); counter(r, 1.4, 8.2, 1.35, 2.10, f, 1.05, col=srgb(150, 92, 56)); S("PASTRY", r.r(4.4, 7.9, f + 1.11, f + 1.66, 1.95)); glass(r.r(4.3, 8.0, f + 1.10, f + 1.72, 2.06), r.n); r.b("PAINT", 4.3, 8.0, f + 1.70, f + 1.74, 1.4, 2.08, CHAR)
    r.b("METAL", 2.0, 3.1, f + 1.10, f + 1.62, 1.45, 1.95, CHROME); [tube("PAINT", r.p(2.25 + .3 * k, f + 1.62, 1.7), r.p(2.25 + .3 * k, f + 1.74, 1.7), .06, .07, 6, OFFWHITE, True) for k in range(3)]
    for u in (3.35, 3.68): p = r.p(u, f + 1.10, 1.7); tube("PAINT", p, p + UP * .30, .09, .08, 7, CHAR); tube("METAL", p + UP * .30, p + UP * .52, .05, .10, 7, srgb(120, 84, 54), True)      # grinders, then the house-coffee urns
    for u in (.55, .95): p = r.p(u, f + .92, .35); tube("METAL", p, p + UP * .46, .15, .15, 8, CHROME, True); tube("PAINT", p + UP * .46, p + UP * .52, .06, .04, 6, BLACK, True)
    for q in (Wall(r.xz(0, 9.6), r.xz(0, 2.6)), Wall(r.xz(D, 2.6), r.xz(D, 9.6))): S("ART", q.r(.3, 6.7, f + 1.15, f + 2.25, .02))
    for u, e, k in ((1.5, 8.6, 0), (3.1, 7.3, 1), (1.3, 5.6, 2), (8.5, 8.6, 1), (8.7, 6.7, 0), (7.2, 5.2, 2), (3.3, 5.2, 0), (5.3, 4.6, 1)):
        x, z = r.xz(u, e); table(x, z, f, .36, (WAL, srgb(70, 110, 120), srgb(170, 60, 46))[k]); [chair(x + s * .62, z, f, s * -math.pi / 2, (RATTAN, CHAR, WAL)[k], WAL) for s in (-1, 1)]; tube("PAINT", (x + .1, f + .74, z), (x + .1, f + .84, z), .045, .05, 6, OFFWHITE, True)
    for u in (1.5, 3.2, 4.9, 6.6, 8.4): x, z = r.xz(u, 3.4 if u in (3.2, 6.6) else 6.9); pendant(x, f + 2.35, z, f + 3.45, srgb(170, 54, 40), .19)


# ------------------------------------------------------------------------------------------------ 4325-4337: the orange cottage court, 1938
CX0, CX1, CZ0, CZ1 = 359.00, 367.45, RING_C[0][1], RING_C[3][1]
C_EV, C_RG, C_ZR = FC + 2.55, FC + 5.20, -171.35        # eaves, ridge height, and where the front ridge runs


def build_4325():
    global OBJ
    OBJ = "HawCommon_Cottages4325"; f = FC; lo = dem_min(RING_C) - .12; E_, R_ = C_EV, C_RG; tri = lambda w, pts, c=CEDAR: T("LAPW", [w.p(u, v) for u, v in pts], c, w.n)

    def shingle(pts): T("SHINGLE", pts, ROOFC, UP)

    def rake(p, q, n):                                  # white barge board under a gable edge
        p, q = V(*p), V(*q); T("PAINT", [p - UP * .20, q - UP * .20, q + UP * .03, p + UP * .03], TRIMW, n)
    # Hawthorne front, west to east: small gabled bay, recessed porch with door and casements, tall gabled bay with the picture window
    gw, mid, ge = Wall((CX0, CZ1 - .26), (361.15, CZ1 - .26)), Wall((361.15, -168.72), (363.40, -168.72)), Wall((363.40, CZ1 + .01), (CX1, CZ1 + .01))
    hw, hm, he = (.55, 1.55, f + .95, f + 2.25), (.98, 2.20, f + .78, f + 2.28), (1.22, 2.86, f + .78, f + 2.32)
    gw.skin("LAPW", 0, gw.L, lo, E_, [hw], 0, CEDAR); tri(gw, [(0, E_), (2.15, E_), (1.08, f + 3.52)]); mid.skin("LAPW", 0, mid.L, lo, E_, [hm], 0, CEDAR); ge.skin("LAPW", 0, ge.L, lo, E_, [he], 0, CEDAR); tri(ge, [(0, E_), (4.05, E_), (2.02, f + 4.70)])
    lit(gw, hw, .08, "COTT1", (), (), TRIMW, "PAINT", TRIMW); S("LATTICE", gw.r(.60, 1.50, f + 1.0, f + 2.2, -.05)); lit(mid, hm, .08, "COTT0", (1.59,), (), TRIMW, "PAINT", TRIMW, t=.09); lit(ge, he, .10, "COTT0", (), (), TRIMW, "PAINT", TRIMW, t=.10); S("FLYERS", ge.r(1.4, 2.7, f + .84, f + 1.2, -.20), mul(WHITE, .8), (0, 0, .5, .3))
    for w, h in ((gw, hw), (mid, hm), (ge, he)):
        for a, b, c, d in ((h[0] - .09, h[1] + .09, h[3], h[3] + .11), (h[0] - .09, h[1] + .09, h[2] - .10, h[2]), (h[0] - .09, h[0], h[2], h[3]), (h[1], h[1] + .09, h[2], h[3])): w.b("PAINT", a, b, c, d, 0, .035, TRIMW)
    ge.b("PAINT", 1.68, 2.40, f + 3.28, f + 4.42, 0, .04, TRIMW); S("BLINDS", ge.r(1.77, 2.31, f + 3.37, f + 4.33, .045), mul(WHITE, .5)); ge.b("PAINT", 1.77, 2.31, f + 3.83, f + 3.88, .04, .055, TRIMW)
    mid.b("WOOD", .05, .88, f + .02, f + 2.12, 0, .05, srgb(86, 62, 48)); [mid.b("WOOD", a, a + .30, f + b, f + b + .5, .05, .07, srgb(70, 50, 38)) for a in (.13, .50) for b in (.2, .85, 1.5)]
    for a, b in ((Wall((361.15, CZ1 - .26), (361.15, -168.72)), 1), (Wall((363.40, -168.72), (363.40, CZ1 + .01)), 1)): a.q("LAPW", 0, a.L, lo, E_, 0, mul(CEDAR, .92))
    flat("FLAG", 361.15, 363.40, -168.72, CZ1 - .05, f); apron(Wall((361.15, CZ1 - .05), (363.40, CZ1 - .05)), 0, 1.15, 1.0, 0, f, col=mul(WHITE, .85)); floor_mark(361.15, 363.4, -168.72, CZ1 - .05, f); Wall((361.15, CZ1 - .05), (363.40, CZ1 - .05)).q("STUCCO", 0, 2.25, lo, f, 0, srgb(160, 156, 150))
    for w in (gw, mid, ge): bar(w, [], 0, E_)
    # front block: ridge along the street, two gables breaking forward out of it
    xo, xe = CX0 - .30, CX1 + .32; zf, zb = C_ZR + 3.10, C_ZR - 3.10; shingle([(xo, E_, zf), (xe, E_, zf), (xe, R_, C_ZR), (xo, R_, C_ZR)]); shingle([(xo, E_, zb), (xe, E_, zb), (xe, R_, C_ZR), (xo, R_, C_ZR)]); k = (R_ - E_) / 3.10
    for xr, h, pk, zo in ((360.08, 1.35, f + 3.60, CZ1 - .02), (365.42, 2.34, f + 4.86, CZ1 + .28)):
        zi = zf - (pk - E_) / k
        for s in (-1, 1): shingle([(xr, pk, zo), (xr, pk, zi), (xr + s * h, E_, zf), (xr + s * h, E_, zo)]); rake((xr + s * h, E_, zo), (xr, pk, zo), (0, 0, 1)); T("PAINT", [(xr, pk - .05, zo), (xr + s * h, E_ - .05, zo), (xr + s * h, E_ - .05, zf), (xr, pk - .05, zf - .2)], srgb(200, 190, 176), (-s, -1.5, 0))
    T("PAINT", [(361.3, E_ - .12, zf), (363.2, E_ - .12, zf), (363.2, E_ + .03, zf), (361.3, E_ + .03, zf)], TRIMW, (0, 0, 1)); T("PAINT", [(361.15, E_ - .02, zf), (363.4, E_ - .02, zf), (363.4, E_ - .02, -168.72), (361.15, E_ - .02, -168.72)], OFFWHITE, -UP)
    west, east, north = Wall((CX0, CZ0), (CX0, CZ1 - .26)), Wall((CX1, CZ1 + .01), (CX1, CZ0)), Wall((CX1, CZ0), (CX0, CZ0))
    for w, x, n in ((west, CX0, (-1, 0, 0)), (east, CX1, (1, 0, 0))): T("LAPW", [(x, E_, zf - .4), (x, E_, zb), (x, R_ - .1, C_ZR)], CEDAR, n); rake((x + n[0] * .31, E_, zf), (x + n[0] * .31, R_, C_ZR), n); rake((x + n[0] * .31, E_, zb), (x + n[0] * .31, R_, C_ZR), n)
    for x in (361.0, 362.0, 364.4): T("PAINT", [(x - .30, R_ - 1.10 * k + .06, C_ZR - 1.10), (x + .30, R_ - 1.10 * k + .06, C_ZR - 1.10), (x + .30, R_ - 1.95 * k + .06, C_ZR - 1.95), (x - .30, R_ - 1.95 * k + .06, C_ZR - 1.95)], BLACK, UP)
    # long rear wing: ridge north to south, three full gables to the east court and two dormer-sized ones to the west
    xr = 363.0; zs, zn = zb + 1.2, CZ0 - .28; shingle([(xo, E_, zs), (xo, E_, zn), (xr, R_, zn), (xr, R_, zs)]); shingle([(xe, E_, zs), (xe, E_, zn), (xr, R_, zn), (xr, R_, zs)])
    G, gl = (-176.9, -186.3, -196.2), []
    eh = [(CZ1 - zc + s - .55, CZ1 - zc + s + .55, f + .85, f + 2.15) for zc in G for s in (-1.25, 1.25)]; ed = [(CZ1 + 181.6 - .5, CZ1 + 181.6 + .5), (CZ1 + 191.25 - .5, CZ1 + 191.25 + .5)]
    east.skin("LAPW", 0, east.L, lo, E_, eh, 0, CEDAR); wh = [(u, u + 1.05, f + .95, f + 2.15) for u in (4.5, 9.2, 15.4, 20.0, 25.0)]; west.skin("LAPW", 0, west.L, lo, E_, wh, 0, CEDAR); north.skin("LAPW", 0, north.L, lo, E_, [], 0, CEDAR); T("LAPW", [(CX1, E_, CZ0), (CX0, E_, CZ0), (xr, R_ - .1, CZ0)], CEDAR, (0, 0, -1))
    for i, h in enumerate(eh): lit(east, h, .07, ("COTT0", "BLINDS", "COTT1")[i % 3], (), ((h[2] + h[3]) / 2,), TRIMW, "PAINT", TRIMW, k=(1, .6, .8)[i % 3]); east.b("PAINT", h[0] - .08, h[1] + .08, h[3], h[3] + .10, 0, .03, TRIMW)
    for i, h in enumerate(wh): lit(west, h, .07, ("BLINDS", "COTT1")[i % 2], (), ((h[2] + h[3]) / 2,), TRIMW, "PAINT", TRIMW, k=(.6, .9)[i % 2])
    for a, b in ed: east.b("PAINT", a, b, f + .1, f + 2.15, 0, .05, TRIMW); box("STUCCO", (CX1 + .55, f - .12, -((a + b) / 2) + CZ1), (1.1, .44, 1.3), srgb(160, 156, 150)); mark("FLOOR", (CX1 + .55, f - .05, -((a + b) / 2) + CZ1), None, (1.1, .30, 1.3))
    for zc in G:
        for s in (-1, 1): shingle([(xr, R_, zc), (xe + .03, R_, zc), (xe + .03, E_, zc + s * 3.7)]); rake((xe + .03, E_, zc + s * 3.7), (xe + .03, R_, zc), (1, 0, 0))
        T("LAPW", [(CX1 + .005, E_, zc + 3.55), (CX1 + .005, E_, zc - 3.55), (CX1 + .005, R_ - .1, zc)], CEDAR, (1, 0, 0)); east.b("PAINT", CZ1 - zc - .22, CZ1 - zc + .22, f + 3.35, f + 4.15, 0, .05, TRIMW)
    for zc in (-181.0, -191.9):
        h, pk = 1.9, E_ + 1.30; xi = xo + (pk - E_) * (xr - xo) / (R_ - E_)
        for s in (-1, 1): shingle([(xi, pk, zc), (xo - .03, pk, zc), (xo - .03, E_, zc + s * h)]); rake((xo - .03, E_, zc + s * h), (xo - .03, pk, zc), (-1, 0, 0))
        T("LAPW", [(CX0 - .005, E_, zc - h + .15), (CX0 - .005, E_, zc + h - .15), (CX0 - .005, pk - .1, zc)], CEDAR, (-1, 0, 0))
    for w in (west, east, north): bar(w, [], 0, E_)
    for s in (-1, 1): a = (xr + s * 4.4, E_, zn); rake(a, (xr, R_, zn), (0, 0, -1))
    slab4("FLOOR", (xo, E_, zs), (xo, E_, zn), (xr, R_, zn), (xr, R_, zs)); slab4("FLOOR", (xe, E_, zs), (xe, E_, zn), (xr, R_, zn), (xr, R_, zs)); slab4("FLOOR", (xo, E_, zf), (xe, E_, zf), (xe, R_, C_ZR), (xo, R_, C_ZR))
    for z in (-175.2, -179.6, -184.0, -189.6, -194.1, -198.8): pipe(xr + .7, z, R_ - .55, .45, .07)
    skirt([(CX0, CZ0), (CX0, CZ1 - .26), (361.15, CZ1 - .26), (361.15, CZ1 - .06), (363.4, CZ1 - .06), (363.4, CZ1 + .01), (CX1, CZ1 + .01), (CX1, CZ0)], lo + .01)


# ------------------------------------------------------------------------------------------------ 4343: Steely's, blue split-face block, 1997
DX0, DX1, DZ1 = RING_D[4][0], RING_D[5][0], RING_D[4][1]; DZR, DXE, DZ0 = RING_D[3][1], RING_D[1][0], RING_D[1][1]     # main rear wall, the narrow rear leg
DF, DW = Wall(RING_D[4], RING_D[5]), Wall(RING_D[3], RING_D[4])
D_DOOR = (7.28, 8.42)


def build_4343():
    global OBJ
    OBJ = "HawCommon_Pub4343"; f = FD; lo = dem_min(RING_D) - .12; top = D_TOP - .06; w = DF; d = .70
    hs = [(1.18 + 1.0 * k, 1.82 + 1.0 * k, f + .55, f + 2.72) for k in range(6)] + [(7.18, 8.52, lo, f + 2.72), (8.86, 9.50, f + .55, f + 2.72), (9.86, 10.50, f + .55, f + 2.72)]; w.skin("CMU", 0, w.L, lo, top, hs, 0, BLUE)
    for i, h in enumerate(hs):
        if i == 6: continue
        w.reveal("CMU", h, .22, BLUE); frame(w, h, -.22, (), (f + 2.05,), BLACK, .05)
    h = hs[6]; w.reveal("CMU", h, d, BLUE, sill=False); apron(w, h[0], h[1], .35, -d, f, col=mul(WHITE, .85)); frame(w, (h[0], h[1], f, f + 2.72), -d, (), (), BLACK, .07, door=(*D_DOOR, f + 2.25), both=True); leaf(w, D_DOOR[0] + .03, -d, 1.05, f, BLACK, hgt=2.22)
    for a, b in ((0, h[0]), (h[1], w.L)): solid(w, a, b, Y_SKIRT, D_TOP, -.28, .03)
    solid(w, h[0], h[1], f + 2.3, D_TOP, -d, .03)
    e1, n2, e2, n1 = Wall(RING_D[5], RING_D[0]), Wall(RING_D[0], RING_D[1]), Wall(RING_D[1], RING_D[2]), Wall(RING_D[2], RING_D[3])
    dh = [(13.6, 16.0, f + 1.15, f + 2.35)]; DW.skin("BLOCK", 0, DW.L, lo, top, dh, 0, BLUE); lit(DW, dh[0], .12, "PUB", (14.8,), (), BLACK, "BLOCK", BLUE, (.1, .25, .5, .85)); DW.b("PAINT", 3.4, 4.4, f, f + 2.2, 0, .05, CHAR); DW.b("PAINT", 9.1, 10.1, f, f + 2.2, 0, .05, CHAR)
    for v in (1.35, 1.75, 2.05): tube("METAL", DW.p(17.0, f + v, .10), DW.p(21.6, f + v, .10), .025, .025, 4, BLACK)
    for u in (17.0, 18.5, 20.1, 21.6): tube("METAL", DW.p(u, f + 1.3, .10), DW.p(u, f + 2.5, .10), .02, .02, 4, BLACK)
    e1.skin("BLOCK", 0, 3.2, lo, top, [], 0, BLUE); e1.skin("BLOCK", 3.2, e1.L, lo, top, [], 0, CREAM)
    for s in (n2, e2, n1): s.skin("BLOCK", 0, s.L, lo, top, [], 0, CREAM)
    n1.b("PAINT", 1.2, 2.2, f, f + 2.2, 0, .05, CHAR)
    for s in (e1, n2, e2, n1, DW): bar(s, [], 0, D_TOP)
    for s, a, b in ((DF, 1, 1), (e1, 1, 1), (n2, 1, 1), (e2, 1, -1), (n1, -1, 1), (DW, 1, 1)): cap(s, D_TOP, .24, srgb(44, 84, 160) if s is DF else GALV, a, b, D_ROOF, srgb(216, 206, 190))
    skirt(RING_D, lo + .01); roof(DX0 + .2, DX1 - .1, DZR + .2, DZ1 - .2, D_ROOF, TANROOF); roof(DXE + .1, DX1 - .1, DZ0 + .2, DZR + .21, D_ROOF, TANROOF)
    vent(383.2, -182.6, D_ROOF, 2.0, 1.4, .95, srgb(206, 206, 198), True); vent(378.1, -176.9, D_ROOF, .9, 1.2, .9, srgb(206, 206, 198)); box("METAL", (378.1, D_ROOF + .55, -179.2), (.62, .5, 3.4), GALV); [box("METAL", (378.1, D_ROOF + .14, z), (1.6, .10, .10), GREYST) for z in (-178.0, -179.2, -180.4)]
    for x, z, r, h in ((378.1, -182.7, .42, .55), (377.6, -188.8, .28, .45)): tube("METAL", (x, D_ROOF, z), (x, D_ROOF + h * .5, z), r * .6, r * .6, 7, GALV); tube("METAL", (x, D_ROOF + h * .5, z), (x, D_ROOF + h, z), r, r * .55, 8, GALV, True)
    for x, z in ((381.1, -185.6), (380.8, -184.2), (385.1, -184.9), (385.3, -189.0), (384.6, -187.1)): pipe(x, z, D_ROOF - .02, .5, .10)
    OBJ = "HawCommon_Signage"; blade(w, 6.97, f + 2.92, f + 4.12, .22, 2.62, "STEELY", col=srgb(34, 44, 86), th=.16); tube("STEEL", w.p(6.97, D_TOP + .05, -.1), w.p(6.97, f + 4.14, 2.3), .012, .012, 3, BLACK)
    for u in (6.6, 7.34): tube("PAINT", w.p(u, f + 4.3, 1.2), w.p(6.97 + (u - 6.97) * .5, f + 4.2, 1.35), .06, .09, 5, GREYST, True)
    OBJ = "HawCommon_Interior"                          # tavern: back bar with taps and screens, red booths along the east wall, high tables
    r = room((DX0 + .3, -177.6), (DX1 - .3, -177.6), 177.6 - 167.36 - .25, f, f + 3.3, "FLOORC", srgb(196, 150, 104), srgb(150, 130, 112), srgb(140, 120, 104)); S("PUB", r.r(0, r.L, f + .6, f + 3.28, .02)); counter(r, .9, 7.6, 1.5, 2.2, f, 1.08, col=srgb(150, 78, 48), top=srgb(214, 160, 100)); [stool(*r.xz(1.5 + .95 * i, 2.75), f, back=0) for i in range(6)]
    for i in range(3):
        x, z = r.xz(9.35, 3.1 + 2.15 * i); box("WOOD", (x, f + .74, z), (1.35, .06, .72), srgb(214, 160, 100), skip=""); tube("PAINT", (x, f, z), (x, f + .72, z), .05, .05, 4, BLACK); mark("PROP", (x, f + .4, z), None, (1.4, .8, 2.0))
        for s in (-1, 1): box("PAINT", (x, f + .24, z + s * .68), (1.4, .48, .50), srgb(128, 26, 38)); box("PAINT", (x, f + .80, z + s * .96), (1.4, .66, .12), srgb(140, 28, 42))
    for u, e in ((1.7, 7.6), (4.4, 5.4), (4.6, 8.2)): x, z = r.xz(u, e); box("WOOD", (x, f + 1.02, z), (1.3, .06, .75), srgb(214, 160, 100), skip=""); tube("PAINT", (x, f, z), (x, f + 1.0, z), .05, .05, 4, BLACK); mark("PROP", (x, f + .5, z), None, (1.3, 1.0, .75)); [stool(x + a, z + b, f, back=0 if b > 0 else math.pi) for a, b in ((-.35, .62), (.35, .62), (-.35, -.62), (.35, -.62))]
    for u, e in ((1.7, 7.6), (4.4, 5.4), (4.6, 8.2), (9.3, 3.1), (9.3, 5.25), (9.3, 7.4), (2.4, 2.2), (5.6, 2.2)): x, z = r.xz(u, e); pendant(x, f + 2.30, z, f + 3.3, srgb(226, 190, 110), .20)
    tube("METAL", r.p(.1, f + 2.98, 4.2), r.p(r.L - .1, f + 2.98, 4.2), .20, .20, 9, GALV); [tube("METAL", r.p(u, f + 2.98, 4.2), r.p(u + .05, f + 2.98, 4.2), .22, .22, 9, GREYST) for u in (2.2, 4.6, 7.0, 9.4)]; [box("METAL", r.p(u, f + 2.86, 4.42), (.55, .16, .06), OFFWHITE) for u in (3.4, 5.8, 8.2)]      # spiral duct with its registers
    for u in (2.6, 7.6): q = r.p(u, f + 2.35, 8.9); S("TV", [q + V(-.55, 0, 0), q + V(.55, 0, 0), q + V(.55, .62, -.05), q + V(-.55, .62, -.05)])


# ------------------------------------------------------------------------------------------------ 4351: the glass-block clinic, 1947
E_CH = .95; EX0, EX1, EZ1, EZ0 = RING_E[2][0], RING_E[3][0], RING_E[3][1], RING_E[0][1]
EF, EC = Wall(RING_E[2], (EX1 - E_CH, EZ1)), Wall((EX1 - E_CH, EZ1), (EX1, EZ1 - E_CH)); EE, EN, EW = Wall((EX1, EZ1 - E_CH), RING_E[0]), Wall(RING_E[0], RING_E[1]), Wall(RING_E[1], RING_E[2])
E_DOOR = (7.24, 8.26)


def octagon(w, u, v, r, region):
    """Eight-sided window in a brick surround."""
    P = lambda s, d: [w.p(u + s * math.cos(a), v + s * math.sin(a), d) for a in (np.arange(8) + .5) * math.pi / 4]; A, B, C = P(r + .20, .035), P(r, .035), P(r - .09, .02)
    for i in range(8): j = (i + 1) % 8; T("BRICK", [A[i], A[j], B[j], B[i]], mul(DGREEN, .85), w.n); T("PAINT", [B[i], B[j], C[j], C[i]], TRIMW, w.n); T("BRICK", [P(r + .20, 0)[i], P(r + .20, 0)[j], A[j], A[i]], DGREEN)
    (x, y, W, H) = REGIONS[region][1]; emit("HC_Interior", C, [((x + W * (.5 + .3 * math.cos(a))) / N, 1 - (y + H * (.45 - .3 * math.sin(a))) / N) for a in (np.arange(8) + .5) * math.pi / 4], mul(WHITE, .8)); w.b("PAINT", u - r * .9, u + r * .9, v - .02, v + .02, .02, .04, TRIMW)


def build_4351():
    global OBJ
    OBJ = "HawCommon_Clinic4351"; f = FE; lo = dem_min(RING_E) - .12; top = E_TOP - .08; w = EF; band = lambda s, a, b, v=2.62: s.b("BRICK", a, b, f + v, f + v + .17, 0, .018, DBAND)
    bay = (5.92, 8.48, lo, f + 2.78); hs = [(.72, 1.50, f + .80, f + 2.45), (1.92, 3.02, f + .72, f + 1.08), (3.70, 4.72, f + .68, f + 2.45), bay]; w.skin("BRICK", 0, w.L, lo, top, hs, 0, DGREEN)
    for h in (hs[0], hs[2]): lit(w, h, .12, "CLINIC", (), ((h[2] + h[3]) / 2,), TRIMW, "PAINT", DBAND, (.36, .3, .48, .85)); w.b("BRICK", h[0] - .06, h[1] + .06, h[2] - .09, h[2], 0, .06, mul(DGREEN, .7)); band(w, h[0] - .15, h[1] + .15, 2.45)
    w.reveal("PAINT", hs[1], .10, DBAND); S("GBLK", w.r(*hs[1], -.10), sub=(0, 0, 1, .22)); w.b("BRICK", 1.86, 3.08, f + .63, f + .72, 0, .06, mul(DGREEN, .7)); octagon(w, 2.45, f + 1.92, .27, "CLINIC"); octagon(w, 9.55, f + 1.92, .36, "CLINIC")
    # stucco entry slab, taller than the brick, with the curved glass-block window sweeping back to the door
    w.b("STUCCO", 5.72, 5.92, lo, f + 4.20, 0, .07, STONE); w.b("STUCCO", 8.48, 8.68, lo, f + 4.20, 0, .07, STONE); w.b("STUCCO", 5.92, 8.48, f + 2.78, f + 4.20, 0, .07, STONE, bottom=True); w.b("PAINT", 5.68, 8.72, f + 4.20, f + 4.32, -.9, .10, COPING)
    for u, o in ((5.72, -w.u), (8.68, w.u)): T("STUCCO", [w.p(u, top, 0), w.p(u, top, -.9), w.p(u, f + 4.2, -.9), w.p(u, f + 4.2, 0)], STONE, o)
    T("STUCCO", [w.p(5.72, top, -.9), w.p(8.68, top, -.9), w.p(8.68, f + 4.2, -.9), w.p(5.72, f + 4.2, -.9)], STONE, -w.n); d = .62; w.reveal("STUCCO", bay, d, STONE, sill=False); pts = [(5.92, -.03), (6.36, -.06), (6.76, -.20), (7.02, -.42), (7.10, -d)]
    for k, ((a, p), (b, q)) in enumerate(zip(pts, pts[1:])):
        S("GBLK", [w.p(a, f + .58, p), w.p(b, f + .58, q), w.p(b, f + 2.68, q), w.p(a, f + 2.68, p)], sub=(k / 4, 0, (k + 1) / 4, .95)); T("BRICK", [w.p(a, lo, p), w.p(b, lo, q), w.p(b, f + .50, q), w.p(a, f + .50, p)], DGREEN); T("PAINT", [w.p(a, f + .50, p + .04), w.p(b, f + .50, q + .04), w.p(b, f + .58, q + .04), w.p(a, f + .58, p + .04)], mul(DGREEN, .7), w.n)
    w.q("PAINT", 7.10, bay[1], f + 2.68, f + 2.78, -d, TRIMW); frame(w, (7.12, bay[1], f, f + 2.68), -d, (), (), TRIMW, .09, door=(*E_DOOR, f + 2.18), both=True); leaf(w, E_DOOR[0] + .03, -d, .92, f, TRIMW, hgt=2.15); S("N4351", w.r(7.45, 8.05, f + 2.32, f + 2.54, -d + .012)); apron(w, bay[0] + 1.15, bay[1], 1.0, -d, f)
    for a, b in ((0, 7.10), (bay[1], w.L)): solid(w, a, b, Y_SKIRT, E_TOP, -.28, .05)
    solid(w, 7.10, bay[1], f + 2.3, E_TOP, -d, .05); bar(EC, [], 0, E_TOP)
    ch = (.17, EC.L - .17, f + .48, f + 2.58); EC.skin("BRICK", 0, EC.L, lo, top, [ch], 0, DGREEN); EC.reveal("PAINT", ch, .09, DGREEN); m = EC.L / 2
    for a, b, p, q, s in ((ch[0], m - .17, -.09, .02, 0), (m - .17, m + .17, .02, .02, 1), (m + .17, ch[1], .02, -.09, 2)): S("GBLK", [EC.p(a, ch[2], p), EC.p(b, ch[2], q), EC.p(b, ch[3], q), EC.p(a, ch[3], p)], sub=(s / 3, 0, (s + 1) / 3, .95))
    EC.b("BRICK", .10, EC.L - .10, f + .38, f + .48, 0, .10, mul(DGREEN, .7)); band(EC, 0, EC.L, 2.60)
    # 44th Avenue flank: black soldier band, seven black windows, downspout, pipe rail
    uh = [(1.55, 2.65), (5.1, 6.15), (8.1, 9.35), (12.2, 13.35), (16.0, 17.05), (18.6, 19.55), (20.5, 21.4)]; eh = [(a, b, f + .75, f + 2.60) for a, b in uh]; EE.skin("BRICK", 0, EE.L, lo, top, eh, 0, DGREEN); band(EE, 0, EE.L, 2.60)
    for i, h in enumerate(eh): lit(EE, h, .14, "BLINDS" if i % 3 else "CLINIC", (), (), DBAND, "PAINT", DBAND, (.35, .2, .6, .9) if i % 3 == 0 else (0, 0, 1, 1), (.8, .5, .7)[i % 3], t=.08)
    EE.b("METAL", 10.75, 11.05, f + 3.02, f + 3.24, 0, .16, DGREEN); tube("METAL", EE.p(10.9, lo + .3, .08), EE.p(10.9, f + 3.05, .08), .05, .05, 5, DGREEN); tube("METAL", EE.p(3.2, f + .42, .05), EE.p(17.3, f + .42, .05), .035, .035, 4, DGREEN); tube("METAL", EE.p(17.3, f + .42, .05), EE.p(22.6, f + .58, .05), .035, .035, 4, DGREEN)
    nh = [(1.35, 2.50, f + .85, f + 2.15), (3.55, 4.40, f + 1.20, f + 2.15), (5.10, 5.72, f + .75, f + 2.15), (7.60, 8.35, f + 1.20, f + 2.15)]; EN.skin("BRICK", 0, EN.L, lo, top, nh, 0, DGREEN); EN.b("PAINT", 9.35, 10.25, f - .05, f + 2.10, 0, .05, srgb(214, 222, 222)); EN.b("METAL", 10.75, 11.35, f + .85, f + 1.95, 0, .18, GREYST); tube("METAL", EN.p(11.05, f + 1.95, .1), EN.p(11.05, E_TOP + .9, .1), .035, .035, 4, GALV); S("CLINICP", EN.r(.25, 1.95, f + 2.45, f + 3.35, .02))
    for h in nh: lit(EN, h, .10, "BLINDS", (), ((h[2] + h[3]) / 2,), TRIMW, "PAINT", TRIMW, k=.5)
    EW.skin("BRICK", 0, EW.L, lo, top, [], 0, DGREEN); [bar(s, [], 0, E_TOP) for s in (EE, EN, EW)]; skirt([RING_E[1], RING_E[2], (EX1 - E_CH, EZ1), (EX1, EZ1 - E_CH), RING_E[0]], lo + .01, .02)
    for s, a, b in ((EF, 1, .414), (EC, .414, .414), (EE, .414, 1), (EN, 1, 1), (EW, 1, 1)): cap(s, E_TOP, .24, COPING, a, b, E_ROOF, h=.16)
    q = [(EX0 + .25, EZ1 - .2), (EX1 - 1.05, EZ1 - .2), (EX1 - .2, EZ1 - 1.05), (RING_E[0][0] - .25, EZ0 + .2), (RING_E[1][0] + .25, EZ0 + .2)]; T("MEMB", [(x, E_ROOF, z) for x, z in q], WHITE, UP); floor_mark(EX0, EX1, EZ0, EZ1, E_ROOF)
    for x in (392.9, 395.9):
        for z in (-186.0, -181.3, -176.8): box("METAL", (x, E_ROOF + .14, z), (1.35, .26, 1.1), OFFWHITE); T("PAINT", [(x - .58, E_ROOF + .285, z + .45), (x + .58, E_ROOF + .285, z + .45), (x + .58, E_ROOF + .285, z - .45), (x - .58, E_ROOF + .285, z - .45)], srgb(60, 66, 74), UP)
        vent(x, -179.0, E_ROOF, 1.6, 1.2, .95, srgb(190, 180, 166), True)
    OBJ = "HawCommon_Signage"; blade(w, 5.62, f + 2.95, f + 4.45, .15, 2.45, "CHIRO", col=srgb(206, 196, 176), th=.34); tube("STEEL", w.p(6.9, f + 4.25, .07), w.p(5.62, f + 4.47, 1.6), .012, .012, 3, BLACK)
    OBJ = "HawCommon_Interior"                          # waiting room: peach walls, reception window, blinds
    r = room((EX0 + .3, -174.0), (EX1 - .9, -174.0), 174.0 - 167.5 - .30, f, f + 2.95, "FLOORC", srgb(232, 196, 160), srgb(110, 104, 92), srgb(236, 230, 220)); S("CLINIC", r.r(1.0, 11.0, f + .02, f + 2.60, .02)); counter(r, 1.4, 3.9, 1.6, 2.2, f, 1.08, col=srgb(196, 120, 80))
    for u in (5.2, 5.9, 6.6, 9.6, 10.3): chair(*r.xz(u, .55), f, 0, srgb(150, 96, 62), CHAR)
    for u in (3.5, 7.0, 10.0): a = r.p(u, f + 2.88, 2.6); tube("PAINT", a - V(.6, 0, 0), a + V(.6, 0, 0), .05, .05, 4, sw="white")


# ------------------------------------------------------------------------------------------------ 4300-4316: Taborly Wines, Hawthorne Cannabis, Barberworks, 1952
FN, FWW, FSS, FEE = Wall(RING_F[0], RING_F[1]), Wall(RING_F[1], RING_F[2]), Wall(RING_F[2], RING_F[3]), Wall(RING_F[3], RING_F[0])
F_SHOP = [(F1, (.55, 3.10), (3.24, 4.26)), (F2, (6.10, 9.14), (4.92, 5.94)), (F3, (9.82, 12.34), (12.46, 13.48))]      # floor, window, door; east to west as read from Hawthorne
F_WRAP = 5.05                                           # how far the awning returns along 43rd


def build_4300():
    global OBJ
    OBJ = "HawCommon_Shops4300"; w = FN; lo = dem_min(RING_F) - .12; top = F_TOP - .06; hd = FF + 2.36; hs = []
    for f, a, d in F_SHOP: hs += [(*a, f + .56, hd), (*d, lo, hd)]
    hs.append((13.62, 14.55, F3 + .56, hd)); w.skin("BRICK", 0, w.L, lo, FF + 2.60, hs, 0, REDBRICK); w.skin("STUCCO", 0, w.L, FF + 2.60, top, [], 0, PALE)
    for f, a, d in F_SHOP:
        h = (*a, f + .56, hd); w.reveal("PAINT", h, .10, TRIMW); n = 3 if a[1] - a[0] > 2.8 else 2; frame(w, h, -.10, [a[0] + (a[1] - a[0]) * k / n for k in range(1, n)], (), TRIMW, .07); w.b("PAVER", a[0] - .03, a[1] + .03, f + .49, f + .56, -.05, .05, mul(REDBRICK, .8))
        h = (*d, lo, hd); w.reveal("PAINT", h, .42, TRIMW, sill=False); apron(w, *d, .30, -.42, f, col=mul(WHITE, .85)); frame(w, (*d, f, hd), -.42, (), (), TRIMW, .07, door=(d[0] + .06, d[1] - .06, f + 2.10), both=True); leaf(w, d[0] + .09, -.42, d[1] - d[0] - .16, f, TRIMW if f != F3 else CHAR, hgt=2.08)
    h = hs[-1]; w.reveal("PAINT", h, .10, TRIMW); frame(w, h, -.10, (), (), TRIMW, .07); bar(w, [d for _, _, d in F_SHOP], hd, F_TOP)
    # 43rd Avenue flank: brick and two shop windows under the returned awning, then pale painted block with a dark door behind the hedge
    v = FWW; wh = [(.95, 2.85, F3 + .56, hd), (3.15, 4.72, F3 + .56, hd)]; v.skin("BRICK", 0, F_WRAP, lo, FF + 2.60, wh, 0, REDBRICK); v.skin("STUCCO", 0, F_WRAP, FF + 2.60, top, [], 0, PALE); sh = [(12.2, 13.6, FF + 1.25, FF + 2.15)]; v.skin("STUCCO", F_WRAP, v.L, lo, top, sh, 0, PALE)
    for h in wh: v.reveal("PAINT", h, .10, TRIMW); frame(v, h, -.10, (), (), TRIMW, .07)
    lit(v, sh[0], .10, "BARBER", (12.9,), (), TRIMW, "STUCCO", PALE, (.1, .3, .5, .8), .6); v.b("PAINT", 10.55, 11.50, F3, F3 + 2.15, 0, .05, srgb(38, 38, 42)); v.b("PAINT", 10.45, 11.60, F3 + 2.15, F3 + 2.27, 0, .06, TRIMW); bar(v, [], 0, F_TOP)
    for u in (7.2, 7.9): v.b("METAL", u, u + .32, F3 + .9, F3 + 1.45, 0, .14, srgb(190, 194, 190))
    for s in (FSS, FEE): s.skin("STUCCO", 0, s.L, lo, top, [], 0, PALE if s is FEE else srgb(196, 210, 198)); bar(s, [], 0, F_TOP)
    FSS.b("PAINT", 3.0, 4.0, FF - .15, FF + 1.98, 0, .05, CHAR); FSS.b("PAINT", 9.6, 10.6, FF - .1, FF + 2.02, 0, .05, CHAR); skirt(RING_F, lo + .01)
    for s in (FN, FWW, FSS, FEE): cap(s, F_TOP, .24, srgb(214, 216, 212) if s is not FN else CHAR, back=F_ROOF)
    roof(RING_F[1][0], RING_F[0][0] - .2, RING_F[0][1] + .2, RING_F[3][1] - .2, F_ROOF)
    for x, z in ((337.0, -138.5), (338.8, -138.4), (337.9, -139.2), (341.0, -142.8)): pipe(x, z, F_ROOF - .02, .4, .11)
    vent(335.0, -131.6, F_ROOF, 1.2, .9, .4, OFFWHITE); vent(343.0, -131.5, F_ROOF, 1.5, 1.3, .7, GALV, True)
    # one long dark awning that turns the corner; BARBERWORKS is lettered on the 43rd side
    OBJ = "HawCommon_Signage"; ret = Wall(RING_F[1], v.xz(F_WRAP)); pr = [(1.08, FF + 2.08), (1.08, FF + 2.38), (.03, FF + 3.42)]
    for s, e0, e1 in ((w, 0, 1), (ret, 1, 0)): s.run("CANVAS", pr, e0, e1, AWNF); s.run("CANVAS", [(d - .012, y) for d, y in pr[::-1]], e0, e1, mul(AWNF, .55))
    for s, u, o in ((w, 0, -w.u), (ret, ret.L, ret.u)): P = [s.p(u, FF + 2.08, .03), s.p(u, FF + 2.08, 1.08), s.p(u, FF + 2.38, 1.08), s.p(u, FF + 3.42, .03)]; T("CANVAS", P, mul(AWNF, .9), o); T("CANVAS", P, mul(AWNF, .5), -o)
    S("TABORLY", w.r(.75, 2.95, FF + 2.10, FF + 2.37, 1.09)); S("HAWC", w.r(6.30, 8.90, FF + 2.10, FF + 2.37, 1.09)); S("BARBERW", w.r(10.40, 12.60, FF + 2.10, FF + 2.37, 1.09)); S("BARBERW", ret.r(2.55, 4.75, FF + 2.10, FF + 2.37, 1.09))
    blade(w, 4.58, FF + 3.02, FF + 3.82, .55, 1.95, "CANNB", arm=False, th=.20, col=BLACK); [tube("STEEL", w.p(4.58, FF + 3.83, d), w.p(4.58, F_TOP + .75, -.25), .02, .02, 3, BLACK) for d in (.8, 1.7)]; tube("STEEL", w.p(4.58, F_ROOF, -.95), w.p(4.58, F_TOP + .75, -.25), .025, .025, 4, BLACK)
    S("NEON", v.r(3.55, 4.25, F3 + 1.45, F3 + 2.10, -.20)); S("OPENRED", v.r(1.05, 1.85, F3 + 1.35, F3 + 1.72, -.18)); S("OPENNEON", w.r(.85, 1.45, FF + 1.85, FF + 2.15, -.18)); S("FLYERS", w.r(2.0, 2.9, FF + .64, FF + 1.04, -.18), sub=(0, 0, .9, .5)); S("MENU", w.r(4.30, 4.62, FF + 1.15, FF + 1.63, .01))
    OBJ = "HawCommon_Interior"; zb = -138.4; X = lambda u: RING_F[0][0] - u; D = 145.42 - .22 - 138.4; c = FF + 3.0
    f = F1; r = room((X(.25), zb), (X(4.56), zb), D, f, c, "FLOORW", srgb(226, 200, 160), srgb(170, 120, 84), srgb(214, 200, 180)); S("WINE", r.r(0, r.L, f, f + 2.7, .02), sub=(0, 0, .55, 1))           # Taborly: racks on every wall, tasting bar
    for q in (Wall(r.xz(0, D - .2), r.xz(0, 0)), Wall(r.xz(r.L, 0), r.xz(r.L, D - .6))): S("WINE2", q.r(0, q.L, f, f + 2.35, .03))
    counter(r, 1.0, 3.3, 1.5, 2.1, f, 1.08, col=srgb(120, 58, 52)); [stool(*r.xz(1.3 + .85 * i, 2.6), f) for i in range(3)]; [tube("PAINT", r.p(1.3 + .22 * k, f + 1.13, 1.7), r.p(1.3 + .22 * k, f + 1.42, 1.7), .04, .035, 6, (srgb(60, 20, 30), srgb(50, 74, 44))[k % 2], True) for k in range(6)]
    w.b("WOOD", .62, 3.04, f + .50, f + .58, -.62, -.16, srgb(150, 100, 64), bottom=True); WB = [srgb(*q) for q in ((58, 18, 30), (44, 70, 42), (206, 176, 96), (30, 34, 30), (196, 120, 110))]       # the window ledge with this week's bottles
    for k in range(9): bottle(w.p(.74 + .145 * k, f + .58, -.34), WB[k % 5]); bottle(w.p(.80 + .145 * k, f + .58, -.50), WB[(k * 2 + 1) % 5], .32)
    for k in range(4): bottle(w.p(2.10 + .22 * k, f + .58, -.50), WB[(k + 2) % 5], .33)
    for u, v_ in ((3.75, .18), (3.75, .55), (3.25, .18)): box("WOOD", r.p(u, f + v_, 3.5), (.46, .35, .34), srgb(206, 164, 110)); [bottle(r.p(u - .13 + .13 * i, f + v_ + .16, 3.5), WB[i], .30) for i in range(3) if (u, v_) != (3.75, .18)]
    mark("PROP", r.p(3.5, f + .45, 3.5), None, (1.0, .9, .4))
    x, z = r.xz(1.5, 4.6); tube("WOOD", (x, f, z), (x, f + .48, z), .27, .33, 9, srgb(176, 124, 80)); tube("WOOD", (x, f + .48, z), (x, f + .95, z), .33, .27, 9, srgb(176, 124, 80), True); mark("PROP", (x, f + .48, z), None, (.66, .95, .66))
    for u in (1.1, 2.1, 3.1): x, z = r.xz(u, 2.2); pendant(x, f + 2.1, z, c, BRASS, .15)
    f = F2; r = room((X(4.72), zb), (X(9.42), zb), D, f, c, "FLOORC", srgb(216, 220, 204), srgb(190, 180, 166), OFFWHITE); S("CANN", r.r(.2, r.L - .1, f + .2, f + 2.55, .02)); counter(r, .8, 4.2, 1.6, 2.2, f, 1.0, col=srgb(70, 100, 78)); glass(r.r(.9, 4.1, f + .45, f + .98, 2.22), r.n); [pendant(*(lambda q: (q[0], f + 2.2, q[1]))(r.xz(u, 2.6)), c, srgb(60, 96, 70), .17) for u in (1.2, 2.5, 3.8)]
    f = F3; r = room((X(9.56), zb), (X(14.85), zb), D, f, c, "FLOORC", srgb(232, 226, 214), srgb(120, 116, 112), OFFWHITE, sides="l"); S("BARBER", r.r(.2, 5.1, f + .3, f + 2.65, .02))                          # three barber chairs before the mirrors
    for u in (1.1, 2.6, 4.1): x, z = r.xz(u, 1.5); tube("METAL", (x, f, z), (x, f + .42, z), .22, .07, 7, CHROME); box("PAINT", (x, f + .52, z), (.56, .18, .58), srgb(150, 34, 34)); box("PAINT", (x, f + .92, z - .26), (.52, .66, .12), srgb(150, 34, 34)); mark("PROP", (x, f + .55, z), None, (.6, 1.1, .6))
    for u in (1.1, 2.6, 4.1): a = r.p(u, c - .06, 2.2); tube("PAINT", a - V(.5, 0, 0), a + V(.5, 0, 0), .05, .05, 4, sw="white")


# ------------------------------------------------------------------------------------------------ lot, patio, sidewalk
def drape(name, x0, x1, z0, z1, nx, nz, lift, col=WHITE, floor=True):
    """Paving that follows the DEM."""
    xs, zs = np.linspace(x0, x1, nx + 1), np.linspace(z0, z1, nz + 1)
    for a, b in zip(xs, xs[1:]):
        for c, d in zip(zs, zs[1:]):
            p = [(x, dem(x, z) + lift, z) for x, z in ((a, d), (b, d), (b, c), (a, c))]; T(name, p, col, UP)
            if floor: slab4("FLOOR", *p)


def picnic(x, z, yaw=0.0, L=1.85):
    """Cedar picnic table, as on the patio."""
    y = dem(x, z) + .03; R = rot_y(yaw); q = lambda *a: V(x, y, z) + R @ V(*a); box("WOOD", q(0, .74, 0), (L, .05, .74), PICNIC, yaw)
    for s in (-1, 1): box("WOOD", q(0, .44, s * .66), (L, .05, .26), PICNIC, yaw); box("WOOD", q(s * L * .34, .36, 0), (.07, .72, 1.05), mul(PICNIC, .8), yaw, "bt")
    mark("PROP", (x, y + .38, z), R, (L, .78, 1.58))


def redbench(w, u0, u1, y):
    """Common Grounds' red plank bench with its brown arm blocks."""
    for a, b in ((.10, .30), (.33, .53)): w.b("WOOD", u0, u1, y + .40, y + .45, a, b, BENCHRED, bottom=True)
    for a, b in ((.52, .68), (.72, .88)): w.b("WOOD", u0, u1, y + a, y + b, .04, .09, BENCHRED)
    n = max(2, round((u1 - u0) / 1.3))
    for k in range(n + 1):
        u = u0 + .08 + (u1 - u0 - .16) * k / n; w.b("WOOD", u - .05, u + .05, y, y + .41, .12, .50, mul(BENCHRED, .6))
        if k < n: w.b("WOOD", u + .5, u + .72, y + .45, y + .62, .12, .50, srgb(110, 74, 58))
    solid(w, u0, u1, y, y + .88, .03, .55, "PROP")


def bistro(x, z, yaw, col=RATTAN):
    """Small sidewalk table and two chairs set along the wall."""
    y = walk(x, z) + .01; table(x, z, y, .27, srgb(206, 206, 200), .72, 8); [chair(x + s * .52, z, y, -s * math.pi / 2 + yaw, col) for s in (-1, 1)]


def hedge(x0, x1, z0, z1, h, kinds=(0, 1), step=.8, col=WHITE, soil=True):
    """Planting bed with crossed leaf cards."""
    L = max(x1 - x0, z1 - z0); k = max(1, round(L / step))
    if soil: drape("SOIL", x0, x1, z0, z1, 1 if x1 - x0 < z1 - z0 else 2, 1 if x1 - x0 >= z1 - z0 else 3, WALK + .02, floor=False)
    for i in range(k): t = (i + .5) / k; x, z = (x0 + L * t, (z0 + z1) / 2) if x1 - x0 > z1 - z0 else ((x0 + x1) / 2, z0 + L * t); leaves(x, dem(x, z) + WALK - .05, z, .58 * (.9 + .25 * RNG.random()), h * (.8 + .4 * RNG.random()), (kinds[i % len(kinds)], kinds[(i + 1) % len(kinds)]), 3, i * 1.3, col)


def clump(x, z, region, r, h, lift=WALK):
    y = dem(x, z) + lift - .03; S(region, [(x - r, y, z), (x + r, y, z), (x + r, y + h, z), (x - r, y + h, z)]); S(region, [(x, y, z + r), (x, y, z - r), (x, y + h, z - r), (x, y + h, z + r)], mul(WHITE, .9))


def fence(region, x0, x1, z, h, n, post=BLACK, lift=WALK):
    """Cut-out fence panels between real posts, parallel to Hawthorne."""
    xs = np.linspace(x0, x1, n + 1)
    for a, b in zip(xs, xs[1:]): S(region, [(a, dem(a, z) + lift, z), (b, dem(b, z) + lift, z), (b, dem(b, z) + lift + h, z), (a, dem(a, z) + lift + h, z)], sub=(0, 0, min(1, (b - a) / (h * (1.33 if region == "IRON" else 2.0))), 1))
    for a in xs: y = dem(a, z) + lift; tube("PAINT", (a, y - .1, z), (a, y + h * .98, z), .035, .035, 4, post); mark("POLE", (a, y, z), None, (.12, h, .12))
    y = dem((x0 + x1) / 2, z) + lift; mark("BOX", ((x0 + x1) / 2, y + h / 2, z), None, (x1 - x0, h, .10))


def build_site():
    global OBJ
    OBJ = "HawCommon_Site"
    # 4307's fenced parking lot: asphalt, concrete drive, curled-top iron fence, the twin litter bin and the door pots
    drape("ASPHALT", AX1 + .02, 345.6, -191.1, -167.0, 2, 3, .035); drape("FLAG", 336.6, 342.6, -167.0, -166.0, 1, 1, .20, mul(WHITE, .9)); fence("IRON", AX1 + .12, 336.5, -166.95, 2.15, 3); fence("IRON", 342.7, 345.9, -166.95, 2.15, 2)
    for a in range(6): x, z = 341.6, -187.6 + 3.1 * a; p = [V(x, 0, z), V(x + 3.6, 0, z + 1.5)]; n = V(-.05, 0, .11); T("PAINT", [(q[0], dem(q[0], q[2]) + .05, q[2]) for q in (p[0] - n * .5, p[1] - n * .5, p[1] + n * .5, p[0] + n * .5)], OFFWHITE, UP)
    hedge(344.9, 345.7, -189.5, -168.6, 1.6, (0, 1, 3), 2.3, soil=False); x, z = AX1 - .05, -165.98; y = walk(x, z)
    for s in (-1, 1): box("PAINT", (x + s * .24, y + .45, z), (.46, .90, .50), srgb(44, 46, 54)); T("PAINT", [(x + s * .24 - .23, y + .90, z + .25), (x + s * .24 + .23, y + .90, z + .25), (x + s * .24 + .20, y + 1.12, z - .12), (x + s * .24 - .20, y + 1.12, z - .12)], srgb(34, 36, 42), UP); T("PAINT", [(x + s * .24 - .2, y + .9, z - .25), (x + s * .24 + .2, y + .9, z - .25), (x + s * .24 + .2, y + 1.12, z - .12), (x + s * .24 - .2, y + 1.12, z - .12)], srgb(34, 36, 42), (0, 0, -1))
    mark("PROP", (x, y + .55, z), None, (.96, 1.1, .5))
    for u in (8.42, 10.25): x, z = AF.xz(u, .44); pot(x, z, walk(x, z) + .01, .24, .42, srgb(84, 70, 64), .85, (0, 3))
    OBJ = "HawCommon_Signage"; S("N4307", AF.r(8.95, 9.59, FA + 2.18, FA + 2.42, -.11)); aframe(345.15, -166.35, "AFCG", .12); aframe(FN.xz(4.60)[0], RING_F[0][1] - .42, "AFWINE", math.pi)
    # Common Grounds: red benches under both windows, cafe tables, the concrete bench and the two-hour sign at the kerb
    OBJ = "HawCommon_Site"; [drape("FLAG", a, b, c, -166.15, 8, 1, WALK + .014, mul(WHITE, .86)) for a, b, c in ((345.75, 357.05, -167.42), (DX0, DX1, -167.50))]; redbench(BF, -.20, 3.66, walk(348, -167.2)); redbench(BF, 6.86, 10.34, walk(354.6, -167.2)); bistro(348.0, -166.35, 0); bistro(354.9, -166.35, 0, srgb(150, 44, 40))
    x, z, y = 351.5, -164.78, walk(351.5, -164.78); box("STUCCO", (x, y + .45, z), (1.75, .09, .40), srgb(178, 172, 162), skip=""); [box("STUCCO", (x + s * .60, y + .20, z), (.22, .42, .32), srgb(170, 164, 154)) for s in (-1, 1)]; mark("PROP", (x, y + .25, z), None, (1.75, .5, .40))
    x, z, y = 352.70, -164.45, walk(352.70, -164.45); tube("METAL", (x, y, z), (x, y + 3.15, z), .03, .03, 5, GALV); S("TWOHR", [(x - .16, y + 2.55, z + .04), (x + .16, y + 2.55, z + .04), (x + .16, y + 3.03, z + .04), (x - .16, y + 3.03, z + .04)]); T("PAINT", [(x + .16, y + 2.55, z + .035), (x - .16, y + 2.55, z + .035), (x - .16, y + 3.03, z + .035), (x + .16, y + 3.03, z + .035)], GALV, (0, 0, -1)); mark("POLE", (x, y, z), None, (.1, 3.1, .1))
    # cottages: picket fence, rhododendron, rosemary hedge, timber planter
    fence("PICKET", 357.05, 358.95, -167.15, 1.0, 1, OFFWHITE); [clump(x, z, "RHODO", .95, 1.9) for x, z in ((359.5, -166.72), (360.75, -166.62))]; clump(358.3, -167.9, "IVY", .9, 2.3); hedge(363.5, 367.4, -167.05, -166.45, .75, (1, 1, 2), .75)
    box("WOOD", (363.05, walk(363, -166.8) + .22, -166.78), (.72, .46, .42), srgb(176, 120, 76)); clump(363.05, -166.78, "GRASS", .5, .7, WALK + .42); mark("PROP", (363.05, walk(363, -166.8) + .3, -166.78), None, (.75, .6, .45))
    # Steely's patio: cedar fence with string lights, slatted gate, picnic tables down the side and behind, bamboo along the rear
    xf = 370.85; drape("ASPHALT", xf, DX0 - .01, -191.6, -167.45, 1, 4, .03, mul(WHITE, 1.1)); drape("PAVER", xf, DXE - .01, -198.9, -191.6, 2, 1, .03, mul(WHITE, .62)); w = Wall((xf, -167.5), (xf, -199.0)); v = Wall((xf, -199.0), (DXE, -199.0))
    for s, n in ((w, 5), (v, 2)):                       # panels step up with the ground
        for k in range(n): a, b = s.L * k / n, s.L * (k + 1) / n; y = dem(*s.xz((a + b) / 2)); s.q("FENCE", a, b, y - .05, y + 1.92, .03, CEDARFENCE); s.q("FENCE", a, b, y - .05, y + 1.92, -.03, mul(CEDARFENCE, .85), back=True); s.b("WOOD", a, b, y + 1.90, y + 1.96, -.06, .06, CEDARFENCE); solid(s, a, b, y - .1, y + 1.95, -.05, .05)
    g = -167.55; y = dem(373, g) + .06; S("SLATS", [(xf + .1, y, g), (372.7, y, g), (372.7, y + 2.1, g), (xf + .1, y + 2.1, g)]); S("SLATS", [(372.9, y, g), (DX0 - .05, y, g), (DX0 - .05, y + 2.1, g), (372.9, y + 2.1, g)])
    for x in (xf + .1, 372.8, DX0 - .12): box("PAINT", (x, y + 1.08, g), (.09, 2.2, .09), BLACK); mark("POLE", (x, y, g), None, (.12, 2.2, .12))
    mark("BOX", ((xf + DX0) / 2, y + 1.05, g), None, (DX0 - xf, 2.1, .08)); [picnic(372.35, z, math.pi / 2) for z in (-190.0, -187.6, -185.2, -182.8, -180.4, -178.0)]; [picnic(x, z) for x in (376.2, 378.9) for z in (-193.6, -196.2)]
    P = [w.p(1.0 + 2.5 * k, dem(*w.xz(1.0 + 2.5 * k)) + 2.35 - .18 * (k % 2), .35 + .35 * (k % 2)) for k in range(13)]
    for p, q in zip(P, P[1:]): tube("STEEL", p, q, .008, .008, 3, BLACK); tube("PAINT", q - UP * .13, q, .05, .012, 4, sw="warm")
    for k in range(0, 13, 4): p = w.p(1.0 + 2.5 * k, 0, .10); y = dem(p[0], p[2]); tube("WOOD", (p[0], y, p[2]), (p[0], y + 2.5, p[2]), .05, .05, 4, CEDARFENCE); mark("POLE", (p[0], y, p[2]), None, (.12, 2.5, .12))
    [clump(x, -198.45, "BAMBOO", 1.5, 4.2, 0) for x in (372.4, 374.9, 377.4, 379.6)]
    # 4351: planting beds on both streets, four small maples against the green flank
    hedge(388.5, 393.9, -167.42, -166.75, .75, (0, 2, 1), .95); hedge(397.2, 399.9, -167.38, -166.75, .8, (3, 0), .9); hedge(401.25, 402.35, -191.6, -169.3, .55, (2, 1), 2.4); [clump(401.8, z, "GRASS", .55, .65) for z in (-171.5, -176.6, -182.0, -184.4, -187.3, -190.2)]
    for z in (-173.6, -179.4, -183.6, -187.9):
        x = 401.75; y = walk(x, z) - .05; top = [V(x + a, y + 1.55 + .2 * b, z + c) for a, b, c in ((.1, 0, .35), (0, 1, -.35), (.15, 1, .05))]
        for t in top: tube("WOOD", (x, y, z), t, .045, .025, 4, srgb(170, 140, 104)); leaves(t[0], t[1] - .35, t[2], .62, 1.05, (0, 1), 2, z + t[0], srgb(226, 255, 170))
        mark("POLE", (x, y, z), None, (.15, 2.2, .15))
    OBJ = "HawCommon_Site"; hedge(329.5, 330.9, -140.1, -129.2, 1.35, (0, 1), 1.35); bike(330.15, -141.25, math.pi / 2, srgb(70, 110, 150)); x, z = FN.xz(1.75, .36); bistro(x, z, 0, CHAR)                                        # 4300-4316: junipers on 43rd, Taborly's sidewalk table


DOORS = [("Hawthorne Auto Clinic", AF.xz(9.27, .93), AF.xz(9.27, -2.6), FA), ("the garage", AW.xz(9.5, .93), AW.xz(9.5, -2.4), FA), ("Common Grounds", BF.xz(6.17, .28), BF.xz(6.17, -2.0), FB), ("Steely's", DF.xz(7.85, .33), DF.xz(7.85, -2.4), FD),
         ("4351 clinic", EF.xz(7.76, .98), EF.xz(7.76, -2.6), FE), *[(n, FN.xz((d[0] + d[1]) / 2, .28), FN.xz((d[0] + d[1]) / 2, -2.4), f) for n, (f, _, d) in zip(("Taborly Wines", "Hawthorne Cannabis", "Barberworks"), F_SHOP)]]


def build():
    build_4307(); build_4321(); build_4325(); build_4343(); build_4351(); build_4300(); build_site(); clean(); return check_geometry()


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


FONTS = {"hum": ["Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"], "geo": ["Futura.ttc", "Century Gothic.ttf", "Arial.ttf", "DejaVuSans.ttf", "arial.ttf"], "serif": ["Georgia Bold.ttf", "Times New Roman Bold.ttf", "DejaVuSerif-Bold.ttf", "timesbd.ttf"],
         "narrow": ["Arial Narrow Bold.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"], "script": ["Brush Script.ttf", "Georgia Bold Italic.ttf", "DejaVuSerif-Bold.ttf", "georgiaz.ttf"], "round": ["Arial Rounded Bold.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"], "chalk": ["Chalkduster.ttf", "Comic Sans MS Bold.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "comicbd.ttf"]}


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

# ------------------------------------------------------------------------------------------------ picture helpers
W_, INK = (252, 250, 244), (30, 28, 28)


def arc_text(s, f, body, cx, cy, r, size, col, em=0.0, mid=-math.pi / 2, track=.06, h=None):
    """Letters set round a circle; mid: where the word is centred. Words on the lower half stay upright."""
    fo = font(f); adv = [fo.adv(fo.map.get(ord(c), 0)) / fo.em + track for c in body]; tot = sum(adv); sg = 1 if mid < 0 else -1; pen, P = -tot / 2, []; rb = r if sg > 0 else r + size * .72
    for ch, a in zip(body, adv):
        t = mid + sg * (pen + a / 2) * size / r; pen += a; q = t + math.pi / 2 if sg > 0 else t - math.pi / 2; C, S_ = math.cos(q), math.sin(q); ox, oy = cx + rb * math.cos(t), cy + rb * math.sin(t)
        for o in fo.outline(ch): P.append([(ox + size * ((p[0] - (a - track) / 2) * C + p[1] * S_), oy + size * ((p[0] - (a - track) / 2) * S_ - p[1] * C)) for p in o])
    s.paint(fill((s.ht, s.w), P), col, em, h)


def ring_line(s, x, y, rx, ry, w, col, em=0.0, h=None):
    yy, xx = np.mgrid[0:s.ht, 0:s.w] + .5; d = np.abs(np.hypot((xx - x) / rx, (yy - y) / ry) - 1) * min(rx, ry); s.paint(np.clip(w / 2 + .5 - d, 0, 1), col, em, h)


def leaf_shape(s, x, y, L, wd, a, col):
    """One pointed leaf with a pale midrib, painted opaque into the cutout (height doubles as alpha)."""
    R = int(L) + 2; x0, y0 = int(x) - R, int(y) - R; k = (slice(max(0, y0), min(s.ht, y0 + 2 * R)), slice(max(0, x0), min(s.w, x0 + 2 * R)))
    if s.A[k].size == 0: return
    yy, xx = np.mgrid[k[0].start:k[0].stop, k[1].start:k[1].stop] + .5; c, n = math.cos(a), math.sin(a); u, v = ((xx - x) * c + (yy - y) * n) / L, (-(xx - x) * n + (yy - y) * c) / wd; lim = np.sqrt(np.clip(1 - u * u, 0, 1)) * (1 - .35 * u); m = np.clip((lim - np.abs(v)) * wd + .5, 0, 1) * (np.abs(u) < 1)
    shade = (.82 + .22 * (v > 0) + .25 * np.clip(1 - np.abs(v) * 5, 0, 1))[..., None]; s.A[k] = s.A[k] * (1 - m[..., None]) + np.clip(np.array(col) / 255 * shade, 0, 1) * m[..., None]; s.H[k] = np.maximum(s.H[k], m)


def frame_rect(s, x, y, w, h, t, col, em=0.0):
    for q in ((x, y, w, t), (x, y + h - t, w, t), (x, y, t, h), (x + w - t, y, t, h)): s.rect(*q, col, em)


# ------------------------------------------------------------------------------------------------ signage sheet
def tex_signage():
    s = Sheet(SREG); s.a[:] = .08; g = np.random.default_rng(4321); RD, CRM = (196, 64, 52), (244, 232, 204)
    # the mural on the lot side of 4307: hills and river above, the boulevard with its shops, a zebra crossing, cars, bicycles and a cargo bike
    s.use("MURAL", (96, 150, 206), .16); W, H = s.w, s.ht; yy, xx = np.mgrid[0:H, 0:W] + .5
    for k, (base, amp, c) in enumerate(((120, 30, (40, 96, 150)), (146, 22, (44, 120, 130)), (172, 16, (66, 140, 84)))): s.paint(np.clip(yy - base - amp * np.sin(xx / (120 - 24 * k) + k * 2) - amp * .5 * np.sin(xx / 47 + k), 0, 1), c, .15)
    for i in range(34): x, y = g.uniform(0, W), g.uniform(178, 240); w, h = g.uniform(38, 84), g.uniform(34, 70); c = ((226, 120, 50), (206, 60, 50), (236, 196, 80), (120, 80, 60), (90, 150, 170), (238, 226, 200), (150, 90, 130))[i % 7]; s.rect(x, y, w, h, c, .15); s.rect(x + 5, y + h * .4, w - 10, h * .3, (60, 80, 110), .15); s.paint(fill((H, W), [[(x - 4, y), (x + w + 4, y), (x + w * .5, y - 24)]]), np.array(c) * .6, .12)
    s.paint(np.clip(yy - 262 - 14 * np.sin(xx / 210), 0, 1), (92, 106, 130), .15); s.paint(fill((H, W), [[(470, 262), (640, 262), (900, 512), (250, 512)]]), (112, 124, 146), .15)
    for i in range(9): s.paint(fill((H, W), [[(300 + 62 * i, 352), (336 + 62 * i, 352), (322 + 66 * i, 410), (280 + 66 * i, 410)]]), W_, .22)
    for x, y, r in ((130, 190, 66), (560, 120, 20)): ring_line(s, x, y, r, r, 7, (236, 90, 60), .2); [s.line(x, y, x + r * math.cos(a), y + r * math.sin(a), 3, (246, 226, 120), .2) for a in np.arange(10) * math.pi / 5]
    s.paint(fill((H, W), [[(430, 300), (452, 120), (474, 300)]]), (210, 60, 50), .2); s.rect(446, 80, 12, 60, (236, 236, 226), .2)
    for x, y, c in ((470, 272, (210, 40, 44)), (610, 268, (240, 190, 50)), (900, 250, (190, 40, 50)), (760, 300, (60, 120, 190)), (1120, 330, (236, 130, 40))): s.paint(s.rrect(x, y + 22, 128, 42, 16), c, .2); s.paint(s.rrect(x + 24, y, 76, 34, 14), np.array(c) * .8, .2); s.rect(x + 32, y + 6, 60, 18, (190, 220, 240), .2); [s.ball(x + q, y + 64, 15, 15, (30, 30, 34), .1, .1, .7) for q in (28, 100)]
    for x, y, c in ((110, 440, (40, 70, 160)), (620, 430, (30, 150, 150)), (820, 420, (220, 60, 60)), (1010, 436, (240, 170, 50)), (330, 452, (120, 60, 150)), (1180, 452, (60, 140, 70))):
        [ring_line(s, x + q, y + 20, 34, 34, 5, (30, 40, 90), .15) for q in (-46, 46)]; [s.line(x + a, y + b, x + c_, y + d, 6, c, .2) for a, b, c_, d in ((-46, 20, -12, -24), (-12, -24, 36, -24), (36, -24, 46, 20), (-12, -24, 0, 20), (0, 20, 36, -24))]; s.paint(s.rrect(x - 24, y - 92, 40, 62, 16), c, .2); s.ball(x + 4, y - 112, 18, 20, ((226, 176, 140), (140, 90, 64), (200, 150, 110))[x % 3], .2, .05, .7)
    for i in range(46): x, y = g.uniform(0, W), g.uniform(250, 330); s.paint(s.rrect(x, y, 13, 30, 5), ((220, 70, 60), (60, 110, 190), (240, 190, 60), (70, 150, 90), (230, 230, 220))[i % 5], .2); s.ball(x + 6, y - 6, 7, 8, (200, 150, 116), .2, 0, .8)
    s.use("CGSIGN", (186, 172, 158), .30); s.rect(8, 8, 226, 224, (214, 200, 180), .34); frame_rect(s, 8, 8, 226, 224, 6, RD, .34); frame_rect(s, 242, 8, 518, 224, 4, (160, 140, 130), .28)                          # the cup, the three lines of lettering
    BL = (88, 120, 168); s.paint(s.disc(118, 170, 78, 20), BL, .34); s.paint(s.disc(118, 166, 66, 14), (226, 224, 220), .36); s.paint(fill((240, 768), [[(66, 110), (170, 110), (154, 166), (82, 166)]]), BL, .34); s.paint(s.disc(118, 110, 52, 12), (236, 236, 232), .36); ring_line(s, 176, 132, 17, 16, 7, BL, .34)
    for k in range(3): [s.line(90 + 26 * k + 9 * math.sin(t * .5), 96 - 5 * t, 90 + 26 * k + 9 * math.sin((t + 1) * .5), 91 - 5 * t, 6, (150, 130, 190), .34) for t in range(13)]
    for i, ch in enumerate("COMMON"): s.paint(s.text("geo", ch, 268 + 80 * i, 20, 50, 46), RD, .45); s.ball(333 + 80 * i, 44, 5, 5, RD, .45, 0, .9) if i < 5 else None
    s.paint(s.text("script", "grounds", 270, 70, 460, 100), (206, 84, 70), .50); s.paint(s.text("geo", "COFFEEHOUSE", 300, 176, 420, 48, .03), (238, 222, 206), .55)
    s.use("FUSE", (120, 34, 30), .20); s.paint(s.text("hum", "& FUSE THEATRE ENSEMBLE", 40, 9, 690, 30, .03), (252, 240, 220), .85)
    s.use("VALL", (24, 24, 26), .03); s.paint(s.text("hum", "BAKERS  •  BARISTAS  •  ARTISTS", 56, 13, 656, 38, .02), W_, .60)
    s.use("VALR", (24, 24, 26), .03); s.paint(s.text("script", "A Neighborhood Cafe", 130, 10, 330, 46), W_, .60); s.paint(s.text("hum", "EST. 1991", 516, 14, 200, 34, .02), W_, .60)
    for r, bg, L in (("PARK", (246, 244, 238), (("HAWTHORNE AUTO", 22), ("Please Park", 24), ("in Our Lot on", 24), ("Hawthorne Blvd.", 24))), ("CUST", (244, 240, 230), (("CUSTOMER", 30), ("ENTRANCE", 30), ("AROUND", 30), ("CORNER", 28)))): s.use(r, bg, .12); frame_rect(s, 4, 4, 248, 152, 3, (150, 40, 40), .1); [s.paint(s.text("serif", t, 20, 14 + 35 * i, 216 if i < 3 or r == "PARK" else 150, h), (140, 34, 38), .1) for i, (t, h) in enumerate(L)]
    s.line(186, 133, 236, 133, 7, (200, 40, 40), .2); s.paint(fill((160, 256), [[(222, 118), (246, 133), (222, 148)]]), (200, 40, 40), .2)
    s.use("OPENRED", (246, 244, 238), .55); frame_rect(s, 3, 3, 250, 90, 4, (190, 30, 34), .5); s.paint(s.text("hum", "OPEN", 20, 16, 216, 64), (206, 34, 38), .7)
    s.use("OPENNEON", (14, 12, 16), 0); s.paint(s.text("round", "open", 22, 24, 212, 86), (255, 74, 52), 1.0)
    s.use("NEON", (12, 14, 20), .02); [s.line(70 + 24 * math.sin(t * .35), 20 + 7 * t, 70 + 24 * math.sin((t + 1) * .35), 27 + 7 * t, 9, (60, 150, 255), 1.0) for t in range(30)]; [s.line(120 + 10 * i, 30 + 34 * i, 232 - 6 * i, 52 + 34 * i, 8, ((90, 240, 190), (255, 80, 90), (255, 250, 240))[i % 3], 1.0) for i in range(6)]
    # 4351: the chiropractic clinic's cabinet sign
    s.use("CHIRO", (26, 48, 140), .50); frame_rect(s, 0, 0, 640, 416, 14, (214, 206, 186), .2); [s.paint(s.text("serif", t, x, y, w, h), W_, .95) for t, x, y, w, h in (("Mt. Tabor", 200, 34, 280, 62), ("CHIROPRACTIC", 40, 104, 560, 72), ("CENTER", 250, 190, 340, 74))]; s.paint(s.text("script", "Family Health Care", 244, 290, 356, 66), W_, .9)
    s.paint(s.disc(138, 280, 98, 92), W_, .9); s.paint(s.disc(138, 280, 90, 84), (36, 132, 70), .6); s.paint(s.disc(138, 250, 84, 48) * (np.mgrid[0:416, 0:640][0] < 262), (226, 240, 230), .8)
    for i in range(7): x = 78 + 20 * i; s.paint(fill((416, 640), [[(x - 11, 262), (x + 11, 262), (x, 214 + 6 * (i % 3))]]), (28, 92, 54), .5)
    for x, h in ((98, 52), (138, 66), (176, 42)): s.ball(x, 340 - h, 11, 11, W_, .9, 0, .95); s.paint(fill((416, 640), [[(x - 5, 346 - h + 6), (x + 5, 346 - h + 6), (x + 16, 348), (x - 16, 348)]]), W_, .9)
    s.use("STEELY", (196, 38, 34), .55); frame_rect(s, 0, 0, 640, 320, 14, (34, 44, 86), .3); s.paint(s.text("round", "STEELY'S", 46, 62, 560, 136), (34, 44, 86), .3); s.paint(s.text("round", "STEELY'S", 38, 54, 560, 136), (250, 236, 200), .95); s.paint(s.text("hum", "BURGERS  •  BAR  •  PATIO", 110, 226, 420, 40, .03), (250, 236, 200), .9)
    s.use("TABORLY", (36, 54, 44), .04); s.paint(s.text("serif", "TABORLY WINES", 60, 20, 520, 56, .05), (246, 226, 214), .65); s.use("HAWC", (36, 54, 44), .04); s.paint(s.text("geo", "HAWTHORNE CANNABIS", 40, 24, 560, 48, .04), (236, 240, 220), .6)
    s.use("BARBERW", (24, 30, 28), .04); s.paint(s.text("serif", "BARBERWORKS", 40, 12, 368, 40, .05), (246, 244, 236), .65)
    s.use("CANNB", (20, 20, 22), .05); frame_rect(s, 0, 0, 448, 224, 8, (60, 58, 56), .1); s.paint(s.text("hum", "HAWTHORNE", 34, 34, 380, 66), (250, 140, 40), .95); s.paint(s.text("hum", "CANNABIS", 54, 122, 340, 66), (250, 140, 40), .95)
    s.use("GBLK", (190, 204, 196), .30); gy, gx = np.mgrid[0:s.ht, 0:s.w]; u, v = (gx % 64) / 64, (gy % 64) / 64; rib = .5 + .5 * np.sin(u * 2 * math.pi * 5); j = np.minimum(np.minimum(u, 1 - u), np.minimum(v, 1 - v)) < .055; t = g.random((9, 3))[gy // 64, gx // 64]; L = (.66 + .22 * rib + .18 * t + .16 * np.exp(-((u - .35) ** 2 + (v - .3) ** 2) * 14)); s.A[:] = np.clip(L[..., None] * np.array((.80, .86, .80)), 0, 1); s.A[j] = (.86, .86, .84); s.M[:] = s.A * np.array((.46, .42, .32)); s.M[j] = .12; s.H[:] = np.where(j, .2, .6 + .3 * rib); s.R[:] = np.where(j, .8, .12)
    s.use("TWOHR", (246, 246, 242), .1); frame_rect(s, 3, 3, 122, 186, 4, (30, 110, 70), .1); GRN = (24, 110, 66); [s.paint(s.text("hum", t, *b), GRN, .1) for t, b in (("2", (36, 16, 56, 62)), ("HOUR", (22, 84, 84, 26)), ("PARKING", (14, 116, 100, 20)), ("8AM-6PM", (18, 146, 92, 16)))]
    s.use("FLYERS", (66, 64, 62), .10); pal = ((232, 90, 110), (70, 170, 210), (246, 222, 90), (246, 244, 238), (110, 180, 90), (240, 150, 60), (226, 226, 240), (60, 70, 140))
    for i in range(14):
        x, y = 8 + 72 * (i % 7), 8 + 124 * (i // 7); w, h = 62, int(g.integers(84, 114)); c = pal[int(g.integers(8))]; s.rect(x, y, w, h, c, .28); s.rect(x + 6, y + 8, w - 12, 12, INK, .05); k = pal[int(g.integers(8))]; s.ball(x + w / 2, y + 46, 19, 17, k, .28, .05, .8); [s.rect(x + 8, y + 70 + 7 * q, int(g.integers(26, w - 14)), 3, (70, 70, 74), .05) for q in range(4)]
    s.use("CLINICP", (240, 236, 232), .1); [s.rect(0, y, 384, 66, c, .1) for y, c in ((0, (170, 44, 40)), (174, (170, 44, 40)))]; s.paint(s.text("hum", "CLINIC PARKING ONLY", 20, 16, 344, 36), W_, .1); s.paint(s.text("hum", "Please do not", 90, 82, 204, 30), INK, 0); s.paint(s.text("hum", "block driveway", 86, 122, 212, 32), INK, 0); s.paint(s.text("hum", "NO RESTAURANT PARKING", 20, 190, 344, 36), W_, .1)
    s.use("SOLAR", (30, 38, 58), 0); gy, gx = np.mgrid[0:96, 0:576]; pw = 576 / 7; u = gx % pw; line = (np.minimum(u % (pw / 10), pw / 10 - u % (pw / 10)) < .6) | (gy % 16 < 1); s.A[line] = (.26, .30, .40); s.A[(u < 2.5) | (u > pw - 2.5) | (gy < 3) | (gy > 92)] = (.62, .64, .66); s.R[:] = .14
    for r, bg, fg, L in (("AFCG", (34, 34, 36), (244, 236, 214), ("COMMON", "GROUNDS", "espresso", "bagels", "OPEN LATE")), ("AFWINE", (112, 28, 46), (250, 226, 216), ("TABORLY", "WINES", "Friday", "Tasting", "4 - 7 PM"))):
        s.use(r, (110, 72, 46), .04); s.rect(18, 18, 284, 400, bg, .10); [s.paint(s.text("round" if i < 2 else "chalk", t, 40, 36 + 76 * i, 240, 54), fg if i < 2 else ((240, 200, 110), (160, 210, 190), (240, 160, 150))[i - 2], .30) for i, t in enumerate(L)]
    s.use("MENU", (38, 34, 32), .08); frame_rect(s, 0, 0, 256, 384, 10, (110, 70, 42), .15); s.paint(s.text("chalk", "Menu", 60, 26, 136, 50), (236, 214, 150), .7)
    for i in range(13): s.rect(28, 100 + 20 * i, int(g.integers(80, 140)), 5, (226, 222, 212), .5); s.rect(200, 100 + 20 * i, 26, 5, (226, 222, 212), .5)
    s.use("TV", (40, 130, 66), .85); [s.rect(40 * i, 0, 20, 192, (48, 146, 74), .85) for i in range(8)]; s.rect(0, 0, 320, 52, (50, 80, 110), .8); [s.rect(x, y, 3, 140 - y, W_, .9) for x, y in ((80, 60), (160, 52), (240, 60))]; [s.ball(g.uniform(20, 300), g.uniform(70, 160), 5, 10, c, .9, 0, .9) for c in ((230, 60, 50), (250, 250, 250)) * 8]; s.rect(14, 166, 130, 16, (20, 26, 40), .5); frame_rect(s, 0, 0, 320, 192, 6, (10, 10, 12), 0)
    for n, i in SWATCH.items():
        c, e = {"white": ((250, 250, 246), 1.0), "warm": ((255, 220, 164), 1.0), "red": ((196, 26, 32), .42), "brass": ((226, 198, 130), .70), "ink": ((26, 24, 24), .1), "amber": ((240, 190, 50), .3), "orange": ((240, 138, 40), .2), "ice": ((200, 232, 255), 1.0)}[n]; k = (slice(SW_Y, SW_Y + 64), slice(i * 64, i * 64 + 64)); s.a[k] = np.array(c) / 255; s.e[k] = np.array(c) / 255 * e
    return np.clip(s.a, .004, 1), normal_from(s.h, 1.6), np.dstack([np.ones((N, N)), s.r, np.zeros((N, N))]), np.clip(s.e, 0, 1)


# ------------------------------------------------------------------------------------------------ cutout sheet: awning artwork, fences, planting
def tex_cutouts():
    """Albedo with alpha, and emission. The height channel of the canvas is the alpha."""
    s = Sheet(CREG); s.h[:] = 0; s.a[:] = .5; g = np.random.default_rng(43)
    s.use("HACLOGO", W_); m = lambda P: fill((s.ht, s.w), P); big, small = [(150, 168), (262, 62), (400, 130), (428, 178), (326, 286), (170, 196)], [(158, 169), (263, 72), (394, 137), (418, 178), (325, 275), (176, 192)]; s.paint(np.clip(m([big]) - m([small]), 0, 1), W_, .25, 1)      # the key tag and the leaf
    for i, t in enumerate(("Hawthorne", "Auto Clinic", "Inc.")): s.paint(s.text("serif", t, 196, 120 + 36 * i, 190 if i < 2 else 60, 30), W_, .25, 1)
    for a in (-2.5, -2.0, -1.5, -1.0, -.5): s.line(104, 168, 104 + 78 * math.cos(a), 168 + 96 * math.sin(a), 5, W_, .25); leaf_shape(s, 104 + 46 * math.cos(a), 168 + 58 * math.sin(a), 32, 13, a, np.array(W_))
    ring_line(s, 452, 204, 18, 10, 6, W_, .25, 1); s.rect(466, 200, 38, 7, W_, .25, 1); s.rect(70, 176, 64, 46, W_, .25, 1); s.rect(78, 184, 48, 30, (20, 100, 80), 0, 0)
    s.use("HACVAL", W_); s.paint(s.text("geo", "4307", 30, 12, 190, 88), W_, .25, 1); s.paint(s.text("hum", "www.hawthorneauto.com", 330, 26, 670, 62), W_, .25, 1)
    BR = (122, 78, 46); s.use("HACWALL", BR); [s.paint(s.text("serif", t, x, y, w, h), BR, 0, 1) for t, x, y, w, h in (("Hawthorne", 130, 20, 360, 60), ("Auto", 210, 92, 190, 48), ("Clinic", 200, 150, 210, 50))]; [leaf_shape(s, 66 + 26 * math.cos(a), 74 + 26 * math.sin(a), 26, 12, a, np.array(BR)) for a in (-2.4, -1.57, -.7, .2, 2.9)]
    for r, t, c, e in (("N4321", "4321", (244, 232, 206), .4), ("N4351", "4351", (60, 64, 66), 0), ("N4307", "4307", W_, .35)): s.use(r, c); s.paint(s.text("geo", t, 8, 8, s.w - 16, s.ht - 16), c, e, 1)
    s.use("PICKET", W_); [s.rect(0, y, 512, 22, (226, 226, 220), 0, 1) for y in (96, 236)]
    for i in range(12): x = 8 + 42.6 * i; s.paint(fill((320, 512), [[(x, 318), (x, 34), (x + 13, 6), (x + 26, 34), (x + 26, 318)]]), np.array(W_) * (.92 + .08 * (i % 2)), 0, 1)
    IR = (30, 31, 36); s.use("IRON", IR); [s.rect(0, y, 512, 12, IR, 0, 1) for y in (84, 352)]                                                  # vertical bars that curl over at the top
    for i in range(16): x = 12 + 32 * i; s.rect(x, 40, 7, 342, IR, 0, 1); ring_line(s, x + 3 + 12, 40, 14, 30, 6, IR, 0, 1)
    s.H[40:84, :] *= 1; s.use("SLATS", IR); [s.rect(0, y, 384, 16, IR, 0, 1) for y in (0, 184, 366)]; [s.rect(6 + 30 * i, 0, 15, 384, IR, 0, 1) for i in range(13)]
    s.use("LATTICE", W_); [s.line(64 * i - 384, 0, 64 * i, 384, 7, W_) for i in range(11)]; [s.line(64 * i, 0, 64 * i - 384, 384, 7, W_) for i in range(11)]; yy, xx = np.mgrid[0:384, 0:256] + .5; s.H[:] = np.maximum(np.abs(((xx - yy * 2 / 3) % 42.7) - 21.3) > 18.4, np.abs(((xx + yy * 2 / 3) % 42.7) - 21.3) > 18.4); s.A[:] = np.array(W_) / 255
    for i, (tone, L, wd, n) in enumerate((((74, 112, 48), 30, 11, 260), ((54, 84, 46), 22, 12, 330), ((112, 132, 58), 44, 6, 230), ((92, 118, 66), 26, 8, 300))):                   # four shrubs
        s.use(f"LEAF{i}", tone); c = 256
        for k in range(9): a = -math.pi / 2 + (k - 4) * .17; s.line(c, 512, c + 250 * math.cos(a), 512 + 330 * math.sin(a), 5, (84, 66, 46)); yy, xx = np.mgrid[0:512, 0:512] + .5; dx, dy = 250 * math.cos(a), 330 * math.sin(a); t = np.clip(((xx - c) * dx + (yy - 512) * dy) / (dx * dx + dy * dy), 0, 1); s.H[np.hypot(xx - c - t * dx, yy - 512 - t * dy) < 2.5] = 1
        for _ in range(n): r, a = math.sqrt(g.random()), g.uniform(0, 2 * math.pi); x, y = c + 208 * r * math.cos(a), 264 + 216 * r * math.sin(a); q = math.atan2(y - 420, x - c) + g.normal(0, .5); leaf_shape(s, x, y, L * g.uniform(.7, 1.2), wd * g.uniform(.8, 1.2), q, np.array(tone) * g.uniform(.65, 1.45))
        if i == 3: [s.ball(c + 200 * r * math.cos(a), 240 + 190 * r * math.sin(a), 9, 9, k, 0, .1, .6) for r, a, k in zip(np.sqrt(g.random(46)), g.uniform(0, 6.28, 46), [(206, 62, 76), (236, 150, 60)] * 23)]
    s.use("GRASS", (126, 144, 66)); [leaf_shape(s, 256 + g.normal(0, 90), 384 - (L := g.uniform(60, 150)), L, 3.5, -math.pi / 2 + g.normal(0, .22), np.array((120, 146, 66)) * g.uniform(.7, 1.3)) for _ in range(170)]
    s.use("RHODO", (76, 112, 56)); [leaf_shape(s, g.uniform(30, 482), 384 - 350 * g.random() ** .9, 26, 9, g.uniform(0, 6.3), np.array((76, 112, 56)) * g.uniform(.6, 1.4)) for _ in range(420)]
    for _ in range(54): x, y = g.uniform(40, 472), g.uniform(26, 320); [s.ball(x + g.normal(0, 9), y + g.normal(0, 8), 8, 7, ((244, 238, 190), (250, 246, 226), (238, 222, 130))[q % 3], 0, .08, .8) for q in range(6)]
    s.use("BAMBOO", (150, 170, 60))
    for i in range(26): x = 14 + 19 * i + g.normal(0, 4); t = g.uniform(-26, 26); [s.line(x + t * a, 640 - 610 * a, x + t * b, 640 - 610 * b, 6, (172, 168, 84)) for a, b in zip(np.linspace(0, .9, 6), np.linspace(.18, 1, 6))]; yy, xx = np.mgrid[0:640, 0:512] + .5; s.H[np.abs(xx - x - t * (640 - yy) / 610) < 3] = np.where(yy[np.abs(xx - x - t * (640 - yy) / 610) < 3] > 30, 1, 0)
    [leaf_shape(s, g.uniform(20, 492), 20 + 560 * g.random() ** 1.3, g.uniform(20, 38), 5, g.uniform(.2, 2.9), np.array((150, 176, 62)) * g.uniform(.6, 1.35)) for _ in range(900)]
    s.use("IVY", (76, 110, 50)); [leaf_shape(s, g.uniform(20, 492), 384 * g.random() ** .8, 20, 10, g.uniform(.6, 2.5), np.array((120, 140, 54) if g.random() > .6 else (70, 104, 50)) * g.uniform(.7, 1.3)) for _ in range(430)]
    return np.dstack([np.clip(s.a, .004, 1), np.clip(s.h, 0, 1)]), np.clip(s.e * 2.3, 0, 1)      # a faint glow stored at full range; EMIT turns it back down


# ------------------------------------------------------------------------------------------------ interior sheet
BOT = ((60, 90, 50), (120, 60, 30), (226, 190, 120), (150, 30, 30), (210, 220, 214), (60, 40, 30), (196, 130, 40), (54, 22, 34), (46, 66, 40))


def bottles(s, g, x0, x1, b, h0, h1, em=.5, pal=BOT):
    """A shelf of bottles standing on y = b."""
    x = x0
    while x < x1 - 14: w, h, c = int(g.integers(11, 17)), int(g.integers(h0, h1)), pal[int(g.integers(len(pal)))]; s.rect(x, b - h * .68, w, h * .68, c, em, .8); s.rect(x + w * .34, b - h, w * .32, h * .36, c, em, .7); s.rect(x + 1, b - h * .46, w - 2, h * .24, (244, 236, 214), em + .05); s.rect(x + 2, b - h * .66, 2, h * .6, np.clip(np.array(c) * 1.8 + 40, 0, 255), em + .1); x += w + int(g.integers(2, 7))


def tex_interior():
    s = Sheet(IREG); met = np.zeros((N, N)); g = np.random.default_rng(1991); bands, rows = SHEETS["HC_Interior"]
    for k, (h, hm, wm, _) in bands.items():
        y0, y1 = rows[k]; fine, mid = noise(h, N, hm, wm, .3, 12, seed=21), noise(h, N, hm, wm, 1.3, .3, seed=22); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N)); em = .30
        if k == "FLOORW": pl = (y // 16).astype(int); gr = noise(h, N, hm * 9, wm, 1.0, .4, seed=23); t = g.random((8, 8))[pl % 8, ((x + pl * 611) // 256) % 8]; a = np.array([.62, .44, .29]) * (.72 + .30 * t + .34 * (gr - .5))[..., None]; a[(y % 16 < 1) | ((x + pl * 611) % 256 < 2)] *= .55; h_, r_ = gr, .42
        elif k == "FLOORC": a = (np.array([.60, .58, .55]) * (.86 + .34 * (mid - .5) + .14 * (fine - .5))[..., None]); h_, r_ = .2 * fine, .32
        elif k == "PLASTER": a = (one * (.90 + .06 * mid))[..., None] * np.array([1, .985, .96]); h_, r_, em = .2 * fine, .9, .36
        elif k == "WALNUT": gr = noise(h, N, hm * .5, wm * 9, 1.1, .4, seed=25); pn = x % 128; fr = (pn < 12) | (y < 10) | (y > h - 12); a = np.array([.86, .80, .74]) * (.62 + .62 * gr)[..., None]; a[fr] *= 1.12; a[(np.abs(pn - 12) < 1.5) | (np.abs(y - 10) < 1)] *= .5; h_, r_ = .3 * gr + .5 * fr, .40
        else: cw, ch = 32, 16; rw = y // ch; xs = (x + (rw % 2) * 16) % cw; j = np.minimum(np.minimum(xs, cw - xs), np.minimum(y % ch, ch - y % ch)) < 1.2; a = (one * (.93 + .06 * (mid - .5)))[..., None] * np.array([1, 1, .98]); a[j] = (.66, .65, .62); h_, r_, em = (~j) * .8, .18, .40
        s.a[y0:y1], s.e[y0:y1], s.h[y0:y1], s.r[y0:y1] = np.clip(a, .004, 1), np.clip(a, 0, 1) * em * (1.18, .90, .60), h_, r_      # lamplight: glTF emission ignores the vertex colour, so the warmth has to be in the map
    wood = lambda c, e, sd: (s.A.__imul__((.75 + .5 * noise(s.ht, s.w, 9, 3, 1.1, .4, seed=sd))[..., None]), s.M.__setitem__(slice(None), s.A * e))
    glow = lambda x, y, r, k=.6: (lambda m: s.paint(np.exp(-((m[1] - x) / r) ** 2 - ((m[0] - y) / r) ** 2) * k, (255, 226, 166), 1.0))(np.mgrid[0:s.ht, 0:s.w] + .5)
    CR = ((214, 150, 78), (196, 126, 58), (230, 176, 104), (176, 104, 50))
    # Common Grounds: chalkboards, shelves of mugs and jars, syrups, coffee bags, warm lamps
    s.use("CAFE", (176, 104, 62), .34); W, H = s.w, s.ht; wood(0, .36, 41); [glow(x, 70, 130, .5) for x in (120, 420, 720, 960)]
    for i in range(3):
        x = 300 + 180 * i; s.rect(x, 14, 168, 128, (96, 60, 36), .3); s.rect(x + 7, 21, 154, 114, (30, 34, 32), .12); s.paint(s.text("chalk", ("COFFEE", "BAGELS", "TEA & BEER")[i], x + 22, 28, 124, 20), (240, 200, 120), .9); [(s.rect(x + 18, 58 + 13 * j, int(g.integers(60, 100)), 4, (232, 228, 218), .6), s.rect(x + 134, 58 + 13 * j, 14, 4, (232, 228, 218), .6)) for j in range(6)]
    for x0, x1 in ((16, 286), (852, 1010)):
        for b in (74, 134, 200): s.rect(x0, b, x1 - x0, 7, (110, 64, 38), .4); [s.ball(x + 11, b - 13, 11, 13, ((236, 226, 206), (90, 130, 150), (190, 70, 50), (220, 170, 80))[int(g.integers(4))], .5, .2, .6) for x in range(x0 + 6, x1 - 20, 27)]
    s.rect(300, 200, 536, 7, (110, 64, 38), .4); bottles(s, g, 306, 560, 200, 34, 50); [(s.paint(s.rrect(x, 154, 30, 46, 5), ((60, 44, 36), (150, 60, 40), (70, 100, 90))[x % 3], .45), s.rect(x + 5, 172, 20, 14, CRM_, .5)) for x in range(580, 820, 38)]
    s.rect(0, 232, W, 88, (224, 214, 196), .4); [s.rect(x, 232, 2, 88, (170, 160, 146), .3) for x in range(0, W, 40)]; [s.rect(0, y, W, 2, (170, 160, 146), .3) for y in (232, 262, 292)]
    s.use("PASTRY", (252, 232, 200), .78); W, H = s.w, s.ht
    for r in range(2):
        b = 76 + 80 * r; s.rect(0, b - 76, W, 8, (255, 244, 220), 1.0); s.rect(0, b - 4, W, 8, (196, 200, 202), .5); x = 24
        while x < W - 30:
            k, n = int(g.integers(4)), int(g.integers(4, 7)); s.rect(x - 16, b - 10, n * 40, 6, (246, 246, 244), .7)
            for i in range(n):
                q = x + 40 * i
                if q > W - 22: break
                if k == 0: [s.ball(q + 9 * d, b - 24 + 3 * abs(d), 11, 10, CR[i % 2], .62, .2, .45) for d in (-1, 1, 0)]
                elif k == 1: ring_line(s, q, b - 26, 15, 14, 11, CR[i % 4], .62)                                                              # bagels
                elif k == 2: s.ball(q, b - 20, 16, 12, (110, 64, 40), .55, .2, .5); s.ball(q, b - 32, 18, 11, ((200, 140, 84), (130, 74, 46))[i % 2], .62, .2, .6)
                else: s.ball(q, b - 20, 18, 9, (206, 150, 90), .6, .1, .6); [s.ball(q + d, b - 23, 3, 3, (70, 40, 26), .4, 0, .8) for d in (-8, 0, 7)]
            x += n * 40 + 22
    s.use("ART", (196, 152, 110), .34); W, H = s.w, s.ht; s.A[:] *= (.9 + .2 * noise(H, W, 1, 6, 1.2, .3, seed=52))[..., None]; s.M[:] = s.A * .34; x = 18
    while x < W - 60:                                   # local artists on the cafe walls
        w, h = int(g.integers(60, 130)), int(g.integers(78, 132)); w = min(w, W - 12 - x); y = (H - h) // 2; s.rect(x, y, w, h, ((40, 32, 28), (150, 104, 60), (230, 226, 216))[int(g.integers(3))], .2); c = g.uniform(40, 230, (6, 3)); s.rect(x + 6, y + 6, w - 12, h - 12, c[0], .42)
        for q in range(1, 6): s.ball(x + 6 + g.uniform(12, w - 24), y + 6 + g.uniform(12, h - 24), min(g.uniform(6, 20), (w - 14) / 2.6), g.uniform(6, 18), c[q], .42, .05, .8)
        x += w + int(g.integers(14, 34))
    # Taborly: bins of bottles lying on their sides, upright rows, wooden cases on the floor
    s.use("WINE", (110, 66, 42), .30); W, H = s.w, s.ht; wood(0, .30, 61); [glow(x, 30, 150, .55) for x in (150, 480, 820)]
    for q in range(5):
        x0 = 10 + 204 * q; s.rect(x0, 12, 190, 250, (74, 42, 28), .25)
        for r in range(4):
            b = 70 + 62 * r; s.rect(x0, b, 190, 6, (170, 110, 66), .5)
            if (q + r) % 3: bottles(s, g, x0 + 5, x0 + 188, b, 44, 56, .46, BOT[5:] + BOT[:4])
            else: [(s.ball(x0 + 16 + 20 * i, b - 12 - 19 * j, 9, 9, BOT[int(g.integers(9))], .42, .25, .6), s.ball(x0 + 16 + 20 * i, b - 12 - 19 * j, 4, 4, ((180, 40, 50), (216, 180, 90))[(i + j) % 2], .6, .1, .8)) for i in range(9) for j in range(2)]
    for i in range(13): s.rect(4 + 79 * i, 268, 74, 50, (190, 142, 92), .36); frame_rect(s, 4 + 79 * i, 268, 74, 50, 3, (120, 80, 46), .25); s.rect(20 + 79 * i, 284, 42, 5, (90, 50, 36), .2); s.rect(26 + 79 * i, 294, 30, 4, (90, 50, 36), .2)
    s.use("WINE2", (96, 58, 38), .28); wood(0, .28, 62); D = 64
    for i in range(16):                                 # diamond bins
        for j in range(4): x, y = 32 + D * i, 40 + D * j; [s.ball(x + 15 * a, y + 15 * b, 9, 9, BOT[int(g.integers(9))], .42, .3, .6) for a, b in ((0, -1), (-1, 0), (1, 0), (0, 1), (0, 0))]
    [(s.line(D * i - 256, 8, D * i, 264, 6, (186, 128, 78), .46), s.line(D * i, 8, D * i - 256, 264, 6, (186, 128, 78), .46)) for i in range(21)]; s.rect(0, 264, W, 56, (80, 46, 30), .25); [s.paint(s.rrect(20 + 126 * i, 272, 104, 40, 4), (196, 150, 98), .34) for i in range(8)]
    # Hawthorne Auto Clinic: benches, tool chests, hoses, a car up on the lift, fluorescent tubes
    s.use("GARAGE", (198, 194, 184), .30); W, H = s.w, s.ht; [s.rect(0, y, W, 2, (150, 146, 138), .2) for y in range(0, 250, 24)]; s.rect(0, 250, W, 134, (92, 86, 82), .16); [s.rect(80 + 250 * i, 10, 190, 10, W_, 1.0) for i in range(4)]
    for i in range(7): x = 10 + 146 * i; s.rect(x, 90, 132, 8, (120, 90, 60), .3); [s.rect(x + 4 + 16 * j, 66, 13, 24, g.uniform(40, 230, 3), .3) for j in range(8)]
    for i in range(5): x, c = 30 + 200 * i, ((178, 36, 36), (40, 84, 150), (178, 36, 36), (60, 60, 64), (196, 150, 40))[i]; s.rect(x, 200, 120, 130, c, .26); [s.rect(x + 6, 208 + 20 * j, 108, 3, (230, 230, 226), .3) for j in range(6)]; s.rect(x - 8, 190, 136, 10, (150, 110, 70), .3)
    s.rect(350, 168, 350, 7, (96, 100, 104), .25); [s.rect(x, 98, 5, 92, (96, 100, 104), .25) for x in (352, 524, 694)]; [(s.rect(362 + 41 * k, 132, 35, 36, ((206, 178, 130), (190, 60, 44), (70, 110, 160), (206, 178, 130))[k % 4], .3), s.rect(369 + 41 * k, 144, 21, 9, (236, 234, 226), .35)) for k in range(8)]      # boxed parts; the cars and lifts are modelled
    [ring_line(s, 760 + 46 * i, 140, 17, 40, 6, (26, 26, 28), .1) for i in range(5)]; [s.ball(60 + 26 * i, 350, 24, 26, (30, 30, 32), .1, .15, .6) for i in range(5)]
    # the pub: wood panelling, screens, the lit bottles, a row of taps
    s.use("PUB", (120, 70, 42), .26); wood(0, .28, 71); [glow(x, 96, 120, .5) for x in (170, 510, 850)]; [s.rect(x, 0, 3, 384, (70, 40, 26), .15) for x in range(0, W, 64)]
    for x in (60, 430, 800): s.rect(x, 20, 164, 96, (10, 10, 12), .1); s.rect(x + 6, 26, 152, 84, (44, 136, 70), .85); s.rect(x + 6, 26, 152, 22, (60, 90, 120), .8); [s.ball(x + g.uniform(16, 150), g.uniform(56, 104), 3, 6, c, .9, 0, .9) for c in ((240, 70, 60), W_) * 5]
    for x0, x1 in ((250, 410), (620, 780)): [(s.rect(x0, b, x1 - x0, 6, (236, 190, 120), .8), bottles(s, g, x0 + 4, x1 - 2, b, 46, 64)) for b in (86, 158)]
    s.rect(60, 150, 180, 92, (28, 30, 32), .1); [s.rect(74, 162 + 15 * i, int(g.integers(70, 130)), 5, ((240, 200, 110), (230, 230, 222), (230, 120, 90))[i % 3], .7) for i in range(5)]; s.rect(430, 196, 180, 26, (196, 200, 204), .5); [(s.rect(440 + 20 * i, 160, 8, 38, ((200, 50, 44), (240, 190, 60), (60, 110, 180), (240, 240, 236))[i % 4], .6), s.rect(442 + 20 * i, 196, 4, 16, (230, 232, 234), .5)) for i in range(8)]
    s.rect(0, 244, W, 14, (196, 130, 76), .45); s.rect(0, 258, W, 126, (88, 50, 32), .2); [frame_rect(s, 16 + 128 * i, 272, 100, 96, 5, (130, 80, 50), .25) for i in range(8)]
    # Hawthorne Auto Clinic's front office: staggered planks, clock, hanging plants, monitors
    s.use("OFFICE", (160, 110, 66), .34); H = s.ht
    for r in range(13):
        x = -int(g.integers(0, 90))
        while x < W: w = int(g.integers(90, 220)); c = ((176, 122, 72), (150, 100, 58), (196, 146, 92), (92, 70, 54), (64, 54, 48))[int(g.choice(5, p=(.32, .28, .2, .12, .08)))]; s.rect(x + 1, r * 20, w - 2, 19, c, .36); x += w
    s.paint(s.disc(520, 74, 50), (40, 38, 36), .15); s.paint(s.disc(520, 74, 42), (238, 234, 222), .6); s.line(520, 74, 520, 44, 4, INK, 0); s.line(520, 74, 542, 84, 4, INK, 0)
    for x in (80, 330, 930): [s.ball(x + g.normal(0, 24), 40 + g.uniform(0, 80), 11, 8, (70, 130, 60), .36, .05, .6) for _ in range(40)]; s.ball(x, 34, 22, 15, (236, 232, 222), .4, .1, .7)
    s.rect(0, 226, W, 30, (196, 146, 96), .45); [(s.rect(x, 168, 100, 60, (26, 28, 32), .1), s.rect(x + 46, 226, 10, 8, (26, 28, 32), .1)) for x in (170, 400, 640, 800)]
    # 4351's waiting room as in the sale flyer: peach walls, wood blinds, framed print, chairs, octagon window
    s.use("CLINIC", (226, 186, 148), .50); s.rect(0, 0, W, 26, (246, 242, 234), .8); [s.rect(120 + 320 * i, 8, 150, 10, W_, 1.0) for i in range(3)]; s.rect(0, 226, W, 30, (96, 92, 80), .25); s.rect(0, 218, W, 8, (240, 226, 206), .5)
    for x in (300, 620): s.rect(x - 8, 56, 136, 126, W_, .6); s.rect(x, 64, 120, 110, (236, 176, 112), .85); [s.rect(x, 64 + 8 * j, 120, 2, (176, 116, 68), .5) for j in range(14)]
    s.rect(478, 76, 84, 74, (70, 46, 34), .2); s.rect(486, 84, 68, 58, (190, 206, 214), .5); s.paint(s.disc(860, 100, 34), W_, .9); s.paint(s.disc(860, 100, 26), (226, 240, 250), 1.0); s.rect(20, 40, 190, 120, (150, 84, 54), .4); s.rect(32, 52, 166, 100, (246, 236, 216), .75); s.rect(0, 160, 230, 66, (190, 110, 74), .42)
    [(s.rect(x, 168, 46, 30, (84, 84, 90), .3), s.rect(x - 3, 196, 52, 8, (84, 84, 90), .3), s.rect(x - 3, 180, 5, 44, (150, 92, 56), .35), s.rect(x + 44, 180, 5, 44, (150, 92, 56), .35)) for x in (440, 510, 580, 760, 830)]; [s.ball(260 + g.normal(0, 16), 176 + g.normal(0, 18), 12, 6, (64, 120, 60), .36, .05, .6) for _ in range(26)]
    s.use("BARBER", (226, 222, 212), .42); s.rect(0, 190, 512, 66, (70, 60, 56), .2); s.rect(0, 176, 512, 14, (170, 120, 76), .4)
    for i in range(3): x = 16 + 166 * i; s.rect(x, 20, 148, 146, (60, 44, 34), .25); s.rect(x + 7, 27, 134, 132, (196, 210, 214), .62); s.ball(x + 74, 92, 40, 50, (214, 206, 190), .6, .05, .9); [s.ball(x + 12 + 31 * k, 16, 7, 7, (255, 236, 190), 1.0, .2, .95) for k in range(5)]; [s.rect(x + 10 + 15 * k, 152, 9, 24, g.uniform(60, 230, 3), .45) for k in range(8)]; s.ball(x + 74, 214, 46, 26, (150, 34, 34), .3, .15, .6)
    s.use("CANN", (206, 216, 196), .46); s.rect(0, 0, 512, 34, (54, 84, 62), .4); s.paint(s.text("geo", "HAWTHORNE CANNABIS", 90, 8, 332, 18), W_, .9)
    for r in range(4): s.rect(12, 86 + 46 * r, 488, 6, (186, 136, 84), .6); [(s.paint(s.rrect(20 + 30 * i, 56 + 46 * r, 21, 30, 5), ((226, 232, 226), (70, 110, 80), (200, 150, 90), (120, 90, 150), (226, 180, 70))[int(g.integers(5))], .6), s.rect(23 + 30 * i, 68 + 46 * r, 15, 9, W_, .6)) for i in range(16)]
    s.rect(0, 238, 512, 18, (90, 86, 80), .2)
    for i, (wall, lamp) in enumerate((((240, 206, 150), .8), ((196, 176, 150), .40))):                                                         # two cottage rooms
        s.use(f"COTT{i}", wall, .66 * lamp + .04); glow(178, 92, 66, .7 * lamp); s.rect(0, 206, 256, 50, (116, 80, 54), .3 * lamp); s.rect(174, 110, 6, 96, (60, 54, 50), .2); s.paint(fill((256, 256), [[(154, 112), (202, 112), (192, 78), (164, 78)]]), (255, 232, 180), 1.0 * lamp); s.rect(18, 150, 110, 58, (120, 76, 66), .3 * lamp); s.rect(50, 60, 60, 46, (70, 100, 110), .35 * lamp); [s.ball(40 + 18 * k, 212 - 8 * (k % 2), 12, 14, ((80, 130, 70), (236, 190, 70), (226, 110, 90))[k % 3], .4 * lamp, .05, .7) for k in range(10)]
        f = .74 + .26 * np.abs(np.sin(np.arange(34) / 6.0)); [(s.A.__setitem__((slice(None), k), .88 * f[None, :, None]), s.M.__setitem__((slice(None), k), .88 * f[None, :, None] * np.array((.5, .44, .34)) * lamp)) for k in (slice(0, 34), slice(222, 256))]
    s.use("MENUB", (30, 32, 34), .1); [s.rect(20, 20 + 18 * i, int(g.integers(120, 210)), 6, W_, .6) for i in range(12)]
    s.use("BLINDS", (226, 214, 190), .34); y = np.mgrid[0:256, 0:256][0]; f = .72 + .28 * ((y % 12) / 12); s.A[:] *= f[..., None]; s.A[y % 12 < 2] *= .55; s.M[:] = s.A * np.array((.42, .36, .26))
    return np.clip(s.a, .004, 1), normal_from(s.h, 1.4), np.dstack([np.ones((N, N)), s.r, met]), np.clip(s.e, 0, 1)


CRM_ = (244, 232, 204)


# ------------------------------------------------------------------------------------------------ brick, facade and ground sheets
def ramp(t, *cols):
    """Blend through sRGB byte colours with t in 0..1."""
    C = np.array(cols, float) / 255; t = np.clip(t, 0, 1) * (len(C) - 1); i = np.minimum(t.astype(int), len(C) - 2); f = (t - i)[..., None]; return C[i] * (1 - f) + C[i + 1] * f


def tex_brick():
    """Painted common brick, 48 courses of 15: near-white, so mauve, dark green or red paint is carried by the vertex colour."""
    g = np.random.default_rng(1947); R, C = 48, 15; y, x = np.mgrid[0:N, 0:N] + .5; r = (y / N * R).astype(int); xs = (x / N * C + (r % 2) * .5 + .03 * (r % 5)) % C; c = xs.astype(int); fx, fy = xs - c, y / N * R - r; fine, mid = noise(N, N, 3.2, 3.2, .3, 30, seed=1), noise(N, N, 3.2, 3.2, 1.2, .3, seed=2)
    e = np.minimum(np.minimum(fx, 1 - fx) * N / C, np.minimum(fy, 1 - fy) * N / R) - 2.6 - 1.6 * (mid - .5); j = np.clip(1 - e / 2, 0, 1); t = g.random((R, C))[r, c]
    a = (.78 + .15 * t + .12 * (mid - .5) + .14 * (fine - .5)) * (1 - .34 * j); a = a[..., None] * (np.array([1, .99, .97]) + .05 * (t[..., None] - .5) * np.array([1, 0, -1])); h = np.clip(e / 5, 0, 1) * (.72 + .22 * t) + .16 * fine; return a, h, .66 + .16 * j + .10 * (fine - .5), np.zeros((N, N))


def facade_band(k, h, hm, wm):
    """albedo, height, roughness, metal for one band of the facade sheet."""
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 100 + 17 * s + len(k) * 7 + ord(k[0])); fine, mid = n(.3, 20, s=1), n(1.2, .4, s=2); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N)); tri = lambda a, t=(1, 1, 1): a[..., None] * np.array(t, float); g = np.random.default_rng(len(k) + ord(k[0]))
    if k == "STUCCO": a = one * (.94 + .06 * (mid - .3) + .10 * (fine - .5)) * (1 - .06 * np.clip((n(1.4, .2, 3, 5) - .55) * 4, 0, 1)); return tri(a), .6 * fine + .3 * mid, .90 * one, 0
    if k in ("CMU", "BLOCK"):                           # 20 x 40 cm block in running bond: split-faced on the front, smooth and painted on the flanks
        rw = y // (h // round(hm / .2)); ch = h // round(hm / .2); xs = (x + (rw % 2) * 32) % 64; c = ((x + (rw % 2) * 32) % N) // 64; j = np.clip(2.6 - np.minimum(np.minimum(xs, 63 - xs), np.minimum(y % ch, ch - 1 - y % ch)), 0, 1); t = g.random((16, 33))[rw % 16, c]
        if k == "BLOCK": return tri((.90 + .07 * (t - .5) + .08 * (mid - .5) + .05 * (fine - .5)) * (1 - .20 * j)), .6 * (1 - j) + .15 * fine, .72 * one, 0
        rock = n(.75, 2.5, 40, 7); a = (.80 + .46 * (rock - .5) + .14 * (t - .5) + .20 * (fine - .5)) * (1 - .30 * j); return tri(a), 1.5 * rock * (1 - j) + .25 * fine, .62 * one, 0
    if k == "LAPW": p = (y / h * 4) % 1; gr = noise(h, N, hm * 8, wm, 1.0, .5, seed=63); t = g.random((4, 9))[(y / h * 4).astype(int) % 4, (x + (y / h * 4).astype(int) * 517) % N // 256]; a = (.84 + .12 * p + .08 * (t - .5)) * (.94 + .14 * (gr - .5) + .05 * (fine - .5)); return tri(np.where(p < .045, a * .42, a)), 1.2 * (1 - p), .62 * one, 0
    if k == "FENCE": pw = N / 124; c = (x // pw).astype(int); u = x % pw; gr = noise(h, N, hm, wm * .12, 1.0, .5, seed=64); a = (.74 + .26 * g.random(125)[c] + .30 * (gr - .5)) * np.where(u < 1.6, .45, 1); return tri(a, (1, .96, .90)), .5 * gr - (u < 1.6), .8 * one, 0
    if k == "CANVAS": return tri(.94 + .08 * (mid - .5) + .06 * (fine - .5) - .12 * (x % 128 < 2)), .3 * fine + .4 * mid, .85 * one, 0
    if k == "RIBBED": p = (x % 28) / 28; a = .66 + .44 * np.abs(p - .5) * 2; return tri(a * (.95 + .1 * (mid - .5))), np.abs(p - .5) * 2, .7 * one, 0
    if k == "WOOD": gr = noise(h, N, hm * 9, wm * .7, 1.0, .5, seed=61); pl = y % 24 < 1.5; a = (.72 + .50 * (gr - .1)) * np.where(pl, .6, 1); return tri(a, (1, .98, .95)), gr * .5 - pl, .55 * one, 0
    if k == "METAL": return tri(one * (.90 + .12 * mid)), .5 * one, .36 + .18 * mid, .55
    if k == "STEEL": return tri(one * (.90 + .14 * (mid - .3))), .5 + .1 * fine, .46 + .16 * mid, .35
    return tri(.92 + .08 * mid + .04 * (fine - .5)), .5 + .1 * fine, .48 + .12 * mid, 0                # PAINT


def ground_band(k, h, hm, wm):
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 300 + 13 * s + ord(k[0]) + len(k)); fine, mid = n(.25, 30, s=1), n(1.3, .3, s=2); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N)); g = np.random.default_rng(8); tri = lambda a, t=(1, 1, 1): a[..., None] * np.array(t, float)
    if k == "MEMB": d = np.clip((n(1.3, .15, 4, 3) - .55) * 3, 0, 1); lap = np.clip(1 - np.abs(x % 256 - 128) / 2.5, 0, 1); a = .86 - .09 * d * (.6 + .6 * fine) - .10 * lap + .05 * (fine - .5); return tri(a, (.99, 1, .99)), .2 * fine + .5 * lap - .2 * d, .62 + .25 * d, 0
    if k == "SHINGLE": ch = h / 24; r = (y // ch).astype(int); cw = N / 64; q = x + (r % 2) * cw / 2; t = g.random((24, 64))[r % 24, (q // cw).astype(int) % 64]; v = (y % ch) / ch; e = (q % cw < 1.5) | (v > .90); a = (.37 + .15 * t + .22 * (fine - .5) + .10 * (mid - .5)) * np.where(e, .6, 1); return tri(a, (1, .99, .99)), .6 * fine + .6 * v - .6 * e, .95 * one, 0
    if k == "PAVER": cw, ch = N / 64, h / 16; r = (y // ch).astype(int); xs = (x + (r % 2) * cw / 2) % N; u, v = xs % cw, y % ch; j = np.clip(2.0 - np.minimum(np.minimum(u, cw - u), np.minimum(v, ch - v)), 0, 1); t = g.random((16, 65))[r % 16, (xs // cw).astype(int)]; a = (.78 + .18 * t + .12 * (mid - .5) + .12 * (fine - .5)) * (1 - .45 * j); return tri(a), .8 * (1 - j) + .2 * fine, .9 * one, 0
    if k == "FLAG": q = np.maximum(np.clip(1 - (np.minimum(x % 192.0, 192 - x % 192.0) - 1.5) / 2, 0, 1) * (x < 2040), np.clip(1 - (np.minimum(y % (h / 2), h / 2 - y % (h / 2)) - 1.5) / 1.5, 0, 1)); a = np.where(n(0, 6, 13, 3) > .96, .84, 1) * (.64 + .10 * (mid - .5) + .14 * (fine - .5)) * (1 - .42 * q); return tri(a, (1, .985, .95)), .4 * fine + .3 * mid - .9 * q, .90 - .06 * mid, 0
    if k == "ASPHALT": cr = np.abs(n(1.1, .2, 6, 5) - .5) < .006; a = (.27 + .16 * (fine - .5) + .10 * (mid - .5)) * np.where(cr, .55, 1); return tri(a, (1, .99, .98)), .6 * fine - .5 * cr, .94 * one, 0
    return ramp(.2 + .8 * (fine - .1), (48, 36, 28), (78, 60, 46), (116, 94, 74)), fine, .96 * one, 0       # SOIL


def sheet(mat, fn, ks):
    al, nr, om = np.zeros((N, N, 3)), np.zeros((N, N, 3)), np.ones((N, N, 3)); bands, rows = SHEETS[mat]
    for k, (h, hm, wm, _) in bands.items():
        r = slice(*rows[k]); t = fn(k, h, hm, wm); ht = np.broadcast_to(t[1], (h, N)).astype(float); al[r] = np.clip(t[0], .004, 1); nr[r] = normal_from(ht, ks.get(k, 1.6)); om[r, :, 0] = np.clip(.72 + .5 * blur(ht, 2), .6, 1); om[r, :, 1] = np.clip(t[2], .05, 1); om[r, :, 2] = t[3]
    return al, nr, om


def textures():
    """Material -> (albedo, normal, ORM[, emission]); the cutouts are (RGBA albedo, emission). Every sheet is 2048 x 2048."""
    a, h, r, m = tex_brick(); brick = (np.clip(a, .004, 1), normal_from(h, 2.4), np.dstack([np.clip(.68 + .42 * blur(h, 2), .6, 1), np.clip(r, .05, 1), m]))
    return {"HC_Brick": brick, "HC_Facade": sheet("HC_Facade", facade_band, {"PAINT": .4, "STEEL": .5, "METAL": .4, "CMU": 3.4, "RIBBED": 2.4, "LAPW": 2.0, "CANVAS": .6}), "HC_RoofGround": sheet("HC_RoofGround", ground_band, {"SHINGLE": 2.2}), "HC_Interior": tex_interior(), "HC_Signage": tex_signage(), "HC_DecalCutouts": tex_cutouts()}


# ------------------------------------------------------------------------------------------------ Blender: materials, objects, export
def load_img(tmp, name, a, data):
    """Write the PNG to disk, load it, reload it from disk, then pack: generated buffers can embed black in 5.3."""
    p = tmp / f"{name}.png"; write_png(p, a); im = bpy.data.images.load(str(p)); im.name = name; im.colorspace_settings.name = "Non-Color" if data else "sRGB"; im.reload(); im.pack(); return im


GLASS = {"HC_GlassClear": ((.050, .060, .062), .22, .05), "HC_GlassTint": ((.030, .038, .046), .48, .06)}
CUTOUT, CUTOFF = "HC_DecalCutouts", .45
EMIT = {"HC_Signage": 1.7, "HC_Interior": 1.1, CUTOUT: .21}


def make_materials(tmp, tex):
    mats = {}
    for name in MATS:
        m = bpy.data.materials.new(name); m.use_nodes = True; nt = m.node_tree; bs = nt.nodes["Principled BSDF"]; L = nt.links.new; mats[name] = m
        if name in GLASS:
            c, a, r = GLASS[name]; bs.inputs["Base Color"].default_value = (*c, 1); bs.inputs["Alpha"].default_value = a; bs.inputs["Roughness"].default_value = r
            if hasattr(m, "surface_render_method"): m.surface_render_method = "BLENDED"
            continue
        t = tex[name]

        def node(im): q = nt.nodes.new("ShaderNodeTexImage"); q.image = im; return q
        vc = nt.nodes.new("ShaderNodeVertexColor"); vc.layer_name = "Color"; mx = nt.nodes.new("ShaderNodeMix"); mx.data_type = "RGBA"; mx.blend_type = "MULTIPLY"; mx.inputs[0].default_value = 1.0; alb = node(load_img(tmp, name + "_albedo", t[0], False))
        L(alb.outputs["Color"], mx.inputs[6]); L(vc.outputs["Color"], mx.inputs[7]); L(mx.outputs[2], bs.inputs["Base Color"]); emi = t[3] if len(t) > 3 else None
        if name == CUTOUT: L(alb.outputs["Alpha"], bs.inputs["Alpha"]); bs.inputs["Roughness"].default_value = .8; emi = t[1]
        else:
            nm = nt.nodes.new("ShaderNodeNormalMap"); L(node(load_img(tmp, name + "_normal", t[1], True)).outputs["Color"], nm.inputs["Color"]); L(nm.outputs["Normal"], bs.inputs["Normal"])
            sp = nt.nodes.new("ShaderNodeSeparateColor"); L(node(load_img(tmp, name + "_orm", t[2], True)).outputs["Color"], sp.inputs[0]); L(sp.outputs[1], bs.inputs["Roughness"]); L(sp.outputs[2], bs.inputs["Metallic"])
        if emi is not None: L(node(load_img(tmp, name + "_emission", emi, False)).outputs["Color"], bs.inputs["Emission Color"]); bs.inputs["Emission Strength"].default_value = EMIT[name]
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
    root = bpy.data.objects.new("HawCommonGrounds_Markers", None); sc.objects.link(root)
    for n, p, R, sca in MARK:
        e = bpy.data.objects.new(n, None); sc.objects.link(e); e.parent = root; r = TO_B @ Matrix(R.tolist()) @ TO_B.transposed(); e.matrix_world = Matrix.Translation(TO_B @ Vector(p)) @ r.to_4x4() @ Matrix.Diagonal((sca[0], sca[2], sca[1], 1))


def patch_glb(path):
    """Set outright the material flags the exporter guesses at, and share each ORM map as occlusion."""
    b = path.read_bytes(); n = struct.unpack_from("<I", b, 12)[0]; j = json.loads(b[20:20 + n]); rest = b[20 + n:]
    for m in j["materials"]:
        k = m["name"]; m.pop("alphaCutoff", None); m["alphaMode"] = "BLEND" if k in GLASS else "MASK" if k == CUTOUT else "OPAQUE"; m["doubleSided"] = k in GLASS or k == CUTOUT; t = m["pbrMetallicRoughness"].get("metallicRoughnessTexture")
        if k == CUTOUT: m["alphaCutoff"] = CUTOFF; m["pbrMetallicRoughness"].update(metallicFactor=0.0, roughnessFactor=.8)
        if t: m["occlusionTexture"] = {"index": t["index"]}
    s = json.dumps(j, separators=(",", ":")).encode(); s += b" " * (-len(s) % 4); path.write_bytes(struct.pack("<4sII", b"glTF", 2, 20 + len(s) + len(rest)) + struct.pack("<I4s", len(s), b"JSON") + s + rest)


# ------------------------------------------------------------------------------------------------ checks
OBJECTS = ("HawCommon_AutoClinic4307", "HawCommon_Coffeehouse4321", "HawCommon_Cottages4325", "HawCommon_Pub4343", "HawCommon_Clinic4351", "HawCommon_Shops4300", "HawCommon_Signage", "HawCommon_Interior", "HawCommon_Site")
KINDS = {"BOX_": 60, "FLOOR_": 40, "PROP_": 50, "POLE_": 15}                                       # least number of each marker kind
# What to cut out of the old city shell: each rectangle holds one old building and nothing of its neighbours. (x, z, width, depth)
SHELL_CUTS = {"1S2E06BC-18800-B1": (317.1, -196.7, 19.8, 30.6), "1S2E06BC-18500-B1": (345.6, -197.9, 11.8, 31.1), "1S2E06BC-18400-B1": (358.4, -201.7, 9.7, 35.0),
              "1S2E06BC-18300-B1": (374.5, -196.2, 12.0, 29.4), "1S2E06BC-18200-B1": (387.8, -192.4, 13.8, 25.4), "1S2E06CB-9800-B1": (330.7, -146.0, 16.2, 17.9)}


def check_geometry():
    """Everything that can be proved without Blender. Returns the triangle count."""
    tris, stats, mats = 0, {}, {}; lo, hi = np.full(3, 1e9), np.full(3, -1e9)
    for m, regs in (("HC_Interior", IREG), ("HC_Signage", SREG), ("HC_DecalCutouts", CREG)):         # pictures must not overlap each other
        seen = np.zeros((N // 16, N // 16), int)
        for n, (x, y, w, h) in regs.items(): assert not any(q % 16 for q in (x, y, w, h)) and x + w <= N and y + h <= (SW_Y if m == "HC_Signage" else N) and (m != "HC_Interior" or y >= 512), n; seen[y // 16:(y + h) // 16, x // 16:(x + w) // 16] += 1
        assert seen.max() == 1, f"{m} pictures overlap"
    for (o, m), b in BUCKETS.items():
        v = np.array(b.v); assert np.isfinite(v).all() and np.isfinite(np.array(b.uv)).all(), (o, m); assert len(b.v) == len(b.uv) == len(b.c) and len(b.f) == len(b.s), (o, m)
        t = sum(len(f) - 2 for f in b.f); tris += t; stats[o] = stats.get(o, 0) + t; mats[m] = mats.get(m, 0) + t; lo, hi = np.minimum(lo, v.min(0)), np.maximum(hi, v.max(0)); assert min(np.linalg.norm(normal([v[i] for i in f])) for f in b.f) > 1e-7, (o, m, "degenerate face")
        if m != "HC_Brick": vv = np.array(b.uv)[:, 1]; assert vv.min() >= 0 and vv.max() <= 1, (o, m, "v leaves the sheet")
    print(f"lowest grade {DEM_MIN:.2f}, foundations to {Y_SKIRT:.2f} ({DEM_MIN - Y_SKIRT:.2f} m below); floors 4307 {FA:.2f}  4321 {FB:.2f}  4325 {FC:.2f}  4343 {FD:.2f}  4351 {FE:.2f}  4300-4316 {F3:.2f} / {F2:.2f} / {F1:.2f}"); print("triangles", stats, "total", tris); print("by material", mats)
    kinds = {k: sum(m[0].startswith(k) for m in MARK) for k in KINDS}; print("markers", len(MARK), kinds); print("bounds", lo.round(3), hi.round(3)); print("shell_cuts (Rect2 x, z, width, depth):"); [print(f"  {k}  Rect2({', '.join(f'{q:.1f}' for q in r)})") for k, r in SHELL_CUTS.items()]
    assert set(stats) == set(OBJECTS) and set(mats) == set(MATS), (stats, mats); check_bounds(lo, hi); assert MIN_TRIS <= tris <= MAX_TRIS, f"{tris} triangles"; assert sum(kinds.values()) == len(MARK) and all(kinds[k] >= v for k, v in KINDS.items()), kinds; check_markers(); check_shell_cuts(); return tris


def check_bounds(lo, hi):
    """Walls stay on the surveys; only awnings, eaves, planting, the patio fence and sidewalk furniture may reach past them."""
    for got, a, b, what in ((lo[0], AX0 - 1.3, AX0, "west"), (hi[0], RING_E[0][0], 402.9, "east"), (lo[2], CZ0 - .6, CZ0, "north"), (hi[2], RING_F[3][1], RING_F[3][1] + .3, "south"), (lo[1], Y_SKIRT - .01, Y_SKIRT + .01, "foundation"), (hi[1], C_RG, C_RG + .7, "top")): assert a - .01 <= got <= b + .01, f"{what}: {got:.3f} outside {a:.3f} .. {b:.3f}"
    for R in RINGS.values(): assert dem_min(R) - Y_SKIRT >= 1.20, "foundation too shallow"
    for x0, x1, z0, z1, f in ((AX0, AX1, -192.6, AZ1, FA), (346.1, 356.9, -177.3, -167.3, FB), (375.0, 385.9, -177.6, -167.4, FD), (EX0, EX1, -174.0, EZ1, FE), (341.8, 346.3, -145.4, -138.4, F1), (337.0, 341.7, -145.4, -138.4, F2), (331.3, 336.9, -145.4, -138.4, F3)):
        assert max(dem(x, z) for x in np.linspace(x0, x1, 12) for z in np.linspace(z0, z1, 12)) < f - .01, f"terrain breaks through the floor at {f}"


def check_markers():
    """Every collider is a right-handed, unsheared box with real size, and every way in is level and clear."""
    for n, p, R, s in MARK: assert np.allclose(R.T @ R, np.eye(3), atol=1e-6) and np.linalg.det(R) > .999 and min(s) > .01, n

    def ground(x, z, f):
        best = -1e9                                     # highest walkable surface below head height
        for n, p, R, s in MARK:
            if n.startswith("FLOOR"):
                up = R[:, 1]; q = V(x, f + .8, z); y = q[1] - ((q - np.array(p)) @ up - s[1] / 2) / up[1]; l = np.abs(R.T @ (V(x, y, z) - np.array(p))) - np.array(s) / 2
                if y < f + .5 and max(l) < 1e-3: best = max(best, y)
        return best
    hits = lambda x, y, z, r, kinds: [n for n, p, R, s in MARK if n.startswith(kinds) and (lambda l: l[0] < r and l[1] < .6 and l[2] < r)(np.abs(R.T @ (V(x, y + 1.0, z) - np.array(p))) - np.array(s) / 2)]
    for name, a, b, f in DOORS:                         # a walker 1.7 m tall going in from the sidewalk
        last = walk(*a)
        for t in np.linspace(0, 1, 60):
            x, z = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t; y = ground(x, z, f); assert y > -1e8, f"{name}: no floor at {x:.2f}, {z:.2f}"; assert abs(y - last) < .09, f"{name}: step of {y - last:.3f} m at {x:.2f}, {z:.2f}"; last = y; h = hits(x, y, z, .25, ("BOX_", "PROP_")); assert not h, f"{h} blocks {name} at {x:.2f}, {z:.2f}"
        assert abs(last - f) < .03, f"{name}: ends {last - f:+.3f} m off the floor"
    for a, b, z in ((AX0 + .6, EX1, -165.42), (331.6, 346.3, -146.62)):                               # both public walks stay open from end to end
        for x in np.arange(a, b, .2): h = hits(x, walk(x, z), z, .28, ("BOX_", "PROP_", "POLE_")); assert not h, f"{h} blocks the sidewalk at x {x:.1f}"
    print(f"{len(DOORS)} entrances walked, both sidewalks clear")


def check_shell_cuts():
    """Each rectangle covers its own survey footprint and keeps clear of every other surveyed building."""
    for (i, (x, z, w, d)), R in zip(SHELL_CUTS.items(), RINGS.values()):
        assert all(x < a < x + w and z < b < z + d for a, b in R), i
        for o, ring in OTHERS: assert o == i or not any(x < a + (c - a) * t < x + w and z < b + (e - b) * t < z + d for (a, b), (c, e) in zip(ring, ring[1:]) for t in np.linspace(0, 1, 41)), f"shell_cut {i} reaches {o}"


def verify_glb(path):
    data = path.read_bytes(); n = struct.unpack_from("<I", data, 12)[0]; g = json.loads(data[20:20 + n]); blob = data[28 + n:]; tris, lo, hi = 0, np.full(3, 1e9), np.full(3, -1e9); names = {q["name"]: q for q in g["nodes"]}
    for q in (*OBJECTS, "HawCommonGrounds_Markers"): assert q in names, f"missing node {q}"
    for q in OBJECTS: assert not any(k in names[q] for k in ("translation", "rotation", "scale", "matrix")), f"{q} is not at the origin"
    kids = [g["nodes"][i]["name"] for i in names["HawCommonGrounds_Markers"]["children"]]; assert len(kids) == len(MARK) and all(sum(k.startswith(p) for k in kids) >= v for p, v in KINDS.items())
    for m in g["meshes"]:
        for p in m["primitives"]:
            a = g["accessors"][p["attributes"]["POSITION"]]; tris += g["accessors"][p["indices"]]["count"] // 3; lo, hi = np.minimum(lo, a["min"]), np.maximum(hi, a["max"]); mat = g["materials"][p["material"]]["name"]; assert "TEXCOORD_0" in p["attributes"] and ("COLOR_0" in p["attributes"] or mat in GLASS), mat
    check_bounds(lo, hi); assert MIN_TRIS <= tris <= MAX_TRIS, tris; mats = {m["name"]: m for m in g["materials"]}; assert set(mats) == set(MATS), sorted(mats)
    for k, (_, al, _) in GLASS.items(): assert mats[k]["alphaMode"] == "BLEND" and abs(mats[k]["pbrMetallicRoughness"]["baseColorFactor"][3] - al) < .01
    for k, m in mats.items():
        if k in GLASS: continue
        assert "baseColorTexture" in m["pbrMetallicRoughness"], f"{k} lost its albedo"
        if k != CUTOUT: assert "metallicRoughnessTexture" in m["pbrMetallicRoughness"] and "normalTexture" in m and "occlusionTexture" in m, f"{k} lost a map"
    assert mats[CUTOUT]["alphaMode"] == "MASK"
    for k in ("HC_Interior", "HC_Signage", CUTOUT): assert "emissiveTexture" in mats[k], k
    alpha = g["textures"][mats[CUTOUT]["pbrMetallicRoughness"]["baseColorTexture"]["index"]]["source"]; assert len(g["images"]) == 19, len(g["images"]); tmp = Path(tempfile.mkdtemp(prefix="hawcommon_verify_"))
    try:
        for i, im in enumerate(g["images"]):
            bv = g["bufferViews"][im["bufferView"]]; raw = blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]; assert raw[:8] == b"\x89PNG\r\n\x1a\n", im.get("name"); assert i != alpha or raw[25] == 6, "the cutout sheet lost its alpha"
            p = tmp / f"{i}.png"; p.write_bytes(raw); q = bpy.data.images.load(str(p)); q.colorspace_settings.name = "Non-Color"; a = np.empty(len(q.pixels), np.float32); q.pixels.foreach_get(a); a = a.reshape(-1, q.channels)[:, :3]
            print(f"  PNG {im.get('name', i):<28} {q.size[0]}x{q.size[1]}  max {a.max() * 255:.0f}  mean {a.mean() * 255:.0f}  {len(raw) / 1e6:.2f} MB"); assert tuple(q.size) == (N, N) and a.max() > .5 and a.std() > .005, f"{im.get('name')} is black, flat or the wrong size"; bpy.data.images.remove(q)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    print(f"RESULT {path.name}: {tris} tris, {len(mats)} materials, {len(g['images'])} PNGs, {len(kids)} markers, {len(data) / 1e6:.1f} MB, bounds {lo.round(2)} .. {hi.round(2)}")


# ------------------------------------------------------------------------------------------------ inspection sheet
VIEWS = [("common_grounds_front", (354.0, FB + 2.0, -150.5), (355.6, FB + 2.3, -168.0), 24, 1.0), ("auto_clinic_43rd", (308.5, FA + 2.4, -156.0), (324.0, FA + 2.1, -174.0), 25, 1.0),      # name, eye, target, lens, daylight
         ("roofs_from_44th", (419.0, FE + 21.0, -140.0), (367.0, FE - 2.0, -174.0), 26, 1.0), ("dusk_taborly_corner", (341.5, FF + 1.9, -156.5), (339.6, FF + 1.9, -145.0), 23, .10)]


def studio_ground():
    """Street, sidewalks and yards for the render only: quads draped on the DEM, with the kerbs where the game has them."""
    out = []; cut = lambda a, b, n: np.linspace(a, b, n + 1); W0, W1 = 313.6, 405.6
    for name, xs, zs, lift in (("Street", cut(290, 440, 30), cut(CURB_N, CURB_S, 4), .05), ("Street", cut(290, W0, 4), cut(-215, CURB_N, 8), .05), ("Street", cut(W1, 440, 6), cut(-215, CURB_N, 8), .05), ("Street", cut(290, 329.1, 6), cut(CURB_S, -115, 6), .05), ("Sidewalk", cut(W0, W1, 24), cut(-166.5, CURB_N, 1), WALK - .01), ("Sidewalk", cut(W0, AX0, 1), cut(-205, -166.5, 8), WALK - .01), ("Sidewalk", cut(RING_E[0][0], W1, 1), cut(-205, -166.5, 8), WALK - .01),
                               ("Sidewalk", cut(329.1, 400, 16), cut(CURB_S, -145.4, 1), WALK - .01), ("Sidewalk", cut(329.1, 331.3, 1), cut(-145.4, -115, 6), WALK - .01), ("Yard", cut(AX0, 401, 20), cut(-215, -166.5, 10), 0), ("Yard", cut(331.3, 440, 20), cut(-145.4, -115, 6), 0)):
        out += [(name, [(x, dem(x, z) + lift, z) for x, z in ((a, d), (b, d), (b, c), (a, c))]) for a, b in zip(xs, xs[1:]) for c, d in zip(zs, zs[1:])]
    for xs, z in ((cut(W0, W1, 24), CURB_N), (cut(329.1, 400, 16), CURB_S)): out += [("Sidewalk", [(a, dem(a, z), z), (b, dem(b, z), z), (b, walk(b, z) - .01, z), (a, walk(a, z) - .01, z)]) for a, b in zip(xs, xs[1:])]     # kerb faces
    return out


STUDIO = {"Street": (.065, .065, .07), "Sidewalk": (.34, .33, .31), "Yard": (.10, .13, .06)}


def preview(out, tex, views=None, W=960, H=640):
    """Software z-buffer of the built mesh with its own textures: a look at the model without opening Blender."""
    out.mkdir(parents=True, exist_ok=True); lin = lambda a: np.where(a <= .04045, a / 12.92, ((a + .055) / 1.055) ** 2.4); T_ = {m: lin(t[0][..., :3]).astype(np.float32) for m, t in tex.items()}; E_ = {m: lin(t[3] if len(t) > 3 else t[1]).astype(np.float32) for m, t in tex.items() if len(t) > 3 or m == CUTOUT}; A_ = tex[CUTOUT][0][..., 3]; tiles = []; F = []
    for (o, m), b in BUCKETS.items():
        v, uv, c = np.array(b.v), np.array(b.uv), np.array(b.c)[:, :3]
        for f in b.f: F += [(m, v[[f[0], f[k], f[k + 1]]], uv[[f[0], f[k], f[k + 1]]], c[[f[0], f[k], f[k + 1]]]) for k in range(1, len(f) - 1)]
    for n, q in studio_ground(): q = np.array(q); F += [(n, q[[0, 1, 2]], None, None), (n, q[[0, 2, 3]], None, None)]
    F.sort(key=lambda t: t[0] in GLASS); sun = unit(V(-.45, .70, .60))
    for name, eye, to, lens, day in views or VIEWS:
        eye = V(*eye); fw = unit(V(*to) - eye); rt = unit(np.cross(fw, UP)); up = np.cross(rt, fw); foc = W * lens / 36; cam = np.array([rt, up, fw]); img = np.tile((np.array([.42, .55, .78]) * .9 if day > .5 else np.array([.03, .04, .09])).astype(np.float32), (H, W, 1)); zb = np.full((H, W), 1e9)
        for m, p, uv, c in F:
            n = normal(list(p)); q = (p - eye) @ cam.T; two = m in GLASS or m == CUTOUT or m in STUDIO
            if not two and n @ (p[0] - eye) >= 0: continue
            poly = [np.r_[q[i], uv[i] if uv is not None else (0, 0), c[i] if c is not None else (1, 1, 1)] for i in range(3)]; Q = []
            for i in range(3):                            # clip against the near plane
                a, b = poly[i], poly[(i + 1) % 3]
                if a[2] > .1: Q.append(a)
                if (a[2] > .1) != (b[2] > .1): k = (.1 - a[2]) / (b[2] - a[2]); Q.append(a + (b - a) * k)
            poly = Q
            for k in range(1, len(poly) - 1):
                t = np.array([poly[0], poly[k], poly[k + 1]]); w = 1 / t[:, 2]; X, Y = W / 2 + t[:, 0] * foc * w, H / 2 - t[:, 1] * foc * w; x0, x1, y0, y1 = max(0, int(X.min())), min(W, int(X.max()) + 1), max(0, int(Y.min())), min(H, int(Y.max()) + 1)
                if x0 >= x1 or y0 >= y1: continue
                d = (Y[1] - Y[2]) * (X[0] - X[2]) + (X[2] - X[1]) * (Y[0] - Y[2])
                if abs(d) < 1e-9: continue
                yy, xx = np.mgrid[y0:y1, x0:x1] + .5; a = ((Y[1] - Y[2]) * (xx - X[2]) + (X[2] - X[1]) * (yy - Y[2])) / d; b = ((Y[2] - Y[0]) * (xx - X[2]) + (X[0] - X[2]) * (yy - Y[2])) / d; g = 1 - a - b; iz = a * w[0] + b * w[1] + g * w[2]; z = 1 / np.maximum(iz, 1e-9); M = (a >= -1e-6) & (b >= -1e-6) & (g >= -1e-6) & (z < zb[y0:y1, x0:x1])
                if not M.any(): continue
                at = ((a[M][:, None] * w[0] * t[0, 3:] + b[M][:, None] * w[1] * t[1, 3:] + g[M][:, None] * w[2] * t[2, 3:]) * z[M][:, None]); sub = img[y0:y1, x0:x1]; nn = unit(n); nn = nn if nn @ (p[0] - eye) < 0 else -nn; L = (np.array([1, .94, .85]) * 2.2 * max(0, nn @ sun) + np.array([.42, .55, .78]) * (.75 + .25 * nn[1])) if day > .5 else np.array([.05, .065, .14])
                if m in GLASS: k_ = .16 if m == "HC_GlassClear" else .30; sub[M] = sub[M] * (1 - k_) + np.array([.10, .13, .16]) * k_ * (1 if day > .5 else .2); continue
                if m in STUDIO: col = np.array(STUDIO[m]) * L
                else:
                    iu, iv = (np.floor(at[:, 0] * N).astype(int)) % N, np.clip(((1 - at[:, 1]) * N).astype(int), 0, N - 1) if m != "HC_Brick" else (np.floor((1 - at[:, 1]) * N).astype(int)) % N; col = T_[m][iv, iu] * at[:, 2:5] * L + (E_[m][iv, iu] * (1.1 if day > .5 else 1.5) * (.16 if m == CUTOUT else 1) if m in E_ else 0)
                    if m == CUTOUT: K = A_[iv, iu] > CUTOFF; j = np.argwhere(M)[K]; sub[j[:, 0], j[:, 1]] = col[K]; zb[y0 + j[:, 0], x0 + j[:, 1]] = z[M][K]; continue
                sub[M] = col; zb[y0:y1, x0:x1][M] = z[M]
        s = np.clip(img * (1 if day > .5 else 1.25), 0, None); s = s * (1 + s / 4) / (1 + s) * 1.25; s = np.where(s <= .0031308, s * 12.92, 1.055 * np.clip(s, 1e-9, None) ** (1 / 2.4) - .055); write_png(out / f"{name}.png", s); tiles.append(s)
    if len(tiles) == 4: write_png(out / "sheet.png", np.vstack([np.hstack(tiles[:2]), np.hstack(tiles[2:])]))
    print(f"software preview: {out}")


def render_sheet(out):
    """Re-import the exported file into an empty scene and render what the game will get."""
    bpy.ops.wm.read_factory_settings(use_empty=True); bpy.ops.import_scene.gltf(filepath=str(OUT)); out.mkdir(parents=True, exist_ok=True); sc = bpy.context.scene; B = lambda p: Vector((p[0], -p[2], p[1]))
    for name, c in STUDIO.items():
        Q = [q for n, q in studio_ground() if n == name]; me = bpy.data.meshes.new(name); me.from_pydata([B(p) for q in Q for p in q], [], [tuple(range(4 * i, 4 * i + 4)) for i in range(len(Q))]); m = bpy.data.materials.new(name); m.use_nodes = True
        m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (*c, 1); m.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = .9; me.materials.append(m); sc.collection.objects.link(bpy.data.objects.new(name, me))
    w = bpy.data.worlds.new("Sky"); w.use_nodes = True; bg = w.node_tree.nodes["Background"]; sc.world = w; sun = bpy.data.lights.new("Sun", "SUN"); sun.color = (1, .94, .85); sun.angle = math.radians(2); so = bpy.data.objects.new("Sun", sun); sc.collection.objects.link(so)
    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam")); cam.data.clip_end = 500; sc.collection.objects.link(cam); sc.camera = cam; sc.render.engine = "CYCLES"; sc.cycles.samples = 64; sc.cycles.use_denoising = True; sc.cycles.transparent_max_bounces = 16
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 960, 640, 100; sc.render.image_settings.file_format = "PNG"; sc.view_settings.view_transform = "AgX"; tiles = []
    for name, at, to, lens, day in VIEWS:
        cam.location = B(at); cam.rotation_euler = (B(to) - B(at)).to_track_quat("-Z", "Y").to_euler(); cam.data.lens = lens
        so.rotation_euler = Vector(B((.45, -.70, -.60))).to_track_quat("-Z", "Y").to_euler(); sun.energy = 3.4 if day > .5 else 0.0; bg.inputs[0].default_value = (.42, .55, .78, 1) if day > .5 else (.16, .20, .42, 1); bg.inputs[1].default_value = .9 if day > .5 else .35
        p = out / f"{name}.png"; sc.render.filepath = str(p); bpy.ops.render.render(write_still=True); im = bpy.data.images.load(str(p)); a = np.empty(len(im.pixels), np.float32); im.pixels.foreach_get(a); tiles.append(a.reshape(im.size[1], im.size[0], im.channels)[::-1, :, :3].copy()); bpy.data.images.remove(im)
    write_png(out / "sheet.png", np.vstack([np.hstack(tiles[:2]), np.hstack(tiles[2:])])); print(f"inspection sheet: {out / 'sheet.png'} (1920x1280)")


def main():
    if "--dry-run" in ARGS:
        build(); keep = arg("--textures")
        if keep: keep.mkdir(parents=True, exist_ok=True)
        tex = textures()
        for name, t in tex.items():
            for k, a in zip(("albedo", "emission") if name == CUTOUT else ("albedo", "normal", "orm", "emission"), t):
                assert a.shape[:2] == (N, N) and a.shape[2] == (4 if name == CUTOUT and k == "albedo" else 3) and np.isfinite(a).all() and a[..., :3].max() > .5 and a.std() > .005, (name, k, a.max()); print(f"  {name}_{k:<9} {a.shape[1]}x{a.shape[0]}x{a.shape[2]}  max {a.max():.2f} mean {a.mean():.2f}")
                if keep: write_png(keep / f"{name}_{k}.png", a)
        if arg("--preview"): preview(arg("--preview"), tex)
        print("DRY RUN OK: nothing exported"); return
    if bpy is None: sys.exit("run this inside Blender, or pass --dry-run")
    bpy.ops.wm.read_factory_settings(use_empty=True); build(); tmp = Path(tempfile.mkdtemp(prefix="hawcommon_tex_"))
    try:
        to_objects(make_materials(tmp, textures())); OUT.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", export_yup=True, export_apply=False, export_image_format="AUTO", export_tangents=True, export_vertex_color="ACTIVE", export_all_vertex_colors=False, export_animations=False, export_cameras=False, export_lights=False)
        patch_glb(OUT); verify_glb(OUT)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    if RENDER: render_sheet(RENDER)


if __name__ == "__main__":
    main()
