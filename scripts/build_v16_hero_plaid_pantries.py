#!/usr/bin/env python3
"""
V16  PORTLAND PLAID PANTRY CORNER MARKETS  (four stores, one GLB)
-----------------------------------------------------------------
Blender --background --python-exit-code 1 --python scripts/build_v16_hero_plaid_pantries.py [-- --render /tmp/plaid/sheet]
python3 scripts/build_v16_hero_plaid_pantries.py --dry-run    geometry, budget, bounds and marker checks; plain Python, no NumPy, writes nothing
<python with numpy> ... --dry-run --textures [DIR]            also draws every 2048 px sheet and checks it (and saves the PNGs in DIR)
Options: --out FILE.glb

  div   5007 SE Division St   1S2E06CD-21200-B1   fronts south, to SE Division
  pow   3330 SE Powell Blvd   1S1E12CA-7300-B1    fronts north, to SE Powell
  s26   2429 SE 26th Ave      1S1E01CC-18800-B1   fronts east, to SE 26th; the north bay is another tenant, Kashiwagi, 2425
  gli   2730 NE Glisan St     1N1E36CB-13300-B1   fronts north, to NE Glisan (the county prints 2734, OSM prints 2730)

Sources (looked at, not invented)
  data/buildings.geojson            surveyed outlines and lidar heights, read at run time
  godot_sim/data/sim_runtime.json   the DEM every foundation and apron is set on
  data/osm_parking_and_pois.json    which bay of the SE 26th building is the Plaid Pantry
  PortlandMaps Summer + Winter 2024 orthos    roofs, roof plant, stall lines, ADA pads and hatches, planting beds, two pole signs, lot edges
  SE 26th        data/street_level_refs/bldg_1S1E01CC-18800-B1.jpg: red brick, tan standing-seam mansard on a deep overhang, white
                 cabinet with the red / yellow / blue flag, red "plaid pantry" and blue "convenience stores", flood lamp under the soffit
  Chain look     Wikimedia Commons "Plaid Pantry at Portland, Oregon" (2007, downtown, not one of these four): black storefront recessed
                 under the fascia, sale posters along the top of the glass, red and white dado stripe, yellow bollards and wheel stops

The surveyed outlines are roof outlines: stall lines start at the outline and the photographs show the glass set back under the overhang. So
the mansard sits on the surveyed line and the storefront behind it, by 1.5 to 2.9 m.

Where the brief and the evidence disagree
  * The tartan fascia is asked for and is the chain's original decoration, on stores and pole signs. The current photograph shows none. It is
    fitted to the four storefront canopies; the photographed south wall at SE 26th is left as photographed.
  * The brief's PLAID PANTRY - OPEN 24 HOURS sign is on the four fronts. The photographed cabinet is used on the SE 26th south wall, and its
    flag and lettering on the pole signs. The orthos show pole signs at Powell and Glisan only, so the other two have none.
  * Stall lines are yellow as asked; the ADA hatches are white, as on the orthos.
Not photographed, modelled from the chain look: the Division, Powell and Glisan elevations and their wall materials, every interior, the
Kashiwagi front, pole sign heights, and the ice chest, paper boxes and bins.

Authored in Godot world metres (x east, y up, z south), exported 1:1, mounts at Vector3.ZERO.
Markers: BOX_ walls, FLOOR_ slabs, BOLLARD_ / POLE_ cylinders standing on their origin, PROP_ furniture (scale = size).
"""
import json
import math
import random
import shutil
import struct
import sys
import tempfile
import zlib
from itertools import chain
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
OUT = Path(arg("--out", ROOT / "godot_sim" / "assets_v4" / "v16_hero_plaid_pantries.glb"))
MARKERS = "PlaidPantries_Markers"
N = 2048                                               # every texture is N x N
MIN_TRIS, MAX_TRIS = 11500, 15500
LOT = 0.10                                             # apron lift over the DEM at the lot edges
BURY = 1.25                                            # foundations go this far under the lowest ground at the walls
RUN = 0.70                                             # how far the mansard leans back
LAT0, LON0 = 45.510639853548, -122.62234398286         # geo_utils.LocalProjection origin
# lot: x0, x1, z0, z1 of the private lot, read off the orthos at the inner edge of the public pavement. Nothing may leave it.
# obb: centre of the building's record in sim_v4_instances.json, which the hero mount has to remove.
SITES = {
    "div": {"id": "1S2E06CD-21200-B1", "brief": (891.7, 559.6), "lot": (877.2, 908.7, 552.4, 582.7), "obb": (890.5, 559.8)},
    "pow": {"id": "1S1E12CA-7300-B1", "brief": (-657.5, 1573.6), "lot": (-669.0, -642.4, 1551.9, 1581.2), "obb": (-658.9, 1573.0)},
    "s26": {"id": "1S1E01CC-18800-B1", "brief": (-1369.8, 630.3), "lot": (-1378.4, -1354.8, 607.9, 639.3), "obb": (-1371.6, 623.6)},
    "gli": {"id": "1N1E36CB-13300-B1", "brief": (-1190.3, -1724.6), "lot": (-1202.2, -1170.8, -1748.1, -1717.9), "obb": (-1190.9, -1724.8)},
}

# ------------------------------------------------------------------------------------------------ survey data
_r = math.radians(LAT0)
KX = 111412.84 * math.cos(_r) - 93.5 * math.cos(3 * _r)                                            # metres per degree, as LocalProjection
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
    want = {s["id"] for s in SITES.values()}; out = {}
    for f in json.loads((ROOT / "data/buildings.geojson").read_text())["features"]:
        p = f["properties"]
        if p.get("BLDG_ID") in want:
            ring = [((c[0] - LON0) * KX, -(c[1] - LAT0) * KY) for c in f["geometry"]["coordinates"][0]][:-1]
            out[p["BLDG_ID"]] = {"ring": ring, "surf": p["SURF_ELEV"] * .3048, "max": p["MAX_HEIGHT"] * .3048, "avg": p["AVG_HEIGHT"] * .3048}
    assert set(out) == want, want - set(out); return out


FOOT = load_footprints()


# ------------------------------------------------------------------------------------------------ colours and vectors
def srgb(r, g, b):
    f = lambda c: (c / 255.0) / 12.92 if c <= 10.31 else ((c / 255.0 + 0.055) / 1.055) ** 2.4
    return (f(r), f(g), f(b), 1.0)


WHITE, OFFW, CREAM = (1.0, 1.0, 1.0, 1.0), srgb(238, 238, 234), srgb(236, 224, 196)
BLACK, CHAR, DARK, STEELG = srgb(28, 29, 32), srgb(64, 66, 72), srgb(46, 48, 54), srgb(150, 154, 160)
ALU, CHROME, GALV = srgb(196, 199, 203), srgb(232, 234, 238), srgb(176, 180, 184)
SAFETY, YLINE, WLINE = srgb(246, 198, 32), srgb(240, 190, 52), srgb(240, 240, 236)
TAN, SLATE = srgb(196, 176, 146), srgb(112, 128, 126)                                               # mansards: the photograph, the Division ortho
PRED, PBLUE, PGREEN = srgb(206, 32, 46), srgb(30, 62, 146), srgb(20, 92, 58)
GREEN, GREEN2 = srgb(84, 128, 66), srgb(108, 148, 80)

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
WALLS = {"BRICK": (768, 3.84, 10.24, True), "CMU": (512, 3.6, 12.8, True), "STUCCO": (512, 4.0, 16.0, True), "FENCE": (256, 1.9, 15.2, False)}
TRIM = {"SEAM": (64, .5, 12.8, False), "CONC": (256, 2.0, 16.0, True), "PAINT": (64, .5, 16.0, False), "METAL": (64, .5, 16.0, False), "STEEL": (64, .5, 16.0, False), "RUBBER": (32, .1, 6.4, False),
        "FLOOR": (384, 3.6, 19.2, True), "CEIL": (256, 2.4, 19.2, True), "INWALL": (64, .5, 16.0, False), "ROOF": (384, 6.0, 32.0, True), "ASPHALT": (256, 4.0, 32.0, True), "MULCH": (128, 1.0, 16.0, True), "BARK": (32, .25, 16.0, True)}
BANDS = dict(WALLS, **TRIM)


def _rows(bands):
    y, out = 0, {}
    for k, b in bands.items():
        out[k] = (y, y + b[0]); y += b[0]
    assert y == N, y
    return out


ROWS = dict(_rows(WALLS), **_rows(TRIM))
# Signage sheet: pixel rectangles (x, y, w, h), y down. TARTAN runs the full width, so it repeats along a fascia.
REG = {"TARTAN": (0, 0, 2048, 256), "MAIN": (0, 256, 1400, 200), "WORD": (0, 456, 1024, 236), "POLE": (1400, 256, 400, 436), "LOGO": (1800, 256, 248, 248), "STRIPE": (1800, 504, 248, 64), "PUSH": (1800, 568, 248, 124),
       "KASH": (1024, 456, 376, 120), "ADDR": (1024, 576, 376, 116), "COOLER": (0, 700, 1024, 384), "SHELF": (1024, 700, 1024, 256), "ICE": (1024, 956, 384, 384), "NEWS": (1408, 956, 640, 256),
       "POST0": (0, 1084, 256, 320), "POST1": (256, 1084, 256, 320), "POST2": (512, 1084, 256, 320), "POST3": (768, 1084, 256, 320), "NEON": (1408, 1212, 320, 160), "LOTTO": (1728, 1212, 320, 160),
       "HOURS": (0, 1404, 192, 192), "ADA": (192, 1404, 192, 192), "GRILLE": (384, 1404, 192, 192), "FAN": (576, 1404, 192, 192), "ATM": (768, 1404, 192, 256), "TOBACCO": (1024, 1372, 640, 256), "COFFEE": (1664, 1372, 384, 256),
       "TILL": (1024, 1628, 192, 128), "METER": (1216, 1628, 192, 256), "PAVE": (0, 1660, 256, 256), "STEELDOOR": (256, 1660, 160, 320), "CURTAIN": (1664, 1628, 384, 320), "HEADER": (416, 1660, 600, 90), "VAN": (1408, 1628, 192, 256)}
SWATCH = {n: i for i, n in enumerate(["white", "led", "warm", "red", "yellow", "green", "ice", "black", "blue", "cream"])}

# ------------------------------------------------------------------------------------------------ mesh buckets
SITE, OBJ, BUCKETS, MARK, SHELL, DROPPED, RNG = "", "", {}, [], [], 0, random.Random(9)


def part(name):
    global OBJ
    OBJ = f"Plaid_{SITE}_{name}"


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

def window(w, a, b, c, d, n, col, transom=None):
    """Fixed storefront glazing: n lights, optional transom bar at height transom."""
    f = .06
    for v in (c, d - f): w.b("METAL", a, b, v, v + f, -.17, -.06, col, ends=False, bottom=True, back=True)
    if transom: w.b("METAL", a + f, b - f, transom, transom + f, -.17, -.06, col, ends=False, bottom=True, back=True)
    for k in range(n + 1): u = a + (b - a - f) * k / n; w.b("METAL", u, u + f, c + f, d - f, -.17, -.06, col, top=False, back=True)
    glass(w.r(a + f, b - f, c + f, d - f, -.12), w.n)


def doors(w, a, b, c, d, col):
    """Pair of aluminium swing doors under a transom light."""
    f = .07; t = min(d - .30, c + 2.15); W = (b - a - 2 * f) / 2
    for v0, v1 in ((d - f, d), (t - .08, t)): w.b("METAL", a + f, b - f, v0, v1, -.19, -.04, col, ends=False, bottom=True, back=True)
    for u in (a, b - f): w.b("METAL", u, u + f, c, d, -.19, -.04, col, top=False, back=True)
    glass(w.r(a + f, b - f, t, d - f, -.12), w.n)
    for x in (a + f, a + f + W):
        y = x + W; w.b("METAL", x, y, c + .02, c + .26, -.14, -.08, col, ends=False, back=True); w.b("METAL", x, y, t - .17, t - .08, -.14, -.08, col, ends=False, top=False, bottom=True, back=True)
        for u in (x, y - .07): w.b("METAL", u, u + .07, c + .26, t - .17, -.14, -.08, col, top=False, back=True)
        glass(w.r(x + .07, y - .07, c + .26, t - .17, -.11), w.n); w.b("METAL", x + .05, y - .05, c + 1.0, c + 1.06, -.08, -.03, CHROME, bottom=True)
    w.b("METAL", a + f, b - f, c - .02, c + .006, -T_W, .02, GALV, ends=False)


def side(w, u, d0, d1, s):
    """Wall frame at right angles to w through u, facing +u (s = 1) or -u (s = -1), between depths d0 < d1."""
    a, b = (d1, d0) if s > 0 else (d0, d1); return Wall(w.p(u, 0, a)[::2], w.p(u, 0, b)[::2])


def coping(w, u0, u1, top, deck, col, face, fcol, ends=True):
    """Metal parapet cap with a drip on both sides, and the inner face down to the roof."""
    part("Building"); w.b("METAL", u0, u1, top, top + .08, -.30, .05, col, ends=ends, bottom=True, back=True); skin(face, w.r(u0, u1, deck, top, -.25), tint(fcol, .86), sc(w.n, -1))


def wallrun(w, u0, u1, v0, v1, ops, band, col, wains=None, collide=True):
    """One stretch of outside wall with its openings, reveals, frames, glass and colliders.
    ops: (u0, u1, v0, v1, kind, lights); kind: glass, door, steel. wains: height up to which a stucco wall is brick."""
    part("Building")
    for a, b, bd, c in ((v0, wains, "BRICK", WHITE), (wains, v1, band, col)) if wains else ((v0, v1, band, col),): panels(w, u0, u1, a, b, [(o[0], o[1], max(a, o[2]), min(b, o[3])) for o in ops if o[2] < b and o[3] > a], lambda p, q, r, s: w.q(bd, p, q, r, s, 0, c))
    if wains:                                          # cast cap on the brick, broken at the openings
        for a, b in zip([u0] + sorted(o[1] for o in ops), sorted(o[0] for o in ops) + [u1]): w.b("CONC", a, b, wains - .04, wains + .05, 0, .05, OFFW, bottom=True)
    for a, b, c, d, kind, n in ops:
        for u, o in ((a, w.u), (b, sc(w.u, -1))): skin("PAINT", [w.p(u, c, 0), w.p(u, c, -T_W), w.p(u, d, -T_W), w.p(u, d, 0)], CHAR, o)
        skin("PAINT", [w.p(a, d, 0), w.p(b, d, 0), w.p(b, d, -T_W), w.p(a, d, -T_W)], CHAR, (0, -1, 0))
        if kind == "glass": w.b("PAINT", a, b, c, c + .30, -.17, -.05, BLACK, ends=False, back=True); window(w, a, b, c + .30, d, n, BLACK)
        elif kind == "door": doors(w, a, b, c, d, BLACK)
        elif kind == "steel": S("STEELDOOR", w.r(a, b, c, d, -.08))
    if not collide: return
    u = u0
    for a, b, c, d in sorted((o[0], o[1], o[2], o[3]) for o in ops if o[4] == "door") + [(u1, u1, v1, v1)]:
        if a - u > .05: solid(w, u, a, v0, v1, -T_W, 0)
        if b > a: solid(w, a, b, d, v1, -T_W, 0)
        u = b


