#!/usr/bin/env python3
"""
V16  HAWTHORNE THEATRE HERO  (1919 Odd Fellows Hall, 3862 SE Hawthorne Blvd, 1S1E01DA-8600-B1)
---------------------------------------------------------------------------------------------
Blender --background --python scripts/build_v16_hero_hawthorne_theatre.py -- [--render /tmp/v16_hero_hawthorne_theatre_sheet]
python3 scripts/build_v16_hero_hawthorne_theatre.py --dry-run       geometry, budget and bounds only (needs NumPy, not Blender)

Layout sources (measured, not invented):
  data/buildings.geojson            the 14-corner footprint (every wall sits on it), MAX_HEIGHT 37.26 ft
  godot_sim/data/sim_runtime.json   the DEM grid WorldData.sample_height() reads
  data/street_level_refs/bldg_1S1E01DA-8600-B1.jpg   bays, columns, lattice, doors, 3862 plaque, fence, torch lanterns
  data/street_level_refs/haw_15_39th_sw_corner.jpg   corner piers, four gables, patterned attic brick, Chavez portico,
                                                     blue/white rooftop sign, antennas
Not visible in any photo, added on request: marquee and poster copy, quoins, centre parapet pediment, arched side windows,
the west and rear elevations, fire escape and roof plant.

Geometry is authored in Godot world metres (x east, y up, z south) and exported 1:1, so the GLB mounts at Vector3.ZERO.
Colliders travel in the GLB as empties under HawthorneTheatre_Markers (unit box x scale, same contract as FM_Markers):
BOX_* solid walls, piers, pedestals and fence; FLOOR_* plaza, steps, landings, ADA ramp, the 39th Ave portico landing and
every tread, and the rear stage / load-in stoops; RAMP_* one smooth slope over the 39th Ave flight; SILL_* the plaza gate kerb.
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
except ImportError:                                    # --dry-run outside Blender
    bpy = None

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "godot_sim" / "assets_v4" / "v16_hero_hawthorne_theatre.glb"
FONTS = Path("/System/Library/Fonts/Supplemental")
TMP = Path("/tmp/v16_hawthorne_theatre_textures")
TRI_MIN, TRI_MAX = 11000, 18500
TEX = 2048
RNG = random.Random(3862)
NP = np.random.default_rng(3862)

# ------------------------------------------------------------------------------------------------ ground and datum
_rt = json.loads((ROOT / "godot_sim/data/sim_runtime.json").read_text())["dem"]
_D = np.array(_rt["heights"], float).reshape(_rt["ny"], _rt["nx"])


def dem(x, z):
    """Same bilinear sample as WorldData._sample_dem()."""
    fx = (x - _rt["xmin"]) / (_rt["xmax"] - _rt["xmin"]) * (_rt["nx"] - 1)
    fy = (-z - _rt["ymin"]) / (_rt["ymax"] - _rt["ymin"]) * (_rt["ny"] - 1)
    i, j = int(fx), int(fy)
    a, b = fx - i, fy - j
    return float((_D[j, i] * (1 - a) + _D[j, i + 1] * a) * (1 - b) + (_D[j + 1, i] * (1 - a) + _D[j + 1, i + 1] * a) * b)


B = 49.51                                              # building datum; every height v below is metres above it
FOOT = [(-78.13, -128.49), (-78.21, -116.24), (-49.37, -116.1), (-49.32, -128.86), (-49.31, -132.75), (-49.96, -132.73),
        (-49.95, -139.59), (-49.29, -139.61), (-49.2, -143.96), (-53.99, -144.04), (-53.96, -142.95), (-73.55, -143.03),
        (-73.47, -144.01), (-78.04, -143.99)]
TOP = 11.36                                            # lidar MAX_HEIGHT
BASE = -0.95                                           # foundations run below the lowest grade (B - 0.25 at the south-east)
FL = 0.48                                              # ground floor and door thresholds
LINTEL = 3.72                                          # head of the ground-floor openings
SILL2, HEAD2 = 4.74, 8.20                              # the double-height hall windows
ARCH0, ARCH1 = 8.42, 8.80                              # white entablature
ROOF, ATTIC = 9.72, 10.42                              # roof deck, top of the attic brick
COPING = 10.60
REVEAL = 0.22
PLAZA_Z = -147.35                                      # fence line on the Hawthorne sidewalk
PL = max(dem(x, z) for x in (-74.6, -68.0, -61.0, -52.9) for z in (PLAZA_Z, -145.0, -143.0)) + 0.215 - B


def srgb(r, g, b, k=1.0):
    f = lambda c: ((c / 255.0) / 12.92 if c <= 10.31 else ((c / 255.0 + 0.055) / 1.055) ** 2.4) * k
    return (f(r), f(g), f(b), 1.0)


WHITE = (1.0, 1.0, 1.0, 1.0)


def grey(k):
    return (k, k, k, 1.0)


def mul(c, k):
    return (c[0] * k, c[1] * k, c[2] * k, c[3])


# ------------------------------------------------------------------------------------------------ atlas regions
class Reg:
    """Pixel rectangle of the 2048 atlas (x, y from the top) and the metres it stands for."""
    def __init__(s, x, y, w, h, mw=1.0, mh=1.0):
        s.x, s.y, s.w, s.h, s.mw, s.mh = x, y, w, h, mw, mh

    def uv(s, a, b, pad=3):                            # a, b in 0..1, b up
        return ((s.x + pad + (s.w - 2 * pad) * a) / TEX, 1 - (s.y + s.h - pad - (s.h - 2 * pad) * b) / TEX)

    def px(s):
        return slice(s.y, s.y + s.h), slice(s.x, s.x + s.w)


R_WHITE, R_STONE = Reg(0, 0, 512, 512, 2.2, 2.2), Reg(512, 0, 512, 512, 2.0, 2.0)
R_OAK = Reg(1024, 0, 512, 512, .9, .9)
R_IRON, R_GOLD = Reg(1536, 0, 256, 256, 1.2, 1.2), Reg(1792, 0, 256, 256, .8, .8)
R_BRONZE, R_STEEL = Reg(1536, 256, 256, 256, .8, .8), Reg(1792, 256, 256, 256, 1.6, 1.6)
R_DIAPER = Reg(0, 512, 2048, 192, 7.04, .66)
R_CREAM = Reg(0, 704, 2048, 64, 3.85, .11)
R_MARQUEE = Reg(0, 776, 1024, 248)
R_PLAQUE = Reg(1024, 776, 256, 124)
R_TYMP = Reg(1280, 776, 256, 248, 2.4, 2.4)
R_LAMP, R_LAMPW = Reg(1536, 776, 128, 128), Reg(1664, 776, 128, 128)
R_LOUVER = Reg(1792, 776, 256, 248, 1.2, 1.2)
R_POSTER = [Reg(448 * i, 1024, 448, 640) for i in range(4)]
R_SIGN = Reg(1792, 1024, 256, 160)
R_STEELDOOR, R_FLYER = Reg(0, 1664, 256, 384), Reg(256, 1664, 128, 160)
R_PAVER = Reg(512, 1664, 512, 384, 2.0, 1.5)
R_DARK = Reg(1024, 1664, 256, 256, 2.0, 2.0)
R_CARVE = Reg(1280, 1664, 384, 384)
# interior sheet
I_HALL, I_LOBBY = Reg(0, 0, 2048, 512), Reg(0, 512, 2048, 512)
I_BOX = [Reg(512 * i, 1024, 512, 512) for i in range(4)]
I_CEIL, I_FLOOR = Reg(0, 1536, 512, 512), Reg(512, 1536, 512, 512)
I_PLASTER, I_GLOW = Reg(1024, 1536, 512, 512), Reg(1536, 1536, 512, 512)

BRICK, TRIM, CONC, ROOFM, INT, GLASS = "HT_ClinkerBrick", "HT_TrimAtlas", "HT_Concrete", "HT_RoofMembrane", "HT_Interior", "HT_Glass"
UV_SCALE = {BRICK: 1 / 2.56, CONC: 1 / 3.0, ROOFM: 1 / 8.0, GLASS: 1.0}

# ------------------------------------------------------------------------------------------------ mesh buckets
BUCKETS = {}
OBJ = "HT_Shell"


class Bucket:
    def __init__(self):
        self.v, self.f, self.uv, self.c, self.s = [], [], [], [], []


def V(*a):
    return np.array(a, float)


def face(mat, pts, uvs, cols=WHITE, smooth=False):
    keep = [k for k in range(len(pts)) if sum(abs(float(a) - float(b)) for a, b in zip(pts[k], pts[k - 1])) > 1e-6]
    if len(keep) < len(pts):                           # a quad whose corners meet (arch crowns) is written as a triangle
        if len(keep) < 3: return
        pts, uvs = [pts[k] for k in keep], [uvs[k] for k in keep]; cols = cols if isinstance(cols[0], (int, float)) else [cols[k] for k in keep]
    b = BUCKETS.setdefault((OBJ, mat), Bucket())
    i = len(b.v)
    b.v += [tuple(float(k) for k in p) for p in pts]
    b.f.append(tuple(range(i, i + len(pts))))
    b.uv += uvs
    b.c += [cols] * len(pts) if isinstance(cols[0], (int, float)) else list(cols)
    b.s.append(smooth)


def quad(mat, p, col=WHITE, reg=None, fit=False, rot=False, smooth=False):
    """p: four corners, counter-clockwise from the visible side. reg: atlas region, sampled at true scale unless fit."""
    p = [V(*q) for q in p]
    if reg is None:
        s = UV_SCALE[mat]
        n = np.cross(p[1] - p[0], p[3] - p[0])
        if abs(n[1]) > 0.7 * np.linalg.norm(n):
            uvs = [(q[0] * s, -q[2] * s) for q in p]
        else:
            d = V(p[1][0] - p[0][0], 0, p[1][2] - p[0][2])
            d /= max(np.linalg.norm(d), 1e-6)
            uvs = [(float(q @ d) * s, (q[1] - B) * s) for q in p]
    elif fit:
        uvs = [reg.uv(0, 0), reg.uv(1, 0), reg.uv(1, 1), reg.uv(0, 1)]
    else:
        w, h = np.linalg.norm(p[1] - p[0]), np.linalg.norm(p[3] - p[0])
        if rot:                                        # grain runs along the long way of the piece
            w, h = h, w
        a, b = min(1.0, w / reg.mw), min(1.0, h / reg.mh)
        a0, b0 = RNG.random() * (1 - a), RNG.random() * (1 - b)
        uvs = [reg.uv(a0, b0), reg.uv(a0 + a, b0), reg.uv(a0 + a, b0 + b), reg.uv(a0, b0 + b)]
        if rot:
            uvs = [uvs[0], uvs[3], uvs[2], uvs[1]]
    face(mat, p, uvs, col, smooth)


def rot_y(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


def box(mat, c, size, col=WHITE, yaw=0.0, skip="", reg=None, rot=None):
    """Box at centre c (y is a height v above B). skip: 'b' bottom, 't' top, 'n' -z, 's' +z, 'w' -x, 'e' +x."""
    hx, hy, hz = size[0] / 2, size[1] / 2, size[2] / 2
    R = rot if rot is not None else rot_y(yaw)
    o = V(c[0], c[1] + B, c[2])
    q = lambda x, y, z: o + R @ V(x * hx, y * hy, z * hz)
    sides = {"s": [(-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)], "n": [(1, -1, -1), (-1, -1, -1), (-1, 1, -1), (1, 1, -1)],
             "e": [(1, -1, 1), (1, -1, -1), (1, 1, -1), (1, 1, 1)], "w": [(-1, -1, -1), (-1, -1, 1), (-1, 1, 1), (-1, 1, -1)],
             "t": [(-1, 1, 1), (1, 1, 1), (1, 1, -1), (-1, 1, -1)], "b": [(-1, -1, -1), (1, -1, -1), (1, -1, 1), (-1, -1, 1)]}
    for k, pts in sides.items():
        if k not in skip:
            quad(mat, [q(*a) for a in pts], col, reg)


def tube(a, b, r0, r1, n, reg, col=WHITE, cap=False, mat=TRIM):
    """Round or square bar between two world points; r1 = 0 gives a spike."""
    a, b = V(*a), V(*b)
    L = float(np.linalg.norm(b - a))
    w = (b - a) / L
    t = V(1, 0, 0) if abs(w[0]) < 0.9 else V(0, 1, 0)
    u = np.cross(t, w); u /= np.linalg.norm(u)
    v = np.cross(w, u)
    ring = lambda c, r: [c + r * (math.cos(2 * math.pi * i / n) * u + math.sin(2 * math.pi * i / n) * v) for i in range(n)]
    A, C = ring(a, r0), ring(b, r1)
    bk = BUCKETS.setdefault((OBJ, mat), Bucket())
    o = len(bk.v)
    k = min(1.0, L / reg.mh)
    for i in range(n + 1):
        for p, h in ((A[i % n], 0.0), (C[i % n], k)):
            bk.v.append(tuple(p)); bk.uv.append(reg.uv(.1 + .3 * i / n, h)); bk.c.append(col)
    for i in range(n):
        j = o + 2 * i
        bk.f.append((j, j + 2, j + 3, j + 1) if r1 > 0 else (j, j + 2, j + 1)); bk.s.append(n > 4)
    if cap and r1 > 0:
        face(mat, C, [reg.uv(.5 + .1 * math.cos(6.283 * i / n), .5 + .1 * math.sin(6.283 * i / n)) for i in range(n)], col)


def lathe(x, z, rings, n, reg, col=WHITE, cap=True, mat=TRIM):
    """Turned piece round a vertical axis. rings: [(radius, v)] from the bottom up."""
    bk = BUCKETS.setdefault((OBJ, mat), Bucket())
    o = len(bk.v)
    v0, v1 = rings[0][1], rings[-1][1]
    for r, v in rings:
        for i in range(n + 1):
            t = 2 * math.pi * i / n
            bk.v.append((x + r * math.cos(t), B + v, z - r * math.sin(t)))
            bk.uv.append(reg.uv(i / n, (v - v0) / max(v1 - v0, 1e-6)))
            bk.c.append(col)
    for k in range(len(rings) - 1):
        for i in range(n):
            j = o + k * (n + 1) + i
            bk.f.append((j, j + 1, j + n + 2, j + n + 1)); bk.s.append(True)
    if cap:
        r, v = rings[-1]
        face(mat, [(x + r * math.cos(6.28318 * i / n), B + v, z - r * math.sin(6.28318 * i / n)) for i in range(n)],
             [reg.uv(.5 + .2 * math.cos(6.283 * i / n), .5 + .2 * math.sin(6.283 * i / n)) for i in range(n)], col)


# ------------------------------------------------------------------------------------------------ walls
class Wall:
    """p0 -> p1 runs left to right as seen from outside. u along the wall, v above B, d outward."""
    def __init__(s, p0, p1):
        s.o = V(p0[0], B, p0[1]); d = V(p1[0] - p0[0], 0, p1[1] - p0[1])
        s.L = float(np.linalg.norm(d)); s.u = d / s.L; s.n = V(-s.u[2], 0, s.u[0])

    def p(s, u, v, d=0.0):
        return s.o + s.u * u + s.n * d + V(0, v, 0)

    def q(s, mat, u0, u1, v0, v1, d=0.0, col=WHITE, reg=None, fit=False, rot=False):
        quad(mat, [s.p(u0, v0, d), s.p(u1, v0, d), s.p(u1, v1, d), s.p(u0, v1, d)], col, reg, fit, rot)

    def b(s, mat, u0, u1, v0, v1, d0, d1, col=WHITE, reg=None, skip="", fit=False, rot=False):
        """Box on the wall. skip: 'l' left, 'r' right, 't' top, 'b' bottom, 'f' front."""
        if "f" not in skip:
            s.q(mat, u0, u1, v0, v1, d1, col, reg, fit, rot)
        if "l" not in skip:
            quad(mat, [s.p(u0, v0, d0), s.p(u0, v0, d1), s.p(u0, v1, d1), s.p(u0, v1, d0)], mul(col, .92), reg, False, rot)
        if "r" not in skip:
            quad(mat, [s.p(u1, v0, d1), s.p(u1, v0, d0), s.p(u1, v1, d0), s.p(u1, v1, d1)], mul(col, .92), reg, False, rot)
        if "t" not in skip:
            quad(mat, [s.p(u0, v1, d1), s.p(u1, v1, d1), s.p(u1, v1, d0), s.p(u0, v1, d0)], col, reg)
        if "b" not in skip:
            quad(mat, [s.p(u0, v0, d0), s.p(u1, v0, d0), s.p(u1, v0, d1), s.p(u0, v0, d1)], mul(col, .72), reg)

    def bar(s, a, b, w, d0, d1, reg, col=WHITE, sides=True):
        """Flat bar between two (u, v) points, any angle. sides: True, False, or only the "under" / "over" return (a left of b)."""
        L = math.hypot(b[0] - a[0], b[1] - a[1]); px, py = -(b[1] - a[1]) / L * w / 2, (b[0] - a[0]) / L * w / 2
        P = lambda c, k, d: s.p(c[0] + px * k, c[1] + py * k, d)
        quad(TRIM, [P(a, -1, d1), P(b, -1, d1), P(b, 1, d1), P(a, 1, d1)], col, reg)
        if sides:
            if sides != "over": quad(TRIM, [P(a, -1, d0), P(b, -1, d0), P(b, -1, d1), P(a, -1, d1)], mul(col, .8), reg)
            if sides != "under": quad(TRIM, [P(b, 1, d0), P(a, 1, d0), P(a, 1, d1), P(b, 1, d1)], mul(col, .8), reg)


def strips(u0, u1, v0, v1, holes):
    """Rectangles covering the wall minus its openings, tallest pieces first merged."""
    vs = sorted({v0, v1, *[min(max(h[k], v0), v1) for h in holes for k in (2, 3)]})
    live, out = {}, []
    for a, b in zip(vs, vs[1:]):
        m = (a + b) / 2; cuts = sorted((h[0], h[1]) for h in holes if h[2] < m < h[3]); x, spans = u0, []
        for c0, c1 in cuts:
            if c0 - x > 1e-4: spans.append((x, c0))
            x = max(x, c1)
        if u1 - x > 1e-4: spans.append((x, u1))
        for k in [k for k in live if k not in spans]: out.append((*k, live.pop(k), a))
        for k in spans: live.setdefault(k, a)
    return out + [(*k, a, v1) for k, a in live.items()]


def masonry(w, v0, v1, holes, u0=0.0, u1=None, d=0.0, shade=1.0):
    for a, b, c, e in strips(u0, w.L if u1 is None else u1, v0, v1, holes):
        lo = .74 if c < .3 else .95                    # splash-back grime at grade
        w.q(BRICK, a, b, c, e, d, [grey(lo * shade)] * 2 + [grey(shade)] * 2)


def reveal(w, h, depth=REVEAL, mat=BRICK, reg=None, head=True):
    u0, u1, v0, v1 = h[:4]; i, k = -depth, grey(.80)
    quad(mat, [w.p(u0, v0, 0), w.p(u0, v0, i), w.p(u0, v1, i), w.p(u0, v1, 0)], k, reg)
    quad(mat, [w.p(u1, v0, i), w.p(u1, v0, 0), w.p(u1, v1, 0), w.p(u1, v1, i)], k, reg)
    if head:
        quad(mat, [w.p(u0, v1, i), w.p(u1, v1, i), w.p(u1, v1, 0), w.p(u0, v1, 0)], grey(.6), reg)
    quad(mat, [w.p(u0, v0, 0), w.p(u1, v0, 0), w.p(u1, v0, i), w.p(u0, v0, i)], WHITE, reg)


def belt(w, v0, v1, u0=0.0, u1=None):
    """Limestone course set back into the brick."""
    u1 = w.L if u1 is None else u1; i = -.035
    w.q(TRIM, u0, u1, v0, v1, i, WHITE, R_STONE)
    quad(BRICK, [w.p(u0, v0, 0), w.p(u1, v0, 0), w.p(u1, v0, i), w.p(u0, v0, i)], WHITE)
    quad(BRICK, [w.p(u0, v1, i), w.p(u1, v1, i), w.p(u1, v1, 0), w.p(u0, v1, 0)], grey(.6))
    return (u0, u1, v0, v1)


def sill(w, u0, u1, v, out=.07, h=.12):
    w.b(TRIM, u0 - .08, u1 + .08, v - h, v + .012, 0.0, out, WHITE, R_STONE)


def cream_border(w, u0, u1, v0, v1, t=.11, d=.022):
    """Cream header-brick frame, as round the spandrel panels on Hawthorne."""
    for a, b in ((v0, v0 + t), (v1 - t, v1)):
        n = max(1, math.ceil((u1 - u0) / R_CREAM.mw))
        for i in range(n):
            w.q(TRIM, u0 + (u1 - u0) * i / n, u0 + (u1 - u0) * (i + 1) / n, a, b, d, WHITE, R_CREAM)
    for a, b in ((u0, u0 + t), (u1 - t, u1)):
        w.q(TRIM, a, b, v0 + t, v1 - t, d, WHITE, R_CREAM, rot=True)
    quad(TRIM, [w.p(u0, v1, d), w.p(u1, v1, d), w.p(u1, v1, 0), w.p(u0, v1, 0)], WHITE, R_STONE)


# ------------------------------------------------------------------------------------------------ X-lattice glazing
IRON = WHITE


def lattice(w, u0, u1, v0, v1, nc, nr, t=.034, d0=-.215, d1=-.165, sides=True, nodes=False, mid=True, flats=True):
    """Each square light carries a cross and an X, as in the 1919 leaded windows. Long bars run through.
    sides="under" keeps only the undersides of the flat and diagonal bars, all that shows above eye level."""
    cw, ch = (u1 - u0) / nc, (v1 - v0) / nr; P = lambda i, j: (u0 + cw * i, v0 + ch * j); k = .5 if mid else 1.0
    for i in np.arange(k, nc - .01, k):
        w.bar(P(i, 0), P(i, nr), t, d0, d1, R_IRON, IRON, bool(sides))
    for j in np.arange(k, nr - .01, k) if flats else ():
        w.bar(P(0, j), P(nc, j), t, d0, d1 - .003, R_IRON, IRON, sides)
    for i, j in [(0, j) for j in range(nr)] + [(i, 0) for i in range(1, nc)]:
        L = min(nc - i, nr - j)
        w.bar(P(i, j), P(i + L, j + L), t, d0, d1 - .006, R_IRON, IRON, sides)
        w.bar(P(nc - i - L, j + L), P(nc - i, j), t, d0, d1 - .009, R_IRON, IRON, sides)
    if nodes:                                          # cast rosette where the bars meet
        r, e = t * 1.55, 4 if sides == "under" else 6
        for i in range(nc):
            for j in range(nr):
                c = P(i + .5, j + .5); a = [math.pi / e * (1 + 2 * m) for m in range(e)]
                face(TRIM, [w.p(c[0] + r * math.cos(x), c[1] + r * math.sin(x), d1 + .004) for x in a],
                     [R_IRON.uv(.5 + .04 * math.cos(x), .5 + .04 * math.sin(x)) for x in a], IRON)


def glass(w, u0, u1, v0, v1, d=-.212, sky=0.0):
    lo, hi = (.012, .016, .018, .40), (.012 + .09 * sky, .016 + .13 * sky, .018 + .17 * sky, .40 + .16 * sky)
    w.q(GLASS, u0, u1, v0, v1, d, [lo, lo, hi, hi])


def frame(w, u0, u1, v0, v1, t=.07, d0=-.22, d1=-.10, lights=None, mull=.10):
    """Outer iron frame and mullions. Returns the clear span of each light."""
    w.b(TRIM, u0, u0 + t, v0, v1, d0, d1, IRON, R_IRON, "lbt"); w.b(TRIM, u1 - t, u1, v0, v1, d0, d1, IRON, R_IRON, "rbt")
    w.b(TRIM, u0 + t, u1 - t, v0, v0 + t, d0, d1, IRON, R_IRON, "lrb"); w.b(TRIM, u0 + t, u1 - t, v1 - t, v1, d0, d1, IRON, R_IRON, "lrt")
    lights = lights or [1]; net = (u1 - u0 - 2 * t - mull * (len(lights) - 1)) / sum(lights); x, out = u0 + t, []
    for i, n in enumerate(lights):
        out.append((x, x + net * n)); x += net * n
        if i < len(lights) - 1:
            w.b(TRIM, x, x + mull, v0 + t, v1 - t, d0, d1, IRON, R_IRON, "bt"); x += mull
    return out


def shadow_box(w, h, pic, depth=.95):
    """Small lit room behind a window, so the backdrop shifts as you walk past."""
    global OBJ
    keep, OBJ = OBJ, "HT_Interior"
    u0, u1, v0, v1 = h[:4]; u0 -= .05; u1 += .05; f, b = -.225, -depth; r = I_BOX[pic % 4]
    quad(INT, [w.p(u0, v0, b), w.p(u1, v0, b), w.p(u1, v1, b), w.p(u0, v1, b)], WHITE, r, True)
    quad(INT, [w.p(u0, v0, f), w.p(u0, v0, b), w.p(u0, v1, b), w.p(u0, v1, f)], grey(.7), I_PLASTER, True)
    quad(INT, [w.p(u1, v0, b), w.p(u1, v0, f), w.p(u1, v1, f), w.p(u1, v1, b)], grey(.7), I_PLASTER, True)
    quad(INT, [w.p(u0, v1, b), w.p(u1, v1, b), w.p(u1, v1, f), w.p(u0, v1, f)], grey(.8), I_CEIL, True)
    quad(INT, [w.p(u0, v0, f), w.p(u1, v0, f), w.p(u1, v0, b), w.p(u0, v0, b)], grey(.8), I_FLOOR, True)
    OBJ = keep


def window(w, h, lights, rows, fine=True, pic=None, sky=0.0, nodes=False, stone=True):
    """Rectangular X-lattice window in the opening h = (u0, u1, v0, v1)."""
    global OBJ
    reveal(w, h); keep, OBJ = OBJ, "HT_Detail"
    u0, u1, v0, v1 = h[:4]
    if stone: sill(w, u0, u1, v0)
    for (a, b), n in zip(frame(w, u0, u1, v0, v1, lights=lights), lights):
        lattice(w, a, b, v0 + .07, v1 - .07, n, rows, sides=fine, nodes=nodes, mid=bool(fine), flats=False)
    k = .5 if fine else 1.0                            # the flat bars run behind the mullions from jamb to jamb
    for j in np.arange(k, rows - .01, k):
        v = v0 + .07 + (v1 - v0 - .14) * j / rows; w.bar((u0 + .07, v), (u1 - .07, v), .034, -.215, -.168, R_IRON, IRON, fine)
    OBJ = "HT_Glass"; glass(w, u0, u1, v0, v1, sky=sky); OBJ = keep
    if pic is not None: shadow_box(w, h, pic)


def arched_window(w, uc, half, v0, vs, rows, pic, cols=2, seg=8, fine=False):
    """Round-headed window: limestone voussoirs, fanlight over an X-lattice. The wall hole is the bounding rectangle."""
    global OBJ
    h = (uc - half, uc + half, v0, vs + half); reveal(w, (h[0], h[1], v0, vs), head=False)
    A = lambda r, i: (uc - r * math.cos(math.pi * i / seg), vs + r * math.sin(math.pi * i / seg))
    for i in range(seg):
        a, b = A(half, i), A(half, i + 1)
        quad(BRICK, [w.p(*a), w.p(*b), w.p(b[0], h[3]), w.p(a[0], h[3])], WHITE)
        quad(BRICK, [w.p(*a, -REVEAL), w.p(*b, -REVEAL), w.p(*b), w.p(*a)], grey(.66))
    keep, OBJ = OBJ, "HT_Detail"; sill(w, h[0], h[1], v0)
    for i in range(seg):
        a, b, c, e = A(half, i), A(half, i + 1), A(half + .17, i + 1), A(half + .17, i); k = grey(1.0 if i % 2 else .9)
        quad(TRIM, [w.p(*a, .035), w.p(*b, .035), w.p(*c, .035), w.p(*e, .035)], k, R_STONE)
        if half > .8: quad(TRIM, [w.p(*e, .035), w.p(*c, .035), w.p(*c, 0), w.p(*e, 0)], k, R_STONE)
        a, b, c, e = A(half - .07, i), A(half - .07, i + 1), A(half, i + 1), A(half, i)
        quad(TRIM, [w.p(*a, -.10), w.p(*b, -.10), w.p(*c, -.10), w.p(*e, -.10)], IRON, R_IRON)
    w.b(TRIM, uc - .09, uc + .09, h[3] - .03, h[3] + .25, 0, .075, WHITE, R_STONE)
    a, b = frame(w, h[0], h[1], v0, vs, lights=[1])[0]
    lattice(w, a, b, v0 + .07, vs - .07, cols, rows, sides=fine, mid=fine)
    for i in range(1, 6):                              # fanlight
        t = math.pi * i / 6
        w.bar((uc - .16 * math.cos(t), vs + .16 * math.sin(t)), (uc - (half - .05) * math.cos(t), vs + (half - .05) * math.sin(t)), .034, -.215, -.165, R_IRON, IRON, False)
    for r in (.16,):
        for i in range(6):
            a, b = math.pi * i / 6, math.pi * (i + 1) / 6
            w.bar((uc - r * math.cos(a), vs + r * math.sin(a)), (uc - r * math.cos(b), vs + r * math.sin(b)), .034, -.215, -.162, R_IRON, IRON, False)
    OBJ = "HT_Glass"; glass(w, h[0], h[1], v0, h[3], sky=.5); OBJ = keep
    shadow_box(w, h, pic)


# ------------------------------------------------------------------------------------------------ classical parts
COL_TOP = ARCH0


def column(x, z, r=.47, n=16, torch=None):
    """Brick pedestal with cream dentils, black plinth, gold base, smooth white shaft with entasis, gold collar, black abacus."""
    global OBJ
    keep, OBJ = OBJ, "HT_Columns"; s = r * 2.12; g = PL - .30
    box(BRICK, (x, (g + 1.30) / 2, z), (s, 1.30 - g, s), WHITE, skip="bt")
    box(TRIM, (x, (g + PL + .24) / 2, z), (s + .07, PL + .24 - g, s + .07), WHITE, skip="b", reg=R_STONE)
    box(TRIM, (x, 1.355, z), (s + .03, .11, s + .03), WHITE, skip="b", reg=R_CREAM)
    box(TRIM, (x, 1.50, z), (s + .12, .18, s + .12), WHITE, reg=R_IRON)
    b, t = 1.59, COL_TOP - .30
    lathe(x, z, [(r + .11, b), (r + .11, b + .07), (r + .045, b + .12), (r + .005, b + .20)], n, R_GOLD, cap=False)
    lathe(x, z, [(r, b + .20), (r, b + 2.2), (r * .965, b + 4.3), (r * .885, t)], n, R_WHITE, cap=False)
    q = r * .885
    lathe(x, z, [(q + .035, t), (q + .03, t + .06), (q + .09, t + .14)], n, R_GOLD, cap=False)
    box(TRIM, (x, t + .22, z), (s + .06, .16, s + .06), WHITE, reg=R_IRON)
    if torch is not None:
        torchere(x + torch[0] * (r + .15), z + torch[1] * (r + .15), torch)
    OBJ = keep


def torchere(x, z, n):
    """The tapering bronze torch lanterns on the Hawthorne columns."""
    lathe(x, z, [(.012, 3.02), (.035, 3.12), (.045, 3.45), (.085, 3.90), (.115, 3.98), (.165, 4.12)], 6, R_BRONZE, cap=False)
    lathe(x, z, [(.13, 4.12), (.15, 4.20), (.09, 4.33)], 6, R_LAMP)
    for v in (3.50, 3.95):
        tube((x, B + v, z), (x - n[0] * .20, B + v, z - n[1] * .20), .022, .022, 4, R_BRONZE)


def pediment(w, u0, u1, v, rise, d, t=.13, proud=.15):
    """Black tympanum between white raking cornices."""
    m = (u0 + u1) / 2; tip = (m, v + rise)
    face(TRIM, [w.p(u0, v, d + .03), w.p(u1, v, d + .03), w.p(*tip, d + .03)], [R_TYMP.uv(0, .1), R_TYMP.uv(1, .1), R_TYMP.uv(.5, .6)], WHITE)
    for a, b in (((u0, v), tip), (tip, (u1, v))):
        L = math.hypot(b[0] - a[0], b[1] - a[1]); k = t * L / abs(b[0] - a[0])
        for o, h, dd in ((0, k * .55, proud * .62), (k * .55, k, proud)):       # two-step moulding
            P = lambda c, e, x: w.p(c[0], c[1] + e, x)
            quad(TRIM, [P(a, o, d + dd), P(b, o, d + dd), P(b, h, d + dd), P(a, h, d + dd)], WHITE, R_WHITE)
            quad(TRIM, [P(a, o, d), P(b, o, d), P(b, o, d + dd), P(a, o, d + dd)], grey(.7), R_WHITE)
        quad(TRIM, [P(a, k, d + proud), P(b, k, d + proud), P(b, k, d), P(a, k, d)], WHITE, R_WHITE)
    w.b(TRIM, u0, u1, v - .02, v + .09, d, d + .12, WHITE, R_WHITE, "lr")


def entablature(w, u0, u1, back, d=.05):
    w.q(TRIM, u0, u1, ARCH0 + .15, ARCH1, d + .03, WHITE, R_WHITE)
    w.q(TRIM, u0, u1, ARCH0, ARCH0 + .15, d, grey(.97), R_WHITE)
    quad(TRIM, [w.p(u0, ARCH0 + .15, d), w.p(u1, ARCH0 + .15, d), w.p(u1, ARCH0 + .15, d + .03), w.p(u0, ARCH0 + .15, d + .03)], grey(.6), R_WHITE)
    quad(TRIM, [w.p(u0, ARCH0, -back), w.p(u1, ARCH0, -back), w.p(u1, ARCH0, d), w.p(u0, ARCH0, d)], WHITE, R_IRON)


def dentils(w, u0, u1, v0, v1, d, step=.60):
    n = max(1, round((u1 - u0) / step)); s = (u1 - u0) / n
    for i in range(n):
        u = u0 + s * (i + .5)
        w.b(TRIM, u - s * .27, u + s * .27, v0, v1, 0, d, WHITE, R_STONE, "t")


def cornice(w, v0=ATTIC, v1=COPING, out=.22, toothed=True, ends=""):
    """Stone crown with a back slope to the parapet; the ends run past the corner so neighbours meet."""
    global OBJ
    keep, OBJ = OBJ, "HT_Shell"
    if toothed: dentils(w, .05, w.L - .05, v0 - .11, v0, .09)
    w.b(TRIM, -.11, w.L + .11, v0, v0 + .07, 0, .11, WHITE, R_STONE, "t")
    w.b(TRIM, -out, w.L + out, v0 + .07, v1, -.34, out, WHITE, R_STONE)
    OBJ = keep


def quoins(x, z, sx, sz, v0=PL - .12, v1=ARCH0 - .2):
    """Rusticated brick quoins: alternating long and short blocks wrap the corner. sx, sz point outward."""
    n, h, e = 12, (v1 - v0) / 12, .05
    for i in range(n):
        a, b = (.62, .36) if i % 2 else (.36, .62); lo, hi = v0 + h * i + .028, v0 + h * (i + 1) - .028; k = grey(1.22 + .22 * RNG.random())
        cx, cz = x + sx * e - sx * a / 2, z + sz * e - sz * b / 2; skip = "t" + ("e" if sx < 0 else "w") + ("n" if sz > 0 else "s")
        box(BRICK, (cx, (lo + hi) / 2, cz), (a, hi - lo, b), k, skip=skip)


# ------------------------------------------------------------------------------------------------ signs, doors
def panel(w, u0, u1, v0, v1, d0, d1, reg, edge=R_IRON, rim=.05):
    """Sign cabinet: iron case, picture face inside a raised rim."""
    w.b(TRIM, u0, u1, v0, v1, d0, d1, WHITE, edge, "f")
    w.q(TRIM, u0 + rim, u1 - rim, v0 + rim, v1 - rim, d1 - .012, WHITE, reg, True)
    for a, b, c, e in ((u0, u1, v0, v0 + rim), (u0, u1, v1 - rim, v1), (u0, u0 + rim, v0 + rim, v1 - rim), (u1 - rim, u1, v0 + rim, v1 - rim)):
        w.q(TRIM, a, b, c, e, d1, WHITE, edge)


def door_leaf(w, u0, u1, v0, v1, d, hinge_left):
    """Carved oak leaf: star-lattice upper light, tall lower light, iron kick plate, brass push bar."""
    global OBJ
    k = d - .05; t = .135; O = lambda a, b, c, e, rot=False, s="": w.b(TRIM, a, b, c, e, k, d, WHITE, R_OAK, s, rot=rot)
    a, b = u0 + t, u1 - t; z = [v0 + .44, v0 + .62, v0 + 1.56, v0 + 1.76, v0 + 2.10]
    O(u0, a, z[0], v1, s="bt"); O(b, u1, z[0], v1, s="bt")
    O(a, b, z[0], z[1], True, "lrb"); O(a, b, z[2], z[3], True, "lr"); O(a, b, z[4], v1, True, "lrt")
    w.q(TRIM, u0, u1, v0 + .012, z[0], d, grey(1.5), R_IRON)
    w.q(TRIM, a + .05, b - .05, z[2] + .015, z[3] - .015, d + .008, WHITE, R_CARVE, True)             # carved rosette rail
    w.q(TRIM, a + .03, b - .03, z[0] + .03, z[1] - .03, d + .006, grey(.9), R_CARVE, True)
    for c0, c1 in ((z[1], z[2]), (z[3], z[4])):                                                      # moulded glazing beads
        for e, f, g, h in ((a, b, c0, c0 + .025), (a, b, c1 - .025, c1), (a, a + .025, c0, c1), (b - .025, b, c0, c1)):
            w.q(TRIM, e, f, g, h, d + .007, grey(.75), R_OAK, rot=f - e > h - g)
    lattice(w, a, b, z[3], z[4], 1, 1, .026, k, d - .012, False)
    bar = d + .07; h = v0 + 1.02
    for e in (u0 + .07, u1 - .07): w.b(TRIM, e - .025, e + .025, h - .04, h + .04, d, bar, WHITE, R_GOLD)
    tube(w.p(u0 + .05, h, bar), w.p(u1 - .05, h, bar), .019, .019, 6, R_GOLD)
    e = u1 - .05 if hinge_left else u0 + .05
    w.q(TRIM, e - .03, e + .03, h + .12, h + .32, d + .008, WHITE, R_GOLD)                            # brass pull plate
    keep, OBJ = OBJ, "HT_Glass"; glass(w, a, b, z[1], z[2], k + .01); glass(w, a, b, z[3], z[4], k + .01); OBJ = keep


def entry(w, h, star_transom):
    """Door bay: X-lattice sidelights, transom, two oak leaves on the top step."""
    global OBJ
    reveal(w, h); keep, OBJ = OBJ, "HT_Detail"
    u0, u1, v0, v1 = h; f = -.09; head = v0 + 2.34; sl, post = .60, .10; j = u0 + .07 + sl
    frame(w, u0, u1, v0, v1)
    L, R = (u0 + .07, j), (u1 - .07 - sl, u1 - .07); dl, dr = L[1] + post, R[0] - post
    for a, b in (L, R):
        w.b(TRIM, a, b, v0, v0 + .50, -.22, -.12, IRON, R_IRON, "lrb"); w.q(TRIM, a + .09, b - .09, v0 + .14, v0 + .40, -.108, grey(1.25), R_IRON)
        lattice(w, a, b, v0 + .50, v1 - .07, 1, 5, nodes=True)
    for a in (L[1], R[0] - post): w.b(TRIM, a, a + post, v0, v1 - .07, -.22, f, IRON, R_IRON, "bt")
    w.b(TRIM, dl, dr, head, head + .13, -.22, f, IRON, R_IRON, "lr"); m = (dl + dr) / 2
    if star_transom: lattice(w, dl, dr, head + .13, v1 - .07, 2, 1, nodes=True)
    else: w.b(TRIM, m - .035, m + .035, head + .13, v1 - .07, -.215, -.14, IRON, R_IRON, "bt")
    door_leaf(w, dl + .006, m - .006, v0 + .01, head, -.12, True); door_leaf(w, m + .006, dr - .006, v0 + .01, head, -.12, False)
    w.q(TRIM, m - .05, m + .05, v0, head, -.172, IRON, R_IRON)                                       # astragal behind the meeting stiles
    w.q(TRIM, dl + .22, dl + .40, v0 + 1.16, v0 + 1.42, -.150, WHITE, R_FLYER, True)
    OBJ = "HT_Glass"
    for a, b in (L, R): glass(w, a, b, v0 + .50, v1 - .07)
    glass(w, dl, dr, head + .13, v1 - .07); OBJ = keep


def brass_sconce(w, u, v):
    """Warm theatre lantern on a brass back plate."""
    w.b(TRIM, u - .06, u + .06, v - .20, v + .12, 0, .03, WHITE, R_GOLD, "b"); c = w.p(u, 0, .17)
    tube(w.p(u, v + .02, .02), w.p(u, v - .02, .17), .018, .018, 4, R_GOLD)
    lathe(c[0], c[2], [(.03, v - .20), (.075, v - .14), (.07, v - .12)], 6, R_GOLD)
    lathe(c[0], c[2], [(.062, v - .12), (.085, v + .10)], 6, R_LAMP, cap=False)
    lathe(c[0], c[2], [(.115, v + .10), (.07, v + .17), (.012, v + .26)], 6, R_GOLD, cap=False)


# ------------------------------------------------------------------------------------------------ markers
MARK = []


def mark(name, pos, yaw=0.0, scale=(1, 1, 1), basis=None):
    MARK.append((name, (pos[0], pos[1] + B, pos[2]), rot_y(yaw) if basis is None else basis, scale))


def solid(x0, x1, v0, v1, z0, z1, kind="BOX"):
    mark(f"{kind}_{len(MARK):03d}", ((x0 + x1) / 2, (v0 + v1) / 2, (z0 + z1) / 2), 0.0, (x1 - x0, v1 - v0, z1 - z0))


def wall_solid(w, u0, u1, v0, v1, d0, d1, kind="FLOOR"):
    """Collider box in a wall's own frame (u along, v above B, d outward), so skewed walls get exact markers."""
    p = w.p((u0 + u1) / 2, 0, (d0 + d1) / 2); yaw = math.atan2(-w.u[2], w.u[0])
    mark(f"{kind}_{len(MARK):03d}", (p[0], (v0 + v1) / 2, p[2]), yaw, (u1 - u0, v1 - v0, d1 - d0))


