#!/usr/bin/env python3
"""
V16  THREE FMA 09 GAS STATIONS  (ARCO Belmont, Shell / Jacksons Stark, 76 Division)
-----------------------------------------------------------------------------------
Blender --background --python-exit-code 1 --python scripts/build_v16_hero_gas_stations.py [-- --render /tmp/v16_hero_gas_stations_sheet]
python3 scripts/build_v16_hero_gas_stations.py --dry-run      geometry, bounds and marker checks; plain Python, no NumPy, writes nothing
<python with numpy> ... --dry-run --textures                  also draws every 2048 px sheet and checks it
Options: --only arco|shell|g76   --out-dir DIR

  arco   3840 SE Belmont St           1S1E01AA-6700-B1            v16_hero_gas_arco_belmont.glb   ArcoBelmont_Markers
  shell  3840 SE Stark St             1S1E01AA-12900-B2 + B1      v16_hero_gas_shell_stark.glb    ShellStark_Markers
  g76    2505 SE Cesar E Chavez Blvd  1S1E12AA-17600-B1 + B2      v16_hero_gas_76_division.glb    Gas76Division_Markers

Sources (looked at, not invented)
  data/buildings.geojson            footprints, read at build time; lidar MAX / AVG heights set canopy tops and parapets
  godot_sim/data/sim_runtime.json   the DEM every slab is draped on
  PortlandMaps Summer + Winter 2024 orthos    canopy decks and purlins, tank pads, stall lines, planters, sign positions and angles
  ARCO   data/street_level_refs/bldg_1S1E01AA-6700-B1.jpg and the Willamette Week photo of 2026-03-25: two canopies joined to one
         stone-veneer store, one island with two arched-header dispensers and two columns under each, 12'-6" clearance tags, blue
         FOOD MART 24 HOURS and DISCOUNT TOBACCO bands, single white pole with the ARCO cabinet over a 3.99 cash / 4.45 credit board
  Shell  shell.com and Jacksons list the store as Jacksons (#521); 4.45 regular is from the same article
  76     county and Yelp listings: Division Street Food Mart; 4.99 cash is from the same article

Where the brief and the evidence disagree
  * The ARCO store is not an ampm. Both photographs say FOOD MART / DISCOUNT TOBACCO, so the photographs win.
  * 1S1E12AA-17600-B2 is a stale 2007 outline (5.2 x 8.3 m). The ortho shows a rebuilt store of about 10 x 24 m. The surveyed outline is
    used, as briefed, because the runtime shell cut and colliders are keyed to it.
Not photographed, modelled from brand standards and context: Shell and 76 elevations, island layout under those two canopies, every
interior, the rear walls, the big 76 ball (asked for in the brief), and the mid / premium prices on the pump faces.

Authored in Godot world metres (x east, y up, z south), exported 1:1, mounts at Vector3.ZERO.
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
MIN_TRIS, MAX_TRIS = 10000, 14000
LOT = 0.10                                             # forecourt lift over the DEM
SITES = {
    "arco": {"glb": "v16_hero_gas_arco_belmont.glb", "pre": "ARCO", "markers": "ArcoBelmont_Markers", "ids": ("1S1E01AA-6700-B1",),
             "brief": (-80.8, -57.3, -636.7, -611.2), "lot": (-92.5, -57.35, -636.95, -596.8)},
    "shell": {"glb": "v16_hero_gas_shell_stark.glb", "pre": "SHELL", "markers": "ShellStark_Markers", "ids": ("1S1E01AA-12900-B2", "1S1E01AA-12900-B1"),
              "brief": (-109.4, -76.9, -951.6, -925.9), "lot": (-109.5, -65.0, -955.1, -924.3)},
    "g76": {"glb": "v16_hero_gas_76_division.glb", "pre": "G76", "markers": "Gas76Division_Markers", "ids": ("1S1E12AA-17600-B1", "1S1E12AA-17600-B2"),
            "brief": (-58.6, -37.5, 673.1, 690.4), "lot": (-59.6, -37.0, 663.9, 709.4)},
}

# ------------------------------------------------------------------------------------------------ survey data
LON0, LAT0 = -122.62234398286, 45.510639853548         # Station 9, the repo's projection origin
KX, KY = 111320.0 * math.cos(math.radians(LAT0)), 111320.0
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
    want = {b for s in SITES.values() for b in s["ids"]}; out = {}
    for f in json.loads((ROOT / "data/buildings.geojson").read_text())["features"]:
        p = f["properties"]
        if p.get("BLDG_ID") in want:
            ring = [((c[0] - LON0) * KX, -(c[1] - LAT0) * KY) for c in f["geometry"]["coordinates"][0]][:-1]
            out[p["BLDG_ID"]] = {"ring": ring, "max": p["MAX_HEIGHT"] * .3048, "avg": p["AVG_HEIGHT"] * .3048}
    assert set(out) == want, want - set(out); return out


FOOT = load_footprints()


# ------------------------------------------------------------------------------------------------ colours and vectors
def srgb(r, g, b):
    f = lambda c: (c / 255.0) / 12.92 if c <= 10.31 else ((c / 255.0 + 0.055) / 1.055) ** 2.4
    return (f(r), f(g), f(b), 1.0)


WHITE, OFFW, CREAM = (1.0, 1.0, 1.0, 1.0), srgb(238, 238, 234), srgb(226, 220, 200)
BLACK, CHAR, DARK, STEELG = srgb(28, 29, 32), srgb(64, 66, 72), srgb(46, 48, 54), srgb(150, 154, 160)
ALU, CHROME, GALV = srgb(196, 199, 203), srgb(232, 234, 238), srgb(170, 174, 178)
SAFETY, YLINE, BRICKR = srgb(246, 198, 32), srgb(236, 186, 60), srgb(146, 74, 56)
A_BLUE, A_NAVY, A_RED = srgb(22, 72, 168), srgb(18, 44, 116), srgb(222, 52, 48)
S_YEL, S_RED, S_GREY = srgb(252, 206, 20), srgb(214, 32, 36), srgb(112, 116, 122)
O_76, O_RED, O_NAVY = srgb(244, 96, 24), srgb(206, 40, 36), srgb(22, 42, 92)
GREEN, GREEN2, BARKC, DIESEL = srgb(96, 158, 82), srgb(136, 182, 96), WHITE, srgb(34, 128, 76)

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
          "OPEN": (1024, 1600, 384, 160), "CLEAR": (1024, 1760, 384, 96), "NUM": (1024, 1856, 384, 64), "NOSMOKE": (1408, 1600, 256, 192),
          "ADA": (1664, 1600, 192, 192), "HOURS": (1856, 1600, 192, 192), "ATM": (1408, 1792, 160, 224), "GRILLE": (1568, 1792, 192, 192), "AIR": (1760, 1792, 288, 224)}
BRAND = {"arco": {"PYLON": (0, 0, 1024, 288), "PRICE": (1024, 0, 360, 812), "EMBLEM": (0, 288, 256, 256), "HEADER": (256, 288, 512, 200), "FOODMART": (0, 544, 1024, 120),
                  "TOBACCO": (0, 664, 1024, 168), "LPRICE": (1384, 0, 200, 260), "FLAG": (1584, 0, 400, 220), "FASCIA": (768, 288, 256, 200)},
         "shell": {"PECTEN": (0, 0, 512, 512), "PRICE": (1024, 0, 360, 812), "STORE": (0, 512, 1024, 160), "HEADER": (512, 0, 512, 160), "VPOWER": (512, 160, 512, 200),
                   "FOODS": (0, 672, 1024, 160), "FASCIA": (1384, 0, 256, 200)},
         "g76": {"BALL": (0, 0, 512, 512), "PRICE": (1024, 0, 360, 812), "STORE": (0, 512, 1024, 160), "HEADER": (512, 0, 512, 160), "DISC": (512, 160, 320, 320),
                 "FOODS": (0, 672, 1024, 160), "FASCIA": (1384, 0, 256, 200)}}
SWATCH = {n: i for i, n in enumerate(["white", "led", "warm", "red", "ablue", "anavy", "orange", "yellow", "green", "ice", "amber", "black", "sred", "navy", "blueglow", "offwhite"])}
MATS = ("TrimInterior", "Signage", "Ground", "GlassClear")

# ------------------------------------------------------------------------------------------------ mesh buckets
SITE, OBJ, REG, BUCKETS, MARK, DROPPED, RNG = None, "", {}, {}, [], 0, random.Random(9)


def begin(key):
    global SITE, REG, DROPPED, RNG
    SITE = key; REG = dict(COMMON, **BRAND[key]); BUCKETS.clear(); MARK.clear(); DROPPED = 0; RNG = random.Random(sum(map(ord, key)) * 31)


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
def drape(band, x0, x1, z0, z1, lift, col=WHITE):
    """Ground rectangle cut on the texture rows and on the DEM grid, so it follows the terrain exactly."""
    hm, wm = GBANDS[band][1:3]; y0, y1 = GROWS[band]
    def cuts(a, b, per, o, step):
        c = {a, b} | {k * per for k in range(math.ceil(a / per), math.floor(b / per) + 1)} | {o + k * step for k in range(math.ceil((a - o) / step), math.floor((b - o) / step) + 1)}
        c = sorted(c); return [v for i, v in enumerate(c) if i == 0 or v - c[i - 1] > .02 or v == b]
    X, Z = cuts(x0, x1, 1e6, _rt["xmin"], _DX), cuts(z0, z1, hm, -_rt["ymin"], _DZ)
    for a, b in zip(X, X[1:]):
        for c, d in zip(Z, Z[1:]):
            k = math.floor((c + d) / 2 / hm) * hm; P = [(a, d), (b, d), (b, c), (a, c)]; vv = lambda z: 1 - (y0 + 1.5 + min(max((z - k) / hm, 0), 1) * (y1 - y0 - 3)) / N; o = math.floor(a / wm)
            emit("Ground", [(x, dem(x, z) + lift, z) for x, z in P], [(x / wm - o, vv(z)) for x, z in P], col)


def stripe(x0, z0, x1, z1, w=.10, col=YLINE):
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
    """Tank fill and monitoring-well covers."""
    for i, (x, z, r) in enumerate(pts):
        y = ly(x, z) + .012; c = (STEELG, S_RED, OFFW, SAFETY)[i % 4]; cyl("METAL", (x, y - .01, z), (x, y + .012, z), r, r, 12, CHAR); cyl("PAINT", (x, y + .011, z), (x, y + .018, z), r * .72, r * .70, 10, c)


def bollard(x, z, y=None, sleeve=SAFETY, top=None, h=.98, sides=9):
    y = ly(x, z) if y is None else y; c = sleeve; tube("PAINT", [(x, y - .04, z), (x, y + h * .70, z), (x, y + h * .70, z), (x, y + h, z), (x, y + h + .05, z)], [.082, .082, .088, .088, .045], sides, [c] * (2 * sides) + [top or c] * (3 * sides), False)
    cyl("PAINT", (x, y + h + .049, z), (x, y + h + .066, z), .046, .01, sides, top or c); cyl("RUBBER", (x, y + .46, z), (x, y + .54, z), .0845, .0845, sides, WHITE if top is None else A_BLUE, False)
    mark("BOLLARD", (x, y, z), AXES, (.18, h, .18))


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


STYLE = {"arco": dict(body=OFFW, trim=A_BLUE, sleeve=OFFW, top=SAFETY, bin=A_BLUE, grades=("ablue", "white", "red")),
         "shell": dict(body=OFFW, trim=S_RED, sleeve=SAFETY, top=None, bin=S_YEL, grades=("white", "yellow", "sred")),
         "g76": dict(body=srgb(224, 226, 230), trim=O_76, sleeve=SAFETY, top=None, bin=O_76, grades=("white", "ice", "orange"))}


def hose(w, W, y, side):
    """Whip hose from the cabinet top, looping down and back up to its nozzle in the boot. side: -1 left, 1 right."""
    e = W / 2 + side * W / 2; f = lambda a, v, d: w.p(e + side * a, y + v, d); P = [f(-.03, 1.66, -.10), f(.075, 1.80, .00), f(.105, 1.62, .13), f(.10, 1.05, .22), f(.085, .58, .27), f(.03, .36, .30), f(-.05, .44, .30), f(-.095, .72, .25), f(-.10, .98, .17)]
    tube("RUBBER", P, .0165, 5, BLACK); b = [f(-.10, .98, .17), f(-.10, 1.07, .155), f(-.10, 1.19, .135), f(-.10, 1.26, .10)]
    tube("PAINT", b, [.022, .030, .030, .020], 6, DARK if SITE != "g76" else O_RED, True); tube("METAL", [f(-.10, 1.255, .105), f(-.10, 1.285, .055), f(-.10, 1.24, .02)], .0125, 5, CHROME)
    for a, c in (((1.05, .19), (1.10, .205)), ((1.10, .205), (1.20, .185))): beam("METAL", f(-.10, a[0], a[1]), f(-.10, c[0], c[1]), .016, .010, BLACK)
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
        for a in (.10, W - .12): w.b("METAL", a, a + .02, y + .48, y + 1.745, 0, .016, ALU, top=False)
        w.b("METAL", .19, .47, y + 1.02, y + 1.31, .0, .035, DARK, bottom=True); S("PUMP", w.r(.20, .46, y + 1.03, y + 1.30, .0365), sub=(.10, .43, .425, .64))   # card terminal
        w.b("METAL", .215, .445, y + 1.315, y + 1.335, 0, .07, BLACK, bottom=True)                                                                     # its sun hood
        for k in range(3): u = .50 + k * .125; w.b("*" + st["grades"][k], u, u + .105, y + .80, y + .905, .004, .024, bottom=True); S("PUMP", w.r(u + .008, u + .097, y + .808, y + .897, .0255), sub=(.475 + .156 * k, .25, .606 + .156 * k, .332))
        S("NUM", w.r(.15, .25, y + 1.60, y + 1.70, .01), sub=((num - 1) / 6, 0, num / 6, 1)); num += 1
        hose(w, W, y, 1)
    if SITE == "arco":                                 # arched blue header carried on two white posts
        for a in (-.80, .80): box("PAINT", comb(c(1.06), (a, A)), (.11, 2.12, .26), OFFW, R, "bt"); box("PAINT", comb(c(.14), (a, A)), (.15, .28, .30), A_BLUE, R)
        o = [(-.96, 0), (.96, 0), (.96, .26)] + [(.96 * math.cos(math.pi * k / 9), .26 + .20 * math.sin(math.pi * k / 9)) for k in range(1, 9)] + [(-.96, .26)]
        plate("HEADER", o, c(2.10), sc(R[0], 1 if axis == "x" else -1), UP, .56, ("PAINT", A_BLUE)); box("PAINT", c(2.095), (1.92, .03, .56), OFFW, R, "ns")
    else:
        for a in (-.34, .34): box("METAL", comb(c(1.90), (a, A)), (.07, .18, .30), GALV, R, "bt")
        plate("HEADER", rrect(1.28, .40, .06 if SITE == "shell" else .14, 2), c(2.18), sc(R[0], 1 if axis == "x" else -1), UP, .62, ("PAINT", S_YEL if SITE == "shell" else O_76))
    mark("PROP", c(1.0), R, (W + .1, 2.0, D + .1)); return num


def service_bin(x, z, axis, y):
    """Trash can, squeegee bucket and towel box in one post-mounted unit."""
    st = STYLE[SITE]; R = AXES if axis == "x" else ((0, 0, 1.0), UP, (-1.0, 0, 0)); P = lambda a, h, b=0.0: comb((x, y + h, z), (a, R[0]), (b, R[2]))
    box("PAINT", P(-.26, .45), (.44, .88, .46), st["bin"], R); box("PAINT", P(-.26, .94), (.48, .12, .50), DARK, R, ""); [E("black", [P(-.42, .76, s * .2325), P(-.10, .76, s * .2325), P(-.10, .87, s * .2325), P(-.42, .87, s * .2325)], sc(R[2], s)) for s in (-1, 1)]
    beam("METAL", P(.18, 0), P(.18, 1.34), .05, .05, DARK); box("PAINT", P(.18, 1.18), (.28, .26, .24), OFFW, R, ""); box("PAINT", P(.18, .62), (.26, .26, .30), srgb(40, 96, 176), R, "t"); E("ice", [P(a, .70, b) for a, b in ((.06, .14), (.30, .14), (.30, -.14), (.06, -.14))], UP)
    for b in (-.07, .07): beam("METAL", P(.16, .64, b), P(.30, 1.06, b), .018, .018, SAFETY); beam("RUBBER", P(.29, 1.07, b - .09), P(.29, 1.07, b + .09), .03, .04, BLACK, True)
    mark("PROP", P(-.05, .6), R, (.9, 1.2, .5))


def island(cx, cz, L, axis, pumps, cols, num, ysoff, bins=(0.0,), ends=True):
    """Raised concrete island with steel nosing, rounded ends, dispensers, columns and end bollards. Offsets run along the axis."""
    A = (1, 0) if axis == "x" else (0, 1); at = lambda a, b=0.0: (cx + A[0] * a + A[1] * b, cz + A[1] * a + A[0] * b); W = 1.22; g = [ly(*at(a)) for a in (-L / 2, 0, L / 2)]; y = max(g) + .13; lo = min(g) - .12
    o = [(L / 2 - .3, -W / 2), (L / 2 - .08, -W / 2 + .2), (L / 2, -.12), (L / 2, .12), (L / 2 - .08, W / 2 - .2), (L / 2 - .3, W / 2)]; o += [(-a, -b) for a, b in o]; P = [at(*q) for q in o]; n = len(P)
    T("CONC", [(a, y, b) for a, b in P], OFFW, UP)
    for a, b in zip(P, P[1:] + P[:1]):
        v = (a[0] + b[0] - 2 * cx, 0, a[1] + b[1] - 2 * cz); T("CONC", [(a[0], lo, a[1]), (b[0], lo, b[1]), (b[0], y - .05, b[1]), (a[0], y - .05, a[1])], OFFW, v); T("METAL", [(a[0], y - .05, a[1]), (b[0], y - .05, b[1]), (b[0], y, b[1]), (a[0], y, a[1])], SAFETY if SITE != "arco" else GALV, v)
    for a in pumps: num = dispenser(*at(a), axis, y, num)
    for k, a in enumerate(cols): column(*at(a), y, ysoff, k, axis)
    for a in bins: service_bin(*at(a), axis, y)
    for s in (-1, 1) if ends else (): [bollard(*at(s * (L / 2 - .17), b), y, STYLE[SITE]["sleeve"], STYLE[SITE]["top"]) for b in (-.36, .36)]
    mark("PROP", (cx, (y + lo) / 2, cz), AXES, (L if axis == "x" else W, y - lo, W if axis == "x" else L)); return num


def column(x, z, y, top, k, axis):
    """Clad steel column: base plate with anchor nuts, painted wrap, downspout, call-button sign."""
    st = STYLE[SITE]; col = {"arco": CREAM, "shell": OFFW, "g76": OFFW}[SITE]; box("METAL", (x, y + .015, z), (.50, .03, .50), GALV)
    for a in (-.2, .2):
        for b in (-.2, .2): cyl("METAL", (x + a, y + .03, z + b), (x + a, y + .065, z + b), .022, .022, 5, STEELG)
    box("PAINT", (x, (y + top) / 2, z), (.30, top - y, .30), col, skip="bt"); box("PAINT", (x, y + .58, z), (.33, 1.10, .33), {"arco": CREAM, "shell": S_YEL, "g76": O_76}[SITE]); box("PAINT", (x, top - .08, z), (.44, .16, .44), col, skip="t")
    d = (0, 1) if axis == "x" else (1, 0)
    for s in (-1, 1):
        w = pump_wall((x + d[0] * s * .15, z + d[1] * s * .15), (d[0] * s, d[1] * s), .30); S("NOSMOKE", w.r(.03, .27, y + 1.62, y + 1.80, .006))
        if s == 1 and k == 0: w.b("PAINT", .06, .24, y + 1.15, y + 1.55, .015, .10, S_RED); w.b("METAL", .10, .20, y + 1.55, y + 1.60, .03, .08, BLACK)                # extinguisher cabinet
    e = (1, 0) if axis == "x" else (0, 1); tube("METAL", [(x + e[0] * .19, y + .2, z + e[1] * .19), (x + e[0] * .19, top, z + e[1] * .19)], .03, 6, col); mark("POLE", (x, y, z), AXES, (.34, top - y, .34))


# ------------------------------------------------------------------------------------------------ canopies
def canopy(pts, y0, y1, lights, tags=()):
    """Flat canopy on a surveyed quad (SW, SE, NE, NW): brand fascia, parapet gutter, ribbed deck with purlins, panelled soffit, LED fixtures."""
    ws = [Wall(pts[i], pts[(i + 1) % 4]) for i in range(4)]; h = y1 - y0; part("Canopy")
    if SITE == "arco":                                 # white pan with a convex blue bar; the bar is lit
        prof = [("PANEL", OFFW, (-.07, y0), (-.07, y0 + .27 * h)), ("PAINT", OFFW, (-.07, y0 + .27 * h), (-.02, y0 + .27 * h)), ("*ablue", 0, (-.02, y0 + .27 * h), (0, y0 + .35 * h)), ("*ablue", 0, (0, y0 + .35 * h), (0, y0 + .52 * h)),
                ("*anavy", 0, (0, y0 + .52 * h), (-.03, y0 + .68 * h)), ("PAINT", OFFW, (-.03, y0 + .68 * h), (-.07, y0 + .68 * h)), ("PANEL", OFFW, (-.07, y0 + .68 * h), (-.07, y1 - .05)), ("METAL", OFFW, (-.07, y1 - .05), (-.04, y1 - .05)), ("METAL", OFFW, (-.04, y1 - .05), (-.04, y1))]
    elif SITE == "shell":                              # yellow face, thin white reveal, glowing red bar along the bottom
        prof = [("*sred", 0, (-.05, y0), (0, y0 + .03)), ("*sred", 0, (0, y0 + .03), (0, y0 + .22)), ("PAINT", OFFW, (0, y0 + .22), (-.06, y0 + .24)), ("*white", 0, (-.06, y0 + .24), (-.06, y0 + .29)), ("PAINT", S_YEL, (-.06, y0 + .29), (-.02, y0 + .30)),
                ("*yellow", 0, (-.02, y0 + .30), (-.02, y1 - .06)), ("METAL", S_YEL, (-.02, y1 - .06), (0, y1 - .05)), ("METAL", S_YEL, (0, y1 - .05), (0, y1))]
    else:                                              # orange over a white reveal over red
        prof = [("*sred", 0, (-.04, y0), (-.02, y0 + .02)), ("*sred", 0, (-.02, y0 + .02), (-.02, y0 + .20)), ("PAINT", OFFW, (-.02, y0 + .20), (-.06, y0 + .21)), ("*white", 0, (-.06, y0 + .21), (-.06, y0 + .31)), ("PAINT", O_76, (-.06, y0 + .31), (0, y0 + .33)),
                ("*orange", 0, (0, y0 + .33), (0, y1 - .10)), ("*orange", 0, (0, y1 - .10), (-.06, y1 - .03)), ("METAL", O_76, (-.06, y1 - .03), (-.06, y1))]
    last = prof[-1][3][0]
    for w in ws:
        for band, col, a, b in prof: w.sweep(band, a, b, col or WHITE)
        w.sweep("METAL", (last, y1), (-.26, y1), OFFW if SITE == "arco" else GALV); skin("PAINT", [w.p(.26, y1 - .36, -.26), w.p(w.L - .26, y1 - .36, -.26), w.p(w.L - .26, y1, -.26), w.p(.26, y1, -.26)], tint(OFFW, .8), sc(w.n, -1))
        w.sweep("PAINT", (-.16, y0 + .001), (prof[0][2][0], y0), OFFW)
    ins = lambda e, y: [tuple(comb((p[0], y, p[1]), (-e, ws[i].n), (-e, ws[i - 1].n))) for i, p in enumerate(pts)]
    T("DECK" if SITE != "arco" else "ROOF", ins(.26, y1 - .36), WHITE if SITE != "arco" else srgb(214, 214, 212), UP, axis=ws[0].u); T("SOFFIT", ins(.05, y0), WHITE, (0, -1, 0), axis=ws[0].u)
    L, D = ws[0].L, ws[1].L; C = lambda a, b, y: tuple(comb((pts[0][0], y, pts[0][1]), (a * L, ws[0].u), (b * D, ws[1].u)))
    if SITE != "arco":                                 # exposed purlin grid seen on both orthos
        for a in (.25, .5, .75): beam("METAL", C(a, .03, y1 - .29), C(a, .97, y1 - .29), .12, .13, srgb(120, 122, 126))
        for b in (.2, .4, .6, .8): beam("METAL", C(.03, b, y1 - .22), C(.97, b, y1 - .22), .09, .10, srgb(138, 140, 142))
    for a, b in ((.06, .06), (.94, .94)): q = C(a, b, y1 - .36); cyl("METAL", q, add(q, (0, .07, 0)), .11, .07, 7, CHAR)                            # roof drains
    X, Z = ws[0].u, ws[1].u
    for a, b in lights:                                # surface-mounted LED panels: housing, bevel, lens
        q = C(a, b, y0); r = lambda i, j, k, dy: tuple(comb(add(q, (0, dy, 0)), (i * k, X), (j * k, Z))); ring = ((-1, -1), (1, -1), (1, 1), (-1, 1))
        for (i, j), (m, n) in zip(ring, ring[1:] + ring[:1]):
            o = tuple(comb((0, 0, 0), (i + m, X), (j + n, Z))); T("METAL", [r(i, j, .36, 0), r(m, n, .36, 0), r(m, n, .36, -.05), r(i, j, .36, -.05)], OFFW, o); T("METAL", [r(i, j, .36, -.05), r(m, n, .36, -.05), r(m, n, .27, -.075), r(i, j, .27, -.075)], OFFW, (0, -1, 0))
        E("led", [r(i, j, .27, -.07) for i, j in ring], (0, -1, 0))
    part("Signs")
    for side, t in tags:                               # 12'-6" clearance tag hung under the fascia
        w = ws[side]; u = w.L * t; S("CLEAR", w.r(u - .36, u + .36, y0 - .20, y0 - .02, .0)); skin("PAINT", w.r(u - .36, u + .36, y0 - .20, y0 - .02, -.01), OFFW, sc(w.n, -1))
    m = C(.5, .5, y1 - .30); mark("FLOOR", (m[0], y1 - .46, m[2]), (X, UP, cross(X, UP)), (L - .5, .20, D - .5)); return ws


def disc(region, w, u, v, r, d0, d1, side, n=20):
    """Round badge standing off a wall."""
    O = w.p(u, v, (d0 + d1) / 2); plate(region, [(r * math.cos(2 * math.pi * k / n), r * math.sin(2 * math.pi * k / n)) for k in range(n)], O, w.u, UP, d1 - d0, ("PAINT", side), back=False)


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


def ball(c, R, r, seg=24, rings=7):
    """Sphere as two hemispheres, each carrying the 76 decal straight on, so it reads from both streets."""
    for sgn in (1, -1):
        rr = sc(R, sgn); nn = cross(rr, UP); P, uv, F = [comb(c, (r, nn))], [_uv("BALL", .5, .5)], []
        for i in range(1, rings + 1):
            a = math.pi / 2 * i / rings
            for k in range(seg): b = 2 * math.pi * k / seg; x, y = math.sin(a) * math.cos(b), math.sin(a) * math.sin(b); P.append(comb(c, (r * x, rr), (r * y, UP), (r * math.cos(a), nn))); uv.append(_uv("BALL", .5 + x * .495, .5 + y * .495))
            for k in range(seg): m = (k + 1) % seg; F.append((0, 1 + k, 1 + m) if i == 1 else (1 + (i - 2) * seg + k, 1 + (i - 1) * seg + k, 1 + (i - 1) * seg + m, 1 + (i - 2) * seg + m))
        emit("Signage", P, uv, WHITE, F, True)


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


# ------------------------------------------------------------------------------------------------ the three sites
def ring_walls(ring):
    """Every surveyed edge as a wall seen from outside (the county rings run NE, NW, SW, SE)."""
    return [Wall(ring[i], ring[(i + 1) % len(ring)]) for i in range(len(ring))]


def parapet(w, top, h, face, col, m=(1, 1), stripe_=None):
    """Roof-edge fascia board with a drip, coping and the inner upstand."""
    part("Building"); a = top - h; w.sweep("PAINT", (0, a), (.06, a), col, m); w.sweep(face, (.06, a), (.06, top - .05), col, m); w.sweep("METAL", (.06, top - .05), (.08, top - .05), GALV, m); w.sweep("METAL", (.08, top - .05), (.08, top), GALV, m); w.sweep("METAL", (.08, top), (-.20, top), GALV, m)
    skin("PAINT", [w.p(.2, top - .24, -.20), w.p(w.L - .2, top - .24, -.20), w.p(w.L - .2, top, -.20), w.p(.2, top, -.20)], tint(OFFW, .8), sc(w.n, -1))
    if stripe_: w.sweep(stripe_, (.064, a + .03), (.064, a + .11), WHITE, m)


def lot(tank=()):
    x0, x1, z0, z1 = SITES[SITE]["lot"]; part("Forecourt"); drape("ASPH", x0, x1, z0, z1, LOT)
    P = [(x0, z0), (x1, z0), (x1, z1), (x0, z1)]
    for (a, b), (c, d) in zip(P, P[1:] + P[:1]):
        n = max(1, round(math.hypot(c - a, d - b) / 11)); o = ((b + d) / 2 - (z0 + z1) / 2) * (0 if a == c else 1), ((a + c) / 2 - (x0 + x1) / 2) * (1 if a == c else 0)
        for k in range(n): p, q = [(a + (c - a) * t / n, b + (d - b) * t / n) for t in (k, k + 1)]; T("CONC", [(p[0], dem(*p) - .25, p[1]), (q[0], dem(*q) - .25, q[1]), (q[0], ly(*q), q[1]), (p[0], ly(*p), p[1])], STEELG, (o[1], 0, o[0]))
    for r in tank: drape("PADS", *r, LOT + .006, OFFW)
    xm, zm = (x0 + x1) / 2, (z0 + z1) / 2
    for a, b in ((x0, xm), (xm, x1)):
        for c, d in ((z0, zm), (zm, z1)): slab(a, b, c, d, LOT)


def sign_band(w, u0, u1, v0, v1, d, top, low=None, split=.0):
    """Shallow lit sign box along a facade; low: second colour for the bottom strip."""
    part("Signs"); m = v0 + (v1 - v0) * split
    if low: w.b(low, u0, u1, v0, m, 0, d + .03, bottom=True)
    w.b(top, u0, u1, m, v1, 0, d, bottom=not low)


def letters(region, w, um, v0, h, d):
    x, y, a, b = REG[region]; W = h * a / b; S(region, w.r(um - W / 2, um + W / 2, v0, v0 + h, d))


def window_signs(w, items, F):
    """Posters and a neon OPEN sign just inside the glass. items: (region, u, v above floor, height)."""
    part("Signs")
    for reg, u, v, h in items: x, y, a, b = REG[reg]; W = h * a / b; S(reg, w.r(u - W / 2, u + W / 2, F + v, F + v + h, -.094))


def food_mart(w, u, v0, m, v1):
    """FOOD MART on the navy band with 24 HOURS under its left end on the lighter strip."""
    h = v1 - m - .06; W = h * 640 / 120; S("FOODMART", w.r(u - W / 2, u + W / 2, m + .03, m + .03 + h, .226), sub=(0, 0, .622, 1)); k = m - v0 - .03; S("FOODMART", w.r(u - W / 2, u - W / 2 + k * 3.2, v0 + .015, v0 + .015 + k, .256), sub=(.628, 0, 1, 1))


def arco():
    f = FOOT["1S1E01AA-6700-B1"]; r = f["ring"]; g = dem(-69.0, -624.0); TOP = g + f["max"]; SOF = TOP - .80; PAR = g + f["avg"] - .03; zn = r[2][1]
    xw = r[5][0] + (r[6][0] - r[5][0]) * (zn - r[5][1]) / (r[6][1] - r[5][1]); nw = (xw, zn); body = [r[2], r[9], r[8], r[7], r[6], nw]; F = max(dem(*p) for p in body) + LOT + .07; C = F + 2.78; base = min(dem(*p) for p in body) - .95
    lot(((-92.3, -83.6, -625.6, -613.1), (-64.3, -60.5, -624.6, -611.0), (-81.2, -68.8, -633.4, -629.9)))
    # --- two canopies, each over one island with two dispensers and two columns (photo order: pump, column, column, pump)
    east = canopy([r[10], r[11], r[0], r[1]], SOF, TOP, [(a, b) for a in (.16, .84) for b in (.2, .5, .8)], ((1, .5), (2, .30)))
    north = canopy([nw, r[3], r[4], r[5]], SOF, TOP, [(a, b) for a in (.2, .5, .8) for b in (.18, .82)], ((1, .78), (3, .3)))
    for w, t in ((east[0], .62), (east[2], .30), (north[1], .78), (north[3], .30)): part("Signs"); disc("EMBLEM", w, w.L * t, SOF + .42, .40, 0, .09, OFFW)
    part("Pumps"); n = island(-62.35, -617.65, 11.2, "z", (-3.55, 3.55), (-1.75, 1.75), 1, SOF); island(-74.9, -631.65, 11.2, "x", (-3.55, 3.55), (-1.75, 1.75), n, SOF)
    # --- store: cream split-face stone on the two public fronts, painted block behind
    ws = ring_walls(r); Ew, Nw, Sw = Wall(r[9], r[2]), Wall(r[2], nw), ws[8]; W1, W2, W3 = Wall(nw, r[6]), ws[6], ws[7]; top = PAR - .40; h = F + 2.42
    E_ops = [(.85, 3.75, F + .5, h, "win", 3), (4.25, 7.15, F + .5, h, "win", 3), (7.65, 9.65, F, h, "door", 2), (11.75, 12.75, F, h, "door", 1), (12.85, 14.85, F + .5, h, "win", 2)]
    N_ops = [(.8, 3.0, F + .5, h, "win", 2), (4.6, 7.4, F + .5, h, "win", 3)]
    facade(Ew, base, top, E_ops, "ASHLAR", WHITE, F, C, sill=1.38); facade(Nw, base, top, N_ops, "ASHLAR", WHITE, F, C)
    facade(Sw, base, top, [(2.2, 3.15, F, F + 2.1, "steel", 1), (9.9, 10.85, F, F + 2.1, "steel", 1)], "CMU", CREAM, F, C); facade(W1, base, top, [], "CMU", CREAM, F, C, False); facade(W2, base, top, [], "CMU", CREAM, F, C, False); facade(W3, base, top, [(3.0, 3.95, F, F + 2.1, "steel", 1)], "CMU", CREAM, F, C, False)
    for w, m in ((Sw, (1, 1)), (Ew, (1, 1)), (Nw, (1, 1)), (W1, (1, -1)), (W2, (-1, 1)), (W3, (1, 1))): parapet(w, PAR, .40, "PANEL", OFFW, m)
    part("Building"); T("ROOF", [(p[0], PAR - .24, p[1]) for p in (nw, (xw, r[8][1]), r[9], r[2])], WHITE, UP); T("ROOF", [(p[0], PAR - .24, p[1]) for p in (r[6], r[7], r[8], (xw, r[8][1]))], WHITE, UP)
    yr = PAR - .24; hvac(-76.6, -620.4, yr, 1.5, 1.1, .50); hvac(-74.6, -620.9, yr, 1.2, 1.0, .48); roof_vents(((-73.0, -618.2), (-72.1, -616.0), (-78.0, -613.4), (-69.5, -623.9)), yr)
    for x in (-77.4, -76.0): box("PAINT", (x, yr + .10, -613.6), (1.1, .20, 1.1), OFFW, skip="bt"); E("offwhite", [(x + a * .5, yr + .21, -613.6 + b * .5) for a, b in ((-1, 1), (1, 1), (1, -1), (-1, -1))], UP)                 # skylights
    for u in (.35, 10.9): part("Building"); tube("METAL", [Sw.p(u, top, .07), Sw.p(u, base + 1.1, .07)], .04, 6, CREAM)
    for u, hh in ((5.2, .9), (5.9, .55)): Sw.b("METAL", u, u + .5, F + .7, F + .7 + hh, 0, .18, STEELG, bottom=True)                                                                     # meter and panel
    # --- raised walk along the front, as in the photo
    part("Building"); W = 1.36; T("CONC", [Ew.p(0, F - .012, 0), Ew.p(0, F - .012, W), Ew.p(Ew.L, F - .012, W), Ew.p(Ew.L, F - .012, 0)], OFFW, UP); Ew.q("CONC", 0, Ew.L, base + .6, F - .012, W, tint(OFFW, .9)); [T("CONC", [Ew.p(u, base + .6, 0), Ew.p(u, base + .6, W), Ew.p(u, F - .012, W), Ew.p(u, F - .012, 0)], OFFW, sc(Ew.u, s)) for u, s in ((0, -1), (Ew.L, 1))]
    solid(Ew, 0, Ew.L, F - .31, F - .01, -.1, W, "FLOOR")
    # --- blue bands: FOOD MART / 24 HOURS and DISCOUNT TOBACCO
    v0, v1 = F + 2.46, F + 3.24; sign_band(Ew, .10, 10.35, v0, v1, .22, "*anavy", "*ablue", .29); sign_band(Ew, 10.45, Ew.L - .05, v0, v1, .22, "*anavy", "*ablue", .29); m = v0 + (v1 - v0) * .29
    food_mart(Ew, 4.6, v0, m, v1); letters("TOBACCO", Ew, 12.9, m + .03, v1 - m - .06, .226); sign_band(Nw, .05, 7.7, v0, v1, .22, "*anavy", "*ablue", .29); food_mart(Nw, 3.9, v0, m, v1)
    window_signs(Ew, [("OPEN", 3.05, 1.35, .30), ("POST0", 1.45, .95, .62), ("POST1", 4.85, 1.05, .70), ("POST2", 6.5, 1.0, .62), ("POST3", 14.3, 1.1, .70)], F); window_signs(Nw, [("POST2", 1.4, 1.0, .7), ("OPEN", 5.2, 1.5, .26), ("POST0", 6.7, .95, .66)], F)
    part("Props"); ice_box(Ew, 10.72, F); propane_cage(Ew, 13.9, F); p = Ew.p(7.38, 0, .55); trash_can(p[0], p[2], F, DARK)
    for u in (9.75, 11.75, 13.0, 15.1, 4.0): q = Ew.p(u, 0, W - .16); bollard(q[0], q[2], F, OFFW, SAFETY)
    # --- inside
    X0, X1, Z0, Z1 = -78.95, r[9][0] - T_W - .03, zn + T_W, r[9][1] - T_W; room(X0, X1, Z0, Z1, F, C, [(x, z) for x in (-76.4, -73.2, -70.0) for z in (-624.0, -620.6, -617.2, -613.8)])
    iw = Wall((X0, Z1), (X0, Z0)); iw.q("INWALL", 0, iw.L, F, C); coolers(iw, 3.6, 10, F); ins = Wall((X1, Z1), (X0, Z1)); counter(ins, .5, 4.9, F); inn = Wall((X0, Z0), (X1, Z0)); coffee_bar(inn, .95, 2.5, F)
    for x in (-75.6, -73.3, -71.0): gondola(x, -619.7, 5.2, "z", F)
    # --- the pole sign on the corner: cabinet, price board hung on the right, flag
    sx, sz = -58.35, -634.55; y = ly(sx, sz); R = (.7071, 0.0, -.7071); part("Forecourt"); q = lambda a, b: (sx + a * .7071 + b * .7071, sz - a * .7071 + b * .7071)
    planter([q(-2.1, -.75), q(-2.1, .75), q(2.1, .75), q(2.1, -.75)], [(*q(a, b), rr, hh, c) for a, b, rr, hh, c in ((-1.6, .2, .34, .36, GREEN), (-.9, -.3, .30, .30, GREEN2), (-.5, .35, .22, .22, srgb(220, 170, 40)), (.7, -.35, .32, .34, GREEN), (1.2, .3, .24, .22, srgb(226, 184, 60)), (1.7, -.1, .34, .36, GREEN2))])
    part("Signs"); O = (sx, y, sz); tube("PAINT", [(sx, y - .2, sz), (sx, y + 5.2, sz)], .135, 10, OFFW); cyl("METAL", (sx, y + .12, sz), (sx, y + .17, sz), .26, .26, 10, GALV)
    plate("PYLON", rrect(5.0, 1.41, .18, 3), (sx, y + 5.86, sz), R, UP, .40, ("PAINT", OFFW)); c = comb(O, (.98, R), (2.80, UP)); plate("PRICE", rrect(1.6, 3.6, .02, 1), c, R, UP, .24, ("PAINT", A_NAVY))
    for v in (1.15, 2.8, 4.45): beam("METAL", comb(O, (0, R), (v, UP)), comb(O, (.24, R), (v, UP)), .08, .08, OFFW)
    plate("LPRICE", rrect(.55, .72, .02, 1), comb(O, (-.52, R), (.62, UP)), R, UP, .03, ("METAL", ALU)); beam("METAL", comb(O, (-.52, R), (.05, UP)), comb(O, (-.52, R), (.28, UP)), .04, .04, GALV)
    a, b = comb(O, (-.10, R), (4.28, UP)), comb(O, (-1.55, R), (4.62, UP)); cyl("METAL", a, b, .022, .016, 6, ALU); L_ = sub(b, a); P = [comb(a, (.98, L_)), comb(a, (.18, L_)), comb(a, (.22, L_), (-.66, UP)), comb(a, (.90, L_), (-.82, UP))]; nn = cross(R, UP)
    for s in (1, -1): Q = [P[3], P[2], P[1], P[0]] if s > 0 else [P[2], P[3], P[0], P[1]]; S("FLAG", [comb(p, (s * .004, nn)) for p in Q], sub=(0, 0, 1, 1) if s > 0 else (1, 0, 0, 1))
    mark("POLE", O, AXES, (.30, 6.5, .30))
    # --- lot: stall lines, hatched walk, tank covers, propane tank, storage container
    part("Forecourt"); lids([(x, z, .30) for x in (-86.0, -91.3) for z in (-624.0, -621.1, -618.1, -614.9)])
    for z in (-624.2, -620.9, -617.6, -614.3): stripe(-85.4, z, -82.6, z + .8)
    for x in (-81.4, -78.0, -74.6, -71.2): stripe(x, -610.7, x + 2.2, -607.7)
    for x in (-87.4, -84.3, -81.2): stripe(x, -601.0, x, -597.4)
    stripe(-68.4, -610.9, -68.4, -597.6); stripe(-66.7, -610.9, -66.7, -601.4)
    for k in range(13): stripe(-68.3, -610.2 + k * .72, -66.8, -610.7 + k * .72)
    stripe(-65.1, -601.4, -68.4, -601.4); stripe(-65.1, -601.4, -65.1, -597.5); [stripe(-68.2 + k * .8, -597.8, -67.0 + k * .8 if k < 3 else -65.2, -600.9) for k in range(3)]; stripe(-62.3, -609.8, -62.3, -597.6, .10, OFFW); decal("ADA", -63.7, -600.1, 1.1, 1.1, (0, 1))
    for x in (-85.8, -82.7, -63.7): wheel_stop(x, -597.6)
    part("Props"); x, z = -76.0, -598.5; y = ly(x, z); box("PAINT", (x, y + 1.22, z), (4.2, 2.3, 2.1), OFFW); box("METAL", (x, y + .05, z), (4.2, .14, 2.1), CHAR); mark("PROP", (x, y + 1.2, z), AXES, (4.2, 2.4, 2.1))
    for k in range(9): box("PAINT", (x - 1.9 + k * .475, y + 1.22, z - 1.065), (.16, 2.1, .03), tint(OFFW, .93), skip="bt" + "s")
    for s in (-1, 1): box("METAL", (x + 2.11, y + 1.2, z + s * .25), (.04, 2.0, .03), GALV, skip="bw")
    x, z = -71.2, -599.2; y = ly(x, z); tube("PAINT", [(x - 1.55, y + 1.0, z), (x - 1.42, y + 1.0, z), (x - 1.1, y + 1.0, z), (x + 1.1, y + 1.0, z), (x + 1.42, y + 1.0, z), (x + 1.55, y + 1.0, z)], [.12, .36, .50, .50, .36, .12], 14, OFFW, True)   # propane tank
    for s in (-.8, .8): box("CONC", (x + s, y + .28, z), (.28, .62, .9), OFFW); box("PAINT", (x + s * .2, y + 1.56, z), (.10, .14, .10), S_RED)
    for s in (-1, 1): beam("METAL", (x + s * 1.1, y, z - 1.1), (x + s * 1.1, y + 2.35, z - 1.1), .07, .07, A_BLUE); bollard(x + s * 1.9, z - 1.0, None, OFFW, SAFETY)
    T("PANEL", [(x - 1.3, y + 2.36, z - 1.5), (x + 1.3, y + 2.36, z - 1.5), (x + 1.3, y + 2.52, z - .4), (x - 1.3, y + 2.52, z - .4)], A_BLUE, UP); T("PANEL", [(x - 1.3, y + 2.34, z - 1.5), (x + 1.3, y + 2.34, z - 1.5), (x + 1.3, y + 2.50, z - .4), (x - 1.3, y + 2.50, z - .4)], A_BLUE, (0, -1, 0)); box("PAINT", (x, y + .75, z - 1.0), (.7, 1.2, .35), OFFW); S("PROPANE", [(x + .3, y + .3, z - 1.18), (x - .3, y + .3, z - 1.18), (x - .3, y + 1.2, z - 1.18), (x + .3, y + 1.2, z - 1.18)]); mark("PROP", (x, y + .8, z), AXES, (3.1, 1.6, 1.1))
    air_station(-90.9, -598.3, math.pi)
    solid(W1, 0, W1.L, base, PAR, -T_W, 0)
    mark("FLOOR", ((xw + r[9][0]) / 2, yr - .1, (zn + r[9][1]) / 2), AXES, (r[9][0] - xw, .2, r[9][1] - zn)); iwm = iw.p(iw.L / 2, (F + C) / 2, -.08); mark("BOX", iwm, (iw.u, UP, iw.n), (iw.L, C - F, .12))
    return {"canopy_top": TOP, "footprint": r}


def shell():
    f, b = FOOT["1S1E01AA-12900-B2"], FOOT["1S1E01AA-12900-B1"]; r, q = f["ring"], b["ring"]; g = dem(-84.5, -942.3); TOP = g + f["max"]; SOF = TOP - .92
    lot(((-91.0, -86.2, -950.2, -934.4), (-82.8, -78.0, -950.2, -934.4), (-97.4, -94.2, -941.6, -938.4)))
    cw = canopy([r[2], r[3], r[0], r[1]], SOF, TOP, [(a, c) for a in (.09, .38, .62, .91) for c in (.2, .5, .8)], ((1, .5), (2, .5)))
    for k, t in ((1, .86), (2, .14), (3, .14), (0, .86)): part("Signs"); w = cw[k]; pecten(w.p(w.L * t, SOF + .50, .05), w.u, UP, .50, .09, False)
    part("Pumps"); n = island(-88.6, -942.3, 12.4, "z", (-2.9, 2.9), (-4.9, 4.9), 1, SOF); island(-80.4, -942.3, 12.4, "z", (-2.9, 2.9), (-4.9, 4.9), n, SOF)
    # --- Jacksons: long, low, flat-roofed block store facing the pumps; its CMU annex is the stub on the survey
    ws = ring_walls(q); Nw, Ae, An, Aw, As, Ww, Sw, Ew = ws; k = (q[5][0], q[1][1]); Nw, Ww = Wall(q[0], k), Wall(k, q[6]); core = [q[0], q[1], q[5], q[6], q[7]]; ga = dem(-104.5, -935.0); F = dem(-100.7, -939.4) + LOT + .09; F = max(F, max(dem(*p) for p in core) + LOT + .04); PAR = ga + b["avg"] + .12; base = min(dem(*p) for p in core) - .95; C = F + 2.58; top = PAR - .36; h = F + 2.22
    E_ops = [(.9, 3.5, F + .45, h, "win", 2), (3.9, 6.5, F + .45, h, "win", 2), (6.9, 9.5, F + .45, h, "win", 2), (9.9, 12.2, F + .45, h, "win", 2), (12.55, 14.55, F, h, "door", 2), (14.9, 17.2, F + .45, h, "win", 2)]
    facade(Ew, base, top, E_ops, "CMU", OFFW, F, C); facade(Sw, base, top, [], "CMU", OFFW, F, C); facade(Ww, base, top, [(7.0, 7.95, F, F + 2.1, "steel", 1)], "CMU", OFFW, F, C); facade(Nw, base, top, [(1.1, 3.5, F + .45, h, "win", 2)], "CMU", OFFW, F, C)
    for w, m in ((Ew, (1, 1)), (Nw, (1, 1)), (Ww, (1, 1)), (Sw, (1, 1))): parapet(w, PAR, .36, "PANEL", OFFW, m, "*sred")
    part("Building"); yr = PAR - .24; T("ROOF", [(p[0], yr, p[1]) for p in (k, q[6], q[7], q[0])], WHITE, UP); hvac(-106.0, -932.4, yr, 1.5, 1.1, .46); hvac(-102.6, -938.6, yr, 1.2, 1.0, .44); roof_vents(((-103.2, -928.3), (-106.6, -937.0), (-104.9, -941.4)), yr)
    for a, c in ((0, 12.5), (14.6, Ew.L)): Ew.b("PAINT", a, c, base + .5, F + .34, 0, .035, S_GREY)
    for u in (.3, 9.7, 17.7): part("Building"); tube("METAL", [Ew.p(u, top, .07), Ew.p(u, base + 1.1, .07)], .04, 6, OFFW)
    ab = min(dem(*p) for p in q[1:5]) - .9; at = dem(-107.2, -945.5) + 2.53 + .05
    for w, ops in ((Aw, [(1.5, 2.45, ly(-109.3, -945.5) + .04, at - .28, "steel", 1)]), (An, [(1.0, 3.1, ly(-107, -947.6) + .04, at - .28, "steel", 1)]), (As, [])):
        facade(w, ab, at - .12, ops, "CMU", OFFW, F, C, False); part("Building"); w.sweep("METAL", (.0, at - .12), (.05, at - .12), S_RED); w.sweep("METAL", (.05, at - .12), (.05, at), S_RED); w.sweep("METAL", (.05, at), (-.3, at - .02), OFFW)
    facade(Ae, ab, at - .12, [], "CMU", OFFW, F, C, False); part("Building"); Ae.sweep("METAL", (.05, at - .12), (.05, at), S_RED, (0, 1)); T("ROOF", [(p[0], at - .03, p[1]) for p in (q[2], q[3], q[4], (q[1][0], q[4][1]))], WHITE, UP)
    v0, v1 = F + 2.30, min(F + 2.94, top - .02); sign_band(Ew, .5, Ew.L - .4, v0, v1, .16, "*sred", "*yellow", .14); m = v0 + (v1 - v0) * .14; letters("STORE", Ew, 13.5, m + .02, v1 - m - .04, .166); letters("FOODS", Ew, 5.0, m + .02, v1 - m - .04, .166)
    window_signs(Ew, [("OPEN", 11.5, 1.45, .28), ("POST0", 1.6, .85, .66), ("POST1", 4.5, .85, .66), ("POST3", 7.5, .9, .66), ("POST2", 16.5, .9, .66)], F); window_signs(Nw, [("POST1", 2.9, .9, .6)], F)
    # --- apron in front of the store follows the slope; the door sits at the high end
    part("Forecourt"); drape("PADS", q[7][0], q[7][0] + 1.5, q[0][1], q[7][1], LOT + .03, OFFW); part("Props"); p = lambda u, d=.0: Ew.p(u, 0, d); yy = lambda u: ly(p(u)[0] + .5, p(u)[2]) + .03
    ice_box(Ew, 2.3, yy(1.6)); propane_cage(Ew, 7.3, yy(7.0)); a = p(12.1, .5); trash_can(a[0], a[2], yy(12.1), S_RED); part("Props")
    for u in (1.0, 3.4, 5.6, 8.6, 10.6, 12.5, 14.7, 16.9): a = p(u, 1.34); bollard(a[0], a[2], ly(a[0], a[2]) + .03)
    X0, X1, Z0, Z1 = q[6][0] + T_W + .02, q[7][0] - T_W, q[0][1] + T_W, q[7][1] - T_W; room(X0, X1, Z0, Z1, F, C, [(x, z) for x in (-106.0, -102.6) for z in (-928.4, -932.0, -935.6, -939.2, -942.4)])
    iw = Wall((X0, Z1), (X0, Z0)); coolers(iw, .8, 11, F, .74); counter(Wall((X0, Z0), (X1, Z0)), 2.3, 6.3, F); coffee_bar(Wall((X1, Z1), (X0, Z1)), .5, 3.0, F)
    for x, z in ((-104.7, -930.2), (-102.6, -930.2), (-104.7, -935.3), (-102.6, -935.3)): gondola(x, z, 3.6, "z", F)
    # --- price totem on the corner bed: two masts, LED price cabinet, sculpted pecten
    part("Forecourt"); planter([(-67.7, -954.9), (-65.15, -954.9), (-65.15, -946.0), (-66.1, -945.8), (-67.1, -946.5), (-67.7, -948.0)], [(-66.9, -949.6, .48, .52, GREEN), (-65.9, -948.7, .42, .42, GREEN2), (-66.6, -947.5, .40, .40, GREEN), (-66.0, -950.6, .36, .34, GREEN2), (-67.1, -953.8, .36, .36, GREEN), (-65.8, -953.9, .38, .40, GREEN2)])
    grass = srgb(132, 178, 92); planter([(-89.4, -954.95), (-68.6, -954.95), (-68.6, -953.0), (-89.4, -953.0)], [(-88.2 + 2.35 * k, -954.0 + .25 * (k % 2), .5, .52 + .08 * (k % 3), (GREEN, GREEN2)[k % 2]) for k in range(9)], .10, grass); planter([(-95.6, -954.9), (-92.6, -954.9), (-92.3, -953.9), (-93.0, -953.0), (-94.9, -953.0), (-95.8, -953.9)], [(-94.9, -953.8, .4, .42, GREEN), (-93.2, -954.1, .4, .4, GREEN2)])
    part("Signs"); sx, sz = -66.42, -951.9; y = ly(sx, sz); X = (1.0, 0, 0); box("CONC", (sx, y + .22, sz), (1.9, .60, .62), OFFW)
    for s in (-1, 1): beam("METAL", (sx + s * .62, y + .5, sz), (sx + s * .62, y + 5.1, sz), .13, .13, srgb(206, 208, 210))
    plate("PRICE", rrect(1.72, 3.88, .08, 2), (sx, y + 2.86, sz), X, UP, .34, ("PAINT", S_YEL)); pecten((sx, y + 5.98, sz), X, UP, 1.02, .26); mark("PROP", (sx, y + 2.5, sz), AXES, (1.75, 5.0, .6))
    part("Forecourt"); lids([(-96.4, -940.9, .28), (-95.2, -940.9, .28), (-96.4, -939.2, .28), (-95.2, -939.2, .28)])
    for k in range(6): stripe(-82.6 + 2.75 * k * .98, -930.6, -83.9 + 2.75 * k * .98, -926.0)
    for k in range(5): wheel_stop(-82.3 + 2.7 * k, -925.7)
    decal("ADA", -99.0 + .9, -927.4, 1.1, 1.1, (-1, 0)); [stripe(-99.0, z, -94.2, z) for z in (-925.6, -928.9, -930.4)]; [stripe(-98.8 + k * .8, -929.0, -98.2 + k * .8, -930.3) for k in range(6)]
    part("Props"); light_pole(-94.1, -953.9, 0.0); light_pole(-108.4, -950.4, math.pi / 2); air_station(-69.3, -925.3, math.pi)
    for a in ((-92.9, -931.9), (-76.0, -931.9)): bollard(*a)
    mark("FLOOR", (-104.4, yr - .1, -935.0), AXES, (7.5, .2, 18.0)); mark("FLOOR", (-107.2, at - .15, -945.5), AXES, (4.1, .2, 4.2)); return {"canopy_top": TOP, "footprint": r + q}


def g76():
    f, b = FOOT["1S1E12AA-17600-B1"], FOOT["1S1E12AA-17600-B2"]; r, q = f["ring"], b["ring"]; g = dem(-44.6, 683.4); TOP = g + f["max"]; SOF = TOP - .95
    lot(((-50.5, -45.7, 677.2, 689.7), (-43.5, -38.7, 677.2, 689.7), (-49.3, -37.6, 669.2, 674.3), (-57.9, -49.3, 695.8, 698.8)))
    cw = canopy([r[2], r[3], r[0], r[1]], SOF, TOP, [(a, c) for a in (.08, .5, .92) for c in (.14, .38, .62, .86)], ((1, .5), (2, .5)))
    for k, t in ((1, .84), (2, .16), (3, .16), (0, .84)): part("Signs"); disc("DISC", cw[k], cw[k].L * t, SOF + .50, .50, 0, .10, OFFW, 24)
    part("Pumps"); n = island(-48.1, 683.4, 10.6, "z", (-2.35, 2.35), (-4.15, 4.15), 1, SOF); island(-41.1, 683.4, 10.6, "z", (-2.35, 2.35), (-4.15, 4.15), n, SOF)
    # --- food mart on the surveyed outline
    Nw, Ww, Sw, Ew = ring_walls(q); F = max(dem(*p) for p in q) + LOT + .05; PAR = dem(-55.95, 677.2) + b["max"]; base = min(dem(*p) for p in q) - .95; C = F + 2.52; top = PAR - .30; h = F + 2.12
    E_ops = [(.35, 2.75, F + .42, h, "win", 2), (3.1, 4.95, F, h, "door", 2), (5.3, 7.95, F + .42, h, "win", 2)]; N_ops = [(.6, 3.0, F + .42, h, "win", 2)]
    facade(Ew, base, top, E_ops, "STUCCO", OFFW, F, C); facade(Nw, base, top, N_ops, "STUCCO", OFFW, F, C); facade(Sw, base, top, [(.7, 1.65, F, F + 2.05, "steel", 1)], "CMU", OFFW, F, C); facade(Ww, base, top, [], "CMU", OFFW, F, C)
    for w in (Nw, Ww, Sw, Ew): parapet(w, PAR, .30, "PANEL", O_76, (1, 1))
    part("Building"); yr = PAR - .24; T("ROOF", [(p[0], yr, p[1]) for p in (q[1], q[2], q[3], q[0])], WHITE, UP); hvac(-56.6, 678.8, yr, 1.4, 1.0, .40); roof_vents(((-57.4, 674.6), (-54.7, 680.2), (-54.6, 674.4)), yr)
    for w, gaps in ((Ew, ((0, 3.05), (5.0, Ew.L))), (Nw, ((0, Nw.L),))): [w.b("CONC", a, c, base + .5, F + .32, 0, .05, BRICKR) for a, c in gaps]
    for w, u in ((Sw, .25), (Ww, 7.9)): part("Building"); tube("METAL", [w.p(u, top, .07), w.p(u, base + 1.1, .07)], .04, 6, OFFW)
    for k, hh in ((3.0, .9), (3.7, .5)): Sw.b("METAL", k, k + .45, F + .7, F + .7 + hh, 0, .18, STEELG, bottom=True)
    v0, v1 = F + 2.17, top - .02; sign_band(Ew, .15, Ew.L - .15, v0, v1, .14, "*orange", "*sred", .12); m = v0 + (v1 - v0) * .12; letters("STORE", Ew, Ew.L / 2, m + .01, v1 - m - .02, .146); sign_band(Nw, .15, Nw.L - .15, v0, v1, .14, "*orange", "*sred", .12); letters("STORE", Nw, Nw.L / 2, m + .01, v1 - m - .02, .146)
    window_signs(Ew, [("OPEN", 5.95, 1.45, .26), ("POST0", .85, .85, .60), ("POST2", 2.2, .9, .56), ("POST3", 7.3, .85, .62)], F); window_signs(Nw, [("POST1", 1.1, .9, .6), ("FOODS", 2.1, 1.75, .18)], F)
    part("Forecourt"); drape("PADS", q[3][0], q[3][0] + 1.2, q[0][1], q[3][1], LOT + .03, OFFW); part("Props"); p = lambda u, d: Ew.p(u, 0, d)
    a = p(5.15, .42); trash_can(a[0], a[2], ly(a[0], a[2]) + .03, O_76)
    for u in (.4, 1.6, 2.8, 5.6, 6.7, 7.8): a = p(u, 1.06); bollard(a[0], a[2], ly(a[0], a[2]) + .03)
    ice_box(Sw, 4.1, ly(-54.5, 682.0)); propane_cage(Nw, 4.2, ly(-57.6, 672.6))
    X0, X1, Z0, Z1 = q[1][0] + T_W, q[0][0] - T_W - .03, q[0][1] + T_W + .09, q[3][1] - T_W - .04; room(X0, X1, Z0, Z1, F, C, [(x, z) for x in (-57.0, -54.8) for z in (674.9, 677.3, 679.7)])
    iw = Wall((X0, Z1), (X0, Z0)); coolers(iw, 1.9, 7, F, .74); counter(Wall((X1, Z1), (X0, Z1)), 1.0, 4.0, F); gondola(-55.6, 676.4, 3.2, "z", F); coffee_bar(Wall((X0, Z0), (X1, Z0)), 1.0, 1.5, F)
    # --- the corner: planted bed, mast, price cabinet and the orange ball
    part("Forecourt"); planter([(-46.9, 664.05), (-37.2, 664.05), (-37.2, 669.0), (-42.6, 668.9), (-45.3, 667.6)], [(-45.3, 665.2, .55, .55, GREEN), (-43.9, 667.3, .5, .46, GREEN2), (-42.6, 665.1, .55, .62, GREEN), (-41.9, 667.9, .46, .42, GREEN2), (-38.3, 665.1, .55, .55, GREEN), (-38.2, 667.4, .5, .48, GREEN2), (-39.8, 668.2, .42, .40, GREEN), (-40.9, 664.9, .36, .30, srgb(196, 72, 60)), (-44.6, 666.3, .36, .30, srgb(196, 72, 60))], .15, srgb(224, 190, 168))
    part("Signs"); sx, sz = -40.3, 666.5; y = ly(sx, sz); R = (.7071, 0.0, -.7071); H = 7.55; rb = 1.28; cyl("CONC", (sx, y - .1, sz), (sx, y + .42, sz), .46, .42, 14); tube("PAINT", [(sx, y + .42, sz), (sx, y + 4.9, sz), (sx, y + 5.0, sz), (sx, y + H - rb + .06, sz)], [.17, .17, .13, .12], 12, O_NAVY)
    cyl("METAL", (sx, y + .42, sz), (sx, y + .47, sz), .32, .32, 12, GALV); cyl("PAINT", (sx, y + H - rb - .10, sz), (sx, y + H - rb + .07, sz), .15, .40, 14, OFFW, False); ball((sx, y + H, sz), R, rb, 24, 7)
    plate("PRICE", rrect(1.52, 3.43, .10, 2), (sx, y + 3.02, sz), R, UP, .48, ("PAINT", OFFW))
    mark("POLE", (sx, y, sz), AXES, (.9, 8.8, .9))
    part("Forecourt"); lids([(x, z, .30) for x in (-47.0, -43.4, -39.7) for z in (670.7, 673.3)] + [(-56.0, 697.3, .30), (-52.6, 697.3, .26), (-51.2, 697.3, .22)])
    stripe(-51.5, 691.1, -37.6, 691.1); stripe(-51.5, 692.6, -37.6, 692.6); [stripe(-51.2 + k * 1.05, 691.2, -50.4 + k * 1.05, 692.5) for k in range(13)]
    for x in (-50.9, -48.2, -45.5, -42.8, -40.1): stripe(x, 704.0, x, 709.0)
    for x in (-49.55, -46.85, -44.15, -41.45): wheel_stop(x, 708.9)
    decal("ADA", -49.55, 706.3, 1.1, 1.1, (0, 1)); part("Props"); air_station(-58.6, 701.5, math.pi / 2); light_pole(-38.1, 701.5, -math.pi / 2); light_pole(-58.9, 692.5, math.pi / 2)
    for a in ((-52.3, 690.9), (-37.4, 675.6)): bollard(*a)
    mark("FLOOR", (-55.95, yr - .1, 677.2), AXES, (5.2, .2, 8.2)); return {"canopy_top": TOP, "footprint": r + q}


BUILD = {"arco": arco, "shell": shell, "g76": g76}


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


def spark(s, x, y, r, col, em=.9):
    """The ARCO spark: four red petals set on a diamond, split by a flared cross."""
    yy, xx = np.mgrid[0:s.ht, 0:s.w] + .5; a, b = np.abs(xx - x) / r, np.abs(yy - y) / r; lo = np.minimum(a, b); hi = np.maximum(a, b)
    d = np.minimum(1 - a - b, np.minimum(a - .085 - .0 * b, b - .085)); core = a * b - .012 - .028 * np.clip(.55 - hi, 0, 1); s.paint(np.clip(np.minimum(d, core * 3.0) * r + .5, 0, 1), col, em)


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


def brand_arco(s):
    wht, blu, nav, red = (246, 247, 250), (22, 72, 168), (18, 44, 116), (236, 62, 44)
    s.use("PYLON"); W, H = s.w, s.ht; s.rect(0, 0, W, H, (238, 239, 238), .5); m = fill((H, W), [np.array([(W / 2 + a, H / 2 + b) for a, b in rrect(W - 26, H - 26, 30, 6)])]); s.paint(m, (36, 84, 170), .85); words(s, "futura", "ARCO", 78, 74, 540, 138, wht, 1.0, False, track=.06); spark(s, 820, H / 2, 96, red, 1.0)
    s.use("PRICE"); W = s.w; s.rect(0, 0, W, s.ht, (24, 40, 132), .55); lil = (206, 206, 246)
    words(s, "futura", "CASH/PIN DEBIT", 24, 22, 312, 34, wht, .95); words(s, "futura", "INSIDE STORE", 150, 58, 186, 22, wht, .95); words(s, "round", "unleaded", 54, 88, 166, 28, wht, .8); x = led(s, "3.99", 62, 138, 78, lil, 1.0, (34, 50, 142)); nine_tenths(s, x + 2, 138, 78, lil)
    for y in (240, 410): s.rect(36, y, W - 72, 3, (150, 160, 220), .6)
    words(s, "futura", "/CREDIT", 166, 428, 166, 34, wht, .95); words(s, "round", "unleaded", 62, 482, 166, 28, wht, .8); x = led(s, "4.45", 68, 532, 80, lil, 1.0, (34, 50, 142)); nine_tenths(s, x + 2, 532, 80, lil); s.rect(36, 632, W - 72, 3, (150, 160, 220), .6)
    words(s, "futura", "food mart", 22, 650, 316, 52, wht, 1.0); s.rect(18, 712, W - 36, 82, (250, 224, 34), .95); words(s, "futura", "24 HOURS", 32, 728, W - 64, 50, (206, 64, 30), .8)
    s.use("EMBLEM"); s.rect(0, 0, 256, 256, wht, .4); s.paint(s.disc(128, 128, 116), blu, .8); spark(s, 128, 128, 88, red, 1.0)
    s.use("HEADER"); W, H = s.w, s.ht; yy, xx = np.mgrid[0:H, 0:W]; s.rect(0, 0, W, H, (240, 241, 240), .45); ed = .30 * W - .20 * W * (yy / H) ** 1.6; s.paint((xx < ed + 14) * 1.0, (90, 150, 220), .6); s.paint((xx < ed) * 1.0, (30, 74, 168), .6); words(s, "futura", "ARCO", 184, 78, 166, 46, (40, 54, 120), .2, track=.04); spark(s, 404, 101, 33, red, .8); words(s, "sans", "TOP TIER DETERGENT GASOLINE", 286, 178, 180, 10, (90, 96, 120))
    # letters stand on the same lit blues as the bands behind them: FOOD MART on navy, 24 HOURS on the lighter lower strip
    s.use("FOODMART"); s.rect(0, 0, s.w, s.ht, nav, .55); words(s, "futura", "FOOD MART", 14, 14, 600, 92, wht, 1.0); s.rect(640, 0, 384, s.ht, (28, 86, 196), .60); words(s, "futura", "24 HOURS", 660, 12, 340, 96, wht, .95)
    s.use("TOBACCO"); s.rect(0, 0, s.w, s.ht, nav, .55); m = s.text("round", "DISCOUNT TOBACCO", 30, 34, 964, 104, .01, warp=lambda x, y: (x * .985 + y * .015, y)); s.paint(dilate(m, 6), wht, 1.0); s.paint(m, (224, 30, 44), .95)
    s.use("LPRICE"); s.rect(0, 0, s.w, s.ht, (246, 246, 244)); words(s, "sans", "PROPANE", 14, 14, 172, 38, (206, 34, 40)); s.rect(8, 64, 184, 3, (40, 40, 44)); words(s, "narrow", "3.29", 14, 84, 172, 124, (206, 34, 40), 0, False); words(s, "sans", "PER GALLON", 30, 224, 140, 20, (30, 30, 36))
    s.use("FLAG"); W, H = s.w, s.ht
    for k in range(13): s.rect(0, k * H / 13, W, H / 13 + 1, (186, 32, 46) if k % 2 == 0 else (244, 244, 242))
    s.rect(0, 0, W * .4, H * 7 / 13, (34, 42, 104))
    for j in range(9):
        for i in range(6 - j % 2): s.paint(s.disc(W * .4 * (i + .5 + .5 * (j % 2)) / 6, H * 7 / 13 * (j + .8) / 9.6, 4.2), (246, 246, 246))
    y = np.arange(W) / W; s.A[:] *= (.86 + .2 * np.sin(y * 15))[None, :, None]; s.R[:] = .9
    s.use("FASCIA"); s.rect(0, 0, s.w, s.ht, blu, .5)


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
    s.use("VPOWER"); s.rect(0, 0, s.w, s.ht, red, .6); words(s, "heavy", "V-Power", 40, 40, 432, 100, wht, .9)
    s.use("FASCIA"); s.rect(0, 0, s.w, s.ht, yel, .5)


def brand_76(s):
    wht, org, red, nav = (252, 250, 246), (246, 100, 22), (206, 38, 34), (20, 44, 104)
    s.use("BALL"); yy, xx = np.mgrid[0:512, 0:512]; s.A[:] = np.array(org) / 255; s.M[:] = s.A * .80; ball76(s, 256, 256, 218, .95); s.R[:] = .30
    s.use("DISC"); s.rect(0, 0, 320, 320, wht, .6); s.paint(s.disc(160, 160, 148), org, .85); ball76(s, 160, 160, 138, .95)
    s.use("PRICE"); W, H = s.w, s.ht; s.rect(0, 0, W, H, wht, .55); s.rect(14, 14, W - 28, 214, org, .85); ball76(s, W / 2, 121, 112, .95)
    words(s, "sans", "UNLEADED", 40, 246, 280, 40, nav, .2); s.rect(18, 300, W - 36, 176, (16, 16, 20)); x = led(s, "4.99", 38, 342, 92, (255, 120, 24), 1.0, (46, 26, 14)); nine_tenths(s, x - 4, 342, 92, (255, 120, 24)); s.rect(18, 488, W - 36, 54, red, .7); words(s, "sans", "CASH PRICE", 62, 500, 236, 30, wht, .95)
    s.rect(18, 558, W - 36, 74, nav, .6); words(s, "sans", "TOP TIER GAS", 44, 580, 272, 30, wht, .9); s.rect(18, 648, W - 36, 148, org, .8); words(s, "heavy", "FOOD MART", 36, 672, 288, 50, wht, 1.0); words(s, "sans", "DIVISION STREET", 52, 744, 256, 26, nav, .2)
    s.use("STORE"); s.rect(0, 0, s.w, s.ht, (246, 104, 26), .72); m = s.text("heavy", "FOOD MART", 30, 9, 964, 142, .02, fit=True); s.paint(dilate(m, 4), nav, .2); s.paint(m, wht, 1.0)
    s.use("FOODS"); s.rect(0, 0, s.w, s.ht, nav, .5); words(s, "sans", "COLD DRINKS  -  SNACKS  -  ATM", 40, 46, 944, 68, wht, .9)
    s.use("HEADER"); W, H = s.w, s.ht; s.rect(0, 0, W, H, (246, 104, 26), .7); s.rect(0, H - 24, W, 24, red, .7); s.paint(s.disc(84, 68, 58), wht, .7); s.paint(s.disc(84, 68, 53), org, .8); ball76(s, 84, 68, 50, .9); words(s, "sans", "TOP TIER GASOLINE", 168, 30, 316, 30, wht, .9); words(s, "sans", "PAY HERE OR INSIDE", 168, 82, 300, 22, nav, .1)
    s.use("FASCIA"); s.rect(0, 0, s.w, s.ht, org, .5)


PRICES = {"arco": (("87", "4.45"), ("89", "4.65"), ("92", "4.85"), "45.39", "10.200"), "shell": (("87", "4.45"), ("89", "4.70"), ("92", "4.95"), "52.07", "11.701"), "g76": (("87", "4.99"), ("89", "5.19"), ("92", "5.39"), "38.92", "7.799")}
TINTS = {"arco": ((22, 72, 168), (240, 242, 244), (214, 44, 44)), "shell": ((246, 246, 244), (252, 208, 22), (214, 30, 34)), "g76": ((246, 246, 244), (70, 120, 200), (246, 104, 26))}


def pump_face(s, key):
    """Dispenser face: sale display, card terminal, grade buttons with prices, instructions. Sub-rectangles are reused on the raised parts."""
    W, H = s.w, s.ht; g, tc = PRICES[key], TINTS[key]; ink = (34, 36, 44); s.rect(0, 0, W, H, (222, 225, 228)); s.rect(0, 0, W, 6, (150, 154, 160)); s.rect(56, 20, 330, 170, (34, 36, 42)); lc = (150, 226, 190) if key != "arco" else (190, 226, 246)
    for k, (lab, val) in enumerate((("THIS SALE $", g[3]), ("GALLONS", g[4]))): y = 30 + k * 78; s.rect(66, y, 310, 70, (22, 34, 34), .10); words(s, "sans", lab, 74, y + 8, 96, 13, (220, 224, 226), .3); led(s, val, 176, y + 20, 42, lc, 1.0, (26, 44, 42))
    s.rect(40, 218, 130, 138, (52, 54, 60)); s.rect(48, 226, 114, 62, (96, 170, 214), .9); words(s, "sans", "INSERT CARD", 54, 236, 102, 14, (12, 30, 60), .1); words(s, "sans", "OR PAY INSIDE", 54, 258, 102, 13, (12, 30, 60), .1)
    for i in range(3):
        for j in range(3): s.rect(52 + j * 22, 296 + i * 18, 18, 14, (196, 198, 202))
    s.rect(122, 300, 38, 8, (10, 10, 12)); s.rect(122, 318, 38, 24, (70, 200, 110), .5)
    s.rect(182, 218, 204, 138, (244, 245, 246)); words(s, "sans", "SELECT GRADE", 196, 228, 176, 16, ink); words(s, "sans", "LIFT NOZZLE, PUSH BUTTON", 196, 254, 176, 11, ink); [s.rect(196, 278 + k * 16, 176 - 22 * (k % 3), 6, (130, 134, 142)) for k in range(4)]
    for k, (oc, pr) in enumerate(g[:3]):
        x = 190 + 62.4 * k; c = tc[k]; d = ink if sum(c) > 480 else (250, 250, 250); s.rect(x, 366, 54, 56, (20, 20, 24)); led(s, pr, x + 5, 384, 17, (255, 96, 48), 1.0); s.rect(x, 427, 52, 54, c, .35); words(s, "sans", oc, x + 7, 433, 38, 27, d, .2 if sum(d) > 400 else 0); words(s, "sans", "PUSH", x + 10, 466, 32, 9, d)
    s.rect(40, 372, 130, 104, (250, 222, 60)); words(s, "sans", "WARNING", 50, 380, 110, 16, (20, 20, 22)); [s.rect(50, 404 + i * 13, 110 - 16 * (i % 2), 5, (40, 40, 44)) for i in range(5)]
    s.rect(14, 496, W - 28, 4, (150, 154, 160)); s.rect(20, 512, 170, 110, (250, 250, 250)); words(s, "sans", "NO SMOKING", 30, 520, 150, 18, (200, 30, 34)); words(s, "sans", "STOP ENGINE", 30, 548, 150, 16, ink); [s.rect(30, 578 + i * 12, 148 - 30 * (i % 2), 5, (110, 112, 120)) for i in range(3)]; s.rect(206, 512, 176, 110, tc[2] if key != "arco" else tc[0]); words(s, "sans", "UNLEADED", 218, 524, 152, 24, (250, 250, 250), .2); words(s, "sans", "CONTAINS 10% ETHANOL", 218, 562, 152, 12, (250, 250, 250)); [s.rect(218 + i * 12, 584, (i * 5) % 7 + 3, 26, (250, 250, 250)) for i in range(12)]; s.R[:] = .35
    k = (slice(20, 190), slice(56, 386)); s.R[k] = .12; gr = np.zeros((H, W)); gr[14:196, 50:392] = 1; gr[20:190, 56:386] = 0; s.H[:] += .25 * blur(gr, 1.5) - .15 * ((np.mgrid[0:H, 0:W][0] % 170) < 2)
    s.use("SKIRT"); W, H = s.w, s.ht; yy, xx = np.mgrid[0:H, 0:W]; c = {"arco": (26, 62, 160), "shell": (252, 208, 22), "g76": (246, 104, 26)}[key]; s.rect(0, 0, W, H, (238, 239, 240)); s.paint((xx < 240 * (yy / H) ** .6 + 40) * 1.0 if key == "arco" else (yy > 26) * 1.0, c, .1)
    if key == "arco": spark(s, 60, 92, 24, (236, 62, 44), .2)
    elif key == "shell": draw_pecten(s, 62, 76, 40, .2); s.rect(0, 26, W, 7, (214, 30, 34)); words(s, "heavy", "Shell", 128, 50, 150, 54, (214, 30, 34))
    else: s.paint(s.disc(60, 78, 40), (252, 250, 246)); ball76(s, 60, 78, 40, .1)
    s.R[:] = .4


def tex_signage(key):
    s = Sheet(); G = np.random.default_rng(76); {"arco": brand_arco, "shell": brand_shell, "g76": brand_76}[key](s); pump_face(s.use("PUMP"), key)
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
    s.use("CLEAR"); s.rect(0, 0, s.w, s.ht, (246, 246, 244), .25); s.rect(4, 4, s.w - 8, s.ht - 8, (22, 60, 150) if key == "arco" else (246, 206, 50), .35); t = {"arco": "CLEARANCE 12'-6\"", "shell": "CLEARANCE 14'-0\"", "g76": "CLEARANCE 13'-6\""}[key]; words(s, "sans", t, 22, 28, 340, 40, (250, 250, 250) if key == "arco" else (24, 24, 28), .4)
    s.use("NUM")
    for k in range(6): s.rect(k * 64, 0, 64, 64, (28, 30, 36)); s.rect(k * 64 + 3, 3, 58, 58, {"arco": (22, 72, 168), "shell": (214, 30, 34), "g76": (246, 104, 26)}[key], .3); words(s, "sans", str(k + 1), k * 64 + 14, 12, 36, 40, (252, 252, 252), .5)
    s.use("NOSMOKE"); s.rect(0, 0, 256, 192, (248, 248, 246)); s.paint(np.clip(s.disc(70, 70, 54) - s.disc(70, 70, 43), 0, 1), (206, 30, 34)); s.rect(40, 64, 60, 12, (30, 30, 34)); s.line(34, 34, 106, 106, 11, (206, 30, 34)); words(s, "sans", "NO", 146, 26, 84, 34, (206, 30, 34)); words(s, "sans", "SMOKING", 138, 72, 102, 24, (206, 30, 34)); words(s, "sans", "TURN OFF ENGINE", 22, 146, 212, 24, (30, 30, 34))
    s.use("ADA"); s.rect(0, 0, 192, 192, (26, 84, 180)); wht = (240, 242, 244); s.paint(s.disc(87, 39, 13), wht); s.paint(np.clip(s.disc(92, 120, 45) - s.disc(92, 120, 35), 0, 1) * (np.mgrid[0:192, 0:192][1] < 126), wht); [s.line(*[q * .75 for q in p], wht) for p in ((118, 74, 122, 138, 15), (121, 104, 160, 104, 11), (122, 138, 166, 138, 15), (166, 138, 186, 192, 15), (186, 192, 208, 186, 12))]; s.R[:] = .85
    s.use("HOURS"); s.rect(0, 0, 192, 192, (246, 246, 244), .1); words(s, "sans", "OPEN", 24, 16, 144, 40, (200, 30, 34), .1); words(s, "sans", "24 HOURS" if key == "arco" else "WELCOME", 20, 76, 152, 28, (24, 30, 70)); [s.rect(26, 122 + 16 * k, 140 - 30 * (k % 2), 6, (90, 92, 100)) for k in range(4)]
    s.use("ATM"); s.rect(0, 0, s.w, s.ht, (30, 60, 130), .5); words(s, "black", "ATM", 16, 20, 128, 60, (255, 255, 255), .9); s.rect(30, 104, 100, 62, (120, 190, 230), .8); s.rect(30, 180, 100, 24, (180, 184, 190))
    s.use("GRILLE"); k = np.arange(192) % 12; s.A[:] = (np.where(k < 7, .58 + .03 * k, .10)[:, None] * np.ones((1, 192)))[..., None]; s.H[:] = np.where(k < 7, k / 7, 0)[:, None]; yy, xx = np.mgrid[0:192, 0:192]; b = np.minimum(np.minimum(xx, yy), 191 - np.maximum(xx, yy)) < 8; s.A[b] = .62; s.H[b] = .9
    s.use("AIR"); s.rect(0, 0, s.w, s.ht, (204, 40, 40), .1); words(s, "black", "AIR", 30, 16, 228, 74, (255, 255, 255), .3); words(s, "sans", "& WATER", 54, 100, 180, 28, (255, 226, 90), .2); s.rect(60, 144, 168, 60, (214, 216, 220)); s.rect(76, 156, 60, 20, (40, 60, 50), .2); s.paint(s.disc(190, 174, 17), (40, 42, 48))
    for n, i in SWATCH.items():
        c, e = {"white": ((255, 253, 248), .85), "led": ((244, 249, 255), 1.0), "warm": ((255, 222, 164), .95), "red": ((230, 36, 38), .7), "ablue": ((28, 86, 196), .60), "anavy": ((18, 44, 116), .55), "orange": ((246, 104, 26), .72), "yellow": ((252, 208, 22), .62), "green": ((60, 190, 100), .8), "ice": ((170, 220, 250), .9), "amber": ((255, 176, 80), .8), "black": ((10, 10, 12), 0),
                "sred": ((214, 32, 36), .55), "navy": ((20, 44, 104), .2), "blueglow": ((60, 130, 255), .9), "offwhite": ((238, 239, 240), .10)}[n]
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
    if k == "DECK":                                    # ribbed galvanised deck with rust bleeding along the fasteners
        rib = .5 + .5 * np.sin(y / h * 2 * np.pi * 10); ru = np.clip((n(1.4, .15, 3, 4) - .58) * 5, 0, 1) * (.5 + .5 * n(.8, 2, 20, 9)); a = (.62 + .18 * rib + .10 * (mid - .5))[..., None] * np.array([.97, .99, 1.0]); return a * (1 - ru[..., None]) + np.array([.46, .25, .14]) * ru[..., None], rib, .48 + .3 * ru, .45 * (1 - ru)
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


def check_site(info):
    """Everything that can be proved without Blender. Returns the numbers for the report."""
    s = SITES[SITE]; tris, per, mats = 0, {}, {}
    for (o, m), b in BUCKETS.items():
        assert len(b.v) == len(b.uv) == len(b.c) and len(b.f) == len(b.s), (o, m); assert all(math.isfinite(k) for v in b.v for k in v) and all(math.isfinite(k) for v in b.uv for k in v), (o, m, "not finite")
        assert all(-1e-6 <= v[1] <= 1 + 1e-6 for v in b.uv), (o, m, "v leaves the sheet"); t = 0
        for f in b.f: assert len(set(f)) == len(f) and norm(normal([b.v[i] for i in f])) > 1e-7, (o, m, "degenerate face"); t += len(f) - 2
        tris += t; per[o] = per.get(o, 0) + t; mats[m] = mats.get(m, 0) + t
    lo, hi = bounds(); cl, ch = bounds(("Canopy",)); bl, bh = bounds(("Canopy", "Building")); P = info["footprint"]; fx, fz = [p[0] for p in P], [p[1] for p in P]; kinds = {}
    for n, *_ in MARK: k = n.split("_")[0]; kinds[k] = kinds.get(k, 0) + 1
    for got, want in zip((min(fx), max(fx), min(fz), max(fz)), s["brief"]): assert abs(got - want) < .12, ("footprint differs from the brief", got, want)
    for got, want, what in ((bl[0], min(fx), "west"), (bh[0], max(fx), "east"), (bl[2], min(fz), "north"), (bh[2], max(fz), "south")): assert abs(got - want) < .20, (what, got, want)
    assert abs(ch[1] - info["canopy_top"]) < .005, ("canopy top", ch[1], info["canopy_top"]); x0, x1, z0, z1 = s["lot"]
    assert lo[0] >= x0 - .6 and lo[2] >= z0 - .6 and hi[0] <= x1 + 1.3 and hi[2] <= z1 + .6, ("something left the lot", lo, hi)
    assert kinds.get("BOX", 0) >= 5 and kinds.get("FLOOR", 0) >= 5 and kinds.get("SILL", 0) >= 1 and kinds.get("BOLLARD", 0) >= 8 and kinds.get("POLE", 0) >= 4; assert len({m[0] for m in MARK}) == len(MARK)
    for n, p, R, k in MARK: assert abs(dot(cross(R[0], R[1]), R[2]) - 1) < 1e-3 and min(k) > 0, (n, "marker basis")
    fm = lambda v: "(" + ", ".join(f"{k:.2f}" for k in v) + ")"
    print(f"[{SITE}] {s['glb']}\n  triangles {tris}   {per}\n  by material {mats}   dropped faces {DROPPED}\n  bounds {fm(lo)} .. {fm(hi)}\n  canopy + store {fm(bl)} .. {fm(bh)}   survey X {min(fx):.2f}..{max(fx):.2f} Z {min(fz):.2f}..{max(fz):.2f}\n  {s['markers']}: {len(MARK)}  {kinds}")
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


# ------------------------------------------------------------------------------------------------ inspection sheet
# One wide tile per station plus a dusk close-up: (site, camera, target, lens, daylight)
VIEWS = [("arco", (-44.0, 52.6, -638.5), (-65.6, 52.3, -622.0), 24, 1.0), ("shell", (-54.5, 57.2, -961.5), (-84.0, 56.4, -940.5), 23, 1.0),
         ("g76", (-26.5, 49.6, 658.5), (-45.5, 49.6, 677.5), 23, 1.0), ("arco", (-54.6, 51.9, -623.6), (-67.2, 51.7, -617.0), 24, .12)]


def render_sheet(out):
    """Re-import the exported files into an empty scene and render what the game will get."""
    bpy.ops.wm.read_factory_settings(use_empty=True); out.mkdir(parents=True, exist_ok=True); sc_ = bpy.context.scene; B = lambda p: Vector((p[0], -p[2], p[1])); keys = [k for k in SITES if (OUT_DIR / SITES[k]["glb"]).exists()]
    for k in keys: bpy.ops.import_scene.gltf(filepath=str(OUT_DIR / SITES[k]["glb"]))
    m = bpy.data.materials.new("Street"); m.use_nodes = True; bs = m.node_tree.nodes["Principled BSDF"]; bs.inputs["Base Color"].default_value = (.085, .087, .092, 1); bs.inputs["Roughness"].default_value = .9
    for k in keys:
        x0, x1, z0, z1 = SITES[k]["lot"]; P = [(x, dem(x, z) - .06, z) for x, z in ((x0 - 60, z1 + 60), (x1 + 60, z1 + 60), (x1 + 60, z0 - 60), (x0 - 60, z0 - 60))]; y = min(ly(a, b) for a in (x0, x1) for b in (z0, z1)) - .22
        me = bpy.data.meshes.new("Street"); me.from_pydata([B((p[0], y, p[2])) for p in P], [], [(0, 1, 2, 3)]); me.materials.append(m); sc_.collection.objects.link(bpy.data.objects.new("Street", me))
    w = bpy.data.worlds.new("Sky"); w.use_nodes = True; bg = w.node_tree.nodes["Background"]; bg.inputs[0].default_value = (.42, .55, .78, 1); sc_.world = w; sun = bpy.data.lights.new("Sun", "SUN"); sun.color = (1, .94, .84); sun.angle = math.radians(2); so = bpy.data.objects.new("Sun", sun); so.rotation_euler = B((-.58, -.74, .34)).to_track_quat("-Z", "Y").to_euler(); sc_.collection.objects.link(so)
    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam")); sc_.collection.objects.link(cam); sc_.camera = cam; r = sc_.render; r.engine = "CYCLES"; sc_.cycles.samples = 64; sc_.cycles.use_denoising = True; sc_.cycles.transparent_max_bounces = 12; r.resolution_x, r.resolution_y, r.resolution_percentage = 1024, 768, 100; r.image_settings.file_format = "PNG"; sc_.view_settings.view_transform = "AgX"; tiles = []
    for i, (k, at, to, lens, day) in enumerate(VIEWS):
        if k not in keys: tiles.append(np.zeros((768, 1024, 3))); continue
        cam.location = B(at); cam.rotation_euler = (B(to) - B(at)).to_track_quat("-Z", "Y").to_euler(); cam.data.lens = lens; sun.energy = 3.4 if day > .5 else 0.0; bg.inputs[1].default_value = .9 * day; p = out / f"{i}_{k}{'' if day > .5 else '_dusk'}.png"; r.filepath = str(p); bpy.ops.render.render(write_still=True)
        im = bpy.data.images.load(str(p)); a = np.empty(len(im.pixels), np.float32); im.pixels.foreach_get(a); tiles.append(a.reshape(im.size[1], im.size[0], im.channels)[::-1, :, :3].copy()); bpy.data.images.remove(im)
    write_png(out / "sheet.png", np.vstack([np.hstack(tiles[:2]), np.hstack(tiles[2:])])); print(f"inspection sheet: {out / 'sheet.png'} (2048x1536)")


def main():
    keys = [arg("--only")] if "--only" in ARGS else list(SITES)
    if "--dry-run" in ARGS or "--check" in ARGS:
        for k in keys:
            begin(k); check_site(BUILD[k]())
            if "--textures" in ARGS: check_textures(k, textures(k))
        print("DRY RUN OK"); return
    if bpy is None or np is None: sys.exit("run this inside Blender, or pass --dry-run")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for k in keys:
        bpy.ops.wm.read_factory_settings(use_empty=True); begin(k); want = check_site(BUILD[k]()); tmp = Path(tempfile.mkdtemp(prefix="gas_tex_")); out = OUT_DIR / SITES[k]["glb"]
        try:
            to_objects(make_materials(tmp, textures(k))); bpy.context.view_layer.update()
            bpy.ops.export_scene.gltf(filepath=str(out), export_format="GLB", export_yup=True, export_apply=False, export_image_format="AUTO", export_tangents=True, export_vertex_color="ACTIVE", export_all_vertex_colors=False, export_animations=False, export_cameras=False, export_lights=False)
            patch_glb(out); verify_glb(out, want)
        finally: shutil.rmtree(tmp, ignore_errors=True)
    if "--render" in ARGS: render_sheet(Path(arg("--render")))


if __name__ == "__main__":
    main()
