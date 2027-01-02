#!/usr/bin/env python3
"""
V16  LAURELHURST PARK ARCHITECTURE KIT + LONE FIR PIONEER CEMETERY  (two hero GLBs)
-----------------------------------------------------------------------------------
Blender --background --python-exit-code 1 --python scripts/build_v16_hero_laurelhurst_and_lone_fir.py [-- --render /tmp/v16_hero_parks]
python3 scripts/build_v16_hero_laurelhurst_and_lone_fir.py --dry-run     geometry, budget, foundation, marker, street and prop clearance checks; plain Python, writes nothing
<python with numpy> ... --dry-run --textures                             also draws every 2048 px sheet and checks it
Options: --only laurelhurst|lonefir   --out-dir DIR

  laurelhurst   v16_hero_laurelhurst_park_hero.glb   LaurelhurstPark_Markers   comfort station 1N1E36D-100-B1, three entrances, lake terrace, pergola
  lonefir       v16_hero_lone_fir_cemetery.glb       LoneFirCemetery_Markers   two gates, Soldiers' Memorial, Macleay Mausoleum 1S1E02-101-B1, brick shed, five vaults, stones, fence

Sources (looked at, not invented)
  data/buildings.geojson, station9_location.json   footprints and lidar heights, the repo's projection
  godot_sim/data/sim_runtime.json                  the DEM every foundation is set on
  godot_sim/data/laurelhurst_park_hero.json        lake, lamps, boulders, ferns, rhododendrons, willows: all kept clear
  godot_sim/data/sim_v4_instances.json             trees, poles, signs, hydrants: all kept clear
  roads_v7_seamless.glb, pbot_sidewalks_v4.glb     the paving the game really draws; --dry-run tests every low vertex against it
  PortlandMaps Summer + Winter 2024 orthos         cross-gabled comfort station and its ring-walled patio, the lakeside terrace, the Macleay roof and enclosure, the shed
  National Register nominations 01000134 (Laurelhurst Park) and 07000824 (Lone Fir Cemetery): the written descriptions followed below

Where the brief and the evidence disagree
  * Comfort station. The nomination has Whitehouse & Fouilhoux, 1914 (the county says 1920): green stucco, cross-gabled centre bay north and south, hipped wings, vergeboards,
    louvred gable vents, a canopy of rafter tails on a beam and two thick tapered columns, a raised patio ringed by wing walls with three shallow steps. The ortho agrees. So the centre
    is gabled and only the wings are hipped. The basalt base course, cedar tails and warm porch lanterns come from the brief.
  * 1S1E02-101-B1 is the Macleay Mausoleum of 1877 (ashlar sandstone, about 20 x 18 ft, 50 ft high, steep cross gable with metal roofing, west door), not a lodge: size, west porch and the
    white cross-gabled roof on the ortho all match. It stands on that footprint as the first of the six vaults. The brick maintenance shed the nomination describes (side gable,
    one south door, no windows) is built where the ortho shows a small brown roof, 20 m to the east.
  * Soldiers' Memorial: dedicated October 1903, inscribed 1902. A pedestal 17 ft 7 in high on three steps with a 6 ft 4 in skirmisher holding a flag; no tall column is recorded.
    Its place, beside the rose garden at (-1571, -855), is read off the winter ortho through bare branches.
  * Real gate pieces today are two stone columns with brass plates on the 20th Avenue drive and basalt bases on 26th. The iron arches follow the brief. The fence on Stark and 26th does too:
    the nomination records a concrete wall and chain link there.
Not recorded anywhere, designed for the brief: the lettering on the map, rules and notice boards, the park entrance pillars, walls and carved signs, the pergola, the five smaller vaults, and every name on a headstone (invented).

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
MIN_TRIS, MAX_TRIS = 11500, 15500
BURY = 1.25                                            # foundations go this far under the lowest ground below them
SITES = {
    "laurelhurst": {"glb": "v16_hero_laurelhurst_park_hero.glb", "pre": "LaurelhurstPark", "markers": "LaurelhurstPark_Markers", "id": "1N1E36D-100-B1", "brief": (-300.1, -283.0, -1283.8, -1276.6),
                    "extent": (-664.0, -63.0, -1346.0, -968.5), "shell_cuts": [(-301.2, -1284.8, 19.2, 9.2)], "old_obbs": [(-291.6, -1279.9)]},
    "lonefir": {"glb": "v16_hero_lone_fir_cemetery.glb", "pre": "LoneFir", "markers": "LoneFirCemetery_Markers", "id": "1S1E02-101-B1", "brief": (-1593.2, -1586.5, -786.8, -781.8),
                "extent": (-1796.0, -1320.0, -960.0, -747.0), "shell_cuts": [(-1594.2, -787.8, 8.7, 7.0)], "old_obbs": [(-1589.8, -784.3)]},
}

# ------------------------------------------------------------------------------------------------ survey data
_o = json.loads((ROOT / "data/station9_location.json").read_text()); LON0, LAT0 = _o["lon"], _o["lat"]; _r = math.radians(LAT0)
KX = 111412.84 * math.cos(_r) - 93.5 * math.cos(3 * _r)                                            # metres per degree, the repo's projection
KY = 111132.92 - 559.82 * math.cos(2 * _r) + 1.175 * math.cos(4 * _r)
_rt = json.loads((ROOT / "godot_sim/data/sim_runtime.json").read_text())["dem"]
_H, _NX, _NY = _rt["heights"], _rt["nx"], _rt["ny"]
if isinstance(_H[0], list): _H = [v for r in _H for v in r]
_DX, _DZ = (_rt["xmax"] - _rt["xmin"]) / (_NX - 1), (_rt["ymax"] - _rt["ymin"]) / (_NY - 1)
PARK = json.loads((ROOT / "godot_sim/data/laurelhurst_park_hero.json").read_text())


def dem(x, z):
    """Same bilinear sample as WorldData._sample_dem()."""
    fx, fy = (x - _rt["xmin"]) / _DX, (-z - _rt["ymin"]) / _DZ
    i, j = max(0, min(_NX - 2, int(fx))), max(0, min(_NY - 2, int(fy))); a, b = fx - i, fy - j; h = lambda p, q: _H[q * _NX + p]
    return (h(i, j) * (1 - a) + h(i + 1, j) * a) * (1 - b) + (h(i, j + 1) * (1 - a) + h(i + 1, j + 1) * a) * b


def load_footprints():
    want = {s["id"] for s in SITES.values()}; out = {}
    for f in json.loads((ROOT / "data/buildings.geojson").read_text())["features"]:
        p = f["properties"]
        if p.get("BLDG_ID") in want: out[p["BLDG_ID"]] = [((c[0] - LON0) * KX, -(c[1] - LAT0) * KY) for c in f["geometry"]["coordinates"][0]][:-1]
    assert set(out) == want, want - set(out); return out


FOOT = load_footprints()


# ------------------------------------------------------------------------------------------------ colours and vectors


def srgb(r, g, b):
    f = lambda c: (c / 255.0) / 12.92 if c <= 10.31 else ((c / 255.0 + 0.055) / 1.055) ** 2.4
    return (f(r), f(g), f(b), 1.0)


WHITE, CREAM, CHAR = (1.0, 1.0, 1.0, 1.0), srgb(232, 222, 198), srgb(70, 72, 76)
PGREEN, DGREEN, SAGE = srgb(150, 172, 140), srgb(52, 78, 60), srgb(186, 198, 172)                    # comfort station stucco and trim
CEDAR, FIR, GREYWOOD, SHAKE = srgb(206, 150, 100), srgb(176, 122, 78), srgb(178, 168, 152), srgb(178, 158, 138)
IRONC, BRONZE, BRASS, GALV, VERDI = srgb(44, 46, 50), srgb(112, 88, 62), srgb(206, 166, 84), srgb(184, 190, 194), srgb(122, 148, 128)
GRAN, GRAN2, GRAN3, MARB, SANDST = srgb(226, 226, 222), srgb(184, 184, 186), srgb(196, 176, 168), srgb(244, 242, 234), srgb(232, 216, 188)
BASC, REDB = srgb(236, 236, 232), srgb(255, 236, 226)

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
# Two band sheets, stone and timber / metal / paving: each band runs the full width and repeats along u. name: (pixel rows, metres tall, metres wide, repeats upwards)
WALLS = {"BASALT": (512, 2.56, 10.24, True), "GRANITE": (256, 2.0, 16.0, True), "ASHLAR": (384, 2.4, 12.8, True), "BRICK": (384, 2.56, 13.6533, True), "STUCCO": (256, 2.56, 20.48, True), "MARBLE": (256, 2.0, 16.0, True)}
TRIM = {"SHAKE": (384, 3.2, 17.0667, True), "CEDAR": (256, 1.6, 12.8, True), "BOARD": (256, 2.0, 16.0, True), "IRON": (64, .5, 16.0, False), "BRONZE": (64, .5, 16.0, False), "PAINT": (64, .5, 16.0, False),
        "SEAM": (128, 2.0, 32.0, True), "FLAG": (384, 3.84, 20.48, True), "CONC": (256, 2.56, 20.48, True), "TILE": (128, 1.2, 19.2, True), "BARK": (64, .5, 16.0, True)}
BANDS = dict(WALLS, **TRIM)


def _rows(bands):
    y, out = 0, {}
    for k, b in bands.items():
        out[k] = (y, y + b[0]); y += b[0]
    assert y == N, y
    return out


ROWS = dict(_rows(WALLS), **_rows(TRIM))
# Sign sheet, one per site: pixel rectangles (x, y, w, h), y down. Row 1984 holds flat swatches.
REGIONS = {
    "laurelhurst": {"SIGN": (0, 0, 1536, 512), "MEN": (1536, 0, 256, 128), "WOMEN": (1792, 0, 256, 128), "DATE": (1536, 128, 512, 192), "OFFICE": (1536, 320, 512, 128), "NOTICE": (0, 512, 768, 512), "MAP": (768, 512, 768, 512),
                    "LAKE": (0, 1024, 1024, 512), "PICNIC": (1536, 448, 512, 192), "RULES": (1536, 640, 384, 512), "ADA": (1536, 1152, 192, 192), "LOUVRE": (1024, 1024, 384, 384), "PLAQUE": (0, 1536, 512, 256)},
    "lonefir": {"ARCH": (0, 0, 2048, 192), "EST": (0, 192, 512, 256), "SCROLL": (512, 192, 1024, 128), "BRASS": (1536, 192, 512, 256), "ERECT": (512, 320, 1024, 128), "W_IND": (0, 448, 512, 256), "W_MEX": (512, 448, 512, 256), "W_CIV": (1024, 448, 512, 256), "W_SPA": (1536, 448, 512, 256),
                "N0": (0, 704, 512, 128), "N1": (512, 704, 512, 128), "N2": (1024, 704, 512, 128), "N3": (1536, 704, 512, 128), "N4": (1792, 832, 256, 128), "BDOOR": (0, 832, 384, 576), "LANCET": (384, 832, 256, 576), "GOTHDOOR": (640, 832, 384, 576), "MAPC": (1024, 832, 768, 576), "P2": (1792, 960, 256, 192), "SEAL": (1792, 1152, 256, 256),
                **{f"HS{i}": (256 * (i % 8), 1408 + 288 * (i // 8), 256, 288) for i in range(16)}}}
IRONREG = {"laurelhurst": {"RAIL": (0, 0, 1024, 512), "VINE": (0, 512, 1024, 768), "VINE2": (1024, 512, 1024, 768), "FERN": (0, 1280, 1024, 768), "TUFT": (1024, 1280, 1024, 768)},
           "lonefir": {"RAIL": (0, 0, 1024, 640), "LEAF": (1024, 0, 1024, 832), "OVER": (0, 640, 1024, 192), "IVY": (0, 832, 1024, 512), "CROSS": (1024, 832, 512, 512), "TUFT": (1024, 1344, 1024, 704), "FLOWERS": (0, 1344, 1024, 704)}}
SWATCH = {n: i for i, n in enumerate(["warm", "white", "amber", "cream", "black", "dusk", "red", "gold"])}
MATS = ("Masonry", "TimberRoof", "SignageCarved", "IronCutout", "GlassClear")
CUTOFF = .5


# ------------------------------------------------------------------------------------------------ mesh buckets
SITE, OBJ, REG, IREG, BUCKETS, MARK, FOUND, PAVED, DROPPED, RNG = None, "", {}, {}, {}, [], [], [], 0, random.Random(9)


def begin(key):
    global SITE, REG, IREG, DROPPED, RNG
    SITE = key; REG = REGIONS[key]; IREG = IRONREG[key]; BUCKETS.clear(); MARK.clear(); FOUND.clear(); PAVED.clear(); DROPPED = 0; RNG = random.Random(sum(map(ord, key)) * 31)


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
    px, hm, wm, rep = BANDS[name]; y0, y1 = ROWS[name]; sheet_ = "Masonry" if name in WALLS else "TimberRoof"; pts = [tuple(p) for p in pts]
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
    emit("SignageCarved", pts, [_uv(region, sub[0], sub[1]), _uv(region, sub[2], sub[1]), _uv(region, sub[2], sub[3]), _uv(region, sub[0], sub[3])], col)


def E(sw, pts, out=None, faces=None, smooth=False, col=WHITE):
    """Glowing polygon in one flat swatch colour."""
    pts = [tuple(p) for p in pts]
    if out is not None and dot(normal(pts), out) < 0: pts.reverse()
    emit("SignageCarved", pts, [((SWATCH[sw] * 64 + 32) / N, 1 - 2016 / N)] * len(pts), col, faces, smooth)


def skin(name, pts, col=WHITE, out=None, axis=None):
    """name: a trim band, or '*swatch' for a lit flat colour."""
    E(name[1:], pts, out) if name[0] == "*" else T(name, pts, col, out, axis)


def C(region, pts, col=WHITE, sub=(0, 0, 1, 1)):
    """Alpha-tested quad, seen from both sides: pts bottom-left, bottom-right, top-right, top-left."""
    x, y, w, h = IREG[region]; m = 1.5; q = lambda a, b: ((x + m + (w - 2 * m) * a) / N, 1 - (y + h - m - (h - 2 * m) * b) / N)
    emit("IronCutout", pts, [q(sub[0], sub[1]), q(sub[2], sub[1]), q(sub[2], sub[3]), q(sub[0], sub[3])], col)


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
    emit("SignageCarved" if sw else "TimberRoof", V_, uv, col, F, True)
    if caps: skin(name, V_[:n], col, sc(d0, -1)); skin(name, V_[-n:], col, unit(sub(P[-1], P[-2])))


def cyl(name, a, b, r0, r1, n, col=WHITE, cap=True):
    tube(name, [a, b], [r0, r1], n, col)
    if cap:
        d = unit(sub(b, a)); s = unit(cross(UP if abs(d[1]) < .9 else (1.0, 0, 0), d)); t = cross(d, s)
        skin(name, [comb(b, (r1 * math.cos(2 * math.pi * k / n), s), (r1 * math.sin(2 * math.pi * k / n), t)) for k in range(n)], col, d)


def plate(front, outline, O, R, U, depth, side=("METAL", WHITE), back=True, hub=None):
    """Extruded sign: outline in (right, up) metres about O. front: a signage region or '*swatch', readable from both faces. hub: fan centre for star shapes."""
    xs, ys = [p[0] for p in outline], [p[1] for p in outline]; x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys); n = len(outline)
    for sgn in (1, -1) if back else (1,):
        r = sc(R, sgn); nn = cross(r, U); P = [comb(O, (a, r), (b, U), (depth / 2, nn)) for a, b in outline]; uv = [((a - x0) / (x1 - x0), (b - y0) / (y1 - y0)) for a, b in outline]; F = None
        if hub: P.append(comb(O, (hub[0], r), (hub[1], U), (depth / 2, nn))); uv.append(((hub[0] - x0) / (x1 - x0), (hub[1] - y0) / (y1 - y0))); F = [(n, k, (k + 1) % n) for k in range(n)]
        if front[0] == "*": E(front[1:], P, faces=F)
        else: emit("SignageCarved", P, [_uv(front, *q) for q in uv], WHITE, F)
    nn = cross(R, U)
    for (a, b), (c, d) in zip(outline, outline[1:] + outline[:1]):
        q = lambda a, b, k: comb(O, (a, R), (b, U), (k * depth / 2, nn)); skin(side[0], [q(a, b, 1), q(a, b, -1), q(c, d, -1), q(c, d, 1)], side[1], comb((0, 0, 0), (d - b, R), (a - c, U)))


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


# ------------------------------------------------------------------------------------------------ building kit


class Fr:
    """Local frame on the ground: u along, v across (+v is south when t = 0), y in world height."""
    def __init__(s, x, z, t=0.0): s.x, s.z, s.t, s.R = x, z, t, yaw(t)

    def p(s, u, y, v): return (s.x + u * s.R[0][0] + v * s.R[2][0], y, s.z + u * s.R[0][2] + v * s.R[2][2])

    def xz(s, u, v): q = s.p(u, 0, v); return (q[0], q[2])

    def at(s, u, v, t=0.0): return Fr(*s.xz(u, v), s.t + t)

    def d(s, u, y, v): return comb((0, 0, 0), (u, s.R[0]), (y, UP), (v, s.R[2]))

    def wall(s, a, b): return Wall(s.xz(*a), s.xz(*b))


def toward(a, b):
    """Yaw whose local +u runs from a to b in plan."""
    return math.atan2(-(b[1] - a[1]), b[0] - a[0])


def ground(f, u0, u1, v0, v1, n=4):
    """Lowest and highest DEM below a rectangle."""
    h = [dem(*f.xz(u0 + (u1 - u0) * i / n, v0 + (v1 - v0) * j / n)) for i in range(n + 1) for j in range(n + 1)]; return min(h), max(h)


def found(f, u0, u1, v0, v1, label):
    """Foundation level for a footprint; the footprint is kept so the dry run can prove something really reaches it."""
    lo, _ = ground(f, u0, u1, v0, v1); FOUND.append((label, [f.xz(u0, v0), f.xz(u1, v0), f.xz(u1, v1), f.xz(u0, v1)], lo)); return lo - BURY


def blk(name, f, u0, u1, v0, v1, y0, y1, col=WHITE, skip="b"):
    box(name, f.p((u0 + u1) / 2, (y0 + y1) / 2, (v0 + v1) / 2), (u1 - u0, y1 - y0, v1 - v0), col, f.R, skip)


def mk(kind, f, u0, u1, v0, v1, y0, y1):
    mark(kind, f.p((u0 + u1) / 2, y0 if kind == "POLE" else (y0 + y1) / 2, (v0 + v1) / 2), f.R, (u1 - u0, y1 - y0, v1 - v0))


def taper(name, f, r0, r1, y0, y1, col=WHITE, top=True):
    """Frustum between rectangle r0 = (u0, u1, v0, v1) at y0 and r1 at y1."""
    q = lambda r, y: [f.p(r[0], y, r[3]), f.p(r[1], y, r[3]), f.p(r[1], y, r[2]), f.p(r[0], y, r[2])]; A, B = q(r0, y0), q(r1, y1); O_ = (f.d(0, 0, 1), f.d(1, 0, 0), f.d(0, 0, -1), f.d(-1, 0, 0))
    for k in range(4): skin(name, [A[k], A[(k + 1) % 4], B[(k + 1) % 4], B[k]], col, O_[k])
    if top: skin(name, B, col, UP, f.R[0])


def grow(r, k): return (r[0] - k, r[1] + k, r[2] - k, r[3] + k)


def pyramid(name, f, r, y, h, col=WHITE):
    q = [f.p(r[0], y, r[3]), f.p(r[1], y, r[3]), f.p(r[1], y, r[2]), f.p(r[0], y, r[2])]; a = f.p((r[0] + r[1]) / 2, y + h, (r[2] + r[3]) / 2)
    for k in range(4): skin(name, [q[k], q[(k + 1) % 4], a], col, UP)


def ball(name, c, r, col, n=6):
    tube(name, [add(c, (0, r * a, 0)) for a in (-.97, -.45, .45, .97)], [r * b for b in (.25, .9, .9, .25)], n, col)


def arch_pts(w2, v0, vs, rise, n=5):
    """Arched opening outline, counter-clockwise from bottom left. rise = w2 is round, more is pointed, less is segmental-pointed."""
    c = (rise * rise - w2 * w2) / (2 * w2); R = w2 + c; a1 = math.acos(max(-1, min(1, c / R))); side = [(R * math.cos(a1 * k / n) - c, vs + R * math.sin(a1 * k / n)) for k in range(n + 1)]
    return [(-w2, v0), (w2, v0)] + side[:-1] + [(0.0, vs + rise)] + [(-x, y) for x, y in side[:-1]][::-1]


def arched(w, region, uc, w2, v0, vs, rise, d, n=5, sw=None):
    """Arched picture panel on a wall."""
    P = arch_pts(w2, v0, vs, rise, n); pts = [w.p(uc + a, b, d) for a, b in P]
    if sw: E(sw, pts, w.n)
    else: emit("SignageCarved", pts, [_uv(region, (a + w2) / (2 * w2), (b - v0) / (vs + rise - v0)) for a, b in P], WHITE)


def moulding(w, uc, w2, v0, vs, rise, t, d0, d1, name, col, n=5):
    """Projecting stone ring round an arched opening."""
    A, B = arch_pts(w2, v0, vs, rise, n)[1:] + [(-w2, v0)], arch_pts(w2 + t, v0, vs, rise + t * 1.25, n)[1:] + [(-w2 - t, v0)]
    for (a, b), (a2, b2), (c, e), (c2, e2) in zip(A, A[1:], B, B[1:]):
        if math.hypot(a2 - a, b2 - b) < 1e-4: continue
        o = comb((0, 0, 0), (b2 - b, w.u), (a - a2, UP)); skin(name, [w.p(uc + a, b, d1), w.p(uc + c, e, d1), w.p(uc + c2, e2, d1), w.p(uc + a2, b2, d1)], col, w.n); skin(name, [w.p(uc + c, e, d0), w.p(uc + c2, e2, d0), w.p(uc + c2, e2, d1), w.p(uc + c, e, d1)], col, o)
        skin(name, [w.p(uc + a, b, d0), w.p(uc + a2, b2, d0), w.p(uc + a2, b2, d1), w.p(uc + a, b, d1)], tint(col, .8), sc(o, -1))


def panels(u0, u1, v0, v1, ops, draw):
    """Wall area minus openings (u0, u1, v0, v1, ...)."""
    U = sorted({u0, u1} | {max(u0, min(u1, k)) for o in ops for k in o[:2]})
    for a, b in zip(U, U[1:]):
        if b - a < 1e-4: continue
        v = v0
        for o in sorted((o for o in ops if o[0] <= a + 1e-6 and o[1] >= b - 1e-6), key=lambda o: o[2]):
            if o[2] > v + 1e-4: draw(a, b, v, o[2])
            v = max(v, o[3])
        if v1 > v + 1e-4: draw(a, b, v, v1)


def roof(pts, t=.11, name="SHAKE", col=SHAKE, trim=DGREEN, under="CEDAR", ucol=CEDAR):
    """One roof plane: covering, boarded soffit and edge boards. The covering's courses follow the slope."""
    n = normal(pts)
    if n[1] < 0: pts = pts[::-1]; n = sc(n, -1)
    ax = unit(cross(UP, n)) if norm(cross(UP, unit(n))) > .02 else None; low_ = [add(p, (0, -t, 0)) for p in pts]; T(name, pts, col, UP, ax); T(under, low_, ucol, (0, -1, 0), ax); m = sc([sum(p[k] for p in pts) for k in range(3)], 1 / len(pts))
    for a, b, c, d in zip(pts, pts[1:] + pts[:1], low_[1:] + low_[:1], low_): e = cross(sub(b, a), UP); skin("PAINT", [a, b, c, d], trim, e if dot(e, sub(a, m)) > 0 else sc(e, -1))


def rubble(w, u0, u1, v0, v1, n, d=.0, name="BASALT", col=BASC, s=(.16, .34, .12, .22)):
    """Stones that stand proud of a wall face."""
    for _ in range(n):
        a, b = RNG.uniform(*s[:2]), RNG.uniform(*s[2:])
        if u1 - u0 < a + .02 or v1 - v0 < b + .02: continue
        u, v = RNG.uniform(u0, u1 - a), RNG.uniform(v0, v1 - b); k = RNG.uniform(.72, 1.1); w.b(name, u, u + a, v, v + b, d, d + RNG.uniform(.025, .055), tint(col, k))


def lantern(f, u, y, v, s=1.0, post=False):
    """Warm porch or pier lantern: iron frame, glowing panes, hipped cap. y is its foot."""
    a, h = .11 * s, .34 * s; blk("IRON", f, u - a, u + a, v - a, v + a, y, y + .05 * s, IRONC); r = .078 * s; q = [(u - r, v + r), (u + r, v + r), (u + r, v - r), (u - r, v - r)]
    for k in range(4): A, B = q[k], q[(k + 1) % 4]; E("warm", [f.p(A[0], y + .05 * s, A[1]), f.p(B[0], y + .05 * s, B[1]), f.p(B[0], y + h, B[1]), f.p(A[0], y + h, A[1])], f.d((A[0] + B[0]) / 2 - u, 0, (A[1] + B[1]) / 2 - v))
    for x, z in ((1, 1), (1, -1), (-1, 1), (-1, -1)): beam("IRON", f.p(u + x * r * 1.1, y + .05 * s, v + z * r * 1.1), f.p(u + x * r * 1.1, y + h, v + z * r * 1.1), .022 * s, .022 * s, IRONC)
    pyramid("IRON", f, (u - a * 1.35, u + a * 1.35, v - a * 1.35, v + a * 1.35), y + h, .13 * s, IRONC); skin("IRON", [f.p(u + x * a * 1.35, y + h, v + z * a * 1.35) for x, z in ((-1, 1), (1, 1), (1, -1), (-1, -1))], IRONC, (0, -1, 0)); cyl("IRON", f.p(u, y + h + .1 * s, v), f.p(u, y + h + .2 * s, v), .018 * s, .012 * s, 4, IRONC, False)
    if post: beam("IRON", f.p(u, y - .02, v), f.p(u, y - .02, v - .26), .03, .03, IRONC); beam("IRON", f.p(u, y - .02, v - .05), f.p(u, y - .26, v - .26), .022, .022, IRONC)