def wall_ramp(w, u0, u1, d0, v0, d1, v1, t=.25, kind="RAMP"):
    """Sloped collider whose top face runs exactly from (d0, v0) to (d1, v1) across u0..u1 of wall w."""
    run, rise = d1 - d0, v1 - v0; L = math.hypot(run, rise); Y = V(0, 1, 0)
    ex = (w.n * run + Y * rise) / L; ey = (-w.n * rise + Y * run) / L; ey = ey if ey[1] > 0 else -ey; ez = np.cross(ex, ey)
    top = w.p((u0 + u1) / 2, (v0 + v1) / 2, (d0 + d1) / 2) - V(0, B, 0); c = top - ey * (t / 2)
    mark(f"{kind}_{len(MARK):03d}", c, 0.0, (L + .02, t, u1 - u0), np.column_stack([ex, ey, ez]))


# ------------------------------------------------------------------------------------------------ plan constants
W_ = [Wall(FOOT[i], FOOT[(i + 1) % len(FOOT)]) for i in range(len(FOOT))]
W_W2, W_S, W_E1, W_E2, W_NR1, W_NB, W_NR2, W_EC, W_NE, W_R1, W_NREC, W_R2, W_NW, W_W1 = W_
W_NATT = Wall(FOOT[8], FOOT[13])                       # attic over the whole Hawthorne front
W_EATT = Wall(FOOT[4], FOOT[7])                        # attic over the Chavez portico
COLS = [.55 + 4.6225 * i for i in range(5)]            # column axes along the recess, from the east
COL_D = .56
GAP = .60                                              # column axis to window jamb
REC0, REC1 = FOOT[8][0] - FOOT[9][0], FOOT[8][0] - FOOT[12][0]    # recess on the attic wall


