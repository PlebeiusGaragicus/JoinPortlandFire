#!/usr/bin/env python3
"""
V16  NE GLISAN + EAST BURNSIDE  (Shell / Jacksons and 76 / KC's Mini Mart;  Tabor Tavern and QFC)
--------------------------------------------------------------------------------------------------
Blender --background --python-exit-code 1 --python scripts/build_v16_hero_glisan_east_burnside.py [-- --render /tmp/v16_hero_geb]
python3 scripts/build_v16_hero_glisan_east_burnside.py --dry-run     geometry, bounds, budget and marker checks; plain Python, writes nothing
<python with numpy> ... --dry-run --textures                         also draws every 2048 px sheet and checks it
Options: --only glisan_gas|east_burnside   --out-dir DIR   --render PREFIX (writes PREFIX_0.png ... and PREFIX_sheet.png)

  glisan_gas      v16_hero_gas_glisan_pair.glb       GasGlisanPair_Markers
                  Shell & Jacksons  5820 NE Glisan St   1N2E31DA-9900-B1 canopy, 1N2E31DA-9800-B1 store
                  76 & KC's         6007 NE Glisan St   1N2E31AD-9800-B1 canopy, 1N2E31AD-9800-B2 store
  east_burnside   v16_hero_east_burnside_tabor.glb   EastBurnsideTabor_Markers
                  Tabor Tavern      5325 E Burnside St  1N2E31DB-16100-B1
                  QFC               5544 E Burnside St  OSM way 219431903 (see below)

Sources (looked at, not invented)
  data/buildings.geojson              the five county footprints, read at run time; lidar MAX / AVG heights
  data/osm_parking_and_pois.json      QFC outline, way 219431903
  godot_sim/data/sim_runtime.json     the DEM every slab, step and foundation is set on
  data/osm_fma9.json                  covered pump lanes at both stations: they run east-west, so the islands do too
  PortlandMaps Winter + Summer 2024 orthos   canopy purlins (one column line at Shell, two at 76), pump-bollard positions, tank pads, beds, stall lines,
                                      sign positions and angles, every roof: plant, ducts, the QFC parapet returns, arcade, dock block and clipped corner
  Tabor Tavern   The Southeast Examiner, April 2013, and thebeerchaser.com, April 2023: street, patio, west wall, bar and chalkboard photographs
  QFC            customer photographs on restaurantguru.com: day, dusk and night fronts, pylon sign, tills

Where the brief and the evidence disagree
  * QFC is not in data/buildings.geojson. The only county outline at 5512-5544 E Burnside (1N2E31DC-1000-B1, X 1165..1229, Z -1290..-1275) is the
    shop row behind the car park and is left alone. OSM has the supermarket at X 1222.0..1272.8, Z -1350.8..-1286.1; its front faces west.
  * Tabor Tavern is not brick. The photographs show olive painted block, an olive boarded front, dark brown trim and an orange-red shingle mansard.
    The timber is inside: barn-board bar front and wainscot, live-edge bar top, lit back bar.
  * The county gives the tavern front at Z -1371.7 for 12.5 m; the photographs show that is the mansard, with the glass line behind it at Z -1373.1.
Not photographed, modelled from the orthos and brand standards: both stations' elevations, interiors and fuel prices, the QFC rear and side walls.
The V15 car-park mesh already draws the QFC lot, so only the row along the arcade is laid again, with the stalls and hatching the ortho shows.

Landmark controller entries (x, z, width, depth)
  glisan_gas     shell_cuts (1437.6,-1750.2,9.8,16.3) (1425.0,-1730.4,22.1,13.8) (1592.5,-1792.5,15.2,17.6) (1591.5,-1803.9,18.9,11.6)
                 old_obbs   (1442.5,-1742.1) (1436.0,-1723.4) (1600.1,-1783.7) (1601.0,-1798.1)
  east_burnside  shell_cuts (1084.6,-1386.0,19.6,15.0) (1221.6,-1351.2,51.6,65.5)      old_obbs (1094.2,-1378.5); QFC never had a box

Authored in Godot world metres (x east, y up, z south), exported 1:1, mounts at Vector3.ZERO.
Markers: BOX_ walls, FLOOR_ slabs, RAMP_ / SILL_ doors, BOLLARD_ / POLE_ cylinders, PROP_ / CORRAL_ furniture (scale = size).
"""
import json
import math
import random
import shutil
import struct
import sys
import tempfile
import zlib
from pathlib import Path

sys.dont_write_bytecode = True
try:
    import numpy as np
except ImportError:                                    # --dry-run needs no NumPy
    np = None
try:
    import bpy
    from mathutils import Matrix, Vector
except ImportError:
    bpy = None

ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]


def arg(flag, default=None):
    if flag not in ARGS: return default
    k = ARGS.index(flag) + 1
    if k >= len(ARGS) or ARGS[k].startswith("--"): sys.exit(f"{flag} needs a value")
    return ARGS[k]


ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = Path(arg("--out-dir", ROOT / "godot_sim" / "assets_v4"))
N = 2048                                               # every texture is N x N
MIN_TRIS, MAX_TRIS = 13000, 16500
LOT = 0.10                                             # private paving lift over the DEM
BURY = 1.25                                            # foundations go this far under the lowest ground at the walls
SHELL_C, SHELL_S, G76_C, G76_S, TAVERN = "1N2E31DA-9900-B1", "1N2E31DA-9800-B1", "1N2E31AD-9800-B1", "1N2E31AD-9800-B2", "1N2E31DB-16100-B1"
QFC = "w219431903"
# allow: boxes (x0, x1, z0, z1) that hold every vertex. Kerb lines read off the ortho: Glisan south side Z -1754.6, north side Z -1769.2,
# NE 58th X 1416, NE 60th X 1574.4, Burnside north side Z -1368.7, south side Z -1353.5.
SITES = {
    "glisan_gas": {"glb": "v16_hero_gas_glisan_pair.glb", "pre": "GLISAN", "markers": "GasGlisanPair_Markers", "ids": (SHELL_C, SHELL_S, G76_C, G76_S),
                   "survey": {SHELL_C: (1438.3, 1446.7, -1749.5, -1734.6), SHELL_S: (1425.7, 1446.4, -1729.7, -1717.3), G76_C: (1593.2, 1607.0, -1791.8, -1775.6), G76_S: (1592.2, 1609.7, -1803.2, -1793.0)},
                   "allow": ((1420.1, 1464.6, -1750.5, -1716.2), (1577.0, 1620.8, -1804.6, -1773.9))},
    "east_burnside": {"glb": "v16_hero_east_burnside_tabor.glb", "pre": "EBT", "markers": "EastBurnsideTabor_Markers", "ids": (TAVERN, QFC),
                      "survey": {TAVERN: (1085.2, 1103.4, -1385.3, -1371.7), QFC: (1222.0, 1272.8, -1350.8, -1286.1)},
                      "allow": ((1082.3, 1104.0, -1386.0, -1369.1), (1206.0, 1273.4, -1351.6, -1285.2))},
}
LOTS = {"shell": (1420.2, 1464.45, -1750.35, -1716.4), "g76": (1577.2, 1620.6, -1804.45, -1774.05)}

# ------------------------------------------------------------------------------------------------ survey data
LAT0, LON0 = 45.510639853548, -122.62234398286         # Station 9; same formula as LocalProjection in scripts/geo_utils.py
_r = math.radians(LAT0)
KX = 111412.84 * math.cos(_r) - 93.5 * math.cos(3 * _r)
KY = 111132.92 - 559.82 * math.cos(2 * _r) + 1.175 * math.cos(4 * _r)
_rt = json.loads((ROOT / "godot_sim/data/sim_runtime.json").read_text())["dem"]
_H, _NX, _NY = _rt["heights"], _rt["nx"], _rt["ny"]
if isinstance(_H[0], list): _H = [v for r in _H for v in r]
_DX, _DZ = (_rt["xmax"] - _rt["xmin"]) / (_NX - 1), (_rt["ymax"] - _rt["ymin"]) / (_NY - 1)


def dem(x, z):
    """Same bilinear sample as WorldData._sample_dem()."""
    fx, fy = (x - _rt["xmin"]) / _DX, (-z - _rt["ymin"]) / _DZ
    i, j = max(0, min(_NX - 2, int(fx))), max(0, min(_NY - 2, int(fy))); a, b = fx - i, fy - j; h = lambda p, q: _H[q * _NX + p]
    return (h(i, j) * (1 - a) + h(i + 1, j) * a) * (1 - b) + (h(i, j + 1) * (1 - a) + h(i + 1, j + 1) * a) * b


def ly(x, z):
    return dem(x, z) + LOT


def load_footprints():
    """County outlines with lidar heights in metres, plus the OSM outline of the supermarket (already in Godot metres)."""
    want = {b for s in SITES.values() for b in s["ids"]}; out = {}
    for f in json.loads((ROOT / "data/buildings.geojson").read_text())["features"]:
        p = f["properties"]
        if p.get("BLDG_ID") in want:
            ring = [((c[0] - LON0) * KX, -(c[1] - LAT0) * KY) for c in f["geometry"]["coordinates"][0]][:-1]
            out[p["BLDG_ID"]] = {"ring": ring, "surf": p["SURF_ELEV"] * .3048, "max": p["MAX_HEIGHT"] * .3048, "avg": p["AVG_HEIGHT"] * .3048}
    for p in json.loads((ROOT / "data/osm_parking_and_pois.json").read_text())["pois"]:
        if p["id"] == QFC: out[QFC] = {"ring": [tuple(q) for q in p["polygon"]]}
    assert set(out) == want, want - set(out); return out


FOOT = load_footprints()


# ------------------------------------------------------------------------------------------------ colours and vectors
def srgb(r, g, b):
    f = lambda c: (c / 255.0) / 12.92 if c <= 10.31 else ((c / 255.0 + 0.055) / 1.055) ** 2.4
    return (f(r), f(g), f(b), 1.0)


WHITE, OFFW, CREAM = (1.0, 1.0, 1.0, 1.0), srgb(238, 238, 234), srgb(226, 216, 192)
BLACK, CHAR, DARK, STEELG = srgb(28, 29, 32), srgb(64, 66, 72), srgb(46, 48, 54), srgb(150, 154, 160)
ALU, CHROME, GALV = srgb(196, 199, 203), srgb(232, 234, 238), srgb(172, 176, 180)
SAFETY, YLINE, WLINE = srgb(246, 198, 32), srgb(236, 186, 60), srgb(240, 240, 236)
S_YEL, S_RED, S_GREY = srgb(252, 206, 20), srgb(214, 32, 36), srgb(112, 116, 122)
O_76, O_RED, O_NAVY = srgb(244, 96, 24), srgb(206, 40, 36), srgb(22, 42, 92)
GREEN, GREEN2, GRASS = srgb(96, 158, 82), srgb(136, 182, 96), srgb(132, 178, 92)
OLIVE, OLIVE2, BROWN, TILE, FIRWOOD = srgb(128, 120, 84), srgb(148, 136, 92), srgb(72, 50, 38), srgb(204, 110, 82), srgb(206, 128, 68)          # tavern block, boarded front, trim, mansard, doors
TERRA, BUTTER, OAK, BARN = srgb(190, 106, 74), srgb(238, 220, 172), srgb(196, 128, 76), srgb(190, 180, 170)                                      # tavern inside
PUTTY, PUTTY2, QGREEN, QYEL, QBLUE = srgb(206, 192, 176), srgb(190, 172, 152), srgb(52, 70, 62), srgb(252, 208, 30), srgb(34, 58, 140)           # QFC

UP = (0.0, 1.0, 0.0)


def add(a, b): return (a[0] + b[0], a[1] + b[1], a[2] + b[2])
def sub(a, b): return (a[0] - b[0], a[1] - b[1], a[2] - b[2])
def sc(a, k): return (a[0] * k, a[1] * k, a[2] * k)
def dot(a, b): return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
def cross(a, b): return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
def norm(a): return math.sqrt(dot(a, a))
def unit(a): return sc(a, 1 / max(norm(a), 1e-9))
def comb(o, *kv):
    for k, v in kv: o = add(o, sc(v, k))
    return o


def tint(c, k):
    return (c[0] * k, c[1] * k, c[2] * k, c[3])


def yaw(t):
    """Columns of a turn about y: local x, y, z."""
    c, s = math.cos(t), math.sin(t); return ((c, 0, -s), UP, (s, 0, c))


AXES = ((1.0, 0, 0), UP, (0, 0, 1.0))


# ------------------------------------------------------------------------------------------------ texture sheets
# Two band sheets. Each band runs the full width and repeats along u. name: (pixel rows, metres tall, metres wide, repeats upwards)
WALLS = {"ASPH": (512, 3.0, 12.0, True), "PADS": (256, 3.0, 12.0, True), "CMU": (384, 2.4, 12.8, True), "STUCCO": (256, 4.0, 16.0, True), "SHINGLE": (256, 1.6, 12.8, True), "PLANK": (384, 2.4, 12.8, True)}
TRIM = {"PANEL": (128, .9, 14.4, False), "SOFFIT": (192, 2.4, 25.6, True), "CONC": (192, 1.5, 16.0, True), "PAINT": (64, .5, 16.0, False), "METAL": (64, .5, 16.0, False), "STEEL": (64, .5, 16.0, False), "RUBBER": (32, .1, 6.4, False),
        "FLOOR": (256, 2.4, 19.2, True), "DFLOOR": (128, 1.2, 19.2, True), "CEIL": (192, 2.4, 25.6, True), "INWALL": (128, 1.0, 16.0, False), "ROOF": (256, 4.0, 32.0, True), "DECK": (128, 1.5, 24.0, True), "SEAM": (64, .5, 12.8, False),
        "WOOD": (128, 1.0, 16.0, True), "BARK": (32, .25, 16.0, True)}
BANDS = dict(WALLS, **TRIM)


def _rows(bands):
    y, out = 0, {}
    for k, b in bands.items():
        out[k] = (y, y + b[0]); y += b[0]
    assert y == N, y
    return out


ROWS = dict(_rows(WALLS), **_rows(TRIM))
# Signage sheets: pixel rectangles (x, y, w, h), y down. "shell:" and "g76:" entries belong to one brand. NATIVE is the size a region is drawn at
# before it is averaged down into its rectangle.
REGIONS = {
    "glisan_gas": {
        "shell:PRICE": (0, 0, 320, 720), "g76:PRICE": (320, 0, 320, 720), "g76:BALL": (640, 0, 448, 448), "shell:PECTEN": (1088, 0, 192, 192), "NOSMOKE": (1280, 0, 256, 192),
        "shell:HEADER": (1088, 192, 448, 140), "g76:HEADER": (1088, 332, 448, 140), "shell:STORE": (640, 472, 800, 124), "g76:STORE": (640, 596, 800, 124),
        "CIGS": (1536, 0, 512, 262), "POST0": (1536, 262, 192, 229), "POST1": (1728, 262, 192, 229), "POST2": (1536, 491, 192, 229), "POST3": (1728, 491, 192, 229), "ATM": (1920, 262, 128, 180), "HOURS": (1920, 442, 128, 128), "ADA": (1920, 570, 128, 128),
        "shell:PUMP": (0, 720, 400, 640), "g76:PUMP": (400, 720, 400, 640), "COOLER": (800, 720, 1024, 512), "SHELF": (800, 1232, 1024, 256), "ICE": (1824, 720, 224, 240), "PROPANE": (1824, 960, 224, 221), "GRILLE": (1824, 1181, 192, 192),
        "shell:SKIRT": (0, 1360, 400, 128), "g76:SKIRT": (400, 1360, 400, 128), "OPEN": (0, 1488, 384, 160), "shell:CLEAR": (0, 1648, 384, 96), "g76:CLEAR": (0, 1744, 384, 96), "shell:NUM": (0, 1840, 384, 64), "g76:NUM": (0, 1904, 384, 64),
        "DELI": (384, 1488, 624, 128), "AIR": (384, 1616, 288, 224), "shell:FOODS": (1008, 1488, 1024, 160), "g76:FOODS": (1008, 1648, 1024, 160)},
    "east_burnside": {
        "QFCSIGN": (0, 0, 720, 520), "READER": (720, 0, 560, 300), "HOURS24": (720, 300, 560, 110), "PHARM": (720, 410, 560, 110), "SEAF": (1280, 0, 768, 230), "SBUX": (1280, 230, 768, 90), "BANNER": (1280, 320, 768, 200),
        "TTWALL": (0, 520, 1060, 510), "CHALK": (1060, 520, 860, 430), "HOURS": (1920, 520, 128, 128), "ADA": (1920, 648, 128, 128), "CLOCK": (1920, 776, 128, 128), "TV": (1920, 904, 128, 72),
        "ADDR": (1060, 950, 160, 64), "TILL": (1220, 950, 120, 80), "NUM": (1340, 950, 512, 64), "PRODUCE": (0, 1030, 1024, 384), "COOLER": (1024, 1030, 1024, 384), "SHELF": (0, 1414, 1024, 256),
        "BOTTLES": (1024, 1414, 640, 420), "AFRAME": (1664, 1414, 256, 384), "WIRE": (1920, 1414, 128, 124), "FAN": (1920, 1538, 128, 128), "GRILLE": (1920, 1666, 128, 128), "ICE": (1920, 1794, 128, 137),
        "TROLLEY": (0, 1670, 480, 300), "FLOWERS": (480, 1670, 544, 272), "DEPT": (1024, 1834, 896, 110)}}
NATIVE = {"shell:PRICE": (360, 812), "g76:PRICE": (360, 812), "g76:BALL": (512, 512), "shell:PECTEN": (512, 512), "shell:HEADER": (512, 160), "g76:HEADER": (512, 160), "shell:STORE": (1024, 160), "g76:STORE": (1024, 160), "CIGS": (624, 320),
          "POST0": (256, 320), "POST1": (256, 320), "POST2": (256, 320), "POST3": (256, 320), "ATM": (160, 224), "HOURS": (192, 192), "ADA": (192, 192), "ICE": (300, 320), "PROPANE": (324, 320), "GRILLE": (192, 192),
          "TTWALL": (1272, 612), "AFRAME": (320, 480), "WIRE": (192, 184), "FAN": (184, 184), "FLOWERS": (512, 256), "TILL": (192, 128), "DEPT": (1024, 120), "TV": (256, 144), "CLOCK": (256, 256), "BOTTLES": (900, 590)}
SWATCH = {n: i for i, n in enumerate(["white", "led", "warm", "red", "orange", "yellow", "green", "ice", "amber", "black", "sred", "navy", "offwhite", "cream", "qyel", "qblue", "dusk", "teal", "glow", "ember"])}
MATS = ("Walls", "TrimInterior", "Signage", "GlassClear")

# ------------------------------------------------------------------------------------------------ mesh buckets
SITE, BR, OBJ, REG, BUCKETS, MARK, DROPPED, RNG = None, "", "", {}, {}, [], 0, random.Random(9)


def begin(key):
    global SITE, REG, DROPPED, RNG
    SITE = key; REG = REGIONS[key]; brand(""); BUCKETS.clear(); MARK.clear(); DROPPED = 0; RNG = random.Random(sum(map(ord, key)) * 31)


def brand(b):
    """Which building the next parts belong to; also picks brand-specific signage."""
    global BR
    BR = b


def region(name):
    return REG.get(f"{BR}:{name}") or REG[name]


def aspect(name):
    """Width over height as drawn."""
    k = f"{BR}:{name}" if f"{BR}:{name}" in REG else name; w, h = NATIVE.get(k) or REG[k][2:]; return w / h


def part(name):
    global OBJ
    OBJ = f"{SITES[SITE]['pre']}_{ {'shell': 'Shell', 'g76': 'G76', 'tt': 'Tavern', 'qfc': 'QFC'}[BR] }_{name}"


class Bucket:
    def __init__(s): s.v, s.f, s.uv, s.c, s.s, s.seen = [], [], [], [], [], set()


def normal(p):
    """Newell normal; its length is twice the area."""
    x = y = z = 0.0
    for a, b in zip(p, list(p[1:]) + [p[0]]):
        c = cross(a, b); x += c[0]; y += c[1]; z += c[2]
    return (x, y, z)


def emit(mat, pts, uvs, col, faces=None, smooth=False):
    """Append polygons. Zero-area and duplicate faces are dropped here: Blender 5.3 crashes on them in from_pydata / tangent export."""
    global DROPPED
    b = BUCKETS.setdefault((OBJ, mat), Bucket()); i = len(b.v); pts = [tuple(map(float, p)) for p in pts]
    b.v += pts; b.uv += [tuple(map(float, q)) for q in uvs]; b.c += [tuple(col)] * len(pts) if isinstance(col[0], (int, float)) else [tuple(c) for c in col]
    for f in faces or [range(len(pts))]:               # fans, not n-gons: no tangents for n-gons
        f = tuple(f)
        for q in [f] if len(f) <= 4 else [(f[0], f[k], f[k + 1]) for k in range(1, len(f) - 1)]:
            P = [pts[k] for k in q]; key = [(round(p[0], 4), round(p[1], 4), round(p[2], 4)) for p in P]
            if len(q) == 4 and len(set(key)) == 3:     # quad with a collapsed edge
                keep = [k for k in range(4) if key[k] != key[k - 1]]; q = tuple(q[k] for k in keep); P = [P[k] for k in keep]; key = [key[k] for k in keep]
            n = normal(P); a = norm(n)
            if len(set(key)) < len(key) or a < 2e-6: DROPPED += 1; continue
            k = (frozenset(key), tuple(round(c / a, 1) + 0.0 for c in n))
            if k in b.seen: DROPPED += 1; continue
            b.seen.add(k); b.f.append(tuple(i + k for k in q)); b.s.append(smooth)


def _split(P, lo, hi):
    """Clip rows (xyz, rgba, u, t) to lo <= t <= hi."""
    for sgn, lim in ((1, lo), (-1, hi)):
        Q = []
        for i in range(len(P)):
            p, q = P[i], P[(i + 1) % len(P)]; a, b = sgn * (p[-1] - lim), sgn * (q[-1] - lim)
            if a >= 0: Q.append(p)
            if a * b < 0: k = a / (a - b); Q.append(tuple(m + (n - m) * k for m, n in zip(p, q)))
        P = Q
        if len(P) < 3: return []
    return P


def T(name, pts, col=WHITE, out=None, axis=None, tr=None):
    """Flat convex polygon in a trim band. out: a vector the visible side must face, otherwise counter-clockwise is trusted."""
    px, hm, wm, rep = BANDS[name]; y0, y1 = ROWS[name]; sheet_ = "Walls" if name in WALLS else "TrimInterior"; pts = [tuple(p) for p in pts]; n = normal(pts)
    if norm(n) < 2e-6: return
    flat = isinstance(col[0], (int, float))
    if out is not None and dot(n, out) < 0:
        pts.reverse(); n = sc(n, -1)
        if not flat: col = list(col)[::-1]
    n = unit(n)
    if axis is not None: s = unit(comb(axis, (-dot(axis, n), n)))
    elif abs(n[1]) > .8: s = (1.0, 0, 0)
    else: s = unit(cross(UP, n))
    t_ax = cross(n, s); S_ = [dot(p, s) / wm for p in pts]; off = math.floor(min(S_)); tt = [dot(p, t_ax) for p in pts]; cols = [col] * len(pts) if flat else col
    vv = lambda t: 1 - (y1 - 1.5 - min(max(t, 0), 1) * (y1 - y0 - 3)) / N
    if rep and tr is None:
        R = [tuple(p) + tuple(c) + (u - off, t / hm) for p, c, u, t in zip(pts, cols, S_, tt)]
        for k in range(math.floor(min(tt) / hm + 1e-6), math.ceil(max(tt) / hm - 1e-6)):
            P = _split(R, k, k + 1)
            if P: emit(sheet_, [a[:3] for a in P], [(a[7], vv(a[8] - k)) for a in P], [a[3:7] for a in P])
    else:
        lo, hi = min(tt), max(tt); a, b = tr or (0, 1)
        emit(sheet_, pts, [(u - off, vv(a + (b - a) * (t - lo) / max(hi - lo, 1e-6))) for u, t in zip(S_, tt)], cols)


def _uv(name, a, b):
    x, y, w, h = region(name); m = 1.5; a, b = min(max(a, 0), 1), min(max(b, 0), 1)
    return ((x + m + (w - 2 * m) * a) / N, 1 - (y + h - m - (h - 2 * m) * b) / N)


def S(name, pts, col=WHITE, sub=(0, 0, 1, 1)):
    """Signage quad: pts bottom-left, bottom-right, top-right, top-left as read."""
    emit("Signage", pts, [_uv(name, sub[0], sub[1]), _uv(name, sub[2], sub[1]), _uv(name, sub[2], sub[3]), _uv(name, sub[0], sub[3])], col)


def E(sw, pts, out=None, faces=None, smooth=False, col=WHITE):
    """Glowing polygon in one flat swatch colour."""
    pts = [tuple(p) for p in pts]
    if out is not None and dot(normal(pts), out) < 0: pts.reverse()
    emit("Signage", pts, [((SWATCH[sw] * 64 + 32) / N, 1 - 2016 / N)] * len(pts), col, faces, smooth)


def skin(name, pts, col=WHITE, out=None, axis=None):
    """name: a trim band, or '*swatch' for a lit flat colour."""
    E(name[1:], pts, out) if name[0] == "*" else T(name, pts, col, out, axis)


def glass(pts, out):
    pts = [tuple(p) for p in pts]
    if dot(normal(pts), out) < 0: pts.reverse()
    emit("GlassClear", pts, [(0, 0), (1, 0), (1, 1), (0, 1)][:len(pts)], WHITE)


_BOX = {"s": [(-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)], "n": [(1, -1, -1), (-1, -1, -1), (-1, 1, -1), (1, 1, -1)],
        "e": [(1, -1, 1), (1, -1, -1), (1, 1, -1), (1, 1, 1)], "w": [(-1, -1, -1), (-1, -1, 1), (-1, 1, 1), (-1, 1, -1)],
        "t": [(-1, 1, 1), (1, 1, 1), (1, 1, -1), (-1, 1, -1)], "b": [(-1, -1, -1), (1, -1, -1), (1, -1, 1), (-1, -1, 1)]}


def box(name, c, size, col=WHITE, R=AXES, skip="b"):
    """Box at centre c, R = local axes. skip: any of b t n(-z) s(+z) w(-x) e(+x)."""
    h = [k / 2 for k in size]
    for k, p in _BOX.items():
        if k not in skip: skin(name, [comb(c, (a[0] * h[0], R[0]), (a[1] * h[1], R[1]), (a[2] * h[2], R[2])) for a in p], col, axis=R[0] if k in "tb" else None)


def beam(name, a, b, w, h, col=WHITE, ends=False):
    d = unit(sub(b, a)); s = unit(cross(d, UP if abs(d[1]) < .95 else (1.0, 0, 0))); u = cross(s, d)
    box(name, sc(add(a, b), .5), (w, h, norm(sub(b, a))), col, (s, u, sc(d, -1)), "" if ends else "ns")


def tube(name, P, r, n, col=WHITE, caps=False):
    """Round section swept along a polyline, or per-point radii; shared side vertices. name: band or '*swatch'."""
    P = [tuple(p) for p in P]; r = [r] * len(P) if isinstance(r, (int, float)) else r; V_, uv, F = [], [], []; d0 = unit(sub(P[1], P[0])); ref = UP if abs(d0[1]) < .9 else (1.0, 0, 0); s = unit(cross(ref, d0)); run = 0.0
    sw = name[0] == "*"; band = "PAINT" if sw else name; y0, y1 = ROWS[band]; wm = BANDS[band][2]
    for i, p in enumerate(P):
        d = unit(sub(P[min(i + 1, len(P) - 1)], P[max(i - 1, 0)])); s = unit(comb(s, (-dot(s, d), d))); t = cross(d, s); run += norm(sub(p, P[i - 1])) if i else 0
        for k in range(n):
            a = 2 * math.pi * k / n; V_.append(comb(p, (r[i] * math.cos(a), s), (r[i] * math.sin(a), t))); uv.append(((SWATCH[name[1:]] * 64 + 32) / N, 1 - 2016 / N) if sw else (run / wm, 1 - (y0 + 3 + (y1 - y0 - 6) * abs(2 * k / n - 1)) / N))
        if i: F += [((i - 1) * n + k, (i - 1) * n + (k + 1) % n, i * n + (k + 1) % n, i * n + k) for k in range(n)]
    emit("Signage" if sw else "TrimInterior", V_, uv, col, F, True)
    if caps: skin(name, V_[:n], col, sc(d0, -1)); skin(name, V_[-n:], col, unit(sub(P[-1], P[-2])))


def cyl(name, a, b, r0, r1, n, col=WHITE, cap=True):
    tube(name, [a, b], [r0, r1], n, col)
    if cap:
        d = unit(sub(b, a)); s = unit(cross(UP if abs(d[1]) < .9 else (1.0, 0, 0), d)); t = cross(d, s)
        skin(name, [comb(b, (r1 * math.cos(2 * math.pi * k / n), s), (r1 * math.sin(2 * math.pi * k / n), t)) for k in range(n)], col, d)


def rrect(w, h, r, n=3):
    """Rounded rectangle outline, counter-clockwise, centred."""
    return [(sx * (w / 2 - r) + r * math.cos(a0 + math.pi / 2 * k / n), sy * (h / 2 - r) + r * math.sin(a0 + math.pi / 2 * k / n))
            for sx, sy, a0 in ((1, 1, 0), (-1, 1, math.pi / 2), (-1, -1, math.pi), (1, -1, 1.5 * math.pi)) for k in range(n + 1)]


def plate(front, outline, O, R, U, depth, side=("METAL", WHITE), back=True, hub=None):
    """Extruded sign: outline in (right, up) metres about O. front: a signage region or '*swatch', readable from both faces. hub: fan centre for star shapes."""
    xs, ys = [p[0] for p in outline], [p[1] for p in outline]; x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys); n = len(outline)
    for sgn in (1, -1) if back else (1,):
        r = sc(R, sgn); nn = cross(r, U); P = [comb(O, (a, r), (b, U), (depth / 2, nn)) for a, b in outline]; uv = [((a - x0) / (x1 - x0), (b - y0) / (y1 - y0)) for a, b in outline]; F = None
        if hub: P.append(comb(O, (hub[0], r), (hub[1], U), (depth / 2, nn))); uv.append(((hub[0] - x0) / (x1 - x0), (hub[1] - y0) / (y1 - y0))); F = [(n, k, (k + 1) % n) for k in range(n)]
        if front[0] == "*": E(front[1:], P, faces=F)
        else: emit("Signage", P, [_uv(front, *q) for q in uv], WHITE, F)
    nn = cross(R, U)
    for (a, b), (c, d) in zip(outline, outline[1:] + outline[:1]):
        q = lambda a, b, k: comb(O, (a, R), (b, U), (k * depth / 2, nn)); skin(side[0], [q(a, b, 1), q(a, b, -1), q(c, d, -1), q(c, d, 1)], side[1], comb((0, 0, 0), (d - b, R), (a - c, U)))


def blob(c, rx, ry, col, n=7):
    """Low clipped shrub."""
    k = [RNG.uniform(.86, 1.14) for _ in range(3 * n)]; V_ = [add(c, (0, ry, 0))]; F = []
    for i, (e, q) in enumerate(((.62, .78), (1.0, .38), (.80, 0.0))): V_ += [add(c, (rx * e * k[i * n + j] * math.cos(6.2832 * j / n + i * .4), ry * q, rx * e * k[i * n + j] * math.sin(6.2832 * j / n + i * .4))) for j in range(n)]
    F += [(0, 1 + (j + 1) % n, 1 + j) for j in range(n)] + [(1 + i * n + j, 1 + i * n + (j + 1) % n, 1 + (i + 1) * n + (j + 1) % n, 1 + (i + 1) * n + j) for i in range(2) for j in range(n)]
    y0, y1 = ROWS["BARK"]; emit("TrimInterior", V_, [(j * .13 % 1, 1 - (y0 + 4 + (j * 23) % (y1 - y0 - 8)) / N) for j in range(len(V_))], [tint(col, .8 + .9 * (p[1] - c[1]) / ry) for p in V_], F, True)