# ------------------------------------------------------------------------------------------------ canopy: soffit, mansard, tartan fascia
def tartan(w, u0, u1, v0, v1, d):
    """Plaid cloth-pattern panel, one sett tall, repeating along the wall at its true proportions."""
    W = (v1 - v0) * 8; y0, h = REG["TARTAN"][1], REG["TARTAN"][3]; a, b = 1 - (y0 + h - 1.5) / N, 1 - (y0 + 1.5) / N
    emit("Signage", w.r(u0, u1, v0, v1, d), [(u0 / W, a), (u1 / W, a), (u1 / W, b), (u0 / W, b)], WHITE)


def lean(st, v): return RUN * (v - st.sof) / (st.top - st.sof)


def mansard(st, w, a0, a1, b0, b1, D, col, ribs):
    """Standing-seam slope from the eave (a0..a1 at depth D) up to the cap (b0..b1, RUN further back)."""
    part("Canopy"); s, t = st.sof, st.top; f = lambda u, v, k: w.p(u, v, D - k); T("SEAM", [f(a0, s, 0), f(a1, s, 0), f(b1, t, RUN), f(b0, t, RUN)], col, axis=w.u)
    T("METAL", [f(a0, s - .09, 0), f(a1, s - .09, 0), f(a1, s, 0), f(a0, s, 0)], tint(col, .7), w.n)
    T("METAL", [f(b0, t, RUN), f(b1, t, RUN), f(b1, t + .03, RUN + .16), f(b0, t + .03, RUN + .16)], tint(col, .85), UP); T("SEAM", [f(b0, t + .03, RUN + .16), f(b1, t + .03, RUN + .16), f(b1, st.roof - .05, RUN + .16), f(b0, st.roof - .05, RUN + .16)], tint(col, .7), sc(w.n, -1))
    n = int((min(a1, b1) - max(a0, b0)) / ribs) if ribs else 0
    for k in range(1, n): u = max(a0, b0) + k * ribs; beam("METAL", f(u, s, -.005), f(u, t, RUN - .005), .035, .05, tint(col, .9))


def canopy(st, lights, e=None, ribs=0.0, col=TAN):
    """Roofed walk in front of the shop. e: overhang on the left-hand wall, where the mansard turns the corner."""
    w, D, s, a, b = st.w, st.D, st.sof, st.ca, st.cb; L = -e if e else a
    mansard(st, w, L, b, RUN - e if e else a, b, D, col, ribs); part("Canopy"); T("PAINT", [w.p(L, s - .08, 0), w.p(b, s - .08, 0), w.p(b, s - .08, D), w.p(L, s - .08, D)], OFFW, (0, -1, 0))
    for u, sg in ((a, -1), (b, 1)):                    # closed ends, carried back over the roof as on the Division ortho
        if e and sg < 0: continue
        o = sc(w.u, sg); x = u + sg * .02; T("SEAM", [w.p(x, s - .09, 0), w.p(x, s - .09, D), w.p(x, st.top, D - RUN), w.p(x, st.top, 0)], tint(col, .92), o)
        T("SEAM", [w.p(x, st.roof - .05, -1.3), w.p(x, st.roof - .05, 0), w.p(x, st.top, 0), w.p(x, st.top, -1.3)], tint(col, .92), o); i = u - sg * .14; z = D - RUN - .16
        T("SEAM", [w.p(i, st.roof - .05, -1.3), w.p(i, st.roof - .05, z), w.p(i, st.top + .03, z), w.p(i, st.top + .03, -1.3)], tint(col, .7), sc(o, -1)); T("METAL", [w.p(x, st.top + .03, -1.3), w.p(x, st.top + .03, z), w.p(i, st.top + .03, z), w.p(i, st.top + .03, -1.3)], tint(col, .85), UP)
        T("SEAM", [w.p(x, st.roof - .05, -1.3), w.p(i, st.roof - .05, -1.3), w.p(i, st.top + .03, -1.3), w.p(x, st.top + .03, -1.3)], tint(col, .8), sc(w.n, -1))
    T("ROOF", [w.p(max(L, a), st.roof, 0), w.p(b, st.roof, 0), w.p(b, st.roof, D - RUN - .1), w.p(max(L, a), st.roof, D - RUN - .1)], WHITE, UP)
    for k in range(lights): u = a + (b - a) * (k + .5) / lights; w.b("METAL", u - .34, u + .34, s - .13, s - .08, D * .5 - .18, D * .5 + .18, OFFW, top=False); E("led", [w.p(u + p * .30, s - .135, D * .5 + q * .14) for p, q in ((-1, -1), (1, -1), (1, 1), (-1, 1))], (0, -1, 0))
    solid(w, a, b, s - .08, st.top, max(0, D - .9), D)


def tartan_fascia(st, u0, u1, v0, v1):
    """Illuminated plaid sign band across the foot of the mansard, with a light line above and below."""
    w, D = st.w, st.D; part("Canopy"); w.b("METAL", u0, u1, v0 - .07, v1 + .07, D - lean(st, v1) - .05, D + .05, OFFW, bottom=True); part("Signs"); tartan(w, u0 + .05, u1 - .05, v0, v1, D + .055)
    for v in (v0 - .05, v1 + .015): w.q("*white", u0 + .05, u1 - .05, v, v + .035, D + .054)
    for u, s in ((u0, -1), (u1, 1)):                   # returns on the canopy ends
        if abs(u - (st.ca if s < 0 else st.cb)) > .01: continue
        f = side(w, u, .06, D + .05, s); part("Canopy"); f.b("METAL", 0, f.L, v0 - .07, v1 + .07, 0, .06, OFFW, bottom=True); part("Signs"); tartan(f, .05, f.L - .05, v0, v1, .065)


def cabinet(w, reg, u, v0, h, d0, d1, rim=ALU):
    """Internally lit sign box centred at u. Returns its width."""
    x, y, a, b = REG[reg]; W = h * a / b; part("Signs"); w.b("METAL", u - W / 2 - .05, u + W / 2 + .05, v0 - .05, v0 + h + .05, d0, d1, rim, bottom=True); S(reg, w.r(u - W / 2, u + W / 2, v0, v0 + h, d1 + .005)); return W


def decal(w, reg, u, v, h, d=-.10, sub=(0, 0, 1, 1)):
    x, y, a, b = REG[reg]; W = h * a * (sub[2] - sub[0]) / (b * (sub[3] - sub[1])); part("Signs"); S(reg, w.r(u - W / 2, u + W / 2, v, v + h, d), sub=sub)


def coolers(w, u0, n, F, dw=.8):
    """Glass-door coolers: a lit header over framed doors with stocked shelves behind."""
    part("Interior"); u1 = u0 + n * dw; D = .72; w.b("PAINT", u0 - .05, u1 + .05, F + 2.06, F + 2.40, 0, D + .03, DARK); w.q("*ice", u0, u1, F + 2.14, F + 2.32, D + .034); w.b("METAL", u0 - .05, u1 + .05, F, F + .14, 0, D, CHAR)
    for s, u in ((-1, u0 - .05), (1, u1 + .05)): skin("PAINT", [w.p(u, F + .14, 0), w.p(u, F + .14, D), w.p(u, F + 2.06, D), w.p(u, F + 2.06, 0)], DARK, sc(w.u, s))
    for v in (F + .14, F + 1.99): w.b("METAL", u0, u1, v, v + .07, D - .05, D + .02, ALU, ends=False, bottom=v > F + 1)
    for k in range(n + 1): u = u0 + k * dw; w.b("METAL", u - .03, u + .03, F + .21, F + 1.99, D - .05, D + .02, ALU, top=False)
    for k in range(n): u = u0 + k * dw; a = (k % 6) / 6; S("COOLER", w.r(u + .03, u + dw - .03, F + .2, F + 2.0, D - .22), sub=(a, 0, a + .1665, 1)); glass(w.r(u + .03, u + dw - .03, F + .21, F + 1.99, D), w.n); w.q("METAL", u + .08, u + .11, F + .85, F + 1.35, D + .05, BLACK)
    mark("BOX", w.p((u0 + u1) / 2, F + 1.2, D / 2), (w.u, UP, w.n), (u1 - u0 + .1, 2.4, D))


def hvac(x, z, y, sx=1.5, sz=1.1, h=.62):
    """Packaged rooftop unit on a kerb: louvred long sides and a raised fan."""
    box("METAL", (x, y + .06, z), (sx + .1, .12, sz + .1), GALV, skip="bt"); box("METAL", (x, y + .12 + h / 2, z), (sx, h, sz), OFFW); t = y + .12 + h; r = min(.36, sz * .4)
    for s in (-1, 1): S("GRILLE", [(x - s * sx * .42, y + .2, z + s * (sz / 2 + .004)), (x + s * sx * .42, y + .2, z + s * (sz / 2 + .004)), (x + s * sx * .42, y + .05 + h, z + s * (sz / 2 + .004)), (x - s * sx * .42, y + .05 + h, z + s * (sz / 2 + .004))])
    cyl("METAL", (x - sx * .2, t, z), (x - sx * .2, t + .07, z), r, r, 8, CHAR, False); S("FAN", [(x - sx * .2 + a * r * .92, t + .05, z - b * r * .92) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))])


def roof_vents(pts, y):
    part("Roof")
    for i, (x, z) in enumerate(pts): h = .45 + .1 * (i % 3); tube("METAL", [(x, y - .05, z), (x, y + h, z), (x, y + h, z), (x, y + h + .10, z)], [.06, .06, .13, .04], 4, GALV)


# ------------------------------------------------------------------------------------------------ sales floor
def room(w, u0, u1, RD, F, C, rows, n):
    """Tiled floor, dropped ceiling with strip lights in rows parallel to the glass, lined walls, colliders."""
    part("Interior"); q = lambda v: [w.p(u0, v, -T_W), w.p(u1, v, -T_W), w.p(u1, v, -RD), w.p(u0, v, -RD)]; T("FLOOR", q(F), WHITE, UP); T("CEIL", q(C), WHITE, (0, -1, 0))
    for d in rows:
        for k in range(n): a, b = u0 + (u1 - u0) * (k + .12) / n, u0 + (u1 - u0) * (k + .88) / n; E("white", [w.p(a, C - .02, -d - .14), w.p(b, C - .02, -d - .14), w.p(b, C - .02, -d + .14), w.p(a, C - .02, -d + .14)], (0, -1, 0))
    bk = Wall(w.p(u0, 0, -RD)[::2], w.p(u1, 0, -RD)[::2]); lf, rt = side(w, u0, -RD, -T_W, 1), side(w, u1, -RD, -T_W, -1)
    for k in (bk, lf, rt): k.q("INWALL", 0, k.L, F, C); k.q("*red", 0, k.L, F + 2.44, F + 2.54, .012)
    mark("FLOOR", w.p((u0 + u1) / 2, F - .15, -(RD + T_W) / 2), (w.u, UP, w.n), (u1 - u0 + .2, .30, RD)); solid(bk, 0, bk.L, F, C, -.15, 0); return bk, lf, rt


def gondola(w, u, d0, d1, F, k0, H=1.45):
    """Two-sided snack aisle running away from the glass, with a stocked end cap facing the street."""
    part("Interior"); st = (H - .14) / 4
    for s in (1, -1):
        f = side(w, u, -d1, -d0, s); L = f.L; f.b("METAL", 0, L, F, F + .12, 0, .42, CHAR, ends=False, top=False)
        for k in range(4):
            v, d = F + .14 + st * k, .42 - .04 * k; a = (.13 * (k + k0) + (.07 if s > 0 else 0)) % .4; b = .25 * ((k + k0 + (s > 0)) % 4); f.q("*red" if k % 2 else "*yellow", 0, L, v - .025, v + .015, d + .012)
            S("SHELF", f.r(0, L, v + .015, v + st - .05, d), sub=(a, b, min(1, a + L / 7), b + .25)); skin("PAINT", [f.p(0, v + st - .05, d), f.p(L, v + st - .05, d), f.p(L, v + st - .05, 0), f.p(0, v + st - .05, 0)], CHAR, UP)
    w.b("METAL", u - .43, u + .43, F, F + H, -d0, -d0 + .05, OFFW)
    for k in range(3): S("SHELF", w.r(u - .39, u + .39, F + .12 + k * .44, F + .52 + k * .44, -d0 + .055), sub=((.2 * k + .11 * k0) % .8, .25 * k, (.2 * k + .11 * k0) % .8 + .16, .25 * k + .25))
    solid(w, u - .43, u + .43, F, F + H, -d1, -d0 + .05, "PROP")


def counter(w, u1, d, F, s, full=True):
    """Checkout by the door: counter, till, lottery tickets, and the tobacco wall behind. s: 1 if it stands on the right-hand wall."""
    part("Interior"); a, b = (u1 - 1.75, u1 - 1.10) if s > 0 else (u1 + 1.10, u1 + 1.75); w.b("PAINT", a, b, F, F + 1.0, -d - 2.8, -d, PRED); w.b("STEEL", a - .05, b + .05, F + 1.0, F + 1.05, -d - 2.85, -d + .05, GALV, bottom=True); S("STRIPE", w.r(a, b, F + .62, F + .76, -d + .006))
    f = side(w, u1, -d - 3.0, -d + .1, -s); S("TOBACCO", f.r(.3, 2.9, F + 1.05, F + 2.15, .30)); f.b("PAINT", .25, 2.95, F + .9, F + 2.2, 0, .295, CHAR)
    m = (a + b) / 2
    for k, q in enumerate((.55, 1.9)): w.b("PAINT", m - .2, m + .2, F + 1.05, F + 1.40, -d - q - .1, -d - q, BLACK, back=True); S("TILL", w.r(m - .18, m + .18, F + 1.12, F + 1.37, -d - q + .006), sub=(0, 0, 1, 1))
    if full: decal(w, "LOTTO", m, F + 1.5, .22, -d - .10)
    solid(w, a, b, F, F + 1.05, -d - 2.8, -d, "PROP")


def coffee(f, u0, L, F):
    """Coffee, slush and hot-food bar along a side wall."""
    part("Interior"); f.b("PAINT", u0, u0 + L, F, F + .9, 0, .65, CHAR); f.b("STEEL", u0 - .03, u0 + L + .03, F + .9, F + .94, 0, .68, GALV); S("COFFEE", f.r(u0 + .05, u0 + L - .05, F + .95, F + .95 + (L - .1) * 256 / 384, .32)); f.b("PAINT", u0 + .03, u0 + L - .03, F + .94, F + .97 + (L - .1) * 256 / 384, 0, .315, BLACK); solid(f, u0, u0 + L, F, F + 1.6, 0, .65, "PROP")


# ------------------------------------------------------------------------------------------------ pavement furniture
def ice_chest(w, u, d, y):
    """Outdoor merchandiser for bagged ice."""
    part("Props"); w.b("PAINT", u - .93, u + .93, y + .08, y + 1.93, d, d + .80, OFFW); w.b("RUBBER", u - .88, u + .88, y - .1, y + .08, d + .04, d + .76, BLACK, top=False); S("ICE", w.r(u - .92, u + .92, y + .09, y + 1.92, d + .806)); w.b("METAL", u - .05, u + .05, y + .95, y + 1.22, d + .80, d + .85, CHROME, bottom=True); solid(w, u - .93, u + .93, y, y + 1.93, d, d + .80, "PROP")


