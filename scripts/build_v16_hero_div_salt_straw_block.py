#!/usr/bin/env python3
"""
V16  SE DIVISION RESTAURANT ROW HERO  (3311-3377 SE Division St, north side: Theory 33, 3339 SE Division, Ava Gene's and Cicoria)
---------------------------------------------------------------------------------------------------------------------------------
Blender --background --python scripts/build_v16_hero_div_salt_straw_block.py [-- --render /tmp/v16_hero_div_salt_straw_sheet] [--out x.glb]
python3 scripts/build_v16_hero_div_salt_straw_block.py --dry-run [--textures DIR]     geometry, budget, bounds, texture checks; no Blender

Sources (looked at, not invented):
  data/buildings.geojson            three surveyed footprints, projected with the repo's LocalProjection constants
  godot_sim/data/sim_runtime.json   the DEM every foundation, apron and prop stands on
  PortlandMaps Summer 2024 ortho    roofs, both courtyard slots, balcony slots in the roof edge, green roof, north deck, striped side awning
  hackerarchitects.com, Theory 33   3311-3325, completed 2018: dark custom brick, operable bronze shutters, Juliet rails, THEORY33 canopy
  Architectural Record, Oct 2014    3339 head on: white stucco frame, black lap siding, staggered glass balconies, concrete ground floor
  Lorentz Bruun project page        3339 courtyard with its red steel screen; the Salt & Straw door, wood sign, menus and terrazzo counter
  Wikimedia Commons, 2016 - 2024    Ava Gene's door, tile and awnings; the whole 3377 front in March 2022; St. Honore's corner, signs and mural;
                                    the counter and trusses inside Cicoria's room when it was Roman Candle

Where the brief and the evidence disagree, the evidence wins. 3377 is not exposed brick: it is two painted stucco gables, white for
Cicoria and grey for Ava Gene's, with glazed tile only inside the recessed bays. 3339 is two wings round an open courtyard, and Salt &
Straw has the east wing. The west building dates from 2018 and is the only brick one. All tenants are shown as photographed together.
Interpretation, because no picture shows them: every north wall, the SE 34th Ave wall, the east wall of 3339, and interior positions.
The TriMet shelter in front of 3377 is real, but the game already places its own shelters, so it is not modelled here.

Geometry is authored in Godot world metres (x east, y up, z south) and exported 1:1, so the GLB mounts at Vector3.ZERO.
Collider volumes travel as empties under DivSaltStraw_Markers (BOX_, FLOOR_, PROP_ centred; POLE_ at the foot; scale = size).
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
    if _py and "DIVSTRAW_REEXEC" not in os.environ:
        os.execve(str(_py[-1]), [str(_py[-1]), *sys.argv], {**os.environ, "DIVSTRAW_REEXEC": "1"})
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
OUT = arg("--out", ROOT / "godot_sim" / "assets_v4" / "v16_hero_div_salt_straw_block.glb").resolve()
RENDER = arg("--render")
LAT0, LON0 = 45.510639853548, -122.62234398286          # geo_utils.LocalProjection origin
MIN_TRIS, MAX_TRIS = 14000, 17500
N = 2048                                                # every texture is N x N
RNG = random.Random(3345)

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
    assert len(P) == n and all(abs(a - b) < .15 for a, b in zip(got, want)), (bldg, "the survey polygon changed", len(P), got); return P, got


_GJ = json.loads((ROOT / "data/buildings.geojson").read_text())
RING_A, (AX0, AX1, AZ0, AZ1) = surveyed("1S1E01CD-24000-B2", 5, (-698.6, -672.0, 616.7, 639.6))
RING_B, (BX0, BX1, BZ0, BZ1) = surveyed("1S1E01CD-24100-B2", 19, (-667.0, -634.3, 616.6, 639.9))
RING_C, (CX0, CX1, CZ0, CZ1) = surveyed("1S1E01DC-25700-B1", 4, (-605.9, -574.8, 609.8, 639.9))
OTHERS = []                                             # neighbours within reach, for the shell_cut check
for _f in _GJ["features"]:
    for _p in ([_f["geometry"]["coordinates"]] if _f["geometry"]["type"] == "Polygon" else _f["geometry"]["coordinates"]):
        _q = project(_p[0]); _id = _f["properties"]["BLDG_ID"]
        if -740 < _q[0][0] < -550 and 585 < _q[0][1] < 680 and _id not in ("1S1E01CD-24000-B2", "1S1E01CD-24100-B2", "1S1E01DC-25700-B1"): OTHERS.append((_id, _q))
del _GJ
# The two courtyard slots of 3339, straight from its survey ring: north slot (x0, x1, south end), south slot (x0, x1, north end)
SLOT_N, SLOT_S = (RING_B[2][0], RING_B[0][0], RING_B[1][1]), (RING_B[8][0], RING_B[11][0], RING_B[9][1])

WALK = .26                                              # pbot_sidewalks_v4 lies this far above the DEM
walk = lambda x, z: dem(x, z) + WALK


def dem_min(R):
    return min(dem(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t) for a, b in zip(R, R[1:] + R[:1]) for t in np.linspace(0, 1, 21))


DEM_MIN = min(dem_min(R) for R in (RING_A, RING_B, RING_C)); Y_SKIRT = DEM_MIN - 1.20
FA, FB, FC = 42.66, 42.80, 43.10                        # shop floors: just above the walk outside each front
A_LV = [FA + 4.10 + 3.05 * k for k in range(3)]; A_TOP, A_ROOF = FA + 13.75, FA + 13.25
B_LV = [FB + 4.05 + 3.10 * k for k in range(3)]; B_SOF, B_BAND, B_BEAM, B_ROOF, B_TOP = FB + 3.58, FB + 5.25, FB + 13.05, FB + 13.40, FB + 14.05
ZG, ZS, ZF = 638.95, 638.75, 640.45                     # 3339: shop front line, siding behind the balconies, white frame (ortho: .5 m past the survey line)
GW, GE = (BX0 + .45, -656.43), (-650.25, BX1 - 1.20)    # ground floors of the two wings, set back under the upper storeys on the court side
C_HEAD, C_EAVE, C_PEAK, C_VAL = FC + 3.75, FC + 4.75, FC + 6.60, FC + 5.20
DEPTH_Z = 632.6                                         # back wall of every shop


def srgb(r, g, b, k=1.0):
    f = lambda c: ((c / 255.0) / 12.92 if c <= 10.31 else ((c / 255.0 + 0.055) / 1.055) ** 2.4) * k
    return (f(r), f(g), f(b), 1.0)

WHITE = (1.0, 1.0, 1.0, 1.0)
BLACK, STEEL, GREYST, GALV = srgb(30, 31, 34), srgb(50, 52, 56), srgb(98, 102, 104), srgb(176, 180, 184)
OFFWHITE, FRAMEW, TAN, TAUPE, COPING = srgb(238, 236, 231), srgb(206, 208, 208), srgb(206, 180, 144), srgb(101, 97, 90), srgb(66, 66, 62)
SHUT, SIDING, CHAR, REDST, RED, OAK = srgb(168, 138, 94), srgb(52, 53, 58), srgb(72, 74, 78), srgb(226, 58, 30), srgb(190, 30, 34), srgb(206, 140, 74)
WAL, BRASS, TERRA, CHROME, NAVY, RATTAN, ORANGE, STAPLE = srgb(128, 84, 54), srgb(206, 164, 84), srgb(184, 104, 70), srgb(222, 226, 230), srgb(36, 58, 50), srgb(176, 128, 78), srgb(240, 138, 40), srgb(34, 92, 158)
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
BRICK_M = 3.2                                           # the brick sheet tiles every 3.2 m: 48 courses of 11 long bricks
# Trim bands run the full width and repeat along u. name: (pixel rows, metres tall, metres wide, repeats upwards)
TBANDS = {"STUCCO": (384, 3.0, 16.0, True), "CONCRETE": (384, 3.6, 14.4, False), "LAP": (256, 1.2, 9.6, True), "TILE": (192, .8, 8.0, True), "LOUVER": (416, 2.7, 9.6, False),
          "METAL": (64, .30, 8.0, False), "STEEL": (64, .30, 8.0, False), "PAINT": (64, .30, 8.0, False), "WOOD": (128, .9, 7.2, False), "CORR": (96, 2.7, 6.4, False)}
GBANDS = {"MEMB": (384, 4.0, 21.3, True), "SHINGLE": (384, 3.2, 17.0, True), "PAVER": (384, 2.4, 12.8, True), "FLAG": (384, 3.0, 16.0, True), "SEDUM": (256, 2.0, 16.0, True), "SOIL": (256, 2.0, 16.0, True)}
IBANDS = {"FLOORW": (128, 2.0, 16.0, True), "FLOORC": (128, 2.0, 16.0, True), "PLASTER": (64, .5, 8.0, False), "WALNUT": (96, 1.1, 8.8, False), "SUBWAY": (96, .9, 9.6, True)}


def _rows(bands, total):
    y, out = 0, {}
    for k, b in bands.items():
        out[k] = (y, y + b[0]); y += b[0]
    assert y == total, y
    return out


SHEETS = {"DS_Facade": (TBANDS, _rows(TBANDS, N)), "DS_RoofGround": (GBANDS, _rows(GBANDS, N)), "DS_Interior": (IBANDS, _rows(IBANDS, 512))}
BAND_OF = {k: m for m, (b, _) in SHEETS.items() for k in b}
# Picture regions in pixels (x, y, w, h), y down. Interior pictures start below the interior bands.
IREG = {"PASTRY": (0, 512, 1024, 256), "BREAD": (1024, 512, 1024, 256), "CHALK": (0, 768, 1024, 320), "TUBS": (1024, 768, 1024, 128), "TERRAZZO": (1024, 896, 1024, 192), "BAR": (0, 1088, 1024, 320), "DINE": (1024, 1088, 1024, 320),
        "PIZZA": (0, 1408, 1024, 320), "PINTS": (1024, 1408, 256, 320), "LOBBY": (1280, 1408, 384, 320), "LACE": (1664, 1408, 384, 320), "DONUT": (0, 1728, 512, 320), "NAILS": (512, 1728, 512, 320), **{f"APT{i}": (1024 + 256 * i, 1728, 256, 320) for i in range(4)}}
SREG = {"MURAL": (0, 0, 640, 704), "STH": (640, 0, 768, 192), "STHB": (640, 192, 768, 192), "SALT": (1408, 0, 640, 384), "AVA": (640, 384, 640, 320), "CICO": (1280, 384, 384, 320), "POSTER": (1664, 384, 256, 384),
        "BLUESTAR": (0, 704, 512, 192), "NAILB": (512, 704, 512, 192), "AFSALT": (0, 896, 320, 448), "AFCICO": (320, 896, 320, 448), "AFBLUE": (640, 896, 320, 448), "OPEN": (960, 896, 256, 128), "NEON": (1216, 896, 320, 320), "EXIT": (960, 1024, 192, 96), "MENU": (1536, 896, 256, 384)}
SWATCH = {n: i for i, n in enumerate(["white", "warm", "red", "brass", "ink", "amber", "orange", "ice"])}
SW_Y = 1936                                             # row of flat glowing swatches, 64 px each
CREG = {"AWNR": (0, 0, 512, 128), "AWNG": (512, 0, 512, 128), "VALG": (1024, 0, 512, 48), "RAIL": (1536, 0, 512, 192), "VR0": (0, 128, 512, 64), "VR1": (512, 128, 512, 64), "VR2": (1024, 128, 512, 64), "LATT": (0, 192, 512, 512), "SCREEN": (512, 192, 384, 640),
        **{f"GL{i}": (896 + 288 * i, 192, 288, 320) for i in range(4)}, **{f"TR{i}": (896 + 288 * i, 512, 288, 128) for i in range(4)}, "AVAD": (896, 640, 384, 160), "SSD": (1280, 640, 384, 160), "N3339": (1664, 640, 384, 160),
        "N33": (0, 704, 256, 160), "N77": (256, 704, 256, 160), "N3333": (896, 800, 256, 96), "N3325": (1152, 800, 256, 96), **{f"LEAF{i}": (512 * i, 960, 512, 512) for i in range(4)}, "GRASS": (0, 1472, 512, 384), "FLOWER": (512, 1472, 512, 384), "IVY": (1024, 1472, 512, 384), "FABRIC": (1536, 1472, 256, 384)}
REGIONS = {**{k: ("DS_Interior", r) for k, r in IREG.items()}, **{k: ("DS_Signage", r) for k, r in SREG.items()}, **{k: ("DS_DecalCutouts", r) for k, r in CREG.items()}}
MATS = ("DS_Brick", "DS_Facade", "DS_RoofGround", "DS_Interior", "DS_Signage", "DS_DecalCutouts", "DS_GlassClear", "DS_GlassTint")

# ------------------------------------------------------------------------------------------------ mesh buckets
BUCKETS, OBJ = {}, "DivStraw_Theory33"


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
        uv = np.array([(p @ s / BRICK_M, p @ t_ax / BRICK_M) for p in pts]); emit("DS_Brick", pts, uv - np.floor(uv.min(0)), cols); return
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
    emit("DS_Signage", pts, [((SWATCH[sw] * 64 + 32) / N, 1 - (SW_Y + 32) / N)] * len(pts), col, faces, smooth)


def glass(pts, out, mat="DS_GlassClear"):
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


def apron(x0, x1, z_in, z_out, y_in, name="FLAG", cuts=1, col=WHITE):
    """Paving from the public walk (south edge) up to a floor level (north edge), with its collider."""
    xs = np.linspace(x0, x1, cuts + 1)
    for a, b in zip(xs, xs[1:]):
        p = [(a, walk(a, z_out) + .012, z_out), (b, walk(b, z_out) + .012, z_out), (b, y_in, z_in), (a, y_in, z_in)]; T(name, p, col, UP); slab4("FLOOR", *p)


def skirt(R, top, d=.012):
    """Buried concrete foundation round a footprint ring (survey order or any other), down to 1.2 m under the lowest grade."""
    if sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(R, R[1:] + R[:1])) > 0: R = R[::-1]
    for a, b in zip(R, R[1:] + R[:1]):
        w = Wall(a, b); w.q("CONCRETE", -d, w.L + d, Y_SKIRT, top, d, mul(WHITE, .82))


def frame(w, h, d, us=(), vs=(), col=STEEL, t=.06, g="DS_GlassClear", door=None, both=False, mat="PAINT"):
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


def apt(w, h, k, us=(), vs=(), col=STEEL, dep=.20, mat=None, rc=WHITE, side=.42):
    """Apartment window: reveal, frame, tinted glass and a lit room or curtain behind it."""
    if mat: w.reveal(mat, h, dep, rc)
    frame(w, h, -dep, us, vs, col, g="DS_GlassTint"); u0, u1, v0, v1 = h; S(f"APT{k % 4}", w.r(u0 - side, u1 + side, v0 - .03, v1 + .28, -dep - .50), mul(WHITE, (1.0, .8, .92, .7)[k % 4]))


def room(x0, x1, z0, z1, y, top, fl="FLOORW", wc=WHITE, fc=WHITE, cc=OFFWHITE, sides="we"):
    """Shop interior open to the south."""
    flat(fl, x0, x1, z0, z1, y, fc); flat("PLASTER", x0, x1, z0, z1, top, cc, False)
    for k, w in (("w", Wall((x0, z1), (x0, z0))), ("e", Wall((x1, z0), (x1, z1))), ("n", Wall((x0, z0), (x1, z0)))):
        if k in sides + "n": w.q("PLASTER", 0, w.L, y, top, 0, wc)
    floor_mark(x0, x1, z0, z1, y); w = Wall((x0, z0), (x1, z0)); solid(w, 0, w.L, y - .2, top, -.25, .02); return w


def pendant(x, y, z, top, col=CHAR, r=.20, bulb="warm"):
    tube("PAINT", (x, y + .15, z), (x, top, z), .008, .008, 3, BLACK); tube("PAINT", (x, y, z), (x, y + .16, z), r, .05, 7, col); E(bulb, [(x + r * .8 * math.cos(a), y + .012, z + r * .8 * math.sin(a)) for a in np.arange(6) * math.pi / 3], -UP)


def counter(x0, x1, z0, z1, y, h=.95, front="WALNUT", col=WAL, top=OFFWHITE):
    """Serving counter facing south."""
    w = Wall((x0, z1), (x1, z1)); (S(front, w.r(0, w.L, y, y + h)) if front in IREG else w.q(front, 0, w.L, y, y + h, 0, col)); box("PAINT", ((x0 + x1) / 2, y + h + .02, (z0 + z1) / 2), (x1 - x0 + .08, .05, z1 - z0 + .10), top, skip="bn")
    for x, o in ((x0, (-1, 0, 0)), (x1, (1, 0, 0))): T("WALNUT", [(x, y, z0), (x, y, z1), (x, y + h, z1), (x, y + h, z0)], col, o)
    mark("PROP", ((x0 + x1) / 2, y + h / 2, (z0 + z1) / 2), None, (x1 - x0, h, z1 - z0)); return w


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


def planter(x0, x1, z0, z1, y, h, kinds=(0, 2), col=WHITE, top=.9, step=.85, fill=True):
    """Concrete trough with a row of planting."""
    c = ((x0 + x1) / 2, y + h / 2 - .1, (z0 + z1) / 2); box("CONCRETE", c, (x1 - x0, h + .2, z1 - z0), col, skip="bt")
    for a, b, p, q in ((x0, x1, z0, z0 + .09), (x0, x1, z1 - .09, z1), (x0, x0 + .09, z0 + .09, z1 - .09), (x1 - .09, x1, z0 + .09, z1 - .09)): flat("CONCRETE", a, b, p, q, y + h, col)
    flat("SOIL", x0 + .09, x1 - .09, z0 + .09, z1 - .09, y + h - .06); L = max(x1 - x0, z1 - z0); k = max(1, round(L / step)); mark("PROP", c, None, (x1 - x0, h + .2, z1 - z0))
    for i in range(k if fill else 0): t = (i + .5) / k; x, z = (x0 + (x1 - x0) * t, c[2]) if x1 - x0 > z1 - z0 else (c[0], z0 + (z1 - z0) * t); leaves(x, y + h - .10, z, .55 + .12 * RNG.random(), top * (.8 + .4 * RNG.random()), (kinds[i % len(kinds)], kinds[(i + 1) % len(kinds)]), 3, i * 1.3)


def canvas(w, a, b, top, low_, proj, skin, val, vh=.24, d0=.03, tri=RED):
    """Striped awning: one double-sided sheet, a valance and closed ends."""
    S(skin, [w.p(a, low_, proj), w.p(b, low_, proj), w.p(b, top, d0), w.p(a, top, d0)]); S(val, w.r(a, b, low_ - vh, low_ + .01, proj))
    for u, o in ((a + .01, -w.u), (b - .01, w.u)):
        t = [w.p(u, low_, proj), w.p(u, top, d0), w.p(u, low_, d0)]; T("PAINT", t, tri, o); T("PAINT", t, mul(tri, .7), -o)
        tube("STEEL", w.p(u, low_, d0), w.p(u, low_, proj), .014, .014, 3, BLACK)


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
    for s in (-1, 1): S(region, [q(-s * .31, .02, -s * .24), q(s * .31, .02, -s * .24), q(s * .31, .88, -s * .03), q(-s * .31, .88, -s * .03)][::1])
    mark("PROP", (x, y + .45, z), R, (.62, .9, .48))


# ------------------------------------------------------------------------------------------------ 3311-3325: Theory 33
A_SEQ = "SWWSWSWS"                                      # shutter bays and plain windows, west to east
A_W = {"S": 2.55, "W": 1.55}
A_OPEN = {(0, 2), (0, 0), (5, 1), (5, 0), (7, 1), (7, 0)}                                          # shutters folded back in the photograph (bay, upper storey)
AS = Wall(RING_A[1], RING_A[3])
_p = (AS.L - sum(A_W[k] for k in A_SEQ)) / 9
A_BAY = [(_p * (i + 1) + sum(A_W[k] for k in A_SEQ[:i]), _p * (i + 1) + sum(A_W[k] for k in A_SEQ[:i + 1])) for i in range(8)]
A_DOOR = {2: 1.10, 4: .95, 7: 1.35}                     # ground-floor bays with a recessed entrance, and how deep


def shutter(w, h, open_):
    """Bronze louvred shutters in four leaves: closed across the bay, or folded out square to the wall on both sides."""
    u0, u1, v0, v1 = h; v0 += .04; v1 -= .04; m = v0 + (v1 - v0) * .36
    if open_:
        for u, s in ((u0 + .05, 1), (u1 - .05, -1)): box("LOUVER", w.p(u, (v0 + v1) / 2, .30), (.09, v1 - v0, .64), SHUT, skip="bn")
        return
    w.q("LOUVER", u0, u1, m, v1, -.05, mul(SHUT, .62)); w.q("LOUVER", u0, u1, v0, m, -.05, SHUT)
    for i in range(5): u = u0 + (u1 - u0) * i / 4; a, b = max(u0, u - .04), min(u1, u + .04); w.q("PAINT", a, b, v0, v1, -.035, SHUT)
    for v in (v0, m - .04, v1 - .08): w.q("PAINT", u0, u1, v, v + .08, -.03, SHUT)


def canopy_a(w, a, b, proj, y):
    w.b("PAINT", a, b, y, y + .20, 0, proj, BLACK); T("WOOD", [w.p(a, y, 0), w.p(b, y, 0), w.p(b, y, proj), w.p(a, y, proj)], OAK, -UP, w.u); E("warm", [w.p((a + b) / 2 + .07 * math.cos(t), y - .006, proj * .45 + .07 * math.sin(t)) for t in np.arange(6) * math.pi / 3], -UP)


def build_theory33():
    global OBJ
    OBJ = "DivStraw_Theory33"; w = AS; L = w.L; lo = FA - .25; holes, k = [], 0
    for i, (a, b) in enumerate(A_BAY):
        holes.append((a, b, lo if i in A_DOOR else FA + .30, FA + 3.30))
        for s, y in enumerate(A_LV):
            h = (a, b, y + .10, y + 2.80); holes.append(h); k += 1
            if A_SEQ[i] == "S":
                apt(w, h, k * 3 + i, (a + .87, a + 1.70), (), BLACK, .32, "BRICK", mul(WHITE, .9)); shutter(w, h, (i, s) in A_OPEN)
                if (i, s) in A_OPEN: S("RAIL", w.r(a + .10, b - .10, y + .14, y + 1.18, -.10))
            else: apt(w, h, k * 5 + i, (a + .78,), (), BLACK, .22, "BRICK", mul(WHITE, .9)); w.q("PAINT", a + .78, b - .03, y + .80, y + .88, -.205, BLACK)
    w.skin("BRICK", 0, L, lo, A_TOP, holes)
    for i, (a, b) in enumerate(A_BAY):                  # shop fronts and entrances
        h = (a, b, FA + .30, FA + 3.30)
        if i not in A_DOOR: w.reveal("BRICK", h, .22, mul(WHITE, .9)); frame(w, h, -.22, [a + (b - a) * j / (3 if b - a > 2 else 2) for j in range(1, 3 if b - a > 2 else 2)], (), BLACK, both=True); w.q("PLASTER", a, b, FA, FA + .30, -.25, OFFWHITE, back=True); continue
        d = A_DOOR[i]; h = (a, b, lo, FA + 3.30); w.reveal("BRICK", h, d, mul(WHITE, 1.0), sill=False, head=False); T("WOOD", [w.p(a, FA + 3.3, 0), w.p(b, FA + 3.3, 0), w.p(b, FA + 3.3, -d), w.p(a, FA + 3.3, -d)], OAK, -UP, w.u)
        q = [(*w.xz(u), dd) for u, dd in ((a, 0), (b, 0), (b, -d), (a, -d))]; zz = lambda u, dd: w.xz(u, dd); P4 = [V(zz(a, 0)[0], walk(*zz(a, 0)) + .012, zz(a, 0)[1]), V(zz(b, 0)[0], walk(*zz(b, 0)) + .012, zz(b, 0)[1]), V(zz(b, -d)[0], FA, zz(b, -d)[1]), V(zz(a, -d)[0], FA, zz(a, -d)[1])]; T("FLAG", P4, WHITE, UP); slab4("FLOOR", *P4, lap=.08)
        da = b - 1.12 if i == 7 else a + .22; db = da + 1.02; frame(w, (a, b, FA, FA + 3.30), -d, [u for u in (da, db) if a + .1 < u < b - .1], (FA + 2.36,), BLACK, door=(da, db, FA + 2.36), both=True); leaf(w, db - .02 if i == 7 else da + .02, -d, .96, FA, BLACK)
        for u0, u1 in ((a, da), (db, b)): solid(w, u0, u1, FA - .2, FA + 3.3, -d - .08, -d + .04)
        solid(w, da, db, FA + 2.4, FA + 3.3, -d - .08, -d + .04)
        for u in (a, b): solid(w, u - .12 if u == a else u, u if u == a else u + .12, lo, FA + 3.3, -d, 0)
    edges = [0] + [v for i in A_DOOR for v in A_BAY[i]] + [L]
    for a, b in zip(edges[::2], edges[1::2]): solid(w, a, b, Y_SKIRT, FA + 3.3, -.30, .03)
    solid(w, 0, L, FA + 3.3, A_TOP, -.30, .03); canopy_a(w, A_BAY[7][0] - .35, A_BAY[7][1] + .35, 1.30, FA + 3.38); canopy_a(w, A_BAY[1][0] - .2, A_BAY[2][1] + .2, 1.15, FA + 3.38)
    word(w, "THEORY33", sum(A_BAY[7]) / 2, FA + 3.60, .30, "brass", BRASS, .05, 1.20, "geo", 2, .10, tol=.035); S("N3325", w.r(A_BAY[7][1] + .30, A_BAY[7][1] + .82, FA + 1.75, FA + 1.95, .012))
    # remaining walls: brick returns to the light slot, ribbed metal behind it
    e = Wall(RING_A[3], RING_A[4]); s0, s1, sd = 11.0, 12.4, 1.90; e.q("BRICK", 0, s0, lo, A_TOP); e.q("CORR", s1, e.L, lo, A_TOP, 0, CHAR); e.q("BRICK", s0, s1, lo, FA + 3.5)
    e.q("CORR", s0, s1, FA + 3.5, A_TOP, -sd, mul(CHAR, .8))
    for u, o in ((s0, e.u), (s1, -e.u)): T("CORR", [e.p(u, FA + 3.5, 0), e.p(u, FA + 3.5, -sd), e.p(u, A_TOP, -sd), e.p(u, A_TOP, 0)], mul(CHAR, .85), o)
    T("MEMB", [e.p(s0, FA + 3.5, 0), e.p(s1, FA + 3.5, 0), e.p(s1, FA + 3.5, -sd), e.p(s0, FA + 3.5, -sd)], WHITE, UP)
    for j, y in enumerate(A_LV): apt(e, (s0 + .25, s1 - .25, y + .3, y + 2.5), j, (), (y + .95,), BLACK, sd - .10, None, side=.1)
    n = Wall(RING_A[4], RING_A[0]); hs = [(1.3 + 4.2 * i + (0 if j % 2 else 1.9), 2.9 + 4.2 * i + (0 if j % 2 else 1.9), y + .5, y + 2.5) for i in range(6) for j, y in enumerate(A_LV)]; n.skin("CORR", 0, n.L, FA + 3.9, A_TOP, hs, 0, CHAR); n.q("CONCRETE", 0, n.L, lo, FA + 3.9)
    for i, h in enumerate(hs): apt(n, h, i * 3 + 1, ((h[0] + h[1]) / 2,), (), BLACK, .10, "PAINT", CHAR)
    for u in (4.0, 21.0): n.b("PAINT", u, u + 1.0, FA + .25, FA + 2.5, 0, .05, CHAR); 
    v = Wall(RING_A[0], RING_A[1]); v.q("CORR", 0, v.L, lo, A_TOP, 0, CHAR)
    for q in (e, n, v): solid(q, 0, q.L, Y_SKIRT, A_TOP, -.30, .03)
    for q in (w, n, v): coping(q, A_TOP, back=A_ROOF)
    for a, b, e0, e1 in ((0, s0, 1, 0), (s1, e.L, 0, 1)): q = Wall(e.xz(a), e.xz(b)); coping(q, A_TOP, e0=e0, e1=e1, back=A_ROOF)
    x0, x1, z0, z1 = AX0 + .3, AX1 - .3, AZ0 + .3, AZ1 - .3; zs0, zs1 = AZ1 - s1, AZ1 - s0
    flat("MEMB", x0, x1, zs1, z1, A_ROOF); flat("MEMB", x0, AX1 - sd, zs0, zs1, A_ROOF); flat("MEMB", x0, x1, z0, zs0, A_ROOF); floor_mark(x0, x1, z0, z1, A_ROOF)
    vent(-677.3, 626.6, A_ROOF - .1, 3.1, 2.7, 1.25, OFFWHITE)                                      # stair head, condensers and vents, off the ortho
    for x, z in ((-691.4, 624.3), (-688.3, 625.3), (-684.4, 625.3)): vent(x, z, A_ROOF, 1.3, .6, .75, GALV)
    vent(-692.9, 630.4, A_ROOF, 1.3, 1.5, .8, GALV, True)
    for x, z in ((-695.4, 629.8), (-688.7, 629.9), (-686.4, 629.8), (-682.4, 630.0), (-679.9, 629.8), (-673.5, 629.8), (-690.4, 622.0), (-678.1, 622.1), (-690.7, 634.2), (-678.2, 634.2)): pipe(x, z, A_ROOF)
    skirt(RING_A, FA - .24)
    # shops: Blue Star Donuts, a nail salon, and the lobby
    OBJ = "DivStraw_Interior"; X = lambda u: w.xz(u)[0]; z = AZ1 - .26; c = FA + 3.62; B = A_BAY; p1, p2 = (B[2][1] + B[3][0]) / 2, (B[6][1] + B[7][0]) / 2
    r = room(X(.3), X(p1), DEPTH_Z, z, FA, c, "FLOORC", srgb(214, 226, 236)); S("DONUT", r.r(.2, r.L - .2, FA + .95, FA + 3.0, .02)); counter(X(1.6), X(p1 - 1.4), DEPTH_Z + 1.2, DEPTH_Z + 1.9, FA, 1.0, col=OFFWHITE); S("PASTRY", Wall((X(1.9), DEPTH_Z + 1.86), (X(5.3), DEPTH_Z + 1.86)).r(0, 3.4, FA + 1.02, FA + 1.42), sub=(0, .5, 1, 1))
    for u in (2.2, 4.0, 5.8): pendant(X(u), FA + 2.35, DEPTH_Z + 1.9, c, srgb(40, 92, 168))
    table(X(1.5), AZ1 - 1.3, FA, .32, OFFWHITE)
    r = room(X(p1), X(p2), DEPTH_Z, z, FA, c, "FLOORW", srgb(236, 226, 216)); S("NAILS", r.r(.3, r.L - .3, FA + .5, FA + 3.2, .02)); counter(X(p1 + 5.6), X(p1 + 7.4), DEPTH_Z + 1.6, DEPTH_Z + 2.2, FA, 1.05); [box("PAINT", (X(p1 + 1.2 + 1.5 * i), FA + .5, DEPTH_Z + 1.5), (.7, 1.0, .8), srgb(226, 206, 188)) for i in range(3)]
    r = room(X(p2), X(L - .3), DEPTH_Z, AZ1 - A_DOOR[7], FA, c, "FLOORC", srgb(226, 220, 210), srgb(190, 178, 160)); S("LOBBY", r.r(.1, r.L - .1, FA + .02, FA + 3.1, .02)); [pendant(X(p2 + .9 + .5 * i), FA + 2.25, DEPTH_Z + 2.6, c, BRASS, .09) for i in range(3)]


def signs_a():
    w = AS; blade(w, A_BAY[3][0] - .55, FA + 2.95, FA + 3.45, .25, 1.55, "NAILB"); blade(w, A_BAY[0][1] + .55, FA + 2.90, FA + 3.35, .25, 1.45, "BLUESTAR")
    a, b = A_BAY[5]; S("OPEN", w.r(a + .25, a + .95, FA + 2.3, FA + 2.65, -.30)); S("NEON", w.r(b - .95, b - .2, FA + 2.05, FA + 2.80, -.30)); aframe(AX0 + 6.1, 642.5, "AFBLUE", .12)


# ------------------------------------------------------------------------------------------------ 3339: two white wings round a courtyard
def wing(xs, fins, k0):
    """Upper storeys of one wing. xs: west and east ends, fins: white blades between bays."""
    a0, a1 = xs; L = a1 - a0; s, f = Wall((a0, ZS), (a1, ZS)), Wall((a0, ZF), (a1, ZF)); t = .40; ed = [t] + [v for q in fins for v in q] + [L - t]; bays = list(zip(ed[::2], ed[1::2])); holes, balc, slots = [], [], []
    for i, (b0, b1) in enumerate(bays):
        wide, nar = ((b1 - 2.35, b1 - .20), (b0 + 1.20, b0 + 1.95)) if i == 0 else ((b0 + .25, b0 + 2.60), (b0 + 3.45, b0 + 4.25))
        for j, y in enumerate(B_LV):
            door = (b0 + 1.20, b0 + 2.75) if i == 0 and j == 2 else nar
            for n, (a, b) in enumerate((wide, door)):
                out = (j == 2 and (n == 1) == (i == 0)) or (j == 1 and (n == 0) == (i == 0)); h = (a, b, y + (.04 if out else .45), y + 2.35); holes.append(h); apt(s, h, k0 + i * 5 + j * 3 + n, ((a + b) / 2 if b - a < 1.7 else a + .72,) if b - a > 1 else (), (y + 1.05,) if b - a < 1 and not out else (), BLACK, .09, "PAINT", SIDING)
        balc += [(b0 - (.40 if i == 0 else .15), b0 + 2.85, 2), (b1 - 2.85, b1 + (.05 if i < len(bays) - 1 else .30), 1)]; slots.append((b0 + .15, b0 + 2.55))
    s.skin("LAP", t, L - t, B_LV[0], B_BEAM, holes, 0, SIDING)
    # white frame in front: band, roof beam, side walls and blades
    f.q("STUCCO", 0, L, B_SOF, B_BAND, 0, OFFWHITE); f.q("STUCCO", 0, L, B_LV[0], B_BAND, -.20, OFFWHITE, True); f.b("PAINT", 0, L, B_BAND, B_BAND + .03, -.22, .02, FRAMEW, ends=False)
    f.q("STUCCO", 0, L, B_BEAM, B_TOP, 0, OFFWHITE)
    for a, b in [(0, t), *fins, (L - t, L)]:
        f.q("STUCCO", a, b, B_BAND, B_BEAM, 0, OFFWHITE)
        for u, o in ((a, -f.u), (b, f.u)):
            if 0 < u < L: T("STUCCO", [f.p(u, B_LV[0], 0), f.p(u, B_LV[0], ZS - ZF), f.p(u, B_BEAM, ZS - ZF), f.p(u, B_BEAM, 0)], mul(OFFWHITE, .97), o)
    z0, z1 = ZF - 1.35, ZF - .35                        # the roof edge is cut open over the top balconies, as the ortho shows
    for y, up, m, c in ((B_BEAM, False, "STUCCO", mul(OFFWHITE, .92)), (B_ROOF, True, "MEMB", WHITE)):
        flat(m, a0 + (t if not up else 0), a1 - (t if not up else 0), ZS, z0, y, c, up)
        if not up: flat(m, a0 + t, a1 - t, z1, ZF, y, c, up)
        e_ = [a0 + (t if not up else .3)] + [a0 + v for q in slots for v in q] + [a1 - (t if not up else .3)]
        for a, b in zip(e_[::2], e_[1::2]): flat(m, a, b, z0, z1, y, c, up)
    for a, b in slots:
        q = Wall((a0 + b, z0), (a0 + a, z0)); q.q("STUCCO", 0, b - a, B_BEAM, B_ROOF, 0, OFFWHITE, True); q = Wall((a0 + a, z1), (a0 + b, z1)); q.q("STUCCO", 0, b - a, B_BEAM, B_ROOF, 0, OFFWHITE, True)
        for x, o in ((a0 + a, (1, 0, 0)), (a0 + b, (-1, 0, 0))): T("STUCCO", [(x, B_BEAM, z0), (x, B_BEAM, z1), (x, B_ROOF, z1), (x, B_ROOF, z0)], OFFWHITE, o)
    flat("FLAG", a0 + t, a1 - t, ZS, ZF - .20, B_LV[0], mul(WHITE, .9)); floor_mark(a0, a1, ZS, ZF, B_LV[0], .25)
    for a, b, j in balc:                                # balcony: white pan with a sloped underside, glass on two sides, one solid end
        y = B_LV[j]; d0, d1 = ZS - ZF, .85; p = f.p; gw = .035; f.q("STUCCO", a, b, y - .42, y + .14, d1, OFFWHITE); flat("FLAG", *(f.xz(a)[0], f.xz(b)[0]), ZS, ZF + d1, y, mul(WHITE, .9)); T("STUCCO", [p(a, y - .80, d0), p(b, y - .80, d0), p(b, y - .42, d1), p(a, y - .42, d1)], mul(OFFWHITE, .85), (0, -1, .1))
        for u, o in ((a, -f.u), (b, f.u)): T("STUCCO", [p(u, y - .80, d0), p(u, y - .42, d1), p(u, y + .14, d1), p(u, y + .14, d0)], mul(OFFWHITE, .96), o)
        side = b if j == 2 else a; oth = a if j == 2 else b; T("STUCCO", [p(side, y + .14, 0), p(side, y + .14, d1), p(side, y + 1.12, d1), p(side, y + 1.12, 0)], OFFWHITE, f.u * (1 if side == b else -1)); T("STUCCO", [p(side, y, 0), p(side, y, d1), p(side, y + 1.12, d1), p(side, y + 1.12, 0)], OFFWHITE, f.u * (-1 if side == b else 1))
        glass(f.r(a + .03, b - .03, y + .14, y + 1.08, d1 - .03), f.n); glass([p(oth, y + .14, .02), p(oth, y + .14, d1), p(oth, y + 1.08, d1), p(oth, y + 1.08, .02)], f.u)
        f.b("METAL", a, b, y + 1.08, y + 1.13, d1 - .07, d1, GALV, ends=False); o_ = f.p(oth, y + 1.105, 0); tube("METAL", o_, f.p(oth, y + 1.105, d1), .024, .024, 4, GALV); mark("FLOOR", f.p((a + b) / 2, y - .12, (d0 + d1) / 2), np.c_[f.u, UP, f.n], (b - a, .24, d1 - d0))
    return s, f


def side_wall(p0, p1, wins, k, top=B_TOP, base=B_SOF, col=OFFWHITE):
    """Plain white side wall with small square windows: (u, width, storey, sill, head)."""
    w = Wall(p0, p1); hs = [(u, u + b, B_LV[j] + lo, B_LV[j] + hi) for u, b, j, lo, hi in wins]; w.skin("STUCCO", 0, w.L, base, top, hs, 0, col)
    for i, h in enumerate(hs): apt(w, h, k + i * 3, (), (), BLACK, .09, "PAINT", BLACK, side=.2)
    coping(w, top, back=B_ROOF, col=FRAMEW, e0=0, e1=0); solid(w, 0, w.L, base, top, -.30, .02); return w


def build_3339():
    global OBJ
    OBJ = "DivStraw_3339"; nx0, nx1, nz = SLOT_N; sx0, sx1, sz = SLOT_S
    wing((BX0, sx0), [(5.60, 6.05)], 1); wing((sx1, BX1), [(5.70, 6.15), (11.25, 11.70)], 2)
    for a, b in ((BX0, sx0), (sx1, BX1)): q = Wall((a, ZF), (b, ZF)); coping(q, B_TOP, back=B_ROOF, col=FRAMEW, e0=0, e1=0); solid(q, 0, q.L, B_SOF, B_BAND, -.22, .02); solid(q, 0, q.L, B_LV[0], B_TOP, ZS - ZF - .25, ZS - ZF); solid(q, 0, q.L, B_BEAM, B_TOP, -.3, 0)
    small = lambda L, off: [(u + off * (j % 2), .95, j, .95, 2.05) for j in range(3) for u in ((3.0, 7.2) if L < 14 else (3.0, 7.6, 12.4, 17.4, 21.2))]
    side_wall((sx0, ZF), (sx0, sz), small(12, .9), 1); side_wall((sx1, sz), (sx1, ZF), small(12, -.9), 2); side_wall((BX1, ZF), (BX1, BZ0), small(24, .8), 0); side_wall((BX0, BZ0), (BX0, ZF), small(24, -.8), 3)
    hall = lambda u: [(u, .9, j, .5, 2.2) for j in range(3)]; side_wall((nx0, nz), (nx0, BZ0), hall(4.0), 2); side_wall((nx1, BZ0), (nx1, nz), hall(4.2), 1)
    deck = B_LV[0]                                      # north walls: doors onto the deck, windows above
    for a, b, n in ((nx0, BX0, 3), (BX1, nx1, 6)):
        L = abs(a - b); wd = [(L * (i + .5) / n - .85, 1.7, j, .05 if j == 0 and i % 2 == 0 else .6, 2.3) for i in range(n) for j in range(3)]; side_wall((a, BZ0), (b, BZ0), wd, n)
    for (a, b), z, s in (((sx0, sx1), sz, 1), ((nx1, nx0), nz, -1)):                                 # glazed link between the wings, lit at night
        q = Wall((a, z), (b, z)); hs = [(.25, q.L - .25, y + .15, y + 2.55) for y in B_LV]; q.skin("PAINT", 0, q.L, B_SOF, B_TOP, hs, 0, CHAR); solid(q, 0, q.L, B_SOF, B_TOP, -.2, .02); coping(q, B_TOP, back=B_ROOF, col=FRAMEW, e0=0, e1=0)
        for j, h in enumerate(hs): apt(q, h, 2 * j, (q.L * .45,), (), GALV, .07, None, side=.15)
    for x0, x1, z0, z1 in ((BX0, nx0, BZ0, nz), (BX0, sx0, nz, ZS), (sx0, sx1, nz, sz), (nx1, BX1, BZ0, nz), (sx1, BX1, nz, ZS)): flat("MEMB", x0, x1, z0, z1, B_ROOF); floor_mark(x0, x1, z0, z1, B_ROOF)
    for x0, x1, z0, z1 in ((BX0, sx0, BZ0, ZF), (sx1, BX1, BZ0, ZF), (sx0, sx1, nz, sz)): flat("CONCRETE", x0, x1, z0, z1, B_SOF, mul(WHITE, .78), False)
    for x, z in ((-660.4, 627.6), (-643.8, 627.6)): vent(x, z - 2.0, B_ROOF - .1, 1.0, 2.6, .35, srgb(150, 156, 160))                                                            # roof hatches and heat pumps
    for i, (x, z) in enumerate(((-662.5, 622.6), (-658.2, 622.4), (-662.3, 633.6), (-658.0, 634.0), (-649.7, 622.0), (-647.2, 622.2), (-640.9, 622.4), (-637.0, 622.6), (-647.0, 633.4), (-640.6, 632.8), (-637.2, 632.8), (-645.6, 631.0))): vent(x, z, B_ROOF, .95, .42, .80, OFFWHITE); pipe(x + 1.0, z + .9, B_ROOF, .45)
    ground_3339(); court(); north_deck(); skirt([(BX0, ZG), (BX1, ZG), (BX1, BZ0), (BX0, BZ0)], FB - .02)


def ground_3339():
    """Board-marked concrete and storefronts under the overhang: St. Honore west of the court, Salt & Straw east of it."""
    global OBJ
    v0, v1 = FB, B_SOF; conc = lambda w, a, b, d=0.0, lo=v0: w.q("CONCRETE", a, b, lo, v1, d)
    w = Wall((BX0, ZG), (SLOT_S[0], ZG)); g0, g1 = GW[0] - BX0, GW[1] - BX0                          # ---- west wing: u = metres east of the survey's west end
    conc(w, g0, .90); w.b("CONCRETE", .90, 5.50, v0, v0 + .22, -.25, 0, ends=False); frame(w, (.90, 5.50, v0 + .22, v1 - .12), -.10, (2.05, 3.20, 4.35), (v0 + 2.50,), FRAMEW, .075, both=True); w.q("PAINT", .9, 5.5, v1 - .12, v1, -.10, CHAR); conc(w, 5.50, 7.90); T("CONCRETE", [w.p(7.90, v0, 0), w.p(7.90, v0, -1.1), w.p(7.90, v1, -1.1), w.p(7.90, v1, 0)], WHITE, w.u); T("CONCRETE", [w.p(5.5, v0, 0), w.p(5.5, v0, -.25), w.p(5.5, v1, -.25), w.p(5.5, v1, 0)], WHITE, -w.u)
    frame(w, (7.90, 9.60, v0, v1), -1.10, (8.30, 9.34), (v0 + 2.42,), FRAMEW, .075, door=(8.30, 9.34, v0 + 2.42), both=True); leaf(w, 8.32, -1.10, .98, v0, FRAMEW); S("N3333", w.r(8.50, 9.14, v0 + 2.72, v0 + 2.96, -1.09))
    p = Wall((GW[1], ZG), (GW[1], BZ0)); conc(w, 9.60, g1); T("CONCRETE", [w.p(9.60, v0, 0), w.p(9.60, v0, -1.1), w.p(9.60, v1, -1.1), w.p(9.60, v1, 0)], WHITE, -w.u); h = (1.10, 3.50, v0 + .22, v1 - .12)
    p.skin("CONCRETE", 0, p.L, v0, v1, [h]); frame(p, h, -.10, (2.30,), (v0 + 2.50,), FRAMEW, .075, both=True); p.reveal("CONCRETE", h, .10); conc(Wall((BX0 + g0, BZ0), (BX0 + g0, ZG)), 0, ZG - BZ0)
    conc(Wall((GW[1], BZ0), (GW[0], BZ0)), 0, GW[1] - GW[0], 0, FB - .1)
    OBJ = "DivStraw_Signage"                            # tile sign, tile mural, scalloped blade, poster and gilded windows
    for reg, a, b, lo, hi in (("STH", 5.72, 7.72, v0 + 2.74, v0 + 3.30), ("MURAL", 5.74, 7.70, v0 + .42, v0 + 2.62)): w.b("PAINT", a - .05, b + .05, lo - .05, hi + .05, 0, .05, BLACK, bottom=True); S(reg, w.r(a, b, lo, hi, .056))
    blade(w, .55, v0 + 2.62, v0 + 3.02, .25, 1.75, "STHB", col=BRASS); p.b("PAINT", .22, .86, v0 + 1.05, v0 + 2.15, 0, .04, BLACK, bottom=True); S("POSTER", p.r(.25, .83, v0 + 1.08, v0 + 2.12, .046))
    for i in range(4): a = .90 + 1.15 * i; S(f"GL{i}", w.r(a + .16, a + .99, v0 + .95, v0 + 1.90, -.085)); S(f"TR{i}", w.r(a + .18, a + .97, v0 + 2.72, v0 + 3.06, -.085))
    for i in range(2): a = 1.10 + 1.2 * i; S(f"GL{i + 1}", p.r(a + .17, a + 1.03, v0 + .95, v0 + 1.92, -.085))
    OBJ = "DivStraw_3339"; tube("STEEL", w.p(g1 - .45, v1 - .75, .03), w.p(g1 - .45, v1 - .22, .22), .016, .016, 4, BLACK); tube("STEEL", w.p(g1 - .45, v1 - .22, .22), w.p(g1 - .45, v1 - .38, .62), .016, .016, 4, BLACK)
    for a, b, d0 in ((g0, 7.9, -.3), (9.6, g1, -1.1)): solid(w, a, b, Y_SKIRT, v1, d0, .02)
    for a, b in ((7.9, 8.28), (9.36, 9.6)): solid(w, a, b, v0 - .2, v1, -1.18, -1.04)
    solid(w, 8.28, 9.36, v0 + 2.45, v1, -1.18, -1.04); solid(p, 0, p.L, Y_SKIRT, v1, -.25, .02); solid(Wall((GW[0], BZ0), (GW[0], ZG)), 0, ZG - BZ0, Y_SKIRT, v1, -.25, .02); solid(Wall((GW[1], BZ0), (GW[0], BZ0)), 0, GW[1] - GW[0], Y_SKIRT, v1, -.25, .02)
    w = Wall((SLOT_S[1], ZG), (BX1, ZG)); g0, g1 = GE[0] - SLOT_S[1], GE[1] - SLOT_S[1]               # ---- east wing
    conc(w, g0, 2.10)
    for a, b, us in ((2.10, 7.20, (3.12, 4.14, 5.16, 6.18)), (11.95, 15.50, (13.13, 14.32))): w.b("CONCRETE", a, b, v0, v0 + .18, -.25, 0, ends=False); frame(w, (a, b, v0 + .18, v1 - .12), -.10, us, (v0 + 2.50,), FRAMEW, .08, both=True); w.q("PAINT", a, b, v1 - .12, v1, -.10, CHAR)
    conc(w, 7.20, 10.20); conc(w, 15.50, g1)
    for u, o, d in ((7.20, -1, .25), (10.20, 1, .95), (11.95, -1, .95), (15.50, -1, .25), (2.10, 1, .25)): T("PAINT" if u == 11.95 else "CONCRETE", [w.p(u, v0, 0), w.p(u, v0, -d), w.p(u, v1, -d), w.p(u, v1, 0)], FRAMEW if u == 11.95 else WHITE, w.u * o)
    frame(w, (10.20, 11.95, v0, v1), -.95, (10.34, 11.36), (v0 + 2.42,), FRAMEW, .07, door=(10.34, 11.36, v0 + 2.42), both=True); leaf(w, 10.36, -.95, .96, v0, FRAMEW); box("PAINT", w.p(10.9, v0 + .008, -.45), (1.2, .012, .7), BLACK)
    q = Wall((GE[0], SLOT_S[2]), (GE[0], ZG)); h = (6.55, 9.45, v0 + .18, v1 - .12); q.skin("CONCRETE", 0, q.L, v0, v1, [h]); q.reveal("CONCRETE", h, .10); frame(q, h, -.10, (7.52, 8.48), (v0 + 2.50,), FRAMEW, .08, both=True); e = Wall((GE[1], ZG), (GE[1], BZ0)); conc(e, 0, e.L); conc(Wall((GE[1], BZ0), (SLOT_N[1], BZ0)), 0, GE[1] - SLOT_N[1], 0, FB - .1); nw_ = Wall((SLOT_N[1], BZ0), (SLOT_N[1], SLOT_N[2])); nw_.q("LAP", 0, nw_.L, v0, v1, 0, SIDING)
    OBJ = "DivStraw_Signage"; w.b("WOOD", 7.25, 9.15, v0 + 1.82, v0 + 2.98, 0, .06, OAK, bottom=True); S("SALT", w.r(7.25, 9.15, v0 + 1.82, v0 + 2.98, .066)); S("SSD", w.r(10.44, 11.26, v0 + 2.62, v0 + 2.96, -.94)); S("SSD", q.r(7.55, 8.45, v0 + 2.68, v0 + 3.05, -.085))
    OBJ = "DivStraw_3339"; tube("PAINT", w.p(8.35, v0 + .95, 0), w.p(8.35, v0 + .95, .12), .13, .11, 7, RED, True); tube("PAINT", w.p(8.2, v0 + 3.22, 0), w.p(8.2, v0 + 3.22, .08), .09, .09, 7, RED, True)
    for a, b, d0 in ((g0, 10.20, -.3), (11.95, g1, -.3)): solid(w, a, b, Y_SKIRT, v1, d0, .02)
    solid(w, 10.08, 10.20, v0 - .2, v1, -.95, 0); solid(w, 11.95, 12.07, v0 - .2, v1, -.95, 0); solid(w, 11.38, 11.95, v0 - .2, v1, -1.02, -.90); solid(w, 10.20, 11.95, v0 + 2.45, v1, -1.02, -.90)
    for s in (q, e, nw_, Wall((GE[1], BZ0), (SLOT_N[1], BZ0))): solid(s, 0, s.L, Y_SKIRT, v1, -.25, .02)
    for x, z in ((-664.6, 639.75), (-661.0, 639.75), (-648.0, 639.75), (-641.5, 639.75), (-637.6, 639.75), (-655.9, 636.0), (-650.9, 635.2)): E("warm", [(x + .09 * math.cos(t), B_SOF - .01, z + .09 * math.sin(t)) for t in np.arange(6) * math.pi / 3], -UP)
    apron(AX1 + .02, BX1 + 4.0, ZG, ZF, FB, cuts=11); flat("FLAG", BX0, BX0 + .45, BZ0, ZG, FB); flat("FLAG", GE[1], BX1, BZ0, ZG, FB); floor_mark(GE[1], BX1, BZ0, ZG, FB)
    shops_3339()


def shops_3339():
    global OBJ
    OBJ = "DivStraw_Interior"; v, c = FB, B_SOF - .06
    x0, x1 = GW[0] + .12, GW[1] - .12; r = room(x0, x1, DEPTH_Z, ZG - .02, v, c, "FLOORC", srgb(240, 214, 160), srgb(196, 150, 112)); S("BREAD", r.r(.3, 5.9, v + 1.10, v + 2.52, .03)); S("MENU", r.r(6.15, 7.15, v + 1.2, v + 2.6, .03)); r.q("WALNUT", 0, r.L, v, v + 1.0, .02, WAL); r.q("SUBWAY", 7.3, r.L - .1, v + 1.0, v + 2.5, .02, srgb(244, 226, 190))
    a = x0 + 3.1; k = counter(a, x1 - 1.1, DEPTH_Z + 1.35, DEPTH_Z + 2.05, v, .62, col=WAL); S("PASTRY", k.r(.05, k.L - .05, v + .66, v + 1.36, -.02)); glass([k.p(.03, v + .66, .01), k.p(k.L - .03, v + .66, .01), k.p(k.L - .03, v + 1.36, -.12), k.p(.03, v + 1.36, -.12)], k.n); box("PAINT", k.p(k.L / 2, v + 1.38, -.38), (k.L, .04, .56), OFFWHITE)
    for i in range(4): pendant(a + .5 + 1.35 * i, v + 2.30, DEPTH_Z + 2.25, c, BLACK if i % 2 else srgb(160, 36, 30), .22)
    for x, z in ((x0 + 1.2, 637.6), (x0 + 3.2, 637.4), (x0 + 1.3, 635.4)): table(x, z, v, .36, OFFWHITE); chair(x - .62, z, v, math.pi / 2, WAL); chair(x + .62, z, v, -math.pi / 2, WAL)
    pendant(x0 + 2.2, v + 2.35, 637.3, c, BLACK, .34)
    x0, x1 = GE[0] + .12, GE[1] - .12; r = room(x0, x1, DEPTH_Z, ZG - .02, v, c, "FLOORC", srgb(206, 196, 184), srgb(204, 164, 122), srgb(214, 178, 128)); S("CHALK", r.r(5.0, 11.4, v + 1.45, v + 3.25, .03)); S("PINTS", r.r(.25, 1.50, v + .02, v + 2.25, .30)); box("PAINT", r.p(.875, v + 1.13, .14), (1.3, 2.3, .29), CHROME, skip="b"); r.q("WALNUT", 1.6, r.L, v, v + 1.2, .015, WAL)
    k = counter(x0 + 4.2, x1 - .3, DEPTH_Z + 1.45, DEPTH_Z + 2.25, v, 1.02, "TERRAZZO", top=WAL); q = [k.p(.6, v + 1.075, -.62), k.p(k.L - .8, v + 1.075, -.62)]; S("TUBS", [k.p(.6, v + 1.08, -.08), k.p(k.L - .8, v + 1.08, -.08), q[1] + UP * .03, q[0] + UP * .03]); glass([k.p(.5, v + 1.08, -.04), k.p(k.L - .7, v + 1.08, -.04), k.p(k.L - .7, v + 1.42, -.22), k.p(.5, v + 1.42, -.22)], k.n)
    for i in range(5): pendant(x0 + 5.0 + 1.75 * i, v + 2.42, DEPTH_Z + 2.3, c, CHAR, .17)
    for i in range(4): z = 634.4 + .95 * i; S("FABRIC", [(x0 + 1.0, c - .62, z), (x0 + 7.0, c - .62, z), (x0 + 7.0, c - .02, z), (x0 + 1.0, c - .02, z)], sub=(0, 0, 1, .5))
    bar = Wall((SLOT_S[1] + 12.05, ZG - .32), (SLOT_S[1] + 15.45, ZG - .32)); bar.b("WOOD", 0, bar.L, v + 1.02, v + 1.08, -.38, 0, OAK, bottom=True)
    for i in range(4): x, z = bar.xz(.45 + .85 * i, -.62); tube("PAINT", (x, v, z), (x, v + .72, z), .03, .03, 4, BLACK); tube("PAINT", (x, v + .72, z), (x, v + .77, z), .17, .17, 7, BLACK, True); tube("PAINT", (x, v, z), (x, v + .03, z), .19, .16, 6, BLACK, True)
    mark("PROP", bar.p(bar.L / 2, v + .55, -.35), None, (bar.L, 1.1, .75))
    for x, z in ((x0 + 1.4, 637.5), (x0 + 3.4, 637.2)): table(x, z, v, .32, OAK); chair(x + .6, z, v, -math.pi / 2, BLACK)


def court():
    """Courtyard: pavers, raised planter, the red steel screen and frame, lobby, and the passage to the stair."""
    global OBJ
    x0, x1 = GW[1], GE[0]; z = SLOT_S[2]; flat("PAVER", x0, x1, SLOT_N[2] - .6, ZG, FB, srgb(206, 204, 202)); floor_mark(x0, x1, SLOT_N[2] - .6, ZG, FB); xl = -654.55
    w = Wall((xl, z), (x1, z)); w.q("LAP", 0, .95, FB, B_SOF, 0, SIDING); frame(w, (.95, w.L, FB, B_SOF), 0, (2.0, 3.1), (FB + 2.42,), FRAMEW, .07); S("LOBBY", w.r(.95, w.L, FB + .02, B_SOF - .02, -.9)); flat("PLASTER", xl + .95, x1, z - .9, z, FB + .012, OFFWHITE); s = Wall((xl, SLOT_N[2]), (xl, z)); s.q("LAP", 0, s.L, FB, B_SOF, 0, SIDING); Wall((SLOT_N[1], SLOT_N[2]), (xl, SLOT_N[2])).q("LAP", 0, .25, FB, B_SOF, 0, SIDING); solid(w, 0, w.L, FB - .2, B_SOF, -.3, .02); solid(s, 0, s.L, FB - .2, B_SOF, -.3, .02)
    # grey canopy across the mouth of the court, with the red street number
    a, b = SLOT_S[0], SLOT_S[1]; y0, y1 = B_SOF - .02, B_SOF + .36; q = Wall((a, ZF - .12), (b, ZF - .12)); q.q("PAINT", 0, q.L, y0, y1, 0, OFFWHITE); flat("PAINT", a, b, 637.7, ZF - .12, y0, GREYST, False); flat("MEMB", a, b, 637.7, ZF - .12, y1); Wall((b, 637.7), (a, 637.7)).q("PAINT", 0, b - a, y0, y1, 0, GREYST)
    S("N3339", q.r(q.L - 1.05, q.L - .12, y0 - .005, y1 - .02, .012)); E("warm", [((a + b) / 2 + .09 * math.cos(t), y0 - .006, 638.9 + .09 * math.sin(t)) for t in np.arange(6) * math.pi / 3], -UP); mark("FLOOR", ((a + b) / 2, (y0 + y1) / 2, (637.7 + ZF) / 2), None, (b - a, y1 - y0, ZF - 637.7))
    # red frame: screen between two posts, beams running back to the lobby and across to the east wall
    sx, zs, hb = (-654.35, -652.85), 634.3, FB + 3.12; yp = FB + .05
    for x in sx: box("PAINT", (x, (yp + hb) / 2, zs), (.10, hb - yp, .10), REDST)
    S("SCREEN", [(sx[0], yp + .45, zs), (sx[1], yp + .45, zs), (sx[1], hb, zs), (sx[0], hb, zs)]); beam = lambda xa, xb, za, zb: box("PAINT", ((xa + xb) / 2, hb + .09, (za + zb) / 2), (abs(xb - xa) + .10, .20, abs(zb - za) + .10), REDST, skip="")
    beam(sx[0], x1 - .1, zs, zs); beam(sx[0], sx[0], z + .1, zs - .1); beam(x1 - .15, x1 - .15, z + .1, zs - .1); beam(sx[1], sx[1], z + .1, zs - .1); mark("PROP", ((sx[0] + sx[1]) / 2, FB + 1.6, zs), None, (1.6, 3.2, .14))
    planter(-653.05, -651.15, 630.6, 637.3, FB, .50, (2, 3), top=.55, step=1.1); leaves(-652.9, FB + .02, 634.0, .8, .7, (2, 3), 2)
    # stair up to the deck in the north slot
    a, b = x0 + .12, SLOT_N[1] - .10; n = 20; z0, z1 = SLOT_N[2] - .6, BZ0 + .95; top = B_LV[0]; flat("PAVER", x0, SLOT_N[1], SLOT_N[2] - .6, SLOT_N[2], FB + .002, srgb(206, 204, 202))
    for i in range(n): zz = lambda k: z0 + (z1 - z0) * k / n; ya, yb = FB + (top - FB) * i / n, FB + (top - FB) * (i + 1) / n; T("STEEL", [(a, ya, zz(i)), (b, ya, zz(i)), (b, yb, zz(i)), (a, yb, zz(i))], GALV, (0, 0, 1)); T("FLAG", [(a, yb, zz(i)), (b, yb, zz(i)), (b, yb, zz(i + 1)), (a, yb, zz(i + 1))], mul(WHITE, .9), UP)
    T("STEEL", [(a, FB - .2, z0), (a, top - .25, z1), (b, top - .25, z1), (b, FB - .2, z0)], GREYST, -UP)
    for x in (a, b):
        for o in (-1, 1): T("STEEL", [(x, FB - .22, z0), (x, FB + .2, z0), (x, top + .02, z1), (x, top - .30, z1)], GALV, (o, 0, 0))
        tube("METAL", (x, FB + 1.1, z0), (x, top + .95, z1), .024, .024, 5, GALV); S("RAIL", [(x, FB + .1, z0), (x, top + .02, z1), (x, top + .95, z1), (x, FB + 1.1, z0)])
    slab4("FLOOR", (a, FB, z0), (b, FB, z0), (b, top, z1), (a, top, z1)); flat("FLAG", SLOT_N[0], SLOT_N[1], BZ0 - .02, z1, top, mul(WHITE, .9)); floor_mark(SLOT_N[0], SLOT_N[1], BZ0, z1, top)


def north_deck():
    """Second-floor deck along the north side and its orange sunshades; the ortho shows it just past the surveyed wall."""
    y, z0 = B_LV[0], 613.7; flat("FLAG", BX0, BX1, z0, BZ0, y, mul(WHITE, .86)); flat("CONCRETE", BX0, BX1, z0, BZ0, y - .30, mul(WHITE, .7), False); floor_mark(BX0, BX1, z0, BZ0, y)
    for w in (Wall((BX1, z0), (BX0, z0)), Wall((BX0, z0), (BX0, BZ0)), Wall((BX1, BZ0), (BX1, z0))):
        w.q("CONCRETE", 0, w.L, y - .30, y, 0); k = max(1, round(w.L / 4.1)); [S("RAIL", w.r(w.L * i / k, w.L * (i + 1) / k, y + .02, y + 1.08, -.05)) for i in range(k)]; solid(w, 0, w.L, y, y + 1.1, -.08, 0)
    for i in range(5): x = BX0 + .8 + (BX1 - BX0 - 1.6) * i / 4; g = dem(x, z0 + .4); box("CONCRETE", (x, (Y_SKIRT + y - .3) / 2, z0 + .4), (.34, y - .3 - Y_SKIRT, .34), WHITE, skip="tb"); mark("POLE", (x, g - .2, z0 + .4), None, (.36, 3.6, .36))
    for x in (-648.3, -643.3):
        tube("METAL", (x, y, 614.9), (x, y + 2.3, 614.9), .03, .03, 5, GALV); P4 = [V(x + a, y + 2.15, 614.9 + b) for a, b in ((-1.15, .95), (1.15, .95), (1.15, -.95), (-1.15, -.95))]; tip = V(x, y + 2.5, 614.9)
        for p, q in zip(P4, P4[1:] + P4[:1]): o = (p + q) / 2 - V(x, y + 2.15, 614.9); T("PAINT", [p, q, tip], ORANGE, o + UP * 2); T("PAINT", [p, q, tip], mul(ORANGE, .6), -o - UP * 2)


def side_courts():
    """Covered cafe court between Theory 33 and 3339, its green roof, and the gated canopy east of Salt & Straw."""
    global OBJ
    OBJ = "DivStraw_3339"; x0, x1, zb = AX1 + .02, BX0 + .45, 631.5; y0, y1 = FB + 3.08, FB + 3.44
    flat("PAVER", x0, x1, zb, ZG, FB, srgb(196, 192, 188)); floor_mark(x0, x1, zb, ZG, FB); flat("PAINT", x0, x1, zb, ZF - .25, y0, GREYST, False); w = Wall((x0, ZF - .25), (BX0, ZF - .25)); w.q("CONCRETE", 0, w.L, y0, y1, 0, WHITE); flat("MEMB", x0, x1, zb + .5, ZF - .25, y1, srgb(190, 192, 192)); flat("SEDUM", x0, BX0, AZ0 + .3, zb + .5, y1 + .02); floor_mark(x0, x1, AZ0 + .3, ZF - .25, y1, .34)
    w.b("CONCRETE", .42, 1.05, FB - .3, y0, -.55, -.10, WHITE, top=False); T("CONCRETE", [w.p(.42, FB - .3, -.55), w.p(1.05, FB - .3, -.55), w.p(1.05, y0, -.55), w.p(.42, y0, -.55)], WHITE, -w.n); solid(w, .42, 1.05, Y_SKIRT, y0, -.55, -.10)
    b = Wall((x0, zb), (x1, zb)); b.q("LAP", 0, 1.1, FB, y0, 0, SIDING); frame(b, (1.1, b.L - .5, FB, y0), 0, (2.1, 3.1, 4.1), (FB + 2.35,), FRAMEW, .07); b.q("LAP", b.L - .5, b.L, FB, y0, 0, SIDING); S("LOBBY", b.r(1.1, b.L - .5, FB + .02, y0 - .02, -.8), sub=(0, 0, 1, .95)); S("EXIT", b.r(2.3, 2.75, FB + 2.55, FB + 2.76, .03)); solid(b, 0, b.L, Y_SKIRT, y0, -.3, .03)
    n = Wall((BX0, AZ0 + .3), (x0, AZ0 + .3)); n.q("CONCRETE", 0, n.L, FB - .3, y1 + .02); solid(n, 0, n.L, Y_SKIRT, y1, -.3, .02)
    for i, (x, z) in enumerate(((-670.3, 637.0), (-670.3, 634.6), (-668.2, 634.4))): table(x, z, FB, .34, BLACK); chair(x - .62, z, FB, math.pi / 2, CHAR); chair(x + .62, z, FB, -math.pi / 2, CHAR)
    pot(-666.95, 639.35, FB, .22, .40, CHAR, .9, (0, 1)); E("warm", [(-669.2 + .09 * math.cos(t), y0 - .006, 637.5 + .09 * math.sin(t)) for t in np.arange(6) * math.pi / 3], -UP)
    a, c = GE[1], BX1 + 3.45; w = Wall((a, ZF - .25), (c, ZF - .25)); u = BX1 - a; w.q("PAINT", u, w.L, y0, y1, 0, GREYST); flat("PAINT", BX1, c, 636.4, ZF - .25, y0, GREYST, False); flat("MEMB", BX1, c, 636.4, ZF - .25, y1); T("PAINT", [(c, y0, ZF - .25), (c, y0, 636.4), (c, y1, 636.4), (c, y1, ZF - .25)], GREYST, (1, 0, 0)); Wall((c, 636.4), (BX1, 636.4)).q("PAINT", 0, c - BX1, y0, y1, 0, GREYST); floor_mark(BX1, c, 636.4, ZF - .25, y1, .34)
    box("CONCRETE", (c - .35, (FB - .4 + y0) / 2, ZG - .25), (.60, y0 - FB + .4, .60), WHITE, skip="tb"); mark("BOX", (c - .35, (Y_SKIRT + y0) / 2, ZG - .25), None, (.60, y0 - Y_SKIRT, .60)); g = Wall((a, ZG - .35), (c - .65, ZG - .35)); g.skin("CORR", 0, g.L, FB, FB + 2.9, (), 0, CHAR); g.q("PAINT", 0, g.L, FB + 1.2, FB + 1.3, .02, BLACK); solid(g, 0, g.L, FB - .3, FB + 2.9, -.06, .04)
    flat("FLAG", BX1, c, 636.4, ZG, FB); floor_mark(BX1, c, 636.4, ZG, FB); g.q("CORR", 0, g.L, FB, FB + 2.9, -.05, CHAR, True)


# ------------------------------------------------------------------------------------------------ 3377: Cicoria and Ava Gene's
CS = Wall(RING_C[0], RING_C[1]); C_MID = 15.5           # paint line between the two gables
C_BAY = [(1.0, 4.7), (5.8, 9.4), (10.5, 14.3), (17.2, 21.4), (22.7, 26.2), (27.2, 30.1)]
C_REC = .95
C_DOOR = {2: (11.9, 12.95), 3: (18.35, 20.35)}          # bay -> door opening


def c_profile(u):
    return float(np.interp(u, [0, 7.8, 15.5, 23.2, CS.L], [C_EAVE, C_PEAK, C_VAL, C_PEAK, C_EAVE]))


def build_3377():
    global OBJ
    OBJ = "DivStraw_3377"; w = CS; L = w.L; lo = FC - .25; M = C_MID; mid = FC + 4.25
    hs = [(a, b, lo, C_HEAD) for a, b in C_BAY]
    w.skin("STUCCO", 0, M, lo, FC + 1.1, hs[:3], 0, TAN); w.skin("STUCCO", 0, M, FC + 1.1, mid, hs[:3], 0, OFFWHITE); w.skin("STUCCO", M, L, lo, mid, hs[3:], 0, TAUPE)
    for us, c in (((0, 7.8, M), OFFWHITE), ((M, 23.2, L), TAUPE)): T("STUCCO", [w.p(us[0], mid), w.p(us[2], mid), w.p(us[2], c_profile(us[2])), w.p(us[1], C_PEAK), w.p(us[0], c_profile(us[0]))], c, w.n)
    for i, (a, b) in enumerate(C_BAY):                  # recessed bays: white plaster for Cicoria, glazed tile for Ava Gene's
        ava = i > 2; h = (a, b, lo, C_HEAD); m, c = ("TILE", WHITE) if ava else ("STUCCO", OFFWHITE); w.reveal(m, h, C_REC, c, sill=False)
        g = lambda u, d: w.xz(u, d); P4 = [V(g(a, 0)[0], walk(*g(a, 0)) + .012, g(a, 0)[1]), V(g(b, 0)[0], walk(*g(b, 0)) + .012, g(b, 0)[1]), V(g(b, -C_REC)[0], FC, g(b, -C_REC)[1]), V(g(a, -C_REC)[0], FC, g(a, -C_REC)[1])]; T("FLAG", P4, WHITE, UP); slab4("FLOOR", *P4, lap=.08)
        n = 4 if b - a > 3.6 else 3; d = C_DOOR.get(i); us = [a + (b - a) * k / n for k in range(1, n)] if not d else list(d); foot = .45 if not d else 0
        if foot: w.q(m if ava else "WALNUT", a, b, FC - .1, FC + foot, -C_REC + .02, c if ava else CHAR); w.q("PLASTER", a, b, FC, FC + foot, -C_REC - .06, OFFWHITE, back=True)
        frame(w, (a, b, FC + foot, C_HEAD), -C_REC, us, (FC + 2.48,), BLACK, .07, door=(*d, FC + 2.48) if d else None, both=True)
        if i == 2: leaf(w, d[0] + .02, -C_REC, 1.0, FC, WAL, wood=True)
        if i == 3: leaf(w, d[0] + .02, -C_REC, .96, FC, OAK, pull="bar", wood=True, hgt=2.40); leaf(w, d[1] - .02, -C_REC, .96, FC, OAK, pull="bar", wood=True, hgt=2.40); [w.b("WOOD", u - .05, u + .05, FC, FC + 2.48, -C_REC - .04, -C_REC + .05, OAK) for u in (d[0] - .05, d[1] + .05)]
        for u0, u1 in ((a, d[0]), (d[1], b)) if d else ((a, b),): solid(w, u0, u1, FC - .3, C_HEAD, -C_REC - .08, -C_REC + .04)
        if d: solid(w, *d, FC + 2.5, C_HEAD, -C_REC - .08, -C_REC + .04)
        E("warm", [w.p((a + b) / 2 + .07 * math.cos(t), C_HEAD - .008, -.5 + .07 * math.sin(t)) for t in np.arange(6) * math.pi / 3], -UP)
    ed = [0] + [v for b in C_BAY for v in b] + [L]
    for a, b in zip(ed[::2], ed[1::2]): solid(w, a, b, Y_SKIRT, C_HEAD, -C_REC, .03)
    solid(w, 0, L, C_HEAD, FC + 5.0, -.30, .03)
    for a, b in ((0, 7.8), (7.8, M), (M, 23.2), (23.2, L)):                                           # dark coping along the double gable
        ya, yb = c_profile(a), c_profile(b); T("PAINT", [w.p(a, ya - .16, .05), w.p(b, yb - .16, .05), w.p(b, yb + .03, .05), w.p(a, ya + .03, .05)], COPING, w.n); T("PAINT", [w.p(a, ya + .03, .05), w.p(b, yb + .03, .05), w.p(b, yb + .03, -.34), w.p(a, ya + .03, -.34)], COPING, UP)
        T("PAINT", [w.p(a, ya + .03, -.34), w.p(b, yb + .03, -.34), w.p(b, yb - .14, -.34), w.p(a, ya - .14, -.34)], COPING, -w.n)
    # other walls
    e, n, v = Wall(RING_C[1], RING_C[2]), Wall(RING_C[2], RING_C[3]), Wall(RING_C[3], RING_C[0]); base = lo
    eh = [(2.2 + 5.6 * k, 4.8 + 5.6 * k, FC + 1.05, FC + 3.45) for k in range(4)]; e.skin("STUCCO", 0, e.L, base, C_EAVE, eh, 0, TAUPE)
    for k, h in enumerate(eh): apt(e, h, k, (h[0] + 1.3,), (FC + 2.5,), BLACK, .18, "STUCCO", mul(TAUPE, .9))
    e.b("PAINT", 25.4, 26.5, FC + .55, FC + 2.75, 0, .05, CHAR)
    vh = [(21.6, 24.6, FC + .5, FC + 3.2), (25.6, 28.4, FC + .5, FC + 3.2)]; v.skin("STUCCO", 0, v.L, base, FC + 1.1, vh, 0, TAN); v.skin("STUCCO", 0, v.L, FC + 1.1, C_EAVE, vh, 0, OFFWHITE)
    for h in vh: v.reveal("STUCCO", h, .18, OFFWHITE); frame(v, h, -.18, ((h[0] + h[1]) / 2,), (FC + 2.48,), BLACK, both=True)
    n.q("STUCCO", 0, n.L, base, C_EAVE, 0, srgb(176, 172, 164)); q = lambda u: L - u
    for a, m, b in ((0, 7.8, M), (M, 23.2, L)): T("STUCCO", [n.p(q(b), C_EAVE), n.p(q(a), C_EAVE), n.p(q(a), c_profile(a)), n.p(q(m), C_PEAK), n.p(q(b), c_profile(b))], srgb(176, 172, 164), n.n)
    for u in (8.0, 19.5): n.b("PAINT", u, u + 1.1, FC + .9, FC + 3.05, 0, .05, CHAR)
    for s in (e, n, v): solid(s, 0, s.L, Y_SKIRT, C_EAVE, -.30, .03)
    for s in (e, v): coping(s, C_EAVE + .06, .30, e0=0, e1=0)
    skirt(RING_C, lo + .01)
    # roof: two low gables running north, pale edge flashing, the patched valley, and the plant off the ortho
    g = lambda u, d, k=-.10: V(w.xz(u)[0], c_profile(u) + k, CZ1 - d); D = CZ1 - CZ0
    for a, b in ((1.9, 7.8), (7.8, 14.6), (16.4, 23.2), (23.2, L - 1.9)): T("SHINGLE", [g(a, .30), g(b, .30), g(b, D), g(a, D)], WHITE, UP)
    for a, b in ((.28, 1.9), (14.6, M), (M, 16.4), (L - 1.9, L - .28)): T("MEMB", [g(a, .30), g(b, .30), g(b, D), g(a, D)], srgb(196, 198, 200), UP)
    for a, b in ((0, 7.8), (7.8, M), (M, 23.2), (23.2, L)): slab4("FLOOR", g(a, 0), g(b, 0), g(b, D), g(a, D))
    X = lambda u: w.xz(u)[0]
    for u, d, sx, sz, h in ((14.3, 19.2, 1.5, 1.6, 1.1), (17.0, 19.2, 1.5, 1.6, 1.1), (14.2, 27.9, 1.5, 1.6, 1.0), (16.9, 27.9, 1.5, 1.6, 1.0), (21.5, 6.4, 1.1, 2.6, .9), (5.0, 9.0, 4.6, .7, .7)): vent(X(u), CZ1 - d, c_profile(u) - .25, sx, sz, h, srgb(206, 204, 190), sx == 1.5)
    for u, d in ((11.3, 11.5), (11.4, 16.0), (11.4, 20.4), (19.6, 18.0), (19.6, 14.2), (26.6, 11.0), (28.6, 8.4), (5.9, 12.6), (4.0, 12.0), (24.9, 8.6), (27.4, 24.4)): pipe(X(u), CZ1 - d, c_profile(u) - .12, .6, .12)
    front_3377(); rooms_3377()


def front_3377():
    """Awnings, signs, trellis, sidewalk tables and planting, as photographed in 2016 and March 2022."""
    global OBJ
    OBJ = "DivStraw_Signage"; w = CS; top, lo = FC + 3.42, FC + 2.72
    for i, (a, b) in enumerate(C_BAY):
        if i < 3: canvas(w, a + .04, b - .04, top, lo, .80, "AWNR", f"VR{i}", .22, -C_REC + .03, RED)
        else: canvas(w, a + .04, b - .04, top + .05, lo, .55 if i == 3 else .45, "AWNG", "VALG", .17, -C_REC + .03, srgb(214, 208, 196))
    word(w, "CICORIA", 12.25, FC + 4.10, .78, "red", RED, .07, .02, "round", 3, .03, tol=.016)
    S("N33", w.r(14.62, 15.42, FC + 4.14, FC + 4.64, .012)); S("N77", w.r(15.56, 16.36, FC + 4.14, FC + 4.64, .012))
    for u in (.5, 5.25, 9.95): S("CICO", w.r(u - .36, u + .36, FC + 1.72, FC + 2.32, .012))
    blade(w, 22.05, FC + 3.62, FC + 4.42, .40, 2.00, "AVA", col=NAVY); tube("STEEL", w.p(22.05, FC + 5.35, 0), w.p(22.05, FC + 4.54, 1.9), .012, .012, 3, BLACK)
    for u in (18.84, 19.84): S("AVAD", w.r(u - .30, u + .30, FC + 2.72, FC + 2.97, -C_REC + .012))
    S("LATT", w.r(14.45, 16.95, FC + .3, FC + 3.55, .07))
    pts = [w.p(16.9 + 13.4 * k / 12, FC + 3.98 - .34 * math.sin(math.pi * ((k % 4) / 4)), .9 + .5 * math.sin(k * .8)) for k in range(13)]                                            # festoon lights along Ava Gene's front
    for p, q in zip(pts, pts[1:]): tube("STEEL", p, q, .008, .008, 3, BLACK); tube("PAINT", q - UP * .12, q, .045, .012, 4, sw="warm")
    for u in (17.0, 21.95, 26.7, 30.5): tube("PAINT", w.p(u, FC + 3.28, .04), w.p(u, FC + 3.50, .14), .05, .09, 6, BLACK, True)
    OBJ = "DivStraw_Site"; yy = lambda u, d: walk(*w.xz(u, d)) + .006
    for u, k in ((16.0, 0), (17.0, 2), (22.0, 1), (26.7, 0), (30.5, 2)): x, z = w.xz(u, .42); pot(x, z, yy(u, .42), .27, .50, TERRA if k != 2 else CHAR, 1.35, (k, (k + 1) % 4))
    for i, u in enumerate((15.0, 15.9)): x, z = w.xz(u, .25); S("IVY", [(x - .7, FC - .1, z), (x + .7, FC - .1, z), (x + .7, FC + 1.9, z), (x - .7, FC + 1.9, z)])
    for u in (23.5, 25.3, 28.0, 29.3):                  # Ava Gene's: wood tables against the wall, rattan chairs
        x, z = w.xz(u, .45); y = yy(u, .45); box("WOOD", (x, y + .74, z), (.68, .05, .62), srgb(150, 92, 60), skip=""); tube("PAINT", (x, y, z), (x, y + .72, z), .035, .035, 4, BLACK); mark("PROP", (x, y + .38, z), None, (.68, .76, .62)); chair(x, z + .55, y, math.pi)
    for u in (2.85, 7.6):                               # Cicoria: picnic tables in front of the first two bays
        x, z = w.xz(u, .95); y = yy(u, .95); box("WOOD", (x, y + .74, z), (1.75, .05, .68), CHAR, skip="")
        for s in (-1, 1): box("WOOD", (x, y + .44, z + s * .60), (1.75, .05, .24), CHAR, skip=""); box("PAINT", (x + s * .6, y + .36, z), (.06, .72, .90), BLACK)
        mark("PROP", (x, y + .38, z), None, (1.75, .78, 1.45))
    # the striped side patio along the west wall
    v = Wall(RING_C[3], RING_C[0]); a, b = v.L - 9.7, v.L - .12; OBJ = "DivStraw_Signage"; S("AWNR", [v.p(a, FC + 2.45, 2.45), v.p(b, FC + 2.45, 2.45), v.p(b, FC + 3.85, .03), v.p(a, FC + 3.85, .03)]); S("VR1", v.r(a, b, FC + 2.20, FC + 2.46, 2.45), sub=(0, 0, .18, 1)); s = [v.p(b, FC + 2.45, .03), v.p(b, FC + 2.45, 2.45), v.p(b, FC + 2.52, 2.45), v.p(b, FC + 3.85, .03)]; S("AWNR", s, sub=(0, 0, .6, 1))
    OBJ = "DivStraw_Site"; x1 = CX0; xo = v.xz(0, 2.45)[0]; zb = v.xz(a)[1]; apron(xo - .1, x1, ZG + .3, CZ1 + .15, FC + .02); flat("FLAG", xo - .1, x1, zb, ZG + .3, FC + .02); floor_mark(xo - .1, x1, zb, ZG + .3, FC + .02); skirt([(xo - .1, CZ1 + .1), (x1, CZ1 + .1), (x1, zb), (xo - .1, zb)], FC - .12, 0)
    for k in range(4): u = a + .1 + (b - a - .2) * k / 3; p = v.p(u, FC, 2.38); box("PAINT", p + UP * 1.22, (.08, 2.46, .08), BLACK); mark("POLE", p, None, (.2, 2.45, .2))
    for u in (a + 2.4, a + 5.2, a + 7.8): x, z = v.xz(u, 1.15); table(x, z, FC + .02, .36, WAL); chair(x, z - .66, FC + .02, 0, RATTAN); chair(x, z + .66, FC + .02, math.pi, RATTAN)
    for u in (a + 1.6, a + 4.8): planter(*sorted((v.xz(0, 2.30)[0], v.xz(0, 2.62)[0])), v.xz(u)[1] - 1.1, v.xz(u)[1] + 1.1, FC, .55, (0, 1), CHAR, .8, 1.1)


def rooms_3377():
    """Cicoria's tiled pizza counter under open trusses, and Ava Gene's walnut bar and dining room."""
    global OBJ
    OBJ = "DivStraw_Interior"; w = CS; X = lambda u: w.xz(u)[0]; c = FC + 4.22; z = CZ1 - C_REC - .06
    r = room(X(.3), X(C_MID), DEPTH_Z, z, FC, c, "FLOORC", OFFWHITE, srgb(190, 174, 156), sides="e"); S("PIZZA", r.r(4.6, r.L - .1, FC + 1.0, FC + 4.1, .02)); r.q("SUBWAY", 0, 4.6, FC, c, .02); r.q("WALNUT", 4.6, r.L, FC, FC + 1.0, .02, WAL)
    va = Wall((X(.3), z), (X(.3), DEPTH_Z)); va.skin("PLASTER", 0, va.L, FC, c, [(.45, 3.3, FC + .5, FC + 3.2), (4.3, 6.2, FC + .5, FC + 3.2)], 0, OFFWHITE)
    k = counter(X(5.2), X(C_MID - 1.2), DEPTH_Z + 1.5, DEPTH_Z + 2.3, FC, 1.05, col=WAL); S("PASTRY", k.r(3.2, 7.0, FC + 1.1, FC + 1.62, -.10), sub=(0, 0, 1, .5)); glass(k.r(3.1, 7.1, FC + 1.08, FC + 1.68, -.03), k.n)
    for q in range(3):                                  # dark fir trusses
        zt = DEPTH_Z + 1.3 + 2.1 * q; box("WOOD", ((X(.3) + X(C_MID)) / 2, FC + 3.72, zt), (X(C_MID) - X(.3), .22, .14), WAL, skip="we")
    for q in range(6): pendant(X(1.9 + 2.2 * q), FC + 2.75, DEPTH_Z + 3.2, c, srgb(232, 232, 226), .24)
    for u in (1.5, 3.4, 7.2, 9.0): x, zz = X(u), 636.9; table(x, zz, FC, .38, WAL); chair(x - .64, zz, FC, math.pi / 2, OFFWHITE, OFFWHITE); chair(x + .64, zz, FC, -math.pi / 2, OFFWHITE, OFFWHITE)
    r = room(X(C_MID + .12), X(w.L - .3), DEPTH_Z, z, FC, c, "FLOORW", srgb(206, 178, 134), srgb(190, 140, 104), srgb(200, 184, 160)); S("BAR", r.r(.3, 7.3, FC + 1.05, FC + 3.6, .02)); S("DINE", r.r(7.5, r.L - .2, FC + .05, FC + 3.6, .02)); r.q("WALNUT", 0, 7.3, FC, FC + 1.05, .02, WAL)
    k = counter(X(C_MID + .6), X(C_MID + 7.2), DEPTH_Z + 1.35, DEPTH_Z + 1.95, FC, 1.08, col=srgb(150, 92, 56)); tube("METAL", k.p(0, FC + .2, .12), k.p(k.L, FC + .2, .12), .02, .02, 4, BRASS)
    for i in range(6): x, zz = k.xz(.6 + 1.08 * i, .50); tube("METAL", (x, FC, zz), (x, FC + .72, zz), .03, .03, 4, BRASS); tube("PAINT", (x, FC + .72, zz), (x, FC + .79, zz), .18, .18, 7, srgb(120, 40, 34), True)
    for i in range(7): pendant(X(C_MID + 1.1 + 2.1 * i), FC + 2.55, DEPTH_Z + (2.5 if i % 2 else 3.6), c, BRASS, .15)
    for u, zz in ((23.6, 637.0), (25.6, 636.2), (27.6, 637.0), (29.3, 635.8)): x = X(u); table(x, zz, FC, .38, OFFWHITE); chair(x - .64, zz, FC, math.pi / 2, WAL); chair(x + .64, zz, FC, -math.pi / 2, WAL)
    for i in (4, 5): a, b = C_BAY[i]; S("LACE", w.r(a + .07, b - .07, FC + 1.5, FC + 2.44, -C_REC - .10), sub=(0, 0, 1, .8))


# ------------------------------------------------------------------------------------------------ sidewalk
CURB_B, CURB_C = 643.5, 646.9                           # PBOT kerb lines in front of 3339 and of the bus bulb at 3377


def staple(x, z, yaw=0.0, col=STAPLE):
    """Blue inverted-U bike staple."""
    y = walk(x, z); u = rot_y(yaw) @ V(.38, 0, 0); c = V(x, y, z); a, b = c - u, c + u
    for p in (a, b): tube("METAL", p - UP * .05, p + UP * .74, .028, .028, 5, col)
    tube("METAL", a + UP * .74, a + u * .3 + UP * .87, .028, .028, 5, col); tube("METAL", a + u * .3 + UP * .87, b - u * .3 + UP * .87, .028, .028, 5, col); tube("METAL", b - u * .3 + UP * .87, b + UP * .74, .028, .028, 5, col); mark("PROP", c + UP * .44, rot_y(yaw), (.84, .88, .10))


def bike(x, z, yaw, col):
    """City bike leaning on a staple: two wheels and a diamond frame."""
    y = walk(x, z) + .34; R = rot_y(yaw); q = lambda a, b: V(x, y, z) + R @ V(a, b, 0)
    for a in (-.52, .52):
        P_ = [q(a + .33 * math.cos(t), .33 * math.sin(t)) for t in np.arange(9) * 2 * math.pi / 9]
        for p, r in zip(P_, P_[1:] + P_[:1]): tube("PAINT", p, r, .018, .018, 3, BLACK)
    for a, b in (((-.52, 0), (-.02, -.02)), ((-.52, 0), (-.18, .42)), ((-.02, -.02), (-.22, .55)), ((-.18, .42), (.36, .46)), ((-.02, -.02), (.36, .40)), ((.52, 0), (.34, .58))): tube("PAINT", q(*a), q(*b), .018, .018, 3, col)
    box("PAINT", q(-.24, .58), (.24, .05, .12), BLACK, yaw); tube("PAINT", q(.34, .60) + R @ V(0, 0, -.24), q(.34, .60) + R @ V(0, 0, .24), .014, .014, 3, BLACK)


def bench(w, u0, u1, d, y):
    """Black strap-metal bench with its back to the glass."""
    for k in range(3): w.b("PAINT", u0, u1, y + .42, y + .45, d + .13 * k, d + .10 + .13 * k, BLACK, ends=False)
    for v in (.58, .72): w.b("PAINT", u0, u1, y + v, y + v + .07, d - .05, d - .03, BLACK, ends=False)
    for u in (u0 + .15, u1 - .15): w.b("PAINT", u - .02, u + .02, y, y + .80, d - .06, d - .03, BLACK); w.b("PAINT", u - .02, u + .02, y, y + .43, d + .32, d + .36, BLACK)
    solid(w, u0, u1, y, y + .8, d - .06, d + .38, "PROP")


def build_site():
    global OBJ
    OBJ = "DivStraw_Site"
    for i, x in enumerate((-650.6, -649.2, -643.4, -642.0, -640.6)): staple(x, 642.75, math.pi / 2)
    bike(-649.02, 642.72, math.pi / 2, srgb(200, 60, 50)); bike(-641.82, 642.70, math.pi / 2, srgb(70, 140, 150)); staple(-669.6, 642.7, math.pi / 2)
    w = Wall((SLOT_S[1], ZG), (BX1, ZG)); bench(w, 12.1, 13.6, .35, FB - .02); bench(w, 13.8, 15.3, .35, FB - .02); bench(w, 4.1, 5.6, .35, FB - .02)
    aframe(-642.0, 641.05, "AFSALT", -.15); aframe(CS.xz(9.95)[0], 642.9, "AFCICO", .1)
    x, z = -652.9, 642.6; y = walk(x, z); tube("METAL", (x, y, z), (x, y + .95, z), .27, .29, 9, GREYST); tube("PAINT", (x, y + .95, z), (x, y + 1.05, z), .30, .18, 9, BLACK, True); mark("PROP", (x, y + .52, z), None, (.58, 1.05, .58))
    for a, b in ((-688.9, -686.9), (-664.9, -663.3)): planter(a, b, 642.45, 643.05, walk((a + b) / 2, 642.7), .45, (1, 2), GREYST, .8)
    for a, b in ((15.3, 18.0), (1.2, 4.6)):             # concrete planters and hand rail on the bus bulb
        x0, x1 = CS.xz(a)[0], CS.xz(b)[0]; planter(x0, x1, 642.55, 643.20, walk((x0 + x1) / 2, 642.9), .52, (0, 2), WHITE, .95, .7)
    x0, x1 = CS.xz(14.6)[0], CS.xz(22.6)[0]; zr = 644.6
    for k in range(6): x = x0 + (x1 - x0) * k / 5; y = walk(x, zr); tube("METAL", (x, y - .05, zr), (x, y + .98, zr), .025, .025, 5, GALV); mark("POLE", (x, y, zr), None, (.2, 1.0, .2))
    tube("METAL", (x0, walk(x0, zr) + .98, zr), (x1, walk(x1, zr) + .98, zr), .025, .025, 5, GALV); tube("METAL", (x0, walk(x0, zr) + .45, zr), (x1, walk(x1, zr) + .45, zr), .018, .018, 4, GALV)
    for u in (20.9, 17.9):                              # barrel planters beside Ava Gene's door
        x, z = CS.xz(u, .40); y = walk(x, z); tube("WOOD", (x, y, z), (x, y + .36, z), .25, .31, 9, srgb(196, 168, 128)); tube("WOOD", (x, y + .36, z), (x, y + .72, z), .31, .25, 9, srgb(196, 168, 128), True); S("FLOWER", [(x - .42, y + .66, z), (x + .42, y + .66, z), (x + .42, y + 1.16, z), (x - .42, y + 1.16, z)]); S("FLOWER", [(x, y + .66, z + .42), (x, y + .66, z - .42), (x, y + 1.16, z - .42), (x, y + 1.16, z + .42)]); mark("PROP", (x, y + .5, z), None, (.62, 1.0, .62))


DOORS = [("Theory 33 lobby", AS.xz(A_BAY[7][1] - .61)[0], AZ1, FA, 636.4), ("donut shop", AS.xz(A_BAY[2][0] + .73)[0], AZ1, FA, 635.8), ("nail salon", AS.xz(A_BAY[4][0] + .73)[0], AZ1, FA, 636.0),
         ("St. Honore", BX0 + 8.82, ZF, FB, 635.6), ("Salt & Straw", SLOT_S[1] + 10.85, ZF, FB, 635.7), ("courtyard", -655.45, ZF, FB, 626.4), ("side court", -669.25, ZF, FB, 632.4), ("Cicoria", CS.xz(12.43)[0], CZ1, FC, 635.6), ("Ava Gene's", CS.xz(19.35)[0], CZ1, FC, 635.4)]


def build():
    build_theory33(); build_3339(); side_courts(); build_3377()
    global OBJ
    OBJ = "DivStraw_Signage"; signs_a(); build_site(); clean(); return check_geometry()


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
    s = Sheet(SREG); s.a[:] = .08; g = np.random.default_rng(3333); YEL, PINK, GRN, CRM = (236, 204, 92), (206, 78, 104), (84, 128, 84), (246, 236, 204)
    # St. Honore's tile mural: red cartouche, green and pink border, sunflower panels, grout lines over everything
    s.use("MURAL", (158, 196, 176), .42); W, H = s.w, s.ht; frame_rect(s, 0, 0, W, H, 22, GRN, .35); frame_rect(s, 30, 30, W - 60, H - 60, 14, PINK, .42); [s.rect(x, 90, 78, H - 180, YEL, .45) for x in (58, W - 136)]
    for x in (97, W - 97):
        for y in range(130, H - 110, 62): s.ball(x + (8 if (y // 62) % 2 else -8), y, 23, 23, (226, 158, 40), .4, .05, .6); s.ball(x + (8 if (y // 62) % 2 else -8), y, 9, 9, (110, 62, 30), .3, 0, .6); s.line(x, y + 22, x, y + 42, 6, GRN, .3)
    s.paint(s.rrect(146, 60, W - 292, H - 120, 120), CRM, .5); s.paint(s.rrect(156, 70, W - 312, H - 140, 112), (186, 34, 34), .5); arc_text(s, "serif", "BOULANGERIE", W / 2, 238, 124, 38, CRM, .75, track=.02)
    for t, y, h, w in (("Café", 226, 66, 190), ("Méthode", 322, 60, 250), ("Artisanale", 408, 60, 276), ("Pâtisserie", 506, 62, 262)): s.paint(s.text("serif", t, W / 2 - w / 2, y, w, h), CRM, .75)
    for y in (306, 394, 490): s.line(W / 2 - 110, y, W / 2 + 110, y, 3, YEL, .6)
    for x in range(0, W, 64): s.rect(x, 0, 2, H, (150, 140, 126), .2, .1)
    for y in range(0, H, 64): s.rect(0, y, W, 2, (150, 140, 126), .2, .1)
    s.use("STH", (196, 86, 108), .42); frame_rect(s, 14, 12, 740, 168, 8, GRN, .4); s.paint(s.rrect(62, 26, 644, 140, 24), YEL, .55); s.paint(s.text("serif", "ST. HONORÉ", 110, 34, 548, 74, .05), INK, .1); s.paint(s.text("serif", "BOULANGERIE", 190, 122, 388, 32, .12), INK, .1); [s.ball(x, 96, 20, 20, CRM, .4, .1, .7) for x in (36, 732)]
    for x in range(0, 768, 64): s.rect(x, 0, 2, 192, (150, 120, 100), .2, .1)
    s.use("STHB", (58, 46, 30), .1); s.paint(s.rrect(6, 10, 756, 172, 74), (196, 158, 84), .35); s.paint(s.rrect(18, 22, 732, 148, 62), CRM, .62); s.paint(s.text("serif", "ST. HONORÉ", 96, 34, 576, 74, .06), INK, .1); s.paint(s.text("serif", "BOULANGERIE", 180, 122, 408, 32, .14), (120, 84, 30), .2)
    # Salt & Straw: laminated wood board, black slab letters, red ampersand between speed rules
    s.use("SALT", (150, 88, 48), .30); gr = noise(s.ht, s.w, 30, 2.4, 1.1, .5, seed=5); st = (np.mgrid[0:s.ht, 0:s.w][0] // 48) % 3; s.A[:] *= (.74 + .46 * gr + .07 * st)[..., None]; s.M[:] = s.A * .30; s.paint(s.rrect(20, 20, 600, 344, 30) - s.rrect(25, 25, 590, 334, 26), (92, 52, 28), .1)
    s.paint(s.text("serif", "SALT", 62, 150, 180, 84, .03), (26, 20, 18), .05); s.paint(s.text("serif", "STRAW", 376, 150, 210, 84, .03), (26, 20, 18), .05); s.paint(s.text("serif", "&", 242, 108, 134, 166), (206, 44, 32), .85)
    for y in (122, 134, 250, 262): [s.line(a, y + (6 if y < 200 else -6) * 0, b, y, 3, (26, 20, 18)) for a, b in ((62, 236), (384, 584))]
    s.paint(s.text("hum", "HANDMADE ICE CREAM", 190, 306, 260, 22, .08), (40, 26, 18), .05)
    s.use("AVA", (30, 54, 46), .18); frame_rect(s, 12, 12, 616, 296, 4, (200, 190, 160), .3); s.paint(s.text("geo", "AVA GENE'S", 54, 110, 532, 92, .07), W_, .95)
    s.use("CICO", (240, 236, 228), .22); R_ = (190, 30, 34); s.paint(s.text("round", "CICORIA", 24, 26, 336, 74, .02), R_, .4); s.paint(s.text("script", "Party Cut", 60, 112, 264, 78), R_, .3); s.paint(s.text("round", "PIZZERIA", 30, 208, 324, 62, .02), R_, .4); s.rect(40, 288, 304, 3, R_, .3)
    s.use("POSTER", (238, 206, 70), .30); s.rect(20, 18, 216, 206, (26, 26, 28), .1); arc_text(s, "serif", "SAINT HONORÉ", 128, 148, 104, 20, W_, .7); s.paint(s.text("serif", "BOULANGERIE", 34, 76, 188, 28), W_, .8)
    for i, t in enumerate(("Breakfast · Lunch · Dinner", "Sandwiches · Soups · Salads", "Desserts · Pastries · Breads", "Espresso & Tea Drinks", "Beer · Wine · Cider")): s.paint(s.text("serif", t, 34, 122 + 19 * i, 188, 13), YEL, .6)
    s.rect(20, 224, 216, 116, (244, 242, 236), .3); [s.rect(36, 240 + 13 * i, 184 - 30 * (i % 3), 4, (90, 90, 90)) for i in range(6)]; [s.rect(112 + 5 * (i % 7), 330 + 5 * (i // 7), 5, 5, INK) for i in range(42) if g.random() > .45]
    s.use("BLUESTAR", (26, 52, 104), .35); star = lambda x, y, r: s.paint(fill((s.ht, s.w), [[(x + (r if k % 2 == 0 else r * .42) * math.sin(k * math.pi / 5), y - (r if k % 2 == 0 else r * .42) * math.cos(k * math.pi / 5)) for k in range(10)]]), W_, .95); star(86, 98, 62); s.paint(s.text("hum", "BLUE STAR", 168, 42, 320, 62), W_, .95); s.paint(s.text("hum", "DONUTS", 168, 120, 320, 36, .25), (150, 196, 240), .8)
    s.use("NAILB", (18, 18, 20), .05); s.paint(s.text("hum", "NAILS", 150, 48, 332, 96), W_, 1.0); star(82, 96, 50)
    for reg, bg, fg, lines in (("AFSALT", (242, 236, 224), (206, 44, 32), ("SALT &", "STRAW", "SCOOPS", "& PINTS")), ("AFCICO", (186, 32, 34), W_, ("CICORIA", "PIZZA", "WINE", "SPRITZ")), ("AFBLUE", (236, 240, 244), (26, 52, 104), ("BLUE", "STAR", "DONUTS", "OPEN"))):
        s.use(reg, (60, 44, 32), .02); s.rect(16, 16, 288, 404, bg, .16); [s.paint(s.text("round", t, 40, 44 + 92 * i, 240, 64), fg if i < 2 else tuple(int(v * .8) for v in fg), .25) for i, t in enumerate(lines)]
    s.use("OPEN", (14, 14, 18), 0); ring_line(s, 128, 64, 112, 52, 9, (60, 130, 255), 1.0); s.paint(s.text("round", "OPEN", 52, 38, 152, 50), (255, 60, 50), 1.0)
    s.use("NEON", (16, 16, 20), 0); [s.paint(s.text("round", t, 40, 28 + 92 * i, 240, 62), c, 1.0) for i, (t, c) in enumerate((("NAILS", (255, 70, 120)), ("SPA", (70, 220, 120)), ("FACIAL", (90, 160, 255))))]
    s.use("EXIT", (12, 20, 14), 0); s.paint(s.text("hum", "EXIT", 22, 16, 148, 64), (60, 240, 120), 1.0)
    s.use("MENU", (34, 32, 32), .05); frame_rect(s, 0, 0, 256, 384, 10, (110, 70, 42), .15); s.paint(s.text("chalk", "Menu", 60, 26, 136, 50), (236, 214, 150), .7)
    for i in range(13): s.rect(28, 100 + 20 * i, int(g.integers(80, 140)), 5, (226, 222, 212), .5); s.rect(200, 100 + 20 * i, 26, 5, (226, 222, 212), .5)
    for n, i in SWATCH.items():
        c, e = {"white": ((250, 250, 246), 1.0), "warm": ((255, 220, 164), 1.0), "red": ((196, 26, 32), .42), "brass": ((226, 198, 130), .70), "ink": ((26, 24, 24), .1), "amber": ((240, 190, 50), .3), "orange": ((240, 138, 40), .2), "ice": ((200, 232, 255), 1.0)}[n]; k = (slice(SW_Y, SW_Y + 64), slice(i * 64, i * 64 + 64)); s.a[k] = np.array(c) / 255; s.e[k] = np.array(c) / 255 * e
    return np.clip(s.a, .004, 1), normal_from(s.h, 2.0), np.dstack([np.ones((N, N)), s.r, np.zeros((N, N))]), np.clip(s.e, 0, 1)


# ------------------------------------------------------------------------------------------------ cutout sheet: decals, railings, lattice, leaves
def tex_cutouts():
    """Albedo with alpha, and emission. The height channel of the canvas is the alpha."""
    s = Sheet(CREG); s.h[:] = 0; s.a[:] = .5; g = np.random.default_rng(77)
    for reg, cols in (("AWNR", ((188, 28, 32), (244, 240, 232))), ("AWNG", ((226, 220, 206), (70, 66, 64)))):
        s.use(reg, cols[0]); s.H[:] = 1; x = np.arange(s.w); k = 512 / 9
        if reg == "AWNR": m = (x // (512 / 18)).astype(int) % 2 == 1
        else: u = (x % k) / k; m = ((u > .30) & (u < .62)) | ((u > .68) & (u < .72)) | ((u > .20) & (u < .24))
        s.A[:, m] = np.array(cols[1]) / 255; s.A[:] *= (.90 + .14 * noise(s.ht, s.w, 1, 4, .6, 2, seed=3))[..., None]; s.M[:] = s.A * .05
    s.use("VALG", (226, 220, 206)); yy, xx = np.mgrid[0:s.ht, 0:s.w] + .5; u = (xx % (512 / 9)) / (512 / 9); d = ((u > .30) & (u < .62)) | ((u > .68) & (u < .72)); s.A[d] = np.array((70, 66, 64)) / 255; edge = 30 + 14 * np.abs(np.sin(math.pi * xx / (512 / 18))); s.H[:] = np.clip(edge - yy + .5, 0, 1); s.A[np.abs(edge - yy - 2) < 1.6] = np.array((40, 38, 38)) / 255
    for i, t in enumerate(("Local", "Seasonal", "Pizzeria")): s.use(f"VR{i}", (182, 26, 30)); s.H[:] = 1; s.M[:] = s.A * .05; s.paint(s.text("round", t, 156, 8, 200, 46), W_, .45)
    s.use("RAIL", (36, 36, 38)); xx = np.arange(s.w); s.H[:, (xx % 21) < 4] = 1; s.H[:10] = 1; s.H[-10:] = 1; s.H[:, :5] = 1; s.H[:, -5:] = 1
    s.use("LATT", (48, 50, 52)); yy, xx = np.mgrid[0:512, 0:512]; s.H[((xx + yy) % 64 < 10) | ((xx - yy) % 64 < 10)] = 1; [s.rect(*q, (40, 42, 44), 0, 1) for q in ((0, 0, 512, 14), (0, 498, 512, 14), (0, 0, 14, 512), (498, 0, 14, 512))]; s.A[:] *= (.9 + .2 * ((xx + yy) % 64 < 10))[..., None]
    s.use("SCREEN", (222, 52, 28)); s.M[:] = s.A * .10                                              # random right-angled steel grid, as in the court
    vs = sorted({12, 372} | {int(v) for v in g.integers(20, 364, 12)}); hs = sorted({10, 320, 630} | {int(v) for v in g.integers(20, 620, 22)})
    for x in vs: a = int(g.integers(0, 240)); b = 640 if x in (12, 372) else int(g.integers(a + 200, 840)); s.H[(0 if x in (12, 372) else a):b, x - 5:x + 5] = 1
    for y in hs: a, b = (0, len(vs) - 1) if y in (10, 320, 630) else sorted(g.choice(len(vs), 2, replace=False)); s.H[y - 4:y + 5, vs[a]:vs[b]] = 1
    gold, ivory = (226, 190, 110), (246, 240, 226)
    for i, mid in enumerate(("DRAFT CIDERS", "CAFÉ SALON", "ESPRESSO", "DESSERTS")): s.use(f"GL{i}", ivory); arc_text(s, "serif", "BOULANGERIE", 144, 214, 148, 31, ivory, .35, -math.pi / 2, .02, 1); s.paint(s.text("serif", mid, 24, 146, 240, 26), gold, .35, 1); arc_text(s, "serif", "PATISSERIE", 144, 88, 148, 31, ivory, .35, math.pi / 2, .05, 1)
    for i, t in enumerate(("BAKERY", "CAFÉ", "BRUNCH", "DINNER")): s.use(f"TR{i}", gold); s.paint(s.text("serif", t, 14, 28, 260, 72), gold, .35, 1)
    s.use("N33", (52, 52, 50)); s.paint(s.text("geo", "33", 10, 10, 236, 140), (52, 52, 50), 0, 1); s.use("N77", W_); s.paint(s.text("geo", "77", 10, 10, 236, 140), W_, .25, 1)
    for r, t, c, e, f in (("AVAD", "Ava Gene's", (232, 206, 140), .45, "script"), ("SSD", "SALT & STRAW", W_, .45, "serif"), ("N3339", "3339", (226, 58, 30), .75, "geo")): s.use(r, c); s.paint(s.text(f, t, 12, 14, s.w - 24, s.ht - 28), c, e, 1)
    for r, t in (("N3333", "3333"), ("N3325", "3325")): s.use(r, W_); s.paint(s.text("geo", t, 8, 8, 240, 80), W_, .4, 1)
    for i, (tone, L, wd, n) in enumerate((((74, 104, 48), 30, 11, 260), ((58, 86, 46), 22, 12, 330), ((112, 128, 58), 44, 6, 230), ((92, 118, 66), 26, 8, 300))):                   # four shrubs
        s.use(f"LEAF{i}", tone); c = 256
        for k in range(9): a = -math.pi / 2 + (k - 4) * .17; s.line(c, 512, c + 250 * math.cos(a), 512 + 330 * math.sin(a), 5, (84, 66, 46)); yy, xx = np.mgrid[0:512, 0:512] + .5; dx, dy = 250 * math.cos(a), 330 * math.sin(a); t = np.clip(((xx - c) * dx + (yy - 512) * dy) / (dx * dx + dy * dy), 0, 1); s.H[np.hypot(xx - c - t * dx, yy - 512 - t * dy) < 2.5] = 1
        for _ in range(n): r, a = math.sqrt(g.random()), g.uniform(0, 2 * math.pi); x, y = c + 208 * r * math.cos(a), 244 + 216 * r * math.sin(a) + 20; q = math.atan2(y - 420, x - c) + g.normal(0, .5); leaf_shape(s, x, y, L * g.uniform(.7, 1.2), wd * g.uniform(.8, 1.2), q, np.array(tone) * g.uniform(.65, 1.45))
        if i == 3: [s.ball(c + 200 * r * math.cos(a), 240 + 190 * r * math.sin(a), 9, 9, k, 0, .1, .6) for r, a, k in zip(np.sqrt(g.random(46)), g.uniform(0, 6.28, 46), [(206, 92, 116), (236, 190, 80)] * 23)]
    s.use("GRASS", (126, 134, 70)); [leaf_shape(s, 256 + g.normal(0, 90), 384 - (L := g.uniform(60, 150)), L, 3.5, -math.pi / 2 + g.normal(0, .22), np.array((126, 134, 70)) * g.uniform(.7, 1.3)) for _ in range(170)]
    s.use("FLOWER", (70, 98, 48)); [leaf_shape(s, g.uniform(40, 472), g.uniform(170, 372), 24, 10, g.uniform(0, 6.3), np.array((70, 98, 48)) * g.uniform(.6, 1.4)) for _ in range(300)]; fl = [(g.uniform(40, 472), g.uniform(60, 300), ((226, 170, 50), (214, 96, 60), (240, 226, 196), (180, 70, 110))[int(g.integers(4))]) for _ in range(90)]
    for x, y, c in fl: s.ball(x, y, 15, 14, c, 0, .08, .6); s.ball(x, y, 5, 5, (120, 76, 30), 0, 0, .7)
    s.use("IVY", (132, 140, 56)); [leaf_shape(s, g.uniform(20, 492), 384 * g.random() ** .8, 20, 10, g.uniform(.6, 2.5), np.array((150, 146, 54) if g.random() > .5 else (84, 112, 50)) * g.uniform(.7, 1.3)) for _ in range(430)]
    s.use("FABRIC", (244, 238, 228)); s.H[:] = 1; s.A[:, (np.arange(256) // 16) % 2 == 0] = np.array((196, 40, 38)) / 255; s.M[:] = s.A * .30
    return np.dstack([np.clip(s.a, .004, 1), np.clip(s.h, 0, 1)]), np.clip(s.e, 0, 1)


# ------------------------------------------------------------------------------------------------ interior sheet
def tex_interior():
    s = Sheet(IREG); met = np.zeros((N, N)); g = np.random.default_rng(3345); bands, rows = SHEETS["DS_Interior"]
    for k, (h, hm, wm, _) in bands.items():
        y0, y1 = rows[k]; fine, mid = noise(h, N, hm, wm, .3, 12, seed=21), noise(h, N, hm, wm, 1.3, .3, seed=22); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N)); em = .30
        if k == "FLOORW": pl = (y // 16).astype(int); gr = noise(h, N, hm * 9, wm, 1.0, .4, seed=23); t = g.random((8, 8))[pl % 8, ((x + pl * 611) // 256) % 8]; a = np.array([.62, .44, .29]) * (.72 + .30 * t + .34 * (gr - .5))[..., None]; a[(y % 16 < 1) | ((x + pl * 611) % 256 < 2)] *= .55; h_, r_ = gr, .42
        elif k == "FLOORC": a = (np.array([.60, .58, .55]) * (.86 + .34 * (mid - .5) + .14 * (fine - .5))[..., None]); h_, r_ = .2 * fine, .32
        elif k == "PLASTER": a = (one * (.90 + .06 * mid))[..., None] * np.array([1, .985, .96]); h_, r_, em = .2 * fine, .9, .36
        elif k == "WALNUT": gr = noise(h, N, hm * .5, wm * 9, 1.1, .4, seed=25); pn = x % 128; fr = (pn < 12) | (y < 10) | (y > h - 12); a = np.array([.86, .80, .74]) * (.62 + .62 * gr)[..., None]; a[fr] *= 1.12; a[(np.abs(pn - 12) < 1.5) | (np.abs(y - 10) < 1)] *= .5; h_, r_ = .3 * gr + .5 * fr, .40
        else: cw, ch = 32, 16; rw = y // ch; xs = (x + (rw % 2) * 16) % cw; j = np.minimum(np.minimum(xs, cw - xs), np.minimum(y % ch, ch - y % ch)) < 1.2; a = (one * (.93 + .06 * (mid - .5)))[..., None] * np.array([1, 1, .98]); a[j] = (.66, .65, .62); h_, r_, em = (~j) * .8, .18, .40
        s.a[y0:y1], s.e[y0:y1], s.h[y0:y1], s.r[y0:y1] = np.clip(a, .004, 1), np.clip(a, 0, 1) * em, h_, r_
    CR = ((214, 150, 78), (196, 126, 58), (230, 176, 104), (176, 104, 50))

    def croissant(x, y, r, c): [s.ball(x + r * .62 * q, y + r * .16 * abs(q) * 2, r * (.52 - .16 * abs(q)), r * (.44 - .12 * abs(q)), np.array(c) * (1 - .06 * (q % 1 > .4)), .62, .22, .45) for q in (-1, 1, -.5, .5, 0)]
    s.use("PASTRY", (252, 236, 206), .72); W, H = s.w, s.ht                                         # glass case: two lit shelves
    for r in range(2):
        b = 118 + 126 * r; s.rect(0, b - 118, W, 12, (255, 244, 220), 1.0); s.rect(0, b - 8, W, 10, (196, 200, 202), .5); x = 26
        while x < W - 30:
            kind = int(g.integers(5)); n = int(g.integers(4, 7)); s.rect(x - 16, b - 14, n * 42 + 2, 8, (246, 246, 244), .7)
            for i in range(n):
                xx = x + 42 * i
                if xx > W - 24: break
                if kind == 0: croissant(xx, b - 30, 22, CR[i % 2]); croissant(xx + 8, b - 54, 20, CR[2])
                elif kind == 1: s.ball(xx, b - 22, 19, 9, (206, 150, 84), .6, .1, .6); s.ball(xx, b - 29, 15, 8, ((196, 30, 50), (240, 190, 60), (90, 40, 90))[i % 3], .6, .5, .5)
                elif kind == 2: [s.ball(xx, b - 20 - 15 * q, 14, 6, ((232, 150, 170), (168, 206, 140), (240, 214, 140), (130, 84, 60))[(i + q) % 4], .65, .2, .65) for q in range(4)]
                elif kind == 3: s.rect(xx - 17, b - 46, 34, 32, (92, 52, 36), .5); s.rect(xx - 17, b - 36, 34, 6, (246, 232, 206), .6); s.rect(xx - 17, b - 50, 34, 5, (60, 30, 22), .5)
                else: s.ball(xx, b - 28, 19, 15, CR[3], .6, .3, .5); s.ball(xx, b - 41, 11, 9, (252, 246, 234), .7, .2, .7)
            s.rect(x, b - 8, 46, 9, (40, 36, 34), .2); x += n * 42 + 20
    s.use("BREAD", (150, 96, 58), .32); W, H = s.w, s.ht; s.A[:] *= (.8 + .4 * noise(H, W, 9, 3, 1.1, .4, seed=31))[..., None]; s.M[:] = s.A * .32
    for r in range(3):
        b = 80 + 84 * r; s.rect(0, b - 2, W, 10, (196, 138, 84), .5); s.rect(0, b - 80, W, 7, (255, 226, 170), .9); x = 20
        while x < W - 50:
            k = int(g.integers(3))
            if k == 0:
                for i in range(6): s.ball(x + 15 * i, b - 36, 8, 34, np.array(CR[i % 4]) * g.uniform(.85, 1.1), .5, .1, .45)
                s.rect(x - 10, b - 22, 98, 22, (146, 100, 56), .35); [s.rect(x - 10 + 8 * i, b - 22, 2, 22, (100, 66, 36), .25) for i in range(12)]; x += 116
            elif k == 1: [s.ball(x + 30 * i + 14, b - 20 - 2 * (i % 2), 27, 18, np.array((188, 122, 64)) * g.uniform(.8, 1.15), .5, .1, .4) for i in range(4)]; [s.line(x + 30 * i + 4, b - 26, x + 30 * i + 24, b - 20, 3, (244, 220, 180), .5) for i in range(4)]; x += 140
            else: s.ball(x + 36, b - 26, 38, 25, (166, 100, 52), .5, .1, .4); [s.line(x + 12 + 16 * i, b - 42, x + 20 + 16 * i, b - 14, 3, (240, 216, 178), .5) for i in range(4)]; x += 90
        for x in range(0, W, 256): s.rect(x, b - 80, 7, 82, (116, 72, 42), .3)
    s.use("CHALK", (196, 160, 112), .35); W, H = s.w, s.ht; n_ = noise(H, W, 2, 7, 1, .6, seed=41); s.A[:] *= (.8 + .4 * n_)[..., None]; s.M[:] = s.A * .4
    FL = (("SEA SALT", "CARAMEL RIBBONS"), ("HONEY", "LAVENDER"), ("STRAWBERRY", "BALSAMIC"), ("ALMOND BRITTLE", "SALTED GANACHE"), ("PEAR & BLUE", "CHEESE"), ("CHOCOLATE", "GOOEY BROWNIE"), ("COFFEE", "& BOURBON"), ("ARBEQUINA", "OLIVE OIL"))
    for i in range(4):
        x = 20 + 250 * i; s.rect(x, 20, 234, 284, (112, 70, 40), .3); s.rect(x + 9, 29, 216, 266, (30, 32, 32), .12); s.A[29:295, x + 9:x + 225] += .05 * noise(266, 216, 1, 1, 1.4, 1, seed=50 + i)[..., None]; s.paint(s.text("chalk", ("CLASSICS", "FLAVORS", "SEASONAL", "SUNDAES")[i], x + 40, 42, 154, 30), (240, 200, 120), .9); s.line(x + 40, 80, x + 194, 80, 2, W_, .6)
        for j in range(4): q = FL[(2 * i + j) % 8]; y = 92 + 50 * j; s.paint(s.text("chalk", q[0], x + 26, y, 182, 20), W_, .85); s.paint(s.text("chalk", q[1], x + 26, y + 23, 182, 14), ((238, 150, 160), (160, 210, 190))[j % 2], .75)
    s.use("TUBS", (206, 210, 212), .4); IC = ((250, 236, 206), (228, 172, 160), (150, 96, 62), (210, 190, 220), (186, 212, 160), (244, 206, 120), (120, 72, 52), (246, 240, 232), (206, 120, 130))
    for i in range(12):
        x = 8 + 85 * i; c = IC[i % 9]; s.rect(x, 8, 76, 112, (150, 154, 158), .3); s.rect(x + 5, 13, 66, 102, c, .62)
        for _ in range(16): s.ball(x + g.uniform(16, 60), g.uniform(26, 102), g.uniform(9, 17), g.uniform(7, 13), np.clip(np.array(c) * g.uniform(.86, 1.08), 0, 255), .62, .1, .7)
        s.rect(x + 20, 2, 38, 15, W_, .7)
    s.use("TERRAZZO", (74, 70, 68), .16); g2 = np.random.default_rng(6); pal = np.array(((226, 220, 210), (206, 196, 184), (150, 140, 132), (180, 120, 96), (40, 38, 38)))
    for _ in range(2600): s.ball(g2.uniform(0, 1024), g2.uniform(0, 192), g2.uniform(2, 6), g2.uniform(2, 5), pal[int(g2.integers(5))], .30, 0, .95)
    BOT = ((60, 90, 50), (120, 60, 30), (226, 190, 120), (150, 30, 30), (210, 220, 214), (60, 40, 30), (196, 130, 40))
    s.use("BAR", (104, 62, 38), .26); W, H = s.w, s.ht; s.A[:] *= (.75 + .5 * noise(H, W, 9, 3, 1.1, .4, seed=61))[..., None]; s.M[:] = s.A * .3
    for q in range(3):                                  # arched mirrors and glass shelves, warm light
        x0 = 24 + 340 * q; s.rect(x0, 14, 300, 292, (150, 92, 54), .35); s.rect(x0 + 12, 26, 276, 268, (226, 176, 108), .55); yy, xx = np.mgrid[0:H, 0:W] + .5; s.paint(np.exp(-((xx - x0 - 150) / 120) ** 2 - ((yy - 90) / 90) ** 2) * .55, (255, 232, 180), .95)
        for r in range(3):
            b = 110 + 88 * r; s.rect(x0 + 12, b, 276, 6, (236, 210, 160), .8); x = x0 + 20
            while x < x0 + 274:
                w, h = int(g.integers(11, 18)), int(g.integers(44, 70)); c = BOT[int(g.integers(7))]; s.rect(x, b - h * .68, w, h * .68, c, .5, .8); s.rect(x + w * .34, b - h, w * .32, h * .36, c, .5, .7); s.rect(x + 1, b - h * .46, w - 2, h * .24, (244, 236, 214), .55); s.rect(x + 2, b - h * .66, 2, h * .6, np.clip(np.array(c) * 1.8 + 40, 0, 255), .6); x += w + int(g.integers(3, 8))
    s.use("DINE", (206, 176, 128), .38); W, H = s.w, s.ht; s.rect(0, 190, W, 130, (112, 66, 42), .28); s.rect(0, 184, W, 8, (180, 130, 80), .4)
    for i in range(5): x = 16 + 202 * i; s.rect(x, 204, 186, 78, (132, 44, 38), .32); [s.line(x + 23 * k, 208, x + 23 * k, 278, 2, (84, 24, 22), .2) for k in range(1, 8)]; s.rect(x, 282, 186, 38, (74, 42, 28), .2); s.ball(x + 93, 262, 52, 8, (246, 242, 234), .5, .1, .9); [s.ball(x + 70 + 44 * k, 246, 5, 9, (190, 40, 44), .5, .4, .6) for k in range(2)]
    for i in range(7): x, w, h = 40 + 140 * i, int(g.integers(60, 96)), int(g.integers(56, 96)); y = 30 + int(g.integers(0, 30)); s.rect(x, y, w, h, (60, 40, 28), .2); s.rect(x + 6, y + 6, w - 12, h - 12, ((196, 186, 160), (120, 140, 120), (170, 110, 80))[i % 3], .4); s.ball(x + w / 2, y + h / 2, w * .22, h * .26, (90, 70, 56), .3, 0, .6)
    for i in range(6): s.ball(100 + 166 * i, 156, 17, 17, (255, 224, 160), 1.0, .2, .9)
    s.use("PIZZA", (236, 236, 230), .42); W, H = s.w, s.ht; yy, xx = np.mgrid[0:H, 0:W]; r = yy // 16; j = (np.minimum((xx + (r % 2) * 16) % 32, 32 - (xx + (r % 2) * 16) % 32) < 1.2) | (yy % 16 < 1.4); s.A[j] = (.62, .61, .58); s.M[:] = s.A * .42
    for q, (x, w) in enumerate(((20, 330), (380, 250), (660, 340))):
        for b in (132, 226): s.rect(x, b, w, 9, (128, 78, 46), .35)
        for i in range(w // 62): s.rect(x + 8 + 62 * i, 96, 52, 36, (176, 124, 70), .42); [s.rect(x + 8 + 62 * i + 7 * k, 96, 2, 36, (120, 80, 44), .3) for k in range(8)]; s.ball(x + 34 + 62 * i, 96, 24, 10, CR[i % 4], .5, .1, .5)
        for i in range(w // 26): s.rect(x + 6 + 26 * i, 226 - 44, 17, 44, BOT[(i * 3 + q) % 7], .4); s.rect(x + 8 + 26 * i, 226 - 30, 13, 16, W_, .5)
    s.rect(384, 14, 250, 70, (30, 30, 30), .1); s.paint(s.text("round", "PIZZERIA", 400, 24, 218, 50), (226, 60, 50), .95); s.rect(680, 12, 300, 76, (34, 34, 36), .08); [s.rect(696, 24 + 12 * i, int(g.integers(120, 190)), 4, (228, 224, 214), .6) for i in range(5)]; [s.rect(930, 24 + 12 * i, 30, 4, (228, 224, 214), .6) for i in range(5)]
    s.rect(380, 244, 250, 76, (150, 154, 156), .25); [(s.rect(394 + 116 * i, 254, 106, 56, (40, 36, 34), .1), s.rect(402 + 116 * i, 268, 90, 30, (255, 150, 60), .9)) for i in range(2)]; [s.ball(60 + 54 * i, 302, 25, 7, (232, 176, 90), .6, .1, .7) for i in range(5)]
    s.use("PINTS", (226, 230, 232), .4); s.rect(0, 0, 256, 42, W_, .8); s.paint(s.text("hum", "HAND PACKED PINTS", 14, 12, 228, 20), INK, .1); s.rect(14, 46, 228, 262, (206, 226, 236), .7)
    for r in range(5):
        for i in range(8): x, y = 20 + 27.5 * i, 56 + 50 * r; c = IC[(i + 2 * r) % 9]; s.rect(x, y, 23, 32, W_, .7); s.rect(x, y + 9, 23, 15, c, .65); s.rect(x - 1, y - 2, 25, 5, (196, 40, 38), .6)
        s.rect(14, 90 + 50 * r, 228, 4, (150, 160, 166), .5)
    s.rect(124, 46, 8, 262, (176, 180, 184), .4)
    s.use("LOBBY", (240, 222, 190), .70); W, H = s.w, s.ht; yy, xx = np.mgrid[0:H, 0:W] + .5; s.paint(np.clip((yy - 232) / 2, 0, 1), (150, 124, 98), .40); s.rect(0, 0, W, 30, (255, 246, 226), .95); [s.rect(40 + 90 * i, 34, 44, 8, (255, 252, 240), 1.0) for i in range(4)]; s.rect(20, 152, 150, 46, (52, 50, 50), .12); [s.rect(24 + 18 * i, 156, 15, 38, (72, 70, 70), .15) for i in range(8)]; s.rect(16, 144, 158, 9, (170, 112, 64), .5)
    s.paint(s.disc(236, 124, 42), (48, 46, 46), .1); s.paint(s.disc(236, 124, 37), (226, 222, 206), .7); s.ball(70, 122, 24, 20, (206, 110, 130), .5, .1, .6); s.rect(300, 70, 64, 162, (196, 92, 46), .55); frame_rect(s, 300, 70, 64, 162, 5, (90, 50, 30), .2)
    s.use("LACE", (226, 220, 204), .32); yy, xx = np.mgrid[0:s.ht, 0:s.w] + .5; s.A[:] *= (.74 + .22 * np.abs(np.sin(xx / 13)) + .08 * ((xx // 5 + yy // 5) % 2))[..., None]; s.M[:] = s.A * .34
    s.use("DONUT", (232, 240, 246), .55); s.rect(0, 0, 512, 56, (26, 52, 104), .45); s.paint(s.text("hum", "BLUE STAR DONUTS", 60, 14, 392, 30, .05), W_, 1.0)
    for r in range(4):
        y = 92 + 62 * r; s.rect(14, y + 22, 484, 7, (206, 176, 130), .6)
        for i in range(11): c = ((226, 130, 150), (120, 70, 44), (240, 214, 150), (150, 90, 160), (246, 240, 230), (206, 130, 60))[(i * 2 + r) % 6]; s.ball(36 + 44 * i, y + 8, 19, 15, (206, 150, 84), .6, .1, .6); s.ball(36 + 44 * i, y + 4, 17, 11, c, .62, .35, .7); s.ball(36 + 44 * i, y + 5, 5, 4, (90, 60, 40), .3, 0, .8)
    s.use("NAILS", (240, 226, 216), .52)
    for r in range(4):
        s.rect(20, 74 + 54 * r, 300, 6, (250, 250, 250), .7); [s.rect(26 + 15 * i, 52 + 54 * r, 9, 22, np.clip(np.array((226, 40, 90)) * .5 + g.uniform(0, 1, 3) * 150, 0, 255), .55) for i in range(19)]
    for i in range(2): s.rect(346 + 78 * i, 50, 64, 130, (110, 100, 96), .2); s.rect(352 + 78 * i, 56, 52, 118, (206, 220, 226), .65)
    s.rect(0, 272, 512, 48, (196, 176, 160), .35)
    for i, (wall, cur, lamp) in enumerate((((238, 206, 156), (246, 232, 206), 1.0), ((186, 190, 196), (222, 222, 220), .30), ((226, 190, 140), (190, 120, 84), .85), ((96, 104, 116), (176, 180, 184), .12))):                                 # flats: lit, curtained, warm, dark
        s.use(f"APT{i}", wall, .62 * lamp + .04); W, H = s.w, s.ht; yy, xx = np.mgrid[0:H, 0:W] + .5; s.rect(0, 244, W, 76, (110, 78, 54), .30 * lamp + .02); glow = np.exp(-((xx - 180) / 70) ** 2 - ((yy - 104) / 70) ** 2); s.paint(glow * .6 * lamp, (255, 226, 166), 1.0); s.rect(0, 0, W, 16, W_, .6 * lamp)
        s.rect(20, 190, 116, 62, (96, 104, 112), .25 * lamp); s.rect(28, 174, 100, 26, (120, 128, 136), .25 * lamp); s.rect(60, 84, 56, 44, (70, 92, 100), .3 * lamp); s.rect(176, 122, 6, 110, (60, 54, 50), .2); s.paint(fill((H, W), [[(160, 124), (198, 124), (190, 92), (168, 92)]]), (255, 232, 180), 1.0 * lamp)
        for a, b in ((0, 34), (W - 38, W)) if i != 1 else ((0, 120), (150, W)): k = (slice(0, H), slice(a, b)); f = .74 + .26 * np.abs(np.sin(np.arange(b - a) / 6.0)); s.A[k] = np.array(cur) / 255 * f[None, :, None]; s.M[k] = s.A[k] * (.45 * lamp + .03)
    return np.clip(s.a, .004, 1), normal_from(s.h, 1.4), np.dstack([np.ones((N, N)), s.r, met]), np.clip(s.e, 0, 1)


# ------------------------------------------------------------------------------------------------ brick, facade and ground sheets
def ramp(t, *cols):
    """Blend through sRGB byte colours with t in 0..1."""
    C = np.array(cols, float) / 255; t = np.clip(t, 0, 1) * (len(C) - 1); i = np.minimum(t.astype(int), len(C) - 2); f = (t - i)[..., None]; return C[i] * (1 - f) + C[i + 1] * f


BRICK_TONES = ((70, 38, 32), (96, 48, 38), (116, 58, 44), (134, 70, 52), (150, 86, 64))



BRICK_TONES = ((50, 47, 54), (66, 61, 66), (82, 75, 78), (98, 88, 87), (124, 104, 96))


def tex_brick():
    """48 courses of long, dark, iron-spotted custom brick with raked grey joints, as on Theory 33."""
    g = np.random.default_rng(2018); R, C = 48, 11; y, x = np.mgrid[0:N, 0:N] + .5; r = (y / N * R).astype(int); xs = (x / N * C + (r % 3) * .37) % C; c = xs.astype(int); fx, fy = xs - c, y / N * R - r
    e = np.minimum(np.minimum(fx, 1 - fx) * N / C, np.minimum(fy, 1 - fy) * N / R) - 3.2; j = np.clip(1 - e, 0, 1); r1, r2 = g.random((R, C))[r, c], g.random((R, C))[r, c]; fine, mid, drag = noise(N, N, 3.2, 3.2, .3, 30, seed=1), noise(N, N, 3.2, 3.2, 1.2, .3, seed=2), noise(N, N, 19, 3.2, .6, 6, seed=3)
    a = ramp(.06 + .74 * r1 ** 1.3 + .36 * (mid - .5), *BRICK_TONES) * (.84 + .20 * fine + .16 * drag)[..., None]; a[r2 > .93] *= np.array([1.16, 1.02, .94]); a[(fine > .80)] *= .62; a = a * (1 - j[..., None]) + np.array([.345, .325, .315]) * (.8 + .3 * fine)[..., None] * j[..., None]
    h = np.clip(e / 4, 0, 1) * (.70 + .16 * r2) + .18 * drag + .10 * fine; return a, h, .58 + .30 * j + .10 * (fine - .5), np.zeros((N, N))


def facade_band(k, h, hm, wm):
    """albedo, height, roughness, metal for one band of the facade sheet."""
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 100 + 17 * s + len(k) * 7 + ord(k[0])); fine, mid = n(.3, 20, s=1), n(1.2, .4, s=2); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N)); tri = lambda a, t=(1, 1, 1): a[..., None] * np.array(t, float)
    if k == "STUCCO": a = one * (.94 + .06 * (mid - .3) + .10 * (fine - .5)) * (1 - .06 * np.clip((n(1.4, .2, 3, 5) - .55) * 4, 0, 1)); return tri(a), .6 * fine + .3 * mid, .90 * one, 0
    if k == "CONCRETE":                                 # formwork panels 2.4 x 1.2 m, four tie holes each, bug holes and pour stains
        pw, ph = N / 6, h / 3; u, v = x % pw, y % ph; jt = np.clip(1.6 - np.minimum(np.minimum(u, pw - u), np.minimum(v, ph - v)), 0, 1); px = pw / 2.4; tie = np.minimum.reduce([np.hypot(u - a * px, v - b * ph) for a in (.6, 1.8) for b in (.25, .75)]); hole = np.clip(4.2 - tie, 0, 1); rim = np.clip(1.5 - np.abs(tie - 6), 0, 1); bug = n(0, 14, 60, 6) > .93
        tone = np.random.default_rng(4).random((3, 6))[(y // ph).astype(int) % 3, (x // pw).astype(int) % 6]; st = np.clip((noise(h, N, hm * .25, wm * 2, 1.2, .3, seed=9) - .55) * 3, 0, 1); a = (.60 + .07 * (tone - .5) + .20 * (mid - .5) + .10 * (fine - .5) - .07 * st) * (1 - .30 * jt) * (1 - .62 * hole) * (1 + .08 * rim) * np.where(bug, .86, 1); return tri(a, (1, .985, .955)), .3 * fine + .3 * mid - .8 * jt - 1.0 * hole, .82 - .08 * mid, 0
    if k == "LAP": p = (y / h * 8) % 1; a = (.80 + .20 * p) * (.94 + .12 * (mid - .5) + .05 * (fine - .5)); a = np.where(p < .09, a * .42, a); return tri(a), 1 - p, .58 * one, 0
    if k == "TILE":                                     # hand-glazed 10 x 20 cm tile, moss green to umber, running bond
        g = np.random.default_rng(12); cw, ch = N / 40, h / 8; r = (y // ch).astype(int); xs = (x + (r % 2) * cw / 2) % N; c = (xs // cw).astype(int); u, v = xs % cw, y % ch; j = np.clip(2.2 - np.minimum(np.minimum(u, cw - u), np.minimum(v, ch - v)), 0, 1); t = g.random((8, 41))[r % 8, c]; a = ramp(.05 + .85 * t + .5 * (mid - .5), (92, 82, 58), (118, 116, 78), (136, 134, 92), (150, 128, 90), (112, 80, 58)) * (.86 + .28 * fine)[..., None]; return a * (1 - j[..., None]) + np.array((.33, .31, .26)) * j[..., None], .8 * (1 - j) + .15 * mid, np.where(j > .5, .8, .16 + .1 * fine), 0
    if k == "LOUVER": p = (y / h * 42) % 1; a = (.34 + .66 * np.clip(p * 1.5, 0, 1)) * (.95 + .08 * (mid - .5)); return tri(a), p, .42 * one, .55
    if k == "CORR": p = (x % 32) / 32; rib = np.clip(np.sin(2 * math.pi * p) * 2, -1, 1) * .5 + .5; a = (.70 + .30 * rib) * (.94 + .1 * (mid - .5)); return tri(a), rib, .48 * one, .45
    if k == "WOOD": gr = noise(h, N, hm * 9, wm * .7, 1.0, .5, seed=61); pl = y % 21 < 1.5; a = (.68 + .55 * gr) * np.where(pl, .55, 1) * (.92 + .16 * np.random.default_rng(3).random(8)[np.minimum(y // 21, 7)]); return tri(a, (1, .97, .92)), gr * .5 - pl, .55 * one, 0
    if k == "METAL": return tri(one * (.90 + .12 * mid)), .5 * one, .30 + .18 * mid, .75
    if k == "STEEL": return tri(one * (.90 + .14 * (mid - .3))), .5 + .1 * fine, .46 + .16 * mid, .35
    return tri(.92 + .08 * mid + .04 * (fine - .5)), .5 + .1 * fine, .48 + .12 * mid, 0                # PAINT


def ground_band(k, h, hm, wm):
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 300 + 13 * s + ord(k[0]) + len(k)); fine, mid = n(.25, 30, s=1), n(1.3, .3, s=2); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N)); g = np.random.default_rng(8); tri = lambda a, t=(1, 1, 1): a[..., None] * np.array(t, float)
    if k == "MEMB": d = np.clip((n(1.3, .15, 4, 3) - .55) * 3, 0, 1); lap = np.clip(1 - np.abs(x % 256 - 128) / 2.5, 0, 1); a = .86 - .09 * d * (.6 + .6 * fine) - .10 * lap + .05 * (fine - .5); return tri(a, (.99, 1, .99)), .2 * fine + .5 * lap - .2 * d, .62 + .25 * d, 0
    if k == "SHINGLE": ch = h / 24; r = (y // ch).astype(int); cw = N / 64; c = ((x + (r % 2) * cw / 2) // cw).astype(int) % 64; t = g.random((24, 64))[r % 24, c]; v = (y % ch) / ch; e = ((x + (r % 2) * cw / 2) % cw < 1.5) | (v > .90); a = (.30 + .12 * t + .22 * (fine - .5) + .10 * (mid - .5)) * np.where(e, .6, 1); return tri(a, (1, 1, 1.01)), .6 * fine + .6 * v - .6 * e, .95 * one, 0
    if k == "PAVER": cw, ch = N / 32, h / 12; r = (y // ch).astype(int); xs = (x + (r % 2) * cw / 2) % N; c = (xs // cw).astype(int); u, v = xs % cw, y % ch; j = np.clip(2.6 - np.minimum(np.minimum(u, cw - u), np.minimum(v, ch - v)), 0, 1); t = g.random((12, 32))[r % 12, c % 32]; a = (.50 + .12 * t + .12 * (mid - .5) + .14 * (fine - .5)) * (1 - .55 * j); return tri(a, (1, .985, .96)), .8 * (1 - j) + .2 * fine, .9 * one, 0
    if k == "FLAG": q = np.maximum(np.clip(1 - (np.minimum(x % 192.0, 192 - x % 192.0) - 1.5) / 2, 0, 1) * (x < 2040), np.clip(1 - (np.minimum(y % (h / 2), h / 2 - y % (h / 2)) - 1.5) / 1.5, 0, 1)); a = np.where(n(0, 6, 13, 3) > .96, .84, 1) * (.64 + .10 * (mid - .5) + .14 * (fine - .5)) * (1 - .42 * q); return tri(a, (1, .985, .95)), .4 * fine + .3 * mid - .9 * q, .90 - .06 * mid, 0
    if k == "SEDUM": t = .5 * n(.5, 3, 30, 4) + .5 * mid; return ramp((t - .25) * 2, (70, 84, 40), (104, 118, 56), (140, 142, 74), (150, 104, 74)) * (.7 + .6 * fine)[..., None], fine, .95 * one, 0
    return ramp(.2 + .8 * (fine - .1), (48, 36, 28), (78, 60, 46), (116, 94, 74)), fine, .96 * one, 0       # SOIL


def sheet(mat, fn, ks):
    al, nr, om = np.zeros((N, N, 3)), np.zeros((N, N, 3)), np.ones((N, N, 3)); bands, rows = SHEETS[mat]
    for k, (h, hm, wm, _) in bands.items():
        r = slice(*rows[k]); t = fn(k, h, hm, wm); ht = np.broadcast_to(t[1], (h, N)).astype(float); al[r] = np.clip(t[0], .004, 1); nr[r] = normal_from(ht, ks.get(k, 1.6)); om[r, :, 0] = np.clip(.72 + .5 * blur(ht, 2), .6, 1); om[r, :, 1] = np.clip(t[2], .05, 1); om[r, :, 2] = t[3]
    return al, nr, om


def textures():
    """Material -> (albedo, normal, ORM[, emission]); the cutouts are (RGBA albedo, emission). Every sheet is 2048 x 2048."""
    a, h, r, m = tex_brick(); brick = (np.clip(a, .004, 1), normal_from(h, 2.8), np.dstack([np.clip(.68 + .42 * blur(h, 2), .6, 1), np.clip(r, .05, 1), m]))
    return {"DS_Brick": brick, "DS_Facade": sheet("DS_Facade", facade_band, {"PAINT": .4, "STEEL": .5, "METAL": .4, "LOUVER": 2.6, "CORR": 2.4, "LAP": 2.0}), "DS_RoofGround": sheet("DS_RoofGround", ground_band, {"SHINGLE": 2.2}), "DS_Interior": tex_interior(), "DS_Signage": tex_signage(), "DS_DecalCutouts": tex_cutouts()}


# ------------------------------------------------------------------------------------------------ Blender: materials, objects, export
def load_img(tmp, name, a, data):
    """Write the PNG to disk, load it, reload it from disk, then pack: generated buffers can embed black in 5.3."""
    p = tmp / f"{name}.png"; write_png(p, a); im = bpy.data.images.load(str(p)); im.name = name; im.colorspace_settings.name = "Non-Color" if data else "sRGB"; im.reload(); im.pack(); return im


GLASS = {"DS_GlassClear": ((.050, .060, .062), .22, .05), "DS_GlassTint": ((.030, .038, .046), .48, .06)}
CUTOUT, CUTOFF = "DS_DecalCutouts", .45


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
        if emi is not None: L(node(load_img(tmp, name + "_emission", emi, False)).outputs["Color"], bs.inputs["Emission Color"]); bs.inputs["Emission Strength"].default_value = {"DS_Signage": 1.7, "DS_Interior": 1.1}.get(name, 1.3)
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
    root = bpy.data.objects.new("DivSaltStraw_Markers", None); sc.objects.link(root)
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
OBJECTS = ("DivStraw_Theory33", "DivStraw_3339", "DivStraw_3377", "DivStraw_Signage", "DivStraw_Interior", "DivStraw_Site")
KINDS = {"BOX_": 60, "FLOOR_": 40, "PROP_": 30, "POLE_": 8}                                        # least number of each marker kind
# What to cut out of the old city shell: each rectangle holds one old building and nothing of its neighbours. (x, z, width, depth)
SHELL_CUTS = {"1S1E01CD-24000-B2": (-698.85, 616.0, 27.35, 24.2), "1S1E01CD-24100-B2": (-667.5, 616.0, 33.7, 24.5), "1S1E01DC-25700-B1": (-606.4, 609.2, 32.1, 31.2)}


def check_geometry():
    """Everything that can be proved without Blender. Returns the triangle count."""
    tris, stats, mats = 0, {}, {}; lo, hi = np.full(3, 1e9), np.full(3, -1e9)
    for m, regs in (("DS_Interior", IREG), ("DS_Signage", SREG), ("DS_DecalCutouts", CREG)):         # pictures must not overlap each other
        seen = np.zeros((N // 16, N // 16), int)
        for n, (x, y, w, h) in regs.items(): assert not any(q % 16 for q in (x, y, w, h)) and x + w <= N and y + h <= (SW_Y if m == "DS_Signage" else N) and (m != "DS_Interior" or y >= 512), n; seen[y // 16:(y + h) // 16, x // 16:(x + w) // 16] += 1
        assert seen.max() == 1, f"{m} pictures overlap"
    for (o, m), b in BUCKETS.items():
        v = np.array(b.v); assert np.isfinite(v).all() and np.isfinite(np.array(b.uv)).all(), (o, m); assert len(b.v) == len(b.uv) == len(b.c) and len(b.f) == len(b.s), (o, m)
        t = sum(len(f) - 2 for f in b.f); tris += t; stats[o] = stats.get(o, 0) + t; mats[m] = mats.get(m, 0) + t; lo, hi = np.minimum(lo, v.min(0)), np.maximum(hi, v.max(0)); assert min(np.linalg.norm(normal([v[i] for i in f])) for f in b.f) > 1e-7, (o, m, "degenerate face")
        if m != "DS_Brick": vv = np.array(b.uv)[:, 1]; assert vv.min() >= 0 and vv.max() <= 1, (o, m, "v leaves the sheet")
    print(f"grade {DEM_MIN:.2f}, foundations to {Y_SKIRT:.2f}; floors {FA:.2f} / {FB:.2f} / {FC:.2f}; tops {A_TOP:.2f} / {B_TOP:.2f} / {C_PEAK:.2f}"); print("triangles", stats, "total", tris); print("by material", mats)
    kinds = {k: sum(m[0].startswith(k) for m in MARK) for k in KINDS}; print("markers", len(MARK), kinds); print("bounds", lo.round(3), hi.round(3)); print("suggested shell_cut", SHELL_CUTS)
    assert set(stats) == set(OBJECTS) and set(mats) == set(MATS), (stats, mats); check_bounds(lo, hi); assert MIN_TRIS <= tris <= MAX_TRIS, f"{tris} triangles"; assert sum(kinds.values()) == len(MARK) and all(kinds[k] >= v for k, v in KINDS.items()); check_markers(); check_shell_cuts(); return tris


def check_bounds(lo, hi):
    """Walls stay on the surveys; only the deck, overhangs, awnings and sidewalk furniture may reach past them."""
    for got, a, b, what in ((lo[0], AX0 - .40, AX0 - .0, "west"), (hi[0], CX1, CX1 + .45, "east"), (lo[2], CZ0 - .15, CZ0, "north"), (hi[2], CZ1 + 2.0, CURB_C - .5, "south"), (lo[1], Y_SKIRT - .01, Y_SKIRT + .01, "foundation"), (hi[1], B_TOP, B_TOP + 1.2, "top")): assert a - .01 <= got <= b + .01, f"{what}: {got:.3f} outside {a:.3f} .. {b:.3f}"
    for R in (RING_A, RING_B, RING_C): assert dem_min(R) - Y_SKIRT >= 1.15, "foundation too shallow"
    for x0, x1, f in ((AX0, AX1, FA), (GW[0], GE[1], FB), (CX0, CX1, FC)): assert max(dem(x, z) for x in np.arange(x0, x1, 1.0) for z in np.arange(DEPTH_Z, 639.5, 1.0)) < f - .01, "terrain breaks through a shop floor"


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
    for name, x, z0, f, z1 in DOORS:                    # a walker 1.7 m tall going north from the Division sidewalk
        last = walk(x, z0 + .05)
        for z in np.linspace(z0 - .02, z1, 60):
            y = ground(x, z, f); assert y > -1e8, f"{name}: no floor at z {z:.2f}"; assert abs(y - last) < .09, f"{name}: step of {y - last:.3f} m at z {z:.2f}"; last = y; b = hits(x, y, z, .25, ("BOX_", "PROP_")); assert not b, f"{b} blocks {name} at z {z:.2f}"
        assert abs(last - f) < .03, f"{name}: ends {last - f:+.3f} m off the floor"
    for a, b, z in ((AX0 + .3, BX1 + 3.0, 641.9), (CX0, CX1 - .3, 642.0)):                            # the public walk stays open from end to end
        for x in np.arange(a, b, .2): h = hits(x, walk(x, z), z, .28, ("BOX_", "PROP_", "POLE_")); assert not h, f"{h} blocks the sidewalk at x {x:.1f}"
    print(f"{len(DOORS)} entrances walked, sidewalk clear")


def check_shell_cuts():
    """Each suggested rectangle covers its own survey footprint and keeps clear of every other surveyed building."""
    for (i, (x, z, w, d)), R in zip(SHELL_CUTS.items(), (RING_A, RING_B, RING_C)):
        assert all(x < a < x + w and z < b < z + d for a, b in R), i
        for o, ring in OTHERS: assert not any(x < a + (c - a) * t < x + w and z < b + (e - b) * t < z + d for (a, b), (c, e) in zip(ring, ring[1:]) for t in np.linspace(0, 1, 41)), f"shell_cut {i} reaches {o}"


def verify_glb(path):
    data = path.read_bytes(); n = struct.unpack_from("<I", data, 12)[0]; g = json.loads(data[20:20 + n]); blob = data[28 + n:]; tris, lo, hi = 0, np.full(3, 1e9), np.full(3, -1e9); names = {q["name"]: q for q in g["nodes"]}
    for q in (*OBJECTS, "DivSaltStraw_Markers"): assert q in names, f"missing node {q}"
    for q in OBJECTS: assert not any(k in names[q] for k in ("translation", "rotation", "scale", "matrix")), f"{q} is not at the origin"
    kids = [g["nodes"][i]["name"] for i in names["DivSaltStraw_Markers"]["children"]]; assert len(kids) == len(MARK) and all(sum(k.startswith(p) for k in kids) >= v for p, v in KINDS.items())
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
    for k in ("DS_Interior", "DS_Signage", CUTOUT): assert "emissiveTexture" in mats[k], k
    alpha = g["textures"][mats[CUTOUT]["pbrMetallicRoughness"]["baseColorTexture"]["index"]]["source"]; assert len(g["images"]) == 19, len(g["images"]); tmp = Path(tempfile.mkdtemp(prefix="divstraw_verify_"))
    try:
        for i, im in enumerate(g["images"]):
            bv = g["bufferViews"][im["bufferView"]]; raw = blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]; assert raw[:8] == b"\x89PNG\r\n\x1a\n", im.get("name"); assert i != alpha or raw[25] == 6, "the cutout sheet lost its alpha"
            p = tmp / f"{i}.png"; p.write_bytes(raw); q = bpy.data.images.load(str(p)); q.colorspace_settings.name = "Non-Color"; a = np.empty(len(q.pixels), np.float32); q.pixels.foreach_get(a); a = a.reshape(-1, q.channels)[:, :3]
            print(f"  PNG {im.get('name', i):<28} {q.size[0]}x{q.size[1]}  max {a.max() * 255:.0f}  mean {a.mean() * 255:.0f}  {len(raw) / 1e6:.2f} MB"); assert tuple(q.size) == (N, N) and a.max() > .5 and a.std() > .005, f"{im.get('name')} is black, flat or the wrong size"; bpy.data.images.remove(q)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    print(f"RESULT {path.name}: {tris} tris, {len(mats)} materials, {len(g['images'])} PNGs, {len(kids)} markers, {len(data) / 1e6:.1f} MB, bounds {lo.round(2)} .. {hi.round(2)}")


# ------------------------------------------------------------------------------------------------ inspection sheet
VIEWS = [("division_3339_front", (-649.0, FB + 3.4, 668.0), (-650.5, FB + 6.2, 640.0), 27, 1.0), ("cicoria_ava_genes", (-604.0, FC + 1.9, 660.0), (-591.0, FC + 2.9, 640.0), 26, 1.0),      # name, eye, target, lens, daylight
         ("rear_roofs", (-617.0, FB + 30.0, 588.0), (-645.0, FB + 5.0, 627.0), 27, 1.0), ("dusk_salt_straw", (-634.5, FB + 1.7, 650.5), (-645.5, FB + 2.9, 638.0), 22, .10)]


def studio_ground():
    """Street, sidewalks and yards for the render only: quads draped on the DEM, with the kerbs where the game has them."""
    out = []; cut = lambda a, b, n: np.linspace(a, b, n + 1)
    for name, xs, zs, lift in (("Street", cut(-740, -545, 48), cut(CURB_B, 672, 8), .05), ("Sidewalk", cut(-715, -612, 26), cut(639.8, CURB_B, 2), WALK - .01), ("Sidewalk", cut(-612, CX1 + 3, 10), cut(639.8, CURB_C, 3), WALK - .01), ("Yard", cut(-740, -545, 48), cut(590, 639.8, 14), 0)):
        out += [(name, [(x, dem(x, z) + lift, z) for x, z in ((a, d), (b, d), (b, c), (a, c))]) for a, b in zip(xs, xs[1:]) for c, d in zip(zs, zs[1:])]
    for xs, z in ((cut(-715, -612, 26), CURB_B), (cut(-612, CX1 + 3, 10), CURB_C)): out += [("Sidewalk", [(a, dem(a, z), z), (b, dem(b, z), z), (b, walk(b, z) - .01, z), (a, walk(a, z) - .01, z)]) for a, b in zip(xs, xs[1:])]     # kerb faces
    return out


def render_sheet(out):
    """Re-import the exported file into an empty scene and render what the game will get."""
    bpy.ops.wm.read_factory_settings(use_empty=True); bpy.ops.import_scene.gltf(filepath=str(OUT)); out.mkdir(parents=True, exist_ok=True); sc = bpy.context.scene; B = lambda p: Vector((p[0], -p[2], p[1]))
    for name, c in (("Street", (.065, .065, .07, 1)), ("Sidewalk", (.34, .33, .31, 1)), ("Yard", (.10, .13, .06, 1))):
        Q = [q for n, q in studio_ground() if n == name]; me = bpy.data.meshes.new(name); me.from_pydata([B(p) for q in Q for p in q], [], [tuple(range(4 * i, 4 * i + 4)) for i in range(len(Q))]); m = bpy.data.materials.new(name); m.use_nodes = True
        m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = c; m.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = .9; me.materials.append(m); sc.collection.objects.link(bpy.data.objects.new(name, me))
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
        for name, t in textures().items():
            for k, a in zip(("albedo", "emission") if name == CUTOUT else ("albedo", "normal", "orm", "emission"), t):
                assert a.shape[:2] == (N, N) and a.shape[2] == (4 if name == CUTOUT and k == "albedo" else 3) and np.isfinite(a).all() and a[..., :3].max() > .5 and a.std() > .005, (name, k, a.max()); print(f"  {name}_{k:<9} {a.shape[1]}x{a.shape[0]}x{a.shape[2]}  max {a.max():.2f} mean {a.mean():.2f}")
                if keep: write_png(keep / f"{name}_{k}.png", a)
        print("DRY RUN OK: nothing exported"); return
    if bpy is None: sys.exit("run this inside Blender, or pass --dry-run")
    bpy.ops.wm.read_factory_settings(use_empty=True); build(); tmp = Path(tempfile.mkdtemp(prefix="divstraw_tex_"))
    try:
        to_objects(make_materials(tmp, textures())); OUT.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", export_yup=True, export_apply=False, export_image_format="AUTO", export_tangents=True, export_vertex_color="ACTIVE", export_all_vertex_colors=False, export_animations=False, export_cameras=False, export_lights=False)
        patch_glb(OUT); verify_glb(OUT)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    if RENDER: render_sheet(RENDER)


if __name__ == "__main__":
    main()