class Wall:
    """p0 -> p1 runs left to right as seen from outside. u along the wall, v in world height, d outward."""
    def __init__(s, p0, p1):
        s.o = (p0[0], 0.0, p0[1]); d = (p1[0] - p0[0], 0.0, p1[1] - p0[1]); s.L = norm(d); s.u = sc(d, 1 / s.L); s.n = (-s.u[2], 0.0, s.u[0])

    def p(s, u, v, d=0.0): return (s.o[0] + s.u[0] * u + s.n[0] * d, v, s.o[2] + s.u[2] * u + s.n[2] * d)

    def r(s, u0, u1, v0, v1, d=0.0): return [s.p(u0, v0, d), s.p(u1, v0, d), s.p(u1, v1, d), s.p(u0, v1, d)]

    def q(s, name, u0, u1, v0, v1, d=0.0, col=WHITE): skin(name, s.r(u0, u1, v0, v1, d), col)

    def b(s, name, u0, u1, v0, v1, d0, d1, col=WHITE, ends=True, top=True, bottom=False, back=False):
        s.q(name, u0, u1, v0, v1, d1, col)
        if ends:
            for u, o in ((u0, sc(s.u, -1)), (u1, s.u)): skin(name, [s.p(u, v0, d0), s.p(u, v0, d1), s.p(u, v1, d1), s.p(u, v1, d0)], tint(col, .94), o)
        if top: skin(name, [s.p(u0, v1, d1), s.p(u1, v1, d1), s.p(u1, v1, d0), s.p(u0, v1, d0)], col, UP, s.u)
        if bottom: skin(name, [s.p(u0, v0, d1), s.p(u1, v0, d1), s.p(u1, v0, d0), s.p(u0, v0, d0)], tint(col, .85), (0, -1, 0), s.u)
        if back: skin(name, s.r(u0, u1, v0, v1, d0), col, sc(s.n, -1))

    def sweep(s, name, a, b, col=WHITE, m=(1.0, 1.0)):
        """One fascia strip between profile points a and b = (d, v). m: mitre at each end, 1 outside corner, -1 inside corner, 0 square."""
        skin(name, [s.p(-a[0] * m[0], a[1], a[0]), s.p(s.L + a[0] * m[1], a[1], a[0]), s.p(s.L + b[0] * m[1], b[1], b[0]), s.p(-b[0] * m[0], b[1], b[0])], col, axis=s.u)


# ------------------------------------------------------------------------------------------------ markers
def mark(kind, pos, R=AXES, scale=(1, 1, 1)):
    MARK.append((f"{kind}_{len(MARK):03d}", tuple(map(float, pos)), tuple(tuple(map(float, c)) for c in R), tuple(map(float, scale))))


def solid(w, u0, u1, v0, v1, d0, d1, kind="BOX"):
    mark(kind, w.p((u0 + u1) / 2, (v0 + v1) / 2, (d0 + d1) / 2), (w.u, UP, w.n), (u1 - u0, v1 - v0, d1 - d0))


def slab(x0, x1, z0, z1, lift):
    """Forecourt collider tilted onto the DEM plane under it."""
    h = lambda x, z: dem(x, z) + lift; xm, zm = (x0 + x1) / 2, (z0 + z1) / 2; ex, ez = (x1 - x0, h(x1, zm) - h(x0, zm), 0), (0, h(xm, z1) - h(xm, z0), z1 - z0)
    up = unit(cross(ez, ex)); X = unit(ex); mark("FLOOR", comb((xm, h(xm, zm), zm), (-.15, up)), (X, up, cross(X, up)), (norm(ex), .30, norm(ez)))


def ramp_slab(w, u0, u1, v0, v1, D):
    """Tilted walking collider from height v0 at the wall down to v1 at distance D."""
    L = math.hypot(D, v0 - v1); z = unit(sub(w.p(0, v1, D), w.p(0, v0, 0))); up = unit(cross(z, w.u)); up = up if up[1] > 0 else sc(up, -1); m = w.p((u0 + u1) / 2, (v0 + v1) / 2, D / 2)
    mark("RAMP", comb(m, (-.12, up)), (w.u, up, cross(w.u, up)), (u1 - u0, .24, L))


# ------------------------------------------------------------------------------------------------ paving and forecourt
def drape(band, x0, x1, z0, z1, lift, col=WHITE):
    """Ground rectangle cut on the texture rows and on the DEM grid, so it follows the terrain exactly."""
    hm, wm = BANDS[band][1:3]; y0, y1 = ROWS[band]

    def cuts(a, b, per, o, step):
        c = {a, b} | {k * per for k in range(math.ceil(a / per), math.floor(b / per) + 1)} | {o + k * step for k in range(math.ceil((a - o) / step), math.floor((b - o) / step) + 1)}
        c = sorted(c); return [v for i, v in enumerate(c) if i == 0 or v - c[i - 1] > .02 or v == b]
    X, Z = cuts(x0, x1, 1e6, _rt["xmin"], _DX), cuts(z0, z1, hm, -_rt["ymin"], _DZ)
    for a, b in zip(X, X[1:]):
        for c, d in zip(Z, Z[1:]):
            k = math.floor((c + d) / 2 / hm) * hm; vv = lambda z: 1 - (y0 + 1.5 + min(max((z - k) / hm, 0), 1) * (y1 - y0 - 3)) / N; o = math.floor(a / wm)
            emit("Walls", [(x, dem(x, z) + lift, z) for x, z in ((a, d), (b, d), (b, c), (a, c))], [(x / wm - o, vv(z)) for x, z in ((a, d), (b, d), (b, c), (a, c))], col)


def lot(key, tank=()):
    """Asphalt forecourt with a buried skirt on all four sides, concrete tank pads and four tilted floor colliders."""
    x0, x1, z0, z1 = LOTS[key]; part("Forecourt"); drape("ASPH", x0, x1, z0, z1, LOT); P = [(x0, z0), (x1, z0), (x1, z1), (x0, z1)]; xm, zm = (x0 + x1) / 2, (z0 + z1) / 2
    lo = lowest(P) - BURY
    for (a, b), (c, d) in zip(P, P[1:] + P[:1]):
        n = max(1, round(math.hypot(c - a, d - b) / 11)); o = ((a + c) / 2 - xm, 0, (b + d) / 2 - zm)
        for k in range(n): p, q = [(a + (c - a) * t / n, b + (d - b) * t / n) for t in (k, k + 1)]; T("CONC", [(p[0], lo, p[1]), (q[0], lo, q[1]), (q[0], ly(*q), q[1]), (p[0], ly(*p), p[1])], STEELG, o, tr=(0, 1))
    for r in tank: drape("PADS", *r, LOT + .008, OFFW)
    for a, b in ((x0, xm), (xm, x1)):
        for c, d in ((z0, zm), (zm, z1)): slab(a, b, c, d, LOT)


def stripe(x0, z0, x1, z1, w=.10, col=YLINE, lift=.014):
    L = math.hypot(x1 - x0, z1 - z0); ux, uz = (x1 - x0) / L, (z1 - z0) / L; px, pz = -uz * w / 2, ux * w / 2
    T("PAINT", [(x, ly(x, z) + lift, z) for x, z in ((x0 - px, z0 - pz), (x1 - px, z1 - pz), (x1 + px, z1 + pz), (x0 + px, z0 + pz))], col, UP)


def hatch(x0, x1, z0, z1, n, col=WLINE):
    """Boxed access aisle with slanted bars."""
    for z in (z0, z1): stripe(x0, z, x1, z, .10, col)
    for k in range(n): x = x0 + (x1 - x0) * (k + .15) / n; stripe(x, z1 - .12, x + (x1 - x0) * .7 / n, z0 + .12, .13, col, .013)


def decal(name, x, z, w, h, up=(0, -1)):
    """Painted symbol on the ground; up = direction (dx, dz) of the top of the picture."""
    rx, rz = -up[1], up[0]; P = [(x + a * w * rx + b * h * up[0], z + a * w * rz + b * h * up[1]) for a, b in ((-.5, -.5), (.5, -.5), (.5, .5), (-.5, .5))]; S(name, [(a, ly(a, b) + .018, b) for a, b in P])


def wheel_stop(x, z, t=0.0):
    R = yaw(t); y = ly(x, z); box("CONC", (x, y + .045, z), (1.75, .13, .15), OFFW, R); mark("PROP", (x, y + .05, z), R, (1.8, .12, .16))


def lids(pts):
    """Tank fill and monitoring-well covers."""
    for i, (x, z, r) in enumerate(pts): y = ly(x, z) + .012; cyl("METAL", (x, y - .01, z), (x, y + .012, z), r, r, 9, CHAR); E(("sred", "offwhite", "yellow", "navy")[i % 4], [(x + r * .66 * math.cos(6.2832 * k / 8), y + .016, z + r * .66 * math.sin(6.2832 * k / 8)) for k in range(8)], UP)


def bollard(x, z, y=None, col=SAFETY, h=.98):
    """Filled steel post with a domed cap and a reflective band."""
    y = ly(x, z) if y is None else y; tube("PAINT", [(x, y - .05, z), (x, y + h, z), (x, y + h + .06, z)], [.085, .085, .04], 7, col, False); skin("PAINT", [(x + .04 * math.cos(6.2832 * k / 7), y + h + .06, z + .04 * math.sin(6.2832 * k / 7)) for k in range(7)], col, UP)
    tube("PAINT", [(x, y + .66, z), (x, y + .76, z)], .089, 7, OFFW if col[0] > .3 else SAFETY); mark("BOLLARD", (x, y, z), AXES, (.18, h, .18))


def planter(poly, plants, kerb=.15, fill_="BARK", col=WHITE, n=6):
    """Kerbed bed. poly: outline from above, any winding; plants: [(x, z, radius, height, colour)]."""
    m = (sum(p[0] for p in poly) / len(poly), sum(p[1] for p in poly) / len(poly)); k = [.15 / max(math.hypot(m[0] - x, m[1] - z), .5) for x, z in poly]; inn = [(x + (m[0] - x) * f, z + (m[1] - z) * f) for (x, z), f in zip(poly, k)]; y = lambda p, h: (p[0], ly(*p) + h, p[1])
    for i in range(len(poly)):
        j = (i + 1) % len(poly); a, b, c, d = poly[i], poly[j], inn[j], inn[i]; o = (a[0] + b[0] - 2 * m[0], 0, a[1] + b[1] - 2 * m[1])
        T("CONC", [y(a, -.1), y(b, -.1), y(b, kerb), y(a, kerb)], OFFW, o); T("CONC", [y(a, kerb), y(b, kerb), y(c, kerb), y(d, kerb)], OFFW, UP); T(fill_, [y(d, kerb - .03), y(c, kerb - .03), (m[0], ly(*m) + kerb + .05, m[1])], col, UP)
    for x, z, r, h, c in plants: blob((x, ly(x, z) + kerb - .03, z), r, h, c, n)


def light_pole(x, z, t, h=6.2):
    y = ly(x, z); d = yaw(t)[2]; cyl("CONC", (x, y - .2, z), (x, y + .62, z), .26, .26, 9); tube("METAL", [(x, y + .62, z), (x, y + h, z)], [.075, .05], 6, DARK); a = (x, y + h - .05, z); beam("METAL", a, comb(a, (.55, d)), .06, .06, DARK)
    R = yaw(t); c = comb(a, (.82, d)); box("METAL", c, (.34, .09, .62), DARK, R, "b"); E("led", [comb(c, (i * .15, R[0]), (-.045, UP), (j * .29, R[2])) for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))], (0, -1, 0)); mark("POLE", (x, y, z), AXES, (.5, h, .5))


# ------------------------------------------------------------------------------------------------ fuel islands
def face_wall(c, n, W):
    """Wall frame on one face of an object: c = (x, z) of the face centre, n = outward (x, z)."""
    u = (n[1], -n[0]); return Wall((c[0] - u[0] * W / 2, c[1] - u[1] * W / 2), (c[0] + u[0] * W / 2, c[1] + u[1] * W / 2))


STYLE = {"shell": dict(body=OFFW, trim=S_RED, skirt=S_YEL, bin=S_YEL, nozzle=DARK, head=S_YEL), "g76": dict(body=srgb(224, 226, 230), trim=O_76, skirt=O_76, bin=O_76, nozzle=O_RED, head=O_76)}


def hose(w, W, y, side):
    """Whip hose from the cabinet top, looping down and back up to its nozzle in the boot. side: -1 left, 1 right."""
    e = W / 2 + side * W / 2; f = lambda a, v, d: w.p(e + side * a, y + v, d); st = STYLE[BR]
    tube("RUBBER", [f(-.03, 1.68, -.06), f(.08, 1.74, .06), f(.10, 1.05, .22), f(.03, .40, .30), f(-.07, .50, .29), f(-.10, .98, .17)], .018, 4, BLACK)
    beam("PAINT", f(-.10, .98, .17), f(-.10, 1.24, .11), .05, .055, st["nozzle"], True); a, c = sorted((e - side * .17, e - side * .03)); w.b("PAINT", a, c, y + 1.14, y + 1.36, 0, .07, BLACK, bottom=True)


def dispenser(x, z, axis, y, num):
    """Two-sided dispenser. axis: 'x' or 'z', the long direction of its island."""
    st = STYLE[BR]; W, D = 1.04, .60; A = (1.0, 0, 0) if axis == "x" else (0, 0, 1.0); B = (0, 1) if axis == "x" else (1, 0); R = (A, UP, cross(A, UP)); c = lambda h: (x, y + h, z)
    box("STEEL", c(.24), (W - .02, .48, D - .02), STEELG, R, "btns"); box("PAINT", c(1.13), (W, 1.30, D), st["body"], R, "bns")
    for s in (-1, 1):
        n = (B[0] * s, B[1] * s); w = face_wall((x + n[0] * D / 2, z + n[1] * D / 2), n, W)
        S("PUMP", w.r(.12, W - .12, y + .48, y + 1.76, .0)); S("SKIRT", w.r(0, W, y + .03, y + .48, 0))
        for a, b in ((0, .12), (W - .12, W)): w.q("PAINT", a, b, y + .48, y + 1.78, 0, st["body"])
        w.b("PAINT", .10, W - .10, y + 1.745, y + 1.80, 0, .07, st["trim"], bottom=True); w.b("METAL", .19, .47, y + 1.02, y + 1.31, 0, .04, DARK, bottom=True); S("PUMP", w.r(.20, .46, y + 1.03, y + 1.30, .0415), sub=(.10, .43, .425, .64))             # hood, card terminal
        for k in range(3): u = .50 + k * .125; S("PUMP", w.r(u, u + .10, y + .80, y + .90, .012), sub=(.475 + .156 * k, .25, .606 + .156 * k, .332))                                                   # grade buttons
        S("NUM", w.r(.15, .27, y + 1.60, y + 1.72, .012), sub=((num - 1) / 6, 0, num / 6, 1)); num += 1; hose(w, W, y, 1)
    for a in (-.34, .34): box("METAL", comb(c(1.88), (a, A)), (.07, .20, .30), GALV, R, "bt")
    plate("HEADER", rrect(1.28, .40, .07, 1), c(2.18), sc(R[0], 1 if axis == "x" else -1), UP, .56, ("PAINT", st["head"])); mark("PROP", c(1.0), R, (W + .1, 2.0, D + .1)); return num


def service_bin(x, z, axis, y):
    """Trash can, squeegee bucket and towel box in one post-mounted unit."""
    R = AXES if axis == "x" else ((0, 0, 1.0), UP, (-1.0, 0, 0)); P = lambda a, h, b=0.0: comb((x, y + h, z), (a, R[0]), (b, R[2])); box("PAINT", P(-.26, .45), (.44, .88, .46), STYLE[BR]["bin"], R); box("PAINT", P(-.26, .94), (.48, .12, .50), DARK, R, "b")
    beam("METAL", P(.18, 0), P(.18, 1.34), .05, .05, DARK); box("PAINT", P(.18, 1.18), (.28, .26, .24), OFFW, R, ""); box("PAINT", P(.18, .62), (.26, .26, .30), srgb(40, 96, 176), R, ""); beam("METAL", P(.16, .70, .05), P(.30, 1.06, .05), .02, .02, SAFETY); mark("PROP", P(-.05, .6), R, (.9, 1.2, .5))


def island(cx, cz, L, pumps, cols, num, ysoff, bins=(), sleeve=SAFETY):
    """Raised concrete island along x with a painted steel nosing, dispensers, canopy columns and a pair of bollards at each end."""
    W = 1.22; g = [ly(cx + a, cz) for a in (-L / 2, 0, L / 2)]; y = max(g) + .13; lo = min(g) - .12; o = [(L / 2 - .25, -W / 2), (L / 2, -W / 2 + .25), (L / 2, W / 2 - .25), (L / 2 - .25, W / 2)]; o += [(-a, -b) for a, b in o]; P = [(cx + a, cz + b) for a, b in o]; part("Pumps")
    T("CONC", [(a, y, b) for a, b in P], OFFW, UP)
    for a, b in zip(P, P[1:] + P[:1]): v = (a[0] + b[0] - 2 * cx, 0, a[1] + b[1] - 2 * cz); T("CONC", [(a[0], lo, a[1]), (b[0], lo, b[1]), (b[0], y - .05, b[1]), (a[0], y - .05, a[1])], OFFW, v); T("METAL", [(a[0], y - .05, a[1]), (b[0], y - .05, b[1]), (b[0], y, b[1]), (a[0], y, a[1])], SAFETY, v)
    for a in pumps: num = dispenser(cx + a, cz, "x", y, num)
    for k, a in enumerate(cols): column(cx + a, cz, y, ysoff, k)
    for a in bins: service_bin(cx + a, cz, "x", y)
    for s in (-1, 1): [bollard(cx + s * (L / 2 - .17), cz + b, y, sleeve) for b in (-.36, .36)]
    mark("PROP", (cx, (y + lo) / 2, cz), AXES, (L, y - lo, W)); return num


def column(x, z, y, top, k):
    """Clad steel column: footing under the island, base plate, painted wrap, downspout, no-smoking plate, extinguisher."""
    foot = min(dem(x + a, z + b) for a in (-9, 9) for b in (-13, 13)) - BURY; box("CONC", (x, (foot + y) / 2, z), (.60, y - foot, .60), OFFW, skip="bt"); box("METAL", (x, y + .015, z), (.50, .03, .50), GALV); box("PAINT", (x, (y + top) / 2, z), (.30, top - y, .30), OFFW, skip="bt")
    box("PAINT", (x, y + .58, z), (.34, 1.10, .34), STYLE[BR]["bin"]); box("PAINT", (x, top - .08, z), (.44, .16, .44), OFFW, skip="t")
    for s in (-1, 1): S("NOSMOKE", face_wall((x, z + s * .156), (0, s), .30).r(.02, .28, y + 1.60, y + 1.80, 0))
    if k == 0: face_wall((x, z + .15), (0, 1), .30).b("PAINT", .05, .25, y + 1.15, y + 1.53, .022, .14, S_RED)
    tube("METAL", [(x + .19, y + .2, z), (x + .19, top, z)], .03, 5, OFFW); mark("POLE", (x, y, z), AXES, (.34, top - y, .34))


# ------------------------------------------------------------------------------------------------ canopies
def canopy(pts, y0, y1, lights, purlins, tags=()):
    """Flat canopy on a surveyed quad (SW, SE, NE, NW): lit brand fascia, parapet gutter, ribbed deck with the purlins seen on the ortho, panelled soffit, LED fixtures.
    purlins: (positions along x, positions along z) as fractions."""
    ws = [Wall(pts[i], pts[(i + 1) % 4]) for i in range(4)]; part("Canopy")
    if BR == "shell":                                  # yellow face, thin white reveal, glowing red bar along the bottom
        prof = [("*sred", 0, (-.05, y0), (0, y0 + .03)), ("*sred", 0, (0, y0 + .03), (0, y0 + .22)), ("PAINT", OFFW, (0, y0 + .22), (-.06, y0 + .24)), ("*white", 0, (-.06, y0 + .24), (-.06, y0 + .29)), ("PAINT", S_YEL, (-.06, y0 + .29), (-.02, y0 + .30)),
                ("*yellow", 0, (-.02, y0 + .30), (-.02, y1 - .06)), ("METAL", S_YEL, (-.02, y1 - .06), (0, y1 - .05)), ("METAL", S_YEL, (0, y1 - .05), (0, y1))]
    else:                                              # orange over a white reveal over navy
        prof = [("*navy", 0, (-.04, y0), (-.02, y0 + .02)), ("*navy", 0, (-.02, y0 + .02), (-.02, y0 + .20)), ("PAINT", OFFW, (-.02, y0 + .20), (-.06, y0 + .21)), ("*white", 0, (-.06, y0 + .21), (-.06, y0 + .31)), ("PAINT", O_76, (-.06, y0 + .31), (0, y0 + .33)),
                ("*orange", 0, (0, y0 + .33), (0, y1 - .10)), ("*orange", 0, (0, y1 - .10), (-.06, y1 - .03)), ("METAL", O_76, (-.06, y1 - .03), (-.06, y1))]
    last = prof[-1][3][0]
    for w in ws:
        for band, col, a, b in prof: w.sweep(band, a, b, col or WHITE)
        w.sweep("METAL", (last, y1), (-.26, y1), OFFW); skin("PAINT", [w.p(.26, y1 - .36, -.26), w.p(w.L - .26, y1 - .36, -.26), w.p(w.L - .26, y1, -.26), w.p(.26, y1, -.26)], tint(OFFW, .8), sc(w.n, -1)); w.sweep("PAINT", (-.16, y0 + .001), (prof[0][2][0], y0), OFFW)
    ins = lambda e, y: [tuple(comb((p[0], y, p[1]), (-e, ws[i].n), (-e, ws[i - 1].n))) for i, p in enumerate(pts)]
    T("DECK", ins(.26, y1 - .36), WHITE, UP, axis=ws[0].u); T("SOFFIT", ins(.05, y0), WHITE, (0, -1, 0), axis=ws[0].u); L, D = ws[0].L, ws[1].L; C = lambda a, b, y: tuple(comb((pts[0][0], y, pts[0][1]), (a * L, ws[0].u), (b * D, ws[1].u)))
    for a in purlins[0]: beam("METAL", C(a, .03, y1 - .29), C(a, .97, y1 - .29), .14, .14, srgb(120, 122, 126))
    for b in purlins[1]: beam("METAL", C(.03, b, y1 - .22), C(.97, b, y1 - .22), .10, .10, srgb(138, 140, 142))
    for a, b in ((.06, .06), (.94, .94)): q = C(a, b, y1 - .36); cyl("METAL", q, add(q, (0, .07, 0)), .11, .07, 6, CHAR)
    X, Z = ws[0].u, ws[1].u; ring = ((-1, -1), (1, -1), (1, 1), (-1, 1))
    for a, b in lights:                                # surface-mounted LED panels: bevelled housing and lens
        q = C(a, b, y0); r = lambda i, j, k, dy: tuple(comb(add(q, (0, dy, 0)), (i * k, X), (j * k, Z)))
        for (i, j), (m, n) in zip(ring, ring[1:] + ring[:1]): T("METAL", [r(i, j, .38, 0), r(m, n, .38, 0), r(m, n, .29, -.075), r(i, j, .29, -.075)], OFFW, tuple(comb((0, -1.0, 0), (i + m, X), (j + n, Z))))
        E("led", [r(i, j, .29, -.075) for i, j in ring], (0, -1, 0))
    part("Signs")
    for side, t in tags: w = ws[side]; u = w.L * t; S("CLEAR", w.r(u - .36, u + .36, y0 - .20, y0 - .02, .0)); skin("PAINT", w.r(u - .36, u + .36, y0 - .20, y0 - .02, -.01), OFFW, sc(w.n, -1))
    m = C(.5, .5, y1 - .30); mark("FLOOR", (m[0], y1 - .46, m[2]), (X, UP, cross(X, UP)), (L - .5, .20, D - .5)); return ws


def disc(name, w, u, v, r, d0, d1, side, n=20):
    """Round badge standing off a wall."""
    plate(name, [(r * math.cos(2 * math.pi * k / n), r * math.sin(2 * math.pi * k / n)) for k in range(n)], w.p(u, v, (d0 + d1) / 2), w.u, UP, d1 - d0, ("PAINT", side), back=False)


def pecten_outline(r, lobes=7):
    """Scallop shell: hinge at the bottom, rounded lobes along the top."""
    P = [(.30 * r, -.86 * r), (.34 * r, -.58 * r)]; a0, a1 = math.radians(-22), math.radians(202); K = lobes * 3
    for k in range(K + 1):
        a = a0 + (a1 - a0) * k / K; R = r * (.965 + .05 * abs(math.sin(math.pi * k / 3)) - .10 * (abs(a - math.pi / 2) / 2.0) ** 2); P.append((R * math.cos(a), R * math.sin(a) * .93 + .02 * r))
    return P + [(-.34 * r, -.58 * r), (-.30 * r, -.86 * r)]


def pecten(O, R, U, r, depth, back=True):
    """Sculpted Shell pecten: red slab, raised fluted yellow face whose ribs fan out from the hinge."""
    o = pecten_outline(r); plate("*sred", o, O, R, U, depth, ("PAINT", S_RED), back, hub=(0, 0)); lobes = 7
    for sgn in (1, -1) if back else (1,):
        rr = sc(R, sgn); nn = cross(rr, U); q = lambda a, b, d: comb(O, (a, rr), (b, U), (depth / 2 + d, nn)); K = lobes * 2; a0, a1 = math.radians(-15), math.radians(195)
        base = [(x, -.60 * r) for x in [(.24 - .48 * k / K) * r for k in range(K + 1)]]; top = []
        for k in range(K + 1): a = a0 + (a1 - a0) * k / K; e = r * ((.90 if k % 2 else .80) - .08 * (abs(a - math.pi / 2) / 1.9) ** 2); top.append((e * math.cos(a), e * math.sin(a) * .93 + .02 * r))
        P, F, uv = [], [], []
        for k in range(K + 1):
            h = .055 * r if k % 2 else .012 * r
            for (x, y), d in ((base[k], .012 * r), (((base[k][0] + top[k][0]) / 2, (base[k][1] + top[k][1]) / 2), h * 1.3), (top[k], h * .5)): P.append(q(x, y, d)); uv.append(_uv("PECTEN", .5 + x / (2 * r), .5 + y / (2 * r)))
            if k: b = 3 * k; F += [(b - 3, b - 2, b + 1, b), (b - 2, b - 1, b + 2, b + 1)]
        emit("Signage", P, uv, WHITE, [f if dot(normal([P[i] for i in f]), nn) > 0 else f[::-1] for f in F], False)
        H = [(.24 * r, -.64 * r), (.20 * r, -.80 * r), (-.20 * r, -.80 * r), (-.24 * r, -.64 * r)]; emit("Signage", [q(a, b, .02 * r) for a, b in H][::-1], [_uv("PECTEN", .5 + a / (2 * r), .5 + b / (2 * r)) for a, b in H][::-1], WHITE) if dot(normal([q(a, b, 0) for a, b in H][::-1]), nn) > 0 else emit("Signage", [q(a, b, .02 * r) for a, b in H], [_uv("PECTEN", .5 + a / (2 * r), .5 + b / (2 * r)) for a, b in H], WHITE)


def ball76_mesh(c, R, r, seg=24, rings=7):
    """Sphere as two hemispheres, each carrying the 76 decal straight on, so it reads from both streets."""
    for sgn in (1, -1):
        rr = sc(R, sgn); nn = cross(rr, UP); P, uv, F = [comb(c, (r, nn))], [_uv("BALL", .5, .5)], []
        for i in range(1, rings + 1):
            a = math.pi / 2 * i / rings
            for k in range(seg): b = 2 * math.pi * k / seg; x, y = math.sin(a) * math.cos(b), math.sin(a) * math.sin(b); P.append(comb(c, (r * x, rr), (r * y, UP), (r * math.cos(a), nn))); uv.append(_uv("BALL", .5 + x * .495, .5 + y * .495))
            for k in range(seg): m = (k + 1) % seg; F.append((0, 1 + k, 1 + m) if i == 1 else (1 + (i - 2) * seg + k, 1 + (i - 1) * seg + k, 1 + (i - 1) * seg + m, 1 + (i - 2) * seg + m))
        emit("Signage", P, uv, WHITE, F, True)


def panels(w, u0, u1, v0, v1, ops, draw):
    """Wall area minus openings. ops: (u0, u1, v0, v1, ...)."""
    U = sorted({u0, u1} | {max(u0, min(u1, k)) for o in ops for k in o[:2]})
    for a, b in zip(U, U[1:]):
        if b - a < 1e-4: continue
        v = v0
        for o in sorted((o for o in ops if o[0] <= a + 1e-6 and o[1] >= b - 1e-6), key=lambda o: o[2]):
            if o[2] > v + 1e-4: draw(a, b, v, o[2])
            v = max(v, o[3])
        if v1 > v + 1e-4: draw(a, b, v, v1)


def window(w, a, b, c, d, n, col):
    f = .05
    for v in (c, d - f): w.b("METAL", a, b, v, v + f, -.15, -.06, col, ends=False, bottom=True, back=True)
    for k in range(n + 1): u = a + (b - a - f) * k / n; w.b("METAL", u, u + f, c + f, d - f, -.15, -.06, col, top=False, back=True)
    glass(w.r(a + f, b - f, c + f, d - f, -.10), w.n)


def lowest(*rings):
    """Lowest ground along the surveyed walls, sampled every metre or so."""
    return min(dem(a[0] + (b[0] - a[0]) * k / 64, a[1] + (b[1] - a[1]) * k / 64) for r in rings for a, b in zip(r, r[1:] + r[:1]) for k in range(64))


# ------------------------------------------------------------------------------------------------ walls, doors and roofs
T_W = .22                                              # wall thickness


def facade(w, v0, v1, ops, band, col, F, C, liner=WHITE, frame=ALU, trim=OFFW, lining="INWALL"):
    """Outer skin, reveals, frames, glass, inner lining and colliders of one wall.
    ops: (u0, u1, v0, v1, kind, n); kind: win, door (aluminium swing), wood (timber pair), slide (automatic), steel, roll. liner None: nothing modelled inside."""
    part("Building"); panels(w, 0.0, w.L, v0, v1, ops, lambda a, b, c, d: w.q(band, a, b, c, d, 0, col))
    for a, b, c, d, kind, n in ops:
        t = T_W if kind not in ("steel", "roll") else .10; cc = tint(trim, .9)
        for u, o in ((a, w.u), (b, sc(w.u, -1))): skin("PAINT", [w.p(u, c, 0), w.p(u, c, -t), w.p(u, d, -t), w.p(u, d, 0)], cc, o)
        skin("PAINT", [w.p(a, d, 0), w.p(b, d, 0), w.p(b, d, -t), w.p(a, d, -t)], cc, (0, -1, 0))
        if kind == "win": w.b("CONC", a - .05, b + .05, c - .07, c, -t, .05, trim, bottom=True); window(w, a, b, c, d, n, frame)
        elif kind in ("door", "wood", "slide"): skin("METAL", [w.p(a, c + .004, .03), w.p(b, c + .004, .03), w.p(b, c + .004, -t), w.p(a, c + .004, -t)], GALV, UP); doors(w, a, b, c, d, n, frame if kind != "wood" else FIRWOOD, kind)
        elif kind == "roll":
            skin("SEAM", w.r(a, b, c, d, -t), OFFW, w.n, UP); w.b("METAL", a, b, d - .30, d, -t, .02, STEELG, bottom=True)
            for u in (a - .14, b + .02): w.b("RUBBER", u, u + .12, c, c + .9, 0, .14, SAFETY)
        else:                                          # flush steel service door
            w.q("PAINT", a, b, c, d, -t, S_GREY); w.b("METAL", a + .08, a + .12, c + .95, c + 1.10, -t, -t + .07, CHROME); w.b("METAL", a, b, c, c + .22, -t, -t + .012, GALV, ends=False)
    if liner: part("Interior"); panels(w, T_W, w.L - T_W, F, C, [o for o in ops if o[4] not in ("steel", "roll")], lambda a, b, c, d: skin(lining, w.r(a, b, c, d, -T_W), liner, sc(w.n, -1)))
    u = 0.0
    for a, b, d in sorted((o[0], o[1], o[3]) for o in ops if o[4] in ("door", "wood", "slide")) + [(w.L, w.L, v1)]:
        if a - u > .05: solid(w, u, a, v0, v1, -T_W, 0)
        if b > a: solid(w, a, b, d, v1, -T_W, 0); mark("SILL", w.p((a + b) / 2, F, .02), (w.u, UP, w.n), (b - a, 1, 1))
        u = b