def pillar(f, w=.9, h=2.1, stone="BASALT", col=BASC, cap="GRANITE", lamp=True, proud=3, plaque=None, finial=False, bury_to=None):
    """Battered stone entrance pier with a two-step cap. Returns the height of its top."""
    r = (-w / 2, w / 2, -w / 2, w / 2); b = found(f, -w / 2 - .12, w / 2 + .12, -w / 2 - .12, w / 2 + .12, "pier"); g = ground(f, *grow(r, .12))[1]; base = "BASALT"
    taper(base, f, grow(r, .12), grow(r, .12), b, g + .38, tint(col if stone == "BASALT" else BASC, .92), False); taper("GRANITE", f, grow(r, .12), grow(r, .01), g + .38, g + .46, GRAN2, False); taper(stone, f, r, grow(r, -.035 if stone == "BASALT" else 0), g + .44, g + h, col, False)
    for k, (a, c) in enumerate((((-w / 2, w / 2), (w / 2, w / 2)), ((w / 2, w / 2), (w / 2, -w / 2)), ((w / 2, -w / 2), (-w / 2, -w / 2)), ((-w / 2, -w / 2), (-w / 2, w / 2)))):
        q = f.wall(a, c)
        if proud and stone == "BASALT": rubble(q, .03, w - .03, g + .5, g + h - .06, proud, -.03)
        if plaque and k == 0: q.b("BRONZE", w / 2 - .29, w / 2 + .29, g + 1.12, g + 1.44, 0, .025, BRASS); S(plaque, q.r(w / 2 - .27, w / 2 + .27, g + 1.14, g + 1.42, .03))
    if stone == "BRICK": taper("BRICK", f, grow(r, .005), grow(r, .055), g + h - .30, g + h - .20, col, False); taper("BRICK", f, grow(r, .055), grow(r, .055), g + h - .20, g + h, tint(col, .94), False)
    blk(cap, f, *grow(r, .11), g + h, g + h + .13, GRAN2, ""); taper(cap, f, grow(r, .07), grow(r, -.1), g + h + .13, g + h + .27, GRAN); y = g + h + .27
    if lamp: lantern(f, 0, y, 0, 1.25)
    elif finial: pyramid(cap, f, grow(r, -.1), y - .01, w * .55, GRAN)
    mk("BOX", f, *grow(r, .1), g - .3, g + h + .2); return y


def low_wall(f, u0, u1, h=.62, t=.42, stone="BASALT", col=BASC, step=2.0, proud=1, cope="GRANITE", ccol=GRAN2, label="wall", cs=1.05):
    """Knee wall along local u that steps with the ground, with separate coping stones."""
    n = max(1, round((u1 - u0) / step)); L = (u1 - u0) / n; tops = []
    for k in range(n):
        a, b = u0 + k * L, u0 + (k + 1) * L; y0 = found(f, a, b, -t / 2, t / 2, label); g = ground(f, a, b, -t / 2, t / 2)[1]; y1 = g + h; blk(stone, f, a, b, -t / 2, t / 2, y0, y1, tint(col, RNG.uniform(.93, 1.04)), "bt"); tops.append(y1 + .1)
        m = max(1, round(L / cs))
        for i in range(m): c0, c1 = a + L * i / m + .006, a + L * (i + 1) / m - .006; j = RNG.uniform(-.012, .012); blk(cope, f, c0, c1, -t / 2 - .05 + j, t / 2 + .05 + j, y1, y1 + .1 + RNG.uniform(-.008, .012), tint(ccol, RNG.uniform(.88, 1.06)), "")
        for sgn, w in ((1, f.wall((a, t / 2), (b, t / 2))), (-1, f.wall((b, -t / 2), (a, -t / 2)))): rubble(w, .04, L - .04, g + .05, y1 - .04, proud, 0, stone, col)
        mk("BOX", f, a, b, -t / 2 - .03, t / 2 + .03, g - .5, y1 + .1)
    return tops


def planting(f, u0, u1, v, n, region="TUFT", h=(.35, .6), w=(.6, .95), col=WHITE):
    """Crossed leaf cards set into the soil."""
    for k in range(n):
        u = u0 + (u1 - u0) * (k + RNG.uniform(.2, .8)) / n; q = v + RNG.uniform(-.12, .12); g = dem(*f.xz(u, q)) - .17; a, b, t = RNG.uniform(*w) / 2, RNG.uniform(*h), RNG.uniform(0, 3.1); c = tint(col, RNG.uniform(.78, 1.08)); s0 = RNG.choice((0, .5))
        for e in (t, t + 1.57): x, z = a * math.cos(e), a * math.sin(e); C(region, [f.p(u - x, g, q - z), f.p(u + x, g, q + z), f.p(u + x, g + b + .17, q + z), f.p(u - x, g + b + .17, q - z)], c, (s0, 0, s0 + .5, 1))


def park_sign(f, region="SIGN", W=2.9, H=.97):
    """Carved board on two chamfered timber posts over a stone-edged bed. Reads from +v and -v."""
    g = ground(f, -W / 2 - .3, W / 2 + .3, -.3, .3)[1]
    for s in (-1, 1):
        u = s * (W / 2 + .13); b = found(f, u - .12, u + .12, -.12, .12, "sign post"); blk("CEDAR", f, u - .11, u + .11, -.11, .11, b, g + 1.86, CEDAR, "bt"); taper("CEDAR", f, (u - .14, u + .14, -.14, .14), (u - .14, u + .14, -.14, .14), g + 1.86, g + 1.92, FIR, False); pyramid("CEDAR", f, (u - .14, u + .14, -.14, .14), g + 1.92, .13, FIR)
        skin("CEDAR", [f.p(u + a, g + 1.86, c) for a, c in ((-.14, .14), (.14, .14), (.14, -.14), (-.14, -.14))], FIR, (0, -1, 0)); mk("POLE", f, u - .12, u + .12, -.12, .12, g - .9, g + 2.9)
        for y in (.86, 1.5): blk("IRON", f, u - .125, u + .125, -.125, .125, g + y, g + y + .05, IRONC, "")
    n = 8; top = [(W / 2 * (1 - 2 * k / n), H / 2 - .10 + .10 * math.sin(math.pi * k / n)) for k in range(n + 1)]; out = [(-W / 2, -H / 2), (W / 2, -H / 2)] + top; c = f.p(0, g + .72 + H / 2, 0); plate(region, out, c, f.R[0], UP, .10, ("CEDAR", FIR))
    for y in (g + .64, g + .72 + H): blk("CEDAR", f, -W / 2 - .02, W / 2 + .02, -.07, .07, y, y + .07, FIR, "")
    for v in (-.55, .55): blk_row(f, -W / 2 - .35, W / 2 + .35, v)
    planting(f, -W / 2, W / 2, .26, 5); planting(f, -W / 2, W / 2, -.26, 4); mk("PROP", f, -W / 2, W / 2, -.1, .1, g + .6, g + 1.8)


def blk_row(f, u0, u1, v, s=.85):
    """Edging stones, each set to the ground."""
    n = max(2, round((u1 - u0) / s))
    for k in range(n): a = u0 + (u1 - u0) * k / n + .01; b = u0 + (u1 - u0) * (k + 1) / n - .01; lo = found(f, a, b, v - .1, v + .1, "edging"); g = ground(f, a, b, v - .1, v + .1)[1]; blk("BASALT", f, a, b, v - .1, v + .1, lo, g + RNG.uniform(.10, .19), tint(BASC, RNG.uniform(.7, 1.05)))


def bench(f, y=None):
    """Park bench facing +v: iron ends, timber slats."""
    g = y if y is not None else ground(f, -.9, .9, -.3, .3)[1]; z = (g - .03) if y is not None else found(f, -.85, .85, -.28, .28, "bench")
    for u in (-.72, .72):
        if y is None: blk("CONC", f, u - .1, u + .1, -.28, .28, z, g + .04, GALV)
        for a, b in (((u, g, .24), (u, g + .43, .22)), ((u, g, -.24), (u, g + .43, -.16)), ((u, g + .41, .24), (u, g + .41, -.2)), ((u, g + .41, -.16), (u, g + .84, -.28))): beam("IRON", f.p(a[0], a[1], a[2]), f.p(b[0], b[1], b[2]), .045, .03, IRONC)
    for v in (.17, .05, -.07): blk("CEDAR", f, -.86, .86, v - .052, v + .052, g + .43, g + .47, CEDAR, "")
    for h, v in ((.56, -.215), (.72, -.255)): blk("CEDAR", f, -.86, .86, v - .02, v + .02, g + h - .055, g + h + .055, CEDAR, "")
    mk("PROP", f, -.88, .88, -.3, .27, g, g + .86)


def picnic_table(f, y):
    for v in (-.27, -.09, .09, .27): blk("CEDAR", f, -.95, .95, v - .082, v + .082, y + .72, y + .765, CEDAR, "")
    for s in (-1, 1):
        for v in (.66, .83): blk("CEDAR", f, -.95, .95, s * v - .075, s * v + .075, y + .43, y + .47, CEDAR, "")
        for u in (-.68, .68): beam("CEDAR", f.p(u, y, s * .68), f.p(u, y + .72, s * .22), .09, .045, FIR)
    for u in (-.68, .68): beam("CEDAR", f.p(u, y + .41, -.9), f.p(u, y + .41, .9), .045, .09, FIR, True); beam("CEDAR", f.p(u, y + .68, -.36), f.p(u, y + .68, .36), .045, .07, FIR, True)
    mk("PROP", f, -.95, .95, -.9, .9, y, y + .76)


def pad(f, u0, u1, v0, v1, y, name="FLAG", col=WHITE, label="paving", marker=True):
    """Paved slab with buried edges; a walkable floor."""
    b = found(f, u0, u1, v0, v1, label); blk(name, f, u0, u1, v0, v1, b, y, col); PAVED.append([f.xz(u0, v0), f.xz(u1, v0), f.xz(u1, v1), f.xz(u0, v1)])
    if marker: mk("FLOOR", f, u0, u1, v0, v1, y - .4, y)


def drape(f, u0, u1, v0, v1):
    """Flagstones laid to the slope, so nobody meets a step: the ground itself carries you."""
    b = found(f, u0, u1, v0, v1, "apron"); q = [(u0, v1), (u1, v1), (u1, v0), (u0, v0)]; h = [dem(*f.xz(*p)) + .05 for p in q]; P = [f.p(p[0], y, p[1]) for p, y in zip(q, h)]; PAVED.append([f.xz(*p) for p in q])
    for t in ((0, 1, 2), (0, 2, 3)): skin("FLAG", [P[i] for i in t], WHITE, UP, f.R[0])
    for i in range(4): j = (i + 1) % 4; skin("FLAG", [(P[i][0], b, P[i][2]), (P[j][0], b, P[j][2]), P[j], P[i]], WHITE, f.d((q[i][0] + q[j][0]) / 2 - (u0 + u1) / 2, 0, (q[i][1] + q[j][1]) / 2 - (v0 + v1) / 2))


def steps(f, w, y, label):
    """Steps down along +v from a floor at y; f sits on the floor's edge. None where the ground is within one riser."""
    n = math.ceil((y - dem(*f.xz(0, .5)) - .02) / .19)
    for k in range(1, n): v = .34 * (k - 1); h = y - .18 * k; blk("GRANITE", f, -w / 2, w / 2, v, v + .36, found(f, -w / 2, w / 2, v, v + .36, label), h, GRAN2); mk("FLOOR", f, -w / 2, w / 2, v, v + .36, h - .3, h)


# ------------------------------------------------------------------------------------------------ comfort station
ST = Fr(-291.6, -1279.9, .222)                         # the county's long axis
STW = .20                                              # wall thickness


def station_wall(w, v0, v1, ops, F, inner=True, base=True):
    """Stucco on a basalt base course. ops: (u0, u1, sill, head, kind). Draws walls, reveals, windows, doors and BOX markers."""
    B = F + .62; o4 = [o[:4] for o in ops]
    def ext(a, b, c, d):
        if c < B and base: w.q("BASALT", a, b, c, min(d, B), .055, BASC); c = min(d, B)
        if d > c + 1e-4: w.q("STUCCO", a, b, c, d, 0, PGREEN)
    panels(0, w.L, v0, v1, o4, ext)
    if base: panels(0, w.L, B, B + .01, o4, lambda a, b, c, d: w.b("GRANITE", a, b, B, B + .05, 0, .085, GRAN2, bottom=True))
    if inner: panels(0, w.L, F, v1, o4, lambda a, b, c, d: skin("STUCCO", w.r(a, b, c, d, -STW), CREAM, sc(w.n, -1)))
    panels(0, w.L, max(v0, F - .6), v1, o4, lambda a, b, c, d: solid(w, a, b, c, d, -STW, .05))
    for a, b, c, d, kind, *_ in ops:
        for q, o in (([w.p(a, c, .05), w.p(a, c, -STW), w.p(a, d, -STW), w.p(a, d, .05)], w.u), ([w.p(b, c, .05), w.p(b, c, -STW), w.p(b, d, -STW), w.p(b, d, .05)], sc(w.u, -1)), ([w.p(a, d, .05), w.p(b, d, .05), w.p(b, d, -STW), w.p(a, d, -STW)], (0, -1, 0)), ([w.p(a, c, .05), w.p(b, c, .05), w.p(b, c, -STW), w.p(a, c, -STW)], UP)): skin("PAINT", q, DGREEN, o)
        for p, q in ((a - .1, a), (b, b + .1)): w.b("CEDAR", p, q, max(c, F), d, 0, .075, DGREEN)
        w.b("CEDAR", a - .14, b + .14, d, d + .14, 0, .095, DGREEN, bottom=True)
        if kind[0] == "W":                             # W<columns><rows>
            nx, ny = int(kind[1]), int(kind[2]); w.b("CEDAR", a - .14, b + .14, c - .09, c, 0, .12, DGREEN, bottom=True); glass(w.r(a, b, c, d, -.10), w.n)
            for k in range(nx + 1): x = a + (b - a) * k / nx; h = .035 if k in (0, nx) else .014; w.b("PAINT", max(a, x - h), min(b, x + h), c, d, -.12, -.06, CREAM, top=False)
            for k in range(ny + 1): y = c + (d - c) * k / ny; h = .035 if k in (0, ny) else .014; w.b("PAINT", a, b, max(c, y - h), min(d, y + h), -.12, -.065, CREAM, ends=False, bottom=True)
        elif kind == "L1": leaf(w, a, b, c, d, False)
        elif kind == "L2": leaf(w, a, (a + b) / 2, c, d, False); leaf(w, (a + b) / 2, b, c, d, True)
        elif kind == "T2": w.b("PAINT", a, b, d - .42, d - .36, -.12, -.05, DGREEN, bottom=True); glass(w.r(a, b, d - .36, d, -.09), w.n); [w.b("PAINT", a + (b - a) * k / 5 - .014, a + (b - a) * k / 5 + .014, d - .36, d, -.11, -.06, DGREEN, top=False) for k in range(1, 5)]
        if kind in ("T2", "open"):                     # double leaves standing open into the room
            top = d - .42 if kind == "T2" else d
            for u, s in ((a, 1), (b, -1)): q = Wall((w.p(u + s * .03, 0, -STW)[0], w.p(u + s * .03, 0, -STW)[2]), (w.p(u + s * .10, 0, -STW - .85)[0], w.p(u + s * .10, 0, -STW - .85)[2])); leaf(q, 0, q.L, c + .02, top - .02, False); skin("BOARD", q.r(.09, q.L - .09, c + .14, c + .02 + (top - c - .04) * .56, -.125), DGREEN, sc(q.n, -1), UP)
        elif kind == "M1": w.b("PAINT", a, b, c, d, -.12, -.07, srgb(120, 134, 122)); w.b("IRON", a + .08, a + .13, c + .95, c + 1.1, -.07, -.02, GALV, bottom=True)


def leaf(w, a, b, c, d, flip):
    """Tongue-and-groove leaf under a four-light window, closed."""
    m = c + (d - c) * .56; skin("BOARD", w.r(a + .09, b - .09, c + .12, m, -.10), DGREEN, w.n, UP); glass(w.r(a + .09, b - .09, m + .1, d - .1, -.10), w.n)
    for q in ((a, a + .09, c, d), (b - .09, b, c, d)): w.b("PAINT", *q, -.13, -.065, tint(DGREEN, 1.15), top=False)
    for q in ((c, c + .12), (m, m + .1), (d - .1, d)): w.b("PAINT", a + .09, b - .09, *q, -.13, -.065, tint(DGREEN, 1.15), ends=False, bottom=True)
    x, y = (a + b) / 2, (m + d) / 2; w.b("PAINT", x - .013, x + .013, m + .1, d - .1, -.12, -.075, DGREEN, top=False); w.b("PAINT", a + .09, b - .09, y - .013, y + .013, -.12, -.075, DGREEN, ends=False); k = a + .05 if flip else b - .05; cyl("BRONZE", w.p(k, c + 1.0, -.065), w.p(k, c + 1.0, 0), .025, .03, 6, BRASS)


def station():
    """Ankeny Street comfort station, on its surveyed outline."""
    part("ComfortStation"); f = ST; ring = FOOT["1N1E36D-100-B1"]; _, g = ground(f, -8.46, 8.38, -2.74, 2.8); F = g + .14; C_, WA, WB, EA = (-2.08, 4.05, -2.74, 2.79), (-6.21, -2.08, -2.04, 1.96), (-8.46, -6.21, -1.37, 1.17), (4.05, 8.38, -2.12, 2.11); EC, EW, EB = F + 3.05, F + 2.72, F + 2.42
    bot = {k: found(f, *r, "comfort station") for k, r in (("C", C_), ("WA", WA), ("WB", WB), ("EA", EA))}; cu = (C_[0] + C_[1]) / 2
    W = lambda a, b: f.wall(a, b); H2 = F + 2.12
    station_wall(W((C_[1], C_[2]), (C_[0], C_[2])), bot["C"], EC, [(.62, 1.55, F + 1.02, H2, "W23"), (2.17, 3.96, F, H2 + .42, "T2"), (4.58, 5.51, F + 1.02, H2, "W23")], F)
    station_wall(W((C_[0], C_[3]), (C_[1], C_[3])), bot["C"], EC, [(1.02, 1.88, F, H2, "L1"), (2.18, 3.95, F, H2, "open"), (4.25, 5.11, F, H2, "L1")], F)
    station_wall(W((WA[1], WA[2]), (WA[0], WA[2])), bot["WA"], EW, [(.75, 2.35, F, H2, "L2"), (2.95, 3.75, F + 1.15, H2, "W22")], F)
    station_wall(W((WA[0], WA[3]), (WA[1], WA[3])), bot["WA"], EW, [(1.0, 2.5, F + 1.15, H2, "W42")], F)
    station_wall(W((WB[1], WB[2]), (WB[0], WB[2])), bot["WB"], EB, [(.75, 1.5, F + 1.15, F + 1.95, "W22")], F); station_wall(W((WB[0], WB[2]), (WB[0], WB[3])), bot["WB"], EB, [(.22, 1.10, F, F + 2.04, "M1"), (1.42, 2.30, F, F + 2.04, "M1")], F)
    station_wall(W((WB[0], WB[3]), (WB[1], WB[3])), bot["WB"], EB, [(.7, 1.5, F + 1.15, F + 1.95, "W22")], F); station_wall(W((EA[1], EA[2]), (EA[0], EA[2])), bot["EA"], EW, [(1.35, 2.95, F + 1.15, H2, "W42")], F)
    station_wall(W((EA[1], EA[3]), (EA[1], EA[2])), bot["EA"], EW, [(.55, 1.47, F, H2, "M1")], F); station_wall(W((EA[0], EA[3]), (EA[1], EA[3])), bot["EA"], EW, [(1.35, 2.95, F + 1.15, H2, "W42")], F)
    for u, vv, yy in ((WB[1], (WB[2], WA[2]), EW), (WB[1], (WA[3], WB[3]), EW), (C_[0], (WA[2], C_[2]), EC), (C_[0], (C_[3], WA[3]), EC)): station_wall(W((u, vv[0]), (u, vv[1])) if vv[0] < vv[1] else W((u, vv[1]), (u, vv[0])), bot["C"], yy, [], F, False)
    for vv in ((EA[2], C_[2]), (C_[3], EA[3])): station_wall(W((C_[1], max(vv)), (C_[1], min(vv))), bot["C"], EC, [], F, False)
    for u, r in ((C_[0], WA), (C_[1], EA)):            # party walls between the office and the restrooms
        for s in (-1, 1): w = W((u, r[3]), (u, r[2])) if s > 0 else W((u, r[2]), (u, r[3])); w.q("STUCCO", 0, w.L, F, EC, .06, CREAM)
        mk("BOX", f, u - .08, u + .08, r[2], r[3], F, EC)
    w = W((WA[0], WB[2]), (WA[0], WB[3])); mk("BOX", f, WA[0] - .06, WA[0] + .06, WB[2], WB[3], F, EW); w.q("TILE", 0, w.L, F, EB, -.06); w = W((WA[0], WB[3]), (WA[0], WB[2])); w.q("TILE", 0, w.L, F, EW, -.06 + .12)
    for r, n_, top in ((C_, "CONC", EC), (WA, "TILE", EW), (WB, "CONC", EB), (EA, "TILE", EW)):
        r_ = grow(r, -.02); skin(n_, [f.p(a, F, b) for a, b in ((r_[0], r_[3]), (r_[1], r_[3]), (r_[1], r_[2]), (r_[0], r_[2]))], srgb(196, 190, 178), UP, f.R[0]); skin("BOARD", [f.p(a, top - .02, b) for a, b in ((r_[0], r_[3]), (r_[1], r_[3]), (r_[1], r_[2]), (r_[0], r_[2]))], CREAM, (0, -1, 0), f.R[0]); mk("FLOOR", f, *r, F - .4, F)
    # field office: a table, chairs, notices on the party walls, two pendant lamps
    picnic_table(f.at(cu - .9, 0, 1.5708), F); blk("CEDAR", f, C_[1] - .75, C_[1] - .12, -1.9, .6, F + .02, F + .86, FIR, ""); mk("PROP", f, C_[1] - .75, C_[1] - .12, -1.9, .6, F, F + .86)
    w = W((C_[0], 1.9), (C_[0], -1.9)); S("MAP", [w.p(.9, F + 1.0, .075), w.p(2.75, F + 1.0, .075), w.p(2.75, F + 2.2, .075), w.p(.9, F + 2.2, .075)])
    w = W((C_[1], -1.9), (C_[1], 1.9)); S("NOTICE", w.r(1.0, 2.8, F + 1.05, F + 2.25, .075)); w = W((EA[0], EA[3]), (EA[1], EA[3])); S("RULES", w.r(3.35, 3.95, F + 1.0, F + 1.8, .03)); w = W((C_[0], C_[3]), (C_[1], C_[3])); S("PLAQUE", w.r(.12, .44, F + 1.45, F + 1.61, .03))
    for v in (-1.2, 1.2): cyl("IRON", f.p(cu, EC - .02, v), f.p(cu, EC - .55, v), .012, .012, 4, IRONC, False); cyl("PAINT", f.p(cu, EC - .55, v), f.p(cu, EC - .78, v), .06, .22, 8, DGREEN, False); E("warm", [f.p(cu + .17 * math.cos(a), EC - .76, v + .17 * math.sin(a)) for a in (k * math.pi / 4 for k in range(8))], (0, -1, 0))
    # roofs: gable across, hips along, their valleys worked out exactly
    o, p = .62, .95; hw = (C_[1] - C_[0]) / 2; RY = F + 5.86; sl = (RY - EC - .1) / hw; e0 = EC + .1 - o * sl; v0, v1 = C_[2] - .55, C_[3] + .55
    for s in (-1, 1): roof([f.p(cu + s * (hw + o), e0, v0), f.p(cu + s * (hw + o), e0, v1), f.p(cu, RY, v1), f.p(cu, RY, v0)])
    cy = lambda u: RY - abs(u - cu) * sl; cu_at = lambda y, s: cu + s * (RY - y) / sl
    for s, r, e in ((-1, WA, EW), (1, EA, EW)):
        q = .48 if s > 0 else .42; vm = (r[2] + r[3]) / 2; hv = (r[3] - r[2]) / 2 + q; ue = (r[0] if s < 0 else r[1]) + s * q; y0 = e - .02; k = .66; yr = y0 + hv * k; ua = ue - s * hv; uv_, ur = cu_at(y0, s), cu_at(yr, s)
        for t in (-1, 1): roof([f.p(ue, y0, vm + t * hv), f.p(ua, yr, vm), f.p(ur, yr, vm), f.p(uv_, y0, vm + t * hv)])
        roof([f.p(ue, y0, vm - hv), f.p(ue, y0, vm + hv), f.p(ua, yr, vm)]); beam("PAINT", f.p(ua, yr + .01, vm), f.p(ur, yr + .01, vm), .2, .07, tint(SHAKE, .8))
        for t in (-1, 1): beam("PAINT", f.p(ue, y0 + .02, vm + t * hv), f.p(ua, yr + .02, vm), .17, .06, tint(SHAKE, .8))
    vm, hv, ue, y0 = (WB[2] + WB[3]) / 2, (WB[3] - WB[2]) / 2 + .36, WB[0] - .36, EB; yr = y0 + hv * .5; uw = WB[1] + .02
    for t in (-1, 1): roof([f.p(ue, y0, vm + t * hv), f.p(ue + hv, yr, vm), f.p(uw, yr, vm), f.p(uw, y0, vm + t * hv)])
    roof([f.p(ue, y0, vm - hv), f.p(ue, y0, vm + hv), f.p(ue + hv, yr, vm)]); w = W((WA[0], WB[2]), (WA[0], WB[3])); w.q("STUCCO", 0, w.L, EB - .1, EW, .0, PGREEN)
    beam("PAINT", f.p(cu, RY + .02, v0), f.p(cu, RY + .02, v1), .24, .09, tint(SHAKE, .8), True)
    for v, n in ((C_[2], -1), (C_[3], 1)):             # gables: stucco, louvred vent, vergeboards, purlin ends
        w = W((C_[1], v), (C_[0], v)) if n < 0 else W((C_[0], v), (C_[1], v)); skin("STUCCO", [w.p(0, EC, 0), w.p(w.L, EC, 0), w.p(w.L / 2, EC + hw * sl, 0)], PGREEN, w.n); S("LOUVRE", w.r(w.L / 2 - .36, w.L / 2 + .36, EC + .95, EC + 1.75, .03), DGREEN); w.b("CEDAR", w.L / 2 - .46, w.L / 2 - .36, EC + .85, EC + 1.85, 0, .07, DGREEN); w.b("CEDAR", w.L / 2 + .36, w.L / 2 + .46, EC + .85, EC + 1.85, 0, .07, DGREEN)
        w.b("CEDAR", w.L / 2 - .46, w.L / 2 + .46, EC + 1.75, EC + 1.85, 0, .08, DGREEN, bottom=True); w.b("CEDAR", w.L / 2 - .5, w.L / 2 + .5, EC + .85, EC + .95, 0, .1, DGREEN, bottom=True); [w.b("PAINT", w.L / 2 - .35, w.L / 2 + .35, EC + 1.0 + k * .125, EC + 1.05 + k * .125, .02, .06, DGREEN, ends=False, bottom=True) for k in range(6)]
        for s in (-1, 1): beam("CEDAR", w.p(w.L / 2 + s * (hw + o), e0 - .16, .52), w.p(w.L / 2, RY - .16, .52), .07, .26, DGREEN, True)
        for s, k in ((-1, .92), (-1, .45), (0, 0), (1, .45), (1, .92)): y = RY - .2 - k * hw * sl; w.b("CEDAR", w.L / 2 + s * k * hw - .06, w.L / 2 + s * k * hw + .06, y - .14, y, 0, .47, FIR, bottom=True)
    for s in (-1, 1):                                  # cedar tails under the gable's side eaves, where the wings leave them clear
        for v in [C_[2] - .35, C_[2] + .25, C_[3] - .3, C_[3] + .33]: a = cu + s * (hw + o - .03); beam("CEDAR", f.p(a, e0 - .19, v), f.p(cu + s * (hw - .05), e0 - .19 + (o + .02) * sl, v), .08, .13, CEDAR, True)
    for r, e, q in ((WA, EW, .42), (EA, EW, .48)):
        for k in range(7):
            u = r[0] + .3 + (r[1] - r[0] - .6) * k / 6
            for v, t in ((r[2], -1), (r[3], 1)): beam("CEDAR", f.p(u, e - .17, v + t * (q - .04)), f.p(u, e - .17 + .14, v), .07, .11, CEDAR, True)
    # south canopy: rafter tails on a beam and two thick tapered columns
    Fp = F - .03; yb = F + 2.44
    for u in (cu - 1.62, cu + 1.62):
        b = found(f, u - .25, u + .25, C_[3] + 1.0, C_[3] + 1.5, "canopy column"); r = (u - .24, u + .24, C_[3] + 1.0, C_[3] + 1.48); blk("BASALT", f, *grow(r, .05), b, Fp + .5, BASC); taper("GRANITE", f, grow(r, .07), grow(r, .02), Fp + .5, Fp + .58, GRAN2); taper("STUCCO", f, r, grow(r, -.07), Fp + .56, yb - .12, PGREEN, False); blk("CEDAR", f, *grow(r, .0), yb - .12, yb, DGREEN, ""); mk("BOX", f, *r, Fp - .2, yb)
    vb = C_[3] + 1.24; blk("CEDAR", f, cu - 2.3, cu + 2.3, vb - .1, vb + .1, yb, yb + .26, DGREEN, "")
    for k in range(11): u = cu - 2.1 + 4.2 * k / 10; beam("CEDAR", f.p(u, yb + .48, C_[3]), f.p(u, yb + .20, C_[3] + 1.85), .09, .15, CEDAR, True)
    for k in range(4): v = C_[3] + .35 + k * .42; blk("CEDAR", f, cu - 2.25, cu + 2.25, v - .03, v + .03, yb + .555 - .151 * (v - C_[3]), yb + .60 - .151 * (v - C_[3]), FIR, "")
    w = W((C_[0], C_[3]), (C_[1], C_[3]))
    for u in (.55, 5.58): lantern(Fr(*[w.p(u, 0, .3)[k] for k in (0, 2)], f.t), 0, F + 1.95, 0, 1.0, True)
    w2 = W((C_[1], C_[2]), (C_[0], C_[2])); q = Fr(*[w2.p(1.86, 0, .3)[k] for k in (0, 2)], f.t + math.pi); lantern(q, 0, F + 1.95, 0, 1.0, True); q = Fr(*[w2.p(4.27, 0, .3)[k] for k in (0, 2)], f.t + math.pi); lantern(q, 0, F + 1.95, 0, 1.0, True); S("OFFICE", w2.r(1.9, 4.23, H2 + .66, H2 + .66 + .42, .06)); w2.b("CEDAR", 1.84, 4.29, H2 + .61, H2 + 1.13, 0, .05, DGREEN)
    w3 = W((WA[1], WA[2]), (WA[0], WA[2])); S("MEN", w3.r(.12, .58, F + 1.4, F + 1.63, .03)); w4 = W((EA[1], EA[3]), (EA[1], EA[2])); S("WOMEN", w4.r(1.62, 2.08, F + 1.4, F + 1.63, .03)); S("ADA", w4.r(1.72, 1.98, F + 1.68, F + 1.94, .03))
    cyl("PAINT", f.p(WA[0] - .12, F - .3, WA[3] - .12), f.p(WA[0] - .12, EW - .1, WA[3] - .12), .045, .045, 6, DGREEN); cyl("PAINT", f.p(EA[1] + .1, F - .3, EA[2] - .1), f.p(EA[1] + .1, EW - .1, EA[2] - .1), .045, .045, 6, DGREEN)
    blk("BRICK", f, -3.5, -2.95, -.35, .2, F + 3.4, F + 5.75, REDB); blk("CONC", f, -3.57, -2.88, -.42, .27, F + 5.75, F + 5.87, GALV, "")
    for w_, u in ((w2, 3.065), (w, 3.065)): mark("SILL", w_.p(u, F, .0), (w_.u, UP, w_.n), (1.7, .2, 1.0))
    patio(f, cu, C_[3], Fp); return {"ring": ring, "F": F, "top": RY + .07}


