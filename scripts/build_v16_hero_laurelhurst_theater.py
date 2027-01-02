#!/usr/bin/env python3
"""
V16  LAURELHURST THEATER HERO  (1923, 2735 E Burnside St at NE 28th Ave, 1N1E36CB-4700-B1)
------------------------------------------------------------------------------------------
Blender --background --python scripts/build_v16_hero_laurelhurst_theater.py -- [--render /tmp/v16_hero_laurelhurst_theater_sheet] [--out x.glb]
<any python with numpy> scripts/build_v16_hero_laurelhurst_theater.py --dry-run     geometry, budget, bounds and texture checks; no Blender, writes nothing

Layout sources (looked at, not invented):
  data/buildings.geojson           the surveyed footprint, read at run time; MAX_HEIGHT 30.16 ft, SURF_ELEV 145.48 ft
  data/station9_location.json      origin of the repo's LocalProjection (same constants as every other V16 hero)
  godot_sim/data/sim_runtime.json  the DEM every slab is draped on
  PortlandMaps Summer 2024 ortho   U-shaped tower open at the back, hipped auditorium roof with a flat white crown, roof plant, kerb lines
  Wikimedia Commons / Cinema Treasures / Oregon Theater Project photographs 2002-2025:
    sage stucco wings with flat steel canopies, charcoal quarter-round pylons lettered with a neon L, the gold pleated tower,
    burgundy LAURELHURST blade with a white stepped fin and a steel lattice behind it, two-faced marquee with a blunt nose and
    stepped end fins, neon feathers green > blue > peach over a red scalloped cloud, white scrolls on the soffit, red-tiled
    ticket booth, and on NE 28th the 1923 auditorium: brick pilasters, arched gable, slim windows, recessed exit.
    Inside: lit poster panels under the counter, chalk menus, pink cove light, mirror ball, burgundy booths.

Where the brief and the photographs disagree the photographs win: the front is painted stucco from the 1938/1953 remodels, brick
survives only on the auditorium. Asked for in the brief but not in the photographs: the bulbs on the marquee frame (the real one
carries red neon, also modelled) and the house name on the letterboard's top line.
Interpretation, no photograph: heights scaled off the photos against door and rack sizes, interior positions, the north wall, and
the auditorium's NE 28th bays beyond the first.

The brief quotes X -1193.3..-1174.4, Z -1429.9..-1375.4. That is this same footprint through a rounded 111,320 m/degree projection;
the repo's projection, which places the street, the old shell and the business record, gives X -1195.3..-1176.4, Z -1427.6..-1373.2.

Geometry is authored in Godot world metres (x east, y up, z south) and exported 1:1, so the GLB mounts at Vector3.ZERO.
Colliders travel as empties under LaurelhurstTheater_Markers (unit box x scale): BOX_ walls, FLOOR_ slabs, PROP_ street furniture.
"""
import json
import math
import shutil
import struct
import sys
import tempfile
import zlib
from pathlib import Path

import numpy as np

try:
    import bpy
    from mathutils import Matrix, Vector
except ImportError:                                     # --dry-run outside Blender
    bpy = None

ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]


def arg(flag, default=None):
    if flag not in ARGS: return default
    k = ARGS.index(flag) + 1
    if k >= len(ARGS) or ARGS[k].startswith("--"): sys.exit(f"{flag} needs a path")
    return Path(ARGS[k])


ROOT = Path(__file__).resolve().parent.parent
OUT = arg("--out", ROOT / "godot_sim" / "assets_v4" / "v16_hero_laurelhurst_theater.glb")
RENDER = arg("--render")
BLDG_ID = "1N1E36CB-4700-B1"
MIN_TRIS, MAX_TRIS = 12000, 16500
N = 2048                                                # every texture is N x N

# ------------------------------------------------------------------------------------------------ ground and footprint
_rt = json.loads((ROOT / "godot_sim/data/sim_runtime.json").read_text())["dem"]
_D = np.array(_rt["heights"], float).reshape(_rt["ny"], _rt["nx"])


def dem(x, z):
    """Same bilinear sample as WorldData._sample_dem()."""
    fx = (x - _rt["xmin"]) / (_rt["xmax"] - _rt["xmin"]) * (_rt["nx"] - 1)
    fy = (-z - _rt["ymin"]) / (_rt["ymax"] - _rt["ymin"]) * (_rt["ny"] - 1)
    i, j = int(fx), int(fy)
    a, b = fx - i, fy - j
    return float((_D[j, i] * (1 - a) + _D[j, i + 1] * a) * (1 - b) + (_D[j + 1, i] * (1 - a) + _D[j + 1, i + 1] * a) * b)


def footprint():
    """Surveyed ring in world metres, through the repo's LocalProjection."""
    o = json.loads((ROOT / "data/station9_location.json").read_text()); r = math.radians(o["lat"])
    mlat = 111132.92 - 559.82 * math.cos(2 * r) + 1.175 * math.cos(4 * r); mlon = 111412.84 * math.cos(r) - 93.5 * math.cos(3 * r)
    for f in json.loads((ROOT / "data/buildings.geojson").read_text())["features"]:
        if f["properties"]["BLDG_ID"] == BLDG_ID: return [((p[0] - o["lon"]) * mlon, -(p[1] - o["lat"]) * mlat) for p in f["geometry"]["coordinates"][0][:-1]], f["properties"]
    raise LookupError(BLDG_ID)


FOOT, PROPS = footprint()
# ring order in the survey: W1 W2 W3 SW S_mid SE E_mid NE N_mid N_mid2 NW
W1, W2, W3, SW, _, SE, EM, NE, _, _, NW = FOOT
SURF = PROPS["SURF_ELEV"] * .3048                       # 44.34, lidar grade
LOW = min(dem(*p) for p in FOOT) - 1.1                  # foundation skirts
WALK = .21                                              # sidewalk lift over the DEM, as on the other heroes
XC = (SW[0] + SE[0]) / 2
F = max(dem(XC + a, SW[1]) for a in (-3, 3)) + WALK + .015      # terrazzo and lobby floor
Y_LOW, Y_WING, Y_ROOF = F + 2.90, F + 6.05, F + 5.60    # belt line under the canopies, lobby parapet, lobby roof
Y_M0, Y_M1 = F + 2.90, F + 4.92                         # marquee
Y_PYL, Y_TOW = F + 8.30, F + 10.20
Y_AUD, Y_CROWN = F + 6.30, SURF + PROPS["MAX_HEIGHT"] * .3048   # auditorium wall, lidar maximum: the flat roof crown
Y_B0, Y_B1 = F + 5.42, F + 15.0                         # blade
D_TOW, D_REC, D_BACK = -.62, -2.75, -3.9                # tower face, back of the entry recess, rear of tower and pylons
Z_KERB, X_KERB, R_KERB = -1369.60, -1171.70, 3.3        # Burnside and 28th kerbs, corner radius


def srgb(r, g, b, k=1.0):
    f = lambda c: ((c / 255.0) / 12.92 if c <= 10.31 else ((c / 255.0 + 0.055) / 1.055) ** 2.4) * k
    return (f(r), f(g), f(b), 1.0)


def mul(c, k):
    return (c[0] * k, c[1] * k, c[2] * k, c[3])


WHITE = (1.0, 1.0, 1.0, 1.0)
SAGE, SLATE, GOLD, CHAR = srgb(164, 192, 184), srgb(108, 126, 132), srgb(236, 178, 62), srgb(68, 69, 73)
BURG, BURG2, STEEL, BLACK = srgb(140, 30, 44), srgb(112, 22, 36), srgb(58, 58, 62), srgb(34, 34, 37)
CREAM, MINT, VERDE, IVORY = srgb(232, 228, 206), srgb(168, 200, 182), srgb(150, 186, 172), srgb(244, 243, 238)
ALU, GALV, TILE_R, RACK = srgb(206, 208, 210), srgb(172, 176, 180), srgb(160, 30, 42), srgb(66, 108, 160)
SAFETY, KERB_Y = srgb(240, 190, 40), srgb(214, 186, 92)


def V(*a):
    return np.array(a, float)


def unit(v):
    return v / max(float(np.linalg.norm(v)), 1e-9)


UP = V(0, 1, 0)

# ------------------------------------------------------------------------------------------------ texture sheets
# Bands run the full sheet width and repeat along u. name: (pixel rows, metres tall, metres wide, courses for snapping)
SHEETS = {
    "LT_Masonry": {"STUCCO": (768, 3.0, 8.0, 1), "CMU": (384, 1.6, 8.0, 8), "BRICK": (512, 1.6, 6.4, 24), "CAST": (192, .75, 8.0, 1), "TERRA": (192, .75, 8.0, 3)},
    "LT_Trim": {"METAL": (512, 2.0, 8.0, 1), "TILE": (384, 1.2, 6.4, 12), "LOUVER": (384, 1.2, 6.4, 12), "STEEL": (256, 1.0, 8.0, 1), "DOOR": (256, 1.0, 8.0, 1), "RIB": (256, 1.0, 8.0, 1)},
    "LT_Ground": {"WALK": (768, 3.0, 8.0, 1), "TERRAZZO": (512, 2.0, 8.0, 1), "ROOF": (768, 3.0, 8.0, 1)},
    "LT_Interior": {"CARPET": (192, 1.0, 10.0, 1), "PLASTER": (192, 1.0, 10.0, 1), "CEIL": (192, 1.2, 12.0, 2), "VINYL": (128, .6, 9.6, 1), "WOOD": (128, .6, 9.6, 1), "CHROME": (64, .3, 9.6, 1)},
}
BAND = {}                                               # name: (material, first row, last row, height, width, courses)
for _m, _b in SHEETS.items():
    _y = 0
    for _k, (_px, _h, _w, _c) in _b.items(): BAND[_k] = (_m, _y, _y + _px, _h, _w, _c); _y += _px
    assert _y == (N if _m != "LT_Interior" else 896), (_m, _y)
# Picture regions (x, y, w, h), y down
REG = {"BOARD_W": (0, 0, 1536, 672), "BOARD_E": (0, 672, 1536, 672), "TICKETS": (1536, 0, 512, 120), "SHOWING": (1536, 120, 512, 96), "EXIT": (1536, 216, 256, 128),
       "ADDR": (1792, 216, 256, 128), "PARKING": (1536, 344, 256, 352), "NOTICE": (1792, 344, 256, 352), "NEWS_A": (1536, 696, 256, 256), "NEWS_B": (1792, 696, 256, 256), "GRILLE": (1536, 952, 256, 392),
       "HOURS": (1792, 952, 256, 392), "POSTER0": (0, 1344, 432, 640), "POSTER1": (432, 1344, 432, 640), "POSTER2": (864, 1344, 432, 640), "POSTER3": (1296, 1344, 432, 640), "WINDOW": (1728, 1344, 320, 640)}
IREG = {"MENU": (0, 896, 1024, 384), "CFRONT": (1024, 896, 1024, 384), "BACK": (0, 1280, 1024, 512), "HALL": (1024, 1280, 1024, 512), "FRAMES": (0, 1792, 1024, 256), "MIRROR": (1024, 1792, 512, 256),
        "PIZZA": (1536, 1792, 256, 256), "GLOW": (1792, 1792, 256, 256)}
SW_Y = 1984                                             # swatch row of the signage sheet, 64 px cells: (sRGB colour, emission share)
SWATCH = {"green": ((70, 255, 120), 1.0), "blue": ((90, 130, 255), 1.0), "peach": ((255, 196, 160), .95), "red": ((255, 52, 36), 1.0), "orange": ((255, 96, 40), 1.0), "pink": ((255, 70, 120), 1.0),
          "yellow": ((255, 196, 50), .95), "white": ((246, 246, 255), .9), "bulb": ((255, 222, 160), .95), "warm": ((255, 226, 176), .7), "dark": ((20, 20, 22), 0.0)}
SW_I = {k: i for i, k in enumerate(SWATCH)}
MATS = ("LT_Masonry", "LT_Trim", "LT_Ground", "LT_Interior", "LT_Signage", "LT_Neon", "LT_Glass")

# ------------------------------------------------------------------------------------------------ mesh buckets
BUCKETS, OBJ = {}, "Laurelhurst_Building"


class Bucket:
    def __init__(self):
        self.v, self.f, self.uv, self.c, self.s = [], [], [], [], []


def part(name):
    global OBJ
    OBJ = "Laurelhurst_" + name


def emit(mat, pts, uvs, col, faces=None, smooth=False):
    b = BUCKETS.setdefault((OBJ, mat), Bucket()); i = len(b.v)
    b.v += [tuple(map(float, p)) for p in pts]; b.uv += [tuple(map(float, q)) for q in uvs]; b.c += [tuple(col)] * len(pts)
    for f in faces or [range(len(pts))]:                # fans, not n-gons
        for q in [f] if len(f) <= 4 else [(f[0], f[k], f[k + 1]) for k in range(1, len(f) - 1)]: b.f.append(tuple(i + k for k in q)); b.s.append(smooth)


def clean_faces():
    """Drop degenerate and duplicate faces: from_pydata() in Blender 5.3 can crash on either. Returns how many went."""
    gone = 0
    for b in BUCKETS.values():
        v = np.array(b.v); seen, f2, s2 = set(), [], []
        for f, s in zip(b.f, b.s):
            k = [tuple(np.round(v[i], 5)) for i in f]; j = k.index(min(k)); key = tuple(k[j:] + k[:j])
            if len(set(k)) < len(k) and len(set(k)) >= 3:            # a quad that collapsed to a triangle
                f = tuple(i for n, i in enumerate(f) if k[n] not in k[:n]); k = [tuple(np.round(v[i], 5)) for i in f]; j = k.index(min(k)); key = tuple(k[j:] + k[:j])
            if len(set(k)) < 3 or key in seen or np.linalg.norm(normal(v[list(f)])) < 1e-6: gone += 1; continue
            seen.add(key); f2.append(f); s2.append(s)
        b.f, b.s = f2, s2
    return gone


def normal(p):
    """Newell normal; its length is twice the area."""
    p = np.asarray(p); return np.cross(p, np.roll(p, -1, 0)).sum(0)


def _split(P, t, lo, hi):
    """Clip a convex polygon (rows of numbers) to lo <= t <= hi."""
    for sgn, lim in ((1, lo), (-1, hi)):
        Q, q = [], []
        for i in range(len(P)):
            j = (i + 1) % len(P); a, b = sgn * (t[i] - lim), sgn * (t[j] - lim)
            if a >= 0: Q.append(P[i]); q.append(t[i])
            if a * b < 0: k = a / (a - b); Q.append(P[i] + (P[j] - P[i]) * k); q.append(t[i] + (t[j] - t[i]) * k)
        P, t = Q, q
        if len(P) < 3: return [], []
    return P, t


def Q(name, pts, col=WHITE, out=None, axis=None):
    """Flat convex polygon in a tiling band. out: a vector the visible side must face; otherwise counter-clockwise is trusted."""
    mat, y0, y1, hm, wm, rows = BAND[name]; pts = [V(*p) for p in pts]; n = normal(pts)
    if np.linalg.norm(n) < 2e-6: return
    if out is not None and n @ V(*out) < 0: pts.reverse(); n = -n
    n = unit(n); s = unit(V(*axis) - n * (V(*axis) @ n)) if axis is not None else V(1, 0, 0) if abs(n[1]) > .8 else unit(np.cross(UP, n))
    up = np.cross(n, s); S_ = [float(p @ s) / wm for p in pts]; off = math.floor(min(S_)); t = [float(p @ up) for p in pts]; lo, hi = min(t), max(t); step = hm / rows
    vv = lambda q: 1 - (y1 - 1.5 - min(max(q, 0), 1) * (y1 - y0 - 3)) / N; base = math.floor(lo / step) * step if rows > 1 else lo
    if hi - base <= hm * 1.002: emit(mat, pts, [(u - off, vv((q - base) / hm)) for u, q in zip(S_, t)], col); return
    R = [np.r_[p, u - off] for p, u in zip(pts, S_)]; T = [q / hm for q in t]
    for k in range(math.floor(min(T) + 1e-6), math.ceil(max(T) - 1e-6)):
        P, q = _split(R, T, k, k + 1)
        if len(P) >= 3: emit(mat, [a[:3] for a in P], [(a[3], vv(b - k)) for a, b in zip(P, q)], col)


def pic(region, pts, col=WHITE, sub=(0, 0, 1, 1)):
    """Picture quad: pts bottom-left, bottom-right, top-right, top-left as read."""
    mat, (x, y, w, h) = ("LT_Signage", REG[region]) if region in REG else ("LT_Interior", IREG[region]); m = 1.5
    u = lambda a: (x + m + (w - 2 * m) * a) / N; v = lambda b: 1 - (y + h - m - (h - 2 * m) * b) / N
    emit(mat, pts, [(u(sub[0]), v(sub[1])), (u(sub[2]), v(sub[1])), (u(sub[2]), v(sub[3])), (u(sub[0]), v(sub[3]))], col)


GLOW = {"warm": (0, 0), "pink": (1, 0), "white": (2, 0), "amber": (3, 0), "green": (0, 1), "dim": (1, 1)}


def glow_uv(sw):
    """One flat colour: a neon swatch, or i:name for the interior sheet, which the game dims with the windows."""
    if sw.startswith("i:"): a, b = GLOW[sw[2:]]; return "LT_Interior", ((1792 + a * 64 + 32) / N, 1 - (1792 + b * 64 + 32) / N)
    return "LT_Neon", ((SW_I[sw] * 64 + 32) / N, 1 - (SW_Y + 32) / N)


def E(sw, pts, out=None, faces=None, smooth=False, col=WHITE):
    pts = [V(*p) for p in pts]; mat, uv = glow_uv(sw)
    if out is not None and normal(pts) @ V(*out) < 0: pts.reverse()
    emit(mat, pts, [uv] * len(pts), col, faces, smooth)


def glass(pts, out):
    pts = [V(*p) for p in pts]
    if normal(pts) @ V(*out) < 0: pts.reverse()
    emit("LT_Glass", pts, [(0, 0), (1, 0), (1, 1), (0, 1)][:len(pts)], WHITE)


