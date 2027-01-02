#!/usr/bin/env python3
"""
V16  SE BELMONT 33RD-34TH ROW HERO  (3300-3356 SE Belmont St, south side, and 3339-3357 on the north side east of H Mart)
--------------------------------------------------------------------------------------------------------------------------
Blender --background --python scripts/build_v16_hero_belmont_33rd_row.py [-- --render /tmp/v16_hero_belmont_33rd_row_sheet] [--out x.glb]
python3 scripts/build_v16_hero_belmont_33rd_row.py --dry-run [--textures DIR]     geometry, budget, bounds, texture checks; no Blender

Sources (looked at, not invented):
  data/buildings.geojson            seven surveyed footprints, projected with the repo's LocalProjection constants
  data/pbot_curbs, pbot_corners     kerb at z -640.1 and back of walk at z -637.5 on the south side, kerb at z -653.1 on the north
  godot_sim/data/sim_runtime.json   the DEM every foundation, apron and prop stands on
  portland_v15_businesses.json      OSM tenants and where each one sits along the row
  PortlandMaps Summer 2024 ortho    roof colours, party walls, both bay windows of 3300, monitors, light wells, sidewalk patio roof
  bldg_1S1E01AB-22900-B1.jpg        3300-3308: white lap siding, bracketed cornice, olive shopfronts, red doors, MIX, Nate's cookies
  bldg_1S1E01AB-22700-B3.jpg        3312: one storey of white shingles painted with flowers, brick base, timber patio with rusty roof
  bldg_1S1E01AB-22600-B1.jpg        3320: red brick with cream quoins and dentils, navy sliding fronts, PATIO neon, lime chairs
  bldg_1S1E01AB-22500-B1/B2/B3.jpg  3326: tan brick, stepped parapet, roof sign on a steel frame, sage and fir fronts, lace curtains
  bldg_1S1E01AB-22400-B2.jpg        3336: charcoal brick base, brown steel bays, moon-gate doors, taupe siding above, iron side gate
  bldg_1S1E01AB-22200-B2.jpg        3356 from SE 34th: red painted brick, cream bay and sashes, goosenecks, picnic tables
  bldg_1S1E01AB-23000-B1.jpg        3341-3357: tan brick, green window awnings, black and blue shop awnings, MEEK BLDG. 3347
  belmontsinn.com, wweek.com        the Belmont Inn back bar, pinball and logo; Aalto's slatted patio with concrete drums
  barloonpdx.com                    Bar Loon's red-stained back bar, marble top and dried flowers

Where the brief and the evidence disagree, the evidence wins:
  * 3312 is a one-storey shingled taqueria, not a second two-storey brick front; 3326 is one storey too.
  * The survey puts the fronts of 3300-3330 on the sidewalk, 1.5 m past PBOT's back of walk. Ortho and photographs agree with PBOT, so
    those walls stand at z -637.55, inside their survey rings; the 3308/3312 party wall is moved 2.6 m east to where the roofs meet.
  * The gap the survey leaves between 3336 and 3356 holds a real building (Bangkok Belly 3342, Sugar Hill 3348). It is built here.
  * 3244 (Foxtrot) is across SE 33rd Ave and not contiguous; it is not part of this block.
Interpretation, because no picture shows them: the street front of 3342-3348, the Belmont front of 3352-3356, the far west and far east
bays of 3339-3357, all rear walls, most interior positions, and the AALTO and BELMONT INN facade signs. The 3312 patio really stands in
the parking lane; here it is narrowed and stands on the kerb side of the walk so that nothing touches the asphalt.
Street trees, utility poles and the TriMet shelter are placed by the game already and are not modelled here.

Geometry is authored in Godot world metres (x east, y up, z south) and exported 1:1, so the GLB mounts at Vector3.ZERO.
Collider volumes travel as empties under Belmont33Row_Markers (BOX_, FLOOR_, PROP_ centred; POLE_ at the foot; scale = size).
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
    if _py and "BELMONT33_REEXEC" not in os.environ:
        os.execve(str(_py[-1]), [str(_py[-1]), *sys.argv], {**os.environ, "BELMONT33_REEXEC": "1"})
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
OUT = arg("--out", ROOT / "godot_sim" / "assets_v4" / "v16_hero_belmont_33rd_row.glb").resolve()
RENDER = arg("--render")
LAT0, LON0 = 45.510639853548, -122.62234398286          # geo_utils.LocalProjection origin
MIN_TRIS, MAX_TRIS = 14500, 17500
N = 2048                                                # every texture is N x N
RNG = random.Random(3320)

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


_r = math.radians(LAT0)
K_LAT = 111132.92 - 559.82 * math.cos(2 * _r) + 1.175 * math.cos(4 * _r)
K_LON = 111412.84 * math.cos(_r) - 93.5 * math.cos(3 * _r)
project = lambda ring: [((c[0] - LON0) * K_LON, -(c[1] - LAT0) * K_LAT) for c in ring]                                        # geo_utils.LocalProjection
SURVEY = {"1S1E01AB-22900-B1": (-664.7, -652.8, -639.0, -622.4), "1S1E01AB-22700-B3": (-653.4, -642.3, -638.9, -620.4),       # surveyed x0, x1, z0, z1
          "1S1E01AB-22600-B1": (-642.6, -630.6, -638.9, -620.9), "1S1E01AB-22500-B2": (-629.2, -613.8, -639.3, -623.8),
          "1S1E01AB-22400-B2": (-613.8, -604.6, -636.5, -608.1), "1S1E01AB-22200-B2": (-588.1, -573.7, -637.0, -615.5),
          "1S1E01AB-23000-B1": (-604.4, -573.7, -676.5, -656.2)}
RINGS, OTHERS = {}, []                                  # our survey rings; neighbours within reach, for the shell_cut check
for _f in json.loads((ROOT / "data/buildings.geojson").read_text())["features"]:
    for _p in ([_f["geometry"]["coordinates"]] if _f["geometry"]["type"] == "Polygon" else _f["geometry"]["coordinates"]):
        _q = project(_p[0]); _id = _f["properties"]["BLDG_ID"]
        if _id in SURVEY: RINGS[_id] = _q
        elif -720 < _q[0][0] < -520 and -730 < _q[0][1] < -570: OTHERS.append((_id, _q))
for _id, _w in SURVEY.items():
    _q = RINGS[_id]; _g = (min(p[0] for p in _q), max(p[0] for p in _q), min(p[1] for p in _q), max(p[1] for p in _q))
    assert all(abs(a - b) < .15 for a, b in zip(_g, _w)), (_id, "the survey polygon changed", _g)

WALK = .26                                              # pbot_sidewalks_v4 lies this far above the DEM
walk = lambda x, z: dem(x, z) + WALK
KERB_S, KERB_N, KERB_E = -640.10, -653.10, -569.65      # PBOT kerb lines: Belmont south side, Belmont north side, SE 34th west side
ZF = -637.55                                            # fronts of 3300-3330 (see the note on the survey above)
# x0, x1, north z, south z of each building as built
B3300, B3312, B3320 = (-664.62, -650.20, ZF, -622.48), (-650.20, -641.60, ZF, -620.42), (-641.60, -629.60, ZF, -620.92)
B3326, B3336, B3342 = (-629.60, -613.80, ZF, -623.92), (-611.55, -604.05, -636.35, -608.18), (-604.05, -590.90, -636.90, -617.00)
B3356, B3357 = (-588.05, -573.78, -636.92, -615.52), (-603.88, -573.92, -673.42, -656.30)
ALL_B = (B3300, B3312, B3320, B3326, B3336, B3342, B3356, B3357)


def dem_range(B):
    g = [dem(x, z) for x in np.linspace(B[0], B[1], 15) for z in np.linspace(B[2], B[3], 15)]; return min(g), max(g)


DEM_MIN = min(dem_range(B)[0] for B in ALL_B); Y_SKIRT = DEM_MIN - 1.25
F00, F12, F20, F26, F36, F42, F56, F57 = 46.98, 47.02, 47.08, 47.10, 47.14, 47.16, 47.12, 47.36                                # shop floors, just above the walk outside


def srgb(r, g, b, k=1.0):
    f = lambda c: ((c / 255.0) / 12.92 if c <= 10.31 else ((c / 255.0 + 0.055) / 1.055) ** 2.4) * k
    return (f(r), f(g), f(b), 1.0)


WHITE = (1.0, 1.0, 1.0, 1.0)
BLACK, STEEL, GREYST, GALV, OFFWHITE = srgb(28, 29, 32), srgb(50, 52, 56), srgb(98, 102, 104), srgb(176, 180, 184), srgb(236, 232, 224)
SIDEW, TRIMG, OLIVE, OLIVL, REDDOOR, MAROON = srgb(226, 220, 216), srgb(66, 64, 64), srgb(142, 120, 78), srgb(176, 154, 108), srgb(122, 20, 30), srgb(92, 26, 34)      # 3300
TEAL, SHAKE, TIMBER = srgb(24, 104, 116), srgb(232, 230, 228), srgb(222, 222, 222)                                            # 3312
NAVY, LIME = srgb(44, 50, 64), srgb(190, 206, 40)                                                   # 3320
SAGE, FIR = srgb(138, 138, 120), srgb(150, 72, 40)                                                 # 3326
CHARB, BRONZE, TAUPE, TAUPEW = srgb(86, 82, 94), srgb(50, 40, 38), srgb(138, 130, 120), srgb(54, 50, 52)                      # 3336
REDB, REDT, CREAM = srgb(142, 46, 42), srgb(120, 42, 38), srgb(226, 216, 190)                                                 # 3356
AWNG, AWNB, AWNK = srgb(66, 104, 96), srgb(44, 58, 100), srgb(54, 56, 62)                                                     # 3357
AWND = srgb(20, 78, 60)
WAL, OAK, BRASS, TERRA, CHROME, RED, AMBER = srgb(122, 78, 50), srgb(190, 134, 78), srgb(206, 164, 84), srgb(178, 96, 62), srgb(222, 226, 230), srgb(186, 32, 34), srgb(214, 140, 52)
WEATH, FELT, GREEN = srgb(150, 132, 112), srgb(24, 110, 74), srgb(52, 92, 60)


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
# Bands run the full width and repeat along u. name: (pixel rows, metres tall, metres wide, repeats upwards)
BBANDS = {k: (512, 2.4, 9.6, True) for k in ("BRED", "BTAN", "BORG", "BPNT")}                                                 # red, tan, orange-tan, painted
TBANDS = {"LAP": (256, 1.2, 9.6, True), "SHAKE": (256, 1.12, 9.0, True), "STUCCO": (256, 2.0, 16.0, True), "CONCRETE": (384, 3.6, 14.4, False), "TILE": (128, .8, 12.8, True),
          "CORR": (192, 2.4, 9.6, False), "METAL": (64, .30, 8.0, False), "STEEL": (64, .30, 8.0, False), "PAINT": (64, .30, 8.0, False), "WOOD": (128, .9, 7.2, False),
          "CANVAS": (128, 1.2, 9.6, False), "PANEL": (128, .70, 8.0, False)}
GBANDS = {"MEMB": (512, 4.0, 16.0, True), "FLAG": (512, 3.0, 12.0, True), "SHINGLE": (384, 3.2, 17.0, True), "SOIL": (640, 5.0, 16.0, True)}
IBANDS = {"FLOORW": (128, 2.0, 16.0, True), "FLOORC": (128, 2.0, 16.0, True), "PLASTER": (64, .5, 8.0, False), "WALNUT": (96, 1.1, 8.8, False), "SUBWAY": (96, .9, 9.6, True)}


def _rows(bands, total):
    y, out = 0, {}
    for k, b in bands.items():
        out[k] = (y, y + b[0]); y += b[0]
    assert y == total, y
    return out


SHEETS = {"BR_Brick": (BBANDS, _rows(BBANDS, N)), "BR_Facade": (TBANDS, _rows(TBANDS, N)), "BR_RoofGround": (GBANDS, _rows(GBANDS, N)), "BR_Interior": (IBANDS, _rows(IBANDS, 512))}
BAND_OF = {k: m for m, (b, _) in SHEETS.items() for k in b}
# Picture regions in pixels (x, y, w, h), y down. Interior pictures start below the interior bands.
IREG = {"LPMENU": (0, 512, 1024, 320), "LOONBAR": (1024, 512, 1024, 320), "INNBAR": (0, 832, 1024, 320), "AALTO": (1024, 832, 1024, 320), "MIDN": (0, 1152, 1024, 320), "PHO": (1024, 1152, 512, 320),
        "THAI": (1536, 1152, 512, 320), "PIZZA": (0, 1472, 512, 320), "SUGAR": (512, 1472, 512, 320), **{f"APT{i}": (1024 + 256 * i, 1472, 256, 320) for i in range(4)},
        "COOKIE": (0, 1792, 512, 256), "VINTAGE": (512, 1792, 512, 256), "TAQ": (1024, 1792, 512, 256), "LACE": (1536, 1792, 256, 256), "STAIR": (1792, 1792, 256, 256)}
SREG = {"LOONS": (0, 0, 768, 384), "INNS": (768, 0, 768, 256), "THAIS": (1536, 0, 512, 128), "SUGS": (1536, 128, 512, 128), "LED": (768, 256, 768, 96), "AVAIL": (1536, 256, 256, 96), "PIZS": (1792, 256, 256, 128),
        "PIERQ": (0, 384, 128, 640), "DENT": (128, 384, 1024, 64), "TILEM": (128, 448, 1024, 256), "TANT": (128, 704, 512, 128), "OPEN": (640, 704, 256, 128), "EXIT": (896, 704, 192, 96),
        "POSTERS": (1152, 384, 512, 512), "BLADE": (1664, 384, 128, 512), "AALS": (1792, 384, 256, 512), "QUOIN": (1088, 704, 64, 192), 
        "AFLP": (0, 1024, 320, 448), "AFLO": (320, 1024, 320, 448), "AFCK": (640, 1024, 320, 448), "AFIN": (960, 1024, 320, 448), "PINS": (1280, 1024, 256, 448), "PINF": (1536, 1024, 256, 448),
        "TV": (1792, 1024, 256, 160), "METER": (1792, 1184, 256, 288), "ART0": (0, 1472, 320, 256), "ART1": (320, 1472, 320, 256), "ART2": (640, 1472, 320, 256), "AFAL": (960, 1472, 320, 448)}
SWATCH = {n: i for i, n in enumerate(["white", "warm", "red", "brass", "ink", "amber", "orange", "ice", "cream", "magenta", "pink", "green"])}
SW_Y = 1936                                             # row of flat glowing swatches, 64 px each
_nums = ("3300", "3302", "3304", "3308", "3312", "3320", "3326", "3330", "3336", "3341", "3347", "3348", "3352", "3356", "3357")
CREG = {"MIX": (0, 0, 512, 256), "NATE": (512, 0, 256, 256), "NMID": (768, 0, 512, 192), "MSOC": (1280, 0, 512, 256), "OFLAG": (1792, 0, 256, 256), "PATIO": (0, 256, 384, 96), "PHOB": (384, 256, 192, 192),
        "ANNAM": (576, 256, 448, 128), "LOONG": (1024, 256, 448, 128), "NINN": (1472, 256, 576, 192), **{f"FL{i}": (192 * i, 448, 192, 192) for i in range(4)}, "SUNB": (768, 448, 192, 192), "RND": (960, 448, 192, 192),
        **{"N" + t: (1152 + 128 * (i % 7), 448 + 64 * (i // 7), 128, 64) for i, t in enumerate(_nums)}, "FENCE": (0, 640, 512, 384), "GATE": (512, 640, 256, 384), "MEEK": (1280, 640, 512, 128),
        "CURT": (1280, 768, 512, 256), "TRAIL": (768, 832, 512, 192), "MOON": (1792, 640, 256, 384), **{f"LEAF{i}": (512 * i, 1024, 512, 512) for i in range(4)}, "FLOWER": (0, 1536, 512, 384), "FERN": (512, 1536, 512, 384), "HANG": (1024, 1536, 384, 384),
        "GOLDF": (1408, 1536, 320, 384)}
REGIONS = {**{k: ("BR_Interior", r) for k, r in IREG.items()}, **{k: ("BR_Signage", r) for k, r in SREG.items()}, **{k: ("BR_DecalCutouts", r) for k, r in CREG.items()}}
MATS = ("BR_Brick", "BR_Facade", "BR_RoofGround", "BR_Interior", "BR_Signage", "BR_DecalCutouts", "BR_GlassClear", "BR_GlassTint")

# ------------------------------------------------------------------------------------------------ mesh buckets
BUCKETS, OBJ = {}, "Belmont33_Row3300"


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
    emit("BR_Signage", pts, [((SWATCH[sw] * 64 + 32) / N, 1 - (SW_Y + 32) / N)] * len(pts), col, faces, smooth)


def glass(pts, out, mat="BR_GlassClear"):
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
def walls_of(B):
    """North, west, south and east walls of a rectangle, all facing out and reading left to right from outside."""
    x0, x1, zn, zs = B; return Wall((x1, zn), (x0, zn)), Wall((x0, zn), (x0, zs)), Wall((x0, zs), (x1, zs)), Wall((x1, zs), (x1, zn))


yaw_of = lambda w: math.atan2(-w.u[2], w.u[0])          # turns furniture so that its +z side faces out of wall w
R_of = lambda w: np.c_[w.u, UP, w.n]


def flat(name, x0, x1, z0, z1, y, col=WHITE, up=True):
    T(name, [(x0, y, z1), (x1, y, z1), (x1, y, z0), (x0, y, z0)], col, UP if up else -UP)


def level(w, name, u0, u1, d0, d1, v, col=WHITE, up=True):
    """Horizontal sheet in wall coordinates; d grows outwards."""
    T(name, [w.p(u0, v, d0), w.p(u1, v, d0), w.p(u1, v, d1), w.p(u0, v, d1)], col, UP if up else -UP, w.u)


def floor_mark(x0, x1, z0, z1, y, t=.30):
    mark("FLOOR", ((x0 + x1) / 2, y - t / 2, (z0 + z1) / 2), None, (x1 - x0, t, z1 - z0))


def slab4(kind, a, b, c, d, t=.30, lap=0):
    """Tilted slab collider whose top carries the corners a, b (one edge) and d, c (the opposite edge); lap runs it on past both."""
    a, b, c, d = (V(*p) for p in (a, b, c, d)); e1, e2 = (b - a + c - d) / 2, (d - a + c - b) / 2
    s = unit(e1); up = np.cross(s, e2); up = unit(up if up[1] > 0 else -up); f = np.cross(s, up); m = (a + b + c + d) / 4
    mark(kind, m - up * t / 2, np.c_[s, up, f], (float(np.linalg.norm(e1)), t, abs(float(e2 @ f)) + 2 * lap))


def skirt(B, top, d=.012):
    """Buried concrete foundation round a footprint, down to 1.25 m under the lowest grade."""
    for w in walls_of(B): w.q("CONCRETE", -d, w.L + d, Y_SKIRT, top, d, mul(WHITE, .82))


def frame(w, h, d, us=(), vs=(), col=STEEL, t=.06, g="BR_GlassClear", door=None, both=False, mat="PAINT"):
    """Glazing in plane d: outer frame, mullions at us, transoms at vs. door = (u0, u1, head) leaves a real opening."""
    u0, u1, v0, v1 = h

    def q(a, b, lo, hi, e=0.0):
        if b - a < .01 or hi - lo < .01: return
        w.q(mat, a, b, lo, hi, d + e, col)
        if both: w.q(mat, a, b, lo, hi, d - .05 - e, col, back=True)
    q(u0, u1, v1 - t, v1)
    for a, b in [(u0, u1)] if not door else [(u0, door[0]), (door[1], u1)]: q(a, b, v0, v0 + t)
    for u in (u0 + t / 2, *us, u1 - t / 2): q(u - t / 2, u + t / 2, (door[2] if door and door[0] + .02 < u < door[1] - .02 else v0 + t), v1 - t)
    for v in vs: q(u0 + t, u1 - t, v - t / 2, v + t / 2, .003)
    for a, b, lo, hi in [(u0, u1, v0, v1)] if not door else [(u0, door[0], v0, v1), (door[1], u1, v0, v1), (door[0], door[1], door[2], v1)]:
        if b - a > .08: glass(w.r(a, b, lo + .01, hi - .01, d - .025), w.n, g)


def leaf(w, hinge, d, width, y, col, hgt=2.28, wood=False, bar=CHROME):
    """A glazed door standing open, square to the wall."""
    q = Wall(w.xz(hinge, d), w.xz(hinge, d - width)); frame(q, (0, width, y + .02, y + hgt), .025, col=col, t=.12 if wood else .07, both=True, mat="WOOD" if wood else "PAINT")
    tube("METAL", q.p(width - .14, y + .85, .06), q.p(width - .14, y + 1.35, .06), .016, .016, 3, bar)


def shut(w, a, b, y, top, d, col, panels=True, mat="PAINT"):
    """A closed panelled door."""
    w.q(mat, a, b, y, top, d, col)
    for v0, v1 in ((.14, .42), (.50, .92)) if panels else (): w.b(mat, a + .13, b - .13, y + v0 * (top - y), y + v1 * (top - y), d, d + .025, mul(col, 1.12), ends=True)
    tube("METAL", w.p(b - .09, y + 1.0, d + .01), w.p(b - .09, y + 1.0, d + .07), .03, .03, 5, BRASS, True)


def casing(w, h, t, col, d=.035, sill=True, mat="PAINT"):
    """Flat trim round a window opening, with a projecting sill."""
    a, b, lo, hi = h; w.b(mat, a - t, b + t, hi, hi + t * 1.15, 0, d + .02, col, bottom=True)
    for p, q in ((a - t, a), (b, b + t)): w.b(mat, p, q, lo, hi, 0, d, col, ends=False, top=False)
    if sill: w.b(mat, a - t - .05, b + t + .05, lo - t * .7, lo, 0, d + .06, col, bottom=True)


def apt(w, h, k, us=(), vs=(), col=STEEL, dep=.16, mat=None, rc=WHITE, t=.06):
    """Upper window: reveal, sashes, tinted glass and a lit room or curtain close behind it, wider than the opening so no angle sees past it."""
    if mat: w.reveal(mat, h, dep, rc)
    frame(w, h, -dep, us, vs, col, t, "BR_GlassTint"); u0, u1, v0, v1 = h
    S(f"APT{k % 4}", w.r(u0 - .24, u1 + .24, v0 - .12, v1 + .20, -dep - .12), mul(WHITE, (1.0, .8, .92, .7)[k % 4]))


DOORS = []                                              # (name, wall, u, floor, depth to walk in to, distance outside to start from)


def entry(w, name, a, b, f, top, dep, door, col, mat="PAINT", rc=WHITE, hd=2.30, wood=False, two=False, us=(), into=2.0, hinge=0, lit=True, sl=.17):
    """Recessed entrance: step-free floor bevelled up to the shop floor over the first sl metres, glazed screen with a real opening, doors standing open, colliders."""
    w.reveal(mat, (a, b, f - .28, top), dep, rc, sill=False); g = lambda u, d, y=None: V(w.xz(u, d)[0], walk(*w.xz(u, d)) + .012 if y is None else y, w.xz(u, d)[1])
    k = min(dep, sl); P = [g(a, 0), g(b, 0), g(b, -k, f), g(a, -k, f)]; T("FLAG", P, WHITE, UP, w.u); slab4("FLOOR", *P, lap=.08); d0, d1 = door
    frame(w, (a, b, f, top), -dep, [u for u in (d0, d1, *us) if a + .09 < u < b - .09], (f + hd,) if top - f - hd > .2 else (), col, .08, door=(d0, d1, f + hd), both=True, mat="WOOD" if wood else "PAINT")
    if two: m = (d1 - d0) / 2 - .02; leaf(w, d0 + .03, -dep, m, f, col, hd - .03, wood, BRASS); leaf(w, d1 - .03, -dep, m, f, col, hd - .03, wood, BRASS)
    else: leaf(w, d1 - .03 if hinge else d0 + .03, -dep, d1 - d0 - .05, f, col, hd - .03, wood)
    for p, q in ((a, d0), (d1, b)):
        if q - p > .03: solid(w, p, q, f - .3, top, -dep - .08, -dep + .04)
    solid(w, d0, d1, f + hd + .05, top, -dep - .08, -dep + .04)
    for u in (a, b): solid(w, *((u - .10, u) if u == a else (u, u + .10)), f - .3, top, -dep, 0)
    if lit: E("warm", [w.p((a + b) / 2 + .08 * math.cos(t), top - .008, -dep / 2 + .08 * math.sin(t)) for t in np.arange(6) * math.pi / 3], -UP)
    DOORS.append((name, w, (d0 + d1) / 2, f, dep + into))


def window(w, h, f, us, vs, col, mat="PAINT", rc=WHITE, dep=.12, t=.07, kick=None, kc=WHITE, wood=False):
    """Shop window over a kick panel. h = (u0, u1, sill, head); the opening in the wall must run down to f - .28."""
    a, b, lo, hi = h; w.reveal(mat, h, dep, rc); frame(w, h, -dep, us, vs, col, t, both=True, mat="WOOD" if wood else "PAINT")
    if kick: w.q(kick, a, b, f - .28, lo, 0, kc)
    w.q("PLASTER", a, b, f, lo, -dep - .06, OFFWHITE, back=True)


def front_solids(w, gaps, head, top, t=.30):
    """Wall colliders between the entrances, and the lintel over everything."""
    ed = [0.0] + [v for g in sorted(gaps) for v in g] + [w.L]
    for a, b in zip(ed[::2], ed[1::2]):
        if b - a > .02: solid(w, a, b, Y_SKIRT, head, -t, .03)
    solid(w, 0, w.L, head, top, -t, .03)


def coping(w, top, t=.30, col=TRIMG, back=None, bc=OFFWHITE, h=.10, out=.04, e=1):
    """Metal cap on a parapet, and the face behind it down to the roof."""
    w.run("PAINT", [(out, top - h), (out, top), (-t, top)], e, e, col)
    if back is not None: T("STUCCO", [w.p(t * e, back, -t), w.p(w.L - t * e, back, -t), w.p(w.L - t * e, top, -t), w.p(t * e, top, -t)], bc, -w.n)


def roof(B, y, col, t=.30, name="MEMB"):
    flat(name, B[0] + t, B[1] - t, B[2] + t, B[3] - t, y, col); floor_mark(B[0], B[1], B[2], B[3], y)


def endcap(w, mat, prof, end, col):
    """Close the open end of a moulding run (end 0 at u = 0, 1 at u = L): a fan from the top of the wall plane."""
    u = w.L if end else 0.0; P = [(0.0, prof[0][1])] * (prof[0][0] > .005) + [q for q in prof if q[0] >= 0]; top = w.p(u, max(v for _, v in P), 0)
    for (a, b), (c, d) in zip(P, P[1:]):
        q = [top, w.p(u, b, a), w.p(u, d, c)]
        if np.linalg.norm(np.cross(q[1] - q[0], q[2] - q[0])) > 1e-5: T(mat, q, col, w.u if end else -w.u)


def vent(x, z, y, sx, sz, h, col=GALV, fan=False):
    box("METAL", (x, y + h / 2 - .05, z), (sx, h + .1, sz), col, skip="b")
    if fan: tube("PAINT", (x, y + h, z), (x, y + h + .08, z), min(sx, sz) * .38, min(sx, sz) * .38, 6, BLACK, True)


def pipe(x, z, y, h=.55, r=.09, col=GALV): tube("METAL", (x, y - .05, z), (x, y + h, z), r, r, 4, col, True)


def skylight(x, z, y, sx, sz): box("PAINT", (x, y + .12, z), (sx, .30, sz), GREYST, skip="bt"); glass([(x - sx / 2, y + .27, z + sz / 2), (x + sx / 2, y + .27, z + sz / 2), (x + sx / 2, y + .27, z - sz / 2), (x - sx / 2, y + .27, z - sz / 2)], UP, "BR_GlassTint")


def gooseneck(w, u, v, col=GALV, reach=.55):
    """Barn light on a bent arm."""
    tube("STEEL", w.p(u, v, .01), w.p(u, v + .30, reach * .55), .018, .018, 3, col); tube("STEEL", w.p(u, v + .30, reach * .55), w.p(u, v + .10, reach), .018, .018, 3, col)
    c = w.p(u, v - .08, reach); tube("METAL", c, c + UP * .20, .21, .05, 6, col); E("warm", [c + V(.17 * math.cos(a), .012, .17 * math.sin(a)) for a in np.arange(6) * math.pi / 3], -UP)


def awning(w, a, b, top, low, proj, col, vh=.20, under=True):
    """Fabric awning: slope, valance and closed ends."""
    s = w.r(a, b, low, low, proj)[:2] + [w.p(b, top, .03), w.p(a, top, .03)]; T("CANVAS", s, col, w.n + UP, w.u); w.q("CANVAS", a, b, low - vh, low, proj, mul(col, .9))
    if under: T("CANVAS", s, mul(col, .45), -w.n - UP, w.u); w.q("CANVAS", a, b, low - vh, low, proj - .01, mul(col, .45), back=True)
    for u, o in ((a, -w.u), (b, w.u)):
        t = [w.p(u, low - vh, proj), w.p(u, low, proj), w.p(u, top, .03), w.p(u, low - vh, .03)]; T("CANVAS", t, mul(col, .85), o)
        if under: T("CANVAS", t, mul(col, .45), -o)


def blade(w, u, v0, v1, d0, d1, region, th=.07, col=BLACK, arm=True):
    """Sign hung at a right angle to the wall, read from both directions."""
    a, b = w.p(u, 0, d0), w.p(u, 0, d1)
    for s in (-1, 1):
        o = w.u * s * th / 2; l, r = (a, b) if s < 0 else (b, a); S(region, [l + o + UP * v0, r + o + UP * v0, r + o + UP * v1, l + o + UP * v1])
    for p, q, o in ((d1, d1, w.n), (d0, d0, -w.n)): T("PAINT", [w.p(u - th / 2, v0, p), w.p(u + th / 2, v0, p), w.p(u + th / 2, v1, p), w.p(u - th / 2, v1, p)], col, o)
    for v, o in ((v1, UP), (v0, -UP)): T("PAINT", [w.p(u - th / 2, v, d0), w.p(u + th / 2, v, d0), w.p(u + th / 2, v, d1), w.p(u - th / 2, v, d1)], col, o)
    if arm: [tube("STEEL", w.p(u, v, 0), w.p(u, v, d0 + .02), .018, .018, 4, BLACK) for v in (v0 + .12, v1 - .12)]


def decal(region, w, u0, u1, v0, v1, d=.012, col=WHITE): S(region, w.r(u0, u1, v0, v1, d), col)


def board(region, w, u0, u1, v0, v1, th=.06, col=BLACK, edge=.04):
    """Framed sign panel on a wall."""
    w.b("PAINT", u0 - edge, u1 + edge, v0 - edge, v1 + edge, 0, th, col, bottom=True); S(region, w.r(u0, u1, v0, v1, th + .006))


# ---- interiors, in the coordinates of the shop front: u along it, d metres behind it
def room(w, u0, u1, d0, D, y, top, fl="FLOORW", wc=WHITE, fc=WHITE, cc=OFFWHITE):
    """Shop interior open to the street. Returns its back wall, which has the same u direction."""
    level(w, fl, u0, u1, -d0, -D, y, fc); level(w, "PLASTER", u0, u1, -d0, -D, top, cc, False); k = Wall(w.xz(u0, -D), w.xz(u1, -D)); k.q("PLASTER", 0, k.L, y, top, 0, wc)
    for u, o in ((u0, w.u), (u1, -w.u)): T("PLASTER", [w.p(u, y, -d0), w.p(u, y, -D), w.p(u, top, -D), w.p(u, top, -d0)], mul(wc, .9), o); solid(w, *((u - .10, u) if u == u0 else (u, u + .10)), y - .2, top, -D, -d0 - .3)
    mark("FLOOR", w.p((u0 + u1) / 2, y - .15, -(d0 + D) / 2), R_of(w), (u1 - u0, .30, D - d0)); solid(k, 0, k.L, y - .2, top, -.20, .02); return k


def counter(w, u0, u1, d, dep, y, h=1.02, front="WALNUT", col=WAL, top=OFFWHITE):
    """Bar or serving counter whose customer side stands d behind the shop front."""
    w.b(front, u0, u1, y, y + h, -d - dep, -d, col, top=False); w.b("PAINT", u0 - .05, u1 + .05, y + h, y + h + .05, -d - dep, -d + .10, top, bottom=True); solid(w, u0, u1, y, y + h, -d - dep, -d, "PROP")


def pendant(p, top, col=BLACK, r=.20, bulb="warm", n=5):
    x, y, z = p; tube("PAINT", (x, y + .15, z), (x, top, z), .008, .008, 3, BLACK); tube("PAINT", (x, y, z), (x, y + .16, z), r, .05, n, col); E(bulb, [(x + r * .8 * math.cos(a), y + .012, z + r * .8 * math.sin(a)) for a in np.arange(n) * 2 * math.pi / n], -UP)


def bubble(p, top, r=.24):
    """Nelson-style bubble lamp: a squat glowing lantern."""
    x, y, z = p; tube("PAINT", (x, y + r * .7, z), (x, top, z), .008, .008, 3, BLACK)
    for a, b, p0, p1 in ((-.78, -.35, .06, .9), (-.35, .30, .9, .9), (.30, .7, .9, .25)): tube("PAINT", (x, y + a * r, z), (x, y + b * r, z), p0 * r, p1 * r, 7, sw="warm")


def stool(w, u, d, y, col=BLACK, leg=GREYST, h=.74):
    x, z = w.xz(u, -d); tube("METAL", (x, y, z), (x, y + h, z), .028, .028, 3, leg); tube("PAINT", (x, y + h, z), (x, y + h + .07, z), .18, .18, 6, col, True); tube("METAL", (x, y, z), (x, y + .05, z), .19, .03, 6, leg)


def table(x, z, y, r=.34, col=WAL, h=.74, n=6):
    tube("METAL", (x, y, z), (x, y + h - .03, z), .03, .03, 3, BLACK); tube("PAINT", (x, y + h - .04, z), (x, y + h, z), r, r, n, col, True); tube("PAINT", (x, y, z), (x, y + .06, z), .20, .03, 5, BLACK); mark("PROP", (x, y + h / 2, z), None, (2 * r, h, 2 * r))


def chair(x, z, y, yaw, col=WAL, seat=BLACK):
    """Cafe chair in bent sheet: seat, raked back, two splayed side frames. yaw 0 faces +z."""
    R = rot_y(yaw); c = V(x, y, z); q = lambda a, b, d: c + R @ V(a, b, d); two = lambda p, k, n: (T("PAINT", p, k, R @ n), T("PAINT", p, mul(k, .75), R @ -n)); box("PAINT", c + UP * .45, (.40, .04, .40), seat, yaw)
    two([q(-.20, .50, -.17), q(.20, .50, -.17), q(.19, .88, -.24), q(-.19, .88, -.24)], col, V(0, .2, 1))
    for a in (-.18, .18):
        for d in (-.17, .17): two([q(a * 1.1, 0, d * 1.15), q(a * 1.1, 0, d * 1.15 - math.copysign(.035, d)), q(a, .44, d * .9 - math.copysign(.05, d)), q(a, .44, d)], col, V(math.copysign(1, a), 0, 0))


def set2(w, u, d, y, top=WAL, col=WAL, seat=BLACK, r=.34):
    """Small table with a chair on either side."""
    table(*w.xz(u, -d), y, r, top); a = yaw_of(w); chair(*w.xz(u - .62, -d), y, a + math.pi / 2, col, seat); chair(*w.xz(u + .62, -d), y, a - math.pi / 2, col, seat)


def booth(w, u0, d0, d1, y, col, back=-1):
    """Upholstered bench running away from the street; back: which side of it the backrest stands on."""
    w.b("PAINT", u0, u0 + .50, y, y + .45, -d1, -d0, col); a = (u0 - .08, u0) if back < 0 else (u0 + .50, u0 + .58); w.b("PAINT", *a, y, y + 1.10, -d1, -d0, mul(col, .85)); solid(w, u0 - .08, u0 + .58, y, y + 1.0, -d1, -d0, "PROP")


def leaves(x, y, z, r, h, kinds=(0, 1), n=3, yaw=0.0, col=WHITE):
    """Shrub from crossed leaf cards."""
    for i in range(n):
        a = yaw + math.pi * i / n; u = V(math.cos(a), 0, math.sin(a)) * r; c = V(x, y, z); S(f"LEAF{kinds[i % len(kinds)]}", [c - u, c + u, c + u + UP * h, c - u + UP * h], mul(col, 1 - .12 * i))


def pot(x, z, y, r=.24, h=.40, col=TERRA, top=.8, kinds=(0, 1), n=2, hit=True):
    tube("PAINT", (x, y - .03, z), (x, y + h, z), r * .74, r, 7, col); flat("SOIL", x - r * .66, x + r * .66, z - r * .66, z + r * .66, y + h - .03); leaves(x, y + h - .06, z, r * 1.9, top, kinds, n, x * 3.1)
    if hit: mark("PROP", (x, y + (h + .3) / 2, z), None, (2 * r, h + .3, 2 * r))


def planter(w, u0, u1, d0, d1, y, h, col, kinds=(0, 2), top=.7, n=2):
    """Trough on the walk with a row of planting."""
    w.b("WOOD", u0, u1, y - .1, y + h, d0, d1, col, top=False); T("WOOD", [w.p(u0, y - .1, d0), w.p(u1, y - .1, d0), w.p(u1, y + h, d0), w.p(u0, y + h, d0)], mul(col, .8), -w.n); level(w, "SOIL", u0, u1, d0, d1, y + h - .05); solid(w, u0, u1, y - .1, y + h, d0, d1, "PROP")
    for i in range(n): x, z = w.xz(u0 + (u1 - u0) * (i + .5) / n, (d0 + d1) / 2); leaves(x, y + h - .1, z, .34, top * (.85 + .3 * RNG.random()), (kinds[i % len(kinds)], kinds[(i + 1) % len(kinds)]), 2, i * 1.3)


def picnic(w, u, d, col, along=False, L=1.20):
    """Picnic table standing off wall w, its centre d metres out. along: benches parallel to the wall."""
    x, z = w.xz(u, d); y = walk(x, z) + .012; W2 = Wall(w.xz(u - 5, d), w.xz(u + 5, d)) if along else Wall(w.xz(u, d - 5), w.xz(u, d + 5)); h = L / 2
    b = lambda a0, a1, v0, v1, d0, d1, c=col: W2.b("WOOD", 5 + a0, 5 + a1, y + v0, y + v1, d0, d1, c)
    b(-h, h, .70, .75, -.36, .36)
    for s in (-.72, .48): b(-h, h, .41, .46, s, s + .24, mul(col, .92))
    for a in (-h + .18, h - .24): W2.b("WOOD", 5 + a, 5 + a + .06, y + .33, y + .41, -.66, .66, mul(col, .7), top=False); [tube("PAINT", W2.p(5 + a + .03, y, s * .62), W2.p(5 + a + .03, y + .70, s * .22), .04, .04, 3, mul(col, .7)) for s in (-1, 1)]
    mark("PROP", (x, y + .38, z), R_of(W2), (L, .76, 1.44))


def staple(w, u, d, along=True, col=GALV):
    """Inverted-U bike staple."""
    x, z = w.xz(u, d); y = walk(x, z); k = (w.u if along else w.n) * .36; c = V(x, y, z); r = .028; a, b = c - k, c + k
    for p in (a, b): tube("METAL", p - UP * .05, p + UP * .76, r, r, 3, col)
    tube("METAL", a + UP * .76, a + k * .3 + UP * .87, r, r, 3, col); tube("METAL", a + k * .3 + UP * .87, b - k * .3 + UP * .87, r, r, 3, col); tube("METAL", b - k * .3 + UP * .87, b + UP * .76, r, r, 3, col); mark("PROP", c + UP * .44, np.c_[unit(k), UP, np.cross(unit(k), UP)], (.80, .88, .10))


def bike(w, u, d, col, along=True):
    """City bike leaning on a staple: two wheels and a diamond frame."""
    x, z = w.xz(u, d); y = walk(x, z) + .34; k = w.u if along else w.n; q = lambda a, b: V(x, y, z) + k * a + UP * b
    for a in (-.52, .52):
        P_ = [(q(a + .34 * math.cos(t), .34 * math.sin(t)), q(a + .295 * math.cos(t), .295 * math.sin(t))) for t in np.arange(8) * 2 * math.pi / 8]
        for (o, i), (o2, i2) in zip(P_, P_[1:] + P_[:1]): [T("PAINT", [o, o2, i2, i], BLACK, np.cross(k, UP) * m) for m in (1, -1)]
    for a, b in (((-.52, 0), (-.02, -.02)), ((-.52, 0), (-.18, .42)), ((-.02, -.02), (-.22, .55)), ((-.18, .42), (.36, .46)), ((-.02, -.02), (.36, .40)), ((.52, 0), (.34, .58))): tube("PAINT", q(*a), q(*b), .018, .018, 3, col)
    box("PAINT", q(-.24, .58), (.24, .05, .12), BLACK, math.atan2(-k[2], k[0])); s = np.cross(k, UP) * .24; tube("PAINT", q(.34, .60) - s, q(.34, .60) + s, .014, .014, 3, BLACK)


def aframe(w, u, d, region):
    x, z = w.xz(u, d); y = walk(x, z) + .012; R = rot_y(yaw_of(w) + math.pi / 2); q = lambda a, b, c: V(x, y, z) + R @ V(a, b, c)               # faces along the walk
    for s in (-1, 1): S(region, [q(-s * .29, .02, s * .24), q(s * .29, .02, s * .24), q(s * .29, .86, s * .03), q(-s * .29, .86, s * .03)])
    mark("PROP", (x, y + .44, z), R, (.58, .88, .48))


def bulbs(pts):
    """Festoon lights strung through the given points."""
    for p, q in zip(pts, pts[1:]): tube("STEEL", p, q, .008, .008, 3, BLACK); tube("PAINT", q - UP * .11, q, .045, .012, 3, sw="warm")


def bay(w, uc, half, proj, v0, v1, body, sash, mat, k, foot, head, cut=.62):
    """Canted bay window: three sashed faces over panelled aprons, a closed soffit below and a small roof above."""
    P = [(uc - half, 0), (uc - half + cut, proj), (uc + half - cut, proj), (uc + half, 0)]
    for i, (p, q) in enumerate(zip(P, P[1:])):
        f = Wall(w.xz(*p), w.xz(*q)); m = .13; h = (m, f.L - m, v0, v1); f.skin(mat, 0, f.L, foot, head, [h], 0, body); mid = (v0 + v1) / 2; frame(f, h, -.02, [f.L / 2] if i == 1 and f.L > 1.5 else [], (mid,), sash, .06, "BR_GlassTint")
        f.q(mat, .14, f.L - .14, foot + .16, v0 - .20, .012, mul(body, .82)); f.b("PAINT", 0, f.L, v0 - .09, v0, 0, .05, sash, ends=False); f.b("PAINT", 0, f.L, v1, v1 + .10, 0, .04, sash, ends=False)
    S(f"APT{k % 4}", w.r(uc - half + .05, uc + half - .05, v0 - .03, v1 + .05, .02)); ring = lambda v: [w.p(u, v, d) for u, d in P]; T("PAINT", ring(foot), mul(body, .7), -UP, w.u); T("PAINT", ring(head), sash, UP, w.u)


# ------------------------------------------------------------------------------------------------ 3300-3308: white lap siding over olive shopfronts
def build_3300():
    global OBJ
    OBJ = "Belmont33_Row3300"; B, F = B3300, F00; n, w, s, e = walls_of(B); L = n.L; lo = F - .28; head, belt, top = F + 3.20, F + 3.72, F + 7.60; roofy = F + 7.0
    low = [(.45, 3.55, lo, head), (3.95, 5.05, lo, head), (5.25, 7.10, lo, head), (7.36, 8.40, lo, head), (8.76, 10.66, lo, head), (10.92, 12.34, lo, head), (12.56, 14.00, lo, head)]
    up = [(6.28, 6.98, F + 4.52, F + 6.16), (7.42, 8.12, F + 4.52, F + 6.16)]
    n.skin("PAINT", 0, L, lo, belt, low, 0, OLIVE); n.skin("LAP", 0, L, belt, F + 6.86, up, 0, SIDEW)
    for a, b in ((3.60, 3.90), (7.14, 7.32), (8.44, 8.72), (10.70, 10.88), (12.38, 12.52), (14.06, 14.38), (.08, .40)):                                             # fluted pilasters
        c = OFFWHITE if 3.5 < a < 7.2 else OLIVE; n.b("PAINT", a, b, lo, head, 0, .07, c, top=False)
        if b - a > .2: [n.b("PAINT", (a + b) / 2 - .03, (a + b) / 2 + .03, F + v, F + v + .95, .07, .09, OLIVL) for v in (.75, 1.9)]
    n.run("PAINT", [(0, head + .06), (.10, head + .14), (.10, head + .30), (.34, head + .40), (.34, head + .47)], 0, 1, OLIVL); endcap(n, "PAINT", [(0, head + .06), (.10, head + .14), (.10, head + .30), (.34, head + .40), (.34, head + .47), (.02, belt + .10)], 0, OLIVL); n.run("SHINGLE", [(.34, head + .47), (.02, belt + .10)], 0, 1, mul(WHITE, .9)); n.b("PAINT", 5.9, 8.9, head + .42, head + .58, 0, .42, TRIMG, bottom=True)
    # shop windows: unseen east bay, Nate's, MIX and the corner
    window(n, (.45, 3.55, F + .62, head), F, (2.0,), (F + 2.45,), BLACK, rc=OLIVE, kick="PANEL", kc=OLIVE); window(n, (5.25, 7.10, F + .78, head), F, (6.17,), (F + 2.45,), BLACK, rc=OFFWHITE, kick="PANEL", kc=OFFWHITE)
    window(n, (8.76, 10.66, F + .62, head), F, (9.71,), (F + 2.32,), BLACK, rc=OLIVE, kick="PANEL", kc=OLIVL); window(n, (12.56, 14.00, F + .62, head), F, (), (F + 2.45,), BLACK, rc=OLIVE, kick="PANEL", kc=OLIVE)
    n.reveal("PAINT", low[3], .10, OLIVE, sill=False); [shut(n, a, b, F + .02, F + 2.32, -.10, REDDOOR) for a, b in ((7.36, 7.87), (7.89, 8.40))]; n.q("PAINT", 7.36, 8.40, F + 2.32, F + 2.50, -.10, OLIVE); frame(n, (7.36, 8.40, F + 2.50, head), -.10, (), (), BLACK); S("STAIR", n.r(7.36, 8.40, F + 2.40, head, -.35), sub=(0, .6, 1, 1)); n.q("FLAG", 7.36, 8.40, lo, F + .02, -.10)
    entry(n, "Nate's cookies", 3.95, 5.05, F, head, .75, (4.04, 4.96), REDDOOR, rc=OFFWHITE); entry(n, "MIX", 10.92, 12.34, F, head, .90, (11.02, 12.00), REDDOOR, rc=OLIVE, us=())
    front_solids(n, [low[1][:2], low[5][:2]], head, top)
    for i, h in enumerate(up): apt(n, h, (3, 1)[i], (), (F + 5.36,), TRIMG, .10, "PAINT", TRIMG)
    casing(n, (6.28, 8.12, F + 4.52, F + 6.16), .13, TRIMG); n.q("PAINT", 6.98, 7.42, F + 4.52, F + 6.16, .01, TRIMG); n.b("LAP", 7.05, 7.35, F + 4.66, F + 6.02, 0, .03, SIDEW); S("AVAIL", n.r(6.36, 6.90, F + 4.84, F + 5.03, -.085))
    for i, uc in enumerate((2.20, 12.72)): bay(n, uc, 1.32, .60, F + 4.52, F + 6.16, OLIVE, TRIMG, "PAINT", i * 2, F + 3.84, F + 6.72)
    # west face on SE 33rd: one shop return, siding, paired sashes
    wl = [(.55, 3.10, lo, head)]; wu = [(u, u + .86, F + 4.52, F + 6.16) for u in (1.6, 5.2, 6.4, 9.6, 12.6)]; w.skin("PAINT", 0, 3.6, lo, belt, wl, 0, OLIVE); w.q("LAP", 3.6, w.L, lo, belt, 0, SIDEW); w.skin("LAP", 0, w.L, belt, F + 6.86, wu, 0, SIDEW)
    window(w, (.55, 3.10, F + .62, head), F, (1.82,), (F + 2.45,), BLACK, rc=OLIVE, kick="PANEL", kc=OLIVE); w.run("PAINT", [(0, head + .06), (.10, head + .14), (.10, head + .30), (.34, head + .40), (.34, head + .47), (.02, belt + .10)], 1, 0, OLIVL); endcap(w, "PAINT", [(0, head + .06), (.34, head + .40), (.34, head + .47), (.02, belt + .10)], 1, OLIVL); w.b("PAINT", 10.6, 11.6, F + .05, F + 2.2, 0, .05, REDDOOR)
    for i, h in enumerate(wu): apt(w, h, i + 1, (), (F + 5.36,), TRIMG, .10, "PAINT", TRIMG); casing(w, h, .11, TRIMG)
    sh = [(u, u + 1.0, F + 4.5, F + 6.0) for u in (2.0, 6.6, 11.0)]; s.skin("LAP", 0, L, lo, top, sh, 0, mul(SIDEW, .9)); e.q("LAP", 0, e.L, F12 + 4.5, top, 0, mul(SIDEW, .92))
    for i, h in enumerate(sh): apt(s, h, i, (), (F + 5.25,), TRIMG, .10, "PAINT", TRIMG)
    for q in (n, w):                                    # bracketed cornice
        q.run("PAINT", [(.01, F + 6.80), (.06, F + 6.80), (.06, F + 7.14), (.42, F + 7.20), (.42, F + 7.34), (.52, F + 7.46), (.52, top), (-.30, top)], int(q is w), int(q is n), TRIMG); endcap(q, "PAINT", [(.01, F + 6.80), (.06, F + 6.80), (.06, F + 7.14), (.42, F + 7.20), (.42, F + 7.34), (.52, F + 7.46), (.52, top)], int(q is w), TRIMG)
        k = int(q.L / 1.15); [q.b("PAINT", q.L * (i + .5) / k - .05, q.L * (i + .5) / k + .05, F + 6.86, F + 7.19, .06, .34, mul(TRIMG, .8), top=False, bottom=True) for i in range(k)]
        T("STUCCO", [q.p(.3, roofy, -.3), q.p(q.L - .3, roofy, -.3), q.p(q.L - .3, top, -.3), q.p(.3, top, -.3)], OFFWHITE, -q.n)
    for q in (s, e): coping(q, top, back=roofy); solid(q, 0, q.L, Y_SKIRT, top, -.30, .02)
    solid(w, 0, w.L, Y_SKIRT, top, -.30, .02); roof(B, roofy, OFFWHITE); skirt(B, lo + .02); [skylight(x, -632.3, roofy, 1.1, 1.1) for x in (-660.2, -654.8)]; vent(-657.0, -624.2, roofy, .7, .7, .6, GALV, True); pipe(-661.5, -627.0, roofy)
    OBJ = "Belmont33_Signage"; decal("MIX", n, 9.0, 10.5, F + 2.02, F + 2.78, -.10); decal("NATE", n, 5.82, 6.52, F + 1.12, F + 1.82, -.10); S("LED", n.r(5.36, 6.96, F + 1.98, F + 2.16, -.20)); decal("SUNB", n, 4.22, 4.78, F + 1.35, F + 1.91, -.70)
    for t, a, v in (("N3304", 7.40, 2.35), ("N3302", 7.94, 2.35), ("N3300", 11.1, 2.38), ("N3308", 4.15, 2.36)): decal(t, n, a, a + .38, F + v, F + v + .19, -.09 if 7 < a < 9 else -.71 if a < 5 else -.86)
    S("GATE", [n.p(12.28, F + .1, -.05), n.p(12.28, F + .1, -.85), n.p(12.28, F + 2.2, -.85), n.p(12.28, F + 2.2, -.05)]); S("OPEN", n.r(12.85, 13.55, F + 1.5, F + 1.85, -.20))
    OBJ = "Belmont33_Interior"; c = F + 3.14
    k = room(n, .42, 3.60, .16, 2.2, F, c, "FLOORW", srgb(206, 196, 182)); S("LACE", n.r(.5, 3.5, F + .64, F + 2.4, -.35), sub=(0, 0, 1, .9)); S("ART1", k.r(.6, 2.6, F + 1.1, F + 2.5, .02))
    k = room(n, 3.66, 7.24, .16, 5.2, F, c, "FLOORC", srgb(248, 236, 214), srgb(206, 190, 170)); S("COOKIE", k.r(.1, k.L - .1, F + 1.0, F + 2.8, .02)); counter(n, 5.15, 7.15, 2.7, .7, F, .95, "PANEL", OFFWHITE, OAK); S("COOKIE", n.r(5.25, 7.05, F + 1.02, F + 1.42, -2.95), sub=(0, 0, .6, .42)); glass(n.r(5.2, 7.1, F + 1.0, F + 1.46, -2.72), n.n)
    for u in (5.5, 6.7): pendant(n.p(u, F + 2.2, -2.9), c, RED, .17)
    k = room(n, 8.50, 14.20, .16, 6.0, F, c, "FLOORW", srgb(206, 110, 70), srgb(180, 150, 120)); S("VINTAGE", k.r(.1, k.L - .1, F + .05, F + 2.7, .02)); counter(n, 9.0, 10.4, 3.6, .6, F, 1.0, "PANEL", TEAL, OAK)
    for u, d in ((12.9, 2.6),):              # clothes rails
        for a in (-.55, .55): tube("METAL", n.p(u + a, F, -d), n.p(u + a, F + 1.5, -d), .016, .016, 4, CHROME)
        tube("METAL", n.p(u - .55, F + 1.5, -d), n.p(u + .55, F + 1.5, -d), .016, .016, 4, CHROME); [n.b("CANVAS", u - .48 + .24 * i, u - .30 + .24 * i, F + .55, F + 1.42, -d - .2, -d + .2, (RED, LIME, TEAL, AMBER)[i]) for i in range(4)]; solid(n, u - .6, u + .6, F, F + 1.5, -d - .25, -d + .25, "PROP")
    for u in (9.6, 11.4, 13.2): pendant(n.p(u, F + 2.35, -2.8), c, AMBER, .18)


# ------------------------------------------------------------------------------------------------ 3312: painted shingles and the timber patio
FLOWERS = ((.12, 2.28, .88, 0), (.95, 2.46, .66, 1), (1.45, 2.00, .76, 2), (2.18, 2.28, .74, 3), (1.05, 1.44, .66, 0), (1.90, 1.28, .84, 1), (2.90, 1.50, .66, 0), (3.42, .98, .74, 2), (4.80, 1.12, .92, 0), (-1.7, 1.9, .8, 3), (-2.3, 1.1, .7, 1))


def build_3312():
    global OBJ
    OBJ = "Belmont33_Row3300"; B, F = B3312, F12; n, w, s, e = walls_of(B); L = n.L; lo = F - .28; head, top, roofy = F + 2.86, F + 5.15, F + 4.75
    low = [(.55, 3.20, lo, head), (3.55, 4.62, lo, head), (4.72, 8.04, lo, head)]; n.skin("BRED", 0, L, lo, head, low, 0, mul(WHITE, .95)); n.q("SHAKE", 0, L, head, top - .02, .04, SHAKE); level(n, "PAINT", 0, L, 0, .04, head, TRIMG, False); n.b("PAINT", 0, L, top - .12, top, -.30, .09, TRIMG, bottom=True)
    n.b("PAINT", 8.22, 8.56, lo, top - .5, 0, .16, TEAL); n.b("PAINT", 8.14, 8.60, top - .5, top - .28, 0, .22, TEAL, bottom=True)
    window(n, (.55, 3.20, F + .55, head), F, (1.43, 2.31), (F + 2.3,), BLACK, "BRED", WHITE, kick="BRED"); entry(n, "Taqueria Los Punales", 3.55, 4.62, F, head, .70, (3.63, 4.54), BLACK, "BRED", sl=9)
    # angled bay window: one canted light beside the door, three square lights, brick sill with tiled ledge
    n.reveal("BRED", (4.72, 8.04, lo, head), .10, WHITE, sill=False); P = ((4.72, -.62), (5.36, -.10), (8.04, -.10))
    for (a, da), (b, db), us in ((P[0], P[1], ()), (P[1], P[2], (.67, 1.34, 2.01))): q = Wall(n.xz(a, da), n.xz(b, db)); q.q("BRED", 0, q.L, lo, F + .58, 0); frame(q, (0, q.L, F + .58, head), -.02, us, (F + 2.3,), BLACK, .07, both=True)
    n.b("PAINT", 5.3, 8.1, F + .52, F + .60, -.10, .16, MAROON, bottom=True); n.q("PAINT", 4.66, 4.74, lo, head, -.05, BLACK); front_solids(n, [low[1][:2]], head, top)
    s.q("STUCCO", 0, s.L, lo, top, 0, srgb(150, 150, 146)); s.b("PAINT", 2.0, 3.0, F + .05, F + 2.15, 0, .05, TRIMG); coping(s, top, back=roofy, bc=srgb(170, 168, 164))
    for q in (s, w, e): solid(q, 0, q.L, Y_SKIRT, top, -.25, .02)
    roof(B, roofy, srgb(156, 156, 152), .02); skirt(B, lo + .02); vent(-648.6, -633.8, roofy, 1.0, 1.9, .8, OFFWHITE); vent(-643.3, -633.6, roofy, 1.0, 1.9, .8, OFFWHITE, True); skylight(-646.4, -627.2, roofy, 3.2, 2.6); vent(-648.9, -627.0, roofy, .9, 1.5, 1.0); pipe(-645.2, -631.5, roofy)
    OBJ = "Belmont33_Signage"; u_of = lambda a: 8.22 - 5.28 + a                                     # the photograph's left edge is 5.28 m east of the teal pilaster
    for a, v, d, k in FLOWERS: decal(f"FL{k}", n, u_of(a) - d / 2, u_of(a) + d / 2, F + 2.52 + v - .9 - d / 2, F + 2.52 + v - .9 + d / 2, .052)
    decal("SUNB", n, u_of(-.25) - .5, u_of(-.25) + .5, F + 2.92, F + 3.72, .050); decal("N3312", n, 3.9, 4.28, F + 2.42, F + 2.61, -.66); S("OPEN", n.r(1.5, 2.2, F + 1.7, F + 2.05, -.25))
    OBJ = "Belmont33_Interior"; c = F + 2.80; k = room(n, .30, 8.25, .72, 6.0, F, c, "FLOORC", srgb(240, 196, 96), srgb(190, 110, 80), srgb(210, 190, 160)); S("TAQ", k.r(3.2, k.L - .2, F + 1.02, F + 2.75, .02)); k.q("SUBWAY", .1, 3.2, F, F + 1.3, .02, srgb(120, 190, 180))
    for a, b in ((.30, 3.55), (4.72, 8.25)): level(n, "FLOORC", a, b, -.1, -.72, F, srgb(190, 110, 80)); level(n, "PLASTER", a, b, -.1, -.72, c, OFFWHITE, False)
    counter(n, 4.9, 7.9, 3.5, .7, F, 1.02, "SUBWAY", srgb(70, 150, 150), OAK); level(n, "WOOD", 5.4, 8.1, -.16, -.62, F + .60, OAK)
    for i, u in enumerate((5.75, 6.5, 7.2, 7.8)): x, z = n.xz(u, -.38); pot(x, z, F + .62, .15, .24, TERRA, .45 + .12 * (i % 2), (1, 2), 2, False)
    for i, u in enumerate((5.4, 6.5, 7.6)): pendant(n.p(u, F + 2.05, -3.4), c, (RED, TEAL, AMBER)[i], .17)
    set2(n, 1.7, 2.2, F, OAK, RED)
    patio_3312()


def patio_3312():
    """White timber frame with a rusty corrugated roof, as photographed, kept between the walking line and the kerb."""
    global OBJ
    OBJ = "Belmont33_Site"; n = walls_of(B3312)[0]; u0, u1 = -2.9, 8.5; d0, d1 = 1.34, 2.46; g = lambda u, d: walk(*n.xz(u, d)) + .012; y = g(3, 2); ya, yb = y + 2.86, y + 2.52
    for a, b, c in ((u0, -.4, srgb(150, 92, 74)), (-.4, 4.6, srgb(172, 110, 84)), (4.6, 7.4, srgb(182, 122, 92)), (7.4, u1, srgb(206, 206, 206))):
        p = [n.p(a, yb, d1), n.p(b, yb, d1), n.p(b, ya, d0), n.p(a, ya, d0)]; T("CORR", p, c, UP, n.u); T("CORR", [q - UP * .03 for q in p], mul(c, .5), -UP, n.u)
    for d, v, h in ((d1 - .09, yb - .30, .24), (d0 + .03, ya - .30, .24)): n.b("WOOD", u0, u1, v, v + h, d, d + .06, TIMBER, bottom=True); n.q("WOOD", u0, u1, v, v + h, d, TIMBER, back=True)
    us = [u0 + .05 + (u1 - u0 - .25) * i / 4 for i in range(5)]
    for i, u in enumerate(us):
        for d, t in ((d1 - .10, yb), (d0 + .04, ya)):
            if d < 2 and i in (1, 3): continue
            b = g(u, d); box("WOOD", n.p(u + .07, (b + t - .28) / 2, d), (.12, t - .28 - b, .12), TIMBER, skip="tb"); mark("POLE", n.p(u + .07, b, d), None, (.14, 2.4, .14))
        if i < 4: box("WOOD", n.p(u + .44, yb - .62, d1 - .10), (.09, 1.02, .07), TIMBER, R=np.c_[n.u * .707 + UP * .707, UP * .707 - n.u * .707, n.n])
    for a, b in zip(us, us[1:]):                        # kerb-side rail with a drinks ledge, stools facing the street
        v = g((a + b) / 2, d1); n.b("WOOD", a + .14, b + .01, v + .12, v + .82, d1 - .12, d1 - .08, TIMBER, ends=False); n.q("WOOD", a + .14, b + .01, v + .12, v + .82, d1 - .12, mul(TIMBER, .9), back=True); n.b("WOOD", a + .14, b + .01, v + .98, v + 1.03, d1 - .42, d1 - .06, OAK, bottom=True); solid(n, a + .14, b, v, v + 1.03, d1 - .42, d1 - .06, "PROP")
    for u in (-1.9, .2, 2.2, 4.4, 6.6): stool(n, u, -(d1 - .66), g(u, d1 - .66), (RED, TEAL, AMBER)[int(u * 3) % 3], GREYST, .68)
    bulbs([n.p(u0 + (u1 - u0) * i / 6, yb - .05 - .07 * (i % 2), (d0 + d1) / 2) for i in range(7)])


# ------------------------------------------------------------------------------------------------ 3320: Laughing Planet, red brick with cream quoins
def build_3320():
    global OBJ
    OBJ = "Belmont33_Row3300"; B, F = B3320, F20; n, w, s, e = walls_of(B); L = n.L; lo = F - .28; head, top, roofy = F + 3.62, F + 8.45, F + 7.9
    low = [(.78, 1.96, lo, head), (2.62, 6.52, lo, head), (7.18, 11.34, lo, head)]; up = [(u - .84, u + .84, F + 5.02, F + 7.14) for u in (2.05, 5.72, 9.30)]
    n.skin("BRED", 0, L, lo, head, low); n.skin("BRED", 0, L, head, top - .55, up)
    for a, b in ((.06, .72), (2.02, 2.56), (6.56, 7.14), (11.38, 11.94)): S("PIERQ", n.r(a, b, lo + .02, head, .012))                                                   # cream and red checker piers
    for v, h, r in ((head + .04, .26, "DENT"), (F + 4.68, .10, "DENT"), (top - 1.02, .26, "DENT")):
        for i in range(3): S(r, n.r(L * i / 3, L * (i + 1) / 3, v, v + h, .03 if h > .2 else .012), sub=(0, 0, 1, 1) if h > .2 else (0, .35, 1, .62))
    n.b("PAINT", 0, L, head + .34, head + .42, 0, .14, mul(MAROON, .8), bottom=True); n.b("PAINT", 0, L, F + 4.22, F + 4.28, 0, .05, BLACK); n.run("BRED", [(0, top - .72), (.10, top - .66), (.10, top - .40), (.20, top - .32), (.20, top)], 0, 0, mul(WHITE, .85)); endcap(n, "BRED", [(0, top - .72), (.10, top - .66), (.10, top - .40), (.20, top - .32), (.20, top)], 0, mul(WHITE, .85)); endcap(n, "BRED", [(0, top - .72), (.10, top - .66), (.10, top - .40), (.20, top - .32), (.20, top)], 1, mul(WHITE, .85))
    for i, h in enumerate(up):
        apt(n, h, i * 3 + 1, ((h[0] + h[1]) / 2,), (F + 6.0,), BLACK, .16, "BRED", mul(WHITE, .9)); n.b("PAINT", h[0] - .08, h[1] + .08, h[2] - .12, h[2], 0, .07, MAROON, bottom=True)
        for a in (h[0] - .24, h[1]): S("QUOIN", n.r(a, a + .24, h[2], F + 6.08, .012)); S("QUOIN", n.r(a, a + .24, F + 6.08, h[3] + .02, .012))
    # navy fronts: PATIO window with fixed transoms, and the four-panel sliding front
    for a, b, us in ((2.62, 6.52, (3.60, 4.57, 5.54)), (7.18, 11.34, (8.22, 9.26, 10.30))):
        fl = F + .14; n.reveal("PAINT", (a, b, lo, head), .14, NAVY, sill=False); n.q("PAINT", a, b, F + 2.44, F + 2.66, -.13, NAVY)
        frame(n, (a, b, F + 2.66, head), -.14, us, (), NAVY, .12, both=True)
        if a < 3: frame(n, (3.72, b, F + .42, F + 2.44), -.14, (5.12,), (), NAVY, .10, both=True); n.q("PANEL", 3.72, b, lo, F + .42, -.12, NAVY); n.q("PLASTER", 3.72, b, F, F + .42, -.22, NAVY, back=True)
        else: frame(n, (a, b, F + .16, F + 2.44), -.14, us, (), BLACK, .07, both=True); n.q("PAINT", a, b, lo, F + .16, -.12, NAVY)
    d = (2.72, 3.64); frame(n, (2.62, 3.72, F, F + 2.44), -.14, (), (), NAVY, .08, door=(*d, F + 2.34), both=True); leaf(n, d[0] + .03, -.14, .88, F, NAVY, 2.28); DOORS.append(("Laughing Planet", n, 3.18, F, 2.4))
    g = lambda u, dd, y=None: V(n.xz(u, dd)[0], walk(*n.xz(u, dd)) + .012 if y is None else y, n.xz(u, dd)[1]); p = [g(2.62, .0), g(3.72, .0), g(3.72, -.16, F), g(2.62, -.16, F)]; T("FLAG", p, WHITE, UP, n.u); slab4("FLOOR", *p, lap=.06)
    # stair door to the flats
    n.reveal("PAINT", low[0], .30, NAVY, sill=False); shut(n, .86, 1.88, F + .02, F + 2.16, -.30, NAVY); n.q("PAINT", .78, 1.96, F + 2.16, F + 2.42, -.29, NAVY); frame(n, (.78, 1.96, F + 2.42, head), -.30, (), (), NAVY, .09); S("STAIR", n.r(.78, 1.96, F + 2.3, head, -.55), sub=(0, .55, 1, 1)); T("FLAG", [g(.78, 0), g(1.96, 0), g(1.96, -.30, F + .02), g(.78, -.30, F + .02)], WHITE, UP, n.u); tube("PAINT", n.p(1.37, F + 3.4, -.02), n.p(1.37, F + 3.16, .12), .05, .09, 6, GALV)
    front_solids(n, [d], F + 2.40, top)
    # party and rear walls, parapet, roof
    sh = [(u, u + 1.1, F + v, F + v + 1.7) for u in (1.6, 5.4, 9.2) for v in (4.9,)]; s.skin("BRED", 0, L, lo, top, sh, 0, mul(WHITE, .85)); w.q("BRED", 0, w.L, F12 + 4.5, top, 0, mul(WHITE, .9)); e.q("BRED", 0, e.L, F26 + 3.9, top, 0, mul(WHITE, .9)); s.b("PAINT", 3.4, 4.4, F + .05, F + 2.15, 0, .05, NAVY)
    for i, h in enumerate(sh): apt(s, h, i + 2, (), (h[2] + .85,), OFFWHITE, .12, "BRED")
    for q in (n, w, s, e): coping(q, top, back=roofy, bc=srgb(90, 92, 96), out=.22 if q is n else .04)
    for q in (w, s, e): solid(q, 0, q.L, Y_SKIRT, top, -.30, .02)
    roof(B, roofy, srgb(84, 86, 92)); skirt(B, lo + .02); [vent(-636.0, z, roofy, .9, .7, .6, OFFWHITE, True) for z in (-630.4, -624.6)]; pipe(-639.0, -630.6, roofy, .4, .12); pipe(-635.4, -628.2, roofy); tube("METAL", (-641.0, roofy + .45, -623.0), (-636.9, roofy + .45, -622.9), .19, .19, 7, GALV, True, None, True)
    OBJ = "Belmont33_Signage"; decal("PATIO", n, 3.95, 5.05, F + 1.66, F + 1.94, -.20); decal("RND", n, 5.70, 6.38, F + 2.80, F + 3.48, -.12); blade(n, 6.86, F + 2.12, F + 3.22, .14, .50, "BLADE"); decal("N3320", n, 1.18, 1.56, F + 2.20, F + 2.39, -.28); decal("TRAIL", n, 8.55, 9.15, F + 2.05, F + 2.65, .30)
    u = 9.02; tube("METAL", n.p(u, F + 3.18, .04), n.p(u, F + 4.66, .95), .016, .016, 4, CHROME)     # the flag on its staff
    for s_ in (1, -1): q = [n.p(u, F + 3.66, .36), n.p(u + .72, F + 3.00, .46), n.p(u + .78, F + 3.92, .98), n.p(u, F + 4.60, .92)]; S("OFLAG", q if s_ > 0 else [q[i] for i in (1, 0, 3, 2)])
    tube("PAINT", n.p(8.85, F + 2.12, .30), n.p(8.85, F + 2.30, .30), .10, .17, 7, OFFWHITE, True, None, True); [tube("STEEL", n.p(8.85 + a, F + 2.30, .30), n.p(8.85, F + 2.86, .30), .005, .005, 3, BLACK) for a in (-.14, .14)]; tube("STEEL", n.p(8.85, F + 2.86, .30), n.p(8.85, F + 2.90, 0), .008, .008, 3, BLACK)
    OBJ = "Belmont33_Interior"; c = F + 3.56; k = room(n, 2.10, 11.7, .18, 7.0, F, c, "FLOORC", srgb(236, 196, 92), srgb(206, 170, 140), srgb(206, 120, 70)); S("LPMENU", k.r(.3, k.L - .6, F + 1.02, F + 3.45, .02)); k.q("SUBWAY", 0, k.L, F, F + 1.02, .02, srgb(150, 210, 190))
    counter(n, 4.0, 10.2, 4.7, .75, F, 1.05, "SUBWAY", srgb(70, 170, 120), OAK); S("COOKIE", n.r(7.4, 9.0, F + 1.12, F + 1.52, -4.95), sub=(0, 0, .5, .4)); glass(n.r(7.3, 9.1, F + 1.10, F + 1.56, -4.72), n.n); box("PAINT", n.p(5.0, F + 1.28, -4.95), (.34, .30, .26), BLACK, yaw_of(n))
    for i, (u, col) in enumerate(((7.25, LIME), (9.05, AMBER))): booth(n, u, .55, 2.0, F, col, -1); booth(n, u + 1.20, .55, 2.0, F, col, 1); n.b("PAINT", u + .56, u + 1.14, F + .70, F + .74, -2.0, -.55, RED if i else OAK, bottom=True); tube("METAL", n.p(u + .85, F, -1.3), n.p(u + .85, F + .70, -1.3), .04, .04, 4, CHROME)
    set2(n, 5.3, 1.9, F, AMBER, GREEN, GREEN)
    for i, u in enumerate((3.2, 5.3, 7.9, 9.9)): pendant(n.p(u, F + 2.45, -3.3 if i % 2 else -2.2), c, (RED, AMBER, GREEN)[i % 3], .22, "warm")
    for i, (u, col) in enumerate(((8.1, GREEN), (9.9, TEAL))):                                       # a toy dinosaur on each booth table
        p = n.p(u, F + .74, -1.1); tube("PAINT", p + UP * .05 - n.u * .09, p + UP * .08 + n.u * .05, .02, .04, 5, col); tube("PAINT", p + UP * .08 + n.u * .05, p + UP * .20 + n.u * .10, .03, .018, 5, col, True)
        for a in (-.03, .04): tube("PAINT", p + n.u * a, p + n.u * a + UP * .06, .012, .012, 3, col)


# ------------------------------------------------------------------------------------------------ 3326-3330: Bar Loon and the pizza counter
def loon_profile(L):
    """Stepped parapet: raised shoulders at both ends and a long low run between them."""
    a = [(0, 5.72), (2.55, 5.72), (2.62, 5.50), (2.95, 5.38), (3.35, 5.18), (4.3, 5.00)]; return a + [(L - u, v) for u, v in reversed(a)]


def build_3326():
    global OBJ
    OBJ = "Belmont33_Row3326"; B, F = B3326, F26; n, w, s, e = walls_of(B); L = n.L; lo = F - .28; head, mid, roofy = F + 3.55, F + 4.90, F + 4.35; P = loon_profile(L)
    hs = [(1.05, 7.35, lo, head), (7.92, 14.72, lo, head)]; n.skin("BTAN", 0, L, lo, mid, hs)
    for (a, va), (b, vb) in zip(P, P[1:]):
        T("BTAN", [n.p(a, mid), n.p(b, mid), n.p(b, F + vb), n.p(a, F + va)], WHITE, n.n); d = (.05, -.28); T("PAINT", [n.p(a, F + va - .09, d[0]), n.p(b, F + vb - .09, d[0]), n.p(b, F + vb + .02, d[0]), n.p(a, F + va + .02, d[0])], TRIMG, n.n)
        T("PAINT", [n.p(a, F + va + .02, d[0]), n.p(b, F + vb + .02, d[0]), n.p(b, F + vb + .02, d[1]), n.p(a, F + va + .02, d[1])], TRIMG, UP); T("STUCCO", [n.p(a, roofy, d[1]), n.p(b, roofy, d[1]), n.p(b, F + vb + .02, d[1]), n.p(a, F + va + .02, d[1])], OFFWHITE, -n.n)
    for a, b, v0, v1 in ((.9, L - .9, head + .02, head + .27), (.66, .82, lo, F + 5.5), (L - .82, L - .66, lo, F + 5.5)):
        n.q("BTAN", a, b, v0, v1, .014, srgb(178, 130, 124))                       # darker soldier course and pier stripes
    for uc in (1.62, L - 1.62): n.b("BTAN", uc - .36, uc + .36, F + 4.30, F + 5.02, 0, .025, srgb(168, 120, 116), bottom=True); n.q("STUCCO", uc - .23, uc + .23, F + 4.43, F + 4.89, .034, srgb(176, 172, 164))
    for uc in (4.4, L - 4.4): n.q("BTAN", uc - .2, uc + .2, F + 4.32, F + 4.74, .012, srgb(190, 140, 126))
    tr = F + 2.72                                       # sage frame: transom band over two splayed windows and a recessed door
    for i, (a, b) in enumerate(((1.05, 7.35), (7.92, 14.72))):
        m = (a + b) / 2; n.reveal("PAINT", (a, b, lo, head), .10, SAGE, sill=False); k = 6; frame(n, (a + .10, b - .10, tr + .06, head - .08), -.10, [a + (b - a) * j / k for j in range(1, k)], (), FIR, .07, mat="WOOD"); n.b("PAINT", a, b, tr - .12, tr + .06, -.12, .03, SAGE, bottom=True); n.q("PAINT", a, b, head - .08, head, -.09, SAGE)
        da, db = (m - .98, m + .98); rc = .95; soff = tr - .12
        for p0, p1 in (((a + .06, -.10), (da - .55, -.10)), ((da - .55, -.10), (da, -rc)), ((db, -rc), (db + .55, -.10)), ((db + .55, -.10), (b - .06, -.10))):
            q = Wall(n.xz(*p0), n.xz(*p1)); q.q("PANEL", 0, q.L, lo, F + .52, 0, SAGE); q.q("PLASTER", 0, q.L, F, F + .52, -.06, SAGE, back=True); q.b("PAINT", 0, q.L, F + .52, F + .58, -.06, .04, SAGE, ends=False); frame(q, (0, q.L, F + .58, soff), -.02, (), (), FIR, .08, both=True, mat="WOOD"); solid(q, 0, q.L, Y_SKIRT, soff, -.10, .03)
        g = lambda u, d, y=None: V(n.xz(u, d)[0], walk(*n.xz(u, d)) + .012 if y is None else y, n.xz(u, d)[1]); p = [g(da - .58, 0), g(db + .58, 0), g(db, -rc, F), g(da, -rc, F)]; T("FLAG", p, WHITE, UP, n.u); slab4("FLOOR", g(da - .1, 0), g(db + .1, 0), g(db + .1, -rc, F), g(da - .1, -rc, F), lap=.08); level(n, "PAINT", da - .55, db + .55, -.10, -rc, soff, mul(SAGE, .8), False)
        frame(n, (da, db, F, soff), -rc, (da + .08, db - .08), (F + 2.16,), FIR, .10, door=(da + .08, db - .08, F + 2.16), both=True, mat="WOOD"); [leaf(n, h_, -rc, .86, F, FIR, 2.12, True, BRASS) for h_ in (da + .11, db - .11)]; solid(n, da, db, F + 2.2, soff, -rc - .08, -rc + .04)
        DOORS.append((("New York pizza", "Bar Loon")[i], n, m, F, rc + 2.0)); E("warm", [n.p(m + .08 * math.cos(t), soff - .008, -.5 + .08 * math.sin(t)) for t in np.arange(6) * math.pi / 3], -UP)
    front_solids(n, [hs[0][:2], hs[1][:2]], tr - .10, F + 5.0)
    e.q("STUCCO", 0, e.L, lo, F + 5.1, 0, srgb(74, 78, 86)); s.q("STUCCO", 0, s.L, lo, F + 4.8, 0, srgb(150, 146, 138)); s.b("PAINT", 11.2, 12.2, F + .05, F + 2.15, 0, .05, TRIMG)
    coping(e, F + 5.1, back=roofy); coping(s, F + 4.8, back=roofy)
    for q in (w, s, e): solid(q, 0, q.L, Y_SKIRT, F + 4.8, -.30, .02)
    roof(B, roofy, OFFWHITE, .02); skirt(B, lo + .02); [vent(x, z, roofy, .6, .6, .55, GALV, k) for x, z, k in ((-624.6, -627.6, True), (-617.2, -633.6, False), (-626.0, -625.8, False), (-616.6, -626.0, True))]; pipe(-626.2, -633.6, roofy, .7); tube("METAL", (-616.0, roofy + .2, -634.6), (-622.2, roofy + .2, -624.8), .05, .05, 4, GALV)
    # roof sign: cabinet square to the street on a raked steel frame
    OBJ = "Belmont33_Signage"; u = 12.0; v0, v1 = F + 5.78, F + 7.16; blade(n, u, v0, v1, -.35, 1.72, "LOONS", .30, srgb(58, 54, 54), False)
    for o in (-.10, .10):
        for a, b in (((-.55, 4.3), (-.20, 7.0)), ((-.20, 7.0), (-2.6, 4.35)), ((-.35, 6.1), (-1.5, 4.35)), ((-.28, 6.5), (-1.55, 5.65)), ((1.0, 5.78), (-.2, 4.95))): tube("STEEL", n.p(u + o, F + a[1], a[0]), n.p(u + o, F + b[1], b[0]), .035, .035, 4, srgb(90, 78, 72))
    for uc in (2.4, 6.6, 10.6, 13.6): gooseneck(n, uc, F + 4.02, srgb(92, 92, 96), .60)
    for a, b, r in ((11.95 + .62, 14.3, "LOONG"), (8.35, 10.05, "LOONG")): decal(r, n, a + .1, a + 1.5, F + 1.72, F + 2.12, -.11)
    decal("N3326", n, 11.05, 11.60, F + 2.28, F + 2.55, -.92); decal("N3330", n, 3.95, 4.45, F + 2.28, F + 2.53, -.92); S("OPEN", n.r(1.7, 2.4, F + 1.85, F + 2.2, -.28)); S("PIZS", n.r(5.55, 6.75, F + 1.55, F + 2.15, -.22))
    for a, b in ((8.05, 9.72), (12.90, 14.60)): S("CURT", n.r(a, b, F + .62, F + 1.56, -.24))
    x, z = n.xz(14.45, .30); S("HANG", n.r(14.05, 14.85, F + 1.55, F + 2.35, .28)); S("HANG", [n.p(14.45, F + 1.55, -.08), n.p(14.45, F + 1.55, .66), n.p(14.45, F + 2.35, .66), n.p(14.45, F + 2.35, -.08)]); tube("STEEL", n.p(14.45, F + 2.2, .28), n.p(14.45, F + 2.72, 0), .008, .008, 3, BLACK)
    for a in (L - .55, L - .30): tube("METAL", n.p(a, F - .2, .10), n.p(a, F + .42, .10), .05, .05, 5, GALV, True)                                                       # gas risers by the west pier
    rooms_3326(n, F)


def rooms_3326(n, F):
    """Bar Loon: marble bar, red-stained back bar to the ceiling, board-marked wall. Next door a pizza counter."""
    global OBJ
    OBJ = "Belmont33_Interior"; c = F + 3.50; k = room(n, 7.75, 15.35, .16, 7.6, F, c, "FLOORW", srgb(150, 136, 120), srgb(120, 88, 66), srgb(216, 208, 196)); S("LOONBAR", k.r(.5, 6.9, F + .95, F + 3.45, .03)); k.q("WALNUT", .2, k.L, F, F + .95, .02, srgb(110, 50, 34))
    counter(n, 8.4, 13.6, 5.3, .65, F, 1.08, "WALNUT", srgb(118, 54, 36), srgb(224, 222, 220)); [stool(n, 9.0 + 1.0 * i, 4.95, F, srgb(96, 40, 30), BRASS) for i in range(5)]; solid(n, 8.6, 13.4, F, F + .8, -5.15, -4.75, "PROP")
    for i in range(3): u = 9.4 + 1.5 * i; tube("PAINT", n.p(u, F + 1.13, -5.6), n.p(u, F + 1.36, -5.6), .038, .034, 5, (GREEN, AMBER, MAROON)[i % 3]); tube("PAINT", n.p(u, F + 1.36, -5.6), n.p(u, F + 1.46, -5.6), .014, .012, 4, BRASS)
    for i in range(4): pendant(n.p(9.1 + 1.3 * i, F + 2.3, -5.2), c, BRASS, .14, "amber")
    for u, d in ((8.9, 1.5), (14.1, 2.6)): set2(n, u, d, F, srgb(96, 58, 40), WAL, MAROON, .30)
    for u in (9.0, 13.9): pendant(n.p(u, F + 2.15, -2.3), c, MAROON, .22, "amber")
    for i, v in enumerate((1.3, 3.3)): S(f"ART{i}", [n.p(15.33, F + 1.3, -v), n.p(15.33, F + 1.3, -v - 1.1), n.p(15.33, F + 2.2, -v - 1.1), n.p(15.33, F + 2.2, -v)][::-1], sub=(1, 1, 0, 0))
    k = room(n, .45, 7.60, .16, 6.0, F, c, "FLOORC", srgb(236, 226, 206), srgb(176, 150, 130)); S("PIZZA", k.r(.6, 5.6, F + 1.0, F + 3.4, .02)); k.q("SUBWAY", 0, k.L, F, F + 1.0, .02, srgb(226, 226, 222))
    counter(n, 1.5, 6.3, 3.7, .7, F, 1.02, "SUBWAY", srgb(206, 50, 44), CHROME)
    for i in range(4): x, y, z = n.p(2.0 + 1.1 * i, F + 1.10, -4.0); tube("PAINT", (x, y, z), (x, y + .025, z), .24, .24, 9, srgb(206, 130, 60), False); E(("orange", "amber")[i % 2], [(x + .215 * math.cos(a), y + .03, z + .215 * math.sin(a)) for a in -np.arange(9) * 2 * math.pi / 9], UP)
    glass(n.r(1.6, 6.2, F + 1.06, F + 1.50, -3.72), n.n); [pendant(n.p(u, F + 2.3, -3.6), c, RED, .18) for u in (2.3, 3.9, 5.5)]; set2(n, 1.9, 1.5, F, OFFWHITE, RED, RED)


# ------------------------------------------------------------------------------------------------ 3336: Annam VL under two floors of flats
def build_3336():
    global OBJ
    OBJ = "Belmont33_Row3326"; B, F = B3336, F36; n, w, s, e = walls_of(B); L = n.L; lo = F - .28; head, belt, top, roofy = F + 4.12, F + 4.70, F + 10.35, F + 9.85
    lv = (F + 5.20, F + 8.02); up = [(u - 1.12, u + 1.12, v, v + 1.72) for u in (1.95, 5.35) for v in lv]
    n.skin("BPNT", 0, L, lo, belt, [(.28, 6.66, lo, head)], 0, CHARB); n.skin("LAP", 0, L, belt + .05, top, up, -.06, TAUPE); n.b("PAINT", 0, L, belt, belt + .06, -.08, .02, BLACK)
    for i, h in enumerate(up): apt(n, h, i + 1, ((h[0] + h[1]) / 2,), (h[2] + .98,), TAUPEW, .16); casing(n, h, .12, TAUPEW, .03); n.reveal("PAINT", h, .16, TAUPEW)
    # brown steel frame: spandrels at 2.5 and 3.0 m, high lights with a louvre, sliding hatch in the east bay
    n.reveal("BPNT", (.28, 6.66, lo, head), .12, CHARB, sill=False)
    for a, b in ((.28, .46), (3.30, 3.62), (6.52, 6.66)): n.b("PAINT", a, b, lo, head, -.12, .02, BRONZE, top=False)
    for a, b in ((.46, 3.30), (3.62, 6.52)):
        for v0, v1 in ((2.34, 2.62), (2.92, 3.14)): n.b("PAINT", a, b, F + v0, F + v1, -.12, -.03, BRONZE, bottom=True)
        t = (b - a) / 3; frame(n, (a, b, F + 2.62, F + 2.92), -.10, (a + t, a + 2 * t), (), BLACK, .04); k = (b - a) / 4; frame(n, (a, b, F + 3.14, head), -.10, (a + k, a + 2 * k, a + 3 * k), (), BLACK, .05)
    n.q("PAINT", 5.84, 6.46, F + 3.2, head - .06, -.09, TAUPEW); [n.b("PAINT", 5.9, 6.4, F + 3.28 + .11 * i, F + 3.32 + .11 * i, -.09, -.06, BRONZE, ends=False) for i in range(7)]
    frame(n, (.46, 3.30, F + 1.06, F + 2.34), -.10, (1.88,), (), BLACK, .09, both=True); frame(n, (.46, 3.30, F + .05, F + 1.0), -.10, (1.88,), (), BLACK, .06, both=True); n.q("PAINT", .46, 3.30, lo, F + .06, -.09, BLACK)
    frame(n, (5.56, 6.52, F + .05, F + 2.34), -.10, (), (), BLACK, .06, both=True); n.q("PAINT", 5.50, 6.52, lo, F + .06, -.09, BLACK); d = (3.66, 5.50); frame(n, (3.62, 5.56, F, F + 2.34), -.10, (), (), BLACK, .05, door=(*d, F + 2.28), both=True); [leaf(n, u, -.10, .88, F, BLACK, 2.24) for u in (d[0] + .02, d[1] - .02)]
    g = lambda u, dd, y=None: V(n.xz(u, dd)[0], walk(*n.xz(u, dd)) + .012 if y is None else y, n.xz(u, dd)[1]); p = [g(3.62, 0), g(5.56, 0), g(5.56, -.14, F), g(3.62, -.14, F)]; T("FLAG", p, WHITE, UP, n.u); slab4("FLOOR", *p, lap=.06); DOORS.append(("Annam VL", n, 4.58, F, 2.3)); front_solids(n, [d], F + 2.32, top)
    # the long sides: brick return on the alley, siding above, rows of bronze windows
    wh = [(u, u + 1.25, v, v + 1.5) for u in (3.2, 9.4, 15.6, 21.8) for v in lv]; eh = [(u, u + 1.25, v, v + 1.5) for u in (4.4, 12.6, 20.6) for v in (lv[1],)]; sh = [(u, u + 1.5, v, v + 1.6) for u in (1.0, 4.9) for v in lv]
    w.q("BPNT", 0, 4.0, lo, belt, 0, CHARB); w.q("STUCCO", 4.0, w.L, lo, belt, 0, srgb(112, 108, 102)); w.skin("LAP", 0, w.L, belt, top, wh, 0, TAUPE); e.skin("LAP", 0, e.L, F42 + 3.9, top, eh + [(20.6, 21.85, lv[0] + .4, lv[0] + 1.5)], 0, TAUPE); e.q("LAP", 0, B[3] - B3342[3], lo, F42 + 3.9, 0, TAUPE); s.skin("LAP", 0, L, lo, top, sh, 0, TAUPE)
    apt(e, (20.6, 21.85, lv[0] + .4, lv[0] + 1.5), 2, (), (), TAUPEW, .10, "PAINT", TAUPEW)
    for q, hs in ((w, wh), (e, eh), (s, sh)):
        for i, h in enumerate(hs): apt(q, h, i * 3 + 1, (), (h[2] + .9,), TAUPEW, .10, "PAINT", TAUPEW)
    for q in (n, w, s, e): coping(q, top, back=roofy, out=.06)
    for q in (w, s, e): solid(q, 0, q.L, Y_SKIRT, top, -.25, .02)
    roof(B, roofy, OFFWHITE); skirt(B, lo + .02); vent(-606.9, -633.0, roofy, 1.0, .9, .8, GALV, True); skylight(-606.2, -623.4, roofy, 2.4, .9)
    for i, z in enumerate((-630.6, -628.0, -625.6, -620.6, -617.8, -614.6, -611.8)): vent(-606.9 + .8 * (i % 2), z, roofy, .85, .40, .70, OFFWHITE) if i % 2 else pipe(-607.4, z, roofy, .5)
    OBJ = "Belmont33_Signage"; decal("N3336", n, 4.55, 5.20, F + 2.37, F + 2.60, -.022); decal("PHOB", n, .62, 1.16, F + 1.52, F + 2.06, -.085); decal("ANNAM", n, 2.0, 3.2, F + 2.64, F + 2.90, -.085); decal("ANNAM", n, 5.66, 6.44, F + 1.92, F + 2.14, -.085); decal("GOLDF", n, 5.60, 6.50, F + .12, F + 2.28, -.088)
    for u, s_ in ((3.70, 1), (5.46, -1)):               # half-moon medallions on the open door leaves
        q = Wall(n.xz(u, -.10), n.xz(u, -.98)); S("MOON", q.r(.05, .83, F + .12, F + 2.14, .035)); S("MOON", [q.p(.83, F + .12, -.035), q.p(.05, F + .12, -.035), q.p(.05, F + 2.14, -.035), q.p(.83, F + 2.14, -.035)])
    for u, v in ((.55, 4.92), (6.95, 2.52)): n.b("PAINT", u, u + .26, F + v, F + v + .30, -.06 if v > 4 else 0, .16, TAUPEW, bottom=True); E("warm", [n.p(u + .03, F + v - .004, .02), n.p(u + .23, F + v - .004, .02), n.p(u + .23, F + v - .004, .14), n.p(u + .03, F + v - .004, .14)], -UP)
    S("METER", w.r(.35, .95, F + .5, F + 1.5, .02))
    OBJ = "Belmont33_Interior"; c = F + 4.05; k = room(n, .22, L - .22, .16, 7.4, F, c, "FLOORW", srgb(36, 74, 66), srgb(150, 112, 84), srgb(70, 62, 58)); S("PHO", k.r(.5, 6.5, F + .95, F + 3.6, .02)); k.q("WALNUT", 0, k.L, F, F + .95, .02, WAL)
    counter(n, .8, 3.6, 5.3, .6, F, 1.06, "WALNUT", srgb(40, 90, 80), BRASS); n.b("PAINT", 5.62, 6.5, F, F + .46, -1.15, -.55, srgb(120, 150, 130)); solid(n, 5.62, 6.5, F, F + .46, -1.15, -.55, "PROP"); set2(n, 1.5, 1.5, F, WAL, BLACK, srgb(40, 90, 80)); set2(n, 6.1, 3.6, F, WAL, BLACK, srgb(40, 90, 80))
    for i, (u, d, r) in enumerate(((1.5, 1.6, .26), (3.0, 4.0, .28), (6.0, 2.9, .26), (4.5, 5.0, .22))): x, y, z = n.p(u, F + 2.9 - .2 * (i % 2), -d); tube("PAINT", (x, y + r, z), (x, c, z), .008, .008, 3, BLACK); tube("PAINT", (x, y - r * .7, z), (x, y, z), r * .6, r, 6, sw=("orange", "amber")[i % 2]); tube("PAINT", (x, y, z), (x, y + r * .7, z), r, r * .6, 6, sw=("orange", "amber")[i % 2])
    # alley with its iron gate between Bar Loon and 3336
    OBJ = "Belmont33_Site"; a = Wall((B[0], -636.0), (B3326[1], -636.0)); S("FENCE", a.r(0, a.L, F - .05, F + 2.15, 0)); solid(a, 0, a.L, F - .3, F + 2.2, -.05, .05); g0 = F - .06; flat("FLAG", B3326[1], B[0], -636.3, B3326[3], g0, mul(WHITE, .8)); floor_mark(B3326[1], B[0], ZF, B3326[3], g0); p = [V(B3326[1], walk(B3326[1], ZF) + .012, ZF), V(B[0], walk(B[0], ZF) + .012, ZF), V(B[0], g0, -636.3), V(B3326[1], g0, -636.3)]; T("FLAG", p, WHITE, UP)
    b = Wall((B[0], B3326[3]), (B3326[1], B3326[3])); b.q("LAP", 0, b.L, g0 - .2, F + 2.4, 0, TAUPE); solid(b, 0, b.L, g0 - .2, F + 2.4, -.08, .04)
    for k_, cc in ((0, srgb(50, 90, 60)), (1, srgb(40, 70, 130))): box("PAINT", (-612.7, g0 + .55, -629.6 + 1.0 * k_), (.62, 1.1, .68), cc, skip="b"); mark("PROP", (-612.7, g0 + .55, -629.6 + 1.0 * k_), None, (.62, 1.1, .68))


# ------------------------------------------------------------------------------------------------ 3342-3348: Bangkok Belly and Sugar Hill (ortho; front interpreted)
def build_3342():
    global OBJ
    OBJ = "Belmont33_Row3348"; B, F = B3342, F42; n, w, s, e = walls_of(B); L = n.L; lo = F - .28; head, top, roofy = F + 3.15, F + 5.05, F + 4.55; GRN, DK = srgb(48, 74, 68), srgb(84, 72, 66)
    sug = [(.50, 2.50, lo, head), (2.72, 4.00, lo, head), (4.22, 6.22, lo, head)]; thai = [(6.92, 9.00, lo, head), (9.20, 10.40, lo, head), (10.60, 12.66, lo, head)]; M = 6.57
    n.skin("BPNT", 0, M, lo, top - .3, sug, 0, GRN); n.skin("BPNT", M, L, lo, top - .3, thai, 0, DK); n.run("PAINT", [(0, top - .34), (.10, top - .26), (.10, top - .1), (.16, top)], 0, 1, BLACK); endcap(n, "PAINT", [(0, top - .34), (.10, top - .26), (.10, top - .1), (.16, top)], 0, BLACK); endcap(n, "PAINT", [(0, top - .34), (.10, top - .26), (.10, top - .1), (.16, top)], 1, BLACK); n.b("PAINT", M - .12, M + .12, lo, top - .3, 0, .06, BLACK, top=False)
    for hs, c, nm, dr in ((sug, BLACK, "Sugar Hill", (2.84, 3.88)), (thai, MAROON, "Bangkok Belly", (9.30, 10.30))):
        for h in (hs[0], hs[2]): window(n, (h[0], h[1], F + .55, head), F, ((h[0] + h[1]) / 2,), (F + 2.5,), c, rc=c, kick="PANEL", kc=c)
        entry(n, nm, *hs[1][:2], F, head, .80, dr, c, rc=c)
    front_solids(n, [sug[1][:2], thai[1][:2]], head, top); e.q("STUCCO", 0, e.L, lo, top, 0, srgb(150, 146, 140)); s.q("STUCCO", 0, L, lo, top, 0, srgb(150, 146, 140)); [s.b("PAINT", u, u + 1.0, F + .05, F + 2.15, 0, .05, BLACK) for u in (2.4, 9.0)]
    for q in (n, s, e): coping(q, top, back=roofy, out=.17 if q is n else .04)
    for q in (w, s, e): solid(q, 0, q.L, Y_SKIRT, top, -.28, .02)
    roof(B, roofy, OFFWHITE, .02); skirt(B, lo + .02); vent(-602.6, -634.4, roofy, .8, .8, .6, GALV, True); vent(-598.1, -618.6, roofy, 4.9, 2.9, 1.3, OFFWHITE)
    for z0, z1 in ((-632.5, -627.0), (-626.6, -622.5)):  # the two grey monitor roofs on the ortho, glazed to the north
        x0, x1 = -601.9, -594.0; y0, y1 = roofy + .25, roofy + 1.35; q = Wall((x1, z0), (x0, z0)); q.q("PAINT", 0, q.L, roofy - .05, y0 + .05, 0, GREYST); frame(q, (0, q.L, y0, y1), 0, [q.L * i / 5 for i in range(1, 5)], (), GREYST, .07, "BR_GlassTint"); E("cream", q.r(.1, q.L - .1, y0 + .05, y1 - .05, -.12), col=mul(WHITE, .5)); T("SHINGLE", [(x0, y1, z0), (x1, y1, z0), (x1, y0, z1), (x0, y0, z1)], srgb(206, 210, 214), UP)
        for x, o in ((x0, -1), (x1, 1)): T("PAINT", [(x, roofy - .05, z0), (x, y1, z0), (x, y0, z1), (x, roofy - .05, z1)], GREYST, (o, 0, 0))
        T("PAINT", [(x0, roofy - .05, z1), (x1, roofy - .05, z1), (x1, y0, z1), (x0, y0, z1)], GREYST, (0, 0, 1))
    OBJ = "Belmont33_Signage"; board("SUGS", n, 1.55, 5.15, F + 3.42, F + 4.26); board("THAIS", n, 8.0, 11.6, F + 3.42, F + 4.26, col=MAROON); decal("N3348", n, 3.16, 3.56, F + 2.56, F + 2.76, -.76); S("OPEN", n.r(7.2, 7.9, F + 1.75, F + 2.1, -.26))
    for u in (.95, 5.75, 7.3, 12.3): gooseneck(n, u, F + 3.72, BLACK, .5)
    OBJ = "Belmont33_Interior"; c = F + 3.10; k = room(n, .30, M - .1, .16, 6.6, F, c, "FLOORW", srgb(84, 46, 70), srgb(110, 80, 66), srgb(70, 50, 60)); S("SUGAR", k.r(.3, 5.9, F + .9, F + 3.0, .02)); k.q("WALNUT", 0, k.L, F, F + .9, .02, WAL)
    counter(n, .9, 5.4, 4.5, .6, F, 1.06, "WALNUT", srgb(110, 60, 50), BRASS); [stool(n, 1.5 + 1.2 * i, 4.15, F, srgb(170, 60, 90), BRASS) for i in range(3)]; solid(n, 1.2, 4.4, F, F + .8, -4.33, -3.97, "PROP"); [pendant(n.p(1.5 + 1.5 * i, F + 2.15, -4.4), c, BRASS, .15, "pink") for i in range(3)]; booth(n, .55, .6, 2.4, F, srgb(150, 44, 76), -1); table(*n.xz(1.55, -1.5), F, .30, BRASS); set2(n, 5.3, 1.7, F, BRASS, BLACK, srgb(150, 44, 76), .28)
    k = room(n, M + .1, L - .25, .16, 6.6, F, c, "FLOORC", srgb(230, 164, 64), srgb(186, 120, 84), srgb(206, 176, 130)); S("THAI", k.r(.3, 5.8, F + .9, F + 3.0, .02)); k.q("WALNUT", 0, k.L, F, F + .9, .02, srgb(150, 60, 40)); counter(n, 7.4, 11.2, 4.6, .6, F, 1.04, "WALNUT", srgb(170, 70, 44), OAK)
    for u, d in ((8.3, 1.7),): set2(n, u, d, F, OAK, MAROON, MAROON, .32)
    for i, u in enumerate((7.9, 9.8, 11.7)): pendant(n.p(u, F + 2.15, -3.2), c, (AMBER, RED)[i % 2], .22)


# ------------------------------------------------------------------------------------------------ 3352-3356: Aalto Lounge and Tantrum Vintage, red painted brick
def build_3356():
    global OBJ
    OBJ = "Belmont33_Row3348"; B, F = B3356, F56; n, w, s, e = walls_of(B); L = n.L; lo = F - .28; head, belt, top, roofy = F + 3.30, F + 4.28, F + 8.30, F + 7.75; v0, v1 = F + 5.18, F + 6.80
    low = [(.55, 3.55, lo, head), (3.90, 5.20, lo, head), (5.55, 8.35, lo, head), (8.80, 9.80, lo, head), (10.10, 11.20, lo, head), (11.45, 13.75, lo, head)]; up = [(u - .48, u + .48, v0, v1) for u in (5.3, 6.9, 8.5, 10.1)]
    n.skin("BPNT", 0, L, lo, belt, low, 0, REDB); n.skin("BPNT", 0, L, belt, top - .5, up, 0, REDB)
    window(n, (.55, 3.55, F + .6, head), F, (2.05,), (F + 2.55,), BLACK, "BPNT", REDB, kick="PANEL", kc=REDT); window(n, (5.55, 8.35, F + .6, head), F, (6.95,), (F + 2.55,), BLACK, "BPNT", REDB, kick="PANEL", kc=REDT); window(n, (11.45, 13.75, F + .6, head), F, (12.6,), (F + 2.55,), CREAM, "BPNT", REDB, kick="PANEL", kc=REDT)
    entry(n, "Aalto Lounge", 3.90, 5.20, F, head, 1.00, (4.02, 5.04), BLACK, "BPNT", REDB); entry(n, "Tantrum Vintage", 10.10, 11.20, F, head, .80, (10.20, 11.10), CREAM, "BPNT", REDB)
    n.reveal("BPNT", low[3], .18, REDB, sill=False); shut(n, 8.80, 9.80, F + .02, F + 2.3, -.18, CREAM); frame(n, (8.80, 9.80, F + 2.3, head), -.18, (), (), CREAM, .09); S("STAIR", n.r(8.8, 9.8, F + 2.2, head, -.42), sub=(0, .55, 1, 1)); n.q("FLAG", 8.8, 9.8, lo, F + .02, -.18); front_solids(n, [low[1][:2], low[4][:2]], head, top)
    eu = lambda z: B[3] - z                             # the side street wall, measured off the photograph
    ew = [(eu(z) - .46, eu(z) + .46, v0, v1) for z in (-634.5, -629.9, -627.4, -622.4, -620.3, -617.4)]; el = [(eu(-634.6) - 1.2, eu(-634.6) + 1.2, lo, head)]; e.skin("BPNT", 0, e.L, lo, belt, el, 0, REDB); e.skin("BPNT", 0, e.L, belt, top - .5, ew, 0, REDB)
    window(e, (*el[0][:2], F + .6, head), F, (eu(-634.6),), (F + 2.55,), BLACK, "BPNT", REDB, kick="PANEL", kc=REDT); e.b("BPNT", eu(-631.9), eu(-631.4), lo, belt - .1, 0, .07, REDB)
    for q, hs in ((n, up), (e, ew)):
        for i, h in enumerate(hs): apt(q, h, i * 3 + (q is e), (), ((v0 + v1) / 2,), CREAM, .11, "BPNT", REDB, t=.085); q.b("PAINT", h[0] - .05, h[1] + .05, v0 - .09, v0, 0, .05, CREAM, bottom=True)
        q.b("BPNT", 0, q.L, belt - .12, belt + .10, 0, .06, REDT, ends=False, bottom=True); q.b("BPNT", 0, q.L, v0 - .30, v0 - .20, 0, .05, mul(REDT, .9), ends=False, bottom=True)
        q.run("PAINT", [(0, top - .95), (.07, top - .90), (.07, top - .60), (.34, top - .48), (.34, top - .34), (.44, top - .24), (.44, top), (-.30, top)], int(q is n), int(q is e), REDT); endcap(q, "PAINT", [(0, top - .95), (.07, top - .90), (.07, top - .60), (.34, top - .48), (.34, top - .34), (.44, top - .24), (.44, top)], int(q is n), REDT); T("STUCCO", [q.p(.3, roofy, -.3), q.p(q.L - .3, roofy, -.3), q.p(q.L - .3, top, -.3), q.p(.3, top, -.3)], OFFWHITE, -q.n)
        k = int(q.L / 1.9); [q.b("PAINT", q.L * (i + .5) / k - .06, q.L * (i + .5) / k + .06, top - .78, top - .50, .07, .28, mul(REDT, .85), top=False, bottom=True) for i in range(k)]
    for q, uc, k in ((e, eu(-624.9), 0), (n, 2.35, 2), (n, 12.1, 0)): bay(q, uc, 1.30, .62, v0, v1, REDB, CREAM, "PAINT", k, F + 4.34, F + 6.98)
    wh = [(u, u + .95, v0, v1) for u in (3.0, 7.0, 15.5, 18.6)]; sh = [(u, u + .95, v0, v1) for u in (1.8, 6.4, 11.2)]; w.skin("BPNT", 0, w.L, lo, top, wh, 0, mul(REDB, .9)); s.skin("BPNT", 0, L, lo, top, sh, 0, mul(REDB, .9)); s.b("PAINT", 4.2, 5.2, F + .05, F + 2.15, 0, .05, BLACK)
    for q, hs in ((w, wh), (s, sh)):
        for i, h in enumerate(hs): apt(q, h, i + 1, (), ((v0 + v1) / 2,), CREAM, .11, "BPNT", REDB)
        coping(q, top, back=roofy); solid(q, 0, q.L, Y_SKIRT, top, -.30, .02)
    solid(e, 0, e.L, Y_SKIRT, top, -.30, .03); roof(B, roofy, OFFWHITE); skirt(B, lo + .02)
    for z in (-621.5, -628.8): box("BPNT", (-574.7, top + .28, z), (.7, 1.15, .9), REDB); box("PAINT", (-574.7, top + .90, z), (.84, .10, 1.04), REDT, skip="")
    for x, z, sx, sz in ((-580.0, -627.3, 1.3, 1.5), (-580.0, -619.6, 1.3, 1.5), (-587.0, -625.0, 1.5, 4.6)): skylight(x, z, roofy, sx, sz)
    pipe(-584.2, -633.0, roofy); pipe(-583.4, -624.0, roofy); pipe(-584.4, -619.0, roofy); [gooseneck(e, eu(z), F + 3.98, GALV, .55) for z in (-621.3, -624.2, -627.3, -630.6)]
    OBJ = "Belmont33_Signage"; word(n, "AALTO", 4.55, F + 3.52, .40, "cream", CREAM, .05, .02, "geo", 2, .16, tol=.03); blade(n, 5.37, F + 1.95, F + 3.05, .18, .73, "AALS"); S("TANT", n.r(11.6, 13.6, F + 3.48, F + 3.98, .02)); decal("N3356", n, 4.36, 4.76, F + 2.62, F + 2.82, -.96); decal("N3352", n, 10.45, 10.85, F + 2.62, F + 2.82, -.76); S("OPEN", n.r(6.0, 6.7, F + 1.7, F + 2.05, -.3))
    # Aalto Lounge: amber light, walnut slats, olive booths, bubble lamps; Tantrum next door
    OBJ = "Belmont33_Interior"; c = F + 3.24; k = room(n, .35, 8.60, .16, 8.0, F, c, "FLOORW", srgb(176, 112, 54), srgb(120, 76, 50), srgb(150, 100, 60)); S("AALTO", k.r(.3, 8.0, F + .95, F + 3.15, .03)); k.q("WALNUT", 0, k.L, F, F + .95, .02, srgb(150, 86, 46))
    counter(n, 3.6, 8.0, 5.7, .6, F, 1.06, "WALNUT", srgb(150, 86, 46), srgb(60, 42, 34)); [stool(n, 4.1 + 1.0 * i, 5.3, F, srgb(198, 110, 40), CHROME) for i in range(4)]; solid(n, 3.8, 7.4, F, F + .8, -5.48, -5.12, "PROP")
    for i in range(3): d = .7 + 1.75 * i; n.b("PAINT", .45, .95, F, F + .44, -d - 1.45, -d, srgb(132, 130, 52)); n.b("PAINT", .38, .46, F, F + 1.0, -d - 1.45, -d, srgb(112, 110, 44)); solid(n, .38, .95, F, F + 1.0, -d - 1.45, -d, "PROP"); x, z = n.xz(1.55, -d - .72); table(x, z, F, .32, srgb(150, 92, 52)); chair(*n.xz(2.25, -d - .72), F, yaw_of(n) - math.pi / 2, srgb(198, 110, 40), srgb(198, 110, 40))
    for d, a in ((1.4, 0), (2.9, 1)): x, z = n.xz(6.9, -d); table(x, z, F, .36, srgb(150, 92, 52)); chair(*n.xz(6.2, -d), F, yaw_of(n) + math.pi / 2, srgb(132, 130, 52), srgb(132, 130, 52)); chair(*n.xz(7.6, -d), F, yaw_of(n) - math.pi / 2, srgb(132, 130, 52), srgb(132, 130, 52))
    for u, d, r in ((1.5, 1.5, .30), (1.5, 3.3, .24), (1.5, 5.0, .30), (6.9, 1.5, .28), (6.9, 3.2, .34), (4.5, 3.6, .26)): bubble(n.p(u, F + 2.35 + .12 * (r < .27), -d), c, r)
    k = room(n, 9.9, L - .25, .16, 5.6, F, c, "FLOORW", srgb(226, 206, 196), srgb(180, 150, 120)); S("VINTAGE", k.r(.1, k.L - .1, F + .05, F + 2.5, .02)); counter(n, 12.2, 13.7, 3.2, .5, F, 1.0, "PANEL", srgb(206, 120, 140), OAK); [pendant(n.p(u, F + 2.3, -1.8), c, srgb(206, 120, 140), .2) for u in (11.0, 12.8)]
    for u in (11.95, 12.9):                             # two dressed forms in the window
        p = n.p(u, F + .05, -.60); cc = (TEAL, AMBER)[u > 12.5]; tube("METAL", p, p + UP * .8, .018, .018, 4, BRASS); tube("CANVAS", p + UP * .62, p + UP * 1.18, .24, .12, 7, cc); tube("CANVAS", p + UP * 1.18, p + UP * 1.52, .12, .17, 7, cc, True)
    passage(n)


def passage(n):
    """Covered way between 3348 and 3356 to Aalto's patio: clear corrugated roof, slatted fir, concrete drums (wweek.com)."""
    global OBJ
    OBJ = "Belmont33_Site"; x0, x1 = B3342[1], B3356[0]; zn, zs = -636.90, -616.0; F = F56; flat("FLAG", x0, x1, zn + .6, zs, F, mul(WHITE, .86)); floor_mark(x0, x1, zn + .55, zs, F); g = lambda x: V(x, walk(x, zn) + .012, zn)
    p = [g(x1), g(x0), V(x0, F, zn + .6), V(x1, F, zn + .6)]; T("FLAG", p, WHITE, UP); slab4("FLOOR", *p, lap=.06); h = Wall((x1, zn + .05), (x0, zn + .05)); h.b("WOOD", 0, h.L, F + 2.42, F + 2.72, -.12, 0, FIR, bottom=True)
    for a, b in ((.02, .14), (h.L - .14, h.L - .02)): h.b("WOOD", a, b, F - .3, F + 2.42, -.12, 0, FIR, top=False); solid(h, a, b, F - .3, F + 2.42, -.12, 0)
    y0, y1 = F + 2.74, F + 3.10; q = [(x0, y0, zs), (x1, y1, zs), (x1, y1, zn + .1), (x0, y0, zn + .1)]; T("CORR", q, srgb(206, 212, 214), UP, (0, 0, 1)); T("CORR", [(a, b - .03, c) for a, b, c in q], srgb(150, 156, 158), -UP, (0, 0, 1))
    for i in range(5): z = zn + 2.4 + 4.3 * i; box("WOOD", ((x0 + x1) / 2, F + 2.62, z), (x1 - x0, .16, .08), FIR, skip="we")
    b = Wall((x1, zs), (x0, zs)); b.q("WOOD", 0, b.L, F, F + .9, 0, FIR); b.q("WOOD", 0, b.L, F + .9, F + 1.8, 0, FIR); b.q("WOOD", 0, b.L, F + 1.8, F + 2.7, 0, FIR); solid(b, 0, b.L, F - .2, F + 2.7, -.10, .03)
    e = Wall((x0, zs), (x0, zn))                         # benches down the west side; e faces east into the passage
    for z in (-631.5, -626.5, -621.5):
        u = zs - z; e.b("WOOD", u - 1.5, u + 1.5, F, F + .44, 0, .52, FIR); e.b("WOOD", u - 1.5, u + 1.5, F + .44, F + 1.3, 0, .05, OAK); solid(e, u - 1.5, u + 1.5, F, F + .9, 0, .52, "PROP"); tube("PAINT", (x0 + .92, F, z + .4), (x0 + .92, F + .46, z + .4), .24, .24, 9, srgb(168, 164, 156), True); mark("PROP", (x0 + .92, F + .23, z + .4), None, (.48, .46, .48))
    bulbs([V(x0 + .5 + 1.6 * (i % 2), F + 2.50, zn + 1.0 + 3.0 * i) for i in range(7)]); DOORS.append(("Aalto patio", n_pass(n), .62, F, 18.0))