def news_boxes(w, u, d, y, n=4):
    """Row of street paper boxes on pedestals."""
    part("Props"); cols = (PBLUE, srgb(214, 60, 36), SAFETY, srgb(40, 132, 84))
    for k in range(n):
        a = u + .50 * k; w.b("PAINT", a, a + .43, y + .34, y + 1.16, d, d + .40, cols[k], bottom=True); S("NEWS", w.r(a + .015, a + .415, y + .36, y + 1.14, d + .405), sub=(k / 4, 0, k / 4 + .25, 1)); w.b("METAL", a + .14, a + .29, y, y + .34, d + .12, d + .28, CHAR, top=False); w.b("METAL", a + .05, a + .38, y, y + .03, d + .03, d + .37, CHAR)
    solid(w, u, u + .5 * n - .07, y, y + 1.16, d, d + .40, "PROP")


def trash_can(w, u, d, y, col=PBLUE, lid=PRED):
    part("Props"); c = lambda h: w.p(u, y + h, d); cyl("PAINT", c(0), c(.84), .26, .29, 10, col, False); tube("PAINT", [c(.84), c(.92), c(.93), c(1.12)], [.31, .31, .30, .12], 10, lid); skin("PAINT", [add(c(1.12), (.12 * math.cos(.6283 * k), 0, .12 * math.sin(.6283 * k))) for k in range(10)], lid, UP)
    S("PUSH", w.r(u - .12, u + .12, y + .945, y + 1.065, d + .31)); mark("PROP", c(.56), AXES, (.6, 1.12, .6))


def bollard(w, u, d, y, h=1.05, n=8):
    part("Props"); c = lambda k: w.p(u, y + k, d); tube("PAINT", [c(-.1), c(h), c(h + .06)], [.085, .085, .04], n, SAFETY, False); skin("PAINT", [add(c(h + .06), (.04 * math.cos(6.2832 * k / n), 0, .04 * math.sin(6.2832 * k / n))) for k in range(n)], SAFETY, UP); tube("RUBBER", [c(.78), c(.88)], .095, n, srgb(206, 32, 46)); mark("BOLLARD", c(0), AXES, (.18, h, .18))


def wheel_stop(w, u, d, y, L=1.75):
    """Yellow concrete stop with chamfered top."""
    part("Props"); P = lambda a, h, q: w.p(u + a, y + h, d + q); k = L / 2; f = [P(-k, -.05, .09), P(k, -.05, .09), P(k, .08, .09), P(-k, .08, .09)]; T("CONC", f, SAFETY, w.n); T("CONC", [P(-k, -.05, -.09), P(k, -.05, -.09), P(k, .08, -.09), P(-k, .08, -.09)], SAFETY, sc(w.n, -1))
    T("CONC", [P(-k, .08, .09), P(k, .08, .09), P(k, .13, .05), P(-k, .13, .05)], SAFETY, add(UP, w.n)); T("CONC", [P(-k, .08, -.09), P(k, .08, -.09), P(k, .13, -.05), P(-k, .13, -.05)], SAFETY, sub(UP, w.n)); T("CONC", [P(-k, .13, .05), P(k, .13, .05), P(k, .13, -.05), P(-k, .13, -.05)], SAFETY, UP)
    for s in (-1, 1): T("CONC", [P(s * k, -.05, .09), P(s * k, .08, .09), P(s * k, .13, .05), P(s * k, .13, -.05), P(s * k, .08, -.09), P(s * k, -.05, -.09)], tint(SAFETY, .9), sc(w.u, s))
    solid(w, u - k, u + k, y, y + .13, d - .09, d + .09, "PROP")


def ada_post(w, u, d, y):
    part("Props"); tube("METAL", [w.p(u, y - .1, d), w.p(u, y + 2.15, d)], .03, 5, GALV, True); w.b("METAL", u - .17, u + .17, y + 1.36, y + 2.12, d + .03, d + .045, GALV, back=True); S("ADA", w.r(u - .16, u + .16, y + 1.79, y + 2.11, d + .05)); S("VAN", w.r(u - .15, u + .15, y + 1.38, y + 1.77, d + .05)); mark("POLE", w.p(u, y, d), AXES, (.2, 2.15, .2))


def bike_rack(w, u, d, y):
    part("Props"); P = lambda a, h: w.p(u, y + h, d + a); tube("METAL", [P(-.38, -.05), P(-.38, .66), P(-.26, .84), P(.26, .84), P(.38, .66), P(.38, -.05)], .03, 5, GALV); mark("PROP", P(0, .42), (w.u, UP, w.n), (.10, .84, .82))


def meter(w, u, v, h=1.0):
    """Electric service: meter panel, conduit up the wall."""
    part("Props"); W = h * .75; w.b("METAL", u - W / 2, u + W / 2, v, v + h, 0, .22, STEELG, bottom=True); S("METER", w.r(u - W / 2 + .01, u + W / 2 - .01, v + .01, v + h - .01, .225)); tube("METAL", [w.p(u, v + h, .1), w.p(u, v + h + 1.1, .1)], .035, 5, GALV); solid(w, u - W / 2, u + W / 2, v, v + h, 0, .22, "PROP")


def flood(w, u, v):
    """Wall flood lamp."""
    part("Props"); w.b("METAL", u - .17, u + .17, v - .13, v + .07, .0, .22, DARK, bottom=True); w.q("*warm", u - .14, u + .14, v - .10, v + .03, .226)


def downspout(w, u, v0, v1, col):
    """Rain leader with a conductor head under the parapet."""
    part("Props"); tube("METAL", [w.p(u, v1, .07), w.p(u, v0 + .12, .07), w.p(u, v0, .20)], .045, 6, col); w.b("METAL", u - .13, u + .13, v1 - .04, v1 + .20, .0, .17, col, bottom=True)


def drink_stack(w, u, d, F, k):
    """Floor display of twelve-packs inside the glass, three cartons wide, stepped."""
    part("Interior")
    for j, (n, h) in enumerate(((3, .28), (3, .28), (2, .28), (1, .28))):
        for i in range(n): a = u - .21 * n + .42 * i; w.b("PAINT", a + .01, a + .41, F + .28 * j, F + .28 * j + h - .01, -d - .28, -d, (PRED, PBLUE, PGREEN, SAFETY)[(k + j) % 4]); S("SHELF", w.r(a + .03, a + .39, F + .28 * j + .03, F + .28 * j + h - .04, -d + .004), sub=((.1 * (k + j)) % .8, .25 * ((k + j) % 4), (.1 * (k + j)) % .8 + .05, .25 * ((k + j) % 4) + .25))
    solid(w, u - .63, u + .63, F, F + 1.1, -d - .28, -d, "PROP")


def pole_sign(x, z, y, t, h0=3.5, W=2.2):
    """Two-faced lit pole sign: flag and name over a strip of tartan. t: yaw of the front face."""
    R = yaw(t); H = W * 436 / 400; f = Wall((x - R[0][0] * W / 2, z - R[0][2] * W / 2), (x + R[0][0] * W / 2, z + R[0][2] * W / 2)); b = Wall(f.p(W, 0)[::2], f.p(0, 0)[::2]); part("Signs")
    f.b("METAL", -.06, W + .06, y + h0 - .06, y + h0 + H + .60, -.16, .16, OFFW, bottom=True, back=True)
    for w in (f, b): S("POLE", w.r(0, W, y + h0 + .54, y + h0 + .54 + H, .165)); tartan(w, 0, W, y + h0, y + h0 + .48, .165)
    part("Props"); tube("METAL", [(x, y - .4, z), (x, y + h0 - .05, z)], .13, 8, OFFW); box("CONC", (x, y + .02, z), (.7, .36, .7), OFFW); mark("POLE", (x, y, z), AXES, (.3, h0 + H + .6, .3)); mark("PROP", (x, y + .1, z), AXES, (.7, .3, .7))


# ------------------------------------------------------------------------------------------------ aprons, paint, planting
class Lot:
    """Private asphalt between the shop walk and the public pavement. strips: lists of (depth, u0, u1); knots: u of the mesh columns.
    The surface leaves the DEM at the lot edge and rises to the walk over EASE metres, as the real lots are graded."""
    EASE = 6.0

    def __init__(s, st, strips, knots):
        s.st, s.w, s.strips = st, st.w, strips; lo, hi = min(r[1] for q in strips for r in q), max(r[2] for q in strips for r in q); k = sorted({lo, hi} | {x for x in knots if lo < x < hi}); s.k = [k[0]]
        for b in k[1:]: a = s.k[-1]; n = max(1, math.ceil((b - a) / 4.2)); s.k += [a + (b - a) * (i + 1) / n for i in range(n)]
        s.end = max(r[0] for q in strips for r in q); s.lo, s.hi = lo, hi

    def span(s, d):
        q = [(a[1] + (b[1] - a[1]) * (d - a[0]) / (b[0] - a[0]), a[2] + (b[2] - a[2]) * (d - a[0]) / (b[0] - a[0])) for r in s.strips for a, b in zip(r, r[1:]) if a[0] - 1e-6 <= d <= b[0] + 1e-6]; return min(a for a, b in q), max(b for a, b in q)

    def raw(s, u, d):
        p = s.w.p(u, 0, d); g = dem(p[0], p[2]) + LOT; a, b = s.span(d); k = max(0.0, min(1.0, min(u - a, b - u, s.end - d) / s.EASE)); return g + k * max(0.0, s.st.walk(u) - .14 - g)

    def row(s, r, u):
        """Height on one mesh row: straight between its columns."""
        q = sorted({min(max(x, r[1]), r[2]) for x in s.k}); u = min(max(u, q[0]), q[-1]); i = max(0, min(len(q) - 2, next((j for j, x in enumerate(q) if x > u + 1e-9), len(q)) - 1)); a, b = q[i], q[i + 1]; ya, yb = s.raw(a, r[0]), s.raw(b, r[0]); return ya + (yb - ya) * (u - a) / (b - a)

    def y(s, u, d):
        for q in s.strips:
            for a, b in zip(q, q[1:]):
                if a[0] - 1e-6 <= d <= b[0] + 1e-6 and a[1] - .3 <= u <= a[2] + .3: t = (d - a[0]) / (b[0] - a[0]); return s.row(a, u) * (1 - t) + s.row(b, u) * t
        p = s.w.p(u, 0, d); return dem(p[0], p[2]) + LOT

    def build(s):
        part("Apron"); w = s.w; c = lambda u, r: min(max(u, r[1]), r[2])
        for q in s.strips:
            for a, b in zip(q, q[1:]):
                for k0, k1 in zip(s.k, s.k[1:]):
                    P = [(c(k0, b), b), (c(k1, b), b), (c(k1, a), a), (c(k0, a), a)]; X = [w.p(u, s.row(r, u), r[0]) for u, r in P]; T("ASPHALT", X, WHITE, UP, w.u); W = [max(P[1][0] - P[0][0], P[2][0] - P[3][0]), b[0] - a[0]]
                    if W[0] < .05: continue
                    m = sc(add(add(X[0], X[1]), add(X[2], X[3])), .25); n = normal(X); up = unit(n if n[1] > 0 else sc(n, -1)); ux = unit(comb(w.u, (-dot(w.u, up), up))); mark("FLOOR", comb(m, (-.15, up)), (ux, up, cross(ux, up)), (W[0], .30, W[1]))
                for e, o in ((1, -1), (2, 1)): p, r = w.p(a[e], s.row(a, a[e]), a[0]), w.p(b[e], s.row(b, b[e]), b[0]); T("CONC", [add(p, (0, -.35, 0)), add(r, (0, -.35, 0)), r, p], STEELG, sc(w.u, o))
            r = q[-1]
            for k0, k1 in zip(s.k, s.k[1:]): p, t = (w.p(c(k, r), s.row(r, c(k, r)), r[0]) for k in (k0, k1)); T("CONC", [add(p, (0, -.35, 0)), add(t, (0, -.35, 0)), t, p], STEELG, w.n)

    def paint(s, u0, u1, d0, d1, col=YLINE, lift=.022):
        """Painted bar square to the shop, cut at the mesh columns so it lies on the asphalt."""
        part("Paint"); w = s.w; U = [u0] + [k for k in s.k if u0 + .2 < k < u1 - .2] + [u1]
        for a, b in zip(U, U[1:]): T("PAINT", [w.p(a, s.y(a, d1) + lift, d1), w.p(b, s.y(b, d1) + lift, d1), w.p(b, s.y(b, d0) + lift, d0), w.p(a, s.y(a, d0) + lift, d0)], col, UP)

    def hatch(s, u0, u1, d0, d1, n, col=WLINE):
        """Access aisle: outline and slanted bars, which stop short of the kerb ramp."""
        for a in (u0, u1 - .1): s.paint(a, a + .1, d0, d1, col)
        s.paint(u0 + .1, u1 - .1, d1 - .1, d1, col); part("Paint"); w = s.w; d0 += 1.25; st = (d1 - d0 - .6) / n; f = lambda u, d: w.p(u, s.y(u, d) + .024, d)
        for k in range(n): d = d0 + .12 + k * st; T("PAINT", [f(u0 + .1, d + .55), f(u1 - .1, d + .12), f(u1 - .1, d), f(u0 + .1, d + .43)], col, UP)

    def symbol(s, u, d, W=1.5):
        f = lambda a, b: s.w.p(u + a, s.y(u + a, d + b) + .026, d + b); k = W / 2; part("Paint"); S("PAVE", [f(-k, k), f(k, k), f(k, -k), f(-k, -k)])


def walkway(st, u0, u1, d1, knots):
    """Concrete walk under the canopy, following st.walk, with a kerb face to the asphalt."""
    w = st.w; U = sorted({u0, u1} | {k for k in knots if u0 < k < u1})
    for a, b in zip(U, U[1:]):
        part("Apron"); ya, yb = st.walk(a), st.walk(b); T("CONC", [w.p(a, ya, d1), w.p(b, yb, d1), w.p(b, yb, 0), w.p(a, ya, 0)], OFFW, UP, w.u); T("PAINT", [w.p(a, ya - .34, d1), w.p(b, yb - .34, d1), w.p(b, yb, d1), w.p(a, ya, d1)], SAFETY, w.n)
        ux = unit(sub(w.p(b, yb, 0), w.p(a, ya, 0))); up = cross(w.n, ux); m = w.p((a + b) / 2, (ya + yb) / 2, d1 / 2); mark("FLOOR", comb(m, (-.15, up)), (ux, up, w.n), ((b - a) * 1.001, .30, d1))
    for u, s in ((u0, -1), (u1, 1)): T("CONC", [w.p(u, st.walk(u) - .9, 0), w.p(u, st.walk(u) - .9, d1), w.p(u, st.walk(u), d1), w.p(u, st.walk(u), 0)], tint(OFFW, .9), sc(w.u, s))


