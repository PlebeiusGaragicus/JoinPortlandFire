#!/usr/bin/env python3
"""
V16 HERO LANDMARK: MOVIE MADNESS VIDEO & MORE (4320 SE Belmont St, 1S2E06BB-13400-B1)
=====================================================================================
Blender build:
    blender --background --python scripts/build_v16_hero_movie_madness.py
Blender build + 2x2 Cycles inspection sheet:
    blender --background --python scripts/build_v16_hero_movie_madness.py \
        -- --render /tmp/v16_hero_movie_madness_sheet
Standalone geometry/bounds/budget dry-run (no Blender required):
    python3 scripts/build_v16_hero_movie_madness.py --dry-run

Ground-truth data inputs:
  - data/buildings.geojson              exact surveyed footprint BLDG_ID 1S2E06BB-13400-B1
                                        projected via Station 9 LocalProjection(45.510639853548, -122.62234398286)
  - godot_sim/data/sim_runtime.json     USGS 3DEP DEM grid (exact bilinear WorldData._sample_dem match)
  - data/street_level_refs/bldg_1S2E06BB-13400-B1.jpg
                                        SE 44th Ave east flank: 1-story cool-grey painted CMU retail wing
                                        with crimson roof fascia trim under black metal parapet coping,
                                        recessed vertical wood-boarded double utility door, security cameras;
                                        south 2-story grey CMU apartment wing (UNITS_RES=3) stepped inward
                                        2.68 m with upper 3-pane & 2-pane sliding windows, steel service door,
                                        red-and-white FDC sign + Siamese connection, and recessed gas alcove.
  - Web & archival storefront verification (4320 SE Belmont St, Portland OR, est. 1991):
                                        iconic vibrant MOVIE MADNESS storefront marquee & blade neon sign,
                                        perforated 35mm cinema film-strip frieze with gooseneck lighting,
                                        recessed glazed double entry doors, glowing backlit movie-poster
                                        display frames, visible brightly lit 3D interior rows of colorful
                                        video-rental shelves & Hollywood prop museum display cases, west
                                        parking-lot cinema mural, rooftop HVAC units, bike racks & planters.

Coordinate system:
  Authored 1:1 in Godot world meters (+X east, +Y up, +Z south), exported to
  godot_sim/assets_v4/v16_hero_movie_madness.glb (mounts at Vector3.ZERO).
  Foundation skirts extend 1.15 m below min(dem) across the full footprint.
  Collision markers travel under MovieMadness_Markers (BOX_*, FLOOR_*, SILL_*, BOLLARD_*, PROP_*).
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

try:
    import numpy as np
except ImportError:                                     # allows --dry-run on bare system python3
    np = None

try:
    import bpy
    from mathutils import Matrix, Vector
except ImportError:                                     # --dry-run outside Blender
    bpy = None

ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]


def _arg(flag, default=None):
    if flag in ARGS:
        idx = ARGS.index(flag) + 1
        if idx < len(ARGS):
            return Path(ARGS[idx])
    return default


ROOT = Path(__file__).resolve().parent.parent
OUT = _arg("--out", ROOT / "godot_sim" / "assets_v4" / "v16_hero_movie_madness.glb")
RENDER = _arg("--render")

BLDG_ID = "1S2E06BB-13400-B1"
MIN_TRIS, MAX_TRIS = 10000, 14500
TEX = 2048
RNG = random.Random(4320)

# Exact Station 9 world projection constants (matches scripts/geo_utils.py, build_v4_pbr_world.py,
# build_v16_hero_belmont_library.py, build_v16_hero_toms_bar.py, and sim_runtime.json)
ORIGIN_LAT = 45.510639853548
ORIGIN_LON = -122.62234398286
_RAD = math.radians(ORIGIN_LAT)
M_PER_LAT = 111132.92 - 559.82 * math.cos(2.0 * _RAD) + 1.175 * math.cos(4.0 * _RAD)
M_PER_LON = 111412.84 * math.cos(_RAD) - 93.5 * math.cos(3.0 * _RAD)


def ll_to_xz(lon, lat):
    """WGS84 (lon, lat) -> Godot world (x east, z south)."""
    return ((lon - ORIGIN_LON) * M_PER_LON, -(lat - ORIGIN_LAT) * M_PER_LAT)


# =============================================================================
# 1. SURVEYED FOOTPRINT & EXACT BILINEAR DEM
# =============================================================================
def _load_surveyed_footprint():
    """Load exact 1S2E06BB-13400-B1 ring from data/buildings.geojson."""
    gj_path = ROOT / "data" / "buildings.geojson"
    if gj_path.exists():
        data = json.loads(gj_path.read_text())
        for feat in data.get("features", ()):
            props = feat.get("properties") or {}
            if props.get("BLDG_ID") == BLDG_ID:
                ring = feat["geometry"]["coordinates"][0]
                pts = [ll_to_xz(lon, lat) for lon, lat in ring[:-1]]
                if len(pts) >= 6:
                    return pts
    # Fallback identical to surveyed 1S2E06BB-13400-B1 ring
    return [
        (402.457, -649.936), (399.776, -649.949), (394.414, -649.975),
        (387.138, -650.009), (386.959, -612.480), (399.597, -612.420),
        (399.643, -621.994), (402.324, -621.981),
    ]


FOOTPRINT_RING = _load_surveyed_footprint()
# Extract the 6 structural corners (north wall has 2 collinear GIS vertices between NE and NW)
P_NE = FOOTPRINT_RING[0]                                # (402.457, -649.936) Belmont & 44th corner
P_NW = FOOTPRINT_RING[3]                                # (387.138, -650.009) Belmont & parking lot corner
P_SW = FOOTPRINT_RING[4]                                # (386.959, -612.480) SW rear corner
P_SE = FOOTPRINT_RING[5]                                # (399.597, -612.420) SE 2-story rear corner
P_STEP_IN = FOOTPRINT_RING[6]                           # (399.643, -621.994) East inset corner
P_STEP_OUT = FOOTPRINT_RING[7]                          # (402.324, -621.981) East 1-story south corner

# West-wall point directly opposite the 2-story step line (Z = -621.99)
_t_step = (P_STEP_IN[1] - P_NW[1]) / (P_SW[1] - P_NW[1])
P_W_STEP = (P_NW[0] + (P_SW[0] - P_NW[0]) * _t_step, P_STEP_IN[1])

_DEM_DATA = json.loads((ROOT / "godot_sim" / "data" / "sim_runtime.json").read_text())["dem"]
_DEM_H = _DEM_DATA["heights"]
_DEM_NX = int(_DEM_DATA["nx"])
_DEM_NY = int(_DEM_DATA["ny"])
_DEM_XMIN, _DEM_XMAX = float(_DEM_DATA["xmin"]), float(_DEM_DATA["xmax"])
_DEM_YMIN, _DEM_YMAX = float(_DEM_DATA["ymin"]), float(_DEM_DATA["ymax"])


def dem(x, z):
    """Exact bilinear sample matching WorldData._sample_dem()."""
    fx = (x - _DEM_XMIN) / (_DEM_XMAX - _DEM_XMIN) * (_DEM_NX - 1)
    fy = (-z - _DEM_YMIN) / (_DEM_YMAX - _DEM_YMIN) * (_DEM_NY - 1)
    fx = max(0.0, min(_DEM_NX - 1.0001, fx))
    fy = max(0.0, min(_DEM_NY - 1.0001, fy))
    i, j = int(fx), int(fy)
    a, b = fx - i, fy - j
    v00 = _DEM_H[j * _DEM_NX + i]
    v10 = _DEM_H[j * _DEM_NX + i + 1]
    v01 = _DEM_H[(j + 1) * _DEM_NX + i]
    v11 = _DEM_H[(j + 1) * _DEM_NX + i + 1]
    return float((v00 * (1.0 - a) + v10 * a) * (1.0 - b) + (v01 * (1.0 - a) + v11 * a) * b)


WALK_LIFT = 0.21
LOT_LIFT = 0.11
DEM_MIN = min(dem(x, z) for x, z in FOOTPRINT_RING)
DEM_MAX = max(dem(x, z) for x, z in FOOTPRINT_RING)
BASE_Y = DEM_MIN - 1.15                                 # foundation skirts buried 1.15 m below min(dem)
FLOOR_Y = max(dem(*P_NE), dem(*P_NW)) + WALK_LIFT + 0.04

# Vertical architectural datums (meters in Godot world Y)
Y_SILL = FLOOR_Y + 0.62                                 # glazed bulkhead top / display window sill
Y_HEAD = FLOOR_Y + 2.86                                 # storefront window & vestibule head
Y_FRIEZE0 = FLOOR_Y + 2.94                              # 35mm cinema film-strip frieze bottom
Y_FRIEZE1 = FLOOR_Y + 3.52                              # 35mm cinema film-strip frieze top
Y_CEIL = FLOOR_Y + 3.50                                 # retail ceiling
Y_ROOF1 = FLOOR_Y + 3.88                                # 1-story main store flat roof deck
Y_PARA1 = FLOOR_Y + 4.38                                # 1-story flank parapet top (matches 44th photo)
Y_FRONT_PARA = FLOOR_Y + 4.92                           # Belmont front stepped parapet
Y_CROWN = FLOOR_Y + 5.38                                # Belmont central cinema crown
Y_ROOF2 = FLOOR_Y + 6.95                                # 2-story south wing roof deck
Y_PARA2 = FLOOR_Y + 7.42                                # 2-story south wing parapet top

# PBOT sidewalk & lot edges around 4320 SE Belmont St
Z_CURB_N = -653.42                                      # south curb of SE Belmont St
X_CURB_E = 406.48                                       # west curb of SE 44th Ave
X_LOT_W = 378.80                                        # west edge of Movie Madness parking apron
Z_LOT_S = -612.45


# =============================================================================
# 2. PURE-PYTHON VECTOR MATH & COLOR HELPERS (WORKS WITH OR WITHOUT NUMPY)
# =============================================================================
def v3(x, y, z):
    return (float(x), float(y), float(z))


def vadd(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def vsub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def vmul(a, s):
    return (a[0] * s, a[1] * s, a[2] * s)


def vdot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def vcross(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def vlen(a):
    return math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])


def vunit(a):
    n = vlen(a)
    return (a[0] / n, a[1] / n, a[2] / n) if n > 1e-9 else (0.0, 1.0, 0.0)


def mat_vec(R, v):
    return (
        R[0][0] * v[0] + R[0][1] * v[1] + R[0][2] * v[2],
        R[1][0] * v[0] + R[1][1] * v[1] + R[1][2] * v[2],
        R[2][0] * v[0] + R[2][1] * v[1] + R[2][2] * v[2],
    )


def rot_y(theta):
    c, s = math.cos(theta), math.sin(theta)
    return ((c, 0.0, s), (0.0, 1.0, 0.0), (-s, 0.0, c))


def basis_from_cols(cx, cy, cz):
    return (
        (cx[0], cy[0], cz[0]),
        (cx[1], cy[1], cz[1]),
        (cx[2], cy[2], cz[2]),
    )


UP = (0.0, 1.0, 0.0)


def srgb(r, g, b, k=1.0):
    def _c(x):
        u = x / 255.0
        return (u / 12.92 if u <= 0.04045 else ((u + 0.055) / 1.055) ** 2.4) * k
    return (_c(r), _c(g), _c(b), 1.0)


def tint(c, k):
    return (c[0] * k, c[1] * k, c[2] * k, c[3])


WHITE = (1.0, 1.0, 1.0, 1.0)
CMU_GREY = srgb(166, 173, 179)                          # cool painted CMU from 44th photo
CMU_DARK = srgb(122, 129, 136)
CRIMSON = srgb(196, 30, 38)                             # iconic Movie Madness crimson fascia
CRIMSON_DK = srgb(128, 18, 24)
CHARCOAL = srgb(34, 36, 42)
JET = srgb(20, 21, 25)
ALU = srgb(198, 202, 208)
GALV = srgb(164, 169, 174)
BRASS = srgb(212, 166, 72)
CREAM = srgb(236, 228, 208)
WOOD_WARM = srgb(154, 102, 62)
WOOD_CEDAR = srgb(168, 96, 52)
WOOD_DOOR = srgb(142, 148, 152)                         # grey painted wood utility doors on 44th
STEEL_DOOR = srgb(82, 92, 104)                          # dark blue-grey steel service door on 44th
SAFETY_YEL = srgb(238, 192, 38)
FERN_GRN = srgb(46, 102, 54)
SHRUB_GRN = srgb(62, 120, 66)
GOLD_PROP = srgb(228, 182, 68)
SCI_BLUE = srgb(76, 142, 210)
DROP_RED = srgb(186, 28, 34)


# =============================================================================
# 3. 8 PBR MATERIALS & ATLAS REGIONS
# =============================================================================
MAT_CMU = "MM_CMU_Block"
MAT_TRIM = "MM_StorefrontTrim"
MAT_SIGN = "MM_SignageMarquee"
MAT_MURAL = "MM_CinemaMural"
MAT_INT = "MM_InteriorShelves"
MAT_ROOF = "MM_RoofMembrane"
MAT_SITE = "MM_SiteGround"
MAT_GLASS = "MM_StorefrontGlass"

ALL_MATS = (MAT_CMU, MAT_TRIM, MAT_SIGN, MAT_MURAL, MAT_INT, MAT_ROOF, MAT_SITE, MAT_GLASS)


class Reg:
    """Pixel rectangle (x, y from top-left) inside a 2048x2048 atlas."""
    def __init__(self, x, y, w, h, mw=1.0, mh=1.0):
        self.x, self.y, self.w, self.h = x, y, w, h
        self.mw, self.mh = mw, mh

    def uv(self, u, v, pad=3.0):
        """u, v in [0, 1] with v=0 at bottom of region, v=1 at top."""
        uu = (self.x + pad + (self.w - 2.0 * pad) * u) / TEX
        vv = 1.0 - (self.y + self.h - pad - (self.h - 2.0 * pad) * v) / TEX
        return (uu, vv)

    def sl(self):
        return (slice(self.y, self.y + self.h), slice(self.x, self.x + self.w))


# Trim atlas (MM_StorefrontTrim) — horizontal tiled bands & utility blocks
T_CRIMSON = Reg(0, 0, 1024, 256, 4.0, 1.0)
T_CHARCOAL = Reg(1024, 0, 1024, 256, 4.0, 1.0)
T_TILE = Reg(0, 256, 2048, 256, 6.0, 0.75)              # glossy dark-crimson & black subway bulkhead tile
T_BOARD = Reg(0, 512, 1024, 512, 3.0, 2.5)              # vertical painted wood boards (44th utility door)
T_WOOD = Reg(1024, 512, 1024, 512, 2.5, 1.25)           # warm cedar / stained timber (planters, shelves)
T_METAL = Reg(0, 1024, 1024, 512, 2.0, 1.0)             # brushed aluminum / galvanized steel
T_STEELDOOR = Reg(1024, 1024, 512, 512, 1.1, 2.2)       # industrial steel service door
T_LOUVER = Reg(1536, 1024, 512, 512, 1.2, 1.2)          # HVAC louvered grille
T_FOLIAGE = Reg(0, 1536, 1024, 512, 1.0, 0.5)           # PNW fern & shrub leaf texture
T_PAINT = Reg(1024, 1536, 1024, 512, 2.0, 1.0)          # clean satin architectural paint

# Signage & marquee atlas (MM_SignageMarquee — emissive!)
S_MARQUEE = Reg(0, 0, 1536, 420)                        # main front MOVIE MADNESS marquee cabinet
S_SIDE = Reg(1536, 0, 512, 420)                         # angled marquee side panel (4320 SE BELMONT)
S_FILMSTRIP = Reg(0, 420, 2048, 220)                    # 35mm cinema film-strip frieze
S_BLADE = Reg(0, 640, 320, 1120)                        # vertical NE corner neon blade sign
S_POSTERS = [Reg(320 + 420 * i, 640, 420, 620) for i in range(4)]  # 4 glowing movie posters
S_OPEN = Reg(320, 1260, 480, 260)                       # neon OPEN / 90,000+ TITLES window sign
S_TRANSOM = Reg(800, 1260, 520, 260)                    # 4320 SE BELMONT transom & hours
S_RETURN = Reg(1320, 1260, 360, 260)                    # 24 HR VIDEO RETURN drop-box graphic
S_FDC = Reg(1680, 1260, 320, 260)                       # red & white FDC fire sign (from 44th photo)
S_ZINE = Reg(320, 1520, 320, 240)                       # indie film newspaper box graphic
S_PARKING = Reg(640, 1520, 320, 240)                    # MOVIE MADNESS PARKING sign
S_SWATCH_Y = 1820
SWATCHES = ("bulb", "neon_red", "neon_gold", "neon_cyan", "warm_led", "cool_led", "red_led", "black")


def swatch_uv(name):
    idx = SWATCHES.index(name)
    return ((idx * 128 + 64) / TEX, 1.0 - (S_SWATCH_Y + 64) / TEX)


# Interior atlas (MM_InteriorShelves — brightly lit emissive!)
I_SHELF_A = Reg(0, 0, 2048, 512)                        # colorful VHS/DVD spine rows (set A)
I_SHELF_B = Reg(0, 512, 2048, 512)                      # colorful VHS/DVD spine rows (set B)
I_BACKWALL = Reg(0, 1024, 1536, 512)                    # checkout back wall w/ MOVIE MADNESS neon & stills
I_MUSEUM = Reg(1536, 1024, 512, 512)                    # prop museum velvet backdrop + placard
I_CARPET = Reg(0, 1536, 512, 512, 2.0, 2.0)             # cinema crimson-gold carpet
I_TERRAZZO = Reg(512, 1536, 512, 512, 1.6, 1.6)         # black & cream checkered vestibule tile
I_CEIL = Reg(1024, 1536, 512, 512, 2.4, 2.4)            # bright acoustic ceiling grid
I_AISLE = Reg(1536, 1536, 512, 512)                     # 4 stacked genre aisle banners

# Site ground atlas (MM_SiteGround)
G_CONC = Reg(0, 0, 2048, 768, 6.0, 2.25)                # broom-finished Portland sidewalk flags
G_ASPH = Reg(0, 768, 2048, 768, 6.0, 2.25)              # weathered parking-lot asphalt
G_ADA = Reg(0, 1536, 512, 512, 1.2, 0.6)                # yellow truncated-dome ADA mat


# =============================================================================
# 4. MESH BUCKET BUILDER WITH DEGENERATE & DUPLICATE FACE FILTERING
# =============================================================================
BUCKETS = {}
CURRENT_OBJ = "MM_Building"
MARKERS = []


class Bucket:
    def __init__(self):
        self.v = []
        self.f = []
        self.uv = []
        self.c = []
        self.s = []


def _poly_normal(pts):
    nx = ny = nz = 0.0
    n = len(pts)
    for i in range(n):
        a = pts[i]
        b = pts[(i + 1) % n]
        nx += (a[1] - b[1]) * (a[2] + b[2])
        ny += (a[2] - b[2]) * (a[0] + b[0])
        nz += (a[0] - b[0]) * (a[1] + b[1])
    return (nx, ny, nz)


def emit(mat, pts, uvs, col=WHITE, faces=None, smooth=False):
    """Append vertices/UVs/colors/faces into (CURRENT_OBJ, mat) bucket, fanning n-gons."""
    if not pts:
        return
    b = BUCKETS.setdefault((CURRENT_OBJ, mat), Bucket())
    base = len(b.v)
    b.v.extend((float(p[0]), float(p[1]), float(p[2])) for p in pts)
    b.uv.extend((float(q[0]), float(q[1])) for q in uvs)
    if isinstance(col[0], (int, float)):
        b.c.extend([tuple(col)] * len(pts))
    else:
        b.c.extend(tuple(c) for c in col)
    src_faces = faces if faces is not None else [tuple(range(len(pts)))]
    for f in src_faces:
        if len(f) < 3:
            continue
        if len(f) <= 4:
            b.f.append(tuple(base + k for k in f))
            b.s.append(smooth)
        else:
            for k in range(1, len(f) - 1):
                b.f.append((base + f[0], base + f[k], base + f[k + 1]))
                b.s.append(smooth)


def world_quad(mat, pts, col=WHITE, scale=1.0 / 3.0, out=None, smooth=False):
    """Quad mapped in true world meters (used for tileable full-sheet CMU, Roof, Glass)."""
    pts = [v3(*p) for p in pts]
    n = _poly_normal(pts)
    if vlen(n) < 1e-6:
        return
    if out is not None and vdot(n, out) < 0.0:
        pts.reverse()
        n = vmul(n, -1.0)
        if not isinstance(col[0], (int, float)):
            col = list(col)[::-1]
    nu = vunit(n)
    if abs(nu[1]) > 0.72:
        uvs = [(p[0] * scale, -p[2] * scale) for p in pts]
    else:
        horiz = vunit((pts[1][0] - pts[0][0], 0.0, pts[1][2] - pts[0][2]))
        if vlen(horiz) < 1e-5:
            horiz = vunit(vcross(UP, nu))
        uvs = [(vdot(p, horiz) * scale, (p[1] - FLOOR_Y) * scale) for p in pts]
    emit(mat, pts, uvs, col, smooth=smooth)


def reg_quad(mat, reg, pts, col=WHITE, fit=False, out=None, sub=(0.0, 0.0, 1.0, 1.0), rot=False):
    """Quad mapped cleanly inside an atlas Reg (fit=True uses full/sub rect; else true-scale crop)."""
    pts = [v3(*p) for p in pts]
    n = _poly_normal(pts)
    if vlen(n) < 1e-6:
        return
    if out is not None and vdot(n, out) < 0.0:
        pts.reverse()
        if not isinstance(col[0], (int, float)):
            col = list(col)[::-1]
    if fit:
        u0, v0, u1, v1 = sub
        uvs = [reg.uv(u0, v0), reg.uv(u1, v0), reg.uv(u1, v1), reg.uv(u0, v1)]
    else:
        w = vlen(vsub(pts[1], pts[0]))
        h = vlen(vsub(pts[3], pts[0]))
        if rot:
            w, h = h, w
        au = min(1.0, max(0.05, w / reg.mw))
        av = min(1.0, max(0.05, h / reg.mh))
        u0 = RNG.random() * max(0.0, 1.0 - au)
        v0 = RNG.random() * max(0.0, 1.0 - av)
        uvs = [reg.uv(u0, v0), reg.uv(u0 + au, v0), reg.uv(u0 + au, v0 + av), reg.uv(u0, v0 + av)]
        if rot:
            uvs = [uvs[0], uvs[3], uvs[2], uvs[1]]
    emit(mat, pts, uvs, col)


def swatch_poly(sw_name, pts, out=None, col=WHITE, faces=None, smooth=False):
    pts = [v3(*p) for p in pts]
    if out is not None and faces is None and vdot(_poly_normal(pts), out) < 0.0:
        pts.reverse()
    uv = swatch_uv(sw_name)
    emit(MAT_SIGN, pts, [uv] * len(pts), col, faces=faces, smooth=smooth)


def glass_quad(pts, out=None):
    pts = [v3(*p) for p in pts]
    if out is not None and vdot(_poly_normal(pts), out) < 0.0:
        pts.reverse()
    emit(MAT_GLASS, pts, [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)], WHITE)


def box(mat, reg, center, size, col=WHITE, yaw=0.0, skip="", R=None, world_scale=None):
    """Axis-aligned or rotated 3D box at world center. skip subset of 'btnews'."""
    R = rot_y(yaw) if R is None else R
    hx, hy, hz = size[0] * 0.5, size[1] * 0.5, size[2] * 0.5
    c = v3(*center)

    def _p(sx, sy, sz):
        return vadd(c, mat_vec(R, (sx * hx, sy * hy, sz * hz)))

    sides = (
        ("s", ((-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)), (0, 0, 1)),
        ("n", ((1, -1, -1), (-1, -1, -1), (-1, 1, -1), (1, 1, -1)), (0, 0, -1)),
        ("e", ((1, -1, 1), (1, -1, -1), (1, 1, -1), (1, 1, 1)), (1, 0, 0)),
        ("w", ((-1, -1, -1), (-1, -1, 1), (-1, 1, 1), (-1, 1, -1)), (-1, 0, 0)),
        ("t", ((-1, 1, 1), (1, 1, 1), (1, 1, -1), (-1, 1, -1)), (0, 1, 0)),
        ("b", ((-1, -1, -1), (1, -1, -1), (1, -1, 1), (-1, -1, 1)), (0, -1, 0)),
    )
    for key, corners, nloc in sides:
        if key in skip:
            continue
        pts = [_p(*a) for a in corners]
        nout = mat_vec(R, nloc)
        if reg is None:
            world_quad(mat, pts, col, scale=world_scale or 0.5, out=nout)
        else:
            reg_quad(mat, reg, pts, col, out=nout)


def beam(mat, reg, a, b, w, h, col=WHITE, ends=False):
    """Rectangular strut from world point a to b."""
    a, b = v3(*a), v3(*b)
    d = vsub(b, a)
    L = vlen(d)
    if L < 1e-4:
        return
    du = vmul(d, 1.0 / L)
    ref = UP if abs(du[1]) < 0.94 else (1.0, 0.0, 0.0)
    sx = vunit(vcross(du, ref))
    uy = vcross(sx, du)
    R = basis_from_cols(sx, uy, vmul(du, -1.0))
    box(mat, reg, vmul(vadd(a, b), 0.5), (w, h, L), col=col, skip="" if ends else "ns", R=R)


def cyl(mat, reg, a, b, r0, r1, segs=8, col=WHITE, cap=True, cap0=False, sw=None):
    """Cylinder or frustum/cone between world points a and b."""
    a, b = v3(*a), v3(*b)
    d = vsub(b, a)
    L = vlen(d)
    if L < 1e-5:
        return
    w = vmul(d, 1.0 / L)
    ref = (1.0, 0.0, 0.0) if abs(w[0]) < 0.88 else UP
    u = vunit(vcross(ref, w))
    v = vcross(w, u)
    A = [vadd(a, vadd(vmul(u, r0 * math.cos(2.0 * math.pi * i / segs)), vmul(v, r0 * math.sin(2.0 * math.pi * i / segs)))) for i in range(segs)]
    C = [vadd(b, vadd(vmul(u, r1 * math.cos(2.0 * math.pi * i / segs)), vmul(v, r1 * math.sin(2.0 * math.pi * i / segs)))) for i in range(segs)]
    if r1 <= 1e-5:
        P = A + [b]
        fs = [(i, (i + 1) % segs, segs) for i in range(segs)]
    elif r0 <= 1e-5:
        P = C + [a]
        fs = [(segs, (i + 1) % segs, i) for i in range(segs)]
    else:
        P = A + C
        fs = [(i, (i + 1) % segs, segs + (i + 1) % segs, segs + i) for i in range(segs)]
    if sw:
        swatch_poly(sw, P, faces=fs, smooth=True, col=col)
    else:
        uvs = [reg.uv((i % segs) / segs, 0.1 if i < segs else 0.9) for i in range(len(P))] if reg else [(0.0, 0.0)] * len(P)
        emit(mat, P, uvs, col, faces=fs, smooth=(segs >= 6))
    if cap and r1 > 1e-5:
        if sw:
            swatch_poly(sw, C, out=w, col=col)
        else:
            uvs = [reg.uv(0.5 + 0.25 * math.cos(2.0 * math.pi * i / segs), 0.5 + 0.25 * math.sin(2.0 * math.pi * i / segs)) for i in range(segs)] if reg else [(0.5, 0.5)] * segs
            pts_c = C if vdot(_poly_normal(C), w) >= 0.0 else list(reversed(C))
            emit(mat, pts_c, uvs, col)
    if cap0 and r0 > 1e-5:
        if sw:
            swatch_poly(sw, A, out=vmul(w, -1.0), col=col)
        else:
            uvs = [reg.uv(0.5 + 0.25 * math.cos(2.0 * math.pi * i / segs), 0.5 + 0.25 * math.sin(2.0 * math.pi * i / segs)) for i in range(segs)] if reg else [(0.5, 0.5)] * segs
            pts_a = A if vdot(_poly_normal(A), vmul(w, -1.0)) >= 0.0 else list(reversed(A))
            emit(mat, pts_a, uvs, col)


class Wall:
    """p0 -> p1 runs left-to-right as viewed from outside. Outward normal n = (-u_z, 0, u_x)."""
    def __init__(self, p0, p1):
        self.o = v3(p0[0], 0.0, p0[1])
        d = v3(p1[0] - p0[0], 0.0, p1[1] - p0[1])
        self.L = vlen(d)
        self.u = vmul(d, 1.0 / self.L)
        self.n = (-self.u[2], 0.0, self.u[0])

    def p(self, u, y, d=0.0):
        return (
            self.o[0] + self.u[0] * u + self.n[0] * d,
            float(y),
            self.o[2] + self.u[2] * u + self.n[2] * d,
        )

    def r(self, u0, u1, y0, y1, d=0.0):
        return [self.p(u0, y0, d), self.p(u1, y0, d), self.p(u1, y1, d), self.p(u0, y1, d)]

    def quad_w(self, mat, u0, u1, y0, y1, d=0.0, col=WHITE, scale=1.0 / 3.0, flip=False):
        out = vmul(self.n, -1.0) if flip else self.n
        world_quad(mat, self.r(u0, u1, y0, y1, d), col=col, scale=scale, out=out)

    def quad_r(self, mat, reg, u0, u1, y0, y1, d=0.0, col=WHITE, fit=False, sub=(0.0, 0.0, 1.0, 1.0), flip=False):
        out = vmul(self.n, -1.0) if flip else self.n
        reg_quad(mat, reg, self.r(u0, u1, y0, y1, d), col=col, fit=fit, out=out, sub=sub)

    def slab(self, mat, reg, u0, u1, y0, y1, d0, d1, col=WHITE, ends=True, top=True, bottom=False, scale=1.0 / 3.0):
        """Extruded wall block from depth d0 to d1 (d1 > d0)."""
        if reg is None:
            self.quad_w(mat, u0, u1, y0, y1, d1, col, scale=scale)
        else:
            self.quad_r(mat, reg, u0, u1, y0, y1, d1, col)
        if ends:
            for u, out in ((u0, vmul(self.u, -1.0)), (u1, self.u)):
                pts = [self.p(u, y0, d0), self.p(u, y0, d1), self.p(u, y1, d1), self.p(u, y1, d0)]
                if reg is None:
                    world_quad(mat, pts, tint(col, 0.94), scale=scale, out=out)
                else:
                    reg_quad(mat, reg, pts, tint(col, 0.94), out=out)
        if top:
            pts = [self.p(u0, y1, d1), self.p(u1, y1, d1), self.p(u1, y1, d0), self.p(u0, y1, d0)]
            if reg is None:
                world_quad(mat, pts, col, scale=scale, out=UP)
            else:
                reg_quad(mat, reg, pts, col, out=UP)
        if bottom:
            pts = [self.p(u0, y0, d1), self.p(u1, y0, d1), self.p(u1, y0, d0), self.p(u0, y0, d0)]
            if reg is None:
                world_quad(mat, pts, tint(col, 0.80), scale=scale, out=vmul(UP, -1.0))
            else:
                reg_quad(mat, reg, pts, tint(col, 0.80), out=vmul(UP, -1.0))


# Six perimeter walls (clockwise around footprint so every n points strictly outward)
W_N = Wall(P_NE, P_NW)                                  # North Belmont storefront (15.32 m)
W_W = Wall(P_NW, P_SW)                                  # West parking-lot flank (37.53 m)
W_S = Wall(P_SW, P_SE)                                  # South 2-story rear (12.64 m)
W_E2 = Wall(P_SE, P_STEP_IN)                            # East 2-story flank on 44th (9.57 m)
W_STEP = Wall(P_STEP_IN, P_STEP_OUT)                    # South-facing step out to 1-story east wall (2.68 m)
W_E1 = Wall(P_STEP_OUT, P_NE)                           # East 1-story flank on 44th (27.96 m)
# Upper north wall of the 2-story rear wing rising above the 1-story roof
W_N2 = Wall(P_STEP_IN, P_W_STEP)


def mark(kind, pos, R=None, scale=(1.0, 1.0, 1.0)):
    R = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)) if R is None else R
    MARKERS.append((f"{kind}_{len(MARKERS):03d}", v3(*pos), R, v3(*scale)))


def mark_wall(w, u0, u1, y0, y1, d0, d1, kind="BOX"):
    c = w.p((u0 + u1) * 0.5, (y0 + y1) * 0.5, (d0 + d1) * 0.5)
    R = basis_from_cols(w.u, UP, w.n)
    mark(kind, c, R, (abs(u1 - u0), abs(y1 - y0), abs(d1 - d0)))


# =============================================================================
# 5. ARCHITECTURAL BUILDERS — BELMONT FRONT, 44TH FLANK, 2-STORY WING, WEST MURAL
# =============================================================================
def _gooseneck_lamp(w, u, y, d_wall=0.0):
    """Vintage cinema gooseneck wall sconce illuminating the film-strip frieze & posters."""
    p0 = w.p(u, y, d_wall)
    p1 = w.p(u, y + 0.08, d_wall + 0.24)
    p2 = w.p(u, y + 0.05, d_wall + 0.44)
    p3 = w.p(u, y - 0.08, d_wall + 0.48)
    cyl(MAT_TRIM, T_CHARCOAL, p0, w.p(u, y, d_wall + 0.04), 0.055, 0.045, 6, CHARCOAL)
    for a, b in ((p0, p1), (p1, p2), (p2, p3)):
        cyl(MAT_TRIM, T_CHARCOAL, a, b, 0.016, 0.016, 5, CHARCOAL, cap=False)
    # Conical shade + glowing warm bulb
    cyl(MAT_TRIM, T_CRIMSON, p3, vadd(p3, (0.0, -0.14, 0.0)), 0.04, 0.16, 8, CRIMSON, cap=False)
    cyl(MAT_SIGN, None, vadd(p3, (0.0, -0.05, 0.0)), vadd(p3, (0.0, -0.15, 0.0)), 0.042, 0.015, 6, WHITE, sw="warm_led")


def _poster_case(w, u_center, y0, y1, width, poster_idx, d_wall=0.08):
    """3D backlit cinema poster display shadowbox (matte-black & brass bezel + emissive poster)."""
    hw = width * 0.5
    u0, u1 = u_center - hw, u_center + hw
    # Outer dark steel box + brass inner bevel
    w.slab(MAT_TRIM, T_CHARCOAL, u0 - 0.06, u1 + 0.06, y0 - 0.06, y1 + 0.06, d_wall, d_wall + 0.10, CHARCOAL, bottom=True)
    for a, b, c, g in (
        (u0 - 0.04, u1 + 0.04, y0 - 0.04, y0),
        (u0 - 0.04, u1 + 0.04, y1, y1 + 0.04),
        (u0 - 0.04, u0, y0, y1),
        (u1, u1 + 0.04, y0, y1),
    ):
        w.slab(MAT_TRIM, T_METAL, a, b, c, g, d_wall + 0.10, d_wall + 0.135, BRASS, bottom=True)
    # Backlit movie poster art + protective glass plane
    w.quad_r(MAT_SIGN, S_POSTERS[poster_idx % 4], u0, u1, y0, y1, d_wall + 0.112, WHITE, fit=True)
    glass_quad(w.r(u0, u1, y0, y1, d_wall + 0.132), out=w.n)


def _storefront_window_bay(w, u0, u1, panes=3):
    """Glazed bulkhead tile, aluminum sill, clear storefront glass, 3D mullions & transom bar."""
    # Foundation skirt buried below DEM + crimson/charcoal glazed bulkhead tile
    w.quad_w(MAT_CMU, u0, u1, BASE_Y, FLOOR_Y, -0.02, CMU_DARK, scale=1.0 / 2.4)
    w.quad_r(MAT_TRIM, T_TILE, u0, u1, FLOOR_Y, Y_SILL - 0.06, -0.02, WHITE)
    w.slab(MAT_TRIM, T_CHARCOAL, u0, u1, Y_SILL - 0.06, Y_SILL, -0.18, 0.05, CHARCOAL, ends=False, bottom=True)
    # Head lintel
    w.slab(MAT_TRIM, T_CHARCOAL, u0, u1, Y_HEAD, Y_HEAD + 0.08, -0.18, 0.05, CHARCOAL, ends=False, bottom=True)
    # Transom horizontal rail at Y_HEAD - 0.44
    y_tr = Y_HEAD - 0.44
    w.slab(MAT_TRIM, T_CHARCOAL, u0, u1, y_tr - 0.03, y_tr + 0.03, -0.14, -0.04, CHARCOAL, ends=False, bottom=True)
    step = (u1 - u0) / panes
    for i in range(panes):
        a, b = u0 + i * step, u0 + (i + 1) * step
        glass_quad(w.r(a + 0.02, b - 0.02, Y_SILL + 0.02, y_tr - 0.02, -0.09), out=w.n)
        glass_quad(w.r(a + 0.02, b - 0.02, y_tr + 0.02, Y_HEAD - 0.02, -0.09), out=w.n)
    for i in range(panes + 1):
        u = u0 + i * step
        a, b = max(u0, u - 0.035), min(u1, u + 0.035)
        w.slab(MAT_TRIM, T_CHARCOAL, a, b, Y_SILL, Y_HEAD, -0.16, -0.03, CHARCOAL, top=False)


def _double_entry_vestibule(w, u0, u1, depth=1.18):
    """Deeply recessed glazed double entry doors with checkered terrazzo, push bars, transom & downlights."""
    u_mid = (u0 + u1) * 0.5
    walk_y = dem(*w.p(u_mid, 0.0, 0.45)[0::2]) + WALK_LIFT
    leaf_top = FLOOR_Y + 2.18
    # Recessed angled/straight side reveals with side display glass returning into store
    for u, out in ((u0, w.u), (u1, vmul(w.u, -1.0))):
        # Lower tile bulkhead + upper side glazing on vestibule cheeks
        reg_quad(MAT_TRIM, T_TILE, [w.p(u, BASE_Y, 0.0), w.p(u, BASE_Y, -depth), w.p(u, Y_SILL, -depth), w.p(u, Y_SILL, 0.0)], WHITE, out=out)
        reg_quad(MAT_TRIM, T_CHARCOAL, [w.p(u, Y_SILL - 0.06, 0.0), w.p(u, Y_SILL - 0.06, -depth), w.p(u, Y_SILL, -depth), w.p(u, Y_SILL, 0.0)], CHARCOAL, out=out)
        glass_quad([w.p(u, Y_SILL, -0.06), w.p(u, Y_SILL, -depth + 0.06), w.p(u, Y_HEAD, -depth + 0.06), w.p(u, Y_HEAD, -0.06)], out=out)
        for zd in (-0.06, -depth + 0.06):
            reg_quad(MAT_TRIM, T_CHARCOAL, [w.p(u, Y_SILL, zd - 0.04), w.p(u, Y_SILL, zd + 0.04), w.p(u, Y_HEAD, zd + 0.04), w.p(u, Y_HEAD, zd - 0.04)], CHARCOAL, out=out)
    # Vestibule soffit ceiling + 2 warm recessed LED downlights
    reg_quad(MAT_TRIM, T_CRIMSON, [w.p(u0, Y_HEAD, 0.0), w.p(u1, Y_HEAD, 0.0), w.p(u1, Y_HEAD, -depth), w.p(u0, Y_HEAD, -depth)], CRIMSON_DK, out=vmul(UP, -1.0))
    for du in (-0.58, 0.58):
        cx = w.p(u_mid + du, Y_HEAD - 0.015, -depth * 0.52)
        cyl(MAT_SIGN, None, vadd(cx, (0.0, 0.015, 0.0)), cx, 0.10, 0.09, 6, WHITE, cap=True, sw="warm_led")
    # Checkered vestibule floor + low ADA threshold bevel
    reg_quad(MAT_INT, I_TERRAZZO, [w.p(u0, FLOOR_Y, -0.02), w.p(u1, FLOOR_Y, -0.02), w.p(u1, FLOOR_Y, -depth), w.p(u0, FLOOR_Y, -depth)], WHITE, out=UP)
    w.quad_r(MAT_TRIM, T_METAL, u0, u1, walk_y - 0.04, FLOOR_Y, -0.02, ALU)
    # Double anodized-black aluminum glazed doors
    gap = 0.025
    for a, b, h_side in ((u0 + 0.05, u_mid - gap, 1), (u_mid + gap, u1 - 0.05, -1)):
        for sx0, sx1 in ((a, a + 0.09), (b - 0.09, b)):
            w.slab(MAT_TRIM, T_CHARCOAL, sx0, sx1, FLOOR_Y + 0.01, leaf_top, -depth - 0.05, -depth + 0.01, CHARCOAL, top=False)
        w.slab(MAT_TRIM, T_CHARCOAL, a + 0.09, b - 0.09, leaf_top - 0.10, leaf_top, -depth - 0.05, -depth + 0.01, CHARCOAL, ends=False, bottom=True)
        w.slab(MAT_TRIM, T_CHARCOAL, a + 0.09, b - 0.09, FLOOR_Y + 0.01, FLOOR_Y + 0.34, -depth - 0.05, -depth + 0.01, CHARCOAL, ends=False)
        # Mid lock rail + brushed aluminum push bar & pull handle
        w.slab(MAT_TRIM, T_METAL, a + 0.07, b - 0.07, FLOOR_Y + 0.96, FLOOR_Y + 1.03, -depth + 0.01, -depth + 0.07, ALU, bottom=True)
        hu = b - 0.13 if h_side > 0 else a + 0.13
        cyl(MAT_TRIM, T_METAL, w.p(hu, FLOOR_Y + 0.88, -depth + 0.065), w.p(hu, FLOOR_Y + 1.24, -depth + 0.065), 0.016, 0.016, 6, BRASS)
        glass_quad(w.r(a + 0.09, b - 0.09, FLOOR_Y + 0.34, leaf_top - 0.10, -depth - 0.02), out=w.n)
    # Transom header bar + glowing 4320 SE BELMONT address transom
    w.slab(MAT_TRIM, T_CHARCOAL, u0, u1, leaf_top, leaf_top + 0.08, -depth - 0.06, -depth + 0.03, CHARCOAL, ends=False, bottom=True)
    glass_quad(w.r(u0 + 0.04, u1 - 0.04, leaf_top + 0.08, Y_HEAD - 0.03, -depth - 0.01), out=w.n)
    w.quad_r(MAT_SIGN, S_TRANSOM, u_mid - 0.78, u_mid + 0.78, leaf_top + 0.12, Y_HEAD - 0.08, -depth + 0.01, WHITE, fit=True)
    # SILL marker for automatic Godot entry ramp grading
    mark("SILL", w.p(u_mid, FLOOR_Y, 0.0), basis_from_cols(w.u, UP, w.n), (u1 - u0, 1.0, 1.0))


def _sliding_window_2f(w, u0, u1, y0, y1, panes=3):
    """Recessed white-trimmed aluminum 2nd-floor apartment window (from 44th photo)."""
    rec = -0.14
    w.slab(MAT_TRIM, T_PAINT, u0 - 0.05, u1 + 0.05, y0 - 0.06, y0, rec, 0.03, CREAM, bottom=True)
    w.slab(MAT_TRIM, T_PAINT, u0 - 0.05, u1 + 0.05, y1, y1 + 0.05, rec, 0.02, CREAM, bottom=True)
    for u, out in ((u0, w.u), (u1, vmul(w.u, -1.0))):
        reg_quad(MAT_TRIM, T_PAINT, [w.p(u, y0, 0.0), w.p(u, y0, rec), w.p(u, y1, rec), w.p(u, y1, 0.0)], CREAM, out=out)
    # Dark interior backing behind upper apartment glass so no sky leaks through
    w.quad_r(MAT_TRIM, T_CHARCOAL, u0, u1, y0, y1, rec - 0.05, srgb(38, 44, 52))
    glass_quad(w.r(u0 + 0.02, u1 - 0.02, y0 + 0.02, y1 - 0.02, rec + 0.02), out=w.n)
    for i in range(1, panes):
        u = u0 + (u1 - u0) * (i / panes)
        w.slab(MAT_TRIM, T_METAL, u - 0.022, u + 0.022, y0, y1, rec, rec + 0.05, ALU, top=False)


def _wall_with_openings(w, mat, u_start, u_end, y_bot, y_top, holes, d=0.0, col=CMU_GREY, scale=1.0 / 2.4):
    """Emit solid wall masonry cleanly cut around rectangular window/door holes (no covering quads!)."""
    # Collect sorted vertical strip boundaries
    xs = sorted({u_start, u_end} | {x for h in holes for x in (h[0], h[1]) if u_start < x < u_end})
    for a, b in zip(xs, xs[1:]):
        if b - a < 1e-4:
            continue
        ys = sorted({y_bot, y_top} | {y for h in holes if h[0] < (a + b) * 0.5 < h[1] for y in (h[2], h[3]) if y_bot < y < y_top})
        for y0, y1 in zip(ys, ys[1:]):
            if y1 - y0 < 1e-4:
                continue
            ym = (y0 + y1) * 0.5
            xm = (a + b) * 0.5
            inside = any(h[0] <= xm <= h[1] and h[2] <= ym <= h[3] for h in holes)
            if not inside:
                w.quad_w(mat, a, b, y0, y1, d, col=col, scale=scale)


def _security_camera(w, u, y, d_wall=0.0):
    """Compact white dome/bullet CCTV camera mounted under the 44th parapet (matches photo)."""
    p0 = w.p(u, y, d_wall)
    p1 = w.p(u, y + 0.02, d_wall + 0.14)
    p2 = w.p(u, y - 0.04, d_wall + 0.28)
    cyl(MAT_TRIM, T_CHARCOAL, p0, p1, 0.022, 0.018, 5, CHARCOAL)
    cyl(MAT_TRIM, T_PAINT, p1, p2, 0.042, 0.038, 6, CREAM)


def _downspout(w, u, y_top, y_bot, d_wall=0.0):
    pts = [w.p(u, y_top, d_wall + 0.12), w.p(u, y_top - 0.18, d_wall + 0.06), w.p(u, y_bot, d_wall + 0.06)]
    for a, b in zip(pts, pts[1:]):
        cyl(MAT_TRIM, T_METAL, a, b, 0.038, 0.038, 6, CMU_DARK, cap=False)


def build_exterior():
    global CURRENT_OBJ
    CURRENT_OBJ = "MM_Building"

    # ------------------------------------------------------------------
    # A. NORTH FACADE (SE BELMONT ST STOREFRONT — W_N, L = 15.32 m)
    # ------------------------------------------------------------------
    w = W_N
    # Structural bays (left=East u=0 -> right=West u=15.32):
    #   Pilasters: [0..1.10], [5.25..6.35], [8.97..10.07], [14.22..15.32]
    #   East display window: [1.10..5.25] (4.15 m, 3 panes)
    #   Recessed double entry vestibule: [6.35..8.97] (2.62 m)
    #   West display window: [10.07..14.22] (4.15 m, 3 panes)
    pilasters = ((0.0, 1.10), (5.25, 6.35), (8.97, 10.07), (14.22, w.L))
    for u0, u1 in pilasters:
        w.slab(MAT_CMU, None, u0, u1, BASE_Y, Y_FRIEZE0, -0.22, 0.10, CMU_GREY, top=False, scale=1.0 / 2.4)
        # Glazed dark-crimson plinth kick on each pier
        w.slab(MAT_TRIM, T_TILE, u0 - 0.02, u1 + 0.02, BASE_Y, FLOOR_Y + 0.56, 0.10, 0.14, WHITE)

    _storefront_window_bay(w, 1.10, 5.25, panes=3)
    _double_entry_vestibule(w, 6.35, 8.97, depth=1.18)
    _storefront_window_bay(w, 10.07, 14.22, panes=3)

    # Cinema film-strip frieze running across the entire Belmont facade above windows
    w.slab(MAT_TRIM, T_CHARCOAL, 0.0, w.L, Y_FRIEZE0 - 0.05, Y_FRIEZE1 + 0.05, -0.18, 0.12, JET, bottom=True)
    for k in range(3):
        a = w.L * k / 3.0
        b = w.L * (k + 1) / 3.0
        w.quad_r(MAT_SIGN, S_FILMSTRIP, a, b, Y_FRIEZE0, Y_FRIEZE1, 0.126, WHITE, fit=True)
    # 3D raised celluloid frame dividers & perforated sprocket tabs across the film-strip frieze
    for i in range(19):
        u_div = w.L * (i / 18.0)
        w.slab(MAT_TRIM, T_CHARCOAL, max(0.0, u_div - 0.022), min(w.L, u_div + 0.022), Y_FRIEZE0, Y_FRIEZE1, 0.12, 0.155, JET, top=False)
    for i in range(18):
        u_sp = 0.42 + i * ((w.L - 0.84) / 17.0)
        for y_sp in (Y_FRIEZE0 + 0.055, Y_FRIEZE1 - 0.055):
            w.slab(MAT_TRIM, T_METAL, u_sp - 0.050, u_sp + 0.050, y_sp - 0.028, y_sp + 0.028, 0.124, 0.146, BRASS, bottom=True)

    # Decorative art-deco pilaster capitals & brass sconce lanterns flanking the entry vestibule
    for u0, u1 in pilasters:
        w.slab(MAT_TRIM, T_CRIMSON, u0 - 0.04, u1 + 0.04, Y_FRIEZE0 - 0.16, Y_FRIEZE0 - 0.05, 0.06, 0.17, CRIMSON, bottom=True)
        w.slab(MAT_TRIM, T_METAL, u0 - 0.05, u1 + 0.05, Y_FRIEZE0 - 0.20, Y_FRIEZE0 - 0.16, 0.08, 0.19, BRASS, bottom=True)
    for u_sc in (6.18, 9.14):
        w.slab(MAT_TRIM, T_CHARCOAL, u_sc - 0.08, u_sc + 0.08, FLOOR_Y + 1.98, FLOOR_Y + 2.42, 0.10, 0.19, JET, bottom=True)
        cyl(MAT_SIGN, None, w.p(u_sc, FLOOR_Y + 2.02, 0.22), w.p(u_sc, FLOOR_Y + 2.38, 0.22), 0.055, 0.055, 8, WHITE, sw="warm_led")
        cyl(MAT_TRIM, T_METAL, w.p(u_sc, FLOOR_Y + 2.38, 0.22), w.p(u_sc, FLOOR_Y + 2.46, 0.22), 0.075, 0.02, 8, BRASS)

    # Stepped crimson & charcoal cinema parapet crown above the film-strip frieze
    # Outer wings: Y_FRIEZE1 .. Y_FRONT_PARA; central marquee crown [3.4..11.9]: rises to Y_CROWN
    w.slab(MAT_CMU, None, 0.0, 3.40, Y_FRIEZE1, Y_FRONT_PARA - 0.36, -0.24, 0.06, CMU_GREY, top=False, scale=1.0 / 2.4)
    w.slab(MAT_CMU, None, 11.92, w.L, Y_FRIEZE1, Y_FRONT_PARA - 0.36, -0.24, 0.06, CMU_GREY, top=False, scale=1.0 / 2.4)
    w.slab(MAT_CMU, None, 3.40, 11.92, Y_FRIEZE1, Y_CROWN - 0.42, -0.24, 0.10, CMU_GREY, top=False, scale=1.0 / 2.4)
    # Iconic crimson-red fascia trim + jet-black metal coping across stepped Belmont crown
    for a, b, yt, d1 in ((0.0, 3.40, Y_FRONT_PARA, 0.10), (11.92, w.L, Y_FRONT_PARA, 0.10), (3.40, 11.92, Y_CROWN, 0.14)):
        w.slab(MAT_TRIM, T_CRIMSON, a, b, yt - 0.38, yt - 0.08, -0.24, d1, CRIMSON, bottom=True)
        w.slab(MAT_TRIM, T_CHARCOAL, a - 0.04, b + 0.04, yt - 0.08, yt + 0.05, -0.28, d1 + 0.05, JET, bottom=True)
    # Vertical crimson & brass art-deco cinema ribs across the central marquee crown
    for u in (3.46, 4.10, 11.22, 11.86):
        w.slab(MAT_TRIM, T_CRIMSON, u - 0.07, u + 0.07, Y_FRIEZE1, Y_CROWN - 0.08, 0.06, 0.19, CRIMSON)
        w.slab(MAT_TRIM, T_METAL, u - 0.03, u + 0.03, Y_FRIEZE1 + 0.08, Y_CROWN - 0.14, 0.19, 0.22, BRASS)
    # Cornice brackets under the Belmont parapet soffit
    for i in range(13):
        u_br = 0.60 + i * ((w.L - 1.20) / 12.0)
        w.slab(MAT_TRIM, T_CHARCOAL, u_br - 0.045, u_br + 0.045, Y_FRIEZE1 + 0.04, Y_FRIEZE1 + 0.26, 0.06, 0.20, CHARCOAL, bottom=True)
    # 6 Gooseneck cinema lamps illuminating the film-strip & poster piers
    for u in (0.55, 2.55, 4.45, 10.85, 12.75, 14.77):
        _gooseneck_lamp(w, u, Y_FRIEZE1 + 0.18, d_wall=0.06)

    # ------------------------------------------------------------------
    # B. EAST FLANK (SE 44TH AVE — 1-STORY W_E1 + STEP W_STEP + 2-STORY W_E2)
    #    Faithful to data/street_level_refs/bldg_1S2E06BB-13400-B1.jpg!
    # ------------------------------------------------------------------
    w = W_E1                                            # L = 27.96 m (u=0 at south step -> u=27.96 at NE Belmont corner)
    # NE corner wraps a glazed storefront window bay (u=22.4..26.9) + film-strip return (u=21.2..27.96)!
    # Main 1-story CMU wall from u=0..22.4 with recessed wood-boarded double utility door (u=4.6..8.2)
    door_u0, door_u1, door_h = 4.6, 8.2, FLOOR_Y + 2.68
    _wall_with_openings(
        w, MAT_CMU, 0.0, 22.40, BASE_Y, Y_PARA1 - 0.36,
        holes=((door_u0, door_u1, BASE_Y, door_h),),
        d=0.0, col=CMU_GREY, scale=1.0 / 2.4,
    )
    # Recessed vertical-wood-boarded double utility door (directly from 44th Ave photo!)
    rec_d = -0.16
    w.quad_r(MAT_TRIM, T_BOARD, door_u0, door_u1, BASE_Y, door_h, rec_d, WOOD_DOOR)
    for u, out in ((door_u0, w.u), (door_u1, vmul(w.u, -1.0))):
        world_quad(MAT_CMU, [w.p(u, BASE_Y, 0.0), w.p(u, BASE_Y, rec_d), w.p(u, door_h, rec_d), w.p(u, door_h, 0.0)], CMU_DARK, 0.4, out=out)
    world_quad(MAT_CMU, [w.p(door_u0, door_h, 0.0), w.p(door_u1, door_h, 0.0), w.p(door_u1, door_h, rec_d), w.p(door_u0, door_h, rec_d)], CMU_DARK, 0.4, out=vmul(UP, -1.0))
    # Lintel + center seam strip on the boarded utility door
    w.slab(MAT_TRIM, T_PAINT, door_u0 - 0.08, door_u1 + 0.08, door_h, door_h + 0.08, rec_d, 0.04, CMU_DARK, bottom=True)
    w.slab(MAT_TRIM, T_PAINT, (door_u0 + door_u1) * 0.5 - 0.025, (door_u0 + door_u1) * 0.5 + 0.025, BASE_Y + 0.5, door_h, rec_d, rec_d + 0.03, CMU_DARK, top=False)

    # NE Corner storefront return bay on SE 44th Ave (u = 22.4..26.9) + corner pier [26.9..27.96]
    _storefront_window_bay(w, 22.40, 26.86, panes=3)
    w.slab(MAT_CMU, None, 26.86, w.L, BASE_Y, Y_FRIEZE0, -0.22, 0.10, CMU_GREY, top=False, scale=1.0 / 2.4)
    w.slab(MAT_TRIM, T_TILE, 26.84, w.L + 0.02, BASE_Y, FLOOR_Y + 0.56, 0.10, 0.14, WHITE)
    # Film-strip frieze wrap around NE corner (u = 21.8..27.96)
    w.slab(MAT_TRIM, T_CHARCOAL, 21.80, w.L, Y_FRIEZE0 - 0.05, Y_FRIEZE1 + 0.05, -0.18, 0.10, JET, bottom=True)
    w.quad_r(MAT_SIGN, S_FILMSTRIP, 21.80, w.L, Y_FRIEZE0, Y_FRIEZE1, 0.106, WHITE, fit=True)
    w.quad_w(MAT_CMU, 21.80, w.L, Y_FRIEZE1, Y_PARA1 - 0.36, 0.0, CMU_GREY, scale=1.0 / 2.4)
    # Iconic crimson-red fascia band + black metal coping along the entire 27.96 m 44th flank (from photo!)
    w.slab(MAT_TRIM, T_CRIMSON, 0.0, w.L, Y_PARA1 - 0.36, Y_PARA1 - 0.08, -0.22, 0.08, CRIMSON, bottom=True)
    w.slab(MAT_TRIM, T_CHARCOAL, -0.04, w.L + 0.04, Y_PARA1 - 0.08, Y_PARA1 + 0.04, -0.26, 0.13, JET, bottom=True)
    # Security cameras & horizontal electrical conduit from 44th photo
    for u in (2.0, 9.2, 18.5):
        _security_camera(w, u, Y_PARA1 - 0.36, d_wall=0.04)
    beam(MAT_TRIM, T_METAL, w.p(0.1, FLOOR_Y + 2.96, 0.05), w.p(16.5, FLOOR_Y + 2.96, 0.05), 0.032, 0.032, CHARCOAL)
    _downspout(w, 0.35, Y_PARA1 - 0.25, FLOOR_Y - 0.15, d_wall=0.0)
    _downspout(w, 16.8, Y_PARA1 - 0.25, FLOOR_Y - 0.15, d_wall=0.0)

    # Step-in wall connecting 1-story east wall to 2-story apartment wing (W_STEP, L = 2.68 m)
    W_STEP.quad_w(MAT_CMU, 0.0, W_STEP.L, BASE_Y, Y_PARA1 - 0.36, 0.0, CMU_GREY, scale=1.0 / 2.4)
    W_STEP.slab(MAT_TRIM, T_CRIMSON, 0.0, W_STEP.L, Y_PARA1 - 0.36, Y_PARA1 - 0.08, -0.22, 0.08, CRIMSON, bottom=True)
    W_STEP.slab(MAT_TRIM, T_CHARCOAL, -0.04, W_STEP.L + 0.04, Y_PARA1 - 0.08, Y_PARA1 + 0.04, -0.26, 0.13, JET, bottom=True)

    # 2-Story South Apartment Wing — East Face on SE 44th (W_E2, L = 9.57 m)
    # Features verified directly in bldg_1S2E06BB-13400-B1.jpg:
    #   - 2nd-floor wide 3-pane slider [4.35..7.95] & smaller 2-pane slider [1.35..2.75]
    #   - Ground-floor grey steel service door [2.85..3.95], boarded square light [1.05..2.15]
    #   - Red/white FDC sign + brass Siamese valve [5.8..6.5], recessed gas meter alcove [7.8..9.1]
    w2 = W_E2
    y2_0, y2_1 = FLOOR_Y + 4.32, FLOOR_Y + 5.72
    alc_u0, alc_u1, alc_h = 7.75, 9.05, FLOOR_Y + 1.38
    holes_e2 = (
        (1.35, 2.75, y2_0, y2_1),                       # small 2F window
        (4.35, 7.95, y2_0, y2_1),                       # wide 3-pane 2F window
        (2.85, 3.95, FLOOR_Y, FLOOR_Y + 2.18),          # steel service door
        (alc_u0, alc_u1, BASE_Y, alc_h),                # recessed gas meter alcove
    )
    _wall_with_openings(w2, MAT_CMU, 0.0, w2.L, BASE_Y, Y_PARA2 - 0.08, holes_e2, d=0.0, col=CMU_GREY, scale=1.0 / 2.4)
    w2.slab(MAT_TRIM, T_CHARCOAL, -0.04, w2.L + 0.04, Y_PARA2 - 0.08, Y_PARA2 + 0.05, -0.28, 0.08, JET, bottom=True)
    _sliding_window_2f(w2, 1.35, 2.75, y2_0, y2_1, panes=2)
    _sliding_window_2f(w2, 4.35, 7.95, y2_0, y2_1, panes=3)
    # Ground-floor steel service door
    w2.quad_r(MAT_TRIM, T_STEELDOOR, 2.85, 3.95, FLOOR_Y, FLOOR_Y + 2.18, -0.10, STEEL_DOOR, fit=True)
    w2.slab(MAT_TRIM, T_CHARCOAL, 2.79, 4.01, FLOOR_Y + 2.18, FLOOR_Y + 2.25, -0.12, 0.03, CHARCOAL, bottom=True)
    # Boarded square ground panel left of service door (from photo)
    w2.slab(MAT_TRIM, T_PAINT, 1.05, 2.15, FLOOR_Y + 0.95, FLOOR_Y + 2.05, -0.02, 0.05, CREAM, bottom=True)
    # Recessed gas meter alcove with 3D utility meter & pipes (from photo!)
    ad = -0.58
    w2.quad_w(MAT_CMU, alc_u0, alc_u1, BASE_Y, alc_h, ad, CMU_DARK, scale=1.0 / 2.4)
    for u, out in ((alc_u0, w2.u), (alc_u1, vmul(w2.u, -1.0))):
        world_quad(MAT_CMU, [w2.p(u, BASE_Y, 0.0), w2.p(u, BASE_Y, ad), w2.p(u, alc_h, ad), w2.p(u, alc_h, 0.0)], CMU_DARK, 0.4, out=out)
    world_quad(MAT_CMU, [w2.p(alc_u0, alc_h, 0.0), w2.p(alc_u1, alc_h, 0.0), w2.p(alc_u1, alc_h, ad), w2.p(alc_u0, alc_h, ad)], CMU_DARK, 0.4, out=vmul(UP, -1.0))
    box(MAT_TRIM, T_METAL, w2.p((alc_u0 + alc_u1) * 0.5 + 0.12, FLOOR_Y + 0.48, -0.26), (0.34, 0.42, 0.24), GALV)
    cyl(MAT_TRIM, T_METAL, w2.p(alc_u0 + 0.35, FLOOR_Y, -0.28), w2.p(alc_u0 + 0.35, FLOOR_Y + 0.85, -0.28), 0.03, 0.03, 5, GALV)
    # Red & white FDC sign + brass Fire Department Connection valve (from photo!)
    w2.quad_r(MAT_SIGN, S_FDC, 5.75, 6.45, FLOOR_Y + 2.38, FLOOR_Y + 2.78, 0.025, WHITE, fit=True)
    cyl(MAT_TRIM, T_METAL, w2.p(6.10, FLOOR_Y + 0.88, 0.0), w2.p(6.10, FLOOR_Y + 0.88, 0.14), 0.095, 0.095, 8, CRIMSON)
    cyl(MAT_TRIM, T_METAL, w2.p(6.10, FLOOR_Y + 0.88, 0.14), w2.p(6.10, FLOOR_Y + 0.88, 0.22), 0.055, 0.055, 6, BRASS)
    _security_camera(w2, 8.2, Y_PARA2 - 0.85, d_wall=0.0)
    _downspout(w2, 9.28, Y_PARA2 - 0.20, FLOOR_Y - 0.15, d_wall=0.0)

    # 2-Story North Upper Return Wall (W_N2, rising above 1-story roof) — with 2F return window from photo!
    _wall_with_openings(
        W_N2, MAT_CMU, 0.0, W_N2.L, Y_ROOF1 - 0.10, Y_PARA2 - 0.08,
        holes=((1.1, 2.9, y2_0, y2_1), (5.5, 8.2, y2_0, y2_1)),
        d=0.0, col=CMU_GREY, scale=1.0 / 2.4,
    )
    W_N2.slab(MAT_TRIM, T_CHARCOAL, -0.04, W_N2.L + 0.04, Y_PARA2 - 0.08, Y_PARA2 + 0.05, -0.28, 0.08, JET, bottom=True)
    _sliding_window_2f(W_N2, 1.1, 2.9, y2_0, y2_1, panes=2)
    _sliding_window_2f(W_N2, 5.5, 8.2, y2_0, y2_1, panes=3)

    # ------------------------------------------------------------------
    # C. SOUTH REAR WALL (2-Story W_S, L = 12.64 m)
    # ------------------------------------------------------------------
    holes_s = (
        (1.8, 4.4, y2_0, y2_1),
        (5.5, 7.6, y2_0, y2_1),
        (8.7, 11.1, y2_0, y2_1),
        (5.4, 6.5, FLOOR_Y, FLOOR_Y + 2.18),
    )
    _wall_with_openings(W_S, MAT_CMU, 0.0, W_S.L, BASE_Y, Y_PARA2 - 0.08, holes_s, d=0.0, col=CMU_GREY, scale=1.0 / 2.4)
    W_S.slab(MAT_TRIM, T_CHARCOAL, -0.04, W_S.L + 0.04, Y_PARA2 - 0.08, Y_PARA2 + 0.05, -0.28, 0.08, JET, bottom=True)
    _sliding_window_2f(W_S, 1.8, 4.4, y2_0, y2_1, panes=3)
    _sliding_window_2f(W_S, 5.5, 7.6, y2_0, y2_1, panes=2)
    _sliding_window_2f(W_S, 8.7, 11.1, y2_0, y2_1, panes=3)
    W_S.quad_r(MAT_TRIM, T_STEELDOOR, 5.4, 6.5, FLOOR_Y, FLOOR_Y + 2.18, -0.08, STEEL_DOOR, fit=True)

    # ------------------------------------------------------------------
    # D. WEST PARKING-LOT FLANK (W_W, L = 37.53 m: 0..27.96 is 1-story + mural, 27.96..37.53 is 2-story)
    # ------------------------------------------------------------------
    u_split = vlen(vsub(v3(P_W_STEP[0], 0.0, P_W_STEP[1]), v3(P_NW[0], 0.0, P_NW[1])))
    # 1-story west CMU wall with rear service door
    _wall_with_openings(
        W_W, MAT_CMU, 0.0, u_split, BASE_Y, Y_PARA1 - 0.36,
        holes=((21.8, 22.9, FLOOR_Y, FLOOR_Y + 2.18),),
        d=0.0, col=CMU_GREY, scale=1.0 / 2.4,
    )
    W_W.quad_r(MAT_TRIM, T_STEELDOOR, 21.8, 22.9, FLOOR_Y, FLOOR_Y + 2.18, -0.08, STEEL_DOOR, fit=True)
    W_W.slab(MAT_TRIM, T_CRIMSON, 0.0, u_split, Y_PARA1 - 0.36, Y_PARA1 - 0.08, -0.22, 0.08, CRIMSON, bottom=True)
    W_W.slab(MAT_TRIM, T_CHARCOAL, -0.04, u_split + 0.04, Y_PARA1 - 0.08, Y_PARA1 + 0.04, -0.26, 0.13, JET, bottom=True)

    # Famous Movie Madness West Parking-Lot Cinema Mural (16.2 m wide x 3.1 m tall)
    m_u0, m_u1, m_y0, m_y1 = 2.6, 18.8, FLOOR_Y + 0.42, Y_PARA1 - 0.52
    W_W.slab(MAT_TRIM, T_CHARCOAL, m_u0 - 0.08, m_u1 + 0.08, m_y0 - 0.08, m_y1 + 0.08, 0.0, 0.04, JET, bottom=True)
    world_quad(MAT_MURAL, W_W.r(m_u0, m_u1, m_y0, m_y1, 0.046), WHITE, out=W_W.n)
    # Fix mural UVs cleanly to full 0..1 of the 2048px MM_CinemaMural canvas
    bk_m = BUCKETS[(CURRENT_OBJ, MAT_MURAL)]
    bk_m.uv[-4:] = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]
    # Wall-pack floodlights washing the west mural & parking lot
    for u in (5.5, 10.7, 15.9, 22.35):
        W_W.slab(MAT_TRIM, T_CHARCOAL, u - 0.16, u + 0.16, Y_PARA1 - 0.50, Y_PARA1 - 0.32, 0.0, 0.22, CHARCOAL, bottom=True)
        swatch_poly("warm_led", [W_W.p(u - 0.13, Y_PARA1 - 0.505, 0.03), W_W.p(u + 0.13, Y_PARA1 - 0.505, 0.03), W_W.p(u + 0.13, Y_PARA1 - 0.505, 0.20), W_W.p(u - 0.13, Y_PARA1 - 0.505, 0.20)], out=vmul(UP, -1.0))

    # 2-story west CMU wall (u_split .. W_W.L)
    holes_w2 = ((u_split + 1.4, u_split + 4.1, y2_0, y2_1), (u_split + 5.5, u_split + 8.1, y2_0, y2_1))
    _wall_with_openings(W_W, MAT_CMU, u_split, W_W.L, BASE_Y, Y_PARA2 - 0.08, holes_w2, d=0.0, col=CMU_GREY, scale=1.0 / 2.4)
    W_W.slab(MAT_TRIM, T_CHARCOAL, u_split - 0.04, W_W.L + 0.04, Y_PARA2 - 0.08, Y_PARA2 + 0.05, -0.28, 0.08, JET, bottom=True)
    _sliding_window_2f(W_W, u_split + 1.4, u_split + 4.1, y2_0, y2_1, panes=3)
    _sliding_window_2f(W_W, u_split + 5.5, u_split + 8.1, y2_0, y2_1, panes=3)
    _downspout(W_W, u_split - 0.25, Y_PARA1 - 0.20, FLOOR_Y - 0.15, d_wall=0.0)


# =============================================================================
# 6. ICONIC MOVIE MADNESS MARQUEE, NEON BLADE SIGN & POSTER DISPLAY FRAMES
# =============================================================================
def _chase_bulbs(p0, p1, outward, count, radius=0.028):
    """Row of 3D rounded incandescent marquee chase bulbs between p0 and p1."""
    for i in range(count):
        t = (i + 0.5) / count
        c = vadd(p0, vmul(vsub(p1, p0), t))
        sw = "bulb" if i % 3 != 2 else "neon_gold"
        cyl(MAT_TRIM, T_METAL, c, vadd(c, vmul(outward, 0.016)), radius * 1.12, radius * 1.04, 5, BRASS, cap=False)
        cyl(MAT_SIGN, None, vadd(c, vmul(outward, 0.016)), vadd(c, vmul(outward, 0.060)), radius, 0.008, 6, WHITE, cap=False, sw=sw)


def build_signage():
    global CURRENT_OBJ
    CURRENT_OBJ = "MM_Signage"
    w = W_N

    # --- 1. Iconic Projecting Trapezoidal Cinema Marquee Canopy over Entrance ---
    # Centered on Belmont entrance (u_c = 7.66 m): back width 7.40 m, front width 6.10 m, depth 1.18 m
    uc = 7.66
    hb, hf = 3.70, 3.05
    d_back, d_front = 0.08, 1.26
    ym0, ym1 = Y_FRIEZE0 + 0.08, Y_FRIEZE0 + 1.32       # 1.24 m tall marquee fascia

    # Corner points at bottom (ym0) and top (ym1)
    bl_b = w.p(uc - hb, ym0, d_back)
    br_b = w.p(uc + hb, ym0, d_back)
    fl_b = w.p(uc - hf, ym0, d_front)
    fr_b = w.p(uc + hf, ym0, d_front)
    bl_t = w.p(uc - hb, ym1, d_back)
    br_t = w.p(uc + hb, ym1, d_back)
    fl_t = w.p(uc - hf, ym1, d_front)
    fr_t = w.p(uc + hf, ym1, d_front)

    # Top deck & crimson soffit underside with 8 glowing warm cinema downlights
    reg_quad(MAT_TRIM, T_CHARCOAL, [bl_t, br_t, fr_t, fl_t], CHARCOAL, out=UP)
    reg_quad(MAT_TRIM, T_CRIMSON, [bl_b, fl_b, fr_b, br_b], CRIMSON_DK, out=vmul(UP, -1.0))
    for k in range(8):
        u_l = uc - 2.65 + k * (5.30 / 7.0)
        c_l = w.p(u_l, ym0 - 0.015, 0.72)
        cyl(MAT_SIGN, None, vadd(c_l, (0.0, 0.015, 0.0)), c_l, 0.085, 0.075, 6, WHITE, cap=True, sw="warm_led")

    # Stepped crimson & brass crown/apron trim rails around front + angled sides
    def _marquee_face(a0, a1, b0, b1, reg):
        f_u = vunit(vsub(a1, a0))
        f_n = (-f_u[2], 0.0, f_u[0])
        # Backing cabinet
        reg_quad(MAT_TRIM, T_CRIMSON, [a0, a1, b1, b0], CRIMSON, out=f_n)
        # Upper & lower jet-black chase-bulb channel rails projecting 0.05 m
        for y_lo, y_hi in ((0.0, 0.11), (1.13, 1.24)):
            p0 = vadd(a0, (0.0, y_lo, 0.0))
            p1 = vadd(a1, (0.0, y_lo, 0.0))
            q0 = vadd(a0, (0.0, y_hi, 0.0))
            q1 = vadd(a1, (0.0, y_hi, 0.0))
            o = vmul(f_n, 0.055)
            reg_quad(MAT_TRIM, T_CHARCOAL, [vadd(p0, o), vadd(p1, o), vadd(q1, o), vadd(q0, o)], JET, out=f_n)
            reg_quad(MAT_TRIM, T_METAL, [q0, q1, vadd(q1, o), vadd(q0, o)], BRASS, out=UP)
            reg_quad(MAT_TRIM, T_METAL, [p0, vadd(p0, o), vadd(p1, o), p1], BRASS, out=vmul(UP, -1.0))
        # Glowing backlit marquee sign face inset cleanly between the bulb rails
        o_s = vmul(f_n, 0.025)
        reg_quad(
            MAT_SIGN, reg,
            [vadd(a0, (0.0, 0.115, 0.0)) if k == 0 else (vadd(a1, (0.0, 0.115, 0.0)) if k == 1 else (vadd(a1, (0.0, 1.125, 0.0)) if k == 2 else vadd(a0, (0.0, 1.125, 0.0)))) for k in range(4)],
            WHITE, fit=True, out=f_n,
        )
        # Shift last 4 vertices slightly forward along f_n to prevent coplanarity
        bk = BUCKETS[(CURRENT_OBJ, MAT_SIGN)]
        for idx in range(len(bk.v) - 4, len(bk.v)):
            bk.v[idx] = vadd(bk.v[idx], o_s)
        return f_n

    fn_front = _marquee_face(fl_b, fr_b, fl_t, fr_t, S_MARQUEE)
    fn_left = _marquee_face(bl_b, fl_b, bl_t, fl_t, S_SIDE)
    fn_right = _marquee_face(fr_b, br_b, fr_t, br_t, S_SIDE)

    # 3D incandescent chase bulbs along front (top & bottom) and angled sides + glowing neon rails
    _chase_bulbs(vadd(fl_b, (0.0, 0.055, 0.0)), vadd(fr_b, (0.0, 0.055, 0.0)), fn_front, 22)
    _chase_bulbs(vadd(fl_t, (0.0, -0.055, 0.0)), vadd(fr_t, (0.0, -0.055, 0.0)), fn_front, 22)
    _chase_bulbs(vadd(bl_b, (0.0, 0.055, 0.0)), vadd(fl_b, (0.0, 0.055, 0.0)), fn_left, 6)
    _chase_bulbs(vadd(bl_t, (0.0, -0.055, 0.0)), vadd(fl_t, (0.0, -0.055, 0.0)), fn_left, 6)
    _chase_bulbs(vadd(fr_b, (0.0, 0.055, 0.0)), vadd(br_b, (0.0, 0.055, 0.0)), fn_right, 6)
    _chase_bulbs(vadd(fr_t, (0.0, -0.055, 0.0)), vadd(br_t, (0.0, -0.055, 0.0)), fn_right, 6)
    # Glowing crimson neon border tubes along marquee top crest + art-deco corner fluted columns
    for y_off, sw_tube in ((0.08, "neon_red"), (0.16, "neon_gold")):
        cyl(MAT_SIGN, None, vadd(fl_t, (0.0, y_off, 0.0)), vadd(fr_t, (0.0, y_off, 0.0)), 0.020, 0.020, 6, WHITE, sw=sw_tube)
        cyl(MAT_SIGN, None, vadd(bl_t, (0.0, y_off, 0.0)), vadd(fl_t, (0.0, y_off, 0.0)), 0.018, 0.018, 6, WHITE, sw=sw_tube)
        cyl(MAT_SIGN, None, vadd(fr_t, (0.0, y_off, 0.0)), vadd(br_t, (0.0, y_off, 0.0)), 0.018, 0.018, 6, WHITE, sw=sw_tube)
    for col_pt in (fl_b, fr_b):
        cyl(MAT_TRIM, T_METAL, vadd(col_pt, (0.0, -0.04, 0.0)), vadd(col_pt, (0.0, 1.32, 0.0)), 0.055, 0.055, 8, BRASS)
        cyl(MAT_SIGN, None, vadd(col_pt, (0.0, 1.32, 0.0)), vadd(col_pt, (0.0, 1.46, 0.0)), 0.050, 0.015, 8, WHITE, sw="neon_gold")
    # Decorative Art-Deco stepped cinema fin crest centered on marquee roof
    for k, (hw_f, hf_y) in enumerate(((1.65, 0.24), (1.10, 0.42), (0.52, 0.58))):
        w.slab(MAT_TRIM, T_CRIMSON, uc - hw_f, uc + hw_f, ym1, ym1 + hf_y, d_front - 0.14, d_front - 0.04, CRIMSON if k != 1 else CHARCOAL)
    cyl(MAT_SIGN, None, w.p(uc, ym1 + 0.58, d_front - 0.09), w.p(uc, ym1 + 0.84, d_front - 0.09), 0.032, 0.012, 8, WHITE, sw="neon_red")

    # Diagonal steel tension rods anchoring the cinema marquee into the stepped crown parapet
    for du in (-2.45, 2.45):
        cyl(MAT_TRIM, T_CHARCOAL, w.p(uc + du, ym1, d_front - 0.16), w.p(uc + du * 1.08, Y_CROWN - 0.25, 0.10), 0.024, 0.024, 6, CHARCOAL)

    # --- 2. NE Corner Vertical Neon Blade Sign ("MOVIE MADNESS" / "VIDEO") ---
    # Projects 1.15 m outward along the 45-degree NE corner bisector (Belmont & 44th!)
    corner_o = v3(P_NE[0], 0.0, P_NE[1])
    diag_n = vunit(vadd(W_N.n, W_E1.n))                 # points NE (+0.707, 0, -0.707)
    diag_t = (-diag_n[2], 0.0, diag_n[0])               # perpendicular thickness axis
    b_d0, b_d1 = 0.28, 1.32
    b_y0, b_y1 = Y_HEAD + 0.12, Y_FRONT_PARA + 1.35     # rises proudly above the NE corner parapet!
    half_th = 0.12
    for side in (-1.0, 1.0):
        off = vmul(diag_t, side * half_th)
        p_in = vadd(corner_o, vadd(vmul(diag_n, b_d0), off))
        p_out = vadd(corner_o, vadd(vmul(diag_n, b_d1), off))
        face_pts = [vadd(p_in, (0.0, b_y0, 0.0)), vadd(p_out, (0.0, b_y0, 0.0)), vadd(p_out, (0.0, b_y1, 0.0)), vadd(p_in, (0.0, b_y1, 0.0))]
        if side < 0.0:
            face_pts = [face_pts[1], face_pts[0], face_pts[3], face_pts[2]]
        f_out = vmul(diag_t, side)
        reg_quad(MAT_SIGN, S_BLADE, face_pts, WHITE, fit=True, out=f_out)
    # Blade sign perimeter dark-steel edge wrap & crimson crown fin
    p_in_m = vadd(corner_o, vmul(diag_n, b_d0))
    p_out_m = vadd(corner_o, vmul(diag_n, b_d1))
    off_p = vmul(diag_t, half_th)
    off_m = vmul(diag_t, -half_th)
    for y_e, out in ((b_y0, vmul(UP, -1.0)), (b_y1, UP)):
        reg_quad(MAT_TRIM, T_CRIMSON, [vadd(p_in_m, vadd(off_m, (0, y_e, 0))), vadd(p_out_m, vadd(off_m, (0, y_e, 0))), vadd(p_out_m, vadd(off_p, (0, y_e, 0))), vadd(p_in_m, vadd(off_p, (0, y_e, 0)))], CRIMSON, out=out)
    for p_e, out in ((p_in_m, vmul(diag_n, -1.0)), (p_out_m, diag_n)):
        reg_quad(MAT_TRIM, T_CRIMSON, [vadd(p_e, vadd(off_m, (0, b_y0, 0))), vadd(p_e, vadd(off_p, (0, b_y0, 0))), vadd(p_e, vadd(off_p, (0, b_y1, 0))), vadd(p_e, vadd(off_m, (0, b_y1, 0)))], CRIMSON, out=out)
    # Glowing chase bulbs running up the outer leading edge of the NE corner blade sign
    _chase_bulbs(vadd(p_out_m, (0.0, b_y0 + 0.12, 0.0)), vadd(p_out_m, (0.0, b_y1 - 0.12, 0.0)), diag_n, 14, radius=0.025)
    # Heavy steel mounting brackets tying blade sign to NE corner pier
    for y_b in (b_y0 + 0.35, (b_y0 + b_y1) * 0.5, b_y1 - 0.65):
        beam(MAT_TRIM, T_CHARCOAL, vadd(corner_o, (0.0, y_b, 0.0)), vadd(p_in_m, (0.0, y_b, 0.0)), 0.09, 0.09, CHARCOAL)

    # --- 3. Glowing Backlit 3D Movie-Poster Display Frames (Belmont Piers + NE 44th Corner) ---
    _poster_case(W_N, 0.55, FLOOR_Y + 0.86, FLOOR_Y + 2.38, 0.82, poster_idx=0, d_wall=0.10)
    _poster_case(W_N, 5.80, FLOOR_Y + 0.86, FLOOR_Y + 2.38, 0.82, poster_idx=1, d_wall=0.10)
    _poster_case(W_N, 9.52, FLOOR_Y + 0.86, FLOOR_Y + 2.38, 0.82, poster_idx=2, d_wall=0.10)
    _poster_case(W_N, 14.77, FLOOR_Y + 0.86, FLOOR_Y + 2.38, 0.82, poster_idx=3, d_wall=0.10)
    # Two additional movie-poster frames along the SE 44th corner storefront wall
    _poster_case(W_E1, 21.35, FLOOR_Y + 0.86, FLOOR_Y + 2.38, 0.84, poster_idx=1, d_wall=0.02)
    _poster_case(W_E1, 27.42, FLOOR_Y + 0.86, FLOOR_Y + 2.38, 0.80, poster_idx=0, d_wall=0.10)

    # --- 4. Glowing Interior Window Neon Signs ("OPEN / 90,000+ TITLES") ---
    for u_n in (3.18, 12.14):
        W_N.slab(MAT_TRIM, T_CHARCOAL, u_n - 0.58, u_n + 0.58, Y_SILL + 1.15, Y_SILL + 1.78, -0.26, -0.20, JET, bottom=True)
        W_N.quad_r(MAT_SIGN, S_OPEN, u_n - 0.55, u_n + 0.55, Y_SILL + 1.18, Y_SILL + 1.75, -0.194, WHITE, fit=True)
        for dx in (-0.42, 0.42):
            cyl(MAT_TRIM, T_CHARCOAL, W_N.p(u_n + dx, Y_SILL + 1.78, -0.23), W_N.p(u_n + dx, Y_HEAD, -0.23), 0.008, 0.008, 4, CHARCOAL, cap=False)


# =============================================================================
# 7. VISIBLE BRIGHTLY LIT 3D INTERIOR — VIDEO SHELVES & HOLLYWOOD PROP CASES
# =============================================================================
def _video_shelf_unit(x, z, length, yaw=0.0, height=1.82, aisle_idx=0, show_endcap=True):
    """Double-sided 3D wooden video-rental browsing rack packed with colorful VHS/DVD rows."""
    R = rot_y(yaw)
    c = v3(x, FLOOR_Y, z)
    depth = 0.48

    def _pt(lx, ly, lz):
        return vadd(c, mat_vec(R, (lx, ly, lz)))

    # Wooden base plinth, vertical spine divider, end panels, top cap
    box(MAT_TRIM, T_WOOD, _pt(0.0, 0.08, 0.0), (length, 0.16, depth), WOOD_WARM, R=R, skip="b")
    box(MAT_TRIM, T_WOOD, _pt(0.0, height * 0.5, 0.0), (length - 0.04, height - 0.12, 0.05), tint(WOOD_WARM, 0.85), R=R, skip="bt")
    box(MAT_TRIM, T_WOOD, _pt(0.0, height + 0.03, 0.0), (length + 0.04, 0.06, depth + 0.04), WOOD_WARM, R=R)
    for sx in (-length * 0.5 + 0.025, length * 0.5 - 0.025):
        box(MAT_TRIM, T_WOOD, _pt(sx, height * 0.5, 0.0), (0.05, height, depth + 0.02), WOOD_WARM, R=R, skip="bt")

    # 5 Horizontal wooden shelf ledges + glowing colorful movie-jacket banks on both sides
    reg_shelf = I_SHELF_A if aisle_idx % 2 == 0 else I_SHELF_B
    for side in (-1.0, 1.0):
        n_out = mat_vec(R, (0.0, 0.0, side))
        # Colorful VHS/DVD spine bank recessed cleanly inside the shelf depth
        z_sp = side * 0.19
        pts = [
            _pt(-length * 0.47, 0.16, z_sp),
            _pt(length * 0.47, 0.16, z_sp),
            _pt(length * 0.47, height - 0.06, z_sp),
            _pt(-length * 0.47, height - 0.06, z_sp),
        ]
        if side < 0.0:
            pts = [pts[1], pts[0], pts[3], pts[2]]
        reg_quad(MAT_INT, reg_shelf, pts, WHITE, fit=True, out=n_out)
        # 4 stepped wooden shelf lip rails giving true 3D shadow depth
        for k in range(1, 5):
            yk = 0.16 + (height - 0.22) * (k / 5.0)
            box(MAT_TRIM, T_WOOD, _pt(0.0, yk, side * 0.215), (length - 0.08, 0.035, 0.05), tint(WOOD_WARM, 1.08), R=R)

    # Raised crimson cinema genre header board perched atop the shelf
    y_h0, y_h1 = height + 0.06, height + 0.32
    box(MAT_TRIM, T_CRIMSON, _pt(0.0, (y_h0 + y_h1) * 0.5, 0.0), (min(length * 0.72, 1.80), 0.26, 0.05), CRIMSON, R=R)
    hw_s = min(length * 0.35, 0.88)
    v0 = (aisle_idx % 4) * 0.25
    v1 = v0 + 0.25
    for side in (-1.0, 1.0):
        n_out = mat_vec(R, (0.0, 0.0, side))
        pts = [_pt(-hw_s, y_h0 + 0.02, side * 0.029), _pt(hw_s, y_h0 + 0.02, side * 0.029), _pt(hw_s, y_h1 - 0.02, side * 0.029), _pt(-hw_s, y_h1 - 0.02, side * 0.029)]
        if side < 0.0:
            pts = [pts[1], pts[0], pts[3], pts[2]]
        reg_quad(MAT_INT, I_AISLE, pts, WHITE, fit=True, sub=(0.0, v0, 1.0, v1), out=n_out)

    # 3D Protruding Staff-Pick & New-Release Video Cases displayed on the Belmont-facing endcap!
    if show_endcap:
        ec_cols = (CRIMSON, SCI_BLUE, GOLD_PROP, CREAM, srgb(62, 168, 96), srgb(218, 108, 42))
        for r_i in range(4):
            yk = 0.42 + r_i * 0.36
            box(MAT_TRIM, T_WOOD, _pt(length * 0.5 + 0.07, yk - 0.10, 0.0), (0.14, 0.03, depth - 0.04), WOOD_WARM, R=R)
            for c_i, lz in enumerate((-0.13, 0.13)):
                vc = ec_cols[(aisle_idx * 3 + r_i * 2 + c_i) % len(ec_cols)]
                box(MAT_TRIM, T_PAINT, _pt(length * 0.5 + 0.085, yk + 0.02, lz), (0.04, 0.21, 0.14), vc, R=R)


def _prop_display_case(x, z, yaw=0.0, prop_kind=0):
    """Illuminated Hollywood prop museum vitrine (wood pedestal + glass cabinet + 3D movie artifact)."""
    R = rot_y(yaw)
    c = v3(x, FLOOR_Y, z)
    w, d = 1.08, 0.78
    ped_h, glass_h = 0.82, 1.12

    def _pt(lx, ly, lz):
        return vadd(c, mat_vec(R, (lx, ly, lz)))

    # Museum wood pedestal + crimson velvet deck + overhead spotlight hood
    box(MAT_TRIM, T_CHARCOAL, _pt(0.0, ped_h * 0.5, 0.0), (w, ped_h, d), CHARCOAL, R=R, skip="b")
    box(MAT_TRIM, T_CRIMSON, _pt(0.0, ped_h + 0.025, 0.0), (w - 0.06, 0.05, d - 0.06), CRIMSON, R=R, skip="b")
    box(MAT_TRIM, T_CHARCOAL, _pt(0.0, ped_h + glass_h + 0.07, 0.0), (w + 0.04, 0.14, d + 0.04), CHARCOAL, R=R)
    # Glowing museum vitrine downlight
    swatch_poly("warm_led", [_pt(-0.34, ped_h + glass_h - 0.005, -0.22), _pt(0.34, ped_h + glass_h - 0.005, -0.22), _pt(0.34, ped_h + glass_h - 0.005, 0.22), _pt(-0.34, ped_h + glass_h - 0.005, 0.22)], out=vmul(UP, -1.0))
    # Brass corner stiles + 4 clear vitrine glass walls
    for sx in (-w * 0.48, w * 0.48):
        for sz in (-d * 0.48, d * 0.48):
            box(MAT_TRIM, T_METAL, _pt(sx, ped_h + glass_h * 0.5, sz), (0.035, glass_h, 0.035), BRASS, R=R, skip="bt")
    for pts_g, nloc in (
        (((-w * 0.47, ped_h, -d * 0.47), (w * 0.47, ped_h, -d * 0.47), (w * 0.47, ped_h + glass_h, -d * 0.47), (-w * 0.47, ped_h + glass_h, -d * 0.47)), (0, 0, -1)),
        (((w * 0.47, ped_h, d * 0.47), (-w * 0.47, ped_h, d * 0.47), (-w * 0.47, ped_h + glass_h, d * 0.47), (w * 0.47, ped_h + glass_h, d * 0.47)), (0, 0, 1)),
        (((w * 0.47, ped_h, -d * 0.47), (w * 0.47, ped_h, d * 0.47), (w * 0.47, ped_h + glass_h, d * 0.47), (w * 0.47, ped_h + glass_h, -d * 0.47)), (1, 0, 0)),
        (((-w * 0.47, ped_h, d * 0.47), (-w * 0.47, ped_h, -d * 0.47), (-w * 0.47, ped_h + glass_h, -d * 0.47), (-w * 0.47, ped_h + glass_h, d * 0.47)), (-1, 0, 0)),
    ):
        glass_quad([_pt(*q) for q in pts_g], out=mat_vec(R, nloc))

    # Museum exhibit placard on front of pedestal
    reg_quad(MAT_INT, I_MUSEUM, [_pt(-0.26, 0.44, -d * 0.505), _pt(0.26, 0.44, -d * 0.505), _pt(0.26, 0.72, -d * 0.505), _pt(-0.26, 0.72, -d * 0.505)], WHITE, fit=True, out=mat_vec(R, (0, 0, -1)))

    # 3D Iconic Hollywood Prop inside the vitrine!
    yb = ped_h + 0.05
    if prop_kind % 4 == 0:                              # Vintage 35mm cinema camera with twin film reels
        box(MAT_TRIM, T_CHARCOAL, _pt(0.0, yb + 0.36, 0.0), (0.34, 0.24, 0.22), CHARCOAL, R=R)
        cyl(MAT_TRIM, T_METAL, _pt(0.0, yb + 0.36, -0.11), _pt(0.0, yb + 0.36, -0.28), 0.055, 0.075, 8, ALU)
        for rx in (-0.11, 0.11):
            cyl(MAT_TRIM, T_METAL, _pt(rx, yb + 0.62, -0.04), _pt(rx, yb + 0.62, 0.04), 0.13, 0.13, 10, GOLD_PROP)
        for tx, tz in ((-0.16, -0.14), (0.16, -0.14), (0.0, 0.16)):
            cyl(MAT_TRIM, T_WOOD, _pt(tx, yb, tz), _pt(0.0, yb + 0.25, 0.0), 0.018, 0.018, 5, WOOD_WARM, cap=False)
    elif prop_kind % 4 == 1:                            # Sci-fi space helmet & glowing visor
        cyl(MAT_TRIM, T_METAL, _pt(0.0, yb, 0.0), _pt(0.0, yb + 0.30, 0.0), 0.15, 0.06, 8, CHARCOAL)
        cyl(MAT_TRIM, T_PAINT, _pt(0.0, yb + 0.30, 0.0), _pt(0.0, yb + 0.68, 0.0), 0.19, 0.17, 10, CREAM)
        cyl(MAT_SIGN, None, _pt(0.0, yb + 0.42, -0.08), _pt(0.0, yb + 0.58, -0.08), 0.14, 0.14, 8, SCI_BLUE, sw="neon_cyan")
    elif prop_kind % 4 == 2:                            # Golden Hollywood statuette & stacked film reels
        cyl(MAT_TRIM, T_CHARCOAL, _pt(0.0, yb, 0.0), _pt(0.0, yb + 0.14, 0.0), 0.16, 0.14, 8, JET)
        cyl(MAT_TRIM, T_METAL, _pt(0.0, yb + 0.14, 0.0), _pt(0.0, yb + 0.66, 0.0), 0.075, 0.055, 8, GOLD_PROP)
        cyl(MAT_TRIM, T_METAL, _pt(0.0, yb + 0.66, 0.0), _pt(0.0, yb + 0.80, 0.0), 0.075, 0.065, 8, GOLD_PROP)
        cyl(MAT_TRIM, T_METAL, _pt(0.28, yb, 0.05), _pt(0.28, yb + 0.18, 0.05), 0.15, 0.15, 10, ALU)
    else:                                               # Costume mannequin bust + clapperboard
        cyl(MAT_TRIM, T_CHARCOAL, _pt(0.0, yb, 0.0), _pt(0.0, yb + 0.35, 0.0), 0.14, 0.05, 8, CHARCOAL)
        box(MAT_TRIM, T_CRIMSON, _pt(0.0, yb + 0.56, 0.0), (0.36, 0.44, 0.18), CRIMSON, R=R)
        cyl(MAT_TRIM, T_PAINT, _pt(0.0, yb + 0.78, 0.0), _pt(0.0, yb + 0.96, 0.0), 0.09, 0.08, 8, CREAM)
        box(MAT_TRIM, T_CHARCOAL, _pt(-0.30, yb + 0.18, -0.14), (0.28, 0.24, 0.03), JET, yaw=yaw + 0.35)


def build_interior():
    """Brightly lit 3D video-store interior visible directly through the Belmont & NE 44th windows."""
    global CURRENT_OBJ
    CURRENT_OBJ = "MM_Interior"

    x_w, x_e = 387.55, 402.05
    z_n, z_s = -649.55, -624.50

    # Cinema crimson-gold carpet floor & luminous acoustic ceiling
    reg_quad(MAT_INT, I_CARPET, [(x_w, FLOOR_Y, z_n), (x_e, FLOOR_Y, z_n), (x_e, FLOOR_Y, z_s), (x_w, FLOOR_Y, z_s)], WHITE, out=UP)
    reg_quad(MAT_INT, I_CEIL, [(x_w, Y_CEIL, z_n), (x_w, Y_CEIL, z_s), (x_e, Y_CEIL, z_s), (x_e, Y_CEIL, z_n)], WHITE, out=vmul(UP, -1.0))

    # 16 Bright linear ceiling fluorescent light troffers illuminating the video aisles
    for xi in (389.6, 392.9, 396.3, 399.7):
        for zi in (-647.4, -642.2, -636.6, -630.8):
            swatch_poly("warm_led", [(xi - 0.16, Y_CEIL - 0.02, zi - 1.15), (xi + 0.16, Y_CEIL - 0.02, zi - 1.15), (xi + 0.16, Y_CEIL - 0.02, zi + 1.15), (xi - 0.16, Y_CEIL - 0.02, zi + 1.15)], out=vmul(UP, -1.0))

    # Interior perimeter walls (south checkout backdrop + east/west lined with video shelves)
    reg_quad(MAT_INT, I_BACKWALL, [(x_w, FLOOR_Y, z_s), (x_e, FLOOR_Y, z_s), (x_e, Y_CEIL, z_s), (x_w, Y_CEIL, z_s)], WHITE, fit=True, out=(0, 0, -1))
    reg_quad(MAT_INT, I_SHELF_A, [(x_w, FLOOR_Y, z_n), (x_w, FLOOR_Y, z_s), (x_w, Y_CEIL, z_s), (x_w, Y_CEIL, z_n)], WHITE, fit=True, out=(1, 0, 0))
    reg_quad(MAT_INT, I_SHELF_B, [(x_e, FLOOR_Y, z_s), (x_e, FLOOR_Y, -644.6), (x_e, Y_CEIL, -644.6), (x_e, Y_CEIL, z_s)], WHITE, fit=True, out=(-1, 0, 0))

    # Inner backs of the front north masonry piers so glazing views feel architecturally solid
    for u0, u1 in ((0.0, 1.10), (5.25, 6.35), (8.97, 10.07), (14.22, W_N.L)):
        W_N.quad_r(MAT_TRIM, T_PAINT, u0, u1, FLOOR_Y, Y_CEIL, -0.24, CREAM, flip=True)

    # --- Front Window Hollywood Prop Museum Display Cases (immediately visible from Belmont!) ---
    _prop_display_case(399.35, -648.65, yaw=0.0, prop_kind=0)           # East Belmont window: 35mm cinema camera
    _prop_display_case(390.35, -648.65, yaw=0.0, prop_kind=1)           # West Belmont window: sci-fi helmet
    _prop_display_case(401.10, -646.20, yaw=math.pi * 0.5, prop_kind=2) # NE 44th window: golden statuette
    _prop_display_case(394.80, -644.80, yaw=0.0, prop_kind=3)           # Center lobby vitrine behind entry doors
    _prop_display_case(397.70, -648.65, yaw=0.0, prop_kind=2)           # East Belmont window 2: golden reel & trophy
    _prop_display_case(392.00, -648.65, yaw=0.0, prop_kind=0)           # West Belmont window 2: vintage camera

    # Suspended vintage cinema pendant lamps & ceiling track rails across front display zone & counter
    for tz in (-648.4, -644.8, -628.2):
        beam(MAT_TRIM, T_CHARCOAL, (388.2, Y_CEIL - 0.14, tz), (401.4, Y_CEIL - 0.14, tz), 0.05, 0.05, CHARCOAL)
    for px, pz in ((390.35, -648.4), (392.00, -648.4), (394.80, -646.6), (397.70, -648.4), (399.35, -648.4), (393.0, -628.2), (394.8, -628.2), (396.6, -628.2)):
        yl = FLOOR_Y + 2.74
        cyl(MAT_TRIM, T_CHARCOAL, (px, yl + 0.22, pz), (px, Y_CEIL - 0.14, pz), 0.010, 0.010, 5, CHARCOAL, cap=False)
        cyl(MAT_TRIM, T_CRIMSON, (px, yl + 0.22, pz), (px, yl, pz), 0.045, 0.19, 10, CRIMSON, cap=False)
        cyl(MAT_SIGN, None, (px, yl + 0.08, pz), (px, yl - 0.02, pz), 0.065, 0.035, 8, WHITE, sw="warm_led")

    # --- 6 Long 3D Double-Sided Rows of Colorful Video-Rental Shelves ---
    # 3 West browsing aisles + 3 East browsing aisles, running North-South (visible right through front glass!)
    for idx, sx in enumerate((389.4, 391.4, 393.3, 396.4, 398.4, 400.3)):
        _video_shelf_unit(sx, -642.0, length=5.6, yaw=math.pi * 0.5, height=1.82, aisle_idx=idx, show_endcap=True)
        _video_shelf_unit(sx, -634.2, length=5.8, yaw=math.pi * 0.5, height=1.82, aisle_idx=idx + 2, show_endcap=False)

    # --- Front Rental Checkout Counter & Clerk Monitors (East-West along Z = -627.8) ---
    box(MAT_TRIM, T_WOOD, (394.8, FLOOR_Y + 0.50, -627.8), (6.4, 1.00, 0.78), WOOD_WARM, skip="b")
    box(MAT_TRIM, T_CRIMSON, (394.8, FLOOR_Y + 1.02, -627.8), (6.52, 0.06, 0.88), CRIMSON)
    for mx in (393.2, 396.4):
        box(MAT_TRIM, T_CHARCOAL, (mx, FLOOR_Y + 1.24, -627.8), (0.46, 0.34, 0.24), CHARCOAL)
        swatch_poly("neon_cyan", [(mx - 0.19, FLOOR_Y + 1.11, -627.93), (mx + 0.19, FLOOR_Y + 1.11, -627.93), (mx + 0.19, FLOOR_Y + 1.37, -627.93), (mx - 0.19, FLOOR_Y + 1.37, -627.93)], out=(0, 0, -1))


# =============================================================================
# 8. ROOFTOP MEMBRANES, HVAC PACKAGE UNITS, DUCTWORK & ROOF LADDER
# =============================================================================
def _hvac_rtu(x, z, sx, sz, h=0.98, duct_dir=(1.0, 0.0)):
    """Commercial rooftop HVAC package unit on curb with louvers, top fan & insulated ductwork."""
    y0 = Y_ROOF1
    box(MAT_TRIM, T_WOOD, (x, y0 + 0.09, z), (sx + 0.12, 0.18, sz + 0.12), tint(WOOD_WARM, 0.7), skip="b")
    yc = y0 + 0.18
    box(MAT_TRIM, T_METAL, (x, yc + h * 0.5, z), (sx, h, sz), srgb(186, 189, 192), skip="b")
    box(MAT_TRIM, T_METAL, (x, yc + h + 0.03, z), (sx + 0.08, 0.06, sz + 0.08), GALV)
    # Louvered intake grilles on two visible sides
    reg_quad(MAT_TRIM, T_LOUVER, [(x - sx * 0.40, yc + 0.14, z - sz * 0.506), (x + sx * 0.40, yc + 0.14, z - sz * 0.506), (x + sx * 0.40, yc + h - 0.12, z - sz * 0.506), (x - sx * 0.40, yc + h - 0.12, z - sz * 0.506)], WHITE, fit=True, out=(0, 0, -1))
    reg_quad(MAT_TRIM, T_LOUVER, [(x + sx * 0.506, yc + 0.14, z - sz * 0.38), (x + sx * 0.506, yc + 0.14, z + sz * 0.38), (x + sx * 0.506, yc + h - 0.12, z + sz * 0.38), (x + sx * 0.506, yc + h - 0.12, z - sz * 0.38)], WHITE, fit=True, out=(1, 0, 0))
    # Top condenser fan housing
    cyl(MAT_TRIM, T_CHARCOAL, (x, yc + h + 0.06, z), (x, yc + h + 0.18, z), min(sx, sz) * 0.34, min(sx, sz) * 0.32, 10, CHARCOAL)
    # Sheet-metal supply duct elbow diving down into roof curb
    dx, dz = duct_dir
    px, pz = x + dx * (sx * 0.5 + 0.45), z + dz * (sz * 0.5 + 0.45)
    box(MAT_TRIM, T_METAL, ((x + px) * 0.5, yc + 0.46, (z + pz) * 0.5), (abs(px - x) + 0.42, 0.36, abs(pz - z) + 0.42), ALU)
    box(MAT_TRIM, T_METAL, (px, y0 + 0.32, pz), (0.44, 0.64, 0.44), ALU, skip="b")


def build_roof():
    global CURRENT_OBJ
    CURRENT_OBJ = "MM_Roof"

    # 1-Story main flat roof membrane (P_NE, P_NW, P_W_STEP, P_STEP_OUT)
    world_quad(MAT_ROOF, [v3(P_NW[0] + 0.15, Y_ROOF1, P_NW[1] + 0.15), v3(P_NE[0] - 0.15, Y_ROOF1, P_NE[1] + 0.15), v3(P_STEP_OUT[0] - 0.15, Y_ROOF1, P_STEP_OUT[1] - 0.10), v3(P_W_STEP[0] + 0.15, Y_ROOF1, P_W_STEP[1] - 0.10)], WHITE, scale=1.0 / 6.0, out=UP)
    # Inner parapet flashing around 1-story roof
    W_N.quad_w(MAT_CMU, 0.15, W_N.L - 0.15, Y_ROOF1, Y_FRONT_PARA - 0.08, -0.24, CMU_DARK, scale=0.4, flip=True)
    W_E1.quad_w(MAT_CMU, 0.10, W_E1.L - 0.15, Y_ROOF1, Y_PARA1 - 0.08, -0.22, CMU_DARK, scale=0.4, flip=True)
    u_split = vlen(vsub(v3(P_W_STEP[0], 0.0, P_W_STEP[1]), v3(P_NW[0], 0.0, P_NW[1])))
    W_W.quad_w(MAT_CMU, 0.15, u_split, Y_ROOF1, Y_PARA1 - 0.08, -0.22, CMU_DARK, scale=0.4, flip=True)

    # 2-Story south wing flat roof membrane + inner parapet flashing
    world_quad(MAT_ROOF, [v3(P_W_STEP[0] + 0.15, Y_ROOF2, P_W_STEP[1] + 0.15), v3(P_STEP_IN[0] - 0.15, Y_ROOF2, P_STEP_IN[1] + 0.15), v3(P_SE[0] - 0.15, Y_ROOF2, P_SE[1] - 0.15), v3(P_SW[0] + 0.15, Y_ROOF2, P_SW[1] - 0.15)], WHITE, scale=1.0 / 6.0, out=UP)
    for w_in in (W_N2, W_E2, W_S):
        w_in.quad_w(MAT_CMU, 0.15, w_in.L - 0.15, Y_ROOF2, Y_PARA2 - 0.08, -0.24, CMU_DARK, scale=0.4, flip=True)
    W_W.quad_w(MAT_CMU, u_split, W_W.L - 0.15, Y_ROOF2, Y_PARA2 - 0.08, -0.24, CMU_DARK, scale=0.4, flip=True)

    # 3 Commercial Rooftop HVAC Package Units (RTUs) on 1-story roof
    _hvac_rtu(391.4, -641.5, 1.85, 1.45, 0.98, duct_dir=(1.0, 0.0))
    _hvac_rtu(397.8, -635.0, 1.65, 1.40, 0.92, duct_dir=(-1.0, 0.0))
    _hvac_rtu(392.2, -628.2, 1.70, 1.30, 0.90, duct_dir=(0.0, 1.0))

    # Spun-aluminum roof exhaust fans & plumbing vent stacks
    for ex, ez, r, h in ((399.6, -644.2, 0.34, 0.52), (398.2, -626.8, 0.32, 0.48)):
        cyl(MAT_TRIM, T_METAL, (ex, Y_ROOF1, ez), (ex, Y_ROOF1 + h, ez), r * 0.72, r * 0.72, 8, GALV)
        cyl(MAT_TRIM, T_METAL, (ex, Y_ROOF1 + h, ez), (ex, Y_ROOF1 + h + 0.18, ez), r * 1.15, r * 0.75, 10, ALU, cap0=True)
    for vx, vz, y_base in ((389.2, -632.0, Y_ROOF1), (395.5, -625.0, Y_ROOF1), (390.5, -616.5, Y_ROOF2), (396.8, -615.2, Y_ROOF2)):
        cyl(MAT_TRIM, T_CHARCOAL, (vx, y_base, vz), (vx, y_base + 0.65, vz), 0.055, 0.055, 6, CHARCOAL)

    # Roof access hatch on 1-story roof + protective OSHA yellow safety rail + skylights
    box(MAT_TRIM, T_METAL, (395.4, Y_ROOF1 + 0.18, -625.4), (1.10, 0.36, 1.10), GALV, skip="b")
    box(MAT_TRIM, T_METAL, (395.4, Y_ROOF1 + 0.40, -625.4), (1.20, 0.08, 1.20), ALU)
    for rx, rz in ((394.75, -626.05), (396.05, -626.05), (394.75, -624.75), (396.05, -624.75)):
        cyl(MAT_TRIM, T_PAINT, (rx, Y_ROOF1, rz), (rx, Y_ROOF1 + 1.05, rz), 0.026, 0.026, 6, SAFETY_YEL)
    for yh in (Y_ROOF1 + 0.55, Y_ROOF1 + 1.02):
        for a, b in (((394.75, yh, -626.05), (396.05, yh, -626.05)), ((396.05, yh, -626.05), (396.05, yh, -624.75)), ((394.75, yh, -626.05), (394.75, yh, -624.75))):
            cyl(MAT_TRIM, T_PAINT, a, b, 0.022, 0.022, 6, SAFETY_YEL, cap=False)

    # 2 Commercial Skylight Curbs with mullioned glazing on 1-story roof
    for skx, skz in ((394.8, -644.6), (394.8, -637.8)):
        box(MAT_TRIM, T_METAL, (skx, Y_ROOF1 + 0.16, skz), (2.20, 0.32, 1.40), GALV, skip="bt")
        box(MAT_TRIM, T_CHARCOAL, (skx, Y_ROOF1 + 0.34, skz), (2.30, 0.06, 1.50), CHARCOAL, skip="b")
        glass_quad([(skx - 1.05, Y_ROOF1 + 0.375, skz - 0.65), (skx + 1.05, Y_ROOF1 + 0.375, skz - 0.65), (skx + 1.05, Y_ROOF1 + 0.375, skz + 0.65), (skx - 1.05, Y_ROOF1 + 0.375, skz + 0.65)], out=UP)
        for mx in (-0.52, 0.0, 0.52):
            box(MAT_TRIM, T_CHARCOAL, (skx + mx, Y_ROOF1 + 0.39, skz), (0.04, 0.04, 1.38), CHARCOAL)

    # Rooftop refrigerant & gas piping trunk connecting the 3 HVAC RTUs
    for zp in (-641.5, -635.0, -628.2):
        cyl(MAT_TRIM, T_METAL, (389.0, Y_ROOF1 + 0.24, zp), (399.5, Y_ROOF1 + 0.24, zp), 0.036, 0.036, 6, GALV)
    for x_sup in (390.2, 394.5, 398.4):
        for zp in (-641.5, -635.0, -628.2):
            box(MAT_TRIM, T_WOOD, (x_sup, Y_ROOF1 + 0.10, zp), (0.14, 0.20, 0.22), tint(WOOD_WARM, 0.7), skip="b")

    # Steel caged ladder rising from 1-story roof to 2-story apartment roof
    for lx in (391.2, 391.68):
        beam(MAT_TRIM, T_METAL, (lx, Y_ROOF1, P_W_STEP[1] - 0.18), (lx, Y_PARA2 + 0.65, P_W_STEP[1] - 0.18), 0.045, 0.045, GALV, ends=True)
    for i in range(11):
        yr = Y_ROOF1 + 0.30 + i * 0.32
        beam(MAT_TRIM, T_METAL, (391.2, yr, P_W_STEP[1] - 0.18), (391.68, yr, P_W_STEP[1] - 0.18), 0.028, 0.028, GALV)
    # Safety cage hoops around upper half of ladder
    for yh in (Y_ROOF1 + 1.80, Y_ROOF1 + 2.55, Y_ROOF1 + 3.30):
        pts_h = [(391.44 + 0.38 * math.cos(t), yh, P_W_STEP[1] - 0.18 - 0.42 * math.sin(t)) for t in [math.pi * k / 6.0 for k in range(7)]]
        for a, b in zip(pts_h, pts_h[1:]):
            cyl(MAT_TRIM, T_METAL, a, b, 0.018, 0.018, 5, GALV, cap=False)


# =============================================================================
# 9. SITE, DEM-DRAPED SIDEWALKS, BIKE RACKS, PLANTERS & STREET LIFE
# =============================================================================
def _drape(reg, pts, lift, col=WHITE):
    f = lift if callable(lift) else (lambda x, z: lift)
    p3 = [(x, dem(x, z) + f(x, z), z) for x, z in pts]
    reg_quad(MAT_SITE, reg, p3, col=col, out=UP)


def _curb_face(line, lift, col=WHITE):
    """Vertical curb face running under sidewalk edge (street on left of travel)."""
    f = lift if callable(lift) else (lambda x, z: lift)
    for (ax, az), (bx, bz) in zip(line, line[1:]):
        d = vunit((bx - ax, 0.0, bz - az))
        out = (d[2], 0.0, -d[0])
        ya = dem(ax, az) + f(ax, az)
        yb = dem(bx, bz) + f(bx, bz)
        reg_quad(MAT_SITE, G_CONC, [(ax, ya - 0.45, az), (bx, yb - 0.45, bz), (bx, yb, bz), (ax, ya, az)], tint(col, 0.86), out=out)


def _bike_rack(x, z, yaw=0.0):
    """Portland black-steel inverted-U staple bike rack bolted to Belmont sidewalk."""
    y = dem(x, z) + WALK_LIFT
    R = rot_y(yaw)
    c = v3(x, y, z)
    pts = [vadd(c, mat_vec(R, q)) for q in (
        (-0.36, -0.04, 0.0), (-0.36, 0.60, 0.0), (-0.30, 0.74, 0.0), (-0.18, 0.82, 0.0),
        (0.18, 0.82, 0.0), (0.30, 0.74, 0.0), (0.36, 0.60, 0.0), (0.36, -0.04, 0.0),
    )]
    for a, b in zip(pts, pts[1:]):
        cyl(MAT_TRIM, T_CHARCOAL, a, b, 0.028, 0.028, 6, CHARCOAL, cap=False)
    for sx in (-0.36, 0.36):
        cyl(MAT_TRIM, T_CHARCOAL, vadd(c, mat_vec(R, (sx, 0.0, 0.0))), vadd(c, mat_vec(R, (sx, 0.035, 0.0))), 0.078, 0.078, 6, JET)
    mark("PROP", (x, y + 0.42, z), R, (0.80, 0.84, 0.12))


def _planter_box(x, z, yaw=0.0, length=1.35, width=0.58):
    """Cedar-slat & dark-steel sidewalk planter with lush 3D PNW evergreen ferns & shrubs."""
    y = dem(x, z) + WALK_LIFT
    R = rot_y(yaw)
    c = v3(x, y, z)
    h = 0.62
    box(MAT_TRIM, T_WOOD, vadd(c, (0.0, h * 0.5, 0.0)), (length, h, width), WOOD_CEDAR, R=R, skip="b")
    box(MAT_TRIM, T_CHARCOAL, vadd(c, (0.0, h + 0.025, 0.0)), (length + 0.05, 0.05, width + 0.05), CHARCOAL, R=R)
    box(MAT_TRIM, T_CHARCOAL, vadd(c, (0.0, 0.04, 0.0)), (length + 0.04, 0.08, width + 0.04), CHARCOAL, R=R, skip="b")
    # Soil bed + multi-tier 3D layered PNW sword ferns & boxwood foliage
    box(MAT_TRIM, T_PAINT, vadd(c, (0.0, h - 0.02, 0.0)), (length - 0.10, 0.04, width - 0.10), srgb(58, 44, 34), R=R, skip="b")
    for ox in (-length * 0.30, 0.0, length * 0.30):
        base = vadd(c, mat_vec(R, (ox, h, 0.0)))
        for tier, (cnt, r_m, r_t, h_m, h_t, w_f) in enumerate(((7, 0.22, 0.44, 0.24, 0.16, 0.095), (4, 0.14, 0.26, 0.38, 0.44, 0.075))):
            for k in range(cnt):
                ang = k * (2.0 * math.pi / cnt) + ox * 1.3 + tier * 0.55
                dx, dz = math.cos(ang), math.sin(ang)
                tx, tz = -dz * w_f, dx * w_f
                p0 = base
                p1 = vadd(base, (dx * r_m + tx, h_m + 0.04 * (k % 3), dz * r_m + tz))
                p2 = vadd(base, (dx * r_t, h_t + 0.05 * ((k + 1) % 3), dz * r_t))
                p3 = vadd(base, (dx * r_m - tx, h_m + 0.04 * (k % 3), dz * r_m - tz))
                col_f = FERN_GRN if (k + tier) % 2 == 0 else SHRUB_GRN
                reg_quad(MAT_TRIM, T_FOLIAGE, [p0, p1, p2, p3], col_f, out=UP)
                reg_quad(MAT_TRIM, T_FOLIAGE, [p0, p3, p2, p1], tint(col_f, 0.85), out=vmul(UP, -1.0))
    mark("PROP", (x, y + 0.45, z), R, (length, 0.90, width))


def _sidewalk_bench(x, z, yaw=0.0):
    """Cedar-slat & cast-iron sidewalk bench on SE Belmont St."""
    y = dem(x, z) + WALK_LIFT
    R = rot_y(yaw)
    c = v3(x, y, z)
    q = lambda lx, ly, lz: vadd(c, mat_vec(R, (lx, ly, lz)))
    for i in range(4):
        box(MAT_TRIM, T_WOOD, q(0.0, 0.44, -0.18 + i * 0.12), (1.72, 0.04, 0.095), WOOD_CEDAR, R=R)
    for i in range(3):
        box(MAT_TRIM, T_WOOD, q(0.0, 0.62 + i * 0.12, 0.24 + i * 0.02), (1.72, 0.09, 0.038), WOOD_CEDAR, R=R)
    for sx in (-0.72, 0.0, 0.72):
        box(MAT_TRIM, T_CHARCOAL, q(sx, 0.22, -0.16), (0.06, 0.44, 0.06), JET, R=R, skip="b")
        box(MAT_TRIM, T_CHARCOAL, q(sx, 0.46, 0.22), (0.06, 0.92, 0.06), JET, R=R, skip="b")
        box(MAT_TRIM, T_CHARCOAL, q(sx, 0.42, 0.03), (0.06, 0.06, 0.46), JET, R=R)
    mark("PROP", (x, y + 0.46, z), R, (1.76, 0.92, 0.56))


def build_site():
    global CURRENT_OBJ
    CURRENT_OBJ = "MM_Site"
    conc_c = srgb(228, 224, 216)

    # --- 1. SE Belmont St North Sidewalk (Z = -653.42 .. -649.94) ---
    xs = [X_LOT_W, 383.5, 387.14, 392.2, 397.4, 402.46, 404.60]
    for a, b in zip(xs, xs[1:]):
        _drape(G_CONC, [(a, Z_CURB_N), (b, Z_CURB_N), (b, -649.92), (a, -649.92)], WALK_LIFT, conc_c)
    _curb_face([(x, Z_CURB_N) for x in reversed(xs)], WALK_LIFT, conc_c)

    # --- 2. NE Corner Curved Curb Fan (Belmont & SE 44th Ave, clean 3-vert triangles) ---
    cx, cz, rad = 404.60, -651.54, 1.88
    arc = [(cx + rad * math.sin(t), cz - rad * math.cos(t)) for t in [math.pi * 0.5 * i / 8.0 for i in range(9)]]
    piv = (402.42, -649.92)
    for a, b in zip(arc, arc[1:]):
        pts_tri = [(x, dem(x, z) + WALK_LIFT, z) for x, z in (piv, b, a)]
        if vdot(_poly_normal(pts_tri), UP) < 0.0:
            pts_tri.reverse()
        emit(MAT_SITE, pts_tri, [G_CONC.uv(0.2, 0.2), G_CONC.uv(0.6, 0.2), G_CONC.uv(0.4, 0.6)], conc_c)
    _curb_face(list(reversed(arc)), WALK_LIFT, conc_c)

    # --- 3. SE 44th Ave East Sidewalk (X = 402.3 .. 406.48, widening at south 2-story inset) ---
    zs = [-651.54, -644.0, -636.0, -628.0, -621.98, -616.5, -612.42]
    for a, b in zip(zs, zs[1:]):
        xi = 399.58 if a >= -621.99 else 402.30
        _drape(G_CONC, [(xi, a), (X_CURB_E, a), (X_CURB_E, b), (xi, b)], WALK_LIFT, conc_c)
    _curb_face([(X_CURB_E, z) for z in reversed(zs)], WALK_LIFT, conc_c)

    # Yellow ADA truncated-dome warning pads at NE Belmont & 44th corner ramps
    for ax, az, yaw in ((404.45, -652.80, 0.0), (405.85, -651.40, math.pi * 0.5)):
        R = rot_y(yaw)
        pts = [vadd((ax, 0.0, az), mat_vec(R, (px, 0.0, pz))) for px, pz in ((-0.58, -0.30), (0.58, -0.30), (0.58, 0.30), (-0.58, 0.30))]
        reg_quad(MAT_SITE, G_ADA, [(p[0], dem(p[0], p[2]) + WALK_LIFT + 0.012, p[2]) for p in pts], WHITE, fit=True, out=UP)

    # --- 4. West Side Asphalt Parking Apron (X = 378.8 .. 387.1, Z = -649.95 .. -612.45) ---
    p_zs = [-649.95, -640.5, -631.0, -621.5, Z_LOT_S]
    for a, b in zip(p_zs, p_zs[1:]):
        _drape(G_ASPH, [(X_LOT_W, a), (387.15, a), (387.15, b), (X_LOT_W, b)], LOT_LIFT, WHITE)
    _curb_face([(X_LOT_W, z) for z in p_zs], LOT_LIFT, conc_c)
    # Painted parking stall stripes & concrete wheel stops facing the west cinema mural
    for i in range(9):
        sz = -646.2 + i * 3.10
        y_st = dem(384.0, sz) + LOT_LIFT + 0.014
        reg_quad(MAT_TRIM, T_PAINT, [(381.4, y_st, sz - 0.05), (386.6, y_st, sz - 0.05), (386.6, y_st, sz + 0.05), (381.4, y_st, sz + 0.05)], CREAM, out=UP)
        if i < 8:
            wz = sz + 1.55
            box(MAT_SITE, G_CONC, (386.15, dem(386.15, wz) + LOT_LIFT + 0.06, wz), (0.16, 0.12, 1.75), conc_c, skip="b")
    # MOVIE MADNESS PARKING steel pole sign at NW lot entry
    sx, sz = 386.45, -650.65
    sy = dem(sx, sz) + WALK_LIFT
    cyl(MAT_TRIM, T_METAL, (sx, sy - 0.04, sz), (sx, sy + 2.35, sz), 0.032, 0.032, 6, GALV)
    box(MAT_TRIM, T_CHARCOAL, (sx, sy + 2.02, sz), (0.58, 0.44, 0.03), CHARCOAL)
    reg_quad(MAT_SIGN, S_PARKING, [(sx + 0.28, sy + 1.81, sz - 0.02), (sx - 0.28, sy + 1.81, sz - 0.02), (sx - 0.28, sy + 2.23, sz - 0.02), (sx + 0.28, sy + 2.23, sz - 0.02)], WHITE, fit=True, out=(0, 0, -1))
    mark("BOLLARD", (sx, sy, sz), None, (0.08, 2.35, 0.08))

    # --- 5. Sidewalk Life: Bike Racks, Planters, Bench, 24-HR Video Drop-Box, Zine Boxes & Bollards ---
    for bx in (400.2, 401.35, 402.5, 403.65):
        _bike_rack(bx, -652.55, yaw=math.pi * 0.5)
    for bz in (-644.6, -643.3):
        _bike_rack(405.55, bz, yaw=0.0)
    for px, pz, pyaw in (
        (398.2, -650.65, 0.0), (391.4, -650.65, 0.0), (387.9, -650.65, 0.0),
        (403.25, -647.8, math.pi * 0.5), (403.25, -643.8, math.pi * 0.5), (403.25, -638.4, math.pi * 0.5),
    ):
        _planter_box(px, pz, yaw=pyaw)
    _sidewalk_bench(389.8, -652.52, yaw=math.pi)

    # Classic Red "24 HR VIDEO RETURN" Drop-Box right beside the Belmont entry vestibule!
    dx, dz = 396.65, -650.52
    dy = dem(dx, dz) + WALK_LIFT
    box(MAT_TRIM, T_CRIMSON, (dx, dy + 0.56, dz), (0.56, 1.12, 0.52), DROP_RED, skip="b")
    box(MAT_TRIM, T_CHARCOAL, (dx, dy + 1.16, dz), (0.62, 0.10, 0.58), JET)
    box(MAT_TRIM, T_METAL, (dx, dy + 0.88, dz - 0.265), (0.38, 0.08, 0.04), ALU)
    reg_quad(MAT_SIGN, S_RETURN, [(dx + 0.24, dy + 0.34, dz - 0.266), (dx - 0.24, dy + 0.34, dz - 0.266), (dx - 0.24, dy + 0.76, dz - 0.266), (dx + 0.24, dy + 0.76, dz - 0.266)], WHITE, fit=True, out=(0, 0, -1))
    mark("PROP", (dx, dy + 0.58, dz), None, (0.58, 1.18, 0.54))

    # 2 Indie-Film Zine / Newspaper Boxes near the Belmont curb
    for i, (nx, col_n) in enumerate(((393.0, srgb(32, 86, 152)), (392.48, srgb(218, 166, 38)))):
        nz = -652.55
        ny = dem(nx, nz) + WALK_LIFT
        box(MAT_TRIM, T_PAINT, (nx, ny + 0.74, nz), (0.44, 0.62, 0.42), col_n, skip="b")
        box(MAT_TRIM, T_CHARCOAL, (nx, ny + 0.22, nz), (0.12, 0.44, 0.12), CHARCOAL, skip="bt")
        reg_quad(MAT_SIGN, S_ZINE, [(nx + 0.18, ny + 0.58, nz - 0.215), (nx - 0.18, ny + 0.58, nz - 0.215), (nx - 0.18, ny + 0.98, nz - 0.215), (nx + 0.18, ny + 0.98, nz - 0.215)], WHITE, fit=True, out=(0, 0, -1))
        mark("PROP", (nx, ny + 0.52, nz), None, (0.44, 1.05, 0.42))

    # 3 Steel corner safety bollards at Belmont & SE 44th
    for bx, bz in ((405.15, -652.75), (405.85, -652.05), (387.10, -652.75)):
        by = dem(bx, bz) + WALK_LIFT
        cyl(MAT_TRIM, T_CHARCOAL, (bx, by - 0.04, bz), (bx, by + 0.96, bz), 0.075, 0.075, 8, CHARCOAL)
        cyl(MAT_TRIM, T_PAINT, (bx, by + 0.76, bz), (bx, by + 0.86, bz), 0.079, 0.079, 8, SAFETY_YEL, cap=False)
        mark("BOLLARD", (bx, by, bz), None, (0.16, 0.98, 0.16))


# =============================================================================
# 10. JOLT COLLISION MARKERS (MovieMadness_Markers)
# =============================================================================
def build_colliders():
    lo = BASE_Y + 0.40
    # Solid exterior wall colliders (leaving Belmont double doorway passable up to recessed doors)
    mark_wall(W_N, 0.0, 6.35, lo, Y_CROWN, -0.30, 0.14)
    mark_wall(W_N, 8.97, W_N.L, lo, Y_CROWN, -0.30, 0.14)
    mark_wall(W_N, 6.35, 8.97, lo, Y_HEAD, -1.30, -1.05)            # recessed glazed door plane
    mark_wall(W_N, 3.40, 11.92, Y_HEAD, Y_CROWN, -0.30, 1.28)       # marquee canopy overhead volume
    mark_wall(W_E1, 0.0, W_E1.L, lo, Y_PARA1, -0.30, 0.14)
    mark_wall(W_STEP, 0.0, W_STEP.L, lo, Y_PARA1, -0.30, 0.10)
    mark_wall(W_E2, 0.0, W_E2.L, lo, Y_PARA2, -0.30, 0.10)
    mark_wall(W_S, 0.0, W_S.L, lo, Y_PARA2, -0.30, 0.10)
    u_split = vlen(vsub(v3(P_W_STEP[0], 0.0, P_W_STEP[1]), v3(P_NW[0], 0.0, P_NW[1])))
    mark_wall(W_W, 0.0, u_split, lo, Y_PARA1, -0.30, 0.10)
    mark_wall(W_W, u_split, W_W.L, lo, Y_PARA2, -0.30, 0.10)

    # Walkable interior floor + both flat roof decks
    mark("FLOOR", (394.8, FLOOR_Y - 0.15, -636.0), None, (15.0, 0.30, 27.5))
    mark("FLOOR", (394.8, Y_ROOF1 - 0.15, -636.0), None, (15.0, 0.30, 27.5))
    mark("FLOOR", (393.3, Y_ROOF2 - 0.15, -617.2), None, (12.4, 0.30, 9.4))

    def _floor_slab(x0, x1, z0, z1, lift):
        xm, zm = (x0 + x1) * 0.5, (z0 + z1) * 0.5
        h = lambda x, z: dem(x, z) + lift
        ex = (x1 - x0, h(x1, zm) - h(x0, zm), 0.0)
        ez = (0.0, h(xm, z1) - h(xm, z0), z1 - z0)
        up = vunit(vcross(ez, ex))
        ux = vunit(ex)
        uz = vcross(ux, up)
        mark("FLOOR", vsub((xm, h(xm, zm), zm), vmul(up, 0.15)), basis_from_cols(ux, up, uz), (vlen(ex), 0.30, vlen(ez)))

    _floor_slab(X_LOT_W, 405.8, Z_CURB_N, -649.92, WALK_LIFT)
    _floor_slab(402.3, X_CURB_E, -651.5, -612.4, WALK_LIFT)
    _floor_slab(X_LOT_W, 387.15, -649.95, Z_LOT_S, LOT_LIFT)


# =============================================================================
# 11. DEGENERATE / DUPLICATE FACE FILTERING (BLENDER 5.3 SIGSEGV GUARD)
# =============================================================================
def sanitize_bucket(b):
    """Filter degenerate (zero-area / repeated verts / zero-length edges) and duplicate faces BEFORE from_pydata."""
    clean_f, clean_s = [], []
    seen = set()
    v = b.v
    for f, sm in zip(b.f, b.s):
        if len(f) < 3 or len(set(f)) != len(f):
            continue
        pts = [v[i] for i in f]
        if any(vlen(vsub(pts[i], pts[(i + 1) % len(pts)])) < 1e-5 for i in range(len(pts))):
            continue
        # Reject near-zero-area polygons (prevents Blender 5.3 C++ tangent/normal SIGSEGV)
        area2 = vlen(_poly_normal(pts))
        if area2 < 1e-7:
            continue
        key = frozenset(f)
        if key in seen:
            continue
        seen.add(key)
        clean_f.append(f)
        clean_s.append(sm)
    removed = len(b.f) - len(clean_f)
    b.f, b.s = clean_f, clean_s
    return removed


def sanitize_all():
    total_removed = 0
    for b in BUCKETS.values():
        total_removed += sanitize_bucket(b)
    return total_removed


# =============================================================================
# 12. PURE-NUMPY 2048x2048 PBR TEXTURE ENGINE (NO PIL)
# =============================================================================
def _write_png(path, arr):
    a = (np.clip(arr, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)
    h, w, c = a.shape
    raw = np.zeros((h, w * c + 1), np.uint8)
    raw[:, 1:] = a.reshape(h, -1)
    raw[1:, 1:] = (a[1:].astype(np.int16) - a[:-1].astype(np.int16)).reshape(h - 1, -1) & 0xFF
    raw[1:, 0] = 2

    def _chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    ihdr = struct.pack(">IIBBBBB", w, h, 8, {3: 2, 4: 6}[c], 0, 0, 0)
    Path(path).write_bytes(b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", zlib.compress(raw.tobytes(), 6)) + _chunk(b"IEND", b""))


def _noise(h, w, hm, wm, beta=1.0, lo=0.0, hi=1e9, seed=0):
    g = np.random.default_rng(seed)
    fy = np.fft.fftfreq(h)[:, None] * (h / hm)
    fx = np.fft.rfftfreq(w)[None, :] * (w / wm)
    f = np.hypot(fy, fx)
    amp = np.where((f >= max(lo, 1e-6)) & (f <= hi), 1.0 / np.maximum(f, 1e-3) ** beta, 0.0)
    a = np.fft.irfft2(amp * np.exp(2j * np.pi * g.random(f.shape)), (h, w))
    return np.clip((a - a.mean()) / (a.std() + 1e-12) * 0.18 + 0.5, 0.0, 1.0)


def _blur(a, r):
    fy = np.fft.fftfreq(a.shape[0])[:, None]
    fx = np.fft.rfftfreq(a.shape[1])[None, :]
    return np.fft.irfft2(np.fft.rfft2(a) * np.exp(-2.0 * (math.pi * r) ** 2 * (fx ** 2 + fy ** 2)), a.shape)


def _normal_from(h, strength=2.4):
    def _r(dy, dx):
        return np.roll(np.roll(h, dy, 0), dx, 1)
    dx = (_r(-1, -1) + 2 * _r(0, -1) + _r(1, -1) - _r(-1, 1) - 2 * _r(0, 1) - _r(1, 1)) / 8.0 * strength
    dy = (_r(-1, -1) + 2 * _r(-1, 0) + _r(-1, 1) - _r(1, -1) - 2 * _r(1, 0) - _r(1, 1)) / 8.0 * strength
    n = np.dstack([-dx, dy, np.ones_like(h)])
    return n / np.linalg.norm(n, axis=2, keepdims=True) * 0.5 + 0.5


def _dilate(m, r):
    out = m.copy()
    for k in range(16):
        t = 2.0 * math.pi * k / 16.0
        out = np.maximum(out, np.roll(np.roll(m, round(r * math.sin(t)), 0), round(r * math.cos(t)), 1))
    return out


class TTFont:
    """Minimal pure-Python TrueType outline reader for crisp antialiased 2048px signage."""
    def __init__(self, names):
        for name in names:
            for root in ("/System/Library/Fonts/Supplemental", "/System/Library/Fonts", "/usr/share/fonts/truetype/dejavu"):
                p = Path(root) / name
                if p.exists():
                    self.b = p.read_bytes()
                    break
            else:
                continue
            break
        else:
            raise FileNotFoundError(f"None of {names} found")
        b = self.b
        nt = struct.unpack(">H", b[4:6])[0]
        self.t = {b[12 + 16 * i:16 + 16 * i].decode("latin1"): struct.unpack(">I", b[20 + 16 * i:24 + 16 * i])[0] for i in range(nt)}
        self.em = self._u("H", self.t["head"] + 18)
        self.long = self._u("h", self.t["head"] + 50)
        self.nh = self._u("H", self.t["hhea"] + 34)
        c = self.t["cmap"]
        self.cmap = {}
        for i in range(self._u("H", c + 2)):
            q = c + self._u("I", c + 8 + 8 * i)
            if self._u("H", q) == 4:
                n = self._u("H", q + 6) // 2
                def _arr(k):
                    off = q + 14 + 2 * n * k + (2 if k else 0)
                    return struct.unpack(f">{n}H", b[off:off + 2 * n])
                for k, (e, st, dl, ro) in enumerate(zip(_arr(0), _arr(1), _arr(2), _arr(3))):
                    for ch in range(st, min(e, 0x2200) + 1):
                        g = (ch + dl) & 65535 if ro == 0 else self._u("H", q + 16 + 6 * n + 2 * k + ro + 2 * (ch - st))
                        self.cmap.setdefault(ch, g if ro == 0 or g == 0 else (g + dl) & 65535)

    def _u(self, f, o):
        return struct.unpack_from(">" + f, self.b, o)[0]

    def _adv(self, g):
        return self._u("H", self.t["hmtx"] + 4 * min(g, self.nh - 1))

    def _glyph(self, g):
        l = self.t["loca"]
        a, b = (self._u("I", l + 4 * g), self._u("I", l + 4 * g + 4)) if self.long else (2 * self._u("H", l + 2 * g), 2 * self._u("H", l + 2 * g + 2))
        if a == b:
            return []
        p = self.t["glyf"] + a
        n = self._u("h", p)
        p += 10
        out = []
        if n < 0:
            while True:
                fl, gi = self._u("H", p), self._u("H", p + 2)
                p += 4
                if fl & 1:
                    dx, dy = self._u("h", p), self._u("h", p + 2)
                    p += 4
                else:
                    dx, dy = self._u("b", p), self._u("b", p + 1)
                    p += 2
                m = [1.0, 0.0, 0.0, 1.0]
                if fl & 8:
                    m[0] = m[3] = self._u("h", p) / 16384.0
                    p += 2
                elif fl & 64:
                    m[0], m[3] = self._u("h", p) / 16384.0, self._u("h", p + 2) / 16384.0
                    p += 4
                elif fl & 128:
                    m = [self._u("h", p + 2 * k) / 16384.0 for k in range(4)]
                    p += 8
                out += [[(x * m[0] + y * m[2] + dx, x * m[1] + y * m[3] + dy, c) for x, y, c in k] for k in self._glyph(gi)]
                if not fl & 32:
                    return out
        ends = [self._u("H", p + 2 * i) for i in range(n)]
        p += 2 * n
        p += 2 + self._u("H", p)
        fl = []
        while len(fl) <= ends[-1]:
            f = self.b[p]
            p += 1
            fl.append(f)
            if f & 8:
                fl += [f] * self.b[p]
                p += 1
        ax = []
        for sh, same in ((2, 16), (4, 32)):
            v, c = 0, []
            for f in fl:
                if f & sh:
                    v += self.b[p] if f & same else -self.b[p]
                    p += 1
                elif not f & same:
                    v += self._u("h", p)
                    p += 2
                c.append(v)
            ax.append(c)
        i = 0
        for e in ends:
            out.append([(ax[0][k], ax[1][k], fl[k] & 1) for k in range(i, e + 1)])
            i = e + 1
        return out

    def outline(self, text, track=0.0):
        pen, out = 0.0, []
        for ch in text:
            g = self.cmap.get(ord(ch), 0)
            for c in self._glyph(g):
                q = []
                for (x0, y0, a), (x1, y1, b) in zip(c, c[1:] + c[:1]):
                    q.append((x0, y0, a))
                    if not a and not b:
                        q.append(((x0 + x1) * 0.5, (y0 + y1) * 0.5, 1))
                k = next((j for j, t in enumerate(q) if t[2]), 0)
                q = q[k:] + q[:k]
                q.append(q[0])
                P, j = [], 0
                while j < len(q) - 1:
                    a = np.array(q[j][:2], float)
                    if q[j + 1][2]:
                        b = np.array(q[j + 1][:2], float)
                        P += [a + (b - a) * t for t in np.linspace(0, 1, 7)[:-1]]
                        j += 1
                    else:
                        m, b = np.array(q[j + 1][:2], float), np.array(q[j + 2][:2], float)
                        P += [a * (1 - t) ** 2 + 2 * m * t * (1 - t) + b * t * t for t in np.linspace(0, 1, 7)[:-1]]
                        j += 2
                if P:
                    out.append(np.array(P) / self.em + (pen, 0.0))
            pen += self._adv(g) / self.em + track
        return out


_FONTS = {}


def _font(key):
    if key not in _FONTS:
        spec = {
            "impact": ["Impact.ttf", "Arial Black.ttf", "DejaVuSans-Bold.ttf"],
            "black": ["Arial Black.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf"],
            "bold": ["Arial Bold.ttf", "DejaVuSans-Bold.ttf"],
            "round": ["Arial Rounded Bold.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf"],
            "serif": ["Georgia Bold.ttf", "DejaVuSerif-Bold.ttf"],
            "script": ["Brush Script.ttf", "Georgia Bold Italic.ttf", "DejaVuSerif-Bold.ttf"],
        }
        _FONTS[key] = TTFont(spec[key])
    return _FONTS[key]


def _fill_polys(shape, polys, ss=3):
    H, W = shape
    m = np.zeros((H * ss, W * ss + 1), np.int32)
    for p in polys:
        p = np.asarray(p, float) * ss
        q = np.roll(p, -1, 0)
        for (x0, y0), (x1, y1) in zip(p, q):
            if y0 == y1:
                continue
            s = 1 if y1 > y0 else -1
            if s < 0:
                x0, y0, x1, y1 = x1, y1, x0, y0
            a = max(0, math.ceil(y0 - 0.5))
            b = min(H * ss, math.ceil(y1 - 0.5))
            if b > a:
                r = np.arange(a, b)
                x = np.clip(np.ceil(x0 + (r + 0.5 - y0) * (x1 - x0) / (y1 - y0) - 0.5), 0, W * ss).astype(int)
                np.add.at(m, (r, x), s)
    return (np.cumsum(m, 1)[:, :-1] != 0).reshape(H, ss, W, ss).mean((1, 3))


class Canvas:
    """Pure-NumPy 2048x2048 PBR sheet builder (albedo, emission, height, roughness, metallic)."""
    def __init__(self, fill_rgb=(0.5, 0.5, 0.5), rough=0.65):
        self.a = np.empty((TEX, TEX, 3), float)
        self.a[:] = fill_rgb
        self.e = np.zeros((TEX, TEX, 3), float)
        self.h = np.full((TEX, TEX), 0.5, float)
        self.r = np.full((TEX, TEX), rough, float)
        self.m = np.zeros((TEX, TEX), float)
        self.ao = np.ones((TEX, TEX), float)
        self.use(Reg(0, 0, TEX, TEX))

    def use(self, reg):
        sl = reg.sl()
        self.A, self.E, self.H, self.R, self.M, self.AO = self.a[sl], self.e[sl], self.h[sl], self.r[sl], self.m[sl], self.ao[sl]
        self.w, self.ht = reg.w, reg.h
        return self

    def rect(self, x, y, w, h, col, em=0.0, z=None, rough=None):
        x0, y0 = max(0, int(x)), max(0, int(y))
        x1, y1 = min(self.w, int(x + w)), min(self.ht, int(y + h))
        if x1 <= x0 or y1 <= y0:
            return
        sl = (slice(y0, y1), slice(x0, x1))
        c = np.array(col, float) / 255.0
        self.A[sl] = c
        self.E[sl] = c * em if np.isscalar(em) else np.array(em, float) / 255.0
        if z is not None:
            self.H[sl] = z
        if rough is not None:
            self.R[sl] = rough

    def paint(self, mask, col, em=0.0, z=None):
        c = np.array(col, float) / 255.0
        m = np.clip(mask, 0.0, 1.0)[..., None]
        self.A[:] = self.A * (1.0 - m) + c * m
        ec = c * em if np.isscalar(em) else np.array(em, float) / 255.0
        self.E[:] = self.E * (1.0 - m) + ec * m
        if z is not None:
            self.H[:] = self.H * (1.0 - m[..., 0]) + z * m[..., 0]

    def line(self, x0, y0, x1, y1, w, col, em=0.0):
        a = int(max(0, min(x0, x1) - w - 2))
        b = int(max(0, min(y0, y1) - w - 2))
        c = int(min(self.w, max(x0, x1) + w + 3))
        d = int(min(self.ht, max(y0, y1) + w + 3))
        if c <= a or d <= b:
            return
        sl = (slice(b, d), slice(a, c))
        yy, xx = np.mgrid[b:d, a:c] + 0.5
        L2 = max((x1 - x0) ** 2 + (y1 - y0) ** 2, 1e-6)
        t = np.clip(((xx - x0) * (x1 - x0) + (yy - y0) * (y1 - y0)) / L2, 0.0, 1.0)
        m = np.clip(w * 0.5 + 0.5 - np.hypot(xx - x0 - t * (x1 - x0), yy - y0 - t * (y1 - y0)), 0.0, 1.0)[..., None]
        cc = np.array(col, float) / 255.0
        self.A[sl] = self.A[sl] * (1.0 - m) + cc * m
        self.E[sl] = self.E[sl] * (1.0 - m) + cc * em * m

    def disc(self, cx, cy, rx, ry=None):
        yy, xx = np.mgrid[0:self.ht, 0:self.w] + 0.5
        ry = ry or rx
        d = np.hypot((xx - cx) / max(rx, 1e-4), (yy - cy) / max(ry, 1e-4))
        return np.clip((1.0 - d) * min(rx, ry) + 0.5, 0.0, 1.0)

    def text(self, font_key, body, x, y, w, h, track=0.0, fit=True):
        P = _font(font_key).outline(body, track=track)
        if not P:
            return np.zeros((self.ht, self.w), float)
        all_p = np.concatenate(P)
        lo, hi = all_p.min(0), all_p.max(0)
        sz = np.maximum(hi - lo, 1e-6)
        if fit:
            k = min(w / sz[0], h / sz[1])
            x = x + (w - sz[0] * k) * 0.5
            y = y + (h - sz[1] * k) * 0.5
            w, h = sz[0] * k, sz[1] * k
        Q = [np.c_[x + ((p[:, 0] - lo[0]) / sz[0]) * w, y + (1.0 - (p[:, 1] - lo[1]) / sz[1]) * h] for p in P]
        return _fill_polys((self.ht, self.w), Q, ss=3)

    def neon(self, mask, col, r=3.0, core=0.72, solid=True):
        pad = 20
        b = _blur(np.pad(mask, pad), 1.2 if solid else r)[pad:-pad, pad:-pad]
        tube = np.clip(b * 1.25, 0.0, 1.0) if solid else np.clip(1.25 - np.abs(b - 0.5) * 4.2, 0.0, 1.0) ** 1.3
        halo = np.clip(_blur(np.pad(tube, pad), 7.0)[pad:-pad, pad:-pad], 0.0, 1.0)
        c = np.array(col, float) / 255.0
        k = core * (0.34 if solid else 0.55)
        light = np.clip(halo[..., None] * c * 0.85 + tube[..., None] * (c * (1.0 - k) + k), 0.0, 1.0)
        self.E[:] = np.clip(self.E + light, 0.0, 1.0)
        self.A[:] = np.clip(self.A * (1.0 - tube[..., None]) + tube[..., None] * (c * 0.65 + 0.35) + halo[..., None] * c * 0.18, 0.0, 1.0)
        self.H[:] = np.maximum(self.H, 0.5 + 0.38 * tube)

    def export(self, norm_strength=2.2, include_emission=False):
        orm = np.dstack([np.clip(self.ao, 0.2, 1.0), np.clip(self.r, 0.05, 1.0), np.clip(self.m, 0.0, 1.0)])
        out = (np.clip(self.a, 0.004, 1.0), _normal_from(self.h, norm_strength), orm)
        return out + (np.clip(self.e, 0.0, 1.0),) if include_emission else out


def _tex_cmu():
    """2048x2048 painted architectural CMU concrete block (matches 44th photo)."""
    c = Canvas((0.68, 0.70, 0.72), rough=0.84)
    y, x = np.mgrid[0:TEX, 0:TEX] + 0.5
    rows, cols = 12, 6
    r = (y / TEX * rows).astype(int)
    xs = (x / TEX * cols + (r % 2) * 0.5) % cols
    ci = xs.astype(int)
    ex = np.minimum(xs - ci, ci + 1 - xs) * (TEX / cols)
    fy = y / TEX * rows - r
    ey = np.minimum(fy, 1.0 - fy) * (TEX / rows)
    joint = np.clip(1.0 - (np.minimum(ex, ey) - 5.0) / 4.0, 0.0, 1.0)
    fine = _noise(TEX, TEX, 2.4, 2.4, 0.45, 20.0, seed=11)
    mid = _noise(TEX, TEX, 2.4, 2.4, 1.2, 0.5, seed=12)
    streak = _noise(TEX, TEX, 2.4, 2.4, 1.1, 0.8, 18.0, seed=13)
    blk_var = np.random.default_rng(14).uniform(0.95, 1.05, (rows, cols))[r, ci]
    base = np.array([0.88, 0.90, 0.92]) * (blk_var * (0.90 + 0.14 * mid + 0.08 * (fine - 0.5)))[..., None]
    base *= (1.0 - 0.12 * np.clip((streak - 0.58) * 3.0, 0.0, 1.0))[..., None]
    c.A[:] = base * (1.0 - 0.24 * joint[..., None])
    c.H[:] = np.clip(0.55 + 0.22 * fine + 0.12 * mid - 0.45 * joint, 0.0, 1.0)
    c.R[:] = np.clip(0.82 + 0.12 * joint + 0.08 * (mid - 0.5), 0.55, 0.98)
    c.AO[:] = 1.0 - 0.30 * joint
    return c.export(norm_strength=2.8, include_emission=False)


def _tex_trim():
    """2048x2048 multi-band storefront trim, crimson enamel, tile, wood boards, steel & foliage."""
    c = Canvas((0.85, 0.85, 0.85), rough=0.55)
    # Crimson & Charcoal satin enamel
    for reg, col, rough, met, sd in (
        (T_CRIMSON, (226, 224, 224), 0.38, 0.22, 21),
        (T_CHARCOAL, (224, 224, 228), 0.40, 0.35, 22),
        (T_PAINT, (242, 240, 236), 0.56, 0.0, 23),
        (T_METAL, (232, 234, 238), 0.30, 0.82, 24),
    ):
        c.use(reg)
        n = _noise(c.ht, c.w, reg.mh, reg.mw, 0.9, 2.0, seed=sd)
        c.A[:] = (np.array(col) / 255.0) * (0.90 + 0.16 * (n - 0.5))[..., None]
        c.H[:] = 0.5 + 0.12 * (n - 0.5)
        c.R[:] = rough + 0.08 * (n - 0.5)
        c.M[:] = met

    # Glazed dark-crimson & charcoal storefront bulkhead tile
    c.use(T_TILE)
    y, x = np.mgrid[0:c.ht, 0:c.w] + 0.5
    rows, cols = 6, 36
    r = (y / c.ht * rows).astype(int)
    xs = (x / c.w * cols + (r % 2) * 0.5) % cols
    ci = xs.astype(int)
    e = np.minimum(np.minimum(xs - ci, ci + 1 - xs) * (c.w / cols), np.minimum(y / c.ht * rows - r, 1.0 - (y / c.ht * rows - r)) * (c.ht / rows))
    grout = np.clip(1.0 - (e - 2.0) / 2.0, 0.0, 1.0)
    tv = np.random.default_rng(25).uniform(0.82, 1.15, (rows, cols))[r, ci]
    stripe_top = (r == 0)
    tile_col = np.where(stripe_top[..., None], np.array([0.52, 0.08, 0.10]), np.array([0.11, 0.10, 0.12])) * tv[..., None]
    c.A[:] = tile_col * (1.0 - grout[..., None]) + np.array([0.28, 0.27, 0.26]) * grout[..., None]
    c.H[:] = 0.72 - 0.55 * grout
    c.R[:] = 0.14 + 0.72 * grout
    c.AO[:] = 1.0 - 0.35 * grout

    # Vertical painted wood boards (SE 44th Ave utility door)
    c.use(T_BOARD)
    y, x = np.mgrid[0:c.ht, 0:c.w] + 0.5
    nb = 16
    p = (x / c.w * nb) % 1.0
    seam = np.clip(1.0 - np.minimum(p, 1.0 - p) * 28.0, 0.0, 1.0)
    gr = _noise(c.ht, c.w, 12.0, 0.4, 1.0, 0.5, seed=26)
    bv = np.random.default_rng(27).uniform(0.90, 1.08, nb)[(x / c.w * nb).astype(int) % nb]
    c.A[:] = np.array([0.86, 0.88, 0.90]) * (bv * (0.85 + 0.24 * gr) * (1.0 - 0.38 * seam))[..., None]
    c.H[:] = 0.62 + 0.18 * gr - 0.55 * seam
    c.R[:] = 0.72 + 0.16 * seam
    c.AO[:] = 1.0 - 0.40 * seam

    # Warm wood grain (planters, shelves, checkout counter)
    c.use(T_WOOD)
    gr = _noise(c.ht, c.w, 1.2, 16.0, 1.0, 0.5, seed=28)
    y, x = np.mgrid[0:c.ht, 0:c.w]
    slat = np.clip(1.0 - np.abs(((y / c.ht * 8) % 1.0) - 0.5) * 40.0, 0.0, 1.0)
    c.A[:] = np.array([0.88, 0.84, 0.78]) * ((0.76 + 0.36 * gr) * (1.0 - 0.30 * slat))[..., None]
    c.H[:] = 0.55 + 0.25 * gr - 0.40 * slat
    c.R[:] = 0.52 + 0.16 * gr

    # Industrial steel service door (44th 2-story wing + west rear)
    c.use(T_STEELDOOR)
    n = _noise(c.ht, c.w, 2.2, 1.1, 1.1, 1.0, seed=29)
    c.A[:] = np.array([0.84, 0.87, 0.90]) * (0.88 + 0.20 * (n - 0.5))[..., None]
    c.rect(0, 0, c.w, 18, (90, 96, 102), z=0.8)
    c.rect(0, 0, 18, c.ht, (90, 96, 102), z=0.8)
    c.rect(c.w - 18, 0, 18, c.ht, (90, 96, 102), z=0.8)
    c.rect(24, c.ht - 92, c.w - 48, 76, (166, 170, 176), z=0.7)
    c.R[:] = 0.48
    c.M[:] = 0.45

    # HVAC louvered intake grille
    c.use(T_LOUVER)
    y, x = np.mgrid[0:c.ht, 0:c.w] + 0.5
    lv = (y % 24.0) / 24.0
    k = 0.28 + 0.48 * lv - 0.34 * (lv > 0.82)
    c.A[:] = np.dstack([k, k * 1.01, k * 1.03])
    c.H[:] = lv * 0.9
    c.R[:] = 0.46
    c.M[:] = 0.55
    c.AO[:] = 0.55 + 0.45 * lv

    # PNW evergreen fern/shrub leaf texture
    c.use(T_FOLIAGE)
    y, x = np.mgrid[0:c.ht, 0:c.w]
    vein = np.exp(-((np.abs(y - c.ht * 0.5)) / 14.0) ** 2) + 0.4 * np.sin((x + np.abs(y - c.ht * 0.5) * 1.6) * 0.08) ** 2
    n = _noise(c.ht, c.w, 0.5, 1.0, 0.8, 4.0, seed=30)
    c.A[:] = np.array([0.82, 0.94, 0.82]) * (0.72 + 0.34 * n + 0.14 * np.clip(vein, 0, 1))[..., None]
    c.H[:] = 0.4 + 0.35 * np.clip(vein, 0, 1)
    c.R[:] = 0.68
    return c.export(norm_strength=2.6, include_emission=False)


def _tex_signage():
    """2048x2048 emissive cinema marquee, neon blade sign, 35mm film-strip, 4 movie posters & plaques."""
    c = Canvas((0.12, 0.12, 0.14), rough=0.34)

    # 1. Main Front Cinema Marquee ("MOVIE MADNESS / VIDEO & MORE / 90,000+ TITLES • FILM MUSEUM")
    c.use(S_MARQUEE)
    W, H = c.w, c.ht
    yy, xx = np.mgrid[0:H, 0:W]
    glow = 0.88 + 0.12 * np.cos((xx / W - 0.5) * 2.1) * np.cos((yy / H - 0.5) * 1.8)
    # Warm cream backlit cinema marquee face with deep crimson border & readerboard rails
    c.A[:] = np.array([0.97, 0.94, 0.86]) * glow[..., None]
    c.E[:] = c.A * np.array([0.82, 0.76, 0.62])
    c.rect(0, 0, W, 22, (168, 22, 28), em=0.25)
    c.rect(0, H - 22, W, 22, (168, 22, 28), em=0.25)
    c.rect(0, 0, 22, H, (168, 22, 28), em=0.25)
    c.rect(W - 22, 0, 22, H, (168, 22, 28), em=0.25)
    # Vibrant neon-red MOVIE MADNESS headline with dark cinema drop-shadow
    mm_m = c.text("impact", "MOVIE MADNESS", 60, 32, W - 120, 178, track=0.04, fit=True)
    c.paint(np.roll(np.roll(mm_m, 7, 0), 7, 1), (28, 12, 16), em=0.04)
    c.paint(_dilate(mm_m, 4), (42, 14, 18), em=0.08)
    c.paint(mm_m, (228, 24, 34), em=0.98)
    c.neon(mm_m, (255, 62, 54), r=2.4, core=0.45, solid=True)
    # Gold divider bar + readerboard tracks
    c.rect(52, 222, W - 104, 10, (216, 162, 46), em=0.75)
    for ry in (244, 312, 378):
        c.rect(52, ry, W - 104, 4, (74, 68, 62), em=0.05)
    sub1 = c.text("black", "VIDEO & MORE  •  PORTLAND'S FILM MUSEUM", 70, 252, W - 140, 52, track=0.03, fit=True)
    sub2 = c.text("bold", "OVER 90,000 RENTALS  •  OPEN DAILY", 110, 320, W - 220, 48, track=0.04, fit=True)
    c.paint(sub1, (22, 22, 28), em=0.08)
    c.paint(sub2, (176, 22, 30), em=0.65)
    c.R[:] = 0.24

    # 2. Angled Marquee Side Panel ("4320 SE BELMONT / EST. 1991")
    c.use(S_SIDE)
    W, H = c.w, c.ht
    c.rect(0, 0, W, H, (244, 236, 214), em=0.76)
    c.rect(0, 0, W, 22, (168, 22, 28), em=0.25)
    c.rect(0, H - 22, W, 22, (168, 22, 28), em=0.25)
    c.paint(c.text("impact", "4320", 30, 44, W - 60, 128, track=0.04, fit=True), (212, 24, 34), em=0.90)
    c.paint(c.text("black", "SE BELMONT", 28, 192, W - 56, 62, track=0.03, fit=True), (24, 24, 30), em=0.08)
    c.rect(36, 272, W - 72, 6, (216, 162, 46), em=0.7)
    c.paint(c.text("bold", "EST. 1991  •  PDX", 36, 300, W - 72, 54, track=0.04, fit=True), (176, 24, 32), em=0.65)
    c.R[:] = 0.26

    # 3. 35mm Cinema Film-Strip Frieze (dark celluloid + backlit sprockets & glowing film frames)
    c.use(S_FILMSTRIP)
    W, H = c.w, c.ht
    c.rect(0, 0, W, H, (16, 16, 20), em=0.02, z=0.45)
    # Perforated white/amber sprocket holes along top and bottom rails
    for sx in range(18, W - 18, 48):
        for sy in (14, H - 40):
            c.rect(sx, sy, 26, 26, (252, 228, 168), em=0.88, z=0.30)
    # 8 Illuminated 35mm cinema frames across the strip
    frame_cols = [(236, 148, 58), (192, 54, 64), (72, 146, 202), (240, 192, 74), (168, 72, 146), (82, 168, 128), (222, 88, 54), (108, 122, 196)]
    fw = (W - 64) // 8
    for i in range(8):
        fx = 32 + i * fw + 10
        fy = 52
        fww, fhh = fw - 20, H - 104
        fc = frame_cols[i]
        c.rect(fx, fy, fww, fhh, fc, em=0.72, z=0.55)
        # Cinematic silhouette inside each celluloid frame
        c.paint(c.disc(fx + fww * 0.5, fy + fhh * 0.52, fww * 0.26, fhh * 0.34), (24, 20, 26), em=0.05)
        c.paint(c.disc(fx + fww * 0.5, fy + fhh * 0.52, fww * 0.14, fhh * 0.18), (255, 232, 176), em=0.90)
        c.rect(fx, fy + fhh - 14, fww, 14, (20, 18, 24), em=0.02)

    # 4. Vertical NE Corner Neon Blade Sign ("M O V I E / M A D N E S S / VIDEO")
    c.use(S_BLADE)
    W, H = c.w, c.ht
    c.rect(0, 0, W, H, (20, 20, 26), em=0.04)
    c.rect(12, 12, W - 24, H - 24, (148, 20, 26), em=0.22)
    c.rect(24, 24, W - 48, H - 48, (18, 18, 24), em=0.04)
    # Top emblem reel + stacked vertical neon lettering
    c.paint(c.disc(W * 0.5, 96, 62), (232, 180, 56), em=0.85)
    c.paint(c.disc(W * 0.5, 96, 46), (22, 20, 26), em=0.05)
    for k in range(5):
        ang = k * (2.0 * math.pi / 5.0)
        c.paint(c.disc(W * 0.5 + 26 * math.cos(ang), 96 + 26 * math.sin(ang), 11), (255, 224, 140), em=0.95)
    letters = "MOVIE MADNESS"
    y_step = (H - 320) / len(letters)
    for idx, ch in enumerate(letters):
        if ch == " ":
            continue
        ly = 178 + idx * y_step
        m = c.text("impact", ch, 48, ly, W - 96, y_step * 0.86, fit=True)
        col_n = (255, 52, 46) if idx < 5 else (255, 198, 62)
        c.neon(m, col_n, r=2.6, core=0.55, solid=True)
    # Bottom VIDEO badge
    c.rect(34, H - 118, W - 68, 76, (196, 28, 36), em=0.65)
    c.neon(c.text("black", "VIDEO", 46, H - 108, W - 92, 56, fit=True), (255, 238, 190), r=2.0, core=0.6, solid=True)
    c.R[:] = 0.28

    # 5. Four Backlit Vintage Movie Posters (original cinematic homage art)
    posters_spec = (
        ("MIDNIGHT NOIR", "A PORTLAND MYSTERY", (18, 20, 34), (218, 42, 48), (248, 212, 124), 0),
        ("STAR VOYAGER", "BEYOND THE NEBULA", (14, 24, 58), (64, 198, 246), (252, 126, 184), 1),
        ("CREATURE OF BELMONT", "MIDNIGHT CULT CLASSIC", (18, 38, 24), (118, 228, 92), (250, 198, 62), 2),
        ("THE LAST REEL", "90,000 FILMS • 1 MUSEUM", (42, 18, 22), (244, 186, 68), (248, 238, 212), 3),
    )
    for reg, (title, tag, bg, c1, c2, kind) in zip(S_POSTERS, posters_spec):
        c.use(reg)
        W, H = c.w, c.ht
        yy, xx = np.mgrid[0:H, 0:W] + 0.5
        t = yy / H
        bg_a, c1_a, c2_a = np.array(bg) / 255.0, np.array(c1) / 255.0, np.array(c2) / 255.0
        c.A[:] = bg_a * (1.0 - 0.35 * t)[..., None] + c1_a * (0.28 * t)[..., None]
        if kind == 0:                                   # Art-deco sunburst + noir skyline
            ang = np.arctan2(yy - H * 0.52, xx - W * 0.5)
            c.paint((np.sin(ang * 14) > 0.25) * 0.35, c2, em=0.45)
            c.paint(c.disc(W * 0.5, H * 0.44, 118), c2, em=0.80)
            for bx, bw, bh in ((34, 58, 175), (96, 64, 230), (166, 76, 260), (248, 62, 210), (316, 72, 180)):
                c.rect(bx, H - 140 - bh, bw, bh, (16, 16, 22), em=0.04)
        elif kind == 1:                                 # Retro sci-fi ringed planet & beam
            c.paint(c.disc(W * 0.5, H * 0.46, 116), c2, em=0.75)
            c.paint(c.disc(W * 0.5, H * 0.46, 172, 34) * (1.0 - c.disc(W * 0.5, H * 0.46, 128, 22)), c1, em=0.85)
            for sx, sy in ((64, 150), (340, 170), (92, 360), (324, 390), (210, 190)):
                c.paint(c.disc(sx, sy, 5), (255, 250, 230), em=0.95)
        elif kind == 2:                                 # Cult horror full moon & forest peaks
            c.paint(c.disc(W * 0.5, H * 0.42, 124), c2, em=0.85)
            c.paint(c.disc(W * 0.5, H * 0.52, 74, 96), (22, 36, 24), em=0.06)
            for bx in range(20, W - 20, 42):
                c.rect(bx, H - 240, 22, 140, (14, 26, 16), em=0.04)
        else:                                           # Classic 35mm cinema projector beam & reel
            c.paint(c.disc(W * 0.5, H * 0.46, 126), c1, em=0.75)
            c.paint(c.disc(W * 0.5, H * 0.46, 98), bg, em=0.06)
            for k in range(6):
                a = k * math.pi / 3.0
                c.paint(c.disc(W * 0.5 + 56 * math.cos(a), H * 0.46 + 56 * math.sin(a), 24), c2, em=0.80)
        # Poster header/footer bands + bold typography
        c.rect(0, 0, W, 128, (18, 16, 22), em=0.05)
        c.rect(0, H - 108, W, 108, (18, 16, 22), em=0.05)
        c.paint(c.text("impact", title, 20, 24, W - 40, 82, fit=True), c2, em=0.90)
        c.paint(c.text("bold", tag, 24, H - 76, W - 48, 36, fit=True), c1, em=0.85)
        c.E[:] = np.maximum(c.E, c.A * 0.55)
        c.R[:] = 0.25

    # 6. Window Neon Sign ("OPEN / 90,000+ TITLES")
    c.use(S_OPEN)
    c.rect(0, 0, c.w, c.ht, (14, 15, 20), em=0.02)
    c.neon(c.text("round", "OPEN", 60, 24, c.w - 120, 124, fit=True), (255, 48, 44), r=3.8, core=0.58, solid=True)
    c.neon(c.text("bold", "90,000+ TITLES", 44, 174, c.w - 88, 52, fit=True), (96, 218, 255), r=2.0, core=0.55, solid=True)
    c.R[:] = 0.25

    # 7. Entry Door Transom ("4320 SE BELMONT")
    c.use(S_TRANSOM)
    c.rect(0, 0, c.w, c.ht, (20, 18, 22), em=0.05)
    c.rect(10, 10, c.w - 20, c.ht - 20, (242, 232, 204), em=0.72)
    c.paint(c.text("impact", "4320", 40, 26, c.w - 80, 118, fit=True), (186, 24, 32), em=0.80)
    c.paint(c.text("bold", "SE BELMONT ST", 44, 168, c.w - 88, 54, fit=True), (24, 24, 30), em=0.10)

    # 8. 24 HR Video Return Drop-Box Graphic
    c.use(S_RETURN)
    c.rect(0, 0, c.w, c.ht, (190, 26, 34), em=0.08)
    c.rect(12, 12, c.w - 24, c.ht - 24, (244, 238, 222), em=0.12)
    c.paint(c.text("impact", "24 HR", 28, 28, c.w - 56, 76, fit=True), (190, 26, 34), em=0.10)
    c.paint(c.text("black", "VIDEO RETURN", 24, 122, c.w - 48, 56, fit=True), (22, 22, 26), em=0.05)
    c.paint(c.text("bold", "MOVIE MADNESS", 36, 192, c.w - 72, 34, fit=True), (190, 26, 34), em=0.10)

    # 9. Red & White FDC Sign (from SE 44th photo!)
    c.use(S_FDC)
    c.rect(0, 0, c.w, c.ht, (242, 242, 242), em=0.04)
    c.rect(14, 14, c.w - 28, c.ht - 28, (206, 28, 32), em=0.05)
    c.rect(24, 24, c.w - 48, c.ht - 48, (244, 244, 244), em=0.04)
    c.paint(c.text("impact", "FDC", 34, 42, c.w - 68, 134, fit=True), (206, 28, 32), em=0.06)
    c.paint(c.text("bold", "SPRINKLER", 42, 186, c.w - 84, 34, fit=True), (206, 28, 32), em=0.05)

    # 10. Zine Box & Parking Sign
    c.use(S_ZINE)
    c.rect(0, 0, c.w, c.ht, (238, 234, 224), em=0.04)
    c.rect(0, 0, c.w, 56, (186, 30, 36), em=0.05)
    c.paint(c.text("black", "PORTLAND FILM", 16, 12, c.w - 32, 34, fit=True), (248, 246, 240))
    c.rect(18, 70, c.w - 36, 92, (62, 82, 108))
    for i in range(4):
        c.rect(18, 174 + i * 14, c.w - 36 - 24 * (i % 2), 6, (54, 54, 60))

    c.use(S_PARKING)
    c.rect(0, 0, c.w, c.ht, (244, 242, 236), em=0.06)
    c.rect(0, 0, c.w, 66, (192, 26, 34), em=0.10)
    c.paint(c.text("impact", "PARKING", 20, 12, c.w - 40, 44, fit=True), (250, 246, 236), em=0.12)
    c.paint(c.text("black", "MOVIE MADNESS", 18, 92, c.w - 36, 52, fit=True), (24, 24, 28))
    c.paint(c.text("bold", "CUSTOMERS ONLY", 24, 164, c.w - 48, 42, fit=True), (192, 26, 34))

    # 11. Emissive Swatches Row (bulbs, neon tubes, LEDs)
    sw_cols = {
        "bulb": ((255, 236, 178), 1.0),
        "neon_red": ((255, 52, 46), 1.0),
        "neon_gold": ((255, 198, 66), 1.0),
        "neon_cyan": ((94, 218, 255), 0.95),
        "warm_led": ((255, 230, 186), 1.0),
        "cool_led": ((228, 242, 255), 0.95),
        "red_led": ((248, 44, 40), 0.95),
        "black": ((18, 18, 22), 0.0),
    }
    for idx, name in enumerate(SWATCHES):
        col, em = sw_cols[name]
        sl = (slice(S_SWATCH_Y, S_SWATCH_Y + 128), slice(idx * 128, (idx + 1) * 128))
        cc = np.array(col, float) / 255.0
        c.a[sl] = cc
        c.e[sl] = cc * em
        c.r[sl] = 0.25

    return c.export(norm_strength=2.0, include_emission=True)


def _tex_mural():
    """2048x2048 west parking-lot painted cinema mural over CMU masonry texture."""
    c = Canvas((0.12, 0.14, 0.24), rough=0.78)
    W = H = TEX
    yy, xx = np.mgrid[0:H, 0:W] + 0.5
    # Deep twilight cinema sky gradient
    t = yy / H
    c.A[:] = np.array([0.10, 0.14, 0.28]) * (1.0 - t)[..., None] + np.array([0.36, 0.14, 0.22]) * t[..., None]
    # Golden cinema projector light cone sweeping diagonally across the mural
    bx, by = 360.0, 920.0
    ang = np.arctan2(yy - by, xx - bx)
    cone = np.clip(1.0 - np.abs(ang + 0.12) / 0.34, 0.0, 1.0) * (xx > bx) * np.exp(-(xx - bx) / 1450.0)
    c.A[:] = np.clip(c.A + np.array([0.96, 0.80, 0.42]) * cone[..., None] * 0.58, 0.0, 1.0)
    # Giant vintage 35mm film reel on left
    c.paint(c.disc(340, 740, 260), (222, 174, 62))
    c.paint(c.disc(340, 740, 210), (30, 28, 38))
    for k in range(6):
        a = k * math.pi / 3.0
        c.paint(c.disc(340 + 115 * math.cos(a), 740 + 115 * math.sin(a), 48), (240, 210, 130))
    c.paint(c.disc(340, 740, 42), (196, 34, 40))
    # Filmstrip border along top and bottom of mural
    for y_b in (0, H - 150):
        c.rect(0, y_b, W, 150, (18, 18, 24))
        for sx in range(28, W - 28, 96):
            c.rect(sx, y_b + 38, 52, 74, (242, 224, 172))
    # Portland cinema skyline silhouette across bottom
    g = np.random.default_rng(4320)
    bx_s = 120
    while bx_s < W - 120:
        bw = int(g.integers(70, 150))
        bh = int(g.integers(180, 480))
        c.rect(bx_s, H - 150 - bh, bw, bh, (22, 20, 32))
        bx_s += bw + int(g.integers(12, 34))
    # Bold mural banner copy
    c.paint(_dilate(c.text("impact", "MOVIE MADNESS", 620, 260, 1340, 360, track=0.04, fit=True), 8), (18, 14, 22))
    c.paint(c.text("impact", "MOVIE MADNESS", 620, 260, 1340, 360, track=0.04, fit=True), (236, 42, 48))
    c.paint(c.text("black", "OVER 90,000 RENTALS & GROWING", 640, 680, 1300, 150, track=0.03, fit=True), (250, 218, 118))
    c.paint(c.text("bold", "PORTLAND'S VIDEO ARCHIVE & FILM MUSEUM  •  EST. 1991", 650, 880, 1280, 92, track=0.03, fit=True), (242, 236, 222))
    # Subtle CMU block mortar texture underneath painted mural
    r = (yy / H * 14).astype(int)
    xs = (xx / W * 28 + (r % 2) * 0.5) % 28
    ci = xs.astype(int)
    e = np.minimum(np.minimum(xs - ci, ci + 1 - xs) * (W / 28), np.minimum(yy / H * 14 - r, 1.0 - (yy / H * 14 - r)) * (H / 14))
    j = np.clip(1.0 - (e - 2.0) / 2.0, 0.0, 1.0)
    fine = _noise(H, W, 3.0, 16.0, 0.6, 8.0, seed=41)
    c.A[:] *= (0.92 + 0.14 * fine - 0.16 * j)[..., None]
    c.H[:] = 0.55 + 0.20 * fine - 0.40 * j
    c.R[:] = 0.78 + 0.14 * j
    c.AO[:] = 1.0 - 0.24 * j
    return c.export(norm_strength=2.2, include_emission=False)


def _tex_interior():
    """2048x2048 brightly lit video-rental shelves, checkout wall, museum placards, carpet & ceiling."""
    c = Canvas((0.24, 0.18, 0.14), rough=0.68)
    g = np.random.default_rng(4321)
    jacket_palette = [
        (214, 42, 46), (36, 108, 196), (238, 190, 48), (236, 232, 222),
        (30, 32, 40), (54, 158, 92), (186, 64, 156), (232, 112, 44),
        (82, 182, 212), (146, 36, 52), (242, 218, 146), (62, 72, 128),
    ]

    # 1. Two dense colorful banks of VHS / DVD / Blu-ray movie spines (I_SHELF_A & I_SHELF_B)
    for idx, reg in enumerate((I_SHELF_A, I_SHELF_B)):
        c.use(reg)
        c.rect(0, 0, c.w, c.ht, (52, 34, 24), em=0.14)
        n_rows = 5
        rh = c.ht // n_rows
        for row in range(n_rows):
            y0 = row * rh
            # Warm wood shelf board + overhead shelf shadow
            c.rect(0, y0 + rh - 14, c.w, 14, (132, 86, 50), em=0.22, z=0.80)
            x_cur = 6
            while x_cur < c.w - 18:
                bw = int(g.integers(10, 26))
                bh = int(g.integers(int(rh * 0.64), int(rh * 0.84)))
                col = jacket_palette[int(g.integers(len(jacket_palette)))]
                c.rect(x_cur, y0 + rh - 14 - bh, bw - 2, bh, col, em=0.58, z=0.65)
                # Spine title band / studio logo block
                if bh > 50 and bw >= 12:
                    c.rect(x_cur + 2, y0 + rh - 14 - int(bh * 0.72), bw - 6, int(bh * 0.34), (246, 242, 232) if sum(col) < 380 else (26, 24, 30), em=0.52)
                x_cur += bw + int(g.integers(0, 3))
        c.R[:] = 0.42

    # 2. Checkout Back Wall ("MOVIE MADNESS" interior neon + framed movie stills)
    c.use(I_BACKWALL)
    c.rect(0, 0, c.w, c.ht, (156, 36, 42), em=0.38)
    c.rect(0, 0, c.w, 46, (34, 26, 28), em=0.12)
    c.rect(0, c.ht - 120, c.w, 120, (78, 48, 32), em=0.22)
    c.neon(c.text("impact", "MOVIE MADNESS", 360, 74, 820, 150, track=0.04, fit=True), (255, 224, 112), r=3.0, core=0.6, solid=True)
    c.neon(c.text("bold", "STAFF PICKS  •  FILM MUSEUM  •  NEW RELEASES", 380, 244, 780, 44, fit=True), (255, 196, 178), r=1.8, core=0.5, solid=True)
    for px in (46, 196, 1200, 1350):
        c.rect(px, 84, 116, 168, (226, 184, 78), em=0.45)
        c.rect(px + 8, 92, 100, 152, jacket_palette[px % len(jacket_palette)], em=0.55)
    c.R[:] = 0.52

    # 3. Prop Museum Placard (I_MUSEUM)
    c.use(I_MUSEUM)
    c.rect(0, 0, c.w, c.ht, (124, 20, 26), em=0.28)
    c.rect(24, 24, c.w - 48, c.ht - 48, (242, 234, 212), em=0.68)
    c.paint(c.text("serif", "HOLLYWOOD PROP", 44, 72, c.w - 88, 72, fit=True), (168, 24, 30), em=0.20)
    c.paint(c.text("bold", "SCREEN-USED ARTIFACT", 48, 184, c.w - 96, 52, fit=True), (26, 26, 30), em=0.08)
    c.paint(c.text("bold", "MOVIE MADNESS ARCHIVE", 56, 290, c.w - 112, 46, fit=True), (72, 64, 58), em=0.08)

    # 4. Cinema Carpet (crimson with retro gold geometric diamonds)
    c.use(I_CARPET)
    y, x = np.mgrid[0:c.ht, 0:c.w]
    d = np.abs(((x % 64) / 32.0) - 1.0) + np.abs(((y % 64) / 32.0) - 1.0)
    dia = np.clip(1.0 - np.abs(d - 0.65) * 8.0, 0.0, 1.0)
    f = _noise(c.ht, c.w, 2.0, 2.0, 0.3, 30.0, seed=51)
    c.A[:] = np.array([0.40, 0.08, 0.10]) * (0.78 + 0.36 * f)[..., None] * (1.0 - 0.7 * dia[..., None]) + np.array([0.82, 0.62, 0.22]) * (0.7 * dia[..., None])
    c.E[:] = c.A * 0.38
    c.R[:] = 0.92

    # 5. Checkered Vestibule Terrazzo (black & warm cream tiles)
    c.use(I_TERRAZZO)
    y, x = np.mgrid[0:c.ht, 0:c.w]
    chk = (((x // 64) + (y // 64)) % 2)
    f = _noise(c.ht, c.w, 1.6, 1.6, 0.4, 20.0, seed=52)
    c.A[:] = np.where(chk[..., None] == 0, np.array([0.14, 0.14, 0.16]), np.array([0.88, 0.84, 0.76])) * (0.88 + 0.20 * f)[..., None]
    c.E[:] = c.A * 0.24
    c.R[:] = 0.26

    # 6. Acoustic Ceiling Grid
    c.use(I_CEIL)
    y, x = np.mgrid[0:c.ht, 0:c.w]
    grid = (x % 128 < 5) | (y % 128 < 5)
    c.A[:] = np.where(grid[..., None], np.array([0.74, 0.72, 0.68]), np.array([0.92, 0.89, 0.82]))
    c.E[:] = c.A * 0.56
    c.R[:] = 0.85

    # 7. Four Stacked Genre Aisle Header Banners (I_AISLE)
    c.use(I_AISLE)
    genres = ("HORROR & CULT", "SCI-FI & FANTASY", "FILM NOIR & CLASSICS", "WORLD & STAFF PICKS")
    gh = c.ht // 4
    for i, label in enumerate(genres):
        y0 = (3 - i) * gh                               # v=0 at bottom -> row 3
        c.rect(0, y0, c.w, gh, (186, 26, 34), em=0.58)
        c.rect(8, y0 + 8, c.w - 16, gh - 16, (24, 22, 28), em=0.14)
        c.paint(c.text("impact", label, 22, y0 + 24, c.w - 44, gh - 48, fit=True), (255, 224, 118), em=0.92)

    return c.export(norm_strength=1.8, include_emission=True)


def _tex_roof():
    """2048x2048 commercial torch-down modified bitumen flat roof membrane."""
    c = Canvas((0.46, 0.46, 0.45), rough=0.76)
    y, x = np.mgrid[0:TEX, 0:TEX]
    fine = _noise(TEX, TEX, 6.0, 6.0, 0.35, 25.0, seed=61)
    mid = _noise(TEX, TEX, 6.0, 6.0, 1.3, 0.4, seed=62)
    pond = np.clip((_noise(TEX, TEX, 6.0, 6.0, 1.4, 0.3, 5.0, seed=63) - 0.56) * 3.0, 0.0, 1.0)
    seam = np.clip(1.0 - np.abs((x % 256) - 128) / 4.0, 0.0, 1.0)
    v = 0.52 + 0.14 * (fine - 0.5) + 0.12 * (mid - 0.5) - 0.18 * pond - 0.08 * seam
    c.A[:] = np.dstack([v, v * 0.995, v * 0.985])
    c.H[:] = 0.45 + 0.28 * fine + 0.25 * seam - 0.18 * pond
    c.R[:] = np.clip(0.76 + 0.16 * fine - 0.22 * pond, 0.35, 0.96)
    c.AO[:] = 1.0 - 0.15 * seam
    return c.export(norm_strength=1.8, include_emission=False)


def _tex_site():
    """2048x2048 Portland broom-finished concrete sidewalks, parking asphalt & yellow ADA dome mat."""
    c = Canvas((0.55, 0.54, 0.52), rough=0.90)
    # 1. Concrete sidewalk flags (G_CONC)
    c.use(G_CONC)
    y, x = np.mgrid[0:c.ht, 0:c.w]
    fine = _noise(c.ht, c.w, 2.25, 6.0, 0.3, 35.0, seed=71)
    mid = _noise(c.ht, c.w, 2.25, 6.0, 1.3, 0.3, seed=72)
    gx = np.clip(1.0 - np.minimum(x % 512, 512 - (x % 512)) / 4.0, 0.0, 1.0)
    gy = np.clip(1.0 - np.minimum(y % 384, 384 - (y % 384)) / 4.0, 0.0, 1.0)
    joint = np.maximum(gx, gy)
    v = (0.68 + 0.12 * (fine - 0.5) + 0.10 * (mid - 0.5)) * (1.0 - 0.38 * joint)
    c.A[:] = np.dstack([v, v * 0.985, v * 0.955])
    c.H[:] = 0.52 + 0.25 * fine + 0.15 * mid - 0.72 * joint
    c.R[:] = 0.88 - 0.06 * mid
    c.AO[:] = 1.0 - 0.32 * joint

    # 2. Parking-lot asphalt (G_ASPH)
    c.use(G_ASPH)
    fine = _noise(c.ht, c.w, 2.25, 6.0, 0.25, 40.0, seed=73)
    mid = _noise(c.ht, c.w, 2.25, 6.0, 1.3, 0.3, seed=74)
    crk = np.clip(1.0 - np.abs(_noise(c.ht, c.w, 2.25, 6.0, 1.6, 0.4, 20.0, seed=75) - 0.5) / 0.005, 0.0, 1.0)
    v = (0.28 + 0.18 * (fine - 0.5) + 0.08 * (mid - 0.5)) * (1.0 - 0.48 * crk)
    c.A[:] = np.dstack([v, v * 1.01, v * 1.03])
    c.H[:] = 0.5 + 0.32 * fine - 0.70 * crk
    c.R[:] = 0.92
    c.AO[:] = 1.0 - 0.30 * crk

    # 3. Yellow ADA truncated-dome warning pad (G_ADA)
    c.use(G_ADA)
    y, x = np.mgrid[0:c.ht, 0:c.w] + 0.5
    d = np.hypot((x % 32.0) - 16.0, (y % 32.0) - 16.0)
    dome = np.clip((10.5 - d) / 3.0, 0.0, 1.0)
    c.A[:] = np.array([0.92, 0.74, 0.10]) * (0.88 + 0.18 * dome)[..., None]
    c.H[:] = 0.30 + 0.65 * dome
    c.R[:] = 0.55
    c.AO[:] = 0.78 + 0.22 * dome
    return c.export(norm_strength=2.4, include_emission=False)


def generate_textures():
    return {
        MAT_CMU: _tex_cmu(),
        MAT_TRIM: _tex_trim(),
        MAT_SIGN: _tex_signage(),
        MAT_MURAL: _tex_mural(),
        MAT_INT: _tex_interior(),
        MAT_ROOF: _tex_roof(),
        MAT_SITE: _tex_site(),
    }


# =============================================================================
# 13. BLENDER 5.3 MATERIAL PACKING, MESH CREATION, EXPORT & VERIFICATION
# =============================================================================
def _load_packed_image(tmp_dir, name, arr, non_color):
    """Save 2048px PNG to temp disk -> load -> reload -> pack (prevents Blender 5.3 blank-black textures)."""
    p = tmp_dir / f"{name}.png"
    _write_png(p, arr)
    im = bpy.data.images.load(str(p), check_existing=False)
    im.name = name
    im.colorspace_settings.name = "Non-Color" if non_color else "sRGB"
    im.reload()
    im.pack()
    return im


def _make_gltf_ao_group(nt):
    """Create standard glTF Material Output node group so Blender exports ORM Red channel as AO."""
    grp = bpy.data.node_groups.get("glTF Material Output")
    if grp is None:
        grp = bpy.data.node_groups.new("glTF Material Output", "ShaderNodeTree")
        grp.interface.new_socket(name="Occlusion", in_out="INPUT", socket_type="NodeSocketFloat")
    node = nt.nodes.new("ShaderNodeGroup")
    node.node_tree = grp
    return node


def make_materials(tmp_dir, tex_dict):
    mats = {}
    for name in ALL_MATS:
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        nt = m.node_tree
        bs = nt.nodes["Principled BSDF"]
        L = nt.links.new
        mats[name] = m
        if name == MAT_GLASS:
            bs.inputs["Base Color"].default_value = (0.06, 0.08, 0.10, 1.0)
            bs.inputs["Alpha"].default_value = 0.28
            bs.inputs["Roughness"].default_value = 0.05
            bs.inputs["Metallic"].default_value = 0.0
            if hasattr(m, "surface_render_method"):
                m.surface_render_method = "BLENDED"
            continue

        maps = tex_dict[name]

        def _tex_node(suffix, arr, non_color):
            n = nt.nodes.new("ShaderNodeTexImage")
            n.image = _load_packed_image(tmp_dir, f"{name}_{suffix}", arr, non_color)
            return n.outputs["Color"]

        vc = nt.nodes.new("ShaderNodeVertexColor")
        vc.layer_name = "Color"
        mx = nt.nodes.new("ShaderNodeMix")
        mx.data_type = "RGBA"
        mx.blend_type = "MULTIPLY"
        mx.inputs[0].default_value = 1.0
        L(_tex_node("albedo", maps[0], False), mx.inputs[6])
        L(vc.outputs["Color"], mx.inputs[7])
        L(mx.outputs[2], bs.inputs["Base Color"])

        nm = nt.nodes.new("ShaderNodeNormalMap")
        L(_tex_node("normal", maps[1], True), nm.inputs["Color"])
        L(nm.outputs["Normal"], bs.inputs["Normal"])

        sep = nt.nodes.new("ShaderNodeSeparateColor")
        L(_tex_node("orm", maps[2], True), sep.inputs[0])
        L(sep.outputs[1], bs.inputs["Roughness"])
        L(sep.outputs[2], bs.inputs["Metallic"])
        ao_node = _make_gltf_ao_group(nt)
        L(sep.outputs[0], ao_node.inputs["Occlusion"])

        if len(maps) > 3:
            L(_tex_node("emission", maps[3], False), bs.inputs["Emission Color"])
            bs.inputs["Emission Strength"].default_value = 2.0 if name == MAT_SIGN else 0.72
    return mats


def to_blender_objects(mats):
    sc = bpy.context.scene.collection
    TO_B = Matrix(((1.0, 0.0, 0.0), (0.0, 0.0, -1.0), (0.0, 1.0, 0.0)))
    for obj_name in sorted({k[0] for k in BUCKETS}):
        keys = [k for k in BUCKETS if k[0] == obj_name]
        verts, faces, uvs, cols, smooths, mat_idx = [], [], [], [], [], []
        for m_i, key in enumerate(keys):
            b = BUCKETS[key]
            off = len(verts)
            verts.extend(b.v)
            faces.extend(tuple(idx + off for idx in f) for f in b.f)
            uvs.extend(b.uv)
            cols.extend(b.c)
            smooths.extend(b.s)
            mat_idx.extend([m_i] * len(b.f))
        me = bpy.data.meshes.new(obj_name)
        me.from_pydata([(p[0], -p[2], p[1]) for p in verts], [], faces)
        for key in keys:
            me.materials.append(mats[key[1]])
        me.polygons.foreach_set("material_index", mat_idx)
        me.polygons.foreach_set("use_smooth", smooths)
        li = np.empty(len(me.loops), np.int32)
        me.loops.foreach_get("vertex_index", li)
        uv_layer = me.uv_layers.new(name="UVMap")
        uv_layer.data.foreach_set("uv", np.array(uvs, np.float32)[li].ravel())
        ca = me.color_attributes.new("Color", "FLOAT_COLOR", "POINT")
        ca.data.foreach_set("color", np.array(cols, np.float32).ravel())
        me.color_attributes.active_color = ca
        me.update()
        sc.objects.link(bpy.data.objects.new(obj_name, me))

    root = bpy.data.objects.new("MovieMadness_Markers", None)
    sc.objects.link(root)
    for m_name, pos, R, sca in MARKERS:
        e = bpy.data.objects.new(m_name, None)
        sc.objects.link(e)
        e.parent = root
        r_mat = TO_B @ Matrix([list(row) for row in R]) @ TO_B.transposed()
        e.matrix_world = Matrix.Translation(TO_B @ Vector(pos)) @ r_mat.to_4x4() @ Matrix.Diagonal((sca[0], sca[2], sca[1], 1.0))


def _read_glb(path):
    raw = Path(path).read_bytes()
    n = struct.unpack_from("<I", raw, 12)[0]
    return json.loads(raw[20:20 + n]), raw[28 + n:]


def patch_glb(path):
    """Explicitly set BLEND/doubleSided on storefront glass and share ORM texture as occlusionTexture."""
    j, blob = _read_glb(path)
    for m in j.get("materials", ()):
        is_glass = m["name"] == MAT_GLASS
        m.pop("alphaCutoff", None)
        m["alphaMode"] = "BLEND" if is_glass else "OPAQUE"
        m["doubleSided"] = is_glass
        pbr = m.setdefault("pbrMetallicRoughness", {})
        if "metallicRoughnessTexture" in pbr and "occlusionTexture" not in m:
            m["occlusionTexture"] = {"index": pbr["metallicRoughnessTexture"]["index"]}
    js = json.dumps(j, separators=(",", ":")).encode()
    js += b" " * (-len(js) % 4)
    total = 28 + len(js) + len(blob)
    Path(path).write_bytes(
        struct.pack("<4sII", b"glTF", 2, total)
        + struct.pack("<I4s", len(js), b"JSON") + js
        + struct.pack("<I4s", len(blob), b"BIN\0") + blob
    )


# =============================================================================
# 14. AUTOMATED GEOMETRY CHECKS & GLB VERIFICATION
# =============================================================================
def check_geometry():
    """Verify triangle budget, finite coords, zero degenerate faces, footprint bounds & markers."""
    tris = 0
    by_obj = {}
    lo = [1e9, 1e9, 1e9]
    hi = [-1e9, -1e9, -1e9]
    bldg_lo = [1e9, 1e9, 1e9]
    bldg_hi = [-1e9, -1e9, -1e9]

    for (obj, mat), b in BUCKETS.items():
        assert len(b.v) == len(b.uv) == len(b.c), f"vertex/uv/color mismatch in {(obj, mat)}"
        assert len(b.f) == len(b.s), f"face/smooth mismatch in {(obj, mat)}"
        for p in b.v:
            assert all(math.isfinite(k) for k in p), f"non-finite vertex in {(obj, mat)}"
            for ax in range(3):
                lo[ax] = min(lo[ax], p[ax])
                hi[ax] = max(hi[ax], p[ax])
                if obj == "MM_Building":
                    bldg_lo[ax] = min(bldg_lo[ax], p[ax])
                    bldg_hi[ax] = max(bldg_hi[ax], p[ax])
        for q in b.uv:
            assert math.isfinite(q[0]) and math.isfinite(q[1]), f"non-finite UV in {(obj, mat)}"
        for f in b.f:
            assert len(f) >= 3 and len(set(f)) == len(f), f"degenerate index face in {(obj, mat)}"
            area2 = vlen(_poly_normal([b.v[i] for i in f]))
            assert area2 > 1e-7, f"zero-area face in {(obj, mat)}"
            t = len(f) - 2
            tris += t
            by_obj[obj] = by_obj.get(obj, 0) + t

    # Verify building shell sits on exact surveyed 1S2E06BB-13400-B1 footprint and foundation is buried >= 1.1m
    fp_x0 = min(p[0] for p in FOOTPRINT_RING)
    fp_x1 = max(p[0] for p in FOOTPRINT_RING)
    fp_z0 = min(p[1] for p in FOOTPRINT_RING)
    fp_z1 = max(p[1] for p in FOOTPRINT_RING)
    assert abs(bldg_lo[0] - fp_x0) < 0.65 and abs(bldg_hi[0] - fp_x1) < 0.65, f"X off footprint: {bldg_lo[0]:.2f}..{bldg_hi[0]:.2f} vs {fp_x0:.2f}..{fp_x1:.2f}"
    assert abs(bldg_lo[2] - fp_z0) < 0.70 and abs(bldg_hi[2] - fp_z1) < 0.65, f"Z off footprint: {bldg_lo[2]:.2f}..{bldg_hi[2]:.2f} vs {fp_z0:.2f}..{fp_z1:.2f}"
    assert lo[1] <= DEM_MIN - 1.10, f"foundation skirt not buried -1.1m: min_y={lo[1]:.3f}, DEM_MIN={DEM_MIN:.3f}"

    nb = sum(1 for n, _, _, _ in MARKERS if n.startswith("BOX_"))
    nf = sum(1 for n, _, _, _ in MARKERS if n.startswith("FLOOR_"))
    ns = sum(1 for n, _, _, _ in MARKERS if n.startswith("SILL_"))
    assert nb >= 8 and nf >= 5 and ns >= 1, f"insufficient markers: BOX={nb} FLOOR={nf} SILL={ns}"
    assert MIN_TRIS <= tris <= MAX_TRIS, f"triangle count {tris} outside [{MIN_TRIS}..{MAX_TRIS}]"
    assert 6 <= len(ALL_MATS) <= 9, f"material count {len(ALL_MATS)} outside [6..9]"

    print(f"FOOTPRINT {BLDG_ID}: X=[{fp_x0:.3f}..{fp_x1:.3f}] Z=[{fp_z0:.3f}..{fp_z1:.3f}] DEM=[{DEM_MIN:.3f}..{DEM_MAX:.3f}]")
    print(f"BUILDING  bounds: X=[{bldg_lo[0]:.2f}..{bldg_hi[0]:.2f}] Y=[{bldg_lo[1]:.2f}..{bldg_hi[1]:.2f}] Z=[{bldg_lo[2]:.2f}..{bldg_hi[2]:.2f}]")
    print(f"FULL SITE bounds: X=[{lo[0]:.2f}..{hi[0]:.2f}] Y=[{lo[1]:.2f}..{hi[1]:.2f}] Z=[{lo[2]:.2f}..{hi[2]:.2f}] (skirt burial: {DEM_MIN - lo[1]:.2f}m)")
    print(f"TRIANGLES by object: {by_obj}  TOTAL={tris}  (target {MIN_TRIS}..{MAX_TRIS})")
    print(f"MATERIALS: {len(ALL_MATS)} ({', '.join(ALL_MATS)})")
    print(f"MARKERS (MovieMadness_Markers): total={len(MARKERS)} (BOX={nb}, FLOOR={nf}, SILL={ns})")
    return tris


def verify_glb(path):
    """Read back the exported GLB from disk and verify PNGs, triangle budget, bounds, and markers."""
    j, blob = _read_glb(path)
    nodes = {nd["name"]: nd for nd in j.get("nodes", ()) if "name" in nd}
    for req in ("MM_Building", "MM_Signage", "MM_Interior", "MM_Roof", "MM_Site", "MovieMadness_Markers"):
        assert req in nodes, f"missing GLB node {req}"
    kids = [j["nodes"][i]["name"] for i in nodes["MovieMadness_Markers"].get("children", ())]
    nb = sum(k.startswith("BOX_") for k in kids)
    nf = sum(k.startswith("FLOOR_") for k in kids)
    assert len(kids) == len(MARKERS) and nb >= 8 and nf >= 5, f"marker verification failed: {len(kids)} kids"

    tris = 0
    lo = np.full(3, 1e9)
    hi = np.full(3, -1e9)
    for nd in j["nodes"]:
        if "mesh" not in nd:
            continue
        assert not any(k in nd for k in ("translation", "rotation", "scale", "matrix")), f"{nd['name']} not 1:1 origin"
        for prim in j["meshes"][nd["mesh"]]["primitives"]:
            pos_acc = j["accessors"][prim["attributes"]["POSITION"]]
            tris += j["accessors"][prim["indices"]]["count"] // 3
            lo = np.minimum(lo, pos_acc["min"])
            hi = np.maximum(hi, pos_acc["max"])

    assert MIN_TRIS <= tris <= MAX_TRIS, f"GLB tris {tris} outside [{MIN_TRIS}..{MAX_TRIS}]"
    assert lo[1] <= DEM_MIN - 1.10, f"GLB min_y {lo[1]:.2f} above buried foundation"
    assert 6 <= len(j["materials"]) <= 9, f"GLB materials {len(j['materials'])}"
    gl_mat = next(m for m in j["materials"] if m["name"] == MAT_GLASS)
    assert gl_mat["alphaMode"] == "BLEND" and gl_mat["doubleSided"] is True

    tmp = Path(tempfile.mkdtemp(prefix="mm_verify_"))
    try:
        img_names = []
        for idx, im in enumerate(j.get("images", ())):
            bv = j["bufferViews"][im["bufferView"]]
            off = bv.get("byteOffset", 0)
            raw = blob[off:off + bv["byteLength"]]
            assert raw[:8] == b"\x89PNG\r\n\x1a\n", f"image {im.get('name', idx)} not PNG"
            p = tmp / f"{idx}.png"
            p.write_bytes(raw)
            q = bpy.data.images.load(str(p), check_existing=False)
            q.colorspace_settings.name = "Non-Color"
            arr = np.empty(len(q.pixels), np.float32)
            q.pixels.foreach_get(arr)
            arr = arr.reshape(-1, q.channels)[:, :3]
            mx, mean = float(arr.max()) * 255.0, float(arr.mean()) * 255.0
            nm = im.get("name", f"img_{idx}")
            print(f"  PNG {nm:<32} {q.size[0]}x{q.size[1]}  max={mx:.0f}  mean={mean:.1f}  {len(raw)/1e6:.2f} MB")
            assert tuple(q.size) == (TEX, TEX) and mx >= 120.0 and mean > 2.0, f"{nm} is blank/wrong size"
            img_names.append(nm)
            bpy.data.images.remove(q)
        for kind in ("albedo", "normal", "orm", "emission"):
            assert any(kind in nm for nm in img_names), f"missing {kind} texture in GLB"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print(
        f"VERIFY_GLB OK: {Path(path).name} | {tris} tris | {len(j['materials'])} mats | "
        f"{len(j['images'])} PNGs | {len(kids)} markers (BOX={nb}, FLOOR={nf}) | "
        f"bounds {lo.round(2)}..{hi.round(2)} | {Path(path).stat().st_size/1e6:.1f} MB"
    )


# =============================================================================
# 15. 2x2 CYCLES INSPECTION SHEET (FRONT, CORNER, SIDE/REAR, DUSK NEON)
# =============================================================================
VIEWS = (
    ("01_front_belmont", (394.8, FLOOR_Y + 2.8, -668.5), (394.8, FLOOR_Y + 2.5, -649.8), 28, 1.0),
    ("02_ne_corner_belmont_44th", (416.8, FLOOR_Y + 4.4, -665.2), (397.2, FLOOR_Y + 2.6, -644.5), 28, 1.0),
    ("03_se_side_rear_44th_mural", (420.5, FLOOR_Y + 12.5, -603.0), (394.0, FLOOR_Y + 2.8, -631.5), 32, 1.0),
    ("04_dusk_neon_storefront", (397.8, FLOOR_Y + 2.2, -660.2), (395.2, FLOOR_Y + 2.5, -648.6), 24, 0.18),
)


def render_sheet(out_dir):
    """Re-import the exported GLB into a clean scene and render a 2x2 Cycles inspection sheet."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(OUT))
    sc = bpy.context.scene
    g2b = lambda p: Vector((p[0], -p[2], p[1]))

    # Ground plane under the road level so studio lighting grounds the building cleanly
    me = bpy.data.meshes.new("StreetPlane")
    yg = DEM_MIN - 0.05
    me.from_pydata([g2b(p) for p in ((320, yg, -720), (470, yg, -720), (470, yg, -560), (320, yg, -560))], [], [(0, 1, 2, 3)])
    gm = bpy.data.materials.new("StreetPlane")
    gm.use_nodes = True
    gm.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.09, 0.09, 0.10, 1.0)
    gm.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.92
    me.materials.append(gm)
    sc.collection.objects.link(bpy.data.objects.new("StreetPlane", me))

    w = bpy.data.worlds.new("Sky")
    w.use_nodes = True
    bg = w.node_tree.nodes["Background"]
    sc.world = w

    sun = bpy.data.lights.new("Sun", "SUN")
    sun.color = (1.0, 0.94, 0.84)
    sun.angle = math.radians(2.0)
    so = bpy.data.objects.new("Sun", sun)
    sc.collection.objects.link(so)

    cam_data = bpy.data.cameras.new("Cam")
    cam_data.clip_end = 400.0
    cam = bpy.data.objects.new("Cam", cam_data)
    sc.collection.objects.link(cam)
    sc.camera = cam

    sc.render.engine = "CYCLES"
    sc.cycles.samples = 64
    sc.cycles.use_denoising = True
    sc.cycles.transparent_max_bounces = 16
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 640, 480, 100
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGB"
    sc.view_settings.view_transform = "AgX"

    tiles = []
    for name, at, to, lens, day in VIEWS:
        cam.location = g2b(at)
        cam.rotation_euler = (g2b(to) - g2b(at)).to_track_quat("-Z", "Y").to_euler()
        cam.data.lens = lens
        if day > 0.5:
            sun.energy = 3.4
            so.rotation_euler = (g2b((395.0, FLOOR_Y, -635.0)) - g2b((435.0, FLOOR_Y + 42.0, -685.0))).to_track_quat("-Z", "Y").to_euler()
            bg.inputs[0].default_value = (0.44, 0.58, 0.82, 1.0)
            bg.inputs[1].default_value = 0.85
        else:
            sun.energy = 0.08
            bg.inputs[0].default_value = (0.04, 0.05, 0.12, 1.0)
            bg.inputs[1].default_value = 0.30
        p = out_dir / f"{name}.png"
        sc.render.filepath = str(p)
        bpy.ops.render.render(write_still=True)
        im = bpy.data.images.load(str(p), check_existing=False)
        im.colorspace_settings.name = "Non-Color"
        arr = np.empty(len(im.pixels), np.float32)
        im.pixels.foreach_get(arr)
        tile = arr.reshape(im.size[1], im.size[0], im.channels)[::-1, :, :3].copy()
        assert tile.max() > 0.25, f"{name} rendered black"
        tiles.append(tile)
        bpy.data.images.remove(im)

    sheet = np.vstack([np.hstack(tiles[:2]), np.hstack(tiles[2:])])
    _write_png(out_dir / "sheet.png", sheet)
    print(f"INSPECTION SHEET: {out_dir / 'sheet.png'} ({sheet.shape[1]}x{sheet.shape[0]})")