def box(name, c, size, col=WHITE, R=None, skip=""):
    """Box at centre c, columns of R = local axes. skip: any of b t n(-z) s(+z) w(-x) e(+x)."""
    R = np.eye(3) if R is None else np.array(R, float); h = np.array(size, float) / 2; c = V(*c)
    for k, ax, sg in (("e", 0, 1), ("w", 0, -1), ("t", 1, 1), ("b", 1, -1), ("s", 2, 1), ("n", 2, -1)):
        if k in skip: continue
        i, j = (ax + 1) % 3, (ax + 2) % 3; o = R[:, ax] * sg; a, b = R[:, i] * h[i], R[:, j] * h[j]; m = c + o * h[ax]
        Q(name, [m - a - b, m + a - b, m + a + b, m - a + b], col, o, R[:, 0] if k in "tb" else None)


def beam(name, a, b, w, h, col=WHITE, ends=False):
    a, b = V(*a), V(*b); d = unit(b - a); s = unit(np.cross(d, UP if abs(d[1]) < .95 else V(1, 0, 0))); u = np.cross(s, d)
    box(name, (a + b) / 2, (w, h, float(np.linalg.norm(b - a))), col, np.c_[s, u, -d], "" if ends else "ns")


def cyl(name, a, b, r0, r1, n, col=WHITE, cap=True, sw=None):
    """Round bar or cone. sw: a glowing swatch instead of a band."""
    a, b = V(*a), V(*b); w = unit(b - a); u = unit(np.cross(V(1, 0, 0) if abs(w[0]) < .9 else UP, w)); v = np.cross(w, u)
    ring = lambda c, r: [c + r * (math.cos(2 * math.pi * i / n) * u + math.sin(2 * math.pi * i / n) * v) for i in range(n)]; A, C = ring(a, r0), ring(b, r1)
    fs = [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)]
    if sw: E(sw, A + C, faces=fs, smooth=True)
    else:
        mat, y0, y1, hm, wm, _ = BAND[name]; per = 2 * math.pi * max(r0, r1) / wm; L = min(float(np.linalg.norm(b - a)) / hm, 1); ys = (1 - (y1 - 2) / N, 1 - (y1 - 2 - L * (y1 - y0 - 4)) / N)
        emit(mat, A + C, [(abs(2 * (i % n) / n - 1) * per * .5, ys[i // n]) for i in range(2 * n)], col, fs, True)
    if cap and r1 > 1e-4: E(sw, C, w) if sw else Q(name, C, col, w)


def tube(pts, sw, r=.018, n=3, ref=None, closed=False):
    """Bent glass tube along a polyline, rings shared between segments."""
    P = [V(*p) for p in pts]; m = len(P); rings = []
    for i in range(m):
        a, b = (P[i - 1], P[(i + 1) % m]) if closed else (P[max(i - 1, 0)], P[min(i + 1, m - 1)]); d = unit(b - a); k = UP if ref is None else V(*ref)
        if abs(d @ k) > .97: k = V(1, .2, .3)
        u = unit(np.cross(d, k)); v = np.cross(d, u); rings += [P[i] + r * (math.cos(2 * math.pi * j / n) * u + math.sin(2 * math.pi * j / n) * v) for j in range(n)]
    seg = m if closed else m - 1; E(sw, rings, faces=[(i * n + j, i * n + (j + 1) % n, ((i + 1) % m) * n + (j + 1) % n, ((i + 1) % m) * n + j) for i in range(seg) for j in range(n)], smooth=True)


def bulb(p, n, r=.034):
    """Small 12-triangle lamp standing off the surface along n."""
    n = unit(V(*n)); u = unit(np.cross(n, UP if abs(n[1]) < .9 else V(1, 0, 0))); v = np.cross(n, u); p = V(*p); R = lambda k, h: [p + n * h + k * (c * u + s * v) for c, s in ((1, 0), (0, 1), (-1, 0), (0, -1))]
    E("bulb", R(r * .75, 0) + R(r, r * .9) + [p + n * r * 1.9], faces=[(i, (i + 1) % 4, 4 + (i + 1) % 4, 4 + i) for i in range(4)] + [(4 + i, 4 + (i + 1) % 4, 8) for i in range(4)], smooth=True)


class Wall:
    """p0 -> p1 runs left to right as seen from outside. u along the wall, v in world height, d outward."""
    def __init__(s, p0, p1):
        s.o = V(p0[0], 0, p0[1]); d = V(p1[0] - p0[0], 0, p1[1] - p0[1]); s.L = float(np.linalg.norm(d)); s.u = d / s.L; s.n = V(-s.u[2], 0, s.u[0]); s.R = np.c_[s.u, UP, s.n]

    def p(s, u, v, d=0.0):
        return s.o + s.u * u + s.n * d + V(0, v, 0)

    def r(s, u0, u1, v0, v1, d=0.0):
        return [s.p(u0, v0, d), s.p(u1, v0, d), s.p(u1, v1, d), s.p(u0, v1, d)]

    def q(s, name, u0, u1, v0, v1, d=0.0, col=WHITE):
        Q(name, s.r(u0, u1, v0, v1, d), col, s.n)

    def b(s, name, u0, u1, v0, v1, d0, d1, col=WHITE, skip="bn"):
        """Block standing on the wall between depths d0 < d1. skip uses the letters of box()."""
        box(name, s.p((u0 + u1) / 2, (v0 + v1) / 2, (d0 + d1) / 2), (u1 - u0, v1 - v0, d1 - d0), col, s.R, skip)

    def holed(s, name, u0, u1, v0, v1, holes, d=0.0, col=WHITE):
        """Wall sheet with rectangular openings (a0, a1, b0, b1), cut on a grid and merged along each row."""
        ys = sorted({v0, v1, *[y for h in holes for y in h[2:] if v0 < y < v1]})
        for y0, y1 in zip(ys, ys[1:]):
            m = (y0 + y1) / 2; x = u0
            for a0, a1, b0, b1 in sorted(h for h in holes if h[2] < m < h[3]):
                if a0 > x: s.q(name, x, a0, y0, y1, d, col)
                x = max(x, a1)
            if x < u1: s.q(name, x, u1, y0, y1, d, col)

    def reveal(s, name, u0, u1, v0, v1, d0, d1, col=WHITE, sill=True):
        """Inner faces of an opening between the wall plane d1 and the recessed plane d0."""
        for u, o in ((u0, s.u), (u1, -s.u)): Q(name, [s.p(u, v0, d0), s.p(u, v0, d1), s.p(u, v1, d1), s.p(u, v1, d0)], mul(col, .9), o)
        for v, o in ((v1, -UP), (v0, UP))[:2 if sill else 1]: Q(name, [s.p(u0, v, d0), s.p(u1, v, d0), s.p(u1, v, d1), s.p(u0, v, d1)], mul(col, .8), o, s.u)


FRONT, EAST, NORTH = Wall(SW, SE), Wall(SE, NE), Wall(NE, NW)
WEST_A, WEST_B = Wall(NW, W1), Wall(W3, SW)             # auditorium and lobby parts of the parking-lot side
UC = FRONT.L / 2


def P(a, y, d=0.0):
    """Facade frame: a metres east of the centre line, y world height, d metres towards Burnside."""
    return FRONT.p(UC + a, y, d)


def xz(a, d):
    p = P(a, 0, d); return (p[0], p[2])


# ------------------------------------------------------------------------------------------------ markers
MARK = []


def mark(kind, pos, scale, R=None):
    MARK.append((f"{kind}_{len(MARK):03d}", tuple(map(float, pos)), np.eye(3) if R is None else np.array(R, float), tuple(map(float, scale))))


def solid(w, u0, u1, v0, v1, d0, d1, kind="BOX"):
    mark(kind, w.p((u0 + u1) / 2, (v0 + v1) / 2, (d0 + d1) / 2), (u1 - u0, v1 - v0, d1 - d0), w.R)


# ------------------------------------------------------------------------------------------------ Burnside front
A_OUT, A_IN = 4.30, 3.00                                # pylon from its sharp outer corner to the tower edge


def pylon_curve(n=7, grow=0.0):
    """Quarter-round plan shared by pylons and entry columns: [(a, d)] from the outer front corner back to the tower."""
    return [(A_OUT - (A_OUT - A_IN + grow) * math.sin(t), D_TOW + (.92 + grow) * math.cos(t)) for t in np.linspace(0, math.pi / 2, n + 1)]


def along_pylon(s, k):
    """Point and normal on the curved face of side s at arc fraction k, 0 at the outer corner."""
    C = np.array(pylon_curve(24)); L = np.r_[0, np.cumsum(np.hypot(*np.diff(C, axis=0).T))]; f = lambda q: np.array([np.interp(q * L[-1], L, C[:, i]) for i in (0, 1)])
    c, e = f(k), f(min(k + .02, 1)) - f(max(k - .02, 0)); e /= np.hypot(*e); n = np.array([e[1], -e[0]]); n = n if n[1] - n[0] * .2 > 0 else -n
    return c[0] * s, c[1], FRONT.u * (n[0] * s) + FRONT.n * n[1], L[-1]


def build_front():
    part("Building"); w = FRONT
    for s in (-1, 1):
        o = FRONT.u * s; end = UC; lo, hi = sorted((s * A_OUT, s * end)); u0, u1 = UC + lo, UC + hi
        # wing: upper sheet, lower panel set back 6 cm inside a raised corner strip, plinth and coping
        w.q("STUCCO", u0, u1, Y_LOW, Y_WING, 0, SAGE); a, b = (u0 + .55, u1) if s < 0 else (u0, u1 - .55); e = (u0, a) if s < 0 else (b, u1)
        w.q("STUCCO", a, b, F + .12, Y_LOW, -.06, mul(SAGE, .97)); w.q("STUCCO", *e, LOW, Y_LOW, 0, SAGE); w.q("CAST", a, b, LOW, F + .12, -.02, mul(SAGE, .8))
        Q("STUCCO", [w.p(a, Y_LOW, 0), w.p(b, Y_LOW, 0), w.p(b, Y_LOW, -.06), w.p(a, Y_LOW, -.06)], mul(SAGE, .7), -UP, w.u); x = a if s < 0 else b
        Q("STUCCO", [w.p(x, F, 0), w.p(x, Y_LOW, 0), w.p(x, Y_LOW, -.06), w.p(x, F, -.06)], mul(SAGE, .85), -o); Q("CAST", [w.p(a, F + .12, -.06), w.p(b, F + .12, -.06), w.p(b, F + .12, -.02), w.p(a, F + .12, -.02)], mul(SAGE, .9), UP, w.u)
        w.b("METAL", u0 - .04 * (s < 0), u1 + .04 * (s > 0), Y_WING - .10, Y_WING + .06, -.32, .05, BLACK, "")
        # entry column and pylon share one plan; the marquee hides the join
        C = pylon_curve(); K = [(s * x, d) for x, d in C]
        for y0, y1, n in ((LOW, Y_M0 + .05, "STUCCO"), (Y_M1 - .25, Y_PYL, "STUCCO")):
            pts = [P(x, y, d) for y in (y0, y1) for x, d in K]; m = len(K); mat, r0, r1, hm, wm, _ = BAND[n]; h = min((y1 - y0) / hm, 1); arc = np.r_[0, np.cumsum(np.hypot(*np.diff(np.array(K), axis=0).T))] / wm
            fs = [(i, i + 1, m + i + 1, m + i) for i in range(m - 1)]; fs = fs if s < 0 else [f[::-1] for f in fs]
            fs = fs if normal([pts[i] for i in fs[0]]) @ w.n > 0 else [f[::-1] for f in fs]
            emit(mat, pts, [(arc[i % m], 1 - (r1 - 2 - (i // m) * h * (r1 - r0 - 4)) / N) for i in range(2 * m)], CHAR, fs, True)
        Q("STUCCO", [P(s * A_OUT, LOW, -.06), P(s * A_OUT, LOW, .30), P(s * A_OUT, Y_LOW + .1, .30), P(s * A_OUT, Y_LOW + .1, -.06)], mul(CHAR, .9), o)
        for d0, y in ((.30, Y_M1 - .25), (0, Y_WING)):   # outer side of the pylon, over the wing roof
            Q("STUCCO", [P(s * A_OUT, Y_ROOF if d0 == 0 else y, d0), P(s * A_OUT, Y_PYL, d0), P(s * A_OUT, Y_PYL, D_BACK if d0 == 0 else 0), P(s * A_OUT, Y_ROOF if d0 == 0 else y, D_BACK if d0 == 0 else 0)], mul(CHAR, .92), o)
        Q("STUCCO", [P(s * A_OUT, Y_ROOF, D_BACK), P(s * A_IN, Y_ROOF, D_BACK), P(s * A_IN, Y_PYL, D_BACK), P(s * A_OUT, Y_PYL, D_BACK)], mul(CHAR, .8), -w.n)
        Q("METAL", [P(s * A_OUT, Y_PYL, D_BACK), *[P(x, Y_PYL, d) for x, d in K]], VERDE, UP)
        rim = [(s * (A_OUT + .04), D_BACK), (s * (A_OUT + .04), .34)] + [(s * x, d + .04) for x, d in C[1:]]     # verdigris coping
        for (a0, d0), (a1, d1) in zip(rim, rim[1:]): mid = FRONT.u * ((a0 + a1) / 2 - s * A_IN) + FRONT.n * ((d0 + d1) / 2 + 1.6); n = FRONT.u * (d1 - d0) - FRONT.n * (a1 - a0); Q("METAL", [P(a0, Y_PYL - .09, d0), P(a1, Y_PYL - .09, d1), P(a1, Y_PYL + .03, d1), P(a0, Y_PYL + .03, d0)], VERDE, n if n @ mid > 0 else -n)
        canopy(s)
    tower(); recess()


def canopy(s):
    """Flat steel canopy with turnbuckle rods; the east one turns the corner on to 28th."""
    y0, y1, d1 = F + 2.86, F + 3.06, .95; u0, u1 = (UC - 8.35, UC - A_OUT - .30) if s < 0 else (UC + A_OUT + .30, FRONT.L + .95)
    FRONT.b("METAL", u0, u1, y0, y1, 0, d1, BLACK, "n"); FRONT.b("METAL", u0 - .02, u1 + .02, y1 - .03, y1 + .03, d1 - .02, d1 + .03, STEEL, "n")
    rods = np.linspace(u0 + .35, (u1 if s < 0 else FRONT.L) - .35, 3)
    for u in rods: beam("STEEL", FRONT.p(u, y1, d1 - .10), FRONT.p(u, y1 + .95, .02), .03, .03, BLACK); FRONT.b("STEEL", u - .05, u + .05, y1 + .88, y1 + 1.04, 0, .03, BLACK)
    if s > 0:
        EAST.b("METAL", 0, 2.3, y0, y1, 0, d1, BLACK, "nw"); EAST.b("METAL", -d1, 2.32, y1 - .03, y1 + .03, d1 - .02, d1 + .03, STEEL, "n")
        for u in (.7, 1.95): beam("STEEL", EAST.p(u, y1, d1 - .10), EAST.p(u, y1 + .95, .02), .03, .03, BLACK)


def tower():
    """Gold pleated tower, U-shaped in plan and open to the roof behind."""
    y0 = Y_M1 - .25; n = 4; step = A_IN / n
    for s in (-1, 1):
        o = FRONT.u * s
        for i in range(n):                              # saw-tooth pleats; the innermost folds back into the groove behind the blade
            a0, a1 = i * step, (i + 1) * step; d0, d1 = (D_TOW - .30, D_TOW - .02) if i == 0 else (D_TOW - .07, D_TOW)
            Q("STUCCO", [P(s * a0, y0, d0), P(s * a1, y0, d1), P(s * a1, Y_TOW, d1), P(s * a0, Y_TOW, d0)], mul(GOLD, 1 - .10 * (i == 0)), FRONT.n)
            if i < n - 1: Q("STUCCO", [P(s * a1, y0, d1), P(s * a1, y0, D_TOW - .07), P(s * a1, Y_TOW, D_TOW - .07), P(s * a1, Y_TOW, d1)], mul(GOLD, .7), o)
        E_ = np.linspace(D_TOW, D_BACK, 6)
        for d0, d1 in zip(E_, E_[1:]):                  # five flutes on each flank above the pylon
            Q("STUCCO", [P(s * A_IN, Y_PYL - .1, d0), P(s * (A_IN - .07), Y_PYL - .1, d1), P(s * (A_IN - .07), Y_TOW, d1), P(s * A_IN, Y_TOW, d0)], mul(GOLD, .96), o)
            if d1 > D_BACK + .01: Q("STUCCO", [P(s * (A_IN - .07), Y_PYL - .1, d1), P(s * A_IN, Y_PYL - .1, d1), P(s * A_IN, Y_TOW, d1), P(s * (A_IN - .07), Y_TOW, d1)], mul(GOLD, .7), FRONT.n)
        t = A_IN - .30                                  # inner lining, coping and the open rear edge
        Q("STUCCO", [P(s * t, Y_ROOF, D_TOW - .35), P(s * t, Y_ROOF, D_BACK), P(s * t, Y_TOW, D_BACK), P(s * t, Y_TOW, D_TOW - .35)], mul(GOLD, .6), -o)
        Q("STUCCO", [P(s * t, Y_ROOF, D_BACK), P(s * A_IN, Y_ROOF, D_BACK), P(s * A_IN, Y_TOW, D_BACK), P(s * t, Y_TOW, D_BACK)], mul(GOLD, .8), -FRONT.n)
        Q("METAL", [P(s * t, Y_TOW, D_BACK), P(s * A_IN, Y_TOW, D_BACK), P(s * A_IN, Y_TOW, D_TOW), P(s * t, Y_TOW, D_TOW)], mul(GOLD, .8), UP)
    Q("STUCCO", [P(-2.7, Y_ROOF, D_TOW - .35), P(2.7, Y_ROOF, D_TOW - .35), P(2.7, Y_TOW, D_TOW - .35), P(-2.7, Y_TOW, D_TOW - .35)], mul(GOLD, .55), -FRONT.n)
    Q("METAL", [P(-2.7, Y_TOW, D_TOW - .35), P(2.7, Y_TOW, D_TOW - .35), P(2.7, Y_TOW, D_TOW), P(-2.7, Y_TOW, D_TOW)], mul(GOLD, .8), UP)


# ------------------------------------------------------------------------------------------------ entry recess
def leaf(w, u0, u1, d, handle):
    """Glazed aluminium door leaf with a push bar."""
    v0, v1 = F + .02, F + 2.12
    for a, b in ((u0, u0 + .08), (u1 - .08, u1)): w.b("METAL", a, b, v0, v1, d - .05, d, ALU, "btn")
    w.b("METAL", u0 + .08, u1 - .08, v1 - .09, v1, d - .05, d, ALU, "ntew"); w.b("METAL", u0 + .08, u1 - .08, v0, v0 + .26, d - .05, d, ALU, "nbew"); glass(w.r(u0 + .08, u1 - .08, v0 + .26, v1 - .09, d - .03), w.n)
    u = u1 - .13 if handle > 0 else u0 + .13; cyl("METAL", w.p(u, F + .85, d + .05), w.p(u, F + 1.35, d + .05), .016, .016, 5, ALU, False)


def poster_case(w, u, y, which, d=0.0, cap=True):
    """Lit one-sheet in a white metal case."""
    h, v = .37, .55; w.b("METAL", u - h - .07, u + h + .07, y - v - .07, y + v + .07, d, d + .10, IVORY, "n"); pic(which, w.r(u - h, u + h, y - v, y + v, d + .106))
    for a, b in ((u - h - .07, u - h), (u + h, u + h + .07)): w.b("METAL", a, b, y - v - .07, y + v + .07, d + .10, d + .135, IVORY, "nbt")
    for a, b in ((y - v - .07, y - v), (y + v, y + v + .07)): w.b("METAL", u - h - .07, u + h + .07, a, b, d + .10, d + .135, IVORY, "new")
    if cap: w.b("METAL", u - h - .07, u + h + .07, y + v + .10, y + v + .26, d, d + .10, BURG, "n"); pic("SHOWING", w.r(u - h - .05, u + h + .05, y + v + .11, y + v + .25, d + .106))


def recess():
    w = Wall(xz(-A_IN, D_REC), xz(A_IN, D_REC)); c = A_IN; L, Rr = (c - 2.80, c - 1.40), (c + .86, c + 2.66); bx = c - .27; top = Y_M0
    # terrazzo apron and its front edge, side returns, back wall round the two door pairs and the booth window
    Q("TERRAZZO", [P(-4.25, F, D_REC), P(4.25, F, D_REC), P(4.25, F, .28), P(-4.25, F, .28)], WHITE, UP); Q("CAST", [P(-3.3, LOW, .28), P(3.3, LOW, .28), P(3.3, F, .28), P(-3.3, F, .28)], MINT, FRONT.n)
    for s in (-1, 1): Q("STUCCO", [P(s * A_IN, F, D_TOW), P(s * A_IN, F, D_REC), P(s * A_IN, top, D_REC), P(s * A_IN, top, D_TOW)], mul(CHAR if s < 0 else MINT, .95), -FRONT.u * s)
    doors = [(a, b, F, F + 2.62) for a, b in (L, Rr)]; w.holed("TILE", 0, w.L, F, top, doors + [(bx - .74, bx + .74, F + 1.02, F + 2.02)], 0, MINT)
    for a, b, v0, v1 in doors:
        w.reveal("METAL", a, b, v0, v1, -.14, 0, ALU, False); m = (a + b) / 2; leaf(w, a + .03, m - .004, -.06, 1); leaf(w, m + .004, b - .03, -.06, -1)
        w.b("METAL", a, b, F + 2.12, F + 2.20, -.13, -.03, ALU, "new"); glass(w.r(a, b, F + 2.20, v1, -.08), w.n); Q("METAL", [w.p(a, F + .006, -.14), w.p(b, F + .006, -.14), w.p(b, F + .006, .04), w.p(a, F + .006, .04)], GALV, UP)
    pic("HOURS", w.r(L[1] - .36, L[1] - .12, F + 1.42, F + 1.76, -.045)); pic("ADDR", w.r(Rr[0] + .55, Rr[0] + 1.25, F + 2.25, F + 2.57, -.07))
    booth(w, bx)
    wE, wW = Wall(xz(A_IN, D_REC), xz(A_IN, D_TOW)), Wall(xz(-A_IN, D_TOW), xz(-A_IN, D_REC))      # poster cases face each other across the recess
    for q, pair in ((wE, (0, 1)), (wW, (2, 3))): [poster_case(q, u, F + 1.50, f"POSTER{k}") for u, k in zip((.54, 1.58), pair)]
    solid(w, 0, w.L, F, top, -.30, 0); solid(w, bx - .9, bx + .9, F, F + 2.4, 0, .95)


def booth(w, c):
    """Half-octagon ticket booth: burgundy tile with a cream stripe, marble ledge, glass, tiled cap."""
    pl = lambda k: [(c + a * k, b * k) for a, b in ((-.90, 0), (-.90, .42), (-.44, .96), (.44, .96), (.90, .42), (.90, 0))]; mid = V(*w.p(c, 0, .3))

    def ring(name, v0, v1, k0, k1, col, top=False):
        A, B = pl(k0), pl(k1)
        for (a0, b0), (a1, b1), (e0, f0), (e1, f1) in zip(A, A[1:], B, B[1:]): q = [w.p(a0, v0, b0), w.p(a1, v0, b1), w.p(e1, v1, f1), w.p(e0, v1, f0)]; Q(name, q, col, (sum(q) / 4 - mid) * V(1, 0, 1))
        if top: Q(name, [w.p(a, v1, b) for a, b in B], col, UP)
    for v0, v1, col in ((F, F + .10, BLACK), (F + .10, F + .32, TILE_R), (F + .32, F + .43, CREAM), (F + .43, F + .97, TILE_R)): ring("TILE", v0, v1, 1, 1, col)
    Q("CAST", [w.p(a, F + .97, b) for a, b in pl(1.06)], mul(CREAM, .7), -UP); ring("CAST", F + .97, F + 1.03, 1.06, 1.06, CREAM, True)
    ring("TILE", F + 2.02, F + 2.30, 1.03, 1.03, TILE_R, True); ring("METAL", F + 2.00, F + 2.03, 1.05, 1.05, ALU); Q("CAST", [w.p(a, F + 2.02, b) for a, b in pl(1)], CREAM, -UP); G_ = pl(.97)
    for i, ((a0, b0), (a1, b1)) in enumerate(zip(G_, G_[1:])): q = [w.p(a0, F + 1.03, b0), w.p(a1, F + 1.03, b1), w.p(a1, F + 2.0, b1), w.p(a0, F + 2.0, b0)]; glass(q, sum(q) / 4 - mid)
    for a, b in G_[1:-1]: cyl("METAL", w.p(a, F + 1.03, b), w.p(a, F + 2.0, b), .018, .018, 4, ALU, False)
    f = [V(*w.p(a, 0, b)) for a, b in pl(.985)]
    pic("TICKETS", [f[2] + UP * (F + 1.83), f[3] + UP * (F + 1.83), f[3] + UP * (F + 1.98), f[2] + UP * (F + 1.98)], sub=(.08, .05, .92, .95))
    pic("NOTICE", [f[1] * .8 + f[2] * .2 + UP * (F + 1.42), f[1] * .35 + f[2] * .65 + UP * (F + 1.42), f[1] * .35 + f[2] * .65 + UP * (F + 1.80), f[1] * .8 + f[2] * .2 + UP * (F + 1.80)])
    # inside: lamp, shelf, till and the warm back panel
    cyl("", w.p(c, F + 1.90, .45), w.p(c, F + 2.00, .45), .10, .14, 6, cap=False, sw="i:warm"); E("i:warm", [w.p(c + .1 * math.cos(t), F + 1.90, .45 + .1 * math.sin(t)) for t in np.linspace(0, 2 * math.pi, 7)[:-1]], -UP)
    w.b("DOOR", c + .1, c + .42, F + 1.03, F + 1.25, .35, .62, STEEL); w.b("DOOR", c - .45, c - .15, F + 1.03, F + 1.12, .45, .70, CREAM); pic("FRAMES", w.r(c - .72, c + .72, F + 1.03, F + 2.0, -.10), sub=(0, 0, .5, 1))


# ------------------------------------------------------------------------------------------------ marquee
NOSE, HALF, D_NOSE, D_END = .45, 3.95, 2.60, .62        # plan of the two-faced marquee: a wide trapezoid with a blunt nose


def build_marquee():
    part("Signage"); K = [(-HALF, D_END), (-NOSE, D_NOSE), (NOSE, D_NOSE), (HALF, D_END)]; faces = [Wall(xz(*a), xz(*b)) for a, b in zip(K, K[1:])]; fr = .17
    for w, board in ((faces[0], "BOARD_W"), (faces[2], "BOARD_E")):
        for a, b, v0, v1, sk in ((0, w.L, Y_M0, Y_M0 + fr, "new"), (0, w.L, Y_M1 - fr, Y_M1, "new"), (0, fr, Y_M0 + fr, Y_M1 - fr, "nbt"), (w.L - fr, w.L, Y_M0 + fr, Y_M1 - fr, "nbt")): w.b("METAL", a, b, v0, v1, -.08, 0, BURG, sk)
        pic(board, w.r(fr, w.L - fr, Y_M0 + fr, Y_M1 - fr, -.06)); rows = np.linspace(Y_M0 + fr, Y_M1 - fr, 8)
        for y in rows[1:-1]: w.b("METAL", fr, w.L - fr, y - .010, y + .010, -.06, -.035, GALV, "new")      # letter tracks
        e = .045; tube([w.p(e, Y_M0 + e, .035), w.p(w.L - e, Y_M0 + e, .035), w.p(w.L - e, Y_M1 - e, .035), w.p(e, Y_M1 - e, .035)], "red", .016, 4, w.n, True)
        m = .115; nu, nv = round((w.L - 2 * m) / .17), round((Y_M1 - Y_M0 - 2 * m) / .17)
        for i in range(nu + 1):
            for y in (Y_M0 + m, Y_M1 - m): bulb(w.p(m + (w.L - 2 * m) * i / nu, y, 0), w.n)
        for j in range(1, nv):
            for u in (m, w.L - m): bulb(w.p(u, Y_M0 + m + (Y_M1 - Y_M0 - 2 * m) * j / nv, 0), w.n)
    w = faces[1]; w.q("RIB", 0, w.L, Y_M0, Y_M1, 0, BURG)
    for u in (.10, .32, .58, .80): w.b("METAL", u - .035, u + .035, Y_M0, Y_M1 + .08, 0, .05, BURG2, "n")
    for s in (-1, 1):                                   # three fins step back to the wall
        for i in range(3): a0, a1 = sorted((s * (HALF + .29 * i), s * (HALF + .29 * (i + 1) + .02))); FRONT.b("RIB", UC + a0, UC + a1, Y_M0 - .04 + .06 * i, Y_M1 + .30 - .13 * i, 0, .76 - .20 * i, mul(BURG, 1 - .08 * i), "n")
    Q("ROOF", [P(-HALF, Y_M1 - .015, .0), P(HALF, Y_M1 - .015, .0), *[P(a, Y_M1 - .015, d - .02) for a, d in K[::-1]]], mul(BURG, .8), UP); Q("ROOF", [P(-HALF, Y_M1, D_TOW - .3), P(HALF, Y_M1, D_TOW - .3), P(HALF, Y_M1, 0), P(-HALF, Y_M1, 0)], GALV, UP)
    # soffit: ivory panels, red border, white scrolls sweeping from the nose to the doors, two down-lights
    y = Y_M0 + .01; Q("METAL", [P(a, y, d) for a, d in K], IVORY, -UP); Q("METAL", [P(-HALF, y, D_REC), P(HALF, y, D_REC), P(HALF, y, D_END), P(-HALF, y, D_END)], mul(IVORY, .94), -UP)
    y -= .045; tube([P(-3.8, y, .66), P(-.42, y, 2.50), P(.42, y, 2.50), P(3.8, y, .66)], "red", .02, 4); tube([P(-2.9, y, D_REC + .1), P(2.9, y, D_REC + .1)], "red", .016, 4)
    for s in (-1, 1):
        for k in range(3): tube([P(s * (.14 + .13 * k), y, 2.30 - .16 * k), P(s * (.20 + .30 * k), y, .2), P(s * (.28 + .50 * k), y, -2.45 + .12 * k)], "white", .017)
        sp = [(1.30 + (.62 - .085 * t) * math.cos(t), .72 + (.40 - .05 * t) * math.sin(t)) for t in np.linspace(-.6, 6.2, 15)]; tube([P(s * 2.55, y, -2.35), P(s * 2.2, y, -1.0), P(s * 1.95, y, .1)] + [P(s * a, y, d) for a, d in sp], "white", .017)
        tube([P(s * (1.97 + .19 * k + (.46 - .06 * k) * math.sin(t)), y, .02 - .76 * k - .76 * t / math.pi) for k in range(3) for t in np.linspace(0, math.pi, 7)[:-1]], "white", .015)      # leaf edge
        for a, d in ((2.55, .55), (1.1, -2.25)): E("warm", [P(s * a + .09 * math.cos(t), y + .03, d + .09 * math.sin(t)) for t in np.linspace(0, 2 * math.pi, 9)[:-1]], -UP)
    for w in faces: solid(w, 0, w.L, Y_M0, Y_M1, -.35, 0)
    solid(FRONT, UC - A_OUT, UC + A_OUT, Y_M0, Y_M1, D_TOW, .5)


# ------------------------------------------------------------------------------------------------ blade sign
GLYPH = {"L": [[(0, 1), (0, 0), (1, 0)]], "A": [[(0, 0), (0, .72), (.28, 1), (.72, 1), (1, .72), (1, 0)], [(0, .40), (1, .40)]], "U": [[(0, 1), (0, .25), (.25, 0), (.75, 0), (1, .25), (1, 1)]],
         "R": [[(0, 0), (0, 1), (.72, 1), (1, .82), (1, .62), (.72, .46), (0, .46)], [(.45, .46), (1, 0)]], "E": [[(1, 1), (0, 1), (0, 0), (1, 0)], [(0, .52), (.82, .52)]], "H": [[(0, 0), (0, 1)], [(1, 0), (1, 1)], [(0, .5), (1, .5)]],
         "S": [[(1, .84), (.75, 1), (.25, 1), (0, .82), (0, .66), (.25, .53), (.75, .47), (1, .34), (1, .18), (.75, 0), (.25, 0), (0, .16)]], "T": [[(0, 1), (1, 1)], [(.5, 1), (.5, 0)]]}


def offset(path, k):
    """Mitred parallel of a 2D polyline, k to its left."""
    A = np.array(path, float); D = np.diff(A, axis=0); D /= np.linalg.norm(D, axis=1)[:, None]; M = np.c_[-D[:, 1], D[:, 0]]; out = [A[0] + M[0] * k]
    for i in range(1, len(A) - 1): m = unit(M[i - 1] + M[i]); out.append(A[i] + m * k / max(float(m @ M[i]), .45))
    return out + [A[-1] + M[-1] * k]


def build_blade():
    part("Signage"); h = .19; d_in = D_TOW - .05; outer = lambda y: .80 + .80 * (y - Y_B0) / (Y_B1 - Y_B0)
    top = [(outer(Y_B1 - .55), Y_B1 - .55), (outer(Y_B1) - .03, Y_B1 - .28), (outer(Y_B1) - .14, Y_B1 - .09), (outer(Y_B1) - .36, Y_B1), (outer(Y_B1) - .62, Y_B1 - .03), (d_in, Y_B1 - .62)]
    prof = [(d_in, Y_B0 + .05), (outer(Y_B0) - .35, Y_B0), (outer(Y_B0) - .12, Y_B0 + .06), (outer(Y_B0), Y_B0 + .25)] + top
    for s in (-1, 1): Q("METAL", [P(s * h, y, d) for d, y in prof], BURG2, FRONT.u * s, FRONT.n)
    cen = np.mean(prof, 0)
    for (d0, y0), (d1, y1) in zip(prof, prof[1:] + prof[:1]): o = FRONT.n * ((d0 + d1) / 2 - cen[0]) + UP * ((y0 + y1) / 2 - cen[1]); nn = V(0, d0 - d1, 0) + FRONT.n * (y1 - y0); Q("METAL", [P(-h, y0, d0), P(h, y0, d0), P(h, y1, d1), P(-h, y1, d1)], BURG, nn if nn @ o > 0 else -nn)
    for k in range(6): y = Y_B0 + 1.0 + k * 1.5; d = outer(y); box("METAL", P(0, y, d + .005), (2 * h + .05, .05, .05), BURG, FRONT.R, "n")      # seam straps
    for i, (y1, x) in enumerate(((Y_B1 - .85, .26), (Y_B1 - 2.35, .50))): FRONT.b("RIB", UC - .11 + .02 * i, UC + .11 - .02 * i, Y_TOW - .3, y1, d_in - x, d_in - x + .28, IVORY, "b")       # white stepped fin at its back
    # letters: raised white channels with two neon tubes, on both faces
    word = "LAURELHURST"; H = np.linspace(.70, .52, len(word)); gap = (Y_B1 - .72 - Y_B0 - .42 - H.sum()) / (len(word) - 1); y = Y_B1 - .72
    for ch, z in zip(word, H):
        y -= z; W = z * .74; mid = (d_in + outer(y + z / 2)) / 2 + .03; sw = .145 * z / .6
        for s in (-1, 1):
            to = lambda q, a: P(s * a, y + q[1], mid + (q[0] - W / 2) * -s)      # reads left to right from either side
            for n, path in enumerate(GLYPH[ch]):
                C = [(sw / 2 + x * (W - sw), sw / 2 + v * (z - sw)) for x, v in path]
                if n == 0 or ch == "H":                 # square off free ends
                    e0, e1 = unit(np.subtract(C[0], C[1])), unit(np.subtract(C[-1], C[-2])); C[0] = tuple(np.add(C[0], e0 * sw / 2)); C[-1] = tuple(np.add(C[-1], e1 * sw / 2))
                a = h + .055 - .004 * n; L_, R_ = offset(C, sw / 2), offset(C, -sw / 2)
                for i in range(len(C) - 1):
                    Q("METAL", [to(L_[i], a), to(R_[i], a), to(R_[i + 1], a), to(L_[i + 1], a)], IVORY, FRONT.u * s)
                    for E_, g in ((L_, 1), (R_, -1)): m = np.array(E_[i]) + E_[i + 1] - np.array(C[i]) - C[i + 1]; Q("METAL", [to(E_[i], h), to(E_[i + 1], h), to(E_[i + 1], a), to(E_[i], a)], GALV, UP * m[1] + FRONT.n * (m[0] * -s))
                for k in (-.24, .24): tube([to(q, a + .016) for q in offset(C, k * sw)], "orange", .013, 3, FRONT.u)
        y -= gap
    for s in (-1, 1):                                   # green outline, doubled along the leading edge
        edge = lambda k: [P(s * (h + .02), yy + (k if yy < Y_B0 + .3 else -k * .6), d - k) for d, yy in prof[1:-1]]
        tube(edge(.05), "green", .015, 4, FRONT.u); tube([P(s * .06, yy, d + .03) for d, yy in prof[2:-2]], "green", .014, 4, FRONT.u)
        tube([P(s * .13, Y_TOW, d_in - .52), P(s * .13, Y_B1 - 2.4, d_in - .52)], "green", .014, 4); tube([P(s * .13, Y_B1 - 2.3, d_in - .28), P(s * .13, Y_B1 - .9, d_in - .28)], "green", .014, 4)
    mark("BOX", P(0, (Y_B0 + Y_B1) / 2, .25), (2 * h, Y_B1 - Y_B0, 1.9), FRONT.R)


# ------------------------------------------------------------------------------------------------ neon on the tower, pylons and wings
def build_neon():
    part("Neon"); y0 = Y_M1 + .02; top = Y_TOW - .32 - y0
    tips = [(.62, top - .55, .20), (1.16, top - .02, .24), (1.80, top, .27), (2.42, top - .03, .27), (2.62, top - .85, .24)] + [(2.68, v, .19) for v in np.linspace(top - 1.55, .55, 7)]
    for s in (-1, 1):
        for i, (a, v, r) in enumerate(tips):
            e = unit(V(a, v, 0)); p = V(a, v, 0); side = V(e[1], -e[0], 0)          # outward, clockwise of the ray
            if i in (0, 1): side = -side                # the inner pair curls towards the blade
            arc = [p - e * r + (e * math.sin(t) + side * (1 - math.cos(t))) * r for t in np.linspace(0, 2.7 if i else 4.4, 8 if i else 10)]
            base = .80; L = float(np.linalg.norm(p - e * r)); d = lambda q: D_TOW + (.045 if q[0] > .75 else -.20 + .33 * q[0]); at = lambda q: P(s * q[0], y0 + q[1], d(q)); k1, k2 = base + (L - base) * .36, base + (L - base) * .60
            tube([at(e * base), at(e * k1)], "peach", .016, 3, FRONT.n); tube([at(e * k1), at(e * k2)], "blue", .016, 3, FRONT.n); tube([at(e * k2)] + [at(q) for q in arc], "green", .016, 3, FRONT.n)
        for i in range(4):                              # red scalloped cloud at the root of the feathers
            t0 = math.pi / 2 - (i + .15) * .40; c = V(math.cos(t0) * .84, math.sin(t0) * .84, 0); tube([P(s * (c[0] + .26 * math.cos(t)), y0 + max(c[1] + .26 * math.sin(t), .02), D_TOW + .07) for t in np.linspace(t0 + 1.5, t0 - 1.5, 6)], "red", .015, 3, FRONT.n)
        # pylon bands follow the curve, turn the sharp corner and run back along the flank
        C = [(s * x, d) for x, d in pylon_curve(7, .035)]
        for v, c in ((Y_PYL - .17, "green"), (Y_PYL - .28, "green"), (Y_PYL - .43, "yellow"), (Y_PYL - .54, "yellow")): tube([P(s * (A_OUT + .035), v, D_BACK + .1), P(s * (A_OUT + .035), v, .335)] + [P(a, v, d) for a, d in C[1:]], c, .014)
        for v, c in ((Y_WING - .10, "green"), (Y_WING - .22, "green"), (Y_WING - .38, "yellow"), (Y_WING - .49, "yellow")): tube([P(a, v, d) for a, d in C], c, .014)
        for k, c in enumerate(("green", "green", "yellow", "yellow")): x, v = A_OUT + .86 - .13 * k - .06 * (k > 1), Y_WING - .24 - .12 * k - .05 * (k > 1); tube([P(s * (A_OUT + .02), v, .05), P(s * x, v, .05), P(s * x, Y_M1 + .14, .05)], c, .013)
        # script L, drawn on the curved face
        stroke = [(.36, .93), (.30, .84), (.38, .78), (.50, .84), (.52, .94), (.40, 1.0), (.24, .95), (.17, .80), (.22, .60), (.30, .40), (.28, .22), (.16, .10), (.04, .10), (.03, .20), (.14, .23), (.30, .13), (.48, .06), (.64, .08), (.70, .18), (.60, .24)]
        pts, K = [], np.array([stroke[0], *stroke, stroke[-1]])
        for q in range(len(stroke) - 1):                # Catmull-Rom, two steps per control point
            a, b, c, d = K[q:q + 4]; pts += [.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t + (3 * b - a - 3 * c + d) * t ** 3) for t in (0, .5)]
        path = []
        for x, v in pts + [K[-1]]: a, d, n, _ = along_pylon(s, .12 + .76 * (x if s < 0 else .72 - x) / .72); path.append(P(a, Y_WING + .38 + v * 1.30, d) + n * .04)      # reads left to right on both pylons
        tube(path, "pink", .021)


# ------------------------------------------------------------------------------------------------ steel lattice, flanks, roof
def build_lattice():
    """Angle-iron tower that stays the blade, standing in the open back of the gold tower."""
    part("Roof"); c, y0, y1 = -2.15, Y_ROOF, Y_B1 - .55; half = lambda y: 1.15 - .98 * (y - y0) / (y1 - y0); corner = lambda i, y: P(half(y) * (-1, 1, 1, -1)[i], y, c + half(y) * (-1, -1, 1, 1)[i] * .8)
    for i in range(4): beam("STEEL", corner(i, y0), corner(i, y1), .09, .09, BLACK)
    L = [y0 + .2, Y_TOW - 2.0, Y_TOW + .25, Y_TOW + 1.75, Y_TOW + 3.05, y1 - .1]
    for a, b in zip(L, L[1:]):
        for i in range(4): j = (i + 1) % 4; beam("STEEL", corner(i, a), corner(j, b), .05, .05, BLACK); beam("STEEL", corner(j, a), corner(i, b), .05, .05, BLACK)
    for y in L[2:]:
        h = half(y); beam("STEEL", P(-h - .55, y, c - h * .8), P(h + .55, y, c - h * .8), .07, .07, BLACK, True); beam("STEEL", P(-h - .25, y, c + h * .8), P(h + .25, y, c + h * .8), .07, .07, BLACK, True)
        for s in (-1, 1): beam("STEEL", P(s * h, y, c + h * .8), P(s * .1, y, D_TOW - .3), .05, .05, BLACK)
    for s in (-1, 1): beam("STEEL", *[P(s * (half(y) + .52), y, c - half(y) * .8) for y in (L[2], L[5])], .05, .05, BLACK)    # outriggers between the arm tips


def door(w, u, width, base, col, lamp=True, leafs=2):
    """Steel exit door set back in the wall with frame, pulls and a caged lamp."""
    h = width / 2; w.q("DOOR", u - h, u + h, base, base + 2.13, -.22, col); w.reveal("STEEL", u - h, u + h, base, base + 2.13, -.22, 0, mul(col, .8), False)
    Q("CAST", [w.p(u - h, base, -.22), w.p(u + h, base, -.22), w.p(u + h, base, 0), w.p(u - h, base, 0)], GALV, UP); w.b("CAST", u - h - .1, u + h + .1, base - .9, base, 0, .25, GALV, "bn")
    for k in range(leafs): a = u - h + (k + .5) * width / leafs; w.b("METAL", a - .25, a + .25, base + .98, base + 1.05, -.22, -.15, ALU, "n"); w.b("STEEL", u - h + k * width / leafs, u - h + k * width / leafs + .03, base, base + 2.13, -.22, -.19, BLACK, "nbt")
    if lamp: w.b("METAL", u - .14, u + .14, base + 2.34, base + 2.52, 0, .20, BLACK, "nb"); E("warm", [w.p(u - .12, base + 2.34, .03), w.p(u + .12, base + 2.34, .03), w.p(u + .12, base + 2.34, .18), w.p(u - .12, base + 2.34, .18)], -UP); pic("EXIT", w.r(u - .17, u + .17, base + 2.56, base + 2.73, .012))


def window(w, u0, u1, v0, v1, cols, rows, depth=.16):
    """Old multi-light steel sash in a recess, dark and dusty."""
    w.reveal("CAST", u0, u1, v0, v1, -depth, 0, CREAM); pic("WINDOW", w.r(u0, u1, v0, v1, -depth)); w.b("CAST", u0 - .06, u1 + .06, v0 - .08, v0 - .004, -.02, .07, CREAM, "n")
    for i in range(1, cols): u = u0 + (u1 - u0) * i / cols; w.b("METAL", u - .018, u + .018, v0, v1, -depth, -depth + .045, IVORY, "nbt")
    for j in range(1, rows): v = v0 + (v1 - v0) * j / rows; w.b("METAL", u0, u1, v - .018, v + .018, -depth, -depth + .04, IVORY, "new")


def build_flanks():
    part("Building"); g = lambda w, u: dem(*w.p(u, 0, .4)[[0, 2]])
    # --- NE 28th: lobby block in the front's two-tone stucco relief
    w = EAST; ub = float((V(EM[0], 0, EM[1]) - w.o) @ w.u) - 1.9                    # the 1923 auditorium starts here
    w.q("STUCCO", 0, ub, Y_LOW, Y_WING, 0, SAGE); w.q("STUCCO", 0, ub, LOW, Y_LOW, -.05, mul(SAGE, .96)); Q("STUCCO", [w.p(0, Y_LOW, 0), w.p(ub, Y_LOW, 0), w.p(ub, Y_LOW, -.05), w.p(0, Y_LOW, -.05)], mul(SAGE, .7), -UP, w.u)
    w.b("METAL", -.05, ub, Y_WING - .10, Y_WING + .06, -.32, .05, BLACK, ""); w.b("METAL", 7.9, 8.5, Y_WING - .62, Y_WING - .42, 0, .28, IVORY, "n"); E("warm", [w.p(7.95, Y_WING - .625, .05), w.p(8.45, Y_WING - .625, .05), w.p(8.45, Y_WING - .625, .26), w.p(7.95, Y_WING - .625, .26)], -UP)
    # --- the auditorium: brick pilasters, painted panels, terracotta-tiled cornice, arched gable over the old side entrance
    n = 6; step = (w.L - ub) / n; pil = .62; top = Y_AUD; brick = srgb(236, 218, 208)
    for i in range(n + 1): u = min(max(ub + i * step, ub + pil / 2), w.L - pil / 2); w.b("BRICK", u - pil / 2, u + pil / 2, LOW, top - .55, -.05, .14, brick, "bn"); w.b("CAST", u - pil / 2 - .04, u + pil / 2 + .04, top - .62, top - .50, 0, .19, CREAM, "n")
    for i in range(n):
        a, b = ub + i * step + (pil if i == 0 else pil / 2), ub + (i + 1) * step - (pil if i == n - 1 else pil / 2); m = (a + b) / 2; base = g(w, m) + WALK + .03; holes = []
        if i == 0: dr, slim, high = b - .95, (a + .55, a + 1.02, F + 1.25, F + 2.55), (a + .55, a + 2.35, F + 3.75, F + 4.55); holes = [slim, high, (dr - .62, dr + .62, base, base + 2.13)]
        elif i in (2, 4): dr = m; holes = [(dr - .85, dr + .85, base, base + 2.13)]
        w.holed("STUCCO", a, b, base + .35, top - .60, holes, 0, SLATE); w.holed("BRICK", a, b, LOW, base + .35, holes, .02, brick); Q("CAST", [w.p(a, base + .35, 0), w.p(b, base + .35, 0), w.p(b, base + .35, .02), w.p(a, base + .35, .02)], CREAM, UP)
        if i == 0: window(w, *slim, 2, 5); window(w, *high, 5, 1); door(w, dr, 1.24, base, STEEL, leafs=1)
        elif holes: door(w, dr, 1.70, base, BURG2)
        if i in (1, 3, 5) or i in (2, 4):               # ornamental brick panel: a soldier frame with tile lozenges
            p0, p1, q0, q1 = a + .55, b - .55, F + 3.35, F + 4.85
            for c0, c1, e0, e1 in ((p0, p1, q0, q0 + .16), (p0, p1, q1 - .16, q1), (p0, p0 + .16, q0 + .16, q1 - .16), (p1 - .16, p1, q0 + .16, q1 - .16)): w.b("BRICK", c0, c1, e0, e1, 0, .05, brick, "n")
            for k in range(3): u = p0 + (p1 - p0) * (k + 1) / 4; v = (q0 + q1) / 2; r = .26; Q("TERRA", [w.p(u - r, v, .03), w.p(u, v - r, .03), w.p(u + r, v, .03), w.p(u, v + r, .03)], srgb(206, 150, 110), w.n)
    w.q("BRICK", ub, w.L, top - .60, top - .24, .03, brick); w.q("TERRA", ub, w.L, top - .24, top - .02, .05, VERDE); w.b("CAST", ub - .02, w.L + .06, top - .06, top + .06, -.34, .16, CREAM, "")
    u0, u1 = ub + .62, ub + 5.12; m, r = (u0 + u1) / 2, (u1 - u0) / 2; A = [(m - r * math.cos(t), top + .05 + .30 + 2.15 * math.sin(t) ** .95) for t in np.linspace(0, math.pi, 15)]; base = [(u0, top + .05), (u1, top + .05)]
    Q("STUCCO", [w.p(u, v, .05) for u, v in base + A[::-1]], SLATE, w.n); Q("BRICK", [w.p(u, v, -.30) for u, v in base + A[::-1]], mul(brick, .8), -w.n)
    for (a0, b0), (a1, b1) in zip(A, A[1:]): o = w.u * ((a0 + a1) / 2 - m) + UP * ((b0 + b1) / 2 - top); Q("TERRA", [w.p(a0, b0, .12), w.p(a1, b1, .12), w.p(a1, b1, -.36), w.p(a0, b0, -.36)], srgb(190, 120, 84), o, w.n); Q("CAST", [w.p(a0, b0 - .12, .10), w.p(a1, b1 - .12, .10), w.p(a1, b1, .12), w.p(a0, b0, .12)], CREAM, w.n)
    for u, o in ((u0, -w.u), (u1, w.u)): Q("STUCCO", [w.p(u, top, .05), w.p(u, top, -.30), w.p(u, top + .36, -.30), w.p(u, top + .36, .05)], SLATE, o)
    # --- parking-lot side: painted block with a brick belt; the survey steps the lobby part 64 cm further out
    exits = [(u, g(WEST_A, u) + .13) for u in (12.55, 27.25)]
    for w, ytop in ((WEST_A, top), (WEST_B, Y_WING)):
        holes = [(u - .85, u + .85, b, b + 2.13) for u, b in exits] if w is WEST_A else []
        w.holed("CMU", 0, w.L, F - .2, ytop, holes, 0, mul(SLATE, .92)); w.holed("CAST", 0, w.L, LOW, F - .2, holes, .04, mul(SLATE, .7)); Q("CAST", [w.p(0, F - .2, 0), w.p(w.L, F - .2, 0), w.p(w.L, F - .2, .04), w.p(0, F - .2, .04)], SLATE, UP, w.u); w.b("METAL", -.04 if w is WEST_A else -.02, w.L + .04, ytop - .096, ytop + .066, -.32, .05, BLACK, "")
    j = Wall(W1, W3); j.q("CMU", 0, j.L, LOW, Y_WING, 0, SLATE); i = WEST_A
    i.q("BRICK", 0, i.L, top - .62, top - .10, .02, brick)
    for k in range(8): u = .31 + (i.L - .62) * k / 7; i.b("BRICK", u - .31, u + .31, LOW, top - .62, -.05, .12, brick, "bn")
    for u, b in exits: door(i, u, 1.70, b, BURG2)
    for u in (2.4, 7.3, 17.1, 22.0, 31.8): pic("PARKING", i.r(u - .15, u + .15, F + 1.2, F + 1.62, .02)); i.b("STEEL", u + 1.1, u + 1.2, F - .3, top - .2, 0, .10, mul(SLATE, .8), "bn")
    pic("PARKING", WEST_B.r(6.2, 6.62, F + 1.5, F + 2.08, .02))
    # --- NE Couch: brick rear with the stage door, a roll-up, high louvres and the roof ladder
    w = NORTH; dock = (11.2, 13.8, g(w, 12.5) + WALK, g(w, 12.5) + WALK + 2.7); sd = 4.2; b0 = g(w, sd) + WALK + .03; lou = [(u - .6, u + .6, F + 3.9, F + 4.8) for u in (3.2, 9.0, 14.9)]
    w.holed("BRICK", 0, w.L, LOW, top - .3, [dock, (sd - .85, sd + .85, b0, b0 + 2.13)] + lou, 0, brick); w.q("TERRA", 0, w.L, top - .30, top - .04, .03, VERDE); w.b("CAST", -.06, w.L + .06, top - .06, top + .06, -.34, .12, CREAM, "")
    door(w, sd, 1.70, b0, BURG2); w.reveal("STEEL", *dock, -.2, 0, STEEL); w.q("LOUVER", *dock, -.2, GALV); w.b("STEEL", dock[0] - .1, dock[1] + .1, dock[3], dock[3] + .28, 0, .26, STEEL, "n")
    for q in lou: w.reveal("CAST", *q, -.12, 0, CREAM); pic("GRILLE", w.r(*q, -.12))
    for s in (-.22, .22): beam("STEEL", w.p(16.9 + s, F + 2.4, .22), w.p(16.9 + s, top + .9, .22), .05, .05, BLACK)
    for k in range(16): cyl("STEEL", w.p(16.68, F + 2.5 + .30 * k, .22), w.p(17.12, F + 2.5 + .30 * k, .22), .014, .014, 3, BLACK, False)
    for w in (EAST, NORTH, WEST_A, WEST_B): solid(w, 0, w.L, LOW, Y_AUD if w in (NORTH, WEST_A) else Y_WING, -.35, 0)


def build_roof():
    part("Roof"); zb = -1390.35                         # party parapet between lobby and auditorium
    xw, xe = SW[0] + .3, SE[0] - .3; y = Y_ROOF; z0 = SW[1]
    hole = [(xw, P(-A_IN, 0, 0)[0]), (P(A_IN, 0, 0)[0], xe)]
    for a, b in hole: Q("ROOF", [(a, y, z0 - .3), (b, y, z0 - .3), (b, y, z0 + D_BACK), (a, y, z0 + D_BACK)], WHITE, UP)
    Q("ROOF", [(hole[0][1], y, z0 + D_TOW), (hole[1][0], y, z0 + D_TOW), (hole[1][0], y, z0 + D_BACK), (hole[0][1], y, z0 + D_BACK)], mul(WHITE, .7), UP)
    Q("ROOF", [(xw, y, z0 + D_BACK), (xe, y, z0 + D_BACK), (xe, y, zb), (xw, y, zb)], WHITE, UP)
    for p0, p1, yt in ((SW, SE, Y_WING), (SE, (SE[0], zb), Y_WING), ((SW[0], zb), SW, Y_WING)):      # parapet backs
        w = Wall(p0, p1)
        for a, b in (((0, UC - A_OUT), (UC + A_OUT, w.L)) if p0 is SW else ((0, w.L),)): Q("STUCCO", w.r(a, b, y, yt - .09, -.32), IVORY, -w.n)
    X0, X1, Z0, Z1 = NW[0] + .32, NE[0] - .32, NW[1] + .32, zb; yb = Y_AUD - .35; a0, a1, b0, b1 = -1189.9, -1181.1, -1418.5, -1395.0; yc = Y_CROWN - .06
    Q("STUCCO", [(X0 - .3, y, Z1), (X1 + .3, y, Z1), (X1 + .3, Y_AUD, Z1), (X0 - .3, Y_AUD, Z1)], IVORY, (0, 0, 1)); box("CAST", ((X0 + X1) / 2, Y_AUD, Z1 - .15), (X1 - X0 + .7, .12, .36), CREAM, skip="b")
    for q, o in (([(X0, yb, Z0), (X0, yb, Z1 - .3), (a0, yc, b1), (a0, yc, b0)], (-1, 2, 0)), ([(X1, yb, Z0), (X1, yb, Z1 - .3), (a1, yc, b1), (a1, yc, b0)], (1, 2, 0)), ([(X0, yb, Z0), (X1, yb, Z0), (a1, yc, b0), (a0, yc, b0)], (0, 2, -1)), ([(X0, yb, Z1 - .3), (X1, yb, Z1 - .3), (a1, yc, b1), (a0, yc, b1)], (0, 2, 1))): Q("ROOF", q, srgb(176, 178, 184), o)
    box("ROOF", ((a0 + a1) / 2, yc, (b0 + b1) / 2), (a1 - a0, .12, b1 - b0), WHITE, skip="b")
    for w in (EAST, NORTH, WEST_A): Q("STUCCO", w.r(0 if w is not EAST else w.L - 37.0, w.L, yb - .05, Y_AUD, -.33), IVORY, -w.n)
    # plant off the ortho: two package units on stands at the south end of the crown, kitchen units, hatch, fans, duct
    for x, z, sx, sy, sz, base in ((-1188.6, -1396.3, 2.3, 1.25, 2.0, yc + .32), (-1183.3, -1396.2, 2.2, 1.25, 2.0, yc + .32), (-1187.9, -1382.9, 2.5, 1.15, 1.7, y + .25), (-1182.3, -1382.8, 1.5, 1.0, 1.5, y + .25)): rtu(x, base, z, sx, sy, sz)
    box("METAL", (-1189.0, y + .2, -1388.4), (1.3, .4, 1.4), IVORY, skip="b"); box("METAL", (-1185.6, Y_AUD + .35, -1392.9), (.5, .5, 1.9), GALV, skip="b")
    for x, z, h in ((-1191.0, -1379.2, .9), (-1179.3, -1379.0, .9), (-1190.3, -1385.3, 1.1), (-1184.6, -1386.6, 1.3)): cyl("METAL", (x, y, z), (x, y + h, z), .16, .16, 8, GALV, False); cyl("METAL", (x, y + h, z), (x, y + h + .22, z), .28, .20, 8, GALV)
    for x, z in ((-1187.6, -1416.2), (-1183.7, -1406.9)): cyl("METAL", (x, yc, z), (x, yc + .5, z), .22, .22, 8, GALV, False); cyl("METAL", (x, yc + .5, z), (x, yc + .66, z), .34, .12, 8, GALV)
    beam("METAL", (-1189.2, y + .35, -1382.0), (-1191.6, y + .35, -1382.0), .5, .45, GALV, True); beam("STEEL", (-1191.8, y + .12, -1378.0), (-1191.8, y + .12, -1388.5), .06, .06, GALV); beam("STEEL", (-1191.8, y + .12, -1382.9), (-1189.2, y + .12, -1382.9), .06, .06, GALV)
    mark("FLOOR", ((xw + xe) / 2, y - .15, (z0 + zb) / 2), (xe - xw, .30, z0 - zb)); mark("BOX", ((a0 + a1) / 2, yc - .75, (b0 + b1) / 2), (a1 - a0, 1.5, b1 - b0)); mark("FLOOR", ((X0 + X1) / 2, yb - .15, (Z0 + Z1) / 2), (X1 - X0, .30, Z1 - Z0)); mark("FLOOR", ((a0 + a1) / 2, yc - .09, (b0 + b1) / 2), (a1 - a0, .30, b1 - b0))


def rtu(x, y, z, sx, sy, sz):
    """Package air handler: curb, ribbed cabinet, louvred ends, hood and two fan rings."""
    box("STEEL", (x, y - .15, z), (sx - .1, .5, sz - .1), GALV, skip="bt"); box("RIB", (x, y + sy / 2, z), (sx, sy, sz), srgb(198, 200, 198), skip="b")
    for s in (-1, 1): w = Wall((x - s * sx * .4, z + s * (sz / 2)), (x + s * sx * .4, z + s * (sz / 2))); w.b("METAL", 0, w.L, y + .18, y + sy - .18, 0, .03, GALV, "n"); pic("GRILLE", w.r(.05, w.L - .05, y + .22, y + sy - .22, .036))
    for k in (-.26, .26): c = (x + sx * k, y + sy, z); cyl("STEEL", c, (c[0], y + sy + .12, z), sx * .19, sx * .19, 10, STEEL, True)
    mark("BOX", (x, y + sy / 2, z), (sx, sy, sz))


# ------------------------------------------------------------------------------------------------ lobby
Y_CEIL = F + 3.05


def build_lobby():
    part("Interior"); a0, a1, d0, d1 = -4.7, 5.5, -13.4, D_REC - .16; Pl = lambda a, y, d: P(a, F + y, d)
    Q("CARPET", [Pl(a0, .002, d0), Pl(a1, .002, d0), Pl(a1, .002, d1 + .1), Pl(a0, .002, d1 + .1)], WHITE, UP); Q("CEIL", [Pl(a0, 3.05, d0), Pl(a1, 3.05, d0), Pl(a1, 3.05, d1), Pl(a0, 3.05, d1)], WHITE, -UP)
    wW, wN, wE = Wall(xz(a0, d1), xz(a0, d0)), Wall(xz(a0, d0), xz(a1, d0)), Wall(xz(a1, d0), xz(a1, d1))         # u runs left to right from inside
    sand = srgb(226, 196, 142)
    for w in (wW, wE): w.q("PLASTER", 0, w.L, F, Y_CEIL, 0, sand)
    pic("HALL", wN.r(0, wN.L, F, Y_CEIL, 0))
    for w, L in ((wW, wW.L), (wE, wE.L)): w.b("WOOD", 0, L, Y_CEIL - .42, Y_CEIL - .30, 0, .32, CREAM, "n"); E("i:pink", [w.p(0, Y_CEIL - .29, .02), w.p(L, Y_CEIL - .29, .02), w.p(L, Y_CEIL - .29, .30), w.p(0, Y_CEIL - .29, .30)], UP); E("i:pink", w.r(0, L, Y_CEIL - .29, Y_CEIL, .004), w.n)
    # --- pizza and tap counter down the west side, lit one-sheets under a steel top
    x, dA, dB = -2.35, -4.4, -11.2; f = Wall(xz(x, dA), xz(x, dB)); L = f.L
    pic("CFRONT", f.r(.1, L - .1, F + .16, F + .92, 0)); f.b("CHROME", 0, L, F, F + .16, -.7, -.03, BLACK, "nb"); f.b("CHROME", -.05, L + .05, F + .98, F + 1.04, -.72, .14, ALU, "n"); f.b("WOOD", 0, L, F + .90, F + .98, -.7, .03, BURG2, "n")
    for u in np.linspace(.1, L - .1, 6): f.b("CHROME", u - .03, u + .03, F + .16, F + .90, 0, .025, ALU, "nbt")
    for s, u in ((-1, 0), (1, L)): Q("WOOD", [f.p(u, F + .16, -.7), f.p(u, F + .16, 0), f.p(u, F + .90, 0), f.p(u, F + .90, -.7)], BURG, f.u * s)
    pic("BACK", wW.r(wW.L / 2 - 4.0, wW.L / 2 + 3.6, F, F + 2.05, .02)); pic("MENU", wW.r(wW.L / 2 - 2.6, wW.L / 2 + 1.6, F + 1.62, F + 2.60, .12)); wW.b("WOOD", wW.L / 2 - 2.66, wW.L / 2 + 1.66, F + 1.56, F + 2.66, 0, .11, STEEL, "n")
    for k in range(6):                                  # beer taps
        u = L * .30 + .11 * k; cyl("CHROME", f.p(u, F + 1.30, -.34), f.p(u, F + 1.50, -.30), .012, .022, 4, [BURG, GOLD, VERDE][k % 3])
    f.b("CHROME", L * .30 - .08, L * .30 + .63, F + 1.22, F + 1.32, -.42, -.30, ALU, ""); [f.b("CHROME", L * .30 + q - .03, L * .30 + q + .03, F + 1.04, F + 1.22, -.39, -.33, ALU, "bt") for q in (0, .55)]
    c = L * .62; f.b("CHROME", c - .8, c + .8, F + 1.04, F + 1.10, -.60, -.05, ALU, "nb"); f.b("CHROME", c - .8, c + .8, F + 1.48, F + 1.52, -.60, -.05, ALU, ""); glass(f.r(c - .8, c + .8, F + 1.10, F + 1.48, -.06), f.n)     # pizza case
    for k in (-.5, 0, .5): Q("CHROME", [f.p(c + k - .22, F + 1.105, -.5), f.p(c + k + .22, F + 1.105, -.5), f.p(c + k + .22, F + 1.105, -.1), f.p(c + k - .22, F + 1.105, -.1)], ALU, UP); pic("PIZZA", [f.p(c + k - .2, F + 1.115, -.12), f.p(c + k + .2, F + 1.115, -.12), f.p(c + k + .2, F + 1.115, -.48), f.p(c + k - .2, F + 1.115, -.48)])
    u = L * .86; f.b("CHROME", u - .36, u + .36, F + 1.04, F + 1.20, -.62, -.05, BURG, "nb"); f.b("CHROME", u - .36, u + .36, F + 1.78, F + 1.96, -.62, -.05, BURG, ""); glass(f.r(u - .36, u + .36, F + 1.20, F + 1.78, -.06), f.n); f.b("VINYL", u - .32, u + .32, F + 1.20, F + 1.48, -.58, -.10, srgb(250, 226, 150), "nb"); E("i:warm", [f.p(u - .3, F + 1.775, -.55), f.p(u + .3, F + 1.775, -.55), f.p(u + .3, F + 1.775, -.1), f.p(u - .3, F + 1.775, -.1)], -UP)   # popcorn
    for u in np.linspace(.8, L - .8, 4): q = f.p(u, 0, -.25); cyl("CHROME", q + UP * (F + 2.32), q + UP * Y_CEIL, .008, .008, 3, BLACK, False); cyl("", q + UP * (F + 2.12), q + UP * (F + 2.32), .075, .03, 6, cap=False, sw="i:amber")
    # --- booths on the east wall under framed sheets and a round-cornered mirror
    for k in range(4):
        d = -4.3 - 2.15 * k; c = lambda a, y, e: Pl(a, y, d + e)
        for s in (-1, 1): box("VINYL", c(4.85, .23, s * .72), (1.25, .46, .48), BURG, FRONT.R, "b"); box("VINYL", c(4.85, .72, s * .93), (1.27, .78, .12), mul(BURG, 1.1), FRONT.R, "b")
        box("WOOD", c(4.80, .745, 0), (1.15, .045, .72), srgb(206, 148, 82), FRONT.R); box("CHROME", c(4.80, .36, 0), (.08, .72, .08), ALU, FRONT.R, "bt")
    o = wE.L; pic("FRAMES", wE.r(.4, 5.0, F + 1.30, F + 2.35, .03)); pic("MIRROR", wE.r(o - 4.2, o - 1.4, F + 1.22, F + 2.42, .03))
    for a, d in ((-1.35, -4.6), (-1.35, -6.4), (-1.35, -8.2)):                        # rope stanchions
        cyl("CHROME", Pl(a, 0, d), Pl(a, .04, d), .16, .14, 8, BLACK); cyl("CHROME", Pl(a, .04, d), Pl(a, .98, d), .025, .025, 5, BLACK)
    beam("VINYL", Pl(-1.35, .92, -4.6), Pl(-1.35, .92, -8.2), .012, .05, srgb(50, 64, 110)); c = Pl(1.2, 2.55, -6.5); cyl("CHROME", c + UP * .2, Pl(1.2, 3.05, -6.5), .008, .008, 3, BLACK, False)
    R = [[c + .22 * V(math.sin(p) * math.cos(t), math.cos(p), math.sin(p) * math.sin(t)) for t in np.linspace(0, 2 * math.pi, 9)[:-1]] for p in np.linspace(.15, math.pi - .15, 6)]       # mirror ball
    for A, B in zip(R, R[1:]): [Q("CHROME", [A[i], A[(i + 1) % 8], B[(i + 1) % 8], B[i]], mul(WHITE, .7 + .5 * (i % 2)), A[i] + B[(i + 1) % 8] - 2 * c) for i in range(8)]
    for a in (-.6, 1.6, 3.6):
        for d in (-4.0, -7.2, -10.4): E("i:white", [Pl(a + .10 * math.cos(t), 3.044, d + .10 * math.sin(t)) for t in np.linspace(0, 2 * math.pi, 7)[:-1]], -UP)
    mark("FLOOR", P((a0 + a1) / 2, F - .15, (d0 + .3) / 2), (a1 - a0, .30, .3 - d0), FRONT.R)


# ------------------------------------------------------------------------------------------------ sidewalk
def drape(name, pts, col=WHITE, lift=WALK):
    Q(name, [(x, dem(x, z) + lift, z) for x, z in pts], col, UP)


def build_site():
    part("Sidewalk"); x0, zn = SW[0] - .6, NE[1]; C = srgb(232, 228, 220); arc = [(X_KERB - R_KERB + R_KERB * math.sin(t), Z_KERB - R_KERB + R_KERB * math.cos(t)) for t in np.linspace(0, math.pi / 2, 7)]; zf = SW[1] - .02; xf = SE[0] - .02
    xs = np.linspace(x0, arc[0][0], 7)
    for a, b in zip(xs, xs[1:]): drape("WALK", [(a, zf), (a, Z_KERB), (b, Z_KERB), (b, zf)], C)
    for (a, b), (c, d) in zip(arc, arc[1:]): drape("WALK", [(xf, zf), (a, b), (c, d)], C)
    drape("WALK", [(xf, zf), (arc[0][0], Z_KERB), (arc[0][0], zf)], C) if arc[0][0] < xf else drape("WALK", [(xf, zf), (arc[0][0], zf), (arc[0][0], Z_KERB)], C)
    zs = np.linspace(arc[-1][1], zn, 9); drape("WALK", [(xf, zf), arc[-1], (xf, arc[-1][1])], C)
    for a, b in zip(zs, zs[1:]): drape("WALK", [(xf, a), (X_KERB, a), (X_KERB, b), (xf, b)], C)
    line = [(x, Z_KERB) for x in xs] + arc[1:] + [(X_KERB, z) for z in zs[1:]]
    for k, ((ax, az), (bx, bz)) in enumerate(zip(line, line[1:])):
        o = V(-(bz - az), 0, bx - ax); ya, yb = dem(ax, az) + WALK, dem(bx, bz) + WALK; col = KERB_Y if k < len(xs) - 1 else C; Q("CAST", [(ax, ya - .5, az), (bx, yb - .5, bz), (bx, yb, bz), (ax, ya, az)], mul(col, .9), o)
        q = unit(o) * -.16; Q("CAST", [(ax, ya + .004, az), (bx, yb + .004, bz), (bx + q[0], yb + .004, bz + q[2]), (ax + q[0], ya + .004, az + q[2])], col, UP, (bx - ax, 0, bz - az))
    g = lambda x, z: dem(x, z) + WALK
    for t in (.32, 1.22):                               # tactile pads on the two corner ramps
        c = V(X_KERB - R_KERB + (R_KERB - .62) * math.sin(t), 0, Z_KERB - R_KERB + (R_KERB - .62) * math.cos(t)); r, s = V(math.sin(t), 0, math.cos(t)), V(math.cos(t), 0, -math.sin(t)); P_ = [c + s * a + r * b for a, b in ((-.6, -.3), (.6, -.3), (.6, .3), (-.6, .3))]; Q("METAL", [(p[0], g(p[0], p[2]) + .012, p[2]) for p in P_], SAFETY, UP)
        for a in np.linspace(-.5, .5, 6):
            for b in (-.18, 0, .18): p = c + s * a + r * b; y = g(p[0], p[2]) + .012; R = [V(p[0] + .03 * i, y, p[2] + .03 * j) for i, j in ((-1, -1), (-1, 1), (1, 1), (1, -1))]; emit("LT_Trim", R + [V(p[0], y + .018, p[2])], [(.1, .9)] * 5, SAFETY, [(0, 1, 4), (1, 2, 4), (2, 3, 4), (3, 0, 4)], True)
    for x, z, along in ((-1192.3, -1370.5, 1), (-1189.0, -1370.5, 1), (-1185.6, -1370.5, 1), (-1181.4, -1370.5, 1), (-1172.7, -1379.5, 0), (-1172.7, -1383.2, 0)):       # blue staple racks along the kerb
        y = g(x, z); e = V(1, 0, 0) if along else V(0, 0, 1); q = [V(x, y, z) + e * a + UP * b for a, b in ((-.36, -.05), (-.36, .72), (-.24, .86), (.24, .86), (.36, .72), (.36, -.05))]
        for a, b in zip(q, q[1:]): cyl("METAL", a, b, .027, .027, 5, RACK, False)
        mark("PROP", (x, y + .43, z), (.80, .88, .08) if along else (.08, .88, .80))
    for i, (reg, c) in enumerate((("NEWS_A", srgb(36, 92, 170)), ("NEWS_B", srgb(40, 42, 44)))):
        x, z = -1177.3 + .58 * i, -1370.55; y = g(x, z); box("METAL", (x, y + .52, z), (.50, 1.04, .46), c, skip="b"); pic(reg, [(x - .22, y + .42, z + .236), (x + .22, y + .42, z + .236), (x + .22, y + .96, z + .236), (x - .22, y + .96, z + .236)]); mark("PROP", (x, y + .52, z), (.50, 1.04, .46))
    for x0_, x1_, z0_, z1_ in ((x0, arc[0][0], zf, Z_KERB), (arc[0][0], X_KERB - .8, zf, Z_KERB - .8), (xf, X_KERB, zn, zf)):       # slabs tilted on to the DEM under them
        xm, zm = (x0_ + x1_) / 2, (z0_ + z1_) / 2; ex = V(x1_ - x0_, g(x1_, zm) - g(x0_, zm), 0); ez = V(0, g(xm, z1_) - g(xm, z0_), z1_ - z0_); up = unit(np.cross(ez, ex)); X = unit(ex); Z = np.cross(X, up); mark("FLOOR", V(xm, g(xm, zm), zm) - up * .15, (np.linalg.norm(ex), .30, np.linalg.norm(ez)), np.c_[X, up, Z])


def colliders():
    """Solids not already marked where they are built."""
    for s in (-1, 1):
        a, b = sorted((s * A_OUT, s * UC)); solid(FRONT, UC + a, UC + b, LOW, Y_WING, -.35, 0); a, b = sorted((s * A_IN, s * A_OUT)); solid(FRONT, UC + a, UC + b, LOW, Y_M0, D_REC, .22); solid(FRONT, UC + a, UC + b, Y_M0, Y_PYL, D_BACK, .25)
        a, b = sorted((s * (A_IN - .3), s * A_IN)); solid(FRONT, UC + a, UC + b, Y_ROOF, Y_TOW, D_BACK, D_TOW); u = (UC - 8.35, UC - A_OUT - .30) if s < 0 else (UC + A_OUT + .30, FRONT.L + .95); solid(FRONT, *u, F + 2.86, F + 3.06, 0, .95)
    solid(FRONT, UC - A_IN, UC + A_IN, Y_M1, Y_TOW, D_TOW - .35, D_TOW); solid(EAST, 0, 2.3, F + 2.86, F + 3.06, 0, .95)
    mark("FLOOR", P(0, F - .15, (D_REC + .28) / 2), (8.5, .30, .28 - D_REC), FRONT.R)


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


FONTS = {"gothic": ["DIN Condensed Bold.ttf", "Arial Narrow Bold.ttf", "DejaVuSansCondensed-Bold.ttf", "ARIALNB.TTF"], "sans": ["Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"], "deco": ["Futura.ttc", "Arial Black.ttf", "DejaVuSans-Bold.ttf", "ariblk.ttf"],
         "serif": ["Georgia Bold.ttf", "DejaVuSerif-Bold.ttf", "georgiab.ttf"], "chalk": ["Chalkduster.ttf", "Comic Sans MS Bold.ttf", "DejaVuSans-Bold.ttf", "comicbd.ttf"]}
_FONT = {}


def font(k):
    if k not in _FONT: _FONT[k] = Font(FONTS[k], 2 if k == "deco" else 0)
    return _FONT[k]


class Canvas:
    """Albedo, emission, height and roughness of one sheet; drawing is local to the region chosen with use()."""
    def __init__(s, regions):
        s.reg = regions; s.a, s.e = np.full((N, N, 3), .5), np.zeros((N, N, 3)); s.h, s.r, s.m = np.full((N, N), .5), np.full((N, N), .5), np.zeros((N, N))

    def use(s, name):
        x, y, w, h = s.reg[name]; k = (slice(y, y + h), slice(x, x + w)); s.A, s.M, s.H, s.R = s.a[k], s.e[k], s.h[k], s.r[k]; s.w, s.ht = w, h; return s

    def paint(s, m, col, em=0.0, h=None):
        c = np.array(col, float) / 255; k = np.asarray(m, float)[..., None]; s.A[:] = s.A * (1 - k) + c * k; s.M[:] = s.M * (1 - k) + c * em * k
        if h is not None: s.H[:] = s.H * (1 - k[..., 0]) + h * k[..., 0]

    def rect(s, x, y, w, h, col, em=0.0, z=None):
        k = (slice(max(0, int(y)), max(0, int(y + h))), slice(max(0, int(x)), max(0, int(x + w)))); c = np.array(col, float) / 255; s.A[k] = c; s.M[k] = c * em
        if z is not None: s.H[k] = z

    def disc(s, x, y, rx, ry=None):
        yy, xx = np.mgrid[0:s.ht, 0:s.w] + .5; ry = ry or rx; return np.clip((1 - np.hypot((xx - x) / rx, (yy - y) / ry)) * min(rx, ry) + .5, 0, 1)

    def line(s, x0, y0, x1, y1, w, col, em=0.0):
        d = unit(V(x1 - x0, y1 - y0)) * w / 2; s.paint(fill((s.ht, s.w), [[(x0 - d[1], y0 + d[0]), (x1 - d[1], y1 + d[0]), (x1 + d[1], y1 - d[0]), (x0 + d[1], y0 - d[0])]], 2), col, em)

    def text(s, f, body, x, y, w, h, track=0.0, align="fit"):
        """Mask of a string, cap height h. fit: shrink to w and centre; left: start at x; fill: stretch to the box."""
        O = font(f).outline(body, track); A = np.concatenate(O); lo, hi = A.min(0), A.max(0); cap = np.concatenate(font(f).outline("H"))[:, 1].max(); k = h / cap; kx = k
        if align == "fill": kx = w / (hi[0] - lo[0])
        elif (hi[0] - lo[0]) * k > w: kx = w / (hi[0] - lo[0]); k = max(kx, k * .8) if align == "left" else kx
        x0 = x + (w - (hi[0] - lo[0]) * kx) / 2 if align == "fit" else x; yb = y + h / 2 + cap * k / 2
        return fill((s.ht, s.w), [np.c_[x0 + (p[:, 0] - lo[0]) * kx, yb - p[:, 1] * k] for p in O])


def rgb(*c):
    return np.array(c, float) / 255


# ------------------------------------------------------------------------------------------------ tiling bands
def courses(h, w, rows, cols, off=.5, j=3.0, seed=0):
    """Running bond: joint mask, per-unit random, distance to the joint in pixels."""
    g = np.random.default_rng(seed); y, x = np.mgrid[0:h, 0:w] + .5; r = np.minimum((y / h * rows).astype(int), rows - 1); q = (x / w * cols + (r % 2) * off) % cols; c = np.minimum(q.astype(int), cols - 1)
    e = np.minimum(np.minimum(q - c, c + 1 - q) * w / cols, np.minimum(y / h * rows - r, r + 1 - y / h * rows) * h / rows); return np.clip(1.5 - e + j / 2 - 1, 0, 1), g.random((rows, cols))[r, c], e


def band_texture(k):
    """albedo, height, roughness, metal, emission share, normal strength of one band."""
    _, r0, r1, hm, wm, _ = BAND[k]; h, w = r1 - r0, N; sd = sum(map(ord, k)); n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, w, hm, wm, b, lo, hi, sd + 31 * s); fine, mid = n(.3, 25, s=1), n(1.3, .4, 8, s=2); y, x = np.mgrid[0:h, 0:w] + .5; g = lambda a: np.repeat(np.asarray(a)[..., None], 3, 2); one = np.ones((h, w)); met, em = 0 * one, 0.0
    if k == "STUCCO":                                   # sand float with trowel sweeps and rain streaks
        st = np.clip((noise(h, w, hm * .12, wm, 1.0, .3, 9, sd + 7) - .55) * 2, 0, 1); return g(.90 + .10 * (mid - .5) + .10 * (fine - .5) - .07 * st), .6 * fine + .5 * n(.8, 4, 40, 3), .90 * one, met, em, 2.0
    if k == "CMU":                                      # painted block, shallow joints
        j, r, e = courses(h, w, 8, 20, seed=sd); return g(.90 + .06 * (r - .5) + .10 * (fine - .5) + .10 * (mid - .5) - .20 * j), np.clip(e / 5, 0, 1) * .8 + .3 * fine, .86 * one, met, em, 2.4
    if k == "BRICK":                                    # 1923 red-brown common brick
        j, r, e = courses(h, w, 24, 32, j=3.4, seed=sd); c = rgb(120, 52, 40) * (.72 + .62 * r + .30 * (fine - .5) + .30 * (mid - .5))[..., None]; r2 = courses(h, w, 24, 32, seed=sd + 1)[1]; c = np.where((r2 > .9)[..., None], c * rgb(150, 140, 160), c)
        return c * (1 - j[..., None]) + rgb(164, 150, 134) * (.8 + .4 * (fine - .5))[..., None] * j[..., None], np.clip(e / 4, 0, 1) * .9 + .25 * fine, .84 + .1 * j, met, em, 3.0
    if k == "CAST": return g(.84 + .16 * (fine - .5) + .18 * (mid - .5)), fine, .88 * one, met, em, 1.4
    if k == "TERRA":                                    # glazed tile, three courses
        j, r, e = courses(h, w, 3, 32, 0, 3, sd); return g(.80 + .22 * (r - .5) + .12 * (mid - .5)) * (1 - .55 * j[..., None]), np.clip(e / 9, 0, 1) ** .6, .30 + .5 * j, met, em, 3.0
    if k == "METAL": return g(.90 + .05 * (mid - .5) + .03 * (fine - .5)), .25 * n(1.2, .3, 3, 4), .42 + .18 * (mid - .5), .10 * one, em, 1.0
    if k == "TILE":                                     # 10 cm glazed wall tile; colour comes from the vertex tint
        j, r, e = courses(h, w, 12, 64, 0, 2.2, sd); return g(.84 + .26 * (r - .5) + .08 * (mid - .5)) * (1 - .45 * j[..., None]), np.clip(e / 4, 0, 1) ** .7, .16 + .55 * j + .06 * fine, met, em, 2.4
    if k == "LOUVER": t = (y % (h / 12)) / (h / 12); return g(.88 - .40 * np.clip(1 - t * 5, 0, 1) + .08 * (mid - .5)), t, .5 * one, .3 * one, em, 3.0
    if k == "STEEL": rust = np.clip((n(1.1, 1, 30, 5) - .62) * 5, 0, 1); return g(.88 + .14 * (mid - .5)) * (1 - rust[..., None]) + rgb(150, 92, 60) * rust[..., None], .3 * fine + .3 * rust, .55 + .3 * rust, .55 * (1 - rust), em, 1.2
    if k == "DOOR": p = np.abs(((x / w * 8) % 1) - .5); return g(.88 + .07 * (mid - .5) - .25 * np.clip(1 - np.abs(p - .40) * 60, 0, 1)), np.clip((.40 - p) * 20, 0, 1), .48 + .1 * mid, .15 * one, em, 1.6
    if k == "RIB": t = (x / w * 80) % 1; return g(.86 + .10 * np.cos(t * 2 * np.pi) + .05 * (mid - .5)), .5 + .5 * np.cos(t * 2 * np.pi), .40 * one, .10 * one, em, 3.5
    if k == "WALK":                                     # 1 m flags, gum and water stains
        ex, ey = (x / w * 8) % 1, (y / h * 3) % 1; e = np.minimum(np.minimum(ex, 1 - ex) * w / 8, np.minimum(ey, 1 - ey) * h / 3); j = np.clip(2.6 - e, 0, 1); gum = np.clip((n(.2, 3, 9, 6) - .88) * 18, 0, 1); return rgb(168, 164, 156) * (.94 + .34 * (mid - .5) + .30 * (fine - .5) - .18 * gum - .42 * j)[..., None], .5 * fine + np.clip(e / 5, 0, 1), .92 * one, met, em, 2.0
    if k == "TERRAZZO":                                 # green marble chips between brass strips
        a, b, c = n(.1, 20, 70, 7), n(.1, 20, 70, 8), n(.1, 30, 90, 9); q = np.broadcast_to(rgb(122, 140, 112), (h, w, 3)) * (.9 + .25 * (mid - .5))[..., None]; q = np.where((a > .66)[..., None], rgb(198, 200, 176), q); q = np.where((b > .70)[..., None], rgb(66, 88, 68), q); q = np.where((c > .74)[..., None], rgb(160, 120, 96), q)
        ex, ey = (x / w * 8) % 1, (y / h * 2) % 1; s = np.clip(2.2 - np.minimum(np.minimum(ex, 1 - ex) * w / 8, np.minimum(ey, 1 - ey) * h / 2), 0, 1); return q * (1 - s[..., None]) + rgb(176, 140, 76) * s[..., None], .1 * fine, .28 + .1 * mid, .8 * s, em, .6
    if k == "ROOF":                                     # white coating over lapped sheets, ponding dirt
        lap = np.clip(1 - np.abs(((y / h * 3) % 1) - .5) * h / 3 / 3, 0, 1); d = np.clip((n(1.5, .1, 3, 10) - .5) * 2, 0, 1); return rgb(226, 226, 222) * (.96 + .10 * (fine - .5) - .24 * d - .16 * lap)[..., None], .3 * fine + .6 * (((y / h * 3) % 1) > .5), .80 * one, met, em, 1.6
    if k == "CARPET":                                   # charcoal with overlapping fans, from the lobby photo
        u, v = x / w * wm / .5, y / h * hm / .5; c = np.zeros((h, w))
        for o in (0, 1): r = np.hypot((u + o * .5) % 1 - .5, ((v + o * .5) % 1)); c = np.maximum(c, (np.sin(r * 2 * np.pi * 7) > .3) * (r < .5))
        return rgb(66, 54, 60) * (.8 + .5 * c + .5 * (fine - .5))[..., None], fine + .3 * c, .97 * one, met, .22, 1.6
    if k == "PLASTER": return g(.92 + .07 * (mid - .5) + .04 * (fine - .5)), .4 * fine, .80 * one, met, .36, .8
    if k == "CEIL": j = np.clip(2 - np.minimum(np.abs((x / w * 20 + .5) % 1 - .5) * w / 20, np.abs((y / h * 2 + .5) % 1 - .5) * h / 2), 0, 1); return rgb(214, 190, 196) * (.94 + .1 * (fine - .5) - .25 * j)[..., None], -j, .85 * one, met, .34, 1.4
    if k == "VINYL": t = (x / w * 48) % 1; return g(.86 + .12 * np.sin(t * np.pi) + .06 * (mid - .5)), np.sin(t * np.pi) ** .5, .36 * one, met, .28, 2.4
    if k == "WOOD": q = noise(h, w, hm * 12, wm * .7, 1.0, .5, 1e9, sd + 3); return g(.66 + .46 * q + .06 * (fine - .5)), q, .42 * one, met, .28, 1.0
    if k == "CHROME": return g(.90 + .06 * (mid - .5)), .1 * fine, .22 * one, .75 * one, .18, .6
    raise KeyError(k)


def tile_sheet(mat):
    """Lay the bands out; returns albedo, normal, ORM, emission with the picture half of the interior sheet left blank."""
    A, H, R, M, EM_ = np.full((N, N, 3), .5), np.full((N, N, 3), (.5, .5, 1.0)), np.full((N, N), .6), np.zeros((N, N)), np.zeros((N, N, 3)); O = np.ones((N, N))
    for k in SHEETS[mat]:
        _, a, b, *_ = BAND[k]; al, h, r, m, e, s = band_texture(k); A[a:b], R[a:b], M[a:b], EM_[a:b] = np.clip(al, 0, 1), r, m, np.clip(al, 0, 1) * e; h = np.asarray(h, float); H[a:b] = normal_from(h, s * 2.2); O[a:b] = np.clip(1 - np.maximum(blur(h, 5) - h, 0) * 1.3, .45, 1)
    return A, H, np.dstack([O, R, M]), EM_


# ------------------------------------------------------------------------------------------------ signage sheet
LINES = {"BOARD_W": ["LAURELHURST THEATER & PUB", ("THE BRUTALIST", "1145 245 600"), ("NOSFERATU", "1215 315 645 935"), ("PRESENCE", "1230 400 710 10"), ("COMPLETE UNKNOWN", "1200 330 630 920"), ("WILD AT HEART", "910"), "MOVIES   BEER   PIZZA"],
         "BOARD_E": ["LAURELHURST THEATER & PUB", ("THE BRUTALIST", "1145 245 600"), ("NOSFERATU", "1215 315 645 935"), ("PRESENCE", "1230 400 710 10"), ("COMPLETE UNKNOWN", "1200 330 630 920"), ("WILD AT HEART", "910"), "LAURELHURSTTHEATER.COM"]}


def tex_signage():
    s = Canvas(REG)
    for k, rows in LINES.items():                       # back-lit opal board, seven tracks of red changeable letters
        s.use(k); y, x = np.mgrid[0:s.ht, 0:s.w]; glow = .90 + .07 * np.cos((x / s.w - .5) * 9 * np.pi) * .4 + .05 * np.cos((y / s.ht - .5) * 2.4); s.A[:] = rgb(250, 246, 232) * glow[..., None]; s.M[:] = s.A * .62; p = s.ht / 7; g = np.random.default_rng(len(rows[-1]))
        s.A[:] *= (.97 + .06 * (noise(s.ht, s.w, 1.7, 3.7, 1.2, .5, 9, 4) - .5))[..., None]
        for i, row in enumerate(rows):
            c = [(196, 30, 36), (206, 44, 44), (186, 24, 34)][int(g.integers(3))]; Y = i * p + p * .17; H = p * .66
            if isinstance(row, str): m = s.text("gothic", row, 90, Y, s.w - 180, H, .035)
            else: m = np.maximum(s.text("gothic", row[0], 46 + 30 * (i % 3), Y, s.w * .50, H, .03, "left"), s.text("gothic", row[1], s.w * .585 + 20 * (i % 2), Y, s.w * .385, H, .045, "left"))
            s.paint(m, c, .34, .8)
            s.A[int(i * p):int(i * p) + 3] *= .72
        s.R[:] = .30
    s.use("TICKETS"); s.rect(0, 0, s.w, s.ht, (70, 14, 22), .1); s.paint(s.text("deco", "TICKETS", 40, 26, s.w - 80, 68, .06), (255, 222, 160), .9); s.use("SHOWING"); s.rect(0, 0, s.w, s.ht, (112, 22, 36), .12); s.paint(s.text("deco", "NOW SHOWING", 24, 22, s.w - 48, 52, .05), (250, 232, 190), .8)
    s.use("EXIT"); s.rect(0, 0, s.w, s.ht, (240, 240, 236), .25); s.paint(s.text("sans", "EXIT", 24, 24, 208, 80, .02), (206, 26, 26), .9); s.use("ADDR"); s.rect(0, 0, s.w, s.ht, (36, 38, 42)); s.paint(s.text("deco", "2735", 22, 24, 212, 80), (238, 232, 214), .35)
    s.use("PARKING"); s.rect(0, 0, s.w, s.ht, (240, 240, 244)); s.rect(10, 10, s.w - 20, s.ht - 20, (48, 54, 130))
    for i, t in enumerate(("THEATER", "CUSTOMER", "PARKING", "ONLY")): s.paint(s.text("sans", t, 24, 34 + 62 * i, s.w - 48, 40), (246, 246, 250))
    s.paint(s.text("sans", "OTHERS TOWED", 30, 296, s.w - 60, 22), (240, 200, 90)); s.use("NOTICE"); s.rect(0, 0, s.w, s.ht, (240, 236, 222), .30)
    for i, (t, h) in enumerate((("MINORS", 34), ("ALLOWED", 34), ("WITH PARENT", 22), ("BEFORE 4 PM", 22), ("21 + AFTER", 30), ("CASH OR CARD", 20))): s.paint(s.text("sans", t, 22, 22 + 53 * i, s.w - 44, h), (30, 28, 32) if i < 4 else (180, 26, 30))
    for k, c, t in (("NEWS_A", (34, 92, 176), "WEEKLY"), ("NEWS_B", (36, 140, 84), "MERCURY")):
        s.use(k); s.rect(0, 0, 256, 256, c); s.rect(22, 60, 212, 140, (226, 224, 214)); s.paint(s.text("serif", t, 32, 68, 192, 30), (24, 24, 28)); s.rect(34, 112, 90, 76, (120, 108, 104)); [s.rect(136, 114 + 12 * i, 86 - 11 * (i % 3), 5, (90, 90, 94)) for i in range(6)]; s.paint(s.text("sans", "FREE", 70, 18, 116, 26), (250, 250, 246)); s.line(30, 236, 120, 214, 5, (236, 236, 236)); s.line(100, 212, 190, 240, 4, (30, 30, 34)); s.R[:] = .45
    s.use("GRILLE"); t = (np.arange(s.ht) % 22 / 22)[:, None] * np.ones((1, s.w)); s.A[:] = np.where(t < .55, .58 + .2 * t, .06)[..., None]; s.H[:] = np.where(t < .55, t, 0); s.rect(0, 0, 8, s.ht, (168, 170, 172), 0, .9); s.rect(s.w - 8, 0, 8, s.ht, (168, 170, 172), 0, .9)
    s.use("HOURS"); s.rect(0, 0, s.w, s.ht, (28, 28, 32), .05); [s.paint(s.text("deco", t, 20, 24 + 60 * i, s.w - 40, h), c, .4) for i, (t, h, c) in enumerate((("OPEN", 46, (255, 210, 120)), ("DAILY", 34, (240, 236, 224)), ("DOORS 30 MIN", 24, (240, 236, 224)), ("BEFORE FIRST", 24, (240, 236, 224)), ("SHOW", 30, (240, 236, 224)), ("$ 9", 40, (255, 210, 120))))]
    posters(s); s.use("WINDOW"); n = noise(s.ht, s.w, 1.2, .6, 1.3, .5, 9, 12); s.A[:] = rgb(52, 62, 68) * (.6 + .9 * n)[..., None]; s.A[:] += rgb(120, 110, 90) * (np.mgrid[0:s.ht, 0:s.w][0] / s.ht > .72)[..., None] * (.3 + .5 * n)[..., None]; s.M[:] = rgb(255, 190, 110) * .10; s.R[:] = .12
    for k, i in SW_I.items(): (c, e), q = SWATCH[k], (slice(SW_Y, N), slice(i * 64, i * 64 + 64)); s.a[q] = rgb(*c) * .55 + .40 if e > .8 else rgb(*c); s.e[q] = rgb(*c) * e; s.r[q] = .2; s.h[q] = .5
    return s.a, normal_from(s.h, 2.4), np.dstack([np.ones((N, N)), s.r, s.m]), np.clip(s.e, 0, 1)


def posters(s):
    """Four original one-sheets for public-domain silents."""
    for i, (title, sub, sky, ink) in enumerate((("NOSFERATU", "A SYMPHONY OF HORROR", (38, 62, 66), (226, 220, 190)), ("METROPOLIS", "FRITZ LANG  1927", (122, 62, 30), (255, 214, 130)), ("THE GENERAL", "BUSTER KEATON", (150, 122, 78), (255, 236, 196)), ("SAFETY LAST", "HAROLD LLOYD", (70, 128, 168), (252, 240, 210)))):
        s.use(f"POSTER{i}"); W, H = s.w, s.ht; y, x = np.mgrid[0:H, 0:W] + .5; dk = (14, 14, 20); s.A[:] = rgb(*sky) * (1.25 - .75 * y / H)[..., None]
        if i == 0:
            s.paint(s.disc(216, 220, 130), (214, 206, 160)); s.paint(fill((H, W), [[(150, 520), (176, 250), (198, 210), (200, 168), (216, 140), (234, 168), (236, 210), (258, 250), (290, 520)], [(168, 300), (92, 196), (78, 150), (104, 190), (186, 272)], [(262, 300), (338, 190), (356, 144), (330, 184), (248, 272)]]), dk); s.paint(s.disc(209, 176, 4) + s.disc(224, 176, 4), (250, 240, 180))
        elif i == 1:
            for k, (a, w, h) in enumerate(((20, 60, 250), (86, 50, 330), (142, 66, 210), (290, 54, 360), (350, 64, 270), (214, 70, 430))): s.rect(a, 520 - h, w, h, (200 - 22 * k, 120 - 12 * k, 50 - 4 * k)); [s.rect(a + 8, 520 - h + 14 + 22 * q, w - 16, 5, (255, 206, 120)) for q in range(h // 22 - 1)]
            s.paint(s.disc(216, 300, 52, 66), (226, 184, 96)); s.paint(s.disc(198, 292, 9, 5) + s.disc(234, 292, 9, 5), dk); s.rect(200, 330, 32, 5, dk)
        elif i == 2:
            s.paint(s.disc(330, 130, 60), (236, 120, 60)); s.rect(60, 330, 250, 90, (40, 36, 40)); s.rect(260, 268, 90, 152, (150, 36, 30)); s.rect(280, 288, 50, 44, (250, 220, 150)); s.rect(96, 262, 30, 70, (40, 36, 40)); [s.paint(s.disc(a, 430, 34) - s.disc(a, 430, 24) + s.disc(a, 430, 7), (30, 26, 28)) for a in (106, 186, 266, 334)]; [s.paint(s.disc(110 + 40 * q, 220 - 34 * q, 30 + 9 * q, 22 + 7 * q), (226, 216, 200)) for q in range(4)]; s.rect(0, 464, W, 10, (70, 44, 30))
        else:
            s.rect(250, 60, 182, 470, (206, 190, 160)); [s.rect(276 + 50 * (q % 3), 90 + 74 * (q // 3), 28, 46, (70, 84, 100)) for q in range(18)]; s.paint(s.disc(216, 250, 96), (250, 246, 228)); s.paint(s.disc(216, 250, 96) - s.disc(216, 250, 86), (40, 30, 30)); s.line(216, 250, 216, 172, 8, dk); s.line(216, 250, 284, 286, 8, dk); s.line(262, 300, 240, 390, 24, (30, 34, 60)); s.line(240, 390, 214, 456, 12, (30, 34, 60)); s.line(240, 390, 262, 460, 12, (30, 34, 60)); s.paint(s.disc(266, 292, 14), (240, 200, 166))
        s.rect(0, 530, W, 110, tuple(np.array(sky) * .5)); s.paint(s.text("deco", title, 24, 544, W - 48, 44), ink); s.paint(s.text("sans", sub, 40, 600, W - 80, 18), ink); s.A[:] *= (.92 + .16 * (noise(H, W, 1.1, .74, 1, 2, 60, 40 + i) - .5))[..., None]; s.M[:] = s.A * .55; s.R[:] = .25


# ------------------------------------------------------------------------------------------------ lobby pictures
def tex_interior():
    a, nm, orm, em = tile_sheet("LT_Interior"); s = Canvas(IREG); s.a[:896], s.e[:896] = a[:896], em[:896]; g = np.random.default_rng(2735)
    s.use("MENU"); s.rect(0, 0, 1024, 384, (22, 24, 26), .3); cols = [(244, 240, 226), (255, 200, 110), (150, 226, 190), (255, 150, 170)]
    for x, w, head, rows in ((24, 300, "BEER & WINE", ("RAINIER", "PILSNER", "AMBER ALE", "PORTER", "DRY CIDER", "RED BLEND", "ROSE")), (356, 380, "PIZZA & SALADS", ("CHEESE", "PEPPERONI", "VEGETARIAN", "MEAT", "VEGGIE WRAP", "CAESAR", "HOUSE SALAD")), (768, 236, "SNACKS", ("POPCORN", "COOKIE", "CANDY", "SODA", "COFFEE", "TEA", "WATER"))):
        s.paint(s.text("chalk", head, x, 18, w, 34), cols[1], .8)
        for i, t in enumerate(rows): s.paint(s.text("chalk", t, x + 6, 74 + 43 * i, w * .68, 22, 0, "left"), cols[[0, 2, 0, 3][i % 4]], .7); s.paint(s.text("chalk", f"{3 + (i * 7) % 5}.{'50' if i % 2 else '00'}", x + w * .78, 74 + 43 * i, w * .2, 20), cols[1], .6)
    s.use("CFRONT"); s.rect(0, 0, 1024, 384, (40, 12, 18), .3)
    for i, c in enumerate(((206, 40, 66), (250, 236, 224), (226, 74, 90), (252, 244, 230), (196, 34, 56))):       # five lit panels: moon, skyline, film strip, reel, poster
        x = 8 + i * 203; y, xx = np.mgrid[0:s.ht, 0:s.w]; k = s.disc(x + 98, 120, 190, 260)[..., None] * ((xx > x) & (xx < x + 196))[..., None]; s.rect(x, 10, 196, 364, c, .75); s.M[:] = np.clip(s.M + rgb(*c) * k * .25, 0, 1); d = (110, 20, 36) if sum(c) > 500 else (255, 214, 206)
        if i == 0: s.paint(s.disc(x + 98, 170, 84), (240, 120, 130), .8); s.paint(s.disc(x + 84, 150, 16) + s.disc(x + 126, 196, 22), (206, 70, 90), .7)
        elif i == 1: [s.rect(x + 14 + 24 * q, 330 - h, 20, h, d, .4) for q, h in enumerate((90, 160, 120, 220, 140, 190, 100))]
        elif i == 2: s.rect(x + 50, 10, 96, 364, (60, 14, 26), .3); [s.rect(x + 66, 24 + 72 * q, 64, 52, (255, 220, 210), .8) for q in range(5)]; [s.rect(x + b, 20 + 24 * q, 8, 12, (255, 220, 210), .8) for q in range(15) for b in (54, 134)]
        elif i == 3: s.paint(s.disc(x + 98, 186, 80), d, .4); [s.paint(s.disc(x + 98 + 44 * math.cos(t), 186 + 44 * math.sin(t), 20), c, .8) for t in np.linspace(0, 5.03, 5)]; s.paint(s.disc(x + 98, 186, 9), c, .8)
        else: s.paint(s.text("deco", "MOVIES", x + 14, 70, 168, 40), d, .9); s.paint(s.text("deco", "BEER", x + 14, 160, 168, 54), d, .9); s.paint(s.text("deco", "PIZZA", x + 14, 260, 168, 48), d, .9)
    s.use("BACK"); s.rect(0, 0, 1024, 512, (196, 166, 118), .38); s.rect(0, 300, 1024, 212, (126, 130, 134), .3); s.rect(0, 292, 1024, 10, (214, 216, 220), .5)
    for x0, x1, yy in ((20, 420, 130), (20, 420, 210), (640, 1000, 150)):
        x = x0
        while x < x1: w, h = g.uniform(14, 26), g.uniform(30, 62); c = [(196, 120, 50), (226, 226, 220), (90, 150, 220), (150, 40, 44), (70, 120, 80)][int(g.integers(5))]; s.rect(x, yy - h, w, h, c, .55); x += w + g.uniform(3, 9)
        s.rect(x0, yy, x1 - x0, 7, (90, 66, 46), .3)
    s.rect(450, 120, 170, 172, (74, 76, 82), .3); s.rect(468, 146, 134, 46, (255, 150, 60), .95); s.rect(468, 214, 134, 46, (255, 130, 50), .9); s.rect(662, 190, 130, 102, (180, 184, 188), .4); s.rect(820, 200, 150, 92, (60, 62, 68), .3); s.rect(834, 214, 122, 40, (120, 210, 255), .8); [s.rect(30 + 124 * i, 330, 112, 160, (150, 154, 158), .3) for i in range(8)]; [s.rect(74 + 124 * i, 344, 26, 6, (60, 62, 66), .2) for i in range(8)]
    s.use("HALL"); W, H = 1024, 512; s.rect(0, 0, W, H, (150, 112, 92), .32); s.rect(0, 380, W, 132, (92, 30, 40), .3); s.rect(0, 372, W, 9, (214, 176, 110), .5)
    s.rect(330, 110, 364, 402, (28, 22, 28), .3); s.rect(372, 150, 280, 362, (52, 38, 46), .4); s.rect(430, 190, 164, 322, (30, 22, 30), .3); s.paint(s.disc(512, 176, 60, 16), (255, 210, 150), .9)
    for i, x in enumerate((60, 196, 716, 852)): s.rect(x, 176, 112, 336, (110, 26, 36), .4); s.rect(x + 6, 182, 48, 330, (136, 34, 46), .45); s.rect(x + 58, 182, 48, 330, (136, 34, 46), .45); s.paint(s.disc(x + 30, 240, 13) + s.disc(x + 82, 240, 13), (255, 206, 140), .8); s.rect(x + 20, 132, 72, 34, (20, 16, 20), .2); s.paint(s.text("deco", "1324"[i], x + 20, 136, 72, 26), (255, 90, 70), 1.0)
    for x in (340, 648): s.rect(x - 2, 190, 40, 84, (255, 236, 200), .9); s.rect(x + 3, 196, 30, 72, [(50, 130, 110), (60, 90, 160)][x > 400], .8)
    s.rect(376, 70, 272, 34, (26, 14, 18), .3); s.paint(s.text("deco", "THEATERS  1 - 4", 390, 76, 244, 22), (255, 110, 150), 1.0); [s.paint(s.disc(x, 66, 60, 34) * .5, (255, 200, 150), .9) for x in (184, 840)]
    s.use("FRAMES"); s.rect(0, 0, 1024, 256, (226, 196, 142), .36)
    for i in range(6): x = 26 + 168 * i; c = [(60, 90, 120), (170, 50, 40), (226, 190, 90), (50, 110, 80), (110, 60, 110), (210, 130, 60)][i]; s.rect(x, 20, 140, 210, (36, 26, 22), .15); s.rect(x + 9, 29, 122, 192, c, .55); s.paint(s.disc(x + 70, 100, 38, 46), tuple(255 - np.array(c) * .5), .5); s.rect(x + 18, 176, 104, 14, (250, 240, 214), .6); s.rect(x + 30, 198, 80, 6, (250, 240, 214), .5)
    s.use("MIRROR"); y, x = np.mgrid[0:256, 0:512]; s.rect(0, 0, 512, 256, (226, 196, 142), .36); q = np.clip(14 - np.hypot(np.maximum(np.abs(x - 256) - 206, 0), np.maximum(np.abs(y - 128) - 78, 0)) + 20, 0, 1); s.paint(q, (150, 130, 124), .5); s.paint(q * (y < 74), (255, 110, 150), .8); s.paint(q * (y > 176), (110, 34, 44), .4); [s.paint(s.disc(90 + 110 * i, 110, 9), (255, 226, 170), 1.0) for i in range(4)]; s.R[:] = .1
    s.use("PIZZA"); s.rect(0, 0, 256, 256, (196, 198, 202), .3); s.paint(s.disc(128, 128, 116), (196, 130, 62), .6); s.paint(s.disc(128, 128, 100), (246, 196, 96), .7); [s.paint(s.disc(128 + r * math.cos(t), 128 + r * math.sin(t), 15), (186, 40, 30), .6) for r, n in ((34, 3), (74, 8)) for t in np.linspace(0, 2 * math.pi, n + 1)[:-1]]
    s.use("GLOW"); s.rect(0, 0, 256, 256, (120, 110, 100), .3); [s.rect(x * 64, y * 64, 64, 64, c, e) for (x, y), c, e in (((0, 0), (255, 224, 170), 1.0), ((1, 0), (255, 84, 130), .9), ((2, 0), (255, 246, 232), 1.0), ((3, 0), (255, 186, 96), 1.0), ((0, 1), (90, 255, 140), .9), ((1, 1), (120, 90, 80), .3))]
    for k in ("BACK", "HALL", "MIRROR", "FRAMES"):       # uneven lamp light and a little grime
        s.use(k); y, x = np.mgrid[0:s.ht, 0:s.w]; q = (.74 + .30 * np.cos(x / s.w * 8 * np.pi) ** 2 * (1 - .6 * y / s.ht) + .34 * (noise(s.ht, s.w, 2, 4, 1.2, .5, 40, 77) - .5))[..., None]; s.A[:] = np.clip(s.A * q, 0, 1); s.M[:] *= q
    nm[896:] = (.5, .5, 1); orm[896:] = np.dstack([np.ones((N - 896, N)), s.r[896:], np.zeros((N - 896, N))]); return s.a, nm, orm, np.clip(s.e, 0, 1)


def textures():
    """material: (albedo, normal, ORM[, emission]). LT_Neon shares the signage images."""
    return {"LT_Masonry": tile_sheet("LT_Masonry")[:3], "LT_Trim": tile_sheet("LT_Trim")[:3], "LT_Ground": tile_sheet("LT_Ground")[:3], "LT_Interior": tex_interior(), "LT_Signage": tex_signage()}


# ------------------------------------------------------------------------------------------------ Blender: materials, objects, export
STRENGTH = {"LT_Interior": 1.0, "LT_Signage": 1.2, "LT_Neon": 3.0}


def load_img(tmp, name, a, data):
    """Write the PNG to disk, load it, reload, then pack: generated buffers can export black in 5.3."""
    p = tmp / f"{name}.png"; write_png(p, a); im = bpy.data.images.load(str(p), check_existing=False); im.name = name; im.colorspace_settings.name = "Non-Color" if data else "sRGB"; im.reload(); im.pack(); return im


def make_materials(tmp):
    tex = textures(); imgs = {m: [load_img(tmp, f"{m}_{k}", a, k in ("normal", "orm")) for k, a in zip(("albedo", "normal", "orm", "emission"), t)] for m, t in tex.items()}; imgs["LT_Neon"] = imgs["LT_Signage"]; mats = {}
    for name in MATS:
        m = bpy.data.materials.new(name); m.use_nodes = True; nt = m.node_tree; L = nt.links.new; bs = next(q for q in nt.nodes if q.type == "BSDF_PRINCIPLED"); mats[name] = m
        if name == "LT_Glass":
            bs.inputs["Base Color"].default_value = (.10, .12, .12, 1); bs.inputs["Alpha"].default_value = .26; bs.inputs["Roughness"].default_value = .05
            if hasattr(m, "surface_render_method"): m.surface_render_method = "BLENDED"
            continue
        out = [nt.nodes.new("ShaderNodeTexImage") for _ in imgs[name]]
        for q, im in zip(out, imgs[name]): q.image = im
        vc = nt.nodes.new("ShaderNodeVertexColor"); vc.layer_name = "Color"; mx = nt.nodes.new("ShaderNodeMix"); mx.data_type = "RGBA"; mx.blend_type = "MULTIPLY"; mx.inputs[0].default_value = 1.0; L(out[0].outputs["Color"], mx.inputs[6]); L(vc.outputs["Color"], mx.inputs[7]); L(mx.outputs[2], bs.inputs["Base Color"])
        nm = nt.nodes.new("ShaderNodeNormalMap"); L(out[1].outputs["Color"], nm.inputs["Color"]); L(nm.outputs["Normal"], bs.inputs["Normal"]); sp = nt.nodes.new("ShaderNodeSeparateColor"); L(out[2].outputs["Color"], sp.inputs[0]); L(sp.outputs[1], bs.inputs["Roughness"]); L(sp.outputs[2], bs.inputs["Metallic"])
        if name in STRENGTH: L(out[3].outputs["Color"], bs.inputs["Emission Color"]); bs.inputs["Emission Strength"].default_value = STRENGTH[name]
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
    root = bpy.data.objects.new("LaurelhurstTheater_Markers", None); sc.objects.link(root)
    for n, p, R, sca in MARK: e = bpy.data.objects.new(n, None); sc.objects.link(e); e.parent = root; r = TO_B @ Matrix(R.tolist()) @ TO_B.transposed(); e.matrix_world = Matrix.Translation(TO_B @ Vector(p)) @ r.to_4x4() @ Matrix.Diagonal((sca[0], sca[2], sca[1], 1))


def read_glb(path):
    b = path.read_bytes(); n = struct.unpack_from("<I", b, 12)[0]; return json.loads(b[20:20 + n]), b[28 + n:]


def patch_glb(path):
    """Set the material flags outright and share each ORM map as occlusion."""
    j, blob = read_glb(path)
    for m in j["materials"]:
        g = m["name"] == "LT_Glass"; m.pop("alphaCutoff", None); m["alphaMode"] = "BLEND" if g else "OPAQUE"; m["doubleSided"] = g; t = m.get("pbrMetallicRoughness", {}).get("metallicRoughnessTexture")
        if t: m["occlusionTexture"] = {"index": t["index"]}
    s = json.dumps(j, separators=(",", ":")).encode(); s += b" " * (-len(s) % 4); path.write_bytes(struct.pack("<4sII", b"glTF", 2, 28 + len(s) + len(blob)) + struct.pack("<I4s", len(s), b"JSON") + s + struct.pack("<I4s", len(blob), b"BIN\0") + blob)


# ------------------------------------------------------------------------------------------------ checks
PARTS = ("Building", "Signage", "Neon", "Roof", "Interior", "Sidewalk")


def check_bounds(pos, tris):
    """pos: {object: points}. The walls must stand on the survey, the blade must end where it was drawn."""
    X, Z = [p[0] for p in FOOT], [p[1] for p in FOOT]; b = pos["Laurelhurst_Building"]; lo, hi = b.min(0), b.max(0); print(f"  building X {lo[0]:.2f}..{hi[0]:.2f}  Y {lo[1]:.2f}..{hi[1]:.2f}  Z {lo[2]:.2f}..{hi[2]:.2f}   survey X {min(X):.2f}..{max(X):.2f}  Z {min(Z):.2f}..{max(Z):.2f}")
    assert 0 <= min(X) - lo[0] < .20 and 0 <= hi[0] - max(X) < 1.05, "walls off the footprint in x"      # cornice west, canopy east
    assert 0 <= min(Z) - lo[2] < .45 and 0 <= hi[2] - max(Z) < 1.05, "walls off the footprint in z"      # dock step north, canopy south
    assert abs(lo[1] - LOW) < .02 and LOW <= min(dem(*p) for p in FOOT) - 1.09, "foundation skirt"; a = np.concatenate(list(pos.values())); assert abs(a[:, 1].max() - Y_B1) < .15, a[:, 1].max(); assert a[:, 2].max() < Z_KERB + .05, "something overhangs the street"
    assert MIN_TRIS <= tris <= MAX_TRIS, f"{tris} triangles"


def check_geometry():
    tris, by, pos = 0, {}, {}
    for (o, m), b in BUCKETS.items():
        v, uv = np.array(b.v), np.array(b.uv); assert np.isfinite(v).all() and np.isfinite(uv).all(), (o, m); assert len(b.v) == len(b.uv) == len(b.c) and len(b.f) == len(b.s), (o, m); assert uv[:, 1].min() >= 0 and uv[:, 1].max() <= 1, (o, m, "v leaves the sheet")
        t = sum(len(f) - 2 for f in b.f); tris += t; by.setdefault(o[12:], {})[m[3:]] = t; pos.setdefault(o, []).append(v)
    for o, q in by.items(): print(f"  {o:<10} {sum(q.values()):>6} tris  {q}")
    assert {k[12:] for k in pos} == set(PARTS) and {k[1] for k in BUCKETS} == set(MATS); kinds = {}
    for n, *_ in MARK: kinds[n.split("_")[0]] = kinds.get(n.split("_")[0], 0) + 1
    print(f"  total {tris} tris, {len(MATS)} materials, markers {kinds}"); check_bounds({o: np.concatenate(v) for o, v in pos.items()}, tris); assert kinds["BOX"] >= 15 and kinds["FLOOR"] >= 5; return tris


def verify_glb(path):
    """Everything is read back from the file on disk: PNG content, materials, budget, bounds, markers."""
    g, blob = read_glb(path); tmp = Path(tempfile.mkdtemp(prefix="laurelhurst_verify_"))
    try:
        for i, im in enumerate(g["images"]):
            bv = g["bufferViews"][im["bufferView"]]; o = bv.get("byteOffset", 0); raw = blob[o:o + bv["byteLength"]]; assert raw[:8] == b"\x89PNG\r\n\x1a\n", im.get("name"); p = tmp / f"{i}.png"; p.write_bytes(raw); q = bpy.data.images.load(str(p), check_existing=False); q.colorspace_settings.name = "Non-Color"; a = np.empty(len(q.pixels), np.float32); q.pixels.foreach_get(a); a = a.reshape(-1, q.channels)[:, :3]
            print(f"  PNG {im.get('name', i):<24} {q.size[0]}x{q.size[1]}  max {a.max() * 255:.0f}  mean {a.mean() * 255:.0f}  {len(raw) / 1e6:.2f} MB"); assert tuple(q.size) == (N, N) and a.max() > .6 and a.mean() > .01 and a.std() > .01, f"{im.get('name')} is black, flat or the wrong size"; bpy.data.images.remove(q)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    assert len(g["images"]) >= 17, len(g["images"]); M_ = {m["name"]: m for m in g["materials"]}; assert set(M_) == set(MATS), sorted(M_)
    for n, m in M_.items(): assert (m["alphaMode"] == "BLEND") == (n == "LT_Glass"), n; assert n == "LT_Glass" or ("normalTexture" in m and "occlusionTexture" in m), n; assert n not in STRENGTH or "emissiveTexture" in m, n
    pos, tris = {}, 0
    for nd in g["nodes"]:
        if "mesh" not in nd: continue
        assert not any(k in nd for k in ("translation", "rotation", "scale", "matrix")), f"{nd['name']} is not 1:1"
        for p in g["meshes"][nd["mesh"]]["primitives"]: a = g["accessors"][p["attributes"]["POSITION"]]; tris += g["accessors"][p["indices"]]["count"] // 3; pos.setdefault(nd["name"], []).extend([a["min"], a["max"]])
    for p in PARTS: assert "Laurelhurst_" + p in pos, p
    check_bounds({k: np.array(v) for k, v in pos.items()}, tris); root = next(q for q in g["nodes"] if q.get("name") == "LaurelhurstTheater_Markers"); kids = [g["nodes"][i]["name"] for i in root["children"]]; nb, nf = (sum(k.startswith(p) for k in kids) for p in ("BOX_", "FLOOR_")); assert len(kids) == len(MARK) and nb >= 15 and nf >= 5
    print(f"RESULT {path.name}: {tris} tris, {len(M_)} materials, {len(g['images'])} PNGs, {nb} BOX, {nf} FLOOR, {len(kids) - nb - nf} other, {path.stat().st_size / 1e6:.1f} MB")


# ------------------------------------------------------------------------------------------------ inspection sheet
# name, camera (a, metres over the floor, d), target, lens, daylight share
VIEWS = [("burnside_front", (-1.5, 2.2, 23.0), (0, 6.6, 0), 27, 1.0), ("corner_28th", (21.5, 2.6, 17.5), (2.6, 5.9, -3.5), 27, 1.0), ("rear_couch_lot", (-25.0, 15.0, -73.0), (-1.0, 3.6, -33.0), 29, 1.0), ("dusk_neon", (-5.6, 1.7, 14.5), (-.2, 6.3, 0), 23, .07)]


def render_sheet(out):
    """Re-import the exported file into an empty scene and render what the game will get: four Cycles views and a 2 x 2 sheet."""
    bpy.ops.wm.read_factory_settings(use_empty=True); bpy.ops.import_scene.gltf(filepath=str(OUT)); out.mkdir(parents=True, exist_ok=True); sc = bpy.context.scene; B = lambda p: Vector((p[0], -p[2], p[1]))
    for m in list(bpy.data.materials):                  # Cycles ignores back-face culling; the game does not
        nt = m.node_tree; o = next((q for q in nt.nodes if q.type == "OUTPUT_MATERIAL"), None) if nt else None
        if m.name.startswith("LT_Glass") or not o or not o.inputs["Surface"].links: continue
        mx, tr, geo = nt.nodes.new("ShaderNodeMixShader"), nt.nodes.new("ShaderNodeBsdfTransparent"), nt.nodes.new("ShaderNodeNewGeometry"); src = o.inputs["Surface"].links[0].from_socket; nt.links.new(geo.outputs["Backfacing"], mx.inputs[0]); nt.links.new(src, mx.inputs[1]); nt.links.new(tr.outputs[0], mx.inputs[2]); nt.links.new(mx.outputs[0], o.inputs["Surface"])
    xs, zs = np.linspace(-1265, -1105, 17), np.linspace(-1510, -1310, 21); me = bpy.data.meshes.new("Street"); me.from_pydata([B((x, dem(x, z) + .04, z)) for z in zs for x in xs], [], [(j * 17 + i, j * 17 + 17 + i, j * 17 + 18 + i, j * 17 + 1 + i) for j in range(20) for i in range(16)]); m = bpy.data.materials.new("Street"); m.use_nodes = True
    bs = next(q for q in m.node_tree.nodes if q.type == "BSDF_PRINCIPLED"); bs.inputs["Base Color"].default_value = (.075, .075, .08, 1); bs.inputs["Roughness"].default_value = .55; me.materials.append(m); sc.collection.objects.link(bpy.data.objects.new("Street", me))
    w = bpy.data.worlds.new("Sky"); sc.world = w; w.use_nodes = True; nt = w.node_tree; bg = next((q for q in nt.nodes if q.type == "BACKGROUND"), None)
    if bg is None: bg = nt.nodes.new("ShaderNodeBackground"); o = nt.nodes.new("ShaderNodeOutputWorld"); nt.links.new(bg.outputs[0], o.inputs[0])
    sun = bpy.data.lights.new("Sun", "SUN"); sun.color = (1, .94, .84); sun.angle = math.radians(1.5); so = bpy.data.objects.new("Sun", sun); sc.collection.objects.link(so); cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam")); cam.data.clip_end = 500; sc.collection.objects.link(cam); sc.camera = cam
    sc.render.engine = "CYCLES"; sc.cycles.samples, sc.cycles.use_denoising, sc.cycles.transparent_max_bounces = 64, True, 24; r = sc.render; r.resolution_x, r.resolution_y, r.resolution_percentage = 1024, 768, 100; r.image_settings.file_format = "PNG"; r.image_settings.color_mode = "RGB"; sc.view_settings.view_transform = "AgX"; tiles = []
    for name, at, to, lens, day in VIEWS:
        a, b = B(P(at[0], F + at[1], at[2])), B(P(to[0], F + to[1], to[2])); cam.location = a; cam.rotation_euler = (b - a).to_track_quat("-Z", "Y").to_euler(); cam.data.lens = lens; s = V(.55, -.75, -.60) if "rear" not in name else V(.45, -.75, .60); so.rotation_euler = B(s).to_track_quat("-Z", "Y").to_euler()
        sun.energy = 3.4 if day > .5 else 0.0; bg.inputs[0].default_value = (.50, .62, .82, 1) if day > .5 else (.16, .22, .48, 1); bg.inputs[1].default_value = .9 if day > .5 else day; p = out / f"{name}.png"; r.filepath = str(p); bpy.ops.render.render(write_still=True)
        im = bpy.data.images.load(str(p), check_existing=False); im.colorspace_settings.name = "Non-Color"; q = np.empty(len(im.pixels), np.float32); im.pixels.foreach_get(q); tiles.append(q.reshape(768, 1024, im.channels)[::-1, :, :3].copy()); bpy.data.images.remove(im); assert tiles[-1].max() > .3, f"{name} rendered black"
    write_png(out / "sheet.png", np.vstack([np.hstack(tiles[:2]), np.hstack(tiles[2:])])); print(f"inspection sheet: {out / 'sheet.png'}")


# ------------------------------------------------------------------------------------------------ entry points
def build():
    build_front(); build_flanks(); build_marquee(); build_blade(); build_neon(); build_lattice(); build_roof(); build_lobby(); build_site(); colliders(); print(f"  dropped {clean_faces()} degenerate or duplicate faces"); return check_geometry()


def main():
    build()
    if "--dry-run" in ARGS:
        for m, t in textures().items():
            for k, a in zip(("albedo", "normal", "orm", "emission"), t): assert a.shape == (N, N, 3) and np.isfinite(a).all() and a.max() > .6 and a.std() > .01, (m, k); print(f"  {m}_{k:<9} max {a.max():.2f}  mean {a.mean():.2f}")
        print("DRY RUN OK"); return
    if bpy is None: sys.exit("Run this inside Blender, or pass --dry-run")
    bpy.ops.wm.read_factory_settings(use_empty=True); tmp = Path(tempfile.mkdtemp(prefix="laurelhurst_tex_"))
    try:
        to_objects(make_materials(tmp)); OUT.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", export_yup=True, export_apply=False, export_image_format="AUTO", export_vertex_color="ACTIVE", export_all_vertex_colors=False, export_animations=False, export_cameras=False, export_lights=False)
        patch_glb(OUT); verify_glb(OUT)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    if RENDER: render_sheet(RENDER)


if __name__ == "__main__":
    main()
