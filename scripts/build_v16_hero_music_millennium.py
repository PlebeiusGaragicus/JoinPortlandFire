#!/usr/bin/env python3
"""
V16  MUSIC MILLENNIUM HERO  (3158 E Burnside St, Portland, OR — 1N1E36CD-20200-B1, est. 1969)
---------------------------------------------------------------------------------------------
Blender --background --python scripts/build_v16_hero_music_millennium.py -- [--render /tmp/v16_hero_music_millennium_sheet] [--out path.glb]
python3 scripts/build_v16_hero_music_millennium.py --dry-run    geometry, footprint, DEM, marker & font verification (no Blender)

Ground-truth inputs:
  data/buildings.geojson            exact surveyed T-shaped footprint 1N1E36CD-20200-B1 (3158 E Burnside St, 1931, 2 stories,
                                    29.10 m E Burnside frontage x 16.49 m main depth + 12.42 m x 6.48 m south rear wing)
  data/study_area.json              Station 9 origin (45.510639853548, -122.62234398286) using repo LocalProjection
  godot_sim/data/sim_runtime.json   USGS 3DEP DEM grid sampled with exact WorldData._sample_dem() bilinear interpolation

Architectural program:
  - 1:1 Godot world-space (+X east, +Y up, +Z south) hero GLB mounting cleanly at Vector3.ZERO.
  - Foundation concrete plinth/skirts buried >1.1 m below min(dem) across the 1.54 m West-to-East E Burnside grade slope.
  - Iconic 2-story slate/cobalt blue & golden-yellow accented Burnside record-store architecture:
      * 5 articulated Burnside storefront bays with projecting masonry pilasters, recessed display windows, aluminum mullions,
        colored album-art display shelves, continuous sloped canopy awning with scalloped valance & steel tie rods.
      * Deeply recessed Burnside entrance vestibule plastered with concert/gig posters, red/yellow framed double glazed doors,
        backlit 3158 transom, and ADA entry threshold sill.
      * Bold framed MUSIC MILLENNIUM fascia signboard with 6 sculpted gooseneck lamps + projecting NE corner illuminated blade
        sign with vinyl disc emblem and chase bulbs.
      * SE 32nd Ave exterior mural wall uniting bold KEEP PORTLAND WEIRD typography (honoring Music Millennium owner Terry
        Currier who introduced the slogan to Portland in 2003) with a vibrant Beatles-inspired psychedelic music mural tribute
        (2013 Portland Street Art Alliance / The Lost Cause & Jon Stommel).
      * Visible warm-lit 3D interior behind transparent storefront glazing: hardwood floor, checkout counter, 3 rows of wooden
        vinyl LP browsing bins packed with upright colorful record sleeves & genre tabs, wall-hung 3D electric/acoustic guitars,
        framed album displays, warm hanging pendant lamps, plus warm-lit 2nd-floor jazz-loft mezzanine bays.
      * Stepped roof parapets with galvanized coping, 3 rooftop HVAC packaged units with louvers & insulated ductwork, exhaust
        vents, roof hatch, and rear service wing loading door & canopy.
      * DEM-draped E Burnside & SE 32nd concrete sidewalks, rounded NE corner ADA ramps with yellow tactile pads, rear asphalt
        service apron, 4 black steel sidewalk U-bike racks, sidewalk A-frame board, flyer boxes, trash bin, and corner bollards.
  - Physics colliders emitted as empties under MusicMillennium_Markers (BOX_*, FLOOR_*, SILL_*, PROP_*, BOLLARD_*).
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
except ImportError:
    np = None

try:
    import bpy
    from mathutils import Matrix, Vector
except ImportError:
    bpy = None

ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]


def arg_val(flag, default=None):
    if flag in ARGS:
        idx = ARGS.index(flag) + 1
        if idx < len(ARGS):
            return Path(ARGS[idx])
    return default


ROOT = Path(__file__).resolve().parent.parent
OUT = arg_val("--out", ROOT / "godot_sim" / "assets_v4" / "v16_hero_music_millennium.glb")
RENDER_DIR = arg_val("--render")
BLDG_ID = "1N1E36CD-20200-B1"
MIN_TRIS, MAX_TRIS = 10500, 15000
TEX_SIZE = 2048
RNG = random.Random(3158)

# ------------------------------------------------------------------------------------------------ pure-Python 3D vector math
# Geometry uses lightweight 3-tuples so --dry-run executes cleanly even on stdlib-only python3.
def V(x, y, z):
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


def unit(a):
    l = vlen(a)
    return (a[0] / l, a[1] / l, a[2] / l) if l > 1e-9 else (0.0, 1.0, 0.0)


def mat_mul_v(M, v):
    return (
        M[0][0] * v[0] + M[0][1] * v[1] + M[0][2] * v[2],
        M[1][0] * v[0] + M[1][1] * v[1] + M[1][2] * v[2],
        M[2][0] * v[0] + M[2][1] * v[1] + M[2][2] * v[2],
    )


def mat_cols(cx, cy, cz):
    return (
        (cx[0], cy[0], cz[0]),
        (cx[1], cy[1], cz[1]),
        (cx[2], cy[2], cz[2]),
    )


def rot_y(theta):
    c, s = math.cos(theta), math.sin(theta)
    return ((c, 0.0, s), (0.0, 1.0, 0.0), (-s, 0.0, c))


def linspace(a, b, n):
    if n <= 1:
        return [float(a)]
    step = (b - a) / (n - 1)
    return [a + i * step for i in range(n)]


UP = (0.0, 1.0, 0.0)


def srgb(r, g, b, k=1.0):
    def f(c):
        c = c / 255.0
        return (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4) * k
    return (f(r), f(g), f(b), 1.0)


def cmul(c, k):
    return (c[0] * k, c[1] * k, c[2] * k, c[3])


WHITE = (1.0, 1.0, 1.0, 1.0)
BLUE_BODY = srgb(56, 102, 148)        # signature Burnside slate/cobalt blue stucco
BLUE_DEEP = srgb(32, 62, 102)         # deep navy-cobalt trim & awning stripes
BLUE_LIGHT = srgb(98, 142, 184)       # subtle upper highlight / cornice accent
YELLOW_SIGN = srgb(242, 198, 44)      # iconic golden-yellow record-store trim & signage
YELLOW_TRIM = srgb(228, 178, 46)      # architectural belt course & window trim
YELLOW_DARK = srgb(186, 138, 32)      # shaded yellow soffit/reveal
RED_DOOR = srgb(198, 42, 40)          # vivid record-store entrance door accent
CHARCOAL = srgb(44, 48, 56)           # dark storefront bulkhead & mullions
BLACK = srgb(26, 28, 32)              # wrought metal, bike racks, frame outlines
CREAM_WALL = srgb(226, 218, 198)      # warm rear stucco / interior plaster
BRICK_RED = srgb(164, 88, 66)         # Portland brick pilasters & rear masonry
CONC_PLINTH = srgb(168, 166, 158)     # poured foundation concrete skirt
CONC_WALK = srgb(224, 220, 212)       # Portland sidewalk flag concrete
ALU_FRAME = srgb(194, 198, 204)       # anodized aluminum mullions
GALV = srgb(174, 178, 182)            # galvanized coping, HVAC, ductwork
COPPER_WARM = srgb(176, 114, 62)      # brass/copper hardware & lamp details
WOOD_OAK = srgb(184, 132, 78)         # warm Douglas-fir / oak vinyl LP bins
WOOD_WALNUT = srgb(112, 72, 42)       # darker wood trim / checkout counter
SAFETY_Y = srgb(236, 188, 36)         # ADA truncated-dome yellow pad
TEAL_ACCENT = srgb(42, 142, 148)      # Portland music poster & display accents

# ------------------------------------------------------------------------------------------------ ground DEM & surveyed footprint
_rt = json.loads((ROOT / "godot_sim" / "data" / "sim_runtime.json").read_text())["dem"]
_DEM_H = _rt["heights"]
_DEM_NX, _DEM_NY = int(_rt["nx"]), int(_rt["ny"])
_DEM_XMIN, _DEM_XMAX = float(_rt["xmin"]), float(_rt["xmax"])
_DEM_YMIN, _DEM_YMAX = float(_rt["ymin"]), float(_rt["ymax"])


def dem(x, z):
    """Exact bilinear elevation sample matching WorldData._sample_dem()."""
    fx = (x - _DEM_XMIN) / (_DEM_XMAX - _DEM_XMIN) * (_DEM_NX - 1)
    fy = (-z - _DEM_YMIN) / (_DEM_YMAX - _DEM_YMIN) * (_DEM_NY - 1)
    fx = max(0.0, min(_DEM_NX - 1.0001, fx))
    fy = max(0.0, min(_DEM_NY - 1.0001, fy))
    i, j = int(fx), int(fy)
    a, b = fx - i, fy - j
    h00 = _DEM_H[j * _DEM_NX + i]
    h10 = _DEM_H[j * _DEM_NX + i + 1]
    h01 = _DEM_H[(j + 1) * _DEM_NX + i]
    h11 = _DEM_H[(j + 1) * _DEM_NX + i + 1]
    return float((h00 * (1.0 - a) + h10 * a) * (1.0 - b) + (h01 * (1.0 - a) + h11 * a) * b)


def load_surveyed_footprint():
    """Load exact 1N1E36CD-20200-B1 ring from data/buildings.geojson with exact repo LocalProjection."""
    sa = json.loads((ROOT / "data" / "study_area.json").read_text())["station"]
    lat0, lon0 = float(sa["lat"]), float(sa["lon"])
    rad = math.radians(lat0)
    m_per_lat = 111132.92 - 559.82 * math.cos(2.0 * rad) + 1.175 * math.cos(4.0 * rad)
    m_per_lon = 111412.84 * math.cos(rad) - 93.5 * math.cos(3.0 * rad)

    gj = json.loads((ROOT / "data" / "buildings.geojson").read_text())
    feat = next((f for f in gj["features"] if f["properties"].get("BLDG_ID") == BLDG_ID), None)
    if feat is None:
        raise RuntimeError(f"BLDG_ID {BLDG_ID} not found in data/buildings.geojson")

    ring_ll = feat["geometry"]["coordinates"][0]
    raw_xz = [((lo - lon0) * m_per_lon, -(la - lat0) * m_per_lat) for lo, la in ring_ll[:-1]]

    # Remove tiny near-collinear split vertices (< 0.05 m perpendicular offset) to get the exact 8 architectural corners
    simp = []
    n = len(raw_xz)
    for i in range(n):
        p0 = raw_xz[(i - 1) % n]
        p1 = raw_xz[i]
        p2 = raw_xz[(i + 1) % n]
        dx, dz = p2[0] - p0[0], p2[1] - p0[1]
        seg = math.hypot(dx, dz)
        if seg < 1e-6:
            continue
        perp = abs((p1[0] - p0[0]) * dz - (p1[1] - p0[1]) * dx) / seg
        if perp > 0.05:
            simp.append(p1)

    if len(simp) != 8:
        raise RuntimeError(f"Expected 8 T-footprint corners for {BLDG_ID}, got {len(simp)}: {simp}")

    # Identify exact named corners by coordinates:
    # Main front north corners (lowest Z ≈ -1346.5)
    north_pts = sorted(simp, key=lambda p: p[1])[:2]
    NW, NE = sorted(north_pts, key=lambda p: p[0])
    # Rear wing south corners (highest Z ≈ -1323.5)
    wing_s_pts = sorted(simp, key=lambda p: p[1])[-2:]
    RW_SW, RW_SE = sorted(wing_s_pts, key=lambda p: p[0])
    # Middle south-wall band (4 points around Z ≈ -1330.0, sorted West to East)
    mid_pts = sorted([p for p in simp if p not in north_pts and p not in wing_s_pts], key=lambda p: p[0])
    SW, S_WL, S_ER, SE = mid_pts

    props = feat["properties"]
    return {
        "NE": NE, "NW": NW, "SW": SW, "S_WL": S_WL,
        "RW_SW": RW_SW, "RW_SE": RW_SE, "S_ER": S_ER, "SE": SE,
        "ring": [NE, NW, SW, S_WL, RW_SW, RW_SE, S_ER, SE],
        "props": props,
    }


FP = load_surveyed_footprint()
NE, NW, SW, S_WL = FP["NE"], FP["NW"], FP["SW"], FP["S_WL"]
RW_SW, RW_SE, S_ER, SE = FP["RW_SW"], FP["RW_SE"], FP["S_ER"], FP["SE"]

FOOT_XS = [p[0] for p in FP["ring"]]
FOOT_ZS = [p[1] for p in FP["ring"]]
X_MIN, X_MAX = min(FOOT_XS), max(FOOT_XS)               # -770.09 .. -740.92 (29.17 m)
Z_MIN, Z_MAX = min(FOOT_ZS), max(FOOT_ZS)               # -1346.53 .. -1323.47 (23.06 m)

# Sidewalk & curb extents (E Burnside centerline Z ≈ -1358.4, SE 32nd centerline X ≈ -730.8)
Z_CURB_N = -1350.05                                     # E Burnside south curb (~3.55 m north sidewalk)
X_CURB_E = -736.55                                      # SE 32nd west curb (~4.40 m east sidewalk)
Z_LOT_S = -1320.40                                      # rear asphalt service apron behind south wing
WALK_LIFT = 0.19                                        # sidewalk slab top over DEM
LOT_LIFT = 0.10                                         # rear service asphalt lift over DEM

MIN_DEM = min(
    dem(x, z)
    for x in (X_MIN, (X_MIN + X_MAX) * 0.5, X_MAX, X_CURB_E)
    for z in (Z_CURB_N, Z_MIN, -1330.0, Z_MAX, Z_LOT_S)
)
MAX_DEM = max(dem(x, z) for x, z in FP["ring"])

# Architectural vertical elevations (Godot world Y meters)
SKIRT_Y = MIN_DEM - 1.15                                # foundation skirts buried 1.15 m below min(dem)
F = 59.10                                               # finished main record-store ground floor
Y_SILL1 = F + 0.65                                      # Burnside display window sill
Y_HEAD1 = F + 2.95                                      # storefront lintel / glass head
Y_AWN_BOT = F + 2.86                                    # scalloped awning valance bottom
Y_AWN_EDGE = F + 3.14                                   # awning outer eave
Y_AWN_TOP = F + 3.62                                    # awning wall attachment (below belt course)
Y_CEIL1 = F + 3.55                                      # ground-floor ceiling
Y_BELT = F + 3.70                                       # yellow architectural belt course between stories
Y_FLOOR2 = F + 3.92                                     # 2nd-story jazz-loft mezzanine floor
Y_SILL2 = F + 5.42                                      # 2nd-story recessed window sill (cleanly above main signboard)
Y_HEAD2 = F + 6.95                                      # 2nd-story window head
Y_ROOF = F + 7.45                                       # main flat roof deck (66.55 m)
Y_PARAPET = F + 8.20                                    # perimeter roof parapet top (67.30 m)
Y_CROWN = F + 8.90                                      # Burnside stepped center pediment crest (68.00 m)
Y_WING_ROOF = F + 5.10                                  # lower rear south-wing roof deck (64.20 m)
Y_WING_PARA = F + 5.70                                  # rear south-wing parapet top (64.80 m)

# ------------------------------------------------------------------------------------------------ 7 PBR Materials & Texture Layout
MATS = (
    "MM_StuccoBlue",                                    # 2048px blue/yellow/cream painted stucco & trim bands
    "MM_BrickMasonry",                                  # 2048px Portland brick pilasters, soldier courses & concrete plinth
    "MM_SignageArt",                                    # 2048px MUSIC MILLENNIUM, KEEP PORTLAND WEIRD, murals, posters, neon (emissive)
    "MM_WoodInterior",                                  # 2048px wooden LP bins, vinyl stacks, guitars, interior walls/ceiling (warm emissive)
    "MM_MetalTrim",                                     # 2048px storefront aluminum, galvanized coping/HVAC/louvers, metal racks
    "MM_GroundRoof",                                    # 2048px Portland concrete sidewalks, curbs, asphalt, flat roof membrane
    "MM_GlassClear",                                    # transparent storefront & 2nd-story glazing (BLEND, doubleSided)
)

# Band definitions per trim sheet: (pixel rows, world meters tall, world meters wide, repeats vertically)
BAND_SHEETS = {
    "MM_StuccoBlue": {
        "STUCCO": (768, 2.4, 6.0, True),
        "RIBBED": (384, 1.2, 4.0, True),
        "TRIM":   (320, 0.6, 5.0, False),
        "CANVAS": (320, 0.8, 4.0, True),
        "PAINT":  (256, 0.6, 4.0, False),
    },
    "MM_BrickMasonry": {
        "BRICK":   (896, 1.4, 3.6, True),
        "SOLDIER": (320, 0.5, 3.6, False),
        "PLINTH":  (512, 1.5, 5.0, True),
        "STONE":   (320, 0.6, 4.0, False),
    },
    "MM_WoodInterior": {
        "OAK":     (512, 1.2, 3.0, True),
        "WALNUT":  (320, 0.9, 3.0, True),
        "LPBINS":  (384, 0.6, 2.4, False),
        "INTWALL": (384, 2.4, 6.0, True),
        "CEIL":    (256, 1.2, 4.8, True),
        "GUITAR":  (192, 0.6, 1.8, False),
    },
    "MM_MetalTrim": {
        "ALU":    (512, 1.0, 4.0, True),
        "GALV":   (512, 1.8, 4.5, True),
        "DARKM":  (512, 1.0, 4.0, True),
        "LOUVER": (512, 1.0, 2.0, True),
    },
    "MM_GroundRoof": {
        "CONC": (768, 3.0, 6.0, True),
        "ASPH": (640, 3.0, 6.0, True),
        "ROOF": (640, 4.5, 9.0, True),
    },
}

SHEET_ROWS = {}
for _mname, _bands in BAND_SHEETS.items():
    _y, _rmap = 0, {}
    for _bk, _bv in _bands.items():
        _rmap[_bk] = (_y, _y + _bv[0])
        _y += _bv[0]
    assert _y == TEX_SIZE, (_mname, _y)
    SHEET_ROWS[_mname] = _rmap

# MM_SignageArt 2048x2048 atlas regions (x, y, w, h) with y downward
SIGN_REG = {
    "MAIN_SIGN":  (0,    0,    1536, 360),              # Bold MUSIC MILLENNIUM fascia signboard
    "BLADE":      (1536, 0,    512,  720),              # Projecting corner MUSIC MILLENNIUM + vinyl disc blade sign
    "MURAL":      (0,    360,  1536, 560),              # SE 32nd KEEP PORTLAND WEIRD + psychedelic Beatles-inspired mural
    "VALANCE":    (0,    920,  1536, 128),              # Awning valance lettering
    "OPEN_NEON":  (1536, 720,  512,  256),              # Glowing OPEN / VINYL neon window sign
    "ADDR_3158":  (1536, 976,  512,  160),              # Backlit 3158 E BURNSIDE transom sign
    "ALBUM_ROW1": (0,    1048, 1024, 256),              # 4 colorful indie/rock/jazz vinyl LP covers
    "ALBUM_ROW2": (0,    1304, 1024, 256),              # 4 psychedelic/classic vinyl LP covers
    "POSTER1":    (1024, 1048, 256,  384),              # Concert gig poster: LIVE IN-STORE
    "POSTER2":    (1280, 1048, 256,  384),              # Concert gig poster: RECORD STORE DAY
    "POSTER3":    (1536, 1136, 256,  384),              # Concert gig poster: JAZZ UPSTAIRS
    "POSTER4":    (1792, 1136, 256,  384),              # Concert gig poster: KEEP PORTLAND WEIRD
    "KPW_WINDOW": (1024, 1432, 512,  256),              # KEEP PORTLAND WEIRD window banner
    "CREST_1969": (1536, 1520, 512,  256),              # Parapet pediment EST. 1969 vinyl emblem
    "AFRAME":     (0,    1560, 512,  400),              # Sidewalk A-frame chalkboard sign
    "FLYER_BOX":  (512,  1560, 256,  256),              # Street newspaper/music-paper box graphic
    "VINYL_DISC": (768,  1560, 256,  256),              # Detailed grooved 12-inch vinyl record with yellow label
    "WALL_ALBUM": (1024, 1688, 512,  256),              # Interior framed LP gallery grid
}

SWATCHES = {
    "warm":   (0,   (255, 224, 160), 1.00),
    "amber":  (1,   (255, 178, 64),  1.00),
    "yellow": (2,   (255, 220, 58),  0.95),
    "red":    (3,   (255, 52,  48),  0.95),
    "cyan":   (4,   (86,  218, 255), 0.95),
    "white":  (5,   (255, 250, 238), 0.95),
    "blue":   (6,   (54,  126, 255), 0.90),
    "pink":   (7,   (255, 92,  180), 0.90),
    "green":  (8,   (64,  228, 120), 0.85),
    "black":  (9,   (18,  20,  24),  0.00),
}
SWATCH_Y = 1960

# ------------------------------------------------------------------------------------------------ mesh buckets & sanitizer
BUCKETS = {}
OBJ = "MM_Building"


class Bucket:
    def __init__(self):
        self.v = []
        self.f = []
        self.uv = []
        self.c = []
        self.s = []


def poly_normal(pts):
    """Newell normal (magnitude = 2 * polygon area)."""
    nx = ny = nz = 0.0
    n = len(pts)
    for i in range(n):
        a = pts[i]
        b = pts[(i + 1) % n]
        nx += (a[1] - b[1]) * (a[2] + b[2])
        ny += (a[2] - b[2]) * (a[0] + b[0])
        nz += (a[0] - b[0]) * (a[1] + b[1])
    return (nx, ny, nz)


def emit(mat, pts, uvs, col, faces=None, smooth=False):
    b = BUCKETS.setdefault((OBJ, mat), Bucket())
    base = len(b.v)
    b.v.extend((float(p[0]), float(p[1]), float(p[2])) for p in pts)
    b.uv.extend((float(q[0]), float(q[1])) for q in uvs)
    if isinstance(col[0], (int, float)):
        c4 = (float(col[0]), float(col[1]), float(col[2]), float(col[3]))
        b.c.extend([c4] * len(pts))
    else:
        b.c.extend((float(c[0]), float(c[1]), float(c[2]), float(c[3])) for c in col)
    flist = faces if faces is not None else [tuple(range(len(pts)))]
    for f in flist:
        if len(f) <= 4:
            b.f.append(tuple(base + k for k in f))
            b.s.append(smooth)
        else:
            for k in range(1, len(f) - 1):
                b.f.append((base + f[0], base + f[k], base + f[k + 1]))
                b.s.append(smooth)


def _clip_poly_t(rows, tvals, lo, hi):
    """Clip convex polygon rows (x,y,z, r,g,b,a, u) to lo <= t <= hi."""
    for sgn, lim in ((1.0, lo), (-1.0, hi)):
        Q, q = [], []
        n = len(rows)
        for i in range(n):
            j = (i + 1) % n
            a = sgn * (tvals[i] - lim)
            b = sgn * (tvals[j] - lim)
            if a >= 0.0:
                Q.append(rows[i])
                q.append(tvals[i])
            if a * b < 0.0:
                k = a / (a - b)
                ri, rj = rows[i], rows[j]
                Q.append(tuple(ri[m] + (rj[m] - ri[m]) * k for m in range(8)))
                q.append(tvals[i] + (tvals[j] - tvals[i]) * k)
        rows, tvals = Q, q
        if len(rows) < 3:
            return [], []
    return rows, tvals


def band_face(mat, band, pts, col=WHITE, out=None, axis=None, tr=None):
    """Emit flat convex polygon mapped into a horizontal trim-sheet band with tiled U and clamped/sliced V."""
    _, hm, wm, rep = BAND_SHEETS[mat][band]
    y0, y1 = SHEET_ROWS[mat][band]
    pts = [V(*p) for p in pts]
    nrm = poly_normal(pts)
    if vlen(nrm) < 2e-6:
        return
    if out is not None and vdot(nrm, out) < 0.0:
        pts.reverse()
        nrm = vmul(nrm, -1.0)
        if not isinstance(col[0], (int, float)):
            col = list(col)[::-1]
    n = unit(nrm)
    if axis is not None:
        ax = V(*axis)
        s = unit(vsub(ax, vmul(n, vdot(ax, n))))
    elif abs(n[1]) > 0.8:
        s = (1.0, 0.0, 0.0)
    else:
        s = unit(vcross(UP, n))
    t_ax = vcross(n, s)
    S_vals = [vdot(p, s) / wm for p in pts]
    off = math.floor(min(S_vals))
    T_vals = [vdot(p, t_ax) for p in pts]
    cols = [col] * len(pts) if isinstance(col[0], (int, float)) else list(col)

    def vv(t):
        tc = min(max(t, 0.0), 1.0)
        return 1.0 - (y1 - 2.0 - tc * (y1 - y0 - 4.0)) / TEX_SIZE

    if rep and tr is None:
        R = [(p[0], p[1], p[2], c[0], c[1], c[2], c[3], u - off) for p, c, u in zip(pts, cols, S_vals)]
        Tn = [t / hm for t in T_vals]
        k0 = math.floor(min(Tn) + 1e-6)
        k1 = math.ceil(max(Tn) - 1e-6)
        for k in range(k0, k1):
            P, q = _clip_poly_t(R, Tn, float(k), float(k + 1))
            if len(P) >= 3:
                p3 = [(a[0], a[1], a[2]) for a in P]
                if vlen(poly_normal(p3)) > 2e-6:
                    emit(mat, p3, [(a[7], vv(tv - k)) for a, tv in zip(P, q)], [(a[3], a[4], a[5], a[6]) for a in P])
    else:
        lo, hi = min(T_vals), max(T_vals)
        span = max(hi - lo, 1e-6)
        a, b = tr if tr is not None else (0.0, 1.0)
        uvs = [(u - off, vv(a + (b - a) * (t - lo) / span)) for u, t in zip(S_vals, T_vals)]
        emit(mat, pts, uvs, cols)


# Short material-band helpers
def SB(band, pts, col=WHITE, out=None, axis=None, tr=None):
    band_face("MM_StuccoBlue", band, pts, col, out, axis, tr)


def BM(band, pts, col=WHITE, out=None, axis=None, tr=None):
    band_face("MM_BrickMasonry", band, pts, col, out, axis, tr)


def WI(band, pts, col=WHITE, out=None, axis=None, tr=None):
    band_face("MM_WoodInterior", band, pts, col, out, axis, tr)


def MT(band, pts, col=WHITE, out=None, axis=None, tr=None):
    band_face("MM_MetalTrim", band, pts, col, out, axis, tr)


def GR(band, pts, col=WHITE, out=UP, axis=None, tr=None):
    band_face("MM_GroundRoof", band, pts, col, out, axis, tr)


def SIGN(region, pts, col=WHITE, sub=(0.0, 0.0, 1.0, 1.0)):
    """Signage quad: pts bottom-left, bottom-right, top-right, top-left as read from outside."""
    x, y, w, h = SIGN_REG[region]
    m = 2.0
    u = lambda a: (x + m + (w - 2.0 * m) * a) / TEX_SIZE
    v = lambda b: 1.0 - (y + h - m - (h - 2.0 * m) * b) / TEX_SIZE
    emit(
        "MM_SignageArt",
        pts,
        [(u(sub[0]), v(sub[1])), (u(sub[2]), v(sub[1])), (u(sub[2]), v(sub[3])), (u(sub[0]), v(sub[3]))],
        col,
    )


def GLOW(swatch, pts, out=None, faces=None, smooth=False, col=WHITE):
    """Flat glowing swatch polygon in MM_SignageArt."""
    pts = [V(*p) for p in pts]
    if out is not None and faces is None and vdot(poly_normal(pts), out) < 0.0:
        pts.reverse()
    idx = SWATCHES[swatch][0]
    uv = ((idx * 64 + 32) / TEX_SIZE, 1.0 - (SWATCH_Y + 32) / TEX_SIZE)
    emit("MM_SignageArt", pts, [uv] * len(pts), col, faces, smooth)


def GLASS(pts, out):
    pts = [V(*p) for p in pts]
    if vdot(poly_normal(pts), out) < 0.0:
        pts.reverse()
    uvs = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)][:len(pts)] + [(0.0, 0.0)] * max(0, len(pts) - 4)
    emit("MM_GlassClear", pts, uvs, WHITE)


def box(mat, band, c, size, col=WHITE, yaw=0.0, skip="", R=None):
    """3D box centered at c with (sx, sy, sz). skip: any of b t n(-z) s(+z) w(-x) e(+x)."""
    R = rot_y(yaw) if R is None else R
    hx, hy, hz = size[0] * 0.5, size[1] * 0.5, size[2] * 0.5
    c = V(*c)
    q = lambda ax, ay, az: vadd(c, mat_mul_v(R, (ax * hx, ay * hy, az * hz)))
    sides = {
        "s": [(-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)],
        "n": [(1, -1, -1), (-1, -1, -1), (-1, 1, -1), (1, 1, -1)],
        "e": [(1, -1, 1), (1, -1, -1), (1, 1, -1), (1, 1, 1)],
        "w": [(-1, -1, -1), (-1, -1, 1), (-1, 1, 1), (-1, 1, -1)],
        "t": [(-1, 1, 1), (1, 1, 1), (1, 1, -1), (-1, 1, -1)],
        "b": [(-1, -1, -1), (1, -1, -1), (1, -1, 1), (-1, -1, 1)],
    }
    nrm = {"s": (0, 0, 1), "n": (0, 0, -1), "e": (1, 0, 0), "w": (-1, 0, 0), "t": (0, 1, 0), "b": (0, -1, 0)}
    for k, pts_k in sides.items():
        if k not in skip:
            ax = mat_mul_v(R, (1.0, 0.0, 0.0)) if k in "tb" else None
            band_face(mat, band, [q(*a) for a in pts_k], col, out=mat_mul_v(R, nrm[k]), axis=ax)


def beam(mat, band, a, b, w, h, col=WHITE, ends=False):
    a, b = V(*a), V(*b)
    ab = vsub(b, a)
    L = vlen(ab)
    if L < 1e-5:
        return
    d = unit(ab)
    ref = UP if abs(d[1]) < 0.95 else (1.0, 0.0, 0.0)
    s = unit(vcross(d, ref))
    u = vcross(s, d)
    box(mat, band, vmul(vadd(a, b), 0.5), (w, h, L), col, skip="" if ends else "ns", R=mat_cols(s, u, vmul(d, -1.0)))


def cyl(mat, band, a, b, r0, r1, segs, col=WHITE, cap=True, cap0=False, sw=None):
    """Cylinder or cone from a to b with optional glowing swatch."""
    a, b = V(*a), V(*b)
    ab = vsub(b, a)
    if vlen(ab) < 1e-6:
        return
    w = unit(ab)
    ref = (1.0, 0.0, 0.0) if abs(w[0]) < 0.9 else UP
    u = unit(vcross(ref, w))
    v = vcross(w, u)

    def ring(ctr, r):
        return [
            vadd(ctr, vmul(vadd(vmul(u, math.cos(2.0 * math.pi * i / segs)), vmul(v, math.sin(2.0 * math.pi * i / segs))), r))
            for i in range(segs)
        ]

    A = ring(a, r0)
    C = ring(b, r1)
    if r1 <= 0.0:
        P = A + [b]
        fs = [(i, (i + 1) % segs, segs) for i in range(segs)]
    elif r0 <= 0.0:
        P = C + [a]
        fs = [(segs, (i + 1) % segs, i) for i in range(segs)]
    else:
        P = A + C
        fs = [(i, (i + 1) % segs, segs + (i + 1) % segs, segs + i) for i in range(segs)]

    if sw is not None:
        GLOW(sw, P, faces=fs, smooth=True, col=col)
    else:
        y0, y1 = SHEET_ROWS[mat][band]
        wm = BAND_SHEETS[mat][band][2]
        va, vb = 1.0 - (y1 - 3.0) / TEX_SIZE, 1.0 - (y0 + 3.0) / TEX_SIZE
        per = 2.0 * math.pi * max(r0, r1) / wm
        uvs = [(abs(2.0 * (i % segs) / segs - 1.0) * per * 0.5, va if i < segs else vb) for i in range(len(P))]
        emit(mat, P, uvs, col, fs, True)

    for ok, R_, r, d_nrm in ((cap, C, r1, w), (cap0, A, r0, vmul(w, -1.0))):
        if ok and r > 0.0:
            if sw is not None:
                GLOW(sw, R_, out=d_nrm, col=col)
            else:
                band_face(mat, band, R_, col, out=d_nrm)


class Wall:
    """Wall from p0 -> p1 running left-to-right as seen from outside; u along wall, v in world Y, d outward."""
    def __init__(self, p0, p1):
        self.p0 = p0
        self.p1 = p1
        self.o = (float(p0[0]), 0.0, float(p0[1]))
        dx, dz = p1[0] - p0[0], p1[1] - p0[1]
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

    def q(self, mat, band, u0, u1, v0, v1, d=0.0, col=WHITE, tr=None):
        band_face(mat, band, self.r(u0, u1, v0, v1, d), col, out=self.n, axis=self.u, tr=tr)

    def b(self, mat, band, u0, u1, v0, v1, d0, d1, col=WHITE, ends=True, top=True, bottom=False, back=False):
        self.q(mat, band, u0, u1, v0, v1, d1, col)
        if back:
            band_face(mat, band, self.r(u0, u1, v0, v1, d0), cmul(col, 0.90), out=vmul(self.n, -1.0), axis=self.u)
        if ends:
            for u_e, o_n in ((u0, vmul(self.u, -1.0)), (u1, self.u)):
                band_face(
                    mat, band,
                    [self.p(u_e, v0, d0), self.p(u_e, v0, d1), self.p(u_e, v1, d1), self.p(u_e, v1, d0)],
                    cmul(col, 0.93), out=o_n,
                )
        if top:
            band_face(
                mat, band,
                [self.p(u0, v1, d1), self.p(u1, v1, d1), self.p(u1, v1, d0), self.p(u0, v1, d0)],
                col, out=UP, axis=self.u,
            )
        if bottom:
            band_face(
                mat, band,
                [self.p(u0, v0, d1), self.p(u1, v0, d1), self.p(u1, v0, d0), self.p(u0, v0, d0)],
                cmul(col, 0.80), out=vmul(UP, -1.0), axis=self.u,
            )


# Exact 8 surveyed perimeter walls (every outward normal points cleanly outside!)
W_N = Wall(NE, NW)       # North Burnside St front (29.10 m, u=0 at SE 32nd NE corner -> u=29.10 at NW)
W_W = Wall(NW, SW)       # West alley wall (16.49 m)
W_SW = Wall(SW, S_WL)    # South-west main rear wall (7.23 m)
W_RW = Wall(S_WL, RW_SW) # Rear wing west wall (6.48 m)
W_RS = Wall(RW_SW, RW_SE)# Rear wing south wall (12.42 m)
W_RE = Wall(RW_SE, S_ER) # Rear wing east wall (6.48 m)
W_SE = Wall(S_ER, SE)    # South-east main rear wall (9.43 m)
W_E = Wall(SE, NE)       # East SE 32nd Ave frontage (16.49 m, u=0 at SE -> u=16.49 at NE corner)

# ------------------------------------------------------------------------------------------------ physics markers
MARK = []


def mark(kind, pos, R=None, scale=(1.0, 1.0, 1.0)):
    R3 = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)) if R is None else tuple(tuple(float(v) for v in row) for row in R)
    MARK.append((f"{kind}_{len(MARK):03d}", (float(pos[0]), float(pos[1]), float(pos[2])), R3, (float(scale[0]), float(scale[1]), float(scale[2]))))


def wall_collider(w, u0, u1, v0, v1, d0, d1, kind="BOX"):
    mark(kind, w.p((u0 + u1) * 0.5, (v0 + v1) * 0.5, (d0 + d1) * 0.5), mat_cols(w.u, UP, w.n), (u1 - u0, v1 - v0, d1 - d0))


# ------------------------------------------------------------------------------------------------ reusable architectural parts
def pilaster(w, u0, u1, v_top, d=0.14):
    """Brick/stucco projecting architectural pilaster with buried concrete base, stone collar & yellow capital."""
    w.b("MM_BrickMasonry", "PLINTH", u0 - 0.03, u1 + 0.03, SKIRT_Y, F + 0.12, -0.22, d + 0.03, CONC_PLINTH)
    w.b("MM_BrickMasonry", "BRICK", u0, u1, F + 0.12, Y_BELT - 0.04, -0.22, d, BRICK_RED, top=False)
    w.b("MM_StuccoBlue", "TRIM", u0 - 0.04, u1 + 0.04, Y_BELT - 0.04, Y_BELT + 0.14, -0.10, d + 0.07, YELLOW_TRIM, bottom=True)
    w.b("MM_StuccoBlue", "STUCCO", u0 + 0.02, u1 - 0.02, Y_BELT + 0.14, v_top - 0.24, -0.05, d * 0.72, BLUE_DEEP, top=False)
    w.b("MM_StuccoBlue", "TRIM", u0 - 0.04, u1 + 0.04, v_top - 0.24, v_top, -0.05, d + 0.06, YELLOW_SIGN, bottom=True)


def storefront_window(w, u0, u1, panes=3, album_reg="ALBUM_ROW1", open_neon=False, kpw_banner=False):
    """Real carved storefront opening: concrete foundation skirt, dark bulkhead, aluminum mullions, glazing & album display ledge."""
    # Buried concrete skirt + dark charcoal bulkhead below sill
    w.q("MM_BrickMasonry", "PLINTH", u0, u1, SKIRT_Y, F - 0.02, -0.02, CONC_PLINTH)
    w.b("MM_StuccoBlue", "RIBBED", u0, u1, F - 0.02, Y_SILL1 - 0.08, -0.12, 0.01, CHARCOAL, ends=False, top=False)
    w.b("MM_BrickMasonry", "STONE", u0, u1, Y_SILL1 - 0.08, Y_SILL1, -0.24, 0.06, YELLOW_TRIM, ends=False, bottom=True)
    # Recessed header beam & soffit above glass
    w.b("MM_MetalTrim", "DARKM", u0, u1, Y_HEAD1, Y_HEAD1 + 0.16, -0.24, 0.04, CHARCOAL, ends=False, bottom=True)
    # Transparent glazing set inside reveal (NO outer wall quad blocking it!)
    step = (u1 - u0) / panes
    for i in range(panes):
        a = u0 + i * step + 0.025
        b = u0 + (i + 1) * step - 0.025
        GLASS(w.r(a, b, Y_SILL1 + 0.04, Y_HEAD1 - 0.04, -0.11), w.n)
    # 3D perimeter & vertical aluminum mullions + transom bar
    for i in range(panes + 1):
        u = u0 + i * step
        a, b = max(u0, u - 0.028), min(u1, u + 0.028)
        w.b("MM_MetalTrim", "ALU", a, b, Y_SILL1, Y_HEAD1, -0.15, -0.06, ALU_FRAME if 0 < i < panes else CHARCOAL, top=False)
    for v0, v1 in ((Y_SILL1, Y_SILL1 + 0.045), (Y_HEAD1 - 0.055, Y_HEAD1), (Y_HEAD1 - 0.56, Y_HEAD1 - 0.51)):
        w.b("MM_MetalTrim", "ALU", u0, u1, v0, v1, -0.14, -0.06, CHARCOAL, ends=False)

    # Interior wooden display ledge directly behind glass with angled 3D album-art sleeves!
    w.b("MM_WoodInterior", "OAK", u0 + 0.05, u1 - 0.05, Y_SILL1 - 0.06, Y_SILL1 + 0.02, -0.78, -0.18, WOOD_OAK, bottom=True)
    n_alb = max(3, int((u1 - u0) / 0.85))
    alb_w = 0.44
    for k in range(n_alb):
        au = u0 + (u1 - u0) * (k + 0.5) / n_alb
        sub_i = k % 4
        # Slight angled wooden easel + colorful LP cover facing out through the glass
        p_bl = w.p(au - alb_w * 0.5, Y_SILL1 + 0.03, -0.32)
        p_br = w.p(au + alb_w * 0.5, Y_SILL1 + 0.03, -0.32)
        p_tr = w.p(au + alb_w * 0.5, Y_SILL1 + 0.47, -0.42)
        p_tl = w.p(au - alb_w * 0.5, Y_SILL1 + 0.47, -0.42)
        SIGN(album_reg, [p_bl, p_br, p_tr, p_tl], WHITE, sub=(sub_i * 0.25, 0.0, (sub_i + 1) * 0.25, 1.0))
        # Second staggered taller album/poster behind
        if k % 2 == 0:
            q_bl = w.p(au - 0.20, Y_SILL1 + 0.48, -0.54)
            q_br = w.p(au + 0.20, Y_SILL1 + 0.48, -0.54)
            q_tr = w.p(au + 0.20, Y_SILL1 + 0.96, -0.58)
            q_tl = w.p(au - 0.20, Y_SILL1 + 0.96, -0.58)
            SIGN(f"POSTER{(k % 4) + 1}", [q_bl, q_br, q_tr, q_tl])

    # Optional glowing OPEN neon sign hanging inside the window
    if open_neon:
        um = (u0 + u1) * 0.5
        nw_h, nh = 0.62, 0.58
        yv = Y_SILL1 + 1.18
        w.b("MM_MetalTrim", "DARKM", um - nw_h - 0.03, um + nw_h + 0.03, yv - 0.03, yv + nh + 0.03, -0.28, -0.23, BLACK, bottom=True)
        SIGN("OPEN_NEON", w.r(um - nw_h, um + nw_h, yv, yv + nh, -0.222))
        for s in (-0.82, 0.82):
            cyl("MM_MetalTrim", "DARKM", w.p(um + nw_h * s, yv + nh, -0.25), w.p(um + nw_h * s, Y_HEAD1, -0.25), 0.008, 0.008, 4, BLACK, cap=False)

    # Optional KEEP PORTLAND WEIRD banner in corner display window
    if kpw_banner:
        um = (u0 + u1) * 0.5
        bw, bh = 0.92, 0.50
        yv = Y_SILL1 + 1.32
        w.b("MM_MetalTrim", "DARKM", um - bw - 0.03, um + bw + 0.03, yv - 0.03, yv + bh + 0.03, -0.28, -0.23, BLUE_DEEP, bottom=True)
        SIGN("KPW_WINDOW", w.r(um - bw, um + bw, yv, yv + bh, -0.222))


def upper_window(w, u0, u1, v0=Y_SILL2, v1=Y_HEAD2):
    """Real carved 2nd-story recessed window with yellow sill/lintel, divided-light sash, glass & warm interior backing."""
    # Yellow projecting stone sill & lintel
    w.b("MM_StuccoBlue", "TRIM", u0 - 0.09, u1 + 0.09, v0 - 0.11, v0, -0.24, 0.10, YELLOW_SIGN, bottom=True)
    w.b("MM_StuccoBlue", "TRIM", u0 - 0.08, u1 + 0.08, v1, v1 + 0.13, -0.24, 0.09, YELLOW_TRIM, bottom=True)
    # Recessed jambs (left, right, top reveal)
    for u_j, o_n in ((u0, w.u), (u1, vmul(w.u, -1.0))):
        SB("TRIM", [w.p(u_j, v0, 0.0), w.p(u_j, v0, -0.24), w.p(u_j, v1, -0.24), w.p(u_j, v1, 0.0)], YELLOW_DARK, out=o_n)
    SB("TRIM", [w.p(u0, v1, 0.0), w.p(u1, v1, 0.0), w.p(u1, v1, -0.24), w.p(u0, v1, -0.24)], YELLOW_DARK, out=vmul(UP, -1.0))
    # Dark outer sash frame + center horizontal meeting rail + vertical mullion
    w.b("MM_MetalTrim", "DARKM", u0, u0 + 0.055, v0, v1, -0.22, -0.14, CHARCOAL, top=False)
    w.b("MM_MetalTrim", "DARKM", u1 - 0.055, u1, v0, v1, -0.22, -0.14, CHARCOAL, top=False)
    w.b("MM_MetalTrim", "DARKM", u0 + 0.055, u1 - 0.055, v0, v0 + 0.055, -0.22, -0.14, CHARCOAL, ends=False)
    w.b("MM_MetalTrim", "DARKM", u0 + 0.055, u1 - 0.055, v1 - 0.055, v1, -0.22, -0.14, CHARCOAL, ends=False, bottom=True)
    vm = v0 + (v1 - v0) * 0.52
    um = (u0 + u1) * 0.5
    w.b("MM_MetalTrim", "DARKM", u0 + 0.055, u1 - 0.055, vm - 0.025, vm + 0.025, -0.20, -0.14, ALU_FRAME, ends=False)
    w.b("MM_MetalTrim", "DARKM", um - 0.022, um + 0.022, v0 + 0.055, v1 - 0.055, -0.20, -0.14, ALU_FRAME, top=False)
    # Clear glazing
    GLASS(w.r(u0 + 0.055, u1 - 0.055, v0 + 0.055, v1 - 0.055, -0.18), w.n)
    # Recessed 2nd-story warm jazz-loft room box behind window (1.5 m deep, glows warmly at dusk!)
    depth = -1.45
    WI("INTWALL", w.r(u0 - 0.25, u1 + 0.25, v0 - 0.20, v1 + 0.25, depth), CREAM_WALL, out=w.n)
    WI("CEIL", [w.p(u0 - 0.2, v1 + 0.2, -0.24), w.p(u1 + 0.2, v1 + 0.2, -0.24), w.p(u1 + 0.2, v1 + 0.2, depth), w.p(u0 - 0.2, v1 + 0.2, depth)], WHITE, out=vmul(UP, -1.0))
    # Subtle warm ceiling strip inside loft window so dusk view glows authentically
    GLOW("warm", [w.p(u0 + 0.2, v1 + 0.18, -0.65), w.p(u1 - 0.2, v1 + 0.18, -0.65), w.p(u1 - 0.2, v1 + 0.18, -0.95), w.p(u0 + 0.2, v1 + 0.18, -0.95)], out=vmul(UP, -1.0))


def gooseneck_lamp(w, u, v, d_wall=0.04, reach=0.68):
    """3D sculpted gooseneck barn lamp with arm, bell shade, and glowing warm bulb."""
    p0 = w.p(u, v, d_wall)
    p1 = w.p(u, v + 0.14, d_wall + reach * 0.45)
    p2 = w.p(u, v + 0.10, d_wall + reach * 0.88)
    p3 = w.p(u, v - 0.04, d_wall + reach)
    cyl("MM_MetalTrim", "DARKM", w.p(u, v, d_wall - 0.02), w.p(u, v, d_wall + 0.04), 0.06, 0.05, 6, BLACK)
    for a, b in ((p0, p1), (p1, p2), (p2, p3)):
        cyl("MM_MetalTrim", "DARKM", a, b, 0.018, 0.018, 5, BLACK, cap=False)
    # Flared shade + glowing bulb underneath
    cyl("MM_MetalTrim", "DARKM", p3, vsub(p3, (0.0, 0.14, 0.0)), 0.045, 0.17, 8, YELLOW_SIGN, cap=False, cap0=True)
    cyl("MM_SignageArt", "", vsub(p3, (0.0, 0.06, 0.0)), vsub(p3, (0.0, 0.16, 0.0)), 0.042, 0.024, 6, WHITE, cap=True, sw="warm")


def downspout(w, u, v_top, v_bot, d=0.06):
    pts = [
        w.p(u, v_top, d + 0.16),
        w.p(u, v_top - 0.25, d),
        w.p(u, v_bot + 0.25, d),
        w.p(u, v_bot, d + 0.16),
    ]
    for a, b in zip(pts, pts[1:]):
        cyl("MM_MetalTrim", "GALV", a, b, 0.048, 0.048, 6, GALV, cap=False)


# ------------------------------------------------------------------------------------------------ exterior elevations
def build_burnside_front():
    """North facade along E Burnside St (29.10 m): 2-story blue/yellow storefront, recessed poster entrance, awning."""
    global OBJ
    OBJ = "MM_Building"
    w = W_N

    # Pilasters dividing the 5 storefront bays (u=0 at NE/32nd corner -> u=29.10 at NW)
    # Corner pilasters wrap slightly (-0.14 at NE) to close the Burnside/32nd masonry mitre cleanly.
    pilasters = [(-0.14, 0.75), (5.20, 5.95), (10.90, 11.65), (16.45, 17.20), (22.40, 23.15), (28.35, w.L + 0.04)]
    for a, b in pilasters:
        pilaster(w, a, b, Y_PARAPET)

    # 4 storefront display window bays (real open glazing, NO solid wall behind!)
    storefront_window(w, 0.75, 5.20, panes=3, album_reg="ALBUM_ROW1", kpw_banner=True)
    storefront_window(w, 5.95, 10.90, panes=3, album_reg="ALBUM_ROW2", open_neon=True)
    storefront_window(w, 17.20, 22.40, panes=3, album_reg="ALBUM_ROW1")
    storefront_window(w, 23.15, 28.35, panes=3, album_reg="ALBUM_ROW2")

    # Bay 3: Deeply recessed record-store entrance vestibule (u = 11.65 .. 16.45, depth = 1.65 m!)
    u0, u1 = 11.65, 16.45
    dep = 1.65
    um = (u0 + u1) * 0.5
    walk_ent = dem(*w.p(um, 0.0, 0.6)[0::2]) + WALK_LIFT
    # Threshold step & terrazzo vestibule floor
    BM("PLINTH", [w.p(u0, F, 0.0), w.p(u1, F, 0.0), w.p(u1, F, -dep), w.p(u0, F, -dep)], CONC_WALK, out=UP)
    BM("PLINTH", w.r(u0, u1, SKIRT_Y, F, 0.0), CONC_PLINTH, out=w.n)
    # Recessed ceiling soffit + warm vestibule ceiling light
    SB("PAINT", [w.p(u0, Y_HEAD1, 0.0), w.p(u1, Y_HEAD1, 0.0), w.p(u1, Y_HEAD1, -dep), w.p(u0, Y_HEAD1, -dep)], YELLOW_DARK, out=vmul(UP, -1.0))
    GLOW("warm", [w.p(um - 0.65, Y_HEAD1 - 0.015, -0.45), w.p(um + 0.65, Y_HEAD1 - 0.015, -0.45), w.p(um + 0.65, Y_HEAD1 - 0.015, -1.15), w.p(um - 0.65, Y_HEAD1 - 0.015, -1.15)], out=vmul(UP, -1.0))
    # Vestibule side walls plastered with framed concert posters (angled slightly outward!)
    for side_u, o_n, p_regs in ((u0, w.u, ("POSTER1", "POSTER2")), (u1, vmul(w.u, -1.0), ("POSTER3", "POSTER4"))):
        SB("STUCCO", [w.p(side_u, F, 0.0), w.p(side_u, F, -dep), w.p(side_u, Y_HEAD1, -dep), w.p(side_u, Y_HEAD1, 0.0)], BLUE_DEEP, out=o_n)
        # Poster frames mounted proud on vestibule side walls
        for k, reg in enumerate(p_regs):
            d_a = -0.18 - k * 0.72
            d_b = d_a - 0.60
            in_off = 0.025 if side_u == u0 else -0.025
            pts = (
                [w.p(side_u + in_off, F + 0.88, d_a), w.p(side_u + in_off, F + 0.88, d_b), w.p(side_u + in_off, F + 1.84, d_b), w.p(side_u + in_off, F + 1.84, d_a)]
                if side_u == u0
                else [w.p(side_u + in_off, F + 0.88, d_b), w.p(side_u + in_off, F + 0.88, d_a), w.p(side_u + in_off, F + 1.84, d_a), w.p(side_u + in_off, F + 1.84, d_b)]
            )
            SIGN(reg, pts)
    # Recessed back wall of vestibule: vivid red-framed double glass doors + sidelights + backlit 3158 transom
    d_door = -dep
    door_top = F + 2.24
    # Left & right glazed sidelights flanking double doors
    for sa, sb in ((u0, um - 1.05), (um + 1.05, u1)):
        w.b("MM_StuccoBlue", "RIBBED", sa, sb, F, Y_SILL1, d_door - 0.08, d_door + 0.03, CHARCOAL, ends=False)
        GLASS(w.r(sa + 0.05, sb - 0.05, Y_SILL1 + 0.03, door_top - 0.05, d_door - 0.02), w.n)
        w.b("MM_MetalTrim", "DARKM", sa, sa + 0.05, F, Y_HEAD1, d_door - 0.06, d_door + 0.02, CHARCOAL, top=False)
        w.b("MM_MetalTrim", "DARKM", sb - 0.05, sb, F, Y_HEAD1, d_door - 0.06, d_door + 0.02, CHARCOAL, top=False)
    # Double red-framed glazed doors with brass push bars
    for da, db in ((um - 1.02, um - 0.02), (um + 0.02, um + 1.02)):
        w.b("MM_StuccoBlue", "PAINT", da, da + 0.10, F + 0.02, door_top, d_door - 0.05, d_door + 0.02, RED_DOOR, top=False)
        w.b("MM_StuccoBlue", "PAINT", db - 0.10, db, F + 0.02, door_top, d_door - 0.05, d_door + 0.02, RED_DOOR, top=False)
        w.b("MM_StuccoBlue", "PAINT", da + 0.10, db - 0.10, F + 0.02, F + 0.42, d_door - 0.05, d_door + 0.02, RED_DOOR, ends=False)
        w.b("MM_StuccoBlue", "PAINT", da + 0.10, db - 0.10, door_top - 0.12, door_top, d_door - 0.05, d_door + 0.02, RED_DOOR, ends=False, bottom=True)
        GLASS(w.r(da + 0.10, db - 0.10, F + 0.42, door_top - 0.12, d_door - 0.015), w.n)
        w.b("MM_MetalTrim", "ALU", da + 0.08, db - 0.08, F + 0.98, F + 1.05, d_door + 0.03, d_door + 0.08, COPPER_WARM, bottom=True)
    # Door transom header + backlit 3158 address box
    w.b("MM_StuccoBlue", "TRIM", u0, u1, door_top, door_top + 0.10, d_door - 0.06, d_door + 0.05, YELLOW_SIGN, ends=False, bottom=True)
    GLASS(w.r(u0 + 0.06, um - 1.08, door_top + 0.10, Y_HEAD1 - 0.05, d_door - 0.02), w.n)
    GLASS(w.r(um + 1.08, u1 - 0.06, door_top + 0.10, Y_HEAD1 - 0.05, d_door - 0.02), w.n)
    SIGN("ADDR_3158", w.r(um - 1.04, um + 1.04, door_top + 0.14, Y_HEAD1 - 0.08, d_door + 0.03))
    w.b("MM_MetalTrim", "DARKM", u0, u1, Y_HEAD1, Y_HEAD1 + 0.16, -0.20, 0.04, CHARCOAL, ends=False, bottom=True)
    mark("SILL", w.p(um, F, -0.45), mat_cols(w.u, UP, w.n), (u1 - u0 - 0.2, 0.25, 1.3))
    mark("FLOOR", w.p(um, F - 0.10, -dep * 0.5), mat_cols(w.u, UP, w.n), (u1 - u0, 0.20, dep))

    # Spandrel band between storefront head and yellow belt course
    w.q("MM_StuccoBlue", "STUCCO", 0.0, w.L, Y_HEAD1 + 0.16, Y_BELT, 0.0, BLUE_BODY)
    # Bold projecting golden-yellow horizontal belt course dividing 1st & 2nd stories
    w.b("MM_StuccoBlue", "TRIM", -0.18, w.L + 0.06, Y_BELT, Y_BELT + 0.22, -0.05, 0.18, YELLOW_SIGN, bottom=True)

    # 2nd-story facade with 7 REAL CARVED recessed window bays (never covered by outer wall!)
    w2_spans = [
        (1.45, 3.15), (4.65, 6.35), (8.05, 9.75),
        (13.15, 14.95),
        (18.35, 20.05), (21.75, 23.45), (25.15, 26.85),
    ]
    # Continuous blue stucco signboard frieze below 2nd-story sills & upper frieze above heads
    w.q("MM_StuccoBlue", "STUCCO", 0.0, w.L, Y_BELT + 0.22, Y_SILL2, 0.0, BLUE_BODY)
    w.q("MM_StuccoBlue", "STUCCO", 0.0, w.L, Y_HEAD2, Y_PARAPET - 0.22, 0.0, BLUE_BODY)
    # Piers between upper windows
    cur = 0.0
    for a, b in w2_spans:
        if a > cur + 0.01:
            w.q("MM_StuccoBlue", "STUCCO", cur, a, Y_SILL2, Y_HEAD2, 0.0, BLUE_BODY)
        upper_window(w, a, b)
        cur = b
    if w.L > cur + 0.01:
        w.q("MM_StuccoBlue", "STUCCO", cur, w.L, Y_SILL2, Y_HEAD2, 0.0, BLUE_BODY)

    # Stepped architectural parapet cornice with golden-yellow trim & central stepped pediment crest!
    w.b("MM_StuccoBlue", "TRIM", -0.22, w.L + 0.08, Y_PARAPET - 0.22, Y_PARAPET, -0.35, 0.22, YELLOW_SIGN, bottom=True)
    w.b("MM_MetalTrim", "GALV", -0.25, w.L + 0.10, Y_PARAPET, Y_PARAPET + 0.08, -0.38, 0.25, GALV, bottom=True)
    # Central stepped parapet pediment above Burnside entrance
    p_a, p_b = 10.60, 17.50
    w.b("MM_StuccoBlue", "STUCCO", p_a, p_b, Y_PARAPET, Y_CROWN - 0.18, -0.32, 0.06, BLUE_DEEP, back=True)
    w.b("MM_StuccoBlue", "TRIM", p_a - 0.10, p_b + 0.10, Y_CROWN - 0.18, Y_CROWN, -0.36, 0.24, YELLOW_SIGN, bottom=True, back=True)
    w.b("MM_MetalTrim", "GALV", p_a - 0.12, p_b + 0.12, Y_CROWN, Y_CROWN + 0.07, -0.38, 0.26, GALV, bottom=True)
    # Decorative vertical yellow accent ribs flanking the central crest (above main signboard)
    for rx in (p_a + 0.45, p_b - 0.45):
        w.b("MM_StuccoBlue", "TRIM", rx - 0.14, rx + 0.14, Y_SILL2 - 0.08, Y_CROWN - 0.18, 0.0, 0.12, YELLOW_TRIM)

    # Continuous 3D sloped Burnside storefront awning with steel tie rods & scalloped valance
    build_awning(w, 0.45, w.L - 0.45, depth=1.35)
    downspout(w, 28.90, Y_ROOF, SKIRT_Y + 0.8)


def build_awning(w, u0, u1, depth=1.35):
    """3D sloped striped blue/yellow canvas & metal canopy awning with scalloped valance, tie rods, and soffit downlights."""
    vt, ve, vb = Y_AWN_TOP, Y_AWN_EDGE, Y_AWN_BOT
    n_bays = 10
    us = linspace(u0, u1, n_bays + 1)
    for i, (a, b) in enumerate(zip(us, us[1:])):
        col = BLUE_DEEP if i % 2 == 0 else cmul(BLUE_BODY, 1.08)
        SB("CANVAS", [w.p(a, ve, depth), w.p(b, ve, depth), w.p(b, vt, 0.03), w.p(a, vt, 0.03)], col, out=vadd(w.n, UP), axis=w.u)
        # Underside soffit
        SB("CANVAS", [w.p(a, ve - 0.02, depth - 0.02), w.p(b, ve - 0.02, depth - 0.02), w.p(b, vt - 0.04, 0.03), w.p(a, vt - 0.04, 0.03)], cmul(CHARCOAL, 0.85), out=vmul(vadd(w.n, UP), -1.0), axis=w.u)
    # Side triangular end-cheeks
    for u_e, o_n in ((u0, vmul(w.u, -1.0)), (u1, w.u)):
        SB("CANVAS", [w.p(u_e, vb, depth), w.p(u_e, ve, depth), w.p(u_e, vt, 0.03), w.p(u_e, vb + 0.25, 0.03)], BLUE_DEEP, out=o_n)
    # Front fascia/valance strip with golden-yellow piping trim & valance copy
    w.q("MM_StuccoBlue", "CANVAS", u0, u1, vb, ve, depth, BLUE_DEEP)
    w.b("MM_StuccoBlue", "TRIM", u0 - 0.02, u1 + 0.02, ve - 0.04, ve + 0.03, depth - 0.02, depth + 0.03, YELLOW_SIGN, ends=False, bottom=True)
    w.b("MM_StuccoBlue", "TRIM", u0 - 0.02, u1 + 0.02, vb - 0.03, vb + 0.03, depth - 0.02, depth + 0.02, YELLOW_SIGN, ends=False)
    # Awning valance text panels left and right of entrance
    for vc in (6.5, 22.0):
        SIGN("VALANCE", w.r(vc - 4.2, vc + 4.2, vb + 0.03, ve - 0.04, depth + 0.012))
    # Steel structural tie rods anchoring canopy back to belt course (never piercing signboard!)
    for u_r in linspace(u0 + 1.2, u1 - 1.2, 6):
        cyl("MM_MetalTrim", "DARKM", w.p(u_r, ve + 0.02, depth - 0.14), w.p(u_r, Y_BELT + 0.10, 0.04), 0.018, 0.018, 5, BLACK, cap=False)
    # Warm under-awning soffit downlights
    for u_l in linspace(u0 + 1.8, u1 - 1.8, 7):
        GLOW("warm", [w.p(u_l - 0.12, ve + 0.14, depth * 0.55), w.p(u_l + 0.12, ve + 0.14, depth * 0.55), w.p(u_l + 0.12, ve + 0.14, depth * 0.55 - 0.18), w.p(u_l - 0.12, ve + 0.14, depth * 0.55 - 0.18)], out=vmul(UP, -1.0))


def build_east_32nd_facade():
    """East facade along SE 32nd Ave (16.49 m): corner storefront window + iconic KEEP PORTLAND WEIRD & psychedelic mural."""
    global OBJ
    OBJ = "MM_Building"
    w = W_E                                             # u=0 at SE -> u=16.49 at NE corner

    # Corner & intermediate brick pilasters
    for a, b in ((0.0, 0.72), (10.65, 11.35), (w.L - 0.75, w.L)):
        pilaster(w, a, b, Y_PARAPET)

    # North corner bay (u = 11.35 .. 15.74): wrapping display window with guitars & albums visible inside!
    storefront_window(w, 11.35, w.L - 0.75, panes=3, album_reg="ALBUM_ROW1")
    w.q("MM_StuccoBlue", "STUCCO", 11.35, w.L - 0.75, Y_HEAD1 + 0.16, Y_BELT, 0.0, BLUE_BODY)

    # Ground-floor South-to-Center span (u = 0.72 .. 10.65): mural backing wall + concrete skirt + framed mural recess!
    w.q("MM_BrickMasonry", "PLINTH", 0.72, 10.65, SKIRT_Y, F + 0.25, 0.0, CONC_PLINTH)
    w.q("MM_StuccoBlue", "STUCCO", 0.72, 10.65, F + 0.25, Y_BELT, 0.0, BLUE_BODY)

    # Continuous golden-yellow belt course wrapping from Burnside onto SE 32nd Ave
    w.b("MM_StuccoBlue", "TRIM", -0.06, w.L + 0.06, Y_BELT, Y_BELT + 0.24, -0.05, 0.18, YELLOW_SIGN, bottom=True)

    # 2nd-story facade with 4 real carved recessed windows
    w2_spans = [(1.70, 3.25), (5.05, 6.60), (8.40, 9.95), (12.40, 14.10)]
    w.q("MM_StuccoBlue", "STUCCO", 0.0, w.L, Y_BELT + 0.24, Y_SILL2, 0.0, BLUE_BODY)
    w.q("MM_StuccoBlue", "STUCCO", 0.0, w.L, Y_HEAD2, Y_PARAPET - 0.22, 0.0, BLUE_BODY)
    cur = 0.0
    for a, b in w2_spans:
        if a > cur + 0.01:
            w.q("MM_StuccoBlue", "STUCCO", cur, a, Y_SILL2, Y_HEAD2, 0.0, BLUE_BODY)
        upper_window(w, a, b)
        cur = b
    if w.L > cur + 0.01:
        w.q("MM_StuccoBlue", "STUCCO", cur, w.L, Y_SILL2, Y_HEAD2, 0.0, BLUE_BODY)

    # Parapet cornice & galvanized coping
    w.b("MM_StuccoBlue", "TRIM", -0.08, w.L + 0.08, Y_PARAPET - 0.22, Y_PARAPET, -0.35, 0.22, YELLOW_SIGN, bottom=True)
    w.b("MM_MetalTrim", "GALV", -0.10, w.L + 0.10, Y_PARAPET, Y_PARAPET + 0.08, -0.38, 0.25, GALV, bottom=True)
    downspout(w, 0.35, Y_ROOF, SKIRT_Y + 0.8)


def build_west_and_rear_walls():
    """West alley wall, South main rear walls, and exact 12.42 m x 6.48 m South Rear Wing with service loading door."""
    global OBJ
    OBJ = "MM_Building"

    # West wall (16.49 m abutting narrow alley next to 3136 E Burnside)
    w = W_W
    w.q("MM_BrickMasonry", "PLINTH", 0.0, w.L, SKIRT_Y, F + 0.30, 0.0, CONC_PLINTH)
    w.q("MM_BrickMasonry", "BRICK", 0.0, w.L, F + 0.30, Y_BELT, 0.0, cmul(BRICK_RED, 0.92))
    w.q("MM_StuccoBlue", "STUCCO", 0.0, w.L, Y_BELT, Y_PARAPET - 0.18, 0.0, cmul(BLUE_BODY, 0.92))
    w.b("MM_StuccoBlue", "TRIM", -0.05, w.L + 0.05, Y_PARAPET - 0.18, Y_PARAPET, -0.35, 0.14, YELLOW_DARK, bottom=True)
    w.b("MM_MetalTrim", "GALV", -0.07, w.L + 0.07, Y_PARAPET, Y_PARAPET + 0.08, -0.38, 0.16, GALV, bottom=True)
    # Utility meter bank & conduit on west wall
    w.b("MM_MetalTrim", "GALV", 11.2, 12.0, F + 0.7, F + 1.55, 0.0, 0.22, GALV, bottom=True)
    w.b("MM_MetalTrim", "DARKM", 12.2, 12.75, F + 0.8, F + 1.45, 0.0, 0.18, CHARCOAL, bottom=True)
    downspout(w, 15.8, Y_ROOF, SKIRT_Y + 0.8)

    # South main walls flanking the rear wing (W_SW and W_SE)
    for w in (W_SW, W_SE):
        w.q("MM_BrickMasonry", "PLINTH", 0.0, w.L, SKIRT_Y, F + 0.35, 0.0, CONC_PLINTH)
        w.q("MM_BrickMasonry", "BRICK", 0.0, w.L, F + 0.35, Y_BELT, 0.0, cmul(BRICK_RED, 0.90))
        w.q("MM_StuccoBlue", "STUCCO", 0.0, w.L, Y_BELT, Y_PARAPET - 0.18, 0.0, cmul(CREAM_WALL, 0.94))
        w.b("MM_StuccoBlue", "TRIM", -0.04, w.L + 0.04, Y_PARAPET - 0.18, Y_PARAPET, -0.35, 0.14, YELLOW_DARK, bottom=True)
        w.b("MM_MetalTrim", "GALV", -0.06, w.L + 0.06, Y_PARAPET, Y_PARAPET + 0.08, -0.38, 0.16, GALV, bottom=True)

    # Upper 2nd-story south main wall spanning over the lower rear wing roof (from S_WL to S_ER)
    W_S_UPPER = Wall(S_WL, S_ER)
    W_S_UPPER.q("MM_StuccoBlue", "STUCCO", 0.0, W_S_UPPER.L, Y_WING_ROOF - 0.20, Y_PARAPET - 0.18, 0.0, cmul(CREAM_WALL, 0.95))
    W_S_UPPER.b("MM_StuccoBlue", "TRIM", -0.04, W_S_UPPER.L + 0.04, Y_PARAPET - 0.18, Y_PARAPET, -0.35, 0.14, YELLOW_DARK, bottom=True)
    W_S_UPPER.b("MM_MetalTrim", "GALV", -0.06, W_S_UPPER.L + 0.06, Y_PARAPET, Y_PARAPET + 0.08, -0.38, 0.16, GALV, bottom=True)
    # 2 high clerestory windows on the rear 2nd-story wall above the wing roof
    for a, b in ((2.0, 4.2), (8.2, 10.4)):
        W_S_UPPER.b("MM_MetalTrim", "DARKM", a - 0.06, b + 0.06, Y_WING_PARA + 0.35, Y_WING_PARA + 1.35, -0.04, 0.06, CHARCOAL, bottom=True)
        GLASS(W_S_UPPER.r(a, b, Y_WING_PARA + 0.40, Y_WING_PARA + 1.30, 0.07), W_S_UPPER.n)

    # Lower 1.5-story South Rear Wing (W_RW, W_RS, W_RE — exact 12.42 m x 6.48 m projection!)
    for w in (W_RW, W_RS, W_RE):
        w.q("MM_BrickMasonry", "PLINTH", 0.0, w.L, SKIRT_Y, F + 0.35, 0.0, CONC_PLINTH)
        w.q("MM_BrickMasonry", "BRICK", 0.0, w.L, F + 0.35, Y_WING_PARA - 0.16, 0.0, cmul(BRICK_RED, 0.94))
        w.b("MM_StuccoBlue", "TRIM", -0.05, w.L + 0.05, Y_WING_PARA - 0.16, Y_WING_PARA, -0.30, 0.14, YELLOW_TRIM, bottom=True)
        w.b("MM_MetalTrim", "GALV", -0.07, w.L + 0.07, Y_WING_PARA, Y_WING_PARA + 0.07, -0.32, 0.16, GALV, bottom=True)

    # Rear loading double steel service door, concrete stoop, metal rain canopy & security wall-pack lamp on W_RS
    w = W_RS
    du0, du1 = 4.60, 6.70
    g_rear = dem(*w.p(5.65, 0.0, 0.6)[0::2]) + LOT_LIFT
    w.b("MM_BrickMasonry", "PLINTH", du0 - 0.35, du1 + 0.35, SKIRT_Y, F + 0.02, 0.0, 1.05, CONC_WALK)
    w.b("MM_MetalTrim", "DARKM", du0 - 0.09, du1 + 0.09, F + 0.02, F + 2.34, 0.0, 0.08, CHARCOAL, bottom=True)
    w.b("MM_MetalTrim", "GALV", du0, du1, F + 0.04, F + 2.28, 0.08, 0.12, BLUE_DEEP)
    w.b("MM_MetalTrim", "DARKM", (du0 + du1) * 0.5 - 0.02, (du0 + du1) * 0.5 + 0.02, F + 0.04, F + 2.28, 0.12, 0.14, BLACK, top=False)
    # Metal loading canopy over rear service door
    w.b("MM_MetalTrim", "DARKM", du0 - 0.45, du1 + 0.45, F + 2.48, F + 2.64, 0.0, 1.15, CHARCOAL, bottom=True)
    for su in (du0 - 0.28, du1 + 0.28):
        cyl("MM_MetalTrim", "DARKM", w.p(su, F + 2.64, 0.98), w.p(su, F + 3.45, 0.04), 0.018, 0.018, 5, BLACK, cap=False)
    # Rear security wall-pack lamp
    w.b("MM_MetalTrim", "DARKM", 5.45, 5.85, F + 2.75, F + 3.02, 0.0, 0.20, BLACK, bottom=True)
    GLOW("warm", [w.p(5.48, F + 2.742, 0.03), w.p(5.82, F + 2.742, 0.03), w.p(5.82, F + 2.742, 0.18), w.p(5.48, F + 2.742, 0.18)], out=vmul(UP, -1.0))
    # Louvered rear exhaust grilles + steel roof access ladder on W_RE
    for gu in (1.8, 9.6):
        w.b("MM_MetalTrim", "LOUVER", gu - 0.55, gu + 0.55, F + 2.20, F + 3.15, 0.0, 0.12, GALV, bottom=True)
    downspout(w, 0.45, Y_WING_ROOF, g_rear)
    downspout(w, w.L - 0.45, Y_WING_ROOF, g_rear)
    # Steel ladder climbing from rear wing roof to main roof on W_S_UPPER
    for lu in (10.9, 11.4):
        beam("MM_MetalTrim", "GALV", W_S_UPPER.p(lu, Y_WING_ROOF, 0.18), W_S_UPPER.p(lu, Y_PARAPET + 0.85, 0.18), 0.045, 0.045, GALV, ends=True)
    for k in range(10):
        ry = Y_WING_ROOF + 0.30 + k * 0.32
        beam("MM_MetalTrim", "GALV", W_S_UPPER.p(10.9, ry, 0.18), W_S_UPPER.p(11.4, ry, 0.18), 0.025, 0.025, GALV)


# ------------------------------------------------------------------------------------------------ signage, murals & lights
def build_signage_and_murals():
    """Bold MUSIC MILLENNIUM fascia & corner blade signs, KEEP PORTLAND WEIRD mural wall, gooseneck lamps & parapet crest."""
    global OBJ
    OBJ = "MM_Signage"

    # 1) Main Burnside MUSIC MILLENNIUM 3D framed fascia signboard (cleanly centered in frieze between belt & 2nd-floor sills!)
    w = W_N
    su0, su1 = 8.30, 19.80
    sv0, sv1 = Y_BELT + 0.26, Y_SILL2 - 0.30
    # Deep charcoal-navy cabinet box with golden-yellow molded perimeter frame
    w.b("MM_MetalTrim", "DARKM", su0, su1, sv0, sv1, 0.02, 0.24, BLUE_DEEP, bottom=True)
    ft = 0.08
    w.b("MM_StuccoBlue", "TRIM", su0 - ft, su1 + ft, sv0 - ft, sv0, 0.02, 0.30, YELLOW_SIGN, bottom=True)
    w.b("MM_StuccoBlue", "TRIM", su0 - ft, su1 + ft, sv1, sv1 + ft, 0.02, 0.30, YELLOW_SIGN, bottom=True)
    w.b("MM_StuccoBlue", "TRIM", su0 - ft, su0, sv0, sv1, 0.02, 0.30, YELLOW_SIGN, top=False)
    w.b("MM_StuccoBlue", "TRIM", su1, su1 + ft, sv0, sv1, 0.02, 0.30, YELLOW_SIGN, top=False)
    SIGN("MAIN_SIGN", w.r(su0 + 0.04, su1 - 0.04, sv0 + 0.04, sv1 - 0.04, 0.248))
    # 6 sculpted gooseneck barn lamps illuminating the main MUSIC MILLENNIUM sign (cleanly below 2nd-story sills!)
    for lu in linspace(su0 + 0.75, su1 - 0.75, 6):
        gooseneck_lamp(w, lu, sv1 + 0.14, d_wall=0.04, reach=0.66)

    # 2) Central Burnside parapet pediment emblem: EST. 1969 vinyl crest
    SIGN("CREST_1969", w.r(12.25, 15.85, Y_PARAPET + 0.08, Y_CROWN - 0.20, 0.072))

    # 3) Projecting illuminated NE Corner Blade Sign (visible down both E Burnside St and SE 32nd Ave!)
    # Projects diagonally 45 degrees out from the NE corner (E Burnside & SE 32nd)
    diag = unit(vadd(W_N.n, W_E.n))
    perp = (-diag[2], 0.0, diag[0])
    c_ne = (NE[0], 0.0, NE[1])
    d0, d1 = 0.28, 1.88                                 # 1.60 m wide vertical blade sign
    bv0, bv1 = Y_BELT + 0.45, Y_PARAPET - 0.25          # 3.15 m tall illuminated cabinet
    th = 0.14
    p_a0 = vadd(c_ne, vadd(vmul(diag, d0), vmul(perp, -th)))
    p_a1 = vadd(c_ne, vadd(vmul(diag, d1), vmul(perp, -th)))
    p_b0 = vadd(c_ne, vadd(vmul(diag, d0), vmul(perp, th)))
    p_b1 = vadd(c_ne, vadd(vmul(diag, d1), vmul(perp, th)))
    f_a = Wall((p_a1[0], p_a1[2]), (p_a0[0], p_a0[2]))  # faces E Burnside / NW
    f_b = Wall((p_b0[0], p_b0[2]), (p_b1[0], p_b1[2]))  # faces SE 32nd / SE
    bL = f_a.L
    for f in (f_a, f_b):
        f.q("MM_StuccoBlue", "TRIM", 0.0, bL, bv0, bv1, 0.0, YELLOW_SIGN)
        SIGN("BLADE", f.r(0.08, bL - 0.08, bv0 + 0.08, bv1 - 0.08, 0.015))
        # Chase bulbs ringing the blade sign rim!
        bulb_cols = ("yellow", "warm", "red", "cyan", "white")
        perim = 2.0 * (bL + (bv1 - bv0))
        n_bulbs = 28
        for i in range(n_bulbs):
            s = perim * i / n_bulbs
            H = bv1 - bv0
            if s < bL:
                bu, bv = s, bv0 + 0.04
            elif s < bL + H:
                bu, bv = bL - 0.04, bv0 + (s - bL)
            elif s < 2.0 * bL + H:
                bu, bv = bL - (s - bL - H), bv1 - 0.04
            else:
                bu, bv = 0.04, bv1 - (s - 2.0 * bL - H)
            bp = f.p(bu, bv, 0.01)
            cyl("MM_SignageArt", "", bp, vadd(bp, vmul(f.n, 0.055)), 0.026, 0.012, 5, WHITE, cap=True, sw=bulb_cols[i % len(bulb_cols)])
    # Blade cabinet side/top/bottom returns + steel wall brackets + top 3D spinning vinyl disc finial!
    for v_cap, o_n in ((bv0, vmul(UP, -1.0)), (bv1, UP)):
        MT("DARKM", [f_a.p(0, v_cap, 0), f_a.p(bL, v_cap, 0), f_b.p(0, v_cap, 0), f_b.p(bL, v_cap, 0)], BLUE_DEEP, out=o_n)
    MT("DARKM", [f_a.p(0, bv0, 0), f_b.p(bL, bv0, 0), f_b.p(bL, bv1, 0), f_a.p(0, bv1, 0)], BLUE_DEEP, out=diag)
    MT("DARKM", [f_a.p(bL, bv0, 0), f_b.p(0, bv0, 0), f_b.p(0, bv1, 0), f_a.p(bL, bv1, 0)], BLUE_DEEP, out=vmul(diag, -1.0))
    for v_br in (bv0 + 0.35, bv1 - 0.35):
        beam("MM_MetalTrim", "DARKM", vadd(c_ne, (0.0, v_br, 0.0)), vadd(c_ne, vadd(vmul(diag, d0 + 0.04), (0.0, v_br, 0.0))), 0.08, 0.08, CHARCOAL)
    # 3D oversized vinyl LP record emblem perched atop the corner blade sign!
    vc_ctr = vadd(c_ne, vadd(vmul(diag, (d0 + d1) * 0.5), (0.0, bv1 + 0.42, 0.0)))
    cyl("MM_MetalTrim", "DARKM", vsub(vc_ctr, vmul(perp, 0.045)), vadd(vc_ctr, vmul(perp, 0.045)), 0.44, 0.44, 16, BLACK)
    cyl("MM_StuccoBlue", "TRIM", vsub(vc_ctr, vmul(perp, 0.052)), vadd(vc_ctr, vmul(perp, 0.052)), 0.16, 0.16, 12, YELLOW_SIGN)
    cyl("MM_SignageArt", "", vsub(vc_ctr, vmul(perp, 0.058)), vadd(vc_ctr, vmul(perp, 0.058)), 0.04, 0.04, 8, WHITE, sw="red")

    # 4) SE 32nd Ave Iconic Mural Wall: KEEP PORTLAND WEIRD + Psychedelic Beatles-Inspired Music Mural!
    we = W_E
    mu0, mu1 = 1.05, 10.35
    mv0, mv1 = F + 0.42, Y_BELT - 0.12
    # Framed painted mural border + slightly proud art surface + 4 gooseneck mural wash lamps
    we.b("MM_StuccoBlue", "TRIM", mu0 - 0.09, mu1 + 0.09, mv0 - 0.09, mv0, 0.0, 0.08, YELLOW_SIGN, bottom=True)
    we.b("MM_StuccoBlue", "TRIM", mu0 - 0.09, mu1 + 0.09, mv1, mv1 + 0.09, 0.0, 0.08, YELLOW_SIGN, bottom=True)
    we.b("MM_StuccoBlue", "TRIM", mu0 - 0.09, mu0, mv0, mv1, 0.0, 0.08, YELLOW_SIGN, top=False)
    we.b("MM_StuccoBlue", "TRIM", mu1, mu1 + 0.09, mv0, mv1, 0.0, 0.08, YELLOW_SIGN, top=False)
    SIGN("MURAL", we.r(mu0, mu1, mv0, mv1, 0.024))
    for lu in linspace(mu0 + 1.1, mu1 - 1.1, 4):
        gooseneck_lamp(we, lu, mv1 + 0.14, d_wall=0.02, reach=0.58)

    # 5) Exterior gig-poster wheatpaste bulletin board on SE 32nd between mural and corner window
    we.b("MM_WoodInterior", "WALNUT", 10.72, 11.28, F + 0.85, F + 2.25, 0.14, 0.19, WOOD_WALNUT, bottom=True)
    SIGN("POSTER4", we.r(10.76, 11.24, F + 0.90, F + 1.56, 0.196))
    SIGN("POSTER1", we.r(10.76, 11.24, F + 1.60, F + 2.20, 0.196))


# ------------------------------------------------------------------------------------------------ roof & HVAC mechanicals
def build_roof():
    """Main flat roof & lower rear-wing roof membranes, inner parapet walls, 3 packaged HVAC units, ductwork & exhaust vents."""
    global OBJ
    OBJ = "MM_Roof"

    # Main flat roof membrane (exact rectangle inside NE-NW-SW-SE main footprint)
    w_n, w_e = W_N, W_E
    p_ne = w_n.p(0.32, Y_ROOF, -0.32)
    p_nw = w_n.p(w_n.L - 0.32, Y_ROOF, -0.32)
    p_sw = w_n.p(w_n.L - 0.32, Y_ROOF, -(w_e.L - 0.32))
    p_se = w_n.p(0.32, Y_ROOF, -(w_e.L - 0.32))
    # Split roof membrane into 2x2 quads for crisp texture scaling
    pm_n = vmul(vadd(p_ne, p_nw), 0.5)
    pm_s = vmul(vadd(p_se, p_sw), 0.5)
    pm_e = vmul(vadd(p_ne, p_se), 0.5)
    pm_w = vmul(vadd(p_nw, p_sw), 0.5)
    pm_c = vmul(vadd(pm_n, pm_s), 0.5)
    for quad in (
        [p_ne, pm_n, pm_c, pm_e],
        [pm_n, p_nw, pm_w, pm_c],
        [pm_e, pm_c, pm_s, p_se],
        [pm_c, pm_w, p_sw, pm_s],
    ):
        GR("ROOF", quad, WHITE, out=UP, axis=w_n.u)

    # Inner parapet flashing walls around main roof perimeter (outward normal faces INWARD onto roof deck!)
    for a, b in ((p_ne, p_nw), (p_nw, p_sw), (p_sw, p_se), (p_se, p_ne)):
        n_in = unit(vcross(UP, vsub(b, a)))
        MT("GALV", [a, b, vadd(b, (0.0, Y_PARAPET - Y_ROOF, 0.0)), vadd(a, (0.0, Y_PARAPET - Y_ROOF, 0.0))], cmul(GALV, 0.88), out=n_in)

    # Lower rear south-wing roof membrane (inside S_WL, RW_SW, RW_SE, S_ER)
    wr = W_RS
    r_sw = wr.p(0.28, Y_WING_ROOF, -0.28)
    r_se = wr.p(wr.L - 0.28, Y_WING_ROOF, -0.28)
    r_ne = wr.p(wr.L - 0.28, Y_WING_ROOF, -(W_RE.L - 0.05))
    r_nw = wr.p(0.28, Y_WING_ROOF, -(W_RE.L - 0.05))
    GR("ROOF", [r_sw, r_se, r_ne, r_nw], cmul(WHITE, 0.94), out=UP, axis=wr.u)
    for a, b in ((r_sw, r_se), (r_se, r_ne), (r_nw, r_sw)):
        n_in = unit(vcross(UP, vsub(b, a)))
        MT("GALV", [a, b, vadd(b, (0.0, Y_WING_PARA - Y_WING_ROOF, 0.0)), vadd(a, (0.0, Y_WING_PARA - Y_WING_ROOF, 0.0))], cmul(GALV, 0.86), out=n_in)

    # Helper to place a detailed 3D rooftop packaged HVAC unit + louvers + condenser fan shroud + ductwork
    def hvac_unit(cx, cz, y_deck, sx, sz, h=1.05):
        box("MM_MetalTrim", "DARKM", (cx, y_deck + 0.11, cz), (sx + 0.12, 0.22, sz + 0.12), CHARCOAL, skip="b")
        y = y_deck + 0.22
        box("MM_MetalTrim", "GALV", (cx, y + h * 0.5, cz), (sx, h, sz), GALV, skip="b")
        box("MM_MetalTrim", "GALV", (cx, y + h + 0.03, cz), (sx + 0.08, 0.06, sz + 0.08), cmul(GALV, 1.06))
        # Louvered intake panels on 2 sides
        MT("LOUVER", [(cx + sx * 0.5 + 0.01, y + 0.14, cz + sz * 0.38), (cx + sx * 0.5 + 0.01, y + 0.14, cz - sz * 0.38), (cx + sx * 0.5 + 0.01, y + h - 0.12, cz - sz * 0.38), (cx + sx * 0.5 + 0.01, y + h - 0.12, cz + sz * 0.38)], GALV, out=(1, 0, 0))
        MT("LOUVER", [(cx - sx * 0.38, y + 0.14, cz + sz * 0.5 + 0.01), (cx + sx * 0.38, y + 0.14, cz + sz * 0.5 + 0.01), (cx + sx * 0.38, y + h - 0.12, cz + sz * 0.5 + 0.01), (cx - sx * 0.38, y + h - 0.12, cz + sz * 0.5 + 0.01)], GALV, out=(0, 0, 1))
        # Top condenser fan shroud ring & hub
        r_fan = min(sx, sz) * 0.32
        cyl("MM_MetalTrim", "DARKM", (cx, y + h + 0.06, cz), (cx, y + h + 0.18, cz), r_fan, r_fan, 10, CHARCOAL)
        cyl("MM_MetalTrim", "ALU", (cx, y + h + 0.18, cz), (cx, y + h + 0.21, cz), r_fan * 0.28, r_fan * 0.28, 8, ALU_FRAME)

    # 2 main rooftop HVAC units + insulated galvanized supply duct runs + roof access hatch
    hvac_unit(-750.5, -1336.5, Y_ROOF, 2.15, 1.65, 1.12)
    hvac_unit(-761.8, -1337.2, Y_ROOF, 1.95, 1.55, 1.04)
    # Insulated ductwork runs connecting HVAC units to roof penetrations
    box("MM_MetalTrim", "GALV", (-754.2, Y_ROOF + 0.42, -1336.5), (5.2, 0.46, 0.52), GALV)
    for dx in (-752.2, -754.2, -756.2):
        box("MM_MetalTrim", "DARKM", (dx, Y_ROOF + 0.10, -1336.5), (0.14, 0.20, 0.62), CHARCOAL, skip="b")
    box("MM_MetalTrim", "GALV", (-756.6, Y_ROOF + 0.24, -1336.5), (0.68, 0.48, 0.68), cmul(GALV, 0.94), skip="b")
    box("MM_MetalTrim", "GALV", (-764.4, Y_ROOF + 0.38, -1337.2), (3.2, 0.42, 0.46), GALV)
    # Rear wing smaller HVAC condenser unit
    hvac_unit(-756.6, -1326.8, Y_WING_ROOF, 1.45, 1.15, 0.85)
    # Roof access hatch & skylights
    box("MM_MetalTrim", "GALV", (-746.2, Y_ROOF + 0.22, -1333.5), (1.25, 0.44, 1.25), cmul(GALV, 0.95), skip="b")
    box("MM_MetalTrim", "DARKM", (-746.2, Y_ROOF + 0.48, -1333.5), (1.36, 0.08, 1.36), CHARCOAL)
    # Raised skylight curb + frosted glass over the central record-store browsing floor
    for sx_c in (-752.0, -759.5):
        box("MM_MetalTrim", "DARKM", (sx_c, Y_ROOF + 0.16, -1341.2), (2.40, 0.32, 1.60), CHARCOAL, skip="b")
        GLASS([(sx_c - 1.15, Y_ROOF + 0.33, -1340.45), (sx_c + 1.15, Y_ROOF + 0.33, -1340.45), (sx_c + 1.15, Y_ROOF + 0.33, -1341.95), (sx_c - 1.15, Y_ROOF + 0.33, -1341.95)], UP)
    # Exhaust stacks & plumbing vent pipes with conical rain caps
    for vx, vz, r, h in (
        (-744.2, -1338.8, 0.16, 0.72),
        (-748.0, -1332.4, 0.11, 0.58),
        (-758.5, -1332.2, 0.14, 0.65),
        (-766.5, -1333.6, 0.10, 0.52),
        (-765.2, -1342.5, 0.12, 0.60),
    ):
        cyl("MM_MetalTrim", "GALV", (vx, Y_ROOF, vz), (vx, Y_ROOF + h, vz), r, r, 7, GALV)
        cyl("MM_MetalTrim", "GALV", (vx, Y_ROOF + h, vz), (vx, Y_ROOF + h + 0.14, vz), r * 1.65, r * 0.35, 7, GALV, cap0=True)


# ------------------------------------------------------------------------------------------------ visible warm 3D record store interior
def vinyl_bin(cx, cz, length=2.15, yaw=0.0):
    """Wooden record-store LP browsing bin: timber legs, angled flip-trough, colorful upright vinyl sleeves & genre dividers."""
    R = rot_y(yaw)
    q = lambda x, y, z: vadd((cx, F, cz), mat_mul_v(R, (x, y, z)))
    # Timber base frame & 4 legs
    for lx in (-length * 0.44, length * 0.44):
        for lz in (-0.34, 0.34):
            box("MM_WoodInterior", "WALNUT", q(lx, 0.36, lz), (0.07, 0.72, 0.07), WOOD_WALNUT, R=R, skip="bt")
    # Main wooden LP flip-box trough (double-sided back-to-back bins)
    box("MM_WoodInterior", "OAK", q(0.0, 0.82, 0.0), (length, 0.34, 0.84), WOOD_OAK, R=R)
    # Center divider & front/back slanted wooden rim rails
    box("MM_WoodInterior", "WALNUT", q(0.0, 1.04, 0.0), (length + 0.02, 0.16, 0.05), WOOD_WALNUT, R=R)
    # Packed upright colorful vinyl LP record stacks inside both sides of the bin!
    box("MM_WoodInterior", "LPBINS", q(0.0, 1.05, -0.21), (length - 0.10, 0.28, 0.34), WHITE, R=R, skip="b")
    box("MM_WoodInterior", "LPBINS", q(0.0, 1.05, 0.21), (length - 0.10, 0.28, 0.34), WHITE, R=R, skip="b")
    # Raised yellow/white genre divider tabs sticking up above the vinyl sleeves (ROCK / JAZZ / SOUL / PUNK / INDIE)
    for tx in linspace(-length * 0.36, length * 0.36, 4):
        box("MM_StuccoBlue", "TRIM", q(tx, 1.21, -0.21), (0.018, 0.08, 0.30), YELLOW_SIGN, R=R, skip="b")
        box("MM_StuccoBlue", "TRIM", q(tx, 1.21, 0.21), (0.018, 0.08, 0.30), CREAM_WALL, R=R, skip="b")


def wall_guitar(w, u, v, d_in, color_body):
    """Sculpted 3D electric/acoustic guitar mounted upright on an interior display wall."""
    # Lower & upper guitar body bouts (2 layered cylinders for unmistakable silhouette!)
    p_lo = w.p(u, v - 0.16, d_in)
    p_hi = w.p(u, v + 0.08, d_in)
    p_nk0 = w.p(u, v + 0.22, d_in + 0.01)
    p_nk1 = w.p(u, v + 0.72, d_in + 0.01)
    p_hd = w.p(u, v + 0.86, d_in + 0.01)
    cyl("MM_WoodInterior", "GUITAR", p_lo, vadd(p_lo, vmul(w.n, 0.065)), 0.19, 0.19, 10, color_body)
    cyl("MM_WoodInterior", "GUITAR", p_hi, vadd(p_hi, vmul(w.n, 0.065)), 0.145, 0.145, 10, color_body)
    # Pickguard / soundhole accent
    cyl("MM_StuccoBlue", "PAINT", vadd(p_lo, vmul(w.n, 0.068)), vadd(p_lo, vmul(w.n, 0.078)), 0.075, 0.075, 8, CREAM_WALL)
    # Maple neck + headstock
    beam("MM_WoodInterior", "OAK", p_nk0, p_nk1, 0.055, 0.035, WOOD_OAK, ends=True)
    beam("MM_WoodInterior", "WALNUT", p_nk1, p_hd, 0.085, 0.035, WOOD_WALNUT, ends=True)


def interior_pendant(x, z, y=F + 2.86):
    """Warm hanging record-store pendant lamp glowing at dusk."""
    cyl("MM_MetalTrim", "DARKM", (x, y + 0.16, z), (x, Y_CEIL1, z), 0.008, 0.008, 4, BLACK, cap=False)
    cyl("MM_MetalTrim", "DARKM", (x, y, z), (x, y + 0.16, z), 0.20, 0.05, 8, YELLOW_SIGN, cap=True)
    GLOW("warm", [(x + 0.17 * math.cos(-math.pi * i / 3.0), y + 0.008, z + 0.17 * math.sin(-math.pi * i / 3.0)) for i in range(6)], out=vmul(UP, -1.0))


def build_interior():
    """Visible warm-lit 3D record store interior behind Burnside & corner windows: LP bins, guitars, album walls & counter."""
    global OBJ
    OBJ = "MM_Interior"

    # Interior room shell (covers front 11.5 m depth behind E Burnside & SE 32nd windows)
    d_in = 11.2
    p_ne = W_N.p(0.35, 0.0, -0.35)
    p_nw = W_N.p(W_N.L - 0.35, 0.0, -0.35)
    p_sw = W_N.p(W_N.L - 0.35, 0.0, -d_in)
    p_se = W_N.p(0.35, 0.0, -d_in)

    # Warm oak hardwood floor & acoustic ceiling grid
    WI("OAK", [(p[0], F, p[2]) for p in (p_ne, p_nw, p_sw, p_se)], cmul(WOOD_OAK, 0.92), out=UP, axis=W_N.u)
    WI("CEIL", [(p[0], Y_CEIL1, p[2]) for p in (p_ne, p_nw, p_sw, p_se)], WHITE, out=vmul(UP, -1.0), axis=W_N.u)

    # Interior back wall (facing NORTH toward Burnside windows!) & side walls (facing INWARD into the room!)
    W_BACK = Wall((p_se[0], p_se[2]), (p_sw[0], p_sw[2]))   # u=West, n=North (-Z, into room!)
    W_BACK.q("MM_WoodInterior", "INTWALL", 0.0, W_BACK.L, F, Y_CEIL1, 0.0, CREAM_WALL)
    W_BACK.b("MM_WoodInterior", "WALNUT", 0.0, W_BACK.L, F + 1.05, F + 1.13, 0.0, 0.05, WOOD_WALNUT, ends=False)

    # West interior wall (facing EAST +X into room) & East interior wall south of corner window (facing WEST -X into room)
    W_IW = Wall((p_sw[0], p_sw[2]), (p_nw[0], p_nw[2]))
    W_IW.q("MM_WoodInterior", "INTWALL", 0.0, W_IW.L, F, Y_CEIL1, 0.0, cmul(CREAM_WALL, 0.95))
    W_IE = Wall((p_ne[0], p_ne[2]), (p_se[0], p_se[2]))
    W_IE.q("MM_WoodInterior", "INTWALL", 5.2, W_IE.L, F, Y_CEIL1, 0.0, cmul(CREAM_WALL, 0.95))

    # Feature interior display wall closer to the windows (d = -5.8 m) facing NORTH straight toward Burnside windows!
    p_fe = W_N.p(0.45, 0.0, -5.8)
    p_fw = W_N.p(W_N.L - 0.45, 0.0, -5.8)
    W_MID = Wall((p_fe[0], p_fe[2]), (p_fw[0], p_fw[2]))    # u=West, n=North (-Z, facing Burnside windows!)
    # Partial feature display partitions (east & west of center aisle) hung with guitars & framed LP sleeves!
    for seg_a, seg_b in ((1.0, 9.6), (18.6, 27.0)):
        W_MID.b("MM_WoodInterior", "INTWALL", seg_a, seg_b, F, F + 2.95, -0.18, 0.0, CREAM_WALL, back=True)
        W_MID.b("MM_WoodInterior", "WALNUT", seg_a, seg_b, F, F + 0.92, 0.0, 0.36, WOOD_OAK)
        # Wall-mounted LP album art gallery row above shelving
        SIGN("WALL_ALBUM", W_MID.r(seg_a + 0.4, seg_a + 3.8, F + 1.15, F + 2.55, 0.02))
        SIGN("WALL_ALBUM", W_MID.r(seg_b - 3.8, seg_b - 0.4, F + 1.15, F + 2.55, 0.02))
    # 8 sculpted 3D wall-hung guitars (electric sunburst, red, teal, golden yellow) visible through front & corner windows!
    guitar_colors = (RED_DOOR, YELLOW_SIGN, TEAL_ACCENT, BLUE_BODY, COPPER_WARM, RED_DOOR, YELLOW_TRIM, BLUE_LIGHT)
    g_spots = [
        (W_MID, 5.0, F + 1.78, 0.02),
        (W_MID, 6.1, F + 1.78, 0.02),
        (W_MID, 22.6, F + 1.78, 0.02),
        (W_MID, 23.7, F + 1.78, 0.02),
        (W_MID, 24.8, F + 1.78, 0.02),
        (W_IE, 6.0, F + 1.82, 0.02),
        (W_IE, 7.2, F + 1.82, 0.02),
        (W_IE, 8.4, F + 1.82, 0.02),
    ]
    for idx, (gw, gu, gv, gd) in enumerate(g_spots):
        wall_guitar(gw, gu, gv, gd, guitar_colors[idx % len(guitar_colors)])

    # 3 Long Rows of 3D Wooden Vinyl LP Browsing Bins visible right through the Burnside & 32nd windows!
    # Row 1 (West side, 2 parallel aisles of 3 bins each)
    for row_d in (-2.35, -4.15):
        for u_bin in (20.2, 23.6, 26.6):
            p = W_N.p(u_bin, 0.0, row_d)
            vinyl_bin(p[0], p[2], length=2.25, yaw=0.0)
    # Row 2 (East side near 32nd corner, 2 parallel aisles of 3 bins each)
    for row_d in (-2.35, -4.15):
        for u_bin in (2.5, 5.8, 9.0):
            p = W_N.p(u_bin, 0.0, row_d)
            vinyl_bin(p[0], p[2], length=2.20, yaw=0.0)
    # Row 3 (Center-back browsing bins behind the entrance)
    for u_bin in (12.0, 14.8, 17.5):
        p = W_N.p(u_bin, 0.0, -7.8)
        vinyl_bin(p[0], p[2], length=2.15, yaw=0.0)

    # Record-Store Checkout Counter straight in from the recessed Burnside entrance
    pc = W_N.p(14.05, 0.0, -4.45)
    box("MM_WoodInterior", "WALNUT", (pc[0], F + 0.50, pc[2]), (3.60, 1.00, 0.82), WOOD_WALNUT, skip="b")
    box("MM_WoodInterior", "OAK", (pc[0], F + 1.03, pc[2]), (3.72, 0.06, 0.92), WOOD_OAK)
    # Listening turntable + POS monitor on the checkout counter
    box("MM_MetalTrim", "DARKM", (pc[0] - 0.95, F + 1.11, pc[2]), (0.46, 0.10, 0.38), BLACK)
    cyl("MM_MetalTrim", "ALU", (pc[0] - 0.95, F + 1.16, pc[2]), (pc[0] - 0.95, F + 1.18, pc[2]), 0.15, 0.15, 10, ALU_FRAME)
    box("MM_MetalTrim", "DARKM", (pc[0] + 0.85, F + 1.24, pc[2]), (0.42, 0.32, 0.08), CHARCOAL)
    GLOW("cyan", [(pc[0] + 0.67, F + 1.11, pc[2] - 0.046), (pc[0] + 1.03, F + 1.11, pc[2] - 0.046), (pc[0] + 1.03, F + 1.37, pc[2] - 0.046), (pc[0] + 0.67, F + 1.37, pc[2] - 0.046)], out=(0, 0, -1))

    # Warm hanging record-store pendant lamps across the ceiling (glow warmly at dusk!)
    for ld in (-1.95, -4.65):
        for lu in linspace(2.4, 26.4, 6):
            p = W_N.p(lu, 0.0, ld)
            interior_pendant(p[0], p[2])


# ------------------------------------------------------------------------------------------------ DEM-draped sidewalks, bike racks & street life
def drape_quad(mat, band, pts_xz, lift, col=WHITE):
    pts = [(x, dem(x, z) + lift, z) for x, z in pts_xz]
    band_face(mat, band, pts, col, out=UP)


def curb_edge(line_xz, lift, col=CONC_WALK):
    """Vertical curb face draped on DEM down 0.55 m so curbs never float; line runs left-to-right as viewed from the street."""
    for (ax, az), (bx, bz) in zip(line_xz, line_xz[1:]):
        d = unit((bx - ax, 0.0, bz - az))
        out_n = (-d[2], 0.0, d[0])
        ya, yb = dem(ax, az) + lift, dem(bx, bz) + lift
        GR("CONC", [(ax, ya - 0.55, az), (bx, yb - 0.55, bz), (bx, yb, bz), (ax, ya, az)], cmul(col, 0.85), out=out_n)


def bike_rack(x, z, yaw=0.0):
    """Classic Portland black steel inverted-U sidewalk bike staple rack."""
    y = dem(x, z) + WALK_LIFT
    R = rot_y(yaw)
    q = lambda lx, ly, lz: vadd((x, y, z), mat_mul_v(R, (lx, ly, lz)))
    pts = [q(-0.38, -0.05, 0), q(-0.38, 0.68, 0), q(-0.24, 0.84, 0), q(0.24, 0.84, 0), q(0.38, 0.68, 0), q(0.38, -0.05, 0)]
    for a, b in zip(pts, pts[1:]):
        cyl("MM_MetalTrim", "DARKM", a, b, 0.026, 0.026, 6, BLACK, cap=False)
    # Foot mounting plates
    for sx in (-0.38, 0.38):
        box("MM_MetalTrim", "DARKM", q(sx, 0.01, 0), (0.12, 0.02, 0.12), BLACK, R=R, skip="b")
    mark("PROP", (x, y + 0.42, z), R, (0.82, 0.86, 0.14))


def aframe_board(x, z, yaw=0.0):
    """Sidewalk A-frame record-store chalkboard near the Burnside entrance."""
    y = dem(x, z) + WALK_LIFT
    R = rot_y(yaw)
    q = lambda lx, ly, lz: vadd((x, y, z), mat_mul_v(R, (lx, ly, lz)))
    # Two slanted wooden frames + AFRAME sign faces
    for sgn in (-1.0, 1.0):
        bl = q(-0.30, 0.02, sgn * 0.28)
        br = q(0.30, 0.02, sgn * 0.28)
        tr = q(0.30, 0.96, sgn * 0.04)
        tl = q(-0.30, 0.96, sgn * 0.04)
        pts = [bl, br, tr, tl] if sgn > 0 else [br, bl, tl, tr]
        SIGN("AFRAME", pts)
        # Side wooden rails
        beam("MM_WoodInterior", "WALNUT", bl, tl, 0.04, 0.04, WOOD_WALNUT, ends=True)
        beam("MM_WoodInterior", "WALNUT", br, tr, 0.04, 0.04, WOOD_WALNUT, ends=True)
    mark("PROP", (x, y + 0.48, z), R, (0.64, 0.98, 0.58))


def build_site():
    """DEM-draped E Burnside & SE 32nd sidewalks, rounded NE corner ADA ramps, rear asphalt pad, bike racks & street props."""
    global OBJ
    OBJ = "MM_Site"

    # 1) North E Burnside concrete sidewalk (split into 6 segments for exact DEM slope draping!)
    xs_n = linspace(X_MIN - 0.30, X_MAX, 7)
    for a, b in zip(xs_n, xs_n[1:]):
        drape_quad("MM_GroundRoof", "CONC", [(a, Z_MIN + 0.05), (b, Z_MIN + 0.05), (b, Z_CURB_N), (a, Z_CURB_N)], WALK_LIFT, CONC_WALK)
    curb_edge([(x, Z_CURB_N) for x in reversed(xs_n)], WALK_LIFT)

    # 2) East SE 32nd Ave concrete sidewalk (split into 4 segments for DEM draping)
    zs_e = linspace(Z_MIN, SE[1] + 2.80, 5)
    for a, b in zip(zs_e, zs_e[1:]):
        drape_quad("MM_GroundRoof", "CONC", [(X_MAX - 0.05, a), (X_CURB_E, a), (X_CURB_E, b), (X_MAX - 0.05, b)], WALK_LIFT, CONC_WALK)
    curb_edge([(X_CURB_E, z) for z in reversed(zs_e)], WALK_LIFT)

    # 3) Rounded NE corner sidewalk apron (E Burnside & SE 32nd) with yellow ADA tactile dome pads!
    cx_r, cz_r = X_MAX + 0.35, Z_MIN - 0.35
    rx, rz = X_CURB_E - cx_r, cz_r - Z_CURB_N
    arc = [(cx_r + rx * math.cos(t), cz_r - rz * math.sin(t)) for t in linspace(0.0, math.pi * 0.5, 9)]
    # Fill corner fan from NE building corner out to the rounded curb
    drape_quad("MM_GroundRoof", "CONC", [(X_MAX - 0.05, Z_MIN + 0.05), (X_MAX - 0.05, Z_CURB_N), (cx_r, Z_CURB_N), (cx_r, Z_MIN + 0.05)], WALK_LIFT, CONC_WALK)
    drape_quad("MM_GroundRoof", "CONC", [(X_MAX - 0.05, Z_MIN + 0.05), (X_CURB_E, Z_MIN + 0.05), (X_CURB_E, cz_r), (X_MAX - 0.05, cz_r)], WALK_LIFT, CONC_WALK)
    for a, b in zip(arc, arc[1:]):
        pts3 = [(cx_r, dem(cx_r, cz_r) + WALK_LIFT, cz_r), (a[0], dem(a[0], a[1]) + WALK_LIFT, a[1]), (b[0], dem(b[0], b[1]) + WALK_LIFT, b[1])]
        GR("CONC", pts3, CONC_WALK, out=UP)
    curb_edge(arc, WALK_LIFT)

    # Yellow ADA truncated-dome tactile pads on both NE corner curb ramps
    for px, pz, yaw in ((X_MAX + 1.85, Z_CURB_N + 0.65, 0.0), (X_CURB_E - 0.65, Z_MIN - 1.55, math.pi * 0.5)):
        R = rot_y(yaw)
        pad = [vadd((px, 0.0, pz), mat_mul_v(R, (lx, 0.0, lz))) for lx, lz in ((-0.62, 0.30), (0.62, 0.30), (0.62, -0.30), (-0.62, -0.30))]
        SB("PAINT", [(p[0], dem(p[0], p[2]) + WALK_LIFT + 0.015, p[2]) for p in pad], SAFETY_Y, out=UP)

    # 4) Rear south asphalt service apron / loading pad draped on DEM
    xs_s = linspace(X_MIN, X_CURB_E, 5)
    for a, b in zip(xs_s, xs_s[1:]):
        drape_quad("MM_GroundRoof", "ASPH", [(a, SE[1] - 0.2), (b, SE[1] - 0.2), (b, Z_LOT_S), (a, Z_LOT_S)], LOT_LIFT)

    # 5) 4 Portland Black Steel Sidewalk Bike Staple Racks (2 along Burnside, 2 along SE 32nd!)
    for bx, bz, byaw in (
        (-746.4, Z_CURB_N + 0.85, 0.0),
        (-747.8, Z_CURB_N + 0.85, 0.0),
        (-762.8, Z_CURB_N + 0.85, 0.0),
        (X_CURB_E - 0.90, -1341.8, math.pi * 0.5),
    ):
        bike_rack(bx, bz, byaw)

    # 6) Sidewalk A-frame chalkboard near the Burnside recessed entrance
    aframe_board(-751.4, Z_MIN - 1.35, yaw=0.18)

    # 7) 2 Street Music-Paper / Flyer Boxes along Burnside sidewalk
    for idx, (fx, col) in enumerate(((-766.4, RED_DOOR), (-765.8, YELLOW_SIGN))):
        fz = Z_CURB_N + 0.72
        fy = dem(fx, fz) + WALK_LIFT
        box("MM_StuccoBlue", "PAINT", (fx, fy + 0.72, fz), (0.44, 0.64, 0.40), col, skip="b")
        box("MM_MetalTrim", "DARKM", (fx, fy + 0.20, fz), (0.12, 0.40, 0.12), BLACK, skip="bt")
        SIGN("FLYER_BOX", [(fx + 0.17, fy + 0.58, fz - 0.206), (fx - 0.17, fy + 0.58, fz - 0.206), (fx - 0.17, fy + 0.98, fz - 0.206), (fx + 0.17, fy + 0.98, fz - 0.206)])
        mark("PROP", (fx, fy + 0.52, fz), None, (0.44, 1.05, 0.40))

    # 8) Portland green sidewalk trash receptacle + 2 corner safety bollards at NE Burnside/32nd
    tx, tz = X_CURB_E - 0.95, -1345.2
    ty = dem(tx, tz) + WALK_LIFT
    cyl("MM_MetalTrim", "DARKM", (tx, ty, tz), (tx, ty + 0.90, tz), 0.26, 0.29, 9, BLUE_DEEP, cap=False)
    cyl("MM_MetalTrim", "DARKM", (tx, ty + 0.90, tz), (tx, ty + 1.04, tz), 0.31, 0.20, 9, BLACK)
    mark("PROP", (tx, ty + 0.52, tz), None, (0.62, 1.04, 0.62))

    for bx, bz in ((X_CURB_E - 0.85, Z_CURB_N + 1.45), (X_MAX + 0.80, Z_CURB_N + 0.75)):
        by = dem(bx, bz) + WALK_LIFT
        cyl("MM_MetalTrim", "DARKM", (bx, by - 0.05, bz), (bx, by + 0.94, bz), 0.075, 0.075, 8, CHARCOAL)
        cyl("MM_StuccoBlue", "PAINT", (bx, by + 0.74, bz), (bx, by + 0.86, bz), 0.079, 0.079, 8, YELLOW_SIGN, cap=False)
        mark("BOLLARD", (bx, by, bz), None, (0.16, 0.96, 0.16))


# ------------------------------------------------------------------------------------------------ colliders (MusicMillennium_Markers)
def build_colliders():
    """Emit BOX_*, FLOOR_* markers matching PortlandV16HeroLandmarks collider contract."""
    # Main building perimeter solid wall colliders (leaving Burnside doorway open for recessed vestibule)
    wall_collider(W_N, 0.0, 11.65, SKIRT_Y, Y_PARAPET, -0.35, 0.18)
    wall_collider(W_N, 16.45, W_N.L, SKIRT_Y, Y_PARAPET, -0.35, 0.18)
    wall_collider(W_N, 11.65, 16.45, Y_HEAD1, Y_CROWN, -0.35, 0.18)
    wall_collider(W_N, 11.65, 16.45, SKIRT_Y, Y_HEAD1, -1.85, -1.55)       # recessed door plane
    wall_collider(W_E, 0.0, W_E.L, SKIRT_Y, Y_PARAPET, -0.35, 0.18)
    wall_collider(W_W, 0.0, W_W.L, SKIRT_Y, Y_PARAPET, -0.35, 0.10)
    wall_collider(W_SW, 0.0, W_SW.L, SKIRT_Y, Y_PARAPET, -0.35, 0.10)
    wall_collider(W_SE, 0.0, W_SE.L, SKIRT_Y, Y_PARAPET, -0.35, 0.10)
    # Rear south wing wall colliders
    wall_collider(W_RW, 0.0, W_RW.L, SKIRT_Y, Y_WING_PARA, -0.30, 0.10)
    wall_collider(W_RS, 0.0, W_RS.L, SKIRT_Y, Y_WING_PARA, -0.30, 0.10)
    wall_collider(W_RE, 0.0, W_RE.L, SKIRT_Y, Y_WING_PARA, -0.30, 0.10)

    # Interior floor, main roof deck, and rear-wing roof deck walkable FLOOR_* slabs
    mark("FLOOR", ((X_MIN + X_MAX) * 0.5, F - 0.15, (Z_MIN + SE[1]) * 0.5), None, (X_MAX - X_MIN - 0.4, 0.30, abs(SE[1] - Z_MIN) - 0.4))
    mark("FLOOR", ((X_MIN + X_MAX) * 0.5, Y_ROOF - 0.15, (Z_MIN + SE[1]) * 0.5), None, (X_MAX - X_MIN - 0.6, 0.30, abs(SE[1] - Z_MIN) - 0.6))
    mark("FLOOR", ((RW_SW[0] + RW_SE[0]) * 0.5, Y_WING_ROOF - 0.15, (S_WL[1] + RW_SW[1]) * 0.5), None, (abs(RW_SE[0] - RW_SW[0]) - 0.5, 0.30, abs(RW_SW[1] - S_WL[1]) - 0.4))

    # Sloped sidewalk & rear apron FLOOR_* slabs aligned to local DEM plane
    def dem_slab(x0, x1, z0, z1, lift):
        xm, zm = (x0 + x1) * 0.5, (z0 + z1) * 0.5
        h = lambda x, z: dem(x, z) + lift
        ex = (x1 - x0, h(x1, zm) - h(x0, zm), 0.0)
        ez = (0.0, h(xm, z1) - h(xm, z0), z1 - z0)
        up_n = unit(vcross(ez, ex))
        ax_x = unit(ex)
        ax_z = vcross(ax_x, up_n)
        pos = vsub((xm, h(xm, zm), zm), vmul(up_n, 0.15))
        mark("FLOOR", pos, mat_cols(ax_x, up_n, ax_z), (vlen(ex), 0.30, vlen(ez)))

    dem_slab(X_MIN, X_MAX, Z_CURB_N, Z_MIN, WALK_LIFT)
    dem_slab(X_MAX, X_CURB_E, Z_CURB_N, SE[1] + 2.8, WALK_LIFT)
    dem_slab(X_MIN, X_CURB_E, SE[1], Z_LOT_S, LOT_LIFT)


# ------------------------------------------------------------------------------------------------ degenerate/duplicate face filter
def clean_mesh_data(verts, faces, uvs, cols, smooth, mat_idxs):
    """Filter degenerate (v0==v1|v1==v2|v0==v2 or near-zero area) and duplicate faces BEFORE mesh.from_pydata()."""
    seen = set()
    cf, cs, cm = [], [], []
    dropped_deg = 0
    dropped_dup = 0
    nv = len(verts)
    for f, sm, mi in zip(faces, smooth, mat_idxs):
        if len(f) < 3 or any(i < 0 or i >= nv for i in f):
            dropped_deg += 1
            continue
        if len(set(f)) != len(f):
            dropped_deg += 1
            continue
        # Check triangle / quad areas so zero-area slivers never reach Blender 5.3
        if len(f) == 3:
            p0, p1, p2 = verts[f[0]], verts[f[1]], verts[f[2]]
            if vlen(vcross(vsub(p1, p0), vsub(p2, p0))) < 1e-7:
                dropped_deg += 1
                continue
        else:
            p0, p1, p2, p3 = verts[f[0]], verts[f[1]], verts[f[2]], verts[f[3]]
            a1 = vlen(vcross(vsub(p1, p0), vsub(p2, p0)))
            a2 = vlen(vcross(vsub(p2, p0), vsub(p3, p0)))
            if a1 < 1e-7 or a2 < 1e-7:
                if a1 >= 1e-7:
                    f = (f[0], f[1], f[2])
                elif a2 >= 1e-7:
                    f = (f[0], f[2], f[3])
                else:
                    dropped_deg += 1
                    continue
        key = tuple(sorted(f))
        if key in seen:
            dropped_dup += 1
            continue
        seen.add(key)
        cf.append(f)
        cs.append(sm)
        cm.append(mi)
    return verts, cf, uvs, cols, cs, cm, dropped_deg, dropped_dup


# ------------------------------------------------------------------------------------------------ pure-Python TrueType outline reader
class TTFont:
    """Self-contained TrueType glyf outline reader (zero PIL/FreeType dependency)."""
    def __init__(self, names, idx=0):
        roots = (
            "/System/Library/Fonts/Supplemental",
            "/System/Library/Fonts",
            "/usr/share/fonts/truetype/dejavu",
            "/usr/share/fonts/truetype/liberation",
            "C:/Windows/Fonts",
        )
        found = None
        for name in names:
            for r in roots:
                p = Path(r) / name
                if p.exists():
                    found = p
                    break
            if found is not None:
                break
        if found is None:
            raise FileNotFoundError(f"None of fonts {names} found on system")
        self.path = found
        b = self.b = found.read_bytes()
        o = 0
        if b[:4] == b"ttcf":
            n_f = struct.unpack(">I", b[8:12])[0]
            o = struct.unpack(f">{n_f}I", b[12:12 + 4 * n_f])[min(idx, n_f - 1)]
        ntab = struct.unpack(">H", b[o + 4:o + 6])[0]
        self.t = {
            b[o + 12 + 16 * i:o + 16 + 16 * i].decode("latin1"): struct.unpack(">I", b[o + 20 + 16 * i:o + 24 + 16 * i])[0]
            for i in range(ntab)
        }
        self.em = self.u("H", self.t["head"] + 18)
        self.long_loca = self.u("h", self.t["head"] + 50)
        self.nh = self.u("H", self.t["hhea"] + 34)
        c = self.t["cmap"]
        self.map = {}
        for i in range(self.u("H", c + 2)):
            q = c + self.u("I", c + 8 + 8 * i)
            if self.u("H", q) == 4:
                seg = self.u("H", q + 6) // 2
                arr = lambda k: struct.unpack(
                    f">{seg}H",
                    b[q + 14 + 2 * seg * k + (2 if k else 0):q + 14 + 2 * seg * (k + 1) + (2 if k else 0)],
                )
                for k, (e, st, dl, ro) in enumerate(zip(arr(0), arr(1), arr(2), arr(3))):
                    for ch in range(st, min(e, 0x2200) + 1):
                        g = (ch + dl) & 65535 if ro == 0 else self.u("H", q + 16 + 6 * seg + 2 * k + ro + 2 * (ch - st))
                        self.map.setdefault(ch, g if ro == 0 or g == 0 else (g + dl) & 65535)

    def u(self, fmt, off):
        return struct.unpack_from(">" + fmt, self.b, off)[0]

    def adv(self, g):
        return self.u("H", self.t["hmtx"] + 4 * min(g, self.nh - 1))

    def glyph(self, g):
        loca = self.t["loca"]
        if self.long_loca:
            a, b = self.u("I", loca + 4 * g), self.u("I", loca + 4 * g + 4)
        else:
            a, b = 2 * self.u("H", loca + 2 * g), 2 * self.u("H", loca + 2 * g + 2)
        if a == b:
            return []
        p = self.t["glyf"] + a
        n = self.u("h", p)
        p += 10
        out = []
        if n < 0:
            while True:
                fl, gi = self.u("H", p), self.u("H", p + 2)
                p += 4
                if fl & 1:
                    dx, dy = self.u("h", p), self.u("h", p + 2)
                    p += 4
                else:
                    dx, dy = self.u("b", p), self.u("b", p + 1)
                    p += 2
                m = [1.0, 0.0, 0.0, 1.0]
                if fl & 8:
                    m[0] = m[3] = self.u("h", p) / 16384.0
                    p += 2
                elif fl & 64:
                    m[0], m[3] = self.u("h", p) / 16384.0, self.u("h", p + 2) / 16384.0
                    p += 4
                elif fl & 128:
                    m = [self.u("h", p + 2 * k) / 16384.0 for k in range(4)]
                    p += 8
                out += [[(x * m[0] + y * m[2] + dx, x * m[1] + y * m[3] + dy, c) for x, y, c in k] for k in self.glyph(gi)]
                if not (fl & 32):
                    return out
        ends = [self.u("H", p + 2 * i) for i in range(n)]
        p += 2 * n
        p += 2 + self.u("H", p)
        fl = []
        while len(fl) <= ends[-1]:
            f = self.b[p]
            p += 1
            fl.append(f)
            if f & 8:
                fl += [f] * self.b[p]
                p += 1
        axes = []
        for sh, same in ((2, 16), (4, 32)):
            v, coords = 0, []
            for f in fl:
                if f & sh:
                    v += self.b[p] if (f & same) else -self.b[p]
                    p += 1
                elif not (f & same):
                    v += self.u("h", p)
                    p += 2
                coords.append(v)
            axes.append(coords)
        i = 0
        for e in ends:
            out.append([(axes[0][k], axes[1][k], fl[k] & 1) for k in range(i, e + 1)])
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
                pts = []
                j = 0
                while j < len(q) - 1:
                    ax, ay = q[j][0], q[j][1]
                    if q[j + 1][2]:
                        bx, by = q[j + 1][0], q[j + 1][1]
                        for s_i in range(6):
                            t = s_i / 6.0
                            pts.append((ax + (bx - ax) * t, ay + (by - ay) * t))
                        j += 1
                    else:
                        mx, my = q[j + 1][0], q[j + 1][1]
                        bx, by = q[j + 2][0], q[j + 2][1]
                        for s_i in range(8):
                            t = s_i / 8.0
                            u = 1.0 - t
                            pts.append((ax * u * u + 2.0 * mx * t * u + bx * t * t, ay * u * u + 2.0 * my * t * u + by * t * t))
                        j += 2
                out.append([(px / self.em + pen, py / self.em) for px, py in pts])
            pen += self.adv(g) / self.em + track
        return out


FONT_SPECS = {
    "impact": ["Impact.ttf", "Arial Black.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf"],
    "weird":  ["Chalkduster.ttf", "Herculanum.ttf", "Comic Sans MS Bold.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf"],
    "sans":   ["Arial Bold.ttf", "Trebuchet MS Bold.ttf", "DejaVuSans-Bold.ttf"],
    "round":  ["Arial Rounded Bold.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf"],
    "serif":  ["Georgia Bold.ttf", "DejaVuSerif-Bold.ttf"],
    "script": ["Brush Script.ttf", "Georgia Bold Italic.ttf", "DejaVuSerif-Bold.ttf"],
}
FONTS_CACHE = {}


def get_font(key):
    if key not in FONTS_CACHE:
        FONTS_CACHE[key] = TTFont(FONT_SPECS[key])
    return FONTS_CACHE[key]


# ------------------------------------------------------------------------------------------------ pure-NumPy 2048x2048 PBR texture engine
def write_png(path, arr):
    """Write float32 [0..1] RGB/RGBA NumPy array as PNG with Up-filter zlib compression (zero PIL)."""
    a = (np.clip(arr, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)
    h, w, c = a.shape
    raw = np.zeros((h, w * c + 1), np.uint8)
    raw[:, 1:] = a.reshape(h, -1)
    raw[1:, 1:] = (a[1:].astype(np.int16) - a[:-1].astype(np.int16)).astype(np.uint8).reshape(h - 1, -1)
    raw[1:, 0] = 2
    ch = lambda tag, data: struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    ihdr = struct.pack(">IIBBBBB", w, h, 8, {3: 2, 4: 6}[c], 0, 0, 0)
    Path(path).write_bytes(b"\x89PNG\r\n\x1a\n" + ch(b"IHDR", ihdr) + ch(b"IDAT", zlib.compress(raw.tobytes(), 6)) + ch(b"IEND", b""))


def np_noise(h, w, hm, wm, beta=1.0, lo=0.0, hi=1e9, seed=0):
    g = np.random.default_rng(seed)
    f = np.hypot(np.fft.fftfreq(h)[:, None] * h / hm, np.fft.rfftfreq(w)[None] * w / wm)
    amp = np.where((f >= max(lo, 1e-6)) & (f <= hi), 1.0 / np.maximum(f, 1e-3) ** beta, 0.0)
    a = np.fft.irfft2(amp * np.exp(2j * np.pi * g.random(f.shape)), (h, w))
    return np.clip((a - a.mean()) / (a.std() + 1e-12) * 0.18 + 0.5, 0.0, 1.0)


def np_blur(a, r):
    fy = np.fft.fftfreq(a.shape[0])[:, None]
    fx = np.fft.rfftfreq(a.shape[1])[None]
    return np.fft.irfft2(np.fft.rfft2(a) * np.exp(-2.0 * (math.pi * r) ** 2 * (fx * fx + fy * fy)), a.shape)


def normal_from(h, k):
    """Sobel tangent-space normal map (+Y up green channel)."""
    r = lambda dy, dx: np.roll(np.roll(h, dy, 0), dx, 1)
    dx = (r(-1, -1) + 2 * r(0, -1) + r(1, -1) - r(-1, 1) - 2 * r(0, 1) - r(1, 1)) / 8.0 * k
    dy = (r(-1, -1) + 2 * r(-1, 0) + r(-1, 1) - r(1, -1) - 2 * r(1, 0) - r(1, 1)) / 8.0 * k
    n = np.dstack([-dx, dy, np.ones_like(h)])
    return n / np.linalg.norm(n, axis=2, keepdims=True) * 0.5 + 0.5


def fill_polys(shape, polys, ss=2):
    H, W = shape
    m = np.zeros((H * ss, W * ss + 1), np.int32)
    for poly in polys:
        p = np.asarray(poly, np.float64) * ss
        if len(p) < 3:
            continue
        q = np.roll(p, -1, 0)
        for (x0, y0), (x1, y1) in zip(p, q):
            if y0 == y1:
                continue
            sgn = 1 if y1 > y0 else -1
            if sgn < 0:
                x0, y0, x1, y1 = x1, y1, x0, y0
            a = max(0, math.ceil(y0 - 0.5))
            b = min(H * ss, math.ceil(y1 - 0.5))
            if b > a:
                rows = np.arange(a, b)
                xs = np.clip(np.ceil(x0 + (rows + 0.5 - y0) * (x1 - x0) / (y1 - y0) - 0.5), 0, W * ss).astype(int)
                np.add.at(m, (rows, xs), sgn)
    return (np.cumsum(m, 1)[:, :-1] != 0).reshape(H, ss, W, ss).mean((1, 3))


def dilate_mask(m, r):
    out = m.copy()
    for k in range(16):
        t = math.pi * k / 8.0
        out = np.maximum(out, np.roll(np.roll(m, round(r * math.sin(t)), 0), round(r * math.cos(t)), 1))
    return out


class AtlasCanvas:
    """2048x2048 signage & mural canvas supporting crisp TrueType lettering, neon glow, vinyl discs & psychedelic art."""
    def __init__(self):
        self.a = np.full((TEX_SIZE, TEX_SIZE, 3), 0.14, np.float32)
        self.e = np.zeros((TEX_SIZE, TEX_SIZE, 3), np.float32)
        self.h = np.full((TEX_SIZE, TEX_SIZE), 0.5, np.float32)
        self.r = np.full((TEX_SIZE, TEX_SIZE), 0.55, np.float32)
        self.use("MAIN_SIGN")

    def use(self, reg):
        x, y, w, h = SIGN_REG[reg]
        sl = (slice(y, y + h), slice(x, x + w))
        self.A, self.M, self.H, self.R = self.a[sl], self.e[sl], self.h[sl], self.r[sl]
        self.w, self.ht = w, h
        return self

    def rect(self, x, y, w, h, col, em=0.0, z=None, rough=None):
        y0, y1 = max(0, int(y)), min(self.ht, int(y + h))
        x0, x1 = max(0, int(x)), min(self.w, int(x + w))
        if y1 <= y0 or x1 <= x0:
            return
        c = np.array(col, np.float32) / 255.0
        self.A[y0:y1, x0:x1] = c
        self.M[y0:y1, x0:x1] = c * em if np.isscalar(em) else np.array(em, np.float32) / 255.0
        if z is not None:
            self.H[y0:y1, x0:x1] = z
        if rough is not None:
            self.R[y0:y1, x0:x1] = rough

    def paint(self, m, col, em=0.0, h=None):
        c = np.array(col, np.float32) / 255.0
        mm = m[..., None]
        self.A[:] = self.A * (1.0 - mm) + c * mm
        ev = c * em if np.isscalar(em) else np.array(em, np.float32) / 255.0
        self.M[:] = self.M * (1.0 - mm) + ev * mm
        if h is not None:
            self.H[:] = self.H * (1.0 - m) + h * m

    def disc(self, cx, cy, rx, ry=None):
        ry = ry or rx
        yy, xx = np.mgrid[0:self.ht, 0:self.w] + 0.5
        d = np.hypot((xx - cx) / max(rx, 1e-3), (yy - cy) / max(ry, 1e-3))
        return np.clip((1.0 - d) * min(rx, ry) + 0.5, 0.0, 1.0)

    def line(self, x0, y0, x1, y1, w, col, em=0.0):
        a = int(max(0, min(x0, x1) - w - 1))
        b = int(max(0, min(y0, y1) - w - 1))
        c = int(min(self.w, max(x0, x1) + w + 2))
        d = int(min(self.ht, max(y0, y1) + w + 2))
        if c <= a or d <= b:
            return
        yy, xx = np.mgrid[b:d, a:c] + 0.5
        L2 = max((x1 - x0) ** 2 + (y1 - y0) ** 2, 1e-6)
        t = np.clip(((xx - x0) * (x1 - x0) + (yy - y0) * (y1 - y0)) / L2, 0.0, 1.0)
        m = np.clip(w * 0.5 + 0.5 - np.hypot(xx - x0 - t * (x1 - x0), yy - y0 - t * (y1 - y0)), 0.0, 1.0)[..., None]
        cv = np.array(col, np.float32) / 255.0
        self.A[b:d, a:c] = self.A[b:d, a:c] * (1.0 - m) + cv * m
        self.M[b:d, a:c] = self.M[b:d, a:c] * (1.0 - m) + cv * em * m

    def text_mask(self, fkey, body, x, y, w, h, track=0.0, fit=False):
        polys = get_font(fkey).outline(body, track)
        if not polys:
            return np.zeros((self.ht, self.w), np.float32)
        all_p = np.concatenate([np.asarray(p, np.float64) for p in polys])
        lo, hi = all_p.min(0), all_p.max(0)
        sz = np.maximum(hi - lo, 1e-5)
        if fit:
            sc = min(w / sz[0], h / sz[1])
            x += (w - sz[0] * sc) * 0.5
            y += (h - sz[1] * sc) * 0.5
            w, h = sz[0] * sc, sz[1] * sc
        mapped = []
        for p in polys:
            q = (np.asarray(p, np.float64) - lo) / sz
            mapped.append(np.c_[x + q[:, 0] * w, y + (1.0 - q[:, 1]) * h])
        return fill_polys((self.ht, self.w), mapped)

    def neon(self, mask, col, radius=3.5):
        b = np_blur(np.pad(mask, 20), radius)[20:-20, 20:-20]
        tube = np.clip(b * 1.4, 0.0, 1.0)
        halo = np.clip(np_blur(np.pad(tube, 20), 8.0)[20:-20, 20:-20], 0.0, 1.0)
        c = np.array(col, np.float32) / 255.0
        light = np.clip(halo[..., None] * c * 0.9 + tube[..., None] * (c * 0.55 + 0.45), 0.0, 1.0)
        self.M[:] = np.clip(self.M + light, 0.0, 1.0)
        self.A[:] = np.clip(self.A * (1.0 - tube[..., None]) + tube[..., None] * (c * 0.65 + 0.35) + halo[..., None] * c * 0.2, 0.0, 1.0)
        self.H[:] = np.maximum(self.H, 0.5 + 0.4 * tube)


def draw_vinyl(s, cx, cy, r, label_col=(242, 198, 44), em=0.45):
    yy, xx = np.mgrid[0:s.ht, 0:s.w] + 0.5
    dist = np.hypot(xx - cx, yy - cy)
    disc = s.disc(cx, cy, r)
    s.paint(disc, (22, 24, 28), em * 0.25, h=0.68)
    grooves = (np.sin(dist * 1.45) * 0.5 + 0.5) * (dist > r * 0.36) * (dist < r * 0.95)
    s.paint(grooves * 0.32 * disc, (92, 102, 120), em * 0.2)
    s.paint(s.disc(cx, cy, r * 0.35), label_col, em, h=0.74)
    s.paint(s.disc(cx, cy, r * 0.08), (18, 20, 24), 0.0, h=0.40)


def build_signage_textures():
    """Generate 2048x2048 MM_SignageArt Albedo, Normal, ORM & Emission maps."""
    s = AtlasCanvas()

    # 1) MAIN_SIGN: Bold MUSIC MILLENNIUM fascia signboard (navy-blue + golden-yellow + vinyl emblems!)
    s.use("MAIN_SIGN")
    W, H = s.w, s.ht
    yy, xx = np.mgrid[0:H, 0:W]
    grad = 0.88 + 0.14 * np.cos((xx / W - 0.5) * 2.2) * np.cos((yy / H - 0.5) * 1.8)
    s.A[:] = np.array([0.08, 0.16, 0.30], np.float32) * grad[..., None]
    s.M[:] = s.A * 0.45
    s.R[:] = 0.28
    # Golden-yellow double pinstripe border
    s.rect(14, 14, W - 28, 10, (245, 202, 48), 0.85, 0.72)
    s.rect(14, H - 24, W - 28, 10, (245, 202, 48), 0.85, 0.72)
    s.rect(14, 14, 10, H - 28, (245, 202, 48), 0.85, 0.72)
    s.rect(W - 24, 14, 10, H - 28, (245, 202, 48), 0.85, 0.72)
    # Flanking grooved vinyl record emblems
    draw_vinyl(s, 138, H * 0.50, 96, (236, 56, 48), 0.75)
    draw_vinyl(s, W - 138, H * 0.50, 96, (245, 202, 48), 0.75)
    # Bold headline MUSIC MILLENNIUM with dark drop-shadow & bright golden-yellow face
    mm_m = s.text_mask("impact", "MUSIC MILLENNIUM", 262, 46, W - 524, 178, track=0.025)
    s.paint(dilate_mask(mm_m, 7), (14, 18, 28), 0.05, h=0.55)
    s.paint(mm_m, (250, 208, 52), 0.95, h=0.88)
    # Red/white sub-ribbon: EST. 1969 • PORTLAND'S OLDEST RECORD STORE
    s.rect(280, 246, W - 560, 74, (198, 42, 40), 0.55, 0.65)
    sub_m = s.text_mask("sans", "EST. 1969  -  PORTLAND'S OLDEST RECORD STORE", 312, 260, W - 624, 46, track=0.03, fit=True)
    s.paint(sub_m, (255, 250, 236), 0.92, h=0.82)

    # 2) BLADE: NE corner projecting vertical MUSIC MILLENNIUM blade sign
    s.use("BLADE")
    W, H = s.w, s.ht
    s.rect(0, 0, W, H, (22, 46, 86), 0.35, 0.5, 0.28)
    s.rect(18, 18, W - 36, H - 36, (18, 36, 70), 0.32)
    draw_vinyl(s, W * 0.5, 162, 118, (244, 198, 44), 0.85)
    m1 = s.text_mask("impact", "MUSIC", 38, 304, W - 76, 128, track=0.03)
    s.paint(dilate_mask(m1, 5), (12, 14, 22), 0.05)
    s.paint(m1, (252, 210, 54), 0.96, h=0.86)
    m2 = s.text_mask("impact", "MILLENNIUM", 30, 444, W - 60, 92, track=0.01)
    s.paint(dilate_mask(m2, 4), (12, 14, 22), 0.05)
    s.paint(m2, (255, 250, 240), 0.95, h=0.84)
    s.rect(42, 558, W - 84, 66, (206, 44, 42), 0.72)
    m3 = s.text_mask("sans", "VINYL  -  CDs", 64, 570, W - 128, 42, fit=True)
    s.paint(m3, (255, 246, 222), 0.95)
    m4 = s.text_mask("sans", "3158 E BURNSIDE", 56, 646, W - 112, 40, fit=True)
    s.paint(m4, (246, 206, 66), 0.85)

    # 3) MURAL: SE 32nd Ave KEEP PORTLAND WEIRD + Psychedelic Beatles-inspired music mural!
    s.use("MURAL")
    W, H = s.w, s.ht
    yy, xx = np.mgrid[0:H, 0:W]
    # Psychedelic swirling rainbow sunburst background (tribute to PSAA 2013 Music Millennium mural)
    cx, cy = W * 0.50, H * 0.56
    ang = np.arctan2(yy - cy, xx - cx)
    rad = np.hypot(xx - cx, yy - cy)
    rays = np.sin(ang * 14.0 + rad * 0.014) * 0.5 + 0.5
    waves = np.sin(xx * 0.012 + np.sin(yy * 0.02) * 2.0) * 0.5 + 0.5
    # Vivid teal, cobalt blue, golden yellow, magenta, coral psychedelic bands
    r_c = 0.18 + 0.68 * rays * (0.55 + 0.45 * waves) + 0.14 * np.cos(rad * 0.02)
    g_c = 0.34 + 0.46 * (1.0 - rays) * 0.7 + 0.24 * np.sin(ang * 7.0 + 1.0)
    b_c = 0.52 + 0.42 * np.cos(ang * 5.0 - rad * 0.01)
    s.A[:] = np.clip(np.dstack([r_c, g_c, b_c]), 0.06, 0.96)
    # Swirling psychedelic hills & floating vinyl records + musical notes
    hill1 = yy > (H * 0.74 + 34.0 * np.sin(xx / W * 10.5))
    hill2 = yy > (H * 0.85 + 22.0 * np.cos(xx / W * 15.0 + 1.2))
    s.paint(hill1.astype(np.float32), (32, 92, 148), 0.12)
    s.paint(hill2.astype(np.float32), (242, 186, 42), 0.15)
    for vx, vy, vr, lc in (
        (170, 175, 110, (242, 198, 44)),
        (W - 175, 175, 110, (226, 56, 78)),
        (250, 415, 76, (62, 206, 178)),
        (W - 245, 410, 82, (246, 142, 48)),
    ):
        draw_vinyl(s, vx, vy, vr, lc, 0.30)
    # Stylized musical eighth-notes & whimsical rainbow arcs
    for nx, ny, nc in ((420, 120, (255, 232, 84)), (1110, 125, (255, 116, 180)), (480, 430, (96, 232, 255)), (1050, 430, (124, 242, 134))):
        s.paint(s.disc(nx, ny + 48, 22, 16), nc, 0.35)
        s.line(nx + 18, ny + 44, nx + 18, ny - 28, 10, nc, 0.35)
        s.line(nx + 18, ny - 28, nx + 54, ny - 14, 12, nc, 0.35)
    # Bold banner ribbon & iconic KEEP PORTLAND WEIRD lettering!
    s.rect(290, 88, W - 580, 344, (22, 34, 62), 0.25)
    s.rect(306, 104, W - 612, 312, (244, 200, 46), 0.30)
    s.rect(322, 120, W - 644, 280, (28, 56, 106), 0.28)
    k1 = s.text_mask("weird", "KEEP PORTLAND", 356, 136, W - 712, 116, track=0.02, fit=True)
    k2 = s.text_mask("weird", "WEIRD", 430, 260, W - 860, 124, track=0.05, fit=True)
    s.paint(dilate_mask(k1, 6), (14, 16, 24), 0.05)
    s.paint(k1, (255, 244, 198), 0.65, h=0.82)
    s.paint(dilate_mask(k2, 7), (14, 16, 24), 0.05)
    s.paint(k2, (255, 206, 46), 0.72, h=0.86)
    m_sub = s.text_mask("sans", "MUSIC MILLENNIUM  -  3158 E BURNSIDE  -  EST. 1969", 360, 460, W - 720, 48, fit=True)
    s.paint(dilate_mask(m_sub, 4), (16, 20, 32), 0.05)
    s.paint(m_sub, (255, 250, 236), 0.55)
    # Subtle stucco grain over painted mural
    st_g = np_noise(H, W, 3.5, 9.2, 0.8, 12, seed=91)
    s.A[:] = np.clip(s.A * (0.90 + 0.20 * st_g)[..., None], 0.02, 1.0)
    s.H[:] = 0.45 + 0.25 * st_g
    s.R[:] = 0.74

    # 4) VALANCE: Awning valance crisp lettering
    s.use("VALANCE")
    s.rect(0, 0, s.w, s.ht, (24, 52, 92), 0.0, 0.5, 0.86)
    vm = s.text_mask("impact", "MUSIC MILLENNIUM  -  NEW & USED VINYL  -  EST. 1969", 80, 24, s.w - 160, 80, track=0.03, fit=True)
    s.paint(vm, (248, 208, 56), 0.12)

    # 5) OPEN_NEON: Bright glowing OPEN / VINYL neon sign
    s.use("OPEN_NEON")
    s.rect(0, 0, s.w, s.ht, (14, 16, 22), 0.0, 0.5, 0.25)
    s.neon(s.text_mask("round", "OPEN", 56, 28, 400, 124), (255, 52, 46), 4.2)
    s.neon(s.text_mask("round", "VINYL  -  CDs", 64, 174, 384, 52), (82, 214, 255), 2.5)

    # 6) ADDR_3158: Backlit doorway transom plaque
    s.use("ADDR_3158")
    s.rect(0, 0, s.w, s.ht, (244, 236, 212), 0.78, 0.5, 0.22)
    s.rect(10, 10, s.w - 20, s.ht - 20, (24, 48, 86), 0.35)
    s.paint(s.text_mask("impact", "3158", 34, 20, 210, 118), (250, 208, 54), 0.92)
    s.paint(s.text_mask("sans", "E BURNSIDE", 258, 36, 224, 46), (255, 250, 238), 0.85)
    s.paint(s.text_mask("sans", "EST. 1969", 268, 92, 200, 38), (242, 186, 54), 0.85)

    # 7) ALBUM_ROW1 & ALBUM_ROW2: 8 vibrant colorful record-store vinyl album covers!
    album_specs = [
        ("ALBUM_ROW1", [
            ((232, 68, 54), (248, 208, 54), "PDX ROCK", "VINYL LP"),
            ((34, 132, 168), (244, 236, 214), "BLUE NOTE", "JAZZ VOL.4"),
            ((244, 184, 42), (34, 40, 62), "SUNSHINE", "PSYCH 69"),
            ((146, 52, 164), (88, 234, 214), "INDIE WAVE", "BURNSIDE"),
        ]),
        ("ALBUM_ROW2", [
            ((38, 146, 92), (248, 212, 66), "FOLK ROOTS", "NORTHWEST"),
            ((216, 48, 118), (252, 240, 224), "PUNK LIVE", "PORTLAND"),
            ((46, 62, 138), (250, 166, 48), "SOUL FUNK", "45 RPM"),
            ((218, 94, 42), (28, 32, 44), "ANALOG", "STEREO LP"),
        ]),
    ]
    for reg, items in album_specs:
        s.use(reg)
        for idx, (bg, fg, t1, t2) in enumerate(items):
            ox = idx * 256
            s.rect(ox, 0, 256, 256, bg, 0.32)
            s.rect(ox + 8, 8, 240, 240, bg, 0.32)
            # Bold graphic art circle / stripes on cover
            s.paint(s.disc(ox + 128, 138, 76), fg, 0.42)
            s.paint(s.disc(ox + 128, 138, 42), bg, 0.25)
            s.paint(s.disc(ox + 128, 138, 16), (24, 24, 28), 0.1)
            s.paint(s.text_mask("impact", t1, ox + 18, 16, 220, 44, fit=True), fg, 0.55)
            s.paint(s.text_mask("sans", t2, ox + 28, 206, 200, 32, fit=True), (252, 250, 242), 0.50)

    # 8) 4 Concert / Gig Posters for recessed entrance vestibule & windows
    posters = [
        ("POSTER1", (28, 46, 86), (248, 206, 52), "LIVE", "IN-STORE", "THIS FRIDAY 6PM"),
        ("POSTER2", (196, 44, 46), (254, 246, 224), "RECORD", "STORE DAY", "LIMITED VINYL"),
        ("POSTER3", (36, 118, 124), (248, 202, 62), "JAZZ", "UPSTAIRS", "10,000+ LPs"),
        ("POSTER4", (242, 194, 44), (26, 42, 78), "KEEP", "PORTLAND", "WEIRD  EST. 69"),
    ]
    for reg, bg, fg, l1, l2, l3 in posters:
        s.use(reg)
        s.rect(0, 0, s.w, s.ht, bg, 0.30)
        s.rect(12, 12, s.w - 24, s.ht - 24, bg, 0.30)
        s.paint(s.disc(s.w * 0.5, 228, 76), fg, 0.35)
        draw_vinyl(s, s.w * 0.5, 228, 56, bg, 0.35)
        s.paint(s.text_mask("impact", l1, 20, 24, s.w - 40, 62, fit=True), fg, 0.55)
        s.paint(s.text_mask("impact", l2, 20, 92, s.w - 40, 56, fit=True), (254, 250, 238) if bg[0] < 180 else (196, 40, 38), 0.55)
        s.rect(14, 322, s.w - 28, 46, fg, 0.40)
        s.paint(s.text_mask("sans", l3, 22, 330, s.w - 44, 30, fit=True), bg, 0.35)

    # 9) KPW_WINDOW banner
    s.use("KPW_WINDOW")
    s.rect(0, 0, s.w, s.ht, (24, 52, 98), 0.42)
    s.rect(14, 14, s.w - 28, s.ht - 28, (246, 202, 46), 0.55)
    s.rect(24, 24, s.w - 48, s.ht - 48, (22, 44, 84), 0.42)
    s.paint(s.text_mask("weird", "KEEP PORTLAND", 40, 44, s.w - 80, 76, fit=True), (255, 248, 224), 0.85)
    s.paint(s.text_mask("weird", "WEIRD", 86, 130, s.w - 172, 86, fit=True), (252, 208, 52), 0.90)

    # 10) CREST_1969 parapet pediment plaque
    s.use("CREST_1969")
    s.rect(0, 0, s.w, s.ht, (26, 54, 96), 0.20)
    s.rect(12, 12, s.w - 24, s.ht - 24, (242, 196, 44), 0.28)
    s.rect(22, 22, s.w - 44, s.ht - 44, (26, 54, 96), 0.20)
    draw_vinyl(s, 108, 128, 72, (242, 198, 44), 0.35)
    s.paint(s.text_mask("impact", "EST. 1969", 196, 44, 280, 96, fit=True), (250, 210, 56), 0.65)
    s.paint(s.text_mask("sans", "3158 E BURNSIDE", 196, 152, 280, 48, fit=True), (250, 248, 240), 0.55)

    # 11) AFRAME sidewalk chalkboard
    s.use("AFRAME")
    s.rect(0, 0, s.w, s.ht, (30, 34, 38), 0.0, 0.5, 0.85)
    s.rect(14, 14, s.w - 28, 66, (244, 198, 46), 0.0)
    s.paint(s.text_mask("impact", "MUSIC MILLENNIUM", 24, 24, s.w - 48, 46, fit=True), (24, 36, 68), 0.0)
    s.paint(s.text_mask("weird", "LIVE IN-STORE", 42, 108, s.w - 84, 62, fit=True), (250, 244, 222), 0.0)
    s.paint(s.text_mask("weird", "NEW VINYL", 64, 192, s.w - 128, 58, fit=True), (112, 226, 250), 0.0)
    s.paint(s.text_mask("weird", "WE BUY RECORDS!", 36, 276, s.w - 72, 54, fit=True), (248, 208, 72), 0.0)

    # 12) FLYER_BOX, VINYL_DISC, WALL_ALBUM
    s.use("FLYER_BOX")
    s.rect(0, 0, 256, 256, (238, 234, 222), 0.0)
    s.rect(0, 0, 256, 56, (28, 58, 108), 0.0)
    s.paint(s.text_mask("impact", "PDX MUSIC", 20, 10, 216, 36, fit=True), (250, 210, 56), 0.0)
    draw_vinyl(s, 128, 152, 68, (206, 48, 46), 0.0)

    s.use("VINYL_DISC")
    s.rect(0, 0, 256, 256, (24, 26, 30), 0.0)
    draw_vinyl(s, 128, 128, 118, (244, 198, 46), 0.25)

    s.use("WALL_ALBUM")
    s.rect(0, 0, s.w, s.ht, (218, 208, 186), 0.32)
    g = np.random.default_rng(1969)
    pal = [(216, 54, 48), (42, 118, 168), (244, 196, 46), (144, 58, 156), (52, 156, 106), (236, 122, 46), (38, 46, 78), (222, 68, 126)]
    for row in range(2):
        for col_i in range(4):
            ox, oy = 12 + col_i * 124, 12 + row * 122
            c1 = pal[(row * 4 + col_i) % len(pal)]
            c2 = pal[(row * 4 + col_i + 3) % len(pal)]
            s.rect(ox, oy, 108, 108, (28, 26, 24), 0.15)
            s.rect(ox + 5, oy + 5, 98, 98, c1, 0.42)
            s.paint(s.disc(ox + 54, oy + 54, 30), c2, 0.48)
            s.rect(ox + 10, oy + 10, 88, 16, (248, 246, 236), 0.45)

    # 13) Glowing swatches strip along y = 1960..2024
    for _, (idx, col, em) in SWATCHES.items():
        sl = (slice(SWATCH_Y, SWATCH_Y + 64), slice(idx * 64, idx * 64 + 64))
        cv = np.array(col, np.float32) / 255.0
        s.a[sl] = cv
        s.e[sl] = cv * em
        s.r[sl] = 0.35

    orm = np.dstack([np.ones((TEX_SIZE, TEX_SIZE), np.float32), np.clip(s.r, 0.08, 0.98), np.zeros((TEX_SIZE, TEX_SIZE), np.float32)])
    return s.a, normal_from(s.h, 2.2), orm, s.e


def running_bond(h, w, rows, cols, jx=4, jy=3, seed=7):
    g = np.random.default_rng(seed)
    y, x = np.mgrid[0:h, 0:w] + 0.5
    r = (y / h * rows).astype(int)
    xs = (x / w * cols + (r % 2) * 0.5) % cols
    c = xs.astype(int)
    ex = np.minimum(xs - c, c + 1 - xs) * w / cols
    fy = y / h * rows - r
    ey = np.minimum(fy, 1.0 - fy) * h / rows
    j = np.clip(1.0 - np.minimum(ex - jx * 0.5, ey - jy * 0.5), 0.0, 1.0)
    return j, g.random((rows, cols))[r, c], np.minimum(ex, ey)


def build_trim_sheet(mat_name):
    """Build 2048x2048 Albedo, Normal, ORM (+ optional warm interior Emission) for one trim sheet."""
    al = np.zeros((TEX_SIZE, TEX_SIZE, 3), np.float32)
    nr = np.zeros((TEX_SIZE, TEX_SIZE, 3), np.float32)
    om = np.ones((TEX_SIZE, TEX_SIZE, 3), np.float32)
    em = np.zeros((TEX_SIZE, TEX_SIZE, 3), np.float32)
    has_em = (mat_name == "MM_WoodInterior")

    for bk, (h, hm, wm, _) in BAND_SHEETS[mat_name].items():
        r = slice(*SHEET_ROWS[mat_name][bk])
        w = TEX_SIZE
        seed = sum(ord(ch) for ch in (mat_name + bk))
        fine = np_noise(h, w, hm, wm, 0.35, 25, seed=seed + 1)
        mid = np_noise(h, w, hm, wm, 1.2, 0.5, seed=seed + 2)
        y, x = np.mgrid[0:h, 0:w]
        one = np.ones((h, w), np.float32)
        met = 0.0
        n_strength = 2.0
        e_scale = None

        if mat_name == "MM_StuccoBlue":
            if bk == "STUCCO":
                streak = np.clip((np_noise(h, w, hm * 0.4, wm * 3.0, 1.2, 0.4, 5.0, seed=seed + 4) - 0.52) * 2.2, 0.0, 1.0)
                a = np.full((h, w, 3), 0.94, np.float32) * (0.86 + 0.22 * fine + 0.10 * (mid - 0.5) - 0.08 * streak)[..., None]
                hg, ro, n_strength = 0.55 * fine + 0.35 * mid, 0.84 + 0.08 * fine, 2.4
            elif bk == "RIBBED":
                rib = np.clip(1.0 - np.abs(((x / w * 48.0) % 1.0) - 0.5) * 18.0, 0.0, 1.0)
                a = np.full((h, w, 3), 0.92, np.float32) * (0.94 + 0.10 * mid - 0.36 * rib)[..., None]
                hg, ro, n_strength = 0.65 - 0.55 * rib + 0.12 * fine, 0.68 + 0.12 * rib, 2.8
            elif bk == "CANVAS":
                wv = 0.5 + 0.25 * np.sin(x * math.pi * 0.5) + 0.25 * np.sin(y * math.pi * 0.5)
                a = np.full((h, w, 3), 0.92, np.float32) * (0.82 + 0.24 * wv + 0.12 * (mid - 0.5))[..., None]
                hg, ro, n_strength = wv, 0.90 * one, 1.8
            else:
                a = np.full((h, w, 3), 0.96, np.float32) * (0.93 + 0.10 * mid + 0.05 * (fine - 0.5))[..., None]
                hg, ro, n_strength = 0.5 + 0.2 * fine, 0.54 + 0.10 * mid, 1.0

        elif mat_name == "MM_BrickMasonry":
            if bk == "BRICK":
                j, r1, e = running_bond(h, w, 20, 14, 5, 3.5, seed=seed)
                base = np.dstack([0.86 + 0.14 * r1, 0.78 + 0.18 * r1, 0.74 + 0.18 * r1]) * (0.86 + 0.24 * fine + 0.14 * (mid - 0.5))[..., None]
                mortar = np.array([0.52, 0.49, 0.45], np.float32) * (0.88 + 0.24 * fine)[..., None]
                a = base * (1.0 - j[..., None]) + mortar * j[..., None]
                hg, ro, n_strength = np.clip(e / 4.0, 0.0, 1.0) * 0.75 + 0.20 * fine, 0.84 + 0.10 * j, 2.8
            elif bk == "SOLDIER":
                xs = (x / w * 48.0) % 1.0
                j = np.clip(1.0 - np.minimum(xs, 1.0 - xs) * 26.0, 0.0, 1.0)
                a = np.full((h, w, 3), 0.88, np.float32) * (0.88 + 0.18 * mid)[..., None] * (1.0 - 0.35 * j[..., None])
                hg, ro, n_strength = 0.7 - 0.55 * j + 0.15 * fine, 0.82 + 0.10 * j, 2.4
            else:
                seam = np.clip(1.0 - np.minimum(x % (w / 4), w / 4 - x % (w / 4)) * 0.4, 0.0, 1.0)
                a = np.full((h, w, 3), 0.82, np.float32) * (0.88 + 0.18 * (mid - 0.5) + 0.16 * (fine - 0.5) - 0.25 * seam)[..., None]
                hg, ro, n_strength = 0.45 * fine + 0.35 * mid - 0.5 * seam, 0.88 * one, 2.0

        elif mat_name == "MM_WoodInterior":
            if bk in ("OAK", "WALNUT"):
                gr = np_noise(h, w, hm * 12.0, wm * 0.7, 1.0, 0.5, seed=seed + 9)
                plank = np.clip(1.0 - np.minimum(y % 48, 48 - y % 48) * 0.5, 0.0, 1.0)
                a = np.full((h, w, 3), 0.92, np.float32) * (0.72 + 0.42 * gr - 0.26 * plank)[..., None]
                hg, ro, n_strength = gr - 0.4 * plank, (0.58 if bk == "OAK" else 0.46) * one, 1.8
                e_scale = (0.34, 0.26, 0.16)
            elif bk == "LPBINS":
                # Colorful vertical vinyl record album spines & sleeves packed tightly in wooden bins!
                g_lp = np.random.default_rng(3158)
                n_sl = 64
                cols_lp = g_lp.uniform(0.18, 0.96, (n_sl, 3))
                # Make some records bold red, yellow, teal, cream, navy
                pal_lp = np.array([[0.88, 0.22, 0.18], [0.96, 0.78, 0.18], [0.16, 0.58, 0.76], [0.94, 0.92, 0.86], [0.14, 0.24, 0.48], [0.76, 0.28, 0.68]], np.float32)
                for idx_l in range(0, n_sl, 2):
                    cols_lp[idx_l] = pal_lp[(idx_l // 2) % len(pal_lp)]
                ci = np.minimum((x * n_sl // w).astype(int), n_sl - 1)
                fx = (x * n_sl / w) % 1.0
                gap = np.clip(1.0 - np.minimum(fx, 1.0 - fx) * 18.0, 0.0, 1.0)
                a = cols_lp[ci] * (1.0 - 0.65 * gap)[..., None] * (0.85 + 0.22 * (1.0 - y / h))[..., None]
                hg, ro, n_strength = 0.7 - 0.6 * gap, 0.42 * one, 2.2
                e_scale = (0.48, 0.40, 0.28)
            elif bk == "CEIL":
                ex = np.minimum((x / w * 16) % 1, 1 - (x / w * 16) % 1) * w / 16
                ey = np.minimum((y / h * 4) % 1, 1 - (y / h * 4) % 1) * h / 4
                gr = np.minimum(ex, ey) < 2.2
                a = np.full((h, w, 3), 0.90, np.float32) * (0.92 + 0.14 * fine)[..., None]
                a[gr] = (0.68, 0.66, 0.62)
                hg, ro, n_strength = 0.5 + 0.2 * fine - 0.4 * gr, 0.88 * one, 1.2
                e_scale = (0.56, 0.46, 0.32)
            elif bk == "GUITAR":
                sun = 0.70 + 0.30 * np.cos((x / w - 0.5) * 4.0)
                a = np.full((h, w, 3), 0.94, np.float32) * sun[..., None]
                hg, ro, n_strength = 0.5 + 0.1 * fine, 0.24 * one, 0.8
                e_scale = (0.42, 0.34, 0.22)
            else:
                a = np.full((h, w, 3), 0.94, np.float32) * (0.92 + 0.12 * mid)[..., None]
                hg, ro, n_strength = 0.5 + 0.15 * fine, 0.78 * one, 0.8
                e_scale = (0.42, 0.34, 0.24)

        elif mat_name == "MM_MetalTrim":
            if bk == "LOUVER":
                lv = (y % 18) / 18.0
                a = np.where(lv < 0.62, 0.48 + 0.36 * lv, 0.12)[..., None] * np.ones((1, 1, 3), np.float32)
                hg, ro, met, n_strength = np.where(lv < 0.62, lv, 0.0), 0.42 * one, 0.72, 3.2
            elif bk == "GALV":
                sp = np_noise(h, w, hm * 2.0, wm * 2.0, 0.4, 8, seed=seed + 5)
                a = np.full((h, w, 3), 0.92, np.float32) * (0.86 + 0.22 * sp)[..., None]
                hg, ro, met, n_strength = 0.5 + 0.25 * sp, 0.36 + 0.16 * sp, 0.78, 1.4
            else:
                br = np_noise(h, w, hm * 16.0, wm * 0.4, 0.8, 1.0, seed=seed + 3)
                a = np.full((h, w, 3), 0.94, np.float32) * (0.90 + 0.14 * br)[..., None]
                hg, ro, met, n_strength = 0.5 + 0.15 * br, 0.28 + 0.14 * mid, 0.80, 1.0

        else:  # MM_GroundRoof
            if bk == "CONC":
                gx = np.clip(1.0 - (np.minimum(x % (w / 4), w / 4 - x % (w / 4)) - 2.0) * 0.5, 0.0, 1.0)
                gy = np.clip(1.0 - (np.minimum(y % (h / 2), h / 2 - y % (h / 2)) - 1.5) * 0.5, 0.0, 1.0)
                jt = np.maximum(gx, gy)
                v = (0.68 + 0.10 * (mid - 0.5) + 0.14 * (fine - 0.5)) * (1.0 - 0.42 * jt)
                a = np.dstack([v, v * 0.99, v * 0.96])
                hg, ro, n_strength = 0.4 * fine + 0.3 * mid - 0.85 * jt, 0.88 - 0.06 * mid, 2.2
            elif bk == "ASPH":
                v = 0.28 + 0.18 * (fine - 0.5) + 0.08 * (mid - 0.5)
                a = np.dstack([v, v * 1.01, v * 1.03])
                hg, ro, n_strength = 0.65 * fine + 0.25 * mid, 0.90 * one, 2.4
            else:  # ROOF torch-down / gravel membrane
                lap = np.clip(1.0 - np.abs((x % (w / 8)) - w / 16) * 0.5, 0.0, 1.0)
                v = 0.66 - 0.22 * np.clip((mid - 0.45) * 2.2, 0.0, 1.0) - 0.08 * lap + 0.08 * (fine - 0.5)
                a = np.dstack([v, v * 0.995, v * 0.985])
                hg, ro, met, n_strength = 0.4 * fine + 0.35 * lap, 0.68 + 0.20 * mid, 0.10, 1.8

        al[r] = np.clip(a, 0.005, 1.0)
        nr[r] = normal_from(hg, n_strength)
        om[r, :, 1] = np.clip(ro, 0.06, 0.98)
        om[r, :, 2] = met
        if has_em and e_scale is not None:
            em[r] = np.clip(al[r] * np.array(e_scale, np.float32) * 1.4, 0.0, 1.0)

    return (al, nr, om, em) if has_em else (al, nr, om)


def build_all_textures():
    if np is None:
        raise RuntimeError("NumPy is required to generate 2048px textures")
    tex = {}
    for mname in BAND_SHEETS:
        tex[mname] = build_trim_sheet(mname)
    tex["MM_SignageArt"] = build_signage_textures()
    return tex


# ------------------------------------------------------------------------------------------------ Blender material & object assembly
def load_packed_image(tmp_dir, name, arr, non_color):
    """Save 2048px PNG to temp disk -> load -> reload -> pack so Blender 5.3 never embeds blank black buffers."""
    p = tmp_dir / f"{name}.png"
    write_png(p, arr)
    im = bpy.data.images.load(str(p))
    im.name = name
    im.colorspace_settings.name = "Non-Color" if non_color else "sRGB"
    im.reload()
    im.pack()
    return im


def make_blender_materials(tmp_dir, tex_dict):
    mats = {}
    for name in MATS:
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        nt = m.node_tree
        bs = nt.nodes["Principled BSDF"]
        L = nt.links.new
        mats[name] = m
        if name == "MM_GlassClear":
            bs.inputs["Base Color"].default_value = (0.06, 0.08, 0.09, 1.0)
            bs.inputs["Alpha"].default_value = 0.26
            bs.inputs["Roughness"].default_value = 0.05
            bs.inputs["Metallic"].default_value = 0.0
            if hasattr(m, "surface_render_method"):
                m.surface_render_method = "BLENDED"
            continue

        t = tex_dict[name]

        def img_node(suffix, arr, non_color):
            q = nt.nodes.new("ShaderNodeTexImage")
            q.image = load_packed_image(tmp_dir, f"{name}_{suffix}", arr, non_color)
            return q.outputs["Color"]

        vc = nt.nodes.new("ShaderNodeVertexColor")
        vc.layer_name = "Color"
        mx = nt.nodes.new("ShaderNodeMix")
        mx.data_type = "RGBA"
        mx.blend_type = "MULTIPLY"
        mx.inputs[0].default_value = 1.0
        L(img_node("albedo", t[0], False), mx.inputs[6])
        L(vc.outputs["Color"], mx.inputs[7])
        L(mx.outputs[2], bs.inputs["Base Color"])

        nm = nt.nodes.new("ShaderNodeNormalMap")
        L(img_node("normal", t[1], True), nm.inputs["Color"])
        L(nm.outputs["Normal"], bs.inputs["Normal"])

        sp = nt.nodes.new("ShaderNodeSeparateColor")
        L(img_node("orm", t[2], True), sp.inputs[0])
        L(sp.outputs[1], bs.inputs["Roughness"])
        L(sp.outputs[2], bs.inputs["Metallic"])

        if len(t) > 3:
            L(img_node("emission", t[3], False), bs.inputs["Emission Color"])
            bs.inputs["Emission Strength"].default_value = 1.65 if name == "MM_SignageArt" else 0.55
    return mats


def assemble_blender_objects(mats):
    sc = bpy.context.scene.collection
    TO_B = Matrix(((1, 0, 0), (0, 0, -1), (0, 1, 0)))

    for obj_name in sorted({k[0] for k in BUCKETS}):
        keys = [k for k in BUCKETS if k[0] == obj_name]
        v, f, uv, c, s, mi = [], [], [], [], [], []
        for idx, k in enumerate(keys):
            b = BUCKETS[k]
            off = len(v)
            v.extend(b.v)
            f.extend(tuple(i + off for i in q) for q in b.f)
            uv.extend(b.uv)
            c.extend(b.c)
            s.extend(b.s)
            mi.extend([idx] * len(b.f))

        # Mandatory Blender 5.3 SIGSEGV guard: filter degenerate & duplicate faces before from_pydata()
        v, f, uv, c, s, mi, d_deg, d_dup = clean_mesh_data(v, f, uv, c, s, mi)
        if d_deg or d_dup:
            print(f"  sanitized {obj_name}: dropped {d_deg} degenerate, {d_dup} duplicate faces")

        me = bpy.data.meshes.new(obj_name)
        me.from_pydata([(p[0], -p[2], p[1]) for p in v], [], f)
        for k in keys:
            me.materials.append(mats[k[1]])
        me.polygons.foreach_set("material_index", mi)
        me.polygons.foreach_set("use_smooth", s)

        li = np.empty(len(me.loops), np.int32)
        me.loops.foreach_get("vertex_index", li)
        uv_layer = me.uv_layers.new(name="UVMap")
        uv_layer.data.foreach_set("uv", np.array(uv, np.float32)[li].ravel())
        ca = me.color_attributes.new("Color", "FLOAT_COLOR", "POINT")
        ca.data.foreach_set("color", np.array(c, np.float32).ravel())
        me.color_attributes.active_color = ca
        me.update()
        sc.objects.link(bpy.data.objects.new(obj_name, me))

    root = bpy.data.objects.new("MusicMillennium_Markers", None)
    sc.objects.link(root)
    for m_name, pos, R3, sca in MARK:
        e = bpy.data.objects.new(m_name, None)
        sc.objects.link(e)
        e.parent = root
        r_b = TO_B @ Matrix([list(row) for row in R3]) @ TO_B.transposed()
        e.matrix_world = Matrix.Translation(TO_B @ Vector(pos)) @ r_b.to_4x4() @ Matrix.Diagonal((sca[0], sca[2], sca[1], 1.0))


def read_glb(path):
    data = Path(path).read_bytes()
    n = struct.unpack_from("<I", data, 12)[0]
    return json.loads(data[20:20 + n]), data[20 + n + 8:]


def patch_glb(path):
    """Set explicit glTF alphaMode, doubleSided, and shared ORM occlusionTexture."""
    j, bin_blob = read_glb(path)
    for m in j["materials"]:
        is_glass = (m["name"] == "MM_GlassClear")
        m.pop("alphaCutoff", None)
        m["alphaMode"] = "BLEND" if is_glass else "OPAQUE"
        m["doubleSided"] = is_glass
        pbr = m.setdefault("pbrMetallicRoughness", {})
        if "metallicRoughnessTexture" in pbr:
            m["occlusionTexture"] = {"index": pbr["metallicRoughnessTexture"]["index"]}
    jb = json.dumps(j, separators=(",", ":")).encode()
    jb += b" " * (-len(jb) % 4)
    out = (
        struct.pack("<4sII", b"glTF", 2, 28 + len(jb) + len(bin_blob))
        + struct.pack("<I4s", len(jb), b"JSON")
        + jb
        + struct.pack("<I4s", len(bin_blob), b"BIN\0")
        + bin_blob
    )
    Path(path).write_bytes(out)


# ------------------------------------------------------------------------------------------------ automated checks & verify_glb()
def check_geometry():
    """Validate triangle budget, finite coords/UVs, sanitized faces, buried foundations, bounds & markers (no Blender needed)."""
    tris = 0
    by_obj = {}
    lo = [1e9, 1e9, 1e9]
    hi = [-1e9, -1e9, -1e9]
    total_deg = 0
    total_dup = 0
    mats_used = set()

    for obj_name in sorted({k[0] for k in BUCKETS}):
        keys = [k for k in BUCKETS if k[0] == obj_name]
        v, f, uv, c, s, mi = [], [], [], [], [], []
        for idx, k in enumerate(keys):
            mats_used.add(k[1])
            b = BUCKETS[k]
            assert len(b.v) == len(b.uv) == len(b.c) and len(b.f) == len(b.s), k
            off = len(v)
            v.extend(b.v)
            f.extend(tuple(i + off for i in q) for q in b.f)
            uv.extend(b.uv)
            c.extend(b.c)
            s.extend(b.s)
            mi.extend([idx] * len(b.f))
        v, f, uv, c, s, mi, d_deg, d_dup = clean_mesh_data(v, f, uv, c, s, mi)
        total_deg += d_deg
        total_dup += d_dup
        t_obj = sum(len(q) - 2 for q in f)
        tris += t_obj
        by_obj[obj_name] = t_obj
        for p in v:
            assert all(math.isfinite(x) for x in p), (obj_name, "non-finite vertex")
            for a in range(3):
                if p[a] < lo[a]:
                    lo[a] = p[a]
                if p[a] > hi[a]:
                    hi[a] = p[a]
        for q in uv:
            assert math.isfinite(q[0]) and math.isfinite(q[1]) and -0.001 <= q[1] <= 1.001, (obj_name, "UV out of bounds", q)

    assert len(mats_used) == len(MATS) and 6 <= len(mats_used) <= 9, f"Expected 6-9 materials, got {len(mats_used)}"
    assert MIN_TRIS <= tris <= MAX_TRIS, f"Triangle count {tris} outside [{MIN_TRIS}, {MAX_TRIS}]"
    assert lo[1] <= MIN_DEM - 1.10, f"Foundation skirt min_y={lo[1]:.2f} not buried >= 1.1 m below min_dem={MIN_DEM:.2f}"
    assert lo[0] <= X_MIN + 0.05 and hi[0] >= X_MAX - 0.05, f"X bounds {lo[0]:.2f}..{hi[0]:.2f} miss footprint"
    assert lo[2] <= Z_MIN + 0.05 and hi[2] >= Z_MAX - 0.05, f"Z bounds {lo[2]:.2f}..{hi[2]:.2f} miss footprint"
    nb = sum(1 for m in MARK if m[0].startswith("BOX_"))
    nf = sum(1 for m in MARK if m[0].startswith("FLOOR_"))
    ns = sum(1 for m in MARK if m[0].startswith("SILL_"))
    npr = sum(1 for m in MARK if m[0].startswith("PROP_"))
    nbo = sum(1 for m in MARK if m[0].startswith("BOLLARD_"))
    assert nb >= 8 and nf >= 5 and ns >= 1, f"Insufficient markers: BOX={nb} FLOOR={nf} SILL={ns}"

    print(f"FOOTPRINT {BLDG_ID}: X=[{X_MIN:.2f}..{X_MAX:.2f}] ({X_MAX - X_MIN:.2f}m), Z=[{Z_MIN:.2f}..{Z_MAX:.2f}] ({Z_MAX - Z_MIN:.2f}m)")
    print(f"DEM range: [{MIN_DEM:.2f}..{MAX_DEM:.2f}]m, skirt_y={SKIRT_Y:.2f}m (buried {MIN_DEM - SKIRT_Y:.2f}m)")
    print(f"TRIANGLES: {by_obj}  TOTAL={tris} (budget {MIN_TRIS}..{MAX_TRIS})")
    print(f"SANITIZER: filtered {total_deg} degenerate, {total_dup} duplicate faces")
    print(f"MATERIALS: {len(mats_used)} ({', '.join(sorted(mats_used))})")
    print(f"MARKERS:   total={len(MARK)} (BOX={nb}, FLOOR={nf}, SILL={ns}, PROP={npr}, BOLLARD={nbo})")
    print(f"BOUNDS:    lo=({lo[0]:.2f}, {lo[1]:.2f}, {lo[2]:.2f})  hi=({hi[0]:.2f}, {hi[1]:.2f}, {hi[2]:.2f})")
    return tris, lo, hi


def verify_glb(path):
    """Automated GLB verification: reads exported file back from disk, checks bounds, min_y, tris, zero black PNGs, markers."""
    j, bin_blob = read_glb(path)
    nodes_by_name = {nd["name"]: nd for nd in j.get("nodes", []) if "name" in nd}
    for req in ("MM_Building", "MM_Signage", "MM_Roof", "MM_Interior", "MM_Site", "MusicMillennium_Markers"):
        assert req in nodes_by_name, f"Missing GLB node {req}"

    root = nodes_by_name["MusicMillennium_Markers"]
    kids = [j["nodes"][i]["name"] for i in root.get("children", [])]
    nb = sum(k.startswith("BOX_") for k in kids)
    nf = sum(k.startswith("FLOOR_") for k in kids)
    assert len(kids) == len(MARK) and nb >= 8 and nf >= 5, f"Marker mismatch: {len(kids)} vs {len(MARK)}"

    tris = 0
    lo = [1e9, 1e9, 1e9]
    hi = [-1e9, -1e9, -1e9]
    for nd in j["nodes"]:
        if "mesh" not in nd:
            continue
        assert not any(k in nd for k in ("translation", "rotation", "scale", "matrix")), f"{nd['name']} must mount 1:1 at origin"
        for prim in j["meshes"][nd["mesh"]]["primitives"]:
            pos_acc = j["accessors"][prim["attributes"]["POSITION"]]
            tris += j["accessors"][prim["indices"]]["count"] // 3
            for a in range(3):
                lo[a] = min(lo[a], pos_acc["min"][a])
                hi[a] = max(hi[a], pos_acc["max"][a])

    assert MIN_TRIS <= tris <= MAX_TRIS, f"GLB tris {tris} out of [{MIN_TRIS}, {MAX_TRIS}]"
    assert lo[1] <= MIN_DEM - 1.10, f"GLB min_y={lo[1]:.2f} not buried >= 1.1 m below min_dem={MIN_DEM:.2f}"
    assert 6 <= len(j["materials"]) <= 9, f"Expected 6-9 materials, got {len(j['materials'])}"
    glass_m = next(m for m in j["materials"] if m["name"] == "MM_GlassClear")
    assert glass_m["alphaMode"] == "BLEND" and glass_m.get("doubleSided") is True

    # Verify every packed image is valid 2048x2048 PNG and non-black
    tmp = Path(tempfile.mkdtemp(prefix="mm_verify_"))
    try:
        img_names = []
        for idx, im in enumerate(j.get("images", [])):
            bv = j["bufferViews"][im["bufferView"]]
            off = bv.get("byteOffset", 0)
            raw = bin_blob[off:off + bv["byteLength"]]
            assert raw[:8] == b"\x89PNG\r\n\x1a\n", f"Invalid PNG header for {im.get('name', idx)}"
            p = tmp / f"img_{idx}.png"
            p.write_bytes(raw)
            bi = bpy.data.images.load(str(p), check_existing=False)
            bi.colorspace_settings.name = "Non-Color"
            arr = np.empty(len(bi.pixels), np.float32)
            bi.pixels.foreach_get(arr)
            arr = arr.reshape(-1, bi.channels)[:, :3]
            mx, mn = float(arr.max()) * 255.0, float(arr.mean()) * 255.0
            print(f"  PNG {im.get('name', idx):<28} {bi.size[0]}x{bi.size[1]}  max={mx:5.1f}  mean={mn:5.1f}  {len(raw) / 1e6:.2f} MB")
            assert tuple(bi.size) == (TEX_SIZE, TEX_SIZE), f"Wrong size for {im.get('name')}"
            assert mx >= 120.0 and mn > 2.0, f"Blank/black texture detected: {im.get('name')}"
            bpy.data.images.remove(bi)
            img_names.append(im.get("name", ""))
        for suffix in ("albedo", "normal", "orm", "emission"):
            assert any(suffix in nm for nm in img_names), f"Missing {suffix} texture in GLB"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print(
        f"VERIFY_GLB OK: {Path(path).name}  tris={tris}  mats={len(j['materials'])}  "
        f"imgs={len(j['images'])}  markers={len(kids)}  size={Path(path).stat().st_size / 1e6:.1f} MB  "
        f"bounds=({lo[0]:.2f},{lo[1]:.2f},{lo[2]:.2f})..({hi[0]:.2f},{hi[1]:.2f},{hi[2]:.2f})"
    )


# ------------------------------------------------------------------------------------------------ 2x2 Cycles inspection sheet
VIEWS = [
    ("01_burnside_front",          (-755.5, 62.9, -1374.5), (-755.5, 63.3, -1346.4), 28, 1.00),
    ("02_ne_corner_burnside_32nd", (-722.5, 63.9, -1366.5), (-749.0, 63.0, -1341.0), 28, 1.00),
    ("03_se_side_rear_roof",       (-717.5, 74.5, -1301.5), (-754.5, 62.8, -1334.0), 30, 1.00),
    ("04_dusk_glow_closeup",       (-746.5, 61.8, -1357.2), (-754.8, 62.4, -1344.2), 26, 0.20),
]


def render_sheet(out_dir):
    """Re-import exported GLB into a clean scene and render a 2x2 Cycles sheet (front, corner, side/rear, dusk glow)."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(OUT))
    sc = bpy.context.scene
    g2b = lambda p: Vector((p[0], -p[2], p[1]))

    # Dark asphalt street ground plane under site
    me = bpy.data.meshes.new("StreetPlane")
    y_st = MIN_DEM - 0.10
    me.from_pydata([g2b(p) for p in ((-830, y_st, -1420), (-680, y_st, -1420), (-680, y_st, -1260), (-830, y_st, -1260))], [], [(0, 1, 2, 3)])
    sm = bpy.data.materials.new("StreetMat")
    sm.use_nodes = True
    bs = sm.node_tree.nodes["Principled BSDF"]
    bs.inputs["Base Color"].default_value = (0.075, 0.078, 0.082, 1.0)
    bs.inputs["Roughness"].default_value = 0.88
    me.materials.append(sm)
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

    cam_d = bpy.data.cameras.new("Cam")
    cam_d.clip_end = 400.0
    cam = bpy.data.objects.new("Cam", cam_d)
    sc.collection.objects.link(cam)
    sc.camera = cam

    sc.render.engine = "CYCLES"
    sc.cycles.samples = 64
    sc.cycles.use_denoising = True
    sc.cycles.transparent_max_bounces = 16
    sc.render.resolution_x = 512
    sc.render.resolution_y = 384
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = "PNG"
    sc.view_settings.view_transform = "AgX"

    tiles = []
    for name, pos, target, lens, day in VIEWS:
        cam.location = g2b(pos)
        cam.rotation_euler = (g2b(target) - g2b(pos)).to_track_quat("-Z", "Y").to_euler()
        cam_d.lens = lens
        if day > 0.5:
            sun_dir = (-0.55, -0.75, 0.45) if "rear" not in name else (-0.45, -0.72, -0.52)
            so.rotation_euler = Vector(g2b(sun_dir)).to_track_quat("-Z", "Y").to_euler()
            sun.energy = 3.4
            bg.inputs[0].default_value = (0.44, 0.58, 0.80, 1.0)
            bg.inputs[1].default_value = 0.90
        else:
            sun.energy = 0.15
            bg.inputs[0].default_value = (0.04, 0.06, 0.14, 1.0)
            bg.inputs[1].default_value = 0.25
        p = out_dir / f"{name}.png"
        sc.render.filepath = str(p)
        bpy.ops.render.render(write_still=True)
        im = bpy.data.images.load(str(p), check_existing=False)
        arr = np.empty(len(im.pixels), np.float32)
        im.pixels.foreach_get(arr)
        tile = arr.reshape(im.size[1], im.size[0], im.channels)[::-1, :, :3].copy()
        assert tile.max() > 0.20, f"Render {name} appears black"
        tiles.append(tile)
        bpy.data.images.remove(im)

    sheet_path = out_dir / "sheet.png"
    write_png(sheet_path, np.vstack([np.hstack(tiles[:2]), np.hstack(tiles[2:])]))
    print(f"INSPECTION SHEET: {sheet_path} (1024x768)")