# =============================================================================
# 16. BUILD PIPELINE & ENTRY POINT
# =============================================================================
def build():
    BUCKETS.clear()
    MARKERS.clear()
    build_exterior()
    build_signage()
    build_interior()
    build_roof()
    build_site()
    build_colliders()
    removed = sanitize_all()
    if removed:
        print(f"SANITIZE: filtered {removed} degenerate/duplicate faces prior to mesh construction")
    return check_geometry()


def main():
    build()
    if "--dry-run" in ARGS:
        if np is not None and "--check-textures" in ARGS:
            for name, maps in generate_textures().items():
                for kind, arr in zip(("albedo", "normal", "orm", "emission"), maps):
                    assert arr.shape == (TEX, TEX, 3) and np.isfinite(arr).all() and arr.max() > 0.5, (name, kind)
                    print(f"  TEX {name}_{kind:<8} max={arr.max():.2f} mean={arr.mean():.2f}")
        print("DRY RUN PASSED")
        return

    if bpy is None or np is None:
        sys.exit("Run inside Blender (with NumPy) to export GLB, or pass --dry-run")

    bpy.ops.wm.read_factory_settings(use_empty=True)
    tmp_dir = Path(tempfile.mkdtemp(prefix="v16_movie_madness_"))
    try:
        mats = make_materials(tmp_dir, generate_textures())
        to_blender_objects(mats)
        OUT.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.export_scene.gltf(
            filepath=str(OUT),
            export_format="GLB",
            export_yup=True,
            export_apply=False,
            export_image_format="AUTO",
            export_tangents=True,
            export_vertex_color="ACTIVE",
            export_all_vertex_colors=False,
            export_animations=False,
            export_cameras=False,
            export_lights=False,
        )
        patch_glb(OUT)
        verify_glb(OUT)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    if RENDER:
        render_sheet(RENDER)


if __name__ == "__main__":
    main()