def patio(f, cu, v0, y):
    """Raised patio: a neck below the canopy, a round of flagstones, two curved wing walls, three shallow steps toward the lake."""
    part("Patio"); R, cv = 4.0, v0 + 6.9; n = 28; q = [(cu + R * math.cos(2 * math.pi * k / n), cv + R * math.sin(2 * math.pi * k / n)) for k in range(n)]; lo = min(dem(*f.xz(*p)) for p in q); b = lo - BURY; FOUND.append(("patio", [f.xz(*p) for p in q], lo)); a_ = (cu - 2.05, cu + 1.35); g = ground(f, cu - R, cu + R, cv - R, cv + R); y = max(y, g[1] + .06)
    T("FLAG", [f.p(u, y, v) for u, v in q], WHITE, UP, f.R[0]); PAVED.append([f.xz(*p) for p in q])
    for A, B in zip(q, q[1:] + q[:1]): skin("CONC", [f.p(A[0], b, A[1]), f.p(B[0], b, B[1]), f.p(B[0], y, B[1]), f.p(A[0], y, A[1])], WHITE, f.d((A[0] + B[0]) / 2 - cu, 0, (A[1] + B[1]) / 2 - cv))
    blk("FLAG", f, a_[0], a_[1], v0 + .06, cv - R * .88, found(f, a_[0], a_[1], v0, cv - R * .88, "patio neck"), y - .004); mk("FLOOR", f, a_[0], a_[1], v0, cv - R * .88, y - .4, y)
    for k in range(6): h = R * math.cos((k - 2.5) * .42); s = R * .333; mk("FLOOR", f, cu - h * .97, cu + h * .97, cv - R + k * s, cv - R + (k + 1) * s, y - .4, y)
    blk("FLAG", f, cu - 2.2, cu + 2.2, v0 + .06, v0 + 1.75, found(f, cu - 2.2, cu + 2.2, v0, v0 + 1.75, "canopy floor"), y - .008); mk("FLOOR", f, cu - 2.2, cu + 2.2, v0, v0 + 1.75, y - .4, y)
    for s in (-1, 1):                                  # wing walls, 24 to 66 degrees either side of the steps
        K = 7; A0, A1 = math.radians(28), math.radians(82)
        for k in range(K):
            t0, t1 = [math.pi / 2 + s * (A0 + (A1 - A0) * (k + e) / K) for e in (0, 1)]; m = (t0 + t1) / 2; r = R - .22; L = 2 * r * math.sin(abs(t1 - t0) / 2) + .09; c = f.at(cu + r * math.cos(m), cv + r * math.sin(m), math.pi / 2 - m); blk("CONC", c, -L / 2, L / 2, -.2, .2, y - .02, y + .48, srgb(214, 210, 200)); blk("GRANITE", c, -L / 2, L / 2, -.25, .25, y + .48, y + .57, GRAN, ""); mk("BOX", c, -L / 2, L / 2, -.22, .22, y - .3, y + .56)
        for a in (A0 - .09, A1 + .09): c = f.at(cu + (R - .22) * math.cos(math.pi / 2 + s * a), cv + (R - .22) * math.sin(math.pi / 2 + s * a), -s * a); blk("BASALT", c, -.3, .3, -.3, .3, y - .03, y + .7, BASC); taper("GRANITE", c, (-.35, .35, -.35, .35), (-.2, .2, -.2, .2), y + .7, y + .84, GRAN); mk("BOX", c, -.3, .3, -.3, .3, y - .3, y + .84)
    end = f.at(cu, cv + R + .5); g0 = dem(end.x, end.z); n = max(2, math.ceil((y - g0) / .165)); w2 = R * math.sin(math.radians(20))
    for k in range(n - 1): h = y - (y - g0) * (k + 1) / n; v = cv + R - .25 + .36 * k; blk("CONC", f, cu - w2, cu + w2, v, v + .38, found(f, cu - w2, cu + w2, v, v + .38, "patio step"), h, srgb(224, 220, 210)); mk("FLOOR", f, cu - w2, cu + w2, v, v + .38, h - .3, h)
    bench(f.at(cu - 1.5, cv + 1.0, 2.4), y); bench(f.at(cu + 1.7, cv + .8, -2.3), y)
    # stone drinking fountain beside the neck
    c = f.at(cu - 2.75, v0 + 2.5); b = found(c, -.22, .22, -.22, .22, "fountain"); g1 = ground(c, -.3, .3, -.3, .3)[1]; taper("BASALT", c, (-.24, .24, -.24, .24), (-.17, .17, -.17, .17), b, g1 + .86, BASC); cyl("GRANITE", c.p(0, g1 + .86, 0), c.p(0, g1 + 1.0, 0), .19, .27, 10, GRAN); cyl("BRONZE", c.p(0, g1 + 1.0, 0), c.p(0, g1 + 1.07, 0), .03, .05, 6, BRASS); mk("PROP", c, -.27, .27, -.27, .27, g1, g1 + 1.02)
    for k in range(3): x, z = -293.15 + k * 1.15, -1286.35 + k * -.26; g1 = dem(x, z); c = Fr(x, z); cyl("PAINT", (x, found(c, -.08, .08, -.08, .08, "bollard"), z), (x, g1 + .92, z), .075, .075, 8, DGREEN); tube("PAINT", [(x, g1 + .74, z), (x, g1 + .82, z)], .079, 8, CREAM); mark("BOLLARD", (x, g1, z), AXES, (.16, .92, .16))


# ------------------------------------------------------------------------------------------------ park entrances, lake terrace, pergola


def entrance(name, gate, half, wings, sign, apron=None, date=True, tufts=()):
    """Two lantern pillars, stepped basalt wings with end piers, a carved sign."""
    part(name)
    for s in (-1, 1): pillar(gate.at(s * half, 0), .94, 2.15, plaque="DATE" if date else None)
    for a, b, h in wings:
        L = math.hypot(b[0] - a[0], b[1] - a[1]); w = Fr(*a, toward(a, b)); low_wall(w, 0, L, h)
        for u in (-.28, L + .28): pillar(w.at(u, 0), .56, h + .34, lamp=False, proud=1)
        planting(w, .3, L - .3, .55, round(L / 1.2), "FERN", (.4, .7), (.8, 1.2)); planting(w, .3, L - .3, -.55, round(L / 1.6), "TUFT", (.3, .5), (.6, .9))
    park_sign(sign)
    if apron: u0, u1, v0, v1 = apron; drape(gate, u0, u1, v0, v1); blk_row(gate, u0, u1, v0 - .12 if v0 < -.5 else v1 + .12, .7)


TE = Fr(-287.0, -1185.2, .3217)                        # lake terrace: u along the shore path, +v to the water


def terrace():
    part("LakeTerrace"); f = TE; u0, u1, v0, v1 = -7.6, 8.2, 1.55, 4.0; y = ground(f, u0, u1, v0, v0 + .1)[1] + .07; pad(f, u0, u1, v0, v1, y, label="terrace"); n = 3
    for a, b in ((u0, -2.7), (3.3, u1)):               # stone seat walls either side of an iron-railed bay
        L = b - a; m = max(1, round(L / .78)); blk("BASALT", f, a, b, v1 - .42, v1, found(f, a, b, v1 - .42, v1, "parapet"), y + .46, BASC); [blk("GRANITE", f, a + L * k / m + .006, a + L * (k + 1) / m - .006, v1 - .48, v1 + .05, y + .46, y + .56, tint(GRAN2, RNG.uniform(.9, 1.08)), "") for k in range(m)]; rubble(f.wall((a, v1), (b, v1)), .05, L - .05, y - .9, y + .42, 9); rubble(f.wall((b, v1 - .42), (a, v1 - .42)), .05, L - .05, y + .04, y + .42, 5); mk("BOX", f, a, b, v1 - .45, v1 + .02, y - 1.0, y + .56)
    for u in (-2.7, 3.3): pillar(f.at(u, v1 - .22), .62, 1.15, proud=3)
    for a, b in ((-2.38, -.0), (.6, 2.98), (-.0, .6)): C("RAIL", [f.p(a, y + .1, v1 - .2), f.p(b, y + .1, v1 - .2), f.p(b, y + .98, v1 - .2), f.p(a, y + .98, v1 - .2)], sub=(0, 0, (b - a) / 2.4, 1))
    for h, k in ((.98, .055), (.1, .04)): beam("IRON", f.p(-2.38, y + h, v1 - .2), f.p(2.98, y + h, v1 - .2), k, k, IRONC)
    for u in (0, .6): beam("IRON", f.p(u, y - .05, v1 - .2), f.p(u, y + 1.06, v1 - .2), .05, .05, IRONC); ball("IRON", f.p(u, y + 1.1, v1 - .2), .05, IRONC, 6)
    mk("BOX", f, -2.38, 2.98, v1 - .24, v1 - .16, y, y + 1.0)
    for u in (u0 + .22, u1 - .22): blk("BASALT", f, u - .22, u + .22, v0, v1 - .42, found(f, u - .22, u + .22, v0, v1 - .42, "terrace end"), y + .46, BASC); [blk("GRANITE", f, u - .27, u + .27, v0 + k * .66 + .005, v0 + (k + 1) * .66 - .005, y + .46, y + .56, tint(GRAN2, RNG.uniform(.9, 1.08)), "") for k in range(3)]; mk("BOX", f, u - .24, u + .24, v0, v1 - .42, y - .8, y + .56)
    for u in (-5.2, 5.7): bench(f.at(u, v0 + .95), y)
    c = f.at(.3, v1 - .75); [beam("CEDAR", c.p(s * .5, y, 0), c.p(s * .5, y + .92, 0), .09, .09, FIR) for s in (-1, 1)]; R = c.R; t = (0.0, math.cos(.9), 0.0); U_ = comb((0, 0, 0), (math.cos(.9), UP), (-math.sin(.9), sc(R[2], -1))); U_ = unit(comb((0, 0, 0), (.62, UP), (.78, R[2]))); O_ = c.p(0, y + 1.0, 0); plate("LAKE", [(-.72, -.34), (.72, -.34), (.72, .34), (-.72, .34)], O_, R[0], U_, .05, ("CEDAR", FIR), True); mk("PROP", c, -.72, .72, -.2, .2, y, y + 1.15)
    planting(f, u0 + .3, u1 - .3, v1 + .12, 12, "FERN", (.4, .7), (.7, 1.0))


PG = TE.at(-3.0, -4.35)


def pergola():
    """Timber pergola and picnic shelter on the lawn side of the path: eight posts on basalt feet, a shingled centre, vines at both ends."""
    part("Pergola"); f = PG; L, D = 4.6, 1.75; y = ground(f, -L - .5, L + .5, -D - .45, D + .45)[1] + .06; pad(f, -L - .5, L + .5, -D - .45, D + .45, y, label="pergola floor"); top = y + 2.55
    for s in (-1, 1): steps(f.at(-3.1, s * (D + .45), 0 if s > 0 else math.pi), 1.7, y, "pergola step"); steps(f.at(s * (L + .5), .2, s * math.pi / 2), 1.5, y, "pergola step")
    for u in (-L + .2, -1.65, 1.65, L - .2):
        for v in (-D, D):
            r = (u - .22, u + .22, v - .22, v + .22); b = found(f, *r, "pergola foot"); taper("BASALT", f, r, grow(r, -.03), b, y + .72, BASC, False); blk("GRANITE", f, *grow(r, .03), y + .72, y + .80, GRAN2, ""); blk("CEDAR", f, u - .1, u + .1, v - .1, v + .1, y + .8, top, GREYWOOD, "bt"); mk("BOX", f, *r, y, top)
            for s in (-1, 1):
                if abs(u + s) < L: beam("CEDAR", f.p(u + s * .08, top - .72, v), f.p(u + s * .72, top - .02, v), .09, .11, GREYWOOD)
            beam("CEDAR", f.p(u, top - .62, v * .96), f.p(u, top - .02, v * .96 - math.copysign(.62, v)), .09, .11, GREYWOOD)
    for v in (-D, D):
        for k in (-.13, .13): blk("CEDAR", f, -L - .45, L + .45, v + k - .035, v + k + .035, top, top + .2, CEDAR, "")
    n = 15
    for k in range(n):
        u = -L - .2 + (2 * L + .4) * k / (n - 1)
        if abs(u) < 1.9: continue
        blk("CEDAR", f, u - .035, u + .035, -D - .5, D + .5, top + .2, top + .34, CEDAR, "")
        for s in (-1, 1): a, b = s * (D + .5), s * (D + .72); skin("CEDAR", [f.p(u - .035, top + .2, a), f.p(u - .035, top + .34, a), f.p(u - .035, top + .34, b)], CEDAR, f.d(-1, 0, 0)); skin("CEDAR", [f.p(u + .035, top + .2, a), f.p(u + .035, top + .34, a), f.p(u + .035, top + .34, b)], CEDAR, f.d(1, 0, 0)); skin("CEDAR", [f.p(u - .035, top + .34, a), f.p(u + .035, top + .34, a), f.p(u + .035, top + .34, b), f.p(u - .035, top + .34, b)], CEDAR, UP); skin("CEDAR", [f.p(u - .035, top + .2, a), f.p(u + .035, top + .2, a), f.p(u + .035, top + .34, b), f.p(u - .035, top + .34, b)], CEDAR, (0, -1, 0))
    for s in (-1, 1):
        for k in range(6): v = -D - .1 + (2 * D + .2) * k / 5; blk("CEDAR", f, *sorted((s * 1.98, s * (L + .4))), v - .022, v + .022, top + .34, top + .39, FIR, "")
    e, h, x = D + .62, 1.25, 1.95                      # shingled gable over the picnic tables
    for s in (-1, 1): roof([f.p(-x, top + .2, s * e), f.p(x, top + .2, s * e), f.p(x, top + .2 + h, 0), f.p(-x, top + .2 + h, 0)], trim=FIR)
    for u in (-1.65, 0, 1.65): [beam("CEDAR", f.p(u, top + .04, s * (e - .06)), f.p(u, top + .04 + h, 0), .07, .13, CEDAR, True) for s in (-1, 1)]; beam("CEDAR", f.p(u, top + .1, -D), f.p(u, top + .1, D), .09, .16, CEDAR, True); beam("CEDAR", f.p(u, top + .1, 0), f.p(u, top + h, 0), .09, .09, CEDAR)
    beam("CEDAR", f.p(-x - .05, top + .23 + h, 0), f.p(x + .05, top + .23 + h, 0), .2, .07, tint(SHAKE, .8), True)
    for u in (-.0,): cyl("IRON", f.p(u, top + .05, 0), f.p(u, top - .25, 0), .012, .012, 4, IRONC, False); lantern(f, u, top - .62, 0, 1.1)
    picnic_table(f.at(-.0, 0), y); picnic_table(f.at(-3.1, .1, .12), y); bench(f.at(3.05, -.95), y); bench(f.at(3.05, 1.0, math.pi), y)
    w = f.wall((-1.2, D + .16), (1.2, D + .16)); w.b("CEDAR", 0, 2.4, top - .5, top - .08, -.02, .03, FIR, bottom=True, back=True); S("PICNIC", w.r(.04, 2.36, top - .48, top - .1, .035))
    for s in (-1, 1):                                  # climbing roses and wisteria
        for k in range(8): u = s * RNG.uniform(2.1, L + .3); v = RNG.uniform(-D, D); a, b = RNG.uniform(.8, 1.3), RNG.uniform(.6, .95); g = top + .41 + RNG.uniform(0, .05); C(RNG.choice(("VINE", "VINE2")), [f.p(u - a, g, v + b), f.p(u + a, g + .04, v + b), f.p(u + a, g, v - b), f.p(u - a, g + .05, v - b)], tint(WHITE, RNG.uniform(.85, 1.05)))
        for k in range(9): u = s * RNG.uniform(2.1, L + .3); v = RNG.choice((-1, 1)) * (D + RNG.uniform(.12, .4)); a, b = RNG.uniform(.5, .9), RNG.uniform(.45, .85); g = top + .34; C(RNG.choice(("VINE", "VINE2")), [f.p(u - a, g - b, v), f.p(u + a, g - b, v + .1), f.p(u + a, g + .06, v), f.p(u - a, g + .06, v - .06)], tint(WHITE, RNG.uniform(.85, 1.05)))
        for v in (-D, D): u = s * (L - .2); [C("VINE", [f.p(u + .24 * math.cos(t), y + .5, v + .24 * math.sin(t)), f.p(u - .24 * math.cos(t), y + .5, v - .24 * math.sin(t)), f.p(u - .28 * math.cos(t), top + .1, v - .28 * math.sin(t)), f.p(u + .28 * math.cos(t), top + .1, v + .28 * math.sin(t))], sub=(.3, 0, .55, 1)) for t in (.4, 1.97)]
    planting(f, -L, L, -D - .75, 9, "FERN", (.4, .7), (.7, 1.1))


def laurelhurst():
    info = station()
    a = (-68.45, -1338.15)                             # across the corner path of SE 39th and Ankeny
    gate = Fr(*a, toward((0, 0), (.81, .585))); entrance("Entrance_39th_Ankeny", gate, 2.35, [((-66.75, -1329.9), (-66.75, -1320.0), .66), ((-72.6, -1338.55), (-80.6, -1338.05), .66)], Fr(-74.6, -1336.3, math.pi * .93))
    gate = Fr(-70.6, -975.9, toward((0, 0), (.7071, -.7071))); entrance("Entrance_39th_Stark", gate, 2.35, [((-67.25, -979.6), (-67.25, -990.0), .62), ((-74.2, -972.45), (-84.4, -972.45), .62)], Fr(-73.3, -978.4, .7854), (-1.85, 1.85, -2.2, 1.6))
    gate = Fr(-646.0, -1082.9); entrance("Entrance_33rd_Oak", gate, 2.45, [((-638.8, -1081.9), (-629.0, -1081.9), .62)], Fr(-641.0 - 5.0, -1086.3, .05), (-1.95, 1.95, -1.9, .7))
    terrace(); pergola(); return info


# ------------------------------------------------------------------------------------------------ Lone Fir: ironwork and fences


def iron_bay(f, u0, u1, y, h=1.25, real=False, v=0.0):
    """Rails and spear-headed pickets between two posts: real bars near the gates, an alpha sheet elsewhere."""
    for a in (.12, h - .2)[0 if real else 1:]: beam("IRON", f.p(u0, y + a, v), f.p(u1, y + a, v), .035, .045, IRONC)
    if real:
        n = max(2, round((u1 - u0) / .135))
        for k in range(1, n): u = u0 + (u1 - u0) * k / n; t = h + (.09 if k % 2 else 0); cyl("IRON", f.p(u, y + .03, v), f.p(u, y + t - .1, v), .0105, .0105, 3, IRONC, False); cyl("IRON", f.p(u, y + t - .1, v), f.p(u, y + t, v), .024, .002, 3, IRONC, False)
    else: C("RAIL", [f.p(u0, y, v), f.p(u1, y, v), f.p(u1, y + h + .1, v), f.p(u0, y + h + .1, v)], sub=(0, 0, 1, 1))


