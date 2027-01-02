#!/usr/bin/env python3
"""
V16 HERO ARCHITECTURE — 1927 McMENAMINS BAGDAD THEATER & PUB
3702–3726 SE Hawthorne Blvd, Portland, OR  (BLDG_ID: 1S1E01DA-12300-B1)
-----------------------------------------------------------------------
Usage:
  blender --background --python scripts/build_v16_hero_bagdad_theater.py
  blender --background --python scripts/build_v16_hero_bagdad_theater.py -- --render /tmp/v16_hero_bagdad_sheet

Ground truth sources:
  data/buildings.geojson                 1S1E01DA-12300-B1 footprint (28.63 m x 50.54 m, 1927, max 65.96 ft / 20.1 m)
  godot_sim/data/sim_runtime.json        DEM bilinear surface (WorldData._sample_dem() exact match)
  data/street_level_refs/bldg_1S1E01DA-12300-B1.jpg
                                         Sandy-cream Mediterranean stucco, 3D Moorish scalloped blind-arcade cornice,
                                         red-brown Spanish barrel-tile eaves + rafter tails + terracotta gutters,
                                         twin terracotta arched doors with turquoise Moorish arabesque medallions,
                                         black-and-white striped sloped awnings + mini barrel-tile hoods, cypress planters.

Coordinate system:
  Authored 1:1 in Godot world metres (+X east, +Y up, +Z south), exported with export_yup=True so the GLB
  mounts directly at Vector3.ZERO. Jolt Layer-2 wall/vestibule colliders travel under Bagdad_Markers.
"""
import argparse
import json
import math
import random
import shutil
import struct
import sys
import zlib
from pathlib import Path

import numpy as np

try:
    import bpy
    from mathutils import Matrix, Vector
except ImportError:                    # --dry-run outside Blender: geometry, colliders and budget only, nothing written
    if "--dry-run" not in sys.argv:
        raise
    bpy = None

    class Matrix:
        @staticmethod
        def Rotation(a, n, axis):
            assert n == 3 and axis == "Y"
            c, s = math.cos(a), math.sin(a)
            return np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]])

    def Vector(v):
        return np.array(v, dtype=float)

DRY = bpy is None
DRY_LETTERS = []                       # channel letters skipped in --dry-run (their tessellation needs Blender's font engine)

# =============================================================================
# PATHS, BUDGETS & CLI
# =============================================================================
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "godot_sim" / "assets_v4" / "v16_hero_bagdad_theater.glb"
TMP = Path("/tmp/v16_bagdad_textures")

FONT_SANS = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
FONT_SERIF = "/System/Library/Fonts/Supplemental/Georgia Bold.ttf"
if not Path(FONT_SERIF).exists():
    FONT_SERIF = FONT_SANS

MIN_TRIS, MAX_TRIS = 12000, 18000
MAT_BUDGET = 12
MIN_PNG_PEAK = 200
TEX_SIZE = 2048

RNG = random.Random(1927)
NP = np.random.default_rng(1927)


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else (sys.argv[1:] if DRY else [])
    ap = argparse.ArgumentParser(description="Build 1927 McMenamins Bagdad Theater hero GLB")
    ap.add_argument("--render", type=str, default=None, help="Output folder for 2x2 Cycles inspection sheet")
    ap.add_argument("--dry-run", action="store_true", help="Geometry, colliders and budget only (NumPy, no Blender)")
    return ap.parse_args(argv)


# =============================================================================
# TERRAIN DEM & EXACT FOOTPRINT GEOMETRY (1S1E01DA-12300-B1)
# =============================================================================
_rt = json.loads((ROOT / "godot_sim/data/sim_runtime.json").read_text())["dem"]
_D = np.array(_rt["heights"], float).reshape(_rt["ny"], _rt["nx"])


def dem(x, z):
    """Exact bilinear match to WorldData._sample_dem()."""
    fx = (x - _rt["xmin"]) / (_rt["xmax"] - _rt["xmin"]) * (_rt["nx"] - 1)
    fy = (-z - _rt["ymin"]) / (_rt["ymax"] - _rt["ymin"]) * (_rt["ny"] - 1)
    fx = min(max(fx, 0.0), _rt["nx"] - 1.0001)
    fy = min(max(fy, 0.0), _rt["ny"] - 1.0001)
    i, j = int(fx), int(fy)
    a, b = fx - i, fy - j
    return float(
        (_D[j, i] * (1.0 - a) + _D[j, i + 1] * a) * (1.0 - b)
        + (_D[j + 1, i] * (1.0 - a) + _D[j + 1, i + 1] * a) * b
    )


# Exact surveyed polygon corners (x east, z south) from data/buildings.geojson
# Full polygon: [(-230.66,-105.3), (-230.58,-123.81), (-230.47,-146.66), (-230.47,-147.0),
#                (-258.87,-147.13), (-259.1,-96.72), (-255.41,-96.7), (-230.71,-96.59)]
FP_NW = (-258.87, -147.13)   # SE 37th Ave & SE Hawthorne Blvd corner
FP_NE = (-230.47, -147.00)   # SE Hawthorne Blvd east lot line
FP_SE = (-230.71, -96.59)    # Rear alley east corner
FP_SW = (-259.10, -96.72)    # SE 37th Ave south alley corner

FP_W = math.hypot(FP_NE[0] - FP_NW[0], FP_NE[1] - FP_NW[1])   # 28.400 m (Hawthorne frontage)
FP_D = math.hypot(FP_SW[0] - FP_NW[0], FP_SW[1] - FP_NW[1])   # 50.411 m (37th Ave depth)
BUILDING_YAW = math.atan2(-(FP_NE[1] - FP_NW[1]), FP_NE[0] - FP_NW[0])


def fp(xm, zm):
    """Bilinear footprint map: xm in [0..FP_W] west->east, zm in [0..FP_D] north->south."""
    fx, fz = xm / FP_W, zm / FP_D
    x = (1 - fx) * (1 - fz) * FP_NW[0] + fx * (1 - fz) * FP_NE[0] + fx * fz * FP_SE[0] + (1 - fx) * fz * FP_SW[0]
    z = (1 - fx) * (1 - fz) * FP_NW[1] + fx * (1 - fz) * FP_NE[1] + fx * fz * FP_SE[1] + (1 - fx) * fz * FP_SW[1]
    return (x, z)


# Architectural vertical datum (Hawthorne grade ~49.18 m, south alley ~48.88 m)
BASE_Y = round(dem(-244.67, -147.06), 2)   # 49.18 m
WALK_LIFT = 0.16
VEST_Y = BASE_Y + WALK_LIFT                # 49.34 m (terrazzo entry vestibule floor)
Y_SUB = BASE_Y - 0.90                      # 48.28 m (solid foundation plinth into sloped DEM)

# Historic 1927 3-zone heights
Y_GF_TOP = BASE_Y + 4.55                   # 53.73 m (ground-floor belt / marquee soffit)
Y_FRONT_EAVE = BASE_Y + 10.65              # 59.83 m (2-story front commercial & Backstage Bar eave)
Y_FRONT_RIDGE = BASE_Y + 11.45             # 60.63 m (Spanish tile eave roof ridge)
Y_FRONT_CROWN = BASE_Y + 12.10             # 61.28 m (stepped Moorish center parapet behind blade sign)
Y_AUD_EAVE = BASE_Y + 14.50                # 63.68 m (main auditorium side eaves)
Y_AUD_RIDGE = BASE_Y + 16.65               # 65.83 m (pitched auditorium gable ridge)
Y_WING_TOP = BASE_Y + 11.40                # 60.58 m (flanking stage dressing-room wings)
Y_FLY_TOP = BASE_Y + 20.10                 # 69.28 m (iconic 20.1 m / 66 ft stage fly-tower parapet)
Y_CUPOLA_TOP = BASE_Y + 21.15              # 70.33 m (stage smoke-hatch louver penthouse)

# Zone depth splits along zm (north=0 .. south=FP_D)
Z_FRONT_END = 14.0
Z_BAR_WING_END = 24.5
Z_AUD_START = 13.6
Z_AUD_END = 40.5
Z_FLY_END = FP_D

# Fly-tower lateral inset (stage wings flank east & west)
FLY_X0, FLY_X1 = 3.4, FP_W - 3.4


# =============================================================================
# COLOR PALETTE (linear sRGB, matched to bldg_1S1E01DA-12300-B1.jpg)
# =============================================================================
def srgb(r, g, b, k=1.0, a=1.0):
    f = lambda c: ((c / 255.0) / 12.92 if c <= 10.31 else ((c / 255.0 + 0.055) / 1.055) ** 2.4) * k
    return (f(r), f(g), f(b), a)


def mul(c, k):
    return (c[0] * k, c[1] * k, c[2] * k, c[3])


WHITE = (1.0, 1.0, 1.0, 1.0)
STUCCO = srgb(228, 212, 180, 1.06)          # warm sandy-cream Mediterranean stucco
STUCCO_WARM = srgb(218, 198, 162, 1.04)     # slightly warmer recessed arch/corbel tone
STUCCO_DARK = srgb(184, 168, 140, 1.00)     # shaded plinth / under-eave stucco
TERRA_DOOR = srgb(162, 76, 46, 1.05)        # rich burnt-terracotta doors & window frames
TERRA_GUTTER = srgb(154, 86, 62, 1.02)      # aged terracotta/copper gutters & downspouts
TILE_RED = srgb(176, 94, 66, 1.05)          # Spanish clay barrel-tile tint
TIMBER_DARK = srgb(68, 44, 30, 1.00)        # dark timber soffit & rafter tails
TIMBER_CREAM = srgb(196, 176, 144, 1.00)    # painted rafter tail tip accent
BRASS = srgb(212, 174, 88, 1.05)            # antique marquee & ticket-booth brass
BURGUNDY = srgb(112, 26, 28, 1.04)          # historic 1927 Bagdad marquee/blade burgundy
TEAL_ACCENT = srgb(62, 142, 134, 1.04)      # Moorish turquoise ceramic accent
IRON_BLACK = srgb(34, 35, 38, 1.00)         # wrought-iron Juliet balconies & fire escape
PLANTER_DARK = srgb(42, 42, 44, 1.00)       # tall dark charcoal planters (from photo)
PLANTER_TERRA = srgb(144, 72, 46, 1.00)     # sculpted terracotta corner planters
GALV_METAL = srgb(166, 170, 174, 1.00)      # rooftop HVAC & galvanized flashing
ROOF_TAR = srgb(104, 98, 92, 1.00)          # flat built-up roof behind parapets
GLASS_TINT = (0.18, 0.24, 0.26, 0.28)       # translucent ticket-booth & door glass


# =============================================================================
# MESH BUCKETS & GEOMETRY PRIMITIVES (Godot world coords: +X east, +Y up, +Z south)
# =============================================================================
UV_SCALE = {
    "Bagdad_Stucco": 1.0 / 5.0,
    "Bagdad_SpanishTile": 1.0 / 2.2,
    "Bagdad_TerracottaTrim": 1.0 / 2.6,
    "Bagdad_PubInterior": 1.0,
    "Bagdad_AwningTerrazzo": 1.0 / 1.8,
    "Bagdad_Metal": 1.0 / 2.0,
    "Bagdad_MuralGhost": 1.0,
    "Bagdad_MarqueeEmissive": 1.0,
    "Bagdad_Foliage": 1.0 / 1.4,
    "Bagdad_GlassClear": 1.0,
}

BUCKETS = {}
OBJ = "Bagdad_Theater"


class Bucket:
    __slots__ = ("v", "f", "uv", "c", "s")

    def __init__(self):
        self.v, self.f, self.uv, self.c, self.s = [], [], [], [], []


def V(*a):
    return np.array(a, float)


def face(mat, pts, uvs, cols=WHITE, smooth=False):
    b = BUCKETS.setdefault((OBJ, mat), Bucket())
    i = len(b.v)
    b.v += [tuple(p) for p in pts]
    b.f.append(tuple(range(i, i + len(pts))))
    b.uv += list(uvs)
    b.c += [cols] * len(pts) if isinstance(cols[0], (int, float)) else list(cols)
    b.s.append(smooth)


def quad(mat, pts, col=WHITE, uv=None, smooth=False):
    """pts: 4 corners CCW from visible side. uv=(u0,v0,u1,v1) or None for world-metre tiling."""
    p = [V(*q) for q in pts]
    if uv is None:
        s = UV_SCALE.get(mat, 1.0)
        n = np.cross(p[1] - p[0], p[3] - p[0])
        if abs(n[1]) > 0.72 * max(np.linalg.norm(n), 1e-9):
            uvs = [(q[0] * s, -q[2] * s) for q in p]
        else:
            d = V(p[1][0] - p[0][0], 0.0, p[1][2] - p[0][2])
            dn = np.linalg.norm(d)
            if dn > 1e-6:
                d /= dn
                uvs = [(float(q @ d) * s, q[1] * s) for q in p]
            else:
                uvs = [(q[0] * s, q[1] * s) for q in p]
    else:
        uvs = [(uv[0], uv[1]), (uv[2], uv[1]), (uv[2], uv[3]), (uv[0], uv[3])]
    face(mat, p, uvs, col, smooth)


def box(mat, c, size, col=WHITE, yaw=0.0, skip="", uv=None):
    """Box at centre c=(x,y,z) with size=(sx,sy,sz). skip subset of 'btnews'."""
    hx, hy, hz = size[0] * 0.5, size[1] * 0.5, size[2] * 0.5
    R = np.array(Matrix.Rotation(yaw, 3, "Y"))
    q = lambda x, y, z: V(*c) + R @ V(x * hx, y * hy, z * hz)
    sides = {
        "s": [(-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)],
        "n": [(1, -1, -1), (-1, -1, -1), (-1, 1, -1), (1, 1, -1)],
        "e": [(1, -1, 1), (1, -1, -1), (1, 1, -1), (1, 1, 1)],
        "w": [(-1, -1, -1), (-1, -1, 1), (-1, 1, 1), (-1, 1, -1)],
        "t": [(-1, 1, 1), (1, 1, 1), (1, 1, -1), (-1, 1, -1)],
        "b": [(-1, -1, -1), (1, -1, -1), (1, -1, 1), (-1, -1, 1)],
    }
    for k, pts in sides.items():
        if k not in skip:
            quad(mat, [q(*a) for a in pts], col, uv)


def cyl(mat, a, b, r0, r1, n, col=WHITE, cap=True, uv_box=None, smooth=True):
    a, b = V(*a), V(*b)
    dv = b - a
    L = float(np.linalg.norm(dv))
    if L < 1e-6:
        return
    w = dv / L
    t = V(1, 0, 0) if abs(w[0]) < 0.9 else V(0, 1, 0)
    u = np.cross(t, w)
    u /= np.linalg.norm(u)
    v = np.cross(w, u)
    ring = lambda c, r: [c + r * (math.cos(2 * math.pi * i / n) * u + math.sin(2 * math.pi * i / n) * v) for i in range(n)]
    A, C = ring(a, r0), ring(b, r1)
    bk = BUCKETS.setdefault((OBJ, mat), Bucket())
    base = len(bk.v)
    u0, v0, u1, v1 = uv_box if uv_box else (0.0, 0.0, 1.0, max(0.25, L * 0.5))
    for i in range(n + 1):
        fu = u0 + (u1 - u0) * (i / n)
        for p, fv in ((A[i % n], v0), (C[i % n], v1)):
            bk.v.append(tuple(p))
            bk.uv.append((fu, fv))
            bk.c.append(col)
    for i in range(n):
        k = base + 2 * i
        bk.f.append((k, k + 2, k + 3, k + 1))
        bk.s.append(smooth)
    if cap and r1 > 1e-4:
        cu, cv = (u0 + u1) * 0.5, (v0 + v1) * 0.5
        face(mat, C, [(cu + 0.05 * math.cos(6.283 * i / n), cv + 0.05 * math.sin(6.283 * i / n)) for i in range(n)], col)


def bulb_globe(mat, center, r, uv_sw, col=WHITE):
    """Compact 8-tri faceted incandescent marquee bulb globe (outward normals)."""
    cx, cy, cz = center
    top = (cx, cy + r * 0.65, cz)
    bot = (cx, cy - r * 1.15, cz)
    ring = [(cx + r * math.cos(-math.pi * 0.5 * i), cy - r * 0.18, cz + r * math.sin(-math.pi * 0.5 * i)) for i in range(4)]
    uc, vc = (uv_sw[0] + uv_sw[2]) * 0.5, (uv_sw[1] + uv_sw[3]) * 0.5
    uv3 = [(uc, vc)] * 3
    for i in range(4):
        j = (i + 1) % 4
        face(mat, [ring[i], ring[j], top], uv3, col, smooth=True)
        face(mat, [ring[j], ring[i], bot], uv3, col, smooth=True)


class Wall:
    """p0 -> p1 runs left-to-right seen from outside. u along wall, v world height, n outward."""

    def __init__(self, p0, p1):
        self.o = V(p0[0], 0.0, p0[1])
        d = V(p1[0] - p0[0], 0.0, p1[1] - p0[1])
        self.L = float(np.linalg.norm(d))
        self.u = d / self.L
        self.n = V(-self.u[2], 0.0, self.u[0])

    def p(self, u, v, d=0.0):
        return self.o + self.u * u + self.n * d + V(0.0, v, 0.0)

    def q(self, mat, u0, u1, v0, v1, d=0.0, col=WHITE, uv=None, grime=False):
        c = col
        if grime and mat == "Bagdad_Stucco" and (v1 - v0) > 1.2 and isinstance(col[0], (int, float)):
            c = [mul(col, 0.90), mul(col, 0.90), col, col]
        quad(mat, [self.p(u0, v0, d), self.p(u1, v0, d), self.p(u1, v1, d), self.p(u0, v1, d)], c, uv)

    def b(self, mat, u0, u1, v0, v1, d0, d1, col=WHITE, ends=True, top=True, bottom=True, uv=None, grime=False):
        self.q(mat, u0, u1, v0, v1, d1, col, uv, grime=grime)
        if ends:
            quad(mat, [self.p(u0, v0, d0), self.p(u0, v0, d1), self.p(u0, v1, d1), self.p(u0, v1, d0)], mul(col, 0.93), uv)
            quad(mat, [self.p(u1, v0, d1), self.p(u1, v0, d0), self.p(u1, v1, d0), self.p(u1, v1, d1)], mul(col, 0.93), uv)
        if top:
            quad(mat, [self.p(u0, v1, d1), self.p(u1, v1, d1), self.p(u1, v1, d0), self.p(u0, v1, d0)], mul(col, 1.03), uv)
        if bottom:
            quad(mat, [self.p(u0, v0, d0), self.p(u1, v0, d0), self.p(u1, v0, d1), self.p(u0, v0, d1)], mul(col, 0.78), uv)


# =============================================================================
# ATLAS UV REGIONS (u0, v0, u1, v1) with v=0 bottom, v=1 top
# =============================================================================
# Bagdad_TerracottaTrim: upper half wood/terracotta panels, lower-left arch tympanum, lower-right Moorish tile medallion
TT_WOOD = (0.02, 0.52, 0.98, 0.98)
TT_DOOR_PANEL = (0.04, 0.54, 0.48, 0.96)
TT_TYMPANUM = (0.01, 0.01, 0.49, 0.49)
TT_MEDALLION = (0.51, 0.01, 0.99, 0.49)

# Bagdad_PubInterior: upper half warm glowing pub interior, lower-left upper arched glass, lower-right crimson theater lobby
PI_PUB = (0.01, 0.51, 0.99, 0.99)
PI_UPPER = (0.01, 0.01, 0.49, 0.49)
PI_LOBBY = (0.51, 0.01, 0.99, 0.49)

# Bagdad_AwningTerrazzo: upper half black-and-white striped canvas, lower half geometric 1927 terrazzo floor
AT_AWNING_STRIPE = (0.0, 0.52, 1.0, 0.99)
AT_AWNING_DARK = (0.0, 0.52, 0.08, 0.65)
AT_TERRAZZO = (0.02, 0.02, 0.98, 0.48)

# Bagdad_MarqueeEmissive: swatches along top strip, front readerboard, 2 side readerboards, 4 movie posters
SW_NAMES = ["warm_bulb", "neon_gold", "neon_red", "neon_teal", "neon_cream", "exit_red", "lantern", "off"]
SW = {n: (i / 8.0 + 0.012, 0.935, (i + 1) / 8.0 - 0.012, 0.990) for i, n in enumerate(SW_NAMES)}
EM_FRONT = (0.01, 0.65, 0.99, 0.91)
EM_SIDE_L = (0.01, 0.39, 0.49, 0.62)
EM_SIDE_R = (0.51, 0.39, 0.99, 0.62)
EM_POSTERS = [(0.015 + i * 0.245, 0.02, 0.240 + i * 0.245, 0.36) for i in range(4)]

# Bagdad_MuralGhost: full 2048x2048 weathered ghost-sign panel
MURAL_FULL = (0.01, 0.01, 0.99, 0.99)


def sub(r, a0, b0, a1, b1):
    return (
        r[0] + (r[2] - r[0]) * a0,
        r[1] + (r[3] - r[1]) * b0,
        r[0] + (r[2] - r[0]) * a1,
        r[1] + (r[3] - r[1]) * b1,
    )


# =============================================================================
# 3D FONT CHANNEL LETTERS & RASTERIZED TEXT MASKS
# =============================================================================
def text_mesh(body, font_path=FONT_SANS, res=1, extrude=0.0):
    cu = bpy.data.curves.new("bagdad_txt", "FONT")
    cu.font = bpy.data.fonts.load(font_path, check_existing=True)
    cu.body, cu.resolution_u, cu.extrude, cu.align_x = body, res, extrude, "CENTER"
    ob = bpy.data.objects.new("bagdad_txt", cu)
    bpy.context.scene.collection.objects.link(ob)
    bpy.context.view_layer.update()
    me = ob.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh()
    me.calc_loop_triangles()
    vs = np.array([v.co[:] for v in me.vertices], float)
    ts = [tuple(t.vertices) for t in me.loop_triangles]
    ob.to_mesh_clear()
    bpy.data.objects.remove(ob)
    bpy.data.curves.remove(cu)
    return vs, ts