def doors(w, a, b, c, d, n, col, kind):
    """Glazed doors with a transom. Timber leaves get wide stiles, automatic ones a sensor and staggered panels."""
    band = "WOOD" if kind == "wood" else "METAL"; st = .12 if kind == "wood" else .065; f = .06; t = d - (.42 if kind != "wood" else .06)
    for v0, v1 in ((d - f, d), (t - f, t))[:1 if kind == "wood" else 2]: w.b(band, a, b, v0, v1, -.18, -.04, col, ends=False, bottom=True, back=True)
    for u in (a, b - f): w.b(band, u, u + f, c, d, -.18, -.04, col, top=False, back=True)
    if kind != "wood": glass(w.r(a + f, b - f, t, d - f, -.11), w.n)
    if kind == "slide": w.b("PAINT", (a + b) / 2 - .15, (a + b) / 2 + .15, t - .09, t - .01, -.04, .02, BLACK, bottom=True)
    W = (b - a - 2 * f) / n; t -= f
    for k in range(n):
        x = a + f + k * W; y = x + W; e = -.025 * (k % 2) if kind == "slide" else 0; lo, hi = c + (.24 if kind != "wood" else .30), t - (.08 if kind != "wood" else .14)
        for v0, v1 in ((c + .02, lo), (hi, t)): w.b(band, x, y, v0, v1, -.14 + e, -.08 + e, col, ends=False, bottom=True, back=True)
        for u in (x, y - st): w.b(band, u, u + st, lo, hi, -.14 + e, -.08 + e, col, top=False, back=True)
        glass(w.r(x + st, y - st, lo, hi, -.11 + e), w.n); h = y - st * .8 if k % 2 == 0 and n > 1 else x + st * .3
        if kind != "slide": w.b("METAL", h, h + .035, c + .95, c + 1.35, -.08, -.02, CHROME, bottom=True)
        else: w.b("METAL", x + st, y - st, c + 1.02, c + 1.07, -.08 + e, -.05 + e, CHROME, bottom=True)
    part("Signs"); S("HOURS", w.r(a + f + st + .05, a + f + st + .31, c + 1.45, c + 1.71, -.072)); part("Building")


def stoop(w, a, b, F, D=1.35):
    """Concrete ramp from a door down to the paving, with a buried toe and a matching collider."""
    part("Building"); g = [ly(*w.p(u, 0, D)[::2]) + .012 for u in (a, b)]; P = [(a, F - .004, 0), (b, F - .004, 0), (b, min(g[1], F - .004), D), (a, min(g[0], F - .004), D)]; Q = [w.p(*p) for p in P]; T("CONC", Q, OFFW, UP); lo = min(g) - .35
    for i, j, o in ((0, 3, sc(w.u, -1)), (1, 2, w.u), (3, 2, w.n)): T("CONC", [(Q[i][0], lo, Q[i][2]), (Q[j][0], lo, Q[j][2]), Q[j], Q[i]], tint(OFFW, .9), o)
    ramp_slab(w, a, b, F - .004, sum(g) / 2, D)


def parapet(w, top, h, face, col, m=(1, 1), stripe_=None, drop=.25):
    """Roof-edge fascia board with a drip, metal coping and the inner upstand."""
    part("Building"); a = top - h; w.sweep("PAINT", (0, a), (.06, a), col, m); w.sweep(face, (.06, a), (.06, top - .05), col, m); w.sweep("METAL", (.06, top - .05), (.08, top), GALV, m); w.sweep("METAL", (.08, top), (-.20, top), GALV, m)
    skin("PAINT", [w.p(.2 * m[0], top - drop, -.20), w.p(w.L - .2 * m[1], top - drop, -.20), w.p(w.L - .2 * m[1], top, -.20), w.p(.2 * m[0], top, -.20)], tint(OFFW, .8), sc(w.n, -1))
    if stripe_: w.sweep(stripe_, (.064, a + .03), (.064, a + .11), WHITE, m)


def roof(poly, y, col=WHITE, mk=True):
    part("Roof"); T("ROOF", [(x, y, z) for x, z in poly], col, UP); xs, zs = [p[0] for p in poly], [p[1] for p in poly]
    if mk: mark("FLOOR", ((min(xs) + max(xs)) / 2, y - .10, (min(zs) + max(zs)) / 2), AXES, (max(xs) - min(xs), .20, max(zs) - min(zs)))


def downspout(w, u, v0, v1, col):
    part("Building"); tube("METAL", [w.p(u, v1, .07), w.p(u, v0, .07)], .045, 5, col)


def hvac(x, z, y, sx=1.5, sz=1.1, h=.62):
    part("Roof"); box("METAL", (x, y + .06, z), (sx + .1, .12, sz + .1), GALV); box("METAL", (x, y + .12 + h / 2, z), (sx, h, sz), OFFW); t = y + .12 + h
    for s in (-1, 1): S("GRILLE", [(x - s * sx * .42, y + .2, z + s * (sz / 2 + .004)), (x + s * sx * .42, y + .2, z + s * (sz / 2 + .004)), (x + s * sx * .42, y + .05 + h, z + s * (sz / 2 + .004)), (x - s * sx * .42, y + .05 + h, z + s * (sz / 2 + .004))])
    S("GRILLE", [(x - sx * .2 + a * .28, t + .01, z - b * .28) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))])


def vents(pts, y):
    part("Roof")
    for i, (x, z) in enumerate(pts): h = .45 + .1 * (i % 3); cyl("METAL", (x, y - .05, z), (x, y + h, z), .05, .05, 5, GALV, False); cyl("METAL", (x, y + h - .02, z), (x, y + h + .08, z), .10, .04, 6, GALV)


# ------------------------------------------------------------------------------------------------ shop interior
def room(x0, x1, z0, z1, F, C, lights, floor="FLOOR", fcol=WHITE, ccol=WHITE):
    part("Interior"); T(floor, [(x0, F, z1), (x1, F, z1), (x1, F, z0), (x0, F, z0)], fcol, UP); T("CEIL", [(x0, C, z0), (x1, C, z0), (x1, C, z1), (x0, C, z1)], ccol, (0, -1, 0))
    for x, z, a, b in lights: E("white", [(x + i * a / 2, C - .03, z + j * b / 2) for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))], (0, -1, 0))
    mark("FLOOR", ((x0 + x1) / 2, F - .15, (z0 + z1) / 2), AXES, (x1 - x0 + .36, .30, z1 - z0 + .36))


def coolers(w, u0, n, F, dw=.76):
    """Glass-door coolers: a lit header over framed doors with stocked shelves behind."""
    part("Interior"); u1 = u0 + n * dw; D = .72; w.b("PAINT", u0 - .05, u1 + .05, F + 2.06, F + 2.40, 0, D + .03, DARK); w.q("*ice", u0, u1, F + 2.14, F + 2.32, D + .034); w.b("METAL", u0 - .05, u1 + .05, F, F + .14, 0, D, CHAR)
    for s, u in ((-1, u0 - .05), (1, u1 + .05)): skin("PAINT", [w.p(u, F + .14, 0), w.p(u, F + .14, D), w.p(u, F + 2.06, D), w.p(u, F + 2.06, 0)], DARK, sc(w.u, s))
    for v in (F + .14, F + 1.99): w.b("METAL", u0, u1, v, v + .07, D - .05, D + .02, ALU, ends=False, bottom=v > F + 1)
    for k in range(n + 1): u = u0 + k * dw; w.b("METAL", u - .03, u + .03, F + .21, F + 1.99, D - .05, D + .02, ALU, top=False)
    for k in range(n): u = u0 + k * dw; a = (k % 6) / 6; S("COOLER", w.r(u + .03, u + dw - .03, F + .2, F + 2.0, D - .22), sub=(a, 0, a + .1665, 1)); w.q("METAL", u + .08, u + .11, F + .85, F + 1.35, D + .05, BLACK)
    glass(w.r(u0, u1, F + .21, F + 1.99, D), w.n); mark("BOX", w.p((u0 + u1) / 2, F + 1.2, D / 2), (w.u, UP, w.n), (u1 - u0 + .1, 2.4, D))


def gondola(x, z, L, axis, F, H=1.45):
    """Two-sided dry-goods aisle: stepped shelves of stock over price rails, with stocked end caps."""
    part("Interior"); A = (1, 0) if axis == "x" else (0, 1); n0 = (A[1], A[0]); R = AXES if axis == "x" else ((0, 0, 1.0), UP, (-1.0, 0, 0)); box("METAL", (x, F + .07, z), (L, .14, .86), CHAR, R); box("PAINT", (x, F + H / 2 + .1, z), (L, H - .06, .06), OFFW, R); st = (H - .22) / 4
    for s in (-1, 1):
        w = face_wall((x, z), (n0[0] * s, n0[1] * s), L)
        for k in range(4):
            v, d = F + .17 + st * k, .41 - .035 * k; w.q("*white" if k % 2 else "*cream", 0, L, v - .03, v + .012, d + .01); a = RNG.random() * .4; b = .25 * ((k + s) % 4)
            S("SHELF", w.r(0, L, v + .015, v + st - .06, d), sub=(a, b, min(1, a + L / 7), b + .25)); skin("PAINT", [w.p(0, v + st - .06, d), w.p(L, v + st - .06, d), w.p(L, v + st - .06, .03), w.p(0, v + st - .06, .03)], CHAR, UP)
        e = face_wall((x + A[0] * s * L / 2, z + A[1] * s * L / 2), (A[0] * s, A[1] * s), .80); e.b("METAL", 0, .80, F + .14, F + H, 0, .05, OFFW); S("SHELF", e.r(.04, .76, F + .2, F + H - .06, .055), sub=(.3 + .3 * s, 0, .48 + .3 * s, 1) if s < 0 else (.5, 0, .68, 1))
    mark("PROP", (x, F + H / 2, z), R, (L + .1, H, .86))


def counter(w, u0, u1, F):
    """Checkout along a wall: cigarette wall behind, counter with two registers, lottery case and a hot-food case."""
    part("Interior"); d0, d1 = 1.05, 1.68; w.b("PAINT", u0, u1, F, F + .92, d0, d1, STYLE[BR]["trim"], back=True); w.b("STEEL", u0 - .03, u1 + .03, F + .92, F + .97, d0 - .03, d1 + .04, CHAR, bottom=True); S("DELI", w.r(u0 + .1, min(u1 - .1, u0 + 2.6), F + .25, F + .78, d1 + .004))
    w.b("PAINT", u0, u1, F + .95, F + 2.35, .0, .16, DARK, bottom=True); S("CIGS", w.r(u0 + .04, u1 - .04, F + 1.0, F + 2.3, .165)); w.b("*white", u0, u1, F + 2.36, F + 2.44, .0, .22, bottom=True); w.b("METAL", u0, u1, F, F + .9, 0, .45, OFFW); t = F + .97
    for u in (u0 + .55, u1 - .8): w.b("PAINT", u - .2, u + .2, t, t + .12, d0 + .12, d0 + .5, BLACK); w.b("PAINT", u - .17, u + .17, t + .2, t + .46, d0 + .3, d0 + .34, BLACK, bottom=True, back=True); w.q("*ice", u - .15, u + .15, t + .22, t + .44, d0 + .344)
    u = (u0 + u1) / 2; w.b("STEEL", u - .32, u + .32, t, t + .10, d0 + .1, d1 - .06, CHROME); w.b("*amber", u - .30, u + .30, t + .10, t + .17, d0 + .14, d1 - .12); glass(w.r(u - .32, u + .32, t + .10, t + .46, d1 - .07), w.n); w.b("STEEL", u - .32, u + .32, t + .46, t + .50, d0 + .1, d1 - .05, CHROME, bottom=True)
    solid(w, u0, u1, F, F + 1.0, d0, d1, "PROP")


def coffee_bar(w, u0, L, F):
    part("Interior"); w.b("PAINT", u0, u0 + L, F, F + .88, 0, .62, CHAR); w.b("STEEL", u0 - .02, u0 + L + .02, F + .88, F + .93, 0, .66, STEELG, bottom=True); t = F + .93
    for k in range(int(L / .5)): u = u0 + .25 + k * .5; w.b("PAINT", u - .17, u + .17, t, t + .52, .08, .42, (BLACK, S_RED, STEELG)[k % 3]); w.q("*" + ("amber", "red", "ice")[k % 3], u - .13, u + .13, t + .32, t + .48, .424); w.b("STEEL", u - .14, u + .14, t, t + .03, .42, .56, CHROME)
    S("SHELF", w.r(u0, u0 + L, F + .10, F + .50, .624), sub=(0, .5, min(1, L / 4), .75)); w.b("PAINT", u0, u0 + L, t + .75, t + .78, 0, .30, OFFW, bottom=True); S("SHELF", w.r(u0 + .03, u0 + L - .03, t + .78, t + 1.04, .24), sub=(.3, 0, min(1, .3 + L / 5), .25)); solid(w, u0, u0 + L, F, F + .95, 0, .64, "PROP")


# ------------------------------------------------------------------------------------------------ things that stand around a store
def ice_box(w, u, y, d0=.06):
    part("Props"); w.b("PAINT", u - .78, u + .78, y + .12, y + 1.90, d0, d0 + .80, OFFW); w.b("METAL", u - .74, u + .74, y - .1, y + .12, d0 + .06, d0 + .72, BLACK, top=False); w.b("PAINT", u - .80, u + .80, y + 1.90, y + 2.02, d0, d0 + .84, srgb(30, 90, 180))
    for s in (-1, 1): a, b = sorted((u + s * .02, u + s * .74)); w.b("PAINT", a, b, y + .22, y + 1.80, d0 + .80, d0 + .84, OFFW, bottom=True); S("ICE", w.r(a + .04, b - .04, y + .30, y + 1.72, d0 + .845)); w.b("METAL", u + s * .07 - .015, u + s * .07 + .015, y + .85, y + 1.25, d0 + .845, d0 + .90, CHROME)
    solid(w, u - .78, u + .78, y, y + 2.0, d0, d0 + .84, "PROP")


def propane_cage(w, u, y, d0=.06, name="PROPANE"):
    part("Props"); w.b("METAL", u - .62, u + .62, y - .1, y + .10, d0, d0 + .70, CHAR); w.b("METAL", u - .62, u + .62, y + 1.60, y + 1.66, d0, d0 + .72, GALV, bottom=True); S(name, w.r(u - .58, u + .58, y + .12, y + 1.58, d0 + .30))
    for k in range(6): x = u - .61 + k * 1.195 / 5; w.b("METAL", x, x + .025, y + .10, y + 1.60, d0 + .67, d0 + .695, GALV, top=False)
    for v in (.55, 1.05): w.b("METAL", u - .62, u + .62, y + v, y + v + .03, d0 + .66, d0 + .70, GALV, ends=False, bottom=True)
    for s in (-1, 1): skin("METAL", [w.p(u + s * .62, y + .1, d0), w.p(u + s * .62, y + .1, d0 + .68), w.p(u + s * .62, y + 1.6, d0 + .68), w.p(u + s * .62, y + 1.6, d0)], GALV, sc(w.u, s))
    solid(w, u - .62, u + .62, y, y + 1.66, d0, d0 + .72, "PROP")


def trash_can(x, z, y, col):
    part("Props"); cyl("PAINT", (x, y, z), (x, y + .86, z), .27, .29, 9, col, False); cyl("PAINT", (x, y + .86, z), (x, y + .94, z), .31, .31, 9, DARK, False); cyl("PAINT", (x, y + .94, z), (x, y + 1.08, z), .31, .10, 9, DARK); mark("PROP", (x, y + .54, z), AXES, (.6, 1.08, .6))


def air_station(x, z, t):
    """Air and water machine on its plinth, with a coiled hose."""
    part("Props"); y = ly(x, z); R = yaw(t); P = lambda a, h, b: comb((x, y + h, z), (a, R[0]), (b, R[2])); box("CONC", P(0, .06, 0), (.9, .16, .7), OFFW, R); box("PAINT", P(0, .78, 0), (.56, 1.28, .40), srgb(200, 40, 40), R); S("AIR", [P(-.25, .55, .204), P(.25, .55, .204), P(.25, 1.36, .204), P(-.25, 1.36, .204)])
    tube("RUBBER", [P(.30 + .03 * math.sin(k), .85 + .16 * math.sin(k * 1.257), .05 + .16 * math.cos(k * 1.257)) for k in range(11)], .016, 4, BLACK); mark("PROP", P(0, .7, 0), R, (.6, 1.4, .5))


def sign_band(w, u0, u1, v0, v1, d, top, low=None, split=.0):
    """Shallow lit sign box along a facade; low: second colour for the bottom strip."""
    part("Signs"); m = v0 + (v1 - v0) * split
    if low: w.b(low, u0, u1, v0, m, 0, d + .03, bottom=True)
    w.b(top, u0, u1, m, v1, 0, d, bottom=not low)


def letters(name, w, um, v0, h, d):
    """Sign region centred at um, h metres tall, at its drawn proportions. Returns its width."""
    W = h * aspect(name); part("Signs"); S(name, w.r(um - W / 2, um + W / 2, v0, v0 + h, d)); return W


def board(w, name, u, v0, h, d0, d1, rim):
    """Sign box: a painted or glowing rim with the lettered face just proud of it."""
    W = h * aspect(name); part("Signs"); w.b(rim, u - W / 2 - .04, u + W / 2 + .04, v0 - .04, v0 + h + .04, d0, d1, BLACK, bottom=True); S(name, w.r(u - W / 2, u + W / 2, v0, v0 + h, d1 + .005)); return W


def window_signs(w, items, F):
    """Posters and a neon OPEN sign just inside the glass. items: (region, u, v above floor, height)."""
    for name, u, v, h in items: letters(name, w, u, F + v, h, -.094)


# ------------------------------------------------------------------------------------------------ Shell & Jacksons, 5820 NE Glisan
def shell():
    brand("shell"); r, q = FOOT[SHELL_C]["ring"], FOOT[SHELL_S]["ring"]; X0, X1, Z0, Z1 = span(r); cx, cz = (X0 + X1) / 2, (Z0 + Z1) / 2; TOP = dem(cx, cz) + FOOT[SHELL_C]["max"]; SOF = TOP - .92
    lot("shell", ((1427.3, 1438.2, -1746.0, -1733.2),)); cw = canopy([r[2], r[3], r[0], r[1]], SOF, TOP, [(a, b) for a in (.2, .8) for b in (.08, .36, .64, .92)], ((.08, .5, .92), (.17, .42, .66, .9)), ((3, .5), (1, .5)))
    for k, t in ((0, .5), (1, .84), (2, .5), (3, .16)): part("Signs"); w = cw[k]; pecten(w.p(w.L * t, SOF + .52, .05), w.u, UP, .50, .09, False)
    n = island(cx, -1745.6, 7.9, (-2.45, 2.45), (0,), 1, SOF, (1.05,)); island(cx, -1737.2, 7.9, (-2.45, 2.45), (0,), 1, SOF, (-1.05,))
    # --- Jacksons: painted block store facing the pumps across a walk; flat white roof, red band round the street sides
    A = [q[0], q[4], q[5], q[6], q[7], q[8], q[9], q[10]]; Nw, Ww, S1, Sa, S2, Sb, S3, Ew = ring_walls(A); ws = (Nw, Ww, S1, Sa, S2, Sb, S3, Ew); low = lowest(A); base = low - BURY; F = max(dem(*p) for p in A) + LOT + .04; C = F + 2.75; PAR = FOOT[SHELL_S]["surf"] + FOOT[SHELL_S]["avg"] + .08; top = PAR - .36; h = F + 2.32
    N_ops = [(.8, 3.2, F + .5, h, "win", 2), (3.6, 6.0, F + .5, h, "win", 2), (6.5, 8.5, F, h, "door", 2), (9.0, 12.0, F + .5, h, "win", 3), (12.4, 15.4, F + .5, h, "win", 3), (15.9, 18.3, F + .5, h, "win", 2)]
    facade(Nw, base, top, N_ops, "CMU", OFFW, F, C); facade(Ww, base, top, [(.9, 3.3, F + .5, h, "win", 2)], "CMU", OFFW, F, C); facade(Ew, base, top, [(6.6, 7.6, F, F + 2.1, "steel", 1)], "CMU", OFFW, F, C)
    for w, ops in ((S1, []), (Sa, []), (S2, [(3.6, 4.6, F, F + 2.1, "steel", 1)]), (Sb, []), (S3, [])): facade(w, base, top, ops, "CMU", OFFW, F, C, None)
    for w, m in zip(ws, ((1, 1), (1, 1), (1, -1), (-1, 1), (1, 1), (1, -1), (-1, 1), (1, 1))): parapet(w, PAR, .36, "PANEL", OFFW, m, "*sred")
    yr = PAR - .25; rc = srgb(218, 220, 222); roof((q[0], q[4], q[5], q[10]), yr, rc); roof((q[6], q[7], q[8], q[9]), yr, rc); hvac(1432.2, -1722.4, yr, 1.1, .9, .45); hvac(1441.8, -1721.9, yr, 1.5, 1.1, .5); vents(((1436.6, -1724.8), (1428.9, -1726.2), (1443.9, -1726.6)), yr)
    for a, b in ((0, 6.35), (8.65, Nw.L)): Nw.b("PAINT", a, b, low - .2, F + .36, 0, .035, S_GREY)
    Ww.b("PAINT", 0, Ww.L, low - .3, F + .36, 0, .035, S_GREY); [downspout(w, u, low, top, OFFW) for w, u in ((Nw, .3), (Nw, 20.4), (Ew, .3))]
    v0, v1 = F + 2.55, min(F + 3.55, top - .03); m = v0 + (v1 - v0) * .13
    for w in (Nw, Ww): sign_band(w, .0, w.L, v0, v1, .17, "*sred", "*yellow", .13)
    g = v1 - m - .08; letters("STORE", Nw, 7.5, m + .04, g, .176); letters("FOODS", Nw, 15.0, m + .16, g - .24, .176); letters("STORE", Ww, Ww.L / 2, m + .04, g, .176)
    window_signs(Nw, [("OPEN", 5.2, 1.5, .30), ("POST0", 1.5, .9, .66), ("POST1", 10.0, .9, .66), ("POST3", 13.5, .9, .66), ("POST2", 17.5, .9, .66), ("ATM", 2.6, 1.0, .5)], F); window_signs(Ww, [("POST1", 1.6, .9, .6), ("POST0", 2.7, .9, .6)], F)
    part("Forecourt"); drape("PADS", q[4][0], q[0][0], q[0][1] - 1.75, q[0][1] - .06, LOT + .03, OFFW); stoop(Nw, 6.3, 8.7, F); p = lambda u, d: Nw.p(u, 0, d); yy = lambda u, d=.5: ly(*p(u, d)[::2]) + .03
    ice_box(Nw, 2.1, yy(2.1)); propane_cage(Nw, 10.6, yy(10.6)); a = p(5.6, .5); trash_can(a[0], a[2], yy(5.6), S_RED); part("Props")
    for u in (.6, 3.2, 5.9, 9.1, 11.8, 14.4, 17.0, 19.6): a = p(u, 1.5); bollard(a[0], a[2], yy(u, 1.5))
    xa, xb, za, zb = q[4][0] + T_W, q[0][0] - T_W - .04, q[4][1] + T_W + .05, q[10][1] - T_W - .08; room(xa, xb, za, zb, F, C, [(x, z, .6, 1.3) for x in (1428.2, 1431.8, 1435.4, 1439.0, 1442.6) for z in (-1727.2, -1722.2)])
    part("Interior"); sw = Wall((xb, zb), (xa, zb)); sw.q("INWALL", 0, sw.L, F, C, 0); solid(sw, 0, sw.L, F, C, -.12, 0); coolers(sw, 1.0, 13, F); counter(Wall((xa, zb), (xa, za)), 2.3, 6.6, F); coffee_bar(Wall((xb, za), (xb, zb)), 2.6, 3.0, F)
    for z in (-1726.9, -1724.2): gondola(1438.6, z, 5.2, "x", F)
    gondola(1431.9, -1725.6, 2.6, "x", F)
    # --- beds, price sign and sculpted pecten on the NE 58th corner
    part("Forecourt"); planter([(1420.35, -1750.2), (1432.3, -1750.2), (1432.3, -1748.6), (1426.0, -1746.9), (1420.35, -1746.8)], [(1424.3, -1748.9, .5, .5, GREEN), (1426.0, -1749.2, .5, .46, GREEN2), (1427.8, -1749.0, .5, .5, GREEN), (1429.6, -1749.4, .48, .44, GREEN2), (1431.3, -1749.4, .44, .44, GREEN), (1423.0, -1747.7, .44, .40, GREEN2)])
    planter([(1461.35, -1749.9), (1464.3, -1749.9), (1464.3, -1737.5), (1462.2, -1737.5), (1461.35, -1738.5)], [(1463.5, -1748.8, .6, .7, GREEN), (1462.4, -1746.0, .45, .42, GREEN2), (1463.4, -1743.0, .5, .5, GREEN), (1462.5, -1740.4, .45, .42, GREEN2)], .15, "BARK", GRASS)
    planter([(1420.35, -1733.4), (1424.9, -1728.9), (1425.15, -1716.6), (1420.35, -1716.6)], [(1421.3 + 1.3 * i + .4 * (j % 2), -1729.2 + 2.1 * j, .52, .56, (GREEN, GREEN2)[(i + j) % 2]) for j in range(6) for i in range(3) if (i, j) != (2, 0)], .12, n=5)
    part("Signs"); sx, sz = 1421.9, -1748.7; y = ly(sx, sz); R = (.5, 0.0, -.866); foot = dem(sx, sz) - BURY; box("CONC", (sx, (foot + y + .52) / 2, sz), (1.9, y + .52 - foot, .62), OFFW, (R, UP, cross(R, UP)))
    for s in (-1, 1): a = comb((sx, y, sz), (s * .62, R)); beam("METAL", add(a, (0, .5, 0)), add(a, (0, 5.1, 0)), .13, .13, srgb(206, 208, 210))
    plate("PRICE", rrect(1.72, 3.88, .08, 2), (sx, y + 2.86, sz), R, UP, .34, ("PAINT", S_YEL)); pecten((sx, y + 5.98, sz), R, UP, 1.02, .26); mark("PROP", (sx, y + 2.5, sz), (R, UP, cross(R, UP)), (1.75, 5.0, .6))
    # --- ground markings, tank covers, bin store, lamps
    part("Forecourt"); lids([(1429.4, -1742.4, .30), (1433.0, -1742.5, .30), (1436.1, -1741.7, .30), (1429.6, -1736.2, .34), (1433.2, -1736.0, .34), (1436.3, -1736.9, .34)]); hatch(1448.9, 1452.7, -1729.5, -1725.6, 5)
    for z in (-1737.2, -1734.5, -1731.8, -1729.2, -1726.6, -1724.0): stripe(1459.2, z, 1463.9, z)
    for z in (-1735.85, -1733.15, -1730.5, -1727.9, -1725.3): wheel_stop(1463.9, z, math.pi / 2)
    stripe(1425.8, -1733.8, 1427.8, -1730.3); decal("ADA", 1455.0, -1727.5, 1.2, 1.2, (-1, 0)); part("Props"); x, z = 1458.5, -1718.6; y = ly(x, z); box("SEAM", (x, y + 1.15, z), (4.2, 2.5, 3.0), OFFW); box("METAL", (x, y + 2.45, z), (4.5, .10, 3.3), GALV, skip=""); mark("PROP", (x, y + 1.25, z), AXES, (4.2, 2.5, 3.0))
    light_pole(1424.2, -1731.6, math.pi / 2); light_pole(1463.4, -1722.6, -math.pi / 2); air_station(1454.6, -1717.4, math.pi)
    for a in ((1456.0, -1716.9), (1453.2, -1716.9)): bollard(*a)
    return [("Jacksons store", A, base), ("Shell columns", r, None)], TOP


