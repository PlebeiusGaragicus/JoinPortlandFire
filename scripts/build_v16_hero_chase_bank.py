#!/usr/bin/env python3
"""
V16  CHASE BANK HERO  (3902 SE Hawthorne Blvd, 1S1E01DA-8500-B1, SE corner of Chavez & Hawthorne)
------------------------------------------------------------------------------------------------
  python3 scripts/build_v16_hero_chase_bank.py --dry-run                          geometry checks, no Blender, no numpy
  Blender --background --python scripts/build_v16_hero_chase_bank.py              build, export, verify
  Blender --background --python scripts/build_v16_hero_chase_bank.py -- --render /tmp/v16_hero_chase_sheet

Measured, not invented:
  data/buildings.geojson                 footprint and MAX_HEIGHT 22.84 ft, MIN_HEIGHT 11.41 ft (the eave)
  godot_sim/data/sim_runtime.json        the DEM grid WorldData samples; everything on the ground is draped on it
  data/street_level_refs/bldg_1S1E01DA-8500-B1.jpg   taken from Hawthorne at the NE corner, looking SSW. The camera was solved from
                                         the footprint corners; eave, fascia, roof pitch, windows, ATM, pier and signs come from it
  data/ortho_tiles/ortho_station9_400m.jpg           hips, roof well, lot, stalls, islands, arrows, ADA bays, walks

What those sources show: the drive-thru canopy is the EAST wing of the footprint and its signed fascia faces Hawthorne. The
Hawthorne wall itself is blank brick. The customer walk and ADA bays are on the SOUTH side.
No source shows the west and south elevations. Their storefront bays, the Chavez entrance canopy with its walk-up ATM, the
lobby and the monument sign follow the art brief.

Authored in Godot world metres (x east, y up, z south), exported 1:1, mounted at the origin.
Empties under Chase_Markers: BOX_* solids, FLOOR_* walkable slabs, BOLLARD_* and POLE_* props (scale = size, as in FM_Markers).
"""
import json
import math
import random
import shutil
import struct
import sys
import zlib
from pathlib import Path

try:
    import numpy as np                  # textures only: the geometry and its dry run are plain Python
except ImportError:
    np = None

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "godot_sim" / "assets_v4" / "v16_hero_chase_bank.glb"
TMP = Path("/tmp/v16_hero_chase_textures")
FONT = Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf")
N = 2048
MIN_TRIS, MAX_TRIS = 10000, 16000
RNG = random.Random(3902)

# ------------------------------------------------------------------------------------------------ ground
_rt = json.loads((ROOT / "godot_sim/data/sim_runtime.json").read_text())["dem"]
_H, _NX, _NY = _rt["heights"], _rt["nx"], _rt["ny"]
if isinstance(_H[0], list):
    _H = [v for row in _H for v in row]


def dem(x, z):
    """Same bilinear sample as WorldData._sample_dem()."""
    fx = (x - _rt["xmin"]) / (_rt["xmax"] - _rt["xmin"]) * (_NX - 1)
    fy = (-z - _rt["ymin"]) / (_rt["ymax"] - _rt["ymin"]) * (_NY - 1)
    i, j = int(fx), int(fy)
    a, b = fx - i, fy - j
    h = lambda jj, ii: _H[jj * _NX + ii]
    return (h(j, i) * (1 - a) + h(j, i + 1) * a) * (1 - b) + (h(j + 1, i) * (1 - a) + h(j + 1, i + 1) * a) * b


# ------------------------------------------------------------------------------------------------ measured layout
FOOTPRINT = [(-4.97, -143.48), (-10.09, -143.51), (-10.15, -147.1), (-24.73, -147.18),
             (-24.82, -126.83), (-10.13, -126.75), (-10.19, -130.23), (-5.08, -130.21)]
B = 49.46                                   # building datum (DEM under the footprint)
HEIGHT = 6.96                               # coping of the roof well over B
LOT, WALK, KERB = 0.10, 0.21, 0.25          # lifts over the DEM, as in the Fred Meyer hero
FL = B + 0.14                               # lobby floor, level with the walks
EAVE, PITCH, RUN, OVER = B + 3.50, 0.40, 5.92, 0.20
XE, XW, ZN, ZS = -10.12, -24.82, -147.18, -126.79           # main block
PX0, PX1, PZ0, PZ1 = XW + RUN, -8.70, ZN + RUN, ZS - RUN    # lap-sided roof well, overhanging the drive-thru
CX1, CZ0, CZ1 = -4.97, -143.48, -130.21                     # canopy wing
CAN0, CAN1 = B + 2.88, B + 3.80                             # canopy soffit, fascia top
SHED_X = -6.30                                              # low edge of the small east tile slope
PIER_X, PIER_Z = -6.50, (-142.85, -130.90)
LOBBY = (-24.55, -16.40, -143.60, -127.05)                  # x0 x1 z0 z1
CEIL = B + 2.98


def srgb(r, g, b, k=1.0):
    f = lambda c: ((c / 255.0) / 12.92 if c <= 10.31 else ((c / 255.0 + 0.055) / 1.055) ** 2.4) * k
    return (f(r), f(g), f(b), 1.0)


def mul(c, k):
    return (min(1.0, c[0] * k), min(1.0, c[1] * k), min(1.0, c[2] * k), c[3])


WHITE, BRONZE, STEEL = (1, 1, 1, 1), srgb(58, 47, 38), srgb(196, 199, 202)
COPPER, GALV, BLACK = srgb(150, 92, 62), srgb(168, 172, 176), srgb(26, 27, 29)
CHASE_BLUE, YELLOW, PAINT = srgb(17, 122, 202), srgb(238, 184, 84), srgb(238, 238, 232)
ORANGE = srgb(236, 92, 30)