def channel_letter(w, ch, uc, vc, target_h, d, depth=0.11, face_sw="neon_cream", side_col=BURGUNDY, res=1):
    """Single 3D extruded glowing neon channel letter mounted on wall w."""
    if DRY:
        DRY_LETTERS.append(ch)
        return
    vs, ts = text_mesh(ch, FONT_SANS, res=res, extrude=0.5)
    lo, hi = vs.min(0), vs.max(0)
    k = target_h / max(hi[1] - lo[1], 1e-5)
    cx, cy = (lo[0] + hi[0]) * 0.5, (lo[1] + hi[1]) * 0.5
    P = [w.p(uc + (v[0] - cx) * k, vc + (v[1] - cy) * k, d + (v[2] + 0.5) * depth) for v in vs]
    sw = SW[face_sw]
    uvc = [((sw[0] + sw[2]) * 0.5, (sw[1] + sw[3]) * 0.5)] * 3
    for t in ts:
        zs = [vs[i][2] for i in t]
        if max(zs) < -0.05:
            continue  # omit back face against sign cabinet
        if min(zs) > 0.05:
            face("Bagdad_MarqueeEmissive", [P[i] for i in t], uvc, WHITE)
        else:
            face("Bagdad_Metal", [P[i] for i in t], [(0.2, 0.2)] * 3, side_col)


# =============================================================================
# PURE NUMPY 2048x2048 PROCEDURAL PBR TEXTURES
# =============================================================================
def spectral(n, beta=1.8, lo=1, hi=None, seed=0):
    g = np.random.default_rng(seed)
    f = np.hypot(*np.meshgrid(np.fft.fftfreq(n) * n, np.fft.fftfreq(n) * n))
    amp = np.where((f >= lo) & (f <= (hi or n)), 1.0 / np.maximum(f, 1.0) ** beta, 0.0)
    a = np.fft.ifft2(amp * np.exp(2j * np.pi * g.random((n, n)))).real
    a = (a - a.mean()) / (a.std() + 1e-9)
    return np.clip(a * 0.18 + 0.5, 0.0, 1.0)


def up(a, n):
    """Fast tileable bilinear upsample to (n, n)."""
    m = a.shape[0]
    t = np.arange(n) * (m / n)
    i = t.astype(int)
    f = (t - i).astype(np.float32)
    b = a[i] * (1.0 - f)[:, None] + a[(i + 1) % m] * f[:, None]
    return b[:, i] * (1.0 - f)[None] + b[:, (i + 1) % m] * f[None]


def normal_from(h, k):
    dx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * k
    dy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * k
    n = np.dstack([-dx, dy, np.ones_like(h)])
    n /= np.linalg.norm(n, axis=2, keepdims=True)
    return n * 0.5 + 0.5


def orm(rough, metal=0.0, ao=None):
    r = np.clip(rough, 0.04, 0.99)
    o = np.ones_like(r) if ao is None else np.clip(ao, 0.25, 1.0)
    m = np.full_like(r, metal) if np.isscalar(metal) else np.clip(metal, 0.0, 1.0)
    return np.dstack([o, r, m])


def write_png(path, a):
    a = (np.clip(a, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)
    h, w, c = a.shape
    raw = np.zeros((h, w * c + 1), np.uint8)
    raw[:, 1:] = a.reshape(h, -1)
    raw[1:, 1:] -= a[:-1].reshape(h - 1, -1)
    raw[1:, 0] = 2  # PNG Up filter
    ch = lambda tag, data: struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + ch(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, {3: 2, 4: 6}[c], 0, 0, 0))
        + ch(b"IDAT", zlib.compress(raw.tobytes(), 6))
        + ch(b"IEND", b"")
    )


def raster(shape, tris, ss=2):
    H, W = shape
    m = np.zeros((H * ss, W * ss), bool)
    for t in tris:
        p = np.array(t, float) * ss
        x0, x1 = max(0, int(p[:, 0].min())), min(W * ss - 1, int(p[:, 0].max()) + 1)
        y0, y1 = max(0, int(p[:, 1].min())), min(H * ss - 1, int(p[:, 1].max()) + 1)
        d = (p[1, 0] - p[0, 0]) * (p[2, 1] - p[0, 1]) - (p[2, 0] - p[0, 0]) * (p[1, 1] - p[0, 1])
        if x1 <= x0 or y1 <= y0 or abs(d) < 1e-9:
            continue
        gx, gy = np.meshgrid(np.arange(x0, x1 + 1) + 0.5, np.arange(y0, y1 + 1) + 0.5)
        u = ((gx - p[0, 0]) * (p[2, 1] - p[0, 1]) - (p[2, 0] - p[0, 0]) * (gy - p[0, 1])) / d
        v = ((p[1, 0] - p[0, 0]) * (gy - p[0, 1]) - (gx - p[0, 0]) * (p[1, 1] - p[0, 1])) / d
        m[y0:y1 + 1, x0:x1 + 1] |= (u >= 0) & (v >= 0) & (u + v <= 1)
    return m.reshape(H, ss, W, ss).mean((1, 3))


def text_mask(shape, body, cx, cy, width, height=None, font_path=FONT_SANS):
    vs, ts = text_mesh(body, font_path=font_path, res=4, extrude=0.0)
    lo, hi = vs.min(0), vs.max(0)
    k = width / max(hi[0] - lo[0], 1e-5)
    if height:
        k = min(k, height / max(hi[1] - lo[1], 1e-5))
    P = np.c_[cx + (vs[:, 0] - (lo[0] + hi[0]) * 0.5) * k, cy - (vs[:, 1] - (lo[1] + hi[1]) * 0.5) * k]
    return raster(shape, [P[list(t)] for t in ts], ss=2)


def disc(shape, cx, cy, r, r_in=0.0):
    y, x = np.mgrid[0:shape[0], 0:shape[1]] + 0.5
    d = np.hypot(x - cx, y - cy)
    return np.clip(r - d + 0.5, 0.0, 1.0) * np.clip(d - r_in + 0.5, 0.0, 1.0)


def over(img, mask, col):
    img[:] = img * (1.0 - mask[..., None]) + (np.array(col, float) / 255.0) * mask[..., None]


def tex_stucco():
    """2048x2048 sandy-cream 1927 Mediterranean hand-troweled stucco with subtle rain streaks."""
    n = TEX_SIZE
    fine = up(spectral(512, 0.65, 32, seed=101), n)
    grit = spectral(n, 0.35, 160, seed=102)
    trowel = up(spectral(512, 1.75, 2, 36, seed=103), n)
    streak_1d = np.convolve(NP.random(512), np.ones(11) / 11.0, "same")
    streak = up(np.tile(streak_1d[None], (512, 1)) * 0.55 + spectral(512, 1.4, 2, 24, seed=104) * 0.45, n)
    dirt = np.clip((streak - 0.56) * 2.8, 0.0, 1.0)
    a = 0.90 + 0.07 * (trowel - 0.5) + 0.06 * (fine - 0.5) + 0.05 * (grit - 0.5) - 0.08 * dirt
    rgb = np.dstack([a * 1.0, a * 0.975, a * 0.92])
    h = trowel * 0.45 + fine * 0.40 + grit * 0.30
    return rgb, normal_from(h, 3.0), orm(0.89 - 0.07 * trowel + 0.05 * dirt, 0.0, 1.0 - 0.08 * dirt)


def tex_spanish_tile():
    """2048x2048 Spanish red-brown clay barrel-tile courses with rich kiln & PNW weathering."""
    n = TEX_SIZE
    y, x = np.mgrid[0:n, 0:n]
    cols, rows = 14, 7
    cw, rh = n / cols, n / rows
    ci = (x / cw).astype(int) % cols
    ri = (y / rh).astype(int) % rows
    tx = (x % cw) / cw          # 0..1 across one barrel arch
    ty = (y % rh) / rh          # 0..1 down one course overlap
    arch = np.sin(tx * math.pi) ** 0.78
    lap_step = np.clip((ty - 0.88) / 0.12, 0.0, 1.0)
    valley = np.clip(1.0 - np.abs(tx - 0.0) * 9.0, 0.0, 1.0) + np.clip(1.0 - np.abs(tx - 1.0) * 9.0, 0.0, 1.0)
    valley = np.clip(valley, 0.0, 1.0)

    rng_t = np.random.default_rng(205)
    tone = rng_t.uniform(0.76, 1.18, (rows, cols))[ri, ci]
    hue = rng_t.uniform(-0.08, 0.09, (rows, cols))[ri, ci]
    weath = up(spectral(512, 1.5, 2, 48, seed=206), n)
    moss = np.clip((weath - 0.62) * 3.2, 0.0, 1.0) * (0.35 + 0.65 * valley)

    shade = (0.58 + 0.42 * arch) * (1.0 - 0.38 * lap_step) * (1.0 - 0.28 * valley) * tone
    r = np.clip((0.64 + hue) * shade + 0.05 * (weath - 0.5), 0.06, 0.96)
    g = np.clip((0.30 + hue * 0.45) * shade + 0.04 * (weath - 0.5), 0.04, 0.85)
    b = np.clip((0.21 + hue * 0.25) * shade, 0.03, 0.75)
    rgb = np.dstack([r, g, b])
    rgb = rgb * (1.0 - 0.45 * moss[..., None]) + np.array([0.16, 0.19, 0.12]) * (0.45 * moss[..., None])
    rgb[2:6, 2:40] = 0.86

    h = arch * 0.85 - lap_step * 0.45 - valley * 0.25 + weath * 0.15
    rough = 0.62 + 0.20 * valley + 0.14 * moss + 0.10 * (weath - 0.5)
    return rgb, normal_from(h, 4.2), orm(rough, 0.0, 1.0 - 0.30 * valley - 0.22 * lap_step)