# ------------------------------------------------------------------------------------------------ 76 & KC's Mini Mart, 6007 NE Glisan
def g76():
    brand("g76"); r, q = FOOT[G76_C]["ring"], FOOT[G76_S]["ring"]; X0, X1, Z0, Z1 = span(r); cx, cz = (X0 + X1) / 2, (Z0 + Z1) / 2; TOP = dem(cx, cz) + FOOT[G76_C]["max"]; SOF = TOP - .95
    lot("g76", ((1584.0, 1592.6, -1789.3, -1778.0),)); cw = canopy([r[2], r[3], r[0], r[1]], SOF, TOP, [(a, b) for a in (.14, .5, .86) for b in (.10, .36, .64, .90)], ((.37, .63), (.06, .27, .5, .75, .94)), ((3, .5), (0, .5)))
    for k, t in ((0, .5), (1, .84), (3, .16)): part("Signs"); disc("BALL", cw[k], cw[k].L * t, SOF + .52, .56, 0, .10, OFFW, 20)
    n = island(cx, -1785.9, 11.4, (-4.0, 4.0), (-1.85, 1.85), 1, SOF, (0,)); island(cx, -1779.5, 11.4, (-4.0, 4.0), (-1.85, 1.85), 1, SOF, (0,))
    # --- KC's on the county outline: stepped front under a deep white coping, brick-red plinth, orange and navy band
    A = list(q); ws = ring_walls(A); Nw, Ww, Wf, Wr, Sw, Er, Ef, Ew = ws; low = lowest(A); base = low - BURY; F = max(dem(*p) for p in A) + .03; C = F + 2.70; PAR = FOOT[G76_S]["surf"] + FOOT[G76_S]["avg"] + .25; top = PAR - .32; h = F + 2.25; brick = srgb(146, 74, 56)
    S_ops = [(.5, 3.9, F + .5, h, "win", 3), (4.5, 6.4, F, h, "door", 2), (7.0, 9.2, F + .5, h, "win", 2), (9.6, 11.8, F + .5, h, "win", 2)]
    facade(Sw, base, top, S_ops, "STUCCO", OFFW, F, C); facade(Ww, base, top, [(5.4, 8.2, F + .9, h, "win", 2)], "STUCCO", OFFW, F, C); facade(Wf, base, top, [(.35, 1.75, F + .5, h, "win", 1)], "STUCCO", OFFW, F, C); facade(Ef, base, top, [(.4, 2.8, F + .5, h, "win", 2)], "STUCCO", OFFW, F, C)
    for w in (Wr, Er): facade(w, base, top, [], "STUCCO", OFFW, F, C)
    for w in (Nw, Ew): facade(w, base, top, [], "CMU", OFFW, F, C)
    for w, m in zip(ws, ((1, 1), (1, 1), (1, -1), (-1, 1), (1, 1), (1, -1), (-1, 1), (1, 1))): parapet(w, PAR, .32, "PANEL", OFFW, m)
    yr = PAR - .25; dk = srgb(116, 118, 124); roof((q[0], q[1], q[2], q[7]), yr, dk); roof((q[3], q[4], q[5], q[6]), yr, dk); hvac(1600.9, -1798.4, yr, 1.5, 1.3, .55); hvac(1605.3, -1801.0, yr, 1.1, 1.0, .5); hvac(1607.1, -1798.8, yr, 1.2, 1.0, .5); part("Roof"); beam("METAL", (1601.6, yr + .5, -1799.0), (1604.8, yr + .5, -1800.8), .28, .28, GALV); box("PAINT", (1593.7, yr + .3, -1797.3), (.9, .6, 1.1), brick); vents(((1597.0, -1800.8), (1598.6, -1795.3)), yr)
    for w, gaps in ((Sw, ((0, 4.35), (6.55, Sw.L))), (Wf, ((0, Wf.L),)), (Ef, ((0, Ef.L),)), (Ww, ((0, Ww.L),))): [w.b("CMU", a, b, low - .2, F + .40, 0, .05, brick) for a, b in gaps]
    downspout(Nw, .3, low, top, OFFW); downspout(Ww, .3, low, top, OFFW); v0, v1 = F + 2.42, top - .03; m = v0 + (v1 - v0) * .14; g = v1 - m - .06
    for w in (Sw, Wf, Ef, Ww): sign_band(w, .02, w.L - .02, v0, v1, .14, "*orange", "*navy", .14)
    letters("STORE", Sw, Sw.L / 2, m + .03, g, .146); letters("FOODS", Ww, 4.4, m + .03, g, .146)
    window_signs(Sw, [("OPEN", 3.2, 1.5, .28), ("POST0", 1.1, .9, .62), ("POST2", 7.6, .9, .6), ("POST3", 8.6, .9, .6), ("POST1", 10.9, .9, .62), ("ATM", 2.2, .95, .5)], F); window_signs(Ef, [("POST2", 1.1, .9, .6)], F)
    # the walk rises to the floor the county outline needs; a long ramp keeps it gentle
    part("Forecourt"); drape("PADS", q[4][0], q[5][0], q[5][1] + .02, q[5][1] + 1.15, LOT + .03, OFFW); stoop(Sw, 4.2, 6.7, F, 2.3); p = lambda u, d: Sw.p(u, 0, d); yy = lambda u, d=.5: ly(*p(u, d)[::2]) + .03
    a = p(3.9, .45); trash_can(a[0], a[2], yy(3.9), O_76); part("Props")
    for u in (.5, 1.8, 3.1, 7.6, 9.2, 10.8): a = p(u, .95); bollard(a[0], a[2], yy(u, .95))
    a = Ef.p(1.6, 0, .4); ice_box(Ef, 1.75, ly(a[0], a[2])); a = Wf.p(1.0, 0, .4); propane_cage(Wf, 1.05, ly(a[0], a[2]))
    xa, xb, za, zb = q[1][0] + T_W + .02, q[0][0] - T_W - .02, q[1][1] + T_W + .05, q[2][1] - T_W - .02; L_ = [(x, z, .6, 1.3) for x in (1594.6, 1598.4, 1602.2, 1606.4) for z in (-1800.6, -1796.6)]; room(xa, xb, za, zb, F, C, L_); part("Interior"); fx0, fx1, fz = q[3][0] + T_W, q[6][0] - T_W, q[4][1] - T_W - .02
    T("FLOOR", [(fx0, F, fz), (fx1, F, fz), (fx1, F, zb), (fx0, F, zb)], WHITE, UP); T("CEIL", [(fx0, C, zb), (fx1, C, zb), (fx1, C, fz), (fx0, C, fz)], WHITE, (0, -1, 0)); mark("FLOOR", ((fx0 + fx1) / 2, F - .15, (fz + zb) / 2), AXES, (fx1 - fx0 + .3, .30, fz - zb + .3))
    coolers(Wall((xa, za), (xb, za)), 4.2, 12, F); counter(Wall((xa, zb), (xa, za)), 2.1, 6.3, F); coffee_bar(Wall((xb, za), (xb, zb)), 2.6, 3.0, F)
    for x in (1600.2, 1603.0): gondola(x, -1797.4, 4.2, "z", F)
    # --- lean-to bin store on the east wall
    part("Building"); x0, x1, z0, z1 = q[0][0] + .02, 1613.5, -1802.4, -1793.7; lo = lowest([(x0, z0), (x1, z0), (x1, z1), (x0, z1)]) - BURY; e = ly(x0, z0) + 2.95; e1 = e - .5; zz = lambda a, b, c: [(a, lo, c), (b, lo, c), (b, e1 if b == x1 else e, c), (a, e1 if a == x1 else e, c)]
    T("SEAM", zz(x0, x1, z1), S_GREY, (0, 0, 1)); T("SEAM", zz(x0, x1, z0), S_GREY, (0, 0, -1)); T("SEAM", [(x1, lo, z1), (x1, lo, z0), (x1, e1, z0), (x1, e1, z1)], S_GREY, (1, 0, 0), (0, 0, -1.0)); T("SEAM", [(x0, e + .04, z1 + .15), (x1 + .2, e1, z1 + .15), (x1 + .2, e1, z0 - .15), (x0, e + .04, z0 - .15)], srgb(92, 100, 108), UP, (0, 0, -1.0))
    f = Wall((x0, z1), (x1, z1)); [f.b("METAL", u, u + 1.5, ly(1611.5, z1) + .08, ly(1611.5, z1) + 2.0, 0, .05, CHAR) for u in (.35, 1.95)]; mark("BOX", ((x0 + x1) / 2, (lo + e) / 2, (z0 + z1) / 2), AXES, (x1 - x0, e - lo, z1 - z0))
    # --- corner bed with the price cabinet and the orange ball on its mast, beds under the canopy edge and along NE 60th
    part("Forecourt"); planter([(1577.4, -1781.0), (1580.5, -1780.2), (1583.2, -1777.4), (1584.2, -1774.25), (1577.4, -1774.25)], [(1578.3, -1779.9, .55, .55, GREEN), (1580.6, -1778.9, .5, .46, GREEN2), (1582.3, -1776.9, .5, .5, GREEN), (1583.0, -1775.1, .44, .40, GREEN2), (1581.1, -1775.1, .36, .30, srgb(196, 72, 60)), (1578.1, -1777.9, .36, .30, srgb(196, 72, 60))])
    for xs, c in (((1592.6, 1599.3), 4), ((1605.8, 1611.2), 3)): planter([(xs[0], -1775.3), (xs[1], -1775.3), (xs[1], -1774.2), (xs[0], -1774.2)], [(xs[0] + (xs[1] - xs[0]) * (k + .5) / c, -1774.75, .46, .40 + .06 * (k % 2), (GREEN, GREEN2)[k % 2]) for k in range(c)], .12, n=5)
    planter([(1577.4, -1801.2), (1579.9, -1801.2), (1579.9, -1790.8), (1577.4, -1790.8)], [(1578.6, -1799.6, .7, .8, GREEN), (1578.7, -1795.8, .62, .6, GREEN2), (1578.6, -1792.3, .7, .76, GREEN)], .12); planter([(1577.4, -1804.3), (1591.0, -1804.3), (1591.0, -1802.2), (1577.4, -1802.2)], [(1579.2 + 2.5 * k, -1803.2, .8, .9 + .1 * (k % 2), (GREEN2, GREEN)[k % 2]) for k in range(5)], .12)
    part("Signs"); sx, sz = 1579.6, -1776.2; y = ly(sx, sz); R = (.7071, 0.0, -.7071); H = 7.55; rb = 1.28; cyl("CONC", (sx, dem(sx, sz) - BURY, sz), (sx, y + .42, sz), .46, .42, 12); tube("PAINT", [(sx, y + .42, sz), (sx, y + 4.9, sz), (sx, y + 5.0, sz), (sx, y + H - rb + .06, sz)], [.17, .17, .13, .12], 9, O_NAVY)
    cyl("PAINT", (sx, y + H - rb - .10, sz), (sx, y + H - rb + .07, sz), .15, .40, 12, OFFW, False); ball76_mesh((sx, y + H, sz), R, rb, 20, 6); plate("PRICE", rrect(1.52, 3.43, .10, 2), (sx, y + 3.02, sz), R, UP, .48, ("PAINT", OFFW)); mark("POLE", (sx, y, sz), AXES, (.9, 8.8, .9))
    part("Forecourt"); lids([(x, z, .30) for x in (1586.0, 1589.4) for z in (-1788.0, -1784.0)] + [(1587.7, -1779.6, .26)])
    for x in (1581.6, 1584.3, 1587.0, 1589.7): stripe(x, -1801.9, x, -1797.2)
    for x in (1582.95, 1585.65, 1588.35): wheel_stop(x, -1801.7)
    decal("ADA", 1588.35, -1798.8, 1.2, 1.2, (0, -1)); light_pole(1581.0, -1789.9, math.pi / 2); light_pole(1619.9, -1783.4, -math.pi / 2); air_station(1619.3, -1787.3, -math.pi / 2)
    for a in ((1619.1, -1788.9), (1619.1, -1785.7)): bollard(*a)
    return [("KC's store", A, base), ("76 columns", r, None)], TOP


def span(ring):
    return min(p[0] for p in ring), max(p[0] for p in ring), min(p[1] for p in ring), max(p[1] for p in ring)


def ring_walls(ring):
    """Every surveyed edge as a wall seen from outside (the county rings run NE, NW, SW, SE)."""
    return [Wall(ring[i], ring[(i + 1) % len(ring)]) for i in range(len(ring))]


def glisan_gas():
    a, ta = shell(); b, tb = g76(); return {"skirts": a + b, "tops": (ta, tb)}


# ------------------------------------------------------------------------------------------------ small furniture shared by the tavern and the supermarket
def frame_of(x, y, z, t):
    R = yaw(t); return R, lambda a, h, b: comb((x, y + h, z), (a, R[0]), (b, R[2]))


def hvac_mark(x, z, y): mark("PROP", (x, y + .5, z), AXES, (1.5, 1.0, 1.2))


def aframe(x, z, y, t):
    """Folding pavement sign, both faces printed."""
    part("Signs"); R, P = frame_of(x, y, z, t)
    for s in (1, -1): S("AFRAME", [P(-s * .31, .06, s * .28), P(s * .31, .06, s * .28), P(s * .31, 1.00, s * .03), P(-s * .31, 1.00, s * .03)]); [beam("PAINT", P(a, 0, s * .29), P(a, 1.04, s * .025), .035, .03, OFFW) for a in (-.325, .325)]
    beam("PAINT", P(-.34, 1.04, 0), P(.34, 1.04, 0), .07, .04, OFFW, True); mark("PROP", P(0, .5, 0), R, (.66, 1.0, .55))


def pendant(x, z, top, drop, r=.20, col=BLACK):
    """Enamel shade on a cord with a bright lens."""
    beam("RUBBER", (x, top, z), (x, top - drop, z), .018, .018, BLACK); tube("METAL", [(x, top - drop + .10, z), (x, top - drop, z), (x, top - drop - .08, z)], [.03, .05, r], 9, col); E("glow", [(x + r * .92 * math.cos(.6981 * k), top - drop - .07, z + r * .92 * math.sin(.6981 * k)) for k in range(9)], (0, -1, 0))
    tube("*glow", [(x, top - drop - .06, z), (x, top - drop - .13, z), (x, top - drop - .17, z)], [.05, .05, .02], 5)


def picnic(x, z, y, t, shade=None):
    """Heavy timber picnic table, long axis on local z; optional market umbrella."""
    part("Props"); R, P = frame_of(x, y, z, t); wd = srgb(208, 150, 96); L = 1.80; box("WOOD", P(0, .74, 0), (.74, .05, L), wd, R, "")
    for s in (-1, 1): box("WOOD", P(s * .66, .44, 0), (.27, .05, L), wd, R, "")
    for b in (-.58, .58):
        for s in (-1, 1): beam("WOOD", P(s * .22, .72, b), P(s * .60, 0, b), .045, .10, tint(wd, .88))
        beam("WOOD", P(-.78, .385, b + .05), P(.78, .385, b + .05), .045, .09, tint(wd, .88), True)
    mark("PROP", P(0, .4, 0), R, (1.56, .78, L))
    if shade:
        tube("WOOD", [P(0, .76, 0), P(0, 2.45, 0)], .024, 5, wd); r = [P(1.06 * math.cos(.7854 * k), 2.08, 1.06 * math.sin(.7854 * k)) for k in range(8)]; top = P(0, 2.50, 0); c = P(0, 2.2, 0)
        for k in range(8): a, b = r[k], r[(k + 1) % 8]; o = (a[0] + b[0] - 2 * c[0], 1.5, a[2] + b[2] - 2 * c[2]); q = [a, b, top]; skin("PAINT", q, tint(shade, 1.0 if k % 2 else .93), o); skin("PAINT", [add(p, (0, -.02, 0)) for p in q], tint(shade, .72), sc(o, -1)); skin("PAINT", [add(a, (0, -.14, 0)), add(b, (0, -.14, 0)), b, a], tint(shade, .9), (o[0], 0, o[2]))


def chair(x, z, y, t, col):
    R, P = frame_of(x, y, z, t); box("WOOD", P(0, .45, 0), (.40, .035, .40), col, R, ""); box("WOOD", P(0, .78, -.19), (.40, .22, .03), col, R, "b")
    for a in (-.17, .17): beam("METAL", P(a, 0, .17), P(a, .44, .17), .028, .028, DARK); beam("METAL", P(a, 0, -.19), P(a, .80, -.19), .028, .028, DARK)


def table(x, z, y, seats, t=0.0):
    box("WOOD", (x, y + .74, z), (.80, .045, .80), OAK, yaw(t), ""); tube("METAL", [(x, y, z), (x, y + .03, z), (x, y + .035, z), (x, y + .72, z)], [.26, .24, .04, .04], 5, DARK)
    for k in range(seats): a = t + 6.2832 * k / seats; chair(x + .66 * math.sin(a), z + .66 * math.cos(a), y, a + math.pi, BROWN)
    mark("PROP", (x, y + .38, z), yaw(t), (.8, .76, .8))


def stool(x, z, y):
    cyl("WOOD", (x, y + .72, z), (x, y + .77, z), .19, .19, 7, OAK); [beam("METAL", (x + a * .10, y + .72, z + b * .10), (x + a * .20, y, z + b * .20), .026, .026, STEELG) for a in (-1, 1) for b in (-1, 1)]


def bicycle(x, z, y, t, col):
    """Front wheel towards local +z."""
    part("Props"); R, P = frame_of(x, y, z, t)
    for b in (-.52, .52):
        ring = [P(0, .34 + .33 * math.sin(.6283 * k), b + .33 * math.cos(.6283 * k)) for k in range(11)]; tube("RUBBER", ring, .022, 3, BLACK)
        for a in (0, 1.0472, 2.0944): beam("METAL", P(0, .34 + .31 * math.sin(a), b + .31 * math.cos(a)), P(0, .34 - .31 * math.sin(a), b - .31 * math.cos(a)), .008, .008, ALU)
    bb, seat, head = (.0, .30, -.08), (0, .82, -.22), (0, .80, .36)
    for p, q in ((bb, seat), (bb, head), (seat, head), (bb, (0, .34, -.52)), (seat, (0, .34, -.52)), (head, (0, .34, .52))): beam("PAINT", P(*p), P(*q), .03, .03, col)
    beam("PAINT", P(0, .80, .36), P(0, .98, .33), .025, .025, BLACK); beam("RUBBER", P(-.27, .98, .33), P(.27, .98, .33), .025, .025, BLACK, True); box("RUBBER", P(0, .90, -.24), (.13, .05, .25), BLACK, R, "")


# ------------------------------------------------------------------------------------------------ Tabor Tavern, 5325 E Burnside
def tavern():
    brand("tt"); q = FOOT[TAVERN]["ring"]; SE, NE, NW, SW = q[1], q[2], q[3], q[4]; A = [NE, NW, SW, SE]; Nw, Ww, Sw, Ew = ring_walls(A); low = lowest(A); base = low - BURY
    F = max(dem(*p) for p in A) + .06; C = F + 2.95; PAR = FOOT[TAVERN]["surf"] + FOOT[TAVERN]["avg"]; TOP = FOOT[TAVERN]["surf"] + FOOT[TAVERN]["max"]; top = PAR - .12; s0, s1 = F + .55, F + 2.35
    ops = [(3.10, 5.35, s0, s1, "win", 1), (5.60, 7.50, s0, s1, "win", 1), (7.75, 9.65, F, s1, "wood", 2), (9.90, 11.70, s0, s1, "win", 2), (11.95, 14.60, s0, s1, "win", 3)]
    facade(Sw, base, top, ops, "PLANK", OLIVE2, F, C, BUTTER, BROWN, BROWN); facade(Ww, base, top, [], "CMU", OLIVE, F, C, BUTTER); facade(Ew, base, top, [], "CMU", OLIVE, F, C, TERRA); facade(Nw, base, top, [(3.0, 4.0, F, F + 2.1, "steel", 1), (11.4, 12.6, F + 1.3, F + 1.9, "steel", 1)], "CMU", OLIVE, F, C, None)
    for w in (Nw, Ww, Sw, Ew): parapet(w, PAR, .12, "METAL", BROWN, drop=.32)
    # dark brown boards: head, sill rail, posts between the lights, base
    part("Building"); Sw.b("WOOD", 2.9, 14.8, s1, s1 + .16, 0, .035, BROWN, bottom=True); [Sw.b("WOOD", a, b, F + .40, F + .55, 0, .035, BROWN, bottom=True) for a, b in ((2.9, 7.6), (9.8, 14.8))]; [Sw.b("WOOD", a, b, low - .2, F + .12, 0, .03, BROWN) for a, b in ((0, 7.6), (9.8, Sw.L))]
    for a, b in ((2.90, 3.10), (5.35, 5.60), (7.50, 7.75), (9.65, 9.90), (11.70, 11.95), (14.60, 14.80)): Sw.b("WOOD", a, b, F + .12, s1, 0, .03, BROWN, top=False)
    for u in (.05, 2.75, 15.5, Sw.L - .2): Sw.b("WOOD", u, u + .12, F + .12, min(top, F + 2.6 if 2 < u < 16 else top), 0, .025, OLIVE)
    for a, b in ((.17, 2.75), (15.62, Sw.L - .2)): Sw.b("WOOD", a, b, F + .78, F + .90, 0, .025, BROWN, bottom=True)
    part("Signs"); Sw.b("PAINT", 8.52, 8.88, F + 2.385, F + 2.475, .035, .05, BLACK, bottom=True); S("ADDR", Sw.r(8.55, 8.85, F + 2.39, F + 2.47, .056))
    # shingle mansard, hipped at both ends
    part("Mansard"); u0, u1 = 2.86, 15.42; D, e, v0, v1 = 2.05, .95, F + 2.62, TOP - .05; g = lambda u, d, v: Sw.p(u, v, d); f = v0 + .17
    T("WOOD", [g(u0, 0, v0), g(u1, 0, v0), g(u1, D, v0), g(u0, D, v0)], TERRA, (0, -1, 0), Sw.u); skin("WOOD", Sw.r(u0, u1, v0, f, D), BROWN)
    for u, k in ((u0, -1), (u1, 1)): o = sc(Sw.u, k); skin("WOOD", [g(u, 0, v0), g(u, D, v0), g(u, D, f), g(u, 0, f)], BROWN, o); T("SHINGLE", [g(u, 0, f), g(u, D, f), g(u - k * e, D - e, v1), g(u - k * e, 0, v1)], TILE, o); beam("SHINGLE", g(u, D, f), g(u - k * e, D - e, v1), .17, .05, tint(TILE, .86)); r = u - k * e * (PAR - f) / (v1 - f); b_ = -1.35; T("SHINGLE", [g(r, 0, PAR), g(r, b_, PAR), g(u - k * e, b_, v1), g(u - k * e, 0, v1)], TILE, o); i_ = u - k * (e + .32); skin("PAINT", [g(i_, -.45, PAR - .32), g(i_, b_, PAR - .32), g(i_, b_, TOP), g(i_, -.45, TOP)], BROWN, sc(o, -1)); skin("METAL", [g(u - k * (e - .05), -.48, TOP - .004), g(u - k * (e - .05), b_, TOP - .004), g(i_, b_, TOP - .004), g(i_, -.48, TOP - .004)], BROWN, UP); skin("PAINT", [g(r, b_, PAR - .32), g(i_, b_, PAR - .32), g(i_, b_, TOP - .004), g(u - k * e, b_, TOP - .004)], BROWN, sc(Sw.n, -1)); skin("PAINT", [g(r, 0, PAR - .32), g(r, b_, PAR - .32), g(r, b_, PAR), g(r, 0, PAR)], BROWN, o)
    T("SHINGLE", [g(u0, D, f), g(u1, D, f), g(u1 - e, D - e, v1), g(u0 + e, D - e, v1)], TILE, add(Sw.n, UP), Sw.u); Sw.b("METAL", u0 + e - .05, u1 - e + .05, v1, TOP, -.48, D - e + .06, BROWN, bottom=True); skin("PAINT", Sw.r(u0 + e, u1 - e, PAR - .32, v1, -.45), tint(OFFW, .8), sc(Sw.n, -1))
    for k in range(6): part("Mansard"); p = g(3.9 + 2.15 * k, 1.05, 0); pendant(p[0], p[2], v0, .40)
    mark("BOX", Sw.p((u0 + u1) / 2, (v0 + v1) / 2, D / 2), (Sw.u, UP, Sw.n), (u1 - u0, v1 - v0, D))
    # roof plant where the ortho shows it
    yr = PAR - .32; roof(A, yr, OFFW)
    for x, z, a, b, h in ((1092.4, -1383.1, 1.5, 1.2, .7), (1097.7, -1379.3, 1.3, 1.1, .6), (1100.3, -1383.2, .9, .8, .5)): hvac(x, z, yr, a, b, h); hvac_mark(x, z, yr)
    vents(((1090.3, -1383.6), (1088.4, -1379.4), (1095.0, -1376.3)), yr)
    # painted wall sign, its blocks in step with the wall's
    w_ = 2.0 * aspect("TTWALL"); yb = round((low + 2.1 - .3) / .4) * .4 + .3; z0 = round((Ww.p(8.7, 0)[2] - w_ / 2) / .4) * .4; a = z0 - Ww.o[2]; part("Signs"); S("TTWALL", Ww.r(a, a + w_, yb, yb + 2.0, .012))
    # patio
    part("Patio"); drape("PADS", SW[0], SE[0], SE[1] + .15, SE[1] + 2.35, LOT, OFFW); stoop(Sw, 7.6, 9.8, F, 1.3); slab(SW[0], SE[0], SE[1], SE[1] + 2.35, LOT)
    for k, u in enumerate((3.9, 6.1, 11.42, 13.58, 15.6)): p = Sw.p(u, 0, 1.22); picnic(p[0], p[2], ly(p[0], p[2]), 0, CREAM if k in (2, 3) else None)
    p = Sw.p(10.3, 0, 3.15); aframe(p[0], p[2], ly(p[0], p[2]), .35); p = Sw.p(10.15, 0, .42); trash_can(p[0], p[2], ly(p[0], p[2]), CHAR)
    part("Patio"); a, b = Sw.p(16.65, 0, .2), Sw.p(17.95, 0, 1.0); planter([(a[0], a[2]), (b[0], a[2]), (b[0], b[2]), (a[0], b[2])], [(a[0] + .36 + .58 * k, (a[2] + b[2]) / 2, .40, .62 + .1 * k, (GREEN, GREEN2)[k]) for k in range(2)], .30)
    # bicycle rail under the sign
    part("Props"); p = Sw.p(.75, 0, .75); y = ly(p[0], p[2]); tube("WOOD", [(p[0], y - .05, p[2]), (p[0], y + .24, p[2]), (p[0], y + .50, p[2])], [.34, .40, .37], 10, srgb(150, 110, 80)); skin("BARK", [(p[0] + .36 * math.cos(.6283 * k), y + .47, p[2] + .36 * math.sin(.6283 * k)) for k in range(10)], WHITE, UP); blob((p[0], y + .44, p[2]), .42, .52, srgb(206, 186, 120), 7); mark("PROP", (p[0], y + .4, p[2]), AXES, (.8, .9, .8))
    for k in range(4): p = Ww.p(6.9 + 1.0 * k, 0, 1.05); y = ly(p[0], p[2]); tube("METAL", [(p[0] + a, y + h, p[2]) for a, h in ((-.36, -.05), (-.36, .66), (-.22, .82), (.22, .82), (.36, .66), (.36, -.05))], .028, 5, GALV); mark("PROP", (p[0], y + .42, p[2]), AXES, (.8, .84, .1))
    for u, c, t in ((7.12, srgb(60, 64, 70), math.pi / 2), (8.12, srgb(226, 228, 228), math.pi / 2), (9.12, srgb(40, 120, 90), math.pi / 2), (10.12, srgb(110, 180, 200), -math.pi / 2)): p = Ww.p(u, 0, 1.0); bicycle(p[0], p[2], ly(p[0], p[2]), t, c)
    # lean-to bin store on the west wall
    part("Building"); x0, x1, z0, z1 = 1082.65, NW[0] - .01, -1382.7, -1381.0; lo = lowest([(x0, z0), (x1, z0), (x1, z1), (x0, z1)]) - BURY; h0, h1 = F + 1.75, F + 2.15
    for z, o in ((z0, -1), (z1, 1)): T("PLANK", [(x0, lo, z), (x1, lo, z), (x1, h1, z), (x0, h0, z)], OLIVE2, (0, 0, o))
    T("PLANK", [(x0, lo, z0), (x0, lo, z1), (x0, h0, z1), (x0, h0, z0)], OLIVE2, (-1, 0, 0)); T("SEAM", [(x0 - .12, h0, z1 + .12), (x1, h1 + .03, z1 + .12), (x1, h1 + .03, z0 - .12), (x0 - .12, h0, z0 - .12)], CHAR, UP); mark("BOX", ((x0 + x1) / 2, (lo + h1) / 2, (z0 + z1) / 2), AXES, (x1 - x0, h1 - lo, z1 - z0))
    # --- bar room
    xa, xb, zb, zf = NW[0] + T_W + .02, SE[0] - T_W - .05, -1381.6, SW[1] - T_W - .12; room(xa, xb, zb, zf, F, C, [], "DFLOOR", srgb(176, 168, 158), srgb(92, 84, 78)); B = Wall((xa, zb), (xb, zb)); B.q("INWALL", 0, B.L, F, C, 0, TERRA); solid(B, 0, B.L, F, C, -.12, 0)
    X = lambda x: x - xa; part("Interior"); b0, b1, c0, c1 = X(1089.9), X(1096.5), X(1090.3), X(1101.4); W = (b1 - b0) / 3
    B.b("WOOD", b0, b1, F, F + .92, 0, .55, BROWN); B.b("WOOD", b0 - .03, b1 + .03, F + .92, F + .97, 0, .60, OAK, bottom=True); B.b("WOOD", b0 - .1, b1 + .1, F + 2.52, F + 2.72, 0, .38, BROWN, bottom=True)
    for k in range(3): u = b0 + k * W; S("BOTTLES", B.r(u + .09, u + W - .09, F + 1.02, F + 2.48, .06), sub=(k / 3 + .002, 0, (k + 1) / 3 - .002, 1)); [B.b("WOOD", u + .09, u + W - .09, F + v, F + v + .035, .06, .30, OAK, ends=False, bottom=True) for v in (1.46, 1.95)]
    for k in range(4): u = b0 + k * W; B.b("WOOD", u - .09, u + .09, F + .97, F + 2.52, 0, .34, BROWN, top=False)
    T("WOOD", B.r(c0, c1, F, F + 1.02, 1.96), BARN, B.n, UP); [T("WOOD", [B.p(u, F, 1.5), B.p(u, F, 1.96), B.p(u, F + 1.02, 1.96), B.p(u, F + 1.02, 1.5)], BARN, sc(B.u, k), UP) for u, k in ((c0, -1), (c1, 1))]; skin("PAINT", B.r(c0, c1, F, F + 1.02, 1.5), BLACK, sc(B.n, -1)); B.b("*ember", c0 + .1, c1 - .1, F + .99, F + 1.015, 1.97, 2.0, top=False, bottom=True); B.b("WOOD", c0 - .1, c1 + .1, F + 1.02, F + 1.09, 1.42, 2.28, OAK, bottom=True, back=True); B.b("METAL", c0 + .05, c1 - .05, F + .18, F + .22, 2.10, 2.14, CHROME, bottom=True, back=True); solid(B, c0, c1, F, F + 1.08, 1.45, 2.2, "PROP")
    u = b0 + .5 * W; B.b("STEEL", u - .75, u + .75, F + 1.42, F + 1.50, 1.62, 1.70, CHROME, bottom=True, back=True); [B.b("STEEL", u + a - .03, u + a + .03, F + 1.09, F + 1.42, 1.63, 1.69, CHROME, top=False, back=True) for a in (-.6, .6)]; [B.b("PAINT", u - .68 + .17 * k, u - .64 + .17 * k, F + 1.50, F + 1.72, 1.65, 1.69, (O_RED, S_YEL, GREEN, OFFW, O_NAVY, O_76)[k % 6], back=True) for k in range(9)]
    for k in range(8): p = B.p(c0 + .8 + 1.35 * k, 0, 2.62); stool(p[0], p[2], F)
    for k in range(4): p = B.p(c0 + 1.3 + 2.8 * k, 0, 1.9); pendant(p[0], p[2], C, .85, .16, srgb(150, 70, 40))
    a = X(1096.95); B.b("WOOD", a - .1, a + 2.1, F + 1.0, F + 2.15, 0, .10, BROWN, bottom=True); B.q("*cream", a, a + 2.0, F + 1.1, F + 2.05, .105); B.b("STEEL", a, a + 2.0, F + 1.04, F + 1.10, 0, .36, GALV, bottom=True); [B.b("STEEL", a + .15 + .45 * k, a + .42 + .45 * k, F + 1.42, F + 1.50, .11, .2, GALV, bottom=True) for k in range(4)]
    u = X(1101.3); B.b("PAINT", u - .55, u + .55, F + 1.75, F + 2.40, .02, .09, BLACK, bottom=True); S("TV", B.r(u - .51, u + .51, F + 1.79, F + 2.36, .095)); disc("CLOCK", B, X(1097.9), F + 2.50, .22, 0, .05, BROWN, 14)
    w = Wall((xa, zf), (xa, zb)); w.b("WOOD", 0, w.L, F, F + 1.0, 0, .035, BARN); h = 1.45; W = h * aspect("CHALK"); part("Signs"); w.b("WOOD", 4.0 - .06, 4.0 + W + .06, F + 1.19, F + 1.25 + h + .06, 0, .04, BROWN, bottom=True); S("CHALK", w.r(4.0, 4.0 + W, F + 1.25, F + 1.25 + h, .045)); h = 1.2; W = h * aspect("TROLLEY"); w.b("WOOD", 1.15, 1.25 + W, F + 1.25, F + 1.35 + h, 0, .04, BLACK, bottom=True); S("TROLLEY", w.r(1.2, 1.2 + W, F + 1.3, F + 1.3 + h, .045))
    w = Wall((xb, zb), (xb, zf)); part("Interior"); w.b("WOOD", 0, w.L, F, F + 1.0, 0, .035, BARN); part("Signs")
    for k in range(3): u = 3.0 + 1.55 * k; w.b("WOOD", u - .05, u + 1.17, F + 1.35, F + 2.15, 0, .03, BLACK, bottom=True); S("TROLLEY", w.r(u, u + 1.12, F + 1.4, F + 2.1, .035), sub=((0, .1, 1, 1), (.0, 0, .6, .6), (.4, .2, 1, .8))[k])
    part("Interior")
    for x in (1090.0, 1095.0, 1100.0): box("PAINT", (x, C - .09, -1376.6), (2.4, .05, 1.2), srgb(112, 88, 136), skip="t")
    for u0_, u1_ in ((3.2, 5.3), (5.65, 7.45), (10.0, 11.6), (12.1, 14.4)):                      # booths under the windows
        m = (u0_ + u1_) / 2; p = Sw.p(m, 0, -.98); box("WOOD", (p[0], F + .74, p[2]), (.70, .05, 1.15), OAK, skip=""); beam("METAL", (p[0], F, p[2]), (p[0], F + .72, p[2]), .08, .08, DARK); mark("PROP", (p[0], F + .5, p[2]), AXES, (1.9, 1.0, 1.25))
        for s in (-1, 1): box("PAINT", (p[0] + s * .74, F + .23, p[2]), (.46, .46, 1.2), srgb(96, 44, 36)); box("PAINT", (p[0] + s * .97, F + .55, p[2]), (.10, 1.10, 1.2), BROWN)
    for x, z, n, t in ((1087.0, -1378.4, 2, .0), (1089.3, -1376.6, 2, .8), (1093.9, -1376.7, 2, .2), (1096.9, -1376.5, 2, 1.2), (1099.9, -1376.7, 2, .5)): table(x, z, F, n, t)
    for x, z in ((1087.2, -1377.9), (1093.9, -1376.4), (1099.9, -1376.4)): pendant(x, z, C, .7, .18)
    return [("Tabor Tavern", A, base), ("tavern lean-to", [(1082.65, -1382.7), (1085.2, -1382.7), (1085.2, -1381.0), (1082.65, -1381.0)], lo)], TOP


