#!/usr/bin/env python3
"""
V16  EAST SE DIVISION ST  (Woodsman Tavern + Stumptown block, and the TriMet FX2-Division stations)
----------------------------------------------------------------------------------------------------
Blender --background --python-exit-code 1 --python scripts/build_v16_hero_div_woodsman_and_fx2.py [-- --render /tmp/v16_hero_div_sheet]
python3 scripts/build_v16_hero_div_woodsman_and_fx2.py --dry-run    geometry, kerb, clearance, budget and marker checks; plain Python, writes nothing
<python with numpy> ... --dry-run --textures                        also draws every 2048 px sheet and checks it
<any python> ... --dry-run --measure                                also re-reads the road and sidewalk GLBs and compares them with SURF below
Options: --only wood|fx2   --out-dir DIR

  wood  4525-4537 SE Division St  1S2E06CC-12500-B1 (1927)   v16_hero_div_woodsman_block.glb   DivWoodsman_Markers
        4524 SE Division St       1S2E06CC-22200-B1 (1924)
  fx2   12 FX2 platforms, SE 20th to SE 51st                 v16_hero_div_fx2_stations.glb     DivFX2Stations_Markers

Sources (looked at, not invented)
  data/buildings.geojson            both footprints, lidar heights, and every neighbour the platforms must clear
  data/trimet_stops.geojson         the surveyed FX2 stop points; data/osm_fma9.json: the centreline the game's road mesh is built on
  godot_sim/data/sim_runtime.json   DEM, plus the Division lanes and street-name points the centreline is checked against
  roads_v7_seamless.glb, pbot_sidewalks_v4.glb    kerb line and surface heights under every platform (SURF)
  Wikimedia Commons, March 2022, November 2020, December 2024: Woodsman Tavern from SE 46th and along Division; StumptownCoffeeDivision.jpg
  Landscape Forms "TriMet FX2-Division" project photographs (SE 20th, 30th, 82nd): shelter, pylon, arm display, benches, cabinet, rails
  PortlandMaps Summer 2024 ortho    roof plant of the tavern block, roof of the bungalow, where each shelter roof really is

Where the brief and the evidence disagree
  * sim_runtime.json has no road or kerb table, only 140 lane stubs. The centreline comes from osm_fma9.json and is checked against them.
  * There is no FX2 stop at SE 50th. TriMet's pair is at SE 51st (x = 936.5 and 990.4), so the sixth pair stands there.
  * The tavern front is red wire-cut brick with black-painted timber shopfronts, not cedar. Cedar is used inside and on the house.
  * 4524 SE Division is a 1924 bungalow in the middle of the block, not a corner shop, and is modelled as one.
  * FX shelter fins are bright lime and the tactile strip is white. The fins follow the photographs; the emerald #007A33 is on the pylon
    head, the Hop readers and the cabinet band, and the tactile strip is yellow, both as asked.
  * SE 20th westbound has benches and a pylon but no shelter, 1 m from a building in the game. The full platform asked for stands 18 m west.
  * SE 20th eastbound is centred 8 m west of the surveyed point: that is where the 2024 ortho has the shelter, clear of the New Seasons planting bed.
Not photographed: the tavern block's west and north walls, both interiors beyond the glass, and the bungalow's street front (roof from the ortho).

Authored in Godot world metres (x east, y up, z south), exported 1:1, mounts at Vector3.ZERO. Each station is its own node, because the
loader culls by node at 900 m and the corridor is 2.9 km long. Markers: BOX_ walls, FLOOR_ slabs and ramps, POLE_ cylinders, PROP_ furniture.
"""
import json
import math
import random
import shutil
import struct
import sys
import tempfile
import zlib
from array import array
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
BURY = 1.25                                            # foundations go this far under the lowest ground at the walls
SITES = {
    "wood": {"glb": "v16_hero_div_woodsman_block.glb", "pre": "DIVW", "markers": "DivWoodsman_Markers", "tris": (12500, 15500), "ids": ("1S2E06CC-12500-B1", "1S2E06CC-22200-B1"),
             "brief": ((520.2, 550.8, 554.8, 585.4), (520.7, 537.5, 606.7, 625.6)), "mats": ("Walls", "TrimInterior", "Signage", "GlassClear")},
    "fx2": {"glb": "v16_hero_div_fx2_stations.glb", "pre": "FX2", "markers": "DivFX2Stations_Markers", "tris": (10000, 14500), "mats": ("Platform", "Signage", "FritGlass")},
}

# ------------------------------------------------------------------------------------------------ survey data
_o = json.loads((ROOT / "data/station9_location.json").read_text()); LON0, LAT0 = _o["lon"], _o["lat"]; _r = math.radians(LAT0)
KX = 111412.84 * math.cos(_r) - 93.5 * math.cos(3 * _r)                                            # metres per degree, the repo's LocalProjection
KY = 111132.92 - 559.82 * math.cos(2 * _r) + 1.175 * math.cos(4 * _r)
RUNTIME = json.loads((ROOT / "godot_sim/data/sim_runtime.json").read_text()); _rt = RUNTIME["dem"]
_H, _NX, _NY = _rt["heights"], _rt["nx"], _rt["ny"]
if isinstance(_H[0], list): _H = [v for r in _H for v in r]
_DX, _DZ = (_rt["xmax"] - _rt["xmin"]) / (_NX - 1), (_rt["ymax"] - _rt["ymin"]) / (_NY - 1)


def dem(x, z):
    """Same bilinear sample as WorldData._sample_dem()."""
    fx, fy = (x - _rt["xmin"]) / _DX, (-z - _rt["ymin"]) / _DZ
    i, j = max(0, min(_NX - 2, int(fx))), max(0, min(_NY - 2, int(fy))); a, b = fx - i, fy - j; h = lambda p, q: _H[q * _NX + p]
    return (h(i, j) * (1 - a) + h(i + 1, j) * a) * (1 - b) + (h(i, j + 1) * (1 - a) + h(i + 1, j + 1) * a) * b


def local(c): return ((c[0] - LON0) * KX, -(c[1] - LAT0) * KY)


def load_buildings():
    """Every footprint ring along Division, and the full records of the two hero buildings."""
    want = set(SITES["wood"]["ids"]); hero, rings = {}, []
    for f in json.loads((ROOT / "data/buildings.geojson").read_text())["features"]:
        g, p = f["geometry"], f["properties"]
        for poly in g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]:
            ring = [local(c) for c in poly[0]][:-1]
            if 540 < ring[0][1] < 720: rings.append((p["BLDG_ID"], ring))
            if p["BLDG_ID"] in want: hero[p["BLDG_ID"]] = {"ring": ring, "surf": p["SURF_ELEV"] * .3048, "max": p["MAX_HEIGHT"] * .3048, "avg": p["AVG_HEIGHT"] * .3048}
    assert set(hero) == want, want - set(hero); return hero, rings


def load_streets():
    """Division's centreline and every other street near it, from the same OSM extract the road mesh is built on."""
    els = json.loads((ROOT / "data/osm_fma9.json").read_text())["elements"]; pos = {e["id"]: local((e["lon"], e["lat"])) for e in els if e["type"] == "node"}; div, other = [], []
    for e in els:
        t = e.get("tags") or {}; hw = t.get("highway")
        if e["type"] != "way" or hw not in HALF_W: continue
        P = [pos[n] for n in e["nodes"] if n in pos]; main_ = t.get("name") == "Southeast Division Street"
        if main_: div += list(zip(P, P[1:]))
        else: other += [(a, b, HALF_W[hw], t.get("name") or hw) for a, b in zip(P, P[1:]) if 560 < a[1] < 720 or 560 < b[1] < 720]
    return div, other


HALF_W = {"primary": 7.35, "secondary": 6.15, "tertiary": 5.35, "residential": 4.55, "unclassified": 4.55, "living_street": 4.0, "service": 2.6}    # same table as build_v6_pbot_roads_and_streetscape.py
HERO, RINGS = load_buildings()
DIVISION, STREETS = load_streets()


def centre(x):
    """z of the Division St centreline at x."""
    for a, b in DIVISION:
        if min(a[0], b[0]) <= x <= max(a[0], b[0]) and a[0] != b[0]: return a[1] + (b[1] - a[1]) * (x - a[0]) / (b[0] - a[0])
    raise ValueError(f"no Division centreline at x = {x}")


# Rendered street section, metres from the centreline: asphalt edge 6.15, kerb face 6.49, kerb back 6.69, verge, walk 7.69 to 9.29
ROAD_EDGE, KERB = 6.15, 6.40                           # platforms start on the gutter pan, 9 cm in front of the rendered kerb, and bury it
# key: (surveyed TriMet stop, platform centre x, length, side +1 south / -1 north, back edge from the centreline, shelter bays, sign, minutes to Gresham / Downtown)
STATIONS = {
    "20E": ((-1847.5, 651.8), -1855.6, 15.0, 1, 9.00, 4, "20th Ave", 3, 5), "20W": ((-1848.0, 638.7), -1866.0, 15.0, -1, 9.15, 3, "20th Ave", 9, 2),
    "26E": ((-1313.9, 651.9), -1315.0, 15.0, 1, 9.15, 3, "26th Ave", 5, 7), "26W": ((-1373.9, 641.8), -1372.7, 15.0, -1, 9.15, 3, "26th Ave", 11, 4),
    "30E": ((-926.9, 653.1), -940.4, 14.0, 1, 9.15, 3, "30th Ave", 7, 8), "30W": ((-952.0, 643.7), -945.0, 15.0, -1, 9.15, 3, "30th Ave", 12, 6),
    "34E": ((-532.7, 653.5), -536.0, 14.0, 1, 9.15, 3, "34th Ave", 3, 9), "34W": ((-604.4, 645.7), -598.0, 15.0, -1, 9.15, 3, "34th Ave", 8, 5),
    "39E": ((11.6, 656.3), 25.6, 15.0, 1, 9.15, 4, "Chavez Blvd", 6, 10), "39W": ((-55.5, 643.3), -52.4, 14.0, -1, 9.15, 3, "Chavez Blvd", 10, 3),
    "51E": ((990.4, 596.2), 988.5, 15.0, 1, 8.60, 3, "51st Ave", 4, 12), "51W": ((936.5, 584.7), 947.3, 14.0, -1, 9.15, 3, "51st Ave", 13, 7),
}
# Heights read off the game's own street meshes at seven points from the west end to the east end of each platform:
# asphalt 3.0 m and 6.0 m from the centreline, and the highest point of the rendered kerb and walk (None where a driveway gap leaves no walk).
SURF = {
    "20E": ((19.59, 19.611, 19.634, 19.656, 19.678, 19.701, 19.727), (19.537, 19.559, 19.581, 19.603, 19.626, 19.649, 19.676), (None, None, None, None, None, None, None)),
    "20W": ((19.616, 19.62, 19.632, 19.644, 19.661, 19.682, 19.704), (19.656, 19.659, 19.663, 19.667, 19.681, 19.702, 19.725), (None, None, None, None, None, None, None)),
    "26E": ((30.924, 30.972, 31.02, 31.066, 31.111, 31.156, 31.195), (30.842, 30.89, 30.937, 30.982, 31.026, 31.07, 31.107), (None, None, None, None, None, None, 31.256)),
    "26W": ((30.312, 30.318, 30.326, 30.34, 30.355, 30.376, 30.399), (30.372, 30.378, 30.384, 30.39, 30.396, 30.417, 30.439), (30.651, 30.647, 30.643, 30.639, 30.636, 30.654, 30.675)),
    "30E": ((40.394, 40.431, 40.469, 40.513, 40.555, 40.587, 40.619), (40.357, 40.394, 40.43, 40.462, 40.494, 40.525, 40.557), (40.529, 40.563, 40.595, 40.623, 40.651, 40.679, 40.709)),
    "30W": ((40.295, 40.356, 40.414, 40.463, 40.516, 40.574, 40.627), (40.274, 40.335, 40.397, 40.458, 40.517, 40.575, 40.633), (40.457, 40.524, 40.591, 40.658, 40.724, 40.791, 40.857)),
    "34E": ((43.198, 43.221, 43.241, 43.257, 43.273, 43.296, 43.311), (43.137, 43.153, 43.169, 43.186, 43.202, 43.216, 43.23), (43.328, 43.346, 43.365, 43.384, 43.403, 43.415, 43.426)),
    "34W": ((42.705, 42.72, 42.73, 42.742, 42.756, 42.765, 42.771), (42.706, 42.718, 42.729, 42.74, 42.751, 42.758, 42.764), (42.907, 42.923, None, None, None, None, None)),
    "39E": ((46.767, 46.775, 46.789, 46.803, 46.819, 46.835, 46.85), (46.732, 46.739, 46.755, 46.771, 46.787, 46.802, 46.817), (None, None, None, None, None, 46.961, 46.975)),
    "39W": ((46.35, 46.366, 46.375, 46.385, 46.395, 46.401, 46.406), (46.337, 46.355, 46.365, 46.376, 46.386, 46.393, 46.398), (None, None, None, None, None, None, None)),
    "51E": ((59.134, 59.208, 59.288, 59.371, 59.454, 59.528, 59.602), (59.042, 59.116, 59.191, 59.264, 59.338, 59.412, 59.486), (59.19, 59.263, 59.336, 59.41, 59.483, 59.556, 59.629)),
    "51W": ((58.25, 58.309, 58.352, 58.385, 58.42, 58.471, 58.523), (58.315, 58.366, 58.406, 58.439, 58.472, 58.505, 58.538), (58.561, 58.6, 58.625, 58.642, 58.659, 58.676, 58.701)),
}


# ------------------------------------------------------------------------------------------------ colours and vectors
def srgb(r, g, b):
    f = lambda c: (c / 255.0) / 12.92 if c <= 10.31 else ((c / 255.0 + 0.055) / 1.055) ** 2.4
    return (f(r), f(g), f(b), 1.0)


WHITE, OFFW, CREAM = (1.0, 1.0, 1.0, 1.0), srgb(238, 238, 234), srgb(226, 216, 192)
BLACK, CHAR, DARK, STEELG = srgb(28, 29, 32), srgb(64, 66, 72), srgb(46, 48, 54), srgb(150, 154, 160)
ALU, CHROME, GALV, BRASS = srgb(196, 199, 203), srgb(232, 234, 238), srgb(176, 180, 184), srgb(206, 158, 72)
SAFETY, EMERALD, LIME, FXBLUE = srgb(246, 198, 32), srgb(0, 122, 51), srgb(88, 206, 34), srgb(28, 96, 172)     # EMERALD is #007A33; LIME and FXBLUE are read off the photographs
JET, MOULD, RUST, TEAL = srgb(30, 30, 31), srgb(176, 168, 150), srgb(140, 66, 42), srgb(92, 140, 132)            # shopfront paint, cornice, roller door, lamp shades
POT, POTG, BISTRO, WOODY = srgb(74, 58, 54), srgb(92, 92, 94), srgb(128, 136, 144), srgb(176, 124, 76)
GREEN, GREEN2, SAGE, GRASS = srgb(84, 130, 66), srgb(150, 176, 80), srgb(138, 156, 112), srgb(196, 206, 96)
CEDARC, TRIMC, DOORC = srgb(150, 104, 76), srgb(222, 212, 190), srgb(150, 48, 40)                                 # bungalow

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
# Band sheets: each band runs the full width and repeats along u. name: (pixel rows, metres tall, metres wide, repeats upwards)
WALLS = {"BRICK": (768, 3.84, 10.24, True), "SHINGLE": (512, 3.2, 12.8, True), "CEDAR": (384, 2.4, 12.8, True), "STUCCO": (256, 3.2, 12.8, True), "SOLDIER": (128, .24, 4.1, False)}
TRIM = {"COMP": (256, 2.24, 16.0, True), "CONC": (256, 2.0, 16.0, True), "PAINT": (64, .5, 16.0, False), "METAL": (64, .5, 16.0, False), "STEEL": (64, .5, 16.0, False), "RUBBER": (32, .1, 6.4, False), "FLOOR": (256, 1.8, 14.4, True),
        "CEIL": (256, 3.2, 25.6, True), "INWALL": (64, .5, 16.0, False), "ROOF": (384, 6.0, 32.0, True), "WOOD": (128, 1.0, 16.0, True), "BARK": (32, .25, 16.0, True), "PAVE": (192, 1.52, 16.0, True)}
DECK = {"PAVE": (512, 3.0, 12.0, True), "TACT": (256, .61, 4.88, False), "KERBC": (128, .5, 8.0, True), "PAINT": (128, .5, 16.0, False), "STEEL": (128, .5, 16.0, False), "METAL": (128, .5, 16.0, False), "RUBBER": (64, .1, 6.4, False),
        "FIN": (192, .36, 3.84, False), "BUSRED": (512, 3.1, 12.4, True)}


def _rows(*sheets):
    out = {}
    for name, bands in sheets:
        y = 0
        for k, b in bands.items(): out[k] = (name, y, y + b[0]) + b[1:]; y += b[0]
        assert y == N, (name, y)
    return out