def tex_terracotta_trim():
    """2048x2048 atlas: upper terracotta wood doors/trim; lower-left Moorish arch tympanum; lower-right ceramic medallion."""
    n = TEX_SIZE
    h = n // 2
    rgb = np.zeros((n, n, 3), float)
    ht = np.zeros((n, n), float)
    rgh = np.full((n, n), 0.58, float)

    # Upper half: rich terracotta painted wood grain with subtle door stile bevels
    grain = up(spectral(512, 1.4, 2, 60, seed=301), n)[:h]
    streak = up(np.tile(spectral(512, 0.7, 16, seed=302)[:1], (512, 1)), n)[:h]
    g = 0.88 + 0.12 * (grain - 0.5) + 0.10 * (streak - 0.5)
    rgb[:h] = np.dstack([0.66 * g, 0.31 * g, 0.19 * g])
    # Raised door panel framing in left half of upper band
    y_u, x_u = np.mgrid[0:h, 0:h]
    border = (
        (np.abs(x_u - 70) < 16) | (np.abs(x_u - (h - 70)) < 16)
        | (np.abs(y_u - 70) < 16) | (np.abs(y_u - (h - 70)) < 16)
        | (np.abs(x_u - h // 2) < 12)
    )
    rgb[:h, :h] *= np.where(border[..., None], 0.78, 1.0)
    ht[:h] = grain * 0.35 + streak * 0.25
    ht[:h, :h] -= border * 0.45

    # Lower-left quadrant: Moorish arch tympanum (warm sandy stucco + terracotta arch outline + turquoise arabesque!)
    st = up(spectral(512, 1.5, 4, 48, seed=303), h)
    q_ll = np.dstack([0.85 * (0.94 + 0.10 * (st - 0.5)), 0.79 * (0.94 + 0.10 * (st - 0.5)), 0.67 * (0.94 + 0.10 * (st - 0.5))])
    yy, xx = np.mgrid[0:h, 0:h]
    # Center of semicircle near bottom middle of quadrant
    cx, cy = h * 0.50, h * 0.88
    rad = np.hypot(xx - cx, yy - cy)
    # Terracotta outer & inner arch trim rings
    ring_out = np.clip(1.0 - np.abs(rad - h * 0.455) / 8.0, 0.0, 1.0) * (yy <= cy + 6)
    base_line = (np.abs(yy - cy) < 8) & (np.abs(xx - cx) <= h * 0.46)
    over(q_ll, np.maximum(ring_out, base_line.astype(float)), (148, 72, 46))

    # Turquoise Moorish botanical / fleur-de-lis arabesque medallion (directly matching bldg_1S1E01DA-12300-B1.jpg!)
    ux, uy = (xx - cx) / (h * 0.18), (cy - yy) / (h * 0.18)  # uy up from baseline
    # Central Moorish ogee/teardrop bulb + flanking curls + crown petals
    d_body = np.hypot(ux * 1.15, (uy - 1.15) * 0.85)
    body = np.clip(1.0 - np.abs(d_body - 0.58) / 0.14, 0.0, 1.0) * (uy > 0.60)
    core = np.clip(0.32 - np.hypot(ux * 1.2, (uy - 1.22) * 0.9), 0.0, 1.0) / 0.12
    # Flanking S-scroll curls left and right
    scroll_l = np.clip(1.0 - np.abs(np.hypot((ux + 0.68), (uy - 0.82)) - 0.32) / 0.11, 0.0, 1.0) * (uy > 0.45)
    scroll_r = np.clip(1.0 - np.abs(np.hypot((ux - 0.68), (uy - 0.82)) - 0.32) / 0.11, 0.0, 1.0) * (uy > 0.45)
    # 3 top lotus petals
    petal_c = np.clip(0.28 - np.hypot(ux * 1.6, (uy - 2.02) * 0.72), 0.0, 1.0) * 6.0
    petal_l = np.clip(0.24 - np.hypot((ux + 0.42) * 1.3, (uy - 1.85) * 0.85), 0.0, 1.0) * 6.0
    petal_r = np.clip(0.24 - np.hypot((ux - 0.42) * 1.3, (uy - 1.85) * 0.85), 0.0, 1.0) * 6.0
    med = np.clip(np.maximum.reduce([body, core, scroll_l, scroll_r, petal_c, petal_l, petal_r]), 0.0, 1.0)
    over(q_ll, med, (108, 146, 138))
    rgb[h:, :h] = q_ll
    ht[h:, :h] = st * 0.35 + ring_out * 0.45 + med * 0.25
    rgh[h:, :h] = 0.84 - 0.35 * med

    # Lower-right quadrant: Sculpted Moorish 8-pointed star ceramic tile medallion (terracotta + turquoise + cobalt + gold)
    q_lr = np.full((h, h, 3), (0.60, 0.30, 0.19), float)
    dx, dy = (xx - h * 0.5) / (h * 0.46), (yy - h * 0.5) / (h * 0.46)
    rr = np.hypot(dx, dy)
    ang = np.arctan2(dy, dx)
    star = np.cos(8.0 * ang) * 0.14
    outer_ring = np.clip(1.0 - np.abs(rr - 0.88) / 0.07, 0.0, 1.0)
    mid_field = np.clip((0.82 - rr) * 20.0, 0.0, 1.0)
    star_mask = np.clip((0.60 + star - rr) * 18.0, 0.0, 1.0)
    inner_star = np.clip((0.32 - star * 0.6 - rr) * 18.0, 0.0, 1.0)
    center_gem = np.clip((0.14 - rr) * 25.0, 0.0, 1.0)
    over(q_lr, mid_field, (226, 208, 174))
    over(q_lr, star_mask, (48, 128, 124))
    over(q_lr, inner_star, (34, 62, 114))
    over(q_lr, center_gem, (218, 174, 78))
    over(q_lr, outer_ring, (164, 82, 48))
    rgb[h:, h:] = q_lr * (0.94 + 0.12 * (st[..., None] - 0.5))
    ht[h:, h:] = outer_ring * 0.6 + star_mask * 0.35 + center_gem * 0.5 + st * 0.2
    rgh[h:, h:] = 0.28 + 0.32 * (1.0 - mid_field)
    rgb[2:6, 2:40] = 0.88

    return rgb, normal_from(ht, 2.8), orm(rgh, 0.0)


def tex_pub_interior():
    """2048x2048 warm amber glowing Bagdad Pub & Backstage Bar windows, upper Moorish glass, crimson theater lobby."""
    n = TEX_SIZE
    h = n // 2
    rgb = np.zeros((n, n, 3), float)
    em = np.zeros((n, n, 3), float)
    rgh = np.full((n, n), 0.11, float)

    # --- Upper half: Deep warm amber Bagdad Pub interior (bar, bottle shelves, glowing pendant globes, wood booths)
    gy = np.linspace(0.0, 1.0, h)[:, None]
    gx = np.linspace(0.0, 1.0, n)[None, :]
    pub = np.zeros((h, n, 3), float)
    # Warm mahogany/amber wood paneled walls & tin ceiling gradient
    pub[:] = np.array([0.46, 0.26, 0.11]) * (0.65 + 0.55 * (1.0 - gy[..., None]))
    ceil_h = int(h * 0.26)
    pub[:ceil_h] = np.array([0.34, 0.21, 0.11]) * (0.75 + 0.35 * np.sin(gx * 24.0 * math.pi)[..., None] * 0.15)
    # Back bar shelving & amber backlit liquor bottles
    for row_f in (0.34, 0.44, 0.54):
        ry = int(h * row_f)
        pub[ry:ry + 10, :] = (0.16, 0.08, 0.04)
        for bx in range(40, n - 40, 28):
            bh = int(NP.integers(32, 58))
            col = [(0.86, 0.54, 0.16), (0.74, 0.32, 0.12), (0.42, 0.64, 0.26), (0.94, 0.72, 0.28)][bx % 4]
            pub[max(0, ry - bh):ry, bx:bx + 14] = col
    # Mahogany bar counter & booths silhouette along lower third
    bar_y = int(h * 0.64)
    pub[bar_y:bar_y + 24, :] = (0.28, 0.14, 0.07)
    pub[bar_y + 24:, :] = (0.14, 0.07, 0.04)
    for bx in range(110, n - 90, 240):
        # Wooden booth dividers & seated pub silhouettes
        pub[int(h * 0.58):, bx - 16:bx + 16] = (0.11, 0.055, 0.03)
        pub[int(h * 0.68):int(h * 0.88), bx + 45:bx + 110] = (0.09, 0.05, 0.035)
    # Glowing amber/gold Victorian pub pendant globe lamps!
    yy, xx = np.mgrid[0:h, 0:n]
    glow_acc = np.zeros((h, n), float)
    for i in range(7):
        lx = (i + 0.5) * (n / 7.0)
        ly = h * (0.25 if i % 2 == 0 else 0.31)
        pub[:int(ly), int(lx) - 3:int(lx) + 3] = (0.08, 0.06, 0.05)  # brass drop cord
        d = np.hypot(xx - lx, yy - ly)
        halo = np.exp(-(d / 115.0) ** 1.7)
        core = np.clip(1.0 - d / 34.0, 0.0, 1.0)
        glow_acc += halo * 0.65 + core * 1.4
    pub = np.clip(pub + np.dstack([glow_acc * 1.0, glow_acc * 0.72, glow_acc * 0.32]), 0.0, 1.0)
    # Soft exterior glass sky/tree reflection blended lightly over interior
    sky_r = up(spectral(256, 1.7, 1, 18, seed=401), n)[:h]
    refl = np.array([0.42, 0.52, 0.62]) * (1.0 - gy[..., None] * 0.6) * (0.7 + 0.5 * sky_r[..., None])
    rgb[:h] = np.clip(pub * 0.78 + refl * 0.22, 0.0, 1.0)
    em[:h] = np.clip(pub * np.array([1.0, 0.76, 0.42]) * 0.92, 0.0, 1.0)

    # --- Lower-left: Upper-story Moorish arched & casement glass (deep Portland sky reflection + warm interior curtains)
    t = np.linspace(0.0, 1.0, h)[:, None]
    cl = up(spectral(256, 1.8, 1, 16, seed=402), h)
    sky_u = np.array([0.22, 0.31, 0.42]) * (1.0 - 0.3 * t[..., None]) + np.clip((cl - 0.48) * 2.5, 0.0, 1.0)[..., None] * np.array([0.36, 0.34, 0.32])
    warm_lamp = np.exp(-(((np.mgrid[0:h, 0:h][1] - h * 0.5) / (h * 0.32)) ** 2 + ((np.mgrid[0:h, 0:h][0] - h * 0.68) / (h * 0.30)) ** 2))
    rgb[h:, :h] = np.clip(sky_u * 0.72 + warm_lamp[..., None] * np.array([0.55, 0.36, 0.16]), 0.0, 1.0)
    em[h:, :h] = np.clip(warm_lamp[..., None] * np.array([0.65, 0.42, 0.16]), 0.0, 1.0)

    # --- Lower-right: Rich Art-Deco / Moorish Crimson & Gold Theater Lobby behind double entry doors
    lob = np.zeros((h, h, 3), float)
    lob[:] = np.array([0.38, 0.10, 0.09]) * (0.6 + 0.5 * (1.0 - t[..., None]))
    # Velvet curtains flanking sides & golden chandelier halo in center
    curt = np.clip(1.0 - np.abs(np.linspace(-1, 1, h))[None, :] * 1.4, 0.0, 1.0)
    yy_l, xx_l = np.mgrid[0:h, 0:h]
    chand = np.exp(-(((xx_l - h * 0.5) / (h * 0.28)) ** 2 + ((yy_l - h * 0.26) / (h * 0.22)) ** 2))
    lob += chand[..., None] * np.array([1.0, 0.78, 0.36]) * 0.95
    lob *= (0.45 + 0.55 * curt[..., None])
    rgb[h:, h:] = np.clip(lob * 0.82 + np.array([0.14, 0.18, 0.22]) * 0.18, 0.0, 1.0)
    em[h:, h:] = np.clip(lob * 0.95, 0.0, 1.0)

    nrm = normal_from(up(spectral(256, 1.8, 2, 16, seed=403), n) * 0.15, 0.6)
    return rgb, nrm, orm(rgh, 0.05), em


def tex_awning_terrazzo():
    """2048x2048 atlas: upper black-and-white striped woven canvas awning; lower 1927 geometric terrazzo floor."""
    n = TEX_SIZE
    h = n // 2
    rgb = np.zeros((n, n, 3), float)
    ht = np.zeros((n, n), float)
    rgh = np.full((n, n), 0.78, float)

    # Upper half: crisp black-and-white striped fabric awning (matching bldg_1S1E01DA-12300-B1.jpg ratio!)
    y_a, x_a = np.mgrid[0:h, 0:n]
    period = 128
    px = x_a % period
    # Wide deep charcoal-black stripe (~76%) + crisp narrow off-white pinstripe (~24%)
    is_white = (px >= 12) & (px < 42)
    weave = (np.sin(x_a * 0.9) * np.sin(y_a * 0.9)) * 0.04 + (up(spectral(512, 1.2, 12, seed=501), n)[:h] - 0.5) * 0.08
    sun_fade = 1.0 - 0.10 * (y_a / h)
    blk = np.array([0.075, 0.080, 0.088])
    wht = np.array([0.89, 0.87, 0.82])
    awn = np.where(is_white[..., None], wht, blk) * sun_fade[..., None] + weave[..., None]
    rgb[:h] = np.clip(awn, 0.02, 0.96)
    ht[:h] = weave * 2.5 + np.where(is_white, 0.06, 0.0)
    rgh[:h] = 0.86

    # Lower half: Historic 1927 Terrazzo Floor (warm cream matrix, marble aggregate chips, brass geometric border!)
    y_t, x_t = np.mgrid[0:h, 0:n]
    base = up(spectral(512, 1.6, 2, 40, seed=502), n)[h:]
    ter = np.dstack([0.82 + 0.07 * (base - 0.5), 0.77 + 0.07 * (base - 0.5), 0.66 + 0.06 * (base - 0.5)])
    # Scatter marble/terracotta/turquoise/charcoal terrazzo aggregate chips
    chip_cols = [(0.58, 0.28, 0.18), (0.24, 0.44, 0.42), (0.16, 0.16, 0.18), (0.92, 0.88, 0.78), (0.72, 0.54, 0.30)]
    rng_c = np.random.default_rng(503)
    for _ in range(9000):
        cx, cy = int(rng_c.integers(0, n)), int(rng_c.integers(0, h))
        rx, ry = int(rng_c.integers(2, 7)), int(rng_c.integers(2, 7))
        c = chip_cols[int(rng_c.integers(0, len(chip_cols)))]
        ter[max(0, cy - ry):min(h, cy + ry), max(0, cx - rx):min(n, cx + rx)] = c
    # Geometric Moorish border bands & brass divider strips
    b_out = (x_t < 110) | (x_t > n - 110) | (y_t < 90) | (y_t > h - 90)
    b_in = (x_t >= 110) & (x_t <= n - 110) & (y_t >= 90) & (y_t <= h - 90) & ((x_t < 155) | (x_t > n - 155) | (y_t < 135) | (y_t > h - 135))
    brass_line = (
        (np.abs(x_t - 110) < 6) | (np.abs(x_t - (n - 110)) < 6) | (np.abs(y_t - 90) < 6) | (np.abs(y_t - (h - 90)) < 6)
        | (np.abs(x_t - 155) < 5) | (np.abs(x_t - (n - 155)) < 5) | (np.abs(y_t - 135) < 5) | (np.abs(y_t - (h - 135)) < 5)
    )
    # Center diamond star inlay
    dx, dy = (x_t - n * 0.5) / (n * 0.14), (y_t - h * 0.5) / (h * 0.24)
    diamond = (np.abs(dx) + np.abs(dy)) < 1.0
    diamond_ring = np.abs((np.abs(dx) + np.abs(dy)) - 1.0) < 0.06
    ter = np.where(b_out[..., None], ter * 0.45 + np.array([0.28, 0.12, 0.08]), ter)
    ter = np.where(b_in[..., None], ter * 0.50 + np.array([0.14, 0.30, 0.29]), ter)
    ter = np.where(diamond[..., None], ter * 0.55 + np.array([0.42, 0.18, 0.10]), ter)
    ter = np.where((brass_line | diamond_ring)[..., None], np.array([0.82, 0.66, 0.30]), ter)
    rgb[h:] = np.clip(ter, 0.02, 0.98)
    ht[h:] = base * 0.15 + (brass_line | diamond_ring) * 0.12
    rgh[h:] = np.where(brass_line | diamond_ring, 0.22, 0.30)

    metal_map = np.zeros((n, n), float)
    metal_map[h:] = (brass_line | diamond_ring) * 0.85
    return rgb, normal_from(ht, 2.0), orm(rgh, metal_map)


def tex_metal():
    """2048x2048 brushed architectural metal (brass, wrought iron, patinated copper, painted steel via vertex tint)."""
    n = TEX_SIZE
    streak = up(np.tile(spectral(512, 0.65, 10, seed=601)[:1], (512, 1)), n)
    patina = up(spectral(512, 1.6, 2, 36, seed=602), n)
    a = 0.88 + 0.10 * (streak - 0.5) + 0.08 * (patina - 0.5)
    rgb = np.dstack([a, a, a])
    return rgb, normal_from(streak * 0.4 + patina * 0.3, 1.6), orm(0.36 + 0.18 * (patina - 0.5), 0.72)


def tex_mural_ghost():
    """2048x2048 historic weathered 'McMENAMINS BAGDAD' painted brick/stucco ghost-sign mural for the 20.1m fly-tower."""
    n = TEX_SIZE
    S = (n, n)
    # Aged cream-buff painted brick/stucco courses
    y, x = np.mgrid[0:n, 0:n]
    bh, bw = 42, 118
    row = y // bh
    xs = (x + (row % 2) * (bw // 2)) % n
    mortar = (y % bh < 4) | (xs % bw < 4)
    st = up(spectral(512, 1.5, 2, 48, seed=701), n)
    peel = up(spectral(512, 1.6, 3, 60, seed=702), n)
    bg = np.dstack([0.85 + 0.08 * (st - 0.5), 0.78 + 0.08 * (st - 0.5), 0.65 + 0.07 * (st - 0.5)])
    bg = np.where(mortar[..., None], bg * 0.84, bg)

    # Faded burgundy & gold Moorish ornamental arch border frame + vintage lettering
    paint = bg.copy()
    frame_outer = (
        (x > 90) & (x < n - 90) & (y > 120) & (y < n - 120)
        & ((x < 138) | (x > n - 138) | (y < 168) | (y > n - 168))
    )
    frame_inner = (
        (x > 165) & (x < n - 165) & (y > 195) & (y < n - 195)
        & ((x < 185) | (x > n - 185) | (y < 215) | (y > n - 215))
    )
    over(paint, frame_outer.astype(float), (118, 42, 36))
    over(paint, frame_inner.astype(float), (168, 130, 62))

    # Crisp historic typography
    m_mcm = text_mask(S, "McMENAMINS", n * 0.5, n * 0.30, n * 0.70, n * 0.14, FONT_SERIF)
    m_bag = text_mask(S, "BAGDAD", n * 0.5, n * 0.53, n * 0.76, n * 0.25, FONT_SANS)
    m_sub = text_mask(S, "THEATER  &  PUB", n * 0.5, n * 0.73, n * 0.60, n * 0.09, FONT_SERIF)
    m_est = text_mask(S, "EST.  1927  •  HAWTHORNE", n * 0.5, n * 0.84, n * 0.56, n * 0.06, FONT_SANS)

    # Drop shadow offset slightly for vintage hand-painted sign depth
    over(paint, np.roll(np.roll(m_bag, 10, 0), 10, 1), (56, 36, 28))
    over(paint, m_mcm, (124, 40, 34))
    over(paint, m_bag, (132, 34, 30))
    over(paint, m_sub, (52, 86, 82))
    over(paint, m_est, (112, 78, 42))

    # Authentic PNW ghost-sign weathering fade (lets underlying stucco show through organically)
    fade = np.clip(0.68 + 0.36 * (peel - 0.5), 0.34, 0.90)
    rgb = bg * (1.0 - fade[..., None]) + paint * fade[..., None]
    ht = st * 0.45 - mortar * 0.50
    return np.clip(rgb, 0.04, 0.96), normal_from(ht, 2.4), orm(0.88 - 0.06 * st, 0.0)


def tex_marquee_emissive():
    """2048x2048 illuminated Bagdad marquee readerboards, neon swatches, and 4 glowing vintage movie posters."""
    n = TEX_SIZE
    rgb = np.full((n, n, 3), 0.06, float)
    em = np.zeros((n, n, 3), float)
    rgh = np.full((n, n), 0.24, float)

    # Top emissive swatches strip (v = 0.93 .. 1.0 -> y = 0 .. 0.07*n)
    sw_cols = {
        "warm_bulb": (255, 224, 152),
        "neon_gold": (255, 198, 72),
        "neon_red": (248, 56, 44),
        "neon_teal": (68, 224, 212),
        "neon_cream": (255, 244, 214),
        "exit_red": (242, 34, 28),
        "lantern": (255, 186, 92),
        "off": (46, 44, 42),
    }
    sw_h = int(n * 0.075)
    for i, k in enumerate(SW_NAMES):
        x0, x1 = int(i * n / 8), int((i + 1) * n / 8)
        col = np.array(sw_cols[k], float) / 255.0
        rgb[:sw_h, x0:x1] = col
        em[:sw_h, x0:x1] = 0.0 if k == "off" else col

    def draw_panel(r, bg_col, draw_fn, em_scale=0.95):
        x0, x1 = int(r[0] * n), int(r[2] * n)
        y0, y1 = int((1.0 - r[3]) * n), int((1.0 - r[1]) * n)
        shp = (y1 - y0, x1 - x0)
        p = np.ones(shp + (3,), float) * (np.array(bg_col, float) / 255.0)
        # Subtle warm backlight falloff toward edges + horizontal marquee letter tracks
        yy, xx = np.mgrid[0:shp[0], 0:shp[1]]
        vig = 1.0 - 0.14 * (((xx / shp[1] - 0.5) * 2.0) ** 2 + ((yy / shp[0] - 0.5) * 2.0) ** 2) * 0.5
        p *= vig[..., None]
        draw_fn(p, shp)
        rgb[y0:y1, x0:x1] = np.clip(p, 0.0, 1.0)
        em[y0:y1, x0:x1] = np.clip(p * em_scale, 0.0, 1.0)

    def add_tracks(p, shp, ys):
        for yf in ys:
            yi = int(shp[0] * yf)
            p[max(0, yi - 2):min(shp[0], yi + 2), 18:-18] *= 0.62

    # --- Main Front Marquee Readerboard
    def front_board(p, s):
        H, W = s
        # Burgundy border pinstripe
        p[:14, :] = (0.48, 0.10, 0.10); p[-14:, :] = (0.48, 0.10, 0.10)
        p[:, :14] = (0.48, 0.10, 0.10); p[:, -14:] = (0.48, 0.10, 0.10)
        add_tracks(p, s, (0.36, 0.66))
        over(p, text_mask(s, "McMENAMINS BAGDAD THEATER", W * 0.5, H * 0.23, W * 0.90, H * 0.24, FONT_SANS), (168, 22, 24))
        over(p, text_mask(s, "NOW SHOWING • PUB & BACKSTAGE BAR", W * 0.5, H * 0.52, W * 0.90, H * 0.19, FONT_SANS), (24, 22, 22))
        over(p, text_mask(s, "3702 SE HAWTHORNE BLVD  •  EST. 1927", W * 0.5, H * 0.80, W * 0.80, H * 0.15, FONT_SANS), (36, 78, 76))

    draw_panel(EM_FRONT, (254, 242, 212), front_board, em_scale=1.0)

    # --- Side Angled Marquee Readerboards
    def side_board(title, line2, line3):
        def _fn(p, s):
            H, W = s
            p[:12, :] = (0.48, 0.10, 0.10); p[-12:, :] = (0.48, 0.10, 0.10)
            p[:, :12] = (0.48, 0.10, 0.10); p[:, -12:] = (0.48, 0.10, 0.10)
            add_tracks(p, s, (0.38, 0.68))
            over(p, text_mask(s, title, W * 0.5, H * 0.24, W * 0.86, H * 0.24, FONT_SANS), (168, 22, 24))
            over(p, text_mask(s, line2, W * 0.5, H * 0.53, W * 0.86, H * 0.20, FONT_SANS), (24, 22, 22))
            over(p, text_mask(s, line3, W * 0.5, H * 0.80, W * 0.82, H * 0.16, FONT_SANS), (36, 78, 76))
        return _fn

    draw_panel(EM_SIDE_L, (254, 242, 212), side_board("BAGDAD THEATER", "MOVIES • ALES • SPIRITS", "BACKSTAGE BAR UPSTAIRS"), em_scale=0.98)
    draw_panel(EM_SIDE_R, (254, 242, 212), side_board("BAGDAD PUB", "CRAFT BREWS & PIZZA", "HISTORIC 1927 CINEMA"), em_scale=0.98)

    # --- 4 Backlit Vintage Movie Poster Display Cases
    poster_specs = [
        ((30, 48, 74), (236, 178, 66), "BAGDAD", "CINEMA", "7:00 PM"),
        ((108, 34, 32), (246, 222, 162), "BACKSTAGE", "BAR", "OPEN DAILY"),
        ((28, 76, 72), (244, 198, 92), "RUBY ALE", "BREWS", "ON TAP"),
        ((66, 38, 78), (244, 174, 112), "HAWTHORNE", "NIGHTS", "LIVE STAGE"),
    ]
    for reg, (bgc, acc, t1, t2, t3) in zip(EM_POSTERS, poster_specs):
        def _pfn(p, s, _bg=bgc, _ac=acc, _t1=t1, _t2=t2, _t3=t3):
            H, W = s
            # Cream mat border + art-deco sunburst disc
            p[:18, :] = (0.94, 0.90, 0.80); p[-18:, :] = (0.94, 0.90, 0.80)
            p[:, :18] = (0.94, 0.90, 0.80); p[:, -18:] = (0.94, 0.90, 0.80)
            over(p, disc(s, W * 0.5, H * 0.48, min(W, H) * 0.30, min(W, H) * 0.23), _ac)
            over(p, disc(s, W * 0.5, H * 0.48, min(W, H) * 0.17), (248, 234, 198))
            over(p, text_mask(s, _t1, W * 0.5, H * 0.18, W * 0.82, H * 0.14, FONT_SANS), _ac)
            over(p, text_mask(s, _t2, W * 0.5, H * 0.77, W * 0.78, H * 0.12, FONT_SERIF), (250, 244, 228))
            over(p, text_mask(s, _t3, W * 0.5, H * 0.89, W * 0.64, H * 0.08, FONT_SANS), _ac)
        draw_panel(reg, bgc, _pfn, em_scale=0.88)

    nrm = normal_from(np.zeros((n, n), float), 1.0)
    return rgb, nrm, orm(rgh, 0.0), em


def tex_foliage():
    """2048x2048 rich dark Italian cypress evergreen foliage texture."""
    n = TEX_SIZE
    fine = spectral(n, 0.55, 40, seed=801)
    tuft = up(spectral(512, 1.35, 6, 90, seed=802), n)
    v_str = up(np.tile(spectral(512, 0.8, 12, seed=803)[:1], (512, 1)), n)
    k = 0.55 + 0.50 * tuft + 0.30 * (fine - 0.5) + 0.16 * (v_str - 0.5)
    rgb = np.dstack([
        np.clip(0.11 * k + 0.03 * tuft, 0.02, 0.42),
        np.clip(0.24 * k + 0.07 * tuft, 0.05, 0.62),
        np.clip(0.10 * k + 0.02 * fine, 0.02, 0.36),
    ])
    # Small unused sunlit calibration strip in corner for non-black GLB PNG sanity check
    rgb[2:8, 2:44] = (0.85, 0.88, 0.82)
    return rgb, normal_from(tuft * 0.6 + fine * 0.5, 3.8), orm(0.84 - 0.10 * tuft, 0.0)


def load_img(name, arr, noncolor=False):
    """Blender 5.3 reliable pipeline: write PNG to disk -> reload -> set colorspace -> pack."""
    p = TMP / f"v16_bagdad_{name}.png"
    write_png(p, arr)
    im = bpy.data.images.load(str(p))
    im.name = name
    if noncolor:
        im.colorspace_settings.name = "Non-Color"
    im.pack()
    return im


def make_materials():
    spec = {
        "Bagdad_Stucco": tex_stucco,
        "Bagdad_SpanishTile": tex_spanish_tile,
        "Bagdad_TerracottaTrim": tex_terracotta_trim,
        "Bagdad_PubInterior": tex_pub_interior,
        "Bagdad_AwningTerrazzo": tex_awning_terrazzo,
        "Bagdad_Metal": tex_metal,
        "Bagdad_MuralGhost": tex_mural_ghost,
        "Bagdad_MarqueeEmissive": tex_marquee_emissive,
        "Bagdad_Foliage": tex_foliage,
        "Bagdad_GlassClear": None,
    }
    mats = {}
    for name, fn in spec.items():
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        nt = m.node_tree
        bs = nt.nodes["Principled BSDF"]
        L = nt.links.new
        vc = nt.nodes.new("ShaderNodeVertexColor")
        vc.layer_name = "Color"
        if fn is None:
            L(vc.outputs["Color"], bs.inputs["Base Color"])
            L(vc.outputs["Alpha"], bs.inputs["Alpha"])
            bs.inputs["Roughness"].default_value = 0.07
            bs.inputs["Metallic"].default_value = 0.05
            mats[name] = m
            continue

        t = fn()
        def img_node(im):
            nd = nt.nodes.new("ShaderNodeTexImage")
            nd.image = im
            return nd

        alb = img_node(load_img(name + "_albedo", t[0], False))
        mx = nt.nodes.new("ShaderNodeMix")
        mx.data_type = "RGBA"
        mx.blend_type = "MULTIPLY"
        mx.inputs[0].default_value = 1.0
        L(alb.outputs["Color"], mx.inputs[6])
        L(vc.outputs["Color"], mx.inputs[7])
        L(mx.outputs[2], bs.inputs["Base Color"])

        if t[1] is not None:
            nm = nt.nodes.new("ShaderNodeNormalMap")
            L(img_node(load_img(name + "_normal", t[1], True)).outputs["Color"], nm.inputs["Color"])
            L(nm.outputs["Normal"], bs.inputs["Normal"])

        sep = nt.nodes.new("ShaderNodeSeparateColor")
        L(img_node(load_img(name + "_orm", t[2], True)).outputs["Color"], sep.inputs[0])
        L(sep.outputs[1], bs.inputs["Roughness"])
        L(sep.outputs[2], bs.inputs["Metallic"])

        if len(t) > 3 and t[3] is not None:
            L(img_node(load_img(name + "_emission", t[3], False)).outputs["Color"], bs.inputs["Emission Color"])
            bs.inputs["Emission Strength"].default_value = 1.15 if name == "Bagdad_MarqueeEmissive" else 0.95

        mats[name] = m
        print(f"  material {name}", flush=True)
    return mats


# =============================================================================
# ARCHITECTURAL COMPONENTS (1927 MOORISH REVIVAL)
# =============================================================================
def moorish_arcade_cornice(w, u0, u1, v_bot, v_top, d_wall=0.0, pitch=0.76):
    """3D Moorish scalloped blind-arcade frieze (corbel table) matched to bldg_1S1E01DA-12300-B1.jpg."""
    span = u1 - u0
    n = max(2, round(span / pitch))
    step = span / n
    arch_r = step * 0.36
    v_spring = v_top - 0.16 - arch_r
    # Continuous recessed blind-arcade back panel + top lintel band
    w.q("Bagdad_Stucco", u0, u1, v_bot, v_top, d_wall + 0.01, mul(STUCCO_WARM, 0.88))
    w.b("Bagdad_Stucco", u0, u1, v_top - 0.14, v_top + 0.04, d_wall, d_wall + 0.15, STUCCO, ends=True, top=True, bottom=True)
    # Projecting sculpted corbel piers between blind arches
    pw = min(0.11, step * 0.16)
    for i in range(n + 1):
        uc = u0 + i * step
        w.b("Bagdad_Stucco", uc - pw, uc + pw, v_bot, v_top - 0.14, d_wall + 0.01, d_wall + 0.12, STUCCO, ends=True, top=False, bottom=True)
    # Projecting 3-facet scalloped arch spandrel hoods bridging each pair of corbels
    for i in range(n):
        ua, ub = u0 + i * step + pw, u0 + (i + 1) * step - pw
        a1 = ua + (ub - ua) * 0.28
        a2 = ua + (ub - ua) * 0.72
        v_arc_top = v_spring + arch_r
        quad("Bagdad_Stucco", [w.p(ua, v_spring, d_wall + 0.12), w.p(a1, v_arc_top, d_wall + 0.12), w.p(a1, v_top - 0.14, d_wall + 0.12), w.p(ua, v_top - 0.14, d_wall + 0.12)], STUCCO)
        quad("Bagdad_Stucco", [w.p(a1, v_arc_top, d_wall + 0.12), w.p(a2, v_arc_top, d_wall + 0.12), w.p(a2, v_top - 0.14, d_wall + 0.12), w.p(a1, v_top - 0.14, d_wall + 0.12)], STUCCO)
        quad("Bagdad_Stucco", [w.p(a2, v_arc_top, d_wall + 0.12), w.p(ub, v_spring, d_wall + 0.12), w.p(ub, v_top - 0.14, d_wall + 0.12), w.p(a2, v_top - 0.14, d_wall + 0.12)], STUCCO)


def barrel_tile_eave(w, u0, u1, v_eave, v_ridge, out=0.82, back=-1.35, tile_pitch=0.46, gutter=True, rafters=True, end_caps=True):
    """Overhanging Spanish red-brown barrel-tile roof eave with 3D scalloped edge tiles, rafter tails & copper gutter."""
    # Main sloped barrel-tile roof plane
    quad("Bagdad_SpanishTile", [w.p(u0, v_eave, out), w.p(u1, v_eave, out), w.p(u1, v_ridge, back), w.p(u0, v_ridge, back)], TILE_RED)
    # Dark timber plank soffit underside
    quad("Bagdad_TerracottaTrim", [w.p(u0, v_eave - 0.06, out - 0.05), w.p(u0, v_eave + 0.18, 0.0), w.p(u1, v_eave + 0.18, 0.0), w.p(u1, v_eave - 0.06, out - 0.05)], TIMBER_DARK, TT_WOOD)
    # End fascia gables (outward-facing at u0 and u1)
    if end_caps:
        v_wall = v_eave + (v_ridge - v_eave) * (out / max(out - back, 0.2))
        face("Bagdad_TerracottaTrim", [w.p(u0, v_eave - 0.06, out), w.p(u0, v_wall, 0.0), w.p(u0, v_eave + 0.16, 0.0)], [(0, 0.55), (1, 0.95), (0.5, 0.55)], TIMBER_DARK)
        face("Bagdad_TerracottaTrim", [w.p(u1, v_eave - 0.06, out), w.p(u1, v_eave + 0.16, 0.0), w.p(u1, v_wall, 0.0)], [(0, 0.55), (0.5, 0.55), (1, 0.95)], TIMBER_DARK)
    # 3D scalloped barrel-tile nose caps along drip edge (real 3D wave silhouette!)
    nt = max(3, round((u1 - u0) / tile_pitch))
    tw = (u1 - u0) / nt
    for i in range(nt):
        ua, ub = u0 + i * tw, u0 + (i + 1) * tw
        um = (ua + ub) * 0.5
        t_col = mul(TILE_RED, 0.88 + 0.24 * ((i * 37) % 10) / 10.0)
        # 2 sloped top barrel facets + front semi-arch cap per tile
        d_in = out - 0.42
        v_in = v_eave + (v_ridge - v_eave) * (0.42 / max(out - back, 0.2))
        quad("Bagdad_SpanishTile", [w.p(ua + 0.03, v_eave, out + 0.04), w.p(um, v_eave + 0.10, out + 0.04), w.p(um, v_in + 0.10, d_in), w.p(ua + 0.03, v_in, d_in)], t_col)
        quad("Bagdad_SpanishTile", [w.p(um, v_eave + 0.10, out + 0.04), w.p(ub - 0.03, v_eave, out + 0.04), w.p(ub - 0.03, v_in, d_in), w.p(um, v_in + 0.10, d_in)], mul(t_col, 0.88))
        face("Bagdad_SpanishTile", [w.p(ua + 0.03, v_eave - 0.01, out + 0.04), w.p(ub - 0.03, v_eave - 0.01, out + 0.04), w.p(um, v_eave + 0.10, out + 0.04)], [(0.1, 0.1), (0.9, 0.1), (0.5, 0.8)], mul(t_col, 0.72))
    # Exposed dark timber rafter tails (with light painted tips like photo!)
    if rafters:
        nr = max(2, round((u1 - u0) / 0.92))
        for i in range(nr + 1):
            ur = u0 + (u1 - u0) * (i + 0.5) / (nr + 1)
            if ur <= u0 + 0.12 or ur >= u1 - 0.12:
                continue
            w.b("Bagdad_TerracottaTrim", ur - 0.045, ur + 0.045, v_eave - 0.14, v_eave - 0.02, 0.0, out - 0.12, TIMBER_CREAM, ends=True, top=False, bottom=True, uv=TT_WOOD)
    # Half-round terracotta/aged-copper rain gutter along eaves
    if gutter:
        cyl("Bagdad_Metal", w.p(u0 - 0.04, v_eave - 0.08, out + 0.06), w.p(u1 + 0.04, v_eave - 0.08, out + 0.06), 0.075, 0.075, 5, TERRA_GUTTER, cap=True)


def downspout(w, u, v_bot, v_top, d=0.09):
    """Vertical aged-copper/terracotta rain downspout with wall brackets."""
    cyl("Bagdad_Metal", w.p(u, v_bot, d), w.p(u, v_top, d), 0.055, 0.055, 5, TERRA_GUTTER, cap=False)
    for v in np.linspace(v_bot + 1.2, v_top - 0.8, max(2, int((v_top - v_bot) / 3.0))):
        w.b("Bagdad_Metal", u - 0.09, u + 0.09, v - 0.03, v + 0.03, 0.0, d + 0.06, TERRA_GUTTER, top=False, bottom=False)


def mini_tile_awning_hood(w, u0, u1, v_top, out=1.18, drop=0.88, striped=True):
    """Mini Spanish clay barrel-tile pent-roof hood + black-and-white striped fabric sloped awning (from photo!)."""
    # Mini barrel-tile hood above the awning
    barrel_tile_eave(w, u0 - 0.12, u1 + 0.12, v_top + 0.04, v_top + 0.44, out=0.58, back=0.0, tile_pitch=0.38, gutter=False, rafters=False, end_caps=True)
    # Sloped canvas fabric awning (striped black/white or solid dark charcoal)
    uv_aw = AT_AWNING_STRIPE if striped else AT_AWNING_DARK
    v_lip = v_top - drop
    # Top slope
    quad("Bagdad_AwningTerrazzo", [w.p(u0, v_lip, out), w.p(u1, v_lip, out), w.p(u1, v_top, 0.02), w.p(u0, v_top, 0.02)], WHITE, uv_aw)
    # Hanging front valance flap
    quad("Bagdad_AwningTerrazzo", [w.p(u0, v_lip - 0.22, out), w.p(u1, v_lip - 0.22, out), w.p(u1, v_lip, out), w.p(u0, v_lip, out)], WHITE, sub(uv_aw, 0.0, 0.0, 1.0, 0.35))
    # Underside shadow liner
    quad("Bagdad_AwningTerrazzo", [w.p(u0, v_top - 0.02, 0.02), w.p(u1, v_top - 0.02, 0.02), w.p(u1, v_lip - 0.02, out), w.p(u0, v_lip - 0.02, out)], mul(WHITE, 0.35), AT_AWNING_DARK)
    # Side gusset triangles
    face("Bagdad_AwningTerrazzo", [w.p(u0, v_lip, 0.02), w.p(u0, v_lip, out), w.p(u0, v_top, 0.02)], [(0.02, 0.55), (0.25, 0.55), (0.02, 0.90)], WHITE)
    face("Bagdad_AwningTerrazzo", [w.p(u1, v_lip, out), w.p(u1, v_lip, 0.02), w.p(u1, v_top, 0.02)], [(0.25, 0.55), (0.02, 0.55), (0.02, 0.90)], WHITE)
    # Dark iron side bracket arms
    for u in (u0 + 0.05, u1 - 0.05):
        cyl("Bagdad_Metal", w.p(u, v_lip - 0.02, out - 0.05), w.p(u, v_lip - 0.25, 0.02), 0.022, 0.022, 4, IRON_BLACK, cap=False)


def cypress_planter(pos, height=2.95, planter_col=PLANTER_DARK):
    """Tapered dark charcoal/terracotta planter + sculpted multi-tier dark-green Italian Cypress tree."""
    x, y, z = pos
    ph = 0.84
    # Tapered 4-sided planter body + rim + dark soil cap
    r_bot, r_top = 0.17, 0.26
    bpts = [(x - r_bot, y, z + r_bot), (x + r_bot, y, z + r_bot), (x + r_bot, y, z - r_bot), (x - r_bot, y, z - r_bot)]
    tpts = [(x - r_top, y + ph, z + r_top), (x + r_top, y + ph, z + r_top), (x + r_top, y + ph, z - r_top), (x - r_top, y + ph, z - r_top)]
    for i in range(4):
        j = (i + 1) % 4
        quad("Bagdad_Stucco", [bpts[i], bpts[j], tpts[j], tpts[i]], planter_col)
    box("Bagdad_Stucco", (x, y + ph - 0.03, z), (r_top * 2.15, 0.07, r_top * 2.15), mul(planter_col, 1.15), skip="b")
    # Cypress trunk stub
    cyl("Bagdad_TerracottaTrim", (x, y + ph, z), (x, y + ph + 0.45, z), 0.045, 0.035, 5, TIMBER_DARK, cap=False, uv_box=TT_WOOD)
    # 5 stacked organic ruffled 6-sided evergreen tiers forming a slender columnar Italian Cypress
    fol_h = height - ph
    tiers = [
        (0.08, 0.34, 0.28, 0.24, 0.72),
        (0.28, 0.56, 0.27, 0.22, 0.84),
        (0.50, 0.76, 0.23, 0.17, 0.94),
        (0.70, 0.92, 0.18, 0.11, 1.02),
        (0.86, 1.05, 0.12, 0.015, 1.10),
    ]
    for ti, (f0, f1, ra, rb, shade) in enumerate(tiers):
        y0, y1 = y + ph + f0 * fol_h, y + ph + f1 * fol_h
        ang0 = ti * 0.52
        n_seg = 6
        ring0 = [
            (x + ra * (0.90 + 0.18 * (k % 2)) * math.cos(ang0 - 2 * math.pi * k / n_seg), y0, z + ra * (0.90 + 0.18 * (k % 2)) * math.sin(ang0 - 2 * math.pi * k / n_seg))
            for k in range(n_seg)
        ]
        ring1 = [
            (x + rb * math.cos(ang0 - 0.26 - 2 * math.pi * k / n_seg), y1, z + rb * math.sin(ang0 - 0.26 - 2 * math.pi * k / n_seg))
            for k in range(n_seg)
        ]
        c_bot, c_top = mul(WHITE, shade * 0.82), mul(WHITE, shade)
        for k in range(n_seg):
            kn = (k + 1) % n_seg
            quad("Bagdad_Foliage", [ring0[k], ring0[kn], ring1[kn], ring1[k]], [c_bot, c_bot, c_top, c_top], smooth=True)


def brass_lantern(w, u, v, d=0.0):
    """Vintage Moorish antique-brass wall sconce lantern with warm amber glowing glass core."""
    w.b("Bagdad_Metal", u - 0.07, u + 0.07, v - 0.12, v + 0.12, d, d + 0.05, IRON_BLACK)
    cyl("Bagdad_Metal", w.p(u, v + 0.05, d + 0.04), w.p(u, v + 0.14, d + 0.24), 0.022, 0.022, 4, IRON_BLACK, cap=False)
    # Lantern glass body + domed cap
    cyl("Bagdad_MarqueeEmissive", w.p(u, v - 0.18, d + 0.24), w.p(u, v + 0.06, d + 0.24), 0.075, 0.095, 5, WHITE, cap=False, uv_box=SW["lantern"])
    cyl("Bagdad_Metal", w.p(u, v + 0.06, d + 0.24), w.p(u, v + 0.18, d + 0.24), 0.12, 0.025, 5, BRASS, cap=True)
    cyl("Bagdad_Metal", w.p(u, v - 0.22, d + 0.24), w.p(u, v - 0.18, d + 0.24), 0.04, 0.085, 5, BRASS, cap=True)


def terracotta_medallion(w, u, v, r=0.40, d=0.04):
    """Octagonal 3D sculpted terracotta wall medallion with Moorish ceramic star inlay."""
    n = 8
    pts_front = [w.p(u + r * math.cos(2 * math.pi * i / n + math.pi / 8), v + r * math.sin(2 * math.pi * i / n + math.pi / 8), d + 0.045) for i in range(n)]
    pts_back = [w.p(u + r * 1.06 * math.cos(2 * math.pi * i / n + math.pi / 8), v + r * 1.06 * math.sin(2 * math.pi * i / n + math.pi / 8), d) for i in range(n)]
    u0, v0, u1, v1 = TT_MEDALLION
    uc, vc, ur, vr = (u0 + u1) * 0.5, (v0 + v1) * 0.5, (u1 - u0) * 0.48, (v1 - v0) * 0.48
    uvs = [(uc + ur * math.cos(2 * math.pi * i / n + math.pi / 8), vc + vr * math.sin(2 * math.pi * i / n + math.pi / 8)) for i in range(n)]
    face("Bagdad_TerracottaTrim", pts_front, uvs, WHITE)
    for i in range(n):
        j = (i + 1) % n
        quad("Bagdad_TerracottaTrim", [pts_back[i], pts_back[j], pts_front[j], pts_front[i]], TERRA_DOOR, TT_WOOD)


def terracotta_casement_window(w, uc, v_sill, win_w=1.22, win_h=1.68, d=0.0):
    """Recessed 2x3 terracotta-brown wooden casement window (exact center window in bldg_1S1E01DA-12300-B1.jpg)."""
    u0, u1 = uc - win_w * 0.5, uc + win_w * 0.5
    v0, v1 = v_sill, v_sill + win_h
    rec = d + 0.03
    # Glazing proud of solid stucco wall + deep outer frame casting real 3D shadow
    w.q("Bagdad_PubInterior", u0 + 0.05, u1 - 0.05, v0 + 0.05, v1 - 0.05, rec, WHITE, PI_UPPER)
    # Outer terracotta wood frame + projecting molded sill
    fw = 0.075
    w.b("Bagdad_TerracottaTrim", u0 - 0.06, u1 + 0.06, v0 - 0.08, v0 + 0.05, d, d + 0.16, TERRA_DOOR, uv=TT_WOOD)
    w.b("Bagdad_TerracottaTrim", u0 - 0.04, u1 + 0.04, v1 - 0.06, v1 + 0.05, d, d + 0.12, TERRA_DOOR, uv=TT_WOOD)
    w.b("Bagdad_TerracottaTrim", u0 - 0.04, u0 + fw, v0, v1, d, d + 0.12, TERRA_DOOR, top=False, bottom=False, uv=TT_WOOD)
    w.b("Bagdad_TerracottaTrim", u1 - fw, u1 + 0.04, v0, v1, d, d + 0.12, TERRA_DOOR, top=False, bottom=False, uv=TT_WOOD)
    # Center vertical mullion & two horizontal muntins (2x3 panes)
    w.b("Bagdad_TerracottaTrim", uc - 0.032, uc + 0.032, v0 + 0.04, v1 - 0.04, rec, rec + 0.06, TERRA_DOOR, top=False, bottom=False, uv=TT_WOOD)
    for vf in (0.34, 0.67):
        vm = v0 + win_h * vf
        w.b("Bagdad_TerracottaTrim", u0 + fw, u1 - fw, vm - 0.022, vm + 0.022, rec, rec + 0.05, TERRA_DOOR, ends=False, uv=TT_WOOD)


def moorish_arched_window(w, uc, v_sill, win_w=1.54, win_h=2.35, d=0.0, balcony=True):
    """Deeply recessed Moorish arched upper window with radial fanlight trim and optional wrought-iron Juliet balcony."""
    hw = win_w * 0.5
    u0, u1 = uc - hw, uc + hw
    v_spring = v_sill + win_h - hw
    rec = d + 0.03
    # Lower rectangular glazing + semicircular fanlight glazing
    w.q("Bagdad_PubInterior", u0 + 0.05, u1 - 0.05, v_sill + 0.05, v_spring, rec, WHITE, sub(PI_UPPER, 0.0, 0.0, 1.0, 0.66))
    n_arc = 6
    arc_pts = [(uc + (hw - 0.04) * math.cos(math.pi * i / n_arc), v_spring + (hw - 0.04) * math.sin(math.pi * i / n_arc)) for i in range(n_arc + 1)]
    fan_pts = [w.p(a, b, rec) for a, b in arc_pts]
    u_lo, v_lo, u_hi, v_hi = sub(PI_UPPER, 0.0, 0.60, 1.0, 1.0)
    fan_uv = [(u_lo + (u_hi - u_lo) * (0.5 + 0.48 * math.cos(math.pi * i / n_arc)), v_lo + (v_hi - v_lo) * (0.05 + 0.92 * math.sin(math.pi * i / n_arc))) for i in range(n_arc + 1)]
    face("Bagdad_PubInterior", fan_pts, fan_uv, WHITE)
    # Terracotta jambs, center mullion, transom bar, and 3D molded arch surround proud of glazing
    w.b("Bagdad_TerracottaTrim", u0 - 0.05, u0 + 0.07, v_sill, v_spring, d, d + 0.13, TERRA_DOOR, top=False, bottom=False, uv=TT_WOOD)
    w.b("Bagdad_TerracottaTrim", u1 - 0.07, u1 + 0.05, v_sill, v_spring, d, d + 0.13, TERRA_DOOR, top=False, bottom=False, uv=TT_WOOD)
    w.b("Bagdad_TerracottaTrim", uc - 0.035, uc + 0.035, v_sill + 0.04, v_spring, rec, rec + 0.07, TERRA_DOOR, top=False, bottom=False, uv=TT_WOOD)
    w.b("Bagdad_TerracottaTrim", u0 + 0.04, u1 - 0.04, v_spring - 0.035, v_spring + 0.035, rec, rec + 0.07, TERRA_DOOR, ends=False, uv=TT_WOOD)
    # Projecting molded terracotta arch ring
    for i in range(n_arc):
        a0, a1 = math.pi * i / n_arc, math.pi * (i + 1) / n_arc
        ri, ro = hw - 0.05, hw + 0.08
        p_i0, p_i1 = w.p(uc + ri * math.cos(a0), v_spring + ri * math.sin(a0), d + 0.13), w.p(uc + ri * math.cos(a1), v_spring + ri * math.sin(a1), d + 0.13)
        p_o0, p_o1 = w.p(uc + ro * math.cos(a0), v_spring + ro * math.sin(a0), d + 0.13), w.p(uc + ro * math.cos(a1), v_spring + ro * math.sin(a1), d + 0.13)
        quad("Bagdad_TerracottaTrim", [p_i0, p_o0, p_o1, p_i1], TERRA_DOOR, TT_WOOD)
        # Reveal soffit under arch
        quad("Bagdad_Stucco", [w.p(uc + ri * math.cos(a1), v_spring + ri * math.sin(a1), rec), w.p(uc + ri * math.cos(a0), v_spring + ri * math.sin(a0), rec), p_i0, p_i1], STUCCO_DARK)
    # Molded sill slab & twin corbel brackets
    w.b("Bagdad_Stucco", u0 - 0.14, u1 + 0.14, v_sill - 0.12, v_sill + 0.02, rec, d + (0.36 if balcony else 0.14), STUCCO_WARM)
    for su in (u0 + 0.12, u1 - 0.12):
        w.b("Bagdad_Stucco", su - 0.08, su + 0.08, v_sill - 0.34, v_sill - 0.12, d, d + 0.24, STUCCO_WARM)
    # Dark wrought-iron Juliet balcony railing
    if balcony:
        bd = d + 0.32
        bh = 0.92
        w.b("Bagdad_Metal", u0 - 0.10, u1 + 0.10, v_sill + bh - 0.04, v_sill + bh, bd - 0.03, bd + 0.03, IRON_BLACK)
        w.b("Bagdad_Metal", u0 - 0.10, u1 + 0.10, v_sill + 0.08, v_sill + 0.12, bd - 0.02, bd + 0.02, IRON_BLACK)
        for su in (u0 - 0.08, u1 + 0.08):
            w.b("Bagdad_Metal", su - 0.025, su + 0.025, v_sill + bh - 0.04, v_sill + bh, d, bd, IRON_BLACK, top=False)
            w.b("Bagdad_Metal", su - 0.025, su + 0.025, v_sill + 0.02, v_sill + bh, bd - 0.025, bd + 0.025, IRON_BLACK, top=False, bottom=False)
        for i in range(1, 7):
            pu = (u0 - 0.06) + (win_w + 0.12) * i / 7.0
            w.b("Bagdad_Metal", pu - 0.014, pu + 0.014, v_sill + 0.10, v_sill + bh - 0.02, bd - 0.014, bd + 0.014, IRON_BLACK, ends=False, top=False, bottom=False)


def twin_terracotta_arched_doors(w, uc, v_floor, total_w=3.85, d=0.0, planters=True):
    """Exact hero detail from bldg_1S1E01DA-12300-B1.jpg: twin terracotta double doors + turquoise Moorish arch tympanums + cypress planters!"""
    door_w = 1.62
    door_h = 2.48
    gap = 0.34
    for side in (-1, 1):
        dc = uc + side * (door_w * 0.5 + gap * 0.5)
        u0, u1 = dc - door_w * 0.5, dc + door_w * 0.5
        rec = d + 0.03
        # Terracotta double wooden door panels proud of stucco wall with deep outer casing
        w.q("Bagdad_TerracottaTrim", u0 + 0.04, dc - 0.015, v_floor, v_floor + door_h, rec, TERRA_DOOR, TT_DOOR_PANEL)
        w.q("Bagdad_TerracottaTrim", dc + 0.015, u1 - 0.04, v_floor, v_floor + door_h, rec, TERRA_DOOR, TT_DOOR_PANEL)
        # Center astragal seam + dark threshold sill + brass pulls
        w.b("Bagdad_TerracottaTrim", dc - 0.02, dc + 0.02, v_floor, v_floor + door_h, rec, rec + 0.05, mul(TERRA_DOOR, 0.72), top=False, bottom=False, uv=TT_WOOD)
        w.b("Bagdad_TerracottaTrim", u0 - 0.04, u0 + 0.06, v_floor, v_floor + door_h + 0.04, d, d + 0.12, TERRA_DOOR, top=False, bottom=False, uv=TT_WOOD)
        w.b("Bagdad_TerracottaTrim", u1 - 0.06, u1 + 0.04, v_floor, v_floor + door_h + 0.04, d, d + 0.12, TERRA_DOOR, top=False, bottom=False, uv=TT_WOOD)
        w.b("Bagdad_TerracottaTrim", u0 - 0.04, u1 + 0.04, v_floor + door_h, v_floor + door_h + 0.07, d, d + 0.13, TERRA_DOOR, uv=TT_WOOD)
        for hs in (-1, 1):
            w.b("Bagdad_Metal", dc + hs * 0.09 - 0.016, dc + hs * 0.09 + 0.016, v_floor + 0.96, v_floor + 1.24, rec + 0.02, rec + 0.09, BRASS)
        # Semicircular Moorish stucco tympanum panel with turquoise arabesque medallion!
        r_tymp = door_w * 0.50
        v_sp = v_floor + door_h + 0.07
        n_seg = 6
        pts_t = [w.p(dc + r_tymp * math.cos(math.pi * i / n_seg), v_sp + r_tymp * math.sin(math.pi * i / n_seg), d + 0.015) for i in range(n_seg + 1)]
        u_a, v_a, u_b, v_b = TT_TYMPANUM
        uvs_t = [
            (u_a + (u_b - u_a) * (0.50 + 0.45 * math.cos(math.pi * i / n_seg)), v_a + (v_b - v_a) * (0.12 + 0.80 * math.sin(math.pi * i / n_seg)))
            for i in range(n_seg + 1)
        ]
        face("Bagdad_TerracottaTrim", pts_t, uvs_t, WHITE)
        # Projecting 3D terracotta arch molding ring around the tympanum
        for i in range(n_seg):
            a0, a1 = math.pi * i / n_seg, math.pi * (i + 1) / n_seg
            ri, ro = r_tymp - 0.03, r_tymp + 0.06
            quad("Bagdad_TerracottaTrim", [
                w.p(dc + ri * math.cos(a0), v_sp + ri * math.sin(a0), d + 0.05),
                w.p(dc + ro * math.cos(a0), v_sp + ro * math.sin(a0), d + 0.05),
                w.p(dc + ro * math.cos(a1), v_sp + ro * math.sin(a1), d + 0.05),
                w.p(dc + ri * math.cos(a1), v_sp + ri * math.sin(a1), d + 0.05),
            ], TERRA_DOOR, TT_WOOD)
    # Flanking tall tapered planters with narrow Italian Cypress trees (right on the sidewalk!)
    if planters:
        for side in (-1, 1):
            p_world = w.p(uc + side * (total_w * 0.5 + 0.28), 0.0, d + 0.42)
            py = dem(p_world[0], p_world[2]) + WALK_LIFT
            cypress_planter((p_world[0], py, p_world[2]), height=2.95, planter_col=PLANTER_DARK)


def pub_storefront_window(w, u0, u1, v_floor, v_head=Y_GF_TOP - 0.45, panels=4, d=0.0, awning=True, striped=True):
    """Ground-floor Bagdad Pub multi-pane storefront window showing warm amber pub interior + striped awning & mini barrel-tile hood."""
    v_sill = v_floor + 0.68
    rec = d + 0.03
    # Terracotta tiled bulkhead wainscot below window
    w.b("Bagdad_Stucco", u0, u1, Y_SUB, v_sill, d - 0.05, d + 0.07, STUCCO_WARM)
    w.q("Bagdad_TerracottaTrim", u0 + 0.08, u1 - 0.08, v_floor + 0.22, v_sill - 0.10, d + 0.09, TERRA_DOOR, TT_WOOD)
    # Warm glowing Bagdad Pub interior pane (proud of solid stucco wall, framed by deep mullions!)
    frac = min(0.95, (u1 - u0) / 8.0)
    a0 = RNG.uniform(0.0, max(0.01, 0.98 - frac))
    w.q("Bagdad_PubInterior", u0 + 0.05, u1 - 0.05, v_sill + 0.04, v_head - 0.04, rec, WHITE, sub(PI_PUB, a0, 0.0, a0 + frac, 1.0))
    # Deep terracotta timber/steel storefront frame & mullion grid
    w.b("Bagdad_TerracottaTrim", u0 - 0.04, u1 + 0.04, v_sill - 0.04, v_sill + 0.07, d, d + 0.15, TERRA_DOOR, uv=TT_WOOD)
    w.b("Bagdad_TerracottaTrim", u0 - 0.04, u1 + 0.04, v_head - 0.08, v_head + 0.04, d, d + 0.13, TERRA_DOOR, uv=TT_WOOD)
    v_trans = v_head - 0.72
    w.b("Bagdad_TerracottaTrim", u0 + 0.04, u1 - 0.04, v_trans - 0.04, v_trans + 0.04, rec, d + 0.10, TERRA_DOOR, ends=False, uv=TT_WOOD)
    for i in range(panels + 1):
        um = u0 + (u1 - u0) * i / panels
        mw = 0.055 if i in (0, panels) else 0.036
        w.b("Bagdad_TerracottaTrim", um - mw, um + mw, v_sill + 0.04, v_head - 0.04, rec, d + 0.11, TERRA_DOOR, top=False, bottom=False, uv=TT_WOOD)
    if awning:
        mini_tile_awning_hood(w, u0 - 0.06, u1 + 0.06, v_head + 0.04, out=1.16, drop=0.86, striped=striped)


# =============================================================================
# ICONIC 1927 BAGDAD MARQUEE, BLADE SIGN & RECESSED TERRAZZO VESTIBULE
# =============================================================================
def build_marquee_and_vestibule(w, u_left=10.6, u_right=18.6):
    """Cantilevered trapezoidal Bagdad Theater Marquee, vertical glowing B-A-G-D-A-D blade sign,
    recessed terrazzo lobby vestibule, octagonal brass ticket booth, poster cases & twin double doors."""
    global OBJ
    OBJ = "Bagdad_Marquee"

    u_mid = (u_left + u_right) * 0.5   # 14.6 m
    v0 = VEST_Y
    v_head = Y_GF_TOP                  # BASE_Y + 4.55
    vest_u0, vest_u1 = u_left + 0.55, u_right - 0.55
    vest_d = -3.75                     # 3.75 m deep walk-in vestibule recess

    # --- 1. Recessed Terrazzo Lobby Vestibule (walkable!)
    # Geometric 1927 terrazzo floor
    quad("Bagdad_AwningTerrazzo", [w.p(vest_u0, v0, 0.12), w.p(vest_u1, v0, 0.12), w.p(vest_u1, v0, vest_d), w.p(vest_u0, v0, vest_d)], WHITE, AT_TERRAZZO)
    # Coffered warm plaster vestibule ceiling + 6 recessed warm downlights
    quad("Bagdad_Stucco", [w.p(vest_u0, v_head, vest_d), w.p(vest_u1, v_head, vest_d), w.p(vest_u1, v_head, 0.05), w.p(vest_u0, v_head, 0.05)], STUCCO_WARM)
    for ui in (vest_u0 + 1.15, u_mid, vest_u1 - 1.15):
        for di in (-1.05, -2.75):
            quad("Bagdad_MarqueeEmissive", [
                w.p(ui - 0.22, v_head - 0.02, di - 0.22),
                w.p(ui + 0.22, v_head - 0.02, di - 0.22),
                w.p(ui + 0.22, v_head - 0.02, di + 0.22),
                w.p(ui - 0.22, v_head - 0.02, di + 0.22),
            ], WHITE, SW["warm_bulb"])
    # Side walls of vestibule (facing inward!) + 4 Illuminated Brass Movie Poster Display Cases
    quad("Bagdad_Stucco", [w.p(vest_u0, v0, 0.0), w.p(vest_u0, v0, vest_d), w.p(vest_u0, v_head, vest_d), w.p(vest_u0, v_head, 0.0)], STUCCO)
    quad("Bagdad_Stucco", [w.p(vest_u1, v0, vest_d), w.p(vest_u1, v0, 0.0), w.p(vest_u1, v_head, 0.0), w.p(vest_u1, v_head, vest_d)], STUCCO)
    # Left vestibule wall poster cases (looking right into vestibule)
    w_vl = Wall(w.p(vest_u0, 0, 0.0)[0::2], w.p(vest_u0, 0, vest_d)[0::2])
    w_vr = Wall(w.p(vest_u1, 0, vest_d)[0::2], w.p(vest_u1, 0, 0.0)[0::2])
    for idx, (wv, upos) in enumerate(((w_vl, 1.05), (w_vl, 2.55), (w_vr, 1.20), (w_vr, 2.70))):
        wv.b("Bagdad_Metal", upos - 0.54, upos + 0.54, v0 + 1.02, v0 + 2.58, 0.0, 0.09, BRASS)
        wv.q("Bagdad_MarqueeEmissive", upos - 0.45, upos + 0.45, v0 + 1.12, v0 + 2.48, 0.096, WHITE, EM_POSTERS[idx])

    # Inner vestibule back wall: Twin double mahogany-and-glass theater lobby doors + glowing lobby behind
    w.q("Bagdad_Stucco", vest_u0, vest_u1, v0, v_head, vest_d, STUCCO)
    for side in (-1, 1):
        dc = u_mid + side * 1.65
        du0, du1 = dc - 0.96, dc + 0.96
        w.q("Bagdad_PubInterior", du0 + 0.08, du1 - 0.08, v0 + 0.55, v0 + 2.50, vest_d + 0.03, WHITE, PI_LOBBY)
        # Mahogany door bottom rails, stiles, brass push bars & Moorish arch transom
        w.b("Bagdad_TerracottaTrim", du0, du1, v0, v0 + 0.58, vest_d, vest_d + 0.08, TERRA_DOOR, uv=TT_WOOD)
        w.b("Bagdad_TerracottaTrim", du0 - 0.05, du0 + 0.10, v0, v0 + 2.65, vest_d, vest_d + 0.10, TERRA_DOOR, top=False, uv=TT_WOOD)
        w.b("Bagdad_TerracottaTrim", du1 - 0.10, du1 + 0.05, v0, v0 + 2.65, vest_d, vest_d + 0.10, TERRA_DOOR, top=False, uv=TT_WOOD)
        w.b("Bagdad_TerracottaTrim", dc - 0.04, dc + 0.04, v0, v0 + 2.55, vest_d, vest_d + 0.09, TERRA_DOOR, top=False, uv=TT_WOOD)
        w.b("Bagdad_TerracottaTrim", du0 - 0.05, du1 + 0.05, v0 + 2.52, v0 + 2.68, vest_d, vest_d + 0.11, TERRA_DOOR, uv=TT_WOOD)
        w.b("Bagdad_Metal", du0 + 0.12, dc - 0.08, v0 + 1.04, v0 + 1.12, vest_d + 0.08, vest_d + 0.14, BRASS)
        w.b("Bagdad_Metal", dc + 0.08, du1 - 0.12, v0 + 1.04, v0 + 1.12, vest_d + 0.08, vest_d + 0.14, BRASS)
        # Glowing transom light above each double door
        w.q("Bagdad_PubInterior", du0 + 0.08, du1 - 0.08, v0 + 2.68, v0 + 3.42, vest_d + 0.03, WHITE, PI_LOBBY)
        w.b("Bagdad_TerracottaTrim", du0 - 0.05, du1 + 0.05, v0 + 3.42, v0 + 3.54, vest_d, vest_d + 0.10, TERRA_DOOR, uv=TT_WOOD)
    # Center pier between double lobby doors with vintage theater plaque
    w.b("Bagdad_Stucco", u_mid - 0.56, u_mid + 0.56, v0, v_head, vest_d, vest_d + 0.14, STUCCO_WARM)
    terracotta_medallion(w, u_mid, v0 + 2.95, r=0.34, d=vest_d + 0.14)

    # --- 2. Octagonal Art-Deco / Moorish Brass-and-Glass Exterior Ticket Booth
    tb_c = w.p(u_mid, v0, -1.58)
    tb_x, tb_z = tb_c[0], tb_c[2]
    r_tb = 0.86
    n8 = 8
    ang8 = [math.pi / 8.0 - 2.0 * math.pi * i / n8 for i in range(n8)]
    ring_tb = lambda y, r: [(tb_x + r * math.cos(a), y, tb_z + r * math.sin(a)) for a in ang8]
    # Marble/terracotta octagonal wainscot base (v0 .. v0+1.04)
    rb0, rb1 = ring_tb(v0, r_tb + 0.06), ring_tb(v0 + 0.16, r_tb + 0.06)
    rw0, rw1 = ring_tb(v0 + 0.16, r_tb), ring_tb(v0 + 1.02, r_tb)
    rt0, rt1 = ring_tb(v0 + 1.02, r_tb + 0.07), ring_tb(v0 + 1.10, r_tb + 0.07)
    rg1 = ring_tb(v0 + 2.38, r_tb - 0.02)
    rc0, rc1 = ring_tb(v0 + 2.38, r_tb + 0.10), ring_tb(v0 + 2.60, r_tb + 0.10)
    rd1 = ring_tb(v0 + 2.96, r_tb * 0.42)
    peak = (tb_x, v0 + 3.22, tb_z)

    for i in range(n8):
        j = (i + 1) % n8
        quad("Bagdad_Metal", [rb0[i], rb0[j], rb1[j], rb1[i]], BRASS)
        quad("Bagdad_TerracottaTrim", [rw0[i], rw0[j], rw1[j], rw1[i]], TERRA_DOOR, TT_WOOD)
        quad("Bagdad_Metal", [rt0[i], rt0[j], rt1[j], rt1[i]], BRASS)
        quad("Bagdad_Metal", [rt1[i], rt1[j], rw1[j], rw1[i]], BRASS)  # shelf top (+Y up)
        # Clear bevelled glass pane + slender brass corner mullion post
        quad("Bagdad_GlassClear", [rw1[i], rw1[j], rg1[j], rg1[i]], GLASS_TINT)
        cyl("Bagdad_Metal", (rw1[i][0], v0 + 1.08, rw1[i][2]), (rg1[i][0], v0 + 2.40, rg1[i][2]), 0.032, 0.032, 4, BRASS, cap=False)
        # Ornate stepped antique-brass cornice & Moorish ribbed copper dome
        quad("Bagdad_Metal", [rc0[i], rc0[j], rc1[j], rc1[i]], BURGUNDY)
        quad("Bagdad_Metal", [rc1[i], rc1[j], rd1[j], rd1[i]], BRASS)
        face("Bagdad_Metal", [rd1[i], rd1[j], peak], [(0.1, 0.1), (0.9, 0.1), (0.5, 0.9)], TERRA_GUTTER)
    # Warm glowing ticket booth interior counter + brass hanging lamp
    cyl("Bagdad_TerracottaTrim", (tb_x, v0 + 0.16, tb_z), (tb_x, v0 + 1.02, tb_z), r_tb * 0.52, r_tb * 0.52, 6, TIMBER_DARK, cap=True, uv_box=TT_WOOD)
    bulb_globe("Bagdad_MarqueeEmissive", (tb_x, v0 + 2.08, tb_z), 0.15, SW["warm_bulb"])
    # Brass finial spire on ticket booth dome
    cyl("Bagdad_Metal", peak, (tb_x, v0 + 3.50, tb_z), 0.035, 0.012, 5, BRASS, cap=True)

    # --- 3. Cantilevered Trapezoidal 3D Bagdad Theater Marquee (projecting 3.25 m north over Hawthorne!)
    v_mb = v_head + 0.02              # marquee soffit bottom (BASE_Y + 4.57)
    v_mt = v_head + 1.66              # marquee top deck (BASE_Y + 6.21)
    d_proj = 3.25                     # 3.25 m cantilever projection over SE Hawthorne sidewalk!
    uw0, uw1 = u_left - 0.10, u_right + 0.10          # 8.2 m wide at building wall
    un0, un1 = u_mid - 3.05, u_mid + 3.05             # 6.1 m wide at outer nose

    # Trapezoidal top deck (+Y up) & soffit bottom (-Y down)
    quad("Bagdad_Metal", [w.p(un0, v_mt, d_proj), w.p(un1, v_mt, d_proj), w.p(uw1, v_mt, 0.0), w.p(uw0, v_mt, 0.0)], mul(BURGUNDY, 0.72))
    quad("Bagdad_Stucco", [w.p(uw0, v_mb, 0.0), w.p(uw1, v_mb, 0.0), w.p(un1, v_mb, d_proj), w.p(un0, v_mb, d_proj)], STUCCO_WARM)

    # 3 Marquee Fascia Walls (Left angled cheek, Front nose, Right angled cheek)
    # Note: wall direction runs left->right viewed from outside (uw0 -> un0 -> un1 -> uw1)
    p_wl, p_nl, p_nr, p_wr = w.p(uw0, 0, 0.0), w.p(un0, 0, d_proj), w.p(un1, 0, d_proj), w.p(uw1, 0, 0.0)
    w_ml = Wall((p_wl[0], p_wl[2]), (p_nl[0], p_nl[2]))
    w_mf = Wall((p_nl[0], p_nl[2]), (p_nr[0], p_nr[2]))
    w_mr = Wall((p_nr[0], p_nr[2]), (p_wr[0], p_wr[2]))

    for wm, em_uv in ((w_ml, EM_SIDE_L), (w_mf, EM_FRONT), (w_mr, EM_SIDE_R)):
        # Burgundy marquee body backing
        wm.q("Bagdad_Metal", 0.0, wm.L, v_mb, v_mt, 0.0, BURGUNDY)
        # Stepped antique-brass upper & lower Art-Deco crown moldings
        wm.b("Bagdad_Metal", -0.04, wm.L + 0.04, v_mt - 0.16, v_mt + 0.10, -0.04, 0.14, BRASS)
        wm.b("Bagdad_Metal", -0.04, wm.L + 0.04, v_mb - 0.06, v_mb + 0.16, -0.04, 0.12, BRASS)
        # Glowing warm backlit marquee readerboard inset
        wm.q("Bagdad_MarqueeEmissive", 0.18, wm.L - 0.18, v_mb + 0.22, v_mt - 0.22, 0.04, WHITE, em_uv)
        # Glowing 3D neon border tubes (warm gold top, turquoise mid-accent, crimson bottom)
        cyl("Bagdad_MarqueeEmissive", wm.p(0.06, v_mt + 0.03, 0.16), wm.p(wm.L - 0.06, v_mt + 0.03, 0.16), 0.032, 0.032, 4, WHITE, cap=False, uv_box=SW["neon_gold"])
        cyl("Bagdad_MarqueeEmissive", wm.p(0.06, v_mb + 0.08, 0.14), wm.p(wm.L - 0.06, v_mb + 0.08, 0.14), 0.028, 0.028, 4, WHITE, cap=False, uv_box=SW["neon_teal"])
        cyl("Bagdad_MarqueeEmissive", wm.p(0.06, v_mb - 0.01, 0.14), wm.p(wm.L - 0.06, v_mb - 0.01, 0.14), 0.028, 0.028, 4, WHITE, cap=False, uv_box=SW["neon_red"])

    # Corner vertical brass pilasters with glowing amber neon strips at nose corners
    for pc in (p_nl, p_nr):
        cyl("Bagdad_Metal", (pc[0], v_mb - 0.08, pc[2]), (pc[0], v_mt + 0.14, pc[2]), 0.11, 0.11, 6, BRASS, cap=True)

    # Chasing Warm-Gold Incandescent Marquee Soffit Bulbs (converging trapezoidal rows!)
    for row_i, df in enumerate((0.18, 0.42, 0.66, 0.88)):
        d_row = d_proj * df
        u_a = uw0 + (un0 - uw0) * df + 0.36
        u_b = uw1 + (un1 - uw1) * df - 0.36
        n_bulbs = 11 - row_i
        for bi in range(n_bulbs):
            ub = u_a + (u_b - u_a) * bi / max(n_bulbs - 1, 1)
            bp = w.p(ub, v_mb - 0.02, d_row)
            bulb_globe("Bagdad_MarqueeEmissive", bp, 0.058, SW["warm_bulb"])

    # Diagonal heavy iron suspension tie-rods with turnbuckles anchoring marquee back to 2nd-story wall
    for side in (-1, 1):
        for (ut, dt, vw) in ((u_mid + side * 2.55, d_proj - 0.45, v_mt + 2.35), (u_mid + side * 3.55, d_proj * 0.50, v_mt + 1.85)):
            p_m = w.p(ut, v_mt + 0.04, dt)
            p_w = w.p(ut + side * 0.18, vw, 0.04)
            cyl("Bagdad_Metal", p_m, p_w, 0.032, 0.032, 5, IRON_BLACK, cap=False)
            p_mid = (p_m + p_w) * 0.5
            cyl("Bagdad_Metal", p_mid - (p_w - p_m) * 0.09, p_mid + (p_w - p_m) * 0.09, 0.055, 0.055, 5, BRASS, cap=True)
            w.b("Bagdad_Metal", ut + side * 0.18 - 0.14, ut + side * 0.18 + 0.14, vw - 0.14, vw + 0.14, 0.0, 0.08, BRASS)

    # --- 4. Iconic Vertical Glowing "B A G D A D" Neon Blade Sign rising above Marquee!
    vb0 = v_mt + 0.06                 # BASE_Y + 6.27
    vb1 = BASE_Y + 12.65              # 6.38 m tall vertical blade fin!
    bd0, bd1 = 1.65, 3.20             # 1.55 m deep fin hovering over marquee nose
    bhw = 0.22                        # 0.44 m thick cabinet

    # Main burgundy-terracotta sign cabinet + stepped Moorish Art-Deco crown
    w.b("Bagdad_Metal", u_mid - bhw, u_mid + bhw, vb0, vb1, bd0, bd1, BURGUNDY)
    # Stepped brass crown tiers & Moorish pinnacle finial
    w.b("Bagdad_Metal", u_mid - bhw - 0.04, u_mid + bhw + 0.04, vb1, vb1 + 0.28, bd0 + 0.12, bd1 - 0.10, BRASS)
    w.b("Bagdad_Metal", u_mid - bhw + 0.02, u_mid + bhw - 0.02, vb1 + 0.28, vb1 + 0.62, bd0 + 0.30, bd1 - 0.26, BURGUNDY)
    cyl("Bagdad_Metal", w.p(u_mid, vb1 + 0.62, (bd0 + bd1) * 0.5), w.p(u_mid, vb1 + 1.25, (bd0 + bd1) * 0.5), 0.10, 0.018, 6, BRASS, cap=True)
    # Glowing neon crown orb at pinnacle tip
    bulb_globe("Bagdad_MarqueeEmissive", w.p(u_mid, vb1 + 1.28, (bd0 + bd1) * 0.5), 0.11, SW["neon_gold"])
    # Structural horizontal steel bracket arms tying blade sign back to 2nd-story facade
    for vs in (vb0 + 1.5, vb0 + 3.6, vb1 - 0.55):
        w.b("Bagdad_Metal", u_mid - 0.12, u_mid + 0.12, vs - 0.10, vs + 0.10, 0.0, bd0 + 0.05, IRON_BLACK)
    # Vertical glowing neon edge tubes up the front nose and rear edge of the blade sign!
    for side in (-1, 1):
        cyl("Bagdad_MarqueeEmissive", w.p(u_mid + side * (bhw + 0.03), vb0 + 0.15, bd1 + 0.03), w.p(u_mid + side * (bhw + 0.03), vb1 - 0.10, bd1 + 0.03), 0.034, 0.034, 4, WHITE, cap=False, uv_box=SW["neon_gold"])
        cyl("Bagdad_MarqueeEmissive", w.p(u_mid + side * (bhw + 0.03), vb0 + 0.15, bd0 - 0.03), w.p(u_mid + side * (bhw + 0.03), vb1 - 0.10, bd0 - 0.03), 0.030, 0.030, 4, WHITE, cap=False, uv_box=SW["neon_teal"])
    # Glowing crimson neon center spine down the north front edge of the blade sign
    cyl("Bagdad_MarqueeEmissive", w.p(u_mid, vb0 + 0.18, bd1 + 0.05), w.p(u_mid, vb1 - 0.08, bd1 + 0.05), 0.042, 0.042, 4, WHITE, cap=False, uv_box=SW["neon_red"])

    # 3D Extruded Glowing Vertical "B A G D A D" Channel Letters on BOTH East & West blade faces!
    p_bn_w, p_bs_w = w.p(u_mid + bhw, 0, bd1), w.p(u_mid + bhw, 0, bd0)
    p_bs_e, p_bn_e = w.p(u_mid - bhw, 0, bd0), w.p(u_mid - bhw, 0, bd1)
    w_blade_w = Wall((p_bn_w[0], p_bn_w[2]), (p_bs_w[0], p_bs_w[2]))  # faces WEST (toward 37th Ave)
    w_blade_e = Wall((p_bs_e[0], p_bs_e[2]), (p_bn_e[0], p_bn_e[2]))  # faces EAST (toward 38th Ave)
    letters_seq = "BAGDAD"
    for li, ch in enumerate(letters_seq):
        vl = vb1 - 0.65 - li * 0.94
        channel_letter(w_blade_w, ch, w_blade_w.L * 0.5, vl, 0.72, 0.01, depth=0.10, face_sw="neon_cream", side_col=BRASS, res=1)
        channel_letter(w_blade_e, ch, w_blade_e.L * 0.5, vl, 0.72, 0.01, depth=0.10, face_sw="neon_cream", side_col=BRASS, res=1)


# =============================================================================
# MAIN BUILDING MASSING & FOUR ELEVATIONS
# =============================================================================
def build_front_hawthorne():
    """North elevation along SE Hawthorne Blvd (28.40 m wide) — exact 1927 Moorish Revival hero front."""
    global OBJ
    OBJ = "Bagdad_Front"
    w = Wall(FP_NE, FP_NW)  # u=0 at East corner, u=28.40 at NW (37th & Hawthorne) corner

    # Base continuous 2-story sandy-cream stucco wall, cut cleanly around recessed center vestibule (u=11.15..18.05)
    v_vest_u0, v_vest_u1 = 11.15, 18.05
    w.q("Bagdad_Stucco", 0.0, v_vest_u0, Y_SUB, Y_FRONT_EAVE, 0.0, STUCCO, grime=True)
    w.q("Bagdad_Stucco", v_vest_u1, w.L, Y_SUB, Y_FRONT_EAVE, 0.0, STUCCO, grime=True)
    w.q("Bagdad_Stucco", v_vest_u0, v_vest_u1, Y_GF_TOP, Y_FRONT_EAVE, 0.0, STUCCO, grime=True)

    # Central stepped Moorish decorative parapet crown behind the vertical blade sign (u=10.2..19.0)
    w.b("Bagdad_Stucco", 10.2, 19.0, Y_FRONT_EAVE - 0.1, Y_FRONT_CROWN, -0.45, 0.12, STUCCO)
    w.b("Bagdad_Stucco", 11.8, 17.4, Y_FRONT_CROWN, Y_FRONT_CROWN + 0.55, -0.45, 0.14, STUCCO)
    w.b("Bagdad_TerracottaTrim", 10.1, 19.1, Y_FRONT_CROWN - 0.02, Y_FRONT_CROWN + 0.10, -0.48, 0.20, TERRA_DOOR, uv=TT_WOOD)
    w.b("Bagdad_TerracottaTrim", 11.7, 17.5, Y_FRONT_CROWN + 0.52, Y_FRONT_CROWN + 0.66, -0.48, 0.22, TERRA_DOOR, uv=TT_WOOD)

    # Ground-floor stucco belt course molding & projecting pilaster piers dividing the 5 Hawthorne bays
    for u_p in (0.35, 5.75, 10.65, 18.55, 23.55, w.L - 0.35):
        w.b("Bagdad_Stucco", u_p - 0.36, u_p + 0.36, Y_SUB, Y_FRONT_EAVE - 1.15, 0.0, 0.14, STUCCO, top=False, grime=True)
        w.b("Bagdad_Stucco", u_p - 0.42, u_p + 0.42, Y_SUB, BASE_Y + 0.85, 0.0, 0.18, STUCCO_DARK, bottom=False)
        terracotta_medallion(w, u_p, BASE_Y + 8.35, r=0.34, d=0.14)
    w.b("Bagdad_Stucco", 0.0, 10.6, Y_GF_TOP - 0.10, Y_GF_TOP + 0.18, 0.0, 0.16, STUCCO_WARM)
    w.b("Bagdad_Stucco", 18.6, w.L, Y_GF_TOP - 0.10, Y_GF_TOP + 0.18, 0.0, 0.16, STUCCO_WARM)

    # --- Bay 1 (u=0.7..5.4): East Bagdad Storefront with glowing window, striped awning + mini barrel-tile hood
    pub_storefront_window(w, 0.85, 5.25, VEST_Y, v_head=Y_GF_TOP - 0.45, panels=4, awning=True, striped=True)
    moorish_arched_window(w, 3.05, BASE_Y + 5.35, win_w=1.65, win_h=2.45, balcony=True)

    # --- Bay 2 (u=5.75..10.65): Exact hero bay from bldg_1S1E01DA-12300-B1.jpg!
    # Twin terracotta arched wooden doors with turquoise Moorish arabesque medallions + cypress planters!
    twin_terracotta_arched_doors(w, 8.20, VEST_Y, total_w=3.85, d=0.0, planters=True)
    # Slightly projecting upper stucco bay with terracotta 2x3 casement window + overhanging barrel-tile hipped mini-roof!
    w.b("Bagdad_Stucco", 6.25, 10.15, BASE_Y + 4.35, BASE_Y + 7.95, 0.0, 0.42, STUCCO)
    terracotta_casement_window(w, 8.20, BASE_Y + 5.35, win_w=1.22, win_h=1.68, d=0.42)
    barrel_tile_eave(w, 5.85, 10.55, BASE_Y + 7.92, BASE_Y + 8.75, out=1.18, back=0.0, tile_pitch=0.38, gutter=True, rafters=True)
    # Warm festoon bistro string lights strung across Bay 2 (directly visible in bldg_1S1E01DA-12300-B1.jpg!)
    for i in range(7):
        uf = 5.75 + 4.85 * i / 6.0
        sag = 0.24 * math.sin(math.pi * i / 6.0)
        bulb_globe("Bagdad_MarqueeEmissive", w.p(uf, BASE_Y + 4.82 - sag, 0.48), 0.042, SW["warm_bulb"])

    # --- Bay 3 (u=10.6..18.6): Iconic Bagdad Theater Marquee, Blade Sign & Terrazzo Ticket Vestibule
    build_marquee_and_vestibule(w, 10.6, 18.6)
    OBJ = "Bagdad_Front"
    # Flanking upper Moorish arched windows framing the vertical blade sign
    moorish_arched_window(w, 12.15, BASE_Y + 6.95, win_w=1.42, win_h=2.18, balcony=False)
    moorish_arched_window(w, 17.05, BASE_Y + 6.95, win_w=1.42, win_h=2.18, balcony=False)

    # --- Bay 4 (u=18.6..23.5): Bagdad Pub Main Storefront Windows (warm amber interior + striped awning + Juliet balcony)
    pub_storefront_window(w, 19.05, 23.10, VEST_Y, v_head=Y_GF_TOP - 0.45, panels=4, awning=True, striped=True)
    moorish_arched_window(w, 21.08, BASE_Y + 5.35, win_w=1.72, win_h=2.45, balcony=True)
    brass_lantern(w, 18.55, BASE_Y + 3.15, d=0.14)

    # --- Bay 5 (u=23.6..28.4): NW Corner (SE 37th & Hawthorne) Bagdad Pub Entry + Corner Windows
    pub_storefront_window(w, 24.05, 27.65, VEST_Y, v_head=Y_GF_TOP - 0.45, panels=3, awning=True, striped=False)
    moorish_arched_window(w, 25.85, BASE_Y + 5.35, win_w=1.65, win_h=2.45, balcony=True)
    brass_lantern(w, 23.55, BASE_Y + 3.15, d=0.14)
    # Corner terracotta cypress planter near 37th & Hawthorne
    cp = w.p(27.95, 0.0, 0.45)
    cypress_planter((cp[0], dem(cp[0], cp[2]) + WALK_LIFT, cp[2]), height=2.75, planter_col=PLANTER_TERRA)

    # --- Continuous Upper 3D Moorish Blind-Arcade Cornice & Red-Brown Spanish Barrel-Tile Roof Eaves!
    moorish_arcade_cornice(w, 0.10, 10.30, Y_FRONT_EAVE - 1.25, Y_FRONT_EAVE - 0.08, d_wall=0.0, pitch=0.72)
    moorish_arcade_cornice(w, 18.90, w.L - 0.10, Y_FRONT_EAVE - 1.25, Y_FRONT_EAVE - 0.08, d_wall=0.0, pitch=0.72)
    moorish_arcade_cornice(w, 10.35, 18.85, Y_FRONT_CROWN - 1.20, Y_FRONT_CROWN - 0.10, d_wall=0.12, pitch=0.72)

    barrel_tile_eave(w, -0.35, 10.25, Y_FRONT_EAVE - 0.06, Y_FRONT_RIDGE, out=0.88, back=-1.55, tile_pitch=0.45, gutter=True, rafters=True)
    barrel_tile_eave(w, 18.95, w.L + 0.45, Y_FRONT_EAVE - 0.06, Y_FRONT_RIDGE, out=0.88, back=-1.55, tile_pitch=0.45, gutter=True, rafters=True)
    # Terracotta vertical downspouts & chimney stack (like bldg_1S1E01DA-12300-B1.jpg!)
    downspout(w, 5.50, BASE_Y + 0.15, Y_FRONT_EAVE - 0.10, d=0.10)
    downspout(w, 23.30, BASE_Y + 0.15, Y_FRONT_EAVE - 0.10, d=0.10)
    w.b("Bagdad_TerracottaTrim", 6.45, 7.05, BASE_Y + 8.35, Y_FRONT_RIDGE + 0.85, -0.25, 0.30, TERRA_GUTTER, uv=TT_WOOD)


def build_west_37th_ave():
    """West elevation along SE 37th Ave (50.41 m long): Backstage Bar bays, tall Auditorium arches, Stage Wing & Fly-Tower!"""
    global OBJ
    OBJ = "Bagdad_West37th"
    w = Wall(FP_NW, FP_SW)  # u=0 at Hawthorne NW corner, u=50.41 at South alley SW corner

    # --- Zone A (u=0.0..24.5): 2-Story Backstage Bar & Pub Wing along SE 37th Ave
    w.q("Bagdad_Stucco", 0.0, Z_BAR_WING_END, Y_SUB, Y_FRONT_EAVE, 0.0, STUCCO, grime=True)
    # Structural Moorish pilasters dividing 37th Ave wing into 5 balanced bays
    pil_us = [0.35, 5.2, 10.0, 14.8, 19.6, 24.4]
    for u_p in pil_us:
        w.b("Bagdad_Stucco", u_p - 0.34, u_p + 0.34, Y_SUB, Y_FRONT_EAVE - 1.25, 0.0, 0.14, STUCCO, top=False, grime=True)
        w.b("Bagdad_Stucco", u_p - 0.40, u_p + 0.40, Y_SUB, BASE_Y + 0.80, 0.0, 0.18, STUCCO_DARK, bottom=False)
    w.b("Bagdad_Stucco", 0.0, Z_BAR_WING_END, Y_GF_TOP - 0.10, Y_GF_TOP + 0.16, 0.0, 0.14, STUCCO_WARM)

    # Ground-floor Backstage Bar storefronts & side entry along SE 37th Ave
    fl_w = lambda u: dem(*w.p(u, 0.0, 0.0)[0::2]) + WALK_LIFT
    pub_storefront_window(w, 0.85, 4.70, fl_w(2.8), v_head=Y_GF_TOP - 0.45, panels=3, awning=True, striped=True)
    pub_storefront_window(w, 5.65, 9.55, fl_w(7.6), v_head=Y_GF_TOP - 0.45, panels=3, awning=True, striped=True)
    # Backstage Bar iconic twin terracotta arched side entry doors + cypress planters!
    twin_terracotta_arched_doors(w, 12.40, fl_w(12.4), total_w=3.70, d=0.0, planters=True)
    pub_storefront_window(w, 15.25, 19.15, fl_w(17.2), v_head=Y_GF_TOP - 0.45, panels=3, awning=True, striped=False)
    # Bay 5 (19.9..24.0): historic service alcove / secondary pub window + brass lanterns
    pub_storefront_window(w, 20.10, 23.85, fl_w(22.0), v_head=Y_GF_TOP - 0.55, panels=3, awning=True, striped=True)
    for ul in (5.2, 10.0, 14.8, 19.6):
        brass_lantern(w, ul, BASE_Y + 3.05, d=0.14)

    # Second-floor Backstage Bar Moorish arched windows with wrought-iron Juliet balconies
    for idx, uc in enumerate((2.78, 7.60, 12.40, 17.20, 22.00)):
        if idx == 2:
            terracotta_casement_window(w, uc, BASE_Y + 5.35, win_w=1.35, win_h=1.75, d=0.0)
        else:
            moorish_arched_window(w, uc, BASE_Y + 5.35, win_w=1.55, win_h=2.35, balcony=(idx in (0, 1, 3)))
        terracotta_medallion(w, pil_us[idx + 1], BASE_Y + 8.35, r=0.32, d=0.14)

    # 3D Moorish blind-arcade cornice & overhanging Spanish barrel-tile eaves along 37th Ave 2-story wing
    moorish_arcade_cornice(w, 0.15, Z_BAR_WING_END - 0.10, Y_FRONT_EAVE - 1.25, Y_FRONT_EAVE - 0.08, d_wall=0.0, pitch=0.72)
    barrel_tile_eave(w, -0.45, Z_BAR_WING_END + 0.20, Y_FRONT_EAVE - 0.06, Y_FRONT_RIDGE, out=0.84, back=-1.45, tile_pitch=0.46, gutter=True, rafters=True)
    downspout(w, 10.25, BASE_Y + 0.10, Y_FRONT_EAVE - 0.10, d=0.10)
    downspout(w, 24.15, BASE_Y + 0.10, Y_FRONT_EAVE - 0.10, d=0.10)

    # --- Zone B (u=24.5..40.5): Towering 14.5 m Main Theater Auditorium Side Wall along SE 37th Ave
    w.q("Bagdad_Stucco", Z_BAR_WING_END, Z_AUD_END, Y_SUB, Y_AUD_EAVE, 0.0, STUCCO, grime=True)
    # Recessed grand blind Moorish arches & stepped buttress pilasters (3 monumental bays!)
    aud_pils = [24.5, 29.8, 35.1, 40.4]
    for up_i in aud_pils:
        w.b("Bagdad_Stucco", up_i - 0.42, up_i + 0.42, Y_SUB, Y_AUD_EAVE - 1.35, 0.0, 0.22, STUCCO, top=False, grime=True)
        w.b("Bagdad_Stucco", up_i - 0.48, up_i + 0.48, Y_SUB, BASE_Y + 1.10, 0.0, 0.26, STUCCO_DARK, bottom=False)
    for bi in range(3):
        ba, bb = aud_pils[bi] + 0.65, aud_pils[bi + 1] - 0.65
        bm = (ba + bb) * 0.5
        # Recessed tall blind Moorish niche panel + terracotta medallion crown
        w.b("Bagdad_Stucco", ba - 0.15, ba + 0.12, BASE_Y + 2.8, BASE_Y + 10.6, 0.0, 0.12, STUCCO_WARM)
        w.b("Bagdad_Stucco", bb - 0.12, bb + 0.15, BASE_Y + 2.8, BASE_Y + 10.6, 0.0, 0.12, STUCCO_WARM)
        w.b("Bagdad_Stucco", ba - 0.15, bb + 0.15, BASE_Y + 10.5, BASE_Y + 10.9, 0.0, 0.14, STUCCO_WARM)
        terracotta_medallion(w, bm, BASE_Y + 9.45, r=0.52, d=0.04)
        # Theater emergency exit double terracotta/steel doors in center auditorium bay + red glowing EXIT sign
        if bi == 1:
            v_ex = fl_w(bm)
            w.b("Bagdad_TerracottaTrim", bm - 1.05, bm + 1.05, v_ex, v_ex + 2.45, -0.08, 0.06, TERRA_DOOR, uv=TT_DOOR_PANEL)
            w.b("Bagdad_Metal", bm - 0.34, bm + 0.34, v_ex + 2.58, v_ex + 2.88, 0.0, 0.10, IRON_BLACK)
            w.q("Bagdad_MarqueeEmissive", bm - 0.28, bm + 0.28, v_ex + 2.63, v_ex + 2.83, 0.106, WHITE, SW["exit_red"])
            brass_lantern(w, bm - 1.35, v_ex + 2.45, d=0.02)
            brass_lantern(w, bm + 1.35, v_ex + 2.45, d=0.02)
    # Auditorium upper blind-arcade cornice & red Spanish barrel-tile eave at 14.5 m!
    moorish_arcade_cornice(w, Z_BAR_WING_END + 0.10, Z_AUD_END - 0.10, Y_AUD_EAVE - 1.35, Y_AUD_EAVE - 0.10, d_wall=0.0, pitch=0.78)
    barrel_tile_eave(w, Z_BAR_WING_END - 0.10, Z_AUD_END + 0.20, Y_AUD_EAVE - 0.08, Y_AUD_EAVE + 0.85, out=0.80, back=-1.35, tile_pitch=0.56, gutter=True, rafters=True)

    # --- Zone C (u=40.5..50.41): West Stage-Wing Shoulder (11.4 m) stepping up to the 20.1 m Fly-Tower!
    w.q("Bagdad_Stucco", Z_AUD_END, w.L, Y_SUB, Y_WING_TOP, 0.0, STUCCO, grime=True)
    w.b("Bagdad_Stucco", w.L - 0.55, w.L + 0.02, Y_SUB, Y_WING_TOP, 0.0, 0.18, STUCCO, top=False)
    # Stage-wing high service window + fire department standpipe detail
    terracotta_casement_window(w, 45.4, BASE_Y + 5.6, win_w=1.35, win_h=1.80, d=0.0)
    # Red fire-department siamese standpipe connection (great Station9FMA firefighter detail!)
    v_fd = fl_w(42.2)
    cyl("Bagdad_Metal", w.p(42.2, v_fd, 0.22), w.p(42.2, v_fd + 0.85, 0.22), 0.06, 0.06, 6, srgb(186, 30, 28))
    cyl("Bagdad_Metal", w.p(42.06, v_fd + 0.72, 0.22), w.p(42.34, v_fd + 0.72, 0.22), 0.055, 0.055, 5, BRASS)
    barrel_tile_eave(w, Z_AUD_END - 0.05, w.L + 0.35, Y_WING_TOP - 0.06, Y_WING_TOP + 0.65, out=0.68, back=-1.20, tile_pitch=0.54, gutter=True, rafters=False)


def build_east_and_south():
    """East side elevation (50.41 m) + South rear alley & stage fly-tower rear wall with 1927 fire escape."""
    global OBJ
    OBJ = "Bagdad_EastSouth"

    # --- East Elevation (SE -> NE: u=0 is South alley SE corner, u=50.41 is Hawthorne NE corner)
    we = Wall(FP_SE, FP_NE)
    u_aud_s = FP_D - Z_AUD_END        # 9.91 m from SE corner
    u_aud_n = FP_D - Z_AUD_START      # 36.81 m from SE corner
    u_front = FP_D - Z_FRONT_END      # 36.41 m from SE corner

    # Stage-wing east shoulder (u=0 .. u_aud_s, height Y_WING_TOP)
    we.q("Bagdad_Stucco", 0.0, u_aud_s, Y_SUB, Y_WING_TOP, 0.0, STUCCO, grime=True)
    barrel_tile_eave(we, -0.30, u_aud_s + 0.10, Y_WING_TOP - 0.06, Y_WING_TOP + 0.65, out=0.62, back=-1.10, tile_pitch=0.60, gutter=False, rafters=False)
    # Auditorium east wall (u_aud_s .. u_aud_n, height Y_AUD_EAVE)
    we.q("Bagdad_Stucco", u_aud_s, u_aud_n, Y_SUB, Y_AUD_EAVE, 0.0, STUCCO, grime=True)
    for u_p in np.linspace(u_aud_s + 0.5, u_aud_n - 0.5, 5):
        we.b("Bagdad_Stucco", u_p - 0.36, u_p + 0.36, Y_SUB, Y_AUD_EAVE - 1.25, 0.0, 0.18, STUCCO, top=False, grime=True)
    moorish_arcade_cornice(we, u_aud_s + 0.1, u_aud_n - 0.1, Y_AUD_EAVE - 1.30, Y_AUD_EAVE - 0.10, d_wall=0.0, pitch=1.02)
    barrel_tile_eave(we, u_aud_s - 0.10, u_aud_n + 0.10, Y_AUD_EAVE - 0.08, Y_AUD_EAVE + 0.85, out=0.72, back=-1.30, tile_pitch=0.64, gutter=True, rafters=False)
    # Front 2-story block east wall (u_front .. FP_D, height Y_FRONT_EAVE)
    we.q("Bagdad_Stucco", u_front, we.L, Y_SUB, Y_FRONT_EAVE, 0.0, STUCCO, grime=True)
    for uc in (u_front + 4.5, u_front + 9.8):
        terracotta_casement_window(we, uc, BASE_Y + 5.35, win_w=1.28, win_h=1.72, d=0.0)
    moorish_arcade_cornice(we, u_front + 0.1, we.L - 0.1, Y_FRONT_EAVE - 1.25, Y_FRONT_EAVE - 0.08, d_wall=0.0, pitch=0.92)
    barrel_tile_eave(we, u_front - 0.1, we.L + 0.35, Y_FRONT_EAVE - 0.06, Y_FRONT_RIDGE, out=0.78, back=-1.40, tile_pitch=0.52, gutter=True, rafters=False)

    # --- South Rear Alley Wall (SW -> SE: u=0 at SW corner, u=28.40 at SE corner)
    ws = Wall(FP_SW, FP_SE)
    # Flanking stage-wing rear walls (u=0..FLY_X0 and FLY_X1..FP_W, height Y_WING_TOP)
    ws.q("Bagdad_Stucco", 0.0, FLY_X0, Y_SUB, Y_WING_TOP, 0.0, STUCCO, grime=True)
    ws.q("Bagdad_Stucco", FLY_X1, ws.L, Y_SUB, Y_WING_TOP, 0.0, STUCCO, grime=True)
    # Tall center fly-tower south rear wall (u=FLY_X0..FLY_X1, height Y_FLY_TOP = 20.1 m!)
    ws.q("Bagdad_Stucco", FLY_X0, FLY_X1, Y_SUB, Y_FLY_TOP, 0.0, STUCCO, grime=True)
    for up_f in (FLY_X0 + 0.45, FLY_X0 + 7.2, FLY_X1 - 7.2, FLY_X1 - 0.45):
        ws.b("Bagdad_Stucco", up_f - 0.42, up_f + 0.42, Y_SUB, Y_FLY_TOP - 1.20, 0.0, 0.22, STUCCO, top=False, grime=True)
    # Tall double stage-loading dock doors + steel lintel + rear gooseneck lamp
    v_alley = dem(*ws.p(ws.L * 0.5, 0.0, 0.0)[0::2]) + 0.12
    ws.b("Bagdad_Metal", 11.4, 15.8, v_alley, v_alley + 3.85, -0.10, 0.06, mul(TERRA_DOOR, 0.85))
    ws.b("Bagdad_Metal", 11.1, 16.1, v_alley + 3.85, v_alley + 4.15, -0.10, 0.22, IRON_BLACK)
    ws.b("Bagdad_Metal", 13.55, 13.65, v_alley, v_alley + 3.85, 0.04, 0.10, IRON_BLACK, top=False, bottom=False)
    brass_lantern(ws, 13.6, v_alley + 4.45, d=0.05)

    # Authentic 1927 Rear Wrought-Iron Zigzag Fire Escape (2 balconies + diagonal stairs!)
    fe_u0, fe_u1 = 17.6, 22.8
    for lvl_v in (BASE_Y + 5.6, BASE_Y + 10.6):
        # Grated steel balcony deck + steel support brackets + handrail posts
        ws.b("Bagdad_Metal", fe_u0, fe_u1, lvl_v - 0.08, lvl_v + 0.04, 0.0, 1.05, IRON_BLACK)
        ws.b("Bagdad_Metal", fe_u0, fe_u1, lvl_v + 1.02, lvl_v + 1.08, 0.98, 1.05, IRON_BLACK)
        ws.b("Bagdad_Metal", fe_u0, fe_u1, lvl_v + 0.52, lvl_v + 0.57, 0.99, 1.04, IRON_BLACK)
        for su in np.linspace(fe_u0, fe_u1, 6):
            ws.b("Bagdad_Metal", su - 0.025, su + 0.025, lvl_v + 0.04, lvl_v + 1.06, 0.99, 1.04, IRON_BLACK, ends=False, top=False)
        for su in (fe_u0 + 0.4, (fe_u0 + fe_u1) * 0.5, fe_u1 - 0.4):
            cyl("Bagdad_Metal", ws.p(su, lvl_v - 0.08, 0.98), ws.p(su, lvl_v - 1.15, 0.02), 0.035, 0.035, 4, IRON_BLACK, cap=False)
        # Fire-exit door onto balcony
        ws.b("Bagdad_TerracottaTrim", fe_u0 + 0.4, fe_u0 + 1.55, lvl_v, lvl_v + 2.20, -0.05, 0.05, TERRA_DOOR, uv=TT_DOOR_PANEL)
    # Zigzag diagonal steel stair stringers + treads between ground, level 1, and level 2
    for (ua, va, ub, vb, ds) in (
        (fe_u1 - 0.4, v_alley + 1.1, fe_u0 + 0.6, BASE_Y + 5.6, 0.85),
        (fe_u0 + 0.6, BASE_Y + 5.6, fe_u1 - 0.4, BASE_Y + 10.6, 0.85),
    ):
        for off in (-0.28, 0.28):
            cyl("Bagdad_Metal", ws.p(ua, va, ds + off), ws.p(ub, vb, ds + off), 0.04, 0.04, 4, IRON_BLACK, cap=False)
            cyl("Bagdad_Metal", ws.p(ua, va + 0.95, ds + off), ws.p(ub, vb + 0.95, ds + off), 0.025, 0.025, 4, IRON_BLACK, cap=False)
        for si in range(9):
            f = (si + 0.5) / 9.0
            us, vs = ua + (ub - ua) * f, va + (vb - va) * f
            ws.b("Bagdad_Metal", us - 0.16, us + 0.16, vs - 0.03, vs + 0.02, ds - 0.28, ds + 0.28, IRON_BLACK)


def build_auditorium_and_flytower():
    """Tall 1927 auditorium roof, clerestory rise, iconic 20.1 m stage fly-tower with 'McMENAMINS BAGDAD' ghost-sign murals,
    stage smoke-hatch cupola, and rooftop mechanical units."""
    global OBJ
    OBJ = "Bagdad_AudFlyTower"

    # --- 1. Flat Built-Up Roof Deck over Front 2-Story Block (z=0.5..Z_AUD_START, y=Y_FRONT_EAVE + 0.15)
    p00, p10 = fp(0.5, 0.5), fp(FP_W - 0.5, 0.5)
    p11, p01 = fp(FP_W - 0.5, Z_AUD_START + 0.2), fp(0.5, Z_AUD_START + 0.2)
    y_fr = Y_FRONT_EAVE + 0.15
    quad("Bagdad_Stucco", [(p01[0], y_fr, p01[1]), (p11[0], y_fr, p11[1]), (p10[0], y_fr, p10[1]), (p00[0], y_fr, p00[1])], ROOF_TAR)
    # Also Backstage Bar west wing roof strip (x=0.5..5.0, z=Z_AUD_START..Z_BAR_WING_END)
    # Notice: auditorium rises full-width from Z_AUD_START..Z_AUD_END, with West lower wing projecting from 0..Z_BAR_WING_END!
    # So auditorium rises cleanly above the front block at Z_AUD_START (full width 28.4 m)!

    # North-facing auditorium clerestory gable wall rising at Z_AUD_START from Y_FRONT_EAVE up to Y_AUD_EAVE / Y_AUD_RIDGE!
    w_an = Wall(fp(FP_W, Z_AUD_START), fp(0.0, Z_AUD_START))  # faces NORTH toward Hawthorne!
    w_an.q("Bagdad_Stucco", 0.0, w_an.L, Y_FRONT_EAVE - 0.3, Y_AUD_EAVE, 0.0, STUCCO, grime=True)
    # Pitched gable triangle on north face of auditorium
    face("Bagdad_Stucco", [w_an.p(0.0, Y_AUD_EAVE, 0.0), w_an.p(w_an.L, Y_AUD_EAVE, 0.0), w_an.p(w_an.L * 0.5, Y_AUD_RIDGE, 0.0)], [(0, 0), (5, 0), (2.5, 0.8)], STUCCO)
    moorish_arcade_cornice(w_an, 0.4, w_an.L - 0.4, Y_AUD_EAVE - 1.35, Y_AUD_EAVE - 0.10, d_wall=0.0, pitch=1.02)
    # West auditorium upper clerestory wall above the 2-story Backstage Bar wing (z=Z_AUD_START..Z_BAR_WING_END)
    w_aw_up = Wall(fp(0.0, Z_AUD_START), fp(0.0, Z_BAR_WING_END))
    w_aw_up.q("Bagdad_Stucco", 0.0, w_aw_up.L, Y_FRONT_EAVE - 0.2, Y_AUD_EAVE, 0.0, STUCCO, grime=True)
    moorish_arcade_cornice(w_aw_up, 0.2, w_aw_up.L - 0.2, Y_AUD_EAVE - 1.35, Y_AUD_EAVE - 0.10, d_wall=0.0, pitch=0.92)
    barrel_tile_eave(w_aw_up, -0.1, w_aw_up.L + 0.1, Y_AUD_EAVE - 0.08, Y_AUD_EAVE + 0.85, out=0.80, back=-1.35, tile_pitch=0.58, gutter=True, rafters=True)

    # Wide pitched auditorium roof slopes (West slope & East slope meeting at Y_AUD_RIDGE)
    xm = FP_W * 0.5
    nw_a, ne_a = fp(0.0, Z_AUD_START), fp(FP_W, Z_AUD_START)
    sw_a, se_a = fp(0.0, Z_AUD_END), fp(FP_W, Z_AUD_END)
    rn_a, rs_a = fp(xm, Z_AUD_START), fp(xm, Z_AUD_END)
    # West pitched slope (faces up & west)
    quad("Bagdad_SpanishTile", [(sw_a[0], Y_AUD_EAVE, sw_a[1]), (rs_a[0], Y_AUD_RIDGE, rs_a[1]), (rn_a[0], Y_AUD_RIDGE, rn_a[1]), (nw_a[0], Y_AUD_EAVE, nw_a[1])], mul(TILE_RED, 0.92))
    # East pitched slope (faces up & east)
    quad("Bagdad_SpanishTile", [(rs_a[0], Y_AUD_RIDGE, rs_a[1]), (se_a[0], Y_AUD_EAVE, se_a[1]), (ne_a[0], Y_AUD_EAVE, ne_a[1]), (rn_a[0], Y_AUD_RIDGE, rn_a[1])], mul(TILE_RED, 0.92))
    # Terracotta ridge cap beam along the auditorium crest
    cyl("Bagdad_SpanishTile", (rn_a[0], Y_AUD_RIDGE + 0.08, rn_a[1]), (rs_a[0], Y_AUD_RIDGE + 0.08, rs_a[1]), 0.18, 0.18, 5, TILE_RED, cap=True)
    # South auditorium gable wall meeting the towering fly-tower
    w_as = Wall(fp(0.0, Z_AUD_END), fp(FP_W, Z_AUD_END))
    w_as.q("Bagdad_Stucco", 0.0, FLY_X0 + 0.1, Y_WING_TOP - 0.3, Y_AUD_EAVE, 0.0, STUCCO)
    w_as.q("Bagdad_Stucco", FLY_X1 - 0.1, FP_W, Y_WING_TOP - 0.3, Y_AUD_EAVE, 0.0, STUCCO)

    # --- 2. Flanking Stage-Wing Roofs (West & East of Fly-Tower at Y_WING_TOP)
    for x0, x1 in ((0.0, FLY_X0 + 0.1), (FLY_X1 - 0.1, FP_W)):
        a, b, c, d = fp(x0, Z_AUD_END), fp(x1, Z_AUD_END), fp(x1, Z_FLY_END), fp(x0, Z_FLY_END)
        quad("Bagdad_Stucco", [(d[0], Y_WING_TOP, d[1]), (c[0], Y_WING_TOP, c[1]), (b[0], Y_WING_TOP, b[1]), (a[0], Y_WING_TOP, a[1])], ROOF_TAR)

    # --- 3. Iconic 20.1 m (66 ft) Vertical Stage Fly-Tower!
    fnw, fne = fp(FLY_X0, Z_AUD_END), fp(FLY_X1, Z_AUD_END)
    fse, fsw = fp(FLY_X1, Z_FLY_END), fp(FLY_X0, Z_FLY_END)
    w_fn = Wall(fne, fnw)   # North wall (faces Hawthorne over the auditorium roof!)
    w_fw = Wall(fnw, fsw)   # West wall (faces SE 37th Ave — GIANT GHOST-SIGN MURAL!)
    w_fe = Wall(fse, fne)   # East wall (faces SE 38th — GIANT GHOST-SIGN MURAL!)
    w_fs = Wall(fsw, fse)   # South wall (upper cornice & coping above south wall built earlier)

    # Fly-tower walls (North, West, East — South wall already built from Y_SUB..Y_FLY_TOP)
    w_fn.q("Bagdad_Stucco", 0.0, w_fn.L, Y_AUD_EAVE - 0.5, Y_FLY_TOP, 0.0, STUCCO, grime=True)
    w_fw.q("Bagdad_Stucco", 0.0, w_fw.L, Y_WING_TOP - 0.4, Y_FLY_TOP, 0.0, STUCCO, grime=True)
    w_fe.q("Bagdad_Stucco", 0.0, w_fe.L, Y_WING_TOP - 0.4, Y_FLY_TOP, 0.0, STUCCO, grime=True)

    # Corner Moorish pilasters on fly-tower
    for wf in (w_fn, w_fw, w_fe):
        for u_p in (0.42, wf.L - 0.42):
            wf.b("Bagdad_Stucco", u_p - 0.42, u_p + 0.42, Y_WING_TOP - 0.2, Y_FLY_TOP - 1.15, 0.0, 0.20, STUCCO, top=False)

    # GIANT HISTORIC "McMENAMINS BAGDAD" GHOST-SIGN MURALS on BOTH West (37th Ave) & East Fly-Tower Walls!
    for wf in (w_fw, w_fe):
        wf.q("Bagdad_MuralGhost", 0.90, wf.L - 0.90, BASE_Y + 12.25, BASE_Y + 18.45, 0.035, WHITE, MURAL_FULL)
    # Also subtle Moorish blind-arcade frieze & terracotta Spanish tile coping around ALL 4 sides of the 20.1 m fly-tower!
    for wf in (w_fn, w_fw, w_fs, w_fe):
        moorish_arcade_cornice(wf, 0.25, wf.L - 0.25, Y_FLY_TOP - 1.25, Y_FLY_TOP - 0.14, d_wall=0.0, pitch=1.05)
        barrel_tile_eave(wf, -0.25, wf.L + 0.25, Y_FLY_TOP - 0.10, Y_FLY_TOP + 0.34, out=0.42, back=-0.55, tile_pitch=0.68, gutter=False, rafters=False, end_caps=False)

    # Fly-tower flat roof deck + Stage Smoke-Hatch Louver Cupola Penthouse!
    quad("Bagdad_Stucco", [(fsw[0], Y_FLY_TOP - 0.12, fsw[1]), (fse[0], Y_FLY_TOP - 0.12, fse[1]), (fne[0], Y_FLY_TOP - 0.12, fne[1]), (fnw[0], Y_FLY_TOP - 0.12, fnw[1])], ROOF_TAR)
    fc = fp(FP_W * 0.5, (Z_AUD_END + Z_FLY_END) * 0.5)
    box("Bagdad_Stucco", (fc[0], Y_FLY_TOP + 0.52, fc[1]), (5.8, 1.12, 4.2), STUCCO_WARM, BUILDING_YAW, "b")
    box("Bagdad_Metal", (fc[0], Y_FLY_TOP + 1.12, fc[1]), (6.2, 0.14, 4.6), TERRA_GUTTER, BUILDING_YAW, "")
    # Louver bands on smoke-hatch cupola
    for off in (-0.22, 0.08, 0.36):
        box("Bagdad_Metal", (fc[0], Y_FLY_TOP + 0.52 + off, fc[1]), (5.88, 0.10, 4.28), IRON_BLACK, BUILDING_YAW, "tb")

    # Rooftop HVAC units & exhaust vents tucked behind the front parapet on the 2-story flat roof
    for (hx, hz, sx, sz) in ((6.2, 6.8, 2.6, 1.9), (14.5, 8.2, 3.2, 2.2), (22.4, 7.2, 2.4, 1.8)):
        hp = fp(hx, hz)
        box("Bagdad_Metal", (hp[0], y_fr + 0.62, hp[1]), (sx, 1.24, sz), GALV_METAL, BUILDING_YAW, "b")
        cyl("Bagdad_Metal", (hp[0], y_fr + 1.24, hp[1]), (hp[0], y_fr + 1.44, hp[1]), 0.48, 0.48, 8, IRON_BLACK)


# =============================================================================
# BAGDAD_MARKERS COLLIDERS (JOLT LAYER-2 WALLS + WALKABLE TERRAZZO VESTIBULE)
# =============================================================================
MARK = []


def add_marker(name, pos, yaw, scale):
    MARK.append((name, tuple(pos), np.array(Matrix.Rotation(yaw, 3, "Y")), tuple(scale)))


def add_fp_box(name, x0, x1, y0, y1, z0, z1):
    cx, cz = fp((x0 + x1) * 0.5, (z0 + z1) * 0.5)
    add_marker(name, (cx, (y0 + y1) * 0.5, cz), BUILDING_YAW, (abs(x1 - x0), abs(y1 - y0), abs(z1 - z0)))


def build_colliders():
    """Exact Jolt Layer-2 BOX_* wall colliders (front block + auditorium + fly-tower) & FLOOR_* terrazzo vestibule."""
    # Note: North wall u runs East(0)->West(28.4), so footprint x = FP_W - u!
    vest_x0 = FP_W - 18.05   # 10.35 m from 37th Ave
    vest_x1 = FP_W - 11.15   # 17.25 m from 37th Ave
    vest_d = 3.75

    # Front 2-story block split cleanly around walkable recessed terrazzo vestibule
    add_fp_box("BOX_FRONT_WEST", 0.0, vest_x0, Y_SUB, Y_FRONT_RIDGE, 0.0, Z_FRONT_END)
    add_fp_box("BOX_FRONT_EAST", vest_x1, FP_W, Y_SUB, Y_FRONT_RIDGE, 0.0, Z_FRONT_END)
    add_fp_box("BOX_FRONT_VEST_BACK", vest_x0, vest_x1, Y_SUB, Y_FRONT_RIDGE, vest_d, Z_FRONT_END)
    add_fp_box("BOX_FRONT_VEST_UPPER", vest_x0, vest_x1, Y_GF_TOP, Y_FRONT_CROWN, 0.0, vest_d)
    # Octagonal ticket booth center collider in vestibule (walkable around both sides!)
    tbc = (vest_x0 + vest_x1) * 0.5
    add_fp_box("BOX_TICKET_BOOTH", tbc - 0.88, tbc + 0.88, VEST_Y, VEST_Y + 3.10, 1.58 - 0.88, 1.58 + 0.88)

    # Walkable terrazzo entry vestibule floor collider
    add_fp_box("FLOOR_VESTIBULE", vest_x0, vest_x1, VEST_Y - 0.30, VEST_Y, 0.0, vest_d)

    # Main 1927 Theater Auditorium hall
    add_fp_box("BOX_AUDITORIUM", 0.0, FP_W, Y_SUB, Y_AUD_RIDGE, Z_FRONT_END, Z_AUD_END)

    # Towering 20.1 m Stage Fly-Tower + East/West Stage Wings
    add_fp_box("BOX_FLYTOWER", FLY_X0, FLY_X1, Y_SUB, Y_FLY_TOP, Z_AUD_END, Z_FLY_END)
    add_fp_box("BOX_STAGE_WING_WEST", 0.0, FLY_X0, Y_SUB, Y_WING_TOP, Z_AUD_END, Z_FLY_END)
    add_fp_box("BOX_STAGE_WING_EAST", FLY_X1, FP_W, Y_SUB, Y_WING_TOP, Z_AUD_END, Z_FLY_END)


# =============================================================================
# WALK-IN ENTRIES: TERRAZZO STEPS, STOOPS, LOADING-DOCK APRON + THEIR FLOOR_* / RAMP_* MARKERS
# This hero draws no sidewalk of its own, so every threshold is measured against the raw DEM that
# WorldData.sample_height() returns: anything above it gets real risers (<= 0.175 m) or a sloped apron.
# =============================================================================
STEP_MAXR, STEP_TREAD = 0.175, 0.34
ENTRIES = []
ADDED_TRIS = [0]


def _tris():
    return sum(sum(len(f) - 2 for f in b.f) for b in BUCKETS.values())


def wall_box(w, name, u0, u1, v0, v1, d0, d1):
    """Collider box in a wall's frame (u along, v world height, d outward)."""
    p = w.p((u0 + u1) * 0.5, (v0 + v1) * 0.5, (d0 + d1) * 0.5)
    add_marker(name, p, math.atan2(-w.u[2], w.u[0]), (abs(u1 - u0), abs(v1 - v0), abs(d1 - d0)))


def wall_ramp(w, name, u0, u1, d0, v0, d1, v1, t=0.25):
    """Sloped collider whose top face runs exactly from (d0, v0) to (d1, v1) across u0..u1."""
    up = V(0.0, 1.0, 0.0)
    D = w.n * (d1 - d0) + up * (v1 - v0)
    L = float(np.linalg.norm(D))
    ex = D / L
    ey = up - ex * float(up @ ex)
    ey /= np.linalg.norm(ey)
    ez = np.cross(ex, ey)
    c = w.p((u0 + u1) * 0.5, (v0 + v1) * 0.5, (d0 + d1) * 0.5) - ey * (t * 0.5)
    MARK.append((name, tuple(c), np.column_stack([ex, ey, ez]), (L + 0.02, t, abs(u1 - u0))))


def _step_block(w, u0, u1, lo, top, d0, d1):
    """Terrazzo tread on a dark stucco riser block with a brass nosing."""
    quad("Bagdad_AwningTerrazzo", [w.p(u0, top, d1), w.p(u1, top, d1), w.p(u1, top, d0), w.p(u0, top, d0)], WHITE, AT_TERRAZZO)
    w.b("Bagdad_Stucco", u0, u1, lo, top, d0, d1, STUCCO_DARK, top=False, bottom=False)
    w.b("Bagdad_Metal", u0, u1, top - 0.03, top + 0.004, d1 - 0.05, d1 + 0.006, BRASS, ends=False, bottom=False)


def entry_steps(w, name, u0, u1, v_top, depth, label, door, d_door, landing=True):
    """Landing flush with the threshold (or the existing terrazzo when landing=False) + equal risers down to the DEM."""
    t0 = _tris()
    grade = min(dem(*w.p(u, 0.0, d)[0::2]) for u in (u0, (u0 + u1) * 0.5, u1) for d in (depth, depth + 0.45, depth + 1.0))
    rise = v_top - grade
    n = max(1, math.ceil(rise / STEP_MAXR - 1e-9))
    r = rise / n
    lo, bury = grade - 0.22, grade - 0.30
    if landing:
        _step_block(w, u0, u1, lo, v_top, 0.0, depth)
    else:                                                  # riser + nosing on the edge of an existing terrazzo floor
        w.q("Bagdad_Stucco", u0, u1, lo, v_top, depth, STUCCO_DARK)
        w.b("Bagdad_Metal", u0, u1, v_top - 0.03, v_top + 0.004, depth - 0.05, depth + 0.006, BRASS, ends=False, bottom=False)
    wall_box(w, f"FLOOR_{name}_LANDING", u0, u1, bury, v_top, -0.10, depth)
    for k in range(1, n):
        d0 = depth + (k - 1) * STEP_TREAD
        _step_block(w, u0 - 0.03 * k, u1 + 0.03 * k, lo, v_top - k * r, d0, d0 + STEP_TREAD)
        wall_box(w, f"FLOOR_{name}_TREAD{k}", u0 - 0.03 * k, u1 + 0.03 * k, bury, v_top - k * r, d0, d0 + STEP_TREAD)
    reach = depth + max(n * STEP_TREAD, 0.45)
    wall_ramp(w, f"RAMP_{name}", u0, u1, depth, v_top, reach, grade)
    ADDED_TRIS[0] += _tris() - t0
    ENTRIES.append(dict(label=label, w=w, u=door, d=d_door, FL=v_top, grade=grade, rise=rise, reach=reach,
                        how=f"{'landing ' + format(depth, '.2f') + ' m + ' if landing else ''}{n} riser(s) x {r:.3f} m"))


def dock_apron(w, name, u0, u1, v_top, label):
    """Stage loading dock: broom-finished concrete apron sloping (<= 1:8) from the door sill down to the alley DEM."""
    t0 = _tris()
    grade = min(dem(*w.p(u, 0.0, d)[0::2]) for u in (u0, u1) for d in (0.3, 1.2, 2.0))
    rise = v_top - grade
    ap = max(1.2, rise * 8.0)
    quad("Bagdad_Stucco", [w.p(u0, v_top, 0.0), w.p(u0, grade + 0.004, ap), w.p(u1, grade + 0.004, ap), w.p(u1, v_top, 0.0)], STUCCO_DARK)
    face("Bagdad_Stucco", [w.p(u0, grade - 0.02, 0.0), w.p(u0, grade - 0.02, ap), w.p(u0, v_top, 0.0)], [(0, 0), (1, 0), (0, 1)], mul(STUCCO_DARK, 0.88))
    face("Bagdad_Stucco", [w.p(u1, grade - 0.02, 0.0), w.p(u1, v_top, 0.0), w.p(u1, grade - 0.02, ap)], [(0, 0), (0, 1), (1, 0)], mul(STUCCO_DARK, 0.88))
    wall_box(w, f"FLOOR_{name}_SILL", u0, u1, grade - 0.30, v_top, -0.10, 0.05)
    wall_ramp(w, f"RAMP_{name}_APRON", u0, u1, 0.0, v_top, ap, grade)
    ADDED_TRIS[0] += _tris() - t0
    ENTRIES.append(dict(label=label, w=w, u=(u0 + 0.2, u1 - 0.2), d=0.06, FL=v_top, grade=grade, rise=rise, reach=ap,
                        how=f"{ap:.2f} m apron 1:{ap / max(rise, 1e-3):.0f}"))


def build_entries():
    """Every Bagdad doorway: Hawthorne vestibule + lobby doors, bay-2 twin doors, Backstage Bar side entry, exit, dock."""
    global OBJ
    OBJ = "Bagdad_Front"
    w = Wall(FP_NE, FP_NW)
    # Recessed terrazzo vestibule: the floor runs out to d = +0.12; give it a real riser + brass nosing to the DEM
    entry_steps(w, "VEST_STEP", 11.15, 18.05, VEST_Y, 0.12, "Hawthorne vestibule mouth", (11.2, 18.0), 0.0, landing=False)
    for side in (-1, 1):                                   # twin lobby double doors at the back of the vestibule
        dc = 14.6 + side * 1.65
        ENTRIES.append(dict(label=f"lobby doors {'east' if side < 0 else 'west'}", w=w, u=(dc - 0.9, dc + 0.9), d=-3.67,
                            FL=VEST_Y, grade=VEST_Y, rise=0.0, reach=-2.8, how="inside the FLOOR_VESTIBULE terrazzo"))
    # Bay 2 twin terracotta arched doors (flush, proud casings to d = +0.12)
    entry_steps(w, "BAY2_STOOP", 6.30, 10.10, VEST_Y, 0.80, "bay 2 twin terracotta doors", (6.39, 10.01), 0.13)
    OBJ = "Bagdad_West37th"
    ww = Wall(FP_NW, FP_SW)
    fl_w = lambda u: dem(*ww.p(u, 0.0, 0.0)[0::2]) + WALK_LIFT
    entry_steps(ww, "BACKSTAGE_STOOP", 10.55, 14.25, fl_w(12.4), 0.80, "Backstage Bar 37th Ave doors", (10.64, 14.16), 0.13)
    bm = (29.8 + 0.65 + 35.1 - 0.65) * 0.5                  # centre auditorium bay, as in build_west_37th_ave()
    entry_steps(ww, "EXIT_STOOP", bm - 1.25, bm + 1.25, fl_w(bm), 1.00, "auditorium emergency exit", (bm - 1.0, bm + 1.0), 0.07)
    OBJ = "Bagdad_EastSouth"
    ws = Wall(FP_SW, FP_SE)
    dock_apron(ws, "DOCK", 11.2, 16.0, dem(*ws.p(ws.L * 0.5, 0.0, 0.0)[0::2]) + 0.12, "stage loading dock")


def _obb_overlap(ca, Ra, ha, cb, Rb, hb, eps=2e-3):
    axes = [Ra[:, i] for i in range(3)] + [Rb[:, i] for i in range(3)] + [np.cross(Ra[:, i], Rb[:, j]) for i in range(3) for j in range(3)]
    for ax in axes:
        n = float(np.linalg.norm(ax))
        if n < 1e-6:
            continue
        ax = ax / n
        ra = sum(ha[i] * abs(float(ax @ Ra[:, i])) for i in range(3))
        rb = sum(hb[i] * abs(float(ax @ Rb[:, i])) for i in range(3))
        if abs(float(ax @ (cb - ca))) >= ra + rb - eps:
            return False
    return True


def audit_entries():
    """No BOX_* in any doorway (0.9 m in front of the door face); FLOOR_*/RAMP_* under every step of every entry."""
    up = V(0.0, 1.0, 0.0)
    boxes = [(V(*p), np.array(R, float), V(*s) * 0.5, n) for n, p, R, s in MARK if n.startswith("BOX_")]
    walk = [(V(*p), np.array(R, float), V(*s) * 0.5) for n, p, R, s in MARK if n.startswith(("FLOOR_", "RAMP_"))]
    inside = lambda q, c, R, h: all(abs(x) <= h[i] + 1e-4 for i, x in enumerate(R.T @ (q - c)))
    print("  [ENTRY AUDIT v16_hero_bagdad_theater.glb]")
    for e in ENTRIES:
        w, (u0, u1), d, FL = e["w"], e["u"], e["d"], e["FL"]
        zc = w.p((u0 + u1) * 0.5, FL + 1.0, d + 0.455)
        zh = V((u1 - u0) * 0.5 - 0.02, 0.95, 0.45)
        for c, R, h, n in boxes:
            assert not _obb_overlap(c, R, h, zc, np.column_stack([w.u, up, w.n]), zh), f"{n} blocks the {e['label']}"
        lo_v, hi_v = min(FL, e["grade"]) - 0.12, max(FL, e["grade"]) + 0.05
        for dd in np.linspace(d + 0.03, e["reach"] - 0.03, 4):
            for uu in (u0 + 0.05, (u0 + u1) * 0.5, u1 - 0.05):
                base = w.p(uu, 0.0, dd)
                assert any(inside(base + up * y, c, R, h) for y in np.linspace(lo_v, hi_v, 9) for c, R, h in walk), \
                    f"no FLOOR_/RAMP_ under the {e['label']} at u={uu:.2f} d={dd:.2f}"
        print(f"    {e['label']:<30s} threshold {FL:.3f}  DEM {e['grade']:.3f}  rise {e['rise']:+.3f}  -> {e['how']}")

# =============================================================================
# BLENDER OBJECT ASSEMBLY, GLB EXPORT & VERIFICATION
# =============================================================================
def to_objects(mats):
    TO_B = Matrix(((1, 0, 0), (0, 0, -1), (0, 1, 0)))
    sc = bpy.context.scene.collection
    stats = {}
    for name in sorted({k[0] for k in BUCKETS}):
        keys = [k for k in BUCKETS if k[0] == name]
        v, f, uv, c, s, mi = [], [], [], [], [], []
        for idx, k in enumerate(keys):
            b = BUCKETS[k]
            off = len(v)
            v += b.v
            f += [tuple(i + off for i in q) for q in b.f]
            uv += b.uv
            c += b.c
            s += b.s
            mi += [idx] * len(b.f)
            stats[k[1]] = stats.get(k[1], 0) + sum(len(q) - 2 for q in b.f)
        me = bpy.data.meshes.new(name)
        me.from_pydata([(p[0], -p[2], p[1]) for p in v], [], f)
        for k in keys:
            me.materials.append(mats[k[1]])
        me.polygons.foreach_set("material_index", mi)
        me.polygons.foreach_set("use_smooth", s)
        li = np.empty(len(me.loops), int)
        me.loops.foreach_get("vertex_index", li)
        ul = me.uv_layers.new(name="UVMap")
        ul.data.foreach_set("uv", np.array(uv, float)[li].ravel())
        ca = me.color_attributes.new("Color", "FLOAT_COLOR", "POINT")
        ca.data.foreach_set("color", np.array(c, float).ravel())
        me.color_attributes.active_color = ca
        me.validate()
        me.update()
        ob = bpy.data.objects.new(name, me)
        sc.objects.link(ob)

    root = bpy.data.objects.new("Bagdad_Markers", None)
    sc.objects.link(root)
    for n, p, R, sca in MARK:
        e = bpy.data.objects.new(n, None)
        sc.objects.link(e)
        e.parent = root
        r = TO_B @ Matrix(np.array(R).tolist()) @ TO_B.transposed()
        e.matrix_world = Matrix.Translation(TO_B @ Vector(p)) @ r.to_4x4() @ Matrix.Diagonal((sca[0], sca[2], sca[1], 1.0))
    return stats


def check_bounds(lo, hi):
    assert -261.2 <= lo[0] <= -258.4 and -231.0 <= hi[0] <= -228.5, f"X bounds out of spec: {lo[0]:.2f}..{hi[0]:.2f}"
    assert 47.5 <= lo[1] <= 49.0 and 68.8 <= hi[1] <= 71.5, f"Y bounds out of spec: {lo[1]:.2f}..{hi[1]:.2f}"
    assert -151.6 <= lo[2] <= -149.4 and -97.0 <= hi[2] <= -94.0, f"Z bounds out of spec: {lo[2]:.2f}..{hi[2]:.2f}"


def check_marker_counts():
    cnt = {k: sum(m[0].startswith(k + "_") for m in MARK) for k in ("BOX", "FLOOR", "RAMP")}
    assert len({m[0] for m in MARK}) == len(MARK) == sum(cnt.values()), f"duplicate or unknown marker names {cnt}"
    assert cnt["BOX"] >= 6 and cnt["FLOOR"] >= 6 and cnt["RAMP"] >= 5, cnt
    return cnt


def check_mesh():
    """Finite vertices and no zero-area triangle in any bucket; returns (triangles, lo, hi)."""
    tris, lo, hi = 0, np.full(3, 1e9), np.full(3, -1e9)
    for key, b in BUCKETS.items():
        v = np.array(b.v, float)
        assert np.isfinite(v).all() and np.isfinite(np.array(b.uv, float)).all(), f"non-finite data in {key}"
        t = np.array([(f[0], f[i], f[i + 1]) for f in b.f for i in range(1, len(f) - 1)])
        area = np.linalg.norm(np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]]), axis=1) * 0.5
        assert area.min() > 1e-7, f"{int((area <= 1e-7).sum())} degenerate triangles in {key}"
        tris, lo, hi = tris + len(t), np.minimum(lo, v.min(0)), np.maximum(hi, v.max(0))
    return tris, lo, hi


LETTER_TRIS = 738                      # B-A-G-D-A-D channel letters x 2 faces, measured on the exported GLB


def dry_run():
    """Geometry, colliders and budget without Blender; channel letters are the only thing counted from LETTER_TRIS."""
    tris, lo, hi = check_mesh()
    assert "".join(DRY_LETTERS[::2]) == "".join(DRY_LETTERS[1::2]) == "BAGDAD" or not DRY, DRY_LETTERS
    total = tris + (LETTER_TRIS if DRY else 0)
    assert MIN_TRIS <= total <= MAX_TRIS, f"Triangle count {total} outside [{MIN_TRIS}, {MAX_TRIS}]"
    check_bounds(lo, hi)
    cnt = check_marker_counts()
    print(f"  {total:,} tris ({tris:,} built here + {total - tris} channel letters; entries add {ADDED_TRIS[0]})  0 degenerate")
    print(f"  X=[{lo[0]:.2f} .. {hi[0]:.2f}]  Y=[{lo[1]:.2f} .. {hi[1]:.2f}]  Z=[{lo[2]:.2f} .. {hi[2]:.2f}]")
    print(f"dry run passed, markers {len(MARK)} " + " ".join(f"{k} {v}" for k, v in cnt.items()) + " (nothing written)")


def verify_glb(path):
    """Patch glTF alpha/doubleSided flags, verify non-black embedded PNGs, exact bounds, markers & tri budget."""
    raw = path.read_bytes()
    jl = struct.unpack_from("<I", raw, 12)[0]
    j = json.loads(raw[20:20 + jl])
    blob = raw[20 + jl + 8:]

    # Ensure deterministic material flags
    for m in j["materials"]:
        k = m["name"]
        m.pop("alphaCutoff", None)
        m["alphaMode"] = "BLEND" if k == "Bagdad_GlassClear" else "OPAQUE"
        m["doubleSided"] = k in ("Bagdad_GlassClear", "Bagdad_Foliage")
        if k != "Bagdad_GlassClear":
            m.get("pbrMetallicRoughness", {}).pop("baseColorFactor", None)

    # Write patched JSON chunk back into GLB
    js = json.dumps(j, separators=(",", ":")).encode()
    js += b" " * (-len(js) % 4)
    rest = raw[20 + jl:]
    path.write_bytes(struct.pack("<4sII", b"glTF", 2, 20 + len(js) + len(rest)) + struct.pack("<I4s", len(js), b"JSON") + js + rest)

    # Measure tris and world-space vertex bounds directly from GLB binary accessors
    tris = 0
    all_pts = []
    for node in j.get("nodes", []):
        if "mesh" not in node:
            continue
        tr = np.array(node.get("translation", (0.0, 0.0, 0.0)), float)
        for p in j["meshes"][node["mesh"]]["primitives"]:
            tris += j["accessors"][p["indices"]]["count"] // 3
            acc = j["accessors"][p["attributes"]["POSITION"]]
            bv = j["bufferViews"][acc["bufferView"]]
            pts = np.frombuffer(blob, np.float32, acc["count"] * 3, bv.get("byteOffset", 0) + acc.get("byteOffset", 0)).reshape(-1, 3)
            all_pts.append(pts + tr)
    pts = np.vstack(all_pts)
    lo, hi = pts.min(0), pts.max(0)

    # Verify markers
    node_names = {n["name"] for n in j.get("nodes", [])}
    assert "Bagdad_Markers" in node_names, "Missing Bagdad_Markers node"
    box_markers = [n for n in node_names if n.startswith("BOX_")]
    floor_markers = [n for n in node_names if n.startswith("FLOOR_")]
    ramp_markers = [n for n in node_names if n.startswith("RAMP_")]
    root = next(n for n in j["nodes"] if n["name"] == "Bagdad_Markers")
    assert len(root["children"]) == len(MARK) == len(box_markers) + len(floor_markers) + len(ramp_markers), "markers lost in export"
    check_marker_counts()

    # Verify all embedded PNGs are valid and non-black
    worst = 255
    for idx, im in enumerate(j.get("images", [])):
        bv = j["bufferViews"][im["bufferView"]]
        png = blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]
        assert png[:8] == b"\x89PNG\r\n\x1a\n", im.get("name")
        chk = TMP / f"verify_{idx}.png"
        chk.write_bytes(png)
        bi = bpy.data.images.load(str(chk))
        bi.colorspace_settings.name = "Non-Color"
        px = np.empty(len(bi.pixels), np.float32)
        bi.pixels.foreach_get(px)
        peak = round(float(px.reshape(-1, bi.channels)[:, :3].max()) * 255.0)
        worst = min(worst, peak)
        print(f"  PNG {im.get('name', f'img_{idx}'):<34} {bi.size[0]}x{bi.size[1]}  max RGB {peak:3d}  {len(png) / 1e6:.2f} MB")
        bpy.data.images.remove(bi)
        assert peak >= MIN_PNG_PEAK, f"Black/dark embedded PNG: {im.get('name')} max={peak}"

    print(
        f"\nRESULT {path.name}: {tris:,} tris | {len(j['materials'])} materials | {len(j.get('images', []))} PNGs (min peak {worst}) | "
        f"{path.stat().st_size / 1e6:.2f} MB | {len(box_markers)} BOX + {len(floor_markers)} FLOOR + {len(ramp_markers)} RAMP markers"
    )
    print(f"  BOUNDS X=[{lo[0]:.2f} .. {hi[0]:.2f}] (W={hi[0]-lo[0]:.2f}m)  Y=[{lo[1]:.2f} .. {hi[1]:.2f}] (H={hi[1]-lo[1]:.2f}m)  Z=[{lo[2]:.2f} .. {hi[2]:.2f}] (D={hi[2]-lo[2]:.2f}m)")

    assert MIN_TRIS <= tris <= MAX_TRIS, f"Triangle count {tris} outside [{MIN_TRIS}, {MAX_TRIS}]"
    assert len(j["materials"]) <= MAT_BUDGET, f"Material count {len(j['materials'])} > {MAT_BUDGET}"
    check_bounds(lo, hi)
    return tris


