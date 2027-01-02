#!/usr/bin/env python3
"""
V16 HERO ARCHITECTURE — JIFFY LUBE (1440 SE Cesar E Chavez Blvd / SE Hawthorne Blvd)
Building ID: 1S1E01AD-22500-B1  (NE Corner of SE 39th/Chavez & SE Hawthorne Blvd)
------------------------------------------------------------------------------------
Run:
  /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 \
      --python scripts/build_v16_hero_jiffy_lube.py
  Optional 4-angle Cycles inspection sheet (1024x768 2x2, 32 spp, denoised):
      -- --render /tmp/v16_hero_jiffy_sheet

Sources & Ground Truth:
  data/buildings.geojson                          1S1E01AD-22500-B1 exact 7-vertex footprint, MAX_HEIGHT=6.03 m
  godot_sim/data/sim_runtime.json                 DEM height grid (draped 1:1 via bilinear dem(x, z))
  data/street_level_refs/haw_17_39th_se_corner.jpg  SW corner roof, crimson fascia, logo, 1440 door, meters, bollard
  data/street_level_refs/bldg_1S1E01AD-22500-B1.jpg West 3 drive-thru service bays, yellow arrows, cones, stalls

Coordinate system:
  Authored directly in Godot world metres (+X East, +Y Up, +Z South) and exported 1:1 at Vector3.ZERO.
  Layer-2 wall/pillar colliders, bay floors, bollards, and sign pole travel as empties under JiffyLube_Markers.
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

import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.geometry import tessellate_polygon

# =============================================================================
# PATHS, BUDGETS & CONSTANTS
# =============================================================================

ROOT = Path(__file__).resolve().parent.parent
OUT_GLB = ROOT / "godot_sim" / "assets_v4" / "v16_hero_jiffy_lube.glb"
RENDER = Path(sys.argv[sys.argv.index("--render") + 1]) if "--render" in sys.argv else None
TMP = Path(tempfile.mkdtemp(prefix="v16_jiffylube_", dir="/tmp"))

FONT_BOLD = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
FONT_BLACK = "/System/Library/Fonts/Supplemental/Arial Black.ttf"
FONT_REG = "/System/Library/Fonts/Supplemental/Arial.ttf"

MIN_TRIS, MAX_TRIS = 9000, 14500
RNG = random.Random(1440)
NP = np.random.default_rng(1440)

# Exact 7-vertex footprint of 1S1E01AD-22500-B1 in Godot world metres (x east, z south)
FOOTPRINT = [
    (-9.72, -187.70),
    (-9.96, -187.71),
    (-9.94, -190.52),
    (-21.16, -190.57),
    (-21.19, -182.23),
    (-21.23, -169.43),
    (-9.92, -169.31),
]

X_W, X_E = -21.23, -9.72      # W = 11.51 m
Z_N, Z_S = -190.57, -169.31   # D = 21.26 m
MAX_HEIGHT = 6.03             # 19.78 ft LiDAR MAX_HEIGHT

# Bilinear DEM sampler matching WorldData._sample_dem() 1:1
_rt = json.loads((ROOT / "godot_sim" / "data" / "sim_runtime.json").read_text())["dem"]
_D = np.array(_rt["heights"], dtype=np.float64).reshape(_rt["ny"], _rt["nx"])


def dem(x, z):
    """Exact bilinear ground height sample matching Godot WorldData."""
    fx = (x - _rt["xmin"]) / (_rt["xmax"] - _rt["xmin"]) * (_rt["nx"] - 1)
    fy = (-z - _rt["ymin"]) / (_rt["ymax"] - _rt["ymin"]) * (_rt["ny"] - 1)
    i = max(0, min(_rt["nx"] - 2, int(math.floor(fx))))
    j = max(0, min(_rt["ny"] - 2, int(math.floor(fy))))
    a = max(0.0, min(1.0, fx - i))
    b = max(0.0, min(1.0, fy - j))
    return float(
        (_D[j, i] * (1.0 - a) + _D[j, i + 1] * a) * (1.0 - b)
        + (_D[j + 1, i] * (1.0 - a) + _D[j + 1, i + 1] * a) * b
    )


# Elevation datums (Godot metres)
LOT = 0.10                     # Draped asphalt apron lift over DEM
WALK = 0.21                    # Concrete sidewalk lift over DEM
KERB = 0.24                    # Curb / planter edge lift over DEM

B = 49.76                      # Mean building datum (~49.76 m)
FOUND_BOT = B - 0.85           # Underground foundation skirt (48.91 m)
BAY_FLOOR_Y = B + 0.10         # Interior concrete service bay floor (49.86 m)
WAINSCOT_TOP = B + 1.25        # Warm grey concrete wainscot top (51.01 m)
BAY_HEAD_Y = B + 3.42          # Open service bay lintel height (53.18 m, 3.32 m clear)
WALL_TOP_Y = B + 3.66          # Crisp white stucco top (53.42 m)
FASCIA_TOP_Y = B + 4.71        # Deep crimson upper fascia top (54.47 m, 1.05 m tall)
CORNICE_TOP_Y = B + 4.92       # Stepped cornice under barrel tiles (54.68 m)
ROOF_DECK_Y = B + 5.56         # Recessed flat membrane deck (55.32 m)
ROOF_CREST_Y = B + MAX_HEIGHT  # Glazed red mansard crest (55.79 m = B + 6.03 m)

# Service bay Z-coordinates along the 21.26 m building (3 drive-thru bays, North -> South)
# North pier: [-190.57 .. -189.55], Bay 1: [-189.55 .. -185.95], Pier 1-2: [-185.95 .. -185.00]
# Bay 2: [-185.00 .. -181.40], Pier 2-3: [-181.40 .. -180.45], Bay 3: [-180.45 .. -176.85]
# South wing (Lobby + 1440 utility corner): [-176.85 .. -169.31]
BAYS = [
    ("BAY 1", -189.55, -185.95),
    ("BAY 2", -185.00, -181.40),
    ("BAY 3", -180.45, -176.85),
]
SOUTH_WING_Z = -176.85

# Godot -> Blender right-handed axis swap: (x, y, z)_G -> (x, -z, y)_B
TO_B = Matrix(((1.0, 0.0, 0.0), (0.0, 0.0, -1.0), (0.0, 1.0, 0.0)))


# =============================================================================
# COLOR HELPERS (sRGB 0..255 -> Linear RGBA for Blender FLOAT_COLOR)
# =============================================================================

def srgb(r, g, b, k=1.0, a=1.0):
    def f(c):
        x = max(0.0, min(1.0, c / 255.0))
        return (x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4) * k
    return (f(r), f(g), f(b), a)


def mul(c, k):
    return (c[0] * k, c[1] * k, c[2] * k, c[3])


WHITE = (1.0, 1.0, 1.0, 1.0)
STUCCO_WHITE = srgb(244, 242, 236)         # Crisp bright white exterior stucco
CRIMSON_FASCIA = srgb(142, 26, 32)         # Exact #8E1A20 deep crimson stucco fascia
CRIMSON_TILE = srgb(154, 28, 34, 1.08)     # Glossy deep crimson #8E1A20 ceramic barrel tiles
CRIMSON_DARK = srgb(104, 16, 22)           # Cornice shadow / deep tile trim
WAINSCOT_GREY = srgb(158, 148, 134)        # Warm beige-grey painted concrete wainscot (photo match)
TAN_DOOR = srgb(184, 170, 144)             # Tan steel 1440 utility door & frame (photo match)
BRONZE_FRAME = srgb(56, 46, 40)            # Dark-bronze anodized aluminum storefront framing
SAFETY_RED = srgb(198, 26, 32)             # Protective steel bay bollards & rolling tool chest
SAFETY_YELLOW = srgb(244, 196, 24)         # Bay arrows, stalls, pit curb rails & grating
CONE_ORANGE = srgb(248, 92, 18)            # Fluorescent safety-orange traffic cones
DARK_CHARCOAL = srgb(38, 40, 44)           # Letter returns, pit shadow, rubber hoses, tires
PIT_DARK = srgb(44, 46, 50)                # Oil-change pit recessed concrete walls
BAY_CONCRETE = srgb(192, 190, 184)         # Interior bay concrete floor slab
SIDEWALK_CONC = srgb(218, 214, 206)        # Portland sidewalk concrete
STEP_CONC = srgb(122, 120, 116)            # Dark concrete corner stoop steps (photo match)
GALV = srgb(176, 182, 188)                 # Galvanized conduit, roof compressor, exhaust stacks
ALU = srgb(224, 228, 232)                  # Roll-up door slats, bright aluminum hardware
DRUM_BLUE = srgb(26, 78, 152)              # 55-gal motor oil drum blue
DRUM_GOLD = srgb(214, 162, 26)             # Pennzoil-gold oil drum
LOBBY_WALL = srgb(232, 226, 214)           # Warm interior customer lobby walls
LOBBY_COUNTER = srgb(132, 92, 62)          # Warm wood/laminate lobby counter
LOBBY_CHAIR = srgb(54, 60, 68)             # Modern dark-grey vinyl waiting chairs
PLANT_GREEN = srgb(58, 118, 52)            # Indoor lobby potted plant foliage
PLANTER_TERRACOTTA = srgb(156, 86, 62)     # Ceramic indoor planter pot
GRASS_GREEN = srgb(84, 134, 58)            # PNW lush sidewalk grass strips
GLASS_TINT = (0.14, 0.22, 0.26, 0.36)      # Dark-bronze storefront glass (alpha ~0.36)
GLASS_DOOR_PANE = (0.18, 0.25, 0.28, 0.42) # Raised overhead roll-up door vision glass


# =============================================================================
# GEOMETRY BUCKETS & PRIMITIVE BUILDERS (Godot World Space)
# =============================================================================

UV_SCALE = {
    "JL_BarrelTile": 1.0,
    "JL_Stucco": 1.0 / 3.5,
    "JL_Concrete": 1.0 / 3.0,
    "JL_Asphalt": 1.0 / 10.0,
    "JL_Metal": 1.0 / 2.0,
    "JL_RoofMembrane": 1.0 / 8.0,
    "JL_Grass": 1.0 / 3.5,
    "JL_Signage": 1.0,
    "JL_Paint": 1.0,
    "JL_Glass": 1.0,
}

BUCKETS = {}
OBJ = "JL_Building"
MARK = []


class Bucket:
    __slots__ = ("v", "f", "uv", "c", "s")

    def __init__(self):
        self.v, self.f, self.uv, self.c, self.s = [], [], [], [], []


def V(*a):
    return np.array(a, dtype=np.float64)


def face(mat, pts, uvs, cols, smooth=False):
    b = BUCKETS.setdefault((OBJ, mat), Bucket())
    i = len(b.v)
    b.v.extend((float(p[0]), float(p[1]), float(p[2])) for p in pts)
    b.f.append(tuple(range(i, i + len(pts))))
    b.uv.extend((float(u), float(v)) for u, v in uvs)
    if isinstance(cols[0], (int, float)):
        b.c.extend([cols] * len(pts))
    else:
        b.c.extend(cols)
    b.s.append(bool(smooth))


def quad(mat, p, col=WHITE, uv=None, smooth=False):
    """CCW quad from visible side. uv=(u0, v0, u1, v1) or world-scaled."""
    p = [V(*q) for q in p]
    if uv is None:
        s = UV_SCALE.get(mat, 1.0)
        n = np.cross(p[1] - p[0], p[3] - p[0])
        nl = float(np.linalg.norm(n))
        if nl > 1e-9 and abs(n[1]) > 0.7 * nl:
            uvs = [(q[0] * s, -q[2] * s) for q in p]
        else:
            d = V(p[1][0] - p[0][0], 0.0, p[1][2] - p[0][2])
            dl = float(np.linalg.norm(d))
            if dl > 1e-6:
                d /= dl
                uvs = [(float(q @ d) * s, q[1] * s) for q in p]
            else:
                uvs = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]
    else:
        uvs = [(uv[0], uv[1]), (uv[2], uv[1]), (uv[2], uv[3]), (uv[0], uv[3])]
    face(mat, p, uvs, col, smooth)


def box(mat, c, size, col=WHITE, yaw=0.0, skip="", uv=None, rot=None):
    """Axis-aligned or Y-rotated box centered at c. skip chars: b,t,n,s,w,e."""
    hx, hy, hz = size[0] * 0.5, size[1] * 0.5, size[2] * 0.5
    R = rot if rot is not None else np.array(Matrix.Rotation(yaw, 3, "Y"), dtype=np.float64)
    cv = V(*c)

    def q(x, y, z):
        return cv + R @ V(x * hx, y * hy, z * hz)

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


def cyl(mat, a, b, r0, r1, n, col=WHITE, cap_top=True, cap_bot=False, uv_reg=None):
    """Smooth tapered cylinder from a to b in Godot space."""
    a, b = V(*a), V(*b)
    d = b - a
    L = float(np.linalg.norm(d))
    if L < 1e-6:
        return
    w = d / L
    t = V(1.0, 0.0, 0.0) if abs(w[0]) < 0.9 else V(0.0, 1.0, 0.0)
    u = np.cross(t, w)
    u /= np.linalg.norm(u)
    v = np.cross(w, u)

    def ring(ctr, r):
        return [
            ctr + r * (math.cos(2.0 * math.pi * i / n) * u + math.sin(2.0 * math.pi * i / n) * v)
            for i in range(n)
        ]

    A = ring(a, r0)
    C = ring(b, r1)
    bk = BUCKETS.setdefault((OBJ, mat), Bucket())
    base = len(bk.v)
    for i in range(n + 1):
        for p, h in ((A[i % n], 0.0), (C[i % n], L)):
            bk.v.append((float(p[0]), float(p[1]), float(p[2])))
            if uv_reg is not None:
                u0, v0, u1, v1 = uv_reg
                bk.uv.append((u0 + (u1 - u0) * (i / n), v0 + (v1 - v0) * (h / max(L, 1e-6))))
            else:
                bk.uv.append((i / n, h * 0.5))
            bk.c.append(col)
    for i in range(n):
        k = base + 2 * i
        bk.f.append((k, k + 2, k + 3, k + 1))
        bk.s.append(True)
    if cap_top and r1 > 1e-5:
        if uv_reg is not None:
            u0, v0, u1, v1 = uv_reg
            uc, vc = 0.5 * (u0 + u1), 0.5 * (v0 + v1)
            ru, rv = 0.48 * (u1 - u0), 0.48 * (v1 - v0)
            uvs = [(uc + ru * math.cos(2.0 * math.pi * i / n), vc + rv * math.sin(2.0 * math.pi * i / n)) for i in range(n)]
        else:
            uvs = [(0.5 + 0.1 * math.cos(2.0 * math.pi * i / n), 0.5 + 0.1 * math.sin(2.0 * math.pi * i / n)) for i in range(n)]
        face(mat, C, uvs, col, smooth=False)
    if cap_bot and r0 > 1e-5:
        uvs = [(0.5 + 0.1 * math.cos(2.0 * math.pi * i / n), 0.5 + 0.1 * math.sin(2.0 * math.pi * i / n)) for i in range(n)]
        face(mat, A[::-1], uvs, col, smooth=False)


def poly_flat(mat, pts, yf, col=WHITE):
    """Triangulated upward-facing flat or draped polygon. pts: [(x, z)]."""
    h = yf if callable(yf) else (lambda x, z: yf)
    s = UV_SCALE.get(mat, 1.0)
    for tri in tessellate_polygon([[Vector((p[0], -p[1], 0.0)) for p in pts]]):
        q = [pts[i] for i in tri]
        cross_y = (q[1][0] - q[0][0]) * (-(q[2][1] - q[0][1])) - (q[2][0] - q[0][0]) * (-(q[1][1] - q[0][1]))
        if cross_y < 0.0:
            q.reverse()
        face(mat, [V(a, h(a, b), b) for a, b in q], [(a * s, -b * s) for a, b in q], col)


def drape(mat, x0, x1, z0, z1, lift, step=3.0, col=WHITE):
    """Draped quad grid over DEM(x, z) + lift."""
    nx = max(1, round((x1 - x0) / step))
    nz = max(1, round((z1 - z0) / step))
    P = []
    for j in range(nz + 1):
        z = z0 + (z1 - z0) * j / nz
        P.append([V(x, dem(x, z) + lift, z) for x in np.linspace(x0, x1, nx + 1)])
    for j in range(nz):
        for i in range(nx):
            q = [P[j + 1][i], P[j + 1][i + 1], P[j][i + 1], P[j][i]]
            c = [col(a[0], a[2]) for a in q] if callable(col) else col
            quad(mat, q, c)


def skirt(mat, line, lift, down=0.35, col=WHITE):
    """Vertical draped curb face along polyline; visible side is to the right of travel."""
    for (ax, az), (bx, bz) in zip(line, line[1:]):
        n = max(1, round(math.hypot(bx - ax, bz - az) / 3.5))
        for i in range(n):
            t0, t1 = i / n, (i + 1) / n
            x0, z0 = ax + (bx - ax) * t0, az + (bz - az) * t0
            x1, z1 = ax + (bx - ax) * t1, az + (bz - az) * t1
            h0, h1 = dem(x0, z0) + lift, dem(x1, z1) + lift
            quad(mat, [(x0, h0 - down, z0), (x1, h1 - down, z1), (x1, h1, z1), (x0, h0, z0)], col)


class Wall:
    """Facade frame: p0 -> p1 runs left-to-right seen from outside. u along wall, v world Y, d outward."""

    def __init__(self, p0, p1):
        self.o = V(p0[0], 0.0, p0[1])
        d = V(p1[0] - p0[0], 0.0, p1[1] - p0[1])
        self.L = float(np.linalg.norm(d))
        self.u = d / self.L
        self.n = V(-self.u[2], 0.0, self.u[0])

    def p(self, u, v, d=0.0):
        return self.o + self.u * u + self.n * d + V(0.0, v, 0.0)

    def q(self, mat, u0, u1, v0, v1, d=0.0, col=WHITE, uv=None, grime=True):
        if mat == "JL_Stucco" and grime and (v1 - v0) > 0.8 and isinstance(col[0], (int, float)):
            col = [mul(col, 0.92), mul(col, 0.92), col, col]
        quad(mat, [self.p(u0, v0, d), self.p(u1, v0, d), self.p(u1, v1, d), self.p(u0, v1, d)], col, uv)

    def b(self, mat, u0, u1, v0, v1, d0, d1, col=WHITE, ends=True, top=True, bottom=False, uv=None):
        self.q(mat, u0, u1, v0, v1, d1, col, uv)
        if ends:
            quad(mat, [self.p(u0, v0, d0), self.p(u0, v0, d1), self.p(u0, v1, d1), self.p(u0, v1, d0)], mul(col, 0.92))
            quad(mat, [self.p(u1, v0, d1), self.p(u1, v0, d0), self.p(u1, v1, d0), self.p(u1, v1, d1)], mul(col, 0.92))
        if top:
            quad(mat, [self.p(u0, v1, d1), self.p(u1, v1, d1), self.p(u1, v1, d0), self.p(u0, v1, d0)], mul(col, 1.02))
        if bottom:
            quad(mat, [self.p(u0, v0, d0), self.p(u1, v0, d0), self.p(u1, v0, d1), self.p(u0, v0, d1)], mul(col, 0.78))


# =============================================================================
# MARKERS & COLLIDERS (JiffyLube_Markers -> Godot Layer-2 StaticBody3D)
# =============================================================================

def mark(name, pos, yaw=0.0, scale=(1.0, 1.0, 1.0), basis=None):
    R = np.array(Matrix.Rotation(yaw, 3, "Y"), dtype=np.float64) if basis is None else basis
    MARK.append((name, (float(pos[0]), float(pos[1]), float(pos[2])), R, (float(scale[0]), float(scale[1]), float(scale[2]))))


def solid(x0, x1, y0, y1, z0, z1, prefix="BOX"):
    mark(f"{prefix}_{len(MARK):03d}", (0.5 * (x0 + x1), 0.5 * (y0 + y1), 0.5 * (z0 + z1)), 0.0, (x1 - x0, y1 - y0, z1 - z0))


# =============================================================================
# FONT MESH & SIGNAGE ATLAS LAYOUT (2048x2048)
# =============================================================================

# Signage atlas UV regions (u0, v0, u1, v1) with v up
EM_LOGO_CIRCLE = (0.00, 0.50, 0.50, 1.00)     # 1024x1024 stylized crimson & white circular 'j' emblem
EM_BANNER      = (0.50, 0.78, 1.00, 1.00)     # 1024x450 SIGNATURE SERVICE OIL CHANGE header banner
EM_POLE_SIGN   = (0.50, 0.25, 1.00, 0.78)     # 1024x1085 Corner pole sign (jiffy lube + readerboard)
EM_BAY1        = (0.00, 0.34, 0.166, 0.50)    # BAY 1 overhead plaque
EM_BAY2        = (0.167, 0.34, 0.333, 0.50)   # BAY 2 overhead plaque
EM_BAY3        = (0.334, 0.34, 0.50, 0.50)    # BAY 3 overhead plaque
EM_OPEN        = (0.00, 0.17, 0.25, 0.34)     # Glowing red/blue neon OPEN sign
EM_ADDR        = (0.25, 0.17, 0.50, 0.34)     # 1440 address plaque
EM_AFRAME      = (0.50, 0.00, 0.75, 0.25)     # Sidewalk promo A-frame poster
EM_PIER        = (0.75, 0.00, 1.00, 0.25)     # Small bay pier safety sign

SW_NAMES = ["white", "warm", "red", "blue", "yellow", "off", "green", "orange"]
SW = {n: (i * 0.0625 + 0.006, 0.02, (i + 1) * 0.0625 - 0.006, 0.15) for i, n in enumerate(SW_NAMES)}

# Traffic paint atlas regions (1024x1024 RGBA)
PA_STRIPE = (0.00, 0.55, 1.00, 0.95)
PA_ARROW  = (0.02, 0.02, 0.48, 0.48)
PA_HATCH  = (0.52, 0.02, 0.98, 0.48)


def text_mesh(body, font_path=FONT_BOLD, res=2, extrude=0.0):
    cu = bpy.data.curves.new("jl_txt", "FONT")
    cu.font = bpy.data.fonts.load(font_path, check_existing=True)
    cu.body = body
    cu.resolution_u = res
    cu.extrude = extrude
    cu.align_x = "LEFT"
    ob = bpy.data.objects.new("jl_txt", cu)
    bpy.context.scene.collection.objects.link(ob)
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    eo = ob.evaluated_get(dg)
    me = eo.to_mesh()
    me.calc_loop_triangles()
    vs = np.array([v.co[:] for v in me.vertices], dtype=np.float64)
    ts = [tuple(t.vertices) for t in me.loop_triangles]
    eo.to_mesh_clear()
    bpy.data.objects.remove(ob)
    bpy.data.curves.remove(cu)
    return vs, ts


def channel_letters(w, body, uc, vc, width, d, depth=0.11, font_path=FONT_BOLD, face_sw="white", side_col=DARK_CHARCOAL, res=1, height=None):
    """3D backlit channel letters: glowing emissive face + dark metal returns."""
    vs, ts = text_mesh(body, font_path=font_path, res=res, extrude=0.5)
    lo, hi = vs.min(0), vs.max(0)
    k = width / max(hi[0] - lo[0], 1e-6)
    if height and (hi[1] - lo[1]) * k > height:
        k = height / max(hi[1] - lo[1], 1e-6)
    cx, cy = 0.5 * (lo[0] + hi[0]), 0.5 * (lo[1] + hi[1])
    P = [w.p(uc + (v[0] - cx) * k, vc + (v[1] - cy) * k, d + (v[2] + 0.5) * depth) for v in vs]
    sw = SW[face_sw]
    uv_face = [(0.5 * (sw[0] + sw[2]), 0.5 * (sw[1] + sw[3]))] * 3
    uv_side = [(0.1, 0.1), (0.2, 0.1), (0.15, 0.2)]
    for t in ts:
        z = [vs[i][2] for i in t]
        if max(z) < 0.0:
            continue
        if min(z) > 0.0:
            face("JL_Signage", [P[i] for i in t], uv_face, WHITE)
        else:
            face("JL_Metal", [P[i] for i in t], uv_side, side_col)


# =============================================================================
# PURE NUMPY PROCEDURAL 2048x2048 PBR + EMISSION TEXTURES
# =============================================================================

def spectral(n, beta=1.8, lo=1, hi=None, seed=0):
    g = np.random.default_rng(seed)
    f = np.hypot(*np.meshgrid(np.fft.fftfreq(n) * n, np.fft.fftfreq(n) * n))
    amp = np.where((f >= lo) & (f <= (hi or n)), 1.0 / np.maximum(f, 1.0) ** beta, 0.0)
    a = np.fft.ifft2(amp * np.exp(2j * np.pi * g.random((n, n)))).real
    a = (a - a.mean()) / (a.std() + 1e-9)
    return np.clip(a * 0.18 + 0.5, 0.0, 1.0)


def up(a, n):
    m = a.shape[0]
    t = np.arange(n) * m / n
    i = t.astype(int)
    f = t - i
    a = a[i] * (1.0 - f)[:, None] + a[(i + 1) % m] * f[:, None]
    return a[:, i] * (1.0 - f)[None] + a[:, (i + 1) % m] * f[None]


def normal_from(h, k):
    dx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * k
    dy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * k
    n = np.dstack([-dx, dy, np.ones_like(h)])
    return n / np.linalg.norm(n, axis=2, keepdims=True) * 0.5 + 0.5


def orm(rough, metal=0.0, ao=None):
    r = np.clip(rough, 0.0, 1.0)
    o = np.ones_like(r) if ao is None else np.clip(ao, 0.0, 1.0)
    m = np.full_like(r, metal) if np.isscalar(metal) else np.clip(metal, 0.0, 1.0)
    return np.dstack([o, r, m])


def write_png(path, a):
    a8 = (np.clip(a, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)
    h, w, c = a8.shape
    raw = np.zeros((h, w * c + 1), dtype=np.uint8)
    flat = a8.reshape(h, w * c)
    raw[0, 1:] = flat[0]
    raw[1:, 0] = 2
    raw[1:, 1:] = ((flat[1:].astype(np.int16) - flat[:-1].astype(np.int16)) & 0xFF).astype(np.uint8)

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, {3: 2, 4: 6}[c], 0, 0, 0)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw.tobytes(), 6)) + chunk(b"IEND", b""))


def raster(shape, tris, ss=2):
    H, W = shape
    m = np.zeros((H * ss, W * ss), dtype=bool)
    for tri in tris:
        p = np.asarray(tri, dtype=np.float64) * ss
        x0 = max(0, int(math.floor(p[:, 0].min())))
        x1 = min(W * ss - 1, int(math.ceil(p[:, 0].max())))
        y0 = max(0, int(math.floor(p[:, 1].min())))
        y1 = min(H * ss - 1, int(math.ceil(p[:, 1].max())))
        d = (p[1, 0] - p[0, 0]) * (p[2, 1] - p[0, 1]) - (p[2, 0] - p[0, 0]) * (p[1, 1] - p[0, 1])
        if x1 <= x0 or y1 <= y0 or abs(d) < 1e-9:
            continue
        gx, gy = np.meshgrid(np.arange(x0, x1 + 1) + 0.5, np.arange(y0, y1 + 1) + 0.5)
        u = ((gx - p[0, 0]) * (p[2, 1] - p[0, 1]) - (p[2, 0] - p[0, 0]) * (gy - p[0, 1])) / d
        v = ((p[1, 0] - p[0, 0]) * (gy - p[0, 1]) - (gx - p[0, 0]) * (p[1, 1] - p[0, 1])) / d
        m[y0:y1 + 1, x0:x1 + 1] |= (u >= 0.0) & (v >= 0.0) & (u + v <= 1.0)
    return m.reshape(H, ss, W, ss).mean((1, 3))


def text_mask(shape, body, cx, cy, width, height=None, font_path=FONT_BOLD, ss=2):
    vs, ts = text_mesh(body, font_path=font_path, res=4, extrude=0.0)
    lo, hi = vs.min(0), vs.max(0)
    k = width / max(hi[0] - lo[0], 1e-6)
    if height:
        k = min(k, height / max(hi[1] - lo[1], 1e-6))
    P = np.c_[cx + (vs[:, 0] - 0.5 * (lo[0] + hi[0])) * k, cy - (vs[:, 1] - 0.5 * (lo[1] + hi[1])) * k]
    return raster(shape, [P[list(t)] for t in ts], ss=ss)


def disc_mask(shape, cx, cy, r, r_in=0.0):
    y, x = np.mgrid[0:shape[0], 0:shape[1]] + 0.5
    d = np.hypot(x - cx, y - cy)
    m = np.clip(r - d + 0.5, 0.0, 1.0)
    if r_in > 0.0:
        m *= np.clip(d - r_in + 0.5, 0.0, 1.0)
    return m


def over(img, mask, col255):
    c = np.array(col255, dtype=np.float64) / 255.0
    img[:] = img * (1.0 - mask[..., None]) + c * mask[..., None]


def jiffy_emblem_canvas(size):
    """Draws the iconic Jiffy Lube circular emblem: crimson disc, white ring, stylized swooping white 'j'."""
    S = (size, size)
    cx, cy = size * 0.5, size * 0.5
    R = size * 0.465
    rgb = np.ones((size, size, 3), dtype=np.float64) * np.array([0.62, 0.09, 0.12])
    em = np.zeros((size, size, 3), dtype=np.float64)

    # Outer crisp white border ring + rich crimson inner field
    outer = disc_mask(S, cx, cy, R)
    inner = disc_mask(S, cx, cy, R * 0.855)
    ring = np.clip(outer - inner, 0.0, 1.0)
    over(rgb, outer, (250, 248, 246))
    over(rgb, inner, (186, 22, 32))

    # Subtle glossy radial highlight across red medallion
    yy, xx = np.mgrid[0:size, 0:size] + 0.5
    nx, ny = (xx - cx) / R, (yy - cy) / R
    sheen = np.clip(1.0 - np.hypot(nx + 0.18, ny + 0.28) * 1.15, 0.0, 1.0) ** 2.0 * inner
    rgb += sheen[..., None] * np.array([0.14, 0.05, 0.05])

    # Stylized iconic Jiffy Lube lowercase 'j' (sweeping curved brushstroke stem + tilted leaf dot)
    # Build smooth spine polyline in normalized coords (x right, y down)
    stem_pts = [
        (0.18, -0.18), (0.14, -0.02), (0.09, 0.16), (0.02, 0.34),
        (-0.07, 0.47), (-0.19, 0.54), (-0.33, 0.53), (-0.42, 0.45),
    ]
    stem_rad = [0.092, 0.096, 0.096, 0.092, 0.088, 0.084, 0.074, 0.052]

    j_mask = np.zeros(S, dtype=np.float64)
    for (x0, y0), (x1, y1), r0, r1 in zip(stem_pts, stem_pts[1:], stem_rad, stem_rad[1:]):
        dx, dy = x1 - x0, y1 - y0
        l2 = dx * dx + dy * dy + 1e-12
        t = np.clip(((nx - x0) * dx + (ny - y0) * dy) / l2, 0.0, 1.0)
        dist = np.hypot(nx - (x0 + t * dx), ny - (y0 + t * dy))
        rad = r0 + t * (r1 - r0)
        j_mask = np.maximum(j_mask, np.clip((rad - dist) * R * 0.5 + 0.5, 0.0, 1.0))

    # Top serif flick on 'j' stem
    for (x0, y0), (x1, y1), r0, r1 in [((-0.02, -0.15), (0.18, -0.18), 0.052, 0.082)]:
        dx, dy = x1 - x0, y1 - y0
        l2 = dx * dx + dy * dy + 1e-12
        t = np.clip(((nx - x0) * dx + (ny - y0) * dy) / l2, 0.0, 1.0)
        dist = np.hypot(nx - (x0 + t * dx), ny - (y0 + t * dy))
        rad = r0 + t * (r1 - r0)
        j_mask = np.maximum(j_mask, np.clip((rad - dist) * R * 0.5 + 0.5, 0.0, 1.0))

    # Iconic tilted teardrop/oval dot floating above the stem
    ang = math.radians(-26.0)
    ca, sa = math.cos(ang), math.sin(ang)
    du = (nx - 0.21) * ca + (ny + 0.42) * sa
    dv = -(nx - 0.21) * sa + (ny + 0.42) * ca
    dot_d = np.hypot(du / 0.125, dv / 0.086)
    dot_m = np.clip((1.0 - dot_d) * R * 0.09 + 0.5, 0.0, 1.0)
    j_mask = np.maximum(j_mask, dot_m) * inner

    # Small dark drop shadow behind 'j' for depth, then crisp glowing white 'j'
    over(rgb, j_mask, (254, 253, 250))

    # Backlit emission: glowing crimson field + bright glowing white ring & 'j'
    em[:] = np.clip(rgb * (0.45 + 0.55 * np.maximum(ring, j_mask)[..., None]), 0.0, 1.0)
    return np.clip(rgb, 0.0, 1.0), em


def tex_barrel_tile():
    """2048x2048 glazed Spanish clay barrel-tile micro-detail (albedo tinted by CRIMSON_TILE vertex color)."""
    n = 2048
    fine = spectral(n, 0.65, 36, seed=101)
    mid = up(spectral(512, 1.5, 3, 40, seed=102), n)
    y, x = np.mgrid[0:n, 0:n]

    # Subtle kiln glaze mottling + longitudinal ceramic flute highlights + horizontal overlap drip shadow
    v_frac = (y % 512) / 512.0
    lap_shadow = np.clip(1.0 - v_frac / 0.09, 0.0, 1.0) * 0.34
    ridge_hi = 0.5 + 0.5 * np.cos(2.0 * math.pi * (x % 256) / 256.0)

    a = 0.86 + 0.08 * (ridge_hi - 0.5) + 0.09 * (mid - 0.5) + 0.05 * (fine - 0.5) - lap_shadow
    # Bright glossy ceramic glaze flecks so peak stays >230 cleanly
    a = np.clip(a + 0.06 * (ridge_hi ** 3), 0.35, 0.98)
    alb = np.dstack([a, a * 0.96, a * 0.94])

    h = ridge_hi * 0.45 + mid * 0.25 + fine * 0.15 - lap_shadow * 1.4
    # Low roughness (0.16..0.28) on glossy glazed ceramic barrel tiles; rougher in overlap shadow
    rough = 0.17 + 0.08 * (1.0 - ridge_hi) + 0.32 * lap_shadow + 0.05 * (fine - 0.5)
    return alb, normal_from(h, 3.0), orm(rough, 0.04)


def tex_stucco():
    """2048x2048 crisp architectural sand-finish stucco (tinted via vertex colors)."""
    n = 2048
    fine = spectral(n, 0.55, 55, seed=201)
    mid = up(spectral(512, 1.6, 2, 35, seed=202), n)
    streak = np.tile(np.convolve(NP.random(n), np.ones(15) / 15.0, "same")[None], (n, 1))
    streak = streak * 0.55 + up(spectral(256, 1.5, 1, 16, seed=203), n) * 0.45
    a = 0.92 + 0.07 * (fine - 0.5) + 0.08 * (mid - 0.5) - 0.07 * np.clip((streak - 0.58) * 3.0, 0.0, 1.0)
    a = np.clip(a, 0.65, 0.99)
    return np.dstack([a, a * 0.996, a * 0.988]), normal_from(fine * 0.75 + mid * 0.25, 3.4), orm(0.88 - 0.06 * mid)


def tex_concrete():
    """1024x1024 Portland brushed sidewalk & service-bay concrete with control joints."""
    n = 1024
    fine = spectral(n, 0.5, 50, seed=301)
    mid = spectral(n, 1.6, 2, seed=302)
    a = 0.74 + 0.11 * (fine - 0.5) + 0.18 * (mid - 0.5)
    groove = np.zeros(n)
    groove[:5] = 1.0
    groove[-4:] = 1.0
    g2 = np.maximum(groove[:, None], groove[None, :])
    a *= 1.0 - 0.38 * g2
    stain = np.clip((spectral(n, 1.3, 3, 60, seed=303) - 0.64) * 2.8, 0.0, 1.0)
    a = np.clip(a * (1.0 - 0.14 * stain), 0.30, 0.95)
    return np.dstack([a, a * 0.99, a * 0.96]), normal_from(fine * 0.5 + mid * 0.45 - g2 * 0.85, 2.2), orm(0.86 - 0.12 * stain - 0.06 * fine)


def tex_asphalt():
    """2048x2048 weathered Portland automotive service-apron asphalt with aggregate, cracks & subtle oil sheen."""
    n = 2048
    fine = spectral(n, 0.35, 85, seed=401)
    mid = up(spectral(512, 1.5, 3, seed=402), n)
    big = up(spectral(256, 2.0, 1, 7, seed=403), n)
    a = 0.33 + 0.17 * (fine - 0.5) + 0.06 * (mid - 0.5) + 0.05 * (big - 0.5)
    # Bright quartz/granite aggregate pebbles (also keeps peak >215 naturally)
    stones = NP.random((n, n))
    a = np.where(stones > 0.997, 0.52 + 0.36 * NP.random((n, n)), a)
    ridge = np.abs(up(spectral(1024, 1.75, 2, seed=405), n) - 0.5)
    gate = np.clip((up(spectral(256, 1.8, 1, 9, seed=406), n) - 0.56) * 8.5, 0.0, 1.0)
    crack = np.clip(1.0 - ridge / 0.0028, 0.0, 1.0) * gate
    a *= 1.0 - 0.60 * crack
    oil = np.clip((up(spectral(256, 1.5, 4, 24, seed=408), n) - 0.72) * 3.8, 0.0, 1.0)
    a = np.clip(a * (1.0 - 0.22 * oil), 0.08, 0.92)
    alb = np.dstack([a, a * 1.005, a * 1.02])
    return alb, normal_from(fine * 0.6 + mid * 0.45 - crack * 0.85, 2.6), orm(0.92 - 0.24 * oil - 0.06 * fine)


def tex_metal():
    """1024x1024 brushed painted/galvanized architectural metal."""
    n = 1024
    brush = np.tile(spectral(n, 0.55, 10, seed=501)[:1], (n, 1))
    mottle = spectral(n, 1.3, 3, seed=502)
    g = brush * 0.55 + mottle * 0.45
    a = np.clip(0.90 + 0.10 * (g - 0.5), 0.72, 0.99)
    return np.dstack([a, a, a]), normal_from(brush * 0.4 + mottle * 0.3, 1.4), orm(0.36 + 0.18 * (g - 0.5), 0.45)


def tex_roof_membrane():
    """1024x1024 commercial TPO flat roof membrane with heat-welded seams."""
    n = 1024
    mid = spectral(n, 1.7, 1, seed=601)
    fine = spectral(n, 0.8, 40, seed=602)
    y, x = np.mgrid[0:n, 0:n]
    seam = np.clip(1.0 - np.abs((x % 170) - 85) / 2.5, 0.0, 1.0)
    lap = np.clip(1.0 - np.abs((y % 512) - 256) / 2.0, 0.0, 1.0)
    dirt = np.clip((mid - 0.52) * 2.5, 0.0, 1.0)
    a = np.clip(0.86 + 0.05 * (fine - 0.5) - 0.12 * dirt - 0.14 * np.maximum(seam, lap), 0.45, 0.96)
    return np.dstack([a, a * 0.99, a * 0.965]), normal_from(seam * 0.5 + lap * 0.5 + mid * 0.3, 2.0), orm(0.74 - 0.18 * dirt)


def tex_grass():
    """1024x1024 PNW street-strip lawn grass (tinted slightly via GRASS_GREEN)."""
    n = 1024
    fine = spectral(n, 0.4, 70, seed=701)
    mid = spectral(n, 1.4, 4, 40, seed=702)
    blades = spectral(n, 0.3, 110, seed=703)
    v = np.clip(0.78 + 0.24 * (blades - 0.5) + 0.16 * (mid - 0.5) + 0.10 * (fine - 0.5), 0.42, 0.98)
    alb = np.dstack([v * 0.88, v, v * 0.72])
    return alb, normal_from(blades * 0.65 + fine * 0.35, 3.2), orm(0.88 - 0.08 * mid)


def tex_paint():
    """1024x1024 RGBA slightly worn traffic paint (tinted by SAFETY_YELLOW or WHITE vertex color)."""
    n = 1024
    S = (n, n)
    wear = spectral(n, 0.9, 8, seed=801) * 0.55 + spectral(n, 1.6, 2, 30, seed=802) * 0.45
    rgb = np.dstack([np.clip(0.92 + 0.10 * (wear - 0.5), 0.75, 0.99)] * 3)
    al = np.zeros(S, dtype=np.float64)

    # Upper continuous stripe band (v = 0.55..0.95 -> y = 0.05..0.45)
    al[int(n * 0.05):int(n * 0.45), :] = 1.0

    # Helper to convert UV region to pixel box
    def box_px(r):
        return int(r[0] * n), int(r[2] * n), int((1.0 - r[3]) * n), int((1.0 - r[1]) * n)

    # PA_ARROW: bold directional arrow pointing UP in UV (+v -> toward bay direction)
    x0, x1, y0, y1 = box_px(PA_ARROW)
    cw, ch = x1 - x0, y1 - y0
    cx, cy = cw * 0.5, ch * 0.5
    shaft = raster((ch, cw), [
        [(cx - cw * 0.11, ch * 0.90), (cx + cw * 0.11, ch * 0.90), (cx + cw * 0.11, ch * 0.42)],
        [(cx - cw * 0.11, ch * 0.90), (cx + cw * 0.11, ch * 0.42), (cx - cw * 0.11, ch * 0.42)],
        [(cx, ch * 0.08), (cx - cw * 0.34, ch * 0.48), (cx + cw * 0.34, ch * 0.48)],
    ], ss=2)
    al[y0:y1, x0:x1] = np.maximum(al[y0:y1, x0:x1], shaft)

    # PA_HATCH: crisp diagonal safety crosshatch
    x0, x1, y0, y1 = box_px(PA_HATCH)
    yy, xx = np.mgrid[0:(y1 - y0), 0:(x1 - x0)]
    hatch = (((xx + yy) % 48) < 12).astype(np.float64)
    al[y0:y1, x0:x1] = hatch

    # Subtle asphalt grit wear on paint edges
    al *= np.clip((0.84 - wear) * 7.5, 0.0, 1.0)
    return np.dstack([rgb, np.clip(al, 0.0, 1.0)]), None, orm(np.full((512, 512), 0.78))


def tex_signage():
    """2048x2048 procedural PBR + Emission signage atlas (jiffy lube emblem, banner, pole sign, bays, OPEN, 1440)."""
    n = 2048
    rgb = np.full((n, n, 3), 0.08, dtype=np.float64)
    em = np.zeros((n, n, 3), dtype=np.float64)
    rough = np.full((n, n), 0.28, dtype=np.float64)

    def reg_px(r):
        return int(round(r[0] * n)), int(round(r[2] * n)), int(round((1.0 - r[3]) * n)), int(round((1.0 - r[1]) * n))

    def paint_panel(r, bg255, items_fn, emit_scale=1.0, panel_rough=0.24):
        x0, x1, y0, y1 = reg_px(r)
        shp = (y1 - y0, x1 - x0)
        p = np.ones(shp + (3,), dtype=np.float64) * (np.array(bg255, dtype=np.float64) / 255.0)
        pe = np.zeros(shp + (3,), dtype=np.float64)
        for item in items_fn(shp):
            if len(item) == 2:
                m, col = item
                e_k = emit_scale
            else:
                m, col, e_k = item
            over(p, m, col)
            if e_k > 0.0:
                over(pe, m, tuple(min(255.0, c * e_k) for c in col))
        rgb[y0:y1, x0:x1] = np.clip(p, 0.0, 1.0)
        if emit_scale > 0.0:
            base_e = p * (emit_scale * 0.45)
            em[y0:y1, x0:x1] = np.clip(np.maximum(base_e, pe), 0.0, 1.0)
        else:
            em[y0:y1, x0:x1] = pe
        rough[y0:y1, x0:x1] = panel_rough

    def rect_mask(shp, x0f, y0f, x1f, y1f):
        H, W = shp
        m = np.zeros(shp, dtype=np.float64)
        m[int(y0f * H):int(y1f * H), int(x0f * W):int(x1f * W)] = 1.0
        return m

    # 1. EM_LOGO_CIRCLE (1024x1024): Crisp circular stylized crimson & white 'j' emblem
    x0, x1, y0, y1 = reg_px(EM_LOGO_CIRCLE)
    emb_rgb, emb_em = jiffy_emblem_canvas(x1 - x0)
    rgb[y0:y1, x0:x1] = emb_rgb
    em[y0:y1, x0:x1] = emb_em
    rough[y0:y1, x0:x1] = 0.20

    # 2. EM_BANNER: SIGNATURE SERVICE OIL CHANGE header banner
    wht = (252, 250, 246)
    gld = (252, 214, 72)
    paint_panel(EM_BANNER, (148, 22, 30), lambda s: [
        (rect_mask(s, 0.012, 0.04, 0.988, 0.09), wht, 0.85),
        (rect_mask(s, 0.012, 0.91, 0.988, 0.96), wht, 0.85),
        (text_mask(s, "SIGNATURE SERVICE", s[1] * 0.50, s[0] * 0.36, s[1] * 0.86, s[0] * 0.34, FONT_BLACK), wht, 1.0),
        (text_mask(s, "OIL CHANGE  \u2022  NO APPOINTMENT NEEDED", s[1] * 0.50, s[0] * 0.72, s[1] * 0.84, s[0] * 0.24, FONT_BOLD), gld, 0.95),
    ], emit_scale=0.55)

    # 3. EM_POLE_SIGN: Double-sided Corner Pole Sign (top crimson jiffy lube + bottom white readerboard)
    x0, x1, y0, y1 = reg_px(EM_POLE_SIGN)
    sh, sw = y1 - y0, x1 - x0
    ps = np.ones((sh, sw, 3), dtype=np.float64) * np.array([154 / 255.0, 22 / 255.0, 30 / 255.0])
    # Top emblem + jiffy lube text
    em_sz = int(sh * 0.36)
    mini_rgb, _ = jiffy_emblem_canvas(em_sz)
    ey0 = int(sh * 0.07)
    ex0 = int(sw * 0.06)
    # Blend only inside circle so red background merges seamlessly
    cm = disc_mask((em_sz, em_sz), em_sz * 0.5, em_sz * 0.5, em_sz * 0.47)
    ps[ey0:ey0 + em_sz, ex0:ex0 + em_sz] = ps[ey0:ey0 + em_sz, ex0:ex0 + em_sz] * (1.0 - cm[..., None]) + mini_rgb * cm[..., None]
    over(ps, text_mask((sh, sw), "jiffy", sw * 0.53, sh * 0.24, sw * 0.34, sh * 0.24, FONT_BLACK), wht)
    over(ps, text_mask((sh, sw), "lube", sw * 0.81, sh * 0.25, sw * 0.26, sh * 0.21, FONT_REG), wht)
    # Gold divider stripe
    over(ps, rect_mask((sh, sw), 0.04, 0.465, 0.96, 0.495), (242, 196, 46))
    # Lower illuminated white readerboard
    over(ps, rect_mask((sh, sw), 0.04, 0.52, 0.96, 0.95), (248, 246, 240))
    over(ps, text_mask((sh, sw), "SIGNATURE SERVICE", sw * 0.50, sh * 0.62, sw * 0.82, sh * 0.11, FONT_BLACK), (156, 22, 30))
    over(ps, text_mask((sh, sw), "OIL CHANGE", sw * 0.50, sh * 0.76, sw * 0.72, sh * 0.12, FONT_BLACK), (28, 32, 42))
    over(ps, text_mask((sh, sw), "BRAKES \u2022 TIRES \u2022 FILTERS", sw * 0.50, sh * 0.88, sw * 0.76, sh * 0.08, FONT_BOLD), (156, 22, 30))
    rgb[y0:y1, x0:x1] = np.clip(ps, 0.0, 1.0)
    em[y0:y1, x0:x1] = np.clip(ps * 0.82, 0.0, 1.0)
    rough[y0:y1, x0:x1] = 0.22

    # 4. EM_BAY1 / EM_BAY2 / EM_BAY3 overhead number plaques
    for reg, label in ((EM_BAY1, "BAY 1"), (EM_BAY2, "BAY 2"), (EM_BAY3, "BAY 3")):
        paint_panel(reg, (152, 22, 30), lambda s, lb=label: [
            (rect_mask(s, 0.05, 0.08, 0.95, 0.92), (248, 246, 242), 0.65),
            (rect_mask(s, 0.05, 0.08, 0.95, 0.26), (152, 22, 30), 0.40),
            (text_mask(s, "DRIVE THRU", s[1] * 0.50, s[0] * 0.17, s[1] * 0.72, s[0] * 0.13, FONT_BOLD), wht, 0.75),
            (text_mask(s, lb, s[1] * 0.50, s[0] * 0.59, s[1] * 0.78, s[0] * 0.46, FONT_BLACK), (152, 22, 30), 0.25),
        ], emit_scale=0.35)

    # 5. EM_OPEN: Glowing red/blue neon OPEN sign inside lobby window
    paint_panel(EM_OPEN, (14, 18, 28), lambda s: [
        (rect_mask(s, 0.04, 0.08, 0.96, 0.92) - rect_mask(s, 0.09, 0.16, 0.91, 0.84), (48, 172, 255), 1.35),
        (text_mask(s, "OPEN", s[1] * 0.50, s[0] * 0.52, s[1] * 0.74, s[0] * 0.54, FONT_BLACK), (255, 42, 38), 1.55),
    ], emit_scale=0.0, panel_rough=0.14)

    # 6. EM_ADDR: 1440 address plaque above SW corner tan door (non-emissive)
    paint_panel(EM_ADDR, (176, 162, 138), lambda s: [
        (rect_mask(s, 0.06, 0.12, 0.94, 0.88), (228, 222, 210), 0.0),
        (text_mask(s, "1440", s[1] * 0.50, s[0] * 0.52, s[1] * 0.76, s[0] * 0.62, FONT_BLACK), (34, 30, 26), 0.0),
    ], emit_scale=0.0, panel_rough=0.62)

    # 7. EM_AFRAME: Sidewalk promo A-frame sign (matches bldg_1S1E01AD-22500-B1.jpg!)
    paint_panel(EM_AFRAME, (242, 240, 234), lambda s: [
        (rect_mask(s, 0.0, 0.0, 1.0, 0.30), (156, 24, 32), 0.0),
        (text_mask(s, "jiffy lube", s[1] * 0.50, s[0] * 0.15, s[1] * 0.80, s[0] * 0.18, FONT_BLACK), wht, 0.0),
        (rect_mask(s, 0.06, 0.35, 0.94, 0.72), (32, 98, 132), 0.0),
        (text_mask(s, "OIL CHANGE", s[1] * 0.50, s[0] * 0.48, s[1] * 0.78, s[0] * 0.14, FONT_BLACK), gld, 0.0),
        (text_mask(s, "MULTICARE", s[1] * 0.50, s[0] * 0.63, s[1] * 0.70, s[0] * 0.10, FONT_BOLD), wht, 0.0),
        (text_mask(s, "NO APPT NEEDED", s[1] * 0.50, s[0] * 0.85, s[1] * 0.78, s[0] * 0.11, FONT_BOLD), (156, 24, 32), 0.0),
    ], emit_scale=0.0, panel_rough=0.42)

    # 8. EM_PIER: Small bay pier safety sign
    paint_panel(EM_PIER, (244, 242, 236), lambda s: [
        (rect_mask(s, 0.0, 0.0, 1.0, 0.28), (156, 24, 32), 0.0),
        (text_mask(s, "CAUTION", s[1] * 0.50, s[0] * 0.14, s[1] * 0.78, s[0] * 0.16, FONT_BLACK), wht, 0.0),
        (text_mask(s, "DRIVE", s[1] * 0.50, s[0] * 0.46, s[1] * 0.70, s[0] * 0.18, FONT_BLACK), (32, 34, 38), 0.0),
        (text_mask(s, "SLOWLY", s[1] * 0.50, s[0] * 0.68, s[1] * 0.76, s[0] * 0.18, FONT_BLACK), (32, 34, 38), 0.0),
        (rect_mask(s, 0.06, 0.84, 0.94, 0.92), (242, 194, 28), 0.0),
    ], emit_scale=0.0, panel_rough=0.48)

    # 9. EM_SWATCHES (bottom-left row: white channel letters, fluorescent warm, neon accents)
    sw_cols = {
        "white":  ((252, 250, 246), 1.00),
        "warm":   ((255, 242, 212), 1.00),
        "red":    ((232, 28, 34),   0.95),
        "blue":   ((44, 152, 250),  0.95),
        "yellow": ((252, 212, 48),  0.90),
        "off":    ((42, 44, 48),    0.00),
        "green":  ((66, 178, 72),   0.65),
        "orange": ((250, 118, 28),  0.80),
    }
    for name, (c255, ek) in sw_cols.items():
        x0, x1, y0, y1 = reg_px(SW[name])
        # Pad slightly beyond swatch edges to avoid mip bleeding
        x0p, x1p = max(0, x0 - 8), min(n, x1 + 8)
        y0p, y1p = max(0, y0 - 8), min(n, y1 + 8)
        c = np.array(c255, dtype=np.float64) / 255.0
        rgb[y0p:y1p, x0p:x1p] = c
        em[y0p:y1p, x0p:x1p] = c * ek

    # Subtle micro-relief normal map for printed/backlit acrylic sign faces
    fine = up(spectral(512, 1.0, 16, seed=901), n)
    return rgb, normal_from(fine, 0.45), orm(rough, 0.05), em


def load_img(name, arr, noncolor=False):
    """Blender 5.3 bulletproof disk save -> reload -> pack pipeline."""
    p = TMP / f"v16_jl_{name}.png"
    write_png(p, arr)
    im = bpy.data.images.load(str(p), check_existing=False)
    im.name = name
    if noncolor:
        im.colorspace_settings.name = "Non-Color"
    im.pack()
    return im


def make_materials():
    spec = {
        "JL_BarrelTile":   (tex_barrel_tile,   0.68, 0.0),
        "JL_Stucco":       (tex_stucco,        0.00, 0.0),
        "JL_Concrete":     (tex_concrete,      0.00, 0.0),
        "JL_Asphalt":      (tex_asphalt,       0.00, 0.0),
        "JL_Metal":        (tex_metal,         0.15, 0.0),
        "JL_RoofMembrane": (tex_roof_membrane, 0.00, 0.0),
        "JL_Grass":        (tex_grass,         0.00, 0.0),
        "JL_Paint":        (tex_paint,         0.00, 0.0),
        "JL_Signage":      (tex_signage,       0.20, 1.55),
        "JL_Glass":        (None,              0.50, 0.0),
    }
    mats = {}
    for name, (fn, coat_w, emit_str) in spec.items():
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        m.use_backface_culling = (name != "JL_Glass")
        nt = m.node_tree
        bs = nt.nodes["Principled BSDF"]
        L = nt.links.new
        vc = nt.nodes.new("ShaderNodeVertexColor")
        vc.layer_name = "Color"

        if fn is None:
            # Tinted architectural glass (alpha ~0.36 via vertex color RGBA)
            L(vc.outputs["Color"], bs.inputs["Base Color"])
            L(vc.outputs["Alpha"], bs.inputs["Alpha"])
            bs.inputs["Roughness"].default_value = 0.06
            bs.inputs["Metallic"].default_value = 0.08
            if "Coat Weight" in bs.inputs:
                bs.inputs["Coat Weight"].default_value = coat_w
                bs.inputs["Coat Roughness"].default_value = 0.04
            mats[name] = m
            continue

        t = fn()

        def tex_node(im):
            nd = nt.nodes.new("ShaderNodeTexImage")
            nd.image = im
            return nd

        alb_nd = tex_node(load_img(name + "_albedo", t[0], False))
        mx = nt.nodes.new("ShaderNodeMix")
        mx.data_type = "RGBA"
        mx.blend_type = "MULTIPLY"
        mx.inputs["Factor"].default_value = 1.0
        rgba_in = [s for s in mx.inputs if s.type == "RGBA"]
        rgba_out = [s for s in mx.outputs if s.type == "RGBA"]
        L(alb_nd.outputs["Color"], rgba_in[0])
        L(vc.outputs["Color"], rgba_in[1])
        L(rgba_out[0], bs.inputs["Base Color"])

        if t[0].shape[2] == 4:
            L(alb_nd.outputs["Alpha"], bs.inputs["Alpha"])

        if t[1] is not None:
            nm_nd = nt.nodes.new("ShaderNodeNormalMap")
            L(tex_node(load_img(name + "_normal", t[1], True)).outputs["Color"], nm_nd.inputs["Color"])
            L(nm_nd.outputs["Normal"], bs.inputs["Normal"])

        sep = nt.nodes.new("ShaderNodeSeparateColor")
        L(tex_node(load_img(name + "_orm", t[2], True)).outputs["Color"], sep.inputs[0])
        L(sep.outputs[1], bs.inputs["Roughness"])
        L(sep.outputs[2], bs.inputs["Metallic"])

        if len(t) > 3 and t[3] is not None:
            em_nd = tex_node(load_img(name + "_emission", t[3], False))
            L(em_nd.outputs["Color"], bs.inputs["Emission Color"])
            bs.inputs["Emission Strength"].default_value = emit_str

        if coat_w > 0.0 and "Coat Weight" in bs.inputs:
            bs.inputs["Coat Weight"].default_value = coat_w
            bs.inputs["Coat Roughness"].default_value = 0.07

        mats[name] = m
        print(f"  [Material] {name}", flush=True)
    return mats


# =============================================================================
# 1. GLAZED RED SPANISH BARREL-TILE MANSARD ROOF & ROOFTOP EQUIPMENT
# =============================================================================

def build_mansard_roof():
    global OBJ
    OBJ = "JL_Roof"

    # Outer building rectangle matching the exact footprint bounds (with clean 0.28 m eave overhang)
    eave_out = 0.28
    crest_in = 1.24
    # Eave outer corners (clockwise from SW: SW -> SE -> NE -> NW)
    e_sw = (-21.23 - eave_out, -169.43 + eave_out)
    e_se = (-9.92  + eave_out, -169.31 + eave_out)
    e_ne = (-9.94  + eave_out, -190.52 - eave_out)
    e_nw = (-21.16 - eave_out, -190.57 - eave_out)

    # Crest inner corners at ROOF_CREST_Y = B + 6.03 m
    c_sw = (-21.23 + crest_in, -169.43 - crest_in)
    c_se = (-9.92  - crest_in, -169.31 - crest_in)
    c_ne = (-9.94  - crest_in, -190.52 + crest_in)
    c_nw = (-21.16 + crest_in, -190.57 + crest_in)

    y_eave = CORNICE_TOP_Y - 0.04     # 54.64 m
    y_crest = ROOF_CREST_Y            # 55.79 m (exact MAX_HEIGHT = 6.03 m!)

    # 4 stepped crimson cornice bands + fascia soffit underneath the eave
    faces_spec = [
        (e_sw, e_se, c_sw, c_se),  # South (Hawthorne)
        (e_se, e_ne, c_se, c_ne),  # East (Exit)
        (e_ne, e_nw, c_ne, c_nw),  # North
        (e_nw, e_sw, c_nw, c_sw),  # West (Chavez)
    ]

    for e0, e1, c0, c1 in faces_spec:
        w = Wall(e0, e1)
        # Stepped crimson cornice molding wrapping the perimeter directly beneath the barrel tiles
        w.b("JL_Stucco", 0.0, w.L, FASCIA_TOP_Y, FASCIA_TOP_Y + 0.11, -0.32, -0.06, mul(CRIMSON_FASCIA, 0.92), ends=False, top=True, bottom=True)
        w.b("JL_Stucco", 0.0, w.L, FASCIA_TOP_Y + 0.11, CORNICE_TOP_Y, -0.32, 0.02, CRIMSON_FASCIA, ends=False, top=True, bottom=True)
        # Dark recessed tile underlayment backing on the sloped mansard face
        p_bl = V(e0[0], y_eave - 0.02, e0[1])
        p_br = V(e1[0], y_eave - 0.02, e1[1])
        p_tr = V(c1[0], y_crest - 0.03, c1[1])
        p_tl = V(c0[0], y_crest - 0.03, c0[1])
        quad("JL_BarrelTile", [p_bl, p_br, p_tr, p_tl], mul(CRIMSON_DARK, 0.72), uv=(0.0, 0.0, 4.0, 2.0))

        # 3D Corrugated Spanish Barrel Tiles (3 stepped overlapping horizontal courses!)
        pitch = 0.36
        n_cols = max(12, int(round(w.L / pitch)))
        n_courses = 3

        # Face outward normal along the mansard slope
        slope_vec = (p_tl + p_tr) * 0.5 - (p_bl + p_br) * 0.5
        edge_dir = (p_br - p_bl) / np.linalg.norm(p_br - p_bl)
        slope_n = np.cross(edge_dir, slope_vec)
        slope_n /= np.linalg.norm(slope_n)
        if slope_n[1] < 0.0:
            slope_n = -slope_n

        ridge_h = 0.075       # 7.5 cm barrel tile arch height
        step_lift = 0.032     # Overlapping tile lip per course

        def mansard_pt(s, t, lift=0.0):
            """Bilinear point on sloped mansard face: s in [0,1] along eave, t in [0,1] eave->crest."""
            b_pt = p_bl * (1.0 - s) + p_br * s
            t_pt = p_tl * (1.0 - s) + p_tr * s
            return b_pt * (1.0 - t) + t_pt * t + slope_n * lift

        for i in range(n_cols):
            s0 = i / n_cols
            sm = (i + 0.5) / n_cols
            s1 = (i + 1.0) / n_cols
            # Subtle per-column ceramic kiln tone variation
            tone = 0.94 + 0.12 * RNG.random()
            col_c = mul(CRIMSON_TILE, tone)
            col_shadow = mul(CRIMSON_TILE, tone * 0.78)

            for k in range(n_courses):
                t0 = k / n_courses
                t1 = (k + 1.0) / n_courses
                # Lower edge of each tile course sits slightly proud (overlapping course below)
                l_bot = step_lift
                l_top = 0.008

                bl = mansard_pt(s0, t0, l_bot)
                bm = mansard_pt(sm, t0, l_bot + ridge_h)
                br = mansard_pt(s1, t0, l_bot)

                tl = mansard_pt(s0, t1, l_top)
                tm = mansard_pt(sm, t1, l_top + ridge_h)
                tr = mansard_pt(s1, t1, l_top)

                # Left half & right half of arched barrel tile (smooth-shaded for curved ceramic highlights)
                u_a = (i % 4) * 0.25
                u_m = u_a + 0.125
                u_b = u_a + 0.25
                v_0 = k / n_courses
                v_1 = (k + 1.0) / n_courses

                face("JL_BarrelTile", [bl, bm, tm, tl], [(u_a, v_0), (u_m, v_0), (u_m, v_1), (u_a, v_1)], [col_shadow, col_c, col_c, col_shadow], smooth=True)
                face("JL_BarrelTile", [bm, br, tr, tm], [(u_m, v_0), (u_b, v_0), (u_b, v_1), (u_m, v_1)], [col_c, col_shadow, col_shadow, col_c], smooth=True)

                # Scalloped curved lip / barrel-end cap at the bottom of every tile course
                bl_base = mansard_pt(s0, t0, 0.0)
                bm_base = mansard_pt(sm, t0, 0.0)
                br_base = mansard_pt(s1, t0, 0.0)
                face("JL_BarrelTile", [bl_base, br_base, bm], [(u_a, 0.0), (u_b, 0.0), (u_m, 0.08)], mul(CRIMSON_DARK, 0.85))
                if k == 0:
                    # Crisp eave end-plug visible from street below
                    face("JL_BarrelTile", [bl_base, bm_base, bm, bl], [(u_a, 0.0), (u_m, 0.0), (u_m, 0.08), (u_a, 0.08)], mul(CRIMSON_DARK, 0.72))
                    face("JL_BarrelTile", [bm_base, br_base, br, bm], [(u_m, 0.0), (u_b, 0.0), (u_b, 0.08), (u_m, 0.08)], mul(CRIMSON_DARK, 0.72))

    # 4 Raised Glazed Corner Hip-Cap Tile Ridges running diagonally up all 4 corners
    hips = [(e_sw, c_sw), (e_se, c_se), (e_ne, c_ne), (e_nw, c_nw)]
    for ep, cp in hips:
        p0 = V(ep[0], y_eave + 0.04, ep[1])
        p1 = V(cp[0], y_crest + 0.05, cp[1])
        n_hip = 6
        for k in range(n_hip):
            ta = k / n_hip
            tb = (k + 1.0) / n_hip
            a = p0 * (1.0 - ta) + p1 * ta + V(0.0, 0.02, 0.0)
            b = p0 * (1.0 - tb) + p1 * tb + V(0.0, 0.005, 0.0)
            cyl("JL_BarrelTile", a, b, 0.095, 0.080, 6, mul(CRIMSON_TILE, 1.04), cap_top=(k == n_hip - 1), cap_bot=(k == 0))

    # Horizontal Glazed Ridge-Cap Tiles wrapping the 4 crest edges
    crest_ring = [c_sw, c_se, c_ne, c_nw, c_sw]
    for a2, b2 in zip(crest_ring, crest_ring[1:]):
        cyl("JL_BarrelTile", (a2[0], y_crest + 0.03, a2[1]), (b2[0], y_crest + 0.03, b2[1]), 0.075, 0.075, 6, CRIMSON_TILE, cap_top=True, cap_bot=True)

    # Recessed Flat Membrane Roof Deck + Inner Parapet Walls + Galvanized Parapet Flashing
    inner_poly = [c_sw, c_se, c_ne, c_nw]
    poly_flat("JL_RoofMembrane", inner_poly, ROOF_DECK_Y, WHITE)
    for a2, b2 in zip(crest_ring, crest_ring[1:]):
        # Inner parapet facing inward (swap a2, b2 so Wall normal faces inward toward deck!)
        iw = Wall(b2, a2)
        iw.q("JL_Stucco", 0.0, iw.L, ROOF_DECK_Y, y_crest - 0.02, 0.0, mul(STUCCO_WHITE, 0.85))
        iw.b("JL_Metal", 0.0, iw.L, y_crest - 0.06, y_crest + 0.02, -0.06, 0.14, GALV, ends=False)

    # Rooftop Equipment tucked on the recessed flat deck (stays cleanly within LiDAR envelope!)
    # 1. Galvanized Rooftop HVAC / Air Compressor Condenser Unit
    ux, uz = -15.6, -176.2
    box("JL_Metal", (ux, ROOF_DECK_Y + 0.08, uz), (2.30, 0.16, 1.65), DARK_CHARCOAL, 0.0, "b")
    box("JL_Metal", (ux, ROOF_DECK_Y + 0.44, uz), (2.15, 0.58, 1.50), GALV, 0.0, "b")
    # Dual circular fan shrouds & dark grille tops
    for dx in (-0.52, 0.52):
        cyl("JL_Metal", (ux + dx, ROOF_DECK_Y + 0.72, uz), (ux + dx, ROOF_DECK_Y + 0.82, uz), 0.36, 0.34, 10, DARK_CHARCOAL)
    # Louver bars on south/west side + electrical disconnect conduit
    for lv in (0.28, 0.42, 0.56):
        box("JL_Metal", (ux, ROOF_DECK_Y + lv, uz + 0.76), (1.75, 0.05, 0.03), DARK_CHARCOAL, 0.0, "nbwe")
    cyl("JL_Metal", (ux + 1.08, ROOF_DECK_Y + 0.35, uz), (ux + 1.65, ROOF_DECK_Y + 0.05, uz), 0.035, 0.035, 5, GALV, cap_top=False)

    # 2. Two Automotive Bay Exhaust Ventilation Stacks with Conical Rain Caps (over service bays)
    for sx, sz in ((-15.5, -182.8), (-15.5, -187.2)):
        box("JL_Metal", (sx, ROOF_DECK_Y + 0.10, sz), (0.68, 0.20, 0.68), DARK_CHARCOAL, 0.0, "b")
        cyl("JL_Metal", (sx, ROOF_DECK_Y + 0.20, sz), (sx, ROOF_DECK_Y + 0.72, sz), 0.22, 0.22, 10, GALV, cap_top=False)
        cyl("JL_Metal", (sx, ROOF_DECK_Y + 0.76, sz), (sx, ROOF_DECK_Y + 0.90, sz), 0.34, 0.05, 10, ALU, cap_top=True, cap_bot=True)
        for ang in (0.0, 2.094, 4.188):
            px, pz = sx + 0.20 * math.cos(ang), sz + 0.20 * math.sin(ang)
            cyl("JL_Metal", (px, ROOF_DECK_Y + 0.66, pz), (px, ROOF_DECK_Y + 0.78, pz), 0.014, 0.014, 4, DARK_CHARCOAL, cap_top=False)

    # 3. Galvanized Roof Access Hatch + Low Pipe Vents
    hx, hz = -13.2, -172.8
    box("JL_Metal", (hx, ROOF_DECK_Y + 0.14, hz), (1.15, 0.28, 1.05), GALV, 0.0, "b")
    box("JL_Metal", (hx, ROOF_DECK_Y + 0.31, hz), (1.24, 0.06, 1.14), ALU, 0.0, "")
    for vx, vz in ((-17.6, -185.0), (-13.6, -180.5)):
        cyl("JL_Metal", (vx, ROOF_DECK_Y, vz), (vx, ROOF_DECK_Y + 0.45, vz), 0.065, 0.065, 6, GALV)


# =============================================================================
# 2. MAIN BUILDING WALLS, SW 1440 DOOR, UTILITIES & 3 OPEN DRIVE-THRU BAYS
# =============================================================================

def build_wall_and_bays():
    global OBJ
    OBJ = "JL_Building"

    # Helper to draw a standard full-height wall segment (foundation -> wainscot -> white stucco -> crimson fascia)
    def wall_band(w, u0, u1, has_wainscot=True, top_y=WALL_TOP_Y):
        if has_wainscot:
            w.q("JL_Stucco", u0, u1, FOUND_BOT, WAINSCOT_TOP, 0.02, WAINSCOT_GREY, grime=False)
            # Crisp thin wainscot cap ledge
            w.b("JL_Stucco", u0, u1, WAINSCOT_TOP - 0.03, WAINSCOT_TOP + 0.02, 0.0, 0.045, mul(WAINSCOT_GREY, 0.92), ends=False, bottom=True)
            w.q("JL_Stucco", u0, u1, WAINSCOT_TOP, top_y, 0.0, STUCCO_WHITE)
        else:
            w.q("JL_Stucco", u0, u1, FOUND_BOT, top_y, 0.0, STUCCO_WHITE)

    # ---- A. NORTH FACADE (NE -> NW) ----
    w_n = Wall((-9.94, -190.52), (-21.16, -190.57))
    wall_band(w_n, 0.0, w_n.L)
    w_n.b("JL_Stucco", -0.06, w_n.L + 0.06, WALL_TOP_Y, FASCIA_TOP_Y, -0.02, 0.08, CRIMSON_FASCIA, ends=True, top=False, bottom=True)
    # Subtle exterior wall sconce lights & utility pipe on north wall
    for u in (2.4, w_n.L - 2.4):
        w_n.b("JL_Metal", u - 0.12, u + 0.12, WALL_TOP_Y - 0.12, WALL_TOP_Y + 0.14, 0.0, 0.18, DARK_CHARCOAL, bottom=False)
        quad("JL_Signage", [w_n.p(u - 0.10, WALL_TOP_Y - 0.125, 0.03), w_n.p(u + 0.10, WALL_TOP_Y - 0.125, 0.03),
                            w_n.p(u + 0.10, WALL_TOP_Y - 0.125, 0.16), w_n.p(u - 0.10, WALL_TOP_Y - 0.125, 0.16)], WHITE, SW["warm"])

    # ---- B. WEST FACADE (Chavez side: NW -> SW, u=0 at Z=-190.57, u=L at Z=-169.43) ----
    w_w = Wall((-21.16, -190.57), (-21.23, -169.43))
    u_of_z_w = lambda z: (z - (-190.57)) / (-169.43 - (-190.57)) * w_w.L

    # Continuous crimson upper fascia along entire West facade
    w_w.b("JL_Stucco", -0.06, w_w.L + 0.06, WALL_TOP_Y, FASCIA_TOP_Y, -0.02, 0.08, CRIMSON_FASCIA, ends=True, top=False, bottom=True)

    # Solid wall piers & headers between the 3 open bays
    west_piers = [
        (0.0, u_of_z_w(BAYS[0][1])),
        (u_of_z_w(BAYS[0][2]), u_of_z_w(BAYS[1][1])),
        (u_of_z_w(BAYS[1][2]), u_of_z_w(BAYS[2][1])),
        (u_of_z_w(BAYS[2][2]), w_w.L),
    ]
    for u0, u1 in west_piers:
        wall_band(w_w, u0, u1)
    for _, zb0, zb1 in BAYS:
        ub0, ub1 = u_of_z_w(zb0), u_of_z_w(zb1)
        # White stucco lintel strip between bay head and crimson fascia
        w_w.q("JL_Stucco", ub0, ub1, BAY_HEAD_Y, WALL_TOP_Y, 0.0, STUCCO_WHITE)
        # Deep recessed bay jambs & soffit (wall thickness 0.34 m)
        w_w.b("JL_Metal", ub0 - 0.06, ub0 + 0.05, BAY_FLOOR_Y, BAY_HEAD_Y, -0.34, 0.03, mul(STUCCO_WHITE, 0.90), top=False)
        w_w.b("JL_Metal", ub1 - 0.05, ub1 + 0.06, BAY_FLOOR_Y, BAY_HEAD_Y, -0.34, 0.03, mul(STUCCO_WHITE, 0.90), top=False)
        w_w.b("JL_Metal", ub0 - 0.06, ub1 + 0.06, BAY_HEAD_Y, BAY_HEAD_Y + 0.08, -0.34, 0.04, DARK_CHARCOAL, bottom=True)

    # SW Corner Detail (pixel-matched to haw_17_39th_se_corner.jpg!):
    # Tan steel utility door with matching frame, 1440 plaque, 2 dark concrete steps, electric meter + 2 conduits, gas meter + red gas bollard
    u_door = u_of_z_w(-170.75)
    dw = 1.02
    door_bot = BAY_FLOOR_Y + 0.02
    door_top = door_bot + 2.12
    # Matching tan steel frame (outer casing) + recessed tan door slab + lever handle
    w_w.b("JL_Stucco", u_door - dw * 0.5 - 0.14, u_door + dw * 0.5 + 0.14, door_bot, door_top + 0.24, -0.02, 0.05, TAN_DOOR, bottom=False)
    w_w.b("JL_Metal", u_door - dw * 0.5, u_door + dw * 0.5, door_bot, door_top, -0.02, 0.015, mul(TAN_DOOR, 0.94), ends=False, top=False)
    # Dark door shadow reveal & silver lever handle
    w_w.b("JL_Metal", u_door + dw * 0.34, u_door + dw * 0.44, door_bot + 0.96, door_bot + 1.01, 0.015, 0.08, ALU)
    # Crisp '1440' address plaque mounted directly above the door header (just like photo!)
    w_w.q("JL_Signage", u_door - 0.28, u_door + 0.28, door_top + 0.05, door_top + 0.21, 0.056, WHITE, EM_ADDR)

    # Two dark concrete corner steps + landing leading up to the 1440 door
    g_sw = dem(-21.23, -170.75) + WALK - 0.02
    step_h = max(0.24, door_bot - g_sw)
    w_w.b("JL_Concrete", u_door - 0.85, u_door + 0.82, g_sw - 0.20, door_bot - 0.02, 0.0, 0.92, STEP_CONC, bottom=False)
    w_w.b("JL_Concrete", u_door - 0.92, u_door + 0.88, g_sw - 0.20, g_sw + step_h * 0.50, 0.92, 1.38, mul(STEP_CONC, 0.92), bottom=False)

    # Grey exterior electric meter box + glass meter dome + 2 vertical galvanized conduit pipes into red fascia
    u_em = u_door - 1.12
    w_w.b("JL_Metal", u_em - 0.16, u_em + 0.16, WAINSCOT_TOP + 0.08, WAINSCOT_TOP + 0.54, 0.0, 0.16, ALU)
    cyl("JL_Metal", w_w.p(u_em, WAINSCOT_TOP + 0.32, 0.16), w_w.p(u_em, WAINSCOT_TOP + 0.32, 0.24), 0.07, 0.06, 8, GALV)
    for du in (-0.06, 0.06):
        cyl("JL_Metal", w_w.p(u_em + du, WAINSCOT_TOP + 0.54, 0.045), w_w.p(u_em + du, FASCIA_TOP_Y - 0.35, 0.045), 0.022, 0.022, 5, GALV, cap_top=False)
        # Small box junction & gooseneck fascia sconce near top
    w_w.b("JL_Metal", u_door - 0.15, u_door + 0.15, WALL_TOP_Y - 0.04, WALL_TOP_Y + 0.16, 0.0, 0.18, CRIMSON_DARK, bottom=False)

    # Exterior gas meter manifold + pipes on warm-grey wainscot + protective red steel corner gas bollard!
    u_gas = u_door - 2.35
    g_gas = dem(-21.45, -173.1) + WALK
    w_w.b("JL_Metal", u_gas - 0.18, u_gas + 0.18, g_gas + 0.22, g_gas + 0.56, 0.02, 0.24, GALV)
    cyl("JL_Metal", w_w.p(u_gas - 0.24, g_gas - 0.05, 0.14), w_w.p(u_gas - 0.24, g_gas + 0.44, 0.14), 0.026, 0.026, 5, GALV, cap_top=False)
    cyl("JL_Metal", w_w.p(u_gas + 0.24, g_gas - 0.05, 0.14), w_w.p(u_gas + 0.24, g_gas + 0.44, 0.14), 0.026, 0.026, 5, GALV, cap_top=False)
    cyl("JL_Metal", w_w.p(u_gas - 0.26, g_gas + 0.44, 0.14), w_w.p(u_gas + 0.26, g_gas + 0.44, 0.14), 0.026, 0.026, 5, GALV, cap_top=False)
    # Red steel corner gas bollard right beside the 1440 steps (exact match to photo!)
    p_bol_gas = w_w.p(u_door - 1.48, 0.0, 0.48)
    _pipe_bollard(p_bol_gas[0], p_bol_gas[2], lift=WALK - 0.02, h=0.92, col=SAFETY_RED, band=False)

    # Small bay-pier safety signs & wall sconces on West bay piers
    for u_p in (u_of_z_w(-185.48), u_of_z_w(-180.92)):
        w_w.q("JL_Signage", u_p - 0.22, u_p + 0.22, WAINSCOT_TOP + 0.32, WAINSCOT_TOP + 0.88, 0.015, WHITE, EM_PIER)
        w_w.b("JL_Metal", u_p - 0.10, u_p + 0.10, WALL_TOP_Y - 0.10, WALL_TOP_Y + 0.12, 0.0, 0.15, DARK_CHARCOAL, bottom=False)
        quad("JL_Signage", [w_w.p(u_p - 0.08, WALL_TOP_Y - 0.105, 0.02), w_w.p(u_p + 0.08, WALL_TOP_Y - 0.105, 0.02),
                            w_w.p(u_p + 0.08, WALL_TOP_Y - 0.105, 0.13), w_w.p(u_p - 0.08, WALL_TOP_Y - 0.105, 0.13)], WHITE, SW["warm"])

    # ---- C. EAST FACADE (Exit side: SE -> NE, u=0 at Z=-169.31, u=L at Z=-190.52) ----
    w_e = Wall((-9.92, -169.31), (-9.94, -190.52))
    u_of_z_e = lambda z: (z - (-169.31)) / (-190.52 - (-169.31)) * w_e.L
    w_e.b("JL_Stucco", -0.06, w_e.L + 0.06, WALL_TOP_Y, FASCIA_TOP_Y, -0.02, 0.08, CRIMSON_FASCIA, ends=True, top=False, bottom=True)

    # Note: along East wall, u increases going NORTH (Z more negative), so bay south edge has smaller u!
    east_piers = [
        (0.0, u_of_z_e(BAYS[2][2])),
        (u_of_z_e(BAYS[2][1]), u_of_z_e(BAYS[1][2])),
        (u_of_z_e(BAYS[1][1]), u_of_z_e(BAYS[0][2])),
        (u_of_z_e(BAYS[0][1]), w_e.L),
    ]
    for u0, u1 in east_piers:
        wall_band(w_e, u0, u1)
    # Honor the real 0.24 m east-side masonry pilaster step at Z = -187.70 .. -169.31 subtly via trim reveal
    for _, zb0, zb1 in BAYS:
        ub0, ub1 = u_of_z_e(zb1), u_of_z_e(zb0)
        w_e.q("JL_Stucco", ub0, ub1, BAY_HEAD_Y, WALL_TOP_Y, 0.0, STUCCO_WHITE)
        w_e.b("JL_Metal", ub0 - 0.06, ub0 + 0.05, BAY_FLOOR_Y, BAY_HEAD_Y, -0.34, 0.03, mul(STUCCO_WHITE, 0.90), top=False)
        w_e.b("JL_Metal", ub1 - 0.05, ub1 + 0.06, BAY_FLOOR_Y, BAY_HEAD_Y, -0.34, 0.03, mul(STUCCO_WHITE, 0.90), top=False)
        w_e.b("JL_Metal", ub0 - 0.06, ub1 + 0.06, BAY_HEAD_Y, BAY_HEAD_Y + 0.08, -0.34, 0.04, DARK_CHARCOAL, bottom=True)

    # Small recessed glass customer lobby exit window on East lobby wall
    u_el0, u_el1 = 1.60, 4.40
    w_e.b("JL_Metal", u_el0, u_el1, WAINSCOT_TOP, WAINSCOT_TOP + 1.55, -0.14, 0.03, BRONZE_FRAME)
    w_e.q("JL_Glass", u_el0 + 0.07, u_el1 - 0.07, WAINSCOT_TOP + 0.07, WAINSCOT_TOP + 1.48, -0.06, GLASS_TINT)
    w_e.b("JL_Metal", 0.5 * (u_el0 + u_el1) - 0.035, 0.5 * (u_el0 + u_el1) + 0.035, WAINSCOT_TOP, WAINSCOT_TOP + 1.55, -0.10, 0.02, BRONZE_FRAME, top=False)

    # ---- D. SOUTH FACADE (Hawthorne side: SW -> SE) + CUSTOMER WAITING LOBBY STOREFRONT ----
    w_s = Wall((-21.23, -169.43), (-9.92, -169.31))
    w_s.b("JL_Stucco", -0.06, w_s.L + 0.06, WALL_TOP_Y, FASCIA_TOP_Y, -0.02, 0.08, CRIMSON_FASCIA, ends=True, top=False, bottom=True)

    # Storefront cutout spans u = [2.75 .. 10.10] (leaving solid SW corner 2.75 m matching haw_17_39th_se_corner.jpg!)
    sf_u0, sf_u1 = 2.75, 10.10
    sf_head = B + 3.12
    wall_band(w_s, 0.0, sf_u0)
    wall_band(w_s, sf_u1, w_s.L)
    # White stucco spandrel header above storefront
    w_s.q("JL_Stucco", sf_u0, sf_u1, sf_head, WALL_TOP_Y, 0.0, STUCCO_WHITE)
    # Wainscot sill under the window section (u = sf_u0 .. 8.35); customer glass door occupies u = [8.35 .. 10.10]
    door_u0, door_u1 = 8.35, sf_u1
    w_s.q("JL_Stucco", sf_u0, door_u0, FOUND_BOT, B + 0.88, 0.02, WAINSCOT_GREY, grime=False)
    w_s.b("JL_Concrete", sf_u0 - 0.04, door_u0 + 0.02, B + 0.84, B + 0.92, -0.18, 0.08, SIDEWALK_CONC, bottom=True)

    # Recessed dark-bronze aluminum storefront framing + glass panes (alpha ~0.36!)
    # Window section: 3 wide recessed bays with transom bar at B + 2.48
    n_win = 3
    w_s.b("JL_Metal", sf_u0, sf_u1, sf_head - 0.08, sf_head + 0.02, -0.22, 0.04, BRONZE_FRAME, bottom=True)
    w_s.b("JL_Metal", sf_u0, door_u0, B + 0.92, B + 1.00, -0.20, 0.02, BRONZE_FRAME)
    w_s.b("JL_Metal", sf_u0, sf_u1, B + 2.42, B + 2.50, -0.16, 0.01, BRONZE_FRAME, ends=False)
    for i in range(n_win + 1):
        u = sf_u0 + (door_u0 - sf_u0) * i / n_win
        w_s.b("JL_Metal", u - 0.045, u + 0.045, B + 0.92, sf_head, -0.18, 0.03, BRONZE_FRAME, top=False)
    # Single clean double-sided glass sheet across window bays (lower & transom)
    w_s.q("JL_Glass", sf_u0 + 0.04, door_u0 - 0.04, B + 0.98, sf_head - 0.06, -0.11, GLASS_TINT)

    # Customer glass entry door (u = 8.35 .. 10.10) with bronze frame, kickplate & chrome push bar
    dm = 0.5 * (door_u0 + door_u1)
    for u in (door_u0, door_u1):
        w_s.b("JL_Metal", u - 0.05, u + 0.05, BAY_FLOOR_Y, sf_head, -0.20, 0.03, BRONZE_FRAME, top=False)
    w_s.b("JL_Metal", door_u0, door_u1, BAY_FLOOR_Y, BAY_FLOOR_Y + 0.22, -0.16, -0.06, BRONZE_FRAME, ends=False)
    w_s.b("JL_Metal", door_u0 + 0.05, door_u1 - 0.05, BAY_FLOOR_Y + 1.00, BAY_FLOOR_Y + 1.06, -0.08, 0.02, ALU, ends=False)
    w_s.q("JL_Glass", door_u0 + 0.05, door_u1 - 0.05, BAY_FLOOR_Y + 0.22, sf_head - 0.06, -0.11, GLASS_TINT)
    # Entry concrete threshold pad outside customer door
    w_s.b("JL_Concrete", door_u0 - 0.20, door_u1 + 0.20, B - 0.35, BAY_FLOOR_Y - 0.01, 0.0, 0.95, SIDEWALK_CONC, bottom=False)

    # ---- E. CUSTOMER WAITING LOBBY INTERIOR (visible through alpha ~0.36 glass!) ----
    lx0, lx1 = -20.80, -10.25
    lz0, lz1 = SOUTH_WING_Z + 0.24, -169.58
    l_ceil = B + 3.22

    # Light tiled concrete lobby floor + warm interior walls + drop ceiling
    quad("JL_Concrete", [(lx0, BAY_FLOOR_Y, lz1), (lx1, BAY_FLOOR_Y, lz1), (lx1, BAY_FLOOR_Y, lz0), (lx0, BAY_FLOOR_Y, lz0)], srgb(228, 222, 212))
    quad("JL_Stucco", [(lx0, l_ceil, lz0), (lx1, l_ceil, lz0), (lx1, l_ceil, lz1), (lx0, l_ceil, lz1)], mul(STUCCO_WHITE, 0.94))
    # Interior north divider wall (between lobby & Bay 3) with glazed customer observation window!
    w_div = Wall((lx0, lz0), (lx1, lz0))
    w_div.q("JL_Stucco", 0.0, w_div.L, BAY_FLOOR_Y, WAINSCOT_TOP, 0.0, WAINSCOT_GREY)
    w_div.q("JL_Stucco", 0.0, 2.2, WAINSCOT_TOP, l_ceil, 0.0, LOBBY_WALL)
    w_div.q("JL_Stucco", 7.4, w_div.L, WAINSCOT_TOP, l_ceil, 0.0, LOBBY_WALL)
    w_div.q("JL_Stucco", 2.2, 7.4, B + 2.65, l_ceil, 0.0, LOBBY_WALL)
    w_div.b("JL_Metal", 2.2, 7.4, WAINSCOT_TOP, B + 2.65, -0.08, 0.06, BRONZE_FRAME, ends=True)
    w_div.q("JL_Glass", 2.26, 7.34, WAINSCOT_TOP + 0.06, B + 2.59, -0.01, GLASS_TINT)
    # Interior west & east lobby walls (lx0 faces East +X; lx1 faces West -X)
    quad("JL_Stucco", [(lx0, BAY_FLOOR_Y, lz1), (lx0, BAY_FLOOR_Y, lz0), (lx0, l_ceil, lz0), (lx0, l_ceil, lz1)], LOBBY_WALL)
    quad("JL_Stucco", [(lx1, BAY_FLOOR_Y, lz0), (lx1, BAY_FLOOR_Y, lz1), (lx1, l_ceil, lz1), (lx1, l_ceil, lz0)], LOBBY_WALL)

    # Recessed glowing LED ceiling panels in lobby
    for px in (-18.2, -15.4, -12.6):
        for pz in (-174.6, -171.6):
            quad("JL_Signage", [(px - 0.55, l_ceil - 0.02, pz - 0.28), (px + 0.55, l_ceil - 0.02, pz - 0.28),
                                (px + 0.55, l_ceil - 0.02, pz + 0.28), (px - 0.55, l_ceil - 0.02, pz + 0.28)], WHITE, SW["warm"])

    # L-shaped Customer Service Counter + POS computer monitor + brochure rack
    cx, cz = -14.2, -173.4
    box("JL_Stucco", (cx, BAY_FLOOR_Y + 0.50, cz), (3.40, 1.00, 0.72), LOBBY_COUNTER, 0.0, "b")
    box("JL_Metal", (cx, BAY_FLOOR_Y + 1.03, cz), (3.52, 0.06, 0.84), DARK_CHARCOAL, 0.0, "")
    box("JL_Stucco", (cx - 1.45, BAY_FLOOR_Y + 0.50, cz - 1.05), (0.68, 1.00, 1.55), LOBBY_COUNTER, 0.0, "b")
    box("JL_Metal", (cx - 1.45, BAY_FLOOR_Y + 1.03, cz - 1.05), (0.78, 0.06, 1.65), DARK_CHARCOAL, 0.0, "")
    # POS monitor & stand on counter
    box("JL_Metal", (cx + 0.35, BAY_FLOOR_Y + 1.15, cz), (0.12, 0.18, 0.12), DARK_CHARCOAL, 0.0, "b")
    box("JL_Metal", (cx + 0.35, BAY_FLOOR_Y + 1.38, cz), (0.48, 0.32, 0.04), DARK_CHARCOAL, 0.12, "")
    quad("JL_Signage", [(cx + 0.14, BAY_FLOOR_Y + 1.25, cz + 0.025), (cx + 0.56, BAY_FLOOR_Y + 1.25, cz + 0.025),
                        (cx + 0.56, BAY_FLOOR_Y + 1.51, cz + 0.025), (cx + 0.14, BAY_FLOOR_Y + 1.51, cz + 0.025)], WHITE, SW["blue"])

    # 4 Modern Customer Waiting Chairs along the South storefront window
    for ch_x in (-17.8, -16.8, -15.8, -14.8):
        ch_z = -170.75
        box("JL_Metal", (ch_x, BAY_FLOOR_Y + 0.44, ch_z), (0.54, 0.08, 0.50), LOBBY_CHAIR, 0.0, "")
        box("JL_Metal", (ch_x, BAY_FLOOR_Y + 0.72, ch_z + 0.22), (0.54, 0.48, 0.07), LOBBY_CHAIR, 0.0, "")
        for sx in (-0.23, 0.23):
            for sz in (-0.20, 0.20):
                cyl("JL_Metal", (ch_x + sx, BAY_FLOOR_Y, ch_z + sz), (ch_x + sx, BAY_FLOOR_Y + 0.42, ch_z + sz), 0.016, 0.016, 4, ALU, cap_top=False)

    # Potted Indoor Green Plant in a ceramic terracotta planter near SW window corner
    plx, plz = -18.55, -170.45
    cyl("JL_Stucco", (plx, BAY_FLOOR_Y, plz), (plx, BAY_FLOOR_Y + 0.46, plz), 0.17, 0.24, 8, PLANTER_TERRACOTTA)
    cyl("JL_Stucco", (plx, BAY_FLOOR_Y + 0.42, plz), (plx, BAY_FLOOR_Y + 0.48, plz), 0.21, 0.21, 8, DARK_CHARCOAL)
    for k in range(7):
        ang = k * (2.0 * math.pi / 7.0) + 0.3
        dx, dz = math.cos(ang), math.sin(ang)
        h_tip = 0.88 + 0.24 * (k % 3)
        r_tip = 0.30 + 0.08 * (k % 2)
        p0 = V(plx, BAY_FLOOR_Y + 0.45, plz)
        p1 = V(plx + dx * r_tip * 0.55 - dz * 0.10, BAY_FLOOR_Y + 0.45 + h_tip * 0.65, plz + dz * r_tip * 0.55 + dx * 0.10)
        p2 = V(plx + dx * r_tip, BAY_FLOOR_Y + 0.45 + h_tip, plz + dz * r_tip)
        p3 = V(plx + dx * r_tip * 0.55 + dz * 0.10, BAY_FLOOR_Y + 0.45 + h_tip * 0.65, plz + dz * r_tip * 0.55 - dx * 0.10)
        face("JL_Grass", [p0, p1, p2, p3], [(0.0, 0.0), (0.5, 0.3), (1.0, 0.5), (0.5, 0.7)], PLANT_GREEN)
        face("JL_Grass", [p0, p3, p2, p1], [(0.0, 0.0), (0.5, 0.3), (1.0, 0.5), (0.5, 0.7)], mul(PLANT_GREEN, 0.85))

    # Hanging Glowing Neon 'OPEN' Sign inside the South storefront window (facing Hawthorne!)
    u_open = sf_u0 + 2.75
    w_s.b("JL_Metal", u_open - 0.46, u_open + 0.46, B + 1.80, B + 2.24, -0.34, -0.26, DARK_CHARCOAL)
    w_s.q("JL_Signage", u_open - 0.43, u_open + 0.43, B + 1.83, B + 2.21, -0.255, WHITE, EM_OPEN)
    for du in (-0.34, 0.34):
        cyl("JL_Metal", w_s.p(u_open + du, B + 2.24, -0.30), w_s.p(u_open + du, sf_head - 0.05, -0.30), 0.008, 0.008, 4, ALU, cap_top=False)

    # ---- F. 3 REAL OPEN RECESSED DRIVE-THRU SERVICE BAYS ----
    _build_service_bays_interior()


def _pipe_bollard(x, z, lift=LOT, h=1.02, col=SAFETY_RED, band=True):
    """Protective painted steel pipe bollard with domed cap & optional white reflective collar."""
    y = dem(x, z) + lift
    cyl("JL_Metal", (x, y - 0.12, z), (x, y + h, z), 0.088, 0.088, 8, col, cap_top=True)
    cyl("JL_Metal", (x, y + h, z), (x, y + h + 0.045, z), 0.086, 0.035, 8, col, cap_top=True)
    if band:
        cyl("JL_Metal", (x, y + h - 0.24, z), (x, y + h - 0.12, z), 0.092, 0.092, 8, WHITE, cap_top=False)
    mark(f"BOLLARD_{len(MARK):03d}", (x, y, z), 0.0, (0.20, h, 0.20))


def _build_service_bays_interior():
    """3 real open drive-thru bays: concrete floors, recessed oil pits with yellow curbs & grating,
    raised glazed overhead roll-up doors, red bollards, overhead hose reels, shop lights, tool chest & oil drum rack."""
    global OBJ
    OBJ = "JL_ServiceBays"

    ix0, ix1 = -21.02, -10.12
    iz_n, iz_s = -190.22, SOUTH_WING_Z + 0.02
    ceil_y = WALL_TOP_Y + 0.15

    # Interior north wall (faces South +Z into Bay 1) & south partition wall (faces North -Z into Bay 3)
    quad("JL_Stucco", [(ix0, BAY_FLOOR_Y, iz_n), (ix1, BAY_FLOOR_Y, iz_n), (ix1, WAINSCOT_TOP, iz_n), (ix0, WAINSCOT_TOP, iz_n)], WAINSCOT_GREY)
    quad("JL_Stucco", [(ix0, WAINSCOT_TOP, iz_n), (ix1, WAINSCOT_TOP, iz_n), (ix1, ceil_y, iz_n), (ix0, ceil_y, iz_n)], mul(STUCCO_WHITE, 0.92))

    # South interior wall separating Bay 3 from Customer Lobby (with observation window cutout matching lobby)
    quad("JL_Stucco", [(ix1, BAY_FLOOR_Y, iz_s), (ix0, BAY_FLOOR_Y, iz_s), (ix0, WAINSCOT_TOP, iz_s), (ix1, WAINSCOT_TOP, iz_s)], WAINSCOT_GREY)
    quad("JL_Stucco", [(-18.6, WAINSCOT_TOP, iz_s), (ix0, WAINSCOT_TOP, iz_s), (ix0, ceil_y, iz_s), (-18.6, ceil_y, iz_s)], mul(STUCCO_WHITE, 0.92))
    quad("JL_Stucco", [(ix1, WAINSCOT_TOP, iz_s), (-13.4, WAINSCOT_TOP, iz_s), (-13.4, ceil_y, iz_s), (ix1, ceil_y, iz_s)], mul(STUCCO_WHITE, 0.92))
    quad("JL_Stucco", [(-13.4, B + 2.65, iz_s), (-18.6, B + 2.65, iz_s), (-18.6, ceil_y, iz_s), (-13.4, ceil_y, iz_s)], mul(STUCCO_WHITE, 0.92))

    # Open shop ceiling + painted white structural steel roof rafters & center H-columns between bays
    quad("JL_Stucco", [(ix0, ceil_y, iz_n), (ix1, ceil_y, iz_n), (ix1, ceil_y, iz_s), (ix0, ceil_y, iz_s)], mul(STUCCO_WHITE, 0.85))
    for rx in np.linspace(ix0 + 1.2, ix1 - 1.2, 5):
        box("JL_Metal", (rx, ceil_y - 0.14, 0.5 * (iz_n + iz_s)), (0.14, 0.24, iz_s - iz_n), ALU, 0.0, "t")

    # Center interior steel columns between bays (keep interior bays open & interconnected like real Jiffy Lube)
    for pier_z in (-185.48, -180.92):
        # West & East interior pier faces + center structural steel column
        box("JL_Stucco", (ix0 + 0.18, 0.5 * (BAY_FLOOR_Y + ceil_y), pier_z), (0.36, ceil_y - BAY_FLOOR_Y, 0.92), mul(STUCCO_WHITE, 0.92), 0.0, "tbw")
        box("JL_Stucco", (ix1 - 0.18, 0.5 * (BAY_FLOOR_Y + ceil_y), pier_z), (0.36, ceil_y - BAY_FLOOR_Y, 0.92), mul(STUCCO_WHITE, 0.92), 0.0, "tbe")
        box("JL_Metal", (-15.55, 0.5 * (BAY_FLOOR_Y + ceil_y), pier_z), (0.28, ceil_y - BAY_FLOOR_Y, 0.28), ALU, 0.0, "tb")
        # Yellow safety column base guard
        box("JL_Metal", (-15.55, BAY_FLOOR_Y + 0.55, pier_z), (0.32, 1.10, 0.32), SAFETY_YELLOW, 0.0, "b")

    # Concrete floor strips between bays (around pits)
    for z_lo, z_hi in ((iz_n, BAYS[0][1]), (BAYS[0][2], BAYS[1][1]), (BAYS[1][2], BAYS[2][1]), (BAYS[2][2], iz_s)):
        quad("JL_Concrete", [(ix0, BAY_FLOOR_Y, z_hi), (ix1, BAY_FLOOR_Y, z_hi), (ix1, BAY_FLOOR_Y, z_lo), (ix0, BAY_FLOOR_Y, z_lo)], BAY_CONCRETE)

    # Build each of the 3 drive-thru service bays
    pit_x0, pit_x1 = -19.10, -12.00
    pit_half_w = 0.56
    pit_depth = 1.12

    for idx, (label, zb0, zb1) in enumerate(BAYS):
        zc = 0.5 * (zb0 + zb1)
        pz0, pz1 = zc - pit_half_w, zc + pit_half_w

        # Concrete floor slabs around the recessed service pit (West entry, East exit, North & South wheel lanes)
        quad("JL_Concrete", [(ix0 - 0.25, BAY_FLOOR_Y, zb1), (pit_x0, BAY_FLOOR_Y, zb1), (pit_x0, BAY_FLOOR_Y, zb0), (ix0 - 0.25, BAY_FLOOR_Y, zb0)], BAY_CONCRETE)
        quad("JL_Concrete", [(pit_x1, BAY_FLOOR_Y, zb1), (ix1 + 0.25, BAY_FLOOR_Y, zb1), (ix1 + 0.25, BAY_FLOOR_Y, zb0), (pit_x1, BAY_FLOOR_Y, zb0)], BAY_CONCRETE)
        quad("JL_Concrete", [(pit_x0, BAY_FLOOR_Y, pz0), (pit_x1, BAY_FLOOR_Y, pz0), (pit_x1, BAY_FLOOR_Y, zb0), (pit_x0, BAY_FLOOR_Y, zb0)], BAY_CONCRETE)
        quad("JL_Concrete", [(pit_x0, BAY_FLOOR_Y, zb1), (pit_x1, BAY_FLOOR_Y, zb1), (pit_x1, BAY_FLOOR_Y, pz1), (pit_x0, BAY_FLOOR_Y, pz1)], BAY_CONCRETE)

        # Sloped concrete threshold aprons transitioning cleanly from exterior DEM+LOT into BAY_FLOOR_Y
        for side_x, out_x in ((-21.20, -21.85), (-9.92, -9.27)):
            g0 = dem(out_x, zb0) + LOT
            g1 = dem(out_x, zb1) + LOT
            if out_x < side_x:
                quad("JL_Concrete", [(out_x, g1, zb1), (side_x, BAY_FLOOR_Y, zb1), (side_x, BAY_FLOOR_Y, zb0), (out_x, g0, zb0)], SIDEWALK_CONC)
            else:
                quad("JL_Concrete", [(side_x, BAY_FLOOR_Y, zb1), (out_x, g1, zb1), (out_x, g0, zb0), (side_x, BAY_FLOOR_Y, zb0)], SIDEWALK_CONC)

        # Recessed Dark Oil-Change Service Pit (walls, deep pit floor, safety-yellow curb guides & steel grating!)
        py_bot = BAY_FLOOR_Y - pit_depth
        quad("JL_Concrete", [(pit_x0, py_bot, pz1), (pit_x1, py_bot, pz1), (pit_x1, py_bot, pz0), (pit_x0, py_bot, pz0)], mul(PIT_DARK, 0.7))
        # Pit inner side walls
        quad("JL_Concrete", [(pit_x0, py_bot, pz0), (pit_x1, py_bot, pz0), (pit_x1, BAY_FLOOR_Y, pz0), (pit_x0, BAY_FLOOR_Y, pz0)], PIT_DARK)
        quad("JL_Concrete", [(pit_x1, py_bot, pz1), (pit_x0, py_bot, pz1), (pit_x0, BAY_FLOOR_Y, pz1), (pit_x1, BAY_FLOOR_Y, pz1)], PIT_DARK)
        quad("JL_Concrete", [(pit_x0, py_bot, pz1), (pit_x0, py_bot, pz0), (pit_x0, BAY_FLOOR_Y, pz0), (pit_x0, BAY_FLOOR_Y, pz1)], mul(PIT_DARK, 0.85))
        quad("JL_Concrete", [(pit_x1, py_bot, pz0), (pit_x1, py_bot, pz1), (pit_x1, BAY_FLOOR_Y, pz1), (pit_x1, BAY_FLOOR_Y, pz0)], mul(PIT_DARK, 0.85))

        # Safety-yellow steel tire curb guide rails along BOTH sides of the pit (angled entry flare!)
        for s_dir, z_edge in ((-1, pz0 - 0.08), (1, pz1 + 0.08)):
            box("JL_Metal", (0.5 * (pit_x0 + pit_x1), BAY_FLOOR_Y + 0.065, z_edge), (pit_x1 - pit_x0 + 0.40, 0.13, 0.10), SAFETY_YELLOW, 0.0, "b")
        # Safety-yellow steel grating covers at front & rear ends of the pit + sliding oil-drain catch tray in middle
        for gx in (pit_x0 + 0.65, pit_x1 - 0.65):
            box("JL_Metal", (gx, BAY_FLOOR_Y - 0.015, zc), (1.20, 0.04, 2.0 * pit_half_w - 0.04), SAFETY_YELLOW, 0.0, "b")
            # Dark grate slot strips across top
            for sl in (-0.36, -0.12, 0.12, 0.36):
                box("JL_Metal", (gx + sl, BAY_FLOOR_Y + 0.008, zc), (0.05, 0.01, 2.0 * pit_half_w - 0.12), DARK_CHARCOAL, 0.0, "b")
        # Rolling dark steel oil drain pan bridging the pit
        box("JL_Metal", (-15.55, BAY_FLOOR_Y - 0.14, zc), (1.10, 0.14, 2.0 * pit_half_w - 0.06), DARK_CHARCOAL, 0.0, "b")

        # Raised Glazed Overhead Roll-Up Garage Doors at BOTH West (-X) and East (+X) bay openings!
        for x_face, x_in_dir in ((-21.08, +1.0), (-10.04, -1.0)):
            # Bottom 1.5 door sections visible rolled up at top lintel (BAY_HEAD_Y - 0.56 .. BAY_HEAD_Y)
            door_w = (zb1 - zb0) - 0.08
            y_bot_door = BAY_HEAD_Y - 0.54
            box("JL_Metal", (x_face + x_in_dir * 0.08, y_bot_door + 0.06, zc), (0.07, 0.12, door_w), ALU, 0.0, "")
            box("JL_Metal", (x_face + x_in_dir * 0.08, BAY_HEAD_Y - 0.06, zc), (0.07, 0.12, door_w), ALU, 0.0, "")
            # 4 Glazed vision panels across the hanging door section
            for k in range(5):
                zm = zb0 + 0.06 + (door_w - 0.04) * k / 4.0
                box("JL_Metal", (x_face + x_in_dir * 0.08, y_bot_door + 0.27, zm), (0.07, 0.34, 0.07), ALU, 0.0, "tb")
            quad("JL_Glass", [
                (x_face + x_in_dir * 0.08, y_bot_door + 0.11, zb0 + 0.08),
                (x_face + x_in_dir * 0.08, y_bot_door + 0.11, zb1 - 0.08),
                (x_face + x_in_dir * 0.08, BAY_HEAD_Y - 0.11, zb1 - 0.08),
                (x_face + x_in_dir * 0.08, BAY_HEAD_Y - 0.11, zb0 + 0.08),
            ], GLASS_DOOR_PANE)

            # Interior vertical & horizontal overhead steel tracks + ceiling-stowed horizontal door panels!
            for z_tr in (zb0 + 0.05, zb1 - 0.05):
                box("JL_Metal", (x_face + x_in_dir * 0.12, 0.5 * (BAY_FLOOR_Y + BAY_HEAD_Y), z_tr), (0.05, BAY_HEAD_Y - BAY_FLOOR_Y, 0.05), GALV, 0.0, "tb")
                box("JL_Metal", (x_face + x_in_dir * 1.45, BAY_HEAD_Y + 0.06, z_tr), (2.60, 0.05, 0.05), GALV, 0.0, "")
            # Stowed horizontal panels overhead
            for p_i in range(3):
                px = x_face + x_in_dir * (0.58 + p_i * 0.68)
                box("JL_Metal", (px, BAY_HEAD_Y + 0.09, zc), (0.62, 0.04, door_w - 0.08), mul(ALU, 0.94), 0.0, "")

        # Red-Painted Steel Protective Pipe Bollards flanking EVERY bay jamb (West & East)
        for bx in (-21.62, -9.52):
            _pipe_bollard(bx, zb0 - 0.22, lift=LOT, h=1.02, col=SAFETY_RED, band=True)
            _pipe_bollard(bx, zb1 + 0.22, lift=LOT, h=1.02, col=SAFETY_RED, band=True)

        # Dual Overhead Fluorescent Shop Strip Lights per bay
        for lx in (-17.8, -13.2):
            box("JL_Metal", (lx, ceil_y - 0.12, zc), (2.30, 0.07, 0.28), ALU, 0.0, "b")
            quad("JL_Signage", [(lx - 1.08, ceil_y - 0.16, zc - 0.10), (lx + 1.08, ceil_y - 0.16, zc - 0.10),
                                (lx + 1.08, ceil_y - 0.16, zc + 0.10), (lx - 1.08, ceil_y - 0.16, zc + 0.10)], WHITE, SW["warm"])

        # Overhead Coiled Black Oil / Air Hose Reels suspended from rafters (2 per bay = 6 reels!)
        for rx, rz in ((-16.2, zb0 + 0.24), (-14.8, zb1 - 0.24)):
            # Steel ceiling hanger bracket
            box("JL_Metal", (rx, ceil_y - 0.28, rz), (0.08, 0.42, 0.26), SAFETY_RED, 0.0, "t")
            # Coiled black rubber hose reel drum
            cyl("JL_Metal", (rx - 0.14, ceil_y - 0.56, rz), (rx + 0.14, ceil_y - 0.56, rz), 0.22, 0.22, 10, DARK_CHARCOAL, cap_top=True, cap_bot=True)
            cyl("JL_Metal", (rx - 0.16, ceil_y - 0.56, rz), (rx - 0.14, ceil_y - 0.56, rz), 0.25, 0.25, 10, SAFETY_RED, cap_top=True, cap_bot=True)
            cyl("JL_Metal", (rx + 0.14, ceil_y - 0.56, rz), (rx + 0.16, ceil_y - 0.56, rz), 0.25, 0.25, 10, SAFETY_RED, cap_top=True, cap_bot=True)
            # Dangling black oil/air supply hose & brass nozzle hanging down to mechanic reach height
            cyl("JL_Metal", (rx, ceil_y - 0.72, rz), (rx + 0.06, B + 2.05, rz), 0.018, 0.018, 5, DARK_CHARCOAL, cap_top=False)
            cyl("JL_Metal", (rx + 0.06, B + 1.88, rz), (rx + 0.06, B + 2.05, rz), 0.026, 0.022, 5, SAFETY_YELLOW)

    # ---- SHOP INTERIOR EQUIPMENT ----
    # 1. Red Rolling Mechanic's Tool Chest (along south interior wall of Bay 3, clearly visible from outside!)
    tx, tz = -18.10, iz_s - 0.42
    box("JL_Metal", (tx, BAY_FLOOR_Y + 0.58, tz), (1.36, 0.96, 0.58), SAFETY_RED, 0.0, "b")
    box("JL_Metal", (tx, BAY_FLOOR_Y + 1.09, tz), (1.40, 0.06, 0.62), DARK_CHARCOAL, 0.0, "")
    # 5 horizontal tool drawers with bright aluminum pulls
    for di in range(5):
        dy = BAY_FLOOR_Y + 0.20 + di * 0.175
        box("JL_Metal", (tx, dy, tz - 0.30), (1.22, 0.13, 0.025), mul(SAFETY_RED, 0.92), 0.0, "s")
        box("JL_Metal", (tx, dy + 0.035, tz - 0.32), (0.96, 0.024, 0.022), ALU, 0.0, "s")
    # 4 caster wheels
    for dx in (-0.56, 0.56):
        for dz in (-0.22, 0.22):
            cyl("JL_Metal", (tx + dx, BAY_FLOOR_Y, tz + dz), (tx + dx, BAY_FLOOR_Y + 0.10, tz + dz), 0.055, 0.055, 6, DARK_CHARCOAL)

    # 2. Heavy Steel Oil Drum Rack with 4 55-Gallon Motor Oil Drums (along north interior shop wall of Bay 1)
    rx0, rz0 = -16.80, iz_n + 0.46
    # Steel rack frame
    for dx in (-1.55, 0.0, 1.55):
        for dz in (-0.34, 0.34):
            box("JL_Metal", (rx0 + dx, BAY_FLOOR_Y + 0.72, rz0 + dz), (0.06, 1.44, 0.06), DARK_CHARCOAL, 0.0, "b")
    box("JL_Metal", (rx0, BAY_FLOOR_Y + 0.14, rz0), (3.16, 0.06, 0.74), DARK_CHARCOAL, 0.0, "")
    box("JL_Metal", (rx0, BAY_FLOOR_Y + 1.18, rz0), (3.16, 0.06, 0.74), DARK_CHARCOAL, 0.0, "")
    # 4 55-gallon drums (alternating Pennzoil gold, oil blue, safety red, dark oil)
    drum_cols = (DRUM_GOLD, DRUM_BLUE, SAFETY_RED, DRUM_BLUE)
    for k, dc in enumerate(drum_cols):
        dx = rx0 - 1.12 + k * 0.75
        cyl("JL_Metal", (dx, BAY_FLOOR_Y + 0.17, rz0), (dx, BAY_FLOOR_Y + 1.07, rz0), 0.29, 0.29, 10, dc, cap_top=True)
        # Rolled steel reinforcement ribs around drum
        for ry in (0.44, 0.78):
            cyl("JL_Metal", (dx, BAY_FLOOR_Y + ry, rz0), (dx, BAY_FLOOR_Y + ry + 0.035, rz0), 0.305, 0.305, 10, mul(dc, 0.85), cap_top=False)
    # Upper shelf fluid jugs
    for k in range(6):
        jx = rx0 - 1.25 + k * 0.50
        box("JL_Metal", (jx, BAY_FLOOR_Y + 1.38, rz0), (0.24, 0.34, 0.22), SAFETY_YELLOW if k % 2 == 0 else ALU, 0.0, "b")

    # 3. Shop Diagnostic Workbench & Computer Cart near Bay 3 / Lobby observation window
    wx, wz = -15.40, iz_s - 0.42
    box("JL_Metal", (wx, BAY_FLOOR_Y + 0.48, wz), (1.15, 0.96, 0.58), DARK_CHARCOAL, 0.0, "b")
    box("JL_Metal", (wx, BAY_FLOOR_Y + 1.26, wz + 0.10), (0.50, 0.36, 0.05), DARK_CHARCOAL, 0.0, "")
    quad("JL_Signage", [(wx + 0.21, BAY_FLOOR_Y + 1.12, wz + 0.07), (wx - 0.21, BAY_FLOOR_Y + 1.12, wz + 0.07),
                        (wx - 0.21, BAY_FLOOR_Y + 1.40, wz + 0.07), (wx + 0.21, BAY_FLOOR_Y + 1.40, wz + 0.07)], WHITE, SW["blue"])


# =============================================================================
# 3. OFFICIAL CRISP 'jiffy lube' SIGNAGE, BAY PLAQUES & CORNER POLE SIGN
# =============================================================================

def _mount_jiffy_fascia_sign(w, u_center, v_center, scale=1.0, d_base=0.085):
    """Mounts circular stylized 'j' emblem 3D medallion + 3D backlit 'jiffy lube' channel letters on crimson fascia."""
    # Circular 3D backlit 'j' emblem medallion (to the left of the letters)
    r_emb = 0.34 * scale
    u_emb = u_center - 1.48 * scale
    p_back = w.p(u_emb, v_center, d_base)
    p_front = w.p(u_emb, v_center, d_base + 0.095)
    # Outer dark chrome/aluminum cylindrical rim
    cyl("JL_Metal", p_back, p_front, r_emb + 0.025, r_emb + 0.025, 16, DARK_CHARCOAL, cap_top=False)
    # Front backlit UV-mapped medallion disc (exact upright orientation on Wall!)
    n_seg = 16
    pts = []
    uvs = []
    u0, v0, u1, v1 = EM_LOGO_CIRCLE
    uc, vc = 0.5 * (u0 + u1), 0.5 * (v0 + v1)
    ru, rv = 0.47 * (u1 - u0), 0.47 * (v1 - v0)
    for i in range(n_seg):
        ang = 2.0 * math.pi * i / n_seg
        ca, sa = math.cos(ang), math.sin(ang)
        pts.append(w.p(u_emb + r_emb * ca, v_center + r_emb * sa, d_base + 0.098))
        uvs.append((uc + ru * ca, vc + rv * sa))
    face("JL_Signage", pts, uvs, WHITE)

    # 3D Backlit Channel Letters: bold 'jiffy' + sleek 'lube' right beside the emblem
    channel_letters(w, "jiffy", u_center - 0.30 * scale, v_center - 0.02 * scale, 1.38 * scale, d_base, depth=0.10,
                    font_path=FONT_BLACK, face_sw="white", side_col=DARK_CHARCOAL, res=1, height=0.58 * scale)
    channel_letters(w, "lube", u_center + 1.06 * scale, v_center + 0.02 * scale, 1.18 * scale, d_base, depth=0.10,
                    font_path=FONT_REG, face_sw="white", side_col=DARK_CHARCOAL, res=1, height=0.54 * scale)


def build_signage():
    global OBJ
    OBJ = "JL_Signage_Geo"

    v_sign = 0.5 * (WALL_TOP_Y + FASCIA_TOP_Y)  # Centered vertically on crimson upper fascia

    # 1. SOUTH FACADE (Hawthorne Blvd) — Official backlit jiffy lube sign
    w_s = Wall((-21.23, -169.43), (-9.92, -169.31))
    _mount_jiffy_fascia_sign(w_s, w_s.L * 0.50, v_sign, scale=1.08)

    # 2. WEST FACADE (SE Cesar E Chavez Blvd) — SW corner jiffy lube sign (exact match to haw_17_39th_se_corner.jpg!)
    w_w = Wall((-21.16, -190.57), (-21.23, -169.43))
    u_of_z_w = lambda z: (z - (-190.57)) / (-169.43 - (-190.57)) * w_w.L
    _mount_jiffy_fascia_sign(w_w, u_of_z_w(-172.35), v_sign, scale=0.96)

    # SIGNATURE SERVICE OIL CHANGE backlit header banner over the 3 West service bays
    u_b0, u_b1 = u_of_z_w(-188.6), u_of_z_w(-177.8)
    w_w.b("JL_Metal", u_b0 - 0.05, u_b1 + 0.05, WALL_TOP_Y + 0.14, FASCIA_TOP_Y - 0.14, 0.08, 0.14, DARK_CHARCOAL)
    w_w.q("JL_Signage", u_b0, u_b1, WALL_TOP_Y + 0.18, FASCIA_TOP_Y - 0.18, 0.145, WHITE, EM_BANNER)

    # 3. NORTH FACADE (southbound Chavez approach) — Official backlit jiffy lube sign
    w_n = Wall((-9.94, -190.52), (-21.16, -190.57))
    _mount_jiffy_fascia_sign(w_n, w_n.L * 0.50, v_sign, scale=1.02)

    # 4. BAY 1 / BAY 2 / BAY 3 Overhead Number Plaques (both West entry & East exit facades!)
    w_e = Wall((-9.92, -169.31), (-9.94, -190.52))
    u_of_z_e = lambda z: (z - (-169.31)) / (-190.52 - (-169.31)) * w_e.L
    bay_regs = (EM_BAY1, EM_BAY2, EM_BAY3)
    for (_, zb0, zb1), reg in zip(BAYS, bay_regs):
        zc = 0.5 * (zb0 + zb1)
        uw = u_of_z_w(zc)
        w_w.b("JL_Metal", uw - 0.54, uw + 0.54, BAY_HEAD_Y + 0.06, WALL_TOP_Y - 0.02, 0.0, 0.05, DARK_CHARCOAL)
        w_w.q("JL_Signage", uw - 0.50, uw + 0.50, BAY_HEAD_Y + 0.08, WALL_TOP_Y - 0.04, 0.054, WHITE, reg)

        ue = u_of_z_e(zc)
        w_e.b("JL_Metal", ue - 0.54, ue + 0.54, BAY_HEAD_Y + 0.06, WALL_TOP_Y - 0.02, 0.0, 0.05, DARK_CHARCOAL)
        w_e.q("JL_Signage", ue - 0.50, ue + 0.50, BAY_HEAD_Y + 0.08, WALL_TOP_Y - 0.04, 0.054, WHITE, reg)

    # 5. Sidewalk A-Frame Promo Sign standing on pier apron between Bay 1 & Bay 2 (exact match to bldg_1S1E01AD-22500-B1.jpg!)
    ax, az = -22.15, -185.45
    ay = dem(ax, az) + LOT
    yaw_a = math.radians(-12.0)
    R = np.array(Matrix.Rotation(yaw_a, 3, "Y"), dtype=np.float64)
    for sgn in (-1.0, 1.0):
        # Tilted A-frame panels (back-to-back)
        rot_tilt = R @ np.array(Matrix.Rotation(sgn * math.radians(11.0), 3, "Z"), dtype=np.float64)
        c_p = V(ax, ay + 0.50, az) + R @ V(sgn * 0.14, 0.0, 0.0)
        box("JL_Metal", c_p, (0.04, 0.96, 0.66), DARK_CHARCOAL, rot=rot_tilt)
        # Poster graphic facing outward
        q_pt = lambda x, y, z: c_p + rot_tilt @ V(x, y, z)
        if sgn < 0:
            quad("JL_Signage", [q_pt(-0.025, -0.42, -0.28), q_pt(-0.025, -0.42, 0.28), q_pt(-0.025, 0.42, 0.28), q_pt(-0.025, 0.42, -0.28)], WHITE, EM_AFRAME)
        else:
            quad("JL_Signage", [q_pt(0.025, -0.42, 0.28), q_pt(0.025, -0.42, -0.28), q_pt(0.025, 0.42, -0.28), q_pt(0.025, 0.42, 0.28)], WHITE, EM_AFRAME)

    # 6. Jiffy Lube Corner Pole Sign (prominently positioned near NE corner of Chavez & Hawthorne, clear of sidewalks!)
    px, pz = -26.85, -167.20
    py = dem(px, pz) + WALK - 0.02
    yaw_p = math.radians(38.0)  # Angled to face BOTH SE Hawthorne and SE Chavez traffic!
    Rp = np.array(Matrix.Rotation(yaw_p, 3, "Y"), dtype=np.float64)

    def qp(x, y, z):
        return V(px, py, pz) + Rp @ V(x, y, z)

    # Concrete plinth pedestal + dark steel cylindrical sign pole
    box("JL_Concrete", (px, py + 0.28, pz), (0.86, 0.62, 0.86), SIDEWALK_CONC, yaw_p, "b")
    cyl("JL_Metal", (px, py + 0.56, pz), (px, py + 3.45, pz), 0.14, 0.13, 10, DARK_CHARCOAL)
    # Double-sided illuminated crimson & white Jiffy Lube sign cabinet (H = 2.40 m, W = 2.25 m)
    cab_y = 4.55
    cab_w, cab_h, cab_d = 2.28, 2.34, 0.38
    box("JL_Metal", (px, py + cab_y, pz), (cab_w, cab_h, cab_d), CRIMSON_DARK, yaw_p, "")
    # Subtle aluminum edge trim top & bottom
    box("JL_Metal", (px, py + cab_y + cab_h * 0.5 + 0.04, pz), (cab_w + 0.08, 0.08, cab_d + 0.06), ALU, yaw_p, "")
    box("JL_Metal", (px, py + cab_y - cab_h * 0.5 - 0.04, pz), (cab_w + 0.08, 0.08, cab_d + 0.06), ALU, yaw_p, "")

    hw, hh, hd = cab_w * 0.475, cab_h * 0.475, cab_d * 0.5 + 0.008
    # Front face (+Z local) and Back face (-Z local)
    quad("JL_Signage", [qp(-hw, cab_y - hh, hd), qp(hw, cab_y - hh, hd), qp(hw, cab_y + hh, hd), qp(-hw, cab_y + hh, hd)], WHITE, EM_POLE_SIGN)
    quad("JL_Signage", [qp(hw, cab_y - hh, -hd), qp(-hw, cab_y - hh, -hd), qp(-hw, cab_y + hh, -hd), qp(hw, cab_y + hh, -hd)], WHITE, EM_POLE_SIGN)

    mark(f"POLE_{len(MARK):03d}", (px, py, pz), yaw_p, (0.86, 5.75, 0.86))


# =============================================================================
# 4. DRAPED ASPHALT SERVICE APRON, PAINTED ARROWS/STALLS, CONES & SIDEWALKS
# =============================================================================

def _paint_stripe(x0, z0, x1, z1, w=0.11, col=SAFETY_YELLOW, lift=0.015):
    L = math.hypot(x1 - x0, z1 - z0)
    if L < 1e-4:
        return
    dx, dz = (x1 - x0) / L, (z1 - z0) / L
    nx, nz = -dz * w * 0.5, dx * w * 0.5
    n = max(1, round(L / 3.0))
    for i in range(n):
        t0, t1 = i / n, (i + 1) / n
        ax, az = x0 + (x1 - x0) * t0, z0 + (z1 - z0) * t0
        bx, bz = x0 + (x1 - x0) * t1, z0 + (z1 - z0) * t1
        P = [(ax + nx, az + nz), (bx + nx, bz + nz), (bx - nx, bz - nz), (ax - nx, az - nz)]
        quad("JL_Paint", [(p[0], dem(*p) + LOT + lift, p[1]) for p in P], col, (0.0, 0.62, L / n * 0.35, 0.88))


def _paint_arrow(cx, cz, w, l, yaw, col=SAFETY_YELLOW, lift=0.018):
    """Draped directional arrow. yaw=0 points North (-Z); yaw=-pi/2 points East (+X)."""
    c, s = math.cos(yaw), math.sin(yaw)
    P = [(cx + c * a + s * b, cz - s * a + c * b) for a, b in ((-w * 0.5, l * 0.5), (w * 0.5, l * 0.5), (w * 0.5, -l * 0.5), (-w * 0.5, -l * 0.5))]
    quad("JL_Paint", [(p[0], dem(*p) + LOT + lift, p[1]) for p in P], col, PA_ARROW)


def _traffic_cone(x, z):
    """3D bright safety-orange traffic cone with heavy black rubber base & dual white reflective collars."""
    y = dem(x, z) + LOT
    # Weighted square dark-rubber base
    box("JL_Metal", (x, y + 0.025, z), (0.36, 0.05, 0.36), DARK_CHARCOAL, RNG.uniform(-0.3, 0.3), "b")
    # Tapered fluorescent orange cone body (bottom -> lower reflective band -> mid -> upper band -> tip)
    cyl("JL_Metal", (x, y + 0.05, z), (x, y + 0.32, z), 0.125, 0.088, 10, CONE_ORANGE, cap_top=False)
    cyl("JL_Metal", (x, y + 0.32, z), (x, y + 0.42, z), 0.088, 0.074, 10, WHITE, cap_top=False)
    cyl("JL_Metal", (x, y + 0.42, z), (x, y + 0.50, z), 0.074, 0.062, 10, CONE_ORANGE, cap_top=False)
    cyl("JL_Metal", (x, y + 0.50, z), (x, y + 0.62, z), 0.062, 0.044, 10, WHITE, cap_top=False)
    cyl("JL_Metal", (x, y + 0.62, z), (x, y + 0.72, z), 0.044, 0.028, 10, CONE_ORANGE, cap_top=True)


def build_site_apron():
    global OBJ
    OBJ = "JL_Site"

    # Parcel apron bounds (stays strictly inside Jiffy Lube parcel, clear of Chavez X=-36 & Hawthorne Z=-158 & neighbor East X=+8)
    AX_W, AX_E = -29.20, -4.60
    AZ_N, AZ_S = -197.60, -169.20

    # Draped asphalt service apron around the building (West bay entry, North lot, East exit)
    drape("JL_Asphalt", AX_W, -21.15, AZ_N, AZ_S, LOT, step=3.2)          # West drive-in apron
    drape("JL_Asphalt", -21.15, -9.85, AZ_N, -190.45, LOT, step=3.2)      # North parking apron
    drape("JL_Asphalt", -9.85, AX_E, AZ_N, AZ_S, LOT, step=3.2)           # East exit drive-out apron

    # Raised concrete sidewalks & curbs along SE Chavez (West) & SE Hawthorne (South), matching BOTH photos!
    # South sidewalk & corner apron (SE Hawthorne side, Z = -169.3 .. -164.4)
    drape("JL_Concrete", AX_W - 2.1, AX_E, -166.90, -164.40, WALK - 0.02, step=3.5, col=SIDEWALK_CONC)
    skirt("JL_Concrete", [(AX_W - 2.1, -164.40), (AX_E, -164.40)], WALK - 0.02, 0.24, SIDEWALK_CONC)

    # Lush green grass planter strips flanking the SW corner & Hawthorne facade (seen in haw_17_39th_se_corner.jpg!)
    drape("JL_Grass", -20.80, -9.80, -169.25, -166.90, KERB - 0.03, step=2.8, col=GRASS_GREEN)
    drape("JL_Grass", -28.80, -23.00, -169.25, -166.90, KERB - 0.03, step=2.8, col=GRASS_GREEN)
    # Concrete pedestrian path from corner sidewalk straight to the 1440 steps & South lobby door
    drape("JL_Concrete", -23.00, -20.80, -169.45, -166.90, WALK - 0.01, step=2.2, col=SIDEWALK_CONC)
    drape("JL_Concrete", -9.80, AX_E, -169.25, -166.90, WALK - 0.01, step=2.6, col=SIDEWALK_CONC)

    # West sidewalk & grass planter strip along SE Chavez Blvd (with wide driveway apron curb cut in front of bays!)
    drape("JL_Concrete", AX_W - 2.10, AX_W - 0.15, AZ_N, -166.90, WALK - 0.02, step=3.5, col=SIDEWALK_CONC)
    skirt("JL_Concrete", [(AX_W - 2.10, AZ_N), (AX_W - 2.10, -166.90)], WALK - 0.02, 0.24, SIDEWALK_CONC)
    # Concrete curb islands north & south of the main Chavez drive-in entrance (matching bldg_1S1E01AD-22500-B1.jpg!)
    for z0, z1 in ((AZ_N, -193.5), (-175.6, -169.2)):
        drape("JL_Grass", AX_W - 0.15, AX_W + 1.05, z0, z1, KERB - 0.02, step=2.6, col=GRASS_GREEN)
        drape("JL_Concrete", AX_W + 1.05, AX_W + 1.25, z0, z1, KERB, step=2.6, col=SIDEWALK_CONC)
        skirt("JL_Concrete", [(AX_W + 1.25, z1), (AX_W + 1.25, z0)], KERB, 0.22, SIDEWALK_CONC)
    # Concrete driveway apron flare between Chavez sidewalk & West asphalt apron
    drape("JL_Concrete", AX_W - 0.15, AX_W + 1.20, -193.5, -175.6, LOT + 0.005, step=3.0, col=SIDEWALK_CONC)

    # Raised concrete perimeter curb along North & East parcel boundaries
    drape("JL_Concrete", AX_W, AX_E, AZ_N - 0.22, AZ_N, KERB, step=4.0, col=SIDEWALK_CONC)
    skirt("JL_Concrete", [(AX_W, AZ_N), (AX_E, AZ_N)], KERB, 0.22, SIDEWALK_CONC)
    drape("JL_Concrete", AX_E, AX_E + 0.22, AZ_N, -166.90, KERB, step=4.0, col=SIDEWALK_CONC)
    skirt("JL_Concrete", [(AX_E, AZ_N), (AX_E, -166.90)], KERB, 0.22, SIDEWALK_CONC)

    # Crisp Yellow Painted Bay-Entry Guide Arrows (West apron pointing East into Bays 1, 2, 3 + East exit arrows!)
    for _, zb0, zb1 in BAYS:
        zc = 0.5 * (zb0 + zb1)
        _paint_arrow(-25.10, zc, 1.45, 2.10, -math.pi * 0.5, SAFETY_YELLOW)
        _paint_arrow(-6.90,  zc, 1.25, 1.85, -math.pi * 0.5, SAFETY_YELLOW)
        # Subtle bay lane guide stripes leading into each bay
        _paint_stripe(-23.20, zb0 + 0.15, -21.75, zb0 + 0.15, 0.09, SAFETY_YELLOW)
        _paint_stripe(-23.20, zb1 - 0.15, -21.75, zb1 - 0.15, 0.09, SAFETY_YELLOW)

    # Diagonal Yellow Striped Parking Stalls & No-Parking Hash Zone (North of Bay 1, matching bldg_1S1E01AD-22500-B1.jpg!)
    # Diagonal no-parking yellow hash stripes right beside Bay 1 on the West apron
    for k in range(6):
        zz = -195.8 + k * 0.92
        _paint_stripe(-26.8, zz + 0.55, -22.2, zz - 0.35, 0.11, SAFETY_YELLOW)
    _paint_stripe(-26.8, -196.2, -26.8, -190.4, 0.11, SAFETY_YELLOW)
    _paint_stripe(-22.2, -196.2, -22.2, -190.4, 0.11, SAFETY_YELLOW)

    # 4 Angled customer parking stalls along the North apron (with concrete wheel stops!)
    for k in range(5):
        sx = -20.8 + k * 2.85
        _paint_stripe(sx, -197.2, sx + 0.95, -192.2, 0.11, SAFETY_YELLOW)
        if k < 4:
            wx, wz = sx + 1.42, -196.65
            box("JL_Concrete", (wx, dem(wx, wz) + LOT + 0.065, wz), (1.75, 0.13, 0.16), SIDEWALK_CONC, 0.18, "b")

    # 6 Bright Orange 3D Traffic Cones guarding the 3 West service bay entries (matching bldg_1S1E01AD-22500-B1.jpg!)
    cone_coords = [
        (-22.45, -188.95), (-22.65, -186.55),   # Bay 1 entry guard cones
        (-22.50, -184.45), (-22.40, -182.05),   # Bay 2 entry guard cones
        (-22.55, -179.85), (-22.45, -177.45),   # Bay 3 entry guard cones
    ]
    for cx, cz in cone_coords:
        _traffic_cone(cx, cz)


# =============================================================================
# 5. LAYER-2 COLLIDER BOXES (JiffyLube_Markers — Open Drive-Thru Bays!)
# =============================================================================

def build_colliders():
    """Exact BOX_* colliders for walls, bay piers, roof header, and bay floors so bays feel physically deep."""
    lo = B - 0.50
    hi_wall = FASCIA_TOP_Y

    # South Customer Waiting Lobby solid volume
    solid(X_W, -9.92, lo, hi_wall, SOUTH_WING_Z, Z_S)
    # North end solid wall/pier
    solid(-21.16, -9.94, lo, hi_wall, Z_N, BAYS[0][1])
    # West facade bay piers (between Bay 1-2 and Bay 2-3)
    solid(-21.24, -20.84, lo, hi_wall, BAYS[0][2], BAYS[1][1])
    solid(-21.24, -20.84, lo, hi_wall, BAYS[1][2], BAYS[2][1])
    # East facade bay piers (between Bay 1-2 and Bay 2-3)
    solid(-10.28, -9.72, lo, hi_wall, BAYS[0][2], BAYS[1][1])
    solid(-10.28, -9.72, lo, hi_wall, BAYS[1][2], BAYS[2][1])
    # Interior steel support columns between the 3 drive-thru bays
    solid(-15.72, -15.38, BAY_FLOOR_Y, hi_wall, -185.64, -185.32)
    solid(-15.72, -15.38, BAY_FLOOR_Y, hi_wall, -181.08, -180.76)
    # Solid upper lintel, crimson fascia & mansard roof volume above the open 3.42 m drive-thru bay heads
    solid(X_W - 0.20, X_E + 0.20, BAY_HEAD_Y, ROOF_CREST_Y, Z_N - 0.20, Z_S + 0.20)
    # Walkable/drivable bay floor slabs (Layer-1 floor markers)
    for _, zb0, zb1 in BAYS:
        solid(-21.20, -9.92, BAY_FLOOR_Y - 0.25, BAY_FLOOR_Y, zb0, zb1, prefix="FLOOR")


# =============================================================================
# 6. BLENDER OBJECT ASSEMBLY, GLB EXPORT & VERIFICATION
# =============================================================================

def to_objects(mats):
    objs = {}
    stats = {}
    sc = bpy.context.scene.collection

    for name in sorted({k[0] for k in BUCKETS}):
        keys = [k for k in BUCKETS if k[0] == name]
        v, f, uv, c, s, mi = [], [], [], [], [], []
        for idx, k in enumerate(keys):
            b = BUCKETS[k]
            off = len(v)
            v.extend(b.v)
            f.extend(tuple(i + off for i in poly) for poly in b.f)
            uv.extend(b.uv)
            c.extend(b.c)
            s.extend(b.s)
            mi.extend([idx] * len(b.f))
            stats[k[1]] = stats.get(k[1], 0) + sum(len(poly) - 2 for poly in b.f)

        me = bpy.data.meshes.new(name)
        me.from_pydata([(p[0], -p[2], p[1]) for p in v], [], f)
        for k in keys:
            me.materials.append(mats[k[1]])
        me.polygons.foreach_set("material_index", mi)
        me.polygons.foreach_set("use_smooth", s)

        li = np.empty(len(me.loops), dtype=np.int32)
        me.loops.foreach_get("vertex_index", li)
        ul = me.uv_layers.new(name="UVMap")
        ul.data.foreach_set("uv", np.asarray(uv, dtype=np.float32)[li].ravel())

        ca = me.color_attributes.new("Color", "FLOAT_COLOR", "POINT")
        ca.data.foreach_set("color", np.asarray(c, dtype=np.float32).ravel())
        me.color_attributes.active_color = ca
        try:
            me.color_attributes.render_color_index = 0
        except Exception:
            pass

        me.validate()
        me.update()
        ob = bpy.data.objects.new(name, me)
        sc.objects.link(ob)
        objs[name] = ob

    # Export exact JiffyLube_Markers empties hierarchy
    root = bpy.data.objects.new("JiffyLube_Markers", None)
    sc.objects.link(root)
    for n, p, R, sca in MARK:
        e = bpy.data.objects.new(n, None)
        sc.objects.link(e)
        e.parent = root
        r_b = TO_B @ Matrix(np.asarray(R, dtype=np.float64).tolist()) @ TO_B.transposed()
        M = Matrix.Translation(TO_B @ Vector(p)) @ r_b.to_4x4() @ Matrix.Diagonal((sca[0], sca[2], sca[1], 1.0))
        e.matrix_world = M

    return objs, stats


def patch_and_verify_glb(path):
    """Patches glTF alpha/doubleSided flags, verifies non-black embedded PNGs, exact bounds, markers & tri budget."""
    raw = path.read_bytes()
    jlen = struct.unpack("<I", raw[12:16])[0]
    j = json.loads(raw[20:20 + jlen])
    bin_off = 20 + jlen + 8
    blob = raw[bin_off:]

    for m in j.get("materials", []):
        k = m["name"]
        m.pop("alphaCutoff", None)
        if k == "JL_Paint":
            m["alphaMode"] = "MASK"
            m["alphaCutoff"] = 0.45
            m["doubleSided"] = False
        elif k == "JL_Glass":
            m["alphaMode"] = "BLEND"
            m["doubleSided"] = True
        else:
            m["alphaMode"] = "OPAQUE"
            m["doubleSided"] = False
        m.get("pbrMetallicRoughness", {}).pop("baseColorFactor", None)

    # Re-write patched JSON chunk
    js = json.dumps(j, separators=(",", ":")).encode("utf-8")
    js += b" " * (-len(js) % 4)
    rest = raw[20 + jlen:]
    path.write_bytes(struct.pack("<4sII", b"glTF", 2, 20 + len(js) + len(rest)) + struct.pack("<I4s", len(js), b"JSON") + js + rest)

    # Verify triangle count & world bounds from GLB binary accessors
    total_tris = 0
    all_pts = []
    bldg_pts = []
    nodes_by_name = {nd.get("name", ""): nd for nd in j.get("nodes", [])}

    for nd in j.get("nodes", []):
        if "mesh" not in nd:
            continue
        tx = np.array(nd.get("translation", (0.0, 0.0, 0.0)), dtype=np.float64)
        for prim in j["meshes"][nd["mesh"]]["primitives"]:
            total_tris += j["accessors"][prim["indices"]]["count"] // 3
            acc = j["accessors"][prim["attributes"]["POSITION"]]
            bv = j["bufferViews"][acc["bufferView"]]
            off = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
            xyz = np.frombuffer(blob, dtype=np.float32, count=acc["count"] * 3, offset=off).reshape(-1, 3).astype(np.float64) + tx
            all_pts.append(xyz)
            if nd.get("name") in ("JL_Building", "JL_Roof", "JL_ServiceBays"):
                bldg_pts.append(xyz)

    all_xyz = np.vstack(all_pts)
    bldg_xyz = np.vstack(bldg_pts)
    lo, hi = all_xyz.min(0), all_xyz.max(0)
    blo, bhi = bldg_xyz.min(0), bldg_xyz.max(0)

    print(f"\n=== VERIFY {path.name} ===")
    print(f"  Size: {path.stat().st_size / 1e6:.2f} MB  |  Tris: {total_tris:,} (budget {MIN_TRIS:,}..{MAX_TRIS:,})")
    print(f"  Materials: {len(j.get('materials', []))}  |  Images: {len(j.get('images', []))}  |  Markers: {len(MARK)}")
    print(f"  Building Bounds: X=[{blo[0]:.2f}, {bhi[0]:.2f}]  Y=[{blo[1]:.2f}, {bhi[1]:.2f}]  Z=[{blo[2]:.2f}, {bhi[2]:.2f}]")
    print(f"  Full Site Bounds: X=[{lo[0]:.2f}, {hi[0]:.2f}]  Y=[{lo[1]:.2f}, {hi[1]:.2f}]  Z=[{lo[2]:.2f}, {hi[2]:.2f}]")

    assert MIN_TRIS <= total_tris <= MAX_TRIS, f"Triangle count {total_tris} outside [{MIN_TRIS}, {MAX_TRIS}]"
    assert "JiffyLube_Markers" in nodes_by_name, "Missing JiffyLube_Markers empty node!"
    assert -23.0 <= blo[0] <= -20.5 and -10.2 <= bhi[0] <= -8.8, f"Unexpected building X bounds: [{blo[0]:.2f}, {bhi[0]:.2f}]"
    assert -191.8 <= blo[2] <= -190.0 and -169.8 <= bhi[2] <= -167.8, f"Unexpected building Z bounds: [{blo[2]:.2f}, {bhi[2]:.2f}]"
    assert abs(bhi[1] - (B + MAX_HEIGHT)) < 0.70, f"Unexpected building top Y={bhi[1]:.2f} vs {B + MAX_HEIGHT:.2f}"

    # Verify every embedded PNG is non-black
    worst = 255.0
    for idx, im in enumerate(j.get("images", [])):
        bv = j["bufferViews"][im["bufferView"]]
        png_bytes = blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]
        assert png_bytes[:8] == b"\x89PNG\r\n\x1a\n", f"Image {im.get('name', idx)} is not a valid PNG"
        p = TMP / f"verify_{idx}.png"
        p.write_bytes(png_bytes)
        bi = bpy.data.images.load(str(p), check_existing=False)
        bi.colorspace_settings.name = "Non-Color"
        px = np.empty(len(bi.pixels), dtype=np.float32)
        bi.pixels.foreach_get(px)
        rgb = px.reshape(-1, bi.channels)[:, :3] * 255.0
        mx, mn = float(rgb.max()), float(rgb.mean())
        worst = min(worst, mx)
        print(f"    PNG {im.get('name', f'img_{idx}'):<28} {bi.size[0]:4d}x{bi.size[1]:<4d}  max={mx:5.1f}  mean={mn:5.1f}  {len(png_bytes) / 1e6:.2f} MB")
        bpy.data.images.remove(bi)
        assert mx >= 180.0, f"PNG {im.get('name', idx)} embedded too dark (max={mx:.1f})"

    return {"tris": total_tris, "materials": len(j.get("materials", [])), "worst_png": worst}


# =============================================================================
# 7. 4-ANGLE 1024x768 2x2 CYCLES INSPECTION SHEET (--render /tmp/v16_hero_jiffy_sheet)
# =============================================================================

VIEWS = (
    # (filename_stem, cam_godot, target_godot, lens_mm)
    ("sw_corner_chavez_hawthorne", (-35.5, 53.5, -156.2), (-16.2, 52.2, -177.2), 34.0),
    ("west_service_bays",          (-38.0, 52.4, -183.4), (-16.0, 52.1, -183.0), 36.0),
    ("ne_exit_rear",               (4.6,   55.4, -203.2), (-15.5, 52.3, -181.5), 35.0),
    ("closeup_bay_logo",           (-28.4, 52.1, -174.4), (-20.4, 52.5, -178.4), 38.0),
)


def _apply_backface_culling_cycles():
    """Makes Cycles match Godot backface culling on opaque meshes while keeping JL_Glass transparent."""
    for m in bpy.data.materials:
        if not (m.use_nodes and m.use_backface_culling) or "Glass" in m.name:
            continue
        nt = m.node_tree
        out = next((n for n in nt.nodes if n.type == "OUTPUT_MATERIAL"), None)
        if out is None or not out.inputs["Surface"].links:
            continue
        src = out.inputs["Surface"].links[0].from_socket
        mx = nt.nodes.new("ShaderNodeMixShader")
        tr = nt.nodes.new("ShaderNodeBsdfTransparent")
        geo = nt.nodes.new("ShaderNodeNewGeometry")
        nt.links.new(geo.outputs["Backfacing"], mx.inputs[0])
        nt.links.new(src, mx.inputs[1])
        nt.links.new(tr.outputs[0], mx.inputs[2])
        nt.links.new(mx.outputs[0], out.inputs["Surface"])


def render_inspection_sheet(target):
    """Resets scene cleanly, re-imports exported GLB, and renders 4 sunlit Cycles views -> 1024x768 2x2 sheet.png."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    bpy.ops.import_scene.gltf(filepath=str(OUT_GLB))
    _apply_backface_culling_cycles()

    def aim(ob, pos_g, tgt_g):
        ob.location = TO_B @ Vector(pos_g)
        ob.rotation_euler = (TO_B @ Vector(tgt_g) - ob.location).to_track_quat("-Z", "Y").to_euler()
        sc.collection.objects.link(ob)

    # Crisp Portland afternoon sky dome + warm SW directional sun
    world = bpy.data.worlds.new("JL_DaylightWorld")
    world.use_nodes = True
    nt = world.node_tree
    bg = next(n for n in nt.nodes if n.type == "BACKGROUND")
    try:
        sky = nt.nodes.new("ShaderNodeTexSky")
        sky.sky_type = "NISHITA"
        sky.sun_disc = False
        sky.sun_elevation = math.radians(38.0)
        sky.sun_rotation = math.radians(225.0)
        nt.links.new(sky.outputs["Color"], bg.inputs["Color"])
        bg.inputs["Strength"].default_value = 0.45
    except Exception:
        bg.inputs["Color"].default_value = (0.58, 0.72, 0.90, 1.0)
        bg.inputs["Strength"].default_value = 0.95
    sc.world = world

    sun_data = bpy.data.lights.new("Sun_SW", "SUN")
    sun_data.energy = 3.8
    sun_data.angle = math.radians(1.2)
    sun_data.color = (1.0, 0.96, 0.89)
    aim(bpy.data.objects.new("Sun_SW", sun_data), (-48.0, 86.0, -142.0), (-15.5, 51.0, -180.0))

    # Gentle cool sky fill from NE so East exit rear view stays rich & readable
    fill_data = bpy.data.lights.new("Fill_NE", "SUN")
    fill_data.energy = 0.85
    fill_data.angle = math.radians(18.0)
    fill_data.color = (0.82, 0.90, 1.0)
    aim(bpy.data.objects.new("Fill_NE", fill_data), (20.0, 72.0, -218.0), (-15.5, 51.0, -180.0))

    # Subtle interior shop fluorescent & lobby bounce area lights so recessed bays & lobby read crisply
    for idx, (_, zb0, zb1) in enumerate(BAYS):
        zc = 0.5 * (zb0 + zb1)
        lt = bpy.data.lights.new(f"BayLight_{idx + 1}", "AREA")
        lt.shape = "RECTANGLE"
        lt.size, lt.size_y = 6.5, 1.8
        lt.energy = 240.0
        lt.color = (1.0, 0.97, 0.90)
        aim(bpy.data.objects.new(f"BayLight_{idx + 1}", lt), (-15.5, WALL_TOP_Y - 0.15, zc), (-15.5, BAY_FLOOR_Y, zc))

    lt_lob = bpy.data.lights.new("LobbyLight", "AREA")
    lt_lob.shape = "RECTANGLE"
    lt_lob.size, lt_lob.size_y = 5.5, 3.2
    lt_lob.energy = 160.0
    lt_lob.color = (1.0, 0.94, 0.84)
    aim(bpy.data.objects.new("LobbyLight", lt_lob), (-15.5, B + 3.05, -172.8), (-15.5, BAY_FLOOR_Y, -172.8))

    # Extended surrounding roadway/ground backdrop slightly below our draped apron (zero z-fighting!)
    g_y = 49.42
    me = bpy.data.meshes.new("BackdropGround")
    pts_g = [(-120.0, g_y, -80.0), (80.0, g_y, -80.0), (80.0, g_y, -280.0), (-120.0, g_y, -280.0)]
    me.from_pydata([(p[0], -p[2], p[1]) for p in pts_g], [], [(0, 1, 2, 3)])
    gmat = bpy.data.materials.new("BackdropMat")
    gmat.use_nodes = True
    gbs = next(n for n in gmat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    gbs.inputs["Base Color"].default_value = (0.12, 0.125, 0.13, 1.0)
    gbs.inputs["Roughness"].default_value = 0.88
    me.materials.append(gmat)
    sc.collection.objects.link(bpy.data.objects.new("BackdropGround", me))

    cam = bpy.data.objects.new("InspectCam", bpy.data.cameras.new("InspectCam"))
    cam.data.clip_start = 0.05
    cam.data.clip_end = 400.0
    sc.collection.objects.link(cam)
    sc.camera = cam

    sc.render.engine = "CYCLES"
    sc.cycles.samples = 32
    sc.cycles.transparent_max_bounces = 16
    try:
        sc.cycles.use_denoising = True
        sc.cycles.denoiser = "OPENIMAGEDENOISE"
    except Exception:
        pass
    sc.render.resolution_x = 512
    sc.render.resolution_y = 384
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = "PNG"
    try:
        sc.view_settings.view_transform = "AgX"
    except Exception:
        sc.view_settings.view_transform = "Standard"

    if target.suffix.lower() == ".png":
        out_dir = target.parent
        sheet_path = target
    else:
        out_dir = target
        sheet_path = out_dir / "sheet.png"
    out_dir.mkdir(parents=True, exist_ok=True)

    sheet = np.zeros((768, 1024, 4), dtype=np.float32)
    for k, (vname, pos_g, tgt_g, lens) in enumerate(VIEWS):
        cam.location = TO_B @ Vector(pos_g)
        cam.rotation_euler = (TO_B @ Vector(tgt_g) - cam.location).to_track_quat("-Z", "Y").to_euler()
        cam.data.lens = lens
        fp = out_dir / f"{vname}.png"
        sc.render.filepath = str(fp)
        bpy.ops.render.render(write_still=True)
        img = bpy.data.images.load(str(fp), check_existing=False)
        px = np.empty(len(img.pixels), dtype=np.float32)
        img.pixels.foreach_get(px)
        px = px.reshape(384, 512, img.channels)
        r_off = (1 - k // 2) * 384
        c_off = (k % 2) * 512
        sheet[r_off:r_off + 384, c_off:c_off + 512, :3] = px[..., :3]
        sheet[r_off:r_off + 384, c_off:c_off + 512, 3] = 1.0
        bpy.data.images.remove(img)

    comp = bpy.data.images.new("v16_jiffylube_sheet", 1024, 768, alpha=False)
    comp.pixels.foreach_set(sheet.ravel())
    comp.update()
    comp.file_format = "PNG"
    comp.filepath_raw = str(sheet_path)
    comp.save()
    bpy.data.images.remove(comp)
    print(f"  [Inspection Sheet] wrote {sheet_path} (1024x768 2x2)")


# =============================================================================
# MAIN ENTRYPOINT
# =============================================================================

def main():
    try:
        print("\n=== Building V16 Hero Landmark: Jiffy Lube (1440 SE Cesar E Chavez Blvd) ===")
        bpy.ops.wm.read_factory_settings(use_empty=True)

        build_mansard_roof()
        build_wall_and_bays()
        build_signage()
        build_site_apron()
        build_colliders()

        mats = make_materials()
        objs, stats = to_objects(mats)
        print("  Triangles by material:", stats, "| Mesh total:", sum(stats.values()))

        OUT_GLB.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.export_scene.gltf(
            filepath=str(OUT_GLB),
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

        info = patch_and_verify_glb(OUT_GLB)
        if RENDER is not None:
            print(f"\n=== Rendering 4-angle Cycles inspection sheet -> {RENDER} ===")
            render_inspection_sheet(RENDER)

        print(f"\nSUCCESS: {OUT_GLB.name} verified ({info['tris']:,} tris, {info['materials']} mats, darkest PNG max={info['worst_png']:.1f}).")
    finally:
        shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    main()
