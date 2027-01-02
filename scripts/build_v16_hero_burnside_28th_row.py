#!/usr/bin/env python3
"""
V16  EAST BURNSIDE & SE 28TH "RESTAURANT ROW" HEROES  (two GLBs)
--------------------------------------------------------------------------------------------------
Blender --background --python scripts/build_v16_hero_burnside_28th_row.py [-- --only burnside24|se28th] [--render /tmp/prefix] [--out-dir DIR]
python3 scripts/build_v16_hero_burnside_28th_row.py --dry-run [--only ...] [--geometry] [--textures DIR] [--preview DIR]     geometry, budget, bounds, texture checks; no Blender (--geometry skips the textures)

burnside24  v16_hero_burnside_22nd_25th.glb       Burnside2225_Markers
  1N1E35DA-19900-B1  2201-2225 E Burnside   Heart Coffee Roasters (2211), the corner shop, and Pix-O-Matic (2225), all one surveyed building
  1N1E35DA-19200-B1  2337 E Burnside        Screen Door Eastside, NW corner of 24th
  1N1E36CC-21100-B1  2424 E Burnside        The Matador in the east hall; the shops west of it and the house at 18 SE 24th share the survey polygon
  1N1E36CC-20900-B1  2448 E Burnside        Tusk in the western 9.5 m; (ate-oh-ate) 2454, Eyela Optometry 2460, Pet Samaritan Clinic in the rest
  1N1E36CC-21000-B1  Tusk's covered patio
se28th      v16_hero_28th_kens_laurelhurst_mkt.glb   SE28thLaurelhurst_Markers
  1N1E36CC-4100-B1   304 SE 28th            Ken's Artisan Pizza, SE corner of Pine, 1927
  1N1E36CC-70000-B1  2-36 SE 28th           the Sunrose condominiums with Cheese & Crack Snack Shop (22) on the ground floor
  1N1E36CA-22400-B1  3155 E Burnside        Laurelhurst Market, 1977, with its tented cedar deck

Sources (looked at, not invented):
  data/buildings.geojson            eight surveyed footprints, projected with the repo's LocalProjection constants
  godot_sim/data/sim_runtime.json   the DEM every foundation, apron and prop stands on
  PortlandMaps Winter + Summer 2024 roofs, plant, skylights, balconies, umbrellas, the Pix vineyard, the Laurelhurst Market tent and glass canopy
  Wikimedia Commons                 Heart front 2014; Screen Door front 2010; The Matador 2022 and Jan 2025; Pix-O-Matic 2022 and Jan 2025; Tusk and
                                    (ate-oh-ate) Jan 2025; Ken's Jan 2025; Cheese & Crack front, counter and window bar June 2025; Laurelhurst Market 2022
  jhinteriordesign.com/tusk         Tusk front at dusk, dining room, bar, patio;   brian-coffee-spot.com 2016   Heart front, panorama, curved bar
  matadorrestaurants.com, laurelhurstmarket.com    Matador bar and garage doors; Laurelhurst Market dining room
  OpenStreetMap                     Cheese & Crack at z -1314.4, The Matador's own outline inside the larger survey polygon

Where the brief and the evidence disagree, the evidence wins:
  Heart is charcoal stucco with a black awning and two glazed garage doors; only its interior is white and wood.
  Screen Door is ochre-painted concrete block with slate-teal trim and sign, not teal brick. The one photograph found dates from 2010.
  The Matador is cream scored concrete with a black cast portal, not dark brick. The backlit steel and glass sun is real, behind the bar.
  Tusk is black lap siding with a pink neon name, sunlit and minimal inside. No exposed brick or wood on the front.
Interpretation, because no picture shows it: the south half of Ken's front, its Pine Street flank and its interior beyond the oven and the salvaged
timber; the Screen Door dining room past the front window; the Laurelhurst Market front behind the tent; the shops west of The Matador; the corner
shops at 22nd and at 28th; rear walls; the sidewalk queue benches at Screen Door (the three white umbrellas are in the 2024 aerial).
Cheese & Crack's kerbside parklet is real but stands on the roadway, so it is left out. Street trees, poles and parked cars belong to the game.

Geometry is authored in Godot world metres (x east, y up, z south) and exported 1:1, so each GLB mounts at Vector3.ZERO.
Collider volumes travel as empties under *_Markers (BOX_, FLOOR_, PROP_ centred; POLE_ at the foot; scale = size).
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
    if _py and "BURNROW_REEXEC" not in os.environ:
        os.execve(str(_py[-1]), [str(_py[-1]), *sys.argv], {**os.environ, "BURNROW_REEXEC": "1"})
    sys.exit("numpy is required: run inside Blender, or use any python3 that has numpy")

try:
    import bpy
    from mathutils import Matrix, Vector
except ImportError:                                     # --dry-run
    bpy = None

ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]


def arg(flag, default=None, kind=Path):
    if flag not in ARGS: return default
    k = ARGS.index(flag) + 1
    if k >= len(ARGS) or ARGS[k].startswith("--"): sys.exit(f"{flag} needs a value")
    return kind(ARGS[k])


ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = arg("--out-dir", ROOT / "godot_sim" / "assets_v4").resolve()
RENDER = arg("--render")
LAT0, LON0 = 45.510639853548, -122.62234398286          # geo_utils.LocalProjection origin
MIN_TRIS, MAX_TRIS = 14000, 17000
N = 2048                                                # every texture is N x N
RNG = random.Random(2211)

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


_r = math.radians(LAT0); K_LAT = 111132.92 - 559.82 * math.cos(2 * _r) + 1.175 * math.cos(4 * _r); K_LON = 111412.84 * math.cos(_r) - 93.5 * math.cos(3 * _r)
project = lambda ring: [((c[0] - LON0) * K_LON, -(c[1] - LAT0) * K_LAT) for c in ring]                                        # geo_utils.LocalProjection
_GJ = json.loads((ROOT / "data/buildings.geojson").read_text())


def surveyed(bldg, n, want):
    """Footprint corners of one building, checked against the surveyed extent. Every ring here runs so that Wall(a, b) faces outward."""
    P = project(next(f for f in _GJ["features"] if f["properties"]["BLDG_ID"] == bldg)["geometry"]["coordinates"][0][:-1])
    got = (min(p[0] for p in P), max(p[0] for p in P), min(p[1] for p in P), max(p[1] for p in P))
    assert len(P) == n and all(abs(a - b) < .15 for a, b in zip(got, want)), (bldg, "the survey polygon changed", len(P), got)
    assert sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(P, P[1:] + P[:1])) < 0, (bldg, "ring direction"); return P


RING_H = surveyed("1N1E35DA-19900-B1", 14, (-1643.2, -1591.2, -1399.1, -1372.5))
RING_S = surveyed("1N1E35DA-19200-B1", 8, (-1518.3, -1506.15, -1396.05, -1372.57))
RING_M = surveyed("1N1E36CC-21100-B1", 14, (-1485.0, -1440.8, -1347.4, -1319.8))
RING_T = surveyed("1N1E36CC-20900-B1", 8, (-1425.9, -1395.0, -1347.35, -1320.0))
RING_TP = surveyed("1N1E36CC-21000-B1", 4, (-1431.0, -1425.9, -1346.8, -1338.0))
RING_K = surveyed("1N1E36CC-4100-B1", 4, (-1161.8, -1131.1, -1110.8, -1095.7))
RING_U = surveyed("1N1E36CC-70000-B1", 8, (-1160.3, -1136.9, -1349.7, -1288.1))
RING_L = surveyed("1N1E36CA-22400-B1", 8, (-770.8, -751.9, -1402.3, -1388.2))
OTHERS = []                                             # neighbours within reach, for the shell_cut check
for _f in _GJ["features"]:
    for _p in ([_f["geometry"]["coordinates"]] if _f["geometry"]["type"] == "Polygon" else _f["geometry"]["coordinates"]):
        _q = project(_p[0])
        if (-1720 < _q[0][0] < -1330 or -1260 < _q[0][0] < -1060 or -840 < _q[0][0] < -700) and -1470 < _q[0][1] < -1040: OTHERS.append((_f["properties"]["BLDG_ID"], _q))
del _GJ

WALK = .21                                              # public walks lie this far above the DEM (pbot_sidewalks_v4 measures .15 to .22 here)
walk = lambda x, z: dem(x, z) + WALK
KERB_N, KERB_S = -1368.9, -1350.6                       # kerbs on E Burnside, from the aerials; the road mesh starts at -1365 and -1354


def dem_min(R):
    return min(dem(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t) for a, b in zip(R, R[1:] + R[:1]) for t in np.linspace(0, 1, 21))


Y_SKIRT = 0.0                                           # foot of the foundation under the building in hand, set by begin()
F_H, F_P, F_S, F_M, F_T, F_E = 44.28, 44.30, 42.50, 42.56, 42.80, 43.06     # floors: above all terrain indoors, within a short ramp of the walk. Heart, Pix, Screen Door, Matador, Tusk, 2454-2470
F_K, F_C, F_L = 45.72, 45.32, 58.62                     # Ken's, Cheese & Crack, Laurelhurst Market's deck and floor


def srgb(r, g, b, k=1.0):
    f = lambda c: ((c / 255.0) / 12.92 if c <= 10.31 else ((c / 255.0 + 0.055) / 1.055) ** 2.4) * k
    return (f(r), f(g), f(b), 1.0)


WHITE = (1.0, 1.0, 1.0, 1.0)
BLACK, STEEL, GREYST, GALV = srgb(30, 31, 34), srgb(50, 52, 56), srgb(98, 102, 104), srgb(176, 180, 184)
OFFWHITE, COPING, CHAR, CHROME = srgb(238, 236, 231), srgb(58, 60, 66), srgb(72, 74, 78), srgb(222, 226, 230)
WAL, BRASS, TERRA, RATTAN = srgb(128, 84, 54), srgb(206, 164, 84), srgb(184, 104, 70), srgb(176, 128, 78)
HEARTC, ORANGE, PIXRED, REDBRICK = srgb(70, 77, 82), srgb(232, 84, 48), srgb(196, 48, 56), srgb(206, 112, 78)                       # Heart's stucco and chairs, Pix's walls and planters
OCHRE, SLATE = srgb(206, 160, 70), srgb(62, 88, 100)                                                                                 # Screen Door block and trim
CREAM, TCAP, IRON = srgb(232, 216, 168), srgb(166, 96, 70), srgb(36, 40, 46)                                                         # Matador walls, cap, portal
TBLACK, TAUPE, MINT, PALEW = srgb(52, 54, 60), srgb(188, 176, 160), srgb(150, 214, 186), srgb(236, 222, 196)  # Tusk siding, the shops beside it, its chairs, bleached wood
OLIVE, IPE, FIR = srgb(128, 120, 104), srgb(150, 78, 54), srgb(216, 150, 88)                                                         # Ken's brick, siding, window frames
SBLACK, BONE, SFRAME = srgb(44, 48, 58), srgb(226, 222, 210), srgb(198, 190, 174)                                                    # Sunrose siding, concrete, window frames
BURG, RUST, CEDAR, TENT = srgb(128, 52, 44), srgb(176, 72, 44), srgb(226, 148, 88), srgb(150, 154, 164)                              # Laurelhurst Market walls, half-walls, deck, tent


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
TBANDS = {"STUCCO": (384, 3.0, 16.0, True), "BLOCK": (320, 1.6, 12.8, True), "LAP": (320, 1.8, 11.52, True), "IPE": (320, 1.8, 11.52, True), "CORR": (192, 1.2, 12.8, True), "CONC": (128, 1.2, 19.2, True),
          "CANVAS": (64, 1.5, 16.0, False), "METAL": (64, .30, 8.0, False), "STEEL": (64, .30, 8.0, False), "PAINT": (64, .30, 8.0, False), "WOOD": (128, .7, 7.2, False)}
GBANDS = {"MEMB": (384, 4.0, 21.3, True), "FLAG": (384, 3.0, 16.0, True), "ASPHALT": (384, 3.0, 16.0, True), "PAVER": (256, 1.6, 12.8, True), "SOIL": (256, 2.0, 16.0, True), "DECK": (192, 1.68, 17.9, True), "TURF": (192, 1.5, 16.0, True)}
IBANDS = {"FLOORW": (128, 2.0, 16.0, True), "FLOORC": (128, 2.0, 16.0, True), "PLASTER": (64, .5, 8.0, False), "WALNUT": (96, 1.1, 8.8, False), "SUBWAY": (96, .9, 9.6, True)}


def _rows(bands, total):
    y, out = 0, {}
    for k, b in bands.items():
        out[k] = (y, y + b[0]); y += b[0]
    assert y == total, y
    return out


SHEETS = {"BR_Facade": (TBANDS, _rows(TBANDS, N)), "BR_RoofGround": (GBANDS, _rows(GBANDS, N)), "BR_Interior": (IBANDS, _rows(IBANDS, 512))}
BAND_OF = {k: m for m, (b, _) in SHEETS.items() for k in b}
# Picture regions in pixels (x, y, w, h), y down; the interior and signage sheets differ per GLB. Interior pictures start below the interior bands.
SITE_IREG = {
    "burnside24": {"HEARTB": (0, 512, 1024, 320), "CHARTS": (1024, 512, 1024, 160), "TUSKART": (1024, 672, 1024, 160), "MATBAR": (0, 832, 1024, 384), "TUSKBAR": (1024, 832, 1024, 384), "DOORK": (0, 1216, 1024, 320), "DOORW": (1024, 1216, 1024, 160),
                   "MATWALL": (1024, 1376, 1024, 160), "ATE": (0, 1536, 512, 256), "EYE": (512, 1536, 512, 256), "PET": (1024, 1536, 512, 256), "CORNER": (1536, 1536, 512, 256), "SHOPA": (0, 1792, 512, 256), "SHOPB": (512, 1792, 512, 256), "PIXIN": (1024, 1792, 512, 256),
                   "HOUSE0": (1536, 1792, 256, 256), "HOUSE1": (1792, 1792, 256, 256)},
    "se28th": {"OVEN": (0, 512, 1024, 384), "KENWALL": (1024, 512, 1024, 192), "CASE": (1024, 704, 1024, 192), "LMKIT": (0, 896, 1024, 384), "CHEESEB": (1024, 896, 1024, 384), "LMWALL": (0, 1280, 1024, 256), "CHEESEW": (1024, 1280, 1024, 256),
               "OPTIC": (0, 1536, 512, 256), "SHOPA": (512, 1536, 512, 256), "SHOPB": (1024, 1536, 512, 256), "LOBBY": (1536, 1536, 512, 256), **{f"APT{i}": (256 * i, 1792, 256, 256) for i in range(5)}, "KENSIDE": (1280, 1792, 512, 256), "BLINDS": (1792, 1792, 256, 256)}}
SITE_SREG = {
    "burnside24": {"MATADOR": (0, 0, 1024, 192), "SNAKES": (0, 192, 1024, 96), "SUN": (1024, 0, 512, 512), "MATBLADE": (1536, 0, 512, 320), "TUSK": (0, 288, 640, 288), "HEART": (640, 288, 256, 256), "COLUMN": (896, 288, 128, 640), "EAT": (1536, 320, 160, 448),
                   "ATEOH": (0, 576, 384, 512), "EYELA": (384, 576, 512, 224), "PETS": (384, 800, 512, 128), "PETDISC": (1024, 512, 256, 256), "PIXO": (1280, 512, 256, 128), "PIX": (1280, 640, 256, 128), "VEND": (1696, 320, 352, 576), "PARKING": (1024, 768, 256, 384),
                   "POSTERS": (384, 928, 512, 160), "MENU": (1280, 768, 256, 384), "HOURS": (1536, 768, 160, 192), "N2337": (1536, 960, 160, 64), "N2448": (1696, 896, 160, 64), "AFQ": (0, 1088, 320, 448), "OPENR": (1856, 896, 192, 96), "USPS": (1696, 960, 128, 128)},
    "se28th": {"LMSIGN": (0, 0, 448, 704), "CHEESEBOX": (448, 0, 640, 384), "CHEESEN": (1088, 0, 448, 448), "KENS": (1536, 0, 512, 320), "OPTICS": (448, 384, 640, 192), "AFLM": (0, 704, 320, 448), "CHALK": (640, 576, 448, 320), "CHALK2": (1088, 448, 448, 320),
               "N304": (1536, 320, 256, 128), "N28": (1792, 320, 256, 128), "POSTERS": (1536, 448, 512, 160), "MENU": (1536, 608, 256, 384), "DOLLY": (1792, 608, 256, 320), "OPENR": (1792, 928, 192, 96), "CASEBACK": (1088, 768, 448, 224), "FIRE": (1088, 992, 448, 224), "CRATE": (1536, 992, 256, 192)}}
IREG, SREG = {}, {}                                     # the sheets of the GLB in hand
SWATCH = {n: i for i, n in enumerate(["white", "warm", "red", "brass", "ink", "amber", "orange", "ice"])}
SW_Y = 1936                                             # row of flat glowing swatches, 64 px each
CREG = {"SCREEN": (0, 0, 1024, 384), "FILI": (1024, 0, 640, 320), "WIRE": (1664, 0, 384, 384), "GATE": (0, 384, 512, 512), "VINE": (512, 384, 512, 512), "RAIL": (1536, 384, 512, 256),
        "NUM24": (1024, 768, 512, 128), "TORCH": (1536, 768, 128, 256), "WHEEL": (1664, 768, 256, 256), "SLAT": (1920, 768, 128, 256), "LEGS": (0, 1920, 128, 128), "BENT": (128, 1920, 128, 128), **{f"LEAF{i}": (512 * i, 1024, 512, 512) for i in range(4)}, "GRASS": (0, 1536, 512, 384), "MAGN": (512, 1536, 512, 512), "GRAPE": (1024, 1536, 512, 384)}
REGIONS = {}
MATS = ("BR_Brick", "BR_Facade", "BR_RoofGround", "BR_Interior", "BR_Signage", "BR_DecalCutouts", "BR_GlassClear", "BR_GlassTint")



# ------------------------------------------------------------------------------------------------ mesh buckets
BUCKETS, OBJ = {}, ""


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
        uv = np.array([(p @ s / BRICK_M, p @ t_ax / BRICK_M) for p in pts]); emit("BR_Brick", pts, uv - np.floor(uv.min(0)), cols); return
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


def frame(w, h, d, us=(), vs=(), col=STEEL, t=.06, g="BR_GlassClear", door=None, both=False, mat="PAINT"):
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


def table(x, z, y, r=.34, col=WAL, h=.74, n=6):
    tube("METAL", (x, y, z), (x, y + h - .03, z), .03, .03, 4, BLACK); tube("PAINT", (x, y + h - .04, z), (x, y + h, z), r, r, n, col, True); tube("PAINT", (x, y, z), (x, y + .03, z), .20, .17, 6, BLACK, True); mark("PROP", (x, y + h / 2, z), None, (2 * r, h, 2 * r))


def legs(c, R, h, sx, sz, col, sides="flr"):
    """Chair legs and stretchers as cutout cards round the seat."""
    q = lambda a, b, d: c + R @ V(a, b, d)
    for k, a, b in (("f", (-sx, sz), (sx, sz)), ("b", (sx, -sz), (-sx, -sz)), ("l", (-sx, -sz), (-sx, sz)), ("r", (sx, sz), (sx, -sz))):
        if k in sides: S("LEGS", [q(a[0], 0, a[1]), q(b[0], 0, b[1]), q(b[0], h, b[1]), q(a[0], h, a[1])], col)


def chair(x, z, y, yaw, col=RATTAN, seat=BLACK):
    """Cafe chair: solid seat, open back and legs."""
    R = rot_y(yaw); c = V(x, y, z); q = lambda a, b, d: c + R @ V(a, b, d); box("PAINT", c + UP * .45, (.40, .04, .40), seat, yaw); legs(c, R, .44, .19, .18, col, "fblr")
    S("BENT", [q(-.20, .46, -.19), q(.20, .46, -.19), q(.20, .84, -.25), q(-.20, .84, -.25)], col)


def leaves(x, y, z, r, h, kinds=(0, 1), n=3, yaw=0.0, col=WHITE):
    """Shrub from crossed leaf cards."""
    for i in range(n):
        a = yaw + math.pi * i / n; u = V(math.cos(a), 0, math.sin(a)) * r; c = V(x, y, z); S(f"LEAF{kinds[i % len(kinds)]}", [c - u, c + u, c + u + UP * h, c - u + UP * h], mul(col, 1 - .12 * i))


def pot(x, z, y, r=.26, h=.42, col=TERRA, top=1.1, kinds=(0, 1), lc=WHITE, n=3):
    tube("PAINT", (x, y - .03, z), (x, y + h, z), r * .74, r, 8, col); flat("SOIL", x - r * .68, x + r * .68, z - r * .68, z + r * .68, y + h - .03); leaves(x, y + h - .06, z, r * 1.9, top, kinds, n, x * 3.1, lc); mark("PROP", (x, y + (h + .4) / 2, z), None, (2 * r, h + .4, 2 * r))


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


def lit(w, h, dep, region, us=(), vs=(), col=OFFWHITE, mat=None, rc=WHITE, sub=(0, 0, 1, 1), k=1.0, g="BR_GlassTint", t=.06, side=.25):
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
    tube("METAL", (x, y, z), (x, y + h, z), .03, .03, 4, col); tube("PAINT", (x, y + h, z), (x, y + h + .05, z), .17, .17, 6, seat, True); T("PAINT", [(x + .19 * math.cos(t), y + .02, z - .19 * math.sin(t)) for t in np.arange(6) * math.pi / 3], col, UP)


def bottle(c, col, h=.30):
    tube("PAINT", c, c + UP * h * .62, .037, .037, 5, col); tube("PAINT", c + UP * h * .62, c + UP * h, .037, .012, 5, mul(col, .9))


def bike(x, z, yaw, col):
    """Bicycle locked to a staple rack; the spoked wheels are cutouts."""
    y = walk(x, z); R = rot_y(yaw); q = lambda l, h, s=0.0: V(x, y, z) + R @ V(l, h, s)
    for l in (-.52, .52): S("WHEEL", [q(l - .35, -.01), q(l + .35, -.01), q(l + .35, .69), q(l - .35, .69)])
    bb, seat, head, rear, fore = q(-.08, .30), q(-.22, .86), q(.36, .84), q(-.52, .34), q(.52, .34)
    for a, b in ((bb, seat), (seat - UP * .06, head), (bb, head - UP * .10), (rear, bb), (rear, seat - UP * .08), (head + UP * .10, fore)): tube("PAINT", a, b, .017, .017, 3, col)
    tube("METAL", q(.34, .96, -.27), q(.34, .96, .27), .012, .012, 3, BLACK); box("PAINT", q(-.24, .90), (.25, .05, .13), BLACK, yaw); tube("METAL", bb + R @ V(0, 0, -.04), bb + R @ V(0, 0, .04), .09, .09, 6, CHROME, True, cap0=True)
    for a, b in ((q(-.30, 0, .12), q(-.30, .84, .12)), (q(.30, 0, .12), q(.30, .84, .12)), (q(-.30, .84, .12), q(.30, .84, .12))): tube("METAL", a, b, .024, .024, 4, GALV)
    mark("PROP", q(0, .48, .04), R, (1.7, .96, .5))


def cap(w, top, t=.28, col=COPING, e0=1, e1=1, back=None, bc=OFFWHITE, h=.12):
    """Metal cap on a parapet, and the face behind it down to the roof."""
    w.run("PAINT", [(.03, top - h), (.03, top), (-t, top)], e0, e1, col)
    if back is not None: T("STUCCO", [w.p(t * e0, back, -t), w.p(w.L - t * e1, back, -t), w.p(w.L - t * e1, top, -t), w.p(t * e0, top, -t)], bc, -w.n)


def roof(x0, x1, z0, z1, y, col=WHITE):
    flat("MEMB", x0, x1, z0, z1, y, col); floor_mark(x0, x1, z0, z1, y)



def drape(name, x0, x1, z0, z1, nx, nz, lift, col=WHITE, floor=True):
    """Paving that follows the DEM."""
    xs, zs = np.linspace(x0, x1, nx + 1), np.linspace(z0, z1, nz + 1)
    for a, b in zip(xs, xs[1:]):
        for c, d in zip(zs, zs[1:]):
            p = [(x, dem(x, z) + lift, z) for x, z in ((a, d), (b, d), (b, c), (a, c))]; T(name, p, col, UP)
            if floor: slab4("FLOOR", *p)


def picnic(x, z, yaw=0.0, L=1.85):
    """Cedar picnic table, as on the patio."""
    y = dem(x, z) + .03; R = rot_y(yaw); q = lambda *a: V(x, y, z) + R @ V(*a); box("WOOD", q(0, .74, 0), (L, .05, .74), CEDAR, yaw)
    for s in (-1, 1): box("WOOD", q(0, .44, s * .66), (L, .05, .26), CEDAR, yaw); box("WOOD", q(s * L * .34, .36, 0), (.07, .72, 1.05), mul(CEDAR, .8), yaw, "bt")
    mark("PROP", (x, y + .38, z), R, (L, .78, 1.58))


def clump(x, z, region, r, h, lift=WALK):
    y = dem(x, z) + lift - .03; S(region, [(x - r, y, z), (x + r, y, z), (x + r, y + h, z), (x - r, y + h, z)]); S(region, [(x, y, z + r), (x, y, z - r), (x, y + h, z - r), (x, y + h, z + r)], mul(WHITE, .9))



# ------------------------------------------------------------------------------------------------ parts made for these two blocks
def begin(name, R=None):
    """Start an object; with a footprint, also set the foot of its foundation 1.25 m below the lowest grade on that ring."""
    global OBJ, Y_SKIRT
    OBJ = name
    if R is not None: Y_SKIRT = dem_min(R) - 1.25; return dem_min(R) - .12


def part(name):
    global OBJ
    OBJ = name


def sides_of(R):
    return [Wall(a, b) for a, b in zip(R, R[1:] + R[:1])]


def SP(region, pts, st, col=WHITE):
    """Picture on any convex polygon; st: picture coordinates 0..1, v up."""
    mat, (x, y, w, h) = REGIONS[region]; m = 1.5; emit(mat, pts, [((x + m + (w - 2 * m) * a) / N, 1 - (y + h - m - (h - 2 * m) * b) / N) for a, b in st], col)


def inner(w, u0, u1, v0, v1, holes, col=OFFWHITE, d=-.24, name="PLASTER"):
    """Room side of a street wall, with the same openings."""
    w.skin(name, u0, u1, v0, v1, holes, d, col, back=True)


def plain(w, name, lo, top, col, back, capc=COPING, holes=(), pics=("SHOPA",), fcol=STEEL, t=.28, k=.8, e0=1, e1=1):
    """Side or rear wall: openings with lit rooms behind them, collider, cap."""
    w.skin(name, 0, w.L, lo, top - .08, holes, 0, col); solid(w, 0, w.L, Y_SKIRT, top, -.28, .03)
    for i, h in enumerate(holes): lit(w, h, .12, pics[i % len(pics)], ((h[0] + h[1]) / 2,) if h[1] - h[0] > 1.1 else (), (), fcol, name, col, k=k)
    cap(w, top, t, capc, e0, e1, back=back)


def shop(w, h, dep, region, us=(), vs=(), col=STEEL, name="STUCCO", rc=WHITE, k=1.0, g="BR_GlassTint", sub=(0, 0, 1, 1)):
    lit(w, h, dep, region, us, vs, col, name, rc, sub, k, g, .08)


def door(w, a, b, lo, f, head, dep, col, name="STUCCO", rc=WHITE, region=None, leafcol=None):
    """Closed shop door: reveal, glazed leaf, lit room behind it, landing."""
    h = (a, b, lo, head); w.reveal(name, h, dep, rc, sill=False); frame(w, (a, b, f, head), -dep, (), (min(f + 2.18, head - .12),), leafcol or col, .10); tube("METAL", w.p(b - .2, f + .95, -dep + .05), w.p(b - .2, f + 1.3, -dep + .05), .014, .014, 4, CHROME)
    w.q("PAINT", a, b, lo, f, -dep, col)
    if region: S(region, w.r(a - .2, b + .2, f - .02, head + .1, -dep - .45), sub=(.3, 0, .6, 1))


def umbrella(x, z, y, r, h, col, n=8, val=.18, pole=OFFWHITE):
    """Market umbrella: octagonal canopy seen from above and below, valance, pole and foot."""
    c = [V(x + r * math.cos(a), y + h - .42, z + r * math.sin(a)) for a in (np.arange(n) + .5) * 2 * math.pi / n]; t = V(x, y + h, z)
    for i, (a, b) in enumerate(zip(c, c[1:] + c[:1])):
        o = unit((a + b) / 2 - V(x, y + h - .42, z)); T("CANVAS", [a, b, t], mul(col, 1 - .06 * (i % 2)), UP + o * .3); T("CANVAS", [a, b, t], mul(col, .55), -UP); q = [a - UP * val, b - UP * val, b, a]; T("CANVAS", q, mul(col, .92), o)
    tube("METAL", (x, y, z), (x, y + h - .03, z), .025, .025, 5, pole); tube("PAINT", (x, y, z), (x, y + .08, z), .27, .24, 5, CHAR, True); mark("POLE", (x, y, z), None, (.2, h, .2))


def rail_bench(w, u0, u1, y, d0=.12, d1=.52, col=WAL, h=.45):
    for a, b in zip(np.linspace(d0, d1, 4)[:-1], np.linspace(d0, d1, 4)[1:]): w.b("WOOD", u0, u1, y + h - .05, y + h, a + .01, b - .01, col, bottom=True)
    for u in (u0 + .15, u1 - .15): w.b("STEEL", u - .03, u + .03, y - .03, y + h - .05, d0 + .04, d1 - .04, BLACK, top=False)
    solid(w, u0, u1, y, y + h, d0, d1, "PROP")


def strings(pts, n=9, sag=.25):
    """String lights hung between points."""
    for a, b in zip(pts, pts[1:]):
        a, b = V(*a), V(*b); k = max(3, int(np.linalg.norm(b - a) / 1.5)); P = [a + (b - a) * t - UP * sag * 4 * t * (1 - t) for t in np.linspace(0, 1, k + 1)]
        for p, q in zip(P, P[1:]): tube("STEEL", p, q, .007, .007, 3, BLACK)
        for p in P[1:-1]: tube("PAINT", p - UP * .12, p, .05, .014, 4, sw="warm")


def kerb_walk(x0, x1, z0, z1, kerb, nx, skirts=""):
    """Public walk on the DEM with its kerb face. kerb: the z (or x, for a walk along an avenue) edge that drops to the roadway."""
    drape("FLAG", x0, x1, z0, z1, nx, 1, WALK, mul(WHITE, .93)); xs = np.linspace(x0, x1, nx + 1); q = lambda x, z: [(x, dem(x, z) - .25, z), (x, walk(x, z), z)]
    o = (0, 0, 1) if kerb == z1 else (0, 0, -1)
    for a, b in zip(xs, xs[1:]): (lo, hi), (lo2, hi2) = q(a, kerb), q(b, kerb); T("FLAG", [lo, lo2, hi2, hi], mul(WHITE, .85), o)
    for x, n in ((x0, (-1, 0, 0)), (x1, (1, 0, 0))): (lo, hi), (lo2, hi2) = q(x, z0), q(x, z1); T("FLAG", [lo, lo2, hi2, hi], mul(WHITE, .85), n)


def slatchair(x, z, y, yaw, col=srgb(96, 48, 34), h=.46):
    """Mission-back chair, as at the Matador; h .74 makes the bar height one."""
    R = rot_y(yaw); c = V(x, y, z); q = lambda a, b, d: c + R @ V(a, b, d); box("WOOD", q(0, h, 0), (.42, .05, .42), col, yaw); legs(c, R, h, .19, .19, col); S("SLAT", [q(-.20, 0, -.19), q(.20, 0, -.19), q(.20, h + .52, -.24), q(-.20, h + .52, -.24)], col)


def booth_table(x, z, y, sx, sz, col, h=.74, foot=BLACK):
    tube("METAL", (x, y, z), (x, y + h - .03, z), .035, .035, 4, foot); box("WOOD", (x, y + h - .02, z), (sx, .045, sz), col); f = min(sx, .5) / 2; g = min(sz, .5) / 2; flat("PAINT", x - f, x + f, z - g, z + g, y + .02, foot); mark("PROP", (x, y + h / 2, z), None, (sx, h, sz))


def places(x, z, y, sx, sz, k=2):
    """Plates and glasses on a table."""
    for i in range(k): a = (i - (k - 1) / 2) * sx * .5; T("PAINT", [(x + a + .12 * math.cos(t), y + .012, z + .12 - .12 * math.sin(t)) for t in np.arange(6) * math.pi / 3], OFFWHITE, UP); tube("PAINT", (x + a + .1, y, z - .1), (x + a + .1, y + .11, z - .1), .03, .035, 4, srgb(190, 214, 210))


def trough(x0, x1, z0, z1, y, h, col, kinds=(0, 1), top=.7, step=.7, lc=WHITE):
    """Planter box full of leaves."""
    box("WOOD", ((x0 + x1) / 2, y + h / 2, (z0 + z1) / 2), (x1 - x0, h, z1 - z0), col, skip="bt"); flat("SOIL", x0, x1, z0, z1, y + h - .03); L = max(x1 - x0, z1 - z0); k = max(1, round(L / step))
    for i in range(k): t = (i + .5) / k; x, z = (x0 + L * t, (z0 + z1) / 2) if x1 - x0 > z1 - z0 else ((x0 + x1) / 2, z0 + L * t); leaves(x, y + h - .06, z, .45, top * (.8 + .4 * RNG.random()), (kinds[i % len(kinds)], kinds[(i + 1) % len(kinds)]), 2, i * 1.3, lc)
    mark("PROP", ((x0 + x1) / 2, y + h / 2, (z0 + z1) / 2), None, (x1 - x0, h, z1 - z0))


def hips(x0, x1, z0, z1, y, h, ridge, name, col, under=None):
    """Hip roof over a rectangle; ridge = (xa, xb) along x at mid depth."""
    zm = (z0 + z1) / 2; A, B, C, D = (x0, y, z1), (x1, y, z1), (x1, y, z0), (x0, y, z0); P, Q = (ridge[0], y + h, zm), (ridge[1], y + h, zm)
    for p, c in (([A, B, Q, P], 1.0), ([C, D, P, Q], .94), ([D, A, P], .88), ([B, C, Q], .97)):
        T(name, p, mul(col, c), UP)
        if under: T(name, p, mul(under, c), -UP)
    return A, B, C, D, P, Q


# ================================================================================================ GLB 1: E Burnside, 22nd to 25th
# ------------------------------------------------------------------------------------------------ 2201-2225: Heart Coffee Roasters and Pix-O-Matic, 1969
HF, HE, PF = Wall(RING_H[10], RING_H[11]), Wall(RING_H[11], RING_H[12]), Wall(RING_H[12], RING_H[13])
H_TOP, H_ROOF = F_H + 4.95, F_H + 4.60; P_TOP = F_P + 3.45
H_DOOR = (10.32, 11.20)


def drum(w, u, v, d, r, th, region, col=BLACK):
    """Round drum sign hung square to the wall, lettered on both faces."""
    c = w.p(u, v, d); n = 20; a_ = np.arange(n) * 2 * math.pi / n
    for s in (-1, 1):
        q = [c + w.u * s * th / 2 + w.n * (-s * r * math.cos(a)) * -1 + UP * r * math.sin(a) for a in a_]; st = [(.5 + .5 * math.cos(a) * (1 if s > 0 else -1) * -1, .5 + .5 * math.sin(a)) for a in a_]
        if s > 0: q, st = q[::-1], st[::-1]
        if normal(q) @ (w.u * s) < 0: q, st = q[::-1], st[::-1]
        SP(region, q, st)
    tube("PAINT", c - w.u * th / 2, c + w.u * th / 2, r, r, n, col); tube("STEEL", w.p(u, v, 0), w.p(u, v, d - r + .02), .03, .03, 4, BLACK)


def build_heart():
    lo = begin("Burnside_Heart2211", RING_H); f = F_H; w = HF; G = HEARTC; hd = f + 2.85
    W1, W2, GD1, GD2 = (9.20, 10.24, f + .42, hd), (11.28, 13.90, f + .42, hd), (14.60, 16.52, f + .08, f + 3.0), (17.12, 19.04, f + .08, f + 3.0); DR = (10.24, 11.28, lo, hd)
    hs = [(.95, 5.25, f + .75, f + 2.75), (6.05, 7.05, lo, f + 2.75), (7.20, 8.40, f + .75, f + 2.75), W1, DR, W2, GD1, GD2, (20.05, 21.75, f + .75, f + 2.75), (22.50, 25.10, f + .75, f + 2.75)]
    w.skin("STUCCO", 0, w.L, lo, H_TOP - .1, hs, 0, G)
    for h in (W1, W2): w.reveal("STUCCO", h, .14, G, left=.14); frame(w, h, -.14, (12.15, 13.02) if h is W2 else (), (), BLACK, .09, both=True)
    w.reveal("STUCCO", DR, .14, G, sill=False); frame(w, (10.24, 11.28, f, hd), -.14, (), (f + 2.28,), BLACK, .08, door=(*H_DOOR, f + 2.24), both=True); leaf(w, H_DOOR[0] + .02, -.14, .84, f, BLACK, hgt=2.2); apron(w, 10.10, 11.42, 1.30, -.16, f, col=mul(WHITE, .88))
    for h in (GD1, GD2):                                # glazed sectional doors: two lights wide, five high
        w.reveal("STUCCO", h, .30, G); frame(w, h, -.30, ((h[0] + h[1]) / 2,), [h[2] + (h[3] - h[2]) * k / 5 for k in range(1, 5)], srgb(96, 82, 74), .07, both=True); w.b("STEEL", h[0] - .12, h[1] + .12, f + 3.06, f + 3.24, .12, .40, BLACK, bottom=True); w.b("STEEL", h[0] - .02, h[1] + .02, h[2] - .10, h[2], -.05, .05, srgb(150, 148, 142)); tube("STEEL", w.p(h[0] - .16, f + 2.9, .05), w.p(h[0] - .16, f + 3.12, .08), .035, .035, 4, GALV, True)
    for h, r, us in ((hs[0], "CORNER", (2.38, 3.82)), (hs[2], "CORNER", ()), (hs[8], "SHOPA", (20.9,)), (hs[9], "SHOPB", (23.36, 24.24))): shop(w, h, .14, r, us, (h[3] - .62,), BLACK, rc=G, k=.9)
    door(w, 6.05, 7.05, lo, f + .02, f + 2.75, .14, BLACK, rc=G, region="CORNER"); apron(w, 5.95, 7.15, 1.2, -.12, f + .02, col=mul(WHITE, .88))
    w.b("STUCCO", 0, w.L, H_TOP - .98, H_TOP - .80, 0, .05, mul(G, .92), bottom=True); w.b("STUCCO", 0, w.L, H_TOP - .52, H_TOP - .40, 0, .05, mul(G, .92), bottom=True); cap(w, H_TOP, .28, srgb(74, 52, 50), back=H_ROOF); bar(w, [H_DOOR], f + 2.26, H_TOP)
    R = sides_of(RING_H); wi = [(u, u + 1.6, f + 1.0, f + 2.5) for u in (2.2, 6.4, 10.8)]
    plain(HE, "STUCCO", lo, H_TOP, G, H_ROOF, e1=0); plain(R[9], "STUCCO", lo, H_TOP, G, H_ROOF, holes=wi, pics=("CORNER", "SHOPB")); [plain(R[i], "STUCCO", lo, H_TOP, mul(G, .9), H_ROOF, e0=e0, e1=e1) for i, e0, e1 in ((5, 1, 1), (6, 1, 1), (7, 1, -1), (8, -1, 1))]; plain(Wall((RING_H[12][0], -1378.0), RING_H[5]), "STUCCO", lo, H_TOP, mul(G, .9), H_ROOF, e0=0, e1=0)
    dk = srgb(74, 78, 90); roof(-1643.0, -1617.3, -1389.3, -1372.8, H_ROOF, dk); roof(-1634.3, -1617.3, -1397.9, -1389.3, H_ROOF, dk)
    for x, z, sx, sz, h, fan in ((-1630.6, -1382.6, 1.3, 1.9, .9, 0), (-1636.5, -1386.0, 1.3, 1.5, .8, 1), (-1638.4, -1386.3, 1.1, 1.0, .7, 0), (-1633.0, -1381.2, 1.6, 3.2, .35, 0), (-1622.8, -1383.1, 2.0, 1.3, .9, 1), (-1618.8, -1382.2, 2.1, 1.3, .9, 1), (-1618.0, -1388.3, 1.1, 1.0, .8, 0)): vent(x, z, H_ROOF, sx, sz, h, srgb(206, 204, 196), fan)
    for x in (-1620.6, -1618.5): box("PAINT", (x, H_ROOF + .16, -1379.4), (1.5, .34, 1.6), OFFWHITE); flat("PAINT", x - .5, x + .5, -1379.9, -1378.9, H_ROOF + .345, srgb(170, 150, 110))
    for x, z in ((-1628.5, -1397.3), (-1621.2, -1396.3), (-1626.0, -1392.0), (-1621.1, -1392.1), (-1618.3, -1390.4)): pipe(x, z, H_ROOF, .5, .24, OFFWHITE)
    tube("METAL", (-1623.5, H_ROOF + .45, -1387.2), (-1623.5, H_ROOF + .45, -1384.8), .22, .22, 7, GALV, True, cap0=True); tube("METAL", (-1623.5, H_ROOF + .45, -1384.9), (-1620.4, H_ROOF + .45, -1384.9), .22, .22, 7, GALV, True, cap0=True); skirt(RING_H, lo + .01)
    # the umbrella court behind the corner shop
    drape("PAVER", -1643.0, -1634.6, -1398.0, -1389.4, 2, 2, .05, mul(WHITE, .7)); k = ((214, 70, 60), (70, 150, 210), (196, 206, 90), (110, 112, 120), (226, 120, 60), (60, 130, 190), (190, 200, 110), (208, 60, 66))
    for i, c in enumerate(k): umbrella(-1641.4 + 2.55 * (i % 3) + .5 * (i // 3 % 2), -1396.6 + 2.65 * (i // 3), dem(-1639, -1394) + .06, 1.18, 2.45 + .12 * (i % 3), srgb(*c), 6, .14)
    for a, b in (((-1643.05, -1398.0), (-1643.05, -1389.4)), ((-1634.6, -1398.05), (-1643.0, -1398.05))):
        q = Wall(a, b); y = min(dem(*a), dem(*b)); q.b("LAP", 0, q.L, y - .1, y + 1.9, -.05, .05, mul(G, .8)); q.q("LAP", 0, q.L, y - .1, y + 1.9, -.05, mul(G, .8), back=True); solid(q, 0, q.L, y - .2, y + 1.9, -.06, .06)
    part("Burnside_Signage")
    awning(w, 9.95, 19.30, f + 3.95, f + 3.34, 1.15, "CANVAS", srgb(50, 48, 50), .24); [tube("STEEL", w.p(u, f + 3.2, .04), w.p(u, f + 3.3, 1.12), .012, .012, 3, GREYST) for u in np.linspace(11.1, 18.1, 6)]
    awning(w, .60, 5.60, f + 3.75, f + 3.15, 1.0, "CANVAS", srgb(50, 48, 50), .24); drum(w, 12.75, f + 4.28, .78, .47, .30, "HEART"); S("HOURS", w.r(12.25, 12.75, f + 1.85, f + 2.45, -.19), sub=(0, .3, 1, .8)); S("POSTERS", w.r(9.3, 9.9, f + .55, f + .95, -.19), sub=(0, 0, .3, 1))
    part("Burnside_Interior")                           # white walls, dark planks, fir beams, the roaster behind its curved bar
    r = room((-1634.15, -1381.9), (-1623.65, -1381.9), 9.22, f, f + 4.15, "FLOORW", OFFWHITE, srgb(92, 84, 80), srgb(206, 198, 186)); D = 9.15; inner(w, 9.06, 19.56, f, f + 4.15, [(9.2, 13.9, f - .01, hd), GD1, GD2])
    S("HEARTB", r.r(.3, 7.4, f + .95, f + 3.35, .03)); counter(r, .6, 7.2, .95, 1.60, f, 1.04, col=srgb(70, 62, 58), top=srgb(58, 54, 52)); lw = Wall(r.xz(0, D), r.xz(0, 0)); S("CHARTS", lw.r(1.2, 7.8, f + 1.35, f + 2.4, .02)); rw = Wall(r.xz(r.L, 0), r.xz(r.L, D)); S("CHARTS", rw.r(3.4, 5.9, f + 1.35, f + 2.4, .02), sub=(0, 0, .38, 1))
    r.b("METAL", 3.4, 4.4, f + 1.09, f + 1.55, 1.05, 1.5, CHROME); r.b("WOOD", 3.35, 4.45, f + 1.55, f + 1.60, 1.0, 1.52, WAL); [tube("PAINT", r.p(u, f + 1.09, 1.3), r.p(u, f + 1.52, 1.3), .09, .07, 7, OFFWHITE, True) for u in (4.8, 5.1, 5.4)]; r.b("PAINT", 1.0, 2.3, f + 1.09, f + 1.42, 1.1, 1.5, srgb(214, 226, 226)); r.b("PAINT", 2.6, 2.95, f + 1.1, f + 1.36, 1.2, 1.24, BLACK)
    for d in (1.9, 4.6, 7.3): a, b = r.p(0, f + 3.95, d), r.p(r.L, f + 3.95, d); box("WOOD", (a + b) / 2, (r.L, .38, .20), FIR, skip="we")
    x, z = r.xz(4.9, 4.6); box("WOOD", (x, f + 1.88, z), (.19, 3.76, .19), FIR, skip="bt"); mark("POLE", (x, f, z), None, (.2, 3.7, .2)); c = r.p(8.7, f, 3.0)
    tube("PAINT", c, c + UP * .95, .46, .46, 12, BLACK); tube("PAINT", c + UP * .95, c + UP * 1.02, .62, .62, 14, CHAR, True); tube("METAL", c + UP * 1.02, c + UP * 1.05, .52, .52, 12, CHROME, True); e = c - r.n * .75; box("PAINT", e + UP * .8, (.85, 1.6, .7), BLACK); tube("PAINT", e + UP * 1.35 - r.n * .3, e + UP * 1.35 + r.n * .55, .42, .42, 12, BLACK, True); tube("METAL", e + UP * 1.35 + r.n * .55, e + UP * 1.35 + r.n * .57, .16, .14, 8, CHROME, True); tube("PAINT", e + UP * 1.75, e + UP * 2.15, .14, .36, 9, BLACK, True); tube("STEEL", e + UP * 1.6 - r.u * .32, e + UP * 4.1 - r.u * .32, .09, .09, 6, CHAR)      # the Probat
    solid(r, 8.1, 9.3, f, f + 2.1, 1.8, 3.6, "PROP"); P = [(8.7 + R_ * math.cos(a), 3.0 + R_ * math.sin(a)) for R_ in (1.50, 1.95) for a in np.linspace(.15 * math.pi, 1.02 * math.pi, 11)]; top = [r.p(u, f + .98, d) for u, d in P]; k = 11
    for i in range(k - 1):
        T("PAINT", [top[i], top[i + 1], top[i + k + 1], top[i + k]], srgb(52, 48, 50), UP); o = (top[i + k] + top[i + k + 1]) / 2 - c; o[1] = 0
        for j, s in ((k, 1), (0, -1)): T("PAINT", [top[i + j], top[i + j + 1], top[i + j + 1] - UP * .07, top[i + j] - UP * .07], srgb(44, 40, 42), o * s)
        if i % 3 == 1: m = (top[i] + top[i + k + 1]) / 2; mark("PROP", (m[0], f + .5, m[2]), None, (.5, .98, .5))
    for i in (1, 5, 9): m = (top[i] + top[i + k]) / 2 - UP * .07; tube("STEEL", (m[0], f, m[2]), m, .06, .06, 6, BLACK)
    for a in (.28, .46, .64, .82): u, d = 8.7 + 2.35 * math.cos(a * math.pi), 3.0 + 2.35 * math.sin(a * math.pi); x, z = r.xz(u, d); chair(x, z, f, math.atan2(c[0] - x, c[2] - z), srgb(60, 66, 66), srgb(150, 206, 180))
    r.b("WALNUT", 3.25, 3.37, f, f + 1.25, 5.0, 8.3, srgb(150, 92, 64)); Wall(r.xz(3.25, 8.3), r.xz(3.25, 5.0)).q("WALNUT", 0, 3.3, f, f + 1.25, .001, srgb(150, 92, 64)); q = Wall(r.xz(3.37, 5.0), r.xz(3.37, 8.3)); q.b("WOOD", 0, 3.3, f, f + .46, .01, .50, srgb(170, 104, 72)); q.q("WALNUT", 0, 3.3, f + .46, f + 1.25, .02, srgb(170, 104, 72)); solid(q, 0, 3.3, f, f + 1.25, -.1, .5, "PROP"); [clump(*q.xz(.3 + .55 * i, -.06), "GRASS", .22, .42, f + 1.22 - dem(*q.xz(.3 + .55 * i, -.06)) + .03) for i in range(6)]
    for u, d in ((4.55, 5.9), (4.55, 7.3), (.62, 3.3), (.62, 5.0)):
        x, z = r.xz(u, d); booth_table(x, z, f, .66, .66, srgb(150, 96, 66)); chair(*r.xz(u + .62, d), f, -math.pi / 2, srgb(60, 66, 66), srgb(150, 206, 180)) if u > 1 else None; tube("PAINT", (x, f + .76, z), (x, f + .83, z), .045, .05, 6, OFFWHITE, True)
    x, z = r.xz(8.9, 6.6); booth_table(x, z, f, 1.9, .8, srgb(170, 112, 74)); [chair(*r.xz(8.9 + s, 6.6 + e), f, 0 if e < 0 else math.pi, srgb(60, 66, 66), srgb(150, 206, 180)) for s in (-.5, .5) for e in (-.72, .72)]
    r.b("WOOD", 5.6, 7.5, f + .98, f + 1.04, 8.42, 8.80, srgb(170, 112, 74), bottom=True); [stool(*r.xz(u, 8.1), f, .72, BLACK, srgb(150, 206, 180)) for u in (6.1, 7.0)]
    for u, d in ((1.9, 2.6), (5.3, 2.8), (8.6, 4.4), (1.9, 6.0), (5.9, 6.1), (8.8, 6.7)): x, z = r.xz(u, d); pendant(x, f + 2.55, z, f + 4.15, BLACK, .24)
    part("Burnside_Site")
    y = walk(-1630, -1371.5); rail_bench(w, 11.45, 13.75, walk(*w.xz(12.6, .3)), col=srgb(176, 116, 80))
    for u in (14.24, 16.82): x, z = w.xz(u, .44); g = walk(x, z); w.b("WOOD", u - .27, u + .27, g + .70, g + .74, .08, .80, srgb(214, 170, 120), bottom=True); tube("STEEL", w.p(u, g + .40, .05), w.p(u, g + .70, .55), .02, .02, 4, BLACK); mark("PROP", w.p(u, g + .37, .44), None, (.54, .74, .72)); [chair(*w.xz(u + s * .62, .48), g, -s * math.pi / 2, ORANGE, ORANGE) for s in (-1, 1)]
    for k in range(4): x, z = w.xz(18.55, .5); chair(x, z, walk(x, z) + .075 * k, .15, ORANGE, ORANGE)
    mark("PROP", (*w.xz(18.55, .5)[:1], walk(-1624.6, -1372) + .5, w.xz(18.55, .5)[1]), None, (.5, 1.0, .5)); bike(-1634.1, -1369.75, .06, srgb(58, 60, 170)); bike(-1627.4, -1369.75, math.pi - .05, srgb(40, 120, 130))
    x, z = -1621.4, -1369.75; g = walk(x, z); BX = srgb(38, 78, 158); box("PAINT", (x, g + .72, z), (.56, .78, .56), BX, skip=""); [tube("PAINT", (x + a, g, z + b), (x + a, g + .34, z + b), .035, .035, 4, BX) for a in (-.23, .23) for b in (-.23, .23)]
    P = [(x - .28, g + 1.11 + .26 * math.sin(t), z - .28 * math.cos(t)) for t in np.linspace(0, math.pi, 7)]; [T("PAINT", [a, (a[0] + .56, a[1], a[2]), (b[0] + .56, b[1], b[2]), b], BX, (0, a[1] + b[1] - 2 * g - 2.1, a[2] + b[2] - 2 * z)) for a, b in zip(P, P[1:])]; [T("PAINT", [(p[0] + (.56 if s > 0 else 0), p[1], p[2]) for p in P], BX, (s, 0, 0)) for s in (-1, 1)]; S("USPS", [(x - .2, g + .62, z + .286), (x + .2, g + .62, z + .286), (x + .2, g + 1.02, z + .286), (x - .2, g + 1.02, z + .286)]); mark("PROP", (x, g + .65, z), None, (.56, 1.3, .56))


def build_pix():
    """2225: low red block with a corrugated fascia, a carport full of vending machines and a small vineyard in front."""
    lo = begin("Burnside_PixOMatic2225", RING_H); f = F_P; w = PF; top = f + 2.95; R = sides_of(RING_H); CP = (2.60, 9.60)
    hs = [(*CP, lo, f + 2.75), (9.95, 14.35, lo, f + 2.55), (14.62, 15.62, lo, f + 2.55), (16.1, 20.2, f + .30, f + 2.55)]
    w.skin("STUCCO", 0, w.L, lo, top, hs, 0, PIXRED); shop(w, (9.95, 14.35, f + .04, f + 2.55), .18, "PIXIN", (11.4, 12.9), (), BLACK, rc=PIXRED); S("GATE", w.r(9.95, 14.35, f + .04, f + 2.55, -.06), mul(WHITE, .95), (0, 0, 1, .57)); shop(w, hs[3], .14, "PIXIN", (18.15,), (f + 2.1,), BLACK, rc=PIXRED, sub=(1, 0, 0, 1)); door(w, 14.62, 15.62, lo, f, f + 2.55, .2, BLACK, rc=PIXRED, region="PIXIN")
    bar(w, [CP], f + 2.75, P_TOP)
    for a, b in ((-.3, w.L + .3),):                     # fascia and soffit, 60 cm proud of the wall
        w.b("CORR", a, b, top - .08, P_TOP, 0, .60, PIXRED); T("PAINT", [w.p(a, top - .08, .60), w.p(b, top - .08, .60), w.p(b, top - .08, 0), w.p(a, top - .08, 0)], srgb(60, 26, 32), -UP); w.b("METAL", a - .02, b + .02, P_TOP, P_TOP + .06, -.2, .63, CHAR)
    for w2, c in ((R[13], .9), (R[0], .85), (R[1], .9), (R[2], 1.0)): plain(w2, "STUCCO", lo, P_TOP, mul(PIXRED, c), P_TOP - .28)
    roof(-1605.0, -1591.4, -1398.9, -1378.1, P_TOP - .28, srgb(206, 202, 198)); roof(-1617.1, -1605.0, -1383.35, -1378.1, P_TOP - .28, srgb(226, 226, 222))
    for x, z, sx, sz, h in ((-1601.4, -1393.3, 1.2, 1.7, .9), (-1597.0, -1387.0, 1.4, 1.5, 1.0), (-1595.4, -1385.0, 1.4, 1.5, 1.0), (-1596.6, -1397.0, .9, 1.5, .8), (-1592.9, -1396.9, 1.0, .9, .7)): vent(x, z, P_TOP - .28, sx, sz, h, srgb(200, 200, 194), h > .85)
    box("PAINT", (-1594.5, P_TOP + 1.25, -1380.4), (4.6, 2.5, .14), srgb(52, 54, 60)); [tube("STEEL", (x, P_TOP - .3, -1381.6), (x, P_TOP + 1.9, -1380.5), .05, .05, 4, CHAR) for x in (-1596.2, -1592.8)]; T("PAINT", [(-1596.8, P_TOP + 2.5, -1380.33), (-1594.6, P_TOP + 2.5, -1380.33), (-1595.2, P_TOP + 3.1, -1380.33), (-1596.8, P_TOP + 3.5, -1380.33)], srgb(52, 54, 60), (0, 0, 1)); T("PAINT", [(-1596.8, P_TOP + 2.5, -1380.33), (-1594.6, P_TOP + 2.5, -1380.33), (-1595.2, P_TOP + 3.1, -1380.33), (-1596.8, P_TOP + 3.5, -1380.33)], srgb(52, 54, 60), (0, 0, -1))      # the old sign board on the roof
    # carport: turf, flowered trellis walls, two machines, the accordion gate to the court
    a, b = w.xz(CP[0])[0], w.xz(CP[1])[0]; zc = -1383.40; flat("TURF", a, b, zc, -1377.95, f); floor_mark(a, b, zc, -1377.95, f); flat("PAINT", a, b, zc, -1377.95, f + 2.75, srgb(70, 26, 34), False); apron(w, CP[0], CP[1], .5, 0, f + .012, "TURF")
    for q, fl in ((Wall((a, -1377.95), (a, zc)), 0), (Wall((b, zc), (b, -1377.95)), 1)): q.q("STUCCO", 0, q.L, f, f + 2.75, 0, srgb(54, 30, 36)); S("VINE", q.r(.1, 2.7, f + .05, f + 2.65, .06)); S("VINE", q.r(2.7, 5.3, f + .05, f + 2.65, .06), sub=(1, 0, 0, 1)); solid(q, 0, q.L, f - .2, f + 2.75, -.2, .04)
    for s in (0, 1): S("GATE", [(a + 3.5 * s, f, zc + .05), (a + 3.5 * (s + 1), f, zc + .05), (a + 3.5 * (s + 1), f + 2.5, zc + .05), (a + 3.5 * s, f + 2.5, zc + .05)], sub=(0, 0, 1, .72))
    mark("BOX", ((a + b) / 2, f + 1.3, zc), None, (b - a, 2.6, .10)); q = Wall((b, zc), (b, -1377.95)); drape("PAVER", -1617.0, -1605.1, -1398.0, -1383.5, 2, 3, .05, mul(WHITE, .9))
    for u in (1.5, 3.95): q.b("PAINT", u - .52, u + .52, f, f + 1.95, .10, .92, srgb(34, 35, 40)); S("VEND", q.r(u - .50, u + .50, f + .05, f + 1.92, .93)); solid(q, u - .52, u + .52, f, f + 1.95, .1, .92, "PROP")
    q.b("PAINT", 2.18, 3.27, f + .02, f + .74, .15, .80, srgb(206, 34, 42)); S("POSTERS", q.r(2.3, 3.2, f + .76, f + 1.06, .5)); solid(q, 2.18, 3.27, f, f + .75, .15, .8, "PROP"); x, z = b - .55, -1377.1; tube("WOOD", (x, f - .35, z), (x, f + .5, z), .36, .42, 10, srgb(170, 150, 130)); flat("SOIL", x - .28, x + .28, z - .28, z + .28, f + .46); leaves(x, f + .42, z, .5, .8, (2, 1), 3); mark("PROP", (x, f + .3, z), None, (.8, .8, .8))
    for i, (x, z) in enumerate(((-1613.4, -1379.4), (-1611.0, -1380.0), (-1608.9, -1379.2), (-1612.3, -1381.9), (-1610.0, -1382.2))): y = f + 2.15 + .1 * (i % 3); tube("STEEL", (x, y, z), (x, f + 2.75, z), .005, .005, 3, BLACK); tube("PAINT", (x, y - .13, z), (x, y, z), .06, .14, 7, sw="red" if i % 2 else "orange"); tube("PAINT", (x, y, z), (x, y + .13, z), .14, .05, 7, sw="red" if i % 2 else "orange")
    for x, z, c in ((-1613.6, -1388.4, (240, 150, 40)), (-1609.3, -1388.0, (214, 50, 50)), (-1613.8, -1393.4, (240, 150, 40))): y = dem(x, z) + .06; umbrella(x, z, y, 1.55, 2.6, srgb(*c), 8, .2); table(x + .75, z + .3, y, .36, CHAR); [chair(x + .75 + s * .6, z + .3, y, -s * math.pi / 2, CHAR, CHAR) for s in (-1, 1)]
    # front yard: two brick planters, ramp rails, vines on leaning posts
    for x0, x1, z0, z1, h in ((-1617.1, -1615.0, -1375.1, -1373.6, .95), (-1606.9, -1602.6, -1375.3, -1373.5, 1.0)):
        y = dem(x0, z1); c = ((x0 + x1) / 2, y + h / 2 - .1, (z0 + z1) / 2); box("BRICK", c, (x1 - x0, h + .2, z1 - z0), REDBRICK, skip="bt"); flat("SOIL", x0 + .2, x1 - .2, z0 + .2, z1 - .2, y + h - .04)
        for a_, b_, c_, d_ in ((x0, x1, z1 - .2, z1), (x0, x1, z0, z0 + .2), (x0, x0 + .2, z0 + .2, z1 - .2), (x1 - .2, x1, z0 + .2, z1 - .2)): flat("PAINT", a_, b_, c_, d_, y + h, srgb(190, 104, 74))
        for i in range(3): leaves(x0 + (x1 - x0) * (i + .7) / 3.4, y + h - .08, (z0 + z1) / 2, .5, .75, (1, 2), 2, i)
        mark("PROP", c, None, (x1 - x0, h + .2, z1 - z0))
    drape("SOIL", -1602.3, -1591.6, -1377.6, -1373.0, 3, 1, WALK + .01, mul(WHITE, 1.25), floor=False); drape("FLAG", -1617.2, -1591.3, -1377.94, -1372.45, 13, 1, WALK, mul(WHITE, .8))
    for i in range(3):
        z = -1376.6 + 1.35 * i
        for k in range(5): x = -1601.6 + 2.35 * k; y = dem(x, z); tube("WOOD", (x - .12, y - .1, z), (x + .12, y + 1.65, z), .045, .04, 4, srgb(170, 140, 106)); mark("POLE", (x, y, z), None, (.1, 1.6, .1)); (S("GRAPE", [(x, y + .02, z + .03), (x + 2.3, y + .02, z + .03), (x + 2.3, y + 1.7, z + .03), (x, y + 1.7, z + .03)], sub=(0, 0, 1, 1) if (i + k) % 2 else (1, 0, 0, 1))) if k < 4 else None
    for z in (-1377.7, -1376.2): tube("STEEL", (-1602.4, dem(-1602.4, z) + .9, z), (-1599.6, dem(-1599.6, z) + .9, z), .022, .022, 4, BLACK) if z < -1377 else None
    part("Burnside_Signage"); S("PIXO", w.r(4.3, 6.9, f + 2.0, f + 2.95, .12)); w.b("PAINT", 4.28, 6.92, f + 1.98, f + 2.97, .06, .11, OFFWHITE); S("PIX", w.r(22.6, 24.7, f + 1.75, f + 2.75, .07)); w.b("PAINT", 22.57, 24.73, f + 1.72, f + 2.78, 0, .06, BLACK)
    c, y = V(-1604.9, 0, -1374.4), dem(-1604.9, -1374.4) + .9; u = V(math.cos(.55), 0, math.sin(.55)); n = V(-u[2], 0, u[0])
    for s in (-1, 1): o = n * s * .035; l, r = c - u * s * 1.05, c + u * s * 1.05; S("PIXO", [l + o + UP * (y + .95), r + o + UP * (y + .95), r + o + UP * (y + 2.3), l + o + UP * (y + 2.3)])
    for s in (-.7, .7): p = c + u * s; tube("METAL", (p[0], y - .2, p[2]), (p[0], y + 2.2, p[2]), .03, .03, 5, GALV); mark("POLE", (p[0], y, p[2]), None, (.1, 2.2, .1))
    S("OPENR", w.r(16.5, 17.3, f + 1.9, f + 2.3, -.10)); S("MENU", w.r(18.5, 19.2, f + .8, f + 1.7, -.10))


# ------------------------------------------------------------------------------------------------ 2337: Screen Door, 1969
SF = Wall(RING_S[2], RING_S[5]); S_TOP, S_ROOF = F_S + 3.55, F_S + 3.25; S_REC, S_DOOR = (8.55, 11.00), (9.98, 10.92)


def build_screen_door():
    lo = begin("Burnside_ScreenDoor2337", RING_S); f = F_S; w = SF; B = OCHRE; hd = f + 2.62; d = 1.05
    SW, MW = (2.55, 3.85, f + 1.15, f + 1.85), (5.20, S_REC[0] - .07, f + .50, hd); hs = [SW, MW, (*S_REC, lo, hd)]
    w.skin("BLOCK", 0, w.L, lo, S_TOP - .1, hs, 0, B); w.reveal("PAINT", SW, .12, SLATE); w.reveal("PAINT", MW, .12, SLATE); frame(w, SW, -.10, (3.2,), (), SLATE, .08, both=True); frame(w, MW, -.10, (6.85,), (), SLATE, .09, both=True); w.b("PAINT", MW[0] - .05, MW[1] + .07, MW[2] - .09, MW[2], -.05, .05, SLATE)
    # recessed entry: glazed return, notice window over a slate panel, the door by the corner pier
    r0, r1 = S_REC; rt = Wall(w.xz(r0, 0), w.xz(r0, -d)); rt.q("BLOCK", 0, d, lo, f + .50, 0, mul(B, .9)); frame(rt, (0, d, f + .50, hd), -.02, (), (), SLATE, .09, both=True); T("BLOCK", [w.p(r1, lo, 0), w.p(r1, lo, -d), w.p(r1, hd, -d), w.p(r1, hd, 0)], mul(B, .9), -w.u); T("PAINT", [w.p(r0, hd, 0), w.p(r1, hd, 0), w.p(r1, hd, -d), w.p(r0, hd, -d)], srgb(120, 40, 40), -UP)
    frame(w, (r0, S_DOOR[0] - .06, f + .50, hd), -d, (), (), SLATE, .08, both=True); w.q("PAINT", r0, S_DOOR[0] - .06, f, f + .50, -d, SLATE); frame(w, (S_DOOR[0] - .06, r1, f, hd), -d, (), (f + 2.14,), SLATE, .06, door=(*S_DOOR, f + 2.10), both=True); leaf(w, S_DOOR[1] - .02, -d, .88, f, SLATE, hgt=2.06, pull="bar"); apron(w, r0, r1, .55, -d, f, col=srgb(236, 196, 178))
    # the screen door itself, propped back against the pier
    q = Wall(w.xz(r1 - .05, -.06), w.xz(r1 - .05, -.98)); [q.b("WOOD", a, b, f + lo_, f + hi_, .01, .045, SLATE) for a, b, lo_, hi_ in ((0, .09, .03, 2.08), (.83, .92, .03, 2.08), (.09, .83, .03, .28), (.09, .83, .92, 1.02), (.09, .83, 1.98, 2.08))]; S("WIRE", q.r(.09, .83, f + .28, f + 1.98, .02), srgb(110, 120, 124), (0, 0, .5, 1))
    bar(w, [S_REC], hd, S_TOP); solid(w, r0, S_DOOR[0], f - .2, hd, -d - .06, -d + .04); solid(w, r0 - .06, r0 + .04, f - .2, hd, -d, 0); solid(w, *S_DOOR, f + 2.12, hd, -d - .06, -d + .05)
    cap(w, S_TOP, .26, srgb(74, 52, 46), back=S_ROOF); R = sides_of(RING_S)
    for i, hh in ((5, []), (6, []), (7, []), (0, [(3.0, 4.0, f + .1, f + 2.1)]), (1, [(3.0, 4.2, f + 1.5, f + 2.2), (6.5, 7.7, f + 1.5, f + 2.2)])): plain(R[i], "BLOCK", lo, S_TOP, mul(B, .97), S_ROOF, srgb(74, 52, 46), hh, ("DOORW",), SLATE, e0=-1 if i == 7 else 1, e1=-1 if i == 6 else 1)
    roof(-1518.1, -1508.7, -1395.8, -1372.8, S_ROOF); roof(-1508.7, -1506.3, -1387.0, -1372.8, S_ROOF); skirt([RING_S[i] for i in (0, 1, 2, 5, 6, 7)], lo + .01)
    for i, c in enumerate((srgb(120, 124, 132), OFFWHITE, srgb(150, 154, 160), OFFWHITE)): vent(-1514.7, -1388.0 + 1.5 * i, S_ROOF, 1.0, 1.35, .8 + .1 * (i % 2), c, i % 2 == 1)
    for a, b in (((-1512.2, -1390.2), (-1511.0, -1395.6)), ((-1513.0, -1393.0), (-1511.2, -1393.8))): tube("METAL", (a[0], S_ROOF + .5, a[1]), (b[0], S_ROOF + .5, b[1]), .25, .25, 8, GALV, True, cap0=True)
    for x, z in ((-1510.5, -1389.0), (-1511.6, -1386.6), (-1509.3, -1383.1), (-1512.8, -1391.0)): pipe(x, z, S_ROOF, .6, .14)
    tube("STEEL", (-1515.6, S_ROOF + .16, -1388.3), (-1515.6, S_ROOF + .16, -1382.2), .06, .06, 4, srgb(120, 50, 56))
    part("Burnside_Signage")                            # the swinging sign: cut-out board on two arms, guy wire, floodlight
    u, v0, v1 = 8.75, f + 2.78, f + 3.66; a, b = w.p(u, 0, .22), w.p(u, 0, 2.55)
    for s in (-1, 1): o = w.u * s * .03; l, r = (a, b) if s < 0 else (b, a); S("SCREEN", [l + o + UP * v0, r + o + UP * v0, r + o + UP * v1, l + o + UP * v1])
    for v in (v0 - .05, v1 + .05): tube("STEEL", w.p(u, v, 0), w.p(u, v, 2.62), .035, .035, 5, srgb(60, 46, 44), True)
    w.b("STEEL", u - .05, u + .05, v0 - .1, v1 + .1, 0, .07, srgb(60, 46, 44)); tube("STEEL", w.p(u, v1 + .05, 2.5), w.p(u + 1.1, S_TOP + .02, -.05), .008, .008, 3, BLACK); tube("STEEL", w.p(u + .9, f + 3.05, .05), w.p(u + .9, f + 3.42, .14), .018, .018, 4, GALV); tube("PAINT", w.p(u + .9, f + 3.42, .14), w.p(u + .72, f + 3.40, .34), .05, .09, 6, sw="warm")
    S("EAT", rt.r(.36, .76, f + 1.02, f + 2.14, .03)); S("EAT", w.r(r0 + .18, r0 + .58, f + 1.02, f + 2.14, -d - .12), mul(WHITE, .6)); S("N2337", w.r(9.72, 10.16, hd + .05, hd + .22, .015)); S("HOURS", w.r(r0 + .75, r0 + 1.25, f + .6, f + 1.2, -d + .03)); S("POSTERS", w.r(r0 + .68, r0 + 1.28, f + 1.25, f + 1.55, -d + .03), sub=(0, 0, .5, 1))
    part("Burnside_Interior")                           # gold walls, schoolhouse lamps, close-set tables, the open kitchen at the back
    r = room((-1518.0, -1383.4), (-1506.5, -1383.4), 10.72, f, f + 3.1, "FLOORW", srgb(226, 180, 104), srgb(176, 128, 92), srgb(214, 190, 150)); D = 10.72; inner(w, .3, w.L - .3, f, f + 3.1, [SW, (MW[0], S_REC[1], f - .01, hd)], srgb(226, 180, 104))
    S("DOORK", r.r(.3, 11.2, f + .95, f + 3.05, .02)); counter(r, 1.2, 9.2, 1.0, 1.65, f, 1.08, col=srgb(150, 92, 60)); [stool(*r.xz(u, 2.15), f, .74, BLACK, srgb(150, 60, 40)) for u in (2.0, 2.9, 3.8, 4.7, 5.6, 6.5)]
    for q in (Wall(r.xz(0, D), r.xz(0, 0)), Wall(r.xz(r.L, 0), r.xz(r.L, D))): S("DOORW", q.r(.8, 8.6, f + 1.0, f + 2.45, .02)); q.b("WOOD", 2.0 if q.n[0] > 0 else 2.4, 7.4, f, f + .46, .02, .5, srgb(120, 72, 50)); solid(q, 2.0, 7.4, f, f + .46, 0, .5, "PROP")
    for u, e in ((1.05, 4.2), (1.05, 5.9), (1.05, 7.6), (3.5, 4.3), (3.5, 6.2), (3.5, 8.1), (5.9, 4.3), (5.9, 6.2), (5.9, 8.1), (10.5, 3.9), (10.5, 5.6)):
        x, z = r.xz(u, e); booth_table(x, z, f, .72, .72, srgb(140, 88, 58)); places(x, z, f + .745, .72, .72, 2); [slatchair(x + s * .58, z, f, -s * math.pi / 2, srgb(110, 66, 44)) for s in ((-1, 1) if 2 < u < 9 else (1,) if u < 2 else (-1,))]
    for u, e in ((2.2, 4.8), (4.8, 4.8), (7.4, 4.8), (2.2, 7.8), (4.8, 7.8), (7.4, 7.8)): x, z = r.xz(u, e); tube("METAL", (x, f + 2.45, z), (x, f + 3.1, z), .01, .01, 3, BRASS); tube("PAINT", (x, f + 2.2, z), (x, f + 2.45, z), .17, .07, 8, sw="warm")
    part("Burnside_Site")                               # the brunch queue: three white umbrellas, benches, rope line, clipboard stand
    for x in (-1516.0, -1512.9, -1509.9): umbrella(x, -1371.1, walk(x, -1371.1), 1.30, 2.55, srgb(244, 244, 240), 8, .22)
    for a, b in ((.5, 2.3), (3.9, 5.1), (5.5, 7.9)): rail_bench(w, a, b, walk(*w.xz(a, .3)), col=srgb(170, 112, 74))
    P = [w.xz(u, 1.62) for u in (4.2, 5.7, 7.2, 8.45)]
    for x, z in P: y = walk(x, z); tube("METAL", (x, y, z), (x, y + .95, z), .025, .025, 5, BRASS, True); tube("PAINT", (x, y, z), (x, y + .04, z), .15, .13, 7, BRASS, True); mark("POLE", (x, y, z), None, (.1, 1.0, .1))
    for (x, z), (x2, z2) in zip(P, P[1:]): y = walk(x, z) + .88; Q = [V(x + (x2 - x) * t, y - .2 * 4 * t * (1 - t), z + (z2 - z) * t) for t in np.linspace(0, 1, 6)]; [tube("CANVAS", a, b, .018, .018, 4, srgb(150, 36, 40)) for a, b in zip(Q, Q[1:])]
    x, z = w.xz(8.15, .55); y = walk(x, z); box("WOOD", (x, y + .52, z), (.46, 1.04, .36), SLATE); S("AFQ", w.r(7.93, 8.37, y + .36, y + .98, .74)); mark("PROP", (x, y + .55, z), None, (.5, 1.1, .4))




# ------------------------------------------------------------------------------------------------ 2424: The Matador, the shops beside it and the house behind them
ME, MN = Wall(RING_M[2], RING_M[3]), Wall(RING_M[3], RING_M[4])                                                                     # along the side patio, and along Burnside
M_TOP, M_LOW, M_ROOF = F_M + 6.35, F_M + 5.55, F_M + 5.20; MXW = -1458.56; M_SHOP = F_M + 5.0
ML = ME.L; M_ENT = (ML - 2.62, ML - .38); M_DOOR = (ML - 2.46, ML - 1.52)


def column(w, u0, u1, f, d1=.48):
    """Cast portal column: plinth, panelled shaft with flame, tile and bone, capital."""
    w.b("PAINT", u0 - .07, u1 + .07, f - .25, f + .34, 0, d1 + .07, IRON); w.b("PAINT", u0, u1, f + .34, f + 2.86, 0, d1, IRON, top=False); S("COLUMN", w.r(u0 + .05, u1 - .05, f + .40, f + 2.80, d1 + .008)); w.b("PAINT", u0 - .05, u1 + .05, f + 2.86, f + 3.02, 0, d1 + .05, IRON, bottom=True)


def portal(w, u0, u1, c0, c1, f, skull=True):
    """Arch, lettered frieze and cornice between u0 and u1; c0/c1: extra length of the cornice past each end."""
    a, b = u0 + .5, u1 - .5; w.b("PAINT", u0, u1, f + 3.02, f + 4.18, 0, .48, IRON, bottom=True); S("MATADOR", w.r(a - .12, b + .12, f + 3.08, f + 3.66, .492)); S("SNAKES", w.r(a - .12, b + .12, f + 3.72, f + 4.10, .492))
    w.b("PAINT", u0 - .10 * c0, u1 + .10 * c1, f + 4.18, f + 4.30, 0, .62, IRON, bottom=True); S("FILI", w.r(a - .02, b + .02, f + 2.16, f + 3.02, .34)); S("FILI", [w.p(b + .02, f + 2.16, .30), w.p(a - .02, f + 2.16, .30), w.p(a - .02, f + 3.02, .30), w.p(b + .02, f + 3.02, .30)], mul(WHITE, .6))
    for u in (u0 + .25, u1 - .25): S("TORCH", w.r(u - .15, u + .15, f + 3.36, f + 4.02, .60)); tube("PAINT", w.p(u, f + 3.86, .58), w.p(u, f + 4.02, .58), .10, .10, 7, sw="warm")
    if skull: longhorn(w, (a + b) / 2, f + 3.0, .46, .42, srgb(214, 200, 170))


def longhorn(w, u, v, d, s, col):
    """Skull and swept horns; s: half span."""
    c = w.p(u, v, d); q = lambda a, b, e=0.0: c + w.u * a * s + UP * b * s + w.n * e * s
    for a, b, e0 in ((q(-.17, 0, .05), q(.17, 0, .05), q(0, -.78, .22)),): T("PAINT", [a, e0, b], col, w.n); T("PAINT", [a, b, q(0, .16, -.05)], col, w.n + UP)
    for k in (-1, 1):
        P = [q(.12 * k, .03), q(.52 * k, .05, .12), q(.84 * k, .20, .2), q(1.0 * k, .46, .2)]
        for i, (a, b) in enumerate(zip(P, P[1:])): tube("PAINT", a, b, (.085 - .025 * i) * s, (.06 - .028 * i) * s if i < 2 else 0, 5, mul(col, 1 - .14 * i))


def build_matador():
    lo = begin("Burnside_Matador2424", RING_M); f = F_M; w = ME; C = CREAM; z_step = 9.4; hd = f + 2.95
    WA, WB, BF, GD = (21.30, 23.10, f + .42, f + 2.85), (18.60, 20.10, f + .42, f + 2.85), (10.60, 16.90, f + .62, f + 2.85), (3.80, 8.20, f + .62, f + 3.15); hs = [WA, WB, BF, GD, (*M_ENT, lo, hd)]; st = ML - z_step
    w.skin("CONC", 0, st, lo, M_LOW - .1, [h for h in hs if h[1] < st] + [(WB[0], st, WB[2], WB[3])] * (WB[0] < st < WB[1]), 0, C); w.skin("STUCCO", st, w.L, lo, M_TOP - .1, [h for h in hs if h[1] > st], 0, C)
    for h in (WA, WB, BF, GD): w.reveal("STUCCO", h, .16, C)
    frame(w, WA, -.14, (21.9, 22.5), (), BLACK, .07, both=True); frame(w, WB, -.14, (19.35,), (), BLACK, .07, both=True); frame(w, BF, -.14, [BF[0] + 6.3 * k / 7 for k in range(1, 7)], (), srgb(60, 62, 66), .08, both=True); frame(w, GD, -.14, (5.27, 6.73), [GD[2] + 2.53 * k / 4 for k in (1, 2, 3)], BLACK, .07, both=True)
    d = .55; w.reveal("STUCCO", hs[4], d, C, sill=False); frame(w, (*M_ENT, f, hd), -d, (), (f + 2.28,), BLACK, .08, door=(M_DOOR[0], M_DOOR[1], f + 2.24), both=True); w.b("PAINT", M_DOOR[1] - .02, M_DOOR[1] + .05, f, f + 2.24, -d - .03, -d + .03, BLACK); leaf(w, M_DOOR[0] + .02, -d, .90, f, BLACK, hgt=2.2); tube("STEEL", w.p(M_DOOR[1] + .14, f + .85, -d + .07), w.p(M_DOOR[1] + .14, f + 1.35, -d + .07), .018, .018, 4, BLACK); apron(w, *M_ENT, 1.6, -d, f, col=mul(WHITE, .85))
    solid(w, 0, M_ENT[0], Y_SKIRT, M_LOW, -.28, .03); solid(w, *M_ENT, hd, M_TOP, -.28, .03); solid(w, M_ENT[1], w.L, Y_SKIRT, M_TOP, -.28, .03); solid(w, M_DOOR[1], M_ENT[1], f - .2, hd, -d - .06, -d + .05); solid(w, *M_DOOR, f + 2.26, hd, -d - .06, -d + .05)
    # Burnside front: scored panels and wide sliding windows, then three older shopfronts further west
    w = MN; n = [(3.45, 4.95, f + .85, f + 2.95), (6.20, 9.10, f + .85, f + 2.95), (10.35, 13.25, f + .85, f + 2.95), (14.30, 16.80, f + .85, f + 2.95)]; xs = (abs(MXW - RING_M[3][0]), 26.6, 35.6, w.L); pw = (.55, 2.05, f + .30, f + 2.80)
    w.skin("STUCCO", 0, xs[0], lo, M_TOP - .1, [pw, *n], 0, C); w.reveal("PAINT", pw, .14, IRON); frame(w, pw, -.12, (1.3,), (), BLACK, .07, both=True)
    for h in n: w.reveal("STUCCO", h, .16, C); k = 2 if h[1] - h[0] < 2 else 3; frame(w, h, -.14, [h[0] + (h[1] - h[0]) * i / k for i in range(1, k)], (), BLACK, .08, both=True); w.b("STUCCO", h[0] - .06, h[1] + .06, h[2] - .09, h[2], -.05, .05, C)
    for q, L0, L1, tp in ((ME, st, ML, M_TOP), (MN, 0, xs[0], M_TOP)):                                                                # the score lines of the panels
        for v in (f + 3.55, f + 4.55, f + 5.45): q.q("PAINT", L0, L1, v - .012, v + .012, .004, mul(C, .62))
        for u in np.arange(L0 + 1.6, L1, 1.65): q.q("PAINT", u - .012, u + .012, f + 3.0, tp - .2, .005, mul(C, .62))
    solid(w, 0, xs[0], Y_SKIRT, M_TOP, -.28, .03)
    TR = [(.02, 0), (.12, .10), (.12, .26), (-.28, .26)]
    for q, a, b, tp, e0, e1 in ((ME, st, ML, M_TOP, 0, 1), (MN, 0, xs[0], M_TOP, 1, 0), (ME, 0, st, M_LOW, 0, 0)):                  # terracotta-painted cap
        q2 = Wall(q.xz(a), q.xz(b)); q2.run("PAINT", [(x, tp - .26 + y) for x, y in TR], e0, e1, TCAP); T("STUCCO", [q2.p(.28 * e0, M_ROOF, -.28), q2.p(q2.L - .28 * e1, M_ROOF, -.28), q2.p(q2.L - .28 * e1, tp, -.28), q2.p(.28 * e0, tp, -.28)], OFFWHITE, -q2.n)
    T("STUCCO", [ME.p(st, M_LOW - .1, 0), ME.p(st, M_LOW - .1, -.28), ME.p(st, M_TOP, -.28), ME.p(st, M_TOP, 0)], C, -ME.u); T("STUCCO", [MN.p(xs[0], M_SHOP, 0), MN.p(xs[0], M_SHOP, -12), MN.p(xs[0], M_TOP, -12), MN.p(xs[0], M_TOP, 0)], mul(C, .9), MN.u)
    sh = (((xs[0], xs[1]), srgb(44, 54, 78), (19.0, 22.2), (22.7, 23.7), (24.2, 26.1), "SHOPA"), ((xs[1], xs[2]), srgb(232, 232, 226), (27.2, 30.2), (30.7, 31.7), (32.2, 35.1), "SHOPB"), ((xs[2], xs[3]), srgb(120, 128, 126), (36.3, 39.3), (39.8, 40.8), (41.3, 43.6), "CORNER"))
    for (a, b), c, s1, dr, s2, pic in sh:
        g = walk(*w.xz(sum(dr) / 2, .2)) + .02; h1, h2, hd_ = (*s1, g + .6, g + 2.7), (*s2, g + .6, g + 2.7), (*dr, lo, g + 2.7); w.skin("STUCCO", a, b, lo, M_SHOP - .1, [h1, hd_, h2], 0, c); shop(w, h1, .14, pic, (sum(s1) / 2,), (g + 2.2,), BLACK, rc=c); shop(w, h2, .14, pic, (sum(s2) / 2,), (g + 2.2,), BLACK, rc=c, sub=(.4, 0, 1, 1)); door(w, *dr, lo, g, g + 2.7, .14, BLACK, rc=c, region=pic)
        w.b("PAINT", a + .25, b - .25, g + 2.95, g + 3.45, 0, .09, mul(c, .6) if c[0] < .5 else srgb(70, 76, 84), bottom=True); w.b("PAINT", a, a + .30, lo, M_SHOP - .3, 0, .05, mul(c, .85))
    solid(w, xs[0], w.L, Y_SKIRT, M_SHOP, -.28, .03); q = Wall(w.xz(xs[0]), w.xz(w.L)); cap(q, M_SHOP, .28, CHAR, 0, 1, back=M_SHOP - .35)
    R = sides_of(RING_M); g = srgb(120, 128, 126); plain(R[4], "STUCCO", lo, M_SHOP, g, M_SHOP - .35, holes=[(1.2, 4.2, f + .6, f + 2.7), (7.0, 9.2, f + .9, f + 2.5)], pics=("CORNER", "SHOPB")); zb = -1334.3
    plain(Wall((-1484.95, zb), (MXW, zb)), "STUCCO", lo, M_SHOP, mul(g, .9), M_SHOP - .35, e1=0); plain(Wall((MXW, zb), (MXW, RING_M[13][1])), "CONC", lo, M_LOW, mul(C, .92), M_ROOF, TCAP, e0=0); plain(Wall(RING_M[13], RING_M[2]), "CONC", lo, M_LOW, mul(C, .92), M_ROOF, TCAP)
    roof(MXW + .2, -1441.05, -1347.1, -1320.1, M_ROOF); roof(-1484.7, MXW, -1347.1, zb - .2, M_SHOP - .35, srgb(226, 226, 222)); [box("STUCCO", (x, M_SHOP - .1, -1340.8), (.24, .5, 12.6), OFFWHITE, skip="bns") for x in (-1478.4, -1464.3)]
    for x, z, h in ((-1453.6, -1341.8, 1.0), (-1445.8, -1341.8, 1.0), (-1453.0, -1325.2, .8)): vent(x, z, M_ROOF, 1.6, 1.4, h, srgb(206, 206, 200), True)
    for x, z in ((-1480.9, -1343.2), (-1477.8, -1341.0), (-1472.0, -1341.0), (-1465.4, -1341.0), (-1460.9, -1342.2)): vent(x, z, M_SHOP - .35, 1.3, 1.2, .8, srgb(190, 190, 186))
    for x, z in ((-1448.5, -1336.8), (-1443.2, -1327.5), (-1449.3, -1324.0), (-1456.0, -1331.0)): pipe(x, z, M_ROOF, .6, .13)
    skirt([RING_M[3], RING_M[4], (-1484.95, zb), (MXW, zb), RING_M[13], RING_M[2]], lo + .01)
    # 18 SE 24th: the green-roofed house inside the same survey polygon
    hx0, hx1, hz0, hz1 = -1482.35, -1463.5, zb + .02, -1320.55; hf = f + .15; ev = hf + 5.1; hc = srgb(206, 200, 180); S4 = box_ring(hx0, hx1, hz0, hz1)
    for i, q in enumerate(S4):
        hh = [] if i == 2 else [(u, u + 1.1, hf + v, hf + v + 1.45) for u in np.linspace(1.4, q.L - 2.5, 3 if i else 4) for v in (.85, 3.35)]
        q.skin("LAP", 0, q.L, lo, ev, hh, 0, hc); solid(q, 0, q.L, Y_SKIRT, ev, -.25, .03)
        for k, h in enumerate(hh): lit(q, h, .08, f"HOUSE{k % 2}", (), ((h[2] + h[3]) / 2,), OFFWHITE, "PAINT", OFFWHITE, k=.8); q.b("PAINT", h[0] - .09, h[1] + .09, h[3], h[3] + .11, 0, .03, OFFWHITE)
    wq = S4[3]; wq.b("PAINT", 11.9, 12.95, hf + .05, hf + 2.15, 0, .05, srgb(110, 50, 44)); box("WOOD", (hx0 - .55, hf - .10, -1322.9), (1.1, .9, 1.9), srgb(150, 148, 140)); mark("FLOOR", (hx0 - .55, hf + .2, -1322.9), None, (1.1, .3, 1.9))
    hips(hx0 - .45, hx1 + .45, hz0 - .05, hz1 + .45, ev - .03, 2.5, (hx0 + 5.6, hx1 - 5.6), "MEMB", srgb(66, 92, 74), srgb(200, 196, 184)); mark("FLOOR", ((hx0 + hx1) / 2, ev + .6, (hz0 + hz1) / 2), None, (hx1 - hx0, .3, hz1 - hz0)); skirt([(hx0, hz0), (hx0, hz1), (hx1, hz1), (hx1, hz0)][::-1], lo + .01)
    part("Burnside_Signage"); portal(ME, ML - 3.20, ML + .48, 1, 0, f); portal(MN, 0, 2.62, 0, 1, f, False); column(ME, ML - 3.18, ML - 2.70, f); column(ME, ML - .02, ML + .46, f); column(MN, 2.12, 2.60, f); S("COLUMN", MN.r(-.44, -.02, f + .40, f + 2.80, .492))
    longhorn(Wall(ME.xz(ML - .1, .05), MN.xz(.1, .05)), .1, f + 5.35, .25, 1.15, srgb(44, 42, 44)); u = 3.05; v0, v1 = f + 3.55, f + 4.55
    for s in (-1, 1):                                   # barrel-shaped blade sign on Burnside
        q = [(.30, 0), (.12, .28), (.12, .72), (.30, 1), (1.62, 1), (1.80, .72), (1.80, .28), (1.62, 0)]; o = MN.u * s * .05; P = [MN.p(u, v0 + b * (v1 - v0), .25 + a) + o for a, b in q]; st_ = [((a - .12) / 1.68 if s > 0 else 1 - (a - .12) / 1.68, b) for a, b in q]
        if normal(P) @ (MN.u * s) < 0: P, st_ = P[::-1], st_[::-1]
        SP("MATBLADE", P, [(1 - a, b) for a, b in st_])
    q = [(.30, 0), (.12, .28), (.12, .72), (.30, 1), (1.62, 1), (1.80, .72), (1.80, .28), (1.62, 0)]
    for (a, b), (c, e) in zip(q, q[1:] + q[:1]): pa, pb = MN.p(u, v0 + b * (v1 - v0), .25 + a), MN.p(u, v0 + e * (v1 - v0), .25 + c); m = (pa + pb) / 2 - MN.p(u, (v0 + v1) / 2, 1.21); T("PAINT", [pa - MN.u * .05, pa + MN.u * .05, pb + MN.u * .05, pb - MN.u * .05], BLACK, m)
    for v in (v0 + .12, v1 - .12): tube("STEEL", MN.p(u, v, 0), MN.p(u, v, .42), .03, .03, 4, BLACK)
    for q, us in ((ME, (ML - 2.3, ML - 1.1)), (MN, (1.3, 4.4)), (ME, (14.2, 11.6, 6.0))):                                             # gooseneck lamps
        for u in us: P = [q.p(u, f + 4.75, .03), q.p(u, f + 5.05, .22), q.p(u, f + 5.0, .50), q.p(u, f + 4.78, .58)]; [tube("STEEL", a, b, .016, .016, 3, BLACK) for a, b in zip(P, P[1:])]; tube("PAINT", P[-1] - UP * .12, P[-1], .12, .05, 7, BLACK); E("warm", [P[-1] - UP * .11 + V(.10 * math.cos(a), 0, .10 * math.sin(a)) for a in np.arange(5) * 2 * math.pi / 5], -UP)
    part("Burnside_Interior")                           # timber bar with the glass sun, copper fire hood, red ceiling
    r = room((MXW + .30, -1331.0), (MXW + .30, -1347.08), 17.25, f, f + 4.7, "FLOORC", srgb(150, 84, 60), srgb(120, 66, 50), srgb(150, 40, 36), "l"); HM = [(*M_ENT, f - .01, hd), WA, WB, (BF[0], BF[1], BF[2], BF[3])]; inner(ME, 11.1, ML - .1, f, f + 4.7, [(max(a, 11.1), b, c, e) for a, b, c, e in HM], srgb(150, 60, 48)); inner(MN, .1, xs[0] - .3, f, f + 4.7, [pw, *n], srgb(150, 60, 48))
    L = r.L; S("MATBAR", r.r(2.4, 13.6, f + .9, f + 4.6, .03)); counter(r, 2.6, 13.4, 1.25, 2.0, f, 1.10, col=srgb(96, 46, 34), top=srgb(150, 60, 40)); sun = r.p(8.0, f + 3.0, .14); n_ = 24; A = np.arange(n_) * 2 * math.pi / n_
    SP("SUN", [sun + r.u * .80 * math.cos(a) + UP * .80 * math.sin(a) for a in A], [(.5 + .5 * math.cos(a), .5 + .5 * math.sin(a)) for a in A]); longhorn(r, 8.0, f + 3.28, .22, .85, srgb(226, 210, 176))
    for k in range(n_): a, b = A[k], A[k] + .11; T("STEEL", [sun + (r.u * math.cos(a) + UP * math.sin(a)) * .80 + r.n * .01, sun + (r.u * math.cos(a + .2) + UP * math.sin(a + .2)) * .80 + r.n * .01, sun + (r.u * math.cos(b + .12) + UP * math.sin(b + .12)) * 1.02 + r.n * .05], srgb(86, 74, 66), r.n)
    for v in (1.75, 2.25): [r.b("WOOD", a, b, f + v, f + v + .05, .03, .30, srgb(150, 90, 54), bottom=True) for a, b in ((2.8, 6.9), (9.1, 13.2))]
    for i in range(16): u = 2.95 + (.25 * i if i < 8 else 6.3 + .25 * (i - 8)); bottle(r.p(u, f + (1.80 if i % 2 else 2.30), .2), srgb(*BOT[i % 9]), .30)
    for u in np.arange(3.4, 13.2, 1.15): x, z = r.xz(u, 2.55); slatchair(x, z, f, math.pi / 2 * (1 if r.n[0] > 0 else -1) + math.pi, h=.74)
    x, z = r.xz(8.2, 7.6); tube("WOOD", (x, f + .95, z), (x, f + 1.05, z), 1.15, 1.15, 14, srgb(160, 60, 40), True, cap0=True); tube("PAINT", (x, f, z), (x, f + .95, z), .55, .5, 10, CHAR); tube("PAINT", (x, f + 1.05, z), (x, f + 1.12, z), .42, .40, 10, BLACK, True); tube("METAL", (x, f + 1.95, z), (x, f + 3.15, z), .80, .20, 12, srgb(140, 76, 50)); tube("METAL", (x, f + 3.15, z), (x, f + 4.7, z), .20, .20, 8, srgb(120, 66, 46)); mark("PROP", (x, f + .53, z), None, (2.1, 1.06, 2.1))
    for k in range(5): a = k * 1.26; tube("PAINT", (x + .18 * math.cos(a), f + 1.10, z + .18 * math.sin(a)), (x + .06 * math.cos(a), f + 1.48 + .07 * (k % 3), z + .06 * math.sin(a)), .09, 0, 5, sw="amber")
    for k in range(6): a = k * math.pi / 3 + .3; slatchair(x + 1.55 * math.cos(a), z + 1.55 * math.sin(a), f, math.atan2(-math.cos(a), -math.sin(a)), h=.74)
    for u, d_ in ((2.0, 6.0), (2.0, 9.0), (2.0, 12.0), (2.0, 15.4), (5.0, 15.6), (8.2, 15.4), (14.6, 5.0), (14.6, 8.0), (11.6, 11.3)):
        x, z = r.xz(u, d_); booth_table(x, z, f, .8, .8, srgb(176, 66, 42)); [slatchair(x, z + s * .66, f, (0 if s < 0 else math.pi)) for s in (-1, 1)]
    for d_ in (3.6, 7.2, 10.8, 14.4): a, b = r.p(0, f + 4.5, d_), r.p(L, f + 4.5, d_); box("WOOD", (a + b) / 2, (.18, .34, L), srgb(150, 96, 60), skip="ns")
    tube("METAL", r.p(.2, f + 4.1, 5.4), r.p(L - .3, f + 4.1, 5.4), .22, .22, 8, CHAR, True, cap0=True)
    for u, d_ in ((5.0, 5.2), (11.0, 5.2), (5.0, 10.4), (11.2, 9.6), (2.6, 13.4), (8.2, 13.2)): x, z = r.xz(u, d_); tube("STEEL", (x, f + 3.05, z), (x, f + 4.6, z), .01, .01, 3, BLACK); tube("PAINT", (x, f + 2.72, z), (x, f + 2.90, z), .09, .17, 8, sw="amber"); tube("PAINT", (x, f + 2.90, z), (x, f + 3.05, z), .17, .06, 8, sw="amber")
    S("MATWALL", Wall(r.xz(0, 17.0), r.xz(0, 0)).r(1.0, 12.0, f + .9, f + 2.9, .02)); [ME.q("CANVAS", a, b, f + .2, f + 3.1, -.30, srgb(150, 26, 30), back=True) for a, b in ((20.15, 20.6), (20.85, 21.25), (23.15, 23.6))]
    part("Burnside_Site")                               # side patio on brick pavers, string lights, towing sign
    drape("PAVER", -1440.75, -1434.2, -1347.45, -1320.2, 2, 6, WALK, srgb(196, 184, 174))
    for i in range(6):
        z = -1341.9 + 3.15 * i; x = -1438.9; y = walk(x, z); WB_ = srgb(128, 84, 62); box("WOOD", (x, y + .74, z), (2.3, .05, .72), srgb(150, 138, 122)); tube("STEEL", (x - .7, y, z), (x - .7, y + .72, z), .04, .04, 4, BLACK); tube("STEEL", (x + .7, y, z), (x + .7, y + .72, z), .04, .04, 4, BLACK); mark("PROP", (x, y + .4, z), None, (2.3, .8, .74))
        for s in (-1, 1):
            box("WOOD", (x, y + .44, z + s * .66), (2.3, .05, .36), WB_); [box("WOOD", (x, y + .60 + .17 * k, z + s * .87), (2.3, .14, .04), WB_, skip="bew") for k in range(3)]; [tube("STEEL", (x + a, y, z + s * .87), (x + a, y + 1.0, z + s * .87), .025, .025, 4, BLACK) for a in (-1.05, 1.05)]; mark("PROP", (x, y + .5, z + s * .78), None, (2.3, 1.0, .4))
    for z in (-1341.0, -1336.5, -1331.5): trough(-1437.3, -1436.8, z - 1.0, z + 1.0, walk(-1437, z) - .02, .48, BLACK, (1, 2), .55, .8)
    P = [(-1437.4, walk(-1437.4, z) + 2.95, z) for z in (-1343.2, -1337.0, -1331.0, -1325.0)]; [(tube("STEEL", (p[0], p[1] - 2.95, p[2]), p, .03, .03, 5, BLACK), mark("POLE", (p[0], p[1] - 2.95, p[2]), None, (.12, 3, .12))) for p in P]; strings(P); strings([P[0], ME.p(20.9, f + 3.3, .1), P[1], ME.p(17.6, f + 3.3, .1), P[1], ME.p(9.4, f + 3.3, .1), P[2]])
    x, z = -1437.3, -1344.7; y = walk(x, z); tube("STEEL", (x, y, z), (x, y + 1.0, z), .05, .05, 6, BLACK, True); mark("POLE", (x, y, z), None, (.15, 1.5, .15))
    for s in (-1, 1): a, b = V(x + s * .03, y, z - s * .28), V(x + s * .03, y, z + s * .28); S("PARKING", [b + UP * .72, a + UP * .72, a + UP * 1.56, b + UP * 1.56])
    for u in (5.55, 9.75): x, z = MN.xz(u, .40); y = walk(x, z); box("WOOD", (x, y + 1.0, z), (1.15, .05, .42), srgb(150, 138, 122)); tube("STEEL", (x, y, z), (x, y + .98, z), .04, .04, 4, BLACK); mark("PROP", (x, y + .5, z), None, (1.1, 1.0, .4))


# ------------------------------------------------------------------------------------------------ 2448: Tusk; 2454-2470: (ate-oh-ate), Eyela, Pet Samaritan
TN, TW = Wall(RING_T[0], RING_T[1]), Wall(RING_T[1], RING_T[2]); TU = 21.30                                                          # Tusk is the western 9.46 m of the front
T_TOP, T_LOW, T_ROOF = F_T + 6.55, F_T + 5.70, F_T + 5.0; E_TOP = F_E + 5.35
T_DOOR = (22.30, 23.22)


def build_tusk():
    lo = begin("Burnside_Tusk2448", RING_T); f = F_T; w = TN; B = TBLACK; hd = f + 3.62; L = w.L
    DR, W1, W2 = (22.16, 23.36, lo, hd), (23.42, 25.00, f + .45, hd), (25.72, 30.20, f + .78, hd); hs = [DR, W1, W2]; w.skin("LAP", TU, L, lo, T_LOW - .1, hs, 0, B); w.skin("LAP", TU + 4.3, L, T_LOW - .1, T_TOP - .1, (), 0, B)
    for h in (W1, W2): w.reveal("PAINT", h, .16, BLACK)
    w.reveal("PAINT", DR, .16, BLACK, sill=False); frame(w, (*DR[:2], f, hd), -.16, (), (f + 2.34, f + 2.62), BLACK, .07, door=(*T_DOOR, f + 2.30), both=True); leaf(w, T_DOOR[0] + .02, -.16, .88, f, srgb(160, 196, 190), hgt=2.26); apron(w, 21.95, 23.5, 1.2, -.32, f, col=mul(WHITE, .9))
    frame(w, W1, -.16, (), (f + 2.66,), BLACK, .09, both=True); frame(w, W2, -.16, (27.95,), (f + 2.66,), BLACK, .09, both=True); w.q("PAINT", 23.50, 24.92, f + .54, f + 1.02, -.17, srgb(176, 196, 196)); w.b("BRICK", 25.06, 25.66, lo, hd, 0, .05, srgb(66, 66, 72)); w.b("PAINT", TU - .02, TU + .10, lo, T_LOW - .1, 0, .05, BLACK, top=False)
    w.b("STEEL", TU, L + 1.15, f + 3.66, f + 3.94, 0, 1.15, srgb(44, 46, 54), bottom=True); [w.b("STEEL", u, u + .05, f + 3.60, f + 3.66, .06, 1.10, srgb(70, 74, 86), bottom=True) for u in np.linspace(TU + .3, L + .9, 9)]; bar(Wall(w.xz(TU), w.xz(L)), [(T_DOOR[0] - TU, T_DOOR[1] - TU)], f + 2.32, T_LOW)
    w.b("LAP", 25.75, 30.2, f + .02, f + .70, .0, .12, mul(B, .9)); trough(w.xz(30.1)[0], w.xz(26.0)[0], w.xz(0)[1] - .66, w.xz(0)[1] - .14, walk(*w.xz(28, .4)) + .46, .40, srgb(44, 46, 54), (2, 1, 0), .8, .55); rail_bench(w, 25.9, 30.1, walk(*w.xz(28, .9)), .70, 1.08, srgb(222, 150, 84), .44)
    # patio side: sliders and transoms, then plain siding
    q = TW; wl = [(.45, 3.10, f + .78, hd), (3.55, 8.30, f + .10, hd), (8.75, 11.60, f + .78, hd)]; q.skin("LAP", 0, q.L, lo, T_LOW - .1, wl, 0, B)
    for h, us in zip(wl, ((1.8,), (4.74, 5.92, 7.11), (10.2,))): q.reveal("PAINT", h, .16, BLACK); frame(q, h, -.16, us, (f + 2.66,), BLACK, .08, both=True)
    solid(q, 0, q.L, Y_SKIRT, T_LOW, -.28, .03); q.b("STEEL", -1.15, 12.2, f + 3.66, f + 3.94, 0, 1.15, srgb(44, 46, 54), bottom=True)
    nq = Wall(w.xz(TU + 4.3), w.xz(L)); cap(nq, T_TOP, .28, BLACK, 0, 0); T("LAP", [w.p(TU + 4.3, T_LOW - .1, 0), w.p(TU + 4.3, T_LOW - .1, -5.0), w.p(TU + 4.3, T_TOP, -5.0), w.p(TU + 4.3, T_TOP, 0)], B, -w.u); T("LAP", [w.p(L, T_LOW - .1, 0), w.p(L, T_LOW - .1, -5.0), w.p(L, T_TOP, -5.0), w.p(L, T_TOP, 0)], B, w.u); T("LAP", [w.p(TU + 4.3, T_ROOF, -5.0), w.p(L, T_ROOF, -5.0), w.p(L, T_TOP, -5.0), w.p(TU + 4.3, T_TOP, -5.0)], mul(B, 1.1), -w.n)
    x0, x1 = sorted((w.xz(TU + 4.3)[0], w.xz(L)[0])); flat("MEMB", x0, x1, -1347.05, -1342.3, T_TOP - .02, srgb(170, 172, 176)); cap(Wall(w.xz(TU), w.xz(TU + 4.3)), T_LOW, .28, BLACK, 0, 0, back=T_ROOF); cap(q, T_LOW, .28, BLACK, 0, 1, back=T_ROOF); xe = w.xz(TU)[0]; roof(-1425.6, xe, -1347.0, -1320.3, T_ROOF, srgb(190, 192, 198))
    # the taupe shops to the east
    C = TAUPE; g = F_E; b_ = [((.60, 2.70, g + .62, g + 3.45), "PET"), ((7.35, 8.35, g + .55, g + 3.45), "EYE"), ((9.75, 11.35, g + .55, g + 3.45), "EYE"), ((14.10, 15.55, g + .48, g + 3.45), "ATE"), ((17.05, 20.55, g + .48, g + 3.45), "ATE")]; recess = [((3.55, 5.35), "PET"), ((8.35, 9.75), "EYE"), ((15.55, 17.05), "ATE")]
    w.skin("STUCCO", 0, TU, lo, E_TOP - .1, [h for h, _ in b_] + [(*u, lo, g + 3.45) for u, _ in recess], 0, C); WR = srgb(104, 52, 40)
    for i, (h, p) in enumerate(b_): shop(w, h, .16, p, ((h[0] + h[1]) / 2,) if h[1] - h[0] > 2 else (), (g + 2.62, g + 2.86), BLACK, rc=C, sub=(0, 0, 1, 1) if i % 2 else (.3, 0, 1, 1)); w.q("WOOD", h[0] + .05, h[1] - .05, g + 2.64, g + 2.84, -.15, WR)
    for (a, b), p in recess:
        fl = walk(*w.xz((a + b) / 2, .2)) + .02; d = 1.15; [T("IPE", [w.p(u, lo, 0), w.p(u, lo, -d), w.p(u, g + 3.45, -d), w.p(u, g + 3.45, 0)], WR, o) for u, o in ((a, w.u), (b, -w.u))]; T("WOOD", [w.p(a, g + 3.45, 0), w.p(b, g + 3.45, 0), w.p(b, g + 3.45, -d), w.p(a, g + 3.45, -d)], mul(WR, .7), -UP); flat("FLAG", *sorted((w.xz(a)[0], w.xz(b)[0])), w.xz(0)[1] - .05, w.xz(0)[1] + d, fl); floor_mark(*sorted((w.xz(a)[0], w.xz(b)[0])), w.xz(0)[1] - .05, w.xz(0)[1] + d, fl)
        m = (a + b) / 2; frame(w, (a, b, fl, g + 3.45), -d, (m - .5, m + .5), (fl + 2.2,), BLACK, .09); S(p, w.r(a - .3, b + .3, fl, g + 3.5, -d - .5), sub=(.25, 0, .6, 1)); tube("METAL", w.p(m + .36, fl + .9, -d + .05), w.p(m + .36, fl + 1.35, -d + .05), .015, .015, 4, CHROME); solid(w, a, b, fl - .2, g + 3.45, -d - .08, -d + .02)
    x = 0.0
    for a, b in [u for u, _ in recess] + [(TU, TU)]: solid(w, x, a, Y_SKIRT, E_TOP, -.28, .03); solid(w, a, b, g + 3.45, E_TOP, -.28, .03) if b > a else None; x = b
    cap(Wall(w.xz(0), w.xz(TU)), E_TOP, .28, srgb(120, 128, 140), 1, 0, back=T_ROOF - .15); [w.q("PAINT", u - .01, u + .01, g + .1, E_TOP - .1, .004, mul(C, .7)) for u in (6.6, 13.1)]; w.b("STEEL", 2.95, 5.95, g + 3.62, g + 3.86, 0, 1.1, srgb(54, 56, 62), bottom=True)
    R = sides_of(RING_T); plain(Wall(RING_T[7], RING_T[0]), "STUCCO", lo, E_TOP, mul(C, .94), T_ROOF - .15, srgb(120, 128, 140)); plain(Wall(RING_T[2], RING_T[7]), "STUCCO", lo, E_TOP, mul(C, .9), T_ROOF - .15, srgb(120, 128, 140)); roof(xe, -1395.2, -1347.0, -1320.3, T_ROOF - .15, srgb(240, 232, 214)); skirt([RING_T[i] for i in (0, 1, 2, 7)], lo + .01)
    for i in range(3):
        for z in (-1339.2, -1333.7, -1328.3): x = -1412.2 + 6.15 * i; box("PAINT", (x, T_ROOF + .03, z), (1.2, .36, 2.9), OFFWHITE); flat("PAINT", x - .5, x + .5, z - 1.35, z + 1.35, T_ROOF + .215, srgb(186, 200, 206))
    for x, z, sx, sz, h in ((-1418.2, -1342.6, 2.6, 1.4, 1.0), (-1418.6, -1337.4, 1.3, 2.6, .9), (-1419.3, -1331.5, 1.2, 2.3, 1.0), (-1422.6, -1324.2, 1.5, 1.5, .9), (-1419.2, -1324.4, 1.9, 1.3, 1.1)): vent(x, z, T_ROOF, sx, sz, h, srgb(184, 188, 190), h > .95)
    part("Burnside_Signage"); S("TUSK", w.r(27.05, 29.55, f + 4.18, f + 5.28, .10)); w.b("PAINT", 27.02, 29.58, f + 4.15, f + 5.31, 0, .09, srgb(40, 42, 48), bottom=True); S("N2448", w.r(21.52, 21.94, f + 2.3, f + 2.46, .055)) ; S("NUM24", w.r(13.15, 14.05, g + 2.3, g + 2.62, .02))
    for s in (-1, 1): a, b = w.p(13.55, 0, .30), w.p(13.55, 0, 1.42); o = w.u * s * .012; l, r = (a, b) if s < 0 else (b, a); S("ATEOH", [l + o + UP * (g + 2.95), r + o + UP * (g + 2.95), r + o + UP * (g + 4.55), l + o + UP * (g + 4.55)])
    for v in (g + 2.90, g + 4.60): tube("STEEL", w.p(13.55, v, 0), w.p(13.55, v, 1.66), .028, .028, 5, BLACK)
    S("EYELA", w.r(8.3, 11.1, g + 3.85, g + 5.05, .05)); S("PETS", w.r(3.1, 5.8, g + 3.95, g + 4.63, .42)); w.b("PAINT", 3.06, 5.84, g + 3.9, g + 4.68, .34, .41, BLACK)
    c = w.p(4.45, g + 3.10, .72); A = np.arange(18) * 2 * math.pi / 18
    for s in (-1, 1): P = [c + w.u * s * .03 + w.n * .36 * math.cos(a) * -s + UP * .36 * math.sin(a) for a in A]; st = [(.5 + .5 * math.cos(a), .5 + .5 * math.sin(a)) for a in A]; P, st = (P, st) if normal(P) @ (w.u * s) > 0 else (P[::-1], st[::-1]); SP("PETDISC", P, st)
    tube("PAINT", c - w.u * .029, c + w.u * .029, .365, .365, 18, CHAR); [tube("STEEL", w.p(4.45, g + 3.44, d), w.p(4.45, g + 3.62, d), .01, .01, 3, BLACK) for d in (.55, .9)]; S("OPENR", w.r(14.5, 15.1, g + 3.0, g + 3.3, -.20)); S("POSTERS", w.r(17.3, 19.0, g + .58, g + 1.1, -.20)); S("HOURS", w.r(23.55, 24.05, f + 1.1, f + 1.7, -.19))
    part("Burnside_Interior")                           # bleached dowel ceiling, marble bar, tan banquettes, grey slat rails
    r = room((xe - .30, -1333.6), (-1425.68, -1333.6), 13.55, f, f + 4.1, "FLOORC", OFFWHITE, srgb(214, 208, 200), OFFWHITE, "l"); D = 13.45; inner(w, TU + .3, L - .2, f, f + 4.1, [(DR[0], W1[1], f - .01, hd), W2]); inner(q, .2, 13.5, f, f + 4.1, wl); W_ = r.L
    bq = Wall(r.xz(.02, D - 3.2), r.xz(.02, .4)); S("TUSKBAR", bq.r(.2, 9.2, f + .95, f + 4.05, .02)); counter(bq, .4, 7.6, 1.15, 1.85, f, 1.08, "PLASTER", PALEW, srgb(232, 232, 230)); [stool(*bq.xz(u, 2.35), f, .74, OFFWHITE, srgb(214, 160, 96)) for u in (1.0, 1.9, 2.8, 3.7, 4.6, 5.5, 6.4)]
    S("TUSKART", r.r(2.2, 8.4, f + 1.2, f + 2.5, .02)); [T("WOOD", [(a, f + 3.72, r.xz(0, D - .3)[1]), (a + .06, f + 3.72, r.xz(0, D - .3)[1]), (a + .06, f + 3.72, r.xz(0, .3)[1]), (a, f + 3.72, r.xz(0, .3)[1])], PALEW, -UP, (0, 0, 1)) for a in np.arange(-1425.3, xe - .5, .24)]
    bn = srgb(214, 148, 90)
    for a, b, c_, d_ in ((-1420.3, -1425.1, -1346.65, 0), ):
        bw = Wall((b, c_ - .02), (a, c_ - .02)); bw.b("PAINT", 0, bw.L, f, f + .42, .0, .52, srgb(190, 196, 196)); bw.b("PAINT", 0, bw.L, f + .42, f + .50, .0, .56, bn); bw.b("PAINT", 0, bw.L, f + .50, f + .92, .0, .12, bn); solid(bw, 0, bw.L, f, f + .9, 0, .55, "PROP")
    wb = Wall((-1425.50, -1336.2), (-1425.50, -1345.9)); wb.b("PAINT", 0, wb.L, f, f + .42, .0, .52, srgb(190, 196, 196)); wb.b("PAINT", 0, wb.L, f + .42, f + .50, .0, .56, bn); wb.b("PAINT", 0, wb.L, f + .50, f + .92, .0, .12, bn); solid(wb, 0, wb.L, f, f + .9, 0, .55, "PROP")
    for x, z, c_ in [(-1424.45, z, 1) for z in (-1344.6, -1342.7, -1340.8, -1338.9, -1337.0)] + [(x, -1345.65, 0) for x in (-1422.6, -1421.0)]: booth_table(x, z, f, .72, .72, OFFWHITE, foot=OFFWHITE); places(x, z, f + .745, .72, .72, 1); chair(x + .68 * c_, z + .68 * (1 - c_), f, -math.pi / 2 if c_ else math.pi, MINT, srgb(206, 146, 84))
    for x, z in ((-1422.1, -1341.5), (-1422.1, -1338.6)): booth_table(x, z, f, .72, .72, OFFWHITE, foot=OFFWHITE); [chair(x, z + s * .66, f, 0 if s < 0 else math.pi, MINT, srgb(206, 146, 84)) for s in (-1, 1)]
    for a, b in (((-1420.95, -1343.6), (-1420.95, -1336.6)),):                                                                       # slat rail between the bar and the tables
        sw = Wall(a, b); [sw.b("PAINT", 0, sw.L, f + .12 + .17 * k, f + .24 + .17 * k, -.03, .03, srgb(196, 202, 204), bottom=True) for k in range(6)]; [sw.q("PAINT", 0, sw.L, f + .12 + .17 * k, f + .24 + .17 * k, -.03, srgb(196, 202, 204), back=True) for k in range(6)]; [sw.b("PAINT", u - .05, u + .05, f, f + 1.14, -.04, .04, srgb(196, 202, 204)) for u in (0, 2.33, 4.66, 7.0)]; solid(sw, 0, sw.L, f, f + 1.12, -.05, .05)
    for x, z in ((-1423.3, -1342.8), (-1423.3, -1338.0), (-1418.9, -1342.2), (-1418.9, -1337.4)): tube("METAL", (x, f + 3.0, z), (x, f + 3.72, z), .012, .012, 4, BRASS); [(tube("METAL", (x, f + 3.0, z), (x + .42 * math.cos(a), f + 2.96, z + .42 * math.sin(a)), .010, .010, 3, BRASS), tube("PAINT", (x + .42 * math.cos(a), f + 2.90, z + .42 * math.sin(a)), (x + .54 * math.cos(a), f + 2.95, z + .54 * math.sin(a)), .065, .05, 5, sw="warm")) for a in (.4, 2.5, 4.6)]
    pot(-1417.3, -1346.1, f, .2, .4, OFFWHITE, 1.3, (2, 3))
    part("Burnside_Site")                               # patio: dark slat fence with planting, sail shade, mint chairs, one long table
    drape("PAVER", -1431.0, -1425.9, -1347.2, -1334.0, 1, 4, WALK, srgb(214, 210, 206)); y = walk(-1428.5, -1342); FB = srgb(44, 46, 54)
    for x0, x1, z0, z1 in ((-1430.9, -1427.5, -1347.2, -1346.7), (-1431.2, -1430.7, -1347.2, -1338.4), (-1431.2, -1430.7, -1336.9, -1334.2)): trough(x0, x1, z0, z1, y - .1, 1.2, FB, (2, 0, 3), 1.05, .75)
    for x, z in ((-1430.9, -1346.9), (-1430.9, -1342.2), (-1430.9, -1337.5), (-1426.3, -1337.5)): box("WOOD", (x, y + 1.5, z), (.12, 3.0, .12), FB); mark("POLE", (x, y, z), None, (.14, 3.0, .14))
    for i in range(5):                                  # shade cloth sagging between its wires
        a, b = -1346.9 + 1.88 * i, -1346.9 + 1.88 * (i + 1); m = (a + b) / 2; P = [(a, 2.98), (m, 2.72), (b, 2.98)]; [(T("CANVAS", q_, srgb(236, 232, 226), UP), T("CANVAS", q_, srgb(206, 200, 192), -UP)) for q_ in [[(-1430.9, y + h0, z0), (-1426.2, y + h0 + .12, z0), (-1426.2, y + h1 + .12, z1), (-1430.9, y + h1, z1)] for (z0, h0), (z1, h1) in zip(P, P[1:])]]
    booth_table(-1429.2, -1341.6, y, .85, 3.6, srgb(222, 156, 90)); [chair(-1429.2 + s * .74, z, y, -s * math.pi / 2, MINT, MINT) for s in (-1, 1) for z in (-1342.9, -1342.0, -1341.1, -1340.2)]
    for x, z in ((-1427.2, -1344.9), (-1427.2, -1338.6), (-1429.3, -1337.0)): table(x, z, y, .42, srgb(226, 226, 224)); [chair(x, z + s * .68, y, 0 if s < 0 else math.pi, MINT, MINT) for s in (-1, 1)]
    for x, z in ((-1431.9, -1344.5), (-1431.9, -1340.0), (-1428.6, -1347.95)): yy = dem(x, z); tube("WOOD", (x, yy - .1, z), (x, yy + 1.6, z), .07, .05, 5, srgb(120, 104, 90)); [S("MAGN", [c_ - u_, c_ + u_, c_ + u_ + UP * 3.1, c_ - u_ + UP * 3.1], mul(WHITE, k_)) for c_ in (V(x, yy + .9, z),) for u_, k_ in ((V(1.25, 0, 0), 1), (V(0, 0, 1.25), .85), (V(.88, 0, .88), .93))]; mark("POLE", (x, yy, z), None, (.2, 3, .2))
    strings([(-1430.9, y + 2.9, -1347.0), (-1426.1, y + 3.0, -1344.5), (-1430.9, y + 2.9, -1342.2), (-1426.1, y + 3.0, -1339.8), (-1430.9, y + 2.9, -1337.5)]); bike(-1420.6, -1349.75, math.pi, srgb(50, 80, 140)); bike(-1424.6, -1349.75, 0, srgb(60, 120, 130))


def site_burnside():
    part("Burnside_Site"); kerb_walk(-1643.2, -1591.3, -1372.45, KERB_N, KERB_N, 14); kerb_walk(-1518.4, -1505.6, -1372.55, KERB_N, KERB_N, 4); kerb_walk(-1485.0, -1394.9, KERB_S, -1347.45, KERB_S, 20)


def build_burnside24():
    build_heart(); build_pix(); build_screen_door(); build_matador(); build_tusk(); site_burnside()




# ================================================================================================ GLB 2: SE 28th Ave and Laurelhurst Market
# ------------------------------------------------------------------------------------------------ 304 SE 28th: Ken's Artisan Pizza, 1927
KW, KN = Wall(RING_K[3], RING_K[0]), Wall(RING_K[2], RING_K[3])                                                                      # SE 28th front, Pine Street flank
K_TOP, K_ROOF = F_K + 4.75, F_K + 4.35; K_REC, K_DOOR = (4.92, 8.18), (7.10, 8.04)


def slider(w, h, k=3, d=.16):
    """Ken's sliding fir windows: unequal leaves overlapping in two tracks, deep sill."""
    w.reveal("PAINT", h, d, srgb(60, 52, 48)); u0, u1 = h[:2]; e = [u0 + (u1 - u0) * t for t in ((0, .30, .60, 1.0) if k == 3 else np.linspace(0, 1, k + 1))]
    for i, (a, b) in enumerate(zip(e, e[1:])): frame(w, (a, b + (.04 if i < k - 1 else 0), h[2], h[3]), -d + .035 * i, (), (), FIR, .10, both=True, mat="WOOD")
    w.b("WOOD", u0 - .03, u1 + .03, h[2] - .06, h[2], -.06, .07, mul(FIR, .75))