def kerb_ramp(st, lot, u, d1, W=1.3, L=1.25, domes=True):
    """Flared wedge from the asphalt up to the walk, with a tactile strip at the top."""
    w = st.w; a, b = u - W / 2, u + W / 2; part("Apron"); P = [w.p(a, lot.y(a, d1 + L) + .03, d1 + L), w.p(b, lot.y(b, d1 + L) + .03, d1 + L), w.p(b, st.walk(b) + .004, d1), w.p(a, st.walk(a) + .004, d1)]; T("CONC", P, OFFW, UP, w.u)
    for e, o, i, j in ((a, -1, 3, 0), (b, 1, 2, 1)): T("CONC", [P[i], P[j], w.p(e + o * .35, lot.y(e, d1) + .03, d1)], tint(OFFW, .94), UP)
    X = [P[3], P[2], P[1], P[0]]; n = normal(P); up = unit(n if n[1] > 0 else sc(n, -1)); ux = unit(comb(w.u, (-dot(w.u, up), up))); mark("FLOOR", comb(sc(add(add(X[0], X[1]), add(X[2], X[3])), .25), (-.15, up)), (ux, up, cross(ux, up)), (W, .30, L))
    y = lambda u_: st.walk(u_) + .010; T("PAINT", [w.p(a, y(a), d1 - .02), w.p(b, y(b), d1 - .02), w.p(b, y(b), d1 - .62), w.p(a, y(a), d1 - .62)], SAFETY, UP)
    if domes:
        for i in range(5):
            for j in range(3): x = a + W * (i + .5) / 5; c = w.p(x, y(x), d1 - .12 - .2 * j); q = [add(c, (.05 * math.cos(1.5708 * k), 0, .05 * math.sin(1.5708 * k))) for k in range(4)]; [skin("PAINT", [q[k], q[(k + 1) % 4], add(c, (0, .025, 0))], tint(SAFETY, .9), (q[k][0] + q[(k + 1) % 4][0] - 2 * c[0], .1, q[k][2] + q[(k + 1) % 4][2] - 2 * c[2])) for k in range(4)]


def bed(w, ring, h, kerb=True):
    """Bark-mulch planting bed: a convex ring of (u, d), h(u, d) its surface."""
    part("Planting"); P = [w.p(u, h(u, d) + .05, d) for u, d in ring]; m = sc(tuple(sum(p[k] for p in P) for k in range(3)), 1 / len(P))
    for a, b in zip(P, P[1:] + P[:1]): T("MULCH", [a, b, m], WHITE, UP, w.u)
    if kerb:
        for a, b in zip(P, P[1:] + P[:1]): beam("CONC", a, b, .15, .16, OFFW, True)


def shrub(w, u, d, y, r, h, col):
    part("Planting"); blob(w.p(u, y - .05, d), r, h, col, 9 if r > .8 else 7); mark("PROP", w.p(u, y + h / 2, d), AXES, (1.4 * r, h, 1.4 * r))


# ------------------------------------------------------------------------------------------------ the four stores
class Store:
    """w: storefront line, left to right from outside, d outward. D: depth of the canopy, which ends on the surveyed outline between ca and cb."""
    def __init__(s, key, A, B, C, Dd, D, ca, cb, walk):
        global SITE
        SITE = key.capitalize(); s.key, s.foot = key, FOOT[SITES[key]["id"]]; s.w = Wall(A, B); s.L = s.w.L; s.D, s.ca, s.cb = D, ca, cb; s.right, s.back, s.left = Wall(B, C), Wall(C, Dd), Wall(Dd, A); s.ring = [A, B, C, Dd]; SHELL[:] = s.ring
        s.low = min(dem(a[0] + (b[0] - a[0]) * k / 32, a[1] + (b[1] - a[1]) * k / 32) for r in (s.ring, s.foot["ring"]) for a, b in zip(r, r[1:] + r[:1]) for k in range(32)); s.base = s.low - BURY; s.nodes = walk

    def walk(s, u):
        n = s.nodes; return next((a[1] + (b[1] - a[1]) * (u - a[0]) / (b[0] - a[0]) for a, b in zip(n, n[1:]) if u <= b[0]), n[-1][1]) if u > n[0][0] else n[0][1]

    def levels(s, F, sof, top, deck=.55, cap=.25):
        s.F, s.sof, s.top, s.roof, s.cap = F, sof, top, top - deck, top - cap

    def ground(s, u, d=0.0): p = s.w.p(u, 0, d); return dem(p[0], p[2])

    def shell(s, front, band, col, wains=None, lids=("right", "back", "left"), doors_=()):
        """Body of the shop: storefront wall, three plain walls down to the foundation, parapets, roof."""
        w = s.w; wallrun(w, max(0, s.ca), min(s.L, s.cb), s.base, s.sof, front, band, col)
        for a, b in ((0, s.ca), (s.cb, s.L)):          # shoulders beside the canopy
            if b - a > .1: wallrun(w, a, b, s.base, s.cap, [], band, col, wains); coping(w, a, b, s.cap + .006, s.roof, OFFW, "STUCCO", OFFW)
        for n in ("right", "back", "left"):
            k = getattr(s, n); ops = [o[1] for o in doors_ if o[0] == n]; t = s.cap if n in lids else s.sof; wallrun(k, 0, k.L, s.base, t, ops, band, col, wains)
            if n in lids: coping(k, 0, k.L, s.cap + (.006 if n == "back" else 0), s.roof, OFFW, "STUCCO", OFFW)
        part("Building"); T("ROOF", [(p[0], s.roof, p[1]) for p in s.ring], WHITE, UP); Z = s.right.L; mark("FLOOR", w.p(s.L / 2, s.roof - .125, -Z / 2), (w.u, UP, w.n), (s.L - .1, .25, Z - .1))

    def lining(s, u0, u1, ops): part("Interior"); panels(s.w, u0, u1, s.F, s.sof, ops, lambda a, b, c, d: skin("INWALL", s.w.r(a, b, c, d, -T_W), WHITE, sc(s.w.n, -1)))


def light(o, k): return o[0] + (o[1] - o[0]) * (k + .5) / o[5]


def dress(w, ops, F, top, seed):
    """Sale posters along the head of the glass, one in every other light, and the red and white dado stripe, as on the downtown store."""
    for i, o in enumerate(ops):
        part("Signs"); S("STRIPE", w.r(o[0] + .07, o[1] - .07, F + .62, F + .76, -.112))
        for k in range((i + seed) % 2, o[5], 2): decal(w, f"POST{(k // 2 + i + seed) % 4}", light(o, k), top - .80, .68, -.108)


def panes_of(ops): return [o for o in ops if o[4] == "glass"]


def division():
    """5007 SE Division: 1977, slate-green mansard between two shoulders, six yellow stalls, ADA stall at the east end."""
    r = FOOT[SITES["div"]["id"]]["ring"]; A, B, C, Dd = r[2], r[7], r[0], r[1]; g = max(dem(*p) for p in (A, B, r[5])); F = g + .16; w0 = Wall(A, B); D = w0.n[0] * (r[5][0] - A[0]) + w0.n[2] * (r[5][1] - A[1]); u = lambda p: (p[0] - A[0]) * w0.u[0] + (p[1] - A[1]) * w0.u[2]
    st = Store("div", A, B, C, Dd, D, u(r[3]), u(r[5]), [(0, F - .48), (8.4, F - .02), (18.6, F - .02), (21.3, F + .08)]); w = st.w; L = st.L; st.levels(F, F + 2.62, st.foot["surf"] + st.foot["max"]); G = st.sof - .10
    ops = [(3.15, 6.15, F, G, "glass", 3), (6.30, 9.15, F, G, "glass", 3), (9.35, 11.35, F, G, "door", 2), (11.55, 15.35, F, G, "glass", 4)]; steel = (2.0, 3.0, st.ground(L - .2, -2.5) + .05, st.ground(L - .2, -2.5) + 2.15, "steel", 1)
    st.shell(ops, "STUCCO", CREAM, F + .95, doors_=(("right", steel),)); canopy(st, 7, ribs=.8, col=SLATE); tartan_fascia(st, st.ca, st.cb, st.sof + .02, st.sof + .60); m = (st.ca + st.cb) / 2; cabinet(w, "MAIN", m, st.sof - .04, .70, st.D - .25, st.D + .17)
    part("Building"); [w.b("BRICK", a, b, st.base, st.sof - .08, 0, .05, WHITE) for a, b in ((st.ca, 3.15), (15.35, st.cb))]; w.b("BRICK", 3.15, 15.35, st.base, F - .01, 0, .03, WHITE, ends=False)
    # --- shop behind the glass
    RD = 8.6; bk, lf, rt = room(w, .66, L - .36, RD, F, st.sof - .04, (1.5, 3.3, 5.1, 6.9), 4); st.lining(T_W, L - T_W, ops); coolers(bk, 1.6, 18, F, .8); part("Signs"); S("HEADER", bk.r(5.2, 9.2, F + 2.07, F + 2.39, .762)); S("HEADER", bk.r(10.0, 12.0, F + 2.07, F + 2.39, .762), sub=(.5, 0, 1, 1))
    for k in range(5): gondola(w, 2.1 + 1.85 * k, 2.0, 6.0, F, k)
    counter(w, L - .36, 1.3, F, 1); coffee(lf, .8, 2.4, F); coffee(lf, 4.0, 1.9, F); part("Props"); S("ATM", w.r(12.05, 12.65, F + .05, F + 1.45, -1.05)); w.b("PAINT", 12.0, 12.7, F, F + 1.5, -1.6, -1.055, PBLUE); solid(w, 12.0, 12.7, F, F + 1.5, -1.6, -1.05, "PROP")
    for a, b in ((12.95, 13.55), (13.65, 14.25), (14.35, 14.95)): part("Interior"); w.b("PAINT", a, b, F, F + .55, -1.5, -.95, PRED); S("SHELF", w.r(a + .02, b - .02, F + .55, F + .95, -.97), sub=(a % .8, 0, a % .8 + .16, .25)); w.b("PAINT", a, b, F + .55, F + .97, -1.5, -.98, CHAR)
    dress(w, panes_of(ops), F, G, 0); decal(w, "NEON", light(ops[3], 0), F + 1.02, .40, -.10); decal(w, "LOTTO", light(ops[1], 0), F + 1.02, .36, -.10); decal(w, "HOURS", 9.80, F + 1.30, .28, -.07); decal(w, "ADDR", 10.35, G - .25, .22, -.10, (0, .5, .5, 1)); decal(w, "ADDR", st.cb + 1.35, F + 2.3, .34, .012, (0, .5, .5, 1))
    drink_stack(w, 5.2, .95, F, 0); drink_stack(w, 7.7, .95, F, 2)
    for z, a in ((st.left, 7.5), (st.right, 9.0)): downspout(z, a, dem(*z.p(a, 0)[::2]) + .05, st.cap - .45, CREAM)
    # --- walk and stalls: line positions from the orthos
    lines = [-1.9, 1.35, 4.35, 7.35, 10.45, 13.45, 16.3, 19.0, 22.2]; d1 = st.D; walkway(st, -.15, 21.3, d1, [8.4, 18.6]); ur = 22.3
    lot = Lot(st, [[(d1, -3.5, ur), (4.3, -3.75, ur), (7.85, -2.15, ur)], [(7.85, -2.15, 25.9), (11.5, -.4, 25.9), (15.2, 1.4, 25.9), (17.85, 2.7, 25.9)]], lines); lot.build()
    for k in lines[:6]: lot.paint(k, k + .1, d1 + .1, 7.7)
    lot.paint(-1.9, 1.35, d1 + .02, d1 + .12); lot.paint(16.3, 16.4, d1 + .1, 7.7, WLINE); lot.symbol(17.65, 6.4); lot.hatch(19.0, 22.2, d1 + .1, 7.75, 6); kerb_ramp(st, lot, 20.4, d1)
    for a, b in zip(lines[:7], lines[1:8]): wheel_stop(w, (a + b) / 2 + .05, d1 + .62, lot.y((a + b) / 2, d1 + .62))
    ada_post(w, 17.0, d1 - .18, st.walk(17)); [bollard(w, x, d1 - .22, st.walk(x)) for x in (8.9, 10.3, 11.7, 13.1)]
    ice_chest(w, st.cb + 1.45, .10, st.walk(16.5)); news_boxes(w, 3.35, .12, st.walk(4.0)); trash_can(w, 8.75, .45, st.walk(8.75)); trash_can(w, 13.9, d1 - .45, F - .02); bike_rack(w, 1.5, 1.2, st.walk(1.5)); meter(st.left, 3.2, F + .1)
    flood(w, 1.3, st.sof - .1); flood(st.right, 1.2, st.sof); flood(st.left, 1.6, st.sof)
    y = lambda a, d: st.ground(a, d) + .10; bed(w, [(-3.5, -11.8), (-.2, -11.8), (-.2, -.3), (-3.5, -.3)], y); bed(w, [(22.5, d1 + .2), (27.4, d1 + .2), (27.4, 7.6), (22.5, 7.6)], y)
    for a, d, q in ((-2.6, -1.5, .5), (-1.3, -3.0, .45), (-2.3, -5.2, .55), (-1.2, -7.6, .5), (-2.5, -9.8, .5), (23.6, 4.0, .5), (26.2, 6.2, .55)): shrub(w, a, d, y(a, d), q, .7, GREEN if q > .5 else GREEN2)
    part("Roof"); hvac(898.0, 555.8, st.roof, 1.0, .8, .5); hvac(891.2, 560.5, st.roof, 1.7, 1.2, .7); roof_vents([(886.0, 557.0), (894.6, 556.4), (888.2, 562.2)], st.roof); tube("METAL", [(883.2, st.roof + .08, 560.3), (890.2, st.roof + .08, 560.3)], .05, 4, GALV)
    return st


