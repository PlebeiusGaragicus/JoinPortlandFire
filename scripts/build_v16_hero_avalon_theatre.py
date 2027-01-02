#!/usr/bin/env python3
"""
V16  AVALON THEATRE & WUNDERLAND HERO  (3433-3451 SE Belmont St at SE 35th Ave, 1S1E01AB-20000-B2, built 1912)
---------------------------------------------------------------------------------------------------------------
Blender --background --python scripts/build_v16_hero_avalon_theatre.py -- [--render /tmp/v16_hero_avalon_theatre_sheet]
<python with numpy> scripts/build_v16_hero_avalon_theatre.py --dry-run          geometry, budget, bounds, markers; no Blender, writes nothing
<python with numpy> scripts/build_v16_hero_avalon_theatre.py --textures DIR     writes the 2048 px maps to DIR for inspection; no Blender

Measured:
  data/buildings.geojson            the 12-corner footprint, read at run time; MAX_HEIGHT 34.09 ft, AVG_HEIGHT 24.82 ft, 2 storeys, URM
  godot_sim/data/sim_runtime.json   the DEM grid WorldData.sample_height() reads
Seen in photographs:
  data/street_level_refs/bldg_1S1E01AB-20000-B2.jpg   CURRENT paint: charcoal ground floor, pale buff brick, white sashes, dark sills and
                                    belt courses; cafe window, air conditioner, electric meter, recessed exit, SINCE 1925 sign
  Wikimedia Commons "Avalon Theatre, Portland.JPG", Cinema Treasures #7663 (2011, 2012, 2017), placespages.blogspot.com (2008)
                                    the stepped blue blade with neon rings, bulb marquee, yellow WUNDERLAND cabinet, ENTER HERE, sign
                                    band, stepped stucco entry surround, corbelled cornice, blue pediment, window rhythm on both streets
  PortlandMaps Summer 2024 ortho    L-shaped grey roof, white auditorium roof, light well, skylights, penthouse, trapezoidal marquee plan
Window and door positions come from a projective fit of the 2008 corner photo, good to roughly 0.3 m.

Interpretation, no photograph shows it: the central ticket booth, terrazzo, poster cases on the alcove returns, all interiors, the west,
rear and light-well walls, 35th Ave north of the awnings, the bay west of the cafe, and the entry surround in the new charcoal paint.
Asked for in the brief: AVALON THEATRE * WUNDERLAND on the marquee front (the real bulbs spell AVALON) and film titles on its returns.
The titles are real bookings from old Avalon / Sunnyside Theatre newspaper ads; the poster artwork is original.
The cafe is left unnamed: Paradox Cafe (3439) closed in 2025 and no successor could be confirmed.

Geometry is authored in Godot world metres (x east, y up, z south) and exported 1:1, so the GLB mounts at Vector3.ZERO.
Colliders travel as empties under AvalonTheatre_Markers (unit box x scale): BOX_* solids, FLOOR_* walkable recesses.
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
OUT = ROOT / "godot_sim" / "assets_v4" / "v16_hero_avalon_theatre.glb"
FONTS = Path("/System/Library/Fonts/Supplemental")
TMP = Path("/tmp/v16_avalon_textures")                 # replaced by a private temp folder in main()
BLDG_ID = "1S1E01AB-20000-B2"
TRI_MIN, TRI_MAX = 12000, 16500
TEX = 2048
RNG = random.Random(3451)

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


def load_footprint():
    """Surveyed ring in world metres, SW corner at index 2, running SW -> SE -> NE -> NW."""
    st = json.loads((ROOT / "data/station9_location.json").read_text())
    k = 111320.0
    c = math.cos(math.radians(st["lat"]))
    for f in json.loads((ROOT / "data/buildings.geojson").read_text())["features"]:
        if f["properties"]["BLDG_ID"] == BLDG_ID:
            ring = f["geometry"]["coordinates"][0][:-1]
            return [((p[0] - st["lon"]) * k * c, -(p[1] - st["lat"]) * k) for p in ring]
    raise SystemExit(f"{BLDG_ID} is not in data/buildings.geojson")


FOOT = load_footprint()
assert len(FOOT) == 12, "the surveyed ring changed; re-check the wall list"
B = 47.60                                              # building datum; every height v below is metres above it
WALK = .16                                             # sidewalk over the DEM, as in the other heroes
BASE = min(dem(*p) for p in FOOT) - 1.1 - B            # foundation skirts
TOP = 34.09 * .3048                                    # lidar MAX_HEIGHT: the cap of the blade sign
GF = 4.18                                              # top of the painted ground floor
SILL, HEAD = 5.75, 7.35                                # upstairs windows
CORB0, CORB1 = 8.04, 8.56                              # corbelled brick cornice
ROOF, PAR = 8.35, 9.12                                 # main deck, top of the brick parapet
AUD, AUD_P = 6.35, 6.75                                # auditorium roof and its parapet
WELL = 4.10                                            # light-well deck
Z_N, Z_A = -673.40, -674.90                            # north wall of the Belmont wing, south wall of the auditorium (ortho)
X_E, X_A = FOOT[8][0], FOOT[8][0] - 1.25               # west wall of the 35th wing, east wall of the auditorium
UC = 28.2                                              # axis of entry, marquee and blade, metres from the SW corner
AL0, AL1, AL_D, AL_H = UC - 2.5, UC + 2.5, 1.9, 2.90   # entry alcove


def srgb(r, g, b, k=1.0):
    f = lambda c: ((c / 255.0) / 12.92 if c <= 10.31 else ((c / 255.0 + 0.055) / 1.055) ** 2.4) * k
    return (f(r), f(g), f(b), 1.0)


WHITE = (1.0, 1.0, 1.0, 1.0)
CHAR, CHAR_L, CHAR_D = srgb(80, 82, 88), srgb(104, 106, 112), srgb(58, 60, 66)     # charcoal paint, its lighter trim, its dark sills


def grey(k):
    return (k, k, k, 1.0)


def mul(c, k):
    return (c[0] * k, c[1] * k, c[2] * k, c[3])


# ------------------------------------------------------------------------------------------------ atlas regions
class Reg:
    """Pixel rectangle of a 2048 atlas (x, y from the top) and the metres it stands for."""
    def __init__(s, x, y, w, h, mw=1.0, mh=1.0):
        s.x, s.y, s.w, s.h, s.mw, s.mh = x, y, w, h, mw, mh

    def uv(s, a, b, pad=3):                            # a, b in 0..1, b up
        return ((s.x + pad + (s.w - 2 * pad) * a) / TEX, 1 - (s.y + s.h - pad - (s.h - 2 * pad) * b) / TEX)

    def px(s):
        return slice(s.y, s.y + s.h), slice(s.x, s.x + s.w)


# sign sheet (emissive)
S_FRONT = Reg(0, 0, 1160, 460)
S_RET = [Reg(1160, 0, 888, 413), Reg(1160, 413, 888, 413)]
S_AVALON, S_SCREENS, S_CLOWN = Reg(0, 460, 1160, 328), Reg(0, 788, 580, 328), Reg(580, 788, 580, 328)
S_WUNDER = Reg(1160, 826, 500, 486)
S_CASTLE, S_LOTS = Reg(0, 1116, 1000, 238), Reg(0, 1354, 1160, 238)
S_E35 = Reg(1160, 1312, 640, 192)
S_ENTER = Reg(0, 1592, 1160, 90)
S_POSTER = [Reg(260 * i, 1682, 260, 366) for i in range(4)]
S_NICKEL = Reg(1040, 1682, 200, 366)
S_VINYL = [Reg(1240 + 180 * i, 1682, 180, 366) for i in range(3)]
S_PINK, S_CYAN, S_BULB, S_AMBER = (Reg(1800 + 62 * i, 1312, 60, 60, .5, .5) for i in range(4))
S_RED, S_LAMP = Reg(1800, 1376, 60, 60, .5, .5), Reg(1862, 1376, 60, 60, .5, .5)
S_TICKETS, S_OPEN, S_NUM = Reg(1800, 1440, 240, 64), Reg(1800, 1510, 240, 120), Reg(1660, 826, 200, 90)
# trim sheet
T_WHITE, T_BLUE = Reg(0, 0, 512, 512, 1.6, 1.6), Reg(512, 0, 512, 512, 1.6, 1.6)
T_IRON, T_STEEL = Reg(1024, 0, 256, 256, 1.0, 1.0), Reg(1280, 0, 256, 256, 1.2, 1.2)
T_BRASS, T_LEAF = Reg(1024, 256, 256, 256, .8, .8), Reg(1280, 256, 256, 256, .5, .5)
T_AWN = Reg(1536, 0, 512, 512, 1.6, 1.6)
T_TERR = Reg(0, 512, 1024, 512, 5.0, 2.5)
T_TILE = Reg(1024, 512, 512, 512, 1.0, 1.0)
T_PED = Reg(1536, 512, 512, 512, 2.6, 2.6)
T_DOOR, T_BLUEDOOR = Reg(0, 1024, 384, 640), Reg(384, 1024, 384, 640)
T_LOUVER, T_FAN = Reg(768, 1024, 256, 256, .8, .8), Reg(1024, 1024, 256, 256)
T_METER = Reg(768, 1280, 128, 192)
T_GALV = Reg(1280, 1024, 512, 512, 1.6, 1.6)
# interior sheet (emissive)
I_WALL, I_SNACK, I_CAFE = Reg(0, 0, 1024, 512), Reg(0, 512, 1024, 512), Reg(1024, 512, 1024, 512)
I_CARPET, I_CEIL = Reg(1024, 0, 512, 512, 3.0, 3.0), Reg(1536, 0, 512, 512, 2.4, 2.4)
I_SCREEN = [Reg(256 * i, 1024, 256, 256) for i in range(6)]
I_SIDE = [Reg(256 * i, 1280, 256, 384) for i in range(3)]
I_COIN = Reg(768, 1280, 256, 384)
I_TOPS = [Reg(1024, 1280 + 64 * i, 256, 64) for i in range(6)]
I_SKEE = Reg(1280, 1280, 256, 384)
I_WOOD, I_CHAIR = Reg(1536, 1024, 256, 256, .8, .8), Reg(1792, 1024, 256, 256, .8, .8)
I_ROOM = [Reg(512 * i, 1664, 384, 384) for i in range(4)]
I_GLOW, I_PANEL = Reg(1536, 1280, 256, 256, 1.0, 1.0), Reg(1792, 1280, 256, 256)
I_DARK = Reg(384, 1664, 128, 128, 1.0, 1.0)

BRICK, STUC, ROOFM, TRIM, SIGN, INT, GLASS = ("AV_BuffBrick", "AV_Stucco", "AV_RoofMembrane", "AV_TrimAtlas", "AV_NeonSigns", "AV_Interior", "AV_Glass")
UV_SCALE = {BRICK: 1 / 2.56, STUC: 1 / 3.0, ROOFM: 1 / 8.0, GLASS: 1.0}

# ------------------------------------------------------------------------------------------------ mesh buckets
BUCKETS = {}
OBJ = "AV_Shell"


class Bucket:
    def __init__(self):
        self.v, self.f, self.uv, self.c, self.s = [], [], [], [], []


class part:
    """with part("AV_Signs"): everything drawn inside lands in that object."""
    def __init__(s, name):
        s.name = name

    def __enter__(s):
        global OBJ
        s.keep, OBJ = OBJ, s.name

    def __exit__(s, *a):
        global OBJ
        OBJ = s.keep


def V(*a):
    return np.array(a, float)


def face(mat, pts, uvs, cols=WHITE, smooth=False):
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
        if rot:                                        # soldier courses: bricks on end
            uvs = [(b, a) for a, b in uvs]
    elif fit:
        uvs = [reg.uv(0, 0), reg.uv(1, 0), reg.uv(1, 1), reg.uv(0, 1)]
    else:
        w, h = np.linalg.norm(p[1] - p[0]), np.linalg.norm(p[3] - p[0])
        if rot:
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


def box(mat, c, size, col=WHITE, yaw=0.0, skip="", reg=None):
    """Box at centre c (y is a height v above B). skip: 'b' bottom, 't' top, 'n' -z, 's' +z, 'w' -x, 'e' +x."""
    hx, hy, hz = size[0] / 2, size[1] / 2, size[2] / 2
    R = rot_y(yaw)
    o = V(c[0], c[1] + B, c[2])
    q = lambda x, y, z: o + R @ V(x * hx, y * hy, z * hz)
    sides = {"s": [(-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)], "n": [(1, -1, -1), (-1, -1, -1), (-1, 1, -1), (1, 1, -1)],
             "e": [(1, -1, 1), (1, -1, -1), (1, 1, -1), (1, 1, 1)], "w": [(-1, -1, -1), (-1, -1, 1), (-1, 1, 1), (-1, 1, -1)],
             "t": [(-1, 1, 1), (1, 1, 1), (1, 1, -1), (-1, 1, -1)], "b": [(-1, -1, -1), (1, -1, -1), (1, -1, 1), (-1, -1, 1)]}
    for k, pts in sides.items():
        if k not in skip:
            quad(mat, [q(*a) for a in pts], mul(col, .7) if k == "b" else col, reg)


def tube(a, b, r0, r1, n, reg, col=WHITE, cap=False, mat=TRIM):
    """Round or square bar between two world points."""
    a, b = V(*a), V(*b)
    L = float(np.linalg.norm(b - a))
    w = (b - a) / L
    t = V(1, 0, 0) if abs(w[0]) < 0.9 else V(0, 1, 0)
    u = np.cross(t, w)
    u /= np.linalg.norm(u)
    v = np.cross(w, u)
    ring = lambda c, r: [c + r * (math.cos(2 * math.pi * i / n) * u + math.sin(2 * math.pi * i / n) * v) for i in range(n)]
    A, C = ring(a, r0), ring(b, r1)
    bk = BUCKETS.setdefault((OBJ, mat), Bucket())
    o = len(bk.v)
    k = min(1.0, L / reg.mh)
    for i in range(n + 1):
        for p, h in ((A[i % n], 0.0), (C[i % n], k)):
            bk.v.append(tuple(p))
            bk.uv.append(reg.uv(.1 + .3 * i / n, h))
            bk.c.append(col)
    for i in range(n):
        j = o + 2 * i
        bk.f.append((j, j + 2, j + 3, j + 1))
        bk.s.append(n > 3)
    if cap:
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
            bk.f.append((j, j + 1, j + n + 2, j + n + 1))
            bk.s.append(True)
    if cap:
        r, v = rings[-1]
        face(mat, [(x + r * math.cos(6.28318 * i / n), B + v, z - r * math.sin(6.28318 * i / n)) for i in range(n)],
             [reg.uv(.5 + .2 * math.cos(6.283 * i / n), .5 + .2 * math.sin(6.283 * i / n)) for i in range(n)], col)


def bulb(p, n, r=.033, reg=None):
    """One marquee lamp: a five-sided glass dome standing on the sign face."""
    reg = reg or S_BULB
    n = V(*n)
    t = np.cross(V(0, 1, 0) if abs(n[1]) < .9 else V(1, 0, 0), n)
    t /= np.linalg.norm(t)
    b = np.cross(n, t)
    bk = BUCKETS.setdefault((OBJ, SIGN), Bucket())
    o = len(bk.v)
    for rr, h in ((r, 0.0), (r * .86, r * 1.0), (r * .34, r * 1.55)):
        for i in range(5):
            a = 2 * math.pi * i / 5
            bk.v.append(tuple(V(*p) + n * h + rr * (math.cos(a) * t + math.sin(a) * b)))
            bk.uv.append(reg.uv(.5 + .3 * math.cos(a), .5 + .3 * math.sin(a)))
            bk.c.append(WHITE)
    for k in (0, 5):
        for i in range(5):
            j = (i + 1) % 5
            bk.f.append((o + k + i, o + k + j, o + k + 5 + j, o + k + 5 + i))
            bk.s.append(True)
    bk.f.append(tuple(o + 10 + i for i in range(5)))
    bk.s.append(True)


def neon(pts, reg, r=.014, n=4):
    for a, b in zip(pts, pts[1:]):
        tube(a, b, r, r, n, reg, mat=SIGN)


# ------------------------------------------------------------------------------------------------ walls
class Wall:
    """p0 -> p1 runs left to right as seen from outside. u along the wall, v above B, d outward."""
    def __init__(s, p0, p1):
        s.o = V(p0[0], B, p0[1])
        d = V(p1[0] - p0[0], 0, p1[1] - p0[1])
        s.L = float(np.linalg.norm(d))
        s.u = d / s.L
        s.n = V(-s.u[2], 0, s.u[0])

    def p(s, u, v, d=0.0):
        return s.o + s.u * u + s.n * d + V(0, v, 0)

    def xz(s, u, d=0.0):
        q = s.p(u, 0, d)
        return q[0], q[2]

    def sub(s, a, b):
        """A wall between two (u, d) points of this one."""
        return Wall(s.xz(*a), s.xz(*b))

    def grade(s, u, d=.3):
        return dem(*s.xz(u, d)) + WALK - B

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


def strips(u0, u1, v0, v1, holes):
    """Rectangles covering the wall minus its openings, tallest pieces merged."""
    vs = sorted({v0, v1, *[min(max(h[k], v0), v1) for h in holes for k in (2, 3)]})
    live, out = {}, []
    for a, b in zip(vs, vs[1:]):
        m = (a + b) / 2
        cuts = sorted((h[0], h[1]) for h in holes if h[2] < m < h[3])
        x, spans = u0, []
        for c0, c1 in cuts:
            if c0 - x > 1e-4:
                spans.append((x, c0))
            x = max(x, c1)
        if u1 - x > 1e-4:
            spans.append((x, u1))
        for k in [k for k in live if k not in spans]:
            out.append((*k, live.pop(k), a))
        for k in spans:
            live.setdefault(k, a)
    return out + [(*k, a, v1) for k, a in live.items()]


def masonry(w, mat, v0, v1, holes=(), u0=0.0, u1=None, d=0.0, col=WHITE):
    for a, b, c, e in strips(u0, w.L if u1 is None else u1, v0, v1, holes):
        lo = .74 if c < .3 else .96                    # splash-back grime at grade
        w.q(mat, a, b, c, e, d, [mul(col, lo)] * 2 + [col] * 2)


def reveal(w, h, depth, mat=BRICK, col=WHITE, floor=True):
    u0, u1, v0, v1 = h[:4]
    i, k = -depth, mul(col, .80)
    quad(mat, [w.p(u0, v0, 0), w.p(u0, v0, i), w.p(u0, v1, i), w.p(u0, v1, 0)], k)
    quad(mat, [w.p(u1, v0, i), w.p(u1, v0, 0), w.p(u1, v1, 0), w.p(u1, v1, i)], k)
    quad(mat, [w.p(u0, v1, i), w.p(u1, v1, i), w.p(u1, v1, 0), w.p(u0, v1, 0)], mul(col, .6))
    if floor:
        quad(mat, [w.p(u0, v0, 0), w.p(u1, v0, 0), w.p(u1, v0, i), w.p(u0, v0, i)], col)


def glass(w, u0, u1, v0, v1, d, sky=0.0, a=.26):
    lo, hi = (.014, .020, .024, a), (.014 + .09 * sky, .020 + .13 * sky, .024 + .17 * sky, min(a + .16 * sky, .5))
    with part("AV_Glass"):
        w.q(GLASS, u0, u1, v0, v1, d, [lo, lo, hi, hi])


def frame(w, u0, u1, v0, v1, t, d0, d1, reg=None, col=WHITE, sill=True):
    """Four bars round an opening: faces and the inner returns."""
    reg = reg or T_WHITE
    w.b(TRIM, u0, u0 + t, v0, v1, d0, d1, col, reg, "ltb")
    w.b(TRIM, u1 - t, u1, v0, v1, d0, d1, col, reg, "rtb")
    w.b(TRIM, u0 + t, u1 - t, v1 - t, v1, d0, d1, col, reg, "lrt")
    if sill:
        w.b(TRIM, u0 + t, u1 - t, v0, v0 + t, d0, d1, col, reg, "lrb")


def cabinet(w, u0, u1, v0, v1, d0, d1, reg, edge=None, rim=.05, col=WHITE):
    """Lit sign box: enamel case, face set inside a raised rim."""
    edge = edge or T_BLUE
    w.b(TRIM, u0, u1, v0, v1, d0, d1, col, edge, "f")
    w.q(SIGN, u0 + rim, u1 - rim, v0 + rim, v1 - rim, d1 - .012, WHITE, reg, True)
    for a, b, c, e in ((u0, u1, v0, v0 + rim), (u0, u1, v1 - rim, v1), (u0, u0 + rim, v0 + rim, v1 - rim), (u1 - rim, u1, v0 + rim, v1 - rim)):
        w.q(TRIM, a, b, c, e, d1, col, edge)


# ------------------------------------------------------------------------------------------------ markers
MARK = []


def solid(x0, x1, v0, v1, z0, z1, kind="BOX"):
    x0, x1 = sorted((x0, x1))
    z0, z1 = sorted((z0, z1))
    MARK.append((f"{kind}_{len(MARK):03d}", ((x0 + x1) / 2, (v0 + v1) / 2 + B, (z0 + z1) / 2), (x1 - x0, v1 - v0, z1 - z0)))


# ------------------------------------------------------------------------------------------------ plan
W_S, W_E = Wall(FOOT[2], FOOT[3]), Wall(FOOT[3], FOOT[6])                          # Belmont, 35th Ave (the ring bends by 3 cm)
W_N1, W_N1W, W_N2 = Wall(FOOT[6], FOOT[7]), Wall(FOOT[7], FOOT[8]), Wall(FOOT[8], FOOT[9])
W_W = [Wall(FOOT[9], FOOT[10]), Wall(FOOT[10], FOOT[11]), Wall(FOOT[11], FOOT[0]), Wall(FOOT[0], FOOT[1]), Wall(FOOT[1], FOOT[2])]
X_W = FOOT[11][0]
W_SN = Wall((X_E, Z_N), (X_W, Z_N))                                                # light-well faces
W_EW = Wall(FOOT[8], (X_E, Z_N))
W_AS, W_AE = Wall((X_W, Z_A), (X_A, Z_A)), Wall((X_A, Z_A), (X_A, FOOT[8][1]))

SINGLES_S = [5.0, 7.6, 9.3, 11.1, 13.35, 15.5, 17.1, 18.7, 21.0, 22.8, 24.6, 35.4]
DOUBLES_S = [2.3, UC + .05, 32.4, 38.3]
SINGLES_E, DOUBLES_E = [2.8, 6.9, 8.95, 12.05, 14.1, 22.9, 26.9], [18.9]


def openings(singles, doubles, v0=SILL, v1=HEAD):
    return [(u - .53, u + .53, v0, v1, False) for u in singles] + [(u - 1.02, u + 1.02, v0, v1, True) for u in doubles]


def sash(w, h, sky=.6, soldier=True):
    """Double-hung window: white wood sashes, dark sill, soldier course, blinds or curtains behind."""
    u0, u1, v0, v1, double = h
    reveal(w, h, .17)
    with part("AV_Windows"):
        w.b(STUC, u0 - .09, u1 + .09, v0 - .12, v0 + .012, -.03, .075, CHAR_D)
        if soldier:
            w.b(BRICK, u0 - .11, u1 + .11, v1, v1 + .21, 0, .016, srgb(226, 214, 196), skip="lr", rot=True)
        frame(w, u0, u1, v0, v1, .06, -.17, -.07)
        m = (u0 + u1) / 2
        if double:
            w.b(TRIM, m - .06, m + .06, v0 + .06, v1 - .06, -.17, -.06, WHITE, T_WHITE, "tb")
        mid = (v0 + v1) / 2
        for a, b in ([(u0 + .06, m - .06), (m + .06, u1 - .06)] if double else [(u0 + .06, u1 - .06)]):
            w.b(TRIM, a, b, mid - .03, mid + .03, -.16, -.095, WHITE, T_WHITE, "lr")
            for c, e, d in ((mid + .03, v1 - .06, -.115), (v0 + .06, mid - .03, -.14)):
                w.q(TRIM, a, a + .04, c, e, d + .012, grey(.9), T_WHITE)
                w.q(TRIM, b - .04, b, c, e, d + .012, grey(.9), T_WHITE)
                glass(w, a + .04, b - .04, c, e, d, sky)
        a, b, c, e, f, k = u0 - .03, u1 + .03, v0 - .02, v1 + .02, -.17, -.42                           # closed box, so no sky shows at a glancing angle
        w.q(INT, a, b, c, e, k, WHITE, I_ROOM[RNG.randrange(4)], True)
        for p in ([w.p(a, c, f), w.p(a, c, k), w.p(a, e, k), w.p(a, e, f)], [w.p(b, c, k), w.p(b, c, f), w.p(b, e, f), w.p(b, e, k)],
                  [w.p(a, e, k), w.p(b, e, k), w.p(b, e, f), w.p(a, e, f)], [w.p(a, c, f), w.p(b, c, f), w.p(b, c, k), w.p(a, c, k)]):
            quad(INT, p, grey(.6), I_WOOD)


# ------------------------------------------------------------------------------------------------ street fronts
def fl(u, w=None):
    """Floor of a recess: a hair over the sidewalk outside it."""
    return (w or W_S).grade(u) + .02


CAFE = [(3.0, 5.35), (7.35, 9.3), (9.72, 11.95)]                                   # cafe glass; the right-hand pane is in the photo
SHOP = (.55, 2.55)
CAFE_DOOR = (5.75, 6.95)
EXIT = (12.57, 14.33)                                                              # recessed double door left of the SINCE 1925 sign
W1, W2 = (31.75, 33.6), (37.1, 39.3)                                               # arcade windows
ARCH = (34.3, 36.2)                                                                # recessed doorway under the blue lunette
E_SHOW, E_DBL, E_DR, E_WIN = (1.2, 3.15), (8.3, 10.8), (15.0, 16.15), (17.5, 18.95)


def belt_courses(w, skip=None):
    """The two charcoal courses between the storeys."""
    for v0, v1 in ((4.42, 4.55), (5.04, 5.16)):
        for a, b in ([(0, w.L)] if not skip else [(0, skip[0]), (skip[1], w.L)]):
            w.b(STUC, a, b, v0, v1, 0, .03, CHAR_L, skip="lr")


def cornice(w, u0=None, u1=None):
    """Corbelled brick crown: soldier course, a run of dentils, a projecting band, then the plain parapet."""
    u0, u1 = 0.0 if u0 is None else u0, w.L if u1 is None else u1
    w.b(BRICK, u0, u1, CORB0, CORB0 + .20, 0, .035, srgb(228, 212, 188), skip="lr", rot=True)
    n = round((u1 - u0) / .42)
    s = (u1 - u0) / n
    for i in range(n):
        u = u0 + s * (i + .5)
        w.b(BRICK, u - .10, u + .10, CORB0 + .20, CORB0 + .40, 0, .085, srgb(240, 228, 208), skip="t")
    w.b(BRICK, u0 - .11, u1 + .11, CORB0 + .40, CORB1, 0, .11, WHITE)


def coping(w, v, u0=None, u1=None, back=-.32, ends=""):
    w.b(TRIM, -.05 if u0 is None else u0, w.L + .05 if u1 is None else u1, v, v + .07, back, .06, grey(1.5), T_IRON, ends)


def build_belmont():
    w = W_S
    lo = [(*SHOP, .62, 2.62), *[(a, b, .60, 2.56) for a, b in CAFE], (*CAFE_DOOR, fl(UC), 2.56), (*EXIT, fl(13.4), 2.50),
          (AL0, AL1, fl(UC), AL_H), (*W1, .68, 2.85), (*ARCH, fl(35.2), 2.60), (*W2, .68, 2.85)]
    up = openings(SINGLES_S, DOUBLES_S)
    masonry(w, STUC, BASE, GF, lo, col=CHAR)
    masonry(w, BRICK, GF, PAR, up)
    w.b(STUC, 0, AL0 - .5, GF - .16, GF, 0, .07, CHAR_L, skip="lr")                                    # ledge at the floor line
    w.b(STUC, AL1 + .5, w.L, GF - .05, GF + .06, 0, .10, CHAR_L, skip="l")
    for h in up:
        sash(w, h)
    belt_courses(w, (AL0 - .55, AL1 + .55))
    cornice(w)
    # pilasters and plinth of the painted ground floor
    with part("AV_Trim"):
        for a, b in ((0, .38), (2.72, 2.92), (5.45, 5.65), (7.05, 7.25), (9.40, 9.62), (12.05, 12.47), (14.43, 14.80), (33.70, 34.18), (36.32, 36.98), (39.42, w.L)):
            w.b(STUC, a, b, BASE, 2.98, 0, .075, CHAR, skip="b")
            w.b(STUC, a - .03, b + .03, 2.78, 2.90, .075, .115, CHAR_L)
        for a, b in ((14.80, AL0 - .02),):
            w.b(STUC, a, b, BASE, .34, 0, .05, CHAR_D, skip="blr")
        for a, b in (SHOP, *CAFE, W1, W2):                                                            # panelled bulkheads
            w.b(STUC, a - .05, b + .05, .52, .64, 0, .11, CHAR_L)
            w.b(STUC, a + .14, b - .14, .20, .44, 0, .03, CHAR_L)
        for u in (15.2, 18.6):                                                                         # access hatch and louvres
            w.q(TRIM, u, u + .5, .30, .78, .012, CHAR_L if u < 16 else WHITE, T_STEEL if u < 16 else T_LOUVER, u > 16)
        w.q(TRIM, 21.4, 22.3, .34, .74, .012, grey(.8), T_LOUVER, True)
        for a, b in ((14.95, 15.4), (16.9, 17.7), (20.9, 21.7)):                                       # vents under the brick
            w.q(TRIM, a, b, 3.94, 4.14, .075, grey(.55), T_LOUVER, True)
    for a, b in (SHOP, *CAFE):
        shopfront(w, a, b, .62 if a < 1 else .60, 2.62 if a < 1 else 2.56)
    for a, b in (W1, W2):
        shopfront(w, a, b, .68, 2.85, lights=3)
    cafe_door(w)
    exit_door(w)
    arched_doorway(w)
    entry_surround(w)
    signs_belmont(w)
    services(w)


def shopfront(w, a, b, v0, v1, lights=2):
    reveal(w, (a, b, v0, v1), .20, STUC, CHAR)
    with part("AV_Trim"):
        frame(w, a, b, v0, v1, .07, -.20, -.10, T_IRON, grey(1.3))
        for i in range(1, lights):
            u = a + (b - a) * i / lights
            w.b(TRIM, u - .03, u + .03, v0 + .07, v1 - .07, -.19, -.11, grey(1.3), T_IRON, "tb")
    glass(w, a + .07, b - .07, v0 + .07, v1 - .07, -.155, .35)


def cafe_door(w):
    a, b = CAFE_DOOR
    v0, v1 = fl(UC), 2.56                              # level with the boards inside
    reveal(w, (a, b, v0, v1), .55, STUC, CHAR)
    with part("AV_Trim"):
        glazed_leaf(w.sub((a, -.55), (b, -.55)), .04, b - a - .04, v0 + .01, v1 - .05, right=True)
        frame(w, a, b, v0, v1, .05, -.56, -.50, T_IRON, sill=False)
    solid(*[w.xz(u)[0] for u in (a, b)], BASE, v0, w.xz(0, 0)[1], w.xz(0, -.55)[1], "FLOOR")


def glazed_leaf(w, u0, u1, v0, v1, right=False, sign=None):
    """Aluminium and glass door leaf on its own wall plane."""
    t, m = .09, grey(1.5)
    frame(w, u0, u1, v0, v1, t, 0, .045, T_IRON, m)
    w.b(TRIM, u0 + t, u1 - t, v0 + t, v0 + .30, .005, .03, WHITE, T_BRASS, "lrb")                     # kick plate
    h = v0 + 1.02
    tube(w.p(u0 + .05, h, .10), w.p(u1 - .05, h, .10), .018, .018, 5, T_BRASS)
    for e in (u0 + .06, u1 - .06):
        w.b(TRIM, e - .02, e + .02, h - .03, h + .03, .045, .10, WHITE, T_BRASS, "ltrb")
    glass(w, u0 + t, u1 - t, v0 + .30, v1 - t, .02, .1, .20)


def exit_door(w):
    a, b = EXIT
    v0, v1, d = fl(13.4), 2.50, .75
    reveal(w, (a, b, v0, v1), d, STUC, CHAR)
    with part("AV_Trim"):
        m = (a + b) / 2
        for k, (x0, x1) in enumerate(((a + .07, m - .005), (m + .005, b - .07))):
            w.b(TRIM, x0, x1, v0 + .015, v1 - .08, -d, -d + .05, grey(.55), T_DOOR, "lrb" if k else "lrb", True)
        frame(w, a, b, v0, v1, .07, -d, -d + .08, T_IRON, grey(1.6), False)
        w.b(TRIM, m + .06, m + .11, v0 + .95, v0 + 1.15, -d + .05, -d + .10, WHITE, T_STEEL)
    solid(*[w.xz(u)[0] for u in (a, b)], BASE, v0, w.xz(0, 0)[1], w.xz(0, -d)[1], "FLOOR")


def arched_doorway(w):
    a, b = ARCH
    v0, v1, d = fl(35.2), 2.60, 1.15
    reveal(w, (a, b, v0, v1), d, STUC, CHAR_L)
    with part("AV_Trim"):
        w.q(STUC, a, b, v0, v1, -d + .01, CHAR)
        w.b(TRIM, a + .25, b - .25, v0 + .015, v1 - .2, -d, -d + .05, grey(.8), T_BLUEDOOR, "b", True)
        w.b(TRIM, b - .46, b - .40, v0 + .98, v0 + 1.12, -d + .05, -d + .11, WHITE, T_BRASS)
        n, c, r = 8, (a + b) / 2, (b - a) / 2                                                          # segmental lunette
        P = lambda i, k, e=0.0: (c - (r + e) * math.cos(math.pi * i / n), v1 + .02 + (.34 + e * 1.1) * math.sin(math.pi * i / n) * k)
        for i in range(n):
            p, q, s, t = P(i, 0), P(i + 1, 0), P(i + 1, 1), P(i, 1)
            quad(TRIM, [w.p(*p, .02), w.p(*q, .02), w.p(*s, .02), w.p(*t, .02)], WHITE, T_BLUE)
            s2, t2 = P(i + 1, 1, .09), P(i, 1, .09)
            quad(STUC, [w.p(*t, .08), w.p(*s, .08), w.p(*s2, .08), w.p(*t2, .08)], CHAR_L)
            quad(STUC, [w.p(*t2, .08), w.p(*s2, .08), w.p(*s2, 0), w.p(*t2, 0)], CHAR_L)
            quad(STUC, [w.p(*t, .02), w.p(*s, .02), w.p(*s, .08), w.p(*t, .08)], CHAR)
    solid(*[w.xz(u)[0] for u in (a, b)], BASE, v0, w.xz(0, 0)[1], w.xz(0, -d)[1], "FLOOR")


def entry_surround(w):
    """Stucco frontispiece over the doors: stepped ears either side, rising past the floor line into the brick."""
    with part("AV_Trim"):
        d = .13
        for s in (-1, 1):
            e0, e1 = UC + s * 2.50, UC + s * 3.05
            a, b = sorted((e0, e1))
            w.b(STUC, a, b, BASE, 5.34, 0, d, CHAR, skip="b")
            w.b(STUC, a + .07, b - .07, 2.95, 5.05, d, d + .035, CHAR_L)
            a, b = sorted((UC + s * 2.62, UC + s * 3.05))
            w.b(STUC, a, b, 5.34, 5.62, 0, d, CHAR, skip="b")
            a, b = sorted((UC + s * 2.50, UC + s * 1.95))
            w.b(STUC, a, b, AL_H, 5.24, 0, d - .03, CHAR, skip="b")
        w.b(STUC, UC - 1.95, UC + 1.95, AL_H, 5.06, 0, d - .05, CHAR, skip="lr")
        for v in (4.55, 4.72, 4.89):                                                                   # Deco speed lines
            w.b(STUC, UC - 2.45, UC + 2.45, v, v + .07, d - .05, d + .005, CHAR_L)


def signs_belmont(w):
    with part("AV_Signs"):
        cabinet(w, 14.9, 20.2, 2.42, 3.92, .06, .24, S_AVALON)
        cabinet(w, 20.3, 22.9, 2.42, 3.92, .06, .24, S_SCREENS)
        cabinet(w, 22.9, 25.1, 2.42, 3.92, .06, .24, S_CLOWN)
        cabinet(w, AL1 + .58, 35.4, 3.02, 4.08, .10, .30, S_CASTLE)
        cabinet(w, 35.4, w.L + .02, 3.02, 4.08, .10, .30, S_LOTS)
        for i in range(8):                                                                             # lamps in the sign soffit
            u = 31.9 + 1.15 * i
            quad(SIGN, [w.p(u, 3.012, .13), w.p(u + .42, 3.012, .13), w.p(u + .42, 3.012, .27), w.p(u, 3.012, .27)], WHITE, S_LAMP, True)
        for (a, b) in (W1, W2):                                                                        # painted clown panels, clear glass between
            for i in range(3):
                x = a + (b - a) * (i + .5) / 3
                if a < 32 and i != 1:
                    continue                                                                           # leave a view of the machines
                w.q(SIGN, x - .23, x + .23, .95, 2.68, -.150, WHITE, S_VINYL[i], True)
        poster_case(w, 24.55, 25.10, .78, 2.05, S_NICKEL, .0)
        poster_case(w, AL1 + .58, AL1 + 1.0, .95, 2.0, S_NICKEL, .0)
        w.q(SIGN, 11.2, 11.75, 2.02, 2.30, -.13, WHITE, S_OPEN, True)
        w.q(SIGN, UC + 2.57, UC + 2.98, 2.24, 2.43, .135, WHITE, S_NUM, True)
        # marquee cabinet sign: double sided, standing on the marquee with its blue edge to the street
        t = .21
        for s, z0, z1 in ((-1, .30, 2.00), (1, 2.00, .30)):
            f = w.sub((UC + s * t, z0), (UC + s * t, z1))
            cabinet_face(f, 0, f.L, 4.06, 5.70, S_WUNDER)
        w.b(TRIM, UC - t, UC + t, 4.06, 5.70, .30, 2.0, WHITE, T_BLUE, "lr")
        neon([w.p(UC - .24, 4.15, 2.02), w.p(UC - .24, 5.735, 2.02), w.p(UC - .24, 5.735, .34)], S_RED)
        neon([w.p(UC + .24, 4.15, 2.02), w.p(UC + .24, 5.735, 2.02), w.p(UC + .24, 5.735, .34)], S_RED)


def cabinet_face(f, u0, u1, v0, v1, reg, rim=.07):
    f.q(SIGN, u0 + rim, u1 - rim, v0 + rim, v1 - rim, .004, WHITE, reg, True)
    f.b(TRIM, u0, u1, v0, v0 + rim, 0, .03, WHITE, T_BLUE, "b")
    f.b(TRIM, u0, u1, v1 - rim, v1, 0, .03, WHITE, T_BLUE)
    f.b(TRIM, u0, u0 + rim, v0 + rim, v1 - rim, 0, .03, WHITE, T_BLUE, "tb")
    f.b(TRIM, u1 - rim, u1, v0 + rim, v1 - rim, 0, .03, WHITE, T_BLUE, "tb")


def poster_case(w, u0, u1, v0, v1, reg, d=0.0):
    """Glazed, back-lit one-sheet case in a brass frame with a hood."""
    t = .05
    w.q(SIGN, u0 + t, u1 - t, v0 + t, v1 - t, d + .035, WHITE, reg, True)
    frame(w, u0, u1, v0, v1, t, d, d + .09, T_BRASS)
    for a, b in ((u0, -1), (u1, 1)):
        p = [w.p(a, v0, d), w.p(a, v0, d + .09), w.p(a, v1, d + .09), w.p(a, v1, d)]
        quad(TRIM, p if b < 0 else p[::-1], grey(.8), T_BRASS)
    w.b(TRIM, u0 - .03, u1 + .03, v1, v1 + .06, d, d + .14, WHITE, T_BRASS)
    glass(w, u0 + t, u1 - t, v0 + t, v1 - t, d + .07, .15, .12)


def services(w):
    """The air conditioner, meter and conduit by the exit door, and the bike rack by the kerb."""
    with part("AV_Trim"):
        w.b(TRIM, 10.35, 11.65, 2.98, 3.72, .0, .42, grey(.9), T_STEEL, "f")
        w.q(TRIM, 10.35, 11.10, 2.98, 3.72, .42, WHITE, T_FAN, True)
        w.q(TRIM, 11.10, 11.65, 2.98, 3.72, .42, WHITE, T_LOUVER, True)
        for u in (10.45, 11.55):
            tube(w.p(u, 2.72, .02), w.p(u, 2.98, .40), .02, .02, 4, T_IRON)
        w.b(TRIM, 12.15, 12.42, 1.52, 2.00, .075, .22, WHITE, T_STEEL, "f")
        w.q(TRIM, 12.15, 12.42, 1.52, 2.00, .22, WHITE, T_METER, True)
        tube(w.p(12.28, 2.00, .13), w.p(12.28, 4.9, .10), .022, .022, 5, T_GALV)
        tube(w.p(12.28, 4.9, .10), w.p(12.05, 5.3, .22), .03, .03, 5, T_GALV)
        g = lambda u: w.grade(u, 2.9)
        for u in (22.6,):
            a, b, k = w.p(u, g(u), 2.9), w.p(u + .75, g(u + .75), 2.9), V(0, .84, 0)
            for p, q in ((a, a + k), (a + k, b + k), (b + k, b)):
                tube(p, q, .024, .024, 6, T_GALV)


# ------------------------------------------------------------------------------------------------ entry alcove
def build_alcove():
    """Terrazzo lobby porch: half-octagon ticket booth between two pairs of doors, poster cases on the returns."""
    w, v0, d = W_S, fl(UC), AL_D
    L, R = w.sub((AL0, 0), (AL0, -d)), w.sub((AL1, -d), (AL1, 0))
    K = w.sub((AL0, -d), (AL1, -d))
    quad(TRIM, [w.p(AL0, v0, .02), w.p(AL1, v0, .02), w.p(AL1, v0, -d), w.p(AL0, v0, -d)], WHITE, T_TERR, True)
    quad(TRIM, [w.p(AL0, BASE, .02), w.p(AL1, BASE, .02), w.p(AL1, v0, .02), w.p(AL0, v0, .02)], grey(.7), T_STEEL)
    quad(STUC, [w.p(AL0, AL_H, -d), w.p(AL1, AL_H, -d), w.p(AL1, AL_H, 0), w.p(AL0, AL_H, 0)], srgb(232, 222, 200))
    for s in (L, R):
        masonry(s, STUC, v0, AL_H, col=CHAR)
        s.b(TRIM, 0, s.L, v0, v0 + .62, 0, .03, WHITE, T_TILE, "lrb")
    with part("AV_Signs"):
        poster_case(L, .22, 1.02, .98, 2.20, S_POSTER[0])
        poster_case(L, 1.08, 1.84, .98, 2.20, S_POSTER[1])
        poster_case(R, .06, .82, .98, 2.20, S_POSTER[2])
        poster_case(R, .88, 1.68, .98, 2.20, S_POSTER[3])
        K.q(SIGN, .06, K.L - .06, 2.50, 2.86, .05, WHITE, S_ENTER, True)
        for i in range(3):
            for j in range(2):                                                                         # soffit lamps in the porch
                p = w.p(AL0 + .9 + 1.6 * i, AL_H - .004, -.5 - .85 * j)
                bulb(p, (0, -1, 0), .055, S_LAMP)
    with part("AV_Trim"):
        K.b(STUC, 0, K.L, 2.44, AL_H, 0, .045, CHAR_D, skip="lrt")
        K.b(TRIM, 0, K.L, 2.40, 2.47, 0, .09, WHITE, T_BRASS, "lr")
        for a, b in ((.10, 1.66), (K.L - 1.66, K.L - .10)):
            m = (a + b) / 2
            glazed_leaf(K, a + .05, m - .01, v0 + .01, 2.40)
            glazed_leaf(K, m + .01, b - .05, v0 + .01, 2.40, True)
            for x0, x1 in ((a - .10, a + .05), (b - .05, b + .10)):
                K.b(TRIM, x0, x1, v0, 2.40, -.02, .07, grey(1.3), T_IRON, "tb")
        # booth: world (u, d) plan points
        P = [(UC - .74, -d), (UC - .74, -1.36), (UC - .36, -.92), (UC + .36, -.92), (UC + .74, -1.36), (UC + .74, -d)]
        for i, (a, b) in enumerate(zip(P, P[1:])):
            f = w.sub(a, b)
            f.q(TRIM, 0, f.L, v0, 1.08, 0, WHITE, T_TILE)
            f.b(TRIM, -.03, f.L + .03, 1.08, 1.14, -.25, .06, WHITE, T_BRASS, "lr")
            f.b(TRIM, 0, .045, 1.14, 2.12, -.04, .01, WHITE, T_BRASS, "tb")
            f.b(TRIM, f.L - .045, f.L, 1.14, 2.12, -.04, .01, WHITE, T_BRASS, "tb")
            f.b(TRIM, -.03, f.L + .03, 2.12, 2.44, -.05, .05, WHITE, T_BLUE, "lr")
            glass(f, .045, f.L - .045, 1.14, 2.12, -.02, .2, .18)
            if i == 2:
                with part("AV_Signs"):
                    f.q(SIGN, .05, f.L - .05, 2.16, 2.40, .055, WHITE, S_TICKETS, True)
                for s in (-.035, .035):                                                                # brass speaking ring
                    f.b(TRIM, f.L / 2 + s - .012, f.L / 2 + s + .012, 1.50, 1.62, -.02, .012, WHITE, T_BRASS, "lrtb")
        K.q(INT, K.L / 2 - .70, K.L / 2 + .70, 1.10, 2.12, .01, WHITE, I_PANEL, True)                  # lit back of the booth
        K.b(TRIM, K.L / 2 - .70, K.L / 2 + .70, 1.00, 1.09, 0, .80, grey(.8), T_BRASS, "lrb")
        K.b(TRIM, K.L / 2 - .18, K.L / 2 + .10, 1.09, 1.34, .30, .58, grey(1.6), T_IRON)               # ticket machine
        K.b(INT, K.L / 2 + .18, K.L / 2 + .40, 1.09, 1.17, .35, .55, WHITE, I_CHAIR)
    x0, x1, z0, z1 = w.xz(AL0)[0], w.xz(AL1)[0], w.xz(UC, .02)[1], w.xz(UC, -d)[1]
    solid(x0, x1, BASE, v0, z0, z1, "FLOOR")
    solid(w.xz(UC - .74)[0], w.xz(UC + .74)[0], v0, 2.44, w.xz(UC, -.92)[1], z1)


# ------------------------------------------------------------------------------------------------ marquee
def build_marquee():
    """Trapezoid in plan, as the ortho shows. Lettered fascias with separate lamps round every face."""
    w = W_S
    v0, v1 = AL_H + .01, 4.06
    P = [(UC - 2.75, .13), (UC - 1.47, 2.12), (UC + 1.47, 2.12), (UC + 2.75, .13)]
    F = [w.sub(a, b) for a, b in zip(P, P[1:])]
    with part("AV_Marquee"):
        face(TRIM, [w.p(a, v1, b) for a, b in P], [T_STEEL.uv(.1 + .8 * i / 3, .2 + .5 * (i in (1, 2))) for i in range(4)][::1], grey(.6))
        face(TRIM, [w.p(a, v0, b) for a, b in P[::-1]], [T_WHITE.uv(.1 + .8 * i / 3, .2 + .5 * (i in (1, 2))) for i in range(4)], grey(.95))
        for k, f in enumerate(F):
            f.q(SIGN, .0, f.L, v0 + .15, v1 - .15, .0, WHITE, S_FRONT if k == 1 else S_RET[0 if k == 0 else 1], True)
            for a, b in ((v0, v0 + .15), (v1 - .15, v1)):                                               # enamel lamp troughs
                f.b(TRIM, 0, f.L, a, b, 0, .05, WHITE, T_BLUE, "lr")
                n = round(f.L / .165)
                for i in range(n):
                    bulb(f.p(f.L * (i + .5) / n, (a + b) / 2, .05), f.n, .034, S_BULB if i % 3 else S_AMBER)
            for u in (0.03, f.L - .03):                                                                 # corner posts
                f.b(TRIM, u - .03, u + .03, v0 + .15, v1 - .15, 0, .05, WHITE, T_BRASS, "tb")
        for d, half, n in ((.55, 2.15, 9), (1.10, 1.82, 8), (1.65, 1.48, 7)):                           # soffit lamps in rows
            for i in range(n):
                bulb(w.p(UC - half + 2 * half * i / (n - 1), v0 - .002, d), (0, -1, 0), .036, S_BULB if (i + n) % 2 else S_AMBER)
    solid(w.xz(UC - 2.1)[0], w.xz(UC + 2.1)[0], v0, v1, w.xz(UC, 0)[1], w.xz(UC, 2.1)[1])


# ------------------------------------------------------------------------------------------------ blade sign
GLYPH = {"A": [[(0, 0), (.5, 1)], [(.5, 1), (1, 0)], [(.2, .34), (.8, .34)]], "V": [[(0, 1), (.5, 0)], [(.5, 0), (1, 1)]],
         "L": [[(.12, 1), (.12, 0)], [(.06, .05), (.95, .05)]], "N": [[(.06, 0), (.06, 1)], [(.06, 1), (.94, 0)], [(.94, 0), (.94, 1)]]}


def stroke(f, a, b, t, d0, d1, col, tube_reg):
    """Channel-letter stroke with a neon tube down the middle."""
    L = math.hypot(b[0] - a[0], b[1] - a[1])
    px, py = -(b[1] - a[1]) / L * t / 2, (b[0] - a[0]) / L * t / 2
    P = lambda c, k, d: f.p(c[0] + px * k, c[1] + py * k, d)
    quad(TRIM, [P(a, -1, d1), P(b, -1, d1), P(b, 1, d1), P(a, 1, d1)], col, T_WHITE)
    quad(TRIM, [P(a, -1, d0), P(b, -1, d0), P(b, -1, d1), P(a, -1, d1)], mul(col, .8), T_WHITE)
    quad(TRIM, [P(b, 1, d0), P(a, 1, d0), P(a, 1, d1), P(b, 1, d1)], mul(col, .8), T_WHITE)
    for c, e in ((a, 1), (b, -1)):
        q = [P(c, 1, d0), P(c, -1, d0), P(c, -1, d1), P(c, 1, d1)]
        quad(TRIM, q if e > 0 else q[::-1], mul(col, .8), T_WHITE)
    neon([P(a, 0, d1 + .022), P(b, 0, d1 + .022)], tube_reg, .015)


def build_blade():
    """AVALON in six enamel boxes climbing out over the sidewalk, neon letters both sides, neon rings on the street edge."""
    w, n, h = W_S, 6, .752
    v_bot, t, wide = TOP - .03 - n * h, .15, .80
    with part("AV_Blade"):
        for i, ch in enumerate("NOLAVA"):
            z0 = .52 + .112 * i
            z1, v0 = z0 + wide, v_bot + h * i
            v1 = v0 + h - .03
            w.b(TRIM, UC - t, UC + t, v0, v1, z0, z1, WHITE, T_BLUE)
            for s in (-1, 1):
                f = w.sub((UC + s * t, z0), (UC + s * t, z1)) if s < 0 else w.sub((UC + s * t, z1), (UC + s * t, z0))
                for v in (v0, v1 - .025):                                                              # pale edge line on each box
                    f.q(TRIM, 0, wide, v, v + .025, .004, srgb(120, 200, 255), T_WHITE)
                a, b, lo, hi = .17, wide - .17, v0 + .10, v1 - .10
                M = lambda q: (a + (b - a) * q[0], lo + (hi - lo) * q[1])
                if ch == "O":
                    c, e, N = (a + b) / 2, (lo + hi) / 2, 10
                    ring = [(c + .225 * math.cos(2 * math.pi * k / N), e + (hi - lo) / 2 * .97 * math.sin(2 * math.pi * k / N)) for k in range(N)]
                    for k in range(N):
                        stroke(f, ring[k], ring[(k + 1) % N], .085, 0, .05, WHITE, S_PINK)
                else:
                    for k, (p, q) in enumerate(GLYPH[ch]):
                        stroke(f, M(p), M(q), .088, 0, .05 - .004 * k, WHITE, S_PINK)
            for j in range(3):                                                                         # neon rings round the outer edge
                v = v0 + h * (.24 + .24 * j)
                neon([w.p(UC - t - .03, v, z1 - .16), w.p(UC - t - .03, v, z1 + .05), w.p(UC - .07, v, z1 + .15), w.p(UC + .07, v, z1 + .15),
                      w.p(UC + t + .03, v, z1 + .05), w.p(UC + t + .03, v, z1 - .16)], S_CYAN)
        zt = .52 + .112 * 5
        w.b(TRIM, UC - t - .03, UC + t + .03, TOP - .06, TOP, zt - .03, zt + wide + .03, srgb(120, 200, 255), T_WHITE)
        neon([w.p(UC, v_bot - .05, .56), w.p(UC, v_bot - .05, 1.28)], S_CYAN)
        for v, z, u in ((5.98, .55, .0), (7.05, .70, .0), (8.05, .84, .0), (9.25, 1.02, .0)):          # steel outriggers
            tube(w.p(UC + u, v, 0), w.p(UC + u, v, z), .035, .035, 4, T_IRON)
        for s in (-1, 1):                                                                              # guy rods to the parapet
            tube(w.p(UC + s * 1.6, 8.9, .02), w.p(UC + s * .12, 10.1, 1.3), .012, .012, 3, T_IRON)
        tube(w.p(UC - .55, 5.1, .16), w.p(UC - .55, 8.0, .10), .03, .03, 5, T_GALV)
    solid(w.xz(UC - t)[0], w.xz(UC + t)[0], 4.06, TOP, w.xz(UC, .5)[1], w.xz(UC, 1.9)[1])


def build_parapet_centre():
    """Brick steps and the blue scrolled pediment behind the blade."""
    w = W_S
    with part("AV_Shell"):
        for a, b, v in ((UC - 3.0, UC + 3.0, PAR + .30), (UC - 1.75, UC + 1.75, PAR + .52)):
            w.b(BRICK, a, b, PAR if v < PAR + .4 else PAR + .30, v, -.30, .0, WHITE, skip="b")
        for a, b in ((UC - 3.0, UC - 1.75), (UC + 1.75, UC + 3.0)):
            coping(w, PAR + .30, a - .03, b + .03)
        for a, b in ((UC - 1.75, UC - 1.2), (UC + 1.2, UC + 1.75)):
            coping(w, PAR + .52, a - .03, b + .03)
    half = [(1.20, .16), (.98, .16), (.90, .24), (.78, .29), (.60, .30), (.54, .44), (.42, .52), (.26, .55), (0, .55)]
    pts = [(-a, b) for a, b in half] + [(a, b) for a, b in half[::-1][1:]]
    b0 = PAR + .52
    with part("AV_Trim"):
        for (a, p), (b, q) in zip(pts, pts[1:]):
            A = lambda x: .1 + .8 * (x + 1.2) / 2.4
            for d, s in ((.07, 1), (-.25, -1)):
                c = [w.p(UC + a, b0, d), w.p(UC + b, b0, d), w.p(UC + b, b0 + q, d), w.p(UC + a, b0 + p, d)]
                t = [T_PED.uv(A(a), .05), T_PED.uv(A(b), .05), T_PED.uv(A(b), .1 + q), T_PED.uv(A(a), .1 + p)]
                face(TRIM, c if s > 0 else c[::-1], t if s > 0 else t[::-1], WHITE if s > 0 else grey(.6))
            for e0, e1, d0, d1, up in ((0, .06, .07, .13, 0), (.06, .06, .13, -.29, 1)):                # metal cap follows the scroll
                if up:
                    quad(TRIM, [w.p(UC + a, b0 + p + e0, d0), w.p(UC + b, b0 + q + e0, d0), w.p(UC + b, b0 + q + e0, d1), w.p(UC + a, b0 + p + e0, d1)], grey(1.5), T_IRON)
                else:
                    quad(TRIM, [w.p(UC + a, b0 + p, d1), w.p(UC + b, b0 + q, d1), w.p(UC + b, b0 + q + e1, d1), w.p(UC + a, b0 + p + e1, d1)], grey(1.5), T_IRON)
                    quad(TRIM, [w.p(UC + a, b0 + p, d0), w.p(UC + b, b0 + q, d0), w.p(UC + b, b0 + q, d1), w.p(UC + a, b0 + p, d1)], grey(.9), T_IRON)
        for s in (-1, 1):
            e = w.sub((UC + s * 1.2, .07 if s > 0 else -.25), (UC + s * 1.2, -.25 if s > 0 else .07))
            e.q(TRIM, 0, e.L, b0, b0 + .22, 0, grey(.8), T_PED)
        w.b(TRIM, UC - .16, UC + .16, b0 + .10, b0 + .42, .07, .11, WHITE, T_BLUE)


# ------------------------------------------------------------------------------------------------ 35th Avenue and the rest
def build_35th():
    w = W_E
    g = lambda u: fl(u, w)
    lo = [(*E_SHOW, .72, 2.85), (*E_DBL, g(9.5), 2.45), (*E_DR, g(15.6), 2.40), (*E_WIN, 1.35, 2.62)]
    up = openings(SINGLES_E, DOUBLES_E)
    masonry(w, STUC, BASE, GF, lo, col=CHAR)
    masonry(w, BRICK, GF, PAR, up)
    w.b(STUC, 0, w.L, GF - .05, GF + .06, 0, .10, CHAR_L, skip="r")
    for h in up:
        sash(w, h)
    belt_courses(w)
    cornice(w)
    shopfront(w, *E_SHOW, .72, 2.85, lights=2)
    with part("AV_Trim"):
        w.b(STUC, 0, .40, BASE, 2.98, 0, .075, CHAR, skip="b")
        for u in (4.9, 12.6, 20.4, 25.0):
            w.b(STUC, u - .22, u + .22, BASE, GF - .05, 0, .06, CHAR, skip="bt")
        w.b(STUC, E_SHOW[0] - .05, E_SHOW[1] + .05, .58, .70, 0, .11, CHAR_L)
        # double scene door and single door under shed awnings, then a steel window
        a, b = E_DBL
        reveal(w, (a, b, g(9.5), 2.45), .22, STUC, CHAR)
        m = (a + b) / 2
        for x0, x1 in ((a + .06, m - .006), (m + .006, b - .06)):
            w.b(TRIM, x0, x1, g(9.5) + .015, 2.39, -.22, -.15, WHITE, T_BLUEDOOR, "lrb", True)
        w.b(TRIM, m + .08, m + .13, 1.2, 1.45, -.15, -.09, WHITE, T_STEEL)
        frame(w, a, b, g(9.5), 2.45, .06, -.22, -.10, T_BLUE, sill=False)
        a, b = E_DR
        reveal(w, (a, b, g(15.6), 2.40), .22, STUC, CHAR)
        w.b(TRIM, a + .06, b - .06, g(15.6) + .015, 2.34, -.22, -.15, WHITE, T_BLUEDOOR, "lrb", True)
        frame(w, a, b, g(15.6), 2.40, .06, -.22, -.10, T_BLUE, sill=False)
        a, b = E_WIN
        reveal(w, (a, b, 1.35, 2.62), .18, STUC, CHAR)
        frame(w, a, b, 1.35, 2.62, .05, -.18, -.08, T_IRON)
        for i in (1, 2):
            u = a + (b - a) * i / 3
            w.b(TRIM, u - .015, u + .015, 1.40, 2.57, -.16, -.10, WHITE, T_IRON, "tb")
        w.b(TRIM, a + .05, b - .05, 1.97, 2.00, -.16, -.10, WHITE, T_IRON, "lr")
        w.q(INT, a, b, 1.35, 2.62, -.175, grey(.5), I_ROOM[3], True)
        for a, b in ((7.75, 13.2), (14.5, 19.3)):
            awning(w, a, b, 2.72, 3.36, .95)
        for u in (20.9, 28.6):                                                                         # downpipes
            tube(w.p(u, w.grade(u), .10), w.p(u, CORB0, .10), .045, .045, 6, T_GALV)
        for u in (11.6, 17.0, 24.0):                                                                   # wall packs
            w.b(TRIM, u - .14, u + .14, 3.55, 3.80, 0, .16, grey(1.3), T_IRON, "b")
            quad(SIGN, [w.p(u - .12, 3.55, .02), w.p(u + .12, 3.55, .02), w.p(u + .12, 3.55, .15), w.p(u - .12, 3.55, .15)], WHITE, S_LAMP, True)
    with part("AV_Signs"):
        cabinet(w, -.02, 4.55, 3.02, 4.08, .10, .30, S_E35)
        for i in range(2):
            x = E_SHOW[0] + (E_SHOW[1] - E_SHOW[0]) * (.25 + .5 * i)
            w.q(SIGN, x - .25, x + .25, .98, 2.60, -.150, WHITE, S_VINYL[i], True)


def awning(w, a, b, v0, v1, out):
    """Shingled shed canopy with a drop edge and raking ends."""
    quad(TRIM, [w.p(a, v0 + .10, out), w.p(b, v0 + .10, out), w.p(b, v1, 0), w.p(a, v1, 0)], WHITE, T_AWN)
    quad(TRIM, [w.p(a, v0, out), w.p(b, v0, out), w.p(b, v0 + .10, out), w.p(a, v0 + .10, out)], grey(.8), T_AWN)
    quad(TRIM, [w.p(a, v0 + .02, 0), w.p(b, v0 + .02, 0), w.p(b, v0, out), w.p(a, v0, out)], grey(.5), T_AWN)
    for u, s in ((a, 1), (b, -1)):
        p = [w.p(u, v0, 0), w.p(u, v0, out), w.p(u, v0 + .10, out), w.p(u, v1, 0)]
        face(TRIM, p if s > 0 else p[::-1], [T_AWN.uv(.1, .1), T_AWN.uv(.6, .1), T_AWN.uv(.6, .2), T_AWN.uv(.1, .6)][::s], grey(.7))
    n = max(2, round((b - a) / 1.6))
    for i in range(n + 1):
        u = a + .06 + (b - a - .12) * i / n
        tube(w.p(u, v0 + .03, out - .05), w.p(u, v0 - .32, .02), .018, .018, 4, T_IRON)


def build_rear():
    """Party, yard and light-well walls: common brick, plain coping. Interpretation throughout."""
    tone = srgb(206, 190, 170)
    n = W_N1
    hs = openings([2.2, 7.9], [5.0])
    masonry(n, STUC, BASE, GF, col=CHAR)
    masonry(n, BRICK, GF, PAR, hs)
    for h in hs:
        sash(n, h)
    masonry(W_N1W, BRICK, BASE, PAR, col=tone)
    # auditorium: blank yard wall with piers, an exit door and a duct
    a = W_N2
    masonry(a, BRICK, BASE, AUD_P, col=tone)
    for i in range(6):
        u = .5 + (a.L - 1.0) * i / 5
        a.b(BRICK, u - .22, u + .22, BASE, AUD_P - .30, 0, .09, tone, skip="b")
    with part("AV_Trim"):
        g = a.grade(9.0)
        a.b(TRIM, 8.5, 9.5, g, g + 2.1, 0, .05, WHITE, T_DOOR, "b", True)
        a.b(TRIM, 8.3, 9.7, g + 2.25, g + 2.33, 0, .6, grey(1.4), T_IRON)
        a.b(TRIM, 16.0, 16.7, 1.2, AUD_P + .5, 0, .45, WHITE, T_GALV)
        a.b(TRIM, 22.5, 23.5, 3.6, 4.3, 0, .05, WHITE, T_LOUVER, fit=True)
    # west side, stepping down behind the Belmont wing
    for i, w in enumerate(W_W):
        if w.L < .6:                                                                                   # the surveyed 0.4 m jogs
            main = i == 3
            masonry(w, BRICK, BASE, PAR if main else AUD_P, col=tone)
        elif i == 0:
            masonry(w, BRICK, BASE, AUD_P, col=tone)
        elif i == 2:
            cut = w.L - (FOOT[0][1] - Z_N)                                                             # where the two-storey wing begins
            hs = [(cut + 3.0, cut + 4.06, SILL, HEAD, False), (cut + 6.6, cut + 7.66, SILL, HEAD, False)]
            masonry(w, BRICK, BASE, AUD_P, u1=cut, col=tone)
            masonry(w, BRICK, BASE, PAR, hs, u0=cut, col=tone)
            for h in hs:
                sash(w, h)
        else:
            masonry(w, BRICK, BASE, PAR, col=tone)
            cornice(w, w.L - 1.2, w.L)
    for w, hs in ((W_SN, openings([6.0, 10.5, 15.0, 19.5, 24.0, 28.0], [])), (W_EW, openings([2.0, 5.4, 8.8], []))):
        masonry(w, BRICK, WELL if w is W_SN else AUD - .1, PAR, hs, col=tone)
        for h in hs:
            sash(w, h, .8, False)
    masonry(W_EW, BRICK, WELL, AUD - .1, col=tone)
    masonry(W_AS, BRICK, WELL, AUD_P, col=tone)
    masonry(W_AE, BRICK, WELL, AUD_P, col=tone)


# ------------------------------------------------------------------------------------------------ roofs
def deck(x0, x1, z0, z1, v, col):
    quad(ROOFM, [(x0, B + v, z1), (x1, B + v, z1), (x1, B + v, z0), (x0, B + v, z0)], col)


def build_roof():
    """Positions of skylights, hatches, vents and the penthouse are read off the 2024 ortho."""
    OX = lambda px: W_S.o[0] + (px - 197) / 14.25
    OZ = lambda py: W_S.o[2] - (652 - py) / 14.2
    xe, zs, zn = FOOT[3][0], FOOT[2][1], FOOT[6][1]
    pale, white = srgb(206, 206, 204), srgb(252, 252, 250)
    with part("AV_Roof"):
        xj, zj = FOOT[1][0] + .1, FOOT[0][1]                                                           # the SW corner steps in 0.4 m
        deck(X_W + .1, xe - .05, Z_N, zj, ROOF, pale)
        deck(xj, xe - .05, zj, zs - .05, ROOF, pale)
        deck(X_E, xe - .05, zn + .05, Z_N, ROOF, pale)
        zr, y0, y1 = FOOT[10][1], B + AUD, B + AUD + .18                                               # the auditorium deck falls from a low ridge
        x0, x1 = FOOT[10][0] + .1, X_A - .05
        quad(ROOFM, [(X_W + .1, y0, Z_A - .05), (x1, y0, Z_A - .05), (x1, y1, zr), (X_W + .1, y1, zr)], white)
        quad(ROOFM, [(x0, y1, zr), (x1, y1, zr), (x1, y0, FOOT[8][1] + .1), (x0, y0, FOOT[9][1] + .1)], white)
        deck(X_W + .1, X_E, Z_A, Z_N, WELL, pale)
        deck(X_A, X_E, FOOT[8][1], Z_A, WELL, pale)
        # inner faces and copings of the parapets
        for w, v, r in ((W_S, PAR, ROOF), (W_E, PAR, ROOF), (W_N1, PAR, ROOF), (W_N1W, PAR, ROOF), (W_SN, PAR, ROOF), (W_EW, PAR, ROOF),
                        (W_W[3], PAR, ROOF), (W_W[4], PAR, ROOF), (W_N2, AUD_P, AUD), (W_W[0], AUD_P, AUD), (W_W[1], AUD_P, AUD),
                        (W_AS, AUD_P, AUD), (W_AE, AUD_P, AUD)):
            wall_in = w.sub((w.L, -.28), (0, -.28))
            if w.L > .6:
                wall_in.q(ROOFM, 0, w.L, r, v, 0, grey(.85))
            if w is W_S:
                coping(w, v, None, UC - 3.0)
                coping(w, v, UC + 3.0, None)
            else:
                coping(w, v)
        w = W_W[2]
        cut = w.L - (FOOT[0][1] - Z_N)
        for a, b, v, r in ((0, cut, AUD_P, AUD), (cut, w.L, PAR, ROOF)):
            w.sub((b, -.28), (a, -.28)).q(ROOFM, 0, b - a, r, v, 0, grey(.85))
            coping(w, v, a, b)
    with part("AV_RoofPlant"):
        for px, py, sx, sz in ((705, 540, 1.5, 4.3), (705, 296, 1.35, 2.2), (726, 417, .9, .9)):        # skylights
            x, z = OX(px), OZ(py)
            box(TRIM, (x, ROOF + .15, z), (sx, .30, sz), WHITE, skip="bt", reg=T_GALV)
            quad(TRIM, [(x - sx / 2, B + ROOF + .30, z + sz / 2), (x, B + ROOF + .52, z + sz / 2), (x, B + ROOF + .52, z - sz / 2), (x - sx / 2, B + ROOF + .30, z - sz / 2)], WHITE, T_WHITE)
            quad(TRIM, [(x, B + ROOF + .52, z + sz / 2), (x + sx / 2, B + ROOF + .30, z + sz / 2), (x + sx / 2, B + ROOF + .30, z - sz / 2), (x, B + ROOF + .52, z - sz / 2)], WHITE, T_WHITE)
            for s in (1, -1):
                e = z + s * sz / 2
                p = [(x - s * sx / 2, B + ROOF + .30, e), (x + s * sx / 2, B + ROOF + .30, e), (x, B + ROOF + .52, e)]
                face(TRIM, p, [T_WHITE.uv(.2, .2), T_WHITE.uv(.8, .2), T_WHITE.uv(.5, .4)], WHITE)
        for px, py, sx, sz in ((673, 477, 1.3, 4.2), (423, 500, .8, 1.0), (554, 500, .8, 1.0), (361, 516, 1.9, .8), (522, 516, 1.9, .8), (379, 567, 1.9, .8), (543, 567, 1.9, .8)):
            box(TRIM, (OX(px), ROOF + .14, OZ(py)), (sx, .28, sz), grey(1.4), skip="b", reg=T_IRON)
        for px, py in ((283, 482), (441, 482), (603, 484), (293, 600), (460, 603), (632, 601), (704, 325), (704, 398)):    # paired flues
            x, z = OX(px), OZ(py)
            tube((x, B + ROOF, z), (x, B + ROOF + .55, z), .07, .07, 6, T_GALV)
            tube((x - .05, B + ROOF + .58, z - .5), (x - .05, B + ROOF + .58, z + .5), .10, .10, 6, T_GALV, cap=True)
        for px, py in ((725, 363), (335, 464), (596, 538), (310, 618), (563, 622)):
            lathe(OX(px), OZ(py), [(.22, ROOF), (.22, ROOF + .35), (.34, ROOF + .42), (.10, ROOF + .62)], 7, T_GALV)
        x, z = OX(238), OZ(577)                                                                        # stair penthouse
        box(STUC, (x, ROOF + .85, z), (3.6, 1.70, 3.8), srgb(206, 200, 188), skip="b")
        box(TRIM, (x, ROOF + 1.73, z), (3.75, .07, 3.95), grey(1.5), skip="b", reg=T_IRON)
        quad(TRIM, [(x + 1.81, B + ROOF + .05, z + .5), (x + 1.81, B + ROOF + .05, z - .4), (x + 1.81, B + ROOF + 1.65, z - .4), (x + 1.81, B + ROOF + 1.65, z + .5)], WHITE, T_DOOR, True)
        x, z = OX(345), OZ(280)                                                                        # auditorium air handler and its two ducts
        box(TRIM, (x, AUD + .85, z), (2.6, 1.35, 1.9), WHITE, skip="b", reg=T_GALV)
        quad(TRIM, [(x - 1.1, B + AUD + .4, z + .955), (x + 1.1, B + AUD + .4, z + .955), (x + 1.1, B + AUD + 1.4, z + .955), (x - 1.1, B + AUD + 1.4, z + .955)], WHITE, T_LOUVER, True)
        box(TRIM, (x + .2, AUD + .48, z + 2.4), (5.6, .6, .8), WHITE, skip="b", reg=T_GALV)
        for s in (-1, 1):
            box(TRIM, (x + .2 + s * 3.3, AUD + .46, z + 3.1), (2.2, .55, .7), WHITE, yaw=s * -.75, skip="b", reg=T_GALV)
        for px, py, s in ((518, 275, 1.1), (490, 308, .9), (475, 285, .7), (560, 338, .7)):
            x, z = OX(px), OZ(py)
            box(TRIM, (x, AUD + .14 + s / 2, z), (s * 1.1, s, s), WHITE, skip="b", reg=T_GALV)
            quad(TRIM, [(x - s * .45, B + AUD + .15 + s, z + s * .4), (x + s * .45, B + AUD + .15 + s, z + s * .4), (x + s * .45, B + AUD + .15 + s, z - s * .4), (x - s * .45, B + AUD + .15 + s, z - s * .4)], WHITE, T_FAN, True)


# ------------------------------------------------------------------------------------------------ rooms behind the glass
def arcade(u, d, yaw, k):
    """Upright cabinet, generic artwork: coin door, raked panel, hooded screen, lit marquee."""
    o, R, hw = W_S.p(u, FLA, d), rot_y(yaw), .33
    P = lambda x, y, z: o + R @ V(x, y, z)
    prof = [(.30, 0), (.30, .80), (.44, .90), (.42, .98), (.14, 1.08), (.02, 1.50), (.27, 1.60), (.27, 1.84), (-.36, 1.84), (-.36, 0)]
    skin = [(I_COIN, WHITE), (I_DARK, grey(1.5)), (I_DARK, grey(2)), (I_PANEL, grey(.55)), (I_SCREEN[k % 6], WHITE), (I_DARK, WHITE), (I_TOPS[k % 6], WHITE), (I_DARK, grey(1.5))]
    for (a, b), (c, e), (reg, col) in zip(prof, prof[1:], skin):
        quad(INT, [P(-hw, b, a), P(hw, b, a), P(hw, e, c), P(-hw, e, c)], col, reg, True)
    quad(INT, [P(hw, 0, -.36), P(-hw, 0, -.36), P(-hw, 1.84, -.36), P(hw, 1.84, -.36)], grey(1.5), I_DARK, True)
    r = I_SIDE[k % 3]
    for s in (-1, 1):
        for poly in ([(-.36, 0), (.30, 0), (.30, .80), (-.36, .80)], [(-.36, .80), (.30, .80), (.44, .90), (.42, .98), (-.36, .98)],
                     [(-.36, .98), (.42, .98), (.14, 1.08), (.02, 1.50), (-.36, 1.50)], [(-.36, 1.50), (.02, 1.50), (.27, 1.60), (.27, 1.84), (-.36, 1.84)]):
            p = [P(s * hw, y, z) for z, y in poly]
            t = [r.uv((z + .36) / .8, y / 1.84) for z, y in poly]
            face(INT, p if s < 0 else p[::-1], t if s < 0 else t[::-1])
    bk = V(0, .02, 0)
    tube(P(-.10, .955, .32), P(-.10, .955, .32) + bk * 4, .012, .018, 4, S_RED, mat=SIGN)


def skeeball(u, d):
    """Alley-roller lane seen end on, scoring rings lit at the back."""
    w = W_S
    w.b(INT, u - .38, u + .38, FLA, FLA + .62, d - 2.6, d, WHITE, I_WOOD, "b")
    w.b(INT, u - .38, u + .38, FLA + .62, FLA + 2.05, d - 2.7, d - 1.9, WHITE, I_SKEE, "b", True)
    for s in (-1, 1):
        w.b(INT, u + s * .36 - .03, u + s * .36 + .03, FLA + .62, FLA + .80, d - 1.9, d, WHITE, I_DARK, "b")


def room(w, u0, u1, d0, d1, v0, v1, back, left=None, right=None, floor=None):
    """Open-fronted lit box."""
    quad(INT, [w.p(u0, v0, d1), w.p(u1, v0, d1), w.p(u1, v1, d1), w.p(u0, v1, d1)], WHITE, back, True)
    quad(INT, [w.p(u0, v0, d0), w.p(u0, v0, d1), w.p(u0, v1, d1), w.p(u0, v1, d0)], grey(.8), left or back, True)
    quad(INT, [w.p(u1, v0, d1), w.p(u1, v0, d0), w.p(u1, v1, d0), w.p(u1, v1, d1)], grey(.8), right or back, True)
    nu, nd = max(1, math.ceil((u1 - u0) / 3.0)), max(1, math.ceil((d0 - d1) / 3.0))
    for i in range(nu):
        for j in range(nd):
            a, b = u0 + (u1 - u0) * i / nu, u0 + (u1 - u0) * (i + 1) / nu
            c, e = d0 + (d1 - d0) * j / nd, d0 + (d1 - d0) * (j + 1) / nd
            quad(INT, [w.p(a, v0, c), w.p(b, v0, c), w.p(b, v0, e), w.p(a, v0, e)], WHITE, floor or I_CARPET, True)
            quad(INT, [w.p(a, v1, e), w.p(b, v1, e), w.p(b, v1, c), w.p(a, v1, c)], WHITE, I_CEIL, True)


FLA = .12                                              # indoor floor, reset in build_interior()


def build_interior():
    global FLA
    w, FLA = W_S, fl(UC)
    with part("AV_Interior"):
        room(w, 23.6, 40.0, -.28, -8.2, FLA - .012, 3.45, I_WALL)                                       # carpet a shade under the terrazzo
        for a, b in (((AL0 - .1, -2.0), (AL0 - .1, -.3)), ((AL1 + .1, -.3), (AL1 + .1, -2.0)),         # backs of the porch and doorway walls
                     ((ARCH[0] - .1, -1.3), (ARCH[0] - .1, -.3)), ((ARCH[1] + .1, -.3), (ARCH[1] + .1, -1.3))):
            s = w.sub(a, b)
            s.q(INT, 0, s.L, FLA, 3.45, 0, grey(.7), I_WALL, True)
        # snack bar straight behind the doors
        w.q(INT, 24.9, 31.4, FLA, 3.25, -8.1, WHITE, I_SNACK, True)
        w.b(INT, 25.6, 30.8, FLA, FLA + 1.05, -6.9, -6.1, grey(.9), I_CHAIR, "b")
        w.b(INT, 25.5, 30.9, FLA + 1.05, FLA + 1.11, -7.0, -6.0, WHITE, I_CHAIR, "b")
        for u in (26.2, 27.0):                                                                         # popcorn machine, register
            w.b(INT, u - .28, u + .28, FLA + 1.11, FLA + (1.85 if u < 26.5 else 1.45), -6.75, -6.25, WHITE, I_PANEL if u < 26.5 else I_DARK, "b", u < 26.5)
        k = 0
        for u, d, yaw in ((32.0, -2.3, .25), (32.75, -2.15, .10), (33.5, -2.3, -.15), (31.55, -3.6, .9), (37.2, -2.4, .25), (37.95, -2.25, .05), (38.7, -2.35, -.12),
                          (39.35, -3.6, -1.1), (39.35, -4.4, -1.35), (24.25, -4.2, 1.35), (24.25, -5.0, 1.5), (24.25, -5.8, 1.57), (31.9, -5.2, -.8), (32.5, -5.7, -.5)):
            arcade(u, d, yaw, k)
            k += 1
        for i in range(4):
            skeeball(34.2 + .86 * i, -5.2)
        for u in (26.2, 30.2, 33.0, 36.0, 38.6):                                                       # neon strips and lamps on the ceiling
            neon([w.p(u, 3.38, -.9), w.p(u, 3.38, -7.6)], S_PINK if u % 2 > 1 or u == 33.0 else S_CYAN, .03)
        for u in (25.8, 28.2, 30.6, 34.5, 37.4):
            w.b(INT, u - .30, u + .30, 3.37, 3.43, -4.4, -3.2, WHITE, I_GLOW, "t")
        # cafe: red chairs, small tables and the fig in the window
        room(w, .42, 12.3, -.28, -6.4, FLA - .012, 3.2, I_CAFE, floor=I_WOOD)
        w.b(INT, 4.4, 9.4, FLA, FLA + 1.02, -5.2, -4.6, WHITE, I_WOOD, "b")
        w.b(INT, 4.3, 9.5, FLA + 1.02, FLA + 1.08, -5.3, -4.5, grey(.6), I_DARK, "b")
        for u in (4.1, 8.3, 10.5):
            c = w.p(u, 0, -1.35)
            lathe(c[0], c[2], [(.20, FLA), (.035, FLA + .06), (.035, FLA + .70)], 6, T_IRON, cap=False)
            lathe(c[0], c[2], [(.36, FLA + .70), (.36, FLA + .74)], 9, T_BRASS)
            for s in (-1, 1):
                chair(u + s * .62, -1.35, -s * math.pi / 2)
        for u in (1.6, 4.2, 6.6, 9.0, 11.2):
            p = w.p(u, 0, -2.2)
            tube(w.p(u, 3.2, -2.2), w.p(u, 2.72, -2.2), .008, .008, 3, T_IRON)
            lathe(p[0], p[2], [(.16, 2.50), (.05, 2.72)], 7, T_BRASS, cap=False)
            lathe(p[0], p[2], [(.02, 2.44), (.07, 2.50), (.05, 2.58)], 6, S_LAMP, cap=False, mat=SIGN)
        fig(11.55, -.75)



def chair(u, d, yaw):
    o, R = W_S.p(u, FLA, d), rot_y(yaw)
    c = lambda x, y, z: (lambda q: (q[0], q[1] - B, q[2]))(o + R @ V(x, y, z))
    box(INT, c(0, .45, 0), (.42, .04, .42), WHITE, yaw, "", I_CHAIR)
    for v in (.66, .86):
        box(INT, c(0, v, -.20), (.42, .10, .03), WHITE, yaw, "b", I_CHAIR)
    for x in (-.19, .19):
        tube(o + R @ V(x, 0, -.20), o + R @ V(x, .92, -.20), .014, .014, 3, I_CHAIR, mat=INT)
        tube(o + R @ V(x, 0, .19), o + R @ V(x, .45, .19), .014, .014, 3, I_CHAIR, mat=INT)


def fig(u, d):
    c = W_S.p(u, FLA, d)
    lathe(c[0], c[2], [(.13, FLA), (.19, FLA + .36)], 8, T_AWN)
    tube(c + V(0, .3, 0), c + V(.03, 1.1, 0), .022, .012, 4, T_AWN)
    g = random.Random(11)
    for i in range(34):
        a, h, r = g.uniform(0, 6.283), g.uniform(.65, 1.85), g.uniform(.05, .34)
        p = c + V(r * math.cos(a), h, r * math.sin(a) * .6)
        s, t = V(math.cos(a), g.uniform(-.5, .5), math.sin(a)) * .12, V(-math.sin(a), .5, math.cos(a)) * .09
        q = [p - s, p - t, p + s, p + t]
        k = grey(g.uniform(.7, 1.2))
        quad(TRIM, q, k, T_LEAF, True)
        quad(TRIM, q[::-1], k, T_LEAF, True)


# ------------------------------------------------------------------------------------------------ colliders and assembly
def colliders():
    """Sealed shell: only the street recesses are open. Everything is axis-aligned to within 3 cm of the survey."""
    X = lambda u: W_S.xz(u)[0]
    zs, zi = FOOT[2][1], FOOT[2][1] - AL_D                                                             # street face and back of the porch
    solid(X_W, X_E, BASE, ROOF, Z_N, zi)                                                               # Belmont wing behind the recesses
    solid(X_E, FOOT[3][0], BASE, ROOF, FOOT[6][1], zi)                                                 # 35th Ave wing
    solid(X_W, X_A, BASE, AUD + .1, FOOT[9][1], Z_A)                                                   # auditorium
    solid(X_W, X_E, BASE, WELL, Z_A, Z_N)
    solid(X_A, X_E, BASE, WELL, FOOT[8][1], Z_A)
    gaps = [(*CAFE_DOOR, .55, 2.56), (*EXIT, .75, 2.50), (AL0, AL1, AL_D, AL_H), (*ARCH, 1.15, 2.60)]
    u = 0.0
    for a, b, d, h in gaps:
        solid(X(u), X(a), BASE, ROOF, zi, zs)
        solid(X(a), X(b), h, ROOF, zi, zs)
        if d < AL_D:
            solid(X(a), X(b), BASE, h, zi, zs - d)
        u = b
    solid(X(u), X(W_S.L), BASE, ROOF, zi, zs)
    solid(X(0), X(W_S.L), ROOF, PAR + .07, zs - .32, zs)                                               # parapets
    solid(X(UC - 1.75), X(UC + 1.75), PAR, PAR + 1.1, zs - .32, zs)
    solid(FOOT[3][0] - .32, FOOT[3][0], ROOF, PAR + .07, FOOT[6][1], zs)
    solid(X_W, X_W + .32, ROOF, PAR + .07, Z_N, zs)
    solid(X_W, X_E, ROOF, PAR + .07, Z_N, Z_N + .32)
    solid(X_E, X_E + .32, ROOF, PAR + .07, FOOT[6][1], Z_N)
    solid(X_E, FOOT[6][0], ROOF, PAR + .07, FOOT[6][1], FOOT[6][1] + .32)
    p = W_S.o[0] + (238 - 197) / 14.25, W_S.o[2] - (652 - 577) / 14.2
    solid(p[0] - 1.8, p[0] + 1.8, ROOF, ROOF + 1.77, p[1] - 1.9, p[1] + 1.9)                           # penthouse
    r0, r1, g = W_S.xz(22.57, 2.9), W_S.xz(23.38, 2.9), W_S.grade(23, 2.9)
    solid(r0[0], r1[0], g, g + .86, r0[1] - .05, r0[1] + .05)                                          # bike rack


def clean():
    """Drop degenerate and repeated faces: both have crashed from_pydata() + normals in Blender 5.3."""
    dropped = 0
    for b in BUCKETS.values():
        f, s, seen = [], [], set()
        for q, sm in zip(b.f, b.s):
            r = []
            for i in q:                                # collapse coincident neighbours, keep the winding
                if not r or math.dist(b.v[i], b.v[r[-1]]) > 1e-5:
                    r.append(i)
            while len(r) > 1 and math.dist(b.v[r[0]], b.v[r[-1]]) <= 1e-5:
                r.pop()
            p = np.array([b.v[i] for i in r])
            area = np.linalg.norm(sum((np.cross(p[i] - p[0], p[i + 1] - p[0]) for i in range(1, len(r) - 1)), V(0, 0, 0))) / 2 if len(r) > 2 else 0
            k = tuple(tuple(np.round(c, 4)) for c in p)
            m = k.index(min(k)) if k else 0
            k = k[m:] + k[:m]                          # same corners in the same turning order, so leaf backs survive
            if area < 1e-7 or k in seen:
                dropped += 1
                continue
            seen.add(k)
            f.append(tuple(r))
            s.append(sm)
        b.f, b.s = f, s
    return dropped


def build():
    BUCKETS.clear()
    MARK.clear()
    RNG.seed(3451)
    colliders()
    build_belmont()
    build_alcove()
    build_marquee()
    build_blade()
    build_parapet_centre()
    build_35th()
    build_rear()
    build_roof()
    build_interior()
    return clean()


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
_FONT = {}


def text_mask(shape, body, cx, cy, width, height=None, font="Arial Bold", track=0.0, ss=4):
    """Anti-aliased lettering centred on a pixel, shrunk to fit width and height. Glyphs are filled one by one, so scripts may overlap."""
    f = _FONT.setdefault(font, TTF(FONTS / f"{font}.ttf"))
    x, glyphs = 0.0, []
    for ch in body:
        g = f.map.get(ord(ch), 0)
        glyphs.append([c + V(x, 0) for c in f.outline(g)])
        x += f.U("H", f.hmtx + 4 * min(g, f.nh - 1))[0] + track * f.em
    P = np.concatenate([c for g in glyphs for c in g])
    lo, hi = P.min(0), P.max(0)
    k = width / (hi[0] - lo[0])
    k = min(k, height / (hi[1] - lo[1])) if height else k
    W, H = int((hi[0] - lo[0]) * k) + 3, int((hi[1] - lo[1]) * k) + 3
    acc = np.zeros((H * ss, W * ss), np.uint8)
    for g in glyphs:
        if not g:
            continue
        q = np.concatenate(g)
        x0, x1 = max(0, int((q[:, 0].min() - lo[0]) * k * ss)), min(W * ss, int((q[:, 0].max() - lo[0]) * k * ss) + 3 * ss)
        t = np.zeros((H * ss, x1 - x0 + 1), np.uint8)
        for c in g:
            p = np.c_[(c[:, 0] - lo[0]) * k + 1, (hi[1] - c[:, 1]) * k + 1] * ss
            for a, b in zip(p, np.roll(p, -1, 0)):
                if a[1] == b[1]:
                    continue
                y0, y1 = sorted((a[1], b[1]))
                r = np.arange(max(0, math.ceil(y0 - .5)), min(len(t), math.ceil(y1 - .5)))
                if len(r):
                    xs = np.ceil(a[0] + (r + .5 - a[1]) * (b[0] - a[0]) / (b[1] - a[1]) - .5) - x0
                    np.bitwise_xor.at(t, (r, np.clip(xs, 0, x1 - x0).astype(int)), 1)
        acc[:, x0:x1] |= np.bitwise_xor.accumulate(t, 1)[:, :-1]
    m = acc.reshape(H, ss, W, ss).mean((1, 3))
    out = np.zeros(shape)
    x0, y0 = int(round(cx - W / 2)), int(round(cy - H / 2))
    a, b, e, g = max(0, y0), max(0, x0), min(shape[0], y0 + H), min(shape[1], x0 + W)
    out[a:e, b:g] = m[a - y0:e - y0, b - x0:g - x0]
    return out


def rect(S, x0, y0, x1, y1, soft=1.0):
    y, x = np.mgrid[0:S[0], 0:S[1]] + .5
    return np.clip(np.minimum(np.minimum(x - x0, x1 - x), np.minimum(y - y0, y1 - y)) / soft + .5, 0, 1)


def disc(S, cx, cy, r, r_in=0.0):
    y, x = np.mgrid[0:S[0], 0:S[1]] + .5
    d = np.hypot(x - cx, y - cy)
    return np.clip(r - d + .5, 0, 1) * np.clip(d - r_in + .5, 0, 1)


def glow(S, cx, cy, r):
    y, x = np.mgrid[0:S[0], 0:S[1]] + .5
    return np.exp(-((x - cx) ** 2 + (y - cy) ** 2) / (2 * r * r))


def poly(S, pts):
    """Filled polygon mask, 2x2 supersampled even-odd."""
    y, x = np.mgrid[0:S[0] * 2, 0:S[1] * 2] / 2 + .25
    m = np.zeros(x.shape, bool)
    for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]):
        if y0 != y1:
            m ^= ((y0 > y) != (y1 > y)) & (x < (x1 - x0) * (y - y0) / (y1 - y0) + x0)
    return m.reshape(S[0], 2, S[1], 2).mean((1, 3))


def star(S, cx, cy, r, k=.42):
    return poly(S, [(cx + (r if i % 2 == 0 else r * k) * math.sin(math.pi * i / 5), cy - (r if i % 2 == 0 else r * k) * math.cos(math.pi * i / 5)) for i in range(10)])


def orm3(rough, metal=0.0, ao=None):
    r = np.clip(rough, 0, 1)
    return np.dstack([np.ones_like(r) if ao is None else np.clip(ao, 0, 1), r, np.broadcast_to(metal, r.shape)])


# ------------------------------------------------------------------------------------------------ tiling masonry, stucco, roof
def tex_brick():
    """Pale buff face brick, 1912: cream to straw with a few toasted ones, grey-brown joints. Tiles over 2.56 m."""
    n, rows, cols = TEX, 36, 12
    g = np.random.default_rng(101)
    fine, mid, soot, big = spectral(n, .55, 50, None, 102), spectral(n, 1.3, 6, 300, 103), spectral(n, 1.5, 8, 120, 104), spectral(n, 2.0, 1, 6, 105)
    y, x = np.mgrid[0:n, 0:n] + .5
    r = np.minimum((y / n * rows).astype(int), rows - 1)
    fy = y / n * rows - r
    xs = (x / n * cols + .5 * (r % 2)) % cols
    c = np.minimum(xs.astype(int), cols - 1)
    fx = xs - c
    e = np.minimum(np.minimum(fx, 1 - fx) * .2133, np.minimum(fy, 1 - fy) * .0711) - .0050 + (mid - .5) * .003 + (fine - .5) * .002
    m = step(e, 0, .0022)
    pal = np.array([(222, 202, 164), (212, 188, 146), (228, 212, 180), (203, 178, 136), (216, 194, 158), (190, 160, 118), (232, 218, 190)]) / 255.0
    pick, tone, lift = g.choice(len(pal), (rows, cols), p=[.22, .20, .17, .14, .14, .06, .07]), g.normal(1.0, .045, (rows, cols)), g.random((rows, cols))
    col = pal[pick][r, c] * (tone[r, c] * (1 + .22 * (mid - .5) + .14 * (fine - .5)))[..., None]
    col *= (1 - .12 * step(soot, .58, .86))[..., None]
    mortar = rgb(136, 122, 106) * (.86 + .4 * (fine - .5) + .5 * (mid - .5))[..., None]
    col = (mortar * (1 - m[..., None]) + col * m[..., None]) * (1 + .14 * (big - .5))[..., None]
    h = m * (.6 + .25 * step(e, 0, .010) + .08 * lift[r, c]) + .16 * (mid - .5) * m + .10 * (fine - .5)
    return col, normal_from(h, 5.0), orm3(.88 - .14 * m + .10 * (soot - .5), 0.0, .72 + .28 * step(h, .1, .5))


def tex_stucco():
    """Painted stucco, near white so vertex colour carries the paint. Trowel drag, hairline cracks, run-off."""
    n = TEX
    fine, mid, big = spectral(n, .6, 60, None, 111), spectral(n, 1.4, 4, 300, 112), spectral(n, 2.0, 1, 6, 113)
    ridge = np.abs(spectral(n, 1.7, 2, 300, 114) - .5)
    crack = np.clip(1 - ridge / .0016, 0, 1) * step(spectral(n, 1.8, 1, 8, 115), .58, .68)
    run = np.tile(spectral(n, 1.1, 4, 200, 116)[:1], (n, 1)) * .6 + .4 * mid
    a = .86 + .06 * (fine - .5) + .10 * (mid - .5) + .05 * (big - .5) - .09 * step(run, .56, .80)
    a = a * (1 - .35 * crack)
    return np.dstack([a * 1.005, a, a * .985]), normal_from(fine * .30 + mid * .55 - crack * .5, 2.8), orm3(.80 + .12 * (mid - .5), 0.0, 1 - .2 * crack)


def tex_roof():
    """Torch-down sheet in 1 m laps with ponding stains."""
    n = TEX
    fine, mid = spectral(n, .8, 60, None, 121), spectral(n, 1.7, 1, None, 122)
    y, x = np.mgrid[0:n, 0:n]
    seam = np.clip(1 - np.abs(x % 256 - 128) / 3.0, 0, 1)
    lap = np.clip(1 - np.abs(y % 1024 - 512) / 3.0, 0, 1)
    dirt, pond = step(mid, .50, .80), step(spectral(n, 1.9, 1, 9, 123), .62, .74)
    a = .80 + .05 * (fine - .5) - .10 * dirt - .12 * np.maximum(seam, lap) - .07 * pond
    return np.dstack([a, a, a * .985]), normal_from(seam * .5 + lap * .5 + mid * .3 + fine * .2, 2.6), orm3(.80 - .22 * pond)


# ------------------------------------------------------------------------------------------------ atlases
class Sheet:
    """Albedo, height, roughness, metal and emission for one 2048 atlas."""
    def __init__(s, base=.3, rough=.6):
        n = TEX
        s.C, s.H, s.R, s.M, s.E = np.full((n, n, 3), base), np.zeros((n, n)), np.full((n, n), rough), np.zeros((n, n)), np.zeros((n, n, 3))

    def put(s, reg, col, h=None, rough=.6, metal=0.0, em=None):
        q = reg.px()
        s.C[q] = np.clip(col, 0, 1)
        if h is not None:
            s.H[q] = h
        s.R[q], s.M[q] = rough, metal
        if em is not None:
            s.E[q] = np.clip(em, 0, 1)


def flat(reg, *c):
    return np.broadcast_to(rgb(*c), (reg.h, reg.w, 3)).copy()


def tex_trim():
    A = Sheet(.3, .6)
    fine, mid = spectral(512, .6, 30, None, 201), spectral(512, 1.5, 2, None, 202)
    y, x = np.mgrid[0:512, 0:512] + .5
    q = lambda a, h=256, w=256: a[:h, :w]
    tint = lambda c, k: rgb(*c) * np.asarray(k)[..., None]
    chip = step(spectral(512, 1.3, 8, 90, 204), .90, .96)
    A.put(T_WHITE, tint((236, 236, 230), .97 + .05 * (fine - .5) + .07 * (mid - .5)) * (1 - .22 * chip[..., None]), fine * .10 - chip * .15, .42)
    A.put(T_BLUE, tint((28, 96, 188), .95 + .10 * (mid - .5) + .05 * (fine - .5)) * (1 - .30 * chip[..., None]), fine * .06 - chip * .1, .30)
    A.put(T_IRON, tint((44, 45, 48), 1 + .5 * (q(mid) - .5) + .2 * (q(fine) - .5)), q(fine) * .12, .46, .35)
    A.put(T_STEEL, tint((168, 170, 172), 1 + .16 * (q(mid) - .5) + .08 * (q(fine) - .5)), q(fine) * .08, .48, .45)
    A.put(T_BRASS, tint((206, 160, 82), 1 + .2 * (q(mid) - .5) + .08 * (q(fine) - .5)), q(fine) * .05, .30, .88)
    vein = np.clip(1 - np.abs(q(x) - 128) / 4, 0, 1) + .6 * np.clip(1 - np.abs((q(y) + np.abs(q(x) - 128) * .8) % 42 - 21) / 2.5, 0, 1)
    A.put(T_LEAF, tint((62, 108, 44), .8 + .5 * (q(mid) - .5) + .3 * vein), vein * .3, .55)
    # cedar-shingle shed awnings, weathered brown
    row, cx = (y // 64).astype(int), x + 23 * ((y // 64) % 2)
    tab = np.random.default_rng(206).random((8, 14))
    k = .70 + .35 * tab[row, (cx // 42).astype(int)] + .25 * (mid - .5) - .40 * (y % 64 > 58) - .30 * (cx % 42 < 2)
    A.put(T_AWN, tint((104, 84, 68), k), (y % 64) / 64 * .9 - .5 * (cx % 42 < 2), .86)
    # terrazzo: cream field, green border, a red and brass sunburst under the marquee
    s = (T_TERR.h, T_TERR.w)
    yy, xx = np.mgrid[0:s[0], 0:s[1]] + .5
    X, Y = (xx / s[1] - .5) * 5.0, (1 - yy / s[0]) * AL_D                                              # metres; Y up the atlas is into the porch
    c = np.broadcast_to(rgb(214, 202, 178), (*s, 3)).copy()
    th, rr = np.arctan2(Y + .02, X), np.hypot(X, Y)
    over(c, (rr < 1.55) * ((th / math.pi * 15).astype(int) % 2 == 0), rgb(150, 48, 42))
    over(c, (rr < .62) * 1.0, rgb(36, 84, 82))
    over(c, (rr < .44) * 1.0, rgb(214, 202, 178))
    b = (np.abs(X) > 2.28) | (Y < .14)
    over(c, b * 1.0, rgb(36, 84, 82))
    strip = (np.abs(rr - 1.55) < .010) | (np.abs(rr - .62) < .008) | (np.abs(rr - .44) < .008) | (np.abs(np.abs(X) - 2.28) < .009) | (np.abs(Y - .14) < .009) | \
            ((rr > .62) & (rr < 1.55) & (np.abs((th / math.pi * 15 + .5) % 1 - .5) * rr * math.pi / 15 < .006))
    chips = np.random.default_rng(207).random((s[0] // 4, s[1] // 4)).repeat(4, 0).repeat(4, 1)
    jit = spectral(TEX, .9, 60, 500, 208)[:s[0], :s[1]]
    over(c, step(chips * .5 + jit * .5, .62, .66) * .5, rgb(240, 232, 214))
    over(c, step(1 - chips * .5 - jit * .5, .66, .70) * .55, rgb(70, 62, 58))
    over(c, strip * 1.0, rgb(198, 156, 84))
    A.put(T_TERR, c, strip * .2, np.where(strip, .30, .24), strip * .8)
    # black and cream porch tile with a jade line
    ci, cj = (x // 64).astype(int), (y // 64).astype(int)
    e = np.minimum(np.minimum(x % 64, 64 - x % 64), np.minimum(y % 64, 64 - y % 64))
    m = step(e, 1.5, 4)
    c = np.where((cj == 0)[..., None], rgb(224, 212, 184), np.where((cj == 1)[..., None], rgb(54, 142, 124), rgb(30, 30, 34)))
    c = np.where(((cj == 7) | ((ci + cj) % 8 == 0) & (cj > 1))[..., None], rgb(224, 212, 184), c) * (.92 + .16 * np.random.default_rng(209).random((8, 8))[cj, ci])[..., None]
    A.put(T_TILE, rgb(110, 106, 100) * (1 - m[..., None]) + c * m[..., None], m * .8, .72 - .54 * m)
    # the faded sky-blue sheet metal of the pediment
    rust = step(spectral(512, 1.4, 4, 90, 210), .62, .80)[..., None]
    A.put(T_PED, tint((118, 162, 198), .95 + .35 * (mid - .5) + .1 * (fine - .5)) * (1 - .45 * rust) + rgb(120, 84, 62) * .45 * rust, mid * .3 + fine * .1, .62)
    for reg, col in ((T_DOOR, (74, 77, 82)), (T_BLUEDOOR, (38, 92, 150))):
        s = (reg.h, reg.w)
        nz = spectral(TEX, 1.4, 4, None, 211)[:s[0], :s[1]]
        c = np.broadcast_to(rgb(*col), (*s, 3)) * (1 + .22 * (nz - .5))[..., None]
        h = np.full(s, .5)
        for y0, y1 in ((60, 300), (350, 580)):
            o, i = rect(s, 60, y0, s[1] - 60, y1, 4), rect(s, 78, y0 + 18, s[1] - 78, y1 - 18, 12)
            h += .8 * i - .6 * (o - i)
            c *= (1 - .22 * (o - i))[..., None]
        scuff = step(nz, .58, .76) * (np.mgrid[0:s[0], 0:s[1]][0] > s[0] * .78)
        over(c, scuff * .35, rgb(150, 148, 144))
        A.put(reg, c, h, .48)
    f = (q(y) % 16) / 16
    A.put(T_LOUVER, tint((150, 152, 154), .42 + .62 * f - .35 * (f > .88)), f * .9, .5, .4)
    s, c = (256, 256), flat(T_FAN, 158, 160, 160)
    over(c, disc(s, 128, 128, 112), rgb(22, 23, 25))
    th, rr = np.arctan2(q(y) - 128, q(x) - 128), np.hypot(q(x) - 128, q(y) - 128)
    over(c, (rr < 100) * (np.sin(5 * th + rr * .03) > .15) * .55, rgb(92, 94, 96))
    for r in range(20, 116, 12):
        over(c, disc(s, 128, 128, r, r - 2.2), rgb(150, 152, 154))
    over(c, disc(s, 128, 128, 20), rgb(140, 142, 144))
    A.put(T_FAN, c, None, .5, .4)
    s, c = (T_METER.h, T_METER.w), flat(T_METER, 176, 178, 178)
    over(c, disc(s, 64, 66, 46), rgb(120, 122, 124))
    over(c, disc(s, 64, 66, 38), rgb(222, 226, 226))
    over(c, rect(s, 38, 56, 90, 74), rgb(40, 46, 44))
    over(c, rect(s, 20, 132, 108, 176) - rect(s, 23, 135, 105, 173), rgb(112, 114, 116))
    A.put(T_METER, c, None, .4, .3)
    sp = np.random.default_rng(212).random((16, 16)).repeat(32, 0).repeat(32, 1)
    A.put(T_GALV, tint((188, 192, 194), .92 + .10 * (sp - .5) + .18 * (mid - .5)), fine * .06 + .25 * (x % 128 < 3), .44, .55)
    return A.C, normal_from(A.H, 4.0), orm3(A.R, A.M), None


# ------------------------------------------------------------------------------------------------ signs
RED, NAVY, GOLD, CREAM, INK, SKY, YEL = (206, 42, 34), (24, 52, 120), (236, 186, 62), (250, 242, 218), (28, 26, 28), (74, 142, 190), (250, 214, 44)


def tex_signs():
    A = Sheet(.1, .35)

    def sign(reg, bg, em=.62, vignette=True):
        """Canvas with a T(text, x, y, width, height, colour, font, tracking, shadow) brush."""
        s, c = (reg.h, reg.w), flat(reg, *bg)

        def T(body, cx, cy, w, h, col, font="Arial Bold", track=0.0, shadow=None):
            if shadow:
                over(c, text_mask(s, body, cx + shadow[1], cy + shadow[1], w, h, font, track), rgb(*shadow[0]))
            over(c, text_mask(s, body, cx, cy, w, h, font, track), rgb(*col))

        def done(mask=None):
            g = .86 + .14 * glow(s, s[1] / 2, s[0] / 2, s[1] * .4) if vignette else 1.0
            e = c * (em * (g if np.ndim(g) else np.full(s, g)))[..., None]
            A.put(reg, c, None, .34, 0, e if mask is None else e * mask[..., None])
        return s, c, T, done

    # marquee front
    s, c, T, done = sign(S_FRONT, CREAM, .85)
    for i in range(24):                                                                                # sunray ground behind the name
        a0, a1 = math.pi * i / 24, math.pi * (i + .5) / 24
        over(c, poly(s, [(580, 470), (580 + 1300 * math.cos(a0), 470 - 1300 * math.sin(a0)), (580 + 1300 * math.cos(a1), 470 - 1300 * math.sin(a1))]) * .55, rgb(252, 222, 150))
    over(c, rect(s, 0, 262, 1160, 274) + rect(s, 0, 280, 1160, 284), rgb(*NAVY))
    T("AVALON THEATRE", 580, 142, 1070, 178, RED, "Arial Black", -.01, (NAVY, 7))
    T("\u2022 WUNDERLAND \u2022", 580, 370, 980, 120, NAVY, "Arial Black", .03)
    done()
    # returns: dotted AVALON in lamp-studded pink, then letterboard titles
    for reg, (one, two) in zip(S_RET, (("SILVER STREAK", "TOWN THAT DREADED SUNDOWN"), ("MANSLAUGHTER", "THE HOUSE BY THE LAKE"))):
        s, c, T, done = sign(reg, (252, 248, 236), .85)
        y, x = np.mgrid[0:s[0], 0:s[1]] + .5
        band = y < 172
        dots = np.clip(6.4 - np.hypot(x % 22 - 11, y % 22 - 11), 0, 1)
        m = text_mask(s, "AVALON", s[1] / 2, 86, 800, 128, "Arial Black", .04)
        over(c, band * 1.0, rgb(250, 232, 226))
        over(c, m * band, rgb(214, 36, 92))
        over(c, dots * band, rgb(255, 250, 232))
        over(c, rect(s, 0, 170, s[1], 180), rgb(*NAVY))
        for v in (238, 315, 393):
            over(c, rect(s, 0, v, s[1], v + 3) * .5, rgb(150, 146, 136))
        T("NOW SHOWING", s[1] / 2, 212, 320, 30, RED, "Arial Bold", .10)
        T(one, s[1] / 2, 278, 800, 56, INK, "Arial Narrow Bold", .05)
        T(two, s[1] / 2, 356, 810, 56, INK, "Arial Narrow Bold", .03)
        done()
    # the sign band on Belmont
    s, c, T, done = sign(S_AVALON, (244, 238, 216))
    T("AVALON THEATRE", 580, 100, 1080, 128, RED, "Georgia Bold", .0, ((120, 120, 128), 4))
    T("SINCE 1925", 580, 196, 480, 46, SKY, "Arial Black", .08)
    for cx in (190, 265, 895, 970):
        over(c, star(s, cx, 200 - 8 * (cx in (265, 895)), 26), rgb(90, 76, 40))
        over(c, star(s, cx, 200 - 8 * (cx in (265, 895)), 20), rgb(236, 206, 108))
    T("A PORTLAND TRADITION", 580, 272, 1060, 58, (50, 48, 46), "Georgia Bold", .03)
    done()
    s, c, T, done = sign(S_SCREENS, (244, 238, 216))
    T("3 SCREENS", 290, 56, 500, 66, RED, "Times New Roman Bold", .0, ((120, 120, 128), 3))
    T("NICKEL GAMES", 290, 130, 500, 50, SKY, "Georgia Bold", .02)
    T("SNACK BAR", 290, 204, 360, 46, (50, 48, 46), "Georgia Bold", .02)
    T("VIDEOS", 290, 274, 250, 46, (50, 48, 46), "Georgia Bold", .02)
    for cx, cy in ((66, 220), (514, 220), (112, 276), (468, 276)):
        over(c, star(s, cx, cy, 24), rgb(216, 166, 40))
    done()
    s, c, T, done = sign(S_CLOWN, (14, 12, 14), .9)
    for body, cx, cy, w, h in (("Electric", 246, 96, 400, 120), ("Castle", 330, 232, 340, 124)):
        m = text_mask(s, body, cx, cy, w, h, "Brush Script")
        gl = np.zeros(s)
        for dx, dy in ((-5, 0), (5, 0), (0, -5), (0, 5), (-4, -4), (4, 4), (-4, 4), (4, -4)):
            gl = np.maximum(gl, np.roll(m, (dy, dx), (0, 1)))
        over(c, gl * .9, rgb(170, 20, 30))
        over(c, m, rgb(255, 214, 206))
    for cx, cy in ((520, 112), (74, 250)):
        clown(s, c, cx, cy, 44)
    done()
    s, c, T, done = sign(S_WUNDER, YEL, .80)
    T("FEATURING", 250, 48, 330, 44, INK, "Georgia Bold", .05)
    T("WUNDERLAND", 250, 136, 450, 84, RED, "Georgia Bold", .0, ((110, 30, 20), 3))
    T("5\u00a2 GAMES", 250, 244, 430, 92, (40, 118, 184), "Times New Roman Bold", .02, (NAVY, 3))
    T("PLUS SHOWS ON", 250, 344, 400, 44, INK, "Georgia Bold", .02)
    T("3 BIG SCREENS", 250, 424, 410, 48, INK, "Times New Roman Bold", .02)
    done()
    s, c, T, done = sign(S_CASTLE, YEL)
    T("ELECTRIC CASTLE", 330, 84, 600, 82, RED, "Arial Bold Italic", -.02, ((96, 24, 20), 4))
    T("FANTASTIC", 820, 54, 290, 46, INK, "Arial Bold Italic", .02)
    T("FUN MACHINES", 820, 114, 310, 44, INK, "Arial Bold Italic", .0)
    over(c, rect(s, 0, 158, 1000, 238), rgb(214, 232, 226))
    over(c, rect(s, 0, 154, 1000, 159), rgb(*SKY))
    over(c, rect(s, 40, 186, 210, 206) + poly(s, [(28, 196), (70, 170), (70, 222)]), rgb(*RED))
    T("ENTRANCE IN THEATRE", 620, 198, 700, 50, (38, 110, 170), "Arial Bold", .04)
    done()
    s, c, T, done = sign(S_LOTS, (246, 238, 208))
    T("LOTS OF FUN FOR EVERYONE", 580, 84, 1110, 118, RED, "Arial Narrow Bold", .0, ((96, 24, 20), 4))
    T("THE NEWEST GAMES IN TOWN", 580, 190, 940, 62, SKY, "Georgia Bold", .02)
    done()
    s, c, T, done = sign(S_E35, YEL)
    T("ELECTRIC CASTLE", 320, 50, 590, 66, RED, "Arial Bold Italic", -.01, ((96, 24, 20), 3))
    over(c, rect(s, 0, 98, 640, 192), rgb(214, 232, 226))
    T("MOVIES", 170, 144, 270, 66, RED, "Arial Black", .0)
    T("SHOWING TODAY", 474, 146, 276, 38, NAVY, "Arial Bold", .02)
    done()
    s, c, T, done = sign(S_ENTER, (238, 226, 150), .9)
    T("ENTER HERE", 580, 45, 560, 56, INK, "Arial Black", .10)
    for cx in (130, 210, 950, 1030):
        over(c, poly(s, [(cx - 30, 20), (cx + 30, 20), (cx, 74)]), rgb(*RED))
    done()
    posters(A)
    # painted clown panels on the arcade glass
    for i, reg in enumerate(S_VINYL):
        s, c = (reg.h, reg.w), flat(reg, *((246, 206, 60), (240, 112, 60), (84, 160, 200))[i])
        y, x = np.mgrid[0:s[0], 0:s[1]] + .5
        over(c, (np.sin(np.arctan2(y - 150, x - 90) * 14) > 0) * .35, rgb(255, 246, 214))
        over(c, poly(s, [(40, 366), (62, 220), (118, 220), (140, 366)]), rgb(*((196, 40, 60), (40, 96, 170), (230, 180, 40))[i]))
        for k in range(3):
            over(c, disc(s, 90, 246 + 38 * k, 9), rgb(255, 250, 240))
        clown(s, c, 90, 160, 52)
        over(c, text_mask(s, ("FUN", "GAMES", "PRIZES")[i], 90, 38, 150, 44, "Arial Black"), rgb(*((190, 30, 40), (255, 246, 220), (190, 30, 40))[i]))
        over(c, 1 - rect(s, 5, 5, 175, 361), rgb(*INK))
        A.put(reg, c, None, .4, 0, c * .32)
    s, c = (S_NICKEL.h, S_NICKEL.w), flat(S_NICKEL, 20, 18, 26)
    over(c, disc(s, 100, 150, 78), rgb(210, 36, 40))
    over(c, disc(s, 100, 150, 66), rgb(30, 20, 34))
    for k in range(20):
        over(c, disc(s, 100 + 72 * math.cos(k * math.pi / 10), 150 + 72 * math.sin(k * math.pi / 10), 4.5), rgb(255, 236, 170))
    over(c, text_mask(s, "5\u00a2", 100, 150, 96, 80, "Arial Black"), rgb(255, 216, 70))
    over(c, text_mask(s, "GAMES", 100, 268, 160, 44, "Arial Black"), rgb(255, 236, 190))
    over(c, text_mask(s, "INSIDE", 100, 322, 110, 26, "Arial Bold", .1), rgb(90, 200, 240))
    A.put(S_NICKEL, c, None, .3, 0, c * .9)
    # plain glowing swatches for tubes and lamps
    for reg, c0, c1 in ((S_PINK, (255, 150, 176), (255, 62, 104)), (S_CYAN, (170, 240, 255), (40, 190, 255)), (S_BULB, (255, 244, 214), (255, 226, 160)),
                        (S_AMBER, (255, 196, 110), (255, 150, 50)), (S_RED, (255, 110, 84), (255, 40, 24)), (S_LAMP, (255, 236, 204), (255, 214, 160))):
        A.put(reg, flat(reg, *c0), None, .3, 0, flat(reg, *c1))
    s, c, T, done = sign(S_TICKETS, (26, 30, 44), 1.0, False)
    T("TICKETS", 120, 32, 200, 40, (255, 206, 96), "Arial Black", .12)
    done()
    s, c, T, done = sign(S_NUM, (22, 24, 30), .7, False)
    T("3451", 100, 46, 160, 58, (240, 206, 120), "Times New Roman Bold", .06)
    done()
    s, c, T, done = sign(S_OPEN, (10, 10, 14), 1.0, False)
    T("OPEN", 120, 60, 170, 62, (255, 84, 60), "Arial Rounded Bold", .06)
    over(c, rect(s, 8, 8, 232, 112, 4) - rect(s, 16, 16, 224, 104, 4), rgb(70, 170, 255))
    done()
    return A.C, None, orm3(A.R, A.M), A.E


def clown(s, c, cx, cy, r):
    """A friendly painted clown face, r pixels across the cheeks."""
    for sx in (-1, 1):
        for dy in (-.3, .15, .5):
            over(c, disc(s, cx + sx * r * .92, cy + dy * r, r * .36), rgb(228, 92, 28))
    over(c, disc(s, cx, cy, r * .88), rgb(252, 236, 220))
    over(c, poly(s, [(cx - r * .42, cy - r * .74), (cx + r * .42, cy - r * .74), (cx + r * .08, cy - r * 1.7)]), rgb(44, 110, 190))
    over(c, disc(s, cx + r * .08, cy - r * 1.7, r * .17), rgb(250, 210, 60))
    for sx in (-1, 1):
        over(c, disc(s, cx + sx * r * .33, cy - r * .22, r * .22), rgb(70, 150, 210))
        over(c, disc(s, cx + sx * r * .33, cy - r * .20, r * .10), rgb(20, 20, 26))
        over(c, disc(s, cx + sx * r * .56, cy + r * .24, r * .15) * .7, rgb(240, 130, 120))
    over(c, disc(s, cx, cy + r * .34, r * .44) * (np.mgrid[0:s[0], 0:s[1]][0] > cy + r * .34), rgb(200, 30, 36))
    over(c, disc(s, cx, cy + r * .08, r * .20), rgb(226, 36, 40))


def posters(A):
    """One-sheets for films the house really advertised. Artwork drawn here, not copied."""
    s = (366, 260)
    y, x = np.mgrid[0:366, 0:260] + .5
    f = (y / 366)[..., None]

    def T(c, b, cy, w, h, col, font="Impact", k=.02, cx=130):
        over(c, text_mask(s, b, cx, cy, w, h, font, k), rgb(*col))
    out = []
    c = rgb(20, 44, 96) * (1 - f) + rgb(232, 120, 60) * f                                              # a silver train at dusk
    over(c, disc(s, 190, 150, 44), rgb(255, 222, 150))
    over(c, poly(s, [(-10, 300), (-10, 214), (150, 176), (206, 196), (222, 232), (190, 262)]), rgb(196, 204, 214))
    for k in range(5):
        over(c, poly(s, [(4 + 30 * k, 224 - 7 * k), (24 + 30 * k, 219 - 7 * k), (24 + 30 * k, 236 - 5 * k), (4 + 30 * k, 242 - 5 * k)]), rgb(255, 214, 110))
    over(c, poly(s, [(-10, 262), (200, 230), (222, 232), (190, 262), (-10, 300)]), rgb(120, 32, 40))
    over(c, rect(s, 0, 290, 260, 366), rgb(24, 22, 30))
    T(c, "SILVER STREAK", 50, 226, 52, (250, 246, 236))
    T(c, "ALL ABOARD", 322, 150, 24, (250, 196, 90), "Arial Bold", .12)
    out.append(c)
    c = rgb(240, 150, 50) * (1 - f) + rgb(120, 20, 24) * f                                             # long shadows at a railway crossing
    over(c, disc(s, 130, 196, 66), rgb(255, 224, 120))
    over(c, rect(s, 0, 230, 260, 366), rgb(40, 14, 16))
    over(c, poly(s, [(112, 236), (148, 236), (196, 366), (64, 366)]), rgb(92, 34, 24))
    over(c, rect(s, 120, 168, 140, 236) + disc(s, 130, 158, 11), rgb(24, 10, 12))
    T(c, "THE TOWN THAT", 36, 200, 30, (30, 12, 12))
    T(c, "DREADED SUNDOWN", 78, 234, 40, (30, 12, 12))
    T(c, "AVALON 1 & 2", 342, 130, 20, (250, 196, 90), "Arial Bold", .08)
    out.append(c)
    c = np.broadcast_to(rgb(232, 216, 178), (*s, 3)).copy()                                            # 1922: courtroom and road
    over(c, disc(s, 130, 196, 92), rgb(150, 34, 34))
    over(c, poly(s, [(130, 120), (136, 120), (136, 268), (130, 268)]) + rect(s, 78, 134, 188, 140) + rect(s, 104, 262, 162, 272), rgb(232, 200, 120))
    for cx in (84, 182):
        over(c, poly(s, [(cx - 26, 196), (cx + 26, 196), (cx + 14, 212), (cx - 14, 212)]), rgb(232, 200, 120))
        over(c, poly(s, [(cx - 1, 138), (cx + 1, 138), (cx + 24, 196), (cx + 21, 196), (cx, 146), (cx - 21, 196), (cx - 24, 196)]), rgb(232, 200, 120))
    T(c, "MANSLAUGHTER", 52, 226, 46, (40, 24, 24), "Georgia Bold", .0)
    T(c, "SUNNYSIDE THEATRE", 312, 200, 22, (40, 24, 24), "Georgia Bold", .02)
    T(c, "BELMONT AT EAST 35TH", 340, 170, 14, (40, 24, 24), "Arial Bold", .04)
    out.append(c)
    c = rgb(10, 24, 40) * (1 - f) + rgb(32, 84, 96) * f                                                # lit cabin over dark water
    over(c, disc(s, 196, 84, 24), rgb(226, 232, 214))
    for k in range(9):
        h = 60 + 26 * math.sin(k * 2.1)
        over(c, poly(s, [(-10 + 34 * k, 226), (26 + 34 * k, 226), (8 + 34 * k, 226 - h)]), rgb(8, 18, 24))
    over(c, rect(s, 84, 184, 156, 228) + poly(s, [(74, 186), (166, 186), (120, 152)]), rgb(20, 14, 14))
    over(c, rect(s, 98, 196, 114, 214) + rect(s, 126, 196, 142, 214), rgb(255, 190, 80))
    for k in range(6):
        over(c, rect(s, 96 - 4 * k, 240 + 16 * k, 146 + 4 * k, 244 + 16 * k) * (.7 - .09 * k), rgb(255, 190, 80))
    T(c, "THE HOUSE BY", 30, 196, 28, (232, 236, 220))
    T(c, "THE LAKE", 348, 190, 26, (232, 236, 220))
    out.append(c)
    for reg, c in zip(S_POSTER, out):
        A.put(reg, c * .95, None, .30, 0, c * (.62 * (.80 + .20 * glow(s, 130, 183, 170)))[..., None])


# ------------------------------------------------------------------------------------------------ interiors
def tex_interior():
    A = Sheet(.08, .7)

    def lit(reg, c, k=.55, rough=.75):
        """Indoor surfaces glow by their own brightness, so rooms read at night without lights."""
        A.put(reg, c * .6, None, rough, 0, np.clip(c * (k * .6 + k * c.max(2, keepdims=True)), 0, 1))
    nz = spectral(TEX, 1.5, 2, None, 301)
    # arcade hall: plum walls, deco zigzag, neon skyline
    s = (512, 1024)
    y, x = np.mgrid[0:512, 0:1024] + .5
    c = np.broadcast_to(rgb(92, 44, 108), (*s, 3)) * (.75 + .5 * (nz[:512, :1024] - .5) + .5 * np.exp(-((y - 120) / 130) ** 2))[..., None]
    zig = np.abs((x % 128) - 64) * .8
    for off, col in ((130, (255, 84, 150)), (152, (70, 210, 255)), (174, (255, 200, 80))):
        over(c, np.clip(4.5 - np.abs(y - off - zig * .6), 0, 1), rgb(*col))
        over(c, np.exp(-((y - off - zig * .6) / 13) ** 2) * .32, rgb(*col))
    over(c, rect(s, 0, 380, 1024, 512), rgb(34, 24, 48))
    over(c, rect(s, 0, 374, 1024, 381), rgb(236, 176, 80))
    over(c, text_mask(s, "WUNDERLAND", 512, 300, 560, 64, "Arial Black", .06), rgb(255, 224, 120))
    lit(I_WALL, c)
    # snack bar: menu boards, popcorn glow, shelves of cups and sweets
    c = np.broadcast_to(rgb(196, 120, 62), (*s, 3)) * (.60 + .4 * (nz[512:1024, :1024] - .5) + .45 * np.exp(-((y - 200) / 160) ** 2))[..., None]
    over(c, rect(s, 0, 0, 1024, 84), rgb(150, 24, 30))
    over(c, text_mask(s, "SNACK BAR", 512, 42, 420, 54, "Arial Black", .08), rgb(255, 226, 140))
    g = np.random.default_rng(302)
    for i, (head, rows) in enumerate((("POPCORN", 5), ("DRINKS", 5), ("CANDY", 5), ("PIZZA", 4))):
        a = 24 + 250 * i
        over(c, rect(s, a, 100, a + 226, 268), rgb(26, 24, 30))
        over(c, rect(s, a + 6, 106, a + 220, 262), rgb(250, 240, 214) if i % 2 else rgb(44, 96, 150))
        ink = rgb(40, 30, 34) if i % 2 else rgb(250, 240, 214)
        over(c, text_mask(s, head, a + 113, 128, 150, 26, "Arial Black"), rgb(206, 40, 36) if i % 2 else rgb(255, 214, 80))
        for j in range(rows):
            over(c, rect(s, a + 20, 152 + 21 * j, a + g.integers(110, 150), 161 + 21 * j) + rect(s, a + 180, 152 + 21 * j, a + 208, 161 + 21 * j), ink)
    for j in range(2):
        v = 340 + 72 * j
        over(c, rect(s, 20, v, 1004, v + 7), rgb(92, 50, 28))
        u = 30
        while u < 980:
            w, h = g.integers(16, 34), g.integers(24, 50)
            over(c, rect(s, u, v - h, u + w, v), [rgb(210, 40, 44), rgb(250, 210, 70), rgb(60, 140, 200), rgb(250, 240, 226), rgb(90, 170, 90), rgb(236, 120, 40)][g.integers(6)])
            u += w + g.integers(3, 12)
    lit(I_SNACK, c, .62)
    # cafe back wall: warm plaster, shelves, chalk boards
    c = np.broadcast_to(rgb(206, 156, 96), (*s, 3)) * (.58 + .4 * (nz[1024:1536, :1024] - .5) + .45 * np.exp(-((y - 170) / 170) ** 2))[..., None]
    over(c, rect(s, 0, 360, 1024, 512), rgb(104, 52, 36))
    over(c, rect(s, 0, 352, 1024, 361), rgb(60, 34, 24))
    for a in (60, 400, 740):
        over(c, rect(s, a, 70, a + 226, 230), rgb(92, 58, 34))
        over(c, rect(s, a + 9, 79, a + 217, 221), rgb(36, 42, 40))
        for j in range(6):
            over(c, rect(s, a + 24, 96 + 20 * j, a + 24 + g.integers(70, 120), 102 + 20 * j) * .8 + rect(s, a + 176, 96 + 20 * j, a + 200, 102 + 20 * j) * .8, rgb(232, 230, 214))
    for a, v in ((310, 190), (650, 190), (310, 280), (650, 280)):
        over(c, rect(s, a - 20, v, a + 76, v + 6), rgb(80, 46, 28))
        for k in range(5):
            over(c, rect(s, a - 14 + 18 * k, v - g.integers(18, 44), a - 1 + 18 * k, v), [rgb(226, 222, 206), rgb(64, 110, 92), rgb(176, 64, 44), rgb(210, 160, 70)][k % 4])
    lit(I_CAFE, c, .5)
    # black-light arcade carpet and dark tin ceiling
    s = (512, 512)
    y, x = np.mgrid[0:512, 0:512] + .5
    c = flat(I_CARPET, 26, 20, 54) * (.9 + .5 * (nz[:512, 1024:1536] - .5))[..., None]
    for i in range(46):
        cx, cy, r = g.uniform(20, 492), g.uniform(20, 492), g.uniform(8, 22)
        col = [rgb(240, 70, 150), rgb(60, 200, 240), rgb(250, 200, 60), rgb(110, 220, 120)][i % 4]
        over(c, (disc(s, cx, cy, r, r - 4) if i % 3 == 0 else star(s, cx, cy, r) if i % 3 == 1 else poly(s, [(cx - r, cy - 3), (cx + r, cy + r * .5), (cx + r * .8, cy + r * .5 + 5), (cx - r, cy + 3)])) * .8, col)
    lit(I_CARPET, c, .42, .95)
    fx, fy = np.abs((x % 64) / 64 - .5) * 2, np.abs((y % 64) / 64 - .5) * 2
    k = .55 + .30 * (np.maximum(fx, fy) > .88) + .18 * (np.hypot(fx, fy) < .5)
    lit(I_CEIL, rgb(120, 92, 112) * k[..., None], .42)
    # six invented games
    s = (256, 256)
    y, x = np.mgrid[0:256, 0:256] + .5
    for i, reg in enumerate(I_SCREEN):
        c = flat(reg, *((8, 8, 28), (6, 24, 14), (28, 8, 30), (10, 20, 40), (30, 18, 8), (4, 4, 10))[i])
        if i == 0:                                                                                     # fleet over a planet
            over(c, disc(s, 128, 310, 110), rgb(60, 120, 220))
            for a in range(6):
                for b in range(4):
                    over(c, rect(s, 36 + 32 * a, 50 + 26 * b, 54 + 32 * a, 62 + 26 * b), rgb(*((255, 90, 120), (120, 255, 150), (255, 220, 90), (110, 210, 255))[b]))
            over(c, poly(s, [(118, 216), (138, 216), (128, 194)]), rgb(255, 255, 255))
        elif i == 1:                                                                                   # maze
            for a in range(7):
                over(c, rect(s, 24 + 32 * a, 40 + 22 * (a % 3), 30 + 32 * a, 200 - 18 * (a % 4)) + rect(s, 24 + 30 * (a % 4), 46 + 26 * a, 130 + 30 * (a % 4), 51 + 26 * a), rgb(70, 240, 130))
            over(c, disc(s, 160, 130, 12), rgb(255, 220, 60))
        elif i == 2:                                                                                   # night racer
            over(c, rect(s, 0, 0, 256, 120), rgb(96, 24, 110))
            over(c, disc(s, 128, 118, 50) * (y < 120), rgb(255, 170, 70))
            over(c, poly(s, [(112, 120), (144, 120), (250, 256), (6, 256)]), rgb(40, 40, 56))
            over(c, poly(s, [(126, 120), (130, 120), (142, 256), (114, 256)]), rgb(255, 240, 200))
            over(c, rect(s, 94, 196, 162, 226), rgb(230, 40, 50))
        elif i == 3:                                                                                   # falling blocks
            cols = [(250, 90, 90), (90, 200, 250), (250, 210, 80), (140, 230, 120), (200, 120, 250)]
            for a in range(10):
                for b in range(12):
                    if b > 11 - g.integers(1, 7):
                        over(c, rect(s, 29 + 20 * a, 11 + 20 * b, 47 + 20 * a, 29 + 20 * b), rgb(*cols[g.integers(5)]))
        elif i == 4:                                                                                   # platforms and a climber
            for b in range(5):
                over(c, poly(s, [(20, 70 + 40 * b), (236, 60 + 40 * b + 12 * (b % 2)), (236, 68 + 40 * b + 12 * (b % 2)), (20, 78 + 40 * b)]), rgb(240, 80, 70))
            over(c, rect(s, 150, 74, 158, 110) + rect(s, 70, 116, 78, 150), rgb(90, 210, 240))
            over(c, disc(s, 54, 100, 9), rgb(255, 210, 120))
        else:                                                                                          # title card
            over(c, text_mask(s, "INSERT", 128, 92, 180, 40, "Arial Black"), rgb(255, 220, 80))
            over(c, text_mask(s, "5\u00a2", 128, 156, 120, 66, "Arial Black"), rgb(255, 90, 110))
            over(c, rect(s, 20, 20, 236, 236) - rect(s, 25, 25, 231, 231), rgb(80, 200, 255))
        over(c, text_mask(s, f"{(i + 3) * 1370:06d}", 70, 24, 80, 14), rgb(255, 255, 255))
        c = c * (1 - .22 * (y % 4 < 1.4))[..., None]
        over(c, 1 - rect(s, 10, 10, 246, 246, 6), rgb(4, 4, 6))
        A.put(reg, c * .5, None, .15, 0, np.clip(c * 1.15, 0, 1))
    # cabinet sides, coin door, marquees, lane
    s = (384, 256)
    y, x = np.mgrid[0:384, 0:256] + .5
    for i, reg in enumerate(I_SIDE):
        c = flat(reg, *((26, 40, 120), (150, 26, 34), (24, 24, 30))[i])
        for k in range(4):
            v = 90 + 46 * k
            over(c, poly(s, [(0, v), (256, v - 80), (256, v - 54), (0, v + 26)]), rgb(*((250, 200, 60), (240, 90, 60), (80, 200, 240), (250, 244, 226))[(k + i) % 4]))
        over(c, star(s, 128, 270, 60), rgb(250, 230, 150))
        lit(reg, c, .34)
    c = flat(I_COIN, 22, 22, 26)
    over(c, rect(s, 70, 150, 186, 320), rgb(74, 76, 82))
    over(c, rect(s, 76, 156, 180, 314), rgb(44, 46, 50))
    for cx in (104, 152):
        over(c, rect(s, cx - 13, 176, cx + 13, 206), rgb(200, 40, 30))
        over(c, rect(s, cx - 9, 180, cx + 9, 202), rgb(255, 140, 70))
    lit(I_COIN, c, .7)
    for i, (reg, name) in enumerate(zip(I_TOPS, ("STAR FLEET", "HEDGE MAZE", "NIGHT RUN", "BLOCK DROP", "LADDER UP", "NICKEL!"))):
        c = flat(reg, *((30, 40, 130), (20, 96, 60), (130, 20, 90), (190, 60, 20), (160, 30, 30), (20, 110, 150))[i])
        over(c, text_mask((64, 256), name, 128, 32, 224, 40, "Arial Black"), rgb(255, 240, 170))
        A.put(reg, c, None, .3, 0, c * .95)
    c = flat(I_SKEE, 40, 24, 70)
    over(c, rect(s, 0, 0, 256, 60), rgb(200, 40, 50))
    over(c, text_mask(s, "ROLL-A-SCORE", 128, 30, 220, 30, "Arial Black"), rgb(255, 236, 150))
    over(c, poly(s, [(20, 384), (236, 384), (210, 90), (46, 90)]), rgb(226, 190, 130))
    for cy, r in ((250, 74), (226, 50), (206, 30), (190, 14)):
        over(c, disc(s, 128, cy, r, r - 6), rgb(250, 246, 236))
    for cx, cy in ((128, 184), (128, 262), (70, 130), (186, 130)):
        over(c, disc(s, cx, cy, 13), rgb(20, 14, 20))
    lit(I_SKEE, c, .6)
    s = (256, 256)
    y, x = np.mgrid[0:256, 0:256] + .5
    b = np.random.default_rng(303).random((4, 12))[(y // 64).astype(int), np.minimum((x // 22).astype(int), 11)]
    lit(I_WOOD, rgb(168, 108, 62) * (.72 + .35 * b + .3 * (nz[:256, :256] - .5) - .3 * (x % 22 < 1.4))[..., None], .34)
    lit(I_CHAIR, rgb(196, 30, 30) * (.9 + .3 * (nz[256:512, :256] - .5))[..., None], .34, .4)
    c = np.broadcast_to(rgb(255, 206, 130), (*s, 3)) * (.45 + .55 * glow(s, 128, 90, 90))[..., None]
    for k in range(3):
        over(c, rect(s, 20 + 78 * k, 150, 80 + 78 * k, 236), [rgb(150, 40, 40), rgb(240, 232, 210), rgb(60, 100, 140)][k])
    lit(I_PANEL, c, .6)
    A.put(I_GLOW, flat(I_GLOW, 250, 236, 210), None, .5, 0, flat(I_GLOW, 255, 226, 180))
    A.put(I_DARK, flat(I_DARK, 22, 22, 26), None, .5, 0, flat(I_DARK, 4, 4, 6))
    # flats upstairs: blinds, curtains, one lamp-lit room
    s = (384, 384)
    y, x = np.mgrid[0:384, 0:384] + .5
    m = nz[600:984, 600:984]
    for i, reg in enumerate(I_ROOM):
        warm = (.30, .95, .12, .55)[i]
        c = np.broadcast_to(rgb(206, 166, 112), (*s, 3)) * (.35 + .3 * (m - .5) + .6 * glow(s, 250, 190, 110))[..., None]
        over(c, rect(s, 220, 250, 384, 384), rgb(70, 46, 36))
        over(c, poly(s, [(226, 190), (274, 190), (290, 236), (210, 236)]), rgb(255, 226, 160))
        drop = (210, 120, 384, 0)[i]
        slat = .70 + .30 * ((y % 12) / 12) - .35 * (y % 12 > 10)
        bl = (y < drop) * 1.0
        c = c * (1 - bl[..., None]) + rgb(206, 204, 194) * slat[..., None] * bl[..., None]
        if i in (1, 3):
            fold = .62 + .38 * np.sin(x / 8 + 1.4 * np.sin(x / 40))
            cur = ((x < 104) | (x > 288)) * 1.0
            c = c * (1 - cur[..., None]) + rgb(*((212, 190, 150), (120, 140, 150))[i == 3]) * fold[..., None] * cur[..., None]
        A.put(reg, c * .8, None, .8, 0, c * warm * np.array([1.0, .80, .55]) * .8)
    return A.C, None, orm3(A.R, A.M), A.E


# ------------------------------------------------------------------------------------------------ materials and export
TEXTURES = {BRICK: tex_brick, STUC: tex_stucco, ROOFM: tex_roof, TRIM: tex_trim, SIGN: tex_signs, INT: tex_interior, GLASS: None}
KINDS = ("albedo", "normal", "orm", "emission")


def maps(name):
    """{kind: array} for one material."""
    return {k: a for k, a in zip(KINDS, TEXTURES[name]()) if a is not None}


def load_img(name, a, noncolor):
    """Disk save, reload, pack: Blender 5.3 exports generated pixels as black otherwise."""
    p = TMP / f"v16av_{name}.png"
    write_png(p, a)
    im = bpy.data.images.load(str(p), check_existing=False)
    im.name = name
    if noncolor:
        im.colorspace_settings.name = "Non-Color"
    im.pack()
    return im


def make_materials():
    mats = {}
    for name, fn in TEXTURES.items():
        m = mats[name] = bpy.data.materials.new(name)
        m.use_nodes = True
        nt = m.node_tree
        L = nt.links.new
        bs = next(q for q in nt.nodes if q.type == "BSDF_PRINCIPLED")
        vc = nt.nodes.new("ShaderNodeVertexColor")
        vc.layer_name = "Color"
        if fn is None:
            L(vc.outputs["Color"], bs.inputs["Base Color"])
            L(vc.outputs["Alpha"], bs.inputs["Alpha"])
            bs.inputs["Roughness"].default_value, bs.inputs["Metallic"].default_value = .05, 0.0
            continue
        t = {}
        for kind, a in maps(name).items():
            q = nt.nodes.new("ShaderNodeTexImage")
            q.image = load_img(f"{name}_{kind}", a, kind in ("normal", "orm"))
            t[kind] = q.outputs["Color"]
        mx = nt.nodes.new("ShaderNodeMix")
        mx.data_type, mx.blend_type = "RGBA", "MULTIPLY"
        mx.inputs[0].default_value = 1.0
        L(t["albedo"], mx.inputs[6])
        L(vc.outputs["Color"], mx.inputs[7])
        L(mx.outputs[2], bs.inputs["Base Color"])
        if "normal" in t:
            nm = nt.nodes.new("ShaderNodeNormalMap")
            L(t["normal"], nm.inputs["Color"])
            L(nm.outputs["Normal"], bs.inputs["Normal"])
        sep = nt.nodes.new("ShaderNodeSeparateColor")
        L(t["orm"], sep.inputs[0])
        L(sep.outputs[1], bs.inputs["Roughness"])
        L(sep.outputs[2], bs.inputs["Metallic"])
        if "emission" in t:
            L(t["emission"], bs.inputs["Emission Color"])
            bs.inputs["Emission Strength"].default_value = 1.0
        print("  material", name, flush=True)
    return mats


def to_objects(mats):
    TO_B = Matrix(((1, 0, 0), (0, 0, -1), (0, 1, 0)))
    sc = bpy.context.scene.collection
    for name in sorted({k[0] for k in BUCKETS}):
        keys = [k for k in BUCKETS if k[0] == name]
        v, f, uv, c, s, mi = [], [], [], [], [], []
        for n, k in enumerate(keys):
            b = BUCKETS[k]
            o = len(v)
            v += b.v
            f += [tuple(i + o for i in q) for q in b.f]
            uv += b.uv
            c += b.c
            s += b.s
            mi += [n] * len(b.f)
        me = bpy.data.meshes.new(name)
        me.from_pydata([(p[0], -p[2], p[1]) for p in v], [], f)
        for k in keys:
            me.materials.append(mats[k[1]])
        me.polygons.foreach_set("material_index", mi)
        me.polygons.foreach_set("use_smooth", s)
        li = np.empty(len(me.loops), np.int32)
        me.loops.foreach_get("vertex_index", li)
        ul = me.uv_layers.new(name="UVMap")
        ul.data.foreach_set("uv", np.array(uv, np.float32)[li].ravel())
        ca = me.color_attributes.new("Color", "FLOAT_COLOR", "POINT")
        ca.data.foreach_set("color", np.array(c, np.float32).ravel())
        me.color_attributes.active_color = ca
        me.update()
        sc.objects.link(bpy.data.objects.new(name, me))
    root = bpy.data.objects.new("AvalonTheatre_Markers", None)
    sc.objects.link(root)
    for n, p, sca in MARK:
        e = bpy.data.objects.new(n, None)
        sc.objects.link(e)
        e.parent = root
        e.matrix_world = Matrix.Translation(TO_B @ Vector(p)) @ Matrix.Diagonal((sca[0], sca[2], sca[1], 1))


def read_glb(path):
    b = path.read_bytes()
    n = struct.unpack("<I", b[12:16])[0]
    return json.loads(b[20:20 + n]), b[20 + n + 8:]


def patch_glb(path):
    """Set the material flags outright and share the ORM map as occlusion."""
    j, bin_ = read_glb(path)
    for m in j["materials"]:
        g = m["name"] == GLASS
        m.pop("alphaCutoff", None)
        m["alphaMode"], m["doubleSided"] = ("BLEND", True) if g else ("OPAQUE", False)
        p = m.setdefault("pbrMetallicRoughness", {})
        p.pop("baseColorFactor", None)
        if "metallicRoughnessTexture" in p:
            m["occlusionTexture"] = {"index": p["metallicRoughnessTexture"]["index"]}
    s = json.dumps(j, separators=(",", ":")).encode()
    s += b" " * (-len(s) % 4)
    path.write_bytes(struct.pack("<4sII", b"glTF", 2, 28 + len(s) + len(bin_)) + struct.pack("<I4s", len(s), b"JSON") + s
                     + struct.pack("<I4s", len(bin_), b"BIN\0") + bin_)


# ------------------------------------------------------------------------------------------------ checks
def check_geometry(pos, tris):
    """pos: {object: N x 3 world points}. The shell must sit on the surveyed footprint, buried at the foot, capped at the lidar height."""
    F = np.array(FOOT)
    every = np.concatenate(list(pos.values()))
    lo, hi = every.min(0), every.max(0)
    print(f"  all parts   X {lo[0]:.2f} .. {hi[0]:.2f}   Y {lo[1]:.2f} .. {hi[1]:.2f}   Z {lo[2]:.2f} .. {hi[2]:.2f}")
    s = pos["AV_Shell"]
    a, b = s.min(0), s.max(0)
    print(f"  brick shell X {a[0]:.2f} .. {b[0]:.2f}   Y {a[1]:.2f} .. {b[1]:.2f}   Z {a[2]:.2f} .. {b[2]:.2f}   survey X {F[:, 0].min():.2f} .. {F[:, 0].max():.2f}  Z {F[:, 1].min():.2f} .. {F[:, 1].max():.2f}")
    assert np.isfinite(every).all()
    for k, (f0, f1) in ((0, (F[:, 0].min(), F[:, 0].max())), (2, (F[:, 1].min(), F[:, 1].max()))):
        assert -.25 < a[k] - f0 < .05 and -.05 < b[k] - f1 < .25, f"axis {k} is off the footprint"     # only cornices and copings oversail
    low = min(dem(*p) for p in FOOT)
    assert abs(a[1] - (low - 1.1)) < .02, "skirts must reach 1.1 m below the lowest grade"
    assert abs(hi[1] - (B + TOP)) < .05, f"height {hi[1] - B:.2f} m, lidar says {TOP:.2f}"
    assert hi[2] < F[:, 1].max() + 3.1 and hi[0] < F[:, 0].max() + 1.1 and lo[0] > F[:, 0].min() - .2 and lo[2] > F[:, 1].min() - .7, "something sticks out too far"
    assert TRI_MIN <= tris <= TRI_MAX, f"{tris} triangles, budget {TRI_MIN}-{TRI_MAX}"


def check_markers(names):
    nb, nf = sum(k.startswith("BOX_") for k in names), sum(k.startswith("FLOOR_") for k in names)
    assert nb >= 15 and nf == 4 and nb + nf == len(names) == len(set(names)), f"markers BOX {nb} FLOOR {nf} of {len(names)}"
    return nb, nf


def verify_glb(path):
    """Everything is read back from the file on disk: PNG content, budget, bounds, materials, markers."""
    j, bin_ = read_glb(path)
    names = []
    for im in j.get("images", []):
        bv = j["bufferViews"][im["bufferView"]]
        o = bv.get("byteOffset", 0)
        png = bin_[o:o + bv["byteLength"]]
        assert png[:4] == b"\x89PNG", im["name"]
        p = TMP / "check.png"
        p.write_bytes(png)
        i = bpy.data.images.load(str(p), check_existing=False)
        i.colorspace_settings.name = "Non-Color"
        a = np.empty(len(i.pixels), np.float32)
        i.pixels.foreach_get(a)
        a = a.reshape(-1, i.channels)[:, :3]
        mx, mean = float(a.max()) * 255, float(a.mean()) * 255
        print(f"  PNG {im['name']:<30} {i.size[0]}x{i.size[1]}  max {mx:.0f}  mean {mean:.1f}  {len(png) / 1e6:.2f} MB")
        assert tuple(i.size) == (TEX, TEX) and mx >= 120 and mean > 4, f"{im['name']} is black"
        bpy.data.images.remove(i)
        names.append(im["name"])
    for k in KINDS:
        assert any(k in n for n in names), f"no {k} map"
    assert 6 <= len(j["materials"]) <= 9, f"{len(j['materials'])} materials"
    pos, tris = {}, 0
    for nd in j["nodes"]:
        if "mesh" not in nd:
            continue
        assert not any(k in nd for k in ("translation", "rotation", "scale", "matrix")), f"{nd['name']} is not 1:1"
        for p in j["meshes"][nd["mesh"]]["primitives"]:
            a = j["accessors"][p["attributes"]["POSITION"]]
            tris += j["accessors"][p["indices"]]["count"] // 3
            pos.setdefault(nd["name"], []).extend([a["min"], a["max"]])
    check_geometry({k: np.array(v) for k, v in pos.items()}, tris)
    root = next(q for q in j["nodes"] if q.get("name") == "AvalonTheatre_Markers")
    kids = [j["nodes"][i]["name"] for i in root["children"]]
    nb, nf = check_markers(kids)
    assert len(kids) == len(MARK)
    print(f"RESULT tris {tris}  materials {len(j['materials'])}  surfaces {sum(len(m['primitives']) for m in j['meshes'])}  BOX {nb}  FLOOR {nf}  size {path.stat().st_size / 1e6:.1f} MB")


# ------------------------------------------------------------------------------------------------ inspection sheet
# name, camera, target, lens, dusk
SHOTS = [("front_belmont", (-484.5, 4.6, -627.5), (-485.6, 4.6, -657.6), 25, False), ("corner_35th_belmont", (-448.5, 3.2, -640.5), (-476.5, 4.7, -660.5), 27, False),
         ("side_35th", (-436.0, 6.5, -661.0), (-466.0, 4.4, -672.0), 31, False), ("dusk_marquee", (-485.2, 1.75, -647.6), (-477.9, 5.0, -657.9), 25, True)]


def render(folder):
    """Four 1024 x 768 Cycles views of the re-imported GLB and a 2 x 2 contact sheet."""
    folder.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(OUT))
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.samples, sc.cycles.use_denoising, sc.cycles.transparent_max_bounces = 64, True, 24
    r = sc.render
    r.resolution_x, r.resolution_y, r.resolution_percentage, r.image_settings.file_format = 1024, 768, 100, "PNG"
    r.image_settings.color_mode = "RGB"
    sc.view_settings.view_transform = "AgX"
    w = bpy.data.worlds.new("sky")
    sc.world = w
    w.use_nodes = True
    nt = w.node_tree
    bg = next((q for q in nt.nodes if q.type == "BACKGROUND"), None)
    if bg is None:
        bg = nt.nodes.new("ShaderNodeBackground")
        nt.links.new(bg.outputs[0], nt.nodes.new("ShaderNodeOutputWorld").inputs[0])
    glows = []
    for m in list(bpy.data.materials):                 # Cycles ignores culling; the game does not
        nt = m.node_tree
        if not nt:
            continue
        for q in nt.nodes:
            if q.type == "BSDF_PRINCIPLED" and q.inputs["Emission Color"].links:
                glows.append(q.inputs["Emission Strength"])
        out = next((q for q in nt.nodes if q.type == "OUTPUT_MATERIAL"), None)
        if m.name.startswith(GLASS) or not out or not out.inputs["Surface"].links:
            continue
        mx, tr, geo = nt.nodes.new("ShaderNodeMixShader"), nt.nodes.new("ShaderNodeBsdfTransparent"), nt.nodes.new("ShaderNodeNewGeometry")
        src = out.inputs["Surface"].links[0].from_socket
        nt.links.new(geo.outputs["Backfacing"], mx.inputs[0])
        nt.links.new(src, mx.inputs[1])
        nt.links.new(tr.outputs[0], mx.inputs[2])
        nt.links.new(mx.outputs[0], out.inputs["Surface"])
    g2b = lambda p: Vector((p[0], -p[2], p[1] + B))

    def ground(name, xs, zs, lift, col):               # stand-in walk and road on the DEM, for the picture only
        v = [(x, -z, dem(x, z) + lift) for z in zs for x in xs]
        k = len(xs)
        f = [(a * k + i, a * k + i + 1, (a + 1) * k + i + 1, (a + 1) * k + i) for a in range(len(zs) - 1) for i in range(k - 1)]
        me = bpy.data.meshes.new(name)
        me.from_pydata(v, [], f)
        gm = bpy.data.materials.new(name)
        gm.use_nodes = True
        b = next(q for q in gm.node_tree.nodes if q.type == "BSDF_PRINCIPLED")
        b.inputs["Base Color"].default_value, b.inputs["Roughness"].default_value = (*col, 1), .85
        me.materials.append(gm)
        sc.collection.objects.link(bpy.data.objects.new(name, me))
    ground("road", np.linspace(-540, -420, 41), np.linspace(-610, -720, 38), .0, (.07, .07, .075))
    ground("walk_s", np.linspace(-530, -461.9, 24), np.array([-653.9, -655.8, -657.55]), WALK, (.36, .35, .33))
    ground("walk_e", np.array([-465.8, -463.8, -461.9]), np.linspace(-657.5, -700, 16), WALK, (.36, .35, .33))

    def aim(ob, pos, at):
        ob.location = g2b(pos)
        ob.rotation_euler = (g2b(at) - g2b(pos)).to_track_quat("-Z", "Y").to_euler()
    sun = bpy.data.lights.new("sun", "SUN")
    sun.angle, sun.color = .02, (1, .94, .85)
    so = bpy.data.objects.new("sun", sun)
    sc.collection.objects.link(so)
    aim(so, (-455, 48, -610), (-484, 0, -660))
    cam = bpy.data.cameras.new("cam")
    cam.clip_end = 400
    co = bpy.data.objects.new("cam", cam)
    sc.collection.objects.link(co)
    sc.camera = co
    tiles = []
    for name, pos, at, lens, dusk in SHOTS:
        aim(co, pos, at)
        cam.lens = lens
        sun.energy = .0 if dusk else 3.4
        bg.inputs[0].default_value, bg.inputs[1].default_value = ((.10, .13, .30, 1), .22) if dusk else ((.50, .62, .80, 1), .85)
        sc.view_settings.exposure = .9 if dusk else .15
        for s in glows:                                # the game lifts emission at night in the same way
            s.default_value = 2.2 if dusk else 1.0
        p = folder / f"{name}.png"
        r.filepath = str(p)
        bpy.ops.render.render(write_still=True)
        i = bpy.data.images.load(str(p), check_existing=False)
        i.colorspace_settings.name = "Non-Color"
        a = np.empty(len(i.pixels), np.float32)
        i.pixels.foreach_get(a)
        tiles.append(a.reshape(768, 1024, i.channels)[::-1, :, :3])
        print("  rendered", p, flush=True)
        assert tiles[-1].max() > .3, f"{name} rendered black"
    write_png(folder / "sheet.png", np.vstack([np.hstack(tiles[:2]), np.hstack(tiles[2:])]))
    print("  sheet", folder / "sheet.png")


# ------------------------------------------------------------------------------------------------ entry points
def report():
    by, tot = {}, 0
    for (o, m), b in BUCKETS.items():
        t = sum(len(q) - 2 for q in b.f)
        by[o] = by.get(o, 0) + t
        tot += t
    print("triangles", by, "total", tot)
    return tot


def option(argv, flag):
    if flag not in argv:
        return None
    k = argv.index(flag) + 1
    if k >= len(argv):
        sys.exit(f"{flag} needs a folder")
    return Path(argv[k])


def main():
    global TMP
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    dropped = build()
    tris = report()
    print(f"  degenerate or duplicate faces removed: {dropped}")
    check_geometry({o: np.array([b.v[i] for (k, _), b in BUCKETS.items() if k == o for f in b.f for i in f]) for o in {k[0] for k in BUCKETS}}, tris)
    nb, nf = check_markers([m[0] for m in MARK])
    mats = {k[1] for k in BUCKETS}
    assert mats == set(TEXTURES) and 6 <= len(mats) <= 9, mats
    folder = option(argv, "--textures")
    if folder:
        folder.mkdir(parents=True, exist_ok=True)
        for name in TEXTURES:
            for kind, a in (maps(name) if TEXTURES[name] else {}).items():
                assert a.shape == (TEX, TEX, 3) and np.isfinite(a).all() and a.max() > .47 and a.mean() > .016, f"{name} {kind}"
                write_png(folder / f"{name}_{kind}.png", a)
                print(f"  {name}_{kind}.png  mean {a.mean():.3f}", flush=True)
    if "--dry-run" in argv or folder:
        print(f"dry run passed: {tris} triangles, {len(mats)} materials, markers BOX {nb} FLOOR {nf}")
        return
    if bpy is None:
        sys.exit("Run this inside Blender, or pass --dry-run")
    folder = option(argv, "--render")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    TMP = Path(tempfile.mkdtemp(prefix="v16av_", dir="/tmp"))
    try:
        to_objects(make_materials())
        OUT.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", export_yup=True, export_apply=False, export_image_format="AUTO",
                                  export_vertex_color="ACTIVE", export_all_vertex_colors=False, export_animations=False, export_cameras=False, export_lights=False)
        patch_glb(OUT)
        verify_glb(OUT)
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
    if folder:
        render(folder)


if __name__ == "__main__":
    main()