# =============================================================================
# 4-ANGLE 1024x768 2x2 CYCLES INSPECTION SHEET (RE-IMPORTS EXPORTED GLB)
# =============================================================================
VIEWS = (
    ("nw_hawthorne_37th_hero", (-282.0, BASE_Y + 9.2, -174.0), (-244.5, BASE_Y + 7.2, -131.0), 32),
    ("north_marquee_front", (-244.7, BASE_Y + 5.0, -175.5), (-244.7, BASE_Y + 6.0, -146.5), 34),
    ("sw_flytower_massing", (-296.0, BASE_Y + 23.0, -80.0), (-244.0, BASE_Y + 9.5, -118.0), 32),
    ("closeup_marquee_doors", (-241.0, BASE_Y + 3.4, -158.8), (-241.5, BASE_Y + 4.1, -146.8), 32),
)


def cull_backfaces():
    """Make Cycles match Godot single-sided backface culling on opaque architectural surfaces."""
    for m in bpy.data.materials:
        if not (m.use_nodes and m.use_backface_culling):
            continue
        nt = m.node_tree
        out = next((n for n in nt.nodes if n.type == "OUTPUT_MATERIAL"), None)
        if out is None or not out.inputs["Surface"].links:
            continue
        mx = nt.nodes.new("ShaderNodeMixShader")
        tr = nt.nodes.new("ShaderNodeBsdfTransparent")
        geo = nt.nodes.new("ShaderNodeNewGeometry")
        nt.links.new(geo.outputs["Backfacing"], mx.inputs[0])
        nt.links.new(out.inputs["Surface"].links[0].from_socket, mx.inputs[1])
        nt.links.new(tr.outputs[0], mx.inputs[2])
        nt.links.new(mx.outputs[0], out.inputs["Surface"])