def n_pass(n): return Wall((B3356[0], n.o[2]), (B3342[1], n.o[2]))


# ------------------------------------------------------------------------------------------------ 3339-3357 north side: Midnight Society, Meek Building, the Belmont Inn
def build_3357():
    global OBJ
    OBJ = "Belmont33_Inn3357"; B, F = B3357, F57; n, w, s, e = walls_of(B); w_ = s; L = w_.L; lo = F - .36; head, belt, top, roofy = F + 2.90, F + 4.05, F + 7.55, F + 7.05; v0, v1 = F + 4.62, F + 6.42
    low = [(.60, 4.20, lo, head), (4.45, 5.55, lo, head), (5.80, 8.20, lo, head), (8.55, 9.65, lo, head), (9.95, 12.30, lo, head), (12.95, 14.55, lo, head), (14.55, 15.85, lo, head), (15.85, 17.55, lo, head),
           (18.20, 19.75, lo, head), (20.35, 23.20, lo, head), (23.50, 24.75, lo, head), (25.05, 29.35, lo, head)]
    up = [(u - 1.05, u + 1.05, v0, v1) for u in (2.1, 6.5, 11.0, 15.55, 20.0, 24.4, 28.3)]
    w_.skin("PAINT", 0, 17.65, lo, head + .3, low[:8], 0, BLACK); w_.skin("BORG", 17.65, L, lo, head + .3, low[8:], 0); w_.skin("BORG", 0, L, head + .3, top - .25, up)
    for v in (belt, belt + .16, v0 - .14, v1 + .55): w_.b("BORG", 0, L, v, v + .07, 0, .035, srgb(206, 160, 140), ends=False, bottom=True)                              # raised courses
    for a, b in ((.02, .56), (17.68, 18.14), (19.80, 20.30), (29.40, 29.94)): w_.b("BORG", a, b, lo, head + .2, 0, .05, WHITE, top=False)
    for i, h in enumerate(up):                          # deep openings: blind above, sliders below, green awning, a few air conditioners
        m = F + 5.20; w_.reveal("BORG", h, .30, mul(WHITE, .9)); frame(w_, h, -.30, ((h[0] + h[1]) / 2,), (m,), BRONZE, .06, "BR_GlassTint"); S(f"APT{(i * 3 + 1) % 4}", w_.r(h[0] - .24, h[1] + .24, v0 - .1, v1 + .1, -.43)); w_.q("PAINT", h[0] + .06, h[1] - .06, m + .5, v1 - .05, -.34, srgb(150, 156, 150))
        awning(w_, h[0] - .06, h[1] + .10, v1 + .42, v1 - .12, .78, AWNG, .10)
        if i in (0, 2, 4): w_.b("PAINT", h[1] - .62, h[1] - .08, v0 + .02, v0 + .42, -.28, .26, OFFWHITE, bottom=True); w_.q("PAINT", h[1] - .56, h[1] - .14, v0 + .08, v0 + .36, .267, GREYST)
    for h, us, tile in ((low[0], (1.8, 3.0), 0), (low[2], (7.0,), 0), (low[4], (), 1), (low[5], (), 1), (low[7], (), 1), (low[11], (26.48, 27.92), 2)):
        window(w_, (h[0], h[1], F + .62, head), F, us, (), BLACK if tile < 2 else BRONZE, rc=BLACK if tile < 2 else AWND, dep=.14, kick=("PANEL", "TILE", "PANEL")[tile], kc=(BLACK, WHITE, AWND)[tile])
    h = low[9]; window(w_, (h[0], h[1], F + .80, head), F, (21.78,), (), BRONZE, rc=AWND, dep=.14, kick="PANEL", kc=AWND)
    for (a, b, *_), c in ((low[1], BLACK), (low[3], BLACK)): w_.reveal("PAINT", (a, b, lo, head), .25, BLACK, sill=False); shut(w_, a + .06, b - .06, F - .04, F + 2.16, -.25, srgb(40, 40, 44)); w_.q("PAINT", a, b, F + 2.16, F + 2.30, -.25, BLACK); frame(w_, (a, b, F + 2.3, head), -.25, (), (), BLACK); S("STAIR", w_.r(a, b, F + 2.25, head, -.5), sub=(0, .6, 1, 1)); w_.q("FLAG", a, b, lo, F - .04, -.25)
    entry(w_, "The Midnight Society", 14.55, 15.85, F, head, 1.10, (14.70, 15.70), BLACK, rc=BLACK, hd=2.25, sl=0.19); entry(w_, "Meek Building lobby", 18.20, 19.75, F, head, 1.15, (18.72, 19.66), BRONZE, "BORG", hd=2.25, into=1.5, sl=9); entry(w_, "Belmont Inn", 23.50, 24.75, F, head, .95, (23.62, 24.62), AWND, rc=AWND, hd=2.25, sl=0.19)
    front_solids(w_, [low[6][:2], low[8][:2], low[10][:2]], head, top)
    for a, b, c in ((.05, 12.35, AWNB), (12.40, 17.95, AWNK), (20.25, L - .05, AWNG)): awning(w_, a, b, F + 3.86, F + 3.12, 1.25, c, .22)
    for u in (4.2, 8.35, 12.4, 15.2, 23.4, 26.6): tube("STEEL", w_.p(u, F + 2.95, .02), w_.p(u, F + 3.10, 1.22), .014, .014, 3, BLACK)
    awning(w_, 17.98, 20.20, F + 4.35, F + 2.95, 1.50, AWND, .34)
    w_.run("PAINT", [(.02, top - .28), (.10, top - .24), (.10, top), (-.30, top)], 0, 1, srgb(60, 66, 66)); T("STUCCO", [w_.p(.3, roofy, -.3), w_.p(L - .3, roofy, -.3), w_.p(L - .3, top, -.3), w_.p(.3, top, -.3)], OFFWHITE, -w_.n)
    # SE 34th Ave side with the awnings seen on the ortho, the rear and the low lean-to, three light wells
    eh = [(u - 1.0, u + 1.0, v0, v1) for u in (2.2, 6.4, 10.6, 14.8)]; el = [(.9, 4.3, lo, head)]; e.skin("BORG", 0, e.L, lo, head + .3, el); e.skin("BORG", 0, e.L, head + .3, top - .25, eh); window(e, (.9, 4.3, F + .62, head), F, (2.6,), (), BRONZE, rc=AWND, dep=.14, kick="PANEL", kc=AWND); awning(e, .1, 5.2, F + 3.86, F + 3.12, 1.05, AWNG, .22); e.b("PAINT", 8.2, 9.2, F - .1, F + 2.1, 0, .05, BRONZE)
    for i, h in enumerate(eh): e.reveal("BORG", h, .30, mul(WHITE, .9)); frame(e, h, -.30, ((h[0] + h[1]) / 2,), (F + 5.2,), BRONZE, .06, "BR_GlassTint"); S(f"APT{i % 4}", e.r(h[0] - .24, h[1] + .24, v0 - .1, v1 + .1, -.43)); awning(e, h[0] - .06, h[1] + .06, v1 + .42, v1 - .12, .70, AWNG, .10)
    e.run("PAINT", [(.02, top - .28), (.10, top - .24), (.10, top), (-.30, top)], 1, 0, srgb(60, 66, 66)); endcap(e, "PAINT", [(.02, top - .28), (.10, top - .24), (.10, top)], 1, srgb(60, 66, 66)); T("STUCCO", [e.p(.3, roofy, -.3), e.p(e.L - .3, roofy, -.3), e.p(e.L - .3, top, -.3), e.p(.3, top, -.3)], OFFWHITE, -e.n); nh = [(u, u + 1.5, v0, v1) for u in (2.0, 7.4, 18.6, 25.2)]; n.skin("BORG", 0, n.L, lo, top, nh, 0, mul(WHITE, .88)); w.q("BORG", 0, w.L, F + 6.2, top, 0, mul(WHITE, .88))
    for i, h in enumerate(nh): apt(n, h, i, (), (F + 5.5,), BRONZE, .12, "BORG")
    for q in (n, w): coping(q, top, back=roofy, out=.015 if q is n else 0, bc=OFFWHITE)     # nothing may hang over H Mart's side of the party line
    for q in (n, w, e): solid(q, 0, q.L, Y_SKIRT, top, -.30, .02 if q is w else .03)
    roof(B, roofy, srgb(196, 198, 200)); skirt(B, lo + .02)
    for x, z, sx, sz in ((-595.4, -671.0, 1.7, 4.4), (-581.2, -670.8, 1.7, 4.4), (-596.4, -662.6, 3.6, 1.8)): box("PAINT", (x, roofy + .15, z), (sx + .3, .36, sz + .3), OFFWHITE, skip="bt"); flat("PAINT", x - sx / 2 - .15, x + sx / 2 + .15, z - sz / 2 - .15, z + sz / 2 + .15, roofy + .33, OFFWHITE); flat("PAINT", x - sx / 2, x + sx / 2, z - sz / 2, z + sz / 2, roofy + .335, srgb(34, 30, 30))
    for x, z in ((-592.8, -671.2), (-587.0, -671.2), (-584.0, -670.8), (-578.0, -670.9)): vent(x, z, roofy, .8, .45, .7, OFFWHITE)
    vent(-598.6, -664.6, roofy, .9, .9, .5, OFFWHITE); [pipe(x, z, roofy) for x, z in ((-598.0, -668.6), (-588.2, -661.2), (-574.8, -663.6))]
    Q = (-597.40, -590.30, -676.35, B[2] - .02); q = walls_of(Q); [k.q("STUCCO", 0, k.L, lo, F + 2.9, 0, srgb(150, 140, 128)) for k in (q[0], q[1], q[3])]; flat("MEMB", Q[0], Q[1], Q[2], Q[3], F + 2.9, srgb(170, 170, 168)); [solid(k, 0, k.L, Y_SKIRT, F + 2.9, -.2, .02) for k in (q[0], q[1], q[3])]; skirt((Q[0], Q[1], Q[2], Q[3] + .3), lo + .02)
    signs_3357(w_, F); rooms_3357(w_, F)