def powell():
    """3330 SE Powell: 1985, red brick, the canopy flush with the west wall, pole sign in the corner bed at SE 33rd."""
    r = FOOT[SITES["pow"]["id"]]["ring"]; q0, q1 = r[4], r[5]; f = Wall(q0, q1); A = r[2]; D = -((A[0] - q0[0]) * f.n[0] + (A[1] - q0[1]) * f.n[2]); k = unit((r[0][0] - q1[0], 0, r[0][1] - q1[1])); t = -D / dot(k, f.n); B = (q1[0] + k[0] * t, q1[1] + k[2] * t); C, Dd = r[0], r[1]
    w0 = Wall(A, B); ca = (q0[0] - A[0]) * w0.u[0] + (q0[1] - A[1]) * w0.u[2]; F = max(dem(*A), dem(*q0), dem(*Dd)) + .16; L = w0.L
    st = Store("pow", A, B, C, Dd, D, ca, L, [(0, F - .02), (9.0, F - .02), (L + .2, F - .40)]); w = st.w; st.levels(F, F + 2.66, st.foot["surf"] + st.foot["avg"] + .55); G = st.sof - .1
    ops = [(2.5, 5.9, F, G, "glass", 3), (6.1, 8.0, F, G, "door", 2), (8.2, 12.0, F, G, "glass", 4), (12.2, 15.8, F, G, "glass", 3)]; st.shell(ops, "BRICK", WHITE); canopy(st, 6, ribs=.8); tartan_fascia(st, ca, L, st.sof + .02, st.sof + .60); cabinet(w, "MAIN", (ca + L) / 2, st.sof - .04, .70, st.D - .25, st.D + .17)
    bk, lf, rt = room(w, T_W, L - T_W, 7.2, F, st.sof - .04, (1.6, 3.8, 6.0), 3); st.lining(T_W, L - T_W, ops); coolers(bk, 3.0, 13, F, .8)
    for i in range(3): gondola(w, 9.4 + 2.3 * i, 2.0, 5.4, F, i + 1)
    counter(w, T_W, 1.4, F, -1, False); coffee(rt, 1.0, 2.2, F); dress(w, panes_of(ops), F, G, 1); decal(w, "NEON", light(ops[0], 2), F + 1.02, .40, -.10); decal(w, "ADDR", 7.05, G - .25, .22, -.10, (.5, .5, 1, 1)); decal(w, "HOURS", 6.5, F + 1.3, .28, -.07)
    lines = [.5, 3.3, 6.2, 9.2, 12.1, 16.0]; d1 = st.D; walkway(st, -.3, L - .1, d1, [9.0]); lot = Lot(st, [[(d1, -5.9, 17.0), (d1 + 5.6, -6.0, 17.0), (12.1, -6.1, 17.0)], [(12.1, 2.0, 17.0), (16.5, 2.0, 17.0)]], lines); lot.build()
    for k in lines[:4]: lot.paint(k, k + .1, d1 + .1, d1 + 5.4)
    lot.symbol(10.65, d1 + 4.2); lot.hatch(12.1, 16.0, d1 + .1, d1 + 5.4, 6); kerb_ramp(st, lot, 14.0, d1, domes=False); [wheel_stop(w, (a + b) / 2, d1 + .62, lot.y((a + b) / 2, d1 + .62)) for a, b in zip(lines, lines[1:5])]
    ada_post(w, 10.65, d1 - .18, st.walk(10.6)); [bollard(w, x, d1 - .22, st.walk(x), n=7) for x in (5.9, 7.1, 8.3)]; ice_chest(w, 17.3, .10, st.walk(17.3)); news_boxes(w, 2.7, .12, st.walk(3), 3); trash_can(w, 8.5, .45, st.walk(8.5)); meter(st.right, 4.0, F - .1); flood(st.left, 2.5, st.sof)
    y = lambda a, d: st.ground(a, d) + .10; bed(w, [(-5.9, 12.3), (1.8, 12.3), (1.8, 14.8), (-1.0, 16.4), (-5.9, 16.4)], y); [shrub(w, a, d, y(a, d), .5, .6, GREEN2) for a, d in ((-5.4, 13.4), (-1.6, 13.6), (.6, 13.9))]; pole_sign(-645.7, 1554.4, dem(-645.7, 1554.4) + .1, math.pi / 2)
    drink_stack(w, 4.2, .85, F, 1)
    for a in (2.0, st.back.L - 2.0): downspout(st.back, a, dem(*st.back.p(a, 0)[::2]) + .05, st.cap - .45, CHAR)
    part("Roof"); hvac(-659.1, 1575.2, st.roof, 1.5, 1.1); hvac(-656.1, 1575.3, st.roof, 1.5, 1.1); roof_vents([(-662.1, 1569.6), (-653.4, 1570.4)], st.roof); return st


def twenty_sixth():
    """2429 SE 26th at Division: 1965 brick block. The south wall, mansard and cabinet are the photographed ones."""
    r = FOOT[SITES["s26"]["id"]]["ring"]; e, D = .28, 1.7; f = Wall(r[1], r[2]); q = lambda p, a, b: (p[0] + f.u[0] * a - f.n[0] * b, p[1] + f.u[2] * a - f.n[2] * b); A, B, C, Dd = q(r[1], e, D), q(r[2], 0, D), r[3], (r[0][0], r[0][1] - e)
    P = 17.9; w0 = Wall(A, B); at = lambda u, d: dem(*w0.p(u, 0, d)[::2]); F = max(at(u, d) for u in (0, P) for d in (-11, 2.5)) + .06; F2 = at(w0.L, 2.5) + .10                # the lot falls 1.2 m to Division, so the two bays have their own floors
    st = Store("s26", A, B, C, Dd, D, 0, w0.L, [(0, F - .56), (7.6, F - .02), (14.6, F - .02), (20.0, F2 - .02), (40, F2 - .02)]); w = st.w; L = st.L; st.levels(F, F + 3.0, st.foot["surf"] + st.foot["max"]); G = st.sof - .12
    ops = [(.9, 4.1, F, G, "glass", 3), (4.3, 7.5, F, G, "glass", 3), (7.7, 9.6, F, G, "door", 2), (9.8, 14.5, F, G, "glass", 5), (20.6, 21.9, F2, G, "door", 2), (22.4, 25.6, F2 + .35, G, "glass", 3), (26.2, 29.4, F2 + .35, G, "glass", 3)]
    st.shell(ops, "BRICK", WHITE, lids=("right", "back")); canopy(st, 10, e=e, ribs=.8); z = st.left; mansard(st, z, 0, z.L + D, 0, z.L + D - RUN, e, TAN, .8); part("Canopy"); T("PAINT", [z.p(0, st.sof - .08, 0), z.p(z.L, st.sof - .08, 0), z.p(z.L, st.sof - .08, e), z.p(0, st.sof - .08, e)], OFFW, (0, -1, 0)); T("SEAM", [z.p(-.01, st.sof - .09, 0), z.p(-.01, st.sof - .09, e), z.p(-.01, st.top, e - RUN), z.p(-.01, st.top, -.7)], TAN, sc(z.u, -1)); solid(z, 0, z.L, st.sof, st.top, -.5, 0)
    tartan_fascia(st, .35, P, st.sof + .02, st.sof + .66); cabinet(w, "MAIN", 8.65, st.sof - .02, .74, st.D - .25, st.D + .17); k = .66; cabinet(z, "WORD", z.L - .95, st.sof + .55, k, e - .75, e + .03); flood(z, z.L - 4.4, st.sof - .2); part("Props"); tube("METAL", [z.p(z.L - 9.5, st.sof - .62, .03), z.p(z.L - 4.9, st.sof - .62, .03), z.p(z.L - 4.8, st.sof - .15, .03)], .018, 4, STEELG)
    bk, lf, rt = room(w, T_W, P - .12, 7.0, F, st.sof - .04, (1.6, 3.8, 5.8), 3); st.lining(T_W, P, [o for o in ops if o[0] < P]); coolers(bk, 2.2, 14, F, .8)
    for i in range(3): gondola(w, 10.6 + 2.2 * i, 2.0, 5.2, F, i + 2)
    counter(w, T_W, 1.4, F, -1, False); coffee(rt, 1.0, 2.2, F); dress(w, panes_of(ops)[:3], F, G, 2); decal(w, "NEON", light(ops[1], 2), F + 1.05, .40, -.10); decal(w, "ADDR", 8.65, G - .5, .22, -.10, (0, 0, .5, .5)); decal(w, "HOURS", 8.1, F + 1.3, .28, -.07)
    part("Interior"); [S("CURTAIN", w.r(o[0] - .1, o[1] + .1, F2, G + .05, -.45)) for o in ops[4:]]; skin("INWALL", [w.p(P, F2, -.45), w.p(L - T_W, F2, -.45), w.p(L - T_W, G + .05, -.45), w.p(P, G + .05, -.45)][::1], CHAR, sc(w.n, -1)); cabinet(w, "KASH", 25.9, st.sof + .30, .80, st.D - .55, st.D - .02)
    for k in range(1): solid(w, P, L, F2, G, -.7, -.45)
    d1 = 2.95; lines = [.5, 4.2, 6.8, 9.8, 12.4, 15.3, 18.2, 20.8, 23.5, 26.3]; walkway(st, .05, L - .25, d1, [7.6, 14.6, 20.0]); lot = Lot(st, [[(d1, .1, L - .3), (7.9, .1, L - .3), (11.85, .1, L - .3)]], lines); lot.build()
    for k in lines[3:]: lot.paint(k, k + .1, d1 + .1, 7.6)
    lot.paint(6.8, 6.9, d1 + .1, 7.6, WLINE); lot.symbol(5.5, 6.5); lot.hatch(.5, 4.2, d1 + .1, 7.6, 6); kerb_ramp(st, lot, 2.4, d1, domes=False); [wheel_stop(w, (a + b) / 2, d1 + .62, lot.y((a + b) / 2, d1 + .62)) for a, b in zip(lines[1:], lines[2:])]
    ada_post(w, 5.5, d1 - .18, st.walk(5.5)); [bollard(w, x, d1 - .22, st.walk(x), n=7) for x in (7.4, 8.7, 10.0)]; ice_chest(w, 16.3, .10, st.walk(16.3) + .05); news_boxes(w, 1.1, .12, st.walk(1.8), 3); trash_can(w, 9.9, .45, F - .02); meter(st.right, 2.5, F2 + .2)
    drink_stack(w, 12.1, .85, F, 3)
    for a in (2.0, st.back.L - 2.0): downspout(st.back, a, dem(*st.back.p(a, 0)[::2]) + .05, st.cap - .45, CHAR)
    part("Roof"); hvac(-1369.0, 616.7, st.roof, 2.2, 1.8, .9); hvac(-1372.2, 626.8, st.roof, 1.3, 1.0); hvac(-1369.6, 626.8, st.roof, 1.3, 1.0); hvac(-1371.6, 630.2, st.roof, 2.4, 1.0, .6); roof_vents([(-1371.4, 614.9), (-1368.2, 613.4)], st.roof); return st


def glisan():
    """2730 NE Glisan at 28th: cream stucco over brick, canopy across the whole front, hedge and pole sign on the corner."""
    r = FOOT[SITES["gli"]["id"]]["ring"]; D = 1.5; f = Wall(r[2], r[3]); q = lambda p: (p[0] - f.n[0] * D, p[1] - f.n[2] * D); A, B, C, Dd = q(r[2]), q(r[3]), r[0], r[1]; F = max(dem(*p) for p in (r[2], r[3], C, Dd)) + .18
    st = Store("gli", A, B, C, Dd, D, 0, Wall(A, B).L, [(-1, F - .02), (40, F - .02)]); w = st.w; L = st.L; st.levels(F, F + 2.60, st.foot["surf"] + st.foot["max"] + .05); G = st.sof - .1
    ops = [(1.2, 4.6, F, G, "glass", 3), (4.8, 6.7, F, G, "door", 2), (6.9, 10.7, F, G, "glass", 4), (10.9, 14.7, F, G, "glass", 4)]; st.shell(ops, "STUCCO", CREAM, F + .95); canopy(st, 6, ribs=.8); tartan_fascia(st, 0, L, st.sof + .02, st.sof + .58); cabinet(w, "MAIN", L / 2, st.sof - .04, .68, st.D - .25, st.D + .17)
    part("Building"); [w.b("BRICK", a, b, st.base, st.sof - .08, 0, .05, WHITE) for a, b in ((0, 1.2), (14.7, L))]
    bk, lf, rt = room(w, T_W, L - T_W, 7.0, F, st.sof - .04, (1.6, 3.8, 5.8), 3); st.lining(T_W, L - T_W, ops); coolers(bk, 1.8, 13, F, .8)
    for i in range(3): gondola(w, 8.0 + 2.4 * i, 2.0, 5.2, F, i)
    counter(w, T_W, 1.4, F, -1, False); coffee(rt, 1.0, 2.2, F); dress(w, panes_of(ops), F, G, 3); decal(w, "NEON", light(ops[0], 2), F + 1.02, .40, -.10); decal(w, "ADDR", 5.75, G - .25, .22, -.10, (.5, 0, 1, .5)); decal(w, "HOURS", 5.2, F + 1.3, .28, -.07)
    d1 = 2.6; lines = [1.85, 4.75, 7.75, 10.75, 14.95, 18.9]; walkway(st, -.4, L + .2, d1, []); lot = Lot(st, [[(d1, -.6, 19.4), (7.75, -.6, 19.4)], [(7.75, -11.2, 19.4), (13.2, -11.2, 19.4)], [(13.2, 8.9, 17.4), (18.0, 8.9, 17.4)]], lines); lot.build(); Lot(st, [[(4.5, -11.2, -10.7), (7.75, -11.2, -3.0)]], []).build()
    for k in lines[:4]: lot.paint(k, k + .1, d1 + .1, 7.6)
    lot.symbol(12.9, 6.5); lot.hatch(14.95, 18.9, d1 + .1, 7.6, 6); kerb_ramp(st, lot, 15.9, d1, domes=False); [wheel_stop(w, (a + b) / 2, d1 + .62, lot.y((a + b) / 2, d1 + .62)) for a, b in zip(lines, lines[1:5])]
    ada_post(w, 12.9, d1 - .18, F - .02); [bollard(w, x, d1 - .22, F - .02, n=7) for x in (4.6, 5.8, 7.0)]; ice_chest(w, 15.8, .10, F - .02); news_boxes(w, 1.4, .12, F - .02, 3); trash_can(w, 7.2, .45, F - .02); flood(st.left, 9.0, st.sof - .1)
    y = lambda a, d: st.ground(a, d) + .10; bed(w, [(-11.0, 13.45), (8.7, 13.35), (8.7, 17.9), (-11.0, 17.9)], y); bed(w, [(-10.6, 3.2), (-.9, 3.2), (-.9, 7.5), (-3.0, 7.5), (-10.6, 4.4)], y)
    for k in range(7): shrub(w, -8.4 + 2.0 * k, 15.7, y(-8 + 2 * k, 15.7), 1.1, .95, GREEN if k % 2 else GREEN2)
    for a in (-7.6, -5.0, -2.6): shrub(w, a, 4.3, y(a, 4.3), .5, .6, GREEN2)
    pole_sign(-1175.0, -1746.4, dem(-1175.0, -1746.4) + .1, .91)
    part("Props"); z = st.left; g = st.ground(-1, -8)                                             # service yard east of the shop: two condensers and the fenced bin store
    for c in (2.4, 4.6): n = z.L - c; z.b("METAL", n - .6, n + .6, g + .08, g + 1.15, .45, 1.35, STEELG); S("GRILLE", z.r(n - .55, n + .55, g + .14, g + 1.08, 1.355)); p = z.p(n, g + 1.16, .9); S("FAN", [add(p, (-.4, 0, .4)), add(p, (.4, 0, .4)), add(p, (.4, 0, -.4)), add(p, (-.4, 0, -.4))]); solid(z, n - .6, n + .6, g, g + 1.15, .45, 1.35, "PROP")
    z.b("FENCE", .1, 3.1, g - .1, g + 1.8, 4.2, 4.3, WHITE, back=True)
    for a, b in ((.1, .2), (3.0, 3.1)): z.b("FENCE", a, b, g - .1, g + 1.8, .05, 4.2, WHITE, top=True)
    solid(z, .1, 3.1, g, g + 1.8, 4.2, 4.3); solid(z, 3.0, 3.1, g, g + 1.8, .05, 4.2); z.b("PAINT", .5, 2.6, g + .1, g + 1.35, 1.0, 2.6, PGREEN); z.b("RUBBER", .45, 2.65, g + 1.35, g + 1.42, .95, 2.65, BLACK, bottom=True); solid(z, .5, 2.6, g, g + 1.42, 1.0, 2.6, "PROP")
    drink_stack(w, 12.8, .85, F, 2)
    for a in (2.0, st.back.L - 2.0): downspout(st.back, a, dem(*st.back.p(a, 0)[::2]) + .05, st.cap - .45, CREAM)
    part("Roof"); [hvac(x, zz, st.roof, 1.1, .9, .5) for x, zz in ((-1196.1, -1725.8), (-1188.7, -1725.8), (-1192.1, -1721.6), (-1188.3, -1721.6))]; roof_vents([(-1195.3, -1728.9), (-1186.9, -1728.9)], st.roof); return st