def build_kens():
    lo = begin("SE28th_KensPizza304", RING_K); f = F_K; w = KW; C = OLIVE; L = w.L; d = .95; hd = f + 3.25
    WN, WS = (.82, 4.12, f + .62, f + 2.78), (9.95, 14.05, f + .62, f + 2.78); w.skin("BRICK", 0, L, lo, K_TOP - .1, [WN, WS, (*K_REC, lo, hd)], 0, C); slider(w, WN); slider(w, WS)
    for a, b in ((0, .55), (4.34, 4.90), (9.10, 9.62), (14.45, L)): w.b("BRICK", a, b, lo, f + 3.02, 0, .09, mul(C, .97), top=False)
    for a, b in ((.55, 4.34), (9.62, 14.45)): w.b("STUCCO", a, b, lo, f + .50, 0, .07, mul(C, .88)); w.b("STUCCO", a, b, f + 2.86, f + 3.10, 0, .03, mul(C, .95))
    w.b("IPE", -.02, K_REC[0] - .06, f + 3.10, f + 3.52, 0, .11, IPE, bottom=True); w.b("IPE", 9.06, L + .02, f + 3.10, f + 3.52, 0, .11, IPE, bottom=True); w.b("IPE", K_REC[0] - .06, 9.06, f + 2.92, f + 4.02, 0, .22, IPE, bottom=True); w.q("PAINT", 6.98, 7.0, f + 2.92, f + 4.02, .225, mul(IPE, .3)); w.b("IPE", 8.18, 9.06, lo, f + 2.92, 0, .18, IPE, top=False)
    for u, o in ((K_REC[0], w.u), (K_REC[1], -w.u)): T("IPE" if o @ w.u < 0 else "STUCCO", [w.p(u, lo, .1), w.p(u, lo, -d), w.p(u, hd, -d), w.p(u, hd, .1)], IPE if o @ w.u < 0 else C, o)
    T("PAINT", [w.p(K_REC[0], f + 2.92, .2), w.p(K_REC[1], f + 2.92, .2), w.p(K_REC[1], hd, -d), w.p(K_REC[0], hd, -d)], mul(C, .8), -UP); a0 = K_REC[0]
    for a, b, v0, v1 in ((a0, a0 + .62, f + .30, hd), (a0 + 1.32, K_DOOR[0] - .05, f + .30, f + 2.45), (a0 + .62, a0 + 1.32, f + .30, f + .48), (a0 + .62, a0 + 1.32, f + 2.02, f + 2.45), (K_DOOR[0] - .05, K_REC[1], f + 2.28, f + 2.45)): w.q("IPE", a, b, v0, v1, -d, IPE)
    w.q("STUCCO", a0, K_DOOR[0] - .05, lo, f + .30, -d + .02, srgb(190, 190, 184)); frame(w, (a0 + .62, a0 + 1.32, f + .48, f + 2.02), -d - .02, (), (), mul(IPE, .8), .05); frame(w, (a0 + .62, K_REC[1], f + 2.45, hd), -d - .02, (), (), mul(IPE, .9), .06); w.q("IPE", a0, a0 + .62, f + 2.45, hd, -d + .005, IPE)
    frame(w, (K_DOOR[0] - .05, K_REC[1], f, f + 2.28), -d, (), (), FIR, .06, door=(*K_DOOR, f + 2.24), mat="WOOD", both=True); leaf(w, K_DOOR[1] - .02, -d, .90, f, FIR, hgt=2.2, wood=True); apron(w, *K_REC, .40, -d, f, col=mul(WHITE, .86))
    solid(w, 0, a0, Y_SKIRT, K_TOP, -.28, .05); solid(w, K_REC[1], L, Y_SKIRT, K_TOP, -.28, .05); solid(w, *K_REC, f + 2.92, K_TOP, -.28, .2); solid(w, a0, K_DOOR[0], f - .2, hd, -d - .08, -d + .04); solid(w, *K_DOOR, f + 2.26, hd, -d - .08, -d + .04)
    w.b("PAINT", a0 + .12, a0 + .50, f + 1.06, f + 1.46, -d + .01, -d + .16, BLACK, bottom=True)
    # Pine Street flank: shallow pilasters, one more sliding window at the corner, high windows, the service door
    q = KN; L2 = q.L; hn = [(L2 - 4.35, L2 - .95, f + .62, f + 2.78), (L2 - 9.3, L2 - 6.1, f + .62, f + 2.78), (L2 - 14.0, L2 - 11.2, f + 1.35, f + 2.78), (9.2, 11.6, f + 1.5, f + 2.7), (3.4, 5.8, f + 1.5, f + 2.7)]; q.skin("BRICK", 0, L2, lo, K_TOP - .1, hn, 0, C); slider(q, hn[0]); slider(q, hn[1]); slider(q, hn[2], 2)
    for h in hn[3:]: shop(q, h, .14, "KENSIDE", (h[0] + .8, h[0] + 1.6), (h[2] + .6,), STEEL, "PAINT", srgb(60, 52, 48), .8)
    for u in (0, 5.9 + .6, 12.1, 16.15, L2 - 10.4, L2 - 5.5, L2 - .55): q.b("BRICK", u, min(u + .55, L2), lo, f + 3.02, 0, .09, mul(C, .97), top=False)
    q.b("PAINT", 7.35, 8.45, f + .02, f + 2.15, 0, .05, srgb(70, 62, 56)); q.b("IPE", L2 - 10.4, L2 + .02, f + 3.10, f + 3.52, 0, .11, IPE, bottom=True); solid(q, 0, L2, Y_SKIRT, K_TOP, -.28, .05); [q.b("METAL", u, u + .38, f + .9, f + 1.55, 0, .16, srgb(170, 174, 170)) for u in (1.0, 1.5)]
    S_, E_ = Wall(RING_K[0], RING_K[1]), Wall(RING_K[1], RING_K[2]); plain(S_, "BRICK", lo, K_TOP, srgb(190, 108, 84), K_ROOF, CHAR); plain(E_, "BRICK", lo, K_TOP, srgb(190, 108, 84), K_ROOF, CHAR, [(4.0, 5.2, f + 1.2, f + 2.4), (9.6, 10.8, f + 1.2, f + 2.4)], ("BLINDS",)); cap(w, K_TOP, .28, srgb(104, 100, 90), back=K_ROOF); cap(q, K_TOP, .28, srgb(104, 100, 90), back=K_ROOF); skirt(RING_K, lo + .01)
    roof(-1161.45, -1131.4, -1110.55, -1095.95, K_ROOF)
    for x, z, sx, sz, h in ((-1147.4, -1109.4, 1.4, 1.5, 1.1), (-1146.9, -1098.9, 1.3, 1.9, 1.0), (-1136.6, -1098.9, 1.3, 1.9, 1.0), (-1154.0, -1107.3, .9, 1.0, .8), (-1142.4, -1100.4, .7, .9, .9), (-1134.6, -1102.5, .8, .9, .7)): vent(x, z, K_ROOF, sx, sz, h, srgb(206, 208, 206), h > .95)
    for x, z, sx, sz in ((-1143.9, -1099.0, 2.3, 1.5), (-1133.9, -1099.0, 1.9, 1.3), (-1132.8, -1108.6, 1.1, .7), (-1132.8, -1106.5, 1.1, .7), (-1132.8, -1104.5, 1.1, .7)): box("PAINT", (x, K_ROOF + .16, z), (sx + .2, .32, sz + .2), OFFWHITE); flat("PAINT", x - sx / 2, x + sx / 2, z - sz / 2, z + sz / 2, K_ROOF + .325, srgb(120, 130, 136))
    a, b = (-1141.8, K_ROOF + .6, -1099.5), (-1137.2, K_ROOF + .6, -1104.6); tube("METAL", a, b, .26, .26, 8, GALV, True, cap0=True); tube("METAL", (-1148.6, K_ROOF, -1103.4), (-1148.6, K_ROOF + 1.9, -1103.4), .24, .24, 8, GALV); tube("METAL", (-1148.6, K_ROOF + 1.95, -1103.4), (-1148.6, K_ROOF + 2.2, -1103.4), .40, .10, 8, GALV, True, cap0=True)
    part("SE28th_Signage"); c = w.p(1.15, f + 3.42, 1.10); A = np.arange(22) * 2 * math.pi / 22                                       # the oval disc on its bar
    for s in (-1, 1): P = [c + w.u * s * .02 + w.n * .78 * math.cos(a) * -s + UP * .40 * math.sin(a) for a in A]; st = [(.5 + .5 * math.cos(a), .5 + .5 * math.sin(a)) for a in A]; P, st = (P, st) if normal(P) @ (w.u * s) > 0 else (P[::-1], st[::-1]); SP("KENS", P, st)
    for a, b in zip(A, np.roll(A, -1)): p0, p1 = (c + w.n * .78 * math.cos(t) + UP * .40 * math.sin(t) for t in (a, b)); T("METAL", [p0 - w.u * .02, p0 + w.u * .02, p1 + w.u * .02, p1 - w.u * .02], GALV, p0 + p1 - 2 * c)
    w.b("STEEL", 1.11, 1.19, f + 3.94, f + 4.02, .10, 2.0, CHAR, bottom=True); w.b("STEEL", 1.05, 1.25, f + 3.84, f + 4.12, 0, .10, CHAR); [tube("STEEL", w.p(1.15, f + 3.72, e), w.p(1.15, f + 3.94, e), .018, .018, 4, GALV) for e in (.75, 1.5)]
    S("N304", w.r(6.30, 6.98, f + 2.08, f + 2.42, -d + .02)); S("POSTERS", w.r(a0 + .68, a0 + 1.26, f + 1.55, f + 1.95, -d), sub=(0, 0, .5, 1)); S("MENU", w.r(7.35, 7.75, f + 1.2, f + 1.7, -d - .12))
    for q2, us in ((w, (.28, 4.62, 9.36, 14.72)), (KN, (L2 - .28, L2 - 5.2))):
        for u in us: tube("PAINT", q2.p(u, f + 2.05, .19), q2.p(u, f + 2.45, .19), .07, .07, 8, BLACK, True, cap0=True); E("warm", [q2.p(u, f + 2.045, .19) + V(.05 * math.cos(a), 0, .05 * math.sin(a)) for a in np.arange(6) * math.pi / 3], -UP)
    part("SE28th_Interior")                             # wood-fired oven at the back, salvaged roller-coaster fir for the bar and tables
    r = room((-1147.1, -1110.62), (-1147.1, -1096.15), 14.45, f, f + 4.1, "FLOORC", srgb(214, 190, 150), srgb(150, 118, 96), srgb(150, 120, 96), "r"); D = 14.3; inner(w, .3, L - .3, f, f + 4.1, [WN, WS, (*K_REC, f - .01, hd)], srgb(206, 180, 140)); inner(KN, L2 - 14.5, L2 - .3, f, f + 4.1, hn[:3], srgb(206, 180, 140))
    S("OVEN", r.r(3.6, 14.1, f + .02, f + 3.96, .02)); S("CHALK", r.r(.5, 3.2, f + 1.5, f + 3.4, .02)); o = r.p(7.3, f, 1.55)                                                                                   # dome, arch, fire
    P0 = [(1.66, 0), (1.66, 1.05), (1.52, 1.75), (1.10, 2.25), (.45, 2.48)]; n_ = 14
    for (ra, va), (rb, vb) in zip(P0, P0[1:]):
        for i in range(n_): t0, t1 = 2 * math.pi * i / n_, 2 * math.pi * (i + 1) / n_; q_ = [o + V(R_ * math.cos(t), v, R_ * math.sin(t)) for R_, v, t in ((ra, va, t0), (ra, va, t1), (rb, vb, t1), (rb, vb, t0))]; T("BRICK" if va < 1 else "STUCCO", q_, srgb(190, 104, 76) if va < 1 else srgb(226, 206, 176), V(math.cos((t0 + t1) / 2), .2, math.sin((t0 + t1) / 2)))
    tube("METAL", o + UP * 2.4, o + UP * 4.1, .24, .24, 8, CHAR); fq = Wall((r.p(6.55, 0, 3.28)[0], r.p(6.55, 0, 3.28)[2]), (r.p(8.05, 0, 3.28)[0], r.p(8.05, 0, 3.28)[2])); S("FIRE", fq.r(0, fq.L, f + 1.0, f + 1.80, .0)); fq.b("STUCCO", -.14, 0, f + .95, f + 1.9, -.5, .06, CHAR); fq.b("STUCCO", fq.L, fq.L + .14, f + .95, f + 1.9, -.5, .06, CHAR); fq.b("STUCCO", -.14, fq.L + .14, f + 1.80, f + 1.98, -.5, .07, CHAR, bottom=True); fq.b("PAINT", -.3, fq.L + .3, f + .90, f + .98, -.3, .30, srgb(120, 116, 112), bottom=True); solid(r, 5.6, 9.0, f, f + 2.4, 0, 3.4, "PROP")
    counter(r, 9.6, 13.6, 3.0, 3.75, f, 1.08, col=FIR, top=srgb(226, 226, 224)); counter(r, 1.2, 5.0, 3.0, 3.75, f, 1.10, col=srgb(206, 130, 74), top=srgb(206, 130, 74)); [stool(*r.xz(u, 4.25), f, .74, BLACK, FIR) for u in (1.6, 2.4, 3.2, 4.0, 4.7, 10.2, 11.2, 12.2, 13.1)]; S("KENWALL", Wall(r.xz(r.L, 0), r.xz(r.L, D)).r(1.0, 12.5, f + 1.0, f + 3.1, .02))
    for k in range(5): x, y_, z = r.p(10.1 + .75 * k, f + 1.14, 3.35); tube("PAINT", (x, y_, z), (x, y_ + .03, z), .17, .17, 10, srgb((226, 232)[k % 2], 170, 90), True)
    for u, e in ((3.3, 6.5), (3.3, 9.3), (3.3, 12.1), (11.0, 6.7), (11.0, 9.3), (11.0, 12.1), (7.0, 7.1)):                            # heavy bolted tables
        x, z = r.xz(u, e); box("WOOD", (x, f + .72, z), (.95, .09, 1.9), srgb(206, 130, 74), skip=""); [box("WOOD", (x, f + .34, z + s * .68), (.60, .68, .14), srgb(170, 104, 60), skip="bt") for s in (-1, 1)]; mark("PROP", (x, f + .38, z), None, (.95, .76, 1.9)); places(x, z, f + .765, .95, 1.2, 2); [chair(x + s * .78, z + t, f, -s * math.pi / 2, CHAR, srgb(150, 92, 58)) for s in (-1, 1) for t in (-.45, .45)]
    for e in (3.0, 6.4, 9.8, 13.0):                     # timber trusses under the roof
        a, b = r.p(0, f + 3.35, e), r.p(r.L, f + 3.35, e); box("WOOD", (a + b) / 2, (.16, .26, r.L), srgb(176, 116, 70), skip="ns"); m = (a + b) / 2
        for s in (-1, 1): tube("WOOD", m + V(0, .6, 0), m + V(0, .05, s * 4.2), .06, .06, 4, srgb(176, 116, 70))
    for u, e in ((3.3, 6.5), (3.3, 9.3), (3.3, 12.1), (11.0, 6.7), (11.0, 9.3), (11.0, 12.1), (7.2, 9.6)): x, z = r.xz(u, e); pendant(x, f + 2.25, z, f + 3.3, srgb(150, 70, 46), .20)
    pot(*r.xz(5.6, 13.6), f, .24, .45, CHAR, 1.3, (2, 1)); part("SE28th_Site"); x, z = w.xz(10.1, 1.0); [pot(*w.xz(u, .55), walk(*w.xz(u, .55)), .28, .5, CHAR, 1.0, (1, 0)) for u in (9.35, 14.6)]; rail_bench(w, 10.4, 13.6, walk(*w.xz(12, .3)) - .05, .14, .52, IPE); kerb_walk(-1161.75, -1131.1, -1113.6, -1110.9, -1113.6, 7)