# ------------------------------------------------------------------------------------------------ build & entrypoint
def build_all():
    BUCKETS.clear()
    MARK.clear()
    build_burnside_front()
    build_east_32nd_facade()
    build_west_and_rear_walls()
    build_signage_and_murals()
    build_roof()
    build_interior()
    build_site()
    build_colliders()
    return check_geometry()


def verify_fonts():
    """Verify system TrueType fonts load & parse key signage strings cleanly."""
    for key, sample in (("impact", "MUSIC MILLENNIUM"), ("weird", "KEEP PORTLAND WEIRD"), ("sans", "3158 E BURNSIDE"), ("round", "OPEN")):
        f = get_font(key)
        polys = f.outline(sample)
        assert len(polys) >= len(sample.replace(" ", "")), f"Font {key} failed to outline {sample}"
    print(f"FONTS OK:  {', '.join(f'{k}={FONTS_CACHE[k].path.name}' for k in ('impact', 'weird', 'sans', 'round'))}")


def main():
    build_all()
    verify_fonts()
    if "--dry-run" in ARGS:
        if np is not None and "--check-tex" in ARGS:
            for name, maps in build_all_textures().items():
                for kind, arr in zip(("albedo", "normal", "orm", "emission"), maps):
                    assert arr.shape == (TEX_SIZE, TEX_SIZE, 3) and np.isfinite(arr).all() and arr.max() > 0.65, (name, kind)
                    print(f"  TEX {name}_{kind:<8} max={arr.max():.2f} mean={arr.mean():.2f}")
        print("DRY RUN OK")
        return

    if bpy is None:
        sys.exit("Run inside Blender 5.3 (--background --python ...), or pass --dry-run")

    bpy.ops.wm.read_factory_settings(use_empty=True)
    tmp_dir = Path(tempfile.mkdtemp(prefix="mm_tex_", dir="/tmp"))
    try:
        tex_dict = build_all_textures()
        mats = make_blender_materials(tmp_dir, tex_dict)
        assemble_blender_objects(mats)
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

    if RENDER_DIR is not None:
        render_sheet(RENDER_DIR)


if __name__ == "__main__":
    main()