def build():
    BUCKETS.clear(); MARK.clear(); return [f() for f in (division, powell, twenty_sixth, glisan)]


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
         "ital": (["Arial Bold Italic.ttf", "Arial Bold.ttf"] + _SANS, 0)}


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
        s.a, s.e = np.full((N, N, 3), .5, np.float32), np.zeros((N, N, 3), np.float32); s.h = np.full((N, N), .5); s.r = np.full((N, N), .45); s.use("LOGO")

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


def frame(s, col, w, em=0.0):
    for q in ((0, 0, s.w, w), (0, s.ht - w, s.w, w), (0, 0, w, s.ht), (s.w - w, 0, w, s.ht)): s.rect(*q, col, em)


def grad(s, c0, c1, em=0.0):
    t = np.linspace(0, 1, s.ht)[:, None, None]; s.A[:] = (np.array(c0) * (1 - t) + np.array(c1) * t) / 255; s.M[:] = s.A * em


RED, GOLD, NAVY, INK = (206, 30, 48), (246, 200, 60), (40, 44, 128), (30, 31, 36)


def name_mask(s, body, x, y, w, h, lean_=.16):
    """Heavy slanted lettering of the chain's wordmark: Arial Black, sheared."""
    return s.text("black", body, x, y, w, h, warp=lambda a, b: (a * (1 - lean_ * h / w * 2) + b * lean_ * h / w * 2, b))


def flag(s, x, y, w, h, em):
    """Red, yellow and blue flag: two arcs biting into a yellow field."""
    v = s.window(x, y, w, h); v.rect(0, 0, w, h, GOLD, em); yy, xx = np.mgrid[0:v.ht, 0:v.w] + .5; c = .20 * np.sin(np.pi * xx / v.w); v.paint(np.clip((.20 + c * .55) * v.ht - yy + .5, 0, 1), RED, em); v.paint(np.clip(yy - (.80 - c * .55) * v.ht + .5, 0, 1), NAVY, em)