# ------------------------------------------------------------------------------------------------ the Sunrose, SE 28th from Burnside to Ankeny: Cheese & Crack at no. 22
UW, UN, US = Wall(RING_U[7], RING_U[0]), Wall(RING_U[6], RING_U[7]), Wall(RING_U[0], RING_U[1])
U_L = (F_C + 4.05, F_C + 7.10, F_C + 10.15); U_TOP, U_ROOF = F_C + 14.1, F_C + 13.3; C_REC, C_DOOR, C_WIN = (32.35, 35.75), (34.55, 35.50), (36.55, 41.35)
BALC_W = ((5.8, 9.7), (18.9, 22.9), (26.4, 30.2), (33.9, 37.7), (41.0, 45.0), (50.2, 53.9)); BALC_N, BALC_S = ((6.3, 10.9),), ((5.0, 8.8), (11.9, 15.9), (19.2, 22.7))


def balcony(w, u0, u1, v, d=1.38):
    """White slab with a slotted guard, seen from below as much as from above."""
    w.b("PAINT", u0, u1, v - .22, v, 0, d, OFFWHITE, bottom=True); S("RAIL", w.r(u0 + .03, u1 - .03, v + .02, v + 1.05, d - .05), sub=(0, 0, 1, 1)); mark("FLOOR", w.p((u0 + u1) / 2, v - .11, d / 2), np.c_[w.u, UP, w.n], (u1 - u0, .22, d))
    for u in (u0 + .04, u1 - .04): S("RAIL", [w.p(u, v + .02, 0), w.p(u, v + .02, d - .05), w.p(u, v + 1.05, d - .05), w.p(u, v + 1.05, 0)], sub=(0, 0, .36, 1))
    w.b("STEEL", u0, u1, v + 1.05, v + 1.10, d - .08, d - .02, STEEL); solid(w, u0, u1, v, v + 1.1, d - .09, d - .01)