def nx(u):
    return FOOT[10][0] - u


# ------------------------------------------------------------------------------------------------ the building
def build_hawthorne():
    """North front: two brick wing piers, five columns, four lattice bays, two of them with doors."""
    global OBJ
    w = W_NREC; holes = []
    bays = [(COLS[i] + GAP, COLS[i + 1] - GAP) for i in range(4)]
    for i, (a, b) in enumerate(bays):
        holes += [(a, b, SILL2, HEAD2), (a, b, FL if i in (1, 2) else 1.22, LINTEL)]
    masonry(w, BASE, ARCH0 + .1, holes, shade=.90)
    lining(w, holes, FL - .1, ARCH0)
    for i, (a, b) in enumerate(bays):
        window(w, holes[2 * i], [1, 2, 1], 5, sky=.9, nodes=True, stone=False, fine="under")
        if i in (1, 2): entry(w, holes[2 * i + 1], i == 2)
        else: window(w, holes[2 * i + 1], [1, 2, 1], 3, nodes=True)
        OBJ = "HT_Detail"
        cream_border(w, a - .04, b + .04, LINTEL + .05, SILL2 - .03)
        w.b(TRIM, a - .05, b + .05, HEAD2 + .03, HEAD2 + .13, 0, .07, WHITE, R_WHITE)                  # white fillet under the soffit
        OBJ = "HT_Shell"
    for w, x in ((W_NE, 0), (W_NW, 1)):                # wing piers
        m = w.L / 2; up, dn = (m - 1.05, m + 1.05, SILL2, HEAD2 - .1), (m - 1.05, m + 1.05, 1.22, LINTEL - .1)
        bl = belt(w, LINTEL + .07, LINTEL + .22); pl = belt(w, .80, .92)
        masonry(w, BASE, ARCH0, [up, dn, bl, pl]); lining(w, [up, dn], FL - .1, ARCH0)
        window(w, up, [1, 1], 5, sky=.8, nodes=True, fine="under"); window(w, dn, [1, 1], 3, nodes=True)
        stone_surround(w, up); OBJ = "HT_Detail"; cream_border(w, m - 1.05, m + 1.05, LINTEL + .28, SILL2 - .16, .09); OBJ = "HT_Shell"
        belt(w, ARCH0, ARCH1)
    for w in (W_R1, W_R2): masonry(w, BASE, ARCH0 + .1, [])
    w = W_NATT                                         # entablature, gables, attic
    entablature(w, REC0, REC1, 1.09)
    OBJ = "HT_Columns"
    edge = [REC0] + [FOOT[8][0] - nx(c) for c in COLS[1:4]] + [REC1]
    for a, b in zip(edge, edge[1:]): pediment(w, a + .02, b - .02, ARCH1, .62, 0)
    OBJ = "HT_Shell"; attic(w)
    for i, c in enumerate(COLS):
        p = W_NREC.p(c, 0, COL_D); column(p[0], p[2], torch=(0, -1) if i in (1, 2, 3) else None)
    # parapet pediment over the centre bays
    m, half = (REC0 + REC1) / 2, 4.62; f, bk = .02, -.32; v0, v1 = COPING, TOP - .17
    for d, flip in ((f, False), (bk, True)):
        t = [w.p(m - half, v0, d), w.p(m + half, v0, d), w.p(m, v1, d)]; uv = [(0, 0), (half * 2 / 2.56, 0), (half / 2.56, (v1 - v0) / 2.56)]
        face(BRICK, t[::-1] if flip else t, uv[::-1] if flip else uv, WHITE)
    for a, b in (((m - half, v0), (m, v1)), ((m, v1), (m + half, v0))):
        P = lambda c, e, d: w.p(c[0], c[1] + e, d)
        quad(TRIM, [P(a, -.02, .16), P(b, -.02, .16), P(b, .17, .16), P(a, .17, .16)], WHITE, R_STONE); quad(TRIM, [P(b, -.02, -.4), P(a, -.02, -.4), P(a, .17, -.4), P(b, .17, -.4)], WHITE, R_STONE)
        quad(TRIM, [P(a, .17, .16), P(b, .17, .16), P(b, .17, -.4), P(a, .17, -.4)], WHITE, R_STONE); quad(TRIM, [P(a, -.02, 0), P(b, -.02, 0), P(b, -.02, .16), P(a, -.02, .16)], grey(.6), R_STONE)


def stone_surround(w, h):
    """Flat limestone architrave with crossettes round the pier windows."""
    global OBJ
    keep, OBJ = OBJ, "HT_Detail"; u0, u1, v0, v1 = h
    for a, b in ((u0 - .13, u0), (u1, u1 + .13)): w.b(TRIM, a, b, v0, v1, 0, .03, WHITE, R_STONE, "bt")
    w.b(TRIM, u0 - .24, u1 + .24, v1, v1 + .16, 0, .05, WHITE, R_STONE); OBJ = keep


def lining(w, holes, v0, v1, d=-.30):
    """Plaster on the room side of a wall, so nothing looks straight through the building."""
    global OBJ
    keep, OBJ = OBJ, "HT_Interior"
    for a, b, c, e in strips(.1, w.L - .1, v0, v1, holes):
        quad(INT, [w.p(b, c, d), w.p(a, c, d), w.p(a, e, d), w.p(b, e, d)], grey(.6), I_PLASTER, True)
    OBJ = keep


def attic(w, toothed=True, pattern=True):
    """Dark brick attic with the cream lozenge band, crown and parapet back."""
    v0, v1 = 9.60, 10.26
    if pattern:
        masonry(w, ARCH1, ATTIC, [(0, w.L, v0, v1)]); n = max(1, math.ceil(w.L / R_DIAPER.mw))
        for i in range(n): w.q(TRIM, w.L * i / n, w.L * (i + 1) / n, v0, v1, 0, WHITE, R_DIAPER)
    else:
        masonry(w, ARCH1, ATTIC, [])
    cornice(w, toothed=toothed)
    quad(BRICK, [w.p(w.L - .3, ROOF - .05, -.32), w.p(.3, ROOF - .05, -.32), w.p(.3, ATTIC + .1, -.32), w.p(w.L - .3, ATTIC + .1, -.32)], grey(.8))


def side_wall(w, bays, kind, pics):
    """Rhythmic brick bays. kind: 'rect' (Chavez side), 'arch' (west side)."""
    s = w.L / bays; half = .86; holes, pos = [], [s * (i + .5) for i in range(bays)]
    for u in pos: holes += [(u - half, u + half, SILL2, HEAD2), (u - half, u + half, 1.22, 3.10)]
    bands = [belt(w, LINTEL + .07, LINTEL + .22), belt(w, .80, .92), belt(w, ARCH0, ARCH1)]
    masonry(w, BASE, ARCH1, holes + bands)
    for i, u in enumerate(pos):
        if kind == "arch": arched_window(w, u, half, SILL2, HEAD2 - half, 4, pics + i)
        else: window(w, holes[2 * i], [1, 1], 5, fine=False, pic=pics + i, sky=.6)
        window(w, holes[2 * i + 1], [1, 1], 2, fine=False, pic=pics + i + 2)
    for i in range(1, bays):                           # shallow brick pilasters
        for a, b in ((BASE, .80), (.92, LINTEL + .07), (LINTEL + .22, ARCH0)): w.b(BRICK, s * i - .30, s * i + .30, a, b, 0, .07, WHITE, skip="bt" if a < 0 else "t")
    attic(w, toothed=kind == "rect", pattern=kind == "rect")


def build_chavez():
    """East front on SE Chavez: corner pier, two-column portico with one gable, plain bays behind."""
    global OBJ
    side_wall(W_E1, 3, "rect", 0); side_wall(W_E2, 1, "rect", 3)
    w = W_EC; m = w.L / 2; up, dn = (m - 1.05, m + 1.05, SILL2, HEAD2 - .1), (m - 1.05, m + 1.05, 1.22, LINTEL - .1)
    masonry(w, BASE, ARCH0, [up, dn, belt(w, LINTEL + .07, LINTEL + .22), belt(w, .80, .92)]); belt(w, ARCH0, ARCH1); lining(w, [up, dn], FL - .1, ARCH0)
    window(w, up, [1, 1], 5, sky=.7, fine="under"); window(w, dn, [1, 1], 3); stone_surround(w, up)
    w = W_NB; c = w.L / 2; up, dn = (c - 2.05, c + 2.05, SILL2, HEAD2), (c - 2.05, c + 2.05, FL, LINTEL)
    masonry(w, BASE, ARCH0 + .1, [up, dn], shade=.92); lining(w, [up, dn], FL - .1, ARCH0)
    window(w, up, [1, 2, 1], 4, pic=1, sky=.7, fine="under"); entry(w, dn, True)
    OBJ = "HT_Detail"; cream_border(w, up[0], up[1], LINTEL + .05, SILL2 - .16)
    brass_sconce(w, dn[0] - .26, 2.98); brass_sconce(w, dn[1] + .26, 2.98)
    build_chavez_steps(w, dn)
    OBJ = "HT_Shell"
    for r in (W_NR1, W_NR2): masonry(r, BASE, ARCH0 + .1, [])
    for u in (.60, w.L - .60): p = w.p(u, 0, .22); column(p[0], p[2], r=.39)
    w = W_EATT; entablature(w, 0, w.L, .68); OBJ = "HT_Columns"; pediment(w, .02, w.L - .02, ARCH1, .68, 0); OBJ = "HT_Shell"
    attic(w); w = W_EC; attic(w)


# SE 39th Ave / Chavez portico stair: level landing flush with the door threshold, then CH_NR equal risers down to the
# sidewalk DEM. Everything lives in HT_Plaza (the building-bounds check ignores it) and every surface has a collider.
CH_LAND = 1.20                                         # landing reaches 1.20 m past the wall face (1.32 m past the leaves)
CH_TREAD = .35                                         # tread depth
CH_CHEEK = .20                                         # cheek curb width at each end of the flight
CH_MAXR = .175                                         # riser limit
CH = {}                                                # filled by build_chavez_steps, read by the self-check


