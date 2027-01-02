#!/usr/bin/env python3
"""
V16  TOM'S RESTAURANT & BAR HERO  (3871 SE Division St / 2419-2431 SE 39th Ave, 1S1E01DD-13000-B1, est. 1975)
--------------------------------------------------------------------------------------------------------------
Blender --background --python scripts/build_v16_hero_toms_bar.py [-- --render /tmp/v16_hero_toms_bar_sheet] [--out x.glb]
<any python with numpy> scripts/build_v16_hero_toms_bar.py --check      geometry + texture checks, no Blender, writes nothing

Layout sources (looked at, not invented):
  data/buildings.geojson        footprint with the chamfered SE corner, MAX_HEIGHT 22.24 ft
  godot_sim/data/sim_runtime.json   the DEM every slab is draped on
  data/pbot_curbs.geojson       the Chavez / Division kerb line and its corner radius
  PortlandMaps Summer 2024 ortho    tile pents on E, S, W only, the pyramid corner tower, roof units, stall rows
  Street photos 2022-2026 (Wikimedia Commons, KATU, familydestinationsguide.com):
    buff Roman-brick piers and frieze with cast shield plaques, ochre grooved panels, black tile with yellow grout and a
    yellow mosaic strip, charcoal trim, black awnings lettered TOM'S RESTAURANT & SPORTS BAR, a pebble-dash tower over a
    stepped red-brick arch, glazed Spanish tile, gingham cafe curtains, and the yellow cabinet sign with pink TOM'S, teal
    RESTAURANT, a steaming cup and a ring of coloured bulbs. Inside: turquoise wall with the bridges mural, tufted
    oxblood booths, counter with swivel stools, bronze chandeliers; pool tables, Skee-Ball and pinball in the bar.

Where the brief and the photographs disagree, the photographs win (brick, not stucco, on the two street fronts; a yellow
bulb cabinet, not a dark steel one). Asked for in the brief but not in the photographs, kept behind BRIEF_ADDITIONS:
the dark neon rider BAR / COCKTAILS, the window neon, the TOM'S BAR - LOUNGE sign, pendant lamps, and bottle-shelf glow.
Interior positions, the Chavez bay rhythm, and the west and north walls are interpretation: no photograph shows them.

Geometry is authored in Godot world metres (x east, y up, z south) and exported 1:1, so the GLB mounts at the origin.
Collider volumes travel as empties under TomsBar_Markers (BOX_ walls, FLOOR_ slabs, SILL_, BOLLARD_, PROP_ furniture; scale = size).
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

import numpy as np

try:
    import bpy
    from mathutils import Matrix, Vector
except ImportError:                                     # --check runs without Blender
    bpy = None

ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]


def arg(flag, default=None):
    return Path(ARGS[ARGS.index(flag) + 1]) if flag in ARGS else default


ROOT = Path(__file__).resolve().parent.parent
OUT = arg("--out", ROOT / "godot_sim" / "assets_v4" / "v16_hero_toms_bar.glb")
RENDER = arg("--render")
MIN_TRIS, MAX_TRIS = 11000, 17000
BRIEF_ADDITIONS = True
N = 2048                                                # every texture is N x N
RNG = random.Random(3871)
NP = np.random.default_rng(3871)

# ------------------------------------------------------------------------------------------------ ground
_rt = json.loads((ROOT / "godot_sim/data/sim_runtime.json").read_text())["dem"]
_D = np.array(_rt["heights"], float).reshape(_rt["ny"], _rt["nx"])


def dem(x, z):
    """Same bilinear sample as WorldData._sample_dem()."""
    fx = (x - _rt["xmin"]) / (_rt["xmax"] - _rt["xmin"]) * (_rt["nx"] - 1)
    fy = (-z - _rt["ymin"]) / (_rt["ymax"] - _rt["ymin"]) * (_rt["ny"] - 1)
    i, j = int(fx), int(fy)
    a, b = fx - i, fy - j
    return float((_D[j, i] * (1 - a) + _D[j, i + 1] * a) * (1 - b) + (_D[j + 1, i] * (1 - a) + _D[j + 1, i + 1] * a) * b)


LOT, WALK, DRIVE = 0.10, 0.21, 0.13                     # lifts over the DEM
SE1, NE, NW, SW_, S1 = (-36.02, 637.54), (-35.95, 606.32), (-54.55, 606.26), (-54.71, 639.76), (-38.29, 639.85)
GRADE = 46.57
TOP = GRADE + 6.78                                      # lidar maximum: tip of the corner tower
F = 46.93                                               # finished floor: two steps up from Division, one from Chavez
Y_TILE, Y_SILL, Y_HEAD, Y_PANEL, Y_FRIEZE, Y_CORN = F + .28, F + .66, F + 2.60, F + 2.72, 50.42, 51.28
Y_EAVE, Y_RIDGE, Y_ROOF, Y_CEIL = 51.63, 52.25, 51.15, 49.85
D_EAVE, D_RIDGE = .42, -1.10


def srgb(r, g, b, k=1.0):
    f = lambda c: ((c / 255.0) / 12.92 if c <= 10.31 else ((c / 255.0 + 0.055) / 1.055) ** 2.4) * k
    return (f(r), f(g), f(b), 1.0)


WHITE = (1.0, 1.0, 1.0, 1.0)
OCHRE, CHAR, ALU, BLACK = srgb(206, 146, 78), srgb(66, 68, 76), srgb(206, 208, 210), srgb(30, 31, 34)
SIGN_Y, SIGN_Y2, STEEL = srgb(232, 200, 92), srgb(214, 178, 62), srgb(44, 46, 52)
CHROME, GALV, BRONZE, BRASS = srgb(232, 234, 238), srgb(168, 172, 176), srgb(70, 50, 38), srgb(206, 158, 72)
TAN, CASTW, QUARRY, WOODC = srgb(222, 202, 164), srgb(214, 208, 196), srgb(158, 72, 48), srgb(176, 132, 88)
SAFETY, BLUE, DKGREEN = srgb(240, 190, 40), srgb(32, 92, 176), srgb(40, 92, 62)


def mul(c, k):
    return (c[0] * k, c[1] * k, c[2] * k, c[3])


def V(*a):
    return np.array(a, float)


def unit(v):
    return v / max(float(np.linalg.norm(v)), 1e-9)


def rot_y(t):
    c, s = math.cos(t), math.sin(t)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]], float)


UP = V(0, 1, 0)

# ------------------------------------------------------------------------------------------------ texture sheets
# Trim sheet: bands run the full width and repeat along u. name: (pixel rows, metres tall, metres wide, repeats upwards)
BANDS = {"BRICK": (224, .896, 4.2, True), "FRIEZE": (224, .86, 4.2, False), "RED": (224, .98, 4.0, True), "TILE": (192, .62, 6.6, False),
         "PANEL": (128, .77, 4.0, False), "STUCCO": (272, 1.06, 8.0, True), "CLAY": (64, .25, 8.0, False), "WOOD": (64, .15, 4.0, False),
         "VINYL": (96, .5, 8.0, False), "FORMICA": (48, .3, 8.0, False), "CARPET": (48, .25, 8.0, True), "CEIL": (96, 1.2, 9.6, True),
         "PAINT": (64, .3, 8.0, False), "METAL": (48, .3, 8.0, False), "CANVAS": (64, .5, 8.0, False), "TEAL": (64, .5, 8.0, False),
         "TAUPE": (64, .5, 8.0, False), "WALNUT": (64, .3, 6.0, False)}
GBANDS = {"CONC": (640, 3.0, 6.0, True), "ASPH": (704, 3.0, 6.0, True), "ROOF": (704, 4.5, 9.0, True)}


def _rows(bands):
    y, out = 0, {}
    for k, b in bands.items():
        out[k] = (y, y + b[0]); y += b[0]
    assert y == N, y
    return out


ROWS, GROWS = _rows(BANDS), _rows(GBANDS)
# Signage sheet: pixel rectangles (x, y, w, h), y down
REG = {"SIGN": (0, 0, 1360, 560), "RIDER": (1360, 0, 688, 136), "LOUNGE": (1360, 136, 688, 144), "OPEN": (1360, 280, 688, 280),
       "MURAL": (0, 560, 2048, 420), "VALANCE": (0, 980, 2048, 96), "KITCHEN": (0, 1076, 1024, 420), "BACKBAR": (1024, 1076, 1024, 300),
       "CURTAIN": (1024, 1376, 512, 124), "SPECIAL": (1536, 1376, 512, 204), "SHIELD": (0, 1496, 256, 256), "PLAQUE": (256, 1496, 170, 256),
       "TV": (426, 1496, 300, 170), "PINBALL": (726, 1496, 150, 170), "SKEE": (876, 1496, 148, 170), "FLYER": (1024, 1500, 256, 256),
       "ADA": (1280, 1580, 256, 256), "YESOPEN": (1536, 1580, 160, 160), "GRILLE": (1696, 1580, 256, 256), "NUMBER": (1280, 1500, 160, 64)}
SWATCH = {n: i for i, n in enumerate(["white", "warm", "amber", "red", "pink", "blue", "green", "violet", "ice", "teal", "felt", "black"])}
MATS = {"TB_TrimInterior": None, "TB_Signage": None, "TB_Ground": None, "TB_GlassClear": None}

# ------------------------------------------------------------------------------------------------ mesh buckets
BUCKETS, OBJ = {}, "Toms_Building"


class Bucket:
    def __init__(self):
        self.v, self.f, self.uv, self.c, self.s = [], [], [], [], []


def emit(mat, pts, uvs, col, faces=None, smooth=False):
    b = BUCKETS.setdefault((OBJ, mat), Bucket()); i = len(b.v)
    b.v += [tuple(map(float, p)) for p in pts]; b.uv += [tuple(map(float, q)) for q in uvs]
    b.c += [tuple(col)] * len(pts) if isinstance(col[0], (int, float)) else [tuple(c) for c in col]
    for f in faces or [range(len(pts))]:                # fans, not n-gons: Blender has no tangents for n-gons
        for q in [f] if len(f) <= 4 else [(f[0], f[k], f[k + 1]) for k in range(1, len(f) - 1)]: b.f.append(tuple(i + k for k in q)); b.s.append(smooth)


def normal(p):
    """Newell normal; its length is twice the area."""
    n = np.zeros(3)
    for a, b in zip(p, list(p[1:]) + [p[0]]):
        n += np.cross(a, b)
    return n


def _split(P, t, lo, hi):
    """Clip a convex polygon (rows of xyz + rgba) to lo <= t <= hi."""
    for sgn, lim in ((1, lo), (-1, hi)):
        Q, q = [], []
        for i in range(len(P)):
            j = (i + 1) % len(P); a, b = sgn * (t[i] - lim), sgn * (t[j] - lim)
            if a >= 0: Q.append(P[i]); q.append(t[i])
            if a * b < 0:
                k = a / (a - b); Q.append(P[i] + (P[j] - P[i]) * k); q.append(t[i] + (t[j] - t[i]) * k)
        P, t = Q, q
        if len(P) < 3: return [], []
    return P, t


def band_face(bands, rows, mat, name, pts, col, out, axis, tr, fit=None):
    px, hm, wm, rep = bands[name]; y0, y1 = rows[name]
    pts = [V(*p) for p in pts]; n = normal(pts)
    if np.linalg.norm(n) < 2e-6: return
    if out is not None and n @ out < 0:
        pts.reverse(); n = -n
        if not isinstance(col[0], (int, float)): col = list(col)[::-1]
    n = unit(n)
    if axis is not None: s = unit(V(*axis) - n * (V(*axis) @ n))
    elif abs(n[1]) > .8: s = V(1, 0, 0)
    else: s = unit(np.cross(UP, n))
    t_ax = np.cross(n, s); S = [float(p @ s) / wm for p in pts]; off = math.floor(min(S)); tt = [float(p @ t_ax) for p in pts]
    cols = [col] * len(pts) if isinstance(col[0], (int, float)) else col
    vv = lambda t: 1 - (y1 - 1.5 - min(max(t, 0), 1) * (y1 - y0 - 3)) / N
    if rep and tr is None:
        R = [np.r_[p, c, u - off] for p, c, u in zip(pts, cols, S)]; T = [t / hm for t in tt]
        for k in range(math.floor(min(T) + 1e-6), math.ceil(max(T) - 1e-6)):
            P, q = _split(R, T, k, k + 1)
            if len(P) >= 3 and np.linalg.norm(normal([a[:3] for a in P])) > 2e-6:
                emit(mat, [a[:3] for a in P], [(a[7], vv(t - k)) for a, t in zip(P, q)], [a[3:7] for a in P])
    else:
        lo, hi = min(tt), max(tt); a, b = tr or (0, 1)
        emit(mat, pts, [(u - off, vv(a + (b - a) * (t - lo) / max(hi - lo, 1e-6))) for u, t in zip(S, tt)], cols)


def T(name, pts, col=WHITE, out=None, axis=None, tr=None):
    """Flat convex polygon in a trim band. out: a vector the visible side must face, otherwise counter-clockwise is trusted."""
    band_face(BANDS, ROWS, "TB_TrimInterior", name, pts, col, None if out is None else V(*out), axis, tr)


def G(name, pts, col=WHITE, out=(0, 1, 0), axis=None):
    band_face(GBANDS, GROWS, "TB_Ground", name, pts, col, V(*out), axis, None)


def S(region, pts, col=WHITE, sub=(0, 0, 1, 1)):
    """Signage quad: pts bottom-left, bottom-right, top-right, top-left as read."""
    x, y, w, h = REG[region]; m = 1.5
    u = lambda a: (x + m + (w - 2 * m) * a) / N; v = lambda b: 1 - (y + h - m - (h - 2 * m) * b) / N
    emit("TB_Signage", pts, [(u(sub[0]), v(sub[1])), (u(sub[2]), v(sub[1])), (u(sub[2]), v(sub[3])), (u(sub[0]), v(sub[3]))], col)


def E(sw, pts, out=None, faces=None, smooth=False, col=WHITE):
    """Glowing polygon in one flat swatch colour."""
    pts = [V(*p) for p in pts]
    if out is not None and normal(pts) @ V(*out) < 0: pts.reverse()
    emit("TB_Signage", pts, [((SWATCH[sw] * 64 + 32) / N, 1 - (1752 + 32) / N)] * len(pts), col, faces, smooth)


def glass(pts, out):
    pts = [V(*p) for p in pts]
    if normal(pts) @ V(*out) < 0: pts.reverse()
    emit("TB_GlassClear", pts, [(0, 0), (1, 0), (1, 1), (0, 1)][:len(pts)] + [(0, 0)] * max(0, len(pts) - 4), WHITE)


def box(name, c, size, col=WHITE, yaw=0.0, skip="", R=None, fn=None):
    """Box at centre c. skip: any of b t n(-z) s(+z) w(-x) e(+x)."""
    R = rot_y(yaw) if R is None else R; h = np.array(size) / 2; c = V(*c); fn = fn or T
    q = lambda *a: c + R @ (np.array(a) * h)
    sides = {"s": [(-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)], "n": [(1, -1, -1), (-1, -1, -1), (-1, 1, -1), (1, 1, -1)],
             "e": [(1, -1, 1), (1, -1, -1), (1, 1, -1), (1, 1, 1)], "w": [(-1, -1, -1), (-1, -1, 1), (-1, 1, 1), (-1, 1, -1)],
             "t": [(-1, 1, 1), (1, 1, 1), (1, 1, -1), (-1, 1, -1)], "b": [(-1, -1, -1), (1, -1, -1), (1, -1, 1), (-1, -1, 1)]}
    nrm = {"s": (0, 0, 1), "n": (0, 0, -1), "e": (1, 0, 0), "w": (-1, 0, 0), "t": (0, 1, 0), "b": (0, -1, 0)}
    for k, p in sides.items():
        if k not in skip:
            ax = R @ V(1, 0, 0) if k in "tb" else None
            fn(name, [q(*a) for a in p], col, out=R @ V(*nrm[k]), axis=ax)


def beam(name, a, b, w, h, col=WHITE, ends=False):
    """Rectangular bar from a to b."""
    a, b = V(*a), V(*b); d = unit(b - a); s = unit(np.cross(d, UP if abs(d[1]) < .95 else V(1, 0, 0))); u = np.cross(s, d)
    box(name, (a + b) / 2, (w, h, float(np.linalg.norm(b - a))), col, skip="" if ends else "ns", R=np.c_[s, u, -d])


def cyl(name, a, b, r0, r1, n, col=WHITE, cap=True, sw=None, cap0=False):
    """Round bar or cone with shared side vertices. sw: a glowing swatch instead of a trim band."""
    a, b = V(*a), V(*b); w = unit(b - a); u = unit(np.cross(V(1, 0, 0) if abs(w[0]) < .9 else UP, w)); v = np.cross(w, u)
    ring = lambda c, r: [c + r * (math.cos(2 * math.pi * i / n) * u + math.sin(2 * math.pi * i / n) * v) for i in range(n)]
    A, C = ring(a, r0), ring(b, r1)
    if r1 <= 0: P, fs = A + [b], [(i, (i + 1) % n, n) for i in range(n)]
    elif r0 <= 0: P, fs = C + [a], [(n, (i + 1) % n, i) for i in range(n)]
    else: P, fs = A + C, [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)]
    if sw: E(sw, P, faces=fs, smooth=True)
    else:
        y0, y1 = ROWS[name]; wm = BANDS[name][2]; ys = [1 - (y1 - 3) / N, 1 - (y0 + 3) / N]; per = 2 * math.pi * max(r0, r1) / wm
        emit("TB_TrimInterior", P, [(abs(2 * (i % n) / n - 1) * per * .5, ys[i // n]) for i in range(len(P))], col, fs, True)
    for ok, R_, r, d in ((cap, C, r1, w), (cap0, A, r0, -w)):
        if ok and r > 0: E(sw, R_, d) if sw else T(name, R_, col, d)


class Wall:
    """p0 -> p1 runs left to right as seen from outside. u along the wall, v in world height, d outward."""
    def __init__(s, p0, p1):
        s.o = V(p0[0], 0, p0[1]); d = V(p1[0] - p0[0], 0, p1[1] - p0[1])
        s.L = float(np.linalg.norm(d)); s.u = d / s.L; s.n = V(-s.u[2], 0, s.u[0])

    def p(s, u, v, d=0.0):
        return s.o + s.u * u + s.n * d + V(0, v, 0)

    def r(s, u0, u1, v0, v1, d=0.0):
        return [s.p(u0, v0, d), s.p(u1, v0, d), s.p(u1, v1, d), s.p(u0, v1, d)]

    def q(s, name, u0, u1, v0, v1, d=0.0, col=WHITE, tr=None):
        T(name, s.r(u0, u1, v0, v1, d), col, tr=tr)

    def b(s, name, u0, u1, v0, v1, d0, d1, col=WHITE, ends=True, top=True, bottom=False):
        s.q(name, u0, u1, v0, v1, d1, col)
        if ends:
            for u, o in ((u0, -s.u), (u1, s.u)): T(name, [s.p(u, v0, d0), s.p(u, v0, d1), s.p(u, v1, d1), s.p(u, v1, d0)], mul(col, .94), o)
        if top: T(name, [s.p(u0, v1, d1), s.p(u1, v1, d1), s.p(u1, v1, d0), s.p(u0, v1, d0)], col, UP, s.u)
        if bottom: T(name, [s.p(u0, v0, d1), s.p(u1, v0, d1), s.p(u1, v0, d0), s.p(u0, v0, d0)], mul(col, .8), -UP, s.u)

    def run(s, name, prof, e0, e1, col=WHITE):
        """Sweep a (d, v) profile along the wall; e0/e1: how far each end grows per metre of d, for mitres."""
        for (d0, v0), (d1, v1) in zip(prof, prof[1:]):
            T(name, [s.p(-d0 * e0, v0, d0), s.p(s.L + d0 * e1, v0, d0), s.p(s.L + d1 * e1, v1, d1), s.p(-d1 * e0, v1, d1)], col, axis=s.u)


W_S, W_E, W_N, W_W, W_C = Wall(SW_, S1), Wall(SE1, NE), Wall(NE, NW), Wall(NW, SW_), Wall(S1, SE1)

# ------------------------------------------------------------------------------------------------ markers
MARK = []


def mark(kind, pos, R=None, scale=(1, 1, 1)):
    MARK.append((f"{kind}_{len(MARK):03d}", tuple(map(float, pos)), np.eye(3) if R is None else np.array(R, float), tuple(map(float, scale))))


def solid_wall(w, u0, u1, v0, v1, d0, d1, kind="BOX"):
    mark(kind, w.p((u0 + u1) / 2, (v0 + v1) / 2, (d0 + d1) / 2), np.c_[w.u, UP, w.n], (u1 - u0, v1 - v0, d1 - d0))


# ------------------------------------------------------------------------------------------------ facade parts
def pilaster(w, u0, u1, plaque=True):
    d = .14; base = Y_TILE - .66
    w.b("BRICK", u0, u1, base, Y_FRIEZE, -.20, d, top=False)
    w.b("BRICK", u0 - .025, u1 + .025, base, F + .02, d, d + .03, mul(WHITE, .86))
    if plaque:                                          # cast-stone cartouche with a raised shield
        m, h = (u0 + u1) / 2, .31; v0, v1 = 49.99, 50.66
        w.b("PAINT", m - h, m + h, v0, v1, d, d + .07, CASTW, bottom=True)
        S("SHIELD", w.r(m - h, m + h, v0, v1, d + .074))
        c = (v0 + v1) / 2; pts = [(-.15, .22), (-.17, -.02), (0, -.25), (.17, -.02), (.15, .22)]
        for (a, b), (e, f) in zip(pts, pts[1:] + pts[:1]):
            T("PAINT", [w.p(m + a, c + b, d + .07), w.p(m + e, c + f, d + .07), w.p(m + e * .8, c + f * .8, d + .12), w.p(m + a * .8, c + b * .8, d + .12)], CASTW, w.n * .2 + w.u * (a + e) + UP * (b + f))
        T("PAINT", [w.p(m + a * .8, c + b * .8, d + .12) for a, b in pts], mul(CASTW, 1.06), w.n)


def transom(w, u0, u1):
    """Charcoal lintel, ochre grooved panels with a rail, up to the brick frieze."""
    w.b("PAINT", u0, u1, Y_HEAD, Y_PANEL, -.14, .03, CHAR, ends=False, bottom=True)
    w.q("PANEL", u0, u1, Y_PANEL, Y_FRIEZE + .03, -.02)
    w.b("PAINT", u0, u1, Y_PANEL + .40, Y_PANEL + .45, -.02, .03, OCHRE, ends=False)
    for k in range(1, 3):
        u = u0 + (u1 - u0) * k / 3; w.b("PAINT", u - .025, u + .025, Y_PANEL, Y_FRIEZE, -.02, .025, mul(OCHRE, .9), top=False)


def bulkhead(w, u0, u1):
    w.q("TILE", u0, u1, Y_TILE - .62, Y_TILE, -.05); T("PAINT", [w.p(u0, Y_TILE, -.05), w.p(u1, Y_TILE, -.05), w.p(u1, Y_TILE, -.10), w.p(u0, Y_TILE, -.10)], BLACK, UP)
    w.q("PAINT", u0, u1, Y_TILE, Y_SILL - .07, -.09, [mul(OCHRE, .84)] * 2 + [OCHRE] * 2)


def curtain(w, u0, u1, d=-.17, h=.44):
    k = min(1.0, (u1 - u0) / 1.6); a = RNG.random() * (1 - k); S("CURTAIN", w.r(u0, u1, Y_SILL + .01, Y_SILL + h, d), sub=(a, 0, a + k, 1))
    w.b("METAL", u0 - .04, u1 + .04, Y_SILL + h - .02, Y_SILL + h, d, d + .02, BRASS, ends=False)


def window(w, u0, u1, n, curtains=(), frame=ALU):
    """Plate glass in an aluminium frame on a dark-bronze mullion grid. curtains: (light, from, to) fractions."""
    bulkhead(w, u0, u1)
    w.b("PAINT", u0, u1, Y_SILL - .07, Y_SILL, -.16, .03, CHAR, ends=False, bottom=True)
    step = (u1 - u0) / n
    for i in range(n):
        a = u0 + i * step; glass(w.r(a, a + step, Y_SILL, Y_HEAD, -.10), w.n)
    for i in range(n + 1):
        u = u0 + i * step; a, b = max(u0, u - .03), min(u1, u + .03); w.b("METAL", a, b, Y_SILL, Y_HEAD, -.14, -.05, frame if 0 < i < n else BRONZE, top=False)
    for v0, v1 in ((Y_SILL, Y_SILL + .045), (Y_HEAD - .05, Y_HEAD)): w.b("METAL", u0, u1, v0, v1, -.14, -.06, BRONZE, ends=False)
    for i, a, b in curtains: curtain(w, u0 + (i + a) * step + .03, u0 + (i + b) * step - .03)


def leaf(w, u0, u1, v0, v1, d, frame, crossed=False, kick=.28):
    """Glazed door leaf."""
    for a, b in ((u0, u0 + .09), (u1 - .09, u1)): w.b("METAL", a, b, v0, v1, d - .05, d, frame, top=False)
    w.b("METAL", u0 + .09, u1 - .09, v1 - .10, v1, d - .05, d, frame, ends=False, bottom=True); w.b("METAL", u0 + .09, u1 - .09, v0, v0 + kick, d - .05, d, frame, ends=False)
    glass(w.r(u0 + .09, u1 - .09, v0 + kick, v1 - .10, d - .025), w.n); m = (u0 + u1) / 2
    w.b("METAL", u0 + .05, u1 - .05, v0 + .98, v0 + 1.03, d + .02, d + .06, CHROME, bottom=True)
    if crossed:                                         # the crossed muntins of the Division door
        for s in (-1, 1): beam("PAINT", w.p(m - s * .30, v0 + 1.15, d - .01), w.p(m + s * .30, v1 - .18, d - .01), .035, .03, frame)


def doorway(w, u0, u1, depth, frame, crossed=False, steps=0):
    """Recessed entry: charcoal reveals, floor, door, transom light and quarry-tile steps."""
    walk = float(dem(*w.p((u0 + u1) / 2, 0, .4)[[0, 2]])) + WALK; top = Y_HEAD; leaf_top = F + 2.12
    for u, o in ((u0, w.u), (u1, -w.u)): T("PAINT", [w.p(u, walk - .1, 0), w.p(u, walk - .1, -depth), w.p(u, top, -depth), w.p(u, top, 0)], CHAR, o)
    T("PAINT", [w.p(u0, top, 0), w.p(u1, top, 0), w.p(u1, top, -depth), w.p(u0, top, -depth)], mul(CHAR, .8), -UP)
    T("PAINT", [w.p(u0, F, -.02), w.p(u1, F, -.02), w.p(u1, F, -depth), w.p(u0, F, -depth)], QUARRY, UP); w.q("PAINT", u0, u1, walk - .1, F, -.02, mul(QUARRY, .8))
    for i in range(steps):                              # lower tread in front of the wall
        w.b("PAINT", u0 - .12, u1 + .03, walk - .1, walk + (F - walk) * .5, -.02, .30, QUARRY)
    leaf(w, u0 + .05, u1 - .05, F + .01, leaf_top, -depth, frame, crossed); w.b("PAINT", u0, u1, leaf_top, leaf_top + .07, -depth - .05, -depth + .03, frame, ends=False, bottom=True)
    glass(w.r(u0, u1, leaf_top + .07, top, -depth), w.n); mark("SILL", w.p((u0 + u1) / 2, F, 0), np.c_[w.u, UP, w.n], (u1 - u0, 1, 1))


def awning(w, u0, u1, text_at):
    """Black canvas shed awning with a lettered valance."""
    d1, vt, ve, vb = 1.08, 49.93, 49.22, 48.90; n = max(2, round((u1 - u0) / 2.6)); us = np.linspace(u0, u1, n + 1)
    for a, b in zip(us, us[1:]):
        m = (a + b) / 2; sag = .025                     # canvas sags between its ribs
        for x, y, sx, sy in ((a, m, 0, sag), (m, b, sag, 0)):
            T("CANVAS", [w.p(x, ve, d1), w.p(y, ve, d1), w.p(y, (ve + vt) / 2 - sy, d1 / 2), w.p(x, (ve + vt) / 2 - sx, d1 / 2)], WHITE, w.n + UP)
            T("CANVAS", [w.p(x, (ve + vt) / 2 - sx, d1 / 2), w.p(y, (ve + vt) / 2 - sy, d1 / 2), w.p(y, vt, .02), w.p(x, vt, .02)], mul(WHITE, 1.1), w.n + UP)
    T("CANVAS", [w.p(u0, ve, d1 - .01), w.p(u1, ve, d1 - .01), w.p(u1, vt - .01, .02), w.p(u0, vt - .01, .02)], mul(WHITE, .6), -w.n - UP)
    w.q("CANVAS", u0, u1, vb, ve, d1, mul(WHITE, .92)); T("CANVAS", w.r(u0, u1, vb, ve, d1 - .01), mul(WHITE, .6), -w.n)
    for u, o in ((u0, -w.u), (u1, w.u)): T("CANVAS", [w.p(u, vb, d1), w.p(u, ve, d1), w.p(u, vt, .02), w.p(u, vb + .32, .02)], mul(WHITE, .9), o)
    for c in text_at: S("VALANCE", w.r(c - 3.35, c + 3.35, vb + .005, ve - .005, d1 + .006))


def downspout(w, u, foot):
    c = srgb(150, 104, 62); P = [w.p(u, 51.52, .40), w.p(u, 51.34, .36), w.p(u, 51.08, .08), w.p(u, foot, .08)]
    for a, b in zip(P, P[1:]): cyl("PAINT", a, b, .042, .042, 5, c, cap=False)


# ------------------------------------------------------------------------------------------------ the two street fronts
def build_fronts():
    global OBJ
    OBJ = "Toms_Building"
    # --- SE Division: boarded kitchen bay, door bay 3871, picture-window bay (west to east)
    w = W_S; P = [(0, .62), (4.30, 4.92), (8.72, 9.34), (15.47, w.L)]
    for a, b in P: pilaster(w, a, b)
    bulkhead(w, .62, 4.30); w.q("PANEL", .62, 4.30, Y_SILL - .07, Y_HEAD, -.05, mul(WHITE, .95))
    w.b("PAINT", .62, 4.30, Y_SILL - .07, Y_SILL - .02, -.05, .02, OCHRE, ends=False)
    for a, b in ((1.05, 1.50), (1.80, 2.45)):           # small high kitchen lights
        w.b("PAINT", a - .04, b + .04, F + 1.72, F + 2.36, -.05, .0, CHAR, bottom=True); S("GRILLE", w.r(a, b, F + 1.76, F + 2.32, .004), mul(WHITE, .5))
    window(w, 4.92, 7.42, 2, ((0, .05, .95), (1, .05, .95))); S("YESOPEN", w.r(6.95, 7.30, Y_SILL + .05, Y_SILL + .40, -.07))
    doorway(w, 7.42, 8.72, .95, CHAR, True, 1); S("NUMBER", w.r(6.98, 7.32, Y_SILL - .20, Y_SILL - .07, -.085))
    S("PLAQUE", w.r(8.86, 9.20, F + 1.10, F + 1.62, .156)); w.b("METAL", 8.84, 9.22, F + 1.08, F + 1.64, .14, .146, BLACK, bottom=True)
    window(w, 9.34, 15.47, 4, ((0, .0, 1), (1, .0, .34), (1, .72, 1), (2, .0, .24), (3, .30, .95)))
    S("SPECIAL", w.r(14.02, 15.34, Y_SILL + .04, Y_SILL + .57, -.045)); w.b("METAL", 13.99, 15.37, Y_SILL + .01, Y_SILL + .60, -.06, -.05, BLACK)
    for a, b in ((.62, 4.30), (4.92, 8.72), (9.34, 15.47)): transom(w, a, b)
    w.q("FRIEZE", 0, w.L, Y_FRIEZE, Y_CORN, .02); awning(w, .72, 15.40, (4.45, 11.9))
    # --- SE Chavez: two diner bays, the off-track-betting bay, the bar door bay and the bar window bay (south to north)
    w = W_E; P = [(0, .95), (6.55, 7.17), (12.77, 13.39), (18.35, 18.97), (24.60, 25.22), (30.50, w.L)]
    for a, b in P: pilaster(w, a, b)
    window(w, .95, 6.55, 4, ((0, .05, .95), (1, .0, .30), (2, .70, 1), (3, .05, .95))); S("SPECIAL", w.r(5.24, 6.46, Y_SILL + .04, Y_SILL + .53, -.045))
    window(w, 7.17, 12.77, 4, ((0, .05, .95), (1, .0, .28), (2, .72, 1), (3, .05, .95))); window(w, 13.39, 18.35, 3, ((0, .05, .95), (2, .05, .95)))
    window(w, 18.97, 22.90, 3, (), BRONZE); doorway(w, 22.90, 24.60, .70, ALU); window(w, 25.22, 30.50, 4, (), BRONZE)
    for (a0, a), (b, b1) in zip(P, P[1:]): transom(w, a, b)
    w.q("FRIEZE", 0, w.L, Y_FRIEZE, Y_CORN, .02); awning(w, 1.0, 30.45, (10.2, 21.0))
    for u in (7.32, 19.12): downspout(w, u, 49.88)       # they drop behind the awning
    # --- soldier course, ochre cove, black gutter; mitred at SE Division / west, cut square at the tower
    for w, e0, e1 in ((W_S, 1, 0), (W_E, 0, 0), (W_W, 0, 1)):
        w.run("PAINT", [(.02, Y_CORN - .02), (.10, Y_CORN + .03), (.13, Y_CORN + .12), (.34, Y_CORN + .25)], e0, e1, OCHRE)
        w.run("METAL", [(.34, Y_CORN + .22), (.48, Y_CORN + .22), (.50, Y_EAVE + .02), (.40, Y_EAVE + .02)], e0, e1, BLACK)
    for w, u, o in ((W_S, W_S.L, W_S.u), (W_E, 0, -W_E.u), (W_E, W_E.L, W_E.u), (W_W, 0, -W_W.u)):
        pr = [(-.05, Y_CORN), (.10, Y_CORN + .03), (.48, Y_CORN + .22), (.50, Y_EAVE + .02), (.42, Y_EAVE + .03), (-.05, Y_EAVE + .20)]
        T("PAINT", [w.p(u, v, d) for d, v in pr], mul(OCHRE, .8), o)
    # --- west and north: painted tan stucco over the block, service door, lamps, ladder
    for w in (W_W, W_N):
        top = Y_CORN if w is W_W else Y_EAVE; low = 46.35
        for a, b in zip(np.linspace(0, w.L, 4), np.linspace(0, w.L, 4)[1:]): w.q("STUCCO", a, b, low, top, 0, [mul(TAN, .80)] * 2 + [TAN] * 2)
        w.b("PAINT", 0, w.L, low, F + .32, 0, .03, srgb(112, 78, 54), ends=True)
    w = W_W
    for u, h in ((27.5, 1.05), (9.0, 1.0)):
        g = float(dem(*w.p(u, 0, .3)[[0, 2]])) + LOT; w.b("PAINT", u - h / 2 - .07, u + h / 2 + .07, g, g + 2.2, 0, .05, CHAR); w.q("METAL", u - h / 2, u + h / 2, g + .03, g + 2.1, .055, mul(CHAR, 1.5)); w.b("METAL", u + .3, u + .42, g + .95, g + 1.03, .055, .12, CHROME, bottom=True)
        w.b("METAL", u - .12, u + .12, g + 2.45, g + 2.68, 0, .16, BRONZE); E("warm", [w.p(u - .10, g + 2.445, .02), w.p(u + .10, g + 2.445, .02), w.p(u + .10, g + 2.445, .15), w.p(u - .10, g + 2.445, .15)], -UP)
    for u in (16.5, 32.6): downspout(w, u, 46.75)
    w.b("METAL", 21.0, 21.55, F + .5, F + 1.3, 0, .18, GALV, bottom=True); w.b("METAL", 21.9, 22.5, F + .3, F + 1.25, 0, .22, mul(GALV, .8), bottom=True)
    for u in (5.0, 13.5, 24.0): S("GRILLE", w.r(u - .3, u + .3, 50.0, 50.5, .01))
    w = W_N; w.b("METAL", -.05, w.L + .05, Y_EAVE, Y_EAVE + .07, -.34, .05, mul(CHAR, 1.2), bottom=True)
    for u in (16.6, 17.06): beam("METAL", w.p(u, F + .6, .16), w.p(u, Y_EAVE + .95, .16), .05, .05, GALV, True)
    for i in range(14): beam("METAL", w.p(16.6, F + .8 + i * .31, .16), w.p(17.06, F + .8 + i * .31, .16), .028, .028, GALV)
    for u in (4.5, 11.0): w.b("METAL", u - .17, u + .17, 50.35, 50.6, 0, .2, BRONZE); E("warm", [w.p(u - .15, 50.345, .02), w.p(u + .15, 50.345, .02), w.p(u + .15, 50.345, .19), w.p(u - .15, 50.345, .19)], -UP)


# ------------------------------------------------------------------------------------------------ Spanish tile
CLAYS = [srgb(186, 98, 66), srgb(170, 84, 56), srgb(196, 116, 80), srgb(146, 72, 54), srgb(120, 64, 54), srgb(98, 58, 52), srgb(204, 132, 98)]
GLAZE = [srgb(84, 122, 102), srgb(70, 106, 110), srgb(126, 138, 98)]


def clay():
    return mul(RNG.choice(GLAZE) if RNG.random() < .11 else RNG.choice(CLAYS), RNG.uniform(.85, 1.12))


def barrel(p0, p1, side, nrm, r, col, lip=True, seg=3, rise=.85, drop=0.0):
    """One half-round clay tile from its lower end p0 to p1, tapering a little uphill."""
    p0, p1 = V(*p0) + nrm * drop, V(*p1); off = [(math.cos(math.pi * k / seg), math.sin(math.pi * k / seg) * rise) for k in range(seg + 1)]
    A = [p0 + (side * a + nrm * b) * r for a, b in off]; B = [p1 + (side * a + nrm * b) * r * .86 for a, b in off]; n = seg + 1
    y0, y1 = ROWS["CLAY"]; u = RNG.random(); va, vb = 1 - (y1 - 3) / N, 1 - (y0 + 3) / N
    fs = [(k, k + 1, n + k + 1, n + k) for k in range(seg)]; P = A + B
    if normal([P[i] for i in fs[seg // 2]]) @ nrm < 0: fs = [f[::-1] for f in fs]
    emit("TB_TrimInterior", P, [(u + k * .012, va) for k in range(n)] + [(u + k * .012, vb) for k in range(n)], [mul(col, .80)] * n + [col] * n, fs, True)
    if lip: T("CLAY", A, mul(col, .45), V(*p0) - V(*p1))


def pent(w, a0, a1, lo, hi, pitch, courses):
    """Tile pent along a street front. lo/hi: the end is cut on the 45-degree line (hip or tower flank)."""
    slope = unit(w.n * (D_RIDGE - D_EAVE) + UP * (Y_RIDGE - Y_EAVE)); nrm = unit(np.cross(w.u, slope)); nrm = nrm if nrm[1] > 0 else -nrm
    at = lambda a, d, h=0.0: w.p(a, Y_EAVE + (D_EAVE - d) / (D_EAVE - D_RIDGE) * (Y_RIDGE - Y_EAVE), d) + nrm * h
    e0 = a0 if not lo else max(a0, -D_EAVE); r0 = -D_RIDGE if lo else a0; r1 = w.L + D_RIDGE if hi else a1
    T("CLAY", [at(e0, D_EAVE), at(a1, D_EAVE), at(r1, D_RIDGE), at(r0, D_RIDGE)], mul(CLAYS[4], .55), nrm)
    n = round((a1 - e0) / pitch); pitch = (a1 - e0) / n
    for i in range(n):
        a = e0 + pitch * (i + .5); top = D_RIDGE
        if lo: top = max(top, -a)
        if hi: top = max(top, -(w.L - a))
        span = D_EAVE + .05 - top; k = max(1, math.ceil(span / ((D_EAVE - D_RIDGE + .05) / courses) - .15))
        if span < .10: continue
        for c in range(k): barrel(at(a, D_EAVE + .05 - span * c / k), at(a, D_EAVE + .05 - span * (c + 1) / k), w.u, nrm, pitch * .36, clay(), drop=.028 if courses > 1 else 0)
    n = max(1, round((r1 - r0) / 1.1))                  # ridge caps, then the back of the parapet
    for i in range(n): barrel(at(r0 + (r1 - r0) * i / n, D_RIDGE, .03), at(r0 + (r1 - r0) * (i + 1) / n + .05, D_RIDGE, .03), -w.n, UP, .12, clay(), lip=False, drop=.015)
    T("PAINT", [w.p(r1, Y_ROOF - .02, D_RIDGE - .06), w.p(r0, Y_ROOF - .02, D_RIDGE - .06), w.p(r0, Y_RIDGE + .02, D_RIDGE - .06), w.p(r1, Y_RIDGE + .02, D_RIDGE - .06)], mul(GALV, .9), -w.n)
    return at, nrm


def build_roof():
    global OBJ
    OBJ = "Toms_Roof"
    at_s, n_s = pent(W_S, -D_EAVE, W_S.L, True, True, .30, 3); pent(W_E, 0, W_E.L, True, False, .30, 3); at_w, n_w = pent(W_W, 0, W_W.L + D_EAVE, False, True, .31, 1)
    a, b = at_s(-D_EAVE, D_EAVE, .05), at_s(-D_RIDGE, D_RIDGE, .05); hip = unit(b - a); side = unit(np.cross(hip, UP))       # SW hip
    for i in range(5): barrel(a + (b - a) * i / 5, a + (b - a) * (i + 1) / 5, side, unit(np.cross(side, hip)) if np.cross(side, hip)[1] > 0 else -unit(np.cross(side, hip)), .12, clay(), lip=i == 0, drop=.02)
    for w, u, o in ((W_E, W_E.L, W_E.u), (W_W, 0, -W_W.u)): T("PAINT", [w.p(u, Y_EAVE, D_EAVE), w.p(u, Y_RIDGE, D_RIDGE), w.p(u, Y_EAVE - .1, D_RIDGE)], mul(OCHRE, .85), o)
    # --- silver-coated flat roof inside the pents
    x0, x1, z0, z1 = NW[0] + 1.14, NE[0] - 1.14, NW[1] + .30, SW_[1] - 1.14
    for a, b in ((x0, (x0 + x1) / 2), ((x0 + x1) / 2, x1)): G("ROOF", [(a, Y_ROOF, z0), (b, Y_ROOF, z0), (b, Y_ROOF, z1), (a, Y_ROOF, z1)])
    T("PAINT", [(x0, Y_ROOF, z0), (x1, Y_ROOF, z0), (x1, Y_EAVE, z0), (x0, Y_EAVE, z0)], GALV, (0, 0, 1))
    tower()
    # --- units where the 2024 ortho shows them
    def unit_(x, z, sx, sz, h=.95):
        box("WOOD", (x, Y_ROOF + .08, z), (sx + .1, .16, sz + .1), mul(WOODC, .7), skip="b"); y = Y_ROOF + .16; box("METAL", (x, y + h / 2, z), (sx, h, sz), srgb(196, 192, 178), skip="b"); box("METAL", (x, y + h + .02, z), (sx + .06, .05, sz + .06), GALV)
        S("GRILLE", [(x + sx / 2 + .006, y + .12, z + sz * .42), (x + sx / 2 + .006, y + .12, z - sz * .42), (x + sx / 2 + .006, y + h - .1, z - sz * .42), (x + sx / 2 + .006, y + h - .1, z + sz * .42)])
        S("GRILLE", [(x - sx * .4, y + .12, z + sz / 2 + .006), (x + sx * .4, y + .12, z + sz / 2 + .006), (x + sx * .4, y + h - .1, z + sz / 2 + .006), (x - sx * .4, y + h - .1, z + sz / 2 + .006)])
        cyl("METAL", (x, y + h + .04, z), (x, y + h + .12, z), min(sx, sz) * .36, min(sx, sz) * .36, 10, mul(GALV, .8)); cyl("PAINT", (x - sx / 2 - .3, Y_ROOF + .1, z), (x - sx / 2, y + .3, z), .035, .035, 4, BLACK, cap=False)
    unit_(-47.7, 613.8, 1.5, 2.2); unit_(-47.9, 626.1, 1.6, 1.6); unit_(-45.3, 634.1, 1.5, 1.1, .8)
    # --- kitchen exhaust: stainless duct rising to an upblast fan with its grease cup
    x, z = -51.6, 635.4; y = Y_ROOF; box("METAL", (x + 1.5, y + .36, z), (2.6, .42, .46), CHROME, skip="w"); box("METAL", (x, y + .36, z), (.72, .72, .72), CHROME, skip="b")
    for k in (.8, 1.7): box("METAL", (x + k + .4, y + .36, z), (.05, .47, .51), GALV); box("METAL", (x + k + .4, y + .08, z), (.1, .16, .5), GALV, skip="bt")
    cyl("METAL", (x, y + .72, z), (x, y + .98, z), .30, .30, 12, CHROME, cap=False); cyl("METAL", (x, y + .98, z), (x, y + 1.16, z), .34, .52, 12, CHROME, cap=False); cyl("METAL", (x, y + 1.16, z), (x, y + 1.42, z), .52, .46, 12, mul(CHROME, .9)); cyl("METAL", (x, y + 1.42, z), (x, y + 1.58, z), .18, .12, 8, GALV)
    box("METAL", (x - .5, y + .78, z), (.22, .16, .2), srgb(96, 78, 56))
    for px, pz, r, h in ((-53.0, 618.1, .17, .5), (-52.3, 609.4, .05, .6), (-45.5, 620.0, .05, .5), (-44.0, 612.6, .12, .35), (-48.6, 630.6, .10, .4)): cyl("METAL", (px, y, pz), (px, y + h, pz), r, r, 6, GALV); cyl("METAL", (px, y + h, pz), (px, y + h + .1, pz), r * 1.7, r * .4, 6, GALV, cap0=True)


def tower():
    """Square pebble-dash tower set on the chamfer, under a pyramid of tile. Its tip is the lidar maximum."""
    w = W_C; s = w.L; ev = 52.33; body = [w.p(0, 0), w.p(s, 0), w.p(s, 0, -s), w.p(0, 0, -s)]; c = sum(body) / 4; st = srgb(214, 184, 132)
    for i in (1, 2, 3):
        a, b = body[i], body[(i + 1) % 4]; T("STUCCO", [a + UP * (Y_ROOF - .05), b + UP * (Y_ROOF - .05), b + UP * ev, a + UP * ev], st, (a + b) / 2 - c)
    R = lambda k, y: [c + (p - c) * (1 + 2 * k / s) + UP * (y - c[1]) for p in body]
    for (k0, y0), (k1, y1), col in (((.0, ev - .16), (.10, ev - .08), OCHRE), ((.10, ev - .08), (.27, ev - .01), OCHRE), ((.27, ev - .03), (.34, ev - .03), BLACK), ((.34, ev - .03), (.35, ev + .11), BLACK)):
        A, B = R(k0, y0), R(k1, y1)
        for i in range(4): j = (i + 1) % 4; T("PAINT", [A[i], A[j], B[j], B[i]], col, unit((body[i] + body[j]) / 2 - c) - UP * .5, axis=A[j] - A[i])
    A = R(.31, ev + .11); apex = V(c[0], TOP - .17, c[2])
    for i in range(4):
        a, b = A[i], A[(i + 1) % 4]; e = unit(b - a); L = float(np.linalg.norm(b - a)); m = (a + b) / 2; up = apex - m; nrm = unit(np.cross(e, up)); nrm = nrm if nrm[1] > 0 else -nrm
        T("CLAY", [a, b, apex], mul(CLAYS[4], .55), nrm); k = 12
        for q in range(k):
            t = (q + .5) / k; f = 1 - abs(2 * t - 1); base = a + (b - a) * t - unit(up) * .04; n = 2 if f > .5 else 1
            for h in range(n): barrel(base + up * f * h / n, base + up * f * (h + 1) / n, e, nrm, L / k * .36, clay(), drop=.025)
        hip = apex - a; sd = unit(np.cross(hip, UP)); hn = unit(np.cross(sd, hip)); hn = hn if hn[1] > 0 else -hn
        for h in range(3): barrel(a + hip * h / 3 + hn * .03, a + hip * (h + 1) / 3 + hn * .03, sd, hn, .12, clay(), lip=h == 0, drop=.02)
    cyl("CLAY", apex - UP * .06, V(c[0], TOP, c[2]), .17, 0, 8, CLAYS[3])


# ------------------------------------------------------------------------------------------------ corner entry and sign
def build_corner():
    global OBJ
    OBJ = "Toms_Building"; w = W_C; L = w.L; uc = L / 2; hw = .72; spring, low = 48.72, 46.40; d = .10; st = srgb(214, 184, 132)
    walk = float(dem(*w.p(uc, 0, .4)[[0, 2]])) + WALK; step1, step2 = 49.78, 51.02; n = 8
    arc = [(uc - hw * math.cos(math.pi * i / n), spring + hw * math.sin(math.pi * i / n)) for i in range(n + 1)]
    w.q("STUCCO", -.028, .57, step1, 52.33, 0, st); w.q("STUCCO", L - .57, L + .028, step1, 52.33, 0, st); w.q("STUCCO", .57, L - .57, step2, 52.33, 0, st)
    Rb = lambda p: T("RED", [w.p(a, b, d) for a, b in p], WHITE, w.n)
    Rb([(0, low), (uc - hw, low), (uc - hw, spring), (0, spring)]); Rb([(uc + hw, low), (L, low), (L, spring), (uc + hw, spring)])
    Rb([(0, spring), (uc - hw, spring), (uc - hw, step1), (0, step1)]); Rb([(uc + hw, spring), (L, spring), (L, step1), (uc + hw, step1)])
    for (a, b), (e, f) in zip(arc, arc[1:]): Rb([(a, b), (e, f), (e, step1), (a, step1)])
    Rb([(.57, step1), (L - .57, step1), (L - .57, step2), (.57, step2)])
    for a, b, v in ((0, .57, step1), (L - .57, L, step1), (.57, L - .57, step2)): T("RED", [w.p(a, v, d), w.p(b, v, d), w.p(b, v, 0), w.p(a, v, 0)], mul(WHITE, 1.1), UP)
    for u, o in ((.57, -w.u), (L - .57, w.u)): T("RED", [w.p(u, step1, 0), w.p(u, step1, d), w.p(u, step2, d), w.p(u, step2, 0)], WHITE, o)
    for u, o in ((0, -w.u), (L, w.u)): T("RED", [w.p(u, low, -.2), w.p(u, low, d), w.p(u, step1, d), w.p(u, step1, -.2)], WHITE, o)
    ro = hw + .20                                       # brick voussoirs stand proud of the wall
    for i in range(n):
        t0, t1 = math.pi * i / n, math.pi * (i + 1) / n; q = lambda r, t, e: w.p(uc - r * math.cos(t), spring + r * math.sin(t), e); m = (t0 + t1) / 2; rad = -w.u * math.cos(m) + UP * math.sin(m)
        T("RED", [q(hw, t0, d + .035), q(hw, t1, d + .035), q(ro, t1, d + .035), q(ro, t0, d + .035)], mul(WHITE, .88 if i % 2 else 1.04), w.n, tr=(.0, .22))
        T("RED", [q(ro, t0, d), q(ro, t0, d + .035), q(ro, t1, d + .035), q(ro, t1, d)], WHITE, rad, tr=(0, .1)); T("RED", [q(hw, t0, -.42), q(hw, t0, d + .035), q(hw, t1, d + .035), q(hw, t1, -.42)], mul(WHITE, .6), -rad)
    for u, o in ((uc - hw, w.u), (uc + hw, -w.u)): T("RED", [w.p(u, low, -.42), w.p(u, low, d), w.p(u, spring, d), w.p(u, spring, -.42)], mul(WHITE, .62), o)
    e = -.42                                            # door, sidelights and the boarded fanlight
    T("PAINT", [w.p(a, b, e) for a, b in arc], OCHRE, w.n)
    for i in range(n):
        t0, t1 = math.pi * i / n, math.pi * (i + 1) / n; T("PAINT", [w.p(uc - r * math.cos(t), spring + r * math.sin(t), e + .03) for r, t in ((hw, t0), (hw, t1), (hw - .09, t1), (hw - .09, t0))], CHAR, w.n)
    w.b("PAINT", uc - hw, uc + hw, spring - .10, spring + .04, e - .05, e + .05, CHAR, ends=False, bottom=True)
    for a, b in ((uc - hw, uc - .48), (uc + .48, uc + hw)): w.b("PAINT", a, b, walk - .05, spring - .1, e - .05, e + .03, CHAR, top=False)
    leaf(w, uc - .48, uc + .48, walk + .03, spring - .10, e + .01, ALU, kick=.55); w.q("PAINT", uc - .39, uc + .39, walk + .10, walk + .56, e + .022, OCHRE)
    S("CURTAIN", w.r(uc - .39, uc + .05, walk + .62, spring - .22, e - .06), sub=(.1, 0, .5, 1)); T("PAINT", [w.p(uc - hw, walk + .02, e), w.p(uc + hw, walk + .02, e), w.p(uc + hw, walk + .02, d + .25), w.p(uc - hw, walk + .02, d + .25)], mul(QUARRY, .8), UP); w.q("PAINT", uc - hw, uc + hw, walk - .1, walk + .02, d + .25, mul(QUARRY, .7))
    for u in (.285, L - .285):                          # cast shells on the two steps
        for i in range(6):
            t0, t1 = math.pi * i / 6, math.pi * (i + 1) / 6; m = (t0 + t1) / 2; P = lambda r, t, x: w.p(u + r * math.cos(t), step1 + .01 + r * math.sin(t), x)
            for a, b in ((t0, m), (m, t1)): T("PAINT", [P(.03, m, .10), P(.25, a, .03 if a != m else .09), P(.25, b, .03 if b != m else .09)], srgb(150, 140, 124), w.n)
    S_sign(w, uc)


def bulbs(w_, a0, a1, v0, v1, d, step=.17):
    """Coloured lamps chasing round the cabinet edge."""
    cols = ["red", "warm", "green", "amber", "blue", "white", "violet", "pink"]; L, H = a1 - a0, v1 - v0; n = round(2 * (L + H) / step)
    for i in range(n):
        s = 2 * (L + H) * i / n; u, v = (a0 + s, v0) if s < L else ((a1, v0 + s - L) if s < L + H else ((a1 - (s - L - H), v1) if s < 2 * L + H else (a0, v1 - (s - 2 * L - H))))
        c = w_.p(u, v, d); r = .027; cyl("", c, c + w_.n * .055, r, 0, 4, cap=False, sw=cols[(i * 5 + i // 7) % 8])


def S_sign(w, uc):
    """Yellow two-faced cabinet standing out from the tower over the corner, on two arms and two guys."""
    global OBJ
    OBJ = "Toms_Signage"; d0, d1, v0, v1, th = .42, 3.36, 49.93, 51.14, .21
    A, B = w.p(uc - th, 0, d1), w.p(uc - th, 0, d0); faces = (Wall(B[[0, 2]], A[[0, 2]]), Wall((A + w.u * 2 * th)[[0, 2]], (B + w.u * 2 * th)[[0, 2]])); LL = d1 - d0
    for f in faces:                                     # each face reads left to right from its own street
        fr = .085; e = .055
        f.q("PAINT", 0, LL, v0, v1, 0, SIGN_Y2)
        for a, b, c, g in ((e, LL - e, v0 + e, v0 + e + fr), (e, LL - e, v1 - e - fr, v1 - e), (e, e + fr, v0 + e + fr, v1 - e - fr), (LL - e - fr, LL - e, v0 + e + fr, v1 - e - fr)): f.b("PAINT", a, b, c, g, 0, .035, SIGN_Y, bottom=True)
        S("SIGN", f.r(e + fr, LL - e - fr, v0 + e + fr, v1 - e - fr, .018)); bulbs(f, .027, LL - .027, v0 + .027, v1 - .027, .0)
    f = faces[0]
    for v, o in ((v0, -UP), (v1, UP)): T("PAINT", [f.p(0, v, 0), f.p(LL, v, 0), f.p(LL, v, -2 * th), f.p(0, v, -2 * th)], SIGN_Y, o)
    for u, o in ((0, -f.u), (LL, f.u)): T("PAINT", [f.p(u, v0, 0), f.p(u, v0, -2 * th), f.p(u, v1, -2 * th), f.p(u, v1, 0)], SIGN_Y, o)
    for v in (v0 + .25, v1 - .2): beam("METAL", w.p(uc, v, 0), w.p(uc, v, d0 + .02), .09, .09, SIGN_Y2)
    for s in (-1, 1): cyl("METAL", w.p(uc, v1, d1 - .7), w.p(uc + s * 1.35, 52.12, .0), .009, .009, 3, GALV, cap=False)
    if BRIEF_ADDITIONS:                                 # dark steel neon rider with vertical ribs, hung under the cabinet
        r0, r1, y0, y1, t = .80, 3.05, 49.38, 49.84, .11; A, B = w.p(uc - t, 0, r1), w.p(uc - t, 0, r0); L2 = r1 - r0
        for f in (Wall(B[[0, 2]], A[[0, 2]]), Wall((A + w.u * 2 * t)[[0, 2]], (B + w.u * 2 * t)[[0, 2]])):
            f.q("METAL", 0, L2, y0, y1, 0, STEEL); S("RIDER", f.r(.06, L2 - .06, y0 + .025, y1 - .025, .012))
            for k in range(9):
                u = .03 + (L2 - .06) * k / 8
                if k in (0, 8): f.b("METAL", u - .03, u + .03, y0 - .03, y1 + .03, 0, .05, CHROME, bottom=True)
        for v, o in ((y0, -UP), (y1, UP)): T("METAL", [f.p(0, v, 0), f.p(L2, v, 0), f.p(L2, v, -2 * t), f.p(0, v, -2 * t)], STEEL, o)
        for u, o in ((0, -f.u), (L2, f.u)): T("METAL", [f.p(u, y0, 0), f.p(u, y0, -2 * t), f.p(u, y1, -2 * t), f.p(u, y1, 0)], STEEL, o)
        for k in range(7):                              # marquee ribs fin out below
            u = .25 + (L2 - .5) * k / 6; c = f.p(u, 0, -t); beam("METAL", c + UP * y0, c + UP * (y0 - .05 - .07 * math.sin(math.pi * k / 6)), .03, .16, CHROME, True)
        for u in (.35, L2 - .35): c = f.p(u, 0, -t); cyl("METAL", c + UP * y1, c + UP * v0, .02, .02, 5, BLACK, cap=False)
        # TOM'S BAR - LOUNGE over the bar door, above the awning
        e = W_E; u0, u1, y0, y1 = 21.90, 24.54, 49.96, 50.52; e.b("METAL", u0, u1, y0, y1, .15, .30, STEEL, bottom=True); S("LOUNGE", e.r(u0 + .03, u1 - .03, y0 + .02, y1 - .02, .312))
        for k in range(12): u = u0 + .1 + (u1 - u0 - .2) * k / 11; E("amber", [e.p(u - .03, y1 + .002, .20), e.p(u + .03, y1 + .002, .20), e.p(u + .03, y1 + .002, .26), e.p(u - .03, y1 + .002, .26)], UP)
        # neon in the diner and bar windows
        for q, u, reg, hw, y in ((W_S, 12.40, "OPEN", .69, 48.24), (W_E, 2.72, "OPEN", .69, 48.24), (W_E, 27.9, "RIDER", .62, 48.42)):
            h = 2 * hw * REG[reg][3] / REG[reg][2]; q.b("METAL", u - hw - .02, u + hw + .02, y - .02, y + h + .02, -.27, -.22, BLACK, bottom=True); S(reg, q.r(u - hw, u + hw, y, y + h, -.210))
            for k in (-.8, .8): cyl("METAL", q.p(u + hw * k, y + h, -.24), q.p(u + hw * k, Y_HEAD, -.24), .006, .006, 3, BLACK, cap=False)


# ------------------------------------------------------------------------------------------------ interior
def booth(x, z, yaw, L=1.18):
    """Two tufted benches facing each other across a formica table; the run is along local x, the wall end at +z."""
    R = rot_y(yaw); o = V(x, F, z); q = lambda a, b, c: o + R @ V(a, b, c)
    for s in (-1, 1):
        box("VINYL", q(s * .66, .24, 0), (.46, .46, L), WHITE, yaw, "b"); box("VINYL", q(s * .86, .66, 0), (.13, .86, L), mul(WHITE, 1.08), yaw, "b"); box("WALNUT", q(s * .86, 1.10, 0), (.15, .03, L + .02), WHITE, yaw, "b")
    box("FORMICA", q(0, .745, .02), (.74, .045, L - .05), WHITE, yaw); box("METAL", q(0, .36, .05), (.09, .72, .09), CHROME, yaw, "bt")


def stool(x, z):
    cyl("METAL", (x, F, z), (x, F + .05, z), .19, .16, 7, CHROME); cyl("METAL", (x, F + .05, z), (x, F + .62, z), .035, .035, 5, CHROME, cap=False); cyl("METAL", (x, F + .62, z), (x, F + .66, z), .19, .20, 9, CHROME, cap=False); cyl("VINYL", (x, F + .66, z), (x, F + .74, z), .20, .17, 9)


def counter(pts, h=.94, inner=.62):
    """Counter along a polyline [(x, z)], customers on the left of travel."""
    P = [V(a, 0, b) for a, b in pts]; n = len(P); nr = []
    for i in range(n):
        d = unit(P[min(i + 1, n - 1)] - P[max(i - 1, 0)]); nr.append(V(d[2], 0, -d[0]))
    for i in range(n - 1):
        a, b, na, nb = P[i], P[i + 1], nr[i], nr[i + 1]; y = lambda p, v: p + UP * (F + v)
        T("FORMICA", [y(a, 0), y(b, 0), y(b, h - .05), y(a, h - .05)], mul(WHITE, 1.15), na + nb); A, B_ = a + na * .16, b + nb * .16; C, D = a - na * inner, b - nb * inner
        T("METAL", [y(A, h - .05), y(B_, h - .05), y(B_, h), y(A, h)], CHROME, na + nb); T("WALNUT", [y(A, h), y(B_, h), y(D, h), y(C, h)], WHITE, UP); T("METAL", [y(a + na * .1, .16), y(b + nb * .1, .16), y(b + nb * .1, .2), y(a + na * .1, .2)], CHROME, na + nb)
    for i, s in ((0, -1), (n - 1, 1)): d = unit(P[1] - P[0]) * -1 if i == 0 else unit(P[-1] - P[-2]); T("FORMICA", [P[i] + UP * F, P[i] - nr[i] * inner + UP * F, P[i] - nr[i] * inner + UP * (F + h), P[i] + UP * (F + h)], WHITE, d)


def chandelier(x, z, y=49.02):
    """Bronze six-arm fitting with amber tulip glasses, as in the dining room photograph."""
    cyl("METAL", (x, y + .30, z), (x, Y_CEIL, z), .008, .008, 3, BRONZE, cap=False); cyl("METAL", (x, y - .16, z), (x, y + .30, z), .05, .02, 5, BRONZE, cap0=True)
    for i in range(6):
        t = math.pi * i / 3; c, s = math.cos(t) * .30, math.sin(t) * .30; beam("METAL", (x + c * .1, y - .10, z + s * .1), (x + c, y - .02, z + s), .018, .018, BRONZE); cyl("", (x + c, y, z + s), (x + c, y + .15, z + s), .035, .068, 5, cap=True, sw="amber")


def pendant(x, z, y=48.78):
    cyl("METAL", (x, y + .18, z), (x, Y_CEIL, z), .007, .007, 3, BLACK, cap=False); cyl("METAL", (x, y, z), (x, y + .18, z), .15, .035, 8, BRASS, cap=True); E("amber", [(x + .13 * math.cos(-math.pi * i / 3), y + .006, z + .13 * math.sin(-math.pi * i / 3)) for i in range(6)], -UP)


def build_interior():
    global OBJ
    OBJ = "Toms_Interior"; zp, xk, xb = 624.75, -50.2, -48.6; xe, zs, zn = -36.20, 639.62, 606.60
    # --- shells
    for P in ([(xk, zp), (xe, zp), (xe, 637.00), (-38.78, zs), (xk, zs)], [(xb, zn), (xe, zn), (xe, zp), (xb, zp)]):        # the diner floor follows the chamfer
        T("CARPET", [(x, F, z) for x, z in P], WHITE, UP); T("CEIL", [(x, Y_CEIL, z) for x, z in P], WHITE, -UP)
    N_, K, Wb, Sb = Wall((xk, zp), (xe, zp)), Wall((xk, zs), (xk, zp)), Wall((xb, zp), (xb, zn)), Wall((xe, zp - .12), (xb, zp - .12))
    N_.q("TEAL", 0, N_.L, F + .95, Y_CEIL); N_.q("TAUPE", 0, N_.L, F, F + .95); N_.b("WALNUT", 0, N_.L, F + .93, F + .98, 0, .03, ends=False)
    K.q("TAUPE", 0, 3.6, F, Y_CEIL); K.q("TAUPE", 10.7, K.L, F, Y_CEIL); S("KITCHEN", K.r(3.6, 10.7, F, Y_CEIL, 0))
    Wb.q("TAUPE", 0, Wb.L, F, Y_CEIL, 0, mul(WHITE, .7)); Sb.q("TAUPE", 0, Sb.L, F, Y_CEIL, 0, mul(WHITE, .75)); w = Wall((xb, zn), (xe, zn)); w.q("TAUPE", 0, w.L, F, Y_CEIL, 0, mul(WHITE, .7))
    for w in (W_S, W_E):                                # backs of the street walls, seen across the rooms
        for a, b in ((F, Y_SILL), (Y_HEAD, Y_CEIL)): T("TAUPE", w.r(0 if w is W_E else 4.5, w.L, a, b, -.21), mul(WHITE, .8), -w.n)
        for a, b in (((8.72, 9.34), (15.47, w.L)) if w is W_S else ((0, .95), (6.55, 7.17), (12.77, 13.39), (18.35, 18.97), (24.6, 25.22), (30.5, w.L))): T("TAUPE", w.r(a, b, Y_SILL, Y_HEAD, -.21), mul(WHITE, .8), -w.n)
    # --- the bridges mural in its cherry frame on the turquoise wall
    m0, m1, v0, v1 = 2.9, 11.9, F + 1.00, F + 2.82; S("MURAL", N_.r(m0, m1, v0, v1, .03))
    for a, b, c, d in ((m0 - .08, m1 + .08, v0 - .08, v0), (m0 - .08, m1 + .08, v1, v1 + .07), (m0 - .08, m0, v0, v1), (m1, m1 + .08, v0, v1)): N_.b("WALNUT", a, b, c, d, 0, .06, mul(WHITE, 1.5), bottom=True)
    # --- diner: booths on Division, on Chavez and under the mural
    for x in (-44.35, -42.35, -40.35): booth(x, 638.72, 0)
    for z in (635.05, 633.05, 629.45, 627.45): booth(-37.12, z, math.pi / 2)
    for x in (-46.3, -44.2, -42.1, -40.0): booth(x, 625.48, 0)
    for x, z in ((-43.4, 632.6), (-41.2, 630.2), (-43.4, 629.0)):       # centre tables
        cyl("FORMICA", (x, F + .71, z), (x, F + .75, z), .52, .52, 10); cyl("METAL", (x, F, z), (x, F + .71, z), .05, .05, 5, CHROME, cap=False)
        for t in (.4, 2.5, 4.6): c, s = math.cos(t), math.sin(t); box("VINYL", (x + c * .78, F + .44, z + s * .78), (.4, .07, .4), WHITE, -t); box("WALNUT", (x + c * .97, F + .68, z + s * .97), (.04, .5, .38), WHITE, -t, "b"); box("WALNUT", (x + c * .78, F + .2, z + s * .78), (.3, .4, .3), mul(WHITE, .6), -t, "bt")
    arc = [(-48.62 + 1.1 * math.cos(t) - 1.1, 634.9 + 1.1 * math.sin(t)) for t in np.linspace(math.pi / 2, 0, 5)]
    counter(arc + [(-48.62, 631.6), (-48.62, 627.6)])
    for z in np.linspace(634.4, 628.1, 8): stool(-48.02, z)
    for z in (634.0, 631.9, 629.8, 627.7) if BRIEF_ADDITIONS else (): pendant(-48.5, z)
    for x, z in ((-43.6, 635.6), (-39.3, 635.2), (-43.4, 629.8), (-39.2, 629.6)): chandelier(x, z)
    for x in np.linspace(-48.5, -38, 4):
        for z in (637.4, 632.5, 627.0): E("warm", [(x + .09 * math.cos(-math.pi * i / 3), Y_CEIL - .006, z + .09 * math.sin(-math.pi * i / 3)) for i in range(6)], -UP)
    x, z = -45.4, 634.6; box("TAUPE", (x, F + .5, z), (.16, 1.0, 2.4), WHITE, skip="b"); box("WALNUT", (x, F + 1.01, z), (.24, .03, 2.5), WHITE)       # planter divider with the green gnome
    cyl("PAINT", (x, F + 1.02, z), (x, F + 1.24, z), .10, .08, 7, srgb(150, 176, 62), cap=False); cyl("PAINT", (x, F + 1.24, z), (x + .05, F + 1.52, z), .08, 0, 7, srgb(150, 176, 62))
    for k in (-.85, .8):
        cyl("PAINT", (x, F + 1.02, z + k), (x, F + 1.2, z + k), .08, .11, 6, QUARRY)
        for i in range(7): t = i * .9; T("PAINT", [(x, F + 1.2, z + k), (x + .16 * math.cos(t) - .04 * math.sin(t), F + 1.42, z + k + .16 * math.sin(t) + .04 * math.cos(t)), (x + .28 * math.cos(t), F + 1.5 + .05 * (i % 3), z + k + .28 * math.sin(t))], DKGREEN, (math.cos(t) * -.5, 1, math.sin(t) * -.5))
    # --- bar: glowing bottle shelves, bar and stools, pool, Skee-Ball, pinball, sport on the televisions
    S("BACKBAR", Wb.r(8.0, 13.2, F + .98, F + 2.50, .04)); Wb.b("WALNUT", 7.9, 13.3, F, F + .96, 0, .42); Wb.b("WALNUT", 7.9, 13.3, F + 2.50, F + 2.62, 0, .22, bottom=True)
    for v in (F + 1.48, F + 1.98): Wb.b("WALNUT", 8.0, 13.2, v - .02, v + .01, .04, .20, ends=False, bottom=True)
    counter([(-46.62, 617.2), (-46.42, 616.6), (-46.42, 611.2)], 1.04)
    for z in (616.2, 615.2, 614.2, 613.2, 612.2): stool(-45.85, z)
    for u in (5.9, 14.6): Wb.b("PAINT", u - .62, u + .62, F + 1.72, F + 2.44, 0, .06, BLACK, bottom=True); S("TV", Wb.r(u - .59, u + .59, F + 1.75, F + 2.41, .072))
    for x, z in ((-40.9, 610.0), (-40.9, 615.2)):
        box("WALNUT", (x, F + .68, z), (1.42, .26, 2.55), WHITE, skip="b"); E("felt", [(x - .58, F + .815, z + 1.14), (x + .58, F + .815, z + 1.14), (x + .58, F + .815, z - 1.14), (x - .58, F + .815, z - 1.14)], UP)
        for a in (-.5, .5):
            for b in (-1.0, 1.0): box("WALNUT", (x + a, F + .28, z + b), (.16, .56, .16), WHITE, skip="bt")
        box("METAL", (x, F + 1.98, z), (.34, .14, 1.5), srgb(40, 96, 66), skip="b"); E("warm", [(x - .15, F + 1.915, z - .7), (x + .15, F + 1.915, z - .7), (x + .15, F + 1.915, z + .7), (x - .15, F + 1.915, z + .7)], -UP)
        for k in (-.6, .6): cyl("METAL", (x, F + 2.05, z + k), (x, Y_CEIL, z + k), .006, .006, 3, BLACK, cap=False)
    for x in (-46.6, -44.3, -42.0, -39.7): booth(x, 607.32, math.pi)
    for x, z in ((-37.9, 612.6), (-38.1, 618.6), (-43.6, 612.6)):       # stand-up tables with stools
        cyl("WALNUT", (x, F + 1.02, z), (x, F + 1.06, z), .36, .36, 10); cyl("METAL", (x, F, z), (x, F + 1.02, z), .04, .04, 5, CHROME, cap=False); cyl("METAL", (x, F, z), (x, F + .04, z), .24, .20, 8, BLACK); stool(x + .1, z + .62)
    for i, u in enumerate((1.2, 2.05, 2.9, 3.75)):       # machines along the partition, glass fronts to the room
        c = Sb.p(u, 0, .55); box("PAINT", c + UP * (F + .72), (.62, .5, 1.05), BLACK, skip="bn"); Sb.b("PAINT", u - .33, u + .33, F + .95, F + 1.95, .0, .22, BLACK); S("PINBALL", Sb.r(u - .30, u + .30, F + 1.05, F + 1.90, .232))
    for u in (6.0, 6.8):
        c = Sb.p(u, 0, 1.6); box("PAINT", c + UP * (F + .30), (.72, .6, 3.0), SAFETY, skip="bn"); box("WALNUT", c + UP * (F + .61), (.5, .02, 2.9), mul(WHITE, .8), skip="bn"); S("SKEE", Sb.r(u - .36, u + .36, F + .95, F + 1.85, .32)); Sb.b("PAINT", u - .36, u + .36, F + .6, F + 1.85, 0, .31, BLACK)


# ------------------------------------------------------------------------------------------------ sidewalk, lot and furniture
KERB_E = [(592.4, -32.45), (607.25, -32.30), (613.34, -32.03), (632.57, -31.61), (637.46, -31.50)]                     # z, x from PBOT
ARC = [(-31.50, 637.46), (-31.47, 638.69), (-31.53, 639.56), (-31.71, 640.42), (-32.04, 641.23), (-32.49, 641.98), (-33.05, 642.65), (-33.71, 643.23),
       (-34.45, 643.69), (-35.26, 644.02), (-36.11, 644.23), (-36.99, 644.29), (-38.29, 644.29)]
Z_KS = 644.30
X_LW, Z_LN = -72.6, 592.4                               # lot edges on the ortho


def kx(z):
    return float(np.interp(z, [a for a, _ in KERB_E], [b for _, b in KERB_E]))


def drape(name, pts, lift, col=WHITE):
    f = lift if callable(lift) else (lambda x, z: lift)
    G(name, [(x, dem(x, z) + f(x, z), z) for x, z in pts], col)


def kerb(line, lift, col=WHITE):
    """Vertical kerb under a slab edge with a 15 cm top band; line runs with the street on its left."""
    f = lift if callable(lift) else (lambda x, z: lift)
    for (ax, az), (bx, bz) in zip(line, line[1:]):
        d = unit(V(bx - ax, 0, bz - az)); o = V(d[2], 0, -d[0]); a, b = V(ax, dem(ax, az) + f(ax, az), az), V(bx, dem(bx, bz) + f(bx, bz), bz)
        G("CONC", [a - UP * .5, b - UP * .5, b, a], mul(col, .86), o)


def stripe(x0, z0, x1, z1, w=.10, col=WHITE):
    L = math.hypot(x1 - x0, z1 - z0); nx, nz = -(z1 - z0) / L * w / 2, (x1 - x0) / L * w / 2; h = lambda x, z: (x, dem(x, z) + LOT + .012, z)
    T("PAINT", [h(x0 + nx, z0 + nz), h(x1 + nx, z1 + nz), h(x1 - nx, z1 - nz), h(x0 - nx, z0 - nz)], col, UP, (x1 - x0, 0, z1 - z0), tr=(.1, .9))


def arrow(x, z, yaw):
    """Painted arrow; yaw 0 points north."""
    c, s = math.cos(yaw), math.sin(yaw); P = lambda a, b: (x + c * a - s * -b * -1, dem(x, z) + LOT + .014, z - s * a + c * b)
    P = lambda a, b: tuple(V(x, dem(x, z) + LOT + .014, z) + rot_y(yaw) @ V(a, 0, b))
    T("PAINT", [P(-.07, .9), P(.07, .9), P(.07, -.2), P(-.07, -.2)], WHITE, UP); T("PAINT", [P(-.26, -.2), P(.26, -.2), P(0, -.95)], WHITE, UP)


def wheel_stop(x, z, yaw):
    box("CONC", (x, dem(x, z) + LOT + .06, z), (1.75, .12, .15), WHITE, yaw, "b", fn=G)


def picnic(x, z, yaw, y):
    R = rot_y(yaw); q = lambda a, b, c: V(x, y, z) + R @ V(a, b, c); c = [mul(WOODC, k) for k in (1.0, .88, 1.1, .94)]
    for i in range(4): box("WOOD", q(0, .74, -.285 + .19 * i), (1.85, .045, .175), c[i], yaw)
    for s in (-1, 1):
        box("WOOD", q(0, .44, s * .62), (1.85, .045, .24), c[s], yaw)
        for e in (-.62, .62): beam("WOOD", q(e, 0, s * .60), q(e, .73, s * .20), .09, .045, mul(WOODC, .8))
    for e in (-.62, .62): beam("WOOD", q(e - .05, .41, -.72), q(e - .05, .41, .72), .045, .09, mul(WOODC, .8), True)
    mark("PROP", (x, y + .38, z), R, (1.85, .76, 1.45))


def build_site():
    global OBJ
    OBJ = "Toms_Lot"; C = srgb(236, 232, 224)
    # --- asphalt: west row and the north side of the building
    for x0, x1, z0, z1 in ((X_LW, -63.6, Z_LN, 640.0), (-63.6, -54.60, Z_LN, 640.0), (-54.60, -45.4, Z_LN, 606.36), (-45.4, -36.0, Z_LN, 606.36)): drape("ASPH", [(x0, z0), (x1, z0), (x1, z1), (x0, z1)], LOT)
    kerb([(X_LW, 640.0), (X_LW, Z_LN), (-36.0, Z_LN)][::-1], LOT)
    # --- Chavez sidewalk, its lowered driveway at the north lot entry, then the corner fan and Division
    ramp = lambda x, z: DRIVE + (WALK - DRIVE) * min(max((z - 600.6) / 1.2, 0), 1)
    zs = [592.4, 600.6, 601.8, 607.25, 613.34, 623.0, 632.57, 637.46]
    for a, b in zip(zs, zs[1:]): drape("CONC", [(-36.3 if a > 606 else -36.0, a), (kx(a), a), (kx(b), b), (-36.3 if a > 606 else -36.0, b)], ramp, C)
    kerb([(kx(z), z) for z in zs], ramp, C)
    n = len(ARC) - 1; inn = [(-36.3, 637.46)] + [(-36.3 + (S1[0] + .15 + 36.3) * t, 637.46 + (639.5 - 637.46) * t) for t in np.linspace(0, 1, n - 1)] + [(-38.29, 639.5)]
    for i in range(n): drape("CONC", [inn[i], ARC[i], ARC[i + 1], inn[i + 1]], WALK, C)
    kerb(ARC, WALK, C)
    rx = lambda x, z: DRIVE + (WALK - DRIVE) * min(max((x + 58.8) / 1.2, 0), 1); xs = [-38.29, -46.5, -54.71, -57.6, -58.8, -72.6]; zi = lambda x: 639.5 if x > -55 else 640.0
    for a, b in zip(xs, xs[1:]): drape("CONC", [(a, zi(a)), (a, Z_KS), (b, Z_KS), (b, zi(a) if b > -55 else 640.0)], rx, C)
    kerb([(x, Z_KS) for x in xs], rx, C); kerb([(-72.6, Z_KS), (-72.6, 640.0)], DRIVE, C)
    for x, z, t in ((-33.35, 641.0, .76), (-35.1, 642.55, .76)):                                # yellow truncated-dome pads on the two ramps
        R = rot_y(t); P = [V(x, 0, z) + R @ V(a, 0, b) for a, b in ((-.6, .32), (.6, .32), (.6, -.32), (-.6, -.32))]; T("PAINT", [(p[0], dem(p[0], p[2]) + WALK + .012, p[2]) for p in P], SAFETY, UP)
    # --- stalls off the ortho: north row, west face of the building, and the far west row
    for x in (-55.9, -53.2, -50.5, -47.8, -45.2, -42.5, -39.9, -37.6): stripe(x, 600.9, x, 605.9)
    for k in range(4): stripe(-39.8, 601.6 + k * 1.1, -37.7, 602.5 + k * 1.1)
    P = [(-42.0, 604.0), (-40.4, 604.0), (-40.4, 602.4), (-42.0, 602.4)]; S("ADA", [(x, dem(x, z) + LOT + .014, z) for x, z in P])
    for x in (-54.5, -51.85, -49.15, -46.5, -43.85, -41.2): wheel_stop(x, 605.55, 0)
    for i in range(12): stripe(-60.6, 606.1 + 2.62 * i, -55.5, 606.1 + 2.62 * i)
    for i in range(11): wheel_stop(-55.75, 607.4 + 2.62 * i, math.pi / 2)
    for k in range(4): stripe(-60.2 + k * 1.15, 636.1, -59.5 + k * 1.15, 637.6)
    for i in range(17): stripe(-72.3, 594.0 + 2.62 * i, -67.1, 594.0 + 2.62 * i)
    for i in range(16): wheel_stop(-71.9, 595.3 + 2.62 * i, math.pi / 2)
    for a in ((-66.0, 637.6, 0), (-62.6, 637.6, math.pi), (-64.0, 598.2, -math.pi / 2), (-39.0, 597.4, math.pi / 2)): arrow(*a)
    # --- sidewalk life
    g = lambda x, z: dem(x, z) + WALK
    for x, z, t in ((-52.2, 640.98, 0), (-43.1, 640.98, 0), (-34.75, 609.6, math.pi / 2)): picnic(x, z, t, g(x, z))
    for z in (618.4, 619.5, 620.6):                     # black U-racks by the kerb
        x = -32.75; y = g(x, z); P = [(x - .38, y - .05, z), (x - .38, y + .68, z), (x - .22, y + .84, z), (x + .22, y + .84, z), (x + .38, y + .68, z), (x + .38, y - .05, z)]
        for a, b in zip(P, P[1:]): cyl("METAL", a, b, .026, .026, 5, BLACK, cap=False)
        mark("PROP", (x, y + .42, z), None, (.82, .84, .08))
    for x, z in ((-32.55, 638.3), (-32.95, 640.15), (-36.6, 643.45), (-38.4, 643.6)):
        y = g(x, z); cyl("METAL", (x, y - .05, z), (x, y + .95, z), .075, .075, 8, srgb(92, 96, 102)); cyl("PAINT", (x, y + .76, z), (x, y + .86, z), .079, .079, 8, SAFETY, cap=False); mark("BOLLARD", (x, y, z))
    for i, c in enumerate((srgb(186, 40, 36), srgb(34, 74, 140), srgb(222, 176, 52))):          # flyer boxes against the corner pier
        x, z = -38.75 - .48 * i, 640.28; y = g(x, z)
        box("PAINT", (x, y + .74, z), (.42, .62, .40), c, skip="b"); box("METAL", (x, y + .22, z), (.10, .44, .10), BLACK, skip="bt"); S("FLYER", [(x - .17, y + .60, z + .203), (x + .17, y + .60, z + .203), (x + .17, y + 1.0, z + .203), (x - .17, y + 1.0, z + .203)]); mark("PROP", (x, y + .52, z), None, (.42, 1.05, .40))
    x, z = -32.9, 627.2; y = g(x, z); cyl("METAL", (x, y, z), (x, y + .88, z), .27, .30, 9, DKGREEN, cap=False); cyl("METAL", (x, y + .88, z), (x, y + 1.0, z), .32, .20, 9, BLACK); mark("PROP", (x, y + .5, z), None, (.6, 1.0, .6))


def colliders():
    lo = 46.0
    solid_wall(W_S, 0, W_S.L, lo, Y_RIDGE, -.35, .14); solid_wall(W_E, 0, W_E.L, lo, Y_RIDGE, -.35, .14); solid_wall(W_N, 0, W_N.L, lo, Y_EAVE, -.35, 0); solid_wall(W_W, 0, W_W.L, lo, Y_RIDGE, -.35, 0)
    solid_wall(W_C, 0, W_C.L, lo, 52.4, -.45, .12)                                            # the chamfered corner, turned to its real angle
    solid_wall(W_C, W_C.L / 2 - .21, W_C.L / 2 + .21, 49.38, 51.14, .42, 3.36)
    mark("FLOOR", ((NE[0] + NW[0]) / 2, Y_ROOF - .15, (NW[1] + SW_[1]) / 2), None, (18.0, .30, 32.8))

    def slab(x0, x1, z0, z1, lift):
        """Apron slab tilted onto the DEM plane under it."""
        h = lambda x, z: dem(x, z) + lift; xm, zm = (x0 + x1) / 2, (z0 + z1) / 2; ex = V(x1 - x0, h(x1, zm) - h(x0, zm), 0); ez = V(0, h(xm, z1) - h(xm, z0), z1 - z0)
        up = unit(np.cross(ez, ex)); X = unit(ex); Z = np.cross(X, up); mark("FLOOR", V(xm, h(xm, zm), zm) - up * .15, np.c_[X, up, Z], (float(np.linalg.norm(ex)), .30, float(np.linalg.norm(ez))))
    slab(X_LW, -54.6, Z_LN, 640.0, LOT); slab(-54.6, -36.0, Z_LN, 606.3, LOT); slab(-35.95, -31.9, 601.5, 637.5, WALK); slab(-57.6, -38.3, 639.8, Z_KS, WALK); slab(-38.3, -33.0, 637.5, 643.2, WALK)
    slab(-36.0, -32.4, Z_LN, 601.5, DRIVE); slab(-72.6, -57.6, 640.0, Z_KS, DRIVE)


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


def font(k):
    if k not in FONTS:
        FONTS[k] = {"sign": lambda: Font(["SuperClarendon.ttc", "Rockwell.ttc", "Georgia Bold.ttf", "DejaVuSerif-Bold.ttf", "georgiab.ttf"], 7), "awn": lambda: Font(["Herculanum.ttf", "Trebuchet MS Bold.ttf", "DejaVuSans-Bold.ttf", "trebucbd.ttf"]),
                    "sans": lambda: Font(["Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"]), "round": lambda: Font(["Arial Rounded Bold.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"]),
                    "script": lambda: Font(["Brush Script.ttf", "Georgia Bold Italic.ttf", "DejaVuSerif-Bold.ttf", "georgiaz.ttf"]), "chalk": lambda: Font(["Chalkduster.ttf", "Comic Sans MS Bold.ttf", "DejaVuSans-Bold.ttf", "comicbd.ttf"])}[k]()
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
        s.a, s.e = np.full((N, N, 3), .5), np.zeros((N, N, 3)); s.h = np.full((N, N), .5); s.r = np.full((N, N), .45); s.use("SIGN")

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


# ------------------------------------------------------------------------------------------------ signage sheet
def tex_signage():
    s = Sheet()
    # --- main cabinet: backlit white acrylic, pink TOM'S, teal RESTAURANT, a steaming cup
    s.use("SIGN"); W, H = s.w, s.ht; yy, xx = np.mgrid[0:H, 0:W]; glow = .86 + .10 * np.cos((xx / W - .5) * 2.2) * np.cos((yy / H - .5) * 1.8); s.A[:] = np.array([.95, .945, .93]) * glow[..., None]; s.M[:] = s.A * np.array([.80, .78, .70])
    toms = s.text("sign", "TOM'S", .065 * W, .065 * H, .455 * W, .375 * H, -.03, [1, .86, .86, .86, .86])
    top = lambda x: .70 + .30 * np.exp(-((x - .03) / .12) ** 2) + .24 * np.exp(-((x - .70) / .24) ** 2)
    rest = s.text("sign", "RESTAURANT", .045 * W, .44 * H, .91 * W, .49 * H, -.035, warp=lambda x, y: (x, y * np.minimum(top(x), 1) + .05 * np.sin(math.pi * x)))
    for m, c, hi in ((rest, (22, 138, 132), (110, 226, 214)), (toms, (244, 132, 170), (255, 190, 212))):
        s.paint(dilate(m, 7), (26, 24, 34), .05); s.paint(m, c, .95); rim = np.clip(1 - np.abs(blur(m, 2.0) - .72) * 6, 0, 1) * m; s.paint(rim * .8, hi, 1.0)
    cx, cy = .72 * W, .29 * H; s.paint(s.disc(cx, cy + 62, 122, 25), (40, 40, 48), .1); s.paint(s.disc(cx, cy + 60, 116, 20), (238, 236, 230), .7)
    s.paint(np.clip(s.disc(cx + 86, cy + 12, 31, 27) - s.disc(cx + 86, cy + 12, 18, 15), 0, 1), (60, 58, 62), .2); cup = s.disc(cx, cy - 12, 84, 82) * (yy > cy - 14); s.paint(dilate(cup, 4), (50, 48, 54), .1); s.paint(cup, (240, 238, 232), .75)
    s.paint(s.disc(cx, cy - 14, 84, 21), (52, 50, 54), .1); s.paint(s.disc(cx, cy - 14, 77, 16), (78, 46, 28), .3); s.paint(cup * (np.abs(yy - cy - 22) < 4), (222, 164, 62), .8)
    for k in (-34, 0, 34):
        for t in range(60): y = cy - 34 - t * 1.25; s.line(cx + k + 9 * math.sin(t * .13), y, cx + k + 9 * math.sin((t + 1) * .13), y - 1.3, 7 * (1 - t / 75), (196, 196, 204), .7)
    s.R[:] = .22
    # --- neon on black enamel
    def backing(reg, c=(17, 18, 23)):
        s.use(reg); s.rect(0, 0, s.w, s.ht, c); s.R[:] = .30; rib = (np.arange(s.w) % 24 < 3)[None] * np.ones((s.ht, 1)); s.H[:] = .45 + .1 * rib; s.A[:] *= (1 - .35 * rib)[..., None]
    backing("RIDER"); s.neon(s.text("round", "BAR", 30, 30, 168, 76), (255, 54, 40)); s.neon(s.disc(236, 68, 11), (255, 224, 170)); s.neon(s.text("round", "COCKTAILS", 276, 34, 384, 68), (110, 214, 255), solid=True)
    backing("LOUNGE"); s.neon(s.text("round", "TOM'S BAR", 26, 30, 356, 84), (255, 60, 44), 2.9); s.neon(fill((s.ht, s.w), [[(402, 68), (436, 68), (436, 77), (402, 77)]]), (255, 224, 170), solid=True); s.neon(s.text("script", "LOUNGE", 452, 34, 206, 76), (255, 176, 66), solid=True)
    backing("OPEN", (14, 15, 19)); s.neon(s.text("round", "OPEN", 150, 30, 388, 118), (255, 48, 40), 5.0); s.neon(s.text("round", "BREAKFAST ALL DAY", 62, 186, 564, 50), (120, 216, 255), solid=True)
    ring = s.disc(344, 89, 272, 82); s.neon(ring, (80, 130, 255), 3.6)
    for x in (34, 654): s.neon(s.disc(x, 211, 9), (255, 206, 120))
    mural(s.use("MURAL"))
    # --- awning valance: hand-cut white capitals on black canvas
    s.use("VALANCE"); s.A[:] = np.array([.050, .051, .056]) * (.85 + .3 * noise(s.ht, s.w, .32, 6.7, .4, 20, seed=5))[..., None]; s.R[:] = .88; s.paint(dilate(s.text("awn", "TOM'S RESTAURANT & SPORTS BAR", 250, 18, 1548, 60, .03), 1.6), (236, 236, 230)); s.M[:] = 0
    kitchen(s.use("KITCHEN")); backbar(s.use("BACKBAR"))
    # --- gingham cafe curtain with gathered folds
    s.use("CURTAIN"); y, x = np.mgrid[0:s.ht, 0:s.w]; f = .5 + .5 * np.sin(x / s.w * 2 * np.pi * 15 + 1.2 * np.sin(x / s.w * 2 * np.pi * 3)); xs = x + 5 * np.sin(x / s.w * 2 * np.pi * 15); g = (.5 * (xs % 20 < 10) + .5 * (y % 18 < 9)); c = .90 - .58 * g; s.A[:] = np.dstack([c, c * .985, c * .95]) * (.68 + .36 * f)[..., None]; s.H[:] = f; s.R[:] = .95; s.M[:] = s.A * np.array([.16, .13, .09]); s.A[:9] *= .8
    s.use("SPECIAL"); s.rect(0, 0, s.w, s.ht, (236, 234, 226)); s.paint(s.text("script", "Special!", 30, 8, 300, 74), (206, 52, 30)); s.paint(s.text("sans", "FRENCH TOAST", 170, 76, 312, 34), (24, 24, 30)); s.paint(s.text("sans", "or 2 Pancakes", 196, 116, 250, 24), (24, 24, 30)); s.paint(s.text("sans", "2 Bacon or 2 Sausage  +  1 Egg", 40, 146, 432, 24), (24, 24, 30)); s.paint(s.text("sans", "MON-FRI 7AM TILL 11:30AM", 90, 178, 332, 15), (24, 24, 30)); s.M[:] = s.A * .10
    # --- cast plaque field, brass plate, house number, small signs
    s.use("SHIELD"); n = noise(256, 256, .62, .62, .7, 8, seed=9); s.A[:] = np.array([.80, .775, .72]) * (.82 + .34 * n)[..., None]; s.H[:] = .45 + .2 * n; s.R[:] = .9; d = np.minimum(np.minimum(*np.mgrid[0:256, 0:256]), 255 - np.maximum(*np.mgrid[0:256, 0:256])); s.H[d < 14] += .3
    for k in (-1, 1):
        for q in range(3): m = np.clip(s.disc(128 + k * 52, 58 + q * 7, 22 - q * 5) - s.disc(128 + k * 52, 58 + q * 7, 16 - q * 5), 0, 1); s.H[:] = np.maximum(s.H, .55 + .4 * m); s.A[:] *= (1 - .22 * np.roll(m, 4, 0))[..., None]
    s.use("PLAQUE"); s.rect(0, 0, s.w, s.ht, (30, 32, 36)); 
    for t, y, h in (("TOM'S", 24, 34), ("RESTAURANT", 64, 26), ("Family Owned", 112, 20), ("and Operated", 142, 20), ("Est. 1975", 196, 24)): s.paint(s.text("sign", t, 20, y, 130, h, fit=True), (176, 172, 158), h=.8)
    s.R[:] = .35; s.use("NUMBER"); s.rect(0, 0, s.w, s.ht, (206, 146, 78)); s.paint(s.text("sign", "3871", 22, 12, 116, 40), (34, 28, 24)); s.R[:] = .6
    s.use("YESOPEN"); s.rect(0, 0, 160, 160, (18, 18, 20)); s.paint(s.text("sans", "YES WE'RE", 14, 22, 132, 28), (240, 240, 236), .2); s.paint(s.text("sans", "OPEN", 14, 66, 132, 70), (226, 40, 34), .5)
    s.use("ADA"); s.rect(0, 0, 256, 256, (26, 84, 180)); wht = (240, 242, 244); s.paint(s.disc(116, 52, 17), wht); s.paint(np.clip(s.disc(122, 160, 60) - s.disc(122, 160, 46), 0, 1) * (np.mgrid[0:256, 0:256][1] < 168), wht)
    for p in ((118, 74, 122, 138, 15), (121, 104, 160, 104, 11), (122, 138, 166, 138, 15), (166, 138, 186, 192, 15), (186, 192, 208, 186, 12)): s.line(*p, wht)
    s.R[:] = .85; s.use("GRILLE"); k = (np.arange(256) % 16); s.A[:] = (np.where(k < 9, .55 + .03 * k, .10)[:, None] * np.ones((1, 256)))[..., None]; s.H[:] = np.where(k < 9, k / 9, 0)[:, None]; b = d < 10; s.A[b] = .6; s.H[b] = .9
    s.use("FLYER"); s.rect(0, 0, 256, 256, (232, 230, 220)); s.rect(0, 0, 256, 52, (176, 34, 34)); s.paint(s.text("sign", "PORTLAND", 20, 12, 216, 30), (250, 250, 245)); s.rect(16, 66, 224, 96, (96, 124, 142)); s.paint(s.disc(128, 150, 70, 50) * (np.mgrid[0:256, 0:256][0] < 162), (62, 92, 60))
    for i in range(6): s.rect(16, 176 + i * 12, 104 - 9 * (i % 3), 5, (70, 70, 74)); s.rect(136, 176 + i * 12, 104 - 7 * (i % 2), 5, (70, 70, 74))
    s.use("TV"); s.rect(0, 0, s.w, s.ht, (58, 138, 62), .95)
    for i in range(6): s.rect(i * 50, 0, 25, s.ht, (70, 156, 74), .95)
    s.rect(0, 0, s.w, 40, (124, 116, 132), .8); [s.rect(int(NP.integers(300)), int(NP.integers(4, 36)), 4, 4, NP.integers(60, 250, 3), .8) for _ in range(260)]; s.line(0, 96, 300, 60, 2, (240, 240, 240), .9)
    for i in range(9): x, y = NP.uniform(30, 270), NP.uniform(62, 138); c = [(240, 240, 240), (190, 30, 40)][i % 2]; s.line(x, y, x, y + 13, 6, c, .9); s.line(x, y + 13, x + 3, y + 22, 3, (30, 30, 40), .6)
    s.rect(12, 148, 120, 15, (16, 24, 60), .9); s.paint(s.text("sans", "PDX 2  SEA 1", 20, 150, 104, 10), (250, 250, 250), 1.0)
    s.use("PINBALL"); yy, xx = np.mgrid[0:s.ht, 0:s.w]; s.A[:] = np.dstack([.45 + .4 * np.sin(xx / 21), .12 + .2 * (yy / s.ht), .42 + .4 * np.cos(yy / 24)]).clip(.03, 1); s.M[:] = s.A * .9; s.paint(s.disc(75, 66, 44), (250, 196, 60), .95); s.paint(s.disc(75, 66, 30), (200, 34, 44), .95); s.rect(18, 126, 114, 28, (20, 10, 8), .2); s.paint(s.text("sans", "1975000", 26, 131, 98, 18), (255, 120, 30), 1.0)
    s.use("SKEE"); s.rect(0, 0, s.w, s.ht, (36, 24, 18), .2); s.paint(s.text("sign", "SKEE-BALL", 10, 10, 128, 26), (250, 206, 70), 1.0); s.rect(48, 44, 52, 24, (20, 4, 4)); s.paint(s.text("sans", "209", 54, 47, 40, 18), (255, 40, 30), 1.0)
    for r, c in ((46, (232, 190, 70)), (34, (60, 40, 30)), (22, (232, 190, 70)), (11, (14, 10, 10))): s.paint(s.disc(74, 120, r, r * .95), c, .35)
    for n, i in SWATCH.items():
        c, e = {"white": ((255, 250, 240), .95), "warm": ((255, 222, 164), .95), "amber": ((255, 178, 74), .95), "red": ((255, 44, 40), .9), "pink": ((255, 130, 170), .9), "blue": ((60, 120, 255), .9), "green": ((60, 220, 110), .85), "violet": ((170, 80, 240), .85), "ice": ((130, 220, 255), .95), "teal": ((40, 170, 160), .8), "felt": ((24, 112, 72), .30), "black": ((10, 10, 12), 0)}[n]
        k = (slice(1752, 1816), slice(i * 64, i * 64 + 64)); s.a[k] = np.array(c) / 255; s.e[k] = s.a[k] * e; s.r[k] = .5 if n != "felt" else .95
    return s.a, normal_from(s.h, 2.2), np.dstack([np.ones((N, N)), s.r, np.zeros((N, N))]), s.e


def mural(s):
    """The dining-room mural: west-bank Portland with the Steel and Burnside bridges behind a russet truss bridge."""
    W, H = s.w, s.ht; y, x = np.mgrid[0:H, 0:W]; g = np.random.default_rng(1975); t = y / H; s.A[:] = np.array([.47, .80, .82]) * (1 - .10 * t)[..., None]
    hz = .30 * H; hill = hz - 34 - 24 * np.sin(x[0] / W * 5.5 + .6) - 9 * noise(1, W, 1, 30, 1.2, .1, seed=3)[0] * 2 - 30 * np.clip(x[0] / W - .55, 0, 1); m = y > hill[None]; s.A[m] = (.50, .52, .50)
    w = noise(H, W, 3, 14, 1.3, .3, seed=4); riv = np.clip((w - .40) * 3, 0, 1); water = np.array([.10, .60, .68]) * (1 - riv)[..., None] + np.array([.40, .80, .84]) * riv[..., None]
    bank = .47 * H + 14 * np.sin(x[0] / W * 9) - 70 * np.clip((x[0] / W - .28) / .5, 0, 1); m = y > bank[None]; s.A[m] = water[m]
    for _ in range(1500):                               # far city in dabs
        a, b = g.uniform(0, W), g.uniform(hz - 20, .44 * H)
        if b < bank[int(a)] - 6: k = g.uniform(.45, .9); c = np.array([(196, 178, 150), (150, 138, 130), (210, 196, 160), (128, 104, 92)][int(g.integers(4))]) * k; s.rect(a, b, g.uniform(5, 18), g.uniform(5, 16), c)
    for a in np.arange(6, .30 * W, 26):                # downtown blocks, warm brick and cream
        h = g.uniform(38, 92); c = [(132, 66, 50), (226, 200, 128), (190, 146, 98), (104, 62, 54), (214, 206, 176)][int(g.integers(5))]; b = float(bank[int(a)]) - 4; s.rect(a, b - h, g.uniform(20, 34), h, c); s.rect(a + 20, b - h, 6, h, np.array(c) * .6)
        for q in np.arange(b - h + 6, b - 6, 10): s.rect(a + 3, q, 14, 3, np.array(c) * .55)
    dk = (66, 62, 64)                                   # Steel Bridge, twin lift towers
    for a in np.arange(.33 * W, .78 * W, 22): s.line(a, .40 * H, a + 11, .33 * H, 2, dk); s.line(a + 11, .33 * H, a + 22, .40 * H, 2, dk)
    for q in (.33, .40): s.line(.33 * W, q * H, .78 * W, q * H, 4, dk)
    for a in (.47, .555):
        for o in (-12, 12): s.line(a * W + o, .07 * H, a * W + o * 1.5, .44 * H, 4, (48, 54, 54))
        for q in np.arange(.08, .42, .035): s.line(a * W - 14, q * H, a * W + 14, (q + .035) * H, 2, (48, 54, 54)); s.line(a * W + 14, q * H, a * W - 14, (q + .035) * H, 2, (48, 54, 54))
    s.line(.47 * W, .16 * H, .555 * W, .16 * H, 7, (48, 54, 54))
    for a in (.64, .80): s.rect(a * W - 24, .37 * H, 48, 34, (206, 196, 168)); s.rect(a * W - 20, .45 * H, 40, 14, (96, 78, 70))
    for a, c in ((.37, 1), (.52, 1), (.68, 0), (.84, 0)):  # Burnside Bridge: bascule piers with their cabins
        if c: s.rect(a * W - 34, .52 * H, 68, 62, (226, 204, 146)); s.rect(a * W + 14, .52 * H, 20, 62, (120, 92, 76)); s.rect(a * W - 7, .45 * H, 14, 30, (200, 178, 132))
        else: s.rect(a * W - 17, .52 * H, 34, 74, (112, 110, 120)); s.rect(a * W - 17, .52 * H, 11, 74, (160, 158, 160))
    s.line(.20 * W, .56 * H, .36 * W, .515 * H, 7, (186, 176, 156)); s.line(.36 * W, .515 * H, W, .525 * H, 8, (206, 198, 176)); s.line(.36 * W, .54 * H, W, .55 * H, 3, (84, 74, 70))
    fx = fill((H, W), [[(.80 * W, H), (.84 * W, .80 * H), (.90 * W, .64 * H), (W, .56 * H), (W, H)]]); s.paint(fx, (122, 104, 92)); s.paint(fx * (noise(H, W, 3, 14, 1, 1, seed=8) > .55), (96, 82, 84))
    rs = (168, 82, 62); deck = lambda a: (.70 + .10 * max(a, 0) ** 1.2) * H                     # russet through trusses in front
    spans = np.linspace(-.02, 1.02, 7)
    for a, b in zip(spans, spans[1:]):
        n = 10; P = [(a + (b - a) * i / n) for i in range(n + 1)]; top = [deck(p) - .17 * H * math.sin(math.pi * min(max((i / n) * 1.0, .0), 1)) ** .6 for i, p in enumerate(P)]
        for i in range(n):
            s.line(P[i] * W, top[i], P[i + 1] * W, top[i + 1], 6, rs)
            if i: s.line(P[i] * W, top[i], P[i] * W, deck(P[i]), 3, rs)
            s.line(P[i] * W, top[i] if i % 2 else deck(P[i]), P[i + 1] * W, deck(P[i + 1]) if i % 2 else top[i + 1], 3, (190, 104, 80))
        s.rect(b * W - 17, deck(b), 34, .17 * H, (196, 186, 164)); s.rect(b * W + 3, deck(b), 14, .17 * H, (98, 84, 82)); s.rect(b * W - 15, deck(b) + .17 * H, 30, 20, (60, 110, 124))
    for a in range(0, W, 16): s.line(a, deck(a / W), a + 16, deck((a + 16) / W), 11, (92, 70, 64))
    for o in (-12, 12): s.line(.10 * W + o, .06 * H, .10 * W + o, deck(.1), 5, (150, 86, 62))
    for q in np.arange(.07, .66, .05): s.line(.10 * W - 12, q * H, .10 * W + 12, (q + .05) * H, 3, (150, 86, 62))
    br = noise(H, W, 3, 14, .6, 3, seed=12); s.A[:] = np.clip(s.A * (.88 + .24 * br)[..., None], 0, 1); s.H[:] = br; s.M[:] = s.A * np.array([.50, .46, .38]); s.R[:] = .7


def kitchen(s):
    """Counter wall: pass-through to the kitchen, back counter, clock, chalkboards, pie case, the TOM'S board."""
    W, H = s.w, s.ht; g = np.random.default_rng(33); s.rect(0, 0, W, H, (168, 150, 122)); s.A[:] *= (1.05 - .2 * np.mgrid[0:H, 0:W][0] / H)[..., None]; s.rect(0, 0, W, 16, (116, 100, 80))
    s.rect(250, 158, 330, 118, (84, 50, 34)); s.rect(260, 168, 310, 100, (206, 196, 172), .42); s.rect(260, 168, 310, 14, (255, 244, 214), .8); s.rect(260, 204, 310, 5, (150, 152, 156))
    for i in range(24): a = 268 + i * 12.4; h = g.uniform(8, 20); s.rect(a, 204 - h, 10, h, g.integers(120, 240, 3), .6)
    for i in range(9): a = 272 + i * 33; h = g.uniform(14, 34); s.rect(a, 268 - h, 26, h, [(196, 198, 202), (232, 230, 222), (120, 124, 130)][i % 3], .5)
    s.rect(620, 150, 104, 270, (84, 50, 34)); s.rect(628, 158, 88, 262, (186, 190, 194), .4); s.rect(646, 186, 52, 82, (40, 52, 60), .5)
    s.rect(0, 286, 620, 14, (110, 82, 62)); s.rect(0, 300, 620, 120, (126, 110, 92)); s.rect(724, 286, 300, 14, (110, 82, 62)); s.rect(724, 300, 300, 120, (126, 110, 92))
    s.rect(40, 196, 180, 90, (150, 154, 160)); s.rect(50, 206, 160, 66, (244, 226, 180), .5); [s.rect(58 + 38 * i, 244 - 30 * (i % 2), 30, 14, c, .8) for i, c in enumerate(((196, 120, 50), (226, 180, 90), (160, 60, 40), (210, 150, 80)))]
    s.rect(196, 40, 54, 60, (98, 58, 34)); s.paint(s.disc(223, 66, 21), (240, 232, 206), .5); s.line(223, 66, 223, 52, 3, (20, 20, 20)); s.line(223, 66, 234, 70, 3, (20, 20, 20)); s.rect(206, 100, 34, 34, (60, 92, 130), .4); s.paint(s.disc(223, 116, 13), (210, 40, 44), .5)
    for a, b, w, h, L in ((610, 28, 236, 96, ("SUPREME OMELETTE", "STRAWBERRY FRENCH TOAST", "GREEK LEMON SOUP")), (744, 132, 92, 92, ("FRESH", "BAKERY", "CINNAMON", "ROLLS"))):
        s.rect(a, b, w, h, (120, 72, 46)); s.rect(a + 6, b + 6, w - 12, h - 12, (22, 30, 30))
        for i, t in enumerate(L): q = (h - 20) / len(L); s.paint(s.text("chalk", t, a + 14, b + 12 + i * q, w - 28, q * .6, fit=True), [(236, 232, 214), (250, 220, 120), (150, 226, 170), (250, 170, 140)][i % 4], .6)
    s.rect(868, 152, 104, 112, (196, 116, 48), .4); s.paint(s.text("sign", "TOM'S", 876, 158, 88, 26), (170, 30, 26), .5); s.paint(s.text("sign", "RESTAURANT", 876, 188, 88, 18), (36, 22, 18), .2); s.paint(s.disc(920, 232, 28, 18), (244, 238, 222), .6)
    for a, c in ((748, (30, 30, 34)), (800, (46, 44, 46)), (900, (190, 34, 40)), (956, (60, 62, 68))): s.rect(a, 234 if a < 860 else 270, 42, 52 if a < 860 else 16, c, .2)
    s.M[:] = np.maximum(s.M, s.A * np.array([.34, .29, .20])); s.R[:] = .7


