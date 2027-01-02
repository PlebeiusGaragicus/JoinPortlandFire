#!/usr/bin/env python3
"""
V16  NEW SEASONS MARKET, SEVEN CORNERS HERO  (1954 SE Division St, 1S1E11AB-100-B1, built 1965, New Seasons since 2004)
------------------------------------------------------------------------------------------------------------------------
Blender --background --python-exit-code 1 --python scripts/build_v16_hero_div_new_seasons_7corners.py [-- --render /tmp/v16_hero_ns7c_sheet] [--out x.glb]
python3 scripts/build_v16_hero_div_new_seasons_7corners.py --dry-run [--textures]     geometry, bounds, budget, marker and texture checks; no Blender, writes nothing

Sources (looked at, not invented)
  data/buildings.geojson            surveyed 22-corner footprint, projected with the repo's LocalProjection constants
  godot_sim/data/sim_runtime.json   the DEM every foundation, walk, stall line and prop stands on
  newseasonsmarket.com store page   photograph of the NE corner from across SE 20th: lime stucco, white parapet cap, square white windows, tall narrow
                                    windows on Division, grey-brown steel canopy with round web holes and a corrugated deck, silver storefront with a
                                    frosted band over a lime sill wall, stepped lime / black sign under four gooseneck lamps, black hand-lettered
                                    "The friendliest store in town." standing on the canopy edge, 1954 by the corner door, neon OPEN, scrap-metal
                                    flower sculpture fed by a canopy rain pipe, staple bike racks, and the cream NW block with muntined windows
  PortlandMaps Summer / Winter 2024 orthos   roof outlines, 18 + 7 skylights, plant, ducts, four barrel vaults, white ledges, stall lines, ADA bays,
                                    concrete crossing, planters, hedge, dock awning
  Oregon DOGAMI lidar (DSM minus DTM)        every height: lime block 8.7 m, NW block 9.4, main hall 4.8 / 5.1, canopy 4.5, vaults 5.3 to 6.4,
                                    east bump 5.6, ledges 3.0, south block 8.5 / 8.8, plant room 7.7, SW annex 4.7
  OpenStreetMap                     the customer car park outline

Where the brief and the evidence disagree, the evidence wins
  * No cedar. The canopy is painted steel under corrugated metal, so timber appears only indoors, on produce stands and pallets.
  * The sign is not backlit and has no leaf. It is a flat stepped box lit by goosenecks; a modest emission stands in for that light at night.
  * No solar panels on the 2024 orthos. The roof carries skylights, exhaust fans, packaged units, a condenser on dunnage and a cooling well.
  * buildings.geojson prints MAX_HEIGHT 20.21 ft (6.2 m). The lidar surface and the photograph both show 8.5 to 9.4 m blocks, so those are built.
  * No cart corral stands in the car park; the carts line up along the east walk, where the orthos show them.
Interpretation, because no picture was found: everything under the vaults and ledges, which door is the main one (the vaults cover it here), the small
sign over that door, the colours of the main hall and south block (the cream of the NW block), the rear walls, the dock doors and the whole interior.

Alignment: the orthos and OSM lie about 1.3 m east and 1.4 m south of the survey polygon. The polygon is kept and everything read off an ortho is moved.
Heights are the lidar ones less 0.32 m, because the floor must clear the highest ground inside the walls and so sits that much above the real one.

Authored in Godot world metres (x east, y up, z south), exported 1:1, mounts at Vector3.ZERO.
Markers under DivNewSeasons7C_Markers: BOX_ walls, FLOOR_ slabs and walks, PROP_ / CORRAL_ furniture (scale = size), BOLLARD_ / POLE_ cylinders.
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

sys.dont_write_bytecode = True
try:
    import numpy as np
except ImportError:                                    # the system python3 has no NumPy: borrow the interpreter Blender ships
    _py = sorted(Path("/Applications/Blender.app/Contents/Resources").glob("*/python/bin/python3.*"))
    if _py and "NS7C_REEXEC" not in os.environ: os.execve(str(_py[-1]), [str(_py[-1]), *sys.argv], {**os.environ, "NS7C_REEXEC": "1"})
    sys.exit("numpy is required: run inside Blender, or use any python3 that has numpy")
try:
    import bpy
    from mathutils import Matrix, Vector
except ImportError:                                    # --dry-run
    bpy = None

ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]


def arg(flag, default=None):
    if flag not in ARGS: return default
    k = ARGS.index(flag) + 1
    if k >= len(ARGS) or ARGS[k].startswith("--"): sys.exit(f"{flag} needs a value")
    return ARGS[k]


ROOT = Path(__file__).resolve().parent.parent
OUT = Path(arg("--out", ROOT / "godot_sim" / "assets_v4" / "v16_hero_div_new_seasons_7corners.glb")).resolve()
BLDG_ID, PRE, MARKERS = "1S1E11AB-100-B1", "NS7C", "DivNewSeasons7C_Markers"
BRIEF = (-1888.6, -1847.8, 655.1, 733.3)               # footprint extent: west, east, north, south
SHELL_CUT = (-1888.8, 654.8, 41.2, 78.8)               # suggested Rect2(x, z, width, depth) for portland_v16_hero_landmarks.gd
N = 2048                                               # every texture is N x N
MIN_TRIS, MAX_TRIS = 13000, 16500
LOT, WALK = .06, .17                                   # lift of the asphalt and of the walk's kerb edge over the DEM
BURY = 1.25                                            # foundations go this far under the lowest ground at the walls

# ------------------------------------------------------------------------------------------------ survey data
_o = json.loads((ROOT / "data/station9_location.json").read_text()); LON0, LAT0 = _o["lon"], _o["lat"]; _r = math.radians(LAT0)
assert abs(LAT0 - 45.510639853548) < 1e-9 and abs(LON0 + 122.62234398286) < 1e-9, "the projection origin moved"
KX = 111412.84 * math.cos(_r) - 93.5 * math.cos(3 * _r)                                            # metres per degree, the repo's LocalProjection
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


def load_ring():
    f = next(f for f in json.loads((ROOT / "data/buildings.geojson").read_text())["features"] if f["properties"].get("BLDG_ID") == BLDG_ID)
    return [((c[0] - LON0) * KX, -(c[1] - LAT0) * KY) for c in f["geometry"]["coordinates"][0]][:-1]


RING = load_ring()


def ortho(px, py):
    """World x, z of a pixel on the 1800 x 1500 ortho crop (15 px per metre, NW corner at -1905, 645), moved onto the survey."""
    return -1905 + px / 15 - 1.3, 645 + py / 15 - 1.4


# Wall lines, survey coordinates
XW, XE, XB, XV, XA = -1880.9, -1851.5, -1849.84, -1847.86, -1888.5                                  # west wall, east wall, east bump, canopy / vault edge, SW annex
ZNW, ZN, ZC = 655.9, 657.0, 655.0                                                                   # NW block front, lime block front, canopy edge over Division
XNW = -1868.8                                                                                       # where the NW block steps forward
ZT, ZB0, ZB1, ZL = 669.6, 666.7, 677.0, 684.42                                                      # back of the lime block, bump, start of the vaults
ZV, ZS, ZE, ZAN, ZAS = 704.02, 713.7, 731.8, 714.3, 733.3                                           # end of the vaults, south block front and rear, annex
XT, XT2, ZT1, ZT2 = -1866.8, -1877.8, 688.4, 693.4                                                  # the tall block's west wing steps back twice
LOT_E, LOT_N, LOT_S = -1829.4, 652.7, 740.5
_walls = [((XE, ZN), (XNW, ZN)), ((XNW, ZNW), (XW, ZNW)), ((XW, ZNW), (XW, ZE)), ((XW, ZE), (XE, ZE)), ((XE, ZE), (XE, ZN)), ((XA, ZAN), (XA, ZAS)), ((XA, ZAS), (XW, ZAS)), ((XA, ZAN), (XW, ZAN)), ((XB, ZB0), (XB, ZB1))]
LOW = min(dem(a[0] + (b[0] - a[0]) * k / 64, a[1] + (b[1] - a[1]) * k / 64) for a, b in _walls for k in range(65))
F = max(dem(XW + (XE - XW) * i / 30, ZNW + (ZE - ZNW) * j / 60) for i in range(31) for j in range(61)) + .05      # store floor
BASE, C = LOW - BURY, F + 4.0                                                                       # foot of the walls, ceiling


def lid(h):
    """World height of a lidar height above the real floor."""
    return F + h - .32


# ------------------------------------------------------------------------------------------------ colours and vectors
def srgb(r, g, b):
    f = lambda c: (c / 255.0) / 12.92 if c <= 10.31 else ((c / 255.0 + 0.055) / 1.055) ** 2.4
    return (f(r), f(g), f(b), 1.0)


WHITE, OFFW, CREAM = (1.0, 1.0, 1.0, 1.0), srgb(240, 240, 236), srgb(228, 212, 168)
BLACK, CHAR, DARK, STEELG = srgb(28, 29, 32), srgb(64, 66, 72), srgb(46, 48, 54), srgb(150, 154, 160)
ALU, CHROME, GALV = srgb(204, 206, 208), srgb(232, 234, 238), srgb(186, 190, 194)
SAFETY, YLINE, WLINE = srgb(246, 198, 32), srgb(232, 190, 60), srgb(236, 236, 230)
LIME, TAUPE, RUST = srgb(204, 214, 50), srgb(132, 123, 110), srgb(126, 72, 44)                      # stucco, canopy steel and sculpture, all read off the photograph
GREEN, GREEN2, WOODY, ASPHALT = srgb(84, 138, 66), srgb(132, 172, 80), srgb(206, 164, 112), srgb(132, 133, 138)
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
WALLS = {"STUCCO": (640, 5.0, 16.0, True), "CMU": (512, 3.6, 12.8, True), "ASPH": (512, 4.0, 16.0, True), "WALK": (384, 3.0, 16.0, True)}
TRIM = {"SEAM": (64, .5, 12.8, False), "CONC": (256, 2.0, 16.0, True), "PAINT": (64, .5, 16.0, False), "METAL": (64, .5, 16.0, False), "STEEL": (64, .5, 16.0, False), "RUBBER": (32, .1, 6.4, False),
        "FLOOR": (384, 3.6, 19.2, True), "CEIL": (256, 3.2, 25.6, True), "INWALL": (64, .5, 16.0, False), "ROOF": (384, 6.0, 32.0, True), "CORR": (128, 1.6, 12.8, True), "SOIL": (64, 1.0, 16.0, True), "LEAF": (64, 1.0, 16.0, False), "WOOD": (128, 1.0, 16.0, True), "BARK": (32, .25, 16.0, True)}
BANDS = dict(WALLS, **TRIM)


def _rows(bands):
    y, out = 0, {}
    for k, b in bands.items():
        out[k] = (y, y + b[0]); y += b[0]
    assert y == N, y
    return out


ROWS = dict(_rows(WALLS), **_rows(TRIM))
# Signage sheet: pixel rectangles (x, y, w, h), y down. The upper 832 rows are this store's own, the rest is stock and equipment.
REG = {"NEW": (0, 0, 560, 232), "SEASONS": (560, 0, 1076, 232), "MARKET": (0, 232, 640, 136), "ADDR": (640, 232, 256, 112), "OPEN": (896, 232, 320, 128), "AFRAME": (1216, 232, 240, 360),
       "CARTS": (1456, 232, 400, 150), "DOCK": (1456, 382, 400, 110), "DECAL": (1856, 0, 192, 288), "FROST": (1856, 288, 64, 64), "ICE": (640, 360, 256, 300), "PROPANE": (896, 360, 320, 220), "BOARD": (0, 368, 640, 300),
       "PRODUCE": (0, 832, 1024, 384), "COOLER": (1024, 832, 1024, 384), "SHELF": (0, 1216, 1024, 256), "FLOWERS": (1024, 1216, 512, 256), "BREAD": (1536, 1216, 512, 256),
       "POST0": (0, 1472, 256, 320), "POST1": (256, 1472, 256, 320), "POST2": (512, 1472, 256, 320), "POST3": (768, 1472, 256, 320),
       "HOURS": (1024, 1472, 192, 192), "ADA": (1216, 1472, 192, 192), "GRILLE": (1408, 1472, 192, 192), "ROLLUP": (1600, 1472, 448, 320),
       "TILL": (1024, 1664, 192, 128), "MENU": (1216, 1664, 384, 128), "NUM": (0, 1792, 512, 64), "DEPT": (0, 1856, 1024, 120),
       "FAN": (1024, 1792, 184, 184), "CRATES": (1216, 1792, 640, 184), "WIRE": (1856, 1792, 192, 184)}
SWATCH = {n: i for i, n in enumerate(["white", "led", "warm", "red", "lime", "dkgreen", "cream", "yellow", "green", "ice", "amber", "black", "sred", "navy", "dusk", "offwhite"])}
MATS = ("Walls", "TrimInterior", "Signage", "GlassClear")

# ------------------------------------------------------------------------------------------------ mesh buckets
OBJ, BUCKETS, MARK, DROPPED, RNG = "", {}, [], 0, random.Random(1954)


def part(name):
    global OBJ
    OBJ = f"{PRE}_{name}"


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
    px, hm, wm, rep = BANDS[name]; y0, y1 = ROWS[name]; sheet_ = "Walls" if name in WALLS else "TrimInterior"; pts = [tuple(p) for p in pts]
    n = normal(pts)
    if len(pts) < 3 or norm(n) < 2e-6: return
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


def blob(c, rx, ry, col, n=6, full=False):
    """Clipped shrub or leaf mass. full: one more ring, for the plants seen up close."""
    rings = ((.58, .86), (1.0, .46), (.84, .0)) if full else ((.70, .84), (1.0, .08)); m = len(rings); k = [RNG.uniform(.86, 1.14) for _ in range(m * n)]; V_, uv = [], []; y0, y1 = ROWS["LEAF"]; top = add(c, (RNG.uniform(-.12, .12) * rx, ry, RNG.uniform(-.12, .12) * rx)); u0 = RNG.random()
    vt = lambda q: 1 - (y1 - 3 - min(max(q, 0), 1) * (y1 - y0 - 6)) / N; W = 6.2832 * rx / BANDS["LEAF"][2]
    for i, (e, q) in enumerate(rings):
        for j in range(n + 1): g = k[i * n + j % n]; t = 6.2832 * (j % n) / n + i * .5; V_.append(add(c, (rx * e * g * math.cos(t), ry * q * (1 + .5 * (g - 1)), rx * e * g * math.sin(t)))); uv.append((u0 + W * j / n, vt(q * .75)))
    F_ = [(i * (n + 1) + j, i * (n + 1) + j + 1, (i + 1) * (n + 1) + j + 1, (i + 1) * (n + 1) + j) for i in range(m - 1) for j in range(n)]
    for j in range(n): V_.append(top); uv.append((u0 + W * (j + .5) / n, vt(1))); F_.append((len(V_) - 1, j + 1, j))
    emit("TrimInterior", V_, uv, [tint(col, .75 + .75 * max(p[1] - c[1], 0) / ry) for p in V_], F_, True)


def flat(name, x0, x1, z0, z1, y, col=WHITE, up=True):
    T(name, [(x0, y, z1), (x1, y, z1), (x1, y, z0), (x0, y, z0)], col, UP if up else (0, -1, 0))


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


# ------------------------------------------------------------------------------------------------ markers
def mark(kind, pos, R=AXES, scale=(1, 1, 1)):
    MARK.append((f"{kind}_{len(MARK):03d}", tuple(map(float, pos)), tuple(tuple(map(float, c)) for c in R), tuple(map(float, scale))))


def solid(w, u0, u1, v0, v1, d0, d1, kind="BOX"):
    mark(kind, w.p((u0 + u1) / 2, (v0 + v1) / 2, (d0 + d1) / 2), (w.u, UP, w.n), (u1 - u0, v1 - v0, d1 - d0))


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


def glyphs(f, text, track=0.0, tol=.02):
    """[(loops, points, triangles)] per solid shape and the overall box, in units of cap height. Outer loops clockwise, as in TrueType."""
    fo = font(f); cap = max(y for c in fo.glyph(fo.map[ord("H")]) for _, y, _ in c) / fo.em; area = lambda p: sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(p, p[1:] + p[:1])) / 2; L = []
    for p in fo.outline(text, track):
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


def word(w, text, uc, v0, width, f, tol=.05):
    """Loose cut-out letters on the plane of wall w, readable from outside and plain black behind. Returns both ends."""
    G, lo, hi = glyphs(f, text, .02, tol); k = width / (hi - lo); u0 = uc - width / 2 - lo * k; at = lambda p, d: w.p(u0 + p[0] * k, v0 + max(p[1], -.16) * k, d)
    for _, pts, tri in G: E("black", [at(p, .012) for p in pts], faces=tri); E("black", [at(p, -.012) for p in pts], faces=[t[::-1] for t in tri])
    return uc - width / 2, uc + width / 2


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


def backed(w, ops, sw="dusk", depth=.5):
    """Flat panel behind upper windows that have no room modelled behind them."""
    part("Interior")
    for k, o in enumerate(ops): w.q("*" + (sw if isinstance(sw, str) else sw[k % len(sw)]), o[0] - .45, o[1] + .45, o[2] - .3, o[3] + .3, -depth)


def window(w, a, b, c, d, n, col, transom=None):
    """Fixed storefront glazing: n lights, optional transom bar at height transom."""
    f = .06
    for v in (c, d - f): w.b("METAL", a, b, v, v + f, -.17, -.06, col, ends=False, bottom=True, back=True)
    if transom: w.b("METAL", a + f, b - f, transom, transom + f, -.17, -.06, col, ends=False, bottom=True, back=True)
    for k in range(n + 1): u = a + (b - a - f) * k / n; w.b("METAL", u, u + f, c + f, d - f, -.17, -.06, col, top=False, back=True)
    glass(w.r(a + f, b - f, c + f, d - f, -.12), w.n)


def front(w, a, b, c, d, n, col):
    """The photographed storefront: silver frames over a sill, a frosted band across the foot of the glass, a solid fascia above it."""
    f = .06; h = d - .34; window(w, a, b, c, h, n, col, c + .50); w.b("METAL", a, b, h, d, -.17, -.03, GALV, ends=False, bottom=True, back=True)
    for k in range(n): x, y = a + (b - a - f) * k / n + f, a + (b - a - f) * (k + 1) / n; S("FROST", w.r(x, y, c + f, c + .50, -.13)); S("FROST", [w.p(y, c + f, -.135), w.p(x, c + f, -.135), w.p(x, c + .50, -.135), w.p(y, c + .50, -.135)])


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


def facade(w, v0, v1, ops, band, col, inner=True, frame=ALU, u0=0.0, u1=None, trim=OFFW, collide=True):
    """Outer skin, reveals, frames, glass, inner lining and colliders of one stretch of wall. ops: (u0, u1, v0, v1, kind, n); kind: front, win, sash, door, steel, roll, open."""
    u1 = w.L if u1 is None else u1; part("Building"); panels(w, u0, u1, v0, v1, ops, lambda a, b, c, d: w.q(band, a, b, c, d, 0, col))
    for a, b, c, d, kind, n in ops:
        if kind == "open": continue
        cc = tint(frame, .8) if kind in ("front", "door") else tint(trim, .9) if kind in ("win", "sash") else tint(col, .85); dp = .17 if kind in ("front", "door", "roll", "steel") else .12
        for u, o in ((a, w.u), (b, sc(w.u, -1))): skin("PAINT", [w.p(u, c, 0), w.p(u, c, -dp), w.p(u, d, -dp), w.p(u, d, 0)], cc, o)
        skin("PAINT", [w.p(a, d, 0), w.p(b, d, 0), w.p(b, d, -dp), w.p(a, d, -dp)], cc, (0, -1, 0))
        if kind not in ("door", "steel", "roll"): skin("PAINT", [w.p(a, c, 0), w.p(b, c, 0), w.p(b, c, -dp), w.p(a, c, -dp)], cc, UP)
        if kind == "front": front(w, a, b, c, d, n, frame)
        elif kind == "win":                            # square white-trimmed window: casing proud of the stucco, one pane
            for p, q, r, s in ((a - .07, b + .07, d, d + .07), (a - .07, b + .07, c - .07, c), (a - .07, a, c, d), (b, b + .07, c, d)): w.b("PAINT", p, q, r, s, 0, .035, trim, ends=q - p < .1, bottom=r > d - .1, top=r < d)
            glass(w.r(a, b, c, d, -.10), w.n)
        elif kind == "sash": w.b("CONC", a - .06, b + .06, c - .10, c, -.1, .06, trim, bottom=True); sash(w, a, b, c, d, n, max(2, round((d - c) / .62)), frame)
        elif kind == "door": skin("METAL", [w.p(a, c + .004, .03), w.p(b, c + .004, .03), w.p(b, c + .004, -T_W), w.p(a, c + .004, -T_W)], GALV, UP); doors(w, a, b, c, d, n, frame)
        elif kind == "roll":
            S("ROLLUP", w.r(a, b, c, d, -.16)); w.b("METAL", a, b, d - .32, d, -.16, -.02, STEELG, ends=False, bottom=True)
            for u in (a, b - .09): w.b("METAL", u, u + .09, c, d - .32, -.16, -.05, SAFETY, top=False)
        elif kind == "steel": w.q("PAINT", a, b, c, d, -.14, STEELG); w.b("METAL", a + .08, a + .12, c + .95, c + 1.10, -.14, -.07, CHROME); w.b("METAL", a, b, c, c + .22, -.14, -.125, GALV, ends=False)
    if inner: part("Interior"); panels(w, u0, u1, F, C, [o for o in ops if o[4] not in ("steel", "roll")], lambda a, b, c, d: skin("INWALL", w.r(a, b, c, d, -T_W), WHITE, sc(w.n, -1)))
    if not collide: return
    gaps = sorted((o[0], o[1], o[3]) for o in ops if o[4] in ("door", "open")); u = u0
    for a, b, d in gaps + [(u1, u1, v1)]:
        if a - u > .05: solid(w, u, a, v0, v1, -T_W, 0)
        if b > a and v1 - d > .05: solid(w, a, b, d, v1, -T_W, 0)
        u = b


def joints(w, us, vs, v0, v1, col, u0=0.0, u1=None):
    """Stucco control joints, as shallow dark lines."""
    part("Building"); u1 = w.L if u1 is None else u1
    for u in us: w.q("PAINT", u - .012, u + .012, v0, v1, .008, tint(col, .62))
    for v in vs: w.q("PAINT", u0, u1, v - .012, v + .012, .010, tint(col, .62))


def coping(w, u0, u1, top, deck, col=GALV, t=.30, face="STUCCO", fcol=OFFW, ends=True):
    """Metal parapet cap with a drip on both sides, and the inner face down to the roof."""
    part("Building"); w.b("METAL", u0, u1, top, top + .09, -t - .05, .06, col, ends=ends, bottom=True, back=True); skin(face, w.r(u0, u1, deck, top, -t), tint(fcol, .86), sc(w.n, -1))


# ------------------------------------------------------------------------------------------------ the stepped sign, canopy and vaults
def stepped_sign(w, u, v, W, d0, d1):
    """NEW on lime, SEASONS on black, MARKET on lime hung under the left of SEASONS. u = left end, v = foot of the upper row, W = overall width."""
    part("Signs"); h = W * 13.6 / 96.4; a = W * .341; m = W * 9.5 / 96.4; c = W * .466
    w.b("PAINT", u, u + W, v, v + h, d0, d1, BLACK, bottom=True); w.b("PAINT", u + a, u + a + c, v - m, v, d0, d1, BLACK, top=False, bottom=True)
    e = W * .008; S("NEW", w.r(u + e, u + a, v + e, v + h - e, d1 + .005)); S("SEASONS", w.r(u + a, u + W - e, v + e, v + h - e, d1 + .005)); S("MARKET", w.r(u + a + e, u + a + c - e, v - m + e, v, d1 + .005))
    return h


def gooseneck(w, u, v, reach=.55):
    """Barn-shade sign lamp on a bent arm."""
    part("Props"); tube("METAL", [w.p(u, v, 0), w.p(u, v + .34, reach * .22), w.p(u, v + .42, reach * .65), w.p(u, v + .18, reach)], .02, 4, BLACK); a = w.p(u, v + .18, reach); b = w.p(u, v - .10, reach - .03); cyl("METAL", a, b, .05, .19, 9, BLACK, False)
    E("warm", [add(b, (.17 * math.cos(6.2832 * k / 9), .01, .17 * math.sin(6.2832 * k / 9))) for k in range(9)], (0, -1, 0))


def downlight(x, y, z):
    cyl("METAL", (x, y + .16, z), (x, y, z), .13, .15, 7, CHAR, False); E("warm", [(x + .13 * math.cos(6.2832 * j / 7), y + .01, z + .13 * math.sin(6.2832 * j / 7)) for j in range(7)], (0, -1, 0))


def post(x, z, y0, y1, r=.075, col=TAUPE):
    """Round steel column on a concrete footing."""
    part("Canopy"); tube("METAL", [(x, y0, z), (x, y1, z)], r, 7, col); cyl("CONC", (x, y0 - .15, z), (x, y0 + .14, z), .20, .18, 6, OFFW); mark("POLE", (x, y0, z), AXES, (2 * r + .06, y1 - y0, 2 * r + .06))


def rafter(a, b, h0, h1, t=.11):
    """Cantilevered plate rafter from the wall a to its tip b, tapering from h0 to h1. a, b are on the top edge."""
    d = unit(sub(b, a)); s = unit(cross(d, UP)); P = [a, b, add(b, (0, -h1, 0)), add(a, (0, -h0, 0))]
    for k in (1, -1): skin("METAL", [comb(p, (k * t / 2, s)) for p in P], TAUPE, sc(s, k))
    skin("METAL", [comb(P[3], (t / 2, s)), comb(P[3], (-t / 2, s)), comb(P[2], (-t / 2, s)), comb(P[2], (t / 2, s))], tint(TAUPE, .8), (0, -1, 0)); skin("METAL", [comb(P[1], (t / 2, s)), comb(P[1], (-t / 2, s)), comb(P[2], (-t / 2, s)), comb(P[2], (t / 2, s))], TAUPE, d)


def corner_canopy():
    """The L-shaped steel canopy round the NE corner: corrugated deck on tapered rafters, a channel with round web holes, columns."""
    part("Canopy"); Y0, Y1 = lid(4.45), lid(4.62); zs = ZB0 - .02; X, Z = (1.0, 0, 0), (0, 0, 1.0)
    E_ = [(XE, Y0, ZN), (XV, Y1, ZC), (XV, Y1, zs), (XE, Y0, zs)]; N_ = [(XE, Y0, ZN), (XNW, Y0, ZN), (XNW, Y1, ZC), (XV, Y1, ZC)]; dn = (0, -.05, 0)
    for P, ax in ((E_, Z), (N_, X)): skin("CORR", P, GALV, UP, ax); skin("CORR", [add(p, dn) for p in P], tint(TAUPE, .62), (0, -1, 0), ax)
    for a, b, o in (((XV, ZC), (XV, zs), X), ((XNW, ZC), (XV, ZC), (0, 0, -1.0)), ((XNW, ZC), (XNW, ZNW), (-1.0, 0, 0)), ((XE, zs), (XV, zs), Z)):
        ya, yb = (Y1 if p[0] == XV or p[1] == ZC else Y0 for p in (a, b)); skin("CORR", [(a[0], ya - .07, a[1]), (b[0], yb - .07, b[1]), (b[0], yb + .02, b[1]), (a[0], ya + .02, a[1])], GALV, o)
    # channels: outer face with holes, set back from the deck edge so that the rafters reach past them
    xb, zb, yt = XV - .62, ZC + .46, Y0 - .09; v0, v1 = yt - .56, yt - .05
    for p0, p1 in (((xb, zs), (xb, zb)), ((xb, zb), (XNW, zb))):
        w = Wall(p0, p1); w.b("METAL", 0, w.L, v0, v1, -.12, 0, TAUPE, bottom=True, back=True)
        for e in (v0, v1 - .05): w.b("METAL", 0, w.L, e, e + .05, 0, .05, tint(TAUPE, 1.08), bottom=True)
        for k in range(int(w.L / 1.15)):
            u = .62 + 1.15 * k
            E("black", [w.p(u + .085 * math.cos(6.2832 * j / 7), (v0 + v1) / 2 + .085 * math.sin(6.2832 * j / 7), .004) for j in range(7)], w.n)
    for z in (658.2, 660.6, 663.0, 665.4): rafter((XE, Y0 - .06, z), (XV - .04, Y1 - .06, z), .36, .16)
    for k in range(7): x = -1853.0 - 2.5 * k; rafter((x, Y0 - .06, ZN), (x, Y1 - .06, ZC + .04), .34, .18)
    rafter((XE, Y0 - .06, ZN), (XV - .05, Y1 - .06, ZC + .05), .38, .18)
    for z in (655.75, 659.4, 663.0, 666.3): post(xb - .06, z, walk_y(xb, z), v0)
    for x in (-1854.75, -1859.3, -1863.9, -1868.4): post(x, zb + .06, dem(x, zb) + LOT, v0)
    for z in (658.8, 662.0, 665.0): downlight(XE + 1.5, Y0 - .30, z)
    for x in (-1855.0, -1860.0, -1865.0): downlight(x, Y0 - .30, ZN - .8)
    # the slogan: loose black letters standing on the east edge of the deck
    w = Wall((XV - .08, zs), (XV - .08, ZC)); part("Signs"); u0, u1 = word(w, "The friendliest store in town.", w.L - 3.05, Y1 + .09, 5.5, "hand"); w.b("METAL", u0 - .1, u1 + .1, Y1 + .0, Y1 + .05, -.03, .03, BLACK, back=True)


def vaults():
    """Four corrugated barrel vaults in front of the main hall, springing from a gutter beam over each column."""
    part("Canopy"); K, x0, x1, n = 7, XE - 1.0, XV, 4; W = (ZV - ZL) / n; Ys, R = lid(5.28), 1.10; y = lambda t: Ys + R * (1 - (2 * t - 1) ** 2); X = (1.0, 0, 0); col = srgb(206, 210, 214)
    for k in range(n):
        z0 = ZL + k * W; A = [(z0 + W * i / K, y(i / K)) for i in range(K + 1)]
        for (za, ya), (zb, yb) in zip(A, A[1:]):
            skin("CORR", [(x0, ya, za), (x1, ya, za), (x1, yb, zb), (x0, yb, zb)], col, UP, X); skin("CORR", [(x0, ya - .05, za), (x1, ya - .05, za), (x1, yb - .05, zb), (x0, yb - .05, zb)], tint(col, .80), (0, -1, 0), X)
            for x, o in ((x1, 1), (x1 - .07, -1), (x0, -1)): skin("METAL", [(x, ya - .20, za), (x, yb - .20, zb), (x, yb + .02, zb), (x, ya + .02, za)], TAUPE, (o, 0, 0))
        T("STUCCO", [(XE, Ys - .6, z0)] + [(XE, b - .06, a) for a, b in A] + [(XE, Ys - .6, z0 + W)], CREAM, X)                                                     # tympanum over the hall wall
        T("STUCCO", [(XE - .25, Ys - .7, z0)] + [(XE - .25, b - .06, a) for a, b in A] + [(XE - .25, Ys - .7, z0 + W)], tint(CREAM, .85), (-1.0, 0, 0))
        zc = z0 + W / 2; beam("METAL", (x1 - .3, Ys - .12, z0), (x1 - .3, Ys - .12, z0 + W), .05, .05, TAUPE); tube("METAL", [(x1 - .3, Ys - .12, zc), (x1 - .3, y(.5) - .1, zc)], .02, 4, TAUPE)
        for x in (XE + 1.1, XE + 2.6): tube("RUBBER", [(x, y(.5) - .06, zc), (x, Ys - .25, zc)], .012, 3, BLACK); cyl("METAL", (x, Ys - .22, zc), (x, Ys - .46, zc), .07, .24, 9, DARK, False); E("warm", [(x + .22 * math.cos(6.2832 * j / 9), Ys - .44, zc + .22 * math.sin(6.2832 * j / 9)) for j in range(9)], (0, -1, 0))
    for k in range(n + 1):
        z = ZL + k * W; beam("METAL", (x0, Ys - .10, z), (x1 - .02, Ys - .10, z), .24, .22, TAUPE, True); rafter((XE, Ys - .2, z), (x1 - .25, Ys - .2, z), .30, .12); post(x1 - .34, min(max(z, ZL + .15), ZV - .15), walk_y(x1 - .34, z), Ys - .2, .085)


def ledge(w, u0, u1, d=1.62):
    """White flat canopy on brackets along the hall, 3 m over the real walk."""
    part("Canopy"); v = lid(3.0); w.b("METAL", u0, u1, v - .22, v, 0, d, OFFW, bottom=False); w.q("METAL", u0, u1, v - .30, v - .22, d - .06, TAUPE); skin("SEAM", [w.p(u0, v - .22, d), w.p(u1, v - .22, d), w.p(u1, v - .22, 0), w.p(u0, v - .22, 0)], tint(OFFW, .8), (0, -1, 0), w.u); n = max(1, round((u1 - u0) / 3.2))
    for k in range(n): u = u0 + (u1 - u0) * (k + .5) / n; p = w.p(u, v - .235, d * .6); E("white", [add(p, comb((0, 0, 0), (a * .55, w.u), (b * .07, w.n))) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))], (0, -1, 0))


# ------------------------------------------------------------------------------------------------ the shell
def shell():
    """Every outer wall, parapet and roof. Returns the walls the site and interior hang things on."""
    low = lambda a, b, top, kind, n=1: (a, b, F, F + top, kind, n); up_e = (F + 5.10, F + 6.15); up_n = (F + 5.10, F + 6.40)
    Le, Ln = lid(8.72), lid(9.40); Re, Rc, Pc = lid(8.42), lid(4.75), lid(5.10)
    # --- lime block: the sign face towards the car park, and Division
    w = Wall((XE, ZT), (XE, ZN)); L = w.L; c0 = L - 8.85; eo = [(c0, L - .22, F + 1.0, F + 3.5, "front", 7)]; eu = [(L - k - .5, L - k + .5, *up_e, "win", 1) for k in (2.17, 4.65, 7.10, 9.05)]
    u = ZT - ZB0; facade(w, BASE, Le, eo + eu, "STUCCO", LIME, u0=u); facade(w, lid(5.5), Le, [], "STUCCO", LIME, False, u1=u); backed(w, eu, ("dusk", "dusk", "cream", "dusk")); coping(w, 0, L, Le, Re, OFFW, face="ROOF")
    joints(w, [L - 1.42, L - 3.4, L - 5.9, L - 8.1], [F + 6.42], F + 4.6, Le - .12, LIME); h = stepped_sign(w, L - 5.04, F + 7.18, 4.49, .03, .15); EW = w
    for k in (4.65, 3.53, 2.30, 1.11): gooseneck(w, L - k, F + 7.90)
    w = Wall((XE, ZN), (XNW, ZN)); no = [(.42, 2.62, F, F + 3.5, "door", 2), (2.90, 12.60, F + 1.0, F + 3.5, "front", 9)]; nu = [(k - .55, k + .55, *up_n, "win", 1) for k in (3.6, 5.9, 8.2, 10.4, 12.5)]
    facade(w, BASE, Le, no + nu, "STUCCO", LIME); backed(w, nu, ("dusk", "cream", "dusk", "dusk", "dusk")); coping(w, 0, w.L, Le, Re, OFFW, face="ROOF"); joints(w, [2.3, 4.75, 7.05, 9.3, 11.45, 14.6], [F + 6.9], F + 4.6, Le - .12, LIME); NW_ = w
    part("Signs"); S("ADDR", w.r(1.10, 1.94, F + 3.12, F + 3.48, -.02)); S("OPEN", w.r(3.15, 4.05, F + 2.60, F + 2.96, -.10)); S("OPEN", EW.r(L - 1.42, L - .52, F + 2.60, F + 2.96, -.10))
    # --- cream NW block, 1.1 m forward of the lime, with muntined windows on two levels
    w = Wall((XNW, ZNW), (XW, ZNW)); wo = [(k - .5, k + .5, F + .95, F + 3.35, "sash", 2) for k in (2.0, 5.0, 8.0, 10.9)]; wu = [(k - .5, k + .5, F + 5.05, F + 5.95, "sash", 2) for k in (2.0, 5.0, 8.0, 10.9)]
    facade(w, BASE, Ln, wo + wu, "STUCCO", CREAM, False, CHAR, trim=CREAM); backed(w, wo + wu, ("dusk", "dusk", "cream", "dusk")); coping(w, -.06, w.L, Ln, Re, OFFW, face="ROOF"); joints(w, [3.5, 6.5, 9.45], [F + 4.4], F + .1, Ln - .1, CREAM)
    r = Wall((XNW, ZN), (XNW, ZNW)); facade(r, BASE, Ln, [], "STUCCO", CREAM, False); part("Building"); r.b("METAL", -.36, r.L, Ln, Ln + .09, -.35, .06, OFFW, bottom=True, back=True); q = Wall((XW, ZN + .02), (XNW, ZN + .02)); q.q("STUCCO", 0, q.L, Re, Ln, .30, CREAM); q = Wall((XNW - .30, ZN + .3), (XNW - .30, ZNW)); q.q("STUCCO", 0, 1.3, Re, Ln, 0, CREAM)
    # --- east bump, lime like the block it touches
    w = Wall((XB, ZB1), (XB, ZB0)); bo = [(1.0, 4.6, F + 1.0, F + 3.4, "front", 3), (5.6, 9.2, F + 1.0, F + 3.4, "front", 3)]; top = lid(5.62)
    facade(w, BASE, top, bo, "STUCCO", LIME); coping(w, 0, w.L, top, lid(5.30), OFFW); joints(w, [5.1], [F + 3.9], F + 1.0, top - .1, LIME)
    for a, b in (((XB, ZB0), (XE, ZB0)), ((XE, ZB1), (XB, ZB1))): r = Wall(a, b); facade(r, BASE, top, [], "STUCCO", LIME); coping(r, 0, r.L, top, lid(5.30), OFFW)
    # --- main hall: glazing under the white ledge, then the two doors and shop windows under the vaults
    w = Wall((XE, ZS), (XE, ZB1)); L = w.L; o = [(.9, 4.7, F + 1.0, F + 2.36, "win", 3), (5.5, 9.0, F + 1.0, F + 2.36, "win", 3), low(10.9, 13.3, 3.3, "door", 2), (15.0, 19.0, F + .7, F + 3.6, "front", 3), (19.9, 23.9, F + .7, F + 3.6, "front", 3), low(25.0, 28.6, 3.6, "door", 4), (L - 6.7, L - .5, F + .55, F + 2.40, "win", 5)]
    facade(w, BASE, Pc, o, "STUCCO", CREAM); CW = w; part("Building"); w.b("CONC", 9.3, 10.9, F - .4, F + .35, 0, .05, OFFW); [w.b("CONC", a, b, F - .4, F + .35, 0, .05, OFFW) for a, b in ((0, 9.3), (13.3, 25.0), (28.6, L))]
    for a, b in ((0, 9.68), (29.28, L)): coping(w, a, b, Pc, Rc, OFFW); ledge(w, a, b - (.02 if a == 0 else 0))
    for a, b, n in ((.9, 4.7, 3), (5.5, 9.0, 3), (L - 6.7, L - .5, 5)): part("Building"); [w.b("METAL", a + (b - a) * k / n - .03, a + (b - a) * k / n + .03, F + 1.0 if a < 9 else F + .55, F + 2.38, -.13, -.05, ALU, top=False) for k in range(1, n)]
    stepped_sign(w, 24.95, F + 4.28, 3.6, .03, .12); part("Signs"); S("HOURS", w.r(24.30, 24.72, F + 1.35, F + 1.77, .012)); S("DECAL", w.r(28.85, 29.15, F + 1.2, F + 1.65, .012))
    # --- south block and SW annex: cream stucco in front, painted block behind
    Ls, Rs = lid(8.80), lid(8.45); w = Wall((XE - .1, ZE), (XE - .1, ZS)); facade(w, BASE, Ls, [(9.0, 10.1, F, F + 2.2, "steel", 1), (12.0, 16.4, F + 1.0, F + 2.36, "win", 1)], "STUCCO", CREAM, False); backed(w, [(12.0, 16.4, F + 1.0, F + 2.36)], "cream"); SE = w
    coping(w, 0, w.L, Ls, Rs, OFFW); joints(w, [4.5, 9.0, 13.5], [F + 3.6, F + 6.0], F + 2.8, Ls - .1, CREAM); part("Building"); w.b("CONC", 0, 9.0, BASE, F + .35, 0, .05, OFFW); w.b("CONC", 10.1, w.L, BASE, F + .35, 0, .05, OFFW); ledge(w, 4.6, w.L - .02); [w.b("METAL", u - .03, u + .03, F + 1.0, F + 2.36, -.13, -.05, ALU, top=False) for u in (13.45, 14.95)]
    part("Building"); T("STUCCO", [(XE - .1, BASE, ZS), (XE, BASE, ZS), (XE, Pc + .09, ZS), (XE - .1, Pc + .09, ZS)], CREAM, (0, 0, 1.0))      # the hall stands 10 cm proud here
    w = Wall((XW, ZE), (XE - .1, ZE)); g = lambda u: dem(*w.p(u, 0, .5)[::2]) + LOT + .01; so = [(5.1, 7.6, g(6.3), g(6.3) + 3.0, "roll", 1), (8.2, 10.7, g(9.4), g(9.4) + 3.0, "roll", 1), (11.7, 12.8, g(12.2), g(12.2) + 2.2, "steel", 1), (24.0, 25.1, g(24.5), g(24.5) + 2.2, "steel", 1)]
    facade(w, BASE, Ls, so, "CMU", CREAM, False); coping(w, 0, w.L, Ls, Rs, OFFW); SW = w
    w = Wall((XE - .1, ZS), (XW, ZS)); facade(w, Rc - .1, Ls, [], "STUCCO", CREAM, False); coping(w, 0, w.L, Ls, Rs, OFFW)
    w = Wall((XW, ZNW), (XW, ZE)); a, b = ZT2 - ZNW, ZS - ZNW; facade(w, BASE, Ln, [], "CMU", CREAM, False, u1=a); facade(w, BASE, Pc, [(a + 4.0, a + 5.1, dem(XW, ZT2 + 4.5) + LOT, dem(XW, ZT2 + 4.5) + 2.3, "steel", 1)], "CMU", CREAM, False, u0=a, u1=b); facade(w, lid(4.6), Ls, [], "CMU", CREAM, False, u0=b)
    for p, q, t, r in ((0, a, Ln, Re), (a, b, Pc, Rc), (b, w.L, Ls, Rs)): coping(w, p, q, t, r, OFFW)
    Pa, Ra = lid(4.92), lid(4.70)
    for p, q in (((XA, ZAN), (XA, ZAS)), ((XW, ZAN), (XA, ZAN)), ((XA, ZAS), (XW, ZAS)), ((XW, ZAS), (XW, ZE))): w = Wall(p, q); ops = [(4.6, 5.8, dem(XW - 2, ZAS) + LOT, dem(XW - 2, ZAS) + 2.3, "steel", 1)] if q == (XW, ZAS) else []; facade(w, BASE, Pa, ops, "CMU", CREAM, False); coping(w, 0, w.L, Pa, Ra, OFFW)
    for a, b in ((.5, 6.9),): w = Wall((XA, ZAS), (XW, ZAS)); part("Canopy"); w.b("METAL", a, b, lid(2.9), lid(3.0), 0, 1.7, OFFW, bottom=True)
    # --- the tall block's inner faces, stepping round the hall roof
    for p, q in (((XT, ZT), (XE, ZT)), ((XT, ZT1), (XT, ZT)), ((XT2, ZT1), (XT, ZT1)), ((XT2, ZT2), (XT2, ZT1)), ((XW, ZT2), (XT2, ZT2))): w = Wall(p, q); facade(w, Rc - .1, Le, [], "STUCCO", CREAM, False); coping(w, 0, w.L, Le, Re, OFFW)
    i = .2; decks = [(XW + i, XE - i, ZN + .3, ZT - i, Re), (XW + i, XT - i, ZT - i, ZT1 - i, Re), (XW + i, XT2 - i, ZT1 - i, ZT2 - i, Re), (XT, XE - i, ZT, ZT1, Rc), (XT2, XE - i, ZT1, ZT2, Rc), (XW + i, XE - i, ZT2, ZS, Rc), (XW + i, XE - .1 - i, ZS + i, ZE - i, Rs), (XA + i, XW, ZAN + i, ZAS - i, Ra), (XE - .1, XB - i, ZB0 + i, ZB1 - i, lid(5.30)), (XW + i, XNW - .3, ZNW + .3, ZN + .3, Re)]
    for x0, x1, z0, z1, y in decks: part("Roof"); flat("ROOF", x0, x1, z0, z1, y); mark("FLOOR", ((x0 + x1) / 2, y - .125, (z0 + z1) / 2), AXES, (x1 - x0, .25, z1 - z0))
    return dict(EW=EW, N=NW_, CW=CW, SE=SE, SW=SW, Re=Re, Rc=Rc, Rs=Rs, Ra=Ra, top=Ln)


# ------------------------------------------------------------------------------------------------ roof plant, positions read off the ortho
def exhaust(x, z, y, h=.55, r=.30):
    """Upblast kitchen fan on a curb."""
    box("METAL", (x, y + .15, z), (2 * r + .1, .30, 2 * r + .1), GALV, skip="b"); tube("METAL", [(x, y + .30, z), (x, y + .30 + h * .6, z), (x, y + .30 + h, z)], [r * .7, r * 1.15, r * .55], 6, GALV, False); E("black", [(x + r * .5 * math.cos(6.2832 * k / 6), y + .29 + h, z + r * .5 * math.sin(6.2832 * k / 6)) for k in range(6)], UP)


def rtu(x, z, y, sx, sz, h, fans=(), col=OFFW, lift=.30):
    """Packaged unit on a curb. fans: (dx, dz, radius) as shares of the size."""
    box("METAL", (x, y + lift / 2, z), (sx * .9, lift, sz * .9), STEELG, skip="bt"); box("METAL", (x, y + lift + h / 2, z), (sx, h, sz), col)
    for s in (-1, 1): S("GRILLE", [(x + s * (sx / 2 + .005), y + lift + .12, z + s * sz * .40), (x + s * (sx / 2 + .005), y + lift + .12, z - s * sz * .40), (x + s * (sx / 2 + .005), y + lift + h * .86, z - s * sz * .40), (x + s * (sx / 2 + .005), y + lift + h * .86, z + s * sz * .40)])
    for a, b, r in fans: cx, cz, t = x + a * sx, z + b * sz, y + lift + h; cyl("METAL", (cx, t, cz), (cx, t + .10, cz), r, r, 9, STEELG, False); S("FAN", [(cx + p * r * .9, t + .08, cz - q * r * .9) for p, q in ((-1, -1), (1, -1), (1, 1), (-1, 1))])
    mark("PROP", (x, y + (lift + h) / 2, z), AXES, (sx, lift + h, sz))


def skylight(x, z, y, sx, sz, pyramid=False):
    part("Roof"); box("METAL", (x, y + .14, z), (sx, .28, sz), OFFW, skip="bt"); P = [(x + a * sx / 2, y + .28, z + b * sz / 2) for a, b in ((-1, 1), (1, 1), (1, -1), (-1, -1))]
    if pyramid: [E("ice", [P[i], P[(i + 1) % 4], (x, y + .28 + .3 * sx, z)], (P[i][0] + P[(i + 1) % 4][0] - 2 * x, sx, P[i][2] + P[(i + 1) % 4][2] - 2 * z)) for i in range(4)]
    else: E("ice", P, UP)


def duct(pts, y, s=.5):
    """Square galvanised duct on sleepers."""
    part("Roof")
    for p, q in zip(pts, pts[1:]): beam("METAL", (p[0], y + .25 + s / 2, p[1]), (q[0], y + .25 + s / 2, q[1]), s, s, GALV, True); box("WOOD", ((p[0] + q[0]) / 2, y + .125, (p[1] + q[1]) / 2), (s + .2, .25, s + .2), WOODY, skip="b")


def roof(H):
    Re, Rc, Rs, Ra = H["Re"], H["Rc"], H["Rs"], H["Ra"]; part("Roof")
    for px, ys in ((510, (717, 764, 812, 874, 953, 1012)), (583, (717, 764, 812, 874, 953, 1012)), (638, (717, 764, 812, 874, 953, 1012))): [skylight(*ortho(px, y), Rc, 2.25, 1.15) for y in ys]
    for px, py, a, b in ((566, 289, 2.2, 1.1), (650, 289, 2.2, 1.1), (722, 289, 2.2, 1.1), (437, 332, 2.2, 1.1), (462, 420, 1.1, 2.4), (462, 580, 1.1, 2.4)): skylight(*ortho(px, py), Re, a, b)
    for px, py in ((455, 290), (602, 275), (680, 308), (412, 398), (530, 440), (445, 490), (530, 600)): exhaust(*ortho(px, py), Re)
    for px, py in ((735, 540), (709, 712)): x, z = ortho(px, py); rtu(x, z, Rc, 1.7, 1.4, .8)
    for px, py, y in ((768, 332, Re), (786, 345, Re), (405, 485, Re), (778, 590, Rc), (700, 617, Rc), (728, 1165, Rs - .6), (748, 1240, Rs), (738, 1250, Rs), (344, 1295, Ra), (408, 1252, Rs)): x, z = ortho(px, py); tube("METAL", [(x, y - .05, z), (x, y + .55, z), (x, y + .56, z), (x, y + .72, z)], [.10, .10, .20, .05], 4, GALV)
    # condenser on rusty dunnage, and the cooling well with its round stack beside it
    x, z = ortho(745, 434); rtu(x, z, Rc + .25, 2.7, 4.0, 1.30, ((-.26, .36, .36), (.0, .36, .36), (.26, .36, .36)), srgb(166, 182, 190), .35)
    for s in (-1, 1): beam("METAL", (x + s * 1.9, Rc + .22, z - 2.7), (x + s * 1.9, Rc + .22, z + 2.7), .18, .24, RUST, True); beam("METAL", (x - 2.2, Rc + .42, z + s * 2.3), (x + 2.2, Rc + .42, z + s * 2.3), .14, .20, RUST, True)
    for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1)): beam("METAL", (x + a * 1.9, Rc, z + b * 2.3), (x + a * 1.9, Rc + 1.5, z + b * 2.3), .09, .09, RUST, True)
    x, z = ortho(628, 448); box("PAINT", (x, Rc + .18, z), (4.3, .36, 7.6), srgb(92, 84, 76), skip="b"); mark("PROP", (x, Rc + 1.2, z), AXES, (4.3, 2.4, 7.6))
    for a, b, r, h in ((-.7, -.9, 1.25, 2.2), (-.7, 2.1, .95, 1.5)): cyl("METAL", (x + a, Rc + .36, z + b), (x + a, Rc + .36 + h, z + b), r, r, 14, OFFW, False); S("FAN", [(x + a + p * r * .98, Rc + .34 + h, z + b - q * r * .98) for p, q in ((-1, -1), (1, -1), (1, 1), (-1, 1))])
    for b in (-2.6, -.6, 1.4, 3.0): tube("STEEL", [(x + 1.3, Rc + .36, z + b), (x + 1.3, Rc + 1.3, z + b), (x - .2, Rc + 1.3, z + b)], .10, 6, GALV)
    for s in (-1, 1): beam("METAL", (x + s * 2.0, Rc + 1.55, z - 3.7), (x + s * 2.0, Rc + 1.55, z + 3.7), .06, .06, OFFW, True); [beam("METAL", (x + s * 2.0, Rc + .3, z + q), (x + s * 2.0, Rc + 1.55, z + q), .06, .06, OFFW) for q in (-3.7, 0, 3.7)]
    # grey-roofed plant room and the white pipe frame west of it
    x0, z0 = ortho(425, 912); x1, z1 = ortho(474, 1058); z1 = min(z1, ZS - .05); y = lid(7.55); part("Building"); cx, cz = (x0 + x1) / 2, (z0 + z1) / 2
    for a, b in (((x0, z1), (x1, z1)), ((x1, z1), (x1, z0)), ((x1, z0), (x0, z0)), ((x0, z0), (x0, z1))): w = Wall(a, b); w.q("SEAM", 0, w.L, Rc, y, 0, STEELG); solid(w, 0, w.L, Rc, y, -.2, 0)
    w = Wall((x1, z1), (x1, z0)); S("GRILLE", w.r(1.0, 3.2, Rc + .6, y - .5, .01)); S("GRILLE", w.r(4.6, 6.8, Rc + .6, y - .5, .01)); part("Roof"); skin("SEAM", [(x0 - .15, y + .02, z1), (x1 + .15, y + .22, z1), (x1 + .15, y + .22, z0 - .15), (x0 - .15, y + .02, z0 - .15)], CHAR, UP, (0, 0, 1.0)); box("METAL", (cx, y + .04, z0 - .1), (x1 - x0 + .3, .2, .1), CHAR, skip="")
    a, b = ortho(392, 950); c, d = ortho(424, 1050)
    for z in (b, (b + d) / 2, d - .1): beam("METAL", (a, Rc + .9, z), (c, Rc + .9, z), .16, .12, OFFW); beam("METAL", (a, Rc, z), (a, Rc + .9, z), .10, .10, OFFW)
    beam("METAL", (a, Rc + 1.02, b), (a, Rc + 1.02, d), .16, .12, OFFW, True)
    # south block: two twin-fan units, two long air handlers, the intake box and the insulated ducts between them
    dz = -.9; at = lambda px, py: (ortho(px, py)[0], ortho(px, py)[1] + dz)
    for px in (560, 678): x, z = at(px, 1142); rtu(x, z, Rs, 2.3, 2.7, 1.15, ((.28, -.22, .34), (.28, .22, .34)))
    for px in (505, 553): x, z = at(px, 1242); rtu(x, z, Rs, 1.35, 4.0, 1.05, (), srgb(178, 192, 200))
    x, z = at(625, 1282); rtu(x, z, Rs, 4.1, 1.5, 1.3, ((-.25, 0, .5), (.25, 0, .5)), srgb(178, 192, 200)); x, z = at(474, 1138); rtu(x, z, Rs, 1.6, 3.4, 1.5, (), srgb(178, 192, 200)); x, z = at(462, 1305); box("STUCCO", (x, Rs + .5, z), (2.5, 1.0, 3.2), OFFW); mark("PROP", (x, Rs + .5, z), AXES, (2.5, 1.0, 3.2))
    duct([at(393, 1095), at(393, 1180), at(590, 1180), at(590, 1262)], Rs, .55); exhaust(*at(625, 1205), Rs, .6, .42); exhaust(*at(733, 1160), Rs); skylight(*at(681, 1242), Rs, 2.2, 1.1)


# ------------------------------------------------------------------------------------------------ the store inside
def gondola(x, z, L, axis, H=1.55):
    """Two-sided dry-goods aisle: shelves of stock over price rails, with stocked end caps."""
    part("Interior"); A = (1, 0) if axis == "x" else (0, 1); n0 = (A[1], A[0]); R = AXES if axis == "x" else ((0, 0, 1.0), UP, (-1.0, 0, 0)); box("METAL", (x, F + .07, z), (L, .14, .86), CHAR, R); st = (H - .17) / 4
    for s in (-1, 1):
        w = face_wall((x, z), (n0[0] * s, n0[1] * s), L)
        for k in range(4):
            v, d = F + .17 + st * k, .41 - .035 * k; a = RNG.random() * .4; b = .25 * ((k + s) % 4); w.q("*white" if k % 2 else "*cream", 0, L, v - .03, v + .012, d + .01); S("SHELF", w.r(0, L, v + .015, v + st - .04, d), sub=(a, b, min(1, a + L / 7), b + .25))
        skin("PAINT", [w.p(0, F + H, .30), w.p(L, F + H, .30), w.p(L, F + H, 0), w.p(0, F + H, 0)], OFFW, UP); e = face_wall((x + A[0] * s * L / 2, z + A[1] * s * L / 2), (A[0] * s, A[1] * s), .80); e.q("METAL", 0, .80, F + .14, F + H, .0, OFFW)
        for k in range(3): S("SHELF", e.r(.04, .76, F + .2 + k * .44, F + .58 + k * .44, .01), sub=(.2 * k, .25 * k, .2 * k + .18, .25 * k + .25))
    mark("PROP", (x, F + H / 2, z), R, (L + .1, H, .86))


def face_wall(c, n, W):
    """Wall frame on one face of an object: c = (x, z) of the face centre, n = outward (x, z)."""
    u = (n[1], -n[0]); return Wall((c[0] - u[0] * W / 2, c[1] - u[1] * W / 2), (c[0] + u[0] * W / 2, c[1] + u[1] * W / 2))


def coolers(w, u0, n, dw=.8):
    """Glass-door coolers: a lit header over framed doors with stocked shelves behind."""
    part("Interior"); u1 = u0 + n * dw; D = .72; w.b("PAINT", u0 - .05, u1 + .05, F + 2.06, F + 2.40, 0, D + .03, DARK); w.q("*ice", u0, u1, F + 2.14, F + 2.32, D + .034); w.b("METAL", u0 - .05, u1 + .05, F, F + .14, 0, D, CHAR)
    for s, u in ((-1, u0 - .05), (1, u1 + .05)): skin("PAINT", [w.p(u, F + .14, 0), w.p(u, F + .14, D), w.p(u, F + 2.06, D), w.p(u, F + 2.06, 0)], DARK, sc(w.u, s))
    for v in (F + .14, F + 1.99): w.b("METAL", u0, u1, v, v + .07, D - .05, D + .02, ALU, ends=False, bottom=v > F + 1)
    for k in range(n + 1): u = u0 + k * dw; w.b("METAL", u - .03, u + .03, F + .21, F + 1.99, D - .05, D + .02, ALU, top=False)
    for k in range(n): u = u0 + k * dw; a = (k % 6) / 6; S("COOLER", w.r(u + .03, u + dw - .03, F + .2, F + 2.0, D - .22), sub=(a, 0, a + .1665, 1)); glass(w.r(u + .03, u + dw - .03, F + .21, F + 1.99, D), w.n); w.q("METAL", u + .08, u + .11, F + .85, F + 1.35, D + .05, BLACK)
    mark("BOX", w.p((u0 + u1) / 2, F + 1.2, D / 2), (w.u, UP, w.n), (u1 - u0 + .1, 2.4, D))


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


def checkout(x, z, num, t=0.0, trim=CHAR):
    """Checkout lane along local z: belt, screen, sweet rack, bagging end and a lit lane number on a pole."""
    part("Interior"); R = yaw(t); P = lambda a, h, b: comb((x, F + h, z), (a, R[0]), (b, R[2])); box("PAINT", P(0, .44, 0), (.78, .88, 2.6), trim, R); box("RUBBER", P(0, .90, -.45), (.56, .04, 1.5), BLACK, R); box("STEEL", P(0, .90, .80), (.70, .05, .9), GALV, R)
    box("PAINT", P(.28, 1.26, .35), (.05, .32, .40), BLACK, R, ""); S("TILL", [P(.25, 1.12, .17), P(.25, 1.12, .53), P(.25, 1.40, .53), P(.25, 1.40, .17)]); beam("METAL", P(.28, .88, .35), P(.28, 1.12, .35), .05, .05, DARK)
    beam("METAL", P(-.30, .88, 1.1), P(-.30, 2.25, 1.1), .05, .05, ALU); box("*lime", P(-.30, 2.40, 1.1), (.34, .34, .16), WHITE, R, "")
    for s in (1, -1): S("NUM", [P(-.30 - .13 * s, 2.27, 1.1 + .085 * s), P(-.30 + .13 * s, 2.27, 1.1 + .085 * s), P(-.30 + .13 * s, 2.53, 1.1 + .085 * s), P(-.30 - .13 * s, 2.53, 1.1 + .085 * s)], sub=((num % 8) / 8, 0, (num % 8 + 1) / 8, 1))
    for h in (.10, .36, .62): S("SHELF", [P(-.394, h, -.9), P(-.394, h, 1.0), P(-.394, h + .22, 1.0), P(-.394, h + .22, -.9)], sub=(.1 * num % .5, .5, .1 * num % .5 + .4, .75))
    mark("PROP", P(0, .5, 0), R, (.8, 1.0, 2.6))


def dept_signs(w, items, v, d):
    """Hanging department boards: (section 0-5, u)."""
    part("Signs")
    for k, u in items:
        a = (k / 6 + .002, 0, (k + 1) / 6 - .002, 1); w.b("PAINT", u - .84, u + .84, v - .04, v + .64, d - .06, d, BLACK, bottom=True, back=True); S("DEPT", w.r(u - .80, u + .80, v, v + .60, d + .004), sub=a)
        for e in (-.6, .6): beam("METAL", w.p(u + e, v + .64, d - .03), w.p(u + e, v + 1.0, d - .03), .02, .02, DARK)


def service_case(w, u0, u1, reg="BREAD"):
    """Curved-glass deli or bakery case along a wall, with menu boards over it."""
    part("Interior"); w.b("PAINT", u0, u1, F, F + .55, 1.3, 2.2, DARK); w.b("STEEL", u0, u1, F + .55, F + .60, 1.3, 2.22, GALV); n = max(1, round((u1 - u0) / 2.2)); W = (u1 - u0) / n
    for k in range(n):
        a = u0 + k * W; S(reg, [w.p(a + .03, F + .62, 2.1), w.p(a + W - .03, F + .62, 2.1), w.p(a + W - .03, F + 1.05, 1.45), w.p(a + .03, F + 1.05, 1.45)]); S("MENU", w.r(a + .15, a + W - .15, F + 2.2, F + 2.85, .06)); w.b("WOOD", a + .10, a + W - .10, F + 2.15, F + 2.90, 0, .05, tint(WOODY, .7), bottom=True)
    glass([w.p(u0, F + .60, 2.2), w.p(u1, F + .60, 2.2), w.p(u1, F + 1.22, 2.0), w.p(u0, F + 1.22, 2.0)], w.n); w.b("STEEL", u0, u1, F + 1.22, F + 1.27, 1.3, 2.05, GALV, bottom=True); w.b("*warm", u0 + .05, u1 - .05, F + 1.19, F + 1.215, 1.9, 1.96, bottom=True); solid(w, u0, u1, F, F + 1.3, 1.3, 2.2, "PROP")


def glulam(x0, x1, y0, y1, z, w):
    """Laminated ceiling beam along x, grain lengthwise; its top is hidden by the ceiling."""
    X, c = (1.0, 0, 0), tint(WOODY, .85)
    for s in (-1, 1): T("WOOD", [(x0, y0, z + s * w / 2), (x1, y0, z + s * w / 2), (x1, y1, z + s * w / 2), (x0, y1, z + s * w / 2)], c, (0, 0, s), X, (0, .5))
    T("WOOD", [(x0, y0, z - w / 2), (x1, y0, z - w / 2), (x1, y0, z + w / 2), (x0, y0, z + w / 2)], tint(c, .85), (0, -1, 0), X, (0, .25))


def interior():
    """One open sales floor behind the glass: produce by the doors, tills, aisles, bakery and deli along the back, coolers at the south end, cafe at the corner."""
    part("Interior"); xb, zs = -1868.0, ZS - .25; flat("FLOOR", xb, XE, ZN, zs, F); flat("FLOOR", XE, XB, ZB0, ZB1, F); flat("CEIL", xb, XE, ZN, zs, C, WHITE, False); flat("CEIL", XE, XB, ZB0, ZB1, C, WHITE, False)
    for x0, x1, z0, z1 in ((XW, XE, ZN, ZS), (XE, XB, ZB0, ZB1)): mark("FLOOR", ((x0 + x1) / 2, F - .15, (z0 + z1) / 2), AXES, (x1 - x0, .30, z1 - z0))
    back, south = Wall((xb, zs), (xb, ZN)), Wall((XE, zs), (xb, zs))
    for w in (back, south): w.q("INWALL", 0, w.L, F, C); w.q("PAINT", 0, w.L, F + 2.95, F + 3.10, .01, LIME); solid(w, 0, w.L, F, C, -.2, 0)
    for z in [ZN + 2.4 + 4.75 * k for k in range(12)]: part("Interior"); glulam(xb, XE - .24, C - .44, C, z, .20); [E("white", [(x + a * .85, C - .46, z + 1.1 + b * .09) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))], (0, -1, 0)) for x in (-1865.0, -1860.0, -1855.0)]
    for x in (-1859.6,): [tube("METAL", [(x, F, z), (x, C - .44, z)], .09, 7, OFFW) for z in (ZN + 11.9, ZN + 26.15, ZN + 40.4)]
    # cafe in the glass corner, with its counter against the back wall
    for x, z, t in ((-1853.3, 660.6, .3), (-1853.3, 663.9, 1.2), (-1858.6, 659.0, 2.0)): table(x, z, F, LIME, 2, t, inside=True)
    service_case(back, back.L - 10.2, back.L - 3.4, "BREAD"); service_case(back, back.L - 24.0, back.L - 15.2, "BREAD"); dept_signs(back, ((3, back.L - 6.8), (1, back.L - 19.6), (4, back.L - 31.0), (2, back.L - 45.0)), F + 3.14, .34)
    for k in range(3): u = back.L - 29.0 - 5.2 * k; part("Interior"); back.b("PAINT", u - 4.6, u, F, F + .35, 0, .9, CHAR); S("SHELF", back.r(u - 4.55, u - .05, F + .4, F + 2.3, .62)); back.b("*warm", u - 4.6, u, F + 2.32, F + 2.42, .6, .9, bottom=True); solid(back, u - 4.6, u, F, F + 2.4, 0, .9, "PROP")
    coolers(south, 1.0, 12)
    for x, z, k in ((-1854.9, 671.5, 0), (-1854.9, 675.2, 3), (-1858.3, 673.4, 5), (-1854.9, 680.2, 2)): produce_table(x, z, F, 2.4, "z" if x > -1856 else "x", k)
    for k, z in enumerate((689.6, 692.6, 695.6, 698.6)): checkout(-1856.4, z, k, math.pi / 2)
    for x, z in ((-1863.2, 684.0), (-1863.2, 687.2), (-1863.2, 690.4), (-1863.2, 693.6), (-1863.2, 696.8), (-1863.2, 700.0)): gondola(x, z, 5.2, "x")
    for x, z in ((-1857.5, 704.6), (-1857.5, 707.6)): gondola(x, z, 6.0, "x")
    w = Wall((-1858.6, 685.2), (-1858.6, 668.2)); dept_signs(w, ((0, 8.6),), F + 2.85, 0.0)


# ------------------------------------------------------------------------------------------------ walks, car park, planting, street furniture
def walk_in(z): return XB if ZB0 < z < ZB1 else XE


def walk_y(x, z):
    """Top of the east walk: level with the floor at the wall, down to the kerb at the car park."""
    a = walk_in(z); e = dem(XV, z) + WALK; return F - .012 + (e - F + .012) * min(max((x - a) / (XV - .02 - a), 0), 1)


def slab(P, col=WHITE, name="WALK"):
    """Tilted paving quad with its collider. P: SW, SE, NE, NW corners (x, y, z)."""
    a, b, c, d = P; T(name, P, col, UP); X, Z = sub(b, a), sub(a, d); up = unit(cross(Z, X)); m = sc(add(add(a, b), add(c, d)), .25); ux = unit(X); mark("FLOOR", comb(m, (-.15, up)), (ux, up, cross(ux, up)), (norm(X), .30, norm(Z)))


def drape(name, x0, x1, z0, z1, lift, col, step=9.0):
    """Ground sheet following the DEM."""
    nx, nz = max(1, math.ceil((x1 - x0) / step)), max(1, math.ceil((z1 - z0) / step)); g = lambda x, z: (x, dem(x, z) + lift, z)
    for i in range(nx):
        for j in range(nz): a, b, c, d = x0 + (x1 - x0) * i / nx, x0 + (x1 - x0) * (i + 1) / nx, z0 + (z1 - z0) * j / nz, z0 + (z1 - z0) * (j + 1) / nz; T(name, [g(a, d), g(b, d), g(b, c), g(a, c)], col, UP)


def stripe(a, b, w=.10, col=WLINE, lift=.012):
    """Painted line on the asphalt between two (x, z) points."""
    L = math.hypot(b[0] - a[0], b[1] - a[1]); n = (-(b[1] - a[1]) / L * w / 2, (b[0] - a[0]) / L * w / 2); k = max(1, math.ceil(L / 6)); q = [(a[0] + (b[0] - a[0]) * i / k, a[1] + (b[1] - a[1]) * i / k) for i in range(k + 1)]; g = lambda p, s: (p[0] + s * n[0], dem(p[0] + s * n[0], p[1] + s * n[1]) + LOT + lift, p[1] + s * n[1])
    for p, r in zip(q, q[1:]): T("PAINT", [g(p, 1), g(p, -1), g(r, -1), g(r, 1)], col, UP)


def hatch(x0, x1, z0, z1, n=6, col=WLINE):
    for z in (z0, z1): stripe((x0, z), (x1, z), .10, col)
    for k in range(n): x = x0 + (x1 - x0 - .9) * (k + .5) / n; stripe((x, z1 - .05), (x + .9, z0 + .05), .14, col)


def stencil(x, z, s, reg="ADA"):
    """Pavement marking read from the aisle."""
    g = lambda a, b: (x + a * s / 2, dem(x, z) + LOT + .016, z + b * s / 2); S(reg, [g(1, 1), g(1, -1), g(-1, -1), g(-1, 1)])


def bed(x0, x1, z0, z1, plants, h=.42, r=.72):
    """Kerbed planter island: concrete kerb, bark mulch, clipped shrubs."""
    part("Site"); y = lambda x, z: dem(x, z) + LOT + .16; k = .15; n = max(1, math.ceil((z1 - z0) / 14)); zs = [z0 + (z1 - z0) * i / n for i in range(n + 1)]
    for a, b in zip(zs, zs[1:]):
        T("SOIL", [(x0 + k, y(x0, b) - .03, b), (x1 - k, y(x1, b) - .03, b), (x1 - k, y(x1, a) - .03, a), (x0 + k, y(x0, a) - .03, a)], WHITE, UP, (0, 0, 1.0))
        for p, q, o in ((x0, x0 + k, -1), (x1, x1 - k, 1)): T("CONC", [(p, y(p, b), b), (q, y(p, b), b), (q, y(p, a), a), (p, y(p, a), a)], OFFW, UP, (0, 0, 1.0)); T("CONC", [(p, y(p, a) - .3, a), (p, y(p, b) - .3, b), (p, y(p, b), b), (p, y(p, a), a)], tint(OFFW, .9), (o, 0, 0))
    for p, q, o in ((z0, z0 + k, -1), (z1, z1 - k, 1)): T("CONC", [(x0, y(x0, p), p), (x1, y(x1, p), p), (x1, y(x1, p), q), (x0, y(x0, p), q)], OFFW, UP); T("CONC", [(x0, y(x0, p) - .3, p), (x1, y(x1, p) - .3, p), (x1, y(x1, p), p), (x0, y(x0, p), p)], tint(OFFW, .9), (0, 0, o))
    for i in range(plants): t = (i + .5) / plants; x = x0 + (x1 - x0) * (.5 + .22 * (-1) ** i * (1 if x1 - x0 > 2 else .2)); z = z0 + .4 + (z1 - z0 - .8) * t; part("Plants"); blob((x, y(x, z) - .06, z), r * RNG.uniform(.85, 1.15), h * RNG.uniform(1.3, 2.3), (GREEN, GREEN2, tint(GREEN, .8), tint(GREEN2, .85))[i % 4], 6, x0 < -1835 and z0 < 660)
    mark("PROP", ((x0 + x1) / 2, y(x0, (z0 + z1) / 2) + .1, (z0 + z1) / 2), AXES, (x1 - x0, .5, z1 - z0))


def sapling(x, z, y, h, col):
    """Small multi-stem tree: trunk, two limbs, three leaf masses."""
    part("Plants"); tube("BARK", [(x, y, z), (x + .08, y + h * .55, z), (x - .05, y + h * .9, z + .1)], [.05, .035, .015], 5, RUST); tube("BARK", [(x + .05, y + h * .35, z), (x + .55, y + h * .75, z - .2)], [.03, .012], 4, RUST)
    for a, b, c, r in ((0, .58, 0, .75), (.45, .50, -.2, .55), (-.35, .46, .25, .55)): blob((x + a, y + h * b, z + c), r, h * .34, col, 6, True)


def bike_rack(x, z, y, t, col=GALV):
    """Inverted-U staple."""
    part("Props"); R = yaw(t); P = lambda a, h: comb((x, y + h, z), (a, R[0])); tube("METAL", [P(-.38, 0), P(-.38, .66), P(-.26, .84), P(.26, .84), P(.38, .66), P(.38, 0)], .032, 4, col)
    mark("PROP", P(0, .42), R, (.82, .84, .10))


def bicycle(x, z, y, t, col):
    """City bike leaning at a rack: two wheels, diamond frame, fork, bars, saddle."""
    part("Props"); R = yaw(t); P = lambda a, h, b=0.0: comb((x, y + h, z), (a, R[0]), (b + .07 * h, R[2]))
    for c in (-.52, .52): tube("RUBBER", [P(c + .33 * math.cos(6.2832 * k / 10), .34 + .33 * math.sin(6.2832 * k / 10)) for k in range(11)], .02, 3, BLACK); [tube("STEEL", [P(c - .32 * math.cos(a), .34 - .32 * math.sin(a)), P(c + .32 * math.cos(a), .34 + .32 * math.sin(a))], .004, 3, CHROME) for a in (.5, 2.1)]
    bb, st, hd, rr, fr = P(-.10, .30), P(-.22, .80), P(.36, .82), P(-.52, .34), P(.52, .34)
    for a, b in ((bb, st), (bb, hd), (st, hd), (bb, rr), (st, rr), (hd, fr)): tube("PAINT", [a, b], .02, 3, col)
    tube("PAINT", [hd, P(.33, .98)], .014, 4, DARK); beam("RUBBER", P(.33, .98, -.27), P(.33, .98, .27), .03, .03, BLACK, True); box("RUBBER", P(-.24, .88), (.24, .05, .13), BLACK, R, "")


def trash_can(x, z, y, col):
    cyl("PAINT", (x, y, z), (x, y + .86, z), .27, .29, 8, col, False); cyl("PAINT", (x, y + .86, z), (x, y + .94, z), .31, .31, 8, DARK, False); cyl("PAINT", (x, y + .94, z), (x, y + 1.08, z), .31, .10, 8, DARK); mark("PROP", (x, y + .54, z), AXES, (.6, 1.08, .6))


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


def bollard(x, z, y, col=SAFETY, h=1.0):
    part("Props"); tube("PAINT", [(x, y - .05, z), (x, y + h, z), (x, y + h + .06, z)], [.085, .085, .045], 6, col, True); tube("RUBBER", [(x, y + .62, z), (x, y + .72, z)], .089, 6, OFFW); mark("BOLLARD", (x, y, z), AXES, (.18, h, .18))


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


def crate_stack(x, z, y, t, k0):
    """Outdoor display: fruit in a tilted crate on two more crates."""
    part("Props"); R = yaw(t); P = lambda a, h, b: comb((x, y + h, z), (a, R[0]), (b, R[2])); box("WOOD", P(0, .27, 0), (.78, .54, .58), WOODY, R)
    for s in (1, -1): S("CRATES", [P(-s * .39, .03, s * .295), P(s * .39, .03, s * .295), P(s * .39, .52, s * .295), P(-s * .39, .52, s * .295)], sub=(.2 * (k0 % 5), 0, .2 * (k0 % 5) + .198, 1))
    S("PRODUCE", [P(-.38, .58, .29), P(.38, .58, .29), P(.38, .80, -.28), P(-.38, .80, -.28)], sub=crop(k0)); skin("WOOD", [P(-.38, .54, -.285), P(.38, .54, -.285), P(.38, .82, -.285), P(-.38, .82, -.285)], WOODY, sc(R[2], -1))
    for s in (1, -1): skin("WOOD", [P(s * .385, .54, .29), P(s * .385, .54, -.285), P(s * .385, .82, -.285), P(s * .385, .60, .29)], tint(WOODY, 1.05), sc(R[0], s))
    mark("PROP", P(0, .4, 0), R, (.8, .8, .6))


def sculpture(x, z, y):
    """The scrap-metal gardener under the canopy rain pipe: a pole of crumpled steel blossoms, a rusty body, a watering can and a bell."""
    part("Props"); yb = lid(4.45) - .55; tube("STEEL", [(x, y, z), (x, yb + .05, z)], .075, 8, GALV); tube("STEEL", [(XV - .65, yb - .32, z + .6), (x + .25, yb + .02, z + .05)], [.085, .10], 8, GALV, True)
    for k in range(7):                                 # crumpled sheet-steel flowers round the spout
        a = .9 * k; c = (x + .30 * math.cos(a), yb + .08 + .10 * (k % 3), z + .42 * math.sin(a)); r = .19 + .03 * (k % 2); V_ = [add(c, (.0, .03, 0))] + [add(c, (r * math.cos(1.0472 * j) * (1 if j % 2 else .7), .11 * (j % 2), r * math.sin(1.0472 * j) * (1 if j % 2 else .7))) for j in range(6)]
        for j in range(6): P = [V_[0], V_[1 + j], V_[1 + (j + 1) % 6]]; skin("STEEL", P, CHROME); skin("STEEL", P[::-1], GALV)
    tube("METAL", [(x + .30, y + .15, z + .1), (x + .22, y + .9, z + .12), (x + .10, y + 1.35, z + .06)], [.08, .14, .07], 6, RUST, True); tube("METAL", [(x + .14, y + 1.34, z + .06), (x + .12, y + 1.62, z + .05)], [.05, .15], 7, tint(RUST, 1.5), True)
    for s in (-1, 1): tube("METAL", [(x + .15, y + 1.2, z + s * .12), (x + .42, y + 1.05, z + s * .55), (x + .55, y + 1.3, z + s * .78)], .03, 5, RUST); tube("METAL", [(x + .28, y + .2, z + .1 + s * .1), (x + .42, y - .1, z + .1 + s * .26)], .045, 5, RUST)
    cyl("STEEL", (x + .55, y + 1.05, z - .80), (x + .55, y + .78, z - .80), .05, .15, 8, CHROME); skin("METAL", [(x + .56, y + 1.3, z + .70), (x + .56, y + 1.42, z + .98), (x + .56, y + 1.66, z + .92), (x + .56, y + 1.5, z + .66)], GREEN2, (1, 0, 0)); mark("POLE", (x, y, z), AXES, (.3, 3.2, .3))


def site(H):
    # --- asphalt, walks and the concrete crossing
    part("Site"); drape("ASPH", XV, LOT_E, LOT_N, LOT_S, LOT, ASPHALT); drape("ASPH", XW, XV, ZE - .02, LOT_S, LOT, ASPHALT)
    zs = sorted({ZC, ZN, 661.9, ZB0, ZB0 + .001, 671.8, ZB1 - .001, ZB1} | {ZB1 + (ZE - ZB1) * k / 10 for k in range(1, 11)})
    for a, b in zip(zs, zs[1:]):
        m = (a + b) / 2
        if b - a < .01: continue
        x = walk_in(m); e = lambda z: dem(XV, z) + WALK; h = F - .012; T("CONC", [(XV, e(b) - .3, b), (XV, e(a) - .3, a), (XV, e(a), a), (XV, e(b), b)], OFFW, (1, 0, 0)); slab([(x, h, b), (XV, e(b), b), (XV, e(a), a), (x, h, a)])
    e = dem(XV, ZE) + WALK; T("CONC", [(XE - .1, e - .6, ZE), (XV, e - .6, ZE), (XV, e, ZE), (XE - .1, F - .012, ZE)], tint(OFFW, .9), (0, 0, 1.0))                                # open south end of the walk
    n = 3                                              # apron in front of the Division doors and glazing; the public pavement takes over at the canopy edge
    for k in range(n): a, b = XE - (XE - XNW) * (k + 1) / n, XE - (XE - XNW) * k / n; g = lambda x: dem(x, ZC) + LOT; slab([(a, F - .012, ZN), (b, F - .012, ZN), (b, g(b), ZC), (a, g(a), ZC)])
    z0, z1 = 677.35, 679.35; xs, xe = -1843.3, -1832.1; part("Site"); drape("WALK", xs, xe, z0, z1, LOT + .012, OFFW)
    for z in (z0, z1): stripe((xs, z), (xe, z), .16, YLINE, .018)
    b0, b1 = [(x, dem(x, 688.6) + LOT, 688.6) for x in (xs, -1833.0)]; [T("PAINT", [add(b0, (0, 0, s * .22)), add(b1, (0, 0, s * .22)), add(b1, (0, .07, 0)), add(b0, (0, .07, 0))], YLINE, (0, 1, s)) for s in (1, -1)]                       # speed hump
    # --- stalls, as the lines lie on the 2024 ortho
    xw0, xw1, xe0, xe1 = -1847.7, -1843.3, -1836.4, -1832.1
    for z in (664.05, 666.5, 669.0, 671.55, 674.1, 676.75, 682.0, 684.6, 687.1, 689.7, 692.35, 695.0, 697.5, 700.0, 702.6, 705.2, 707.85, 710.35, 719.9): stripe((xw0, z), (xw1, z))
    for z in (660.3, 662.2, 664.7, 667.3, 669.8, 672.4, 674.95, 681.7, 684.3, 686.9, 691.8, 694.2, 696.65, 699.1, 703.6, 706.1, 708.6, 711.2, 713.8, 716.4): stripe((xe0, z), (xe1, z))
    hatch(xw0, xw1, 676.9, 679.3); hatch(xw0, xw1, 712.9, 715.0); hatch(xe0, xe1, 701.2, 703.1, 5, YLINE); hatch(xw0, xe1, 720.2, 721.5, 14)
    for z in (675.4, 680.7, 711.6, 716.3): stencil(-1844.3, z, 1.25)
    for z in (675.4, 680.7, 711.6, 716.3):             # accessible bays: wheel stop and a sign post at the kerb
        part("Site"); y = dem(-1847.2, z) + LOT; box("CONC", (-1847.25, y + .07, z), (.18, .14, 1.7), OFFW); part("Signs"); x = XV - .12; yy = walk_y(x, z); tube("METAL", [(x, yy, z), (x, yy + 2.05, z)], .025, 5, GALV); w = face_wall((x + .03, z), (1, 0), .34); w.b("METAL", 0, .34, yy + 1.62, yy + 2.02, -.02, 0, OFFW, back=True); S("ADA", w.r(.01, .33, yy + 1.68, yy + 2.0, .006)); mark("POLE", (x, yy, z), AXES, (.10, 2.0, .10))
    # --- planter islands, the hedge strip along SE 20th, the corner sculpture
    bed(-1847.8, -1843.5, 653.4, 660.9, 9); bed(-1836.1, -1831.1, 653.4, 659.9, 8); bed(-1832.0, LOT_E, 660.1, 676.9, 8, .5, .74); bed(-1832.0, LOT_E, 679.8, 719.6, 16, .5, .74); bed(-1836.4, -1832.1, 717.0, 719.6, 3); bed(-1847.8, -1843.4, 723.2, 731.9, 7); bed(-1834.2, -1830.4, 733.2, 737.0, 3)
    y = lambda x, z: dem(x, z) + LOT + .12
    for x, z, h, c in ((-1845.0, 655.0, 2.9, GREEN2), (-1834.2, 655.8, 3.2, GREEN), (-1845.6, 729.6, 3.4, GREEN)): sapling(x, z, y(x, z), h, c)
    sculpture(-1846.7, 659.9, y(-1846.7, 659.9)); part("Plants"); blob((-1847.1, y(-1847, 658.2) - .05, 658.2), .32, .75, srgb(150, 62, 56), 6)
    for z in (669.0, 708.0, 728.0): x = LOT_E - .5; part("Site"); yy = dem(x, z) + LOT; cyl("CONC", (x, yy - .2, z), (x, yy + .55, z), .22, .22, 9, OFFW); tube("METAL", [(x, yy + .5, z), (x, yy + 5.4, z)], [.07, .05], 7, CHAR); box("METAL", (x - .35, yy + 5.42, z), (.95, .09, .32), CHAR, skip=""); E("led", [(x - .40 + a * .38, yy + 5.37, z + b * .12) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))], (0, -1, 0)); mark("POLE", (x, yy, z), AXES, (.44, 5.4, .44))
    # --- covered bike racks along the sign face, as photographed, and the cafe side of Division
    for k in range(5): z = 658.3 + 1.35 * k; bike_rack(XE + .95, z, walk_y(XE + .95, z), 0.0)
    for k, c in ((0, srgb(40, 96, 150)), (3, srgb(190, 52, 40))): z = 658.43 + 1.35 * k; bicycle(XE + 1.02, z, walk_y(XE + 1.0, z), .03 * k, c)
    g = lambda x, z: F - .012 + (dem(x, ZC) + LOT - F + .012) * (ZN - z) / (ZN - ZC)
    for x, t in ((-1857.0, .4), (-1862.0, 1.3)): table(x, 656.05, g(x, 656.05), LIME, 2, t)
    for x in (-1859.6, -1865.4): bike_rack(x, 655.9, g(x, 655.9), math.pi / 2)
    part("Props"); trash_can(-1850.4, 656.0, walk_y(-1850.4, 656.0), BLACK); trash_can(-1850.9, 678.4, walk_y(-1850.9, 678.4), BLACK); trash_can(-1850.9, 705.0, walk_y(-1850.9, 705.0), BLACK)
    # --- under the vaults: produce and flowers either side of the main door, carts, A-board, bollards along the kerb
    W = H["CW"]; X = XE + .95
    flower_stand(W, 20.5, 3.0, F - .05); flower_stand(W, 15.3, 2.4, F - .06)
    produce_table(X + 1.05, 694.5, walk_y(X + 1.05, 694.5) - .02, 2.4, "z", 0, True)
    for k, z in enumerate((690.6, 691.5, 692.4, 696.7, 697.6, 698.5)): crate_stack(XE + 2.6, z, walk_y(XE + 2.6, z) - .02, math.pi / 2, k * 2 + 1)
    for k, z in enumerate((678.3, 679.2, 680.1)): crate_stack(XE + .5, z + 1.2, walk_y(XE + .5, z) - .02, math.pi / 2, k * 3)
    aframe(XE + 2.2, 684.9, walk_y(XE + 2.2, 684.9), math.pi / 2 + .25); carts(XV - .75, 707.6, walk_y(XV - .75, 707.6), 0.0, 8, LIME); carts(XV - 1.55, 707.6, walk_y(XV - 1.55, 707.6), 0.0, 5, LIME); corral(XV - 1.15, 706.6, walk_y(XV - 1.15, 706.6), 0.0, 3.9, 1.75, GALV, "CARTS")
    for z in [ZL + .9 + 3.55 * k for k in range(6)]: bollard(XV - .16, z, walk_y(XV - .16, z), TAUPE, .95)
    part("Props"); w = H["CW"]
    for u, r, Wd, h in ((7.9, "ICE", 1.7, 1.9), (2.4, "PROPANE", 2.2, 1.5)): y = walk_y(XE + .5, ZS - u) - .03; w.b("METAL", u - Wd / 2, u + Wd / 2, y, y + h, .05, .85, OFFW); S(r, w.r(u - Wd / 2 + .03, u + Wd / 2 - .03, y + .08, y + h - .05, .856)); solid(w, u - Wd / 2, u + Wd / 2, y, y + h, 0, .85, "PROP")
    part("Signs"); w = H["SE"]; w.b("WOOD", 5.0, 8.2, F + .95, F + 2.45, 0, .05, WOODY, bottom=True); S("BOARD", w.r(5.06, 8.14, F + 1.0, F + 2.4, .055)); w = Wall((XB, ZB1), (XB, ZB0)); [S("POST%d" % k, w.r(a, a + .62, F + 1.60, F + 2.38, -.10)) for k, a in enumerate((1.3, 3.8, 5.9, 8.3))]
    # --- loading dock on the south side: two roller doors under a white awning, bumpers, pallets, recycling shelter
    w = H["SW"]; g = lambda u, d: dem(*w.p(u, 0, d)[::2]) + LOT; part("Canopy"); w.b("METAL", 4.5, 11.2, lid(3.55), lid(3.72), 0, 1.75, OFFW, bottom=True)
    for u in (4.9, 7.9, 10.8): beam("METAL", w.p(u, lid(3.60), 1.6), w.p(u, lid(4.7), .03), .04, .04, GALV)
    for u in (6.35, 9.45): p = w.p(u, lid(3.54), .9); E("led", [add(p, comb((0, 0, 0), (a * .4, w.u), (b * .1, w.n))) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))], (0, -1, 0))
    for u in (4.85, 7.9, 10.95): p = w.p(u, 0, .45); bollard(p[0], p[2], g(u, .45), SAFETY, 1.05)
    part("Signs"); S("DOCK", w.r(6.9, 8.9, lid(3.95), lid(4.5), .012)); part("Props")
    for u, d, n in ((2.6, 1.0, 3), (13.9, .95, 4)):
        for k in range(n): p = w.p(u, g(u, d) + .07 + .14 * k, d); box("WOOD", p, (1.2, .10, 1.0), tint(WOODY, .78 + .05 * (k % 3)), yaw(.05 * k), "" if k == 0 else "b")
        mark("PROP", w.p(u, g(u, d) + .07 * n, d), AXES, (1.3, .14 * n, 1.1))
    for u, c in ((16.2, srgb(40, 84, 60)), (18.3, srgb(36, 74, 120))): p = w.p(u, g(u, 1.0) + .68, 1.0); box("PAINT", p, (1.8, 1.16, 1.3), c); box("PAINT", add(p, (0, .62, 0)), (1.86, .09, 1.36), BLACK, skip=""); mark("PROP", p, AXES, (1.86, 1.36, 1.36))
    x0, x1, z0, z1 = -1860.6, -1857.9, 732.6, 738.0; yy = dem(x0, z0) + LOT; part("Canopy"); box("SEAM", (-1859.25, yy + 2.62, 735.3), (2.9, .12, 5.7), STEELG, skip=""); part("Props")
    for a in (x0, x1): [tube("METAL", [(a, yy - .1, b), (a, yy + 2.57, b)], .05, 6, CHAR) for b in (z0 + .2, 735.3, z1)]; [mark("POLE", (a, yy, b), AXES, (.12, 2.5, .12)) for b in (z0 + .2, 735.3, z1)]
    for k, c in enumerate((srgb(36, 74, 120), srgb(40, 84, 60), CHAR)): p = (-1859.25, yy + .55, 733.7 + 1.55 * k); box("PAINT", p, (1.5, 1.05, .95), c); box("PAINT", add(p, (0, .56, 0)), (1.56, .07, 1.0), BLACK, skip=""); mark("PROP", p, AXES, (1.5, 1.1, .95))


def build():
    global DROPPED, RNG
    BUCKETS.clear(); MARK.clear(); DROPPED = 0; RNG = random.Random(1954); H = shell(); corner_canopy(); vaults(); roof(H); interior(); site(H); return H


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
FACES = {"sans": (["Arial Bold.ttf"] + _SANS, 0), "black": (["Arial Black.ttf", "Arial Bold.ttf"] + _SANS, 0), "helv": (["Helvetica.ttc", "Arial Bold.ttf"] + _SANS, 1), "sign": (["GillSans.ttc", "Arial Black.ttf"] + _SANS, 1), "market": (["Avenir Next.ttc", "Arial Bold.ttf"] + _SANS, 2),
         "hand": (["Bradley Hand Bold.ttf", "Comic Sans MS.ttf", "DejaVuSans.ttf", "arial.ttf"], 0), "casual": (["Chalkboard.ttc", "Comic Sans MS Bold.ttf", "Arial Rounded Bold.ttf"] + _SANS, 1)}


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
        s.a, s.e = np.full((N, N, 3), .5), np.zeros((N, N, 3)); s.h = np.full((N, N), .5); s.r = np.full((N, N), .45); s.use("NEW")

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


# ------------------------------------------------------------------------------------------------ signage sheet
def words(s, f, t, x, y, w, h, col, em=0.0, fit=True, **k):
    s.paint(s.text(f, t, x, y, w, h, fit=fit, **k), col, em)


def frame(s, col, w, em=0.0):
    s.rect(0, 0, s.w, w, col, em); s.rect(0, s.ht - w, s.w, w, col, em); s.rect(0, 0, w, s.ht, col, em); s.rect(s.w - w, 0, w, s.ht, col, em)


def tex_store(s):
    """This store's own pictures. Sign colours are the ones in New Seasons' own logo file; the emission is the gooseneck light, not a light box."""
    lime, blk, wht, org = (214, 224, 61), (26, 26, 24), (246, 246, 238), (232, 84, 40)
    s.use("NEW"); s.rect(0, 0, s.w, s.ht, lime, .34); words(s, "sign", "NEW", 40, 50, 478, 132, blk, 0, False)
    s.use("SEASONS"); s.rect(0, 0, s.w, s.ht, blk, .03); words(s, "sign", "SEASONS", 40, 50, 990, 132, lime, .50, False)
    s.use("MARKET"); s.rect(0, 0, s.w, s.ht, lime, .34); words(s, "market", "MARKET", 52, 36, 536, 66, blk, 0, False, track=.16)
    s.use("ADDR"); s.rect(0, 0, s.w, s.ht, (172, 176, 178)); words(s, "helv", "1954", 22, 20, 212, 72, (250, 250, 248), .2)
    s.use("OPEN"); s.rect(0, 0, s.w, s.ht, (16, 17, 20)); s.neon(s.text("helv", "OPEN", 34, 30, 252, 68), (255, 84, 50), 3.0)
    s.use("AFRAME"); s.rect(0, 0, 240, 360, (32, 34, 32)); frame(s, (150, 108, 66), 12); words(s, "hand", "fresh today", 30, 30, 180, 40, lime, .1); words(s, "casual", "Oregon", 34, 88, 172, 44, wht, .1); words(s, "casual", "strawberries", 26, 140, 188, 40, (250, 130, 110), .1); words(s, "casual", "hot soup", 42, 200, 156, 40, (250, 214, 100), .1); words(s, "casual", "pizza by", 46, 258, 148, 34, wht, .1); words(s, "casual", "the slice", 46, 300, 148, 34, wht, .1)
    s.use("CARTS"); s.rect(0, 0, s.w, s.ht, lime, .15); frame(s, blk, 8); words(s, "sign", "THANKS FOR PARKING", 28, 26, 344, 38, blk); words(s, "sign", "YOUR CART HERE", 28, 84, 344, 38, blk)
    s.use("DOCK"); s.rect(0, 0, s.w, s.ht, (244, 244, 240), .08); frame(s, blk, 5); words(s, "helv", "RECEIVING", 30, 28, 340, 54, blk)
    s.use("DECAL"); s.rect(0, 0, s.w, s.ht, blk, .05); y = 16
    for t, h, c in (("BRING", 34, wht), ("YOUR OWN", 26, wht), ("BAGS", 46, lime), ("", 8, wht), ("WELCOME", 28, lime), ("NEIGHBOR", 26, wht), ("SERVICE", 20, wht), ("ANIMALS ONLY", 20, wht)):
        if t: words(s, "sans", t, 14, y, 164, h, c, .15)
        y += h + 8
    s.use("FROST"); s.rect(0, 0, 64, 64, (126, 132, 134), .06); s.R[:] = .8
    s.use("ICE"); s.rect(0, 0, s.w, s.ht, (236, 242, 246), .18); s.rect(0, 0, s.w, 84, (30, 96, 176), .3); words(s, "black", "ICE", 54, 14, 148, 56, (240, 250, 255), .5); [s.rect(x, 96, 116, 190, (206, 218, 226), .1) for x in (8, 132)]; [s.rect(x, 150, 8, 60, (80, 84, 90)) for x in (110, 138)]
    s.use("PROPANE"); s.rect(0, 0, s.w, s.ht, (70, 74, 78))
    for i in range(5):
        for j in range(2): x, y = 34 + 63 * i, 84 + 104 * j; s.rect(x - 23, y - 36, 46, 66, (232, 234, 232)); s.rect(x - 23, y - 14, 46, 20, (60, 110, 180)); s.rect(x - 9, y - 50, 18, 14, (150, 152, 156))
    [s.rect(x, 0, 3, s.ht, (200, 204, 208)) for x in range(0, 320, 16)]; [s.rect(0, y, s.w, 4, (200, 204, 208)) for y in (0, 110, 216)]
    s.use("BOARD"); s.rect(0, 0, s.w, s.ht, (176, 132, 84)); G = np.random.default_rng(20); pal = ((250, 250, 244), lime, (250, 220, 120), (170, 210, 236), (246, 180, 170), (250, 250, 244))
    for i in range(7):
        for j in range(2): x, y, h = 14 + 89 * i + G.uniform(-4, 4), 14 + 142 * j + G.uniform(-4, 6), G.uniform(100, 126); c = pal[int(G.integers(6))]; s.rect(x, y, 78, h, c, .05); s.rect(x + 8, y + 10, 62, 16, (60, 64, 60) if (i + j) % 2 else org); [s.rect(x + 8, y + 36 + 11 * q, 40 + 7 * (q * 5 % 4), 4, (110, 112, 112)) for q in range(5)]; s.paint_at(s.disc, x + 39, y + 4, 4, 4, (200, 40, 40), 0)


def ball(s, x, y, r, col, em=.12):
    """Shaded fruit: dark rim, body, highlight. Painted in a small window, the sheets hold thousands."""
    a, b, c, d = max(0, int(x - r - 2)), max(0, int(y - r - 2)), min(s.w, int(x + r + 3)), min(s.ht, int(y + r + 3))
    if c <= a or d <= b: return
    yy, xx = np.mgrid[b:d, a:c] + .5; q = np.hypot(xx - x, yy - y) / r; m = np.clip((1 - q) * r + .5, 0, 1)[..., None]; l = np.clip(1.08 - .55 * q ** 2 - .22 * ((yy - y) / r), .25, 1.25)[..., None]; hi = np.clip(1 - np.hypot(xx - x + r * .32, yy - y + r * .36) / (r * .30), 0, 1)[..., None] * .45; k = (slice(b, d), slice(a, c))
    v = np.clip(np.array(col, float) / 255 * l + hi, 0, 1); s.A[k] = s.A[k] * (1 - m) + v * m; s.M[k] = s.M[k] * (1 - m) + v * em * m; s.H[k] = np.where(m[..., 0] > .5, np.clip(1 - q ** 2, 0, 1), s.H[k])


def tex_signage():
    s = Sheet(); G = np.random.default_rng(76); tex_store(s); pick = lambda c: c[int(G.integers(len(c)))]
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
    acc = ((214, 224, 61), (34, 33, 30), (232, 84, 40), (60, 110, 70))
    for i, (t1, t2, t3) in enumerate((("ORGANIC", "$2.99", "HONEYCRISP / LB"), ("LOCAL", "3/$5", "AVOCADOS"), ("FRESH", "SOUP", "MADE EVERY DAY"), ("OREGON", "GROWN", "BERRIES & GREENS"))):
        s.use(f"POST{i}"); bg = acc[i]; ink = (30, 30, 30) if sum(bg) > 400 else (252, 250, 242); s.rect(0, 0, 256, 320, (248, 246, 238), .2); s.rect(10, 10, 236, 300, bg, .25); words(s, "sans", t1, 30, 28, 196, 40, ink, .3); words(s, "black", t2, 24, 90, 208, 96, ink, .35); s.rect(24, 212, 208, 3, ink, .25); words(s, "sans", t3, 28, 232, 200, 34, ink, .3)
    s.use("HOURS"); s.rect(0, 0, 192, 192, (246, 246, 244), .1); words(s, "sans", "OPEN", 24, 16, 144, 40, (70, 90, 20), .1); words(s, "sans", "EVERY DAY", 20, 76, 152, 26, (40, 40, 46)); [s.rect(26, 122 + 16 * k, 140 - 30 * (k % 2), 6, (90, 92, 100)) for k in range(4)]
    s.use("ADA"); s.rect(0, 0, 192, 192, (26, 84, 180)); wht = (240, 242, 244); s.paint(s.disc(87, 39, 13), wht); s.paint(np.clip(s.disc(92, 120, 45) - s.disc(92, 120, 35), 0, 1) * (np.mgrid[0:192, 0:192][1] < 126), wht); [s.line(*[q * .75 for q in p], wht) for p in ((118, 74, 122, 138, 15), (121, 104, 160, 104, 11), (122, 138, 166, 138, 15), (166, 138, 186, 192, 15), (186, 192, 208, 186, 12))]
    s.use("GRILLE"); k = np.arange(192) % 12; s.A[:] = (np.where(k < 7, .58 + .03 * k, .10)[:, None] * np.ones((1, 192)))[..., None]; s.H[:] = np.where(k < 7, k / 7, 0)[:, None]; yy, xx = np.mgrid[0:192, 0:192]; b = np.minimum(np.minimum(xx, yy), 191 - np.maximum(xx, yy)) < 8; s.A[b] = .62; s.H[b] = .9
    s.use("ROLLUP"); k = np.arange(s.ht) % 20; v = np.where(k < 17, .74 + .006 * k, .42)[:, None]; s.A[:] = (v * np.ones((1, s.w)))[..., None] * np.array([.97, .98, 1.0]); s.H[:] = np.sin(np.pi * k / 20)[:, None]; s.R[:] = .5; [s.rect(x, 250, 34, 12, (70, 72, 76)) for x in (60, 354)]; s.rect(0, 304, s.w, 16, (40, 40, 42))
    s.use("TILL"); s.rect(0, 0, 192, 128, (24, 30, 40), .3); s.rect(6, 6, 110, 116, (238, 242, 246), .7); [s.rect(14, 16 + 14 * k, 60 + 9 * (k % 4), 6, (90, 100, 120), .4) for k in range(7)]; s.rect(122, 6, 64, 54, acc[0], .7); s.rect(122, 66, 64, 56, (70, 150, 220), .7)
    s.use("MENU"); s.rect(0, 0, 384, 128, (36, 40, 38), .12); [words(s, "casual", t, 14 + 126 * k, 12, 108, 26, c, .6) for k, (t, c) in enumerate((("deli", (250, 214, 100)), ("bakery", (246, 160, 120)), ("coffee", (160, 220, 170))))]; [s.rect(16 + 126 * k, 50 + 15 * j, 62 + 11 * ((j + k) % 3), 5, (226, 226, 216), .5) for k in range(3) for j in range(5)]; [s.rect(106 + 126 * k, 50 + 15 * j, 15, 5, (250, 214, 100), .5) for k in range(3) for j in range(5)]
    s.use("NUM"); lc = acc[0]
    for k in range(8): s.rect(k * 64, 0, 64, 64, lc, .7); words(s, "black", str(k + 1), k * 64 + 12, 9, 40, 46, (26, 26, 26))
    s.use("DEPT"); W = s.w / 6; bg, fg = (36, 35, 32), (214, 224, 61); s.rect(0, 0, s.w, s.ht, bg, .35)
    for k, t in enumerate(("PRODUCE", "BAKERY", "DAIRY", "DELI", "MEAT", "FROZEN")): words(s, "sign", t, k * W + 14, 30, W - 28, 60, fg, .8)
    s.use("FAN"); s.rect(0, 0, 184, 184, (150, 153, 156)); s.paint(s.disc(92, 92, 86), (34, 36, 40)); [s.line(92, 92, 92 + 74 * math.cos(a), 92 + 74 * math.sin(a), 24, (96, 100, 106)) for a in (0, 1.257, 2.513, 3.77, 5.027)]; [s.paint(np.clip(s.disc(92, 92, r) - s.disc(92, 92, r - 3), 0, 1), (190, 194, 198)) for r in range(22, 90, 12)]; s.paint(s.disc(92, 92, 15), (150, 154, 160)); s.R[:] = .5
    s.use("CRATES"); s.rect(0, 0, s.w, s.ht, (52, 38, 26))
    for i in range(5):
        for j in range(2):
            x, y = 4 + i * 127, 4 + j * 91; c = G.uniform(.86, 1.06); [s.rect(x, y + 29 * k, 121, 25, tuple(np.array((196, 150, 98)) * c * (1 - .07 * (k % 2)))) for k in range(3)]; [s.rect(x + q, y, 9, 84, tuple(np.array((168, 124, 78)) * c)) for q in (0, 112)]; lb = (acc[0], (200, 60, 40), (60, 120, 60), (236, 180, 50), (50, 90, 150))[(i + 2 * j) % 5]; s.rect(x + 26, y + 20, 70, 42, (246, 238, 216)); s.rect(x + 29, y + 23, 64, 14, lb); s.paint_at(s.disc, x + 61, y + 50, 11, 8, lb, 0)
    s.use("WIRE"); s.rect(0, 0, 192, 184, (64, 66, 70)); [s.rect(x, 0, 5, 184, (214, 218, 222), z=.9) for x in range(0, 192, 16)]; [s.rect(0, y, 192, 5, (224, 228, 232), z=1) for y in range(0, 184, 20)]; s.R[:] = .35
    for n, i in SWATCH.items():
        c, e = {"white": ((255, 253, 248), .85), "led": ((244, 249, 255), 1.0), "warm": ((255, 222, 164), .95), "red": ((230, 36, 38), .7), "lime": ((214, 224, 61), .65), "dkgreen": ((0, 70, 50), .45), "cream": ((246, 232, 198), .45), "yellow": ((252, 208, 22), .62), "green": ((0, 120, 84), .7), "ice": ((190, 226, 246), .55), "amber": ((255, 176, 80), .8), "black": ((10, 10, 12), 0),
                "sred": ((214, 28, 40), .60), "navy": ((20, 44, 104), .2), "dusk": ((70, 66, 62), .1), "offwhite": ((238, 239, 240), .10)}[n]
        k = (slice(1984, 2048), slice(i * 64, i * 64 + 64)); s.a[k] = np.array(c) / 255; s.e[k] = s.a[k] * e; s.r[k] = .42; s.h[k] = .5
    return s.a, normal_from(s.h, 2.0), np.dstack([np.ones((N, N)), s.r, np.zeros((N, N))]), s.e


def leaf_fast(s, x, y, r, col):
    """Small random-looking leaf: an ellipse with a light midrib."""
    a = (x * 12.9 + y * 7.3) % math.pi; c, k = math.cos(a), math.sin(a); x0, y0, x1, y1 = max(0, int(x - r)), max(0, int(y - r)), min(s.w, int(x + r + 1)), min(s.ht, int(y + r + 1))
    if x1 <= x0 or y1 <= y0: return
    yy, xx = np.mgrid[y0:y1, x0:x1] + .5; u, v = (xx - x) * c + (yy - y) * k, (yy - y) * c - (xx - x) * k; q = np.hypot(u / r, v / (r * .45)); m = np.clip((1 - q) * r * .45 + .5, 0, 1)[..., None]; l = (1.05 - .35 * q + .25 * (np.abs(v) < .9))[..., None]; w = (slice(y0, y1), slice(x0, x1)); z = np.clip(np.array(col, float) / 255 * l, 0, 1)
    s.A[w] = s.A[w] * (1 - m) + z * m; s.M[w] = s.M[w] * (1 - m) + z * .10 * m; s.H[w] = np.where(m[..., 0] > .5, np.clip(1 - q, 0, 1), s.H[w])


# ------------------------------------------------------------------------------------------------ wall, ground and trim bands
def band_texture(k, h, hm, wm):
    """albedo, height, roughness, metal, emission share for one band."""
    w = N; n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, w, hm, wm, b, lo, hi, 700 + 17 * s + len(k) * 7 + ord(k[0])); fine = n(.3, 25, s=1); mid = n(1.2, .5, s=2); y, x = np.mgrid[0:h, 0:w]; one = np.ones((h, w)); met = 0.0
    if k == "STUCCO": lump = n(.6, 6, 40, 4); streak = noise(h, w, hm * .12, wm * 3, 1.0, .6, seed=63); return np.array([.97, .965, .95]) * (.90 + .07 * fine + .08 * (mid - .5) + .07 * (streak - .5) + .06 * (lump - .5))[..., None], .55 * lump + .45 * fine, .90 * one, met                          # sand-float finish with faint rain streaks
    if k == "ASPH":                                    # worn mat: bright stone chips, tyre paths, sealed cracks, oil drips
        chip = n(.1, 30, s=4); tyre = np.clip((n(1.5, .1, 1.5, 6) - .5) * 2, 0, 1); oil = np.clip((n(1.4, .7, 4, 5) - .78) * 4, 0, 1); cr = np.clip(1 - np.abs(n(1.7, .12, 3, 8) - .5) * 90, 0, 1); cr = cr * np.clip((n(1.3, .1, .8, 7) - .62) * 6, 0, 1); a = .80 + .12 * (mid - .5) + .30 * (chip - .5) - .09 * tyre - .20 * oil - .16 * cr; return np.dstack([a, a * .995, a * .985]), .7 * chip - .4 * cr, .93 - .25 * oil, met
    if k == "WALK":                                    # broom-finished concrete with tooled joints every metre and a half
        g = np.clip(2.4 - np.minimum(x % (w / 10.6667), w / 10.6667 - x % (w / 10.6667)), 0, 1); g = np.maximum(g, np.clip(2.4 - np.minimum(y % (h / 2), h / 2 - y % (h / 2)), 0, 1)); br = noise(h, w, hm * .15, wm * 6, .4, 2, seed=91); gum = np.clip((n(.8, 2, 9, 3) - .86) * 8, 0, 1); a = (.78 + .14 * (mid - .5) + .10 * (fine - .5) + .05 * (br - .5) - .14 * gum) * (1 - .40 * g); return np.dstack([a, a * .985, a * .945]), .4 * fine + .3 * br - .7 * g, .90 * one, met
    if k == "CORR": p = .5 + .5 * np.cos(x / w * 2 * np.pi * 128); a = .92 * (.74 + .26 * p) * (.92 + .12 * mid); return np.dstack([a] * 3), p, .40 + .14 * mid, .55                      # 10 cm corrugations running up the slope
    if k == "SOIL": ch = n(.3, 10, 60, 3); a = ramp(ch * 1.3 - .15, (58, 42, 32), (104, 76, 54), (150, 116, 84)); return a * 1.1, ch, .95 * one, met
    if k == "LEAF": lf = n(.35, 9, 45, 3); big = n(.6, 2, 9, 5); a = ramp(.15 + 1.1 * (lf - .5) + .55 * big, (96, 112, 84), (168, 182, 150), (226, 234, 206), (250, 252, 236)); return a, lf, .80 * one, met                         # foliage, tinted per plant
    if k == "CMU":                                     # split-face block, running bond
        j, r1, r2, e = bond(h, w, 18, 32, .5, 3, 3, 21); rough = n(.9, 4, 60, 3); a = (.86 + .05 * r1 + .22 * (rough - .5) + .06 * (fine - .5)) * (1 - .30 * j); return a[..., None] * np.array([1, .99, .97]), np.clip(e / 3.5, 0, 1) * .7 + .6 * rough, .88 * one, met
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
    if k == "WOOD": gr = noise(h, w, hm * 12, wm * .8, 1.0, .4, seed=52); p = y % (h / 8); g = np.clip(1.8 - np.minimum(p, h / 8 - p), 0, 1); a = (.84 + .34 * (gr - .5) + .05 * (fine - .5)) * (1 - .4 * g); return np.dstack([a, a * .97, a * .92]), gr - .5 * g, .58 * one, met
    ch = n(.2, 14, 70, 3); return ramp(ch * 1.3 - .15, (70, 56, 46), (122, 98, 80), (176, 152, 128)) * 1.25, ch, .95 * one, met


def sheet(bands, rows, fn, ks):
    al, nr, om, em = np.zeros((N, N, 3)), np.zeros((N, N, 3)), np.ones((N, N, 3)), np.zeros((N, N, 3))
    for k, (h, hm, wm, _) in bands.items():
        r = slice(*rows[k]); t = fn(k, h, hm, wm); al[r] = np.clip(t[0], .004, 1); nr[r] = normal_from(t[1], ks.get(k, 2.0)); om[r, :, 1] = np.clip(t[2], .05, 1); om[r, :, 2] = t[3]
        om[r, :, 0] = np.clip(.72 + .5 * (t[1] - blur(t[1], 6)) + .22, .45, 1)                     # cavity occlusion from the height field
        if len(t) > 4: em[r] = np.clip(al[r] * np.array(t[4]) * 2, 0, 1)                            # bright map, low emission strength
    return al, nr, om, em


def textures():
    return {"Walls": sheet(WALLS, ROWS, band_texture, {"CMU": 2.8, "STUCCO": 1.6, "ASPH": 1.8, "WALK": 1.2})[:3], "TrimInterior": sheet(TRIM, ROWS, band_texture, {"SEAM": 2.4, "CORR": 2.6, "PAINT": .4, "METAL": .3, "STEEL": .4, "FLOOR": .8, "CEIL": 2.2, "INWALL": .2}), "Signage": tex_signage()}


def check_textures(tex):
    for name, t in tex.items():
        for k, a in zip(("albedo", "normal", "orm", "emission"), t): assert a.shape == (N, N, 3) and np.isfinite(a).all() and a.max() > .6, (name, k, a.max()); print(f"  {PRE}_{name}_{k:<9} max {a.max():.2f} mean {a.mean():.2f}")


# ------------------------------------------------------------------------------------------------ checks
def bounds(objs=None):
    lo, hi = [1e9] * 3, [-1e9] * 3
    for (o, m), b in BUCKETS.items():
        if objs and o.split("_", 1)[1] not in objs: continue
        for f in b.f:
            for i in f:
                for k in range(3): lo[k] = min(lo[k], b.v[i][k]); hi[k] = max(hi[k], b.v[i][k])
    return lo, hi


def blocked(x, z, y0=.35, y1=1.9):
    """Name of a solid marker standing in the way of a walker at x, z, or None."""
    for n, p, R, k in MARK:
        kind = n.split("_")[0]; d = (x - p[0], 0, z - p[2])
        if kind == "FLOOR" or p[1] - (k[1] / 2 if kind in ("BOX", "PROP", "CORRAL") else 0) > F + y1 or p[1] + k[1] * (.5 if kind in ("BOX", "PROP", "CORRAL") else 1) < F + y0 - .3: continue
        if kind in ("BOLLARD", "POLE"):
            if math.hypot(d[0], d[2]) < k[0] / 2 + .25: return n
        elif abs(dot(d, R[0])) < k[0] / 2 + .25 and abs(dot(d, R[2])) < k[2] / 2 + .25: return n
    return None


def check_site(H):
    """Everything that can be proved without Blender. Returns the numbers the export is checked against."""
    tris, per, mats = 0, {}, {}
    for (o, m), b in BUCKETS.items():
        assert len(b.v) == len(b.uv) == len(b.c) and len(b.f) == len(b.s), (o, m); assert all(math.isfinite(k) for v in b.v for k in v) and all(math.isfinite(k) for v in b.uv for k in v), (o, m, "not finite")
        assert all(-1e-6 <= v[1] <= 1 + 1e-6 for v in b.uv), (o, m, "v leaves the sheet"); t = 0
        for f in b.f: assert len(set(f)) == len(f) and norm(normal([b.v[i] for i in f])) > 1e-7, (o, m, "degenerate face"); t += len(f) - 2
        tris += t; per[o] = per.get(o, 0) + t; mats[m] = mats.get(m, 0) + t
    lo, hi = bounds(); bl, bh = bounds(("Building",)); fx, fz = [p[0] for p in RING], [p[1] for p in RING]; kinds = {}
    for n, *_ in MARK: k = n.split("_")[0]; kinds[k] = kinds.get(k, 0) + 1
    assert len(RING) == 22, len(RING)
    for got, want in zip((min(fx), max(fx), min(fz), max(fz)), BRIEF): assert abs(got - want) < .12, ("footprint differs from the brief", got, want)
    for got, want, what in zip((XA, XV, ZC, ZAS), (min(fx), max(fx), min(fz), max(fz)), ("west", "east", "north", "south")): assert abs(got - want) < .12, (what, got, want)
    for (o, m), b in BUCKETS.items():
        for v in b.v: assert XA - .6 < v[0] < LOT_E + .1 and LOT_N - .1 < v[2] < LOT_S + .1, ("something left the lot", o, v)
    assert LOW - bl[1] >= 1.15, ("foundation too shallow", bl[1], LOW); assert hi[1] < H["top"] + 1.0, ("too tall", hi[1], H["top"])
    assert set(kinds) == {"BOX", "FLOOR", "BOLLARD", "PROP", "CORRAL", "POLE"}, kinds; assert len({m[0] for m in MARK}) == len(MARK)
    for n, p, R, k in MARK: assert abs(dot(cross(R[0], R[1]), R[2]) - 1) < 1e-3 and min(k) > 0, (n, "marker basis", R, k)
    routes = {"main door": ((XV + .8, 686.9), (XE - 2.2, 686.9)), "south door": ((XV + .8, 701.6), (XE - 2.2, 701.6)), "Division door": ((-1853.0, ZC - .5), (-1853.0, ZN + 2.0))}      # straight lines a walker must be able to take
    for name, (a, b) in routes.items():
        for t in range(41): x, z = a[0] + (b[0] - a[0]) * t / 40, a[1] + (b[1] - a[1]) * t / 40; n = blocked(x, z); assert n is None, (name, "blocked by", n, round(x, 2), round(z, 2))
    x0, z0, w, d = SHELL_CUT; assert x0 < min(fx) and z0 < min(fz) and x0 + w > max(fx) and z0 + d > max(fz), "shell_cut misses part of the old shell"
    for f in json.loads((ROOT / "data/buildings.geojson").read_text())["features"]:
        if f["properties"].get("BLDG_ID") == BLDG_ID or f["geometry"]["type"] != "Polygon": continue
        P = [((c[0] - LON0) * KX, -(c[1] - LAT0) * KY) for c in f["geometry"]["coordinates"][0]]
        assert not (max(p[0] for p in P) > x0 and min(p[0] for p in P) < x0 + w and max(p[1] for p in P) > z0 and min(p[1] for p in P) < z0 + d), ("shell_cut touches a neighbour", f["properties"].get("BLDG_ID"))
    fm = lambda v: "(" + ", ".join(f"{k:.2f}" for k in v) + ")"
    print(f"{OUT.name}\n  triangles {tris}   {per}\n  by material {mats}   dropped faces {DROPPED}\n  bounds {fm(lo)} .. {fm(hi)}\n  survey X {min(fx):.2f}..{max(fx):.2f} Z {min(fz):.2f}..{max(fz):.2f}\n  floor {F:.2f}, lowest ground at the walls {LOW:.2f}, foundation {bl[1]:.2f} ({LOW - bl[1]:.2f} m deep), highest parapet {H['top']:.2f}")
    print(f"  {MARKERS}: {len(MARK)}  {kinds}   doors clear: {', '.join(routes)}\n  suggested shell_cut: Rect2({', '.join(map(str, SHELL_CUT))})")
    assert MIN_TRIS <= tris <= MAX_TRIS, ("triangle budget", tris); return tris, lo, hi


# ------------------------------------------------------------------------------------------------ Blender: materials, objects, export
def load_img(tmp, name, a, data):
    """Write the PNG to disk, load it, reload it from disk, then pack: generated buffers can embed black in 5.3."""
    p = tmp / f"{name}.png"; write_png(p, a); im = bpy.data.images.load(str(p)); im.name = name; im.colorspace_settings.name = "Non-Color" if data else "sRGB"; im.reload(); im.pack(); return im


def make_materials(tmp, tex):
    mats = {}
    for name in MATS:
        m = bpy.data.materials.new(f"{PRE}_{name}"); m.use_nodes = True; nt = m.node_tree; bs = nt.nodes["Principled BSDF"]; L = nt.links.new; mats[name] = m
        if name == "GlassClear":
            bs.inputs["Base Color"].default_value = (.045, .060, .066, 1); bs.inputs["Alpha"].default_value = .28; bs.inputs["Roughness"].default_value = .05
            if hasattr(m, "surface_render_method"): m.surface_render_method = "BLENDED"
            continue
        t = tex[name]

        def node(k, a, data): q = nt.nodes.new("ShaderNodeTexImage"); q.image = load_img(tmp, f"{PRE}_{name}_{k}", a, data); return q.outputs["Color"]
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
    root = bpy.data.objects.new(MARKERS, None); sc_.objects.link(root)
    for n, p, R, k in MARK:
        e = bpy.data.objects.new(n, None); sc_.objects.link(e); e.parent = root; r = TO_B @ Matrix(R).transposed() @ TO_B.transposed(); e.matrix_world = Matrix.Translation(TO_B @ Vector(p)) @ r.to_4x4() @ Matrix.Diagonal((k[0], k[2], k[1], 1))


def patch_glb(path):
    """Set outright the material flags the exporter guesses at."""
    b = path.read_bytes(); n = struct.unpack_from("<I", b, 12)[0]; j = json.loads(b[20:20 + n]); rest = b[20 + n:]
    for m in j["materials"]: g = m["name"].endswith("GlassClear"); m.pop("alphaCutoff", None); m["alphaMode"] = "BLEND" if g else "OPAQUE"; m["doubleSided"] = g
    s = json.dumps(j, separators=(",", ":")).encode(); s += b" " * (-len(s) % 4); path.write_bytes(struct.pack("<4sII", b"glTF", 2, 20 + len(s) + len(rest)) + struct.pack("<I4s", len(s), b"JSON") + s + rest)


def verify_glb(path, want):
    """Read the exported file back: nodes, markers, triangles, bounds, materials, and every PNG decoded and checked for black."""
    tris0, lo0, hi0 = want; data = path.read_bytes(); n = struct.unpack_from("<I", data, 12)[0]; g = json.loads(data[20:20 + n]); blob = data[28 + n:]; tris, lo, hi = 0, [1e9] * 3, [-1e9] * 3; names = {q["name"]: q for q in g["nodes"]}
    for q in {k[0] for k in BUCKETS} | {MARKERS}: assert q in names, f"missing node {q}"
    kids = sorted(g["nodes"][i]["name"] for i in names[MARKERS]["children"]); assert kids == sorted(m[0] for m in MARK), "marker set changed on export"
    for m in g["meshes"]:
        for p in m["primitives"]:
            a = g["accessors"][p["attributes"]["POSITION"]]; tris += g["accessors"][p["indices"]]["count"] // 3; lo, hi = [min(x, y) for x, y in zip(lo, a["min"])], [max(x, y) for x, y in zip(hi, a["max"])]
            assert "COLOR_0" in p["attributes"] or g["materials"][p["material"]]["name"].endswith("GlassClear"), m["name"]
    assert tris == tris0, (tris, tris0); assert all(abs(a - b) < .01 for a, b in zip(lo + hi, lo0 + hi0)), (lo, hi, lo0, hi0); gl = next(m for m in g["materials"] if m["name"].endswith("GlassClear")); assert gl["alphaMode"] == "BLEND" and abs(gl["pbrMetallicRoughness"]["baseColorFactor"][3] - .28) < .01; assert len(g["images"]) == 11, len(g["images"])
    tmp = Path(tempfile.mkdtemp(prefix="ns7c_verify_"))
    try:
        for i, im in enumerate(g["images"]):
            bv = g["bufferViews"][im["bufferView"]]; o = bv.get("byteOffset", 0); raw = blob[o:o + bv["byteLength"]]; assert raw[:8] == b"\x89PNG\r\n\x1a\n", im.get("name"); p = tmp / f"{i}.png"; p.write_bytes(raw); q = bpy.data.images.load(str(p)); q.colorspace_settings.name = "Non-Color"; a = np.empty(len(q.pixels), np.float32); q.pixels.foreach_get(a); a = a.reshape(-1, q.channels)[:, :3]
            print(f"  PNG {im.get('name', i):<30} {q.size[0]}x{q.size[1]}  max {a.max() * 255:.0f}  mean {a.mean() * 255:.0f}  {len(raw) / 1e6:.2f} MB"); assert tuple(q.size) == (N, N) and a.max() > .28, f"{im.get('name')} is black or the wrong size"; bpy.data.images.remove(q)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    print(f"RESULT {path.name}: {tris} tris, {len(g['materials'])} materials, {len(g['images'])} PNGs, {len(kids)} markers, {len(data) / 1e6:.1f} MB, bounds {[round(k, 2) for k in lo]} .. {[round(k, 2) for k in hi]}")


# ------------------------------------------------------------------------------------------------ inspection sheet
# (camera, target, lens, daylight); heights are metres above the DEM under the camera / target. The first repeats the store's own photograph.
VIEWS = [((-1825.5, 1.5, 648.6), (-1852.0, 4.3, 659.2), 50, 1.0), ((-1827.0, 4.6, 703.5), (-1851.5, 2.4, 689.0), 24, 1.0), ((-1818.0, 30.0, 752.0), (-1863.0, 1.0, 694.0), 30, 1.0), ((-1834.0, 1.8, 696.5), (-1852.5, 2.3, 687.0), 22, .07)]


def render_sheet(out):
    """Re-import the exported file into an empty scene and render what the game will get: four angles, the last at dusk, and a contact sheet."""
    bpy.ops.wm.read_factory_settings(use_empty=True); out.mkdir(parents=True, exist_ok=True); sc_ = bpy.context.scene; B = lambda p: Vector((p[0], -p[2], p[1])); bpy.ops.import_scene.gltf(filepath=str(OUT))
    m = bpy.data.materials.new("Street"); m.use_nodes = True; bs = m.node_tree.nodes["Principled BSDF"]; bs.inputs["Base Color"].default_value = (.12, .12, .125, 1); bs.inputs["Roughness"].default_value = .9
    x0, x1, z0, z1 = XA - 60, LOT_E + 60, LOT_N - 60, LOT_S + 60; n = 24; V = [(x0 + (x1 - x0) * i / n, z0 + (z1 - z0) * j / n) for j in range(n + 1) for i in range(n + 1)]                 # DEM ground sheet
    me = bpy.data.meshes.new("Street"); me.from_pydata([B((x, dem(x, z), z)) for x, z in V], [], [(j * (n + 1) + i, (j + 1) * (n + 1) + i, (j + 1) * (n + 1) + i + 1, j * (n + 1) + i + 1) for j in range(n) for i in range(n)]); me.materials.append(m); sc_.collection.objects.link(bpy.data.objects.new("Street", me))
    w = bpy.data.worlds.new("Sky"); w.use_nodes = True; bg = w.node_tree.nodes["Background"]; bg.inputs[0].default_value = (.42, .55, .78, 1); sc_.world = w; sun = bpy.data.lights.new("Sun", "SUN"); sun.color = (1, .94, .84); sun.angle = math.radians(2); so = bpy.data.objects.new("Sun", sun); sc_.collection.objects.link(so)
    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam")); sc_.collection.objects.link(cam); sc_.camera = cam; r = sc_.render; r.engine = "CYCLES"; sc_.cycles.samples = 64; sc_.cycles.use_denoising = True; sc_.cycles.transparent_max_bounces = 12; r.resolution_x, r.resolution_y, r.resolution_percentage = 1024, 768, 100; r.image_settings.file_format = "PNG"; sc_.view_settings.view_transform = "AgX"; tiles = []
    for i, (a, b, lens, day) in enumerate(VIEWS):
        at, to = [(p[0], dem(p[0], p[2]) + p[1], p[2]) for p in (a, b)]; cam.location = B(at); cam.rotation_euler = (B(to) - B(at)).to_track_quat("-Z", "Y").to_euler(); cam.data.lens = lens
        d = unit((to[0] - at[0], 0, to[2] - at[2])); so.rotation_euler = B((d[0] * .55 + d[2] * .45, -.80, d[2] * .55 - d[0] * .45)).to_track_quat("-Z", "Y").to_euler()                    # studio sun over the camera's shoulder
        sun.energy = 3.4 if day > .5 else 0.0; bg.inputs[1].default_value = .9 * day; p = out / f"ns7c_{i}{'' if day > .5 else '_dusk'}.png"; r.filepath = str(p); bpy.ops.render.render(write_still=True)
        im = bpy.data.images.load(str(p)); px = np.empty(len(im.pixels), np.float32); im.pixels.foreach_get(px); tiles.append(px.reshape(im.size[1], im.size[0], im.channels)[::-1, :, :3].copy()); bpy.data.images.remove(im)
    write_png(out / "sheet.png", np.vstack([np.hstack(tiles[:2]), np.hstack(tiles[2:])])); print(f"inspection sheet: {out / 'sheet.png'}")


def main():
    want = check_site(build())
    if "--dry-run" in ARGS or "--check" in ARGS:
        if "--textures" in ARGS: check_textures(textures())
        print("DRY RUN OK"); return
    if bpy is None: sys.exit("run this inside Blender, or pass --dry-run")
    OUT.parent.mkdir(parents=True, exist_ok=True); bpy.ops.wm.read_factory_settings(use_empty=True); tmp = Path(tempfile.mkdtemp(prefix="ns7c_tex_"))
    try:
        to_objects(make_materials(tmp, textures())); bpy.context.view_layer.update()
        bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", export_yup=True, export_apply=False, export_image_format="AUTO", export_tangents=True, export_vertex_color="ACTIVE", export_all_vertex_colors=False, export_animations=False, export_cameras=False, export_lights=False)
        patch_glb(OUT); verify_glb(OUT, want)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    if "--render" in ARGS: render_sheet(Path(arg("--render")))


if __name__ == "__main__":
    main()