def signs_3357(w, F):
    global OBJ
    OBJ = "Belmont33_Signage"; decal("NMID", w, 13.12, 14.40, F + 2.08, F + 2.56, -.20); decal("MSOC", w, 16.00, 17.40, F + 1.14, F + 1.84, -.12); S("TILEM", w.r(20.35, 23.20, F - .34, F + .78, .012)); decal("MEEK", w, 18.10, 20.08, F + 2.63, F + 2.93, 1.512); decal("N3341", w, 8.90, 9.30, F + 2.5, F + 2.7, -.23); decal("N3347", w, 19.0, 19.4, F + 2.5, F + 2.7, -1.12); decal("N3357", w, 23.92, 24.32, F + 2.5, F + 2.7, -.92)
    for h in ((9.95, 12.30), (12.95, 14.55), (15.85, 17.55)): decal("GOLDF", w, h[0] + .09, h[1] - .09, F + .70, F + 2.84, -.125)
    S("POSTERS", w.r(10.75, 11.55, F + 1.2, F + 2.3, -.26), sub=(0, .5, .5, 1)); decal("NINN", w, 26.55, 28.15, F + 1.70, F + 2.24, -.22); S("OPEN", w.r(20.7, 21.45, F + 1.9, F + 2.27, -.24)); S("TV", w.r(22.0, 23.0, F + 1.75, F + 2.35, -.30))
    blade(w, 24.95, F + 4.30, F + 5.10, .12, 2.10, "INNS", .14, BLACK); tube("STEEL", w.p(24.95, F + 5.9, 0), w.p(24.95, F + 5.1, 1.8), .012, .012, 3, BLACK)
    for u in (12.7, 17.9, 23.3): w.b("PAINT", u - .05, u + .05, F + 4.12, F + 4.24, 0, .10, OFFWHITE); tube("PAINT", w.p(u, F + 4.10, .10), w.p(u, F + 4.02, .24), .05, .04, 5, OFFWHITE, True)     # cameras and conduit
    tube("STEEL", w.p(12.7, F + 4.20, .05), w.p(17.9, F + 4.20, .05), .014, .014, 3, GREYST)
    for u in (15.0, 15.35, 15.7): tube("PAINT", w.p(u, F + 2.52, -.55), w.p(u, F + 2.66, -.55), .05, .03, 5, sw="amber")