# ------------------------------------------------------------------------------------------------ vectors and mesh buckets
add = lambda a, b: (a[0] + b[0], a[1] + b[1], a[2] + b[2])
sub3 = lambda a, b: (a[0] - b[0], a[1] - b[1], a[2] - b[2])
scl = lambda a, k: (a[0] * k, a[1] * k, a[2] * k)
dot = lambda a, b: a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
cross = lambda a, b: (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
UP = (0.0, 1.0, 0.0)


def unit(a):
    k = math.sqrt(dot(a, a))
    return scl(a, 1.0 / k) if k > 1e-12 else a


def newell(p):
    n = (0.0, 0.0, 0.0)
    for i in range(len(p)):
        n = add(n, cross(p[i], p[(i + 1) % len(p)]))
    return n


UV_SCALE = {"Chase_Brick": 1 / 3.2, "Chase_Siding": 1 / 1.84, "Chase_BarrelTile": 1 / 2.4, "Chase_Asphalt": 1 / 8.0, "Chase_Concrete": 1 / 3.0}
BUCKETS = {}
OBJ = "Chase_Building"


class Bucket:
    def __init__(self):
        self.v, self.f, self.uv, self.c, self.s = [], [], [], [], []


def bucket(mat):
    return BUCKETS.setdefault((OBJ, mat), Bucket())


def face(mat, pts, uvs, col=WHITE, out=None):
    """One convex polygon, counter-clockwise from its visible side. `out` turns it to face that direction."""
    if out is not None and dot(newell(pts), out) < 0:
        pts, uvs = pts[::-1], uvs[::-1]
        col = col if isinstance(col[0], (int, float)) else col[::-1]
    b = bucket(mat)
    i = len(b.v)
    b.v += [tuple(map(float, p)) for p in pts]
    b.f.append(tuple(range(i, i + len(pts))))
    b.uv += uvs
    b.c += [col] * len(pts) if isinstance(col[0], (int, float)) else list(col)
    b.s.append(False)


def metric_uv(mat, pts):
    s = UV_SCALE.get(mat, 1.0)
    n = unit(newell(pts))
    if abs(n[1]) > 0.7:
        return [(p[0] * s, -p[2] * s) for p in pts]
    d = unit((n[2], 0.0, -n[0]))
    return [(dot(p, d) * s, p[1] * s) for p in pts]


def quad(mat, p, col=WHITE, reg=None, out=None):
    """p: bottom-left, bottom-right, top-right, top-left as seen. reg: atlas region, else metres."""
    if reg:
        u0, v0, u1, v1 = R(reg) if isinstance(reg, str) else reg
        uvs = [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]
    else:
        uvs = metric_uv(mat, p)
    face(mat, list(p), uvs, col, out)


def grid(mat, rows, uvs, col, out, smooth=True):
    """Rows of points sharing vertices, so smooth shading works across them."""
    b = bucket(mat)
    o, m = len(b.v), len(rows[0])
    for r, t in zip(rows, uvs):
        b.v += [tuple(map(float, p)) for p in r]
        b.uv += t
        b.c += [col] * m
    flip = dot(newell([rows[0][0], rows[0][1], rows[1][1], rows[1][0]]), out(0) if callable(out) else out) < 0
    for i in range(len(rows) - 1):
        for j in range(m - 1):
            q = (o + i * m + j, o + i * m + j + 1, o + (i + 1) * m + j + 1, o + (i + 1) * m + j)
            b.f.append(q[::-1] if flip else q)
            b.s.append(smooth)


def box(mat, x0, x1, y0, y1, z0, z1, col=WHITE, skip="", reg=None, yaw=0.0, at=None):
    """skip: faces left out, from  w e  (x), d u (y), n s (z). With `at`, the extents are local to that point and turned by yaw."""
    c, s = math.cos(yaw), math.sin(yaw)

    def q(x, y, z):
        return (x, y, z) if at is None else (at[0] + x * c + z * s, at[1] + y, at[2] - x * s + z * c)
    mid = q((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2)
    F = {"n": [(x1, y0, z0), (x0, y0, z0), (x0, y1, z0), (x1, y1, z0)], "s": [(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)],
         "w": [(x0, y0, z0), (x0, y0, z1), (x0, y1, z1), (x0, y1, z0)], "e": [(x1, y0, z1), (x1, y0, z0), (x1, y1, z0), (x1, y1, z1)],
         "u": [(x0, y1, z1), (x1, y1, z1), (x1, y1, z0), (x0, y1, z0)], "d": [(x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)]}
    for k, p in F.items():
        if k not in skip:
            p = [q(*v) for v in p]
            m = scl(add(add(p[0], p[1]), add(p[2], p[3])), 0.25)
            quad(mat, p, mul(col, {"u": 1.0, "d": 0.75}.get(k, 0.95)), reg, sub3(m, mid))


def cyl(mat, a, b, r0, r1, n, col=WHITE, cap=True, reg=None):
    """Smooth tube from a to b, with an end cap at b."""
    ax = unit(sub3(b, a))
    e = unit(cross(ax, (1, 0, 0) if abs(ax[0]) < 0.8 else UP))
    f = cross(ax, e)
    ring = lambda c, r: [add(c, add(scl(e, r * math.cos(2 * math.pi * i / n)), scl(f, r * math.sin(2 * math.pi * i / n)))) for i in range(n + 1)]
    A, T = ring(a, r0), ring(b, r1)
    u0, v0, u1, v1 = R(reg or "plain")
    uv = lambda v: [(u0 + (u1 - u0) * i / n, v) for i in range(n + 1)]
    grid(mat, [A, T], [uv(v0), uv(v1)], col, sub3(scl(add(A[0], A[1]), .5), a))
    if cap and r1 > 0:
        face(mat, T[:n], [((u0 + u1) / 2, (v0 + v1) / 2)] * n, col, ax)


class Wall:
    """p0 -> p1 runs left to right as seen from outside. u along the wall, v world height, d outward."""
    def __init__(s, p0, p1):
        s.o = (p0[0], 0.0, p0[1])
        d = (p1[0] - p0[0], 0.0, p1[1] - p0[1])
        s.L = math.sqrt(dot(d, d))
        s.u = scl(d, 1 / s.L)
        s.n = (-s.u[2], 0.0, s.u[0])

    def p(s, u, v, d=0.0):
        return (s.o[0] + s.u[0] * u + s.n[0] * d, v, s.o[2] + s.u[2] * u + s.n[2] * d)

    def q(s, mat, u0, u1, v0, v1, d=0.0, col=WHITE, reg=None, out=1):
        quad(mat, [s.p(u0, v0, d), s.p(u1, v0, d), s.p(u1, v1, d), s.p(u0, v1, d)], col, reg, scl(s.n, out))

    def b(s, mat, u0, u1, v0, v1, d0, d1, col=WHITE, skip="", reg=None):
        """Box standing off the wall. skip: l r (ends), t b (top, bottom), f (front)."""
        P = s.p
        if "f" not in skip: s.q(mat, u0, u1, v0, v1, d1, col, reg)
        if "l" not in skip: quad(mat, [P(u0, v0, d0), P(u0, v0, d1), P(u0, v1, d1), P(u0, v1, d0)], mul(col, .95), reg, scl(s.u, -1))
        if "r" not in skip: quad(mat, [P(u1, v0, d1), P(u1, v0, d0), P(u1, v1, d0), P(u1, v1, d1)], mul(col, .95), reg, s.u)
        if "t" not in skip: quad(mat, [P(u0, v1, d1), P(u1, v1, d1), P(u1, v1, d0), P(u0, v1, d0)], col, reg, UP)
        if "b" not in skip: quad(mat, [P(u0, v0, d0), P(u1, v0, d0), P(u1, v0, d1), P(u0, v0, d1)], mul(col, .75), reg, (0, -1, 0))

    def holes(s, mat, u0, u1, v0, v1, op, d=0.0, col=WHITE, out=1, reg=None, reveal=0.0):
        """The wall around openings [(u0, u1, v0, v1)], with brick returns `reveal` deep."""
        cuts = sorted({u0, u1} | {c for o in op for c in o[:2] if u0 < c < u1})
        for a, b in zip(cuts, cuts[1:]):
            at = v0
            for o in sorted((o for o in op if o[0] < (a + b) / 2 < o[1]), key=lambda o: o[2]):
                if o[2] > at + 1e-6: s.q(mat, a, b, at, o[2], d, col, reg, out)
                at = o[3]
            if v1 > at + 1e-6: s.q(mat, a, b, at, v1, d, col, reg, out)
        for a, b, c, e in op if reveal else ():
            P, k = s.p, mul(col, 0.9)
            quad(mat, [P(a, c, d), P(a, c, d - reveal), P(a, e, d - reveal), P(a, e, d)], k, reg, s.u)
            quad(mat, [P(b, c, d - reveal), P(b, c, d), P(b, e, d), P(b, e, d - reveal)], k, reg, scl(s.u, -1))
            quad(mat, [P(a, e, d - reveal), P(b, e, d - reveal), P(b, e, d), P(a, e, d)], k, reg, (0, -1, 0))
            quad(mat, [P(a, c, d), P(b, c, d), P(b, c, d - reveal), P(a, c, d - reveal)], k, reg, UP)


WN, WW = Wall(FOOTPRINT[2], FOOTPRINT[3]), Wall(FOOTPRINT[3], FOOTPRINT[4])       # Hawthorne, Chavez
WS, WE = Wall(FOOTPRINT[4], FOOTPRINT[5]), Wall(FOOTPRINT[5], FOOTPRINT[2])       # parking lot, drive-thru
zu = lambda z: FOOTPRINT[5][1] - z                                               # world z -> u on the drive-thru wall

# ------------------------------------------------------------------------------------------------ atlas layout, pixels from the top left
REG = {"clearance": (0, 64, 1024, 128), "monument": (1024, 64, 640, 512), "intwall": (1664, 64, 384, 512), "atmhead": (0, 192, 512, 128),
       "atmscreen": (512, 192, 384, 288), "keypad": (896, 192, 128, 128), "slot": (896, 320, 128, 160), "dne": (0, 320, 256, 256),
       "ada": (256, 320, 256, 256), "hours": (512, 480, 512, 96), "accent": (0, 576, 1024, 448), "office": (1024, 576, 1024, 448),
       "soffit": (0, 1024, 512, 512), "gravel": (512, 1024, 512, 512), "bark": (1024, 1024, 512, 512), "hedge": (1536, 1024, 512, 512),
       "leaf": (0, 1536, 768, 512), "intfloor": (768, 1536, 512, 512), "membrane": (1280, 1536, 384, 512), "louver": (1664, 1536, 384, 512)}
SWATCH = ["plain", "litwhite", "litblue", "led", "blue", "dark", "wood", "ceiling", "screen"]
REG.update({n: (i * 64, 0, 64, 64) for i, n in enumerate(SWATCH)})


def R(name, a0=0.0, b0=0.0, a1=1.0, b1=1.0):
    """Region -> (u0, v0, u1, v1), v up, two pixels inside the edge. a, b: a part of it."""
    x, y, w, h = REG[name]
    x, y, w, h = x + 2, y + 2, w - 4, h - 4
    return ((x + w * a0) / N, 1 - (y + h * (1 - b0)) / N, (x + w * a1) / N, 1 - (y + h * (1 - b1)) / N)


# ------------------------------------------------------------------------------------------------ markers
MARK = []
ID3 = ((1, 0, 0), (0, 1, 0), (0, 0, 1))         # columns: the local x, y and z axes


def mark(kind, pos, size=(1, 1, 1), axes=ID3):
    MARK.append((f"{kind}_{sum(m[0].startswith(kind + '_') for m in MARK):03d}", tuple(pos), axes, tuple(size)))


def solid(x0, x1, y0, y1, z0, z1):
    mark("BOX", ((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2), (x1 - x0, y1 - y0, z1 - z0))


def floor(x0, x1, z0, z1, lift, step=9.0, t=0.3):
    """Slabs tilted to the local grade; their top faces lie on the drawn surface."""
    nx, nz = max(1, math.ceil((x1 - x0) / step)), max(1, math.ceil((z1 - z0) / step))
    for i in range(nx):
        for j in range(nz):
            a, b = x0 + (x1 - x0) * i / nx, x0 + (x1 - x0) * (i + 1) / nx
            c, d = z0 + (z1 - z0) * j / nz, z0 + (z1 - z0) * (j + 1) / nz
            mx, mz = (a + b) / 2, (c + d) / 2
            gx, gz = (dem(b, mz) - dem(a, mz)) / (b - a), (dem(mx, d) - dem(mx, c)) / (d - c)
            n = unit((-gx, 1.0, -gz))
            ex = unit((1.0, gx, 0.0))
            ez = cross(ex, n)
            y = (dem(a, c) + dem(b, c) + dem(a, d) + dem(b, d)) / 4 + lift
            mark("FLOOR", sub3((mx, y, mz), scl(n, t / 2)), ((b - a) * math.hypot(1, gx), t, (d - c) * math.hypot(1, gz)), (ex, n, ez))


# ------------------------------------------------------------------------------------------------ signs
GLYPHS = {   # the squared Chase wordmark, cap height 1, each part counter-clockwise or clockwise, no holes
    "C": (1.00, [[(1, 1), (.17, 1), (0, .83), (0, .17), (.17, 0), (1, 0), (.92, .2), (.24, .2), (.2, .24), (.2, .76), (.24, .8), (.92, .8)]]),
    "H": (0.95, [[(0, 0), (.2, 0), (.2, .4), (.75, .4), (.75, 0), (.95, 0), (.95, 1), (.75, 1), (.75, .6), (.2, .6), (.2, 1), (0, 1)]]),
    "A": (1.10, [[(0, 0), (.22, 0), (.55, .78), (.55, 1), (.42, 1)], [(1.10, 0), (.88, 0), (.55, .78), (.55, 1), (.68, 1)],
                 [(.305, .2), (.795, .2), (.719, .38), (.381, .38)]]),
    "S": (0.95, [[(.93, 1), (.15, 1), (0, .85), (0, .54), (.14, .4), (.75, .4), (.75, .2), (0, .2), (.05, 0), (.80, 0), (.95, .15), (.95, .46),
                  (.81, .6), (.2, .6), (.2, .8), (.88, .8)]]),
    "E": (0.90, [[(0, 0), (.9, 0), (.84, .2), (.2, .2), (.2, .4), (.78, .4), (.78, .6), (.2, .6), (.2, .8), (.84, .8), (.9, 1), (0, 1)]])}


def wordmark():
    """[(polygon)], total width, for cap height 1."""
    x, out = 0.0, []
    for ch in "CHASE":
        w, parts = GLYPHS[ch]
        out += [[(px + x, py) for px, py in p] for p in parts]
        x += w + (0.13 if ch in "HA" else 0.20)
    return out, x - 0.20


def octagon():
    """The four interlocking pieces of the Chase octagon, half width 1."""
    s, c, g, out = 0.36, 0.44, 0.03, []
    piece = [(-s + g, 1), (c, 1), (1, c), (1, s + g), (-s + g, s + g)]
    for _ in range(4):
        out.append(piece)
        piece = [(y, -x) for x, y in piece]
    return out


def ear_clip(P):
    area = sum(P[i][0] * P[(i + 1) % len(P)][1] - P[(i + 1) % len(P)][0] * P[i][1] for i in range(len(P)))
    idx = list(range(len(P))) if area > 0 else list(range(len(P)))[::-1]
    o = lambda a, b, c: (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    out = []
    while len(idx) > 3:
        for k in range(len(idx)):
            i, j, l = idx[k - 1], idx[k], idx[(k + 1) % len(idx)]
            a, b, c = P[i], P[j], P[l]
            if o(a, b, c) > 1e-9 and not any(o(a, b, P[m]) >= -1e-9 and o(b, c, P[m]) >= -1e-9 and o(c, a, P[m]) >= -1e-9 for m in idx if m not in (i, j, l)):
                out.append((i, j, l))
                idx.pop(k)
                break
        else:
            raise ValueError("polygon cannot be clipped")
    return out + [tuple(idx)]


def channel(w, P, at, k, d0, d1, face_reg, side_reg):
    """One raised sign part: a lit face and returns."""
    cu = lambda r: [((R(r)[0] + R(r)[2]) / 2, (R(r)[1] + R(r)[3]) / 2)]
    T = [(at[0] + x * k, at[1] + y * k) for x, y in P]
    for t in ear_clip(T):
        face("Chase_Atlas", [w.p(*T[i], d1) for i in t], cu(face_reg) * 3, WHITE, w.n)
    cw = sum(T[i][0] * T[(i + 1) % len(T)][1] - T[(i + 1) % len(T)][0] * T[i][1] for i in range(len(T))) < 0
    for i in range(len(T)):
        a, b = T[i], T[(i + 1) % len(T)]
        o = add(scl(w.u, b[1] - a[1]), scl(UP, a[0] - b[0]))
        face("Chase_Atlas", [w.p(*a, d0), w.p(*b, d0), w.p(*b, d1), w.p(*a, d1)], cu(side_reg) * 4, WHITE, scl(o, -1 if cw else 1))


def chase_sign(w, uc, vc, h, d=0.02, depth=0.11):
    """White channel letters, then the blue octagon, in the proportions of the photo. Centred on uc, vc."""
    parts, W = wordmark()
    r = 0.80 * h
    total = W * h + 0.42 * h + 2 * r
    u = uc - total / 2
    for p in parts:
        channel(w, p, (u, vc - h / 2), h, d, d + depth, "litwhite", "blue")
    for p in octagon():
        channel(w, p, (u + total - r, vc), r, d, d + depth, "litblue", "blue")


# ------------------------------------------------------------------------------------------------ building
def storefront(w, u0, u1, v0, v1, nu, rows, spandrel=0.0, d=-0.16, bar=0.06):
    """Tinted glass in a dark-bronze anodized frame with real mullions and a solid panel at the foot."""
    M = "Chase_Metal"
    if spandrel:
        w.b(M, u0, u1, v0, v0 + spandrel, d, d + 0.05, mul(BRONZE, 1.3), "lrb")
    w.q("Chase_Glass", u0, u1, v0 + spandrel, v1, d + 0.02)
    for i in range(nu + 1):
        c = min(max(u0 + (u1 - u0) * i / nu, u0 + bar / 2), u1 - bar / 2)
        w.b(M, c - bar / 2, c + bar / 2, v0, v1, d - 0.03, d + 0.08, BRONZE, "tb")
    for v in [v0 + bar / 2] + ([v0 + spandrel] if spandrel else []) + list(rows) + [v1 - bar / 2]:
        w.b(M, u0, u1, v - bar / 2, v + bar / 2, d - 0.03, d + 0.07, BRONZE, "lr")


def sill(w, u0, u1, v):
    w.b("Chase_Concrete", u0 - 0.06, u1 + 0.06, v - 0.09, v, -0.14, 0.06, srgb(214, 200, 178), "")


def doors(w, c, v0, v1):
    """A pair of glazed entrance doors with pulls, kick plates, a transom and the hours panel."""
    M, d = "Chase_Metal", -0.16
    top = v0 + 2.15
    w.q("Chase_Glass", c - 0.95, c + 0.95, v0, v1, d + 0.02)
    for s in (-1, 1):
        a, b = sorted((c + s * 0.02, c + s * 0.95))
        for u in (a, b - 0.09):
            w.b(M, u, u + 0.09, v0, top, d - 0.02, d + 0.06, BRONZE, "tb")
        w.b(M, a, b, v0, v0 + 0.25, d - 0.02, d + 0.06, BRONZE, "lrb")
        w.b(M, a, b, top - 0.09, top, d - 0.02, d + 0.06, BRONZE, "lrt")
        cyl(M, w.p(c + s * 0.17, v0 + 0.85, d + 0.12), w.p(c + s * 0.17, v0 + 1.30, d + 0.12), 0.016, 0.016, 6, STEEL)
        for v in (0.88, 1.27):
            w.b(M, c + s * 0.17 - 0.012, c + s * 0.17 + 0.012, v0 + v - 0.012, v0 + v + 0.012, d, d + 0.12, STEEL, "f")
    w.b(M, c - 0.95, c + 0.95, top, top + 0.10, d - 0.03, d + 0.10, BRONZE, "lr")
    w.q("Chase_Atlas", c + 0.20, c + 0.80, v0 + 1.45, v0 + 1.57, d + 0.03, WHITE, "hours")
    w.b("Chase_Concrete", c - 0.95, c + 0.95, v0 - 0.3, v0 + 0.01, d, 0.05, srgb(190, 186, 178), "lrb")


def atm(w, u, y, s=1.0):
    """Chase ATM: blue lit header, backlit screen, keypad shelf, slots, stainless surround. y: the ground in front of it."""
    A, M = "Chase_Atlas", "Chase_Metal"
    W = 0.48 * s
    w.b(M, u - W - .06, u + W + .06, y + .45, y + 2.06, 0, .10, STEEL, "")
    w.b(A, u - W, u + W, y + 1.72, y + 2.02, .10, .30, WHITE, "f", "blue")
    w.q(A, u - W, u + W, y + 1.72, y + 2.02, .30, WHITE, "atmhead")
    w.b(M, u - W, u + W, y + .52, y + .98, .10, .26, srgb(70, 74, 80), "")
    P = w.p                                                                       # raked fascia between shelf and header
    front = lambda a, b, v0, v1, reg, o=0.0: quad(A, [P(u + a * W, y + .98 + v0 * .74, .26 - .12 * v0 + o), P(u + b * W, y + .98 + v0 * .74, .26 - .12 * v0 + o),
                                                      P(u + b * W, y + .98 + v1 * .74, .26 - .12 * v1 + o), P(u + a * W, y + .98 + v1 * .74, .26 - .12 * v1 + o)], WHITE, reg, w.n)
    front(-1, 1, 0, 1, "dark")
    front(-.86, .36, .22, .96, "atmscreen", .012)
    front(.46, .90, .30, .96, "slot", .012)
    for a in (-1, 1):
        face(M, [P(u + a * W, y + .98, .10), P(u + a * W, y + .98, .26), P(u + a * W, y + 1.72, .14), P(u + a * W, y + 1.72, .10)], [(0, 0)] * 4, STEEL, scl(w.u, a))
        w.b(M, u + a * (W + .03) - .03, u + a * (W + .03) + .03, y + .98, y + 2.06, .10, .32, STEEL, "b")
    quad(A, [P(u - .30, y + .985, .42), P(u + .06, y + .985, .42), P(u + .06, y + 1.05, .255), P(u - .30, y + 1.05, .255)], WHITE, "keypad", add(UP, w.n))
    w.b(M, u - W, u + W, y + .90, y + .975, .26, .44, STEEL, "")
    w.q(A, u - W + .02, u + W - .02, y + 1.69, y + 1.715, .29, WHITE, "led")


def build_walls():
    lo, top = B - 0.55, EAVE + 0.02
    BR = "Chase_Brick"
    # Hawthorne: one blank painted-brick wall, as photographed
    for v0, v1, k in ((lo, B + 0.9, .93), (B + 0.9, top, 1.0)):
        WN.q(BR, 0, WN.L, v0, v1, 0, mul(WHITE, k))

    # Chavez: six bays between brick pilasters; blank, three storefronts, the walk-up ATM, the entrance
    bay = WW.L / 6
    sf = [(bay * i + .42, bay * (i + 1) - .42, FL, B + 2.72) for i in (1, 2, 3)]
    dc = bay * 5.5
    door = (dc - .95, dc + .95, FL, B + 2.72)
    WW.holes(BR, 0, WW.L, lo, top, sf + [door], reveal=0.16)
    for a, b, c, d in sf:
        storefront(WW, a, b, c, d, 3, [B + 2.18], spandrel=.50)
        WW.b("Chase_Concrete", a - .05, b + .05, FL - .12, FL, -.14, .05, srgb(200, 190, 172), "b")
    doors(WW, dc, FL, B + 2.72)
    # the lot side: storefront, main entrance, office window, service door
    bs = WS.L / 4
    s0, mc = (.55, bs - .42, FL, B + 2.72), bs * 1.5
    s1 = (mc - .95, mc + .95, FL, B + 2.72)
    s2 = (bs * 2 + .55, bs * 3 - .55, B + .95, B + 2.45)
    WS.holes(BR, 0, WS.L, lo, top, [s0, s1, s2], reveal=0.16)
    storefront(WS, *s0, 3, [B + 2.18], spandrel=.50)
    doors(WS, mc, FL, B + 2.72)
    storefront(WS, *s2, 3, [], d=-.13)
    sill(WS, s2[0], s2[1], s2[2])
    WS.q("Chase_Atlas", s2[0], s2[1], s2[2], s2[3], -.155, WHITE, "office")
    e = bs * 3.5
    WS.b("Chase_Metal", e - .5, e + .5, FL, FL + 2.15, 0, .05, BRONZE, "b")
    WS.b("Chase_Metal", e - .42, e + .42, FL + .05, FL + 2.07, .05, .07, srgb(150, 130, 106), "b")
    cyl("Chase_Metal", WS.p(e + .33, FL + 1.0, .07), WS.p(e + .33, FL + 1.0, .14), .03, .03, 6, STEEL)
    for w, n, step in ((WW, 6, bay), (WS, 4, bs)):
        for i in range(n + 1):
            c = min(max(step * i, .26), w.L - .26)
            w.b(BR, c - .25, c + .25, lo, B + 3.02, 0, .11, WHITE, "b")
            w.b("Chase_Concrete", c - .29, c + .29, B + .10, B + .34, 0, .15, srgb(206, 190, 166), "b")
        w.b("Chase_Siding", 0, w.L, B + 3.00, EAVE - .09, 0, .15, WHITE, "t")          # lap-wood band under the eave

    # drive-thru wall: measured window positions, the ATM, raked brick gables up to the roof well
    win = [(-143.3, -142.3), (-141.3, -139.75), (-136.85, -134.7), (-133.0, -130.4)]
    op = [(zu(b), zu(a), B + 1.05, B + 2.0) for a, b in win]
    WE.holes(BR, 0, WE.L, lo, top, op, reveal=0.26)
    for (a, b, c, d), n in zip(op, (1, 2, 2, 3)):
        WE.q("Chase_Atlas", a, b, c, d, -.26, WHITE, R("office", .1 * n, .1, .1 * n + .6, .95))
        storefront(WE, a, b, c, d, n, [], d=-.10, bar=.07)
        sill(WE, a, b, c)
    a, b = op[1][:2]
    WE.b("Chase_Metal", a + .25, b - .25, B + .72, B + 1.0, 0, .22, STEEL, "")          # deal drawer
    WE.b("Chase_Metal", a + .31, b - .31, B + .77, B + .95, .22, .235, srgb(120, 124, 128), "")
    atm(WE, zu(-138.1), dem(-9.6, -138.1) + LOT)
    for u_eave, u_top in ((0, RUN), (WE.L, WE.L - RUN)):
        p = [WE.p(u_eave, top), WE.p(u_top, top), WE.p(u_top, EAVE + RUN * PITCH)]
        face(BR, p, metric_uv(BR, p), WHITE, WE.n)

    # copper gutter and fascia board along the three eaves, leaders at the corners
    for w in (WN, WW, WS):
        a = 0 if w is WN else -OVER
        b = w.L if w is WS else w.L + OVER
        w.b("Chase_Metal", a, b, EAVE - .24, EAVE - .07, 0, OVER + .02, srgb(112, 84, 66), "")
        w.b("Chase_Metal", a, b, EAVE - .10, EAVE - .03, OVER + .02, OVER + .07, COPPER, "b")
    for w, u in ((WW, .62), (WW, WW.L - .62), (WS, .62), (WS, WS.L - .62)):
        y = dem(w.p(u, 0)[0], w.p(u, 0)[2]) + WALK
        cyl("Chase_Metal", w.p(u, y + .12, .17), w.p(u, EAVE - .1, .17), .045, .045, 6, COPPER, cap=False)
        cyl("Chase_Metal", w.p(u, y + .14, .15), w.p(u, y + .05, .34), .045, .045, 6, COPPER)
        for v in (y + .9, y + 2.3):
            w.b("Chase_Metal", u - .07, u + .07, v, v + .04, .11, .225, mul(COPPER, .8), "")


def build_entry_canopy():
    """The Chavez entrance: a small lap-sided canopy over the doors and the walk-up ATM."""
    bay = WW.L / 6
    u0, u1, y0, y1, out = bay * 4 + .1, WW.L - .1, B + 2.72, B + 3.38, 1.35
    WW.b("Chase_Siding", u0, u1, y0, y1, .0, out, WHITE, "tb")
    WW.b("Chase_Metal", u0 - .03, u1 + .03, y1, y1 + .05, 0, out + .04, BRONZE, "")
    soffit(lambda u, d: WW.p(u0 + (u1 - u0) * u, y0, out * d), 3, 1)
    for k in (.18, .5, .82):
        downlight(WW.p(u0 + (u1 - u0) * k, y0, out * .5))
    chase_sign(WW, (u0 + u1) / 2, (y0 + y1) / 2, .36, d=out)
    atm(WW, bay * 4.5, FL)


def soffit(P, nu, nv):
    for i in range(nu):
        for j in range(nv):
            quad("Chase_Atlas", [P(i / nu, j / nv), P((i + 1) / nu, j / nv), P((i + 1) / nu, (j + 1) / nv), P(i / nu, (j + 1) / nv)], WHITE, "soffit", (0, -1, 0))


def downlight(c, r=.13):
    ring = lambda q, y, n=10: [(c[0] + q * math.cos(2 * math.pi * i / n), c[1] + y, c[2] + q * math.sin(2 * math.pi * i / n)) for i in range(n)]
    u0, v0, u1, v1 = R("led")
    face("Chase_Atlas", ring(r, -.035), [((u0 + u1) / 2, (v0 + v1) / 2)] * 10, WHITE, (0, -1, 0))
    A, T = ring(r + .035, -.03), ring(r + .05, 0)
    grid("Chase_Metal", [A + A[:1], T + T[:1]], [[(0, 0)] * 11] * 2, WHITE, (1, 0, .3))


def build_canopy():
    """The east wing: a cantilevered lap-sided fascia on brick piers over two lanes."""
    S, M = "Chase_Siding", "Chase_Metal"
    N_, E_, S_ = Wall((CX1, CZ0), (XE, CZ0)), Wall((CX1, CZ1), (CX1, CZ0)), Wall((XE, CZ1), (CX1, CZ1))
    for w in (N_, E_, S_):
        w.q(S, 0, w.L, CAN0, CAN1 - .05)
        w.b(M, 0, w.L, CAN1 - .05, CAN1 + .02, -.18, .03, srgb(122, 104, 84), "b")
        w.q(S, 0, w.L, CAN0, CAN0 + .2, -.14, mul(WHITE, .8), out=-1)                # back of the drop below the soffit boards
        w.b(S, 0, w.L, CAN0 - .02, CAN0, -.14, .012, mul(WHITE, .85), "")
    quad("Chase_Atlas", [(XE, CAN1 - .02, CZ1), (CX1, CAN1 - .02, CZ1), (CX1, CAN1 - .02, CZ0), (XE, CAN1 - .02, CZ0)], WHITE, "membrane", UP)
    y = CAN0 + .10
    soffit(lambda u, v: (XE + (CX1 - XE) * u, y, CZ0 + (CZ1 - CZ0) * v), 2, 5)
    for x in (-8.75, -5.65):
        for k in range(4):
            downlight((x, y, CZ0 + 1.5 + 3.4 * k), .15)
    for z in PIER_Z:
        g = dem(PIER_X, z)
        box("Chase_Brick", PIER_X - .38, PIER_X + .38, g, CAN0 + .1, z - .38, z + .38, WHITE, "ud")
        box("Chase_Concrete", PIER_X - .43, PIER_X + .43, g, g + KERB + .14, z - .43, z + .43, srgb(206, 196, 180), "d")
        box(S, PIER_X - .42, PIER_X + .42, CAN0 - .14, CAN0 + .08, z - .42, z + .42, WHITE, "u")
    N_.q("Chase_Atlas", N_.L - (PIER_X - XE) - .19, N_.L - (PIER_X - XE) + .19, B + 1.35, B + 1.80, -(PIER_Z[0] - .38 - CZ0) + .01, WHITE, "dne")
    chase_sign(N_, CX1 + 7.62, (CAN0 + CAN1) / 2 + .01, .40)                         # text from x -6.0 to -8.3, as in the photo
    # clearance bar on chains over the entrance to the lane, at the south end
    y = CAN0 - .30
    a, b = -9.95, -7.05
    box("Chase_Atlas", a, b, y, y + .22, CZ1 + .20, CZ1 + .26, WHITE, "ns", "blue")
    quad("Chase_Atlas", [(a, y, CZ1 + .26), (b, y, CZ1 + .26), (b, y + .22, CZ1 + .26), (a, y + .22, CZ1 + .26)], WHITE, "clearance", (0, 0, 1))
    quad("Chase_Atlas", [(b, y, CZ1 + .20), (a, y, CZ1 + .20), (a, y + .22, CZ1 + .20), (b, y + .22, CZ1 + .20)], WHITE, "blue", (0, 0, -1))
    box(M, a, b, CAN0 + .10, CAN0 + .16, CZ1, CZ1 + .26, BRONZE, "")
    for x in (a + .25, b - .25):
        cyl(M, (x, y + .22, CZ1 + .23), (x, CAN0 + .1, CZ1 + .23), .012, .012, 4, STEEL, cap=False)


class Slope:
    """A tiled plane. o: where the wall line meets its left end seen from outside; r: horizontal direction up the roof."""
    def __init__(s, o, u, r, L, run, limit, y=EAVE):
        s.o, s.u, s.r, s.L, s.run, s.limit, s.y = o, u, r, L, run, limit, y
        s.n = unit(add(UP, scl(r, -PITCH)))
        s.k = math.hypot(1, PITCH)

    def p(s, u, t, h=0.0):
        return add(add((s.o[0], s.y + t * PITCH, s.o[1]), add(scl(s.u, u), scl(s.r, t))), scl(s.n, h))


BARREL = [(0, 0), (.045, .070), (.115, .094), (.185, .070), (.23, 0)]


def lay_tiles(s, low=-OVER, seed=0):
    """Individually modelled barrels at 0.30 m, laid in lapped lengths; the courses between laps are in the texture."""
    M, rnd = "Chase_BarrelTile", random.Random(seed)
    n = round(s.L / .30)
    pitch = s.L / n
    for i in range(n):
        u = i * pitch + .035
        top = min(s.run, s.limit(u + .115))
        if top - low < .10:
            continue
        m = max(1, round((top - low) / 1.55))
        k = rnd.uniform(.84, 1.0)
        for j in range(m):
            a, b = low + (top - low) * j / m, low + (top - low) * (j + 1) / m
            rows = [[s.p(u + x, t, h + lift) for x, h in BARREL] for t, lift in ((a, .045), (b + (.06 if j < m - 1 else 0), .012))]
            col = mul(WHITE, k * rnd.uniform(.93, 1.0))
            grid(M, rows, [[((i * .30 + .035 + x) / 2.4, t * s.k / 2.4) for x, _ in BARREL] for t in (a, b)], col, s.n)
        end = [s.p(u + x, low, h + .045) for x, h in BARREL]
        face(M, end, [((i * .30 + .035 + x) / 2.4, h / 2.4) for x, h in BARREL], mul(WHITE, .62), scl(s.r, -1))


def ridge_caps(a, b, r=.155, lift=.05, pitch=.47):
    """Overlapping half-round caps along a hip or a rake."""
    d = sub3(b, a)
    L = math.sqrt(dot(d, d))
    ax, n = scl(d, 1 / L), max(1, round(L / pitch))
    side = unit(cross(ax, UP))
    up = cross(side, ax)
    for i in range(n):
        rows, uv = [], []
        for t, q in ((i / n, r), ((i + 1) / n + .02, r * .84)):
            c = add(a, add(scl(d, min(t, 1)), scl(up, lift)))
            rows.append([add(c, add(scl(side, q * math.cos(math.pi * k / 4)), scl(up, q * math.sin(math.pi * k / 4)))) for k in range(5)])
            uv.append([(.035 / 2.4 + .23 / 2.4 * k / 4, t * L / 2.4) for k in range(5)])
        col = mul(WHITE, RNG.uniform(.80, .96))
        grid("Chase_BarrelTile", rows, uv, col, side)
        face("Chase_BarrelTile", rows[0], uv[0], mul(WHITE, .6), scl(ax, -1))


def build_roof():
    T, S, M = "Chase_BarrelTile", "Chase_Siding", "Chase_Metal"
    LN, LW = XE - XW, ZS - ZN
    sl = [Slope((XE + .08, ZN), (-1, 0, 0), (0, 0, 1), LN + .08 + OVER, RUN, lambda u: LN + .08 - u),
          Slope((XW, ZN - OVER), (0, 0, 1), (1, 0, 0), LW + 2 * OVER, RUN, lambda u: min(u - OVER, LW + OVER - u)),
          Slope((XW - OVER, ZS), (1, 0, 0), (0, 0, -1), LN + OVER + .08, RUN, lambda u: u - OVER),
          Slope((SHED_X, PZ1 + .04), (0, 0, -1), (-1, 0, 0), PZ1 - PZ0 + .08, SHED_X - PX1, lambda u: 99.0, CAN1 + .03)]
    for i, s in enumerate(sl):
        low = -OVER if i < 3 else -.05
        a, b = (0, 0) if i == 3 else ((0, 1) if i == 0 else ((1, 1) if i == 1 else (1, 0)))    # which ends are hips
        q = [(0, low), (s.L, low), (s.L - (s.run + OVER if b else 0), s.run), (s.run + OVER if a else 0, s.run)]
        face(T, [s.p(*v) for v in q], [(u / 2.4, t * s.k / 2.4) for u, t in q], mul(WHITE, .42), s.n)
        lay_tiles(s, low, seed=i)
        if i < 3:                                                                                # boarded eave soffit
            quad("Chase_Atlas", [s.p(0, -OVER, -.05), s.p(s.L, -OVER, -.05), s.p(s.L, 0, -.05), s.p(0, 0, -.05)], WHITE, "wood", (0, -1, 0))
    at = lambda x, z, t, h=0.03: (x, EAVE + t * PITCH + h, z)
    ridge_caps(at(XW - OVER, ZN - OVER, -OVER), at(PX0, PZ0, RUN))
    ridge_caps(at(XW - OVER, ZS + OVER, -OVER), at(PX0, PZ1, RUN))
    ridge_caps(at(XE + .06, ZN - OVER, -OVER), at(XE + .06, PZ0, RUN), .12)
    ridge_caps(at(XE + .06, ZS + OVER, -OVER), at(XE + .06, PZ1, RUN), .12)
    for z in (PZ0 - .02, PZ1 + .02):
        ridge_caps((SHED_X + .05, CAN1 + .04, z), (PX1, CAN1 + .03 + (SHED_X - PX1) * PITCH, z), .11)
    x, drop = XE + .11, OVER * PITCH                                                            # barge boards under the rakes
    for z0, z1 in ((ZN - OVER, PZ0), (ZS + OVER, PZ1)):
        p = [(x, EAVE - drop - .17, z0), (x, EAVE - drop + .03, z0), (x, EAVE + RUN * PITCH + .03, z1), (x, EAVE + RUN * PITCH - .17, z1)]
        face(M, p, [(0, 0)] * 4, srgb(104, 80, 64), (1, 0, 0))

    # the lap-sided roof well
    top, deck, jn, th = B + HEIGHT, B + 5.72, EAVE + RUN * PITCH - .1, .24
    wn, ws = Wall((PX1, PZ0), (PX0, PZ0)), Wall((PX0, PZ1), (PX1, PZ1))
    ww, we = Wall((PX0, PZ0), (PX0, PZ1)), Wall((PX1, PZ1), (PX1, PZ0))
    e = XE - PX1 - .06                                                                           # negative: its overhang, run on into the brick
    wn.q(S, 0, -e, CAN1 - .04, top - .06); wn.q(S, -e, wn.L, jn, top - .06)
    ws.q(S, ws.L + e, ws.L, CAN1 - .04, top - .06); ws.q(S, 0, ws.L + e, jn, top - .06)
    ww.q(S, 0, ww.L, jn, top - .06); we.q(S, 0, we.L, CAN1 + .6, top - .06)
    for z, o in ((PZ0, -1), (PZ1, 1)):                                                           # gables of the east slope
        p = [(PX1, CAN1 - .03, z), (SHED_X, CAN1 - .03, z), (SHED_X, CAN1 + .04, z), (PX1, CAN1 + .03 + (SHED_X - PX1) * PITCH, z)]
        face(S, p, metric_uv(S, p), WHITE, (0, 0, o))
    for w in (wn, ws, ww, we):
        w.q("Chase_Atlas", th, w.L - th, deck, top - .06, -th, WHITE, "membrane", -1)
        w.b(M, 0 if w in (wn, ws) else th, w.L if w in (wn, ws) else w.L - th, top - .07, top, -th - .02, .03, srgb(128, 108, 86), "")
    for w, a, b in ((wn, -e, wn.L), (ws, 0, ws.L + e), (ww, 0, ww.L)):                           # flashing where the tiles meet the well
        w.b(M, a, b, jn + .06, jn + .19, 0, .03, srgb(96, 78, 62), "b")
    x0, x1, z0, z1 = PX0 + th, PX1 - th, PZ0 + th, PZ1 - th
    for i in range(3):
        for j in range(2):
            a, b, c, d = x0 + (x1 - x0) * i / 3, x0 + (x1 - x0) * (i + 1) / 3, z0 + (z1 - z0) * j / 2, z0 + (z1 - z0) * (j + 1) / 2
            quad("Chase_Atlas", [(a, deck, d), (b, deck, d), (b, deck, c), (a, deck, c)], WHITE, "gravel", UP)
    for x, z, w, d in ((-15.9, -137.6, 2.0, 1.5), (-11.3, -135.3, 2.2, 1.6), (-12.0, -138.9, 1.3, 1.1)):
        box(M, x - w / 2 - .06, x + w / 2 + .06, deck, deck + .12, z - d / 2 - .06, z + d / 2 + .06, GALV, "d")
        box(M, x - w / 2, x + w / 2, deck + .12, deck + 1.02, z - d / 2, z + d / 2, srgb(208, 206, 198), "d")
        for o, q in ((1, z + d / 2 + .01), (-1, z - d / 2 - .01)):
            quad("Chase_Atlas", [(x - o * w * .42, deck + .22, q), (x + o * w * .02, deck + .22, q), (x + o * w * .02, deck + .92, q), (x - o * w * .42, deck + .92, q)], WHITE, "louver", (0, 0, o))
        cyl(M, (x + w * .24, deck + 1.02, z), (x + w * .24, deck + 1.10, z), d * .32, d * .32, 12, srgb(70, 72, 74))
        cyl(M, (x - w / 2 - .25, deck, z), (x - w / 2 - .25, deck + .5, z), .03, .03, 5, GALV, cap=False)
        cyl(M, (x - w / 2 - .25, deck + .5, z), (x - w / 2, deck + .5, z), .03, .03, 5, GALV, cap=False)
    box(M, -18.0, -17.1, deck, deck + .30, -135.0, -134.1, GALV, "d")                            # roof hatch
    box(M, -18.05, -17.05, deck + .30, deck + .38, -135.05, -134.05, srgb(214, 214, 210), "d")
    for x, z, h in ((-14.3, -134.2, .5), (-13.6, -139.9, .6), (-17.0, -139.6, .4)):
        cyl(M, (x, deck, z), (x, deck + h, z), .06, .06, 6, GALV)
    chase_sign(wn, PX1 + 16.2, B + 6.42, .50)                                                    # x -14.2 to -18.2, as in the photo
    chase_sign(ww, ww.L / 2, B + 6.42, .50)


# ------------------------------------------------------------------------------------------------ lobby
def plant(x, y, z, h, w, n=3):
    """Indoor ficus in a white planter."""
    cyl("Chase_Metal", (x, y, z), (x, y + .42, z), .17, .23, 8, srgb(226, 224, 216))
    cyl("Chase_Metal", (x, y + .40, z), (x, y + h * .6, z), .022, .016, 4, srgb(96, 72, 50), cap=False)
    a0, y0 = RNG.uniform(0, 3.14), y + h * .35
    for i in range(n):
        a = a0 + math.pi * i / n
        dx, dz = math.cos(a) * w / 2, math.sin(a) * w / 2
        quad("Chase_Foliage", [(x - dx, y0, z - dz), (x + dx, y0, z + dz), (x + dx, y + h, z + dz), (x - dx, y + h, z - dz)], mul(WHITE, RNG.uniform(.85, 1)), "leaf")


def build_lobby():
    A, M = "Chase_Atlas", "Chase_Metal"
    x0, x1, z0, z1 = LOBBY
    for i in range(2):
        for j in range(4):
            a, b, c, d = x0 + (x1 - x0) * i / 2, x0 + (x1 - x0) * (i + 1) / 2, z0 + (z1 - z0) * j / 4, z0 + (z1 - z0) * (j + 1) / 4
            quad(A, [(a, FL, d), (b, FL, d), (b, FL, c), (a, FL, c)], WHITE, "intfloor", UP)
    quad(A, [(x0, CEIL, z0), (x1, CEIL, z0), (x1, CEIL, z1), (x0, CEIL, z1)], WHITE, "ceiling", (0, -1, 0))
    za, zb = z0 + 2.2, z1 - 3.2                                                       # the blue accent wall behind the tellers
    for a, b, reg in ((z0, za, "intwall"), (za, zb, "accent"), (zb, z1, "intwall")):
        quad(A, [(x1, FL, a), (x1, FL, b), (x1, CEIL, b), (x1, CEIL, a)], WHITE, reg, (-1, 0, 0))
    quad(A, [(x0, FL, z0), (x1, FL, z0), (x1, CEIL, z0), (x0, CEIL, z0)], WHITE, "intwall", (0, 0, 1))
    bay, bs = WW.L / 6, WS.L / 4                                                      # inner faces of the outside walls
    op = [(bay * i + .42, bay * (i + 1) - .42, FL, B + 2.72) for i in (1, 2, 3)] + [(bay * 5.5 - .95, bay * 5.5 + .95, FL, B + 2.72)]
    WW.holes(A, z0 + 147.18, z1 + 147.18, FL, CEIL, op, -.24, WHITE, -1, "intwall")
    WS.holes(A, .27, x1 + 24.82, FL, CEIL, [(.55, bs - .42, FL, B + 2.72), (bs * 1.5 - .95, bs * 1.5 + .95, FL, B + 2.72)], -.24, WHITE, -1, "intwall")
    for i in range(3):
        for z in (-141.5, -137.5, -133.5, -129.5):
            x = x0 + 1.5 + 2.55 * i
            quad(A, [(x - .3, CEIL - .01, z - .6), (x + .3, CEIL - .01, z - .6), (x + .3, CEIL - .01, z + .6), (x - .3, CEIL - .01, z + .6)], WHITE, "led", (0, -1, 0))
    # teller counter with glass screens and monitors
    c0, c1 = za + .3, zb - .3
    box(A, -18.45, -17.85, FL, FL + 1.06, c0, c1, WHITE, "d", "wood")
    box(M, -18.55, -17.75, FL + 1.06, FL + 1.11, c0 - .05, c1 + .05, srgb(228, 226, 220), "")
    box(A, -18.47, -18.45, FL + .12, FL + .30, c0, c1, WHITE, "ed", "litblue")
    for i in range(4):
        z = c0 + (c1 - c0) * (i + .5) / 4
        quad("Chase_Glass", [(-18.40, FL + 1.11, z - .7), (-18.40, FL + 1.11, z + .7), (-18.40, FL + 1.75, z + .7), (-18.40, FL + 1.75, z - .7)], WHITE, None, (-1, 0, 0))
        box(M, -17.98, -17.94, FL + 1.18, FL + 1.52, z - .25, z + .25, BLACK, "")
        quad(A, [(-17.985, FL + 1.20, z - .23), (-17.985, FL + 1.20, z + .23), (-17.985, FL + 1.50, z + .23), (-17.985, FL + 1.50, z - .23)], WHITE, "screen", (-1, 0, 0))
        y = FL + 2.05                                                                 # pendants over the counter
        cyl(M, (-18.2, y + .22, z), (-18.2, CEIL, z), .008, .008, 3, BLACK, cap=False)
        cyl(M, (-18.2, y, z), (-18.2, y + .24, z), .17, .05, 10, BRONZE)
        face(A, [(-18.2 + .165 * math.cos(k * math.pi / 5), y + .01, z + .165 * math.sin(k * math.pi / 5)) for k in range(10)],
             [((R("led")[0] + R("led")[2]) / 2, (R("led")[1] + R("led")[3]) / 2)] * 10, WHITE, (0, -1, 0))
    # check-writing kiosk with a brochure header
    kx, kz = -21.6, -136.6
    box(A, kx - .28, kx + .28, FL, FL + 1.02, kz - .6, kz + .6, WHITE, "d", "wood")
    box(M, kx - .40, kx + .40, FL + 1.02, FL + 1.06, kz - .75, kz + .75, srgb(228, 226, 220), "")
    box(M, kx - .03, kx + .03, FL + 1.06, FL + 1.62, kz - .5, kz + .5, srgb(228, 226, 220), "d")
    for o in (-1, 1):
        quad(A, [(kx + o * .035, FL + 1.28, kz - o * -.45), (kx + o * .035, FL + 1.28, kz - o * .45), (kx + o * .035, FL + 1.58, kz - o * .45), (kx + o * .035, FL + 1.58, kz - o * -.45)], WHITE, "atmhead", (o, 0, 0))
    for z in (-141.9, -140.3):                                                        # waiting chairs
        box(M, -23.6, -22.95, FL + .25, FL + .45, z - .33, z + .33, srgb(44, 84, 132), "")
        box(M, -23.65, -23.5, FL + .25, FL + .88, z - .33, z + .33, srgb(44, 84, 132), "")
    for x, z in ((-23.9, -143.0), (-17.0, -127.9), (-23.9, -127.9), (-17.1, -143.0)):
        plant(x, FL, z, 2.1, 1.15)


# ------------------------------------------------------------------------------------------------ site
def drape(mat, x0, x1, z0, z1, lift, step=4.0, col=WHITE, reg=None):
    nx, nz = max(1, math.ceil((x1 - x0) / step)), max(1, math.ceil((z1 - z0) / step))
    X, Z = [x0 + (x1 - x0) * i / nx for i in range(nx + 1)], [z0 + (z1 - z0) * j / nz for j in range(nz + 1)]
    P = lambda x, z: (x, dem(x, z) + lift, z)
    for i in range(nx):
        for j in range(nz):
            quad(mat, [P(X[i], Z[j + 1]), P(X[i + 1], Z[j + 1]), P(X[i + 1], Z[j]), P(X[i], Z[j])], col, reg, UP)


def kerb(pts, top=KERB, w=.15, col=srgb(206, 202, 194), low=-.35):
    """A kerb of width w, centred on a polyline of (x, z)."""
    for (x0, z0), (x1, z1) in zip(pts, pts[1:]):
        L = math.hypot(x1 - x0, z1 - z0)
        nx, nz = -(z1 - z0) / L * w / 2, (x1 - x0) / L * w / 2
        n = max(1, math.ceil(L / 8))
        for i in range(n):
            a, b = (x0 + (x1 - x0) * i / n, z0 + (z1 - z0) * i / n), (x0 + (x1 - x0) * (i + 1) / n, z0 + (z1 - z0) * (i + 1) / n)
            P = lambda q, s, h: (q[0] + nx * s, dem(*q) + h, q[1] + nz * s)
            quad("Chase_Concrete", [P(a, -1, top), P(b, -1, top), P(b, 1, top), P(a, 1, top)], col, None, UP)
            for s in (-1, 1):
                quad("Chase_Concrete", [P(a, s, low), P(b, s, low), P(b, s, top), P(a, s, top)], mul(col, .9), None, (nx * s, 0, nz * s))


def stripe(x0, z0, x1, z1, w=.11, col=PAINT, lift=LOT + .014):
    L = math.hypot(x1 - x0, z1 - z0)
    nx, nz = -(z1 - z0) / L * w / 2, (x1 - x0) / L * w / 2
    n = max(1, math.ceil(L / 5))
    for i in range(n):
        a, b = (x0 + (x1 - x0) * i / n, z0 + (z1 - z0) * i / n), (x0 + (x1 - x0) * (i + 1) / n, z0 + (z1 - z0) * (i + 1) / n)
        quad("Chase_Atlas", [(q[0] + nx * s, dem(q[0], q[1]) + lift, q[1] + nz * s) for q, s in ((a, -1), (b, -1), (b, 1), (a, 1))], col, "plain", UP)


def hatch(x0, x1, z0, z1, gap=.85):
    """Diagonal white bars clipped to a rectangle, inside a border."""
    for a, b in (((x0, z0), (x1, z0)), ((x0, z1), (x1, z1))):
        stripe(*a, *b)
    d = z1 - z0
    x = x0
    while x < x1 - .1:
        e = min(x + d * .7, x1)
        stripe(x, z1, e, z1 - (e - x) / .7, .13)
        x += gap


def arrow(x, z, yaw, k=1.0, col=YELLOW):
    """The short, wide drive-lane arrow of the photo. yaw 0 points north, positive turns to the west."""
    c, s = math.cos(yaw), math.sin(yaw)
    P = lambda a, b: (lambda px, pz: (px, dem(px, pz) + LOT + .016, pz))(x + (a * c + b * s) * k, z + (-a * s + b * c) * k)
    u = R("plain")
    for p in ([(-.17, .75), (.17, .75), (.17, -.05), (-.17, -.05)], [(-.52, -.05), (.52, -.05), (0, -.75)]):
        face("Chase_Atlas", [P(*q) for q in p], [(u[0], u[1])] * len(p), col, UP)


def bed(x0, x1, z0, z1, kerbed=True):
    drape("Chase_Atlas", x0, x1, z0, z1, WALK, 3.0, WHITE, "bark")
    if kerbed:
        kerb([(x0, z0), (x1, z0), (x1, z1), (x0, z1), (x0, z0)], col=srgb(214, 200, 168))


def shrub(x, z, r, h, lift=WALK, col=WHITE):
    """A dense leafy core with loose leaf cards standing off it all round."""
    y, n = dem(x, z) + lift, 7
    u0, v0, u1, v1 = R("hedge")
    rows, uv = [], []
    for t, q in ((-.05, .66), (.35, .86), (.70, .70), (.90, .20)):
        rows.append([(x + r * q * math.cos(2 * math.pi * i / n + t), y + h * t, z + r * q * math.sin(2 * math.pi * i / n + t)) for i in range(n + 1)])
        uv.append([(u0 + (u1 - u0) * i / n, v0 + (v1 - v0) * max(0, t)) for i in range(n + 1)])
    grid("Chase_Atlas", rows, uv, mul(col, .62), sub3(scl(add(rows[0][0], rows[0][1]), .5), (x, y, z)))
    k = max(7, min(20, round(16 * r * h + 6)))
    for i in range(k):                                      # cards on a golden spiral, each roughly tangent to the crown
        f = (i + .5) / k
        a, e = i * 2.39996, math.asin(f * .98)
        o = (math.cos(a) * math.cos(e), math.sin(e), math.sin(a) * math.cos(e))
        c = (x + o[0] * r * .84, y + h * (.14 + .70 * o[1]), z + o[2] * r * .84)
        side = unit(cross(UP, o))
        up = cross(o, side)
        side, up = unit(add(side, scl(o, RNG.uniform(-.5, .5)))), unit(add(up, scl(o, RNG.uniform(-.55, .2))))
        w, g = r * RNG.uniform(.55, .75), h * RNG.uniform(.20, .28) + r * .12
        P = [add(c, add(scl(side, p * w), scl(up, q * g))) for p, q in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        m = RNG.choice((0, .5))
        quad("Chase_Foliage", P, mul(col, RNG.uniform(.78, 1.0)), R("leaf", m, .52, m + .5, 1.0))


def hedge(x0, x1, z0, z1, h):
    n = max(1, round((z1 - z0) / 1.6))
    for i in range(n):
        a, b = z0 + (z1 - z0) * i / n, z0 + (z1 - z0) * (i + 1) / n
        y = dem((x0 + x1) / 2, (a + b) / 2) + WALK
        box("Chase_Atlas", x0, x1, y - .05, y + h * RNG.uniform(.94, 1.04), a, b, mul(WHITE, RNG.uniform(.85, 1)), "d", "hedge")


def bollard(x, z, lift=LOT, col=STEEL):
    y = dem(x, z) + lift
    cyl("Chase_Metal", (x, y - .1, z), (x, y + .96, z), .075, .075, 10, col)
    cyl("Chase_Metal", (x, y + .96, z), (x, y + 1.0, z), .075, .045, 10, col)
    cyl("Chase_Metal", (x, y + .76, z), (x, y + .84, z), .079, .079, 10, CHASE_BLUE, cap=False)
    mark("BOLLARD", (x, y, z))


def wheel_stop(x, z, along_z):
    w, d = (.15, 1.8) if along_z else (1.8, .15)
    y = dem(x, z) + LOT
    box("Chase_Concrete", x - w / 2, x + w / 2, y - .02, y + .12, z - d / 2, z + d / 2, srgb(208, 204, 196), "d")


def light_pole(x, z, yaw):
    y = dem(x, z) + KERB
    M, top = "Chase_Metal", y + 5.6
    cyl("Chase_Concrete", (x, y - .2, z), (x, y + .5, z), .26, .26, 10, srgb(200, 196, 188))
    cyl(M, (x, y + .5, z), (x, top, z), .065, .05, 8, BRONZE)
    dx, dz = math.sin(yaw), math.cos(yaw)
    box(M, -.16, .16, -.05, .05, 0, .75, BRONZE, "", yaw=yaw, at=(x, top, z))
    quad("Chase_Atlas", [(x + dx * b + dz * a, top - .055, z + dz * b - dx * a) for a, b in ((-.12, .15), (.12, .15), (.12, .7), (-.12, .7))], WHITE, "led", (0, -1, 0))
    mark("POLE", (x, y, z), (1, 5.6, 1))


def cone(x, z):
    y = dem(x, z) + LOT
    box("Chase_Metal", x - .17, x + .17, y, y + .03, z - .17, z + .17, BLACK, "d")
    cyl("Chase_Metal", (x, y + .03, z), (x, y + .68, z), .125, .025, 8, ORANGE)
    cyl("Chase_Metal", (x, y + .36, z), (x, y + .48, z), .078, .061, 8, WHITE, cap=False)


LOT_RECTS = [(-10.12, 8.6, -147.30, -124.60), (-25.90, 8.6, -124.60, -111.0), (-25.90, 0.6, -111.0, -89.30)]
WALKS = [(-27.0, -24.82, -144.0, -124.60), (-24.82, -10.3, -126.79, -124.60), (-27.0, -10.15, -148.45, -147.18)]


def build_site():
    for r in LOT_RECTS:
        drape("Chase_Asphalt", *r, LOT)
        floor(*r, LOT)
    for r in WALKS:
        drape("Chase_Concrete", *r, WALK, 3.0, srgb(226, 222, 214))
        floor(*r, WALK)
    drape("Chase_Concrete", -27.4, -25.9, -105.7, -94.0, LOT + .01, 4, srgb(214, 210, 202))             # Chavez driveway apron
    floor(-27.4, -25.9, -105.7, -94.0, LOT + .01)
    drape("Chase_Concrete", -10.12, 8.6, -148.45, -147.30, LOT + .01, 4, srgb(214, 210, 202))           # Hawthorne driveway apron
    floor(-10.12, 8.6, -148.45, -147.30, LOT + .01)
    kerb([(8.67, -147.3), (8.67, -110.93), (.67, -110.93), (.67, -89.23), (-25.97, -89.23), (-25.97, -94.0)])
    kerb([(-25.97, -105.7), (-25.97, -124.60)])
    kerb([(-25.9, -124.55), (-10.25, -124.55)], WALK + .004, .12, YELLOW)                               # walk edge, painted yellow
    kerb([(-10.25, -124.55), (-10.25, -126.75)], WALK + .004, .12, YELLOW)
    kerb([(-27.05, -144.0), (-27.05, -124.6)], WALK + .004, .1)

    # planting: NE corner bush, pier islands, lot islands, tree strip, south bed
    bed(-10.08, -8.95, -147.05, -144.20)
    shrub(-9.50, -145.85, .66, 2.0, col=srgb(236, 214, 150)); shrub(-9.55, -144.75, .45, .8)
    bed(-7.08, -5.92, -143.45, -127.20)
    for z in (-141.6, -140.3, -138.9, -137.5, -136.1, -134.7, -133.4):
        shrub(PIER_X, z, .42, RNG.uniform(.6, .9))
    hedge(-6.95, -6.05, -129.9, -127.45, .9)
    bed(-12.80, -8.30, -122.40, -118.20); shrub(-11.3, -120.9, 1.05, 1.35); shrub(-9.7, -119.5, .7, .9); shrub(-9.5, -121.4, .55, .7)
    bed(-12.50, -7.80, -104.60, -102.10); shrub(-11.3, -103.3, .7, .9); shrub(-9.0, -103.3, .7, .8)
    bed(-25.85, -20.30, -104.50, -101.90); shrub(-24.6, -103.2, .75, 1.0); shrub(-22.0, -103.2, .6, .8)
    bed(-27.0, -25.05, -147.10, -144.05, False); kerb([(-27.0, -144.0), (-24.9, -144.0)], KERB)
    shrub(-25.5, -146.5, .5, .6); shrub(-26.5, -144.6, .45, .55)
    bed(7.35, 8.60, -146.9, -112.0, False); kerb([(7.28, -147.0), (7.28, -111.0)])
    for k in range(4):
        shrub(8.0, -145.3 + 8.2 * k, .6, .95)

    # stalls, taken off the aerial photograph
    for z in (-122.7, -120.3, -117.8, -115.1, -112.5, -109.75, -107.05):
        stripe(-25.8, z, -19.9, z)
    hatch(-25.8, -13.0, -124.35, -122.85); hatch(-25.8, -20.0, -120.15, -117.95)
    for z in (-121.5, -116.45):
        drape("Chase_Atlas", -21.95, -20.15, z - .9, z + .9, LOT + .014, 3, WHITE, "ada")
        for s in (-1, 1):
            stripe(-25.8, z + s * 1.06, -22.1, z + s * 1.06, .10, CHASE_BLUE)
    for z in (-118.0, -115.4, -112.65, -109.9, -107.15, -104.8):
        stripe(-13.0, z, -8.1, z)
    for i in range(6):
        stripe(-22.9 + 2.7 * i, -94.4, -22.9 + 2.7 * i, -89.5)
    stripe(-4.0, -146.4, -4.0, -125.0)
    for z in (-144.4, -137.9, -131.2, -125.0):
        stripe(-4.0, z, -1.2, z)
    for x0, z0, x1, z1 in ((-3.9, -123.9, -1.2, -123.9), (-1.2, -123.9, -2.5, -120.9), (-2.5, -120.9, -3.9, -123.9), (-3.3, -122.6, -1.9, -122.6)):
        stripe(x0, z0, x1, z1, .12, YELLOW)
    stripe(-8.8, -147.05, -4.4, -147.05, .22, YELLOW)
    for a in ((-7.95, -145.75, 0), (-4.95, -145.75, 0), (-8.4, -124.2, 0), (-5.1, -124.2, 0), (.8, -145.7, math.pi), (3.4, -145.7, math.pi),
              (-24.6, -99.6, -math.pi / 2), (-24.6, -96.8, math.pi / 2), (3.0, -128.0, math.pi)):
        arrow(*a)
    for z in (-121.5, -116.45, -113.8, -111.1, -108.4):
        wheel_stop(-25.25, z, True)
    for z in (-116.7, -114.0, -111.3, -108.5, -106.0):
        wheel_stop(-8.65, z, True)
    for i in range(5):
        wheel_stop(-21.55 + 2.7 * i, -90.0, False)

    for x, z in ((-9.45, -139.35), (-9.45, -136.95)):
        bollard(x, z)                                                                                   # either side of the drive-up ATM
    bollard(-6.5, -126.7)                                                                               # south nose of the pier island
    for x in (-21.4, -19.4, -17.4):
        bollard(x, -124.95, WALK)
    for z in (-133.2, -131.0):
        bollard(-26.55, z, WALK)
    light_pole(-10.6, -119.0, -math.pi / 2); light_pole(-10.2, -102.8, math.pi); light_pole(8.0, -129.0, -math.pi / 2)
    for x, z in ((-4.6, -128.4), (-3.9, -127.9), (-3.2, -127.5)):
        cone(x, z)
    for z in (-125.9, -125.2):                                                                          # bicycle racks by the lot entrance
        y, M = dem(-11.2, z) + WALK, "Chase_Metal"
        pts = [(-11.5, y, z), (-11.5, y + .62, z), (-11.38, y + .80, z), (-11.02, y + .80, z), (-10.9, y + .62, z), (-10.9, y, z)]
        for a, b in zip(pts, pts[1:]):
            cyl(M, a, b, .025, .025, 5, STEEL, cap=False)
    for z in (-121.5, -116.45):                                                                         # ADA sign posts
        y = dem(-25.7, z) + LOT
        cyl("Chase_Metal", (-25.62, y, z), (-25.62, y + 1.75, z), .025, .025, 5, GALV)
        box("Chase_Atlas", -25.60, -25.585, y + 1.35, y + 1.75, z - .2, z + .2, WHITE, "we", "blue")
        quad("Chase_Atlas", [(-25.584, y + 1.35, z + .2), (-25.584, y + 1.35, z - .2), (-25.584, y + 1.75, z - .2), (-25.584, y + 1.75, z + .2)], WHITE, "ada", (1, 0, 0))

    # monument sign in the bed at the Hawthorne corner
    x0, x1, z = -26.85, -25.15, -145.5
    y = dem(-26, z) + WALK
    box("Chase_Brick", x0 - .05, x1 + .05, y - .2, y + .45, z - .22, z + .22, WHITE, "d")
    box("Chase_Concrete", x0 - .1, x1 + .1, y + .45, y + .52, z - .27, z + .27, srgb(214, 202, 182), "")
    box("Chase_Atlas", x0, x1, y + .52, y + 1.82, z - .14, z + .14, WHITE, "ns", "blue")
    for o in (-1, 1):
        q = z + o * .14
        quad("Chase_Atlas", [(x0 if o > 0 else x1, y + .52, q), (x1 if o > 0 else x0, y + .52, q), (x1 if o > 0 else x0, y + 1.82, q), (x0 if o > 0 else x1, y + 1.82, q)], WHITE, "monument", (0, 0, o))
    solid(x0 - .05, x1 + .05, y - .2, y + 1.82, z - .22, z + .22)


def colliders():
    """Solid volumes for Jolt. The roof slopes are terraced just below the tiles, the canopy lanes stay open."""
    lo = B - 1.0
    solid(XW, XE, lo, EAVE, ZN, ZS)
    steps = 5
    for i in range(steps):
        r = RUN * (i + .5) / steps
        solid(XW + r, XE, EAVE + RUN * PITCH * i / steps, EAVE + r * PITCH, ZN + r, ZS - r)
    solid(PX0, PX1, EAVE + RUN * PITCH * .9, B + HEIGHT, PZ0, PZ1)
    solid(XE, PX1, CAN1, EAVE + RUN * PITCH * .9, PZ0, PZ1)
    solid(PX1, (PX1 + SHED_X) / 2, CAN1, CAN1 + .5, PZ0, PZ1)
    solid(XE, CX1, CAN0, CAN1, CZ0, CZ1)
    for z in PIER_Z:
        solid(PIER_X - .38, PIER_X + .38, lo, CAN0, z - .38, z + .38)
    u0, u1 = WW.L / 6 * 4 + .1, WW.L - .1
    solid(XW - 1.35, XW, B + 2.72, B + 3.38, ZN + u0, ZN + u1)
    solid(XW - .3, XW, FL + .4, FL + 2.06, ZN + WW.L * .75 - .54, ZN + WW.L * .75 + .54)               # walk-up ATM
    solid(XE, XE + .3, B + .5, B + 2.2, -138.64, -137.56)                                              # drive-up ATM


def build_geometry():
    global OBJ
    BUCKETS.clear(); MARK.clear(); RNG.seed(3902)
    for OBJ, parts in (("Chase_Building", (build_walls, build_canopy, build_entry_canopy)), ("Chase_Roof", (build_roof,)), ("Chase_Lobby", (build_lobby,)), ("Chase_Site", (build_site,))):
        for fn in parts:
            fn()
    colliders()


def tri_count(name=None, mat=None):
    return sum(len(f) - 2 for (o, m), b in BUCKETS.items() if name in (None, o) and mat in (None, m) for f in b.f)


def bounds(names=None):
    V = [p for (o, _), b in BUCKETS.items() if names is None or o in names for p in b.v]
    return tuple(min(p[i] for p in V) for i in range(3)), tuple(max(p[i] for p in V) for i in range(3))


def check_geometry():
    """Everything that can be proved without Blender."""
    total = tri_count()
    print("  triangles", {o: tri_count(o) for o in sorted({k[0] for k in BUCKETS})}, "total", total)
    print("  by material", {m: tri_count(None, m) for m in sorted({k[1] for k in BUCKETS})})
    assert MIN_TRIS <= total <= MAX_TRIS, total
    for (o, m), b in BUCKETS.items():
        assert len(b.v) == len(b.uv) == len(b.c) and len(b.f) == len(b.s), (o, m)
        assert all(math.isfinite(c) for p in b.v for c in p) and all(math.isfinite(c) for p in b.uv for c in p), (o, m)
        for f in b.f:
            p = [b.v[i] for i in f]
            assert math.sqrt(dot(newell(p), newell(p))) > 1e-6, f"degenerate face in {o} {m}: {p}"
        if m in ("Chase_Atlas", "Chase_Foliage"):
            assert all(-1e-6 <= c <= 1 + 1e-6 for p in b.uv for c in p), (o, m)
    brick = [p for (o, m), b in BUCKETS.items() if o == "Chase_Building" for p in b.v]
    for x, z in FOOTPRINT:
        d = min(math.hypot(p[0] - x, p[2] - z) for p in brick)
        assert d < .08, f"no geometry on footprint corner {x, z}: {d:.3f} m"
    lo, hi = bounds(("Chase_Building", "Chase_Roof"))
    assert abs(hi[1] - (B + HEIGHT)) < 1e-6, f"roof at {hi[1] - B:.3f} m"
    print(f"  building + roof  x {lo[0]:.2f}..{hi[0]:.2f}  y {lo[1]:.2f}..{hi[1]:.2f} ({hi[1] - B:.2f} m over the datum)  z {lo[2]:.2f}..{hi[2]:.2f}")
    worst = 0.0
    for b in (BUCKETS[("Chase_Site", "Chase_Asphalt")],):
        for p in b.v:
            worst = max(worst, abs(p[1] - dem(p[0], p[2]) - LOT))
    assert worst < 1e-6, worst
    kinds = {}
    for n, p, ax, s in MARK:
        kinds[n.split("_")[0]] = kinds.get(n.split("_")[0], 0) + 1
        assert min(s) > 0 and abs(dot(cross(ax[0], ax[1]), ax[2]) - 1) < 1e-6, n
        if n.startswith("FLOOR"):                     # the slab's corners must match the draped surface
            for i in (-.5, .5):
                for k in (-.5, .5):
                    q = add(p, add(scl(ax[0], s[0] * i), add(scl(ax[1], s[1] / 2), scl(ax[2], s[2] * k))))
                    e = min(abs(q[1] - dem(q[0], q[2]) - h) for h in (LOT, LOT + .01, WALK))
                    assert e < .03, f"{n} is {e:.3f} m off the ground"
    assert len({m[0] for m in MARK}) == len(MARK)
    print("  markers", kinds)
    lo, hi = bounds()
    print(f"  whole model      x {lo[0]:.2f}..{hi[0]:.2f}  y {lo[1]:.2f}..{hi[1]:.2f}  z {lo[2]:.2f}..{hi[2]:.2f}")
    return total


# ------------------------------------------------------------------------------------------------ textures (numpy)
def noise(n, beta, lo, hi, seed):
    """Tileable band-limited 1/f noise, mean 0, standard deviation 1."""
    g = np.random.default_rng(seed)
    f = np.fft.rfft2(g.standard_normal((n, n)).astype(np.float32))
    k = np.hypot(np.fft.fftfreq(n)[:, None] * n, np.fft.rfftfreq(n)[None] * n)
    a = np.fft.irfft2(f * np.where((k >= lo) & (k <= hi), np.maximum(k, 1) ** -beta, 0), s=(n, n))
    return ((a - a.mean()) / a.std()).astype(np.float32)


def sobel_normal(h, k):
    """Tangent-space normals from a height field, green up, rows running down."""
    r = lambda a, y, x: np.roll(a, (y, x), (0, 1))
    row, col = r(h, 1, 0) + 2 * h + r(h, -1, 0), r(h, 0, 1) + 2 * h + r(h, 0, -1)
    dx, dy = (r(row, 0, -1) - r(row, 0, 1)) * k / 4, (r(col, -1, 0) - r(col, 1, 0)) * k / 4
    n = np.dstack([-dx, dy, np.ones_like(h)])
    n = n / np.linalg.norm(n, axis=2, keepdims=True) * .5 + .5
    return np.round(n * 50) / 50                           # coarser steps: far smaller PNGs, no visible change


def pack_orm(ao, rough, metal=0.0):
    one = lambda a: np.broadcast_to(np.asarray(a, np.float32), (N, N))
    return np.round(np.dstack([one(ao), one(rough), one(metal)]).clip(0, 1) * 64) / 64


def lin(c):
    """8-bit sRGB triple -> the 0..1 values stored in an sRGB PNG."""
    return np.array(c, np.float32) / 255.0


def cells(rows, cols, shift, seed):
    """Running bond: pixel distances to the cell edges, and one random number per cell."""
    y, x = np.mgrid[0:N, 0:N]
    rh, cw = N // rows, N // cols
    r = y // rh
    xs = (x + np.asarray(shift)[r % len(shift)] * cw).astype(int) % N
    c = xs // cw
    rnd = np.random.default_rng(seed).random((rows, cols)).astype(np.float32)[r, c]
    return y % rh, rh, xs % cw, cw, rnd


def tex_brick():
    """Painted running bond, 0.10 x 0.40 m units, 3.2 m repeat."""
    y, rh, x, cw, rnd = cells(32, 8, (0, .5), 1)
    wob = noise(N, 1.2, 4, 90, 2) * 1.3
    e = np.minimum(np.minimum(y, rh - 1 - y) + wob, np.minimum(x, cw - 1 - x) + wob)
    brick = np.clip((e - 3) / 7, 0, 1)
    fine, mid, big = noise(N, .6, 60, 700, 3), noise(N, 1.3, 6, 60, 4), noise(N, 1.8, 1, 6, 5)
    k = 1 + .045 * (rnd - .5) + .018 * fine + .020 * mid + .030 * big - .10 * (1 - brick)
    alb = lin((201, 180, 155)) * k[..., None]
    chip = np.clip((mid * .6 + fine * .5 - 2.35) * 2, 0, 1)[..., None]
    alb = alb * (1 - chip) + lin((150, 104, 82)) * chip
    h = brick * 1.0 + fine * .028 + mid * .11 + (rnd - .5) * .16
    return alb, sobel_normal(h, 1.9), pack_orm(.72 + .28 * brick, .80 + .03 * fine)


def tex_siding():
    """Beige lap boards, 115 mm to the weather, 1.84 m repeat."""
    y, rh, x, cw, rnd = cells(16, 1, (0, .37, .71, .18, .55), 6)
    t = y / rh                                              # 0 at the top edge of a board, 1 at its drip edge
    grain = noise(N, .9, 2, 400, 7)
    grain = (np.roll(grain, 1, 1) + grain + np.roll(grain, 2, 1) + np.roll(grain, 3, 1)) / 4
    big = noise(N, 1.8, 1, 8, 8)
    shade = np.clip(1 - y / 9.0, 0, 1)                      # the shadow under the board above
    joint = np.clip(1 - np.minimum(x, cw - 1 - x) / 2.0, 0, 1)
    k = 1 + .05 * (rnd - .5) + .016 * grain + .025 * big - .42 * shade - .25 * joint + .03 * t
    h = t * 1.6 - joint * .8 + grain * .04
    return lin((184, 163, 137)) * k[..., None], sobel_normal(h, 3.0), pack_orm(1 - .45 * shade, .74 + .04 * grain)


def tex_tile():
    """Weathered olive-charcoal clay: 0.30 m barrels, 0.40 m courses, 2.4 m repeat."""
    yy, xx = np.mgrid[0:N, 0:N]
    rh, cw = N / 6, N // 8                                  # six courses do not divide 2048 evenly
    r, c, yf = (yy // rh).astype(int), xx // cw, yy % rh
    rnd, hue = (np.random.default_rng(q).random((6, 8)).astype(np.float32)[r, c] for q in (9, 10))
    fine, mid, big = noise(N, .6, 50, 700, 11), noise(N, 1.3, 5, 50, 12), noise(N, 1.8, 1, 5, 13)
    lip = np.clip(1 - np.abs(rh - yf) / 16.0, 0, 1)         # the butt of each tile and the shadow it throws
    under = np.clip(1 - yf / 34.0, 0, 1)
    k = .90 + .26 * (rnd - .5) + .05 * fine + .07 * mid + .06 * big + .14 * lip - .52 * under
    col = lin((96, 93, 78)) * (1 - hue[..., None]) + lin((106, 97, 84)) * hue[..., None]
    alb = col * k[..., None]
    lichen = np.clip((mid * .8 + fine * .45 - 1.5) * 1.4, 0, 1)[..., None] * .55
    alb = alb * (1 - lichen) + lin((158, 156, 134)) * lichen
    moss = np.clip((big + mid * .5 - 1.9) * 1.5, 0, 1)[..., None] * .5
    alb = alb * (1 - moss) + lin((92, 104, 52)) * moss
    h = yf / rh * 1.3 - under * .6 + fine * .03 + mid * .10
    return alb, sobel_normal(h, 2.4), pack_orm(1 - .5 * under, .86 + .03 * fine)


def tex_asphalt():
    fine, mid, big = noise(N, .25, 120, 1000, 14), noise(N, 1.3, 4, 60, 15), noise(N, 1.9, 1, 6, 16)
    k = 1 + .060 * fine + .035 * mid + .025 * big
    stone = np.random.default_rng(17).random((N, N)).astype(np.float32)
    k = np.where(stone > .9975, k * 1.45, k)
    line = np.abs(noise(N, 1.7, 2, 200, 18))                # cracks follow a level line of the noise
    crack = np.clip(1 - line / .012, 0, 1) * np.clip((noise(N, 1.8, 1, 8, 19) - .5) * 3, 0, 1)
    oil = np.clip((noise(N, 1.5, 4, 24, 20) - 1.9) * 1.2, 0, 1)
    k = k * (1 - .5 * crack) * (1 - .12 * oil)
    return lin((98, 98, 100)) * k[..., None], sobel_normal(fine * .13 + mid * .14 - crack * .7, 1.5), pack_orm(1 - .3 * crack, .92 - .25 * oil)


def tex_concrete():
    """Broom-finished concrete with tooled joints every 1.5 m, 3 m repeat."""
    y, rh, x, cw, rnd = cells(2, 2, (0,), 21)
    fine, mid, big = noise(N, .4, 90, 900, 22), noise(N, 1.3, 5, 70, 23), noise(N, 1.8, 1, 6, 24)
    j = np.clip(1 - np.minimum(np.minimum(y, rh - 1 - y), np.minimum(x, cw - 1 - x)) / 5.0, 0, 1)
    k = 1 + .025 * fine + .030 * mid + .035 * big + .04 * (rnd - .5) - .33 * j
    return lin((196, 192, 183)) * k[..., None], sobel_normal(fine * .07 + mid * .09 - j * 1.2, 1.5), pack_orm(1 - .4 * j, .86 + .03 * fine)


class Font:
    """Just enough TrueType to draw a line of text: cmap 4, hmtx, glyf with composites."""
    def __init__(s, path):
        s.d = d = path.read_bytes()
        s.t = {d[12 + 16 * i:16 + 16 * i].decode(): struct.unpack_from(">I", d, 20 + 16 * i)[0] for i in range(struct.unpack_from(">H", d, 4)[0])}
        s.em = struct.unpack_from(">H", d, s.t["head"] + 18)[0]
        s.long = struct.unpack_from(">h", d, s.t["head"] + 50)[0]
        s.nh = struct.unpack_from(">H", d, s.t["hhea"] + 34)[0]
        c = s.t["cmap"]
        for i in range(struct.unpack_from(">H", d, c + 2)[0]):
            pid, eid, off = struct.unpack_from(">HHI", d, c + 4 + 8 * i)
            if (pid, eid) == (3, 1):
                s.cm = c + off
        s.seg = struct.unpack_from(">H", d, s.cm + 6)[0] // 2

    def gid(s, ch):
        c, n, o = ord(ch), s.seg, s.cm + 14
        for i in range(n):
            if struct.unpack_from(">H", s.d, o + 2 * i)[0] >= c:
                a, dl, ro = (struct.unpack_from(">H", s.d, o + 2 + 2 * n * k + 2 * i)[0] for k in (1, 2, 3))
                if a > c: return 0
                if not ro: return (c + dl) & 0xFFFF
                g = struct.unpack_from(">H", s.d, o + 2 + 6 * n + 2 * i + ro + 2 * (c - a))[0]
                return (g + dl) & 0xFFFF if g else 0
        return 0

    def adv(s, g):
        return struct.unpack_from(">H", s.d, s.t["hmtx"] + 4 * min(g, s.nh - 1))[0]

    def outline(s, g):
        d, f = s.d, (">II", 4) if s.long else (">HH", 2)
        a, b = struct.unpack_from(f[0], d, s.t["loca"] + f[1] * g)
        if not s.long: a, b = a * 2, b * 2
        if a == b: return []
        p = s.t["glyf"] + a
        nc = struct.unpack_from(">h", d, p)[0]
        p += 10
        if nc < 0:
            out = []
            while True:
                fl, gi = struct.unpack_from(">HH", d, p); p += 4
                dx, dy = struct.unpack_from(">hh" if fl & 1 else ">bb", d, p); p += 4 if fl & 1 else 2
                p += 2 if fl & 8 else (4 if fl & 64 else (8 if fl & 128 else 0))
                out += [[(x + dx, y + dy) for x, y in c] for c in s.outline(gi)]
                if not fl & 32: return out
        ends = struct.unpack_from(f">{nc}H", d, p); p += 2 * nc
        p += 2 + struct.unpack_from(">H", d, p)[0]
        n, flags = ends[-1] + 1, []
        while len(flags) < n:
            fl = d[p]; p += 1
            flags.append(fl)
            if fl & 8:
                flags += [fl] * d[p]; p += 1
        xy = []
        for short, same in ((2, 16), (4, 32)):
            v, col = 0, []
            for fl in flags:
                if fl & short:
                    v += d[p] if fl & same else -d[p]; p += 1
                elif not fl & same:
                    v += struct.unpack_from(">h", d, p)[0]; p += 2
                col.append(v)
            xy.append(col)
        out, a = [], 0
        for e in ends:
            P = [(xy[0][i], xy[1][i], flags[i] & 1) for i in range(a, e + 1)]
            a = e + 1
            Q = []                                          # insert the implied on-curve points
            for i, q in enumerate(P):
                r = P[i - 1]
                if not q[2] and not r[2]: Q.append(((q[0] + r[0]) / 2, (q[1] + r[1]) / 2, 1))
                Q.append(q)
            k = next(i for i, q in enumerate(Q) if q[2])
            Q = Q[k:] + Q[:k] + [Q[k]]
            c, i = [], 0
            while i < len(Q) - 1:
                if Q[i + 1][2]:
                    c.append(Q[i][:2]); i += 1
                else:
                    A, M, Z = Q[i], Q[i + 1], Q[i + 2]
                    c += [tuple((1 - t) ** 2 * A[j] + 2 * t * (1 - t) * M[j] + t * t * Z[j] for j in (0, 1)) for t in (0, .2, .4, .6, .8)]
                    i += 2
            out.append(c)
        return out


_FONT = []


def fill(shape, contours, ss=4):
    """Anti-aliased non-zero fill of contours given in pixels, x right, y down."""
    H, W = shape
    out = np.zeros(shape, np.float32)
    P = [np.array(c, float) for c in contours if len(c) > 2]
    if not P: return out
    al = np.vstack(P)
    x0, x1, y0, y1 = max(0, int(al[:, 0].min())), min(W, int(al[:, 0].max()) + 2), max(0, int(al[:, 1].min())), min(H, int(al[:, 1].max()) + 2)
    if x1 <= x0 or y1 <= y0: return out
    X, Y = x0 + (np.arange((x1 - x0) * ss) + .5) / ss, y0 + (np.arange((y1 - y0) * ss) + .5) / ss
    wind = np.zeros((len(Y), len(X)), np.int16)
    for c in P:
        for (ax, ay), (bx, by) in zip(c, np.roll(c, -1, 0)):
            if ay == by: continue
            rows = np.nonzero((Y >= min(ay, by)) & (Y < max(ay, by)))[0]
            cut = np.searchsorted(X, ax + (Y[rows] - ay) / (by - ay) * (bx - ax))
            s = 1 if by > ay else -1
            for r, k in zip(rows, cut):
                wind[r, k:] += s
    out[y0:y1, x0:x1] = (wind != 0).reshape(y1 - y0, ss, x1 - x0, ss).mean((1, 3))
    return out


def text(shape, body, cx, cy, width, height):
    """Mask of a line of text centred on cx, cy and fitted into width x height (cap height) pixels."""
    if not _FONT: _FONT.append(Font(FONT))
    f, x, C = _FONT[0], 0, []
    for ch in body:
        g = f.gid(ch)
        C += [[(px + x, py) for px, py in c] for c in f.outline(g)]
        x += f.adv(g)
    xs = [p[0] for c in C for p in c]
    k = min(width / (max(xs) - min(xs)), height / (.716 * f.em))
    mx = (max(xs) + min(xs)) / 2
    return fill(shape, [[(cx + (px - mx) * k, cy - (py - .358 * f.em) * k) for px, py in c] for c in C])


def logo_mask(shape, cx, cy, r):
    return sum(fill(shape, [[(cx + x * r, cy - y * r) for x, y in p]]) for p in octagon()).clip(0, 1)


def chase_mask(shape, cx, cy, h):
    parts, W = wordmark()
    m = np.zeros(shape, np.float32)
    for p in parts:
        m = np.maximum(m, fill(shape, [[(cx + (x - W / 2) * h, cy + (.5 - y) * h) for x, y in p]]))
    return m


def tex_atlas():
    """Signs, ATM, lobby, planting and small materials. Returns RGBA albedo, normal, ORM, emission."""
    alb, em = np.ones((N, N, 4), np.float32), np.zeros((N, N, 3), np.float32)
    alb[..., :3] = .6
    hgt, rough, metal, ao = np.zeros((N, N), np.float32), np.full((N, N), .55, np.float32), np.zeros((N, N), np.float32), np.ones((N, N), np.float32)
    fine, mid, rng = noise(N, .5, 60, 800, 31), noise(N, 1.3, 6, 90, 32), np.random.default_rng(33)
    white, blue = lin((250, 251, 252)), lin((17, 122, 202))

    def view(name):
        x, y, w, h = REG[name]
        s = (slice(y, y + h), slice(x, x + w))
        return alb[s][..., :3], em[s], hgt[s], rough[s], metal[s], (h, w), s

    def over(img, m, c):
        img[:] = img * (1 - m[..., None]) + np.asarray(c, np.float32) * m[..., None]

    def rect(shape, x0, y0, x1, y1):
        m = np.zeros(shape, np.float32)
        m[int(y0):int(y1), int(x0):int(x1)] = 1
        return m

    for name, c, e, r in (("plain", (250, 250, 250), 0, .6), ("litwhite", (250, 251, 252), .62, .35), ("litblue", (17, 110, 214), .80, .30), ("led", (255, 244, 222), 1, .4),
                          ("blue", (12, 78, 148), 0, .4), ("dark", (34, 37, 42), 0, .35), ("wood", (142, 104, 70), .05, .5), ("ceiling", (240, 236, 226), .40, .9), ("screen", (40, 128, 220), .9, .2)):
        a, e_, _, ro, _, _, _ = view(name)
        a[:], e_[:], ro[:] = lin(c), lin(c) * e, r
    view("plain")[0][:] *= (1 + .025 * mid[:64, :64] + .02 * fine[:64, :64])[..., None]

    # clearance bar
    a, e, _, ro, _, S, _ = view("clearance")
    a[:] = blue
    over(a, logo_mask(S, 70, 64, 44), white)
    over(a, text(S, "DRIVE-THRU BANKING", 340, 64, 430, 46), white)
    over(a, rect(S, 590, 14, 1010, 114), white)
    over(a, text(S, "CLEARANCE  9'-0\"", 800, 64, 390, 48), lin((20, 30, 44)))
    e[:] = a * .35
    # monument sign
    a, e, _, _, _, S, _ = view("monument")
    a[:] = blue
    over(a, chase_mask(S, 262, 150, 78), white); over(a, logo_mask(S, 560, 150, 58), white)
    over(a, rect(S, 50, 250, 590, 256), white)
    over(a, text(S, "3902", 320, 318, 300, 62), white); over(a, text(S, "SE HAWTHORNE", 320, 400, 500, 44), white)
    over(a, text(S, "24-HOUR ATM  |  DRIVE-THRU", 320, 468, 500, 26), white)
    e[:] = a * .45
    # ATM header, screen, keypad, slots
    a, e, _, _, _, S, _ = view("atmhead")
    a[:] = blue
    over(a, chase_mask(S, 170, 64, 46), white); over(a, logo_mask(S, 345, 64, 34), white); over(a, text(S, "ATM", 442, 64, 100, 42), white)
    e[:] = a * .9
    a, e, _, ro, _, S, _ = view("atmscreen")
    a[:] = lin((14, 62, 128)); ro[:] = .15
    a *= (1.25 - .5 * np.linspace(0, 1, S[0]))[:, None, None]
    over(a, rect(S, 0, 0, S[1], 54), white); over(a, chase_mask(S, 120, 27, 22), blue); over(a, logo_mask(S, 212, 27, 16), blue)
    over(a, text(S, "Welcome", 192, 88, 220, 28), white); over(a, text(S, "Please insert or tap your card", 192, 122, 330, 15), lin((190, 220, 250)))
    for i, t in enumerate(("Withdraw cash", "Deposit", "Balances", "More options")):
        x, y = 20 + 178 * (i % 2), 150 + 64 * (i // 2)
        over(a, rect(S, x, y, x + 166, y + 52), lin((40, 138, 226))); over(a, text(S, t, x + 83, y + 26, 145, 17), white)
    e[:] = a * .95
    for m in (rect(S, 0, 0, S[1], 6), rect(S, 0, S[0] - 6, S[1], S[0]), rect(S, 0, 0, 6, S[0]), rect(S, S[1] - 6, 0, S[1], S[0])):
        over(a, m, lin((20, 22, 26))); e *= (1 - m)[..., None]
    a, e, h, ro, me, S, _ = view("keypad")
    a[:] = lin((92, 96, 102)); ro[:], me[:] = .35, .6
    for i, t in enumerate("123456789*0#"):
        x, y = 10 + 29 * (i % 3), 8 + 29 * (i // 3)
        m = rect(S, x, y, x + 24, y + 24)
        over(a, m, lin((204, 207, 210))); h += m * 1.5
        over(a, text(S, t, x + 12, y + 12, 14, 13), lin((24, 26, 30)))
    for i, c in enumerate(((200, 40, 40), (232, 190, 40), (40, 150, 70))):
        m = rect(S, 98, 8 + 29 * i, 122, 32 + 29 * i)
        over(a, m, lin(c)); h += m * 1.5; e += m[..., None] * lin(c) * .35
    a, e, h, _, _, S, _ = view("slot")
    a[:] = lin((48, 52, 58))
    for y, t in ((14, "CARD"), (66, "CASH"), (116, "RECEIPT")):
        m = rect(S, 14, y + 16, 114, y + 30)
        over(a, rect(S, 8, y + 10, 120, y + 36), lin((150, 154, 160))); over(a, m, lin((10, 11, 13))); h -= m * 2
        over(a, text(S, t, 64, y + 3, 80, 9), white); e += rect(S, 8, y + 33, 120, y + 36)[..., None] * lin((60, 220, 120)) * .9
    # do-not-enter panel with the notice under it, as on the pier in the photo
    a, _, _, _, _, S, _ = view("dne")
    a[:] = lin((244, 244, 242))
    over(a, rect(S, 6, 6, 250, 134), lin((186, 28, 40))); over(a, text(S, "DO NOT", 128, 46, 190, 38), white); over(a, text(S, "ENTER", 128, 98, 190, 38), white)
    for i, t in enumerate(("CHASE CUSTOMERS", "ONLY", "EXIT TO", "HAWTHORNE")):
        over(a, text(S, t, 128, 156 + 26 * i, 200, 15), lin((40, 42, 50)))
    # access symbol
    a, _, _, _, _, S, _ = view("ada")
    a[:] = lin((18, 84, 190))
    over(a, rect(S, 8, 8, 248, 248) - rect(S, 14, 14, 242, 242), white)
    yy, xx = np.mgrid[0:256, 0:256]
    wheel = np.hypot(xx - 116, yy - 160)
    sym = ((wheel < 58) & (wheel > 43) & ~((xx > 128) & (yy < 150))).astype(np.float32) + (np.hypot(xx - 112, yy - 50) < 18)
    for (x0, y0), (x1, y1), w in (((112, 76), (116, 138), 10), ((116, 138), (162, 138), 9), ((162, 138), (184, 200), 9), ((184, 200), (206, 192), 7), ((114, 102), (156, 102), 7)):
        t = np.clip(((xx - x0) * (x1 - x0) + (yy - y0) * (y1 - y0)) / ((x1 - x0) ** 2 + (y1 - y0) ** 2), 0, 1)
        sym += np.hypot(xx - x0 - t * (x1 - x0), yy - y0 - t * (y1 - y0)) < w
    over(a, np.clip(sym, 0, 1).astype(np.float32), white)
    a, e, _, _, _, S, _ = view("hours")
    a[:] = lin((246, 247, 248))
    over(a, logo_mask(S, 46, 48, 30), blue); over(a, text(S, "Lobby Entrance", 300, 32, 390, 24), lin((30, 34, 42))); over(a, text(S, "3902 SE Hawthorne Blvd", 300, 68, 390, 20), lin((30, 34, 42)))
    e[:] = a * .15
    # blue accent wall: boards, a large tone-on-tone octagon, the wordmark
    a, e, h, _, _, S, _ = view("accent")
    a[:] = blue * .72
    a *= (1 + .10 * (rng.random(16)[np.arange(S[1]) // 64] - .5))[None, :, None]
    a[:, np.arange(S[1]) % 64 < 3] *= .55
    over(a, logo_mask(S, 790, 210, 170) * .55, lin((60, 160, 232)))
    lit = chase_mask(S, 350, 170, 84)
    over(a, lit, white)
    wash = np.exp(-np.linspace(0, 1, S[0]) * 1.6)[:, None, None]
    e[:] = a * (.30 + .55 * wash) + lit[..., None] * .35
    # lit office behind the tinted windows: blinds, desk, monitors
    a, e, _, _, _, S, _ = view("office")
    a[:] = lin((196, 178, 148))
    a *= (1.1 - .45 * np.linspace(0, 1, S[0]))[:, None, None]
    for x in range(60, 1024, 240):
        over(a, rect(S, x, 20, x + 110, 34), lin((255, 246, 226)))
        over(a, rect(S, x + 40, 150, x + 150, 226), lin((28, 32, 38))); over(a, rect(S, x + 46, 156, x + 144, 220), lin((70, 146, 214)))
        over(a, rect(S, x - 30, 250, x + 190, 330), lin((110, 80, 56))); over(a, rect(S, x + 160, 120, x + 196, 250), lin((62, 88, 54)))
    over(a, rect(S, 0, 330, 1024, 448), lin((70, 74, 84)))
    over(a, (np.arange(S[0]) % 16 < 3)[:, None] * rect(S, 0, 40, 1024, 130) * .5, lin((224, 216, 200)))
    e[:] = a * .55
    a, e, _, ro, _, S, _ = view("intwall")
    a[:] = lin((232, 222, 204)); ro[:] = .9
    over(a, rect(S, 0, S[0] - 34, S[1], S[0]), lin((120, 92, 66)))
    e[:] = a * lin((255, 236, 204)) * .38
    a, e, h, ro, _, S, _ = view("intfloor")
    y, x = np.mgrid[0:512, 0:512]
    t = rng.random((4, 4))[y // 128, x // 128]
    a[:] = lin((150, 146, 140)) * (1 + .10 * (t - .5) + .03 * mid[:512, :512])[..., None]
    gr = ((x % 128 < 2) | (y % 128 < 2)).astype(np.float32)
    over(a, gr, lin((104, 100, 96))); ro[:] = .35 + .3 * gr
    e[:] = a * lin((255, 236, 204)) * .22
    # wood-plank soffit
    a, _, h, ro, _, S, sl = view("soffit")
    g = noise(512, 1.0, 1, 200, 34); g = (g + np.roll(g, 3, 0) + np.roll(g, 7, 0) + np.roll(g, 12, 0)) / 4
    a[:] = lin((178, 142, 102)) * (1 + .16 * (rng.random(8)[x // 64] - .5) + .05 * g)[..., None]
    gr = np.clip(1 - np.minimum(x % 64, 63 - x % 64) / 2.5, 0, 1)
    over(a, gr * .75, lin((70, 50, 34))); h[:] = -gr * 2; ro[:] = .6; ao[sl] = 1 - .5 * gr
    # pea gravel, bark, clipped hedge
    for name, base, n, size, sq in (("gravel", ((150, 146, 138), (196, 190, 178)), 9000, (3, 7), .8), ("bark", ((70, 46, 32), (126, 84, 56)), 7000, (5, 15), .32), ("hedge", ((38, 62, 26), (112, 138, 62)), 9000, (6, 14), .5)):
        a, _, h, ro, _, S, sl = view(name)
        a[:] = lin(base[0]) * .5
        for i in range(n):
            L, t, c = rng.uniform(*size), rng.uniform(0, math.pi), rng.random()
            cx, cy, q = *rng.integers(512, size=2), int(L) + 1
            yy, xx = np.mgrid[-q:q + 1, -q:q + 1]
            m = ((xx * math.cos(t) + yy * math.sin(t)) / L) ** 2 + ((-xx * math.sin(t) + yy * math.cos(t)) / (L * sq)) ** 2 < 1
            iy, ix = (yy[m] + cy) % 512, (xx[m] + cx) % 512
            a[iy, ix] = (lin(base[0]) * (1 - c) + lin(base[1]) * c) * (.55 + .45 * i / n)
            h[iy, ix] = (i / n + .5 * c) * 1.5
        ro[:] = .92
    # loose leaves on a transparent ground
    a, _, _, ro, _, S, sl = view("leaf")
    a[:] = lin((70, 96, 44))
    al = alb[sl][..., 3]
    al[:] = 0
    for i in range(1500):
        rr, t = math.sqrt(rng.random()), rng.uniform(0, 2 * math.pi)
        cx, cy = 384 + rr * math.cos(t) * 340, 250 + rr * math.sin(t) * 215
        L, t, c = rng.uniform(11, 21), rng.uniform(0, math.pi), rng.random()
        q = int(L) + 1
        x0, y0 = int(cx), int(cy)
        if not (q < x0 < S[1] - q - 1 and q < y0 < S[0] - q - 1): continue
        yy, xx = np.mgrid[-q:q + 1, -q:q + 1]
        u, v = (xx * math.cos(t) + yy * math.sin(t)) / L, (-xx * math.sin(t) + yy * math.cos(t)) / (L * .42)
        m = np.abs(v) < np.clip(1 - u * u, 0, 1)
        w = (slice(y0 - q, y0 + q + 1), slice(x0 - q, x0 + q + 1))
        a[w][m] = (lin((54, 84, 32)) * (1 - c) + lin((136, 160, 70)) * c) * (.6 + .4 * i / 1500)
        a[w][m & (np.abs(v) < .08)] *= 1.15
        al[w][m] = 1
    for dx in range(-3, 4):                                 # stems hold the lower leaves together
        al[250:508, 384 + dx] = 1; a[250:508, 384 + dx] = lin((92, 68, 46))
    ro[:] = .75
    # single-ply membrane, louvres
    a, _, h, ro, _, S, _ = view("membrane")
    a[:] = lin((206, 203, 194)) * (1 + .03 * mid[:S[0], :S[1]] + .01 * fine[:S[0], :S[1]])[..., None]
    a[:, np.arange(S[1]) % 128 < 3] *= .84; ro[:] = .8
    a, _, h, ro, me, S, _ = view("louver")
    t = (np.arange(S[0]) % 32) / 32
    a[:] = (lin((176, 176, 170)) * (.45 + .6 * t)[:, None])[:, None]; h[:] = (t * 2)[:, None]; ro[:], me[:] = .45, .5
    for m in (rect(S, 0, 0, S[1], 12), rect(S, 0, S[0] - 12, S[1], S[0]), rect(S, 0, 0, 12, S[0]), rect(S, S[1] - 12, 0, S[1], S[0])):
        over(a, m, lin((196, 196, 190)))
    return alb.clip(0, 1), sobel_normal(hgt, 1.4), pack_orm(ao, rough, metal), em.clip(0, 1)


TEXTURES = {"Chase_Brick": tex_brick, "Chase_Siding": tex_siding, "Chase_BarrelTile": tex_tile, "Chase_Asphalt": tex_asphalt, "Chase_Concrete": tex_concrete, "Chase_Atlas": tex_atlas}
MAPS = ("albedo", "normal", "orm", "emission")
GLASS = (.10, .125, .135, .38)


def write_png(path, a):
    a = (np.clip(a, 0, 1) * 255 + .5).astype(np.uint8)
    h, w, c = a.shape
    raw = np.zeros((h, w * c + 1), np.uint8)
    raw[:, 1:] = a.reshape(h, -1)
    raw[1:, 1:] -= a[:-1].reshape(h - 1, -1)
    raw[1:, 0] = 2
    ch = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + ch(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, {3: 2, 4: 6}[c], 0, 0, 0)) + ch(b"IDAT", zlib.compress(raw.tobytes(), 7)) + ch(b"IEND", b""))


# ------------------------------------------------------------------------------------------------ Blender
def make_materials():
    import bpy
    TMP.mkdir(parents=True, exist_ok=True)
    img = {}
    for name, fn in TEXTURES.items():
        for kind, a in zip(MAPS, fn()):
            if kind == "albedo" and name != "Chase_Atlas":
                a = np.round(a * 85) / 85                   # three levels apart, lost in the grain
            p = TMP / f"{name}_{kind}.png"
            write_png(p, a)                                 # save -> reload -> pack: Blender 5.3 exports unsaved pixels as black
            im = bpy.data.images.load(str(p))
            im.name = f"{name}_{kind}"
            if kind in ("normal", "orm"):
                im.colorspace_settings.name = "Non-Color"
            im.pack()
            img[name, kind] = im
        print("  textures", name, flush=True)
    mats = {}
    for name in sorted({k[1] for k in BUCKETS}):
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        nt, L = m.node_tree, m.node_tree.links.new
        bs = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
        mats[name] = m
        if name == "Chase_Glass":
            bs.inputs["Base Color"].default_value = (*GLASS[:3], 1)
            bs.inputs["Alpha"].default_value, bs.inputs["Roughness"].default_value = GLASS[3], .05
            continue
        vc = nt.nodes.new("ShaderNodeVertexColor")
        vc.layer_name = "Color"
        if name == "Chase_Metal":
            L(vc.outputs["Color"], bs.inputs["Base Color"])
            bs.inputs["Metallic"].default_value, bs.inputs["Roughness"].default_value = .55, .42
            continue
        src = "Chase_Atlas" if name == "Chase_Foliage" else name

        def tex(kind):
            t = nt.nodes.new("ShaderNodeTexImage")
            t.image = img[src, kind]
            return t
        t, mx = tex("albedo"), nt.nodes.new("ShaderNodeMix")
        mx.data_type, mx.blend_type = "RGBA", "MULTIPLY"
        mx.inputs[0].default_value = 1.0
        L(t.outputs["Color"], mx.inputs[6]); L(vc.outputs["Color"], mx.inputs[7]); L(mx.outputs[2], bs.inputs["Base Color"])
        if name == "Chase_Foliage":
            L(t.outputs["Alpha"], bs.inputs["Alpha"])
        nm, sep = nt.nodes.new("ShaderNodeNormalMap"), nt.nodes.new("ShaderNodeSeparateColor")
        L(tex("normal").outputs["Color"], nm.inputs["Color"]); L(nm.outputs["Normal"], bs.inputs["Normal"])
        L(tex("orm").outputs["Color"], sep.inputs[0]); L(sep.outputs[1], bs.inputs["Roughness"]); L(sep.outputs[2], bs.inputs["Metallic"])
        if name == "Chase_Atlas":
            L(tex("emission").outputs["Color"], bs.inputs["Emission Color"])
            bs.inputs["Emission Strength"].default_value = 1.0
    return mats


def to_objects(mats):
    import bpy
    from mathutils import Matrix, Vector
    sc = bpy.context.scene.collection
    for name in sorted({k[0] for k in BUCKETS}):
        keys = [k for k in BUCKETS if k[0] == name]
        v, f, uv, c, s, mi = [], [], [], [], [], []
        for i, k in enumerate(keys):
            b, o = BUCKETS[k], len(v)
            v += b.v; uv += b.uv; c += b.c; s += b.s
            f += [tuple(q + o for q in p) for p in b.f]
            mi += [i] * len(b.f)
        me = bpy.data.meshes.new(name)
        me.from_pydata([(p[0], -p[2], p[1]) for p in v], [], f)
        for k in keys:
            me.materials.append(mats[k[1]])
        me.polygons.foreach_set("material_index", mi)
        me.polygons.foreach_set("use_smooth", s)
        li = np.empty(len(me.loops), np.int32)
        me.loops.foreach_get("vertex_index", li)
        me.uv_layers.new(name="UVMap").data.foreach_set("uv", np.array(uv, np.float32)[li].ravel())
        ca = me.color_attributes.new("Color", "FLOAT_COLOR", "POINT")
        ca.data.foreach_set("color", np.array(c, np.float32).ravel())
        me.color_attributes.active_color = ca
        me.update()
        assert len(me.polygons) == len(f), name
        sc.objects.link(bpy.data.objects.new(name, me))
    TO_B = Matrix(((1, 0, 0), (0, 0, -1), (0, 1, 0)))
    root = bpy.data.objects.new("Chase_Markers", None)
    sc.objects.link(root)
    for n, p, ax, size in MARK:
        e = bpy.data.objects.new(n, None)
        sc.objects.link(e)
        e.parent = root
        r = TO_B @ Matrix([[ax[c][r] for c in range(3)] for r in range(3)]) @ TO_B.transposed()
        e.matrix_world = Matrix.Translation(TO_B @ Vector(p)) @ r.to_4x4() @ Matrix.Diagonal((size[0], size[2], size[1], 1))


def read_glb(path):
    b = path.read_bytes()
    n = struct.unpack_from("<I", b, 12)[0]
    return json.loads(b[20:20 + n]), b[20 + n:]


def patch_glb(path):
    """Settings the exporter has to guess at are written outright."""
    j, rest = read_glb(path)
    for m in j["materials"]:
        k, pbr = m["name"], m.setdefault("pbrMetallicRoughness", {})
        m.pop("alphaCutoff", None)
        m["alphaMode"] = {"Chase_Foliage": "MASK", "Chase_Glass": "BLEND"}.get(k, "OPAQUE")
        if k == "Chase_Foliage": m["alphaCutoff"] = .45
        m["doubleSided"] = k in ("Chase_Foliage", "Chase_Glass")
        if k == "Chase_Glass":
            pbr.update(baseColorFactor=list(GLASS), metallicFactor=0.0, roughnessFactor=.05)
        elif k == "Chase_Metal":
            pbr.pop("baseColorFactor", None); pbr.update(metallicFactor=.55, roughnessFactor=.42)
        else:
            pbr.pop("baseColorFactor", None)
            m["occlusionTexture"] = {"index": pbr["metallicRoughnessTexture"]["index"]}
        if k == "Chase_Atlas": m["emissiveFactor"] = [1, 1, 1]
    s = json.dumps(j, separators=(",", ":")).encode()
    s += b" " * (-len(s) % 4)
    path.write_bytes(struct.pack("<4sII", b"glTF", 2, 20 + len(s) + len(rest)) + struct.pack("<I4s", len(s), b"JSON") + s + rest)


def verify_glb(path):
    """Everything here is measured on the exported file."""
    import bpy
    j, rest = read_glb(path)
    blob = rest[8:]
    tris, lo, hi = 0, [1e9] * 3, [-1e9] * 3
    for n in j["nodes"]:
        if "mesh" not in n:
            continue
        assert not any(k in n for k in ("matrix", "translation", "rotation", "scale")), n["name"]
        for p in j["meshes"][n["mesh"]]["primitives"]:
            tris += j["accessors"][p["indices"]]["count"] // 3
            assert "COLOR_0" in p["attributes"] and "TEXCOORD_0" in p["attributes"], n["name"]
            a = j["accessors"][p["attributes"]["POSITION"]]
            lo, hi = [min(x, y) for x, y in zip(lo, a["min"])], [max(x, y) for x, y in zip(hi, a["max"])]
    want = bounds()
    assert all(abs(a - b) < .002 for a, b in zip(lo + hi, want[0] + want[1])), (lo, hi, want)
    assert MIN_TRIS <= tris <= MAX_TRIS and tris == tri_count(), (tris, tri_count())
    names = {n["name"] for n in j["nodes"]}
    assert "Chase_Markers" in names and all(m[0] in names for m in MARK), "markers missing"
    mats = {m["name"]: m for m in j["materials"]}
    assert mats["Chase_Glass"]["alphaMode"] == "BLEND" and "emissiveTexture" in mats["Chase_Atlas"]
    for k, m in mats.items():
        assert k in ("Chase_Glass", "Chase_Metal") or ("baseColorTexture" in m["pbrMetallicRoughness"] and "normalTexture" in m), k
    assert len(j["images"]) >= len(TEXTURES) * 3 + 1, len(j["images"])
    for i, im in enumerate(j["images"]):
        bv = j["bufferViews"][im["bufferView"]]
        png = blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]
        assert png[:4] == b"\x89PNG", im["name"]
        p = TMP / f"check_{i}.png"
        p.write_bytes(png)
        q = bpy.data.images.load(str(p))
        q.colorspace_settings.name = "Non-Color"
        px = np.empty(len(q.pixels), np.float32)
        q.pixels.foreach_get(px)
        rgb = px.reshape(-1, q.channels)[:, :3] * 255
        print(f"    PNG {im.get('name', i)!s:28} {q.size[0]}x{q.size[1]}  max {rgb.max():5.1f}  mean {rgb.mean():5.1f}  {len(png) / 1e6:5.2f} MB")
        assert tuple(q.size) == (N, N) and rgb.max() > 120 and rgb.mean() > 2, im.get("name")
        bpy.data.images.remove(q)
    print(f"  {path.name}: {path.stat().st_size / 1e6:.1f} MB, {tris} triangles, {len(mats)} materials, {len(MARK)} markers")
    print(f"    x {lo[0]:.2f}..{hi[0]:.2f}   y {lo[1]:.2f}..{hi[1]:.2f}   z {lo[2]:.2f}..{hi[2]:.2f}")


def build():
    import bpy
    assert np is not None, "numpy is required for the textures"
    bpy.ops.wm.read_factory_settings(use_empty=True)
    shutil.rmtree(TMP, ignore_errors=True)
    build_geometry()
    check_geometry()
    to_objects(make_materials())
    OUT.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", export_yup=True, export_apply=False, export_image_format="AUTO", export_vertex_color="ACTIVE",
                              export_all_vertex_colors=False, export_animations=False, export_cameras=False, export_lights=False)
    patch_glb(OUT)
    verify_glb(OUT)
    shutil.rmtree(TMP, ignore_errors=True)


# name, camera, target, horizontal field of view in degrees; heights over the datum. The second stands where the street photo was taken.
VIEWS = (("nw_corner_street", (-35.5, 2.7, -158.0), (-18.0, 3.0, -138.5), 62), ("north_hawthorne", (-6.2, 2.3, -152.6), (-10.6, 3.15, -142.3), 84),
         ("se_rear_drivethru", (5.5, 5.2, -114.0), (-12.5, 2.3, -133.5), 60), ("closeup_entrance_atm", (-31.2, 1.9, -126.6), (-24.9, 1.85, -131.0), 62))


def render(folder):
    """Re-import the exported GLB and render four Cycles views and a 2 x 2 contact sheet."""
    import bpy
    from mathutils import Vector
    folder.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(OUT))
    g2b = lambda p: Vector((p[0], -p[2], p[1]))
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.samples, sc.cycles.use_denoising, sc.cycles.transparent_max_bounces = 64, True, 24
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 1024, 768, 100
    sc.render.image_settings.file_format = "PNG"
    sc.view_settings.view_transform = "Standard"

    attr = next(a.name for o in bpy.data.objects if o.type == "MESH" for a in o.data.color_attributes)
    for m in bpy.data.materials:
        nt = m.node_tree
        bs = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None) if nt else None
        if bs is None or m.name.startswith("Chase_Glass") or any(n.type == "VERTEX_COLOR" for n in nt.nodes):
            continue
        vc, mx, base = nt.nodes.new("ShaderNodeVertexColor"), nt.nodes.new("ShaderNodeMix"), bs.inputs["Base Color"]      # glTF multiplies by COLOR_0
        vc.layer_name, mx.data_type, mx.blend_type = attr, "RGBA", "MULTIPLY"
        mx.inputs[0].default_value = 1.0
        if base.links:
            nt.links.new(base.links[0].from_socket, mx.inputs[6])
        else:
            mx.inputs[6].default_value = (1, 1, 1, 1)
        nt.links.new(vc.outputs["Color"], mx.inputs[7]); nt.links.new(mx.outputs[2], base)

    w = bpy.data.worlds.new("day")
    sc.world, w.use_nodes = w, True
    nt = w.node_tree
    bg = next(n for n in nt.nodes if n.type == "BACKGROUND")
    tc, sep, rp = nt.nodes.new("ShaderNodeTexCoord"), nt.nodes.new("ShaderNodeSeparateXYZ"), nt.nodes.new("ShaderNodeValToRGB")
    rp.color_ramp.elements[0].color, rp.color_ramp.elements[1].color = (.62, .76, .92, 1), (.10, .27, .66, 1)
    rp.color_ramp.elements[1].position = .65
    nt.links.new(tc.outputs["Generated"], sep.inputs[0]); nt.links.new(sep.outputs["Z"], rp.inputs[0]); nt.links.new(rp.outputs[0], bg.inputs[0])
    bg.inputs[1].default_value = .85
    li = bpy.data.lights.new("sun", "SUN")
    li.energy, li.angle, li.color = 3.4, .009, (1, .95, .87)
    sun = bpy.data.objects.new("sun", li)
    sun.rotation_euler = g2b((.50, -.66, -.44)).to_track_quat("-Z", "Y").to_euler()     # from the west-south-west
    sc.collection.objects.link(sun)

    step, v, f, idx = 3.0, [], [], []                       # the ground under the model follows the DEM: streets, verge, kerb line
    X, Z = [-90 + step * i for i in range(61)], [-215 + step * i for i in range(61)]
    for i in range(60):
        for k in range(60):
            o, cx, cz = len(v), X[i] + step / 2, Z[k] + step / 2
            v += [g2b((x, dem(x, z) - .02, z)) for x, z in ((X[i], Z[k + 1]), (X[i + 1], Z[k + 1]), (X[i + 1], Z[k]), (X[i], Z[k]))]
            f.append((o, o + 1, o + 2, o + 3))
            road = -166 < cz < -151 or -48 < cx < -31.5
            idx.append(0 if road else (1 if -169 < cz < -147 or -51 < cx < -27 else 2))
    me = bpy.data.meshes.new("ground")
    me.from_pydata(v, [], f)
    for i, c in enumerate(((.075, .077, .082), (.40, .39, .37), (.13, .17, .075))):
        m = bpy.data.materials.new(f"ground_{i}")
        m.use_nodes = True
        b = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        b.inputs["Base Color"].default_value, b.inputs["Roughness"].default_value = (*c, 1), .9
        me.materials.append(m)
    me.polygons.foreach_set("material_index", idx)
    sc.collection.objects.link(bpy.data.objects.new("ground", me))

    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    sheet = np.ones((768, 1024, 4), np.float32)
    for i, (name, pos, at, fov) in enumerate(VIEWS):
        cam.location = g2b((pos[0], B + pos[1], pos[2]))
        cam.rotation_euler = (g2b((at[0], B + at[1], at[2])) - cam.location).to_track_quat("-Z", "Y").to_euler()
        cam.data.sensor_width, cam.data.lens = 36, 18 / math.tan(math.radians(fov) / 2)
        cam.data.clip_start, cam.data.clip_end = .05, 400
        p = folder / f"{name}.png"
        sc.render.filepath = str(p)
        bpy.ops.render.render(write_still=True)
        im = bpy.data.images.load(str(p))
        px = np.empty(len(im.pixels), np.float32)
        im.pixels.foreach_get(px)
        px = px.reshape(384, 2, 512, 2, im.channels).mean((1, 3))
        y = 384 if i < 2 else 0                             # Blender stores rows from the bottom up
        sheet[y:y + 384, i % 2 * 512:i % 2 * 512 + 512, :3] = px[..., :3]
        bpy.data.images.remove(im)
    im = bpy.data.images.new("sheet", 1024, 768, alpha=False)
    im.pixels.foreach_set(sheet.ravel())
    im.update()
    im.filepath_raw, im.file_format = str(folder / "sheet.png"), "PNG"
    im.save()
    print(f"  inspection sheet: {folder / 'sheet.png'}")


def main():
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    if "--dry-run" in args:
        build_geometry()
        check_geometry()
        print("  dry run passed")
        return
    build()
    if "--render" in args:
        render(Path(args[args.index("--render") + 1]))


if __name__ == "__main__":
    main()