def iron_post(f, u, y, h=1.45, v=0.0): beam("IRON", f.p(u, y - .08, v), f.p(u, y + h, v), .06, .06, IRONC); pyramid("IRON", f, (u - .05, u + .05, v - .05, v + .05), y + h, .11, IRONC)


def fence(a, b, real=0, pier=3, first=True):
    """Knee wall in basalt with a brick course, iron bays of 2.4 m, a brick pier every few bays."""
    L = math.hypot(b[0] - a[0], b[1] - a[1]); f = Fr(*a, toward(a, b)); n = max(1, round(L / 2.4)); s = L / n; tops = low_wall(f, 0, L, .46, .36, step=s, proud=0, cope="BRICK", ccol=REDB, label="fence wall", cs=2.5)
    for k in range(n): iron_bay(f, k * s + .03, (k + 1) * s - .03, tops[k] + .01, real=k < real); mk("BOX", f, k * s, (k + 1) * s, -.04, .04, tops[k], tops[k] + 1.3)
    for k in range(n + 1):
        y = max(tops[max(k - 1, 0)], tops[min(k, n - 1)])
        if k == 0 and not first: continue
        if k % pier == 0 or k == n: pillar(f.at(k * s, 0), .5, 1.95, "BRICK", REDB, lamp=False, proud=0, finial=k in (0, n))
        else: iron_post(f, k * s, y)


def gate(name, f, half, stone, col, brass, side=(1, 1)):
    """Carriage gate: two piers, an iron arch with the banner and scrollwork, leaves folded open along the drive, fixed side panels. +v faces the street."""
    part(name); w = 1.0; tops = [pillar(f.at(s * (half + w / 2 + .06), 0), w, 3.25, stone, col, lamp=True, proud=2, plaque="BRASS" if brass else "SEAL") for s in (-1, 1)]; y = max(tops) - .5; R = half + .1; g = ground(f, -half, half, -.5, .5)[1]
    arc = lambda r, h, n=14: [f.p(-r * math.cos(math.pi * k / n), y + h * math.sin(math.pi * k / n), 0) for k in range(n + 1)]; n, lo, hi = 14, 2, 12; A = arc(R, 1.45); B = []
    for k in range(n + 1): t = math.pi * k / n; e = unit((-math.cos(t) / R, math.sin(t) / 1.45, 0)); B.append(add(A[k], f.d(.58 * e[0], .58 * e[1], 0)))      # even width along the whole arch
    for P, r in ((A, .04), (B[lo:hi + 1], .035)): tube("IRON", P, r, 4, IRONC)
    for k in range(lo, hi):                            # the banner follows the arch, lettered on both faces
        p, q, r, s = A[k], A[k + 1], B[k + 1], B[k]; m = lambda a, b, t: comb(a, (t, sub(b, a))); p, s = m(p, s, .1), m(p, s, .9); q, r = m(q, r, .1), m(q, r, .9); o = f.d(0, 0, .03)
        S("ARCH", [add(p, o), add(q, o), add(r, o), add(s, o)], sub=((k - lo) / (hi - lo), 0, (k + 1 - lo) / (hi - lo), 1)); S("ARCH", [sub(q, o), sub(p, o), sub(s, o), sub(r, o)], sub=(1 - (k + 1 - lo) / (hi - lo), 0, 1 - (k - lo) / (hi - lo), 1))
    for k in (lo, hi): beam("IRON", A[k], B[k], .05, .05, IRONC)
    for s in (-1, 1): C("OVER", [f.p(-R if s < 0 else R - 1.9, y + .02, 0), f.p(-R + 1.9 if s < 0 else R, y + .02, 0), f.p(-R + 1.9 if s < 0 else R, y + .62, 0), f.p(-R if s < 0 else R - 1.9, y + .62, 0)], sub=(0, 0, 1, 1) if s < 0 else (1, 0, 0, 1))
    c = f.p(0, y + 2.05 + .42, 0); plate("EST", [(-.72, -.3), (.72, -.3), (.72, .14), (.4, .3), (0, .38), (-.4, .3), (-.72, .14)], c, f.R[0], UP, .05, ("IRON", IRONC)); ball("IRON", f.p(0, y + 2.95, 0), .09, IRONC, 6); [cyl("IRON", f.p(s * .55, y + 1.98, 0), f.p(s * .55, y + 2.2, 0), .02, .02, 5, IRONC, False) for s in (-1, 1)]
    cyl("IRON", f.p(0, y + 1.45, 0), f.p(0, y + 1.1, 0), .012, .012, 4, IRONC, False); lantern(f, 0, y + .72, 0, 1.1)
    for s in (-1, 1):                                  # leaves, opened inward past the piers
        L = half - .15; rise = lambda u: 1.55 + .55 * math.sin(math.pi / 2 * u / L)
        h = Fr(*f.xz(s * (half - .03), -.45), f.t + math.pi / 2); gy = ground(h, 0, L, -.1, .1)[1] + .09; m = 13
        beam("IRON", h.p(0, gy, 0), h.p(L, gy, 0), .045, .06, IRONC, True); beam("IRON", h.p(0, gy + .5, 0), h.p(L, gy + .5, 0), .035, .045, IRONC)
        for u in (0, L): beam("IRON", h.p(u, gy - .03, 0), h.p(u, gy + rise(L - u) + .12, 0), .06, .06, IRONC)
        tube("IRON", [h.p(L * k / 8, gy + rise(L - L * k / 8), 0) for k in range(9)], .026, 5, IRONC)
        for k in range(1, m): u = L * k / m; t = gy + rise(L - u); cyl("IRON", h.p(u, gy, 0), h.p(u, t, 0), .012, .012, 3, IRONC, False); pyramid("IRON", h, (u - .024, u + .024, -.024, .024), t, .15, IRONC)
        C("LEAF", [h.p(0, gy + .5, .02), h.p(L, gy + .5, .02), h.p(L, gy + 1.5, .02), h.p(0, gy + 1.5, .02)]); mk("BOX", h, 0, L, -.04, .04, gy - .05, gy + 1.9)
    for s, on in zip((-1, 1), side):
        if not on: continue
        a, b = half + w + .2, half + w + 2.0; e = f.at(s * (b + .28), 0); pillar(e, .5, 2.0, stone, col, lamp=False, proud=1, finial=True); u0, u1 = sorted((s * a, s * b)); gy = ground(f, u0, u1, -.1, .1)[1]; blk("BASALT", f, u0 - .1, u1 + .1, -.18, .18, found(f, u0 - .1, u1 + .1, -.18, .18, "gate side wall"), gy + .4, BASC); blk("GRANITE", f, u0 - .1, u1 + .1, -.22, .22, gy + .4, gy + .48, GRAN2, ""); iron_bay(f, u0, u1, gy + .49, 1.3); mk("BOX", f, u0, u1, -.18, .18, gy - .3, gy + 1.8)


# ------------------------------------------------------------------------------------------------ Soldiers' Memorial


def memorial():
    """Granite pedestal, 17 ft 7 in on three 12 in steps, with a 6 ft 4 in skirmisher holding a flag."""
    part("SoldiersMemorial"); f = Fr(-1571.0, -855.3); g = ground(f, -3.6, 3.6, -3.6, 3.6)[1]; q = [(3.5 * math.cos(math.pi * k / 12), 3.5 * math.sin(math.pi * k / 12)) for k in range(24)]; lo = min(dem(*f.xz(*p)) for p in q); FOUND.append(("memorial walk", [f.xz(*p) for p in q], lo)); y = g + .06
    T("FLAG", [f.p(u, y, v) for u, v in q], WHITE, UP); [skin("GRANITE", [f.p(a[0], lo - BURY, a[1]), f.p(b[0], lo - BURY, b[1]), f.p(b[0], y, b[1]), f.p(a[0], y, a[1])], GRAN2, f.d(a[0] + b[0], 0, a[1] + b[1])) for a, b in zip(q, q[1:] + q[:1])]; mk("FLOOR", f, -2.5, 2.5, -2.5, 2.5, y - .4, y); b = found(f, -1.73, 1.73, -1.73, 1.73, "memorial")
    for t in (0, math.pi): e = f.at(3.36 * math.sin(t), 3.36 * math.cos(t), t); steps(e, 1.7, y, "memorial step")
    for k, r in enumerate((1.727, 1.42, 1.115)): blk("GRANITE", f, -r, r, -r, r, b if k == 0 else y + .305 * k, y + .305 * (k + 1), tint(GRAN, .94 + .03 * k)); mk("FLOOR", f, -r, r, -r, r, y + .305 * k - .05, y + .305 * (k + 1))
    Y = y + .915; W = [f.wall(a, b) for a, b in (((-1, 1), (1, 1)), ((1, 1), (1, -1)), ((1, -1), (-1, -1)), ((-1, -1), (-1, 1)))]; S("ERECT", f.wall((-1.115, 1.115), (1.115, 1.115)).r(.1, 2.13, Y - .28, Y - .03, .006))
    side = lambda r: [f.wall((-r, r), (r, r)), f.wall((r, r), (r, -r)), f.wall((r, -r), (-r, -r)), f.wall((-r, -r), (-r, r))]; sq = lambda r: (-r, r, -r, r)
    taper("GRANITE", f, sq(.88), sq(.80), Y, Y + .22, GRAN2, False); blk("GRANITE", f, *sq(.76), Y + .2, Y + 1.42, GRAN, "bt")
    for w, t in zip(side(.76), ("W_CIV", "W_SPA", "W_IND", "W_MEX")): w.b("BRONZE", .2, 1.32, Y + .42, Y + 1.0, 0, .035, BRONZE); S(t, w.r(.22, 1.30, Y + .44, Y + .98, .042)); w.b("GRANITE", .1, 1.42, Y + 1.12, Y + 1.2, 0, .04, GRAN2, bottom=True)
    taper("GRANITE", f, sq(.80), sq(.90), Y + 1.42, Y + 1.56, GRAN2, False); blk("GRANITE", f, *sq(.92), Y + 1.56, Y + 1.68, GRAN, ""); taper("GRANITE", f, sq(.80), sq(.66), Y + 1.68, Y + 1.86, GRAN2); blk("GRANITE", f, *sq(.56), Y + 1.84, Y + 3.42, GRAN, "bt")
    for x in (-1, 1):
        for z in (-1, 1): c = f.at(x * .56, z * .56); tube("CONC", [c.p(0, Y + 1.86 + a, 0) for a in (0, .10, 1.32, 1.46)], [.145, .10, .088, .15], 7, GRAN); blk("GRANITE", c, -.16, .16, -.16, .16, Y + 3.3, Y + 3.42, GRAN2, "")
    for w in side(.56): w.b("GRANITE", .2, .92, Y + 2.15, Y + 2.95, 0, .03, tint(GRAN2, .95)); ball("BRONZE", w.p(.56, Y + 2.55, .06), .15, VERDI)
    taper("GRANITE", f, sq(.66), sq(.80), Y + 3.42, Y + 3.60, GRAN2, False); blk("GRANITE", f, *sq(.82), Y + 3.60, Y + 3.74, GRAN, ""); taper("GRANITE", f, sq(.74), sq(.52), Y + 3.74, Y + 3.98, GRAN2)
    blk("GRANITE", f, *sq(.47), Y + 3.98, y + 5.36, GRAN); soldier(f, y + 5.36); mk("BOX", f, *sq(.9), Y, Y + 1.7); mk("BOX", f, *sq(.7), Y + 1.7, y + 5.36); mk("POLE", f, -.3, .3, -.3, .3, y + 4.96, y + 6.1); return y + 5.36


def soldier(f, y):
    """Skirmish-line infantryman, 1.93 m from boots to cap, the staff in his right hand. Faces +v."""
    c = VERDI; P = lambda u, h, v: f.p(u, y + .07 + h, v); blk("BRONZE", f, -.4, .4, -.36, .36, y, y + .07, c)
    for s, k in ((-1, .10), (1, -.06)): tube("BRONZE", [P(s * .13, .02, k), P(s * .125, .25, k), P(s * .12, .50, k * .8 + .03), P(s * .10, .92, 0)], [.062, .066, .078, .105], 7, c); tube("BRONZE", [P(s * .13, .045, k - .07), P(s * .14, .05, k + .08), P(s * .15, .035, k + .19)], [.05, .06, .035], 6, tint(c, .8), True)
    tube("BRONZE", [P(0, h, v) for h, v in ((.70, 0), (.86, 0), (1.0, 0), (1.06, .01), (1.25, .02), (1.42, .015), (1.52, 0), (1.57, 0))], [.235, .215, .165, .165, .195, .205, .13, .06], 8, c); tube("BRONZE", [P(0, 1.0, 0), P(0, 1.055, 0)], .178, 10, tint(c, .7)); box("BRONZE", P(0, 1.03, .18), (.07, .05, .02), BRASS, f.R, "")
    tube("BRONZE", [P(0, h, v) for h, v in ((1.54, 0), (1.60, .01), (1.66, .02), (1.73, .02), (1.80, .01))], [.055, .066, .088, .092, .088], 8, c); tube("BRONZE", [P(0, 1.76, .01), P(0, 1.84, .03), P(0, 1.86, .035)], [.102, .088, .02], 8, tint(c, .75)); box("BRONZE", P(0, 1.765, .12), (.13, .012, .09), tint(c, .7), f.R, "")
    tube("BRONZE", [P(-.20, 1.45, 0), P(-.28, 1.24, .03), P(-.22, 1.04, .17)], [.072, .06, .043], 6, c); ball("BRONZE", P(-.20, 1.02, .2), .05, c, 6); tube("BRONZE", [P(.20, 1.45, 0), P(.33, 1.27, .08), P(.34, 1.36, .25)], [.072, .06, .043], 6, c); ball("BRONZE", P(.34, 1.39, .28), .055, c, 6); box("BRONZE", P(-.2, .86, -.1), (.12, .2, .16), tint(c, .8), f.R, "")
    cyl("BRONZE", P(.35, .0, .32), P(.33, 2.55, .26), .019, .016, 6, tint(c, .9)); cyl("BRONZE", P(.33, 2.55, .26), P(.33, 2.72, .255), .035, .002, 4, c)
    nu, nv = 6, 4; top = 2.48; q = lambda i, j: P(.33 - .10 * i * (1 - .05 * j), top - .25 * j - .055 * i - .012 * i * j, .26 - .07 * i + .065 * math.sin(i * 1.35 + j * .5)); V_ = [q(i, j) for j in range(nv + 1) for i in range(nu + 1)]; F_ = [(j * (nu + 1) + i, j * (nu + 1) + i + 1, (j + 1) * (nu + 1) + i + 1, (j + 1) * (nu + 1) + i) for j in range(nv) for i in range(nu)]; y0, y1 = ROWS["BRONZE"]; U_ = [(i * .01, 1 - (y0 + 8 + 6 * j) / N) for j in range(nv + 1) for i in range(nu + 1)]
    emit("TimberRoof", V_, U_, tint(c, 1.05), F_, True); emit("TimberRoof", V_, U_, tint(c, .9), [t[::-1] for t in F_], True)


# ------------------------------------------------------------------------------------------------ vaults


def macleay():
    """Macleay Mausoleum, 1877: ashlar sandstone, steep cross gable in standing-seam metal, diagonal corner piers, cross finials, 50 ft to the top."""
    part("MacleayMausoleum"); ring = FOOT["1S1E02-101-B1"]; x0, x1, z0, z1 = -1591.52, -1586.51, -786.77, -781.77; f = Fr((x0 + x1) / 2, (z0 + z1) / 2); a = (x1 - x0) / 2; g = ground(f, -a - 1.7, a, -a, a)[1]; b = found(f, -a, a, -a, a, "mausoleum"); E_, RY = g + 6.35, g + 12.35; r = a + .22; sl = (RY - E_) / a
    taper("ASHLAR", f, grow((-a, a, -a, a), .14), grow((-a, a, -a, a), .14), b, g + .62, tint(SANDST, .9), False); taper("ASHLAR", f, grow((-a, a, -a, a), .14), (-a, a, -a, a), g + .62, g + .76, tint(SANDST, .8), False); mk("BOX", f, -a, a, -a, a, g - .8, RY - 1.5)
    W = [f.wall(p, q) for p, q in (((-a, a), (a, a)), ((a, a), (a, -a)), ((a, -a), (-a, -a)), ((-a, -a), (-a, a)))]; L = 2 * a
    for k, w in enumerate(W):                          # 0 south, 1 east, 2 north, 3 west
        skin("ASHLAR", [w.p(0, g + .7, 0), w.p(L, g + .7, 0), w.p(L, E_, 0), w.p(a, RY - .1, 0), w.p(0, E_, 0)], SANDST, w.n)
        if k != 3: w.b("ASHLAR", .3, L - .3, g + 2.0, g + 2.13, 0, .09, tint(SANDST, .86), bottom=True)
        if k in (0, 2):
            arched(w, "LANCET", a, .78, g + 2.45, g + 4.9, 1.5, .02, 4); moulding(w, a, .78, g + 2.45, g + 4.9, 1.5, .2, 0, .14, "ASHLAR", tint(SANDST, .9), 4); w.b("ASHLAR", a - 1.06, a + 1.06, g + 2.3, g + 2.45, 0, .2, tint(SANDST, .84), bottom=True)
            for s in (-1, 1): w.b("ASHLAR", a + s * 1.08 - .09, a + s * 1.08 + .09, g + 4.72, g + 4.92, 0, .2, tint(SANDST, .82), bottom=True)
            w.b("ASHLAR", a - .05, a + .05, g + 2.45, g + 6.1, .02, .09, tint(SANDST, .9))
        if k == 1: w.b("GRANITE", a - 1.0, a + 1.0, b, g + .3, .14, .62, GRAN2); arched(w, "GOTHDOOR", a, .7, g + .74, g + 2.75, 1.25, .02, 4); moulding(w, a, .7, g + .74, g + 2.75, 1.25, .22, 0, .2, "ASHLAR", tint(SANDST, .9), 4); arched(w, "LANCET", a, .5, g + 5.0, g + 6.1, .95, .02, 4); moulding(w, a, .5, g + 5.0, g + 6.1, .95, .15, 0, .1, "ASHLAR", tint(SANDST, .9), 4)
        if k == 3: arched(w, "LANCET", a, .62, g + 5.15, g + 6.5, 1.2, .02, 4); moulding(w, a, .62, g + 5.15, g + 6.5, 1.2, .17, 0, .12, "ASHLAR", tint(SANDST, .9), 4)
        c = w.p(a, g + 8.9, .03); E("dusk", [comb(c, (.26 * math.cos(t), w.u), (.26 * math.sin(t), UP)) for t in (i * math.pi / 4 for i in range(8))], w.n); tube("CONC", [comb(c, (.33 * math.cos(t), w.u), (.33 * math.sin(t), UP)) for t in (i * math.pi / 4 for i in range(9))], .07, 3, tint(SANDST, .88))
        for s in (-1, 1): p, q = w.p(a + s * (a + .16), E_ - .16 * sl + .12, .10), w.p(a, RY + .08, .10); beam("ASHLAR", p, q, .34, .22, tint(SANDST, .93), True); [beam("ASHLAR", add(comb(p, (t, sub(q, p))), (0, .1, 0)), add(comb(p, (t, sub(q, p))), comb((0, .30, 0), (s * .06, w.u))), .1, .12, tint(SANDST, .88)) for t in (.32, .66)]
        t = w.p(a, RY + .12, .10); q = Fr(t[0], t[2], math.atan2(-w.u[2], w.u[0])); y = RY + .1; blk("ASHLAR", q, -.15, .15, -.15, .15, y, y + .34, tint(SANDST, .9), ""); blk("ASHLAR", q, -.055, .055, -.05, .05, y + .34, y + 1.32, tint(SANDST, .95), ""); blk("ASHLAR", q, -.3, .3, -.05, .05, y + .84, y + .96, tint(SANDST, .95), "")
    for s in (-1, 1):                                  # eight roof planes meeting in four valleys
        for t in (-1, 1):
            e = a + .02; roof([f.p(s * e, E_, t * e), f.p(s * e, RY, 0), f.p(0, RY, 0)], .08, "SEAM", GALV, GALV, "PAINT", CHAR); roof([f.p(s * e, E_, t * e), f.p(0, RY, t * e), f.p(0, RY, 0)], .08, "SEAM", GALV, GALV, "PAINT", CHAR)
    for p, q in (((-a, 0), (a, 0)), ((0, -a), (0, a))): beam("SEAM", f.p(p[0], RY + .03, p[1]), f.p(q[0], RY + .03, q[1]), .16, .10, GALV)
    cyl("PAINT", f.p(0, RY, 0), f.p(0, RY + 1.7, 0), .30, .03, 8, GALV); ball("BRONZE", f.p(0, RY + 1.75, 0), .11, BRASS, 8); y = RY + 1.84; blk("BRONZE", f, -.03, .03, -.03, .03, y, g + 15.24, BRASS, ""); blk("BRONZE", f, -.24, .24, -.03, .03, g + 14.86, g + 14.94, BRASS, "")
    for x in (-1, 1):
        for z in (-1, 1):                              # corner piers set on the diagonal, with truncated pinnacles
            c = f.at(x * (a + .1), z * (a + .1), math.pi / 4); q = lambda k: (-k, k, -k, k); bb = found(c, -.42, .42, -.42, .42, "corner pier"); taper("ASHLAR", c, q(.42), q(.42), bb, g + .8, tint(SANDST, .88), False); taper("ASHLAR", c, q(.42), q(.34), g + .8, g + .95, tint(SANDST, .8), False); taper("ASHLAR", c, q(.34), q(.34), g + .95, g + 4.0, SANDST, False); taper("ASHLAR", c, q(.34), q(.28), g + 4.0, g + 4.25, tint(SANDST, .82)); taper("ASHLAR", c, q(.28), q(.28), g + 4.2, g + 6.7, SANDST, False); blk("ASHLAR", c, *q(.34), g + 6.7, g + 6.86, tint(SANDST, .84), ""); taper("ASHLAR", c, q(.28), q(.10), g + 6.86, g + 8.1, tint(SANDST, .95)); pyramid("ASHLAR", c, q(.13), g + 8.1, .3, tint(SANDST, .9)); mk("BOX", c, *q(.36), g - .5, g + 6.8)
    # west porch over the crypt stair
    p = Fr(-1592.34, -784.085); h = (-.82, .82, -1.70, 1.70); bb = found(p, *h, "west porch"); PY = g + 3.3; w = p.wall((-.82, -1.70), (-.82, 1.70)); L2 = 3.4; taper("ASHLAR", p, grow(h, .1), grow(h, .1), bb, g + .5, tint(SANDST, .9), False); taper("ASHLAR", p, grow(h, .1), h, g + .5, g + .6, tint(SANDST, .8), False); blk("ASHLAR", p, *h, g + .55, PY, SANDST, "bte"); skin("ASHLAR", [w.p(0, PY, 0), w.p(L2, PY, 0), w.p(1.7, PY + 2.3, 0)], SANDST, w.n); mk("BOX", p, *h, g - .6, PY + .8)
    for s in (-1, 1): roof([p.p(-.98, PY - .2, s * 1.86), p.p(.84, PY - .2, s * 1.86), p.p(.84, PY + 2.42, 0), p.p(-.98, PY + 2.42, 0)], .09, "SEAM", GALV, tint(SANDST, .9), "PAINT", CHAR)
    arched(w, None, 1.7, .82, g + .1, g + 2.1, 1.35, .125, 4, sw="black"); moulding(w, 1.7, .82, g + .1, g + 2.1, 1.35, .22, 0, .24, "ASHLAR", tint(SANDST, .88), 4); C("LEAF", w.r(.9, 2.5, g + .12, g + 2.3, .15)); w.b("ASHLAR", .62, 2.78, g + 3.62, g + 4.02, 0, .08, tint(SANDST, .92), bottom=True); S("SCROLL", w.r(.66, 2.74, g + 3.66, g + 3.98, .086))
    # the enclosure seen on the ortho: a low kerb and the iron fence put up in 2003
    en = Fr(-1587.3, -784.2); q = (-6.45, 6.35, -6.7, 6.5)
    for a_, b_, n in (((q[0], q[2]), (q[1], q[2]), 4), ((q[1], q[2]), (q[1], q[3]), 4), ((q[1], q[3]), (q[0], q[3]), 4), ((q[0], q[3]), (q[0], 2.0), 2), ((q[0], -1.9), (q[0], q[2]), 2)):
        A, B = en.xz(*a_), en.xz(*b_); e = Fr(*A, toward(A, B)); D = math.hypot(B[0] - A[0], B[1] - A[1]); s = D / n
        for k in range(n): u0, u1 = k * s, (k + 1) * s; yy = ground(e, u0, u1, -.1, .1)[1]; blk("CONC", e, u0, u1, -.12, .12, found(e, u0, u1, -.12, .12, "enclosure kerb"), yy + .16, GALV); iron_bay(e, u0 + .03, u1 - .03, yy + .16, 1.3); iron_post(e, u0, yy + .16, 1.42); mk("BOX", e, u0, u1, -.06, .06, yy, yy + 1.5)
        iron_post(e, D, ground(e, D - .1, D, -.1, .1)[1] + .16, 1.42)
    return {"ring": ring, "F": g, "top": g + 15.24}