def tartan_cloth(h, w):
    """Green ground with red, white and yellow: one 256 px sett, woven as a 2/2 twill so that stripes cross as thread and not as paint."""
    g, r, k, wh, y = (18, 92, 56), (200, 30, 44), (12, 52, 36), (244, 242, 232), (246, 204, 54); half = [(g, 30), (k, 8), (g, 12), (y, 7), (g, 12), (k, 8), (r, 42), (wh, 9)]; run = half + half[::-1]; line = np.concatenate([np.full((n, 3), c, float) for c, n in run]) / 255; line = np.roll(line, 64, 0); assert len(line) == 256
    yy, xx = np.mgrid[0:h, 0:w]; weft = ((xx // 2 + yy // 2) % 4 < 2)[..., None]; cloth = np.where(weft, line[yy % 256], line[xx % 256]); both = .5 * (line[yy % 256] + line[xx % 256]); return .45 * cloth + .55 * both, weft[..., 0] * 1.0


def goods(s, G, em=.36):
    """Four shelves of snack bags, cans, sweets and boxes."""
    cols = [(206, 32, 42), (246, 190, 30), (36, 92, 190), (56, 150, 76), (232, 110, 32), (120, 54, 150), (240, 238, 228), (40, 168, 196), (150, 90, 50)]; W = s.w; s.rect(0, 0, W, s.ht, (70, 66, 62), .12)
    for r in range(4):
        b = (r + 1) * 64 - 3; a = 2.0
        while a < W - 12:
            c = np.array(cols[int(G.integers(len(cols)))], float) * G.uniform(.8, 1.0); w = G.uniform(*[(30, 40), (13, 17), (20, 28), (24, 36)][r]); h = G.uniform(48, 58) * (.82 if r == 1 else 1)
            for _ in range(int(G.integers(2, 5))):
                if a > W - w: break
                s.rect(a, b - h, w, h, c, em); s.rect(a + 1.5, b - h + 2, w - 3, 5, np.minimum(c + 55, 255), em * 1.2); s.rect(a + 3, b - h * .68, w - 6, h * .28, (52, 46, 54) if c.sum() > 480 else (248, 242, 228), em * 1.1)
                if r in (0, 3): s.paint_at(s.disc, a + w / 2, b - h * .22, int(w * .24), int(h * .13), np.minimum(c * .4 + 140, 255), em)
                a += w + 1.5
            a += 2
        s.rect(0, b, W, 3, (236, 232, 220), .5)


def tex_signage():
    s = Sheet(); G = np.random.default_rng(76); cream = (252, 250, 242)
    c, weft = tartan_cloth(256, N); s.use("TARTAN"); s.A[:] = c; s.M[:] = c * .62; s.H[:] = .4 + .2 * weft; s.R[:] = .55
    # --- lit signs
    s.use("MAIN"); s.rect(0, 0, 1400, 200, cream, .92); flag(s, 22, 24, 158, 152, .9); s.paint(name_mask(s, "PLAID PANTRY", 204, 54, 632, 92), RED, .9); s.rect(850, 94, 40, 12, NAVY, .7); words(s, "sans", "OPEN 24 HOURS", 908, 56, 470, 88, NAVY, .8); frame(s, (222, 222, 216), 5, .5)
    s.use("WORD"); s.rect(0, 0, 1024, 236, cream, .85); flag(s, 26, 34, 168, 168, .9); s.paint(name_mask(s, "plaid pantry", 216, 30, 782, 136), (222, 36, 62), .9); s.paint(s.text("ital", "convenience stores", 400, 170, 420, 44), NAVY, .7); frame(s, (226, 226, 222), 5, .5)
    s.use("POLE"); s.rect(0, 0, 400, 436, cream, .9); flag(s, 112, 20, 176, 150, .95); s.paint(name_mask(s, "plaid", 74, 184, 252, 98), (222, 36, 62), .9); s.paint(name_mask(s, "pantry", 46, 276, 308, 84), (222, 36, 62), .9); s.rect(0, 376, 400, 60, NAVY, .7); words(s, "sans", "OPEN 24 HOURS", 30, 388, 340, 36, cream, .95)
    s.use("LOGO"); flag(s, 0, 0, 248, 248, .9); s.use("STRIPE"); s.rect(0, 0, 248, 64, RED, .35); s.rect(0, 20, 248, 24, cream, .4)
    s.use("PUSH"); s.rect(0, 0, 248, 124, (30, 32, 38)); words(s, "sans", "THANK YOU", 24, 40, 200, 44, cream)
    s.use("KASH"); s.rect(0, 0, 376, 120, (246, 240, 222), .8); words(s, "narrow", "KASHIWAGI", 24, 16, 328, 58, (36, 30, 30), .5); words(s, "sans", "JAPANESE RESTAURANT", 46, 84, 284, 20, (170, 36, 40), .6)
    s.use("ADDR"); s.rect(0, 0, 376, 116, (20, 21, 24)); [words(s, "sans", t, x + 24, y + 8, 140, 42, cream, .35) for t, x, y in (("5007", 0, 0), ("3330", 188, 0), ("2429", 0, 58), ("2730", 188, 58))]
    # --- glass-door coolers: six doors of bottles and cans on lit shelves
    s.use("COOLER"); W, H = s.w, s.ht; y, x = np.mgrid[0:H, 0:W]; s.A[:] = (np.array([.70, .78, .84]) * (.72 + .28 * np.cos((x % (W / 6)) / (W / 6) * 6.283 + math.pi)[..., None] * .5)).clip(0, 1); s.M[:] = s.A * .6; cols = [(196, 28, 36), (28, 80, 180), (236, 178, 30), (46, 142, 72), (240, 240, 244), (230, 104, 30), (110, 50, 150), (40, 170, 200), (150, 210, 70), (30, 30, 36)]
    for r in range(5):
        b = (r + 1) * H / 5 - 8; a = 4.0
        while a < W - 16:
            c = np.array(cols[int(G.integers(len(cols)))], float); tall = r in (0, 1, 3); w = G.uniform(12, 16); h = G.uniform(56, 65) if tall else G.uniform(34, 44)
            for _ in range(int(G.integers(2, 5))):
                if a > W - w: break
                k = .74 if tall else 1; s.rect(a, b - h * k, w, h * k, c * .84, .7); s.rect(a + w * .2, b - h * k * .94, w * .2, h * k * .8, np.minimum(c * 1.2 + 40, 255), .8)
                if tall: s.rect(a + w * .32, b - h, w * .36, h * .28, c * .7, .55)
                s.rect(a + 1, b - h * .46, w - 2, h * .18, (40, 42, 52) if c.sum() > 560 else (246, 244, 236), .65); a += w + 1.5
            a += 2
        s.rect(0, b, W, 7, (220, 228, 234), .85); [s.rect(k, b + 1, 18, 5, GOLD if (k // 28) % 3 else RED, .85) for k in range(6, W, 28)]
    s.use("SHELF"); goods(s, G)
    # --- ice chest: two doors, snow-capped lettering (generic artwork round the name)
    s.use("ICE"); grad(s, (250, 252, 254), (206, 228, 244), .22); s.rect(0, 0, 384, 74, (26, 84, 170), .35); words(s, "sans", "PURE PACKAGED ICE", 34, 22, 316, 32, cream, .5); words(s, "ital", "Reddy", 52, 96, 280, 92, (214, 30, 44), .35); m = s.text("black", "ICE", 62, 196, 260, 130); s.paint(dilate(m, 5), (250, 252, 254), .3); s.paint(m, (26, 84, 170), .35)
    yy, xx = np.mgrid[0:384, 0:384]; s.paint(m * np.clip((226 + 9 * np.sin(xx / 11) - yy) / 3, 0, 1), (236, 248, 255), .5); s.rect(189, 74, 6, 310, (120, 140, 156), 0, .1); s.rect(0, 346, 384, 38, (206, 32, 46), .3); words(s, "sans", "7 LB BAG  2 / $5", 84, 352, 216, 26, cream, .45); frame(s, (170, 180, 190), 5)
    s.use("NEWS")
    for k, (t, c) in enumerate((("DAILY", (30, 62, 146)), ("WEEKLY", (214, 60, 36)), ("JOBS", (246, 198, 32)), ("HOMES", (40, 132, 84)))):
        v = s.window(k * 160, 0, 160, 256); v.rect(0, 0, 160, 256, c, .04); ink = INK if k == 2 else cream; words(v, "black", t, 16, 14, 128, 34, ink, .05); v.rect(14, 60, 132, 112, (60, 66, 72)); v.rect(20, 66, 120, 100, (226, 224, 214), .06); v.rect(26, 72, 108, 14, INK); v.rect(26, 92, 50, 42, (150, 150, 150)); [v.rect(82, 92 + 9 * j, 48 - 8 * (j % 2), 4, (110, 110, 110)) for j in range(7)]; [v.rect(26, 140 + 8 * j, 46, 3, (110, 110, 110)) for j in range(3)]; v.rect(48, 180, 64, 12, (200, 204, 208)); v.rect(64, 206, 32, 32, (40, 42, 46)); frame(v, tuple(int(q * .7) for q in c), 4)
    for i, (t1, t2, t3, bg) in enumerate((("2 FOR", "$4", "ENERGY DRINKS", RED), ("HOT", "$1.99", "COFFEE 16 OZ", (74, 44, 30)), ("SNACKS", "3/$5", "CHIPS & JERKY", (26, 92, 60)), ("COLD", "$9.99", "12 PACK CANS", (30, 62, 146)))):
        s.use(f"POST{i}"); s.rect(0, 0, 256, 320, cream, .42); s.rect(8, 8, 240, 74, bg, .5); words(s, "black", t1, 24, 20, 208, 50, cream, .6); words(s, "black", t2, 20, 104, 216, 112, bg if i != 1 else RED, .5); s.rect(20, 236, 216, 4, INK, .2); words(s, "sans", t3, 18, 256, 220, 38, INK, .2)
    s.use("NEON"); s.rect(0, 0, 320, 160, (14, 14, 18)); s.neon(s.text("round", "OPEN", 46, 46, 228, 68), (255, 50, 44)); ring = np.clip(fill((160, 320), [np.array([(160 + a, 80 + b) for a, b in rrect(296, 136, 40, 8)])]) - fill((160, 320), [np.array([(160 + a, 80 + b) for a, b in rrect(284, 124, 35, 8)])]), 0, 1); s.neon(ring, (70, 130, 255), solid=True)
    s.use("LOTTO"); s.rect(0, 0, 320, 160, (20, 108, 72), .6); words(s, "black", "LOTTERY", 24, 22, 272, 58, GOLD, .9); words(s, "sans", "TICKETS SOLD HERE", 34, 104, 252, 28, cream, .8); frame(s, GOLD, 6, .7)
    s.use("HOURS"); s.rect(0, 0, 192, 192, cream, .2); words(s, "black", "24", 34, 18, 124, 82, RED, .3); words(s, "sans", "HOURS", 30, 112, 132, 32, INK, .1); words(s, "sans", "7 DAYS A WEEK", 24, 158, 144, 18, NAVY, .1); frame(s, RED, 5, .2)
    wht, blue = (240, 242, 244), (26, 84, 180); chair = ((118, 74, 122, 138, 15), (121, 104, 160, 104, 11), (122, 138, 166, 138, 15), (166, 138, 186, 192, 15), (186, 192, 208, 186, 12))

    def isa(k, ox, oy):                                # wheelchair symbol, k = scale of a 256 px drawing
        s.paint(s.disc(ox + 116 * k, oy + 52 * k, 17 * k), wht); s.paint(np.clip(s.disc(ox + 123 * k, oy + 160 * k, 60 * k) - s.disc(ox + 123 * k, oy + 160 * k, 46 * k), 0, 1) * (np.mgrid[0:s.ht, 0:s.w][1] < ox + 168 * k), wht); [s.line(*(v * k + (ox, oy)[i % 2] for i, v in enumerate(q[:4])), q[4] * k, wht) for q in chair]
    s.use("ADA"); s.rect(0, 0, 192, 192, blue); isa(.75, -4, -4); frame(s, wht, 4)
    s.use("PAVE"); s.rect(0, 0, 256, 256, (40, 110, 190)); isa(.9, 0, 6); frame(s, wht, 9); w_ = np.clip((noise(256, 256, 1.5, 1.5, .8, 3, seed=5) - .68) * 4, 0, .6)[..., None]; s.A[:] = s.A * (1 - w_) + .30 * w_; s.R[:] = .7
    s.use("VAN"); s.rect(0, 0, 192, 256, wht); words(s, "sans", "RESERVED", 20, 22, 152, 32, blue); words(s, "sans", "PARKING", 26, 64, 140, 32, blue); words(s, "sans", "PERMIT", 34, 106, 124, 30, blue); words(s, "sans", "REQUIRED", 20, 146, 152, 28, blue); s.rect(10, 190, 172, 52, blue); words(s, "sans", "VAN ACCESS", 20, 202, 152, 28, wht); frame(s, blue, 5)
    s.use("GRILLE"); k = np.arange(192) % 12; s.A[:] = (np.where(k < 7, .58 + .03 * k, .10)[:, None] * np.ones((1, 192)))[..., None]; s.H[:] = np.where(k < 7, k / 7, 0)[:, None]; yy, xx = np.mgrid[0:192, 0:192]; b = np.minimum(np.minimum(xx, yy), 191 - np.maximum(xx, yy)) < 8; s.A[b] = .62; s.H[b] = .9
    s.use("FAN"); s.rect(0, 0, 192, 192, (150, 153, 156)); s.paint(s.disc(96, 96, 90), (34, 36, 40)); [s.line(96, 96, 96 + 77 * math.cos(a), 96 + 77 * math.sin(a), 24, (96, 100, 106)) for a in (0, 1.257, 2.513, 3.77, 5.027)]; [s.paint(np.clip(s.disc(96, 96, r) - s.disc(96, 96, r - 3), 0, 1), (190, 194, 198)) for r in range(22, 94, 12)]; s.paint(s.disc(96, 96, 15), (150, 154, 160))
    s.use("ATM"); s.rect(0, 0, 192, 256, (34, 70, 150), .3); s.rect(0, 0, 192, 50, (246, 198, 40), .9); words(s, "black", "ATM", 50, 8, 92, 34, INK, .2); s.rect(34, 70, 124, 76, (120, 196, 236), .9); s.rect(34, 158, 74, 52, (200, 204, 208), .2); [s.rect(39 + 17 * i, 163 + 12 * j, 12, 8, (70, 74, 80)) for i in range(4) for j in range(4)]; s.rect(120, 166, 38, 8, (20, 20, 22)); s.rect(34, 224, 124, 12, (20, 20, 22))
    s.use("TOBACCO"); s.rect(0, 0, 640, 256, (44, 40, 42), .1); s.rect(0, 0, 640, 34, RED, .7); words(s, "sans", "MUST BE 21 TO PURCHASE TOBACCO", 90, 7, 460, 22, cream, .9); cols = [(200, 30, 40), (240, 240, 236), (30, 90, 60), (40, 60, 140), (214, 170, 60), (90, 160, 190)]
    for r in range(6):
        a = 6
        while a < 626: c = np.array(cols[int(G.integers(6))], float); [s.rect(a + 14 * q, 42 + 35 * r, 12.5, 27, c, .45) for q in range(4) if a + 14 * q < 626]; [s.rect(a + 14 * q + 2, 52 + 35 * r, 8.5, 7, np.minimum(c * .3 + 150, 255), .45) for q in range(4) if a + 14 * q < 626]; a += 60
        s.rect(0, 70 + 35 * r, 640, 4, (210, 210, 204), .4)
    s.use("COFFEE"); s.rect(0, 0, 384, 256, (58, 50, 46), .15); s.rect(0, 0, 384, 44, (92, 54, 32), .5); words(s, "round", "FRESH COFFEE", 20, 10, 190, 24, cream, .8); words(s, "round", "SLUSH", 254, 10, 104, 24, (130, 220, 255), .9)
    for k in range(3): x = 14 + 74 * k; s.rect(x, 62, 62, 150, (186, 190, 194), .2); s.rect(x + 8, 72, 46, 30, (30, 32, 36), .1); s.rect(x + 12, 76, 20, 8, (90, 220, 120), .9); s.paint_at(s.disc, x + 31, 168, 20, 24, (40, 24, 16), .1); s.rect(x + 10, 142, 42, 8, (230, 120, 30), .3)
    for k, c in enumerate(((220, 40, 60), (40, 130, 230))): x = 246 + 68 * k; s.rect(x, 58, 58, 154, (210, 214, 218), .2); s.rect(x + 7, 66, 44, 70, c, .8); s.paint_at(s.disc, x + 29, 100, 14, 14, tuple(min(255, v + 60) for v in c), .9); s.rect(x + 22, 142, 14, 22, (40, 42, 46))
    s.rect(0, 216, 384, 40, (30, 30, 32)); [s.rect(12 + 24 * k, 196, 18, 24, cols[k % 6], .3) for k in range(15)]
    s.use("TILL"); s.rect(0, 0, 192, 128, (24, 30, 40), .3); s.rect(6, 6, 110, 116, (238, 242, 246), .7); [s.rect(14, 16 + 14 * k, 60 + 9 * (k % 4), 6, (90, 100, 120), .4) for k in range(7)]; s.rect(122, 6, 64, 54, RED, .7); s.rect(122, 66, 64, 56, (70, 150, 220), .7)
    s.use("METER"); s.rect(0, 0, 192, 256, (150, 154, 158)); [s.rect(x, y, 84, 116, (132, 136, 140), z=.7) for x in (8, 100) for y in (8, 132)]; [(s.paint_at(s.disc, x, y, 27, 27, (70, 74, 78), 0), s.paint_at(s.disc, x, y, 22, 22, (206, 214, 218), 0), s.rect(x - 14, y - 5, 28, 9, (40, 44, 48))) for x in (50, 142) for y in (58,)]; s.rect(30, 176, 40, 26, (236, 190, 40)); s.rect(112, 170, 60, 44, (236, 236, 230)); words(s, "sans", "MAIN", 118, 182, 48, 20, RED)
    s.use("STEELDOOR"); s.rect(0, 0, 160, 320, (150, 150, 144)); frame(s, (116, 118, 116), 9); s.rect(128, 150, 14, 34, (210, 212, 214)); s.rect(0, 296, 160, 24, (176, 180, 184)); s.rect(46, 60, 68, 40, cream); words(s, "sans", "DELIVERY", 50, 72, 60, 16, INK)
    s.use("CURTAIN"); grad(s, (250, 214, 150), (150, 96, 56), .5); [s.rect(x, 0, 92, 130, (34, 44, 92), .12) for x in (4, 100, 196, 292)]; [s.paint_at(s.disc, x, 62, 22, 22, cream, .3) for x in (50, 146, 242, 338)]; s.rect(0, 0, 384, 9, (90, 60, 36)); s.rect(0, 250, 384, 70, (96, 60, 38), .2); [s.rect(x, 206, 56, 48, (120, 76, 46), .25) for x in (30, 164, 296)]; [s.paint_at(s.disc, x, 166, 13, 17, (255, 226, 160), .95) for x in (58, 192, 324)]
    s.use("HEADER"); s.rect(0, 0, 600, 90, (20, 60, 140), .7); words(s, "sans", "COLD DRINKS", 20, 20, 262, 50, cream, .95); words(s, "sans", "BEER & WINE", 320, 20, 262, 50, cream, .95)
    for n, i in SWATCH.items():
        c, e = {"white": ((255, 253, 246), .95), "led": ((246, 250, 255), 1.0), "warm": ((255, 222, 164), .95), "red": ((210, 30, 44), .40), "yellow": ((248, 200, 50), .40), "green": ((24, 100, 62), .4), "ice": ((196, 228, 246), .65), "black": ((10, 10, 12), 0), "blue": ((30, 62, 146), .5), "cream": ((246, 236, 210), .45)}[n]
        k = (slice(1984, 2048), slice(i * 64, i * 64 + 64)); s.a[k] = np.array(c) / 255; s.e[k] = s.a[k] * e; s.r[k] = .42; s.h[k] = .5
    return s.a, normal_from(s.h, 2.0), np.dstack([np.ones((N, N)), s.r, np.zeros((N, N))]), s.e


# ------------------------------------------------------------------------------------------------ wall and trim sheets
def band_texture(k, h, hm, wm):
    """albedo, height, roughness, metal, emission share for one band."""
    w = N; n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, w, hm, wm, b, lo, hi, 700 + 17 * s + len(k) * 7 + ord(k[0])); fine = n(.3, 25, s=1); mid = n(1.2, .5, s=2); y, x = np.mgrid[0:h, 0:w]; one = np.ones((h, w)); met = 0.0
    if k == "BRICK":                                   # wire-cut red-brown blend with dark flashes, read off the SE 26th photograph; 56 courses
        j, r1, r2, e = bond(h, w, 56, 48, .5, 2.4, 2.4, 31); a = ramp(r1, (108, 54, 42), (142, 74, 58), (160, 84, 64), (176, 96, 74), (128, 62, 50)) * np.where(r2 > .88, .62, 1)[..., None] * (.86 + .22 * fine + .10 * (mid - .5))[..., None]; return a * (1 - j[..., None]) + np.array([.54, .47, .42]) * (.9 + .2 * fine)[..., None] * j[..., None], np.clip(e / 3, 0, 1) * .8 + .25 * fine, .86 * one, met
    if k == "STUCCO":                                  # sand-float finish with faint rain streaks
        st = noise(h, w, hm * .12, wm * 6, 1.0, .2, seed=61); a = .94 * (.90 + .12 * fine + .10 * (mid - .5) + .05 * (st - .5)); return np.dstack([a, a * .99, a * .965]), .7 * fine + .2 * mid, .90 * one, met
    if k == "CMU": j, r1, r2, e = bond(h, w, 18, 32, .5, 3, 3, 21); a = (.86 + .05 * r1 + .08 * (fine - .5) + .06 * (mid - .5)) * (1 - .25 * j); return np.dstack([a, a * .99, a * .96]), np.clip(e / 3.5, 0, 1) * .7 + .2 * fine, .86 * one, met
    if k == "FENCE":                                   # upright cedar boards
        p = x % 20; c = np.random.default_rng(8).random(w // 20 + 1)[x // 20]; gr = noise(h, w, hm * .3, wm * 8, 1.0, 1, seed=45); g = np.clip(2.2 - np.minimum(p, 20 - p), 0, 1); return ramp(.2 + .5 * c + .5 * (gr - .5), (104, 78, 56), (150, 116, 84), (184, 150, 114)) * (1 - .6 * g)[..., None], .5 + .3 * gr - .6 * g, .8 * one, met
    if k == "SEAM": p = x % (w / 32); d = np.minimum(p, w / 32 - p); rib = np.clip(1 - d / 5, 0, 1); a = .90 * (.90 + .12 * mid) * (1 - .34 * np.clip(1 - np.abs(d - 6) / 2.5, 0, 1)) + .05 * rib; return np.dstack([a] * 3), rib, .40 + .12 * mid, .35           # standing seams every 40 cm
    if k == "CONC": a = .74 + .16 * (mid - .5) + .14 * (fine - .5) - .10 * np.clip(n(1.5, .4, 4, 7) - .55, 0, 1); return np.dstack([a, a * .985, a * .95]), .5 * fine + .4 * mid, .88 * one, met
    if k == "PAINT": a = .97 * (.94 + .07 * mid + .04 * (fine - .5)); return np.dstack([a] * 3), .5 + .15 * fine, .50 + .10 * mid, met
    if k == "METAL": a = .95 * (.90 + .12 * mid); return np.dstack([a] * 3), .5 * one, .38 + .16 * mid, .55
    if k == "STEEL": br = noise(h, w, hm * 20, wm * .5, .8, .5, seed=77); a = .84 * (.84 + .28 * br); return np.dstack([a, a, a * 1.01]), .3 * br, .28 + .15 * br, .85
    if k == "RUBBER": a = .90 * (.85 + .2 * fine); return np.dstack([a] * 3), fine, .68 * one, met
    if k == "FLOOR":                                   # 30 cm vinyl tile, off-white with a scatter of red
        ty, tx = y * 12 // h, x * 64 // w; r_ = np.random.default_rng(12).random((12, 64))[ty, tx]; red = (ty % 4 == 0) & (tx % 4 == 0); g = np.maximum(np.clip(1.4 - np.minimum(x % 32, 32 - x % 32), 0, 1), np.clip(1.4 - np.minimum(y % 32, 32 - y % 32), 0, 1)); a = np.where(red[..., None], np.array([.66, .15, .17]), np.array([.84, .82, .76])) * (.93 + .08 * r_ + .08 * (mid - .5) + .04 * (fine - .5))[..., None] * (1 - .25 * g)[..., None]; return a, .5 - .3 * g, .20 + .14 * mid, met, (.30, .29, .27)
    if k == "CEIL":                                    # 60 x 120 cm lay-in panels on a white grid
        g = np.maximum(np.clip(3 - np.minimum(x % 128, 128 - x % 128), 0, 1), np.clip(3 - np.minimum(y % 64, 64 - y % 64), 0, 1)); a = (.80 + .06 * (fine - .5) - .10 * np.clip((n(.2, 20, 60, 4) - .7) * 4, 0, 1)) * (1 - g) + .92 * g; return np.dstack([a, a * .99, a * .96]), .4 * fine + .5 * g, .88 * one, met, (.38, .37, .34)
    if k == "INWALL": a = .88 * (.97 + .05 * (mid - .5)); return np.dstack([a, a * .98, a * .93]), .5 * one, .7 * one, met, (.42, .40, .36)
    if k == "ROOF":                                    # pale membrane with welded laps and ponding stains
        q = x % (w / 21.333); wob = 6 * (n(1.2, .5, 6, 8) - .5); seam = np.clip(2.2 - np.abs(np.minimum(q, w / 21.333 - q) + wob * .3), 0, 1); d = np.clip(n(1.3, .15, 4, 3) - .52, 0, 1); a = .78 + .10 * (mid - .5) + .07 * (fine - .5) - .42 * d - .16 * seam; return np.dstack([a, a, a * .985]), .3 * fine + .5 * seam, .84 * one, met
    if k == "ASPHALT":                                 # worn parking asphalt: exposed stone, tyre tracks, oil, sealed cracks
        st = n(.1, 30, 1e9, 3); tyre = np.clip((n(1.5, .1, 1.5, 6) - .5) * 2, 0, 1); oil = np.clip((n(1.4, .7, 4, 5) - .84) * 4, 0, 1); cr = np.clip(1 - np.abs(n(1.3, .15, 3, 9) - .5) * 90, 0, 1) * (n(1.2, .1, .8, 10) > .55); a = .335 + .17 * (st - .5) + .07 * (mid - .5) + .03 * tyre - .09 * oil - .10 * cr; return np.dstack([a, a * 1.005, a * 1.02]), .7 * st - .4 * cr, .90 - .25 * oil, met
    if k == "MULCH": ch = n(.25, 8, 50, 3); return ramp(ch * 1.3 - .15, (62, 38, 28), (122, 78, 58), (168, 120, 92)), ch, .95 * one, met
    ch = n(.2, 14, 70, 3); return ramp(ch * 1.3 - .15, (70, 56, 46), (122, 98, 80), (176, 152, 128)) * 1.25, ch, .95 * one, met


def sheet(bands, rows, fn, ks):
    al, nr, om, em = np.zeros((N, N, 3), np.float32), np.zeros((N, N, 3), np.float32), np.ones((N, N, 3), np.float32), np.zeros((N, N, 3), np.float32)
    for k, (h, hm, wm, _) in bands.items():
        r = slice(*rows[k]); t = fn(k, h, hm, wm); al[r] = np.clip(t[0], .004, 1); nr[r] = normal_from(t[1], ks.get(k, 2.0)); om[r, :, 1] = np.clip(t[2], .05, 1); om[r, :, 2] = t[3]
        om[r, :, 0] = np.clip(.72 + .5 * (t[1] - blur(t[1], 6)) + .22, .45, 1)                     # cavity occlusion from the height field
        if len(t) > 4: em[r] = np.clip(al[r] * np.array(t[4]) * 2, 0, 1)                            # bright map, low emission strength
    return al, nr, om, em


def sheets():
    """One sheet at a time, so that the build never holds all eleven maps in memory."""
    yield "Walls", sheet(WALLS, ROWS, band_texture, {"BRICK": 3.0, "CMU": 2.6, "STUCCO": 1.6})[:3]
    yield "TrimInterior", sheet(TRIM, ROWS, band_texture, {"SEAM": 2.4, "PAINT": .4, "METAL": .3, "STEEL": .4, "FLOOR": .6, "CEIL": .8, "INWALL": .2, "ASPHALT": 2.6, "MULCH": 3.0})
    yield "Signage", tex_signage()


MAPS = ("albedo", "normal", "orm", "emission")


def check_textures(keep):
    for name, t in sheets():
        for k, a in zip(MAPS, t):
            assert a.shape == (N, N, 3) and np.isfinite(a).all() and a.max() > .6 and a.std() > .005, (name, k, a.max()); print(f"  {name}_{k:<9} max {a.max():.2f} mean {a.mean():.2f}")
            if keep: keep.mkdir(parents=True, exist_ok=True); write_png(keep / f"{name}_{k}.png", a)


# ------------------------------------------------------------------------------------------------ checks
def bounds(prefix=""):
    """Bounds of the faces of every object whose name starts with prefix."""
    lo, hi = [1e9] * 3, [-1e9] * 3
    for (o, m), b in BUCKETS.items():
        if o.startswith(prefix):
            for i in {i for f in b.f for i in f}:
                for k in range(3): lo[k] = min(lo[k], b.v[i][k]); hi[k] = max(hi[k], b.v[i][k])
    return lo, hi


fm = lambda v: "(" + ", ".join(f"{k:.2f}" for k in v) + ")"


def check(stores):
    """Everything that can be proved without Blender. Returns triangles and bounds for the export check."""
    per, mats, tris = {}, {}, 0
    for (o, m), b in BUCKETS.items():
        assert len(b.v) == len(b.uv) == len(b.c) and len(b.f) == len(b.s), (o, m); assert all(math.isfinite(k) for v in b.v for k in v) and all(math.isfinite(k) for v in b.uv for k in v), (o, m, "not finite"); assert all(-1e-6 <= v[1] <= 1 + 1e-6 for v in b.uv), (o, m, "v leaves the sheet"); t = 0; seen = set()
        for f in b.f:
            P = [b.v[i] for i in f]; assert len(set(f)) == len(f) and norm(normal(P)) > 1e-7, (o, m, "degenerate face"); k = (frozenset(tuple(round(c, 4) for c in p) for p in P), tuple(round(c, 1) + 0.0 for c in unit(normal(P)))); assert k not in seen, (o, m, "duplicate face", P); seen.add(k); t += len(f) - 2
        tris += t; per[o] = per.get(o, 0) + t; mats[m] = mats.get(m, 0) + t
    assert len({m[0] for m in MARK}) == len(MARK); need = {"BOX": 6, "FLOOR": 6, "BOLLARD": 3, "PROP": 12, "POLE": 1}
    for n, p, R, k in MARK: assert abs(dot(cross(R[0], R[1]), R[2]) - 1) < 1e-3 and min(k) > 0, (n, "marker basis", R, k)
    cuts, obbs = [], []
    for st in stores:
        s = SITES[st.key]; pre = f"Plaid_{st.key.capitalize()}_"; lo, hi = bounds(pre); r = st.foot["ring"]; x0, x1, z0, z1 = min(p[0] for p in r), max(p[0] for p in r), min(p[1] for p in r), max(p[1] for p in r); X0, X1, Z0, Z1 = s["lot"]; kinds = {}
        assert x0 < s["brief"][0] < x1 and z0 < s["brief"][1] < z1, (st.key, "the brief's point is not in this outline")
        assert X0 <= lo[0] and hi[0] <= X1 and Z0 <= lo[2] and hi[2] <= Z1, (st.key, "something leaves the lot", fm(lo), fm(hi)); bl = [bounds(pre + n) for n in ("Building", "Canopy")]; B = [min(b[0][0] for b in bl), max(b[1][0] for b in bl), min(b[0][2] for b in bl), max(b[1][2] for b in bl)]
        for (o, m), b in BUCKETS.items():              # no lining, shelf or roof unit may poke through the outside walls
            if o in (pre + "Interior", pre + "Roof"):
                for v in {b.v[i] for f in b.f for i in f}:
                    for a, c in zip(st.ring, st.ring[1:] + st.ring[:1]): w = Wall(a, c); d = (v[0] - a[0]) * w.n[0] + (v[2] - a[1]) * w.n[2]; assert d < -.02, (o, "comes through a wall", v, d)
        for got, want, what in zip(B, (x0, x1, z0, z1), ("west", "east", "north", "south")): assert abs(got - want) < .45, (st.key, what, got, want)
        assert bl[0][0][1] <= st.low - 1.2, (st.key, "foundation too shallow"); assert hi[1] < st.top + 2.6, (st.key, "too tall", hi[1])
        for n, p, R, k in MARK:
            if X0 - 1 < p[0] < X1 + 1 and Z0 - 1 < p[2] < Z1 + 1: q = n.split("_")[0]; kinds[q] = kinds.get(q, 0) + 1
        assert all(kinds.get(k, 0) >= v for k, v in need.items()), (st.key, kinds); cuts.append((x0 - .4, z0 - .4, x1 - x0 + .8, z1 - z0 + .8)); obbs.append(s["obb"]); assert cuts[-1][0] < s["obb"][0] < cuts[-1][0] + cuts[-1][2] and cuts[-1][1] < s["obb"][1] < cuts[-1][1] + cuts[-1][3]
        t = {o[len(pre):]: n for o, n in per.items() if o.startswith(pre)}; print(f"[{st.key}] {s['id']}  {sum(t.values())} tris  {t}\n  bounds {fm(lo)} .. {fm(hi)}\n  outline X {x0:.2f}..{x1:.2f} Z {z0:.2f}..{z1:.2f}   floor {st.F:.2f}  roof line {st.top:.2f}  foundation {bl[0][0][1]:.2f}, {st.low - bl[0][0][1]:.2f} under the lowest ground {st.low:.2f}   canopy {st.D:.2f} deep\n  markers {kinds}")
    lo, hi = bounds(); print(f"TOTAL {tris} triangles in {len(per)} objects, by material {mats}; {DROPPED} zero-area or repeated faces skipped while building, none left\n  bounds {fm(lo)} .. {fm(hi)}\n  {MARKERS}: {len(MARK)}")
    print('"shell_cuts": [' + ", ".join("Rect2(%.1f, %.1f, %.1f, %.1f)" % c for c in cuts) + '],\n"old_obbs": [' + ", ".join("Vector2(%.1f, %.1f)" % o for o in obbs) + "],"); assert MIN_TRIS <= tris <= MAX_TRIS, ("triangle budget", tris); return tris, lo, hi


# ------------------------------------------------------------------------------------------------ Blender: materials, objects, export
IMG = {}


def load_img(tmp, name, a, data):
    """Write the PNG to disk, load it, reload it from disk, then pack: generated buffers can embed black in 5.3."""
    p = tmp / f"{name}.png"; write_png(p, a); im = bpy.data.images.load(str(p)); im.name = name; im.colorspace_settings.name = "Non-Color" if data else "sRGB"; im.reload(); im.pack(); return im


def make_materials(tmp):
    """Each sheet is drawn, written to disk, loaded back and packed before the next one is started."""
    mats = {}; pre = "Plaid"
    for name, t in chain([("GlassClear", None)], sheets()):
        m = bpy.data.materials.new(f"{pre}_{name}"); m.use_nodes = True; nt = m.node_tree; bs = nt.nodes["Principled BSDF"]; L = nt.links.new; mats[name] = m
        if name == "GlassClear":
            bs.inputs["Base Color"].default_value = (.045, .060, .066, 1); bs.inputs["Alpha"].default_value = .28; bs.inputs["Roughness"].default_value = .05
            if hasattr(m, "surface_render_method"): m.surface_render_method = "BLENDED"
            continue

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
    tmp = Path(tempfile.mkdtemp(prefix="plaid_verify_"))
    try:
        for i, im in enumerate(g["images"]):
            bv = g["bufferViews"][im["bufferView"]]; o = bv.get("byteOffset", 0); raw = blob[o:o + bv["byteLength"]]; assert raw[:8] == b"\x89PNG\r\n\x1a\n", im.get("name"); p = tmp / f"{i}.png"; p.write_bytes(raw); q = bpy.data.images.load(str(p)); q.colorspace_settings.name = "Non-Color"; a = np.empty(len(q.pixels), np.float32); q.pixels.foreach_get(a); a = a.reshape(-1, q.channels)[:, :3]
            print(f"  PNG {im.get('name', i):<30} {q.size[0]}x{q.size[1]}  max {a.max() * 255:.0f}  mean {a.mean() * 255:.0f}  {len(raw) / 1e6:.2f} MB"); assert tuple(q.size) == (N, N) and a.max() > .28, f"{im.get('name')} is black or the wrong size"; bpy.data.images.remove(q)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    print(f"RESULT {path.name}: {tris} tris, {len(g['materials'])} materials, {len(g['images'])} PNGs, {len(kids)} markers, {len(data) / 1e6:.1f} MB, bounds {fm(lo)} .. {fm(hi)}")


# ------------------------------------------------------------------------------------------------ inspection sheet
# (name, store, camera, target, lens, daylight). Heights are metres above the DEM under the camera / target. Four angles of SE Division, then the others.
VIEWS = [("div_front", "div", (880.5, 2.6, 582.5), (891.5, 2.3, 565.5), 24, 1.0), ("div_dusk", "div", (893.0, 1.9, 577.5), (890.8, 2.0, 562.0), 22, .10), ("div_detail", "div", (901.2, 1.9, 571.8), (893.6, 1.6, 565.0), 24, 1.0), ("div_above", "div", (872.0, 15.0, 585.0), (891.0, 1.0, 562.5), 28, 1.0),
         ("powell", "pow", (-632.5, 2.6, 1551.5), (-653.5, 3.0, 1564.5), 24, 1.0), ("glisan", "gli", (-1176.5, 3.4, -1749.5), (-1191.0, 2.2, -1730.0), 24, 1.0), ("se26_front", "s26", (-1350.5, 3.0, 641.5), (-1367.0, 2.5, 629.5), 24, 1.0), ("se26_south_wall", "s26", (-1369.5, 1.9, 649.0), (-1370.0, 2.8, 639.0), 24, 1.0)]


def render_sheet(prefix):
    """Re-import the exported file into an empty scene and render what the game will get: <prefix>_<view>.png and <prefix>.png."""
    bpy.ops.wm.read_factory_settings(use_empty=True); prefix.parent.mkdir(parents=True, exist_ok=True); sc_ = bpy.context.scene; B = lambda p: Vector((p[0], -p[2], p[1])); bpy.ops.import_scene.gltf(filepath=str(OUT))
    m = bpy.data.materials.new("Ground"); m.use_nodes = True; bs = m.node_tree.nodes["Principled BSDF"]; bs.inputs["Base Color"].default_value = (.16, .16, .165, 1); bs.inputs["Roughness"].default_value = .9
    for s in SITES.values():                           # bare DEM under each store; the streets belong to the game world
        x0, x1, z0, z1 = s["lot"]; x0, x1, z0, z1 = x0 - 50, x1 + 50, z0 - 50, z1 + 50; n = 24; V = [(x0 + (x1 - x0) * i / n, z0 + (z1 - z0) * j / n) for j in range(n + 1) for i in range(n + 1)]
        me = bpy.data.meshes.new("Ground"); me.from_pydata([B((x, dem(x, z), z)) for x, z in V], [], [(j * (n + 1) + i, (j + 1) * (n + 1) + i, (j + 1) * (n + 1) + i + 1, j * (n + 1) + i + 1) for j in range(n) for i in range(n)]); me.materials.append(m); sc_.collection.objects.link(bpy.data.objects.new("Ground", me))
    w = bpy.data.worlds.new("Sky"); w.use_nodes = True; bg = w.node_tree.nodes["Background"]; sc_.world = w; sun = bpy.data.lights.new("Sun", "SUN"); sun.color = (1, .94, .84); sun.angle = math.radians(2); so = bpy.data.objects.new("Sun", sun); sc_.collection.objects.link(so)
    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam")); cam.data.clip_end = 500; sc_.collection.objects.link(cam); sc_.camera = cam; r = sc_.render; r.engine = "CYCLES"; sc_.cycles.samples = 64; sc_.cycles.use_denoising = True; sc_.cycles.transparent_max_bounces = 12; r.resolution_x, r.resolution_y, r.resolution_percentage = 960, 640, 100; r.image_settings.file_format = "PNG"; sc_.view_settings.view_transform = "AgX"; tiles = []
    for name, key, a, b, lens, day in VIEWS:
        at, to = [(p[0], dem(p[0], p[2]) + p[1], p[2]) for p in (a, b)]; cam.location = B(at); cam.rotation_euler = (B(to) - B(at)).to_track_quat("-Z", "Y").to_euler(); cam.data.lens = lens; d = unit((to[0] - at[0], 0, to[2] - at[2])); so.rotation_euler = B((d[0] * .55 + d[2] * .45, -.80, d[2] * .55 - d[0] * .45)).to_track_quat("-Z", "Y").to_euler()      # sun over the camera's shoulder
        sun.energy = 3.4 if day > .5 else 0.0; bg.inputs[0].default_value = (.42, .55, .78, 1) if day > .5 else (.16, .20, .42, 1); bg.inputs[1].default_value = .9 if day > .5 else .16; p = prefix.parent / f"{prefix.name}_{name}.png"; r.filepath = str(p); bpy.ops.render.render(write_still=True)
        im = bpy.data.images.load(str(p)); px = np.empty(len(im.pixels), np.float32); im.pixels.foreach_get(px); tiles.append(px.reshape(im.size[1], im.size[0], im.channels)[::-1, :, :3].copy()); bpy.data.images.remove(im)
    out = prefix.parent / f"{prefix.name}.png"; write_png(out, np.vstack([np.hstack(tiles[i:i + 2]) for i in range(0, len(tiles), 2)])); print(f"inspection sheet: {out}")


def main():
    if "--dry-run" in ARGS:
        check(build())
        if "--textures" in ARGS:
            if np is None: sys.exit("--textures needs a Python with NumPy")
            k = ARGS.index("--textures") + 1; check_textures(Path(ARGS[k]) if k < len(ARGS) and not ARGS[k].startswith("--") else None)
        print("DRY RUN OK: nothing exported"); return
    if bpy is None or np is None: sys.exit("run this inside Blender, or pass --dry-run")
    render = arg("--render"); bpy.ops.wm.read_factory_settings(use_empty=True); want = check(build()); tmp = Path(tempfile.mkdtemp(prefix="plaid_tex_")); OUT.parent.mkdir(parents=True, exist_ok=True)
    try:
        to_objects(make_materials(tmp)); bpy.context.view_layer.update()
        bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", export_yup=True, export_apply=False, export_image_format="AUTO", export_tangents=True, export_vertex_color="ACTIVE", export_all_vertex_colors=False, export_animations=False, export_cameras=False, export_lights=False)
        patch_glb(OUT); verify_glb(OUT, want)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    if render: render_sheet(Path(render))


if __name__ == "__main__":
    main()