def build_chavez_steps(w, dn):
    """Landing, CH_NR - 1 concrete treads, cheek curbs and black steel handrails on W_NB, plus their exact colliders."""
    global OBJ
    OBJ = "HT_Plaza"; top = FL - .01; u0, u1 = 0.0, w.L; f0, f1 = u0 + CH_CHEEK, u1 - CH_CHEEK
    nr = 3
    for _ in range(3):                                 # grade is sampled where the bottom riser actually lands
        toe = CH_LAND + (nr - 1) * CH_TREAD
        gy_c = min(dem(*w.p(u, 0, d)[[0, 2]]) for u in (u0, (u0 + u1) / 2, u1) for d in (toe, toe + CH_TREAD)) - B
        nr = max(3, math.ceil((top - gy_c) / CH_MAXR - 1e-9))
    toe = CH_LAND + (nr - 1) * CH_TREAD; r = (top - gy_c) / nr; lo = gy_c - .35; bury = gy_c - .30
    CH.update(gy=gy_c, top=top, nr=nr, r=r, toe=toe, u=(f0, f1), door=(dn[0], dn[1]))
    # landing, the full width of the portico recess so both column pedestals stand on it
    w.b(CONC, u0, u1, lo, top, -.22, CH_LAND, WHITE, skip="b")
    quad(TRIM, [w.p(f1, top + .003, CH_LAND - .055), w.p(f0, top + .003, CH_LAND - .055), w.p(f0, top + .003, CH_LAND - .005), w.p(f1, top + .003, CH_LAND - .005)], WHITE, R_IRON)
    wall_solid(w, u0, u1, bury, top, -.22, CH_LAND, "FLOOR")
    # treads: each a solid block from below grade, front face is the riser, black anti-slip strip on the nosing
    for k in range(nr - 1):
        d0, d1, v = CH_LAND + k * CH_TREAD, CH_LAND + (k + 1) * CH_TREAD, top - (k + 1) * r
        w.b(CONC, f0, f1, lo, v, d0, d1, grey(.97 - .02 * k), skip="blr")
        quad(TRIM, [w.p(f1, v + .003, d1 - .055), w.p(f0, v + .003, d1 - .055), w.p(f0, v + .003, d1 - .005), w.p(f1, v + .003, d1 - .005)], WHITE, R_IRON)
        wall_solid(w, f0, f1, bury, v, d0, d1, "FLOOR")
    # cheek curbs: solid concrete strings whose sloped top follows the nosing line, square end on the sidewalk
    nose = lambda d: top - (d - CH_LAND) * r / CH_TREAD
    for a, b in ((u0, f0), (f1, u1)):
        P = lambda u, d, v: w.p(u, v, d)
        quad(CONC, [P(a, toe, nose(toe)), P(b, toe, nose(toe)), P(b, CH_LAND, top), P(a, CH_LAND, top)], grey(.93))      # sloped top
        quad(CONC, [P(a, toe, lo), P(b, toe, lo), P(b, toe, nose(toe)), P(a, toe, nose(toe))], grey(.88))                 # end face
        for e, flip in ((a, True), (b, False)):                                                                         # -u side, +u side
            pts = [P(e, CH_LAND, lo), P(e, toe, lo), P(e, toe, nose(toe)), P(e, CH_LAND, top)]
            quad(CONC, pts if flip else pts[::-1], grey(.86))
    # handrails on the cheeks: level return over the landing edge, sloped run 0.90 m over the nosings, three posts
    hr, rad = .90, .024
    for uc in ((u0 + f0) / 2, (f1 + u1) / 2):
        R3 = lambda d, v: w.p(uc, v, d)
        a, b, e = CH_LAND - .45, CH_LAND, toe - .07
        tube(R3(a, top + hr), R3(b, top + hr), rad, rad, 6, R_IRON); tube(R3(b, top + hr), R3(e, nose(e) + hr), rad, rad, 6, R_IRON)
        for d in (a + .03, (b + e) / 2, e):
            tube(R3(d, nose(min(max(d, b), e)) - .01), R3(d, nose(min(max(d, b), e)) + hr - .02), .021, .021, 6, R_IRON)
        tube(R3(e, nose(e) + hr), R3(e + .02, nose(e) + hr - .10), rad, rad, 6, R_IRON)                              # rounded drop at the foot
    # one smooth ramp over the whole flight (cheeks included): top face on the landing edge and every nosing, down to grade
    wall_ramp(w, u0, u1, CH_LAND, top, CH_LAND + nr * CH_TREAD, gy_c)


def build_west_and_rear():
    """West side with round-headed hall windows; three-storey working rear with stage door, louvres and fire escape."""
    global OBJ
    side_wall(W_W1, 4, "arch", 1); side_wall(W_W2, 3, "arch", 2)
    w = W_S; n = 6; s = w.L / n; pos = [s * (i + .5) for i in range(n)]; half = .72; holes = []
    for i, u in enumerate(pos):
        holes += [(u - half, u + half, 4.46, 6.12), (u - half, u + half, 7.02, 8.34)]
    g = {0: (pos[0] - half, pos[0] + half, 1.22, 2.95), 1: (pos[1] - .95, pos[1] + .95, .10, 2.55), 3: (pos[3] - half, pos[3] + half, 1.22, 2.95), 4: (pos[4] - .52, pos[4] + .52, .10, 2.35)}
    lv = (pos[2] - .9, pos[2] + .9, 1.35, 2.85); lv2 = (pos[5] - .9, pos[5] + .9, 1.35, 2.85)
    bands = [belt(w, LINTEL + .07, LINTEL + .22), belt(w, 6.50, 6.62), belt(w, 8.70, 8.82)]
    masonry(w, BASE, ARCH1 + .05, holes + bands + list(g.values()) + [lv, lv2])
    for i, u in enumerate(pos):
        rear_window(w, holes[2 * i], i)
        arched_window(w, u, half, 7.02, 8.34 - half, 1, i + 1, cols=2, seg=6)
        if i: w.b(BRICK, s * i - .26, s * i + .26, BASE, LINTEL + .07, 0, .07, WHITE, skip="b"); w.b(BRICK, s * i - .26, s * i + .26, LINTEL + .22, 6.50, 0, .07, WHITE)
    for i in (0, 3): rear_window(w, g[i], i + 2)
    OBJ = "HT_Detail"
    for h in (lv, lv2):                                # stage exhaust louvres, real blades
        reveal(w, h, .16); w.q(TRIM, h[0], h[1], h[2], h[3], -.16, grey(.5), R_DARK); m = 9
        for k in range(m):
            a = h[2] + (h[3] - h[2]) * k / m; b = a + (h[3] - h[2]) / m * .74                 # dark gap above each blade
            quad(TRIM, [w.p(h[0], a, 0), w.p(h[1], a, 0), w.p(h[1], b, -.13), w.p(h[0], b, -.13)], WHITE, R_STEEL)
    for i, leaves in ((1, 2), (4, 1)):                 # load-in doors and the stage door
        h = g[i]; reveal(w, h); t = (h[1] - h[0]) / leaves
        for k in range(leaves):
            w.q(TRIM, h[0] + t * k + .01, h[0] + t * (k + 1) - .01, h[2], h[3], -.18, WHITE, R_STEELDOOR, True)
            x = h[0] + t * (k + (.88 if k == 0 and leaves > 1 else .12)); w.b(TRIM, x - .03, x + .03, 1.05, 1.25, -.18, -.11, WHITE, R_STEEL)
        w.b(TRIM, h[0] - .25, h[1] + .25, h[3] + .12, h[3] + .20, 0, .85, WHITE, R_STEEL)
        su0, su1 = h[0] - .2, h[1] + .2
        gy = min(dem(*w.p(u, 0, d)[[0, 2]]) for u in (su0, su1) for d in (.6, 1.15)) - B
        if .09 - gy <= .175:                           # one riser: single stoop
            w.b(CONC, su0, su1, gy - .3, .09, 0, 1.15, WHITE, skip="b"); wall_solid(w, su0, su1, gy - .3, .09, 0, 1.15, "FLOOR")
        else:                                          # two equal risers inside the same 1.15 m footprint
            m = (.09 + gy) / 2
            w.b(CONC, su0, su1, gy - .3, .09, 0, .81, WHITE, skip="b"); w.b(CONC, su0 - .04, su1 + .04, gy - .3, m, .81, 1.15, grey(.95), skip="b")
            wall_solid(w, su0, su1, gy - .3, .09, 0, .81, "FLOOR"); wall_solid(w, su0 - .04, su1 + .04, gy - .3, m, .81, 1.15, "FLOOR")
        u = h[1] + .32; w.b(TRIM, u - .09, u + .09, h[3] - .30, h[3] - .05, 0, .12, WHITE, R_STEEL, "b")
        quad(TRIM, [w.p(u - .08, h[3] - .30, .01), w.p(u + .08, h[3] - .30, .01), w.p(u + .08, h[3] - .30, .11), w.p(u - .08, h[3] - .30, .11)], WHITE, R_LAMP, True)
    fire_escape(w, pos)
    for u in (.55, w.L - .55):                         # downspouts
        tube(w.p(u, -.2, .09), w.p(u, 9.4, .09), .055, .055, 6, R_STEEL); w.b(TRIM, u - .16, u + .16, 9.3, 9.62, 0, .22, WHITE, R_STEEL)
    u = pos[2] + 1.55                                  # meter bank by the louvres
    w.b(TRIM, u - .30, u + .30, 1.1, 1.9, .07, .26, WHITE, R_STEEL); tube(w.p(u, 1.9, .16), w.p(u, 4.2, .16), .03, .03, 5, R_STEEL)
    OBJ = "HT_Shell"; attic(w, toothed=False, pattern=False)


def rear_window(w, h, pic):
    window(w, h, [1], 2, fine=False, pic=pic, sky=.5)
    global OBJ
    keep, OBJ = OBJ, "HT_Detail"; m = (h[0] + h[1]) / 2; w.bar((m, h[2] + .07), (m, h[3] - .07), .05, -.215, -.15, R_IRON, IRON, False); OBJ = keep


def fire_escape(w, pos):
    """Steel balconies at the second and third floors, stair between them, drop ladder below, cat ladder to the roof."""
    a, b, out = pos[3] - 1.05, pos[4] + 1.05, 1.05; T = lambda p, q, r=.022, n=4: tube(w.p(*p), w.p(*q), r, r, n, R_IRON)
    for v in (4.30, 6.86):
        w.b(TRIM, a, b, v - .05, v, .08, out, WHITE, R_LOUVER)
        for z in (.55, 1.0): T((a, v + z, out), (b, v + z, out)); [T((x, v + z, .05), (x, v + z, out)) for x in (a, b)]
        n = 5
        for i in range(n + 1): x = a + (b - a) * i / n; T((x, v, out), (x, v + 1.0, out), .018, 3)
        for x in (a + .15, (a + b) / 2, b - .15): T((x, v - .75, .02), (x, v - .05, out - .05), .03)
    u0, u1 = pos[3] + .7, pos[4] - .7; n = 10          # open stair
    for d in (.42, .98):
        q = lambda e: [w.p(u0, 4.30 + e, d), w.p(u1, 6.86 + e, d), w.p(u1, 6.98 + e, d), w.p(u0, 4.42 + e, d)]
        quad(TRIM, q(0), WHITE, R_IRON); quad(TRIM, q(0)[::-1], WHITE, R_IRON)
    for i in range(1, n):
        u = u0 + (u1 - u0) * i / n; v = 4.36 + 2.56 * i / n; w.b(TRIM, u - .12, u + .12, v - .015, v + .015, .42, .98, WHITE, R_IRON, "lr")
    T((u0, 5.25, .98), (u1, 7.80, .98))
    for (x, v0, v1, d) in ((b - .35, 1.95, 5.2, 1.0), (b + .45, 4.30, 11.1, .32)):                     # ladders
        for o in (-.21, .21): T((x + o, v0, d), (x + o, v1, d), .02)
        for v in np.arange(v0 + .2, v1 - .1, .40): T((x - .21, v, d), (x + .21, v, d), .013, 3)
    for v in (5.0, 7.2, 9.3): T((b + .24, v, 0), (b + .24, v, .32)); T((b + .66, v, 0), (b + .66, v, .32))


def build_corner_details():
    for (x, z), (sx, sz) in ((FOOT[8], (1, -1)), (FOOT[13], (-1, -1)), (FOOT[1], (-1, 1)), (FOOT[2], (1, 1))): quoins(x, z, sx, sz)
    global OBJ
    OBJ = "HT_Detail"; w = W_NREC
    a, b = COLS[1] + GAP + .10, COLS[2] - GAP - .10    # marquee sits in the cream-framed spandrel over the first door bay
    panel(w, a, b, LINTEL + .17, SILL2 - .15, 0, .14, R_MARQUEE, R_BRONZE, .035)
    m = (COLS[2] + COLS[3]) / 2; panel(w, m - .33, m + .33, 4.07, 4.39, 0, .06, R_PLAQUE, R_BRONZE, .025)
    for c in (COLS[1], COLS[2], COLS[3]):              # lanterns on the brick either side of each door bay
        for s in (-1, 1):
            if (c, s) != (COLS[1], -1) and (c, s) != (COLS[3], 1): brass_sconce(w, c + s * (GAP - .09), 2.98)
    k = 0
    for w in (W_NE, W_NW):                             # lit poster cases on the wing piers
        for u in (w.L / 2 - 1.66, w.L / 2 + 1.66): panel(w, u - .43, u + .43, 1.50, 2.72, 0, .12, R_POSTER[k], R_BRONZE, .055); k += 1
    for c in COLS[1:4]:                                # small white spots clamped to the shafts, as in the photo
        p = W_NREC.p(c, 3.42, COL_D)
        for s in (-1, 1): q = V(p[0] + s * .50, p[1], p[2] - .1); tube(q, q + V(s * .10, .13, -.05), .03, .055, 5, R_WHITE, cap=True)
    OBJ = "HT_Shell"


def build_interior():
    """Ballroom over lobby behind the Hawthorne glass, and the two corner rooms."""
    global OBJ
    OBJ = "HT_Interior"

    def room(x0, x1, zf, zb, v0, v1, back, tint=1.0):
        y0, y1 = B + v0, B + v1; k = grey(tint)
        quad(INT, [(x1, y0, zb), (x0, y0, zb), (x0, y1, zb), (x1, y1, zb)], k, back, True)
        quad(INT, [(x0, y0, zb), (x0, y0, zf), (x0, y1, zf), (x0, y1, zb)], k, I_PLASTER, True)
        quad(INT, [(x1, y0, zf), (x1, y0, zb), (x1, y1, zb), (x1, y1, zf)], k, I_PLASTER, True)
        quad(INT, [(x0, y0, zb), (x1, y0, zb), (x1, y0, zf), (x0, y0, zf)], k, I_FLOOR, True)
        quad(INT, [(x0, y1, zf), (x1, y1, zf), (x1, y1, zb), (x0, y1, zb)], k, I_CEIL, True)
    for v0, v1, r in ((FL, 4.0, I_LOBBY), (4.52, 8.42, I_HALL)):
        room(-73.35, -54.15, -142.66, -137.2, v0, v1, r)
        room(-76.95, -73.75, -143.72, -139.72, v0, v1, I_BOX[1 if v0 < 1 else 0]); room(-53.7, -49.52, -143.66, -139.72, v0, v1, I_BOX[1 if v0 < 1 else 2])
    # Warm 39th Ave / Chavez side lobby interior behind the east portico doors (x=-49.96, z=-139.6..-132.7)
    y0, y1 = B + FL, B + 4.0
    quad(INT, [(-54.2, y0, -139.2), (-54.2, y0, -133.1), (-54.2, y1, -133.1), (-54.2, y1, -139.2)], grey(1.0), I_LOBBY, True)
    quad(INT, [(-54.2, y0, -133.1), (-50.1, y0, -133.1), (-50.1, y1, -133.1), (-54.2, y1, -133.1)], grey(0.9), I_PLASTER, True)
    quad(INT, [(-50.1, y0, -139.2), (-54.2, y0, -139.2), (-54.2, y1, -139.2), (-50.1, y1, -139.2)], grey(0.9), I_PLASTER, True)
    quad(INT, [(-54.2, y0, -133.1), (-50.1, y0, -133.1), (-50.1, y0, -139.2), (-54.2, y0, -139.2)], grey(0.9), I_FLOOR, True)
    quad(INT, [(-54.2, y1, -139.2), (-50.1, y1, -139.2), (-50.1, y1, -133.1), (-54.2, y1, -133.1)], grey(0.9), I_CEIL, True)
    OBJ = "HT_Detail"
    for u in (-69.0, -63.7, -58.4):                    # ballroom chandeliers
        z = -140.2; tube((u, B + 7.5, z), (u, B + 8.42, z), .015, .015, 3, R_GOLD); lathe(u, z, [(.10, 7.0), (.42, 7.22), (.30, 7.42)], 8, R_LAMP, cap=False); lathe(u, z, [(.45, 7.20), (.47, 7.27)], 8, R_GOLD, cap=False)
    for u in (-66.1, -61.4):                           # lobby pendants over each door
        tube((u, B + 3.2, -141.4), (u, B + 4.0, -141.4), .012, .012, 3, R_GOLD); lathe(u, -141.4, [(.05, 2.9), (.17, 3.02), (.07, 3.2)], 8, R_LAMP, cap=False)
    for x0, x1 in ((-70.5, -67.0), (-60.6, -57.4)):    # ticket counter and bar
        box(TRIM, ((x0 + x1) / 2, FL + .53, -138.9), (x1 - x0, 1.06, .6), WHITE, reg=R_OAK, skip="bs"); box(TRIM, ((x0 + x1) / 2, FL + 1.09, -138.9), (x1 - x0 + .1, .06, .75), WHITE, reg=R_BRONZE, skip="s")
    OBJ = "HT_Shell"