def upper(w, zones, balc, dark):
    """Three residential floors. zones: bone-coloured bays (u0, u1); dark: window spans between them."""
    edges = sorted({0.0, w.L} | {e for z in zones for e in z})
    for a, b in zip(edges, edges[1:]):
        bone = any(z[0] - 1e-6 <= a and b <= z[1] + 1e-6 for z in zones); hh = []
        for v in U_L: hh += [(u0 + .45, u1 - .45, v + .06, v + 2.40) for u0, u1 in balc if a <= u0 and u1 <= b] + [(u0, u1, v + .62, v + 2.40) for u0, u1 in dark if a <= u0 and u1 <= b]
        w.skin("STUCCO" if bone else "LAP", a, b, F_C + 3.85, U_TOP - .1, hh, 0, BONE if bone else SBLACK)
        for i, h in enumerate(hh): n = round(h[0] * 7 + h[2] * 3) % 5; wide = h[1] - h[0]; lit(w, h, .12, f"APT{n}", (h[0] + wide * .36,) if wide > 1.3 else (), (), SFRAME, "PAINT", mul(SFRAME, .9), sub=(0, 0, min(1, wide / 2.6), 1), k=(.95, .7, .85, .6, .8)[n], t=.08)
    for v in U_L: [balcony(w, *b, v) for b in balc]