def shed():
    """Brick maintenance shed: medium side gable, one south door, no windows."""
    part("BrickShed"); f = Fr(-1567.0, -786.9); a, b = 1.95, 2.45; g = ground(f, -a, a, -b, b)[1]; bot = found(f, -a - .05, a + .05, -b - .05, b + .05, "shed"); E_, k = g + 2.5, .62; RY = E_ + b * k; F = g + .12
    taper("BASALT", f, grow((-a, a, -b, b), .06), grow((-a, a, -b, b), .06), bot, g + .3, BASC, False); taper("GRANITE", f, grow((-a, a, -b, b), .06), (-a, a, -b, b), g + .3, g + .36, GRAN2, False); w = f.wall((-a, b), (a, b)); D = (1.45, 2.45, F, F + 2.05)
    panels(0, 2 * a, g + .3, E_, [D], lambda p, q, r, s: w.q("BRICK", p, q, r, s, 0, REDB)); [skin("BRICK", [w.p(x, g + .3, 0), w.p(x, g + .3, -.1), w.p(x, D[3], -.1), w.p(x, D[3], 0)], REDB, sc(w.u, s)) for x, s in ((D[0], 1), (D[1], -1))]; skin("BRICK", [w.p(D[0], D[3], 0), w.p(D[1], D[3], 0), w.p(D[1], D[3], -.1), w.p(D[0], D[3], -.1)], REDB, (0, -1, 0)); w.b("BOARD", D[0], D[1], g + .3, D[3], -.16, -.10, DGREEN); w.b("CONC", D[0] - .2, D[1] + .2, D[3], D[3] + .2, 0, .03, GALV, bottom=True)
    for y in (F + .35, F + 1.6): w.b("IRON", D[0] + .03, D[0] + .75, y, y + .06, -.10, -.08, IRONC, bottom=True)
    for v in (F + .25, F + 1.0, F + 1.75): w.b("CEDAR", D[0] + .05, D[1] - .05, v, v + .14, -.10, -.075, tint(DGREEN, 1.2), bottom=True)
    w.b("BRONZE", D[1] - .14, D[1] - .08, F + .95, F + 1.1, -.1, -.03, BRASS, bottom=True); blk("CONC", f, -.65, .65, b + .06, b + .9, found(f, -.65, .65, b, b + .9, "shed step"), F, GALV); mk("FLOOR", f, -.65, .65, b, b + .9, F - .3, F)
    w.b("IRON", 2.9, 3.2, F + 2.02, F + 2.1, 0, .2, IRONC, bottom=True); lantern(Fr(*[w.p(3.05, 0, .16)[i] for i in (0, 2)]), 0, F + 1.66, 0, .9); n = f.wall((a, -b), (-a, -b)); n.q("BRICK", 0, 2 * a, g + .3, E_, 0, REDB)
    for s in (-1, 1):
        q = f.wall((a, b), (a, -b)) if s > 0 else f.wall((-a, -b), (-a, b)); skin("BRICK", [q.p(0, g + .3, 0), q.p(2 * b, g + .3, 0), q.p(2 * b, E_, 0), q.p(b, RY, 0), q.p(0, E_, 0)], REDB, q.n); q.b("CONC", b - .3, b + .3, E_ + .3, E_ + .38, 0, .06, GALV, bottom=True); q.b("IRON", b - .25, b + .25, E_ + .38, E_ + .85, .0, .02, CHAR); [q.b("PAINT", b - .25, b + .25, E_ + .41 + i * .09, E_ + .455 + i * .09, .02, .05, GALV, ends=False, bottom=True) for i in range(5)]
        o = .32; roof([f.p(-a - .3, E_ - o * k + .08, s * (b + o)), f.p(a + .3, E_ - o * k + .08, s * (b + o)), f.p(a + .3, RY + .08, 0), f.p(-a - .3, RY + .08, 0)], .1, trim=DGREEN); [beam("CEDAR", f.p(u, E_ - o * k - .08, s * (b + o - .03)), f.p(u, E_ - .08, s * b), .07, .11, DGREEN, True) for u in (-1.8, -.9, 0, .9, 1.8)]; tube("PAINT", [f.p(u, E_ - o * k, s * (b + o + .05)) for u in (-a - .3, a + .3)], .06, 6, DGREEN)
        cyl("PAINT", f.p(s * (a - .1), g - .2, s * (b + .07)), f.p(s * (a - .1), E_ - .2, s * (b + .07)), .04, .04, 6, DGREEN); beam("PAINT", f.p(s * (a - .1), E_ - .2, s * (b + .07)), f.p(s * (a - .1), E_ - .1, s * (b + o)), .07, .07, DGREEN)
    beam("PAINT", f.p(-a - .3, RY + .1, 0), f.p(a + .3, RY + .1, 0), .2, .08, tint(SHAKE, .75), True); mk("BOX", f, -a, a, -b, b, g - .6, E_ + .6)


def vault(x, z, t, style, name, W=3.3, D=4.0, H=3.0, col=GRAN):
    """Family vault facing +v. style: temple, egyptian, gothic."""
    f = Fr(x, z, t); a, b = W / 2, D / 2; g = ground(f, -a - .3, a + .3, -b - .3, b + .9)[1]; bot = found(f, -a - .2, a + .2, -b - .2, b + .2, "vault"); F = g + .36; r = (-a, a, -b, b); blk("GRANITE", f, *grow(r, .2), bot, F, tint(col, .86))
    for k in range(2): blk("GRANITE", f, -.95, .95, b + .18, b + .2 + .28 * (2 - k), found(f, -.95, .95, b + .2, b + .8, "vault step"), F - .12 * (2 - k), tint(col, .9)); mk("FLOOR", f, -.95, .95, b + .2, b + .2 + .28 * (2 - k), g - .2, F - .12 * (2 - k))
    w = f.wall((-a, b), (a, b)); Y = F + H; back = f.wall((a, -b), (-a, -b)); mk("BOX", f, *grow(r, .1), g - .6, Y + .4)
    if style == "egyptian":
        taper("GRANITE", f, r, grow(r, -.24), F, Y, col, False); tp = grow(r, -.24)
        for k, (y0, y1, g0, g1) in enumerate(((Y, Y + .12, .0, .02), (Y + .12, Y + .26, .02, .10), (Y + .26, Y + .40, .10, .26), (Y + .40, Y + .56, .26, .26))): taper("GRANITE", f, grow(tp, g0), grow(tp, g1), y0, y1, tint(col, .94 - .04 * (k % 2)), k == 3)
        sl = .24 / H; q = lambda u, v, d=.0: w.p(u, F + v, -sl * v + d)
        for s in (-1, 1): skin("GRANITE", [q(a + s * .98, 0, .12), q(a + s * .6, 0, .12), q(a + s * .5, 2.25, .12), q(a + s * .82, 2.25, .12)], tint(col, .92), w.n); skin("GRANITE", [q(a + s * .98, 0, 0), q(a + s * .98, 0, .12), q(a + s * .82, 2.25, .12), q(a + s * .82, 2.25, 0)], tint(col, .85), sc(w.u, s)); skin("GRANITE", [q(a + s * .6, 0, -.02), q(a + s * .6, 0, .12), q(a + s * .5, 2.25, .12), q(a + s * .5, 2.25, -.02)], tint(col, .8), sc(w.u, -s))
        skin("GRANITE", [q(a - .98, 2.25, .14), q(a + .98, 2.25, .14), q(a + 1.02, 2.7, .26), q(a - 1.02, 2.7, .26)], tint(col, .95), w.n); skin("GRANITE", [q(a - .98, 2.25, 0), q(a + .98, 2.25, 0), q(a + .98, 2.25, .14), q(a - .98, 2.25, .14)], tint(col, .8), (0, -1, 0)); skin("GRANITE", [q(a - 1.02, 2.7, 0), q(a + 1.02, 2.7, 0), q(a + 1.02, 2.7, .26), q(a - 1.02, 2.7, .26)], col, UP); [skin("GRANITE", [q(a + s * .98, 2.25, 0), q(a + s * .98, 2.25, .14), q(a + s * 1.02, 2.7, .26), q(a + s * 1.02, 2.7, 0)], tint(col, .85), sc(w.u, s)) for s in (-1, 1)]
        S("BDOOR", [q(a - .6, 0, .02), q(a + .6, 0, .02), q(a + .5, 2.25, .02), q(a - .5, 2.25, .02)]); S(name, [q(a - .8, 2.30, .165), q(a + .8, 2.30, .165), q(a + .84, 2.64, .262), q(a - .84, 2.64, .262)]); ball("BRONZE", q(a, 2.98, .0), .13, VERDI); [skin("BRONZE", [q(a + s * .12, 2.92, .05), q(a + s * .72, 2.98, .05), q(a + s * .66, 3.0, .05), q(a + s * .12, 3.06, .05)] if s > 0 else [q(a - .72, 2.98, .05), q(a - .12, 2.92, .05), q(a - .12, 3.06, .05), q(a - .66, 3.0, .05)], VERDI, w.n) for s in (-1, 1)]
    else:
        g_ = style == "gothic"; stone = "ASHLAR" if g_ else "GRANITE"; blk(stone, f, *r, F, Y, col, "bt"); pitch = 1.5 if g_ else .46; RY = Y + .30 + a * pitch
        for x_ in (-1, 1):                             # corner pilasters, entablature
            for w_, L in ((w, W), (back, W)): u = a + x_ * (a - .17); w_.b(stone, u - .19, u + .19, F, Y, 0, .09, tint(col, .93)); w_.b(stone, u - .24, u + .24, F, F + .22, 0, .14, tint(col, .88)); w_.b(stone, u - .24, u + .24, Y - .18, Y, 0, .15, tint(col, .88), bottom=True)
        blk(stone, f, *grow(r, .16), Y, Y + .2, tint(col, .95), ""); blk(stone, f, *grow(r, .24), Y + .2, Y + .32, tint(col, .88), "")
        for s in (-1, 1): roof([f.p(s * (a + .3), Y + .32, -b - .28), f.p(s * (a + .3), Y + .32, b + .28), f.p(0, RY + .1, b + .28), f.p(0, RY + .1, -b - .28)], .12, "SEAM" if not g_ else "GRANITE", VERDI if not g_ else tint(col, .9), tint(col, .9), "PAINT", CHAR)
        for w_ in (w, back): skin(stone, [w_.p(0, Y + .3, .04), w_.p(W, Y + .3, .04), w_.p(a, RY, .04)], tint(col, .97), w_.n)
        if g_: arched(w, "GOTHDOOR", a, .62, F, F + 1.5, .95, .02); moulding(w, a, .62, F, F + 1.5, .95, .17, 0, .15, stone, tint(col, .88)); q = f.at(0, b + .2); blk(stone, q, -.05, .05, -.05, .05, RY + .05, RY + .85, col, ""); blk(stone, q, -.24, .24, -.05, .05, RY + .48, RY + .58, col, "")
        else:
            S("BDOOR", w.r(a - .58, a + .58, F, F + 2.05, .02)); [w.b(stone, a + s * .68 - .1, a + s * .68 + .1, F, F + 2.05, 0, .1, tint(col, .9)) for s in (-1, 1)]; w.b(stone, a - .84, a + .84, F + 2.05, F + 2.27, 0, .16, tint(col, .88), bottom=True)
            for s in (-1, 1): u = a + s * 1.02; c = w.p(u, 0, .34); q = Fr(c[0], c[2], f.t); h = Y - F; blk("GRANITE", q, -.19, .19, -.19, .19, F - .02, F + .12, tint(col, .9)); tube("CONC", [q.p(0, F + e, 0) for e in (.12, .22, h - .28, h - .14)], [.18, .145, .12, .19], 9, tint(col, 1.1)); blk("GRANITE", q, -.2, .2, -.2, .2, Y - .14, Y, tint(col, .92), ""); mk("POLE", q, -.17, .17, -.17, .17, F, Y)
            blk("GRANITE", f, -1.26, 1.26, b + .14, b + .58, Y, Y + .32, tint(col, .95), ""); e = f.wall((-1.26, b + .58), (1.26, b + .58)); S(name, e.r(.2, 2.32, Y + .03, Y + .29, .006)); skin("GRANITE", [e.p(0, Y + .32, 0), e.p(2.52, Y + .32, 0), e.p(1.26, Y + .95, 0)], col, e.n); [skin("GRANITE", [e.p(1.26 + s * 1.34, Y + .30, .04), e.p(1.26 + s * 1.34, Y + .30, -.55), e.p(1.26, Y + 1.0, -.55), e.p(1.26, Y + 1.0, .04)], tint(col, .9), UP) for s in (-1, 1)]
            blk("GRANITE", f, -1.26, 1.26, b + .1, b + .58, found(f, -1.26, 1.26, b + .1, b + .6, "portico"), F - .02, tint(col, .9))
        if g_: S(name, w.r(a - .75, a + .75, Y - .36, Y - .02, .03)); q = f.wall((a, b), (a, -b)); C("IVY", q.r(.1, D - .1, F - .5, Y - .25, .11))
        arched(back, "LANCET", a, .42, F + 1.0, F + 1.9, .6, .02, 3)
    for s in (-1, 1) if style == "temple" else (): c = f.at(s * (a - .2), b + .62); taper("GRANITE", c, (-.17, .17, -.17, .17), (-.14, .14, -.14, .14), found(c, -.17, .17, -.17, .17, "urn base"), g + .5, tint(col, .9)); tube("CONC", [c.p(0, g + .5 + e, 0) for e in (0, .08, .27, .42)], [.1, .05, .16, .18], 6, tint(col, .95)); mk("PROP", c, -.18, .18, -.18, .18, g, g + .92)


# ------------------------------------------------------------------------------------------------ stones
STONES = 0


def stone(f, kind=None):
    """One marker facing +v; the part below ground is real."""
    global STONES
    STONES += 1; kind = kind or RNG.choice("TTTTRRGGBBBCSSLLO"); col = RNG.choice((MARB, MARB, GRAN, GRAN2, GRAN3, tint(MARB, .86))); w, h, t = RNG.uniform(.48, .72), RNG.uniform(.62, 1.05), RNG.uniform(.09, .14); reg = f"HS{RNG.randrange(16)}"; g = ground(f, -.4, .4, -.22, .22)[1]; r = (-w / 2 - .09, w / 2 + .09, -t / 2 - .1, t / 2 + .1); O_ = lambda y: f.p(0, y, 0)
    if kind == "L":                                    # ledger slab with a low head block
        r = (-.42, .42, -.3, 1.45); b = found(f, *r, "headstone"); g = ground(f, *r)[1]; blk("GRANITE", f, *r, b, g + .12, tint(col, .9)); blk("MARBLE", f, -.36, .36, -.24, 1.39, g + .12, g + .2, col); S(reg, [f.p(-.3, g + .206, .55), f.p(.3, g + .206, .55), f.p(.3, g + .206, -.15), f.p(-.3, g + .206, -.15)], col); mk("PROP", f, *r, g - .1, g + .2); return
    b = found(f, *r, "headstone"); y = g + RNG.uniform(.14, .24); blk("GRANITE", f, *r, b, y, tint(col, .85))
    if kind in "TRG":                                  # tablet: shouldered, round, pointed
        a = w / 2; head = {"T": [(a, .86), (a * .55, 1.0), (-a * .55, 1.0), (-a, .86)], "R": [(a * math.cos(k * math.pi / 4), 1 - a / h + a / h * math.sin(k * math.pi / 4)) for k in range(5)], "G": [(a, .72), (a * .6, .91), (0, 1.0), (-a * .6, .91), (-a, .72)]}[kind]
        plate(reg, [(-a, 0), (a, 0)] + [(u, v * h) for u, v in head], O_(y), f.R[0], UP, t, ("MARBLE", tint(col, .92)))
    elif kind == "B": blk("GRANITE", f, -w * .62, w * .62, -.15, .15, y, y + .52, col, "b"); taper("GRANITE", f, (-w * .62, w * .62, -.15, .15), (-w * .5, w * .5, -.08, .08), y + .52, y + .66, tint(col, .92)); S(reg, [f.p(-w * .46, y + .04, .153), f.p(w * .46, y + .04, .153), f.p(w * .46, y + .49, .153), f.p(-w * .46, y + .49, .153)], col)
    elif kind == "S": q = [(-.17, 0), (.17, 0), (.17, .22), (-.1, .46), (-.17, .46)]; a = w * .6; [skin("GRANITE", [f.p(-a, y + p[1], p[0]), f.p(a, y + p[1], p[0]), f.p(a, y + e[1], e[0]), f.p(-a, y + e[1], e[0])], col, f.d(0, p[0] - e[0], e[1] - p[1])) for p, e in zip(q[1:], q[2:] + q[:1])]; [skin("GRANITE", [f.p(s * a, y + p[1], p[0]) for p in q], col, f.d(s, 0, 0)) for s in (-1, 1)]; n = unit(f.d(0, .27, .24)); S(reg, [add(f.p(-a * .8, y + .25, .136), sc(n, .004)), add(f.p(a * .8, y + .25, .136), sc(n, .004)), add(f.p(a * .8, y + .43, -.066), sc(n, .004)), add(f.p(-a * .8, y + .43, -.066), sc(n, .004))], col)
    elif kind == "C": h += .35; taper("GRANITE", f, (-.2, .2, -.12, .12), (-.13, .13, -.09, .09), y, y + .2, col); blk("MARBLE", f, -.075, .075, -.055, .055, y + .2, y + h, col, ""); blk("MARBLE", f, -.27, .27, -.05, .05, y + h * .64, y + h * .64 + .15, col, "")
    elif kind == "O": blk("GRANITE", f, -.2, .2, -.17, .17, y, y + .55, col, "b"); blk("GRANITE", f, -.25, .25, -.2, .2, y + .55, y + .63, tint(col, .9), ""); tube("CONC", [O_(y + .63 + e) for e in (0, .09, .3, .5)], [.1, .05, .15, .03], 6, col); S(reg, [f.p(-.16, y + .05, .173), f.p(.16, y + .05, .173), f.p(.16, y + .5, .173), f.p(-.16, y + .5, .173)], col)
    mk("PROP", f, -w / 2 - .05, w / 2 + .05, -.18, .18, g - .1, y + h * .9)


def obelisk(x, z, t, H, col=GRAN, name=None):
    f = Fr(x, z, t); q = lambda k: (-k, k, -k, k); k = H / 5.0; b = found(f, *q(.72 * k), "obelisk"); g = ground(f, *q(.72 * k))[1]; blk("GRANITE", f, *q(.72 * k), b, g + .28 * k, tint(col, .88)); blk("GRANITE", f, *q(.56 * k), g + .28 * k, g + .54 * k, tint(col, .94)); blk("GRANITE", f, *q(.40 * k), g + .54 * k, g + 1.45 * k, col, "bt"); taper("GRANITE", f, q(.40 * k), q(.50 * k), g + 1.45 * k, g + 1.56 * k, tint(col, .9)); taper("GRANITE", f, q(.50 * k), q(.34 * k), g + 1.56 * k, g + 1.72 * k, tint(col, .9)); taper("GRANITE", f, q(.30 * k), q(.19 * k), g + 1.70 * k, g + 4.66 * k, col, False); pyramid("GRANITE", f, q(.19 * k), g + 4.66 * k, .34 * k, col)
    for w in (f.wall((-.4 * k, .4 * k), (.4 * k, .4 * k)), f.wall((.4 * k, -.4 * k), (-.4 * k, -.4 * k))): S(f"HS{RNG.randrange(16)}", w.r(.08 * k, .72 * k, g + .6 * k, g + 1.38 * k, .006), col)
    mk("BOX", f, *q(.5 * k), g - .5, g + 1.7 * k); mk("POLE", f, *q(.3 * k), g + 1.7 * k, g + 4.8 * k)


def plot(x, z, nx, nz, dx=2.5, dz=1.22, t=math.pi / 2, kerb=False, drop=.12):
    """Rows running north to south, stones facing east, as the lots were laid out."""
    for i in range(nx):
        for j in range(nz):
            if RNG.random() < drop: continue
            stone(Fr(x + i * dx + RNG.uniform(-.06, .06), z + j * dz + RNG.uniform(-.08, .08), t + RNG.uniform(-.05, .05)))
    if kerb:
        f = Fr(x - .75, z - .8); L, M = (nx - 1) * dx + 1.5 + (1.4 if nx == 1 else .6), (nz - 1) * dz + 1.6
        for a, b in (((0, 0), (L, 0)), ((L, 0), (L, M)), ((L, M), (0, M)), ((0, M), (0, 0))): A, B = f.xz(*a), f.xz(*b); e = Fr(*A, toward(A, B)); D = math.hypot(B[0] - A[0], B[1] - A[1]); y = ground(e, 0, D, -.08, .08); blk("CONC", e, -.08, D + .08, -.08, .08, found(e, 0, D, -.08, .08, "plot kerb"), y[1] + .14, GALV); mk("PROP", e, 0, D, -.08, .08, y[0] - .1, y[1] + .14)


def lonefir():
    global STONES
    STONES = 0; info = macleay(); shed(); info["monument"] = memorial()
    gate("EastGate_26th_Stark", Fr(-1323.75, -940.3, math.pi / 2), 3.1, "BRICK", REDB, False); gate("WestGate_20th_Morrison", Fr(-1780.9, -754.85, -math.pi / 2), 3.1, "BASALT", BASC, True, (1, 1))
    part("PerimeterFence"); fence((-1323.75, -946.95), (-1323.75, -955.85), 0, 4, False); fence((-1324.0, -955.85), (-1357.6, -955.85), 0, 7, False); fence((-1323.75, -933.65), (-1323.75, -904.9), 0, 6, False)
    part("Vaults"); vault(-1560.5, -840.6, 0, "temple", "N0"); vault(-1533.0, -825.4, math.pi, "egyptian", "N1", col=GRAN2); vault(-1398.6, -884.0, math.pi / 2, "gothic", "N2", W=3.0, D=3.6, H=2.6, col=SANDST); vault(-1383.4, -808.0, -math.pi / 2, "temple", "N3", W=3.4, col=GRAN3); vault(-1677.2, -868.0, -math.pi / 2, "egyptian", "N4", W=3.2, D=3.8, H=2.9, col=GRAN)
    part("Obelisks"); [obelisk(*o) for o in ((-1552.0, -824.6, 0, 6.4), (-1403.0, -873.0, 1.57, 5.4, GRAN3), (-1383.5, -846.5, 1.57, 4.8, MARB), (-1459.0, -934.0, 0, 5.6, GRAN2), (-1676.5, -856.0, 1.57, 6.0, MARB))]
    part("Headstones"); plot(-1386.0, -928.0, 2, 4); plot(-1357.0, -931.0, 1, 5, kerb=True); plot(-1339.0, -930.5, 2, 3); plot(-1404.5, -868.0, 1, 5, kerb=True); plot(-1551.5, -818.8, 2, 4); plot(-1524.5, -843.6, 1, 4); plot(-1578.0, -775.0, 1, 6, kerb=True); plot(-1680.5, -850.0, 1, 5); plot(-1767.5, -770.0, 1, 4)
    for k, (x, z) in enumerate(((-1385.2, -926.6), (-1356.2, -928.4), (-1338.2, -929.2), (-1403.7, -866.6), (-1550.7, -817.4), (-1523.7, -841.2), (-1577.2, -772.4), (-1679.7, -848.6), (-1766.7, -767.4), (-1383.0, -924.1), (-1548.2, -815.0))): planting(Fr(x, z, math.pi / 2), -.35, .35, 0, 1, "FLOWERS" if k % 3 else "TUFT", (.26, .40), (.5, .75))
    for x, z in ((-1462.0, -931.2), (-1464.6, -931.0), (-1467.2, -931.3)):                     # wrought-iron crosses on stone blocks
        f = Fr(x, z, math.pi / 2); b = found(f, -.2, .2, -.15, .15, "iron cross"); g = ground(f, -.2, .2, -.15, .15)[1]; blk("BASALT", f, -.2, .2, -.15, .15, b, g + .2, BASC); C("CROSS", [f.p(-.42, g + .19, 0), f.p(.42, g + .19, 0), f.p(.42, g + 1.15, 0), f.p(-.42, g + 1.15, 0)]); mk("PROP", f, -.3, .3, -.1, .1, g, g + 1.1)
    part("Drives"); [bench(Fr(*b)) for b in ((-1565.2, -855.3, -math.pi / 2), (-1576.8, -855.3, math.pi / 2))]
    for x, z, t in ((-1328.6, -945.4, math.pi * .75), (-1774.5 + 7.2, -760.2, -.2)):      # map boards inside each gate
        f = Fr(x, z, t); g = ground(f, -1, 1, -.2, .2)[1]
        for u in (-.85, .85): blk("CEDAR", f, u - .07, u + .07, -.07, .07, found(f, u - .07, u + .07, -.07, .07, "map post"), g + 2.0, FIR); mk("POLE", f, u - .1, u + .1, -.1, .1, g - .2, g + 2.0)
        plate("MAPC", [(-.78, 0), (.78, 0), (.78, 1.17), (-.78, 1.17)], f.p(0, g + .68, 0), f.R[0], UP, .06, ("CEDAR", FIR)); [roof([f.p(-1.08, g + 1.95, s * .32), f.p(1.08, g + 1.95, s * .32), f.p(1.08, g + 2.25, 0), f.p(-1.08, g + 2.25, 0)], .05, trim=FIR) for s in (-1, 1)]; mk("PROP", f, -.8, .8, -.05, .05, g + .6, g + 1.9)
    f = Fr(-1581.5, -953.9); g = ground(f, -.2, .2, -.15, .15)[1]; blk("BASALT", f, -.17, .17, -.12, .12, found(f, -.17, .17, -.12, .12, "milestone"), g + .62, BASC); S("P2", f.wall((-.17, .12), (.17, .12)).r(.02, .32, g + .3, g + .55, .006)); mk("PROP", f, -.17, .17, -.12, .12, g, g + .62)
    return info


BUILD = {"laurelhurst": laurelhurst, "lonefir": lonefir}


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
FACES = {"sans": (["Arial Bold.ttf"] + _SANS, 0), "serif": (["Georgia Bold.ttf", "Times New Roman Bold.ttf"] + _SANS, 0), "book": (["Georgia.ttf", "Times New Roman.ttf"] + _SANS, 0), "roman": (["Times New Roman Bold.ttf", "Georgia Bold.ttf"] + _SANS, 0),
         "slab": (["Rockwell.ttc", "Georgia Bold.ttf"] + _SANS, 2), "script": (["Apple Chancery.ttf", "Georgia Italic.ttf"] + _SANS, 0)}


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
        s.a, s.e = np.full((N, N, 3), .5), np.zeros((N, N, 3)); s.h = np.full((N, N), .5); s.r = np.full((N, N), .45); s.use(next(iter(REG)))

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