# ------------------------------------------------------------------------------------------------ supermarket kit
def rack(x0, x1, z0, z1, y, nx, h=1.05):
    """Refrigeration condenser: coil box on legs under a row of fans."""
    part("Roof"); cx, cz, sx, sz = (x0 + x1) / 2, (z0 + z1) / 2, x1 - x0, z1 - z0; box("METAL", (cx, y + .45 + h / 2, cz), (sx, h, sz), GALV, skip="")
    for a in (x0 + .12, x1 - .12):
        for b in (z0 + .12, z1 - .12): box("METAL", (a, y + .2, b), (.12, .5, .12), STEELG, skip="bt")
    for i in range(nx): a, r = x0 + sx * (i + .5) / nx, .44 * min(sx / nx, sz); cyl("METAL", (a, y + .45 + h, cz), (a, y + .58 + h, cz), r, r, 9, STEELG, False); S("FAN", [(a + p * r * .9, y + .56 + h, cz - q * r * .9) for p, q in ((-1, -1), (1, -1), (1, 1), (-1, 1))])
    mark("PROP", (cx, y + .8, cz), AXES, (sx, 1.6, sz))


def duct(pts, y, s=.5):
    """Square galvanised duct on timber sleepers."""
    part("Roof")
    for p, q in zip(pts, pts[1:]): beam("METAL", (p[0], y + .25 + s / 2, p[1]), (q[0], y + .25 + s / 2, q[1]), s, s, GALV, True); box("WOOD", ((p[0] + q[0]) / 2, y + .11, (p[1] + q[1]) / 2), (s + .2, .26, s + .2), OAK, skip="bt")


def carts(x, z, y, t, n, grip):
    """A nested line of shopping carts: wire basket, chassis, grip and castors."""
    part("Props"); R = yaw(t)
    for k in range(n):
        P = lambda a, h, b: comb((x, y + h, z), (a, R[0]), (b - .30 * k, R[2])); lo, hi = ((-.20, .56, -.36), (.20, .56, -.36), (.20, .52, .34), (-.20, .52, .34)), ((-.25, .98, -.46), (.25, .98, -.46), (.25, .90, .42), (-.25, .90, .42))
        for i, j in ((0, 1), (1, 2), (2, 3), (3, 0)):
            if k and (i, j) == (2, 3): continue
            q = [P(*lo[i]), P(*lo[j]), P(*hi[j]), P(*hi[i])]; S("WIRE", q); S("WIRE", [q[1], q[0], q[3], q[2]])
        beam("PAINT", P(-.27, 1.02, -.52), P(.27, 1.02, -.52), .035, .035, grip)
        if k: continue                                 # only the front cart shows its running gear
        S("WIRE", [P(*p) for p in lo[::-1]])
        for a in (-.23, .23): beam("METAL", P(a, .14, .40), P(a, .14, -.44), .03, .03, CHROME); beam("METAL", P(a, .14, -.44), P(a, .98, -.50), .03, .03, CHROME); [box("RUBBER", P(a, .06, b), (.035, .12, .12), BLACK, R, "b") for b in (.36, -.40)]
    mark("CORRAL", comb((x, y + .5, z), (-.15 * (n - 1), R[2])), R, (.60, 1.0, .95 + .30 * (n - 1)))


def corral(x, z, t, L, W, col):
    """Tube-rail cart corral open at the front, with a flag sign on the back hoop."""
    part("Props"); y = ly(x, z); R, P = frame_of(x, y, z, t)
    for h in (.45, .95): q = [P(-W / 2, h, L / 2), P(-W / 2, h, -L / 2), P(W / 2, h, -L / 2), P(W / 2, h, L / 2)]; [tube("METAL", [a, b], .028, 5, col) for a, b in zip(q, q[1:])]
    for a in (-W / 2, W / 2): [beam("METAL", P(a, 0, b), P(a, .97, b), .055, .055, col) for b in (-L / 2, 0, L / 2)]; mark("CORRAL", P(a, .5, 0), R, (.08, 1.0, L))
    for a in (-.5, .5): beam("METAL", P(a, .9, -L / 2), P(a, 2.3, -L / 2), .05, .05, col)
    part("Signs"); plate("BANNER", rrect(1.3, .34, .03, 1), P(0, 2.1, -L / 2), R[0], UP, .07, ("PAINT", QBLUE)); mark("CORRAL", P(0, .5, -L / 2), R, (W, 1.0, .08))


def checkout(x, z, y, num, t=0.0):
    """Checkout lane along local z: timber-faced counter, belt, screen, sweet rack and a lit lane number on a pole."""
    part("Interior"); R, P = frame_of(x, y, z, t); box("WOOD", P(0, .44, 0), (.78, .88, 2.6), OAK, R); box("PAINT", P(0, .84, 0), (.82, .09, 2.64), BLACK, R); box("RUBBER", P(0, .90, -.45), (.56, .04, 1.5), BLACK, R); box("STEEL", P(0, .90, .80), (.70, .05, .9), GALV, R)
    box("PAINT", P(.28, 1.26, .35), (.05, .32, .40), BLACK, R, ""); S("TILL", [P(.25, 1.12, .17), P(.25, 1.12, .53), P(.25, 1.40, .53), P(.25, 1.40, .17)]); beam("METAL", P(.28, .88, .35), P(.28, 1.12, .35), .05, .05, DARK); beam("METAL", P(-.30, .88, 1.1), P(-.30, 2.25, 1.1), .05, .05, ALU); box("*qblue", P(-.30, 2.44, 1.1), (.42, .42, .16), WHITE, R, "")
    for s in (1, -1): S("NUM", [P(-.30 - .17 * s, 2.27, 1.1 + .085 * s), P(-.30 + .17 * s, 2.27, 1.1 + .085 * s), P(-.30 + .17 * s, 2.61, 1.1 + .085 * s), P(-.30 - .17 * s, 2.61, 1.1 + .085 * s)], sub=((num % 8) / 8, 0, (num % 8 + 1) / 8, 1))
    for h in (.10, .44): S("SHELF", [P(-.394, h, -.9), P(-.394, h, 1.0), P(-.394, h + .30, 1.0), P(-.394, h + .30, -.9)], sub=(.1 * num, .5, .1 * num + .4, .75))
    mark("PROP", P(0, .5, 0), R, (.8, 1.0, 2.6))


def produce(x, z, y, L, k0):
    """Timber island along z with two sloped beds of fruit and vegetables."""
    part("Interior"); R = ((0, 0, 1.0), UP, (-1.0, 0, 0)); P = lambda a, h, b: comb((x, y + h, z), (a, R[0]), (b, R[2])); D = .62; n = max(2, round(L / .9)); box("WOOD", P(0, .36, 0), (L, .72, 2 * D), OAK, R)
    for s in (1, -1):
        for k in range(n): a, b = -L / 2 + L * k / n + .02, -L / 2 + L * (k + 1) / n - .02; c = (k0 + k + (3 if s < 0 else 0)) % 8; S("PRODUCE", [P(s * u, h, s * d) for u, h, d in ((a, .80, D), (b, .80, D), (b, 1.14, .03), (a, 1.14, .03))], sub=(c / 8 + .002, 0, (c + 1) / 8 - .002, 1))
        skin("WOOD", [P(-s * L / 2, .70, s * D), P(s * L / 2, .70, s * D), P(s * L / 2, .84, s * D), P(-s * L / 2, .84, s * D)], QGREEN, sc(R[2], s)); skin("WOOD", [P(s * L / 2, .72, -D), P(s * L / 2, .72, D), P(s * L / 2, .80, D), P(s * L / 2, 1.14, 0), P(s * L / 2, .80, -D)], OAK, sc(R[0], s))
    mark("PROP", P(0, .6, 0), R, (L, 1.2, 2 * D))


def flower_stand(w, u0, L, y):
    """Three-step timber stand against a wall, packed with buckets of cut flowers."""
    part("Props")
    for k in range(3): d = .30 * (2 - k); w.b("WOOD", u0, u0 + L, y, y + .26 + .26 * k, .08 + d, .38 + d, OAK); S("FLOWERS", [w.p(u0 + .02, y + .28 + .26 * k, .36 + d), w.p(u0 + L - .02, y + .28 + .26 * k, .36 + d), w.p(u0 + L - .02, y + .66 + .26 * k, .18 + d), w.p(u0 + .02, y + .66 + .26 * k, .18 + d)], sub=(0, 0, min(1, L / 2.6), 1))
    solid(w, u0, u0 + L, y, y + 1.0, 0, 1.0, "PROP")


def arch_sign(w, h):
    """Outline of the QFC board: straight sides under a segmental arch, in (right, up) metres about its centre."""
    return [(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h * .26)] + [(w / 2 * math.cos(math.pi * k / 8) * (1 if k in (0, 8) else .97), h * .26 + h * .24 * math.sin(math.pi * k / 8) ** .8) for k in range(1, 8)] + [(-w / 2, h * .26)]


# ------------------------------------------------------------------------------------------------ QFC, 5544 E Burnside
def qfc():
    brand("qfc"); ring = FOOT[QFC]["ring"]; Xw = ring[0][0]; NE = ring[1]; NW = (1225.6, NE[1] + .2); SW = (1225.4, ring[6][1]); P5, P4 = ring[5], ring[4]; S3, S2 = ring[3], ring[2]; XE = S2[0] + (NE[0] - S2[0]) * (P4[1] - S2[1]) / (NE[1] - S2[1]); SEm = (XE, P4[1]); A = [NE, NW, SW, P5, SEm]
    Nw, Ww, Dw, Sw, Ew = ring_walls(A); low = lowest(A); base = low - BURY; F = max(dem(NE[0] + (SW[0] - NE[0]) * i / 20, NE[1] + (S2[1] - NE[1]) * j / 20) for i in range(21) for j in range(21)) + .06; C = F + 3.72; PAR = F + 6.2; yr = F + 5.72; L = Ww.L; cu = 20.9; s0, s1 = F + .95, F + 3.1; v2 = F + 3.98
    W_ = lambda a, b, n: (a, b, s0, s1, "win", n); G_ = lambda a, b: (a, b, F, F + 3.1, "slide", 4); ops = [W_(1.2, 3.9, 2), W_(4.4, 7.6, 2), G_(9.2, 12.4), W_(13.4, 16.6, 3), W_(17.6, 24.2, 5), W_(25.2, 28.4, 3), W_(29.4, 32.8, 3), G_(34.2, 37.4), W_(38.6, 41.6, 2)]
    facade(Ww, base, v2, ops, "STUCCO", PUTTY, F, C, CREAM, ALU, PUTTY2)
    for w, o in ((Nw, []), (Dw, [(6.2, 7.3, F, F + 2.15, "steel", 1)]), (Sw, [(3.0, 4.1, F, F + 2.15, "steel", 1)]), (Ew, [(20.0, 21.1, F, F + 2.15, "steel", 1)])):
        facade(w, base, PAR - .3, o, "STUCCO", PUTTY, F, C, None); parapet(w, PAR, .30, "PANEL", PUTTY2, (0, 0) if w is Dw else (0 if w is Sw else 1, 0 if w is Nw else 1), drop=.48); cut = sorted([(0, 0)] + [(a - .05, b + .05) for a, b, *_ in o] + [(w.L, w.L)])
        for (_, a), (b, _) in zip(cut, cut[1:]): w.b("CMU", a, b, low - .3, F + .85, 0, .05, PUTTY2)
        w.b("PAINT", 0, w.L, F + 4.55, F + 4.75, 0, .07, PUTTY2, bottom=True)
    cut = [0] + [k for o in ops if o[4] == "slide" for k in (o[0] - .15, o[1] + .15)] + [L]; [Ww.b("CMU", a, b, low - .3, F + .80, 0, .05, PUTTY2) for a, b in zip(cut[::2], cut[1::2])]
    for a, b in zip([0, 1.2, 4.4, 9.2, 13.4, 17.6, 25.2, 29.4, 34.2, 38.6], [0.35, 1.1, 4.2, 8.4, 12.9, 17.1, 24.7, 28.9, 33.5, 38.0]): Ww.b("STUCCO", b - .22, b + .22, F + .80, v2, 0, .09, PUTTY2, top=False)
    # --- shaped front parapet: step, shoulder, S-curve, crown
    part("Front"); half = [(8.6, 6.2), (8.6, 7.0), (7.6, 7.0)] + [(7.6 - 5.4 * t, 7.0 + 1.5 * (.5 - .5 * math.cos(math.pi * t))) for t in (.14, .28, .42, .56, .70, .84, 1.0)]; prof = [(0.0, 6.2)] + [(cu - s, h) for s, h in half] + [(cu + s, h) for s, h in half[::-1]] + [(L, 6.2)]; th = .30
    for (a, h), (b, k) in zip(prof, prof[1:]):
        p = lambda u, v, d: Ww.p(u, F + v, d)
        if b - a > 1e-6: T("STUCCO", [p(a, v2 - F, 0), p(b, v2 - F, 0), p(b, k - .2, 0), p(a, h - .2, 0)], PUTTY, Ww.n); T("STUCCO", [p(a, yr - F, -th), p(b, yr - F, -th), p(b, k, -th), p(a, h, -th)], tint(PUTTY, .9), sc(Ww.n, -1))
        sgn = 1 if k > h else -1
        d = .09
        if b - a > 1e-6:
            skin("PAINT", [p(a, h - .24, d), p(b, k - .24, d), p(b, k, d), p(a, h, d)], PUTTY2, Ww.n); skin("PAINT", [p(a, h - .24, 0), p(b, k - .24, 0), p(b, k - .24, d), p(a, h - .24, d)], PUTTY2, (0, -1, 0)); skin("METAL", [p(a, h, d), p(b, k, d), p(b, k, -th), p(a, h, -th)], PUTTY2, UP)
        else: skin("PAINT", [p(a, min(h, k) - .24, d), p(a, min(h, k) - .24, -th), p(a, max(h, k), -th), p(a, max(h, k), d)], PUTTY2, sc(Ww.u, -sgn))
    for u, k in ((0, -1), (L, 1)): skin("STUCCO", [Ww.p(u, yr, 0), Ww.p(u, yr, -th), Ww.p(u, PAR, -th), Ww.p(u, PAR, 0)], PUTTY, sc(Ww.u, k))
    for a, b in ((0, cu - 9.0), (cu + 9.0, L)): Ww.b("PAINT", a, b, F + 5.25, F + 5.40, 0, .07, PUTTY2, bottom=True)
    solid(Ww, 0, L, v2, PAR, -th, 0); solid(Ww, cu - 7, cu + 7, PAR, F + 7.9, -th, 0)
    # --- arcade: standing-seam roof on green posts, warm lights along the soffit
    D = NW[0] - Xw + .02; De = D - .25; part("Arcade"); e0, e1 = F + 3.95, F + 3.45; T("SEAM", [Ww.p(0, e1, D), Ww.p(L, e1, D), Ww.p(L, e0, 0), Ww.p(0, e0, 0)], srgb(150, 154, 156), UP, sc(Ww.u, 1)); Ww.b("PAINT", 0, L, e1 - .32, e1 + .02, D - .12, D + .02, QGREEN, bottom=True, back=True); T("SOFFIT", [Ww.p(0, e1 - .05, D - .12), Ww.p(L, e1 - .05, D - .12), Ww.p(L, e1 + .12, 0), Ww.p(0, e1 + .12, 0)], OFFW, (0, -1, 0), Ww.u)
    for u, k in ((0, -1), (L, 1)): skin("PAINT", [Ww.p(u, e1 - .05, D), Ww.p(u, e1 + .12, 0), Ww.p(u, e0, 0), Ww.p(u, e1 + .02, D)], QGREEN, sc(Ww.u, k))
    for k in range(10):
        u = .25 + (L - .5) * k / 9; x, _, z = Ww.p(u, 0, De); y = ly(x, z); foot = dem(x, z) - BURY; box("CONC", (x, (foot + y + .55) / 2, z), (.42, y + .55 - foot, .42), OFFW); box("PAINT", (x, (y + .55 + e1 - .3) / 2, z), (.18, e1 - .3 - y - .55, .18), QGREEN, skip="bt"); box("PAINT", (x, e1 - .40, z), (.34, .16, .34), QGREEN, skip="t"); mark("POLE", (x, y, z), AXES, (.42, e1 - y, .42))
        if k < 9:
            for d in (1.55,): v = u + (L - .5) / 18; Ww.b("METAL", v - .36, v + .36, e1 - .06, e1 + .06, d - .2, d + .2, OFFW, top=False, bottom=False, back=True); E("glow", [Ww.p(v + a * .33, e1 - .062, d + b * .17) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))], (0, -1, 0)); E("warm", Ww.r(v - .5, v + .5, F + 3.2, F + 3.27, .03))
    m = Ww.p(L / 2, (e0 + e1) / 2, D / 2); mark("FLOOR", m, (Ww.u, UP, Ww.n), (L, .3, D)); part("Arcade"); K = 12
    for k in range(K):                                 # the walk climbs from the car park to the floor
        a, b = L * k / K, L * (k + 1) / K; g = [Ww.p(u, 0, D + .25) for u in (a, b)]; g = [(q[0], ly(q[0], q[2]) + .012, q[2]) for q in g]; T("PADS", [g[0], g[1], Ww.p(b, F - .006, 0), Ww.p(a, F - .006, 0)], OFFW, UP)
        if k % 2: continue
        q = [Ww.p(u, 0, D + .25) for u in (a, L * (k + 2) / K)]; ramp_slab(Ww, a, L * (k + 2) / K, F - .006, sum(ly(t[0], t[2]) for t in q) / 2, D + .25)
    for u, k in ((0, -1), (L, 1)): q = Ww.p(u, 0, D + .25); y = ly(q[0], q[2]); T("CONC", [(q[0], y - .5, q[2]), Ww.p(u, y - .5, 0), Ww.p(u, F - .006, 0), (q[0], y + .012, q[2])], OFFW, sc(Ww.u, k))
    # --- signs
    part("Signs"); h = 2.05; w = h * aspect("QFCSIGN"); plate("QFCSIGN", arch_sign(w, h), Ww.p(cu, F + 6.78, .16), Ww.u, UP, .26, ("*qyel", WHITE), back=False); board(Ww, "HOURS24", cu, F + 5.10, .44, 0, .14, "PAINT"); board(Ww, "PHARM", cu, F + 4.45, .44, 0, .14, "PAINT"); letters("SBUX", Ww, 8.0, F + 4.55, .42, .03); letters("SEAF", Ww, 36.0, F + 4.25, .92, .03); W = .82 * aspect("BANNER"); S("BANNER", Ww.r(20.3 - W / 2, 20.3 + W / 2, e1 - .95, e1 - .13, D + .035))
    # --- dock block, roof and plant
    Da, Db = Wall((P4[0] + .1, P4[1]), (S3[0], S3[1])), Wall(S3, S2); Dc = Wall(S2, SEm); dt = F + 4.5; db = lowest([P4, S3, S2, SEm]) - BURY
    for w, o, m in ((Da, [], (-1, 1)), (Db, [(.9, 4.3, F + .1, F + 3.5, "roll", 1), (5.6, 9.0, F + .1, F + 3.5, "roll", 1)], (1, 1)), (Dc, [], (1, 0))): facade(w, db, dt - .25, o, "CMU", PUTTY2, F, C, None); parapet(w, dt, .25, "PANEL", PUTTY2, m, drop=.3)
    roof([(P4[0] + .1, P4[1]), S3, S2, SEm], dt - .3); roof(A, yr); part("Roof"); box("SEAM", ((1240.6 + 1264.5) / 2, yr + 1.05, -1297.0), (23.9, 2.3, 5.4), PUTTY2); box("ROOF", (1252.55, yr + 2.22, -1297.0), (24.2, .10, 5.7), OFFW); mark("BOX", (1252.55, yr + 1.1, -1297.0), AXES, (23.9, 2.2, 5.4))
    rack(1248.3, 1253.0, -1329.7, -1327.0, yr, 2); rack(1254.6, 1262.0, -1329.7, -1327.0, yr, 3); duct([(1227.9, -1314.3), (1251.8, -1314.3), (1251.8, -1309.4)], yr, .55); duct([(1246.0, -1323.2), (1257.0, -1323.2)], yr, .45)
    for x, z, a, b, c in ((1252.0, -1319.0, 2.6, 1.8, 1.1), (1255.0, -1342.0, 2.4, 1.7, 1.0), (1236.0, -1338.0, 1.8, 1.4, .8), (1266.5, -1312.0, 1.6, 1.3, .7)): hvac(x, z, yr, a, b, c); mark("PROP", (x, yr + .6, z), AXES, (a, 1.2, b))
    vents(((1232.5, -1324.4), (1240.2, -1346.0), (1262.0, -1337.0), (1244.5, -1305.5), (1268.2, -1322.0)), yr)
    # --- shop floor: the front 26 m are modelled
    xa, xb, za, zb = NW[0] + T_W, 1252.0, NW[1] + .25, SW[1] - .12; part("Interior"); room(xa, xb, za, zb, F, C, [(x, z, 1.3, .62) for x in (1229.5, 1234.5, 1239.5, 1244.5, 1249.3) for z in (-1347.0, -1341.0, -1335.0, -1329.0, -1323.0, -1317.0, -1311.0)], "DFLOOR", srgb(226, 216, 200)); n, b, s = Wall((xa, za), (xb, za)), Wall((xb, za), (xb, zb)), Wall((xb, zb), (xa, zb))
    for w, c in ((n, CREAM), (b, srgb(214, 226, 214)), (s, CREAM)): w.q("INWALL", 0, w.L, F, C, 0, c); solid(w, 0, w.L, F, C, -.15, 0)
    coolers(b, 3.0, 24, F, .82); coolers(n, 15.5, 11, F, .82); part("Signs"); h = .50; Wd = h * aspect("DEPT") / 6; part("Signs")
    for k, (w, u) in enumerate(((n, 8.5), (b, 5.5), (b, 12.0), (b, 18.5), (b, 29.0), (n, 20.0))): w.b("PAINT", u - Wd - .05, u + Wd + .05, F + 2.60, F + 3.44, 0, .05, QGREEN, bottom=True); S("DEPT", w.r(u - Wd, u + Wd, F + 2.64, F + 3.40, .055), sub=(k / 6 + .002, 0, (k + 1) / 6 - .002, 1))
    for k in range(4): checkout(1231.2, -1331.6 + 3.1 * k, F, k, math.pi / 2)
    for z in (-1341.5, -1337.9, -1334.3, -1330.7, -1327.1, -1323.5): [gondola(x, z, 6.4, "x", F, 1.75) for x in (1238.4, 1245.6)]
    for k, (x, z) in enumerate(((1232.5, -1314.6), (1236.2, -1314.6), (1239.9, -1314.6), (1243.6, -1314.6))): produce(x, z, F, 3.6, 2 * k)
    for k in range(3): w = Wall((1234.0 + 5.2 * k + 4.4, zb), (1234.0 + 5.2 * k, zb)); part("Interior"); w.b("STEEL", 0, 4.4, F, F + .50, 0, .9, CHAR); [S("PRODUCE", [w.p(a, F + .52, .88), w.p(a + 1.44, F + .52, .88), w.p(a + 1.44, F + 1.5, .22), w.p(a, F + 1.5, .22)], sub=(c / 8 + .002, 0, (c + 1) / 8 - .002, 1)) for c, a in (((3 * k) % 8, .02), ((3 * k + 4) % 8, 1.48), ((3 * k + 1) % 8, 2.94))]; w.b("*white", 0, 4.4, F + 2.0, F + 2.06, .1, .75, bottom=True); w.b("PAINT", 0, 4.4, F + 2.06, F + 2.35, 0, .85, QGREEN, bottom=True); solid(w, 0, 4.4, F, F + 1.5, 0, .9, "PROP")
    flower_stand(Wall((1232.6, zb), (1229.6, zb)), 0, 3.0, F); part("Interior"); k = Wall((xa + .4, -1346.0), (xa + 6.0, -1346.0)); k.b("WOOD", 0, 5.6, F, F + 1.02, -.7, 0, BROWN, back=True); k.b("STEEL", -.04, 5.64, F + 1.02, F + 1.07, -.74, .05, CHAR, bottom=True, back=True); k.b("PAINT", .5, 1.5, F + 1.07, F + 1.55, -.6, -.15, STEELG, back=True); k.b("WOOD", 0, 5.6, F + 2.45, F + 2.95, -.1, 0, QGREEN, bottom=True, back=True); S("SBUX", k.r(1.1, 4.5, F + 2.52, F + 2.90, .006)); solid(k, 0, 5.6, F, F + 1.05, -.7, 0, "PROP")
    # --- under the arcade
    g = lambda u, d: (lambda p: (p[0], p[2], F - .006 + (ly(p[0], p[2]) - F) * d / (D + .25)))(Ww.p(u, 0, d))
    for u in (8.7, 12.9, 33.7, 37.9): x, z, y = g(u, 2.35); bollard(x, z, y, QYEL)
    ice_box(Ww, 14.6, g(14.6, .5)[2]); ice_box(Ww, 30.6, g(30.6, .5)[2]); x, z, y = g(33.1, .5); trash_can(x, z, y, QGREEN); x, z, y = g(13.05, .5); trash_can(x, z, y, QGREEN)
    for k in range(2): x, z, y = g(39.0 + 1.0 * k, 1.05); carts(x, z, y, math.pi / 2, 4, O_RED)
    part("Props")
    for k in range(5): x, z, y = g(26.0 + .62 * k, 1.5); tube("METAL", [(x + a, y + h, z) for a, h in ((-.36, -.05), (-.36, .70), (-.2, .84), (.2, .84), (.36, .70), (.36, -.05))], .028, 5, QGREEN); mark("PROP", (x, y + .42, z), AXES, (.8, .84, .1))
    flower_stand(Ww, 22.2, 2.0, g(23.0, .5)[2])
    # --- front parking row along the arcade
    part("Lot"); x0, x1, z0, z1 = 1214.9, 1221.75, -1349.0, -1305.0; drape("ASPH", x0, x1, z0, z1, LOT); slab(x0, x1, z0, z1, LOT); pts = [(x0, z0), (x1, z0), (x1, z1), (x0, z1)]
    for (a, b), (c, d), (ox, oz) in ((pts[0], pts[1], (0, -.3)), (pts[3], pts[0], (-.3, 0)), (pts[2], pts[3], (0, .3))):
        n_ = max(1, round(math.hypot(c - a, d - b) / 11))
        for k in range(n_): p, q = [(a + (c - a) * t / n_, b + (d - b) * t / n_) for t in (k, k + 1)]; T("CONC", [(p[0] + ox, dem(p[0] + ox, p[1] + oz) - .02, p[1] + oz), (q[0] + ox, dem(q[0] + ox, q[1] + oz) - .02, q[1] + oz), (q[0], ly(*q), q[1]), (p[0], ly(*p), p[1])], STEELG, UP)
    for z in (-1346.7, -1344.0, -1342.4, -1337.2, -1335.9, -1333.1, -1330.2, -1327.4, -1324.7, -1321.8, -1319.0, -1317.6, -1312.3, -1310.7, -1308.1): stripe(1215.2, z, 1220.6, z, .10, WLINE)
    hatch(1215.2, 1220.6, -1341.2, -1338.5, 6); hatch(1215.2, 1220.6, -1316.2, -1313.5, 6)
    for z in (-1339.85, -1314.85): decal("ADA", 1216.3, z + 2.0, 1.1, 1.1, (1, 0)); decal("ADA", 1216.3, z - 2.0, 1.1, 1.1, (1, 0))
    for z in (-1345.3, -1341.9, -1338.0, -1334.5, -1331.6, -1328.8, -1326.0, -1323.2, -1320.4, -1317.0, -1313.0, -1309.4): wheel_stop(1220.9, z, math.pi / 2)
    corral(1218.1, -1306.65, math.pi / 2, 4.2, 1.9, QGREEN); carts(1219.2, -1306.95, ly(1218.5, -1306.9), math.pi / 2, 5, O_RED); light_pole(1214.0, -1327.4, math.pi / 2, 7.2)
    # --- corner sign: the yellow arch over a changeable-letter board
    part("Signs"); x, z = 1207.4, -1347.0; y = ly(x, z); R = (0.0, 0.0, -1.0); foot = dem(x, z) - BURY
    for s in (-1, 1): box("PAINT", (x, (foot + y + 5.1) / 2, z + s * 1.42), (.26, y + 5.1 - foot, .26), QGREEN)
    w = 2.58; h = w / aspect("READER"); plate("READER", rrect(w, h, .04, 1), (x, y + 2.15 + h / 2, z), R, UP, .34, ("PAINT", QGREEN)); h2 = w / aspect("QFCSIGN"); plate("QFCSIGN", arch_sign(w, h2), (x, y + 2.25 + h + h2 / 2, z), R, UP, .40, ("*qyel", WHITE)); mark("PROP", (x, y + 2.6, z), AXES, (.45, 5.2, 3.1))
    planter([(1206.4, -1349.1), (1208.4, -1349.1), (1208.4, -1343.9), (1206.4, -1343.9)], [(1206.9 + .9 * (k % 2), -1348.3 + .95 * k, .46, .48, (GREEN, GREEN2)[k % 2]) for k in range(5)], .32)
    return [("QFC", A, base), ("QFC dock", [P4, S3, S2, SEm], db)], F + 8.5


def east_burnside():
    a, ta = tavern(); b, tb = qfc(); return {"skirts": a + b, "tops": (ta, tb)}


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

    def outline(s, text, track=0.0, scale=None):
        """Flattened polygons in em units. scale: per-letter size, tops aligned."""
        pen, out = 0.0, []; cap = max((y for k in s.glyph(s.map[ord("H")]) for _, y, _ in k), default=s.em) / s.em
        for i, ch in enumerate(text):
            g = s.map.get(ord(ch), 0); z = scale[i] if scale else 1.0; lift = cap * (1 - z)
            for c in s.glyph(g):
                q = []
                for (x0, y0, a), (x1, y1, b) in zip(c, c[1:] + c[:1]):
                    q.append((x0, y0, a))
                    if not a and not b: q.append(((x0 + x1) / 2, (y0 + y1) / 2, 1))
                k = next((j for j, t in enumerate(q) if t[2]), 0); q = q[k:] + q[:k]; q.append(q[0]); P = []; j = 0
                while j < len(q) - 1:
                    a = np.array(q[j][:2], float)
                    if q[j + 1][2]: b = np.array(q[j + 1][:2], float); P += [a + (b - a) * t for t in np.linspace(0, 1, 9)[:-1]]; j += 1
                    else: m, b = np.array(q[j + 1][:2], float), np.array(q[j + 2][:2], float); P += [a * (1 - t) ** 2 + 2 * m * t * (1 - t) + b * t * t for t in np.linspace(0, 1, 9)[:-1]]; j += 2
                out.append(np.array(P) / s.em * z + (pen, lift))
            pen += s.adv(g) / s.em * z + track
        return out