def backbar(s):
    """Mirror-backed bottle shelves, lit from below."""
    W, H = s.w, s.ht; g = np.random.default_rng(71); y = np.mgrid[0:H, 0:W][0]; s.A[:] = np.array([.42, .24, .10]) * (.5 + .7 * (y % 100) / 100)[..., None]; s.M[:] = s.A * np.array([1.15, .95, .7]); cols = [(214, 138, 40), (196, 86, 26), (240, 226, 196), (70, 150, 80), (236, 190, 70), (150, 40, 40), (90, 150, 210), (120, 62, 24)]
    for r in range(3):
        b = (r + 1) * 100 - 8; a = 8.0
        while a < W - 24:
            w, h = g.uniform(15, 25), g.uniform(50, 80); c = np.array(cols[int(g.integers(8))]); s.rect(a, b - h * .68, w, h * .68, c, .95); s.rect(a + w * .33, b - h, w * .34, h * .36, c * .8, .8); s.rect(a + w * .3, b - h - 3, w * .4, 6, (40, 34, 30), .2); s.rect(a + 1, b - h * .46, w - 2, h * .24, np.array((238, 226, 196)) * g.uniform(.7, 1), .55); s.rect(a + 2, b - h * .64, 3, h * .54, (255, 246, 220), 1.0); a += w + g.uniform(3, 8)
        s.rect(0, b, W, 8, (255, 206, 128), 1.0)
    s.R[:] = .25