def build_roof():
    """Membrane deck, hipped hall roof with skylight wells, brick stack, plant, antennas and the corner sign."""
    global OBJ
    OBJ = "HT_Roof"
    out = [FOOT[13], FOOT[0], FOOT[1], FOOT[2], FOOT[4], FOOT[7], FOOT[8]]; c = (-63.7, -130.0); s = UV_SCALE[ROOFM]
    for a, b in zip(out, out[1:] + out[:1]):
        t = [(a[0], B + ROOF, a[1]), (b[0], B + ROOF, b[1]), (c[0], B + ROOF, c[1])]
        face(ROOFM, t, [(p[0] * s, -p[2] * s) for p in t], grey(.9))
    x0, x1, z0, z1, v0, v1, h = -73.5, -54.0, -139.8, -123.6, ROOF, ROOF + 1.28, 6.4; zm = (z0 + z1) / 2; y0, y1 = B + v0 + .22, B + v1
    for w in (Wall((x1, z0), (x0, z0)), Wall((x0, z0), (x0, z1)), Wall((x0, z1), (x1, z1)), Wall((x1, z1), (x1, z0))): w.q(TRIM, 0, w.L, v0, v0 + .22, 0, WHITE, R_STEEL)
    E, W = (x1 - h, y1, zm), (x0 + h, y1, zm); ne, nw, se, sw = (x1, y0, z0), (x0, y0, z0), (x1, y0, z1), (x0, y0, z1)
    for t, k in (([ne, nw, W, E], .82), ([sw, se, E, W], .96), ([nw, sw, W], .88), ([se, ne, E], .90)): face(ROOFM, t, [(p[0] * s, -p[2] * s) for p in t], grey(k))
    tube(W, E, .07, .07, 6, R_STEEL)
    slope = (y1 - y0) / (z1 - zm)
    for x in (-66.6, -63.7, -60.8):                    # skylight wells on both slopes
        for sgn in (-1, 1):
            z = zm + sgn * 3.6; v = y1 - B - slope * 3.6; box(TRIM, (x, v + .08, z), (1.7, .50, 1.9), WHITE, skip="bt", reg=R_STEEL)
            p = [(x - .8, v + B + .36, z + .9), (x + .8, v + B + .36, z + .9), (x + .8, v + B + .36, z - .9), (x - .8, v + B + .36, z - .9)]; quad(INT, [(q[0], q[1] - .06, q[2]) for q in p], WHITE, I_GLOW, True)
            OBJ = "HT_Glass"; quad(GLASS, p, (.05, .07, .08, .45)); OBJ = "HT_Roof"
            for o in (-.8, 0, .8): box(TRIM, (x + o, v + .36, z), (.06, .05, 1.9), WHITE, skip="bns", reg=R_IRON)
            for o in (-.92, .92): box(TRIM, (x, v + .36, z + o), (1.7, .05, .07), WHITE, skip="bew", reg=R_IRON)
    x, z = -75.9, -133.4                               # brick stack, the lidar high point
    box(BRICK, (x, (ROOF + TOP - .16) / 2, z), (1.15, TOP - .16 - ROOF, .85), WHITE, skip="bt"); box(TRIM, (x, TOP - .11, z), (1.37, .14, 1.07), WHITE, reg=R_STONE)
    for o in (-.26, .26): lathe(x + o, z, [(.15, TOP - .04), (.13, TOP)], 8, R_BRONZE); solid(x - .6, x + .6, ROOF, TOP, z - .45, z + .45) if o > 0 else None
    for x, z, sx, sz in ((-68.5, -119.6, 2.9, 1.7), (-58.4, -119.6, 2.3, 1.6)):                         # packaged units
        v = ROOF + .16; box(CONC, (x, ROOF + .08, z), (sx + .2, .16, sz + .2), grey(.8), skip="b"); box(TRIM, (x, v + .52, z), (sx, 1.04, sz), WHITE, skip="b", reg=R_STEEL)
        quad(TRIM, [(x - sx / 2 + .1, B + v + .15, z + sz / 2 + .01), (x - .1, B + v + .15, z + sz / 2 + .01), (x - .1, B + v + .9, z + sz / 2 + .01), (x - sx / 2 + .1, B + v + .9, z + sz / 2 + .01)], WHITE, R_LOUVER, True)
        for o in (-.25, .25): lathe(x + o * sx, z, [(.42, v + 1.04), (.42, v + 1.16)], 10, R_STEEL, cap=False); lathe(x + o * sx, z, [(.41, v + 1.13), (.06, v + 1.14)], 10, R_DARK)
        solid(x - sx / 2, x + sx / 2, ROOF, v + 1.16, z - sz / 2, z + sz / 2)
    box(TRIM, (-63.4, ROOF + .42, -119.6), (7.4, .46, .56), WHITE, reg=R_STEEL, skip="bew")           # duct between them
    x, z = -73.6, -119.4; box(BRICK, (x, ROOF + .72, z), (2.2, 1.44, 2.0), WHITE, skip="bt"); box(TRIM, (x, ROOF + 1.48, z), (2.4, .10, 2.2), WHITE, reg=R_STEEL); solid(x - 1.1, x + 1.1, ROOF, ROOF + 1.5, z - 1, z + 1)
    for k in range(6):                                 # stage exhaust penthouse louvres
        a = B + ROOF + .30 + .16 * k; quad(TRIM, [(x - .8, a, z + 1.06), (x + .8, a, z + 1.06), (x + .8, a + .15, z + 1.0), (x - .8, a + .15, z + 1.0)], WHITE, R_STEEL)
    for x, z, r, t in ((-55.6, -121.8, .08, .8), (-71.0, -141.6, .07, .6), (-52.0, -131.0, .09, .9), (-76.4, -124.5, .08, .7)): lathe(x, z, [(r, ROOF), (r, ROOF + t)], 6, R_STEEL); lathe(x, z, [(r * 2, ROOF + t + .03), (.01, ROOF + t + .16)], 6, R_STEEL, cap=False)
    for x, z, yaw in ((-61.0, -142.6, 0.0), (-63.0, -142.5, .25), (-68.2, -142.6, -.2), (-51.0, -130.2, 1.57)):                     # cellular panels seen over the parapet
        tube((x, B + ROOF, z + .15), (x, B + TOP - .02, z + .15), .035, .035, 5, R_STEEL); box(TRIM, (x, TOP - .62, z), (.30, 1.2, .13), WHITE, yaw, reg=R_WHITE)
    w = W_NATT; u0, u1, d = .45, 4.05, -.15             # blue and white sign board on the Chavez corner
    w.b(TRIM, u0, u1, COPING + .04, TOP - .03, d - .12, d, WHITE, R_STEEL, "f"); w.q(TRIM, u0, u1, COPING + .04, TOP - .03, d, WHITE, R_SIGN, True)
    quad(TRIM, [w.p(u1, COPING + .04, d - .12), w.p(u0, COPING + .04, d - .12), w.p(u0, TOP - .03, d - .12), w.p(u1, TOP - .03, d - .12)], grey(.7), R_STEEL)
    OBJ = "HT_Shell"


# ------------------------------------------------------------------------------------------------ entry plaza
PX0, PX1 = -74.35, -53.05                              # fence ends on the wing piers
GATE = (-62.85, -59.95)
LAND_Z = -144.42
RAMP = (-68.35, -73.35)


def slab(mat, x0, x1, z0, z1, v, reg=None, col=WHITE, edges="", drop=.2):
    """Level slab with named edges: n, s, e, w."""
    quad(mat, [(x0, B + v, z1), (x1, B + v, z1), (x1, B + v, z0), (x0, B + v, z0)], col, reg)
    E = {"n": ((x1, z0), (x0, z0)), "s": ((x0, z1), (x1, z1)), "e": ((x1, z1), (x1, z0)), "w": ((x0, z0), (x0, z1))}
    for k in edges:
        w = Wall(*E[k]); w.q(mat, 0, w.L, v - drop, v, 0, mul(col, .85), reg)


def fence(a, b, h=1.12, posts=(True, True), step=.175, v=None):
    """Black wrought-iron pickets through two rails, spear tips above."""
    v = PL if v is None else v; a, b = V(a[0], 0, a[1]), V(b[0], 0, b[1]); L = float(np.linalg.norm(b - a)); n = max(2, round(L / step)); P = lambda t, y: a + (b - a) * t + V(0, B + v + y, 0)
    for y in (.12, h - .16): tube(P(0, y), P(1, y), .021, .021, 4, R_IRON)
    tube(P(0, h - .03), P(1, h - .03), .014, .014, 3, R_IRON)
    for i in range(1, n):
        t = i / n; tube(P(t, .05), P(t, h), .010, .010, 3, R_IRON); tube(P(t, h), P(t, h + .09), .018, 0, 3, R_IRON)
    for t, on in zip((0, 1), posts):
        if on: p = P(t, 0); box(TRIM, (p[0], v + (h + .08) / 2, p[2]), (.065, h + .08, .065), WHITE, skip="b", reg=R_IRON); tube(p + V(0, h + .08, 0), p + V(0, h + .17, 0), .05, 0, 4, R_IRON)
    yaw = math.atan2(-(b - a)[2], (b - a)[0]); m = (a + b) / 2; mark(f"BOX_{len(MARK):03d}", (m[0], v + .6, m[2]), yaw, (L, 1.2, .08))


def build_plaza():
    global OBJ
    OBJ = "HT_Plaza"
    n = 4                                              # plaza sits level, its skirt reaches down to the draped sidewalk
    for i in range(n): slab(CONC, PX0 + (PX1 - PX0) * i / n, PX0 + (PX1 - PX0) * (i + 1) / n, PLAZA_Z, -144.0, PL, edges="n" + ("w" if i == 0 else "") + ("e" if i == n - 1 else ""), drop=.34)
    slab(CONC, FOOT[11][0], FOOT[10][0], -144.0, -142.95, PL)
    solid(PX0, PX1, PL - .6, PL, PLAZA_Z, -144.0, "FLOOR"); solid(FOOT[12][0], FOOT[9][0], PL - .6, PL, -144.0, -142.95, "FLOOR")
    r = (FL - PL) / 2
    for i in (1, 2):                                   # landing flush with the pedestals, one tread below it
        a, b = nx(COLS[i + 1] - .53), nx(COLS[i] + .53)
        slab(CONC, a, b, LAND_Z, -142.72, FL - .005, edges="n", drop=r); slab(CONC, a, b, LAND_Z - .34, LAND_Z, FL - r, edges="new", drop=r)
        for q in (a, b): w = Wall((q, LAND_Z), (q, -142.95)) if q == a else Wall((q, -142.95), (q, LAND_Z)); w.q(CONC, 0, w.L, PL, FL - .005, 0, grey(.85))
        solid(a, b, PL - .2, FL - .005, LAND_Z, -142.72, "FLOOR"); solid(a, b, PL - .2, FL - r, LAND_Z - .34, LAND_Z, "FLOOR")
    # ADA ramp west of the 3862 doors: brick pavers, concrete kerbs, steel rails
    a = nx(COLS[3] - .53); zn, zs = -145.55, LAND_Z - .03; x0, x1 = a, a - 4.55; f = FL - .005
    slab(CONC, a - .01, a + 1.15, zn, LAND_Z, f, edges="ne", drop=FL - PL)
    solid(a, a + 1.15, PL - .2, f, zn, LAND_Z, "FLOOR")
    P = lambda x, v, z: (x, B + v, z)
    for i in range(3):
        u0, u1 = i / 3, (i + 1) / 3; xa, xb = x0 + (x1 - x0) * u0, x0 + (x1 - x0) * u1; va, vb = f + (PL + .006 - f) * u0, f + (PL + .006 - f) * u1
        quad(TRIM, [P(xb, vb, zs), P(xa, va, zs), P(xa, va, zn), P(xb, vb, zn)], WHITE, R_PAVER)
    for z0, z1 in ((zn - .12, zn), (zs, zs + .06)):
        quad(CONC, [P(x1, PL + .07, z1), P(x0, f + .07, z1), P(x0, f + .07, z0), P(x1, PL + .07, z0)], WHITE); quad(CONC, [P(x0, PL - .1, z0), P(x1, PL - .1, z0), P(x1, PL + .07, z0), P(x0, f + .07, z0)], grey(.85))
        quad(CONC, [P(x1, PL - .1, z1), P(x0, PL - .1, z1), P(x0, f + .07, z1), P(x1, PL + .07, z1)], grey(.85)); quad(CONC, [P(x1, PL - .1, z0), P(x1, PL - .1, z1), P(x1, PL + .07, z1), P(x1, PL + .07, z0)], grey(.85))
    L = math.hypot(x1 - x0, f - PL); t = math.atan2(f - PL, x0 - x1); c, s = math.cos(t), math.sin(t); R = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])
    m = V((x0 + x1) / 2, (f + PL) / 2, (zn + zs) / 2) - R @ V(0, .125, 0); mark(f"FLOOR_RAMP_{len(MARK):03d}", m, 0, (L + .06, .25, zs - zn), R)
    for h in (.50, .92):
        tube(P(x0 + 1.1, f + h, zn - .06), P(x0, f + h, zn - .06), .024, .024, 6, R_STEEL); tube(P(x0, f + h, zn - .06), P(x1 - .3, PL + h, zn - .06), .024, .024, 6, R_STEEL)
    for u in (-.24, 0, .33, .66, 1.0): x = x0 + (x1 - x0) * u; v = f + (PL - f) * max(u, 0); tube(P(x, v - .05, zn - .06), P(x, v + .92, zn - .06), .024, .024, 6, R_STEEL)
    mark(f"BOX_{len(MARK):03d}", ((x0 + x1) / 2, (f + PL) / 2 + .46, zn - .06), 0, (L, .92, .06), R)
    # fence and the gate, standing open inward as in the photo
    z = PLAZA_Z + .06; fence((PX1, z), (GATE[1], z)); fence((GATE[0], z), (PX0, z)); fence((PX1, -144.06), (PX1, z), posts=(False, False)); fence((PX0, z), (PX0, -144.06), posts=(False, False))
    g = (GATE[1] - GATE[0]) / 2 - .05
    for x, yaw in ((GATE[1], 1.38), (GATE[0], 1.76)): fence((x, z + .05), (x + g * math.cos(yaw), z + .05 + g * math.sin(yaw)), 1.06, (False, True), .175, PL + .03)
    # gate threshold: the plaza kerb stands ~0.24 m over the raw DEM here, so a SILL eases it down to grade (+Z local = north)
    mark(f"SILL_{len(MARK):03d}", ((GATE[0] + GATE[1]) / 2, PL, PLAZA_Z), math.pi, (GATE[1] - GATE[0], 1, 1))
    OBJ = "HT_Shell"


def colliders():
    """Layer-2 solids. The building is not walk-in, so the shell is closed behind the recesses."""
    x = {k: FOOT[k][0] for k in range(14)}; lo = BASE
    # main mass, with the 39th Ave door reveal left open down to the leaf plane so the landing reaches the doors
    w = W_NB; c = w.L / 2; dz0, dz1 = w.p(c + 2.05, 0, 0)[2], w.p(c - 2.05, 0, 0)[2]; xl = w.p(c, 0, -.12)[0]
    solid(-78.17, xl, lo, ROOF, -142.99, -116.17)
    solid(xl, -49.95, lo, ROOF, -142.99, dz0); solid(xl, -49.95, lo, ROOF, dz1, -116.17); solid(xl, -49.95, LINTEL, ROOF, dz0, dz1)
    solid(-49.95, -49.31, lo, ROOF, -132.74, -116.10); solid(-49.95, -49.25, lo, ROOF, -142.99, -139.60)     # Chavez front, corner return
    solid(x[9], -49.20, lo, ROOF, -144.00, -142.99); solid(-78.04, x[12], lo, ROOF, -144.00, -142.99)        # wing piers
    solid(x[12], x[9], ARCH0, ROOF, -144.02, -142.99); solid(-49.95, -49.30, ARCH0, ROOF, -139.60, -132.74)  # entablatures over the columns
    solid(-78.04, -49.20, ROOF, COPING, -144.02, -143.68); solid(-78.21, -49.37, ROOF, COPING, -116.46, -116.12)   # parapets
    solid(-78.21, -77.83, ROOF, COPING, -143.68, -116.46); solid(-49.66, -49.28, ROOF, COPING, -143.68, -116.46)
    for c in COLS: p = W_NREC.p(c, 0, COL_D); solid(p[0] - .5, p[0] + .5, PL - .2, 1.59, p[2] - .5, p[2] + .5); solid(p[0] - .42, p[0] + .42, 1.59, ARCH0, p[2] - .42, p[2] + .42)
    for u in (.60, W_NB.L - .60): p = W_NB.p(u, 0, .22); solid(p[0] - .41, p[0] + .41, PL - .3, ARCH0, p[2] - .41, p[2] + .41)


def build():
    BUCKETS.clear(); MARK.clear()
    colliders(); build_hawthorne(); build_chavez(); build_west_and_rear(); build_corner_details(); build_interior(); build_roof(); build_plaza()


# ------------------------------------------------------------------------------------------------ texture tools (NumPy only)
def spectral(n, beta=1.8, lo=1, hi=None, seed=0):
    """Tileable 1/f noise, 0..1."""
    g = np.random.default_rng(seed)
    f = np.hypot(*np.meshgrid(np.fft.fftfreq(n) * n, np.fft.fftfreq(n) * n))
    amp = np.where((f >= lo) & (f <= (hi or n)), 1.0 / np.maximum(f, 1) ** beta, 0)
    a = np.fft.ifft2(amp * np.exp(2j * np.pi * g.random((n, n)))).real
    a = (a - a.mean()) / (a.std() + 1e-9)
    return np.clip(a * 0.18 + 0.5, 0, 1)


def normal_from(h, k):
    dx, dy = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * k, (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * k
    n = np.dstack([-dx, dy, np.ones_like(h)])           # image rows run down, green points up
    return n / np.linalg.norm(n, axis=2, keepdims=True) * 0.5 + 0.5


def write_png(path, a):
    a = (np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8)
    h, w, c = a.shape
    raw = np.zeros((h, w * c + 1), np.uint8)
    raw[:, 1:] = a.reshape(h, -1)
    raw[1:, 1:] -= a[:-1].reshape(h - 1, -1)            # "up" filter keeps the files small
    raw[1:, 0] = 2
    ch = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + ch(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, {3: 2, 4: 6}[c], 0, 0, 0))
                     + ch(b"IDAT", zlib.compress(raw.tobytes(), 7)) + ch(b"IEND", b""))


def step(x, a, b):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def rgb(*c):
    return np.array(c, float) / 255.0


def over(img, mask, col):
    img[:] = img * (1 - mask[..., None]) + np.asarray(col, float) * mask[..., None]


class TTF:
    """Just enough TrueType to draw sign lettering: cmap 4, simple and compound glyf outlines."""
    def __init__(s, path):
        s.d = d = Path(path).read_bytes(); U = lambda f, o: struct.unpack_from(">" + f, d, o); s.U = U
        t = {d[12 + 16 * i:16 + 16 * i].decode("latin1"): U("II", 12 + 16 * i + 8) for i in range(U("H", 4)[0])}
        s.glyf, s.hmtx = t["glyf"][0], t["hmtx"][0]; s.em = U("H", t["head"][0] + 18)[0]; long = U("h", t["head"][0] + 50)[0]
        n = U("H", t["maxp"][0] + 4)[0]; s.nh = U("H", t["hhea"][0] + 34)[0]
        s.loca = U(f"{n + 1}I", t["loca"][0]) if long else [2 * v for v in U(f"{n + 1}H", t["loca"][0])]
        c = t["cmap"][0]; s.map = {}
        for i in range(U("H", c + 2)[0]):
            pid, eid, off = U("HHI", c + 4 + 8 * i); o = c + off
            if (pid, eid) == (3, 1) and U("H", o)[0] == 4:
                k = U("H", o + 6)[0] // 2; end = U(f"{k}H", o + 14); st = U(f"{k}H", o + 16 + 2 * k); de = U(f"{k}h", o + 16 + 4 * k); ro = o + 16 + 6 * k; ra = U(f"{k}H", ro)
                for j in range(k):
                    for ch in range(st[j], min(end[j], 0x2122) + 1):
                        g = ch + de[j] if ra[j] == 0 else U("H", ro + 2 * j + ra[j] + 2 * (ch - st[j]))[0]
                        s.map[ch] = (g if ra[j] == 0 or g == 0 else g + de[j]) & 0xFFFF

    def outline(s, g):
        o, e = s.glyf + s.loca[g], s.glyf + s.loca[g + 1]; U, d = s.U, s.d
        if o == e: return []
        nc = U("h", o)[0]; o += 10
        if nc < 0:
            out = []
            while True:
                fl, gi = U("HH", o); o += 4; x, y = U("hh", o) if fl & 1 else U("bb", o); o += 4 if fl & 1 else 2
                o += 2 if fl & 8 else 4 if fl & 64 else 8 if fl & 128 else 0
                out += [c + (V(x, y) if fl & 2 else 0) for c in s.outline(gi)]
                if not fl & 32: return out
        ends = U(f"{nc}H", o); o += 2 * nc; o += 2 + U("H", o)[0]; n = ends[-1] + 1; fl = []
        while len(fl) < n:
            f = d[o]; o += 1; fl.append(f)
            if f & 8: fl += [f] * d[o]; o += 1
        xy = []
        for sh, same in ((2, 16), (4, 32)):
            v, a = 0, []
            for f in fl:
                if f & sh: v += d[o] if f & same else -d[o]; o += 1
                elif not f & same: v += U("h", o)[0]; o += 2
                a.append(v)
            xy.append(a)
        P = np.array(xy, float).T; out, b = [], 0
        for e in ends:
            pts = [(P[i], fl[i] & 1) for i in range(b, e + 1)]; b = e + 1; full = []
            for i, (p, on) in enumerate(pts):
                q, qn = pts[(i + 1) % len(pts)]; full.append((p, on))
                if not on and not qn: full.append(((p + q) / 2, 1))
            k = next((i for i, p in enumerate(full) if p[1]), 0); full = full[k:] + full[:k]; poly, i = [], 0
            while i < len(full):
                p = full[i][0]; poly.append(p)
                if i + 1 < len(full) and not full[i + 1][1]:
                    c, q = full[i + 1][0], full[(i + 2) % len(full)][0]; poly += [(1 - t) ** 2 * p + 2 * t * (1 - t) * c + t * t * q for t in (.2, .4, .6, .8)]; i += 2
                else: i += 1
            out.append(np.array(poly))
        return out

    def text(s, body, track=0.0):
        x, out = 0.0, []
        for ch in body:
            g = s.map.get(ord(ch), 0); out += [c + V(x, 0) for c in s.outline(g)]; x += s.U("H", s.hmtx + 4 * min(g, s.nh - 1))[0] + track * s.em
        return out