def rooms_3357(w, F):
    """Dark rooms with neon: an unlet west shop, the Midnight Society, the Meek lobby, and the Inn with its taps, pool and pinball."""
    global OBJ
    OBJ = "Belmont33_Interior"; c = F + 2.86; k = room(w, .40, 8.35, .18, 3.2, F, c, "FLOORC", srgb(206, 198, 188)); S("ART2", k.r(1.0, 3.0, F + 1.0, F + 2.5, .02)); S("ART0", k.r(4.6, 6.6, F + 1.0, F + 2.5, .02)); S("LACE", w.r(.66, 4.14, F + .66, F + 2.0, -.34)); S("LACE", w.r(5.86, 8.14, F + .66, F + 2.0, -.34))
    k = room(w, 9.80, 17.60, .18, 6.8, F, c, "FLOORC", srgb(70, 34, 62), srgb(80, 70, 78), srgb(40, 32, 42)); S("MIDN", k.r(.3, 7.5, F + .9, F + 2.8, .02)); k.q("WALNUT", 0, k.L, F, F + .9, .02, srgb(64, 40, 48)); counter(w, 10.5, 14.2, 4.9, .6, F, 1.06, "TILE", WHITE, srgb(50, 40, 46)); [stool(w, 11.0 + 1.1 * i, 4.55, F, srgb(150, 30, 80), BLACK) for i in range(3)]; solid(w, 10.7, 13.5, F, F + .8, -4.73, -4.37, "PROP")
    [pendant(w.p(11.0 + 1.3 * i, F + 2.05, -4.8), c, BLACK, .14, "magenta") for i in range(3)]; booth(w, 10.05, .7, 2.5, F, srgb(110, 24, 60), -1); table(*w.xz(11.05, -1.6), F, .30, BLACK); booth(w, 16.95, .8, 3.0, F, srgb(110, 24, 60), 1); table(*w.xz(16.45, -2.4), F, .26, BLACK)
    k = room(w, 18.10, 19.85, 1.18, 4.4, F, c, "FLOORC", srgb(214, 206, 186)); S("STAIR", k.r(.05, k.L - .05, F + .01, F + 2.7, .02))
    k = room(w, 20.25, 29.65, .18, 8.6, F, c, "FLOORW", srgb(84, 40, 34), srgb(110, 76, 58), srgb(50, 44, 42)); S("INNBAR", k.r(.4, 6.4, F + .9, F + 2.8, .03)); k.q("WALNUT", 0, k.L, F, F + .9, .02, srgb(96, 50, 36)); counter(w, 20.8, 25.9, 6.2, .65, F, 1.08, "WALNUT", srgb(104, 56, 40), srgb(52, 36, 32)); [stool(w, 21.3 + 1.05 * i, 5.8, F, BLACK, GREYST) for i in range(5)]; solid(w, 21.0, 25.8, F, F + .8, -5.98, -5.62, "PROP")
    u0, u1, d0, d1 = 26.3, 28.7, 2.0, 3.3; w.b("PAINT", u0, u1, F + .60, F + .80, -d1, -d0, srgb(84, 48, 32), top=False, bottom=True); level(w, "CANVAS", u0 + .1, u1 - .1, -d0 - .1, -d1 + .1, F + .80, FELT); solid(w, u0, u1, F, F + .85, -d1, -d0, "PROP")
    for a, b, p, q in ((u0, u1, d0, d0 + .1), (u0, u1, d1 - .1, d1), (u0, u0 + .1, d0 + .1, d1 - .1), (u1 - .1, u1, d0 + .1, d1 - .1)): w.b("PAINT", a, b, F + .78, F + .85, -q, -p, srgb(104, 60, 38))
    T("PAINT", [w.p(u0, F + .60, -d1), w.p(u1, F + .60, -d1), w.p(u1, F + .85, -d1), w.p(u0, F + .85, -d1)], srgb(84, 48, 32), -w.n)
    for u in (u0 + .15, u1 - .15):
        for d in (d0 + .15, d1 - .15): tube("PAINT", w.p(u, F, -d), w.p(u, F + .60, -d), .07, .05, 5, srgb(84, 48, 32))
    for i, (u, d) in enumerate(((26.9, 2.5), (27.2, 2.7), (27.9, 2.4), (28.1, 2.9), (27.5, 2.3), (26.7, 3.0))): x, y, z = w.p(u, F + .80, -d); tube("PAINT", (x, y, z), (x, y + .055, z), .026, .018, 4, (RED, AMBER, OFFWHITE, TEAL, BLACK, GREEN)[i], True)
    w.b("PAINT", 26.9, 28.1, F + 1.95, F + 2.13, -2.85, -2.45, AWND, bottom=False); E("warm", [w.p(26.94, F + 1.955, -2.82), w.p(28.06, F + 1.955, -2.82), w.p(28.06, F + 1.955, -2.48), w.p(26.94, F + 1.955, -2.48)], -UP); [tube("STEEL", w.p(u, F + 2.13, -2.65), w.p(u, c, -2.65), .01, .01, 3, BLACK) for u in (27.0, 28.0)]
    for i, d in enumerate((4.5, 5.5)):                  # pinball machines against the east wall, playfields toward the room
        a, b = 28.15, 29.55; w.b("PAINT", a, b, F + .55, F + .95, -d - .36, -d + .36, (RED, BLACK)[i]); S("PINF", [w.p(a, F + .955, -d + .32), w.p(a, F + .955, -d - .32), w.p(b - .25, F + 1.02, -d - .32), w.p(b - .25, F + 1.02, -d + .32)], sub=(0, 0, 1, .55)); q = Wall(w.xz(b - .28, -d + .36), w.xz(b - .28, -d - .36)); w.b("PAINT", b - .28, b, F + .95, F + 1.95, -d - .36, -d + .36, BLACK)
        for o in (1, -1): q = Wall(w.xz(b - .29, -d + .33 * o), w.xz(b - .29, -d - .33 * o)); (S("PINS", q.r(0, q.L, F + 1.1, F + 1.9), sub=(0, .45, 1, 1)) if q.n @ w.u < 0 else None)
        for u in (a + .06, b - .06): [tube("METAL", w.p(u, F, -d + o), w.p(u, F + .55, -d + o), .02, .02, 3, CHROME) for o in (-.3, .3)]
        solid(w, a, b, F, F + 1.9, -d - .36, -d + .36, "PROP")
    for u, d in ((21.4, 1.5), (21.6, 3.5)): set2(w, u, d, F, srgb(96, 50, 36), BLACK, BLACK, .32)
    for i in range(4): pendant(w.p(21.5 + 1.3 * i, F + 2.05, -6.1), c, AWND, .15, "amber")