# ------------------------------------------------------------------------------------------------ trim and ground sheets
def bond(h, w, rows, cols, off=.5, jx=5, jy=3, seed=0, stack=False):
    """Running bond. Returns (joint mask 0..1, per-brick random, second random, edge distance in pixels)."""
    g = np.random.default_rng(seed); y, x = np.mgrid[0:h, 0:w] + .5; r = (y / h * rows).astype(int); xs = (x / w * cols + (0 if stack else (r % 2) * off)) % cols; c = xs.astype(int); ex = np.minimum(xs - c, c + 1 - xs) * w / cols; fy = y / h * rows - r; ey = np.minimum(fy, 1 - fy) * h / rows
    return np.clip(1 - np.minimum(ex - jx / 2, ey - jy / 2), 0, 1), g.random((rows, cols))[r, c], g.random((rows, cols))[r, c], np.minimum(ex, ey)


def ramp(t, *cols):
    """Blend through sRGB byte colours with t in 0..1."""
    C = np.array(cols, float) / 255; t = np.clip(t, 0, 1) * (len(C) - 1); i = np.minimum(t.astype(int), len(C) - 2); f = (t - i)[..., None]; return C[i] * (1 - f) + C[i + 1] * f


def band_texture(k, h, hm, wm):
    """albedo, height, roughness, metal, emission share for one trim band."""
    w = N; n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, w, hm, wm, b, lo, hi, 100 + 17 * s + len(k) * 7 + ord(k[0])); fine = n(.3, 30, s=1); mid = n(1.2, .5, s=2); y, x = np.mgrid[0:h, 0:w]; met = 0.0; em = None; one = np.ones((h, w))
    if k == "BRICK":                                    # long thin buff Roman brick, raked joints
        j, r1, r2, e = bond(h, w, 14, 14, .5, 5, 3.4, 3); a = ramp(.15 + .7 * r1 + .5 * (mid - .5), (136, 82, 46), (178, 116, 66), (202, 144, 88), (212, 162, 106)) * (.86 + .28 * fine)[..., None]; a[r2 > .93] *= .74; a = a * (1 - j[..., None]) + np.array([.50, .41, .32]) * (.8 + .3 * fine)[..., None] * j[..., None]; return a, np.clip(e / 4, 0, 1) * .75 + .18 * fine + .08 * r2, .84 + .1 * j, met, em
    if k == "FRIEZE":                                   # woven field between two soldier courses
        j, r1, r2, e = bond(h, w, 14, 14, .5, 5, 3.4, 5); blk = (((x * 28 // w) // 2 + (y * 14 // h) // 2) % 2) * 1.0; tone = .12 + .5 * r1 + .42 * blk - .06 + .5 * (mid - .5); s0 = h / 14; sol = (y < 2.6 * s0) | (y > h - 2.6 * s0); xs = x / w * 64; ex = np.minimum(xs % 1, 1 - xs % 1) * w / 64; ey = np.where(y < h / 2, np.abs(2.6 * s0 - y), np.abs(y - h + 2.6 * s0)); ee = np.minimum(ex, np.minimum(ey, np.minimum(y, h - y) + 2)); js = np.clip(1 - (ee - 2), 0, 1)
        rs = np.random.default_rng(6).random(64)[(xs.astype(int)) % 64]; tone = np.where(sol, .2 + .6 * rs, tone); j = np.where(sol, js, j); e = np.where(sol, ee, e); a = ramp(tone, (126, 74, 42), (172, 110, 62), (198, 140, 84), (210, 160, 104)) * (.86 + .28 * fine)[..., None]; streak = np.clip((n(1.2, .3, 3, 4) - .5) * 2, 0, 1); a *= (1 - .22 * streak * (1 - y / h))[..., None]
        return a * (1 - j[..., None]) + np.array([.48, .39, .30]) * (.8 + .3 * fine)[..., None] * j[..., None], np.clip(e / 4, 0, 1) * .7 + .25 * np.where(sol, .6, blk) + .15 * fine, .84 + .1 * j, met, em
    if k == "RED":
        j, r1, r2, e = bond(h, w, 14, 20, .5, 4, 3, 8); a = ramp(.1 + .75 * r1 + .5 * (mid - .5), (92, 34, 28), (134, 52, 40), (158, 66, 50), (118, 44, 40)) * (.84 + .3 * fine)[..., None]; return a * (1 - j[..., None]) + np.array([.40, .33, .29]) * j[..., None], np.clip(e / 4, 0, 1) * .8 + .15 * fine, .80 + .12 * j, met, em
    if k == "TILE":                                     # black glazed tile, yellow grout, a strip of yellow mosaic
        a = np.zeros((h, w, 3)); hgt = np.zeros((h, w)); ro = one * .9; grout = np.array([.84, .68, .34]); a[:] = grout * (.8 + .3 * fine)[..., None]; g = np.random.default_rng(4); px = w / 64; rows = [(0, 30)] + [(46 + i * 29.2, 46 + (i + 1) * 29.2) for i in range(5)]; fx = (x + .5) % px; cx = (x // px).astype(int)
        for i, (r0, r1) in enumerate(rows): m = (y + .5 > r0 + 1.6) & (y + .5 < r1 - 1.6) & (fx > 1.6) & (fx < px - 1.6); t = g.random(64)[cx]; a[m] = (np.array([.050, .052, .060]) * (.7 + .8 * t)[..., None] + .03 * (mid - .4)[..., None])[m]; ed = np.minimum(np.minimum(y - r0, r1 - y), np.minimum(fx, px - fx)); hgt[m] = np.clip(ed[m] / 5, 0, 1); ro[m] = .10 + .08 * fine[m]
        sx = w / 128; fx = (x + .5) % sx; c2 = (x // sx).astype(int); m = (y > 31) & (y < 44) & (fx > 1) & (fx < sx - 1); t = g.random(128)[c2]; a[m] = (np.array([.93, .74, .10]) * (.82 + .25 * t)[..., None])[m]; b = m & (c2 % 8 == 3); a[b] = .05; hgt[m] = .7; ro[m] = .2; return a, hgt, ro, met, em
    if k == "PANEL":                                    # ochre painted vertical boarding
        p = (x / w * 40) % 1; gr = np.clip(1 - np.abs(p - .5) * 26, 0, 1); a = np.array([.800, .575, .315]) * (.93 + .14 * mid - .5 * gr + .06 * (fine - .5))[..., None]; peel = n(1.1, 2, s=5) > .79; a[peel] = a[peel] * .5 + np.array([.62, .54, .42]) * .5; return a, .6 - .6 * gr + .1 * fine, .70 + .1 * mid, met, em
    if k == "STUCCO":                                   # pebble-dash
        peb = n(.0, 45, 110, 6); a = np.array([.92, .90, .87]) * (.80 + .34 * peb + .10 * (n(1.0, 1.5, s=7) - .5))[..., None]; return a, peb, .93 * one, met, em
    if k == "CLAY": a = np.array([.94, .92, .90]) * (.76 + .32 * mid + .22 * (fine - .5))[..., None]; return a, .5 * mid + .3 * fine, .52 + .3 * mid, met, em
    if k in ("WOOD", "WALNUT"):
        gr = noise(h, w, hm * 14, wm * .6, 1.0, .5, seed=61 + len(k)); a = (np.array([.90, .87, .83]) if k == "WOOD" else np.array([.36, .175, .095])) * (.68 + .55 * gr + .12 * (fine - .5))[..., None]; return a, gr, (.82 if k == "WOOD" else .38) * one, met, None if k == "WOOD" else (.22, .17, .10)
    if k == "VINYL":                                    # oxblood buttoned vinyl
        u, v = x / w * 64, y / h * 2; du = np.minimum(np.abs((u + v) % 2 - 1), np.abs((u - v) % 2 - 1)); bt = np.hypot((u + .5 * 0) % 1 - .5, (v % 1) - .5); puff = np.clip(du * 2.2, 0, 1) ** .6; a = np.array([.40, .070, .060]) * (.45 + .62 * puff + .12 * (fine - .5))[..., None]; return a, puff, .30 + .12 * (1 - puff), met, (.30, .22, .16)
    if k == "FORMICA": a = ramp(mid * .9 + .2 * (fine - .5), (118, 90, 68), (150, 118, 92), (172, 142, 114)); return a, .5 * one, .34 * one, met, (.30, .24, .16)
    if k == "CARPET": a = np.array([.235, .125, .090]) * (.6 + .8 * fine)[..., None]; return a, fine, .97 * one, met, (.30, .24, .16)
    if k == "CEIL":                                     # 60 cm lay-in tiles
        ex = np.minimum((x / w * 16) % 1, 1 - (x / w * 16) % 1) * w / 16; ey = np.minimum((y / h * 2) % 1, 1 - (y / h * 2) % 1) * h / 2; gr = np.minimum(ex, ey) < 2; a = np.array([.83, .80, .74]) * (.92 + .16 * (fine - .5))[..., None]; a[gr] = (.66, .64, .60); return a, .5 + .3 * fine - .4 * gr, .9 * one, met, (.52, .44, .31)
    if k == "PAINT": a = np.array([.97, .97, .97]) * (.92 + .10 * mid + .05 * (fine - .5))[..., None]; return a, .5 + .2 * fine, .58 + .12 * mid, met, em
    if k == "METAL": a = np.array([.95, .95, .95]) * (.90 + .12 * mid)[..., None]; return a, .5 * one, .30 + .18 * mid, .75, em
    if k == "CANVAS": wv = .5 + .25 * np.sin(x * math.pi / 2) + .25 * np.sin(y * math.pi / 2); a = np.array([.088, .090, .100]) * (.75 + .25 * wv + .5 * (mid - .3))[..., None]; return a, wv, .90 * one, met, em
    if k == "TEAL": a = np.array([.300, .735, .760]) * (.95 + .08 * (mid - .5))[..., None]; return a, .5 + .1 * fine, .8 * one, met, (.40, .36, .28)
    a = np.array([.640, .560, .450]) * (.90 + .2 * (mid - .5) + .06 * (fine - .5))[..., None]; return a, .5 + .1 * fine, .8 * one, met, (.34, .27, .18)


def ground_texture(k, h, hm, wm):
    w = N; n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, w, hm, wm, b, lo, hi, 300 + 13 * s + ord(k[0])); fine = n(.25, 40, s=1); mid = n(1.3, .3, s=2); y, x = np.mgrid[0:h, 0:w]; one = np.ones((h, w))
    if k == "CONC":                                     # 1.5 m flags, tooled joints, gum and stains
        g = np.maximum(np.clip(1 - (np.minimum(x % (w / 4), w / 4 - x % (w / 4)) - 2) / 2, 0, 1), np.clip(1 - (np.minimum(y % (h / 2), h / 2 - y % (h / 2)) - 1.5) / 1.5, 0, 1)); a = .64 + .10 * (mid - .5) + .14 * (fine - .5); gum = n(.0, 6, 13, 3) > .96; a = np.where(gum, a * .78, a) * (1 - .45 * g); a *= 1 - .07 * np.clip((n(1.6, .3, 2, 4) - .58) * 4, 0, 1); return np.dstack([a, a * .985, a * .95]), .4 * fine + .3 * mid - .9 * g, .90 - .06 * mid, 0
    if k == "ASPH":
        a = .31 + .20 * (fine - .5) + .07 * (mid - .5); st = np.random.default_rng(5).random((h, w)); a = np.where(st > .996, .46 + .2 * fine, a); cr = np.clip(1 - np.abs(n(1.7, .4, 25, 3) - .5) / .0035, 0, 1) * np.clip((n(1.7, .2, 2, 4) - .52) * 8, 0, 1); oil = np.clip((n(1.5, .6, 4, 5) - .70) * 4, 0, 1); a = a * (1 - .55 * cr) * (1 - .13 * oil); return np.dstack([a, a * 1.005, a * 1.02]), .6 * fine + .3 * mid - .8 * cr, .94 - .25 * oil, 0
    d = np.clip((n(1.3, .3, 9, 3) - .5) * 3.2, 0, 1); lap = np.clip(1 - np.abs(x % (w / 9) - w / 18) / 2, 0, 1); a = .78 - .36 * d * (.6 + .6 * fine) - .10 * lap + .05 * (fine - .5); return np.dstack([a, a * 1.0, a * .99]), .3 * fine + .4 * lap - .2 * d, .55 + .35 * d, .15


def sheet(bands, rows, fn, ks):
    al, nr, om, em = np.zeros((N, N, 3)), np.zeros((N, N, 3)), np.ones((N, N, 3)), np.zeros((N, N, 3))
    for k, (h, hm, wm, _) in bands.items():
        r = slice(*rows[k]); t = fn(k, h, hm, wm); al[r] = np.clip(t[0], .004, 1); nr[r] = normal_from(t[1], ks.get(k, 2.0)); om[r, :, 1] = np.clip(t[2], .05, 1); om[r, :, 2] = t[3]
        if len(t) > 4 and t[4] is not None: em[r] = np.clip(al[r] * np.array(t[4]) * 2, 0, 1)       # bright map, low emission strength
    return al, nr, om, em


def textures():
    t = sheet(BANDS, ROWS, band_texture, {"BRICK": 2.6, "FRIEZE": 2.6, "RED": 2.6, "TILE": 2.2, "STUCCO": 2.4, "VINYL": 4.0, "PANEL": 2.4, "FORMICA": .5, "PAINT": .6, "TEAL": .5, "TAUPE": .6}); g = sheet(GBANDS, GROWS, ground_texture, {"ROOF": 1.6})
    return {"TB_TrimInterior": t, "TB_Signage": tex_signage(), "TB_Ground": g[:3]}


# ------------------------------------------------------------------------------------------------ Blender: materials, objects, export
def load_img(tmp, name, a, data):
    """Write the PNG to disk, load it, reload it from disk, then pack: generated buffers can embed black in 5.3."""
    p = tmp / f"{name}.png"; write_png(p, a); im = bpy.data.images.load(str(p)); im.name = name; im.colorspace_settings.name = "Non-Color" if data else "sRGB"; im.reload(); im.pack(); return im


def make_materials(tmp, tex):
    mats = {}
    for name in MATS:
        m = bpy.data.materials.new(name); m.use_nodes = True; nt = m.node_tree; bs = nt.nodes["Principled BSDF"]; L = nt.links.new; mats[name] = m
        if name == "TB_GlassClear":                     # bronze-tinted plate glass
            bs.inputs["Base Color"].default_value = (.055, .060, .062, 1); bs.inputs["Alpha"].default_value = .34; bs.inputs["Roughness"].default_value = .05
            if hasattr(m, "surface_render_method"): m.surface_render_method = "BLENDED"
            continue
        t = tex[name]

        def node(im): q = nt.nodes.new("ShaderNodeTexImage"); q.image = im; return q.outputs["Color"]
        vc = nt.nodes.new("ShaderNodeVertexColor"); vc.layer_name = "Color"; mx = nt.nodes.new("ShaderNodeMix"); mx.data_type = "RGBA"; mx.blend_type = "MULTIPLY"; mx.inputs[0].default_value = 1.0
        L(node(load_img(tmp, name + "_albedo", t[0], False)), mx.inputs[6]); L(vc.outputs["Color"], mx.inputs[7]); L(mx.outputs[2], bs.inputs["Base Color"])
        nm = nt.nodes.new("ShaderNodeNormalMap"); L(node(load_img(tmp, name + "_normal", t[1], True)), nm.inputs["Color"]); L(nm.outputs["Normal"], bs.inputs["Normal"])
        sp = nt.nodes.new("ShaderNodeSeparateColor"); L(node(load_img(tmp, name + "_orm", t[2], True)), sp.inputs[0]); L(sp.outputs[1], bs.inputs["Roughness"]); L(sp.outputs[2], bs.inputs["Metallic"])
        if len(t) > 3: L(node(load_img(tmp, name + "_emission", t[3], False)), bs.inputs["Emission Color"]); bs.inputs["Emission Strength"].default_value = 1.8 if name == "TB_Signage" else .35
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
    root = bpy.data.objects.new("TomsBar_Markers", None); sc.objects.link(root)
    for n, p, R, sca in MARK:
        e = bpy.data.objects.new(n, None); sc.objects.link(e); e.parent = root; r = TO_B @ Matrix(R.tolist()) @ TO_B.transposed(); e.matrix_world = Matrix.Translation(TO_B @ Vector(p)) @ r.to_4x4() @ Matrix.Diagonal((sca[0], sca[2], sca[1], 1))


def patch_glb(path):
    """Set outright the material flags the exporter guesses at."""
    b = path.read_bytes(); n = struct.unpack_from("<I", b, 12)[0]; j = json.loads(b[20:20 + n]); rest = b[20 + n:]
    for m in j["materials"]:
        g = m["name"] == "TB_GlassClear"; m.pop("alphaCutoff", None); m["alphaMode"] = "BLEND" if g else "OPAQUE"; m["doubleSided"] = g
    s = json.dumps(j, separators=(",", ":")).encode(); s += b" " * (-len(s) % 4); path.write_bytes(struct.pack("<4sII", b"glTF", 2, 20 + len(s) + len(rest)) + struct.pack("<I4s", len(s), b"JSON") + s + rest)


# ------------------------------------------------------------------------------------------------ checks
SITE = (X_LW, -31.47, Z_LN, 644.30)                     # whole model: x0, x1, z0, z1


def check_geometry():
    """Everything that can be proved without Blender. Returns the triangle count."""
    tris, stats = 0, {}; lo, hi = np.full(3, 1e9), np.full(3, -1e9)
    for (o, m), b in BUCKETS.items():
        v = np.array(b.v); assert np.isfinite(v).all() and np.isfinite(np.array(b.uv)).all(), (o, m); assert len(b.v) == len(b.uv) == len(b.c) and len(b.f) == len(b.s), (o, m)
        t = sum(len(f) - 2 for f in b.f); tris += t; stats[o] = stats.get(o, 0) + t; lo, hi = np.minimum(lo, v.min(0)), np.maximum(hi, v.max(0)); a = [np.linalg.norm(normal([v[i] for i in f])) for f in b.f]; assert min(a) > 1e-7, (o, m, "degenerate face")
        vv = np.array(b.uv)[:, 1]; assert vv.min() >= 0 and vv.max() <= 1, (o, m, "v leaves the sheet")
    print("triangles", stats, "total", tris, "markers", len(MARK)); print("bounds", lo.round(3), hi.round(3)); check_bounds(lo, hi); assert MIN_TRIS <= tris <= MAX_TRIS, tris; return tris


def check_bounds(lo, hi):
    for got, want, what in ((lo[0], SITE[0], "west"), (hi[0], SITE[1], "east"), (lo[2], SITE[2], "north"), (hi[2], SITE[3], "south"), (hi[1], TOP, "tower tip / MAX_HEIGHT")): assert abs(got - want) < .02, f"{what}: {got:.3f}, expected {want:.3f}"
    for w, L in ((W_S, 16.42), (W_E, 31.22), (W_N, 18.60), (W_W, 33.50), (W_C, 3.24)): assert abs(w.L - L) < .01, w.L


def verify_glb(path):
    data = path.read_bytes(); n = struct.unpack_from("<I", data, 12)[0]; g = json.loads(data[20:20 + n]); blob = data[28 + n:]; tris, lo, hi = 0, np.full(3, 1e9), np.full(3, -1e9); names = {q["name"]: q for q in g["nodes"]}
    for q in ("Toms_Building", "Toms_Roof", "Toms_Signage", "Toms_Interior", "Toms_Lot", "TomsBar_Markers"): assert q in names, f"missing node {q}"
    kids = [g["nodes"][i]["name"] for i in names["TomsBar_Markers"]["children"]]; assert len(kids) == len(MARK) and sum(k.startswith("BOX_") for k in kids) >= 5 and sum(k.startswith("FLOOR_") for k in kids) >= 2
    for m in g["meshes"]:
        for p in m["primitives"]: a = g["accessors"][p["attributes"]["POSITION"]]; tris += g["accessors"][p["indices"]]["count"] // 3; lo, hi = np.minimum(lo, a["min"]), np.maximum(hi, a["max"]); assert "COLOR_0" in p["attributes"] or g["materials"][p["material"]]["name"] == "TB_GlassClear"
    check_bounds(lo, hi); assert MIN_TRIS <= tris <= MAX_TRIS, tris; gl = next(m for m in g["materials"] if m["name"] == "TB_GlassClear"); assert gl["alphaMode"] == "BLEND" and abs(gl["pbrMetallicRoughness"]["baseColorFactor"][3] - .34) < .01; assert len(g["images"]) >= 11, len(g["images"])
    tmp = Path(tempfile.mkdtemp(prefix="toms_verify_"))
    try:
        for i, im in enumerate(g["images"]):
            bv = g["bufferViews"][im["bufferView"]]; raw = blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]; assert raw[:8] == b"\x89PNG\r\n\x1a\n", im.get("name"); p = tmp / f"{i}.png"; p.write_bytes(raw); q = bpy.data.images.load(str(p)); q.colorspace_settings.name = "Non-Color"; a = np.empty(len(q.pixels), np.float32); q.pixels.foreach_get(a); a = a.reshape(-1, q.channels)[:, :3]
            print(f"  PNG {im.get('name', i):<24} {q.size[0]}x{q.size[1]}  max {a.max() * 255:.0f}  mean {a.mean() * 255:.0f}  {len(raw) / 1e6:.2f} MB"); assert tuple(q.size) == (N, N) and a.max() > .75, f"{im.get('name')} is black or the wrong size"; bpy.data.images.remove(q)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    print(f"RESULT {path.name}: {tris} tris, {len(g['materials'])} materials, {len(g['images'])} PNGs, {len(kids)} markers, {len(data) / 1e6:.1f} MB, bounds {lo.round(2)} .. {hi.round(2)}")


# ------------------------------------------------------------------------------------------------ inspection sheet
VIEWS = [("se_corner_39th_division", (-31.4, 48.6, 652.6), (-38.9, 49.55, 635.4), 27, 1.0), ("south_division_diner", (-46.2, 48.5, 652.6), (-46.0, 49.05, 639.0), 27, 1.0),
         ("east_chavez_lounge", (-22.6, 48.7, 611.2), (-36.0, 49.2, 618.2), 27, 1.0), ("closeup_neon_interior", (-34.6, 48.35, 645.6), (-40.6, 49.25, 636.6), 25, .28)]


def render_sheet(out):
    """Re-import the exported file into an empty scene and render what the game will get."""
    bpy.ops.wm.read_factory_settings(use_empty=True); bpy.ops.import_scene.gltf(filepath=str(OUT)); out.mkdir(parents=True, exist_ok=True); sc = bpy.context.scene; B = lambda p: Vector((p[0], -p[2], p[1]))
    me = bpy.data.meshes.new("Street"); y = 46.22; me.from_pydata([B(p) for p in ((-130, y, 560), (-130, y, 720), (40, y, 720), (40, y, 560))], [], [(0, 1, 2, 3)]); m = bpy.data.materials.new("Street"); m.use_nodes = True; m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (.07, .07, .075, 1); m.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = .9; me.materials.append(m); sc.collection.objects.link(bpy.data.objects.new("Street", me))
    w = bpy.data.worlds.new("Sky"); w.use_nodes = True; bg = w.node_tree.nodes["Background"]; bg.inputs[0].default_value = (.42, .55, .78, 1); sc.world = w; sun = bpy.data.lights.new("Sun", "SUN"); sun.color = (1, .93, .82); sun.angle = math.radians(2); so = bpy.data.objects.new("Sun", sun); so.rotation_euler = Vector(B((-.62, -.72, -.55))).to_track_quat("-Z", "Y").to_euler(); sc.collection.objects.link(so)
    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam")); sc.collection.objects.link(cam); sc.camera = cam; sc.render.engine = "CYCLES"; sc.cycles.samples = 64; sc.cycles.use_denoising = True; sc.cycles.transparent_max_bounces = 12; sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 512, 384, 100; sc.render.image_settings.file_format = "PNG"; sc.view_settings.view_transform = "AgX"; tiles = []
    for name, at, to, lens, day in VIEWS:
        cam.location = B(at); cam.rotation_euler = (B(to) - B(at)).to_track_quat("-Z", "Y").to_euler(); cam.data.lens = lens; sun.energy = 3.4 * day if day > .5 else 0.0; bg.inputs[1].default_value = .9 * day; p = out / f"{name}.png"; sc.render.filepath = str(p); bpy.ops.render.render(write_still=True)
        im = bpy.data.images.load(str(p)); a = np.empty(len(im.pixels), np.float32); im.pixels.foreach_get(a); a = a.reshape(im.size[1], im.size[0], im.channels)[::-1, :, :3]; tiles.append(a.copy()); bpy.data.images.remove(im)
    write_png(out / "sheet.png", np.vstack([np.hstack(tiles[:2]), np.hstack(tiles[2:])])); print(f"inspection sheet: {out / 'sheet.png'} (1024x768)")


def build():
    build_fronts(); build_corner(); build_roof(); build_interior(); build_site(); colliders(); return check_geometry()


def main():
    if "--check" in ARGS:
        build()
        for name, t in textures().items():
            for k, a in zip(("albedo", "normal", "orm", "emission"), t): assert a.shape == (N, N, 3) and np.isfinite(a).all() and a.max() > .75, (name, k, a.max()); print(f"  {name}_{k:<9} max {a.max():.2f} mean {a.mean():.2f}")
        print("CHECK OK"); return
    if bpy is None: sys.exit("run this inside Blender, or pass --check")
    bpy.ops.wm.read_factory_settings(use_empty=True); build(); tmp = Path(tempfile.mkdtemp(prefix="toms_tex_"))
    try:
        to_objects(make_materials(tmp, textures())); OUT.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", export_yup=True, export_apply=False, export_image_format="AUTO", export_tangents=True, export_vertex_color="ACTIVE", export_all_vertex_colors=False, export_animations=False, export_cameras=False, export_lights=False)
        patch_glb(OUT); verify_glb(OUT)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    if RENDER: render_sheet(RENDER)


if __name__ == "__main__":
    main()