_FONT = {}


def text_mask(shape, body, cx, cy, width, height=None, font="Arial Bold", track=0.0, ss=4):
    """Anti-aliased lettering centred on a pixel, shrunk to fit width and height. Even-odd scanline fill."""
    f = _FONT.setdefault(font, TTF(FONTS / f"{font}.ttf")); cs = f.text(body, track); P = np.concatenate(cs); lo, hi = P.min(0), P.max(0)
    k = width / (hi[0] - lo[0]); k = min(k, height / (hi[1] - lo[1])) if height else k
    W, Hh = int((hi[0] - lo[0]) * k) + 3, int((hi[1] - lo[1]) * k) + 3; t = np.zeros((Hh * ss, W * ss + 1), np.uint8)
    for c in cs:
        p = np.c_[(c[:, 0] - lo[0]) * k + 1, (hi[1] - c[:, 1]) * k + 1] * ss
        for a, b in zip(p, np.roll(p, -1, 0)):
            if a[1] == b[1]: continue
            y0, y1 = sorted((a[1], b[1])); r = np.arange(max(0, math.ceil(y0 - .5)), min(len(t), math.ceil(y1 - .5)))
            if len(r): np.bitwise_xor.at(t, (r, np.clip(np.ceil(a[0] + (r + .5 - a[1]) * (b[0] - a[0]) / (b[1] - a[1]) - .5), 0, W * ss).astype(int)), 1)
    m = np.bitwise_xor.accumulate(t, 1)[:, :-1].reshape(Hh, ss, W, ss).mean((1, 3)); out = np.zeros(shape)
    x0, y0 = int(round(cx - W / 2)), int(round(cy - Hh / 2)); a, b = max(0, y0), max(0, x0); e, g = min(shape[0], y0 + Hh), min(shape[1], x0 + W)
    out[a:e, b:g] = m[a - y0:e - y0, b - x0:g - x0]
    return out


def rect(S, x0, y0, x1, y1, soft=1.0):
    y, x = np.mgrid[0:S[0], 0:S[1]] + .5
    return np.clip(np.minimum(np.minimum(x - x0, x1 - x), np.minimum(y - y0, y1 - y)) / soft + .5, 0, 1)


def disc(S, cx, cy, r, r_in=0.0):
    y, x = np.mgrid[0:S[0], 0:S[1]] + .5; d = np.hypot(x - cx, y - cy)
    return np.clip(r - d + .5, 0, 1) * np.clip(d - r_in + .5, 0, 1)


def glow(S, cx, cy, r):
    y, x = np.mgrid[0:S[0], 0:S[1]] + .5
    return np.exp(-((x - cx) ** 2 + (y - cy) ** 2) / (2 * r * r))


# ------------------------------------------------------------------------------------------------ clinker brick
PALETTE = np.array([(88, 58, 54), (104, 62, 53), (74, 56, 58), (120, 70, 57), (66, 54, 60), (94, 70, 66), (134, 84, 66), (58, 48, 50), (110, 78, 70)]) / 255.0
WEIGHT = np.array([.20, .17, .15, .12, .11, .10, .05, .06, .04])


def brick_field(H, W, rows, cols, seed, cream=None):
    """Mottled 1919 clinker brick in running bond. Returns colour, height and roughness; tiles both ways for even rows."""
    g = np.random.default_rng(seed); n = max(H, W); noise = lambda *a: spectral(n, *a)[:H, :W]
    fine, mid, burn = noise(.55, 50, None, seed + 1), noise(1.3, 6, 300, seed + 2), noise(1.5, 10, 120, seed + 3)
    y, x = np.mgrid[0:H, 0:W] + .5; r = np.minimum((y / H * rows).astype(int), rows - 1); fy = y / H * rows - r
    xs = (x / W * cols + .5 * (r % 2)) % cols; c = np.minimum(xs.astype(int), cols - 1); fx = xs - c
    lx, ly = .2133, .0711; ex, ey = np.minimum(fx, 1 - fx) * lx, np.minimum(fy, 1 - fy) * ly
    wob = (mid - .5) * .004 + (fine - .5) * .002; e = np.minimum(ex, ey) - .0048 + wob; m = step(e, 0, .0022)
    pick = g.choice(len(PALETTE), (rows, cols), p=WEIGHT / WEIGHT.sum()); tone = g.normal(1.0, .11, (rows, cols)); tilt = g.normal(0, 1, (rows, cols, 2)); lift = g.random((rows, cols))
    col = PALETTE[pick][r, c] * tone[r, c][..., None]
    col = col * (1 + .55 * (mid - .5) + .22 * (fine - .5))[..., None]
    scorch = step(burn, .55, .72)[..., None] * .55; col = col * (1 - scorch) + rgb(44, 38, 44) * scorch               # over-fired purple-black patches
    if cream is not None:                              # half-brick pattern cells
        hb = np.floor(x / W * cols * 2).astype(int); q = cream(hb, r); col = np.where(q[..., None], rgb(206, 192, 160) * (.86 + .30 * (mid - .5) + .2 * (fine - .5) + .10 * tone[r, c])[..., None], col)
        hx = (x / W * cols * 2) % 1; split = np.minimum(hx, 1 - hx) * lx / 2; m = np.where(q, np.minimum(m, step(split - .0045 + wob, 0, .0022)), m)
    mortar = rgb(92, 84, 78) * (.84 + .5 * (fine - .5) + .5 * (mid - .5))[..., None]; col = mortar * (1 - m[..., None]) + col * m[..., None]
    crown = step(e, 0, .010) * .25; h = m * (.55 + crown + .10 * lift[r, c] + .05 * (tilt[r, c, 0] * (fx - .5) + tilt[r, c, 1] * (fy - .5))) + .22 * (mid - .5) * m + .10 * (fine - .5)
    return col, h, .90 - .16 * m + .12 * (burn - .5) - .10 * scorch[..., 0]


def orm3(rough, metal=0.0, ao=None):
    r = np.clip(rough, 0, 1)
    return np.dstack([np.ones_like(r) if ao is None else np.clip(ao, 0, 1), r, np.broadcast_to(metal, r.shape)])


def tex_brick():
    col, h, r = brick_field(TEX, TEX, 36, 12, 101)
    big = spectral(TEX, 2.0, 1, 6, 109); col *= (1 + .16 * (big - .5))[..., None]
    return col, normal_from(h, 5.5), orm3(r, 0.0, .70 + .30 * step(h, .1, .5))


def tex_concrete():
    n = TEX; fine, mid, big = spectral(n, .5, 80, None, 11), spectral(n, 1.5, 3, None, 12), spectral(n, 2.0, 1, 6, 13)
    a = .58 + .09 * (fine - .5) + .16 * (mid - .5) + .10 * (big - .5); y, x = np.mgrid[0:n, 0:n]; q = n // 2
    g = np.clip(1 - (np.minimum(np.minimum(x % q, q - 1 - x % q), np.minimum(y % q, q - 1 - y % q)) - 3) / 3, 0, 1)
    ridge = np.abs(spectral(n, 1.7, 2, 300, 14) - .5); crack = np.clip(1 - ridge / .0022, 0, 1) * step(spectral(n, 1.8, 1, 8, 15), .56, .66)
    spots = step(spectral(n, 1.2, 12, 110, 16), .80, .86); a = a * (1 - .45 * g) * (1 - .5 * crack) * (1 - .22 * spots)
    return np.dstack([a * 1.02, a, a * .95]), normal_from(fine * .35 + mid * .4 - g * .9 - crack * .6, 2.4), orm3(.88 - .08 * fine)


def tex_roof():
    n = TEX; fine, mid = spectral(n, .8, 60, None, 41), spectral(n, 1.7, 1, None, 42); y, x = np.mgrid[0:n, 0:n]
    seam = np.clip(1 - np.abs(x % 256 - 128) / 3.0, 0, 1); lap = np.clip(1 - np.abs(y % 1024 - 512) / 3.0, 0, 1); dirt = step(mid, .50, .80); pond = step(spectral(n, 1.9, 1, 9, 43), .62, .74)
    a = .47 + .06 * (fine - .5) - .10 * dirt - .10 * np.maximum(seam, lap) - .07 * pond
    a += .05 * np.clip(1 - np.abs(x % 256 - 140) / 7.0, 0, 1)
    return np.dstack([a * 1.0, a * 1.0, a * .99]), normal_from(seam * .5 + lap * .5 + mid * .3 + fine * .2, 2.6), orm3(.80 - .22 * pond)


# ------------------------------------------------------------------------------------------------ trim atlas
def tex_atlas():
    n = TEX; C = np.full((n, n, 3), .30); Hh = np.zeros((n, n)); R = np.full((n, n), .7); M = np.zeros((n, n)); E = np.zeros((n, n, 3))

    def put(reg, col, h=None, rough=.7, metal=0.0, em=None):
        s = reg.px(); C[s] = col
        if h is not None: Hh[s] = h
        R[s] = rough; M[s] = metal
        if em is not None: E[s] = em
    S = (512, 512); fine, mid = spectral(512, .6, 30, None, 201), spectral(512, 1.5, 2, None, 202); q = lambda a: a[:256, :256]; y, x = np.mgrid[0:512, 0:512] + .5
    streak = np.tile(spectral(512, 1.1, 3, 120, 203)[:1], (512, 1))                                   # rain runs down painted shafts
    a = .90 + .05 * (fine - .5) + .05 * (mid - .5) - .07 * step(streak, .60, .85) * (y / 512); chip = step(spectral(512, 1.3, 8, 90, 204), .955, .985)
    put(R_WHITE, np.dstack([a, a * .992, a * .965]) * (1 - .25 * chip[..., None]), fine * .10 - chip * .2, .42 + .15 * (mid - .5))
    a = .70 + .12 * (fine - .5) + .18 * (mid - .5); pit = step(spectral(512, .9, 20, 200, 205), .80, .88); put(R_STONE, np.dstack([a * 1.02, a * .965, a * .86]) * (1 - .22 * pit[..., None]), fine * .35 - pit * .5 + mid * .2, .84)
    warp = (spectral(512, 1.9, 1, 12, 206) - .5) * 70; gx = (x + warp) / 512; grain = np.zeros(S)     # oak: vertical grain, cathedral figure, open pores
    for f, k in ((9, .5), (23, .3), (61, .2)): grain += k * np.sin(2 * np.pi * f * gx + 2.5 * np.sin(y / 190 + f))
    pores = np.tile(np.random.default_rng(207).random((32, 512)), (1, 1)).repeat(16, 0) > .93; t = np.clip(.5 + .26 * grain + .25 * (mid - .5), 0, 1)[..., None]
    o = rgb(112, 68, 36) * (1 - t) + rgb(176, 120, 70) * t; put(R_OAK, o * (1 - .22 * pores[..., None]), .25 * grain * .3 - .25 * pores, .46 + .1 * (mid - .5))
    k = .105 + .03 * (q(fine) - .5) + .04 * (q(mid) - .5); put(R_IRON, np.dstack([k, k * 1.03, k * 1.08]), q(fine) * .12, .44 + .2 * (q(mid) - .5), .25)
    k = (1 + .18 * (q(mid) - .5) + .08 * (q(fine) - .5))[..., None]; put(R_GOLD, rgb(214, 166, 78) * k, q(fine) * .05, .30 + .2 * (q(mid) - .5), .90)
    v = step(q(mid), .52, .70)[..., None]; put(R_BRONZE, (rgb(98, 74, 50) * (1 - .5 * v) + rgb(74, 104, 90) * .5 * v) * k, q(fine) * .15, .48, .70)
    k = .62 + .08 * (q(fine) - .5) + .10 * (q(mid) - .5); put(R_STEEL, np.dstack([k, k * 1.01, k * 1.02]), q(fine) * .06, .46 + .2 * (q(mid) - .5), .60)
    # attic band: cream lozenges in the dark brick
    loz = lambda hb, r: (np.abs((hb % 8) - 4) == np.abs(r - 4)) | ((r == 4) & (hb % 8 == 4)) | (r == 0) & (hb % 8 == 0)
    c, h, r = brick_field(R_DIAPER.h, R_DIAPER.w, 9, 32, 211, loz); put(R_DIAPER, c, h, r)
    w, hh = R_CREAM.w, R_CREAM.h; yy, xx = np.mgrid[0:hh, 0:w] + .5; cw = w / 51; i = (xx / cw).astype(int); e = np.minimum(np.minimum(xx % cw, cw - xx % cw), np.minimum(yy, hh - yy)); m = step(e, 1.5, 4.5)
    tone = (.90 + .22 * np.random.default_rng(212).random(52))[i]; nz = spectral(n, 1.0, 20, None, 213)[:hh, :w]; put(R_CREAM, rgb(86, 78, 70) * (1 - m[..., None]) + rgb(212, 198, 166) * (tone * (1 + .35 * (nz - .5)))[..., None] * m[..., None], m * .7 + nz * .2, .80)
    k = .085 + .02 * (q(mid)[:248] - .5); put(R_TYMP, np.dstack([k * .85, k * .95, k * 1.25]), q(fine)[:248] * .08, .55)
    for reg, col in ((R_LAMP, rgb(255, 196, 112)), (R_LAMPW, rgb(255, 244, 224))): put(reg, np.broadcast_to(col, (128, 128, 3)), None, .35, 0, np.broadcast_to(col, (128, 128, 3)))
    # marquee letterboard with a bulb border
    s = (R_MARQUEE.h, R_MARQUEE.w); W, Hm = s[1], s[0]; c = np.broadcast_to(rgb(236, 220, 184), (*s, 3)).copy(); c *= (.90 + .12 * glow(s, W / 2, Hm / 2, 330))[..., None]
    over(c, 1 - rect(s, 20, 20, W - 20, Hm - 20), rgb(70, 16, 18)); over(c, rect(s, 30, 148, W - 30, Hm - 28), rgb(26, 22, 24)); over(c, rect(s, 30, 143, W - 30, 148), rgb(196, 148, 66))
    over(c, text_mask(s, "HAWTHORNE THEATRE", W / 2, 88, W - 110, 84, "Georgia Bold", .02), rgb(150, 20, 26)); over(c, text_mask(s, "TONIGHT: LIVE MUSIC \u2014 ALL AGES", W / 2, 185, W - 130, 38, "Arial Bold", .05), rgb(255, 226, 168))
    em = c * .92; over(em, 1 - rect(s, 20, 20, W - 20, Hm - 20), rgb(26, 5, 6))
    for bx, by in [(x, y) for x in np.linspace(12, W - 12, 42) for y in (11, Hm - 11)] + [(x, y) for y in np.linspace(11, Hm - 11, 11)[1:-1] for x in (12, W - 12)]:
        x0, y0 = max(0, int(bx) - 9), max(0, int(by) - 9); sl = (slice(y0, y0 + 19), slice(x0, x0 + 19)); d = disc(em[sl].shape[:2], bx - x0, by - y0, 5.5)
        for im in (c, em): v = im[sl]; over(v, d, rgb(255, 232, 180))
    put(R_MARQUEE, c, None, .38, 0, em)
    s = (R_PLAQUE.h, R_PLAQUE.w); c = np.broadcast_to(rgb(44, 34, 28), (*s, 3)) * (1 + .5 * (q(mid)[:124] - .5))[..., None]; tm = np.maximum(text_mask(s, "3862", 128, 62, 176, 62, "Georgia Bold", .08), rect(s, 8, 8, 248, 116) - rect(s, 13, 13, 243, 111)); over(c, tm, rgb(216, 172, 92)); put(R_PLAQUE, c, tm * .7, .40, .75)
    yy, xx = np.mgrid[0:248, 0:256] + .5; f = (yy % 15.5) / 15.5; k = .34 + .34 * f - .28 * (f > .86); put(R_LOUVER, np.dstack([k, k * 1.01, k * 1.02]), f * .9, .50, .55)
    posters(put)
    s = (R_SIGN.h, R_SIGN.w); c = np.broadcast_to(rgb(232, 236, 240), (*s, 3)).copy(); over(c, rect(s, -5, -5, 262, 92), rgb(28, 84, 168)); over(c, rect(s, -5, 88, 262, 93), rgb(160, 196, 226)); put(R_SIGN, c * (1 + .10 * (fine[:160, :256] - .5))[..., None], None, .40)
    s = (R_STEELDOOR.h, R_STEELDOOR.w); k = np.broadcast_to(rgb(70, 78, 80), (*s, 3)) * (1 + .22 * (mid[:384, :256] - .5))[..., None]; fr = rect(s, 10, 8, 246, 384) ; over(k, 1 - fr, rgb(38, 42, 44)); over(k, rect(s, 14, 320, 242, 378), rgb(120, 124, 126)); rust = step(mid[100:484, 100:356], .70, .84) * step(np.mgrid[0:384, 0:256][0], 230, 380); over(k, rust * .6, rgb(112, 62, 34)); put(R_STEELDOOR, k, fr * .5, .52, .35)
    s = (R_FLYER.h, R_FLYER.w); c = np.full((*s, 3), .92); over(c, text_mask(s, "TONIGHT", 64, 24, 104, 20), rgb(20, 20, 20)); over(c, rect(s, 10, 42, 118, 92), rgb(196, 62, 84))
    for i in range(5): over(c, rect(s, 12, 102 + 10 * i, 116 - 13 * (i % 3), 106 + 10 * i), rgb(90, 90, 92))
    put(R_FLYER, c, None, .8)
    c, h, r = brick_field(R_PAVER.h, R_PAVER.w, 14, 9, 221); put(R_PAVER, c * 1.35 + .05, h * .7, r)
    put(R_DARK, np.broadcast_to(rgb(16, 15, 15), (256, 256, 3)), None, .9)
    carve(put, mid, fine)
    return C, normal_from(Hh, 4.5), orm3(R, M), E