# ------------------------------------------------------------------------------------------------ sidewalks and street furniture
def kerb(p, z0, z1):
    """Concrete face from the edge of the slab to just under the gutter, when the slab ends at the street."""
    e = p[2:] if z0 == KERB_S + .05 else p[:2] if z1 == KERB_N - .05 else None
    if e: T("CONCRETE", [*e, *(V(*q) - UP * (WALK + .06) for q in e[::-1])], mul(WHITE, .9), (0, 0, -1 if e[0][2] > -645 else 1))


def pave(x0, x1, z0, z1, n):
    """Sidewalk slabs draped on the DEM, a finger's width above the game's own walk."""
    xs = np.linspace(x0, x1, n + 1)
    for a, b in zip(xs, xs[1:]): p = [(x, walk(x, z) + .012, z) for x, z in ((a, z1), (b, z1), (b, z0), (a, z0))]; T("FLAG", p, WHITE, UP); slab4("FLOOR", *p); kerb(p, z0, z1)


def build_site():
    global OBJ
    OBJ = "Belmont33_Site"; pave(B3300[0] - .02, B3326[1], KERB_S + .05, ZF, 9); pave(B3326[1], B3356[1] + .05, KERB_S + .05, ZF, 6)
    for B in (B3336, B3342, B3356): pave(B[0], B[1], ZF, B[2], 2)
    pave(B3342[1], B3356[0], ZF, B3342[2], 1)
    pave(B3357[0], B3357[1], B3357[3], KERB_N - .05, 6); xs = np.linspace(B3356[3], KERB_S + .9, 7)
    for a, b in zip(xs, xs[1:]): p = [(x, walk(x, z) + .012, z) for x, z in ((B3356[1], a), (KERB_E - .05, a), (KERB_E - .05, b), (B3356[1], b))]; T("FLAG", p, WHITE, UP); slab4("FLOOR", *p); T("CONCRETE", [p[1], p[2], V(*p[2]) - UP * (WALK + .06), V(*p[1]) - UP * (WALK + .06)], mul(WHITE, .9), (1, 0, 0))
    n = walls_of(B3300)[0]; y = walk(*n.xz(9.7, .3)) + .012                                             # the white bench under MIX
    n.b("WOOD", 8.85, 10.55, y + .40, y + .47, .14, .50, TIMBER, bottom=True); n.b("WOOD", 8.95, 10.45, y + .47, y + .78, .10, .14, TIMBER); [n.b("WOOD", u, u + .06, y, y + .40, .16, .48, TIMBER, top=False) for u in (8.95, 10.39)]; solid(n, 8.85, 10.55, y, y + .47, .10, .50, "PROP")
    aframe(n, 5.9, 1.95, "AFCK"); pot(*n.xz(3.75, .32), walk(*n.xz(3.75, .32)), .20, .36, TERRA, .7); pot(*n.xz(7.24, .30), walk(*n.xz(7.24, .30)), .17, .32, BLACK, .6, (2, 3)); staple(n, 11.8, 2.05); staple(n, 13.2, 2.05); bike(n, 11.8, 1.96, srgb(200, 70, 50))
    n = walls_of(B3320)[0]                              # lime chairs and black tables under the windows
    for u in (4.3, 5.9, 7.5): x, z = n.xz(u, .52); y = walk(x, z) + .012; table(x, z, y, .30, BLACK); a = yaw_of(n); chair(*n.xz(u - .58, .52), y, a + math.pi / 2, LIME, LIME); chair(*n.xz(u + .58, .52), y, a - math.pi / 2, LIME, LIME)
    aframe(n, 1.4, 1.95, "AFLP"); planter(n, 4.2, 5.8, 2.00, 2.36, walk(*n.xz(5, 2.2)), .42, NAVY)
    n = walls_of(B3326)[0]
    for u in (2.3, 6.2): picnic(n, u, .74, srgb(96, 62, 46))
    picnic(n, 13.5, .74, WEATH); aframe(n, 9.2, 1.95, "AFLO"); planter(n, 7.2, 8.6, 2.00, 2.36, walk(*n.xz(8, 2.2)), .42, SAGE, (1, 3)); staple(n, 11.6, 2.10)
    n = walls_of(B3336)[0]; pot(*n.xz(7.1, .34), walk(*n.xz(7.1, .34)), .24, .46, BLACK, 1.1); pot(*n.xz(.25, .34), walk(*n.xz(.25, .34)), .20, .40, BLACK, .9, (2, 0))
    n = walls_of(B3342)[0]
    for u in (1.5, 11.6): x, z = n.xz(u, .52); y = walk(x, z) + .012; table(x, z, y, .30, MAROON if u > 6 else BLACK); a = yaw_of(n); chair(*n.xz(u - .58, .52), y, a + math.pi / 2, BLACK); chair(*n.xz(u + .58, .52), y, a - math.pi / 2, BLACK)
    planter(n, 5.3, 7.3, 2.55, 2.95, walk(*n.xz(6, 2.7)), .42, BLACK, (0, 3)); staple(n, 9.6, 2.75)
    n = walls_of(B3356)[0]; aframe(n, 5.9, 2.45, "AFAL"); pot(*n.xz(3.72, .34), walk(*n.xz(3.72, .34)), .22, .44, srgb(150, 86, 46), .9, (1, 2)); planter(n, 11.6, 13.4, 2.55, 2.95, walk(*n.xz(12, 2.7)), .42, FIR, (3, 0))
    e = walls_of(B3356)[3]                              # four weathered picnic tables along SE 34th, and the staple by the kerb
    for z in (-621.3, -623.9, -626.4, -628.9): picnic(e, B3356[3] - z, .98, WEATH, L=1.55)
    staple(e, B3356[3] + 631.9, 3.45)
    s = walls_of(B3357)[2]                              # black picnic tables under the awning, bikes at the kerb
    for u in (10.9, 13.6, 17.0): picnic(s, u, .80, srgb(58, 56, 58), L=1.25)
    staple(s, 2.6, 2.90); bike(s, 2.6, 2.84, srgb(60, 80, 150)); aframe(s, 20.3, 2.75, "AFIN"); [pot(*s.xz(u, .34), walk(*s.xz(u, .34)), .2, .4, BLACK, .9) for u in (20.05, 24.9)]