def rgb(*c): return np.array(c, float) / 255


def backing(s, a, b, hm=1.0, wm=None, beta=1.0, lo=2, hi=1e9, seed=1, rough=.8, k=.3):
    """Fill the current region with a two-tone natural surface."""
    g = noise(s.ht, s.w, hm, wm or hm * s.w / s.ht, beta, lo, hi, seed); s.A[:] = ramp(g * 1.5 - .25, a, b); s.H[:] = .5 + k * (g - .5); s.R[:] = rough; s.M[:] = 0; return g


def carve(s, m, col=None, depth=.5, soft=1.6):
    """Cut a mask into the surface: soft walls in the height map, a dark floor or paint."""
    b = blur(np.pad(m, 12), soft)[12:-12, 12:-12]; s.H[:] = s.H - depth * b; k = m[..., None]; s.A[:] = s.A * (1 - k) + (rgb(*col) if col is not None else s.A * .42) * k


def raised(s, m, col, h=.45, soft=1.3):
    b = blur(np.pad(m, 12), soft)[12:-12, 12:-12]; sh = np.clip(np.roll(np.roll(m, 4, 0), 3, 1) - m, 0, 1)[..., None]; s.A[:] *= 1 - .45 * sh; s.paint(m, col); s.H[:] = s.H + h * b


def frame(s, m, w, col=None, h=.3):
    """Border line m pixels in, w wide."""
    k = np.zeros((s.ht, s.w)); k[m:-m, m:-m] = 1; k[m + w:-m - w, m + w:-m - w] = 0
    raised(s, k, col, h) if col else carve(s, k, None, h)


def timber(s, a, b, seed=3, planks=3):
    """Horizontal boards with long grain."""
    g = noise(s.ht, s.w, 12.0, 3.0, 1.0, .5, seed=seed); f = noise(s.ht, s.w, 40.0, 3.0, .6, 2, seed=seed + 1); y = np.arange(s.ht)[:, None]; p = s.ht / planks; e = np.minimum(y % p, p - y % p) + np.zeros((1, s.w)); j = np.clip(2.0 - e, 0, 1)
    s.A[:] = ramp(.5 + 1.3 * (g - .5) + .5 * (f - .5), a, b) * (1 - .5 * j)[..., None]; s.H[:] = .5 + .25 * (f - .5) - .25 * j; s.R[:] = .66; s.M[:] = 0


def metal_plate(s, col, seed=5):
    g = noise(s.ht, s.w, 1.0, s.w / s.ht, 1.2, 1, seed=seed); s.A[:] = rgb(*col) * (.72 + .5 * g)[..., None]; s.H[:] = .5; s.R[:] = .34 + .2 * g; s.M[:] = 0; frame(s, 8, 5, [min(255, c * 1.5) for c in col], .3)
    for x in (22, s.w - 22):
        for y in (22, s.ht - 22): raised(s, s.disc(x, y, 6), [min(255, c * 1.5) for c in col], .3)


def sprig(s, x, y, r, a, col, w=.45, alpha=None):
    """One leaf: ellipse with a light midrib; alpha, when given, is the cutout mask to add it to."""
    c, k = math.cos(a), math.sin(a); x0, y0, x1, y1 = max(0, int(x - r)), max(0, int(y - r)), min(s.w, int(x + r + 2)), min(s.ht, int(y + r + 2))
    if x1 <= x0 or y1 <= y0: return
    yy, xx = np.mgrid[y0:y1, x0:x1] + .5; u, v = (xx - x) * c + (yy - y) * k, (yy - y) * c - (xx - x) * k; q = np.hypot(u / r, v / (r * w * np.clip(1.15 - .5 * np.abs(u / r + .2), .2, 2))); m = np.clip((1 - q) * r * w + .5, 0, 1); z = np.clip(rgb(*col) * (1.12 - .38 * q + .22 * (np.abs(v) < max(1, r * .05)))[..., None], 0, 1); i = (slice(y0, y1), slice(x0, x1)); M_ = m[..., None]
    s.A[i] = s.A[i] * (1 - M_) + z * M_; s.H[i] = np.where(m > .5, .45 + .4 * np.clip(1 - q, 0, 1), s.H[i])
    if alpha is not None: alpha[i] = np.maximum(alpha[i], m)


# ---- shared pictures


def door(s, kind):
    """Bronze vault door (BDOOR) or a planked oak door on strap hinges (GOTHDOOR)."""
    if kind == "BDOOR":
        metal_plate(s, (84, 78, 58)); w, h = s.w, s.ht; g = noise(h, w, 2, 1.3, 1.3, 1, seed=12); k = np.clip(g * 2.4 - 1.25, 0, 1)[..., None]; s.A[:] = s.A * (1 - .7 * k) + rgb(96, 138, 118) * .7 * k
        for x in (28, w / 2 + 8):
            for y, t in ((34, .30), (34 + h * .33, .27), (34 + h * .63, .31)):
                X, Y, W_, H_ = int(x), int(y), int(w / 2 - 38), int(h * t - 12); s.H[Y:Y + H_, X:X + W_] -= .25; s.A[Y:Y + H_, X:X + W_] *= .62
                v = s.window(X, Y, W_, H_)
                for a in np.linspace(.14, .86, 5): v.line(W_ * a, 6, W_ * a, H_ - 6, 7, (128, 112, 74))
                v.line(6, H_ / 2, W_ - 6, H_ / 2, 7, (128, 112, 74)); raised(v, np.clip(v.disc(W_ / 2, H_ / 2, 24) - v.disc(W_ / 2, H_ / 2, 15), 0, 1), (146, 128, 84), .4)
        s.line(w / 2, 10, w / 2, h - 10, 5, (26, 24, 18)); [raised(s, s.disc(w / 2 + e, h * .55, 11), (196, 158, 84), .5) for e in (-20, 20)]
    else:
        timber(s, (52, 34, 22), (98, 66, 42), 21, 1); w, h = s.w, s.ht; x = np.arange(w)[None]; p = w / 7; e = np.clip(2.6 - np.minimum(x % p, p - x % p), 0, 1) + np.zeros((h, 1)); s.A[:] *= (1 - .7 * e)[..., None]; s.H[:] -= .4 * e; s.R[:] = .7
        for y in (h * .30, h * .58, h * .86):
            for a, b in ((8, w * .46), (w * .54, w - 8)): s.line(a, y, b, y, 13, (34, 34, 36)); [raised(s, s.disc(t, y, 5), (74, 74, 78), .4) for t in np.linspace(a + 12, b - 12, 5)]
            for a, d in ((w * .46, -1), (w * .54, 1)): s.line(a, y, a - d * 22, y - 22, 8, (34, 34, 36)); s.line(a, y, a - d * 22, y + 22, 8, (34, 34, 36))
        s.line(w / 2, 0, w / 2, h, 6, (16, 12, 9)); raised(s, np.clip(s.disc(w / 2 + 24, h * .66, 15) - s.disc(w / 2 + 24, h * .66, 9), 0, 1), (60, 60, 64), .5)


