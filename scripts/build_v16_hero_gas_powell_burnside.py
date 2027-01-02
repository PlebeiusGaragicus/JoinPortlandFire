#!/usr/bin/env python3
"""
V16  THREE MORE FMA 09 GAS STATIONS  (Astro Powell, Chevron Powell, 76 / Rocket Burnside)
------------------------------------------------------------------------------------------
Blender --background --python-exit-code 1 --python scripts/build_v16_hero_gas_powell_burnside.py [-- --render /tmp/v16_gas_pb]
python3 scripts/build_v16_hero_gas_powell_burnside.py --dry-run      geometry, bounds, curb, lane and marker checks; plain Python, no NumPy, writes nothing
<python with numpy> ... --dry-run --textures                         also draws every 2048 px sheet and checks it
Options: --only astro|chevron|burnside76   --out-dir DIR   --render PREFIX (four Cycles views per station, PREFIX_<station>.png)

  astro       3911 SE Powell Blvd   1S1E12AD-8200-B2 + B1    v16_hero_gas_astro_powell.glb     GasAstroPowell_Markers
  chevron     5727 SE Powell Blvd   1S2E07AD-19400-B1 + B2   v16_hero_gas_chevron_powell.glb   GasChevronPowell_Markers
  burnside76  2020 E Burnside St    1N1E35DD-1500-B2 + B1    v16_hero_gas_76_burnside.glb      Gas76Burnside_Markers

Sources (looked at, not invented)
  data/buildings.geojson            footprints, read at build time through geo_utils.LocalProjection's constants; lidar heights set the roofs
  godot_sim/data/sim_runtime.json   the DEM every slab is draped on
  PortlandMaps Taxlots, PBOT Assets lots, curb lines and sidewalks; the lots and CURBS below are copied from them
  PortlandMaps orthos 2024          Summer and Winter: canopy girders, tank pads, stall lines, planters, vacuums, bay piers, sign positions
  Astro     KartaView sequence 971873 (2017-11-18): white canopy with red panels cut on the slant, wide white columns, red glazed kiosk between
            two islands, two-legged price pylon with the amber Astro plate over maroon and green price rows, propane tank on the corner
  Chevron   MapQuest listing photo (undated, 2000s): pale canopy, hallmark box at the west end of the Powell side, low-roofed kiosk between the pumps,
            small white building with a blue band behind (the survey's B2)
  76        MapQuest listing photo and KartaView 366541 / 971441 (2017): silver canopy with an orange-red top edge and domed 76 buttons, four islands,
            grey panel store with two red stripes over the glass, silver corner pylon with the 76 disc over cash and credit columns

Where the brief and the evidence disagree
  * Astro flew 76 discs in 2017. Listings now say Astro and the brief asks for red, white and blue, so the discs carry an Astro emblem.
  * The Chevron lot has no large store, and no source names an ExtraMile there. The brief's ExtraMile goes on the surveyed 6 x 4 m building.
  * The Burnside store was signed myGOODS in 2017. A directory lists Rocket at this address, as briefed.
Not photographed, modelled from context: interiors, rear walls, wash-bay equipment, the Chevron pylon, lane widths beside the kiosks, all prices.

Each site is authored in metres about its own origin (x east, y up, z south) and moved to Godot world metres by finish(); mounts at Vector3.ZERO.
Markers: BOX_ walls, FLOOR_ slabs, SILL_ doors, BOLLARD_ / POLE_ cylinders, PROP_ furniture (scale = size).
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
    return ARGS[ARGS.index(flag) + 1] if flag in ARGS else default

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = Path(arg("--out-dir", ROOT / "godot_sim" / "assets_v4"))
N = 2048                                               # every texture is N x N
MIN_TRIS, MAX_TRIS = 10500, 13500
LOT = 0.10                                             # forecourt lift over the DEM
BURY = 1.25                                            # skirts and foundations end this far under the lowest ground on the lot
# origin: (lon, lat) of the site frame. lot: taxlot outline; pieces: the same area as convex polygons; tiles: floor colliders (x0, x1, z0, z1).
# curbs: PBOT curb lines as (point, direction pointing into the lot). lanes: strips that must stay free of colliders up to 3.5 m.
SITES = {
    "astro": {"glb": "v16_hero_gas_astro_powell.glb", "pre": "ASTRO", "markers": "GasAstroPowell_Markers", "ids": ("1S1E12AD-8200-B2", "1S1E12AD-8200-B1"), "at": (0.0, 1437.69),
              "lot": [(-11.9, -27.1), (25.15, -27.0), (25.1, -.4), (31.2, -.4), (31.1, 20.2), (-7.1, 24.4), (-12.2, 19.8)],
              "pieces": [[(-11.9, -27.1), (25.15, -27.0), (25.1, -.4), (-12.05, -.4)], [(-12.05, -.4), (31.2, -.4), (31.1, 20.2), (-7.1, 24.4), (-12.2, 19.8)]],
              "tiles": [(-11.9, 6.6, -27, -12), (6.6, 25.1, -27, -12), (-11.9, 6.6, -12, 3), (6.6, 25.1, -12, 3), (25.1, 31.1, -.4, 9), (-12, 3, 3, 12), (3, 17, 3, 12), (17, 31, 9, 20.2), (17, 25.1, 3, 9), (-12, 3, 12, 20), (3, 17, 12, 21.6), (-7, 3, 20, 23.2)],
              "curbs": [((-14.5, 0), (1, 0)), ((-7.9, 27.6), (-.1076, -.9942))], "lanes": [(-1.15, 1.4, 3.2, 19.8), (5.75, 8.1, 3.2, 19.8), (9.6, 15.0, 2.0, 20.5), (-9.0, -4.0, -24, 9)]},
    "chevron": {"glb": "v16_hero_gas_chevron_powell.glb", "pre": "CHEV", "markers": "GasChevronPowell_Markers", "ids": ("1S2E07AD-19400-B1", "1S2E07AD-19400-B2"), "at": (1479.52, 1433.70),
                "lot": [(-15.0, -15.55), (15.45, -15.5), (15.4, 15.0), (-15.0, 15.0)], "pieces": [[(-15.0, -15.55), (15.45, -15.5), (15.4, 15.0), (-15.0, 15.0)]],
                "tiles": [(-15, 0, -15.5, 0), (0, 15.4, -15.5, 0), (-15, 0, 0, 15), (0, 15.4, 0, 15)],
                "curbs": [((0, 19.5), (0, -1)), ((20.2, 0), (-1, 0))], "lanes": [(-4.3, -1.85, -2, 13), (.4, 2.85, -2, 13), (5.0, 9.5, -12, 11.5), (-11.2, -6.4, -4, 14)]},
    "burnside76": {"glb": "v16_hero_gas_76_burnside.glb", "pre": "B76", "markers": "Gas76Burnside_Markers", "ids": ("1N1E35DD-1500-B2", "1N1E35DD-1500-B1"), "at": (-1778.02, -1322.88),
                   "lot": [(-23.0, -26.0), (22.7, -26.0), (22.5, 32.1), (-23.1, 32.0)], "pieces": [[(-23.0, -26.0), (22.7, -26.0), (22.5, 32.1), (-23.1, 32.0)]],
                   "tiles": [(-23, -7.5, -26, -12), (-7.5, 7.5, -26, -12), (7.5, 22.6, -26, -12), (-23, -7.5, -12, 2), (-7.5, 7.5, -12, 2), (7.5, 22.6, -12, 2), (-23, -10, 2, 17), (-10, 6, 2, 10), (6, 22.6, 2, 17), (-23, -10, 17, 32), (-10, 6, 24, 32), (6, 22.6, 17, 32)],
                   "curbs": [((-26.8, 0), (1, 0)), ((0, -29.7), (0, 1))], "lanes": [(-10.5, -4.8, -12, 0), (-3.2, 2.5, -12, 0), (4.1, 9.9, -12, 0), (-18.2, -12.1, -12, 20), (-9, 9, -14.2, -11.6), (-9, 15, -1.6, 3.0)]},
}

# ------------------------------------------------------------------------------------------------ survey data
LON0, LAT0 = -122.62234398286, 45.510639853548         # Station 9, the repo's projection origin
_r = math.radians(LAT0)                                # geo_utils.LocalProjection: metres per degree on the ellipsoid
KX, KY = 111412.84 * math.cos(_r) - 93.5 * math.cos(3 * _r), 111132.92 - 559.82 * math.cos(2 * _r) + 1.175 * math.cos(4 * _r)
_rt = json.loads((ROOT / "godot_sim/data/sim_runtime.json").read_text())["dem"]
_H, _NX, _NY = _rt["heights"], _rt["nx"], _rt["ny"]
if isinstance(_H[0], list): _H = [v for r in _H for v in r]
_DX, _DZ = (_rt["xmax"] - _rt["xmin"]) / (_NX - 1), (_rt["ymax"] - _rt["ymin"]) / (_NY - 1)
OX = OZ = 0.0                                          # world position of the current site frame


def dem(x, z):
    """Same bilinear sample as WorldData._sample_dem(), at a point of the site frame."""
    fx, fy = (x + OX - _rt["xmin"]) / _DX, (-z - OZ - _rt["ymin"]) / _DZ
    i, j = max(0, min(_NX - 2, int(fx))), max(0, min(_NY - 2, int(fy))); a, b = fx - i, fy - j; h = lambda p, q: _H[q * _NX + p]
    return (h(i, j) * (1 - a) + h(i + 1, j) * a) * (1 - b) + (h(i, j + 1) * (1 - a) + h(i + 1, j + 1) * a) * b


def ly(x, z):
    return dem(x, z) + LOT


def load_footprints():
    """World-space outlines of every building; the six we rebuild and all their neighbours."""
    out = {}
    for f in json.loads((ROOT / "data/buildings.geojson").read_text())["features"]:
        p, g = f["properties"], f["geometry"]; c = g["coordinates"][0] if g["type"] == "Polygon" else g["coordinates"][0][0]
        if p.get("BLDG_ID"): out[p["BLDG_ID"]] = {"ring": [((q[0] - LON0) * KX, -(q[1] - LAT0) * KY) for q in c[:-1]], "max": (p["MAX_HEIGHT"] or 0) * .3048, "avg": (p["AVG_HEIGHT"] or 0) * .3048}
    assert all(b in out for s in SITES.values() for b in s["ids"]); return out


FOOT = load_footprints()


def footprint(i):
    """Outline i of the current site in its own frame (the county rings run NE, NW, SW, SE), with lidar max and mean height."""
    f = FOOT[SITES[SITE]["ids"][i]]; return [(x - OX, z - OZ) for x, z in f["ring"]], f["max"], f["avg"]


# ------------------------------------------------------------------------------------------------ colours and vectors
def srgb(r, g, b):
    f = lambda c: (c / 255.0) / 12.92 if c <= 10.31 else ((c / 255.0 + 0.055) / 1.055) ** 2.4
    return (f(r), f(g), f(b), 1.0)


WHITE, OFFW, CREAM = (1.0, 1.0, 1.0, 1.0), srgb(240, 240, 237), srgb(226, 220, 200)
BLACK, CHAR, DARK, STEELG = srgb(28, 29, 32), srgb(64, 66, 72), srgb(46, 48, 54), srgb(150, 154, 160)
ALU, CHROME, GALV = srgb(196, 199, 203), srgb(232, 234, 238), srgb(170, 174, 178)
SAFETY, YLINE, SILVER, GREYP = srgb(246, 198, 32), srgb(236, 186, 60), srgb(206, 210, 214), srgb(176, 180, 184)
A_RED, A_BLUE, A_NAVY, A_AMB = srgb(204, 24, 44), srgb(20, 70, 170), srgb(26, 38, 104), srgb(250, 186, 30)
C_BLUE, C_NAVY, C_RED = srgb(0, 100, 178), srgb(12, 52, 110), srgb(214, 30, 52)
O_76, O_NAVY = srgb(238, 76, 34), srgb(20, 44, 110)
S_RED, S_GREY = srgb(206, 30, 34), srgb(112, 116, 122)
GREEN, GREEN2, BARKC, LAWN = srgb(96, 158, 82), srgb(136, 182, 96), WHITE, srgb(132, 178, 92)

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
# Trim sheet: bands run the full width and repeat along u. name: (pixel rows, metres tall, metres wide, repeats upwards)
BANDS = {"ASHLAR": (320, 1.6, 10.24, True), "STUCCO": (128, 1.0, 16.0, True), "CMU": (192, 1.2, 12.8, True), "PANEL": (128, .9, 14.4, False),
         "SOFFIT": (192, 2.4, 25.6, True), "CONC": (128, 1.0, 16.0, True), "PAINT": (64, .5, 16.0, False), "METAL": (64, .5, 16.0, False),
         "STEEL": (64, .5, 16.0, False), "RUBBER": (32, .1, 6.4, False), "FLOOR": (192, 1.8, 19.2, True), "CEIL": (96, 1.2, 25.6, True),
         "INWALL": (64, .5, 16.0, False), "ROOF": (192, 3.0, 32.0, True), "DECK": (128, 1.5, 24.0, True), "BARK": (64, .5, 16.0, True)}
GBANDS = {"ASPH": (1024, 6.0, 12.0, True), "PADS": (1024, 6.0, 12.0, True)}


def _rows(bands):
    y, out = 0, {}
    for k, b in bands.items():
        out[k] = (y, y + b[0]); y += b[0]
    assert y == N, y
    return out


ROWS, GROWS = _rows(BANDS), _rows(GBANDS)
# Signage sheet: pixel rectangles (x, y, w, h), y down. The lower part is shared, the upper 832 rows belong to each brand.
COMMON = {"PUMP": (0, 832, 400, 640), "SKIRT": (0, 1472, 400, 128), "COOLER": (400, 832, 1024, 512), "SHELF": (400, 1344, 1024, 256),
          "CIGS": (1424, 832, 624, 320), "DELI": (1424, 1152, 624, 128), "ICE": (1424, 1280, 300, 320), "PROPANE": (1724, 1280, 324, 320),
          "POST0": (0, 1600, 256, 320), "POST1": (256, 1600, 256, 320), "POST2": (512, 1600, 256, 320), "POST3": (768, 1600, 256, 320),
          "OPEN": (1024, 1600, 384, 160), "CLEAR": (1024, 1760, 384, 96), "NUM": (1024, 1856, 384, 96), "NOSMOKE": (1408, 1600, 256, 192),
          "ADA": (1664, 1600, 192, 192), "HOURS": (1856, 1600, 192, 192), "ATM": (1408, 1792, 160, 224), "GRILLE": (1568, 1792, 192, 192), "AIR": (1760, 1792, 288, 224)}
PRICE = {"PRICE": (1024, 0, 360, 812), "HEADER": (512, 0, 512, 160), "STORE": (0, 512, 1024, 160), "FOODS": (0, 672, 1024, 160)}
BRAND = {"astro": dict(PRICE, BADGE=(0, 0, 400, 400), WORD=(512, 160, 512, 200), WASH=(1384, 480, 664, 112), BAYS=(1384, 600, 664, 166), MENU=(1384, 0, 260, 470), RULES=(1654, 0, 200, 300), VAC=(1864, 0, 184, 400), TAXES=(512, 370, 512, 130)),
         "chevron": dict(PRICE, PLATE=(0, 0, 400, 400), WORD=(512, 160, 512, 160), TECHRON=(512, 330, 512, 170), WATER=(1384, 0, 300, 400)),
         "burnside76": dict(PRICE, BALL=(0, 0, 500, 500), WORD=(512, 160, 512, 200), VALET=(1384, 0, 300, 400))}
SWATCH = {n: i for i, n in enumerate(["white", "led", "warm", "red", "blue", "navy", "orange", "yellow", "green", "ice", "amber", "black", "cred", "cblue", "silver", "offwhite"])}
MATS = ("TrimInterior", "Signage", "Ground", "GlassClear")

# ------------------------------------------------------------------------------------------------ mesh buckets
SITE, OBJ, REG, BUCKETS, MARK, DROPPED, RNG, BASE = None, "", {}, {}, [], 0, random.Random(9), 0.0


def begin(key):
    global SITE, REG, DROPPED, RNG, OX, OZ, BASE
    SITE = key; s = SITES[key]; OX, OZ = s["at"]; REG = dict(COMMON, **BRAND[key]); BUCKETS.clear(); MARK.clear(); DROPPED = 0; RNG = random.Random(sum(map(ord, key)) * 31)
    X, Z = [p[0] for p in s["lot"]], [p[1] for p in s["lot"]]; BASE = min(dem(min(X) + (max(X) - min(X)) * i / 24, min(Z) + (max(Z) - min(Z)) * j / 24) for i in range(25) for j in range(25)) - BURY


def finish():
    """Site frame to Godot world metres."""
    for b in BUCKETS.values(): b.v = [(x + OX, y, z + OZ) for x, y, z in b.v]
    MARK[:] = [(n, (p[0] + OX, p[1], p[2] + OZ), R, k) for n, p, R, k in MARK]


def part(name):
    global OBJ
    OBJ = f"{SITES[SITE]['pre']}_{name}"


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
    px, hm, wm, rep = BANDS[name]; y0, y1 = ROWS[name]; pts = [tuple(p) for p in pts]; n = normal(pts)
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
            if P: emit("TrimInterior", [a[:3] for a in P], [(a[7], vv(a[8] - k)) for a in P], [a[3:7] for a in P])
    else:
        lo, hi = min(tt), max(tt); a, b = tr or (0, 1)
        emit("TrimInterior", pts, [(u - off, vv(a + (b - a) * (t - lo) / max(hi - lo, 1e-6))) for u, t in zip(S_, tt)], cols)


def _uv(region, a, b):
    x, y, w, h = REG[region]; m = 1.5; a, b = min(max(a, 0), 1), min(max(b, 0), 1)
    return ((x + m + (w - 2 * m) * a) / N, 1 - (y + h - m - (h - 2 * m) * b) / N)


def S(region, pts, col=WHITE, sub=(0, 0, 1, 1)):
    """Signage quad: pts bottom-left, bottom-right, top-right, top-left as read."""
    emit("Signage", pts, [_uv(region, sub[0], sub[1]), _uv(region, sub[2], sub[1]), _uv(region, sub[2], sub[3]), _uv(region, sub[0], sub[3])], col)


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

# ------------------------------------------------------------------------------------------------ forecourt
def half(P, ax, lim, sgn):
    """Keep the part of a plan polygon with sgn * (p[ax] - lim) >= 0."""
    Q = []
    for p, q in zip(P, P[1:] + P[:1]):
        a, b = sgn * (p[ax] - lim), sgn * (q[ax] - lim)
        if a >= 0: Q.append(p)
        if a * b < 0: k = a / (a - b); Q.append((p[0] + (q[0] - p[0]) * k, p[1] + (q[1] - p[1]) * k))
    return Q


def lines(a, b, o, step):
    return [o + k * step for k in range(math.ceil((a - o) / step - 1e-9), math.floor((b - o) / step + 1e-9) + 1) if a + .02 < o + k * step < b - .02]


def drape(band, poly, lift, col=WHITE):
    """Convex ground polygon cut on the texture rows and on the DEM grid, so it follows the terrain exactly."""
    hm, wm = GBANDS[band][1:3]; y0, y1 = GROWS[band]; x = [p[0] for p in poly]; z = [p[1] for p in poly]
    X = [min(x)] + lines(min(x), max(x), _rt["xmin"] - OX, _DX) + [max(x)]; Z = sorted([min(z), max(z)] + lines(min(z), max(z), 0, hm) + lines(min(z), max(z), -_rt["ymin"] - OZ, _DZ))
    for a, b in zip(X, X[1:]):
        for c, d in zip(Z, Z[1:]):
            P = half(half(half(half(list(poly), 0, a, 1), 0, b, -1), 1, c, 1), 1, d, -1)
            if d - c < .001 or len(P) < 3: continue
            k = math.floor((c + d) / 2 / hm) * hm; o = math.floor(a / wm); V_ = [(p[0], dem(*p) + lift, p[1]) for p in P]; vv = lambda q: 1 - (y0 + 1.5 + min(max((q - k) / hm, 0), 1) * (y1 - y0 - 3)) / N
            if normal(V_)[1] < 0: V_.reverse()
            emit("Ground", V_, [(p[0] / wm - o, vv(p[2])) for p in V_], col)


def rect(x0, x1, z0, z1): return [(x0, z0), (x1, z0), (x1, z1), (x0, z1)]


def stripe(x0, z0, x1, z1, w=.10, col=OFFW):
    L = math.hypot(x1 - x0, z1 - z0); ux, uz = (x1 - x0) / L, (z1 - z0) / L; px, pz = -uz * w / 2, ux * w / 2
    T("PAINT", [(x, ly(x, z) + .012, z) for x, z in ((x0 - px, z0 - pz), (x1 - px, z1 - pz), (x1 + px, z1 + pz), (x0 + px, z0 + pz))], col, UP)


def decal(region, x, z, w, h, up=(0, -1)):
    """Painted symbol on the ground; up = direction (dx, dz) of the top of the picture."""
    rx, rz = -up[1], up[0]; P = [(x + a * w * rx + b * h * up[0], z + a * w * rz + b * h * up[1]) for a, b in ((-.5, -.5), (.5, -.5), (.5, .5), (-.5, .5))]; S(region, [(a, ly(a, b) + .016, b) for a, b in P])


def wheel_stop(x, z, t=0.0):
    R = yaw(t); y = ly(x, z); P = lambda a, h, b: comb((x, y + h, z), (a, R[0]), (b, R[2]))
    for b, o in ((.08, R[2]), (-.08, sc(R[2], -1))): T("CONC", [P(-.9, -.02, b), P(.9, -.02, b), P(.86, .11, b * .5), P(-.86, .11, b * .5)], OFFW, o)
    T("CONC", [P(-.86, .11, .04), P(.86, .11, .04), P(.86, .11, -.04), P(-.86, .11, -.04)], OFFW, UP)
    for a in (-1, 1): T("CONC", [P(a * .9, -.02, .08), P(a * .9, -.02, -.08), P(a * .86, .11, -.04), P(a * .86, .11, .04)], OFFW, sc(R[0], a))
    mark("PROP", (x, y + .05, z), R, (1.8, .12, .16))


def lids(pts):
    """Tank fill and monitoring-well covers: steel rim with a painted plate."""
    for i, (x, z, r) in enumerate(pts):
        y = ly(x, z) + .012; cyl("METAL", (x, y - .01, z), (x, y + .012, z), r, r, 12, CHAR)
        T("PAINT", [(x + r * .74 * math.cos(math.pi * k / 5), y + .017, z + r * .74 * math.sin(math.pi * k / 5)) for k in range(10)], (STEELG, S_RED, OFFW, SAFETY)[i % 4], UP)


def bollard(x, z, y=None, sleeve=SAFETY, top=None, h=.98, sides=8):
    """Steel pipe bollard in a plastic sleeve with a domed cap and a reflective band."""
    y = ly(x, z) if y is None else y; a = (x, y + h * .74, z)
    if top: tube("PAINT", [(x, y - .04, z), a], .085, sides, sleeve); tube("PAINT", [a, (x, y + h, z), (x, y + h + .05, z)], [.085, .085, .045], sides, top)
    else: tube("PAINT", [(x, y - .04, z), (x, y + h, z), (x, y + h + .05, z)], [.085, .085, .045], sides, sleeve)
    T("PAINT", [(x + .045 * math.cos(2 * math.pi * k / sides), y + h + .05, z + .045 * math.sin(2 * math.pi * k / sides)) for k in range(sides)], top or sleeve, UP)
    cyl("RUBBER", (x, y + .46, z), (x, y + .54, z), .0885, .0885, sides, WHITE if top is None else A_BLUE, False); mark("BOLLARD", (x, y, z), AXES, (.18, h, .18))


def planter(poly, plants, kerb=.15, col=BARKC, fill_="BARK"):
    """Kerbed bed. poly: outline seen from above, any winding; plants: [(x, z, radius, height, colour)]."""
    m = (sum(p[0] for p in poly) / len(poly), sum(p[1] for p in poly) / len(poly)); inn = [(x + (m[0] - x) * .15 / max(math.hypot(m[0] - x, m[1] - z), .5), z + (m[1] - z) * .15 / max(math.hypot(m[0] - x, m[1] - z), .5)) for x, z in poly]; n = len(poly); y = lambda p, h: (p[0], ly(*p) + h, p[1])
    for i in range(n):
        a, b, c, d = poly[i], poly[(i + 1) % n], inn[(i + 1) % n], inn[i]; o = (a[0] + b[0] - 2 * m[0], 0, a[1] + b[1] - 2 * m[1])
        T("CONC", [y(a, -.1), y(b, -.1), y(b, kerb), y(a, kerb)], OFFW, o); T("CONC", [y(a, kerb), y(b, kerb), y(c, kerb), y(d, kerb)], OFFW, UP)
        T(fill_, [y(d, kerb - .03), y(c, kerb - .03), (m[0], ly(*m) + kerb + .05, m[1])], col, UP)
    for x, z, r, h, c in plants: blob((x, ly(x, z) + kerb - .03, z), r, h, c)


def light_pole(x, z, t, h=6.2):
    y = ly(x, z); d = yaw(t)[2]; cyl("CONC", (x, y - .2, z), (x, y + .62, z), .26, .26, 10); tube("METAL", [(x, y + .62, z), (x, y + h, z)], [.075, .05], 7, DARK); box("METAL", (x, y + .64, z), (.28, .05, .28), DARK)
    a = (x, y + h - .05, z); beam("METAL", a, comb(a, (.55, d)), .06, .06, DARK); R = yaw(t); c = comb(a, (.82, d)); box("METAL", c, (.34, .09, .62), DARK, R, ""); E("led", [comb(c, (i * .14, R[0]), (-.047, UP), (j * .27, R[2])) for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))], (0, -1, 0)); mark("POLE", (x, y, z), AXES, (.5, h, .5))

# ------------------------------------------------------------------------------------------------ fuel islands
def pump_wall(c, n, W):
    """Wall frame on a dispenser face: c = (x, z) of the face centre, n = outward (x, z)."""
    u = (n[1], -n[0]); return Wall((c[0] - u[0] * W / 2, c[1] - u[1] * W / 2), (c[0] + u[0] * W / 2, c[1] + u[1] * W / 2))

# body: cabinet; grades: lit grade buttons; cw: column size along and across the island; kick: guard round the column foot
STYLE = {"astro": dict(body=OFFW, trim=A_RED, sleeve=A_RED, top=OFFW, bin=A_BLUE, nozzle=A_RED, head=A_NAVY, kerb=A_RED, col=OFFW, cw=(.96, .50), kick=A_RED, grades=("white", "blue", "cred")),
         "chevron": dict(body=SILVER, trim=C_BLUE, sleeve=SAFETY, top=None, bin=C_BLUE, nozzle=DARK, head=C_BLUE, kerb=SAFETY, col=OFFW, cw=(.34, .34), kick=C_BLUE, grades=("white", "cblue", "cred")),
         "burnside76": dict(body=srgb(224, 226, 230), trim=O_76, sleeve=SAFETY, top=None, bin=O_NAVY, nozzle=S_RED, head=O_76, kerb=SAFETY, col=OFFW, cw=(.52, .40), kick=O_76, grades=("white", "navy", "orange"))}


def hose(w, W, y, side):
    """Whip hose from the cabinet top, looping down and back up to its nozzle in the boot. side: -1 left, 1 right."""
    fine = SITE == "chevron"; e = W / 2 + side * W / 2; f = lambda a, v, d: w.p(e + side * a, y + v, d); P = [f(-.03, 1.66, -.10), f(.08, 1.79, .02), f(.105, 1.50, .16), f(.095, .85, .25), *((f(.055, .44, .29), f(-.04, .42, .30), f(-.095, .72, .25)) if fine else (f(.01, .40, .30),)), f(-.10, .98, .17)]
    tube("RUBBER", P, .0165, 5 if fine else 4, BLACK); b = [f(-.10, .98, .17), f(-.10, 1.09, .15), f(-.10, 1.26, .10)]
    tube("PAINT", b, [.022, .032, .020], 5, STYLE[SITE]["nozzle"], True); tube("METAL", [f(-.10, 1.26, .105), f(-.10, 1.25, .02)], .0125, 4, CHROME)
    a, c = sorted((e - side * .17, e - side * .03)); w.b("PAINT", a, c, y + 1.14, y + 1.36, 0, .07, BLACK, bottom=True)          # nozzle boot


def dispenser(x, z, axis, y, num):
    """Two-sided dispenser on an island. axis: 'x' or 'z', the long direction of the island."""
    st = STYLE[SITE]; W, D = 1.04, .60; A = (1.0, 0, 0) if axis == "x" else (0, 0, 1.0); B = (0, 1) if axis == "x" else (1, 0); R = (A, UP, cross(A, UP)); c = lambda h: (x, y + h, z)
    box("METAL", c(.05), (W + .08, .10, D + .06), CHAR, R); box("STEEL", c(.26), (W - .02, .32, D - .03), STEELG, R, "bt"); box("PAINT", c(1.10), (W, 1.36, D), st["body"], R, "ns"); box("METAL", c(1.80), (W + .03, .05, D + .03), DARK, R, "")
    for s in (-1, 1):
        n = (B[0] * s, B[1] * s); w = pump_wall((x + n[0] * D / 2, z + n[1] * D / 2), n, W)
        S("PUMP", w.r(.12, W - .12, y + .48, y + 1.76, .004)); S("SKIRT", w.r(.03, W - .03, y + .115, y + .415, -.008))
        for a, b in ((0, .12), (W - .12, W)): w.q("PAINT", a, b, y + .42, y + 1.78, 0, st["body"])
        w.b("PAINT", .12, W - .12, y + .42, y + .48, 0, .018, st["trim"], ends=False); w.b("PAINT", .10, W - .10, y + 1.745, y + 1.785, 0, .05, st["trim"], bottom=True)
        w.b("METAL", .19, .47, y + 1.02, y + 1.31, .0, .035, DARK, bottom=True); S("PUMP", w.r(.20, .46, y + 1.03, y + 1.30, .0365), sub=(.10, .43, .425, .64))   # card terminal
        w.b("METAL", .215, .445, y + 1.315, y + 1.335, 0, .07, BLACK, bottom=True)                                                                     # its sun hood
        for k in range(3): u = .50 + k * .125; w.b("*" + st["grades"][k], u, u + .105, y + .80, y + .905, .004, .024); S("PUMP", w.r(u + .008, u + .097, y + .808, y + .897, .0255), sub=(.475 + .156 * k, .25, .606 + .156 * k, .332))
        i, j = (num - 1) % 8, (num - 1) // 8; S("NUM", w.r(.15, .25, y + 1.60, y + 1.70, .01), sub=(i / 8, .5 - j * .5, (i + 1) / 8, 1 - j * .5)); num += 1
        hose(w, W, y, 1)
    for a in (-.34, .34): box("METAL", comb(c(1.90), (a, A)), (.07, .18, .30), GALV, R, "bt")
    plate("HEADER", rrect(1.28, .40, .05, 2), c(2.18), sc(R[0], 1 if axis == "x" else -1), UP, .62, ("PAINT", st["head"]))
    mark("PROP", c(1.0), R, (W + .1, 2.0, D + .1)); return num


def service_bin(x, z, axis, y):
    """Trash can, squeegee bucket and towel box in one post-mounted unit."""
    st = STYLE[SITE]; R = AXES if axis == "x" else ((0, 0, 1.0), UP, (-1.0, 0, 0)); P = lambda a, h, b=0.0: comb((x, y + h, z), (a, R[0]), (b, R[2]))
    box("PAINT", P(-.26, .45), (.44, .88, .46), st["bin"], R); box("PAINT", P(-.26, .94), (.48, .12, .50), DARK, R, ""); [E("black", [P(-.42, .76, s * .2325), P(-.10, .76, s * .2325), P(-.10, .87, s * .2325), P(-.42, .87, s * .2325)], sc(R[2], s)) for s in (-1, 1)]
    beam("METAL", P(.18, 0), P(.18, 1.34), .05, .05, DARK); box("PAINT", P(.18, 1.18), (.28, .26, .24), OFFW, R, ""); box("PAINT", P(.18, .62), (.26, .26, .30), srgb(40, 96, 176), R, "t"); E("ice", [P(a, .70, b) for a, b in ((.06, .14), (.30, .14), (.30, -.14), (.06, -.14))], UP)
    beam("METAL", P(.16, .64, .03), P(.30, 1.06, .03), .018, .018, SAFETY); beam("RUBBER", P(.29, 1.07, -.09), P(.29, 1.07, .12), .03, .04, BLACK, True)
    mark("PROP", P(-.05, .6), R, (.9, 1.2, .5))


def island(cx, cz, L, axis, pumps, cols, num, ysoff, bins=(0.0,), W=1.22):
    """Raised concrete island with painted nosing, clipped ends, dispensers, columns and end bollards. Offsets run along the axis."""
    st = STYLE[SITE]; A = (1, 0) if axis == "x" else (0, 1); at = lambda a, b=0.0: (cx + A[0] * a + A[1] * b, cz + A[1] * a + A[0] * b); g = [ly(*at(a)) for a in (-L / 2, 0, L / 2)]; y = max(g) + .13; lo = min(g) - .12
    o = [(L / 2 - .3, -W / 2), (L / 2 - .08, -W / 2 + .2), (L / 2, -.12), (L / 2, .12), (L / 2 - .08, W / 2 - .2), (L / 2 - .3, W / 2)]; o += [(-a, -b) for a, b in o]; P = [at(*q) for q in o]; n = len(P)
    T("CONC", [(a, y, b) for a, b in P], OFFW, UP)
    for a, b in zip(P, P[1:] + P[:1]):
        v = (a[0] + b[0] - 2 * cx, 0, a[1] + b[1] - 2 * cz); T("CONC", [(a[0], lo, a[1]), (b[0], lo, b[1]), (b[0], y - .05, b[1]), (a[0], y - .05, a[1])], OFFW, v); T("METAL", [(a[0], y - .05, a[1]), (b[0], y - .05, b[1]), (b[0], y, b[1]), (a[0], y, a[1])], st["kerb"], v)
    for a in pumps: num = dispenser(*at(a), axis, y, num)
    for k, a in enumerate(cols): column(*at(a), y, ysoff, k, axis)
    for a in bins: service_bin(*at(a), axis, y)
    for s in (-1, 1): [bollard(*at(s * (L / 2 - .17), b), y, st["sleeve"], st["top"], sides=10 if SITE == "chevron" else 7) for b in (-.34, .34)]
    mark("PROP", (cx, (y + lo) / 2, cz), AXES, (L if axis == "x" else W, y - lo, W if axis == "x" else L)); return num


def column(x, z, y, top, k, axis):
    """Clad canopy column: base plate, painted wrap with a coloured guard, capital, downspout, no-smoking sign, extinguisher cabinet."""
    st = STYLE[SITE]; col = st["col"]; L, D = st["cw"]; R = AXES if axis == "x" else ((0, 0, 1.0), UP, (-1.0, 0, 0)); box("METAL", (x, y + .015, z), (L + .18, .03, D + .18), GALV, R)
    box("PAINT", (x, (y + top) / 2, z), (L, top - y, D), col, R, "bt"); box("PAINT", (x, y + .50, z), (L + .03, .94, D + .03), st["kick"], R); box("PAINT", (x, top - .08, z), (L + .12, .16, D + .12), col, R, "t")
    d = (0, 1) if axis == "x" else (1, 0)
    for s in (-1, 1):
        w = pump_wall((x + d[0] * s * D / 2, z + d[1] * s * D / 2), (d[0] * s, d[1] * s), L); m = L / 2; S("NOSMOKE", w.r(m - .13, m + .13, y + 1.62, y + 1.82, .006))
        if s == 1 and k == 0: w.b("PAINT", m - .09, m + .09, y + 1.12, y + 1.52, .0, .10, S_RED); w.b("METAL", m - .05, m + .05, y + 1.52, y + 1.57, .02, .08, BLACK)                # extinguisher cabinet
    e = (1, 0) if axis == "x" else (0, 1); a = L / 2 + .04; tube("METAL", [(x + e[0] * a, y + .98, z + e[1] * a), (x + e[0] * a, top, z + e[1] * a)], .03, 5, col)
    if L > .6: mark("BOX", (x, (y + top) / 2, z), R, (L, top - y, D))
    else: mark("POLE", (x, y, z), AXES, (max(L, D), top - y, max(L, D)))


# ------------------------------------------------------------------------------------------------ canopies and signs
def trap(sw, w, a, b, v0, v1, d0, d1, s0=0.0, s1=0.0):
    """Raised lit panel a..b along its top edge, shorter by s0 / s1 along the bottom, with painted returns."""
    P = [(a + s0, v0), (b - s1, v0), (b, v1), (a, v1)]; skin(sw, [w.p(u, v, d1) for u, v in P])
    for (u, v), (p, q) in zip(P, P[1:] + P[:1]): skin("PAINT", [w.p(u, v, d1), w.p(u, v, d0), w.p(p, q, d0), w.p(p, q, d1)], OFFW, comb((0, 0, 0), (q - v, w.u), (u - p, UP)))


def button(region, w, u, v, r, rise, d0=-.05, seg=18):
    """Domed round badge on a facade: the decal is mapped straight on, as on the real moulded 76 buttons."""
    P, uv, F = [w.p(u, v, d0 + .05 + rise)], [_uv(region, .5, .5)], []
    for i, e in enumerate((.50, .86, 1.0)):
        for k in range(seg): b = 2 * math.pi * k / seg; x, y = e * math.cos(b), e * math.sin(b); P.append(w.p(u + r * x, v + r * y, d0 + .05 + rise * math.sqrt(1 - e * e))); uv.append(_uv(region, .5 + x * .49, .5 + y * .49))
        for k in range(seg): m = (k + 1) % seg; F.append((0, 1 + k, 1 + m) if i == 0 else (1 + (i - 1) * seg + k, 1 + i * seg + k, 1 + i * seg + m, 1 + (i - 1) * seg + m))
    emit("Signage", P, uv, WHITE, F, True)
    for k in range(seg): p, q = [w.p(u + r * math.cos(2 * math.pi * j / seg), v + r * math.sin(2 * math.pi * j / seg)) for j in (k, k + 1)]; skin("PAINT", [comb(p, (d0 + .05, w.n)), comb(p, (d0, w.n)), comb(q, (d0, w.n)), comb(q, (d0 + .05, w.n))], OFFW, comb((0, 0, 0), (math.cos(2 * math.pi * (k + .5) / seg), w.u), (math.sin(2 * math.pi * (k + .5) / seg), UP)))


def hallmark(O, R, U, s, depth):
    """Chevron hallmark as four lit prisms: blue V over red V, the right arm of each in the deeper shade. s: width; stands on the plane through O."""
    nn = cross(R, U)
    for dy, sw, side in ((.0, ("cblue", "navy"), C_NAVY), (-.36, ("cred", "red"), C_RED)):
        for k in (0, 1): o = [(-.5, .16), (0, -.13), (0, .15), (-.5, .44)] if k == 0 else [(0, -.13), (.5, .16), (.5, .44), (0, .15)]; plate("*" + sw[k], [(a * s, (b + dy + .04) * s) for a, b in o], comb(O, (depth / 2, nn)), R, U, depth, ("PAINT", side), False)


def fascia(ws, y0, y1, corners, sw="*cred"):
    """Brand fascia round four walls. corners: for each wall, which end carries an emblem: (left, right). sw: panel colour."""
    h = y1 - y0; pan = {"astro": OFFW, "chevron": OFFW, "burnside76": GREYP}[SITE]
    for w, (l, r) in zip(ws, corners):
        w.sweep("PANEL", (-.05, y0), (-.05, y1), pan); w.sweep("PAINT", (-.16, y0 + .001), (-.05, y0), OFFW)
        if SITE == "astro":                                # red panels cut on the slant round a white field for the emblem, blue line below
            g = lambda on: 2.55 if on else .30
            trap(sw, w, g(l), w.L - g(r), y0 + .30 * h, y1 - .05, -.05, -.005, .55 * h, .55 * h); w.b("*cred" if sw == "*blue" else "*blue", .0, w.L, y0 + .07 * h, y0 + .17 * h, -.05, -.02, ends=False, bottom=True)
            for on, u in ((l, 1.42), (r, w.L - 1.42)):
                if on: button("BADGE", w, u, y0 + .54 * h, .43 * h, .05)
        elif SITE == "chevron":                            # pale pan, lit blue band over a thin red line, hallmark box at one corner
            a, b = (1.42 if l else 0), w.L - (1.42 if r else 0); w.b("*cblue", a, b, y0 + .22 * h, y0 + .48 * h, -.05, -.015, bottom=True); w.b("*cred", a, b, y0 + .12 * h, y0 + .17 * h, -.05, -.02, bottom=True)
            for on, u in ((l, .76), (r, w.L - .76)):
                if on: w.b("PAINT", u - .56, u + .56, y0 + .02, y1 - .02, -.05, .05, OFFW, bottom=True); w.q("*white", u - .53, u + .53, y0 + .05, y1 - .05, .054); hallmark(w.p(u, y0 + h * .56, .055), w.u, UP, .80, .05)
        else:                                              # silver pan, orange-red top edge, domed 76 button
            w.b("*orange", 0, w.L, y1 - .20, y1 - .015, -.05, 0, bottom=True); w.b("*navy", 0, w.L, y0 + .05, y0 + .09, -.05, -.03, ends=False, bottom=True)
            for on, u in ((l, .80), (r, w.L - .80)):
                if on: button("BALL", w, u, y0 + .46 * h, .44 * h, .10)
        w.sweep("METAL", (-.05, y1), (-.26, y1), GALV if SITE != "burnside76" else O_76); skin("PAINT", [w.p(.26, y1 - .36, -.26), w.p(w.L - .26, y1 - .36, -.26), w.p(w.L - .26, y1, -.26), w.p(.26, y1, -.26)], tint(OFFW, .8), sc(w.n, -1))


def canopy(pts, y0, y1, lights, girders, purlins, corners, tags=()):
    """Flat canopy on a surveyed quad (SW, SE, NE, NW). lights, girders (across v) and purlins (across u) are fractions read off the orthos."""
    ws = [Wall(pts[i], pts[(i + 1) % 4]) for i in range(4)]; part("Canopy"); fascia(ws, y0, y1, corners)
    ins = lambda e, y: [tuple(comb((p[0], y, p[1]), (-e, ws[i].n), (-e, ws[i - 1].n))) for i, p in enumerate(pts)]
    T("DECK", ins(.26, y1 - .36), WHITE, UP, axis=ws[0].u); T("SOFFIT", ins(.05, y0), WHITE, (0, -1, 0), axis=ws[0].u)
    L, D = ws[0].L, ws[1].L; C = lambda a, b, y: tuple(comb((pts[0][0], y, pts[0][1]), (a * L, ws[0].u), (b * D, ws[1].u))); rust = srgb(124, 92, 78)
    for b in girders: beam("METAL", C(.03, b, y1 - .27), C(.97, b, y1 - .27), .15, .17, rust)
    for a in purlins: beam("METAL", C(a, .03, y1 - .20), C(a, .97, y1 - .20), .10, .12, rust)
    for a, b in ((.06, .06), (.94, .94)): q = C(a, b, y1 - .36); cyl("METAL", q, add(q, (0, .07, 0)), .11, .07, 7, CHAR)                            # roof drains
    X, Z = ws[0].u, ws[1].u
    for a, b in lights:                                # surface-mounted LED panels: housing, bevel, lens
        q = C(a, b, y0); r = lambda i, j, k, dy: tuple(comb(add(q, (0, dy, 0)), (i * k, X), (j * k, Z))); ring = ((-1, -1), (1, -1), (1, 1), (-1, 1))
        for (i, j), (m, n) in zip(ring, ring[1:] + ring[:1]):
            o = tuple(comb((0, 0, 0), (i + m, X), (j + n, Z))); T("METAL", [r(i, j, .36, 0), r(m, n, .36, 0), r(m, n, .36, -.05), r(i, j, .36, -.05)], OFFW, o); T("METAL", [r(i, j, .36, -.05), r(m, n, .36, -.05), r(m, n, .27, -.075), r(i, j, .27, -.075)], OFFW, (0, -1, 0))
        E("led", [r(i, j, .27, -.07) for i, j in ring], (0, -1, 0))
    part("Signs")
    for side, t in tags:                               # clearance tag hung under the fascia
        w = ws[side]; u = w.L * t; S("CLEAR", w.r(u - .36, u + .36, y0 - .20, y0 - .02, -.06)); skin("PAINT", w.r(u - .36, u + .36, y0 - .20, y0 - .02, -.07), OFFW, sc(w.n, -1))
    m = C(.5, .5, 0); mark("FLOOR", (m[0], y1 - .46, m[2]), (X, UP, cross(X, UP)), (L - .5, .20, D - .5)); return ws


def pylon(x, z, R, w, y0, y1, h0, thick=.36, leg=.17, col=SILVER):
    """Two-legged price sign: aluminium posts run up the sides of a lit cabinet that reads from both faces. h0: underside of the cabinet."""
    part("Signs"); y = ly(x, z); nn = cross(R, UP); O = (x, y, z); Q = (R, UP, nn)
    for s in (-1, 1): c = comb(O, (s * (w / 2 + leg / 2), R)); box("PANEL", comb(c, ((y0 + y1) / 2, UP)), (leg, y1 - y0, thick + .06), col, Q); box("CONC", comb(c, (.10, UP)), (leg + .24, .44, thick + .34), OFFW, Q)
    plate("PRICE", rect(-w / 2, w / 2, h0, y1 - .04), O, R, UP, thick, ("PANEL", col)); box("PANEL", comb(O, (y1, UP)), (w + 2 * leg + .04, .07, thick + .10), col, Q, ""); box("PAINT", comb(O, (h0 + .01, UP)), (w, .05, thick + .03), DARK, Q, "ew")
    mark("PROP", comb(O, (y1 / 2, UP)), Q, (w + 2 * leg, y1, thick + .1))


# ------------------------------------------------------------------------------------------------ store shell
T_W = .20                                              # wall thickness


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


def facade(w, v0, v1, ops, band, col, F, ceil, inner=True, frame=ALU, u0=0.0, u1=None, sill=.02):
    """Outer skin, reveals, frames, glass, inner lining and colliders of one wall. ops: (u0, u1, v0, v1, kind, n); kind: win, door, steel."""
    u1 = w.L if u1 is None else u1; part("Building"); panels(w, u0, u1, v0, v1, ops, lambda a, b, c, d: w.q(band, a, b, c, d, 0, col))
    for a, b, c, d, kind, n in ops:
        t = T_W if kind != "steel" else .10; cc = tint(col, .9)
        for u, o in ((a, w.u), (b, sc(w.u, -1))): skin("PAINT", [w.p(u, c, 0), w.p(u, c, -t), w.p(u, d, -t), w.p(u, d, 0)], cc, o)
        skin("PAINT", [w.p(a, d, 0), w.p(b, d, 0), w.p(b, d, -t), w.p(a, d, -t)], cc, (0, -1, 0))
        if kind == "win": w.b("CONC", a - .05, b + .05, c - .07, c, -t, .05, OFFW, bottom=True); window(w, a, b, c, d, n, frame)
        elif kind == "door": skin("METAL", [w.p(a, c + .004, .03), w.p(b, c + .004, .03), w.p(b, c + .004, -t), w.p(a, c + .004, -t)], GALV, UP); doors(w, a, b, c, d, n, frame)
        else:                                          # flush steel service door
            w.q("PAINT", a, b, c, d, -t, S_GREY); w.b("METAL", a + .08, a + .12, c + .95, c + 1.10, -t, -t + .07, CHROME); w.b("METAL", a, b, c, c + .22, -t, -t + .012, GALV, ends=False)
            for k in (.25, 1.1, 1.9): w.b("METAL", b - .04, b - .01, c + k, c + k + .1, -t, -t + .02, STEELG)
    part("Interior")
    if inner: panels(w, u0 + T_W, u1 - T_W, F, ceil, [o for o in ops if o[4] != "steel"], lambda a, b, c, d: skin("INWALL", w.r(a, b, c, d, -T_W), WHITE, sc(w.n, -1)))
    gaps = sorted((o[0], o[1], o[3]) for o in ops if o[4] == "door"); u = u0
    for a, b, d in gaps + [(u1, u1, v1)]:
        if a - u > .05: solid(w, u, a, v0, v1, -T_W, 0)
        if b > a: solid(w, a, b, d, v1, -T_W, 0); mark("SILL", w.p((a + b) / 2, F, sill), (w.u, UP, w.n), (b - a, 1, 1))
        u = b


def window(w, a, b, c, d, n, col):
    f = .05
    for v in (c, d - f): w.b("METAL", a, b, v, v + f, -.15, -.06, col, ends=False, bottom=True, back=True)
    for k in range(n + 1): u = a + (b - a - f) * k / n; w.b("METAL", u, u + f, c + f, d - f, -.15, -.06, col, top=False, back=True)
    glass(w.r(a + f, b - f, c + f, d - f, -.10), w.n)


def doors(w, a, b, c, d, n, col):
    """Aluminium storefront doors with a transom, push bars and closers."""
    f = .055; t = d - .42
    for v0, v1 in ((d - f, d), (t - f, t)): w.b("METAL", a, b, v0, v1, -.16, -.05, col, ends=False, bottom=True, back=True)
    for u in (a, b - f): w.b("METAL", u, u + f, c, d, -.16, -.05, col, top=False, back=True)
    glass(w.r(a + f, b - f, t, d - f, -.10), w.n); W = (b - a - 2 * f) / n
    for k in range(n):
        x = a + f + k * W; y = x + W; w.b("METAL", x, y, c + .02, c + .24, -.13, -.07, col, back=True); w.b("METAL", x, y, t - f - .09, t - f, -.13, -.07, col, ends=False, bottom=True, back=True)
        for u in (x, y - .07): w.b("METAL", u, u + .07, c + .24, t - f - .09, -.13, -.07, col, top=False, back=True)
        glass(w.r(x + .07, y - .07, c + .24, t - f - .09, -.10), w.n); w.b("METAL", x + .05, y - .05, c + 1.02, c + 1.06, -.05, -.02, CHROME, bottom=True); h = y - .16 if k == 0 and n > 1 else x + .09
        for v in (c + .98, c + 1.34): w.b("METAL", h, h + .04, v, v + .03, -.07, -.01, CHROME)
        w.b("METAL", h, h + .04, c + .98, c + 1.37, -.02, .01, CHROME)
    part("Signs"); S("HOURS", w.r(a + f + .12, a + f + .40, c + 1.45, c + 1.73, -.094)); part("Building")


def hvac(x, z, y, sx=1.5, sz=1.1, h=.62):
    box("METAL", (x, y + .06, z), (sx + .1, .12, sz + .1), GALV); box("METAL", (x, y + .12 + h / 2, z), (sx, h, sz), OFFW)
    for s in (-1, 1): S("GRILLE", [(x - s * sx * .42, y + .2, z + s * (sz / 2 + .004)), (x + s * sx * .42, y + .2, z + s * (sz / 2 + .004)), (x + s * sx * .42, y + .05 + h, z + s * (sz / 2 + .004)), (x - s * sx * .42, y + .05 + h, z + s * (sz / 2 + .004))])
    t = y + .12 + h; cyl("METAL", (x - sx * .2, t, z), (x - sx * .2, t + .04, z), .36, .34, 12, CHAR, False); S("GRILLE", [(x - sx * .2 + a * .25, t + .03, z - b * .25) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))])


def roof_vents(pts, y):
    for i, (x, z) in enumerate(pts): h = .45 + .1 * (i % 3); cyl("METAL", (x, y - .05, z), (x, y + h, z), .05, .05, 7, GALV, False); cyl("METAL", (x, y + h - .02, z), (x, y + h + .08, z), .10, .04, 7, GALV)


# ------------------------------------------------------------------------------------------------ store interior
def room(x0, x1, z0, z1, F, C, lights):
    part("Interior"); T("FLOOR", [(x0, F, z1), (x1, F, z1), (x1, F, z0), (x0, F, z0)], WHITE, UP); T("CEIL", [(x0, C, z0), (x1, C, z0), (x1, C, z1), (x0, C, z1)], WHITE, (0, -1, 0))
    for x, z in lights: box("METAL", (x, C - .03, z), (.66, .06, 1.26), OFFW, skip="tb"); E("white", [(x + a * .33, C - .055, z + b * .63) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))], (0, -1, 0))
    mark("FLOOR", ((x0 + x1) / 2, F - .15, (z0 + z1) / 2), AXES, (x1 - x0 + .36, .30, z1 - z0 + .36))


def coolers(w, u0, n, F, dw=.76):
    """Glass-door drink coolers: lit shelves of bottles behind framed doors."""
    u1 = u0 + n * dw; D = .72; w.b("PAINT", u0 - .05, u1 + .05, F + 2.06, F + 2.36, 0, D + .03, DARK, bottom=True); w.q("*ice", u0, u1, F + 2.13, F + 2.29, D + .034); w.b("METAL", u0 - .05, u1 + .05, F, F + .14, 0, D, CHAR); w.q("PAINT", u0, u1, F + .14, F + 2.06, .06, BLACK)
    for s, u in ((-1, u0 - .05), (1, u1 + .05)): skin("PAINT", [w.p(u, F + .14, 0), w.p(u, F + .14, D), w.p(u, F + 2.06, D), w.p(u, F + 2.06, 0)], DARK, sc(w.u, s))
    for k in range(n):
        u = u0 + k * dw; a = (k % 6) * .1667; S("COOLER", w.r(u + .03, u + dw - .03, F + .16, F + 2.05, D - .20), sub=(a, 0, a + .1667, 1)); glass(w.r(u + .06, u + dw - .06, F + .22, F + 2.0, D + .01), w.n)
        for x in (u, u + dw - .05): w.b("METAL", x, x + .05, F + .14, F + 2.06, D - .05, D + .02, ALU, top=False)
        for v in (F + .14, F + 1.99): w.b("METAL", u + .05, u + dw - .05, v, v + .07, D - .05, D + .02, ALU, ends=False, bottom=v > F + 1)
        for v in (.62, 1.08, 1.54): w.b("METAL", u + .05, u + dw - .05, F + v, F + v + .02, D - .20, D - .06, CHROME, ends=False, bottom=True)
        w.b("METAL", u + .08, u + .105, F + .85, F + 1.35, D + .02, D + .06, BLACK)
    mark("BOX", w.p((u0 + u1) / 2, F + 1.18, D / 2), (w.u, UP, w.n), (u1 - u0 + .1, 2.36, D))


def gondola(x, z, L, axis, F, H=1.45):
    """Two-sided snack shelving with price rails, stocked facings and end caps."""
    A = (1, 0) if axis == "x" else (0, 1); n0 = (A[1], A[0]); part("Interior")
    R = AXES if axis == "x" else ((0, 0, 1.0), UP, (-1.0, 0, 0)); box("METAL", (x, F + .07, z), (L, .14, .86), CHAR, R); box("PAINT", (x, F + H / 2 + .07, z), (L, H - .14, .05), OFFW, R)
    for s in (-1, 1):
        w = pump_wall((x + n0[0] * s * .025, z + n0[1] * s * .025), (n0[0] * s, n0[1] * s), L)
        for k, (v, d) in enumerate(((.15, .40), (.50, .36), (.84, .33), (1.16, .30))):
            w.b("METAL", .02, L - .02, F + v, F + v + .03, 0, d, OFFW, bottom=k > 0); w.q("*yellow" if k % 2 else "*white", .03, L - .03, F + v - .012, F + v + .028, d + .004); a = RNG.random() * .4; b = .25 * (k + (s > 0)) % 1.0
            S("SHELF", w.r(.05, L - .05, F + v + .03, F + v + .29, d - .05), sub=(a, b, min(1, a + L / 5.2), b + .25)); skin("PAINT", [w.p(.05, F + v + .285, d - .05), w.p(L - .05, F + v + .285, d - .05), w.p(L - .05, F + v + .285, .04), w.p(.05, F + v + .285, .04)], CHAR, UP)
    for s in (-1, 1):
        w = pump_wall((x + A[0] * s * L / 2, z + A[1] * s * L / 2), (A[0] * s, A[1] * s), .80); w.b("METAL", .02, .78, F + .14, F + H, 0, .04, OFFW)
        for k in range(3): w.b("METAL", .04, .76, F + .2 + k * .4, F + .23 + k * .4, .04, .26, OFFW, bottom=True); w.b("PAINT", .06, .74, F + .23 + k * .4, F + .52 + k * .4, .04, .216, CHAR); S("SHELF", w.r(.06, .74, F + .23 + k * .4, F + .52 + k * .4, .22), sub=(.2 * k, .25 * k, .2 * k + .16, .25 * k + .25))
    mark("PROP", (x, F + H / 2, z), R, (L + .5, H, .86))


def counter(w, u0, u1, F, cigs=True):
    """Checkout along a wall: cigarette wall behind, counter with registers, lottery case and a hot-food case. d runs into the room."""
    part("Interior"); d0, d1 = 1.05, 1.68; w.b("PAINT", u0, u1, F, F + .92, d0, d1, STYLE[SITE]["trim"]); w.b("STEEL", u0 - .03, u1 + .03, F + .92, F + .97, d0 - .03, d1 + .04, CHAR, bottom=True); w.b("METAL", u0, u1, F, F + .10, d1 - .01, d1 + .015, BLACK)
    S("DELI", w.r(u0 + .1, min(u1 - .1, u0 + 2.6), F + .25, F + .78, d1 + .004))
    if cigs: w.b("PAINT", u0, u1, F + .95, F + 2.35, .0, .16, DARK, bottom=True); S("CIGS", w.r(u0 + .04, u1 - .04, F + 1.0, F + 2.3, .165)); w.b("*white", u0, u1, F + 2.36, F + 2.44, .0, .22, bottom=True); w.b("METAL", u0, u1, F, F + .9, 0, .45, OFFW)
    t = F + .97
    for u in (u0 + .55, u1 - .8):
        if u1 - u0 < 2 and u > u0 + .6: continue
        w.b("PAINT", u - .2, u + .2, t, t + .12, d0 + .12, d0 + .5, BLACK); w.b("PAINT", u - .17, u + .17, t + .2, t + .46, d0 + .3, d0 + .34, BLACK, bottom=True, back=True); w.q("*ice", u - .15, u + .15, t + .22, t + .44, d0 + .344); w.b("METAL", u - .02, u + .02, t + .12, t + .22, d0 + .28, d0 + .32, DARK); w.b("PAINT", u + .24, u + .34, t, t + .16, d1 - .2, d1 - .1, DARK)
    u = (u0 + u1) / 2; w.b("STEEL", u - .32, u + .32, t, t + .10, d0 + .1, d1 - .06, CHROME); w.b("*amber", u - .30, u + .30, t + .10, t + .16, d0 + .14, d1 - .12); glass(w.r(u - .32, u + .32, t + .10, t + .46, d1 - .07), w.n); w.b("STEEL", u - .32, u + .32, t + .46, t + .50, d0 + .1, d1 - .05, CHROME, bottom=True)
    for k in range(5): tube("PAINT", [w.p(u - .27, t + .175, d0 + .18 + k * .065), w.p(u + .27, t + .175, d0 + .18 + k * .065)], .019, 5, srgb(168, 78, 40))
    solid(w, u0, u1, F, F + 1.0, d0, d1, "PROP")


def coffee_bar(w, u0, L, F):
    part("Interior"); w.b("PAINT", u0, u0 + L, F, F + .88, 0, .62, CHAR); w.b("STEEL", u0 - .02, u0 + L + .02, F + .88, F + .93, 0, .66, STEELG); t = F + .93
    for k in range(int(L / .5)):
        u = u0 + .25 + k * .5; c = (BLACK, S_RED, STEELG)[k % 3]; w.b("PAINT", u - .17, u + .17, t, t + .52, .08, .42, c); w.q("*" + ("amber", "red", "ice")[k % 3], u - .13, u + .13, t + .32, t + .48, .424); w.b("STEEL", u - .14, u + .14, t, t + .03, .42, .56, CHROME); cyl("PAINT", w.p(u, t + .03, .49), w.p(u, t + .14, .49), .035, .045, 7, OFFW)
    S("SHELF", w.r(u0, u0 + L, F + .10, F + .50, .624), sub=(0, .5, min(1, L / 4), .75)); w.b("PAINT", u0, u0 + L, t + .75, t + .78, 0, .30, OFFW, bottom=True); S("SHELF", w.r(u0 + .03, u0 + L - .03, t + .78, t + 1.04, .24), sub=(.3, 0, min(1, .3 + L / 5), .25)); solid(w, u0, u0 + L, F, F + .95, 0, .64, "PROP")


# ------------------------------------------------------------------------------------------------ things that stand around the store
def ice_box(w, u, y, d0=.06):
    w.b("PAINT", u - .78, u + .78, y + .12, y + 1.90, d0, d0 + .80, OFFW); w.b("METAL", u - .74, u + .74, y, y + .12, d0 + .06, d0 + .72, BLACK, top=False); w.b("PAINT", u - .80, u + .80, y + 1.90, y + 2.02, d0, d0 + .84, srgb(30, 90, 180))
    for s in (-1, 1): a, b = sorted((u + s * .02, u + s * .74)); w.b("PAINT", a, b, y + .22, y + 1.80, d0 + .80, d0 + .84, OFFW, bottom=True); S("ICE", w.r(a + .04, b - .04, y + .30, y + 1.72, d0 + .845)); w.b("METAL", u + s * .07 - .015, u + s * .07 + .015, y + .85, y + 1.25, d0 + .845, d0 + .90, CHROME)
    solid(w, u - .78, u + .78, y, y + 2.0, d0, d0 + .84, "PROP")


def propane_cage(w, u, y, d0=.06):
    w.b("METAL", u - .62, u + .62, y, y + .10, d0, d0 + .70, CHAR); w.b("METAL", u - .62, u + .62, y + 1.60, y + 1.66, d0, d0 + .72, GALV, bottom=True); S("PROPANE", w.r(u - .58, u + .58, y + .12, y + 1.58, d0 + .30))
    for k in range(7): x = u - .61 + k * 1.20 / 6; w.b("METAL", x, x + .025, y + .10, y + 1.60, d0 + .67, d0 + .695, GALV, top=False)
    for v in (.55, 1.05): w.b("METAL", u - .62, u + .62, y + v, y + v + .03, d0 + .66, d0 + .70, GALV, ends=False, bottom=True)
    for s in (-1, 1): skin("METAL", [w.p(u + s * .62, y + .1, d0), w.p(u + s * .62, y + .1, d0 + .68), w.p(u + s * .62, y + 1.6, d0 + .68), w.p(u + s * .62, y + 1.6, d0)], GALV, sc(w.u, s))
    solid(w, u - .62, u + .62, y, y + 1.66, d0, d0 + .72, "PROP")


def trash_can(x, z, y, col):
    cyl("PAINT", (x, y, z), (x, y + .86, z), .27, .29, 12, col, False); cyl("PAINT", (x, y + .86, z), (x, y + .94, z), .31, .31, 12, DARK, False); cyl("PAINT", (x, y + .94, z), (x, y + 1.08, z), .31, .10, 12, DARK); mark("PROP", (x, y + .54, z), AXES, (.6, 1.08, .6))


def air_station(x, z, t):
    """Air and water machine on its plinth, with a coiled hose."""
    y = ly(x, z); R = yaw(t); P = lambda a, h, b: comb((x, y + h, z), (a, R[0]), (b, R[2])); box("CONC", P(0, .06, 0), (.9, .16, .7), OFFW, R); box("PAINT", P(0, .78, 0), (.56, 1.28, .40), srgb(200, 40, 40), R); S("AIR", [P(-.25, .55, .204), P(.25, .55, .204), P(.25, 1.36, .204), P(-.25, 1.36, .204)])
    tube("RUBBER", [P(.30 + .03 * math.sin(k), .85 + .16 * math.sin(k * .785), .05 + .16 * math.cos(k * .785)) for k in range(17)], .014, 5, BLACK); mark("PROP", P(0, .7, 0), R, (.6, 1.4, .5))

# ------------------------------------------------------------------------------------------------ parts shared by the three sites
def ring_walls(ring):
    """Every surveyed edge as a wall seen from outside (the county rings run NE, NW, SW, SE)."""
    return [Wall(ring[i], ring[(i + 1) % len(ring)]) for i in range(len(ring))]


def parapet(w, top, h, face, col, m=(1, 1)):
    """Roof-edge fascia board with a drip, coping and the inner upstand."""
    part("Building"); a = top - h; w.sweep("PAINT", (0, a), (.06, a), OFFW, m); w.sweep(face, (.06, a), (.06, top - .05), col, m); w.sweep("METAL", (.06, top - .05), (.06, top), GALV, m); w.sweep("METAL", (.06, top), (-.20, top), GALV, m)
    skin("PAINT", [w.p(.2, top - .24, -.20), w.p(w.L - .2, top - .24, -.20), w.p(w.L - .2, top, -.20), w.p(.2, top, -.20)], tint(OFFW, .8), sc(w.n, -1))


def found(ws, top):
    """Buried concrete foundation under a run of walls."""
    part("Building")
    for w in ws: T("CONC", w.r(0, w.L, BASE, top), STEELG, w.n, tr=(0, 1))


def sign_band(w, u0, u1, v0, v1, d, top, low=None, split=.0):
    """Shallow lit sign box along a facade; low: second colour for the bottom strip."""
    part("Signs"); m = v0 + (v1 - v0) * split
    if low: w.b(low, u0, u1, v0, m, 0, d + .03, bottom=True)
    w.b(top, u0, u1, m, v1, 0, d, bottom=not low)


def letters(region, w, um, v0, h, d, sub=(0, 0, 1, 1)):
    x, y, a, b = REG[region]; W = h * a * (sub[2] - sub[0]) / (b * (sub[3] - sub[1])); S(region, w.r(um - W / 2, um + W / 2, v0, v0 + h, d), sub=sub)


def window_signs(w, items, F):
    """Posters and a neon OPEN sign just inside the glass. items: (region, u, v above floor, height)."""
    part("Signs")
    for reg, u, v, h in items: x, y, a, b = REG[reg]; W = h * a / b; S(reg, w.r(u - W / 2, u + W / 2, F + v, F + v + h, -.094))


def inside(X0, X1, Z0, Z1):
    """The four room walls with d running into the room: north, east, south, west."""
    return Wall((X0, Z0), (X1, Z0)), Wall((X1, Z0), (X1, Z1)), Wall((X1, Z1), (X0, Z1)), Wall((X0, Z1), (X0, Z0))


def kiosk(x0, x1, z0, z1, band, col, door_e=True):
    """Glazed cashier booth between the islands, under a low flat roof with a deep fascia."""
    ring = [(x1, z0), (x0, z0), (x0, z1), (x1, z1)]; F = max(dem(*p) for p in ring) + LOT + .07; C = F + 2.40; h = F + 2.12; v = F + 2.36; top = F + 2.96; ws = Nw, Ww, Sw, Ew = ring_walls(ring); lo = min(dem(*p) for p in ring) - .05; found(ws, lo); a = F + .92; L = Ew.L
    facade(Sw, lo, v, [(.25, Sw.L - .25, a, h, "win", 2)], "PANEL", OFFW, F, C); facade(Nw, lo, v, [(.25, Nw.L - .25, a, h, "win", 2)], "PANEL", OFFW, F, C)
    for w in (Ew, Ww): facade(w, lo, v, [(.25, 2.15, a, h, "win", 2), (2.55, 3.5, F, h, "door", 1)] if (w is Ew) == door_e else [(.25, L - .25, a, h, "win", 3)], "PANEL", OFFW, F, C)
    part("Building"); o = .26
    for w in ws: w.sweep("SOFFIT", (0, v), (o, v), OFFW); w.sweep(band, (o, v), (o, top - .06), col); w.sweep("METAL", (o, top - .06), (o, top), GALV); w.sweep("METAL", (o, top), (-.15, top), GALV)
    T("ROOF", [(p[0], top - .05, p[1]) for p in ring], WHITE, UP); X0, X1, Z0, Z1 = x0 + T_W, x1 - T_W, z0 + T_W, z1 - T_W; room(X0, X1, Z0, Z1, F, C, [((x0 + x1) / 2, z) for z in (z0 + 1.2, z1 - 1.2)])
    counter(inside(X0, X1, Z0, Z1)[0], .12, X1 - X0 - .12, F); window_signs(Sw, [("OPEN", Sw.L * .28, 1.55, .24), ("POST1", Sw.L * .74, 1.0, .62)], F); window_signs(Ew if not door_e else Ww, [("POST0", 1.0, 1.0, .62), ("POST2", 3.2, 1.0, .62)], F)
    mark("FLOOR", ((x0 + x1) / 2, top - .15, (z0 + z1) / 2), AXES, (x1 - x0, .2, z1 - z0)); return F, top


def hedge(x0, x1, z0, z1, h, col=GREEN):
    """Clipped hedge: one box of foliage following the ground at its ends."""
    a, b = dem((x0 + x1) / 2, z0), dem((x0 + x1) / 2, z1); y = lambda z: LOT + (a if z == z0 else b); P = lambda x, z, k: (x, y(z) + k, z); i = .07
    for q, o in (([P(x0, z0, 0), P(x0, z1, 0), P(x0 + i, z1, h), P(x0 + i, z0, h)], (-1, 0, 0)), ([P(x1, z0, 0), P(x1, z1, 0), P(x1 - i, z1, h), P(x1 - i, z0, h)], (1, 0, 0)), ([P(x0, z0, 0), P(x1, z0, 0), P(x1 - i, z0, h), P(x0 + i, z0, h)], (0, 0, -1)), ([P(x0, z1, 0), P(x1, z1, 0), P(x1 - i, z1, h), P(x0 + i, z1, h)], (0, 0, 1)), ([P(x0 + i, z0, h), P(x1 - i, z0, h), P(x1 - i, z1, h), P(x0 + i, z1, h)], UP)): T("BARK", q, col, o)
    mark("PROP", ((x0 + x1) / 2, (a + b) / 2 + LOT + h / 2, (z0 + z1) / 2), AXES, (x1 - x0, h, z1 - z0))


def propane_tank(x, z, t):
    """White bulk tank on saddles with a dispenser cabinet and two posts."""
    R = yaw(t); y = ly(x, z); P = lambda a, h, b=0.0: comb((x, y + h, z), (a, R[0]), (b, R[2])); tube("PAINT", [P(a, 1.0) for a in (-1.55, -1.42, -1.1, 1.1, 1.42, 1.55)], [.12, .36, .50, .50, .36, .12], 12, OFFW, True)
    for s in (-.8, .8): box("CONC", P(s, .28), (.28, .62, .9), OFFW, R)
    box("PAINT", P(0, 1.56), (.34, .16, .22), DARK, R); box("PAINT", P(1.15, .75, .80), (.60, 1.3, .34), OFFW, R); S("PROPANE", [P(.90, .25, .974), P(1.40, .25, .974), P(1.40, 1.3, .974), P(.90, 1.3, .974)]); mark("PROP", P(0, .8, .2), R, (3.1, 1.6, 1.5))


def dumpster(x, z, t, col):
    R = yaw(t); y = ly(x, z); P = lambda a, h, b=0.0: comb((x, y + h, z), (a, R[0]), (b, R[2])); box("PAINT", P(0, .66), (1.7, 1.1, 1.15), col, R)
    for s in (-1, 1): box("PAINT", P(s * .43, 1.24), (.84, .06, 1.2), DARK, R, ""); box("METAL", P(s * .87, .8), (.06, .14, .7), tint(col, .7), R, "")
    mark("PROP", P(0, .65), R, (1.8, 1.3, 1.2))


def enclosure(x0, x1, z0, z1, h, col, roof=None):
    """Block trash enclosure with slatted gates on the south side."""
    ring = [(x1, z0), (x0, z0), (x0, z1), (x1, z1)]; y = max(dem(*p) for p in ring) + LOT; ws = ring_walls(ring); found(ws, y - .35); part("Props")
    for w in (ws[0], ws[1], ws[3]): w.b("CMU", 0, w.L, y - .35, y + h, -.18, 0, col, back=True); solid(w, 0, w.L, y - .3, y + h, -.18, 0)
    w = ws[2]; w.b("PAINT", .12, w.L / 2 - .02, y + .08, y + h - .1, -.08, -.03, S_GREY, back=True); w.b("PAINT", w.L / 2 + .02, w.L - .12, y + .08, y + h - .1, -.08, -.03, S_GREY, back=True)
    for k in (.3, .75): w.b("METAL", .12, w.L - .12, y + h * k, y + h * k + .06, -.03, 0, GALV, bottom=True)
    solid(w, 0, w.L, y, y + h, -.1, 0)
    if roof: box("DECK", ((x0 + x1) / 2, y + h + .42, (z0 + z1) / 2), (x1 - x0 + .3, .10, z1 - z0 + .3), roof, skip=""); [beam("METAL", (x, y + h - .05, z), (x, y + h + .40, z), .08, .08, GALV) for x in (x0 + .1, x1 - .1) for z in (z0 + .1, z1 - .1)]


def vacuum(x, z, t):
    """Coin vacuum: blue cabinet, stainless canister with a dome, hose thrown over a boom and back to its holder."""
    y = ly(x, z) + .13; R = yaw(t); P = lambda a, h, b=0.0: comb((x, y + h, z), (a, R[0]), (b, R[2])); box("PAINT", P(0, .60), (.56, 1.20, .48), A_BLUE, R); S("VAC", [P(-.25, .10, .244), P(.25, .10, .244), P(.25, 1.16, .244), P(-.25, 1.16, .244)])
    tube("STEEL", [P(0, h) for h in (1.20, 1.72, 1.90, 1.97)], [.25, .25, .18, .03], 12, CHROME); tube("METAL", [P(.20, 1.5, -.2), P(.20, 2.35, -.2), P(.20, 2.45, .0), P(.20, 2.40, .55)], .022, 5, GALV)
    tube("RUBBER", [P(.26, 1.35, .10), P(.42, 1.7, .25), P(.20, 2.38, .55), P(.30, 1.5, .70), P(.38, .5, .62), P(.44, .22, .40), P(.42, .62, .20), P(.33, .98, .14)], .030, 6, srgb(30, 70, 150)); cyl("PAINT", P(.33, .98, .14), P(.33, 1.24, .14), .035, .05, 6, BLACK); mark("PROP", P(.05, .95), R, (.8, 1.9, .7))


def apron(x0, x1, z0, z1, F):
    """Raised walk in front of a store door, level with its floor."""
    part("Building"); T("CONC", [(x0, F - .012, z1), (x1, F - .012, z1), (x1, F - .012, z0), (x0, F - .012, z0)], OFFW, UP, tr=(0, 1))
    for a, b, o in (((x0, z0), (x1, z0), (0, 0, -1)), ((x1, z0), (x1, z1), (1, 0, 0)), ((x1, z1), (x0, z1), (0, 0, 1)), ((x0, z1), (x0, z0), (-1, 0, 0))): T("CONC", [(a[0], min(dem(*a), dem(*b)) - .2, a[1]), (b[0], min(dem(*a), dem(*b)) - .2, b[1]), (b[0], F - .012, b[1]), (a[0], F - .012, a[1])], tint(OFFW, .9), o, tr=(0, 1))
    mark("FLOOR", ((x0 + x1) / 2, F - .162, (z0 + z1) / 2), AXES, (x1 - x0, .30, z1 - z0))


def lot(pads=()):
    """Draped asphalt over the taxlot, concrete pads on top, buried skirt round the outline, tilted floor colliders."""
    s = SITES[SITE]; part("Forecourt"); P = s["lot"]; m = (sum(p[0] for p in P) / len(P), sum(p[1] for p in P) / len(P))
    for q in s["pieces"]: drape("ASPH", q, LOT)
    for q in pads: drape("PADS", q, LOT + .006, OFFW)
    for a, b in zip(P, P[1:] + P[:1]):
        t = [0.0, 1.0]                                 # break the skirt where the DEM breaks
        for ax, o, st in ((0, _rt["xmin"] - OX, _DX), (1, -_rt["ymin"] - OZ, _DZ)):
            if abs(b[ax] - a[ax]) > .5: t += [(v - a[ax]) / (b[ax] - a[ax]) for v in lines(min(a[ax], b[ax]), max(a[ax], b[ax]), o, st)]
        t.sort(); q = [(a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k) for k in t]; out = (-(b[1] - a[1]), 0, b[0] - a[0])
        if out[0] * (a[0] - m[0]) + out[2] * (a[1] - m[1]) < 0: out = sc(out, -1)
        for c, d in zip(q, q[1:]): T("CONC", [(c[0], BASE, c[1]), (d[0], BASE, d[1]), (d[0], ly(*d), d[1]), (c[0], ly(*c), c[1])], STEELG, out, tr=(0, 1))
    for r in s["tiles"]: slab(*r, LOT)


# ------------------------------------------------------------------------------------------------ Astro: self-serve wash
def wash_bays(NW, NE, SE, SW, top, sof):
    """Two bays, an equipment room and two more bays, open to both sides. Pier spacing read off the Winter 2024 ortho."""
    Ww, Ew = Wall(NW, SW), Wall(SE, NE); L = Ww.L; cut = [.16, 5.10, 9.75, 13.20, 18.45, L - .16]; ys = [dem(*p) for p in (NW, NE, SE, SW)]; lo = min(ys) - .10; hi = max(ys) + LOT; found(ring_walls([NE, NW, SW, SE]), lo); part("Building")
    fascia([Wall(SW, SE), Ew, Wall(NE, NW), Ww], sof, top, ((0, 0),) * 4, "*blue"); part("Building"); T("SOFFIT", [(p[0], sof, p[1]) for p in (NW, NE, SE, SW)], WHITE, (0, -1, 0)); m = lambda a, b, y: ((a[0] + b[0]) / 2, y, (a[1] + b[1]) / 2)
    i = .30; e = top - .42; r = top - .10; q = [(NW[0] + i, e, NW[1] + i), (NE[0] - i, e, NE[1] + i), (SE[0] - i, e, SE[1] - i), (SW[0] + i, e, SW[1] - i)]; n, s = m((q[0][0], q[0][2]), (q[1][0], q[1][2]), r), m((q[2][0], q[2][2]), (q[3][0], q[3][2]), r)      # low gable, as on the ortho
    T("ROOF", [q[0], q[3], s, n], WHITE, UP); T("ROOF", [q[1], n, s, q[2]], WHITE, UP); T("ROOF", [q[0], n, q[1]], WHITE, (0, 0, -1)); T("ROOF", [q[3], q[2], s], WHITE, (0, 0, 1)); roof_vents(((1.0, -12.0), (3.6, -13.6)), top - .35)
    part("WashBays"); drape("PADS", [NW, NE, SE, SW], LOT + .012, OFFW); faces = []
    for k, s in enumerate(cut):
        a, b = Ww.p(s, 0), Ew.p(Ew.L - s, 0); a, b = (a[0], a[2]), (b[0], b[2]); fs = Wall(a, b), Wall(b, a); faces.append(fs)
        for w in fs:                                   # blue block up to the splash line, a red stripe, white block above
            w.q("CMU", .1, w.L - .1, lo, hi + 1.10, .10, A_BLUE); w.q("PAINT", .1, w.L - .1, hi + 1.10, hi + 1.24, .10, A_RED); w.q("CMU", .1, w.L - .1, hi + 1.24, sof, .10, OFFW)
        for u in (.16, fs[0].L - .16): c = fs[0].p(u, (lo + sof) / 2); box("PAINT", c, (.32, sof - lo, .32), OFFW, skip="bt"); box("PAINT", (c[0], hi + .5, c[2]), (.35, 1.2, .35), A_BLUE)
        solid(fs[0], 0, fs[0].L, lo, sof, -.12, .12)
    for w, back in ((Ww, False), (Ew, True)):          # equipment room between the two pairs
        a, b = (cut[2] + .1, cut[3] - .1) if not back else (w.L - cut[3] + .1, w.L - cut[2] - .1); w.q("CMU", a, b, lo, sof, -.30, OFFW); w.b("PAINT", a + .5, a + 1.45, hi, hi + 2.1, -.30, -.25, A_BLUE); w.b("METAL", a + .58, a + .62, hi + .95, hi + 1.1, -.25, -.18, CHROME); solid(w, a, b, lo, sof, -.5, -.3)
        S("ATM", w.r(a + 1.75, a + 2.35, hi + .75, hi + 1.59, -.16)); w.b("STEEL", a + 1.70, a + 2.40, hi + .70, hi + 1.64, -.30, -.165, CHROME, bottom=True); S("GRILLE", w.r(a + 1.7, a + 2.4, hi + 2.1, hi + 2.6, -.296))
    num = 0
    for k in (0, 1, 3, 4):
        w = faces[k + 1][1]; wl = w.L; mid = (cut[k] + cut[k + 1]) / 2; c = Ww.p(mid, 0, -wl / 2); y = ly(c[0], c[2]); d = .10     # equipment hangs on the south wall of each bay
        w.b("STEEL", wl / 2 - .36, wl / 2 + .36, y + .72, y + 1.96, d, d + .14, CHROME, bottom=True); S("MENU", w.r(wl / 2 - .33, wl / 2 + .33, y + .75, y + 1.93, d + .144)); S("RULES", w.r(wl / 2 + .7, wl / 2 + 1.3, y + 1.15, y + 2.05, d + .006))
        for j, (u, col) in enumerate(((wl / 2 - .9, A_RED), (wl / 2 - 1.5, A_BLUE))):      # pressure gun and foam brush on swivel booms
            a = (c[0] + (.5 if j else -.5), sof, c[2]); t = comb(w.p(u - .1, sof - .16, .9)); tube("METAL", [a, (a[0], sof - .16, a[2]), t], .024, 5, GALV); w.b("PAINT", u - .07, u + .07, y + .85, y + 1.15, d, d + .12, BLACK, bottom=True)
            g = lambda da, v, e: w.p(u + da, y + v, d + e); tube("RUBBER", [t, comb(t, (-.5, UP)), g(-.05, 1.4, .55), g(.05, .45, .34), g(.10, .35, .22), g(.02, .9, .10)], .016, 4, BLACK); tube("METAL", [g(0, .9, .10), g(0, 1.72, .09)], .014, 4, CHROME)
            box("PAINT", g(0, 1.80, .09), (.09, .20, .09), col, skip="") if j == 0 else box("BARK", g(0, 1.80, .10), (.30, .12, .12), col, skip="")
        for s in (-1, 1): q = comb(c, (s * 2.3, sub(Ew.n, (0, 0, 0)))); box("METAL", (q[0], sof - .04, q[2]), (.20, .08, 1.9), OFFW, skip="tb"); E("led", [(q[0] + a * .1, sof - .078, q[2] + b * .95) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))], (0, -1, 0))
        decal("GRILLE", c[0], c[2], 2.6, .42)
        for f, u in ((Ww, mid), (Ew, Ew.L - mid)): S("BAYS", f.r(u - .30, u + .30, sof - .56, sof + .04, .012), sub=(num / 4, 0, (num + 1) / 4, 1)); skin("PAINT", f.r(u - .30, u + .30, sof - .56, sof + .04, -.03), A_NAVY, sc(f.n, -1)); skin("PAINT", [f.p(u - .30, sof - .56, .012), f.p(u + .30, sof - .56, .012), f.p(u + .30, sof - .56, -.03), f.p(u - .30, sof - .56, -.03)], A_NAVY, (0, -1, 0))
        num += 1
    part("Signs"); h = top - sof
    for f in (Ww, Ew): letters("WASH", f, f.L / 2, sof + .36 * h, h * .52, .003)
    c = m(NW, SE, top - .3); mark("FLOOR", c, AXES, (NE[0] - NW[0] - .4, .3, L - .4))


def astro():
    q, mx, av = footprint(0); b, bm, ba = footprint(1); NW = (q[3][0] + (q[4][0] - q[3][0]) * (q[0][1] - q[3][1]) / (q[4][1] - q[3][1]), q[0][1]); TOP = dem(3.4, 11.5) + mx; SOF = TOP - .98
    lot(([(9.7, 1.3), (25.3, 1.3), (25.3, 20.7), (9.7, 22.4)],))
    canopy([q[4], q[5], q[0], NW], SOF, TOP, [(x, z) for x in (.09, .36, .64, .91) for z in (.15, .5, .85)], (.185, .745), (.11, .415, .60, .91), ((0, 0), (1, 0), (0, 0), (0, 1)), ((0, .5), (1, .5)))
    part("Pumps"); n = island(-1.8, 10.9, 13.2, "z", (-3.7, 3.7), (-4.8, 4.8), 1, SOF); island(8.75, 10.9, 13.2, "z", (-3.7, 3.7), (-4.8, 4.8), n, SOF); kiosk(1.6, 5.4, 8.6, 13.2, "*cred", WHITE)
    t = dem(1.6, -9.2) + 4.30; wash_bays(q[3], q[2], (q[1][0], q[0][1] - .06), (NW[0], q[0][1] - .06), t, t - .95)
    # --- convenience booth on the surveyed 4.5 x 6.8 m outline, its glass facing the pumps
    ws = Nw, Ww, Sw, Ew = ring_walls(b); F = max(dem(*p) for p in b) + LOT + .06; lo = min(dem(*p) for p in b) - .1; PAR = dem(27.7, 3.7) + bm + .12; top = PAR - .42; C = F + 2.50; h = F + 2.16; found(ws, lo)
    facade(Ww, lo, top, [(.35, 2.65, F + .5, h, "win", 2), (3.0, 4.85, F, h, "door", 2), (5.2, 6.5, F + .5, h, "win", 1)], "STUCCO", OFFW, F, C); facade(Sw, lo, top, [(.6, 2.6, F + .9, h, "win", 2)], "STUCCO", OFFW, F, C); facade(Nw, lo, top, [(.8, 1.75, F, F + 2.05, "steel", 1)], "STUCCO", OFFW, F, C); facade(Ew, lo, top, [], "CMU", OFFW, F, C)
    for w in ws: parapet(w, PAR, .42, "PANEL", A_RED); part("Building"); [w.b("PAINT", a, c, lo, F + .32, 0, .03, A_BLUE, ends=w is Ww) for a, c in (((0, w.L),) if w is not Ww else ((0, 2.95), (4.9, w.L)))]
    sign_band(Ww, .12, Ww.L - .12, F + 2.24, PAR - .04, .13, "*cred", "*blue", .12); k = F + 2.24 + .12 * (PAR - F - 2.28); letters("STORE", Ww, Ww.L / 2, k + .03, min(PAR - .07 - k, .85), .136); part("Building"); yr = PAR - .24; T("ROOF", [(p[0], yr, p[1]) for p in b], srgb(120, 122, 126), UP); hvac(27.9, 2.6, yr, 1.1, .9, .42); roof_vents(((26.6, 5.6),), yr)
    window_signs(Ww, [("OPEN", 1.0, 1.55, .24), ("POST0", 2.05, .75, .62), ("POST2", 5.85, .8, .66)], F); X0, X1, Z0, Z1 = b[1][0] + T_W, b[0][0] - T_W, b[0][1] + T_W, b[2][1] - T_W; room(X0, X1, Z0, Z1, F, C, [(x, z) for x in (26.6, 28.8) for z in (1.9, 5.2)]); iN, iE, iS, iW = inside(X0, X1, Z0, Z1); counter(iN, .9, 3.9, F); coolers(iE, 1.85, 6, F, .74); gondola(27.25, 4.75, 2.3, "z", F)
    part("Forecourt"); drape("PADS", rect(b[1][0] - 1.1, b[1][0], b[0][1], b[2][1]), LOT + .03, OFFW); part("Props"); [bollard(b[1][0] - .85, z, sleeve=A_RED, top=OFFW) for z in (.7, 2.6, 5.7, 7.0)]; trash_can(24.9, 5.5, ly(24.9, 5.5) + .03, A_BLUE); ice_box(Sw, 3.4, ly(28.7, 7.5))
    mark("FLOOR", (27.68, yr - .1, 3.7), AXES, (4.4, .2, 6.7))
    # --- vacuum islands
    part("Props"); y = ly(11.1, -7.8); box("CONC", (11.1, y + .02, -7.8), (5.2, .22, 1.10), OFFW); box("PAINT", (11.1, y + 2.62, -7.8), (4.6, .10, .9), A_BLUE, skip=""); [beam("METAL", (x, y + .1, -7.8), (x, y + 2.6, -7.8), .10, .10, OFFW) for x in (9.0, 13.2)]; E("led", [(9.2, y + 2.565, -7.7), (13.0, y + 2.565, -7.7), (13.0, y + 2.565, -7.9), (9.2, y + 2.565, -7.9)], (0, -1, 0))
    for x, k in ((9.9, 0), (12.3, math.pi)): vacuum(x, -7.8, k)
    mark("PROP", (11.1, y + .05, -7.8), AXES, (5.2, .2, 1.1))
    for z in (-11.7, -5.5): vacuum(22.6, z, -math.pi / 2); bollard(22.0, z - .8, sleeve=A_RED, top=OFFW); bollard(22.0, z + .8, sleeve=A_RED, top=OFFW)
    dumpster(22.2, -1.9, math.pi / 2, srgb(52, 84, 70)); air_station(23.0, -15.5, -math.pi / 2)
    # --- beds and hedges along both streets, the propane corner, the pylon bed
    part("Forecourt")
    planter(rect(23.3, 25.05, -26.9, -.7), [(24.3, -25.4 + 3.1 * k, .62, .62 + .1 * (k % 3), (GREEN, GREEN2)[k % 2]) for k in range(8)]); planter(rect(-5.5, 23.1, -26.95, -25.7), [(-4.2 + 3.7 * k, -26.3, .60, .80 + .12 * (k % 3), (GREEN2, GREEN)[k % 2]) for k in range(8)])
    planter([(-11.8, -15.6), (-9.2, -16.2), (-8.3, -15.2), (-8.3, -1.2), (-9.0, .2), (-11.9, .3)], [(-10.3, -14.4 + 2.35 * k, .78, .70 + .12 * (k % 2), (GREEN, GREEN2)[k % 2]) for k in range(6)]); planter([(-12.0, 10.0), (-9.8, 10.0), (-9.3, 15.0), (-7.0, 20.6), (-6.2, 24.1), (-7.1, 24.2), (-12.0, 19.7)], [(-7.6, 22.3, .55, .5, GREEN2), (-11.3, 19.3, .5, .5, GREEN)]); hedge(-11.9, -10.5, 10.2, 15.6, .95)
    planter([(-5.6, 21.4), (12.6, 21.4), (12.6, 22.1), (-5.6, 24.1)], [(x, 22.35 - .05 * x, .62 - .012 * max(x, 0), h, c) for x, h, c in ((-4.4, .85, GREEN), (-2.7, .95, GREEN), (-1.0, .80, GREEN2), (.8, .92, GREEN), (2.7, .70, GREEN2), (5.2, .55, GREEN2), (7.4, .50, GREEN), (9.4, .52, GREEN2), (11.4, .48, GREEN))])
    planter([(28.7, 9.6), (31.05, 9.6), (31.0, 20.05), (28.9, 20.25)], [(30.2, 11.0, .65, .7, GREEN2), (29.5, 12.8, .5, .45, srgb(150, 70, 74)), (30.4, 14.3, .55, .5, GREEN), (29.4, 15.6, .36, .3, srgb(150, 70, 74))]); part("Props"); propane_tank(-9.9, 18.3, -1.0)
    pylon(29.9, 18.1, (0, 0, -1.0), 2.35, .2, 6.5, 1.20)
    part("Forecourt"); lids([(16.1, 3.6, .42), (16.4, 6.7, .42), (16.1, 10.2, .42), (19.8, 6.5, .30), (-9.0, 2.6, .30), (-8.7, 6.0, .34)]); [stripe(17.5 + 2.8 * k, -25.4, 17.5 + 2.8 * k, -21.4) for k in range(3)]; part("Props"); light_pole(22.6, -20.5, -math.pi / 2, 5.6)
    for z in (-3.2, 1.9): part("Props"); bollard(7.0, z - .4, sleeve=A_RED, top=OFFW)
    return {"canopy_top": TOP, "shapes": (q, b)}


# ------------------------------------------------------------------------------------------------ Chevron
def chevron():
    q, mx, av = footprint(0); b, bm, ba = footprint(1); NE, NW, SW, SE = q; TOP = dem(-.7, 5.4) + mx; SOF = TOP - 1.05
    lot((rect(9.2, 12.1, -13.0, 9.3), rect(-6.2, 4.7, -2.1, 12.9)))
    canopy([SW, SE, NE, NW], SOF, TOP, [(x, z) for x in (.10, .37, .63, .90) for z in (.08, .29, .5, .71, .92)], (.205, .724), (.153, .505, .847), ((1, 0), (1, 0), (1, 0), (0, 1)), ((0, .5), (1, .5), (2, .5)))
    part("Pumps"); n = island(-4.95, 5.35, 11.0, "z", (-3.0, 3.0), (-4.3, 4.3), 1, SOF, W=1.16); island(3.5, 5.35, 11.0, "z", (-3.0, 3.0), (-4.3, 4.3), n, SOF, W=1.16); kiosk(-1.78, .32, 3.0, 7.6, "*cblue", WHITE)
    part("Props"); [bollard(x, z, sides=10) for x in (-1.4, -.06) for z in (2.35, 8.25)]; part("Building"); hvac(-.73, 6.2, max(dem(x, z) for x in (-1.78, .32) for z in (3.0, 7.6)) + LOT + .07 + 2.91, .9, .8, .4)
    # --- ExtraMile on the survey's 6 x 4 m building at the back of the lot, glass front to the south
    ws = Nw, Ww, Sw, Ew = ring_walls(b); F = max(dem(*p) for p in b) + LOT + .08; lo = min(dem(*p) for p in b) - .1; PAR = dem(-11.1, -13) + (ba + bm) / 2; top = PAR - .40; C = F + 2.50; h = F + 2.20; found(ws, lo)
    facade(Sw, lo, top, [(.25, 1.45, F + .35, h, "win", 1), (1.65, 3.45, F, h, "door", 2), (3.65, 5.7, F + .35, h, "win", 2)], "STUCCO", OFFW, F, C); facade(Ew, lo, top, [(.35, 1.75, F + .9, h, "win", 1), (2.6, 3.5, F, F + 2.05, "steel", 1)], "STUCCO", OFFW, F, C); facade(Ww, lo, top, [], "CMU", OFFW, F, C); facade(Nw, lo, top, [], "CMU", OFFW, F, C)
    for w in ws: parapet(w, PAR, .40, "PANEL", OFFW)
    sign_band(Sw, .10, Sw.L - .10, F + 2.26, PAR - .06, .13, "*cblue", "*cred", .09); k = F + 2.26 + .09 * (PAR - F - 2.32); letters("STORE", Sw, Sw.L / 2, k + .03, PAR - .09 - k, .136); sign_band(Ew, .10, Ew.L - .10, F + 2.26, PAR - .06, .13, "*cblue", "*cred", .09)
    part("Building"); yr = PAR - .24; T("ROOF", [(p[0], yr, p[1]) for p in b], srgb(190, 160, 140), UP); hvac(-12.4, -13.1, yr, 1.2, 1.0, .46); roof_vents(((-9.6, -12.2), (-10.4, -14.0)), yr); mark("FLOOR", (-11.12, yr - .1, -12.96), AXES, (5.9, .2, 3.9))
    window_signs(Sw, [("OPEN", .85, 1.62, .24), ("POST0", .85, .6, .72), ("POST2", 4.2, .6, .76), ("POST3", 5.2, .75, .66)], F); X0, X1, Z0, Z1 = b[1][0] + T_W, b[0][0] - T_W, b[0][1] + T_W, b[2][1] - T_W; room(X0, X1, Z0, Z1, F, C, [(x, -12.9) for x in (-13.1, -11.1, -9.1)]); iN, iE, iS, iW = inside(X0, X1, Z0, Z1); coolers(iN, .12, 7, F, .74); counter(iE, .95, 3.4, F); gondola(-12.2, -12.45, 1.8, "x", F); coffee_bar(iW, .75, 2.4, F)
    apron(b[1][0] - .05, b[0][0] + .3, b[2][1], b[2][1] + 1.25, F); part("Props"); z = b[2][1] + 1.0; [bollard(x, z, F) for x in (-13.9, -12.75, -10.2, -8.4)]; trash_can(-10.3, b[2][1] + .45, F, C_BLUE)
    enclosure(-5.5, -2.1, -14.3, -11.0, 1.8, OFFW)
    part("Building"); o = (-8.9, yr, -14.1); d = unit((.35, .55, .76)); s = unit(cross(UP, d)); t = cross(d, s); c = (o[0], yr + .95, o[2]); tube("METAL", [o, comb(c, (-.03, d))], .04, 6, GALV)      # the white satellite dish on the roof in the photograph
    P = [comb(c, (r * math.cos(math.pi * k / 8), s), (r * math.sin(math.pi * k / 8), t), (h, d)) for r, h in ((.58, .16), (.34, .05)) for k in range(16)] + [c]; f = [(k, (k + 1) % 16, 16 + (k + 1) % 16, 16 + k) for k in range(16)] + [(16 + k, 16 + (k + 1) % 16, 32) for k in range(16)]
    for v, flip in ((0, 1), (-.03, -1)): emit("TrimInterior", [comb(p, (v, d)) for p in P], [(.1, 1 - (ROWS["PAINT"][0] + 30) / N)] * 33, OFFW, [q[::flip] for q in f], True)
    beam("METAL", comb(c, (-.45, t), (.10, d)), comb(c, (.55, d)), .03, .03, GALV); box("PAINT", comb(c, (.57, d)), (.10, .10, .12), DARK, skip="")
    part("Props"); propane_cage(Wall((-5.5, -14.3), (-5.5, -11.0)), 1.7, ly(-5.9, -12.6))
    for w, u in ((Sw, .09), (Sw, Sw.L - .09), (Nw, .3), (Nw, Nw.L - .3)): part("Building"); tube("METAL", [w.p(u, top, .07), w.p(u, lo + .2, .07)], .035, 6, SILVER)          # downspouts
    for u, hh in ((1.0, .9), (1.7, .55)): Ww.b("METAL", u, u + .5, F + .7, F + .7 + hh, 0, .18, STEELG, bottom=True)                                                  # meter and panel
    for u in (1.55, 3.55): Sw.b("METAL", u - .05, u + .05, F + 1.9, F + 2.14, 0, .10, DARK, bottom=True); Sw.q("*warm", u - .035, u + .035, F + 1.93, F + 2.11, .102)     # wall lights by the door
    # --- air and water, beds, pylon
    air_station(-12.1, -3.6, math.pi / 2); y = ly(-12.1, -2.4); box("CONC", (-12.1, y + .06, -2.4), (.7, .16, .9), OFFW); box("PAINT", (-12.1, y + .80, -2.4), (.38, 1.34, .56), C_BLUE); S("WATER", [(-11.906, y + .25, -2.14), (-11.906, y + .25, -2.66), (-11.906, y + 1.42, -2.66), (-11.906, y + 1.42, -2.14)]); mark("PROP", (-12.1, y + .7, -2.4), AXES, (.5, 1.5, .7)); [bollard(-11.35, z) for z in (-4.4, -1.6)]
    part("Forecourt"); planter([(-14.9, -1.0), (-13.0, -1.0), (-12.6, 1.0), (-12.6, 10.6), (-13.2, 11.6), (-14.9, 11.6)], [(-13.8, .2 + 1.75 * k, .66, .62 + .12 * (k % 3), (GREEN, GREEN2)[k % 2]) for k in range(7)] + [(-13.1, 2.0 + 2.6 * k, .36, .32, (srgb(214, 84, 96), srgb(236, 196, 84))[k % 2]) for k in range(4)]); planter(rect(-14.95, -12.9, 11.75, 14.9), [(-13.3, 12.2, .30, .30, srgb(214, 84, 96)), (-13.3, 14.4, .32, .30, srgb(236, 196, 84)), (-14.6, 12.3, .3, .34, GREEN2), (-14.6, 14.5, .3, .34, GREEN), (-13.95, 12.1, .28, .3, srgb(236, 196, 84)), (-13.95, 14.55, .28, .3, srgb(214, 84, 96))])
    planter([(13.4, -5.0), (15.3, -5.0), (15.3, 1.6), (13.9, 1.0), (13.4, -.6)], [(14.5, -4.1 + 1.6 * k, .55, .5 + .1 * (k % 2), (GREEN2, GREEN)[k % 2]) for k in range(4)]); planter([(13.0, 12.4), (15.25, 11.0), (15.25, 14.85), (12.4, 14.85)], [(14.5, 12.5, .55, .55, GREEN), (13.5, 13.9, .5, .44, GREEN2), (14.7, 14.0, .42, .4, srgb(214, 84, 96)), (13.4, 13.0, .34, .32, srgb(236, 196, 84))]); planter([(5.9, -15.0), (9.0, -15.0), (9.0, -13.6), (5.9, -13.6)], [(6.6 + .9 * k, -14.3, .46, .5 + .1 * (k % 2), (GREEN, GREEN2)[k % 2]) for k in range(3)])
    pylon(-13.95, 13.3, (0, 0, -1.0), 2.05, .2, 6.1, 1.25, .34)
    for s in (1, -1): R = (0, 0, -s); hallmark(comb((-13.95, ly(-13.95, 13.3) + 5.24, 13.3), (.171, cross(R, UP))), R, UP, 1.25, .05)
    part("Forecourt"); lids([(10.5, -10.4, .30), (10.3, -4.7, .36), (10.5, -2.6, .22), (10.3, 1.9, .36), (10.5, 4.6, .42), (10.4, 7.4, .26), (-10.2, 9.3, .36)]); decal("ADA", -8.9, -7.1, 1.2, 1.2, (-1, 0)); [stripe(-13.2, z, -7.7, z) for z in (-9.3, -8.3, -5.6)]; [stripe(-13.0 + .78 * k, -9.25, -12.6 + .78 * k, -8.35) for k in range(7)]; stripe(.2, -14.6, .2, -9.8); stripe(3.0, -14.6, 3.0, -9.8); [wheel_stop(x, -14.6) for x in (1.6, 4.4)]
    part("Props"); light_pole(14.7, -14.6, 0.0, 5.6); light_pole(-14.5, -6.6, math.pi / 2, 5.6)
    w = Wall((-5.5, -15.1), (8.6, -15.1))
    for k in range(5): a = w.p(k * 3.4, 0); box("PAINT", (a[0], ly(a[0], a[2]) + .9, a[2]), (.10, 1.9, .10), srgb(126, 96, 72))                                       # cedar fence on the north line
    for k in range(46): u = .01 + k * .296; y = ly(w.p(u, 0)[0], -15.1) + .06; w.b("PAINT", u, u + .28, y, y + 1.72 + .03 * (k % 3 == 1), -.02, .02 + .012 * (k % 2), tint(srgb(150, 116, 86), (1.0, .9, 1.08, .95)[k * 7 % 4]), back=True)
    solid(w, 0, 13.6, ly(1.5, -15.1), ly(1.5, -15.1) + 1.85, -.05, .05, "PROP"); return {"canopy_top": TOP, "shapes": (q, b)}


# ------------------------------------------------------------------------------------------------ 76 and Rocket
def burnside76():
    q, mx, av = footprint(0); b, bm, ba = footprint(1); NE, NW, SW, SE = q; TOP = dem(0, -6.3) + mx; SOF = TOP - .98
    lot((rect(-6.2, 6.6, -22.8, -11.5), rect(-15.2, 15.1, -11.3, -1.4)))
    canopy([SW, SE, NE, NW], SOF, TOP, [(x, z) for x in (.05, .25, .49, .73, .95) for z in (.22, .78)], (.168, .427, .769), (.13, .37, .61, .852), ((1, 0), (0, 1), (0, 1), (1, 0)), ((0, .25), (2, .25), (3, .5)))
    part("Pumps"); n = 1
    for x in (-11.35, -4.02, 3.30, 10.68): n = island(x, -6.35, 8.5, "z", (-2.75, 2.75), (-1.55, 1.55), n, SOF, W=1.10)
    # --- Rocket: grey panel store, glass under two red stripes, the western half of the front raised for the name
    ws = Nw, Ww, Sw, Ew = ring_walls(b); F = max(dem(*p) for p in b) + LOT + .10; lo = min(dem(*p) for p in b) - .1; g = dem(-2, 17); PAR = g + ba - .02; HIGH = g + bm + .22; top = PAR - .24; C = F + 2.72; h = F + 2.35; a = F + .62; found(ws, lo)
    facade(Nw, lo, top, [(4.0, 6.5, a, h, "win", 2), (7.6, 9.6, F, h, "door", 2), (9.95, 11.6, a, h, "win", 1), (12.3, 15.9, a, h, "win", 3)], "PANEL", GREYP, F, C); facade(Ww, lo, top, [(.7, 3.6, a, h, "win", 2)], "PANEL", GREYP, F, C); facade(Sw, lo, top, [(11.6, 12.6, F, F + 2.1, "steel", 1)], "CMU", GREYP, F, C); facade(Ew, lo, top, [(3.4, 4.4, F, F + 2.1, "steel", 1)], "CMU", GREYP, F, C)
    for w in ws: parapet(w, PAR, .24, "PANEL", SILVER)
    part("Building"); u0, u1 = 7.3, Nw.L - .02; Nw.b("PANEL", u0, u1, PAR - .24, HIGH, -.22, .09, SILVER, back=True); Nw.b("METAL", u0 - .03, u1 + .03, HIGH, HIGH + .05, -.25, .12, O_76, bottom=True)
    for w, x0, x1 in ((Nw, 3.6, Nw.L), (Ww, 0, 4.0)):
        for v, t in ((F + 2.44, .20), (F + 2.74, .11)): part("Signs"); w.b("*orange", x0, x1, v, v + t, 0, .05, bottom=True)                                       # the two stripes in the photograph
    letters("STORE", Nw, (u0 + u1) / 2, F + 2.92, HIGH - F - 2.96, .096); part("Building"); [Nw.b("PANEL", x - .22, x + .22, lo, top, 0, .09, GREYP) for x in (3.5, 7.05, 11.95, 16.3)]
    yr = PAR - .24; T("ROOF", [(p[0], yr, p[1]) for p in b], WHITE, UP); hvac(-4.2, 19.7, yr, 1.5, 1.1, .5); hvac(2.9, 20.2, yr, 1.5, 1.1, .5); roof_vents(((-4.6, 16.2), (-3.0, 16.2), (3.0, 16.6), (-7.5, 18.6)), yr); mark("FLOOR", (-2.15, yr - .1, 17), AXES, (16.5, .2, 13.9))
    for w, u in ((Sw, .3), (Sw, 16.2), (Ew, .3)): part("Building"); tube("METAL", [w.p(u, top, .07), w.p(u, lo + .2, .07)], .04, 6, SILVER)
    for u, hh in ((8.2, .9), (8.9, .55)): Sw.b("METAL", u, u + .5, F + .7, F + .7 + hh, 0, .18, STEELG, bottom=True)                                                # meter and panel
    window_signs(Nw, [("OPEN", 5.9, 1.75, .26), ("POST0", 4.7, .8, .74), ("POST1", 10.8, .85, .78), ("POST3", 13.0, .8, .74), ("POST2", 15.2, .8, .74)], F); window_signs(Ww, [("POST0", 1.5, .85, .74), ("FOODS", 2.8, 1.9, .20)], F)
    apron(b[1][0] - .7, b[0][0] + 1.0, b[0][1] - 2.05, b[0][1], F); part("Props"); z = b[0][1] - 1.75; [bollard(x, z, F, sides=7) for x in (-10.4, -8.4, -6.5, -4.5, -.3, 1.6, 3.6, 5.6)]; ice_box(Nw, 1.1, F); propane_cage(Nw, 2.7, F); c = Nw.p(7.1, 0, .55); trash_can(c[0], c[2], F, O_76)
    X0, X1, Z0, Z1 = b[1][0] + T_W, b[0][0] - T_W, b[0][1] + T_W, b[0][1] + 9.4; room(X0, X1, Z0, Z1, F, C, [(x, z) for x in (-8.6, -4.4, -.2, 4.0) for z in (12.0, 15.0, 18.0)]); iN, iE, iS, iW = inside(X0, X1, Z0, Z1)
    iS.q("INWALL", 0, iS.L, F, C); coolers(iS, 3.8, 10, F, .76); counter(iE, 1.4, 5.6, F); coffee_bar(iW, 1.2, 3.0, F); m = iS.p(iS.L / 2, (F + C) / 2, -.07); mark("BOX", m, (iS.u, UP, iS.n), (iS.L, C - F, .12))
    for x in (-7.6, -4.5, -1.4): gondola(x, 14.9, 3.6, "z", F)
    # --- squeegee and trash valets at the canopy ends, air and water, sheds and bays
    part("Props"); air_station(17.4, 9.0, math.pi); y = ly(18.5, 9.0); box("PAINT", (18.5, y + .78, 9.0), (.56, 1.4, .38), O_NAVY); S("VALET", [(18.77, y + .2, 8.806), (18.23, y + .2, 8.806), (18.23, y + 1.42, 8.806), (18.77, y + 1.42, 8.806)]); mark("PROP", (18.5, y + .7, 9.0), AXES, (.6, 1.5, .5))
    enclosure(9.9, 14.0, 24.2, 27.5, 1.9, GREYP, srgb(180, 184, 190)); part("Props"); light_pole(-18.9, -7.2, math.pi / 2, 6.0); light_pole(-21.9, 15.0, math.pi / 2, 5.6); light_pole(19.3, -6.8, -math.pi / 2, 6.0); light_pole(16.4, 23.0, 0.0, 5.6)
    part("Forecourt"); [stripe(*s) for s in ((-9.5, 3.2, -11.1, 7.5), (-6.6, 3.2, -8.1, 7.5), (-3.4, 3.2, -4.9, 7.5), (0, 3.2, -1.6, 7.5), (2.8, 3.2, 1.2, 7.5), (5.4, 3.2, 3.9, 7.5), (8.2, 3.2, 6.7, 7.5))]; [stripe(x - .3 * k - .2, 3.7 + .85 * k, x - .3 * k + 2.5, 3.5 + .85 * k) for x in (-9.3, -3.2) for k in range(5)]; decal("ADA", -5.7, 4.9, 1.2, 1.2, (.33, .94))
    for x in (-19.3, -16.4, -13.6): stripe(x, 16.4, x, 22.2)
    for z in (10.2, 12.9, 15.5, 18.1, 20.7): stripe(15.9, z, 21.0, z)
    [stripe(16.0 + .9 * k, 13.0, 16.6 + .9 * k, 15.4) for k in range(5)]; [wheel_stop(x, 22.6) for x in (-17.8, -15.0)]; [wheel_stop(21.3, z, math.pi / 2) for z in (11.5, 16.8, 19.4)]
    lids([(x, z, .36) for x in (-1.6, 1.4, 4.4) for z in (-20.3, -15.3)] + [(-10.5, 12.0, .3)]); hedge(-22.8, -19.9, -8.2, -3.9, .95); hedge(-20.0, -11.2, 23.3, 24.7, .9); hedge(-22.9, -20.3, 17.3, 24.8, .9)
    flower = srgb(236, 150, 50); planter([(-22.9, -24.4), (-21.6, -25.9), (-18.5, -25.9), (-18.3, -19.0), (-19.6, -17.4), (-22.9, -17.4)], [(-21.9, -24.3, .45, .38, flower), (-20.5, -25.0, .42, .34, flower), (-21.9, -22.0, .55, .55, GREEN), (-21.9, -19.6, .6, .6, GREEN2), (-20.3, -18.6, .5, .42, flower), (-20.8, -20.6, .4, .34, srgb(214, 84, 60)), (-19.0, -25.1, .36, .32, srgb(214, 84, 60))])
    planter(rect(-5.9, 8.3, -25.9, -23.6), [(-4.7 + 2.35 * k, -24.9 + .3 * (k % 2), .70, .62 + .1 * (k % 3), (GREEN, GREEN2)[k % 2]) for k in range(6)]); planter([(19.6, -25.8), (22.5, -25.8), (22.5, 8.6), (20.4, 8.6), (20.1, 0.0), (20.9, -8.0), (20.0, -16.0)], [(21.7, -23.5 + 5.9 * k, .75, .7 + .1 * (k % 2), (GREEN2, GREEN)[k % 2]) for k in range(6)], .15, LAWN)
    for x0, x1, k in ((-22.9, -10.8, 3), (-10.7, 9.4, 4), (14.4, 22.4, 2)): planter(rect(x0, x1, 25.2 if x0 < 9 else 24.3, 31.8), [(x0 + 1.4 + (x1 - x0 - 2.8) * i / max(k - 1, 1), 29.6 - 2.0 * (i % 2), .85, .8 + .12 * (i % 3), (GREEN, GREEN2)[i % 2]) for i in range(k)], .12, LAWN)
    pylon(-19.3, -23.0, (0, 0, -1.0), 2.62, .2, 6.9, .95, .42, .20); return {"canopy_top": TOP, "shapes": (q, b)}


BUILD = {"astro": astro, "chevron": chevron, "burnside76": burnside76}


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
FACES = {"sans": (["Arial Bold.ttf"] + _SANS, 0), "narrow": (["Arial Narrow Bold.ttf", "Arial Bold.ttf"] + _SANS, 0), "black": (["Arial Black.ttf", "Arial Bold.ttf"] + _SANS, 0), "round": (["Arial Rounded Bold.ttf", "Arial Bold.ttf"] + _SANS, 0),
         "futura": (["Futura.ttc", "Arial Bold.ttf"] + _SANS, 2), "helv": (["Helvetica.ttc", "Arial Bold.ttf"] + _SANS, 1), "heavy": (["Avenir Next.ttc", "Arial Black.ttf"] + _SANS, 8), "casual": (["Chalkboard.ttc", "Comic Sans MS Bold.ttf", "Arial Rounded Bold.ttf"] + _SANS, 1)}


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
        s.a, s.e = np.full((N, N, 3), .5), np.zeros((N, N, 3)); s.h = np.full((N, N), .5); s.r = np.full((N, N), .45); s.use("PRICE")

    def use(s, reg):
        x, y, w, h = s.box = REG[reg]; k = (slice(y, y + h), slice(x, x + w)); s.A, s.M, s.H, s.R = s.a[k], s.e[k], s.h[k], s.r[k]; s.w, s.ht = w, h; return s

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
    """Running bond. Returns (joint mask 0..1, per-brick random, second random, edge distance in pixels)."""
    g = np.random.default_rng(seed); y, x = np.mgrid[0:h, 0:w] + .5; r = (y / h * rows).astype(int); xs = (x / w * cols + (0 if stack else (r % 2) * off)) % cols; c = xs.astype(int); ex = np.minimum(xs - c, c + 1 - xs) * w / cols; fy = y / h * rows - r; ey = np.minimum(fy, 1 - fy) * h / rows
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


def poly(s, pts, col, em=0.0):
    s.paint(fill((s.ht, s.w), [np.array(pts, float)]), col, em)


def slant(k):
    """Italic shear for a fitted word."""
    return lambda x, y: (x * (1 - k) + y * k, y)


def star(s, x, y, r, col, em, n=4, waist=.26):
    poly(s, [(x + (r if i % 2 == 0 else r * waist) * math.sin(math.pi * i / n), y - (r if i % 2 == 0 else r * waist) * math.cos(math.pi * i / n)) for i in range(2 * n)], col, em)


def grad(s, c0, c1, em=0.0):
    t = np.linspace(0, 1, s.ht)[:, None, None]; c = (np.array(c0) * (1 - t) + np.array(c1) * t) / 255; s.A[:] = c; s.M[:] = s.A * em


W_, NAVY, RED, AMB, BLU = (250, 250, 248), (26, 38, 104), (204, 24, 44), (250, 186, 30), (22, 78, 180)


def astro_word(s, x, y, w, h, col, edge, em, ee=0.0):
    """Slanted Astro word with an orbit stroke that rises into a star."""
    m = s.text("heavy", "Astro", x, y + h * .10, w * .90, h * .78, -.02, warp=slant(.16)); s.paint(dilate(m, max(1.5, h * .035)), edge, ee); s.paint(m, col, em); P = [(x + w * (.02 + .90 * t), y + h * (1.0 - .16 * math.sin(t * 2.2) - .72 * t ** 5)) for t in np.linspace(0, 1, 15)]
    for i, (a, b) in enumerate(zip(P, P[1:])): s.line(*a, *b, max(1.5, h * (.03 + .04 * math.sin(math.pi * i / 14))), col, em)
    star(s, x + w * .945, y + h * .10, h * .17, col, em)


def brand_astro(s):
    s.use("BADGE"); s.rect(0, 0, 400, 400, W_, .8); s.paint(s.disc(200, 200, 198), W_, .8); s.paint(s.disc(200, 200, 184), RED, .9); yy, xx = np.mgrid[0:400, 0:400]; s.paint(s.disc(200, 200, 184) * np.clip((yy - 262 + (xx - 200) * .22), 0, 1), BLU, .8); astro_word(s, 52, 124, 300, 128, W_, NAVY, 1.0, .1); s.R[:] = .3
    s.use("WORD"); s.rect(0, 0, s.w, s.ht, AMB, .9); astro_word(s, 40, 22, 432, 156, NAVY, W_, .15, .9)
    s.use("HEADER"); W, H = s.w, s.ht; s.rect(0, 0, W, H, W_, .7); poly(s, [(300, 0), (W, 0), (W, H), (228, H)], RED, .75); astro_word(s, 22, 26, 214, 96, NAVY, W_, .1, .7); words(s, "sans", "TOP TIER", 318, 34, 176, 34, W_, .9); words(s, "sans", "DETERGENT GASOLINE", 300, 86, 196, 20, W_, .8)
    s.use("STORE"); s.rect(0, 0, s.w, s.ht, RED, .62); astro_word(s, 60, 14, 330, 128, W_, NAVY, 1.0, .1); words(s, "heavy", "FOOD MART", 440, 34, 540, 92, W_, 1.0)
    s.use("FOODS"); s.rect(0, 0, s.w, s.ht, NAVY, .5); words(s, "sans", "COLD DRINKS  -  SNACKS  -  PROPANE", 40, 46, 944, 68, W_, .9)
    s.use("WASH"); s.rect(0, 0, s.w, s.ht, BLU, .60); astro_word(s, 20, 10, 210, 88, AMB, NAVY, 1.0, .1); words(s, "heavy", "CAR WASH", 250, 22, 400, 66, W_, 1.0)
    s.use("TAXES"); s.rect(0, 0, s.w, s.ht, AMB, .85); words(s, "sans", "SELF SERVE  -  OPEN 24 HOURS", 24, 40, 464, 50, NAVY, .1)
    s.use("BAYS")
    for k in range(4): s.rect(k * 166, 0, 166, 166, W_, .8); s.rect(k * 166 + 8, 8, 150, 150, RED if k % 2 else BLU, .8); words(s, "sans", "BAY", k * 166 + 50, 18, 66, 26, W_, .9); words(s, "heavy", str(k + 1), k * 166 + 40, 52, 86, 96, W_, 1.0)
    s.use("MENU"); W, H = s.w, s.ht; s.rect(0, 0, W, H, (206, 210, 214)); s.rect(10, 10, W - 20, 66, BLU, .8); words(s, "heavy", "WASH MENU", 24, 24, W - 48, 38, W_, 1.0); s.rect(24, 86, W - 48, 52, (16, 18, 20)); led(s, "4.00", 62, 96, 32, (255, 60, 40), 1.0, (44, 18, 16)); words(s, "sans", "TO START", 156, 104, 76, 16, W_, .7)
    for k, (t, c) in enumerate((("SOAP", (60, 150, 230)), ("FOAM BRUSH", (240, 120, 170)), ("RINSE", (70, 200, 220)), ("WAX", AMB), ("SPOT FREE", (120, 210, 120)), ("STOP", RED))): y = 152 + k * 40; s.rect(22, y, W - 44, 34, (246, 247, 248), .25); s.paint(s.disc(44, y + 17, 12), c, 1.0); words(s, "sans", t, 68, y + 8, 160, 18, NAVY, .1)
    s.rect(24, 398, 90, 58, (60, 62, 68)); s.rect(62, 410, 8, 34, (10, 10, 12)); s.rect(130, 398, 106, 58, (40, 42, 48)); s.rect(142, 414, 82, 10, (90, 210, 130), .9); words(s, "sans", "BILLS", 150, 432, 60, 14, W_, .5); s.R[:] = .3
    s.use("RULES"); s.rect(0, 0, 200, 300, W_, .12); s.rect(0, 0, 200, 58, RED, .3); words(s, "sans", "BAY RULES", 20, 16, 160, 26, W_, .5); [words(s, "sans", t, 16, 76 + k * 34, 168, 17, NAVY) for k, t in enumerate(("NO HAND WASHING", "NO OIL DUMPING", "HOLD GUN FIRMLY", "ENGINE OFF", "10 MPH"))]; s.rect(16, 254, 168, 30, AMB, .2); words(s, "sans", "CAUTION  WET", 26, 261, 148, 16, (20, 20, 22))
    s.use("VAC"); W, H = s.w, s.ht; s.rect(0, 0, W, H, BLU, .25); words(s, "heavy", "VACUUM", 14, 18, W - 28, 44, W_, .9); s.rect(20, 78, W - 40, 70, (16, 18, 20)); led(s, "1.50", 38, 92, 40, (255, 190, 60), 1.0, (50, 36, 14)); words(s, "sans", "5 MINUTES", 30, 162, W - 60, 20, AMB, .8); s.rect(36, 200, W - 72, 80, (190, 194, 198)); s.rect(88, 212, 8, 40, (12, 12, 14)); s.paint(s.disc(W / 2, 268, 7), RED, .6); [s.rect(20, 300 + i * 20, W - 40 - 30 * (i % 2), 7, W_, .3) for i in range(4)]
    # the pylon keeps the 2017 stack: round emblem, TOP TIER strip, amber Astro plate, maroon and green price rows, amber wash plate
    s.use("PRICE"); W, H = s.w, s.ht; s.rect(0, 0, W, H, (236, 238, 240), .5); s.paint(s.disc(180, 142, 126), RED, .9); s.paint(np.clip(s.disc(180, 142, 126) - s.disc(180, 142, 117), 0, 1), W_, .9); yy, xx = np.mgrid[0:H, 0:W]; s.paint(s.disc(180, 142, 117) * np.clip(yy - 186 + (xx - 180) * .25, 0, 1), BLU, .85); star(s, 180, 126, 82, W_, 1.0, 5, .40)
    s.rect(14, 286, W - 28, 44, NAVY, .35); words(s, "sans", "TOP TIER  GASOLINE", 30, 297, W - 60, 22, W_, .9); s.rect(14, 338, W - 28, 104, AMB, .9); astro_word(s, 62, 346, 240, 84, NAVY, W_, .1, .8)
    for k, (a, b, v, c) in enumerate((("Regular", "Cash", "4.39", (150, 20, 40)), ("Regular", "Credit", "4.49", (150, 20, 40)), ("Diesel", "Cash", "4.99", (16, 110, 66)), ("Diesel", "Credit", "5.09", (16, 110, 66)))): y = 450 + k * 66; s.rect(14, y, W - 28, 62, c, .45); words(s, "sans", a, 26, y + 10, 104, 20, W_, .9); words(s, "sans", b, 26, y + 36, 80, 16, W_, .8); x = led(s, v, 150, y + 11, 40, (255, 248, 236), 1.0); nine_tenths(s, x - 2, y + 11, 40, (255, 248, 236))
    s.rect(14, 718, W - 28, 80, AMB, .9); astro_word(s, 24, 728, 136, 54, NAVY, W_, .1, .8); words(s, "heavy", "CAR WASH", 172, 740, 166, 36, NAVY, .1)


CB, CN, CR, CRD = (0, 104, 182), (12, 54, 112), (216, 32, 54), (160, 18, 40)


def hall(s, x, y, w, em):
    """Flat hallmark: blue V over red V, each with a shaded right arm."""
    for dy, a, b in ((0, CB, CN), (.36, CR, CRD)):
        poly(s, [(x - w / 2, y + (dy - .48) * w), (x, y + (dy - .19) * w), (x, y + (dy + .09) * w), (x - w / 2, y + (dy - .20) * w)], a, em); poly(s, [(x, y + (dy - .19) * w), (x + w / 2, y + (dy - .48) * w), (x + w / 2, y + (dy - .20) * w), (x, y + (dy + .09) * w)], b, em)


def extramile(s, x, y, w, h, em):
    """Two-colour ExtraMile word on white with a speed stroke."""
    words(s, "heavy", "Extra", x, y, w * .50, h, CR, em, fit=False, warp=slant(.10)); words(s, "heavy", "Mile", x + w * .472, y, w * .42, h, CB, em, fit=False, warp=slant(.10)); s.line(x + w * .02, y + h * 1.13, x + w * .91, y + h * 1.13, max(2, h * .06), CR, em)


def brand_chevron(s):
    s.use("PLATE"); s.rect(0, 0, 400, 400, W_, .8); hall(s, 200, 200, 280, .9)
    s.use("WORD"); s.rect(0, 0, s.w, s.ht, W_, .8); words(s, "sans", "Chevron", 40, 24, 432, 112, CB, .7)
    s.use("TECHRON"); s.rect(0, 0, s.w, s.ht, CB, .7); words(s, "heavy", "TECHRON", 40, 40, 432, 90, W_, 1.0, warp=slant(.1))
    s.use("HEADER"); W, H = s.w, s.ht; s.rect(0, 0, W, H, CB, .7); poly(s, [(0, 0), (150, 0), (116, H), (0, H)], W_, .8); hall(s, 62, 82, 84, .9); words(s, "sans", "Chevron", 172, 22, 300, 66, W_, 1.0); words(s, "sans", "WITH TECHRON", 180, 108, 280, 26, W_, .8)
    s.use("STORE"); s.rect(0, 0, s.w, s.ht, (248, 249, 250), .85); extramile(s, 200, 22, 624, 92, .9)
    s.use("FOODS"); s.rect(0, 0, s.w, s.ht, CR, .6); words(s, "sans", "FRESH COFFEE  -  COLD DRINKS  -  ATM", 40, 46, 944, 68, W_, .9)
    s.use("WATER"); W, H = s.w, s.ht; s.rect(0, 0, W, H, CB, .25); words(s, "heavy", "AIR", 20, 20, 260, 84, W_, .9); words(s, "heavy", "WATER", 20, 116, 260, 60, W_, .9); s.rect(34, 196, 232, 74, (16, 18, 20)); led(s, "2.00", 74, 210, 42, (255, 190, 60), 1.0, (50, 36, 14)); s.rect(50, 290, 90, 80, (196, 200, 204)); s.rect(92, 302, 8, 46, (12, 12, 14)); s.rect(160, 290, 96, 80, (246, 247, 248), .3); words(s, "sans", "FREE WITH FUEL", 166, 320, 84, 14, CR, .1)
    s.use("PRICE"); W, H = s.w, s.ht; s.rect(0, 0, W, H, (248, 249, 250), .75); words(s, "sans", "Chevron", 44, 262, 272, 54, CB, .6)     # the sculpted hallmark hangs above the word
    for k, (a, v, c) in enumerate((("Regular", "4.79", (255, 62, 44)), ("Plus", "4.99", (255, 62, 44)), ("Supreme", "5.19", (255, 62, 44)))): y = 336 + k * 104; s.rect(14, y, W - 28, 98, CB if k % 2 == 0 else CN, .55); words(s, "sans", a, 24, y + 36, 104, 26, W_, .95); s.rect(138, y + 10, 200, 78, (14, 14, 18)); x = led(s, v, 148, y + 22, 52, c, 1.0, (46, 18, 16)); nine_tenths(s, x - 6, y + 22, 52, c)
    s.rect(14, 652, W - 28, 50, CR, .65); words(s, "heavy", "TECHRON", 60, 660, 240, 34, W_, 1.0, warp=slant(.1)); s.rect(14, 710, W - 28, 92, W_, .9); extramile(s, 40, 726, 280, 42, .8)


ORG, SEV, SIL = (238, 76, 34), (20, 44, 110), (214, 218, 222)


def ball76(s, x, y, r, em):
    """Slanted navy 76 with a white edge."""
    m = s.text("black", "76", x - r * .70, y - r * .46, r * 1.40, r * .92, -.07, warp=slant(.10)); s.paint(dilate(m, r * .055), W_, em); s.paint(m, SEV, .25)


def rocket(s, x, y, h, em):
    """Small rocket climbing to the right: hull, window, fins, flame."""
    c, d = math.cos(math.radians(38)), math.sin(math.radians(38)); Q = lambda P: [(x + h * (a * c - b * d), y + h * (a * d + b * c)) for a, b in P]; hull = [(.15 * math.sin(t) * (1.0 if math.cos(t) < 0 else 1.0), -.42 * math.cos(t)) for t in np.linspace(0, 2 * math.pi, 40)]
    poly(s, Q([(-.09, .36), (0, .68), (.09, .36)]), (255, 190, 50), em); poly(s, Q([(-.05, .36), (0, .54), (.05, .36)]), W_, em)
    for k in (-1, 1): poly(s, Q([(k * .12, .08), (k * .28, .40), (k * .07, .33)]), ORG, em)
    poly(s, Q(hull), W_, em); poly(s, Q([(a, b) for a, b in hull if b < -.20]), ORG, em); q = Q([(0, -.05)])[0]; s.paint(s.disc(*q, h * .075), SEV, .2); s.paint(s.disc(*q, h * .045), (120, 200, 240), em)


def brand_76(s):
    s.use("BALL"); s.rect(0, 0, 500, 500, ORG, .80); ball76(s, 250, 250, 236, .95); s.R[:] = .28
    s.use("HEADER"); W, H = s.w, s.ht; s.rect(0, 0, W, H, W_, .7); poly(s, [(190, 0), (W, 0), (W, H), (140, H)], ORG, .75); s.paint(s.disc(78, 80, 66), ORG, .85); ball76(s, 78, 80, 60, .9); words(s, "sans", "TOP TIER GASOLINE", 206, 36, 282, 30, W_, .95); words(s, "sans", "PAY HERE OR INSIDE", 196, 92, 282, 22, W_, .8)
    s.use("WORD"); s.rect(0, 0, s.w, s.ht, SEV, .5); rocket(s, 70, 108, 128, 1.0); words(s, "heavy", "ROCKET", 140, 40, 350, 120, W_, 1.0, warp=slant(.12))
    s.use("STORE"); s.rect(0, 0, s.w, s.ht, SEV, .55); rocket(s, 92, 84, 138, 1.0); words(s, "heavy", "ROCKET", 190, 20, 470, 120, W_, 1.0, warp=slant(.12)); words(s, "sans", "CONVENIENCE", 694, 40, 300, 38, AMB, .95); words(s, "sans", "STORE", 694, 92, 300, 34, W_, .95)
    s.use("FOODS"); s.rect(0, 0, s.w, s.ht, ORG, .6); words(s, "sans", "COLD DRINKS  -  SNACKS  -  LOTTERY", 40, 46, 944, 68, W_, .95)
    s.use("VALET"); W, H = s.w, s.ht; s.rect(0, 0, W, H, SEV, .25); words(s, "heavy", "WATER", 20, 20, 260, 64, W_, .9); words(s, "heavy", "& VACUUM", 20, 98, 260, 46, W_, .9); s.rect(34, 168, 232, 74, (16, 18, 20)); led(s, "1.50", 74, 182, 42, (255, 190, 60), 1.0, (50, 36, 14)); s.rect(96, 262, 108, 90, (196, 200, 204)); s.rect(146, 274, 8, 50, (12, 12, 14)); s.rect(20, 366, 260, 14, ORG, .7)
    # silver pylon of the 2017 photographs: disc, red swash, store plate, cash and credit columns, green diesel row
    s.use("PRICE"); W, H = s.w, s.ht; s.rect(0, 0, W, H, SIL, .42); s.paint(s.disc(180, 136, 122), ORG, .9); ball76(s, 180, 136, 112, .95)
    for i in range(24): t = i / 24; s.line(30 + 300 * t, 300 - 10 * math.sin(t * 6.283) - 8 * t, 30 + 300 * (t + 1 / 24), 300 - 10 * math.sin((t + 1 / 24) * 6.283) - 8 * (t + 1 / 24), 5, ORG, .8)
    s.rect(8, 326, W - 16, 4, (110, 114, 120)); s.rect(22, 342, W - 44, 130, SEV, .5); rocket(s, 76, 412, 84, 1.0); words(s, "heavy", "ROCKET", 118, 366, 206, 52, W_, 1.0, warp=slant(.12)); words(s, "sans", "CONVENIENCE STORE", 122, 432, 200, 18, AMB, .95); s.rect(8, 484, W - 16, 4, (110, 114, 120)); words(s, "sans", "Cash", 54, 498, 66, 18, (40, 42, 50)); words(s, "sans", "Credit", 236, 498, 80, 18, (40, 42, 50))
    for k, (t, a, b, c) in enumerate((("Regular", "4.69", "4.79", (255, 236, 130)), ("Plus", "4.89", "4.99", (255, 236, 130)), ("Premium", "5.09", "5.19", (255, 236, 130)), ("Diesel", "4.99", "5.09", (80, 255, 110)))):
        y = 526 + k * 68
        for x0, v in ((14, a), (210, b)): s.rect(x0, y, 136, 58, (20, 22, 24)); x = led(s, v, x0 + 10, y + 11, 36, c, 1.0, (40, 42, 36)); nine_tenths(s, x - 4, y + 11, 36, c)
        words(s, "sans", t, 153, y + 22, 54, 14, (40, 42, 50))


PRICES = {"astro": (("87", "4.49"), ("89", "4.69"), ("92", "4.89"), "46.25", "10.301"), "chevron": (("87", "4.79"), ("89", "4.99"), ("92", "5.19"), "51.02", "10.651"), "burnside76": (("87", "4.79"), ("89", "4.99"), ("92", "5.19"), "38.32", "8.001")}
TINTS = {"astro": (W_, BLU, RED), "chevron": (W_, CB, CR), "burnside76": (W_, SEV, ORG)}


def pump_face(s, key):
    """Dispenser face: sale display, card terminal, grade buttons with prices, instructions. Sub-rectangles are reused on the raised parts."""
    W, H = s.w, s.ht; g, tc = PRICES[key], TINTS[key]; ink = (34, 36, 44); s.rect(0, 0, W, H, (222, 225, 228)); s.rect(0, 0, W, 6, (150, 154, 160)); s.rect(56, 20, 330, 170, (34, 36, 42)); lc = (150, 226, 190) if key != "chevron" else (190, 226, 246)
    for k, (lab, val) in enumerate((("THIS SALE $", g[3]), ("GALLONS", g[4]))): y = 30 + k * 78; s.rect(66, y, 310, 70, (22, 34, 34), .10); words(s, "sans", lab, 74, y + 8, 96, 13, (220, 224, 226), .3); led(s, val, 176, y + 20, 42, lc, 1.0, (26, 44, 42))
    s.rect(40, 218, 130, 138, (52, 54, 60)); s.rect(48, 226, 114, 62, (96, 170, 214), .9); words(s, "sans", "INSERT CARD", 54, 236, 102, 14, (12, 30, 60), .1); words(s, "sans", "OR PAY INSIDE", 54, 258, 102, 13, (12, 30, 60), .1)
    for i in range(3):
        for j in range(3): s.rect(52 + j * 22, 296 + i * 18, 18, 14, (196, 198, 202))
    s.rect(122, 300, 38, 8, (10, 10, 12)); s.rect(122, 318, 38, 24, (70, 200, 110), .5)
    s.rect(182, 218, 204, 138, (244, 245, 246)); words(s, "sans", "SELECT GRADE", 196, 228, 176, 16, ink); words(s, "sans", "LIFT NOZZLE, PUSH BUTTON", 196, 254, 176, 11, ink); [s.rect(196, 278 + k * 16, 176 - 22 * (k % 3), 6, (130, 134, 142)) for k in range(4)]
    for k, (oc, pr) in enumerate(g[:3]):
        x = 190 + 62.4 * k; c = tc[k]; d = ink if sum(c) > 480 else (250, 250, 250); s.rect(x, 366, 54, 56, (20, 20, 24)); led(s, pr, x + 5, 384, 17, (255, 96, 48), 1.0); s.rect(x, 427, 52, 54, c, .35); words(s, "sans", oc, x + 7, 433, 38, 27, d, .2 if sum(d) > 400 else 0); words(s, "sans", "PUSH", x + 10, 466, 32, 9, d)
    s.rect(40, 372, 130, 104, (250, 222, 60)); words(s, "sans", "WARNING", 50, 380, 110, 16, (20, 20, 22)); [s.rect(50, 404 + i * 13, 110 - 16 * (i % 2), 5, (40, 40, 44)) for i in range(5)]
    s.rect(14, 496, W - 28, 4, (150, 154, 160)); s.rect(20, 512, 170, 110, (250, 250, 250)); words(s, "sans", "NO SMOKING", 30, 520, 150, 18, (200, 30, 34)); words(s, "sans", "STOP ENGINE", 30, 548, 150, 16, ink); [s.rect(30, 578 + i * 12, 148 - 30 * (i % 2), 5, (110, 112, 120)) for i in range(3)]; s.rect(206, 512, 176, 110, tc[2] if key != "chevron" else tc[1]); words(s, "sans", "UNLEADED", 218, 524, 152, 24, (250, 250, 250), .2); words(s, "sans", "CONTAINS 10% ETHANOL", 218, 562, 152, 12, (250, 250, 250)); [s.rect(218 + i * 12, 584, (i * 5) % 7 + 3, 26, (250, 250, 250)) for i in range(12)]; s.R[:] = .35
    k = (slice(20, 190), slice(56, 386)); s.R[k] = .12; gr = np.zeros((H, W)); gr[14:196, 50:392] = 1; gr[20:190, 56:386] = 0; s.H[:] += .25 * blur(gr, 1.5) - .15 * ((np.mgrid[0:H, 0:W][0] % 170) < 2)
    s.use("SKIRT"); W, H = s.w, s.ht; yy, xx = np.mgrid[0:H, 0:W]; s.rect(0, 0, W, H, (238, 239, 240)); s.paint((yy > 26 + .10 * xx) * 1.0, tc[2] if key != "chevron" else tc[1], .1)
    if key == "astro": astro_word(s, 20, 44, 150, 68, W_, NAVY, .2)
    elif key == "chevron": s.rect(18, 40, 84, 78, W_, .1); hall(s, 60, 80, 60, .2); words(s, "sans", "Chevron", 124, 62, 170, 42, W_, .2)
    else: s.paint(s.disc(60, 80, 40), W_); s.paint(s.disc(60, 80, 36), ORG, .1); ball76(s, 60, 80, 33, .1)
    s.R[:] = .4


def tex_signage(key):
    s = Sheet(); G = np.random.default_rng(76); {"astro": brand_astro, "chevron": brand_chevron, "burnside76": brand_76}[key](s); pump_face(s.use("PUMP"), key)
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
    s.use("CLEAR"); s.rect(0, 0, s.w, s.ht, (246, 246, 244), .25); s.rect(4, 4, s.w - 8, s.ht - 8, (246, 206, 50), .35); words(s, "sans", {"astro": "CLEARANCE 15'-0\"", "chevron": "CLEARANCE 13'-4\"", "burnside76": "CLEARANCE 13'-0\""}[key], 22, 28, 340, 40, (24, 24, 28), .4)
    s.use("NUM")
    for k in range(16): x, y = k % 8 * 48, k // 8 * 48; s.rect(x, y, 48, 48, (28, 30, 36)); s.rect(x + 2, y + 2, 44, 44, TINTS[key][2] if key != "chevron" else CB, .3); words(s, "sans", str(k + 1), x + 8, y + 9, 32, 30, (252, 252, 252), .5)
    s.use("NOSMOKE"); s.rect(0, 0, 256, 192, (248, 248, 246)); s.paint(np.clip(s.disc(70, 70, 54) - s.disc(70, 70, 43), 0, 1), (206, 30, 34)); s.rect(40, 64, 60, 12, (30, 30, 34)); s.line(34, 34, 106, 106, 11, (206, 30, 34)); words(s, "sans", "NO", 146, 26, 84, 34, (206, 30, 34)); words(s, "sans", "SMOKING", 138, 72, 102, 24, (206, 30, 34)); words(s, "sans", "TURN OFF ENGINE", 22, 146, 212, 24, (30, 30, 34))
    s.use("ADA"); s.rect(0, 0, 192, 192, (26, 84, 180)); wht = (240, 242, 244); s.paint(s.disc(87, 39, 13), wht); s.paint(np.clip(s.disc(92, 120, 45) - s.disc(92, 120, 35), 0, 1) * (np.mgrid[0:192, 0:192][1] < 126), wht); [s.line(*[q * .75 for q in p], wht) for p in ((118, 74, 122, 138, 15), (121, 104, 160, 104, 11), (122, 138, 166, 138, 15), (166, 138, 186, 192, 15), (186, 192, 208, 186, 12))]; s.R[:] = .85
    s.use("HOURS"); s.rect(0, 0, 192, 192, (246, 246, 244), .1); words(s, "sans", "OPEN", 24, 16, 144, 40, (200, 30, 34), .1); words(s, "sans", "24 HOURS", 20, 76, 152, 28, (24, 30, 70)); [s.rect(26, 122 + 16 * k, 140 - 30 * (k % 2), 6, (90, 92, 100)) for k in range(4)]
    s.use("ATM"); s.rect(0, 0, s.w, s.ht, (30, 60, 130), .5); words(s, "black", "ATM", 16, 20, 128, 60, (255, 255, 255), .9); s.rect(30, 104, 100, 62, (120, 190, 230), .8); s.rect(30, 180, 100, 24, (180, 184, 190))
    s.use("GRILLE"); k = np.arange(192) % 12; s.A[:] = (np.where(k < 7, .58 + .03 * k, .10)[:, None] * np.ones((1, 192)))[..., None]; s.H[:] = np.where(k < 7, k / 7, 0)[:, None]; yy, xx = np.mgrid[0:192, 0:192]; b = np.minimum(np.minimum(xx, yy), 191 - np.maximum(xx, yy)) < 8; s.A[b] = .62; s.H[b] = .9
    s.use("AIR"); s.rect(0, 0, s.w, s.ht, (204, 40, 40), .1); words(s, "black", "AIR", 30, 16, 228, 74, (255, 255, 255), .3); words(s, "sans", "& WATER", 54, 100, 180, 28, (255, 226, 90), .2); s.rect(60, 144, 168, 60, (214, 216, 220)); s.rect(76, 156, 60, 20, (40, 60, 50), .2); s.paint(s.disc(190, 174, 17), (40, 42, 48))
    for n, i in SWATCH.items():
        c, e = {"white": ((255, 253, 248), .85), "led": ((244, 249, 255), 1.0), "warm": ((255, 222, 164), .95), "red": ((170, 20, 40), .70), "blue": ((22, 78, 180), .70), "navy": ((16, 46, 106), .55), "orange": ((240, 78, 34), .78), "yellow": ((252, 208, 22), .62), "green": ((60, 190, 100), .8), "ice": ((170, 220, 250), .9),
                "amber": ((255, 176, 80), .8), "black": ((10, 10, 12), 0), "cred": ((208, 24, 44), .72), "cblue": ((0, 104, 182), .78), "silver": ((214, 218, 222), .35), "offwhite": ((238, 239, 240), .10)}[n]
        k = (slice(1984, 2048), slice(i * 64, i * 64 + 64)); s.a[k] = np.array(c) / 255; s.e[k] = s.a[k] * e; s.r[k] = .42
    return s.a, normal_from(s.h, 2.0), np.dstack([np.ones((N, N)), s.r, np.zeros((N, N))]), s.e


# ------------------------------------------------------------------------------------------------ trim and ground sheets
def stone_courses(h, w, seed):
    """Random-length split-face courses: joint mask, two random fields, edge distance in pixels."""
    g = np.random.default_rng(seed); hs = np.array([30, 22, 34, 26, 30, 20, 32, 26, 34, 24, 22, 20], float); edges = np.r_[0, np.cumsum(hs * h / hs.sum())].round().astype(int); J, A, B, D = (np.zeros((h, w)) for _ in range(4)); x = np.arange(w) + .5
    for a, b in zip(edges, edges[1:]):
        L = g.uniform(44, 150, 60); c = np.cumsum(L); c = c[c < w - 50]; c = np.r_[c, w]; o = g.integers(0, w); i = np.searchsorted(c, x); left = np.r_[0, c][i]; dx = np.minimum(x - left, c[i] - x); y = np.arange(a, b)[:, None] + .5; d = np.minimum(dx[None], np.minimum(y - a, b - y)); r = lambda v: np.roll(v, o, -1)
        D[a:b] = r(d); A[a:b] = r(g.random(len(c))[i])[None]; B[a:b] = r(g.random(len(c))[i])[None]; J[a:b] = r(np.clip(2.6 - d, 0, 1))
    return J, A, B, D


def band_texture(k, h, hm, wm):
    """albedo, height, roughness, metal, emission share for one trim band."""
    w = N; n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, w, hm, wm, b, lo, hi, 700 + 17 * s + len(k) * 7 + ord(k[0])); fine = n(.3, 25, s=1); mid = n(1.2, .5, s=2); y, x = np.mgrid[0:h, 0:w]; one = np.ones((h, w)); met = 0.0
    if k == "ASHLAR":                                  # cream split-face veneer
        j, r1, r2, d = stone_courses(h, w, 11); rough = n(.9, 4, 60, 3); a = ramp(.1 + .75 * r1 + .7 * (rough - .5), (200, 188, 160), (226, 217, 194), (240, 234, 218), (212, 200, 172)) * (.82 + .36 * rough + .12 * (fine - .5))[..., None]; return a * (1 - j[..., None]) + np.array([.46, .42, .36]) * j[..., None], np.clip(d / 9, 0, 1) * .6 + .7 * rough + .2 * r2, .90 * one, met
    if k == "STUCCO": return np.array([.94, .93, .91]) * (.90 + .12 * fine + .10 * (mid - .5))[..., None], fine, .90 * one, met
    if k == "CMU":                                     # painted block, running bond
        j, r1, r2, e = bond(h, w, 6, 32, .5, 3, 3, 21); drip = n(1.2, .3, 3, 5); a = (.93 + .03 * r1 + .07 * (fine - .5) - .10 * np.clip(drip - .55, 0, 1)) * (1 - .22 * j); return a[..., None] * np.array([1, .99, .97]), np.clip(e / 3.5, 0, 1) * .8 + .15 * fine, .78 * one, met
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
    if k == "CEIL": ex, ey = x % (w / 42.667), y % (h / 2); g = np.minimum(np.minimum(ex, w / 42.667 - ex), np.minimum(ey, h / 2 - ey)) < 1.6; a = .88 * (.95 + .10 * (fine - .5)); a = np.where(g, .66, a); return np.dstack([a, a * .99, a * .96]), .5 + .3 * fine - .4 * g, .9 * one, met, (.46, .45, .42)
    if k == "INWALL": a = .88 * (.97 + .05 * (mid - .5)) * np.where(y > h * .84, .62, 1); return np.dstack([a, a * .98, a * .93]), .5 * one, .7 * one, met, (.42, .40, .36)
    if k == "ROOF":                                    # torch-down sheets with tar seams, as on the ARCO ortho
        q = x % (w / 32); wob = 1.6 * (n(1.2, .5, 6, 8) - .5) * 4; seam = np.clip(2.6 - np.abs(np.minimum(q, w / 32 - q) + wob * .5), 0, 1); d = np.clip(n(1.3, .2, 6, 3) - .5, 0, 1); a = .60 + .12 * (mid - .5) + .10 * (fine - .5) - .25 * d - .36 * seam; return np.dstack([a, a * 1.0, a * .99]), .3 * fine + .5 * seam, .86 * one, met
    if k == "DECK":                                    # ribbed pale deck with faint grime: the 2024 orthos show all three clean
        rib = .5 + .5 * np.sin(y / h * 2 * np.pi * 10); ru = .16 * np.clip((n(.9, .6, 9, 4) - .52) * 4, 0, 1) * n(.8, 2, 20, 9); a = (.70 + .18 * rib + .10 * (mid - .5))[..., None] * np.array([.97, .99, 1.0]); return a * (1 - ru[..., None]) + np.array([.46, .25, .14]) * ru[..., None], rib, .48 + .3 * ru, .45 * (1 - ru)
    ch = n(.2, 14, 70, 3); return (ramp(ch * 1.3 - .15, (70, 56, 46), (122, 98, 80), (176, 152, 128)) if k == "BARK" else ramp(ch, (90, 90, 90), (200, 200, 200))) * 1.25, ch, .95 * one, met


def ground_texture(k, h, hm, wm):
    w = N; n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, w, hm, wm, b, lo, hi, 900 + 13 * s + ord(k[0])); fine = n(.25, 30, s=1); mid = n(1.3, .2, s=2); y, x = np.mgrid[0:h, 0:w]
    if k == "ASPH":                                    # worn forecourt asphalt: aggregate, sealed cracks, oil drips, tyre sheen
        a = .30 + .17 * (fine - .5) + .09 * (mid - .5); st = np.random.default_rng(5).random((h, w)); a = np.where(st > .995, .45 + .2 * fine, a); cr = np.clip(1 - np.abs(n(1.7, .25, 20, 3) - .5) / .0042, 0, 1) * np.clip((n(1.7, .15, 2, 4) - .50) * 8, 0, 1); oil = np.clip((n(1.4, .7, 4, 5) - .74) * 4, 0, 1); a = a * (1 - .55 * cr) * (1 - .16 * oil)
        return np.dstack([a, a * 1.005, a * 1.02]), .6 * fine + .3 * mid - .7 * cr, .94 - .25 * oil, 0
    g = np.maximum(np.clip(3.0 - np.minimum(x % (w / 4), w / 4 - x % (w / 4)), 0, 1), np.clip(3.0 - np.minimum(y % (h / 2), h / 2 - y % (h / 2)), 0, 1)); oil = np.clip((n(1.3, .5, 5, 5) - .68) * 3, 0, 1); rub = np.clip((n(1.5, .2, 2, 6) - .5) * 2, 0, 1)
    a = (.66 + .12 * (mid - .5) + .13 * (fine - .5)) * (1 - .55 * g) * (1 - .20 * oil) * (1 - .14 * rub); return np.dstack([a, a * .985, a * .955]), .4 * fine + .3 * mid - .9 * g, .88 - .22 * oil, 0


def sheet(bands, rows, fn, ks):
    al, nr, om, em = np.zeros((N, N, 3)), np.zeros((N, N, 3)), np.ones((N, N, 3)), np.zeros((N, N, 3))
    for k, (h, hm, wm, _) in bands.items():
        r = slice(*rows[k]); t = fn(k, h, hm, wm); al[r] = np.clip(t[0], .004, 1); nr[r] = normal_from(t[1], ks.get(k, 2.0)); om[r, :, 1] = np.clip(t[2], .05, 1); om[r, :, 2] = t[3]
        om[r, :, 0] = np.clip(.72 + .5 * (t[1] - blur(t[1], 6)) + .22, .45, 1)                     # cavity occlusion from the height field
        if len(t) > 4: em[r] = np.clip(al[r] * np.array(t[4]) * 2, 0, 1)                            # bright map, low emission strength
    return al, nr, om, em


SHARED = {}


def textures(key):
    """All sheets for one site. Trim and ground are the same for the three stations and only computed once."""
    if not SHARED:
        SHARED["TrimInterior"] = sheet(BANDS, ROWS, band_texture, {"ASHLAR": 3.2, "CMU": 2.4, "PAINT": .4, "METAL": .3, "STEEL": .4, "PANEL": 1.6, "STUCCO": 1.4, "DECK": 3.0, "FLOOR": .8, "INWALL": .2}); SHARED["Ground"] = sheet(GBANDS, GROWS, ground_texture, {})[:3]
    return dict(SHARED, Signage=tex_signage(key))


def check_textures(key, tex):
    for name, t in tex.items():
        for k, a in zip(("albedo", "normal", "orm", "emission"), t): assert a.shape == (N, N, 3) and np.isfinite(a).all() and a.max() > .78 - .5 * (name == "Ground" and k == "albedo"), (key, name, k, a.max()); print(f"  {key}_{name}_{k:<9} max {a.max():.2f} mean {a.mean():.2f}")

# ------------------------------------------------------------------------------------------------ checks
def bounds(objs=None):
    lo, hi = [1e9] * 3, [-1e9] * 3
    for (o, m), b in BUCKETS.items():
        if objs and o.split("_", 1)[1] not in objs: continue
        for f in b.f:
            for i in f:
                for k in range(3): lo[k] = min(lo[k], b.v[i][k]); hi[k] = max(hi[k], b.v[i][k])
    return lo, hi


def shell_cuts(key):
    """One Rect2 (x, z, width, depth) per surveyed building with a 0.5 m margin; proves that it covers its building and touches no neighbour."""
    ids = SITES[key]["ids"]; out = []
    for i in ids:
        r = FOOT[i]["ring"]; x, z = [p[0] for p in r], [p[1] for p in r]; c = [math.floor((min(x) - .5) * 10) / 10, math.floor((min(z) - .5) * 10) / 10]; c += [math.ceil((max(x) + .5 - c[0]) * 10) / 10, math.ceil((max(z) + .5 - c[1]) * 10) / 10]; out.append(tuple(c))
        for j, f in FOOT.items():
            if j in ids: continue
            P = half(half(half(half(list(f["ring"]), 0, c[0], 1), 0, c[0] + c[2], -1), 1, c[1], 1), 1, c[1] + c[3], -1); assert len(P) < 3, (key, i, "shell cut reaches", j)
    return out


def old_obbs(key):
    """Centres of the surveyed boxes: CollisionStreamer's building_obbs within the controller's 1.5 m match."""
    recs = json.loads((ROOT / "godot_sim/data/sim_v4_instances.json").read_text())["building_obbs"]; out = []
    for i in SITES[key]["ids"]:
        r = FOOT[i]["ring"]; c = ((min(p[0] for p in r) + max(p[0] for p in r)) / 2, (min(p[1] for p in r) + max(p[1] for p in r)) / 2); q = min(recs, key=lambda o: math.dist(o[:2], c)); assert math.dist(q[:2], c) < 1.0, (i, c, q); out.append((round(q[0], 1), round(q[1], 1)))
    return out


def check_site(info):
    """Everything that can be proved without Blender, in world metres. Returns the numbers for the report."""
    s = SITES[SITE]; tris, per, mats = 0, {}, {}; faces = set(); dup = 0
    for (o, m), b in BUCKETS.items():
        assert len(b.v) == len(b.uv) == len(b.c) and len(b.f) == len(b.s), (o, m); assert all(math.isfinite(k) for v in b.v for k in v) and all(math.isfinite(k) for v in b.uv for k in v), (o, m, "not finite")
        assert all(-1e-6 <= v[1] <= 1 + 1e-6 for v in b.uv), (o, m, "v leaves the sheet"); t = 0
        for f in b.f:
            assert len(set(f)) == len(f) and norm(normal([b.v[i] for i in f])) > 1e-7, (o, m, "degenerate face"); t += len(f) - 2; n = normal([b.v[i] for i in f]); a = norm(n)
            k = (frozenset(tuple(round(c, 4) for c in b.v[i]) for i in f), tuple(round(c / a, 1) + 0.0 for c in n)); dup += k in faces; faces.add(k)
        tris += t; per[o] = per.get(o, 0) + t; mats[m] = mats.get(m, 0) + t
    assert not dup, ("duplicate faces across objects", dup); lo, hi = bounds(); cl, ch = bounds(("Canopy",)); kinds = {}
    for n, *_ in MARK: k = n.split("_")[0]; kinds[k] = kinds.get(k, 0) + 1
    # footprints: the builders work from the county rings; canopy and building may stand out from them by trim only
    P = [(x + OX, z + OZ) for q in info["shapes"] for x, z in q]; fx, fz = [p[0] for p in P], [p[1] for p in P]; bl, bh = bounds(("Canopy", "Building", "WashBays") if SITE != "burnside76" else ("Canopy",)); cq = info["shapes"][0]; cx, cz = [p[0] + OX for p in cq], [p[1] + OZ for p in cq]
    for got, want, what in ((cl[0], min(cx), "west"), (ch[0], max(cx), "east"), (ch[2], max(cz), "south")): assert abs(got - want) < .12, ("canopy off the survey", what, got, want)
    assert abs(ch[1] - info["canopy_top"]) < .005, ("canopy top", ch[1], info["canopy_top"])
    # nothing leaves the taxlot, and PBOT's curb lines stay well clear
    edge = curb = 1e9
    for b in BUCKETS.values():
        for v in b.v:
            x, z = v[0] - OX, v[2] - OZ; curb = min([curb] + [(x - p[0]) * d[0] + (z - p[1]) * d[1] for p, d in s["curbs"]]); best = -1e9
            for q in s["pieces"]:
                A = sum(a[0] * c[1] - c[0] * a[1] for a, c in zip(q, q[1:] + q[:1])); sg = 1 if A > 0 else -1; best = max(best, min(sg * ((c[0] - a[0]) * (z - a[1]) - (c[1] - a[1]) * (x - a[0])) / math.dist(a, c) for a, c in zip(q, q[1:] + q[:1])))
            edge = min(edge, best)
    assert edge > -.05, ("geometry outside the taxlot", edge); assert curb > 1.0, ("too close to the curb", curb)
    ground = min(dem(min(p[0] for p in s["lot"]) + i * .5, min(p[1] for p in s["lot"]) + j * .5) for i in range(125) for j in range(125) if any(all(((c[0] - a[0]) * (min(p[1] for p in s["lot"]) + j * .5 - a[1]) - (c[1] - a[1]) * (min(p[0] for p in s["lot"]) + i * .5 - a[0])) >= 0 for a, c in zip(q, q[1:] + q[:1])) for q in s["pieces"])); assert lo[1] <= ground - 1.20, ("skirt", lo[1], ground)
    # drive lanes: no solid marker between knee height and 3.5 m
    for x0, x1, z0, z1 in s["lanes"]:
        g = dem((x0 + x1) / 2, (z0 + z1) / 2)
        for n, p, R, k in MARK:
            if n.startswith(("FLOOR", "SILL")): continue
            cyl_ = n.startswith(("BOLLARD", "POLE")); e = [k[i] / 2 if cyl_ else sum(abs(R[a][i]) * k[a] / 2 for a in range(3)) for i in range(3)]; y0, y1 = (p[1], p[1] + k[1]) if cyl_ else (p[1] - e[1], p[1] + e[1])
            assert not (x0 < p[0] - OX + e[0] and x1 > p[0] - OX - e[0] and z0 < p[2] - OZ + e[2] and z1 > p[2] - OZ - e[2] and y1 > g + .35 and y0 < g + 3.5), ("lane blocked", (x0, x1, z0, z1), n, [round(c, 2) for c in (p[0] - OX, p[1] - g, p[2] - OZ)], k)
    assert kinds.get("BOX", 0) >= 5 and kinds.get("FLOOR", 0) >= 5 and kinds.get("SILL", 0) >= 1 and kinds.get("BOLLARD", 0) >= 8 and kinds.get("POLE", 0) >= 1 and kinds.get("PROP", 0) >= 10; assert len({m[0] for m in MARK}) == len(MARK)
    for n, p, R, k in MARK: assert abs(dot(cross(R[0], R[1]), R[2]) - 1) < 1e-3 and min(k) > 0, (n, "marker basis")
    fm = lambda v: "(" + ", ".join(f"{k:.2f}" for k in v) + ")"; gd = lambda q: f"{q:g}"
    print(f"[{SITE}] {s['glb']}\n  triangles {tris}   {per}\n  by material {mats}   dropped at source {DROPPED}   duplicates 0   degenerate 0\n  bounds {fm(lo)} .. {fm(hi)}\n  survey X {min(fx):.2f}..{max(fx):.2f} Z {min(fz):.2f}..{max(fz):.2f}   canopy top {ch[1]:.2f}, clearance {cl[1] - dem(sum(p[0] for p in cq) / len(cq), sum(p[1] for p in cq) / len(cq)) - LOT:.2f} m")
    print(f"  foundation {ground - lo[1]:.2f} m under the lowest ground   nearest PBOT curb {curb:.2f} m   inside the taxlot by {edge:.2f} m   {len(s['lanes'])} drive lanes clear\n  {s['markers']}: {len(MARK)}  {kinds}")
    print('  "shell_cuts": [' + ", ".join(f"Rect2({', '.join(map(gd, (round(q, 1) for q in c)))})" for c in shell_cuts(SITE)) + '],\n  "old_obbs": [' + ", ".join(f"Vector2({a}, {b})" for a, b in old_obbs(SITE)) + "],")
    assert MIN_TRIS <= tris <= MAX_TRIS, ("triangle budget", tris); return tris, lo, hi


# ------------------------------------------------------------------------------------------------ Blender: materials, objects, export
IMG = {}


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
    assert tris == tris0, (tris, tris0); assert all(abs(a - b) < .01 for a, b in zip(lo + hi, lo0 + hi0)), (lo, hi, lo0, hi0); gl = next(m for m in g["materials"] if m["name"].endswith("GlassClear")); assert gl["alphaMode"] == "BLEND" and abs(gl["pbrMetallicRoughness"]["baseColorFactor"][3] - .28) < .01; assert len(g["images"]) >= 11, len(g["images"])
    tmp = Path(tempfile.mkdtemp(prefix="gas_verify_"))
    try:
        for i, im in enumerate(g["images"]):
            bv = g["bufferViews"][im["bufferView"]]; o = bv.get("byteOffset", 0); raw = blob[o:o + bv["byteLength"]]; assert raw[:8] == b"\x89PNG\r\n\x1a\n", im.get("name"); p = tmp / f"{i}.png"; p.write_bytes(raw); q = bpy.data.images.load(str(p)); q.colorspace_settings.name = "Non-Color"; a = np.empty(len(q.pixels), np.float32); q.pixels.foreach_get(a); a = a.reshape(-1, q.channels)[:, :3]
            print(f"  PNG {im.get('name', i):<30} {q.size[0]}x{q.size[1]}  max {a.max() * 255:.0f}  mean {a.mean() * 255:.0f}  {len(raw) / 1e6:.2f} MB"); assert tuple(q.size) == (N, N) and a.max() > .28, f"{im.get('name')} is black or the wrong size"; bpy.data.images.remove(q)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    print(f"RESULT {path.name}: {tris} tris, {len(g['materials'])} materials, {len(g['images'])} PNGs, {len(kids)} markers, {len(data) / 1e6:.1f} MB, bounds {[round(k, 2) for k in lo]} .. {[round(k, 2) for k in hi]}")


# ------------------------------------------------------------------------------------------------ inspection sheets
# Four views per station in site metres, heights above the forecourt at the target: (camera x, h, z), (target x, h, z), lens, daylight
VIEWS = {"astro": [((35, 3.2, 33), (6, 2.2, 6), 24, 1.0), ((-24, 4.0, -22), (2, 2.0, -3), 22, 1.0), ((15, 1.9, -17), (2, 1.9, -5.5), 20, 1.0), ((22, 2.4, 26), (3, 2.6, 8), 22, .10)],
         "chevron": [((-22, 2.6, 27), (-1, 2.4, 2), 24, 1.0), ((23, 3.6, 21), (-1, 2.0, 2), 24, 1.0), ((-5.5, 1.8, -3.6), (-11.5, 1.5, -13), 20, 1.0), ((-17, 2.2, 22), (-2, 2.5, 3), 22, .10)],
         "burnside76": [((-31, 2.8, -38), (-3, 2.4, -4), 23, 1.0), ((27, 5.0, -33), (-3, 1.8, 4), 22, 1.0), ((-12, 1.9, -1.0), (-1.5, 1.8, 11), 18, 1.0), ((-27, 2.4, -32), (-5, 2.5, -3), 22, .10)]}


def render_sheet(key, prefix):
    """Re-import the exported file into an empty scene and render what the game will get: PREFIX_<station>.png, 2048 x 1536."""
    global OX, OZ
    bpy.ops.wm.read_factory_settings(use_empty=True); s = SITES[key]; OX, OZ = s["at"]; sc_ = bpy.context.scene; B = lambda x, y, z: Vector((x + OX, -(z + OZ), y)); bpy.ops.import_scene.gltf(filepath=str(OUT_DIR / s["glb"]))
    m = bpy.data.materials.new("Street"); m.use_nodes = True; bs = m.node_tree.nodes["Principled BSDF"]; bs.inputs["Base Color"].default_value = (.085, .087, .092, 1); bs.inputs["Roughness"].default_value = .9; me = bpy.data.meshes.new("Street"); k = 24
    me.from_pydata([B(-70 + 140 * i / k, dem(-70 + 140 * i / k, -70 + 140 * j / k) - .03, -70 + 140 * j / k) for j in range(k + 1) for i in range(k + 1)], [], [(j * (k + 1) + i, (j + 1) * (k + 1) + i, (j + 1) * (k + 1) + i + 1, j * (k + 1) + i + 1) for j in range(k) for i in range(k)]); me.materials.append(m); sc_.collection.objects.link(bpy.data.objects.new("Street", me))
    w = bpy.data.worlds.new("Sky"); w.use_nodes = True; bg = w.node_tree.nodes["Background"]; bg.inputs[0].default_value = (.42, .55, .78, 1); sc_.world = w; sun = bpy.data.lights.new("Sun", "SUN"); sun.color = (1, .94, .84); sun.angle = math.radians(2); so = bpy.data.objects.new("Sun", sun); so.rotation_euler = Vector((.50, .52, -.70)).to_track_quat("-Z", "Y").to_euler(); sc_.collection.objects.link(so)
    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam")); sc_.collection.objects.link(cam); sc_.camera = cam; r = sc_.render; r.engine = "CYCLES"; sc_.cycles.samples = 64; sc_.cycles.use_denoising = True; sc_.cycles.transparent_max_bounces = 12; r.resolution_x, r.resolution_y, r.resolution_percentage = 1024, 768, 100; r.image_settings.file_format = "PNG"; sc_.view_settings.view_transform = "AgX"; tiles = []; tmp = Path(tempfile.mkdtemp(prefix="gas_view_"))
    try:
        for i, (at, to, lens, day) in enumerate(VIEWS[key]):
            g = ly(to[0], to[2]); a, b = B(at[0], g + at[1], at[2]), B(to[0], g + to[1], to[2]); cam.location = a; cam.rotation_euler = (b - a).to_track_quat("-Z", "Y").to_euler(); cam.data.lens = lens; sun.energy = 3.4 if day > .5 else 0.0; bg.inputs[1].default_value = .9 * day; p = tmp / f"{i}.png"; r.filepath = str(p); bpy.ops.render.render(write_still=True)
            im = bpy.data.images.load(str(p)); px = np.empty(len(im.pixels), np.float32); im.pixels.foreach_get(px); tiles.append(px.reshape(im.size[1], im.size[0], im.channels)[::-1, :, :3].copy()); bpy.data.images.remove(im)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    out = Path(f"{prefix}_{key}.png"); out.parent.mkdir(parents=True, exist_ok=True); write_png(out, np.vstack([np.hstack(tiles[:2]), np.hstack(tiles[2:])])); print(f"inspection sheet: {out} (2048x1536)")


def build(key):
    begin(key); info = BUILD[key](); finish(); return check_site(info)


def main():
    keys = [arg("--only")] if "--only" in ARGS else list(SITES); assert all(k in SITES for k in keys), f"--only takes one of {', '.join(SITES)}"
    if "--dry-run" in ARGS:
        for k in keys:
            build(k)
            if "--textures" in ARGS: check_textures(k, textures(k))
        print("DRY RUN OK"); return
    if bpy is None or np is None: sys.exit("run this inside Blender, or pass --dry-run")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for k in keys:
        bpy.ops.wm.read_factory_settings(use_empty=True); want = build(k); tmp = Path(tempfile.mkdtemp(prefix="gas_tex_")); out = OUT_DIR / SITES[k]["glb"]
        try:
            to_objects(make_materials(tmp, textures(k))); bpy.context.view_layer.update()
            bpy.ops.export_scene.gltf(filepath=str(out), export_format="GLB", export_yup=True, export_apply=False, export_image_format="AUTO", export_tangents=True, export_vertex_color="ACTIVE", export_all_vertex_colors=False, export_animations=False, export_cameras=False, export_lights=False)
            patch_glb(out); verify_glb(out, want)
        finally: shutil.rmtree(tmp, ignore_errors=True)
    if "--render" in ARGS:
        for k in keys: render_sheet(k, arg("--render"))


if __name__ == "__main__":
    main()