def build_sunrose():
    lo = begin("SE28th_Sunrose_CheeseCrack", RING_U); f = F_C; w = UW; L = w.L; hd = f + 3.25; d = 1.7; tp = f + 3.85
    wins = [((.95, 5.60), "SHOPA"), ((8.30, 12.90), "SHOPA"), ((13.95, 17.70), "SHOPB"), ((21.00, 25.20), "OPTIC"), ((27.90, 31.40), "OPTIC"), ((46.10, 50.60), "SHOPB"), ((53.30, 59.90), "SHOPA")]; doors = [((6.45, 7.55), "SHOPA"), ((18.60, 19.70), "SHOPB"), ((26.00, 27.10), "OPTIC"), ((42.70, 44.60), "LOBBY"), ((51.40, 52.50), "SHOPA")]
    g = lambda u: walk(*w.xz(u, .3)) + .02; hw = [(*u, f + .68, hd) for u, _ in wins]; hd_ = [(*u, lo, hd) for u, _ in doors]; CW = (*C_WIN, f + .62, hd)
    w.skin("LAP", 0, L, lo, tp, hw + hd_ + [CW, (*C_REC, lo, hd + .2)], 0, SBLACK)
    for h, (_, p) in zip(hw, wins): shop(w, h, .22, p, ((h[0] + h[1]) / 2,), (), SFRAME, "PAINT", SFRAME); w.b("PAINT", h[0] - .05, h[1] + .05, h[2] - .07, h[2], -.05, .07, SFRAME)
    for h, (_, p) in zip(hd_, doors):
        m = (h[0] + h[1]) / 2; y = g(m); w.reveal("STUCCO", h, .9, BONE, sill=False); frame(w, (h[0], h[1], y, hd), -.9, (m,) if h[1] - h[0] > 1.5 else (), (y + 2.25,), SFRAME, .09); S(p, w.r(h[0] - .3, h[1] + .3, y, hd + .1, -1.5), sub=(.3, 0, .6, 1)); q = [w.p(h[0], y, 0), w.p(h[1], y, 0), w.p(h[1], y, -.9), w.p(h[0], y, -.9)]; T("FLAG", q, WHITE, UP); slab4("FLOOR", *q); solid(w, h[0], h[1], y - .2, hd, -1.0, -.88); tube("METAL", w.p(h[1] - .2, y + .9, -.84), w.p(h[1] - .2, y + 1.4, -.84), .015, .015, 4, CHROME)
    for u in (.02, 7.72, 13.10, 20.15, 25.35, 31.55, 36.02, 41.55, 45.35, 52.65, 60.35): w.b("STUCCO", u, u + .58, lo, tp - .02, 0, .12, BONE, top=False)
    x = 0.0
    for a, b in sorted([h[:2] for h in hd_] + [C_REC]): solid(w, x, a, Y_SKIRT, tp, -.28, .06); solid(w, a, b, hd, tp, -.28, .06); x = b
    solid(w, x, L, Y_SKIRT, tp, -.28, .06); solid(w, 0, L, tp, U_TOP, -.28, .03)
    # no. 22: recessed entry between bone piers, the big pane on the window bar
    w.reveal("STUCCO", (*C_REC, lo, hd + .2), d, BONE, sill=False); frame(w, (C_REC[0], C_DOOR[0] - .05, f + .30, hd + .2), -d, (33.4,), (f + 2.4,), SFRAME, .08, both=True); w.q("LAP", C_REC[0], C_DOOR[0] - .05, f, f + .30, -d, SBLACK); frame(w, (C_DOOR[0] - .05, C_REC[1], f, hd + .2), -d, (), (f + 2.4,), SFRAME, .07, door=(*C_DOOR, f + 2.34), both=True); leaf(w, C_DOOR[0] + .02, -d, .90, f, SFRAME, hgt=2.3); apron(w, *C_REC, .60, -d, f); solid(w, C_REC[0], C_DOOR[0], f - .2, hd + .2, -d - .08, -d + .04); solid(w, *C_DOOR, f + 2.36, hd + .2, -d - .08, -d + .04)
    w.reveal("PAINT", CW, .26, SFRAME); frame(w, CW, -.24, (38.9,), (), srgb(120, 114, 104), .07, both=True); w.b("PAINT", CW[0] - .05, CW[1] + .05, CW[2] - .08, CW[2], -.05, .12, SFRAME)
    sb = hd - .25; w.b("PAINT", 32.15, 35.95, sb - .02, sb + .78, .0, 1.20, srgb(232, 230, 224)); T("WOOD", [w.p(32.15, sb - .02, 1.2), w.p(35.95, sb - .02, 1.2), w.p(35.95, sb - .02, 0), w.p(32.15, sb - .02, 0)], srgb(190, 156, 116), -UP, w.n); [T("PAINT", [w.p(u, sb - .025, 1.18), w.p(u + .035, sb - .025, 1.18), w.p(u + .035, sb - .025, .02), w.p(u, sb - .025, .02)], srgb(90, 70, 52), -UP) for u in np.arange(32.25, 35.9, .17)]
    upper(w, [(a - .55, b + .55) for a, b in BALC_W], BALC_W, [(1.0, 4.4), (11.3, 14.2), (15.0, 17.4), (23.75, 25.45), (31.1, 33.0), (38.55, 40.15), (46.5, 49.0), (55.3, 57.5), (58.4, 60.5)])
    # Burnside and Ankeny ends
    for q, balc, zn, dk, sw in ((UN, BALC_N, ((5.7, 11.5),), ((1.2, 4.2), (12.6, 15.4), (17.0, 20.9)), ((1.0, 5.4), (6.6, 11.2), (12.2, 15.6), (17.4, 21.5))), (US, BALC_S, ((4.4, 9.4), (11.3, 16.5)), ((1.2, 3.6), (9.75, 11.0)), ((1.4, 5.4), (7.0, 11.0), (12.8, 16.8)))):
        hh = [(a, b, max(f + .68, walk(*q.xz(a, .3)) + .3), hd) for a, b in sw]; q.skin("LAP", 0, q.L, lo, tp, hh, 0, SBLACK); [shop(q, h, .22, ("SHOPA", "SHOPB")[i % 2], ((h[0] + h[1]) / 2,), (), SFRAME, "PAINT", SFRAME) for i, h in enumerate(hh)]; [q.b("STUCCO", u, u + .5, lo, tp - .02, 0, .12, BONE, top=False) for u in (.02, 5.85, 11.5, 16.2, q.L - .52)]; upper(q, zn, balc, dk); solid(q, 0, q.L, Y_SKIRT, U_TOP, -.28, .03)
    for i in (1, 2, 3, 4, 5):                           # lane side
        q = Wall(RING_U[i], RING_U[i + 1]); hh = [(u, u + 1.5, v + .62, v + 2.3) for v in U_L for u in np.arange(2.2, q.L - 2, 5.0)] if i == 3 else []; q.skin("LAP", 0, q.L, lo, U_TOP - .1, hh, 0, mul(SBLACK, 1.2)); solid(q, 0, q.L, Y_SKIRT, U_TOP, -.28, .03)
        for k, h in enumerate(hh): lit(q, h, .10, f"APT{k % 5}", ((h[0] + h[1]) / 2,), (), SFRAME, "PAINT", SFRAME, sub=(0, 0, .6, 1), k=.7, t=.08)
    for i, (a, b) in enumerate(zip(RING_U, RING_U[1:] + RING_U[:1])): cap(Wall(a, b), U_TOP, .30, srgb(206, 204, 198), -1 if i in (3, 5) else 1, -1 if i in (2, 4) else 1, back=U_ROOF)
    roof(-1159.8, -1140.3, -1349.4, -1288.4, U_ROOF); roof(-1140.3, -1137.2, -1349.3, -1337.8, U_ROOF); roof(-1140.3, -1137.6, -1300.0, -1288.4, U_ROOF)
    for k in range(14): vent(-1151.2, -1339.2 + 2.75 * k, U_ROOF, .62, .9, .55, srgb(150, 140, 156), k % 2 == 0)
    box("STUCCO", (-1151.7, U_ROOF + 1.3, -1295.9), (3.3, 2.6, 5.4), OFFWHITE); mark("BOX", (-1151.7, U_ROOF + 1.3, -1295.9), None, (3.3, 2.6, 5.4)); tube("METAL", (-1157.2, U_ROOF + .6, -1327.3), (-1155.4, U_ROOF + .6, -1325.7), .28, .28, 8, GALV, True, cap0=True); tube("METAL", (-1155.4, U_ROOF + .6, -1325.7), (-1151.8, U_ROOF + .6, -1325.7), .28, .28, 8, GALV, True, cap0=True); tube("METAL", (-1156.6, U_ROOF + .5, -1335.0), (-1152.4, U_ROOF + .5, -1335.0), .2, .2, 8, GALV, True, cap0=True)
    for x, z in ((-1152.2, -1344.2), (-1148.2, -1343.8), (-1142.4, -1342.2), (-1158.0, -1339.3), (-1149.4, -1336.2), (-1146.6, -1336.2), (-1154.4, -1301.2), (-1143.0, -1299.4)): pipe(x, z, U_ROOF, .6, .11)
    skirt(RING_U, lo + .01)
    part("SE28th_Signage"); S("CHEESEBOX", w.r(32.9, 35.2, sb + .02, sb + .74, 1.212), sub=(0, .06, 1, .94)); L_, R_ = w.p(32.143, 0, .05), w.p(32.143, 0, 1.17); S("CHEESEBOX", [L_ + UP * (sb + .02), R_ + UP * (sb + .02), R_ + UP * (sb + .74), L_ + UP * (sb + .74)], sub=(.03, .06, .97, .94)); L_, R_ = w.p(35.957, 0, 1.17), w.p(35.957, 0, .05); S("CHEESEBOX", [L_ + UP * (sb + .02), R_ + UP * (sb + .02), R_ + UP * (sb + .74), L_ + UP * (sb + .74)], sub=(.03, .06, .97, .94))
    S("CHEESEN", w.r(39.5, 40.9, f + 1.85, f + 3.15, -.42)); w.b("PAINT", 39.46, 40.94, f + 1.81, f + 3.19, -.47, -.43, BLACK, bottom=True); [tube("STEEL", w.p(u, f + 3.19, -.45), w.p(u, hd, -.45), .006, .006, 3, GALV) for u in (39.7, 40.7)]; w.b("PAINT", 27.95, 31.35, hd + .03, hd + .55, .12, .9, srgb(150, 206, 210), bottom=True); S("OPTICS", w.r(28.0, 31.3, hd + .05, hd + .53, .912)); S("OPTICS", [w.p(27.943, hd + .05, .14), w.p(27.943, hd + .05, .88), w.p(27.943, hd + .53, .88), w.p(27.943, hd + .53, .14)], sub=(0, 0, .5, 1)); S("N28", w.r(42.95, 43.5, hd - .42, hd - .12, -.85)); S("POSTERS", w.r(36.7, 37.9, f + .72, f + 1.1, -.30)); S("OPENR", w.r(21.3, 21.9, f + 2.4, f + 2.7, -.28))
    part("SE28th_Interior")                             # bead-board counter with crates and the giant cone, live-edge window bar, steel stools
    z0, z1 = w.xz(31.9)[1], w.xz(41.7)[1]; r = room((-1152.45, z0), (-1152.45, z1), 1160.0 - 1152.45 - .1, f, f + 3.4, "FLOORC", srgb(190, 182, 170), srgb(140, 134, 128), srgb(206, 200, 190)); D = 7.45; q = Wall(w.xz(C_REC[0] - .3, -d - .03), w.xz(C_REC[1] + .35, -d - .03)); inner(w, 36.1, 41.7, f, f + 3.4, [CW], srgb(190, 182, 170), -.28); T("PLASTER", [w.p(36.1, f, -.28), w.p(36.1, f, -d), w.p(36.1, f + 3.4, -d), w.p(36.1, f + 3.4, -.28)], srgb(190, 182, 170), w.u)
    S("CHEESEB", r.r(.3, 9.5, f + .9, f + 3.3, .02)); counter(r, 1.0, 7.4, 1.5, 2.25, f, 1.05, col=srgb(70, 104, 120), top=srgb(150, 148, 148)); cf = r.p(0, 0, 2.27); [r.q("PAINT", u, u + .018, f + .04, f + 1.02, 2.262, srgb(40, 64, 76)) for u in np.arange(1.1, 7.4, .2)]
    for k in range(6): u = 1.3 + .95 * k; r.b("WOOD", u, u + .88, f + 1.10, f + 1.48, 1.55, 1.9, srgb(232, 184, 120)); S("CRATE", r.r(u + .02, u + .86, f + 1.12, f + 1.46, 1.908)); [bottle(r.p(u + .2 + .17 * j, f + 1.48, 1.72), srgb(226, 190, 110), .32) for j in range(3)] if k % 2 else None
    c = r.p(6.9, f + 1.48, 1.75); tube("PAINT", c, c + UP * .32, .11, .17, 10, srgb(232, 170, 84)); [tube("PAINT", c + UP * (.32 + .10 * i), c + UP * (.42 + .10 * i), .17 - .045 * i, .19 - .05 * i if i < 3 else 0, 10, srgb(250, 244, 230)) for i in range(4)]; pot(*r.xz(5.2, 1.72), f + 1.48, .12, .22, srgb(236, 200, 40), .55, (2, 2), n=2)
    for u in (1.5, 2.4, 3.3, 4.2, 5.1, 6.0): stool(*r.xz(u, 2.75), f, .72, GALV, srgb(150, 110, 76), back=math.pi / 2 if r.n[0] > 0 else -math.pi / 2)
    wb = Wall(w.xz(C_WIN[1], -.95), w.xz(C_WIN[0], -.95)); wb.b("WOOD", 0, wb.L, f + .96, f + 1.03, -.62, 0, srgb(196, 110, 58), bottom=True); solid(wb, 0, wb.L, f, f + 1.03, -.62, 0, "PROP"); [tube("STEEL", wb.p(u, f, -.25), wb.p(u, f + .96, -.25), .035, .035, 5, BLACK) for u in (.5, 2.4, 4.3)]; [pot(*wb.xz(u, -.42), f + 1.03, .09, .17, c_, .42, (k % 3, 2), n=2) for k, (u, c_) in enumerate(((.5, srgb(236, 200, 60)), (1.3, TERRA), (2.1, OFFWHITE), (2.9, TERRA), (3.7, srgb(236, 226, 206)), (4.4, TERRA)))]; [stool(*wb.xz(u, .42), f, .72, GALV, srgb(120, 66, 46)) for u in (.7, 1.6, 2.5, 3.4, 4.2)]
    S("CHEESEW", Wall(r.xz(r.L, 0), r.xz(r.L, D)).r(.5, 6.4, f + 1.0, f + 2.5, .02)); S("DOLLY", Wall(r.xz(0, D), r.xz(0, 0)).r(4.2, 5.2, f + 1.2, f + 2.45, .02))
    for u, e in ((8.5, 3.0), (8.5, 4.7), (1.1, 4.2)): x, z = r.xz(u, e); table(x, z, f, .36, srgb(206, 150, 96)); [chair(x, z + s * .62, f, 0 if s < 0 else math.pi, GALV, srgb(150, 110, 76)) for s in (-1, 1)]; tube("METAL", (x, f + .74, z), (x, f + .76, z), .2, .22, 8, CHROME, True)
    for u, e in ((2.0, 2.0), (4.2, 2.0), (6.4, 2.0), (6.2, 5.4), (8.3, 4.0)): x, z = r.xz(u, e); pendant(x, f + 2.35, z, f + 3.4, GALV, .17)
    part("SE28th_Site"); drape("FLAG", -1161.62, -1159.45, -1349.6, -1288.2, 1, 14, WALK, mul(WHITE, .93)); zs = np.linspace(-1349.6, -1288.2, 15)
    for a, b in zip(zs, zs[1:]): x = -1161.62; T("FLAG", [(x, dem(x, a) - .25, a), (x, dem(x, b) - .25, b), (x, walk(x, b), b), (x, walk(x, a), a)], mul(WHITE, .85), (-1, 0, 0))


# ------------------------------------------------------------------------------------------------ 3155: Laurelhurst Market, 1977
LF = Wall(RING_L[6], RING_L[7]); L_TOP, L_ROOF = F_L + 4.45, F_L + 4.05; L_DOOR = (6.30, 7.24)
DK = (-770.6, -753.2, -1388.2, -1372.5); TZ = (-1385.2, -1372.6)                                                                    # deck, and the tent over most of it


def build_market():
    lo = begin("LaurelhurstMarket3155", RING_L); f = F_L; w = LF; C = BURG; L = w.L; hd = f + 2.75; lo = min(lo, f - .2)
    W1, W2, W3 = (.55, 5.25, f + .55, hd), (5.35, 6.25, f + .55, hd), (7.30, 12.60, f + .55, hd); DR = (6.25, 7.30, f - .3, hd); w.skin("STUCCO", 0, L, lo, L_TOP - .1, [W1, W2, W3, DR], 0, C)
    for h, us in ((W1, (2.1, 3.7)), (W2, ()), (W3, (9.07, 10.84))): w.reveal("PAINT", h, .14, BLACK); frame(w, h, -.14, us, (f + 2.2,), CHAR, .08, both=True); w.b("PAINT", h[0] - .03, h[1] + .03, h[2] - .07, h[2], -.05, .05, CHAR)
    w.reveal("PAINT", DR, .14, BLACK, sill=False); frame(w, (DR[0], DR[1], f, hd), -.14, (), (f + 2.2,), CHAR, .06, door=(*L_DOOR, f + 2.16), both=True); leaf(w, L_DOOR[0] + .02, -.14, .9, f, srgb(150, 92, 58), hgt=2.12, wood=True); bar(w, [L_DOOR], f + 2.2, L_TOP); a, b = w.xz(DR[0], .1), w.xz(DR[1], -.4); flat("FLAG", a[0], b[0], b[1], a[1], f + .003); floor_mark(a[0], b[0], b[1], a[1], f)
    R = sides_of(RING_L); [plain(R[i], "STUCCO", lo, L_TOP, mul(C, .95), L_ROOF, CHAR, hh, ("SHOPB",), e0=e0, e1=e1) for i, hh, e0, e1 in ((7, [], 1, -1), (0, [], -1, 1), (1, [(3.0, 4.1, f + .05, f + 2.15)], 1, 1), (2, [(3.0, 4.6, f + 1.6, f + 2.5), (12.0, 13.6, f + 1.6, f + 2.5)], 1, 1), (3, [], 1, 1), (4, [], 1, -1), (5, [], -1, 1))]; cap(w, L_TOP, .28, CHAR, back=L_ROOF); w.b("PAINT", 0, L, L_TOP - .85, L_TOP - .78, 0, .03, mul(C, .6))
    roof(-770.5, -752.2, -1402.0, -1391.4, L_ROOF); roof(-767.5, -754.8, -1391.4, -1388.5, L_ROOF); skirt(RING_L, lo + .01); [vent(x, z, L_ROOF, sx, sz, h, srgb(200, 202, 204), h > .9) for x, z, sx, sz, h in ((-760.0, -1398.2, 2.3, 2.6, 1.2), (-754.2, -1397.6, .8, 1.0, .7), (-756.4, -1398.4, .7, .7, .8))]
    tube("METAL", (-763.5, L_ROOF + .6, -1398.0), (-761.2, L_ROOF + .6, -1399.4), .28, .28, 8, GALV, True, cap0=True); tube("METAL", (-763.5, L_ROOF, -1398.0), (-763.5, L_ROOF + .8, -1398.0), .30, .30, 8, GALV, True); [pipe(x, z, L_ROOF, .5, .1) for x, z in ((-769.6, -1400.9), (-757.2, -1399.9), (-755.9, -1397.3))]; box("PAINT", (-753.6, L_ROOF + .02, -1390.3), (2.4, .16, 1.0), srgb(90, 96, 104))
    [w.b("STEEL", u, u + .06, f + 2.92, f + 3.02, .03, 1.75, CHAR, bottom=True) for u in np.linspace(3.4, 12.4, 5)]; q = [w.p(3.4, f + 3.03, 1.75), w.p(12.46, f + 3.03, 1.75), w.p(12.46, f + 3.10, .05), w.p(3.4, f + 3.10, .05)]; glass(q, UP); w.b("STEEL", 3.4, 12.46, f + 2.94, f + 3.05, 1.72, 1.80, CHAR, bottom=True)          # glazed canopy
    part("LaurelhurstMarket_Deck"); x0, x1, z0, z1 = DK; flat("DECK", x0, x1, z0, z1, f - .002, CEDAR); floor_mark(x0, x1, z0, z1, f); S4 = box_ring(x0, x1, z0, z1)
    for k, q in enumerate(S4):                          # cedar skirt down to grade
        if k == 2: continue
        n = 6; us = np.linspace(0, q.L, n + 1)
        for a, b in zip(us, us[1:]): g0, g1 = (min(dem(*q.xz(u, .02)) - .15, f - .05) for u in (a, b)); T("IPE", [q.p(a, g0, .01), q.p(b, g1, .01), q.p(b, f - .03, .01), q.p(a, f - .03, .01)], CEDAR, q.n)
        mark("BOX", q.p(q.L / 2, f - .6, -.05), np.c_[q.u, UP, q.n], (q.L, 1.14, .1)); q.b("WOOD", 0, q.L, f - .05, f, 0, .04, CEDAR)
    ENT = (DK[1] - DK[0] - 2.9, DK[1] - DK[0] - 1.1); w1 = S4[0]                                                                      # way in from the sidewalk at the level east end
    for q, spans in ((w1, ((.1, ENT[0]),)), (S4[3], ((.3, 15.4),)), (S4[1], ((.3, 9.6),))):
        for a, b in spans:
            n = max(1, round((b - a) / 2.1)); us = np.linspace(a, b, n + 1); dd = -.16
            for u in us: q.b("WOOD", u - .05, u + .05, f, f + 1.06, dd - .05, dd + .05, CEDAR)
            q.b("WOOD", a, b, f + 1.02, f + 1.08, dd - .08, dd + .08, CEDAR, bottom=True); [q.b("WOOD", a, b, f + v, f + v + .08, dd - .025, dd + .025, CEDAR, bottom=True) for v in (.10, .88)]; [S("WIRE", q.r(c + .05, e - .05, f + .18, f + .88, dd)) for c, e in zip(us, us[1:])]; solid(q, a, b, f, f + 1.08, dd - .06, dd + .06)
    apron(w1, ENT[0], ENT[1], .95, -.05, f, col=mul(WHITE, .9))
    # the tent: grey hip fabric on white poles, valance, clear vinyl walls
    ty0, ty1 = TZ; ev = f + 2.62; A, B, C_, D_, P, Q = hips(x0 - .1, x1 + .1, ty0, ty1 + .1, ev, 2.35, (-764.6, -759.6), "CANVAS", TENT, srgb(120, 124, 134)); T4 = box_ring(x0 - .1, x1 + .1, ty0, ty1 + .1)
    for a, b in ((A, P), (B, Q), (C_, Q), (D_, P), (P, Q)): a, b = V(*a), V(*b); tube("PAINT", a + UP * .02, b + UP * .02, .035, .035, 4, srgb(66, 70, 80))
    for k, q in enumerate(T4):
        q.q("CANVAS", 0, q.L, ev - .28, ev + .01, .01, mul(TENT, .95)); q.q("CANVAS", 0, q.L, ev - .28, ev + .01, 0, mul(TENT, .7), back=True); n = (5, 4, 5, 4)[k]; us = np.linspace(0, q.L, n + 1)
        for i, (a, b) in enumerate(zip(us, us[1:])):
            opening = (k == 0 and i == n - 1) or k == 2
            if not opening: glass(q.r(a + .05, b - .05, f + .22, ev - .28, -.02), q.n); q.q("CANVAS", a, b, f - .12, f + .24, .0, srgb(226, 228, 230)); q.q("CANVAS", a, b, f - .12, f + .24, -.01, srgb(206, 208, 210), back=True)
            for u in ((a,) if i else (a + .05,)): q.b("PAINT", u - .05, u + .05, f, ev - .2, -.10, 0, OFFWHITE); (q.b("CANVAS", u - .17, u + .17, f + .1, ev - .28, .0, .012, srgb(222, 224, 226)) if not opening and i else None); mark("POLE", q.p(u, f, -.05), None, (.12, 2.6, .12))
    for c, o in ((A, (-.9, .55)), (B, (.9, .55))): x, z = c[0] + o[0], c[2] + o[1] * .3; y = walk(x, z); box("STUCCO", (x, y + .18, z), (.52, .42, .52), srgb(186, 184, 176)); tube("CANVAS", (x, y + .4, z), (c[0], ev, c[2]), .02, .02, 3, OFFWHITE); mark("PROP", (x, y + .2, z), None, (.52, .42, .52))
    strings([(x0 + .3, ev - .1, ty1 - .4), (-762, ev + .1, ty1 - .5), (x1 - .3, ev - .1, ty1 - .4)], sag=.12); strings([(x0 + .3, ev - .1, -1378.9), (-762, ev + .9, -1378.9), (x1 - .3, ev - .1, -1378.9)], sag=.15); strings([(x0 + .3, ev - .1, ty0 + .5), (-762, ev + .1, ty0 + .5), (x1 - .3, ev - .1, ty0 + .5)], sag=.12)
    for x, z in [(x, z) for z in (-1375.3, -1378.8, -1382.3) for x in (-768.3, -765.2, -762.1, -759.0)]:                            # cedar tables and benches
        box("WOOD", (x, f + .74, z), (1.75, .05, .76), CEDAR); [box("WOOD", (x, f + .44, z + s * .64), (1.75, .05, .28), CEDAR) for s in (-1, 1)]; [box("WOOD", (x + s * .62, f + .36, z), (.08, .72, 1.1), mul(CEDAR, .8), skip="bt") for s in (-1, 1)]; mark("PROP", (x, f + .38, z), None, (1.75, .77, 1.5))
    for x, z in ((-766.8, -1377.1), (-760.6, -1380.5)): tube("METAL", (x, f, z), (x, f + .55, z), .22, .18, 8, CHROME); tube("METAL", (x, f + .55, z), (x, f + 2.05, z), .035, .035, 5, CHROME); tube("METAL", (x, f + 2.05, z), (x, f + 2.15, z), .40, .12, 10, CHROME, True, cap0=True); mark("POLE", (x, f, z), None, (.4, 2.1, .4))
    x, z = -754.3, -1381.6; tube("WOOD", (x, f, z), (x, f + .85, z), .30, .30, 10, srgb(120, 84, 60), True); tube("PAINT", (x, f + .85, z), (x, f + 1.2, z), .20, .25, 9, srgb(40, 84, 160)); leaves(x, f + 1.1, z, .5, .9, (1, 2), 3); mark("PROP", (x, f + .6, z), None, (.6, 1.2, .6))
    part("LaurelhurstMarket_Signage"); x, z = -771.45, -1371.75; g = walk(x, z); v0, hh = g + 2.55, 2.35                                                        # burgundy six-sided pylon
    H6 = [(-.52, 0), (.52, 0), (.72, .62), (.60, 1.0), (-.60, 1.0), (-.72, .62)]; ax = unit(V(.42, 0, .91)); nx_ = V(ax[2], 0, -ax[0])
    for s in (-1, 1): P = [V(x, v0 + b * hh, z) + ax * a * s * -1 + nx_ * s * .13 for a, b in H6]; st = [(.5 + a / 1.44, b) for a, b in H6]; P, st = (P, st) if normal(P) @ (nx_ * s) > 0 else ([V(x, v0 + b * hh, z) + ax * a * s + nx_ * s * .13 for a, b in H6], st); SP("LMSIGN", P, st)
    for (a, b), (c, e) in zip(H6, H6[1:] + H6[:1]): p0, p1 = V(x, v0 + b * hh, z) + ax * a, V(x, v0 + e * hh, z) + ax * c; T("PAINT", [p0 - nx_ * .13, p0 + nx_ * .13, p1 + nx_ * .13, p1 - nx_ * .13], srgb(40, 26, 28), (p0 + p1) / 2 - V(x, v0 + hh / 2, z))
    tube("STEEL", (x, g - .2, z), (x, v0 + .02, z), .07, .07, 7, BLACK); mark("POLE", (x, g, z), None, (.2, 4.8, .2)); aframe(-758.2, -1371.0, "AFLM", 0.0); S("CHALK2", w.r(7.6, 8.5, f + .75, f + 1.65, -.2)); S("OPENR", w.r(5.5, 6.1, f + 1.5, f + 1.8, -.2)); w.b("PAINT", 4.4, 8.9, f + 3.25, f + 3.62, 0, .05, srgb(60, 28, 26)); S("CASEBACK", w.r(1.0, 4.9, f + .62, f + 1.5, -.24), mul(WHITE, .8))
    part("LaurelhurstMarket_Interior")                  # open joists and ducts, drum lamps, steel kitchen line, rust half-walls, butcher case
    r = room((-767.45, -1398.4), (-754.75, -1398.4), 10.1, f, f + 3.95, "FLOORC", srgb(196, 176, 150), srgb(140, 104, 84), srgb(96, 62, 42)); D = 10.0; inner(w, .25, L - .25, f, f + 3.95, [W1, (W2[0], W3[1], f - .01, hd)], RUST)
    S("LMKIT", r.r(.2, 8.0, f + .6, f + 3.6, .02)); S("LMWALL", r.r(8.2, 12.5, f + .9, f + 3.0, .02)); counter(r, .6, 7.8, 1.9, 2.6, f, 1.12, col=srgb(70, 96, 84), top=srgb(196, 200, 204)); [stool(*r.xz(u, 3.15), f, .74, BLACK, srgb(150, 76, 48)) for u in (1.2, 2.2, 3.2, 4.2, 5.2, 6.2, 7.2)]; r.b("METAL", .6, 7.8, f + 2.25, f + 2.85, .1, 1.3, srgb(196, 196, 190), bottom=True)
    q = Wall(r.xz(10.55, 6.9), r.xz(10.55, 2.0)) ; q.b("PAINT", 0, q.L, f, f + .42, -.95, 0, BURG); S("CASE", q.r(.02, q.L - .02, f + .42, f + 1.12, -.10)); glass(q.r(0, q.L, f + .42, f + 1.18, .0), q.n); q.b("METAL", 0, q.L, f + 1.18, f + 1.26, -.95, .03, CHROME, bottom=True); [T("METAL", [q.p(u, f + .42, -.6), q.p(u, f + .42, 0), q.p(u, f + 1.18, 0), q.p(u, f + 1.18, -.6)], CHROME, o) for u, o in ((0, -q.u), (q.L, q.u))]; q.q("METAL", 0, q.L, f + .42, f + 1.18, -.6, CHROME, back=True); solid(q, 0, q.L, f, f + 1.26, -.95, .03, "PROP"); S("CHALK", Wall(r.xz(r.L, 2.0), r.xz(r.L, 9.0)).r(.6, 4.2, f + 1.5, f + 3.5, .02))
    for a, b in (((8.6, 5.6), (8.6, 2.9)), ((.4, 8.4), (5.1, 8.4))): q = Wall(r.xz(*a), r.xz(*b)); q.b("PLASTER", 0, q.L, f, f + 1.05, -.07, .07, RUST); q.q("PLASTER", 0, q.L, f, f + 1.05, -.07, RUST, back=True); q.b("WOOD", -.03, q.L + .03, f + 1.05, f + 1.09, -.10, .10, srgb(150, 84, 50)); solid(q, 0, q.L, f, f + 1.08, -.08, .08)
    for u, e in ((1.4, 4.9), (1.4, 6.9), (3.7, 4.9), (3.7, 6.9), (6.0, 4.7)): x, z = r.xz(u, e); booth_table(x, z, f, .82, .82, srgb(196, 132, 80)); places(x, z, f + .745, .82, .82, 2); [slatchair(x + s * .66, z, f, -s * math.pi / 2, srgb(150, 66, 44)) for s in (-1, 1)]
    for e in np.arange(.8, 10, .78): a, b = r.p(0, f + 3.72, e), r.p(r.L, f + 3.72, e); box("WOOD", (a + b) / 2, (r.L, .24, .06), srgb(176, 112, 66), skip="twe")
    for e in (4.0, 7.8): tube("METAL", r.p(.2, f + 3.3, e), r.p(r.L - .2, f + 3.3, e), .20, .20, 9, GALV, True, cap0=True)
    for u, e in ((1.4, 5.9), (3.7, 5.9), (6.2, 6.2), (8.9, 7.9), (3.0, 3.1), (6.0, 3.1)): x, z = r.xz(u, e); tube("STEEL", (x, f + 2.78, z), (x, f + 3.7, z), .01, .01, 3, BLACK); tube("PAINT", (x, f + 2.40, z), (x, f + 2.78, z), .30, .30, 12, sw="brass"); E("warm", [(x + .29 * math.cos(a), f + 2.41, z + .29 * math.sin(a)) for a in np.arange(8) * math.pi / 4], -UP)
    part("LaurelhurstMarket_Deck"); kerb_walk(-772.4, -745.0, -1372.3, -1368.3, -1368.3, 8)
    for x, r_, h in ((-764.9, .55, .85), (-763.2, .70, 1.05), (-761.1, .42, .7), (-756.6, .62, .85)): leaves(x, walk(x, -1371.9) - .04, -1371.9, r_, h, (1, 0), 4, x)
    x, z = -759.6, -1371.75; y = walk(x, z); tube("STUCCO", (x, y, z), (x, y + .62, z), .36, .42, 12, srgb(186, 184, 176), True); mark("PROP", (x, y + .3, z), None, (.8, .62, .8)); drape("ASPHALT", DK[1] + .1, -745.0, -1388.0, -1372.3, 2, 4, .04)


