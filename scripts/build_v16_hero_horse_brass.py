#!/usr/bin/env python3
"""
V16  HORSE BRASS PUB & OLD BELMONT SQUARE HERO  (4520-4534 SE Belmont St, 1S2E06BB-9702-B3, est. 1976)
------------------------------------------------------------------------------------------------------
Usage:
  blender --background --python scripts/build_v16_hero_horse_brass.py -- [--out path.glb] [--render /tmp/v16_hero_horse_brass_sheet]
  python3 scripts/build_v16_hero_horse_brass.py --dry-run   # geometry, DEM, bounds, face-filter & (if NumPy present) 2048px texture checks

Ground-truth data inputs:
  - data/buildings.geojson          Exact surveyed polygon 1S2E06BB-9702-B3 (4520-4534 SE Belmont St, 2-story,
                                    AVG_HEIGHT 27.72 ft / 8.45 m, MAX_HEIGHT 37.33 ft / 11.38 m, YEAR_BUILT 1972)
  - data/station9_location.json     Station 9 ellipsoidal origin (45.510639853548, -122.62234398286)
  - godot_sim/data/sim_runtime.json Exact USGS 3DEP DEM bilinear sampling matching WorldData._sample_dem()
  - data/pbot_curbs.geojson         SE Belmont St south curb (Z ~ -653.23 m, 3.27 m north of north building wall)
  - data/street_level_refs/bldg_1S2E06BB-9702-B3.jpg & bldg_1S2E06BB-9702-B1.jpg
                                    Direct visual ground truth: 2-story red running-bond brick facade, weathered dark
                                    shingle mansard roof under white molded cornice, white clapboard Old Belmont Square
                                    pedimented entrance portico with wrought-iron gate & barrel planters, dark green
                                    weathered awning lettered "MICROS  BEER TO GO  IMPORTS" over white 15-pane French
                                    doors & sidelights, low brick planter walls, paired white 6-over-6 upper windows.
  - Web verification & brief (Horse Brass Pub, 4534 SE Belmont St):
                                    Authentic English Tudor half-timbered stucco & brick pub storefront on the east wing
                                    (4534 SE Belmont), leaded-glass pub windows revealing a glowing 3D mahogany & brass
                                    bar with beer taps, back-bar bottle shelves, burgundy pub booths, and bristle dartboard;
                                    hanging scrolled wrought-iron "THE HORSE BRASS PUB" bracket sign with twin spotlights,
                                    classic dark British racing green & burgundy trim, brick chimneys with terracotta pots,
                                    and Belmont sidewalk furniture. Unseen rear (south) and party-wall (east/west) sides
                                    modeled from architectural context.

Authored 1:1 in Godot world meters (+X east, +Y up, +Z south) so the GLB mounts cleanly at Vector3.ZERO.
Foundation skirts extend -1.10 m below min(dem) to prevent floating gaps on sloped SE Belmont St.
Collider volumes travel as empties under HorseBrass_Markers (BOX_*, FLOOR_*, SILL_*, BOLLARD_*, PROP_*).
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
except ImportError:  # --dry-run geometry checks run even on bare system python3
    np = None

try:
    import bpy
    from mathutils import Matrix, Vector
except ImportError:  # --dry-run outside Blender
    bpy = None

ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]


def arg(flag, default=None):
    if flag in ARGS:
        idx = ARGS.index(flag) + 1
        if idx < len(ARGS):
            return Path(ARGS[idx])
    return default


ROOT = Path(__file__).resolve().parent.parent
OUT = arg("--out", ROOT / "godot_sim" / "assets_v4" / "v16_hero_horse_brass.glb")
RENDER = arg("--render")
MIN_TRIS, MAX_TRIS = 11000, 15500
N = 2048
RNG = random.Random(4534)

# ------------------------------------------------------------------------------------------------
# 1. Exact surveyed footprint (data/buildings.geojson) & bilinear DEM (sim_runtime.json)
# ------------------------------------------------------------------------------------------------
_st9 = json.loads((ROOT / "data" / "station9_location.json").read_text())
LAT0, LON0 = float(_st9["lat"]), float(_st9["lon"])
_rad = math.radians(LAT0)
M_PER_LAT = 111132.92 - 559.82 * math.cos(2.0 * _rad) + 1.175 * math.cos(4.0 * _rad)
M_PER_LON = 111412.84 * math.cos(_rad) - 93.5 * math.cos(3.0 * _rad)


def ll_to_xz(lon, lat):
    """Exact Station 9 ellipsoidal projection matching geo_utils.LocalProjection."""
    return (lon - LON0) * M_PER_LON, -(lat - LAT0) * M_PER_LAT


def _load_footprint(bldg_id="1S2E06BB-9702-B3"):
    gj = json.loads((ROOT / "data" / "buildings.geojson").read_text())
    for ft in gj["features"]:
        if ft.get("properties", {}).get("BLDG_ID") == bldg_id:
            ring = ft["geometry"]["coordinates"][0]
            pts = [ll_to_xz(lon, lat) for lon, lat in ring[:-1]]
            return pts, ft["properties"]
    raise RuntimeError(f"Building {bldg_id} not found in data/buildings.geojson")


FP_PTS, FP_PROPS = _load_footprint("1S2E06BB-9702-B3")
# Surveyed ring vertices in Godot XZ (CCW around footprint -> outward normal (-uz, 0, ux)):
# v0=(518.711,-627.125), v1=(547.783,-627.078) SE, v2=(547.496,-649.997) NE (Belmont East),
# v3=(514.121,-649.918) NW (Belmont West), v4=(513.853,-634.214), v5=(513.053,-634.216), v6=(513.047,-627.126) SW
V0, V1, V2, V3, V4, V5, V6 = FP_PTS

_rt = json.loads((ROOT / "godot_sim" / "data" / "sim_runtime.json").read_text())["dem"]
_DEM_NX, _DEM_NY = int(_rt["nx"]), int(_rt["ny"])
_DEM_H = _rt["heights"]
_DEM_XMIN, _DEM_XMAX = float(_rt["xmin"]), float(_rt["xmax"])
_DEM_YMIN, _DEM_YMAX = float(_rt["ymin"]), float(_rt["ymax"])


def dem(x, z):
    """Exact bilinear elevation sample matching WorldData._sample_dem()."""
    fx = (x - _DEM_XMIN) / (_DEM_XMAX - _DEM_XMIN) * (_DEM_NX - 1)
    fy = (-z - _DEM_YMIN) / (_DEM_YMAX - _DEM_YMIN) * (_DEM_NY - 1)
    i = max(0, min(_DEM_NX - 2, int(fx)))
    j = max(0, min(_DEM_NY - 2, int(fy)))
    a = max(0.0, min(1.0, fx - i))
    b = max(0.0, min(1.0, fy - j))
    h00 = _DEM_H[j * _DEM_NX + i]
    h10 = _DEM_H[j * _DEM_NX + i + 1]
    h01 = _DEM_H[(j + 1) * _DEM_NX + i]
    h11 = _DEM_H[(j + 1) * _DEM_NX + i + 1]
    return float((h00 * (1.0 - a) + h10 * a) * (1.0 - b) + (h01 * (1.0 - a) + h11 * a) * b)


# Key site & vertical elevations derived directly from surveyed DEM & Lidar heights
DEM_CORNERS = [dem(x, z) for x, z in FP_PTS] + [dem(x, -653.25) for x in (514.1, 530.8, 547.5)]
MIN_DEM = min(DEM_CORNERS)
MAX_DEM = max(DEM_CORNERS)
GRADE_AVG = 0.5 * (dem(*V2) + dem(*V3))
Y_FOUND = MIN_DEM - 1.10            # Foundation skirts buried -1.10 m below min DEM
WALK_LIFT = 0.16                    # Sidewalk slab top above DEM
LOT_LIFT = 0.08                     # Rear asphalt apron above DEM

# Story & roof elevations (aligned with NUM_STORY=2, AVG_HEIGHT=8.45m, MAX_HEIGHT=11.38m)
F_PUB = dem(539.5, -649.95) + 0.34          # East wing (Horse Brass Pub) finished floor (~56.60)
F_WEST = dem(522.0, -649.95) + 0.34         # West wing (4520-4524) finished floor (~56.22)
Y_BELT = GRADE_AVG + 3.95                   # Ground-to-2nd floor cornice/belt (~60.00)
Y_SILL2 = Y_BELT + 0.72                     # 2nd floor window sill (~60.72)
Y_HEAD2 = Y_BELT + 2.42                     # 2nd floor window head (~62.42)
Y_CORN = Y_BELT + 3.10                      # White molded main eave cornice (~63.10)
Y_MANS_TOP = Y_CORN + 1.85                  # Top of sloped cedar-shingle mansard (~64.95)
Y_ROOF = Y_CORN + 1.48                      # Flat membrane roof deck (~64.58)
Y_PARAPET = Y_MANS_TOP + 0.28               # Upper white parapet cap (~65.23)
Y_GABLE_PEAK = Y_CORN + 3.95                # Central portico gable peak (~67.05)
Y_CHIM_TOP = GRADE_AVG + 11.25              # Brick pub chimney + terracotta pots (~67.30, Lidar MAX=11.38m)

Z_CURB = -653.23                            # Surveyed PBOT south curb on SE Belmont St
Z_REAR_LOT = -623.80                        # Rear apron south extent

# ------------------------------------------------------------------------------------------------
# 2. Pure-Python 3D vector math (so --dry-run runs with or without NumPy)
# ------------------------------------------------------------------------------------------------
def v3(x, y, z):
    return (float(x), float(y), float(z))


def vadd(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def vsub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def vscl(a, s):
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


def unit(a):
    L = vlen(a)
    return (a[0] / L, a[1] / L, a[2] / L) if L > 1e-12 else (0.0, 1.0, 0.0)


def rot_y(t):
    c, s = math.cos(t), math.sin(t)
    return ((c, 0.0, s), (0.0, 1.0, 0.0), (-s, 0.0, c))


def mat_vec(M, p):
    return (
        M[0][0] * p[0] + M[0][1] * p[1] + M[0][2] * p[2],
        M[1][0] * p[0] + M[1][1] * p[1] + M[1][2] * p[2],
        M[2][0] * p[0] + M[2][1] * p[1] + M[2][2] * p[2],
    )


def mat_cols(cx, cy, cz):
    return (
        (cx[0], cy[0], cz[0]),
        (cx[1], cy[1], cz[1]),
        (cx[2], cy[2], cz[2]),
    )


UP = (0.0, 1.0, 0.0)


def srgb(r, g, b, k=1.0):
    def f(c):
        x = c / 255.0
        return (x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4) * k
    return (f(r), f(g), f(b), 1.0)


def mul(c, k):
    return (c[0] * k, c[1] * k, c[2] * k, c[3])


# Palette (calibrated to bldg_1S2E06BB-9702-B3.jpg + classic English pub trim)
WHITE = (1.0, 1.0, 1.0, 1.0)
CREAM = srgb(242, 236, 224)
OFFWHITE = srgb(236, 234, 228)
STUCCO_TINT = srgb(238, 226, 200)
BRICK_TINT = srgb(246, 236, 230)
BRICK_DARK = srgb(188, 166, 158)
DARK_OAK = srgb(68, 44, 28)
PUB_OAK = srgb(104, 62, 34)
PUB_GREEN = srgb(26, 66, 42)
PUB_GREEN_HI = srgb(38, 86, 54)
BURGUNDY = srgb(108, 28, 34)
BURGUNDY_HI = srgb(138, 42, 46)
IRON_BLK = srgb(28, 30, 34)
CHARCOAL = srgb(54, 56, 62)
BRASS = srgb(218, 174, 72)
BRASS_DK = srgb(154, 114, 44)
GALV = srgb(176, 180, 184)
COPPER = srgb(142, 86, 54)
TERRA = srgb(176, 94, 62)
CONC_TINT = srgb(228, 224, 214)
HEDGE_GRN = srgb(54, 96, 44)
HEDGE_LT = srgb(82, 128, 56)
SAFETY = srgb(232, 184, 38)
NEWS_RED = srgb(176, 38, 36)
NEWS_BLUE = srgb(38, 76, 138)

# ------------------------------------------------------------------------------------------------
# 3. 7 Shared PBR Materials (2048x2048 trim sheets + signage + glowing interior + leaded glass)
# ------------------------------------------------------------------------------------------------
MAT_MASONRY = "HB_MasonryTudor"
MAT_TIMBER = "HB_TimberTrim"
MAT_METAL = "HB_MetalBrass"
MAT_SIGN = "HB_Signage"
MAT_INTERIOR = "HB_PubInterior"
MAT_GROUND = "HB_GroundRoof"
MAT_GLASS = "HB_GlassLeaded"

ALL_MATS = (MAT_MASONRY, MAT_TIMBER, MAT_METAL, MAT_SIGN, MAT_INTERIOR, MAT_GROUND, MAT_GLASS)

# Band layouts (sum of pixel rows == 2048 for every sheet)
MASONRY_BANDS = {
    "BRICK":     (640, 1.80, 4.20, True),
    "STUCCO":    (448, 2.20, 4.80, True),
    "CLAPBOARD": (384, 1.50, 4.80, True),
    "SHINGLE":   (384, 1.60, 4.40, True),
    "COPING":    (192, 0.80, 6.00, False),
}
TIMBER_BANDS = {
    "DARK_OAK":     (512, 1.20, 4.80, True),
    "GREEN_TRIM":   (384, 1.00, 4.80, True),
    "BURGUNDY":     (384, 1.00, 4.80, True),
    "CANVAS_GREEN": (448, 1.40, 5.20, False),
    "PAINT":        (320, 1.00, 6.00, False),
}
METAL_BANDS = {
    "IRON":  (704, 1.20, 4.00, True),
    "BRASS": (640, 1.00, 4.00, True),
    "GALV":  (704, 1.80, 4.80, True),
}
GROUND_BANDS = {
    "CONC":      (640, 3.00, 6.00, True),
    "ASPH":      (512, 3.00, 6.00, True),
    "ROOF_MEMB": (512, 4.00, 8.00, True),
    "FOLIAGE":   (384, 1.40, 2.80, True),
}

def _build_rows(bands):
    y, out = 0, {}
    for k, b in bands.items():
        out[k] = (y, y + b[0])
        y += b[0]
    assert y == N, f"Band sum {y} != {N}"
    return out


MASONRY_ROWS = _build_rows(MASONRY_BANDS)
TIMBER_ROWS = _build_rows(TIMBER_BANDS)
METAL_ROWS = _build_rows(METAL_BANDS)
GROUND_ROWS = _build_rows(GROUND_BANDS)

# Signage atlas regions (x, y, w, h) in 2048x2048, y down
SIGN_REG = {
    "SIGN_MAIN":    (0, 0, 1024, 680),
    "FASCIA_PUB":   (0, 680, 2048, 220),
    "AWN_PUB":      (0, 900, 2048, 160),
    "AWN_BEER":     (0, 1060, 2048, 180),
    "AWN_SQ":       (0, 1240, 1536, 160),
    "PORTICO_SIGN": (1024, 0, 1024, 240),
    "CHALK_MENU":   (1024, 240, 512, 440),
    "FOR_LEASE":    (1536, 240, 512, 440),
    "PLAQUE_4534":  (1536, 1240, 512, 160),
    "GRILLE":       (0, 1400, 512, 512),
    "FLYER":        (512, 1400, 512, 512),
    "BLADE_SQ":     (1024, 1400, 512, 512),
    "EMIS_SWATCH":  (1536, 1400, 512, 512),
}
SWATCH_IDX = {k: i for i, k in enumerate(("warm", "amber", "gold", "lantern", "green", "red", "white", "cream"))}

# Interior atlas regions (x, y, w, h) in 2048x2048, y down
INT_REG = {
    "BACKBAR":      (0, 0, 2048, 640),
    "PUB_WALL":     (0, 640, 1408, 640),
    "DARTBOARD":    (1408, 640, 640, 640),
    "WOOD_FLOOR":   (0, 1280, 1024, 384),
    "CEIL_BEAM":    (1024, 1280, 1024, 384),
    "BEER_COOLER":  (0, 1664, 1024, 384),
    "OFFICE_BLIND": (1024, 1664, 1024, 384),
}

# ------------------------------------------------------------------------------------------------
# 4. Mesh Buckets & Degenerate / Duplicate Face Filter
# ------------------------------------------------------------------------------------------------
BUCKETS = {}
OBJ = "HorseBrass_Building"


class Bucket:
    def __init__(self):
        self.v, self.f, self.uv, self.c, self.s = [], [], [], [], []


def poly_normal(pts):
    nx = ny = nz = 0.0
    m = len(pts)
    for i in range(m):
        a = pts[i]
        b = pts[(i + 1) % m]
        nx += a[1] * b[2] - a[2] * b[1]
        ny += a[2] * b[0] - a[0] * b[2]
        nz += a[0] * b[1] - a[1] * b[0]
    return (nx, ny, nz)


def emit(mat, pts, uvs, col, faces=None, smooth=False):
    b = BUCKETS.setdefault((OBJ, mat), Bucket())
    base = len(b.v)
    npts = len(pts)
    if npts < 3:
        return
    b.v.extend((float(p[0]), float(p[1]), float(p[2])) for p in pts)
    b.uv.extend((float(q[0]), float(q[1])) for q in uvs)
    if isinstance(col[0], (int, float)):
        c4 = tuple(float(x) for x in col)
        b.c.extend([c4] * npts)
    else:
        b.c.extend(tuple(float(x) for x in c) for c in col)
    flist = faces if faces is not None else [tuple(range(npts))]
    for f in flist:
        if len(f) <= 4:
            qlist = (f,)
        else:
            qlist = tuple((f[0], f[k], f[k + 1]) for k in range(1, len(f) - 1))
        for q in qlist:
            if len(set(q)) != len(q):
                continue
            b.f.append(tuple(base + idx for idx in q))
            b.s.append(bool(smooth))


def clean_mesh_data(verts, faces, uvs, cols, smooths, mat_indices):
    """Filter degenerate (v0==v1|v1==v2|v0==v2 or zero-area) and duplicate faces before mesh.from_pydata()."""
    clean_f, clean_s, clean_m = [], [], []
    seen = set()
    dropped_degen = 0
    dropped_dup = 0
    for f, sm, mi in zip(faces, smooths, mat_indices):
        if len(f) < 3 or len(set(f)) != len(f):
            dropped_degen += 1
            continue
        # Triangulate quads if any edge is degenerate, or validate area
        n = poly_normal([verts[i] for i in f])
        if vlen(n) < 1e-7:
            dropped_degen += 1
            continue
        # Canonical key by quantized 3D positions + material so coplanar exact duplicates are also caught
        pos_key = tuple(sorted(
            (round(verts[i][0], 4), round(verts[i][1], 4), round(verts[i][2], 4))
            for i in f
        ))
        idx_key = tuple(sorted(f))
        if idx_key in seen or (pos_key, mi) in seen:
            dropped_dup += 1
            continue
        seen.add(idx_key)
        seen.add((pos_key, mi))
        clean_f.append(f)
        clean_s.append(sm)
        clean_m.append(mi)
    return verts, clean_f, uvs, cols, clean_s, clean_m, dropped_degen, dropped_dup


def _clip_poly(rows_data, t_vals, lo, hi):
    """Clip convex polygon rows [x,y,z,r,g,b,a,u] to lo <= t <= hi."""
    P, T = rows_data, t_vals
    for sgn, lim in ((1.0, lo), (-1.0, hi)):
        Q, q = [], []
        n = len(P)
        for i in range(n):
            j = (i + 1) % n
            a = sgn * (T[i] - lim)
            b = sgn * (T[j] - lim)
            if a >= 0.0:
                Q.append(P[i])
                q.append(T[i])
            if a * b < 0.0:
                k = a / (a - b)
                Q.append([P[i][m] + (P[j][m] - P[i][m]) * k for m in range(len(P[i]))])
                q.append(T[i] + (T[j] - T[i]) * k)
        P, T = Q, q
        if len(P) < 3:
            return [], []
    return P, T


def _band_face(bands, rows, mat, name, pts, col, out, axis, tr):
    _, hm, wm, rep = bands[name]
    y0, y1 = rows[name]
    pts = [v3(*p) for p in pts]
    n = poly_normal(pts)
    if vlen(n) < 2e-6:
        return
    if out is not None and vdot(n, out) < 0.0:
        pts = list(reversed(pts))
        n = vscl(n, -1.0)
        if not isinstance(col[0], (int, float)):
            col = list(reversed(col))
    n = unit(n)
    if axis is not None:
        ax = v3(*axis)
        s = unit(vsub(ax, vscl(n, vdot(ax, n))))
    elif abs(n[1]) > 0.8:
        s = (1.0, 0.0, 0.0)
    else:
        s = unit(vcross(UP, n))
    t_ax = vcross(n, s)
    S_u = [vdot(p, s) / wm for p in pts]
    off = math.floor(min(S_u))
    T_raw = [vdot(p, t_ax) for p in pts]
    cols = [col] * len(pts) if isinstance(col[0], (int, float)) else list(col)

    def vv(t):
        t = min(max(t, 0.0), 1.0)
        return 1.0 - (y1 - 2.0 - t * (y1 - y0 - 4.0)) / N

    if rep and tr is None:
        R = [[p[0], p[1], p[2], c[0], c[1], c[2], c[3], u - off] for p, c, u in zip(pts, cols, S_u)]
        T_sc = [t / hm for t in T_raw]
        k0 = math.floor(min(T_sc) + 1e-6)
        k1 = math.ceil(max(T_sc) - 1e-6)
        for k in range(k0, k1):
            P, q = _clip_poly(R, T_sc, float(k), float(k + 1))
            if len(P) >= 3 and vlen(poly_normal([(r[0], r[1], r[2]) for r in P])) > 2e-6:
                emit(
                    mat,
                    [(r[0], r[1], r[2]) for r in P],
                    [(r[7], vv(t - k)) for r, t in zip(P, q)],
                    [(r[3], r[4], r[5], r[6]) for r in P],
                )
    else:
        lo, hi = min(T_raw), max(T_raw)
        span = max(hi - lo, 1e-6)
        a, b = tr or (0.0, 1.0)
        emit(
            mat,
            pts,
            [(u - off, vv(a + (b - a) * (t - lo) / span)) for u, t in zip(S_u, T_raw)],
            cols,
        )


def M(name, pts, col=WHITE, out=None, axis=None, tr=None):
    _band_face(MASONRY_BANDS, MASONRY_ROWS, MAT_MASONRY, name, pts, col, out, axis, tr)


def W(name, pts, col=WHITE, out=None, axis=None, tr=None):
    _band_face(TIMBER_BANDS, TIMBER_ROWS, MAT_TIMBER, name, pts, col, out, axis, tr)


def MT(name, pts, col=WHITE, out=None, axis=None, tr=None):
    _band_face(METAL_BANDS, METAL_ROWS, MAT_METAL, name, pts, col, out, axis, tr)


def G(name, pts, col=WHITE, out=UP, axis=None, tr=None):
    _band_face(GROUND_BANDS, GROUND_ROWS, MAT_GROUND, name, pts, col, out, axis, tr)


def _region_quad(mat, reg_map, region, pts, col=WHITE, sub=(0.0, 0.0, 1.0, 1.0), out=None):
    pts = [v3(*p) for p in pts]
    if out is not None and vdot(poly_normal(pts), out) < 0.0:
        pts = list(reversed(pts))
    x, y, w, h = reg_map[region]
    m = 2.0
    u = lambda a: (x + m + (w - 2.0 * m) * a) / N
    v = lambda b: 1.0 - (y + h - m - (h - 2.0 * m) * b) / N
    uvs = [
        (u(sub[0]), v(sub[1])),
        (u(sub[2]), v(sub[1])),
        (u(sub[2]), v(sub[3])),
        (u(sub[0]), v(sub[3])),
    ]
    emit(mat, pts, uvs[:len(pts)], col)


def S(region, pts, col=WHITE, sub=(0.0, 0.0, 1.0, 1.0), out=None):
    _region_quad(MAT_SIGN, SIGN_REG, region, pts, col, sub, out)


def IN(region, pts, col=WHITE, sub=(0.0, 0.0, 1.0, 1.0), out=None):
    _region_quad(MAT_INTERIOR, INT_REG, region, pts, col, sub, out)


def EM(swatch, pts, out=None, faces=None, smooth=False, col=WHITE):
    pts = [v3(*p) for p in pts]
    if out is not None and vdot(poly_normal(pts), out) < 0.0:
        pts = list(reversed(pts))
    rx, ry, rw, rh = SIGN_REG["EMIS_SWATCH"]
    idx = SWATCH_IDX[swatch]
    col_i = idx % 4
    row_i = idx // 4
    cu = (rx + (col_i + 0.5) * (rw / 4.0)) / N
    cv = 1.0 - (ry + (row_i + 0.5) * (rh / 2.0)) / N
    emit(MAT_SIGN, pts, [(cu, cv)] * len(pts), col, faces, smooth)


def GLASS(pts, out=None):
    pts = [v3(*p) for p in pts]
    if out is not None and vdot(poly_normal(pts), out) < 0.0:
        pts = list(reversed(pts))
    uvs = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)][:len(pts)]
    if len(uvs) < len(pts):
        uvs += [(0.0, 0.0)] * (len(pts) - len(uvs))
    emit(MAT_GLASS, pts, uvs, WHITE)


_FN_MAP = {
    "BRICK": M, "STUCCO": M, "CLAPBOARD": M, "SHINGLE": M, "COPING": M,
    "DARK_OAK": W, "GREEN_TRIM": W, "BURGUNDY": W, "CANVAS_GREEN": W, "PAINT": W,
    "IRON": MT, "BRASS": MT, "GALV": MT,
    "CONC": G, "ASPH": G, "ROOF_MEMB": G, "FOLIAGE": G,
}
_BAND_INFO = {}
for _mat_name, _bmap, _rmap in (
    (MAT_MASONRY, MASONRY_BANDS, MASONRY_ROWS),
    (MAT_TIMBER, TIMBER_BANDS, TIMBER_ROWS),
    (MAT_METAL, METAL_BANDS, METAL_ROWS),
    (MAT_GROUND, GROUND_BANDS, GROUND_ROWS),
):
    for _bk, _bv in _bmap.items():
        _BAND_INFO[_bk] = (_mat_name, _bv, _rmap[_bk])


def box(band, c, size, col=WHITE, yaw=0.0, skip="", R=None):
    fn = _FN_MAP[band]
    Rm = rot_y(yaw) if R is None else R
    hx, hy, hz = size[0] * 0.5, size[1] * 0.5, size[2] * 0.5
    c = v3(*c)

    def q(sx, sy, sz):
        return vadd(c, mat_vec(Rm, (sx * hx, sy * hy, sz * hz)))

    sides = {
        "s": ((-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)),
        "n": ((1, -1, -1), (-1, -1, -1), (-1, 1, -1), (1, 1, -1)),
        "e": ((1, -1, 1), (1, -1, -1), (1, 1, -1), (1, 1, 1)),
        "w": ((-1, -1, -1), (-1, -1, 1), (-1, 1, 1), (-1, 1, -1)),
        "t": ((-1, 1, 1), (1, 1, 1), (1, 1, -1), (-1, 1, -1)),
        "b": ((-1, -1, -1), (1, -1, -1), (1, -1, 1), (-1, -1, 1)),
    }
    nrms = {
        "s": (0, 0, 1), "n": (0, 0, -1), "e": (1, 0, 0),
        "w": (-1, 0, 0), "t": (0, 1, 0), "b": (0, -1, 0),
    }
    for k, corners in sides.items():
        if k not in skip:
            ax = mat_vec(Rm, (1, 0, 0)) if k in "tb" else None
            fn(band, [q(*a) for a in corners], col, out=mat_vec(Rm, nrms[k]), axis=ax)


def beam(band, a, b, w, h, col=WHITE, ends=False):
    a, b = v3(*a), v3(*b)
    d = unit(vsub(b, a))
    ref = UP if abs(d[1]) < 0.95 else (1.0, 0.0, 0.0)
    s = unit(vcross(d, ref))
    u = vcross(s, d)
    L = vlen(vsub(b, a))
    if L < 1e-5:
        return
    mid = vscl(vadd(a, b), 0.5)
    box(band, mid, (w, h, L), col, skip="" if ends else "ns", R=mat_cols(s, u, vscl(d, -1.0)))


def cyl(band, a, b, r0, r1, seg=8, col=WHITE, cap=True, cap0=False, sw=None):
    a, b = v3(*a), v3(*b)
    w = unit(vsub(b, a))
    ref = (1.0, 0.0, 0.0) if abs(w[0]) < 0.9 else UP
    u = unit(vcross(ref, w))
    v = vcross(w, u)

    def ring(c, r):
        pts = []
        for i in range(seg):
            ang = 2.0 * math.pi * i / seg
            pts.append(vadd(c, vadd(vscl(u, r * math.cos(ang)), vscl(v, r * math.sin(ang)))))
        return pts

    A = ring(a, r0) if r0 > 0 else []
    C = ring(b, r1) if r1 > 0 else []
    if r1 <= 0.0:
        P = A + [b]
        fs = [(i, (i + 1) % seg, seg) for i in range(seg)]
    elif r0 <= 0.0:
        P = C + [a]
        fs = [(seg, (i + 1) % seg, i) for i in range(seg)]
    else:
        P = A + C
        fs = [(i, (i + 1) % seg, seg + (i + 1) % seg, seg + i) for i in range(seg)]

    if sw:
        EM(sw, P, faces=fs, smooth=True, col=col)
    else:
        mat_name, bval, (y0, y1) = _BAND_INFO[band]
        wm = bval[2]
        ys = (1.0 - (y1 - 3.0) / N, 1.0 - (y0 + 3.0) / N)
        per = 2.0 * math.pi * max(r0, r1) / wm
        uvs = [(abs(2.0 * (i % seg) / seg - 1.0) * per * 0.5, ys[min(1, i // seg)]) for i in range(len(P))]
        emit(mat_name, P, uvs, col, fs, smooth=True)

    for ok, pts_r, rad, dvec in ((cap, C, r1, w), (cap0, A, r0, vscl(w, -1.0))):
        if ok and rad > 0.0:
            if sw:
                EM(sw, pts_r, out=dvec, col=col)
            else:
                _FN_MAP[band](band, pts_r, col, out=dvec)


class Wall:
    """p0 -> p1 runs left-to-right as seen from outside; u along wall, v world Y, d outward."""
    def __init__(self, p0, p1):
        self.o = (float(p0[0]), 0.0, float(p0[1]))
        dx, dz = float(p1[0] - p0[0]), float(p1[1] - p0[1])
        self.L = math.hypot(dx, dz)
        self.u = (dx / self.L, 0.0, dz / self.L)
        self.n = (-self.u[2], 0.0, self.u[0])

    def p(self, u, v, d=0.0):
        return (
            self.o[0] + self.u[0] * u + self.n[0] * d,
            float(v),
            self.o[2] + self.u[2] * u + self.n[2] * d,
        )

    def r(self, u0, u1, v0, v1, d=0.0):
        return [self.p(u0, v0, d), self.p(u1, v0, d), self.p(u1, v1, d), self.p(u0, v1, d)]

    def q(self, band, u0, u1, v0, v1, d=0.0, col=WHITE, tr=None, flip=False):
        pts = self.r(u0, u1, v0, v1, d)
        out = vscl(self.n, -1.0) if flip else self.n
        _FN_MAP[band](band, pts, col, out=out, axis=self.u, tr=tr)

    def b(self, band, u0, u1, v0, v1, d0, d1, col=WHITE, ends=True, top=True, bottom=False, back=False):
        fn = _FN_MAP[band]
        self.q(band, u0, u1, v0, v1, d1, col)
        if back:
            self.q(band, u0, u1, v0, v1, d0, mul(col, 0.85), flip=True)
        if ends:
            for u, o in ((u0, vscl(self.u, -1.0)), (u1, self.u)):
                fn(band, [self.p(u, v0, d0), self.p(u, v0, d1), self.p(u, v1, d1), self.p(u, v1, d0)], mul(col, 0.92), out=o)
        if top:
            fn(band, [self.p(u0, v1, d1), self.p(u1, v1, d1), self.p(u1, v1, d0), self.p(u0, v1, d0)], col, out=UP, axis=self.u)
        if bottom:
            fn(band, [self.p(u0, v0, d1), self.p(u1, v0, d1), self.p(u1, v0, d0), self.p(u0, v0, d0)], mul(col, 0.78), out=(0, -1, 0), axis=self.u)

    def run(self, band, prof, e0, e1, col=WHITE, u0=0.0, u1=None):
        u1 = self.L if u1 is None else u1
        fn = _FN_MAP[band]
        for (d0, v0), (d1, v1) in zip(prof, prof[1:]):
            pts = [
                self.p(u0 - d0 * e0, v0, d0),
                self.p(u1 + d0 * e1, v0, d0),
                self.p(u1 + d1 * e1, v1, d1),
                self.p(u0 - d1 * e0, v1, d1),
            ]
            fn(band, pts, col, axis=self.u)

    def dem_at(self, u, d=0.4):
        pt = self.p(u, 0.0, d)
        return dem(pt[0], pt[2])


# Perimeter walls on exact surveyed polygon 1S2E06BB-9702-B3
W_S_E = Wall(V0, V1)       # South rear (east section, 29.07 m)
W_E = Wall(V1, V2)         # East side (22.92 m)
W_N = Wall(V2, V3)         # North MAIN SE BELMONT FRONTAGE (33.38 m; u=0 East 4534 -> u=33.38 West 4520)
W_W1 = Wall(V3, V4)        # West side north section (15.71 m)
W_W_STEP = Wall(V4, V5)    # West notch north face (0.80 m)
W_W2 = Wall(V5, V6)        # West side south section (7.09 m)
W_S_W = Wall(V6, V0)       # South rear (west section, 5.66 m)

# ------------------------------------------------------------------------------------------------
# 5. Physics Markers Hierarchy (HorseBrass_Markers)
# ------------------------------------------------------------------------------------------------
MARK = []


def mark(kind, pos, R=None, scale=(1.0, 1.0, 1.0)):
    Rm = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)) if R is None else R
    MARK.append((f"{kind}_{len(MARK):03d}", v3(*pos), Rm, v3(*scale)))


def solid_wall(w, u0, u1, v0, v1, d0, d1, kind="BOX"):
    c = w.p(0.5 * (u0 + u1), 0.5 * (v0 + v1), 0.5 * (d0 + d1))
    mark(kind, c, mat_cols(w.u, UP, w.n), (max(0.08, u1 - u0), max(0.08, v1 - v0), max(0.08, d1 - d0)))


# ------------------------------------------------------------------------------------------------
# 6. Architectural Helpers (Windows, Doors, Tudor Framing, Awnings, Lanterns, Portico)
# ------------------------------------------------------------------------------------------------
def leaded_pub_window(w, u0, u1, v_sill, v_head, n_panes=3, d_glass=-0.16):
    """Recessed Tudor pub storefront window: brick bulkhead, green/burgundy frame, 3D leaded diamond & transom muntins."""
    # Red brick bulkhead below window down to buried foundation
    w.q("BRICK", u0, u1, Y_FOUND, v_sill - 0.14, 0.0, BRICK_TINT)
    # Burgundy painted dado panel band + dark British green projecting timber sill
    w.b("BURGUNDY", u0, u1, v_sill - 0.24, v_sill - 0.08, -0.02, 0.04, WHITE, ends=False, bottom=True)
    w.b("GREEN_TRIM", u0 - 0.04, u1 + 0.04, v_sill - 0.08, v_sill, -0.22, 0.10, WHITE, bottom=True)
    # Recessed reveal jambs & soffit (dark oak / racing green)
    for u, o in ((u0, w.u), (u1, vscl(w.u, -1.0))):
        W("GREEN_TRIM", [w.p(u, v_sill, 0.02), w.p(u, v_sill, d_glass - 0.04), w.p(u, v_head, d_glass - 0.04), w.p(u, v_head, 0.02)], WHITE, out=o)
    W("GREEN_TRIM", [w.p(u0, v_head, 0.02), w.p(u1, v_head, 0.02), w.p(u1, v_head, d_glass - 0.04), w.p(u0, v_head, d_glass - 0.04)], mul(WHITE, 0.85), out=(0, -1, 0))
    # Heavy dark-oak lintel beam above window
    w.b("DARK_OAK", u0 - 0.08, u1 + 0.08, v_head, v_head + 0.18, -0.18, 0.08, WHITE, bottom=True)
    # Clear glazing pane recessed at d_glass (double-sided BLEND so interior bar/booths/dartboard glow through!)
    GLASS(w.r(u0 + 0.05, u1 - 0.05, v_sill + 0.05, v_head - 0.05, d_glass), w.n)
    # Outer dark-green mullions & burgundy transom bar
    v_trans = v_head - 0.50
    w.b("BURGUNDY", u0, u1, v_trans - 0.035, v_trans + 0.035, d_glass - 0.02, d_glass + 0.05, WHITE, ends=False, bottom=True)
    step = (u1 - u0) / n_panes
    for i in range(n_panes + 1):
        u = u0 + i * step
        a = max(u0, u - 0.032)
        b = min(u1, u + 0.032)
        w.b("GREEN_TRIM", a, b, v_sill, v_head, d_glass - 0.03, d_glass + 0.055, WHITE, top=False)
    # Crisp 3D wrought-iron leaded-glass muntin grid + diagonal Tudor diamond cames in upper transom lights
    for i in range(n_panes):
        pa, pb = u0 + i * step + 0.04, u0 + (i + 1) * step - 0.04
        pm = 0.5 * (pa + pb)
        # Main lower light: thin central vertical + 2 horizontal leaded bars (keeps interior view super clear!)
        w.b("IRON", pm - 0.010, pm + 0.010, v_sill + 0.04, v_trans - 0.03, d_glass + 0.008, d_glass + 0.022, IRON_BLK, ends=False, top=False)
        for frac in (0.34, 0.68):
            vh = v_sill + (v_trans - v_sill) * frac
            w.b("IRON", pa, pb, vh - 0.010, vh + 0.010, d_glass + 0.008, d_glass + 0.022, IRON_BLK, ends=False, top=False)
        # Upper transom: crisp Tudor diamond leaded lattice + subtle amber glow glass bar
        vm = 0.5 * (v_trans + v_head)
        beam("IRON", w.p(pa, v_trans + 0.04, d_glass + 0.018), w.p(pm, v_head - 0.04, d_glass + 0.018), 0.016, 0.016, IRON_BLK)
        beam("IRON", w.p(pm, v_head - 0.04, d_glass + 0.018), w.p(pb, v_trans + 0.04, d_glass + 0.018), 0.016, 0.016, IRON_BLK)
        beam("IRON", w.p(pa, v_head - 0.04, d_glass + 0.018), w.p(pm, v_trans + 0.04, d_glass + 0.018), 0.016, 0.016, IRON_BLK)
        beam("IRON", w.p(pm, v_trans + 0.04, d_glass + 0.018), w.p(pb, v_head - 0.04, d_glass + 0.018), 0.016, 0.016, IRON_BLK)
        # Warm brass leaded-glass diamond accent emblem in transom center
        EM("amber", [w.p(pm, vm - 0.07, d_glass + 0.005), w.p(pm + 0.06, vm, d_glass + 0.005), w.p(pm, vm + 0.07, d_glass + 0.005), w.p(pm - 0.06, vm, d_glass + 0.005)], out=w.n)


def upper_sash_window(w, u0, u1, v0, v1, paired=False, frame_col=OFFWHITE, lease_sign=False):
    """2nd-story 6-over-6 multi-pane window matching bldg_1S2E06BB-9702-B3.jpg, with brick rowlock sill & lit interior."""
    d_rec = -0.14
    # Projecting brick rowlock sill
    w.b("BRICK", u0 - 0.05, u1 + 0.05, v0 - 0.11, v0, -0.10, 0.06, BRICK_DARK, bottom=True)
    # Recessed masonry reveals
    for u, o in ((u0, w.u), (u1, vscl(w.u, -1.0))):
        M("BRICK", [w.p(u, v0, 0.0), w.p(u, v0, d_rec), w.p(u, v1, d_rec), w.p(u, v1, 0.0)], BRICK_DARK, out=o)
    M("BRICK", [w.p(u0, v1, 0.0), w.p(u1, v1, 0.0), w.p(u1, v1, d_rec), w.p(u0, v1, d_rec)], BRICK_DARK, out=(0, -1, 0))
    # Back lit office room blinds right behind glass (so window is never solid wall or dead black!)
    IN("OFFICE_BLIND", w.r(u0 + 0.04, u1 - 0.04, v0 + 0.04, v1 - 0.04, d_rec - 0.18), out=w.n)
    if lease_sign:
        S("FOR_LEASE", w.r(u0 + 0.14, u1 - 0.14, v0 + 0.16, v1 - 0.34, d_rec - 0.05), out=w.n)
    GLASS(w.r(u0 + 0.04, u1 - 0.04, v0 + 0.04, v1 - 0.04, d_rec + 0.01), w.n)
    # Outer white casing + meeting rails + 6-over-6 muntins
    sashes = [(u0, 0.5 * (u0 + u1)), (0.5 * (u0 + u1), u1)] if paired else [(u0, u1)]
    for sa, sb in sashes:
        w.b("PAINT", sa, sa + 0.055, v0, v1, d_rec, d_rec + 0.055, frame_col, top=False)
        w.b("PAINT", sb - 0.055, sb, v0, v1, d_rec, d_rec + 0.055, frame_col, top=False)
        w.b("PAINT", sa, sb, v0, v0 + 0.055, d_rec, d_rec + 0.055, frame_col, ends=False)
        w.b("PAINT", sa, sb, v1 - 0.055, v1, d_rec, d_rec + 0.055, frame_col, ends=False, bottom=True)
        vm = 0.5 * (v0 + v1)
        w.b("PAINT", sa + 0.04, sb - 0.04, vm - 0.025, vm + 0.025, d_rec + 0.01, d_rec + 0.05, frame_col, ends=False, bottom=True)
        # Muntins (2 vertical per sash, 1 horizontal per half)
        for frac in (0.33, 0.67):
            mu = sa + (sb - sa) * frac
            w.b("PAINT", mu - 0.012, mu + 0.012, v0 + 0.04, v1 - 0.04, d_rec + 0.015, d_rec + 0.032, frame_col, ends=False, top=False)
        for vh in (v0 + 0.25 * (v1 - v0), v0 + 0.75 * (v1 - v0)):
            w.b("PAINT", sa + 0.04, sb - 0.04, vh - 0.012, vh + 0.012, d_rec + 0.015, d_rec + 0.032, frame_col, ends=False, top=False)


def carriage_lantern(w, u, v, d=0.0):
    """Wrought-iron English pub wall-mounted carriage lantern with glowing amber glass core."""
    # Backplate + scrolled bracket arm
    w.b("IRON", u - 0.06, u + 0.06, v - 0.14, v + 0.14, d, d + 0.03, IRON_BLK, bottom=True)
    beam("IRON", w.p(u, v + 0.08, d + 0.02), w.p(u, v + 0.08, d + 0.26), 0.025, 0.025, IRON_BLK, True)
    beam("IRON", w.p(u, v - 0.08, d + 0.02), w.p(u, v + 0.06, d + 0.18), 0.020, 0.020, IRON_BLK)
    # Lantern cage (glowing amber core + iron cap & finial)
    c_bot = w.p(u, v - 0.16, d + 0.24)
    c_top = w.p(u, v + 0.06, d + 0.24)
    cyl("IRON", c_bot, c_top, 0.075, 0.095, 6, WHITE, cap=False, sw="lantern")
    cyl("IRON", c_top, w.p(u, v + 0.16, d + 0.24), 0.125, 0.018, 6, IRON_BLK, cap=True, cap0=True)
    cyl("IRON", w.p(u, v - 0.21, d + 0.24), c_bot, 0.025, 0.080, 6, IRON_BLK, cap=True, cap0=True)


def awning_shed(w, u0, u1, v_top, v_eave, v_val, proj, reg_valance, col=WHITE, scalloped=False):
    """3D sloped dark-green canvas shed awning with sagged ribs, side gussets, and lettered valance."""
    n = max(2, round((u1 - u0) / 1.8))
    step = (u1 - u0) / n
    for i in range(n):
        a, b = u0 + i * step, u0 + (i + 1) * step
        m = 0.5 * (a + b)
        sag = 0.022
        for xa, xb, sa, sb in ((a, m, 0.0, sag), (m, b, sag, 0.0)):
            vm_a = 0.5 * (v_eave + v_top) - sa
            vm_b = 0.5 * (v_eave + v_top) - sb
            W("CANVAS_GREEN", [w.p(xa, v_eave, proj), w.p(xb, v_eave, proj), w.p(xb, vm_b, proj * 0.5), w.p(xa, vm_a, proj * 0.5)], col, out=vadd(w.n, UP))
            W("CANVAS_GREEN", [w.p(xa, vm_a, proj * 0.5), w.p(xb, vm_b, proj * 0.5), w.p(xb, v_top, 0.02), w.p(xa, v_top, 0.02)], mul(col, 0.94), out=vadd(w.n, UP))
    # Underside canvas
    W("CANVAS_GREEN", [w.p(u0, v_eave, proj - 0.015), w.p(u1, v_eave, proj - 0.015), w.p(u1, v_top - 0.015, 0.02), w.p(u0, v_top - 0.015, 0.02)], mul(col, 0.55), out=vsub((0, -1, 0), w.n))
    # Side triangular gussets
    for u, o in ((u0, vscl(w.u, -1.0)), (u1, w.u)):
        W("CANVAS_GREEN", [w.p(u, v_val, proj), w.p(u, v_eave, proj), w.p(u, v_top, 0.02), w.p(u, v_eave - 0.06, 0.02)], mul(col, 0.85), out=o)
    # Front lettered valance + inner backing
    S(reg_valance, w.r(u0, u1, v_val, v_eave, proj + 0.008), out=w.n)
    W("CANVAS_GREEN", w.r(u0, u1, v_val, v_eave, proj - 0.012), mul(col, 0.55), out=vscl(w.n, -1.0))
    # Optional English pub burgundy/gold scalloped trim tabs below valance
    if scalloped:
        ns = max(6, round((u1 - u0) / 0.32))
        sw = (u1 - u0) / ns
        for i in range(ns):
            sa = u0 + i * sw
            sb = sa + sw
            sm = 0.5 * (sa + sb)
            W("BURGUNDY", [w.p(sa + 0.01, v_val, proj + 0.009), w.p(sm, v_val - 0.075, proj + 0.009), w.p(sb - 0.01, v_val, proj + 0.009)], WHITE, out=w.n)


def shrub_cluster(cx, y_base, cz, rx, ry, rz, seed=1):
    """Sculpted multi-lobe boxwood shrub bush (organic, low-poly)."""
    g = random.Random(seed)
    lobes = 4
    for i in range(lobes):
        ang = 2.0 * math.pi * i / lobes + g.uniform(-0.3, 0.3)
        ox = math.cos(ang) * rx * 0.35
        oz = math.sin(ang) * rz * 0.35
        r_b = max(0.18, min(rx, rz) * g.uniform(0.52, 0.72))
        h_b = ry * g.uniform(0.75, 1.05)
        col = HEDGE_GRN if i % 2 == 0 else HEDGE_LT
        cyl("FOLIAGE", (cx + ox, y_base, cz + oz), (cx + ox, y_base + h_b * 0.55, cz + oz), r_b * 0.85, r_b, 6, col, cap=False)
        cyl("FOLIAGE", (cx + ox, y_base + h_b * 0.55, cz + oz), (cx + ox, y_base + h_b, cz + oz), r_b, r_b * 0.32, 6, mul(col, 1.08), cap=True)


# ------------------------------------------------------------------------------------------------
# 7. North Street Frontage (SE Belmont St: Horse Brass Pub + Old Belmont Square + Adjacent Bays)
# ------------------------------------------------------------------------------------------------
def build_north_front():
    global OBJ
    OBJ = "HorseBrass_Building"
    w = W_N
    L = w.L  # 33.375 m: u=0 (East, 4534) -> u=33.375 (West, 4520)

    # =========================================================================
    # A. EAST WING: THE HORSE BRASS PUB (4534 SE Belmont St, u = 0.0 .. 16.5 m)
    #    English Tudor half-timbered stucco & brick storefront + leaded windows
    # =========================================================================
    v_sill_pub = F_PUB + 0.78
    v_head_pub = F_PUB + 2.98
    v_fascia0 = v_head_pub + 0.16
    v_fascia1 = Y_BELT + 0.08

    # Masonry piers framing the pub bays (red brick lower + cream Tudor stucco upper ground floor)
    pub_piers = ((0.0, 1.15), (4.65, 5.40), (8.95, 9.45), (11.75, 12.25), (15.65, 16.50))
    for a, b in pub_piers:
        w.q("BRICK", a, b, Y_FOUND, v_sill_pub, 0.0, BRICK_TINT)
        w.q("STUCCO", a, b, v_sill_pub, v_fascia0, 0.0, STUCCO_TINT)
        # Heavy dark-oak vertical half-timber posts & base plate
        w.b("DARK_OAK", a, a + 0.14, F_PUB - 0.15, v_fascia0, -0.02, 0.075, WHITE, top=False)
        w.b("DARK_OAK", b - 0.14, b, F_PUB - 0.15, v_fascia0, -0.02, 0.075, WHITE, top=False)
        w.b("DARK_OAK", a, b, v_sill_pub - 0.07, v_sill_pub + 0.07, -0.02, 0.085, WHITE, ends=False, bottom=True)
        # Diagonal Tudor half-timber braces inside wider piers
        if b - a > 0.70:
            pm = 0.5 * (a + b)
            beam("DARK_OAK", w.p(a + 0.10, v_sill_pub + 0.08, 0.04), w.p(pm, v_head_pub - 0.15, 0.04), 0.10, 0.07, WHITE)
            beam("DARK_OAK", w.p(b - 0.10, v_sill_pub + 0.08, 0.04), w.p(pm, v_head_pub - 0.15, 0.04), 0.10, 0.07, WHITE)
            w.b("DARK_OAK", a + 0.12, b - 0.12, 0.5 * (v_sill_pub + v_head_pub) - 0.05, 0.5 * (v_sill_pub + v_head_pub) + 0.05, -0.01, 0.065, WHITE, ends=False)

    # 3 Wide Leaded-Glass Pub Storefront Windows (real apertures into glowing pub interior!)
    leaded_pub_window(w, 1.15, 4.65, v_sill_pub, v_head_pub, n_panes=3)
    leaded_pub_window(w, 5.40, 8.95, v_sill_pub, v_head_pub, n_panes=3)
    leaded_pub_window(w, 12.25, 15.65, v_sill_pub, v_head_pub, n_panes=3)

    # Recessed Horse Brass Pub Entry Vestibule (u = 9.45 .. 11.75)
    eu0, eu1 = 9.45, 11.75
    edepth = 0.92
    walk_pub = w.dem_at(0.5 * (eu0 + eu1), 0.5) + WALK_LIFT
    # Vestibule side cheeks (dark oak paneling + racing green trim) & soffit
    for u, o in ((eu0, w.u), (eu1, vscl(w.u, -1.0))):
        W("DARK_OAK", [w.p(u, Y_FOUND, 0.0), w.p(u, Y_FOUND, -edepth), w.p(u, v_head_pub, -edepth), w.p(u, v_head_pub, 0.0)], WHITE, out=o)
        # Molded burgundy trim molding strip inside reveal
        W("BURGUNDY", [w.p(u, F_PUB + 1.05, -0.04), w.p(u, F_PUB + 1.05, -edepth + 0.04), w.p(u, F_PUB + 1.14, -edepth + 0.04), w.p(u, F_PUB + 1.14, -0.04)], WHITE, out=o)
    W("DARK_OAK", [w.p(eu0, v_head_pub, 0.0), w.p(eu1, v_head_pub, 0.0), w.p(eu1, v_head_pub, -edepth), w.p(eu0, v_head_pub, -edepth)], mul(WHITE, 0.72), out=(0, -1, 0))
    # Warm glowing recessed ceiling lamp inside pub vestibule
    EM("warm", [w.p(eu0 + 0.80, v_head_pub - 0.01, -0.25), w.p(eu1 - 0.80, v_head_pub - 0.01, -0.25), w.p(eu1 - 0.80, v_head_pub - 0.01, -0.68), w.p(eu0 + 0.80, v_head_pub - 0.01, -0.68)], out=(0, -1, 0))
    # Brick entry landing & single brick step down to sidewalk
    M("BRICK", [w.p(eu0, F_PUB, 0.05), w.p(eu1, F_PUB, 0.05), w.p(eu1, F_PUB, -edepth), w.p(eu0, F_PUB, -edepth)], BRICK_DARK, out=UP)
    w.b("BRICK", eu0 - 0.08, eu1 + 0.08, Y_FOUND, F_PUB, -0.04, 0.14, BRICK_DARK, top=True)
    w.b("BRICK", eu0 - 0.14, eu1 + 0.14, Y_FOUND, 0.5 * (walk_pub + F_PUB), 0.14, 0.44, BRICK_TINT, top=True)
    # Heavy English double timber pub doors with leaded upper glass, brass kickplates & push bars
    d_top = F_PUB + 2.24
    dm = 0.5 * (eu0 + eu1)
    w.b("GREEN_TRIM", eu0, eu1, d_top, d_top + 0.09, -edepth - 0.04, -edepth + 0.05, WHITE, ends=False, bottom=True)
    # Leaded transom window above doors
    GLASS(w.r(eu0 + 0.06, eu1 - 0.06, d_top + 0.09, v_head_pub - 0.05, -edepth), w.n)
    for k in range(1, 4):
        tu = eu0 + (eu1 - eu0) * k / 4.0
        w.b("IRON", tu - 0.012, tu + 0.012, d_top + 0.09, v_head_pub - 0.05, -edepth + 0.008, -edepth + 0.025, IRON_BLK, ends=False, top=False)
    for la, lb in ((eu0 + 0.06, dm - 0.02), (dm + 0.02, eu1 - 0.06)):
        # Solid lower paneled oak door leaf + burgundy recess panel
        w.b("DARK_OAK", la, lb, F_PUB + 0.01, F_PUB + 1.06, -edepth - 0.05, -edepth + 0.02, WHITE, top=False)
        w.b("BURGUNDY", la + 0.12, lb - 0.12, F_PUB + 0.34, F_PUB + 0.94, -edepth + 0.01, -edepth + 0.04, WHITE, bottom=True)
        # Brass kickplate + horizontal brass push bar
        w.b("BRASS", la + 0.04, lb - 0.04, F_PUB + 0.02, F_PUB + 0.24, -edepth + 0.02, -edepth + 0.032, BRASS, ends=False)
        w.b("BRASS", la + 0.10, lb - 0.10, F_PUB + 1.02, F_PUB + 1.08, -edepth + 0.03, -edepth + 0.085, BRASS, bottom=True)
        # Upper glazed stiles & leaded window pane
        w.b("DARK_OAK", la, la + 0.11, F_PUB + 1.06, d_top, -edepth - 0.05, -edepth + 0.02, WHITE, top=False)
        w.b("DARK_OAK", lb - 0.11, lb, F_PUB + 1.06, d_top, -edepth - 0.05, -edepth + 0.02, WHITE, top=False)
        w.b("DARK_OAK", la + 0.11, lb - 0.11, d_top - 0.11, d_top, -edepth - 0.05, -edepth + 0.02, WHITE, ends=False, bottom=True)
        GLASS(w.r(la + 0.11, lb - 0.11, F_PUB + 1.06, d_top - 0.11, -edepth - 0.01), w.n)
        lm = 0.5 * (la + lb)
        beam("IRON", w.p(la + 0.12, F_PUB + 1.08, -edepth + 0.005), w.p(lb - 0.12, d_top - 0.12, -edepth + 0.005), 0.016, 0.016, IRON_BLK)
        beam("IRON", w.p(lb - 0.12, F_PUB + 1.08, -edepth + 0.005), w.p(la + 0.12, d_top - 0.12, -edepth + 0.005), 0.016, 0.016, IRON_BLK)
    mark("SILL", w.p(dm, F_PUB, 0.0), mat_cols(w.u, UP, w.n), (eu1 - eu0, 1.0, 1.0))

    # Tudor header beam & storefront fascia zone (u = 0.0 .. 16.5)
    w.b("DARK_OAK", 0.0, 16.50, v_fascia0 - 0.04, v_fascia1, -0.14, 0.10, WHITE, bottom=True)
    w.b("GREEN_TRIM", 0.0, 16.50, v_fascia1, v_fascia1 + 0.12, -0.05, 0.18, WHITE, bottom=True)
    w.b("BURGUNDY", 0.0, 16.50, v_fascia0 - 0.08, v_fascia0 - 0.02, -0.04, 0.13, WHITE, ends=False, bottom=True)

    # =========================================================================
    # B. CENTRAL PORTICO: OLD BELMONT SQUARE BREEZEWAY (u = 16.5 .. 21.4 m)
    #    Directly from bldg_1S2E06BB-9702-B3.jpg (left side) & B1.jpg:
    #    White lap-sided projecting gable pavilion, classical pediment, fluted pilasters,
    #    wrought-iron fence & arched gate, louvered gable vent!
    # =========================================================================
    pu0, pu1 = 16.50, 21.40
    pm = 0.5 * (pu0 + pu1)
    p_proj = 0.72
    open0, open1 = pu0 + 1.18, pu1 - 1.18  # 2.54 m wide breezeway opening
    walk_port = w.dem_at(pm, 0.8) + WALK_LIFT
    v_port_ent = F_WEST + 3.15
    v_ped_base = v_port_ent + 0.45
    v_ped_peak = v_ped_base + 1.05

    # Projecting white clapboard side walls of portico (ground + 2nd story up to gable)
    for u, o in ((pu0, vscl(w.u, -1.0)), (pu1, w.u)):
        M("CLAPBOARD", [w.p(u, Y_FOUND, 0.0), w.p(u, Y_FOUND, p_proj), w.p(u, Y_CORN + 1.20, p_proj), w.p(u, Y_CORN + 1.20, 0.0)], OFFWHITE, out=o)
    # Ground floor portico front cheeks with classical white fluted pilasters
    for a, b in ((pu0, open0), (open1, pu1)):
        w.q("CLAPBOARD", a, b, Y_FOUND, v_port_ent, p_proj, OFFWHITE)
        # Fluted pilaster shafts + capitals + plinth bases
        w.b("PAINT", a + 0.14, b - 0.14, Y_FOUND, walk_port + 0.45, p_proj, p_proj + 0.11, OFFWHITE)
        w.b("PAINT", a + 0.22, b - 0.22, walk_port + 0.45, v_port_ent - 0.18, p_proj, p_proj + 0.08, CREAM, top=False)
        w.b("PAINT", a + 0.12, b - 0.12, v_port_ent - 0.18, v_port_ent, p_proj, p_proj + 0.14, OFFWHITE, bottom=True)
    # Recessed dark breezeway alcove + floor + glowing passage backdrop
    bdepth = 1.65
    for u, o in ((open0, w.u), (open1, vscl(w.u, -1.0))):
        W("PAINT", [w.p(u, Y_FOUND, p_proj), w.p(u, Y_FOUND, -bdepth), w.p(u, v_port_ent, -bdepth), w.p(u, v_port_ent, p_proj)], CREAM, out=o)
    W("PAINT", [w.p(open0, v_port_ent, p_proj), w.p(open1, v_port_ent, p_proj), w.p(open1, v_port_ent, -bdepth), w.p(open0, v_port_ent, -bdepth)], mul(CREAM, 0.78), out=(0, -1, 0))
    G("CONC", [w.p(open0, walk_port + 0.03, p_proj + 0.2), w.p(open1, walk_port + 0.03, p_proj + 0.2), w.p(open1, walk_port + 0.03, -bdepth), w.p(open0, walk_port + 0.03, -bdepth)], CONC_TINT, out=UP)
    # Lit courtyard doors at back of breezeway
    W("DARK_OAK", w.r(open0, open1, walk_port + 0.03, v_port_ent, -bdepth), WHITE, out=w.n)
    EM("warm", w.r(open0 + 0.45, open1 - 0.45, walk_port + 0.90, v_port_ent - 0.35, -bdepth + 0.02), out=w.n)
    # Black wrought-iron breezeway gate & flanking fence pickets (visible in bldg_1S2E06BB-9702-B3.jpg!)
    for i in range(11):
        gu = open0 + 0.14 + (open1 - open0 - 0.28) * i / 10.0
        if abs(gu - pm) < 0.42:
            continue  # open walk-through gateway in center
        cyl("IRON", w.p(gu, walk_port + 0.03, p_proj - 0.06), w.p(gu, walk_port + 2.05, p_proj - 0.06), 0.015, 0.015, 5, IRON_BLK)
    for vy in (walk_port + 0.28, walk_port + 1.98):
        w.b("IRON", open0, pm - 0.42, vy - 0.02, vy + 0.02, p_proj - 0.08, p_proj - 0.04, IRON_BLK)
        w.b("IRON", pm + 0.42, open1, vy - 0.02, vy + 0.02, p_proj - 0.08, p_proj - 0.04, IRON_BLK)
    mark("SILL", w.p(pm, walk_port + 0.03, p_proj * 0.5), mat_cols(w.u, UP, w.n), (open1 - open0, 1.0, 1.0))

    # Classical triangular portico entablature & pediment over breezeway
    w.b("COPING", pu0 - 0.08, pu1 + 0.08, v_port_ent, v_ped_base, p_proj - 0.05, p_proj + 0.18, OFFWHITE, bottom=True)
    # Triangular tympanum + raking cornice
    M("CLAPBOARD", [w.p(pu0, v_ped_base, p_proj + 0.02), w.p(pu1, v_ped_base, p_proj + 0.02), w.p(pm, v_ped_peak, p_proj + 0.02)], OFFWHITE, out=w.n)
    beam("COPING", w.p(pu0 - 0.12, v_ped_base - 0.02, p_proj + 0.14), w.p(pm, v_ped_peak + 0.08, p_proj + 0.14), 0.18, 0.16, OFFWHITE, True)
    beam("COPING", w.p(pu1 + 0.12, v_ped_base - 0.02, p_proj + 0.14), w.p(pm, v_ped_peak + 0.08, p_proj + 0.14), 0.18, 0.16, OFFWHITE, True)
    # Upper white clapboard 2nd-story gable wall rising above mansard to Y_GABLE_PEAK (matches photo!)
    w.q("CLAPBOARD", pu0, pu1, v_ped_base, Y_CORN + 1.20, p_proj, OFFWHITE)
    M("CLAPBOARD", [w.p(pu0, Y_CORN + 1.20, p_proj), w.p(pu1, Y_CORN + 1.20, p_proj), w.p(pm, Y_GABLE_PEAK, p_proj)], OFFWHITE, out=w.n)
    # Tall louvered wooden attic vent in the white clapboard gable (exact detail from photo top-left!)
    w.b("PAINT", pm - 0.65, pm + 0.65, Y_CORN + 0.35, Y_CORN + 2.35, p_proj, p_proj + 0.07, OFFWHITE, bottom=True)
    S("GRILLE", w.r(pm - 0.56, pm + 0.56, Y_CORN + 0.44, Y_CORN + 2.26, p_proj + 0.076), mul(OFFWHITE, 0.88), out=w.n)
    # Gable roof slopes returning back into building roof
    g_back = -3.80
    for side_u, sgn in ((pu0 - 0.24, -1.0), (pu1 + 0.24, 1.0)):
        nrm = unit(vadd(UP, vscl(w.u, sgn * 0.65)))
        M("SHINGLE", [w.p(side_u, Y_CORN + 1.12, p_proj + 0.25), w.p(pm, Y_GABLE_PEAK + 0.12, p_proj + 0.25), w.p(pm, Y_GABLE_PEAK + 0.12, g_back), w.p(side_u, Y_CORN + 1.12, g_back)], WHITE, out=nrm)
        beam("COPING", w.p(side_u, Y_CORN + 1.08, p_proj + 0.22), w.p(pm, Y_GABLE_PEAK + 0.10, p_proj + 0.22), 0.16, 0.16, OFFWHITE, True)

    # =========================================================================
    # C. WEST WING: ADJACENT REAL BELMONT BAYS (4520-4524 SE Belmont St, u = 21.4 .. L)
    #    Directly from bldg_1S2E06BB-9702-B3.jpg:
    #    Red brick wall, "MICROS  BEER TO GO  IMPORTS" green awning over white 3-bay
    #    15-pane French doors & sidelights, adjacent 4520 suite bay, white 6-over-6 upper windows!
    # =========================================================================
    # Ground floor red brick piers around the two West storefront openings
    west_bays = [
        (22.90, 26.85, "beer"),   # Bay 1: exact photo 3-bay white French door under BEER TO GO awning
        (28.55, 32.35, "suite"),  # Bay 2: adjacent 4520 SE Belmont suite storefront
    ]
    v_west_head = F_WEST + 2.52
    # Solid brick segments between openings (ground floor up to Y_BELT)
    w_segs = [(21.40, 22.90), (26.85, 28.55), (32.35, L)]
    for a, b in w_segs:
        w.q("BRICK", a, b, Y_FOUND, Y_BELT, 0.0, BRICK_TINT)
    # Brick spandrels above West ground-floor doorways up to Y_BELT
    for a, b, _ in west_bays:
        w.q("BRICK", a, b, v_west_head, Y_BELT, 0.0, BRICK_TINT)

    # Bay 1 (u = 22.90 .. 26.85): 3-bay white 15-pane French doors & sidelights (EXACT match to photo!)
    bu0, bu1 = 22.90, 26.85
    bd = -0.32
    walk_b = w.dem_at(0.5 * (bu0 + bu1), 0.5) + WALK_LIFT
    w.b("BRICK", bu0 - 0.10, bu1 + 0.10, Y_FOUND, F_WEST - 0.04, -0.05, 0.42, BRICK_TINT, top=True)
    for u, o in ((bu0, w.u), (bu1, vscl(w.u, -1.0))):
        W("PAINT", [w.p(u, F_WEST - 0.05, 0.0), w.p(u, F_WEST - 0.05, bd), w.p(u, v_west_head, bd), w.p(u, v_west_head, 0.0)], OFFWHITE, out=o)
    W("PAINT", [w.p(bu0, v_west_head, 0.0), w.p(bu1, v_west_head, 0.0), w.p(bu1, v_west_head, bd), w.p(bu0, v_west_head, bd)], mul(OFFWHITE, 0.85), out=(0, -1, 0))
    # White outer surround & 3 divided-light 3x5 panels (left sidelight, center door with brass handle, right sidelight)
    w.b("PAINT", bu0, bu1, v_west_head - 0.12, v_west_head, bd - 0.04, bd + 0.06, OFFWHITE, ends=False, bottom=True)
    step3 = (bu1 - bu0) / 3.0
    for i in range(3):
        la, lb = bu0 + i * step3, bu0 + (i + 1) * step3
        w.b("PAINT", la, la + 0.11, F_WEST - 0.04, v_west_head - 0.12, bd - 0.04, bd + 0.05, OFFWHITE, top=False)
        w.b("PAINT", lb - 0.11, lb, F_WEST - 0.04, v_west_head - 0.12, bd - 0.04, bd + 0.05, OFFWHITE, top=False)
        w.b("PAINT", la + 0.11, lb - 0.11, F_WEST - 0.04, F_WEST + 0.24, bd - 0.04, bd + 0.05, OFFWHITE, ends=False)
        GLASS(w.r(la + 0.11, lb - 0.11, F_WEST + 0.24, v_west_head - 0.12, bd), w.n)
        # 3x5 white French muntin grid matching bldg_1S2E06BB-9702-B3.jpg
        for k in (1, 2):
            mu = la + 0.11 + (lb - la - 0.22) * k / 3.0
            w.b("PAINT", mu - 0.014, mu + 0.014, F_WEST + 0.24, v_west_head - 0.12, bd + 0.006, bd + 0.025, OFFWHITE, ends=False, top=False)
        for k in (1, 2, 3, 4):
            mv = F_WEST + 0.24 + (v_west_head - 0.12 - (F_WEST + 0.24)) * k / 5.0
            w.b("PAINT", la + 0.11, lb - 0.11, mv - 0.014, mv + 0.014, bd + 0.006, bd + 0.025, OFFWHITE, ends=False, top=False)
        if i == 1:  # Brass lever handle & kickplate on center door
            w.b("BRASS", la + 0.06, lb - 0.06, F_WEST - 0.03, F_WEST + 0.14, bd + 0.045, bd + 0.058, BRASS, ends=False)
            w.b("BRASS", lb - 0.16, lb - 0.09, F_WEST + 0.94, F_WEST + 1.12, bd + 0.045, bd + 0.09, BRASS, bottom=True)
    mark("SILL", w.p(0.5 * (bu0 + bu1), F_WEST, 0.0), mat_cols(w.u, UP, w.n), (bu1 - bu0, 1.0, 1.0))

    # Bay 2 (u = 28.55 .. 32.35): Adjacent 4520 SE Belmont suite storefront (brick bulkhead + white multi-pane windows + door)
    su0, su1 = 28.55, 32.35
    s_door = su0 + 1.25
    w.b("BRICK", su0 - 0.08, s_door + 0.06, Y_FOUND, F_WEST - 0.04, -0.04, 0.36, BRICK_TINT, top=True)
    # Recessed retail door (left of Bay 2)
    for u, o in ((su0, w.u), (s_door, vscl(w.u, -1.0))):
        W("PAINT", [w.p(u, F_WEST - 0.04, 0.0), w.p(u, F_WEST - 0.04, -0.30), w.p(u, v_west_head, -0.30), w.p(u, v_west_head, 0.0)], OFFWHITE, out=o)
    w.b("PAINT", su0, s_door, v_west_head - 0.12, v_west_head, -0.34, -0.24, OFFWHITE, ends=False, bottom=True)
    w.b("PAINT", su0, su0 + 0.10, F_WEST - 0.04, v_west_head - 0.12, -0.34, -0.25, OFFWHITE, top=False)
    w.b("PAINT", s_door - 0.10, s_door, F_WEST - 0.04, v_west_head - 0.12, -0.34, -0.25, OFFWHITE, top=False)
    w.b("PAINT", su0 + 0.10, s_door - 0.10, F_WEST - 0.04, F_WEST + 0.32, -0.34, -0.25, OFFWHITE, ends=False)
    GLASS(w.r(su0 + 0.10, s_door - 0.10, F_WEST + 0.32, v_west_head - 0.12, -0.30), w.n)
    w.b("BRASS", s_door - 0.16, s_door - 0.09, F_WEST + 0.96, F_WEST + 1.12, -0.25, -0.20, BRASS, bottom=True)
    # Storefront window (right of Bay 2)
    wsill = F_WEST + 0.65
    w.q("BRICK", s_door, su1, Y_FOUND, wsill, 0.0, BRICK_TINT)
    w.b("COPING", s_door, su1, wsill - 0.08, wsill, -0.14, 0.06, OFFWHITE, ends=False, bottom=True)
    GLASS(w.r(s_door + 0.06, su1 - 0.06, wsill, v_west_head - 0.06, -0.12), w.n)
    for k in range(3):
        wu = s_door + (su1 - s_door) * k / 2.0
        w.b("PAINT", max(s_door, wu - 0.04), min(su1, wu + 0.04), wsill, v_west_head, -0.15, -0.06, OFFWHITE, top=False)
    w.b("PAINT", s_door, su1, v_west_head - 0.08, v_west_head, -0.15, -0.06, OFFWHITE, ends=False, bottom=True)
    IN("OFFICE_BLIND", w.r(su0 + 0.08, su1 - 0.08, F_WEST, v_west_head - 0.08, -1.80), out=w.n)
    mark("SILL", w.p(0.5 * (su0 + s_door), F_WEST, 0.0), mat_cols(w.u, UP, w.n), (s_door - su0, 1.0, 1.0))

    # Cleanly hand off 2nd-story wall & window carving to build_north_second_floor()
    # Add 3D carved dark-oak Tudor corbel brackets under the Horse Brass Pub fascia beam!
    for k in range(14):
        cu = 0.45 + k * 1.18
        w.b("DARK_OAK", cu - 0.055, cu + 0.055, v_fascia0 - 0.24, v_fascia0 - 0.04, 0.0, 0.14, WHITE, bottom=True)
        w.b("DARK_OAK", cu - 0.045, cu + 0.045, v_fascia0 - 0.34, v_fascia0 - 0.24, 0.0, 0.08, WHITE, bottom=True)

    # Classic dark British racing green timber window flower boxes under the 3 leaded-glass pub windows!
    for wa, wb, fseed in ((1.35, 4.45, 51), (5.60, 8.75, 52), (12.45, 15.45, 53)):
        w.b("GREEN_TRIM", wa, wb, v_sill_pub - 0.30, v_sill_pub - 0.06, 0.02, 0.28, WHITE, bottom=True)
        w.b("BURGUNDY", wa - 0.02, wb + 0.02, v_sill_pub - 0.10, v_sill_pub - 0.05, 0.02, 0.30, WHITE, bottom=True)
        for bx_f in (0.18, 0.50, 0.82):
            pc = w.p(wa + (wb - wa) * bx_f, v_sill_pub - 0.08, 0.16)
            shrub_cluster(pc[0], pc[1], pc[2], 0.36, 0.26, 0.15, seed=fseed + int(bx_f * 100))


def build_north_second_floor():
    """2nd-story facade across East & West wings with carved real openings (zero Z-fighting or occluded glass)."""
    global OBJ
    OBJ = "HorseBrass_Building"
    w = W_N
    L = w.L
    y_bot = Y_BELT + 0.12
    # East wing (u = 0.0 .. 16.5): 3 window openings; center bay (8.4..12.8) is Tudor half-timbered stucco!
    east_wins = [
        (1.65, 4.15, True, PUB_GREEN_HI, False),     # Paired pub upper window east
        (5.65, 7.25, False, PUB_GREEN_HI, False),    # Single pub upper window
        (9.55, 11.65, True, DARK_OAK, False),        # Paired Tudor center window over pub door
        (13.45, 15.05, False, PUB_GREEN_HI, False),  # Single pub upper window west
    ]
    # Emit carved brick & Tudor stucco around East windows
    tu0, tu1 = 8.40, 12.80
    # Lower & upper horizontal spandrels across East wing
    for a, b, band, col in ((0.0, tu0, "BRICK", BRICK_TINT), (tu0, tu1, "STUCCO", STUCCO_TINT), (tu1, 16.50, "BRICK", BRICK_TINT)):
        w.q(band, a, b, y_bot, Y_SILL2, 0.0, col)
        w.q(band, a, b, Y_HEAD2, Y_CORN, 0.0, col)
    # Vertical piers between windows in [Y_SILL2 .. Y_HEAD2]
    east_piers = [(0.0, 1.65, "BRICK", BRICK_TINT), (4.15, 5.65, "BRICK", BRICK_TINT), (7.25, tu0, "BRICK", BRICK_TINT),
                  (tu0, 9.55, "STUCCO", STUCCO_TINT), (11.65, tu1, "STUCCO", STUCCO_TINT),
                  (tu1, 13.45, "BRICK", BRICK_TINT), (15.05, 16.50, "BRICK", BRICK_TINT)]
    for a, b, band, col in east_piers:
        w.q(band, a, b, Y_SILL2, Y_HEAD2, 0.0, col)
    # Tudor half-timber beams on the central 2nd-story bay (tu0..tu1)
    for pu in (tu0, tu0 + 1.08, tu1 - 1.08, tu1):
        w.b("DARK_OAK", pu - 0.08, pu + 0.08, y_bot, Y_CORN, 0.0, 0.085, WHITE, top=False)
    for vy in (y_bot + 0.06, Y_SILL2 - 0.05, Y_HEAD2 + 0.06, Y_CORN - 0.08):
        w.b("DARK_OAK", tu0, tu1, vy - 0.055, vy + 0.055, 0.0, 0.085, WHITE, ends=False, bottom=True)
    for xa, xb in ((tu0 + 0.08, tu0 + 1.00), (tu1 - 1.00, tu1 - 0.08)):
        beam("DARK_OAK", w.p(xa, Y_SILL2, 0.05), w.p(xb, Y_HEAD2, 0.05), 0.085, 0.065, WHITE)
        beam("DARK_OAK", w.p(xb, Y_SILL2, 0.05), w.p(xa, Y_HEAD2, 0.05), 0.085, 0.065, WHITE)
    for u0, u1, paired, fcol, ls in east_wins:
        upper_sash_window(w, u0, u1, Y_SILL2, Y_HEAD2, paired=paired, frame_col=fcol, lease_sign=ls)

    # West wing (u = 21.40 .. L): exact window rhythm from bldg_1S2E06BB-9702-B3.jpg!
    # Left of awning: single 6-over-6; centered over BEER TO GO awning: paired double 6-over-6;
    # right of awning: single 6-over-6 with FOR LEASE sign; far west: paired double 6-over-6.
    west_wins = [
        (21.95, 23.05, False, OFFWHITE, False),
        (24.00, 26.25, True, OFFWHITE, False),
        (27.55, 28.75, False, OFFWHITE, True),
        (29.85, 32.10, True, OFFWHITE, False),
    ]
    w.q("BRICK", 21.40, L, Y_BELT, Y_SILL2, 0.0, BRICK_TINT)
    w.q("BRICK", 21.40, L, Y_HEAD2, Y_CORN, 0.0, BRICK_TINT)
    cur = 21.40
    for u0, u1, paired, fcol, ls in west_wins:
        if u0 > cur + 0.01:
            w.q("BRICK", cur, u0, Y_SILL2, Y_HEAD2, 0.0, BRICK_TINT)
        upper_sash_window(w, u0, u1, Y_SILL2, Y_HEAD2, paired=paired, frame_col=fcol, lease_sign=ls)
        cur = u1
    if L > cur + 0.01:
        w.q("BRICK", cur, L, Y_SILL2, Y_HEAD2, 0.0, BRICK_TINT)

    # Continuous white molded Georgian cornice + 3D dentil blocks across East & West wings
    for u0, u1, e0, e1 in ((0.0, 16.50, 1.0, 0.0), (21.40, L, 0.0, 1.0)):
        w.run("COPING", [
            (0.0, Y_CORN - 0.06), (0.14, Y_CORN + 0.02), (0.20, Y_CORN + 0.14),
            (0.42, Y_CORN + 0.24), (0.46, Y_CORN + 0.36), (0.34, Y_CORN + 0.38),
        ], e0, e1, OFFWHITE, u0=u0, u1=u1)
        # Crisp Georgian dentil blocks tucked under cornice overhang
        nd = max(4, int((u1 - u0) / 0.52))
        for k in range(nd):
            du = u0 + 0.22 + k * ((u1 - u0 - 0.44) / max(1, nd - 1))
            w.b("COPING", du - 0.06, du + 0.06, Y_CORN - 0.08, Y_CORN + 0.04, 0.02, 0.16, OFFWHITE, bottom=True)
    # 3D brick soldier-course lintels & cast-stone keystones over all 2nd-story North windows
    for u0, u1, *_ in (east_wins + west_wins):
        w.b("BRICK", u0 - 0.08, u1 + 0.08, Y_HEAD2, Y_HEAD2 + 0.16, -0.02, 0.045, BRICK_DARK, bottom=True)
        um = 0.5 * (u0 + u1)
        w.b("COPING", um - 0.09, um + 0.09, Y_HEAD2 - 0.02, Y_HEAD2 + 0.20, 0.0, 0.075, CREAM, bottom=True)


# ------------------------------------------------------------------------------------------------
# 8. Side & Rear Elevations (East, West, South) — Solid Masonry, Service Entries, Ladder, Plinth
# ------------------------------------------------------------------------------------------------
def build_side_and_rear():
    global OBJ
    OBJ = "HorseBrass_Building"

    # --- EAST SIDE WALL (W_E, 22.92 m): red brick + buried plinth + subtle masonry pilasters + upper windows near Belmont
    w = W_E
    y_plinth = dem(V2[0], V2[1]) + 0.45
    w.b("CONC", 0.0, w.L, Y_FOUND, y_plinth, -0.06, 0.04, mul(CONC_TINT, 0.85), top=True)
    # Main brick body (carve 2 upper windows near the north street end so 3/4 corner view looks authentic!)
    e_wins = [(16.20, 17.55), (19.10, 20.45)]
    w.q("BRICK", 0.0, w.L, y_plinth, Y_SILL2, 0.0, BRICK_TINT)
    w.q("BRICK", 0.0, w.L, Y_HEAD2, Y_CORN, 0.0, BRICK_TINT)
    cur = 0.0
    for u0, u1 in e_wins:
        w.q("BRICK", cur, u0, Y_SILL2, Y_HEAD2, 0.0, BRICK_TINT)
        upper_sash_window(w, u0, u1, Y_SILL2, Y_HEAD2, paired=False, frame_col=PUB_GREEN_HI)
        cur = u1
    w.q("BRICK", cur, w.L, Y_SILL2, Y_HEAD2, 0.0, BRICK_TINT)
    # Brick pilasters & downspout
    for pu in (0.0, 7.4, 14.8, w.L - 0.52):
        w.b("BRICK", pu, pu + 0.52, y_plinth, Y_CORN, 0.0, 0.09, BRICK_DARK, top=False)
    w.run("COPING", [(0.0, Y_CORN - 0.05), (0.16, Y_CORN + 0.04), (0.36, Y_CORN + 0.24), (0.38, Y_CORN + 0.36)], 0.0, 1.0, OFFWHITE)
    for du in (7.95, 15.35):
        cyl("GALV", w.p(du, Y_CORN + 0.15, 0.14), w.p(du, y_plinth - 0.30, 0.14), 0.048, 0.048, 6, CHARCOAL, cap=False)

    # --- WEST SIDE WALLS (W_W1 15.71 m, W_W_STEP 0.80 m, W_W2 7.09 m)
    for ww, e0, e1 in ((W_W1, 1.0, 0.0), (W_W_STEP, 0.0, 0.0), (W_W2, 0.0, 0.0)):
        yp = ww.dem_at(0.5 * ww.L, 0.3) + 0.42
        ww.b("CONC", 0.0, ww.L, Y_FOUND, yp, -0.06, 0.04, mul(CONC_TINT, 0.85), top=True)
        if ww is W_W1:
            # 2 upper windows near Belmont + brick pilasters
            w_wins = [(2.40, 3.75), (5.30, 6.65)]
            ww.q("BRICK", 0.0, ww.L, yp, Y_SILL2, 0.0, BRICK_TINT)
            ww.q("BRICK", 0.0, ww.L, Y_HEAD2, Y_CORN, 0.0, BRICK_TINT)
            cur = 0.0
            for u0, u1 in w_wins:
                ww.q("BRICK", cur, u0, Y_SILL2, Y_HEAD2, 0.0, BRICK_TINT)
                upper_sash_window(ww, u0, u1, Y_SILL2, Y_HEAD2, paired=False, frame_col=OFFWHITE)
                cur = u1
            ww.q("BRICK", cur, ww.L, Y_SILL2, Y_HEAD2, 0.0, BRICK_TINT)
            for pu in (0.0, 7.6, ww.L - 0.50):
                ww.b("BRICK", pu, pu + 0.50, yp, Y_CORN, 0.0, 0.08, BRICK_DARK, top=False)
            ww.run("COPING", [(0.0, Y_CORN - 0.05), (0.16, Y_CORN + 0.04), (0.36, Y_CORN + 0.24), (0.38, Y_CORN + 0.36)], e0, e1, OFFWHITE)
        else:
            ww.q("BRICK", 0.0, ww.L, yp, Y_PARAPET, 0.0, BRICK_TINT)
            ww.b("COPING", -0.04, ww.L + 0.04, Y_PARAPET, Y_PARAPET + 0.14, -0.34, 0.08, OFFWHITE, bottom=True)

    # --- SOUTH REAR WALLS (W_S_W 5.66 m + W_S_E 29.07 m): brick, service doors, wall-packs, ladder, upper windows
    for ws in (W_S_W, W_S_E):
        yp = ws.dem_at(0.5 * ws.L, 0.4) + 0.40
        ws.b("CONC", 0.0, ws.L, Y_FOUND, yp, -0.06, 0.04, mul(CONC_TINT, 0.85), top=True)
        if ws is W_S_W:
            ws.q("BRICK", 0.0, ws.L, yp, Y_PARAPET, 0.0, BRICK_TINT)
            ws.b("COPING", -0.05, ws.L + 0.05, Y_PARAPET, Y_PARAPET + 0.14, -0.36, 0.08, OFFWHITE, bottom=True)
        else:
            # Upper office windows on rear facade
            s_wins = [(2.6, 4.4), (7.6, 9.4), (13.4, 15.2), (19.0, 20.8), (24.2, 26.0)]
            ws.q("BRICK", 0.0, ws.L, yp, Y_SILL2, 0.0, BRICK_TINT)
            ws.q("BRICK", 0.0, ws.L, Y_HEAD2, Y_PARAPET, 0.0, BRICK_TINT)
            cur = 0.0
            for u0, u1 in s_wins:
                ws.q("BRICK", cur, u0, Y_SILL2, Y_HEAD2, 0.0, BRICK_TINT)
                upper_sash_window(ws, u0, u1, Y_SILL2, Y_HEAD2, paired=False, frame_col=OFFWHITE)
                cur = u1
            ws.q("BRICK", cur, ws.L, Y_SILL2, Y_HEAD2, 0.0, BRICK_TINT)
            ws.b("COPING", -0.05, ws.L + 0.05, Y_PARAPET, Y_PARAPET + 0.14, -0.36, 0.08, OFFWHITE, bottom=True)
            # Brick pilasters
            for pu in (0.0, 6.0, 12.0, 17.5, 22.8, ws.L - 0.50):
                ws.b("BRICK", pu, pu + 0.50, yp, Y_PARAPET, 0.0, 0.09, BRICK_DARK, top=False)
            # Rear pub keg/service steel doors + wall-pack lights
            for du, dw in ((8.4, 1.05), (20.4, 1.75)):
                g = ws.dem_at(du, 0.4) + LOT_LIFT
                ws.b("GREEN_TRIM", du - dw * 0.5 - 0.08, du + dw * 0.5 + 0.08, g - 0.10, g + 2.25, 0.0, 0.08, WHITE, bottom=True)
                ws.q("IRON", du - dw * 0.5, du + dw * 0.5, g + 0.02, g + 2.16, 0.088, PUB_GREEN)
                ws.b("BRASS", du + dw * 0.30, du + dw * 0.40, g + 0.96, g + 1.08, 0.09, 0.14, BRASS, bottom=True)
                # Overhead security wall-pack lamp
                ws.b("IRON", du - 0.16, du + 0.16, g + 2.52, g + 2.74, 0.0, 0.18, IRON_BLK)
                EM("warm", [ws.p(du - 0.13, g + 2.515, 0.03), ws.p(du + 0.13, g + 2.515, 0.03), ws.p(du + 0.13, g + 2.515, 0.16), ws.p(du - 0.13, g + 2.515, 0.16)], out=(0, -1, 0))
            # Utility meter boxes & kitchen exhaust louver grilles
            for gu in (14.2, 16.2, 24.8):
                ws.b("IRON", gu - 0.42, gu + 0.42, Y_BELT - 0.95, Y_BELT - 0.25, 0.0, 0.08, CHARCOAL, bottom=True)
                S("GRILLE", ws.r(gu - 0.38, gu + 0.38, Y_BELT - 0.91, Y_BELT - 0.29, 0.086), out=ws.n)
            ws.b("GALV", 10.2, 10.95, yp + 0.55, yp + 1.55, 0.0, 0.24, GALV, bottom=True)
            ws.b("GALV", 11.15, 11.75, yp + 0.40, yp + 1.35, 0.0, 0.22, mul(GALV, 0.85), bottom=True)
            # Steel rooftop access ladder on rear wall
            lu = 26.8
            g_lad = ws.dem_at(lu, 0.4) + LOT_LIFT
            for s in (-0.23, 0.23):
                beam("GALV", ws.p(lu + s, g_lad + 0.75, 0.20), ws.p(lu + s, Y_PARAPET + 0.90, 0.20), 0.045, 0.045, GALV, True)
            for k in range(18):
                ry = g_lad + 0.95 + k * 0.43
                if ry < Y_PARAPET + 0.75:
                    beam("GALV", ws.p(lu - 0.23, ry, 0.20), ws.p(lu + 0.23, ry, 0.20), 0.026, 0.026, GALV)
            # Downspouts
            for du in (6.55, 18.05):
                cyl("GALV", ws.p(du, Y_PARAPET, 0.14), ws.p(du, yp - 0.25, 0.14), 0.048, 0.048, 6, CHARCOAL, cap=False)


# ------------------------------------------------------------------------------------------------
# 9. Roof, Shingle Mansard, Parapets, English Brick Chimneys & Mechanicals
# ------------------------------------------------------------------------------------------------
def build_roof():
    global OBJ
    OBJ = "HorseBrass_Roof"

    # Sloped cedar-shingle mansard roof along North street front (split around portico) & returning East/West!
    d_eave = 0.42
    d_top = -1.25

    def mansard_slope(w, u0, u1, mit0=False, mit1=False):
        slope = unit(vadd(vscl(w.n, d_top - d_eave), vscl(UP, Y_MANS_TOP - Y_CORN - 0.34)))
        nrm = unit(vcross(w.u, slope))
        if nrm[1] < 0.0:
            nrm = vscl(nrm, -1.0)
        e0 = u0 - d_eave if mit0 else u0
        e1 = u1 + d_eave if mit1 else u1
        t0 = u0 - d_top if mit0 else u0
        t1 = u1 + d_top if mit1 else u1
        M("SHINGLE", [w.p(e0, Y_CORN + 0.34, d_eave), w.p(e1, Y_CORN + 0.34, d_eave), w.p(t1, Y_MANS_TOP, d_top), w.p(t0, Y_MANS_TOP, d_top)], WHITE, out=nrm, axis=w.u)
        # Stepped horizontal shadow drip courses for crisp 3D shingle relief
        for frac in (0.33, 0.67):
            d_c = d_eave + (d_top - d_eave) * frac
            v_c = (Y_CORN + 0.34) + (Y_MANS_TOP - (Y_CORN + 0.34)) * frac
            c0 = u0 - d_c if mit0 else u0
            c1 = u1 + d_c if mit1 else u1
            beam("SHINGLE", w.p(c0, v_c, d_c + 0.02), w.p(c1, v_c, d_c + 0.02), 0.04, 0.045, mul(WHITE, 0.72))
        # White upper parapet cap & back wall down to flat roof deck
        w.b("COPING", t0, t1, Y_MANS_TOP, Y_PARAPET, d_top - 0.24, d_top + 0.06, OFFWHITE, ends=False, bottom=False)
        M("COPING", [w.p(t1, Y_ROOF, d_top - 0.24), w.p(t0, Y_ROOF, d_top - 0.24), w.p(t0, Y_PARAPET, d_top - 0.24), w.p(t1, Y_PARAPET, d_top - 0.24)], mul(OFFWHITE, 0.84), out=vscl(w.n, -1.0))

    mansard_slope(W_N, 0.0, 16.50, mit0=True, mit1=False)
    mansard_slope(W_N, 21.40, W_N.L, mit0=False, mit1=True)
    mansard_slope(W_E, 0.0, W_E.L, mit0=False, mit1=True)
    mansard_slope(W_W1, 0.0, W_W1.L, mit0=True, mit1=False)

    # End caps where East/West mansards terminate at south & notch
    for w, u, o in ((W_E, 0.0, vscl(W_E.u, -1.0)), (W_W1, W_W1.L, W_W1.u)):
        M("SHINGLE", [w.p(u, Y_CORN + 0.34, d_eave), w.p(u, Y_MANS_TOP, d_top), w.p(u, Y_CORN + 0.34, d_top)], mul(WHITE, 0.82), out=o)

    # Flat gravel/membrane roof deck covering entire surveyed footprint inside parapets
    # Partition cleanly into 2 convex quads matching the stepped SW corner!
    x_e = V2[0] - 1.25
    x_w1 = V3[0] + 1.25
    x_w2 = V6[0] + 0.34
    z_n = V2[1] + 1.25
    z_mid = V4[1]
    z_s = V1[1] - 0.34
    # Main northern rectangle + southern full-width rectangle
    for x0, x1 in ((x_w1, 0.5 * (x_w1 + x_e)), (0.5 * (x_w1 + x_e), x_e)):
        G("ROOF_MEMB", [(x0, Y_ROOF, z_n), (x1, Y_ROOF, z_n), (x1, Y_ROOF, z_mid), (x0, Y_ROOF, z_mid)], WHITE, out=UP)
    for x0, x1 in ((x_w2, 0.5 * (x_w2 + x_e)), (0.5 * (x_w2 + x_e), x_e)):
        G("ROOF_MEMB", [(x0, Y_ROOF, z_mid), (x1, Y_ROOF, z_mid), (x1, Y_ROOF, z_s), (x0, Y_ROOF, z_s)], WHITE, out=UP)

    # Interior parapet return walls along South & West-south
    for ws in (W_S_W, W_S_E, W_W2, W_W_STEP):
        M("BRICK", [ws.p(ws.L, Y_ROOF, -0.34), ws.p(0.0, Y_ROOF, -0.34), ws.p(0.0, Y_PARAPET, -0.34), ws.p(ws.L, Y_PARAPET, -0.34)], BRICK_DARK, out=vscl(ws.n, -1.0))

    # --- TWO AUTHENTIC RED-BRICK ENGLISH PUB CHIMNEYS WITH CORBEL CROWNS & TERRACOTTA POTS ---
    def pub_chimney(cx, cz, sx, sz, h_top):
        # Main brick stack
        box("BRICK", (cx, 0.5 * (Y_ROOF + h_top - 0.55), cz), (sx, h_top - 0.55 - Y_ROOF, sz), BRICK_TINT, skip="b")
        # 2-stepped corbelled brick crown
        box("BRICK", (cx, h_top - 0.46, cz), (sx + 0.16, 0.18, sz + 0.16), BRICK_DARK)
        box("COPING", (cx, h_top - 0.30, cz), (sx + 0.24, 0.14, sz + 0.24), OFFWHITE)
        # 3 Clustered octagonal terracotta English chimney pots!
        n_pots = 3
        for i in range(n_pots):
            px = cx + (i - 1) * (sx * 0.32)
            cyl("BRICK", (px, h_top - 0.24, cz), (px, h_top - 0.04, cz), 0.13, 0.10, 8, TERRA, cap=False)
            cyl("BRICK", (px, h_top - 0.06, cz), (px, h_top, cz), 0.125, 0.115, 8, mul(TERRA, 1.08), cap=True)

    # Chimney 1 over Horse Brass Pub fireplace (rises to Lidar MAX_HEIGHT ~ 67.30)
    pub_chimney(542.6, -645.2, 1.55, 0.98, Y_CHIM_TOP)
    # Chimney 2 over central-east pub dining hearth
    pub_chimney(534.2, -643.8, 1.38, 0.92, Y_CHIM_TOP - 0.45)

    # --- ROOFTOP HVAC UNITS, PUB KITCHEN EXHAUST UPBLAST FAN & VENT STACKS ---
    def hvac_unit(cx, cz, sx, sz, h=0.95):
        box("DARK_OAK", (cx, Y_ROOF + 0.08, cz), (sx + 0.12, 0.16, sz + 0.12), mul(DARK_OAK, 0.9), skip="b")
        y0 = Y_ROOF + 0.16
        box("GALV", (cx, y0 + h * 0.5, cz), (sx, h, sz), GALV, skip="b")
        box("GALV", (cx, y0 + h + 0.03, cz), (sx + 0.08, 0.06, sz + 0.08), mul(GALV, 1.08))
        # Louver grille on north & east faces
        S("GRILLE", [(cx - sx * 0.40, y0 + 0.14, cz - sz * 0.5 - 0.008), (cx + sx * 0.40, y0 + 0.14, cz - sz * 0.5 - 0.008), (cx + sx * 0.40, y0 + h - 0.12, cz - sz * 0.5 - 0.008), (cx - sx * 0.40, y0 + h - 0.12, cz - sz * 0.5 - 0.008)], out=(0, 0, -1))
        S("GRILLE", [(cx + sx * 0.5 + 0.008, y0 + 0.14, cz - sz * 0.40), (cx + sx * 0.5 + 0.008, y0 + 0.14, cz + sz * 0.40), (cx + sx * 0.5 + 0.008, y0 + h - 0.12, cz + sz * 0.40), (cx + sx * 0.5 + 0.008, y0 + h - 0.12, cz - sz * 0.40)], out=(1, 0, 0))
        cyl("GALV", (cx, y0 + h + 0.05, cz), (cx, y0 + h + 0.14, cz), min(sx, sz) * 0.34, min(sx, sz) * 0.34, 8, CHARCOAL)

    hvac_unit(541.5, -634.0, 1.85, 1.45, 1.02)
    hvac_unit(529.0, -635.2, 1.65, 1.40, 0.92)
    hvac_unit(519.2, -633.5, 1.75, 1.35, 0.95)

    # Horse Brass Pub kitchen upblast mushroom exhaust fan & galvanized duct run
    ex, ez = 537.4, -631.6
    box("GALV", (ex + 1.1, Y_ROOF + 0.32, ez), (2.2, 0.40, 0.44), GALV, skip="w")
    box("GALV", (ex, Y_ROOF + 0.34, ez), (0.72, 0.68, 0.72), GALV, skip="b")
    cyl("GALV", (ex, Y_ROOF + 0.68, ez), (ex, Y_ROOF + 0.94, ez), 0.28, 0.28, 10, GALV, cap=False)
    cyl("GALV", (ex, Y_ROOF + 0.94, ez), (ex, Y_ROOF + 1.18, ez), 0.32, 0.54, 10, mul(GALV, 1.06), cap=False)
    cyl("GALV", (ex, Y_ROOF + 1.18, ez), (ex, Y_ROOF + 1.40, ez), 0.54, 0.46, 10, GALV, cap=True)
    # Roof access hatch near rear ladder
    box("GALV", (521.4, Y_ROOF + 0.24, -629.2), (1.05, 0.48, 1.05), CHARCOAL, skip="b")
    box("GALV", (521.4, Y_ROOF + 0.50, -629.2), (1.15, 0.08, 1.15), GALV)
    # Vent stacks
    for px, pz, r, h in ((544.5, -638.5, 0.08, 0.65), (531.5, -630.5, 0.09, 0.55), (524.0, -641.2, 0.07, 0.60), (516.8, -638.8, 0.10, 0.55)):
        cyl("GALV", (px, Y_ROOF, pz), (px, Y_ROOF + h, pz), r, r, 6, GALV)
        cyl("GALV", (px, Y_ROOF + h, pz), (px, Y_ROOF + h + 0.10, pz), r * 1.7, r * 0.4, 6, CHARCOAL, cap0=True)


# ------------------------------------------------------------------------------------------------
# 10. Signage, Hanging Wrought-Iron Bracket Sign, Awnings, Lanterns & Sidewalk A-Frame
# ------------------------------------------------------------------------------------------------
def build_signage():
    global OBJ
    OBJ = "HorseBrass_Signage"
    w = W_N
    v_head_pub = F_PUB + 2.98
    v_fascia0 = v_head_pub + 0.16
    v_fascia1 = Y_BELT + 0.08

    # 1. Main Storefront Fascia Sign Board: "THE HORSE BRASS PUB — 4534 SE BELMONT"
    S("FASCIA_PUB", w.r(0.85, 15.65, v_fascia0 + 0.03, v_fascia1 - 0.03, 0.112), out=w.n)
    # Brass "4534" plaque beside pub entry
    w.b("BRASS", 9.02, 9.38, F_PUB + 1.50, F_PUB + 1.74, 0.0, 0.03, BRASS, bottom=True)
    S("PLAQUE_4534", w.r(9.04, 9.36, F_PUB + 1.52, F_PUB + 1.72, 0.036), out=w.n)

    # 2. ICONIC HANGING WROUGHT-IRON "THE HORSE BRASS PUB" BRACKET SIGN (u = 10.60, projecting over Belmont!)
    su = 10.60
    v_arm = v_fascia1 + 0.35          # Bracket horizontal arm Y (~60.43)
    d0, d1 = 0.08, 1.98               # Projects 1.98 m out over sidewalk!
    # Wall mounting backplate & horizontal wrought-iron arm + scrolled diagonal struts
    w.b("IRON", su - 0.09, su + 0.09, v_arm - 0.72, v_arm + 0.62, 0.0, 0.05, IRON_BLK, bottom=True)
    beam("IRON", w.p(su, v_arm, d0), w.p(su, v_arm, d1 + 0.14), 0.055, 0.055, IRON_BLK, True)
    # Finial spear tip at end of bracket
    cyl("BRASS", w.p(su, v_arm, d1 + 0.12), w.p(su, v_arm, d1 + 0.28), 0.045, 0.0, 6, BRASS, cap0=True)
    # Upper & lower wrought-iron diagonal braces + decorative scroll rings
    beam("IRON", w.p(su, v_arm + 0.54, d0), w.p(su, v_arm, d1 - 0.35), 0.035, 0.035, IRON_BLK)
    beam("IRON", w.p(su, v_arm - 0.64, d0), w.p(su, v_arm, d0 + 0.72), 0.035, 0.035, IRON_BLK)
    for sc_d, sc_v, sr in ((0.48, v_arm + 0.24, 0.14), (0.95, v_arm + 0.14, 0.11), (0.36, v_arm - 0.22, 0.12)):
        for k in range(8):
            a0, a1 = 2.0 * math.pi * k / 8.0, 2.0 * math.pi * (k + 1) / 8.0
            beam("IRON", w.p(su, sc_v + sr * math.sin(a0), sc_d + sr * math.cos(a0)), w.p(su, sc_v + sr * math.sin(a1), sc_d + sr * math.cos(a1)), 0.018, 0.018, IRON_BLK)
    # Twin vertical iron hanging chains/rods down to timber sign frame
    sv1 = v_arm - 0.22
    sv0 = sv1 - 1.02
    sd0, sd1 = 0.44, 1.84
    th = 0.055
    for hd in (sd0 + 0.22, sd1 - 0.22):
        cyl("IRON", w.p(su, v_arm, hd), w.p(su, sv1, hd), 0.018, 0.018, 6, IRON_BLK, cap=False)
    # Molded dark-oak & brass perimeter frame around double-sided heraldic sign board
    # East-facing (-w.u) and West-facing (+w.u) faces so pedestrians approaching from either side read it!
    for sgn in (-1.0, 1.0):
        # Face normal = sgn * w.u
        out_n = vscl(w.u, sgn)
        if sgn > 0:
            # West-facing: left-to-right is sd1 -> sd0
            pts_f = [w.p(su + th, sv0 + 0.06, sd1 - 0.06), w.p(su + th, sv0 + 0.06, sd0 + 0.06), w.p(su + th, sv1 - 0.06, sd0 + 0.06), w.p(su + th, sv1 - 0.06, sd1 - 0.06)]
        else:
            # East-facing: left-to-right is sd0 -> sd1
            pts_f = [w.p(su - th, sv0 + 0.06, sd0 + 0.06), w.p(su - th, sv0 + 0.06, sd1 - 0.06), w.p(su - th, sv1 - 0.06, sd1 - 0.06), w.p(su - th, sv1 - 0.06, sd0 + 0.06)]
        S("SIGN_MAIN", pts_f, out=out_n)
    # Solid oak sign frame cabinet (edges + brass molding cap)
    box("DARK_OAK", w.p(su, 0.5 * (sv0 + sv1), 0.5 * (sd0 + sd1)), (2.0 * th - 0.01, sv1 - sv0, sd1 - sd0), WHITE, R=mat_cols(w.u, UP, w.n))
    box("BRASS", w.p(su, sv1 + 0.025, 0.5 * (sd0 + sd1)), (2.0 * th + 0.04, 0.05, sd1 - sd0 + 0.06), BRASS, R=mat_cols(w.u, UP, w.n))
    box("BRASS", w.p(su, sv0 - 0.025, 0.5 * (sd0 + sd1)), (2.0 * th + 0.04, 0.05, sd1 - sd0 + 0.06), BRASS, R=mat_cols(w.u, UP, w.n))
    # Twin brass gooseneck spotlights illuminating BOTH faces of the hanging sign!
    for sgn in (-1.0, 1.0):
        sd_m = 0.5 * (sd0 + sd1)
        beam("IRON", w.p(su, v_arm, sd_m), w.p(su + sgn * 0.42, v_arm + 0.14, sd_m), 0.020, 0.020, IRON_BLK)
        cyl("BRASS", w.p(su + sgn * 0.44, v_arm + 0.14, sd_m), w.p(su + sgn * 0.34, v_arm - 0.02, sd_m), 0.035, 0.085, 7, BRASS_DK, cap=False)
        EM("warm", [w.p(su + sgn * 0.34, v_arm - 0.02, sd_m - 0.06), w.p(su + sgn * 0.34, v_arm - 0.02, sd_m + 0.06), w.p(su + sgn * 0.28, v_arm - 0.02, sd_m + 0.06), w.p(su + sgn * 0.28, v_arm - 0.02, sd_m - 0.06)], out=(0, -1, 0))

    # 3. Classic Dark British Racing Green & Burgundy Scalloped Pub Awnings over the 3 leaded-glass pub bays
    for a0, a1 in ((1.05, 4.75), (5.30, 9.05), (12.15, 15.75)):
        awning_shed(w, a0, a1, v_fascia0 - 0.02, v_head_pub - 0.28, v_head_pub - 0.54, 1.05, "AWN_PUB", col=WHITE, scalloped=True)

    # 4. Warm Wrought-Iron Pub Carriage Lanterns flanking the Horse Brass Pub entry, bays, & portico!
    for lu, lv, ld in (
        (0.58, F_PUB + 2.38, 0.02),
        (5.02, F_PUB + 2.38, 0.02),
        (9.20, F_PUB + 2.28, 0.02),
        (12.00, F_PUB + 2.28, 0.02),
        (16.08, F_PUB + 2.38, 0.02),
        (17.18, F_WEST + 2.32, 0.72),   # Portico lantern (exact detail in photo!)
        (20.72, F_WEST + 2.32, 0.72),
    ):
        carriage_lantern(w, lu, lv, ld)

    # 5. Old Belmont Square Portico Entablature Plaque
    S("PORTICO_SIGN", w.r(17.50, 20.40, F_WEST + 3.20, F_WEST + 3.56, 0.908), out=w.n)

    # 6. West Wing Real Belmont Awnings & Blade Sign Bracket (EXACT match to bldg_1S2E06BB-9702-B3.jpg!)
    v_w_head = F_WEST + 2.52
    # Exact photo weathered dark-green awning: "MICROS   BEER TO GO   IMPORTS"
    awning_shed(w, 22.72, 27.02, v_w_head + 1.05, v_w_head + 0.16, v_w_head - 0.14, 1.18, "AWN_BEER", col=mul(WHITE, 0.96), scalloped=False)
    # Adjacent Suite 4520 awning
    awning_shed(w, 28.40, 32.50, v_w_head + 1.05, v_w_head + 0.16, v_w_head - 0.14, 1.12, "AWN_SQ", col=mul(WHITE, 0.98), scalloped=False)
    # Projecting wrought-iron spotlight blade sign bracket right of BEER TO GO awning (from photo right side!)
    bu = 27.72
    bv = v_w_head + 0.42
    w.b("IRON", bu - 0.05, bu + 0.05, bv - 0.45, bv + 0.15, 0.0, 0.04, OFFWHITE, bottom=True)
    beam("IRON", w.p(bu, bv + 0.06, 0.03), w.p(bu, bv + 0.06, 0.85), 0.028, 0.028, GALV, True)
    beam("IRON", w.p(bu, bv - 0.40, 0.03), w.p(bu, bv - 0.40, 0.85), 0.024, 0.024, GALV, True)
    for sgn in (-1.0, 1.0):
        pts_b = [w.p(bu + sgn * 0.022, bv - 0.36, 0.16), w.p(bu + sgn * 0.022, bv - 0.36, 0.78), w.p(bu + sgn * 0.022, bv + 0.02, 0.78), w.p(bu + sgn * 0.022, bv + 0.02, 0.16)]
        if sgn > 0:
            pts_b = [pts_b[1], pts_b[0], pts_b[3], pts_b[2]]
        S("BLADE_SQ", pts_b, out=vscl(w.u, sgn))
        # Twin miniature spotlight heads flanking blade bracket (exact photo detail!)
        beam("IRON", w.p(bu, bv + 0.08, 0.45), w.p(bu + sgn * 0.38, bv + 0.08, 0.45), 0.018, 0.018, CHARCOAL)
        cyl("IRON", w.p(bu + sgn * 0.40, bv + 0.08, 0.45), w.p(bu + sgn * 0.34, bv - 0.02, 0.45), 0.035, 0.055, 6, CHARCOAL)

    # 7. Sidewalk Chalkboard A-Frame Pub Menu outside Horse Brass Pub!
    au = 8.45
    ad = 1.48
    ay = w.dem_at(au, ad) + WALK_LIFT
    R_af = mat_cols(w.u, UP, w.n)
    # Two tilted dark-oak frames forming an A-frame
    for sgn in (-1.0, 1.0):
        tilt = sgn * 0.16
        c_top = w.p(au, ay + 1.02, ad)
        c_bot = w.p(au + sgn * 0.24, ay, ad)
        # Left/right legs
        for dz_s in (-0.30, 0.30):
            beam("DARK_OAK", vadd(c_bot, vscl(w.n, dz_s)), vadd(c_top, vscl(w.n, dz_s)), 0.045, 0.045, WHITE, True)
        # Chalkboard face
        p_bl = vadd(w.p(au + sgn * 0.21, ay + 0.14, ad), vscl(w.n, -0.28 * sgn))
        p_br = vadd(w.p(au + sgn * 0.21, ay + 0.14, ad), vscl(w.n, 0.28 * sgn))
        p_tr = vadd(w.p(au + sgn * 0.03, ay + 0.96, ad), vscl(w.n, 0.28 * sgn))
        p_tl = vadd(w.p(au + sgn * 0.03, ay + 0.96, ad), vscl(w.n, -0.28 * sgn))
        S("CHALK_MENU", [p_bl, p_br, p_tr, p_tl], out=vscl(w.u, sgn))
    mark("PROP", w.p(au, ay + 0.52, ad), R_af, (0.56, 1.04, 0.68))


# ------------------------------------------------------------------------------------------------
# 11. Glowing 3D English Pub Interior (Mahogany Bar, Tap Towers, Booths, Dartboard, Bottle Shop)
# ------------------------------------------------------------------------------------------------
def build_interior():
    global OBJ
    OBJ = "HorseBrass_Interior"
    w = W_N

    # --- HORSE BRASS PUB MAIN ROOM (u = 0.6 .. 16.0, depth d = -0.22 .. -6.60) ---
    u0, u1 = 0.60, 16.00
    d_front, d_back = -0.20, -6.40
    y_fl = F_PUB
    y_ceil = F_PUB + 3.45

    # Warm dark-oak floor + beamed Tudor ceiling
    IN("WOOD_FLOOR", [w.p(u0, y_fl, d_front), w.p(u1, y_fl, d_front), w.p(u1, y_fl, d_back), w.p(u0, y_fl, d_back)], WHITE, out=UP)
    IN("CEIL_BEAM", [w.p(u0, y_ceil, d_back), w.p(u1, y_ceil, d_back), w.p(u1, y_ceil, d_front), w.p(u0, y_ceil, d_front)], WHITE, out=(0, -1, 0))
    # Exposed dark-oak transverse ceiling beams
    for k in range(6):
        bu = u0 + 1.2 + k * 2.60
        box("DARK_OAK", w.p(bu, y_ceil - 0.11, 0.5 * (d_front + d_back)), (0.20, 0.22, d_front - d_back), WHITE, R=mat_cols(w.u, UP, w.n), skip="t")

    # Back wall with illuminated Horse Brass Back-Bar bottle shelves & mirror (facing north toward Belmont windows!)
    IN("PUB_WALL", [w.p(u0, y_fl, d_back), w.p(u1, y_fl, d_back), w.p(u1, y_ceil, d_back), w.p(u0, y_ceil, d_back)], WHITE, out=w.n)
    # Illuminated mirrored oak Back-Bar cabinet (u = 1.6 .. 10.6, right behind the long bar counter!)
    bb0, bb1 = 1.60, 10.60
    box("DARK_OAK", w.p(0.5 * (bb0 + bb1), y_fl + 1.48, d_back + 0.18), (bb1 - bb0 + 0.24, 2.96, 0.36), WHITE, R=mat_cols(w.u, UP, w.n), skip="b")
    IN("BACKBAR", [w.p(bb0, y_fl + 0.92, d_back + 0.37), w.p(bb1, y_fl + 0.92, d_back + 0.37), w.p(bb1, y_fl + 2.74, d_back + 0.37), w.p(bb0, y_fl + 2.74, d_back + 0.37)], WHITE, out=w.n)
    # Back-bar cornice cap + glowing amber under-valance light strip
    box("DARK_OAK", w.p(0.5 * (bb0 + bb1), y_fl + 2.86, d_back + 0.34), (bb1 - bb0 + 0.38, 0.18, 0.52), WHITE, R=mat_cols(w.u, UP, w.n))
    EM("amber", [w.p(bb0 + 0.1, y_fl + 2.76, d_back + 0.38), w.p(bb1 - 0.1, y_fl + 2.76, d_back + 0.38), w.p(bb1 - 0.1, y_fl + 2.76, d_back + 0.54), w.p(bb0 + 0.1, y_fl + 2.76, d_back + 0.54)], out=(0, -1, 0))

    # East & West interior pub walls (warm pub wainscoting + memorabilia)
    IN("PUB_WALL", [w.p(u0, y_fl, d_back), w.p(u0, y_fl, d_front), w.p(u0, y_ceil, d_front), w.p(u0, y_ceil, d_back)], WHITE, out=w.u)
    IN("PUB_WALL", [w.p(u1, y_fl, d_front), w.p(u1, y_fl, d_back), w.p(u1, y_ceil, d_back), w.p(u1, y_ceil, d_front)], WHITE, out=vscl(w.u, -1.0))

    # --- LONG CARVED MAHOGANY & BRASS ENGLISH PUB BAR COUNTER (u = 1.8 .. 10.2, d = -3.85) ---
    bar0, bar1 = 1.80, 10.20
    d_bar = -3.85
    h_bar = 1.08
    # Main oak bar body + dark green/burgundy front recessed panels
    box("DARK_OAK", w.p(0.5 * (bar0 + bar1), y_fl + h_bar * 0.5, d_bar), (bar1 - bar0, h_bar, 0.58), PUB_OAK, R=mat_cols(w.u, UP, w.n), skip="b")
    for k in range(6):
        pu = bar0 + 0.25 + k * 1.34
        box("BURGUNDY", w.p(pu + 0.52, y_fl + 0.56, d_bar + 0.30), (1.02, 0.68, 0.04), WHITE, R=mat_cols(w.u, UP, w.n))
    # Overhanging polished dark-oak bar top
    box("DARK_OAK", w.p(0.5 * (bar0 + bar1), y_fl + h_bar + 0.035, d_bar + 0.06), (bar1 - bar0 + 0.16, 0.07, 0.78), mul(PUB_OAK, 1.15), R=mat_cols(w.u, UP, w.n))
    # Gleaming brass footrail along front of bar
    cyl("BRASS", w.p(bar0 + 0.1, y_fl + 0.18, d_bar + 0.44), w.p(bar1 - 0.1, y_fl + 0.18, d_bar + 0.44), 0.028, 0.028, 6, BRASS)
    for k in range(5):
        fu = bar0 + 0.35 + k * 1.92
        cyl("BRASS", w.p(fu, y_fl, d_bar + 0.44), w.p(fu, y_fl + 0.18, d_bar + 0.44), 0.022, 0.022, 5, BRASS, cap=False)
    # 4 Brass English Draft Beer Tap Towers & Cask Ale Hand-Pumps (Horse Brass signature!)
    for tu in (3.1, 4.9, 6.7, 8.5):
        cyl("BRASS", w.p(tu, y_fl + h_bar + 0.07, d_bar + 0.05), w.p(tu, y_fl + h_bar + 0.52, d_bar + 0.05), 0.055, 0.048, 7, BRASS)
        box("BRASS", w.p(tu, y_fl + h_bar + 0.52, d_bar + 0.05), (0.38, 0.07, 0.08), BRASS, R=mat_cols(w.u, UP, w.n))
        for tap_off in (-0.12, 0.0, 0.12):
            cyl("DARK_OAK", w.p(tu + tap_off, y_fl + h_bar + 0.55, d_bar + 0.09), w.p(tu + tap_off, y_fl + h_bar + 0.72, d_bar + 0.13), 0.014, 0.020, 5, BURGUNDY_HI)
    # 7 Classic Turned-Wood Pub Barstools facing the bar
    for k in range(7):
        su = bar0 + 0.65 + k * 1.18
        sd = d_bar + 0.76
        cyl("DARK_OAK", w.p(su, y_fl, sd), w.p(su, y_fl + 0.05, sd), 0.21, 0.18, 7, DARK_OAK)
        cyl("DARK_OAK", w.p(su, y_fl + 0.05, sd), w.p(su, y_fl + 0.70, sd), 0.042, 0.042, 6, DARK_OAK, cap=False)
        cyl("BURGUNDY", w.p(su, y_fl + 0.70, sd), w.p(su, y_fl + 0.78, sd), 0.19, 0.18, 8, WHITE)

    # --- 3 HIGH-BACK WOODEN & BURGUNDY-LEATHER PUB BOOTHS RIGHT BEHIND THE FRONT WINDOWS! ---
    def pub_booth(bu, bd):
        R_b = mat_cols(w.u, UP, w.n)
        # Left & right facing benches with high oak backs & burgundy cushioned seats
        for s in (-1.0, 1.0):
            box("DARK_OAK", w.p(bu + s * 0.72, y_fl + 0.22, bd), (0.48, 0.44, 1.15), WHITE, R=R_b, skip="b")
            box("BURGUNDY", w.p(bu + s * 0.70, y_fl + 0.46, bd), (0.44, 0.08, 1.12), WHITE, R=R_b)
            box("DARK_OAK", w.p(bu + s * 0.94, y_fl + 0.68, bd), (0.10, 1.32, 1.18), WHITE, R=R_b, skip="b")
            box("BURGUNDY", w.p(bu + s * 0.87, y_fl + 0.82, bd), (0.07, 0.68, 1.10), WHITE, R=R_b)
        # Heavy oak pub table + pedestal + warm glowing amber candle lamp & 2 pint glasses!
        box("DARK_OAK", w.p(bu, y_fl + 0.76, bd), (0.76, 0.055, 1.10), PUB_OAK, R=R_b)
        box("IRON", w.p(bu, y_fl + 0.37, bd), (0.10, 0.74, 0.10), IRON_BLK, R=R_b, skip="bt")
        # Glowing table candle globe (super warm read through leaded-glass windows at dusk!)
        cyl("BRASS", w.p(bu, y_fl + 0.79, bd), w.p(bu, y_fl + 0.96, bd), 0.055, 0.068, 6, WHITE, sw="amber")
        for po in (-0.26, 0.24):
            cyl("BRASS", w.p(bu + 0.16, y_fl + 0.79, bd + po), w.p(bu + 0.18, y_fl + 0.94, bd + po), 0.032, 0.042, 6, WHITE, sw="gold")

    pub_booth(2.90, -1.25)   # Behind East leaded window 1
    pub_booth(7.15, -1.25)   # Behind Center-East leaded window 2
    pub_booth(13.85, -1.25)  # Behind West pub leaded window 3

    # --- AUTHENTIC BRISTLE DARTBOARD STATION (Clearly visible from front windows on east & west pub walls!) ---
    # Station 1: Mounted on a freestanding timber dart-lane backboard facing North at u = 13.85, d = -3.80 (DIRECTLY visible through window 3!)
    du_d, dd_d = 13.90, -3.75
    box("DARK_OAK", w.p(du_d, y_fl + 1.45, dd_d - 0.10), (1.75, 2.90, 0.16), WHITE, R=mat_cols(w.u, UP, w.n), skip="b")
    # Open dartboard timber cabinet + crisp painted bristle dartboard + overhead warm brass lamp
    box("DARK_OAK", w.p(du_d, y_fl + 1.72, dd_d + 0.02), (1.28, 0.96, 0.08), PUB_OAK, R=mat_cols(w.u, UP, w.n))
    IN("DARTBOARD", [w.p(du_d - 0.56, y_fl + 1.30, dd_d + 0.07), w.p(du_d + 0.56, y_fl + 1.30, dd_d + 0.07), w.p(du_d + 0.56, y_fl + 2.14, dd_d + 0.07), w.p(du_d - 0.56, y_fl + 2.14, dd_d + 0.07)], WHITE, out=w.n)
    # Dedicated brass dartboard spotlight hood
    beam("BRASS", w.p(du_d, y_fl + 2.38, dd_d), w.p(du_d, y_fl + 2.38, dd_d + 0.36), 0.025, 0.025, BRASS)
    cyl("BRASS", w.p(du_d - 0.22, y_fl + 2.36, dd_d + 0.36), w.p(du_d + 0.22, y_fl + 2.36, dd_d + 0.36), 0.045, 0.045, 6, WHITE, sw="warm")

    # Station 2: Secondary dartboard on the West pub interior wall (u = 15.88, d = -2.1)
    IN("DARTBOARD", [w.p(u1 - 0.04, y_fl + 1.30, -2.55), w.p(u1 - 0.04, y_fl + 1.30, -1.55), w.p(u1 - 0.04, y_fl + 2.15, -1.55), w.p(u1 - 0.04, y_fl + 2.15, -2.55)], WHITE, out=vscl(w.u, -1.0))

    # --- 6 WARM GLOWING PUB CEILING PENDANT LAMPS (Classic amber stained-glass English tavern shades!) ---
    for pu, pd in ((2.9, -1.3), (7.15, -1.3), (13.85, -1.3), (3.8, -3.5), (7.6, -3.5), (10.6, -2.2)):
        cyl("BRASS", w.p(pu, y_ceil, pd), w.p(pu, y_ceil - 0.65, pd), 0.014, 0.014, 5, BRASS, cap=False)
        cyl("BRASS", w.p(pu, y_ceil - 0.85, pd), w.p(pu, y_ceil - 0.62, pd), 0.24, 0.07, 8, WHITE, cap=True, cap0=False, sw="amber")
        cyl("BRASS", w.p(pu, y_ceil - 0.90, pd), w.p(pu, y_ceil - 0.82, pd), 0.07, 0.07, 6, WHITE, sw="warm")

    # Overhead hanging brass pint-glass rack above the long mahogany bar + glistening pint mugs on bar top!
    box("DARK_OAK", w.p(6.0, y_ceil - 0.72, d_bar + 0.05), (7.80, 0.08, 0.56), WHITE, R=mat_cols(w.u, UP, w.n))
    for rx in (2.6, 5.2, 7.8, 9.4):
        cyl("BRASS", w.p(rx, y_ceil, d_bar + 0.05), w.p(rx, y_ceil - 0.72, d_bar + 0.05), 0.016, 0.016, 5, BRASS, cap=False)
    for pu_g in (2.6, 3.8, 5.6, 7.4, 9.1):
        cyl("BRASS", w.p(pu_g, y_fl + h_bar + 0.07, d_bar + 0.28), w.p(pu_g, y_fl + h_bar + 0.22, d_bar + 0.28), 0.032, 0.042, 6, WHITE, sw="gold")
    # 2 Round oak pedestal pub tables & 4 classic tavern chairs in center pub aisle
    for tu_t, td_t in ((4.8, -2.25), (10.55, -2.45)):
        cyl("IRON", w.p(tu_t, y_fl, td_t), w.p(tu_t, y_fl + 0.05, td_t), 0.24, 0.18, 7, IRON_BLK)
        cyl("IRON", w.p(tu_t, y_fl + 0.05, td_t), w.p(tu_t, y_fl + 0.74, td_t), 0.045, 0.045, 6, IRON_BLK, cap=False)
        cyl("DARK_OAK", w.p(tu_t, y_fl + 0.74, td_t), w.p(tu_t, y_fl + 0.80, td_t), 0.46, 0.46, 10, PUB_OAK)
        cyl("BRASS", w.p(tu_t, y_fl + 0.80, td_t), w.p(tu_t, y_fl + 0.94, td_t), 0.048, 0.056, 6, WHITE, sw="amber")
        for ang in (0.4, 3.54):
            cu_c, cd_c = tu_t + math.cos(ang) * 0.62, td_t + math.sin(ang) * 0.62
            cyl("DARK_OAK", w.p(cu_c, y_fl, cd_c), w.p(cu_c, y_fl + 0.45, cd_c), 0.035, 0.035, 5, DARK_OAK, cap=False)
            cyl("DARK_OAK", w.p(cu_c, y_fl + 0.45, cd_c), w.p(cu_c, y_fl + 0.50, cd_c), 0.20, 0.20, 7, PUB_OAK)
            box("DARK_OAK", w.p(cu_c + math.cos(ang) * 0.17, y_fl + 0.74, cd_c + math.sin(ang) * 0.17), (0.32, 0.46, 0.05), DARK_OAK, R=mat_cols(w.u, UP, w.n))

    # --- ADJACENT WEST BAY 1 ("BEER TO GO") VISIBLE BOTTLE-SHOP INTERIOR ---
    bu0, bu1 = 22.80, 26.95
    y_wf = F_WEST
    IN("WOOD_FLOOR", [w.p(bu0, y_wf, -0.30), w.p(bu1, y_wf, -0.30), w.p(bu1, y_wf, -3.40), w.p(bu0, y_wf, -3.40)], WHITE, out=UP)
    IN("CEIL_BEAM", [w.p(bu0, y_wf + 2.85, -3.40), w.p(bu1, y_wf + 2.85, -3.40), w.p(bu1, y_wf + 2.85, -0.30), w.p(bu0, y_wf + 2.85, -0.30)], WHITE, out=(0, -1, 0))
    # Glowing refrigerated craft beer cooler doors & bottle racks behind the French doors!
    IN("BEER_COOLER", [w.p(bu0, y_wf + 0.05, -3.35), w.p(bu1, y_wf + 0.05, -3.35), w.p(bu1, y_wf + 2.55, -3.35), w.p(bu0, y_wf + 2.55, -3.35)], WHITE, out=w.n)
    # Warm ceiling strip light inside bottle shop
    EM("warm", [w.p(bu0 + 0.6, y_wf + 2.82, -1.3), w.p(bu1 - 0.6, y_wf + 2.82, -1.3), w.p(bu1 - 0.6, y_wf + 2.82, -1.8), w.p(bu0 + 0.6, y_wf + 2.82, -1.8)], out=(0, -1, 0))


# ------------------------------------------------------------------------------------------------
# 12. Site, DEM-Draped Sidewalk, Brick Planters & Sidewalk Furniture
# ------------------------------------------------------------------------------------------------
def drape_quad(band, pts_xz, lift, col=WHITE):
    """Draped ground quad following exact bilinear dem(x, z) + lift."""
    pts = [(x, dem(x, z) + lift, z) for x, z in pts_xz]
    G(band, pts, col, out=UP)


def curb_edge(pts_xz, lift, drop=0.22, col=CONC_TINT):
    for (x0, z0), (x1, z1) in zip(pts_xz, pts_xz[1:]):
        y0, y1 = dem(x0, z0) + lift, dem(x1, z1) + lift
        dx, dz = x1 - x0, z1 - z0
        L = max(math.hypot(dx, dz), 1e-6)
        nrm = (dz / L, 0.0, -dx / L)
        G("CONC", [(x0, y0 - drop, z0), (x1, y1 - drop, z1), (x1, y1, z1), (x0, y0, z0)], mul(col, 0.86), out=nrm)


def sidewalk_table(w, u, d):
    """Classic dark-oak outdoor English pub sidewalk table & twin benches."""
    y = w.dem_at(u, d) + WALK_LIFT
    R = mat_cols(w.u, UP, w.n)
    # Table planks
    for k in range(3):
        box("DARK_OAK", w.p(u, y + 0.74, d + (k - 1) * 0.24), (1.65, 0.045, 0.21), PUB_OAK, R=R)
    # Twin benches
    for s in (-1.0, 1.0):
        box("DARK_OAK", w.p(u, y + 0.44, d + s * 0.58), (1.65, 0.045, 0.24), mul(PUB_OAK, 0.92), R=R)
        for ex in (-0.56, 0.56):
            beam("IRON", w.p(u + ex, y, d + s * 0.56), w.p(u + ex, y + 0.73, d + s * 0.20), 0.06, 0.045, IRON_BLK)
    for ex in (-0.56, 0.56):
        beam("IRON", w.p(u + ex, y + 0.40, d - 0.64), w.p(u + ex, y + 0.40, d + 0.64), 0.045, 0.06, IRON_BLK, True)
    mark("PROP", w.p(u, y + 0.38, d), R, (1.68, 0.76, 1.40))


def build_site():
    global OBJ
    OBJ = "HorseBrass_Site"
    w = W_N

    # --- SE BELMONT CONCRETE SIDEWALK (draped on exact DEM from building wall out to surveyed PBOT curb Z=-653.23) ---
    n_seg = 10
    us = [w.L * i / n_seg for i in range(n_seg + 1)]
    curb_pts = []
    for a, b in zip(us, us[1:]):
        p0 = w.p(a, 0.0, -0.05)
        p1 = w.p(b, 0.0, -0.05)
        c0 = (p0[0], Z_CURB)
        c1 = (p1[0], Z_CURB)
        drape_quad("CONC", [(p0[0], p0[2]), (p1[0], p1[2]), c1, c0], WALK_LIFT, CONC_TINT)
        curb_pts.append(c0)
    curb_pts.append((w.p(w.L, 0.0, 0.0)[0], Z_CURB))
    curb_edge(curb_pts, WALK_LIFT, 0.26, CONC_TINT)

    # Sidewalk return edges on East & West ends
    for u_end, sgn in ((0.0, -1.0), (w.L, 1.0)):
        p_in = w.p(u_end, 0.0, 0.0)
        curb_edge([(p_in[0], p_in[2]), (p_in[0], Z_CURB)] if sgn > 0 else [(p_in[0], Z_CURB), (p_in[0], p_in[2])], WALK_LIFT, 0.26, CONC_TINT)

    # --- REAR SOUTH ASPHALT PARKING APRON (draped on exact DEM) ---
    xs_r = [V6[0], 521.5, 530.0, 539.0, V1[0]]
    for x0, x1 in zip(xs_r, xs_r[1:]):
        drape_quad("ASPH", [(x0, V1[1] - 0.10), (x1, V1[1] - 0.10), (x1, Z_REAR_LOT), (x0, Z_REAR_LOT)], LOT_LIFT, WHITE)

    # --- LOW RED-BRICK PLANTER WALLS & BOXWOOD SHRUBS ALONG WEST BAYS (EXACT match to bldg_1S2E06BB-9702-B3.jpg!) ---
    for pa, pb, seed in ((21.45, 22.80, 11), (26.95, 28.45, 22)):
        py = w.dem_at(0.5 * (pa + pb), 0.35) + WALK_LIFT
        w.b("BRICK", pa, pb, Y_FOUND, py + 0.36, 0.0, 0.72, BRICK_TINT, top=True)
        w.b("BRICK", pa - 0.02, pb + 0.02, py + 0.34, py + 0.41, 0.64, 0.76, BRICK_DARK, top=True)
        pc = w.p(0.5 * (pa + pb), py + 0.34, 0.36)
        shrub_cluster(pc[0], pc[1], pc[2], 0.55, 0.68, 0.34, seed=seed)

    # --- WOODEN HALF-BARREL PLANTERS AT OLD BELMONT SQUARE PORTICO (EXACT match to photo left!) ---
    for bu, seed in ((17.15, 31), (20.75, 32)):
        by = w.dem_at(bu, 1.02) + WALK_LIFT
        bc = w.p(bu, by, 1.02)
        cyl("DARK_OAK", bc, (bc[0], bc[1] + 0.46, bc[2]), 0.22, 0.27, 8, PUB_OAK, cap=True)
        cyl("IRON", (bc[0], bc[1] + 0.14, bc[2]), (bc[0], bc[1] + 0.18, bc[2]), 0.245, 0.252, 8, IRON_BLK, cap=False)
        cyl("IRON", (bc[0], bc[1] + 0.36, bc[2]), (bc[0], bc[1] + 0.40, bc[2]), 0.268, 0.274, 8, IRON_BLK, cap=False)
        shrub_cluster(bc[0], bc[1] + 0.42, bc[2], 0.30, 0.44, 0.30, seed=seed)
        mark("PROP", (bc[0], bc[1] + 0.40, bc[2]), None, (0.58, 0.80, 0.58))

    # --- SIDEWALK FURNITURE ALONG HORSE BRASS PUB & BELMONT FRONTAGE ---
    # 2 Classic outdoor pub sidewalk tables/benches under the Horse Brass Pub awnings + wrought-iron patio rail
    sidewalk_table(w, 3.05, 1.35)
    sidewalk_table(w, 13.95, 1.35)
    for ra, rb in ((1.65, 4.45), (12.55, 15.35)):
        rd = 2.28
        for su in (ra, 0.5 * (ra + rb), rb):
            sy = w.dem_at(su, rd) + WALK_LIFT
            cyl("IRON", w.p(su, sy - 0.04, rd), w.p(su, sy + 0.92, rd), 0.030, 0.026, 6, IRON_BLK)
            cyl("BRASS", w.p(su, sy + 0.92, rd), w.p(su, sy + 0.99, rd), 0.040, 0.020, 6, BRASS)
        y_a = w.dem_at(ra, rd) + WALK_LIFT
        y_b = w.dem_at(rb, rd) + WALK_LIFT
        beam("IRON", w.p(ra, y_a + 0.84, rd), w.p(rb, y_b + 0.84, rd), 0.036, 0.036, IRON_BLK, True)
        beam("IRON", w.p(ra, y_a + 0.32, rd), w.p(rb, y_b + 0.32, rd), 0.024, 0.024, IRON_BLK, True)

    # Brick tree-well curb near West Belmont sidewalk (matching the real street tree pit in bldg_1S2E06BB-9702-B3.jpg!)
    tu_w, td_w = 22.8, 2.55
    ty_w = w.dem_at(tu_w, td_w) + WALK_LIFT
    R_tw = mat_cols(w.u, UP, w.n)
    for s in (-1.0, 1.0):
        box("BRICK", w.p(tu_w, ty_w + 0.05, td_w + s * 0.56), (1.35, 0.14, 0.12), BRICK_DARK, R=R_tw)
        box("BRICK", w.p(tu_w + s * 0.62, ty_w + 0.05, td_w), (0.12, 0.14, 1.12), BRICK_DARK, R=R_tw)

    # 3 Portland black steel U-staple bike racks near Belmont curb (Z ~ -652.5)
    for ru in (5.60, 6.55, 7.50):
        rd = 2.55
        ry = w.dem_at(ru, rd) + WALK_LIFT
        pts_u = [
            w.p(ru - 0.34, ry - 0.04, rd),
            w.p(ru - 0.34, ry + 0.68, rd),
            w.p(ru - 0.20, ry + 0.82, rd),
            w.p(ru + 0.20, ry + 0.82, rd),
            w.p(ru + 0.34, ry + 0.68, rd),
            w.p(ru + 0.34, ry - 0.04, rd),
        ]
        for a, b in zip(pts_u, pts_u[1:]):
            cyl("IRON", a, b, 0.025, 0.025, 5, IRON_BLK, cap=False)
        mark("PROP", w.p(ru, ry + 0.41, rd), mat_cols(w.u, UP, w.n), (0.76, 0.82, 0.12))

    # Vintage cast-iron street trash receptacle near curb
    tu, td = 16.25, 2.50
    ty = w.dem_at(tu, td) + WALK_LIFT
    tc = w.p(tu, ty, td)
    cyl("IRON", tc, (tc[0], tc[1] + 0.88, tc[2]), 0.26, 0.29, 8, PUB_GREEN, cap=False)
    cyl("IRON", (tc[0], tc[1] + 0.88, tc[2]), (tc[0], tc[1] + 1.02, tc[2]), 0.31, 0.18, 8, IRON_BLK, cap=True)
    mark("PROP", (tc[0], tc[1] + 0.50, tc[2]), None, (0.62, 1.02, 0.62))

    # 2 Portland newspaper/weekly boxes (Willamette Week / Mercury style!)
    for idx, (nu, col) in enumerate(((11.95, NEWS_RED), (12.45, NEWS_BLUE))):
        nd = 2.55
        ny = w.dem_at(nu, nd) + WALK_LIFT
        R_n = mat_cols(w.u, UP, w.n)
        box("PAINT", w.p(nu, ny + 0.72, nd), (0.42, 0.60, 0.38), col, R=R_n, skip="b")
        box("IRON", w.p(nu, ny + 0.21, nd), (0.10, 0.42, 0.10), IRON_BLK, R=R_n, skip="bt")
        S("FLYER", [w.p(nu - 0.16, ny + 0.56, nd + 0.196), w.p(nu + 0.16, ny + 0.56, nd + 0.196), w.p(nu + 0.16, ny + 0.94, nd + 0.196), w.p(nu - 0.16, ny + 0.94, nd + 0.196)], out=w.n)
        mark("PROP", w.p(nu, ny + 0.51, nd), R_n, (0.42, 1.02, 0.38))

    # 4 Steel protective bollards flanking the rear service doors (South wall)
    for bu in (7.45, 9.35, 19.15, 21.65):
        bp = W_S_E.p(bu, 0.0, 0.62)
        by = dem(bp[0], bp[2]) + LOT_LIFT
        cyl("IRON", (bp[0], by - 0.05, bp[2]), (bp[0], by + 0.96, bp[2]), 0.075, 0.075, 8, CHARCOAL)
        cyl("PAINT", (bp[0], by + 0.76, bp[2]), (bp[0], by + 0.88, bp[2]), 0.079, 0.079, 8, SAFETY, cap=False)
        mark("BOLLARD", (bp[0], by, bp[2]))


# ------------------------------------------------------------------------------------------------
# 13. Structural & Floor Physics Colliders (HorseBrass_Markers)
# ------------------------------------------------------------------------------------------------
def build_colliders():
    lo = MIN_DEM - 0.40
    # 7 perimeter building walls (BOX_*)
    solid_wall(W_N, 0.0, W_N.L, lo, Y_PARAPET, -0.45, 0.12)
    solid_wall(W_E, 0.0, W_E.L, lo, Y_PARAPET, -0.45, 0.10)
    solid_wall(W_S_E, 0.0, W_S_E.L, lo, Y_PARAPET, -0.45, 0.10)
    solid_wall(W_S_W, 0.0, W_S_W.L, lo, Y_PARAPET, -0.45, 0.10)
    solid_wall(W_W1, 0.0, W_W1.L, lo, Y_PARAPET, -0.45, 0.10)
    solid_wall(W_W_STEP, 0.0, W_W_STEP.L, lo, Y_PARAPET, -0.35, 0.08)
    solid_wall(W_W2, 0.0, W_W2.L, lo, Y_PARAPET, -0.45, 0.10)
    # Central projecting portico mass + hanging sign bracket clearance box
    solid_wall(W_N, 16.50, 21.40, lo, Y_GABLE_PEAK, 0.0, 0.74)
    solid_wall(W_N, 10.45, 10.75, Y_BELT - 0.90, Y_BELT + 0.65, 0.40, 2.00)
    # Walkable roof deck floor slab (FLOOR_*)
    mark("FLOOR", (0.5 * (V3[0] + V2[0]), Y_ROOF - 0.15, 0.5 * (V2[1] + V1[1])), None, (33.5, 0.30, 22.0))
    # Interior ground floor slabs
    mark("FLOOR", (539.5, F_PUB - 0.15, -646.5), None, (15.5, 0.30, 6.4))
    mark("FLOOR", (522.5, F_WEST - 0.15, -647.5), None, (10.5, 0.30, 4.0))

    # Sloped sidewalk & rear apron slabs matching DEM gradient
    def sloped_slab(x0, x1, z0, z1, lift):
        h = lambda x, z: dem(x, z) + lift
        xm, zm = 0.5 * (x0 + x1), 0.5 * (z0 + z1)
        ex = (x1 - x0, h(x1, zm) - h(x0, zm), 0.0)
        ez = (0.0, h(xm, z1) - h(xm, z0), z1 - z0)
        up = unit(vcross(ez, ex))
        if up[1] < 0.0:
            up = vscl(up, -1.0)
        X = unit(ex)
        Z = vcross(X, up)
        c = vsub((xm, h(xm, zm), zm), vscl(up, 0.15))
        mark("FLOOR", c, mat_cols(X, up, Z), (vlen(ex), 0.30, vlen(ez)))

    sloped_slab(V3[0], V2[0], Z_CURB, V2[1], WALK_LIFT)
    sloped_slab(V6[0], V1[0], V1[1], Z_REAR_LOT, LOT_LIFT)


# ------------------------------------------------------------------------------------------------
# 14. Pure-NumPy 2048x2048 PBR Texture Engine + TrueType Outline Rasterizer (Zero PIL!)
# ------------------------------------------------------------------------------------------------
def write_png(path, arr):
    a = (np.clip(arr, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)
    h, w, c = a.shape
    raw = np.zeros((h, w * c + 1), np.uint8)
    raw[:, 1:] = a.reshape(h, -1)
    raw[1:, 1:] = (a[1:].astype(np.int16) - a[:-1].astype(np.int16)).astype(np.uint8).reshape(h - 1, -1)
    raw[1:, 0] = 2
    chunk = lambda tag, d: struct.pack(">I", len(d)) + tag + d + struct.pack(">I", zlib.crc32(tag + d) & 0xFFFFFFFF)
    ihdr = struct.pack(">IIBBBBB", w, h, 8, {3: 2, 4: 6}[c], 0, 0, 0)
    Path(path).write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw.tobytes(), 6)) + chunk(b"IEND", b""))


def noise2d(h, w, hm, wm, beta=1.0, lo=0.0, hi=1e9, seed=0):
    g = np.random.default_rng(seed)
    fy = np.fft.fftfreq(h)[:, None] * h / max(hm, 1e-3)
    fx = np.fft.rfftfreq(w)[None, :] * w / max(wm, 1e-3)
    f = np.hypot(fy, fx)
    amp = np.where((f >= max(lo, 1e-6)) & (f <= hi), 1.0 / np.maximum(f, 1e-3) ** beta, 0.0)
    a = np.fft.irfft2(amp * np.exp(2j * np.pi * g.random(f.shape)), (h, w))
    return np.clip((a - a.mean()) / (a.std() + 1e-12) * 0.18 + 0.5, 0.0, 1.0)


def blur2d(a, r):
    fy = np.fft.fftfreq(a.shape[0])[:, None]
    fx = np.fft.rfftfreq(a.shape[1])[None, :]
    return np.fft.irfft2(np.fft.rfft2(a) * np.exp(-2.0 * (math.pi * r) ** 2 * (fx ** 2 + fy ** 2)), a.shape)


def normal_from(h, strength):
    r = lambda dy, dx: np.roll(np.roll(h, dy, 0), dx, 1)
    dx = (r(-1, -1) + 2.0 * r(0, -1) + r(1, -1) - r(-1, 1) - 2.0 * r(0, 1) - r(1, 1)) / 8.0 * strength
    dy = (r(-1, -1) + 2.0 * r(-1, 0) + r(-1, 1) - r(1, -1) - 2.0 * r(1, 0) - r(1, 1)) / 8.0 * strength
    n = np.dstack([-dx, dy, np.ones_like(h)])
    return n / np.linalg.norm(n, axis=2, keepdims=True) * 0.5 + 0.5


def ao_from(h, radius=4.0, strength=0.45):
    low = blur2d(h, radius)
    return np.clip(1.0 - np.clip(low - h, 0.0, 1.0) * strength * 4.0, 0.42, 1.0)


def ramp(t, *cols):
    C = np.array(cols, float) / 255.0
    t = np.clip(t, 0.0, 1.0) * (len(C) - 1)
    i = np.minimum(t.astype(int), len(C) - 2)
    f = (t - i)[..., None]
    return C[i] * (1.0 - f) + C[i + 1] * f


def running_bond(h, w, rows, cols, jx=4.0, jy=3.0, seed=0):
    g = np.random.default_rng(seed)
    y, x = np.mgrid[0:h, 0:w] + 0.5
    r = (y / h * rows).astype(int) % rows
    xs = (x / w * cols + (r % 2) * 0.5) % cols
    c = xs.astype(int) % cols
    ex = np.minimum(xs - c, c + 1.0 - xs) * w / cols
    fy = y / h * rows - np.floor(y / h * rows)
    ey = np.minimum(fy, 1.0 - fy) * h / rows
    joint = np.clip(1.0 - np.minimum(ex - jx * 0.5, ey - jy * 0.5), 0.0, 1.0)
    r1 = g.random((rows, cols))[r, c]
    r2 = g.random((rows, cols))[r, c]
    return joint, r1, r2, np.minimum(ex, ey)


# --- Pure-NumPy TrueType Outline Font Reader (no PIL required!) ---
class TTFont:
    def __init__(self, names, idx=0):
        roots = ("/System/Library/Fonts/Supplemental", "/System/Library/Fonts", "/usr/share/fonts/truetype/dejavu", "C:/Windows/Fonts")
        for n in names:
            for r in roots:
                p = Path(r) / n
                if p.exists():
                    self.path = p
                    break
            else:
                continue
            break
        else:
            raise FileNotFoundError(f"No font found from {names}")
        b = self.b = self.path.read_bytes()
        o = 0
        if b[:4] == b"ttcf":
            cnt = struct.unpack(">I", b[8:12])[0]
            o = struct.unpack(f">{cnt}I", b[12:12 + 4 * cnt])[min(idx, cnt - 1)]
        ntab = struct.unpack(">H", b[o + 4:o + 6])[0]
        self.t = {
            b[o + 12 + 16 * i:o + 16 + 16 * i].decode("latin1"): struct.unpack(">I", b[o + 20 + 16 * i:o + 24 + 16 * i])[0]
            for i in range(ntab)
        }
        self.em = self._u("H", self.t["head"] + 18)
        self.long = self._u("h", self.t["head"] + 50)
        self.nh = self._u("H", self.t["hhea"] + 34)
        c = self.t["cmap"]
        self.map = {}
        for i in range(self._u("H", c + 2)):
            q = c + self._u("I", c + 8 + 8 * i)
            if self._u("H", q) == 4:
                n = self._u("H", q + 6) // 2
                arr = lambda k: struct.unpack(f">{n}H", b[q + 14 + 2 * n * k + (2 if k else 0):q + 14 + 2 * n * (k + 1) + (2 if k else 0)])
                for k, (end, st, dl, ro) in enumerate(zip(arr(0), arr(1), arr(2), arr(3))):
                    for ch in range(st, min(end, 0x2200) + 1):
                        g = (ch + dl) & 65535 if ro == 0 else self._u("H", q + 16 + 6 * n + 2 * k + ro + 2 * (ch - st))
                        self.map.setdefault(ch, g if ro == 0 or g == 0 else (g + dl) & 65535)

    def _u(self, fmt, off):
        return struct.unpack_from(">" + fmt, self.b, off)[0]

    def adv(self, g):
        return self._u("H", self.t["hmtx"] + 4 * min(g, self.nh - 1))

    def glyph(self, g):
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
                out += [[(x * m[0] + y * m[2] + dx, x * m[1] + y * m[3] + dy, on) for x, y, on in k] for k in self.glyph(gi)]
                if not (fl & 32):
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
            v, coords = 0, []
            for f in fl:
                if f & sh:
                    v += self.b[p] if (f & same) else -self.b[p]
                    p += 1
                elif not (f & same):
                    v += self._u("h", p)
                    p += 2
                coords.append(v)
            ax.append(coords)
        i = 0
        for e in ends:
            out.append([(ax[0][k], ax[1][k], fl[k] & 1) for k in range(i, e + 1)])
            i = e + 1
        return out

    def outline(self, text, track=0.0):
        pen, out = 0.0, []
        for ch in text:
            g = self.map.get(ord(ch), 0)
            for c in self.glyph(g):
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
                        P += [a + (b - a) * t for t in np.linspace(0.0, 1.0, 7)[:-1]]
                        j += 1
                    else:
                        m = np.array(q[j + 1][:2], float)
                        b = np.array(q[j + 2][:2], float)
                        P += [a * (1.0 - t) ** 2 + 2.0 * m * t * (1.0 - t) + b * t * t for t in np.linspace(0.0, 1.0, 7)[:-1]]
                        j += 2
                if len(P) >= 3:
                    out.append(np.array(P) / self.em + (pen, 0.0))
            pen += self.adv(g) / self.em + track
        return out


_FONTS = {}


def get_font(kind):
    if kind not in _FONTS:
        spec = {
            "serif": (["Georgia Bold.ttf", "Times New Roman Bold.ttf", "DejaVuSerif-Bold.ttf"], 0),
            "italic": (["Georgia Bold Italic.ttf", "Times New Roman Bold Italic.ttf", "Georgia Bold.ttf", "DejaVuSerif-Bold.ttf"], 0),
            "sans": (["Trebuchet MS Bold.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf"], 0),
            "chalk": (["Chalkduster.ttf", "Arial Rounded Bold.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf"], 0),
        }[kind]
        _FONTS[kind] = TTFont(*spec)
    return _FONTS[kind]


def raster_polys(shape, polys, ss=2):
    H, W = shape
    m = np.zeros((H * ss, W * ss + 1), np.int32)
    for p in polys:
        p = np.asarray(p) * ss
        q = np.roll(p, -1, 0)
        for (x0, y0), (x1, y1) in zip(p, q):
            if y0 == y1:
                continue
            s = 1 if y1 > y0 else -1
            if s < 0:
                x0, y0, x1, y1 = x1, y1, x0, y0
            a, b = max(0, math.ceil(y0 - 0.5)), min(H * ss, math.ceil(y1 - 0.5))
            if b > a:
                r = np.arange(a, b)
                x = np.clip(np.ceil(x0 + (r + 0.5 - y0) * (x1 - x0) / (y1 - y0) - 0.5), 0, W * ss).astype(int)
                np.add.at(m, (r, x), s)
    return (np.cumsum(m, 1)[:, :-1] != 0).reshape(H, ss, W, ss).mean((1, 3))


class Canvas:
    def __init__(self, reg_map):
        self.reg_map = reg_map
        self.a = np.full((N, N, 3), 0.16, float)
        self.e = np.zeros((N, N, 3), float)
        self.h = np.full((N, N), 0.5, float)
        self.r = np.full((N, N), 0.55, float)
        self.met = np.zeros((N, N), float)

    def use(self, reg):
        x, y, w, h = self.reg_map[reg]
        sl = (slice(y, y + h), slice(x, x + w))
        self.A, self.E, self.H, self.R, self.MT = self.a[sl], self.e[sl], self.h[sl], self.r[sl], self.met[sl]
        self.w, self.ht = w, h
        return self

    def paint(self, m, col, em=0.0, h=None, met=None, rough=None):
        c = np.array(col, float) / 255.0
        mm = m[..., None]
        self.A[:] = self.A * (1.0 - mm) + c * mm
        ec = c * em if np.isscalar(em) else np.array(em, float) / 255.0
        self.E[:] = self.E * (1.0 - mm) + ec * mm
        if h is not None:
            self.H[:] = self.H * (1.0 - m) + h * m
        if met is not None:
            self.MT[:] = self.MT * (1.0 - m) + met * m
        if rough is not None:
            self.R[:] = self.R * (1.0 - m) + rough * m

    def rect(self, x, y, w, h, col, em=0.0, z=None, rough=None, met=None):
        sl = (slice(max(0, int(y)), min(self.ht, int(y + h))), slice(max(0, int(x)), min(self.w, int(x + w))))
        c = np.array(col, float) / 255.0
        self.A[sl] = c
        self.E[sl] = c * em if np.isscalar(em) else np.array(em, float) / 255.0
        if z is not None:
            self.H[sl] = z
        if rough is not None:
            self.R[sl] = rough
        if met is not None:
            self.MT[sl] = met

    def disc(self, cx, cy, rx, ry=None):
        yy, xx = np.mgrid[0:self.ht, 0:self.w] + 0.5
        ry = ry or rx
        d = np.hypot((xx - cx) / rx, (yy - cy) / ry)
        return np.clip((1.0 - d) * min(rx, ry) + 0.5, 0.0, 1.0)

    def line(self, x0, y0, x1, y1, width, col, em=0.0):
        a = max(0, int(min(x0, x1) - width - 1))
        b = max(0, int(min(y0, y1) - width - 1))
        c = min(self.w, int(max(x0, x1) + width + 2))
        d = min(self.ht, int(max(y0, y1) + width + 2))
        if c <= a or d <= b:
            return
        yy, xx = np.mgrid[b:d, a:c] + 0.5
        L2 = max((x1 - x0) ** 2 + (y1 - y0) ** 2, 1e-6)
        t = np.clip(((xx - x0) * (x1 - x0) + (yy - y0) * (y1 - y0)) / L2, 0.0, 1.0)
        m = np.clip(width * 0.5 + 0.5 - np.hypot(xx - x0 - t * (x1 - x0), yy - y0 - t * (y1 - y0)), 0.0, 1.0)[..., None]
        col_f = np.array(col, float) / 255.0
        sl = (slice(b, d), slice(a, c))
        self.A[sl] = self.A[sl] * (1.0 - m) + col_f * m
        self.E[sl] = self.E[sl] * (1.0 - m) + col_f * em * m

    def text(self, font_kind, body, x, y, w, h, track=0.02, fit=True):
        P = get_font(font_kind).outline(body, track=track)
        if not P:
            return np.zeros((self.ht, self.w), float)
        A = np.concatenate(P)
        lo, hi = A.min(0), A.max(0)
        sz = np.maximum(hi - lo, 1e-6)
        if fit:
            k = min(w / sz[0], h / sz[1])
            x = x + (w - sz[0] * k) * 0.5
            y = y + (h - sz[1] * k) * 0.5
            w, h = sz[0] * k, sz[1] * k
        Q = [np.c_[x + ((p[:, 0] - lo[0]) / sz[0]) * w, y + (1.0 - (p[:, 1] - lo[1]) / sz[1]) * h] for p in P]
        return raster_polys((self.ht, self.w), Q, ss=2)


def _gen_sheet(bands, rows, fn, norm_k):
    al = np.zeros((N, N, 3), float)
    nr = np.zeros((N, N, 3), float)
    om = np.ones((N, N, 3), float)
    for k, (h, hm, wm, _) in bands.items():
        r = slice(*rows[k])
        a, hgt, rough, met = fn(k, h, hm, wm)
        al[r] = np.clip(a, 0.004, 1.0)
        nr[r] = normal_from(hgt, norm_k.get(k, 2.2))
        om[r, :, 0] = ao_from(hgt, 4.0, 0.42)
        om[r, :, 1] = np.clip(rough, 0.06, 0.98)
        om[r, :, 2] = np.clip(met, 0.0, 1.0)
    return (al, nr, om)


def _masonry_band(k, h, hm, wm):
    w = N
    n = lambda b=1.0, lo=0.0, hi=1e9, s=0: noise2d(h, w, hm, wm, b, lo, hi, 200 + 19 * s + ord(k[0]))
    fine = n(0.3, 25.0, s=1)
    mid = n(1.2, 0.6, s=2)
    y, x = np.mgrid[0:h, 0:w]
    one = np.ones((h, w))
    if k == "BRICK":
        # Classic Portland red-terracotta running bond brick matching bldg_1S2E06BB-9702-B3.jpg
        j, r1, r2, e = running_bond(h, w, 24, 16, 4.5, 3.2, seed=45)
        a = ramp(0.12 + 0.72 * r1 + 0.35 * (mid - 0.5), (108, 44, 34), (144, 62, 46), (164, 74, 52), (126, 52, 40))
        a *= (0.86 + 0.28 * fine)[..., None]
        # Subtle white efflorescence & PNW damp moss streaks (visible in reference photo!)
        eff = np.clip((n(1.4, 0.4, 4.0, 7) - 0.68) * 3.5, 0.0, 0.35)
        a = a * (1.0 - eff[..., None]) + np.array([0.82, 0.79, 0.74]) * eff[..., None]
        mortar = np.array([0.52, 0.48, 0.44]) * (0.82 + 0.30 * fine)[..., None]
        a = a * (1.0 - j[..., None]) + mortar * j[..., None]
        return a, np.clip(e / 4.0, 0.0, 1.0) * 0.78 + 0.16 * fine, 0.84 + 0.10 * j, 0.0
    if k == "STUCCO":
        # Warm cream Tudor plaster / pebble-dash stucco
        peb = n(0.1, 35.0, 120.0, s=4)
        a = np.array([0.91, 0.86, 0.76]) * (0.84 + 0.26 * peb + 0.10 * (mid - 0.5))[..., None]
        return a, 0.55 * peb + 0.25 * mid, 0.90 - 0.08 * peb, 0.0
    if k == "CLAPBOARD":
        # Painted white horizontal wood clapboard siding (Old Belmont Square portico)
        boards = 12
        fy = (y / h * boards) % 1.0
        lap = np.clip(1.0 - fy * 14.0, 0.0, 1.0)
        gr = noise2d(h, w, hm * 16.0, wm * 0.5, 1.0, 0.5, seed=77)
        a = np.array([0.94, 0.935, 0.92]) * (0.94 + 0.08 * (gr - 0.5) - 0.28 * lap)[..., None]
        return a, (1.0 - fy) * 0.72 + 0.14 * gr, 0.62 + 0.14 * lap, 0.0
    if k == "SHINGLE":
        # Weathered dark cedar/composition mansard roof shingles with subtle PNW moss patina (matches photo!)
        j, r1, r2, e = running_bond(h, w, 12, 18, 3.0, 4.0, seed=91)
        a = ramp(0.15 + 0.65 * r1 + 0.35 * (mid - 0.5), (52, 54, 48), (74, 76, 66), (92, 92, 80), (62, 68, 52))
        moss = np.clip((n(1.3, 0.5, 6.0, s=9) - 0.54) * 2.4, 0.0, 0.55)
        a = a * (1.0 - moss[..., None]) + np.array([0.24, 0.31, 0.14]) * moss[..., None]
        a *= (0.85 + 0.25 * fine - 0.38 * j)[..., None]
        return a, np.clip(e / 5.0, 0.0, 1.0) * 0.75 + 0.22 * fine, 0.88 + 0.08 * moss, 0.0
    # COPING (white painted wood cornice / stone lintel)
    a = np.array([0.95, 0.94, 0.91]) * (0.92 + 0.10 * mid + 0.06 * (fine - 0.5))[..., None]
    return a, 0.50 + 0.18 * fine, 0.56 + 0.12 * mid, 0.0


def _timber_band(k, h, hm, wm):
    w = N
    n = lambda b=1.0, lo=0.0, hi=1e9, s=0: noise2d(h, w, hm, wm, b, lo, hi, 310 + 17 * s + ord(k[0]))
    fine = n(0.3, 28.0, s=1)
    mid = n(1.2, 0.6, s=2)
    gr = noise2d(h, w, hm * 16.0, wm * 0.5, 1.0, 0.5, seed=330 + ord(k[0]))
    y, x = np.mgrid[0:h, 0:w]
    if k == "DARK_OAK":
        a = ramp(0.2 + 0.65 * gr + 0.2 * (mid - 0.5), (42, 24, 14), (72, 42, 24), (96, 58, 34)) * (0.88 + 0.22 * fine)[..., None]
        return a, 0.65 * gr + 0.2 * fine, 0.52 + 0.16 * (1.0 - gr), 0.0
    if k == "GREEN_TRIM":
        a = ramp(0.2 + 0.6 * gr + 0.2 * (mid - 0.5), (18, 48, 30), (28, 68, 44), (38, 84, 54)) * (0.90 + 0.18 * fine)[..., None]
        return a, 0.5 + 0.28 * gr, 0.42 + 0.14 * mid, 0.0
    if k == "BURGUNDY":
        a = ramp(0.2 + 0.6 * gr + 0.2 * (mid - 0.5), (72, 18, 22), (108, 28, 34), (134, 38, 42)) * (0.90 + 0.18 * fine)[..., None]
        return a, 0.5 + 0.25 * gr, 0.36 + 0.14 * mid, 0.0
    if k == "CANVAS_GREEN":
        # Dark hunter-green canvas with Pacific Northwest top-slope weathering/moss patina (matches photo awning!)
        wv = 0.5 + 0.25 * np.sin(x * math.pi / 2.0) + 0.25 * np.sin(y * math.pi / 2.0)
        grad_moss = np.clip((y / h - 0.25) * 1.4, 0.0, 0.65) * np.clip((mid - 0.35) * 2.2, 0.0, 1.0)
        base = np.array([0.10, 0.25, 0.15]) * (0.82 + 0.28 * wv)[..., None]
        moss_c = np.array([0.36, 0.38, 0.14]) * (0.85 + 0.25 * fine)[..., None]
        a = base * (1.0 - grad_moss[..., None] * 0.65) + moss_c * (grad_moss[..., None] * 0.65)
        return a, 0.55 * wv + 0.25 * fine, 0.88 + 0.06 * grad_moss, 0.0
    # PAINT (tintable via vertex color)
    a = np.array([0.96, 0.96, 0.95]) * (0.92 + 0.10 * mid + 0.05 * (fine - 0.5))[..., None]
    return a, 0.50 + 0.20 * fine, 0.54 + 0.12 * mid, 0.0


def _metal_band(k, h, hm, wm):
    w = N
    fine = noise2d(h, w, hm, wm, 0.3, 25.0, seed=410 + ord(k[0]))
    mid = noise2d(h, w, hm, wm, 1.2, 0.8, seed=420 + ord(k[0]))
    if k == "IRON":
        a = np.array([0.15, 0.16, 0.18]) * (0.80 + 0.35 * mid + 0.10 * (fine - 0.5))[..., None]
        return a, 0.45 + 0.32 * fine, 0.46 + 0.18 * mid, 0.82
    if k == "BRASS":
        a = np.array([0.86, 0.69, 0.28]) * (0.86 + 0.22 * mid + 0.08 * (fine - 0.5))[..., None]
        return a, 0.50 + 0.14 * fine, 0.22 + 0.14 * mid, 0.92
    # GALV
    a = np.array([0.72, 0.74, 0.76]) * (0.84 + 0.28 * mid + 0.10 * (fine - 0.5))[..., None]
    return a, 0.50 + 0.22 * fine, 0.38 + 0.20 * mid, 0.84


def _ground_band(k, h, hm, wm):
    w = N
    n = lambda b=1.0, lo=0.0, hi=1e9, s=0: noise2d(h, w, hm, wm, b, lo, hi, 510 + 17 * s + ord(k[0]))
    fine = n(0.25, 35.0, s=1)
    mid = n(1.3, 0.35, s=2)
    y, x = np.mgrid[0:h, 0:w]
    if k == "CONC":
        gx = np.clip(1.0 - (np.minimum(x % (w / 4.0), w / 4.0 - x % (w / 4.0)) - 2.0) / 2.0, 0.0, 1.0)
        gy = np.clip(1.0 - (np.minimum(y % (h / 2.0), h / 2.0 - y % (h / 2.0)) - 1.5) / 1.5, 0.0, 1.0)
        g = np.maximum(gx, gy)
        v = (0.66 + 0.10 * (mid - 0.5) + 0.14 * (fine - 0.5)) * (1.0 - 0.42 * g)
        return np.dstack([v, v * 0.985, v * 0.955]), 0.45 * fine + 0.3 * mid - 0.85 * g, 0.88 - 0.06 * mid, 0.0
    if k == "ASPH":
        v = 0.28 + 0.18 * (fine - 0.5) + 0.08 * (mid - 0.5)
        return np.dstack([v, v * 1.005, v * 1.02]), 0.6 * fine + 0.3 * mid, 0.92 - 0.08 * mid, 0.0
    if k == "ROOF_MEMB":
        lap = np.clip(1.0 - np.abs(x % (w / 8.0) - w / 16.0) / 2.0, 0.0, 1.0)
        v = 0.56 - 0.18 * mid - 0.10 * lap + 0.08 * (fine - 0.5)
        return np.dstack([v, v * 0.99, v * 0.97]), 0.4 * fine + 0.35 * lap, 0.78 + 0.14 * mid, 0.05
    # FOLIAGE
    leaf = n(0.1, 18.0, 80.0, s=5)
    a = ramp(0.15 + 0.7 * leaf + 0.2 * (mid - 0.5), (28, 56, 22), (48, 86, 36), (72, 118, 48))
    return a, 0.5 * leaf + 0.3 * fine, 0.82, 0.0


def _gen_signage():
    c = Canvas(SIGN_REG)

    # 1. SIGN_MAIN: Heraldic double-sided hanging bracket sign "THE HORSE BRASS PUB"
    c.use("SIGN_MAIN")
    W, H = c.w, c.ht
    c.rect(0, 0, W, H, (20, 56, 34), em=0.22, rough=0.38)
    # Burgundy & gold double border
    c.rect(18, 18, W - 36, H - 36, (108, 28, 34), em=0.24)
    c.rect(38, 38, W - 76, H - 76, (216, 174, 72), em=0.45, met=0.75)
    c.rect(50, 50, W - 100, H - 100, (18, 50, 30), em=0.24)
    # Golden heraldic horse-brass medallion emblem in upper center!
    cx, cy = W * 0.5, H * 0.27
    c.paint(c.disc(cx, cy, 112), (224, 180, 74), em=0.65, h=0.82, met=0.85, rough=0.24)
    c.paint(c.disc(cx, cy, 92), (104, 26, 32), em=0.32, h=0.62)
    c.paint(c.disc(cx, cy, 74), (218, 174, 68), em=0.62, h=0.78, met=0.85)
    c.paint(c.disc(cx, cy, 52), (24, 58, 36), em=0.28, h=0.58)
    # Stylized golden horse-brass silhouette & horseshoe crescent inside medallion
    c.paint(np.clip(c.disc(cx, cy + 4, 42) - c.disc(cx, cy - 6, 26), 0.0, 1.0), (244, 204, 96), em=0.78, h=0.90)
    c.paint(c.disc(cx, cy - 10, 16, 20), (244, 204, 96), em=0.78, h=0.92)
    # Crisp serif lettering: THE / HORSE BRASS / PUB / EST. 1976
    c.paint(c.text("serif", "THE", 310, 68, 404, 54), (244, 214, 128), em=0.72, h=0.75)
    c.paint(c.text("serif", "HORSE BRASS", 82, 316, W - 164, 128), (248, 224, 142), em=0.82, h=0.82)
    c.paint(c.text("serif", "PUB", 270, 454, W - 540, 100), (244, 212, 122), em=0.80, h=0.80)
    c.paint(c.text("italic", "EST. 1976  •  4534 SE BELMONT", 130, 566, W - 260, 48), (236, 210, 152), em=0.58)

    # 2. FASCIA_PUB: Storefront fascia board
    c.use("FASCIA_PUB")
    c.rect(0, 0, c.w, c.ht, (34, 22, 14), em=0.14, rough=0.48)
    c.rect(14, 14, c.w - 28, c.ht - 28, (206, 164, 68), em=0.35, met=0.7)
    c.rect(24, 24, c.w - 48, c.ht - 48, (20, 52, 32), em=0.18)
    c.paint(c.text("serif", "THE HORSE BRASS PUB  —  4534 SE BELMONT", 80, 48, c.w - 160, c.ht - 96), (246, 218, 134), em=0.72, h=0.80)

    # 3. AWN_PUB: Scalloped pub awning valance
    c.use("AWN_PUB")
    c.rect(0, 0, c.w, c.ht, (20, 56, 34), em=0.04, rough=0.86)
    c.rect(0, c.ht - 18, c.w, 18, (108, 28, 34))
    c.paint(c.text("serif", "THE HORSE BRASS PUB  •  ALES  •  STOUTS  •  PUB FARE", 90, 28, c.w - 180, 96), (244, 226, 164), em=0.18)

    # 4. AWN_BEER: EXACT match to bldg_1S2E06BB-9702-B3.jpg awning valance!
    c.use("AWN_BEER")
    c.rect(0, 0, c.w, c.ht, (24, 60, 36), em=0.02, rough=0.88)
    c.paint(c.text("sans", "MICROS", 70, 48, 360, 88), (234, 232, 210), em=0.08)
    c.paint(c.text("sans", "BEER TO GO", 480, 26, 1060, 128), (244, 240, 218), em=0.10)
    c.paint(c.text("sans", "IMPORTS", 1590, 48, 390, 88), (234, 232, 210), em=0.08)

    # 5. AWN_SQ: Adjacent Belmont suite awning valance
    c.use("AWN_SQ")
    c.rect(0, 0, c.w, c.ht, (24, 60, 38), em=0.02, rough=0.88)
    c.paint(c.text("serif", "OLD BELMONT SQUARE  •  4520 SE BELMONT", 70, 32, c.w - 140, 94), (240, 234, 212), em=0.08)

    # 6. PORTICO_SIGN: Classical Old Belmont Square entry plaque
    c.use("PORTICO_SIGN")
    c.rect(0, 0, c.w, c.ht, (22, 54, 34), em=0.16, rough=0.40)
    c.rect(14, 14, c.w - 28, c.ht - 28, (214, 174, 76), em=0.35, met=0.7)
    c.rect(24, 24, c.w - 48, c.ht - 48, (22, 54, 34), em=0.16)
    c.paint(c.text("serif", "OLD BELMONT SQUARE", 60, 42, c.w - 120, 92), (244, 224, 152), em=0.52)
    c.paint(c.text("sans", "4520 — 4534 SE BELMONT ST", 190, 148, c.w - 380, 52), (232, 224, 198), em=0.35)

    # 7. CHALK_MENU: Sidewalk A-frame pub chalkboard
    c.use("CHALK_MENU")
    c.rect(0, 0, c.w, c.ht, (24, 28, 26), em=0.04, rough=0.92)
    c.rect(14, 14, c.w - 28, c.ht - 28, (186, 156, 86))
    c.rect(20, 20, c.w - 40, c.ht - 40, (24, 30, 28), em=0.04)
    for txt, yy, hh, col in (
        ("HORSE BRASS PUB", 38, 56, (248, 214, 114)),
        ("48 CRAFT TAPS", 112, 46, (238, 236, 226)),
        ("FISH & CHIPS", 180, 52, (248, 196, 118)),
        ("SCOTCH EGGS", 248, 48, (238, 236, 226)),
        ("BANGERS & MASH", 312, 46, (180, 228, 184)),
        ("DARTS  •  PINTS", 374, 38, (240, 172, 134)),
    ):
        c.paint(c.text("chalk", txt, 36, yy, c.w - 72, hh), col, em=0.22)

    # 8. FOR_LEASE: Upper window sign detail (visible in bldg_1S2E06BB-9702-B3.jpg top-right!)
    c.use("FOR_LEASE")
    c.rect(0, 0, c.w, c.ht, (236, 236, 232), em=0.08, rough=0.65)
    c.rect(18, 18, c.w - 36, 70, (42, 74, 118))
    c.paint(c.text("sans", "AVAILABLE", 46, 30, c.w - 92, 48), (246, 246, 244), em=0.10)
    c.paint(c.text("sans", "FOR LEASE", 48, 120, c.w - 96, 68), (38, 62, 102))
    c.paint(c.text("serif", "OLD BELMONT SQ", 44, 220, c.w - 88, 54), (48, 52, 58))
    c.paint(c.text("sans", "SUITE 200", 110, 310, c.w - 220, 52), (48, 52, 58))

    # 9. PLAQUE_4534: Brass address plaque
    c.use("PLAQUE_4534")
    c.rect(0, 0, c.w, c.ht, (34, 26, 18), em=0.10, rough=0.32, met=0.75)
    c.rect(14, 14, c.w - 28, c.ht - 28, (218, 174, 72), em=0.28, met=0.90)
    c.rect(24, 24, c.w - 48, c.ht - 48, (34, 26, 18), em=0.10)
    c.paint(c.text("serif", "4534", 70, 30, c.w - 140, c.ht - 60), (242, 206, 106), em=0.45, met=0.90)

    # 10. GRILLE: Louver grille (portico gable + HVAC + rear vents)
    c.use("GRILLE")
    y = np.mgrid[0:c.ht, 0:c.w][0]
    k = y % 20
    slat = np.where(k < 12, 0.72 + 0.02 * k, 0.14)
    c.A[:] = slat[..., None]
    c.H[:] = np.where(k < 12, k / 12.0, 0.05)
    c.R[:] = 0.65

    # 11. FLYER: Portland newspaper box front
    c.use("FLYER")
    c.rect(0, 0, c.w, c.ht, (236, 232, 222), rough=0.75)
    c.rect(0, 0, c.w, 104, (176, 36, 34))
    c.paint(c.text("serif", "PORTLAND", 36, 22, c.w - 72, 62), (248, 248, 244))
    c.rect(32, 130, c.w - 64, 180, (92, 126, 142))
    for i in range(6):
        c.rect(32, 336 + i * 24, 200 - 16 * (i % 3), 10, (66, 68, 74))
        c.rect(268, 336 + i * 24, 200 - 14 * (i % 2), 10, (66, 68, 74))

    # 12. BLADE_SQ: Small hanging blade sign right of BEER TO GO
    c.use("BLADE_SQ")
    c.rect(0, 0, c.w, c.ht, (240, 236, 224), em=0.12, rough=0.45)
    c.rect(24, 24, c.w - 48, c.ht - 48, (26, 66, 42))
    c.rect(40, 40, c.w - 80, c.ht - 80, (240, 236, 224), em=0.12)
    c.paint(c.text("serif", "BELMONT", 56, 130, c.w - 112, 92), (26, 66, 42), em=0.06)
    c.paint(c.text("serif", "SQUARE", 76, 250, c.w - 152, 92), (108, 28, 34), em=0.06)

    # 13. EMIS_SWATCH: 4x2 grid of warm emissive lamp/lantern/glow swatches
    c.use("EMIS_SWATCH")
    sw_cols = [
        ((255, 224, 162), 1.00),  # warm
        ((255, 178, 76),  1.00),  # amber
        ((244, 198, 84),  0.85),  # gold
        ((255, 206, 118), 1.00),  # lantern
        ((44, 138, 76),   0.65),  # green
        ((216, 54, 44),   0.85),  # red
        ((252, 248, 238), 0.95),  # white
        ((242, 226, 190), 0.75),  # cream
    ]
    cw, ch = c.w // 4, c.ht // 2
    for idx, (col, em) in enumerate(sw_cols):
        ci, ri = idx % 4, idx // 4
        c.rect(ci * cw, ri * ch, cw, ch, col, em=em, rough=0.30)

    om = np.dstack([ao_from(c.h, 3.0, 0.30), np.clip(c.r, 0.08, 0.98), np.clip(c.met, 0.0, 1.0)])
    return (np.clip(c.a, 0.004, 1.0), normal_from(c.h, 2.0), om, np.clip(c.e, 0.0, 1.0))


def _gen_interior():
    c = Canvas(INT_REG)
    g = np.random.default_rng(4534)

    # 1. BACKBAR: Warm illuminated oak mirror back-bar with 3 tiers of glowing bottles & brass medallions!
    c.use("BACKBAR")
    W, H = c.w, c.ht
    yy = np.mgrid[0:H, 0:W][0]
    c.A[:] = np.array([0.36, 0.21, 0.10]) * (0.65 + 0.55 * ((yy % 190) / 190.0))[..., None]
    c.E[:] = c.A * np.array([1.25, 0.95, 0.58])
    c.R[:] = 0.28
    # Dark oak vertical pilasters dividing back-bar mirror bays
    for px in (0, 480, 1000, 1520, 2000):
        c.rect(px, 0, 48, H, (54, 30, 16), em=0.18, z=0.82)
    # 3 Illuminated bottle shelves with glowing amber/emerald/ruby/gold spirit & ale bottles
    bcols = [(224, 146, 44), (196, 84, 28), (62, 142, 68), (242, 204, 92), (172, 42, 36), (236, 224, 192), (138, 72, 26)]
    for tier in range(3):
        yb = (tier + 1) * 195 - 14
        x = 56.0
        while x < W - 70:
            if any(abs(x - p) < 42 for p in (480, 1000, 1520)):
                x += 48
                continue
            bw = g.uniform(22, 36)
            bh = g.uniform(96, 144)
            bc = np.array(bcols[int(g.integers(len(bcols)))])
            c.rect(x, yb - bh * 0.66, bw, bh * 0.66, bc, em=0.92)
            c.rect(x + bw * 0.32, yb - bh, bw * 0.36, bh * 0.36, bc * 0.85, em=0.80)
            c.rect(x + 3, yb - bh * 0.44, bw - 6, bh * 0.22, (242, 232, 202), em=0.62)
            c.rect(x + 4, yb - bh * 0.62, 4, bh * 0.50, (255, 246, 214), em=1.00)
            x += bw + g.uniform(6, 14)
        c.rect(48, yb, W - 96, 14, (255, 210, 126), em=1.00, z=0.80)
    # Row of shining brass horse-brass medallions along upper mirror frieze!
    for mx in range(120, W - 100, 140):
        c.paint(c.disc(mx, 34, 24), (232, 186, 74), em=0.78, h=0.88, met=0.88)

    # 2. PUB_WALL: Dark oak wainscot + warm amber-lit plaster upper wall + framed British pub prints & brasses
    c.use("PUB_WALL")
    W, H = c.w, c.ht
    c.rect(0, 0, W, int(H * 0.62), (168, 128, 82), em=0.46, rough=0.75)
    c.rect(0, int(H * 0.62), W, H - int(H * 0.62), (62, 36, 20), em=0.22, rough=0.48)
    c.rect(0, int(H * 0.60), W, 18, (88, 52, 28), em=0.28, z=0.75)
    # Framed English pub pictures, plaques & horse brasses along upper wall
    for i in range(6):
        fx = 60 + i * 220
        c.rect(fx, 86, 150, 185, (48, 28, 16), em=0.18, z=0.78)
        c.rect(fx + 14, 100, 122, 157, (220, 198, 152) if i % 2 == 0 else (42, 74, 52), em=0.42)
        c.paint(c.disc(fx + 75, 178, 38), (196, 146, 62) if i % 2 == 0 else (218, 174, 72), em=0.58)

    # 3. DARTBOARD: Authentic bristle dartboard + dark timber cabinet doors + chalk scoreboard!
    c.use("DARTBOARD")
    W, H = c.w, c.ht
    c.rect(0, 0, W, H, (56, 32, 18), em=0.24, rough=0.55)
    # Left & right open chalkboard score wings
    for sx in (16, W - 156):
        c.rect(sx, 36, 140, H - 72, (20, 26, 24), em=0.14)
        for row_i in range(7):
            c.rect(sx + 18, 76 + row_i * 72, 104, 10, (232, 226, 204), em=0.45)
    # Classic 20-sector bristle dartboard dead center!
    cx, cy = W * 0.5, H * 0.5
    yy, xx = np.mgrid[0:H, 0:W] + 0.5
    dx, dy = xx - cx, yy - cy
    rr = np.hypot(dx, dy)
    ang = (np.arctan2(dy, dx) + math.pi) / (2.0 * math.pi)
    sec = ((ang * 20.0 + 0.5).astype(int)) % 20
    even = (sec % 2 == 0)
    # Outer black number ring
    c.paint(c.disc(cx, cy, 208), (16, 16, 18), em=0.15, h=0.72)
    # Main playing field: cream & black alternating wedges
    play = rr <= 168.0
    c.paint(play & even, (242, 228, 192), em=0.68)
    c.paint(play & (~even), (22, 22, 24), em=0.18)
    # Double ring (outer red/green) & Triple ring (inner red/green)
    dbl = (rr >= 150.0) & (rr <= 168.0)
    trp = (rr >= 94.0) & (rr <= 112.0)
    ring_m = dbl | trp
    c.paint(ring_m & even, (212, 34, 32), em=0.78)
    c.paint(ring_m & (~even), (28, 134, 54), em=0.72)
    # Outer bull (green) & Inner bullseye (bright red)
    c.paint(c.disc(cx, cy, 28), (28, 146, 56), em=0.82)
    c.paint(c.disc(cx, cy, 13), (224, 36, 34), em=0.92)
    # Wire spider & crisp white number pips
    for k in range(20):
        a = (k - 0.5) * 2.0 * math.pi / 20.0
        c.line(cx + 28 * math.cos(a), cy + 28 * math.sin(a), cx + 168 * math.cos(a), cy + 168 * math.sin(a), 2.5, (210, 210, 214), em=0.45)
        a_n = k * 2.0 * math.pi / 20.0
        c.paint(c.disc(cx + 188 * math.cos(a_n), cy + 188 * math.sin(a_n), 9), (242, 240, 232), em=0.65)

    # 4. WOOD_FLOOR: Warm dark-oak pub floorboards
    c.use("WOOD_FLOOR")
    W, H = c.w, c.ht
    gr = noise2d(H, W, 4.0, 2.0, 1.0, 0.5, seed=701)
    y, x = np.mgrid[0:H, 0:W]
    seam = (y % 32 < 2).astype(float)
    a = ramp(0.2 + 0.65 * gr, (48, 28, 16), (82, 48, 26), (108, 66, 36)) * (1.0 - 0.45 * seam)[..., None]
    c.A[:] = a
    c.E[:] = a * np.array([0.48, 0.36, 0.22])
    c.H[:] = 0.5 + 0.3 * gr - 0.4 * seam
    c.R[:] = 0.42

    # 5. CEIL_BEAM: Warm amber-lit plaster pub ceiling between beams
    c.use("CEIL_BEAM")
    W, H = c.w, c.ht
    fine = noise2d(H, W, 2.0, 4.0, 0.5, 8.0, seed=702)
    c.A[:] = np.array([0.76, 0.64, 0.46]) * (0.90 + 0.16 * fine)[..., None]
    c.E[:] = c.A * np.array([0.62, 0.48, 0.30])
    c.R[:] = 0.85

    # 6. BEER_COOLER: Illuminated craft beer bottle shop coolers behind BEER TO GO French doors
    c.use("BEER_COOLER")
    W, H = c.w, c.ht
    c.rect(0, 0, W, H, (34, 38, 42), em=0.18, rough=0.35)
    for door_i in range(4):
        dx0 = 28 + door_i * 246
        c.rect(dx0, 24, 224, H - 48, (226, 232, 220), em=0.68, rough=0.18)
        for sh in range(5):
            sy = 78 + sh * 60
            c.rect(dx0 + 8, sy, 208, 8, (96, 100, 106), em=0.20)
            for bx in range(dx0 + 16, dx0 + 206, 22):
                col = bcols[(door_i + sh + bx) % len(bcols)]
                c.rect(bx, sy - 38, 15, 38, col, em=0.72)

    # 7. OFFICE_BLIND: Warm-lit 2nd-story office rooms with Venetian blinds
    c.use("OFFICE_BLIND")
    W, H = c.w, c.ht
    y = np.mgrid[0:H, 0:W][0]
    slat = 0.55 + 0.40 * ((y % 18) < 12)
    warm = np.array([0.72, 0.64, 0.48]) * slat[..., None]
    c.A[:] = warm
    c.E[:] = warm * np.array([0.48, 0.38, 0.24])
    c.R[:] = 0.72

    om = np.dstack([ao_from(c.h, 3.0, 0.32), np.clip(c.r, 0.08, 0.98), np.clip(c.met, 0.0, 1.0)])
    return (np.clip(c.a, 0.004, 1.0), normal_from(c.h, 1.8), om, np.clip(c.e, 0.0, 1.0))


def generate_textures():
    """Generate all 6 textured 2048x2048 PBR sets (pure NumPy, zero PIL)."""
    return {
        MAT_MASONRY: _gen_sheet(MASONRY_BANDS, MASONRY_ROWS, _masonry_band, {"BRICK": 2.8, "STUCCO": 2.4, "CLAPBOARD": 2.6, "SHINGLE": 3.0, "COPING": 0.9}),
        MAT_TIMBER:  _gen_sheet(TIMBER_BANDS, TIMBER_ROWS, _timber_band, {"DARK_OAK": 2.2, "GREEN_TRIM": 1.6, "BURGUNDY": 1.6, "CANVAS_GREEN": 2.0, "PAINT": 0.8}),
        MAT_METAL:   _gen_sheet(METAL_BANDS, METAL_ROWS, _metal_band, {"IRON": 1.8, "BRASS": 1.1, "GALV": 1.5}),
        MAT_SIGN:    _gen_signage(),
        MAT_INTERIOR: _gen_interior(),
        MAT_GROUND:  _gen_sheet(GROUND_BANDS, GROUND_ROWS, _ground_band, {"CONC": 2.2, "ASPH": 2.4, "ROOF_MEMB": 1.6, "FOLIAGE": 2.6}),
    }


# ------------------------------------------------------------------------------------------------
# 15. Blender 5.3 Material Packing (Save to Temp Disk -> Reload -> Pack + glTF Material Output)
# ------------------------------------------------------------------------------------------------
def load_packed_png(tmp_dir, name, arr, is_data):
    """Blender 5.3 safe packing: write PNG to temp disk -> load -> reload -> pack."""
    p = tmp_dir / f"{name}.png"
    write_png(p, arr)
    im = bpy.data.images.load(str(p))
    im.name = name
    im.colorspace_settings.name = "Non-Color" if is_data else "sRGB"
    im.reload()
    im.pack()
    return im


def make_materials(tmp_dir, tex_dict):
    # Shared glTF Material Output node group so ORM Red channel exports as glTF occlusionTexture
    occ_grp = bpy.data.node_groups.new("glTF Material Output", "ShaderNodeTree")
    occ_grp.interface.new_socket("Occlusion", in_out="INPUT", socket_type="NodeSocketFloat")

    mats = {}
    for name in ALL_MATS:
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        nt = m.node_tree
        bs = nt.nodes["Principled BSDF"]
        L = nt.links.new
        mats[name] = m

        if name == MAT_GLASS:
            # Clear warm-tinted pub leaded-glass glazing (lets interior bar/booths/dartboard shine through!)
            bs.inputs["Base Color"].default_value = (0.06, 0.068, 0.064, 1.0)
            bs.inputs["Alpha"].default_value = 0.28
            bs.inputs["Roughness"].default_value = 0.05
            bs.inputs["Metallic"].default_value = 0.04
            if hasattr(m, "surface_render_method"):
                m.surface_render_method = "BLENDED"
            continue

        t = tex_dict[name]

        def img_node(im):
            n = nt.nodes.new("ShaderNodeTexImage")
            n.image = im
            return n.outputs["Color"]

        vc = nt.nodes.new("ShaderNodeVertexColor")
        vc.layer_name = "Color"
        mx = nt.nodes.new("ShaderNodeMix")
        mx.data_type = "RGBA"
        mx.blend_type = "MULTIPLY"
        mx.inputs[0].default_value = 1.0
        L(img_node(load_packed_png(tmp_dir, name + "_albedo", t[0], False)), mx.inputs[6])
        L(vc.outputs["Color"], mx.inputs[7])
        L(mx.outputs[2], bs.inputs["Base Color"])

        nm = nt.nodes.new("ShaderNodeNormalMap")
        nm.inputs["Strength"].default_value = 0.85
        L(img_node(load_packed_png(tmp_dir, name + "_normal", t[1], True)), nm.inputs["Color"])
        L(nm.outputs["Normal"], bs.inputs["Normal"])

        sp = nt.nodes.new("ShaderNodeSeparateColor")
        L(img_node(load_packed_png(tmp_dir, name + "_orm", t[2], True)), sp.inputs[0])
        L(sp.outputs["Green"], bs.inputs["Roughness"])
        L(sp.outputs["Blue"], bs.inputs["Metallic"])

        g_occ = nt.nodes.new("ShaderNodeGroup")
        g_occ.node_tree = occ_grp
        L(sp.outputs["Red"], g_occ.inputs["Occlusion"])

        if len(t) > 3:
            L(img_node(load_packed_png(tmp_dir, name + "_emission", t[3], False)), bs.inputs["Emission Color"])
            bs.inputs["Emission Strength"].default_value = 1.90 if name == MAT_SIGN else 1.15
    return mats


def to_blender_objects(mats):
    sc = bpy.context.scene.collection
    TO_B = Matrix(((1, 0, 0), (0, 0, -1), (0, 1, 0)))
    total_degen = 0
    total_dup = 0
    for obj_name in sorted({k[0] for k in BUCKETS}):
        keys = [k for k in BUCKETS if k[0] == obj_name]
        v, f, uv, c, s, mi = [], [], [], [], [], []
        for mat_slot, k in enumerate(keys):
            b = BUCKETS[k]
            off = len(v)
            v.extend(b.v)
            f.extend(tuple(idx + off for idx in q) for q in b.f)
            uv.extend(b.uv)
            c.extend(b.c)
            s.extend(b.s)
            mi.extend([mat_slot] * len(b.f))
        v, f, uv, c, s, mi, d_deg, d_dup = clean_mesh_data(v, f, uv, c, s, mi)
        total_degen += d_deg
        total_dup += d_dup
        me = bpy.data.meshes.new(obj_name)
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
        sc.objects.link(bpy.data.objects.new(obj_name, me))

    root = bpy.data.objects.new("HorseBrass_Markers", None)
    sc.objects.link(root)
    for m_name, pos, R, sca in MARK:
        e = bpy.data.objects.new(m_name, None)
        sc.objects.link(e)
        e.parent = root
        r_mat = TO_B @ Matrix([list(row) for row in R]) @ TO_B.transposed()
        e.matrix_world = Matrix.Translation(TO_B @ Vector(pos)) @ r_mat.to_4x4() @ Matrix.Diagonal((sca[0], sca[2], sca[1], 1.0))
    print(f"Blender scene built (filtered {total_degen} degenerate, {total_dup} duplicate faces, {len(MARK)} markers)")


def patch_glb(path):
    """Explicitly set BLEND/OPAQUE and doubleSided material flags for Godot & Three.js parity."""
    b = path.read_bytes()
    n = struct.unpack_from("<I", b, 12)[0]
    j = json.loads(b[20:20 + n])
    rest = b[20 + n:]
    for m in j["materials"]:
        is_glass = (m["name"] == MAT_GLASS)
        m.pop("alphaCutoff", None)
        m["alphaMode"] = "BLEND" if is_glass else "OPAQUE"
        m["doubleSided"] = is_glass
        if is_glass:
            pbr = m.setdefault("pbrMetallicRoughness", {})
            pbr["baseColorFactor"] = [0.06, 0.068, 0.064, 0.28]
            pbr["roughnessFactor"] = 0.05
            pbr["metallicFactor"] = 0.04
    s = json.dumps(j, separators=(",", ":")).encode()
    s += b" " * (-len(s) % 4)
    path.write_bytes(struct.pack("<4sII", b"glTF", 2, 20 + len(s) + len(rest)) + struct.pack("<I4s", len(s), b"JSON") + s + rest)


# ------------------------------------------------------------------------------------------------
# 16. Automated Geometry & Export Verification (check_geometry + verify_glb)
# ------------------------------------------------------------------------------------------------
def check_geometry():
    """Validate finiteness, UVs, degenerate/duplicate face filtering, bounds, foundation burial, and triangle budget."""
    tris = 0
    stats = {}
    lo = [1e9, 1e9, 1e9]
    hi = [-1e9, -1e9, -1e9]
    tot_deg, tot_dup = 0, 0

    for obj_name in sorted({k[0] for k in BUCKETS}):
        keys = [k for k in BUCKETS if k[0] == obj_name]
        v, f, uv, c, s, mi = [], [], [], [], [], []
        for idx, k in enumerate(keys):
            b = BUCKETS[k]
            assert len(b.v) == len(b.uv) == len(b.c) and len(b.f) == len(b.s), k
            off = len(v)
            v.extend(b.v)
            f.extend(tuple(q_i + off for q_i in q) for q in b.f)
            uv.extend(b.uv)
            c.extend(b.c)
            s.extend(b.s)
            mi.extend([idx] * len(b.f))
        v, cf, uv, c, cs, cmi, d_deg, d_dup = clean_mesh_data(v, f, uv, c, s, mi)
        tot_deg += d_deg
        tot_dup += d_dup
        for p in v:
            assert all(math.isfinite(x) for x in p), f"Non-finite vertex in {obj_name}"
            for ax in range(3):
                if p[ax] < lo[ax]:
                    lo[ax] = p[ax]
                if p[ax] > hi[ax]:
                    hi[ax] = p[ax]
        for q in uv:
            assert math.isfinite(q[0]) and math.isfinite(q[1]), f"Non-finite UV in {obj_name}"
            assert -0.001 <= q[1] <= 1.001, f"V out of [0,1] in {obj_name}: {q[1]}"
        obj_tris = sum(len(q) - 2 for q in cf)
        stats[obj_name] = obj_tris
        tris += obj_tris

    box_cnt = sum(1 for n, *_ in MARK if n.startswith("BOX_"))
    fl_cnt = sum(1 for n, *_ in MARK if n.startswith("FLOOR_"))
    sill_cnt = sum(1 for n, *_ in MARK if n.startswith("SILL_"))
    print(f"Objects & tris: {stats}")
    print(f"Total clean tris: {tris:,} (budget {MIN_TRIS:,}..{MAX_TRIS:,}) | filtered {tot_deg} degen, {tot_dup} dup")
    print(f"Markers ({len(MARK)} total): BOX={box_cnt}, FLOOR={fl_cnt}, SILL={sill_cnt}")
    print(f"Bounds Godot XZ+Y: min=({lo[0]:.2f}, {lo[1]:.2f}, {lo[2]:.2f})  max=({hi[0]:.2f}, {hi[1]:.2f}, {hi[2]:.2f})")
    print(f"Surveyed DEM range: {MIN_DEM:.3f}..{MAX_DEM:.3f} m | Foundation min Y={lo[1]:.3f} m (buried {MIN_DEM - lo[1]:.2f} m)")

    assert MIN_TRIS <= tris <= MAX_TRIS, f"Triangle count {tris} outside [{MIN_TRIS}, {MAX_TRIS}]"
    assert 511.0 <= lo[0] <= 514.5 and 546.5 <= hi[0] <= 550.0, f"Unexpected X bounds: {lo[0]}..{hi[0]}"
    assert -655.0 <= lo[2] <= -652.0 and -625.5 <= hi[2] <= -622.5, f"Unexpected Z bounds: {lo[2]}..{hi[2]}"
    assert lo[1] <= MIN_DEM - 1.00, f"Foundation not buried >=1.0m: lo_y={lo[1]:.3f}, min_dem={MIN_DEM:.3f}"
    assert hi[1] <= GRADE_AVG + 12.2, f"Peak height exceeds Lidar budget: hi_y={hi[1]:.3f}"
    assert box_cnt >= 7 and fl_cnt >= 4 and sill_cnt >= 3, "Missing required HorseBrass_Markers"
    return tris


def verify_glb(path):
    """Automated post-export verification of the actual shipped GLB file."""
    data = path.read_bytes()
    n = struct.unpack_from("<I", data, 12)[0]
    g = json.loads(data[20:20 + n])
    blob = data[28 + n:]
    tris = 0
    lo = np.full(3, 1e9)
    hi = np.full(3, -1e9)
    nodes = {q["name"]: q for q in g["nodes"]}
    for req in ("HorseBrass_Building", "HorseBrass_Roof", "HorseBrass_Signage", "HorseBrass_Interior", "HorseBrass_Site", "HorseBrass_Markers"):
        assert req in nodes, f"Missing GLB node {req}"
    kids = [g["nodes"][i]["name"] for i in nodes["HorseBrass_Markers"].get("children", [])]
    assert len(kids) == len(MARK), f"Marker count mismatch: {len(kids)} vs {len(MARK)}"
    assert sum(k.startswith("BOX_") for k in kids) >= 7
    assert sum(k.startswith("FLOOR_") for k in kids) >= 4

    for m in g["meshes"]:
        for p in m["primitives"]:
            a = g["accessors"][p["attributes"]["POSITION"]]
            tris += g["accessors"][p["indices"]]["count"] // 3
            lo = np.minimum(lo, a["min"])
            hi = np.maximum(hi, a["max"])
            mat_name = g["materials"][p["material"]]["name"]
            assert "COLOR_0" in p["attributes"] or mat_name == MAT_GLASS, f"Missing COLOR_0 on {mat_name}"

    assert MIN_TRIS <= tris <= MAX_TRIS, f"Exported tris {tris} outside [{MIN_TRIS}, {MAX_TRIS}]"
    assert 6 <= len(g["materials"]) <= 9, f"Material count {len(g['materials'])} outside [6, 9]"
    mats = {m["name"]: m for m in g["materials"]}
    assert set(mats) == set(ALL_MATS), f"Materials mismatch: {set(mats)}"
    assert mats[MAT_GLASS]["alphaMode"] == "BLEND" and mats[MAT_GLASS]["doubleSided"] is True
    assert "emissiveTexture" in mats[MAT_SIGN] and "emissiveTexture" in mats[MAT_INTERIOR]
    assert lo[1] <= MIN_DEM - 1.00, f"Foundation min_y={lo[1]:.2f} not buried below {MIN_DEM:.2f}"

    tmp = Path(tempfile.mkdtemp(prefix="hb_verify_"))
    try:
        assert len(g["images"]) >= 20, f"Expected >=20 packed PNGs, got {len(g['images'])}"
        for i, im in enumerate(g["images"]):
            bv = g["bufferViews"][im["bufferView"]]
            raw = blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]
            assert raw[:8] == b"\x89PNG\r\n\x1a\n", f"Non-PNG image {im.get('name')}"
            p = tmp / f"v_{i}.png"
            p.write_bytes(raw)
            q = bpy.data.images.load(str(p))
            q.colorspace_settings.name = "Non-Color"
            arr = np.empty(len(q.pixels), np.float32)
            q.pixels.foreach_get(arr)
            rgb = arr.reshape(-1, q.channels)[:, :3]
            peak, mean = float(rgb.max()), float(rgb.mean())
            print(f"  PNG {im.get('name', i):<28} {q.size[0]}x{q.size[1]}  max {peak * 255:5.1f}  mean {mean * 255:5.1f}  {len(raw) / 1e6:.2f} MB")
            assert tuple(q.size) == (N, N) and peak > 0.45 and mean > 0.005, f"Bad/black texture {im.get('name')}"
            bpy.data.images.remove(q)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print(f"VERIFY OK {path.name}: {tris:,} tris, {len(g['materials'])} materials, {len(g['images'])} PNGs, {len(kids)} markers, {len(data) / 1e6:.1f} MB, bounds {lo.round(2)} .. {hi.round(2)}")


# ------------------------------------------------------------------------------------------------
# 17. 2x2 Cycles Inspection Sheet (--render /tmp/v16_hero_horse_brass_sheet)
# ------------------------------------------------------------------------------------------------
VIEWS = (
    # (name, cam_godot, target_godot, lens_mm, mode)
    ("north_belmont_front",   (531.5, 60.4, -674.5), (531.0, 60.8, -649.5), 28, "day"),
    ("ne_corner_pub_hero",    (559.0, 61.5, -667.0), (537.5, 60.4, -646.0), 28, "day"),
    ("sw_rear_side",          (497.5, 63.2, -609.5), (529.0, 60.4, -634.5), 27, "day"),
    ("dusk_pub_glow_closeup", (539.5, 58.7, -659.8), (539.0, 58.9, -648.2), 26, "dusk"),
)


def render_sheet(out_dir):
    """Re-import exported GLB into an empty scene and render 2x2 Cycles sheet (front, corner, rear/side, dusk glow)."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(OUT))
    out_dir.mkdir(parents=True, exist_ok=True)
    sc = bpy.context.scene
    g2b = lambda p: Vector((p[0], -p[2], p[1]))

    # Ground street plane below sidewalk curb
    me = bpy.data.meshes.new("BelmontStreet")
    gy = MIN_DEM - 0.12
    me.from_pydata([g2b(p) for p in ((460, gy, -710), (610, gy, -710), (610, gy, -580), (460, gy, -580))], [], [(0, 1, 2, 3)])
    gm = bpy.data.materials.new("BelmontStreet")
    gm.use_nodes = True
    gm.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.08, 0.082, 0.088, 1.0)
    gm.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.90
    me.materials.append(gm)
    sc.collection.objects.link(bpy.data.objects.new("BelmontStreet", me))

    world = bpy.data.worlds.new("Sky")
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    sc.world = world

    sun = bpy.data.lights.new("Sun", "SUN")
    sun.angle = math.radians(2.2)
    so = bpy.data.objects.new("Sun", sun)
    sc.collection.objects.link(so)

    cam_d = bpy.data.cameras.new("Cam")
    cam_d.clip_end = 400.0
    cam = bpy.data.objects.new("Cam", cam_d)
    sc.collection.objects.link(cam)
    sc.camera = cam

    sc.render.engine = "CYCLES"
    sc.cycles.samples = 64
    sc.cycles.use_denoising = True
    sc.cycles.transparent_max_bounces = 12
    sc.render.resolution_x = 512
    sc.render.resolution_y = 384
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGB"
    sc.view_settings.view_transform = "AgX"

    tiles = []
    for name, pos, target, lens, mode in VIEWS:
        cam.location = g2b(pos)
        cam.rotation_euler = (g2b(target) - g2b(pos)).to_track_quat("-Z", "Y").to_euler()
        cam_d.lens = lens
        if mode == "dusk":
            sun.energy = 0.12
            sun.color = (1.0, 0.72, 0.45)
            so.rotation_euler = Vector(g2b((-0.6, -0.3, 0.7))).to_track_quat("-Z", "Y").to_euler()
            bg.inputs[0].default_value = (0.04, 0.06, 0.13, 1.0)
            bg.inputs[1].default_value = 0.22
        else:
            sun.energy = 3.2
            sun.color = (1.0, 0.94, 0.84)
            # Aim sun onto north front for front/corner, and onto south-west for rear/side shot!
            sdir = (0.45, -0.68, 0.58) if "rear" not in name else (-0.52, -0.68, -0.52)
            so.rotation_euler = Vector(g2b(sdir)).to_track_quat("-Z", "Y").to_euler()
            bg.inputs[0].default_value = (0.44, 0.56, 0.76, 1.0)
            bg.inputs[1].default_value = 0.85

        p = out_dir / f"{name}.png"
        sc.render.filepath = str(p)
        bpy.ops.render.render(write_still=True)
        im = bpy.data.images.load(str(p))
        a = np.empty(len(im.pixels), np.float32)
        im.pixels.foreach_get(a)
        tile = a.reshape(im.size[1], im.size[0], im.channels)[::-1, :, :3].copy()
        assert tile.max() > 0.20, f"{name} rendered blank/black"
        tiles.append(tile)
        bpy.data.images.remove(im)

    sheet = np.vstack([np.hstack(tiles[:2]), np.hstack(tiles[2:])])
    write_png(out_dir / "sheet.png", sheet)
    print(f"Inspection sheet written: {out_dir / 'sheet.png'} (1024x768)")