OBJECTS = ("Belmont33_Row3300", "Belmont33_Row3326", "Belmont33_Row3348", "Belmont33_Inn3357", "Belmont33_Signage", "Belmont33_Interior", "Belmont33_Site")


def build():
    build_3300(); build_3312(); build_3320(); build_3326(); build_3336(); build_3342(); build_3356(); build_3357(); build_site(); clean(); return check_geometry()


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
def ramp(t, *cols):
    """Blend through sRGB byte colours with t in 0..1."""
    C = np.array(cols, float) / 255; t = np.clip(t, 0, 1) * (len(C) - 1); i = np.minimum(t.astype(int), len(C) - 2); f = (t - i)[..., None]; return C[i] * (1 - f) + C[i + 1] * f


GOLD, BOT = (222, 186, 104), ((60, 90, 50), (120, 60, 30), (226, 190, 120), (150, 30, 30), (210, 220, 214), (60, 40, 30), (196, 130, 40))


def glow_text(s, f, t, x, y, w, h, c, r=7):
    """Neon lettering: bright tube, soft halo."""
    m = s.text(f, t, x, y, w, h); p = np.pad(m, 24); s.paint(np.clip(blur(p, r)[24:-24, 24:-24] * 1.3, 0, .6), c, .7); s.paint(m, np.clip(np.array(c) * .6 + 110, 0, 255), 1.0)


def bottles(s, x, x1, b, g, hi=70, em=.5):
    """A row of bottles standing on y = b."""
    while x < x1 - 14:
        w, h = int(g.integers(10, 17)), int(g.integers(int(hi * .62), hi)); c = BOT[int(g.integers(7))]; s.rect(x, b - h * .68, w, h * .68, c, em, .8); s.rect(x + w * .34, b - h, w * .32, h * .36, c, em, .7)
        s.rect(x + 1, b - h * .46, w - 2, h * .24, (244, 236, 214), em + .05); s.rect(x + 2, b - h * .66, 2, h * .6, np.clip(np.array(c) * 1.8 + 40, 0, 255), em + .1); x += w + int(g.integers(2, 7))


def halo(s, x, y, rx, ry, c, k=.6, em=1.0): yy, xx = np.mgrid[0:s.ht, 0:s.w] + .5; s.paint(np.exp(-((xx - x) / rx) ** 2 - ((yy - y) / ry) ** 2) * k, c, em)


def wood(s, col, em=.2, seed=5, planks=0):
    s.rect(0, 0, s.w, s.ht, col, em); gr = noise(s.ht, s.w, 30 * s.ht / 320, 3 * s.w / 320, 1.1, .5, seed=seed); s.A[:] = np.clip(s.A * (.70 + .58 * gr)[..., None], 0, 1)
    if planks: s.A[(np.arange(s.ht) % planks) < 2] *= .5
    s.M[:] = s.A * em