BAND = {"wood": _rows(("Walls", WALLS), ("TrimInterior", TRIM)), "fx2": _rows(("Platform", DECK))}
# Signage sheets: pixel rectangles (x, y, w, h), y down; the bottom 64 rows are flat colour swatches
REGIONS = {
    "wood": {"TAVERN": (0, 0, 760, 500), "STUMP": (760, 0, 880, 460), "MENU": (1640, 0, 408, 460), "MARKET": (0, 500, 1024, 176), "PAINTINGS": (1024, 460, 1024, 384), "BOTTLES": (0, 676, 1024, 256),
             "MURAL": (1024, 844, 384, 384), "AFRAME": (1408, 844, 320, 480), "ESPRESSO": (1728, 844, 320, 160), "OPEN": (1728, 1004, 320, 128), "HWIN": (1728, 1132, 256, 320), "BAGS": (0, 932, 1024, 256),
             "CURTAIN": (0, 1188, 512, 256), "BLIND": (512, 1188, 512, 256), "GRILLE": (1024, 1228, 192, 192), "FAN": (1216, 1228, 184, 184), "GILT": (0, 1444, 768, 96), "N4537": (768, 1444, 192, 96), "N4525": (960, 1444, 192, 96),
             "N4524": (1152, 1444, 192, 96), "PARK10": (1408, 1324, 128, 192), "METERS": (1536, 1324, 192, 192), "POSTER": (1728, 1452, 128, 192), "GARAGE": (0, 1540, 512, 384), "HOURS": (512, 1540, 192, 192), "NEWS": (704, 1540, 256, 320),
             "PASTRY": (960, 1540, 512, 192), "STUMPE": (960, 1732, 880, 252), "FASCIA": (1984, 1132, 64, 64)},
    "fx2": dict({"HEAD": (0, 0, 300, 852), "STRIPES": (300, 0, 300, 852), "MAP": (600, 0, 480, 640), "SCHED": (600, 640, 240, 400), "HOP": (840, 640, 240, 320), "BUS": (1080, 0, 448, 1060), "CAB": (1528, 0, 300, 480), "TRASH": (1528, 480, 520, 240),
                 "POST": (1828, 0, 100, 400), "RULES": (1928, 0, 120, 400), "FASCIA": (1984, 400, 64, 64)},
                **{f"LED_{k}": (600 * (i % 2), 1080 + 128 * (i // 2), 600, 128) for i, k in enumerate(STATIONS)}, **{f"NAME_{k}": (1200, 1080 + 110 * i, 560, 110) for i, k in enumerate(("20", "26", "30", "34", "39", "51"))}),
}
GLASSMAP = {"SCREEN": (0, 0, 2048, 1000), "END": (0, 1024, 480, 1000), "TINT": (512, 1024, 512, 512), "CLEAR": (1060, 1024, 400, 400), "FASCIA": (1500, 1024, 64, 64)}      # FritGlass: 512 px per metre
SWATCH = {n: i for i, n in enumerate(["white", "led", "warm", "red", "lime", "emerald", "cream", "yellow", "amber", "ice", "blue", "black", "screen", "navy", "dusk", "offwhite"])}

# ------------------------------------------------------------------------------------------------ mesh buckets
SITE, OBJ, REG, BUCKETS, MARK, DROPPED, RNG = None, "", {}, {}, [], 0, random.Random(9)


def begin(key):
    global SITE, REG, DROPPED, RNG
    SITE = key; REG = REGIONS[key]; BUCKETS.clear(); MARK.clear(); DROPPED = 0; RNG = random.Random(sum(map(ord, key)) * 31)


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
    """Flat convex polygon in a band. out: a vector the visible side must face, otherwise counter-clockwise is trusted. tr: the part of the band to show."""
    mat, y0, y1, hm, wm, rep = BAND[SITE][name]; pts = [tuple(p) for p in pts]; n = normal(pts)
    if len(pts) < 3 or norm(n) < 2e-6: return
    if out is not None and dot(n, out) < 0: pts.reverse(); n = sc(n, -1)
    n = unit(n)
    if axis is not None: s = unit(comb(axis, (-dot(axis, n), n)))
    elif abs(n[1]) > .8: s = (1.0, 0, 0)
    else: s = unit(cross(UP, n))
    t_ax = cross(n, s); S_ = [dot(p, s) / wm for p in pts]; off = math.floor(min(S_)); tt = [dot(p, t_ax) for p in pts]
    vv = lambda t: 1 - (y1 - 1.5 - min(max(t, 0), 1) * (y1 - y0 - 3)) / N
    if rep and tr is None:
        R = [tuple(p) + (u - off, t / hm) for p, u, t in zip(pts, S_, tt)]
        for k in range(math.floor(min(tt) / hm + 1e-6), math.ceil(max(tt) / hm - 1e-6)):
            P = _split(R, k, k + 1)
            if P: emit(mat, [a[:3] for a in P], [(a[3], vv(a[4] - k)) for a in P], col)
    else:
        lo, hi = min(tt), max(tt); a, b = tr or (0, 1)
        emit(mat, pts, [(u - off, vv(a + (b - a) * (t - lo) / max(hi - lo, 1e-6))) for u, t in zip(S_, tt)], col)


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


def frit(region, pts, sub=(0, 0, 1, 1)):
    """Double-sided FX windscreen or roof glass; pts bottom-left, bottom-right, top-right, top-left as read from the lettered side."""
    x, y, w, h = GLASSMAP[region]; q = lambda a, b: ((x + 2 + (w - 4) * a) / N, 1 - (y + h - 2 - (h - 4) * b) / N); emit("FritGlass", pts, [q(sub[0], sub[1]), q(sub[2], sub[1]), q(sub[2], sub[3]), q(sub[0], sub[3])], WHITE)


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
    sw = name[0] == "*"; band = "PAINT" if sw else name; mat, y0, y1, _, wm, _ = BAND[SITE][band]
    for i, p in enumerate(P):
        d = unit(sub(P[min(i + 1, len(P) - 1)], P[max(i - 1, 0)])); s = unit(comb(s, (-dot(s, d), d))); t = cross(d, s); run += norm(sub(p, P[i - 1])) if i else 0
        for k in range(n):
            a = 2 * math.pi * k / n; V_.append(comb(p, (r[i] * math.cos(a), s), (r[i] * math.sin(a), t))); uv.append(((SWATCH[name[1:]] * 64 + 32) / N, 1 - 2016 / N) if sw else (run / wm, 1 - (y0 + 3 + (y1 - y0 - 6) * abs(2 * k / n - 1)) / N))
        if i: F += [((i - 1) * n + k, (i - 1) * n + (k + 1) % n, i * n + (k + 1) % n, i * n + k) for k in range(n)]
    emit("Signage" if sw else mat, V_, uv, col, F, True)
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
    mat, y0, y1, *_ = BAND[SITE]["BARK"]; emit(mat, V_, [(j * .13 % 1, 1 - (y0 + 4 + (j * 23) % (y1 - y0 - 8)) / N) for j in range(len(V_))], [tint(col, .8 + .9 * (p[1] - c[1]) / ry) for p in V_], F, True)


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


def face_wall(c, n, W):
    """Wall frame on one face of an object: c = (x, z) of the face centre, n = outward (x, z)."""
    u = (n[1], -n[0]); return Wall((c[0] - u[0] * W / 2, c[1] - u[1] * W / 2), (c[0] + u[0] * W / 2, c[1] + u[1] * W / 2))


def flat(name, x0, x1, z0, z1, y, col=WHITE, up=True):
    T(name, [(x0, y, z1), (x1, y, z1), (x1, y, z0), (x0, y, z0)], col, UP if up else (0, -1, 0))


def ground(w, u, d=0.0):
    p = w.p(u, 0, d); return dem(p[0], p[2])


def slab_marker(a, b, c, d, t=.25):
    """Oriented floor collider under the quad a b c d (top face, a-b along its first axis, d beside a)."""
    X, Z = sub(b, a), sub(a, d); up = unit(cross(Z, X)); m = sc(add(add(a, b), add(c, d)), .25); ux = unit(X); mark("FLOOR", comb(m, (-t / 2, up)), (ux, up, cross(ux, up)), (norm(X), t, norm(Z)))


# ================================================================================================ A. WOODSMAN TAVERN + STUMPTOWN
T_W = .30                                              # masonry thickness
F_W = 50.98                                            # shop floor: level with the public walk at the tavern door
HEAD, TOP, ROOFDECK = F_W + 2.74, 55.42, 54.90         # shopfront heads (photographs), parapet (lidar maximum), roof (lidar average)
CEIL_W = F_W + 3.35


def lamp_shade(w, u, v, reach=.62, col=TEAL):
    """Enamelled gooseneck lamp."""
    part("Facade"); tube("METAL", [w.p(u, v, 0), w.p(u, v + .30, reach * .3), w.p(u, v + .32, reach * .75), w.p(u, v + .10, reach)], .017, 4, BLACK); w.b("METAL", u - .06, u + .06, v - .07, v + .07, 0, .04, BLACK)
    a, b = w.p(u, v + .10, reach), w.p(u, v - .10, reach); cyl("METAL", a, b, .05, .19, 8, col, False); E("warm", [add(b, (.17 * math.cos(.7854 * k), .01, .17 * math.sin(.7854 * k))) for k in range(8)], (0, -1, 0))


def blade(west, east, outline, O, R, depth, side, hub=None):
    """Two-faced projecting sign. outline: (out from the wall, up) in metres about O, R points away from the wall. Each face has its own artwork."""
    W, H = max(q[0] for q in outline), max(q[1] for q in outline); nn = cross(R, UP); n = len(outline); at = lambda a, b, k: comb(O, (a, R), (b, UP), (k * depth / 2, nn))
    for reg, k in ((west, 1), (east, -1)):
        pts = list(outline) + ([hub] if hub else []); P = [at(a, b, k) for a, b in pts]; uv = [_uv(reg, a / W if k > 0 else 1 - a / W, b / H) for a, b in pts]; F = [(n, j, (j + 1) % n) for j in range(n)] if hub else [tuple(range(n))]; emit("Signage", P, uv, WHITE, F if k > 0 else [f[::-1] for f in F])
    for (a, b), (c, d) in zip(outline, outline[1:] + outline[:1]): skin(side[0], [at(a, b, 1), at(a, b, -1), at(c, d, -1), at(c, d, 1)], side[1], comb((0, 0, 0), (d - b, R), (a - c, UP)))


def reveal(w, a, b, c, d, col):
    for u, o in ((a, w.u), (b, sc(w.u, -1))): skin("PAINT", [w.p(u, c, 0), w.p(u, c, -T_W), w.p(u, d, -T_W), w.p(u, d, 0)], col, o)
    skin("PAINT", [w.p(a, d, 0), w.p(b, d, 0), w.p(b, d, -T_W), w.p(a, d, -T_W)], col, (0, -1, 0))


def shopfront(w, a, b, c, d, n, tn=4, tv=.72, col=JET):
    """Timber shopfront: n lights under a transom of small panes. tn: panes per transom light, tv: transom height."""
    part("Facade"); reveal(w, a, b, c, d, col); w.b("PAINT", a, b, c - .05, c + .07, -T_W, .05, col, bottom=True); f = .085; t = d - tv
    for v0, v1, e in ((c + .07, c + .15, 0), (t - .07, t + .07, .03), (d - .09, d, 0)): w.b("PAINT", a, b, v0, v1, -.19, -.07 + e, col, ends=False, bottom=True, back=True)
    for k in range(n + 1): u = a + (b - a - f) * k / n; w.b("PAINT", u, u + f, c + .15, t - .07, -.19, -.07, col, top=False, back=True); w.b("PAINT", u, u + f, t + .07, d - .09, -.19, -.07, col, top=False, back=True)
    L = (b - a - f) / n
    for k in range(n):
        for j in range(1, tn): u = a + f + k * L + (L - f) * j / tn; w.q("PAINT", u - .016, u + .016, t + .07, d - .09, -.11, col)
    glass(w.r(a + f, b - f, c + .15, t - .07, -.14), w.n); glass(w.r(a + f, b - f, t + .07, d - .09, -.14), w.n)


def shopdoor(w, a, b, c, d, col=JET, swing=0.0, tv=.72, tn=3, dd=-.12):
    """Glazed door under a transom. swing: radians the leaf stands open, hinged at a, outward for positive."""
    part("Facade"); t = d - tv; f = .07
    for u in (a, b - f): w.b("PAINT", u, u + f, c, d, dd - .07, dd + .05, col, top=False, back=True)
    for v0, v1 in ((t - .07, t + .07), (d - .09, d)): w.b("PAINT", a + f, b - f, v0, v1, dd - .07, dd + .05, col, ends=False, bottom=True, back=True)
    for j in range(1, tn): u = a + f + (b - a - 2 * f) * j / tn; w.q("PAINT", u - .016, u + .016, t + .07, d - .09, dd + .03, col)
    glass(w.r(a + f, b - f, t + .07, d - .09, dd), w.n); p, q = w.p(a + f, 0, dd), (b - a - 2 * f); cs, sn = math.cos(swing), math.sin(swing); e = comb(p, (q * cs, w.u), (q * sn, w.n)); L = Wall((p[0], p[2]), (e[0], e[2])); h = t - .07
    for u0, u1, v0, v1 in ((0, q, c + .02, c + .30), (0, q, h - .14, h - .01), (0, .11, c + .30, h - .14), (q - .11, q, c + .30, h - .14)): L.b("PAINT", u0, u1, v0, v1, -.025, .025, col, bottom=True, back=True)
    glass(L.r(.11, q - .11, c + .30, h - .14, 0), L.n); L.b("METAL", q - .09, q - .05, c + .85, c + 1.25, .025, .07, BRASS); L.b("METAL", q - .09, q - .05, c + .85, c + 1.25, -.07, -.025, BRASS, back=True); L.b("METAL", .04, q - .04, c + .05, c + .24, .025, .03, BRASS, ends=False)


def entry_ramp(w, a, b, F, d0=0.0, D=1.30):
    """Flush concrete approach from the public walk to a threshold, with a matching tilted floor collider."""
    part("Pavement"); P = [w.p(a, F + .004, d0), w.p(b, F + .004, d0)]; g = [max(ground(w, u, D) + .225, F - .30) for u in (b, a)]; P += [w.p(b, min(g[0], F), D), w.p(a, min(g[1], F), D)]; T("CONC", P, OFFW, UP)
    for i, j, o in ((0, 3, sc(w.u, -1)), (1, 2, w.u)): T("CONC", [(P[i][0], P[i][1] - .5, P[i][2]), (P[j][0], P[j][1] - .5, P[j][2]), P[j], P[i]], OFFW, o)
    h = [w.p(a, ground(w, a, D), D), w.p(b, ground(w, b, D), D), w.p(b, F, d0), w.p(a, F, d0)]; slab_marker(*h)


def paving(w, u0, u1, d1, lift):
    """Strip of walk between the wall and the inner edge of the rendered public walk."""
    part("Pavement"); n = max(1, round((u1 - u0) / 5.5)); g = lambda u, d: w.p(u, ground(w, u, d) + lift, d)
    for k in range(n): a, b = u0 + (u1 - u0) * k / n, u0 + (u1 - u0) * (k + 1) / n; T("PAVE", [g(a, d1), g(b, d1), g(b, 0), g(a, 0)], OFFW, UP)
    slab_marker(g(u0, d1), g(u1, d1), g(u1, 0), g(u0, 0))


def pot(x, z, y, col, r=.36, h=.66, kind=0):
    """Tall tapered planter: kind 0 spiky grass, 1 clipped evergreen, 2 loose shrub over grass."""
    part("Planting"); cyl("PAINT", (x, y - .05, z), (x, y + h, z), r * .68, r, 9, col, False); skin("BARK", [(x + r * .97 * math.cos(.69813 * k), y + h - .03, z + r * .97 * math.sin(.69813 * k)) for k in range(9)], WHITE, UP); t = y + h - .05
    if kind: blob((x, t, z), r * .95, .62 if kind == 1 else .48, GREEN if kind == 1 else SAGE, 7); blob((x + r * .3, t + .30, z - r * .2), r * .55, .48, GREEN2 if kind == 2 else GREEN, 6)
    for k in range(0 if kind == 1 else 14 if kind == 0 else 8):
        a = 2.39996 * k + x; q = r * (.8 + .5 * RNG.random()); c = (x + .10 * math.cos(a), t, z + .10 * math.sin(a)); m = (x + q * .7 * math.cos(a), t + .36 + .12 * (k % 3), z + q * .7 * math.sin(a)); e = (x + q * 1.35 * math.cos(a), t + .30 + .10 * (k % 3), z + q * 1.35 * math.sin(a)); s = (.022 * math.sin(a), 0, -.022 * math.cos(a)); g = GRASS if k % 2 else GREEN2
        P = [sub(c, s), add(c, s), add(m, s), sub(m, s)]; skin("PAINT", P, g); skin("PAINT", P[::-1], tint(g, .7)); P = [sub(m, s), add(m, s), e]; skin("PAINT", P, g); skin("PAINT", P[::-1], tint(g, .7))
    mark("PROP", (x, y + h / 2, z), AXES, (2 * r, h, 2 * r))


def seat(x, z, y, t, col, band="PAINT", stool=False):
    R = yaw(t); P = lambda a, h, b: comb((x, y + h, z), (a, R[0]), (b, R[2]))
    if stool: cyl("WOOD", P(0, .70, 0), P(0, .75, 0), .17, .17, 7, col); tube("METAL", [P(0, 0, 0), P(0, .03, 0), P(0, .03, 0), P(0, .70, 0)], [.19, .17, .03, .03], 5, BRASS); return
    box(band, P(0, .45, 0), (.42, .035, .42), col, R, ""); box(band, P(0, .67, -.205), (.42, .42, .03), col, R, "b")
    for a in (-.19, .19):
        for b in (-.19, .19): beam("METAL", P(a, 0, b), P(a * .95, .44, b * .95), .028, .028, tint(col, .8))


def bistro(x, z, y, t, col=BISTRO, n=2, top="STEEL", r=.36, name="Seating"):
    part(name); cyl(top, (x, y + .72, z), (x, y + .75, z), r, r, 12, col if top == "STEEL" else WOODY); tube("METAL", [(x, y, z), (x, y + .03, z), (x, y + .03, z), (x, y + .72, z)], [.25, .23, .035, .035], 8, STEELG)
    for k in range(n): a = t + 6.2832 * k / n; seat(x + .66 * math.sin(a), z + .66 * math.cos(a), y, a + math.pi, col if top == "STEEL" else tint(WOODY, .6))
    mark("PROP", (x, y + .4, z), AXES, (.8, .8, .8))


def place(x, z, y, n=2, r=.19, candle=True):
    """What is on a table: plates or cups round a candle glass."""
    part("Interior")
    for k in range(n): a = 6.2832 * k / n + x; c = (x + r * math.cos(a), y, z + r * math.sin(a)); cyl("PAINT", c, add(c, (0, .018, 0)), .07, .10, 8, OFFW); q = add(c, (.10 * math.sin(a), 0, .10 * math.cos(a))); cyl("PAINT", q, add(q, (0, .09, 0)), .028, .038, 6, srgb(188, 200, 204))
    if candle: cyl("*amber", (x, y, z), (x, y + .09, z), .035, .04, 6, WHITE)


def bentwood(x, z, y, t, col):
    """Hooped cafe chair."""
    R = yaw(t); P = lambda a, h, b: comb((x, y + h, z), (a, R[0]), (b, R[2])); cyl("WOOD", P(0, .43, 0), P(0, .465, 0), .20, .20, 10, col); tube("WOOD", [P(-.18, .45, -.10), P(-.17, .75, -.17), P(0, .90, -.20), P(.17, .75, -.17), P(.18, .45, -.10)], .014, 4, col)
    for a, b in ((-.15, .13), (.15, .13), (-.14, -.14), (.14, -.14)): beam("WOOD", P(a * 1.15, 0, b * 1.15), P(a, .44, b), .026, .026, col)


def lamp_drop(x, z, F, C, drop=1.05, col=BLACK, r=.20):
    part("Interior"); beam("RUBBER", (x, C, z), (x, C - drop, z), .02, .02, BLACK); cyl("METAL", (x, C - drop + .02, z), (x, C - drop - .18, z), .05, r, 8, col, False); E("warm", [(x + r * .92 * math.cos(.7854 * k), C - drop - .16, z + r * .92 * math.sin(.7854 * k)) for k in range(8)], (0, -1, 0))


def counter(w, u0, u1, F, d0, d1, h, front, top="WOOD", tc=WOODY, rail=False):
    part("Interior"); w.b(front[0], u0, u1, F, F + h, d0, d1, front[1], back=True, top=False); w.b(top, u0 - .05, u1 + .05, F + h, F + h + .05, d0 - .04, d1 + .07, tc, bottom=True, back=True); solid(w, u0, u1, F, F + h, d0, d1, "PROP")
    for k in range(1, max(2, round((u1 - u0) / .8))): u = u0 + (u1 - u0) * k / max(2, round((u1 - u0) / .8)); w.q("PAINT", u - .02, u + .02, F + .12, F + h - .06, d1 + .004, tint(front[1], .45))
    if rail: tube("METAL", [w.p(u0, F + .18, d1 + .14), w.p(u1, F + .18, d1 + .14)], .022, 5, BRASS)


def room(x0, x1, z0, z1, F, C, floor, fc, lining, lc):
    """Floor, ceiling and three lined walls; the shopfront is the fourth side. Returns the back wall, west wall and east wall frames."""
    part("Interior"); T(floor, [(x0, F, z1), (x1, F, z1), (x1, F, z0), (x0, F, z0)], fc, UP); T("CEIL", [(x0, C, z0), (x1, C, z0), (x1, C, z1), (x0, C, z1)], tint(OFFW, .62), (0, -1, 0)); W = (Wall((x0, z0), (x1, z0)), Wall((x0, z1), (x0, z0)), Wall((x1, z0), (x1, z1)))
    for w in W: w.q(lining, 0, w.L, F, F + 1.15, 0, lc); w.q("INWALL", 0, w.L, F + 1.15, C, 0, OFFW); w.b("WOOD", 0, w.L, F + 1.13, F + 1.19, 0, .03, tint(lc, .8), ends=False)
    solid(W[0], 0, W[0].L, F, C, -.15, 0); mark("FLOOR", ((x0 + x1) / 2, F - .15, (z0 + z1) / 2), AXES, (x1 - x0, .30, z1 - z0)); return W


def tavern_block():
    b = HERO["1S2E06CC-12500-B1"]; R = b["ring"]; xs, zs = [p[0] for p in R], [p[1] for p in R]; sw, se, ne, nw = (min(R, key=lambda p: p[0] - p[1]), max(R, key=lambda p: p[0] + p[1]), max(R, key=lambda p: p[0] - p[1]), min(R, key=lambda p: p[0] + p[1]))
    S_, E_, N_, W_ = Wall(sw, se), Wall(se, ne), Wall(ne, nw), Wall(nw, sw); base = min(dem(a[0] + (c[0] - a[0]) * k / 40, a[1] + (c[1] - a[1]) * k / 40) for a, c in zip(R, R[1:] + R[:1]) for k in range(40)); BOT = base - BURY; SILL = F_W + .45
    # --- openings: (u0, u1, v0, v1). South front left to right as in the photographs: roller door, Stumptown, tasting annex, market, tavern window, tavern entry
    south = [(.55, 3.15, F_W - .22, HEAD), (3.75, 6.15, SILL, HEAD), (6.15, 7.20, F_W, HEAD), (7.20, 8.75, SILL, HEAD), (9.35, 13.55, SILL, HEAD), (14.15, 16.10, SILL, HEAD), (16.10, 17.15, F_W, HEAD), (17.15, 19.15, SILL, HEAD), (19.75, 23.95, SILL, HEAD), (24.55, 26.35, F_W, HEAD), (26.35, 29.82, SILL, HEAD)]
    east = [(.75, 4.05, SILL, HEAD), (13.20, 14.10, F_W + 1.0, HEAD), (15.10, 16.15, F_W, HEAD), (16.15, 18.75, SILL, HEAD), (19.90, 22.50, F_W - .35, F_W + 2.5), (24.60, 27.60, F_W + 1.2, HEAD)]
    west = [(6.0, 7.6, F_W + 1.7, F_W + 2.5), (12.0, 13.6, F_W + 1.7, F_W + 2.5)]; north = [(18.0, 19.0, F_W - .5, F_W + 1.6)]
    for w, ops in ((S_, south), (E_, east), (N_, north), (W_, west)):
        part("Facade"); panels(w, 0, w.L, BOT, TOP - .12, ops, lambda a, c, v0, v1, w=w: w.q("BRICK", a, c, v0, v1))
        u = 0.0                                        # wall colliders: full height between doors, lintels over them
        for a, c, v0, v1 in sorted(o for o in ops if o[2] <= F_W and o not in (south[0], east[4])) + [(w.L, w.L, 0, 0)]:
            if a - u > .05: solid(w, u, a, BOT, TOP, -T_W, 0)
            if c > a: solid(w, a, c, v1, TOP, -T_W, 0)
            u = c
    for w in (S_, E_):                                 # soldier course over the heads, header course, moulded cornice, black coping
        part("Facade"); w.b("SOLDIER", 0, w.L, HEAD, HEAD + .24, 0, .018, WHITE, ends=False, bottom=True); w.b("SOLDIER", 0, w.L, TOP - .60, TOP - .47, 0, .022, tint(WHITE, .92), ends=False, bottom=True)
        m = (0.0, 1.0) if w is S_ else (1.0, 0.0)
        for p, q, c in (((.0, TOP - .47), (.07, TOP - .40), MOULD), ((.07, TOP - .40), (.07, TOP - .33), MOULD), ((.07, TOP - .33), (.17, TOP - .20), MOULD), ((.17, TOP - .20), (.17, TOP - .13), MOULD), ((.17, TOP - .13), (.20, TOP - .13), JET), ((.20, TOP - .13), (.20, TOP), JET), ((.20, TOP), (-T_W, TOP), JET)): w.sweep("CONC" if c is MOULD else "METAL", p, q, c, m)
        for u in (0, w.L): skin("CONC", [w.p(u, v, d) for d, v in ((0, TOP - .47), (.07, TOP - .40), (.07, TOP - .33), (.17, TOP - .20), (.20, TOP - .13), (.20, TOP), (0, TOP))], MOULD, sc(w.u, -1 if u == 0 else 1)) if (w is S_ and u == 0) or (w is E_ and u > 0) else None
    for w in (N_, W_): part("Facade"); w.b("METAL", 0, w.L, TOP - .12, TOP, -T_W, .05, JET, bottom=True)
    for w in (S_, E_, N_, W_): part("Roof"); skin("STUCCO", w.r(T_W, w.L - T_W, ROOFDECK - .02, TOP, -T_W), OFFW, sc(w.n, -1))
    # --- shopfronts
    for w, ops, n in ((S_, (south[1],), 2), (S_, (south[3],), 2), (S_, (south[4],), 5)):                            # Stumptown: plain two-tier steel sash, as photographed
        for a, c, v0, v1 in ops: shopfront(w, a, c, v0, v1, n, 1, 1.05)
    for a, c, v0, v1, n in ((*south[5], 2), (*south[7], 2), (*south[8], 3), (*south[10], 2)): shopfront(S_, a, c, v0, v1, n, 4 if n == 2 else 3)
    for a, c, v0, v1, n in ((*east[0], 2), (*east[3], 2), (*east[5], 3)): shopfront(E_, a, c, v0, v1, n, 4)
    shopfront(E_, *east[1], 1, 2)
    for w in (W_,):
        for o in west: part("Facade"); reveal(w, *o, JET); w.q("*dusk", *o, -.2); S("GRILLE", w.r(*o, -.17), tint(WHITE, .6))
    reveal(S_, *south[2], JET); shopdoor(S_, *south[2], swing=1.35, tv=1.05, tn=1); reveal(S_, *south[6], JET); shopdoor(S_, *south[6]); reveal(E_, *east[2], JET); shopdoor(E_, *east[2]); reveal(N_, *north[0], CHAR); part("Facade"); N_.q("PAINT", *north[0], -.15, STEELG); N_.b("METAL", 18.08, 18.12, F_W + .4, F_W + .6, -.15, -.09, CHROME)
    a, c, v0, v1 = south[0]; part("Facade"); reveal(S_, a, c, v0, v1, RUST); S("GARAGE", S_.r(a + .14, c - .14, v0, v1 - .22, -.20))                         # rust-red sectional door in a moulded frame
    for u in (a, c - .14): S_.b("PAINT", u, u + .14, v0, v1, -.20, .05, RUST)
    S_.b("PAINT", a - .05, c + .05, v1 - .22, v1 + .04, -.20, .09, RUST, bottom=True); S_.b("PAINT", a - .09, c + .09, v1 + .04, v1 + .09, 0, .14, RUST, bottom=True)
    a, c, v0, v1 = east[4]; reveal(E_, a, c, v0, v1, CHAR); part("Signs"); S("MURAL", E_.r(a, c, v0, v1, -.14))
    # --- tavern entry: a dark timber-lined recess with the door at the back
    a, c, v0, v1 = south[9]; D = 1.45; part("Facade"); L = Wall((S_.p(a, 0, 0)[0], S_.p(a, 0, 0)[2]), (S_.p(a, 0, -D)[0], S_.p(a, 0, -D)[2])); R_ = Wall((S_.p(c, 0, -D)[0], S_.p(c, 0, -D)[2]), (S_.p(c, 0, 0)[0], S_.p(c, 0, 0)[2]))
    for w in (L, R_):
        w.q("CEDAR", 0, D, v0, v1, 0, tint(WHITE, .16)); solid(w, 0, D, v0, v1, -.08, 0)
        for u in (.10, .78): w.b("PAINT", u, u + .56, v0 + .25, v0 + 1.75, 0, .018, JET); w.b("PAINT", u, u + .56, v0 + 1.90, v0 + 2.55, 0, .018, JET)
    T("FLOOR", [S_.p(a, F_W + .003, 0), S_.p(c, F_W + .003, 0), S_.p(c, F_W + .003, -D), S_.p(a, F_W + .003, -D)], tint(WHITE, .5), UP); skin("PAINT", [S_.p(a, v1, 0), S_.p(c, v1, 0), S_.p(c, v1, -D), S_.p(a, v1, -D)], JET, (0, -1, 0)); S_.q("PAINT", a, a + .42, v0, v1, -D, JET); S_.q("PAINT", c - .33, c, v0, v1, -D, JET); shopdoor(S_, a + .42, c - .33, v0, v1, tn=3, dd=-D, swing=-1.2)
    solid(S_, a, a + .42, v0, v1, -D - .1, -D); solid(S_, c - .33, c, v0, v1, -D - .1, -D); part("Signs"); S("N4537", S_.r(c + .14, c + .50, HEAD - 1.02, HEAD - .84, -.13)); S("N4525", S_.r(6.35, 6.71, HEAD - 1.16, HEAD - .98, -.065)); S("GILT", S_.r(a + .18, c - .18, HEAD + .03, HEAD + .21, .024))
    q = S_.p((a + c) / 2, HEAD, -.55); lamp_drop(q[0], q[2], F_W, HEAD, .12, srgb(190, 96, 44), .17)
    for w, u0, u1, d0, F in ((S_, 24.55, 26.35, 0, F_W), (S_, 6.15, 7.20, 0, F_W), (S_, 16.10, 17.15, 0, F_W), (E_, 15.10, 16.15, 0, F_W)): entry_ramp(w, u0, u1, F, d0)
    # --- signs
    part("Signs"); r = [(x + .95, y + .625) for x, y in rrect(1.90, 1.25, .14, 3)]; O = S_.p(24.22, F_W + 2.98, .22); blade("TAVERN", "TAVERN", r, O, S_.n, .24, ("METAL", JET))
    for v in (3.20, 3.98): S_.b("METAL", 24.14, 24.30, F_W + v - .06, F_W + v + .06, 0, .24, BLACK, bottom=True)
    for u in (22.9, 25.5): tube("METAL", [S_.p(u, TOP - .68, .01), S_.p(24.22, F_W + 4.20, 1.75)], .008, 3, STEELG)
    k = (2.20, 1.15); r = [(x * k[0], y * k[1]) for x, y in ((0, .04), (.03, 0), (.48, 0), (.54, .05), (.56, .16), (.60, .22), (.70, .24), (.75, .30), (.77, .42), (.82, .47), (.93, .50), (.985, .58), (1, .72), (.985, .86), (.95, .97), (.90, 1), (.04, .93), (0, .89))]
    O = S_.p(5.15, F_W + 2.98, .22); blade("STUMP", "STUMPE", r, O, S_.n, .24, ("PAINT", srgb(34, 74, 48)), (.95, .56))
    for v in (3.15, 3.90): S_.b("METAL", 5.07, 5.23, F_W + v - .06, F_W + v + .06, 0, .24, BLACK, bottom=True)
    for u in (3.6, 6.7): tube("METAL", [S_.p(u, TOP - .68, .01), S_.p(5.15, F_W + 4.10, 1.9)], .008, 3, STEELG)
    S_.b("PAINT", 14.97, 18.33, F_W + 3.12, F_W + 3.72, 0, .07, MOULD, bottom=True); S("MARKET", S_.r(15.03, 18.27, F_W + 3.15, F_W + 3.69, .075)); S("OPEN", S_.r(7.45, 8.05, SILL + .95, SILL + 1.19, -.21)); S("HOURS", S_.r(17.35, 17.63, SILL + .75, SILL + 1.03, -.13)); S("POSTER", S_.r(4.95, 5.25, SILL + .55, SILL + 1.0, -.13))
    for u in (15.4, 16.65, 17.9): lamp_shade(S_, u, F_W + 3.92)
    lamp_shade(S_, 11.45, F_W + 3.30)
    for u in (1.55, 6.6, 10.4, 14.6, 17.4, 21.2): lamp_shade(E_, u, F_W + 3.45)
    # --- electrical gear and downspouts on SE 46th
    part("Facade"); g = ground(E_, 10.6) + .15
    for u, v, wd, h, d, c in ((9.55, 1.1, .55, 1.05, .22, STEELG), (10.15, .75, .48, 1.5, .28, STEELG), (10.70, 1.15, .40, .55, .20, RUST), (11.15, .95, .48, .95, .24, RUST), (11.70, 1.25, .36, .50, .18, RUST)): E_.b("METAL", u, u + wd, g + v, g + v + h, 0, d, c, bottom=True); tube("METAL", [E_.p(u + wd / 2, g + v + h, .09), E_.p(u + wd / 2, TOP - .75, .09)], .025, 4, c)
    S("METERS", E_.r(10.19, 10.59, g + 1.55, g + 1.95, .285))
    for w, u, c in ((E_, 9.2, STEELG), (E_, 23.6, STEELG), (W_, 3.0, CHAR), (W_, 24.0, CHAR), (N_, 8.0, CHAR), (S_, 9.05, tint(RUST, .5))): tube("METAL", [w.p(u, TOP - .75, .07), w.p(u, ground(w, u) + .1, .07)], .045, 6, c); w.b("METAL", u - .12, u + .12, TOP - .85, TOP - .62, 0, .16, c, bottom=True)
    # --- roof: white membrane and plant where the 2024 ortho shows them
    part("Roof"); x0, x1, z0, z1 = sw[0] + T_W, se[0] - T_W, nw[1] + T_W, sw[1] - T_W + .08; flat("ROOF", x0, x1, z0, z1, ROOFDECK); mark("FLOOR", ((x0 + x1) / 2, ROOFDECK - .125, (z0 + z1) / 2), AXES, (x1 - x0, .25, z1 - z0)); O_ = lambda px, py: (508 + px / 21.25, 550.3 + py / 21.25)
    for px, py, sx, sz in ((317, 190, 1.1, 2.3), (319, 350, 1.1, 2.4), (360, 533, .9, 2.3), (455, 520, .9, 2.4), (581, 515, 1.1, 2.5), (651, 274, 2.3, 1.1), (361, 690, .9, 2.4), (816, 505, 1.1, 4.4)):
        x, z = O_(px, py); box("METAL", (x, ROOFDECK + .13, z), (sx, .26, sz), OFFW, skip="bt"); E("ice" if sz < 4 else "offwhite", [(x + a * sx / 2, ROOFDECK + .26 + (.16 if b < 0 else 0), z + b * sz / 2) for a, b in ((-1, 1), (1, 1), (1, -1), (-1, -1))], UP)
        for s in (-1, 1): skin("METAL", [(x + s * sx / 2, ROOFDECK + .26, z + sz / 2), (x + s * sx / 2, ROOFDECK + .26, z - sz / 2), (x + s * sx / 2, ROOFDECK + .42, z - sz / 2)], OFFW, (s, 0, 0))
        skin("METAL", [(x - sx / 2, ROOFDECK + .26, z - sz / 2), (x + sx / 2, ROOFDECK + .26, z - sz / 2), (x + sx / 2, ROOFDECK + .42, z - sz / 2), (x - sx / 2, ROOFDECK + .42, z - sz / 2)], OFFW, (0, 0, -1))
    for px, py in ((525, 535), (670, 578), (772, 628)):
        x, z = O_(px, py); y = ROOFDECK; box("METAL", (x, y + .06, z), (2.2, .12, 1.3), GALV, skip="bt"); box("METAL", (x, y + .62, z), (2.1, 1.0, 1.2), srgb(214, 206, 184)); t = y + 1.12
        for s in (-1, 1): S("GRILLE", [(x - s * .95, y + .22, z + s * .604), (x + s * .1, y + .22, z + s * .604), (x + s * .1, y + 1.04, z + s * .604), (x - s * .95, y + 1.04, z + s * .604)])
        cyl("METAL", (x + .5, t, z), (x + .5, t + .09, z), .44, .44, 10, CHAR, False); S("FAN", [(x + .5 + a * .41, t + .07, z - b * .41) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]); mark("PROP", (x, y + .6, z), AXES, (2.1, 1.2, 1.2))
    x, z = O_(612, 560); beam("METAL", (x, ROOFDECK + .5, z), (x, ROOFDECK + .5, z + 4.4), .55, .5, GALV, True); cyl("METAL", (x, ROOFDECK, z - .5), (x, ROOFDECK + .8, z - .5), .42, .42, 10, GALV, False); cyl("METAL", (x, ROOFDECK + .8, z - .5), (x, ROOFDECK + 1.1, z - .5), .55, .30, 10, GALV)      # kitchen exhaust
    for px, py, h in ((725, 430, .9), (762, 430, 1.0), (840, 437, .7), (690, 350, .5), (434, 580, .6), (434, 635, .6), (532, 595, .6), (366, 600, .8), (752, 585, .5), (672, 468, .5)): x, z = O_(px, py); tube("METAL", [(x, ROOFDECK - .05, z), (x, ROOFDECK + h, z), (x, ROOFDECK + h, z), (x, ROOFDECK + h + .12, z)], [.09, .09, .18, .05], 6, GALV)
    # --- Stumptown: counter, machine, menu, bags, drum roaster in the annex window
    X = lambda u: S_.p(u, 0, 0)[0]; zf = sw[1] - T_W - .02; B, Lw, Rw = room(X(3.35), X(13.80), zf - 8.2, zf, F_W, CEIL_W, "CONC", srgb(196, 184, 168), "CEDAR", srgb(200, 150, 112)); part("Interior")
    counter(B, .9, 7.2, F_W, 2.5, 3.25, 1.05, ("CEDAR", srgb(206, 150, 104)), "STEEL", OFFW); counter(B, .4, 7.6, F_W, .05, .65, .92, ("PAINT", DARK), "WOOD", tint(WOODY, .8)); part("Interior"); B.b("STEEL", 2.0, 3.35, F_W + 1.12, F_W + 1.58, 2.62, 3.14, OFFW, bottom=True, back=True); S("ESPRESSO", B.r(2.02, 3.33, F_W + 1.12, F_W + 1.58, 3.145))
    for u in (2.12, 2.62, 3.12): cyl("METAL", B.p(u, F_W + 1.20, 3.10), B.p(u, F_W + 1.27, 3.28), .03, .03, 6, CHROME)
    for u in (1.35, 1.65): B.b("PAINT", u, u + .2, F_W + 1.10, F_W + 1.50, 2.7, 3.0, BLACK); cyl("METAL", B.p(u + .1, F_W + 1.50, 2.85), B.p(u + .1, F_W + 1.72, 2.85), .05, .11, 7, srgb(96, 60, 40))
    S("PASTRY", B.r(4.3, 5.8, F_W + 1.13, F_W + 1.55, 2.95)); glass(B.r(4.25, 5.85, F_W + 1.10, F_W + 1.60, 3.18), B.n); B.b("STEEL", 4.25, 5.85, F_W + 1.60, F_W + 1.63, 2.6, 3.2, OFFW, bottom=True); S("MENU", B.r(1.2, 2.9, F_W + 1.30, F_W + 3.1, .03)); S("BAGS", B.r(3.2, 7.4, F_W + 1.25, F_W + 2.30, .10))
    for v in (1.23, 1.76, 2.30): B.b("WOOD", 3.15, 7.45, F_W + v, F_W + v + .04, 0, .34, WOODY, bottom=True)
    c = B.p(8.9, F_W, 5.9); part("Interior"); cyl("METAL", add(c, (-.35, .95, 0)), add(c, (.45, .95, 0)), .42, .42, 14, srgb(58, 84, 66)); skin("METAL", [add(c, (-.35, .95 + .42 * math.sin(.4488 * k), .42 * math.cos(.4488 * k))) for k in range(14)], BRASS, (-1, 0, 0)); box("METAL", add(c, (.05, .27, 0)), (.7, .54, .6), CHAR, skip="b"); cyl("METAL", add(c, (-.1, 1.36, 0)), add(c, (-.1, 1.80, 0)), .10, .30, 9, BRASS, False); tube("METAL", [add(c, (.38, 1.3, 0)), add(c, (.38, 2.1, 0)), add(c, (.38, CEIL_W - F_W, -.1))], .09, 7, GALV); cyl("STEEL", add(c, (-.85, .42, 0)), add(c, (-.85, .55, 0)), .42, .45, 12, OFFW, False); tube("METAL", [add(c, (-.85, 0, 0)), add(c, (-.85, .44, 0))], .10, 6, CHAR); mark("PROP", add(c, (-.2, .9, 0)), AXES, (2.1, 1.8, 1.0))
    for u in (4.15, 4.85, 5.55): q = S_.p(u, 0, -1.0); seat(q[0], q[2], F_W, 0, WOODY, stool=True)
    S_.b("WOOD", 3.85, 6.0, F_W + 1.02, F_W + 1.07, -.78, -.34, WOODY, bottom=True, back=True); q = S_.p(8.0, 0, -2.2); bistro(q[0], q[2], F_W, .6, top="WOOD", name="Interior"); q = S_.p(10.4, 0, -4.6); bistro(q[0], q[2], F_W, 1.9, top="WOOD", name="Interior")
    for u, d in ((4.6, -2.6), (7.6, -2.6), (10.6, -2.6), (4.9, -5.3), (7.4, -5.3)): q = S_.p(u, 0, d); lamp_drop(q[0], q[2], F_W, CEIL_W)
    # --- market bay: closed curtains, as in 2022
    part("Interior"); S_.q("*dusk", 13.95, 19.35, F_W, CEIL_W, -.62); [S("CURTAIN", S_.r(a, c, F_W + .1, HEAD - .70, -.42)) for a, c in ((14.1, 16.12), (17.13, 19.2))]; S_.q("*cream", 14.1, 19.2, HEAD - .70, HEAD + .1, -.50); S("BLIND", S_.r(16.1, 17.15, F_W, HEAD - .7, -.40))
    # --- tavern: panelled room, long bar, salon wall of landscape paintings, booths under the east window
    B, Lw, Rw = room(X(19.50), X(30.22), zf - 9.6, zf, F_W, CEIL_W, "FLOOR", srgb(206, 160, 122), "CEDAR", srgb(128, 82, 58)); part("Interior")
    counter(B, 1.2, 8.2, F_W, 1.9, 2.6, 1.08, ("CEDAR", srgb(112, 70, 50)), "WOOD", srgb(120, 70, 40), True); counter(B, 1.0, 8.4, F_W, .03, .55, .95, ("CEDAR", srgb(96, 62, 46)), "WOOD", srgb(110, 66, 40)); part("Interior"); S("BOTTLES", B.r(1.2, 8.2, F_W + 1.02, F_W + 2.60, .30)); B.b("WOOD", 1.05, 8.35, F_W + 2.60, F_W + 2.78, 0, .42, srgb(110, 66, 40), bottom=True)
    for u in (1.05, 4.62, 8.2): B.b("WOOD", u, u + .15, F_W + 1.0, F_W + 2.6, 0, .42, srgb(110, 66, 40))
    for k in range(8): q = B.p(1.75 + .84 * k, 0, 3.05); seat(q[0], q[2], F_W, 0, srgb(120, 66, 44), stool=True)
    for u in (3.4, 3.6, 3.8, 4.0): tube("METAL", [B.p(u, F_W + 1.13, 2.2), B.p(u, F_W + 1.50, 2.2)], .022, 5, BRASS); B.b("PAINT", u - .02, u + .02, F_W + 1.5, F_W + 1.66, 2.18, 2.22, (RUST, EMERALD, GREEN2, BLACK)[round((u - 3.4) * 5)])
    part("Interior"); S("PAINTINGS", Lw.r(.9, 8.3, F_W + 1.30, F_W + 3.1, .03)); S("PAINTINGS", Rw.r(5.0, 9.3, F_W + 1.30, F_W + 2.35, .03))
    for u in (4.35, 5.95, 7.55):                       # booths against the east wall, u from the back
        Rw.b("CEDAR", u, u + .12, F_W, F_W + 1.25, 0, 1.25, srgb(110, 70, 50), back=True); Rw.b("PAINT", u + .12, u + .52, F_W + .30, F_W + .47, 0, 1.2, srgb(120, 42, 34)); Rw.b("PAINT", u - .40, u, F_W + .30, F_W + .47, 0, 1.2, srgb(120, 42, 34)); Rw.b("WOOD", u + .68, u + 1.12, F_W + .70, F_W + .75, .05, 1.15, WOODY, bottom=True) if u < 7 else None; solid(Rw, u - .4, u + .52, F_W, F_W + 1.2, 0, 1.25, "PROP")
    for u, d, t in ((21.2, -1.9, .4), (22.9, -3.3, 1.2), (20.9, -4.4, 2.0), (27.5, -2.1, .2)): q = S_.p(u, 0, d); bistro(q[0], q[2], F_W, t, top="WOOD", name="Interior")
    for u, d in ((21.2, -1.9), (22.9, -3.3), (27.5, -2.1), (21.6, -6.6), (23.6, -6.6), (25.6, -6.6), (27.4, -6.6)): q = S_.p(u, 0, d); lamp_drop(q[0], q[2], F_W, CEIL_W, 1.1, srgb(40, 62, 50))
    for u, d in ((21.2, -1.9), (22.9, -3.3), (20.9, -4.4), (27.5, -2.1)): q = S_.p(u, F_W + .75, d); place(q[0], q[2], q[1])
    for u, d in ((8.0, -2.2), (10.4, -4.6)): q = S_.p(u, F_W + .75, d); place(q[0], q[2], q[1], candle=False)
    for u, d, t in ((28.9, -2.0, -1.2), (29.1, -3.3, -1.7)): q = S_.p(u, 0, d); bentwood(q[0], q[2], F_W, t, srgb(70, 44, 32))
    part("Interior")
    for a, c in ((19.84, 23.86), (26.44, 29.73)): S("CURTAIN", S_.r(a, c, SILL + .12, SILL + .62, -.27)); tube("METAL", [S_.p(a, SILL + .63, -.27), S_.p(c, SILL + .63, -.27)], .010, 4, BRASS)
    S("CURTAIN", E_.r(.84, 3.96, SILL + .12, SILL + .62, -.27)); tube("METAL", [E_.p(.84, SILL + .63, -.27), E_.p(3.96, SILL + .63, -.27)], .010, 4, BRASS)
    for a, c, v0, v1 in (east[1], east[2], east[3], east[5]): E_.q("*cream", a - .1, c + .1, v0 - .05, v1 + .05, -.6); S("BLIND", E_.r(a, c, v0, v1 - .70, -.45))
    for w, ops, o0 in ((S_, south, 1), (E_, east, 0)):   # inner face of the street walls, seen through the glass from across the rooms
        panels(w, 3.45 if w is S_ else .32, 30.1 if w is S_ else 9.6, F_W, CEIL_W, [o for o in ops], lambda a, c, v0, v1, w=w: skin("INWALL", w.r(a, c, v0, v1, -T_W), OFFW, sc(w.n, -1)))
    # --- pavement life: bistro tables, pots, sign, news box
    paving(S_, -.2, S_.L + 1.0, .75, .222); paving(E_, -.75, E_.L, 1.22, .158); g = lambda w, u, d: (lambda p: (p[0], p[2], dem(p[0], p[2]) + (.222 if w is S_ else .155)))(w.p(u, 0, d))
    for u, t in ((4.55, 1.5708), (9.0, 1.45), (11.6, 1.65)): x, z, y = g(S_, u, .62); bistro(x, z, y, t)
    for u, d, c, k, r, h in ((14.3, .48, POT, 2, .34, .62), (15.5, .46, POT, 1, .30, .60), (18.0, .46, POTG, 1, .33, .60), (19.45, .50, POT, 2, .36, .66), (20.5, .46, POTG, 0, .30, .55), (21.4, .46, POTG, 0, .28, .52), (23.2, .50, POT, 1, .37, .85), (24.25, .42, POTG, 0, .30, .60), (26.75, .50, POT, 2, .36, .80), (27.65, .46, POT, 0, .32, .55), (30.1, .48, POT, 0, .34, .62)): x, z, y = g(S_, u, d); pot(x, z, y, c, r, h, k)
    for u, t in ((21.9, 1.62), (28.3, 1.5)): x, z, y = g(S_, u, .62 if u > 25 else 2.55); bistro(x, z, y, t, srgb(60, 62, 66), 2)
    for u, c, k, r in ((.35, POT, 0, .40), (1.5, POT, 2, .36), (4.6, POTG, 1, .36)): x, z, y = g(E_, u, .55); pot(x, z, y, c, r, .68, k)
    x, z, y = g(S_, 8.55, 2.05); part("Signs"); R = yaw(.25 + math.pi / 2); P = lambda a, h, b: comb((x, y + h, z), (a, R[0]), (b, R[2]))
    for s in (1, -1): S("AFRAME", [P(-s * .31, .06, s * .28), P(s * .31, .06, s * .28), P(s * .31, 1.02, s * .03), P(-s * .31, 1.02, s * .03)]); [beam("WOOD", P(a, 0, s * .29), P(a, 1.06, s * .025), .035, .03, WOODY) for a in (-.325, .325)]
    mark("PROP", P(0, .5, 0), R, (.66, 1.0, .55)); x, z, y = g(S_, 29.0, 2.55); tube("METAL", [(x, y, z), (x, y + 2.55, z)], .03, 6, GALV); mark("POLE", (x, y, z), AXES, (.2, 2.5, .2)); part("Signs")
    for s in (1, -1): q = [(x - s * .15, y + 1.95, z + s * .035), (x + s * .15, y + 1.95, z + s * .035), (x + s * .15, y + 2.42, z + s * .035), (x - s * .15, y + 2.42, z + s * .035)]; S("PARK10", q)
    x, z, y = g(S_, 15.0, 2.60); box("PAINT", (x, y + .55, z), (.48, 1.1, .42), srgb(36, 66, 160)); S("NEWS", [(x + .2, y + .28, z - .214), (x - .2, y + .28, z - .214), (x - .2, y + .98, z - .214), (x + .2, y + .98, z - .214)]); mark("PROP", (x, y + .55, z), AXES, (.48, 1.1, .42))
    return {"ring": HERO["1S2E06CC-12500-B1"]["ring"], "walls": (min(sw[0], nw[0]), max(se[0], ne[0]), min(ne[1], nw[1]), max(sw[1], se[1])), "base": base, "bottom": BOT}


# ------------------------------------------------------------------------------------------------ 4524 SE Division: 1924 bungalow
def sash_window(w, a, b, c, d, lit=True):
    """Double-hung window with wide casings, sill and a lit, curtained room behind."""
    part("House"); f = .11
    for u in (a - f, b): w.b("WOOD", u, u + f, c, d + f, 0, .035, TRIMC)
    w.b("WOOD", a - f - .05, b + f + .05, d, d + f + .03, 0, .05, TRIMC, bottom=True); w.b("WOOD", a - f - .04, b + f + .04, c - .08, c, 0, .08, TRIMC, bottom=True); S("HWIN", w.r(a, b, c, d, -.10), WHITE if lit else tint(WHITE, .35))
    for u, o in ((a, w.u), (b, sc(w.u, -1))): skin("PAINT", [w.p(u, c, 0), w.p(u, c, -.1), w.p(u, d, -.1), w.p(u, d, 0)], TRIMC, o)
    m = (c + d) / 2; w.b("PAINT", a, b, m - .03, m + .03, -.10, -.045, TRIMC, ends=False, bottom=True); w.q("PAINT", (a + b) / 2 - .015, (a + b) / 2 + .015, m + .03, d, -.07, TRIMC); glass(w.r(a, b, c, d, -.06), w.n)


def gable_wall(w, v0, v1, apex, ops, col):
    """Shingled end wall with a triangular top."""
    part("House"); panels(w, 0, w.L, v0, v1, ops, lambda a, b, c, d: w.q("SHINGLE", a, b, c, d, 0, col)); skin("SHINGLE", [w.p(0, v1), w.p(w.L, v1), w.p(w.L / 2, apex)], col, w.n)


def bungalow():
    b = HERO["1S2E06CC-22200-B1"]; R = b["ring"]; xs, zs = [p[0] for p in R], [p[1] for p in R]; base = min(dem(*p) for p in R); BOT = base - BURY; X0, X1, Z0, Z1 = 521.35, 533.03, 608.85, 620.45; F = 51.62; EV, RIDGE = F + 2.72, b["surf"] + b["max"] + .02; zm = (Z0 + Z1) / 2; part("House")
    Nw, Ew, Sw, Ww = Wall((X1, Z0), (X0, Z0)), Wall((X1, Z1), (X1, Z0)), Wall((X0, Z1), (X1, Z1)), Wall((X0, Z0), (X0, Z1))
    nops = [(1.0, 2.9, F + .75, F + 2.15), (4.45, 5.40, F, F + 2.08), (6.1, 7.0, F + .85, F + 2.15), (8.6, 10.6, F + .75, F + 2.15)]; eops = [(2.0, 2.9, F + .85, F + 2.15), (8.4, 10.0, F + .8, F + 2.15)]; wops = [(1.8, 3.2, F + .85, F + 2.15), (8.3, 9.3, F + .85, F + 2.15)]
    panels(Nw, 0, Nw.L, F - .25, EV, nops, lambda a, c, v0, v1: Nw.q("SHINGLE", a, c, v0, v1, 0, CEDARC)); gable_wall(Ew, F - .25, EV, RIDGE - .12, eops, CEDARC); gable_wall(Ww, F - .25, EV, RIDGE - .12, wops, CEDARC); panels(Sw, 0, Sw.L, F - .25, EV, [], lambda a, c, v0, v1: Sw.q("SHINGLE", a, c, v0, v1, 0, CEDARC))
    for w in (Nw, Ew, Sw, Ww): part("House"); w.q("CONC", 0, w.L, BOT, F - .25, 0, OFFW); w.b("WOOD", 0, w.L, F - .25, F - .07, 0, .03, TRIMC, bottom=True); solid(w, 0, w.L, BOT, EV, -.2, 0)
    for w, u in ((Nw, 0), (Nw, Nw.L - .12), (Ew, 0), (Ew, Ew.L - .12), (Ww, 0), (Ww, Ww.L - .12)): w.b("WOOD", u, u + .12, F - .07, EV, 0, .03, TRIMC, top=False)
    for w, ops in ((Nw, nops[:1] + nops[2:]), (Ew, eops), (Ww, wops)): [sash_window(w, *o, lit=i != 1) for i, o in enumerate(ops)]
    sash_window(Ew, 5.3, 6.3, EV + .55, EV + 1.65); sash_window(Ww, 5.3, 6.3, EV + .55, EV + 1.65, False)
    a, c, v0, v1 = nops[1]; part("House"); Nw.q("PAINT", a, c, v0, v1, -.08, DOORC); S("HWIN", Nw.r(a + .18, c - .18, v0 + 1.25, v1 - .2, -.075)); [Nw.b("PAINT", u, u + .30, v0 + .2, v0 + 1.05, -.08, -.06, tint(DOORC, .8)) for u in (a + .12, c - .42)]; Nw.b("METAL", a + .07, a + .11, v0 + .95, v0 + 1.1, -.08, -.02, BRASS)
    for u in (a - .11, c): Nw.b("WOOD", u, u + .11, v0, v1 + .11, -.08, .035, TRIMC)
    Nw.b("WOOD", a - .16, c + .16, v1, v1 + .14, -.08, .05, TRIMC, bottom=True); S("N4524", Nw.r(c + .2, c + .52, F + 1.62, F + 1.78, .012)); q = Nw.p(a - .35, F + 1.95, .10); box("METAL", q, (.14, .24, .14), BLACK, skip=""); E("warm", Nw.r(a - .40, a - .30, F + 1.87, F + 2.03, .172))
    # --- roof: side gable with deep eaves, shed dormer over the porch, chimney
    part("HouseRoof"); o, e = .55, .42; k = (RIDGE - EV) / (Z1 - zm); x0, x1 = X0 - e, X1 + e; yb = EV - o * k
    for s, z in ((-1, Z0 - o), (1, Z1 + o)):
        P = [(x0, yb, z), (x1, yb, z), (x1, RIDGE, zm), (x0, RIDGE, zm)]; T("COMP", P, WHITE, (0, 1, s * .5), (1.0, 0, 0)); skin("WOOD", [add(p, (0, -.14, 0)) for p in P], TRIMC, (0, -1, -s * .5)); beam("WOOD", (x0, yb - .07, z), (x1, yb - .07, z), .05, .18, TRIMC, True)
        for x in (x0, x1): beam("WOOD", (x, yb - .08, z), (x, RIDGE - .08, zm), .05, .20, TRIMC, True)
    for x, s in ((X0, -1), (X1, 1)):                   # knee braces under the gable eaves
        for z in (Z0 + .15, zm, Z1 - .15): y = EV - .25 if z != zm else RIDGE - .55; beam("WOOD", (x, y, z), (x + s * .40, y, z), .09, .09, TRIMC, True); beam("WOOD", (x, y - .38, z), (x + s * .36, y - .03, z), .07, .07, TRIMC)
    dx0, dx1, zf = 525.95, 529.95, 611.15; yf = EV + (zf - Z0) * k; yt = yf + .95; D = Wall((dx1, zf), (dx0, zf)); part("House"); D.q("SHINGLE", 0, D.L, yf - .1, yt, 0, CEDARC)
    for x, s in ((dx0, -1), (dx1, 1)): skin("SHINGLE", [(x, yf - .05, zf), (x, yt, zf), (x, RIDGE - .05, zm)], CEDARC, (s, 0, 0))
    for a in (.35, 1.55, 2.75): part("House"); S("HWIN", D.r(a, a + .9, yf + .22, yf + .80, .012)); D.b("WOOD", a - .07, a + .97, yf + .14, yf + .22, 0, .05, TRIMC); D.b("WOOD", a - .07, a + .97, yf + .80, yf + .88, 0, .04, TRIMC)
    part("HouseRoof"); P = [(dx0 - .3, yt - .03, zf - .45), (dx1 + .3, yt - .03, zf - .45), (dx1 + .3, RIDGE + .03, zm), (dx0 - .3, RIDGE + .03, zm)]; T("COMP", P, WHITE, UP, (1.0, 0, 0)); skin("WOOD", [add(p, (0, -.10, 0)) for p in P], TRIMC, (0, -1, 0)); beam("WOOD", add(P[0], (0, -.05, 0)), add(P[1], (0, -.05, 0)), .04, .15, TRIMC, True); [beam("WOOD", add(a, (0, -.05, 0)), add(c, (0, -.05, 0)), .04, .15, TRIMC) for a, c in ((P[0], P[3]), (P[1], P[2]))]
    box("BRICK", (X1 - 2.2, RIDGE - .1, zm + 1.6), (.75, 2.0, .6), tint(WHITE, .9)); box("CONC", (X1 - 2.2, RIDGE + .94, zm + 1.6), (.9, .10, .75), OFFW, skip=""); cyl("PAINT", (X1 - 2.2, RIDGE + .98, zm + 1.6), (X1 - 2.2, RIDGE + 1.22, zm + 1.6), .13, .11, 7, RUST)
    # --- porch on the surveyed projection, steps and path to the public walk
    px0, px1, pz = 526.02, 530.07, 606.70; part("House"); P_ = Wall((px1, pz), (px0, pz)); pf = F - .06; T("WOOD", [(px0, pf, Z0), (px1, pf, Z0), (px1, pf, pz), (px0, pf, pz)], STEELG, UP); mark("FLOOR", ((px0 + px1) / 2, pf - .125, (pz + Z0) / 2), AXES, (px1 - px0, .25, Z0 - pz))
    for w in (P_, Wall((px0, pz), (px0, Z0)), Wall((px1, Z0), (px1, pz))): w.q("CONC", 0, w.L, BOT, pf - .16, 0, OFFW); w.b("WOOD", 0, w.L, pf - .16, pf, 0, .04, TRIMC, bottom=True)
    for x in (px0 + .28, px1 - .28):
        z = pz + .28; box("SHINGLE", (x, pf + .42, z), (.5, .84, .5), CEDARC); box("CONC", (x, pf + .88, z), (.6, .08, .6), OFFW, skip=""); q = [[(x + a * r, y, z + c * r) for a, c in ((-1, 1), (1, 1), (1, -1), (-1, -1))] for r, y in ((.17, pf + .92), (.11, EV - .20))]
        for i in range(4): j = (i + 1) % 4; skin("WOOD", [q[0][i], q[0][j], q[1][j], q[1][i]], TRIMC, (q[0][i][0] + q[0][j][0] - 2 * x, 0, q[0][i][2] + q[0][j][2] - 2 * z))
        mark("POLE", (x, pf, z), AXES, (.5, 2.6, .5))
    for x in (px0 + .1, px1 - .1): beam("WOOD", (x, pf + .78, pz + .5), (x, pf + .78, Z0), .07, .06, TRIMC); beam("WOOD", (x, pf + .14, pz + .5), (x, pf + .14, Z0), .05, .05, TRIMC); [beam("WOOD", (x, pf + .14, pz + .66 + .22 * i), (x, pf + .76, pz + .66 + .22 * i), .03, .03, TRIMC) for i in range(7)]
    beam("WOOD", (px0 - .05, EV - .12, pz + .28), (px1 + .05, EV - .12, pz + .28), .14, .20, TRIMC, True); part("HouseRoof"); y0, y1 = EV - .02, EV + .28; P = [(px0 - .3, y0, pz - .2), (px1 + .3, y0, pz - .2), (px1 + .3, y1, Z0), (px0 - .3, y1, Z0)]; T("COMP", P, WHITE, UP, (1.0, 0, 0)); skin("WOOD", [add(p, (0, -.10, 0)) for p in P], TRIMC, (0, -1, 0)); beam("WOOD", add(P[0], (0, -.06, 0)), add(P[1], (0, -.06, 0)), .05, .16, TRIMC, True); [beam("WOOD", add(a, (0, -.06, 0)), add(c, (0, -.06, 0)), .05, .16, TRIMC) for a, c in ((P[0], P[3]), (P[1], P[2]))]
    part("House"); E("warm", [(528.05 + .13 * math.cos(.7854 * i), EV - .14, 607.9 + .13 * math.sin(.7854 * i)) for i in range(8)], (0, -1, 0)); part("Pavement"); gy = dem(528.05, 605.5) + .05; n = 4; sx0, sx1 = 527.35, 528.75
    for i in range(n): y = pf - (pf - gy) * (i + 1) / (n + 1); z = pz - .30 * i; box("CONC", ((sx0 + sx1) / 2, (y + gy - .4) / 2, z - .15), (sx1 - sx0, y - gy + .4, .30), OFFW)
    zs_ = pz - .30 * n; slab_marker((sx0, pf, pz), (sx1, pf, pz), (sx1, gy, zs_), (sx0, gy, zs_)); zw = centre(528) + 9.25; T("PAVE", [(sx0, dem(528, zs_) + .05, zs_), (sx1, dem(528, zs_) + .05, zs_), (sx1, dem(528, zw) + .11, zw), (sx0, dem(528, zw) + .11, zw)], OFFW, UP)
    # --- rear addition, lower roof
    ax0, ax1, az0, az1 = 532.75, 537.50, 619.38, 625.52; part("House"); g = dem(535, 622); top = g + 2.75
    for w in (Wall((ax1, az0), (ax0, az0)), Wall((ax1, az1), (ax1, az0)), Wall((ax0, az1), (ax1, az1)), Wall((ax0, az0), (ax0, az1))): w.q("SHINGLE", 0, w.L, g + .25, top, 0, tint(CEDARC, .92)); w.q("CONC", 0, w.L, g - BURY, g + .25, 0, OFFW); w.b("WOOD", 0, w.L, top - .16, top + .06, 0, .05, TRIMC, bottom=True); solid(w, 0, w.L, g - .5, top, -.2, 0)
    part("HouseRoof"); T("COMP", [(ax0 - .05, top + .05, az1 + .05), (ax1 + .05, top + .05, az1 + .05), (ax1 + .05, top + .05, az0 - .05), (ax0 - .05, top + .05, az0 - .05)], WHITE, UP); w = Wall((ax1, az0), (ax0, az0)); part("House"); w.b("WOOD", 1.0, 3.9, g, g + 2.25, 0, .04, TRIMC); [w.q("CEDAR", 1.1 + .9 * i + .02, 1.98 + .9 * i, g + .05, g + 2.15, .045, srgb(206, 170, 140)) for i in range(3)]
    for x, z, r, h, c in ((523.0, 607.9, .62, .95, GREEN), (524.6, 607.8, .55, .75, SAGE), (531.4, 607.9, .66, 1.0, GREEN), (532.6, 607.6, .45, .6, GREEN2), (525.2, 606.3, .40, .5, GREEN2)): part("Planting"); blob((x, dem(x, z) - .2, z), r, h + .2, c, 8)
    return {"ring": R, "walls": (x0, ax1, pz, az1), "base": base, "bottom": BOT}


def build_wood(): return [tavern_block(), bungalow()]


# ================================================================================================ B. FX2-DIVISION STATIONS
LIFT = {"39W": .035}                                   # extra height where another hero asset has already raised the walk (Tom's Bar)
RAMP_L, PLAT_UP = 1.35, .045                           # end ramps; clearance of the deck over the highest rendered kerb and walk
LANE = (.35, 3.45)                                     # crimson pad, metres out from the platform kerb


class Kerb(Wall):
    """Street-side frame of one platform. u runs left to right as seen from the road (so buses pull towards u = 0), v is height over the
    sloping deck, d points into the road: the kerb face is d = 0 and the platform lies at negative d."""
    def __init__(s, key):
        s.key = key; s.stop, s.x, s.len, s.side, s.back, s.bays, s.sign, s.gresham, s.downtown = STATIONS[key]; a, b = s.x + s.side * s.len / 2, s.x - s.side * s.len / 2
        super().__init__((a, centre(a) + s.side * KERB), (b, centre(b) + s.side * KERB)); s.depth = s.back - KERB; s.a, s.g = 0.0, 0.0; U = [s.L * k / 6 for k in range(7)]; lane3, lane6, walk = [t if s.side < 0 else t[::-1] for t in SURF[key]]; s.lane = (U, lane3, lane6, walk)
        need = [(w if w is not None else max(r + .15, dem(*Wall.p(s, u, 0, -s.depth * .5)[::2]) + .17)) + PLAT_UP + LIFT.get(key, 0) for u, r, w in zip(U, lane6, walk)]; best = None       # lowest sloping plane over every sample
        for i in range(7):
            for j in range(i + 1, 7):
                g = (need[j] - need[i]) / (U[j] - U[i]); a = max(n - g * u for n, u in zip(need, U)); m = a + g * s.L / 2
                if best is None or m < best[0]: best = (m, a, g)
        s.a, s.g = best[1], best[2]; s.need = need

    def p(s, u, v, d=0.0): q = Wall.p(s, u, v, d); return (q[0], q[1] + s.a + s.g * u, q[2])

    def _lerp(s, t, u): i = min(5, max(0, int(u / s.L * 6))); f = u / s.L * 6 - i; return t[i] + (t[i + 1] - t[i]) * f

    def road(s, u, d, lift=0.0):
        """World point on the rendered asphalt, d out from the kerb."""
        y3, y6 = s._lerp(s.lane[1], u), s._lerp(s.lane[2], u); k = (6.0 - (KERB - d)) / 3.0; q = Wall.p(s, u, 0, d); return (q[0], y6 + (y3 - y6) * k + lift, q[2])

    def end_drop(s, u):
        """Deck-relative height of the ground a ramp has to meet at one end."""
        w = s.lane[3][0 if u < 1 else 6]; q = Wall.p(s, u, 0, -s.depth / 2); return (w if w is not None else dem(q[0], q[2]) + .03) + .012 - (s.a + s.g * u)

    def side_face(s, u, sgn, d0, d1, v0, v1):
        """Quad on a face looking along the kerb (sgn +1 towards u+), ordered bottom-left first as read; d0 < d1."""
        a, b = (d1, d0) if sgn > 0 else (d0, d1); return [s.p(u, v0, a), s.p(u, v0, b), s.p(u, v1, b), s.p(u, v1, a)]


def deck_slab(w):
    """Kerb, tactile strip, scored concrete deck, tilted end ramps, buried skirts and the floor colliders."""
    L, D, A, B = w.L, w.depth, RAMP_L, w.L - RAMP_L; e0, e1 = w.end_drop(0), w.end_drop(L); v = lambda u: e0 * (1 - u / A) if u < A else e1 * (u - B) / A if u > B else 0.0; P = lambda u, d: w.p(u, v(u), -d); q = lambda a, b, d0, d1: [P(a, d0), P(b, d0), P(b, d1), P(a, d1)]
    for a, b in ((0, A), (A, B), (B, L)): T("KERBC", q(a, b, 0, .16), OFFW, UP, w.u); T("PAVE", q(a, b, .16 if a != A else .77, D), WHITE, UP, w.u)
    T("TACT", q(A, B, .16, .77), SAFETY, UP, w.u, (0, 1))
    for u0, u1 in ((A, A + .10), (B - .10, B)): T("PAINT", [add(p, (0, .004, 0)) for p in q(u0, u1, .77, D)], SAFETY, UP, w.u)
    for a, b in ((0, A), (A, B), (B, L)):
        for d, o in ((0, w.n), (D, sc(w.n, -1))): t = [P(a, d), P(b, d)]; lo = [(p[0], p[1] - (.62 if d else .55), p[2]) for p in t]; T("KERBC", [lo[0], lo[1], t[1], t[0]], tint(OFFW, .92), o, w.u)
    for u, s in ((0, -1), (L, 1)): t = [P(u, 0), P(u, D)]; T("KERBC", [(t[0][0], t[0][1] - .5, t[0][2]), (t[1][0], t[1][1] - .5, t[1][2]), t[1], t[0]], OFFW, sc(w.u, s))
    for a, b in ((0, A), (A, B), (B, L)): slab_marker(P(a, 0), P(b, 0), P(b, D), P(a, D))


def bus_pad(w):
    """Crimson BUS ONLY pad draped on the lane the bus stops in; the words read for the driver, BUS first."""
    n = 6; U = [w.L * k / n for k in range(n + 1)]; a, b = LANE
    for u0, u1 in zip(U, U[1:]): T("BUSRED", [w.road(u0, b, .030), w.road(u1, b, .030), w.road(u1, a, .030), w.road(u0, a, .030)], WHITE, UP, w.u)
    lo, hi = w.L * 2 / n, w.L * 4 / n; lo -= .6; hi += .6; c = [lo] + [u for u in U if lo < u < hi] + [hi]; m = (a + b) / 2
    for u0, u1 in zip(c, c[1:]): f = lambda u: (hi - u) / (hi - lo); S("BUS", [w.road(u1, m + .98, .038), w.road(u1, m - .98, .038), w.road(u0, m - .98, .038), w.road(u0, m + .98, .038)], WHITE, (0, f(u1), 1, f(u0)))


def prism(w, band, poly, u0, u1, col):
    """Convex (d, v) outline extruded along the kerb from u0 to u1."""
    a, b = [w.p(u0, v, d) for d, v in poly], [w.p(u1, v, d) for d, v in poly]; c = w.p((u0 + u1) / 2, sum(q[1] for q in poly) / len(poly), sum(q[0] for q in poly) / len(poly)); skin(band, a, col, sc(w.u, -1)); skin(band, b, col, w.u)
    for i in range(len(poly)): j = (i + 1) % len(poly); q = [a[i], a[j], b[j], b[i]]; skin(band, q, col, sub(sc(add(a[i], add(a[j], add(b[i], b[j]))), .25), c), w.u)


def fx_bench(w, u, d, W=1.15):
    """Stainless slatted seat on two pedestals with a hooped armrest."""
    for k in range(5): e = d - .18 + .09 * k; w.b("STEEL", u - W / 2, u + W / 2, .44, .47, e - .034, e + .034, CHROME, back=k == 0)
    for a in (-.36, .36): tube("STEEL", [w.p(u + a, 0, d), w.p(u + a, .03, d), w.p(u + a, .03, d), w.p(u + a, .43, d)], [.11, .11, .045, .045], 5, STEELG); w.b("STEEL", u + a - .03, u + a + .03, .40, .44, d - .2, d + .2, STEELG, bottom=True, back=True)
    tube("STEEL", [w.p(u, .46, d - .18), w.p(u, .62, d - .16), w.p(u, .70, d), w.p(u, .62, d + .16), w.p(u, .46, d + .18)], .018, 4, CHROME); solid(w, u - W / 2, u + W / 2, 0, .48, d - .22, d + .22, "PROP")


def fx_shelter(w, u0):
    """Cantilevered glass shelter: blade posts with lime fins, tapered ribs rising to the street, tinted roof lights, fritted windscreens."""
    bw, n, B = 1.72, w.bays, w.depth - .42; u1 = u0 + n * bw; U = [u0 + bw * k for k in range(n + 1)]; tip = -max(.42, B - 2.05); dt = B + .16 + tip; rise = .215 * dt
    for u in U:
        w.b("METAL", u - .05, u + .05, 0, 2.50, -B + .05, -B + .41, GALV, back=True); w.b("METAL", u - .09, u + .09, 0, .025, -B - .02, -B + .48, STEELG)
        for s in (-1, 1): T("FIN", w.side_face(u + s * .058, s, -B + .07, -B + .39, .24, 2.42), LIME, sc(w.u, s), UP)
        prism(w, "METAL", [(-B - .16, 2.44), (-B + .41, 2.36), (tip, 2.50 + rise - .07), (tip, 2.50 + rise), (-B - .16, 2.52)], u - .035, u + .035, GALV)
    for d, v, a, b in ((-B - .16, 2.48, .05, .10), (tip, 2.47 + rise, .05, .09), ((-B + tip) / 2, 2.50 + rise * .52, .04, .05)): beam("METAL", w.p(u0 - .22, v, d), w.p(u1 + .22, v, d), a, b, GALV, True)
    for k in range(n):
        a, b = U[k] - (.22 if k == 0 else -.01), U[k + 1] + (.22 if k == n - 1 else -.01); frit("TINT", [w.p(a, 2.56 + rise, tip), w.p(b, 2.56 + rise, tip), w.p(b, 2.55, -B - .20), w.p(a, 2.55, -B - .20)])
        m = (U[k] + U[k + 1]) / 2; d = -B + 1.0; v = 2.50 + rise * (d + B + .16) / dt - .09; w.b("METAL", m - .52, m + .52, v, v + .05, d - .04, d + .04, GALV, bottom=False, back=True); skin("*led", [w.p(m - .50, v - .004, d - .035), w.p(m + .50, v - .004, d - .035), w.p(m + .50, v - .004, d + .035), w.p(m - .50, v - .004, d + .035)], out=(0, -1, 0))
        for i in range(2):                             # two panes a bay, hung off stainless buttons
            x0, x1 = U[k] + bw * i / 2 + .012, U[k] + bw * (i + 1) / 2 - .012; t = (x0 - u0) / 4.0; frit("SCREEN", [w.p(x0, .40, -B), w.p(x1, .40, -B), w.p(x1, 2.36, -B), w.p(x0, 2.36, -B)], (t % 1, 0, min(1, t % 1 + .21), 1))
            for x in (x0 + .10, x1 - .10): h = [(x + .034 * math.cos(1.5708 * j), 2.28 + .034 * math.sin(1.5708 * j)) for j in range(4)]; skin("STEEL", [w.p(a_, v_, -B - .014) for a_, v_ in h], CHROME, sc(w.n, -1)); skin("STEEL", [w.p(a_, v_, -B + .014) for a_, v_ in h], CHROME, w.n)
        tube("STEEL", [w.p(U[k] + .05, .98, -B + .20), w.p(U[k + 1] - .05, .98, -B + .20)], .030, 6, CHROME)                                  # leaning rail
    w.b("METAL", u0 - .05, u1 + .05, .29, .41, -B - .04, -B + .04, GALV, bottom=True, back=True); solid(w, u0 - .05, u1 + .05, 0, 2.40, -B - .05, -B + .05)
    for u in U: w.b("METAL", u - .08, u + .08, 0, .29, -B - .10, -B + .04, GALV, top=False, back=True)
    for u, s in ((u0 - .17, -1), (u1 + .17, 1)):       # end screens with the TRI MET wordmark
        a, b = -B + .02, -B + .95; frit("END", w.side_face(u, s, a, b, .40, 2.38)); prism(w, "METAL", [(a - .03, .29), (b + .03, .29), (b + .03, .40), (a - .03, .40)], u - .04, u + .04, GALV); w.b("METAL", u - .07, u + .07, 0, .29, (a + b) / 2 - .09, (a + b) / 2 + .09, GALV, top=False, back=True); solid(w, u - .04, u + .04, 0, 2.38, a, b)
    m = (U[0] + U[1]) / 2; w.b("PAINT", m - .40, m + .40, 1.12, 2.20, -B + .03, -B + .06, STEELG, bottom=True, back=True); S("MAP", w.r(m - .37, m + .37, 1.17, 2.157, -B + .066))                                                # route map case
    m = (U[n // 2] + U[n // 2 + 1]) / 2 if n % 2 else U[n // 2]; v = 2.47 + rise; R_ = f"NAME_{w.key[:2]}"; w.b("PAINT", m - .72, m + .72, v - .33, v - .035, tip - .02, tip + .02, FXBLUE, bottom=True, back=True); S(R_, w.r(m - .69, m + .69, v - .318, v - .047, tip + .026)); S(R_, [w.p(m + .69, v - .318, tip - .026), w.p(m - .69, v - .318, tip - .026), w.p(m - .69, v - .047, tip - .026), w.p(m + .69, v - .047, tip - .026)])
    for k in range(1, n): fx_bench(w, U[k] + bw / 2, -B + .72)
    S("RULES", w.r(u1 - .045, u1 + .045, 1.25, 1.55, -B + .415))
    return B


def fx_pylon(w, u, d, arm):
    """4.25 m blade marker: emerald FX2 head, lime and blue bands, brushed plinth, lit timetable, and the arm with the arrivals display."""
    a, b, h = d - .22, d + .22, .085; w.b("STEEL", u - h - .05, u + h + .05, 0, .02, a - .05, b + .05, GALV)
    for s in (-1, 1): x = u + s * h; skin("STEEL", w.side_face(x, s, a, b, .02, 1.75), OFFW, sc(w.u, s)); S("STRIPES", w.side_face(x, s, a, b, 1.75, 3.0), WHITE, (0, 0, 1, 1) if s > 0 else (1, 0, 0, 1)); q = w.side_face(x, s, a, b, 3.0, 4.25); q[2 if s > 0 else 3] = w.p(x, 4.10, a); S("HEAD", q); S("SCHED", w.side_face(x + s * .012, s, d - .15, d + .15, 1.02, 1.52))
    for e, o in ((a, -1), (b, 1)): t = 4.10 if o < 0 else 4.25; [skin(n_, [w.p(u - h, v0, e), w.p(u + h, v0, e), w.p(u + h, v1, e), w.p(u - h, v1, e)], c, sc(w.n, o)) for n_, v0, v1, c in (("STEEL", .02, 1.75, OFFW), ("PAINT", 1.75, 3.0, LIME), ("*emerald", 3.0, t, WHITE))]
    skin("PAINT", [w.p(u - h, 4.10, a), w.p(u + h, 4.10, a), w.p(u + h, 4.25, b), w.p(u - h, 4.25, b)], EMERALD, UP)
    c0, c1 = b, b + arm; w.b("PAINT", u - .07, u + .07, 2.66, 2.96, c0, c1, BLACK, bottom=True)
    for s in (-1, 1): S(f"LED_{w.key}", w.side_face(u + s * .076, s, c0 + .03, c1 - .03, 2.685, 2.935))
    skin("*led", [w.p(u - .04, 2.655, c0 + .25), w.p(u + .04, 2.655, c0 + .25), w.p(u + .04, 2.655, c1 - .15), w.p(u - .04, 2.655, c1 - .15)], out=(0, -1, 0)); mark("POLE", w.p(u, 0, d), (w.u, UP, w.n), (.44, 4.2, .44))


def fx_validator(w, u, d):
    """Hop Fastpass reader: slim post, emerald head, tilted tap screen facing the platform."""
    w.b("STEEL", u - .09, u + .09, 0, .015, d - .09, d + .09, GALV); w.b("STEEL", u - .035, u + .035, .015, 1.02, d - .03, d + .03, OFFW, top=False, back=True); P = [w.p(u - .11, 1.0, d + .09), w.p(u + .11, 1.0, d + .09), w.p(u + .11, 1.31, d + .01), w.p(u - .11, 1.31, d + .01)]; S("HOP", P); Q = [w.p(u - .11, 1.0, d - .05), w.p(u + .11, 1.0, d - .05), w.p(u + .11, 1.31, d - .07), w.p(u - .11, 1.31, d - .07)]
    skin("PAINT", Q, EMERALD, sc(w.n, -1)); [skin("PAINT", q, EMERALD, o) for q, o in (([P[3], P[2], Q[2], Q[3]], UP), ([P[0], P[1], Q[1], Q[0]], (0, -1, 0)), ([P[0], P[3], Q[3], Q[0]], sc(w.u, -1)), ([P[1], P[2], Q[2], Q[1]], w.u))]; mark("POLE", w.p(u, 0, d), (w.u, UP, w.n), (.22, 1.3, .22))


def fx_rail(w, u0, u1, d):
    """Brushed handrail along the back of the platform."""
    n = max(1, round((u1 - u0) / 1.1))
    for k in range(n + 1): u = u0 + (u1 - u0) * k / n; w.b("STEEL", u - .025, u + .025, 0, 1.03, d - .02, d + .02, GALV, top=False, back=True)
    for v in (.16, 1.03): w.b("STEEL", u0 - .03, u1 + .03, v, v + .04, d - .03, d + .03, GALV, bottom=True, back=True)
    solid(w, u0, u1, 0, 1.07, d - .03, d + .03, "PROP")


def fx_bin(w, u, d, r=.27):
    """Hooped steel litter bin."""
    n = 12; c = lambda k, v, q=r: comb(w.p(u, v, d), (q * math.cos(6.2832 * k / n), w.u), (-q * math.sin(6.2832 * k / n), w.n))
    for k in range(n): S("TRASH", [c(k, .06), c(k + 1, .06), c(k + 1, .90), c(k, .90)], WHITE, (k / n, 0, (k + 1) / n, 1))
    cyl("METAL", w.p(u, .90, d), w.p(u, .97, d), r + .02, r - .02, n, GALV, False); skin("METAL", [c(k, .97, r - .02) for k in range(n)], STEELG, UP); skin("RUBBER", [add(c(k, .97, .12), (0, .006, 0)) for k in range(0, n, 2)], BLACK, UP); cyl("METAL", w.p(u, 0, d), w.p(u, .06, d), .16, .16, 6, STEELG, False); mark("PROP", w.p(u, .48, d), (w.u, UP, w.n), (.56, .96, .56))


def station(key):
    """Head of the platform (front door) at low u, as at SE 20th eastbound: pylon, cabinet and rail, then shelter, bin and rear door."""
    w = Kerb(key); part(key + ("B" if key[-1] in "EW" else "")); D = w.depth; deck_slab(w); bus_pad(w); sl = 1.72 * w.bays; us = w.L - RAMP_L - .95 - sl - .2; B = fx_shelter(w, us); dp = -(D - .52); fx_pylon(w, RAMP_L + .55, dp, min(1.25, -dp - .22 - .36))
    c = us - .17 - .68
    if c - .4 > RAMP_L + .9: w.b("KERBC", c - .42, c + .42, 0, .10, -D + .12, -D + .74, OFFW, back=True); w.b("STEEL", c - .375, c + .375, .10, 1.32, -D + .17, -D + .69, CHROME, back=True); S("CAB", w.r(c - .36, c + .36, .13, 1.29, -D + .696)); solid(w, c - .42, c + .42, 0, 1.32, -D + .12, -D + .74, "PROP"); r1 = c - .5
    else: r1 = us - .3
    if r1 - (RAMP_L + .95) > .7: fx_rail(w, RAMP_L + .95, r1, -D + .08)
    fx_validator(w, us - .36, -B + .98); fx_validator(w, us + sl + .48, -B + .55); fx_bin(w, w.L - RAMP_L - .32, -D + .42)
    e = w.L - RAMP_L - .16; w.b("STEEL", e - .012, e + .012, 0, 1.22, -1.06, -.94, GALV, back=True); S("POST", w.side_face(e + .014, 1, -1.055, -.945, .78, 1.21)); S("POST", w.side_face(e - .014, -1, -1.055, -.945, .78, 1.21)); mark("POLE", w.p(e, 0, -1.0), (w.u, UP, w.n), (.2, 1.22, .2))      # rear-door stop marker
    return w


def build_fx2(): return [station(k) for k in STATIONS]


# ================================================================================================ textures (pure NumPy)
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
FACES = {"sans": (["Arial Bold.ttf"] + _SANS, 0), "narrow": (["Arial Narrow Bold.ttf", "Arial Bold.ttf"] + _SANS, 0), "black": (["Arial Black.ttf", "Arial Bold.ttf"] + _SANS, 0), "futura": (["Futura.ttc", "Arial Bold.ttf"] + _SANS, 2),
         "slab": (["Rockwell.ttc", "Arial Black.ttf"] + _SANS, 2), "storybook": (["Luminari.ttf", "Papyrus.ttc", "Georgia Bold.ttf"] + _SANS, 0), "script": (["Brush Script.ttf", "SnellRoundhand.ttc", "Georgia Bold.ttf"] + _SANS, 0), "serif": (["Georgia Bold.ttf", "Times New Roman Bold.ttf"] + _SANS, 0)}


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
        s.a, s.e = np.full((N, N, 3), .5), np.zeros((N, N, 3)); s.h = np.full((N, N), .5); s.r = np.full((N, N), .45); s.use("FASCIA")

    def use(s, reg):
        x, y, w, h = s.box = REG[reg]; k = (slice(y, y + h), slice(x, x + w)); s.A, s.M, s.H, s.R = s.a[k], s.e[k], s.h[k], s.r[k]; s.w, s.ht = w, h; return s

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


def bond(h, w, rows, cols, off=.5, jx=5, jy=3, seed=0, stack=False):
    """Running bond, rows shifted half a course so the sheet repeats through a brick and not along a bed joint. Returns (joint mask 0..1, per-brick random, second random, edge distance in pixels)."""
    g = np.random.default_rng(seed); y, x = np.mgrid[0:h, 0:w] + .5; q = y / h * rows + .5; r = q.astype(int) % rows; xs = (x / w * cols + (0 if stack else (r % 2) * off)) % cols; c = xs.astype(int); ex = np.minimum(xs - c, c + 1 - xs) * w / cols; fy = q % 1; ey = np.minimum(fy, 1 - fy) * h / rows
    return np.clip(1 - np.minimum(ex - jx / 2, ey - jy / 2), 0, 1), g.random((rows, cols))[r, c], g.random((rows, cols))[r, c], np.minimum(ex, ey)


def ramp(t, *cols):
    """Blend through sRGB byte colours with t in 0..1."""
    C = np.array(cols, float) / 255; t = np.clip(t, 0, 1) * (len(C) - 1); i = np.minimum(t.astype(int), len(C) - 2); f = (t - i)[..., None]; return C[i] * (1 - f) + C[i + 1] * f


def words(s, f, t, x, y, w, h, col, em=0.0, fit=True, **k):
    s.paint(s.text(f, t, x, y, w, h, fit=fit, **k), col, em)


def frame(s, col, w, em=0.0):
    s.rect(0, 0, s.w, w, col, em); s.rect(0, s.ht - w, s.w, w, col, em); s.rect(0, 0, w, s.ht, col, em); s.rect(s.w - w, 0, w, s.ht, col, em)


def grad(s, c0, c1, em=0.0):
    t = np.linspace(0, 1, s.ht)[:, None, None]; s.A[:] = (np.array(c0) * (1 - t) + np.array(c1) * t) / 255; s.M[:] = s.A * em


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


def poly(s, P, col, em=0.0): s.paint(fill((s.ht, s.w), [np.array(P, float)]), col, em)


def trimet_logo(s, x, y, r, disc, mark_, em=.9):
    """TriMet roundel: three interlocking rings on a disc."""
    s.paint(s.disc(x, y, r), disc, em); m = np.zeros((s.ht, s.w))
    for k in range(3): a = 2.0944 * k - 1.5708; cx, cy = x + r * .27 * math.cos(a), y + r * .27 * math.sin(a); m = np.maximum(m, np.clip(s.disc(cx, cy, r * .50) - s.disc(cx, cy, r * .33), 0, 1))
    s.paint(m, mark_, em)
    for k in range(3): a = 2.0944 * k - 1.5708; b = a + 1.25; s.line(x + r * .27 * math.cos(a) + r * .30 * math.cos(b), y + r * .27 * math.sin(a) + r * .30 * math.sin(b), x + r * .27 * math.cos(a) + r * .54 * math.cos(b), y + r * .27 * math.sin(a) + r * .54 * math.sin(b), r * .07, disc, em)


def bus_icon(s, x, y, w, h, col, bg, em=.9):
    s.rect(x, y, w, h * .84, col, em); s.rect(x + w * .10, y + h * .20, w * .80, h * .34, bg, em * .5); s.rect(x + w * .25, y + h * .06, w * .5, h * .07, bg, em * .5)
    for k in (.20, .80): s.paint(s.disc(x + w * k, y + h * .68, w * .075), bg, em * .5); s.rect(x + w * k - w * .09, y + h * .84, w * .18, h * .16, col, em)


def dots(s, rows, col, pitch=3.0):
    """Amber matrix display: rows = (text, x, y, w, h), lit cell by cell."""
    s.rect(0, 0, s.w, s.ht, (9, 9, 10)); m = np.zeros((s.ht, s.w))
    for t, x, y, w, h in rows: m = np.maximum(m, s.text("sans", t, x, y, w, h, fit=True))
    yy, xx = np.mgrid[0:s.ht, 0:s.w] + .5; cell = np.clip(1.5 - np.hypot(xx % pitch - pitch / 2, yy % pitch - pitch / 2), .62, 1); s.paint(np.clip(.05 * (cell > .9) + 1.15 * m, 0, 1) * cell, col, 1.0)


def signs_wood(s):
    jet, red, org, crm, grn = (23, 25, 31), (255, 58, 38), (255, 122, 66), (246, 232, 196), (26, 58, 38)
    s.use("TAVERN"); s.rect(0, 0, 760, 500, jet, .05); arc = lambda px, py: (px, py * .62 + .36 * np.sin(np.pi * np.clip(px, 0, 1)) + .04 - .10 * px)     # navy-black field, silver script, smiley, neon bars, red channel letters
    w = s.text("storybook", "Woodsman", 70, 34, 610, 172, warp=arc); s.paint(blur(w, 5), (120, 140, 170), .30); s.paint(w, (226, 230, 234), .85)
    for k, (a, b, y) in enumerate(((70, 244, 232), (20, 232, 262), (40, 236, 284), (520, 690, 244), (512, 742, 272), (520, 716, 296))): m = np.zeros((s.ht, s.w)); m[y - 3:y + 3, a:b] = 1; s.neon(m, (255, 244, 224), solid=True)
    s.paint(s.disc(380, 264, 72), (12, 12, 14)); s.paint(s.disc(380, 264, 58), (250, 204, 60), .85)
    for x in (360, 400): s.paint(s.disc(x, 244, 8, 15), (28, 22, 10))
    s.paint(np.clip(s.disc(380, 262, 42) - s.disc(380, 256, 41), 0, 1) * (np.mgrid[0:s.ht, 0:s.w][0] > 270), (28, 22, 10)); t = s.text("sans", "TAVERN", 42, 346, 676, 112, track=.05); s.paint(blur(t, 9), (120, 18, 14), .6); s.paint(t, (176, 32, 30), .55); s.neon(t, red, r=4.0, core=.6)
    for reg, flip in (("STUMP", False), ("STUMPE", True)):                                                            # the blade steps back at the bottom, so each face is laid out for its own side
        s.use(reg); W_, H_ = s.w, s.ht; X = lambda x0, x1: (1 - x1 if flip else x0) * W_; grad(s, (30, 66, 44), (20, 46, 30), .10); up = lambda px, py, k=-1 if flip else 1: (px, py * .86 + .14 * (px if k > 0 else 1 - px))
        for body, f, x0, x1, y0, y1, c, warp in (("STUMPTOWN", "slab", .04, .955, .05, .36, org, up), ("Coffee", "script", .05, .76, .34, .76, crm, None), ("ROASTERS", "sans", .05, .50, .80, .94, org, None)):
            m = s.text(f, body, X(x0, x1), y0 * H_, (x1 - x0) * W_, (y1 - y0) * H_, warp=warp, scale=[1.28 if i in (0, 5) else 1 for i in range(9)] if body == "STUMPTOWN" else None); s.paint(blur(m, 5), c, .28); s.paint(m, c, .92); s.neon(m, c, r=2.6, core=.5)
        m = np.zeros((s.ht, s.w)); a, b = sorted((int((1 - .60 if flip else .60) * W_), int((1 - .90 if flip else .90) * W_))); m[int(.60 * H_):int(.62 * H_) + 2, a:b] = 1; s.neon(m, crm, solid=True)
    s.use("MENU"); s.rect(0, 0, 408, 460, (30, 31, 32), .10); frame(s, (122, 84, 52), 12); words(s, "serif", "STUMPTOWN", 60, 28, 288, 34, crm, .8)
    for k, (t, c) in enumerate((("Espresso", "3.50"), ("Macchiato", "3.75"), ("Cortado", "4.00"), ("Cappuccino", "4.25"), ("Latte", "4.75"), ("Mocha", "5.25"), ("Cold Brew", "4.50"), ("Hair Bender", "3.25"), ("Holler Mtn", "3.25"))): h = 22 if "p" not in t else 27; words(s, "sans", t, 40, 88 + 38 * k, 23 * len(t) * .62, h, (236, 234, 226), .7, False); words(s, "sans", c, 312, 88 + 38 * k, 52, 22, (232, 178, 92), .7, False)
    s.use("MARKET"); s.rect(0, 0, 1024, 176, (28, 27, 26), .06); frame(s, (190, 150, 84), 7, .25); words(s, "serif", "WOODSMAN", 362, 18, 300, 30, (232, 206, 150), .75); words(s, "slab", "MARKET", 180, 54, 664, 104, (240, 214, 158), .80, False, track=.06)
    for a, b in ((40, 150), (874, 984)): [s.rect(a, y, b - a, 4, (190, 150, 84), .5) for y in (84, 96, 108, 120)]
    s.use("PAINTINGS"); s.rect(0, 0, 1024, 384, (86, 54, 38), .12); g = np.random.default_rng(4); x = 14
    for w_, hs in ((150, (160, 180)), (210, (190, 150)), (130, (120, 220)), (230, (210, 130)), (150, (170, 170)), (96, (110, 110, 110))):                                    # salon wall of Mount Hood and river landscapes in gilt frames
        y = 12
        for h in hs:
            v = s.window(x, y, w_, h - 8); f = 9; v.rect(0, 0, v.w, v.ht, (178, 132, 58), .22); v.rect(3, 3, v.w - 6, 2, (230, 190, 110), .3); q = v.window(f, f, v.w - 2 * f, v.ht - 2 * f); sky = g.integers(0, 3); grad(q, ((126, 158, 186), (206, 150, 110), (150, 160, 150))[sky], ((226, 220, 200), (240, 206, 150), (214, 216, 196))[sky], .22); a, b = q.w * g.uniform(.3, .7), q.ht * g.uniform(.15, .3); k = q.ht * .62
            poly(q, [(a - q.w * .5, k), (a, b), (a + q.w * .5, k)], (150, 164, 184), .2); poly(q, [(a - q.w * .16, b + (k - b) * .33), (a, b), (a + q.w * .16, b + (k - b) * .33), (a, b + (k - b) * .5)], (240, 242, 244), .25); q.rect(0, k, q.w, q.ht, (72, 96, 62), .16); q.rect(0, k + q.ht * .14, q.w, q.ht * .09, (130, 158, 176), .22)
            for _ in range(int(q.w / 7)): t = g.uniform(0, q.w); z = g.uniform(.15, .36) * q.ht; e = k + q.ht * g.uniform(.1, .34); poly(q, [(t - z * .22, e), (t, e - z), (t + z * .22, e)], (34, 58, 42), .14)
            y += h
        x += w_ + 8
    s.use("BOTTLES"); s.rect(0, 0, 1024, 256, (48, 30, 22), .25); grad(s, (128, 78, 42), (66, 38, 24), .35)            # four lit shelves of bottles in front of old mirror
    for r in range(4):
        y = 62 * r + 2; s.rect(0, y + 54, 1024, 8, (122, 78, 46), .30); s.rect(0, y + 52, 1024, 3, (255, 206, 132), .8); x = 4
        while x < 1012:
            w_ = int(g.integers(9, 16)); h = int(g.integers(34, 50)); c = ((150, 84, 30), (196, 120, 40), (70, 104, 60), (206, 212, 206), (110, 42, 28), (224, 176, 84), (60, 70, 96))[g.integers(0, 7)]; b = y + 53; s.rect(x, b - h * .68, w_, h * .68, c, .42); s.rect(x + w_ * .32, b - h, w_ * .36, h * .36, c, .36); s.rect(x + 1, b - h * .5, w_ - 2, h * .26, ((236, 226, 200), (30, 30, 32), (190, 60, 44))[g.integers(0, 3)], .35); s.rect(x + 2, b - h * .66, 2, h * .6, (255, 236, 200), .55); x += w_ + int(g.integers(1, 5))
    s.use("MURAL"); grad(s, (62, 92, 104), (36, 54, 60)); s.paint(s.disc(192, 196, 150), (222, 212, 190)); s.paint(s.disc(192, 196, 132), (164, 58, 42)); s.paint(s.disc(192, 196, 96), (222, 212, 190))
    for k in range(7): a = k * .8976; poly(s, [(192 + 90 * math.cos(a), 196 + 90 * math.sin(a)), (192 + 30 * math.cos(a + .45), 196 + 30 * math.sin(a + .45)), (192 + 30 * math.cos(a - .45), 196 + 30 * math.sin(a - .45))], (52, 74, 66))
    words(s, "slab", "DIVISION", 92, 352, 200, 26, (222, 212, 190))
    s.use("AFRAME"); s.rect(0, 0, 320, 480, (28, 29, 30)); frame(s, (128, 88, 54), 14); words(s, "script", "Coffee", 46, 40, 228, 96, crm); words(s, "sans", "FRESH ROASTED", 40, 156, 240, 26, (226, 150, 70)); s.rect(112, 236, 92, 74, crm); s.paint(np.clip(s.disc(212, 268, 26) - s.disc(212, 268, 16), 0, 1), crm); s.rect(96, 318, 126, 8, crm); [s.line(132 + 24 * k, 226, 138 + 24 * k, 202, 4, (200, 200, 196)) for k in range(3)]; words(s, "sans", "ESPRESSO", 54, 352, 212, 30, crm); words(s, "sans", "COLD BREW", 54, 398, 212, 30, crm)
    s.use("ESPRESSO"); s.rect(0, 0, 320, 160, (196, 198, 200), .06); s.rect(0, 0, 320, 26, (40, 40, 42)); words(s, "serif", "LA MARZOCCO", 84, 5, 152, 16, (226, 190, 110), .5); s.rect(8, 104, 304, 46, (52, 54, 58))
    for x in (60, 160, 260): s.rect(x - 24, 58, 48, 16, (80, 82, 86)); s.rect(x - 6, 74, 12, 14, (34, 34, 36)); s.rect(x - 11, 94, 22, 20, (240, 236, 226)); s.paint(s.disc(x, 42, 9), (246, 246, 240), .3); s.line(x, 42, x + 5, 37, 2, (200, 30, 24))
    for y in range(120, 150, 7): s.rect(12, y, 296, 2, (24, 24, 26))
    s.use("OPEN"); s.rect(0, 0, 320, 128, (18, 18, 22)); m = s.text("script", "Open", 50, 14, 220, 98, fit=True); s.neon(m, (255, 60, 90), solid=True, core=.5)
    s.use("HWIN"); grad(s, (246, 206, 140), (214, 150, 84), .50)                                                        # lit front room behind curtains
    for x0, x1 in ((0, 74), (182, 256)):
        for x in range(x0, x1): s.rect(x, 0, 1, 320, tuple(c * (.74 + .24 * math.sin(x * .55)) for c in (240, 224, 196)), .42)
    s.rect(104, 190, 48, 34, (255, 236, 190), .95); s.rect(124, 224, 8, 60, (80, 50, 34), .2); s.rect(74, 282, 108, 38, (92, 58, 40), .2); s.rect(84, 66, 50, 64, (120, 92, 60), .3); s.rect(89, 71, 40, 54, (110, 140, 128), .4)
    s.use("BAGS"); s.rect(0, 0, 1024, 256, (120, 84, 56), .18)                                                          # three shelves of retail coffee
    for r in range(3):
        for k in range(26): x, y = 8 + 39 * k, 85 * r + 8; c = ((196, 158, 112), (196, 158, 112), (38, 38, 40), (52, 86, 64))[(k // 4 + r) % 4]; s.rect(x, y, 33, 70, c, .24); s.rect(x, y, 33, 9, tuple(v * .7 for v in c), .2); s.rect(x + 5, y + 24, 23, 26, (240, 232, 214), .32); s.rect(x + 8, y + 29, 17, 4, ((196, 60, 40), (40, 90, 140), (220, 150, 40), (60, 120, 70))[(k // 2 + r) % 4], .3)
        s.rect(0, 85 * r + 78, 1024, 7, (92, 62, 40), .15)
    s.use("CURTAIN"); u = np.mgrid[0:256, 0:512][1]; f = .74 + .20 * np.sin(u * 2 * np.pi / 32) + .06 * np.sin(u * 2 * np.pi / 12.8); s.A[:] = np.array([.93, .90, .80]) * f[..., None]; s.M[:] = s.A * np.array([.50, .42, .30]); s.H[:] = f
    s.use("BLIND"); v = np.mgrid[0:256, 0:512][0] % 12 / 12; f = .30 + .55 * v; s.A[:] = np.array([.42, .37, .31]) * f[..., None]; s.M[:] = np.array([1.0, .66, .34]) * (.42 * (v < .17) + .05)[..., None]; s.H[:] = v
    s.use("GRILLE"); s.rect(0, 0, 192, 192, (52, 54, 56)); [s.rect(6, y, 180, 5, (154, 158, 160)) for y in range(8, 188, 11)]; frame(s, (176, 180, 182), 6)
    s.use("FAN"); s.rect(0, 0, 184, 184, (60, 62, 64)); s.paint(s.disc(92, 92, 88), (22, 22, 24)); [poly(s, [(92, 92), (92 + 78 * math.cos(k * 1.2566), 92 + 78 * math.sin(k * 1.2566)), (92 + 78 * math.cos(k * 1.2566 + .6), 92 + 78 * math.sin(k * 1.2566 + .6))], (120, 122, 124)) for k in range(5)]
    for r in (22, 40, 58, 76): s.paint(np.clip(s.disc(92, 92, r + 1.4) - s.disc(92, 92, r - 1.4), 0, 1), (150, 152, 154))
    s.use("GILT"); s.rect(0, 0, 768, 96, (26, 26, 27)); words(s, "serif", "THE WOODSMAN TAVERN", 30, 24, 708, 48, (232, 184, 92), .55)
    for n in ("N4537", "N4525", "N4524"): s.use(n); s.rect(0, 0, 192, 96, (26, 26, 27)); words(s, "serif", n[1:], 20, 20, 152, 56, (236, 196, 110), .35)
    s.use("PARK10"); s.rect(0, 0, 128, 192, (242, 244, 242)); frame(s, (30, 120, 80), 4); s.paint(np.clip(s.disc(64, 52, 38) - s.disc(64, 52, 31), 0, 1), (30, 120, 80)); words(s, "sans", "P", 48, 30, 32, 44, (30, 120, 80)); words(s, "sans", "10", 38, 102, 52, 36, (30, 120, 80)); words(s, "sans", "MINUTES", 20, 148, 88, 16, (30, 120, 80))
    s.use("METERS"); s.rect(0, 0, 192, 192, (150, 154, 158))
    for a, b in ((52, 52), (140, 52), (52, 140), (140, 140)): s.paint(s.disc(a, b, 36), (96, 100, 104)); s.paint(s.disc(a, b, 29), (222, 226, 224)); s.rect(a - 17, b - 9, 34, 11, (24, 24, 26)); s.rect(a - 12, b + 8, 24, 3, (90, 90, 92))
    s.use("POSTER"); s.rect(0, 0, 128, 192, (226, 204, 160)); s.paint(s.disc(64, 78, 42), (190, 70, 44)); words(s, "slab", "LIVE", 28, 16, 72, 20, (40, 34, 30)); [s.rect(22, 138 + 12 * k, 84 - 14 * k, 5, (60, 50, 44)) for k in range(4)]
    s.use("GARAGE"); s.rect(0, 0, 512, 384, (150, 72, 46))
    for r in range(4): [(s.rect(10 + 126 * c, 96 * r + 12, 114, 72, (128, 58, 36)), s.rect(10 + 126 * c, 96 * r + 12, 114, 4, (92, 40, 26)), s.rect(10 + 126 * c, 96 * r + 80, 114, 4, (178, 96, 66))) for c in range(4)]; s.rect(0, 96 * r, 512, 3, (70, 30, 20))
    s.rect(236, 346, 40, 10, (40, 38, 36))
    s.use("HOURS"); s.rect(0, 0, 192, 192, (34, 35, 36), .05); words(s, "serif", "HOURS", 46, 16, 100, 26, crm, .4); [(words(s, "sans", a, 18, 58 + 30 * k, 66, 16, crm, .35), words(s, "sans", b, 98, 58 + 30 * k, 76, 16, crm, .35)) for k, (a, b) in enumerate((("WED-THU", "5-9"), ("FRI-SAT", "5-10"), ("SUNDAY", "5-9"), ("MON-TUE", "CLOSED")))]
    s.use("NEWS"); s.rect(0, 0, 256, 320, (34, 70, 168)); s.rect(20, 92, 216, 170, (20, 26, 40)); s.rect(34, 104, 188, 146, (232, 230, 222)); words(s, "serif", "WEEK", 46, 112, 164, 30, (30, 30, 30)); s.rect(46, 152, 90, 86, (120, 130, 126)); [s.rect(146, 154 + 12 * k, 64, 5, (110, 110, 110)) for k in range(7)]; words(s, "sans", "FREE", 60, 22, 136, 50, (250, 220, 60))
    s.use("PASTRY"); s.rect(0, 0, 512, 192, (236, 214, 176), .40)
    for r in range(2): s.rect(0, 96 * r + 84, 512, 10, (196, 198, 200), .35); [(s.paint_at(None, 40 + 48 * k, 96 * r + 66, 19, 12, ((206, 140, 66), (176, 104, 44), (226, 176, 96), (120, 70, 40))[(k // 3 + 2 * r) % 4], .45), s.paint_at(None, 36 + 48 * k, 96 * r + 61, 9, 4, (244, 206, 136), .5)) for k in range(10)]


def signs_fx2(s):
    em, wht, lim, blu, stl, org = (0, 122, 51), (246, 248, 246), (92, 208, 36), (30, 98, 176), (182, 186, 188), (226, 88, 48)
    s.use("HEAD"); s.rect(0, 0, 300, 852, em, .62); trimet_logo(s, 150, 196, 84, wht, em); bus_icon(s, 86, 342, 128, 148, wht, em); words(s, "futura", "FX2", 52, 548, 196, 112, wht, .95, False); words(s, "sans", "DIVISION", 60, 700, 180, 30, wht, .8)
    s.use("STRIPES"); y, x = np.mgrid[0:852, 0:300] + .5; t = y - 60 - 84 * (x / 300 - .5); s.rect(0, 0, 300, 852, lim, .40)                                  # all joints fall 12 cm across the blade, as built
    for a, b, c, e in ((-999, 0, em, .62), (110, 170, blu, .35), (450, 560, blu, .35), (760, 2000, stl, 0.0)): s.paint(np.clip(np.minimum(t - a, b - t) + .5, 0, 1), c, e)
    s.use("MAP"); s.rect(0, 0, 480, 640, wht, .55); s.rect(0, 0, 480, 92, em, .6); trimet_logo(s, 48, 46, 31, wht, em); words(s, "futura", "FX2-Division", 92, 22, 250, 46, wht, .8); words(s, "sans", "ROUTE MAP", 360, 36, 104, 20, wht, .8); P = [(70, 560), (70, 470), (128, 412), (128, 300), (196, 232), (420, 232), (420, 142)]
    for k in range(7): s.line(20 + 70 * k, 110, 20 + 70 * k, 620, 1.5, (214, 220, 214), .5)
    for k in range(8): s.line(14, 120 + 66 * k, 466, 120 + 66 * k, 1.5, (214, 220, 214), .5)
    s.line(22, 620, 104, 110, 26, (176, 208, 230), .5)
    for a, b in zip(P, P[1:]): s.line(*a, *b, 12, em, .6)
    for a, b, n in ((70, 560, "PSU South"), (70, 490, "Union Station"), (128, 392, "SE 20th"), (128, 346, "SE 26th / 30th / 34th"), (128, 300, "Chavez / 51st"), (230, 232, "SE 82nd"), (330, 232, "SE 122nd"), (420, 142, "Gresham")):
        s.paint(s.disc(a, b, 11), em, .6); s.paint(s.disc(a, b, 6.5), wht, .7); w_ = 9.4 * len(n); words(s, "sans", n, a - w_ - 20 if n == "Gresham" else a + 20 if b != 232 else a - w_ / 2, b - 9 if b != 232 else b + 20, w_, 18, (30, 40, 36), .1)
    s.rect(226, 510, 240, 110, (226, 236, 226), .5); words(s, "sans", "EVERY 12 MINUTES", 238, 522, 216, 20, em, .5); words(s, "sans", "Gresham - Downtown", 238, 554, 200, 18, (40, 50, 46), .1); words(s, "sans", "Pay with Hop on board", 238, 586, 212, 18, (40, 50, 46), .1)
    s.use("SCHED"); s.rect(0, 0, 240, 400, wht, .70); s.rect(0, 0, 240, 62, em, .7); words(s, "futura", "FX2", 16, 14, 76, 34, wht, .9); words(s, "sans", "SCHEDULE", 108, 24, 116, 18, wht, .9); g = np.random.default_rng(2)
    for r in range(17):
        if r % 2: s.rect(8, 74 + 18 * r, 224, 18, (224, 236, 226), .65)
        for c in range(5): s.rect(16 + 43 * c, 79 + 18 * r, 30 - 4 * int(g.integers(0, 2)), 7, (60, 70, 66) if c else em, .1)
    s.use("HOP"); s.rect(0, 0, 240, 320, em, .55); words(s, "futura", "hop", 52, 20, 136, 62, wht, .95); words(s, "sans", "FASTPASS", 58, 92, 124, 17, wht, .9); s.rect(24, 126, 192, 172, (14, 20, 18)); s.paint(np.clip(s.disc(120, 212, 64) - s.disc(120, 212, 57), 0, 1), lim, .95); words(s, "sans", "TAP HERE", 72, 281, 96, 13, wht, .9)
    for k in range(3): r = 14 + 11 * k; yy, xx = np.mgrid[0:s.ht, 0:s.w]; s.paint(np.clip(s.disc(100, 206, r + 2.6) - s.disc(100, 206, r - 2.6), 0, 1) * (np.abs(yy - 206) < (xx - 100) * .9), wht, .95)
    s.use("BUS"); nz = noise(1060, 448, 5.5, 1.96, .5, 1, seed=61); s.A[:] = np.array(BUSRED_RGB) * (.90 + .24 * (nz - .5))[..., None]; s.R[:] = .86; wear = np.clip(1.25 - 1.6 * np.clip(noise(1060, 448, 5.5, 1.96, .9, 2, seed=62) - .58, 0, 1) * 3, .25, 1)
    for t, y in (("ONLY", 40), ("BUS", 560)): s.paint(s.text("narrow", t, 26, y, 396, 460) * wear, (236, 234, 226))
    s.use("CAB"); s.rect(0, 0, 300, 480, (196, 199, 202)); s.A[:] *= (.93 + .14 * (noise(480, 300, 24, .5, .8, 1, seed=63) - .5))[..., None]; s.rect(0, 30, 300, 74, em, .30); trimet_logo(s, 46, 67, 25, wht, em, .5); words(s, "futura", "FX2 POWER", 88, 52, 190, 30, wht, .5); s.rect(149, 104, 3, 376, (70, 72, 76)); [s.rect(30 + 150 * c, 380 + 12 * k, 90, 5, (64, 66, 70)) for c in (0, 1) for k in range(6)]; s.rect(160, 236, 12, 46, (60, 62, 66)); poly(s, [(216, 176), (246, 228), (186, 228)], (250, 206, 40)); s.line(218, 190, 212, 206, 5, (30, 30, 30)); s.line(212, 206, 220, 218, 5, (30, 30, 30)); s.R[:] = .32
    s.use("TRASH"); s.rect(0, 0, 520, 240, (24, 25, 27))
    for y in range(6, 236, 23): s.rect(0, y, 520, 14, (160, 164, 168)); s.rect(0, y, 520, 3, (206, 210, 212))
    for x in range(0, 520, 87): s.rect(x, 0, 9, 240, (140, 144, 148))
    s.use("POST"); s.rect(0, 0, 100, 400, em, .5); trimet_logo(s, 50, 58, 34, wht, em); words(s, "futura", "FX2", 16, 112, 68, 40, wht, .9); words(s, "sans", "REAR", 20, 190, 60, 20, wht, .8); words(s, "sans", "DOOR", 20, 222, 60, 20, wht, .8); s.rect(0, 300, 100, 30, lim, .4); s.rect(0, 346, 100, 18, blu, .35)
    s.use("RULES"); s.rect(0, 0, 120, 400, wht, .12); [words(s, "sans", t, 16, 22 + 34 * k, 88, 22, (28, 44, 90)) for k, t in enumerate(("Transit", "Use", "Only"))]; s.paint(np.clip(s.disc(60, 222, 42) - s.disc(60, 222, 35), 0, 1), (196, 36, 32)); s.rect(34, 217, 46, 9, (40, 40, 44)); s.line(32, 194, 88, 250, 6, (196, 36, 32)); [s.rect(18, 292 + 15 * k, 84 - 10 * (k % 2), 5, (70, 80, 110)) for k in range(5)]
    for k, v in STATIONS.items(): s.use(f"LED_{k}"); dots(s, (("FX2-Division", 12, 12, 576, 44), (f"Gresham {v[7]} min  ·  Downtown {v[8]} min", 12, 74, 576, 38)), (255, 176, 40))
    for k in STATIONS:
        if k[-1] == "E": s.use(f"NAME_{k[:2]}"); s.rect(0, 0, 560, 110, blu, .42); words(s, "sans", f"SE {STATIONS[k][6]}", 92, 28, 440, 54, wht, .92); trimet_logo(s, 48, 55, 30, wht, blu)


BUSRED_RGB = (.53, .085, .075)


def tex_signage():
    """Every sign, screen and picture of one site on one sheet, plus the flat colour swatches along the bottom."""
    s = Sheet(); s.a[:] = .5; (signs_wood if SITE == "wood" else signs_fx2)(s)
    SW = {"white": ((250, 250, 248), .9), "led": ((255, 246, 228), 1.0), "warm": ((255, 206, 140), 1.0), "red": ((255, 50, 36), 1.0), "lime": ((92, 208, 36), .55), "emerald": ((0, 122, 51), .6), "cream": ((214, 178, 126), .22), "yellow": ((250, 206, 60), .8), "amber": ((255, 168, 60), 1.0), "ice": ((206, 224, 232), .25),
          "blue": ((30, 98, 176), .4), "black": ((12, 12, 14), 0.0), "screen": ((120, 170, 200), .8), "navy": ((24, 32, 54), .1), "dusk": ((40, 32, 28), .08), "offwhite": ((226, 226, 220), .05)}
    for n, i in SWATCH.items(): c, e = SW[n]; s.a[N - 64:, 64 * i:64 * i + 64] = np.array(c) / 255; s.e[N - 64:, 64 * i:64 * i + 64] = np.array(c) / 255 * e
    orm = np.dstack([np.ones((N, N)), np.clip(s.r, .05, 1), np.zeros((N, N))]); return np.clip(s.a, .004, 1), normal_from(s.h, 1.2), orm, np.clip(s.e, 0, 1)


def frit_image():
    """RGBA glass sheet: pale frit dashes in leaning triplets, dense at the foot and thin at eye level, over a faint green body tint."""
    a = np.zeros((N, N, 4)); a[..., :3] = (.50, .70, .66); a[..., 3] = .20; g = np.random.default_rng(12); ink = np.array((.86, .94, .91))

    def dashes(reg, px=512.0):
        x, y, w, h = GLASSMAP[reg]; c = a[y:y + h, x:x + w]; W_, H_ = .058 * px, .043 * px; m = np.zeros((h, w)); yy, xx = np.mgrid[0:int(H_ * .78), 0:int(W_ * 1.1)] + .5; st = []
        for lean in (-1, 1): k = np.zeros(yy.shape); [np.maximum(k, np.clip(2.6 - np.abs(xx - (W_ * (.24 + .25 * j) + lean * (yy - yy.shape[0] / 2) * .32)), 0, 1), out=k) for j in range(3)]; st.append(k)
        for r in range(int(h / H_) - 1):
            f = 1 - (r + .5) * H_ / h; p = .03 + .90 * max(0, 1 - f / .58) ** 1.15 + .34 * max(0, (f - .86) / .14)
            for q in range(int(w / W_) - 1):
                if g.random() < p: y0, x0 = int(r * H_), int((q + (r % 2) * .5) * W_); t = st[int(g.integers(0, 2))]; m[y0:y0 + t.shape[0], x0:x0 + t.shape[1]] = np.maximum(m[y0:y0 + t.shape[0], x0:x0 + t.shape[1]], t)
        c[..., :3] = c[..., :3] * (1 - m[..., None]) + ink * m[..., None]; c[..., 3] = np.maximum(c[..., 3], .84 * m)
    dashes("SCREEN"); dashes("END"); x, y, w, h = GLASSMAP["END"]; c = a[y:y + h, x:x + w]; v = Sheet.__new__(Sheet); v.A, v.M, v.H, v.R = np.zeros((h, w, 3)), np.zeros((h, w, 3)), np.zeros((h, w)), np.zeros((h, w)); v.w, v.ht = w, h; m = np.maximum(v.text("futura", "TRI", 62, 186, 112, 48), v.text("futura", "MET", 282, 186, 142, 48)); trimet_logo(v, 228, 210, 40, (255, 255, 255), (0, 0, 0), 0); m = np.maximum(m, v.A[..., 0]); c[160:262, 40:440] = (.50, .70, .66, .20)
    c[..., :3] = c[..., :3] * (1 - m[..., None]) + np.array((.93, .97, .96)) * m[..., None]; c[..., 3] = np.maximum(c[..., 3], .92 * m); e = 3; c[:e], c[-e:], c[:, :e], c[:, -e:] = [(.62, .88, .80, .75)] * 4
    x, y, w, h = GLASSMAP["TINT"]; a[y:y + h, x:x + w] = (.36, .60, .60, .46); a[y:y + h, x:x + 8] = (.30, .34, .36, .95); x, y, w, h = GLASSMAP["CLEAR"]; a[y:y + h, x:x + w] = (.55, .72, .70, .16); return a


def band_texture(k, h, hm, wm):
    """albedo, height, roughness, metal, emission share for one trim band."""
    w = N; n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, w, hm, wm, b, lo, hi, 900 + 17 * s + len(k) * 7 + ord(k[0])); fine = n(.3, 25, s=1); mid = n(1.2, .5, s=2); y, x = np.mgrid[0:h, 0:w]; one = np.ones((h, w)); met = 0.0; grey = lambda a: np.dstack([a] * 3)
    if k == "BRICK":                                   # combed wire-cut brick, 48 courses of 8 cm, pale mortar
        j, r1, r2, e = bond(h, w, 48, 48, .5, 2.6, 2.8, 31); comb_ = .5 + .5 * np.sin(x * 2 * np.pi / 3.01 + 9 * r1); a = ramp(r1, (116, 48, 34), (142, 58, 40), (156, 68, 46), (128, 52, 38), (168, 78, 54)) * np.where(r2 > .88, .68, 1)[..., None] * (.80 + .20 * fine + .12 * (mid - .5) + .14 * comb_)[..., None]; return a * (1 - j[..., None]) + np.array([.60, .56, .50]) * (.84 + .24 * fine)[..., None] * j[..., None], np.clip(e / 3, 0, 1) * .7 + .18 * comb_ + .15 * fine, .88 * one, met
    if k == "SOLDIER":                                 # upright course with the same clay
        p = x / w * 48 % 1; i = (x * 48 // w) % 48; r = np.random.default_rng(5).random(48)[i]; e = np.minimum(np.minimum(p, 1 - p) * w / 48, np.minimum(y, h - 1 - y)); j = np.clip(3.2 - e, 0, 1); cb = .5 + .5 * np.sin(y * 2 * np.pi / 5); a = ramp(r, (122, 50, 36), (150, 64, 44), (134, 56, 40), (164, 76, 52)) * (.80 + .2 * fine + .14 * cb)[..., None]; return a * (1 - j[..., None]) + np.array([.60, .56, .50]) * (.84 + .24 * fine)[..., None] * j[..., None], np.clip(e / 5, 0, 1) * .8 + .1 * cb, .88 * one, met
    if k == "SHINGLE":                                 # 16 courses of random-width cedar shingles, painted
        q = y * 16 / h; r = q.astype(int) % 16; f = q % 1; g = np.random.default_rng(3); ed = np.zeros((h, w)); tone = np.zeros((h, w))
        for i in range(16):
            c = np.sort(g.choice(np.arange(8, w - 8, 9), 92, False)); e = np.abs(np.arange(w)[None] - c[:, None]).min(0); t = g.random(93)[np.searchsorted(c, np.arange(w))]; ed = np.where(r == i, np.clip(1.8 - e, 0, 1), ed); tone = np.where(r == i, t, tone)
        gr = noise(h, w, hm * 1.2, wm * 10, .9, .5, seed=7); a = (.72 + .20 * tone + .16 * (gr - .5)) * (1 - .5 * ed) * (1 - .55 * np.clip(f * 7 - 6, 0, 1)); return np.dstack([a, a * .985, a * .96]), f * .8 - .5 * ed + .15 * gr, .82 * one, met
    if k == "CEDAR":
        b = y * 24 // h; r_ = np.random.default_rng(8); L = r_.uniform(.05, .95, 24)[b]; seg = ((x / w * 4 + L) % 4).astype(int); tone = r_.random((24, 5))[b, seg]; gr = noise(h, w, hm * 14, wm * .7, 1.0, .4, seed=45); ed = y % (h / 24); g = np.clip(2.2 - np.minimum(ed, h / 24 - ed), 0, 1); a = ramp(.15 + .6 * tone + .7 * (gr - .5), (150, 92, 56), (186, 122, 76), (210, 148, 96), (226, 172, 120)) * (.92 + .12 * fine)[..., None] * (1 - .6 * g)[..., None]; return a, .5 + .35 * gr - .6 * g, .58 + .15 * gr, met
    if k == "STUCCO": return np.array([.94, .93, .91]) * (.88 + .12 * fine + .12 * (mid - .5))[..., None], fine, .90 * one, met
    if k == "COMP":                                    # asphalt shingles, 16 courses, weathered grey-brown
        j, r1, r2, e = bond(h, w, 16, 64, .5, 1.6, 2.2, 23); a = ramp(.2 + .6 * r1 + .5 * (fine - .5), (70, 66, 64), (96, 90, 86), (118, 110, 104)) * (1 - .45 * j)[..., None] * (.9 + .2 * mid)[..., None]; return a, np.clip(e / 3, 0, 1) * .6 + .4 * fine, .93 * one, met
    if k == "CONC": a = .76 + .16 * (mid - .5) + .14 * (fine - .5) - .10 * np.clip(n(1.5, .4, 4, 7) - .55, 0, 1); return np.dstack([a, a * .985, a * .95]), .5 * fine + .4 * mid, .84 * one, met
    if k == "PAVE":                                    # broom-finished slabs: 1.5 m scoring, darker joints, gum and water stains
        gx, gy = w * 1.5 / wm, h * 1.5 / hm; gx, gy = w / round(w / gx), h / max(1, round(h / gy)); e = np.minimum(np.minimum(x % gx, gx - x % gx), np.minimum(y % gy, gy - y % gy)); g = np.clip(2.2 - e, 0, 1); rim = np.clip(1 - np.abs(e - 7) / 5, 0, 1); br = noise(h, w, hm * 1.0, wm * 24, .5, 6, seed=33); st = np.clip(n(1.4, .2, 3, 5) - .56, 0, 1); spot = np.clip((n(.6, 3, 9, 6) - .88) * 9, 0, 1); a = (.70 + .12 * (mid - .5) + .10 * (fine - .5) + .08 * (br - .5) + .03 * rim - .30 * st - .10 * spot) * (1 - .52 * g); return np.dstack([a, a * .985, a * .945]), .4 * fine + .3 * br - .9 * g, .86 * one, met
    if k == "TACT":                                    # yellow ADA panel: truncated domes 6 cm apart, panel joints every 1.22 m
        nx, ny = 80, 10; px, py = (x + .5) / w * nx % 1 - .5, (y + .5) / h * ny % 1 - .5; d = np.hypot(px, py) * .061; dome = np.clip((.0185 - d) / .006, 0, 1); rim = np.clip(1 - np.abs(d - .0195) / .003, 0, 1); jt = np.clip(2 - np.minimum(x % (w // 4), w // 4 - x % (w // 4)), 0, 1); a = (.88 + .08 * dome - .22 * rim * (py > 0) - .10 * rim + .10 * (mid - .5) + .08 * (fine - .5)) * (1 - .5 * jt); return grey(a), dome, .70 * one, met
    if k == "KERBC": jt = np.clip(2.4 - np.minimum(x % (w // 4), w // 4 - x % (w // 4)), 0, 1); a = (.80 + .14 * (mid - .5) + .14 * (fine - .5)) * (1 - .45 * jt); return np.dstack([a, a * .99, a * .96]), .5 * fine - .8 * jt, .85 * one, met
    if k == "FIN":                                     # lime panel with a border rail, fixings and thrown frit shadow
        a = .96 * (.95 + .06 * mid); e = np.minimum(y, h - 1 - y); rail = np.clip(9 - e, 0, 1); sx, sy = (x + .5) % (w / 4) - w / 8, np.minimum(np.abs(y - 20), np.abs(y - (h - 20))); scr = np.clip(4.5 - np.hypot(sx, sy), 0, 1); c = np.array([1.0, 1.0, 1.0]) * a[..., None]; c = c * (1 - .30 * rail[..., None]); return c * (1 - scr[..., None]) + .55 * scr[..., None], .4 * rail + scr, .36 * one, met, (.16, .16, .16)
    if k == "BUSRED": tyre = .5 + .5 * np.cos((y / h - .5) * 2 * np.pi * 2); wr = np.clip((n(1.1, .6, 9, 4) - .60) * 2.4, 0, 1) * (.3 + .7 * tyre); a = np.array(BUSRED_RGB)[None, None] * (.92 + .30 * (fine - .5) + .22 * (mid - .5))[..., None]; return a * (1 - .55 * wr[..., None]) + np.array([.24, .23, .23]) * .55 * wr[..., None], fine, .86 * one - .1 * tyre, met
    if k == "PAINT": a = .97 * (.94 + .07 * mid + .04 * (fine - .5)); return grey(a), .5 + .15 * fine, .46 + .10 * mid, met
    if k == "METAL": a = .95 * (.90 + .12 * mid); return grey(a), .5 * one, .38 + .16 * mid, .55
    if k == "STEEL": br = noise(h, w, hm * 20, wm * .5, .8, .5, seed=77); a = .86 * (.86 + .26 * br); return np.dstack([a, a, a * 1.01]), .3 * br, .27 + .15 * br, .85
    if k == "RUBBER": a = .90 * (.85 + .2 * fine); return grey(a), fine, .68 * one, met
    if k == "FLOOR":                                   # oak strip, 20 boards, oiled; glows a little under the pendants
        b = y * 20 // h; r_ = np.random.default_rng(6); L = r_.uniform(0, 1, 20)[b]; seg = ((x / w * 9 + L) % 9).astype(int); tone = r_.random((20, 10))[b, seg]; gr = noise(h, w, hm * 12, wm * .8, 1.0, .5, seed=46); ed = y % (h / 20); g = np.clip(1.6 - np.minimum(ed, h / 20 - ed), 0, 1); a = (.58 + .20 * tone + .30 * (gr - .5)) * (1 - .5 * g); return np.dstack([a, a * .86, a * .68]), .4 * gr - .6 * g, .36 + .1 * gr, met, (.30, .24, .17)
    if k == "CEIL": p = .5 + .5 * np.sin(y / h * 2 * np.pi * 20); jo = np.clip(5 - np.abs(x % (w / 16) - w / 32), 0, 1); a = (.80 * (.80 + .20 * p) * (.95 + .07 * mid)) * (1 - .35 * jo); return np.dstack([a, a * .96, a * .88]), p + jo, .85 * one, met, (.30, .25, .18)
    if k == "INWALL": a = .88 * (.97 + .05 * (mid - .5)); return np.dstack([a, a * .94, a * .82]), .5 * one, .7 * one, met, (.40, .33, .23)
    if k == "ROOF": q = x % (w / 16); seam = np.clip(2.2 - np.minimum(q, w / 16 - q), 0, 1); d = np.clip(n(1.3, .15, 4, 3) - .52, 0, 1); a = .84 + .10 * (mid - .5) + .07 * (fine - .5) - .46 * d - .14 * seam; return np.dstack([a, a, a * .985]), .3 * fine + .5 * seam, .84 * one, met
    if k == "WOOD": gr = noise(h, w, hm * 12, wm * .8, 1.0, .4, seed=52); p = y % (h / 8); g = np.clip(1.8 - np.minimum(p, h / 8 - p), 0, 1); a = (.86 + .34 * (gr - .5) + .05 * (fine - .5)) * (1 - .4 * g); return np.dstack([a, a * .97, a * .92]), gr - .5 * g, .52 * one, met, (.07, .055, .035)
    ch = n(.2, 14, 70, 3); return ramp(ch * 1.3 - .15, (70, 56, 46), (122, 98, 80), (176, 152, 128)) * 1.25, ch, .95 * one, met


def sheet(bands, rows, fn, ks):
    al, nr, om, em = np.zeros((N, N, 3)), np.zeros((N, N, 3)), np.ones((N, N, 3)), np.zeros((N, N, 3))
    for k, (h, hm, wm, _) in bands.items():
        r = slice(*rows[k]); t = fn(k, h, hm, wm); al[r] = np.clip(t[0], .004, 1); nr[r] = normal_from(t[1], ks.get(k, 2.0)); om[r, :, 1] = np.clip(t[2], .05, 1); om[r, :, 2] = t[3]
        om[r, :, 0] = np.clip(.72 + .5 * (t[1] - blur(t[1], 6)) + .22, .45, 1)                     # cavity occlusion from the height field
        if len(t) > 4: em[r] = np.clip(al[r] * np.array(t[4]) * 2, 0, 1)                            # bright map, low emission strength
    return al, nr, om, em


def textures():
    """All sheets of the current site: name -> (albedo, normal, orm[, emission]); FritGlass is a single RGBA image."""
    R = lambda b: {k: BAND[SITE][k][1:3] for k in b}
    if SITE == "fx2": return {"Platform": sheet(DECK, R(DECK), band_texture, {"TACT": 4.5, "PAVE": 2.0, "PAINT": .4, "METAL": .3, "STEEL": .4, "FIN": 1.0, "BUSRED": 1.4})[:3], "Signage": tex_signage(), "FritGlass": (frit_image(),)}
    return {"Walls": sheet(WALLS, R(WALLS), band_texture, {"BRICK": 3.0, "SHINGLE": 2.6, "STUCCO": 1.4, "SOLDIER": 3.0})[:3], "TrimInterior": sheet(TRIM, R(TRIM), band_texture, {"PAINT": .4, "METAL": .3, "STEEL": .4, "FLOOR": 1.0, "INWALL": .2, "WOOD": 1.2}), "Signage": tex_signage()}


def check_textures(tex):
    for name, t in tex.items():
        for k, a in zip(("albedo", "normal", "orm", "emission"), t): assert a.shape in ((N, N, 3), (N, N, 4)) and np.isfinite(a).all() and a.max() > .6, (SITE, name, k, a.max()); print(f"  {SITES[SITE]['pre']}_{name}_{k:<9} {a.shape[2]} channels  max {a.max():.2f}  mean {a.mean():.2f}")


# ------------------------------------------------------------------------------------------------ checks that need no Blender
BUILD = {"wood": build_wood, "fx2": build_fx2}


def inside(x, z, ring):
    c = False
    for a, b in zip(ring, ring[1:] + ring[:1]):
        if (a[1] > z) != (b[1] > z) and x < (b[0] - a[0]) * (z - a[1]) / (b[1] - a[1]) + a[0]: c = not c
    return c


def seg_dist(x, z, a, b):
    dx, dz = b[0] - a[0], b[1] - a[1]; t = max(0, min(1, ((x - a[0]) * dx + (z - a[1]) * dz) / max(dx * dx + dz * dz, 1e-9))); return math.hypot(x - a[0] - t * dx, z - a[1] - t * dz)


def used(objs=None):
    """(object, material, vertex) of every vertex a face uses."""
    for (o, m), b in BUCKETS.items():
        if objs is None or o in objs:
            for i in {i for f in b.f for i in f}: yield o, m, b.v[i]


def bounds(objs=None):
    V = [v for *_, v in used(objs)]; return [min(v[k] for v in V) for k in range(3)], [max(v[k] for v in V) for k in range(3)]


def check_mesh():
    """Budget, finite data, no degenerate faces, sane markers. Returns (triangles, lowest corner, highest corner)."""
    s = SITES[SITE]; tris, per, mats, kinds = 0, {}, {}, {}
    for (o, m), b in BUCKETS.items():
        assert len(b.v) == len(b.uv) == len(b.c) and len(b.f) == len(b.s), (o, m); assert all(math.isfinite(k) for v in b.v + b.uv for k in v), (o, m, "not finite"); assert all(-1e-6 <= v[1] <= 1 + 1e-6 for v in b.uv), (o, m, "v leaves the sheet"); t = 0
        for f in b.f: assert len(set(f)) == len(f) and norm(normal([b.v[i] for i in f])) > 1e-7, (o, m, "degenerate face"); t += len(f) - 2
        tris += t; per[o] = per.get(o, 0) + t; mats[m] = mats.get(m, 0) + t
    assert set(mats) == set(s["mats"]), (set(mats), s["mats"])
    for n, p, R, k in MARK:
        kinds[n.split("_")[0]] = kinds.get(n.split("_")[0], 0) + 1; assert abs(dot(cross(R[0], R[1]), R[2]) - 1) < 1e-3 and all(abs(norm(c) - 1) < 1e-3 for c in R) and min(k) > 0, (n, "marker basis", R, k)
        if n.startswith("FLOOR"): assert R[1][1] > .9, (n, "floor marker is not facing up", R)
    assert set(kinds) == {"BOX", "FLOOR", "PROP", "POLE"} and len({m[0] for m in MARK}) == len(MARK), kinds; lo, hi = bounds(); fm = lambda v: "(" + ", ".join(f"{k:.2f}" for k in v) + ")"
    print(f"[{SITE}] {s['glb']}\n  triangles {tris}  (budget {s['tris'][0]} to {s['tris'][1]})\n  by node {per}\n  by material {mats}   dropped faces {DROPPED}\n  bounds {fm(lo)} .. {fm(hi)}\n  {s['markers']}: {len(MARK)}  {kinds}"); assert s["tris"][0] <= tris <= s["tris"][1], ("triangle budget", SITE, tris); return tris, lo, hi


def check_wood(info):
    """Both buildings sit on their surveyed footprints, are founded below grade, and keep off the carriageway and the neighbours."""
    for i, (b, want) in enumerate(zip(info, SITES["wood"]["brief"])):
        fx, fz = [p[0] for p in b["ring"]], [p[1] for p in b["ring"]]; got = (min(fx), max(fx), min(fz), max(fz)); own = SITES["wood"]["ids"][i]
        assert all(abs(a - c) < .12 for a, c in zip(got, want)), ("footprint differs from the brief", got, want)
        assert all(abs(a - c) < (.30 if i == 0 else .62) for a, c in zip(b["walls"], got)), ("walls leave the survey", b["walls"], got); assert b["bottom"] <= b["base"] - 1.2
        x0, x1, z0, z1 = got; print(f"  {own}  survey X {x0:.2f}..{x1:.2f}  Z {z0:.2f}..{z1:.2f}   foundation {b['bottom']:.2f}, lowest ground {b['base']:.2f}\n    suggested shell_cut  Rect2({x0 - .4:.1f}, {z0 - .4:.1f}, {x1 - x0 + .8:.1f}, {z1 - z0 + .8:.1f})   old_obbs  Vector2({(x0 + x1) / 2:.1f}, {(z0 + z1) / 2:.1f})")
        for bid, ring in RINGS:
            if bid != own and x0 - .4 < sum(p[0] for p in ring) / len(ring) < x1 + .4 and z0 - .4 < sum(p[1] for p in ring) / len(ring) < z1 + .4: print(f"    note: footprint {bid} also lies in that rectangle")
    worst, lap = 99, 0.0
    for o, m, v in used():
        d = abs(v[2] - centre(v[0])); worst = min(worst, d); assert d > KERB, ("something stands on the carriageway", o, v)
        for bid, ring in RINGS:
            if bid not in SITES["wood"]["ids"] and inside(v[0], v[2], ring): lap = max(lap, min(seg_dist(v[0], v[2], a, b) for a, b in zip(ring, ring[1:] + ring[:1]))); assert lap < .30, ("inside a neighbour", bid, o, v, lap)
    print(f"  party-wall overlap with neighbouring footprints {lap:.2f} m")
    print(f"  nearest geometry to the Division centreline {worst:.2f} m (rendered kerb face at 6.49)")


def check_fx2(W):
    """Every platform is flush on the kerb line, out of the traffic lane, out of every building and clear of the side streets."""
    lanes = [l["pts"] for l in RUNTIME["traffic_lanes"] if l["name"] == "Southeast Division Street"]; far = max(abs(centre(x) - z) for P in lanes for x, z in P if -2000 < x < 1100); assert far < .16, ("centreline differs from the game's lanes", far); print(f"  centreline against {len(lanes)} Division lane stubs in sim_runtime.json: {far:.2f} m at worst")
    inst = json.loads((ROOT / "godot_sim/data/sim_v4_instances.json").read_text()); print("  key   stop x   centre x     kerb z   kerb from centreline   back edge  nearest wall  kerb step  grade    suggested rectangle (legacy props only)        legacy props on the slab")
    for w in W:
        o = f"{SITES['fx2']['pre']}_{w.key}B"; near, near_pad = 99, 99; off = []
        for _, m, v in used({o}):
            q = sub(v, w.o); u, d = dot(q, w.u), dot(q, w.n); c = abs(v[2] - centre(v[0]))
            if d > .004: assert v[1] < w.road(u, d)[1] + .06 and d <= LANE[1] + .01 and m in ("Platform", "Signage"), ("station geometry over the lane", o, m, v, d); near_pad = min(near_pad, c)
            else: near = min(near, c); assert d > -w.depth - .01, ("behind the platform", o, v, d)
        assert near > KERB - .02 > ROAD_EDGE, ("platform reaches the asphalt", o, near); assert near_pad > 2.9, ("pad crosses into the next lane", o, near_pad); wall = 99.0
        for i in range(31):
            for d in (0, w.depth * .5, w.depth):
                p = Wall.p(w, w.L * i / 30, 0, -d); off.append(abs(p[2] - centre(p[0]))) if d == 0 else None
                for bid, ring in RINGS:
                    if abs(ring[0][0] - w.x) < 90: assert not inside(p[0], p[2], ring), ("platform inside a building", o, bid); wall = min(wall, min(seg_dist(p[0], p[2], a, b) for a, b in zip(ring, ring[1:] + ring[:1])))
                for a, b, hw, name in STREETS: assert hw < 3 or min(abs(a[0] - w.x), abs(b[0] - w.x)) > 300 or seg_dist(p[0], p[2], a, b) > hw + .1, ("platform in a side street", o, name)
        assert w.a + min(0, w.g * w.L) > 0 and all(w.a + w.g * u >= n - 1e-6 for u, n in zip(w.lane[0], w.need)), o; step = [w.p(u, 0)[1] - r for u, r in zip(w.lane[0], w.lane[2])]; assert .10 < min(step) and max(step) < .42, (o, "kerb step", step)
        P = [Wall.p(w, u, 0, d) for u in (0, w.L) for d in (0, -w.depth)]; x0, x1, z0, z1 = min(p[0] for p in P), max(p[0] for p in P), min(p[2] for p in P), max(p[2] for p in P)
        hit = [f"{n}({r[0]:.1f}, {r[2]:.1f})" for n, L in inst.items() if isinstance(L, list) and n not in ("building_obbs", "walkin_colliders", "ai_facade_footprints", "trimet_stops") for r in L if x0 <= r[0] <= x1 and z0 <= r[2] <= z1]
        print(f"  {w.key}  {w.stop[0]:8.1f}  {w.x:8.1f}  {w.o[2] + w.u[2] * w.L / 2:8.2f}   {min(off):.2f} to {max(off):.2f} {'south' if w.side > 0 else 'north'}   {w.back:6.2f}  {(f'{wall:.2f}' if wall < 30 else '30+'):>10}     {min(step):.2f}-{max(step):.2f}  {w.g * 100:+.1f} %   Rect2({x0:.1f}, {z0:.1f}, {x1 - x0:.1f}, {z1 - z0:.1f})   {', '.join(hit) or '-'}")


def check_site(info):
    want = check_mesh(); (check_wood if SITE == "wood" else check_fx2)(info); return want


def glb_heights(path, wells):
    """Highest surface of a GLB under each (x, z): plain Python, only triangles near the wells are kept."""
    b = path.read_bytes(); n = struct.unpack_from("<I", b, 12)[0]; g = json.loads(b[20:20 + n]); o0 = 28 + n; cells = {}; out = [None] * len(wells)
    for i, (x, z) in enumerate(wells): cells.setdefault((int(x // 8), int(z // 8)), []).append(i)

    def read(i):
        a = g["accessors"][i]; v = g["bufferViews"][a["bufferView"]]; o = o0 + v.get("byteOffset", 0) + a.get("byteOffset", 0); code, size = {5126: ("f", 4), 5125: ("I", 4), 5123: ("H", 2), 5121: ("B", 1)}[a["componentType"]]; c = {"SCALAR": 1, "VEC3": 3}[a["type"]]; assert v.get("byteStride", c * size) == c * size; r = array(code); r.frombytes(b[o:o + a["count"] * c * size]); return r
    for nd in g["nodes"]:
        if "mesh" not in nd: continue
        T_ = nd.get("translation", (0, 0, 0))
        for p in g["meshes"][nd["mesh"]]["primitives"]:
            V, I = read(p["attributes"]["POSITION"]), read(p["indices"])
            for k in range(0, len(I), 3):
                a, c, d = ((V[3 * i] + T_[0], V[3 * i + 1] + T_[1], V[3 * i + 2] + T_[2]) for i in I[k:k + 3]); x0, x1, z0, z1 = min(a[0], c[0], d[0]), max(a[0], c[0], d[0]), min(a[2], c[2], d[2]), max(a[2], c[2], d[2])
                for cx in range(int(x0 // 8), int(x1 // 8) + 1):
                    for cz in range(int(z0 // 8), int(z1 // 8) + 1):
                        for w in cells.get((cx, cz), ()):
                            x, z = wells[w]; den = (c[2] - d[2]) * (a[0] - d[0]) + (d[0] - c[0]) * (a[2] - d[2])
                            if not (x0 <= x <= x1 and z0 <= z <= z1) or abs(den) < 1e-9: continue
                            r = ((c[2] - d[2]) * (x - d[0]) + (d[0] - c[0]) * (z - d[2])) / den; s = ((d[2] - a[2]) * (x - d[0]) + (a[0] - d[0]) * (z - d[2])) / den
                            if r >= -1e-6 and s >= -1e-6 and r + s <= 1 + 1e-6: y = r * a[1] + s * c[1] + (1 - r - s) * d[1]; out[w] = y if out[w] is None else max(out[w], y)
    return out


def measure():
    """Re-read the game's street meshes and compare them with SURF, so a rebuilt road shows up here and not as a floating platform."""
    A = ROOT / "godot_sim/assets_v4"; wells, keys = [], []
    for k, (_, x, L, side, *_r_) in STATIONS.items():
        for i in range(7):
            X = x - L / 2 + L * i / 6
            for d in (3.0, 6.0, 6.6, 7.6, 9.1): wells.append((X, centre(X) + side * d)); keys.append((k, i, d))
    road, walk = (dict(zip(keys, glb_heights(A / f, wells))) for f in ("roads_v7_seamless.glb", "pbot_sidewalks_v4.glb")); worst = 0
    for k in STATIONS:
        for i in range(7):
            got = (road[k, i, 3.0], road[k, i, 6.0], max((v for v in (walk[k, i, d] for d in (6.6, 7.6, 9.1)) if v is not None), default=None))
            for a, b in zip(got, (t[i] for t in SURF[k])): assert (a is None) == (b is None), ("street mesh changed", k, i, got); worst = max(worst, abs(a - b)) if a is not None else worst
    print(f"  SURF against the street GLBs: {len(wells)} wells, {worst * 1000:.1f} mm at worst"); assert worst < .01


# ------------------------------------------------------------------------------------------------ Blender: materials, objects, export
def load_img(tmp, name, a, data):
    """Write the PNG to disk, load it, reload it from disk, then pack: generated buffers can embed black in 5.3."""
    p = tmp / f"{name}.png"; write_png(p, a); im = bpy.data.images.load(str(p)); im.name = name; im.colorspace_settings.name = "Non-Color" if data else "sRGB"; im.reload(); im.pack(); return im


def make_materials(tmp, tex):
    mats = {}; pre = SITES[SITE]["pre"]
    for name in SITES[SITE]["mats"]:
        m = bpy.data.materials.new(f"{pre}_{name}"); m.use_nodes = True; nt = m.node_tree; bs = nt.nodes["Principled BSDF"]; L = nt.links.new; mats[name] = m
        if "Glass" in name and hasattr(m, "surface_render_method"): m.surface_render_method = "BLENDED"
        if name == "GlassClear": bs.inputs["Base Color"].default_value = (.045, .060, .066, 1); bs.inputs["Alpha"].default_value = .28; bs.inputs["Roughness"].default_value = .05; continue
        t = tex[name]

        def node(k, a, data): q = nt.nodes.new("ShaderNodeTexImage"); q.image = load_img(tmp, f"{pre}_{name}_{k}", a, data); return q
        if name == "FritGlass": q = node("albedo", t[0], False); L(q.outputs["Color"], bs.inputs["Base Color"]); L(q.outputs["Alpha"], bs.inputs["Alpha"]); bs.inputs["Roughness"].default_value = .08; continue
        vc = nt.nodes.new("ShaderNodeVertexColor"); vc.layer_name = "Color"; mx = nt.nodes.new("ShaderNodeMix"); mx.data_type = "RGBA"; mx.blend_type = "MULTIPLY"; mx.inputs[0].default_value = 1.0
        L(node("albedo", t[0], False).outputs["Color"], mx.inputs[6]); L(vc.outputs["Color"], mx.inputs[7]); L(mx.outputs[2], bs.inputs["Base Color"])
        nm = nt.nodes.new("ShaderNodeNormalMap"); L(node("normal", t[1], True).outputs["Color"], nm.inputs["Color"]); L(nm.outputs["Normal"], bs.inputs["Normal"])
        sp = nt.nodes.new("ShaderNodeSeparateColor"); L(node("orm", t[2], True).outputs["Color"], sp.inputs[0]); L(sp.outputs[1], bs.inputs["Roughness"]); L(sp.outputs[2], bs.inputs["Metallic"])
        gt = bpy.data.node_groups.get("glTF Material Output") or bpy.data.node_groups.new("glTF Material Output", "ShaderNodeTree")       # occlusion travels through the exporter's own group
        if not any(i.name == "Occlusion" for i in gt.interface.items_tree): gt.interface.new_socket("Occlusion", in_out="INPUT", socket_type="NodeSocketFloat")
        gn = nt.nodes.new("ShaderNodeGroup"); gn.node_tree = gt; L(sp.outputs[0], gn.inputs["Occlusion"])
        if len(t) > 3: L(node("emission", t[3], False).outputs["Color"], bs.inputs["Emission Color"]); bs.inputs["Emission Strength"].default_value = 1.7 if name == "Signage" else .35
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
    for m in j["materials"]: g = "Glass" in m["name"]; m.pop("alphaCutoff", None); m["alphaMode"] = "BLEND" if g else "OPAQUE"; m["doubleSided"] = g
    s = json.dumps(j, separators=(",", ":")).encode(); s += b" " * (-len(s) % 4); path.write_bytes(struct.pack("<4sII", b"glTF", 2, 20 + len(s) + len(rest)) + struct.pack("<I4s", len(s), b"JSON") + s + rest)


def verify_glb(path, want):
    """Read the exported file back: nodes, markers, triangles, bounds, materials, and every PNG decoded and checked for black."""
    tris0, lo0, hi0 = want; data = path.read_bytes(); n = struct.unpack_from("<I", data, 12)[0]; g = json.loads(data[20:20 + n]); blob_ = data[28 + n:]; tris, lo, hi = 0, [1e9] * 3, [-1e9] * 3; names = {q["name"]: q for q in g["nodes"]}; s = SITES[SITE]
    for q in {k[0] for k in BUCKETS} | {s["markers"]}: assert q in names, f"missing node {q}"
    kids = sorted(g["nodes"][i]["name"] for i in names[s["markers"]]["children"]); assert kids == sorted(m[0] for m in MARK), "marker set changed on export"
    for m in g["meshes"]:
        for p in m["primitives"]:
            a = g["accessors"][p["attributes"]["POSITION"]]; tris += g["accessors"][p["indices"]]["count"] // 3; lo, hi = [min(x, y) for x, y in zip(lo, a["min"])], [max(x, y) for x, y in zip(hi, a["max"])]
            assert "COLOR_0" in p["attributes"] or "Glass" in g["materials"][p["material"]]["name"], m["name"]
    assert tris == tris0, (tris, tris0); assert all(abs(a - b) < .01 for a, b in zip(lo + hi, lo0 + hi0)), (lo, hi, lo0, hi0); assert {m["name"] for m in g["materials"]} == {f"{s['pre']}_{k}" for k in s["mats"]}; gl = [m for m in g["materials"] if "Glass" in m["name"]]; assert len(gl) == 1 and gl[0]["alphaMode"] == "BLEND" and gl[0]["doubleSided"]
    if SITE == "wood": assert abs(gl[0]["pbrMetallicRoughness"]["baseColorFactor"][3] - .28) < .01
    else: assert "baseColorTexture" in gl[0]["pbrMetallicRoughness"], "the frit image did not travel"
    assert len(g["images"]) == {"wood": 11, "fx2": 8}[SITE], len(g["images"]); tmp = Path(tempfile.mkdtemp(prefix="division_verify_"))
    try:
        for i, im in enumerate(g["images"]):
            bv = g["bufferViews"][im["bufferView"]]; o = bv.get("byteOffset", 0); raw = blob_[o:o + bv["byteLength"]]; assert raw[:8] == b"\x89PNG\r\n\x1a\n", im.get("name"); p = tmp / f"{i}.png"; p.write_bytes(raw); q = bpy.data.images.load(str(p)); q.colorspace_settings.name = "Non-Color"; a = np.empty(len(q.pixels), np.float32); q.pixels.foreach_get(a); a = a.reshape(-1, q.channels)
            if "FritGlass" in im.get("name", ""): assert q.channels == 4 and a[:, 3].min() < .3 < .8 < a[:, 3].max(), "the frit alpha was lost"
            a = a[:, :3]; print(f"  PNG {im.get('name', i):<30} {q.size[0]}x{q.size[1]}  max {a.max() * 255:.0f}  mean {a.mean() * 255:.0f}  {len(raw) / 1e6:.2f} MB"); assert tuple(q.size) == (N, N) and a.max() > .28, f"{im.get('name')} is black or the wrong size"; bpy.data.images.remove(q)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    print(f"RESULT {path.name}: {tris} tris, {len(g['materials'])} materials, {len(g['images'])} PNGs, {len(kids)} markers, {len(data) / 1e6:.1f} MB, bounds {[round(k, 2) for k in lo]} .. {[round(k, 2) for k in hi]}")


# ------------------------------------------------------------------------------------------------ inspection sheets
# (site, camera, target, lens, daylight); heights are metres above the DEM. Sheet: the tavern corner and the SE 30th eastbound station, day and dusk
VIEWS = [("wood", (560.5, 1.9, 600.5), (541.0, 2.7, 583.0), 24, 1.0), ("wood", (553.5, 1.8, 596.5), (541.5, 2.6, 583.5), 24, .10), ("fx2", (-930.5, 2.0, 648.5), (-942.0, 1.7, 657.2), 24, 1.0), ("fx2", (-931.5, 1.8, 651.5), (-941.5, 1.8, 657.0), 22, .10)]
ANGLES = [("wood", (531.0, 1.8, 596.0), (526.0, 2.4, 584.0), 20, .10), ("wood", (572.0, 14.0, 606.0), (536.0, 1.5, 574.0), 26, 1.0), ("wood", (518.0, 2.4, 597.0), (529.0, 2.8, 611.0), 22, 1.0), ("fx2", (-949.5, 2.0, 660.5), (-941.0, 1.6, 655.5), 22, 1.0), ("fx2", (-1841.0, 2.0, 645.5), (-1852.0, 1.7, 653.8), 24, 1.0), ("fx2", (959.0, 2.0, 592.5), (946.0, 1.7, 584.2), 24, .10)]


def render_sheet(out, views, name):
    """Re-import the exported files into an empty scene and render what the game will get."""
    bpy.ops.wm.read_factory_settings(use_empty=True); out.mkdir(parents=True, exist_ok=True); sc_ = bpy.context.scene; B = lambda p: Vector((p[0], -p[2], p[1])); keys = [k for k in SITES if (OUT_DIR / SITES[k]["glb"]).exists()]
    for k in keys: bpy.ops.import_scene.gltf(filepath=str(OUT_DIR / SITES[k]["glb"]))
    grey = []
    for n, c in (("Asphalt", .085), ("Walk", .30)): m = bpy.data.materials.new(n); m.use_nodes = True; bs = m.node_tree.nodes["Principled BSDF"]; bs.inputs["Base Color"].default_value = (c, c, c * 1.03, 1); bs.inputs["Roughness"].default_value = .9; grey.append(m)
    for x0 in sorted({round(v[2][0] / 80) * 80 for v in views}):                                     # strips of Division: DEM ground, walk 20 cm up, asphalt on the DEM
        n = 40; X = [x0 - 70 + 140 * i / n for i in range(n + 1)]; D = (-45, -9.3, -6.5, -6.499, 0, 6.499, 6.5, 9.3, 45); lift = (.06, .14, .14, -.02, .02, -.02, .14, .14, .06); V = [B((x, dem(x, centre(x) + d) + h, centre(x) + d)) for x in X for d, h in zip(D, lift)]; w = len(D)
        me = bpy.data.meshes.new("Street"); me.from_pydata(V, [], [(i * w + j, i * w + j + 1, (i + 1) * w + j + 1, (i + 1) * w + j) for i in range(n) for j in range(w - 1)]); [me.materials.append(m) for m in grey]; me.polygons.foreach_set("material_index", [0 if 3 <= j <= 4 else 1 for i in range(n) for j in range(w - 1)]); sc_.collection.objects.link(bpy.data.objects.new("Street", me))
    w = bpy.data.worlds.new("Sky"); w.use_nodes = True; bg = w.node_tree.nodes["Background"]; sc_.world = w; sun = bpy.data.lights.new("Sun", "SUN"); sun.color = (1, .94, .84); sun.angle = math.radians(2); so = bpy.data.objects.new("Sun", sun); sc_.collection.objects.link(so)
    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam")); sc_.collection.objects.link(cam); sc_.camera = cam; r = sc_.render; r.engine = "CYCLES"; sc_.cycles.samples = 64; sc_.cycles.use_denoising = True; sc_.cycles.transparent_max_bounces = 16; r.resolution_x, r.resolution_y, r.resolution_percentage = 1024, 768, 100; r.image_settings.file_format = "PNG"; sc_.view_settings.view_transform = "AgX"; tiles = []
    for i, (k, a, b, lens, day) in enumerate(views):
        if k not in keys: tiles.append(np.zeros((768, 1024, 3))); continue
        at, to = [(p[0], dem(p[0], p[2]) + p[1], p[2]) for p in (a, b)]; cam.location = B(at); cam.rotation_euler = (B(to) - B(at)).to_track_quat("-Z", "Y").to_euler(); cam.data.lens = lens
        d = unit((to[0] - at[0], 0, to[2] - at[2])); so.rotation_euler = B((d[0] * .55 + d[2] * .45, -.80, d[2] * .55 - d[0] * .45)).to_track_quat("-Z", "Y").to_euler()                    # studio sun over the camera's shoulder
        sun.energy = 3.4 if day > .5 else 0.0; bg.inputs[0].default_value = (.42, .55, .78, 1) if day > .5 else (.20, .27, .55, 1); bg.inputs[1].default_value = .9 * day if day > .5 else .16; p = out / f"{name}_{i}_{k}{'' if day > .5 else '_dusk'}.png"; r.filepath = str(p); bpy.ops.render.render(write_still=True)
        im = bpy.data.images.load(str(p)); px = np.empty(len(im.pixels), np.float32); im.pixels.foreach_get(px); tiles.append(px.reshape(im.size[1], im.size[0], im.channels)[::-1, :, :3].copy()); bpy.data.images.remove(im)
    write_png(out / f"{name}.png", np.vstack([np.hstack(tiles[i:i + 2]) for i in range(0, len(tiles), 2)])); print(f"inspection sheet: {out / (name + '.png')}")


def main():
    keys = [arg("--only")] if "--only" in ARGS else list(SITES)
    if not set(keys) <= set(SITES): sys.exit(f"--only takes one of {', '.join(SITES)}")
    if "--dry-run" in ARGS:
        if "--textures" in ARGS and np is None: sys.exit("--textures needs a Python with NumPy")
        for k in keys:
            begin(k); check_site(BUILD[k]())
            if "--textures" in ARGS: check_textures(textures())
        if "--measure" in ARGS and "fx2" in keys: measure()
        print("DRY RUN OK"); return
    if bpy is None or np is None: sys.exit("run this inside Blender, or pass --dry-run")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for k in keys:
        bpy.ops.wm.read_factory_settings(use_empty=True); begin(k); want = check_site(BUILD[k]()); tmp = Path(tempfile.mkdtemp(prefix="division_tex_")); out = OUT_DIR / SITES[k]["glb"]
        try:
            to_objects(make_materials(tmp, textures())); bpy.context.view_layer.update()
            bpy.ops.export_scene.gltf(filepath=str(out), export_format="GLB", export_yup=True, export_apply=False, export_image_format="AUTO", export_tangents=True, export_vertex_color="ACTIVE", export_all_vertex_colors=False, export_animations=False, export_cameras=False, export_lights=False)
            patch_glb(out); verify_glb(out, want)
        finally: shutil.rmtree(tmp, ignore_errors=True)
    if "--render" in ARGS:
        out = Path(arg("--render")); render_sheet(out, VIEWS, "sheet")
        if "--angles" in ARGS: render_sheet(out, ANGLES, "angles")


if __name__ == "__main__":
    main()