def build_se28th():
    build_kens(); build_sunrose(); build_market()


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
            if not p.exists(): continue
            b = s.b = p.read_bytes(); o = 0
            if b[:4] == b"ttcf": n = struct.unpack(">I", b[8:12])[0]; o = struct.unpack(f">{n}I", b[12:12 + 4 * n])[min(idx, n - 1)]
            s.t = {b[o + 12 + 16 * i:o + 16 + 16 * i].decode("latin1"): struct.unpack(">I", b[o + 20 + 16 * i:o + 24 + 16 * i])[0] for i in range(struct.unpack(">H", b[o + 4:o + 6])[0])}
            if "glyf" in s.t: break                     # only TrueType outlines are read here
        else: raise FileNotFoundError(f"none of the fonts {names} is installed with TrueType outlines")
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
         "narrow": ["Arial Narrow Bold.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"], "script": ["Brush Script.ttf", "Georgia Bold Italic.ttf", "DejaVuSerif-Bold.ttf", "georgiaz.ttf"], "round": ["Arial Rounded Bold.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"], "type": ["AmericanTypewriter.ttc", "Georgia Bold.ttf", "DejaVuSerif-Bold.ttf", "georgiab.ttf"], "slab": ["Rockwell.ttc", "Georgia Bold.ttf", "DejaVuSerif-Bold.ttf", "georgiab.ttf"], "copper": ["Copperplate.ttc", "Georgia Bold.ttf", "DejaVuSerif-Bold.ttf", "georgiab.ttf"],
         "chancery": ["Apple Chancery.ttf", "Georgia Bold Italic.ttf", "DejaVuSerif-Bold.ttf", "georgiaz.ttf"], "snell": ["SnellRoundhand.ttc", "Brush Script.ttf", "DejaVuSerif-Bold.ttf", "georgiaz.ttf"], "cond": ["DIN Condensed Bold.ttf", "Arial Narrow Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"], "chalk": ["Chalkduster.ttf", "Comic Sans MS Bold.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "comicbd.ttf"]}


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


def ring_line(s, x, y, rx, ry, w, col, em=0.0, h=None):
    yy, xx = np.mgrid[0:s.ht, 0:s.w] + .5; d = np.abs(np.hypot((xx - x) / rx, (yy - y) / ry) - 1) * min(rx, ry); s.paint(np.clip(w / 2 + .5 - d, 0, 1), col, em, h)


def leaf_shape(s, x, y, L, wd, a, col):
    """One pointed leaf with a pale midrib, painted opaque into the cutout (height doubles as alpha)."""
    R = int(L) + 2; x0, y0 = int(x) - R, int(y) - R; k = (slice(max(0, y0), max(0, min(s.ht, y0 + 2 * R))), slice(max(0, x0), max(0, min(s.w, x0 + 2 * R))))
    if k[0].start >= k[0].stop or k[1].start >= k[1].stop: return
    yy, xx = np.mgrid[k[0].start:k[0].stop, k[1].start:k[1].stop] + .5; c, n = math.cos(a), math.sin(a); u, v = ((xx - x) * c + (yy - y) * n) / L, (-(xx - x) * n + (yy - y) * c) / wd; lim = np.sqrt(np.clip(1 - u * u, 0, 1)) * (1 - .35 * u); m = np.clip((lim - np.abs(v)) * wd + .5, 0, 1) * (np.abs(u) < 1)
    shade = (.82 + .22 * (v > 0) + .25 * np.clip(1 - np.abs(v) * 5, 0, 1))[..., None]; s.A[k] = s.A[k] * (1 - m[..., None]) + np.clip(np.array(col) / 255 * shade, 0, 1) * m[..., None]; s.H[k] = np.maximum(s.H[k], m)


def frame_rect(s, x, y, w, h, t, col, em=0.0):
    for q in ((x, y, w, t), (x, y + h - t, w, t), (x, y, t, h), (x + w - t, y, t, h)): s.rect(*q, col, em)



BOT = ((60, 90, 50), (120, 60, 30), (226, 190, 120), (150, 30, 30), (210, 220, 214), (60, 40, 30), (196, 130, 40), (54, 22, 34), (46, 66, 40))


def bottles(s, g, x0, x1, b, h0, h1, em=.5, pal=BOT):
    """A shelf of bottles standing on y = b."""
    x = x0
    while x < x1 - 14: w, h, c = int(g.integers(11, 17)), int(g.integers(h0, h1)), pal[int(g.integers(len(pal)))]; s.rect(x, b - h * .68, w, h * .68, c, em, .8); s.rect(x + w * .34, b - h, w * .32, h * .36, c, em, .7); s.rect(x + 1, b - h * .46, w - 2, h * .24, (244, 236, 214), em + .05); s.rect(x + 2, b - h * .66, 2, h * .6, np.clip(np.array(c) * 1.8 + 40, 0, 255), em + .1); x += w + int(g.integers(2, 7))

def ramp(t, *cols):
    """Blend through sRGB byte colours with t in 0..1."""
    C = np.array(cols, float) / 255; t = np.clip(t, 0, 1) * (len(C) - 1); i = np.minimum(t.astype(int), len(C) - 2); f = (t - i)[..., None]; return C[i] * (1 - f) + C[i + 1] * f


def tex_brick():
    """Painted common brick, 48 courses of 15: near-white, so mauve, dark green or red paint is carried by the vertex colour."""
    g = np.random.default_rng(1947); R, C = 48, 15; y, x = np.mgrid[0:N, 0:N] + .5; r = (y / N * R).astype(int); xs = (x / N * C + (r % 2) * .5 + .03 * (r % 5)) % C; c = xs.astype(int); fx, fy = xs - c, y / N * R - r; fine, mid = noise(N, N, 3.2, 3.2, .3, 30, seed=1), noise(N, N, 3.2, 3.2, 1.2, .3, seed=2)
    e = np.minimum(np.minimum(fx, 1 - fx) * N / C, np.minimum(fy, 1 - fy) * N / R) - 2.6 - 1.6 * (mid - .5); j = np.clip(1 - e / 2, 0, 1); t = g.random((R, C))[r, c]
    a = (.78 + .15 * t + .12 * (mid - .5) + .14 * (fine - .5)) * (1 - .34 * j); a = a[..., None] * (np.array([1, .99, .97]) + .05 * (t[..., None] - .5) * np.array([1, 0, -1])); h = np.clip(e / 5, 0, 1) * (.72 + .22 * t) + .16 * fine; return a, h, .66 + .16 * j + .10 * (fine - .5), np.zeros((N, N))



CRM_ = (244, 232, 204)


def facade_band(k, h, hm, wm):
    """albedo, height, roughness, metal for one band of the facade sheet. Everything is pale: the vertex colour is the paint."""
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 100 + 17 * s + len(k) * 7 + ord(k[0])); fine, mid = n(.3, 20, s=1), n(1.2, .4, s=2); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N)); tri = lambda a, t=(1, 1, 1): a[..., None] * np.array(t, float); g = np.random.default_rng(len(k) + ord(k[0]))
    if k == "STUCCO": a = one * (.94 + .06 * (mid - .3) + .10 * (fine - .5)) * (1 - .06 * np.clip((n(1.4, .2, 3, 5) - .55) * 4, 0, 1)); return tri(a), .6 * fine + .3 * mid, .90 * one, 0
    if k == "BLOCK":                                    # 20 x 40 cm concrete block, thick paint, raked bed joints stronger than the head joints
        ch = h // 8; rw = y // ch; xs = (x + (rw % 2) * 32) % 64; c = ((x + (rw % 2) * 32) % N) // 64; bj, hj = np.clip(2.4 - np.minimum(y % ch, ch - 1 - y % ch), 0, 1), np.clip(1.6 - np.minimum(xs, 63 - xs), 0, 1); t = g.random((8, 33))[rw % 8, c]
        j = np.maximum(bj, .55 * hj); return tri((.90 + .08 * (t - .5) + .14 * (mid - .5) + .10 * (fine - .5)) * (1 - .46 * j)), 1.1 * (1 - j) + .25 * fine, .70 * one, 0
    if k in ("LAP", "IPE"):                             # shiplap with a shadow line; ipe with open gaps, grain and screw heads
        nb = 16 if k == "LAP" else 18; p = y / h * nb; r = p.astype(int); f = p - r; gr = noise(h, N, hm * 9, wm, 1.0, .5, seed=61 + nb); cut = ((x + r * 617) % N) // 512; t = g.random((nb, 4))[r % nb, cut]; gap = np.clip(1.5 - np.minimum(f, 1 - f) * h / nb, 0, 1)
        a = (.80 + .16 * (t - .5) + (.16 if k == "LAP" else .46) * (gr - .5) + .08 * (fine - .5)) * (1 - (.52 if k == "LAP" else .72) * gap) * np.where((x + r * 617) % 512 < 2, .6, 1)
        if k == "IPE": sc = ((x % 96 - 48) ** 2 + ((np.minimum(f, 1 - f) * h / nb) - 5) ** 2) < 2.2; a = np.where(sc, a * .45, a); return tri(a, (1, .96, .92)), .8 * (1 - gap) + .35 * gr, .58 * one, 0
        return tri(a), (1.0 - gap) + .25 * gr, .60 * one, 0
    if k == "CORR": p = (x % 16) / 16; a = .70 + .30 * np.abs(p - .5) * 2; return tri(a * (.95 + .1 * (mid - .5))), np.abs(p - .5) * 2, .5 * one, .1
    if k == "CONC": p = y / h * 6; r = p.astype(int); e = np.minimum(p - r, 1 - p + r) * h / 6; t = g.random((6, 8))[r % 6, ((x + r * 300) % N) // 256]; pit = n(0, 6, 15, 3) > .97; a = (.92 + .05 * (t - .5) + .09 * (mid - .5) + .08 * (fine - .5)) * np.where(e < 1, .84, 1) * np.where(pit, .8, 1); return tri(a), .5 * t + .2 * fine - .5 * (e < 1) - .5 * pit, .86 * one, 0
    if k == "CANVAS": return tri(.94 + .08 * (mid - .5) + .06 * (fine - .5) - .12 * (x % 128 < 2)), .3 * fine + .4 * mid, .85 * one, 0
    if k == "WOOD": gr = noise(h, N, hm * 9, wm * .7, 1.0, .5, seed=61); pl = y % 32 < 1.5; a = (.74 + .50 * (gr - .1)) * np.where(pl, .6, 1); return tri(a, (1, .98, .95)), gr * .5 - pl, .55 * one, 0
    if k == "METAL": return tri(one * (.90 + .12 * mid)), .5 * one, .36 + .18 * mid, .55
    if k == "STEEL": return tri(one * (.90 + .14 * (mid - .3))), .5 + .1 * fine, .46 + .16 * mid, .35
    return tri(.92 + .08 * mid + .04 * (fine - .5)), .5 + .1 * fine, .48 + .12 * mid, 0                # PAINT


def ground_band(k, h, hm, wm):
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 300 + 13 * s + ord(k[0]) + len(k)); fine, mid = n(.25, 30, s=1), n(1.3, .3, s=2); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N)); g = np.random.default_rng(8); tri = lambda a, t=(1, 1, 1): a[..., None] * np.array(t, float)
    if k == "MEMB": d = np.clip((n(1.3, .15, 4, 3) - .55) * 3, 0, 1); lap = np.clip(1 - np.abs(x % 256 - 128) / 2.5, 0, 1); a = .86 - .09 * d * (.6 + .6 * fine) - .10 * lap + .05 * (fine - .5); return tri(a, (.99, 1, .99)), .2 * fine + .5 * lap - .2 * d, .62 + .25 * d, 0
    if k == "PAVER":                                    # herringbone-toned brick pavers
        cw, ch = N / 64, h / 16; r = (y // ch).astype(int); xs = (x + (r % 2) * cw / 2) % N; u, v = xs % cw, y % ch; j = np.clip(2.0 - np.minimum(np.minimum(u, cw - u), np.minimum(v, ch - v)), 0, 1); t = g.random((16, 65))[r % 16, (xs // cw).astype(int)]; a = (.56 + .18 * t + .12 * (mid - .5) + .12 * (fine - .5)) * (1 - .45 * j); return tri(a, (1, .96, .92)), .8 * (1 - j) + .2 * fine, .9 * one, 0
    if k == "FLAG": q = np.maximum(np.clip(1 - (np.minimum(x % 192.0, 192 - x % 192.0) - 1.5) / 2, 0, 1) * (x < 2040), np.clip(1 - (np.minimum(y % (h / 2), h / 2 - y % (h / 2)) - 1.5) / 1.5, 0, 1)); a = np.where(n(0, 6, 13, 3) > .96, .84, 1) * (.64 + .10 * (mid - .5) + .14 * (fine - .5)) * (1 - .42 * q); return tri(a, (1, .985, .95)), .4 * fine + .3 * mid - .9 * q, .90 - .06 * mid, 0
    if k == "ASPHALT": cr = np.abs(n(1.1, .2, 6, 5) - .5) < .006; a = (.27 + .16 * (fine - .5) + .10 * (mid - .5)) * np.where(cr, .55, 1); return tri(a, (1, .99, .98)), .6 * fine - .5 * cr, .94 * one, 0
    if k == "DECK": p = y / h * 12; r = p.astype(int); f = np.minimum(p - r, 1 - p + r) * h / 12; gr = noise(h, N, hm * 9, wm, 1.0, .5, seed=77); t = g.random((12, 5))[r % 12, ((x + r * 433) % N) // 410]; a = (.80 + .20 * (t - .5) + .44 * (gr - .5)) * np.where(f < 1.3, .35, 1) * np.where((x + r * 433) % 410 < 2, .6, 1); return tri(a, (1, .97, .93)), .9 * (f >= 1.3) + .3 * gr, .7 * one, 0
    if k == "TURF": return ramp(.15 + .9 * (fine - .1) + .3 * (mid - .5), (34, 70, 28), (62, 112, 44), (110, 156, 70)), fine, .95 * one, 0
    return ramp(.2 + .8 * (fine - .1), (48, 36, 28), (78, 60, 46), (116, 94, 74)), fine, .96 * one, 0       # SOIL


# ------------------------------------------------------------------------------------------------ interior sheet: tiling bands, then rooms and back walls
def soft(g, a, b):
    """A muted colour between two levels."""
    return np.clip(g.uniform(a, b) + g.normal(0, .15 * (b - a), 3) + np.array((10, 0, -12)), 0, 255)


def rows_of(s, g, x0, x1, y, n, col=(230, 228, 218), em=.5, step=9, hi=4):
    """Unreadable lines of small print."""
    for i in range(n): s.rect(x0, y + step * i, (x1 - x0) * g.uniform(.5, 1), hi, col, em)


def people(s, g, x0, x1, base, k, em=.2):
    """Guests and cooks seen from behind: shoulders, neck, hair."""
    for x in np.linspace(x0, x1, k): x += g.uniform(-9, 9); c = soft(g, 50, 190); s.paint(s.rrect(x - 24, base - 30, 48, 74, 17), c, em); s.rect(x - 5, base - 40, 10, 12, (176, 126, 96), em); s.ball(x, base - 50, 11, 14, ((60, 42, 32), (150, 110, 70), (36, 32, 32))[int(g.integers(3))], em, .05, .75)


def plants(s, g, x, y, r, k=26, em=.4, col=(70, 126, 60)):
    for _ in range(k): s.ball(x + g.normal(0, r * .5), y - abs(g.normal(0, r * .7)), r * .30, r * .16, np.array(col) * g.uniform(.7, 1.4), em, .05, .6)


def tex_interior():
    s = Sheet(IREG); met = np.zeros((N, N)); g = np.random.default_rng(1991); bands, rows = SHEETS["BR_Interior"]
    for k, (h, hm, wm, _) in bands.items():
        y0, y1 = rows[k]; fine, mid = noise(h, N, hm, wm, .3, 12, seed=21), noise(h, N, hm, wm, 1.3, .3, seed=22); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N)); em = .22
        if k == "FLOORW": pl = (y // 16).astype(int); gr = noise(h, N, hm * 9, wm, 1.0, .4, seed=23); t = g.random((8, 8))[pl % 8, ((x + pl * 611) // 256) % 8]; a = np.array([.74, .64, .54]) * (.72 + .30 * t + .34 * (gr - .5))[..., None]; a[(y % 16 < 1) | ((x + pl * 611) % 256 < 2)] *= .55; h_, r_, em = gr, .42, .12
        elif k == "FLOORC": a = (np.array([.60, .58, .55]) * (.86 + .34 * (mid - .5) + .14 * (fine - .5))[..., None]); h_, r_, em = .2 * fine, .32, .14
        elif k == "PLASTER": a = (one * (.90 + .06 * mid))[..., None] * np.array([1, .985, .96]); h_, r_, em = .2 * fine, .9, .16
        elif k == "WALNUT": gr = noise(h, N, hm * .5, wm * 9, 1.1, .4, seed=25); pn = x % 128; fr = (pn < 12) | (y < 10) | (y > h - 12); a = np.array([.86, .80, .74]) * (.62 + .62 * gr)[..., None]; a[fr] *= 1.12; a[(np.abs(pn - 12) < 1.5) | (np.abs(y - 10) < 1)] *= .5; h_, r_ = .3 * gr + .5 * fr, .40
        else: cw, ch = 32, 16; rw = y // ch; xs = (x + (rw % 2) * 16) % cw; j = np.minimum(np.minimum(xs, cw - xs), np.minimum(y % ch, ch - y % ch)) < 1.2; a = (one * (.93 + .06 * (mid - .5)))[..., None] * np.array([1, 1, .98]); a[j] = (.66, .65, .62); h_, r_, em = (~j) * .8, .18, .30
        s.a[y0:y1], s.e[y0:y1], s.h[y0:y1], s.r[y0:y1] = np.clip(a, .004, 1), np.clip(a, 0, 1) * em * (1.12, .94, .74), h_, r_      # lamplight: glTF emission ignores the vertex colour, so it stays low and only slightly warm
    wood = lambda e, sd, k=.5: (s.A.__imul__((1 - k * .5 + k * noise(s.ht, s.w, 9, 3, 1.1, .4, seed=sd))[..., None]), s.M.__setitem__(slice(None), s.A * e))
    glow = lambda x, y, r, k=.6, c=(255, 226, 166): (lambda m: s.paint(np.exp(-((m[1] - x) / r) ** 2 - ((m[0] - y) / r) ** 2) * k, c, 1.0))(np.mgrid[0:s.ht, 0:s.w] + .5)
    (pictures_burnside if SITE_KEY == "burnside24" else pictures_28th)(s, g, wood, glow)
    return np.clip(s.a, .004, 1), normal_from(s.h, 1.4), np.dstack([np.ones((N, N)), s.r, met]), np.clip(s.e, 0, 1)


def small_shop(s, g, name, wall, em, floor=(96, 84, 74)):
    s.use(name, wall, em); W, H = s.w, s.ht; s.rect(0, H * .8, W, H * .2, floor, em * .5); [s.rect(40 + 160 * i, 6, 100, 7, W_, 1.0) for i in range(3)]


def pictures_burnside(s, g, wood, glow):
    # Heart: white wall, bags on fir shelves, black menu board, machine and grinders in front
    s.use("HEARTB", (236, 232, 222), .20); W, H = s.w, s.ht; [glow(x, 40, 150, .35) for x in (200, 520, 860)]
    for b in (96, 168): s.rect(30, b, 330, 7, (196, 140, 88), .5); [(s.paint(s.rrect(38 + 32 * i, b - 46, 26, 46, 4), ((40, 42, 46), (236, 232, 222), (196, 150, 110), (150, 196, 176))[int(g.integers(4))], .45), s.rect(43 + 32 * i, b - 30, 16, 12, (250, 246, 236), .6)) for i in range(10)]
    for i in range(3): x = 400 + 130 * i; s.rect(x, 26, 120, 130, (34, 35, 38), .1); s.paint(s.text("type", ("coffee", "espresso", "to eat")[i], x + 14, 32, 92, 20), W_, .8); rows_of(s, g, x + 14, x + 104, 62, 8, step=11)
    for b in (110, 180): s.rect(820, b, 180, 7, (196, 140, 88), .5); [s.ball(834 + 22 * i, b - 11, 9, 11, ((250, 248, 244), (60, 62, 66), (150, 206, 180))[i % 3], .5, .2, .6) for i in range(8)]
    s.rect(0, 232, W, 88, (70, 62, 58), .2); s.rect(0, 226, W, 9, (196, 140, 88), .45); s.rect(420, 186, 150, 42, (206, 210, 214), .5); s.rect(430, 178, 130, 9, (150, 96, 60), .4); people(s, g, 300, 760, 196, 3, .24)
    s.use("CHARTS", (236, 232, 222), .18)               # framed prints
    for i, c in enumerate(((214, 92, 60), (70, 110, 126), (236, 196, 96), (60, 62, 66), (150, 196, 176))): x = 50 + 196 * i; s.rect(x, 18, 116, 124, (36, 34, 34), .1); s.rect(x + 6, 24, 104, 112, (248, 244, 234), .55); s.ball(x + 58, 70, 30, 30, c, .5, 0, .95); rows_of(s, g, x + 26, x + 92, 112, 2, (90, 86, 80), .2)
    s.use("TUSKART", (244, 242, 236), .18)              # paintings at Tusk: torn blues, yellow rays, black chevrons, the ultramarine lozenge
    for x, w in ((60, 150), (330, 100), (560, 90), (770, 200)): s.rect(x - 3, 20, w + 6, 122, (210, 206, 198), .4)
    s.rect(60, 24, 150, 114, (40, 74, 110), .45); [s.paint(fill((s.ht, s.w), [[(60 + q * 26, 138), (90 + q * 26, 138), (130 + q * 16, 30), (110 + q * 16, 24)]]), c, .5) for q, c in enumerate(((214, 90, 60), (236, 210, 170), (90, 150, 170), (230, 170, 90)))]
    s.rect(330, 24, 100, 114, (246, 226, 90), .55); [s.line(330 + 10 * i, 138, 380 + 5 * i, 26, 2, (250, 250, 236), .6) for i in range(10)]; s.rect(560, 24, 90, 114, (236, 236, 232), .5); [[s.line(562 + 22 * i, 40 + 16 * j, 573 + 22 * i, 30 + 16 * j, 4, INK), s.line(573 + 22 * i, 30 + 16 * j, 584 + 22 * i, 40 + 16 * j, 4, INK)] for i in range(4) for j in range(6)]
    s.rect(770, 24, 200, 114, (34, 30, 32), .15); s.paint(fill((s.ht, s.w), [[(870, 30), (900, 66), (960, 76), (910, 96), (880, 134), (846, 98), (790, 80), (840, 62)]]), (48, 66, 214), .6)
    s.use("MATBAR", (128, 82, 46), .30); W, H = s.w, s.ht; wood(.30, 91, .9); [s.rect(x, 0, 3, H, (60, 36, 22), .1) for x in range(0, W, 46)]; [glow(x, 30, 120, .75, (255, 190, 96)) for x in (130, 360, 660, 900)]     # barn boards, iron scrolls, arches, tequila
    for cx in (170, 512, 854): ring_line(s, cx, 300, 166, 262, 9, (206, 150, 80), .35); [[ring_line(s, cx + d * (120 + 18 * (i % 2)), 30 + 24 * i, 13, 12, 3, (26, 22, 22), 0) for i in range(3)] for d in (-1, 1)]
    for i in range(60): x, y = g.uniform(0, W), g.uniform(4, 60); ring_line(s, x, y, 12, 9, 3, (30, 24, 22), .02)
    for x in (340, 684): s.rect(x - 9, 60, 18, 324, (36, 32, 32), .05); [s.ball(x + 9 * math.sin(i * .9), 70 + 22 * i, 12, 12, (74, 68, 64), .08, .2, .5) for i in range(14)]; s.rect(x - 18, 160, 36, 20, (255, 226, 170), 1.0)
    for x0, x1 in ((20, 320), (700, 1004)): [(s.rect(x0, b, x1 - x0, 8, (190, 122, 62), .55), bottles(s, g, x0 + 4, x1 - 4, b, 44, 62, .62)) for b in (206, 290)]
    s.rect(364, 300, 300, 8, (190, 122, 62), .55); bottles(s, g, 368, 660, 300, 40, 54, .62); s.rect(40, 62, 150, 84, (12, 14, 18), .1); s.rect(46, 68, 138, 72, (70, 130, 170), .85); s.rect(0, 330, W, 54, (70, 32, 24), .2); people(s, g, 420, 560, 330, 2, .2)
    s.use("TUSKBAR", (246, 244, 238), .24); W, H = s.w, s.ht; n1, n2 = noise(H, W, 3, 8, 1.1, .3, seed=95), noise(H, W, 3, 8, 1.2, .4, seed=96)      # white wall, the swimmer in grey water, bottles, pass to the kitchen
    m = np.zeros((H, W)); m[16:196, 250:520] = 1; s.paint(m, (104, 108, 118), .42); s.paint(m * np.clip(1 - np.abs(n1 - .5) * 30, 0, 1) * .7, (226, 230, 236), .55); s.paint(m * np.clip(1 - np.abs(n2 - .5) * 40, 0, 1) * .5, (190, 196, 206), .5); s.ball(386, 66, 9, 11, (60, 58, 62), .2, 0, .8); s.ball(386, 100, 12, 28, (70, 68, 72), .2, 0, .8); [s.line(386, 84, 386 + d * 34, 58, 6, (72, 70, 74), .2) for d in (-1, 1)]; [s.line(386 + d * 5, 124, 386 + d * 10, 168, 7, (70, 68, 72), .2) for d in (-1, 1)]
    s.rect(200, 262, 380, 8, (226, 206, 176), .6); bottles(s, g, 206, 576, 262, 38, 54, .55); s.rect(640, 120, 220, 160, (120, 104, 88), .5); glow(750, 150, 90, .5); s.rect(640, 76, 220, 46, (250, 248, 244), .6); people(s, g, 700, 800, 262, 2, .34); [s.rect(880, 40 + 15 * i, 144, 8, (252, 250, 244), .65) for i in range(16)]
    for x, h in ((96, 120), (610, 90)): s.rect(x - 7, 300 - h, 14, h, (70, 130, 76), .4); s.rect(x - 16, 300, 32, 26, (206, 120, 84), .45)
    plants(s, g, 930, 320, 44, 40, .5, (214, 190, 70)); plants(s, g, 940, 316, 40, 22, .45, (190, 80, 84)); s.rect(0, 326, W, 10, (232, 230, 228), .6); s.rect(0, 336, W, 48, (238, 226, 204), .5)
    s.use("DOORK", (220, 168, 92), .24); W, H = s.w, s.ht; [glow(x, 50, 130, .5) for x in (160, 512, 860)]      # Screen Door kitchen: pass, hood, specials boards, mason jars
    s.rect(300, 74, 420, 150, (96, 78, 66), .34); s.rect(290, 58, 440, 24, (206, 206, 200), .55); glow(510, 110, 130, .6); [s.ball(330 + 44 * i, 214, 18, 9, ((206, 136, 60), (250, 246, 236), (176, 96, 50))[i % 3], .6, .1, .6) for i in range(9)]; people(s, g, 370, 660, 180, 3, .28)
    for x in (40, 160): s.rect(x, 40, 104, 120, (30, 32, 32), .1); frame_rect(s, x, 40, 104, 120, 6, (120, 70, 44), .3); s.paint(s.text("chalk", ("PRALINE", "GRITS")[x > 100], x + 16, 52, 72, 16), (250, 206, 130), .9); rows_of(s, g, x + 14, x + 90, 78, 7, step=10)
    for b in (110, 180): s.rect(760, b, 240, 7, (130, 76, 48), .4); [(s.rect(768 + 25 * i, b - 34, 19, 34, ((206, 226, 226), (226, 150, 60), (190, 60, 50), (150, 190, 90))[int(g.integers(4))], .5), s.rect(768 + 25 * i, b - 39, 19, 6, (190, 190, 186), .5)) for i in range(9)]
    s.rect(0, 236, W, 84, (140, 84, 54), .28); s.rect(0, 230, W, 8, (196, 130, 80), .45)
    s.use("DOORW", (226, 178, 102), .20); [glow(x, 60, 80, .4) for x in (130, 400, 670, 940)]     # folk art, mirrors and old window sashes
    for i in range(7): x = 24 + 144 * i; w = 104 if i % 2 else 84; s.rect(x, 24, w, 112, ((120, 70, 44), (62, 88, 100), (238, 230, 210))[i % 3], .3); s.rect(x + 8, 32, w - 16, 96, ((206, 214, 210), (236, 206, 120), (196, 90, 66))[i % 3], .5); [s.ball(x + w / 2 + g.normal(0, 16), 84 + g.normal(0, 18), 12, 12, soft(g, 50, 230), .5, .05, .8) for _ in range(5)]
    s.use("MATWALL", (150, 58, 46), .28); wood(.28, 92, .3)                                     # mirrors in iron frames, posters, sconces
    for i in range(5): x = 40 + 200 * i; s.rect(x, 12, 110, 136, (34, 28, 26), .08); s.rect(x + 10, 22, 90, 116, ((150, 130, 110), (226, 190, 110))[i % 2], .36); s.ball(x + 55, 80, 26, 34, ((196, 176, 150), (190, 50, 40))[i % 2], .4, .05, .8); glow(x + 155, 60, 40, .9, (255, 180, 90)); s.rect(x + 148, 60, 14, 26, (255, 214, 140), 1.0)
    small_shop(s, g, "ATE", (226, 214, 196), .46); [s.rect(x, 66, 150, 90, (34, 34, 36), .1) for x in (30, 200)]; [rows_of(s, g, x + 12, x + 140, 78, 7, step=10) for x in (30, 200)]; s.rect(0, 176, 512, 34, (196, 140, 90), .4); s.ball(430, 110, 46, 34, (226, 92, 140), .6, .1, .8); s.paint(s.text("hum", "oh", 410, 98, 40, 24), W_, .9); people(s, g, 80, 420, 190, 5, .3)
    small_shop(s, g, "EYE", (238, 236, 230), .56)
    for r in range(4): s.rect(30, 74 + 32 * r, 452, 4, (206, 190, 166), .6); [(ring_line(s, 50 + 44 * i, 62 + 32 * r, 8, 6, 3, soft(g, 20, 120), .1), ring_line(s, 70 + 44 * i, 62 + 32 * r, 8, 6, 3, soft(g, 20, 120), .1)) for i in range(10)]
    small_shop(s, g, "PET", (196, 216, 220), .50); s.rect(0, 150, 220, 60, (238, 236, 230), .5); [s.rect(260 + 60 * i, 150, 46, 50, (70, 110, 126), .3) for i in range(4)]; [(s.rect(240 + 84 * i, 50, 66, 66, (250, 248, 240), .6), s.ball(273 + 84 * i, 86, 18, 20, ((150, 100, 60), (60, 56, 54), (226, 190, 140))[i], .5, .05, .8)) for i in range(3)]; people(s, g, 60, 150, 148, 2, .3)
    small_shop(s, g, "CORNER", (206, 196, 180), .36); [s.rect(20 + 120 * i, 60, 104, 130, (120, 84, 56), .25) for i in range(4)]; [s.rect(26 + 120 * i, 70 + 30 * j, 92, 22, soft(g, 60, 220), .32) for i in range(4) for j in range(4)]
    small_shop(s, g, "SHOPA", (226, 218, 204), .44); [s.rect(20, 70 + 44 * r, 472, 5, (150, 104, 70), .4) for r in range(3)]; [s.rect(28 + 24 * i, 70 + 44 * r - int(g.integers(16, 34)), 17, 34, soft(g, 60, 230), .42) for i in range(19) for r in range(3)]; s.rect(0, 190, 512, 20, (120, 84, 60), .3)
    small_shop(s, g, "SHOPB", (216, 222, 220), .46); [s.rect(60 + 150 * i, 50, 96, 96, (250, 246, 236), .6) for i in range(3)]; [s.ball(108 + 150 * i, 98, 30, 30, soft(g, 70, 210), .5, .05, .9) for i in range(3)]; s.rect(40, 168, 430, 42, (150, 110, 80), .32); plants(s, g, 480, 200, 40)
    small_shop(s, g, "PIXIN", (58, 30, 40), .40, (40, 30, 34))                                  # photo machines and their curtains, lit strips of prints
    for i in range(3): x = 20 + 168 * i; s.rect(x, 46, 146, 164, ((206, 44, 54), (236, 190, 70), (70, 150, 170))[i], .45); s.rect(x + 12, 64, 60, 130, (34, 28, 34), .1); [s.rect(x + 14 + 9 * k, 64, 5, 100, (150, 30, 40), .35) for k in range(6)]; s.rect(x + 84, 60, 50, 84, (255, 246, 226), 1.0); [s.rect(x + 90, 66 + 19 * k, 38, 16, (90, 84, 80), .3) for k in range(4)]; s.rect(x, 46, 146, 12, (255, 240, 200), .95)
    homes(s, g, glow, (("HOUSE0", (240, 206, 150), .8), ("HOUSE1", (196, 176, 150), .40)))


def homes(s, g, glow, L):
    """Rooms behind domestic windows: lamp, sofa, print, curtains."""
    for i, (nm, wall, lamp) in enumerate(L):
        s.use(nm, wall, .60 * lamp + .04); lx = 60 + 130 * (i % 2); glow(lx, 92, 66, .7 * lamp); s.rect(0, 206, 256, 50, (116, 80, 54), .3 * lamp); s.rect(lx - 3, 110, 6, 96, (60, 54, 50), .2); s.paint(fill((256, 256), [[(lx - 24, 112), (lx + 24, 112), (lx + 14, 78), (lx - 14, 78)]]), (255, 232, 180), lamp); sx = 110 - 92 * (i % 2); s.rect(sx, 150, 120, 58, ((120, 76, 66), (76, 96, 110), (150, 140, 120))[i % 3], .3 * lamp); s.rect(sx + 30, 60, 60, 46, soft(g, 60, 200), .35 * lamp)
        plants(s, g, 226 - 196 * (i % 2), 206, 30, 18, .35 * lamp); f = .74 + .26 * np.abs(np.sin(np.arange(30) / 6.0)); [(s.A.__setitem__((slice(None), k), .88 * f[None, :, None]), s.M.__setitem__((slice(None), k), .88 * f[None, :, None] * np.array((.5, .44, .34)) * lamp)) for k in (slice(0, 30), slice(226, 256))]


def pictures_28th(s, g, wood, glow):
    s.use("OVEN", (196, 150, 104), .36); W, H = s.w, s.ht; wood(.34, 41, .2)                   # Ken's: tiled wall behind the oven, stacked wood, flour sacks, pans, the hood
    for r in range(13): [s.rect(300 + 36 * i + 18 * (r % 2), 60 + 20 * r, 34, 18, np.array((206, 120, 86)) * g.uniform(.8, 1.1), .34) for i in range(12)]
    s.rect(300, 40, 450, 22, (190, 192, 190), .45); glow(512, 220, 170, .5, (255, 170, 80)); s.rect(20, 200, 250, 170, (70, 46, 34), .15)
    for r in range(8): [s.ball(36 + 22 * i + 11 * (r % 2), 214 + 20 * r, 11, 10, np.array((206, 160, 110)) * g.uniform(.7, 1.1), .34, .03, .7) for i in range(11)]
    for b in (80, 150): s.rect(20, b, 250, 7, (150, 96, 60), .4); [s.rect(28 + 30 * i, b - 36, 22, 36, ((236, 230, 214), (190, 60, 44), (120, 140, 80))[i % 3], .44) for i in range(8)]
    for b in (90, 170, 250): s.rect(780, b, 224, 7, (200, 204, 206), .5); [s.ball(796 + 26 * i, b - 10, 11, 10, ((226, 228, 230), (196, 130, 80), (70, 74, 78))[int(g.integers(3))], .44, .2, .6) for i in range(8)]
    s.rect(770, 292, 254, 92, (206, 208, 206), .4); people(s, g, 810, 950, 290, 3, .3)
    s.use("KENWALL", (214, 186, 146), .18); [glow(x, 60, 90, .4) for x in (110, 400, 700, 940)]; [(s.rect(40 + 250 * i, 24, 150, 110, (96, 60, 40), .25), s.rect(50 + 250 * i, 34, 130, 90, ((226, 214, 190), (90, 96, 90), (196, 120, 80), (236, 226, 206))[i], .46), s.line(56 + 250 * i, 110, 110 + 250 * i, 50, 6, (60, 50, 46), .1), s.line(110 + 250 * i, 50, 174 + 250 * i, 108, 6, (60, 50, 46), .1)) for i in range(4)]; s.rect(0, 156, W, 36, (176, 108, 64), .34)
    s.use("CASE", (246, 240, 232), .66); W, H = s.w, s.ht                                       # butcher case: steaks, sausages, roasts, parsley, price cards
    for r in range(2):
        b = 86 + 90 * r; s.rect(0, b, W, 7, (196, 200, 202), .6); x = 22
        while x < W - 60:
            k, n = int(g.integers(4)), int(g.integers(3, 6)); s.rect(x - 14, b - 12, n * 42 + 6, 8, (236, 238, 240), .7)
            for i in range(n):
                q = x + 6 + 42 * i
                if q > W - 30: break
                if k == 0: s.ball(q, b - 26, 20, 14, (190, 46, 50), .6, .15, .6); s.ball(q + 7, b - 30, 7, 5, (244, 220, 206), .7, .1, .9)
                elif k == 1: [s.ball(q + 9 * j, b - 20 - 3 * (j % 2), 12, 8, (206, 104, 80), .6, .2, .55) for j in (-1, 0, 1)]
                elif k == 2: s.ball(q, b - 32, 22, 20, (150, 40, 44), .55, .1, .55); [s.line(q + d, b - 50, q + d, b - 14, 2, (246, 238, 220), .7) for d in (-10, 0, 10)]
                else: s.ball(q, b - 24, 19, 13, (232, 166, 140), .6, .1, .65)
            s.rect(x + n * 20, b - 20, 26, 14, W_, .9); plants(s, g, x + n * 42 - 2, b - 8, 12, 8, .5); x += n * 42 + 26
    s.use("LMKIT", (214, 206, 190), .40); W, H = s.w, s.ht; s.rect(60, 60, 760, 66, (196, 198, 194), .5); s.rect(60, 120, 760, 10, (120, 122, 120), .3); s.rect(60, 130, 760, 150, (206, 190, 150), .48); [glow(x, 190, 90, .5, (255, 206, 130)) for x in (180, 420, 660)]     # the hot line under its hood
    for i in range(6): x = 84 + 122 * i; s.rect(x, 226, 100, 60, (90, 92, 94), .25); [s.rect(x + 8 + 22 * j, 218, 16, 10, (40, 40, 42), .05) for j in range(4)]; s.ball(x + 40, 212, 20, 12, (150, 152, 154), .4, .3, .5)
    s.rect(0, 288, W, 96, (70, 96, 84), .24); s.rect(0, 280, W, 10, (206, 208, 206), .5); people(s, g, 150, 760, 250, 5, .32); s.rect(850, 70, 150, 120, (34, 36, 36), .1); s.paint(s.text("chalk", "SMOKED MEATS", 862, 80, 126, 20), (250, 226, 170), .9); rows_of(s, g, 864, 986, 110, 7, step=10); [s.rect(850, 214 + 30 * i, 150, 6, (190, 192, 192), .45) for i in range(2)]; bottles(s, g, 854, 996, 244, 20, 28); [s.ball(40, 30 + 9 * i, 24, 7, (206, 150, 70), .4, .2, .5) for i in range(4)]
    s.use("CHEESEB", (150, 142, 132), .22); W, H = s.w, s.ht; [s.rect(x, 0, 2, H, (110, 104, 98), .2) for x in range(0, W, 42)]; [glow(x, 50, 120, .5) for x in (200, 520, 840)]                                                       # chalk menus, bottle shelves, jars
    for i in range(3): x = 300 + 170 * i; s.rect(x, 16, 160, 170, (30, 32, 32), .1); frame_rect(s, x, 16, 160, 170, 6, (196, 150, 100), .35); s.paint(s.text("chalk", ("CHEESE PLATES", "SOFT SERVE", "DRINKS")[i], x + 16, 28, 128, 20), (250, 226, 150), .95); rows_of(s, g, x + 18, x + 144, 60, 10, step=12)
    for x0, x1 in ((20, 280), (830, 1010)): [(s.rect(x0, b, x1 - x0, 8, (206, 160, 108), .5), bottles(s, g, x0 + 4, x1 - 4, b, 40, 58, .5)) for b in (80, 156, 232)]
    s.rect(300, 262, 510, 8, (206, 160, 108), .5); [s.ball(318 + 30 * i, 246, 13, 15, ((236, 226, 196), (246, 206, 90), (226, 150, 70), (206, 226, 226))[int(g.integers(4))], .55, .15, .6) for i in range(17)]; s.rect(0, 300, W, 84, (70, 104, 120), .25); people(s, g, 360, 720, 290, 3, .3)
    s.use("LMWALL", (196, 84, 54), .20); W, H = s.w, s.ht; [glow(x, 70, 110, .4) for x in (160, 520, 880)]; s.rect(60, 30, 300, 170, (238, 226, 200), .5); s.paint(fill((H, W), [[(96, 130), (110, 80), (160, 64), (260, 66), (300, 84), (330, 72), (344, 96), (318, 116), (290, 150), (286, 182), (270, 182), (266, 150), (160, 150), (150, 184), (134, 184), (130, 150)]]), (110, 44, 36), .3); [s.line(a, b, c, d, 3, (238, 226, 200), .5) for a, b, c, d in ((160, 64, 156, 150), (210, 66, 214, 150), (262, 66, 258, 150), (106, 108, 290, 112))]        # cuts of beef
    for b in (110, 190): s.rect(420, b, 560, 8, (150, 96, 60), .4); bottles(s, g, 426, 976, b, 44, 62, .46)
    s.use("CHEESEW", (190, 182, 170), .18); W, H = s.w, s.ht; [glow(x, 60, 110, .35) for x in (200, 600, 900)]
    for i in range(6): x = 30 + 166 * i; s.rect(x, 50, 120, 140, ((60, 44, 36), (236, 226, 206))[i % 2], .3); s.rect(x + 8, 58, 104, 124, ((246, 206, 90), (226, 232, 230), (150, 196, 206))[i % 3], .5); s.paint(fill((H, W), [[(x + 24, 150), (x + 96, 150), (x + 96, 120), (x + 30, 96)]]), ((226, 140, 50), (246, 210, 100))[i % 2], .55); [s.ball(x + 50 + 18 * k, 134 + 6 * (k % 2), 5, 5, (176, 100, 40), .4, 0, .9) for k in range(3)]
    small_shop(s, g, "OPTIC", (236, 238, 236), .56); [(s.rect(30, 66 + 34 * r, 452, 4, (190, 206, 206), .6), [(ring_line(s, 50 + 44 * i, 54 + 34 * r, 8, 6, 3, soft(g, 20, 120), .1), ring_line(s, 70 + 44 * i, 54 + 34 * r, 8, 6, 3, soft(g, 20, 120), .1)) for i in range(10)]) for r in range(4)]; s.rect(0, 184, 512, 26, (120, 196, 200), .4)
    small_shop(s, g, "SHOPA", (230, 222, 208), .46); [s.rect(20, 76 + 44 * r, 472, 5, (196, 150, 104), .45) for r in range(3)]; [s.rect(28 + 24 * i, 76 + 44 * r - int(g.integers(16, 34)), 17, 34, soft(g, 70, 236), .44) for i in range(19) for r in range(3)]; people(s, g, 120, 380, 200, 2, .28)
    small_shop(s, g, "SHOPB", (206, 214, 216), .48); [(s.rect(40 + 160 * i, 44, 110, 110, (40, 42, 44), .1), s.rect(48 + 160 * i, 52, 94, 94, (226, 232, 232), .62)) for i in range(3)]; [s.ball(95 + 160 * i, 178, 30, 26, (70, 60, 60), .3, .1, .6) for i in range(3)]; plants(s, g, 490, 206, 36)
    small_shop(s, g, "LOBBY", (226, 206, 176), .54, (120, 110, 100)); s.rect(60, 60, 150, 150, (150, 96, 60), .4); s.rect(66, 66, 66, 140, (196, 200, 202), .5); s.rect(136, 66, 68, 140, (190, 194, 196), .5); s.rect(300, 110, 170, 80, (160, 164, 166), .45); [s.rect(304 + 28 * i, 114 + 18 * j, 25, 15, (196, 200, 202), .5) for i in range(6) for j in range(4)]; plants(s, g, 256, 206, 40)
    homes(s, g, glow, (("APT0", (244, 232, 208), .85), ("APT1", (206, 214, 216), .5), ("APT2", (236, 214, 176), .7), ("APT3", (190, 190, 186), .3), ("APT4", (240, 236, 226), .95)))
    small_shop(s, g, "KENSIDE", (206, 170, 126), .42); s.rect(20, 60, 470, 90, (190, 194, 194), .4); [s.rect(30 + 76 * i, 70, 66, 70, (210, 214, 214), .45) for i in range(6)]; s.rect(0, 160, 512, 50, (214, 180, 140), .4)
    s.use("BLINDS", (226, 214, 190), .34); y = np.mgrid[0:256, 0:256][0]; f = .72 + .28 * ((y % 12) / 12); s.A[:] *= f[..., None]; s.A[y % 12 < 2] *= .55; s.M[:] = s.A * np.array((.42, .36, .26))


# ------------------------------------------------------------------------------------------------ signage sheet
def neon(s, f, body, box, col, core=W_, w=9, em=1.0, **k):
    """Neon script: soft halo, coloured tube, white-hot core."""
    m = s.text(f, body, *box, **k); pad = np.zeros((s.ht + 64, s.w + 64)); pad[32:-32, 32:-32] = m; s.paint(np.clip(blur(pad, w * 1.6)[32:-32, 32:-32] * .9, 0, .8), np.array(col) * .8, .7); s.paint(m, col, em); e = pad * np.clip((blur(pad, 2.0) - .80) * 6, 0, 1); s.paint(e[32:-32, 32:-32] * .75, core, em)


def scribble(s, pts, w, col, em=0.0):
    """Smooth line through points (Catmull-Rom)."""
    P = np.array([pts[0], *pts, pts[-1]], float); Q = []
    for a, b, c, d in zip(P, P[1:], P[2:], P[3:]): Q += [.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t + (3 * b - a - 3 * c + d) * t ** 3) for t in np.linspace(0, 1, 9)[:-1]]
    Q.append(P[-1]); [s.line(*a, *b, w, col, em) for a, b in zip(Q, Q[1:])]


