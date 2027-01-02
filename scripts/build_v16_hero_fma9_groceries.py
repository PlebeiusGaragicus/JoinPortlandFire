#!/usr/bin/env python3
"""
V16  THREE FMA 09 GROCERY ANCHORS  (New Seasons Hawthorne, Whole Foods Laurelhurst, Safeway Powell)
---------------------------------------------------------------------------------------------------
Blender --background --python-exit-code 1 --python scripts/build_v16_hero_fma9_groceries.py [-- --render /tmp/v16_hero_groceries_sheet]
python3 scripts/build_v16_hero_fma9_groceries.py --dry-run    geometry, bounds, budget and marker checks; plain Python, no NumPy, writes nothing
<python with numpy> ... --dry-run --textures                  also draws every 2048 px sheet and checks it
Options: --only nsm|wfm|swy   --out-dir DIR   --angles (with --render: a second sheet, angles.png, of side, rear and roof views)

  nsm   4034 SE Hawthorne Blvd   1S1E01DA-100-B1                        v16_hero_new_seasons_hawthorne.glb   NewSeasonsHawthorne_Markers
  wfm   2825 E Burnside St       1N1E36CB-4500-B2 + 1N1E36CB-4600-B1    v16_hero_whole_foods_burnside.glb    WholeFoodsBurnside_Markers
  swy   3940 SE Powell Blvd      1S1E12DA-3500-B1                       v16_hero_safeway_powell.glb          SafewayPowell_Markers

Sources (looked at, not invented)
  data/buildings.geojson            footprints, read at run time; lidar heights for Whole Foods and Safeway (New Seasons has none)
  data/station9_location.json       origin of the repo's LocalProjection, same constants as the other V16 heroes
  godot_sim/data/sim_runtime.json   the DEM every foundation, step and pavement is set on
  PortlandMaps Summer + Winter 2024 orthos    every roof: outlines, level changes, plant, skylights, canopies, awnings, stall lines
  New Seasons   data/street_level_refs/bldg_1S1E01DA-100-B1.jpg: brown brick parapet with shallow panels, blue-grey steel canopy on
                hangers with round downlights, near-black storefront with solid lower panels, stepped lime / black NEW SEASONS MARKET
                signs, lime planter, looped bike racks, black bins, pizza A-board, basket and reusables decals on the door glass

Where the brief and the evidence disagree
  * New Seasons: the photograph shows brick, dark steel and lime-on-black signs, so those make the Hawthorne front. Cedar and corrugated metal
    are kept to the west hall clerestory and the stair tower, which the photograph does not reach.
  * New Seasons: the ortho shows a customer parking deck on the roof with a ramp, a hipped standing-seam roof over the west hall and a small
    hipped tower at SE 41st. The roof is modelled that way and not as one corrugated clerestory.
  * Whole Foods: the county dates it 1910 as masonry; a Vintage Portland reader remembers a streetcar facility, not a car showroom. It stands
    across NE 28th from the theater. The ortho shows no masonry corner tower, so the tower sign is a projecting blade.
  * Safeway: directories print 3930 SE Powell, the county and OSM print 3940. The ortho puts the entrance and the red letters on the east
    side, facing the car park. A flat roof rules out a pitched tower, so the gable is a false front.
Not photographed, modelled from the orthos, the brief and brand standards: all Whole Foods and Safeway elevations, the New Seasons side and
rear walls, its storey heights, every interior, and where the New Seasons ramp comes out.

Authored in Godot world metres (x east, y up, z south), exported 1:1, mounts at Vector3.ZERO.
Markers: BOX_ walls, FLOOR_ slabs, SILL_ doors, BOLLARD_ / POLE_ cylinders, PROP_ / CORRAL_ furniture (scale = size).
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
MIN_TRIS, MAX_TRIS = 10000, 14000
LOT = 0.10                                             # pavement lift over the DEM
BURY = 1.25                                            # foundations go this far under the lowest ground at the walls
SITES = {
    "nsm": {"glb": "v16_hero_new_seasons_hawthorne.glb", "pre": "NSM", "markers": "NewSeasonsHawthorne_Markers", "ids": ("1S1E01DA-100-B1",), "brief": (93.6, 155.2, -149.2, -118.4)},
    "wfm": {"glb": "v16_hero_whole_foods_burnside.glb", "pre": "WFM", "markers": "WholeFoodsBurnside_Markers", "ids": ("1N1E36CB-4600-B1", "1N1E36CB-4500-B2"), "brief": (-1158.7, -1115.9, -1433.6, -1372.4)},
    "swy": {"glb": "v16_hero_safeway_powell.glb", "pre": "SWY", "markers": "SafewayPowell_Markers", "ids": ("1S1E12DA-3500-B1",), "brief": (-7.3, 60.8, 1489.4, 1551.7)},
}

# ------------------------------------------------------------------------------------------------ survey data
_o = json.loads((ROOT / "data/station9_location.json").read_text()); LON0, LAT0 = _o["lon"], _o["lat"]; _r = math.radians(LAT0)
KX = 111412.84 * math.cos(_r) - 93.5 * math.cos(3 * _r)                                            # metres per degree, the repo's projection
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


def load_footprints():
    want = {b for s in SITES.values() for b in s["ids"]}; out = {}
    for f in json.loads((ROOT / "data/buildings.geojson").read_text())["features"]:
        p = f["properties"]
        if p.get("BLDG_ID") in want:
            ring = [((c[0] - LON0) * KX, -(c[1] - LAT0) * KY) for c in f["geometry"]["coordinates"][0]][:-1]
            out[p["BLDG_ID"]] = {"ring": ring, "surf": p["SURF_ELEV"] * .3048, "max": (p["MAX_HEIGHT"] or 0) * .3048, "avg": (p["AVG_HEIGHT"] or 0) * .3048}
    assert set(out) == want, want - set(out); return out


FOOT = load_footprints()


# ------------------------------------------------------------------------------------------------ colours and vectors
def srgb(r, g, b):
    f = lambda c: (c / 255.0) / 12.92 if c <= 10.31 else ((c / 255.0 + 0.055) / 1.055) ** 2.4
    return (f(r), f(g), f(b), 1.0)


WHITE, OFFW, CREAM = (1.0, 1.0, 1.0, 1.0), srgb(238, 238, 234), srgb(226, 216, 192)
BLACK, CHAR, DARK, STEELG = srgb(28, 29, 32), srgb(64, 66, 72), srgb(46, 48, 54), srgb(150, 154, 160)
ALU, CHROME, GALV = srgb(196, 199, 203), srgb(232, 234, 238), srgb(176, 180, 184)
SAFETY, YLINE = srgb(246, 198, 32), srgb(244, 244, 240)
BRONZE, PLUM, LIME = srgb(48, 42, 40), srgb(78, 79, 90), srgb(176, 196, 64)                         # New Seasons storefront, canopy and planters
WGREEN, SAGE, AWNING = srgb(0, 84, 60), srgb(178, 190, 160), srgb(40, 104, 88)                      # Whole Foods
SRED, SAND, TAUPE, BRAWN = srgb(216, 30, 40), srgb(224, 208, 178), srgb(178, 160, 134), srgb(140, 58, 50)   # Safeway
GREEN, GREEN2, WOODY, SLATE = srgb(96, 158, 82), srgb(136, 182, 96), srgb(206, 164, 112), srgb(150, 158, 166)
ROSE, GOLD, VIOLET, BLUSH = srgb(206, 52, 84), srgb(244, 190, 48), srgb(140, 96, 190), srgb(240, 170, 180)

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
# Two band sheets, walls and trim: each band runs the full width and repeats along u. name: (pixel rows, metres tall, metres wide, repeats upwards)
WALLS = {"BRICK": (768, 3.84, 10.24, True), "CMU": (512, 3.6, 12.8, True), "CEDAR": (512, 3.6, 12.8, True), "STUCCO": (256, 4.0, 16.0, True)}
TRIM = {"SEAM": (64, .5, 12.8, False), "CONC": (256, 2.0, 16.0, True), "PAINT": (64, .5, 16.0, False), "METAL": (64, .5, 16.0, False), "STEEL": (64, .5, 16.0, False), "RUBBER": (32, .1, 6.4, False),
        "FLOOR": (384, 3.6, 19.2, True), "CEIL": (256, 3.2, 25.6, True), "INWALL": (64, .5, 16.0, False), "ROOF": (384, 6.0, 32.0, True), "PARK": (256, 4.0, 32.0, True), "WOOD": (128, 1.0, 16.0, True), "BARK": (32, .25, 16.0, True)}
BANDS = dict(WALLS, **TRIM)


def _rows(bands):
    y, out = 0, {}
    for k, b in bands.items():
        out[k] = (y, y + b[0]); y += b[0]
    assert y == N, y
    return out


ROWS = dict(_rows(WALLS), **_rows(TRIM))
# Signage sheet: pixel rectangles (x, y, w, h), y down. The upper 832 rows belong to each store, the rest is shared.
COMMON = {"PRODUCE": (0, 832, 1024, 384), "COOLER": (1024, 832, 1024, 384), "SHELF": (0, 1216, 1024, 256), "FLOWERS": (1024, 1216, 512, 256), "BREAD": (1536, 1216, 512, 256),
          "POST0": (0, 1472, 256, 320), "POST1": (256, 1472, 256, 320), "POST2": (512, 1472, 256, 320), "POST3": (768, 1472, 256, 320),
          "HOURS": (1024, 1472, 192, 192), "ADA": (1216, 1472, 192, 192), "GRILLE": (1408, 1472, 192, 192), "ROLLUP": (1600, 1472, 448, 320),
          "TILL": (1024, 1664, 192, 128), "MENU": (1216, 1664, 384, 128), "NUM": (0, 1792, 512, 64), "DEPT": (0, 1856, 1024, 120),
          "FAN": (1024, 1792, 184, 184), "CRATES": (1216, 1792, 640, 184), "WIRE": (1856, 1792, 192, 184)}
BRAND = {"nsm": {"NEW": (0, 0, 400, 240), "SEASONS": (400, 0, 820, 240), "MARKET": (1220, 0, 560, 176), "DECAL": (1780, 0, 268, 400), "AFRAME": (0, 240, 320, 480), "PARKING": (320, 240, 256, 560),
                 "CLEAR": (576, 240, 800, 110), "CAFE": (576, 350, 800, 130), "FASCIA": (1780, 400, 64, 64)},
         "wfm": {"WORD": (0, 0, 1500, 210), "DISC": (0, 210, 512, 512), "BLADE": (1500, 0, 224, 832), "VALANCE": (512, 210, 980, 90), "AFRAME": (1724, 0, 320, 480), "ENTRY": (512, 300, 980, 130),
                 "PARKING": (512, 430, 256, 400), "MURAL": (768, 430, 724, 400), "FASCIA": (1724, 480, 64, 64)},
         "swy": {"WORD": (0, 0, 1240, 260), "EMBLEM": (1240, 0, 400, 400), "DEPTS": (0, 260, 1240, 420), "AFRAME": (1640, 0, 320, 480), "CARTS": (1240, 400, 400, 150), "ENTER": (1240, 550, 400, 120),
                 "MURAL": (1640, 544, 408, 288), "FASCIA": (1640, 480, 64, 64)}}
SWATCH = {n: i for i, n in enumerate(["white", "led", "warm", "red", "lime", "dkgreen", "cream", "yellow", "green", "ice", "amber", "black", "sred", "navy", "dusk", "offwhite"])}
RUDDY = {"wfm": (1.0, .78, .74), "swy": (1.0, .74, .68)}            # the brick sheet is New Seasons brown; the other two are tinted redder
MATS = ("Walls", "TrimInterior", "Signage", "GlassClear")

# ------------------------------------------------------------------------------------------------ mesh buckets
SITE, OBJ, REG, BUCKETS, MARK, SHELL, DROPPED, RNG = None, "", {}, {}, [], [], 0, random.Random(9)


def begin(key):
    global SITE, REG, DROPPED, RNG
    SITE = key; REG = dict(COMMON, **BRAND[key]); BUCKETS.clear(); MARK.clear(); SHELL.clear(); DROPPED = 0; RNG = random.Random(sum(map(ord, key)) * 31)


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


def inside(pts, inset=.16):
    """Trim a flat polygon to the convex SHELL ring, so square-cut floors and roofs stop inside walls that run slightly off the axes."""
    m = [sum(p[k] for p in SHELL) / len(SHELL) for k in (0, 1)]
    for a, b in zip(SHELL, SHELL[1:] + SHELL[:1]):
        L = math.hypot(b[0] - a[0], b[1] - a[1]); n = ((a[1] - b[1]) / L, (b[0] - a[0]) / L); d = lambda x, z: (x - a[0]) * n[0] + (z - a[1]) * n[1]; s = 1 if d(*m) > 0 else -1
        pts = [p[:3] for p in _split([tuple(p) + (s * d(p[0], p[2]),) for p in pts], inset, 1e6)]
    return pts


def T(name, pts, col=WHITE, out=None, axis=None, tr=None):
    """Flat convex polygon in a trim band. out: a vector the visible side must face, otherwise counter-clockwise is trusted."""
    px, hm, wm, rep = BANDS[name]; y0, y1 = ROWS[name]; sheet_ = "Walls" if name in WALLS else "TrimInterior"; pts = [tuple(p) for p in pts]
    if SHELL and name in ("FLOOR", "CEIL", "ROOF", "PARK") and OBJ.endswith(("_Roof", "_Interior")): pts = inside(pts)
    n = normal(pts)
    if len(pts) < 3 or norm(n) < 2e-6: return
    flat = isinstance(col[0], (int, float))
    if out is not None and dot(n, out) < 0:
        pts.reverse(); n = sc(n, -1)
        if not flat: col = list(col)[::-1]
    n = unit(n)
    if name == "BRICK" and SITE in RUDDY: r_ = RUDDY[SITE]; col = [(c[0] * r_[0], c[1] * r_[1], c[2] * r_[2], c[3]) for c in ([col] if flat else col)]; col = col[0] if flat else col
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


# ------------------------------------------------------------------------------------------------ walls and openings
T_W = .24                                              # wall thickness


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


def backed(w, ops, sw="*cream", depth=.5):
    """Lit panel behind openings that have no room modelled behind them."""
    part("Interior")
    for a, b, c, d, kind, n in ops:
        if kind in ("steel", "roll", "door", "open"): continue
        w.q(sw if sw[0] == "*" else "*dusk", a - .45, b + .45, c - .3, d + .3, -depth - .04)
        if sw[0] != "*": S(sw, w.r(a - .05, b + .05, c, d, -depth))


def lowest(*rings):
    """Lowest ground along the surveyed walls, sampled every metre or so."""
    return min(dem(a[0] + (b[0] - a[0]) * k / 64, a[1] + (b[1] - a[1]) * k / 64) for r in rings for a, b in zip(r, r[1:] + r[:1]) for k in range(64))


def ground(w, u, d=0.0):
    p = w.p(u, 0, d); return dem(p[0], p[2])


def window(w, a, b, c, d, n, col, transom=None):
    """Fixed storefront glazing: n lights, optional transom bar at height transom."""
    f = .06
    for v in (c, d - f): w.b("METAL", a, b, v, v + f, -.17, -.06, col, ends=False, bottom=True, back=True)
    if transom: w.b("METAL", a + f, b - f, transom, transom + f, -.17, -.06, col, ends=False, bottom=True, back=True)
    for k in range(n + 1): u = a + (b - a - f) * k / n; w.b("METAL", u, u + f, c + f, d - f, -.17, -.06, col, top=False, back=True)
    glass(w.r(a + f, b - f, c + f, d - f, -.12), w.n)


def doors(w, a, b, c, d, n, col):
    """Automatic sliding doors under a header and transom light."""
    f = .07; t = min(d - .42, c + 2.45); W = (b - a - 2 * f) / n
    for v0, v1 in ((d - f, d), (t - .14, t)): w.b("METAL", a, b, v0, v1, -.19, -.04, col, ends=False, bottom=True, back=True)
    for u in (a, b - f): w.b("METAL", u, u + f, c, d, -.19, -.04, col, top=False, back=True)
    glass(w.r(a + f, b - f, t, d - f, -.12), w.n); w.b("PAINT", (a + b) / 2 - .14, (a + b) / 2 + .14, t - .11, t - .03, -.04, .01, BLACK, bottom=True)                 # motion sensor
    for k in range(n):
        x = a + f + k * W; y = x + W; e = -.02 if k % 2 else .0
        w.b("METAL", x, y, c + .02, c + .26, -.14 + e, -.08 + e, col, back=True); w.b("METAL", x, y, t - .22, t - .14, -.14 + e, -.08 + e, col, ends=False, bottom=True, back=True)
        for u in (x, y - .06): w.b("METAL", u, u + .06, c + .26, t - .22, -.14 + e, -.08 + e, col, top=False, back=True)
        glass(w.r(x + .06, y - .06, c + .26, t - .22, -.11 + e), w.n); w.b("METAL", x + .06, y - .06, c + 1.02, c + 1.07, -.08 + e, -.05 + e, CHROME, bottom=True)
    part("Signs"); S("HOURS", w.r(a + f + .12, a + f + .40, c + 1.45, c + 1.73, -.075)); part("Building")


def sash(w, a, b, c, d, nx, ny, col):
    """Steel industrial sash: slim muntins over one sheet of glass."""
    f = .05; m = .036
    for v in (c, d - f): w.q("METAL", a, b, v, v + f, -.07, col)
    for u in (a, b - f): w.q("METAL", u, u + f, c + f, d - f, -.07, col)
    for k in range(1, nx): u = a + (b - a) * k / nx; w.q("METAL", u - m / 2, u + m / 2, c + f, d - f, -.085, col)
    for k in range(1, ny): v = c + (d - c) * k / ny; w.q("METAL", a + f, b - f, v - m / 2, v + m / 2, -.09, col)
    glass(w.r(a + f, b - f, c + f, d - f, -.12), w.n)


def arch_head(w, a, b, d, rise, band, col, K=5):
    """Segmental arch inside a square opening: wall infill above the curve, soffit, and a projecting brick ring."""
    c = [(a + (b - a) * k / K, d - rise + rise * (1 - (2 * k / K - 1) ** 2)) for k in range(K + 1)]
    for (u0, v0), (u1, v1) in zip(c, c[1:]):
        skin(band, [w.p(u0, v0), w.p(u1, v1), w.p(u1, d), w.p(u0, d)], col, w.n); skin("PAINT", [w.p(u0, v0, 0), w.p(u1, v1, 0), w.p(u1, v1, -T_W), w.p(u0, v0, -T_W)], tint(col, .8), (0, -1, 0))
        skin("BRICK", [w.p(u0, v0, .05), w.p(u1, v1, .05), w.p(u1, v1 + .34, .05), w.p(u0, v0 + .34, .05)], tint(col, .78), w.n)
        skin("BRICK", [w.p(u0, v0, .05), w.p(u1, v1, .05), w.p(u1, v1, 0), w.p(u0, v0, 0)], tint(col, .7), (0, -1, 0))


def facade(w, v0, v1, ops, band, col, F, C, inner=True, frame=BRONZE, u0=0.0, u1=None, trim=OFFW, collide=True):
    """Outer skin, reveals, frames, glass, inner lining and colliders of one stretch of wall.
    ops: (u0, u1, v0, v1, kind, n); kind: store (solid lower panel), win, door, arch, steel, roll, open."""
    u1 = w.L if u1 is None else u1; part("Building"); panels(w, u0, u1, v0, v1, ops, lambda a, b, c, d: w.q(band, a, b, c, d, 0, col))
    for a, b, c, d, kind, n in ops:
        cc = tint(col, .9) if band not in ("BRICK", "CMU") else tint(trim, .8); rise = .15 * (b - a) if kind == "arch" else 0
        if kind in ("store", "door"): cc = tint(frame, 1.2)       # metal-lined openings
        for u, o in ((a, w.u), (b, sc(w.u, -1))): skin("PAINT", [w.p(u, c, 0), w.p(u, c, -T_W), w.p(u, d - rise, -T_W), w.p(u, d - rise, 0)], cc, o)
        if kind != "arch": skin("PAINT", [w.p(a, d, 0), w.p(b, d, 0), w.p(b, d, -T_W), w.p(a, d, -T_W)], cc, (0, -1, 0))
        if kind == "store":
            h = c + .78; w.b("PAINT", a, b, c, h, -.17, -.05, frame, ends=False, back=True)
            for k in range(n): x = a + (b - a) * k / n; w.b("PAINT", x + .09, x + (b - a) / n - .09, c + .10, h - .08, -.05, -.03, tint(frame, 1.5), bottom=True)
            window(w, a, b, h, d, n, frame, h + (d - h) * .66 if d - h > 2.2 else None)
        elif kind == "win": w.b("CONC", a - .06, b + .06, c - .10, c, -T_W, .06, trim, bottom=True); window(w, a, b, c, d, n, frame)
        elif kind == "door": skin("METAL", [w.p(a, c + .004, .03), w.p(b, c + .004, .03), w.p(b, c + .004, -T_W), w.p(a, c + .004, -T_W)], GALV, UP); doors(w, a, b, c, d, n, frame)
        elif kind == "arch": w.b("CONC", a - .08, b + .08, c - .12, c, -T_W, .08, trim, bottom=True); sash(w, a, b, c, d, n, max(2, round((d - c) / .8)), frame); arch_head(w, a, b, d, rise, band, col)
        elif kind == "roll":
            S("ROLLUP", w.r(a, b, c, d, -.16)); w.b("METAL", a, b, d - .32, d, -.16, -.02, STEELG, ends=False, bottom=True)
            for u in (a, b - .09): w.b("METAL", u, u + .09, c, d - .32, -.16, -.05, SAFETY, top=False)
        elif kind == "steel":
            w.q("PAINT", a, b, c, d, -.14, STEELG); w.b("METAL", a + .08, a + .12, c + .95, c + 1.10, -.14, -.07, CHROME); w.b("METAL", a, b, c, c + .22, -.14, -.125, GALV, ends=False)
            for k in (.25, 1.1, 1.9): w.b("METAL", b - .04, b - .01, c + k, c + k + .1, -.14, -.12, STEELG)
    part("Interior")
    if inner: panels(w, u0 + T_W, u1 - T_W, F, C, [o for o in ops if o[4] not in ("steel", "roll")], lambda a, b, c, d: skin("INWALL", w.r(a, b, c, d, -T_W), WHITE, sc(w.n, -1)))
    if not collide: return
    gaps = sorted((o[0], o[1], o[3], o[4]) for o in ops if o[4] in ("door", "open")); u = u0
    for a, b, d, k in gaps + [(u1, u1, v1, "")]:
        if a - u > .05: solid(w, u, a, v0, v1, -T_W, 0)
        if b > a:
            solid(w, a, b, d, v1, -T_W, 0)
            if k == "door": mark("SILL", w.p((a + b) / 2, F, .02), (w.u, UP, w.n), (b - a, 1, 1)); stoop(w, a, b, F)
        u = b


def stoop(w, a, b, F, D=1.35):
    """Concrete ramp from a door down to the pavement; the runtime puts a matching collider on every SILL_ marker."""
    part("Building"); g = [ground(w, u, D) + .03 for u in (a, b)]; P = [(a - .25, F - .004, 0), (b + .25, F - .004, 0), (b + .25, min(g[1], F - .004), D), (a - .25, min(g[0], F - .004), D)]; Q = [w.p(*p) for p in P]; T("CONC", Q, OFFW, UP)
    lo = min(g) - .35
    for i, j, o in ((0, 3, sc(w.u, -1)), (1, 2, w.u), (3, 2, w.n)): T("CONC", [(Q[i][0], lo, Q[i][2]), (Q[j][0], lo, Q[j][2]), Q[j], Q[i]], tint(OFFW, .9), o)


def coping(w, u0, u1, top, deck, col=GALV, t=.30, face="STUCCO", fcol=OFFW, ends=True):
    """Metal parapet cap with a drip on both sides, and the inner face down to the roof."""
    part("Building"); w.b("METAL", u0, u1, top, top + .09, -t - .05, .06, col, ends=ends, bottom=True, back=True); skin(face, w.r(u0, u1, deck, top, -t), tint(fcol, .86), sc(w.n, -1))


def corbel(w, u0, u1, v, col, steps=3, h=.10, d=.045, ends=True):
    """Stepped brick courses growing outward under a parapet."""
    for k in range(steps): w.b("BRICK", u0, u1, v + k * h, v + (k + 1) * h, 0, d * (k + 1), tint(col, .92 if k % 2 else 1.04), ends=ends, top=k == steps - 1, bottom=True)


def pier(w, u, v0, v1, wd=.62, d=.16, band="BRICK", col=WHITE, base=None, cap=None):
    """Pilaster with an optional concrete plinth (base = its top) and cap block."""
    w.b(band, u - wd / 2, u + wd / 2, v0, v1, 0, d, col)
    if base: w.b("CONC", u - wd / 2 - .05, u + wd / 2 + .05, v0, base, 0, d + .05, OFFW)
    if cap: w.b("CONC", u - wd / 2 - .06, u + wd / 2 + .06, v1, v1 + .16, 0, d + .06, cap, bottom=True)


def flat(name, x0, x1, z0, z1, y, col=WHITE, up=True):
    T(name, [(x0, y, z1), (x1, y, z1), (x1, y, z0), (x0, y, z0)], col, UP if up else (0, -1, 0))


def deck(x0, x1, z0, z1, y, kind="ROOF", col=WHITE):
    """Flat roof with its walkable collider."""
    part("Roof"); flat(kind, x0, x1, z0, z1, y, col); mark("FLOOR", ((x0 + x1) / 2, y - .125, (z0 + z1) / 2), AXES, (x1 - x0, .25, z1 - z0))


def hip(x0, x1, z0, z1, y, rise, over=.55, col=SLATE):
    """Standing-seam hipped roof, ridge along z, with timber soffit, gutters and ridge caps."""
    part("Roof"); X0, X1, Z0, Z1 = x0 - over, x1 + over, z0 - over, z1 + over; xm, h = (X0 + X1) / 2, min((X1 - X0) / 2, (Z1 - Z0) / 2); a, b = (xm, y + rise, Z0 + h), (xm, y + rise, Z1 - h); X, Z = (1.0, 0, 0), (0, 0, 1.0)
    T("SEAM", [(X0, y, Z0), (X0, y, Z1), b, a], col, (-1, .5, 0), Z); T("SEAM", [(X1, y, Z1), (X1, y, Z0), a, b], col, (1, .5, 0), sc(Z, -1)); T("SEAM", [(X1, y, Z0), (X0, y, Z0), a], col, (0, .5, -1), sc(X, -1)); T("SEAM", [(X0, y, Z1), (X1, y, Z1), b], col, (0, .5, 1), X)
    flat("WOOD", X0, X1, Z0, Z1, y - .16, WOODY, False); c = tint(col, .7)
    for p, q in (((X0, Z0), (X1, Z0)), ((X1, Z0), (X1, Z1)), ((X1, Z1), (X0, Z1)), ((X0, Z1), (X0, Z0))): beam("METAL", (p[0], y - .06, p[1]), (q[0], y - .06, q[1]), .12, .20, c, True)
    for p in ((X0, y, Z0), (X1, y, Z0)): beam("METAL", p, a, .16, .07, tint(col, 1.1))
    for p in ((X0, y, Z1), (X1, y, Z1)): beam("METAL", p, b, .16, .07, tint(col, 1.1))
    if b[2] - a[2] > .5: beam("METAL", a, b, .20, .08, tint(col, 1.1))


def canopy(w, u0, u1, v0, v1, d, col, hangers=0, lights=0, joists=0, wall_v=None):
    """Steel channel canopy: fascia on three sides, metal deck, timber or steel joists, hanger rods and round downlights."""
    part("Canopy"); w.b("METAL", u0, u1, v0, v1, d - .10, d, col, bottom=True, back=True); w.b("METAL", u0, u1, v0 + .10, v0 + .14, d, d + .05, tint(col, .8), bottom=True)
    for u in (u0, u1 - .10): w.b("METAL", u, u + .10, v0, v1, 0, d - .10, col, bottom=True)
    skin("SEAM", [w.p(u0, v1 - .05, d), w.p(u1, v1 - .05, d), w.p(u1, v1 - .02, 0), w.p(u0, v1 - .02, 0)], GALV, UP, w.u); skin("SEAM", [w.p(u0, v1 - .08, d), w.p(u1, v1 - .08, d), w.p(u1, v1 - .08, 0), w.p(u0, v1 - .08, 0)], tint(WOODY, .8), (0, -1, 0), w.u)
    for k in range(joists): u = u0 + .1 + (u1 - u0 - .2) * (k + .5) / joists; beam("WOOD", w.p(u, v1 - .17, 0), w.p(u, v1 - .17, d - .1), .09, .17, WOODY)
    for k in range(hangers):
        u = u0 + (u1 - u0) * (k + .5) / hangers; a, b = w.p(u, v1, d - .05), w.p(u, wall_v or v1 + 1.1, .03); tube("METAL", [a, b], .018, 5, col); w.b("METAL", u - .10, u + .10, (wall_v or v1 + 1.1) - .12, (wall_v or v1 + 1.1) + .12, 0, .03, col); w.b("METAL", u - .09, u + .09, v0 + .05, v1 + .05, d, d + .02, col)
    for k in range(lights): u = u0 + (u1 - u0) * (k + .5) / lights; c = w.p(u, v1 - .26, d * .55); cyl("METAL", add(c, (0, .18, 0)), c, .17, .19, 8, OFFW, False); E("warm", [add(c, (.17 * math.cos(6.2832 * j / 8), .01, .17 * math.sin(6.2832 * j / 8))) for j in range(8)], (0, -1, 0))


def trellis(w, u0, u1, v, d, col, step=1.1, d0=0.0):
    """Open steel lattice on outriggers, the ladder pattern seen along the roof edge on the orthos."""
    part("Canopy")
    for k in (.35, 1.0): beam("METAL", w.p(u0, v, d0 + (d - d0) * k), w.p(u1, v, d0 + (d - d0) * k), .08, .14, col, True)
    n = max(2, round((u1 - u0) / step))
    for k in range(n + 1): u = u0 + .04 + (u1 - u0 - .08) * k / n; beam("METAL", w.p(u, v + .10, d0), w.p(u, v + .10, d + .25), .05, .07, col)


def awning(w, u0, u1, vt, vb, d, col, mitre=(0, 0), text=(), valance=.26, step=.62, ribs=True):
    """Sloped canvas awning with a scalloped valance. mitre 1 carries it round an outside corner. text: (region, centre u, height)."""
    part("Canopy"); L, R_ = u0 - d * mitre[0], u1 + d * mitre[1]; f = (w.p(L, vb, d), w.p(R_, vb, d), w.p(u1, vt, .03), w.p(u0, vt, .03)); up = comb((0, 1, 0), (1, w.n)); skin("PAINT", f, col, up, w.u); skin("PAINT", [add(p, sc(up, -.02)) for p in f], tint(col, .6), sc(up, -1), w.u)
    n = max(2, round((R_ - L) / step)); W = (R_ - L) / n
    for k in range(n): a = L + k * W; P = [(a, vb), (a, vb - valance * .7), (a + W * .25, vb - valance * .95), (a + W * .5, vb - valance), (a + W * .75, vb - valance * .95), (a + W, vb - valance * .7), (a + W, vb)]; skin("PAINT", [w.p(x, v, d) for x, v in P], tint(col, 1.0 if k % 2 else .86), w.n); skin("PAINT", [w.p(x, v, d - .015) for x, v in (P[0], P[1], P[3], P[5], P[6])], tint(col, .6), sc(w.n, -1))
    for m, u, e in ((mitre[0], u0, L), (mitre[1], u1, R_)):
        if not m: skin("PAINT", [w.p(u, vt, .03), w.p(u, vb, d), w.p(u, vb, .03)], tint(col, .8), sc(w.u, -1 if u == u0 else 1))
    if ribs:
        for k in range(1, max(2, round((u1 - u0) / 2.6))): u = u0 + (u1 - u0) * k / max(2, round((u1 - u0) / 2.6)); beam("METAL", w.p(u, vb - .02, .04), w.p(u, vb - .02, d - .04), .035, .035, STEELG)
    part("Signs")
    for reg, u, h in text: x, y, a, b = REG[reg]; W = h * a / b; S(reg, w.r(u - W / 2, u + W / 2, vb - .02 - h, vb - .02, d + .006))


def board(w, reg, u, v0, h, d0, d1, rim, lit=True):
    """Sign box centred at u: a painted or glowing rim with the lettered face 4 mm proud. Returns its width."""
    x, y, a, b = REG[reg]; W = h * a / b; part("Signs"); w.b(rim, u - W / 2 - .05, u + W / 2 + .05, v0 - .05, v0 + h + .05, d0, d1, BLACK, bottom=True); S(reg, w.r(u - W / 2, u + W / 2, v0, v0 + h, d1 + .005)); return W


def poster(w, reg, u, v, h, d=-.105):
    x, y, a, b = REG[reg]; W = h * a / b; part("Signs"); S(reg, w.r(u - W / 2, u + W / 2, v, v + h, d))


def gooseneck(w, u, v, reach=.55):
    """Barn-shade sign lamp on a bent arm."""
    part("Props"); tube("METAL", [w.p(u, v, 0), w.p(u, v + .22, reach * .25), w.p(u, v + .26, reach * .7), w.p(u, v + .10, reach)], .016, 5, BLACK); a = w.p(u, v + .10, reach); b = w.p(u, v - .12, reach + .03); cyl("METAL", a, b, .05, .19, 9, BLACK, False); E("warm", [add(b, (.17 * math.cos(6.2832 * k / 9), .01, .17 * math.sin(6.2832 * k / 9))) for k in range(9)], (0, -1, 0))


def downspout(w, u, v0, v1, col):
    part("Building"); tube("METAL", [w.p(u, v1, .07), w.p(u, v0, .07)], .05, 6, col); w.b("METAL", u - .14, u + .14, v1 - .05, v1 + .22, 0, .18, col, bottom=True)


def hvac(x, z, y, sx=1.5, sz=1.1, h=.62):
    """Packaged rooftop unit on a kerb: louvred long sides and a raised fan."""
    box("METAL", (x, y + .06, z), (sx + .1, .12, sz + .1), GALV, skip="bt"); box("METAL", (x, y + .12 + h / 2, z), (sx, h, sz), OFFW); t = y + .12 + h; r = min(.36, sz * .4)
    for s in (-1, 1): S("GRILLE", [(x - s * sx * .42, y + .2, z + s * (sz / 2 + .004)), (x + s * sx * .42, y + .2, z + s * (sz / 2 + .004)), (x + s * sx * .42, y + .05 + h, z + s * (sz / 2 + .004)), (x - s * sx * .42, y + .05 + h, z + s * (sz / 2 + .004))])
    cyl("METAL", (x - sx * .2, t, z), (x - sx * .2, t + .07, z), r, r, 8, CHAR, False); S("FAN", [(x - sx * .2 + a * r * .92, t + .05, z - b * r * .92) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))])


def roof_vents(pts, y):
    part("Roof")
    for i, (x, z) in enumerate(pts): h = .45 + .1 * (i % 3); tube("METAL", [(x, y - .05, z), (x, y + h, z), (x, y + h, z), (x, y + h + .10, z)], [.06, .06, .13, .04], 4, GALV)


# ------------------------------------------------------------------------------------------------ store interior
def room(x0, x1, z0, z1, F, C, lights):
    part("Interior"); T("FLOOR", [(x0, F, z1), (x1, F, z1), (x1, F, z0), (x0, F, z0)], WHITE, UP); T("CEIL", [(x0, C, z0), (x1, C, z0), (x1, C, z1), (x0, C, z1)], WHITE, (0, -1, 0))
    for x, z in lights: box("METAL", (x, C - .03, z), (.66, .06, 1.26), OFFW, skip="tb"); E("white", [(x + a * .33, C - .055, z + b * .63) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))], (0, -1, 0))
    mark("FLOOR", ((x0 + x1) / 2, F - .15, (z0 + z1) / 2), AXES, (x1 - x0 + .36, .30, z1 - z0 + .36))


def coolers(w, u0, n, F, dw=.8):
    """Glass-door coolers: a lit header over framed doors with stocked shelves behind."""
    part("Interior"); u1 = u0 + n * dw; D = .72; w.b("PAINT", u0 - .05, u1 + .05, F + 2.06, F + 2.40, 0, D + .03, DARK); w.q("*ice", u0, u1, F + 2.14, F + 2.32, D + .034); w.b("METAL", u0 - .05, u1 + .05, F, F + .14, 0, D, CHAR)
    for s, u in ((-1, u0 - .05), (1, u1 + .05)): skin("PAINT", [w.p(u, F + .14, 0), w.p(u, F + .14, D), w.p(u, F + 2.06, D), w.p(u, F + 2.06, 0)], DARK, sc(w.u, s))
    for v in (F + .14, F + 1.99): w.b("METAL", u0, u1, v, v + .07, D - .05, D + .02, ALU, ends=False, bottom=v > F + 1)
    for k in range(n + 1): u = u0 + k * dw; w.b("METAL", u - .03, u + .03, F + .21, F + 1.99, D - .05, D + .02, ALU, top=False)
    for k in range(n): u = u0 + k * dw; a = (k % 6) / 6; S("COOLER", w.r(u + .03, u + dw - .03, F + .2, F + 2.0, D - .22), sub=(a, 0, a + .1665, 1)); glass(w.r(u + .03, u + dw - .03, F + .21, F + 1.99, D), w.n); w.q("METAL", u + .08, u + .11, F + .85, F + 1.35, D + .05, BLACK)
    mark("BOX", w.p((u0 + u1) / 2, F + 1.2, D / 2), (w.u, UP, w.n), (u1 - u0 + .1, 2.4, D))


def gondola(x, z, L, axis, F, H=1.55):
    """Two-sided dry-goods aisle: stepped shelves of stock over price rails, with stocked end caps."""
    part("Interior"); A = (1, 0) if axis == "x" else (0, 1); n0 = (A[1], A[0]); R = AXES if axis == "x" else ((0, 0, 1.0), UP, (-1.0, 0, 0)); box("METAL", (x, F + .07, z), (L, .14, .86), CHAR, R); box("PAINT", (x, F + H / 2 + .1, z), (L, H - .06, .06), OFFW, R); st = (H - .22) / 4
    for s in (-1, 1):
        w = face_wall((x, z), (n0[0] * s, n0[1] * s), L)
        for k in range(4):
            v, d = F + .17 + st * k, .41 - .035 * k; w.q("*white" if k % 2 else "*cream", 0, L, v - .03, v + .012, d + .01); a = RNG.random() * .4; b = .25 * ((k + s) % 4)
            S("SHELF", w.r(0, L, v + .015, v + st - .06, d), sub=(a, b, min(1, a + L / 7), b + .25)); skin("PAINT", [w.p(0, v + st - .06, d), w.p(L, v + st - .06, d), w.p(L, v + st - .06, .03), w.p(0, v + st - .06, .03)], CHAR, UP)
        e = face_wall((x + A[0] * s * L / 2, z + A[1] * s * L / 2), (A[0] * s, A[1] * s), .80); e.b("METAL", 0, .80, F + .14, F + H, 0, .05, OFFW)
        for k in range(3): S("SHELF", e.r(.04, .76, F + .2 + k * .44, F + .58 + k * .44, .055), sub=(.2 * k, .25 * k, .2 * k + .18, .25 * k + .25))
    mark("PROP", (x, F + H / 2, z), R, (L + .1, H, .86))


# ------------------------------------------------------------------------------------------------ roof plant
def rack(x0, x1, z0, z1, y, nx, nz, h=1.15):
    """Refrigeration condenser: coil box on legs under a grid of fans."""
    part("Roof"); cx, cz, sx, sz = (x0 + x1) / 2, (z0 + z1) / 2, x1 - x0, z1 - z0; box("METAL", (cx, y + .45 + h / 2, cz), (sx, h, sz), GALV, skip="")
    for a in (x0 + .12, x1 - .12):
        for b in (z0 + .12, z1 - .12): box("METAL", (a, y + .225, b), (.12, .45, .12), STEELG, skip="bt")
    for i in range(nx):
        for j in range(nz): a, b, r = x0 + sx * (i + .5) / nx, z0 + sz * (j + .5) / nz, .44 * min(sx / nx, sz / nz); cyl("METAL", (a, y + .45 + h, b), (a, y + .58 + h, b), r, r, 9, STEELG, False); S("FAN", [(a + p * r * .9, y + .56 + h, b - q * r * .9) for p, q in ((-1, -1), (1, -1), (1, 1), (-1, 1))])
    mark("PROP", (cx, y + .8, cz), AXES, (sx, 1.6, sz))


def skylight(x, z, y, sx, sz, pyramid=False):
    part("Roof"); box("METAL", (x, y + .14, z), (sx, .28, sz), OFFW, skip="bt"); P = [(x + a * sx / 2, y + .28, z + b * sz / 2) for a, b in ((-1, 1), (1, 1), (1, -1), (-1, -1))]
    if pyramid: [E("ice", [P[i], P[(i + 1) % 4], (x, y + .28 + .3 * sx, z)], (P[i][0] + P[(i + 1) % 4][0] - 2 * x, sx, P[i][2] + P[(i + 1) % 4][2] - 2 * z)) for i in range(4)]
    else: E("ice", P, UP)


def duct(pts, y, s=.5):
    """Square galvanised duct on sleepers."""
    part("Roof")
    for p, q in zip(pts, pts[1:]): beam("METAL", (p[0], y + .25 + s / 2, p[1]), (q[0], y + .25 + s / 2, q[1]), s, s, GALV, True); box("WOOD", ((p[0] + q[0]) / 2, y + .125, (p[1] + q[1]) / 2), (s + .2, .25, s + .2), WOODY, skip="b")


# ------------------------------------------------------------------------------------------------ shop floor
CROPS = 8                                              # sections along the PRODUCE sheet


def crop(k): k %= CROPS; return (k / CROPS + .002, 0, (k + 1) / CROPS - .002, 1)


def produce_table(x, z, y, L=2.4, axis="x", k0=0, out=False):
    """Timber produce island: crate-faced base, two sloped beds of fruit and vegetables, price cards on stakes."""
    part("Props" if out else "Interior"); R = AXES if axis == "x" else ((0, 0, 1.0), UP, (-1.0, 0, 0)); P = lambda a, h, b: comb((x, y + h, z), (a, R[0]), (b, R[2])); D = .62; n = max(2, round(L / .8))
    box("WOOD", P(0, .30, 0), (L, .60, 2 * D), WOODY, R); box("WOOD", P(0, .66, 0), (L + .08, .12, 2 * D + .08), tint(WOODY, .75), R, "")
    for s in (1, -1):
        n_ = sc(R[2], s); S("CRATES", [P(-s * L / 2, .05, s * (D + .005)), P(s * L / 2, .05, s * (D + .005)), P(s * L / 2, .58, s * (D + .005)), P(-s * L / 2, .58, s * (D + .005))], sub=(0, 0, min(1, L / 2.6), 1))
        for k in range(n):
            a, b = -L / 2 + L * k / n + .02, -L / 2 + L * (k + 1) / n - .02; q = [P(s * u, h, s * d) for u, h, d in ((a, .80, D), (b, .80, D), (b, 1.14, .03), (a, 1.14, .03))]; S("PRODUCE", q, sub=crop(k0 + k + (3 if s < 0 else 0)))
            skin("WOOD", [P(s * a, .72, s * D), P(s * b, .72, s * D), P(s * b, .84, s * D), P(s * a, .84, s * D)], tint(WOODY, 1.1), n_)
            m = (a + b) / 2; S("POST%d" % ((k + k0) % 4), [P(s * (m - .10), 1.20, s * .05), P(s * (m + .10), 1.20, s * .05), P(s * (m + .10), 1.45, s * .05), P(s * (m - .10), 1.45, s * .05)])
        skin("WOOD", [P(s * L / 2, .72, -D), P(s * L / 2, .72, D), P(s * L / 2, .80, D), P(s * L / 2, 1.14, 0), P(s * L / 2, .80, -D)], WOODY, sc(R[0], s))
    mark("PROP", P(0, .6, 0), R, (L, 1.2, 2 * D))


def checkout(x, z, y, num, trim, t=0.0):
    """Checkout lane along local z: belt, screen, sweet rack, bagging end and a lit lane number on a pole."""
    part("Interior"); R = yaw(t); P = lambda a, h, b: comb((x, y + h, z), (a, R[0]), (b, R[2])); box("PAINT", P(0, .44, 0), (.78, .88, 2.6), trim, R); box("RUBBER", P(0, .90, -.45), (.56, .04, 1.5), BLACK, R); box("STEEL", P(0, .90, .80), (.70, .05, .9), GALV, R)
    box("PAINT", P(.28, 1.26, .35), (.05, .32, .40), BLACK, R, ""); S("TILL", [P(.25, 1.12, .17), P(.25, 1.12, .53), P(.25, 1.40, .53), P(.25, 1.40, .17)]); beam("METAL", P(.28, .88, .35), P(.28, 1.12, .35), .05, .05, DARK)
    beam("METAL", P(-.30, .88, 1.1), P(-.30, 2.25, 1.1), .05, .05, ALU); box({"nsm": "*lime", "wfm": "*green", "swy": "*sred"}[SITE], P(-.30, 2.40, 1.1), (.34, .34, .16), WHITE, R, "")
    for s in (1, -1): S("NUM", [P(-.30 - .13 * s, 2.27, 1.1 + .085 * s), P(-.30 + .13 * s, 2.27, 1.1 + .085 * s), P(-.30 + .13 * s, 2.53, 1.1 + .085 * s), P(-.30 - .13 * s, 2.53, 1.1 + .085 * s)], sub=((num % 8) / 8, 0, (num % 8 + 1) / 8, 1))
    for h in (.10, .36, .62): S("SHELF", [P(-.394, h, -.9), P(-.394, h, 1.0), P(-.394, h + .22, 1.0), P(-.394, h + .22, -.9)], sub=(.1 * num % .5, .5, .1 * num % .5 + .4, .75))
    mark("PROP", P(0, .5, 0), R, (.8, 1.0, 2.6))


def dept_signs(w, items, v, d):
    """Hanging department boards: (section 0-5, u)."""
    part("Signs")
    for k, u in items:
        a = (k / 6 + .002, 0, (k + 1) / 6 - .002, 1); w.b("PAINT", u - .84, u + .84, v - .04, v + .64, d - .06, d, BLACK, bottom=True, back=True); S("DEPT", w.r(u - .80, u + .80, v, v + .60, d + .004), sub=a)
        for e in (-.6, .6): beam("METAL", w.p(u + e, v + .64, d - .03), w.p(u + e, v + 1.0, d - .03), .02, .02, DARK)


def pendants(pts, F, C, drop=1.1):
    part("Interior")
    for x, z in pts: beam("RUBBER", (x, C, z), (x, C - drop, z), .02, .02, BLACK); cyl("METAL", (x, C - drop + .02, z), (x, C - drop - .24, z), .06, .25, 9, BLACK, False); E("warm", [(x + .23 * math.cos(6.2832 * k / 9), C - drop - .22, z + .23 * math.sin(6.2832 * k / 9)) for k in range(9)], (0, -1, 0))


def service_case(w, u0, u1, F, reg="BREAD"):
    """Curved-glass deli or bakery case along a wall, with menu boards over it."""
    part("Interior"); w.b("PAINT", u0, u1, F, F + .55, 1.3, 2.2, DARK); w.b("STEEL", u0, u1, F + .55, F + .60, 1.3, 2.22, GALV); n = max(1, round((u1 - u0) / 2.2)); W = (u1 - u0) / n
    for k in range(n):
        a = u0 + k * W; S(reg, [w.p(a + .03, F + .62, 2.1), w.p(a + W - .03, F + .62, 2.1), w.p(a + W - .03, F + 1.05, 1.45), w.p(a + .03, F + 1.05, 1.45)]); S("MENU", w.r(a + .15, a + W - .15, F + 2.2, F + 2.85, .06)); w.b("WOOD", a + .10, a + W - .10, F + 2.15, F + 2.90, 0, .05, tint(WOODY, .7), bottom=True)
    glass([w.p(u0, F + .60, 2.2), w.p(u1, F + .60, 2.2), w.p(u1, F + 1.22, 2.0), w.p(u0, F + 1.22, 2.0)], w.n); w.b("STEEL", u0, u1, F + 1.22, F + 1.27, 1.3, 2.05, GALV, bottom=True); w.b("*warm", u0 + .05, u1 - .05, F + 1.19, F + 1.215, 1.9, 1.96, bottom=True); solid(w, u0, u1, F, F + 1.3, 1.3, 2.2, "PROP")


# ------------------------------------------------------------------------------------------------ pavement furniture
def trash_can(x, z, y, col):
    cyl("PAINT", (x, y, z), (x, y + .86, z), .27, .29, 12, col, False); cyl("PAINT", (x, y + .86, z), (x, y + .94, z), .31, .31, 12, DARK, False); cyl("PAINT", (x, y + .94, z), (x, y + 1.08, z), .31, .10, 12, DARK); mark("PROP", (x, y + .54, z), AXES, (.6, 1.08, .6))


def chair(x, z, y, t, col):
    R = yaw(t); P = lambda a, h, b: comb((x, y + h, z), (a, R[0]), (b, R[2])); box("PAINT", P(0, .45, 0), (.42, .03, .42), col, R, ""); box("PAINT", P(0, .74, -.20), (.42, .26, .03), col, R, "")
    for a in (-.19, .19): tube("METAL", [P(a, 0, .19), P(a, .44, .19)], .018, 3, DARK); tube("METAL", [P(a, 0, -.20), P(a, .86, -.20)], .018, 3, DARK)


def table(x, z, y, col, seats=2, t=0.0, shade=None, inside=False):
    """Bistro table with chairs and an optional umbrella."""
    part("Interior" if inside else "Props"); cyl("WOOD", (x, y + .71, z), (x, y + .75, z), .38, .38, 9, WOODY); tube("METAL", [(x, y, z), (x, y + .03, z), (x, y + .03, z), (x, y + .71, z)], [.24, .22, .04, .04], 5, DARK)
    for k in range(seats): a = t + 6.2832 * k / seats; chair(x + .68 * math.sin(a), z + .68 * math.cos(a), y, a + math.pi, col)
    if shade:
        cyl("METAL", (x, y + .75, z), (x, y + 2.35, z), .022, .022, 5, OFFW, False); r = [(x + 1.25 * math.cos(6.2832 * k / 8), y + 2.05, z + 1.25 * math.sin(6.2832 * k / 8)) for k in range(8)]; top = (x, y + 2.55, z)
        for k in range(8): q = [r[k], r[(k + 1) % 8], top]; o = (r[k][0] + r[(k + 1) % 8][0] - 2 * x, 1.5, r[k][2] + r[(k + 1) % 8][2] - 2 * z); skin("PAINT", q, tint(shade, 1.0 if k % 2 else .85), o); skin("PAINT", [add(p, (0, -.02, 0)) for p in q], tint(shade, .6), sc(o, -1))
    if not inside: mark("PROP", (x, y + .4, z), AXES, (.8, .8, .8))


def bike_rack(x, z, y, t, col=GALV):
    """Inverted-U staple."""
    part("Props"); R = yaw(t); P = lambda a, h: comb((x, y + h, z), (a, R[0])); tube("METAL", [P(-.38, 0), P(-.38, .66), P(-.26, .84), P(.26, .84), P(.38, .66), P(.38, 0)], .03, 5, col)
    mark("PROP", P(0, .42), R, (.82, .84, .10))


def bollard(x, z, y, col=SAFETY, h=1.0):
    part("Props"); tube("PAINT", [(x, y - .05, z), (x, y + h, z), (x, y + h + .06, z)], [.085, .085, .045], 7, col, True); tube("RUBBER", [(x, y + .62, z), (x, y + .72, z)], .088, 7, OFFW); mark("BOLLARD", (x, y, z), AXES, (.18, h, .18))


def planter(x, z, y, col, r=.42, h=.62, plants=(GREEN, GREEN2, GREEN), blades=True):
    """Round planter, tapered, with clipped shrubs and a few grass blades."""
    part("Props"); cyl("PAINT", (x, y, z), (x, y + h, z), r * .80, r, 11, col, False); skin("BARK", [(x + r * math.cos(6.2832 * k / 11), y + h - .02, z + r * math.sin(6.2832 * k / 11)) for k in range(11)], WHITE, UP)
    for k, c in enumerate(plants): a = 2.1 * k + x; blob((x + r * .42 * math.cos(a), y + h - .08, z + r * .42 * math.sin(a)), r * .52, .34 + .07 * k, c, 6)
    for k in range(7 if blades else 0): a = .9 * k + z; c = (x, y + h - .05, z); tip = (x + .55 * r * 1.6 * math.cos(a), y + h + .62, z + .55 * r * 1.6 * math.sin(a)); s = (.03 * math.sin(a), 0, -.03 * math.cos(a)); q = [sub(c, s), add(c, s), tip]; skin("PAINT", q, GREEN2); skin("PAINT", q[::-1], tint(GREEN2, .8))
    mark("PROP", (x, y + h / 2, z), AXES, (2 * r, h, 2 * r))


def flower_stand(w, u0, L, y):
    """Three-step timber stand against a wall, packed with buckets of cut flowers."""
    part("Props"); cols = (ROSE, GOLD, VIOLET, BLUSH, OFFW, srgb(238, 120, 50))
    for k in range(3): w.b("WOOD", u0, u0 + L, y, y + .26 + .26 * k, .08 + .30 * (2 - k), .38 + .30 * (2 - k), tint(WOODY, .9)); S("FLOWERS", [w.p(u0 + .02, y + .28 + .26 * k, .36 + .30 * (2 - k)), w.p(u0 + L - .02, y + .28 + .26 * k, .36 + .30 * (2 - k)), w.p(u0 + L - .02, y + .66 + .26 * k, .18 + .30 * (2 - k)), w.p(u0 + .02, y + .66 + .26 * k, .18 + .30 * (2 - k))], sub=(0, 0, min(1, L / 2.6), 1))
    for k in range(int(L / .42)): c = w.p(u0 + .24 + .42 * k, y, 1.14); cyl("STEEL", c, add(c, (0, .30, 0)), .12, .15, 8, GALV, False); blob(add(c, (0, .24, 0)), .19, .34, cols[k % 6], 5)
    solid(w, u0, u0 + L, y, y + 1.0, 0, 1.25, "PROP")


def aframe(x, z, y, t, reg="AFRAME"):
    """Folding pavement sign, both faces printed."""
    part("Signs"); R = yaw(t); P = lambda a, h, b: comb((x, y + h, z), (a, R[0]), (b, R[2]))
    for s in (1, -1): S(reg, [P(-s * .31, .06, s * .28), P(s * .31, .06, s * .28), P(s * .31, 1.02, s * .03), P(-s * .31, 1.02, s * .03)]); [beam("PAINT", P(a, 0, s * .29), P(a, 1.06, s * .025), .035, .03, OFFW) for a in (-.325, .325)]
    beam("PAINT", P(-.34, 1.06, 0), P(.34, 1.06, 0), .07, .04, OFFW, True); mark("PROP", P(0, .5, 0), R, (.66, 1.0, .55))


def carts(x, z, y, t, n, grip):
    """A nested line of shopping carts: wire basket, child-seat back, chassis, grip and castors."""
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


def corral(x, z, y, t, L, W, col, reg=None):
    """Tube-rail cart corral open at the front, with a flag sign on the back hoop."""
    part("Props"); R = yaw(t); P = lambda a, h, b: comb((x, y + h, z), (a, R[0]), (b, R[2]))
    for h in (.45, .95): tube("METAL", [P(-W / 2, h, L / 2), P(-W / 2, h, -L / 2), P(W / 2, h, -L / 2), P(W / 2, h, L / 2)], .028, 6, col)
    for a in (-W / 2, W / 2): [tube("METAL", [P(a, 0, b), P(a, .97, b)], .032, 6, col) for b in (-L / 2, 0, L / 2)]; mark("CORRAL", P(a, .5, 0), R, (.08, 1.0, L))
    if reg:
        for a in (-.45, .45): beam("METAL", P(a, .9, -L / 2), P(a, 2.3, -L / 2), .05, .05, col)
        part("Signs"); x_, y_, a, b = REG[reg]; h = 1.1 * b / a
        for s in (1, -1): S(reg, [P(-s * .55, 1.8, -L / 2 + s * .03), P(s * .55, 1.8, -L / 2 + s * .03), P(s * .55, 1.8 + h, -L / 2 + s * .03), P(-s * .55, 1.8 + h, -L / 2 + s * .03)])


def walk(w, u0, u1, d0, d1, step=6.0, lift=LOT):
    """Concrete apron draped on the DEM, with a kerb face; private lots only, public pavements belong to the street mesh."""
    part("Pavement"); n = max(1, round((u1 - u0) / step)); g = lambda u, d: w.p(u, ground(w, u, d) + lift, d)
    for k in range(n): a, b = u0 + (u1 - u0) * k / n, u0 + (u1 - u0) * (k + 1) / n; T("CONC", [g(a, d1), g(b, d1), g(b, d0), g(a, d0)], OFFW, UP); T("CONC", [add(g(a, d1), (0, -.3, 0)), add(g(b, d1), (0, -.3, 0)), g(b, d1), g(a, d1)], tint(OFFW, .9), w.n)
    for u, s in ((u0, -1), (u1, 1)): T("CONC", [add(g(u, d0), (0, -.3, 0)), add(g(u, d1), (0, -.3, 0)), g(u, d1), g(u, d0)], tint(OFFW, .9), sc(w.u, s))
    a, b, c, d = g(u0, d1), g(u1, d1), g(u1, d0), g(u0, d0); X, Z = sub(b, a), sub(a, d); up = unit(cross(Z, X)); m = sc(add(add(a, b), add(c, d)), .25); ux = unit(X); mark("FLOOR", comb(m, (-.15, up)), (ux, up, cross(ux, up)), (norm(X), .30, norm(Z)))


def domes(w, u0, u1, d, y):
    """Yellow tactile strip with raised domes in front of a door."""
    part("Pavement"); q = lambda u, e: w.p(u, ground(w, u, e) + LOT + .012, e); T("PAINT", [q(u0, d + .6), q(u1, d + .6), q(u1, d), q(u0, d)], SAFETY, UP)
    n = max(2, round((u1 - u0) / .30))
    for i in range(n):
        for j in range(2): c = q(u0 + (u1 - u0) * (i + .5) / n, d + .15 + .30 * j); E_ = [add(c, (.055 * math.cos(1.5708 * k), 0, .055 * math.sin(1.5708 * k))) for k in range(4)]; [skin("PAINT", [E_[k], E_[(k + 1) % 4], add(c, (0, .03, 0))], tint(SAFETY, .9), (E_[k][0] + E_[(k + 1) % 4][0] - 2 * c[0], .1, E_[k][2] + E_[(k + 1) % 4][2] - 2 * c[2])) for k in range(4)]


# ------------------------------------------------------------------------------------------------ New Seasons Market, 4034 SE Hawthorne
def light_mast(x, z, y, h=4.6):
    part("Roof"); tube("METAL", [(x, y, z), (x, y + h, z)], [.07, .05], 7, DARK); box("METAL", (x, y + h, z), (.9, .08, .34), DARK, skip=""); E("led", [(x + a * .40, y + h - .045, z + b * .13) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))], (0, -1, 0)); mark("POLE", (x, y, z), AXES, (.2, h, .2))


def stripe(x0, x1, z0, z1, y, col=YLINE):
    part("Roof"); flat("PAINT", x0, x1, z0, z1, y + .012, col)


def stepped_sign(w, u, v, h, d0, d1):
    """The two-step NEW SEASONS / MARKET sign: lime NEW, black SEASONS, lime MARKET hung under the left of SEASONS. u = its left end."""
    part("Signs"); a, b = h * 400 / 240, h * 820 / 240; m = h * .70; c = m * 560 / 176
    w.b("PAINT", u - .05, u + a + b + .05, v, v + h + .05, d0, d1, BLACK, bottom=True); S("NEW", w.r(u, u + a, v, v + h, d1 + .005)); S("SEASONS", w.r(u + a, u + a + b, v, v + h, d1 + .005))
    w.b("PAINT", u + a - .05, u + a + c + .05, v - m - .05, v, d0, d1, BLACK, top=False, bottom=True); S("MARKET", w.r(u + a, u + a + c, v - m, v, d1 + .005)); return a + b


def new_seasons():
    r = FOOT["1S1E01DA-100-B1"]["ring"]; ne, nw, sw, se = r[1], r[2], r[3], r[5]; SHELL[:] = [tuple(p[:2]) for p in (ne, nw, sw, se)]; Nw, Ww, Sw, Ew = Wall(ne, nw), Wall(nw, sw), Wall(sw, se), Wall(se, ne)
    low = lowest(r); F = max(dem(*p) for p in r) + LOT; base = low - BURY; C = F + 4.3; D = F + 4.95; LOWP, HIGHP, EAVE, TOWER, DOCK = F + 6.0, F + 7.2, F + 7.4, F + 8.3, F + 7.6; h = F + 3.72
    x0, x1, z0, z1 = nw[0], ne[0], ne[1], sw[1]; xh, xt, zt, zd = x0 + 10.0, x1 - 6.6, z0 + 5.5, z1 - 11.2        # west hall, stair tower, loading block
    # --- Hawthorne front, east to west: stair tower, trellis bays, raised sign parapet over the entrance, trellis bay, west hall
    seg = [(0, 6.6, F + 4.9, [(1.5, 5.1, F, h, "store", 3)]), (6.6, 19.3, LOWP, [(7.6, 12.4, F, h, "store", 4), (13.5, 18.3, F, h, "store", 4)]),
           (19.3, 43.1, HIGHP, [(20.2, 23.4, F, h, "store", 3), (24.0, 27.9, F, h, "door", 3), (28.0, 30.1, F, h, "store", 2), (31.1, 35.9, F, h, "store", 4), (36.9, 41.7, F, h, "store", 4)]),
           (43.1, 51.4, LOWP, [(44.6, 50.0, F, h, "store", 5)]), (51.4, Nw.L, F + 4.9, [(52.3, 56.1, F, h, "store", 3), (57.0, 60.6, F, h, "store", 3)])]
    for a, b, t, ops in seg: facade(Nw, base, t, ops, "BRICK", WHITE, F, C, u0=a, u1=b)
    part("Building")
    for a, b in ((23.4, 24.0), (30.1, 31.1), (35.9, 36.9)): Nw.b("PAINT", a, b, base + .9, h, 0, .05, BRONZE)                                              # dark steel between the entrance bays, as photographed
    for a, b in ((0, 1.5), (5.1, 7.6), (12.4, 13.5), (18.3, 20.2), (41.7, 44.6), (50.0, 52.3), (56.1, 57.0), (60.6, Nw.L)): Nw.b("CONC", a, b, base, F + .42, 0, .05, OFFW)
    for u, t in ((6.75, LOWP), (19.3, HIGHP), (43.1, HIGHP), (51.3, LOWP)): pier(Nw, u, base, t - .35, .70, .20, "CONC", OFFW, cap=OFFW)
    for a, b, t in ((7.2, 18.9, LOWP), (43.5, 50.9, LOWP)): coping(Nw, a - .6, b + .5, t, D); corbel(Nw, a, b, t - .30, WHITE, 2, .12, .03)
    for a, b in ((19.8, 25.3), (25.7, 31.1), (38.7, 42.6)): Nw.b("BRICK", a, b, F + 4.75, F + 6.55, 0, .035, tint(WHITE, .93), bottom=True)               # shallow raised panels in the parapet
    corbel(Nw, 19.65, 42.75, HIGHP - .36, WHITE, 3, .12, .03); part("Building"); Nw.b("METAL", 19.1, 43.3, HIGHP, HIGHP + .09, -1.30, .12, GALV, bottom=True, back=True); skin("STUCCO", Nw.r(19.1, 43.3, D, HIGHP, -1.25), CREAM, (0, 0, 1))
    for u, s in ((19.1, 1), (43.3, -1)): skin("STUCCO", [Nw.p(u, LOWP, 0), Nw.p(u, LOWP, -1.25), Nw.p(u, HIGHP, -1.25), Nw.p(u, HIGHP, 0)], CREAM, sc(Nw.u, -s))
    canopy(Nw, 19.5, 42.9, F + 3.86, F + 4.36, 2.35, PLUM, hangers=5, lights=8, joists=18, wall_v=F + 5.55); trellis(Nw, 7.3, 18.8, F + 4.30, 1.5, PLUM); trellis(Nw, 43.6, 50.9, F + 4.30, 1.5, PLUM)
    W = stepped_sign(Nw, 31.9, F + 5.72, 1.02, .03, .17); [gooseneck(Nw, 32.5 + k * (W - 1.2) / 3, F + 6.92) for k in range(4)]; stepped_sign(Nw, 23.95, F + 3.02, .46, .03, .10)
    for reg, u, v, k in (("DECAL", 29.55, F + 1.0, 1.25), ("POST0", 29.0, F + .95, .52), ("POST1", 21.0, F + 1.05, .80), ("POST2", 38.0, F + 1.0, .80), ("POST3", 47.0, F + 1.0, .80), ("POST0", 9.4, F + 1.0, .8), ("POST3", 58.6, F + 1.0, .8)): poster(Nw, reg, u, v, k)
    # --- stair tower and west hall: brick below, timber and corrugated metal above, hipped metal roofs
    tw = [(Nw, 0, 6.6), (Ew, Ew.L - 5.5, Ew.L), (Wall((xt, z0 + .1), (xt, zt)), 0, 5.4), (Wall((xt, zt), (x1, zt)), 0, 6.6)]
    for k, (w, a, b) in enumerate(tw):
        m = (a + b) / 2; ops = [(m - 1.5, m + 1.5, F + 6.0, F + 7.7, "win", 3)] if k < 2 else [(m - .6, m + .6, D, D + 2.15, "steel", 1)] if k == 3 else []
        facade(w, F + 4.9 if k < 2 else D, TOWER, ops, "SEAM" if k > 1 else "CEDAR", SLATE if k > 1 else WHITE, F, C, False, u0=a, u1=b, trim=CREAM, collide=k < 2); backed(w, ops)
    hip(xt, x1, z0, zt, TOWER, 1.55)
    hall = [(Nw, 51.4, Nw.L), (Ww, 0, Ww.L), (Sw, 0, 10.0), (Wall((xh, z1), (xh, z0)), .0, abs(z1 - z0))]
    for k, (w, a, b) in enumerate(hall):
        ops = [(54.6, 58.2, F + 5.55, F + 6.9, "win", 4)] if k == 0 else [(1.6 + 5.6 * i, 5.4 + 5.6 * i, F + 5.55, F + 6.9, "win", 4) for i in range(5)] if k == 1 else []
        facade(w, F + 4.9 if k < 2 else D if k == 3 else base, EAVE, ops, "CEDAR" if k < 2 else "SEAM" if k == 3 else "CMU", WHITE if k < 2 else CREAM if k == 2 else SLATE, F, C, False, u0=a, u1=b, trim=CREAM, collide=k != 3); backed(w, ops)
    for w, a, b in ((Nw, 51.4, Nw.L), (Ww, 0, Ww.L), (Nw, 0, 6.6), (Ew, Ew.L - 5.5, Ew.L)): part("Building"); w.b("CONC", a, b, F + 4.82, F + 4.96, 0, .07, OFFW, bottom=True)
    hip(x0, xh, z0, z1, EAVE, 2.1)
    # --- SE 40th: cafe glazing under a deep trellis, then the ramp mouth
    wo = [(.9, 5.1, F, h, "store", 4), (5.9, 9.7, F, h, "store", 4), (10.5, 13.3, F, h, "door", 2)]; facade(Ww, base, F + 4.9, wo, "BRICK", WHITE, F, C, u1=15.5); g = ground(Ww, 26.8, .5) + .04
    wo = [(17.0, 18.1, ground(Ww, 17.5, .5) + .05, ground(Ww, 17.5, .5) + 2.25, "steel", 1), (24.6, 29.0, g, g + 3.0, "open", 1)]; facade(Ww, base, F + 4.9, wo, "BRICK", WHITE, F, C, False, u0=15.5); part("Building")
    for a, b in ((0, .9), (5.1, 5.9), (9.7, 10.5), (13.3, 15.4)): Ww.b("CONC", a, b, base, F + .42, 0, .05, OFFW)
    for u in (.35, 15.5, 23.9, 29.8): pier(Ww, u, base, F + 4.5, .70, .20, "CONC", OFFW, cap=OFFW)
    P = lambda u, v, d: Ww.p(u, v, d); part("Building")                                                                                                # ramp tunnel, rising away from the street
    T("CONC", [P(24.6, g, 0), P(29, g, 0), P(29, g + 1.1, -9), P(24.6, g + 1.1, -9)], STEELG, UP); T("CONC", [P(24.6, g + 3, 0), P(29, g + 3, 0), P(29, g + 4, -9), P(24.6, g + 4, -9)], STEELG, (0, -1, 0)); E("black", Ww.r(24.6, 29, g + 1, g + 4, -9), Ww.n)
    for u, s in ((24.6, 1), (29.0, -1)): T("CONC", [P(u, g, 0), P(u, g + 1, -9), P(u, g + 4, -9), P(u, g + 3, 0)], STEELG, sc(Ww.u, s))
    for k in range(2): E("led", [P(26.5, g + 3.25 + k * .4, -2.6 - 3.6 * k), P(27.1, g + 3.25 + k * .4, -2.6 - 3.6 * k), P(27.1, g + 3.36 + k * .4, -3.8 - 3.6 * k), P(26.5, g + 3.36 + k * .4, -3.8 - 3.6 * k)], (0, -1, 0))
    board(Ww, "CLEAR", 26.8, g + 2.62, .46, .10, .18, "PAINT"); [bollard(*P(u, 0, .45)[::2], ground(Ww, u, .45) + LOT) for u in (24.35, 29.25)]; part("Signs"); plate("PARKING", rrect(.92, 2.0, .05, 2), P(23.9, F + 3.55, .78), Ww.n, UP, .14, ("PAINT", BLACK)); [beam("METAL", P(23.9, F + v, .2), P(23.9, F + v, .36), .05, .05, DARK) for v in (2.9, 4.2)]
    trellis(Ww, .5, 23.2, F + 4.25, 2.6, PLUM); part("Canopy"); [beam("METAL", P(u, ground(Ww, u, 2.4), 2.4), P(u, F + 4.2, 2.4), .12, .12, PLUM) for u in (.8, 8.2, 15.6, 22.9)]; [mark("POLE", P(u, ground(Ww, u, 2.4), 2.4), AXES, (.2, 4.2, .2)) for u in (.8, 8.2, 15.6, 22.9)]
    board(Ww, "CAFE", 5.5, F + 3.98, .66, .03, .12, "PAINT")
    for u in (1.9, 4.4, 7.0, 15.2, 17.6, 20.0): p = P(u, 0, 1.55); table(p[0], p[2], ground(Ww, u, 1.5) + LOT + .03, LIME if u < 10 else CHAR, 2, u)
    # --- SE 41st: trellis bays, loading block
    g = ground(Ew, 3.4, .5) + .04; eo = [(1.0, 5.2, g, g + 3.4, "roll", 1), (6.6, 7.7, ground(Ew, 7, .5) + .05, ground(Ew, 7, .5) + 2.25, "steel", 1)]; facade(Ew, base, DOCK, eo, "BRICK", WHITE, F, C, False, u1=11.2)
    eo = [(16.6, 20.4, F, h, "store", 4), (21.0, 24.2, F, h, "store", 3)]; facade(Ew, base, LOWP, [], "BRICK", WHITE, F, C, False, u0=11.2, u1=15.5); facade(Ew, base, LOWP, eo, "BRICK", WHITE, F, C, u0=15.5, u1=Ew.L - 5.5); facade(Ew, base, F + 4.9, [(Ew.L - 4.4, Ew.L - 1.2, F, h, "store", 3)], "BRICK", WHITE, F, C, u0=Ew.L - 5.5)
    part("Building"); Ew.b("CONC", 11.2, 16.6, base, F + .42, 0, .05, OFFW); [pier(Ew, u, base, F + 5.3, .70, .20, "CONC", OFFW, cap=OFFW) for u in (11.3, 24.7)]; trellis(Ew, 11.9, 24.2, F + 4.30, 1.5, PLUM); coping(Ew, 11.3, Ew.L - 5.5, LOWP, D); corbel(Ew, 11.8, 24.3, LOWP - .30, WHITE, 2, .12, .03)
    coping(Ew, 0, 11.3, DOCK, DOCK - .5); canopy(Ew, .6, 8.2, g + 3.65, g + 3.95, 1.5, PLUM, hangers=2); [bollard(*Ew.p(u, 0, .5)[::2], ground(Ew, u, .5) + LOT) for u in (.7, 5.5)]; stepped_sign(Ew, 18.3, F + 5.15, .62, .03, .12)
    # --- rear wall on the property line, and everything on the roof
    facade(Sw, base, F + 6.5, [], "CMU", CREAM, F, C, False, u0=10.0, u1=21.4); facade(Sw, base, LOWP, [(30.0, 31.1, ground(Sw, 30, .4) + .05, ground(Sw, 30, .4) + 2.25, "steel", 1)], "CMU", CREAM, F, C, False, u0=21.4, u1=50.8); facade(Sw, base, DOCK, [], "CMU", CREAM, F, C, False, u0=50.8)
    for k in range(9): pier(Sw, 3.2 + 6.9 * k, base, F + 5.2, .60, .14, "CONC", OFFW)
    for u in (12.5, 26.5, 40.3, 49.0): downspout(Sw, u, low + .1, F + 5.0, CREAM)
    coping(Sw, 10.0, 21.4, F + 6.5, D + .3); coping(Sw, 21.4, 50.8, LOWP, D - 1.9); coping(Sw, 50.8, Sw.L, DOCK, DOCK - .5); xm, xr, zr, zs = x0 + 21.4, x0 + 41.2, z1 - 7.5, z1 - .3
    deck(xh, x1 - .3, z0 + .3, zd, D, "PARK"); deck(xh, xr, zd, zr - .3, D, "PARK"); deck(xr, x1 - 10.5, zd, zs, D, "PARK"); deck(xh - .5, xm, zr, zs, D + .3); deck(x1 - 10.5, x1 - .3, zd, zs, DOCK - .5)
    part("Roof"); T("PARK", [(xm, D - 1.95, zs), (xr, D, zs), (xr, D, zr), (xm, D - 1.95, zr)], tint(WHITE, .92), UP); L = math.hypot(xr - xm, 1.95); ux = ((xr - xm) / L, 1.95 / L, 0); mark("RAMP", ((xm + xr) / 2, D - 1.10, (zr + zs) / 2), (ux, (-ux[1], ux[0], 0), (0, 0, 1.0)), (L, .25, zs - zr))
    E("black", [(xm + .02, D - 1.95, zs), (xm + .02, D - 1.95, zr), (xm + .02, D + .22, zr), (xm + .02, D + .22, zs)], (1, 0, 0)); box("PAINT", (xm + .05, D + .42, (zr + zs) / 2), (.10, .36, zs - zr), SAFETY); box("STUCCO", ((xm + xr) / 2, D - .45, zr - .15), (xr - xm, 3.1, .30), CREAM); box("METAL", ((xm + xr) / 2, D + 1.14, zr - .15), (xr - xm + .1, .08, .42), GALV, skip=""); mark("BOX", ((xm + xr) / 2, D - .4, zr - .15), AXES, (xr - xm, 3.2, .3))
    for w, a, b, t, lo in ((Wall((xh, zr), (xm, zr)), 0, xm - xh, D + 1.5, D), (Wall((xm, zs), (xm, zr)), 0, zs - zr, D + 1.5, D + .6), (Wall((x1 - 10.5, zd), (x1 - 10.5, zs)), 0, zs - zd, DOCK, D), (Wall((x1, zd), (x1 - 10.5, zd)), 0, 10.5, DOCK, D)):      # upstands facing the deck
        face = Wall(w.p(b, 0)[::2], w.p(a, 0)[::2]) if w.n[2] > 0 and lo == D and t < DOCK else w; part("Building"); face.q("STUCCO", a, b, lo, t, 0, CREAM); coping(face, a, b, t, t - .6 if t == DOCK else D + .3, t=.2); solid(face, a, b, lo, t, -.2, 0)
    for k in range(13): stripe(xh + 2.6 + 2.62 * k, xh + 2.7 + 2.62 * k, z0 + 1.5, z0 + 6.6, D)
    for k in range(13): stripe(xh + .9 + 2.62 * k, xh + 1.0 + 2.62 * k, zr - 5.4, zr - .5, D)
    for x in (xm + 7.0, xm + 18.5): light_mast(x, zr - .15, D + 1.1, 3.6)
    hvac(xh + 2.2, z1 - 5.4, D + .3, 2.0, 1.5, .9); hvac(xh + 6.4, z1 - 5.2, D + .3, 2.4, 1.6, 1.0); duct([(xh + 1.0, z1 - 2.2), (xh + 9.0, z1 - 2.2)], D + .3, .6); roof_vents(((xh + 9.6, z1 - 6.4), (xh + 4.4, z1 - 6.6), (x1 - 7.0, zd + 3.0), (x1 - 3.0, zd + 6.0)), D + .3); duct([(x0 + 5.0, z1 - 12), (x0 + 5.0, z1 - 11)], EAVE + 1.6, .5)
    part("Props"); [box("WOOD", (x1 - 5.5 + 1.6 * k, D + .35, zd - 1.2), (1.3, .7, 1.1), WOODY) for k in range(3)]
    # --- pavement: flowers and produce by the door, looped racks, lime planter, bin, A-board
    y = lambda u, d: ground(Nw, u, d) + LOT + .04; q = lambda u, d: Nw.p(u, 0, d)[::2]
    flower_stand(Nw, 20.1, 3.1, y(21, .5)); [produce_table(*q(u, 1.05), y(u, 1.0), 2.4, "x", k, True) for u, k in ((33.4, 0), (36.4, 3), (39.6, 5))]; aframe(*q(29.6, 2.75), y(29.6, 2.75), math.pi + .5); part("Props"); trash_can(*q(30.6, .55), y(30.6, .5), BLACK)
    for u in (43.3, 19.0, 60.9): planter(*q(u, .85), y(u, .85), LIME)
    for k in range(6): bike_rack(*q(8.2 + 1.5 * k, 1.05), y(8.2 + 1.5 * k, 1.0), math.pi / 2)
    for k in range(3): bike_rack(*q(45.4 + 1.5 * k, 1.05), y(45.4, 1.0), math.pi / 2)
    carts(*q(18.0, 1.0), y(18, 1), -math.pi / 2, 4, LIME); domes(Nw, 24.2, 27.7, 1.45, F)
    # --- inside: produce hall at the front, checkouts by the door, cafe in the west hall, cheese and bakery along the back
    X0, X1, Z0, Z1 = x0 + .3, x1 - .3, z0 + .45, z0 + 15.6; room(X0, X1, Z0, Z1, F, C, [(x, Z0 + d) for x in (109, 116, 130, 137, 144) for d in (4.2, 10.4)]); bk = Wall((X1, Z1), (X0, Z1)); bk.q("INWALL", 0, bk.L, F, C); mark("BOX", ((X0 + X1) / 2, (F + C) / 2, Z1 + .1), AXES, (X1 - X0, C - F, .2)); bk.b("CEDAR", 0, bk.L, F + 2.95, C, 0, .05)
    coolers(bk, 3.0, 12, F, .8); service_case(bk, 15.5, 26.5, F); coolers(bk, 30.0, 8, F, .8); service_case(bk, 38.5, 45.0, F); service_case(bk, 50.0, 58.8, F); dept_signs(bk, ((2, 7.8), (1, 21.0), (5, 33.2), (3, 41.8), (4, 54.4)), F + 3.0, .9)
    for i, x in enumerate((110.5, 113.6, 116.7, 119.8)): produce_table(x, Z0 + 4.4, F, 2.4, "z", 2 * i); produce_table(x, Z0 + 7.6, F, 2.4, "z", 2 * i + 3)
    for i in range(4): checkout(133.6 + 2.3 * i, Z0 + 5.0, F, i, BRONZE)
    for x in (143.6, 146.2, 148.8): gondola(x, Z0 + 8.6, 4.4, "z", F)
    for x in (134.0, 137.4): gondola(x, Z0 + 10.6, 3.2, "z", F)
    for k, (x, z) in enumerate(((95.9, 2.2), (98.6, 2.0), (101.4, 2.4), (95.8, 5.6), (98.8, 5.9), (95.9, 9.0))): table(x, Z0 + z, F, (LIME, CHAR)[k % 2], 2, .7 * k, inside=True)
    pendants([(x, Z0 + d) for x in (96.0, 99.2, 102.4) for d in (2.4, 6.0)] + [(x, Z0 + 2.2) for x in (110.5, 114.4, 118.4, 122.4)], F, C)
    return {"walls": (x0, x1, z0, z1), "ring": r, "base": low, "roof": TOWER}


# ------------------------------------------------------------------------------------------------ Whole Foods Market, 2825 E Burnside
def whole_foods():
    a_, b_ = FOOT["1N1E36CB-4600-B1"], FOOT["1N1E36CB-4500-B2"]; r, q = a_["ring"], b_["ring"]; low = lowest(r, q); base = low - BURY; S0 = a_["surf"]
    Nw, Ww, Sw = Wall(r[0], r[1]), Wall(r[1], r[2]), Wall(r[2], r[3]); Se, Ee, Ne = Wall(q[0], q[1]), Wall(q[1], q[2]), Wall(q[2], q[3]); x0, xm, x1, z0, z1 = r[1][0], r[0][0], q[1][0], r[0][1], r[3][1]; za = z0 + 5.2
    F = max(dem(x, z) for x in (x0, xm, x1) for z in (z1 - 29.3, z1)) + LOT; TOPE, TOPW, TOPA = S0 + b_["max"], S0 + 5.95, S0 + 5.0; RE, RW, RA = TOPE - .5, TOPW - .55, TOPA - .35; C = F + 5.0
    # --- west hall: brick piers, steel sash under segmental arches along NE 28th, shopfronts with arched clerestories round the Burnside corner
    P_ = 5.554; wo = [(i * P_ + .85, (i + 1) * P_ - .85, F + .75, F + 4.55, "arch", 5) for i in range(6)]; shop = []
    for i in range(6, 11): a, b = i * P_ + .7, (i + 1) * P_ - .7; shop += [(a, b, F + .55, F + 2.75, "win", 3), (a, b, F + 3.72, F + 4.82, "arch", 5)]
    facade(Ww, base, TOPW, wo, "BRICK", WHITE, F, C, False, WGREEN, 0, 6 * P_ + .4); backed(Ww, wo, "MURAL", .6); facade(Ww, base, TOPW, shop, "BRICK", WHITE, F, C, True, WGREEN, 6 * P_ + .4)
    so = []
    for i in range(3): a, b = .9 + 6.1 * i, 5.9 + 6.1 * i; so += [(a, b, F + .55, F + 2.75, "win", 3), (a, b, F + 3.72, F + 4.82, "arch", 5)]
    facade(Sw, base, TOPW, so, "BRICK", WHITE, F, C, True, WGREEN); no = [(1.2, 5.4, ground(Nw, 3, .5) + .06, ground(Nw, 3, .5) + 3.3, "roll", 1), (8.0, 11.6, F + 1.0, F + 4.0, "arch", 5), (13.4, 17.0, F + 1.0, F + 4.0, "arch", 5)]; facade(Nw, base, TOPW, no, "BRICK", WHITE, F, C, False, WGREEN); backed(Nw, no, "CRATES", .5)
    for w, us in ((Ww, [i * P_ + (.36 if i == 0 else -.36 if i == 11 else 0) for i in range(12)]), (Sw, (.38, 6.4, 12.5, Sw.L - .5)), (Nw, (.4, 6.6, 12.5, Nw.L - .4))):
        for u in us: pier(w, u, base, TOPW - .55, .72, .17)
    for w in (Ww, Sw, Nw): part("Building"); corbel(w, 0, w.L, TOPW - .55, WHITE, 3, .11, .055); coping(w, .0, w.L, TOPW, RW, AWNING, ends=False); w.b("CONC", 0, w.L, base, F + .40, 0, .07, OFFW)
    # --- east hall: taller, one big arch over the Burnside door, sage infill between brick piers on the car park side
    eo = [(1.3, 6.3, F + .75, F + 4.6, "arch", 6), (10.0, 13.6, F, F + 2.95, "door", 2), (8.3, 15.3, F + 3.55, F + 5.0, "arch", 9), (17.3, 22.3, F + .75, F + 4.6, "arch", 6)]; facade(Se, base, TOPE, eo, "BRICK", WHITE, F, C, True, WGREEN)
    for u in (.5, 7.2, 16.4, Se.L - .5): pier(Se, u, base, TOPE - .75, .85, .22)
    part("Building"); Se.b("CONC", 0, 9.9, base, F + .40, 0, .07, OFFW); Se.b("CONC", 13.7, Se.L, base, F + .40, 0, .07, OFFW); Se.b("CONC", 0, Se.L, F + 5.55, F + 5.72, 0, .12, OFFW, bottom=True); corbel(Se, 0, Se.L, TOPE - .75, WHITE, 4, .13, .055); coping(Se, 0, Se.L, TOPE, RE, AWNING, ends=False)
    La = Ee.L - 5.2; Q_ = La / 10; lo_, hi_ = [], []
    for i in range(10):
        a, b = i * Q_ + .65, (i + 1) * Q_ - .65
        if i == 2: lo_.append((a + .25, b - .25, F, F + 2.85, "door", 2))
        elif i < 5: lo_.append((a, b, F + .45, F + 2.75, "win", 3))
        elif i in (8, 9): g = ground(Ee, a + 1.5, .4) + .06; lo_.append((a + .4, b - .4, g, g + 2.9, "roll", 1))
        elif i == 7: g = ground(Ee, a + 1.5, .4) + .06; lo_.append((a + 1.4, a + 2.5, g, g + 2.15, "steel", 1))
        if i < 7: hi_.append((a, b, F + 3.6, F + 4.95, "arch", 6))
    facade(Ee, base, TOPE, [o for o in lo_ + hi_ if o[0] < 5 * Q_], "STUCCO", SAGE, F, C, True, WGREEN, 0, 5 * Q_); rest = [o for o in lo_ + hi_ if o[0] > 5 * Q_]; facade(Ee, base, TOPE, rest, "STUCCO", SAGE, F, C, False, WGREEN, 5 * Q_, La); backed(Ee, rest, "CRATES"); facade(Ee, base, TOPA, [], "BRICK", WHITE, F, C, False, u0=La)
    for i in range(11): pier(Ee, min(max(i * Q_, .42), La - .36), base, TOPE - .40, .80, .20)
    part("Building"); corbel(Ee, 0, La, TOPE - .40, WHITE, 3, .13, .06); coping(Ee, .3, La, TOPE, RE, AWNING, ends=False); coping(Ee, La, Ee.L - .3, TOPA, RA, AWNING)
    no = [(6.0, 10.4, ground(Ne, 8, .5) + .06, ground(Ne, 8, .5) + 3.4, "roll", 1), (12.4, 16.8, ground(Ne, 14, .5) + .06, ground(Ne, 14, .5) + 3.4, "roll", 1), (19.2, 20.3, ground(Ne, 20, .5) + .06, ground(Ne, 20, .5) + 2.2, "steel", 1)]; facade(Ne, base, TOPA, no, "BRICK", WHITE, F, C, False); coping(Ne, 0, Ne.L, TOPA, RA, AWNING); canopy(Ne, 5.0, 17.8, S0 + 3.95, S0 + 4.25, 2.4, OFFW, hangers=0); [bollard(*Ne.p(u, 0, .55)[::2], ground(Ne, u, .5) + LOT) for u in (5.6, 11.4, 17.2)]
    up = Wall((x1, za), (xm, za)); uw = Wall((xm, za), (xm, z1 - .1)); ue = Wall((xm, za), (xm, z0))                                                           # the east hall rises over its neighbours
    for w, lo, hi in ((up, RA, TOPE), (uw, RW, TOPE)): part("Building"); w.q("STUCCO", 0, w.L, lo, hi, 0, OFFW); coping(w, 0, w.L, hi, RE, AWNING, ends=False); solid(w, 0, w.L, lo, hi, -.2, 0)
    part("Building"); ue.q("BRICK", 0, ue.L, RA, TOPW); coping(ue, 0, ue.L, TOPW, RW, AWNING)
    # --- awning round the corner, signs, blade on the corner
    vt, vb = F + 3.55, F + 2.72; awning(Ww, 42.0, Ww.L, vt, vb, 1.95, AWNING, (0, 1), step=.95, text=(("VALANCE", 48.0, .24), ("VALANCE", 56.5, .24))); awning(Sw, 0, Sw.L, vt, vb, 1.95, AWNING, (1, 0), step=.95, text=(("VALANCE", 5.0, .24), ("VALANCE", 14.0, .24)))
    board(Se, "WORD", Se.L / 2, F + 5.98, 1.28, .02, .22, "*dkgreen"); board(Ee, "WORD", 2.5 * Q_, F + 5.45, 1.20, .22, .40, "*dkgreen"); board(Ww, "WORD", 8.5 * P_, TOPW - .98, .46, .18, .28, "*dkgreen")
    for w, u, v in ((Se, 8.6, F + 7.55), (Se, 15.1, F + 7.55), (Ee, 2.5 * Q_ - 2.6, F + 6.95), (Ee, 2.5 * Q_ + 2.6, F + 6.95)): gooseneck(w, u, v, .8)
    o = unit((-1, 0, 1)); c = (x0 + o[0] * 1.0, F + 5.85, z1 + o[2] * 1.0); part("Signs"); plate("BLADE", rrect(1.24, 4.6, .08, 2), c, o, UP, .30, ("PAINT", WGREEN)); part("Building")
    for v in (4.1, 5.4): beam("METAL", (x0 + .1, F + v, z1 - .1), comb((x0, F + v, z1), (.45, o)), .09, .09, DARK)
    beam("METAL", (x0 + .3, TOPW - .1, z1 - .3), (x0 + .3, TOPW + 1.9, z1 - .3), .14, .14, DARK, True); beam("METAL", (x0 + .3, TOPW + 1.7, z1 - .3), comb((x0, TOPW + 1.7, z1), (.45, o)), .09, .09, DARK)
    # --- car park side: entrance canopy, patio roofs, receiving shed, all where the ortho shows them
    walk(Ee, 0, 45.0, 0, 4.9); en = 2.5 * Q_; canopy(Ee, en - 2.7, en + 2.7, F + 3.06, F + 3.42, 4.4, WGREEN, lights=3, joists=4); board(Ee, "ENTRY", en, F + 3.0, .48, 4.40, 4.48, "*dkgreen")
    for u in (en - 2.55, en + 2.55): p = Ee.p(u, ground(Ee, u, 4.1), 4.1); part("Canopy"); beam("METAL", p, (p[0], F + 3.1, p[2]), .14, .14, WGREEN); mark("POLE", p, AXES, (.2, 3.0, .2))
    canopy(Ee, .8, 10.3, F + 3.0, F + 3.28, 2.9, WGREEN, lights=3, joists=6); canopy(Ee, 3 * Q_ + .5, 4 * Q_ - .3, F + 3.0, F + 3.24, 1.9, GALV, lights=2); canopy(Ee, 4 * Q_ + .3, 5 * Q_ - .3, F + 3.0, F + 3.24, 1.9, GALV, lights=2); canopy(Ee, 45.0, 60.6, F + 3.1, F + 3.4, 2.8, OFFW, joists=5); part("Canopy")
    for u in (.95, 5.5, 10.1, 45.2, 50.2, 55.3, 60.4): d = 2.75; p = Ee.p(u, ground(Ee, u, d), d); beam("METAL", p, (p[0], F + 3.05, p[2]), .11, .11, DARK); mark("POLE", p, AXES, (.16, 3.0, .16))
    y = lambda w, u, d: ground(w, u, d) + LOT + .02; e = lambda u, d: Ee.p(u, 0, d)[::2]
    for k, u in enumerate((2.0, 8.6)): table(*e(u, 1.7), y(Ee, u, 1.7), WGREEN, 2, u)
    for k, u in enumerate((2.6, 6.0)): table(*e(u, 4.1), y(Ee, u, 4.1), WGREEN, 2, u + 1, AWNING)
    produce_table(*e(18.6, 1.0), y(Ee, 18.6, 1), 2.4, "z", 1, True); produce_table(*e(21.6, 1.0), y(Ee, 21.6, 1), 2.4, "z", 4, True); flower_stand(Ee, 23.9, 3.4, y(Ee, 25, .6)); carts(*e(30.5, 1.1), y(Ee, 30, 1), 0, 5, WGREEN); carts(*e(33.6, 1.1), y(Ee, 33, 1), 0, 4, WGREEN); corral(*e(31.4, 1.1), y(Ee, 31, 1), 0, 5.2, 1.3, GALV)
    for u in (36.2, 37.8): bike_rack(*e(u, 1.3), y(Ee, u, 1.3), 0)
    for u in (en - 3.2, en + 3.2): planter(*e(u, 4.2), y(Ee, u, 4.2), CHAR)
    for u in (en - 1.5, en, en + 1.5): bollard(*e(u, 4.75), y(Ee, u, 4.7), WGREEN)
    aframe(*e(en - 2.0, 3.6), y(Ee, en, 3.6), math.pi / 2 + .3); part("Props"); trash_can(*e(en + 2.3, .6), y(Ee, en, .6), WGREEN); domes(Ee, en - 1.3, en + 1.3, 3.5, F); part("Signs"); plate("PARKING", rrect(.9, 1.4, .05, 2), Ee.p(41.0, ground(Ee, 41, 4.4) + 2.1, 4.4), (1.0, 0, 0), UP, .08, ("PAINT", WGREEN)); beam("METAL", Ee.p(41.0, ground(Ee, 41, 4.4), 4.4), Ee.p(41.0, ground(Ee, 41, 4.4) + 1.4, 4.4), .07, .07, DARK)
    s = lambda u, d: Se.p(u, 0, d)[::2]; planter(*s(15.0, .7), y(Se, 15, .7), WGREEN); [bike_rack(*s(18.3 + 1.2 * k, 1.1), y(Se, 19, 1.1), math.pi / 2) for k in range(3)]; canopy(Se, 9.3, 14.3, F + 3.06, F + 3.34, 1.6, WGREEN, lights=2); domes(Se, 10.4, 13.2, 1.4, F)
    # --- roofs
    deck(x0 + .3, xm, z0 + .3, z1 - .3, RW); deck(xm, x1 - .3, za, z1 - .3, RE, "ROOF", srgb(252, 252, 252)); deck(xm, x1 - .3, z0 + .3, za, RA); X = lambda px: x0 + (px - 218) / 232 * (xm - x0) if px < 450 else xm + (px - 450) / 303 * (x1 - xm); Z = lambda py: z0 + (py - 90) / 802 * (z1 - z0)   # ortho pixels to metres
    for py in (212, 283, 342, 402, 463): skylight(X(411), Z(py), RW, 2.1, 1.4)
    for py in (402, 477, 550): skylight(X(553), Z(py), RE, 1.9, 1.9, True)
    rack(X(655), X(687), Z(210), Z(305), RE, 2, 5); hvac(X(601), Z(564), RE, 3.6, 3.4, 1.5)
    for px, py, k in ((665, 738, 1.9), (587, 805, 2.2), (710, 825, 1.7), (600, 262, 1.5), (720, 255, 1.3)): hvac(X(px), Z(py), RE, k, k * .75, .8)
    for px, py, k in ((306, 155, 1.8), (330, 270, 1.4), (316, 462, 1.4), (314, 612, 1.4), (298, 790, 1.9)): hvac(X(px), Z(py), RW, k, k * .8, .6)
    duct([(X(293), Z(358)), (X(390), Z(358))], RW, .9); duct([(X(372), Z(570)), (X(372), Z(645))], RW, .6); duct([(X(348), Z(716)), (X(402), Z(716))], RW, .5); roof_vents([(X(a), Z(b)) for a, b in ((371, 202), (341, 190), (380, 280), (252, 432), (355, 490), (348, 610))], RW); roof_vents([(X(a), Z(b)) for a, b in ((517, 300), (580, 212), (486, 845))], RE)
    # --- inside, across both halls
    X0, X1, Z0, Z1 = x0 + .3, x1 - .3, z1 - 29.0, z1 - .3; room(X0, X1, Z0, Z1, F, C, [(x, Z1 - d) for x in (-1153, -1146, -1134, -1127, -1120) for d in (5, 13, 21)]); bk = Wall((X0, Z0), (X1, Z0)); bk.q("INWALL", 0, bk.L, F, C); bk.b("WOOD", 0, bk.L, F + 3.0, F + 3.5, 0, .06, WOODY); mark("BOX", ((X0 + X1) / 2, (F + C) / 2, Z0 - .1), AXES, (X1 - X0, C - F, .2))
    coolers(bk, 2, 9, F, .8); service_case(bk, 11, 22, F); coolers(bk, 24, 8, F, .8); dept_signs(bk, ((2, 5.6), (1, 16.5), (5, 27.2)), F + 3.1, .9)
    for i in range(3): produce_table(-1121.8 - 3.2 * i, Z1 - 5.0, F, 2.4, "x", 2 * i); produce_table(-1121.8 - 3.2 * i, Z1 - 8.2, F, 2.4, "x", 2 * i + 3)
    for i in range(2): produce_table(-1154.0 + 7.0 * i, Z1 - 2.6, F, 2.4, "x", i + 1)
    for i in range(4): checkout(-1120.6, Z1 - 12.6 - 2.6 * i, F, i, WGREEN, math.pi / 2)
    for i, x in enumerate((-1155.2, -1151.6, -1148.0, -1144.4)): gondola(x, Z1 - 10.5, 6.0, "z", F)
    for x in (-1135.0, -1130.0): gondola(x, Z1 - 17.0, 5.0, "z", F)
    part("Interior"); [cyl("WOOD", (xm, F, Z1 - d), (xm, C, Z1 - d), .17, .17, 8, WOODY, False) for d in (4, 10, 16, 22)]; pendants([(x, Z1 - 3.0) for x in (-1153.6, -1147.4, -1142.0, -1134.0)] + [(-1119.5, Z1 - 5.5)], F, C, 1.5)
    for reg, w, u, v in (("POST0", Se, 2.8, F + 1.2), ("POST1", Se, 20.5, F + 1.2), ("POST2", Sw, 2.3, F + .8), ("POST3", Sw, 15.0, F + .8), ("POST1", Ee, 3.2, F + .8), ("POST0", Ww, 52.0, F + .8)): poster(w, reg, u, v, .8)
    return {"walls": (x0, x1, z0, z1), "ring": r + q, "base": low, "roof": TOPE}


# ------------------------------------------------------------------------------------------------ Safeway, 3940 SE Powell
def gable_front(w, u0, u1, v0, v1, peak, d, ops, F):
    """Entrance tower: a brick-based stucco box standing d proud of the wall under a gabled false front."""
    f = Wall(w.p(u0, 0, d)[::2], w.p(u1, 0, d)[::2]); L = f.L; facade(f, v0, v1, ops, "BRICK", WHITE, F, v1, False, DARK, collide=False); part("Building"); m = L / 2
    for u, o in ((u0, sc(w.u, -1)), (u1, w.u)): skin("BRICK", [w.p(u, v0, -.6), w.p(u, v0, d), w.p(u, v1, d), w.p(u, v1, -.6)], WHITE, o)
    f.q("STUCCO", -.0, L, v1, v1 + .01, 0, SAND); T("STUCCO", [f.p(0, v1, 0), f.p(L, v1, 0), f.p(m, peak, 0)], SAND, f.n); T("STUCCO", [f.p(0, v1, -.5), f.p(L, v1, -.5), f.p(m, peak, -.5)], tint(SAND, .85), sc(f.n, -1))
    for a, b in (((-.35, v1 - .10), (m, peak)), ((m, peak), (L + .35, v1 - .10))): beam("METAL", f.p(a[0], a[1] + .09, -.25), f.p(b[0], b[1] + .09, -.25), .78, .16, BRAWN, True)
    for a, b in ((u0, u0 + .01), (u1 - .01, u1)): pass
    solid(f, 0, ops[0][0], v0, v1, -d - .2, 0); solid(f, ops[0][1], L, v0, v1, -d - .2, 0); solid(f, ops[0][0], ops[0][1], ops[0][3], v1, -d - .2, 0); return f


def safeway():
    a_ = FOOT["1S1E12DA-3500-B1"]; r = a_["ring"]; low = lowest(r); base = low - BURY; S0 = a_["surf"]; F = max(dem(*p) for p in r) + .08; ROOF = S0 + a_["avg"]; TOP = ROOF + .85; PEAK = S0 + a_["max"]; LOW = F + 5.3; C = F + 4.4
    Nw, W1, Wj, Ww, Sw, Es, Ej, Ew = (Wall(r[i], r[(i + 1) % 8]) for i in range(8)); x1, xs = r[0][0], r[4][0]; z0, z1 = r[0][1], r[5][1]; zn = lambda x: r[0][1] + (r[1][1] - r[0][1]) * (x1 - x) / (x1 - r[1][0])              # Powell runs at an angle
    EN = Ew.L - 9.6; E0, E1 = EN - 10.2, EN - .2; step = F + 3.6
    # --- east front, south to north: shop bays, gabled entrance, low wing at Powell
    bays = []; B = (E0 - 2.0) / 6
    for i in range(6): a, b = 1.4 + i * B + .6, 1.4 + (i + 1) * B - .6; bays.append((a, b, F + .02 if i else F + .5, F + 3.05, "store" if i else "win", 4))
    facade(Ew, base, F + 3.9, bays, "BRICK", WHITE, F, C, True, DARK, 0, E0); facade(Ew, F + 3.9, TOP, [], "STUCCO", SAND, F, C, False, u0=0, u1=EN + .1); facade(Ew, base, F + 3.9, [(E0 + 2.2, E1 - 2.2, F, F + 3.0, "open", 1)], "BRICK", WHITE, F, C, True, DARK, E0, EN + .1)
    nb = [(EN + 1.3, EN + 4.5, F + .02, F + 3.05, "store", 3), (EN + 5.4, EN + 8.6, F + .02, F + 3.05, "store", 3)]; facade(Ew, base, LOW, nb, "BRICK", WHITE, F, C, False, DARK, EN + .1); backed(Ew, nb, "MURAL", .8)
    part("Building"); Ew.b("CONC", 0, E0, F + 3.84, F + 4.02, 0, .10, OFFW, bottom=True); [pier(Ew, 1.4 + i * B, base, TOP - .9, .80, .30, base=F + .5, cap=SAND) for i in range(7)]; Ew.b("STUCCO", 0, EN, TOP - .62, TOP - .08, 0, .14, tint(SAND, .9), bottom=True); coping(Ew, 0, EN, TOP, ROOF, BRAWN); coping(Ew, EN, Ew.L - .3, LOW, LOW - .5, BRAWN); corbel(Ew, EN + .4, Ew.L, LOW - .38, WHITE, 3, .12, .04); [pier(Ew, u, base, LOW - .4, .7, .2, base=F + .5) for u in (EN + .6, Ew.L - .45)]
    for i in range(6): awning(Ew, 1.4 + i * B + .45, 1.4 + (i + 1) * B - .45, F + 3.72, F + 2.95, 1.25, BRAWN, valance=.18, step=1.1, ribs=False)
    for i in range(1, 6): k = i - 1; u = 1.4 + (i + .5) * B; part("Signs"); W = min(3.0, B - 1.1); hh = W * 210 / 413.3; Ew.b("PAINT", u - W / 2 - .06, u + W / 2 + .06, F + 4.55, F + 4.67 + hh, .0, .10, BRAWN, bottom=True); c_, r_ = k % 3, k // 3; S("DEPTS", Ew.r(u - W / 2, u + W / 2, F + 4.61, F + 4.61 + hh, .105), sub=(c_ / 3, (1 - r_) / 2, (c_ + 1) / 3, (2 - r_) / 2))
    g = gable_front(Ew, E0, E1, base, F + 7.9, PEAK, 1.5, [(2.3, 7.7, F, F + 3.3, "open", 1), (1.9, 8.1, F + 3.75, F + 4.95, "win", 6)], F); part("Interior"); g.q("*warm", .4, 9.6, F + 3.4, F + 5.3, -.7)
    part("Building"); flat("CEIL", g.p(0, 0, 0)[0] - 1.5, g.p(0, 0, -.1)[0], g.p(10, 0, 0)[2], g.p(0, 0, 0)[2], F + 3.34, WHITE, False); [pier(g, u, base, F + 5.3, 1.35, .22, base=F + 1.0, cap=SAND) for u in (.9, 9.1)]; g.b("CONC", 0, 10, F + 5.42, F + 5.58, 0, .12, OFFW, bottom=True); g.b("STUCCO", .2, 9.8, F + 5.58, F + 7.9, 0, .03, SAND)
    canopy(g, 1.4, 8.6, F + 3.28, F + 3.62, 2.3, BRAWN, lights=4, joists=8); board(g, "WORD", 5.0, F + 5.85, 1.48, .03, .24, "*sred"); part("Signs"); O = g.p(5.0, F + 8.25, .12); plate("EMBLEM", rrect(1.5, 1.5, .34, 4), O, g.u, UP, .22, ("PAINT", SRED), back=False); board(g, "ENTER", 5.0, F + 2.72, .36, -1.42, -1.34, "PAINT")
    dr = Wall(g.p(2.3, 0, -1.42)[::2], g.p(7.7, 0, -1.42)[::2]); part("Building"); doors(dr, 0, 2.6, F, F + 2.68, 2, ALU); doors(dr, 2.8, 5.4, F, F + 2.68, 2, ALU); dr.b("METAL", 2.6, 2.8, F, F + 3.0, -.19, -.02, ALU); mark("SILL", g.p(5.0, F, .02), (g.u, UP, g.n), (5.4, 1, 1)); stoop(g, 2.4, 7.6, F); part("Building"); flat("CONC", min(dr.p(0, 0, -.4)[0], dr.p(5, 0, -.4)[0]), g.p(0, 0)[0], g.p(7.7, 0)[2], g.p(2.3, 0)[2], F - .002, OFFW); mark("FLOOR", g.p(5.0, F - .152, -.85), AXES, (1.9, .3, 5.4))
    for u, s in ((2.3, 1), (7.7, -1)): skin("STUCCO", [g.p(u, F, 0), g.p(u, F, -1.5), g.p(u, F + 3.34, -1.5), g.p(u, F + 3.34, 0)], SAND, sc(g.u, s))
    # --- truck dock at the south-east corner
    gd = ground(Es, 3, .6) + .06; facade(Es, base, TOP, [(1.3, 4.9, gd + .9, gd + 4.0, "roll", 1)], "CMU", TAUPE, F, C, False); facade(Ej, base, TOP, [], "CMU", TAUPE, F, C, False); coping(Es, 0, Es.L, TOP, ROOF, BRAWN); part("Building"); Es.b("RUBBER", 1.0, 1.28, gd + .45, gd + .9, 0, .16, BLACK, bottom=True); Es.b("RUBBER", 4.92, 5.2, gd + .45, gd + .9, 0, .16, BLACK, bottom=True); canopy(Es, .8, 5.6, gd + 4.15, gd + 4.45, 1.6, BRAWN)
    # --- Powell front: brick piers on a concrete base, stucco above, high windows; the ground falls 2.4 m to Chavez
    M = 9; W_ = Nw.L / M; no = []
    for i in range(M):
        a, b = i * W_ + .9, (i + 1) * W_ - .9
        if i != M - 1: no.append((a, b, F + 1.05, F + 3.2, "win", 5))
    cut = W_ * 2; facade(Nw, base, LOW, no[:2], "BRICK", WHITE, F, C, False, DARK, 0, cut); facade(Nw, base, F + 3.9, no[2:], "BRICK", WHITE, F, C, False, DARK, cut); facade(Nw, F + 3.9, TOP, [], "STUCCO", SAND, F, C, False, u0=cut); backed(Nw, no, "MURAL")
    for i in range(M + 1): pier(Nw, min(max(i * W_, .42), Nw.L - .42), base, (LOW if i < 2 else TOP) - .9, .80, .24, base=F + .35, cap=SAND)
    part("Building"); Nw.b("CONC", 0, Nw.L, base, F + .25, 0, .10, OFFW); Nw.b("CONC", cut, Nw.L, F + 3.84, F + 4.02, 0, .10, OFFW, bottom=True); Nw.b("STUCCO", cut, Nw.L, TOP - .62, TOP - .08, 0, .14, tint(SAND, .9), bottom=True); coping(Nw, cut, Nw.L, TOP, ROOF, BRAWN); coping(Nw, 0, cut, LOW, LOW - .5, BRAWN); corbel(Nw, .8, cut - .4, LOW - .38, WHITE, 3, .12, .04)
    board(Nw, "WORD", Nw.L - 1.5 * W_, F + 4.75, 1.45, .02, .22, "*sred"); [awning(Nw, i * W_ + .7, (i + 1) * W_ - .7, F + 3.75, F + 3.1, 1.0, BRAWN, valance=.16, step=1.3, ribs=False) for i in range(2, M - 1)]
    lw = Wall(Nw.p(cut, 0)[::2], (Nw.p(cut, 0)[0], r[0][1] + 9.6)); part("Building"); up = Wall((lw.o[0], lw.p(lw.L, 0)[2]), (x1 - .2, lw.p(lw.L, 0)[2])); k_ = Wall((up.p(up.L, 0)[0], up.o[2]), (up.o[0], up.o[2])); kk = Wall((lw.o[0], up.o[2]), (lw.o[0], lw.o[2]))
    for w in (k_, kk): part("Building"); w.q("STUCCO", 0, w.L, LOW - .5, TOP, 0, SAND); coping(w, 0, w.L, TOP, ROOF, BRAWN); solid(w, 0, w.L, LOW - .5, TOP, -.2, 0)
    # --- Chavez side and rear: painted block with pilasters, blank shop windows and a wall sign
    Kw = [(3.0 + 7.2 * i, 7.4 + 7.2 * i, F + .9, F + 3.0, "win", 4) for i in range(4)]
    for w, ops in ((W1, [(2.4, 6.8, F + .9, F + 3.0, "win", 4)]), (Wj, []), (Ww, Kw)):
        facade(w, base, F + 3.9, ops, "BRICK", WHITE, F, C, False, DARK); backed(w, ops, "MURAL"); facade(w, F + 3.9, TOP, [], "STUCCO", SAND, F, C, False)
        if w is Wj: coping(w, 0, w.L, TOP, ROOF, BRAWN)
        else: part("Building"); w.b("CONC", 0, w.L, base, F + .1, 0, .10, OFFW); w.b("CONC", 0, w.L, F + 3.84, F + 4.02, 0, .10, OFFW, bottom=True); w.b("STUCCO", 0, w.L, TOP - .62, TOP - .08, 0, .14, tint(SAND, .9), bottom=True); coping(w, 0, w.L, TOP, ROOF, BRAWN)
    for i in range(7): pier(Ww, .5 + i * (Ww.L - 1) / 6, base, TOP - .9, .8, .24, base=F + .2, cap=SAND)
    board(Ww, "WORD", 12.2, F + 4.75, 1.45, .02, .22, "*sred"); facade(Sw, base, TOP, [(44.0, 45.1, ground(Sw, 44.5, .4) + .06, ground(Sw, 44.5, .4) + 2.25, "steel", 1), (8.0, 9.1, ground(Sw, 8.5, .4) + .06, ground(Sw, 8.5, .4) + 2.25, "steel", 1)], "CMU", TAUPE, F, C, False); coping(Sw, 0, Sw.L, TOP, ROOF, BRAWN)
    for i in range(10): pier(Sw, .5 + i * (Sw.L - 1) / 9, base, TOP - .6, .6, .16, "CMU", tint(TAUPE, .9))
    for u in (11.0, 26.1, 41.2, 56.3): downspout(Sw, u, ground(Sw, u) + .1, TOP - .7, TAUPE)
    # --- roof: the outline is skewed, so the deck is one polygon; plant where the ortho shows it
    part("Roof"); xc = lw.o[0]; zl = up.o[2]; zj = r[2][1] + .2; xe = r[7][0] - .2
    for P in ([(xc, zn(xc) + .25), (r[1][0] + .25, r[1][1] + .25), (r[2][0] + .25, zj), (xc, zj)], [(xc, zj), (r[3][0] + .25, zj), (xs + .25, r[4][1] - .2), (xc, z1 - .3)],
              [(xc, zl), (x1 - .25, zl), (xe, r[7][1]), (xe, z1 - .3), (xc, z1 - .3)], [(xe, r[7][1] + .2), (r[6][0] - .25, r[6][1] + .2), (r[5][0] - .25, z1 - .3), (xe, z1 - .3)]): T("ROOF", [(x, ROOF, z) for x, z in P], WHITE, UP)        # main roof follows both jogs
    T("ROOF", [(xc, LOW - .5, zl), (x1 - .25, LOW - .5, zl), (x1 - .25, LOW - .5, z0 + .25), (xc, LOW - .5, zn(xc) + .25)], WHITE, UP)
    mark("FLOOR", ((xs + x1) / 2, ROOF - .125, (zl + z1) / 2), AXES, (x1 - xs - .5, .25, z1 - zl)); mark("FLOOR", ((xs + xc) / 2, ROOF - .125, (r[1][1] + zl) / 2), AXES, (xc - xs - .5, .25, zl - r[1][1])); mark("FLOOR", ((xc + x1) / 2, LOW - .625, (z0 + zl) / 2), AXES, (x1 - xc, .25, zl - z0))
    rack(5.6, 8.8, 1524.7, 1533.2, ROOF, 2, 5); rack(11.3, 14.5, 1526.0, 1533.2, ROOF, 2, 4); part("Roof"); box("METAL", (9.9, ROOF + 1.45, 1536.1), (12.6, 2.3, 3.4), OFFW); box("METAL", (9.9, ROOF + .15, 1536.1), (12.2, .30, 3.0), CHAR); mark("PROP", (9.9, ROOF + 1.3, 1536.1), AXES, (12.6, 2.6, 3.4)); [S("GRILLE", [(5.0 + 2.6 * k, ROOF + .7, 1537.805), (6.8 + 2.6 * k, ROOF + .7, 1537.805), (6.8 + 2.6 * k, ROOF + 2.2, 1537.805), (5.0 + 2.6 * k, ROOF + 2.2, 1537.805)]) for k in range(4)]
    hvac(22.7, 1525.6, ROOF, 3.0, 7.2, 1.7); rack(21.3, 24.1, 1529.6, 1532.6, ROOF, 2, 2, 1.6)
    for x, z, k in ((-1.0, 1516.2, 2.6), (4.4, 1505.4, 1.4), (4.0, 1508.4, 1.5), (12.6, 1504.1, 1.5), (-2.2, 1543.0, 1.7), (25.4, 1547.8, 1.5), (53.6, 1535.4, 1.9)): hvac(x, z, ROOF, k, k * .7, .7)
    roof_vents([(x, z) for x in (-4.4, -3.9) for z in (1505.0, 1511.0, 1514.0, 1517.0, 1520.5, 1538.0, 1541.0)] + [(37.4, 1547.0), (14.8, 1520.6), (46.0, 1520.0)], ROOF); duct([(25.0, 1536), (34.0, 1536)], ROOF, .5)
    for w, a, b in ((Wall((xs + .9, 1505.4), (xs + .9, 1526.0)), 0, 20.6), (Wall((xs + .6, 1548.0), (xs + 15.0, 1547.4)), 0, 14.4)): part("Roof"); w.b("SEAM", a, b, ROOF, ROOF + 1.4, 0, .12, OFFW, back=True)                                                     # plant screens
    # --- apron, carts, corral, bollards, seasonal displays
    wk = Wall(Ew.p(0, 0)[::2], Ew.p(Ew.L, 0)[::2]); walk(wk, 0, E0 - .1, 0, 3.9); walk(wk, E0 - .1, E1 + .1, 1.52, 5.2); walk(wk, E1 + .1, wk.L, 0, 3.9); y = lambda u, d: ground(Ew, u, d) + LOT + .02; e = lambda u, d: Ew.p(u, 0, d)[::2]
    for u, n in ((E0 - 2.0, 6), (E0 - 4.2, 5)): carts(*e(u, 1.35), y(u, 1.3), 0, n, SRED)
    corral(*e(E0 - 3.2, 1.5), y(E0 - 3, 1.5), math.pi / 2, 1.8, 5.6, GALV, None); corral(*e(8.0, 8.2), y(8, 8.2), math.pi, 5.0, 1.9, SRED, "CARTS"); carts(*e(7.5, 7.4), y(8, 8), math.pi, 4, SRED)
    for k in range(7): u = E0 + 1.1 + 1.3 * k; bollard(*e(u, 4.9), y(u, 4.9), SRED)
    for u, k in ((E0 - 7.4, 0), (E0 - 10.6, 4)): produce_table(*e(u, 1.3), y(u, 1.3), 2.4, "z", k, True)
    flower_stand(Ew, E0 - 15.4, 3.1, y(E0 - 14, .6)); [planter(*e(u, 3.1), y(u, 3.1), TAUPE) for u in (E0 - .9, E1 + .9, 3.0)]; domes(Ew, E0 + 2.7, E1 - 2.7, 4.3, F); aframe(*e(E1 + .2, 3.6), y(E1, 3.6), math.pi / 2 - .35); part("Props"); trash_can(*e(E1 + 1.6, .6), y(E1 + 1, .6), TAUPE); [bike_rack(*e(EN + 3.2 + 1.3 * k, 1.5), y(EN + 4, 1.5), 0) for k in range(4)]
    part("Props"); q = Ew.p(E0 - 17.6, 0, .55); box("PAINT", (q[0], y(E0 - 17, .5) + 1.0, q[2]), (.9, 2.0, 1.5), OFFW); S("COOLER", [(q[0] + .455, y(E0 - 17, .5) + .2, q[2] + .7), (q[0] + .455, y(E0 - 17, .5) + .2, q[2] - .7), (q[0] + .455, y(E0 - 17, .5) + 1.7, q[2] - .7), (q[0] + .455, y(E0 - 17, .5) + 1.7, q[2] + .7)], sub=(0, 0, 1 / 3, 1)); mark("PROP", (q[0], y(E0 - 17, .5) + 1, q[2]), AXES, (.9, 2.0, 1.5))
    # --- inside: a broad bay behind the glass, checkouts parallel to it, aisles and the pharmacy beyond
    X1 = Ew.p(0, 0)[0] - T_W - .02; X0, Z0, Z1 = X1 - 21.0, Ew.p(EN, 0)[2] + .2, Ew.p(1.0, 0)[2]; room(X0, X1, Z0, Z1, F, C, [(X1 - d, Z0 + 3.2 + 6.4 * k) for d in (4, 10, 16) for k in range(7)]); bk = Wall((X0, Z1), (X0, Z0)); bk.q("INWALL", 0, bk.L, F, C); mark("BOX", (X0 - .1, (F + C) / 2, (Z0 + Z1) / 2), AXES, (.2, C - F, Z1 - Z0)); sn, ss = Wall((X0, Z0), (X1, Z0)), Wall((X1, Z1), (X0, Z1)); sn.q("INWALL", 0, sn.L, F, C); ss.q("INWALL", 0, ss.L, F, C); bk.b("*sred", 0, bk.L, F + 3.15, F + 3.35, 0, .05)
    coolers(bk, 2, 16, F, .8); coolers(bk, 31, 12, F, .8); service_case(bk, 17, 29, F); dept_signs(bk, ((4, 8.4), (1, 20.0), (3, 26.0), (5, 35.8)), F + 3.45, .8); service_case(sn, 6, 14, F, "SHELF"); dept_signs(sn, ((0, 10.0),), F + 3.1, .8)
    for i in range(6): checkout(X1 - 5.4, Z0 + 12.5 + 3.0 * i, F, i, SRED, math.pi / 2)
    for i in range(7): gondola(X1 - 13.0, Z0 + 9.5 + 4.2 * i, 7.0, "x", F, 1.7)
    for i in range(3): produce_table(X1 - 3.4, Z0 + 32.2 + 3.1 * i, F, 2.4, "z", 2 * i)
    for reg, i in (("POST0", 1), ("POST1", 2), ("POST2", 3), ("POST3", 4), ("POST1", 5)): poster(Ew, reg, 1.4 + (i + .25) * B, F + 1.0, .9)
    return {"walls": (r[4][0], r[6][0], z0, z1), "ring": r, "base": low, "roof": PEAK}


BUILD = {"nsm": new_seasons, "wfm": whole_foods, "swy": safeway}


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
def words(s, f, t, x, y, w, h, col, em=0.0, fit=True, **k):
    s.paint(s.text(f, t, x, y, w, h, fit=fit, **k), col, em)


def leaf(s, x, y, r, ang, col, em=0.0):
    """Pointed leaf from x, y along ang (radians, y up)."""
    c, k = math.cos(ang), math.sin(ang); P = [(t, .30 * math.sin(math.pi * t ** .8)) for t in np.linspace(0, 1, 9)]; P += [(t, -w) for t, w in P[::-1]]; s.paint(fill((s.ht, s.w), [np.array([(x + r * (t * c - w * k), y - r * (t * k + w * c)) for t, w in P])]), col, em)


def frame(s, col, w, em=0.0):
    s.rect(0, 0, s.w, w, col, em); s.rect(0, s.ht - w, s.w, w, col, em); s.rect(0, 0, w, s.ht, col, em); s.rect(s.w - w, 0, w, s.ht, col, em)


def brand_nsm(s):
    lime, blk, wht, org = (176, 196, 64), (34, 33, 30), (246, 246, 238), (232, 84, 40)
    s.use("NEW"); s.rect(0, 0, s.w, s.ht, lime, .55); words(s, "slab", "NEW", 34, 44, 332, 152, blk, 0, False)
    s.use("SEASONS"); s.rect(0, 0, s.w, s.ht, blk, .05); words(s, "slab", "SEASONS", 36, 44, 748, 152, lime, .80, False)
    s.use("MARKET"); s.rect(0, 0, s.w, s.ht, lime, .55); words(s, "slab", "MARKET", 46, 42, 468, 92, blk, 0, False, track=.14)
    s.use("DECAL"); s.rect(0, 0, s.w, s.ht, (32, 32, 30)); y = 18
    for t, h, c in (("PLEASE USE", 30, wht), ("A BASKET OR", 30, wht), ("CART WHILE", 30, lime), ("SHOPPING.", 30, lime), ("", 22, wht), ("SHOPPING WITH", 24, wht), ("PERSONAL", 30, lime), ("REUSABLES?", 30, lime), ("SHOP FIRST,", 22, wht), ("THEN FILL THEM", 22, wht), ("AFTER CHECKOUT", 22, wht)):
        if t: words(s, "sans", t, 16, y, 236, h, c, .15)
        y += h + 7
    s.use("AFRAME"); s.rect(0, 0, 320, 480, (246, 246, 240)); s.rect(14, 14, 292, 452, (30, 30, 30)); s.rect(14, 14, 292, 96, org); words(s, "sans", "IT'S NEW!", 34, 34, 252, 56, wht); words(s, "black", "PIZZA", 30, 134, 260, 92, wht); s.paint(s.disc(160, 318, 84), (222, 160, 76)); s.paint(s.disc(160, 318, 71), (238, 196, 84))
    for a in range(9): s.paint(s.disc(160 + 46 * math.cos(a * 2.4) * (.4 + .07 * a), 318 + 46 * math.sin(a * 2.4) * (.4 + .07 * a), 11), (186, 44, 34))
    words(s, "sans", "BY THE SLICE", 46, 420, 228, 30, lime)
    s.use("PARKING"); s.rect(0, 0, 256, 560, blk, .1); frame(s, lime, 10, .5); s.paint(s.disc(128, 124, 88), lime, .6); words(s, "black", "P", 84, 66, 88, 116, blk); y = 240
    for t, h in (("CUSTOMER", 36), ("PARKING", 46), ("ON THE", 30), ("ROOF", 62)): words(s, "sans", t, 26, y, 204, h, wht, .6); y += h + 22
    s.line(128, 540, 128, 490, 10, lime, .6); s.line(128, 486, 106, 508, 10, lime, .6); s.line(128, 486, 150, 508, 10, lime, .6)
    s.use("CLEAR"); s.rect(0, 0, s.w, s.ht, (246, 206, 50), .2)
    for k in range(-2, 9): [s.line(x0 + k * 22, 110, x0 + k * 22 + 24, 0, 9, (24, 24, 26)) for x0 in (0, 640)]
    s.rect(150, 0, 500, 110, (246, 206, 50), .2); words(s, "sans", "CLEARANCE 7'-0\"", 176, 30, 448, 52, (24, 24, 26))
    s.use("CAFE"); s.rect(0, 0, s.w, s.ht, blk, .05); frame(s, lime, 6, .4); words(s, "slab", "CAFE  +  DELI  +  PIZZA", 34, 36, 732, 58, lime, .75)
    s.use("FASCIA"); s.rect(0, 0, 64, 64, lime, .5)


def brand_wfm(s):
    grn, dk, wht, crm, lf = (0, 104, 74), (0, 70, 50), (250, 250, 244), (240, 234, 210), (126, 178, 66)
    def wordmark(x, y, w, h, col, em): words(s, "display", "WHOLE FOODS", x, y, w, h * .62, col, em, True, track=.03); words(s, "display", "MARKET", x + w * .22, y + h * .70, w * .56, h * .30, col, em, True, track=.22)
    s.use("WORD"); s.rect(0, 0, s.w, s.ht, dk, .45); words(s, "display", "WHOLE FOODS MARKET", 40, 34, 1420, 142, wht, 1.0, True, track=.03)
    s.use("DISC"); s.rect(0, 0, 512, 512, dk, .4); s.paint(s.disc(256, 256, 244), wht, .8); s.paint(s.disc(256, 256, 230), grn, .6); wordmark(56, 190, 400, 130, wht, 1.0); leaf(s, 250, 172, 90, .9, lf, .8)
    s.use("BLADE"); W, H = s.w, s.ht; s.rect(0, 0, W, H, dk, .45); frame(s, crm, 8, .7); leaf(s, 80, 116, 92, .95, lf, .9); leaf(s, 92, 116, 60, 2.1, lf, .9); y = 132
    for t, h in (("WHOLE", 52), ("FOODS", 52)):
        for ch in t: words(s, "display", ch, 62, y, 100, h - 4, wht, 1.0); y += h + 4
        y += 14
    words(s, "display", "MARKET", 26, y + 2, 172, 34, lf, 1.0, True, track=.04)
    s.use("VALANCE"); s.rect(0, 0, s.w, s.ht, (40, 104, 88)); words(s, "display", "ORGANIC PRODUCE  -  BAKERY  -  FLOWERS  -  COFFEE", 20, 22, 940, 46, crm, .15)
    s.use("ENTRY"); s.rect(0, 0, s.w, s.ht, dk, .45); words(s, "display", "WHOLE FOODS MARKET", 60, 30, 860, 72, wht, 1.0, True, track=.06)
    s.use("AFRAME"); s.rect(0, 0, 320, 480, (34, 44, 40)); frame(s, (196, 150, 96), 14); words(s, "casual", "fresh today", 34, 36, 252, 52, crm); y = 120
    for t, c in (("local berries", (240, 120, 130)), ("crisp apples", (230, 200, 90)), ("sweet corn", (244, 214, 80)), ("dahlias", (226, 130, 200))): words(s, "casual", t, 40, y, 240, 44, c); y += 66
    leaf(s, 120, 440, 84, .3, lf); leaf(s, 200, 440, 60, 2.5, lf)
    s.use("PARKING"); s.rect(0, 0, 256, 400, dk, .2); frame(s, wht, 8, .3); s.paint(s.disc(128, 110, 76), wht, .5); words(s, "black", "P", 90, 60, 76, 100, dk); [words(s, "sans", t, 24, 214 + 52 * k, 208, 32, wht, .5) for k, t in enumerate(("CUSTOMER", "PARKING", "ONLY"))]
    s.use("MURAL"); W, H = s.w, s.ht; grad(s, (244, 206, 128), (206, 226, 196), .30); s.paint(s.disc(560, 110, 60), (250, 236, 170), .5); G = np.random.default_rng(3)                  # painted market-garden panel behind the NE 28th windows
    for k in range(5): s.paint(s.disc(90 + 150 * k, 300, 150, 90), ((112, 150, 92), (136, 170, 96))[k % 2], .22)
    for k in range(9): s.line(W / 2 + (k - 4) * 26, 232, W / 2 + (k - 4) * 150, H, 15, (92, 66, 44), .15); s.line(W / 2 + (k - 3.5) * 26, 240, W / 2 + (k - 3.5) * 150, H, 9, (88, 150, 64), .25)
    for k in range(60): s.paint(s.disc(G.uniform(0, W), G.uniform(300, H), 8), [(206, 50, 44), (240, 150, 40), (236, 206, 70)][k % 3], .3)
    s.use("FASCIA"); s.rect(0, 0, 64, 64, dk, .5)


def brand_swy(s):
    red, wht, snd, dk = (222, 28, 40), (250, 250, 248), (238, 228, 206), (110, 30, 30)
    def emblem(cx, cy, r, bg):                          # rounded red shield with the white S-shaped stream
        s.paint(fill((s.ht, s.w), [np.array([(cx + a, cy - b) for a, b in rrect(2 * r, 2 * r, r * .46, 7)])]), red, .85); T_ = np.linspace(0, 1, 46); X = cx + r * .58 * np.sin(2 * np.pi * T_) * (1 - .15 * T_); Y = cy - r * .74 + 1.48 * r * T_
        for a, b, c, d in zip(X, Y, X[1:], Y[1:]): s.line(a, b, c, d, r * .30, wht, 1.0)
    s.use("WORD"); s.rect(0, 0, s.w, s.ht, snd, .40); emblem(132, 130, 96, snd); words(s, "heavy", "SAFEWAY", 262, 44, 944, 172, red, .95, False, track=.03)
    s.use("EMBLEM"); s.rect(0, 0, 400, 400, red, .85); emblem(200, 200, 199, red)
    s.use("DEPTS"); W, H = s.w / 3, s.ht / 2
    for k, t in enumerate(("PHARMACY", "DELI", "BAKERY", "FLORAL", "PRODUCE", "COFFEE")): x, y = (k % 3) * W, (k // 3) * H; s.rect(x, y, W, H, (250, 246, 234), .45); s.rect(x, y + H - 34, W, 34, red, .6); words(s, "heavy", t, x + 30, y + 44, W - 60, 92, dk if k else red, .35)
    s.use("AFRAME"); s.rect(0, 0, 320, 480, red); s.rect(16, 16, 288, 448, (252, 250, 244)); words(s, "heavy", "CLUB", 50, 40, 220, 62, red); words(s, "heavy", "PRICE", 50, 112, 220, 62, red); s.rect(16, 196, 288, 160, (250, 214, 50)); words(s, "black", "2 / $5", 36, 224, 248, 104, (30, 30, 32)); words(s, "sans", "STRAWBERRIES", 42, 384, 236, 32, (40, 40, 44)); words(s, "sans", "1 LB. WITH CARD", 70, 428, 180, 20, (90, 90, 96))
    s.use("CARTS"); s.rect(0, 0, s.w, s.ht, red, .1); frame(s, wht, 7, .1); words(s, "heavy", "CART RETURN", 30, 30, 340, 50, wht, .2); words(s, "sans", "THANK YOU", 110, 98, 180, 28, wht, .2)
    s.use("ENTER"); s.rect(0, 0, s.w, s.ht, (30, 30, 34), .1); words(s, "heavy", "WELCOME", 40, 28, 320, 64, wht, .8)
    s.use("MURAL"); W, H = s.w, s.ht; grad(s, (250, 238, 208), (238, 216, 176), .30); s.rect(0, H - 54, W, 54, red, .5); words(s, "heavy", "FRESH EVERY DAY", 40, H - 42, W - 80, 30, wht, .6)
    for x, y, q, c in ((90, 150, 52, (206, 46, 40)), (176, 166, 44, (240, 150, 40)), (250, 140, 56, (120, 160, 60)), (326, 168, 42, (236, 206, 70)), (140, 196, 34, (130, 40, 70)), (292, 200, 30, (206, 46, 40))): s.paint_at(s.disc, x, y, q, q, c, .3); leaf(s, x, y - q + 4, 34, .8, (90, 140, 60), .25)
    s.use("FASCIA"); s.rect(0, 0, 64, 64, red, .6)


def grad(s, c0, c1, em=0.0):
    t = np.linspace(0, 1, s.ht)[:, None, None]; s.A[:] = (np.array(c0) * (1 - t) + np.array(c1) * t) / 255; s.M[:] = s.A * em


def ball(s, x, y, r, col, em=.12):
    """Shaded fruit: dark rim, body, highlight. Painted in a small window, the sheets hold thousands."""
    a, b, c, d = max(0, int(x - r - 2)), max(0, int(y - r - 2)), min(s.w, int(x + r + 3)), min(s.ht, int(y + r + 3))
    if c <= a or d <= b: return
    yy, xx = np.mgrid[b:d, a:c] + .5; q = np.hypot(xx - x, yy - y) / r; m = np.clip((1 - q) * r + .5, 0, 1)[..., None]; l = np.clip(1.08 - .55 * q ** 2 - .22 * ((yy - y) / r), .25, 1.25)[..., None]; hi = np.clip(1 - np.hypot(xx - x + r * .32, yy - y + r * .36) / (r * .30), 0, 1)[..., None] * .45; k = (slice(b, d), slice(a, c))
    v = np.clip(np.array(col, float) / 255 * l + hi, 0, 1); s.A[k] = s.A[k] * (1 - m) + v * m; s.M[k] = s.M[k] * (1 - m) + v * em * m; s.H[k] = np.where(m[..., 0] > .5, np.clip(1 - q ** 2, 0, 1), s.H[k])


def tex_signage(key):
    s = Sheet(); G = np.random.default_rng(76); {"nsm": brand_nsm, "wfm": brand_wfm, "swy": brand_swy}[key](s); pick = lambda c: c[int(G.integers(len(c)))]
    # --- produce beds: eight sections, heaped fruit drawn back to front
    s.use("PRODUCE"); W, H = s.w / CROPS, s.ht; s.rect(0, 0, s.w, H, (52, 44, 34)); kinds = ((12, ((240, 140, 30), (246, 156, 44))), (11, ((190, 36, 40), (206, 60, 44), (214, 150, 60))), (10, ((246, 216, 60), (238, 206, 48))), (0, ((60, 120, 50), (88, 150, 64), (46, 96, 44))), (11, ((206, 46, 34), (220, 64, 40))), (11, ((70, 92, 44), (54, 74, 36))), (12, ((226, 50, 40), (246, 190, 40), (80, 150, 52))), (6, ((60, 60, 120), (176, 30, 56), (44, 48, 100))))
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
    s.use("BREAD"); s.rect(0, 0, s.w, s.ht, (120, 84, 52), .25)
    for r in range(3):
        for k in range(12):
            x, y = 24 + k * 43 + 10 * (r % 2), 40 + r * 84; c = ((206, 140, 70), (222, 166, 92), (176, 108, 54), (236, 196, 132))[int(G.integers(4))]; s.paint_at(s.disc, x, y, 19, 30 if r != 1 else 19, c, .30)
            for q in (-9, 0, 9): s.line(x - 8, y + q - 3, x + 8, y + q + 3, 2.4, tuple(min(255, int(v * 1.2)) for v in c), .30)
        s.rect(0, 78 + r * 84, s.w, 6, (230, 226, 216), .5)
    # --- price cards, doors, tills, menus, lane numbers
    acc = {"nsm": ((176, 196, 64), (34, 33, 30), (232, 84, 40), (60, 110, 70)), "wfm": ((0, 104, 74), (240, 234, 210), (126, 178, 66), (190, 84, 46)), "swy": ((222, 28, 40), (250, 214, 50), (222, 28, 40), (40, 96, 170))}[key]
    for i, (t1, t2, t3) in enumerate((("ORGANIC", "$2.99", "HONEYCRISP / LB"), ("LOCAL", "3/$5", "AVOCADOS"), ("FRESH", "SOUP", "MADE EVERY DAY"), ("OREGON", "GROWN", "BERRIES & GREENS"))):
        s.use(f"POST{i}"); bg = acc[i]; ink = (30, 30, 30) if sum(bg) > 400 else (252, 250, 242); s.rect(0, 0, 256, 320, (248, 246, 238), .2); s.rect(10, 10, 236, 300, bg, .25); words(s, "sans", t1, 30, 28, 196, 40, ink, .3); words(s, "black", t2, 24, 90, 208, 96, ink, .35); s.rect(24, 212, 208, 3, ink, .25); words(s, "sans", t3, 28, 232, 200, 34, ink, .3)
    s.use("HOURS"); s.rect(0, 0, 192, 192, (246, 246, 244), .1); words(s, "sans", "OPEN", 24, 16, 144, 40, acc[0] if key != "nsm" else (70, 90, 20), .1); words(s, "sans", "EVERY DAY", 20, 76, 152, 26, (40, 40, 46)); [s.rect(26, 122 + 16 * k, 140 - 30 * (k % 2), 6, (90, 92, 100)) for k in range(4)]
    s.use("ADA"); s.rect(0, 0, 192, 192, (26, 84, 180)); wht = (240, 242, 244); s.paint(s.disc(87, 39, 13), wht); s.paint(np.clip(s.disc(92, 120, 45) - s.disc(92, 120, 35), 0, 1) * (np.mgrid[0:192, 0:192][1] < 126), wht); [s.line(*[q * .75 for q in p], wht) for p in ((118, 74, 122, 138, 15), (121, 104, 160, 104, 11), (122, 138, 166, 138, 15), (166, 138, 186, 192, 15), (186, 192, 208, 186, 12))]
    s.use("GRILLE"); k = np.arange(192) % 12; s.A[:] = (np.where(k < 7, .58 + .03 * k, .10)[:, None] * np.ones((1, 192)))[..., None]; s.H[:] = np.where(k < 7, k / 7, 0)[:, None]; yy, xx = np.mgrid[0:192, 0:192]; b = np.minimum(np.minimum(xx, yy), 191 - np.maximum(xx, yy)) < 8; s.A[b] = .62; s.H[b] = .9
    s.use("ROLLUP"); k = np.arange(s.ht) % 20; v = np.where(k < 17, .74 + .006 * k, .42)[:, None]; s.A[:] = (v * np.ones((1, s.w)))[..., None] * np.array([.97, .98, 1.0]); s.H[:] = np.sin(np.pi * k / 20)[:, None]; s.R[:] = .5; [s.rect(x, 250, 34, 12, (70, 72, 76)) for x in (60, 354)]; s.rect(0, 304, s.w, 16, (40, 40, 42))
    s.use("TILL"); s.rect(0, 0, 192, 128, (24, 30, 40), .3); s.rect(6, 6, 110, 116, (238, 242, 246), .7); [s.rect(14, 16 + 14 * k, 60 + 9 * (k % 4), 6, (90, 100, 120), .4) for k in range(7)]; s.rect(122, 6, 64, 54, acc[0], .7); s.rect(122, 66, 64, 56, (70, 150, 220), .7)
    s.use("MENU"); s.rect(0, 0, 384, 128, (36, 40, 38), .12); [words(s, "casual", t, 14 + 126 * k, 12, 108, 26, c, .6) for k, (t, c) in enumerate((("deli", (250, 214, 100)), ("bakery", (246, 160, 120)), ("coffee", (160, 220, 170))))]; [s.rect(16 + 126 * k, 50 + 15 * j, 62 + 11 * ((j + k) % 3), 5, (226, 226, 216), .5) for k in range(3) for j in range(5)]; [s.rect(106 + 126 * k, 50 + 15 * j, 15, 5, (250, 214, 100), .5) for k in range(3) for j in range(5)]
    s.use("NUM"); lc = {"nsm": (176, 196, 64), "wfm": (0, 120, 84), "swy": (222, 28, 40)}[key]
    for k in range(8): s.rect(k * 64, 0, 64, 64, lc, .7); words(s, "black", str(k + 1), k * 64 + 12, 9, 40, 46, (26, 26, 26) if key == "nsm" else (252, 252, 252), .9 if key != "nsm" else 0)
    s.use("DEPT"); W = s.w / 6; bg, fg = {"nsm": ((36, 35, 32), (190, 210, 78)), "wfm": ((0, 84, 60), (246, 242, 224)), "swy": ((250, 246, 234), (206, 26, 38))}[key]; s.rect(0, 0, s.w, s.ht, bg, .35)
    for k, t in enumerate(("PHARMACY" if key == "swy" else "PRODUCE", "BAKERY", "DAIRY", "DELI", "MEAT", "FROZEN")): words(s, "slab" if key == "nsm" else "display" if key == "wfm" else "heavy", t, k * W + 14, 30, W - 28, 60, fg, .8)
    s.use("FAN"); s.rect(0, 0, 184, 184, (150, 153, 156)); s.paint(s.disc(92, 92, 86), (34, 36, 40)); [s.line(92, 92, 92 + 74 * math.cos(a), 92 + 74 * math.sin(a), 24, (96, 100, 106)) for a in (0, 1.257, 2.513, 3.77, 5.027)]; [s.paint(np.clip(s.disc(92, 92, r) - s.disc(92, 92, r - 3), 0, 1), (190, 194, 198)) for r in range(22, 90, 12)]; s.paint(s.disc(92, 92, 15), (150, 154, 160)); s.R[:] = .5
    s.use("CRATES"); s.rect(0, 0, s.w, s.ht, (52, 38, 26))
    for i in range(5):
        for j in range(2):
            x, y = 4 + i * 127, 4 + j * 91; c = G.uniform(.86, 1.06); [s.rect(x, y + 29 * k, 121, 25, tuple(np.array((196, 150, 98)) * c * (1 - .07 * (k % 2)))) for k in range(3)]; [s.rect(x + q, y, 9, 84, tuple(np.array((168, 124, 78)) * c)) for q in (0, 112)]; lb = (acc[0], (200, 60, 40), (60, 120, 60), (236, 180, 50), (50, 90, 150))[(i + 2 * j) % 5]; s.rect(x + 26, y + 20, 70, 42, (246, 238, 216)); s.rect(x + 29, y + 23, 64, 14, lb); s.paint_at(s.disc, x + 61, y + 50, 11, 8, lb, 0)
    s.use("WIRE"); s.rect(0, 0, 192, 184, (64, 66, 70)); [s.rect(x, 0, 5, 184, (214, 218, 222), z=.9) for x in range(0, 192, 16)]; [s.rect(0, y, 192, 5, (224, 228, 232), z=1) for y in range(0, 184, 20)]; s.R[:] = .35
    for n, i in SWATCH.items():
        c, e = {"white": ((255, 253, 248), .85), "led": ((244, 249, 255), 1.0), "warm": ((255, 222, 164), .95), "red": ((230, 36, 38), .7), "lime": ((176, 196, 64), .65), "dkgreen": ((0, 70, 50), .45), "cream": ((246, 232, 198), .45), "yellow": ((252, 208, 22), .62), "green": ((0, 120, 84), .7), "ice": ((190, 226, 246), .55), "amber": ((255, 176, 80), .8), "black": ((10, 10, 12), 0),
                "sred": ((214, 28, 40), .60), "navy": ((20, 44, 104), .2), "dusk": ((70, 66, 62), .1), "offwhite": ((238, 239, 240), .10)}[n]
        k = (slice(1984, 2048), slice(i * 64, i * 64 + 64)); s.a[k] = np.array(c) / 255; s.e[k] = s.a[k] * e; s.r[k] = .42; s.h[k] = .5
    return s.a, normal_from(s.h, 2.0), np.dstack([np.ones((N, N)), s.r, np.zeros((N, N))]), s.e


def leaf_fast(s, x, y, r, col):
    """Small random-looking leaf: an ellipse with a light midrib."""
    a = (x * 12.9 + y * 7.3) % math.pi; c, k = math.cos(a), math.sin(a); x0, y0, x1, y1 = max(0, int(x - r)), max(0, int(y - r)), min(s.w, int(x + r + 1)), min(s.ht, int(y + r + 1))
    if x1 <= x0 or y1 <= y0: return
    yy, xx = np.mgrid[y0:y1, x0:x1] + .5; u, v = (xx - x) * c + (yy - y) * k, (yy - y) * c - (xx - x) * k; q = np.hypot(u / r, v / (r * .45)); m = np.clip((1 - q) * r * .45 + .5, 0, 1)[..., None]; l = (1.05 - .35 * q + .25 * (np.abs(v) < .9))[..., None]; w = (slice(y0, y1), slice(x0, x1)); z = np.clip(np.array(col, float) / 255 * l, 0, 1)
    s.A[w] = s.A[w] * (1 - m) + z * m; s.M[w] = s.M[w] * (1 - m) + z * .10 * m; s.H[w] = np.where(m[..., 0] > .5, np.clip(1 - q, 0, 1), s.H[w])


# ------------------------------------------------------------------------------------------------ trim sheet
def band_texture(k, h, hm, wm):
    """albedo, height, roughness, metal, emission share for one trim band."""
    w = N; n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, w, hm, wm, b, lo, hi, 700 + 17 * s + len(k) * 7 + ord(k[0])); fine = n(.3, 25, s=1); mid = n(1.2, .5, s=2); y, x = np.mgrid[0:h, 0:w]; one = np.ones((h, w)); met = 0.0
    if k == "BRICK":                                   # red-brown blend with dark headers, colours read off the New Seasons photograph; 56 courses
        j, r1, r2, e = bond(h, w, 56, 48, .5, 2.4, 2.4, 31); a = ramp(r1, (90, 60, 45), (120, 79, 57), (136, 91, 65), (146, 101, 73), (106, 69, 51)) * np.where(r2 > .90, .66, 1)[..., None] * (.84 + .24 * fine + .10 * (mid - .5))[..., None]; return a * (1 - j[..., None]) + np.array([.50, .45, .40]) * (.9 + .2 * fine)[..., None] * j[..., None], np.clip(e / 3, 0, 1) * .8 + .25 * fine, .86 * one, met
    if k == "STUCCO": return np.array([.94, .93, .91]) * (.90 + .12 * fine + .10 * (mid - .5))[..., None], fine, .90 * one, met
    if k == "CMU":                                     # split-face block, running bond
        j, r1, r2, e = bond(h, w, 18, 32, .5, 3, 3, 21); rough = n(.9, 4, 60, 3); a = (.86 + .05 * r1 + .22 * (rough - .5) + .06 * (fine - .5)) * (1 - .30 * j); return a[..., None] * np.array([1, .99, .97]), np.clip(e / 3.5, 0, 1) * .7 + .6 * rough, .88 * one, met
    if k == "CEDAR":                                   # 24 boards of 15 cm, tight grain, butt joints
        b = y * 24 // h; r_ = np.random.default_rng(8); L = r_.uniform(.05, .95, 24)[b]; seg = ((x / w * 4 + L) % 4).astype(int); tone = r_.random((24, 5))[b, seg]; gr = noise(h, w, hm * 14, wm * .7, 1.0, .4, seed=45); kn = np.clip((n(1.0, 1.2, 5, 9) - .82) * 7, 0, 1); ed = y % (h / 24); g = np.clip(2.6 - np.minimum(ed, h / 24 - ed), 0, 1); f = (x / w * 4 + L) % 1 * w / 4; g = np.maximum(g, np.clip(1.6 - np.minimum(f, w / 4 - f), 0, 1))
        a = ramp(.15 + .6 * tone + .7 * (gr - .5), (126, 72, 40), (168, 104, 60), (194, 130, 80), (212, 154, 102)) * (.92 + .12 * fine)[..., None] * (1 - .5 * kn)[..., None] * (1 - .62 * g)[..., None]; return a, .5 + .35 * gr - .6 * g, .62 + .15 * gr, met
    if k == "SEAM": p = x % (w / 32); d = np.minimum(p, w / 32 - p); rib = np.clip(1 - d / 5, 0, 1); a = .90 * (.90 + .12 * mid) * (1 - .28 * np.clip(1 - np.abs(d - 6) / 2, 0, 1)) + .05 * rib; return np.dstack([a] * 3), rib, .38 + .12 * mid, .55           # standing seams every 40 cm
    if k == "CONC": a = .74 + .16 * (mid - .5) + .14 * (fine - .5) - .10 * np.clip(n(1.5, .4, 4, 7) - .55, 0, 1); return np.dstack([a, a * .985, a * .95]), .5 * fine + .4 * mid, .88 * one, met
    if k == "PAINT": a = .97 * (.94 + .07 * mid + .04 * (fine - .5)); return np.dstack([a] * 3), .5 + .15 * fine, .50 + .10 * mid, met
    if k == "METAL": a = .95 * (.90 + .12 * mid); return np.dstack([a] * 3), .5 * one, .38 + .16 * mid, .55
    if k == "STEEL": br = noise(h, w, hm * 20, wm * .5, .8, .5, seed=77); a = .84 * (.84 + .28 * br); return np.dstack([a, a, a * 1.01]), .3 * br, .28 + .15 * br, .85
    if k == "RUBBER": a = .90 * (.85 + .2 * fine); return np.dstack([a] * 3), fine, .68 * one, met
    if k == "FLOOR":                                   # sealed concrete with saw cuts every 1.8 m, warm and slightly glossy
        g = np.clip(2.0 - np.minimum(x % (w / 10.667), w / 10.667 - x % (w / 10.667)), 0, 1); g = np.maximum(g, np.clip(2.0 - np.minimum(y % (h / 2), h / 2 - y % (h / 2)), 0, 1)); a = (.60 + .22 * (mid - .5) + .10 * (fine - .5)) * (1 - .45 * g); return np.dstack([a, a * .96, a * .89]), .5 - .4 * g, .24 + .14 * mid, met, (.30, .28, .25)
    if k == "CEIL":                                    # painted deck flutes with cross joists
        p = .5 + .5 * np.sin(y / h * 2 * np.pi * 20); q = x % (w / 16); jo = np.clip(5 - np.abs(q - w / 32), 0, 1); a = (.80 * (.80 + .20 * p) * (.95 + .07 * mid)) * (1 - .35 * jo); return np.dstack([a, a * .985, a * .95]), p + jo, .85 * one, met, (.36, .34, .30)
    if k == "INWALL": a = .88 * (.97 + .05 * (mid - .5)); return np.dstack([a, a * .97, a * .90]), .5 * one, .7 * one, met, (.42, .39, .33)
    if k == "ROOF":                                    # weathered membrane sheets with welded laps and ponding stains
        q = x % (w / 21.333); wob = 6 * (n(1.2, .5, 6, 8) - .5); seam = np.clip(2.2 - np.abs(np.minimum(q, w / 21.333 - q) + wob * .3), 0, 1); d = np.clip(n(1.3, .15, 4, 3) - .52, 0, 1); a = .74 + .10 * (mid - .5) + .07 * (fine - .5) - .42 * d - .16 * seam; return np.dstack([a, a, a * .985]), .3 * fine + .5 * seam, .84 * one, met
    if k == "PARK": tyre = np.clip((n(1.5, .1, 1.5, 6) - .5) * 2, 0, 1); oil = np.clip((n(1.4, .7, 4, 5) - .76) * 4, 0, 1); a = .72 + .08 * (mid - .5) + .07 * (fine - .5) - .14 * tyre - .18 * oil; return np.dstack([a * .985, a, a * 1.0]), .5 * fine, .80 - .2 * oil, met      # pale traffic coating
    if k == "WOOD": gr = noise(h, w, hm * 12, wm * .8, 1.0, .4, seed=52); p = y % (h / 8); g = np.clip(1.8 - np.minimum(p, h / 8 - p), 0, 1); a = (.84 + .34 * (gr - .5) + .05 * (fine - .5)) * (1 - .4 * g); return np.dstack([a, a * .97, a * .92]), gr - .5 * g, .58 * one, met
    ch = n(.2, 14, 70, 3); return ramp(ch * 1.3 - .15, (70, 56, 46), (122, 98, 80), (176, 152, 128)) * 1.25, ch, .95 * one, met


def sheet(bands, rows, fn, ks):
    al, nr, om, em = np.zeros((N, N, 3)), np.zeros((N, N, 3)), np.ones((N, N, 3)), np.zeros((N, N, 3))
    for k, (h, hm, wm, _) in bands.items():
        r = slice(*rows[k]); t = fn(k, h, hm, wm); al[r] = np.clip(t[0], .004, 1); nr[r] = normal_from(t[1], ks.get(k, 2.0)); om[r, :, 1] = np.clip(t[2], .05, 1); om[r, :, 2] = t[3]
        om[r, :, 0] = np.clip(.72 + .5 * (t[1] - blur(t[1], 6)) + .22, .45, 1)                     # cavity occlusion from the height field
        if len(t) > 4: em[r] = np.clip(al[r] * np.array(t[4]) * 2, 0, 1)                            # bright map, low emission strength
    return al, nr, om, em


SHARED = {}


def textures(key):
    """All sheets for one store. Walls and trim are the same for the three and only computed once."""
    if not SHARED: SHARED["Walls"] = sheet(WALLS, ROWS, band_texture, {"BRICK": 3.0, "CMU": 2.8, "CEDAR": 2.0, "STUCCO": 1.4})[:3]; SHARED["TrimInterior"] = sheet(TRIM, ROWS, band_texture, {"SEAM": 2.4, "PAINT": .4, "METAL": .3, "STEEL": .4, "FLOOR": .8, "CEIL": 2.2, "INWALL": .2})
    return dict(SHARED, Signage=tex_signage(key))


def check_textures(key, tex):
    for name, t in tex.items():
        for k, a in zip(("albedo", "normal", "orm", "emission"), t): assert a.shape == (N, N, 3) and np.isfinite(a).all() and a.max() > .6, (key, name, k, a.max()); print(f"  {key}_{name}_{k:<9} max {a.max():.2f} mean {a.mean():.2f}")


# ------------------------------------------------------------------------------------------------ checks
def bounds(objs=None):
    lo, hi = [1e9] * 3, [-1e9] * 3
    for (o, m), b in BUCKETS.items():
        if objs and o.split("_", 1)[1] not in objs: continue
        for f in b.f:
            for i in f:
                for k in range(3): lo[k] = min(lo[k], b.v[i][k]); hi[k] = max(hi[k], b.v[i][k])
    return lo, hi

def check_site(info):
    """Everything that can be proved without Blender. Returns the numbers for the report."""
    s = SITES[SITE]; tris, per, mats = 0, {}, {}
    for (o, m), b in BUCKETS.items():
        assert len(b.v) == len(b.uv) == len(b.c) and len(b.f) == len(b.s), (o, m); assert all(math.isfinite(k) for v in b.v for k in v) and all(math.isfinite(k) for v in b.uv for k in v), (o, m, "not finite")
        assert all(-1e-6 <= v[1] <= 1 + 1e-6 for v in b.uv), (o, m, "v leaves the sheet"); t = 0
        for f in b.f: assert len(set(f)) == len(f) and norm(normal([b.v[i] for i in f])) > 1e-7, (o, m, "degenerate face"); t += len(f) - 2
        tris += t; per[o] = per.get(o, 0) + t; mats[m] = mats.get(m, 0) + t
    lo, hi = bounds(); bl, bh = bounds(("Building",)); x0, x1, z0, z1 = info["walls"]; fx, fz = [p[0] for p in info["ring"]], [p[1] for p in info["ring"]]; kinds = {}
    for n, *_ in MARK: k = n.split("_")[0]; kinds[k] = kinds.get(k, 0) + 1
    for got, want in zip((min(fx), max(fx), min(fz), max(fz)), s["brief"]): assert abs(got - want) < .12, ("footprint differs from the brief", got, want)
    for got, want, what in zip((x0, x1, z0, z1), (min(fx), max(fx), min(fz), max(fz)), ("west", "east", "north", "south")): assert abs(got - want) < .30, (what, got, want)
    for (o, m), b in BUCKETS.items():                  # nothing strays onto the carriageway or a neighbour
        for v in b.v: assert min(fx) - 3.6 < v[0] < max(fx) + (12.5 if SITE == "swy" else 6.2) and min(fz) - 3.6 < v[2] < max(fz) + 3.0, ("something left the lot", o, v)
    assert bl[1] <= info["base"] - 1.2, ("foundation too shallow", bl[1], info["base"]); assert hi[1] < info["roof"] + 3.5, ("too tall", hi[1], info["roof"])
    assert kinds.get("BOX", 0) >= 12 and kinds.get("FLOOR", 0) >= 3 and kinds.get("SILL", 0) >= 1 and kinds.get("BOLLARD", 0) >= 4 and kinds.get("PROP", 0) >= 20 and kinds.get("CORRAL", 0) >= 1, kinds; assert len({m[0] for m in MARK}) == len(MARK)
    for n, p, R, k in MARK: assert abs(dot(cross(R[0], R[1]), R[2]) - 1) < 1e-3 and min(k) > 0, (n, "marker basis", R, k)
    fm = lambda v: "(" + ", ".join(f"{k:.2f}" for k in v) + ")"
    print(f"[{SITE}] {s['glb']}\n  triangles {tris}   {per}\n  by material {mats}   dropped faces {DROPPED}\n  bounds {fm(lo)} .. {fm(hi)}\n  survey X {min(fx):.2f}..{max(fx):.2f} Z {min(fz):.2f}..{max(fz):.2f}   foundation {bl[1]:.2f}, lowest ground {info['base']:.2f}, roof line {info['roof']:.2f}\n  {s['markers']}: {len(MARK)}  {kinds}")
    assert MIN_TRIS <= tris <= MAX_TRIS, ("triangle budget", SITE, tris); return tris, lo, hi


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
    assert tris == tris0, (tris, tris0); assert all(abs(a - b) < .01 for a, b in zip(lo + hi, lo0 + hi0)), (lo, hi, lo0, hi0); gl = next(m for m in g["materials"] if m["name"].endswith("GlassClear")); assert gl["alphaMode"] == "BLEND" and abs(gl["pbrMetallicRoughness"]["baseColorFactor"][3] - .28) < .01; assert len(g["images"]) == 11, len(g["images"])
    tmp = Path(tempfile.mkdtemp(prefix="grocery_verify_"))
    try:
        for i, im in enumerate(g["images"]):
            bv = g["bufferViews"][im["bufferView"]]; o = bv.get("byteOffset", 0); raw = blob[o:o + bv["byteLength"]]; assert raw[:8] == b"\x89PNG\r\n\x1a\n", im.get("name"); p = tmp / f"{i}.png"; p.write_bytes(raw); q = bpy.data.images.load(str(p)); q.colorspace_settings.name = "Non-Color"; a = np.empty(len(q.pixels), np.float32); q.pixels.foreach_get(a); a = a.reshape(-1, q.channels)[:, :3]
            print(f"  PNG {im.get('name', i):<30} {q.size[0]}x{q.size[1]}  max {a.max() * 255:.0f}  mean {a.mean() * 255:.0f}  {len(raw) / 1e6:.2f} MB"); assert tuple(q.size) == (N, N) and a.max() > .28, f"{im.get('name')} is black or the wrong size"; bpy.data.images.remove(q)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    print(f"RESULT {path.name}: {tris} tris, {len(g['materials'])} materials, {len(g['images'])} PNGs, {len(kids)} markers, {len(data) / 1e6:.1f} MB, bounds {[round(k, 2) for k in lo]} .. {[round(k, 2) for k in hi]}")

# ------------------------------------------------------------------------------------------------ inspection sheets
# (site, camera, target, lens, daylight); heights are metres above the DEM under the camera / target
VIEWS = [("nsm", (140.5, 3.2, -168.5), (121.0, 4.4, -149.0), 22, 1.0), ("wfm", (-1161.0, 3.2, -1351.0), (-1142.0, 4.9, -1374.5), 21, 1.0),
         ("swy", (80.0, 3.2, 1489.0), (59.5, 5.0, 1508.5), 22, 1.0), ("nsm", (122.5, 1.9, -160.5), (127.0, 2.6, -148.5), 22, .10)]
ANGLES = [("nsm", (76.0, 15.0, -168.0), (118.0, 3.0, -134.0), 26, 1.0), ("nsm", (176.0, 17.0, -106.0), (134.0, 4.0, -132.0), 26, 1.0), ("wfm", (-1100.0, 3.4, -1372.0), (-1116.0, 3.8, -1388.0), 21, 1.0), ("wfm", (-1098.0, 20.0, -1455.0), (-1134.0, 4.0, -1408.0), 26, 1.0),
          ("swy", (-34.0, 9.0, 1478.0), (16.0, 4.0, 1515.0), 24, 1.0), ("swy", (82.0, 3.0, 1524.0), (59.0, 3.4, 1518.0), 22, .10)]


def render_sheet(out, views, name):
    """Re-import the exported files into an empty scene and render what the game will get."""
    bpy.ops.wm.read_factory_settings(use_empty=True); out.mkdir(parents=True, exist_ok=True); sc_ = bpy.context.scene; B = lambda p: Vector((p[0], -p[2], p[1])); keys = [k for k in SITES if (OUT_DIR / SITES[k]["glb"]).exists()]
    for k in keys: bpy.ops.import_scene.gltf(filepath=str(OUT_DIR / SITES[k]["glb"]))
    m = bpy.data.materials.new("Street"); m.use_nodes = True; bs = m.node_tree.nodes["Principled BSDF"]; bs.inputs["Base Color"].default_value = (.12, .12, .125, 1); bs.inputs["Roughness"].default_value = .9
    for k in keys:                                     # DEM ground sheet under each store
        x0, x1, z0, z1 = SITES[k]["brief"]; x0, x1, z0, z1 = x0 - 60, x1 + 60, z0 - 60, z1 + 60; n = 24; V = [(x0 + (x1 - x0) * i / n, z0 + (z1 - z0) * j / n) for j in range(n + 1) for i in range(n + 1)]
        me = bpy.data.meshes.new("Street"); me.from_pydata([B((x, dem(x, z), z)) for x, z in V], [], [(j * (n + 1) + i, (j + 1) * (n + 1) + i, (j + 1) * (n + 1) + i + 1, j * (n + 1) + i + 1) for j in range(n) for i in range(n)]); me.materials.append(m); sc_.collection.objects.link(bpy.data.objects.new("Street", me))
    w = bpy.data.worlds.new("Sky"); w.use_nodes = True; bg = w.node_tree.nodes["Background"]; bg.inputs[0].default_value = (.42, .55, .78, 1); sc_.world = w; sun = bpy.data.lights.new("Sun", "SUN"); sun.color = (1, .94, .84); sun.angle = math.radians(2); so = bpy.data.objects.new("Sun", sun); sc_.collection.objects.link(so)
    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam")); sc_.collection.objects.link(cam); sc_.camera = cam; r = sc_.render; r.engine = "CYCLES"; sc_.cycles.samples = 64; sc_.cycles.use_denoising = True; sc_.cycles.transparent_max_bounces = 12; r.resolution_x, r.resolution_y, r.resolution_percentage = 1024, 768, 100; r.image_settings.file_format = "PNG"; sc_.view_settings.view_transform = "AgX"; tiles = []
    for i, (k, a, b, lens, day) in enumerate(views):
        if k not in keys: tiles.append(np.zeros((768, 1024, 3))); continue
        at, to = [(p[0], dem(p[0], p[2]) + p[1], p[2]) for p in (a, b)]; cam.location = B(at); cam.rotation_euler = (B(to) - B(at)).to_track_quat("-Z", "Y").to_euler(); cam.data.lens = lens
        d = unit((to[0] - at[0], 0, to[2] - at[2])); so.rotation_euler = B((d[0] * .55 + d[2] * .45, -.80, d[2] * .55 - d[0] * .45)).to_track_quat("-Z", "Y").to_euler()                    # studio sun over the camera's shoulder
        sun.energy = 3.4 if day > .5 else 0.0; bg.inputs[1].default_value = .9 * day; p = out / f"{name}_{i}_{k}{'' if day > .5 else '_dusk'}.png"; r.filepath = str(p); bpy.ops.render.render(write_still=True)
        im = bpy.data.images.load(str(p)); px = np.empty(len(im.pixels), np.float32); im.pixels.foreach_get(px); tiles.append(px.reshape(im.size[1], im.size[0], im.channels)[::-1, :, :3].copy()); bpy.data.images.remove(im)
    write_png(out / f"{name}.png", np.vstack([np.hstack(tiles[i:i + 2]) for i in range(0, len(tiles), 2)])); print(f"inspection sheet: {out / (name + '.png')}")


def main():
    keys = [arg("--only")] if "--only" in ARGS else list(SITES)
    if not set(keys) <= set(SITES): sys.exit(f"--only takes one of {', '.join(SITES)}")
    if "--dry-run" in ARGS or "--check" in ARGS:
        if "--textures" in ARGS and np is None: sys.exit("--textures needs a Python with NumPy")
        for k in keys:
            begin(k); check_site(BUILD[k]())
            if "--textures" in ARGS: check_textures(k, textures(k))
        print("DRY RUN OK"); return
    if bpy is None or np is None: sys.exit("run this inside Blender, or pass --dry-run")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for k in keys:
        bpy.ops.wm.read_factory_settings(use_empty=True); begin(k); want = check_site(BUILD[k]()); tmp = Path(tempfile.mkdtemp(prefix="grocery_tex_")); out = OUT_DIR / SITES[k]["glb"]
        try:
            to_objects(make_materials(tmp, textures(k))); bpy.context.view_layer.update()
            bpy.ops.export_scene.gltf(filepath=str(out), export_format="GLB", export_yup=True, export_apply=False, export_image_format="AUTO", export_tangents=True, export_vertex_color="ACTIVE", export_all_vertex_colors=False, export_animations=False, export_cameras=False, export_lights=False)
            patch_glb(out); verify_glb(out, want)
        finally: shutil.rmtree(tmp, ignore_errors=True)
    if "--render" in ARGS:
        out = Path(arg("--render")); render_sheet(out, VIEWS, "sheet")
        if "--angles" in ARGS: render_sheet(out, ANGLES, "angles")


if __name__ == "__main__":
    main()