# ------------------------------------------------------------------------------------------------
# 18. Entry Point
# ------------------------------------------------------------------------------------------------
def build_all():
    BUCKETS.clear()
    MARK.clear()
    build_north_front()
    build_north_second_floor()
    build_side_and_rear()
    build_roof()
    build_signage()
    build_interior()
    build_site()
    build_colliders()
    return check_geometry()


def main():
    if "--dry-run" in ARGS or "--check" in ARGS:
        build_all()
        if np is not None:
            tex = generate_textures()
            for mat_name, maps in tex.items():
                for kind, arr in zip(("albedo", "normal", "orm", "emission"), maps):
                    assert arr.shape == (N, N, 3), f"{mat_name}_{kind} bad shape {arr.shape}"
                    assert np.isfinite(arr).all(), f"{mat_name}_{kind} has NaN/Inf"
                    assert float(arr.max()) > 0.45, f"{mat_name}_{kind} appears black (max={arr.max():.3f})"
                    print(f"  TEX {mat_name}_{kind:<9} {N}x{N}  max {arr.max():.2f}  mean {arr.mean():.2f}")
            print("DRY-RUN OK (geometry + 2048px pure-NumPy textures verified)")
        else:
            print("DRY-RUN OK (geometry, DEM, bounds, face-filter & markers verified; NumPy absent so 2048px texture audit skipped)")
        return

    if bpy is None:
        sys.exit("Run inside Blender 5.3, or pass --dry-run")

    bpy.ops.wm.read_factory_settings(use_empty=True)
    build_all()
    tmp_dir = Path(tempfile.mkdtemp(prefix="v16_hb_tex_"))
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