def skull(s, cx, cy, r, bone=(226, 216, 190), dark=(30, 28, 30), em=.2):
    """Longhorn skull, horns swept up."""
    for d in (-1, 1): [s.line(cx + d * r * a, cy + r * b, cx + d * r * c, cy + r * e, r * w, bone, em) for a, b, c, e, w in ((.10, -.12, .55, -.16, .16), (.55, -.16, .88, -.34, .11), (.88, -.34, 1.02, -.66, .06))]
    s.paint(fill((s.ht, s.w), [[(cx - .22 * r, cy - .24 * r), (cx + .22 * r, cy - .24 * r), (cx + .20 * r, cy + .10 * r), (cx + .09 * r, cy + .62 * r), (cx - .09 * r, cy + .62 * r), (cx - .20 * r, cy + .10 * r)]]), bone, em); [s.ball(cx + d * .11 * r, cy, .06 * r, .08 * r, dark, 0, 0, 1) for d in (-1, 1)]; s.ball(cx, cy + .48 * r, .05 * r, .08 * r, dark, 0, 0, 1)


def paper(s, g, reg, title, sub=(), col=W_, ink=INK, em=.15, f="hum"):
    """Poster, menu or notice: a heading, a few lines, filler print."""
    s.use(reg, col, em); W, H = s.w, s.ht; frame_rect(s, 4, 4, W - 8, H - 8, 2, np.array(ink) * .6 + 90, 0); s.paint(s.text(f, title, W * .1, H * .06, W * .8, H * .13), ink, .05); y = H * .24
    for t in sub: s.paint(s.text("geo", t, W * .1, y, W * .8, H * .065), ink, .05); y += H * .095
    while y < H * .92: s.rect(W * .12, y, W * g.uniform(.4, .76), max(2, H * .011), np.array(ink) * .5 + 70, .05); y += H * .042


def tex_signage():
    s = Sheet(SREG); s.a[:] = .08; g = np.random.default_rng(4321); SW = ((255, 255, 250), (255, 214, 150), (255, 44, 40), (226, 168, 84), (20, 20, 24), (255, 160, 56), (255, 96, 46), (214, 236, 255))
    for i, c in enumerate(SW): k = (slice(SW_Y, SW_Y + 64), slice(64 * i, 64 * i + 64)); s.a[k] = np.array(c) / 255; s.e[k] = np.array(c) / 255 * (0 if i == 4 else .85)
    (signs_burnside if SITE_KEY == "burnside24" else signs_28th)(s, g); return np.clip(s.a, .004, 1), normal_from(s.h, 1.4), np.dstack([np.ones((N, N)), s.r, np.zeros((N, N))]), np.clip(s.e, 0, 1)


def signs_burnside(s, g):
    IRN, BN = (36, 39, 46), (238, 232, 216)
    s.use("MATADOR", IRN, .02); W, H = s.w, s.ht; frame_rect(s, 8, 8, W - 16, H - 16, 6, (62, 66, 74)); s.H[:] = .2; s.paint(s.text("slab", "MATADOR", 60, 30, W - 120, H - 60, track=.05, fit=False), BN, .22, 1); x = np.mgrid[0:H, 0:W][0]; s.paint(((x > 92) & (x < 98)) * 1.0, IRN, 0, .2)                                                                       # stencil cut across the letters
    s.use("SNAKES", IRN, .02); s.H[:] = .2; s.paint(s.text("copper", "2424", 430, 22, 164, 54), BN, .22, 1); [s.line(d, 14, d, 82, 3, (62, 66, 74)) for d in (404, 620)]
    for d in (-1, 1): t = np.linspace(0, 1, 15); scribble(s, [(512 + d * (150 + 300 * a), 48 + 24 * math.sin(a * 11) * (1 - .3 * a)) for a in t], 11, BN, .2); s.ball(512 + d * 142, 48, 15, 10, BN, .2, .05, .9); s.ball(512 + d * 140, 45, 3, 3, IRN, 0, 0, 1)
    s.use("SUN", (196, 30, 26), .9); yy, xx = np.mgrid[0:512, 0:512] + .5; r, a = np.hypot(xx - 256, yy - 256) / 256, np.arctan2(yy - 256, xx - 256); w = a * 12 / math.pi + 1.6 * np.sin(r * 7 + 2 * a); q = w - np.floor(w); i = np.floor(w).astype(int) % 24; ring = (r * 4.2 + .35 * np.sin(6 * a)).astype(int); cell = np.random.default_rng(6).random((24, 7))[i, np.minimum(ring, 6)]
    c = ramp(np.clip(cell * .8 + .35 * (1 - r), 0, 1), (150, 12, 18), (206, 34, 24), (240, 96, 30), (255, 196, 90)); lead = (np.minimum(q, 1 - q) * r * 67 < 2.4) | (np.abs(r * 4.2 + .35 * np.sin(6 * a) - np.round(r * 4.2 + .35 * np.sin(6 * a))) < .035); c[lead] = (.06, .05, .05); s.A[:] = c; s.M[:] = c * np.where(lead, 0, 1.0)[..., None] * (1.05 - .35 * r)[..., None]           # leaded glass, lit from behind
    s.use("MATBLADE", (30, 31, 36), .04); ring_line(s, 256, 160, 240, 146, 4, (150, 146, 136), .15); skull(s, 256, 176, 110, em=.3); s.paint(s.text("slab", "MATADOR", 116, 62, 280, 52, track=.04), BN, .4); s.paint(s.text("copper", "RESTAURANT", 70, 246, 150, 20), BN, .3); s.paint(s.text("copper", "TEQUILA BAR", 292, 246, 150, 20), BN, .3)
    s.use("TUSK", (44, 46, 52), .03); [s.rect(0, 36 * i, 640, 2, (26, 27, 31)) for i in range(8)]; neon(s, "script", "Tusk", (70, 42, 500, 204), (255, 76, 104), (255, 220, 224), 12)
    s.use("HEART", (26, 26, 28), .05); ring_line(s, 128, 128, 117, 117, 4, (210, 206, 198), .25); s.paint(s.text("type", "heart", 34, 82, 188, 84), W_, .85)
    s.use("COLUMN", (40, 43, 50), .02); s.H[:] = .4; W = s.w                                     # panels: flame, studded tile, bone
    for y, h in ((26, 168), (212, 92), (322, 286)): s.rect(14, y, W - 28, h, (28, 30, 35), 0, .1); frame_rect(s, 14, y, W - 28, h, 4, (66, 70, 78))
    for dx, h_, ph in ((-16, 84, 0), (0, 124, 1.1), (16, 92, 2.3)): scribble(s, [(64 + dx * (1 - t) + 9 * math.sin(t * 6 + ph), 180 - h_ * t) for t in np.linspace(0, 1, 7)], 10, BN, .18)
    s.ball(64, 170, 24, 14, BN, .18, 0, .9); s.rect(36, 232, 56, 52, (150, 146, 134), .1, .8); [s.ball(48 + 32 * i, 244 + 28 * j, 6, 6, (70, 70, 70), 0, .1, .6) for i in (0, 1) for j in (0, 1)]; s.ball(64, 258, 9, 9, BN, .1, .1, .7); s.rect(56, 376, 16, 180, BN, .18, .9); [s.ball(64 + d * 11, y, 14, 16, BN, .18, .05, .8) for d in (-1, 1) for y in (370, 560)]
    s.use("EAT", (70, 12, 12), .3); yy, xx = np.mgrid[0:448, 0:160] + .5; s.A[:] = ramp(1 - np.abs(xx - 80) / 80, (70, 8, 10), (190, 24, 20)) * (.8 + .2 * np.sin(xx / 5))[..., None]; s.M[:] = s.A * .7                      # red curtain glow behind the letters
    for i, c in enumerate("EAT"): neon(s, "geo", c, (46, 30 + 132 * i, 68, 112), (255, 196, 70), (255, 248, 206), 9)
    PK = (214, 58, 130); s.use("ATEOH", (250, 232, 238), .35); W, H = s.w, s.ht; s.paint(s.rrect(6, 6, W - 12, H - 12, 26), PK, .5); s.paint(s.text("round", "(ate-oh-ate)", 30, 34, W - 60, 62), W_, .9); s.ball(192, 236, 112, 78, (250, 190, 210), .65, .05, .9); s.ball(296, 210, 46, 42, (250, 190, 210), .65, .05, .9); s.ball(334, 216, 16, 20, (236, 140, 170), .6, .05, .9); [s.rect(x, 292, 26, 48, (250, 190, 210), .65) for x in (110, 150, 226, 262)]; s.paint(fill((H, W), [[(276, 176), (292, 138), (308, 176)]]), (236, 140, 170), .6); s.ball(306, 204, 5, 5, INK, 0, 0, 1)
    scribble(s, [(82, 226), (60, 210), (66, 190), (82, 200), (64, 222)], 7, (250, 190, 210), .65); [s.paint(s.text("geo", t, 50, y, W - 100, h), W_, .9) for t, y, h in (("Hawaiian plates", 366, 34), ("503-445-6101", 410, 32), ("Take Out", 452, 36))]
    s.use("EYELA", (188, 176, 160), .06); s.paint(s.text("geo", "EYELA", 40, 24, 432, 100, track=.14), (40, 42, 46), .05, 1); s.paint(s.text("geo", "OPTOMETRY", 120, 146, 272, 34, track=.20), (40, 42, 46), .05, 1); s.paint(s.text("geo", "2460", 210, 190, 92, 24), (40, 42, 46), .05)
    s.use("PETS", (244, 244, 238), .30); s.paint(s.text("serif", "PET SAMARITAN CLINIC", 24, 22, 464, 50), (36, 82, 110), .15); s.paint(s.text("geo", "veterinary care for cats & dogs", 90, 84, 332, 24), (70, 74, 78), .1)
    s.use("PETDISC", (250, 248, 240), .35); ring_line(s, 128, 128, 116, 116, 12, (36, 82, 110), .3); s.ball(128, 142, 46, 52, (110, 74, 48), .3, .05, .8); [s.ball(128 + d * 46, 116, 17, 38, (76, 50, 34), .25, .03, .8) for d in (-1, 1)]; [s.ball(128 + d * 17, 130, 6, 7, INK, 0, .4, .9) for d in (-1, 1)]; s.ball(128, 164, 22, 16, (226, 196, 160), .35, .03, .9); s.ball(128, 156, 10, 7, INK, 0, .3, .9)
    s.use("PIXO", (250, 244, 226), .40); frame_rect(s, 3, 3, 250, 122, 5, (196, 48, 56), .3); s.paint(s.text("round", "PIX-O-MATIC", 18, 22, 220, 46), (196, 48, 56), .35); [s.paint(s.text("geo", "chocolate all day & night", 30, 82, 196, 22), (60, 44, 44), .1)]
    s.use("PIX", (34, 30, 34), .05); neon(s, "script", "Pix", (50, 14, 156, 96), (255, 110, 150), W_, 7)
    s.use("VEND", (36, 38, 44), .05); W, H = s.w, s.ht; s.rect(18, 18, 240, 470, (246, 246, 240), .6)                                  # glass-fronted machine: rows of treats, keypad, slot
    for r in range(7): s.rect(18, 76 + 64 * r, 240, 6, (150, 154, 160), .5); [(s.paint(s.rrect(26 + 46 * i, 30 + 64 * r, 38, 44, 6), soft(g, 50, 240), .7), s.rect(31 + 46 * i, 46 + 64 * r, 28, 10, W_, .8)) for i in range(5)]
    s.rect(18, 506, 240, 50, (16, 16, 18), .02); s.rect(272, 60, 64, 54, (70, 200, 150), .95); [s.rect(276 + 20 * i, 130 + 20 * j, 15, 15, (210, 212, 214), .4) for i in range(3) for j in range(4)]; s.rect(290, 240, 28, 60, (196, 48, 56), .6); s.paint(s.text("round", "PIX-O-MATIC", 276, 330, 56, 150, up=True), (255, 226, 170), .8)
    BL = (22, 62, 168); s.use("PARKING", W_, .12); s.rect(8, 8, 240, 200, BL, .15); [s.paint(s.text("hum", t, 26, 22 + 60 * i, 204, 48), W_, .3) for i, t in enumerate(("CUSTOMER", "PARKING", "ONLY"))]; [s.paint(s.text("hum", t, 18, 220 + 21 * i, 220, 14), BL, .1) for i, t in enumerate(("UNAUTHORIZED VEHICLES WILL BE", "TOWED AT OWNER'S RISK", "AND EXPENSE", "24 HOURS A DAY"))]; s.paint(s.text("script", "Private Lot", 40, 316, 176, 44), BL, .1)
    s.use("POSTERS", (60, 62, 66), 0); [(s.rect(8 + 126 * i, 8, 112, 144, c, .15), s.ball(64 + 126 * i, 66, 34, 34, soft(g, 40, 220), .15, 0, .95), s.paint(s.text("hum", ("LIVE MUSIC", "COFFEE", "OPEN LATE", "BRUNCH")[i], 18 + 126 * i, 112, 92, 22), INK, 0)) for i, c in enumerate(((236, 200, 90), (150, 206, 190), (236, 120, 90), (244, 240, 230)))]
    paper(s, g, "MENU", "MENU", ("Macarons", "Sparkling wine", "Bon bons"), (252, 244, 226), (120, 30, 40), .2, "script"); paper(s, g, "HOURS", "HOURS", ("Mon-Fri", "Sat-Sun"), (236, 236, 232), INK, .1)
    for r, t in (("N2337", "2337"), ("N2448", "2448")): s.use(r, (236, 226, 196) if t == "2337" else (44, 46, 52), .1); s.paint(s.text("geo", t, 16, 10, 128, 44), INK if t == "2337" else W_, .2)
    paper(s, g, "AFQ", "BRUNCH", ("Put your name", "on the list,", "we'll call you"), (40, 52, 58), (250, 226, 160), .15, "chancery")
    s.use("OPENR", (20, 20, 24), .02); neon(s, "geo", "OPEN", (28, 20, 136, 56), (255, 54, 48), (255, 190, 170), 5)
    s.use("USPS", (238, 240, 244), .05); s.rect(0, 84, 128, 44, (34, 72, 150)); s.paint(fill((128, 128), [[(18, 64), (112, 22), (84, 64), (60, 50)]]), (34, 72, 150)); s.paint(s.text("hum", "U.S. MAIL", 10, 94, 108, 22), W_)


def signs_28th(s, g):
    BG = (76, 32, 34); s.use("LMSIGN", BG, .05); W, H = s.w, s.ht; frame_rect(s, 0, 0, W, H, 10, (34, 22, 24)); [s.paint(s.text("slab", t, 76, 66 + 62 * i, 296, 52), CRM_, .45) for i, t in enumerate(("Laurelhurst", "Market"))]; s.paint(s.disc(224, 326, 116), CRM_, .5); ring_line(s, 224, 326, 102, 102, 3, BG, .05)              # medallion with the two letters
    s.paint(s.text("slab", "LM", 152, 276, 144, 100), BG, .05); [s.line(224 + 108 * math.cos(a), 326 + 108 * math.sin(a), 224 + 115 * math.cos(a), 326 + 115 * math.sin(a), 3, BG) for a in np.arange(24) * math.pi / 12]; [s.paint(s.text("slab", t, 110, 474 + 54 * i, 228, 42), CRM_, .45) for i, t in enumerate(("restaurant", "butcher", "shop"))]
    s.use("CHEESEBOX", (236, 234, 228), .28); frame_rect(s, 100, 26, 440, 332, 15, INK); s.paint(s.text("round", "CHEESE & CRACK", 140, 64, 360, 48), INK); s.paint(s.text("round", "SNACK", 146, 130, 348, 92, fit=False), INK); s.paint(s.text("round", "SHOP", 146, 238, 348, 92, fit=False), INK)
    s.use("CHEESEN", (16, 18, 22), .02); [neon(s, "script", t, (x, y, w, h), (190, 236, 250), W_, 7) for t, x, y, w, h in (("Cheese", 44, 40, 350, 140), ("&", 160, 186, 90, 84), ("Crack", 74, 280, 320, 136))]
    s.use("KENS", (226, 222, 206), .16); ring_line(s, 256, 160, 240, 146, 5, (120, 112, 96), .05); [s.paint(s.text("geo", t, x, y, w, h), (60, 54, 46), .05) for t, x, y, w, h in (("KEN'S ARTISAN", 108, 74, 296, 44), ("PIZZA", 130, 142, 180, 74))]; s.paint(fill((320, 512), [[(330, 206), (404, 196), (396, 132), (344, 140)]]) - fill((320, 512), [[(339, 198), (396, 190), (389, 140), (351, 147)]]), (60, 54, 46), .05)
    s.use("OPTICS", (126, 200, 206), .35); s.paint(s.text("geo", "28th ave optic", 60, 32, 520, 74), W_, .8); s.paint(s.text("geo", "optometry + independent eyewear", 110, 124, 420, 34), (40, 80, 90), .2)
    paper(s, g, "AFLM", "Laurelhurst Market", ("Lunch served", "11:00 to 3:00", "Butcher Shop", "OPEN"), (246, 242, 232), BG, .12, "slab"); ring_line(s, 160, 366, 44, 44, 5, BG, .05); s.rect(112, 318, 96, 96, (246, 242, 232), .12); ring_line(s, 160, 366, 44, 44, 5, BG, .05); s.paint(s.text("slab", "LM", 134, 346, 52, 40), BG)
    for r, t in (("CHALK", ("TODAY'S CUTS", "Flat iron", "Teres major", "Hanger", "Brisket, smoked")), ("CHALK2", ("BUTCHER SHOP", "sandwiches", "sausages", "open daily"))):
        s.use(r, (30, 34, 33), .05); s.grain(.3, 9); frame_rect(s, 0, 0, s.w, s.ht, 12, (150, 92, 58), .08); [s.paint(s.text("chalk", q, 50, 28 + 54 * i, s.w - 100, 40 if i == 0 else 32), (250, 214, 130) if i == 0 else (236, 234, 226), .5) for i, q in enumerate(t)]
    s.use("N304", (150, 78, 54), .05); s.A[:] *= (1 - .6 * (np.mgrid[0:128, 0:256][0] % 32 < 3))[..., None]; s.paint(s.text("geo", "304", 24, 12, 208, 104), W_, .3); s.use("N28", (198, 190, 174), .1); s.paint(s.text("geo", "36", 60, 16, 136, 96), INK)
    s.use("POSTERS", (60, 62, 66), 0); [(s.rect(8 + 126 * i, 8, 112, 144, c, .15), s.ball(64 + 126 * i, 66, 34, 34, soft(g, 40, 220), .15, 0, .95), s.paint(s.text("hum", ("OPEN DAILY", "NO WAIT", "ICE CREAM", "TO GO")[i], 18 + 126 * i, 112, 92, 22), INK, 0)) for i, c in enumerate(((246, 244, 238), (150, 206, 190), (246, 206, 90), (244, 240, 230)))]
    paper(s, g, "MENU", "PIZZA", ("Margherita", "Fennel sausage", "Soppressata", "Arrabbiata"), (250, 246, 234), (60, 54, 46), .15, "slab")
    s.use("DOLLY", (246, 196, 206), .35); ring_line(s, 128, 160, 112, 146, 6, (196, 120, 60), .2); s.ball(128, 96, 66, 58, (246, 222, 150), .4, .05, .85); s.ball(128, 140, 42, 52, (238, 190, 160), .4, .03, .9); [s.ball(128 + d * 16, 132, 6, 5, (60, 90, 140), .2, .3, .9) for d in (-1, 1)]; s.ball(128, 164, 13, 6, (200, 40, 60), .4, .1, .9); s.ball(128, 262, 74, 58, (206, 70, 130), .35, .05, .8)      # framed portrait of a country singer
    s.use("OPENR", (20, 20, 24), .02); neon(s, "geo", "OPEN", (28, 20, 136, 56), (255, 54, 48), (255, 190, 170), 5)
    s.use("CASEBACK", (34, 30, 32), .05); s.paint(s.text("slab", "Laurelhurst Market", 40, 30, 368, 60), CRM_, .5); s.paint(s.text("geo", "restaurant   butcher shop", 60, 130, 328, 34), CRM_, .4)
    s.use("FIRE", (24, 12, 8), .1); yy, xx = np.mgrid[0:224, 0:448] + .5; n = noise(224, 448, 2, 4, 1.1, .5, seed=12); k = np.clip(1.25 - ((xx - 250) / 190) ** 2 - ((224 - yy) / (120 + 120 * n)) ** 1.3, 0, 1); c = ramp(k, (20, 8, 6), (150, 30, 10), (250, 120, 20), (255, 220, 110), (255, 250, 210)); s.A[:] = c; s.M[:] = c; [s.ball(150 + 32 * i, 212, 26, 11, (60, 30, 20), .2, .05, .5) for i in range(7)]; s.ball(86, 196, 44, 12, (236, 190, 110), .6, .1, .6); [s.ball(66 + 14 * i, 190, 6, 4, (206, 50, 36), .6, .1, .8) for i in range(4)]
    s.use("CRATE", (226, 182, 122), .14); s.grain(.35, 7); [s.rect(0, y, 256, 4, (120, 80, 46)) for y in (62, 126)]; frame_rect(s, 0, 0, 256, 192, 8, (190, 140, 86), .1); s.paint(s.text("slab", "CHEESE", 50, 72, 156, 44), (110, 56, 36), .05)


# ------------------------------------------------------------------------------------------------ cutouts
def tex_cutouts():
    """Albedo with alpha, and emission. The height channel of the canvas is the alpha."""
    s = Sheet(CREG); s.h[:] = 0; s.a[:] = .5; g = np.random.default_rng(43); SL, GD = (52, 74, 86), (244, 186, 72)
    s.use("SCREEN", SL); W, H = s.w, s.ht; yy, xx = np.mgrid[0:H, 0:W] + .5; X, Y = np.abs(xx - W / 2), np.abs(yy - H / 2)                                                                     # the swinging board: bar, stepped shoulders, rounded lobes
    d = np.minimum(np.maximum(X - 330, Y - 182), np.minimum(np.hypot(np.maximum(X - 356, 0) / 1.0, Y) - 146, np.maximum(X - 372, Y - 128))); m = np.clip(.5 - d, 0, 1); s.A[:] = np.array(SL) / 255 * (.9 + .25 * noise(H, W, 1, 3, 1.3, .4, seed=5))[..., None]; s.H[:] = m; s.paint(np.clip(3.2 - np.abs(d + 16), 0, 1), GD, .55, 1); s.H[:] = m
    s.paint(s.text("chancery", "Screen Door", 190, 76, 644, 168), GD, .8, 1); scribble(s, [(232, 196), (196, 232), (250, 262), (380, 246), (520, 250), (600, 292), (560, 320), (534, 292), (610, 262), (720, 286), (826, 280), (850, 246), (812, 236)], 6, GD, .7); s.H[:] = m
    IR = (34, 37, 44); s.use("FILI", IR); W, H = s.w, s.ht; yy, xx = np.mgrid[0:H, 0:W] + .5; r = np.hypot((xx - W / 2) / (W * .46), (yy - H) / (H * .80)); s.H[:] = ((r > 1) & (r < 1.06)) * 1.0                                         # scrollwork in the spandrels over an arch
    for i in range(150):
        x, y = g.uniform(8, W - 8), g.uniform(8, H - 8)
        if math.hypot((x - W / 2) / (W * .46), (y - H) / (H * .80)) > 1.07: q = g.uniform(13, 26); ring_line(s, x, y, q, q * .8, 4.5, IR, 0, 1); ring_line(s, x + q * .5, y, q * .45, q * .4, 4, IR, 0, 1)
    s.H[:] *= (r > .985); s.H[:8, :] = 1; s.H[:, :6] = np.maximum(s.H[:, :6], r[:, :6] > 1); s.H[:, -6:] = np.maximum(s.H[:, -6:], r[:, -6:] > 1)
    s.use("WIRE", (190, 194, 198)); [(s.rect(0, y, 384, 3, (190, 194, 198), 0, 1), s.rect(y, 0, 3, 384, (190, 194, 198), 0, 1)) for y in range(0, 384, 38)]
    s.use("GATE", (236, 234, 226)); [s.rect(0, y, 512, 9, (226, 224, 216), 0, 1) for y in (0, 250, 503)]
    for i in range(10): s.rect(4 + 54 * i, 0, 10, 512, (240, 238, 230), 0, 1)                    # accordion gate
    for y0 in range(0, 512, 84): [(s.line(54 * i - 54, y0, 54 * i + 54, y0 + 84, 6, (232, 230, 222)), s.line(54 * i + 54, y0, 54 * i - 54, y0 + 84, 6, (226, 224, 216))) for i in range(11)]
    yy, xx = np.mgrid[0:512, 0:512] + .5; t = (yy % 84) / 84 * 108; s.H[:] = np.maximum(s.H, np.maximum(np.abs((xx - t) % 54 - 27) > 23.6, np.abs((xx + t) % 54 - 27) > 23.6))
    s.use("VINE", (70, 110, 52)); [(s.line(64 * i, 0, 64 * i, 512, 6, (236, 232, 222)), s.line(0, 64 * i, 512, 64 * i, 6, (236, 232, 222))) for i in range(9)]; yy, xx = np.mgrid[0:512, 0:512] + .5; s.H[:] = ((np.minimum(xx % 64, 64 - xx % 64) < 3.5) | (np.minimum(yy % 64, 64 - yy % 64) < 3.5)) * 1.0
    [leaf_shape(s, g.uniform(10, 502), g.uniform(10, 502), 20, 10, g.uniform(0, 6.3), np.array((76, 120, 56)) * g.uniform(.6, 1.4)) for _ in range(430)]
    for _ in range(60): x, y = g.uniform(20, 492), g.uniform(20, 492); c = ((240, 90, 130), (250, 190, 70), (250, 240, 230), (190, 90, 190))[int(g.integers(4))]; [s.ball(x + 9 * math.cos(a), y + 9 * math.sin(a), 8, 8, c, 0, .05, .85) for a in np.arange(5) * 1.257]; s.ball(x, y, 5, 5, (250, 220, 90), 0, .05, .9); s.H[max(0, int(y) - 12):int(y) + 12, max(0, int(x) - 12):int(x) + 12] = 1
    s.use("RAIL", (232, 230, 222)); s.H[:] = 1; yy, xx = np.mgrid[0:256, 0:512] + .5; s.H[:] = 1 - ((xx % 16 > 5) & (yy > 16) & (yy < 240)); s.H[:, :8] = s.H[:, -8:] = 1                     # slotted balcony guard
    s.use("NUM24", (244, 240, 232)); s.paint(s.text("geo", "2454", 110, 14, 292, 100), (244, 240, 232), .2, 1)
    s.use("TORCH", IR); s.H[:] = 0; [s.line(64 + d * 8, 250, 64 + d * 30, 96, 7, IR) for d in (-1, 0, 1)]; yy, xx = np.mgrid[0:256, 0:128] + .5                        # wrought cup holding an amber globe
    for d in (-1, 0, 1): x0, x1 = 64 + d * 8, 64 + d * 30; t = np.clip((250 - yy) / 154, 0, 1); s.H[(np.abs(xx - x0 - (x1 - x0) * t) < 4) & (yy > 96)] = 1
    ring_line(s, 64, 110, 40, 12, 7, IR, 0, 1); [scribble(s, [(64 + d * 34, 110), (64 + d * 52, 84), (64 + d * 40, 60), (64 + d * 30, 78)], 6, IR) for d in (-1, 1)]; s.ball(64, 62, 34, 36, (226, 150, 84), .9, .2, .8); s.H[s.disc(64, 62, 34, 36) > .5] = 1
    s.use("WHEEL", (26, 27, 30)); [ring_line(s, 128, 128, 116, 116, w, c, 0, 1) for w, c in ((17, (24, 25, 28)), (5, (176, 180, 184)))]; [(s.line(128, 128, 128 + 110 * math.cos(a), 128 + 110 * math.sin(a), 2.2, (190, 194, 198))) for a in np.arange(16) * math.pi / 8]; yy, xx = np.mgrid[0:256, 0:256] + .5; a = np.arctan2(yy - 128, xx - 128) * 8 / math.pi; r = np.hypot(xx - 128, yy - 128); s.H[(np.abs(a - np.round(a)) * r * math.pi / 8 < 1.5) & (r < 112)] = 1; s.H[r < 10] = 1
    WH = (250, 250, 250)                                # chairs are white here: the vertex colour paints them. SLAT stands on the floor, seat line at two thirds
    s.use("SLAT", WH); [s.rect(x, 0, 15, 256, WH, 0, 1) for x in (0, 113)]; [s.rect(0, y, 128, h, WH, 0, 1) for y, h in ((4, 30), (112, 10), (200, 8))]; [s.rect(20 + 16.5 * i, 30, 9, 86, np.array(WH) * .94, 0, 1) for i in range(6)]
    s.use("LEGS", WH); [s.rect(x, 0, 11, 128, WH, 0, 1) for x in (0, 117)]; [s.rect(0, y, 128, h, WH, 0, 1) for y, h in ((0, 9), (84, 7))]
    s.use("BENT", WH); s.H[:] = np.maximum(s.rrect(4, 4, 120, 66, 16), np.maximum(s.rrect(20, 50, 10, 90, 2), s.rrect(98, 50, 10, 90, 2)))
    for i, (tone, L, wd, n) in enumerate((((74, 112, 48), 30, 11, 260), ((54, 84, 46), 22, 12, 330), ((112, 132, 58), 44, 6, 230), ((92, 118, 66), 26, 8, 300))):                   # four shrubs
        s.use(f"LEAF{i}", tone); c = 256
        for k in range(9): a = -math.pi / 2 + (k - 4) * .17; s.line(c, 512, c + 250 * math.cos(a), 512 + 330 * math.sin(a), 5, (84, 66, 46)); yy, xx = np.mgrid[0:512, 0:512] + .5; dx, dy = 250 * math.cos(a), 330 * math.sin(a); t = np.clip(((xx - c) * dx + (yy - 512) * dy) / (dx * dx + dy * dy), 0, 1); s.H[np.hypot(xx - c - t * dx, yy - 512 - t * dy) < 2.5] = 1
        for _ in range(n): r, a = math.sqrt(g.random()), g.uniform(0, 2 * math.pi); x, y = c + 208 * r * math.cos(a), 264 + 216 * r * math.sin(a); q = math.atan2(y - 420, x - c) + g.normal(0, .5); leaf_shape(s, x, y, L * g.uniform(.7, 1.2), wd * g.uniform(.8, 1.2), q, np.array(tone) * g.uniform(.65, 1.45))
        if i == 3: [s.ball(c + 200 * r * math.cos(a), 240 + 190 * r * math.sin(a), 9, 9, k, 0, .1, .6) for r, a, k in zip(np.sqrt(g.random(46)), g.uniform(0, 6.28, 46), [(226, 120, 150), (244, 226, 230)] * 23)]
    s.use("GRASS", (126, 144, 66)); [leaf_shape(s, 256 + g.normal(0, 90), 384 - (L := g.uniform(60, 150)), L, 3.5, -math.pi / 2 + g.normal(0, .22), np.array((120, 146, 66)) * g.uniform(.7, 1.3)) for _ in range(170)]
    s.use("MAGN", (60, 86, 50)); yy, xx = np.mgrid[0:512, 0:512] + .5; s.H[(np.abs(xx - 256) < 5) & (yy > 120)] = 1                     # southern magnolia: dark glossy leaves, rusty undersides, a pyramid
    for _ in range(620): t = g.random() ** .8; y = 30 + 440 * t; x = 256 + g.uniform(-1, 1) * (46 + 176 * t); leaf_shape(s, x, y, 27, 10, g.uniform(0, 6.3), np.array((150, 104, 60) if g.random() > .76 else (58, 92, 52)) * g.uniform(.65, 1.4))
    s.use("GRAPE", (104, 136, 60)); yy, xx = np.mgrid[0:384, 0:512] + .5; [s.H.__setitem__((np.abs(yy - v) < 2) & (xx > 0), 1) for v in (80, 210)]                     # vines on two wires
    for _ in range(330): x = g.uniform(8, 504); y = (80 if g.random() > .4 else 200) + g.normal(0, 38); leaf_shape(s, x, y, 21, 16, g.uniform(0, 6.3), np.array((110, 144, 62)) * g.uniform(.6, 1.35))
    for _ in range(12): x, y = g.uniform(40, 470), g.uniform(120, 270); [s.ball(x + g.normal(0, 8), y + 4 * q, 7, 7, (76, 48, 92), 0, .2, .6) for q in range(9)]; s.H[int(y):int(y) + 36, int(x) - 8:int(x) + 8] = 1
    return np.dstack([np.clip(s.a, .004, 1), np.clip(s.h, 0, 1)]), np.clip(s.e, 0, 1)