def carve(put, mid, fine):
    """Carved oak rosette with leaf scrolls, height-mapped."""
    n = R_CARVE.w; y, x = (np.mgrid[0:n, 0:n] + .5) / n * 2 - 1; r, t = np.hypot(x, y), np.arctan2(y, x); S = (n, n)
    petal = np.clip((.52 + .16 * np.cos(8 * t)) - r, 0, .25) * 4 * (.7 + .3 * np.abs(np.cos(8 * t))); h = np.maximum(petal * (r > .14), np.sqrt(np.clip(.15 ** 2 - r ** 2, 0, 1)) * 7)
    h = np.maximum(h, np.exp(-((r - .72) / .045) ** 2) * .9); beads = np.exp(-((r - .84) / .03) ** 2) * (np.cos(32 * t) > 0) * .7; h = np.maximum(h, beads)
    for sx in (-1, 1):
        for sy in (-1, 1): d = np.hypot(x - sx * .82, y - sy * .82); h = np.maximum(h, np.clip(.20 - d, 0, .1) * 9 * (.7 + .3 * np.cos(d * 70)))
    h = np.maximum(h, 1.0 * (np.maximum(np.abs(x), np.abs(y)) > .94)); h = h / h.max(); nz = (.5 + .5 * mid[:n, :n])[..., None]
    put(R_CARVE, (rgb(92, 54, 28) * (1 - h[..., None]) + rgb(172, 116, 66) * h[..., None]) * (.72 + .4 * nz), h * 2.2 + fine[:n, :n] * .1, .48)


def posters(put):
    """Four back-lit gig posters, all invented artwork."""
    s = (640, 448); y, x = np.mgrid[0:640, 0:448] + .5; T = lambda c, b, cy, w, h, col, f="Impact", k=.02: over(c, text_mask(s, b, 224, cy, w, h, f, k), rgb(*col)); th = np.arctan2(y - 320, x - 224); r = np.hypot(x - 224, y - 320); out = []
    c = np.broadcast_to(rgb(226, 190, 120), (*s, 3)).copy(); over(c, (np.sin(th * 18) > 0) * 1.0, rgb(206, 74, 44)); over(c, disc(s, 224, 330, 128), rgb(24, 20, 26)); over(c, (disc(s, 224, 330, 122) * (np.sin(np.hypot(x - 224, y - 330) * 1.1) > .2)) * .35, rgb(120, 110, 116)); over(c, disc(s, 224, 330, 42), rgb(238, 212, 150)); over(c, disc(s, 224, 330, 7), rgb(24, 20, 26))
    over(c, rect(s, 0, 0, 448, 132) + rect(s, 0, 516, 448, 640), rgb(24, 20, 26)); T(c, "TONIGHT", 70, 380, 84, (246, 214, 140)); T(c, "LIVE MUSIC", 562, 380, 58, (246, 214, 140)); T(c, "ALL AGES", 614, 200, 26, (226, 96, 60), "Arial Bold"); out.append(c)
    f = y / 640; c = rgb(24, 22, 62) * (1 - f[..., None]) + rgb(150, 40, 104) * f[..., None]; over(c, disc(s, 224, 300, 118), rgb(250, 182, 90))
    for i in range(7): v = 300 + 20 * i; over(c, rect(s, 90, v, 358, v + 3 + i * 1.6), rgb(96, 34, 92))
    for i in range(4): v = 424 + 34 * i + 26 * np.abs(((x + 47 * i * 3) % (190 - 20 * i)) / (190 - 20 * i) - .5) * -2 + 20; over(c, np.clip(y - v, 0, 1), rgb(54 - 11 * i, 24 - 4 * i, 74 - 14 * i))
    T(c, "HAWTHORNE", 74, 392, 58, (255, 236, 206), "Georgia Bold"); T(c, "BALLROOM NIGHTS", 128, 350, 28, (250, 182, 90), "Arial Bold", .06); T(c, "DOORS 7 PM", 574, 300, 44, (255, 236, 206)); out.append(c)
    c = np.broadcast_to(rgb(20, 84, 88), (*s, 3)).copy(); rr = np.hypot(x - 224, y - 300)
    for k, (R0, p, col) in enumerate(((176, 12, (232, 150, 60)), (140, 10, (238, 226, 190)), (102, 8, (196, 52, 60)), (62, 6, (248, 206, 96)))): over(c, np.clip(R0 * (.84 + .16 * np.cos(p * np.arctan2(y - 300, x - 224) + k)) - rr, 0, 1), rgb(*col))
    over(c, disc(s, 224, 300, 22), rgb(20, 84, 88)); T(c, "ALL AGES", 66, 372, 70, (238, 226, 190)); T(c, "LIVE ON THE BOULEVARD", 530, 390, 34, (238, 226, 190), "Arial Bold"); T(c, "EVERY FRIDAY", 584, 320, 44, (248, 206, 96)); out.append(c)
    c = np.broadcast_to(rgb(238, 230, 212), (*s, 3)).copy(); over(c, np.clip((rect(s, 30, 168, 418, 470)), 0, 1), rgb(26, 26, 30))
    for i in range(16): h = 40 + 220 * abs(math.sin(i * 1.7) * math.cos(i * .6)); over(c, rect(s, 44 + 23 * i, 452 - h, 60 + 23 * i, 452), rgb(226, 60, 50) if i % 3 else rgb(244, 190, 80))
    T(c, "LOUD", 88, 388, 118, (196, 34, 34)); T(c, "LOCAL BANDS", 526, 388, 64, (26, 26, 30)); T(c, "3862 SE HAWTHORNE BLVD", 596, 380, 26, (26, 26, 30), "Arial Bold"); out.append(c)
    for reg, c in zip(R_POSTER, out):
        fade = .80 + .20 * glow(s, 224, 320, 300); put(reg, c * .9, None, .30, 0, c * fade[..., None] * .62)