FONTS = {}
_SANS = ["DejaVuSans-Bold.ttf", "arialbd.ttf"]


FACES = {"serif": (["Georgia Bold.ttf", "Times New Roman Bold.ttf"] + _SANS, 0), "sans": (["Arial Bold.ttf"] + _SANS, 0), "narrow": (["Arial Narrow Bold.ttf", "Arial Bold.ttf"] + _SANS, 0), "black": (["Arial Black.ttf", "Arial Bold.ttf"] + _SANS, 0), "round": (["Arial Rounded Bold.ttf", "Arial Bold.ttf"] + _SANS, 0),
         "futura": (["Futura.ttc", "Arial Bold.ttf"] + _SANS, 2), "helv": (["Helvetica.ttc", "Arial Bold.ttf"] + _SANS, 1), "heavy": (["Avenir Next.ttc", "Arial Black.ttf"] + _SANS, 8), "slab": (["Rockwell.ttc", "Arial Black.ttf"] + _SANS, 2), "display": (["Optima.ttc", "Gill Sans.ttc"] + _SANS, 1),
         "casual": (["Chalkboard.ttc", "Comic Sans MS Bold.ttf", "Arial Rounded Bold.ttf"] + _SANS, 1)}


def font(k):
    if k not in FONTS: FONTS[k] = Font(*FACES[k])
    return FONTS[k]


def fill(shape, polys, ss=3):
    """Antialiased non-zero fill of pixel-space polygons (x right, y down)."""
    H, W = shape; m = np.zeros((H * ss, W * ss + 1), np.int32)
    for p in polys:
        p = np.asarray(p) * ss; q = np.roll(p, -1, 0)
        for (x0, y0), (x1, y1) in zip(p, q):
            if y0 == y1: continue
            s = 1 if y1 > y0 else -1
            if s < 0: x0, y0, x1, y1 = x1, y1, x0, y0
            a, b = max(0, math.ceil(y0 - .5)), min(H * ss, math.ceil(y1 - .5))
            if b > a: r = np.arange(a, b); x = np.clip(np.ceil(x0 + (r + .5 - y0) * (x1 - x0) / (y1 - y0) - .5), 0, W * ss).astype(int); np.add.at(m, (r, x), s)
    return (np.cumsum(m, 1)[:, :-1] != 0).reshape(H, ss, W, ss).mean((1, 3))


class Sheet:
    """Signage canvas: albedo, emission, height, roughness. Coordinates are local to one region."""
    def __init__(s):
        s.a, s.e = np.full((N, N, 3), .5), np.zeros((N, N, 3)); s.h = np.full((N, N), .5); s.r = np.full((N, N), .45); s.box = None

    def use(s, name):
        """Start a region. Regions listed in NATIVE are drawn at that size and averaged down when the next one starts."""
        s.flush(); s.box = x, y, w, h = region(name); k = f"{BR}:{name}" if f"{BR}:{name}" in REG else name; s.w, s.ht = NATIVE.get(k, (w, h)); q = (s.ht, s.w)
        s.A, s.M, s.H, s.R = np.full(q + (3,), .5), np.zeros(q + (3,)), np.full(q, .5), np.full(q, .45); return s

    def flush(s):
        if s.box is None: return
        x, y, w, h = s.box; k = (slice(y, y + h), slice(x, x + w)); R, C = _shrink(s.ht, h), _shrink(s.w, w)
        for dst, src in ((s.a, s.A), (s.e, s.M), (s.h, s.H), (s.r, s.R)): dst[k] = src if (s.w, s.ht) == (w, h) else np.moveaxis(np.tensordot(C, np.tensordot(R, src, (1, 0)), (1, 1)), 0, 1)
        s.box = None


    def window(s, x, y, w, h):
        """A clipped view of part of the current region, with its own origin."""
        v = Sheet.__new__(Sheet); k = (slice(int(y), int(y + h)), slice(int(x), int(x + w))); v.A, v.M, v.H, v.R = s.A[k], s.M[k], s.H[k], s.R[k]; v.ht, v.w = v.A.shape[:2]; return v

    def paint_at(s, shape, x, y, rx, ry, col, em=0.0):
        """Paint a small disc without touching the whole region."""
        v = s.window(max(0, x - rx - 2), max(0, y - ry - 2), 2 * rx + 4, 2 * ry + 4); v.paint(v.disc(x - int(max(0, x - rx - 2)), y - int(max(0, y - ry - 2)), rx, ry), col, em)

    def paint(s, m, col, em=0.0, h=None):
        c = np.array(col, float) / 255; m = m[..., None]; s.A[:] = s.A * (1 - m) + c * m; s.M[:] = s.M * (1 - m) + (c * em if np.isscalar(em) else np.array(em) / 255) * m
        if h is not None: s.H[:] = s.H * (1 - m[..., 0]) + h * m[..., 0]

    def rect(s, x, y, w, h, col, em=0.0, z=None):
        k = (slice(max(0, int(y)), max(0, int(y + h))), slice(max(0, int(x)), max(0, int(x + w)))); c = np.array(col, float) / 255; s.A[k] = c; s.M[k] = c * em
        if z is not None: s.H[k] = z

    def line(s, x0, y0, x1, y1, w, col, em=0.0):
        a, b, c, d = int(max(0, min(x0, x1) - w - 1)), int(max(0, min(y0, y1) - w - 1)), int(max(x0, x1) + w + 2), int(max(y0, y1) + w + 2); k = (slice(b, d), slice(a, c)); sub = s.A[k]
        if 0 in sub.shape[:2]: return
        yy, xx = np.mgrid[b:b + sub.shape[0], a:a + sub.shape[1]] + .5; L2 = max((x1 - x0) ** 2 + (y1 - y0) ** 2, 1e-6); t = np.clip(((xx - x0) * (x1 - x0) + (yy - y0) * (y1 - y0)) / L2, 0, 1)
        m = np.clip(w / 2 + .5 - np.hypot(xx - x0 - t * (x1 - x0), yy - y0 - t * (y1 - y0)), 0, 1)[..., None]; col = np.array(col, float) / 255; s.A[k] = sub * (1 - m) + col * m; s.M[k] = s.M[k] * (1 - m) + col * em * m

    def disc(s, x, y, rx, ry=None):
        yy, xx = np.mgrid[0:s.ht, 0:s.w] + .5; ry = ry or rx; d = np.hypot((xx - x) / rx, (yy - y) / ry); return np.clip((1 - d) * min(rx, ry) + .5, 0, 1)

    def text(s, f, body, x, y, w, h, track=0.0, scale=None, warp=None, fit=False):
        """Mask of a string fitted in the box x, y, w, h. fit: keep proportions and centre. warp(px, py) in 0..1, y up."""
        P = font(f).outline(body, track, scale); A = np.concatenate(P); lo, hi = A.min(0), A.max(0); sz = hi - lo
        if fit: k = min(w / sz[0], h / sz[1]); x, y, w, h = x + (w - sz[0] * k) / 2, y + (h - sz[1] * k) / 2, sz[0] * k, sz[1] * k
        Q = []
        for p in P:
            q = (p - lo) / sz
            if warp: q = np.c_[warp(q[:, 0], q[:, 1])]
            Q.append(np.c_[x + q[:, 0] * w, y + (1 - q[:, 1]) * h])
        return fill((s.ht, s.w), Q)

    def neon(s, m, col, r=3.4, core=.75, solid=False):
        """Glass tube round the outline of a mask, or the strokes themselves if solid: hot core, halo, soft spill on the backing."""
        b = blur(np.pad(m, 24), 1.3 if solid else r)[24:-24, 24:-24]; tube = np.clip(b * 1.2, 0, 1) if solid else np.clip(1.25 - np.abs(b - .5) * 4.2, 0, 1) ** 1.3; halo = np.clip(blur(np.pad(tube, 24), 7)[24:-24, 24:-24], 0, 1); c = np.array(col, float) / 255; k = core * (.28 if solid else .55)
        light = np.clip(halo[..., None] * c * .9 + tube[..., None] * (c * (1 - k) + k), 0, 1); s.M[:] = np.clip(s.M + light, 0, 1); s.A[:] = np.clip(s.A * (1 - tube[..., None]) + tube[..., None] * (c * .6 + .4) + halo[..., None] * c * .18, 0, 1); s.H[:] = np.maximum(s.H, .5 + .4 * tube)


def dilate(m, r):
    out = m.copy()
    for k in range(20): t = math.pi * k / 10; out = np.maximum(out, np.roll(np.roll(m, round(r * math.sin(t)), 0), round(r * math.cos(t)), 1))
    return out


def bond(h, w, rows, cols, off=.5, jx=5, jy=3, seed=0, stack=False):
    """Running bond, rows shifted half a course so the sheet repeats through a brick and not along a bed joint. Returns (joint mask 0..1, per-brick random, second random, edge distance in pixels)."""
    g = np.random.default_rng(seed); y, x = np.mgrid[0:h, 0:w] + .5; q = y / h * rows + .5; r = q.astype(int) % rows; xs = (x / w * cols + (0 if stack else (r % 2) * off)) % cols; c = xs.astype(int); ex = np.minimum(xs - c, c + 1 - xs) * w / cols; fy = q % 1; ey = np.minimum(fy, 1 - fy) * h / rows
    return np.clip(1 - np.minimum(ex - jx / 2, ey - jy / 2), 0, 1), g.random((rows, cols))[r, c], g.random((rows, cols))[r, c], np.minimum(ex, ey)


def ramp(t, *cols):
    """Blend through sRGB byte colours with t in 0..1."""
    C = np.array(cols, float) / 255; t = np.clip(t, 0, 1) * (len(C) - 1); i = np.minimum(t.astype(int), len(C) - 2); f = (t - i)[..., None]; return C[i] * (1 - f) + C[i + 1] * f


# ------------------------------------------------------------------------------------------------ signage sheets
SEG = {"0": "abcdef", "1": "bc", "2": "abged", "3": "abgcd", "4": "fgbc", "5": "afgcd", "6": "afgedc", "7": "abc", "8": "abcdefg", "9": "abcdfg"}


def led(s, txt, x, y, h, col, em=1.0, ghost=None):
    """Seven-segment digits, top left at x, y; returns the x after the last digit."""
    w, t = h * .54, h * .115; sg = {"a": (0, 0, w, 0), "g": (0, h / 2, w, h / 2), "d": (0, h, w, h), "f": (0, 0, 0, h / 2), "b": (w, 0, w, h / 2), "e": (0, h / 2, 0, h), "c": (w, h / 2, w, h)}
    for ch in txt:
        if ch == ".": s.paint(s.disc(x + t * .1, y + h, t * .72), col, em); x += t * 1.9; continue
        if ch != " ":
            for k, (a, b, c, d) in sg.items():
                on = k in SEG[ch]
                if not on and ghost is None: continue
                u = t * .62; a_, c_ = (x + a + u, x + c - u) if b == d else (x + a, x + c); b_, d_ = (y + b + u, y + d - u) if a == c else (y + b, y + d); s.line(a_, b_, c_, d_, t, col if on else ghost, em if on else .05)
        x += w + h * .27
    return x


def nine_tenths(s, x, y, h, col, em=1.0):
    led(s, "9", x + h * .09, y, h * .40, col, em); s.line(x, y + h * .53, x + h * .38, y + h * .53, max(2, h * .035), col, em); led(s, "10", x, y + h * .63, h * .37, col, em)


def words(s, f, t, x, y, w, h, col, em=0.0, fit=True, **k):
    s.paint(s.text(f, t, x, y, w, h, fit=fit, **k), col, em)


def pecten_mask(s, x, y, r, inset=0.0):
    o = pecten_outline(r - inset); return fill((s.ht, s.w), [np.array([(x + a, y - b) for a, b in o])])


def draw_pecten(s, x, y, r, em=.9):
    """Flat pecten for headers and boards."""
    s.paint(pecten_mask(s, x, y, r), (214, 30, 34), em); s.paint(pecten_mask(s, x, y, r, r * .11), (252, 208, 22), em)
    for k in range(-3, 4): a = math.pi / 2 + k * .40; s.line(x + k * r * .045, y + r * .56, x + r * .78 * math.cos(a), y - r * .72 * math.sin(a), max(2, r * .055), (214, 30, 34), em)
    s.rect(x - r * .30, y + r * .58, r * .60, max(2, r * .05), (214, 30, 34), em)


def grad(s, c0, c1, em=0.0):
    t = np.linspace(0, 1, s.ht)[:, None, None]; c = (np.array(c0) * (1 - t) + np.array(c1) * t) / 255; s.A[:] = c; s.M[:] = s.A * em


def ball76(s, x, y, r, em):
    """Navy-edged 76 on orange."""
    m = s.text("black", "76", x - r * .66, y - r * .50, r * 1.32, r * 1.0, -.07); s.paint(dilate(m, r * .050), (255, 255, 255), em); s.paint(m, (20, 44, 104), .25)


def ball(s, x, y, r, col, em=.12):
    """Shaded fruit: dark rim, body, highlight. Painted in a small window, the sheets hold thousands."""
    a, b, c, d = max(0, int(x - r - 2)), max(0, int(y - r - 2)), min(s.w, int(x + r + 3)), min(s.ht, int(y + r + 3))
    if c <= a or d <= b: return
    yy, xx = np.mgrid[b:d, a:c] + .5; q = np.hypot(xx - x, yy - y) / r; m = np.clip((1 - q) * r + .5, 0, 1)[..., None]; l = np.clip(1.08 - .55 * q ** 2 - .22 * ((yy - y) / r), .25, 1.25)[..., None]; hi = np.clip(1 - np.hypot(xx - x + r * .32, yy - y + r * .36) / (r * .30), 0, 1)[..., None] * .45; k = (slice(b, d), slice(a, c))
    v = np.clip(np.array(col, float) / 255 * l + hi, 0, 1); s.A[k] = s.A[k] * (1 - m) + v * m; s.M[k] = s.M[k] * (1 - m) + v * em * m; s.H[k] = np.where(m[..., 0] > .5, np.clip(1 - q ** 2, 0, 1), s.H[k])


def leaf_fast(s, x, y, r, col):
    """Small random-looking leaf: an ellipse with a light midrib."""
    a = (x * 12.9 + y * 7.3) % math.pi; c, k = math.cos(a), math.sin(a); x0, y0, x1, y1 = max(0, int(x - r)), max(0, int(y - r)), min(s.w, int(x + r + 1)), min(s.ht, int(y + r + 1))
    if x1 <= x0 or y1 <= y0: return
    yy, xx = np.mgrid[y0:y1, x0:x1] + .5; u, v = (xx - x) * c + (yy - y) * k, (yy - y) * c - (xx - x) * k; q = np.hypot(u / r, v / (r * .45)); m = np.clip((1 - q) * r * .45 + .5, 0, 1)[..., None]; l = (1.05 - .35 * q + .25 * (np.abs(v) < .9))[..., None]; w = (slice(y0, y1), slice(x0, x1)); z = np.clip(np.array(col, float) / 255 * l, 0, 1)
    s.A[w] = s.A[w] * (1 - m) + z * m; s.M[w] = s.M[w] * (1 - m) + z * .10 * m; s.H[w] = np.where(m[..., 0] > .5, np.clip(1 - q, 0, 1), s.H[w])


def _shrink(src, dst):
    """Area-averaging matrix, dst x src."""
    e = np.linspace(0, src, dst + 1); k = np.arange(src); m = np.clip(np.minimum(e[1:, None], k[None] + 1) - np.maximum(e[:-1, None], k[None]), 0, 1); return m / m.sum(1, keepdims=True)


def frame(s, col, w, em=0.0, i=0):
    """Border of width w, inset i."""
    a, b = s.w - 2 * i, s.ht - 2 * i; s.rect(i, i, a, w, col, em); s.rect(i, s.ht - i - w, a, w, col, em); s.rect(i, i, w, b, col, em); s.rect(s.w - i - w, i, w, b, col, em)


def brand_shell(s):
    wht, yel, red, dk = (250, 250, 248), (252, 208, 22), (214, 30, 34), (60, 62, 68)
    s.use("PECTEN"); s.rect(0, 0, s.w, s.ht, yel, .90); K = 14; r = 256     # mapped onto the fluted relief: grooves red, ribs yellow
    a0, a1 = math.radians(-15), math.radians(195)
    for k in range(0, K + 1, 2): a = a0 + (a1 - a0) * k / K; e = .84 * r; s.line(256 + (.24 - .48 * k / K) * r, 256 + .60 * r, 256 + e * math.cos(a), 256 - e * math.sin(a) * .93, 9, red, .9)
    s.use("PRICE"); W, H = s.w, s.ht; s.rect(0, 0, W, H, wht, .55); s.rect(0, 0, W, 132, yel, .85); s.rect(0, 132, W, 8, red, .9); words(s, "heavy", "Shell", 60, 26, 240, 84, red, .8)
    words(s, "sans", "Regular", 26, 158, 180, 36, dk); s.rect(18, 206, W - 36, 176, (18, 18, 20)); x = led(s, "4.45", 38, 248, 92, (255, 60, 40), 1.0, (44, 18, 16)); nine_tenths(s, x - 4, 248, 92, (255, 60, 40))
    s.rect(18, 400, W - 36, 120, (196, 24, 34), .7); words(s, "heavy", "V-Power", 44, 414, 272, 56, wht, .95); words(s, "sans", "NiTRO+ PREMIUM", 62, 484, 236, 22, yel, .8); s.rect(18, 534, W - 36, 62, (34, 84, 168), .6); words(s, "sans", "AIR  -  PAY AT PUMP", 36, 552, 288, 26, wht, .9)
    s.rect(18, 612, W - 36, 182, (186, 24, 32), .7); words(s, "heavy", "Jacksons", 36, 634, 288, 74, wht, 1.0); words(s, "sans", "FOOD STORE", 76, 728, 208, 34, yel, .9)
    s.use("STORE"); grad(s, (214, 32, 36), (206, 28, 32), .55); words(s, "heavy", "Jacksons", 120, 3, 784, 154, wht, 1.0)
    s.use("FOODS"); grad(s, (214, 32, 36), (206, 28, 32), .55); words(s, "sans", "FOOD STORE  -  COFFEE  -  COLD DRINKS", 30, 46, 964, 66, (255, 226, 96), .95)
    s.use("HEADER"); W, H = s.w, s.ht; s.rect(0, 0, W, H, yel, .75); s.rect(0, H - 30, W, 30, red, .8); draw_pecten(s, 82, 64, 54); words(s, "heavy", "V-Power", 160, 22, 320, 62, red, .6); words(s, "sans", "NiTRO+ PREMIUM GASOLINE", 168, 98, 300, 20, dk)


def brand_76(s):
    wht, org, red, nav = (252, 250, 246), (246, 100, 22), (206, 38, 34), (20, 44, 104)
    s.use("BALL"); yy, xx = np.mgrid[0:512, 0:512]; s.A[:] = np.array(org) / 255; s.M[:] = s.A * .80; ball76(s, 256, 256, 218, .95); s.R[:] = .30
    s.use("PRICE"); W, H = s.w, s.ht; s.rect(0, 0, W, H, wht, .55); s.rect(14, 14, W - 28, 214, org, .85); ball76(s, W / 2, 121, 112, .95)
    words(s, "sans", "UNLEADED", 40, 246, 280, 40, nav, .2); s.rect(18, 300, W - 36, 176, (16, 16, 20)); x = led(s, "4.99", 38, 342, 92, (255, 120, 24), 1.0, (46, 26, 14)); nine_tenths(s, x - 4, 342, 92, (255, 120, 24)); s.rect(18, 488, W - 36, 54, red, .7); words(s, "sans", "CASH PRICE", 62, 500, 236, 30, wht, .95)
    s.rect(18, 558, W - 36, 74, nav, .6); words(s, "sans", "TOP TIER GAS", 44, 580, 272, 30, wht, .9); s.rect(18, 648, W - 36, 148, org, .8); words(s, "heavy", "MINI MART", 36, 672, 288, 50, wht, 1.0); words(s, "sans", "KC's  -  OPEN LATE", 52, 744, 256, 26, nav, .2)
    s.use("STORE"); s.rect(0, 0, s.w, s.ht, (246, 104, 26), .72); m = s.text("heavy", "KC's MINI MART", 24, 10, 976, 140, .01, fit=True); s.paint(dilate(m, 4), nav, .2); s.paint(m, wht, 1.0)
    s.use("FOODS"); s.rect(0, 0, s.w, s.ht, nav, .5); words(s, "sans", "COLD BEER  -  SNACKS  -  LOTTERY  -  ATM", 40, 46, 944, 68, wht, .9)
    s.use("HEADER"); W, H = s.w, s.ht; s.rect(0, 0, W, H, (246, 104, 26), .7); s.rect(0, H - 24, W, 24, red, .7); s.paint(s.disc(84, 68, 58), wht, .7); s.paint(s.disc(84, 68, 53), org, .8); ball76(s, 84, 68, 50, .9); words(s, "sans", "TOP TIER GASOLINE", 168, 30, 316, 30, wht, .9); words(s, "sans", "PAY HERE OR INSIDE", 168, 82, 300, 22, nav, .1)


PRICES = {"shell": (("87", "4.45"), ("89", "4.70"), ("92", "4.95"), "52.07", "11.701"), "g76": (("87", "4.99"), ("89", "5.19"), ("92", "5.39"), "38.92", "7.799")}        # not photographed: carried over from the Division St stations
TINTS = {"shell": ((246, 246, 244), (252, 208, 22), (214, 30, 34)), "g76": ((246, 246, 244), (70, 120, 200), (246, 104, 26))}


def pump_face(s, key):
    """Dispenser face: sale display, card terminal, grade buttons with prices, instructions. Sub-rectangles are reused on the raised parts."""
    W, H = s.w, s.ht; g, tc = PRICES[key], TINTS[key]; ink = (34, 36, 44); s.rect(0, 0, W, H, (222, 225, 228)); s.rect(0, 0, W, 6, (150, 154, 160)); s.rect(56, 20, 330, 170, (34, 36, 42)); lc = (150, 226, 190)
    for k, (lab, val) in enumerate((("THIS SALE $", g[3]), ("GALLONS", g[4]))): y = 30 + k * 78; s.rect(66, y, 310, 70, (22, 34, 34), .10); words(s, "sans", lab, 74, y + 8, 96, 13, (220, 224, 226), .3); led(s, val, 176, y + 20, 42, lc, 1.0, (26, 44, 42))
    s.rect(40, 218, 130, 138, (52, 54, 60)); s.rect(48, 226, 114, 62, (96, 170, 214), .9); words(s, "sans", "INSERT CARD", 54, 236, 102, 14, (12, 30, 60), .1); words(s, "sans", "OR PAY INSIDE", 54, 258, 102, 13, (12, 30, 60), .1)
    for i in range(3):
        for j in range(3): s.rect(52 + j * 22, 296 + i * 18, 18, 14, (196, 198, 202))
    s.rect(122, 300, 38, 8, (10, 10, 12)); s.rect(122, 318, 38, 24, (70, 200, 110), .5)
    s.rect(182, 218, 204, 138, (244, 245, 246)); words(s, "sans", "SELECT GRADE", 196, 228, 176, 16, ink); words(s, "sans", "LIFT NOZZLE, PUSH BUTTON", 196, 254, 176, 11, ink); [s.rect(196, 278 + k * 16, 176 - 22 * (k % 3), 6, (130, 134, 142)) for k in range(4)]
    for k, (oc, pr) in enumerate(g[:3]):
        x = 190 + 62.4 * k; c = tc[k]; d = ink if sum(c) > 480 else (250, 250, 250); s.rect(x, 366, 54, 56, (20, 20, 24)); led(s, pr, x + 5, 384, 17, (255, 96, 48), 1.0); s.rect(x, 427, 52, 54, c, .35); words(s, "sans", oc, x + 7, 433, 38, 27, d, .2 if sum(d) > 400 else 0); words(s, "sans", "PUSH", x + 10, 466, 32, 9, d)
    s.rect(40, 372, 130, 104, (250, 222, 60)); words(s, "sans", "WARNING", 50, 380, 110, 16, (20, 20, 22)); [s.rect(50, 404 + i * 13, 110 - 16 * (i % 2), 5, (40, 40, 44)) for i in range(5)]
    s.rect(14, 496, W - 28, 4, (150, 154, 160)); s.rect(20, 512, 170, 110, (250, 250, 250)); words(s, "sans", "NO SMOKING", 30, 520, 150, 18, (200, 30, 34)); words(s, "sans", "STOP ENGINE", 30, 548, 150, 16, ink); [s.rect(30, 578 + i * 12, 148 - 30 * (i % 2), 5, (110, 112, 120)) for i in range(3)]; s.rect(206, 512, 176, 110, tc[2]); words(s, "sans", "UNLEADED", 218, 524, 152, 24, (250, 250, 250), .2); words(s, "sans", "CONTAINS 10% ETHANOL", 218, 562, 152, 12, (250, 250, 250)); [s.rect(218 + i * 12, 584, (i * 5) % 7 + 3, 26, (250, 250, 250)) for i in range(12)]; s.R[:] = .35
    k = (slice(20, 190), slice(56, 386)); s.R[k] = .12; gr = np.zeros((H, W)); gr[14:196, 50:392] = 1; gr[20:190, 56:386] = 0; s.H[:] += .25 * blur(gr, 1.5) - .15 * ((np.mgrid[0:H, 0:W][0] % 170) < 2)
    s.use("SKIRT"); W, H = s.w, s.ht; yy, xx = np.mgrid[0:H, 0:W]; c = {"shell": (252, 208, 22), "g76": (246, 104, 26)}[key]; s.rect(0, 0, W, H, (238, 239, 240)); s.paint((yy > 26) * 1.0, c, .1)
    if key == "shell": draw_pecten(s, 62, 76, 40, .2); s.rect(0, 26, W, 7, (214, 30, 34)); words(s, "heavy", "Shell", 128, 50, 150, 54, (214, 30, 34))
    else: s.paint(s.disc(60, 78, 40), (252, 250, 246)); ball76(s, 60, 78, 40, .1)
    s.R[:] = .4