def lancet(s):
    """Leaded window: diamond quarries in muted colour, a border and a roundel, a faint glow after dark."""
    h, w = s.ht, s.w; yy, xx = np.mgrid[0:h, 0:w] + .5; p, q = (xx / 44 + yy / 62), (xx / 44 - yy / 62); i, j = np.floor(p).astype(int), np.floor(q).astype(int); r = np.random.default_rng(44).random((64, 64))[i % 64, j % 64]; a = ramp(r, (40, 62, 92), (92, 112, 96), (168, 138, 72), (118, 46, 44), (64, 92, 120)); lead = np.clip(3.0 - np.minimum(np.minimum(p % 1, 1 - p % 1), np.minimum(q % 1, 1 - q % 1)) * 36, 0, 1)
    b = (xx < 26) | (xx > w - 26) | (yy > h - 26); a = np.where(b[..., None], ramp(np.random.default_rng(3).random((64, 64))[(yy // 30).astype(int) % 64, (xx // 30).astype(int) % 64], (126, 40, 42), (36, 66, 110)), a); lead = np.maximum(lead, (np.abs(xx - 26) < 2.5) | (np.abs(xx - w + 26) < 2.5) | (np.abs(yy - h + 26) < 2.5)); s.A[:] = a; s.H[:] = .4 + .4 * lead; s.R[:] = .22 + .4 * lead; s.M[:] = a * .55
    d = s.disc(w / 2, h * .40, 66); s.paint(d, (26, 26, 28)); s.paint(s.disc(w / 2, h * .40, 60), (176, 142, 70), .55)
    for t in range(8): x, y = w / 2 + 34 * math.cos(t * math.pi / 4), h * .40 + 34 * math.sin(t * math.pi / 4); s.paint(s.disc(x, y, 15), (126, 40, 44), .5)
    s.paint(s.disc(w / 2, h * .40, 15), (214, 192, 124), .6); k = lead[..., None]; near = np.hypot(xx - w / 2, yy - h * .40) < 64; k = np.where(near[..., None], 0, k); s.A[:] = s.A * (1 - k) + rgb(28, 28, 30) * k; s.M[:] = s.M * (1 - k)
    for y in range(96, h, 120): s.line(0, y, w, y, 6, (24, 24, 26))


def louvre(s):
    y = np.arange(s.ht)[:, None] + np.zeros((1, s.w)); p = s.ht / 9; f = (y % p) / p; a = np.where(f < .72, .95 - .30 * f, .10); s.A[:] = np.dstack([a] * 3); s.H[:] = np.where(f < .72, .9 - .6 * f, 0); s.R[:] = .6; s.M[:] = 0


def park_map(s, key):
    """Framed plan drawn from the same data as the terrain: paths, water or drives, buildings."""
    if key == "laurelhurst": x0, x1, z0, z1, ttl = -655, -55, -1352, -962, "LAURELHURST PARK"
    else: x0, x1, z0, z1, ttl = -1802, -1315, -966, -742, "LONE FIR CEMETERY"
    s.rect(0, 0, s.w, s.ht, (74, 50, 32)); s.rect(16, 16, s.w - 32, s.ht - 32, (232, 226, 204)); s.R[:] = .3; top = 88; W_, H_ = s.w - 72, s.ht - top - 66; k = min(W_ / (x1 - x0), H_ / (z1 - z0)); ox, oy = 36 + (W_ - k * (x1 - x0)) / 2, top + (H_ - k * (z1 - z0)) / 2; P = lambda x, z: (ox + (x - x0) * k, oy + (z - z0) * k)
    s.rect(ox, oy, k * (x1 - x0), k * (z1 - z0), (176, 198, 146))
    if key == "laurelhurst": s.paint(fill((s.ht, s.w), [[P(*p) for p in PARK["pond_outline"]]]), (110, 158, 186)); paths = [[(-640, -1085), (-520, -1120), (-400, -1180), (-300, -1180), (-200, -1230), (-72, -1336)], [(-300, -1180), (-180, -1080), (-74, -978)], [(-300, -1180), (-291, -1268)]]; dots = [(-291.6, -1279.9), (-322, -1168), (-287, -1196)]
    else: paths = [[(-1324, -942), (-1774, -942)], [(-1391, -833), (-1774, -833)], [(-1391, -755), (-1781, -755)], *[[(x, -942), (x, -755)] for x in (-1391, -1545, -1597.5, -1685, -1774)]]; dots = [(-1589.8, -784.3), (-1571, -855.3), (-1567, -786.9)]
    for q in paths:
        for a, b in zip(q, q[1:]): s.line(*P(*a), *P(*b), 7, (244, 238, 222))
    for n, d in enumerate(dots): x, y = P(*d); s.paint(s.disc(x, y, 12), (150, 52, 40)); words(s, "sans", str(n + 1), x - 6, y - 8, 12, 16, (250, 246, 236))
    words(s, "serif", ttl, 40, 32, s.w - 80, 42, (44, 66, 48)); words(s, "book", "1 Restrooms   2 Lakeside shelter   3 Terrace" if key == "laurelhurst" else "1 Macleay Mausoleum   2 Soldiers' Memorial   3 Shed", 40, s.ht - 54, s.w - 80, 24, (60, 56, 46)); frame(s, 4, 8, (104, 74, 48), .3)


def tex_laurelhurst(s):
    s.use("SIGN"); timber(s, (66, 44, 28), (112, 78, 48), 31, 4); W_, H_ = s.w, s.ht; frame(s, 20, 9, (222, 188, 112), .35); frame(s, 38, 3, (222, 188, 112), .2)
    m = s.text("serif", "LAURELHURST PARK", 90, 150, W_ - 180, 168, fit=True); carve(s, dilate(m, 2), (40, 26, 16), .3); carve(s, m, (236, 206, 130), .5); carve(s, s.text("serif", "PORTLAND PARKS & RECREATION", 210, 372, W_ - 420, 62, fit=True), (226, 214, 184), .45)
    s.line(200, 346, W_ / 2 - 60, 346, 4, (222, 188, 112)); s.line(W_ / 2 + 60, 346, W_ - 200, 346, 4, (222, 188, 112)); [sprig(s, W_ / 2 + 22 * math.cos(t), 346 + 14 * math.sin(t), 20, t, (222, 188, 112), .4) for t in (0, .7, 2.44, math.pi)]
    for k in (-1, 1):                                  # a fir either side of the crest line
        for j in range(5): y = 62 + 14 * j; x = W_ / 2 + k * 80; s.line(x - 6 - 5 * j, y + 12, x, y, 5, (126, 160, 104)); s.line(x + 6 + 5 * j, y + 12, x, y, 5, (126, 160, 104))
    words(s, "serif", "1909", W_ / 2 - 52, 78, 104, 48, (222, 188, 112))
    for reg, t in (("MEN", "MEN"), ("WOMEN", "WOMEN")): s.use(reg); s.A[:] = rgb(46, 74, 56); s.H[:] = .5; raised(s, s.text("sans", t, 28, 34, 200, 60, fit=True), (240, 236, 218), .4); frame(s, 7, 4, (240, 236, 218), .3)
    s.use("DATE"); metal_plate(s, (122, 92, 48)); raised(s, s.text("serif", "LAURELHURST PARK", 46, 38, 420, 52, fit=True), (226, 190, 108)); raised(s, s.text("serif", "EST. 1909", 120, 108, 272, 46, fit=True), (226, 190, 108))
    s.use("OFFICE"); timber(s, (40, 62, 46), (58, 86, 64), 33, 1); carve(s, s.text("serif", "ANKENY STREET STATION", 30, 34, 452, 60, fit=True), (238, 226, 190), .45); frame(s, 8, 4, (200, 190, 150), .2)
    s.use("PICNIC"); timber(s, (78, 54, 34), (122, 88, 56), 35, 2); carve(s, s.text("serif", "FIRWOOD LAKE SHELTER", 30, 46, 452, 62, fit=True), (240, 218, 160), .5); carve(s, s.text("book", "PICNIC TABLES", 120, 122, 272, 34, fit=True), (226, 214, 184), .4); frame(s, 9, 4, (222, 188, 112), .3)
    s.use("LAKE"); s.rect(0, 0, s.w, s.ht, (62, 84, 66)); s.rect(18, 18, s.w - 36, s.ht - 36, (228, 222, 200)); s.R[:] = .32; words(s, "serif", "FIRWOOD LAKE", 48, 42, 560, 62, (44, 74, 62)); v = s.window(48, 128, 560, 336); g = noise(v.ht, v.w, 2, 9, 1.0, .5, seed=8); yy = np.linspace(0, 1, v.ht)[:, None]; v.A[:] = np.where((yy < .42)[..., None], ramp(yy / .42 + 0 * g, (150, 184, 206), (222, 226, 214)), ramp(yy * .7 + .6 * (g - .5), (118, 158, 164), (58, 98, 108)))
    for k in range(26): x = k * 23 - 10; h_ = 54 + (k * 37) % 70; v.paint(fill((v.ht, v.w), [[(x, 146), (x + 20, 146 - h_), (x + 40, 146)]]), (52 + k % 3 * 10, 84 + k % 4 * 8, 58))
    for k in range(3): x, y = 150 + k * 120, 214 + (k % 2) * 46; v.paint(v.disc(x, y, 34, 13), (74, 62, 50)); v.paint(v.disc(x + 30, y - 16, 10), (38, 92, 66)); v.line(x + 38, y - 16, x + 50, y - 14, 5, (214, 158, 60))
    for k, t in enumerate(("Emanuel Mische drew the plan", "of the park in 1910 and made", "the lake one of its main parts.", "", "Please do not feed the ducks:", "bread fouls the water and", "harms the birds.")):
        if t: words(s, "book", t, 640, 140 + k * 44, 342, 30, (52, 54, 46))
    park_map(s.use("MAP"), "laurelhurst")
    s.use("NOTICE"); g = backing(s, (150, 112, 72), (186, 146, 98), 1, None, .3, 20, seed=19, rough=.95); frame(s, 4, 16, (74, 50, 32), .3); g = np.random.default_rng(6)
    for k, (x, y, w, h, c, t) in enumerate(((44, 44, 200, 250, (250, 246, 232), "SUMMER CONCERTS"), (268, 40, 220, 150, (206, 226, 198), "VOLUNTEER DAY"), (512, 48, 206, 260, (244, 226, 176), "LOST CAT"), (268, 214, 220, 250, (238, 238, 238), "PICNIC PERMITS"), (44, 318, 200, 146, (200, 220, 236), "TREE WALK"), (512, 332, 206, 132, (246, 208, 196), "OFF LEASH HOURS"))):
        s.rect(x + 4, y + 5, w, h, (104, 76, 48)); s.rect(x, y, w, h, c, z=.6); words(s, "sans", t, x + 12, y + 14, w - 24, 24, (48, 58, 52)); [s.rect(x + 14, y + 54 + j * 16, int((w - 28) * g.uniform(.6, 1)), 5, (128, 128, 122)) for j in range(int((h - 70) // 16))]; s.paint_at(None, x + w // 2, y + 8, 6, 6, (176, 40, 34))
    s.use("RULES"); s.rect(0, 0, s.w, s.ht, (38, 78, 58)); s.R[:] = .35; words(s, "sans", "PARK HOURS", 30, 28, s.w - 60, 44, (246, 244, 232)); words(s, "sans", "5 AM - 10:30 PM", 50, 88, s.w - 100, 36, (246, 244, 232)); frame(s, 8, 4, (246, 244, 232), .1)
    for k, t in enumerate(("Dogs on leash except", "in the marked area", "No camping or fires", "No glass containers", "No smoking or vaping", "Leave no trace")): words(s, "sans", t, 36, 160 + k * 52, s.w - 72, 30, (226, 236, 220))
    s.use("ADA"); s.rect(0, 0, s.w, s.ht, (28, 84, 150)); s.R[:] = .35; c = (248, 248, 248); s.paint(s.disc(88, 34, 13), c); s.line(88, 54, 92, 98, 13, c); s.line(92, 98, 128, 98, 12, c); s.line(128, 98, 142, 142, 12, c); s.line(90, 72, 120, 74, 9, c); r_ = np.clip(s.disc(84, 122, 42) - s.disc(84, 122, 32), 0, 1); r_[:96, 84:] = 0; s.paint(r_, c)
    louvre(s.use("LOUVRE")); s.use("PLAQUE"); metal_plate(s, (104, 78, 46)); [raised(s, s.text("serif", t, 50, 36 + k * 46, 412, h, fit=True), (224, 190, 112), .4) for k, (t, h) in enumerate((("LAURELHURST PARK", 38), ("HAS BEEN PLACED ON THE", 24), ("NATIONAL REGISTER", 34), ("OF HISTORIC PLACES", 28)))]


NAMES = [("HANNAH", "ALDERWICK", "1831 - 1894"), ("JOSIAH", "FENBROOK", "1822 - 1887"), ("IN MEMORY OF", "THORNQUIST", "1846 - 1911"), ("MOTHER", "PELLERIN", "1839 - 1902"), ("CAPT. ELI", "MARROWAY", "1818 - 1879"), ("INFANT SON", "DUNSMERE", "1884"), ("FATHER", "OSTRANDER", "1851 - 1919"), ("LYDIA M.", "CARROWAY", "1860 - 1891"),
         ("AUGUST", "LINDQVIST", "1848 - 1926"), ("ROSE", "HALLORAN", "1872 - 1899"), ("AT REST", "WETHERLY", "1835 - 1908"), ("BELOVED WIFE", "SOMERFIELD", "1843 - 1876"), ("THOMAS", "BRACKENRIDGE", "1827 - 1901"), ("OUR DARLING", "IVESDALE", "1889 - 1893"), ("PIONEER", "QUIMBREL", "1814 - 1882"), ("GONE HOME", "NAKASATO", "1871 - 1924")]


def headstone(s, k):
    """Carved marble or granite face with an emblem, an invented name and dates, lichen and rain streaks."""
    backing(s, *(((206, 204, 194), (240, 238, 230)) if k % 3 else ((150, 150, 152), (206, 204, 204))), .9, .8, .7, 3, seed=60 + k, rough=.72, k=.35); w, h = s.w, s.ht; a, b, c = NAMES[k]; dark = (92, 88, 80)
    st = noise(h, w, .15, .8, 1.0, 1, seed=90 + k); s.A[:] *= (1 - .55 * np.clip(st - .55, 0, 1))[..., None]; li = np.clip(noise(h, w, .9, .8, 1.3, 2, seed=120 + k) * 5 - 3.3, 0, 1)[..., None]; s.A[:] = s.A * (1 - .6 * li) + rgb(*((142, 148, 104) if k % 2 else (176, 158, 96))) * .6 * li
    e = k % 4; y = 70                                  # cross, weeping willow, rose, clasped wreath
    if e == 0: m = np.zeros((h, w)); m[y - 34:y + 30, w // 2 - 7:w // 2 + 7] = 1; m[y - 18:y - 4, w // 2 - 24:w // 2 + 24] = 1; carve(s, m, None, .5)
    elif e == 1:
        s_ = [(w / 2, y + 30, w / 2, y - 22, 7)] + [(w / 2, y - 22, w / 2 + d, y - 12 + abs(d) * .2, 5) for d in (-34, -18, 18, 34)] + [(w / 2 + d, y - 12 + abs(d) * .2, w / 2 + d * 1.15, y + 20, 4) for d in (-34, -18, 18, 34)]; [s.line(*q, dark) for q in s_]
    elif e == 2: [carve(s, np.clip(s.disc(w / 2, y, r) - s.disc(w / 2, y, r - 5), 0, 1), None, .4) for r in (28, 18, 8)]
    else: [sprig(s, w / 2 + 28 * math.cos(t), y + 28 * math.sin(t), 11, t + 1.2, dark, .42) for t in np.linspace(0, 2 * math.pi, 13)[:-1]]
    for t, yy, hh, f in ((a, 124, 20, "book"), (b, 152, 34, "serif"), (c, 200, 20, "roman")): carve(s, s.text(f, t, 26, yy, w - 52, hh, fit=True), None, .55, 1.2)
    s.line(60, 234, w - 60, 234, 2.5, dark); frame(s, 14, 3, None, .25); g = noise(h, w, .9, .8, 1.0, 2, seed=150 + k); m = np.clip((np.arange(h)[:, None] / h - .80) * 4 + (g - .5) * 1.6, 0, 1)[..., None] * .7; s.A[:] = s.A * (1 - m) + rgb(96, 112, 66) * m


def tex_lonefir(s):
    s.use("ARCH"); metal_plate(s, (34, 35, 38)); m = s.text("roman", "LONE FIR CEMETERY  \u2014  EST. 1855", 60, 42, s.w - 120, 110, fit=True); raised(s, m, (226, 188, 102), .6); s.M[:] = rgb(226, 188, 102) * m[..., None] * .35
    s.use("EST"); metal_plate(s, (34, 35, 38)); raised(s, s.text("roman", "1855", 130, 118, 252, 92, fit=True), (226, 188, 102), .6); x = s.w / 2; [(s.line(x - 8 - 7 * j, 36 + 14 * j + 12, x, 30 + 14 * j, 5, (226, 188, 102)), s.line(x + 8 + 7 * j, 36 + 14 * j + 12, x, 30 + 14 * j, 5, (226, 188, 102))) for j in range(5)]
    s.use("SCROLL"); backing(s, (188, 168, 134), (224, 206, 172), 1, 8, .6, 3, seed=71, k=.3); raised(s, s.text("roman", "MACLEAY", 260, 26, 504, 78, fit=True), (236, 220, 188), .6); frame(s, 8, 4, None, .3)
    s.use("BRASS"); metal_plate(s, (168, 128, 58)); [raised(s, s.text("roman", t, 50, y, 412, h, fit=True), (244, 212, 130), .4) for t, y, h in (("LONE FIR CEMETERY", 40, 44), ("ESTABLISHED 1855", 102, 32), ("20TH AVENUE ENTRANCE", 152, 28))]; s.line(120, 204, 392, 204, 4, (244, 212, 130))
    s.use("ERECT"); backing(s, (168, 168, 168), (212, 212, 210), 1, 8, .3, 10, seed=72); carve(s, s.text("roman", "ERECTED BY CITIZENS AND SOLDIERS OF THE WARS, A.D. 1902", 40, 40, 944, 48, fit=True), None, .55)
    for reg, a, b in (("W_IND", "SACRED TO THE MEMORY OF", "INDIAN WARS"), ("W_MEX", "TO THE MEMORY OF", "MEXICAN WAR"), ("W_CIV", "TO THE MEMORY OF", "CIVIL WAR"), ("W_SPA", "TO THE MEMORY OF", "SPANISH-AMERICAN WAR")):
        s.use(reg); metal_plate(s, (84, 68, 46)); hi = (192, 158, 96); raised(s, s.text("roman", a, 70, 26, 372, 24, fit=True), hi, .4); raised(s, s.text("roman", "VETERANS OF THE", 120, 60, 272, 22, fit=True), hi, .4); raised(s, s.text("roman", b, 46, 96, 420, 44, fit=True), hi, .5)
        n = {"W_IND": 4, "W_MEX": 8, "W_CIV": 5, "W_SPA": 6}[reg]; star = [(256 + (38 if j % 2 == 0 else 17) * math.sin(j * math.pi / n), 198 - (38 if j % 2 == 0 else 17) * math.cos(j * math.pi / n)) for j in range(2 * n)]; raised(s, fill((s.ht, s.w), [star]), hi, .5)
    for k, t in enumerate(("HOLLISTER", "VANTERPOOL", "ST. AUBREY", "KESTERSON", "MERIWEST")): s.use(f"N{k}"); backing(s, (176, 176, 172), (222, 220, 214), 1, 4, .4, 8, seed=80 + k); carve(s, s.text("roman", t, .1 * s.w, 30, .8 * s.w, 68, fit=True), None, .6)
    door(s.use("BDOOR"), "BDOOR"); door(s.use("GOTHDOOR"), "GOTHDOOR"); lancet(s.use("LANCET")); park_map(s.use("MAPC"), "lonefir")
    s.use("P2"); backing(s, (96, 96, 94), (146, 144, 138), 1, 1.3, .7, 3, seed=88, k=.5); carve(s, s.text("roman", "P2", 50, 36, 156, 120, fit=True), None, .7)
    s.use("SEAL"); metal_plate(s, (112, 86, 48)); hi = (226, 188, 102); raised(s, np.clip(s.disc(128, 128, 104) - s.disc(128, 128, 97), 0, 1), hi, .4); [(s.line(128 - 10 - 9 * j, 62 + 16 * j + 14, 128, 54 + 16 * j, 6, hi), s.line(128 + 10 + 9 * j, 62 + 16 * j + 14, 128, 54 + 16 * j, 6, hi)) for j in range(5)]; s.line(128, 54, 128, 158, 6, hi); raised(s, s.text("roman", "LONE FIR", 66, 168, 124, 24, fit=True), hi, .4)
    for k in range(16): headstone(s.use(f"HS{k}"), k)


def tex_signage(key):
    s = Sheet(); s.a[:] = rgb(120, 116, 108); tex_laurelhurst(s) if key == "laurelhurst" else tex_lonefir(s)
    for n, c, e in (("warm", (255, 206, 138), 1.0), ("white", (248, 246, 240), .9), ("amber", (255, 176, 84), .9), ("cream", (232, 222, 198), 0), ("black", (12, 12, 14), 0), ("dusk", (58, 74, 104), .12), ("red", (168, 44, 40), 0), ("gold", (220, 182, 98), 0)):
        x = SWATCH[n] * 64; q = (slice(1984, 2048), slice(x, x + 64)); s.a[q] = rgb(*c); s.e[q] = rgb(*c) * e; s.h[q] = .5; s.r[q] = .5
    o = np.ones((N, N, 3)); o[..., 0] = np.clip(.95 + .5 * (s.h - blur(s.h, 6)), .45, 1); o[..., 1] = np.clip(s.r, .05, 1); o[..., 2] = 0; return s.a, normal_from(s.h, 3.0), o, s.e


# ------------------------------------------------------------------------------------------------ ironwork and leaves, alpha tested


def tex_iron(key):
    s = Sheet(); s.a[:] = rgb(38, 40, 43); al = np.zeros((N, N)); metal = np.zeros((N, N)); g = np.random.default_rng(404)

    def use(reg):
        x, y, w, h = s.box = IREG[reg]; k = (slice(y, y + h), slice(x, x + w)); s.A, s.M, s.H, s.R = s.a[k], s.e[k], s.h[k], s.r[k]; s.w, s.ht = w, h; return al[k], metal[k]

    def bar(a, m, x0, y0, x1, y1, w):
        """Round bar: alpha, lit edge, height."""
        r = w / 2 + 2; i = (slice(max(0, int(min(y0, y1) - r)), max(0, int(max(y0, y1) + r + 1))), slice(max(0, int(min(x0, x1) - r)), max(0, int(max(x0, x1) + r + 1)))); q = a[i]
        if 0 in q.shape: return
        yy, xx = np.mgrid[i[0].start:i[0].start + q.shape[0], i[1].start:i[1].start + q.shape[1]] + .5; t = np.clip(((xx - x0) * (x1 - x0) + (yy - y0) * (y1 - y0)) / max((x1 - x0) ** 2 + (y1 - y0) ** 2, 1e-6), 0, 1); d = np.hypot(xx - x0 - t * (x1 - x0), yy - y0 - t * (y1 - y0)); k = np.clip(w / 2 + .5 - d, 0, 1); q[:] = np.maximum(q, k); z = np.sqrt(np.clip(1 - (2 * d / w) ** 2, 0, 1)); s.H[i] = np.maximum(s.H[i] * (k < .5), np.where(k > .5, .4 + .5 * z, 0)); m[i] = np.maximum(m[i], k)

    def curl(a, m, x, y, r, t0, turns, w, sgn=1, r1=.12):
        """Scroll: a spiral that tightens from r to r1 r."""
        n = max(10, int(abs(turns) * 26)); P = [(x + r * (1 - (1 - r1) * k / n) * math.cos(t0 + sgn * turns * 2 * math.pi * k / n), y + r * (1 - (1 - r1) * k / n) * math.sin(t0 + sgn * turns * 2 * math.pi * k / n)) for k in range(n + 1)]
        for p, q in zip(P, P[1:]): bar(a, m, *p, *q, w)
        b = s.disc(*P[-1], w * 1.1); a[:] = np.maximum(a, b); m[:] = np.maximum(m, b); return P[0]

    def spear(a, m, x, y, h, w):
        k = fill((s.ht, s.w), [[(x, y), (x + w, y + h * .55), (x + w * .35, y + h), (x - w * .35, y + h), (x - w, y + h * .55)]], 2); a[:] = np.maximum(a, k); m[:] = np.maximum(m, k); s.H[:] = np.maximum(s.H, k * .7)

    s.h[:] = .3; a, m = use("RAIL"); w, h = s.w, s.ht; top = .17 * h       # one 2.4 m bay: pickets, spears, rails, a row of rings
    for k in range(18):
        x = (k + .5) * w / 18; up = top * (.55 if k % 2 else .28); bar(a, m, x, up + 30, x, h - 2, 9 if key == "lonefir" else 11); spear(a, m, x, up, 42, 11)
        if k < 17: q = (k + 1) * w / 18; c = np.clip(1 - np.abs(np.hypot(*np.meshgrid(np.arange(w) + .5 - q, np.arange(h) + .5 - (top + 52))) - 19) / 3.5, 0, 1); a[:] = np.maximum(a, np.clip(c * 1.6, 0, 1)); m[:] = np.maximum(m, np.clip(c * 1.6, 0, 1))
    for y in (top + 26, top + 78, h * .92): bar(a, m, 0, y, w, y, 15)
    greens = [(70, 104, 52), (88, 124, 62), (58, 88, 48), (108, 140, 74)]

    def stems(a, n, col, x0, x1, hmin, hmax, r, cols, bloom=None, lean=.35, w_=.42, pairs=9):
        """Arching stems from the bottom edge with leaves in pairs, a bloom at the tip."""
        for _ in range(n):
            x, L, d = g.uniform(x0, x1), g.uniform(hmin, hmax), g.uniform(-lean, lean); P = [(x + d * L * (t * t) + 0, s.ht - 2 - L * (t - .12 * abs(d) * t * t)) for t in np.linspace(0, 1, 12)]; [bar(a, np.zeros_like(a), *p, *q, 5) for p, q in zip(P, P[1:])]
            for p, q in zip(P, P[1:]): s.line(*p, *q, 5, col)
            for k in range(pairs):
                i = 1 + k * 10 / pairs; j = int(i); f = i - j; p = (P[j][0] * (1 - f) + P[min(j + 1, 11)][0] * f, P[j][1] * (1 - f) + P[min(j + 1, 11)][1] * f); t = math.atan2(P[min(j + 1, 11)][1] - P[j][1], P[min(j + 1, 11)][0] - P[j][0]); rr = r * (1 - .6 * k / pairs) * g.uniform(.8, 1.15)
                for e in (-1, 1): z = t + e * g.uniform(.7, 1.15); sprig(s, p[0] + rr * .9 * math.cos(z), p[1] + rr * .9 * math.sin(z), rr, z, cols[g.integers(len(cols))], w_, a)
            if bloom is not None: flower(a, *P[-1], g.uniform(.8, 1.2) * bloom[0], bloom[1][g.integers(len(bloom[1]))])

    def flower(a, x, y, r, col):
        for ring, n in ((1.0, 7), (.62, 6), (.32, 4)):
            for k in range(n): t = k * 2 * math.pi / n + ring * 2; sprig(s, x + r * .55 * ring * math.cos(t), y + r * .55 * ring * math.sin(t), r * .52 * (.5 + ring * .5), t, [min(255, c * (1.15 - .3 * ring)) for c in col], .8, a)

    def mat(a, n, r, cols, mask, blooms=0, bc=()):
        """Dense leaf curtain inside a mask function, flowers on top."""
        for _ in range(n):
            x, y = g.uniform(6, s.w - 6), g.uniform(6, s.ht - 6)
            if mask(x / s.w, y / s.ht): sprig(s, x, y, g.uniform(*r), g.uniform(0, 6.28), cols[g.integers(len(cols))], g.uniform(.45, .7), a)
        for _ in range(blooms):
            x, y = g.uniform(40, s.w - 40), g.uniform(40, s.ht - 40)
            if mask(x / s.w, y / s.ht): flower(a, x, y, g.uniform(18, 30), bc[g.integers(len(bc))])

    hang = lambda f: (lambda x, y: y < f + .22 * math.sin(x * 17) + .14 * math.sin(x * 41 + 1))
    if key == "laurelhurst":
        a, _ = use("VINE"); mat(a, 1900, (16, 34), greens, hang(.62), 46, ((222, 92, 118), (236, 148, 160), (246, 226, 220)))
        a, _ = use("VINE2"); mat(a, 1700, (16, 32), greens, hang(.5))       # wisteria racemes
        for _ in range(34):
            x, y0, L = g.uniform(40, s.w - 40), g.uniform(120, 380), g.uniform(150, 290)
            for k in range(int(L / 7)): t = k * 7 / L; rr = 15 * (1 - .75 * t) + 4; sprig(s, x + g.uniform(-1, 1) * 26 * (1 - t), y0 + t * L, rr, g.uniform(0, 6.28), [(150, 124, 196), (176, 152, 214), (128, 104, 178)][g.integers(3)], .7, a)
        a, _ = use("FERN"); stems(a, 26, (92, 104, 56), 60, s.w - 60, 360, 690, 62, [(74, 112, 52), (96, 136, 64), (62, 96, 46)], None, .75, .24, 22)
        a, _ = use("TUFT"); stems(a, 44, (84, 108, 58), 50, s.w - 50, 240, 660, 50, greens + [(126, 152, 86)], None, .5, .36, 9); stems(a, 16, (84, 108, 58), 90, s.w - 90, 380, 620, 40, greens, (30, [(240, 236, 222), (226, 176, 74), (176, 110, 170)]), .35, .36, 9)
    else:
        a, m = use("LEAF"); w, h = s.w, s.ht               # lower gate panel: paired scrolls about a ring
        for x in (w * .25, w * .75):
            for e in (-1, 1):
                for y, f in ((h * .28, 1), (h * .72, -1)): curl(a, m, x + e * 88, y, 92, math.pi / 2 * f, 1.35, 15, e * f); curl(a, m, x + e * 190, y + f * 46, 46, -math.pi / 2 * f, 1.1, 11, -e * f)
            c = np.clip(s.disc(x, h / 2, 54) - s.disc(x, h / 2, 40), 0, 1); a[:] = np.maximum(a, c); m[:] = np.maximum(m, c); bar(a, m, x, 0, x, h / 2 - 48, 14); bar(a, m, x, h / 2 + 48, x, h, 14)
            for t in range(4): q = math.pi / 4 + t * math.pi / 2; spear(a, m, x + 22 * math.cos(q), h / 2 + 22 * math.sin(q) - 14, 28, 9)
        for x in (8, w / 2, w - 8): bar(a, m, x, 0, x, h, 16)
        for y in (8, h - 8): bar(a, m, 0, y, w, y, 16)
        a, m = use("OVER"); w, h = s.w, s.ht; bar(a, m, 0, h - 8, w, h - 8, 14)     # corner scrolls under the arch, tall at the pier
        for k in range(7): r = 78 - 9 * k; x = 84 + k * 142 - 9 * k; curl(a, m, x, h - 14 - r, r, math.pi / 2, 1.5, 11, 1); bar(a, m, x + r * .1, h - 14, x + r + 52, h - 14 - r * .55, 8)
        a, _ = use("IVY"); mat(a, 1500, (16, 30), [(52, 82, 46), (66, 98, 54), (44, 70, 42), (86, 116, 66)], lambda x, y: y > .34 + .26 * math.sin(x * 9 + 1) + .14 * math.sin(x * 31))
        a, m = use("CROSS"); w, h = s.w, s.ht; bar(a, m, w / 2, 40, w / 2, h - 2, 26); bar(a, m, w * .16, h * .36, w * .84, h * .36, 26)
        for x, y in ((w / 2, 34), (w * .13, h * .36), (w * .87, h * .36)): c = np.clip(s.disc(x, y, 30) - s.disc(x, y, 13), 0, 1); a[:] = np.maximum(a, c); m[:] = np.maximum(m, c)
        for e in (-1, 1):
            for f in (-1, 1): curl(a, m, w / 2 + e * 62, h * .36 + f * 62, 44, math.pi if e > 0 else 0, 1.1, 10, e * f)
            curl(a, m, w / 2 + e * 54, h * .80, 48, math.pi if e > 0 else 0, 1.2, 11, -e)
        a, _ = use("TUFT"); stems(a, 60, (96, 112, 62), 40, s.w - 40, 180, 600, 54, [(96, 124, 62), (122, 144, 78), (80, 108, 56), (146, 152, 92)], None, .5, .2, 9)
        a, _ = use("FLOWERS"); stems(a, 40, (84, 112, 58), 50, s.w - 50, 220, 560, 46, greens, (50, [(232, 226, 210), (206, 74, 88), (232, 184, 84), (166, 116, 186)]), .4, .36, 8)
    a = np.clip(al, 0, 1); iron = metal > .5; f = noise(N, N, 4, 4, .8, 4, seed=505); rust = np.clip(noise(N, N, 4, 4, 1.2, 1, seed=506) * 5 - 3.4, 0, 1)[..., None] * .6; base = rgb(44, 46, 50) * (.8 + .5 * f)[..., None]; base = base * (1 - rust) + rgb(112, 66, 40) * rust; s.a[iron] = base[iron]
    # bleed colour outwards so mip levels do not pick up a dark fringe
    k = (a > .3).astype(float); w = blur(k, 6); c = np.dstack([blur(s.a[..., i] * k, 6) for i in range(3)]) / np.maximum(w, 1e-4)[..., None]; q = (k < .5) & (w > .02); s.a[q] = np.clip(c, 0, 1)[q]
    o = np.ones((N, N, 3)); o[..., 1] = np.where(iron, .55 + .2 * (f - .5), .78); o[..., 2] = np.where(iron, .6, 0.0); return np.dstack([np.clip(s.a, 0, 1), a]), normal_from(blur(s.h, .8), 2.4), o


# ------------------------------------------------------------------------------------------------ stone, timber, metal and paving


def coursed(h, w, rows, seed, lo, hi, joint=3.0):
    """Roughly squared rubble: uneven courses, random stone widths, wrapping along u. Returns edge distance and two per-stone randoms."""
    g = np.random.default_rng(seed); t = np.cumsum(np.r_[0, g.uniform(.75, 1.3, rows)]); t = t / t[-1] * h; E_, A_, B_ = np.zeros((h, w)), np.zeros((h, w)), np.zeros((h, w)); wob = [noise(h, w, 2.5, 10, 1.3, .8, 9, seed + j) - .5 for j in (1, 2)]; y = (np.arange(h)[:, None] + .5 + 15 * wob[0]) % h; x = (np.arange(w)[None] + .5 + 15 * wob[1]) % w; row = np.clip(np.searchsorted(t, y, "right") - 1, 0, rows - 1)
    for r in range(rows):
        c = [0.0]
        while c[-1] < w - lo: c.append(c[-1] + g.uniform(lo, hi))
        c = np.array(c) / c[-1] * w; off = g.uniform(0, w); m = row == r; q = (x[m] + off) % w; i = np.clip(np.searchsorted(c, q, "right") - 1, 0, len(c) - 2); E_[m] = np.minimum(np.minimum(q - c[i], c[i + 1] - q), np.minimum(y[m] - t[r], t[r + 1] - y[m])); A_[m], B_[m] = g.random(len(c))[i], g.random(len(c))[i]
    return E_ - joint / 2, A_, B_


def band_texture(k, h, hm, wm):
    """albedo, height, roughness, metal for one band."""
    w = N; n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, w, hm, wm, b, lo, hi, 900 + 17 * s + len(k) * 7 + ord(k[0])); fine, mid = n(.3, 25, s=1), n(1.2, .5, s=2); y, x = np.mgrid[0:h, 0:w]; one = np.ones((h, w)); d3 = lambda a, c=(1, 1, 1): np.dstack([a * c[0], a * c[1], a * c[2]])
    if k == "BASALT":                                  # dark Columbia basalt in lime mortar, moss thick in the joints and on ledges
        e, r1, r2 = coursed(h, w, 12, 17, 38, 104, 5); st = np.clip(e / 2, 0, 1); ru = n(1.0, 3, 50, 3); a = ramp(r1, (66, 68, 72), (88, 88, 88), (106, 102, 96), (76, 80, 82), (122, 114, 104)) * (.66 + .5 * ru + .22 * (fine - .5))[..., None]; a = a * st[..., None] + rgb(136, 130, 118) * (.74 + .36 * fine)[..., None] * (1 - st)[..., None]
        ms = np.clip((n(1.3, .6, 12, 4) - .50) * 4 + .9 * np.clip(1 - e / 9, 0, 1) - .55, 0, 1) * np.clip(.45 + fine, 0, 1); a = a * (1 - ms)[..., None] + ramp(n(.6, 10, 60, 5), (56, 68, 38), (86, 98, 54), (118, 122, 72)) * ms[..., None]; li = np.clip(n(1.1, 3, 20, 6) * 6 - 4.5, 0, 1)[..., None] * .5; a = a * (1 - li) + rgb(168, 170, 152) * li; return a, np.clip(e / 8, 0, 1) ** .6 * .7 + .5 * ru + .25 * ms, .86 + .1 * ms, 0
    if k == "GRANITE": sp = n(0, 40, 128, 3); bi = n(.1, 30, 110, 4); a = .76 + .22 * (sp - .5) + .12 * (mid - .5); a = a * (1 - .32 * np.clip(bi * 5 - 3.5, 0, 1)); dr = np.clip(n(1.3, .3, 5, 5) * 2 - 1.05, 0, 1); a *= 1 - .30 * dr; c = d3(a, (1, .995, .98)); li = np.clip(n(1.2, 1, 14, 6) * 6 - 4.3, 0, 1)[..., None] * .5; return c * (1 - li) + rgb(150, 154, 116) * li, .5 * sp + .5 * mid, .70 + .12 * dr, 0
    if k == "ASHLAR": j, r1, r2, e = bond(h, w, 8, 20, .5, 2.6, 2.6, 41); be = noise(h, w, hm * 5, wm, 1.0, .8, seed=42); a = (.74 + .13 * (r1 - .5) + .26 * (be - .5) + .12 * (fine - .5)) * (1 - .34 * j); so = np.clip(n(1.4, .25, 5, 5) * 2.2 - 1.15, 0, 1); a *= 1 - .38 * so; return d3(a, (1, .955, .87)), np.clip(e / 4, 0, 1) * .6 + .3 * fine, .86 * one, 0
    if k == "BRICK": j, r1, r2, e = bond(h, w, 34, 64, .5, 2.6, 2.6, 31); a = ramp(r1, (106, 48, 36), (134, 62, 44), (150, 76, 54), (120, 54, 42), (92, 44, 36)) * np.where(r2 > .92, .68, 1)[..., None] * (.84 + .26 * fine + .12 * (mid - .5))[..., None]; a = a * (1 - j[..., None]) + rgb(168, 158, 142) * (.8 + .3 * fine)[..., None] * j[..., None]; ms = (np.clip(n(1.3, .5, 9, 6) * 4 - 2.7, 0, 1) * .6)[..., None]; return a * (1 - ms) + rgb(84, 98, 52) * ms, np.clip(e / 3, 0, 1) * .8 + .25 * fine, .87 * one, 0
    if k == "STUCCO": ru = n(.6, 8, 45, 3); st = np.clip(noise(h, w, hm * .25, wm, 1.1, .5, seed=51) * 2 - 1.1, 0, 1); return d3(.90 + .16 * (ru - .5) + .08 * (fine - .5) + .08 * (mid - .5) - .18 * st, (1, 1, .985)), .7 * ru + .4 * fine, .92 * one, 0
    if k == "MARBLE": v = np.abs(n(1.5, .6, 12, 3) - .5); ve = np.clip(1 - v * 16, 0, 1) * n(1, .5, 3, 7); gr = np.clip(n(1.2, .5, 8, 4) * 2.2 - 1.15, 0, 1); return d3(.90 + .05 * (mid - .5) - .22 * ve - .30 * gr, (1, .99, .965)), .4 * fine + .3 * mid, .62 + .25 * gr, 0
    if k == "SHAKE":                                   # cedar shingles, 14 courses, butts throw a shadow on the course below
        rows = 14; r = y * rows // h; g = np.random.default_rng(61); off = g.random(rows)[r]; q = (x / w * 112 + off * 7) % 112; c = q.astype(int); jj = np.minimum(q % 1, 1 - q % 1) * w / 112; to = g.random((rows, 112))[r, c]; f = (y * rows / h) % 1; but = np.clip((f - .90) * 14, 0, 1) * (.7 + .3 * to); gr = noise(h, w, hm * .8, wm * 9, .8, 1, seed=62); a = (.60 + .30 * (to - .5) + .22 * (gr - .5)) * (1 - .62 * but) * (1 - .55 * np.clip(1.6 - jj, 0, 1)) * (.86 + .2 * f); ms = (np.clip(n(1.3, .4, 8, 6) * 4 - 2.5, 0, 1) * .55)[..., None]; c_ = d3(a, (1, .95, .87)); return c_ * (1 - ms) + rgb(92, 106, 54) * ms, f * .6 + .2 * gr + .15 * to - .5 * np.clip(1.6 - jj, 0, 1) - .3 * but, .90 * one, 0
    if k == "CEDAR": gr = noise(h, w, hm * 14, wm * .7, 1.0, .4, seed=45); g2 = noise(h, w, hm * 30, wm * .6, .5, 2, seed=46); kn = np.clip((n(1.0, 1.2, 5, 9) - .84) * 7, 0, 1); ck = np.clip(noise(h, w, hm * 24, wm * .5, 1.0, 1, seed=47) * 7 - 5.5, 0, 1); return d3((.74 + .44 * (gr - .5) + .18 * (g2 - .5)) * (1 - .45 * kn) * (1 - .5 * ck), (1, .97, .92)), .5 * gr + .3 * g2 - .5 * ck, .74 * one, 0
    if k == "BOARD": p = h / 16; f = np.minimum(y % p, p - y % p); g_ = np.clip(2.0 - f, 0, 1); to = np.random.default_rng(71).random(16)[(y // p).astype(int)]; gr = noise(h, w, hm * 12, wm * .8, 1.0, .5, seed=72); return d3((.84 + .08 * (to - .5) + .16 * (gr - .5)) * (1 - .55 * g_), (1, .99, .96)), .6 - .5 * g_ + .2 * gr, .62 * one, 0
    if k == "IRON": ru = np.clip(n(1.1, 1, 30, 3) * 5 - 3.4, 0, 1)[..., None] * .55; a = d3(.92 * (.78 + .40 * fine)); return a * (1 - ru) + np.array([1.0, .62, .38]) * .95 * ru, .5 * fine + .3 * mid, .52 + .2 * mid, .55
    if k == "BRONZE": st = np.clip(n(1.2, .5, 12, 3) * 3 - 1.5, 0, 1)[..., None] * .35; return d3(.90 * (.82 + .3 * mid)) * (1 - st) + np.array([.62, .86, .74]) * st, .4 * fine + .3 * mid, .42 + .25 * mid, .6
    if k == "PAINT": return d3(.95 * (.92 + .10 * mid + .05 * (fine - .5))), .5 + .2 * fine, .52 + .12 * mid, 0
    if k == "SEAM": p = x % (w / 64); d = np.minimum(p, w / 64 - p); rib = np.clip(1 - d / 3.5, 0, 1); return d3(.88 * (.84 + .22 * mid) * (1 - .28 * np.clip(1 - np.abs(d - 5) / 2, 0, 1)) + .06 * rib), rib + .1 * mid, .40 + .18 * mid, .5
    if k == "FLAG":                                    # random flagstones with sanded, mossy joints
        e, r1, r2 = coursed(h, w, 7, 83, 46, 118, 6); st = np.clip(e / 2, 0, 1); ru = n(1.0, 2, 40, 3); a = ramp(r1, (134, 128, 116), (152, 146, 134), (122, 124, 122), (164, 152, 132), (140, 132, 126)) * (.80 + .30 * ru + .14 * (fine - .5))[..., None]; jo = ramp(n(.8, 4, 40, 5), (88, 92, 58), (122, 112, 88)); return a * st[..., None] + jo * (1 - st)[..., None], np.clip(e / 5, 0, 1) * .6 + .3 * ru, .88 * one, 0
    if k == "CONC": a = .74 + .16 * (mid - .5) + .14 * (fine - .5) - .22 * np.clip(n(1.5, .4, 4, 7) * 2 - 1.1, 0, 1); return d3(a, (1, .985, .95)), .5 * fine + .4 * mid, .88 * one, 0
    if k == "TILE": g_ = np.clip(2.2 - np.minimum(np.minimum(x % 16, 16 - x % 16), np.minimum(y % 16, 16 - y % 16)), 0, 1); to = np.random.default_rng(5).random((8, 128))[y // 16, x // 16]; return d3((.90 + .07 * (to - .5)) * (1 - .38 * g_), (1, .99, .96)), 1 - g_, .22 + .5 * g_, 0
    ch = n(.2, 14, 70, 3); return ramp(ch * 1.3 - .15, (70, 56, 46), (122, 98, 80), (176, 152, 128)), ch, .95 * one, 0


def sheet(bands, rows, fn, ks):
    al, nr, om, em = np.zeros((N, N, 3)), np.zeros((N, N, 3)), np.ones((N, N, 3)), np.zeros((N, N, 3))
    for k, (h, hm, wm, _) in bands.items():
        r = slice(*rows[k]); t = fn(k, h, hm, wm); al[r] = np.clip(t[0], .004, 1); nr[r] = normal_from(t[1], ks.get(k, 2.0)); om[r, :, 1] = np.clip(t[2], .05, 1); om[r, :, 2] = t[3]
        om[r, :, 0] = np.clip(.72 + .5 * (t[1] - blur(t[1], 6)) + .22, .45, 1)                     # cavity occlusion from the height field
        if len(t) > 4: em[r] = np.clip(al[r] * np.array(t[4]) * 2, 0, 1)                            # bright map, low emission strength
    return al, nr, om, em


SHARED = {}


def textures(key):
    """All sheets for one site. Stone and timber are common to both and computed once."""
    if not SHARED:
        SHARED["Masonry"] = sheet(WALLS, ROWS, band_texture, {"BASALT": 4.0, "GRANITE": 1.6, "ASHLAR": 2.6, "BRICK": 3.0, "STUCCO": 2.2, "MARBLE": 1.2})[:3]
        SHARED["TimberRoof"] = sheet(TRIM, ROWS, band_texture, {"SHAKE": 3.4, "CEDAR": 1.8, "IRON": 1.2, "BRONZE": .8, "PAINT": .5, "SEAM": 2.6, "FLAG": 3.2, "TILE": 1.2})[:3]
    return dict(SHARED, SignageCarved=tex_signage(key), IronCutout=tex_iron(key))


def check_textures(key, tex):
    assert set(tex) == set(MATS) - {"GlassClear"}
    for name, t in tex.items():
        for k, a in zip(("albedo", "normal", "orm", "emission"), t):
            assert a.shape == (N, N, 4 if (name, k) == ("IronCutout", "albedo") else 3) and np.isfinite(a).all() and a[..., :3].max() > .55 and a[..., :3].std() > .01, (key, name, k, a.shape, a.max())
            print(f"  {key}_{name}_{k:<9} max {a[..., :3].max():.2f} mean {a[..., :3].mean():.2f}")
    al = tex["IronCutout"][0][..., 3]
    for r, (x, y, w, h) in IREG.items(): c = float((al[y:y + h, x:x + w] > CUTOFF).mean()); assert .08 < c < .92, (key, r, "cutout coverage", c); print(f"  cutout {r:<8} {c * 100:.0f} % solid")
# ------------------------------------------------------------------------------------------------ checks


def bounds():
    lo, hi = [1e9] * 3, [-1e9] * 3
    for b in BUCKETS.values():
        for f in b.f:
            for i in f:
                for k in range(3): lo[k] = min(lo[k], b.v[i][k]); hi[k] = max(hi[k], b.v[i][k])
    return lo, hi


def in_poly(x, z, P):
    c = False
    for (a, b), (d, e) in zip(P, P[1:] + P[:1]):
        if (b > z) != (e > z) and x < (d - a) * (z - b) / (e - b) + a: c = not c
    return c


_PAVING = None


def game_paving():
    """Road, sidewalk and park path triangles near the two sites, read straight from the GLBs the game draws."""
    global _PAVING
    if _PAVING is None:
        _PAVING = {}; boxes = [(x0 - 12, x1 + 12, z0 - 12, z1 + 12) for x0, x1, z0, z1 in (s["extent"] for s in SITES.values())]
        for name in ("roads_v7_seamless", "pbot_sidewalks_v4"):
            p = ROOT / "godot_sim/assets_v4" / f"{name}.glb"
            if not p.exists(): print(f"  ! {p.name} not found, street meshes not checked"); continue
            d = p.read_bytes(); n = struct.unpack_from("<I", d, 12)[0]; j = json.loads(d[20:20 + n]); o = 28 + n
            def read(i):
                a = j["accessors"][i]; v = j["bufferViews"][a["bufferView"]]; code, size = {5126: ("f", 4), 5125: ("I", 4), 5123: ("H", 2)}[a["componentType"]]; k = a["count"] * {"VEC3": 3, "SCALAR": 1}[a["type"]]; q = o + v.get("byteOffset", 0) + a.get("byteOffset", 0); r = array(code); r.frombytes(d[q:q + k * size]); return r
            for m in j["meshes"]:
                for pr in m["primitives"]:
                    a = j["accessors"][pr["attributes"]["POSITION"]]
                    if not any(a["min"][0] < b[1] and a["max"][0] > b[0] and a["min"][2] < b[3] and a["max"][2] > b[2] for b in boxes): continue
                    V, I, out = read(pr["attributes"]["POSITION"]), read(pr["indices"]), _PAVING.setdefault(j["materials"][pr["material"]]["name"], {})
                    for t in range(0, len(I), 3):
                        q = [(V[3 * i], V[3 * i + 2]) for i in I[t:t + 3]]; x, z = q[0]
                        if any(b[0] < x < b[1] and b[2] < z < b[3] for b in boxes):
                            for cx in range(int(min(k[0] for k in q) // 4), int(max(k[0] for k in q) // 4) + 1):
                                for cz in range(int(min(k[1] for k in q) // 4), int(max(k[1] for k in q) // 4) + 1): out.setdefault((cx, cz), []).append(q)
    return _PAVING


def paved(x, z, kinds):
    for k, cells_ in game_paving().items():
        if any(w in k for w in kinds):
            for q in cells_.get((int(x // 4), int(z // 4)), ()):
                if in_poly(x, z, q): return k
    return None


def check_clearance():
    """Nothing within reach of the ground stands on a street, a cemetery drive, a sidewalk or a park path, in the lake, or on a prop the game already places."""
    low = set(); path = {}
    for (o, _), b in BUCKETS.items():
        for f in b.f:
            P = [b.v[i] for i in f]
            for p, q in zip(P, P[1:] + P[:1]):
                for k in range(m := max(1, math.ceil(math.dist(p, q) / .5))):
                    t = k / m; x, y, z = (p[i] + (q[i] - p[i]) * t for i in range(3))
                    if y < dem(x, z) + 2.6: low.add((round(x, 2), round(z, 2), o))
    bad = {}
    for x, z, o in low:
        k = paved(x, z, ("Road_", "PBOT_"))
        if k: bad.setdefault((o, k), []).append((x, z))
        if paved(x, z, ("WalkPath",)): path[o] = path.get(o, 0) + 1
    assert not bad, ("stands on paving", {k: (len(v), min(v), max(v)) for k, v in bad.items()})
    pond = [tuple(p) for p in PARK["pond_outline"]]; a, b = (-254.6, -1200.4), (-240.2, -1192.4)
    for x, z, o in low:
        assert not in_poly(x, z, pond), (o, "in the lake", x, z); t = max(0, min(1, ((x - a[0]) * (b[0] - a[0]) + (z - a[1]) * (b[1] - a[1])) / ((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2))); assert math.hypot(x - a[0] - t * (b[0] - a[0]), z - a[1] - t * (b[1] - a[1])) > 4, (o, "at the footbridge")
    D = json.loads((ROOT / "godot_sim/data/sim_v4_instances.json").read_text()); props = [(k, r[0], r[2], c) for k, c in (("conifers", .5), ("broadleaves", .5), ("streetlights", .3), ("power_poles", .3), ("hydrants_3d", .45), ("signs_stop", .15), ("signs_streetname", .15), ("signs_speed20", .15), ("signs_pedbike", .15), ("bike_racks", .5), ("bushes", .4), ("trimet_poles", .15)) for r in D.get(k, ())]
    props += [(k, r[0], r[2], c) for k, c in (("park_lamps", .35), ("boulders", .5), ("rhododendrons", .6), ("ferns", .35), ("willows", .6)) for r in PARK[k]]; near, hits = {}, []
    for x, z, o in low: near.setdefault((int(x), int(z)), []).append((x, z, o))
    solids = [(n, p, R, s) for n, p, R, s in MARK if p[1] - (0 if n[:4] in ("POLE", "BOLL") else s[1] / 2) < dem(p[0], p[2]) + 2]; best = 9e9
    for k, x, z, c in props:
        for i in range(-1, 2):
            for j in range(-1, 2):
                for u, v, o in near.get((int(x) + i, int(z) + j), ()):
                    d = math.hypot(u - x, v - z); best = min(best, d - c)
                    if d < c: hits.append((k, x, z, o, round(d, 2)))
        for n, p, R, s in solids:
            e = (x - p[0], 0, z - p[2])
            if abs(dot(e, R[0])) < s[0] / 2 + c * .7 and abs(dot(e, R[2])) < s[2] / 2 + c * .7: hits.append((k, x, z, n, 0))
    assert not hits, ("touches existing props", sorted(set(hits))[:12]); return len(low), path, best


def check_site(info):
    """Everything that can be proved without Blender. Returns the numbers for the report."""
    s = SITES[SITE]; tris, per, mats, seen, dup = 0, {}, {}, set(), 0
    for (o, m), b in BUCKETS.items():
        assert len(b.v) == len(b.uv) == len(b.c) and len(b.f) == len(b.s), (o, m); assert all(math.isfinite(k) for v in b.v for k in v) and all(math.isfinite(k) for v in b.uv for k in v), (o, m, "not finite")
        assert all(-1e-6 <= v[1] <= 1 + 1e-6 for v in b.uv), (o, m, "v leaves the sheet"); t = 0
        for f in b.f:
            P = [b.v[i] for i in f]; n = normal(P); a = norm(n); assert len(set(f)) == len(f) and a > 1e-7, (o, m, "degenerate face"); t += len(f) - 2; k = (frozenset((round(p[0], 3), round(p[1], 3), round(p[2], 3)) for p in P), tuple(round(c / a) for c in n)); dup += k in seen; seen.add(k)
        tris += t; per[o] = per.get(o, 0) + t; mats[m] = mats.get(m, 0) + t
    assert dup == 0, (dup, "duplicate faces across materials"); lo, hi = bounds(); fx, fz = [p[0] for p in info["ring"]], [p[1] for p in info["ring"]]; kinds = {}
    for n, *_ in MARK: k = n.split("_")[0]; kinds[k] = kinds.get(k, 0) + 1
    for got, want in zip((min(fx), max(fx), min(fz), max(fz)), s["brief"]): assert abs(got - want) < .12, ("footprint differs from the brief", got, want)
    X0, X1, Z0, Z1 = s["extent"]; assert X0 < lo[0] and hi[0] < X1 and Z0 < lo[2] and hi[2] < Z1, ("outside the site", lo, hi)
    grid = {}
    for b in BUCKETS.values():                         # every footprint is reached by geometry 1.2 m or more under its lowest ground
        for x, y, z in b.v: grid.setdefault((int(x // 2), int(z // 2)), []).append((x, y, z))
    worst = 9e9
    for label, P, low in FOUND:
        x0, x1, z0, z1 = min(p[0] for p in P) - .2, max(p[0] for p in P) + .2, min(p[1] for p in P) - .2, max(p[1] for p in P) + .2; y = min((v[1] for i in range(int(x0 // 2), int(x1 // 2) + 1) for j in range(int(z0 // 2), int(z1 // 2) + 1) for v in grid.get((i, j), ()) if x0 <= v[0] <= x1 and z0 <= v[2] <= z1), default=9e9)
        assert y <= low - 1.2, (label, "foundation too shallow", P[0], y, low); worst = min(worst, low - y)
    assert kinds.get("BOX", 0) >= 40 and kinds.get("FLOOR", 0) >= 5 and kinds.get("PROP", 0) >= 10 and kinds.get("POLE", 0) >= 4, kinds; assert len({m[0] for m in MARK}) == len(MARK)
    for n, p, R, k in MARK: assert abs(dot(cross(R[0], R[1]), R[2]) - 1) < 1e-3 and min(k) > 0, (n, "marker basis", R, k)
    x0, z0, w, d = s["shell_cuts"][0]; assert x0 < min(fx) and x0 + w > max(fx) and z0 < min(fz) and z0 + d > max(fz), "shell cut misses the footprint"; n_low, path, gap = check_clearance()
    for a, b in s["old_obbs"]: assert any(math.hypot(r[0] - a, r[1] - b) < .1 for r in json.loads((ROOT / "godot_sim/data/sim_v4_instances.json").read_text())["building_obbs"]), ("no such old collider", a, b)
    fm = lambda v: "(" + ", ".join(f"{k:.2f}" for k in v) + ")"
    print(f"[{SITE}] {s['glb']}\n  triangles {tris}   {per}\n  by material {mats}   dropped at source {DROPPED}, degenerate 0, duplicate 0\n  bounds {fm(lo)} .. {fm(hi)}\n  survey X {min(fx):.2f}..{max(fx):.2f} Z {min(fz):.2f}..{max(fz):.2f}   floor {info['F']:.2f}   roof or finial {info['top']:.2f}")
    print(f"  {len(FOUND)} foundations, shallowest {worst:.2f} m below its lowest ground\n  {n_low} low points: none on a road, drive or sidewalk; on a park path {path or 'none'}; nearest existing prop clears by {gap:.2f} m\n  {s['markers']}: {len(MARK)}  {kinds}\n  shell_cuts " + ", ".join(f"Rect2({a}, {b}, {c}, {e})" for a, b, c, e in s["shell_cuts"]) + "   old_obbs " + ", ".join(f"Vector2({a}, {b})" for a, b in s["old_obbs"]))
    if SITE == "lonefir": print(f"  {STONES} headstones")
    assert MIN_TRIS <= tris <= MAX_TRIS, ("triangle budget", SITE, tris); return tris, lo, hi


# ------------------------------------------------------------------------------------------------ Blender: materials, objects, export


def load_img(tmp, name, a, data):
    """Write the PNG to disk, load it, reload it from disk, then pack: generated buffers can embed black in 5.3."""
    p = tmp / f"{name}.png"; write_png(p, a); im = bpy.data.images.load(str(p)); im.name = name; im.colorspace_settings.name = "Non-Color" if data else "sRGB"; im.reload(); im.pack(); return im


def make_materials(tmp, tex):
    mats = {}; pre = SITES[SITE]["pre"]
    for name in MATS:
        m = bpy.data.materials.new(f"{pre}_{name}"); m.use_nodes = True; nt = m.node_tree; bs = nt.nodes["Principled BSDF"]; L = nt.links.new; mats[name] = m
        if name == "GlassClear":
            bs.inputs["Base Color"].default_value = (.045, .060, .066, 1); bs.inputs["Alpha"].default_value = .34; bs.inputs["Roughness"].default_value = .06
            if hasattr(m, "surface_render_method"): m.surface_render_method = "BLENDED"
            continue
        t = tex[name]

        def node(k, a, data): q = nt.nodes.new("ShaderNodeTexImage"); q.image = load_img(tmp, f"{pre}_{name}_{k}", a, data); return q
        vc = nt.nodes.new("ShaderNodeVertexColor"); vc.layer_name = "Color"; mx = nt.nodes.new("ShaderNodeMix"); mx.data_type = "RGBA"; mx.blend_type = "MULTIPLY"; mx.inputs[0].default_value = 1.0
        al = node("albedo", t[0], False); L(al.outputs["Color"], mx.inputs[6]); L(vc.outputs["Color"], mx.inputs[7]); L(mx.outputs[2], bs.inputs["Base Color"])
        if name == "IronCutout": L(al.outputs["Alpha"], bs.inputs["Alpha"])
        nm = nt.nodes.new("ShaderNodeNormalMap"); L(node("normal", t[1], True).outputs["Color"], nm.inputs["Color"]); L(nm.outputs["Normal"], bs.inputs["Normal"])
        sp = nt.nodes.new("ShaderNodeSeparateColor"); L(node("orm", t[2], True).outputs["Color"], sp.inputs[0]); L(sp.outputs[1], bs.inputs["Roughness"]); L(sp.outputs[2], bs.inputs["Metallic"])
        gt = bpy.data.node_groups.get("glTF Material Output") or bpy.data.node_groups.new("glTF Material Output", "ShaderNodeTree")       # occlusion travels through the exporter's own group
        if not any(i.name == "Occlusion" for i in gt.interface.items_tree): gt.interface.new_socket("Occlusion", in_out="INPUT", socket_type="NodeSocketFloat")
        gn = nt.nodes.new("ShaderNodeGroup"); gn.node_tree = gt; L(sp.outputs[0], gn.inputs["Occlusion"])
        if len(t) > 3: L(node("emission", t[3], False).outputs["Color"], bs.inputs["Emission Color"]); bs.inputs["Emission Strength"].default_value = 1.6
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
    for m in j["materials"]:
        g, c = m["name"].endswith("GlassClear"), m["name"].endswith("IronCutout"); m.pop("alphaCutoff", None); m["alphaMode"] = "BLEND" if g else "MASK" if c else "OPAQUE"; m["doubleSided"] = g or c
        if c: m["alphaCutoff"] = CUTOFF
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
    assert tris == tris0, (tris, tris0); assert all(abs(a - b) < .01 for a, b in zip(lo + hi, lo0 + hi0)), (lo, hi, lo0, hi0); mats = {m["name"].split("_")[-1]: m for m in g["materials"]}; assert set(mats) == {k[1] for k in BUCKETS}, set(mats)
    assert mats["IronCutout"]["alphaMode"] == "MASK" and mats["IronCutout"]["doubleSided"]; assert "GlassClear" not in mats or mats["GlassClear"]["alphaMode"] == "BLEND" and abs(mats["GlassClear"]["pbrMetallicRoughness"]["baseColorFactor"][3] - .34) < .01; assert len(g["images"]) == 13, len(g["images"])
    tmp = Path(tempfile.mkdtemp(prefix="parks_verify_"))
    try:
        for i, im in enumerate(g["images"]):
            bv = g["bufferViews"][im["bufferView"]]; o = bv.get("byteOffset", 0); raw = blob[o:o + bv["byteLength"]]; assert raw[:8] == b"\x89PNG\r\n\x1a\n", im.get("name"); p = tmp / f"{i}.png"; p.write_bytes(raw); q = bpy.data.images.load(str(p)); q.colorspace_settings.name = "Non-Color"; a = np.empty(len(q.pixels), np.float32); q.pixels.foreach_get(a); a = a.reshape(-1, q.channels)[:, :3]
            print(f"  PNG {im.get('name', i):<36} {q.size[0]}x{q.size[1]}  max {a.max() * 255:.0f}  mean {a.mean() * 255:.0f}  {len(raw) / 1e6:.2f} MB"); assert tuple(q.size) == (N, N) and a.max() > .28, f"{im.get('name')} is black or the wrong size"; bpy.data.images.remove(q)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    print(f"RESULT {path.name}: {tris} tris, {len(g['materials'])} materials, {len(g['images'])} PNGs, {len(kids)} markers, {len(data) / 1e6:.1f} MB, bounds {[round(k, 2) for k in lo]} .. {[round(k, 2) for k in hi]}")


# ------------------------------------------------------------------------------------------------ inspection sheets
# (site, camera, target, lens, daylight); heights are metres above the DEM under the camera / target
VIEWS = [("laurelhurst", (-286.0, 2.6, -1256.0), (-291.5, 2.6, -1279.0), 26, 1.0), ("laurelhurst", (-56.0, 2.0, -1347.0), (-70.0, 1.3, -1337.5), 24, 1.0), ("laurelhurst", (-279.0, 3.0, -1200.5), (-290.0, 1.6, -1187.0), 24, 1.0), ("laurelhurst", (-646.0, 1.8, -1071.0), (-645.0, 1.4, -1084.0), 24, 1.0),
         ("lonefir", (-1311.0, 2.2, -934.0), (-1325.0, 2.6, -941.0), 24, 1.0), ("lonefir", (-1607.0, 3.0, -797.0), (-1589.0, 6.2, -784.0), 22, 1.0), ("lonefir", (-1565.0, 2.0, -844.0), (-1571.0, 3.6, -855.3), 26, 1.0), ("lonefir", (-1793.0, 2.2, -749.5), (-1780.5, 2.6, -755.0), 24, .10)]


def render_sheet(out, views, name):
    """Re-import the exported files into an empty scene and render what the game will get."""
    bpy.ops.wm.read_factory_settings(use_empty=True); out.mkdir(parents=True, exist_ok=True); sc_ = bpy.context.scene; B = lambda p: Vector((p[0], -p[2], p[1])); keys = [k for k in SITES if (OUT_DIR / SITES[k]["glb"]).exists() and ("--only" not in ARGS or k == arg("--only"))]; views = [v for v in views if v[0] in keys]
    for k in keys: bpy.ops.import_scene.gltf(filepath=str(OUT_DIR / SITES[k]["glb"]))
    m = bpy.data.materials.new("Lawn"); m.use_nodes = True; bs = m.node_tree.nodes["Principled BSDF"]; bs.inputs["Base Color"].default_value = (.075, .115, .040, 1); bs.inputs["Roughness"].default_value = .95
    for k in keys:                                     # the terrain as the game draws it, 16 cm under the DEM
        x0, x1, z0, z1 = SITES[k]["extent"]; x0, x1, z0, z1 = x0 - 40, x1 + 40, z0 - 40, z1 + 40; nx, nz = int((x1 - x0) / 5), int((z1 - z0) / 5); V = [(x0 + (x1 - x0) * i / nx, z0 + (z1 - z0) * j / nz) for j in range(nz + 1) for i in range(nx + 1)]; w_ = nx + 1
        me = bpy.data.meshes.new("Lawn"); me.from_pydata([B((x, dem(x, z) - .16, z)) for x, z in V], [], [(j * w_ + i, (j + 1) * w_ + i, (j + 1) * w_ + i + 1, j * w_ + i + 1) for j in range(nz) for i in range(nx)]); me.materials.append(m); sc_.collection.objects.link(bpy.data.objects.new("Lawn", me))
    w = bpy.data.worlds.new("Sky"); w.use_nodes = True; bg = w.node_tree.nodes["Background"]; bg.inputs[0].default_value = (.42, .55, .78, 1); sc_.world = w; sun = bpy.data.lights.new("Sun", "SUN"); sun.color = (1, .94, .84); sun.angle = math.radians(2); so = bpy.data.objects.new("Sun", sun); sc_.collection.objects.link(so)
    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam")); sc_.collection.objects.link(cam); sc_.camera = cam; r = sc_.render; r.engine = "CYCLES"; sc_.cycles.samples = 64; sc_.cycles.use_denoising = True; sc_.cycles.transparent_max_bounces = 16; r.resolution_x, r.resolution_y, r.resolution_percentage = 1024, 768, 100; r.image_settings.file_format = "PNG"; sc_.view_settings.view_transform = "AgX"; tiles = []
    for i, (k, a, b, lens, day) in enumerate(views):
        at, to = [(p[0], dem(p[0], p[2]) + p[1], p[2]) for p in (a, b)]; cam.location = B(at); cam.rotation_euler = (B(to) - B(at)).to_track_quat("-Z", "Y").to_euler(); cam.data.lens = lens
        d = unit((to[0] - at[0], 0, to[2] - at[2])); so.rotation_euler = B((d[0] * .55 + d[2] * .45, -.80, d[2] * .55 - d[0] * .45)).to_track_quat("-Z", "Y").to_euler()                    # studio sun over the camera's shoulder
        sun.energy = 3.4 if day > .5 else 0.0; bg.inputs[1].default_value = .9 * day; p = out / f"{name}_{i}_{k}{'' if day > .5 else '_dusk'}.png"; r.filepath = str(p); bpy.ops.render.render(write_still=True)
        im = bpy.data.images.load(str(p)); px = np.empty(len(im.pixels), np.float32); im.pixels.foreach_get(px); tiles.append(px.reshape(im.size[1], im.size[0], im.channels)[::-1, :, :3].copy()); bpy.data.images.remove(im)
    write_png(out / f"{name}.png", np.vstack([np.hstack(tiles[i:i + 2]) for i in range(0, len(tiles), 2)])); print(f"inspection sheet: {out / (name + '.png')}")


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
        bpy.ops.wm.read_factory_settings(use_empty=True); begin(k); want = check_site(BUILD[k]()); tmp = Path(tempfile.mkdtemp(prefix="parks_tex_")); out = OUT_DIR / SITES[k]["glb"]
        try:
            to_objects(make_materials(tmp, textures(k))); bpy.context.view_layer.update()
            bpy.ops.export_scene.gltf(filepath=str(out), export_format="GLB", export_yup=True, export_apply=False, export_image_format="AUTO", export_tangents=True, export_vertex_color="ACTIVE", export_all_vertex_colors=False, export_animations=False, export_cameras=False, export_lights=False)
            patch_glb(out); verify_glb(out, want)
        finally: shutil.rmtree(tmp, ignore_errors=True)
    if "--render" in ARGS: render_sheet(Path(arg("--render")), VIEWS, "sheet")


if __name__ == "__main__":
    main()