# ------------------------------------------------------------------------------------------------ interiors
def tex_interior():
    n = TEX; C = np.zeros((n, n, 3)); noise = lambda s, *a: spectral(n, *a)[:s[0], :s[1]]
    # ballroom, 19 x 3.9 m: proscenium and curtains between plaster bays
    s = (512, 2048); y, x = np.mgrid[0:512, 0:2048] + .5; m = noise(s, 1.6, 2, None, 301); c = np.broadcast_to(rgb(150, 92, 48), (*s, 3)) * (.62 + .5 * (m - .5) + .36 * np.exp(-((y - 190) / 150) ** 2))[..., None]
    over(c, rect(s, 0, 372, 2048, 512), rgb(74, 38, 20)); [over(c, rect(s, 24 + 86 * i, 388, 96 + 86 * i, 470) * .6, rgb(104, 56, 30)) for i in range(24)]; over(c, rect(s, 0, 364, 2048, 373), rgb(196, 138, 72)); over(c, rect(s, 0, 22, 2048, 44), rgb(206, 156, 92))
    for cx in (150, 420, 1628, 1898):                  # arched niches with lamps
        a = np.maximum(rect(s, cx - 78, 168, cx + 78, 364), disc(s, cx, 168, 78) * (y < 170)); i = np.maximum(rect(s, cx - 64, 168, cx + 64, 364), disc(s, cx, 168, 64) * (y < 170)); over(c, a, rgb(214, 164, 98)); over(c, i, rgb(86, 40, 24)); over(c, glow(s, cx, 230, 42) * .9, rgb(255, 190, 96)); over(c, disc(s, cx, 226, 12), rgb(255, 236, 190))
    a, b = 600, 1448; over(c, rect(s, a - 44, 48, b + 44, 420), rgb(206, 150, 74)); over(c, rect(s, a - 30, 62, b + 30, 420), rgb(120, 70, 34)); over(c, rect(s, a, 84, b, 420), rgb(40, 14, 20))
    fold = .55 + .45 * np.sin(x / 9.5 + 2 * np.sin(x / 61)); cur = rect(s, a, 84, a + 210, 408) + rect(s, b - 210, 84, b, 408); sw = a + 210 - 70 * np.sin(np.clip((y - 84) / 324, 0, 1) * np.pi); cur *= ((x < sw) | (x > a + b - sw)); c = c * (1 - cur[..., None]) + (rgb(172, 22, 26) * fold[..., None] + .02) * cur[..., None]
    val = rect(s, a, 84, b, 148 + 0) * (y < 128 + 18 * np.abs(np.sin((x - a) / (b - a) * np.pi * 7))); c = c * (1 - val[..., None]) + rgb(190, 30, 30) * (.45 + .55 * fold)[..., None] * val[..., None]
    for cx, col in ((820, (255, 120, 60)), (930, (255, 190, 90)), (1024, (255, 226, 170)), (1118, (255, 150, 200)), (1228, (150, 130, 255))):    # stage light cones
        w = np.abs(x - cx - (cx - 1024) * -.25 * (y - 120) / 280) / (10 + (y - 120) * .26); k = np.clip(1 - w, 0, 1) * (y > 120) * (y < 405) * np.exp(-(y - 120) / 330); inside = rect(s, a + 130, 100, b - 130, 405); c = np.clip(c + (rgb(*col) * (k * inside)[..., None]) * .55, 0, 1); over(c, disc(s, cx, 122, 7), rgb(255, 244, 220))
    for cx in (806, 1242): over(c, rect(s, cx - 44, 260, cx + 44, 404), rgb(18, 16, 18)); [over(c, disc(s, cx, q, 28, 4), rgb(58, 52, 52)) for q in (300, 364)]
    over(c, rect(s, 940, 330, 1108, 400) * .9, rgb(26, 20, 24)); over(c, disc(s, 1024, 352, 40), rgb(198, 150, 84)); over(c, disc(s, 1024, 352, 33), rgb(236, 220, 190)); [over(c, disc(s, 1024 + o, 322, 20), rgb(198, 150, 84)) for o in (-44, 44)]
    over(c, rect(s, a - 30, 404, b + 30, 440), rgb(112, 62, 32)); g = np.random.default_rng(305)
    for i in range(46): cx = g.uniform(500, 1550); hh = g.uniform(455, 482); over(c, np.maximum(disc(s, cx, hh, 15), rect(s, cx - 27, hh + 12, cx + 27, 512, 8)), rgb(20, 14, 16))      # crowd heads
    C[I_HALL.px()] = c
    # lobby: box office, back bar, hall doors, framed bills
    c = np.broadcast_to(rgb(164, 104, 58), (*s, 3)) * (.66 + .4 * (m - .5) + .30 * np.exp(-((y - 160) / 170) ** 2))[..., None]; over(c, rect(s, 0, 360, 2048, 512), rgb(80, 42, 22)); over(c, rect(s, 0, 350, 2048, 361), rgb(190, 132, 70)); over(c, rect(s, 0, 20, 2048, 40), rgb(200, 148, 84))
    over(c, rect(s, 420, 96, 840, 420), rgb(70, 34, 18))
    for j in range(3):
        v = 190 + 78 * j; over(c, rect(s, 436, v - 62, 824, v), rgb(196, 124, 54)); u = 442
        while u < 810: w = g.integers(9, 17); h = g.integers(30, 54); over(c, np.maximum(rect(s, u, v - h * .7, u + w, v - 2), rect(s, u + w * .32, v - h, u + w * .68, v - 2)), [rgb(70, 110, 54), rgb(150, 62, 26), rgb(220, 190, 130), rgb(46, 60, 84), rgb(108, 24, 26)][int(g.integers(5))]); u += w + g.integers(2, 6)
        over(c, rect(s, 436, v, 824, v + 6), rgb(64, 32, 18))
    for a in (960, 1060): over(c, rect(s, a, 120, a + 92, 440), rgb(122, 26, 28)); over(c, rect(s, a + 14, 140, a + 78, 250), rgb(244, 176, 88)); over(c, rect(s, a + 10, 300, a + 82, 312), rgb(214, 168, 84))
    over(c, rect(s, 944, 78, 1168, 112), rgb(40, 14, 14)); over(c, text_mask(s, "BALLROOM", 1056, 95, 170, 20, "Georgia Bold", .08), rgb(255, 206, 120)); over(c, rect(s, 1290, 110, 1600, 420), rgb(92, 50, 26)); over(c, rect(s, 1316, 150, 1574, 300), rgb(250, 206, 130)); over(c, rect(s, 1440, 150, 1448, 300), rgb(92, 50, 26)); over(c, text_mask(s, "TICKETS", 1445, 130, 150, 20, "Georgia Bold", .08), rgb(255, 214, 140)); over(c, np.maximum(disc(s, 1380, 232, 22), rect(s, 1346, 250, 1414, 300, 6)), rgb(58, 34, 28))
    for k, cx in enumerate((90, 230, 1700, 1850, 1975)): over(c, rect(s, cx - 46, 130, cx + 46, 268), rgb(206, 160, 88)); over(c, rect(s, cx - 39, 137, cx + 39, 261), [rgb(150, 40, 40), rgb(36, 80, 92), rgb(216, 176, 96), rgb(70, 40, 92), rgb(190, 90, 44)][k]); over(c, disc(s, cx, 196, 24), rgb(238, 214, 168))
    for cx in (350, 890, 1230, 1650): over(c, glow(s, cx, 160, 56) * .85, rgb(255, 190, 96)); over(c, disc(s, cx, 160, 11), rgb(255, 238, 198))
    C[I_LOBBY.px()] = c
    # four small rooms behind the side windows
    s = (512, 512); y, x = np.mgrid[0:512, 0:512] + .5; m = spectral(512, 1.6, 2, None, 311)
    def wall(col): return np.broadcast_to(rgb(*col), (*s, 3)) * (.50 + .4 * (m - .5) + .5 * glow(s, 256, 170, 190))[..., None]
    c = wall((196, 130, 70)); f = .5 + .5 * np.sin(x / 8 + 1.5 * np.sin(x / 43)); d = (x < 150 + 20 * np.sin(y / 120)) | (x > 372 - 18 * np.sin(y / 130)); c = np.where(d[..., None], rgb(150, 26, 26) * (.35 + .6 * f)[..., None], c); over(c, glow(s, 258, 190, 50), rgb(255, 196, 104)); over(c, disc(s, 258, 186, 20), rgb(255, 240, 204)); C[I_BOX[0].px()] = c
    c = wall((170, 112, 62)); over(c, rect(s, 150, 150, 362, 512), rgb(74, 40, 22)); over(c, rect(s, 166, 166, 346, 512), rgb(232, 158, 80)); over(c, rect(s, 206, 220, 306, 440), rgb(150, 86, 44)); over(c, rect(s, 0, 372, 150, 384) + rect(s, 362, 372, 512, 384), rgb(96, 52, 28)); [over(c, glow(s, q, 120, 34), rgb(255, 200, 112)) for q in (76, 436)]; C[I_BOX[1].px()] = c
    b, _, _ = brick_field(512, 512, 24, 8, 315); c = b * rgb(255, 176, 110) * (.7 + 1.3 * glow(s, 150, 130, 150))[..., None]; over(c, rect(s, 300, 250, 470, 512), rgb(22, 18, 18)); [over(c, disc(s, 385, q, 54, 7), rgb(66, 58, 56)) for q in (320, 436)]; over(c, glow(s, 150, 110, 30), rgb(255, 206, 130)); over(c, rect(s, 340, 60, 440, 100), rgb(210, 36, 28)); over(c, text_mask(s, "EXIT", 390, 80, 74, 24), rgb(255, 226, 206)); C[I_BOX[2].px()] = c
    c = wall((124, 76, 44)) * .8; over(c, rect(s, 60, 130, 452, 400), rgb(58, 32, 20)); [over(c, rect(s, 76 + 62 * i, 150 + 120 * j, 76 + 62 * i + 46, 246 + 120 * j), rgb(*[(150, 52, 36), (186, 138, 70), (60, 84, 78), (110, 60, 80)][(i * 3 + j) % 4])) for i in range(6) for j in range(2)]; over(c, glow(s, 256, 70, 70) * .8, rgb(255, 184, 92)); C[I_BOX[3].px()] = c
    # pressed-tin ceiling, oak dance floor, glazed plaster, skylight glow
    cell = 64; fx, fy = np.abs((x % cell) / cell - .5) * 2, np.abs((y % cell) / cell - .5) * 2; k = .55 + .25 * (np.maximum(fx, fy) > .88) + .18 * (np.hypot(fx, fy) < .5); C[I_CEIL.px()] = rgb(196, 138, 80) * (k * (.8 + .4 * glow(s, 256, 256, 200)))[..., None]
    bd = np.random.default_rng(317).random((8, 23)); i, j = (x // 23).astype(int), (y // 64).astype(int); C[I_FLOOR.px()] = rgb(148, 84, 42) * (.55 + .35 * bd[j % 8, i % 23] + .25 * (m - .5) - .25 * (x % 23 < 1.5))[..., None]
    C[I_PLASTER.px()] = rgb(182, 120, 66) * (.60 + .4 * (m - .5) + .30 * (1 - y / 512))[..., None]; C[I_GLOW.px()] = rgb(255, 214, 150) * (.62 + .38 * glow(s, 256, 256, 170))[..., None]
    lum = C.max(2, keepdims=True)
    return C * .55, None, orm3(np.full((n, n), .75)), np.clip(C * (.45 + .75 * lum), 0, 1)


# ------------------------------------------------------------------------------------------------ materials and export
def load_img(name, a, noncolor):
    """Disk save, reload, pack: Blender 5.3 exports generated pixels as black otherwise."""
    p = TMP / f"v16ht_{name}.png"; write_png(p, a)
    im = bpy.data.images.load(str(p), check_existing=False); im.name = name
    if noncolor: im.colorspace_settings.name = "Non-Color"
    im.pack()
    return im


TEXTURES = {BRICK: tex_brick, TRIM: tex_atlas, CONC: tex_concrete, ROOFM: tex_roof, INT: tex_interior, GLASS: None}


def make_materials():
    mats = {}
    for name, fn in TEXTURES.items():
        m = bpy.data.materials.new(name); m.use_nodes = True; nt = m.node_tree; L = nt.links.new
        bs = next(q for q in nt.nodes if q.type == "BSDF_PRINCIPLED"); vc = nt.nodes.new("ShaderNodeVertexColor"); vc.layer_name = "Color"; mats[name] = m
        if fn is None:
            L(vc.outputs["Color"], bs.inputs["Base Color"]); L(vc.outputs["Alpha"], bs.inputs["Alpha"]); bs.inputs["Roughness"].default_value = .05; bs.inputs["Metallic"].default_value = 0.0
            continue
        t = fn()

        def node(kind, a, noncolor):
            q = nt.nodes.new("ShaderNodeTexImage"); q.image = load_img(f"{name}_{kind}", a, noncolor); return q.outputs["Color"]
        mx = nt.nodes.new("ShaderNodeMix"); mx.data_type = "RGBA"; mx.blend_type = "MULTIPLY"; mx.inputs[0].default_value = 1.0
        L(node("albedo", t[0], False), mx.inputs[6]); L(vc.outputs["Color"], mx.inputs[7]); L(mx.outputs[2], bs.inputs["Base Color"])
        if t[1] is not None: nm = nt.nodes.new("ShaderNodeNormalMap"); L(node("normal", t[1], True), nm.inputs["Color"]); L(nm.outputs["Normal"], bs.inputs["Normal"])
        sep = nt.nodes.new("ShaderNodeSeparateColor"); L(node("orm", t[2], True), sep.inputs[0]); L(sep.outputs[1], bs.inputs["Roughness"]); L(sep.outputs[2], bs.inputs["Metallic"])
        if len(t) > 3: L(node("emission", t[3], False), bs.inputs["Emission Color"]); bs.inputs["Emission Strength"].default_value = 1.0
        print("  material", name, flush=True)
    return mats


def to_objects(mats):
    TO_B = Matrix(((1, 0, 0), (0, 0, -1), (0, 1, 0))); sc = bpy.context.scene.collection
    for name in sorted({k[0] for k in BUCKETS}):
        keys = [k for k in BUCKETS if k[0] == name]; v, f, uv, c, s, mi = [], [], [], [], [], []
        for n, k in enumerate(keys):
            b = BUCKETS[k]; o = len(v); v += b.v; f += [tuple(i + o for i in q) for q in b.f]; uv += b.uv; c += b.c; s += b.s; mi += [n] * len(b.f)
        me = bpy.data.meshes.new(name); me.from_pydata([(p[0], -p[2], p[1]) for p in v], [], f)
        for k in keys: me.materials.append(mats[k[1]])
        me.polygons.foreach_set("material_index", mi); me.polygons.foreach_set("use_smooth", s)
        li = np.empty(len(me.loops), np.int32); me.loops.foreach_get("vertex_index", li); ul = me.uv_layers.new(name="UVMap"); ul.data.foreach_set("uv", np.array(uv, np.float32)[li].ravel())
        ca = me.color_attributes.new("Color", "FLOAT_COLOR", "POINT"); ca.data.foreach_set("color", np.array(c, np.float32).ravel()); me.color_attributes.active_color = ca
        me.update(); sc.objects.link(bpy.data.objects.new(name, me))
    root = bpy.data.objects.new("HawthorneTheatre_Markers", None); sc.objects.link(root)
    for n, p, R, sca in MARK:
        e = bpy.data.objects.new(n, None); sc.objects.link(e); e.parent = root; r = TO_B @ Matrix(np.array(R).tolist()) @ TO_B.transposed()
        e.matrix_world = Matrix.Translation(TO_B @ Vector(p)) @ r.to_4x4() @ Matrix.Diagonal((sca[0], sca[2], sca[1], 1))


def read_glb(path):
    b = path.read_bytes(); n = struct.unpack("<I", b[12:16])[0]
    return json.loads(b[20:20 + n]), b[20 + n + 8:]


def patch_glb(path):
    """Set the material flags outright and share the ORM map as occlusion."""
    j, bin_ = read_glb(path)
    for m in j["materials"]:
        g = m["name"] == GLASS; m.pop("alphaCutoff", None); m["alphaMode"] = "BLEND" if g else "OPAQUE"; m["doubleSided"] = False; p = m.setdefault("pbrMetallicRoughness", {}); p.pop("baseColorFactor", None)
        if "metallicRoughnessTexture" in p: m["occlusionTexture"] = {"index": p["metallicRoughnessTexture"]["index"]}
    s = json.dumps(j, separators=(",", ":")).encode(); s += b" " * (-len(s) % 4)
    path.write_bytes(struct.pack("<4sII", b"glTF", 2, 28 + len(s) + len(bin_)) + struct.pack("<I4s", len(s), b"JSON") + s + struct.pack("<I4s", len(bin_), b"BIN\0") + bin_)


def check_geometry(pos, tris):
    """pos: {object: N x 3 world points}. The shell must sit on the surveyed footprint and stop at the lidar height."""
    F = np.array(FOOT); s = np.concatenate([pos[k] for k in pos if k not in ("HT_Plaza",)]); lo, hi = s.min(0), s.max(0); print(f"  building bounds  X {lo[0]:.2f} .. {hi[0]:.2f}   Y {lo[1]:.2f} .. {hi[1]:.2f}   Z {lo[2]:.2f} .. {hi[2]:.2f}")
    assert abs(lo[0] - F[:, 0].min()) < .35 and abs(hi[0] - F[:, 0].max()) < .35, "X off the footprint"       # cornice overhang only
    assert abs(lo[2] - F[:, 1].min()) < .45, "north face off the footprint"; assert hi[2] - F[:, 1].max() < 1.25, "south side beyond the fire escape"
    sh = pos["HT_Shell"]; assert abs(sh[:, 2].max() - F[:, 1].max()) < .35, "south wall off the footprint"
    assert abs(hi[1] - (B + TOP)) < .02, f"height {hi[1] - B:.2f} m, lidar says {TOP}"; p = pos["HT_Plaza"]; assert p[:, 2].min() > PLAZA_Z - .15 and p[:, 0].min() > -78.2 and p[:, 0].max() < -47.4
    assert TRI_MIN <= tris <= TRI_MAX, f"{tris} triangles"


def verify_glb(path):
    """Everything is read back from the file on disk: PNG content, budget, bounds, markers."""
    j, bin_ = read_glb(path); names = []
    for im in j.get("images", []):
        bv = j["bufferViews"][im["bufferView"]]; o = bv.get("byteOffset", 0); png = bin_[o:o + bv["byteLength"]]; assert png[:4] == b"\x89PNG", im["name"]
        p = TMP / "check.png"; p.write_bytes(png); i = bpy.data.images.load(str(p), check_existing=False); i.colorspace_settings.name = "Non-Color"; a = np.empty(len(i.pixels), np.float32); i.pixels.foreach_get(a); a = a.reshape(-1, i.channels)[:, :3]
        mx, mean = float(a.max()) * 255, float(a.mean()) * 255; print(f"  PNG {im['name']:<30} {i.size[0]}x{i.size[1]}  max {mx:.0f}  mean {mean:.1f}  {len(png) / 1e6:.2f} MB")
        assert tuple(i.size) == (TEX, TEX) and mx >= 120 and mean > 4, f"{im['name']} is black"; bpy.data.images.remove(i); names.append(im["name"])
    for k in ("albedo", "normal", "orm", "emission"): assert any(k in n for n in names), f"no {k} map"
    pos, tris = {}, 0
    for nd in j["nodes"]:
        if "mesh" not in nd: continue
        assert not any(k in nd for k in ("translation", "rotation", "scale", "matrix")), f"{nd['name']} is not 1:1"
        for p in j["meshes"][nd["mesh"]]["primitives"]:
            a = j["accessors"][p["attributes"]["POSITION"]]; tris += j["accessors"][p["indices"]]["count"] // 3; pos.setdefault(nd["name"], []).extend([a["min"], a["max"]])
    check_geometry({k: np.array(v) for k, v in pos.items()}, tris); root = next(q for q in j["nodes"] if q.get("name") == "HawthorneTheatre_Markers"); kids = [j["nodes"][i]["name"] for i in root["children"]]
    nb, nf, nr, ns = (sum(k.startswith(p) for k in kids) for p in ("BOX_", "FLOOR_", "RAMP_", "SILL_"))
    assert nb >= 15 and nf >= 12 and nr >= 1 and ns >= 1 and nb + nf + nr + ns == len(kids) == len(MARK), (nb, nf, nr, ns, len(kids), len(MARK))
    print(f"RESULT tris {tris}  materials {len(j['materials'])}  surfaces {sum(len(m['primitives']) for m in j['meshes'])}  BOX {nb}  FLOOR {nf}  RAMP {nr}  SILL {ns}  size {path.stat().st_size / 1e6:.1f} MB")


# ------------------------------------------------------------------------------------------------ inspection sheet
SHOTS = [("north_hawthorne_hero", (-63.6, 4.6, -172.5), (-63.6, 5.1, -143.0), 30), ("nw_34_facade", (-88.5, 6.2, -166.0), (-66.0, 4.9, -139.0), 29),
         ("se_rear_massing", (-31.0, 19.0, -94.5), (-63.5, 3.9, -129.5), 36), ("closeup_columns_doors", (-61.6, 2.0, -151.6), (-63.6, 3.05, -143.0), 25)]


def render(folder):
    """Four 1024 x 768 Cycles views of the re-imported GLB and a 2 x 2 contact sheet."""
    folder.mkdir(parents=True, exist_ok=True); bpy.ops.wm.read_factory_settings(use_empty=True); bpy.ops.import_scene.gltf(filepath=str(OUT))
    sc = bpy.context.scene; sc.render.engine = "CYCLES"; sc.cycles.samples, sc.cycles.use_denoising, sc.cycles.transparent_max_bounces = 64, True, 24; r = sc.render
    r.resolution_x, r.resolution_y, r.resolution_percentage, r.image_settings.file_format = 1024, 768, 100, "PNG"; r.image_settings.color_mode = "RGB"; sc.view_settings.view_transform = "AgX"; sc.view_settings.exposure = .25
    w = bpy.data.worlds.new("sky"); sc.world = w; w.use_nodes = True; nt = w.node_tree; bg = next((q for q in nt.nodes if q.type == "BACKGROUND"), None)
    if bg is None: bg = nt.nodes.new("ShaderNodeBackground"); o = nt.nodes.new("ShaderNodeOutputWorld"); nt.links.new(bg.outputs[0], o.inputs[0])
    bg.inputs[0].default_value, bg.inputs[1].default_value = (.50, .62, .80, 1), .85
    for m in list(bpy.data.materials):                 # Cycles ignores culling; the game does not
        nt = m.node_tree; out = next((q for q in nt.nodes if q.type == "OUTPUT_MATERIAL"), None) if nt else None
        if not out or not out.inputs["Surface"].links: continue
        mx, tr, geo = nt.nodes.new("ShaderNodeMixShader"), nt.nodes.new("ShaderNodeBsdfTransparent"), nt.nodes.new("ShaderNodeNewGeometry"); src = out.inputs["Surface"].links[0].from_socket
        nt.links.new(geo.outputs["Backfacing"], mx.inputs[0]); nt.links.new(src, mx.inputs[1]); nt.links.new(tr.outputs[0], mx.inputs[2]); nt.links.new(mx.outputs[0], out.inputs["Surface"])
    g2b = lambda p: Vector((p[0], -p[2], p[1] + B)); me = bpy.data.meshes.new("ground"); y = PL - .215
    me.from_pydata([g2b(p) for p in ((-160, y, -40), (20, y, -40), (20, y, -240), (-160, y, -240))], [], [(0, 1, 2, 3)]); gm = bpy.data.materials.new("ground"); gm.use_nodes = True
    b = next(q for q in gm.node_tree.nodes if q.type == "BSDF_PRINCIPLED"); b.inputs["Base Color"].default_value, b.inputs["Roughness"].default_value = (.16, .16, .165, 1), .9; me.materials.append(gm); sc.collection.objects.link(bpy.data.objects.new("ground", me))

    def aim(ob, pos, at): ob.location = g2b(pos); ob.rotation_euler = (g2b(at) - g2b(pos)).to_track_quat("-Z", "Y").to_euler()
    sun = bpy.data.lights.new("sun", "SUN"); sun.energy, sun.angle, sun.color = 3.4, .02, (1, .94, .85); so = bpy.data.objects.new("sun", sun); sc.collection.objects.link(so)
    cam = bpy.data.cameras.new("cam"); cam.clip_end = 400; co = bpy.data.objects.new("cam", cam); sc.collection.objects.link(co); sc.camera = co; tiles = []
    for name, pos, at, lens in SHOTS:
        aim(so, (-96, 42, -190) if "rear" not in name else (-20, 48, -80), (-63, 0, -135)); aim(co, pos, at); cam.lens = lens; p = folder / f"{name}.png"; r.filepath = str(p); bpy.ops.render.render(write_still=True)
        i = bpy.data.images.load(str(p), check_existing=False); i.colorspace_settings.name = "Non-Color"; a = np.empty(len(i.pixels), np.float32); i.pixels.foreach_get(a); tiles.append(a.reshape(768, 1024, i.channels)[::-1, :, :3]); print("  rendered", p, flush=True)
        assert tiles[-1].max() > .3, f"{name} rendered black"
    write_png(folder / "sheet.png", np.vstack([np.hstack(tiles[:2]), np.hstack(tiles[2:])])); print("  sheet", folder / "sheet.png")


# ------------------------------------------------------------------------------------------------ entry points
def check_mesh():
    """Finite vertices and no zero-area triangle anywhere."""
    for key, b in BUCKETS.items():
        v = np.array(b.v, float); t = np.array([(f[0], f[i], f[i + 1]) for f in b.f for i in range(1, len(f) - 1)])
        assert np.isfinite(v).all() and np.isfinite(np.array(b.uv, float)).all(), f"non-finite data in {key}"
        area = np.linalg.norm(np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]]), axis=1) / 2
        assert area.min() > 1e-7, f"{int((area <= 1e-7).sum())} degenerate triangles in {key}"


def check_chavez():
    """39th Ave stair contract: riser/tread limits, landing depth, a FLOOR per tread + landing, one RAMP, no BOX in the way."""
    w = W_NB; c = CH; f0, f1 = c["u"]; top, gy, toe = c["top"], c["gy"], c["toe"]
    assert c["r"] <= .18 + 1e-9 and CH_TREAD >= .34 and CH_LAND >= 1.15 and 2 <= c["nr"] - 1 <= 3, c
    assert abs(top - (FL - .01)) < 1e-9 and f0 < c["door"][0] and f1 > c["door"][1]
    toW = lambda p: ((p - w.o) @ w.u, p[1] - B, (p - w.o) @ w.n)

    def sat(ca, Ra, ha, cb, Rb, hb):                   # exact OBB / OBB overlap (separating axis test), touching does not count
        for ax in [Ra[:, i] for i in range(3)] + [Rb[:, i] for i in range(3)] + [np.cross(Ra[:, i], Rb[:, j]) for i in range(3) for j in range(3)]:
            n = np.linalg.norm(ax)
            if n < 1e-6: continue
            ax = ax / n; ra = sum(ha[i] * abs(ax @ Ra[:, i]) for i in range(3)); rb = sum(hb[i] * abs(ax @ Rb[:, i]) for i in range(3))
            if abs(ax @ (cb - ca)) >= ra + rb - 2e-3: return False
        return True
    Rw = np.column_stack([w.u, V(0, 1, 0), w.n])
    zones = []
    for (a0, a1), (v0, v1), (d0, d1), what in ((c["u"], (gy, top + 2.2), (CH_LAND, toe + CH_TREAD), "39th Ave stair"),
                                               (c["door"], (top, LINTEL - .05), (-.115, CH_LAND), "39th Ave doorway")):
        zones.append((w.p((a0 + a1) / 2, (v0 + v1) / 2, (d0 + d1) / 2), V((a1 - a0) / 2, (v1 - v0) / 2, (d1 - d0) / 2), what))
    fl = rp = 0
    for name, p, R, s in MARK:
        P = V(*p); corners = [P + R @ V(a * s[0] / 2, b * s[1] / 2, e * s[2] / 2) for a in (-1, 1) for b in (-1, 1) for e in (-1, 1)]
        q = np.array([toW(k) for k in corners]); lo, hi = q.min(0), q.max(0)
        if name.startswith("BOX_"):
            for zc, zh, what in zones:
                assert not sat(P, np.array(R, float), V(*s) / 2, zc, Rw, zh), f"{name} intrudes into the {what}"
        elif name.startswith("FLOOR_") and lo[0] <= f0 + 1e-3 and hi[0] >= f1 - 1e-3 and lo[2] > -.5 and hi[2] < toe + .01 and lo[1] <= gy - .30 + 1e-3:
            fl += 1
        elif name.startswith("RAMP_") and lo[2] < CH_LAND + .05 and hi[2] > toe:
            rp += 1
    assert fl == c["nr"] and rp == 1, f"39th Ave stair colliders: {fl} FLOOR (want {c['nr']}), {rp} RAMP"
    print(f"  39th Ave stair  grade {gy + B:.3f}  door {top + B:.3f}  {c['nr']} risers x {c['r']:.3f} m  {c['nr'] - 1} treads x {CH_TREAD} m  landing {CH_LAND} m  FLOOR {fl}  RAMP {rp}  BOX in the way 0")


def report():
    by, tot = {}, 0
    for (o, m), b in BUCKETS.items(): t = sum(len(q) - 2 for q in b.f); by[o] = by.get(o, 0) + t; tot += t
    print("triangles", by, "total", tot); return tot


def main():
    global TMP
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]; build(); tris = report()
    check_geometry({o: np.array([p for (k, _), b in BUCKETS.items() if k == o for p in b.v]) for o in {k[0] for k in BUCKETS}}, tris); check_mesh(); check_chavez()
    if "--dry-run" in argv:
        cnt = {k: sum(m[0].startswith(k + "_") for m in MARK) for k in ("BOX", "FLOOR", "RAMP", "SILL")}
        assert cnt["BOX"] >= 15 and cnt["FLOOR"] >= 12 and cnt["RAMP"] >= 1 and cnt["SILL"] >= 1 and sum(cnt.values()) == len(MARK) == len({m[0] for m in MARK}), cnt
        print("dry run passed, 0 degenerate, markers", len(MARK), " ".join(f"{k} {v}" for k, v in cnt.items())); return
    if bpy is None: sys.exit("Run this inside Blender, or pass --dry-run")
    folder = None
    if "--render" in argv: k = argv.index("--render") + 1; assert k < len(argv), "--render needs a folder"; folder = Path(argv[k])
    bpy.ops.wm.read_factory_settings(use_empty=True); TMP = Path(tempfile.mkdtemp(prefix="v16ht_", dir="/tmp"))
    try:
        to_objects(make_materials()); OUT.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", export_yup=True, export_apply=False, export_image_format="AUTO", export_vertex_color="ACTIVE", export_all_vertex_colors=False, export_animations=False, export_cameras=False, export_lights=False)
        patch_glb(OUT); verify_glb(OUT)
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
    if folder: render(folder)


if __name__ == "__main__":
    main()