def render_sheet(folder: Path):
    folder.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(OUT))
    sc = bpy.context.scene
    cull_backfaces()

    def g2b(p):
        return Vector((p[0], -p[2], p[1]))

    def aim(ob, pos, at):
        ob.location = g2b(pos)
        ob.rotation_euler = (g2b(at) - g2b(pos)).to_track_quat("-Z", "Y").to_euler()
        sc.collection.objects.link(ob)

    # Golden late-afternoon Portland sky dome so warm stucco, tile & glowing marquee all sing
    w = bpy.data.worlds.new("BagdadSky")
    sc.world = w
    w.use_nodes = True
    nt = w.node_tree
    bg = next(n for n in nt.nodes if n.type == "BACKGROUND")
    co = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    nt.links.new(co.outputs["Generated"], sep.inputs[0])
    nt.links.new(sep.outputs["Z"], ramp.inputs[0])
    nt.links.new(ramp.outputs[0], bg.inputs["Color"])
    el = ramp.color_ramp.elements
    el[0].position, el[0].color = 0.0, (0.36, 0.34, 0.35, 1.0)
    el[1].position, el[1].color = 0.85, (0.58, 0.72, 0.92, 1.0)
    bg.inputs["Strength"].default_value = 0.55

    # Directional WNW late-afternoon sun illuminating BOTH Hawthorne (North) & 37th Ave (West) faces
    sun = bpy.data.lights.new("Sun", "SUN")
    sun.energy = 3.2
    sun.angle = math.radians(1.2)
    sun.color = (1.0, 0.94, 0.84)
    aim(bpy.data.objects.new("Sun", sun), (-310.0, BASE_Y + 48.0, -195.0), (-244.0, BASE_Y + 6.0, -122.0))

    # Subtle cool bounce fill from NE
    fill = bpy.data.lights.new("Fill", "SUN")
    fill.energy = 0.55
    fill.color = (0.76, 0.86, 1.0)
    aim(bpy.data.objects.new("Fill", fill), (-180.0, BASE_Y + 35.0, -180.0), (-244.0, BASE_Y + 6.0, -122.0))

    # Ground context plane (sidewalk/street slab at BASE_Y + 0.08)
    gm_mesh = bpy.data.meshes.new("StreetContext")
    gy = BASE_Y + 0.08
    gm_mesh.from_pydata([(-340, 20, gy), (-150, 20, gy), (-150, 240, gy), (-340, 240, gy)], [], [(0, 1, 2, 3)])
    gmat = bpy.data.materials.new("StreetMat")
    gmat.use_nodes = True
    pbs = next(n for n in gmat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    pbs.inputs["Base Color"].default_value = (0.15, 0.155, 0.16, 1.0)
    pbs.inputs["Roughness"].default_value = 0.82
    gm_mesh.materials.append(gmat)
    sc.collection.objects.link(bpy.data.objects.new("StreetContext", gm_mesh))

    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    sc.render.engine = "CYCLES"
    sc.cycles.samples = 32
    sc.cycles.use_denoising = True
    sc.cycles.transparent_max_bounces = 16
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 512, 384, 100
    sc.render.image_settings.file_format = "PNG"
    sc.view_settings.view_transform = "Standard"

    sheet_px = np.zeros((768, 1024, 4), np.float32)
    for k, (name, pos, at, lens) in enumerate(VIEWS):
        cam.location = g2b(pos)
        cam.rotation_euler = (g2b(at) - cam.location).to_track_quat("-Z", "Y").to_euler()
        cam.data.lens = lens
        cam.data.clip_start = 0.1
        cam.data.clip_end = 500.0
        out_img = folder / f"{name}.png"
        sc.render.filepath = str(out_img)
        bpy.ops.render.render(write_still=True)
        img = bpy.data.images.load(str(out_img))
        px = np.empty(len(img.pixels), np.float32)
        img.pixels.foreach_get(px)
        px = px.reshape(384, 512, img.channels)
        r, c = (1 - k // 2) * 384, (k % 2) * 512
        sheet_px[r:r + 384, c:c + 512, :3] = px[..., :3]
        sheet_px[r:r + 384, c:c + 512, 3] = 1.0
        bpy.data.images.remove(img)

    sheet = bpy.data.images.new("sheet", 1024, 768, alpha=False)
    sheet.pixels.foreach_set(sheet_px.ravel())
    sheet.update()
    sheet.filepath_raw = str(folder / "sheet.png")
    sheet.file_format = "PNG"
    sheet.save()
    print(f"  2x2 inspection sheet saved: {folder / 'sheet.png'}")


# =============================================================================
# ENTRY POINT
# =============================================================================
def build_geometry():
    build_front_hawthorne()
    build_west_37th_ave()
    build_east_and_south()
    build_auditorium_and_flytower()
    build_colliders()
    build_entries()
    audit_entries()


def main():
    args = parse_args()
    if args.dry_run:
        build_geometry()
        return dry_run()
    if bpy is None:
        sys.exit("Run this inside Blender, or pass --dry-run")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    shutil.rmtree(TMP, ignore_errors=True)
    TMP.mkdir(parents=True, exist_ok=True)
    try:
        build_geometry()

        mats = make_materials()
        stats = to_objects(mats)
        print("triangles by material:", stats, "total:", sum(stats.values()), flush=True)

        OUT.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.export_scene.gltf(
            filepath=str(OUT),
            export_format="GLB",
            export_yup=True,
            export_apply=False,
            export_image_format="AUTO",
            export_vertex_color="ACTIVE",
            export_all_vertex_colors=False,
            export_animations=False,
            export_cameras=False,
            export_lights=False,
        )
        verify_glb(OUT)
        if args.render:
            render_sheet(Path(args.render))
    finally:
        shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    main()