def sheet(mat, fn, ks):
    al, nr, om = np.zeros((N, N, 3)), np.zeros((N, N, 3)), np.ones((N, N, 3)); bands, rows = SHEETS[mat]
    for k, (h, hm, wm, _) in bands.items():
        r = slice(*rows[k]); t = fn(k, h, hm, wm); ht = np.broadcast_to(t[1], (h, N)).astype(float); al[r] = np.clip(t[0], .004, 1); nr[r] = normal_from(ht, ks.get(k, 1.6)); om[r, :, 0] = np.clip(.72 + .5 * blur(ht, 2), .6, 1); om[r, :, 1] = np.clip(t[2], .05, 1); om[r, :, 2] = t[3]
    return al, nr, om



def textures():
    """Material -> (albedo, normal, ORM[, emission]); the cutouts are (RGBA albedo, emission). Every sheet is 2048 x 2048."""
    a, h, r, m = tex_brick(); brick = (np.clip(a, .004, 1), normal_from(h, 2.4), np.dstack([np.clip(.68 + .42 * blur(h, 2), .6, 1), np.clip(r, .05, 1), m]))
    return {"BR_Brick": brick, "BR_Facade": sheet("BR_Facade", facade_band, {"PAINT": .4, "STEEL": .5, "METAL": .4, "CORR": 2.4, "BLOCK": 2.6, "LAP": 2.2, "IPE": 2.4, "CANVAS": .6}), "BR_RoofGround": sheet("BR_RoofGround", ground_band, {"DECK": 2.2}), "BR_Interior": tex_interior(), "BR_Signage": tex_signage(), "BR_DecalCutouts": tex_cutouts()}


# ------------------------------------------------------------------------------------------------ Blender: materials, objects, export
def load_img(tmp, name, a, data):
    """Write the PNG to disk, load it, reload it from disk, then pack: generated buffers can embed black in 5.3."""
    p = tmp / f"{name}.png"; write_png(p, a); im = bpy.data.images.load(str(p)); im.name = name; im.colorspace_settings.name = "Non-Color" if data else "sRGB"; im.reload(); im.pack(); return im


GLASS = {"BR_GlassClear": ((.050, .060, .062), .22, .05), "BR_GlassTint": ((.030, .038, .046), .48, .06)}
CUTOUT, CUTOFF = "BR_DecalCutouts", .45
EMIT = {"BR_Signage": 1.7, "BR_Interior": 1.1, CUTOUT: .9}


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
    root = bpy.data.objects.new(SITE["markers"], None); sc.objects.link(root)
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



# ------------------------------------------------------------------------------------------------ the two sites
KINDS = {"BOX_": 60, "FLOOR_": 40, "PROP_": 50, "POLE_": 12}                                       # least number of each marker kind
# cuts: what to take out of the old city shell; each rectangle holds one surveyed building and nothing of its neighbours (x, z, width, depth).
# obbs: centres of the old collider boxes in godot_sim/data/sim_v4_instances.json. doors: a walk from the street to the room behind the door.
# rooms: x0, x1, z0, z1, floor. walks: stretches of sidewalk that stay free of obstacles (x0, z0, x1, z1). views: name, eye, target, lens, daylight.
LM_IN = (DK[0] + 15.4, DK[3])
SITES = {
    "burnside24": dict(
        glb="v16_hero_burnside_22nd_25th.glb", markers="Burnside2225_Markers", build=build_burnside24, top=12.0,
        objects=("Burnside_Heart2211", "Burnside_PixOMatic2225", "Burnside_ScreenDoor2337", "Burnside_Matador2424", "Burnside_Tusk2448", "Burnside_Signage", "Burnside_Interior", "Burnside_Site"),
        rings={"1N1E35DA-19900-B1": RING_H, "1N1E35DA-19200-B1": RING_S, "1N1E36CC-21100-B1": RING_M, "1N1E36CC-20900-B1": RING_T, "1N1E36CC-21000-B1": RING_TP},
        cuts={"1N1E35DA-19900-B1": (-1643.8, -1399.7, 53.2, 27.8), "1N1E35DA-19200-B1": (-1518.9, -1396.6, 13.3, 24.6), "1N1E36CC-21100-B1": (-1485.6, -1347.9, 45.3, 28.15), "1N1E36CC-20900-B1": (-1425.95, -1347.9, 31.5, 27.91), "1N1E36CC-21000-B1": (-1431.5, -1347.3, 5.65, 9.8)},
        obbs=[(-1617.2, -1385.8), (-1512.2, -1384.3), (-1462.9, -1333.6), (-1410.4, -1333.7), (-1428.4, -1342.4)],
        doors=[("Heart Coffee", HF.xz(10.76, 1.25), HF.xz(10.76, -1.6), F_H), ("the Pix-O-Matic carport", PF.xz(6.1, 1.85), PF.xz(6.1, -3.5), F_P), ("Screen Door", SF.xz(10.45, .5), SF.xz(10.45, -2.3), F_S), ("The Matador", ME.xz(sum(M_DOOR) / 2, 1.55), ME.xz(sum(M_DOOR) / 2, -2.2), F_M), ("Tusk", TN.xz(sum(T_DOOR) / 2, 1.15), TN.xz(sum(T_DOOR) / 2, -2.2), F_T)],
        rooms=[(-1634.1, -1623.7, -1381.8, -1372.9, F_H), (-1614.5, -1607.6, -1383.3, -1378.0, F_P), (-1517.9, -1506.6, -1383.3, -1372.8, F_S), (-1458.2, -1441.1, -1347.0, -1331.1, F_M), (-1425.5, -1416.7, -1347.0, -1333.7, F_T)],
        walks=[(-1642.8, -1370.55, -1591.6, -1370.55), (-1518.0, -1369.55, -1506.0, -1369.55), (-1484.5, -1348.95, -1395.3, -1348.75)],
        views=[("heart_and_pix", (-1612.5, F_H + 3.4, -1354.5), (-1617.5, F_H + 1.5, -1378.0), 20, 1.0), ("screen_door_dusk", (-1500.6, F_S + 1.9, -1364.2), (-1510.5, F_S + 2.0, -1374.5), 27, .10),
               ("matador_portal", (-1431.0, F_M + 2.1, -1355.6), (-1444.5, F_M + 2.5, -1345.5), 27, 1.0), ("tusk_front", (-1424.5, F_T + 2.2, -1361.5), (-1419.5, F_T + 2.5, -1346.0), 22, .10)]),
    "se28th": dict(
        glb="v16_hero_28th_kens_laurelhurst_mkt.glb", markers="SE28thLaurelhurst_Markers", build=build_se28th, top=8.0,
        objects=("SE28th_KensPizza304", "SE28th_Sunrose_CheeseCrack", "SE28th_Signage", "SE28th_Interior", "SE28th_Site", "LaurelhurstMarket3155", "LaurelhurstMarket_Deck", "LaurelhurstMarket_Signage", "LaurelhurstMarket_Interior"),
        rings={"1N1E36CC-4100-B1": RING_K, "1N1E36CC-70000-B1": RING_U, "1N1E36CA-22400-B1": RING_L},
        cuts={"1N1E36CC-4100-B1": (-1162.3, -1111.4, 31.7, 16.2), "1N1E36CC-70000-B1": (-1160.8, -1350.2, 24.15, 62.6), "1N1E36CA-22400-B1": (-771.3, -1402.75, 19.9, 15.05)},
        obbs=[(-1146.4, -1103.3), (-1148.4, -1318.9), (-761.4, -1395.2)],
        doors=[("Ken's Artisan Pizza", KW.xz(sum(K_DOOR) / 2, .35), KW.xz(sum(K_DOOR) / 2, -2.6), F_K), ("Cheese & Crack", UW.xz(sum(C_DOOR) / 2, .55), UW.xz(sum(C_DOOR) / 2, -3.2), F_C), ("the Laurelhurst Market deck", (LM_IN[0], LM_IN[1] + .9), (LM_IN[0], -1385.0), F_L), ("Laurelhurst Market", LF.xz(sum(L_DOOR) / 2, 2.4), LF.xz(sum(L_DOOR) / 2, -2.0), F_L)],
        rooms=[(-1161.5, -1147.1, -1110.5, -1096.1, F_K), (-1158.3, -1152.5, -1317.8, -1308.0, F_C), (-767.4, -754.8, -1398.3, -1388.5, F_L), (DK[0], DK[1], DK[2], DK[3], F_L)],
        walks=[(-1161.2, -1112.9, -1131.6, -1112.9), (-770.4, -1369.25, -745.6, -1369.25)],
        views=[("kens_artisan_pizza", (-1171.5, F_K + 2.0, -1114.5), (-1160.5, F_K + 2.0, -1104.5), 25, 1.0), ("cheese_and_crack", (-1168.2, F_C + 2.0, -1302.5), (-1159.8, F_C + 2.3, -1312.5), 24, 1.0),
               ("sunrose_28th", (-1192.0, F_C + 12.0, -1289.0), (-1158.0, F_C + 6.0, -1320.0), 24, 1.0), ("laurelhurst_market", (-777.5, F_L + 1.6, -1355.5), (-762.5, F_L + 1.5, -1378.5), 23, 1.0)])}
SITE, SITE_KEY = {}, ""


def site_path():
    return OUT_DIR / SITE["glb"]


def build(key):
    """Start from nothing, then build one of the two GLBs in memory."""
    global SITE, SITE_KEY
    SITE, SITE_KEY = SITES[key], key; BUCKETS.clear(); MARK.clear(); RNG.seed(2211); REGIONS.clear()
    for reg, src, m in ((IREG, SITE_IREG[key], "BR_Interior"), (SREG, SITE_SREG[key], "BR_Signage")): reg.clear(); reg.update(src); REGIONS.update({k: (m, r) for k, r in reg.items()})
    REGIONS.update({k: ("BR_DecalCutouts", r) for k, r in CREG.items()}); SITE["build"](); clean(); return check_geometry()


# ------------------------------------------------------------------------------------------------ checks
def check_geometry():
    """Everything that can be proved without Blender. Returns the triangle count."""
    tris, stats, mats = 0, {}, {}; lo, hi = np.full(3, 1e9), np.full(3, -1e9)
    for m, regs in (("BR_Interior", IREG), ("BR_Signage", SREG), ("BR_DecalCutouts", CREG)):         # pictures must not overlap each other
        seen = np.zeros((N // 16, N // 16), int)
        for n, (x, y, w, h) in regs.items(): assert not any(q % 16 for q in (x, y, w, h)) and x + w <= N and y + h <= (SW_Y if m == "BR_Signage" else N) and (m != "BR_Interior" or y >= 512), n; seen[y // 16:(y + h) // 16, x // 16:(x + w) // 16] += 1
        assert seen.max() == 1, f"{m} pictures overlap"
    for (o, m), b in BUCKETS.items():
        v = np.array(b.v); assert np.isfinite(v).all() and np.isfinite(np.array(b.uv)).all(), (o, m); assert len(b.v) == len(b.uv) == len(b.c) and len(b.f) == len(b.s), (o, m)
        t = sum(len(f) - 2 for f in b.f); tris += t; stats[o] = stats.get(o, 0) + t; mats[m] = mats.get(m, 0) + t; lo, hi = np.minimum(lo, v.min(0)), np.maximum(hi, v.max(0)); assert min(np.linalg.norm(normal([v[i] for i in f])) for f in b.f) > 1e-7, (o, m, "degenerate face")
        assert len({tuple(sorted(tuple(v[i].round(5)) for i in f)) + tuple(np.sign(normal([v[i] for i in f]).round(7))) for f in b.f}) == len(b.f), (o, m, "duplicate face")
        if m != "BR_Brick": vv = np.array(b.uv)[:, 1]; assert vv.min() >= 0 and vv.max() <= 1, (o, m, "v leaves the sheet")
    print(f"=== {SITE_KEY}: {SITE['glb']}"); print("triangles", stats, "total", tris); print("by material", mats); kinds = {k: sum(m[0].startswith(k) for m in MARK) for k in KINDS}; print("markers", len(MARK), kinds); print("bounds min", lo.round(3).tolist(), "max", hi.round(3).tolist())
    for k, R in SITE["rings"].items(): print(f"  {k}: lowest grade {dem_min(R):.2f}")
    print("shell_cuts: [" + ", ".join(f"Rect2({', '.join(f'{q:g}' for q in r)})" for r in SITE["cuts"].values()) + "]"); print("old_obbs: [" + ", ".join(f"Vector2({a}, {b})" for a, b in SITE["obbs"]) + "]")
    if "--loose" not in ARGS: assert MIN_TRIS <= tris <= MAX_TRIS, f"{tris} triangles"
    assert set(stats) == set(SITE["objects"]) and set(mats) == set(MATS), (stats, mats); assert sum(kinds.values()) == len(MARK) and all(kinds[k] >= v for k, v in KINDS.items()), kinds
    check_bounds(lo, hi); check_foundations(); check_markers(); check_shell_cuts(); return tris


def check_bounds(lo, hi):
    """Walls stay on the surveys; only awnings, signs, balconies and sidewalk paving may reach past them."""
    P = np.array([p for R in SITE["rings"].values() for p in R]); a, b = P.min(0), P.max(0); d = (2.2, 7.1, 1.6, 22.0) if SITE_KEY == "se28th" else (1.6, 1.6, 1.6, 4.0)
    assert a[0] - d[0] <= lo[0] <= a[0] + .1 and b[0] - .1 <= hi[0] <= b[0] + d[1] and a[1] - d[2] <= lo[2] <= a[1] + .1 and b[1] - .1 <= hi[2] <= b[1] + d[3], (lo, hi, a, b)
    low = min(dem_min(R) for R in SITE["rings"].values()); assert low - 1.45 <= lo[1] <= low - 1.20, (lo[1], low)
    for (x, z, w, h), nm in (((-1161, -1437, 51, 67), "Whole Foods"), ((-1196, -1428, 21, 56), "Laurelhurst Theater"), ((-771, -1348, 31, 26), "Music Millennium"), ((-1e4, -1005, 2e4, 33), "the Goodfoot block")):        # other agents' heroes
        for bk in BUCKETS.values(): v = np.array(bk.v); assert not ((v[:, 0] > x) & (v[:, 0] < x + w) & (v[:, 2] > z) & (v[:, 2] < z + h)).any(), nm
    print("clear of Whole Foods, Laurelhurst Theater, Music Millennium and Goodfoot")


def check_foundations():
    """Under every street-facing ring edge there is skirt at least 1.20 m below the lowest grade; no terrain pokes through a floor; no wall stands in the road."""
    V_ = np.concatenate([np.array(b.v) for b in BUCKETS.values()])
    for k, R in SITE["rings"].items():
        if k == "1N1E36CC-21000-B1": continue           # an open patio has no foundation
        x0, x1, z0, z1 = min(p[0] for p in R), max(p[0] for p in R), min(p[1] for p in R), max(p[1] for p in R); m = V_[(V_[:, 0] > x0 - .1) & (V_[:, 0] < x1 + .1) & (V_[:, 2] > z0 - .1) & (V_[:, 2] < z1 + .1), 1].min(); print(f"  {k}: foundation {dem_min(R) - m:.2f} m below grade"); assert dem_min(R) - m >= 1.20, k
    for x0, x1, z0, z1, f in SITE["rooms"]: top = max(dem(x, z) for x in np.linspace(x0, x1, 12) for z in np.linspace(z0, z1, 12)); assert top < f - .01, f"terrain at {top:.2f} breaks through the floor at {f}"
    low = V_[(V_[:, 1] < np.array([dem(x, z) for x, z in V_[:, [0, 2]]]) + 2.2)]                       # nothing below head height may stand on a roadway
    roads = ((-1700, -1300, KERB_N + .02, KERB_S - .02), (-900, -700, -1368.28, -1350)) if SITE_KEY == "burnside24" else ((-900, -700, -1368.28, -1350), (-1200, -1161.77, -1351, -1280), (-1200, -1165.4, -1120, -1090), (-1200, -1120, -1118, -1113.62))
    for x0, x1, z0, z1 in roads: q = low[(low[:, 0] > x0) & (low[:, 0] < x1) & (low[:, 2] > z0) & (low[:, 2] < z1)]; assert not len(q), ("in the road", q[:3])
    print("no road overlap below 2.2 m")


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
    hits = lambda x, y, z, r, kinds: [(n, p) for n, p, R, s in MARK if n.startswith(kinds) and (lambda l: l[0] < r and l[1] < .6 and l[2] < r)(np.abs(R.T @ (V(x, y + 1.0, z) - np.array(p))) - np.array(s) / 2)]
    for name, a, b, f in SITE["doors"]:                 # a walker 1.7 m tall going in from the sidewalk
        last = None
        for t in np.linspace(0, 1, 60):
            x, z = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t; y = ground(x, z, f); assert y > -1e8, f"{name}: no floor at {x:.2f}, {z:.2f}"; last = y if last is None else last; assert abs(y - last) < .09, f"{name}: step of {y - last:.3f} m at {x:.2f}, {z:.2f}"; last = y; h = hits(x, y, z, .25, ("BOX_", "PROP_")); assert not h, f"{h} blocks {name} at {x:.2f}, {z:.2f}"
        assert abs(last - f) < .03, f"{name}: ends {last - f:+.3f} m off the floor"
    for x0, z0, x1, z1 in SITE["walks"]:
        for t in np.linspace(0, 1, int(math.hypot(x1 - x0, z1 - z0) / .2)): x, z = x0 + (x1 - x0) * t, z0 + (z1 - z0) * t; h = hits(x, walk(x, z), z, .28, ("BOX_", "PROP_", "POLE_")); assert not h, f"{h} blocks the sidewalk at {x:.1f}, {z:.1f}"
    print(f"{len(SITE['doors'])} entrances walked, {len(SITE['walks'])} sidewalks clear")


def check_shell_cuts():
    """Each rectangle covers its own survey footprint and keeps clear of every other surveyed building (the surveys themselves overlap by up to 14 cm on two back lot lines, hence the .15); each old collider centre is inside one."""
    for i, (x, z, w, d) in SITE["cuts"].items():
        assert all(x < a < x + w and z < b < z + d for a, b in SITE["rings"][i]), i
        for o, ring in OTHERS: assert o == i or not any(x + .15 < a + (c - a) * t < x + w - .15 and z + .15 < b + (e - b) * t < z + d - .15 for (a, b), (c, e) in zip(ring, ring[1:]) for t in np.linspace(0, 1, 41)), f"shell_cut {i} reaches {o}"
    for a, b in SITE["obbs"]: assert any(x < a < x + w and z < b < z + d for x, z, w, d in SITE["cuts"].values()), (a, b)
    print(f"{len(SITE['cuts'])} shell cuts cover their buildings and clear every neighbour (.15 m tolerance)")


def verify_glb(path):
    data = path.read_bytes(); n = struct.unpack_from("<I", data, 12)[0]; g = json.loads(data[20:20 + n]); blob = data[28 + n:]; tris, lo, hi = 0, np.full(3, 1e9), np.full(3, -1e9); names = {q["name"]: q for q in g["nodes"]}
    for q in (*SITE["objects"], SITE["markers"]): assert q in names, f"missing node {q}"
    for q in SITE["objects"]: assert not any(k in names[q] for k in ("translation", "rotation", "scale", "matrix")), f"{q} is not at the origin"
    kids = [g["nodes"][i]["name"] for i in names[SITE["markers"]]["children"]]; assert len(kids) == len(MARK) and all(sum(k.startswith(p) for k in kids) >= v for p, v in KINDS.items())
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
    alpha = g["textures"][mats[CUTOUT]["pbrMetallicRoughness"]["baseColorTexture"]["index"]]["source"]; assert len(g["images"]) == 19, len(g["images"]); tmp = Path(tempfile.mkdtemp(prefix="burnrow_verify_"))
    try:
        for i, im in enumerate(g["images"]):
            bv = g["bufferViews"][im["bufferView"]]; raw = blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]; assert raw[:8] == b"\x89PNG\r\n\x1a\n", im.get("name"); assert i != alpha or raw[25] == 6, "the cutout sheet lost its alpha"
            p = tmp / f"{i}.png"; p.write_bytes(raw); q = bpy.data.images.load(str(p)); q.colorspace_settings.name = "Non-Color"; a = np.empty(len(q.pixels), np.float32); q.pixels.foreach_get(a); a = a.reshape(-1, q.channels)[:, :3]
            print(f"  PNG {im.get('name', i):<28} {q.size[0]}x{q.size[1]}  max {a.max() * 255:.0f}  mean {a.mean() * 255:.0f}  {len(raw) / 1e6:.2f} MB"); assert tuple(q.size) == (N, N) and a.max() > .5 and a.std() > .005, f"{im.get('name')} is black, flat or the wrong size"; bpy.data.images.remove(q)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    print(f"RESULT {path.name}: {tris} tris, {len(mats)} materials, {len(g['images'])} PNGs, {len(kids)} markers, {len(data) / 1e6:.1f} MB, bounds {lo.round(2)} .. {hi.round(2)}")


# ------------------------------------------------------------------------------------------------ inspection sheet
STUDIO = {"Street": (.065, .065, .07), "Sidewalk": (.34, .33, .31), "Yard": (.10, .13, .06)}


def studio_ground():
    """Streets, walks and yards for the render only: quads draped on the DEM."""
    out = []; cut = lambda a, b, s: np.linspace(a, b, max(2, int(abs(b - a) / s) + 1))
    A = [("Street", -1680, -1360, KERB_N, KERB_S, -.10), ("Yard", -1680, -1360, -1410, KERB_N, -.14), ("Yard", -1680, -1360, KERB_S, -1305, -.14)] if SITE_KEY == "burnside24" else \
        [("Street", -1200, -1164.9, -1365, -1085, -.10), ("Street", -1164.9, -1120, -1121, -1113.6, -.10), ("Sidewalk", -1164.9, -1161.62, -1350, -1285, WALK), ("Sidewalk", -1164.9, -1161.8, -1113.6, -1085, .15), ("Yard", -1161.6, -1120, -1113.6, -1085, -.14), ("Yard", -1161.6, -1125, -1350, -1285, -.14), ("Street", -800, -730, -1368.3, -1352, -.10), ("Yard", -800, -730, -1415, -1368.3, -.14), ("Yard", -800, -730, -1352, -1340, -.14)]
    for name, x0, x1, z0, z1, lift in A:
        xs, zs = cut(x0, x1, 5), cut(z0, z1, 5); out += [(name, [(x, dem(x, z) + lift, z) for x, z in ((a, d), (b, d), (b, c), (a, c))]) for a, b in zip(xs, xs[1:]) for c, d in zip(zs, zs[1:])]
    return out


def preview(out, tex, views=None, W=960, H=640):
    """Software z-buffer of the built mesh with its own textures: a look at the model without opening Blender."""
    out.mkdir(parents=True, exist_ok=True); lin = lambda a: np.where(a <= .04045, a / 12.92, ((a + .055) / 1.055) ** 2.4); T_ = {m: lin(t[0][..., :3]).astype(np.float32) for m, t in tex.items()}; E_ = {m: lin(t[3] if len(t) > 3 else t[1]).astype(np.float32) for m, t in tex.items() if len(t) > 3 or m == CUTOUT}; A_ = tex[CUTOUT][0][..., 3]; tiles = []; F = []
    for (o, m), b in BUCKETS.items():
        v, uv, c = np.array(b.v), np.array(b.uv), np.array(b.c)[:, :3]
        for f in b.f: F += [(m, v[[f[0], f[k], f[k + 1]]], uv[[f[0], f[k], f[k + 1]]], c[[f[0], f[k], f[k + 1]]]) for k in range(1, len(f) - 1)]
    for n, q in studio_ground(): q = np.array(q); F += [(n, q[[0, 1, 2]], None, None), (n, q[[0, 2, 3]], None, None)]
    F.sort(key=lambda t: t[0] in GLASS); sun = unit(V(-.45, .70, .60))
    for name, eye, to, lens, day in views or SITE["views"]:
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
                if m in GLASS: k_ = .16 if m == "BR_GlassClear" else .30; sub[M] = sub[M] * (1 - k_) + np.array([.10, .13, .16]) * k_ * (1 if day > .5 else .2); continue
                if m in STUDIO: col = np.array(STUDIO[m]) * L
                else:
                    iu, iv = (np.floor(at[:, 0] * N).astype(int)) % N, np.clip(((1 - at[:, 1]) * N).astype(int), 0, N - 1) if m != "BR_Brick" else (np.floor((1 - at[:, 1]) * N).astype(int)) % N; col = T_[m][iv, iu] * at[:, 2:5] * L + (E_[m][iv, iu] * (1.1 if day > .5 else 1.5) * (.16 if m == CUTOUT else 1) if m in E_ else 0)
                    if m == CUTOUT: K = A_[iv, iu] > CUTOFF; j = np.argwhere(M)[K]; sub[j[:, 0], j[:, 1]] = col[K]; zb[y0 + j[:, 0], x0 + j[:, 1]] = z[M][K]; continue
                sub[M] = col; zb[y0:y1, x0:x1][M] = z[M]
        s = np.clip(img * (1 if day > .5 else 1.25), 0, None); s = s * (1 + s / 4) / (1 + s) * 1.25; s = np.where(s <= .0031308, s * 12.92, 1.055 * np.clip(s, 1e-9, None) ** (1 / 2.4) - .055); write_png(out / f"{name}.png", s); tiles.append(s)
    if len(tiles) == 4: write_png(out / "sheet.png", np.vstack([np.hstack(tiles[:2]), np.hstack(tiles[2:])]))
    print(f"software preview: {out}")


def render_sheet(out):
    """Re-import the exported file into an empty scene and render what the game will get."""
    bpy.ops.wm.read_factory_settings(use_empty=True); bpy.ops.import_scene.gltf(filepath=str(site_path())); out.mkdir(parents=True, exist_ok=True); sc = bpy.context.scene; B = lambda p: Vector((p[0], -p[2], p[1]))
    for name, c in STUDIO.items():
        Q = [q for n, q in studio_ground() if n == name]; me = bpy.data.meshes.new(name); me.from_pydata([B(p) for q in Q for p in q], [], [tuple(range(4 * i, 4 * i + 4)) for i in range(len(Q))]); m = bpy.data.materials.new(name); m.use_nodes = True
        m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (*c, 1); m.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = .9; me.materials.append(m); sc.collection.objects.link(bpy.data.objects.new(name, me))
    w = bpy.data.worlds.new("Sky"); w.use_nodes = True; bg = w.node_tree.nodes["Background"]; sc.world = w; sun = bpy.data.lights.new("Sun", "SUN"); sun.color = (1, .94, .85); sun.angle = math.radians(2); so = bpy.data.objects.new("Sun", sun); sc.collection.objects.link(so)
    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam")); cam.data.clip_end = 500; sc.collection.objects.link(cam); sc.camera = cam; sc.render.engine = "CYCLES"; sc.cycles.samples = 64; sc.cycles.use_denoising = True; sc.cycles.transparent_max_bounces = 16
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 960, 640, 100; sc.render.image_settings.file_format = "PNG"; sc.view_settings.view_transform = "AgX"; tiles = []
    for name, at, to, lens, day in SITE["views"]:
        cam.location = B(at); cam.rotation_euler = (B(to) - B(at)).to_track_quat("-Z", "Y").to_euler(); cam.data.lens = lens
        so.rotation_euler = Vector(B((.45, -.70, -.60))).to_track_quat("-Z", "Y").to_euler(); sun.energy = 3.4 if day > .5 else 0.0; bg.inputs[0].default_value = (.42, .55, .78, 1) if day > .5 else (.16, .20, .42, 1); bg.inputs[1].default_value = .9 if day > .5 else .35
        p = out / f"{name}.png"; sc.render.filepath = str(p); bpy.ops.render.render(write_still=True); im = bpy.data.images.load(str(p)); a = np.empty(len(im.pixels), np.float32); im.pixels.foreach_get(a); tiles.append(a.reshape(im.size[1], im.size[0], im.channels)[::-1, :, :3].copy()); bpy.data.images.remove(im)
    write_png(out / "sheet.png", np.vstack([np.hstack(tiles[:2]), np.hstack(tiles[2:])])); print(f"inspection sheet: {out / 'sheet.png'} (1920x1280)")


def main():
    only = arg("--only", None, str); keys = [only] if only else list(SITES)
    if only and only not in SITES: sys.exit(f"--only takes one of {', '.join(SITES)}")
    if "--dry-run" in ARGS:
        for key in keys:
            build(key); keep = arg("--textures")
            if "--geometry" in ARGS: continue
            tex = textures()
            for name, t in tex.items():
                for k, a in zip(("albedo", "emission") if name == CUTOUT else ("albedo", "normal", "orm", "emission"), t):
                    assert a.shape[:2] == (N, N) and a.shape[2] == (4 if name == CUTOUT and k == "albedo" else 3) and np.isfinite(a).all() and a[..., :3].max() > .5 and a.std() > .005, (name, k, a.max()); print(f"  {name}_{k:<9} {a.shape[1]}x{a.shape[0]}x{a.shape[2]}  max {a.max():.2f} mean {a.mean():.2f}")
                    if keep: (keep / key).mkdir(parents=True, exist_ok=True); write_png(keep / key / f"{name}_{k}.png", a)
            if arg("--preview"): preview(arg("--preview") / key, tex)
        print("DRY RUN OK: nothing exported"); return
    if bpy is None: sys.exit("run this inside Blender, or pass --dry-run")
    for key in keys:
        bpy.ops.wm.read_factory_settings(use_empty=True); build(key); tmp = Path(tempfile.mkdtemp(prefix="burnrow_tex_")); out = site_path()
        try:
            to_objects(make_materials(tmp, textures())); out.parent.mkdir(parents=True, exist_ok=True)
            bpy.ops.export_scene.gltf(filepath=str(out), export_format="GLB", export_yup=True, export_apply=False, export_image_format="AUTO", export_tangents=True, export_vertex_color="ACTIVE", export_all_vertex_colors=False, export_animations=False, export_cameras=False, export_lights=False)
            patch_glb(out); verify_glb(out)
        finally: shutil.rmtree(tmp, ignore_errors=True)
        if RENDER: render_sheet(RENDER.parent / f"{RENDER.name}_{key}")


if __name__ == "__main__":
    main()


