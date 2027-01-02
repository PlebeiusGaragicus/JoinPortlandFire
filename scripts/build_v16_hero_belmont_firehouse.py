#!/usr/bin/env python3
"""
V16  HISTORIC BELMONT FIREHOUSE  (old Portland Engine 9, now the Safety Learning Center & Fire Museum)
------------------------------------------------------------------------------------------------------
Blender --background --python-exit-code 1 --python scripts/build_v16_hero_belmont_firehouse.py [-- --render /tmp/v16_hero_belmont_firehouse]
python3 scripts/build_v16_hero_belmont_firehouse.py --dry-run     geometry, bounds, markers, walkability; also every 2048 px sheet when NumPy is there
Options: --out-dir DIR     --no-textures (with --dry-run)

  900 SE 35th Ave   1S1E01AB-9000-B1, id 207769, 1912-13    v16_hero_belmont_firehouse.glb    BelmontFirehouse_Markers

Sources (looked at, not invented)
  data/buildings.geojson            footprint 27.79 x 10.93 m, lidar 11.66 m to the tower top and 9.70 m on average, above 47.87 m
  Wikimedia Commons (Another Believer)  SE 35th front March 2014 and April 2015, corner and whole Belmont side July 2011
  placespages.blogspot.com          fronts, interior and fire pole September 2008; copies of the circa 1912 and circa 1963 prints
  portland.gov Belmont Firehouse Museum  the circa 1912 print, the 1950s slide with T6 and E9 over the doors, hall photographs of 2025
  PortlandMaps Summer 2024 ortho    roof plant, tower plan, bollard line, ivy on the south parapet
  pbot_sidewalks_v4.glb             kerb line and walk height round the corner
The 2014 front was rectified on the survey width; the Belmont side was measured in two 2011 photographs, which agree within 0.13 m.
Height scale: lidar, brick courses of 76 mm, twelve-foot sectional doors and a seven-foot entry leaf all give the same factor.

Where the brief and the evidence disagree (the photographs win)
  * The two arched apparatus bays and their timber doors went in 1963. Since 2006 the front has a cream stucco ground floor with two aluminium
    sectional doors and an entry between them. That is what stands here; the 1912 front is drawn on the plaque beside the door.
  * No photograph shows a carved FIRE STATION / ENGINE 9 / 1912 lintel. The building carries a painted board, HISTORIC BELMONT FIREHOUSE.
  * The bracketed cornice is gone too: its scar is the band of bright red brick, and the eight brackets under it survive.
  * Trim is ochre brick, not sandstone or terracotta. Belt, water table, arches, hoods and pilasters are all built of it.
  * 1S1E01AB-9000-B1 is the firehouse itself. There is no retail footprint beside it: east is a parking lot, south a house (908 SE 35th).
  * The Gamewell box and the wall plaque on the corner were asked for; no photograph shows them outside. They are one node, BF_Exhibit.
Not photographed: the south and east walls, the upper rooms, and the roof except from above.

Authored in Godot world metres (x east, y up, z south), exported 1:1, mounts at Vector3.ZERO.
Markers: BOX_ walls, FLOOR_ slabs, PROP_ furniture, POLE_ and BOLLARD_ cylinders standing on their origin.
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
except ImportError:                                    # the geometry half of --dry-run needs no NumPy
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
OUT = Path(arg("--out-dir", ROOT / "godot_sim" / "assets_v4")) / "v16_hero_belmont_firehouse.glb"
N = 2048                                               # every texture is N x N
BURY = 1.25                                            # foundations go this far under the lowest ground at the walls
PRE, MARKERS, BUDGET, MATS = "BF", "BelmontFirehouse_Markers", (13000, 16500), ("Walls", "TrimInterior", "Signage", "GlassClear")
BLDG, BRIEF = "1S1E01AB-9000-B1", (-449.2, -421.4, -637.4, -626.4)

# ------------------------------------------------------------------------------------------------ survey data
_o = json.loads((ROOT / "data/station9_location.json").read_text()); LON0, LAT0 = _o["lon"], _o["lat"]; _r = math.radians(LAT0)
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


def local(c): return ((c[0] - LON0) * KX, -(c[1] - LAT0) * KY)


def load_site():
    """The firehouse footprint as sw, se, ne, nw corners, its lidar heights, and every other footprint round the corner."""
    hero, rings = None, []
    for f in json.loads((ROOT / "data/buildings.geojson").read_text())["features"]:
        g, p = f["geometry"], f["properties"]
        for poly in g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]:
            ring = [local(c) for c in poly[0]][:-1]; x, z = ring[0]
            if p["BLDG_ID"] == BLDG: assert p["BLDG_ADDR"] == "900 SE 35TH AVE" and len(ring) == 4; hero = {"ring": ring, "surf": p["SURF_ELEV"] * .3048, "max": p["MAX_HEIGHT"] * .3048, "avg": p["AVG_HEIGHT"] * .3048}
            elif -500 < x < -380 and -700 < z < -590: rings.append((p["BLDG_ID"], ring))
    assert hero, BLDG; R = hero["ring"]; hero["corners"] = (min(R, key=lambda p: p[0] - p[1]), max(R, key=lambda p: p[0] + p[1]), max(R, key=lambda p: p[0] - p[1]), min(R, key=lambda p: p[0] + p[1]))
    return hero, rings


HERO, RINGS = load_site()
F0 = 47.82                                             # museum floor, 2 to 4 cm above the public walk at the entry
KERB_W, KERB_N = -453.50, -639.10                      # back of the rendered kerb on SE 35th and on Belmont
WALK = ((-450.60, 47.795, 47.705), (47.83, 48.01))     # rendered walk: inner edge on SE 35th with its height at the north and south corner; Belmont side, west and east


# ------------------------------------------------------------------------------------------------ colours and vectors
def srgb(r, g, b):
    f = lambda c: (c / 255.0) / 12.92 if c <= 10.31 else ((c / 255.0 + 0.055) / 1.055) ** 2.4
    return (f(r), f(g), f(b), 1.0)


WHITE, OFFW, CREAM = (1.0, 1.0, 1.0, 1.0), srgb(238, 238, 234), srgb(232, 226, 206)
BLACK, CHAR, DARK, STEELG = srgb(28, 29, 32), srgb(64, 66, 72), srgb(46, 48, 54), srgb(150, 154, 160)
ALU, CHROME, GALV, BRASS = srgb(206, 211, 216), srgb(232, 234, 238), srgb(176, 180, 184), srgb(226, 176, 84)
TAN, RUSTP, OXIDE = srgb(218, 186, 146), srgb(132, 58, 44), srgb(116, 50, 38)            # window trim, side doors and conduit, cornice brackets: read off the photographs
BOLL, BRONZE, FLUE, COPE = srgb(44, 50, 66), srgb(84, 66, 50), srgb(196, 202, 208), srgb(122, 120, 114)
HYDR, APPAR, BEAMC, POT = srgb(240, 84, 28), srgb(196, 24, 26), srgb(24, 56, 54), srgb(186, 112, 94)
GREEN, GREEN2, OAKC, NICK = srgb(74, 118, 58), srgb(120, 150, 66), srgb(170, 108, 62), srgb(190, 184, 168)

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


AXES = ((1.0, 0, 0), UP, (0, 0, 1.0))


# ------------------------------------------------------------------------------------------------ texture sheets
# Band sheets: each band runs the full width and repeats along u. name: (pixel rows, metres tall, metres wide, repeats upwards)
WALLS = {"CLINKER": (768, 3.66, 10.24, True), "GOLD": (256, 1.22, 10.24, True), "RED": (96, .457, 10.24, False), "GOLDS": (96, .22, 10.24, False), "DARKS": (64, .21, 10.24, False), "COMMON": (384, 1.83, 10.24, True), "STUCCO": (384, 3.2, 17.0, True)}
TRIM = {"PAINT": (64, .5, 16.0, False), "METAL": (64, .5, 16.0, False), "STEEL": (64, .5, 16.0, False), "RUBBER": (32, .1, 6.4, False), "FLOOR": (384, 4.0, 21.3, True), "CEIL": (128, 2.0, 32.0, True), "INWALL": (128, 2.0, 32.0, True),
        "REDBRK": (256, 1.35, 10.8, False), "WOOD": (128, 1.0, 16.0, True), "CONC": (256, 2.0, 16.0, True), "ROOF": (384, 6.0, 32.0, True), "PAVE": (160, 1.52, 19.5, True)}


def _rows(*sheets):
    out = {}
    for name, bands in sheets:
        y = 0
        for k, b in bands.items(): out[k] = (name, y, y + b[0]) + b[1:]; y += b[0]
        assert y == N, (name, y)
    return out


BAND = _rows(("Walls", WALLS), ("TrimInterior", TRIM))
# Signage sheet: pixel rectangles (x, y, w, h), y down; the bottom 64 rows are flat colour swatches. CUT regions have their own outline in the alpha channel
REG = {"BOARD": (0, 0, 1040, 310), "FLAG": (1040, 0, 500, 300), "CROSS": (1540, 0, 320, 320), "FIREBOX": (1860, 0, 188, 320), "DORM": (0, 320, 1024, 384), "CABF": (1024, 320, 520, 560), "SLAB": (1544, 320, 250, 560), "PLAQUE": (1794, 320, 254, 300),
       "NAMES": (1794, 620, 254, 260), "KITCHEN": (0, 704, 512, 256), "CLASS": (512, 704, 512, 256), "WHEEL": (1024, 880, 420, 420), "DOORTXT": (1444, 880, 320, 400), "TRANSOM": (1764, 880, 284, 60), "METERS": (1764, 940, 140, 140), "VENT": (1904, 940, 144, 140),
       "EXHIBIT": (1764, 1080, 284, 200), "COMMUNITY": (0, 960, 150, 500), "EDUCATION": (150, 960, 150, 500), "HISTORY": (300, 960, 150, 500), "WELCOME": (450, 960, 280, 500), "ALARMARC": (730, 960, 294, 300), "NEWS": (730, 1260, 294, 200), "LATTICE": (1024, 1300, 420, 220),
       "POWER": (1444, 1280, 300, 240), "FAN": (1764, 1290, 200, 200), "HORSE": (0, 1460, 720, 300), "MAPBOARD": (720, 1460, 300, 300), "LEAF": (1024, 1520, 300, 300), "CABS": (1324, 1520, 520, 300), "CHIEF": (1844, 1520, 204, 300), "CHAIN": (0, 1770, 1024, 40), "WHEELB": (1024, 1820, 160, 160)}
CUT = ("BOARD", "CROSS", "WHEEL", "DOORTXT", "TRANSOM", "LEAF", "CHAIN", "WHEELB", "ALARMARC")
SWATCH = {n: i for i, n in enumerate(["white", "led", "warm", "red", "lime", "emerald", "cream", "yellow", "amber", "ice", "blue", "black", "screen", "navy", "dusk", "offwhite"])}

# ------------------------------------------------------------------------------------------------ mesh buckets
OBJ, BUCKETS, MARK, DROPPED, RNG = "", {}, [], 0, random.Random(912)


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
    """Flat convex polygon in a band. out: a vector the visible side must face, otherwise counter-clockwise is trusted. tr: the part of the band to show."""
    mat, y0, y1, hm, wm, rep = BAND[name]; pts = [tuple(p) for p in pts]; n = normal(pts)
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
    sw = name[0] == "*"; band = "PAINT" if sw else name; mat, y0, y1, _, wm, _ = BAND[band]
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


def flat(name, x0, x1, z0, z1, y, col=WHITE, up=True):
    T(name, [(x0, y, z1), (x1, y, z1), (x1, y, z0), (x0, y, z0)], col, UP if up else (0, -1, 0))


def slab_marker(a, b, c, d, t=.25):
    """Oriented floor collider under the quad a b c d (top face, a-b along its first axis, d beside a)."""
    X, Z = sub(b, a), sub(a, d); up = unit(cross(Z, X)); m = sc(add(add(a, b), add(c, d)), .25); ux = unit(X); mark("FLOOR", comb(m, (-t / 2, up)), (ux, up, cross(ux, up)), (norm(X), t, norm(Z)))


def box_mark(c, size, R=AXES, kind="PROP"): mark(kind, c, R, size)


def post_mark(kind, x, y, z, r, h): mark(kind, (x, y, z), AXES, (2 * r, h, 2 * r))

# ================================================================================================ the firehouse
T_ = .33                                               # wall thickness
SW_, SE_, NE_, NW_ = HERO["corners"]
W, NO, EA, SO = Wall(NW_, SW_), Wall(NE_, NW_), Wall(SE_, NE_), Wall(SW_, SE_)          # SE 35th front, Belmont side, rear, south
LN = NO.L
BASE = min(dem(a[0] + (b[0] - a[0]) * k / 40, a[1] + (b[1] - a[1]) * k / 40) for a, b in zip(HERO["corners"], HERO["corners"][1:] + HERO["corners"][:1]) for k in range(40))
BOT = BASE - BURY
H = lambda v: F0 + v                                   # heights below are metres above the museum floor
COPING, DECK, STORY2, CEIL1 = 10.15, 9.60, 5.05, 4.62  # parapet, roof (lidar average), upper floor, hall ceiling
HALL = 17.0                                            # the apparatus hall ends this far behind the front
TOWER = 24.85                                          # hose tower: from here to the east end
# openings: (from, to, sill, head). The Belmont side is listed from the west corner, as measured, and turned round by X()
X = lambda a, b: (LN - b, LN - a)
TRIPLES_N = ((2.46, 4.55, 6.17, 8.18), (6.65, 8.81, 6.17, 8.18), (22.93, 25.02, 6.17, 8.18))
SINGLES_N = ((17.14, 18.36, 6.17, 8.18), (20.40, 21.63, 6.17, 8.18)); TINY_N = ((11.79, 12.71, 7.36, 8.18), (13.04, 13.96, 7.36, 8.18), (14.29, 15.19, 7.36, 8.18))
ARCHES = ((2.60, 3.98), (6.96, 8.38), (13.33, 14.81), (18.47, 19.94)); ARCH_W = [(a + .13, b - .13, 1.91, 3.44) for a, b in ARCHES]
SMALL_N = ((22.69, 23.60, 1.38, 2.93), (24.47, 25.10, 3.82, 4.99), (26.36, 27.00, 3.82, 4.99), (26.38, 27.02, 6.35, 7.72)); DOORS_N = ((10.32, 11.28, .07, 2.84), (24.34, 25.50, .17, 2.84), (26.34, 27.46, .18, 2.62))
FRONT = ((1.36, 3.64, 6.20, 8.15), (4.33, 6.60, 6.20, 8.15), (7.29, 9.57, 6.20, 8.15)); BAY = (1.40, 9.60, 0.0, 3.72)
PIL = ((.73, 1.23), (3.74, 4.27), (6.66, 7.19), (9.70, 10.20))                          # ochre pilasters between the front windows


def reveal(w, a, b, c, d, t=T_, side=("CLINKER", tint(WHITE, .8)), sill=True):
    """Brick returns of an opening."""
    for u, o in ((a, w.u), (b, sc(w.u, -1))): skin(side[0], [w.p(u, c, 0), w.p(u, c, -t), w.p(u, d, -t), w.p(u, d, 0)], side[1], o)
    skin(side[0], [w.p(a, d, 0), w.p(b, d, 0), w.p(b, d, -t), w.p(a, d, -t)], tint(side[1], .8), (0, -1, 0), w.u)
    if sill: skin(side[0], [w.p(a, c, 0), w.p(b, c, 0), w.p(b, c, -t), w.p(a, c, -t)], side[1], UP, w.u)


def light(w, a, b, c, d, cols, rows, split, z):
    """One double-hung light: meeting rail, small panes above, glass."""
    m = c + split * (d - c) if split else c
    if split: w.b("PAINT", a, b, m - .03, m + .035, z - .05, z + .03, TAN, ends=False, bottom=True)
    for k in range(1, cols): u = a + (b - a) * k / cols; w.q("PAINT", u - .012, u + .012, m + .035 if split else c, d, z + .012, TAN)
    for k in range(1, rows): v = m + (d - m) * k / rows; w.q("PAINT", a, b, v - .012, v + .012, z + .014, TAN)
    glass(w.r(a, b, c, d, z), w.n)


def window(w, a, b, c, d, kind):
    """Timber window in a brick opening. kind: triple, single, tiny."""
    part("Windows"); c, d = H(c), H(d); z, f = -.13, .085; reveal(w, a, b, c, d)
    for u in (a, b - f): w.b("PAINT", u, u + f, c, d, z - .06, z + .05, TAN, top=False)
    w.b("PAINT", a, b, d - f, d, z - .06, z + .05, TAN, ends=False, bottom=True); w.b("PAINT", a, b, c, c + .07, z - .06, z + .09, TAN, ends=False)
    c1, d1, a1, b1 = c + .07, d - f, a + f, b - f
    if kind == "triple":
        s, m = .44, .15
        for u in (a1 + s, b1 - s - m): w.b("PAINT", u, u + m, c1, d1, z - .06, z + .045, TAN, top=False)
        for p, q, n in ((a1, a1 + s, 2), (a1 + s + m, b1 - s - m, 4), (b1 - s, b1, 2)): light(w, p, q, c1, d1, n, 3 if n == 4 else 2, .56, z)
    else: light(w, a1, b1, c1, d1, 4 if b - a > .8 else 3, 2, .56 if kind == "single" else 0, z)


def blind_arch(w, a, b):
    """Ochre surround, springing course and stepped keystone over a Belmont window; the tympanum stays clinker."""
    part("Trim"); v0, vs, rise, t, e = H(1.80), H(3.50), .66, .13, .035; c, ro = (a + b) / 2, (b - a) / 2
    for u in (a, b - t): w.b("GOLD", u, u + t, v0 + .11, vs, 0, e, WHITE, top=False)
    w.b("GOLDS", a - .03, b + .03, v0, v0 + .11, 0, .07, tint(WHITE, .85), bottom=True); w.b("GOLDS", a + t, b - t, H(3.44), H(3.56), 0, e, WHITE, ends=False, bottom=True); n = 12
    P = [[w.p(c - r * math.cos(math.pi * k / n), vs + q * math.sin(math.pi * k / n), z) for k in range(n + 1)] for r, q, z in ((ro, rise, e), (ro - t, rise - t, e), (ro, rise, 0), (ro - t, rise - t, 0))]
    for k in range(n):
        ax = sub(P[0][k + 1], P[0][k]); mid = sub(P[0][k], P[1][k]); T("GOLDS", [P[1][k], P[1][k + 1], P[0][k + 1], P[0][k]], WHITE, w.n, ax); T("GOLDS", [P[0][k], P[0][k + 1], P[2][k + 1], P[2][k]], WHITE, mid, ax); T("GOLDS", [P[1][k], P[1][k + 1], P[3][k + 1], P[3][k]], tint(WHITE, .7), sc(mid, -1), ax)
    for u, h, k in ((-.10, .27, .96), (0, .34, 1.06), (.10, .27, .9)): w.b("GOLD", c + u - .048, c + u + .048, vs + rise - t - .02, vs + rise - t + h, 0, .075, tint(WHITE, k), bottom=True)


def hood(w, a, b, v):
    """Flared ochre lintel with a raised middle over the side doors."""
    part("Trim"); m = (a + b) / 2; n = 9
    for k in range(n): u0, u1 = a + (b - a) * k / n, a + (b - a) * (k + 1) / n; w.b("GOLD", u0 + .005, u1 - .005, H(v), H(v) + (.22, .24, .25, .33, .40, .33, .25, .24, .22)[k], 0, .04, tint(WHITE, (.92, 1.05, .98)[k % 3]), bottom=True)


def drop(w, u, v=10.02):
    """The little ochre pendants under the coping."""
    part("Trim"); w.b("GOLD", u - .075, u + .075, H(v) - .12, H(v), 0, .035, WHITE, bottom=True); w.b("GOLD", u - .037, u + .037, H(v) - .30, H(v) - .12, 0, .03, tint(WHITE, .92), top=False, bottom=True)


def shell():
    """Four brick walls with their ochre work, parapets and colliders."""
    north = [X(a, b) + (H(c), H(d)) for a, b, c, d in (*TRIPLES_N, *SINGLES_N, *TINY_N, *ARCH_W, *SMALL_N, *DOORS_N)]; front = [(a, b, H(c), H(d)) for a, b, c, d in (*FRONT, BAY)]; rear = [(3.2, 4.25, H(.10), H(2.25))]; south = []
    part("Facade"); top = H(COPING)
    for w, ops, band in ((W, front, "CLINKER"), (NO, north, "CLINKER"), (EA, rear, "COMMON"), (SO, south, "COMMON")): panels(w, 0, w.L, BOT, top, ops, lambda a, b, c, d, w=w, band=band: w.q(band, a, b, c, d))
    # --- courses on the Belmont side: (band, bottom, top, projection, from, to)
    part("Trim")
    for n, c, d, e, a, b in (("GOLDS", 1.21, 1.33, .035, .05, 10.30), ("GOLDS", 1.21, 1.33, .035, 11.30, 24.30), ("GOLDS", 5.97, 6.19, .012, .05, LN - .05), ("RED", 8.93, 9.37, .008, .80, TOWER), ("GOLDS", 8.74, 8.93, .05, .74, TOWER + .06), ("DARKS", 8.20, 8.41, .014, .80, TOWER)): NO.b(n, *X(a, b), H(c), H(d), 0, e, WHITE, bottom=True)
    for a, b, c, d in (*TRIPLES_N, *SINGLES_N): NO.b("GOLDS", *X(a - .07, b + .07), H(c) - .11, H(c), -.06, .07, tint(WHITE, .88), bottom=True)
    NO.b("GOLDS", *X(11.66, 15.33), H(7.23), H(7.36), -.06, .06, tint(WHITE, .88), bottom=True); NO.b("GOLDS", *X(22.61, 23.70), H(1.27), H(1.38), -.06, .06, tint(WHITE, .88), bottom=True)
    for u in (22.57, 23.60): NO.b("GOLD", *X(u, u + .11), H(1.38), H(3.03), 0, .03, WHITE)
    NO.b("GOLDS", *X(22.57, 23.71), H(2.93), H(3.05), 0, .035, WHITE, bottom=True)
    for a, b, c, d in SMALL_N[1:]: NO.b("GOLDS", *X(a - .05, b + .05), H(c) - .10, H(c), -.06, .05, tint(WHITE, .8), bottom=True)
    for a, b in ARCHES: blind_arch(NO, *X(a, b))
    hood(NO, *X(10.18, 11.42), 2.84); hood(NO, *X(24.20, 25.64), 2.84)
    for u in (1.30, 5.00, 8.89, 12.80, 16.77, 20.79, 24.60): drop(NO, LN - u)
    # --- upper front: pilasters, sill, corbels, brackets, red cornice scar
    part("Trim")
    for n, c, d, e, a, b in (("RED", 8.93, 9.37, .008, .80, 10.13), ("GOLDS", 8.74, 8.93, .05, .70, 10.23), ("DARKS", 8.20, 8.41, .014, 1.23, 9.70), ("GOLDS", 5.98, 6.20, .012, .02, .56), ("GOLDS", 5.98, 6.20, .012, 10.37, 10.91), ("GOLDS", 5.95, 6.07, .10, .56, 10.37)): W.b(n, a, b, H(c), H(d), 0, e, WHITE, bottom=True)
    W.b("CONC", .54, 10.39, H(6.07), H(6.20), -.05, .15, COPE, bottom=True)
    for a, b in PIL:
        m = (a + b) / 2; W.b("GOLD", a, b, H(6.20), H(8.14), 0, .06, WHITE, top=False); W.b("GOLDS", a - .03, b + .03, H(8.14), H(8.26), 0, .10, tint(WHITE, .9), bottom=True); W.b("CONC", a - .05, b + .05, H(6.06), H(6.205), .15, .20, COPE, bottom=True)
        for s in (-.14, .14):
            W.b("GOLD", m + s - .05, m + s + .05, H(8.58), H(8.93), 0, .085, WHITE, bottom=True)
            for k, (v0, v1, o) in enumerate(((8.26, 8.36, .17), (8.36, 8.46, .25), (8.46, 8.58, .33))): W.b("PAINT", m + s - .085, m + s + .085, H(v0), H(v1), 0, o, tint(OXIDE, .9 + .1 * k), bottom=True)
        W.b("GOLD", a + .02, b - .02, H(5.80), H(5.96), 0, .09, WHITE, bottom=True); W.b("GOLDS", a + .05, b - .05, H(5.73), H(5.80), 0, .07, tint(WHITE, .8), bottom=True)
        for s in (-.15, .15): W.b("GOLD", m + s - .035, m + s + .035, H(5.53), H(5.73), 0, .045, WHITE, top=False, bottom=True)
    for u in (1.10, 3.92, 4.50, 5.46, 6.42, 7.01, 9.83): drop(W, u)
    # --- parapets: corner piers, the pedimented centre panel, metal coping, inner faces
    part("Facade"); t = T_; x = 4.18, 6.74
    for a, b in ((0, .79), (W.L - .79, W.L)): W.b("CLINKER", a, b, top, H(10.32), -.79, .03, WHITE, back=True); W.b("CONC", a - .03, b + .03, H(10.32), H(10.42), -.82, .06, COPE, back=True, bottom=True)
    NO.q("CLINKER", LN - .79, LN, top, H(10.32), .03)
    W.b("CLINKER", *x, H(9.37), H(10.22), 0, .04, WHITE, back=False); P = [(x[0] - .05, 10.22), (x[1] + .05, 10.22), (x[1] + .05, 10.32), (5.46 + .62, 10.57), (5.46 - .62, 10.57), (x[0] - .05, 10.32)]
    for d, o in ((.07, W.n), (-t - .03, sc(W.n, -1))): T("CONC", [W.p(u, H(v), d) for u, v in P], COPE, o)
    for (a, c), (b, d) in zip(P, P[1:] + P[:1]): T("CONC", [W.p(a, H(c), .07), W.p(b, H(d), .07), W.p(b, H(d), -t - .03), W.p(a, H(c), -t - .03)], tint(COPE, 1.05), comb((0, 0, 0), (d - c, W.u), (a - b, UP)), W.u)
    W.q("COMMON", x[0], x[1], top, H(10.22), -t); skin("COMMON", W.r(*x, top, H(10.22), -t), WHITE, sc(W.n, -1))
    for w, spans in ((W, ((.79, x[0]), (x[1], W.L - .79))), (NO, ((LN - TOWER, LN - .79),)), (EA, ((0, EA.L - 2.85),)), (SO, ((.79, SO.L),))):
        for a, b in spans: w.b("METAL", a, b, top, top + .07, -t - .03, .045, CHAR, back=True, bottom=True)
        part("Roof"); skin("COMMON", w.r(t, w.L - t, H(DECK) - .02, top, -t), tint(WHITE, .9), sc(w.n, -1)); part("Facade")
    solid(NO, 0, LN, BOT, top, -t, 0); solid(SO, 0, SO.L, BOT, top, -t, 0); solid(EA, 0, EA.L, BOT, top, -t, 0)


def stucco_front():
    """Cream ground floor of 1963 with the sectional doors and entry of 2006."""
    a, b, c, d = BAY; part("Facade"); e = .045; R = -.42; sill = H(0)
    for p, q, v0, v1 in ((.05, a, BOT, H(5.0)), (b, W.L - .05, BOT, H(5.0)), (a, b, H(d), H(5.0))): W.q("STUCCO", p, q, v0, v1, e)
    skin("METAL", [W.p(.05, H(5.0), e), W.p(W.L - .05, H(5.0), e), W.p(W.L - .05, H(5.02), 0), W.p(.05, H(5.02), 0)], STEELG, UP, W.u)
    for u, o in ((.05, sc(W.u, -1)), (W.L - .05, W.u)): skin("STUCCO", [W.p(u, BOT, 0), W.p(u, BOT, e), W.p(u, H(5.0), e), W.p(u, H(5.0), 0)], WHITE, o)
    for u in (.80, W.L - .80): W.q("PAINT", u - .008, u + .008, sill - .1, H(5.0), e + .002, tint(CREAM, .55))
    for u, o, n, k in ((a, W.u, "STUCCO", WHITE), (b, sc(W.u, -1), "METAL", GALV)): skin(n, [W.p(u, sill, e), W.p(u, sill, R), W.p(u, H(d), R), W.p(u, H(d), e)], k, o)
    skin("STUCCO", [W.p(a, H(d), e), W.p(b, H(d), e), W.p(b, H(d), R - .1), W.p(a, H(d), R - .1)], tint(WHITE, .8), (0, -1, 0), W.u); T("CONC", [W.p(a, sill, .06), W.p(b, sill, .06), W.p(b, sill, -T_ - .2), W.p(a, sill, -T_ - .2)], OFFW, UP)
    skin("CONC", [W.p(a, sill - .25, .06), W.p(b, sill - .25, .06), W.p(b, sill, .06), W.p(a, sill, .06)], OFFW, W.n)
    part("Doors")
    for u0, u1 in ((a, 1.50), (4.58, 4.80), (5.98, 6.20), (9.40, b)): W.b("METAL", u0, u1, sill, H(d), R - .09, R + .06, ALU, back=True, top=False)
    for u0, u1 in ((1.50, 4.58), (6.20, 9.40)):        # six panels of three lights, the lowest one solid
        hgt = (d - .06) / 6
        for k in range(7): v = .03 + hgt * k; W.b("METAL", u0, u1, H(v) - (.03 if k else 0), H(v) + (.045 if k < 6 else .03), R - .045, R + .02, ALU, ends=False, bottom=k > 0, back=True)
        for k in range(4): u = u0 + (u1 - u0 - .075) * k / 3; W.b("METAL", u, u + .075, H(.03), H(d - .03), R - .045, R + .015, ALU, top=False, back=True)
        W.q("PAINT", u0, u1, H(.05), H(hgt), R - .015, srgb(172, 178, 184)); skin("PAINT", W.r(u0, u1, H(.05), H(hgt), R - .02), srgb(172, 178, 184), sc(W.n, -1)); glass(W.r(u0, u1, H(hgt + .04), H(d - .05), R - .012), W.n); solid(W, u0 - .1, u1 + .22, sill, H(d), R - .12, R + .06)
        W.b("STEEL", (u0 + u1) / 2 - .11, (u0 + u1) / 2 + .11, H(.30), H(.34), R + .01, R + .06, CHROME, bottom=True)
    u0, u1, h = 4.80, 5.98, 2.13                       # entry: transom over one glazed leaf, standing open so the museum can be walked into
    W.b("METAL", u0, u1, H(h), H(h + .10), R - .07, R + .05, ALU, ends=False, bottom=True, back=True); W.b("METAL", u0, u1, H(d - .09), H(d), R - .07, R + .05, ALU, ends=False, bottom=True, back=True); glass(W.r(u0, u1, H(h + .10), H(d - .09), R), W.n)
    o, w_, s = W.p(u0 + .02, 0, R + .03), 1.12, 1.45; L = Wall((o[0], o[2]), (o[0] + w_ * (math.cos(s) * W.u[0] + math.sin(s) * W.n[0]), o[2] + w_ * (math.cos(s) * W.u[2] + math.sin(s) * W.n[2]))); v0, v1 = H(.02), H(h - .01)
    for p, q, r, t in ((0, L.L, v0, v0 + .26), (0, L.L, v1 - .11, v1), (0, .10, v0 + .26, v1 - .11), (L.L - .10, L.L, v0 + .26, v1 - .11)): L.b("METAL", p, q, r, t, -.025, .025, ALU, back=True, bottom=True)
    glass(L.r(.10, L.L - .10, v0 + .26, v1 - .11), L.n); [tube("STEEL", [L.p(L.L - .05, H(.95), z), L.p(L.L - .05, H(.98), z * 2.6), L.p(L.L - .05, H(1.24), z * 2.6), L.p(L.L - .05, H(1.27), z)], .012, 5, CHROME) for z in (.03, -.03)]
    solid(L, 0, L.L, v0, v1, -.03, .03, "PROP")
    part("Signs"); S("TRANSOM", W.r(u0 + .05, u1 - .05, H(h + .13), H(h + .34), R + .012)); S("DOORTXT", L.r(.14, L.L - .14, H(1.02), H(1.98), .012))
    solid(W, 0, a, BOT, H(COPING), -T_, .04); solid(W, b, W.L, BOT, H(COPING), -T_, .04); solid(W, a, b, H(d), H(COPING), -T_, .04)


def front_fittings():
    """The name board and its Maltese cross, flagpole, lamps, mailbox, card reader."""
    part("Signs"); c, v, hw, hh = 5.62, H(4.80), 1.80, .52; q = .15
    notch = lambda sx, sy: [(sx * (hw - q * math.sin(t)), sy * (hh - q * math.cos(t))) for t in (0, .55, 1.02, 1.5708)]                      # concave corners
    O = W.p(c, v, .095); ring = notch(1, 1)[::-1] + notch(-1, 1) + notch(-1, -1)[::-1] + notch(1, -1)
    for (x0, y0), (x1, y1) in zip(ring, ring[1:] + ring[:1]): p = lambda x, y, d: comb(O, (x, W.u), (y, UP), (d, W.n)); skin("PAINT", [p(x0, y0, .03), p(x0, y0, -.05), p(x1, y1, -.05), p(x1, y1, .03)], srgb(178, 34, 46), comb((0, 0, 0), (y1 - y0, W.u), (x0 - x1, UP)))
    f = .03; u0, u1, v0, v1 = c - 1.92, c + 1.92, v - .572, v + .572; S("BOARD", W.r(u0, u1, v0, v1, .095 + f))
    cyl("PAINT", W.p(c, H(4.34), .10), W.p(c, H(4.34), .165), .30, .30, 12, BRASS)
    S("CROSS", W.r(c - .46, c + .46, H(4.34) - .46, H(4.34) + .46, .172))
    part("Fittings"); a = W.p(5.50, H(6.20), .07); tilt = math.radians(21); ax = comb((0, 0, 0), (math.cos(tilt), UP), (math.sin(tilt), W.n)); P = lambda t: comb(a, (t, ax)); tube("PAINT", [P(0), P(1.5), P(4.45)], [.075, .065, .035], 8, OFFW); tube("PAINT", [P(4.45), P(4.48), P(4.55), P(4.64), P(4.71), P(4.74)], [.03, .06, .10, .10, .06, .01], 8, srgb(150, 84, 50))
    for s in (-1, 1): tube("PAINT", [P(2.05), W.p(5.50 + s * 1.05, H(8.12), .02)], .012, 3, TAN)
    part("Signs"); nx, nh = 7, 4; top, drop_ = 4.20, 1.05                                                                           # flag hanging in folds from the upper pole
    G = [[comb(P(top - drop_ * j / nh), (.045 + .95 * (i / nx) ** 1.15, W.n), (-.95 * (i / nx) ** 1.35, UP), (.10 * math.sin(i * 1.5 + j * .5) * (i / nx), W.u)) for i in range(nx + 1)] for j in range(nh + 1)]
    V_ = [p for r in G for p in r]; uv = [_uv("FLAG", i / nx, 1 - j / nh) for j in range(nh + 1) for i in range(nx + 1)]; F = [(j * (nx + 1) + i, (j + 1) * (nx + 1) + i, (j + 1) * (nx + 1) + i + 1, j * (nx + 1) + i + 1) for j in range(nh) for i in range(nx)]
    emit("Signage", V_, uv, WHITE, F, True); emit("Signage", V_, uv, tint(WHITE, .92), [f[::-1] for f in F], True)
    part("Fittings")
    for u in (3.92, 7.12):                             # twin spots on a conduit under the board
        W.b("METAL", u - .05, u + .05, H(3.80), H(3.90), .045, .10, CHAR, bottom=True); q = W.p(u, H(3.95), .16); box("METAL", q, (.10, .12, .15), CHAR, (W.u, UP, W.n), ""); E("led", [comb(q, (i * .04, W.u), (j * .05, UP), (.078, W.n)) for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))])
    tube("METAL", [W.p(3.97, H(3.82), .06), W.p(7.07, H(3.82), .06)], .012, 4, srgb(206, 206, 196))
    for u in (.50, 10.42): W.b("METAL", u - .05, u + .05, H(3.56), H(3.66), .045, .09, STEELG, bottom=True); q = W.p(u, H(3.61), .15); cyl("*warm", add(q, (0, .07, 0)), add(q, (0, -.09, 0)), .05, .05, 8, WHITE, True); cyl("METAL", add(q, (0, .07, 0)), add(q, (0, .11, 0)), .07, .05, 8, STEELG)
    W.b("METAL", .92, 1.27, H(1.42), H(1.78), .045, .24, BLACK, bottom=True); W.b("METAL", .94, 1.25, H(1.78), H(1.84), .045, .20, CHAR); W.b("METAL", 9.88, 9.97, H(1.20), H(1.36), .045, .085, BLACK, bottom=True); E("red", W.r(9.905, 9.945, H(1.31), H(1.335), .087))


def belmont_fittings():
    """Windows, side doors, banners, meters, conduits and vents of the Belmont side, and the two uncut walls."""
    for o in FRONT: window(W, *o, "triple")
    for kind, ops in (("triple", TRIPLES_N), ("single", SINGLES_N), ("tiny", TINY_N), ("single", ARCH_W), ("single", SMALL_N[:1] + SMALL_N[3:]), ("tiny", SMALL_N[1:3])):
        for a, b, c, d in ops: window(NO, *X(a, b), c, d, kind)
    for k, (a, b, c, d) in enumerate(DOORS_N):         # casing, transom, oxide-red leaf
        u0, u1 = X(a, b); c, d = H(c), H(d); part("Doors"); z = -.20; reveal(NO, u0, u1, c, d, sill=False); f = .08; col = TAN if k < 2 else RUSTP; NO.b("CONC", u0, u1, c - .14, c, -T_, .05, OFFW, bottom=True)
        for u in (u0, u1 - f): NO.b("PAINT", u, u + f, c, d, z - .05, z + .05, col, top=False)
        NO.b("PAINT", u0, u1, d - f, d, z - .05, z + .05, col, ends=False, bottom=True); h = d - .52 if k < 2 else d - f
        if k < 2: NO.b("PAINT", u0 + f, u1 - f, h, h + .07, z - .05, z + .05, col, ends=False, bottom=True); light(NO, u0 + f, u1 - f, h + .07, d - f, 4 if k == 0 else 6, 2, 0, z)
        p, q = u0 + f, u1 - f; NO.q("PAINT", p, q, c, h, z, RUSTP); skin("PAINT", NO.r(p, q, c, h, z - .045), DARK, sc(NO.n, -1))
        if k < 2: NO.b("PAINT", p + .11, q - .11, c + 1.12, h - .16, z, z + .018, OFFW); NO.q("*navy", p + .14, q - .14, c + 1.15, h - .19, z + .022)
        for v0, v1 in ((.16, .50), (.58, .98)) if k < 2 else ((.16, .72), (.84, 1.40), (1.52, 2.10)): NO.b("PAINT", p + .12, q - .12, c + v0, c + v1, z, z + .016, tint(RUSTP, .84))
        tube("METAL", [NO.p(p + .06, c + 1.02, z), NO.p(p + .06, c + 1.02, z + .06)], [.03, .034], 6, BRASS, True)
    part("Signs")
    for name, u in (("HISTORY", 1.83), ("EDUCATION", 5.33), ("COMMUNITY", 8.92)):                                                   # vinyl banners on sprung arms
        u = LN - u; a, b, c, d = NO.p(u, H(3.32), .16), NO.p(u, H(3.32), .72), NO.p(u, H(5.12), .72), NO.p(u, H(5.12), .16); S(name, [b, a, d, c]); S(name, [a, b, c, d])
        part("Fittings"); [tube("METAL", [NO.p(u, H(v), 0), NO.p(u, H(v), .76)], .016, 4, FLUE) for v in (3.30, 5.14)]; NO.b("METAL", u - .30, u - .12, H(5.12), H(5.30), 0, .09, OFFW, bottom=True); part("Signs")
    part("Fittings"); N_ = lambda u, v, d=.05: NO.p(LN - u, H(v), d); pipe = lambda P, r, col, n=5: tube("METAL", [N_(*p) for p in P], r, n, col)
    pipe([(12.05, 5.90), (12.05, 1.70)], .022, FLUE); pipe([(2.05, 5.90), (12.05, 5.90)], .018, FLUE, 4); pipe([(2.05, 5.90), (2.05, 7.66), (.05, 7.86)], .020, FLUE, 4); pipe([(1.15, 4.9), (2.05, 4.9), (2.05, 5.5)], .018, FLUE, 4)
    pipe([(16.62, 2.10), (16.62, 5.38), (16.75, 5.52), (25.6, 5.50), (25.6, 6.15)], .035, FLUE); pipe([(17.30, 5.44), (25.9, 5.40)], .022, BLACK, 4); pipe([(17.28, 5.40), (17.28, 3.22)], .035, OFFW); pipe([(17.28, 3.22), (17.28, .04)], .036, RUSTP)
    for u in (17.52, 17.76): pipe([(u, 3.10), (u, .04)], .022, RUSTP, 4)
    pipe([(9.90, 2.62), (9.90, .03)], .024, RUSTP); pipe([(16.58, 1.66), (16.58, .05)], .030, RUSTP); pipe([(25.6, 5.45), (25.6, .2)], .022, FLUE, 4)
    for u0, u1, v0, v1, e in ((16.40, 16.78, 1.66, 2.16, .17), (11.88, 12.26, 1.06, 1.70, .17), (25.70, 25.98, 1.50, 1.90, .14)): NO.b("METAL", *X(u0, u1), H(v0), H(v1), 0, e, RUSTP, bottom=True)
    for u, v in ((16.95, 1.90), (12.07, 1.60), (25.84, 1.72)): cyl("METAL", N_(u, v, 0 if u > 16.8 and u < 17 else .15), N_(u, v, .21), .085, .085, 10, FLUE, False); q = N_(u, v, .212); S("METERS", [comb(q, (i * .085, NO.u), (j * .085, UP)) for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))], sub=(.04, .52, .48, .96))
    for u0, u1 in ((11.56, 11.90), (12.27, 12.61), (15.60, 15.94)): NO.b("METAL", *X(u0, u1), H(.34), H(.64), 0, .012, srgb(70, 90, 84), bottom=True); S("VENT", NO.r(*X(u0 + .02, u1 - .02), H(.36), H(.62), .016))
    for u, v in ((9.98, 3.02), (25.34, 3.42)): pipe([(u, v - .5), (u, v), (u + .05, v + .08)], .014, FLUE, 4); q = N_(u - .12, v + .06, .22); tube("METAL", [N_(u, v + .06, .03), q], .016, 4, FLUE); cyl("METAL", add(q, (0, .07, 0)), add(q, (0, -.05, 0)), .04, .10, 8, FLUE, False); E("warm", [add(q, (.09 * math.cos(.7854 * k), -.045, .09 * math.sin(.7854 * k))) for k in range(8)], (0, -1, 0))
    # --- rear door and plain downspouts: not photographed, kept quiet
    a, b, c, d = 3.2, 4.25, H(.10), H(2.25); part("Doors"); reveal(EA, a, b, c, d, side=("COMMON", tint(WHITE, .8))); EA.q("PAINT", a, b, c, d, -.16, RUSTP); EA.b("METAL", a + .08, a + .12, c + .95, c + 1.15, -.16, -.09, CHROME, bottom=True); part("Fittings")
    for w, u in ((EA, .6), (EA, 7.4), (SO, 9.0), (SO, 20.0)): tube("METAL", [w.p(u, H(9.55), .06), w.p(u, dem(w.p(u, 0)[0], w.p(u, 0)[2]) + .05, .06)], .045, 6, srgb(120, 80, 66)); w.b("METAL", u - .12, u + .12, H(9.45), H(9.68), 0, .15, srgb(120, 80, 66), bottom=True)
    part("Planting"); g = random.Random(35)            # ivy over the west end of the south parapet, as the 2024 ortho has it
    for k in range(26):
        u, v, s = g.uniform(.3, 8.2), g.uniform(9.5, 10.3), g.uniform(.55, .95); S("LEAF", [comb(SO.p(u, H(v), .06 + .02 * (k % 4)), (i * s / 2, SO.u), (j * s / 2, UP), (.05 * (j > 0), SO.n)) for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))], tint(WHITE, g.uniform(.7, 1.05)))
        if k % 3 == 0: S("LEAF", [(SO.p(u, 0)[0] + i * s / 2, H(COPING + .10 + .01 * (k % 5)), SO.p(u, 0, -.15)[2] - j * s / 2) for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))], tint(WHITE, g.uniform(.8, 1.1)))


def roof():
    """Coated membrane, the plant of the 2024 ortho, and what is left of the fifty-foot hose tower."""
    part("Roof"); y = H(DECK); x0, x1, z0, z1 = NW_[0] + T_, NE_[0] - T_, NW_[1] + T_, SW_[1] - T_; flat("ROOF", x0, x1, z0, z1, y, srgb(226, 226, 224)); mark("FLOOR", ((x0 + x1) / 2, y - .125, (z0 + z1) / 2), AXES, (x1 - x0, .25, z1 - z0))
    A = lambda px, py: (-449.2 + (px - 563) / 30, -637.4 + (py - 590) / 19.6)                                                         # ortho pixels, with the lean of the roof taken out
    for px, py, sx, sz, h, kind in ((958, 625, 1.3, 1.1, .45, "hatch"), (947, 695, 2.5, 1.9, .30, "curb"), (963, 768, 1.6, 1.2, .30, "sky"), (1134, 756, 1.2, 2.6, .30, "sky")):
        x, z = A(px, py); box("METAL", (x, y + h / 2, z), (sx, h, sz), RUSTP if kind == "hatch" else OFFW, skip="b" if kind != "sky" else "bt")
        if kind == "sky": E("ice", [(x - sx / 2, y + h, z + sz / 2), (x + sx / 2, y + h, z + sz / 2), (x + sx * .4, y + h + .16, z), (x - sx * .4, y + h + .16, z)], UP); E("ice", [(x - sx / 2, y + h, z - sz / 2), (x + sx / 2, y + h, z - sz / 2), (x + sx * .4, y + h + .16, z), (x - sx * .4, y + h + .16, z)], UP); [E("ice", [(x + s * sx / 2, y + h, z + sz / 2), (x + s * sx / 2, y + h, z - sz / 2), (x + s * sx * .4, y + h + .16, z)], (s, .3, 0)) for s in (-1, 1)]
        box_mark((x, y + h / 2, z), (sx, h, sz))
    for px, py in ((1140, 652), (1172, 652), (1204, 652)): x, z = A(px, py); box("METAL", (x, y + .42, z), (.8, .6, .62), srgb(198, 194, 180)); S("FAN", [(x + i * .28, y + .725, z - j * .28) for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))]); [S("VENT", [(x - s * .36, y + .18, z + s * .315), (x + s * .36, y + .18, z + s * .315), (x + s * .36, y + .68, z + s * .315), (x - s * .36, y + .68, z + s * .315)]) for s in (-1, 1)]; [beam("METAL", (x + i * .3, y, z + .2), (x + i * .3, y + .14, z + .2), .06, .5, GALV) for i in (-1, 1)]
    for px, py, h in ((1095, 680, .45), (1095, 713, .45), (1160, 688, .55), (1227, 680, .4), (1227, 713, .45), (1352, 660, .5), (1352, 690, .4), (772, 688, .45), (745, 690, .7), (886, 700, .7), (1035, 695, .7)): x, z = A(px, py); tube("METAL", [(x, y - .02, z), (x, y + h, z), (x, y + h, z), (x, y + h + .12, z)], [.09, .09, .17, .04], 6, tint(RUSTP, 1.2) if h < .6 else GALV)
    x, z = A(963, 797); z = SW_[1] - .62; box("COMMON", (x, H(DECK + .75), z), (.75, 1.5, .58), WHITE); box("CONC", (x, H(DECK + 1.54), z), (.87, .10, .70), COPE, skip=""); [cyl("METAL", (x + s, H(DECK + 1.58), z), (x + s, H(DECK + 1.82), z), .10, .09, 7, RUSTP) for s in (-.17, .17)]
    for px, h in ((1258, 2.05), (1283, 2.35)):         # two steel flues beside the tower
        x, z = A(px, 618); r = .085 if h < 2.2 else .11; tube("METAL", [(x, y, z), (x, y + h, z), (x, y + h, z), (x, y + h + .05, z), (x, y + h + .05, z), (x, y + h + .16, z)], [r, r, r * 1.9, r * 1.9, r * 1.2, r * 1.5], 8, FLUE, True); tube("METAL", [(x, y + h * .6, z), (x, y + h * .6 + .05, z)], r * 1.35, 8, GALV); post_mark("POLE", x, y, z, .12, h)
    tube("METAL", [(*A(1240, 700)[:1], y + .08, A(0, 700)[1]), (A(1262, 640)[0], y + .08, A(0, 640)[1]), (A(1320, 640)[0], y + .08, A(0, 640)[1])], .03, 4, GALV)
    # --- hose tower: brick flush with both streets' walls, cut down to the parapet, with a glazed timber lantern and a hipped roof
    part("Tower"); tx0, tx1, tz0, tz1 = NE_[0] - (LN - TOWER), NE_[0], NE_[1], NE_[1] + 2.85; t0, t1 = H(COPING), H(10.36)
    for w in (Wall((tx0, tz1), (tx1, tz1)), Wall((tx0, tz0), (tx0, tz1))): w.q("COMMON", 0, w.L, y - .02, t1)
    for w in (Wall((tx1, tz1), (tx1, tz0)), Wall((tx1, tz0), (tx0, tz0))): w.q("CLINKER", 0, w.L, t0, t1)
    i = .20; flat("METAL", tx0 - .04, tx1 + .04, tz0 - .04, tz1 + .04, t1 + .06, CHAR); ring = ((tx0, tz1), (tx1, tz1), (tx1, tz0), (tx0, tz0)); [Wall(a, b).b("METAL", -.04, Wall(a, b).L + .04, t1, t1 + .06, 0, .04, CHAR, ends=False, bottom=True) for a, b in zip(ring, ring[1:] + ring[:1])]
    k0, k1 = t1 + .06, H(11.02); ring = ((tx0 + i, tz1 - i), (tx1 - i, tz1 - i), (tx1 - i, tz0 + i), (tx0 + i, tz0 + i)); BR = srgb(122, 80, 58)
    for a, b in zip(ring, ring[1:] + ring[:1]):
        w = Wall(a, b); S("LATTICE", w.r(.16, w.L - .16, k0 + .09, k1 - .09, -.03))
        for u0, u1, v0, v1 in ((0, .16, k0, k1), (w.L - .16, w.L, k0, k1), (.16, w.L - .16, k0, k0 + .09), (.16, w.L - .16, k1 - .09, k1)): w.b("WOOD", u0, u1, v0, v1, -.06, .02, BR)
        for u in (.16, w.L - .20): w.b("PAINT", u, u + .04, k0 + .09, k1 - .09, -.03, .0, TAN)
        for v in (k0 + .09, k1 - .13): w.b("PAINT", .20, w.L - .20, v, v + .04, -.03, .0, TAN, ends=False)
    e = .36; E4 = ((tx0 + i - e, tz1 - i + e), (tx1 - i + e, tz1 - i + e), (tx1 - i + e, tz0 + i - e), (tx0 + i - e, tz0 + i - e)); ap = ((tx0 + tx1) / 2, H(11.71), (tz0 + tz1) / 2); ev = k1 + .02
    flat("WOOD", E4[0][0], E4[1][0], E4[2][1], E4[0][1], ev, tint(BR, .7), up=False)
    for a, b in zip(E4, E4[1:] + E4[:1]): w = Wall(a, b); w.q("WOOD", 0, w.L, ev, ev + .15, 0, BR); w.b("METAL", -.02, w.L + .02, ev + .12, ev + .18, 0, .03, CHAR, bottom=True); T("ROOF", [(a[0], ev + .17, a[1]), (b[0], ev + .17, b[1]), ap], srgb(104, 86, 74), UP, w.u)
    for a in E4: beam("PAINT", (a[0], ev + .18, a[1]), (ap[0], ap[1] + .01, ap[2]), .11, .03, srgb(84, 70, 60))
    box_mark(((tx0 + tx1) / 2, H(10.4), (tz0 + tz1) / 2), (tx1 - tx0, 1.7, tz1 - tz0), kind="BOX")


# ------------------------------------------------------------------------------------------------ the museum behind the doors
def wheel(c, ax, r, region="WHEEL", col=APPAR, n=20, w=.05):
    """Spoked wheel: lettered-through spokes on two cards inside a real rim and hub. ax: axle direction."""
    ax = unit(ax); s = unit(cross(UP, ax)); t = cross(ax, s); P = lambda a, q, d: comb(c, (q * math.cos(a), s), (q * math.sin(a), t), (d, ax)); V_, F, uv = [], [], []
    for k in range(n):
        a = 2 * math.pi * k / n; V_ += [P(a, r - .05, w / 2), P(a, r, w / 2), P(a, r, -w / 2), P(a, r - .05, -w / 2)]; uv += [_uv_band("PAINT", k * .05, q) for q in (.2, .4, .6, .8)]
        for j in range(4): F.append((4 * k + j, 4 * ((k + 1) % n) + j, 4 * ((k + 1) % n) + (j + 1) % 4, 4 * k + (j + 1) % 4))
    emit("TrimInterior", V_, uv, col, F if dot(cross(sub(V_[F[0][1]], V_[F[0][0]]), sub(V_[F[0][3]], V_[F[0][0]])), ax) > 0 else [f[::-1] for f in F])
    for d in (1, -1): S(region, [comb(c, (i * d * r, s), (j * r, t), (.006 * d, ax)) for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))])
    cyl("PAINT", comb(c, (-.10, ax)), comb(c, (.10, ax)), .075, .075, 8, col); cyl("METAL", comb(c, (.10, ax)), comb(c, (.13, ax)), .04, .03, 6, BRASS); cyl("METAL", comb(c, (-.10, ax)), comb(c, (-.13, ax)), .04, .03, 6, BRASS)


def _uv_band(name, u, t): _, y0, y1, *_r_ = BAND[name]; return (u, 1 - (y0 + 2 + (y1 - y0 - 4) * t) / N)


def at(u, s, v=0.0):
    """Museum coordinates: metres behind the front, metres from the Belmont wall, metres above the floor."""
    return W.p(s, H(v), -u)


def hose_cart():
    """The 1860 Honeyman hose cart: two tall wheels, a reel of leather hose, a long tongue."""
    part("Museum"); c = at(3.6, 2.15, .78); x, z = (1.0, 0, 0), (0, 0, 1.0)
    for s in (-.62, .62): wheel(comb(c, (s, z)), z, .76)
    tube("METAL", [comb(c, (-.75, z)), comb(c, (.75, z))], .03, 6, BLACK); cyl("RUBBER", comb(c, (-.40, z)), comb(c, (.40, z)), .36, .36, 14, srgb(196, 184, 160)); [cyl("PAINT", comb(c, (s * .40, z)), comb(c, (s * .43, z)), .42, .42, 14, APPAR) for s in (-1, 1)]; cyl("PAINT", comb(c, (-.40, z)), comb(c, (-.43, z)), .42, .42, 14, APPAR)
    for k in range(5): tube("RUBBER", [comb(c, (-.32 + .16 * k + .02, z), (.375 * math.cos(a), x), (.375 * math.sin(a), UP)) for a in (.5236 * j for j in range(13))], .055, 4, srgb(206, 196, 172))
    for s in (-.45, .45): tube("WOOD", [comb(c, (s, z), (.5, x), (.30, UP)), comb(c, (s, z), (-.3, x), (.02, UP)), comb(c, (s * .25, z), (-1.9, x), (-.50, UP))], .03, 5, APPAR)
    tube("METAL", [comb(c, (-.35, z), (-1.9, x), (-.50, UP)), comb(c, (.35, z), (-1.9, x), (-.50, UP))], .022, 5, BRASS); box_mark((c[0] - .35, F0 + .75, c[2]), (2.6, 1.5, 1.5))


def steamer():
    """Amoskeag steam pumper: nickel boiler, air dome, pump, four red wheels."""
    part("Museum"); c = at(7.7, 2.35, 0); x, z = (1.0, 0, 0), (0, 0, 1.0); P = lambda a, h, b: comb(c, (a, x), (h, UP), (b, z))
    for a, r in ((-1.15, .55), (.95, .76)):
        for s in (-.72, .72): wheel(P(a, r, s), z, r)
        tube("METAL", [P(a, r, -.72), P(a, r, .72)], .035, 6, BLACK)
    for s in (-.42, .42): beam("PAINT", P(-1.6, .82, s), P(1.5, .82, s), .07, .11, APPAR, True); tube("RUBBER", [P(-1.5, 1.34, s * 1.5), P(1.35, 1.44, s * 1.5)], .075, 7, BLACK, True); [tube("STEEL", [P(a, .86, s), P(a, 1.30, s * 1.5)], .02, 4, BRASS) for a in (-1.0, .9)]
    tube("STEEL", [P(.75, .45, 0), P(.75, .5, 0), P(.75, 1.50, 0), P(.75, 1.56, 0), P(.75, 1.62, 0), P(.75, 1.74, 0), P(.75, 1.80, 0), P(.75, 2.22, 0), P(.75, 2.26, 0), P(.75, 2.36, 0)], [.40, .44, .44, .48, .48, .30, .23, .23, .31, .29], 16, NICK, True)
    for v in (.74, 1.10, 1.46): tube("STEEL", [P(.75, v, 0), P(.75, v + .05, 0)], .455, 16, BRASS)
    tube("STEEL", [P(-.35, .88, 0), P(-.35, 1.18, 0), P(-.35, 1.34, 0), P(-.35, 1.62, 0), P(-.35, 1.78, 0), P(-.35, 1.84, 0)], [.10, .12, .24, .27, .15, .03], 12, BRASS); cyl("STEEL", P(-.05, 1.02, -.18), P(.35, 1.02, -.18), .15, .15, 10, NICK); cyl("STEEL", P(-.05, 1.02, .18), P(.35, 1.02, .18), .15, .15, 10, NICK); box("PAINT", P(-.95, 1.02, 0), (.55, .30, .80), APPAR)
    box("WOOD", P(-1.25, 1.34, 0), (.34, .08, .84), OAKC, skip=""); tube("METAL", [P(-1.46, 1.02, -.3), P(-1.55, 1.52, -.3), P(-1.55, 1.52, .3), P(-1.46, 1.02, .3)], .016, 4, BRASS); cyl("STEEL", P(-1.05, 1.62, .44), P(-1.05, 1.90, .44), .07, .09, 7, BRASS); E("amber", [P(-1.05 + .05 * math.cos(1.2566 * k), 1.905, .44 + .05 * math.sin(1.2566 * k)) for k in range(5)], UP)
    tube("WOOD", [P(-1.5, .62, 0), P(-2.7, .40, 0)], .035, 5, APPAR); box_mark(P(0, 1.1, 0), (3.4, 2.2, 1.7))


def engine_cab():
    """Front end of the 2004 American LaFrance that is now the driving simulator."""
    part("Museum"); c = at(8.3, 8.35, 0); P = lambda a, h, b: comb(c, (a, (-1.0, 0, 0)), (h, UP), (b, (0, 0, 1.0))); hw = 1.22      # a: towards the street
    prof = [(1.62, .42), (1.70, 1.28), (1.42, 2.62), (1.20, 2.86), (-1.7, 2.90), (-1.7, .42)]
    fr = lambda a0, h0, a1, h1, v0, v1: S("CABF", [P(a0, h0, -hw), P(a0, h0, hw), P(a1, h1, hw), P(a1, h1, -hw)], sub=(0, v0, 1, v1)); fr(1.62, .42, 1.70, 1.28, 0, .36); fr(1.70, 1.28, 1.42, 2.62, .36, .93); fr(1.42, 2.62, 1.20, 2.86, .93, 1)
    skin("PAINT", [P(1.20, 2.86, -hw), P(1.20, 2.86, hw), P(-1.7, 2.90, hw), P(-1.7, 2.90, -hw)], APPAR, UP)
    for s in (-1, 1):
        pts = [P(a, h, s * hw) for a, h in prof]; uv = [_uv("CABS", 1 - (a + 1.7) / 3.4, (h - .42) / 2.48) for a, h in prof]; o = dot(normal(pts), (0, 0, s)); emit("Signage", pts if o > 0 else pts[::-1], uv if o > 0 else uv[::-1], WHITE)
        box("PAINT", P(1.50, 1.85, s * (hw + .20)), (.10, .46, .22), BLACK, skip=""); tube("METAL", [P(1.50, 2.1, s * hw), P(1.50, 2.12, s * (hw + .2))], .018, 4, CHROME)
        tube("RUBBER", [P(.25, .42, s * (hw - .30)), P(.25, .42, s * (hw + .01))], .42, 14, BLACK, True); cyl("STEEL", P(.25, .42, s * (hw + .01)), P(.25, .42, s * (hw + .05)), .22, .12, 10, CHROME)
    skin("PAINT", [P(-1.7, .42, -hw), P(-1.7, .42, hw), P(-1.7, 2.9, hw), P(-1.7, 2.9, -hw)], DARK, (1, 0, 0)); box("STEEL", P(1.86, .58, 0), (.34, .30, 2.5), CHROME, skip=""); box("STEEL", P(.95, 2.97, 0), (.34, .12, 1.9), CHROME)
    for k in range(6): box("*red" if k not in (2, 3) else "*white", P(.95, 3.07, -.78 + .312 * k), (.30, .14, .28), WHITE)
    mark("PROP", P(0, 1.55, 0), AXES, (3.7, 3.1, 2.6))


def figure_(c, h, col, lean=0.0):
    """Turnout coat and helmet on a stand."""
    tube("PAINT", [add(c, (0, .02, 0)), add(c, (0, .5 * h, 0)), add(c, (lean, .56 * h, 0)), add(c, (lean, .80 * h, 0)), add(c, (lean, .86 * h, 0)), add(c, (lean, .90 * h, 0))], [.17, .15, .24, .22, .08, .07], 8, col); tube("PAINT", [add(c, (lean, .90 * h, 0)), add(c, (lean, .96 * h, 0)), add(c, (lean, h, 0))], [.17, .12, .03], 8, BLACK); E("lime", [add(c, (lean - .226, .66 * h, -.06)), add(c, (lean - .226, .66 * h, .06)), add(c, (lean - .226, .70 * h, .06)), add(c, (lean - .226, .70 * h, -.06))], (-1, 0, 0))


def museum():
    """Apparatus hall as photographed in 2008 and 2025: red wainscot, green beams on red brackets, brass pole, steamer, hose cart, simulator cab, stair."""
    part("Hall"); s0, s1 = T_, W.L - T_; F, C = H(0), H(CEIL1); T("FLOOR", [at(T_, s1), at(T_, s0), at(HALL, s0), at(HALL, s1)], WHITE, UP); T("CEIL", [at(T_, s0, CEIL1), at(T_, s1, CEIL1), at(HALL, s1, CEIL1), at(HALL, s0, CEIL1)], tint(OFFW, .9), (0, -1, 0))
    north = [X(a, b) + (H(c), H(d)) for a, b, c, d in (*ARCH_W[:3], DOORS_N[0])]; back = Wall(at(HALL, s0)[::2], at(HALL, s1)[::2])
    clip = lambda ops, lo, hi: [(a, b, max(c, lo), min(d, hi)) for a, b, c, d in ops if min(d, hi) > max(c, lo)]
    lining = lambda w, ops, a, b, d, o: [panels(w, a, b, H(v0), H(v1), clip(ops, H(v0), H(v1)), lambda p, q, c, e, n=n: (T(n, w.r(p, q, c, e, d), WHITE, o, None, ((c - F) / 1.35, (e - F) / 1.35)) if n == "REDBRK" else T(n, w.r(p, q, c, e, d), WHITE, o))) for n, v0, v1 in (("REDBRK", 0, 1.35), ("INWALL", 1.35, CEIL1))]
    lining(NO, north, LN - HALL, LN - T_, -T_, sc(NO.n, -1)); lining(SO, [], T_, HALL, -T_, sc(SO.n, -1)); lining(back, [], 0, back.L, 0, back.n)
    jamb = [(0, BAY[0], F, C), (BAY[1], W.L, F, C), (BAY[0], BAY[1], H(BAY[3]), C)]
    for a, b, c, d in jamb: skin("INWALL", W.r(max(a, T_), min(b, s1), c, d, -T_), WHITE, sc(W.n, -1))
    for w, a, b, d in ((NO, LN - HALL, LN - T_, -T_), (SO, T_, HALL, -T_)):
        for p, q in (((a, LN - 11.28), (LN - 10.32, b)) if w is NO else ((a, b),)): w.b("WOOD", p, q, H(1.35), H(1.42), d - .05, d, CREAM, bottom=True, back=True)
        w.b("PAINT", a, b, C - .16, C, d - .10, d, CREAM, bottom=True, back=True)
    for u in (5.2, 10.4, 15.4):                        # steel beams cased in dark green on red timber brackets
        beam("PAINT", at(u, s0, CEIL1 - .17), at(u, s1, CEIL1 - .17), .26, .34, BEAMC)
        for s, k in ((s0, 1), (s1, -1)): [box("WOOD", at(u, s + k * d / 2, v), (.24, .14, d), APPAR, skip="") for v, d in ((CEIL1 - .42, .42), (CEIL1 - .56, .28), (CEIL1 - .70, .15))]
    for u in (2.6, 7.6, 12.8):                         # track lights
        for s in (3.0, 7.6): beam("METAL", at(u, s - 1.3, CEIL1 - .28), at(u, s + 1.3, CEIL1 - .28), .035, .03, OFFW); [(cyl("METAL", at(u, s + d, CEIL1 - .30), at(u - .10, s + d, CEIL1 - .50), .045, .065, 6, OFFW, False), E("led", [add(at(u - .10, s + d, CEIL1 - .495), (.06 * math.cos(1.0472 * k), 0, .06 * math.sin(1.0472 * k))) for k in range(6)], (0, -1, 0))) for d in (-1.0, -.33, .33, 1.0)]
    # --- the brass pole in the middle of the floor, its hole, the pole by the side door
    part("Museum"); p = at(6.3, 5.15); tube("STEEL", [p, at(6.3, 5.15, CEIL1)], .038, 10, BRASS); ring = [add(at(6.3, 5.15, CEIL1 - .005), (.48 * math.cos(.5236 * k), 0, .48 * math.sin(.5236 * k))) for k in range(12)]; E("black", ring, (0, -1, 0)); tube("PAINT", ring + ring[:1], .03, 4, BLACK); post_mark("POLE", *p, .10, 4.5)
    for k in range(4): a = .7854 + 1.5708 * k; b = a + 1.5708; q, r = (add(p, (.55 * math.cos(t), 0, .55 * math.sin(t))) for t in (a, b)); tube("STEEL", [q, add(q, (0, .95, 0))], .024, 6, BRASS); [tube("STEEL", [add(q, (0, v, 0)), add(r, (0, v, 0))], .018, 5, BRASS) for v in (.5, .92) if k < 3]
    p = at(12.2, .75); tube("STEEL", [p, at(12.2, .75, CEIL1)], .035, 8, BRASS); cyl("PAINT", p, add(p, (0, .16, 0)), .55, .55, 14, APPAR); post_mark("POLE", *p, .12, 4.5)
    hose_cart(); steamer(); engine_cab()
    # --- welcome kiosk, chief's desk and lamp inside the street doors, displays on the walls
    part("Museum"); k = at(2.5, 7.9, 0); box("WOOD", add(k, (0, .52, 0)), (.95, 1.04, 1.5), srgb(104, 86, 72)); box("PAINT", add(k, (.18, 1.82, 0)), (.42, 1.55, 1.3), OFFW); box("WOOD", add(k, (.18, 2.66, 0)), (.58, .16, 1.5), srgb(72, 56, 46), skip=""); S("WELCOME", [add(k, (-.035, 1.08, -.64)), add(k, (-.035, 1.08, .64)), add(k, (-.035, 2.56, .64)), add(k, (-.035, 2.56, -.64))]); S("MAPBOARD", [add(k, (-.48, .10, -.68)), add(k, (-.48, .10, .68)), add(k, (-.48, .96, .68)), add(k, (-.48, .96, -.68))]); box_mark(add(k, (.05, 1.35, 0)), (1.05, 2.7, 1.5))
    k = at(1.75, 2.9, 0); box("WOOD", add(k, (0, .74, 0)), (.6, .05, .85), OAKC, skip=""); tube("WOOD", [k, add(k, (0, .05, 0)), add(k, (0, .1, 0)), add(k, (0, .72, 0))], [.26, .22, .06, .08], 8, OAKC); tube("METAL", [add(k, (0, .76, 0)), add(k, (0, 1.20, 0))], [.07, .018], 7, BRASS); cyl("*warm", add(k, (0, 1.16, 0)), add(k, (0, 1.46, 0)), .24, .16, 10, WHITE, False); box_mark(add(k, (0, .7, 0)), (.65, 1.4, .9))
    N2 = lambda u: LN - u
    S("HORSE", [NO.p(N2(5.0), H(1.55), -T_ - .03), NO.p(N2(6.75), H(1.55), -T_ - .03), NO.p(N2(6.75), H(2.45), -T_ - .03), NO.p(N2(5.0), H(2.45), -T_ - .03)]); S("ALARMARC", [NO.p(N2(8.9), H(1.45), -T_ - .02), NO.p(N2(10.1), H(1.45), -T_ - .02), NO.p(N2(10.1), H(2.75), -T_ - .02), NO.p(N2(8.9), H(2.75), -T_ - .02)])
    for reg, a, b, v0, v1 in (("EXHIBIT", 3.2, 5.9, 1.55, 3.1), ("CHIEF", 2.1, 3.0, .35, 1.75), ("POWER", 10.2, 10.9, .5, 1.3)): S(reg, [SO.p(b, H(v0), -T_ - .03), SO.p(a, H(v0), -T_ - .03), SO.p(a, H(v1), -T_ - .03), SO.p(b, H(v1), -T_ - .03)])
    for j in range(3): q = at(4.9 + .02 * j, 3.55 + 1.05 * j, 0); [S("NEWS", [add(q, (.01 * d, 3.05, d * .46)), add(q, (.01 * d, 3.05, -d * .46)), add(q, (.01 * d, 4.0, -d * .46)), add(q, (.01 * d, 4.0, d * .46))]) for d in (-1, 1)]
    for u, s, h in ((4.5, 7.7, 1.80), (4.8, 8.45, 1.50)): figure_(at(u, s), h, srgb(196, 180, 160)); box_mark(at(u, s, h / 2), (.5, h, .5))
    k = at(14.9, 2.2, 0); box("WOOD", add(k, (0, 1.0, 0)), (1.3, 2.0, .10), srgb(96, 76, 62), skip=""); S("HORSE", [add(k, (-.62, .35, .056)), add(k, (.62, .35, .056)), add(k, (.62, 1.9, .056)), add(k, (-.62, 1.9, .056))], sub=(0, 0, .5, 1)); box_mark(add(k, (0, 1, 0)), (1.3, 2.0, .2))
    for a in (-.2, .2): beam("WOOD", at(12.9, 1.5 + a, .9), at(16.3, 1.3 + a, 3.1), .05, .08, srgb(206, 146, 84))
    for j in range(9): beam("WOOD", at(13.1 + .36 * j, 1.28, 1.05 + .235 * j), at(13.1 + .36 * j, 1.72, 1.05 + .235 * j), .035, .035, srgb(206, 146, 84))
    # --- the stair up the south wall
    part("Stair"); n, a0, run = 24, 16.6, .25; rise = CEIL1 / n; z0, z1 = s1 - 1.15, s1 - .02
    for j in range(n): u = a0 - run * j; v = rise * (j + 1); skin("PAINT", [at(u, z0, v), at(u, z1, v), at(u - run, z1, v), at(u - run, z0, v)], srgb(150, 24, 26), UP); skin("PAINT", [at(u, z0, v - rise), at(u, z1, v - rise), at(u, z1, v), at(u, z0, v)], srgb(70, 20, 20), (1, 0, 0))
    q = [at(a0, z0, 0), at(a0 - run * n, z0, CEIL1), at(a0 - run * n, z0, CEIL1 - .35), at(a0 - .45, z0, 0)]; skin("PAINT", q, BLACK, (0, 0, -1)); skin("PAINT", [q[0], q[3], q[2], at(a0 - run * n, z1, CEIL1 - .35), at(a0 - .45, z1, 0)][1:], DARK, (0, -1, 0)); tube("WOOD", [at(a0 + .1, z0 + .05, .95), at(a0 - run * n * .82, z0 + .05, .92 + CEIL1 * .80)], .035, 6, OAKC)
    for j in range(0, 19): u = a0 - run * (j + .5); beam("PAINT", at(u, z0 + .05, rise * (j + 1)), at(u, z0 + .05, rise * (j + 1) + .84), .022, .022, BLACK)
    k = at(a0 + .1, z0 + .05); box("WOOD", add(k, (0, .55, 0)), (.16, 1.1, .16), srgb(40, 34, 32)); box_mark(add(at(a0 - 2.6, (z0 + z1) / 2), (0, 1.25, 0)), (5.4, 2.5, 1.13))
    for j, v in ((0, 1.35), (1, 1.05)): gamewell_head(at(a0 - 2.1 - .55 * j, z0 - .10, v), (0, 0, -1.0), .8)
    mark("FLOOR", (at(HALL / 2, W.L / 2)[0], F0 - .15, at(0, W.L / 2)[2]), AXES, (HALL, .30, W.L - .5)); solid(SO, HALL, HALL + .15, F, C, -W.L + T_, -T_)


def rooms():
    """What is seen through the other windows: the kitchen behind the hall, and the dormitory floor."""
    part("Upstairs"); s0, s1, e = T_, W.L - T_, LN - T_; lo, hi = STORY2, 9.35
    for a, b, c, d, v0, v1 in ((HALL + .02, e, s0, 3.4, .10, 4.95), (T_, e, s0, s1, lo, hi)):
        T("FLOOR", [at(a, d, v0), at(a, c, v0), at(b, c, v0), at(b, d, v0)], srgb(206, 150, 104) if v0 > 1 else WHITE, UP); T("CEIL", [at(a, c, v1), at(a, d, v1), at(b, d, v1), at(b, c, v1)], OFFW, (0, -1, 0))
    def picture(name, p, q, v0, v1, s): S(name, [(p[0], H(v0), p[2]), (q[0], H(v0), q[2]), (q[0], H(v1), q[2]), (p[0], H(v1), p[2])], sub=s)
    picture("DORM", at(5.4, s0), at(5.4, s1), lo, hi, (0, 0, .95, 1)); u = 5.4                                                         # partitions stand between windows, never across one
    for k, (b, sb) in enumerate(((12.87, (0, 0, .9, 1)), (20.0, (.3, 0, .94, 1)), (e, (0, 0, .7, 1)))): picture("DORM" if k != 1 else "CLASS", at(b, 3.9), at(u, 3.9), lo, hi, sb); [T("INWALL", [at(q, c, v) for c, v in ((s0, lo), (3.9, lo), (3.9, hi), (s0, hi))], WHITE, (n, 0, 0)) for q, n in ((u + .03, 1), (b - .03, -1))]; u = b
    for q, n in ((HALL + .05, 1), (e - .03, -1)): T("INWALL", [at(q, c, v) for c, v in ((s0, .10), (3.3, .10), (3.3, 4.95), (s0, 4.95))], WHITE, (n, 0, 0))
    T("INWALL", [at(T_, s1, lo), at(5.4, s1, lo), at(5.4, s1, hi), at(T_, s1, hi)], WHITE, (0, 0, -1))
    picture("KITCHEN", at(e, 3.3), at(HALL + .02, 3.3), .10, 4.95, (0, 0, 1, 1))
    for w, a, b, v0, v1 in ((NO, T_, LN - HALL, .10, 4.95), (NO, T_, e, lo, hi), (W, s0, s1, lo, hi)):                                # plaster round the windows, from inside
        ops = [X(a_, b_) + (H(c), H(d)) for a_, b_, c, d in (*TRIPLES_N, *SINGLES_N, *TINY_N, ARCH_W[3], *SMALL_N, *DOORS_N[1:])] if w is NO else [(a_, b_, H(c), H(d)) for a_, b_, c, d in FRONT]; ops = [(p, q, max(c, H(v0)), min(d, H(v1))) for p, q, c, d in ops if min(d, H(v1)) > max(c, H(v0))]
        panels(w, a, b, H(v0), H(v1), ops, lambda p, q, c, d, w=w: T("INWALL", w.r(p, q, c, d, -T_), WHITE, sc(w.n, -1)))


def gamewell_head(c, n, k=1.0):
    """Gamewell fire-alarm box: red cast housing with a gabled top, white door, pull handle."""
    s = unit(cross(UP, n)); R = (s, UP, n); P = lambda a, h, d: comb(c, (a * k, s), (h * k, UP), (d * k, n)); box("PAINT", c, (.30 * k, .42 * k, .17 * k), APPAR, R, ""); f = [P(-.18, .21, .10), P(.18, .21, .10), P(0, .33, .10)]; b = [P(-.18, .21, -.10), P(.18, .21, -.10), P(0, .33, -.10)]
    skin("PAINT", f, APPAR, n); skin("PAINT", b, APPAR, sc(n, -1)); [skin("PAINT", [f[i], f[j], b[j], b[i]], APPAR, o) for i, j, o in ((0, 2, comb(UP, (-1, s))), (1, 2, comb(UP, (1, s))), (0, 1, (0, -1, 0)))]; S("FIREBOX", [P(-.135, -.195, .088), P(.135, -.195, .088), P(.135, .20, .088), P(-.135, .20, .088)]); tube("STEEL", [P(-.05, -.03, .088), P(-.05, -.03, .115), P(.05, -.03, .115), P(.05, -.03, .088)], .009 * k, 4, CHROME)


# ------------------------------------------------------------------------------------------------ the corner
def walk_w(x, z):
    """Height of the SE 35th forecourt: the rendered walk beyond WALK, easing up to the threshold at the building."""
    xi, a, b = WALK[0]; f = (z - NW_[1]) / (SW_[1] - NW_[1]); pub = a + (b - a) * f + .010; t = max(0, min(1, (x - xi) / (NW_[0] - xi))); return pub + (max(pub, F0 - .012) - pub) * t


def strength_of_america():
    """Bronze memorial, after the photographs: a bareheaded, bare-chested firefighter on a rock, facing up towards Belmont, eagle and
    lantern on the raised left arm, cape blown back, rope and a steel girder; three granite tablets on a black drum; red granite slab beside it."""
    part("Memorial"); x, z = -451.20, -635.35; y = walk_w(x, z); c = (x, y, z); cyl("PAINT", add(c, (0, -.05, 0)), add(c, (0, .07, 0)), .58, .58, 20, srgb(18, 18, 20), False); tube("PAINT", [add(c, (0, .06, 0)), add(c, (0, .54, 0)), add(c, (0, .56, 0))], [.66, .66, .645], 24, srgb(26, 26, 30)); T("PAINT", [add(c, (.645 * math.cos(.2618 * k), .56, .645 * math.sin(.2618 * k))) for k in range(24)], srgb(34, 34, 40), UP); T("PAINT", [add(c, (.66 * math.cos(.2618 * k), .06, .66 * math.sin(.2618 * k))) for k in range(24)], srgb(14, 14, 16), (0, -1, 0))
    for a, h in ((3.22, .66), (3.96, .62), (4.72, .68)):                                                                              # tablets with the names, tops broken like a skyline
        n = (math.cos(a), 0, math.sin(a)); s = unit(cross(UP, n)); q = comb(c, (.47, n), (.56, UP)); P = lambda u, v, d: comb(q, (u, s), (v, UP), (d - .10 * v, n)); top = [(-.17, h * .93), (-.11, h * .99), (-.06, h * .94), (.02, h), (.08, h * .95), (.13, h * .98), (.17, h * .92)]; out = [(-.17, 0), (.17, 0)] + top[::-1]
        emit("Signage", [P(u, v, .03) for u, v in out], [_uv("NAMES", (u + .17) / .34, v / h) for u, v in out], WHITE); skin("CONC", [P(u, v, -.03) for u, v in out], STEELG, sc(n, -1)); [skin("CONC", [P(*p, .03), P(*q_, .03), P(*q_, -.03), P(*p, -.03)], STEELG, comb((0, 0, 0), (q_[1] - p[1], s), (p[0] - q_[0], UP))) for p, q_ in zip(out[1:], out[2:] + out[:1])]
    B = tint(BRONZE, .72); f_ = (-.50, 0, -.866); l_ = (-.866, 0, .50); P = lambda a, h, b: comb(c, (a, f_), (h, UP), (b, l_))                 # a: the way the figure faces, b: to its left
    box("PAINT", P(0, .80, 0), (.50, .50, .50), srgb(30, 30, 34), (l_, UP, sc(f_, -1)))
    R_ = [[P(r * k * math.cos(.7854 * i + .2), h + .03 * math.sin(i * 2.3), r * k * math.sin(.7854 * i + .2)) for i in range(8) for k in (1 + .16 * math.sin(i * 1.9 + h),)] for h, r in ((1.05, .22), (1.22, .37), (1.36, .33), (1.42, .24))]
    for lo, hi in zip(R_, R_[1:]): [skin("METAL", [lo[i], lo[(i + 1) % 8], hi[(i + 1) % 8], hi[i]], tint(B, .70), comb(lo[i], (-1, c), (-1.2, UP))) for i in range(8)]
    skin("METAL", R_[-1], tint(B, .8), UP)
    for s, k in ((1, .09), (-1, -.03)): tube("METAL", [P(k + .14, 1.44, s * .11), P(k + .04, 1.47, s * .10), P(k, 1.52, s * .10), P(k + .06, 1.73, s * .11), P(k * .4, 1.90, s * .08), P(0, 2.00, s * .06)], [.03, .045, .048, .066, .084, .07], 7, B, True)
    tube("METAL", [P(0, 1.90, 0), P(0, 1.98, 0), P(.02, 2.09, 0), P(.03, 2.22, 0), P(.02, 2.31, 0), P(.02, 2.36, 0)], [.10, .118, .112, .150, .145, .055], 10, B); tube("METAL", [P(.02, 2.33, 0), P(.03, 2.39, 0), P(.05, 2.43, 0), P(.05, 2.50, 0), P(.03, 2.56, 0), P(.02, 2.585, 0)], [.05, .05, .064, .072, .055, .01], 8, B); beam("METAL", P(.11, 2.455, 0), P(.12, 2.49, 0), .018, .02, B)
    tube("METAL", [P(.02, 2.29, -.13), P(.01, 2.25, -.18), P(.0, 2.12, -.235), P(.09, 1.99, -.27), P(.13, 1.95, -.27)], [.05, .058, .045, .036, .03], 7, B, True); tube("METAL", [P(.02, 2.28, .12), P(.03, 2.32, .17), P(.09, 2.54, .19), P(.09, 2.78, .17), P(.09, 2.84, .17)], [.05, .060, .046, .036, .034], 7, B, True)
    n = 8; cape = [[P(-.05 - .36 * math.sin(1.35 * t) * (.75 + .25 * math.sin(k * .9)), 2.33 + .33 * (k / (n - 1)) ** 1.5 - (.50 + .12 * math.sin(k * 1.7)) * t ** 1.5 + .05 * math.sin(3.1 * t), -.15 + .36 * k / (n - 1) + .05 * math.sin(k * 2.1) * t + .05 * t) for k in range(n)] for t in (0, .25, .5, .75, 1.0)]; V_ = [p for r in cape for p in r]; F = [(i * n + k, i * n + k + 1, (i + 1) * n + k + 1, (i + 1) * n + k) for i in range(4) for k in range(n - 1)]; uv = [_uv_band("METAL", .03 * (i % n), .2 + .15 * (i // n)) for i in range(len(V_))]
    emit("TrimInterior", V_, uv, tint(B, .9), F, True); emit("TrimInterior", V_, uv, tint(B, .6), [f[::-1] for f in F], True)
    g0, g1 = P(-.16, 1.38, .16), P(-.27, 2.10, .27); beam("METAL", g0, g1, .14, .03, tint(B, .75), True); [beam("METAL", comb(g0, (o, unit(cross(unit(sub(g1, g0)), UP)))), comb(g1, (o, unit(cross(unit(sub(g1, g0)), UP))), (e_, UP)), .03, .12, tint(B, .75), True) for o, e_ in ((-.07, .05), (.07, -.04))]
    coil = lambda o, r, t0, m: [comb(o, (r * math.cos(t0 + .9 * i), f_), (r * .9 * math.sin(t0 + .9 * i), UP), (.012 * i, l_)) for i in range(m)]; gold = srgb(150, 124, 70)
    tube("METAL", coil(P(-.25, 2.10, .29), .075, .4, 9), .014, 4, gold); tube("METAL", coil(P(.15, 1.93, -.30), .07, 2.0, 9), .014, 4, gold); tube("METAL", [P(.06, 2.52, .24), P(-.02, 2.34, .25), P(-.12, 2.18, .28), P(-.20, 2.12, .31)], .010, 4, gold)
    l = P(.19, 2.46, .13); tube("METAL", [add(l, (0, h, 0)) for h in (-.095, -.07, -.055, .035, .05, .075, .105)], [.042, .050, .034, .034, .048, .04, .012], 8, B, True); tube("METAL", [add(l, (0, .10, 0)), add(l, (.01, .15, .01)), P(.11, 2.66, .17)], .007, 3, B)
    h_ = (-.866, 0, -.50); o_ = (-.50, 0, .866); e = P(.09, 2.93, .17); Q = lambda k, o, u: comb(e, (-k, h_), (o, o_), (u, UP)); tube("METAL", [Q(-.255, 0, .150), Q(-.215, 0, .180), Q(-.17, 0, .165), Q(-.11, 0, .10), Q(-.01, 0, .01), Q(.10, 0, -.07), Q(.17, 0, -.09)], [.004, .022, .040, .055, .082, .058, .03], 8, B)
    for q in ([Q(.10, -.03, -.075), Q(.10, .03, -.075), Q(.25, .075, -.10), Q(.27, 0, -.105), Q(.25, -.075, -.10)],): skin("METAL", q, B, UP); skin("METAL", q, tint(B, .7), (0, -1, 0))
    for s in (-1, 1):                                  # wings thrown up and back, each feather cut separately, seen from both faces
        L_ = [(-.06, .05, .05), (-.05, .11, .17), (.00, .15, .27), (.08, .19, .35), (.17, .215, .41), (.25, .225, .45), (.30, .23, .47)]; T_f = [(.19, .07, -.03), (.25, .11, .05), (.31, .15, .13), (.36, .18, .21), (.39, .205, .29), (.40, .22, .37), (.37, .235, .45)]
        for i in range(6):
            a, b_, d, t = L_[i], L_[i + 1], T_f[i + 1], T_f[i]; nk = lambda p, r, w: tuple(p[m] + (r[m] - p[m]) * w for m in range(3)); q = [a, b_, nk(b_, d, .80), nk(nk(a, t, 1.06), nk(b_, d, 1.06), .55), nk(a, t, .84)]; W_ = [Q(k, s * o, u) for k, o, u in q]; skin("METAL", W_, tint(B, 1 - .05 * (i % 2)), sc(o_, s)); skin("METAL", W_, tint(B, .8 - .05 * (i % 2)), sc(o_, -s))
    post_mark("POLE", x, y, z, .66, 2.9)
    x, z = -450.95, -634.25; y = walk_w(x, z); o = [(-.36, 0), (.38, 0), (.37, .55), (.30, .82), (.27, 1.18), (.16, 1.40), (-.10, 1.58), (-.34, 1.50), (-.36, .9)]; q = (x, y - .03, z); P = lambda u, v, d: (q[0] - d, q[1] + v, q[2] + u); f = [P(u, v, .08) for u, v in o]      # red granite slab, lettered towards SE 35th
    emit("Signage", f, [_uv("SLAB", (u + .36) / .74, v / 1.58) for u, v in o], WHITE); skin("CONC", [P(u, v, -.08) for u, v in o], srgb(140, 84, 80), (1, 0, 0)); [skin("CONC", [P(*a, .08), P(*b, .08), P(*b, -.08), P(*a, -.08)], srgb(150, 92, 88), (0, a[0] - b[0], b[1] - a[1])) for a, b in zip(o[1:], o[2:] + o[:1])]; box_mark((x, y + .78, z), (.20, 1.58, .78))


def forecourt():
    """Paving up to the doors, fluted bollards and chain on the kerb, pots, hydrant, and the alarm box and plaque that were asked for."""
    part("Pavement"); xi = WALK[0][0] - .10; z0, z1 = NW_[1], SW_[1]; n = 5
    for k in range(n): a, b = z0 + (z1 - z0) * k / n, z0 + (z1 - z0) * (k + 1) / n; T("PAVE", [(xi, walk_w(xi, b), b), (NW_[0], walk_w(NW_[0], b), b), (NW_[0], walk_w(NW_[0], a), a), (xi, walk_w(xi, a), a)], OFFW, UP)
    slab_marker((xi, walk_w(xi, z1), z1), (NW_[0] + .1, walk_w(NW_[0], z1), z1), (NW_[0] + .1, walk_w(NW_[0], z0), z0), (xi, walk_w(xi, z0), z0))
    part("Bollards"); P = []
    for k in range(5):                                 # 1.9 m apart, from the 2024 ortho
        x, z = -453.02, -635.30 + 1.90 * k; y = walk_w(x, z); t = [(0, .13), (.05, .13), (.09, .085), (.86, .072), (.90, .095), (.94, .095), (.97, .05), (1.00, .06), (1.05, .092), (1.11, .088), (1.16, .03)]; tube("METAL", [(x, y + h, z) for h, _ in t], [r for _, r in t], 10, BOLL); P.append((x, y + .88, z)); post_mark("BOLLARD", x, y, z, .11, 1.15)
        for j in range(5): a = 1.2566 * j + .3; beam("METAL", (x + .083 * math.cos(a), y + .10, z + .083 * math.sin(a)), (x + .073 * math.cos(a), y + .85, z + .073 * math.sin(a)), .016, .016, tint(BOLL, .6))
    for a, b in zip(P, P[1:]):
        m = 8; Q = [(a[0] + (b[0] - a[0]) * i / m, a[1] + (b[1] - a[1]) * i / m - .24 * (1 - (2 * i / m - 1) ** 2), a[2] + (b[2] - a[2]) * i / m) for i in range(m + 1)]
        for i in range(m):
            for d in ((0, .02, 0), (.02, 0, 0)): q = [sub(Q[i], d), sub(Q[i + 1], d), add(Q[i + 1], d), add(Q[i], d)]; S("CHAIN", q, sub=(i / m, 0, (i + 1) / m, 1)); S("CHAIN", [q[1], q[0], q[3], q[2]], sub=(i / m, 0, (i + 1) / m, 1))
        box_mark((a[0], a[1] - .15, (a[2] + b[2]) / 2), (.05, .40, 1.66))
    part("Planting")
    for x, z, h, r in ((-449.95, -627.15, .42, .27), (-449.90, -626.62, .36, .22)):
        y = walk_w(x, z); cyl("PAINT", (x, y - .03, z), (x, y + h, z), r * .7, r, 10, POT, False); skin("RUBBER", [(x + r * .95 * math.cos(.6283 * k), y + h - .03, z + r * .95 * math.sin(.6283 * k)) for k in range(10)], srgb(70, 54, 42), UP); post_mark("BOLLARD", x, y, z, r, 1.0)
        for k in range(7): a = .8976 * k; s = r * 1.9; n = (math.cos(a), 0, math.sin(a)); q = unit(cross(UP, n)); o = (x + n[0] * .06, y + h - .06, z + n[2] * .06); c4 = [comb(o, (-s / 2, q)), comb(o, (s / 2, q)), comb(o, (s / 2, q), (s * .95, UP), (s * .42, n)), comb(o, (-s / 2, q), (s * .95, UP), (s * .42, n))]; S("LEAF", c4); S("LEAF", [c4[1], c4[0], c4[3], c4[2]], tint(WHITE, .8))
    part("Hydrant"); x, z = -447.55, -638.68; y = WALK[1][0]; tube("PAINT", [(x, y + h, z) for h in (-.02, .04, .05, .10, .11, .50, .52, .56, .57, .66, .72, .74, .79)], [.16, .16, .12, .12, .105, .105, .145, .145, .125, .10, .045, .035, .03], 12, HYDR, True)
    for d, r in (((0, 0, -1.0), .075), ((1.0, 0, 0), .055), ((-1.0, 0, 0), .055)): cyl("PAINT", comb((x, y + .40, z), (.09, d)), comb((x, y + .40, z), (.17, d)), r, r, 8, HYDR); cyl("PAINT", comb((x, y + .40, z), (.17, d)), comb((x, y + .40, z), (.20, d)), r * .45, r * .4, 5, HYDR)
    post_mark("BOLLARD", x, y, z, .16, .80)
    part("Exhibit"); x, z = -449.86, -636.98; y = walk_w(x, z); t = [(0, .17), (.06, .17), (.10, .12), (.16, .09), (1.02, .065), (1.08, .10), (1.12, .11), (1.15, .06)]; tube("METAL", [(x, y + h, z) for h, _ in t], [r for _, r in t], 10, srgb(30, 58, 44))
    for j in range(5): a = 1.2566 * j; tube("METAL", [(x + (.092 - .024 * i / 5) * math.cos(a + i * .5), y + .16 + .17 * i, z + (.092 - .024 * i / 5) * math.sin(a + i * .5)) for i in range(6)], .012, 3, srgb(44, 78, 60))
    gamewell_head((x, y + 1.36, z), W.n); post_mark("BOLLARD", x, y, z, .17, 1.70); W.b("PAINT", .20, .74, H(1.28), H(1.92), .045, .075, srgb(96, 70, 40), bottom=True); S("PLAQUE", W.r(.215, .725, H(1.295), H(1.905), .078))


def build():
    BUCKETS.clear(); MARK.clear(); global DROPPED; DROPPED = 0; RNG.seed(912)
    shell(); stucco_front(); front_fittings(); belmont_fittings(); roof(); museum(); rooms(); strength_of_america(); forecourt()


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
FACES = {"sans": (["Arial Bold.ttf"] + _SANS, 0), "slab": (["Rockwell.ttc", "Arial Black.ttf"] + _SANS, 2), "serif": (["Georgia Bold.ttf", "Times New Roman Bold.ttf"] + _SANS, 0)}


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
    """Signage canvas: albedo, emission, height, roughness, alpha. Coordinates are local to one region, y down."""
    def __init__(s):
        s.a, s.e = np.full((N, N, 3), .5), np.zeros((N, N, 3)); s.h, s.r, s.l = np.full((N, N), .5), np.full((N, N), .45), np.ones((N, N)); s.use("FAN")

    def use(s, reg, base=(128, 128, 128)):
        """Select a region and fill it; a CUT region starts out transparent over its base colour."""
        x, y, w, h = REG[reg]; k = (slice(y, y + h), slice(x, x + w)); s.A, s.M, s.H, s.R, s.L = s.a[k], s.e[k], s.h[k], s.r[k], s.l[k]; s.w, s.ht = w, h; s.A[:] = np.array(base, float) / 255; s.L[:] = reg not in CUT; return s

    def paint(s, m, col, em=0.0, h=None):
        c = np.array(col, float) / 255; s.L[:] = np.maximum(s.L, m); m = m[..., None]; s.A[:] = s.A * (1 - m) + c * m; s.M[:] = s.M * (1 - m) + c * em * m
        if h is not None: s.H[:] = s.H * (1 - m[..., 0]) + h * m[..., 0]

    def rect(s, x, y, w, h, col, em=0.0, z=None):
        k = (slice(max(0, int(y)), max(0, int(y + h))), slice(max(0, int(x)), max(0, int(x + w)))); c = np.array(col, float) / 255; s.A[k] = c; s.M[k] = c * em; s.L[k] = 1
        if z is not None: s.H[k] = z

    def line(s, x0, y0, x1, y1, w, col, em=0.0):
        a, b, c, d = int(max(0, min(x0, x1) - w - 1)), int(max(0, min(y0, y1) - w - 1)), int(max(x0, x1) + w + 2), int(max(y0, y1) + w + 2); k = (slice(b, d), slice(a, c)); part_ = s.A[k]
        if 0 in part_.shape[:2]: return
        yy, xx = np.mgrid[b:b + part_.shape[0], a:a + part_.shape[1]] + .5; L2 = max((x1 - x0) ** 2 + (y1 - y0) ** 2, 1e-6); t = np.clip(((xx - x0) * (x1 - x0) + (yy - y0) * (y1 - y0)) / L2, 0, 1)
        m = np.clip(w / 2 + .5 - np.hypot(xx - x0 - t * (x1 - x0), yy - y0 - t * (y1 - y0)), 0, 1); s.L[k] = np.maximum(s.L[k], m); m = m[..., None]; col = np.array(col, float) / 255; s.A[k] = part_ * (1 - m) + col * m; s.M[k] = s.M[k] * (1 - m) + col * em * m

    def disc(s, x, y, rx, ry=None):
        yy, xx = np.mgrid[0:s.ht, 0:s.w] + .5; ry = ry or rx; d = np.hypot((xx - x) / rx, (yy - y) / ry); return np.clip((1 - d) * min(rx, ry) + .5, 0, 1)

    def ring(s, x, y, r0, r1): return np.clip(s.disc(x, y, r1) - s.disc(x, y, r0), 0, 1)

    def text(s, f, body, x, y, w, h, track=0.0, scale=None, warp=None, fit=False):
        """Mask of a string fitted in the box x, y, w, h. fit: keep proportions and centre. warp(px, py) in 0..1, y up, returns box fractions."""
        P = font(f).outline(body, track, scale); A = np.concatenate(P); lo, hi = A.min(0), A.max(0); sz = hi - lo
        if fit: k = min(w / sz[0], h / sz[1]); x, y, w, h = x + (w - sz[0] * k) / 2, y + (h - sz[1] * k) / 2, sz[0] * k, sz[1] * k
        Q = []
        for p in P:
            q = (p - lo) / sz
            if warp: q = np.c_[warp(q[:, 0], q[:, 1])]
            Q.append(np.c_[x + q[:, 0] * w, y + (1 - q[:, 1]) * h])
        return fill((s.ht, s.w), Q)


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


def poly(s, P, col, em=0.0): s.paint(fill((s.ht, s.w), [np.array(P, float)]), col, em)


def maltese(s, x, y, r):
    """Mask of a fire service cross: four flared arms with scooped outer edges and a round body."""
    yy, xx = np.mgrid[0:s.ht, 0:s.w] + .5; X_, Y_ = (xx - x) / r, (yy - y) / r; m = np.zeros((s.ht, s.w))
    for a, b in ((X_, Y_), (Y_, X_)): t = np.abs(a); half = .28 + .42 * np.clip(t, 0, 1) ** 1.5; edge = 1.0 - .10 * np.clip(np.abs(b) / .6, 0, 1) ** 2; m = np.maximum(m, np.clip((np.minimum(half - np.abs(b), edge - t)) * r + .5, 0, 1))
    return np.maximum(m, s.disc(x, y, r * .64))


def rose(s, x, y, r, em=.25):
    for dx, dy, q, c in ((-.5, .45, .42, (30, 110, 52)), (.55, .5, .38, (36, 122, 58)), (0, 0, .78, (190, 24, 42)), (-.22, -.12, .5, (214, 44, 60)), (.2, .1, .44, (170, 16, 36)), (.02, -.06, .26, (226, 70, 84)), (.03, -.03, .12, (150, 10, 30))): s.paint(s.disc(x + dx * r, y + dy * r, q * r), c, em)


def crowd(s, x, y, w, h, n, g, tone=(188, 180, 166)):
    """Sepia group portrait: dark tunics, pale faces, caps."""
    s.rect(x, y, w, h, tuple(c * .8 for c in tone), .16); s.rect(x, y, w, h * .5, tuple(c * .62 for c in tone), .14)
    for r in range(2):
        for k in range(n): a = x + w * (k + .5 + .25 * r) / (n + .3); b = y + h * (.34 + .24 * r); q = w / n * .22; s.rect(a - q * 1.5, b + q, q * 3, y + h - b - q, (38 + 10 * r, 36, 36), .05); s.rect(a - q * .8, b - q, q * 1.6, q * 2, (206, 186, 160), .2); s.rect(a - q, b - q * 1.5, q * 2, q * .7, (26, 25, 26), .03)


def station_1912(s, x, y, w, h, ink=(236, 222, 190), em=.3):
    """Line drawing of the front as it was built: two arched bays, three window groups, bracketed cornice, the tall tower behind."""
    L = lambda a, b, c, d, t=2: s.line(x + a * w, y + b * h, x + c * w, y + d * h, t, ink, em)
    for a, b, c, d in ((.06, 1, .06, .20), (.94, 1, .94, .20), (.06, .20, .94, .20), (.03, .30, .97, .30), (.03, .33, .97, .33), (.06, .52, .94, .52), (.02, 1, .98, 1), (.70, .20, .70, .0), (.88, .20, .88, .0), (.70, .0, .88, .0)): L(a, b, c, d)
    for k in range(3):
        a = .13 + .27 * k
        for p, q, r, t in ((a, .36, a + .20, .36), (a, .50, a + .20, .50), (a, .36, a, .50), (a + .20, .36, a + .20, .50), (a + .05, .36, a + .05, .50), (a + .15, .36, a + .15, .50), (a, .41, a + .20, .41)): L(p, q, r, t, 1.5)
    for c in (.28, .72):
        P = [(c - .16, 1), (c - .16, .74)] + [(c - .16 * math.cos(t), .74 - .13 * math.sin(t)) for t in np.linspace(0, math.pi, 12)] + [(c + .16, 1)]; [L(*p, *q, 2.5) for p, q in zip(P, P[1:])]; L(c - .16, .74, c + .16, .74); L(c, .74, c, 1)
        for a in (-.12, .04): [L(c + a, v, c + a + .08, v, 1.2) for v in (.78, .88)]; L(c + a, .78, c + a, .88, 1.2); L(c + a + .08, .78, c + a + .08, .88, 1.2)


def signs(s):
    g = np.random.default_rng(900); gold, red, cream, ink = (150, 124, 62), (182, 32, 46), (238, 226, 196), (22, 22, 24)
    # --- the board over the doors. The region is 3.84 x 1.144 m; its field stops 12 cm short at the sides so the first and last letters overhang, as built
    s.use("BOARD", gold); X_, Y_ = 1040 / 3.84, 310 / 1.144; yy, xx = np.mgrid[0:310, 0:1040] + .5; dx, dy = np.abs(xx / X_ - 1.92), np.abs(yy / Y_ - .572)
    for inset, c in ((0, red), (.075, gold)): hw, hh, q = 1.80 - inset, .52 - inset, .15; sd = np.minimum(np.minimum(hw - dx, hh - dy), np.hypot(dx - 1.80, dy - .52) - q - inset * .5); s.paint(np.clip(sd * X_ + .5, 0, 1), c, .30)
    big = [1.16 if i in (0, 8) else 1 for i in range(17)]; arc = lambda a, b: (a, .42 * b + .58 * (1 - (2 * a - 1) ** 2))
    for off, c, em in (((3, 4), (74, 60, 28), .05), ((0, 0), (244, 246, 244), .62)): s.paint(s.text("serif", "BELMONT FIREHOUSE", 6 + off[0], 80 + off[1], 1026, 166, .03, big, arc), c, em); s.paint(s.text("serif", "HISTORIC", 376 + off[0], 31 + off[1], 288, 36, .05), c, em)
    for a, b in ((210, 340), (694, 824)): s.line(a, 52, b, 52, 3, (244, 246, 244), .6); [s.line(a + (b - a) * (.94 if a < 500 else .06), 52, a + (b - a) * (.80 if a < 500 else .20), 52 + k, 3, (244, 246, 244), .6) for k in (-7, 7)]
    s.use("CROSS", (196, 164, 96)); m = maltese(s, 160, 160, 156); s.paint(m, (208, 178, 110), .35); s.paint(maltese(s, 160, 160, 146) * (m > .9), (24, 24, 26), .05); s.paint(s.disc(160, 160, 82), (208, 178, 110), .35); s.paint(s.disc(160, 160, 62), (238, 236, 228), .45); rose(s, 160, 156, 40, .4)
    for t, y, w, h in (("PORTLAND", 30, 116, 20), ("FIRE", 54, 50, 18), ("RESCUE", 262, 108, 26), ("EST. 1883", 224, 74, 12)): words(s, "sans", t, 160 - w / 2, y, w, h, (226, 196, 124) if y != 224 else (40, 34, 26), .55)
    s.rect(34, 146, 26, 38, (226, 196, 124), .5); s.rect(28, 158, 38, 10, (226, 196, 124), .5); s.rect(40, 138, 14, 10, (226, 196, 124), .5); s.rect(28, 182, 38, 6, (226, 196, 124), .5); [s.line(272 + 18 * math.cos(a), 162 + 18 * math.sin(a), 272 - 18 * math.cos(a), 162 - 18 * math.sin(a), 9, (226, 196, 124), .5) for a in (1.5708, .5236, -.5236)]
    s.use("FLAG", (240, 238, 232))
    for k in range(13): s.rect(0, 300 * k / 13, 500, 300 / 13 + 1, (184, 28, 44) if k % 2 == 0 else (240, 238, 232), .05)
    s.rect(0, 0, 200, 162, (34, 44, 92), .04); [s.paint(s.disc(200 * (c + 1) / 12, 162 * (r + 1) / 10, 5), (244, 244, 244), .06) for r in range(9) for c in range(r % 2, 11, 2)]
    # --- alarm box door, tablets, slab, plaque
    s.use("FIREBOX", (206, 30, 30)); frame(s, (150, 18, 20), 8); words(s, "sans", "FIRE", 26, 14, 136, 46, (246, 242, 234), .5); s.rect(24, 72, 140, 176, (240, 236, 226), .30); words(s, "sans", "PULL", 54, 84, 80, 28, (190, 24, 28), .3); s.rect(62, 128, 64, 50, (190, 24, 28), .3); s.rect(74, 142, 40, 10, (228, 230, 232), .2)
    for k, t in enumerate(("FOR FIRE", "PULL DOWN HOOK")): words(s, "sans", t, 38, 194 + 20 * k, 112, 12, ink)
    words(s, "serif", "GAMEWELL", 40, 262, 108, 18, (246, 224, 170), .4); words(s, "sans", "BOX 912", 54, 288, 80, 16, (246, 242, 234), .4)
    s.use("NAMES", (150, 156, 164)); s.A[:] *= (.86 + .28 * noise(260, 254, .6, .6, .8, 2, seed=4))[..., None]; [s.rect(28 + 104 * c, 22 + 11 * r, int(g.integers(56, 92)), 4, (72, 76, 84)) for r in range(20) for c in range(2)]
    s.use("SLAB", (112, 58, 58)); s.A[:] *= (.70 + .62 * noise(560, 250, 1.6, .74, .5, 3, seed=8))[..., None]; words(s, "serif", "Strength of", 18, 82, 132, 26, (240, 236, 230), .25); words(s, "serif", "America", 34, 112, 130, 34, (240, 236, 230), .25); s.rect(28, 246, 66, 104, (196, 190, 184)); s.rect(46, 268, 30, 82, (60, 56, 56)); s.paint(s.disc(61, 262, 11), (90, 84, 82))
    for r in range(31):
        y = 166 + 11 * r
        if y < 520: x0 = 104 if 240 < y < 356 else 28; s.rect(x0, y, int((222 - x0) * g.uniform(.82, 1)), 4, (206, 190, 186))
    s.use("PLAQUE", (78, 56, 30)); frame(s, (164, 126, 66), 7, .12); words(s, "serif", "ENGINE 9 · 1912", 28, 18, 198, 24, cream, .35); station_1912(s, 40, 52, 174, 168); words(s, "serif", "HISTORIC BELMONT FIREHOUSE", 22, 232, 210, 14, cream, .3); [s.rect(30, 254 + 10 * k, (194, 180, 120)[k], 3, (206, 180, 130), .15) for k in range(3)]
    # --- glass lettering
    s.use("TRANSOM", (240, 240, 236)); words(s, "serif", "900 SE 35th Avenue", 8, 10, 268, 38, (246, 246, 242), .5); s.use("DOORTXT", (240, 240, 236)); words(s, "serif", "Safety Learning Center", 12, 14, 296, 30, (246, 246, 242), .5); words(s, "serif", "& Fire Museum", 52, 50, 216, 30, (246, 246, 242), .5)
    for k, t in enumerate(("a cooperative project of Portland Fire & Rescue", "and the Jeff Morris Fire & Life Safety Foundation")): words(s, "serif", t, 16, 94 + 20 * k, 288, 13, (246, 246, 242), .4)
    s.rect(70, 226, 180, 150, (70, 112, 168), .25); words(s, "serif", "Please Visit Again", 82, 238, 156, 18, (240, 244, 250), .4); s.paint(maltese(s, 160, 308, 42), (226, 196, 124), .4); s.paint(s.disc(160, 308, 15), (238, 236, 228), .4)
    # --- banners: words read upwards, a picture ghosted behind
    for name, c, d, f in (("COMMUNITY", (176, 160, 40), (96, 88, 30), (244, 244, 230)), ("EDUCATION", (30, 32, 34), (84, 86, 88), (244, 244, 240)), ("HISTORY", (206, 50, 32), (140, 26, 22), (250, 246, 240))):
        s.use(name, c); v = np.clip(noise(500, 150, 1.8, .55, 1.3, .8, seed=len(name)) * 1.6 - .5, 0, 1); s.paint(v * .55, d, .05); s.M[:] = s.A * .10
        for r in (62, 46): s.paint(s.ring(92, 390, r - 3, r), d)
        [s.line(92, 390, 92 + 60 * math.cos(k * .5236), 390 + 60 * math.sin(k * .5236), 3, d) for k in range(12)]; t = Sheet.__new__(Sheet); t.w, t.ht = 480, 150; m = t.text("sans", name, 10, 84, min(330, 44 * len(name)), 44); s.paint(np.rot90(m)[-500:, :][-500:] if m.shape[1] >= 500 else np.vstack([np.zeros((20, 150)), np.rot90(m)]), f, .14)
    # --- wheels, chain, leaves: cut out
    for name, c0, hub, n in (("WHEEL", (196, 26, 28), .17, 14), ("WHEELB", (196, 26, 28), .2, 12)):
        s.use(name, c0); r = s.w / 2
        for k in range(n): a = 2 * math.pi * k / n + .1; s.line(r, r, r + r * .95 * math.cos(a), r + r * .95 * math.sin(a), r * .062, c0, .05); s.line(r + 2, r + 2, r + r * .95 * math.cos(a), r + r * .95 * math.sin(a), r * .012, (244, 196, 90), .08)
        s.paint(s.ring(r, r, r * .88, r * .985), c0, .05); s.paint(s.ring(r, r, r * .955, r * .985), (40, 38, 38)); s.paint(s.ring(r, r, r * .895, r * .91), (238, 190, 86), .08); s.paint(s.disc(r, r, r * hub), c0, .05); s.paint(s.disc(r, r, r * hub * .5), (206, 158, 72), .1)
    s.use("CHAIN", (176, 182, 188)); [(s.paint(s.ring(16 + 32 * k, 20, 7, 12) if k % 2 == 0 else s.disc(16 + 32 * k, 20, 14, 4), (196, 202, 208)), s.rect(16 + 32 * k - 6, 17, 30, 6, (150, 156, 162))) for k in range(32)]
    s.use("LEAF", (62, 104, 46))
    for k in range(210):                               # overlapping leaves, darker below
        a, q = g.uniform(0, 6.283), 128 * g.uniform(0, 1) ** .6; x, y = 150 + q * math.cos(a), 150 + q * math.sin(a); t = g.uniform(0, 6.283); r = g.uniform(11, 20); d = (math.cos(t), math.sin(t)); k_ = .55 + .5 * k / 210; c = tuple(v * k_ * g.uniform(.85, 1.15) for v in ((70, 122, 52), (92, 142, 58), (58, 108, 54))[k % 3])
        poly(s, [(x - d[0] * r, y - d[1] * r), (x - d[1] * r * .5, y + d[0] * r * .5), (x + d[0] * r, y + d[1] * r), (x + d[1] * r * .5, y - d[0] * r * .5)], c); s.line(x - d[0] * r * .8, y - d[1] * r * .8, x + d[0] * r * .8, y + d[1] * r * .8, 1.2, tuple(v * 1.3 for v in c))
    s.use("METERS", (150, 154, 158))
    for a, b in ((38, 102), (102, 102), (38, 38), (102, 38)): s.paint(s.disc(a, b, 30), (96, 100, 104)); s.paint(s.disc(a, b, 24), (224, 228, 226)); s.rect(a - 14, b - 8, 28, 9, (24, 24, 26)); s.rect(a - 10, b + 6, 20, 3, (90, 90, 92))
    s.use("VENT", (60, 76, 72)); [s.rect(6, y, 132, 5, (128, 142, 136)) for y in range(8, 134, 11)]; frame(s, (104, 120, 114), 6)
    s.use("FAN", (64, 66, 68)); s.paint(s.disc(100, 100, 94), (22, 22, 24)); [poly(s, [(100, 100), (100 + 84 * math.cos(k * 1.2566), 100 + 84 * math.sin(k * 1.2566)), (100 + 84 * math.cos(k * 1.2566 + .6), 100 + 84 * math.sin(k * 1.2566 + .6))], (120, 122, 124)) for k in range(5)]; [s.paint(s.ring(100, 100, r - 1.4, r + 1.4), (150, 152, 154)) for r in (24, 44, 64, 84)]
    # --- lantern of the tower: five lights crossed with diagonal bars, lamplight behind
    s.use("LATTICE", (150, 120, 76)); grad(s, (196, 164, 112), (150, 112, 66), .55); [s.rect(0, y, 420, 3, (110, 84, 54), .3) for y in range(30, 220, 38)]
    for k in range(5): x = 84 * k; [s.line(*q, 7, (206, 176, 138), .06) for q in ((x, 0, x + 84, 220), (x + 84, 0, x, 220), (x, 110, x + 42, 0), (x + 42, 0, x + 84, 110), (x, 110, x + 42, 220), (x + 42, 220, x + 84, 110))]; s.rect(x - 5, 0, 10, 220, (206, 176, 138), .06)
    # --- rooms behind the glass
    s.use("DORM", (206, 180, 140)); grad(s, (226, 198, 150), (196, 158, 108), .50); s.rect(0, 0, 1024, 16, (236, 226, 204), .6); s.rect(0, 250, 1024, 8, (120, 78, 48), .25); s.rect(0, 258, 1024, 126, (150, 96, 60), .28); s.rect(0, 352, 1024, 32, (96, 60, 38), .2)
    for k in range(6):                                 # iron bunks under wool blankets, a coat hook and a helmet between each pair, lamps
        x = 20 + 170 * k; s.rect(x, 262, 120, 30, (168, 34, 36) if k % 2 else (60, 74, 104), .30); s.rect(x, 250, 36, 20, (240, 234, 220), .42); s.rect(x, 292, 120, 8, (46, 46, 50), .1); [s.rect(x + q, 232 if q < 60 else 250, 6, 110, (48, 48, 52), .1) for q in (-4, 118)]; s.rect(x - 4, 232, 44, 5, (48, 48, 52), .1); s.rect(x + 136, 150, 24, 84, (62, 52, 44), .2); s.paint(s.disc(x + 148, 140, 15, 11), (28, 28, 30)); s.rect(x + 46, 96, 66, 50, (112, 84, 52), .25); s.rect(x + 51, 101, 56, 40, (176, 172, 158), .35); s.rect(x + 60, 112, 38, 24, (76, 74, 72), .2)
        s.paint(s.disc(x + 78, 48, 44, 30) * .55, (255, 222, 160), .9); s.paint(s.disc(x + 78, 44, 15, 9), (255, 244, 214), 1.0)
    s.use("CLASS", (210, 206, 196)); grad(s, (222, 216, 200), (176, 168, 154), .45); s.rect(0, 150, 512, 106, (120, 122, 124), .30); s.rect(300, 36, 150, 96, (236, 240, 244), .8); s.rect(312, 50, 60, 66, (196, 44, 40), .6); [(s.rect(16 + 54 * k, 76, 44, 58, (40, 40, 42), .1), s.rect(20 + 54 * k, 80, 36, 50, (170, 166, 158), .3)) for k in range(5)]; [s.rect(10 + 46 * k, 196, 36, 30, (190, 26, 44), .30) for k in range(11)]
    s.use("KITCHEN", (214, 200, 172)); grad(s, (230, 214, 180), (196, 172, 132), .48); s.rect(0, 150, 512, 106, (164, 42, 40), .26); s.rect(0, 146, 512, 7, (238, 232, 214), .4); s.rect(40, 130, 200, 92, (236, 234, 226), .35); [s.rect(44 + 50 * k, 140, 42, 76, (222, 218, 208), .35) for k in range(4)]; s.rect(36, 124, 208, 8, (110, 74, 48), .25)
    for k in range(9): c = ((226, 190, 50), (196, 36, 34), (238, 236, 230))[k % 3]; s.paint(s.disc(280 + 25 * k, 66, 11, 9), c, .4); s.rect(267 + 25 * k, 72, 26, 4, c, .4)
    s.rect(266, 80, 236, 4, (120, 84, 54), .2); s.rect(300, 176, 150, 10, (172, 116, 70), .35); [s.rect(312 + 122 * k, 186, 8, 60, (120, 80, 50), .2) for k in range(2)]; s.paint(s.disc(370, 30, 60, 26) * .5, (255, 226, 170), .9)
    # --- museum graphics
    s.use("WELCOME", (238, 236, 230)); s.M[:] = s.A * .42; words(s, "serif", "WELCOME", 22, 22, 148, 34, (96, 84, 60), .1); words(s, "serif", "TO THE", 60, 62, 70, 12, (96, 84, 60), .1); [words(s, "serif", t, 24, 84 + 30 * k, 140, 24, (110, 100, 76), .1) for k, t in enumerate(("HISTORIC", "BELMONT", "FIREHOUSE"))]; [s.rect(24, 190 + 10 * k, 120 + (k * 37) % 26, 3, (130, 126, 118), .2) for k in range(14)]
    s.rect(182, 40, 88, 170, (28, 28, 30)); s.rect(190, 48, 72, 154, (34, 52, 92), .3); [s.rect(194, 70 + 34 * k, 64, 26, ((238, 220, 150), (236, 236, 232), (210, 60, 50))[k % 3], .4) for k in range(4)]; s.rect(40, 346, 112, 70, (96, 120, 180), .4); station_1912(s, 50, 350, 92, 62, (230, 236, 248), .5); s.rect(0, 440, 280, 60, (90, 110, 170), .3)
    s.use("MAPBOARD", (34, 112, 190)); s.M[:] = s.A * .45; [s.paint(s.disc(x, y, 3.4), (240, 246, 250), .8) for x, y in g.uniform(16, 284, (70, 2))]; poly(s, [(60, 60), (150, 40), (250, 90), (240, 210), (170, 262), (80, 220)], (64, 142, 214), .5); words(s, "sans", "PORTLAND FIRE STATIONS", 30, 10, 240, 18, (246, 248, 250), .7); s.line(40, 20, 190, 290, 10, (26, 86, 150), .4)
    s.use("ALARMARC", (230, 224, 208)); m = s.disc(147, 300, 146) * (np.mgrid[0:300, 0:294][0] < 299); s.paint(m, (232, 226, 210), .40); s.paint(s.ring(147, 300, 138, 146), (46, 42, 40), .05); yy, xx = np.mgrid[0:300, 0:294] + .5
    for k, ch in enumerate("WORKING SMOKE"):
        if ch != " ": a = math.radians(166 - 12.7 * k); words(s, "slab", ch, 147 + 116 * math.cos(a) - 13, 300 - 116 * math.sin(a) - 14, 26, 28, (186, 30, 34), .35)
    [s.line(147, 296, 147 + 84 * math.cos(a), 296 - 84 * math.sin(a), 3, (80, 70, 60), .1) for a in np.linspace(.3, 2.85, 7)]
    s.use("NEWS", (222, 214, 196)); s.M[:] = s.A * .30; words(s, "serif", "Oregon Journal", 74, 8, 146, 20, ink); words(s, "sans", "CHIEF CAMPBELL DIES IN FLAMES", 12, 34, 270, 22, ink); s.rect(106, 64, 84, 90, (120, 112, 100), .1); s.paint(s.disc(148, 98, 20, 25), (196, 180, 156), .15); [s.rect(x, 64 + 7 * k, 84, 3, (110, 104, 94), .1) for x in (12, 200) for k in range(18)]; [s.rect(106, 160 + 7 * k, 84, 3, (110, 104, 94), .1) for k in range(5)]
    s.use("EXHIBIT", (238, 232, 216)); s.M[:] = s.A * .40; words(s, "sans", "FASTER, LIGHTER, SAFER", 14, 10, 256, 20, (120, 116, 108), .1); words(s, "serif", "1930s TO NOW", 16, 40, 96, 14, (80, 74, 64), .1); s.rect(130, 52, 136, 72, (190, 28, 30), .35); s.rect(136, 62, 34, 24, (40, 50, 60), .2); [s.paint(s.disc(x, 124, 11), (30, 30, 32)) for x in (152, 232)]; [s.rect(14 + 43 * k, 142, 38, 46, ((90, 90, 92), (150, 140, 124), (196, 60, 50))[k % 3], .25) for k in range(6)]; [s.rect(16, 64 + 9 * k, 92, 3, (140, 134, 122), .2) for k in range(7)]
    s.use("POWER", (176, 28, 32)); s.M[:] = s.A * .30; j, *_ = bond(240, 300, 16, 10, .5, 1.6, 1.6, 3); s.A[:] *= (1 - .25 * j)[..., None]; words(s, "slab", "DESTRUCTIVE", 40, 16, 220, 30, (246, 232, 206), .5); words(s, "slab", "POWER", 50, 50, 200, 52, (246, 232, 206), .5); words(s, "slab", "OF FIRE", 80, 106, 140, 30, (246, 232, 206), .5); s.paint(s.disc(80, 190, 34, 26), (226, 196, 40), .35); s.line(130, 160, 262, 222, 8, (170, 120, 70), .25); poly(s, [(124, 150), (160, 146), (150, 184), (118, 186)], (120, 122, 126), .2)
    s.use("HORSE", (196, 184, 160)); s.M[:] = s.A * .30; crowd(s, 16, 70, 400, 216, 9, g); s.paint(s.text("slab", "HORSE POWER", 20, 14, 420, 42), (150, 110, 50), .35); s.rect(440, 20, 264, 130, (120, 108, 90), .2); s.rect(452, 32, 240, 106, (190, 178, 152), .3); crowd(s, 440, 166, 264, 120, 6, g, (176, 164, 144))
    s.use("CHIEF", (226, 218, 202)); s.M[:] = s.A * .30; words(s, "serif", "FALLEN", 20, 12, 164, 22, (120, 84, 50), .1); words(s, "serif", "FIREFIGHTERS", 20, 40, 164, 20, (120, 84, 50), .1); s.rect(46, 84, 112, 140, (40, 34, 30)); s.rect(56, 94, 92, 120, (150, 138, 120), .2); s.paint(s.disc(102, 140, 20, 25), (206, 184, 156), .25); s.rect(72, 168, 60, 46, (30, 30, 36)); s.rect(80, 112, 44, 10, (26, 26, 30)); [s.rect(30, 240 + 10 * k, 144, 3, (130, 120, 104), .15) for k in range(5)]
    # --- the simulator cab: grille and lamps in the lowest 36 %, windscreen above, brow on top
    s.use("CABF", (196, 22, 24)); s.M[:] = s.A * .16; s.R[:] = .22; k0 = 560 * .64; s.rect(0, k0 - 6, 520, 8, (214, 216, 220), .2); s.rect(112, k0 + 46, 296, 100, (206, 210, 214), .2); [s.rect(118, k0 + 52 + 12 * k, 284, 5, (70, 74, 80)) for k in range(8)]; words(s, "serif", "PORTLAND FIRE", 130, k0 + 12, 260, 24, (238, 196, 92), .5)
    for x in (14, 418):
        s.rect(x, k0 + 40, 88, 110, (210, 214, 218), .25); [s.rect(x + 6 + 40 * i, k0 + 46 + 26 * j, 36, 22, c, e) for i, j, c, e in ((0, 0, (240, 160, 40), .6), (1, 0, (214, 30, 30), .6), (0, 1, (214, 30, 30), .6), (1, 1, (240, 190, 60), .6))]; [s.paint(s.disc(x + 24 + 40 * i, k0 + 124, 17), (236, 242, 246), .7) for i in range(2)]
    y0, y1 = 560 * .07 + 18, 560 * .64 - 52
    for x in (26, 268): s.rect(x - 5, y0 - 5, 236, y1 - y0 + 10, (20, 20, 22)); s.rect(x, y0, 226, y1 - y0, (36, 42, 50), .25); poly(s, [(x + 20, y0), (x + 90, y0), (x + 30, y1), (x, y1), (x, y0 + 60)], (66, 76, 88), .25); s.line(x + 40, y1 - 4, x + 150, y1 - 110, 4, (14, 14, 15))
    s.rect(0, 0, 520, 30, (186, 20, 22), .16)
    s.use("CABS", (196, 22, 24)); s.M[:] = s.A * .14; s.R[:] = .22; s.rect(0, 196, 520, 16, (240, 240, 236), .2); s.rect(0, 200, 520, 5, (226, 176, 70), .2)
    for x, w in ((56, 132), (250, 190)): s.rect(x - 5, 44, w + 10, 100, (24, 24, 26)); s.rect(x, 49, w, 90, (38, 44, 52), .25); s.line(x + 20, 139, x + 60, 49, 12, (70, 80, 92), .2); s.rect(x - 10, 30, 2, 250, (120, 12, 14)); s.rect(x + w + 10, 30, 2, 250, (120, 12, 14)); s.rect(x + 8, 160, 34, 10, (214, 218, 222), .2)
    s.paint(maltese(s, 216, 238, 30), (232, 190, 86), .35); s.paint(s.disc(216, 238, 12), (196, 22, 24), .2); words(s, "serif", "9", 208, 228, 16, 20, (250, 240, 220), .5)


def tex_signage():
    """Every sign, picture and cut-out on one sheet, plus the flat colour swatches along the bottom. The albedo carries the alpha."""
    s = Sheet(); signs(s)
    SW = {"white": ((250, 250, 248), .9), "led": ((255, 246, 228), 1.0), "warm": ((255, 206, 140), 1.0), "red": ((255, 50, 36), 1.0), "lime": ((178, 236, 60), .45), "emerald": ((0, 122, 51), .6), "cream": ((214, 178, 126), .22), "yellow": ((250, 206, 60), .8), "amber": ((255, 168, 60), 1.0), "ice": ((206, 224, 232), .25),
          "blue": ((30, 98, 176), .4), "black": ((12, 12, 14), 0.0), "screen": ((120, 170, 200), .8), "navy": ((24, 32, 54), .1), "dusk": ((40, 32, 28), .08), "offwhite": ((226, 226, 220), .05)}
    for n, i in SWATCH.items(): c, e = SW[n]; k = (slice(N - 64, N), slice(64 * i, 64 * i + 64)); s.a[k] = np.array(c) / 255; s.e[k] = np.array(c) / 255 * e; s.l[k] = 1
    orm = np.dstack([np.ones((N, N)), np.clip(s.r, .05, 1), np.zeros((N, N))]); return np.dstack([np.clip(s.a, .004, 1), np.clip(s.l, 0, 1)]), normal_from(s.h, 1.2), orm, np.clip(s.e * s.l[..., None], 0, 1)


def band_texture(k, h, hm, wm):
    """albedo, height, roughness, metal[, emission share] for one band."""
    w = N; n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, w, hm, wm, b, lo, hi, 900 + 17 * s + len(k) * 7 + ord(k[0])); fine = n(.3, 25, s=1); mid = n(1.2, .5, s=2); y, x = np.mgrid[0:h, 0:w]; one = np.ones((h, w)); met = 0.0; grey = lambda a: np.dstack([a] * 3)
    CLAY = {"CLINKER": ((38, 33, 42), (60, 48, 58), (76, 46, 48), (52, 42, 54), (92, 46, 42), (66, 52, 60), (122, 56, 46)), "GOLD": ((118, 84, 50), (152, 108, 62), (176, 130, 78), (134, 96, 58), (192, 146, 90)), "RED": ((132, 54, 42), (160, 68, 50), (146, 60, 46), (172, 84, 64)), "COMMON": ((118, 62, 48), (142, 76, 58), (130, 68, 54), (156, 90, 70))}

    def clay(pal, r1, r2, e, j, mortar):               # wire-cut face: per-brick colour, burnt ends, tooled mortar
        a = ramp(r1, *pal) * (np.where(r2 > .9, .72, 1) * (.78 + .24 * fine + .20 * (mid - .5)) * (.90 + .10 * np.clip(e / 4, 0, 1)))[..., None]; m = np.array(mortar) / 255 * (.80 + .30 * fine)[..., None]; return a * (1 - j[..., None]) + m * j[..., None], np.clip(e / 2.6, 0, 1) * .8 + .22 * fine + .10 * r2
    if k in CLAY:
        rows = round(hm / .0762); j, r1, r2, e = bond(h, w, rows, 44, .5, 2.4, 2.2, 31 + len(k)); a, z = clay(CLAY[k], r1, r2, e, j, {"CLINKER": (86, 80, 82), "GOLD": (112, 98, 84), "RED": (150, 132, 122), "COMMON": (150, 140, 130)}[k])
        if k == "CLINKER": b = np.clip(n(1.5, .12, 2.5, 7) * 2.6 - 1.55, 0, 1)[..., None]; a = a * (1 - .30 * b) + np.array([.52, .49, .48]) * .30 * b                                                                          # lime bloom
        if k == "RED": q = x % (w / 21.8); s = np.clip(4.5 - np.abs(q - 9), 0, 1) * (.35 + .65 * (n(.9, 2, 30, 9) > .46)); a = a * (1 - .75 * s[..., None]) + np.array([.52, .47, .44]) * .75 * s[..., None]                         # mortar lines where the cornice blocks sat
        return a, z, .86 - .10 * r2 * (1 - j), met
    if k in ("GOLDS", "DARKS"):                        # soldier courses, 76 mm apart
        q = x / w * 134 % 1; i = (x * 134 // w) % 134; g = np.random.default_rng(5 + len(k)); e = np.minimum(np.minimum(q, 1 - q) * w / 134, np.minimum(y, h - 1 - y)); j = np.clip(2.0 - e, 0, 1); a, z = clay(CLAY["GOLD" if k == "GOLDS" else "CLINKER"], g.random(134)[i], g.random(134)[i], e, j, (112, 98, 84) if k == "GOLDS" else (86, 80, 82)); return a, z, .84 * one, met
    if k == "STUCCO": d = np.clip(n(1.4, .15, 3, 5) - .56, 0, 1); return np.array([.90, .895, .845]) * (.93 + .06 * fine + .06 * (mid - .5) - .35 * d)[..., None], .8 * fine + .2 * mid, .88 * one, met
    if k == "CONC": a = .74 + .16 * (mid - .5) + .16 * (fine - .5) - .12 * np.clip(n(1.5, .4, 4, 7) - .55, 0, 1); return np.dstack([a, a * .985, a * .95]), .5 * fine + .4 * mid, .84 * one, met
    if k == "PAVE":                                    # broom-finished slabs with worn joints, gum and stains
        gx = w / 13; e = np.minimum(np.minimum(x % gx, gx - x % gx), np.minimum(y, h - 1 - y)); g = np.clip(1.8 - e, 0, 1); br = noise(h, w, hm, wm * 24, .5, 6, seed=33); st = np.clip(n(1.4, .2, 3, 5) - .54, 0, 1); spot = np.clip((n(.6, 3, 9, 6) - .88) * 9, 0, 1); a = (.62 + .14 * (mid - .5) + .12 * (fine - .5) + .07 * (br - .5) - .5 * st - .16 * spot) * (1 - .5 * g); return np.dstack([a, a * .99, a * .95]), .4 * fine + .4 * br - .9 * g, .86 * one, met
    if k == "PAINT": a = .97 * (.94 + .07 * mid + .04 * (fine - .5)); return grey(a), .5 + .15 * fine, .46 + .10 * mid, met, (.05, .05, .05)
    if k == "METAL": a = .95 * (.90 + .12 * mid); return grey(a), .5 * one, .38 + .16 * mid, .55
    if k == "STEEL": br = noise(h, w, hm * 20, wm * .5, .8, .5, seed=77); a = .88 * (.88 + .22 * br); return grey(a), .3 * br, .24 + .14 * br, .85, (.06, .055, .045)
    if k == "RUBBER": a = .90 * (.85 + .2 * fine); return grey(a), fine, .68 * one, met
    if k == "FLOOR":                                   # sealed hall floor: cloudy grey-brown concrete, one yellow guide line, saw cuts
        a = .42 + .24 * (n(1.5, .15, 4, 3) - .5) + .07 * (fine - .5); c = np.dstack([a * 1.04, a * .98, a * .90]); ln = np.clip(5 - np.abs(y - h * .5), 0, 1) * (n(.8, 1, 9, 8) > .34); cut = np.clip(1.5 - np.abs(y - h * .56), 0, 1) + np.clip(1.5 - np.abs(x % (w / 5) - w / 10), 0, 1); c = c * (1 - .85 * ln[..., None]) + np.array([.74, .56, .14]) * .85 * ln[..., None]; return c * (1 - .5 * np.clip(cut, 0, 1))[..., None], .2 * fine - .6 * cut, .34 + .16 * mid, met, (.13, .105, .07)
    if k == "CEIL": a = .86 * (.97 + .05 * (mid - .5)); return np.dstack([a, a * .97, a * .90]), .5 * one, .8 * one, met, (.34, .29, .21)
    if k == "INWALL": a = .88 * (.97 + .05 * (mid - .5)); return np.dstack([a, a * .955, a * .85]), .5 * one, .7 * one, met, (.40, .335, .235)
    if k == "REDBRK": j, r1, r2, e = bond(h, w, 18, 46, .5, 2.2, 2.4, 77); t = np.clip((y - h * .88) / 6, 0, 1); a = np.array([.60, .060, .068]) * (.84 + .10 * r1 + .14 * (fine - .5) + .12 * (mid - .5))[..., None] * (1 - .28 * j)[..., None]; return a * (1 - t[..., None]) + .035 * t[..., None], np.clip(e / 3, 0, 1), .36 + .1 * mid, met, (.22, .17, .13)
    if k == "ROOF": q = x % (w / 32); seam = np.clip(2.0 - np.minimum(q, w / 32 - q), 0, 1); d = np.clip(n(1.3, .15, 4, 3) - .52, 0, 1); a = .84 + .10 * (mid - .5) + .07 * (fine - .5) - .46 * d - .18 * seam; return np.dstack([a, a, a * .985]), .3 * fine + .5 * seam, .84 * one, met
    assert k == "WOOD", k; gr = noise(h, w, hm * 12, wm * .8, 1.0, .4, seed=52); p = y % (h / 8); g = np.clip(1.8 - np.minimum(p, h / 8 - p), 0, 1); a = (.86 + .34 * (gr - .5) + .05 * (fine - .5)) * (1 - .4 * g); return np.dstack([a, a * .97, a * .92]), gr - .5 * g, .52 * one, met, (.07, .055, .035)


def sheet(bands, rows, fn, ks):
    al, nr, om, em = np.zeros((N, N, 3)), np.zeros((N, N, 3)), np.ones((N, N, 3)), np.zeros((N, N, 3))
    for k, (h, hm, wm, _) in bands.items():
        r = slice(*rows[k]); t = fn(k, h, hm, wm); al[r] = np.clip(t[0], .004, 1); nr[r] = normal_from(t[1], ks.get(k, 2.0)); om[r, :, 1] = np.clip(t[2], .05, 1); om[r, :, 2] = t[3]
        om[r, :, 0] = np.clip(.72 + .5 * (t[1] - blur(t[1], 6)) + .22, .45, 1)                     # cavity occlusion from the height field
        if len(t) > 4: em[r] = np.clip(al[r] * np.array(t[4]) * 2, 0, 1)                            # bright map, low emission strength
    return al, nr, om, em


def textures():
    """All sheets: name -> (albedo, normal, orm[, emission])."""
    R = lambda b: {k: BAND[k][1:3] for k in b}
    return {"Walls": sheet(WALLS, R(WALLS), band_texture, {"CLINKER": 3.0, "GOLD": 3.0, "RED": 3.0, "GOLDS": 3.0, "DARKS": 3.0, "COMMON": 2.6, "STUCCO": 1.2})[:3],
            "TrimInterior": sheet(TRIM, R(TRIM), band_texture, {"PAINT": .4, "METAL": .3, "STEEL": .4, "FLOOR": .6, "INWALL": .2, "CEIL": .2, "WOOD": 1.2}), "Signage": tex_signage()}


def check_textures(tex):
    for name, t in tex.items():
        for k, a in zip(("albedo", "normal", "orm", "emission"), t): assert a.shape == (N, N, 4 if (name, k) == ("Signage", "albedo") else 3) and np.isfinite(a).all() and a.max() > .6 and a.min() >= 0, (name, k, a.shape, a.max()); print(f"  {PRE}_{name}_{k:<9} {N}x{N}x{a.shape[2]}  max {a.max():.2f}  mean {a.mean():.2f}")
    l = tex["Signage"][0][..., 3]
    for r in CUT: x, y, w, h = REG[r]; c = (l[y:y + h, x:x + w] > .5).mean(); assert .03 < c < .97, (r, "cut-out is empty or solid", c)
    for r, (x, y, w, h) in REG.items(): assert tex["Signage"][0][y:y + h, x:x + w, :3].std() > .01, (r, "never drawn")

# ------------------------------------------------------------------------------------------------ checks that need no Blender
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
    """Budget, finite data, no degenerate or duplicate faces, sane markers. Returns (triangles, lowest corner, highest corner)."""
    tris, per, mats, kinds = 0, {}, {}, {}
    for (o, m), b in BUCKETS.items():
        assert len(b.v) == len(b.uv) == len(b.c) and len(b.f) == len(b.s), (o, m); assert all(math.isfinite(k) for v in b.v + b.uv for k in v), (o, m, "not finite"); assert all(-1e-6 <= v[1] <= 1 + 1e-6 for v in b.uv), (o, m, "v leaves the sheet"); t = 0; seen = set()
        for f in b.f:
            P = [b.v[i] for i in f]; n = normal(P); a = norm(n); key = (frozenset(tuple(round(c, 4) for c in p) for p in P), tuple(round(c / a, 1) + 0.0 for c in n)); assert len(set(f)) == len(f) and a > 1e-7, (o, m, "degenerate face"); assert key not in seen, (o, m, "duplicate face"); seen.add(key); t += len(f) - 2
        tris += t; per[o] = per.get(o, 0) + t; mats[m] = mats.get(m, 0) + t
    assert set(mats) == set(MATS), mats
    for n, p, R, k in MARK:
        kind = n.split("_")[0]; kinds[kind] = kinds.get(kind, 0) + 1; assert abs(dot(cross(R[0], R[1]), R[2]) - 1) < 1e-3 and all(abs(norm(c) - 1) < 1e-3 for c in R) and min(k) > .005, (n, "marker basis", R, k)
        if kind == "FLOOR": assert R[1][1] > .99, (n, "floor marker is not facing up", R)
    assert set(kinds) == {"BOX", "FLOOR", "PROP", "POLE", "BOLLARD"} and len({m[0] for m in MARK}) == len(MARK), kinds; lo, hi = bounds(); fm = lambda v: "(" + ", ".join(f"{k:.2f}" for k in v) + ")"
    print(f"{OUT.name}\n  triangles {tris}  (budget {BUDGET[0]} to {BUDGET[1]}), 0 degenerate, 0 duplicate; {DROPPED} dropped while building\n  by node {per}\n  by material {mats}\n  bounds {fm(lo)} .. {fm(hi)}   size {fm(sub(hi, lo))}\n  {MARKERS}: {len(MARK)}  {kinds}"); assert BUDGET[0] <= tris <= BUDGET[1], ("triangle budget", tris); return tris, lo, hi


def check_site(lo, hi):
    """On the surveyed footprint, founded below grade, lidar height respected, off the carriageway and out of the neighbours."""
    fx, fz = [p[0] for p in HERO["ring"]], [p[1] for p in HERO["ring"]]; got = (min(fx), max(fx), min(fz), max(fz)); assert all(abs(a - b) < .12 for a, b in zip(got, BRIEF)), (got, BRIEF)
    wl, wh = bounds({f"{PRE}_Facade"}); assert all(abs(a - b) < .10 for a, b in zip((wl[0], wh[0], wl[2], wh[2]), got)), ("walls leave the survey", wl, wh, got); assert lo[1] <= BASE - 1.2, (lo[1], BASE)
    tl, th = bounds({f"{PRE}_Tower"}); assert abs(th[1] - (HERO["surf"] + HERO["max"])) < .15, ("tower top against lidar", th[1], HERO["surf"] + HERO["max"]); x0, x1, z0, z1 = got
    print(f"  {BLDG}  survey X {x0:.2f}..{x1:.2f}  Z {z0:.2f}..{z1:.2f}   lowest ground {BASE:.2f}, foundation {BOT:.2f} ({BASE - BOT:.2f} m down), floor {F0:.2f}\n  tower top {th[1]:.2f}, lidar maximum {HERO['surf'] + HERO['max']:.2f}; roof deck {H(DECK):.2f}, lidar average {HERO['surf'] + HERO['avg']:.2f}"); lap = 0.0
    for o, m, v in used():
        if o == f"{PRE}_Signs" or o == f"{PRE}_Fittings": assert v[1] > F0 + 2.4 or (v[0] > x0 - 1 and v[2] > z0 - .5), ("sign in the way", o, v)
        assert v[0] > KERB_W and v[2] > KERB_N or v[1] > F0 + 3, ("stands on the carriageway", o, v)
        for bid, ring in RINGS:
            if inside(v[0], v[2], ring): lap = max(lap, min(seg_dist(v[0], v[2], a, b) for a, b in zip(ring, ring[1:] + ring[:1])))
    assert lap < .05, ("inside a neighbour", lap); print(f"  overlap with neighbouring footprints {lap:.2f} m")
    r = (x0 - .4, z0 - .4, x1 - x0 + .8, z1 - z0 + .7); print(f"  shell_cut   Rect2({r[0]:.1f}, {r[1]:.1f}, {r[2]:.1f}, {r[3]:.1f})\n  shell_cuts  [Rect2({r[0]:.1f}, {r[1]:.1f}, {r[2]:.1f}, {r[3]:.1f})]\n  old_obbs    [Vector2({(x0 + x1) / 2:.1f}, {(z0 + z1) / 2:.1f})]")
    for bid, ring in RINGS: c = [sum(p[k] for p in ring) / len(ring) for k in (0, 1)]; assert not (r[0] < c[0] < r[0] + r[2] and r[1] < c[1] < r[1] + r[3]), ("the cut would eat", bid)


def check_walk(rad=.30, step=.10):
    """Flood fill for a person of radius rad through the marker colliders: along SE 35th, round the corner, down Belmont, through the door to the brass pole and the stair."""
    solids = []
    for n, p, R, k in MARK:
        kind = n.split("_")[0]
        if kind in ("BOX", "PROP") and p[1] - k[1] / 2 < F0 + 1.7 and p[1] + k[1] / 2 > F0 + .35: solids.append((p, (R[0][0], R[0][2]), (R[2][0], R[2][2]), k[0] / 2 + rad, k[2] / 2 + rad, None))
        elif kind in ("POLE", "BOLLARD") and p[1] < F0 + 1.7 and p[1] + k[1] > F0 + .35: solids.append((p, None, None, 0, 0, k[0] / 2 + rad))

    def free(i, j):
        x, z = -453.4 + i * step, -639.0 + j * step
        if x < -453.3 or x > -421.5 or z < -638.95 or z > -626.5: return False
        for p, a, b, h0, h1, r in solids:
            dx, dz = x - p[0], z - p[2]
            if r is not None:
                if dx * dx + dz * dz < r * r: return False
            elif abs(dx * a[0] + dz * a[1]) < h0 and abs(dx * b[0] + dz * b[1]) < h1: return False
        return True
    cell = lambda x, z: (round((x + 453.4) / step), round((z + 639.0) / step)); start = cell(-451.6, -627.2); assert free(*start), "the forecourt is blocked at its south end"; seen, todo = {start}, [start]
    while todo:
        i, j = todo.pop()
        for q in ((i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1)):
            if q not in seen and free(*q): seen.add(q); todo.append(q)
    p = at(5.3, 5.15); s = at(HALL - .7, W.L - 2.3)
    for name, x, z in (("Belmont walk, east end", -423.5, -638.1), ("entry door", *at(.4, 5.4)[::2]), ("brass pole", p[0], p[2]), ("foot of the stair", s[0], s[2])): assert cell(x, z) in seen, ("cannot walk to", name); print(f"  walk test, 0.6 m wide: {name} reached")


def check_site_all():
    want = check_mesh(); check_site(*want[1:]); check_walk(); return want


# ------------------------------------------------------------------------------------------------ Blender: materials, objects, export
def load_img(tmp, name, a, data):
    """Write the PNG to disk, load it, reload it from disk, then pack: generated buffers can embed black in 5.3."""
    p = tmp / f"{name}.png"; write_png(p, a); im = bpy.data.images.load(str(p)); im.name = name; im.colorspace_settings.name = "Non-Color" if data else "sRGB"; im.reload(); im.pack(); return im


def make_materials(tmp, tex):
    mats = {}
    for name in MATS:
        m = bpy.data.materials.new(f"{PRE}_{name}"); m.use_nodes = True; nt = m.node_tree; bs = nt.nodes["Principled BSDF"]; L = nt.links.new; mats[name] = m
        if "Glass" in name and hasattr(m, "surface_render_method"): m.surface_render_method = "BLENDED"
        if name == "GlassClear": bs.inputs["Base Color"].default_value = (.045, .060, .066, 1); bs.inputs["Alpha"].default_value = .28; bs.inputs["Roughness"].default_value = .05; continue
        t = tex[name]

        def node(k, a, data): q = nt.nodes.new("ShaderNodeTexImage"); q.image = load_img(tmp, f"{PRE}_{name}_{k}", a, data); return q
        vc = nt.nodes.new("ShaderNodeVertexColor"); vc.layer_name = "Color"; mx = nt.nodes.new("ShaderNodeMix"); mx.data_type = "RGBA"; mx.blend_type = "MULTIPLY"; mx.inputs[0].default_value = 1.0
        al = node("albedo", t[0], False); L(al.outputs["Color"], mx.inputs[6]); L(vc.outputs["Color"], mx.inputs[7]); L(mx.outputs[2], bs.inputs["Base Color"])
        if t[0].shape[2] == 4: L(al.outputs["Alpha"], bs.inputs["Alpha"])                            # cut-outs; patch_glb makes it a 0.5 mask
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
    root = bpy.data.objects.new(MARKERS, None); sc_.objects.link(root)
    for n, p, R, k in MARK:
        e = bpy.data.objects.new(n, None); sc_.objects.link(e); e.parent = root; r = TO_B @ Matrix(R).transposed() @ TO_B.transposed(); e.matrix_world = Matrix.Translation(TO_B @ Vector(p)) @ r.to_4x4() @ Matrix.Diagonal((k[0], k[2], k[1], 1))


def patch_glb(path):
    """Set outright the material flags the exporter guesses at."""
    b = path.read_bytes(); n = struct.unpack_from("<I", b, 12)[0]; j = json.loads(b[20:20 + n]); rest = b[20 + n:]
    for m in j["materials"]:
        m.pop("alphaCutoff", None); k = m["name"].split("_")[-1]; m["alphaMode"] = {"GlassClear": "BLEND", "Signage": "MASK"}.get(k, "OPAQUE"); m["doubleSided"] = k == "GlassClear"
        if k == "Signage": m["alphaCutoff"] = .5
    s = json.dumps(j, separators=(",", ":")).encode(); s += b" " * (-len(s) % 4); path.write_bytes(struct.pack("<4sII", b"glTF", 2, 20 + len(s) + len(rest)) + struct.pack("<I4s", len(s), b"JSON") + s + rest)


def verify_glb(path, want):
    """Read the exported file back: nodes, markers, triangles, bounds, materials, and every PNG decoded and checked for black."""
    tris0, lo0, hi0 = want; data = path.read_bytes(); n = struct.unpack_from("<I", data, 12)[0]; g = json.loads(data[20:20 + n]); blob_ = data[28 + n:]; tris, lo, hi = 0, [1e9] * 3, [-1e9] * 3; names = {q["name"]: q for q in g["nodes"]}
    for q in {k[0] for k in BUCKETS} | {MARKERS}: assert q in names, f"missing node {q}"
    kids = sorted(g["nodes"][i]["name"] for i in names[MARKERS]["children"]); assert kids == sorted(m[0] for m in MARK), "marker set changed on export"
    for m in g["meshes"]:
        for p in m["primitives"]:
            a = g["accessors"][p["attributes"]["POSITION"]]; tris += g["accessors"][p["indices"]]["count"] // 3; lo, hi = [min(x, y) for x, y in zip(lo, a["min"])], [max(x, y) for x, y in zip(hi, a["max"])]
            assert {"NORMAL", "TEXCOORD_0"} <= set(p["attributes"]) and ("COLOR_0" in p["attributes"] or "Glass" in g["materials"][p["material"]]["name"]), m["name"]
    assert tris == tris0, (tris, tris0); assert all(abs(a - b) < .01 for a, b in zip(lo + hi, lo0 + hi0)), (lo, hi, lo0, hi0); mats = {m["name"]: m for m in g["materials"]}; assert set(mats) == {f"{PRE}_{k}" for k in MATS}, set(mats)
    gl = mats[f"{PRE}_GlassClear"]; assert gl["alphaMode"] == "BLEND" and gl["doubleSided"] and abs(gl["pbrMetallicRoughness"]["baseColorFactor"][3] - .28) < .01; assert mats[f"{PRE}_Signage"]["alphaMode"] == "MASK"
    for k in MATS[:3]: m = mats[f"{PRE}_{k}"]; assert "baseColorTexture" in m["pbrMetallicRoughness"] and "metallicRoughnessTexture" in m["pbrMetallicRoughness"] and "normalTexture" in m and ("emissiveTexture" in m) == (k != "Walls"), (k, "a map did not travel")
    assert len(g["images"]) == 11, len(g["images"]); tmp = Path(tempfile.mkdtemp(prefix="belmont_firehouse_verify_"))
    try:
        for i, im in enumerate(g["images"]):
            bv = g["bufferViews"][im["bufferView"]]; o = bv.get("byteOffset", 0); raw = blob_[o:o + bv["byteLength"]]; assert raw[:8] == b"\x89PNG\r\n\x1a\n", im.get("name"); p = tmp / f"{i}.png"; p.write_bytes(raw); q = bpy.data.images.load(str(p)); q.colorspace_settings.name = "Non-Color"; a = np.empty(len(q.pixels), np.float32); q.pixels.foreach_get(a); a = a.reshape(-1, q.channels)
            if "Signage_albedo" in im.get("name", ""): assert q.channels == 4 and a[:, 3].min() < .1 and a[:, 3].max() > .9, "the cut-out alpha was lost"
            a = a[:, :3]; print(f"  PNG {im.get('name', i):<30} {q.size[0]}x{q.size[1]}  max {a.max() * 255:.0f}  mean {a.mean() * 255:.0f}  {len(raw) / 1e6:.2f} MB"); assert tuple(q.size) == (N, N) and a.max() > .28, f"{im.get('name')} is black or the wrong size"; bpy.data.images.remove(q)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    print(f"RESULT {path.name}: {tris} tris, {len(g['materials'])} materials, {len(g['images'])} PNGs, {len(kids)} markers, {len(data) / 1e6:.1f} MB, bounds {[round(k, 2) for k in lo]} .. {[round(k, 2) for k in hi]}")


# ------------------------------------------------------------------------------------------------ inspection sheet
# (camera, target, lens, daylight); heights are metres above the DEM. The corner, the front, the Belmont side, and the front at dusk
VIEWS = [((-463.5, 1.8, -649.5), (-444.0, 4.6, -635.5), 24, 1.0), ((-464.5, 1.8, -631.5), (-449.0, 4.8, -631.9), 24, 1.0), ((-433.0, 9.5, -658.0), (-433.5, 4.8, -636.0), 24, 1.0), ((-459.5, 1.7, -634.6), (-447.0, 3.3, -631.4), 22, .10)]


def render_sheet(out):
    """Re-import the exported file into an empty scene and render what the game will get: four angles, the last one at dusk."""
    bpy.ops.wm.read_factory_settings(use_empty=True); out.parent.mkdir(parents=True, exist_ok=True); sc_ = bpy.context.scene; B = lambda p: Vector((p[0], -p[2], p[1])); bpy.ops.import_scene.gltf(filepath=str(OUT))
    for n, c, x0, x1, z0, z1, h in (("Asphalt", .085, -500, -380, -690, -590, .03), ("Walk35", .30, -453.5, -450.5, -639, -600, .17), ("WalkBelmont", .30, -453.5, -400, -639.1, -637.2, .19)):       # DEM ground, and the two walks a kerb higher
        m = bpy.data.materials.new(n); m.use_nodes = True; bs = m.node_tree.nodes["Principled BSDF"]; bs.inputs["Base Color"].default_value = (c, c, c * 1.03, 1); bs.inputs["Roughness"].default_value = .9; k = 24
        g = [(x0 + (x1 - x0) * i / k, z0 + (z1 - z0) * j / k) for i in range(k + 1) for j in range(k + 1)]; me = bpy.data.meshes.new(n); me.from_pydata([B((x, dem(x, z) + h, z)) for x, z in g], [], [(i * (k + 1) + j, i * (k + 1) + j + 1, (i + 1) * (k + 1) + j + 1, (i + 1) * (k + 1) + j) for i in range(k) for j in range(k) if n != "Asphalt" or not (x0 + (x1 - x0) * (i + 1) / k > NW_[0] and x0 + (x1 - x0) * i / k < NE_[0] and z0 + (z1 - z0) * (j + 1) / k > NW_[1] and z0 + (z1 - z0) * j / k < SW_[1])]); me.materials.append(m); sc_.collection.objects.link(bpy.data.objects.new(n, me))
    w = bpy.data.worlds.new("Sky"); w.use_nodes = True; bg = w.node_tree.nodes["Background"]; sc_.world = w; sun = bpy.data.lights.new("Sun", "SUN"); sun.angle = math.radians(1.5); so = bpy.data.objects.new("Sun", sun); sc_.collection.objects.link(so)
    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam")); sc_.collection.objects.link(cam); sc_.camera = cam; r = sc_.render; r.engine = "CYCLES"; sc_.cycles.samples = 64; sc_.cycles.use_denoising = True; sc_.cycles.transparent_max_bounces = 16; r.resolution_x, r.resolution_y, r.resolution_percentage = 1024, 768, 100; r.image_settings.file_format = "PNG"; sc_.view_settings.view_transform = "AgX"; tiles = []
    for i, (a, b, lens, day) in enumerate(VIEWS):
        at_, to = [(p[0], dem(p[0], p[2]) + p[1], p[2]) for p in (a, b)]; cam.location = B(at_); cam.rotation_euler = (B(to) - B(at_)).to_track_quat("-Z", "Y").to_euler(); cam.data.lens = lens; dusk = day < .5
        d = unit((to[0] - at_[0], 0, to[2] - at_[2])); ray = (.93, -.17, .33) if dusk else (d[0] * .55 + d[2] * .45, -.80, d[2] * .55 - d[0] * .45); so.rotation_euler = B(ray).to_track_quat("-Z", "Y").to_euler()           # dusk: the last sun straight down Belmont on the SE 35th front
        sun.color = (1, .55, .28) if dusk else (1, .94, .84); sun.energy = .9 if dusk else 3.4; bg.inputs[0].default_value = (.24, .27, .50, 1) if dusk else (.42, .55, .78, 1); bg.inputs[1].default_value = .28 if dusk else .9; p = out.with_name(f"{out.name}_{i}{'_dusk' if dusk else ''}.png"); r.filepath = str(p); bpy.ops.render.render(write_still=True)
        im = bpy.data.images.load(str(p)); px = np.empty(len(im.pixels), np.float32); im.pixels.foreach_get(px); tiles.append(px.reshape(im.size[1], im.size[0], im.channels)[::-1, :, :3].copy()); bpy.data.images.remove(im)
    p = out.with_name(f"{out.name}_sheet.png"); write_png(p, np.vstack([np.hstack(tiles[i:i + 2]) for i in (0, 2)])); print(f"inspection sheet: {p}")


def main():
    if "--dry-run" in ARGS:
        build(); check_site_all()
        if "--no-textures" in ARGS: pass
        elif np is None: print("  no NumPy in this Python: texture sheets not drawn (run with Blender's bundled python3 for the full check)")
        else: check_textures(textures())
        print("DRY RUN OK"); return
    if bpy is None or np is None: sys.exit("run this inside Blender, or pass --dry-run")
    OUT.parent.mkdir(parents=True, exist_ok=True); bpy.ops.wm.read_factory_settings(use_empty=True); build(); want = check_site_all(); tmp = Path(tempfile.mkdtemp(prefix="belmont_firehouse_tex_"))
    try:
        tex = textures(); check_textures(tex); to_objects(make_materials(tmp, tex)); bpy.context.view_layer.update()
        bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", export_yup=True, export_apply=True, export_materials="EXPORT", export_texcoords=True, export_normals=True, export_tangents=True, export_image_format="AUTO", export_vertex_color="ACTIVE", export_all_vertex_colors=False, export_animations=False, export_cameras=False, export_lights=False)
        patch_glb(OUT); verify_glb(OUT, want)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    if "--render" in ARGS: render_sheet(Path(arg("--render")))


if __name__ == "__main__":
    main()