def sheet_gas(s, G):
    for key in ("shell", "g76"):
        brand(key); {"shell": brand_shell, "g76": brand_76}[key](s); pump_face(s.use("PUMP"), key)
        s.use("CLEAR"); s.rect(0, 0, s.w, s.ht, (246, 246, 244), .25); s.rect(4, 4, s.w - 8, s.ht - 8, (246, 206, 50), .35); words(s, "sans", {"shell": "CLEARANCE 14'-0\"", "g76": "CLEARANCE 14'-6\""}[key], 22, 28, 340, 40, (24, 24, 28), .4); s.use("NUM")
        for k in range(6): s.rect(k * 64, 0, 64, 64, (28, 30, 36)); s.rect(k * 64 + 3, 3, 58, 58, {"shell": (214, 30, 34), "g76": (246, 104, 26)}[key], .3); words(s, "sans", str(k + 1), k * 64 + 14, 12, 36, 40, (252, 252, 252), .5)
    # --- cooler: six doors of bottles and cans on four lit shelves
    s.use("COOLER"); W, H = s.w, s.ht; y, x = np.mgrid[0:H, 0:W]; s.A[:] = (np.array([.62, .70, .76]) * (.55 + .45 * np.cos((x % (W / 6)) / (W / 6) * 6.283 + math.pi)[..., None] * .5 + .2)).clip(0, 1); s.M[:] = s.A * .55
    cols = [(196, 28, 36), (28, 80, 180), (236, 178, 30), (46, 142, 72), (240, 240, 244), (230, 104, 30), (110, 50, 150), (40, 170, 200), (28, 28, 32), (150, 210, 70)]
    for r in range(4):
        b = (r + 1) * H / 4 - 10; a = 4.0
        while a < W - 20:
            c = np.array(cols[int(G.integers(10))], float); n = int(G.integers(2, 4)); tall = r < 2; w = G.uniform(17, 21) if tall else G.uniform(20, 25); h = G.uniform(90, 104) if tall else G.uniform(54, 92)
            for _ in range(n):
                if a > W - w: break
                s.rect(a, b - h * (.74 if tall else 1), w, h * (.74 if tall else 1), c * .82, .75); s.rect(a + w * .2, b - h * (.70 if tall else .95), w * .22, h * .6, np.minimum(c * 1.25 + 30, 255), .85)
                if tall: s.rect(a + w * .30, b - h, w * .40, h * .28, c * .7, .6); s.rect(a + w * .26, b - h - 4, w * .48, 9, (240, 240, 240), .7)
                s.rect(a + 1, b - h * .46, w - 2, h * .20, (40, 42, 52) if c.sum() > 560 else (246, 244, 236), .7); a += w + 2
            a += 3
        s.rect(0, b, W, 10, (210, 220, 226), .8); [s.rect(k, b + 2, 22, 7, (250, 220, 60) if (k // 30) % 3 else (230, 60, 50), .9) for k in range(6, W, 30)]
    s.rect(0, 0, W, 6, (255, 255, 255), 1.0)
    # --- snack shelf: four rows of bags, bars, jars and boxes
    s.use("SHELF"); W, H = s.w, s.ht; s.rect(0, 0, W, H, (70, 66, 62), .15)
    for r in range(4):
        b = (r + 1) * 64 - 2; a = 2.0
        while a < W - 14:
            c = np.array(cols[int(G.integers(10))], float) * G.uniform(.75, 1.05); w = [(34, 44), (15, 20), (20, 26), (26, 40)][r]; w = G.uniform(*w); h = G.uniform(46, 58) * (.9 if r == 1 else 1)
            for _ in range(int(G.integers(2, 5))):
                if a > W - w: break
                s.rect(a, b - h, w, h, c, .42); s.rect(a + 2, b - h + 2, w - 4, 4, np.minimum(c + 60, 255), .5); s.rect(a + 3, b - h * .66, w - 6, h * .26, (50, 46, 52) if c.sum() > 430 else (246, 240, 226), .45)
                if r in (0, 3): s.paint(s.disc(a + w / 2, b - h * .22, w * .22, h * .12), np.minimum(c * .4 + 130, 255), .4)
                a += w + 1.5
            a += 2
    s.use("CIGS"); W, H = s.w, s.ht; s.rect(0, 0, W, H, (40, 40, 44), .2)
    for r in range(6):
        for k in range(26): c = [(200, 40, 44), (238, 238, 236), (40, 90, 160), (60, 130, 80), (212, 176, 80), (30, 30, 34)][int(G.integers(6))]; x = 6 + k * 23.6; y = 8 + r * 52; s.rect(x, y, 20, 42, c, .5); s.rect(x, y, 20, 12, np.minimum(np.array(c) + 70, 255), .55); s.rect(x + 3, y + 20, 14, 8, (244, 244, 240) if sum(c) < 500 else (40, 40, 60), .5)
        s.rect(0, 50 + r * 52, W, 7, (236, 236, 230), .9)
    s.use("DELI"); s.rect(0, 0, s.w, s.ht, (150, 34, 36), .3); [s.rect(12 + k * 76, 14, 68, 100, c, .5) for k, c in enumerate(((246, 214, 70), (40, 140, 80), (240, 240, 240), (230, 110, 40), (60, 100, 190), (246, 214, 70), (210, 60, 90), (240, 240, 240)))]
    for k, t in enumerate(("$1", "$2", "$5", "$10", "$20", "$3", "$5", "$30")): words(s, "black", t, 20 + k * 76, 42, 52, 34, (26, 26, 30), .1)
    s.use("ICE"); grad(s, (236, 242, 248), (214, 228, 240), .18); m = s.text("black", "ICE", 20, 40, 260, 120); s.paint(dilate(m, 6), (20, 60, 150), .2); s.paint(m, (70, 150, 230), .3); m2 = (np.mgrid[0:s.ht, 0:s.w][0] < 92) * m; s.paint(m2, (190, 226, 250), .35); words(s, "sans", "PURE  -  10 LB BAGS", 30, 190, 240, 24, (20, 60, 150)); [s.line(x, 300, x + 24, 250, 7, (150, 200, 238)) for x in range(20, 280, 36)]
    s.use("PROPANE"); W, H = s.w, s.ht; s.rect(0, 0, W, H, (40, 44, 50))
    for r in range(2):
        for k in range(3): x, y = 58 + k * 104, 74 + r * 150; s.paint(s.disc(x, y + 24, 45, 50), (226, 228, 230)); s.rect(x - 45, y, 90, 48, (226, 228, 230)); s.rect(x - 22, y - 42, 44, 20, (196, 198, 202)); s.rect(x - 7, y - 38, 14, 14, (60, 62, 66)); s.rect(x - 36, y + 8, 72, 30, (40, 100, 180)); words(s, "sans", "PROPANE", x - 32, y + 15, 64, 15, (250, 250, 250)); s.A[int(y - 30):int(y + 75), int(x + 24):int(x + 45)] *= .8
    for i, (bg, t1, t2, t3, c1) in enumerate((((240, 210, 60), "2 FOR", "$4", "ENERGY DRINKS", (190, 30, 34)), ((36, 96, 180), "ANY SIZE", "99\u00a2", "FOUNTAIN DRINK", (255, 255, 255)), ((190, 32, 38), "HOT", "COFFEE", "FRESH ALL DAY", (255, 240, 200)), ((40, 130, 80), "LOTTERY", "PLAY", "HERE", (255, 236, 90)))):
        s.use(f"POST{i}"); s.rect(0, 0, 256, 320, (246, 246, 242), .2); s.rect(10, 10, 236, 300, bg, .30); words(s, "sans", t1, 30, 28, 196, 40, c1, .4); words(s, "black", t2, 24, 86, 208, 104, c1, .45); s.rect(24, 212, 208, 3, c1, .3); words(s, "sans", t3, 28, 232, 200, 34, c1, .4)
    s.use("OPEN"); s.rect(0, 0, s.w, s.ht, (16, 17, 22)); s.neon(s.text("round", "OPEN", 62, 40, 260, 80), (255, 50, 40), 3.6); e = s.disc(192, 80, 176, 68); s.neon(e, (70, 130, 255), 3.2)
    s.use("NOSMOKE"); s.rect(0, 0, 256, 192, (248, 248, 246)); s.paint(np.clip(s.disc(70, 70, 54) - s.disc(70, 70, 43), 0, 1), (206, 30, 34)); s.rect(40, 64, 60, 12, (30, 30, 34)); s.line(34, 34, 106, 106, 11, (206, 30, 34)); words(s, "sans", "NO", 146, 26, 84, 34, (206, 30, 34)); words(s, "sans", "SMOKING", 138, 72, 102, 24, (206, 30, 34)); words(s, "sans", "TURN OFF ENGINE", 22, 146, 212, 24, (30, 30, 34))
    s.use("ADA"); s.rect(0, 0, 192, 192, (26, 84, 180)); wht = (240, 242, 244); s.paint(s.disc(87, 39, 13), wht); s.paint(np.clip(s.disc(92, 120, 45) - s.disc(92, 120, 35), 0, 1) * (np.mgrid[0:192, 0:192][1] < 126), wht); [s.line(*[q * .75 for q in p], wht) for p in ((118, 74, 122, 138, 15), (121, 104, 160, 104, 11), (122, 138, 166, 138, 15), (166, 138, 186, 192, 15), (186, 192, 208, 186, 12))]; s.R[:] = .85
    s.use("HOURS"); s.rect(0, 0, 192, 192, (246, 246, 244), .1); words(s, "sans", "OPEN", 24, 16, 144, 40, (200, 30, 34), .1); words(s, "sans", "WELCOME", 20, 76, 152, 28, (24, 30, 70)); [s.rect(26, 122 + 16 * k, 140 - 30 * (k % 2), 6, (90, 92, 100)) for k in range(4)]
    s.use("ATM"); s.rect(0, 0, s.w, s.ht, (30, 60, 130), .5); words(s, "black", "ATM", 16, 20, 128, 60, (255, 255, 255), .9); s.rect(30, 104, 100, 62, (120, 190, 230), .8); s.rect(30, 180, 100, 24, (180, 184, 190))
    s.use("GRILLE"); k = np.arange(192) % 12; s.A[:] = (np.where(k < 7, .58 + .03 * k, .10)[:, None] * np.ones((1, 192)))[..., None]; s.H[:] = np.where(k < 7, k / 7, 0)[:, None]; yy, xx = np.mgrid[0:192, 0:192]; b = np.minimum(np.minimum(xx, yy), 191 - np.maximum(xx, yy)) < 8; s.A[b] = .62; s.H[b] = .9
    s.use("AIR"); s.rect(0, 0, s.w, s.ht, (204, 40, 40), .1); words(s, "black", "AIR", 30, 16, 228, 74, (255, 255, 255), .3); words(s, "sans", "& WATER", 54, 100, 180, 28, (255, 226, 90), .2); s.rect(60, 144, 168, 60, (214, 216, 220)); s.rect(76, 156, 60, 20, (40, 60, 50), .2); s.paint(s.disc(190, 174, 17), (40, 42, 48))


def icon_row(s, x, y, k, col):
    """Pint, knife and fork, chair: the tavern's three marks, k = height."""
    s.paint(fill((s.ht, s.w), [np.array([(x - .22 * k, y), (x + .22 * k, y), (x + .19 * k, y + .35 * k), (x + .15 * k, y + k), (x - .15 * k, y + k), (x - .19 * k, y + .35 * k)])]), col); w = .085 * k; a = x + 1.55 * k
    s.line(a - .10 * k, y + .05 * k, a - .10 * k, y + k, w, col); s.line(a - .13 * k, y + .06 * k, a - .13 * k, y + .5 * k, w, col); s.line(a + .14 * k, y + .40 * k, a + .14 * k, y + k, w, col); [s.line(a + (.14 + q) * k, y + .04 * k, a + (.14 + q) * k, y + .36 * k, w * .45, col) for q in (-.08, 0, .08)]; s.line(a + .06 * k, y + .38 * k, a + .22 * k, y + .38 * k, w * .8, col)
    b = x + 3.0 * k; s.line(b - .20 * k, y, b - .12 * k, y + .55 * k, w, col); s.line(b + .02 * k, y, b + .05 * k, y + .5 * k, w, col); s.line(b - .2 * k, y + .05 * k, b + .02 * k, y + .05 * k, w, col); s.line(b - .17 * k, y + .25 * k, b + .03 * k, y + .25 * k, w, col); s.line(b - .14 * k, y + .55 * k, b + .30 * k, y + .55 * k, w * 1.3, col); [s.line(b + p * k, y + .55 * k, b + q * k, y + k, w * .9, col) for p, q in ((-.10, -.16), (.06, .04), (.26, .32))]


def notched(s, i, r, w, col, em=0.0):
    """Frame with scooped corners, inset i, corner radius r."""
    W, H = s.w, s.ht; yy, xx = np.mgrid[0:H, 0:W] + .5; d = np.minimum(np.minimum(xx - i, W - i - xx), np.minimum(yy - i, H - i - yy)); c = np.minimum(np.minimum(np.hypot(xx - i, yy - i), np.hypot(W - i - xx, yy - i)), np.minimum(np.hypot(xx - i, H - i - yy), np.hypot(W - i - xx, H - i - yy))) - r; d = np.minimum(d, c); s.paint(np.clip(d + .5, 0, 1) * np.clip(w - d + .5, 0, 1), col, em)


def qfc_mark(s, x, y, w, h, ink, crown, em):
    """Letters with the crown sitting on the Q."""
    m = s.text("serif", "QFC", x, y + h * .26, w, h * .74); s.paint(m, ink, em); a = x + w * .20; r = h * .17; P = [(-1, 1), (-1.25, -.15), (-.62, .30), (-.55, -.75), (0, .12), (.55, -.75), (.62, .30), (1.25, -.15), (1, 1)]; s.paint(fill((s.ht, s.w), [np.array([(a + p * r * 1.15, y + h * .13 + q * r * .72) for p, q in P])]), crown, em); [s.paint(s.disc(a + p * r * 1.15, y + h * .13 + q * r * .72 - r * .1, r * .13), crown, em) for p, q in ((-1.25, -.15), (-.55, -.75), (.55, -.75), (1.25, -.15))]


def sheet_burnside(s, G):
    pick = lambda c: c[int(G.integers(len(c)))]; yel, blu, wht = (252, 206, 34), (30, 62, 150), (250, 250, 246)
    brand("qfc"); s.use("QFCSIGN"); W, H = s.w, s.ht; grad(s, (254, 214, 44), (250, 196, 24), .92); P = [(W * (.5 + a * W_), H * (.5 - b)) for a, b, W_ in [(q[0] / 2.84, q[1] / 2.05, 1.0) for q in arch_sign(2.84, 2.05)]]; m = fill((H, W), [np.array(P)]); P2 = [(W / 2 + (x - W / 2) * .945, H / 2 + (y - H / 2) * .93) for x, y in P]; s.paint(np.clip(1 - fill((H, W), [np.array(P2)]), 0, 1), blu, .5)
    qfc_mark(s, W * .20, H * .18, W * .62, H * .44, blu, blu, .25); s.rect(W * .14, H * .655, W * .72, 7, blu, .25); words(s, "serif", "Quality Food Centers", W * .12, H * .70, W * .76, H * .11, blu, .25); s.rect(W * .14, H * .845, W * .72, 5, blu, .25)
    s.use("READER"); W, H = s.w, s.ht; s.rect(0, 0, W, H, (250, 249, 240), .85); frame(s, (40, 56, 50), 10)
    for k, t in enumerate(("ROSE     12.49", "AVOCADOS 3/$5", "CRAB  16.99 LB")): words(s, "narrow", t, 30, 24 + 90 * k, W - 60, 70, (22, 22, 26), .1, fit=False); s.rect(14, 100 + 90 * k, W - 28, 4, (190, 190, 184), .5)
    s.use("HOURS24"); s.rect(0, 0, s.w, s.ht, yel, .9); frame(s, blu, 9, .4); words(s, "sans", "OPEN 24 HOURS", 30, 26, s.w - 60, 58, blu, .25); s.use("PHARM"); s.rect(0, 0, s.w, s.ht, blu, .65); frame(s, yel, 9, .9); words(s, "sans", "Pharmacy", 60, 20, s.w - 120, 72, yel, 1.0)
    s.use("SEAF"); s.rect(0, 0, s.w, s.ht, yel, .85); frame(s, blu, 10, .4); words(s, "sans", "Seafood \u00b7 Floral", 40, 26, s.w - 80, 82, blu, .25); words(s, "sans", "Natural Foods", 40, 122, s.w - 80, 82, blu, .25)
    s.use("SBUX"); s.rect(0, 0, s.w, s.ht, (32, 74, 62), .12); words(s, "sans", "STARBUCKS COFFEE", 20, 17, s.w - 40, 56, (226, 255, 246), 1.0)
    s.use("BANNER"); s.rect(0, 0, s.w, s.ht, (36, 76, 168), .18); words(s, "heavy", "FREE PICKUP", 40, 22, s.w - 80, 98, wht, .25); words(s, "sans", "ORDER ONLINE AT QFC.COM", 80, 142, s.w - 160, 34, yel, .25)
    # --- tavern: wall sign on the same olive block as the wall, courses in step with it
    brand("tt"); s.use("TTWALL"); W, H = s.w, s.ht; yy, xx = np.mgrid[0:H, 0:W] + .5; m_ = H / 2.0; v, u = (H - yy) / m_, xx / m_; r = np.floor(v / .2).astype(int); e = np.minimum(np.abs((v + .1) % .2 - .1), np.abs((u + .2 * (r % 2) + .2) % .4 - .2)) * m_; j = np.clip(2.2 - e, 0, 1); ol = np.array(WALL_OLIVE) / 255; f = noise(H, W, 2.0, 4.16, .4, 8, seed=3) - .5; w = .97 * (1 - .22 * j) + .07 * f; s.A[:] = ol * w[..., None]; s.H[:] = .8 * (1 - j); s.R[:] = .78; base = s.A.copy()
    c = (240, 239, 230); notched(s, 12, 78, 11, c, .10); notched(s, 32, 74, 4, c, .10); words(s, "slab", "TABOR", 310, 92, 650, 92, c, .10, track=.22, fit=False); words(s, "slab", "TAVERN", 232, 262, 806, 92, c, .10, track=.16, fit=False); s.line(190, 222, 1082, 222, 6, c, .10); s.paint(fill((H, W), [np.array([(186, 222), (226, 206), (226, 238)])]), c, .10); s.paint(s.disc(1084, 222, 11), c, .10); icon_row(s, 470, 410, 102, c); k = np.abs(s.A - base).sum(2) > .25; s.A[k] = s.A[k] * (.90 + .10 * (1 - j[k]))[:, None]
    s.use("AFRAME"); W, H = s.w, s.ht; s.rect(0, 0, W, H, (244, 242, 232), .06); k = (52, 46, 40); notched(s, 12, 26, 4, k); words(s, "slab", "TABOR", 62, 42, 196, 32, k, track=.2, fit=False); words(s, "slab", "TAVERN", 52, 86, 216, 32, k, track=.14, fit=False); icon_row(s, 92, 134, 42, k); words(s, "slab", "OPEN", 62, 200, 196, 48, k); [words(s, "slab", t, 46, 262 + 46 * i, 228, 36, k) for i, t in enumerate(("Lunch", "Dinner", "Sat.-Sun.", "Brunch"))]
    s.use("CHALK"); W, H = s.w, s.ht; s.A[:] = (np.array([.13, .14, .14]) + .10 * (noise(H, W, 1.45, 2.9, 1.4, .5, seed=8) - .5)[..., None]).clip(0, 1); s.M[:] = s.A * .2; words(s, "slab", "TABOR TAVERN", 190, 18, 480, 40, (238, 232, 214), .35, track=.1, fit=False); words(s, "casual", "on tap", 350, 64, 160, 38, (246, 206, 96), .4); s.line(40, 108, W - 40, 108, 3, (214, 210, 196), .3)
    for i, t in enumerate(("IPA", "Pilsner", "Porter", "Pale Ale", "Red Ale", "Hefeweizen", "Stout", "Cider", "Saison", "Kolsch", "Amber", "Guest Tap")): a, b = 40 + 274 * (i // 4), 126 + 72 * (i % 4); words(s, "casual", t, a, b, 168, 34, ((238, 236, 226), (250, 206, 110), (170, 216, 226), (246, 166, 140))[i % 4], .35); s.rect(a, b + 44, 150 - 12 * (i % 3), 4, (180, 178, 170), .25); words(s, "casual", "$7", a + 204, b + 4, 32, 26, (238, 236, 226), .35)
    s.use("CLOCK"); s.rect(0, 0, 256, 256, (246, 242, 230), .35); s.paint(np.clip(s.disc(128, 128, 127) - s.disc(128, 128, 112), 0, 1), (60, 44, 34)); [s.line(128 + 94 * math.sin(.5236 * i), 128 - 94 * math.cos(.5236 * i), 128 + 106 * math.sin(.5236 * i), 128 - 106 * math.cos(.5236 * i), 6, (30, 30, 30)) for i in range(12)]; s.line(128, 128, 84, 92, 9, (24, 24, 24)); s.line(128, 128, 156, 46, 6, (24, 24, 24))
    s.use("TV"); s.rect(0, 0, 256, 144, (40, 110, 60), .8); [s.rect(0, 30 + 22 * i, 256, 11, (52, 128, 70), .8) for i in range(5)]; s.rect(0, 0, 256, 26, (60, 74, 110), .7); [s.rect(20 + 31 * i, 50 + (i * 23) % 50, 9, 20, ((230, 230, 236), (190, 40, 44))[i % 2], .9) for i in range(8)]; s.rect(0, 122, 256, 22, (20, 34, 84), .9); words(s, "sans", "PORTLAND 2 - 1 SEATTLE", 10, 126, 190, 13, wht, 1.0)
    s.use("ADDR"); s.rect(0, 0, s.w, s.ht, (26, 26, 28)); words(s, "sans", "5325", 18, 10, s.w - 36, s.ht - 20, (244, 242, 232), .5)
    s.use("TROLLEY"); W, H = s.w, s.ht; t = np.linspace(0, 1, H)[:, None, None]; s.A[:] = (np.array((214, 192, 156)) * (1 - t) + np.array((150, 122, 88)) * t) / 255; s.M[:] = s.A * .22; dk, md, lt = (62, 44, 30), (118, 92, 64), (226, 208, 176); [s.rect(x, 70 - h, w_, h + 130, md, .15) for x, w_, h in ((0, 70, 20), (64, 50, 46), (380, 54, 38), (430, 50, 10))]; [s.rect(x, 62 + 30 * q, 12, 16, dk) for x in (12, 40, 78, 392, 412, 444) for q in range(3)]
    s.rect(110, 120, 270, 104, dk, .1); s.rect(98, 104, 294, 18, (90, 68, 46), .1); s.rect(130, 92, 230, 14, dk); [s.rect(120 + 36 * i, 130, 27, 40, lt, .25) for i in range(7)]; s.rect(110, 182, 270, 6, lt, .2); words(s, "sans", "MT. TABOR", 186, 192, 118, 18, lt, .2); [s.paint(s.disc(x, 232, 15), (40, 28, 20)) for x in (150, 190, 300, 340)]; s.line(236, 92, 170, 20, 4, dk); s.line(0, 20, W, 26, 2, dk); [s.line(0, y, W, y, 4, dk) for y in (250, 274)]; frame(s, (236, 226, 206), 9, .1)
    s.use("BOTTLES"); W, H = s.w, s.ht; yy, xx = np.mgrid[0:H, 0:W]; g = np.exp(-((xx % 300 - 150) / 110.) ** 2) * (.55 + .45 * (1 - (yy % 197) / 197.)); s.A[:] = np.array([.80, .50, .26]) * (.45 + .6 * g)[..., None] * (1 - .25 * (yy % 24 < 2))[..., None]; s.M[:] = s.A * np.array([.95, .72, .5]) * (.35 + .5 * g)[..., None]
    for r in range(3):
        b = 190 + 200 * r; a = 8.0
        while a < W - 26:
            if (a % 300) < 8 or (a % 300) > 272: a += 6; continue
            c = np.array(pick(((120, 60, 24), (48, 92, 50), (226, 220, 200), (168, 104, 40), (30, 34, 36), (196, 140, 60), (70, 110, 130), (150, 30, 34))), float); w = G.uniform(19, 27); h = G.uniform(104, 142); e = .55; s.rect(a, b - h * .66, w, h * .66, c, e); s.rect(a + w * .33, b - h, w * .34, h * .36, c * .9, e); s.rect(a + w * .30, b - h - 5, w * .40, 11, pick(((30, 30, 32), (206, 170, 70), (190, 40, 40))), .4); s.rect(a + 2, b - h * .46, w - 4, h * .26, pick(((246, 240, 222), (240, 220, 160), (30, 30, 34), (214, 60, 50))), .5); s.rect(a + 2, b - h * .62, 3, h * .55, np.minimum(c + 90, 255), .8); a += w + 5
    brand("qfc")
    # --- produce beds: eight sections, heaped fruit drawn back to front
    s.use("PRODUCE"); W, H = s.w / 8, s.ht; s.rect(0, 0, s.w, H, (52, 44, 34)); kinds = ((12, ((240, 140, 30), (246, 156, 44))), (11, ((190, 36, 40), (206, 60, 44), (214, 150, 60))), (10, ((246, 216, 60), (238, 206, 48))), (0, ((60, 120, 50), (88, 150, 64), (46, 96, 44))), (11, ((206, 46, 34), (220, 64, 40))), (11, ((70, 92, 44), (54, 74, 36))), (12, ((226, 50, 40), (246, 190, 40), (80, 150, 52))), (6, ((60, 60, 120), (176, 30, 56), (44, 48, 100))))
    for k, (r, cs) in enumerate(kinds):
        x0 = k * W; clip = Sheet.window(s, x0 + 4, 4, W - 8, H - 8)
        if r == 0:
            for j in range(260): x, y = G.uniform(0, W - 8), 372 * (j / 260) ** .9; [leaf_fast(clip, x + G.uniform(-9, 9), y + G.uniform(-6, 6), G.uniform(7, 13), pick(cs)) for _ in range(2)]
        else:
            st = r * 1.55
            for j in range(int(H / st) + 2):
                for i in range(int(W / (2 * r)) + 2): ball(clip, i * 2.05 * r + (j % 2) * r + G.uniform(-2, 2), j * st + G.uniform(-2, 2), r * G.uniform(.92, 1.08), pick(cs))
        s.rect(x0, 0, 4, H, (120, 88, 56)); s.rect(x0 + W - 4, 0, 4, H, (120, 88, 56))
    # --- glass-door coolers: six doors of bottles and cartons on lit shelves
    s.use("COOLER"); W, H = s.w, s.ht; y, x = np.mgrid[0:H, 0:W]; s.A[:] = (np.array([.66, .73, .78]) * (.72 + .28 * np.cos((x % (W / 6)) / (W / 6) * 6.283 + math.pi)[..., None] * .5)).clip(0, 1); s.M[:] = s.A * .5
    cols = [(196, 28, 36), (28, 80, 180), (236, 178, 30), (46, 142, 72), (240, 240, 244), (230, 104, 30), (110, 50, 150), (40, 170, 200), (240, 236, 220), (150, 210, 70)]
    for r in range(4):
        b = (r + 1) * H / 4 - 8; a = 4.0
        while a < W - 20:
            c = np.array(pick(cols), float); tall = r < 2; w = G.uniform(15, 19) if tall else G.uniform(18, 26); h = G.uniform(68, 80) if tall else G.uniform(44, 72)
            for _ in range(int(G.integers(2, 4))):
                if a > W - w: break
                s.rect(a, b - h * (.76 if tall else 1), w, h * (.76 if tall else 1), c * .84, .65); s.rect(a + w * .2, b - h * (.70 if tall else .95), w * .22, h * .6, np.minimum(c * 1.2 + 30, 255), .75)
                if tall: s.rect(a + w * .32, b - h, w * .36, h * .26, c * .7, .5)
                s.rect(a + 1, b - h * .46, w - 2, h * .20, (40, 42, 52) if c.sum() > 560 else (246, 244, 236), .6); a += w + 2
            a += 3
        s.rect(0, b, W, 8, (214, 222, 228), .8); [s.rect(k, b + 2, 20, 5, (250, 220, 60) if (k // 30) % 3 else (230, 60, 50), .8) for k in range(6, W, 30)]
    s.use("SHELF"); W, H = s.w, s.ht; s.rect(0, 0, W, H, (74, 68, 60), .12)                         # dry goods: bags, jars, tins, boxes
    for r in range(4):
        b = (r + 1) * 64 - 2; a = 2.0
        while a < W - 14:
            c = np.array(pick(cols), float) * G.uniform(.7, 1.0); w = G.uniform(*[(32, 42), (15, 20), (18, 24), (26, 40)][r]); h = G.uniform(46, 58) * (.9 if r == 1 else 1)
            for _ in range(int(G.integers(2, 5))):
                if a > W - w: break
                s.rect(a, b - h, w, h, c, .36); s.rect(a + 2, b - h + 2, w - 4, 4, np.minimum(c + 60, 255), .45); s.rect(a + 3, b - h * .66, w - 6, h * .26, (50, 46, 52) if c.sum() > 430 else (246, 240, 226), .4)
                if r in (0, 3): s.rect(a + w * .3, b - h * .32, w * .4, h * .2, np.minimum(c * .4 + 130, 255), .35)
                a += w + 1.5
            a += 2
    s.use("FLOWERS"); s.rect(0, 0, s.w, s.ht, (44, 74, 40)); fl = [(206, 52, 84), (244, 190, 48), (150, 100, 200), (244, 176, 190), (248, 246, 240), (238, 120, 50)]
    for j in range(900): leaf_fast(s, G.uniform(0, s.w), G.uniform(0, s.ht), G.uniform(8, 16), ((70, 120, 56), (96, 146, 70), (52, 96, 48))[j % 3])
    for j in range(430): x, y = G.uniform(0, s.w), 210 * (j / 430); c = fl[int(x / s.w * 12) % 6]; r = G.uniform(8, 14); [ball(s, x + r * .8 * math.cos(1.257 * k), y + r * .8 * math.sin(1.257 * k), r * .62, c, .15) for k in range(5)]; ball(s, x, y, r * .4, (250, 214, 90) if c[1] < 180 else (150, 90, 40), .15)
    s.use("HOURS"); s.rect(0, 0, 192, 192, (246, 246, 244), .1); words(s, "sans", "OPEN", 24, 16, 144, 40, (30, 62, 150), .1); words(s, "sans", "EVERY DAY", 20, 76, 152, 26, (40, 40, 46)); [s.rect(26, 122 + 16 * k, 140 - 30 * (k % 2), 6, (90, 92, 100)) for k in range(4)]
    s.use("TILL"); s.rect(0, 0, 192, 128, (24, 30, 40), .3); s.rect(6, 6, 110, 116, (238, 242, 246), .7); [s.rect(14, 16 + 14 * k, 60 + 9 * (k % 4), 6, (90, 100, 120), .4) for k in range(7)]; s.rect(122, 6, 64, 54, yel, .7); s.rect(122, 66, 64, 56, (70, 150, 220), .7); s.use("NUM")
    for k in range(8): s.rect(k * 64, 0, 64, 64, blu, .45); words(s, "black", str(k + 1), k * 64 + 12, 9, 40, 46, wht, 1.0)
    s.use("DEPT"); W = s.w / 6; s.rect(0, 0, s.w, s.ht, (44, 64, 56), .3); [words(s, "display", t, k * W + 14, 28, W - 28, 62, (250, 236, 190), .8) for k, t in enumerate(("DELI", "PRODUCE", "DAIRY", "MEAT", "SEAFOOD", "BAKERY"))]
    s.use("ADA"); s.rect(0, 0, 192, 192, (26, 84, 180)); wht = (240, 242, 244); s.paint(s.disc(87, 39, 13), wht); s.paint(np.clip(s.disc(92, 120, 45) - s.disc(92, 120, 35), 0, 1) * (np.mgrid[0:192, 0:192][1] < 126), wht); [s.line(*[q * .75 for q in p], wht) for p in ((118, 74, 122, 138, 15), (121, 104, 160, 104, 11), (122, 138, 166, 138, 15), (166, 138, 186, 192, 15), (186, 192, 208, 186, 12))]
    s.use("GRILLE"); k = np.arange(192) % 12; s.A[:] = (np.where(k < 7, .58 + .03 * k, .10)[:, None] * np.ones((1, 192)))[..., None]; s.H[:] = np.where(k < 7, k / 7, 0)[:, None]; yy, xx = np.mgrid[0:192, 0:192]; b = np.minimum(np.minimum(xx, yy), 191 - np.maximum(xx, yy)) < 8; s.A[b] = .62; s.H[b] = .9
    s.use("FAN"); s.rect(0, 0, 184, 184, (150, 153, 156)); s.paint(s.disc(92, 92, 86), (34, 36, 40)); [s.line(92, 92, 92 + 74 * math.cos(a), 92 + 74 * math.sin(a), 24, (96, 100, 106)) for a in (0, 1.257, 2.513, 3.77, 5.027)]; [s.paint(np.clip(s.disc(92, 92, r) - s.disc(92, 92, r - 3), 0, 1), (190, 194, 198)) for r in range(22, 90, 12)]; s.paint(s.disc(92, 92, 15), (150, 154, 160)); s.R[:] = .5
    s.use("WIRE"); s.rect(0, 0, 192, 184, (64, 66, 70)); [s.rect(x, 0, 5, 184, (214, 218, 222), z=.9) for x in range(0, 192, 16)]; [s.rect(0, y, 192, 5, (224, 228, 232), z=1) for y in range(0, 184, 20)]; s.R[:] = .35
    s.use("ICE"); grad(s, (236, 242, 248), (214, 228, 240), .18); m = s.text("black", "ICE", 20, 40, 260, 120); s.paint(dilate(m, 6), (20, 60, 150), .2); s.paint(m, (70, 150, 230), .3); m2 = (np.mgrid[0:s.ht, 0:s.w][0] < 92) * m; s.paint(m2, (190, 226, 250), .35); words(s, "sans", "PURE  -  10 LB BAGS", 30, 190, 240, 24, (20, 60, 150)); [s.line(x, 300, x + 24, 250, 7, (150, 200, 238)) for x in range(20, 280, 36)]


WALL_OLIVE = (128, 120, 84)                           # same bytes as OLIVE; the sign is not vertex-tinted


def tex_signage(key):
    s = Sheet(); {"glisan_gas": sheet_gas, "east_burnside": sheet_burnside}[key](s, np.random.default_rng(76)); s.flush(); brand("")
    for n, i in SWATCH.items():
        c, e = {"white": ((255, 253, 248), .85), "led": ((244, 249, 255), 1.0), "warm": ((255, 222, 164), .95), "red": ((230, 36, 38), .7), "orange": ((246, 104, 26), .72), "yellow": ((252, 208, 22), .62), "green": ((60, 190, 100), .8), "ice": ((170, 220, 250), .9), "amber": ((255, 176, 80), .8), "black": ((10, 10, 12), 0),
                "sred": ((214, 32, 36), .55), "navy": ((20, 44, 104), .2), "offwhite": ((238, 239, 240), .10), "cream": ((246, 232, 198), .45), "qyel": ((252, 206, 34), .9), "qblue": ((30, 62, 150), .5), "dusk": ((70, 66, 62), .1), "teal": ((36, 120, 100), .5), "glow": ((255, 226, 168), 1.0), "ember": ((255, 140, 50), .8)}[n]
        k = (slice(1984, 2048), slice(i * 64, i * 64 + 64)); s.a[k] = np.array(c) / 255; s.e[k] = s.a[k] * e; s.r[k] = .42; s.h[k] = .5
    return s.a, normal_from(s.h, 2.0), np.dstack([np.ones((N, N)), s.r, np.zeros((N, N))]), s.e


def sheet(bands, rows, fn, ks):
    al, nr, om, em = np.zeros((N, N, 3)), np.zeros((N, N, 3)), np.ones((N, N, 3)), np.zeros((N, N, 3))
    for k, (h, hm, wm, _) in bands.items():
        r = slice(*rows[k]); t = fn(k, h, hm, wm); al[r] = np.clip(t[0], .004, 1); nr[r] = normal_from(t[1], ks.get(k, 2.0)); om[r, :, 1] = np.clip(t[2], .05, 1); om[r, :, 2] = t[3]
        om[r, :, 0] = np.clip(.72 + .5 * (t[1] - blur(t[1], 6)) + .22, .45, 1)                     # cavity occlusion from the height field
        if len(t) > 4: em[r] = np.clip(al[r] * np.array(t[4]) * 2, 0, 1)                            # bright map, low emission strength
    return al, nr, om, em


def band_texture(k, h, hm, wm):
    """albedo, height, roughness, metal, emission share for one trim band."""
    w = N; n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, w, hm, wm, b, lo, hi, 700 + 17 * s + len(k) * 7 + ord(k[0])); fine = n(.3, 25, s=1); mid = n(1.2, .5, s=2); y, x = np.mgrid[0:h, 0:w]; one = np.ones((h, w)); met = 0.0
    if k == "ASPH":                                    # worn forecourt asphalt: aggregate, sealed cracks, oil drips
        fine = n(.25, 30, s=1); mid = n(1.3, .35, s=2); a = .30 + .17 * (fine - .5) + .09 * (mid - .5); st = np.random.default_rng(5).random((h, w)); a = np.where(st > .995, .45 + .2 * fine, a); cr = np.clip(1 - np.abs(n(1.7, .34, 20, 3) - .5) / .0042, 0, 1) * np.clip((n(1.7, .34, 2, 4) - .50) * 8, 0, 1); oil = np.clip((n(1.4, .7, 4, 5) - .78) * 4, 0, 1); a = a * (1 - .55 * cr) * (1 - .16 * oil)
        return np.dstack([a, a * 1.005, a * 1.02]), .6 * fine + .3 * mid - .7 * cr, .94 - .25 * oil, met
    if k == "PADS":                                    # broom-finished concrete, joints every 3 m
        g = np.maximum(np.clip(1.8 - np.minimum(x % (w / 4), w / 4 - x % (w / 4)), 0, 1), np.clip(1.8 - np.minimum(y, h - y), 0, 1)); oil = np.clip((n(1.3, .5, 5, 5) - .72) * 3, 0, 1); a = (.66 + .12 * (mid - .5) + .13 * (fine - .5)) * (1 - .55 * g) * (1 - .20 * oil); return np.dstack([a, a * .985, a * .955]), .4 * fine + .3 * mid - .9 * g, .88 - .22 * oil, met
    if k == "CMU":                                     # painted block, running bond
        j, r1, r2, e = bond(h, w, 12, 32, .5, 3, 3, 21); drip = n(1.2, .3, 3, 5); a = (.93 + .03 * r1 + .07 * (fine - .5) - .10 * np.clip(drip - .55, 0, 1)) * (1 - .22 * j); return a[..., None] * np.array([1, .99, .97]), np.clip(e / 3.5, 0, 1) * .8 + .15 * fine, .78 * one, met
    if k == "STUCCO": return np.array([.94, .93, .91]) * (.90 + .12 * fine + .10 * (mid - .5))[..., None], fine, .90 * one, met
    if k == "SHINGLE":                                 # split shakes in eight courses, each butt throwing a shadow on the one below
        r = y * 8 // h; f = (y % (h / 8)) / (h / 8); g = np.random.default_rng(12); W_ = [np.r_[0, np.cumsum(g.uniform(26, 62, 60))] for _ in range(8)]; W_ = [q[q < w - 30] for q in W_]; tone, edge = np.zeros((h, w)), np.zeros((h, w))
        for q in range(8): i = np.searchsorted(W_[q], np.arange(w), "right") - 1; d = np.minimum(np.arange(w) - W_[q][i], np.r_[W_[q], w][i + 1] - np.arange(w)); k_ = r == q; tone[k_] = np.broadcast_to(g.random(len(W_[q]))[i], (h, w))[k_]; edge[k_] = np.broadcast_to(np.clip(1.6 - d, 0, 1), (h, w))[k_]
        gr = noise(h, w, hm * .5, wm * 12, .9, .5, seed=61); sh = np.clip(1 - f / .13, 0, 1); a = (.74 + .24 * tone + .20 * (gr - .5) + .05 * (fine - .5)) * (1 - .55 * edge) * (1 - .62 * sh); return np.dstack([a, a * .98, a * .95]), .25 + .65 * f - .5 * edge + .1 * gr, .84 * one, met
    if k == "PLANK":                                   # painted lap boards, 20 cm to the weather
        f = (y % (h / 12)) / (h / 12); gr = noise(h, w, hm * 10, wm * .8, 1.0, .4, seed=45); sh = np.clip(1 - f / .12, 0, 1); q = x % (w / 4); jn = np.clip(1.4 - np.minimum(np.abs(q - (w / 4) * ((y * 12 // h) * 5 % 12 / 12)), 9), 0, 1); a = (.93 + .09 * (gr - .5) + .05 * (mid - .5)) * (1 - .42 * sh) * (1 - .35 * jn); return np.dstack([a, a * .99, a * .97]), .2 + .7 * f - .4 * jn + .05 * gr, .70 * one, met
    if k == "PANEL":                                   # aluminium composite, hairline joint every 1.2 m
        p = x % (w / 12); g = np.clip(2.2 - np.minimum(p, w / 12 - p), 0, 1); a = .96 * (.97 + .04 * mid) * (1 - .55 * g) - .05 * np.clip(n(1.3, .2, 2, 6) - .6, 0, 1) * (1 - y / h); return np.dstack([a] * 3), .6 - .6 * g, .36 + .08 * mid, .10
    if k == "SOFFIT":                                  # white steel pans, 30 cm flutes, lit from the fixtures
        p = y % (h / 8); g = np.clip(2.0 - np.minimum(p, h / 8 - p), 0, 1); q = x % (w / 7); g2 = np.clip(1.6 - np.minimum(q, w / 7 - q), 0, 1); a = .90 * (.95 + .07 * mid + .03 * (fine - .5)) * (1 - .38 * g - .25 * g2); return np.dstack([a, a * 1.0, a * .985]), .6 - .5 * g, .48 * one, .05, (.34, .35, .37)
    if k == "CONC": a = .74 + .16 * (mid - .5) + .14 * (fine - .5) - .10 * np.clip(n(1.5, .4, 4, 7) - .55, 0, 1); return np.dstack([a, a * .985, a * .95]), .5 * fine + .4 * mid, .88 * one, met
    if k == "PAINT": a = .97 * (.94 + .07 * mid + .04 * (fine - .5)); return np.dstack([a] * 3), .5 + .15 * fine, .46 + .10 * mid, met
    if k == "METAL": a = .95 * (.90 + .12 * mid); return np.dstack([a] * 3), .5 * one, .34 + .16 * mid, .70
    if k == "STEEL": br = noise(h, w, hm * 20, wm * .5, .8, .5, seed=77); a = .84 * (.84 + .28 * br); return np.dstack([a, a, a * 1.01]), .3 * br, .28 + .15 * br, .85
    if k == "RUBBER": a = .90 * (.85 + .2 * fine); return np.dstack([a] * 3), fine, .68 * one, met
    if k == "FLOOR":                                   # 30 cm vinyl tile, cream with scattered grey
        t = np.random.default_rng(5).random((6, 64))[(y * 6 // h), (x * 64 // w)]; ex, ey = (x % (w / 64)), (y % (h / 6)); g = np.clip(1.6 - np.minimum(np.minimum(ex, w / 64 - ex), np.minimum(ey, h / 6 - ey)), 0, 1); a = ramp(t, (196, 192, 182), (214, 210, 200), (222, 218, 210), (150, 150, 150)) * (.94 + .10 * (fine - .5))[..., None] * (1 - .25 * g)[..., None]; return a, .5 - .3 * g, .26 + .1 * mid, met, (.36, .35, .32)
    if k == "DFLOOR":                                  # sealed concrete with saw cuts every 1.2 m
        g = np.maximum(np.clip(1.5 - np.minimum(x % (w / 16), w / 16 - x % (w / 16)), 0, 1), np.clip(1.5 - np.minimum(y, h - y), 0, 1)); a = (.66 + .22 * (mid - .5) + .08 * (fine - .5)) * (1 - .45 * g); return np.dstack([a, a * .96, a * .89]), .5 - .4 * g, .24 + .14 * mid, met, (.26, .24, .21)
    if k == "CEIL": ex, ey = x % (w / 42.667), y % (h / 2); g = np.minimum(np.minimum(ex, w / 42.667 - ex), np.minimum(ey, h / 2 - ey)) < 1.6; a = .88 * (.95 + .10 * (fine - .5)); a = np.where(g, .66, a); return np.dstack([a, a * .99, a * .96]), .5 + .3 * fine - .4 * g, .9 * one, met, (.46, .45, .42)
    if k == "INWALL": a = .88 * (.97 + .05 * (mid - .5)) * np.where(y > h * .84, .62, 1); return np.dstack([a, a * .98, a * .93]), .5 * one, .7 * one, met, (.42, .40, .36)
    if k == "ROOF":                                    # torch-down sheets with tar seams, as on the ARCO ortho
        q = x % (w / 32); wob = 1.6 * (n(1.2, .5, 6, 8) - .5) * 4; seam = np.clip(2.6 - np.abs(np.minimum(q, w / 32 - q) + wob * .5), 0, 1); d = np.clip(n(1.3, .2, 6, 3) - .5, 0, 1); a = .74 + .12 * (mid - .5) + .10 * (fine - .5) - .25 * d - .26 * seam; return np.dstack([a, a * 1.0, a * .99]), .3 * fine + .5 * seam, .86 * one, met
    if k == "DECK":                                    # ribbed galvanised deck with rust bleeding along the fasteners
        rib = .5 + .5 * np.sin(y / h * 2 * np.pi * 10); ru = np.clip((n(1.4, .15, 3, 4) - .72) * 5, 0, 1) * (.5 + .5 * n(.8, 2, 20, 9)); a = (.62 + .18 * rib + .10 * (mid - .5))[..., None] * np.array([.97, .99, 1.0]); return a * (1 - ru[..., None]) + np.array([.46, .25, .14]) * ru[..., None], rib, .48 + .3 * ru, .45 * (1 - ru)
    if k == "SEAM": p = x % (w / 32); d = np.minimum(p, w / 32 - p); rib = np.clip(1 - d / 5, 0, 1); a = .90 * (.90 + .12 * mid) * (1 - .28 * np.clip(1 - np.abs(d - 6) / 2, 0, 1)) + .05 * rib; return np.dstack([a] * 3), rib, .38 + .12 * mid, .55           # standing seams every 40 cm
    if k == "WOOD": gr = noise(h, w, hm * 12, wm * .8, 1.0, .4, seed=52); p = y % (h / 8); g = np.clip(1.8 - np.minimum(p, h / 8 - p), 0, 1); a = (.84 + .34 * (gr - .5) + .05 * (fine - .5)) * (1 - .4 * g); return np.dstack([a, a * .97, a * .92]), gr - .5 * g, .58 * one, met
    ch = n(.2, 14, 70, 3); return (ramp(ch * 1.3 - .15, (70, 56, 46), (122, 98, 80), (176, 152, 128))) * 1.25, ch, .95 * one, met


SHARED = {}


def textures(key):
    """All sheets for one site. Walls and trim are the same for both files and only computed once."""
    if not SHARED:
        ks = {"CMU": 2.4, "PAINT": .4, "METAL": .3, "STEEL": .4, "PANEL": 1.6, "STUCCO": 1.4, "DECK": 3.0, "FLOOR": .8, "DFLOOR": .8, "INWALL": .2, "SHINGLE": 4.0, "PLANK": 3.0}; SHARED["Walls"] = sheet(WALLS, ROWS, band_texture, ks)[:3]; SHARED["TrimInterior"] = sheet(TRIM, ROWS, band_texture, ks)
    return dict(SHARED, Signage=tex_signage(key))


def check_textures(key, tex):
    """Right size, finite, and no black sheet or black band."""
    for name, t in tex.items():
        for k, a in zip(("albedo", "normal", "orm", "emission"), t): assert a.shape == (N, N, 3) and np.isfinite(a).all() and a.max() > .70, (key, name, k, a.max()); print(f"  {key}_{name}_{k:<9} max {a.max():.2f} mean {a.mean():.2f}")
    for name, bands in (("Walls", WALLS), ("TrimInterior", TRIM)):
        for b in bands: m = tex[name][0][slice(*ROWS[b])]; assert m.mean() > .15 and m.std() > .005, (b, "flat or black band")
    for r, (x, y, w, h) in REGIONS[key].items(): m = tex["Signage"][0][y:y + h, x:x + w]; assert m.std() > .02 and abs(m - .5).max() > .05, (r, "undrawn signage region")


# ------------------------------------------------------------------------------------------------ checks
def bounds(pred=lambda o: True):
    lo, hi = [1e9] * 3, [-1e9] * 3
    for (o, m), b in BUCKETS.items():
        if not pred(o): continue
        for i in {i for f in b.f for i in f}:
            for k in range(3): lo[k] = min(lo[k], b.v[i][k]); hi[k] = max(hi[k], b.v[i][k])
    return lo, hi


def blocked_doors():
    """Markers that would stand in the 1.2 m either side of a door."""
    bad = []
    for n, p, R, k in MARK:
        if not n.startswith("SILL"): continue
        for m, q, Q, s in MARK:
            if m.split("_")[0] not in ("BOX", "PROP", "BOLLARD", "POLE", "CORRAL"): continue
            d = sub(q, p); e = [sum(abs(dot(Q[i], R[a])) * s[i] / 2 for i in range(3)) for a in range(3)]; y = d[1] + (s[1] / 2 if m.startswith(("BOLLARD", "POLE")) else 0)
            if abs(dot(d, R[0])) < k[0] / 2 - .12 + e[0] - .02 and abs(dot(d, R[2])) < 1.2 + e[2] and y - e[1] < 1.9 and y + e[1] > .25: bad.append((n, m, tuple(round(c, 2) for c in q)))
    return bad


def check_site(info):
    """Everything that can be proved without Blender. Returns the numbers for the report."""
    s = SITES[SITE]; tris, per, mats, kinds, everywhere, double = 0, {}, {}, {}, {}, 0
    for (o, m), b in BUCKETS.items():
        assert len(b.v) == len(b.uv) == len(b.c) and len(b.f) == len(b.s), (o, m); assert all(math.isfinite(k) for v in b.v for k in v) and all(math.isfinite(k) for v in b.uv for k in v), (o, m, "not finite")
        assert all(-1e-6 <= v[1] <= 1 + 1e-6 for v in b.uv), (o, m, "v leaves the sheet"); t = 0
        for f in b.f:
            P = [b.v[i] for i in f]; n = normal(P); assert len(set(f)) == len(f) and norm(n) > 1e-6, (o, m, "degenerate face", P); t += len(f) - 2
            key = (frozenset(tuple(round(c, 3) for c in p) for p in P), tuple(round(c, 1) + 0.0 for c in unit(n)))
            if key in everywhere: double += 1; print("  coincident faces", o, m, everywhere[key], [round(c, 2) for c in P[0]])
            everywhere[key] = (o, m)
        tris += t; per[o] = per.get(o, 0) + t; mats[m] = mats.get(m, 0) + t
    assert not double, ("coincident faces", double)
    for b in s["ids"]:                                 # the outline on file is still the one this was modelled on
        r = FOOT[b]["ring"]; got = (min(p[0] for p in r), max(p[0] for p in r), min(p[1] for p in r), max(p[1] for p in r)); assert all(abs(p - q) < .12 for p, q in zip(got, s["survey"][b])), ("outline moved", b, got)
    for (o, m), b in BUCKETS.items():                  # nothing strays onto the street or a neighbour
        for v in b.v: assert any(x0 <= v[0] <= x1 and z0 <= v[2] <= z1 for x0, x1, z0, z1 in s["allow"]), ("left the lot", o, tuple(round(k, 2) for k in v))
    lo, hi = bounds(); skirts = []
    for name, poly, base in info["skirts"]:            # foundations: real wall vertices at least 1.20 m under the lowest ground along each building
        x0, x1, z0, z1 = [f(p[k] for p in poly) for k in (0, 1) for f in (min, max)]; y = min(v[1] for b in BUCKETS.values() for v in b.v if x0 - .1 <= v[0] <= x1 + .1 and z0 - .1 <= v[2] <= z1 + .1); g = lowest(poly)
        if base is None: g = min(dem(x0 + (x1 - x0) * i / 8, z0 + (z1 - z0) * j / 8) for i in range(9) for j in range(9))
        assert g - y >= 1.20, ("foundation too shallow", name, g, y); skirts.append(f"{name} {g - y:.2f}")
    for n, p, R, k in MARK:
        q = n.split("_")[0]; kinds[q] = kinds.get(q, 0) + 1; assert abs(dot(cross(R[0], R[1]), R[2]) - 1) < 1e-3 and min(k) > 0, (n, "marker basis", R, k); assert any(x0 - .2 <= p[0] <= x1 + .2 and z0 - .2 <= p[2] <= z1 + .2 for x0, x1, z0, z1 in s["allow"]), (n, "marker off the lot", p)
    assert len({m[0] for m in MARK}) == len(MARK); need = {"BOX": 20, "FLOOR": 6, "SILL": 1, "RAMP": 1, "BOLLARD": 4, "POLE": 4, "PROP": 20}; assert all(kinds.get(k, 0) >= v for k, v in need.items()), kinds; bad = blocked_doors(); assert not bad, ("door blocked", bad)
    fm = lambda v: "(" + ", ".join(f"{k:.2f}" for k in v) + ")"; print(f"[{SITE}] {s['glb']}\n  triangles {tris}   {per}\n  by material {mats}   degenerate or duplicate faces 0 (refused while building: {DROPPED})\n  bounds {fm(lo)} .. {fm(hi)}")
    for x0, x1, z0, z1 in s["allow"]: V = [v for b in BUCKETS.values() for v in b.v if x0 <= v[0] <= x1 and z0 <= v[2] <= z1]; print("    lot", fm([min(v[k] for v in V) for k in range(3)]), "..", fm([max(v[k] for v in V) for k in range(3)]))
    print(f"  buried below lowest ground: {', '.join(skirts)}\n  {s['markers']}: {len(MARK)}  {kinds}"); assert MIN_TRIS <= tris <= MAX_TRIS or "--loose" in ARGS, ("triangle budget", SITE, tris); return tris, lo, hi


# ------------------------------------------------------------------------------------------------ Blender: materials, objects, export
def load_img(tmp, name, a, data):
    """Write the PNG to disk, load it, reload it from disk, then pack: generated buffers can embed black in 5.3."""
    p = tmp / f"{name}.png"; write_png(p, a); im = bpy.data.images.load(str(p)); im.name = name; im.colorspace_settings.name = "Non-Color" if data else "sRGB"; im.reload(); im.pack(); return im


def make_materials(tmp, tex):
    mats = {}; pre = SITES[SITE]["pre"]
    for name in MATS:
        m = bpy.data.materials.new(f"{pre}_{name}"); m.use_nodes = True; nt = m.node_tree; bs = nt.nodes["Principled BSDF"]; L = nt.links.new; mats[name] = m
        if name == "GlassClear":
            bs.inputs["Base Color"].default_value = (.045, .060, .066, 1); bs.inputs["Alpha"].default_value = .28; bs.inputs["Roughness"].default_value = .05
            if hasattr(m, "surface_render_method"): m.surface_render_method = "BLENDED"
            continue
        t = tex[name]

        def node(k, a, data): q = nt.nodes.new("ShaderNodeTexImage"); q.image = load_img(tmp, f"{pre}_{name}_{k}", a, data); return q.outputs["Color"]
        vc = nt.nodes.new("ShaderNodeVertexColor"); vc.layer_name = "Color"; mx = nt.nodes.new("ShaderNodeMix"); mx.data_type = "RGBA"; mx.blend_type = "MULTIPLY"; mx.inputs[0].default_value = 1.0
        L(node("albedo", t[0], False), mx.inputs[6]); L(vc.outputs["Color"], mx.inputs[7]); L(mx.outputs[2], bs.inputs["Base Color"])
        nm = nt.nodes.new("ShaderNodeNormalMap"); L(node("normal", t[1], True), nm.inputs["Color"]); L(nm.outputs["Normal"], bs.inputs["Normal"])
        sp = nt.nodes.new("ShaderNodeSeparateColor"); L(node("orm", t[2], True), sp.inputs[0]); L(sp.outputs[1], bs.inputs["Roughness"]); L(sp.outputs[2], bs.inputs["Metallic"])
        gt = bpy.data.node_groups.get("glTF Material Output") or bpy.data.node_groups.new("glTF Material Output", "ShaderNodeTree")       # occlusion travels through the exporter's own group
        if not any(i.name == "Occlusion" for i in gt.interface.items_tree): gt.interface.new_socket("Occlusion", in_out="INPUT", socket_type="NodeSocketFloat")
        gn = nt.nodes.new("ShaderNodeGroup"); gn.node_tree = gt; L(sp.outputs[0], gn.inputs["Occlusion"])
        if len(t) > 3: L(node("emission", t[3], False), bs.inputs["Emission Color"]); bs.inputs["Emission Strength"].default_value = 1.7 if name == "Signage" else .35
    return mats


def to_objects(mats):
    sc_ = bpy.context.scene.collection; TO_B = Matrix(((1, 0, 0), (0, 0, -1), (0, 1, 0)))
    for name in sorted({k[0] for k in BUCKETS}):
        keys = [k for k in BUCKETS if k[0] == name]; v, f, uv, c, s, mi = [], [], [], [], [], []
        for n, k in enumerate(keys): b = BUCKETS[k]; o = len(v); v += b.v; f += [tuple(i + o for i in q) for q in b.f]; uv += b.uv; c += b.c; s += b.s; mi += [n] * len(b.f)
        used = sorted({i for q in f for i in q}); new = {i: j for j, i in enumerate(used)}; v, uv, c = [v[i] for i in used], [uv[i] for i in used], [c[i] for i in used]; f = [tuple(new[i] for i in q) for q in f]
        assert len({frozenset(q) for q in f}) == len(f) and all(len(set(q)) == len(q) for q in f), name
        me = bpy.data.meshes.new(name); me.from_pydata([(p[0], -p[2], p[1]) for p in v], [], f)
        for k in keys: me.materials.append(mats[k[1]])
        me.polygons.foreach_set("material_index", mi); me.polygons.foreach_set("use_smooth", s); li = np.empty(len(me.loops), np.int32); me.loops.foreach_get("vertex_index", li)
        me.uv_layers.new(name="UVMap").data.foreach_set("uv", np.array(uv, np.float32)[li].ravel()); ca = me.color_attributes.new("Color", "FLOAT_COLOR", "POINT"); ca.data.foreach_set("color", np.array(c, np.float32).ravel()); me.color_attributes.active_color = ca
        me.update(); sc_.objects.link(bpy.data.objects.new(name, me))
    root = bpy.data.objects.new(SITES[SITE]["markers"], None); sc_.objects.link(root)
    for n, p, R, k in MARK:
        e = bpy.data.objects.new(n, None); sc_.objects.link(e); e.parent = root; r = TO_B @ Matrix(R).transposed() @ TO_B.transposed(); e.matrix_world = Matrix.Translation(TO_B @ Vector(p)) @ r.to_4x4() @ Matrix.Diagonal((k[0], k[2], k[1], 1))


def patch_glb(path):
    """Set outright the material flags the exporter guesses at."""
    b = path.read_bytes(); n = struct.unpack_from("<I", b, 12)[0]; j = json.loads(b[20:20 + n]); rest = b[20 + n:]
    for m in j["materials"]: g = m["name"].endswith("GlassClear"); m.pop("alphaCutoff", None); m["alphaMode"] = "BLEND" if g else "OPAQUE"; m["doubleSided"] = g
    s = json.dumps(j, separators=(",", ":")).encode(); s += b" " * (-len(s) % 4); path.write_bytes(struct.pack("<4sII", b"glTF", 2, 20 + len(s) + len(rest)) + struct.pack("<I4s", len(s), b"JSON") + s + rest)


def verify_glb(path, want):
    """Read the exported file back: nodes, markers, triangles, bounds, materials, and every PNG decoded and checked for black."""
    tris0, lo0, hi0 = want; data = path.read_bytes(); n = struct.unpack_from("<I", data, 12)[0]; g = json.loads(data[20:20 + n]); blob = data[28 + n:]; tris, lo, hi = 0, [1e9] * 3, [-1e9] * 3; names = {q["name"]: q for q in g["nodes"]}; s = SITES[SITE]
    for q in {k[0] for k in BUCKETS} | {s["markers"]}: assert q in names, f"missing node {q}"
    kids = sorted(g["nodes"][i]["name"] for i in names[s["markers"]]["children"]); assert kids == sorted(m[0] for m in MARK), "marker set changed on export"
    for m in g["meshes"]:
        for p in m["primitives"]:
            a = g["accessors"][p["attributes"]["POSITION"]]; tris += g["accessors"][p["indices"]]["count"] // 3; lo, hi = [min(x, y) for x, y in zip(lo, a["min"])], [max(x, y) for x, y in zip(hi, a["max"])]
            assert "COLOR_0" in p["attributes"] or g["materials"][p["material"]]["name"].endswith("GlassClear"), m["name"]
    assert tris == tris0, (tris, tris0); assert all(abs(a - b) < .01 for a, b in zip(lo + hi, lo0 + hi0)), (lo, hi, lo0, hi0); gl = next(m for m in g["materials"] if m["name"].endswith("GlassClear")); assert gl["alphaMode"] == "BLEND" and abs(gl["pbrMetallicRoughness"]["baseColorFactor"][3] - .28) < .01; assert len(g["images"]) == 11, len(g["images"])
    tmp = Path(tempfile.mkdtemp(prefix="geb_verify_"))
    try:
        for i, im in enumerate(g["images"]):
            bv = g["bufferViews"][im["bufferView"]]; o = bv.get("byteOffset", 0); raw = blob[o:o + bv["byteLength"]]; assert raw[:8] == b"\x89PNG\r\n\x1a\n", im.get("name"); p = tmp / f"{i}.png"; p.write_bytes(raw); q = bpy.data.images.load(str(p)); q.colorspace_settings.name = "Non-Color"; a = np.empty(len(q.pixels), np.float32); q.pixels.foreach_get(a); a = a.reshape(-1, q.channels)[:, :3]
            print(f"  PNG {im.get('name', i):<30} {q.size[0]}x{q.size[1]}  max {a.max() * 255:.0f}  mean {a.mean() * 255:.0f}  {len(raw) / 1e6:.2f} MB"); assert tuple(q.size) == (N, N) and a.max() > .28, f"{im.get('name')} is black or the wrong size"; bpy.data.images.remove(q)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    print(f"RESULT {path.name}: {tris} tris, {len(g['materials'])} materials, {len(g['images'])} PNGs, {len(kids)} markers, {len(data) / 1e6:.1f} MB, bounds {[round(k, 2) for k in lo]} .. {[round(k, 2) for k in hi]}")


# ------------------------------------------------------------------------------------------------ inspection renders
# (site, camera, target, lens, daylight); heights are metres above the DEM under the camera / target
VIEWS = [("glisan_gas", (1464.0, 2.6, -1757.5), (1436.0, 2.4, -1735.0), 20, 1.0), ("glisan_gas", (1572.5, 2.6, -1767.0), (1599.0, 2.6, -1789.0), 20, 1.0), ("east_burnside", (1086.5, 2.2, -1361.0), (1094.5, 1.9, -1374.0), 22, 1.0), ("east_burnside", (1197.0, 3.0, -1352.0), (1224.0, 3.4, -1328.0), 20, 1.0),
         ("glisan_gas", (1452.0, 1.8, -1745.0), (1434.0, 2.0, -1727.0), 20, .10), ("glisan_gas", (1588.0, 1.8, -1776.5), (1602.0, 2.0, -1793.0), 20, .10), ("east_burnside", (1091.0, 1.7, -1368.9), (1097.5, 1.7, -1376.0), 20, .10), ("east_burnside", (1212.0, 1.8, -1338.0), (1226.0, 3.2, -1326.0), 18, .10)]


def render_sheet(prefix):
    """Re-import the exported files into an empty scene and render what the game will get: PREFIX_0.png ... and PREFIX_sheet.png."""
    bpy.ops.wm.read_factory_settings(use_empty=True); prefix.parent.mkdir(parents=True, exist_ok=True); sc_ = bpy.context.scene; B = lambda p: Vector((p[0], -p[2], p[1])); keys = [k for k in SITES if (OUT_DIR / SITES[k]["glb"]).exists()]
    for k in keys: bpy.ops.import_scene.gltf(filepath=str(OUT_DIR / SITES[k]["glb"]))
    m = bpy.data.materials.new("Street"); m.use_nodes = True; bs = m.node_tree.nodes["Principled BSDF"]; bs.inputs["Base Color"].default_value = (.12, .12, .125, 1); bs.inputs["Roughness"].default_value = .9
    for x0, x1, z0, z1 in [a for k in keys for a in SITES[k]["allow"]]:                               # DEM ground sheet under each lot
        x0, x1, z0, z1 = x0 - 22, x1 + 22, z0 - 22, z1 + 22; n = 16; V = [(x0 + (x1 - x0) * i / n, z0 + (z1 - z0) * j / n) for j in range(n + 1) for i in range(n + 1)]
        me = bpy.data.meshes.new("Street"); me.from_pydata([B((x, dem(x, z), z)) for x, z in V], [], [(j * (n + 1) + i, (j + 1) * (n + 1) + i, (j + 1) * (n + 1) + i + 1, j * (n + 1) + i + 1) for j in range(n) for i in range(n)]); me.materials.append(m); sc_.collection.objects.link(bpy.data.objects.new("Street", me))
    w = bpy.data.worlds.new("Sky"); w.use_nodes = True; bg = w.node_tree.nodes["Background"]; bg.inputs[0].default_value = (.42, .55, .78, 1); sc_.world = w; sun = bpy.data.lights.new("Sun", "SUN"); sun.color = (1, .94, .84); sun.angle = math.radians(2); so = bpy.data.objects.new("Sun", sun); sc_.collection.objects.link(so)
    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam")); sc_.collection.objects.link(cam); sc_.camera = cam; r = sc_.render; r.engine = "CYCLES"; sc_.cycles.samples = 64; sc_.cycles.use_denoising = True; sc_.cycles.transparent_max_bounces = 12; r.resolution_x, r.resolution_y, r.resolution_percentage = 1024, 768, 100; r.image_settings.file_format = "PNG"; sc_.view_settings.view_transform = "AgX"; tiles = []
    for i, (k, a, b, lens, day) in enumerate(VIEWS):
        if k not in keys: tiles.append(np.zeros((768, 1024, 3))); continue
        at, to = [(p[0], dem(p[0], p[2]) + p[1], p[2]) for p in (a, b)]; cam.location = B(at); cam.rotation_euler = (B(to) - B(at)).to_track_quat("-Z", "Y").to_euler(); cam.data.lens = lens
        d = unit((to[0] - at[0], 0, to[2] - at[2])); so.rotation_euler = B((d[0] * .55 + d[2] * .45, -.80, d[2] * .55 - d[0] * .45)).to_track_quat("-Z", "Y").to_euler()                    # studio sun over the camera's shoulder
        sun.energy = 3.4 if day > .5 else 0.0; bg.inputs[1].default_value = .9 * day; p = prefix.parent / f"{prefix.name}_{i}.png"; r.filepath = str(p); bpy.ops.render.render(write_still=True)
        im = bpy.data.images.load(str(p)); px = np.empty(len(im.pixels), np.float32); im.pixels.foreach_get(px); tiles.append(px.reshape(im.size[1], im.size[0], im.channels)[::-1, :, :3].copy()); bpy.data.images.remove(im)
    p = prefix.parent / f"{prefix.name}_sheet.png"; write_png(p, np.vstack([np.hstack(tiles[i:i + 2]) for i in range(0, len(tiles), 2)])); print(f"inspection sheet: {p}")


BUILD = {"glisan_gas": glisan_gas, "east_burnside": east_burnside}


def main():
    keys = [arg("--only")] if "--only" in ARGS else list(SITES)
    if not set(keys) <= set(SITES): sys.exit(f"--only takes one of {', '.join(SITES)}")
    if "--dry-run" in ARGS:
        if "--textures" in ARGS and np is None: sys.exit("--textures needs a Python with NumPy")
        for k in keys:
            begin(k); check_site(BUILD[k]())
            if "--textures" in ARGS: check_textures(k, textures(k))
        print("DRY RUN OK"); return
    if bpy is None or np is None: sys.exit("run this inside Blender, or pass --dry-run")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for k in keys:
        bpy.ops.wm.read_factory_settings(use_empty=True); begin(k); want = check_site(BUILD[k]()); tmp = Path(tempfile.mkdtemp(prefix="geb_")); out = OUT_DIR / SITES[k]["glb"]
        try:
            to_objects(make_materials(tmp, textures(k))); bpy.context.view_layer.update()
            bpy.ops.export_scene.gltf(filepath=str(out), export_format="GLB", export_yup=True, export_apply=False, export_image_format="AUTO", export_tangents=True, export_vertex_color="ACTIVE", export_all_vertex_colors=False, export_animations=False, export_cameras=False, export_lights=False)
            patch_glb(out); verify_glb(out, want)
        finally: shutil.rmtree(tmp, ignore_errors=True)
    if "--render" in ARGS: render_sheet(Path(arg("--render")))


if __name__ == "__main__":
    main()