def tex_signage():
    s = Sheet(SREG); s.a[:] = .08; g = np.random.default_rng(3326)
    # Bar Loon's roof cabinet: weathered silver face, thin black script
    s.use("LOONS", (48, 44, 44), .05); s.rect(22, 20, 724, 344, (196, 200, 200), .42); nn = noise(384, 768, 2, 4, 1.3, .4, seed=3); s.A[20:364, 22:746] *= (.82 + .30 * nn[20:364, 22:746])[..., None]; s.M[20:364, 22:746] = s.A[20:364, 22:746] * .45; s.paint(s.text("script", "bar loon", 120, 92, 528, 190), (34, 32, 34), .05)
    s.use("INNS", (16, 15, 16), .02); CR = (250, 244, 228); s.paint(s.text("geo", "THE BELMONT INN", 34, 96, 700, 64, .05), CR, 1.0); [s.rect(x, y, w, 3, CR, .8) for y in (66, 74, 176, 184) for x, w in (((130, 210), (428, 210)) if y < 100 else ((130, 508),))]; s.paint(s.text("serif", "A Neighborhood Place", 200, 200, 368, 34), CR, .8)
    for x in (348, 396): s.paint(s.rrect(x, 34, 34, 48, 6), (236, 180, 70), .9); s.paint(s.rrect(x - 2, 26, 38, 16, 8), W_, 1.0)
    s.use("THAIS", (110, 30, 34), .20); frame_rect(s, 8, 8, 496, 112, 3, GOLD, .5); s.paint(s.text("round", "BANGKOK BELLY", 34, 26, 444, 52, .03), (250, 210, 96), .85); s.paint(s.text("serif", "THAI KITCHEN", 150, 88, 212, 20, .1), W_, .6)
    s.use("SUGS", (24, 34, 32), .08); s.paint(s.text("script", "Sugar Hill", 70, 16, 372, 96), (244, 196, 206), .95)
    s.use("LED", (14, 10, 10), 0); m = s.text("hum", "FRESH BAKED COOKIES", 26, 20, 716, 56, .03); yy, xx = np.mgrid[0:96, 0:768]; s.paint(m * ((xx % 5 < 4) & (yy % 5 < 4)), (255, 60, 40), 1.0)
    s.use("AVAIL", (196, 30, 34), .25); s.paint(s.text("hum", "AVAILABLE", 18, 28, 220, 40), W_, .5)
    s.use("PIZS", (30, 90, 60), .15); s.rect(0, 0, 86, 128, (246, 244, 236), .3); s.rect(170, 0, 86, 128, (196, 40, 38), .3); s.rect(16, 30, 224, 68, (24, 22, 22), .1); s.paint(s.text("hum", "NEW YORK", 30, 36, 196, 26), W_, .9); s.paint(s.text("hum", "PIZZA", 60, 66, 136, 28, .1), (250, 90, 70), 1.0)
    # 3320: checker pier of cream and red brick, dentil course, window quoins (matt, unlit)
    RB, CB = np.array((104, 42, 38)), np.array((206, 196, 172))

    def masonry(reg, cw, ch, pick, seed):
        s.use(reg, (150, 140, 128)); s.R[:] = .86; q = np.random.default_rng(seed)
        for r in range(s.ht // ch + 1):
            x = -(r % 2) * cw // 2
            c = 0
            while x < s.w: k = (CB if pick(r, c, x + cw / 2) else RB) * q.uniform(.78, 1.12); s.rect(x + 1, r * ch + 1, cw - 2, ch - 2, np.clip(k, 0, 255), 0, .9); x += cw; c += 1
    masonry("PIERQ", 26, 10, lambda r, c, x: (x < 30 or x > 98) if (r // 3) % 2 else 36 < x < 92, 1); masonry("QUOIN", 32, 12, lambda r, c, x: (r // 2) % 2 == 0, 2)
    masonry("DENT", 22, 12, lambda r, c, x: r in (0,) or (r in (2, 3) and c % 2 == 0), 3)
    # mosaic below the Inn's window, green and blue glass
    s.use("TILEM", (120, 140, 130)); s.R[:] = .25; t = np.random.default_rng(9); wv = lambda x: 128 + 44 * math.sin(x / 90) + 20 * math.sin(x / 31)
    for y in range(0, 256, 12):
        for x in range(0, 1024, 12): d = (y - wv(x)) / 60; c = np.array((70, 130, 150) if abs(d) < .35 else (196, 196, 120) if abs(d) < .6 else (88, 150, 104) if d > 0 else (150, 186, 190)); s.rect(x + 1, y + 1, 10, 10, np.clip(c * t.uniform(.65, 1.2), 0, 255), .03, .8)
    for i in range(7): x = 76 + 146 * i; [s.ball(x + 26 * math.cos(a), 60 + 22 * math.sin(a), 12, 10, ((206, 90, 70), (230, 180, 70), (150, 90, 160))[i % 3], .05, .2, .7) for a in np.arange(6) * math.pi / 3]; s.ball(x, 60, 9, 9, (240, 220, 120), .05)
    s.use("TANT", (232, 196, 200), .18); s.paint(s.text("script", "Tantrum", 30, 16, 280, 96), (176, 36, 60), .25); s.paint(s.text("serif", "VINTAGE", 322, 46, 164, 40, .08), (60, 40, 44), .1)
    s.use("OPEN", (14, 14, 18), 0); ring_line(s, 128, 64, 112, 52, 7, (60, 130, 255), 1.0); glow_text(s, "round", "OPEN", 52, 38, 152, 50, (255, 60, 50), 4)
    s.use("EXIT", (12, 20, 14), 0); s.paint(s.text("hum", "EXIT", 22, 16, 148, 64), (60, 240, 120), 1.0)
    s.use("POSTERS", (70, 60, 54), .03); pal = ((196, 40, 44), (36, 60, 120), (232, 200, 60), (28, 26, 28), (230, 226, 214), (60, 140, 110), (210, 110, 50))
    for i in range(4):
        for j in range(4):
            x, y = 6 + 126 * i + g.uniform(-3, 3), 6 + 126 * j + g.uniform(-3, 3); c = pal[int(g.integers(7))]; f = pal[(pal.index(c) + int(g.integers(1, 6))) % 7]; s.rect(x, y, 116, 118, c, .05); s.ball(x + 58, y + 56, 30, 26, f, .05, 0, .8); s.paint(s.text("hum", ("LIVE", "SHOW", "LOUD", "NOISE", "DANCE", "FREE")[(i * 4 + j) % 6], x + 12, y + 8, 92, 20), f, .05); [s.rect(x + 14, y + 90 + 8 * k, 88 - 20 * k, 4, f, .05) for k in range(3)]
    s.use("BLADE"); wood(s, (70, 42, 30), .06, 7); frame_rect(s, 4, 4, 120, 504, 5, (210, 170, 60), .2); s.paint(s.text("round", "LAUGHING", 16, 262, 46, 228, .03, up=True), (240, 200, 70), .6); s.paint(s.text("round", "PLANET", 66, 262, 46, 228, .05, up=True), (240, 200, 70), .6); s.ball(64, 120, 46, 46, (70, 160, 90), .55, .2, .7); ring_line(s, 64, 120, 58, 20, 6, (240, 200, 70), .7)
    for a in (-15, 15): s.ball(64 + a, 108, 6, 8, (20, 20, 20), .1)
    s.paint(np.clip(s.disc(64, 128, 24, 18) - s.disc(64, 120, 28, 18), 0, 1), (20, 20, 20), .1)
    s.use("AALS", (26, 24, 24), .03); [s.paint(s.text("geo", ch, 78, 22 + 78 * i, 100, 62), (250, 236, 206), .95) for i, ch in enumerate("AALTO")]; s.paint(s.text("geo", "LOUNGE", 60, 430, 136, 28, .12), (226, 150, 60), .9); s.line(50, 476, 206, 476, 3, (226, 150, 60), .9)
    for reg, bg, fg, f, L in (("AFLP", (240, 206, 80), (40, 90, 60), "round", ("LAUGHING", "PLANET", "BURRITOS", "& BOWLS")), ("AFLO", (36, 32, 32), (232, 214, 170), "script", ("bar loon", "supper", "cocktails", "wine")), ("AFCK", (248, 244, 236), (36, 32, 32), "round", ("NATE'S", "OATMEAL", "COOKIES", "WARM!")),
                              ("AFIN", (22, 20, 22), (250, 244, 228), "geo", ("BELMONT", "INN", "PINBALL", "& POOL")), ("AFAL", (60, 36, 24), (240, 176, 80), "geo", ("AALTO", "LOUNGE", "HAPPY", "HOUR"))):
        s.use(reg, (70, 52, 38), .02); s.rect(16, 16, 288, 404, bg, .16); [s.paint(s.text(f, t, 40, 40 + 94 * i, 240, 66), fg if i < 2 else tuple(int(v * .8) for v in fg), .3) for i, t in enumerate(L)]
    # pinball: back glass over cabinet art, and a playfield
    s.use("PINS", (20, 16, 20), .05); s.rect(10, 10, 236, 236, (30, 50, 110), .6); halo(s, 128, 130, 100, 90, (255, 150, 50), .9); [s.line(128, 150, 128 + 130 * math.cos(a), 150 + 130 * math.sin(a), 5, (255, 220, 120), .9) for a in np.arange(10) * math.pi / 5 + .2]; s.ball(128, 150, 44, 50, (190, 40, 36), .9, .5); s.paint(s.text("hum", "DRAGON", 34, 20, 188, 44), (255, 230, 110), 1.0); s.rect(40, 254, 176, 40, (20, 10, 6), .1); s.paint(s.text("hum", "GAME OVER", 56, 262, 144, 24), (255, 120, 40), 1.0); s.rect(0, 306, 256, 142, (170, 34, 30), .2); [s.line(20 + 40 * i, 440, 60 + 40 * i, 312, 8, (240, 180, 60), .25) for i in range(5)]
    s.use("PINF", (30, 50, 70), .5); [s.ball(g.uniform(20, 236), g.uniform(20, 330), 11, 11, ((255, 80, 60), (255, 220, 90), (90, 200, 255), (250, 250, 250))[int(g.integers(4))], .95, .4, .8) for _ in range(34)]; [s.line(128 + k * 90, 360, 128 + k * 30, 400, 14, W_, .9) for k in (-1, 1)]; frame_rect(s, 0, 0, 256, 448, 10, (150, 156, 160), .2)
    s.use("TV", (10, 12, 16), 0); s.rect(8, 8, 240, 138, (40, 120, 60), .9); [s.rect(8 + 60 * i, 8, 30, 138, (48, 136, 70), .9) for i in range(4)]; s.rect(20, 118, 120, 18, (20, 30, 90), .9); [s.ball(g.uniform(30, 226), g.uniform(30, 110), 5, 8, ((220, 40, 40), W_)[int(g.integers(2))], .9) for _ in range(12)]
    s.use("METER", (120, 122, 120)); s.rect(20, 110, 100, 160, (150, 152, 150)); s.ball(70, 70, 48, 48, (190, 196, 196), 0, .3, .8); s.rect(150, 30, 86, 200, (138, 140, 138)); s.rect(162, 60, 62, 40, (40, 44, 44)); s.line(70, 270, 70, 288, 14, (110, 112, 110))
    s.use("ART0", (50, 34, 24), .1); s.rect(14, 14, 292, 228, (206, 176, 130), .3); [ring_line(s, 160, 128, 14 * i, 12 * i, 2, (110, 70, 44), .3) for i in range(1, 9)]
    s.use("ART1", (30, 26, 26), .1); s.rect(14, 14, 292, 228, (36, 84, 96), .3); s.ball(160, 120, 60, 44, (226, 160, 60), .4, 0, .9); s.ball(120, 150, 50, 36, (176, 60, 44), .4, 0, .9); s.ball(206, 158, 42, 34, (234, 224, 200), .4, 0, .9)
    s.use("ART2", (226, 222, 212), .2); s.rect(20, 20, 280, 216, (240, 236, 226), .3); s.paint(s.text("geo", "FOR LEASE", 50, 80, 220, 50), (170, 40, 36), .3); s.rect(70, 150, 180, 10, (60, 60, 60), .2); s.rect(100, 174, 120, 10, (60, 60, 60), .2)
    SW = {"white": ((250, 250, 246), 1.0), "warm": ((255, 220, 164), 1.0), "red": ((196, 26, 32), .42), "brass": ((226, 198, 130), .70), "ink": ((26, 24, 24), .1), "amber": ((255, 176, 70), 1.0), "orange": ((250, 132, 50), .9), "ice": ((200, 232, 255), 1.0),
          "cream": ((246, 236, 208), .8), "magenta": ((255, 60, 150), 1.0), "pink": ((255, 150, 170), 1.0), "green": ((80, 230, 130), 1.0)}
    for n, i in SWATCH.items(): c, e = SW[n]; k = (slice(SW_Y, SW_Y + 64), slice(i * 64, i * 64 + 64)); s.a[k] = np.array(c) / 255; s.e[k] = np.array(c) / 255 * e
    return np.clip(s.a, .004, 1), normal_from(s.h, 2.0), np.dstack([np.ones((N, N)), s.r, np.zeros((N, N))]), np.clip(s.e, 0, 1)


# ------------------------------------------------------------------------------------------------ cutout sheet: decals, curtains, fences, leaves
def tex_cutouts():
    """Albedo with alpha, and emission. The height channel of the canvas is the alpha."""
    s = Sheet(CREG); s.h[:] = 0; s.a[:] = .5; g = np.random.default_rng(77)
    s.use("MIX", (232, 76, 30)); s.paint(s.text("round", "MIX", 20, 24, 472, 208, .02), (232, 76, 30), .35, 1)
    s.use("NATE", W_); s.paint(s.disc(128, 128, 124), W_, .35, 1); s.paint(s.text("round", "NATE'S", 40, 66, 176, 56), INK, .02); s.paint(s.text("hum", "OATMEAL", 70, 134, 116, 18, .05), INK, .02); s.paint(s.text("hum", "COOKIES", 70, 158, 116, 18, .05), INK, .02); ring_line(s, 128, 128, 114, 114, 2.5, INK)
    for r, t, f, c, e in (("NMID", "Midnight", "script", (255, 60, 90), 1.0), ("PATIO", "PATIO", "geo", (240, 246, 255), 1.0)):
        s.use(r, c); m = s.text(f, t, 12, 10, s.w - 24, s.ht - 20, .06 if r == "PATIO" else 0); s.paint(np.clip(m * 1.4, 0, 1), c, e, 1)
    s.use("MSOC", GOLD); arc_text(s, "serif", "The Midnight Society", 256, 560, 400, 62, GOLD, .5, -math.pi / 2, .02, 1); s.paint(s.text("serif", "COCKTAILS · SUSHI · DJs", 110, 196, 292, 26), GOLD, .5, 1); s.paint(s.disc(440, 212, 26) - s.disc(450, 204, 22), GOLD, .5); s.H[:] = np.maximum(s.H, np.clip(s.disc(440, 212, 26) - s.disc(450, 204, 22), 0, 1))
    s.use("OFLAG", (28, 52, 130)); s.H[:] = 1; fold = .78 + .26 * np.sin((np.mgrid[0:256, 0:256][1] + .4 * np.mgrid[0:256, 0:256][0]) / 17); s.paint(s.text("serif", "STATE OF OREGON", 28, 30, 200, 24), (226, 190, 70)); s.paint(s.disc(128, 136, 52, 60), (226, 190, 70)); s.paint(s.disc(128, 136, 40, 48), (28, 52, 130)); s.paint(s.disc(128, 140, 22, 26), (226, 190, 70)); s.paint(s.text("serif", "1859", 84, 212, 88, 24), (226, 190, 70)); s.A[:] *= fold[..., None]
    s.use("PHOB", W_); s.paint(s.text("round", "phở", 18, 14, 156, 84), W_, .4, 1); s.paint(s.text("round", "bún", 24, 102, 144, 76), W_, .4, 1); s.use("ANNAM", GOLD); s.paint(s.text("script", "Annam VL", 10, 8, 428, 112), (236, 210, 150), .45, 1)
    s.use("LOONG", GOLD); s.paint(s.text("script", "bar loon", 60, 6, 328, 86), (226, 176, 84), .45, 1); s.paint(s.text("serif", "NEIGHBORHOOD BAR", 90, 100, 268, 20, .08), (226, 176, 84), .4, 1)
    s.use("NINN", (255, 80, 50)); s.paint(s.text("geo", "BELMONT", 20, 12, 536, 92, .06), (255, 84, 52), 1.0, 1); s.paint(s.text("geo", "INN", 190, 112, 196, 70, .12), (90, 190, 255), 1.0, 1); [s.rect(x, y, w, 6, (255, 200, 90), 1.0, 1) for x, w in ((24, 140), (412, 140)) for y in (136, 156)]
    for i, c in enumerate(((206, 34, 62), (34, 150, 104), (34, 104, 190), (112, 84, 160))):           # the painted flowers of 3312
        s.use(f"FL{i}", c); P = [(96 + 50 * math.cos(a), 96 + 50 * math.sin(a)) for a in np.arange(5) * 2 * math.pi / 5 - math.pi / 2 + .2 * i]; [s.paint(s.disc(x, y, 42), (26, 24, 26), 0) for x, y in P]
        for x, y in P: s.H[:] = np.maximum(s.H, s.disc(x, y, 42))
        for x, y in P: s.paint(s.disc(x, y, 36), c); s.paint(s.disc(x + 4, y + 6, 22), np.array(c) * .82); s.line(96, 96, x, y, 5, (26, 24, 26))
        s.paint(s.disc(96, 96, 15), (26, 24, 26), 0, 1); s.paint(s.disc(96, 96, 9), (236, 200, 70)); s.H[:] = np.maximum(s.H, s.disc(96, 96, 15)); s.H[:] = (s.H > .4) * 1.0; s.A[s.H < .5] = np.array(c) / 255 * .6
    s.use("SUNB", (60, 60, 62)); s.paint(s.disc(96, 96, 22), (60, 60, 62), 0, 1)
    for k in range(24): a = k * math.pi / 12; r = 86 if k % 2 else 66; s.paint(fill((192, 192), [[(96 + 26 * math.cos(a - .05), 96 + 26 * math.sin(a - .05)), (96 + r * math.cos(a), 96 + r * math.sin(a)), (96 + 26 * math.cos(a + .05), 96 + 26 * math.sin(a + .05))]]), (60, 60, 62), 0, 1)
    s.use("RND", (222, 190, 150)); ring_line(s, 96, 96, 86, 86, 14, (222, 190, 150), .25, 1); arc_text(s, "hum", "LAUGHING PLANET", 96, 96, 58, 17, (222, 190, 150), .3, -math.pi / 2, .05, 1); s.paint(fill((192, 192), [[(96, 58), (126, 120), (66, 120)]]), (222, 190, 150), .3, 1); s.rect(90, 120, 12, 20, (222, 190, 150), .3, 1)
    for t in _nums: c = (240, 200, 110) if t in ("3326", "3341") else (236, 232, 222); s.use("N" + t, c); s.paint(s.text("geo", t, 6, 6, 116, 52, .04), c, .35, 1)
    s.use("FENCE", (30, 30, 32)); s.H[:, (np.arange(512) % 26) < 5] = 1; [s.rect(0, y, 512, 11, (30, 30, 32), 0, 1) for y in (26, 340)]; s.H[:26, (np.arange(512) % 52) >= 5] = 0; s.H[:, :9] = 1; s.H[:, -9:] = 1
    s.use("GATE", (176, 176, 172)); yy, xx = np.mgrid[0:384, 0:256]; s.H[((xx * 1.5 + yy) % 64 < 8) | ((xx * 1.5 - yy) % 64 < 8) | (xx % 42 < 6)] = 1
    s.use("MEEK", W_); s.paint(s.text("hum", "MEEK BLDG.", 90, 10, 332, 52, .05), W_, .3, 1); s.paint(s.text("hum", "3347", 196, 72, 120, 46, .05), W_, .3, 1)
    s.use("CURT", (226, 236, 226)); yy, xx = np.mgrid[0:256, 0:512] + .5; fo = .70 + .30 * np.abs(np.sin(xx / 9 + .5 * np.sin(xx / 37))); s.A[:] *= (fo * (.90 + .12 * ((xx // 4 + yy // 4) % 2)))[..., None]; s.M[:] = s.A * .22; s.H[:] = (yy > 12 + 5 * np.abs(np.sin(xx / 9))) * 1.0; s.H[:5] = 1; s.H[(np.hypot(xx % 32 - 16, yy % 44 - 22) < 4.5) & (yy > 30)] = 0
    s.use("TRAIL", (70, 120, 56)); [leaf_shape(s, 256 + g.normal(0, 40 + 60 * (y / 192)), y, 18, 9, g.uniform(.6, 2.5), np.array((74, 126, 58)) * g.uniform(.6, 1.35)) for y in g.uniform(6, 180, 150)]
    s.use("MOON", GOLD); ring_line(s, 128, 190, 92, 92, 6, GOLD, .4, 1); ring_line(s, 128, 190, 74, 74, 3, GOLD, .4, 1); [s.line(128 + 26 * k, 190 - 74 * math.sqrt(1 - (26 * k / 74) ** 2), 128 + 26 * k, 190 + 74 * math.sqrt(1 - (26 * k / 74) ** 2), 4, GOLD, .4) for k in (-2, -1, 0, 1, 2)]; [s.line(54, 190 + 26 * k, 202, 190 + 26 * k, 4, GOLD, .4) for k in (-1, 0, 1)]
    yy, xx = np.mgrid[0:384, 0:256] + .5; rr = np.hypot(xx - 128, yy - 190); s.H[((np.abs((xx - 128 + 13) % 26 - 13) < 2.2) | (np.abs((yy - 190 + 13) % 26 - 13) < 2.2)) & (rr < 74)] = 1; s.A[:] = np.array(GOLD) / 255; s.M[:] = s.A * .4; [s.rect(*q, GOLD, .4, 1) for q in ((6, 6, 244, 3), (6, 375, 244, 3), (6, 6, 3, 372), (247, 6, 3, 372))]
    s.use("GOLDF", GOLD); s.M[:] = s.A * .35; [s.rect(*q, GOLD, .35, 1) for q in ((6, 26, 5, 332), (309, 26, 5, 332), (26, 6, 268, 5), (26, 373, 268, 5))]; [ring_line(s, x, y, 20, 20, 5, GOLD, .35, 1) for x in (8, 312) for y in (8, 376)]
    for i, (tone, L, wd, n) in enumerate((((74, 104, 48), 30, 11, 260), ((58, 86, 46), 22, 12, 330), ((112, 128, 58), 44, 6, 230), ((92, 118, 66), 26, 8, 300))):                   # four shrubs
        s.use(f"LEAF{i}", tone); c = 256
        for k in range(9): a = -math.pi / 2 + (k - 4) * .17; s.line(c, 512, c + 250 * math.cos(a), 512 + 330 * math.sin(a), 5, (84, 66, 46)); yy, xx = np.mgrid[0:512, 0:512] + .5; dx, dy = 250 * math.cos(a), 330 * math.sin(a); t = np.clip(((xx - c) * dx + (yy - 512) * dy) / (dx * dx + dy * dy), 0, 1); s.H[np.hypot(xx - c - t * dx, yy - 512 - t * dy) < 2.5] = 1
        for _ in range(n): r, a = math.sqrt(g.random()), g.uniform(0, 2 * math.pi); x, y = c + 208 * r * math.cos(a), 244 + 216 * r * math.sin(a) + 20; q = math.atan2(y - 420, x - c) + g.normal(0, .5); leaf_shape(s, x, y, L * g.uniform(.7, 1.2), wd * g.uniform(.8, 1.2), q, np.array(tone) * g.uniform(.65, 1.45))
        if i == 3: [s.ball(c + 200 * r * math.cos(a), 240 + 190 * r * math.sin(a), 9, 9, k, 0, .1, .6) for r, a, k in zip(np.sqrt(g.random(46)), g.uniform(0, 6.28, 46), [(206, 92, 116), (236, 190, 80)] * 23)]
    for reg in ("FLOWER", "FERN"):
        s.use(reg, (70, 98, 48)); [leaf_shape(s, g.uniform(40, 472), g.uniform(100 if reg == "FERN" else 170, 372), 24 if reg == "FLOWER" else 40, 10 if reg == "FLOWER" else 5, g.uniform(0, 6.3), np.array((70, 98, 48)) * g.uniform(.6, 1.4)) for _ in range(300)]
    s.use("HANG", (60, 96, 44)); [leaf_shape(s, 192 + g.normal(0, 70), 150 + abs(g.normal(0, 80)), 22, 11, g.uniform(.4, 2.7), np.array((62, 100, 46)) * g.uniform(.55, 1.45)) for _ in range(330)]; [s.line(192, 4, 192 + k * 90, 150, 3, (40, 38, 36)) for k in (-1, 1)]; yy, xx = np.mgrid[0:384, 0:384] + .5
    for k in (-1, 1): t = np.clip(((xx - 192) * k * 90 + (yy - 4) * 146) / (90 ** 2 + 146 ** 2), 0, 1); s.H[np.hypot(xx - 192 - t * k * 90, yy - 4 - t * 146) < 2] = 1
    return np.dstack([np.clip(s.a, .004, 1), np.clip(s.h, 0, 1)]), np.clip(s.e, 0, 1)


# ------------------------------------------------------------------------------------------------ interior sheet
def tex_interior():
    s = Sheet(IREG); met = np.zeros((N, N)); g = np.random.default_rng(3356); bands, rows = SHEETS["BR_Interior"]
    for k, (h, hm, wm, _) in bands.items():
        y0, y1 = rows[k]; fine, mid = noise(h, N, hm, wm, .3, 12, seed=21), noise(h, N, hm, wm, 1.3, .3, seed=22); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N)); em = .22
        if k == "FLOORW": pl = (y // 16).astype(int); gr = noise(h, N, hm * 9, wm, 1.0, .4, seed=23); t = g.random((8, 8))[pl % 8, ((x + pl * 611) // 256) % 8]; a = np.array([.92, .80, .66]) * (.62 + .30 * t + .34 * (gr - .5))[..., None]; a[(y % 16 < 1) | ((x + pl * 611) % 256 < 2)] *= .55; h_, r_ = gr, .42
        elif k == "FLOORC": a = (np.array([.80, .78, .75]) * (.86 + .34 * (mid - .5) + .14 * (fine - .5))[..., None]); h_, r_ = .2 * fine, .32
        elif k == "PLASTER": a = (one * (.90 + .06 * mid))[..., None] * np.array([1, .985, .96]); h_, r_, em = .2 * fine, .9, .28
        elif k == "WALNUT": gr = noise(h, N, hm * .5, wm * 9, 1.1, .4, seed=25); pn = x % 128; fr = (pn < 12) | (y < 10) | (y > h - 12); a = np.array([1., .95, .90]) * (.62 + .62 * gr)[..., None]; a[fr] *= 1.12; a[(np.abs(pn - 12) < 1.5) | (np.abs(y - 10) < 1)] *= .5; h_, r_ = .3 * gr + .5 * fr, .40
        else: cw, ch = 32, 16; rw = y // ch; xs = (x + (rw % 2) * 16) % cw; j = np.minimum(np.minimum(xs, cw - xs), np.minimum(y % ch, ch - y % ch)) < 1.2; a = (one * (.93 + .06 * (mid - .5)))[..., None] * np.array([1, 1, .98]); a[j] = (.66, .65, .62); h_, r_, em = (~j) * .8, .18, .30
        s.a[y0:y1], s.e[y0:y1], s.h[y0:y1], s.r[y0:y1] = np.clip(a, .004, 1), np.clip(a, 0, 1) * em * (np.array([1, .88, .70]) if k == "SUBWAY" else np.array([.62, .44, .25])), h_, r_   # lamp light on the walls is warm: glTF emission takes no vertex colour
    # Laughing Planet: three bright menu boards between salsa-coloured panels and the planet itself
    s.use("LPMENU", (240, 190, 70), .42); W, H = s.w, s.ht; s.rect(0, 232, W, 88, (70, 160, 110), .35); s.rect(0, 226, W, 8, (250, 240, 220), .6)
    for i, (t, c) in enumerate((("BURRITOS", (206, 60, 44)), ("BOWLS", (40, 110, 90)), ("SALADS", (110, 60, 120)))):
        x = 24 + 236 * i; s.rect(x, 20, 220, 196, (32, 32, 34), .15); s.rect(x, 20, 220, 44, c, .8); s.paint(s.text("round", t, x + 20, 28, 180, 28), W_, 1.0)
        for j in range(7): s.rect(x + 14, 78 + 19 * j, int(g.integers(90, 142)), 6, (244, 238, 220), .75); s.rect(x + 176, 78 + 19 * j, 28, 6, (250, 200, 80), .85)
    s.ball(862, 118, 92, 92, (70, 160, 200), .8, .2, .75); [s.ball(862 + a, 118 + b, p, q, (90, 180, 90), .8, 0, .9) for a, b, p, q in ((-36, -30, 34, 24), (30, 20, 40, 28), (-20, 52, 26, 16), (50, -44, 20, 14))]; [s.ball(862 + a, 96, 10, 15, INK, .1, .4) for a in (-28, 28)]; s.paint(np.clip(s.disc(862, 136, 46, 36) - s.disc(862, 122, 54, 34), 0, 1), (180, 30, 40), .8); ring_line(s, 862, 118, 130, 30, 7, (250, 220, 90), .9)
    for i in range(20): s.rect(20 + 50 * i, 262, 30, 42, ((206, 50, 40), (240, 150, 40), (90, 150, 60), (240, 220, 200))[i % 4], .55); s.rect(25 + 50 * i, 252, 20, 12, (40, 40, 40), .1)
    # Bar Loon: red-stained shelves to the ceiling, board-marked concrete either side, dried flowers on top
    s.use("LOONBAR", (150, 140, 124), .25); W, H = s.w, s.ht; s.A[:] *= (.78 + .4 * noise(H, W, 2, 30, 1.0, .4, seed=61))[..., None]; s.A[(np.arange(H) % 44) < 2] *= .6; s.M[:] = s.A * .28; s.rect(110, 10, 804, 310, (70, 30, 22), .2); halo(s, 512, 190, 420, 130, (226, 150, 84), .5, .8)
    for q in range(4):
        x0 = 118 + 200 * q; [s.rect(x0 + 190 * k, 10, 8, 310, (136, 58, 38), .4) for k in (0, 1)]
        for r in range(4): b = 96 + 72 * r; s.rect(x0, b, 198, 7, (150, 66, 42), .5); bottles(s, x0 + 12, x0 + 186, b, g, 58, .55)
    for _ in range(150): a = g.uniform(130, 890); s.line(a, 34, a + g.normal(0, 18), 34 - g.uniform(4, 26), 2, (176, 150, 110), .35); s.ball(a + g.normal(0, 10), g.uniform(6, 34), 5, 5, ((226, 206, 176), (196, 120, 90), (236, 226, 206))[int(g.integers(3))], .45, 0, .8)
    for x in (210, 410, 610, 810): s.ball(x, 52, 11, 11, (255, 226, 170), 1.0, .2, .9)
    # Belmont Inn: stainless back bar, bottles both sides, tap handles, string lights
    s.use("INNBAR", (34, 28, 32), .10); W, H = s.w, s.ht; s.rect(0, 0, W, 44, (92, 40, 34), .25); [s.ball(14 + 26 * i, 50 + 7 * (i % 3), 4, 4, ((230, 80, 255), (255, 120, 220))[i % 2], 1.0) for i in range(40)]; s.rect(330, 196, 364, 84, (160, 166, 172), .45); halo(s, 512, 200, 260, 70, (255, 220, 170), .35, .8); s.rect(330, 78, 364, 110, (20, 26, 34), .1); s.rect(330, 176, 364, 20, (120, 66, 40), .4)
    for a, b in ((16, 318), (706, 1008)): [(s.rect(a, 126 + 62 * r, b - a, 5, (200, 206, 214), .6), bottles(s, a + 6, b - 4, 126 + 62 * r, g, 56, .5)) for r in range(3)]
    for i in range(13): s.rect(362 + 23 * i, 120, 10, 58, ((200, 40, 36), (226, 150, 40), (60, 130, 70), (240, 236, 226), (40, 80, 160))[i % 5], .65); s.rect(364 + 23 * i, 186, 6, 16, (220, 224, 228), .6)
    s.rect(740, 4, 150, 36, (20, 20, 30), .1); glow_text(s, "round", "COLD BEER", 750, 8, 130, 26, (255, 90, 70), 3); s.rect(0, 284, W, 36, (70, 36, 28), .2)
    # Aalto: walnut slats, amber niche, bentwood shelf, Savoy vases and framed shapes
    s.use("AALTO"); wood(s, (150, 88, 46), .34, 71); W, H = s.w, s.ht; s.A[:, (np.arange(W) % 22) < 5] *= .5; s.M[:] = s.A * .36; s.rect(300, 40, 560, 236, (226, 140, 52), .62); halo(s, 580, 120, 260, 120, (255, 206, 120), .7)
    for r in range(3): b = 112 + 76 * r; s.rect(308, b, 544, 7, (96, 54, 30), .4); bottles(s, 318, 846, b, g, 58, .6)
    for i, (x, c) in enumerate(((70, (232, 220, 190)), (190, (196, 92, 40)), (920, (70, 110, 110)))): s.rect(x - 46, 60, 92, 124, (60, 36, 24), .2); s.rect(x - 38, 68, 76, 108, (236, 222, 190), .5); s.ball(x - 6, 112, 24, 30, c, .5, 0, .9); s.ball(x + 12, 142, 20, 18, (40, 36, 34), .3, 0, .9)
    for x in (110, 960): s.ball(x, 250, 34, 22, (130, 180, 170), .5, .5, .5)
    # The Midnight Society: pressed metal, magenta light, a neon moon over the bottles
    s.use("MIDN", (44, 28, 46), .18); W, H = s.w, s.ht; yy, xx = np.mgrid[0:H, 0:W]; s.A[:] *= (.8 + .35 * (((xx % 64 - 32) ** 2 + (yy % 64 - 32) ** 2) < 400))[..., None]; halo(s, 400, 120, 360, 130, (230, 40, 130), .55); halo(s, 820, 150, 180, 120, (70, 60, 200), .5)
    for r in range(3): b = 110 + 80 * r; s.rect(60, b, 660, 6, (240, 120, 190), .8); bottles(s, 70, 712, b, g, 60, .5)
    ring_line(s, 858, 110, 64, 64, 8, (255, 220, 160), 1.0); s.paint(s.disc(884, 96, 54), (48, 26, 50), .2); glow_text(s, "script", "Midnight", 752, 200, 230, 76, (255, 70, 120), 5)
    s.use("PHO", (30, 66, 58), .30); W, H = s.w, s.ht; s.rect(0, 210, W, 110, (96, 58, 36), .28); ring_line(s, 256, 120, 92, 92, 9, GOLD, .7); ring_line(s, 256, 120, 76, 76, 3, GOLD, .7); [s.line(256 + 30 * k, 120 - 76 * math.cos(k * .4), 256 + 30 * k, 120 + 76 * math.cos(k * .4), 3, GOLD, .6) for k in (-2, -1, 0, 1, 2)]; [s.line(182, 120 + 28 * k, 330, 120 + 28 * k, 3, GOLD, .6) for k in (-1, 0, 1)]
    for x in (40, 110, 400, 470): s.ball(x, 60, 22, 18, (255, 150, 60), .95, .1, .9); s.line(x, 0, x, 42, 2, INK)
    for r in range(2): s.rect(14, 170 + 44 * r, 120, 5, (150, 96, 56), .4); bottles(s, 18, 130, 170 + 44 * r, g, 36, .5); [s.ball(390 + 26 * i, 160 + 44 * r, 11, 9, (246, 242, 230), .5, .2, .8) for i in range(5)]; s.rect(378, 170 + 44 * r, 126, 5, (150, 96, 56), .4)
    s.use("THAI", (236, 160, 60), .42); W, H = s.w, s.ht; s.rect(0, 220, W, 100, (150, 60, 40), .3); [s.line(x, 200, x + 30, 30, 3, (200, 110, 40), .4) for x in range(-20, 520, 34)]; s.rect(150, 30, 212, 150, (30, 28, 28), .1); s.paint(s.text("chalk", "PAD THAI", 176, 42, 160, 28), (250, 220, 120), .9); [s.rect(170, 84 + 15 * i, int(g.integers(90, 150)), 5, (236, 230, 214), .7) for i in range(6)]
    for x in (70, 442): s.ball(x, 110, 44, 50, (196, 40, 44), .6, .2, .6); s.ball(x, 110, 22, 28, (250, 210, 90), .8, .3, .7)
    [s.ball(30 + 50 * i, 210, 15, 15, (255, 224, 160), 1.0, .2, .9) for i in range(10)]
    s.use("PIZZA", (236, 232, 222), .42); W, H = s.w, s.ht; [s.rect(40 * i, 0, 20, 34, (196, 40, 38), .5) for i in range(13)]; s.rect(20, 50, 240, 130, (26, 26, 28), .1); s.paint(s.text("hum", "SLICES", 40, 58, 200, 34), (250, 90, 70), .95); [s.rect(40, 104 + 15 * i, int(g.integers(90, 160)), 5, (238, 232, 220), .7) for i in range(5)]; s.rect(290, 60, 200, 150, (150, 154, 156), .3)
    for r in range(2): s.rect(304, 74 + 66 * r, 172, 52, (40, 34, 30), .1); s.rect(314, 90 + 66 * r, 152, 30, (255, 150, 60), .95); s.ball(390, 112 + 66 * r, 56, 7, (236, 180, 90), .9, .1, .8)
    for i in range(5): s.ball(54 + 100 * i, 268, 44, 15, (206, 140, 70), .6, .1, .8); s.ball(54 + 100 * i, 265, 37, 11, (226, 110, 50), .65, .1, .85); [s.ball(54 + 100 * i + q, 265 + (q % 5) - 2, 5, 3, (160, 36, 30), .6) for q in (-22, -8, 7, 21)]
    s.use("SUGAR", (96, 40, 66), .28); W, H = s.w, s.ht; halo(s, 256, 120, 220, 110, (255, 140, 150), .5, .9); s.rect(60, 40, 392, 210, (70, 36, 44), .3)
    for r in range(3): b = 104 + 66 * r; s.rect(66, b, 380, 5, GOLD, .7); bottles(s, 74, 440, b, g, 52, .55)
    glow_text(s, "script", "sugar", 176, 2, 160, 46, (255, 150, 170), 4); [s.ball(24 + 464 * k, 100 + 44 * j, 15, 15, (255, 206, 180), .95, .2, .9) for k in (0, 1) for j in range(3)]
    for i, (wall, cur, lamp) in enumerate((((238, 206, 156), (246, 232, 206), 1.0), ((186, 190, 196), (222, 222, 220), .30), ((226, 190, 140), (190, 120, 84), .85), ((96, 104, 116), (176, 180, 184), .12))):                                 # flats: lit, curtained, warm, dark
        s.use(f"APT{i}", wall, .62 * lamp + .04); W, H = s.w, s.ht; s.rect(0, 244, W, 76, (110, 78, 54), .30 * lamp + .02); halo(s, 180, 104, 70, 70, (255, 226, 166), .6 * lamp); s.rect(0, 0, W, 16, W_, .6 * lamp)
        s.rect(20, 190, 116, 62, (96, 104, 112), .25 * lamp); s.rect(28, 174, 100, 26, (120, 128, 136), .25 * lamp); s.rect(60, 84, 56, 44, (70, 92, 100), .3 * lamp); s.rect(176, 122, 6, 110, (60, 54, 50), .2); s.paint(fill((H, W), [[(160, 124), (198, 124), (190, 92), (168, 92)]]), (255, 232, 180), 1.0 * lamp)
        for a, b in ((0, 34), (W - 38, W)) if i != 1 else ((0, 120), (150, W)): k = (slice(0, H), slice(a, b)); f = .74 + .26 * np.abs(np.sin(np.arange(b - a) / 6.0)); s.A[k] = np.array(cur) / 255 * f[None, :, None]; s.M[k] = s.A[k] * (.45 * lamp + .03)
    s.use("COOKIE", (244, 226, 196), .55); W, H = s.w, s.ht; s.rect(0, 0, W, 10, (255, 244, 220), 1.0)
    for r in range(3):
        b = 76 + 80 * r; s.rect(0, b, W, 7, (190, 150, 104), .55)
        for i in range(13): x = 22 + 39 * i + 3 * (r % 2); c = ((190, 126, 66), (206, 150, 84), (120, 72, 44), (214, 166, 110))[(i // 4 + r) % 4]; [(s.ball(x, b - 9 - 14 * q, 17, 9, c, .6, .1, .7), [s.ball(x + e, b - 11 - 14 * q + (e % 3), 2.5, 2, (60, 34, 24), .4) for e in (-8, -1, 7)]) for q in range(3)]
    s.use("VINTAGE", (214, 150, 110), .32); W, H = s.w, s.ht; s.rect(0, 0, W, 14, (255, 236, 206), .8)
    for r in range(2):
        y = 30 + 112 * r; s.rect(0, y, W, 5, (60, 56, 54), .2); x = 8
        while x < W - 20: w = int(g.integers(13, 22)); h = int(g.integers(66, 94)); c = np.clip(np.array((226, 206, 190)) * g.uniform(.2, 1.1, 3), 0, 255); s.rect(x, y + 10, w, h, c, .36); s.rect(x + w * .6, y + 10, w * .25, h, c * .7, .3); s.line(x + w / 2, y + 2, x + w / 2, y + 10, 2, (200, 200, 200), .3); x += w + int(g.integers(1, 5))
    s.use("TAQ", (240, 190, 84), .42); W, H = s.w, s.ht; [s.paint(fill((H, W), [[(64 * i, 0), (64 * i + 60, 0), (64 * i + 60, 30), (64 * i + 45, 44), (64 * i + 30, 30), (64 * i + 15, 44), (64 * i, 30)]]), ((226, 50, 90), (60, 160, 170), (250, 220, 70), (110, 170, 70))[i % 4], .7) for i in range(8)]
    s.rect(20, 60, 300, 130, (30, 46, 40), .12); s.paint(s.text("round", "TACOS", 40, 68, 120, 30), (250, 220, 90), .95); s.paint(s.text("round", "GUISADOS", 176, 72, 130, 22), (240, 120, 90), .9); [s.rect(40 + 140 * (i % 2), 110 + 16 * (i // 2), int(g.integers(70, 112)), 5, W_, .7) for i in range(10)]
    for i in range(5): s.ball(352 + 34 * i, 170, 13, 26, ((226, 120, 40), (190, 40, 50), (240, 220, 190))[i % 3], .6, .3, .6)
    s.rect(336, 198, 160, 6, (120, 72, 44), .4); s.rect(0, 220, W, 36, (60, 140, 130), .35)
    s.use("LACE", (226, 220, 204), .22); yy, xx = np.mgrid[0:s.ht, 0:s.w] + .5; s.A[:] *= (.74 + .22 * np.abs(np.sin(xx / 11)) + .08 * ((xx // 5 + yy // 5) % 2))[..., None]; s.M[:] = s.A * .24
    s.use("STAIR", (222, 206, 170), .45); W, H = s.w, s.ht; [s.rect(60 + 6 * i, 236 - 20 * i, 136 - 12 * i, 20, np.array((150, 96, 60)) * (1 - .05 * i), .35) for i in range(8)]; [s.rect(60 + 6 * i, 236 - 20 * i, 136 - 12 * i, 3, (236, 206, 160), .5) for i in range(8)]; s.ball(128, 34, 18, 14, (255, 236, 190), 1.0, .2, .9); s.line(58, 190, 104, 40, 5, (90, 54, 34), .3)
    return np.clip(s.a, .004, 1), normal_from(s.h, 1.4), np.dstack([np.ones((N, N)), s.r, met]), np.clip(s.e, 0, 1)


# ------------------------------------------------------------------------------------------------ brick, facade and ground sheets
TONES = {"BRED": ((72, 30, 30), (98, 38, 36), (118, 46, 40), (134, 56, 46), (152, 74, 60)), "BTAN": ((104, 74, 66), (134, 102, 86), (154, 122, 102), (168, 136, 114), (186, 156, 132)), "BORG": ((126, 78, 56), (160, 108, 76), (180, 128, 92), (196, 146, 108), (212, 168, 132))}


def brick_band(k, h, hm, wm):
    """36 courses of 45 bricks. Three fired colours, and a painted one that takes its colour from the vertices."""
    i = list(BBANDS).index(k); g = np.random.default_rng(190 + i); R, C = 36, 45; y, x = np.mgrid[0:h, 0:N] + .5; r = np.minimum((y / h * R).astype(int), R - 1); xs = (x / N * C + (r % 2) * .5) % C; c = xs.astype(int) % C; fx, fy = xs - np.floor(xs), y / h * R - r
    e = np.minimum(np.minimum(fx, 1 - fx) * N / C, np.minimum(fy, 1 - fy) * h / R) - 1.1; j = np.clip(1 - e, 0, 1); r1, r2 = g.random((R, C))[r, c], g.random((R, C))[r, c]; fine, mid = noise(h, N, hm, wm, .3, 20, seed=31 + i), noise(h, N, hm, wm, 1.2, .3, seed=41 + i)
    if k == "BPNT":
        wear = np.clip((noise(h, N, hm, wm, 1.5, .2, seed=51) - .60) * 3, 0, 1); a = (.90 + .06 * (r1 - .5) + .10 * (mid - .5) + .07 * (fine - .5) + .10 * wear)[..., None] * (1 - .26 * j[..., None]) * np.ones(3); return a, .55 * np.clip(e / 3, 0, 1) + .1 * fine + .08 * r2, .62 + .12 * mid, 0
    a = ramp(.10 + .72 * r1 + .40 * (mid - .5), *TONES[k]) * (.90 + .20 * fine)[..., None]; a[r2 > (.90 if k == "BRED" else .84)] *= np.array([.72, .66, .70]); mort = np.array({"BRED": (.40, .34, .31), "BTAN": (.36, .32, .29), "BORG": (.56, .50, .44)}[k])
    return a * (1 - j[..., None]) + mort * (.85 + .3 * fine)[..., None] * j[..., None], np.clip(e / 3, 0, 1) * (.75 + .2 * r2) + .15 * fine, .72 + .18 * j, 0


def facade_band(k, h, hm, wm):
    """albedo, height, roughness, metal for one band of the facade sheet."""
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 100 + 17 * s + len(k) * 7 + ord(k[0])); fine, mid = n(.3, 20, s=1), n(1.2, .4, s=2); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N)); tri = lambda a, t=(1, 1, 1): a[..., None] * np.array(t, float)
    if k == "STUCCO": a = one * (.94 + .06 * (mid - .3) + .10 * (fine - .5)) * (1 - .06 * np.clip((n(1.4, .2, 3, 5) - .55) * 4, 0, 1)); return tri(a), .6 * fine + .3 * mid, .90 * one, 0
    if k == "CONCRETE":
        pw, ph = N / 6, h / 3; u, v = x % pw, y % ph; jt = np.clip(1.6 - np.minimum(np.minimum(u, pw - u), np.minimum(v, ph - v)), 0, 1); a = (.62 + .20 * (mid - .5) + .12 * (fine - .5)) * (1 - .30 * jt); return tri(a, (1, .985, .955)), .3 * fine + .3 * mid - .8 * jt, .84 * one, 0
    if k == "LAP": p = (y / h * 8) % 1; bd = (y / h * 8).astype(int); tone = np.random.default_rng(6).random((8, 6))[bd % 8, ((x + bd * 377) // 342) % 6]; a = (.84 + .16 * p) * (.95 + .05 * tone + .10 * (mid - .5) + .05 * (fine - .5)); a = np.where(p < .08, a * .45, a); a = np.where((x + bd * 377) % 342 < 2, a * .7, a); return tri(a), 1 - p, .62 * one, 0
    if k == "SHAKE":                                    # painted shingles of uneven width, slightly ragged butts
        q = np.random.default_rng(12); rw = (y / h * 8).astype(int); p = (y / h * 8) % 1; a = np.ones((h, N)); tn = np.zeros((h, N)); ed = np.zeros((h, N), bool)
        for r in range(8):
            X = np.cumsum(q.uniform(22, 58, 70)); X = X[X < N - 20]; i = np.searchsorted(X, x[0]); t = q.random(len(X) + 1); m = rw == r; tn[m] = np.tile(t[i], (int(m[:, 0].sum()), 1)).ravel(); ed[m] = np.tile(np.min(np.abs(x[0][:, None] - X[None]), 1) < 1.3, (int(m[:, 0].sum()), 1)).ravel()
        a = (.86 + .10 * tn + .10 * (mid - .5) + .06 * (fine - .5)) * (.90 + .10 * p); a = np.where(ed | (p < .09), a * .55, a); return tri(a), .7 * (1 - p) + .3 * tn - .5 * ed, .80 * one, 0
    if k == "TILE": cw, ch = N / 84, h / 5; u, v = x % cw, y % ch; j = np.clip(1.8 - np.minimum(np.minimum(u, cw - u), np.minimum(v, ch - v)), 0, 1); a = .055 + .03 * (mid - .5); return tri(a * (1 - j) + .42 * j), .8 * (1 - j), np.where(j > .5, .8, .14), 0
    if k == "CORR": p = (x % 16) / 16; rib = .5 + .5 * np.sin(2 * math.pi * p); rust = np.clip((n(1.3, .3, 9, 4) - .42) * 3, 0, 1); a = (.72 + .28 * rib) * (.95 + .2 * (mid - .5)); return tri(a) * (1 - .30 * rust[..., None] * np.array([.3, .8, 1.1])), rib, .62 + .2 * rust, .20
    if k == "WOOD": gr = noise(h, N, hm * 9, wm * .7, 1.0, .5, seed=61); pl = y % 21 < 1.5; a = (.68 + .55 * gr) * np.where(pl, .55, 1) * (.92 + .16 * np.random.default_rng(3).random(8)[np.minimum(y // 21, 7)]); return tri(a, (1, .97, .92)), gr * .5 - pl, .60 * one, 0
    if k == "CANVAS": wv = .5 + .25 * np.sin(x * 2.1) * np.sin(y * 2.1); st = np.clip((n(1.3, .2, 3, 6) - .55) * 3, 0, 1); a = (.90 + .08 * wv + .12 * (mid - .5)) * (1 - .12 * st) * np.where(x % 341 < 3, .8, 1); return tri(a), .3 * wv + .3 * mid, .92 * one, 0
    if k == "PANEL": pw = N / 8; u, v = np.minimum(x % pw, pw - x % pw), np.minimum(y, h - 1 - y); d = np.minimum(u, v); gv = np.clip(1 - np.abs(d - 20) / 3, 0, 1); ra = (d > 26) * 1.0; a = (.92 + .06 * (mid - .5)) * (1 - .40 * gv) * (1 - .10 * (d < 20)); return tri(a), .5 + .3 * ra - .5 * gv, .50 * one, 0
    if k == "METAL": return tri(one * (.90 + .12 * mid)), .5 * one, .30 + .18 * mid, .75
    if k == "STEEL": return tri(one * (.90 + .14 * (mid - .3))), .5 + .1 * fine, .46 + .16 * mid, .35
    return tri(.92 + .08 * mid + .04 * (fine - .5)), .5 + .1 * fine, .48 + .12 * mid, 0                # PAINT


def ground_band(k, h, hm, wm):
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 300 + 13 * s + ord(k[0]) + len(k)); fine, mid = n(.25, 30, s=1), n(1.3, .3, s=2); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N)); tri = lambda a, t=(1, 1, 1): a[..., None] * np.array(t, float)
    if k == "MEMB": d = np.clip((n(1.3, .15, 4, 3) - .55) * 3, 0, 1); lap = np.clip(1 - np.abs(x % 256 - 128) / 2.5, 0, 1); a = .86 - .12 * d * (.6 + .6 * fine) - .10 * lap + .05 * (fine - .5); return tri(a, (.99, 1, .99)), .2 * fine + .5 * lap - .2 * d, .62 + .25 * d, 0
    if k == "FLAG":                                     # 1.5 m scored walk, aggregate, stains and gum
        q = np.maximum(np.clip(1 - (np.minimum(x % 256.0, 256 - x % 256.0) - 1.5) / 2, 0, 1), np.clip(1 - (np.minimum(y % (h / 2), h / 2 - y % (h / 2)) - 1.5) / 1.5, 0, 1)); gum = n(0, 5, 12, 3) > .965; st = np.clip((n(1.4, .2, 3, 7) - .55) * 3, 0, 1); a = np.where(gum, .78, 1) * (.58 + .12 * (mid - .5) + .14 * (fine - .5)) * (1 - .12 * st) * (1 - .42 * q); return tri(a, (1, .985, .95)), .4 * fine + .3 * mid - .9 * q, .90 - .06 * mid, 0
    if k == "SHINGLE": ch = h / 24; r = (y // ch).astype(int); cw = N / 64; c = ((x + (r % 2) * cw / 2) // cw).astype(int) % 64; t = np.random.default_rng(8).random((24, 64))[r % 24, c]; v = (y % ch) / ch; e = ((x + (r % 2) * cw / 2) % cw < 1.5) | (v > .90); a = (.36 + .12 * t + .22 * (fine - .5) + .10 * (mid - .5)) * np.where(e, .6, 1); return tri(a, (1, 1, 1.01)), .6 * fine + .6 * v - .6 * e, .95 * one, 0
    return ramp(.2 + .8 * (fine - .1), (48, 36, 28), (78, 60, 46), (116, 94, 74)), fine, .96 * one, 0       # SOIL


def sheet(mat, fn, ks):
    al, nr, om = np.zeros((N, N, 3)), np.zeros((N, N, 3)), np.ones((N, N, 3)); bands, rows = SHEETS[mat]
    for k, (h, hm, wm, _) in bands.items():
        r = slice(*rows[k]); t = fn(k, h, hm, wm); ht = np.broadcast_to(t[1], (h, N)).astype(float); al[r] = np.clip(t[0], .004, 1); nr[r] = normal_from(ht, ks.get(k, 1.6)); om[r, :, 0] = np.clip(.72 + .5 * blur(ht, 2), .6, 1); om[r, :, 1] = np.clip(t[2], .05, 1); om[r, :, 2] = t[3]
    return al, nr, om


def textures():
    """Material -> (albedo, normal, ORM[, emission]); the cutouts are (RGBA albedo, emission). Every sheet is 2048 x 2048."""
    return {"BR_Brick": sheet("BR_Brick", brick_band, {"BPNT": 1.8, "BRED": 2.2, "BTAN": 2.2, "BORG": 2.2}), "BR_Facade": sheet("BR_Facade", facade_band, {"PAINT": .4, "STEEL": .5, "METAL": .4, "CORR": 2.4, "LAP": 2.0, "SHAKE": 2.0, "PANEL": 2.0}),
            "BR_RoofGround": sheet("BR_RoofGround", ground_band, {"SHINGLE": 2.2}), "BR_Interior": tex_interior(), "BR_Signage": tex_signage(), "BR_DecalCutouts": tex_cutouts()}


# ------------------------------------------------------------------------------------------------ Blender: materials, objects, export
def load_img(tmp, name, a, data):
    """Write the PNG to disk, load it, reload it from disk, then pack: generated buffers can embed black in 5.3."""
    p = tmp / f"{name}.png"; write_png(p, a); im = bpy.data.images.load(str(p)); im.name = name; im.colorspace_settings.name = "Non-Color" if data else "sRGB"; im.reload(); im.pack(); return im


GLASS = {"BR_GlassClear": ((.050, .060, .062), .22, .05), "BR_GlassTint": ((.030, .038, .046), .48, .06)}
CUTOUT, CUTOFF = "BR_DecalCutouts", .45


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
        if emi is not None: L(node(load_img(tmp, name + "_emission", emi, False)).outputs["Color"], bs.inputs["Emission Color"]); bs.inputs["Emission Strength"].default_value = {"BR_Signage": 1.7, "BR_Interior": 1.1}.get(name, 1.3)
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
    root = bpy.data.objects.new("Belmont33Row_Markers", None); sc.objects.link(root)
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
KINDS = {"BOX_": 120, "FLOOR_": 60, "PROP_": 60, "POLE_": 6}                                       # least number of each marker kind
# What to cut out of the old city shell: each rectangle holds our old buildings and nothing of a neighbour's. (x, z, width, depth)
SHELL_CUTS = [((-665.20, -639.60, 35.10, 19.80), ("1S1E01AB-22900-B1", "1S1E01AB-22700-B3", "1S1E01AB-22600-B1")), ((-629.90, -639.75, 16.20, 15.98), ("1S1E01AB-22500-B2",)), ((-614.20, -637.10, 10.10, 29.50), ("1S1E01AB-22400-B2",)),
              ((-604.10, -637.50, 13.30, 21.00), ()), ((-588.50, -637.50, 15.30, 22.50), ("1S1E01AB-22200-B2",)), ((-604.60, -676.57, 31.40, 20.90), ("1S1E01AB-23000-B1",))]
# Centres of the old collision boxes in sim_v4_instances.json
OLD_OBBS = [(-659.0, -630.7), (-648.0, -629.6), (-636.6, -629.9), (-621.5, -631.6), (-609.2, -622.3), (-580.9, -626.2), (-588.9, -666.4)]
HMART = "1S1E01AB-23100-B3"                             # already a hero of its own; its old shell is cut by its own entry


def check_geometry():
    """Everything that can be proved without Blender. Returns the triangle count."""
    tris, stats, mats = 0, {}, {}; lo, hi = np.full(3, 1e9), np.full(3, -1e9); S_, N_ = [np.full(3, 1e9), np.full(3, -1e9)], [np.full(3, 1e9), np.full(3, -1e9)]
    for m, regs in (("BR_Interior", IREG), ("BR_Signage", SREG), ("BR_DecalCutouts", CREG)):         # pictures must not overlap each other
        seen = np.zeros((N // 16, N // 16), int)
        for n, (x, y, w, h) in regs.items(): assert not any(q % 16 for q in (x, y, w, h)) and x + w <= N and y + h <= (SW_Y if m == "BR_Signage" else N) and (m != "BR_Interior" or y >= 512), n; seen[y // 16:(y + h) // 16, x // 16:(x + w) // 16] += 1
        assert seen.max() == 1, f"{m} pictures overlap"
    for (o, m), b in BUCKETS.items():
        v = np.array(b.v); assert np.isfinite(v).all() and np.isfinite(np.array(b.uv)).all(), (o, m); assert len(b.v) == len(b.uv) == len(b.c) and len(b.f) == len(b.s), (o, m)
        t = sum(len(f) - 2 for f in b.f); tris += t; stats[o] = stats.get(o, 0) + t; mats[m] = mats.get(m, 0) + t; lo, hi = np.minimum(lo, v.min(0)), np.maximum(hi, v.max(0)); assert min(np.linalg.norm(normal([v[i] for i in f])) for f in b.f) > 1e-7, (o, m, "degenerate face")
        for side, sel in ((S_, v[:, 2] > -647), (N_, v[:, 2] <= -647)):
            if sel.any(): side[0], side[1] = np.minimum(side[0], v[sel].min(0)), np.maximum(side[1], v[sel].max(0))
        vv = np.array(b.uv)[:, 1]; assert vv.min() >= 0 and vv.max() <= 1, (o, m, "v leaves the sheet")
    print(f"grade {DEM_MIN:.2f}, foundations to {Y_SKIRT:.2f}; floors {F00:.2f} .. {F57:.2f}"); print("triangles", stats, "total", tris); print("by material", mats)
    kinds = {k: sum(m[0].startswith(k) for m in MARK) for k in KINDS}; print("markers", len(MARK), kinds); print("bounds", lo.round(3), hi.round(3)); print("  south side", S_[0].round(3), S_[1].round(3)); print("  north side", N_[0].round(3), N_[1].round(3))
    print("suggested shell_cuts", [r for r, _ in SHELL_CUTS]); print("old_obbs", OLD_OBBS)
    assert set(stats) == set(OBJECTS) and set(mats) == set(MATS), (stats, mats); check_bounds(lo, hi)
    assert S_[0][2] >= KERB_S - .001 and N_[1][2] <= KERB_N + .001 and S_[1][0] <= KERB_E, ("something stands on the asphalt", S_[0][2], N_[1][2], S_[1][0]); assert N_[0][0] >= -603.9, ("reaches into H Mart", N_[0][0])
    assert MIN_TRIS <= tris <= MAX_TRIS, f"{tris} triangles"; assert sum(kinds.values()) == len(MARK) and all(kinds[k] >= v for k, v in KINDS.items()), kinds; check_markers(); check_shell_cuts(); return tris


def check_bounds(lo, hi):
    """Walls stay on the plots; only cornices, awnings, paving and sidewalk furniture may reach past them."""
    for got, a, b, what in ((lo[0], B3300[0] - .62, B3300[0], "west"), (hi[0], B3356[1], KERB_E, "east"), (lo[2], -676.55, -676.30, "north"), (hi[2], B3336[3], B3336[3] + .30, "south"), (lo[1], Y_SKIRT - .01, Y_SKIRT + .01, "foundation"), (hi[1], F36 + 10.3, F36 + 11.4, "top")): assert a - .01 <= got <= b + .01, f"{what}: {got:.3f} outside {a:.3f} .. {b:.3f}"
    assert DEM_MIN - Y_SKIRT >= 1.20, "foundation too shallow"
    for (i, R), B in zip(((i, RINGS[i]) for i in ("1S1E01AB-22500-B2", "1S1E01AB-22400-B2", "1S1E01AB-22200-B2", "1S1E01AB-23000-B1")), (B3326, B3336, B3356, B3357)): assert min(p[0] for p in R) - .55 < B[0] and B[1] < max(p[0] for p in R) + .60 and min(p[1] for p in R) - .1 < B[2] and B[3] < max(p[1] for p in R) + .1, (i, "leaves its survey footprint")
    for B, f in zip(ALL_B, (F00, F12, F20, F26, F36, F42, F56, F57)):
        zs = (B[3] - 8.6, B[3]) if B is B3357 else (B[2], B[2] + 8.0); g = max(dem(x, z) for x in np.arange(B[0], B[1], 1.0) for z in np.arange(zs[0], zs[1], 1.0)); assert g < f - .01, f"terrain at {g:.2f} breaks through the floor at {f:.2f}"


def check_markers():
    """Every collider is a right-handed, unsheared box with real size, and every way in is level and clear."""
    for n, p, R, s in MARK: assert np.allclose(R.T @ R, np.eye(3), atol=1e-6) and np.linalg.det(R) > .999 and min(s) > .01, (n, s)
    names, P, RR, SS = [m[0] for m in MARK], np.array([m[1] for m in MARK]), np.array([m[2] for m in MARK]), np.array([m[3] for m in MARK]) / 2
    fl = np.array([n.startswith("FLOOR") for n in names]); blk = np.array([n.startswith(("BOX_", "PROP_")) for n in names]); pol = np.array([n.startswith("POLE_") for n in names])

    def ground(x, z, f):
        up = RR[fl][:, :, 1]; q = V(x, f + .8, z); y = q[1] - (((q - P[fl]) * up).sum(1) - SS[fl][:, 1]) / up[:, 1]; d = np.stack([np.full(len(y), x), y, np.full(len(y), z)], 1) - P[fl]; l = np.abs(np.einsum("nij,ni->nj", RR[fl], d)) - SS[fl]
        ok = (y < f + .5) & (l.max(1) < 1e-3); return y[ok].max() if ok.any() else -1e9                # highest walkable surface below head height

    def hits(x, y, z, r, poles=False):
        l = np.abs(np.einsum("nij,ni->nj", RR, V(x, y + 1.0, z) - P)) - SS; h = blk & (l[:, 0] < r) & (l[:, 1] < .6) & (l[:, 2] < r)
        if poles: h |= pol & (np.hypot(P[:, 0] - x, P[:, 2] - z) < r + .08)
        return [names[i] for i in np.flatnonzero(h)]
    for name, w, u, f, deep in DOORS:                   # a walker 1.7 m tall going in from the sidewalk
        last = walk(*w.xz(u, .3)) + .012
        for d in np.linspace(.3, -deep, 70):
            x, z = w.xz(u, d); y = ground(x, z, f); assert y > -1e8, f"{name}: no floor at {d:.2f}"; assert abs(y - last) < .09, f"{name}: step of {y - last:.3f} m at {d:.2f}"; last = y; b = hits(x, y, z, .25); assert not b, f"{b} blocks {name} at {d:.2f} ({x:.2f}, {z:.2f})"
        assert abs(last - f) < .03, f"{name}: ends {last - f:+.3f} m off the floor"
    for line in ([(-664.3, -638.75), (-653.0, -638.75), (-651.5, -638.20), (-638.4, -638.20), (-637.6, -638.79), (-630.4, -638.79), (-628.4, -639.24), (-626.2, -639.24), (-624.0, -638.80), (-621.7, -638.80), (-621.1, -639.22), (-614.9, -639.24), (-613.0, -638.6), (-574.2, -638.6), (-571.0, -636.5), (-570.9, -616.5)], [(-603.6, -654.15), (-574.2, -654.15)]):
        for (ax, az), (bx, bz) in zip(line, line[1:]):  # both public walks stay open from end to end
            for t in np.linspace(0, 1, max(2, int(math.hypot(bx - ax, bz - az) / .15))): x, z = ax + (bx - ax) * t, az + (bz - az) * t; h = hits(x, walk(x, z), z, .28, True); assert not h, f"{h} blocks the sidewalk at {x:.1f}, {z:.1f}"; assert ground(x, z, walk(x, z)) > -1e8, f"no sidewalk at {x:.1f}, {z:.1f}"
    print(f"{len(DOORS)} entrances walked: {', '.join(d[0] for d in DOORS)}; sidewalks clear")


def check_shell_cuts():
    """The rectangles cover our survey footprints and keep clear of every other surveyed building but H Mart's, which is a hero already."""
    for (x, z, w, d), ids in SHELL_CUTS:
        for i in ids: assert all(x < a < x + w and z < b < z + d for a, b in RINGS[i]), i
        for o, ring in OTHERS: assert o == HMART or not any(x < a + (c - a) * t < x + w and z < b + (e - b) * t < z + d for (a, b), (c, e) in zip(ring, ring[1:]) for t in np.linspace(0, 1, 41)), f"shell_cut {x, z} reaches {o}"


def verify_glb(path):
    data = path.read_bytes(); n = struct.unpack_from("<I", data, 12)[0]; g = json.loads(data[20:20 + n]); blob = data[28 + n:]; tris, lo, hi = 0, np.full(3, 1e9), np.full(3, -1e9); names = {q["name"]: q for q in g["nodes"]}
    for q in (*OBJECTS, "Belmont33Row_Markers"): assert q in names, f"missing node {q}"
    for q in OBJECTS: assert not any(k in names[q] for k in ("translation", "rotation", "scale", "matrix")), f"{q} is not at the origin"
    kids = [g["nodes"][i]["name"] for i in names["Belmont33Row_Markers"]["children"]]; assert len(kids) == len(MARK) and all(sum(k.startswith(p) for k in kids) >= v for p, v in KINDS.items())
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
    for k in ("BR_Interior", "BR_Signage", CUTOUT): assert "emissiveTexture" in mats[k], k
    alpha = g["textures"][mats[CUTOUT]["pbrMetallicRoughness"]["baseColorTexture"]["index"]]["source"]; assert len(g["images"]) == 19, len(g["images"]); tmp = Path(tempfile.mkdtemp(prefix="belmont33_verify_"))
    try:
        for i, im in enumerate(g["images"]):
            bv = g["bufferViews"][im["bufferView"]]; raw = blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]; assert raw[:8] == b"\x89PNG\r\n\x1a\n", im.get("name"); assert i != alpha or raw[25] == 6, "the cutout sheet lost its alpha"
            p = tmp / f"{i}.png"; p.write_bytes(raw); q = bpy.data.images.load(str(p)); q.colorspace_settings.name = "Non-Color"; a = np.empty(len(q.pixels), np.float32); q.pixels.foreach_get(a); a = a.reshape(-1, q.channels)[:, :3]
            print(f"  PNG {im.get('name', i):<28} {q.size[0]}x{q.size[1]}  max {a.max() * 255:.0f}  mean {a.mean() * 255:.0f}  {len(raw) / 1e6:.2f} MB"); assert tuple(q.size) == (N, N) and a.max() > .5 and a.std() > .005, f"{im.get('name')} is black, flat or the wrong size"; bpy.data.images.remove(q)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    print(f"RESULT {path.name}: {tris} tris, {len(mats)} materials, {len(g['images'])} PNGs, {len(kids)} markers, {len(data) / 1e6:.1f} MB, bounds {lo.round(2)} .. {hi.round(2)}")


# ------------------------------------------------------------------------------------------------ inspection sheet
VIEWS = [("south_row_from_hmart", (-641.5, F20 + 2.6, -656.0), (-642.0, F20 + 3.6, -637.5), 19, 1.0), ("aalto_corner_se34th", (-561.5, F56 + 2.4, -650.5), (-583.5, F56 + 3.4, -632.0), 24, 1.0),                       # name, eye, target, lens, daylight
         ("belmont_inn_meek", (-588.0, F57 + 2.0, -638.9), (-588.6, F57 + 3.4, -656.3), 19, 1.0), ("dusk_bar_loon_row", (-613.0, F26 + 1.7, -652.5), (-622.5, F26 + 3.1, -637.5), 21, .10)]


def studio_ground():
    """Street, sidewalks and yards for the render only: quads draped on the DEM, with the kerbs where the game has them."""
    out = []; cut = lambda a, b, n: np.linspace(a, b, n + 1)
    for name, xs, zs, lift in (("Street", cut(-700, -540, 40), cut(KERB_N, KERB_S, 6), .05), ("Street", cut(KERB_E, -558, 3), cut(KERB_S, -590, 12), .05), ("Sidewalk", cut(-664.6, KERB_E, 24), cut(KERB_S, ZF, 2), WALK - .01), ("Sidewalk", cut(B3356[1], KERB_E, 2), cut(ZF, -600, 10), WALK - .01), ("Sidewalk", cut(-700, KERB_E, 32), cut(-656.3, KERB_N, 2), WALK - .01),
                               ("Yard", cut(-664.6, B3356[1], 22), cut(ZF, -590, 10), 0), ("Yard", cut(-700, KERB_E, 24), cut(-700, -656.3, 8), 0)):
        out += [(name, [(x, dem(x, z) + lift, z) for x, z in ((a, d), (b, d), (b, c), (a, c))]) for a, b in zip(xs, xs[1:]) for c, d in zip(zs, zs[1:])]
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
    for name, at, to, lens, day in VIEWS:               # studio sun behind the camera each time; the real one never lights the north-facing fronts like this
        cam.location = B(at); cam.rotation_euler = (B(to) - B(at)).to_track_quat("-Z", "Y").to_euler(); cam.data.lens = lens; north = to[2] > at[2]
        so.rotation_euler = Vector(B((.45, -.70, .60 if north else -.60))).to_track_quat("-Z", "Y").to_euler(); sun.energy = 3.0 if day > .5 else 0.0; bg.inputs[0].default_value = (.42, .55, .78, 1) if day > .5 else (.16, .20, .42, 1); bg.inputs[1].default_value = .95 if day > .5 else .35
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
    bpy.ops.wm.read_factory_settings(use_empty=True); build(); tmp = Path(tempfile.mkdtemp(prefix="belmont33_tex_"))
    try:
        to_objects(make_materials(tmp, textures())); OUT.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", export_yup=True, export_apply=False, export_image_format="AUTO", export_tangents=True, export_vertex_color="ACTIVE", export_all_vertex_colors=False, export_animations=False, export_cameras=False, export_lights=False)
        patch_glb(OUT); verify_glb(OUT)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    if RENDER: render_sheet(RENDER)


if __name__ == "__main__":
    main()
