#!/usr/bin/env python3
"""
V16 HERO ARCHITECTURAL LANDMARKS — SE STARK STREET CORRIDOR (Blender 5.3 + NumPy)
=================================================================================
Builds TWO museum-grade 1:1 Godot world-space hero GLBs using exact surveyed
footprints from `data/buildings.geojson` (Station 9 LocalProjection) and exact
bilinear USGS 3DEP terrain heights `dem(x, z)` from `godot_sim/data/sim_runtime.json`:

  1. godot_sim/assets_v4/v16_hero_belmont_station.glb
       Belmont Station — Biercafe & Bottle Shop (4500 SE Stark St, SE corner 45th & Stark)
       BLDG_ID: 1S2E06BB-2000-B1  |  Built 1928  |  1-Story Commercial + SW Beer Garden Notch
       Target: 10,000-14,000 tris  |  Markers: BelmontStation_Markers

  2. godot_sim/assets_v4/v16_hero_goodfoot_babydoll.glb
       The Goodfoot Pub & Lounge (2845 SE Stark St, 1N1E36CC-5300-B1, Built 1915, 2-Story Brick)
       + Baby Doll Pizza (2835 SE Stark St) & Bonfire Lounge (2821 SE Stark St)
         (1N1E36CC-5400-B1, Built 1928, 1-Story Commercial Block)
       Target: 11,000-15,500 tris  |  Markers: GoodfootBabyDoll_Markers

Run:
  Geometry & budget dry-run (pure Python, no Blender/NumPy required):
      python3 scripts/build_v16_hero_stark_landmarks.py --dry-run

  Build, export, and verify both GLBs inside Blender 5.3:
      /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 \\
          --python scripts/build_v16_hero_stark_landmarks.py

  Optional 4-angle 2x2 Cycles inspection sheet (1024x768 tiles -> 2048x1536 sheet.png):
      /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 \\
          --python scripts/build_v16_hero_stark_landmarks.py -- --render /tmp/v16_hero_stark_landmarks_sheet

Coordinate & Quality Contract:
  * Authored directly 1:1 in Godot world metres (+X east, +Y up, +Z south), mounted at Vector3.ZERO.
  * Foundation skirts buried >= 1.15 m below lowest surveyed DEM vertex so sloped Stark St blocks
    never show floating gaps.
  * Pure NumPy procedural 2048x2048 PBR Albedo, Sobel Normal, ORM, and Emission PNGs (no PIL)
    saved to disk -> reloaded -> packed, verified non-black (maxRGB >= 200) inside BOTH GLBs.
  * Degenerate and duplicate faces are filtered strictly BEFORE `mesh.from_pydata()`.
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
    Matrix = None
    Vector = None

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parent.parent
OUT_BELMONT = ROOT / "godot_sim" / "assets_v4" / "v16_hero_belmont_station.glb"
OUT_GOODFOOT = ROOT / "godot_sim" / "assets_v4" / "v16_hero_goodfoot_babydoll.glb"

FONT_BOLD = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
FONT_SERIF = "/System/Library/Fonts/Supplemental/Georgia Bold.ttf"
FONT_IMPACT = "/System/Library/Fonts/Supplemental/Impact.ttf"

MIN_PNG_PEAK = 200
TEX_RES = 2048
WALK_LIFT = 0.14  # sidewalk lift over raw DEM matching Portland corridor curb grade
BURIAL_DEPTH = 1.18  # foundation skirts buried >= 1.15m below min(dem)

BELMONT_TRI_RANGE = (10000, 14000)
GOODFOOT_TRI_RANGE = (11000, 15500)

# Exact Station 9 WGS84 origin matching scripts/geo_utils.py & sim_v4_instances.json
ST9_LAT = 45.510639853548
ST9_LON = -122.62234398286
_RAD = math.radians(ST9_LAT)
M_PER_LAT = 111132.92 - 559.82 * math.cos(2.0 * _RAD) + 1.175 * math.cos(4.0 * _RAD)
M_PER_LON = 111412.84 * math.cos(_RAD) - 93.5 * math.cos(3.0 * _RAD)


# =============================================================================
# 1. EXACT RUNTIME DEM SAMPLER & SURVEYED GEOJSON FOOTPRINT LOADER
# =============================================================================

_rt = json.loads((ROOT / "godot_sim" / "data" / "sim_runtime.json").read_text())["dem"]
_H = _rt["heights"]
if isinstance(_H[0], list):
    _H = [v for row in _H for v in row]
_NX, _NY = int(_rt["nx"]), int(_rt["ny"])
_XMIN, _XMAX = float(_rt["xmin"]), float(_rt["xmax"])
_YMIN, _YMAX = float(_rt["ymin"]), float(_rt["ymax"])


def dem(x: float, z: float) -> float:
    """Exact bilinear sample matching WorldData._sample_dem()."""
    fx = (x - _XMIN) / (_XMAX - _XMIN) * (_NX - 1)
    fy = (-z - _YMIN) / (_YMAX - _YMIN) * (_NY - 1)
    i = max(0, min(_NX - 2, int(fx)))
    j = max(0, min(_NY - 2, int(fy)))
    a = max(0.0, min(1.0, fx - i))
    b = max(0.0, min(1.0, fy - j))
    h00 = _H[j * _NX + i]
    h01 = _H[j * _NX + i + 1]
    h10 = _H[(j + 1) * _NX + i]
    h11 = _H[(j + 1) * _NX + i + 1]
    return float((h00 * (1.0 - a) + h01 * a) * (1.0 - b) + (h10 * (1.0 - a) + h11 * a) * b)


def ll_to_godot_xz(lon: float, lat: float):
    """Station 9 LocalProjection WGS84 -> Godot (x east, z south) in metres."""
    return ((lon - ST9_LON) * M_PER_LON, -(lat - ST9_LAT) * M_PER_LAT)


def load_surveyed_footprints(bldg_ids):
    """Load exact surveyed polygon rings & properties from data/buildings.geojson."""
    gj = json.loads((ROOT / "data" / "buildings.geojson").read_text())
    wanted = set(bldg_ids)
    out = {}
    for feat in gj["features"]:
        props = feat.get("properties", {})
        bid = props.get("BLDG_ID")
        if bid in wanted:
            geom = feat["geometry"]
            ring = geom["coordinates"][0] if geom["type"] == "Polygon" else geom["coordinates"][0][0]
            pts = [ll_to_godot_xz(lon, lat) for lon, lat in ring]
            if len(pts) > 1 and math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) < 1e-4:
                pts = pts[:-1]
            # Remove tiny near-duplicate consecutive vertices (< 0.05m)
            clean = []
            for p in pts:
                if not clean or math.hypot(p[0] - clean[-1][0], p[1] - clean[-1][1]) > 0.05:
                    clean.append(p)
            out[bid] = {"pts": clean, "props": props}
    missing = wanted - set(out.keys())
    if missing:
        raise KeyError(f"Missing surveyed BLDG_IDs in data/buildings.geojson: {sorted(missing)}")
    return out


# =============================================================================
# 2. PURE-PYTHON VECTOR MATH, COLOR PALETTE & GEOMETRY BUILDER
# =============================================================================

def srgb(r: float, g: float, b: float, k: float = 1.0, alpha: float = 1.0):
    def _c(v):
        u = v / 255.0
        return (u / 12.92 if u <= 0.04045 else ((u + 0.055) / 1.055) ** 2.4) * k
    return (_c(r), _c(g), _c(b), alpha)


def mul(c, k: float):
    return (min(1.0, c[0] * k), min(1.0, c[1] * k), min(1.0, c[2] * k), c[3])


def vadd(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def vsub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def vscl(a, k: float):
    return (a[0] * k, a[1] * k, a[2] * k)


def vdot(a, b) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def vcross(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def vlen(a) -> float:
    return math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])


def vunit(a):
    ln = vlen(a)
    return (a[0] / ln, a[1] / ln, a[2] / ln) if ln > 1e-12 else (0.0, 1.0, 0.0)


def rot_y_mat(yaw: float):
    c, s = math.cos(yaw), math.sin(yaw)
    return ((c, 0.0, s), (0.0, 1.0, 0.0), (-s, 0.0, c))


def mat_mul_v(M, v):
    return (
        M[0][0] * v[0] + M[0][1] * v[1] + M[0][2] * v[2],
        M[1][0] * v[0] + M[1][1] * v[1] + M[1][2] * v[2],
        M[2][0] * v[0] + M[2][1] * v[1] + M[2][2] * v[2],
    )


def newell_normal(pts):
    nx = ny = nz = 0.0
    n = len(pts)
    for i in range(n):
        x1, y1, z1 = pts[i]
        x2, y2, z2 = pts[(i + 1) % n]
        nx += (y1 - y2) * (z1 + z2)
        ny += (z1 - z2) * (x1 + x2)
        nz += (x1 - x2) * (y1 + y2)
    return (nx, ny, nz)


def ear_clip_2d(poly):
    """Pure-Python ear clipping triangulation for simple 2D polygons [(x, z), ...]."""
    n = len(poly)
    if n < 3:
        return []
    area = sum(poly[i][0] * poly[(i + 1) % n][1] - poly[(i + 1) % n][0] * poly[i][1] for i in range(n))
    idx = list(range(n)) if area > 0 else list(reversed(range(n)))
    orient = lambda a, b, c: (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    tris = []
    guard = 0
    while len(idx) > 3 and guard < n * n + 8:
        guard += 1
        clipped = False
        m = len(idx)
        for k in range(m):
            i0, i1, i2 = idx[k - 1], idx[k], idx[(k + 1) % m]
            a, b, c = poly[i0], poly[i1], poly[i2]
            if orient(a, b, c) > 1e-9:
                inside = False
                for q in idx:
                    if q in (i0, i1, i2):
                        continue
                    p = poly[q]
                    if (
                        orient(a, b, p) >= -1e-9
                        and orient(b, c, p) >= -1e-9
                        and orient(c, a, p) >= -1e-9
                    ):
                        inside = True
                        break
                if not inside:
                    tris.append((i0, i1, i2))
                    idx.pop(k)
                    clipped = True
                    break
        if not clipped:
            break
    if len(idx) == 3:
        tris.append(tuple(idx))
    return tris


def g2b(p):
    """Godot (x east, y up, z south) -> Blender (x east, y north=-z, z up=y)."""
    return Vector((float(p[0]), -float(p[2]), float(p[1])))


# Architectural color palette (linear RGB)
WHITE = (1.0, 1.0, 1.0, 1.0)
WARM_WHITE = srgb(244, 240, 232)
CREAM = srgb(232, 222, 200)
LIMESTONE = srgb(212, 204, 188)
CONCRETE_C = srgb(206, 202, 194)
ROOF_TAR = srgb(102, 98, 94)
SHINGLE_DARK = srgb(68, 62, 58)
CHARCOAL = srgb(44, 44, 48)
SLATE_DARK = srgb(58, 56, 54)
ESPRESSO = srgb(52, 42, 36)
IRON_BLACK = srgb(26, 27, 30)
DARK_BRONZE = srgb(58, 48, 40)
CHROME = srgb(226, 230, 234)
GALV = srgb(172, 176, 180)
BRASS = srgb(212, 170, 82)
GOLD_ACCENT = srgb(226, 176, 62)

# Belmont Station palette
BS_DARK_BRICK = srgb(76, 68, 62)       # deep espresso-charcoal painted brick
BS_TRIM_TAN = srgb(198, 182, 152)      # warm ochre/stone trim band
BS_HOP_GREEN = srgb(42, 90, 56)        # craft beer hop-green awning & accents
BS_BURGUNDY = srgb(116, 34, 38)        # biercafe awning accent
BS_CEDAR = srgb(168, 114, 66)          # warm cedar beer-garden deck & fence
BS_CEDAR_DARK = srgb(112, 74, 42)      # stained timber pergola posts
BS_MAHOGANY = srgb(96, 46, 28)         # biercafe tap bar
BS_SHRUB = srgb(52, 96, 46)            # hops / planter greenery

# Goodfoot + Baby Doll + Bonfire palette
GF_BRICK_RED = srgb(168, 72, 56)       # historic 1915 Portland red brick
GF_BRICK_DEEP = srgb(126, 52, 42)      # deeper pilaster/recess brick
GF_FELT_GREEN = srgb(32, 118, 64)      # billiard table green felt
GF_WALNUT = srgb(84, 48, 30)           # tavern woodwork & pool rail
GF_MARQUEE_RED = srgb(148, 28, 32)     # Goodfoot marquee trim
BD_YELLOW = srgb(236, 198, 74)         # Baby Doll Pizza cheerful sunny yellow facade
BD_RED = srgb(196, 34, 34)             # Baby Doll Pizza vibrant retro red awning & door
BD_CREAM = srgb(246, 240, 224)         # retro white/cream awning stripes
BD_TILE_RED = srgb(154, 42, 36)        # lower wainscot brick / pizza counter tile
BF_CHARCOAL = srgb(62, 60, 64)         # Bonfire Lounge dark charcoal painted brick
BF_AMBER_WOOD = srgb(146, 86, 44)      # Bonfire warm amber wood trim

GLASS_CLEAR = (0.76, 0.84, 0.88, 0.28)
GLASS_PUB = (0.20, 0.24, 0.26, 0.30)
GLASS_COOLER = (0.78, 0.88, 0.92, 0.24)


class Bucket:
    __slots__ = ("v", "f", "uv", "c", "s")

    def __init__(self):
        self.v, self.f, self.uv, self.c, self.s = [], [], [], [], []


def filter_clean_faces(verts, faces, mat_idx, smooth_flags):
    """Filter degenerate (zero-area / repeated verts) and duplicate faces BEFORE mesh.from_pydata()."""
    clean_f = []
    clean_mi = []
    clean_s = []
    seen = set()
    dropped_deg = 0
    dropped_dup = 0
    for q, mi, sm in zip(faces, mat_idx, smooth_flags):
        if len(q) < 3 or len(set(q)) != len(q):
            dropped_deg += 1
            continue
        # Check non-degenerate area using first triangle fan sum
        p0 = verts[q[0]]
        area_sq = 0.0
        for k in range(1, len(q) - 1):
            e1 = vsub(verts[q[k]], p0)
            e2 = vsub(verts[q[k + 1]], p0)
            cr = vcross(e1, e2)
            area_sq += vdot(cr, cr)
        if area_sq < 1e-12:
            dropped_deg += 1
            continue
        key = frozenset(q)
        if key in seen:
            dropped_dup += 1
            continue
        seen.add(key)
        clean_f.append(q)
        clean_mi.append(mi)
        clean_s.append(sm)
    return clean_f, clean_mi, clean_s, dropped_deg, dropped_dup


class HeroBuilder:
    """Self-contained pure-Python geometry & marker accumulator for one hero GLB."""

    def __init__(self, uv_scale: dict, seed: int = 100):
        self.uv_scale = uv_scale
        self.rng = random.Random(seed)
        self.buckets = {}
        self.markers = []
        self.obj = "Building"

    def set_obj(self, name: str):
        self.obj = name

    def face(self, mat: str, pts, uvs, cols=WHITE, smooth: bool = False):
        if len(pts) < 3:
            return
        # Guard against zero-area polygons at build time too
        p0 = pts[0]
        area_sq = 0.0
        for k in range(1, len(pts) - 1):
            cr = vcross(vsub(pts[k], p0), vsub(pts[k + 1], p0))
            area_sq += vdot(cr, cr)
        if area_sq < 1e-12:
            return
        b = self.buckets.setdefault((self.obj, mat), Bucket())
        i = len(b.v)
        b.v.extend((float(p[0]), float(p[1]), float(p[2])) for p in pts)
        b.f.append(tuple(range(i, i + len(pts))))
        b.uv.extend((float(u), float(v)) for u, v in uvs)
        if isinstance(cols[0], (int, float)):
            b.c.extend([cols] * len(pts))
        else:
            b.c.extend(list(cols))
        b.s.append(smooth)

    def quad(self, mat: str, pts, col=WHITE, uv=None, smooth: bool = False):
        """pts: 4 corners CCW from visible side. uv=(u0,v0,u1,v1) or world metres if None."""
        p = [(float(q[0]), float(q[1]), float(q[2])) for q in pts]
        if uv is None:
            s = self.uv_scale.get(mat, 1.0)
            n = vcross(vsub(p[1], p[0]), vsub(p[3], p[0]))
            nln = vlen(n)
            if abs(n[1]) > 0.7 * max(nln, 1e-9):
                uvs = [(q[0] * s, -q[2] * s) for q in p]
            else:
                dx, dz = p[1][0] - p[0][0], p[1][2] - p[0][2]
                ln = math.hypot(dx, dz)
                if ln > 1e-6:
                    ux, uz = dx / ln, dz / ln
                    uvs = [((q[0] * ux + q[2] * uz) * s, q[1] * s) for q in p]
                else:
                    uvs = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]
        else:
            uvs = [(uv[0], uv[1]), (uv[2], uv[1]), (uv[2], uv[3]), (uv[0], uv[3])]
        self.face(mat, p, uvs, col, smooth)

    def box(self, mat: str, c, size, col=WHITE, yaw: float = 0.0, skip: str = "", uv=None, rot=None):
        hx, hy, hz = size[0] * 0.5, size[1] * 0.5, size[2] * 0.5
        R = rot if rot is not None else rot_y_mat(yaw)
        cx, cy, cz = float(c[0]), float(c[1]), float(c[2])
        q = lambda x, y, z: vadd((cx, cy, cz), mat_mul_v(R, (x * hx, y * hy, z * hz)))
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
                self.quad(mat, [q(*a) for a in pts], col, uv)

    def cyl(self, mat: str, a, b, r0: float, r1: float, n: int, col=WHITE,
            cap_top: bool = True, cap_bot: bool = False, uv_box=None):
        a = (float(a[0]), float(a[1]), float(a[2]))
        b = (float(b[0]), float(b[1]), float(b[2]))
        axis = vsub(b, a)
        L = vlen(axis)
        if L < 1e-6:
            return
        w = vscl(axis, 1.0 / L)
        t = (1.0, 0.0, 0.0) if abs(w[0]) < 0.9 else (0.0, 1.0, 0.0)
        u = vunit(vcross(t, w))
        v = vcross(w, u)
        ring = lambda ctr, r: [
            vadd(ctr, vscl(vadd(vscl(u, math.cos(2.0 * math.pi * i / n)), vscl(v, math.sin(2.0 * math.pi * i / n))), r))
            for i in range(n)
        ]
        A, C = ring(a, r0), ring(b, r1)
        bk = self.buckets.setdefault((self.obj, mat), Bucket())
        base = len(bk.v)
        for i in range(n + 1):
            frac = i / n
            if uv_box is not None:
                u_val = uv_box[0] + (uv_box[2] - uv_box[0]) * frac
                v0, v1 = uv_box[1], uv_box[3]
            else:
                u_val, v0, v1 = frac, 0.0, L * 0.5
            for p, vv in ((A[i % n], v0), (C[i % n], v1)):
                bk.v.append(p)
                bk.uv.append((u_val, vv))
                bk.c.append(col)
        for i in range(n):
            k = base + 2 * i
            bk.f.append((k, k + 2, k + 3, k + 1))
            bk.s.append(True)
        if cap_top and r1 > 1e-5:
            if uv_box is not None:
                cu, cv = (uv_box[0] + uv_box[2]) * 0.5, (uv_box[1] + uv_box[3]) * 0.5
                uvs = [(cu, cv)] * n
            else:
                uvs = [(0.5 + 0.1 * math.cos(2 * math.pi * i / n), 0.5 + 0.1 * math.sin(2 * math.pi * i / n)) for i in range(n)]
            self.face(mat, C, uvs, col)
        if cap_bot and r0 > 1e-5:
            uvs = [(0.5, 0.5)] * n
            self.face(mat, list(reversed(A)), uvs, col)

    def sphere(self, mat: str, center, r: float, seg_u: int = 10, seg_v: int = 6, col=WHITE, uv_box=None):
        cx, cy, cz = float(center[0]), float(center[1]), float(center[2])
        u0, v0, u1, v1 = uv_box if uv_box is not None else (0.0, 0.0, 1.0, 1.0)
        rings = []
        for j in range(seg_v + 1):
            phi = -math.pi * 0.5 + math.pi * j / seg_v
            cp, sp = math.cos(phi), math.sin(phi)
            row = []
            for i in range(seg_u):
                th = 2.0 * math.pi * i / seg_u
                row.append((cx + r * cp * math.cos(th), cy + r * sp, cz + r * cp * math.sin(th)))
            rings.append(row)
        for j in range(seg_v):
            va = v0 + (v1 - v0) * (j / seg_v)
            vb = v0 + (v1 - v0) * ((j + 1) / seg_v)
            for i in range(seg_u):
                ni = (i + 1) % seg_u
                ua = u0 + (u1 - u0) * (i / seg_u)
                ub = u0 + (u1 - u0) * ((i + 1) / seg_u)
                if j == 0:
                    self.face(mat, [rings[0][i], rings[1][i], rings[1][ni]],
                              [(ua, va), (ua, vb), (ub, vb)], col, smooth=True)
                elif j == seg_v - 1:
                    self.face(mat, [rings[j][ni], rings[j][i], rings[seg_v][i]],
                              [(ub, va), (ua, va), (ua, vb)], col, smooth=True)
                else:
                    self.face(mat, [rings[j][ni], rings[j][i], rings[j + 1][i], rings[j + 1][ni]],
                              [(ub, va), (ua, va), (ua, vb), (ub, vb)], col, smooth=True)

    def poly_flat(self, mat: str, pts, yf, col=WHITE):
        """Flat or height-function polygon facing +Y using pure-Python ear clipping."""
        h = yf if callable(yf) else (lambda x, z: float(yf))
        s = self.uv_scale.get(mat, 1.0)
        for t in ear_clip_2d(pts):
            q = [pts[i] for i in t]
            # Ensure +Y outward winding in Godot (x right, z south -> cross_y = -(x1-x0)*(z2-z0) + (z1-z0)*(x2-x0))
            pts3 = [(a, h(a, b), b) for a, b in q]
            n = vcross(vsub(pts3[1], pts3[0]), vsub(pts3[2], pts3[0]))
            if n[1] < 0.0:
                pts3.reverse()
                q.reverse()
            self.face(mat, pts3, [(a * s, -b * s) for a, b in q], col)

    def drape(self, mat: str, x0: float, x1: float, z0: float, z1: float, lift: float, step: float = 3.2, col=WHITE):
        nz = max(1, round(abs(z1 - z0) / step))
        nx = max(1, round(abs(x1 - x0) / step))
        P = []
        for j in range(nz + 1):
            z = z0 + (z1 - z0) * j / nz
            row = []
            for i in range(nx + 1):
                x = x0 + (x1 - x0) * i / nx
                row.append((x, dem(x, z) + lift, z))
            P.append(row)
        for j in range(nz):
            for i in range(nx):
                self.quad(mat, [P[j + 1][i], P[j + 1][i + 1], P[j][i + 1], P[j][i]], col)

    def skirt(self, mat: str, line, lift: float, down: float = 0.28, col=WHITE):
        for (ax, az), (bx, bz) in zip(line, line[1:]):
            n = max(1, round(math.hypot(bx - ax, bz - az) / 3.5))
            for i in range(n):
                x0 = ax + (bx - ax) * i / n
                z0 = az + (bz - az) * i / n
                x1 = ax + (bx - ax) * (i + 1) / n
                z1 = az + (bz - az) * (i + 1) / n
                h0, h1 = dem(x0, z0) + lift, dem(x1, z1) + lift
                self.quad(mat, [(x0, h0 - down, z0), (x1, h1 - down, z1), (x1, h1, z1), (x0, h0, z0)], col)

    def mark(self, name: str, pos, yaw: float = 0.0, scale=(1.0, 1.0, 1.0), basis=None):
        R = rot_y_mat(yaw) if basis is None else basis
        self.markers.append((name, (float(pos[0]), float(pos[1]), float(pos[2])), R,
                             (float(scale[0]), float(scale[1]), float(scale[2]))))

    def solid(self, x0: float, x1: float, y0: float, y1: float, z0: float, z1: float):
        """Register an axis-aligned BOX_* Jolt Layer-2 static wall collider."""
        self.mark(
            f"BOX_{len(self.markers):03d}",
            ((x0 + x1) * 0.5, (y0 + y1) * 0.5, (z0 + z1) * 0.5),
            0.0,
            (abs(x1 - x0), abs(y1 - y0), abs(z1 - z0)),
        )

    def floor_slab(self, x0: float, x1: float, z0: float, z1: float, lift: float, thickness: float = 0.30):
        """Register a FLOOR_* walkable slab collider tilted to local DEM grade."""
        mx, mz = (x0 + x1) * 0.5, (z0 + z1) * 0.5
        dx = max(abs(x1 - x0), 0.2)
        dz = max(abs(z1 - z0), 0.2)
        gx = (dem(x1, mz) - dem(x0, mz)) / dx
        gz = (dem(mx, z1) - dem(mx, z0)) / dz
        n = vunit((-gx, 1.0, -gz))
        ex = vunit((1.0, gx, 0.0))
        ez = vcross(ex, n)
        ym = 0.25 * (dem(x0, z0) + dem(x1, z0) + dem(x0, z1) + dem(x1, z1)) + lift
        ctr = vsub((mx, ym, mz), vscl(n, thickness * 0.5))
        basis = (
            (ex[0], n[0], ez[0]),
            (ex[1], n[1], ez[1]),
            (ex[2], n[2], ez[2]),
        )
        self.mark(
            f"FLOOR_{len(self.markers):03d}",
            ctr,
            0.0,
            (dx * math.hypot(1.0, gx), thickness, dz * math.hypot(1.0, gz)),
            basis=basis,
        )

    def prop_box(self, pos, size, yaw: float = 0.0):
        self.mark(f"PROP_{len(self.markers):03d}", pos, yaw, size)

    def stats(self):
        by_mat = {}
        tris = 0
        lo = [1e9, 1e9, 1e9]
        hi = [-1e9, -1e9, -1e9]
        total_deg = 0
        total_dup = 0
        for (obj_name, mat_name), b in self.buckets.items():
            cf, _, _, dd, dp = filter_clean_faces(b.v, b.f, [0] * len(b.f), b.s)
            total_deg += dd
            total_dup += dp
            t = sum(len(q) - 2 for q in cf)
            by_mat[mat_name] = by_mat.get(mat_name, 0) + t
            tris += t
            for p in b.v:
                for k in range(3):
                    if not math.isfinite(p[k]):
                        raise ValueError(f"Non-finite vertex in {obj_name}/{mat_name}: {p}")
                    if p[k] < lo[k]:
                        lo[k] = p[k]
                    if p[k] > hi[k]:
                        hi[k] = p[k]
        return {"tris": tris, "by_mat": by_mat, "lo": lo, "hi": hi,
                "dropped_deg": total_deg, "dropped_dup": total_dup}

    def to_objects(self, mats: dict, marker_root_name: str):
        TO_B = Matrix(((1, 0, 0), (0, 0, -1), (0, 1, 0)))
        objs = {}
        mat_stats = {}
        sc = bpy.context.scene.collection
        for name in sorted({k[0] for k in self.buckets}):
            keys = [k for k in self.buckets if k[0] == name]
            v, f, uv, c, s, mi = [], [], [], [], [], []
            for n, k in enumerate(keys):
                b = self.buckets[k]
                o = len(v)
                v.extend(b.v)
                f.extend(tuple(i + o for i in q) for q in b.f)
                uv.extend(b.uv)
                c.extend(b.c)
                s.extend(b.s)
                mi.extend([n] * len(b.f))
            # Filter degenerate & duplicate faces strictly BEFORE mesh.from_pydata()
            clean_f, clean_mi, clean_s, dd, dp = filter_clean_faces(v, f, mi, s)
            if dd or dp:
                print(f"  [Filter {name}] dropped {dd} degenerate, {dp} duplicate faces")
            for q, m_i in zip(clean_f, clean_mi):
                mname = keys[m_i][1]
                mat_stats[mname] = mat_stats.get(mname, 0) + (len(q) - 2)
            me = bpy.data.meshes.new(name)
            me.from_pydata([(p[0], -p[2], p[1]) for p in v], [], clean_f)
            for k in keys:
                me.materials.append(mats[k[1]])
            me.polygons.foreach_set("material_index", clean_mi)
            me.polygons.foreach_set("use_smooth", clean_s)
            li = np.empty(len(me.loops), dtype=np.int32)
            me.loops.foreach_get("vertex_index", li)
            ul = me.uv_layers.new(name="UVMap")
            ul.data.foreach_set("uv", np.array(uv, dtype=np.float32)[li].ravel())
            ca = me.color_attributes.new("Color", "FLOAT_COLOR", "POINT")
            ca.data.foreach_set("color", np.array(c, dtype=np.float32).ravel())
            me.color_attributes.active_color = ca
            me.validate(verbose=False)
            me.update()
            ob = bpy.data.objects.new(name, me)
            sc.objects.link(ob)
            objs[name] = ob

        root = bpy.data.objects.new(marker_root_name, None)
        sc.objects.link(root)
        for nm, pos, R, sca in self.markers:
            e = bpy.data.objects.new(nm, None)
            sc.objects.link(e)
            e.parent = root
            rm = Matrix([list(row) for row in R])
            r = TO_B @ rm @ TO_B.transposed()
            M = Matrix.Translation(TO_B @ Vector(pos)) @ r.to_4x4() @ Matrix.Diagonal((sca[0], sca[2], sca[1], 1.0))
            e.matrix_world = M
        return objs, mat_stats


class Wall:
    """Facade local frame: p0 -> p1 runs left-to-right from outside; u along wall, v world Y, d outward."""

    def __init__(self, B: HeroBuilder, p0, p1):
        self.B = B
        self.o = (float(p0[0]), 0.0, float(p0[1]))
        dx, dz = float(p1[0] - p0[0]), float(p1[1] - p0[1])
        self.L = math.hypot(dx, dz)
        self.u = (dx / max(self.L, 1e-9), 0.0, dz / max(self.L, 1e-9))
        self.n = (-self.u[2], 0.0, self.u[0])

    def p(self, u: float, v: float, d: float = 0.0):
        return (
            self.o[0] + self.u[0] * u + self.n[0] * d,
            float(v),
            self.o[2] + self.u[2] * u + self.n[2] * d,
        )

    def q(self, mat: str, u0: float, u1: float, v0: float, v1: float, d: float = 0.0,
          col=WHITE, uv=None, grime: bool = False):
        if u1 - u0 < 1e-4 or v1 - v0 < 1e-4:
            return
        if grime and v1 - v0 > 1.0 and isinstance(col[0], (int, float)):
            col = [mul(col, 0.87), mul(col, 0.87), col, col]
        self.B.quad(mat, [self.p(u0, v0, d), self.p(u1, v0, d), self.p(u1, v1, d), self.p(u0, v1, d)], col, uv)

    def b(self, mat: str, u0: float, u1: float, v0: float, v1: float, d0: float, d1: float,
          col=WHITE, ends: bool = True, top: bool = True, bottom: bool = False, uv=None, grime: bool = False):
        if u1 - u0 < 1e-4 or v1 - v0 < 1e-4:
            return
        self.q(mat, u0, u1, v0, v1, d1, col, uv, grime=grime)
        if ends:
            c_side = mul(col, 0.92) if isinstance(col[0], (int, float)) else col
            self.B.quad(mat, [self.p(u0, v0, d0), self.p(u0, v0, d1), self.p(u0, v1, d1), self.p(u0, v1, d0)], c_side)
            self.B.quad(mat, [self.p(u1, v0, d1), self.p(u1, v0, d0), self.p(u1, v1, d0), self.p(u1, v1, d1)], c_side)
        if top:
            self.B.quad(mat, [self.p(u0, v1, d1), self.p(u1, v1, d1), self.p(u1, v1, d0), self.p(u0, v1, d0)], col)
        if bottom:
            c_bot = mul(col, 0.78) if isinstance(col[0], (int, float)) else col
            self.B.quad(mat, [self.p(u0, v0, d0), self.p(u1, v0, d0), self.p(u1, v0, d1), self.p(u0, v0, d1)], c_bot)

    def holes(self, mat: str, u0: float, u1: float, v0: float, v1: float, openings,
              reveal: float = 0.16, col=WHITE, grime: bool = True):
        """Build a solid wall with true recessed rectangular openings [(a, b, va, vb), ...] and side/top/bottom reveals."""
        us = sorted({u0, u1} | {x for op in openings for x in (op[0], op[1]) if u0 < x < u1})
        vs = sorted({v0, v1} | {y for op in openings for y in (op[2], op[3]) if v0 < y < v1})
        for i in range(len(us) - 1):
            ua, ub = us[i], us[i + 1]
            um = (ua + ub) * 0.5
            for j in range(len(vs) - 1):
                va, vb = vs[j], vs[j + 1]
                vm = (va + vb) * 0.5
                if any(op[0] <= um <= op[1] and op[2] <= vm <= op[3] for op in openings):
                    continue
                self.q(mat, ua, ub, va, vb, 0.0, col, grime=(grime and va <= v0 + 0.5))
        c_rev = mul(col, 0.86) if isinstance(col[0], (int, float)) else col
        for a, b_u, va, vb in openings:
            # Left & right reveals
            self.B.quad(mat, [self.p(a, va, -reveal), self.p(a, va, 0.0), self.p(a, vb, 0.0), self.p(a, vb, -reveal)], c_rev)
            self.B.quad(mat, [self.p(b_u, va, 0.0), self.p(b_u, va, -reveal), self.p(b_u, vb, -reveal), self.p(b_u, vb, 0.0)], c_rev)
            # Head soffit & sill reveal
            self.B.quad(mat, [self.p(a, vb, -reveal), self.p(b_u, vb, -reveal), self.p(b_u, vb, 0.0), self.p(a, vb, 0.0)], mul(col, 0.78))
            self.B.quad(mat, [self.p(a, va, 0.0), self.p(b_u, va, 0.0), self.p(b_u, va, -reveal), self.p(a, va, -reveal)], mul(col, 0.94))


# =============================================================================
# 3. SHARED ARCHITECTURAL COMPONENTS (AWNINGS, LAMPS, RACKS, HVAC, METERS)
# =============================================================================

def add_striped_awning(B: HeroBuilder, mat_fab: str, mat_met: str, w: Wall,
                       u0: float, u1: float, v_top: float, out: float = 1.12, drop: float = 0.62,
                       col1=BS_HOP_GREEN, col2=CREAM, stripes: int = 8, scallops: bool = True):
    """3D sloped striped canvas awning with scalloped valance, side gussets & steel tie rods."""
    v_bot = v_top - drop
    du = (u1 - u0) / stripes
    for i in range(stripes):
        a = u0 + i * du
        b = a + du
        c = col1 if i % 2 == 0 else col2
        # Sloped roof strip
        B.quad(mat_fab, [w.p(a, v_bot, out), w.p(b, v_bot, out), w.p(b, v_top, 0.04), w.p(a, v_top, 0.04)], c)
        # Underside
        B.quad(mat_fab, [w.p(b, v_bot, out), w.p(a, v_bot, out), w.p(a, v_top, 0.04), w.p(b, v_top, 0.04)], mul(c, 0.72))
        # Valance flap with gentle scallop drop
        val_h = 0.22 if (not scallops or i % 2 == 0) else 0.16
        B.quad(mat_fab, [w.p(a, v_bot - val_h, out), w.p(b, v_bot - val_h, out),
                         w.p(b, v_bot, out), w.p(a, v_bot, out)], c)
        B.quad(mat_fab, [w.p(b, v_bot - val_h, out), w.p(a, v_bot - val_h, out),
                         w.p(a, v_bot, out), w.p(b, v_bot, out)], mul(c, 0.70))
    # Triangular side gussets
    B.face(mat_fab, [w.p(u0, v_bot, 0.04), w.p(u0, v_bot, out), w.p(u0, v_top, 0.04)],
           [(0.0, 0.0), (1.0, 0.0), (0.0, 1.0)], mul(col1, 0.88))
    B.face(mat_fab, [w.p(u1, v_bot, out), w.p(u1, v_bot, 0.04), w.p(u1, v_top, 0.04)],
           [(1.0, 0.0), (0.0, 0.0), (0.0, 1.0)], mul(col1, 0.88))
    # Front steel bar + wall mounting bar + 2 diagonal tie-rods
    B.cyl(mat_met, w.p(u0, v_bot, out - 0.02), w.p(u1, v_bot, out - 0.02), 0.018, 0.018, 6, IRON_BLACK)
    B.cyl(mat_met, w.p(u0, v_top, 0.05), w.p(u1, v_top, 0.05), 0.020, 0.020, 6, IRON_BLACK)
    for ut in (u0 + 0.35, u1 - 0.35):
        B.cyl(mat_met, w.p(ut, v_bot + 0.06, out * 0.78), w.p(ut, v_top + 0.28, 0.04), 0.012, 0.012, 5, IRON_BLACK)


def add_gooseneck_lamp(B: HeroBuilder, mat_met: str, mat_sig: str, w: Wall,
                       u: float, v: float, d_wall: float, uv_glow, shade_col=IRON_BLACK):
    """Curved industrial gooseneck sign lamp with domed shade & glowing bulb."""
    p0 = w.p(u, v, d_wall)
    p1 = w.p(u, v + 0.14, d_wall + 0.24)
    p2 = w.p(u, v + 0.16, d_wall + 0.44)
    p3 = w.p(u, v + 0.04, d_wall + 0.50)
    B.cyl(mat_met, p0, p1, 0.014, 0.014, 6, shade_col)
    B.cyl(mat_met, p1, p2, 0.014, 0.014, 6, shade_col)
    B.cyl(mat_met, p2, p3, 0.014, 0.014, 6, shade_col)
    # Conical barn shade
    B.cyl(mat_met, w.p(u, v - 0.06, d_wall + 0.50), p3, 0.14, 0.04, 10, shade_col, cap_top=True, cap_bot=False)
    # Glowing bulb underneath
    B.sphere(mat_sig, w.p(u, v - 0.07, d_wall + 0.50), 0.055, seg_u=8, seg_v=4, col=WHITE, uv_box=uv_glow)


def add_pendant_globe(B: HeroBuilder, mat_met: str, mat_sig: str, pos, ceil_y: float, r: float, uv_glow):
    """Hanging interior pendant lamp cord + glowing glass globe."""
    B.cyl(mat_met, (pos[0], pos[1] + r * 0.9, pos[2]), (pos[0], ceil_y, pos[2]), 0.010, 0.010, 5, IRON_BLACK)
    B.cyl(mat_met, (pos[0], pos[1] + r * 0.78, pos[2]), (pos[0], pos[1] + r * 1.12, pos[2]), 0.04, 0.025, 6, BRASS)
    B.sphere(mat_sig, pos, r, seg_u=8, seg_v=5, col=WHITE, uv_box=uv_glow)


def add_bike_rack(B: HeroBuilder, mat_met: str, x: float, z: float, yaw: float = 0.0):
    """Portland black powder-coated U-shaped staple bike rack bolted to concrete sidewalk."""
    y = dem(x, z) + WALK_LIFT
    R = rot_y_mat(yaw)
    pt = lambda lx, ly, lz: vadd((x, y, z), mat_mul_v(R, (lx, ly, lz)))
    for sx in (-0.34, 0.34):
        B.box(mat_met, pt(sx, 0.015, 0.0), (0.14, 0.03, 0.14), IRON_BLACK, yaw=yaw, skip="b")
        B.cyl(mat_met, pt(sx, 0.03, 0.0), pt(sx, 0.72, 0.0), 0.024, 0.024, 8, IRON_BLACK, cap_top=False)
    B.cyl(mat_met, pt(-0.34, 0.72, 0.0), pt(-0.24, 0.84, 0.0), 0.024, 0.024, 8, IRON_BLACK, cap_top=False)
    B.cyl(mat_met, pt(-0.24, 0.84, 0.0), pt(0.24, 0.84, 0.0), 0.024, 0.024, 8, IRON_BLACK, cap_top=False)
    B.cyl(mat_met, pt(0.24, 0.84, 0.0), pt(0.34, 0.72, 0.0), 0.024, 0.024, 8, IRON_BLACK, cap_top=False)
    B.prop_box((x, y + 0.44, z), (0.78, 0.88, 0.24), yaw=yaw)


def add_hvac(B: HeroBuilder, mat_met: str, x: float, z: float, roof_y: float, sx: float, sz: float, h: float = 0.85):
    """Rooftop HVAC packaged unit with curb, louver grille & fan shroud."""
    B.box(mat_met, (x, roof_y + 0.09, z), (sx + 0.12, 0.18, sz + 0.12), CHARCOAL, skip="b")
    B.box(mat_met, (x, roof_y + 0.18 + h * 0.5, z), (sx, h, sz), GALV, skip="b")
    B.box(mat_met, (x, roof_y + 0.18 + h + 0.03, z), (sx + 0.06, 0.06, sz + 0.06), CHARCOAL, skip="b")
    B.cyl(mat_met, (x + sx * 0.22, roof_y + 0.18 + h, z), (x + sx * 0.22, roof_y + 0.18 + h + 0.16, z),
          min(sx, sz) * 0.28, min(sx, sz) * 0.26, 10, IRON_BLACK)


def add_skylight(B: HeroBuilder, mat_met: str, mat_glass: str, x: float, z: float, roof_y: float, sx: float, sz: float):
    B.box(mat_met, (x, roof_y + 0.16, z), (sx, 0.32, sz), CHARCOAL, skip="bt")
    B.quad(mat_glass, [
        (x - sx * 0.48, roof_y + 0.33, z + sz * 0.48),
        (x + sx * 0.48, roof_y + 0.33, z + sz * 0.48),
        (x + sx * 0.48, roof_y + 0.33, z - sz * 0.48),
        (x - sx * 0.48, roof_y + 0.33, z - sz * 0.48),
    ], GLASS_CLEAR)


def add_utility_service(B: HeroBuilder, mat_met: str, w: Wall, u: float, fl: float, top_y: float):
    """Galvanized electrical conduit, meter box & downspout on rear/side service walls."""
    w.b(mat_met, u - 0.18, u + 0.18, fl + 1.05, fl + 1.62, 0.0, 0.16, GALV)
    B.cyl(mat_met, w.p(u, fl + 1.62, 0.06), w.p(u, top_y - 0.15, 0.06), 0.028, 0.028, 6, GALV)
    B.cyl(mat_met, w.p(u + 0.55, fl - 0.5, 0.07), w.p(u + 0.55, top_y - 0.05, 0.07), 0.045, 0.045, 8, CHARCOAL)


# =============================================================================
# 4. HERO 1 GEOMETRY — BELMONT STATION (4500 SE STARK ST, 1S2E06BB-2000-B1)
# =============================================================================

BS_UV = {
    "MAIN_FASCIA":    (0.02, 0.84, 0.98, 0.98),   # BELMONT STATION • BIERCAFE & BOTTLE SHOP
    "WEST_FASCIA":    (0.02, 0.69, 0.98, 0.82),   # BIERCAFE • 30+ TAPS • 1,400+ BOTTLES
    "CHAMFER_SIGN":   (0.02, 0.50, 0.46, 0.67),   # BELMONT STATION + HOPS CREST + 4500
    "BLADE_SIGN":     (0.48, 0.46, 0.66, 0.67),   # Double-sided projecting blade sign
    "OPEN_NEON":      (0.68, 0.54, 0.98, 0.67),   # Glowing red/amber OPEN + BEER neon
    "DRAFT_BOARD":    (0.68, 0.28, 0.98, 0.52),   # Lit Biercafe chalkboard draft list
    "COOLER_WALL":    (0.02, 0.14, 0.66, 0.44),   # Lit craft-beer cooler wall (bottles & cans!)
    "SANDWICH_BOARD": (0.68, 0.12, 0.86, 0.26),   # A-frame sidewalk chalkboard
    "ADDR_PLAQUE":    (0.87, 0.14, 0.98, 0.26),   # 4500 SE STARK plaque
    "SW_WARM":        (0.02, 0.02, 0.22, 0.11),   # Warm Edison / pendant glow
    "SW_AMBER":       (0.24, 0.02, 0.44, 0.11),   # Amber beer / tap glow
    "SW_COOL":        (0.46, 0.02, 0.66, 0.11),   # Cool white cooler interior LED
    "SW_GREEN":       (0.68, 0.02, 0.82, 0.11),   # Hop-green accent glow
    "SW_RED":         (0.84, 0.02, 0.98, 0.11),   # Warm red neon glow
}


def build_belmont_station_geometry(fp_data: dict):
    """Build exact 1:1 Godot world-space Belmont Station (4500 SE Stark St) geometry & markers."""
    pts = fp_data["pts"]
    # Surveyed vertices (clockwise around exterior when viewed from +Y? Check order from geojson):
    # v0=(503.968,-952.280) NE, v1=(490.745,-952.208) NW_N, v2=(488.740,-950.081) NW_W,
    # v3=(488.690,-931.258) SW_MAIN, v4=(495.449,-931.281) SW_IN, v5=(495.450,-924.418) SW_S,
    # v6=(503.796,-924.433) SE, v7=(503.871,-931.363) E_MID
    xs = [p[0] for p in pts]
    zs = [p[1] for p in pts]
    min_x, max_x = min(xs), max(xs)
    min_z, max_z = min(zs), max(zs)

    # Identify the 8 canonical corner points directly from surveyed ring
    p_ne = min(pts, key=lambda p: (max_x - p[0]) + (p[1] - min_z))
    p_nwn = min(pts, key=lambda p: abs(p[1] - min_z) + abs(p[0] - (min_x + 2.0)))
    p_nww = min(pts, key=lambda p: abs(p[0] - min_x) + abs(p[1] - (min_z + 2.2)))
    p_swm = min(pts, key=lambda p: abs(p[0] - min_x) + abs(p[1] - (max_z - 6.8)))
    p_swin = min(pts, key=lambda p: abs(p[0] - (min_x + 6.75)) + abs(p[1] - (max_z - 6.8)))
    p_sws = min(pts, key=lambda p: abs(p[0] - (min_x + 6.75)) + abs(p[1] - max_z))
    p_se = min(pts, key=lambda p: (max_x - p[0]) + (max_z - p[1]))

    dems = [dem(x, z) for x, z in pts]
    min_dem = min(dems)
    BOT = min_dem - BURIAL_DEPTH  # ~56.76m (>= 1.15m below lowest DEM!)
    FL = 59.02                    # Main bottle shop & Biercafe floor level
    EAVE = FL + 4.05              # 63.07m
    PARAPET = FL + 4.86           # 63.88m
    PARAPET_HI = FL + 5.34        # 64.36m (stepped NW corner pediment)
    ROOF_Y = FL + 4.18            # 63.20m
    PATIO_Y = dem(min_x + 3.2, max_z - 3.4) + 0.16  # ~58.26m wooden beer-garden deck

    B = HeroBuilder({
        "BS_DarkBrick": 1.0 / 2.6,
        "BS_Stucco":    1.0 / 2.4,
        "BS_Cedar":     1.0 / 1.8,
        "BS_Concrete":  1.0 / 3.0,
        "BS_Metal":     1.0 / 1.5,
    }, seed=4500)

    # =========================================================================
    # 1. NORTH FACADE ALONG SE STARK ST (p_ne -> p_nwn: outward normal faces NORTH -Z!)
    # =========================================================================
    B.set_obj("BS_MainShell")
    w_n = Wall(B, p_ne, p_nwn)  # u=0 at NE, u=L (~13.22m) at NW chamfer; n points NORTH (-Z)
    sill_n = FL + 0.68
    head_n = FL + 3.02
    trans_n = FL + 2.38
    openings_n = [
        (0.75, 4.35, sill_n, head_n),   # East bottle shop display window
        (4.95, 8.55, sill_n, head_n),   # Center bottle shop display window
        (9.15, 12.55, sill_n, head_n),  # West bottle shop display window
    ]
    w_n.holes("BS_DarkBrick", 0.0, w_n.L, BOT, PARAPET, openings_n, reveal=0.20, col=BS_DARK_BRICK)
    # Stepped corner pediment on west end of north facade
    w_n.b("BS_DarkBrick", w_n.L - 4.4, w_n.L + 0.02, PARAPET, PARAPET_HI, -0.24, 0.04, BS_DARK_BRICK, top=True)
    # Foundation concrete plinth skirt along Stark St
    w_n.b("BS_Concrete", -0.02, w_n.L + 0.02, BOT, FL + 0.14, -0.04, 0.05, CONCRETE_C, top=True)
    # Raised brick pilasters between window bays
    for pu0, pu1 in ((0.0, 0.62), (4.42, 4.88), (8.62, 9.08), (12.62, w_n.L)):
        w_n.b("BS_DarkBrick", pu0, pu1, FL + 0.14, PARAPET - 0.18, 0.0, 0.09, mul(BS_DARK_BRICK, 0.90), top=True)
    # Limestone belt course + corbeled brick dentil cornice + metal parapet coping
    w_n.b("BS_Stucco", -0.02, w_n.L + 0.02, head_n + 0.04, head_n + 0.18, 0.0, 0.13, BS_TRIM_TAN)
    w_n.b("BS_Stucco", -0.02, w_n.L + 0.02, PARAPET - 0.24, PARAPET - 0.06, 0.0, 0.15, BS_TRIM_TAN)
    for du in [0.25 + k * 0.44 for k in range(int((w_n.L - 0.5) / 0.44))]:
        w_n.b("BS_DarkBrick", du, du + 0.18, PARAPET - 0.40, PARAPET - 0.24, 0.0, 0.10, BS_DARK_BRICK)
    w_n.b("BS_Metal", -0.04, w_n.L - 4.38, PARAPET - 0.02, PARAPET + 0.08, -0.32, 0.12, IRON_BLACK)
    w_n.b("BS_Metal", w_n.L - 4.44, w_n.L + 0.04, PARAPET_HI - 0.02, PARAPET_HI + 0.08, -0.32, 0.12, IRON_BLACK)

    # Storefront glazing, mullions, sills & awnings on North Stark St facade
    for a, b_u, va, vb in openings_n:
        w_n.b("BS_Stucco", a - 0.06, b_u + 0.06, va - 0.10, va, -0.18, 0.10, BS_TRIM_TAN)
        w_n.b("BS_Metal", a, a + 0.07, va, vb, -0.18, 0.03, DARK_BRONZE, top=False)
        w_n.b("BS_Metal", b_u - 0.07, b_u, va, vb, -0.18, 0.03, DARK_BRONZE, top=False)
        w_n.b("BS_Metal", a, b_u, va, va + 0.06, -0.18, 0.03, DARK_BRONZE, ends=False)
        w_n.b("BS_Metal", a, b_u, trans_n - 0.04, trans_n + 0.04, -0.18, 0.03, DARK_BRONZE, ends=False)
        w_n.b("BS_Metal", a, b_u, vb - 0.06, vb, -0.18, 0.03, DARK_BRONZE, ends=False)
        um = (a + b_u) * 0.5
        w_n.b("BS_Metal", um - 0.028, um + 0.028, va + 0.06, vb - 0.06, -0.14, 0.02, DARK_BRONZE, top=False)
        w_n.q("BS_Glass", a + 0.07, b_u - 0.07, va + 0.06, trans_n - 0.04, -0.06, GLASS_CLEAR)
        w_n.q("BS_Glass", a + 0.07, b_u - 0.07, trans_n + 0.04, vb - 0.06, -0.06, GLASS_CLEAR)
        add_striped_awning(B, "BS_Stucco", "BS_Metal", w_n, a - 0.06, b_u + 0.06,
                           trans_n + 0.08, out=1.08, drop=0.56, col1=BS_HOP_GREEN, col2=CREAM, stripes=8)

    # BOLD ILLUMINATED FASCIA SIGNBOARD: "BELMONT STATION • BIERCAFE & BOTTLE SHOP"
    B.set_obj("BS_SignageAndAwnings")
    w_n.b("BS_Metal", 0.68, w_n.L - 0.58, head_n + 0.28, head_n + 1.24, 0.02, 0.19, IRON_BLACK)
    w_n.q("BS_Signage", 0.76, w_n.L - 0.66, head_n + 0.34, head_n + 1.18, 0.198, WHITE, BS_UV["MAIN_FASCIA"])
    for gx in (1.6, 4.1, 6.6, 9.1, 11.6):
        add_gooseneck_lamp(B, "BS_Metal", "BS_Signage", w_n, gx, head_n + 1.30, 0.04, BS_UV["SW_WARM"])
    # Glowing OPEN + BEER neon hanging inside west Stark St bottle-shop window
    w_n.q("BS_Signage", 9.55, 11.15, trans_n - 0.68, trans_n - 0.14, -0.22, WHITE, BS_UV["OPEN_NEON"])

    # =========================================================================
    # 2. 45-DEG CHAMFERED CORNER ENTRANCE (p_nwn -> p_nww: faces NW toward 45th & Stark!)
    # =========================================================================
    B.set_obj("BS_MainShell")
    w_ch = Wall(B, p_nwn, p_nww)  # L ~ 2.92m
    door_u0, door_u1 = 0.42, w_ch.L - 0.42
    w_ch.holes("BS_DarkBrick", 0.0, w_ch.L, BOT, PARAPET_HI, [(door_u0, door_u1, FL, head_n)], reveal=0.42, col=BS_DARK_BRICK)
    w_ch.b("BS_Concrete", -0.02, w_ch.L + 0.02, BOT, FL + 0.04, -0.45, 0.06, CONCRETE_C, top=True)
    w_ch.b("BS_Stucco", -0.02, w_ch.L + 0.02, head_n + 0.04, head_n + 0.18, 0.0, 0.14, BS_TRIM_TAN)
    w_ch.b("BS_Stucco", -0.02, w_ch.L + 0.02, PARAPET_HI - 0.24, PARAPET_HI - 0.06, 0.0, 0.16, BS_TRIM_TAN)
    w_ch.b("BS_Metal", -0.04, w_ch.L + 0.04, PARAPET_HI - 0.02, PARAPET_HI + 0.08, -0.32, 0.14, IRON_BLACK)

    # Recessed double wood-and-glass bottle-shop corner doors with brass pulls & transom
    d_recess = -0.38
    mid_d = (door_u0 + door_u1) * 0.5
    w_ch.b("BS_Metal", door_u0, door_u1, trans_n - 0.04, trans_n + 0.05, d_recess - 0.04, 0.03, DARK_BRONZE)
    w_ch.q("BS_Glass", door_u0 + 0.06, door_u1 - 0.06, trans_n + 0.05, head_n - 0.05, d_recess + 0.02, GLASS_CLEAR)
    for da, db in ((door_u0 + 0.04, mid_d - 0.02), (mid_d + 0.02, door_u1 - 0.04)):
        w_ch.b("BS_Cedar", da, da + 0.11, FL, trans_n - 0.04, d_recess - 0.03, d_recess + 0.04, BS_MAHOGANY, top=False)
        w_ch.b("BS_Cedar", db - 0.11, db, FL, trans_n - 0.04, d_recess - 0.03, d_recess + 0.04, BS_MAHOGANY, top=False)
        w_ch.b("BS_Cedar", da, db, FL, FL + 0.42, d_recess - 0.03, d_recess + 0.04, BS_MAHOGANY)
        w_ch.b("BS_Cedar", da, db, trans_n - 0.14, trans_n - 0.04, d_recess - 0.03, d_recess + 0.04, BS_MAHOGANY)
        w_ch.q("BS_Glass", da + 0.11, db - 0.11, FL + 0.42, trans_n - 0.14, d_recess + 0.01, GLASS_CLEAR)
    for sgn in (-1.0, 1.0):
        B.cyl("BS_Metal", w_ch.p(mid_d + sgn * 0.11, FL + 0.90, d_recess + 0.09),
              w_ch.p(mid_d + sgn * 0.11, FL + 1.28, d_recess + 0.09), 0.016, 0.016, 6, BRASS)
    # Corner entry sign & burgundy awning & address plaque
    B.set_obj("BS_SignageAndAwnings")
    w_ch.b("BS_Metal", 0.18, w_ch.L - 0.18, head_n + 0.28, PARAPET_HI - 0.34, 0.02, 0.18, IRON_BLACK)
    w_ch.q("BS_Signage", 0.24, w_ch.L - 0.24, head_n + 0.34, PARAPET_HI - 0.40, 0.19, WHITE, BS_UV["CHAMFER_SIGN"])
    add_gooseneck_lamp(B, "BS_Metal", "BS_Signage", w_ch, w_ch.L * 0.30, PARAPET_HI - 0.28, 0.04, BS_UV["SW_WARM"])
    add_gooseneck_lamp(B, "BS_Metal", "BS_Signage", w_ch, w_ch.L * 0.70, PARAPET_HI - 0.28, 0.04, BS_UV["SW_WARM"])
    add_striped_awning(B, "BS_Stucco", "BS_Metal", w_ch, 0.12, w_ch.L - 0.12,
                       head_n + 0.02, out=1.18, drop=0.52, col1=BS_BURGUNDY, col2=CREAM, stripes=6)
    w_ch.q("BS_Signage", 0.06, 0.38, FL + 1.48, FL + 1.80, 0.03, WHITE, BS_UV["ADDR_PLAQUE"])

    # =========================================================================
    # 3. WEST FACADE ALONG SE 45TH AVE (p_nww -> p_swm: faces WEST -X!)
    # =========================================================================
    B.set_obj("BS_MainShell")
    w_w = Wall(B, p_nww, p_swm)  # L ~ 18.82m; u=0 near Stark, u=18.82 at beer-garden corner
    openings_w = [
        (0.95, 4.65, sill_n, head_n),     # North bottle-shop window on 45th
        (5.45, 9.15, sill_n, head_n),     # Mid bottle-shop window on 45th
        (10.05, 13.75, sill_n, head_n),   # Biercafe taproom window 1
        (14.55, 17.85, sill_n, head_n),   # Biercafe taproom window 2
    ]
    w_w.holes("BS_DarkBrick", 0.0, w_w.L, BOT, PARAPET, openings_w, reveal=0.20, col=BS_DARK_BRICK)
    w_w.b("BS_DarkBrick", -0.02, 4.80, PARAPET, PARAPET_HI, -0.24, 0.04, BS_DARK_BRICK, top=True)
    # Stepped concrete foundation plinth along sloping 45th Ave
    w_w.b("BS_Concrete", -0.02, w_w.L + 0.02, BOT, FL + 0.10, -0.04, 0.06, CONCRETE_C, top=True)
    for pu0, pu1 in ((0.0, 0.80), (4.78, 5.32), (9.28, 9.92), (13.88, 14.42), (17.98, w_w.L)):
        w_w.b("BS_DarkBrick", pu0, pu1, FL + 0.10, PARAPET - 0.18, 0.0, 0.09, mul(BS_DARK_BRICK, 0.90), top=True)
    w_w.b("BS_Stucco", -0.02, w_w.L + 0.02, head_n + 0.04, head_n + 0.18, 0.0, 0.13, BS_TRIM_TAN)
    w_w.b("BS_Stucco", -0.02, w_w.L + 0.02, PARAPET - 0.24, PARAPET - 0.06, 0.0, 0.15, BS_TRIM_TAN)
    for du in [0.30 + k * 0.46 for k in range(int((w_w.L - 0.6) / 0.46))]:
        w_w.b("BS_DarkBrick", du, du + 0.18, PARAPET - 0.40, PARAPET - 0.24, 0.0, 0.10, BS_DARK_BRICK)
    w_w.b("BS_Metal", -0.04, 4.84, PARAPET_HI - 0.02, PARAPET_HI + 0.08, -0.32, 0.12, IRON_BLACK)
    w_w.b("BS_Metal", 4.80, w_w.L + 0.04, PARAPET - 0.02, PARAPET + 0.08, -0.32, 0.12, IRON_BLACK)

    for idx, (a, b_u, va, vb) in enumerate(openings_w):
        w_w.b("BS_Stucco", a - 0.06, b_u + 0.06, va - 0.10, va, -0.18, 0.10, BS_TRIM_TAN)
        w_w.b("BS_Metal", a, a + 0.07, va, vb, -0.18, 0.03, DARK_BRONZE, top=False)
        w_w.b("BS_Metal", b_u - 0.07, b_u, va, vb, -0.18, 0.03, DARK_BRONZE, top=False)
        w_w.b("BS_Metal", a, b_u, va, va + 0.06, -0.18, 0.03, DARK_BRONZE, ends=False)
        w_w.b("BS_Metal", a, b_u, trans_n - 0.04, trans_n + 0.04, -0.18, 0.03, DARK_BRONZE, ends=False)
        w_w.b("BS_Metal", a, b_u, vb - 0.06, vb, -0.18, 0.03, DARK_BRONZE, ends=False)
        um = (a + b_u) * 0.5
        w_w.b("BS_Metal", um - 0.028, um + 0.028, va + 0.06, vb - 0.06, -0.14, 0.02, DARK_BRONZE, top=False)
        w_w.q("BS_Glass", a + 0.07, b_u - 0.07, va + 0.06, trans_n - 0.04, -0.06, GLASS_CLEAR)
        w_w.q("BS_Glass", a + 0.07, b_u - 0.07, trans_n + 0.04, vb - 0.06, -0.06, GLASS_CLEAR)
        aw_c1 = BS_HOP_GREEN if idx < 2 else BS_BURGUNDY
        add_striped_awning(B, "BS_Stucco", "BS_Metal", w_w, a - 0.06, b_u + 0.06,
                           trans_n + 0.08, out=1.06, drop=0.56, col1=aw_c1, col2=CREAM, stripes=8)

    # West 45th Ave Biercafe Fascia Signboard + Projecting Illuminated Blade Sign
    B.set_obj("BS_SignageAndAwnings")
    w_w.b("BS_Metal", 5.20, 17.60, head_n + 0.28, head_n + 1.22, 0.02, 0.18, IRON_BLACK)
    w_w.q("BS_Signage", 5.28, 17.52, head_n + 0.34, head_n + 1.16, 0.19, WHITE, BS_UV["WEST_FASCIA"])
    for gx in (6.4, 9.0, 11.4, 13.8, 16.4):
        add_gooseneck_lamp(B, "BS_Metal", "BS_Signage", w_w, gx, head_n + 1.28, 0.04, BS_UV["SW_WARM"])

    # Double-sided projecting illuminated blade sign at u=9.6m on SE 45th Ave
    bu = 9.60
    by0, by1 = FL + 2.85, FL + 4.35
    B.box("BS_Metal", w_w.p(bu, (by0 + by1) * 0.5, 0.62), (0.98, by1 - by0, 0.14), IRON_BLACK)
    B.quad("BS_Signage", [w_w.p(bu - 0.075, by0 + 0.06, 0.18), w_w.p(bu - 0.075, by0 + 0.06, 1.06),
                          w_w.p(bu - 0.075, by1 - 0.06, 1.06), w_w.p(bu - 0.075, by1 - 0.06, 0.18)],
           WHITE, BS_UV["BLADE_SIGN"])
    B.quad("BS_Signage", [w_w.p(bu + 0.075, by0 + 0.06, 1.06), w_w.p(bu + 0.075, by0 + 0.06, 0.18),
                          w_w.p(bu + 0.075, by1 - 0.06, 0.18), w_w.p(bu + 0.075, by1 - 0.06, 1.06)],
           WHITE, BS_UV["BLADE_SIGN"])
    B.cyl("BS_Metal", w_w.p(bu, by1 - 0.12, 0.02), w_w.p(bu, by1 - 0.12, 1.15), 0.022, 0.022, 6, IRON_BLACK)
    B.cyl("BS_Metal", w_w.p(bu, by0 + 0.12, 0.02), w_w.p(bu, by0 + 0.12, 1.15), 0.022, 0.022, 6, IRON_BLACK)

    # =========================================================================
    # 4. SW BEER-GARDEN NOTCH WALLS (p_swm -> p_swin south wall, p_swin -> p_sws west wall)
    # =========================================================================
    B.set_obj("BS_MainShell")
    # South wall of main building facing into the beer garden
    w_pg_n = Wall(B, p_swm, p_swin)  # L ~ 6.76m; n points SOUTH (+Z) into patio!
    w_pg_n.holes("BS_DarkBrick", 0.0, w_pg_n.L, BOT, PARAPET, [
        (1.05, 3.35, sill_n, head_n),   # Patio viewing window into Biercafe
        (4.15, 5.85, FL, head_n),       # Biercafe patio French double doors!
    ], reveal=0.20, col=BS_DARK_BRICK)
    w_pg_n.b("BS_Concrete", -0.02, w_pg_n.L + 0.02, BOT, FL + 0.06, -0.04, 0.05, CONCRETE_C, top=True)
    w_pg_n.b("BS_Stucco", -0.02, w_pg_n.L + 0.02, PARAPET - 0.22, PARAPET - 0.05, 0.0, 0.12, BS_TRIM_TAN)
    w_pg_n.b("BS_Metal", -0.04, w_pg_n.L + 0.04, PARAPET - 0.02, PARAPET + 0.08, -0.32, 0.10, IRON_BLACK)
    # Patio window & French doors
    w_pg_n.b("BS_Metal", 1.05, 3.35, sill_n, sill_n + 0.06, -0.18, 0.04, DARK_BRONZE)
    w_pg_n.q("BS_Glass", 1.12, 3.28, sill_n + 0.06, head_n - 0.06, -0.06, GLASS_CLEAR)
    w_pg_n.b("BS_Cedar", 4.15, 5.85, FL, FL + 0.36, -0.16, -0.08, BS_MAHOGANY)
    w_pg_n.q("BS_Glass", 4.22, 5.78, FL + 0.36, head_n - 0.08, -0.11, GLASS_CLEAR)
    w_pg_n.b("BS_Metal", 4.98, 5.02, FL, head_n - 0.08, -0.14, -0.06, DARK_BRONZE)
    add_striped_awning(B, "BS_Stucco", "BS_Metal", w_pg_n, 0.90, 6.00,
                       head_n + 0.12, out=1.45, drop=0.52, col1=BS_HOP_GREEN, col2=CREAM, stripes=10)

    # West wall of south wing facing into the beer garden
    w_pg_e = Wall(B, p_swin, p_sws)  # L ~ 6.86m; n points WEST (-X) into patio!
    w_pg_e.holes("BS_DarkBrick", 0.0, w_pg_e.L, BOT, PARAPET - 0.30, [
        (1.20, 5.40, sill_n, head_n - 0.15),  # Long roll-up / patio taproom window
    ], reveal=0.18, col=BS_DARK_BRICK)
    w_pg_e.b("BS_Concrete", -0.02, w_pg_e.L + 0.02, BOT, FL + 0.06, -0.04, 0.05, CONCRETE_C, top=True)
    w_pg_e.b("BS_Metal", -0.04, w_pg_e.L + 0.04, PARAPET - 0.32, PARAPET - 0.22, -0.30, 0.10, IRON_BLACK)
    w_pg_e.b("BS_Cedar", 1.15, 5.45, sill_n - 0.10, sill_n + 0.02, -0.16, 0.28, BS_CEDAR)  # Outdoor drink ledge!
    w_pg_e.q("BS_Glass", 1.26, 5.34, sill_n + 0.02, head_n - 0.20, -0.06, GLASS_CLEAR)
    for mu in (2.55, 3.95):
        w_pg_e.b("BS_Metal", mu - 0.025, mu + 0.025, sill_n + 0.02, head_n - 0.20, -0.12, 0.02, DARK_BRONZE)

    # South & East rear walls
    w_s = Wall(B, p_sws, p_se)  # South rear wall
    w_s.q("BS_DarkBrick", 0.0, w_s.L, BOT, PARAPET - 0.30, 0.0, mul(BS_DARK_BRICK, 0.94), grime=True)
    w_s.b("BS_Metal", -0.04, w_s.L + 0.04, PARAPET - 0.32, PARAPET - 0.22, -0.30, 0.08, IRON_BLACK)
    # Rear keg delivery roll-up door
    w_s.b("BS_Metal", 2.4, 5.2, PATIO_Y, PATIO_Y + 2.55, -0.12, 0.04, SLATE_DARK)
    add_utility_service(B, "BS_Metal", w_s, 6.6, PATIO_Y, PARAPET - 0.35)

    w_e = Wall(B, p_se, p_ne)  # East alley wall (L ~ 27.85m)
    w_e.q("BS_DarkBrick", 0.0, w_e.L, BOT, PARAPET, 0.0, mul(BS_DARK_BRICK, 0.92), grime=True)
    w_e.b("BS_Metal", -0.04, w_e.L + 0.04, PARAPET - 0.02, PARAPET + 0.08, -0.30, 0.08, IRON_BLACK)
    # Rear service door + 3 high clerestory service windows + utility pipes
    w_e.b("BS_Metal", 9.0, 10.1, FL, FL + 2.25, -0.10, 0.05, IRON_BLACK)
    add_utility_service(B, "BS_Metal", w_e, 11.4, FL, PARAPET - 0.10)
    add_utility_service(B, "BS_Metal", w_e, 22.0, FL, PARAPET - 0.10)

    # =========================================================================
    # 5. LIT 3D CRAFT-BEER BOTTLE SHOP & BIERCAFE INTERIORS
    # =========================================================================
    B.set_obj("BS_Interiors")
    # Main interior floor & ceiling spanning inside the footprint
    in_x0, in_x1 = min_x + 0.25, max_x - 0.25
    in_z0, in_z1 = min_z + 0.25, p_swm[1] - 0.25
    B.quad("BS_Concrete", [(in_x0, FL, in_z1), (in_x1, FL, in_z1), (in_x1, FL, in_z0), (in_x0, FL, in_z0)], srgb(168, 152, 134))
    B.quad("BS_Cedar", [(in_x0, EAVE - 0.10, in_z0), (in_x1, EAVE - 0.10, in_z0),
                        (in_x1, EAVE - 0.10, in_z1), (in_x0, EAVE - 0.10, in_z1)], mul(BS_CEDAR, 0.78))

    # Craft-beer refrigerated cooler wall facing North Stark St windows (Z = min_z + 4.2) & West 45th windows (X = min_x + 4.6)
    cooler_z = min_z + 4.4
    B.box("BS_Metal", (min_x + 8.6, FL + 1.35, cooler_z + 0.45), (11.2, 2.70, 0.90), CHARCOAL)
    B.quad("BS_Signage", [(min_x + 14.0, FL + 0.18, cooler_z - 0.01), (min_x + 3.2, FL + 0.18, cooler_z - 0.01),
                          (min_x + 3.2, FL + 2.52, cooler_z - 0.01), (min_x + 14.0, FL + 2.52, cooler_z - 0.01)],
           WHITE, BS_UV["COOLER_WALL"])
    # 7 vertical glass-cooler door frames & stainless handles along north cooler wall
    for k in range(8):
        cx = min_x + 3.2 + k * (10.8 / 7.0)
        B.box("BS_Metal", (cx, FL + 1.35, cooler_z - 0.04), (0.06, 2.40, 0.06), CHROME)

    # 3 wooden retail craft-beer bottle island shelving racks + 3D bottles visible behind Stark St & 45th windows
    for rx in (min_x + 4.8, min_x + 8.4, min_x + 11.8):
        B.box("BS_Cedar", (rx, FL + 0.72, min_z + 2.35), (2.20, 1.44, 0.62), BS_CEDAR)
        # Stepped shelf dividers & colorful 3D bottle/growler rows on top shelf
        for bi, bcol in enumerate((BS_HOP_GREEN, GOLD_ACCENT, BS_BURGUNDY, CREAM, BS_HOP_GREEN, BS_MAHOGANY)):
            bx = rx - 0.88 + bi * 0.35
            B.box("BS_Stucco", (bx, FL + 1.56, min_z + 2.35), (0.24, 0.24, 0.32), bcol)
            B.cyl("BS_Stucco", (bx, FL + 1.68, min_z + 2.32), (bx, FL + 1.92, min_z + 2.32), 0.032, 0.026, 6, bcol)
            B.cyl("BS_Stucco", (bx, FL + 1.92, min_z + 2.32), (bx, FL + 2.00, min_z + 2.32), 0.014, 0.014, 5, bcol)

    # Secondary retail craft-beer rack aisle along SE 45th Ave windows
    for rz in (min_z + 6.4, min_z + 9.8):
        B.box("BS_Cedar", (min_x + 2.25, FL + 0.68, rz), (0.62, 1.36, 2.15), BS_CEDAR)
        for bi, bcol in enumerate((GOLD_ACCENT, BS_HOP_GREEN, BS_BURGUNDY, CREAM, GOLD_ACCENT)):
            bz = rz - 0.80 + bi * 0.40
            B.cyl("BS_Stucco", (min_x + 2.25, FL + 1.36, bz), (min_x + 2.25, FL + 1.62, bz), 0.042, 0.036, 8, bcol)
            B.cyl("BS_Stucco", (min_x + 2.25, FL + 1.62, bz), (min_x + 2.25, FL + 1.72, bz), 0.018, 0.018, 6, bcol)

    # West-facing craft-beer cooler wall inside bottle shop (X = min_x + 4.8, Z = -946..-941)
    B.box("BS_Metal", (min_x + 5.2, FL + 1.35, min_z + 8.5), (0.85, 2.70, 5.4), CHARCOAL)
    B.quad("BS_Signage", [(min_x + 4.76, FL + 0.18, min_z + 5.9), (min_x + 4.76, FL + 0.18, min_z + 11.1),
                          (min_x + 4.76, FL + 2.52, min_z + 11.1), (min_x + 4.76, FL + 2.52, min_z + 5.9)],
           WHITE, BS_UV["COOLER_WALL"])
    for k in range(5):
        cz = min_z + 5.9 + k * (5.2 / 4.0)
        B.box("BS_Metal", (min_x + 4.73, FL + 1.35, cz), (0.06, 2.38, 0.06), CHROME)

    # BIERCAFE TAPROOM BAR (South half: Z = -939..-932) visible from 45th Ave & Patio!
    bar_x = min_x + 4.4
    bar_z0, bar_z1 = p_swm[1] - 7.8, p_swm[1] - 2.2
    # Mahogany bar counter + brass foot rail
    B.box("BS_Cedar", (bar_x, FL + 0.54, (bar_z0 + bar_z1) * 0.5), (0.72, 1.08, bar_z1 - bar_z0), BS_MAHOGANY)
    B.box("BS_Cedar", (bar_x - 0.04, FL + 1.11, (bar_z0 + bar_z1) * 0.5), (0.88, 0.07, bar_z1 - bar_z0 + 0.16), BS_CEDAR)
    B.cyl("BS_Metal", (bar_x - 0.48, FL + 0.22, bar_z0), (bar_x - 0.48, FL + 0.22, bar_z1), 0.022, 0.022, 6, BRASS)
    # Stainless steel 30-tap draft tower + 14 sculpted colorful tap handles!
    B.box("BS_Metal", (bar_x + 0.14, FL + 1.38, (bar_z0 + bar_z1) * 0.5), (0.16, 0.48, 3.2), CHROME)
    for ti in range(14):
        tz = (bar_z0 + bar_z1) * 0.5 - 1.43 + ti * 0.22
        tcol = (GOLD_ACCENT, BS_HOP_GREEN, BS_BURGUNDY, CREAM, BRASS)[ti % 5]
        B.cyl("BS_Stucco", (bar_x + 0.04, FL + 1.48, tz), (bar_x - 0.02, FL + 1.72, tz), 0.020, 0.028, 8, tcol)
    # Glowing DRAFT LIST chalkboard behind bar facing west 45th Ave windows
    B.box("BS_Metal", (bar_x + 1.85, FL + 1.95, (bar_z0 + bar_z1) * 0.5), (0.12, 1.75, 4.4), IRON_BLACK)
    B.quad("BS_Signage", [(bar_x + 1.78, FL + 1.15, bar_z0 + 0.7), (bar_x + 1.78, FL + 1.15, bar_z1 - 0.7),
                          (bar_x + 1.78, FL + 2.75, bar_z1 - 0.7), (bar_x + 1.78, FL + 2.75, bar_z0 + 0.7)],
           WHITE, BS_UV["DRAFT_BOARD"])
    # 6 Biercafe barstools + 2 indoor wooden taproom tables with chairs & pint flights
    for si in range(6):
        sz = bar_z0 + 0.55 + si * 0.90
        B.cyl("BS_Metal", (bar_x - 0.92, FL, sz), (bar_x - 0.92, FL + 0.72, sz), 0.03, 0.03, 8, IRON_BLACK)
        B.cyl("BS_Metal", (bar_x - 0.92, FL + 0.24, sz), (bar_x - 0.92, FL + 0.28, sz), 0.16, 0.16, 8, CHROME)
        B.cyl("BS_Cedar", (bar_x - 0.92, FL + 0.72, sz), (bar_x - 0.92, FL + 0.78, sz), 0.19, 0.19, 10, BS_MAHOGANY)
    for tz in (p_swm[1] - 6.6, p_swm[1] - 3.6):
        tx = min_x + 1.85
        B.box("BS_Cedar", (tx, FL + 0.74, tz), (1.10, 0.06, 0.80), BS_CEDAR)
        B.cyl("BS_Metal", (tx, FL, tz), (tx, FL + 0.74, tz), 0.04, 0.04, 8, IRON_BLACK)
        for sx in (-0.68, 0.68):
            B.box("BS_Cedar", (tx + sx, FL + 0.44, tz), (0.38, 0.05, 0.38), BS_MAHOGANY)
            B.box("BS_Metal", (tx + sx + (0.17 if sx > 0 else -0.17), FL + 0.68, tz), (0.04, 0.48, 0.38), IRON_BLACK)
    # 3 Stainless steel 1/2-barrel craft beer kegs stacked beside Biercafe bar & patio door
    for kx, kz in ((bar_x + 1.35, p_swm[1] - 1.45), (bar_x + 1.85, p_swm[1] - 1.45), (bar_x + 1.60, p_swm[1] - 1.95)):
        B.cyl("BS_Metal", (kx, FL, kz), (kx, FL + 0.60, kz), 0.19, 0.19, 12, CHROME)
        B.cyl("BS_Metal", (kx, FL + 0.16, kz), (kx, FL + 0.20, kz), 0.205, 0.205, 12, GALV)
        B.cyl("BS_Metal", (kx, FL + 0.40, kz), (kx, FL + 0.44, kz), 0.205, 0.205, 12, GALV)
    # Warm Edison pendant lights glowing throughout bottle shop & Biercafe
    for px, pz in (
        (min_x + 3.2, min_z + 1.6), (min_x + 7.0, min_z + 1.6), (min_x + 10.8, min_z + 1.6),
        (min_x + 2.1, min_z + 6.8), (min_x + 2.1, min_z + 11.4),
        (min_x + 2.2, p_swm[1] - 6.2), (min_x + 2.2, p_swm[1] - 3.4),
        (bar_x - 0.1, p_swm[1] - 6.0), (bar_x - 0.1, p_swm[1] - 4.0),
    ):
        add_pendant_globe(B, "BS_Metal", "BS_Signage", (px, FL + 2.72, pz), EAVE - 0.10, 0.15, BS_UV["SW_WARM"])

    # =========================================================================
    # 6. FENCED OUTDOOR WOODEN BEER-GARDEN PATIO (SW Notch: X=[min_x..495.45], Z=[-931.26..-924.42])
    # =========================================================================
    B.set_obj("BS_BeerGarden")
    pg_x0, pg_x1 = min_x + 0.08, p_swin[0] - 0.04
    pg_z0, pg_z1 = p_swm[1] + 0.04, p_sws[1] - 0.08

    # Raised cedar wood beer-garden deck with buried skirt
    B.box("BS_Cedar", ((pg_x0 + pg_x1) * 0.5, PATIO_Y - 0.04, (pg_z0 + pg_z1) * 0.5),
          (pg_x1 - pg_x0, 0.10, pg_z1 - pg_z0), BS_CEDAR, skip="b")
    B.box("BS_Concrete", ((pg_x0 + pg_x1) * 0.5, (BOT + PATIO_Y - 0.08) * 0.5, (pg_z0 + pg_z1) * 0.5),
          (pg_x1 - pg_x0 - 0.04, PATIO_Y - 0.08 - BOT, pg_z1 - pg_z0 - 0.04), CONCRETE_C, skip="t")

    # 3 wooden steps + handrails connecting lower patio deck up to Biercafe patio French doors
    step_x = p_swm[0] + 5.00
    for si in range(3):
        sy = PATIO_Y + (FL - PATIO_Y) * (si + 1) / 3.0
        sz = pg_z0 + 0.92 - si * 0.30
        B.box("BS_Cedar", (step_x, sy - 0.06, sz), (1.85, 0.12, 0.32), BS_CEDAR)
    for rx in (step_x - 0.92, step_x + 0.92):
        B.cyl("BS_Metal", (rx, PATIO_Y, pg_z0 + 1.05), (rx, FL + 0.92, pg_z0 + 0.15), 0.022, 0.022, 6, IRON_BLACK)
        B.cyl("BS_Metal", (rx, PATIO_Y, pg_z0 + 1.05), (rx, PATIO_Y + 0.88, pg_z0 + 1.05), 0.022, 0.022, 6, IRON_BLACK)

    # Horizontal cedar-slat perimeter beer-garden fence (West along 45th Ave + South edge, with gate opening)
    fence_h = 1.24
    # West fence posts & horizontal slats (leave 1.4m entry gate at z = pg_z0 + 1.2..2.6)
    for z_seg0, z_seg1 in ((pg_z0, pg_z0 + 1.15), (pg_z0 + 2.55, pg_z1)):
        B.box("BS_Cedar", (pg_x0 + 0.06, PATIO_Y + fence_h + 0.03, (z_seg0 + z_seg1) * 0.5),
              (0.14, 0.06, z_seg1 - z_seg0 + 0.08), BS_CEDAR_DARK)
        for sh in (0.20, 0.42, 0.64, 0.86, 1.08):
            B.box("BS_Cedar", (pg_x0 + 0.06, PATIO_Y + sh, (z_seg0 + z_seg1) * 0.5),
                  (0.05, 0.15, z_seg1 - z_seg0), BS_CEDAR)
    # South fence horizontal slats
    B.box("BS_Cedar", ((pg_x0 + pg_x1) * 0.5, PATIO_Y + fence_h + 0.03, pg_z1 - 0.06),
          (pg_x1 - pg_x0, 0.06, 0.14), BS_CEDAR_DARK)
    for sh in (0.20, 0.42, 0.64, 0.86, 1.08):
        B.box("BS_Cedar", ((pg_x0 + pg_x1) * 0.5, PATIO_Y + sh, pg_z1 - 0.06),
              (pg_x1 - pg_x0, 0.15, 0.05), BS_CEDAR)

    # Heavy dark-stained timber pergola corner & fence posts (3.15m tall to hold overhead string lights!)
    perg_top = PATIO_Y + 3.15
    perg_posts = [
        (pg_x0 + 0.08, pg_z0 + 0.08),
        (pg_x0 + 0.08, pg_z0 + 2.60),
        (pg_x0 + 0.08, pg_z1 - 0.08),
        ((pg_x0 + pg_x1) * 0.5, pg_z1 - 0.08),
        (pg_x1 - 0.08, pg_z1 - 0.08),
    ]
    for px, pz in perg_posts:
        B.box("BS_Cedar", (px, (PATIO_Y + perg_top) * 0.5, pz), (0.15, perg_top - PATIO_Y, 0.15), BS_CEDAR_DARK)
    # Perimeter pergola header beams + 7 overhead cedar cross-rafters spanning the beer garden!
    B.box("BS_Cedar", (pg_x0 + 0.08, perg_top - 0.08, (pg_z0 + pg_z1) * 0.5), (0.12, 0.18, pg_z1 - pg_z0), BS_CEDAR_DARK)
    B.box("BS_Cedar", ((pg_x0 + pg_x1) * 0.5, perg_top - 0.08, pg_z1 - 0.08), (pg_x1 - pg_x0, 0.18, 0.12), BS_CEDAR_DARK)
    for ri in range(7):
        rz = pg_z0 + 0.55 + ri * ((pg_z1 - pg_z0 - 1.10) / 6.0)
        B.box("BS_Cedar", ((pg_x0 + pg_x1) * 0.5, perg_top + 0.04, rz), (pg_x1 - pg_x0 + 0.18, 0.12, 0.07), BS_CEDAR)

    # 3 Oak Whiskey/Beer Barrel high-top tables along the patio drink ledge & entry gate!
    for bx, bz in ((pg_x0 + 0.72, pg_z0 + 0.72), (pg_x1 - 0.62, pg_z0 + 3.65), (pg_x1 - 0.62, pg_z1 - 0.75)):
        B.cyl("BS_Cedar", (bx, PATIO_Y, bz), (bx, PATIO_Y + 0.45, bz), 0.25, 0.30, 12, BS_CEDAR)
        B.cyl("BS_Cedar", (bx, PATIO_Y + 0.45, bz), (bx, PATIO_Y + 0.90, bz), 0.30, 0.25, 12, BS_CEDAR)
        for hy, hr in ((0.12, 0.27), (0.34, 0.30), (0.56, 0.30), (0.78, 0.27)):
            B.cyl("BS_Metal", (bx, PATIO_Y + hy, bz), (bx, PATIO_Y + hy + 0.035, bz), hr, hr, 12, IRON_BLACK)
        B.cyl("BS_Cedar", (bx, PATIO_Y + 0.90, bz), (bx, PATIO_Y + 0.94, bz), 0.36, 0.36, 12, BS_CEDAR_DARK)

    # 4 Detailed Wooden Beer-Garden Picnic Tables + Beer Pints + 2 Patio Umbrellas!
    def add_picnic_table(tx: float, tz: float, yaw: float = 0.0, umbrella_col=None):
        R = rot_y_mat(yaw)
        pt = lambda lx, ly, lz: vadd((tx, PATIO_Y, tz), mat_mul_v(R, (lx, ly, lz)))
        # Tabletop planks (3 slats)
        for sz in (-0.26, 0.0, 0.26):
            B.box("BS_Cedar", pt(0.0, 0.74, sz), (1.76, 0.05, 0.22), BS_CEDAR, yaw=yaw)
        # Attached side benches
        for bz in (-0.64, 0.64):
            B.box("BS_Cedar", pt(0.0, 0.44, bz), (1.76, 0.045, 0.26), BS_CEDAR, yaw=yaw)
        # Cross support rails & A-frame legs
        for lx in (-0.62, 0.62):
            B.box("BS_Cedar", pt(lx, 0.40, 0.0), (0.07, 0.07, 1.38), BS_CEDAR_DARK, yaw=yaw)
            B.cyl("BS_Cedar", pt(lx, 0.0, -0.52), pt(lx, 0.72, -0.18), 0.045, 0.045, 6, BS_CEDAR_DARK)
            B.cyl("BS_Cedar", pt(lx, 0.0, 0.52), pt(lx, 0.72, 0.18), 0.045, 0.045, 6, BS_CEDAR_DARK)
        # Craft beer pint glasses on table
        for gx, gz in ((-0.32, 0.12), (0.28, -0.14)):
            B.cyl("BS_Signage", pt(gx, 0.77, gz), pt(gx, 0.92, gz), 0.032, 0.042, 6, WHITE, uv_box=BS_UV["SW_AMBER"])
        if umbrella_col is not None:
            B.cyl("BS_Metal", pt(0.0, 0.0, 0.0), pt(0.0, 2.38, 0.0), 0.025, 0.025, 8, IRON_BLACK)
            # 8-sided canvas patio umbrella canopy
            nseg = 8
            r_umb = 1.12
            apex = pt(0.0, 2.46, 0.0)
            rim = [pt(r_umb * math.cos(2 * math.pi * i / nseg), 2.08, r_umb * math.sin(2 * math.pi * i / nseg))
                   for i in range(nseg)]
            for i in range(nseg):
                ni = (i + 1) % nseg
                uc = umbrella_col if i % 2 == 0 else CREAM
                B.face("BS_Stucco", [rim[ni], rim[i], apex], [(0.0, 0.0), (1.0, 0.0), (0.5, 1.0)], uc)
                B.face("BS_Stucco", [rim[i], rim[ni], apex], [(0.0, 0.0), (1.0, 0.0), (0.5, 1.0)], mul(uc, 0.72))
        B.prop_box((tx, PATIO_Y + 0.40, tz), (1.80, 0.80, 1.50), yaw=yaw)

    add_picnic_table(pg_x0 + 1.65, pg_z0 + 4.90, yaw=0.0, umbrella_col=BS_HOP_GREEN)
    add_picnic_table(pg_x0 + 4.45, pg_z0 + 4.90, yaw=0.0, umbrella_col=BS_BURGUNDY)
    add_picnic_table(pg_x0 + 4.45, pg_z0 + 2.45, yaw=0.0, umbrella_col=None)
    add_picnic_table(pg_x0 + 1.65, pg_z0 + 2.45, yaw=math.pi * 0.5, umbrella_col=None)

    # Overhead crisscrossing beer-garden festoon string lights (5 catenary strands x 8 glowing Edison bulbs!)
    strands = [
        ((pg_x0 + 0.12, perg_top - 0.08, pg_z0 + 0.12), (pg_x1 - 0.10, perg_top - 0.05, pg_z1 - 0.12)),
        ((pg_x0 + 0.12, perg_top - 0.08, pg_z1 - 0.12), (pg_x1 - 0.10, perg_top - 0.05, pg_z0 + 0.12)),
        ((pg_x0 + 0.12, perg_top - 0.08, (pg_z0 + pg_z1) * 0.5), (pg_x1 - 0.10, perg_top - 0.05, (pg_z0 + pg_z1) * 0.5)),
        ((pg_x0 + 0.12, perg_top - 0.08, pg_z0 + 1.80), (pg_x1 - 0.10, perg_top - 0.05, pg_z0 + 1.80)),
        ((pg_x0 + 0.12, perg_top - 0.08, pg_z1 - 1.80), (pg_x1 - 0.10, perg_top - 0.05, pg_z1 - 1.80)),
    ]
    for p_a, p_b in strands:
        segs = 8
        pts_s = []
        for i in range(segs + 1):
            t = i / segs
            sag = -0.34 * 4.0 * t * (1.0 - t)
            pts_s.append((
                p_a[0] + (p_b[0] - p_a[0]) * t,
                p_a[1] + (p_b[1] - p_a[1]) * t + sag,
                p_a[2] + (p_b[2] - p_a[2]) * t,
            ))
        for i in range(segs):
            B.cyl("BS_Metal", pts_s[i], pts_s[i + 1], 0.008, 0.008, 4, IRON_BLACK, cap_top=False)
        for i in range(1, segs):
            bp = pts_s[i]
            B.sphere("BS_Signage", (bp[0], bp[1] - 0.06, bp[2]), 0.052, seg_u=6, seg_v=4, col=WHITE, uv_box=BS_UV["SW_WARM"])

    # Cedar planter boxes with evergreen hop/boxwood foliage along beer-garden fence & corner
    for px, pz in ((pg_x0 - 0.34, pg_z0 + 0.60), (pg_x0 - 0.34, pg_z1 - 1.20), (pg_x0 + 3.10, pg_z1 + 0.34)):
        py = dem(px, pz) + WALK_LIFT
        B.box("BS_Cedar", (px, py + 0.28, pz), (0.58, 0.56, 1.35), BS_CEDAR_DARK, skip="b")
        for off in (-0.38, 0.0, 0.38):
            B.sphere("BS_Stucco", (px, py + 0.72, pz + off), 0.28, seg_u=8, seg_v=5, col=BS_SHRUB)

    # A-frame sidewalk chalkboard sandwich board near NW corner entrance
    sb_x, sb_z = min_x - 0.78, min_z + 3.2
    sb_y = dem(sb_x, sb_z) + WALK_LIFT
    B.box("BS_Cedar", (sb_x, sb_y + 0.46, sb_z), (0.08, 0.92, 0.62), BS_CEDAR_DARK, yaw=0.25)
    B.quad("BS_Signage", [
        (sb_x - 0.05, sb_y + 0.14, sb_z - 0.26), (sb_x - 0.05, sb_y + 0.14, sb_z + 0.26),
        (sb_x - 0.05, sb_y + 0.84, sb_z + 0.26), (sb_x - 0.05, sb_y + 0.84, sb_z - 0.26),
    ], WHITE, BS_UV["SANDWICH_BOARD"])

    # 2 Portland black U-shaped bike staple racks along SE 45th Ave sidewalk
    add_bike_rack(B, "BS_Metal", min_x - 1.15, min_z + 7.2, yaw=math.pi * 0.5)
    add_bike_rack(B, "BS_Metal", min_x - 1.15, min_z + 8.5, yaw=math.pi * 0.5)

    # =========================================================================
    # 7. ROOF, ROOFTOP MECHANICALS & DRAPED CONCRETE SIDEWALKS
    # =========================================================================
    B.set_obj("BS_RoofAndWalks")
    roof_poly = [p_ne, p_nwn, p_nww, p_swm, p_swin, p_sws, p_se]
    B.poly_flat("BS_Concrete", roof_poly, ROOF_Y, ROOF_TAR)
    # Parapet inner return walls around roof perimeter
    for pa, pb in zip(roof_poly, roof_poly[1:] + [roof_poly[0]]):
        w_in = Wall(B, pb, pa)  # flipped so outward faces inward toward roof
        w_in.q("BS_DarkBrick", 0.0, w_in.L, ROOF_Y, PARAPET - 0.02, 0.26, mul(BS_DARK_BRICK, 0.82))

    # Rooftop HVAC units, walk-in cooler condenser bank, skylights & vents
    add_hvac(B, "BS_Metal", min_x + 9.2, min_z + 7.2, ROOF_Y, 2.2, 1.5, h=0.88)
    add_hvac(B, "BS_Metal", min_x + 9.4, min_z + 15.8, ROOF_Y, 2.0, 1.4, h=0.82)
    # Walk-in craft-beer cooler condenser rack (3 fan boxes)
    for cz in (min_z + 11.0, min_z + 12.2, min_z + 13.4):
        B.box("BS_Metal", (max_x - 2.2, ROOF_Y + 0.44, cz), (1.05, 0.88, 0.82), GALV, skip="b")
        B.cyl("BS_Metal", (max_x - 2.2, ROOF_Y + 0.88, cz), (max_x - 2.2, ROOF_Y + 0.96, cz), 0.30, 0.30, 8, IRON_BLACK)
    add_skylight(B, "BS_Metal", "BS_Glass", min_x + 5.2, min_z + 10.5, ROOF_Y, 1.6, 1.2)
    add_skylight(B, "BS_Metal", "BS_Glass", min_x + 11.2, max_z - 3.6, ROOF_Y, 1.5, 1.2)
    for vx, vz in ((min_x + 6.5, min_z + 4.5), (max_x - 1.8, min_z + 19.0), (max_x - 2.4, max_z - 2.0)):
        B.cyl("BS_Metal", (vx, ROOF_Y, vz), (vx, ROOF_Y + 0.72, vz), 0.075, 0.075, 8, CHARCOAL)

    # Continuous draped concrete sidewalks along North (SE Stark St) and West (SE 45th Ave)
    B.drape("BS_Concrete", min_x - 2.20, max_x + 0.15, min_z - 2.35, min_z + 0.08, WALK_LIFT, step=3.2, col=CONCRETE_C)
    B.drape("BS_Concrete", min_x - 2.20, min_x + 0.08, min_z - 0.05, max_z + 0.15, WALK_LIFT, step=3.2, col=CONCRETE_C)
    B.skirt("BS_Concrete", [(min_x - 2.20, min_z - 2.35), (max_x + 0.15, min_z - 2.35)], WALK_LIFT, down=0.28, col=LIMESTONE)
    B.skirt("BS_Concrete", [(min_x - 2.20, max_z + 0.15), (min_x - 2.20, min_z - 2.35)], WALK_LIFT, down=0.28, col=LIMESTONE)
    # ADA yellow tactile warning pad at NW corner (45th & Stark)
    tx, tz = min_x - 1.55, min_z - 1.45
    ty = dem(tx, tz) + WALK_LIFT + 0.015
    B.box("BS_Stucco", (tx, ty, tz), (1.15, 0.025, 0.65), GOLD_ACCENT, yaw=math.pi * 0.25, skip="b")

    # =========================================================================
    # 8. EXACT JOLT COLLIDER MARKERS (BelmontStation_Markers)
    # =========================================================================
    B.solid(min_x, max_x, BOT, PARAPET, min_z, p_swm[1])              # Main bottle shop & Biercafe volume
    B.solid(p_swin[0], max_x, BOT, PARAPET - 0.25, p_swm[1], max_z)   # South Biercafe wing
    B.solid(pg_x0, pg_x0 + 0.18, BOT, PATIO_Y + fence_h, pg_z0 + 2.55, pg_z1)  # West patio fence
    B.solid(pg_x0, pg_x1, BOT, PATIO_Y + fence_h, pg_z1 - 0.18, pg_z1)         # South patio fence
    B.floor_slab(pg_x0, pg_x1, pg_z0, pg_z1, 0.16)                     # Walkable beer-garden deck
    B.floor_slab(min_x - 2.15, max_x, min_z - 2.30, min_z, WALK_LIFT)  # Stark St north sidewalk
    B.floor_slab(min_x - 2.15, min_x, min_z, max_z, WALK_LIFT)         # 45th Ave west sidewalk

    return B, (min_x, max_x, min_z, max_z), min_dem


# =============================================================================
# 5. HERO 2 GEOMETRY — GOODFOOT PUB & LOUNGE + BABY DOLL PIZZA (2821-2845 SE STARK)
# =============================================================================

GF_UV = {
    "GF_NEON_HEADER":  (0.02, 0.85, 0.56, 0.98),   # THE GOODFOOT PUB & LOUNGE glowing header
    "GF_MARQUEE_FR":   (0.02, 0.71, 0.56, 0.83),   # LIVE MUSIC • SOUL STEW • POOL • ART
    "GF_MARQUEE_SD":   (0.58, 0.71, 0.98, 0.83),   # GOODFOOT • 2845 SE STARK
    "GF_POSTER_1":     (0.58, 0.85, 0.77, 0.98),   # Illuminated gig poster 1 (Soul Stew)
    "GF_POSTER_2":     (0.79, 0.85, 0.98, 0.98),   # Illuminated gig poster 2 (Live Funk)
    "GF_PUB_NEON":     (0.02, 0.57, 0.34, 0.69),   # PUB & LOUNGE neon + 2845
    "GF_DATE_1915":    (0.36, 0.59, 0.54, 0.69),   # Carved stone 1915 date plaque
    "BD_FASCIA":       (0.02, 0.41, 0.64, 0.55),   # BABY DOLL PIZZA • 2835 SE STARK • NY SLICES
    "BD_PIZZA_NEON":   (0.66, 0.41, 0.98, 0.55),   # Glowing red/gold PIZZA neon sign
    "BD_MENU_BOARD":   (0.56, 0.22, 0.98, 0.39),   # Lit NY pizza slice menu & oven glow
    "BD_OVAL_SIGN":    (0.02, 0.22, 0.34, 0.39),   # Vintage retro BABY DOLL PIZZA badge
    "BF_FASCIA":       (0.36, 0.26, 0.54, 0.39),   # BONFIRE LOUNGE • 2821
    "BF_NEON":         (0.02, 0.11, 0.34, 0.20),   # BONFIRE COCKTAILS • POOL neon
    "GF_ART_WALL":     (0.36, 0.11, 0.68, 0.24),   # Lit Goodfoot upstairs art gallery & backbar
    "PINBALL_SCREEN":  (0.70, 0.11, 0.98, 0.20),   # Lit retro pinball backglass
    "SW_WARM":         (0.02, 0.02, 0.20, 0.09),   # Warm amber pub glow
    "SW_RED":          (0.22, 0.02, 0.38, 0.09),   # Neon red glow
    "SW_GOLD":         (0.40, 0.02, 0.56, 0.09),   # Marquee chase bulb gold glow
    "SW_TIFFANY":      (0.58, 0.02, 0.76, 0.09),   # Tiffany green/amber billiard lamp
    "SW_PIZZA":        (0.78, 0.02, 0.98, 0.09),   # Pizza pie top (marinara/cheese/pepperoni)
}


def build_arched_window(B: HeroBuilder, mat_brick: str, mat_stone: str, mat_met: str, mat_glass: str,
                        w: Wall, u_c: float, half_w: float, v_sill: float, v_spring: float,
                        arch_h: float = 0.42, segs: int = 8):
    """Recessed 1915 arched brick window with projecting stone sill, multi-pane sash, brick voussoirs & keystone."""
    u0, u1 = u_c - half_w, u_c + half_w
    # Projecting stone sill + sub-sill bracket
    w.b(mat_stone, u0 - 0.10, u1 + 0.10, v_sill - 0.13, v_sill, -0.16, 0.13, LIMESTONE)
    # Recessed dark wood/bronze window frame & glazing
    d_gl = -0.12
    w.b(mat_met, u0, u0 + 0.07, v_sill, v_spring, -0.16, -0.05, IRON_BLACK, top=False)
    w.b(mat_met, u1 - 0.07, u1, v_sill, v_spring, -0.16, -0.05, IRON_BLACK, top=False)
    w.b(mat_met, u0, u1, v_sill, v_sill + 0.06, -0.16, -0.05, IRON_BLACK, ends=False)
    # Meeting rail + vertical muntin
    v_mid = v_sill + (v_spring - v_sill) * 0.46
    w.b(mat_met, u0 + 0.07, u1 - 0.07, v_mid - 0.03, v_mid + 0.03, -0.15, -0.07, IRON_BLACK, ends=False)
    w.b(mat_met, u_c - 0.02, u_c + 0.02, v_sill + 0.06, v_spring + arch_h - 0.06, -0.14, -0.08, IRON_BLACK, top=False)
    w.q(mat_glass, u0 + 0.07, u1 - 0.07, v_sill + 0.06, v_spring, d_gl, GLASS_PUB)

    # Faceted arch glazing fan + projecting brick soldier-arch voussoirs + spandrel fill up to v_spring + arch_h!
    v_top = v_spring + arch_h
    pts_in = []
    pts_out = []
    r_out_u = half_w + 0.16
    r_out_v = arch_h + 0.16
    for i in range(segs + 1):
        th = math.pi * (1.0 - i / segs)  # pi (left) -> 0 (right)
        pts_in.append((u_c + half_w * math.cos(th), v_spring + arch_h * math.sin(th)))
        pts_out.append((u_c + r_out_u * math.cos(th), v_spring + r_out_v * math.sin(th)))

    # Semi-elliptical arch glass fan
    ctr_p = w.p(u_c, v_spring, d_gl)
    for i in range(segs):
        a, b_p = pts_in[i], pts_in[i + 1]
        B.face(mat_glass, [ctr_p, w.p(b_p[0], b_p[1], d_gl), w.p(a[0], a[1], d_gl)],
               [(0.5, 0.0), (1.0, 1.0), (0.0, 1.0)], GLASS_PUB)
        # Inner curved reveal soffit
        B.quad(mat_brick, [w.p(a[0], a[1], -0.18), w.p(b_p[0], b_p[1], -0.18),
                           w.p(b_p[0], b_p[1], 0.0), w.p(a[0], a[1], 0.0)], mul(GF_BRICK_DEEP, 0.80))
        # Raised brick soldier voussoir ring projecting +0.06m proud of wall
        c_v = GF_BRICK_DEEP if i % 2 == 0 else mul(GF_BRICK_RED, 0.92)
        oa, ob = pts_out[i], pts_out[i + 1]
        B.quad(mat_brick, [w.p(a[0], a[1], 0.06), w.p(b_p[0], b_p[1], 0.06),
                           w.p(ob[0], ob[1], 0.06), w.p(oa[0], oa[1], 0.06)], c_v)
        # Fill brick spandrel corners between arch curve and rectangular opening top (v_top)
        B.quad(mat_brick, [w.p(a[0], a[1], 0.0), w.p(b_p[0], b_p[1], 0.0),
                           w.p(b_p[0], v_top, 0.0), w.p(a[0], v_top, 0.0)], GF_BRICK_RED)

    # Prominent carved limestone keystone at arch crown!
    w.b(mat_stone, u_c - 0.14, u_c + 0.14, v_top - 0.04, v_top + 0.24, 0.0, 0.11, LIMESTONE)


def build_goodfoot_and_babydoll_geometry(fp_gf: dict, fp_bd: dict):
    """Build exact 1:1 Godot world-space Goodfoot (2845) + Baby Doll Pizza (2835) + Bonfire (2821) SE Stark."""
    pts_gf = fp_gf["pts"]
    pts_bd = fp_bd["pts"]
    all_pts = pts_gf + pts_bd

    xs_gf = [p[0] for p in pts_gf]
    zs_gf = [p[1] for p in pts_gf]
    xs_bd = [p[0] for p in pts_bd]
    zs_bd = [p[1] for p in pts_bd]

    min_x = min(xs_bd + xs_gf)
    max_x = max(xs_bd + xs_gf)
    min_z = min(zs_bd + zs_gf)
    max_z = max(zs_bd + zs_gf)

    # Canonical corners for Goodfoot (1N1E36CC-5300-B1)
    gf_sw = min(pts_gf, key=lambda p: (p[0] - min(xs_gf)) + (max(zs_gf) - p[1]))
    gf_se = min(pts_gf, key=lambda p: (max(xs_gf) - p[0]) + (max(zs_gf) - p[1]))
    gf_ne = min(pts_gf, key=lambda p: (max(xs_gf) - p[0]) + (p[1] - min(zs_gf)))
    gf_nw = min(pts_gf, key=lambda p: (p[0] - min(xs_gf)) + (p[1] - min(zs_gf)))

    # Canonical corners for Baby Doll / Bonfire block (1N1E36CC-5400-B1)
    bd_sw = min(pts_bd, key=lambda p: (p[0] - min(xs_bd)) + (max(zs_bd) - p[1]))
    bd_se = min(pts_bd, key=lambda p: (max(xs_bd) - p[0]) + (max(zs_bd) - p[1]))
    bd_ne = min(pts_bd, key=lambda p: (max(xs_bd) - p[0]) + (p[1] - min(zs_bd)))
    bd_nw = min(pts_bd, key=lambda p: (p[0] - min(xs_bd)) + (p[1] - min(zs_bd)))

    dems = [dem(x, z) for x, z in all_pts]
    min_dem = min(dems)
    BOT = min_dem - BURIAL_DEPTH  # ~43.83m (>= 1.15m below lowest DEM!)

    # Goodfoot 2-story historic elevations (MAX_HEIGHT=9.01m, AVG_HEIGHT=7.73m)
    GF_FL = 45.28
    GF_F2 = GF_FL + 3.82        # 49.10m
    GF_CORN = GF_FL + 7.62      # 52.90m
    GF_PARA = GF_FL + 8.58      # 53.86m (front brick parapet)
    GF_PED = GF_FL + 9.02       # 54.30m (central 1915 stepped pediment!)
    GF_ROOF_EAVE = GF_FL + 7.32 # 52.60m
    GF_ROOF_RIDGE = GF_FL + 8.95# 54.23m (pitched roof ridge behind parapet!)

    # Baby Doll Pizza (east half) & Bonfire Lounge (west half) 1-story elevations (MAX_HEIGHT=5.63m)
    BD_FL = 45.72
    BD_EAVE = BD_FL + 4.18      # 49.90m
    BD_PARA = BD_FL + 5.12      # 50.84m
    BD_ROOF = BD_FL + 4.28      # 50.00m

    BF_FL = 46.12
    BF_EAVE = BF_FL + 4.02      # 50.14m
    BF_PARA = BF_FL + 4.94      # 51.06m

    B = HeroBuilder({
        "GF_RedBrick":   1.0 / 2.6,
        "GF_Stucco":     1.0 / 2.4,
        "GF_Wood":       1.0 / 1.8,
        "GF_Concrete":   1.0 / 3.0,
        "GF_Metal":      1.0 / 1.5,
    }, seed=2845)

    # =========================================================================
    # PART A: THE GOODFOOT PUB & LOUNGE (2845 SE STARK ST — 2-STORY 1915 BRICK)
    # =========================================================================
    B.set_obj("Goodfoot_BrickShell")
    w_gf_s = Wall(B, gf_sw, gf_se)  # L ~ 12.05m; faces SOUTH (+Z) onto SE Stark St!

    # Ground-floor tavern storefronts + recessed central entry, plus 4 arched 2nd-story windows
    gf_sill1 = GF_FL + 0.72
    gf_head1 = GF_FL + 3.08
    gf_sill2 = GF_F2 + 0.78
    gf_spr2 = GF_F2 + 2.42
    gf_arch_h = 0.42
    gf_top2 = gf_spr2 + gf_arch_h

    arch_centers_s = (1.92, 4.65, 7.40, 10.13)
    gf_openings_s = [
        (0.78, 4.35, gf_sill1, gf_head1),         # West tavern window
        (5.05, 7.00, GF_FL, gf_head1),            # Central recessed tavern double-door entry
        (7.70, 11.27, gf_sill1, gf_head1),        # East tavern window
    ] + [(uc - 0.80, uc + 0.80, gf_sill2, gf_top2) for uc in arch_centers_s]

    w_gf_s.holes("GF_RedBrick", 0.0, w_gf_s.L, BOT, GF_PARA, gf_openings_s, reveal=0.22, col=GF_BRICK_RED)

    # Stepped central 1915 pediment rising above front parapet
    w_gf_s.b("GF_RedBrick", 3.65, 8.40, GF_PARA, GF_PED, -0.26, 0.05, GF_BRICK_RED, top=True)
    w_gf_s.b("GF_Concrete", 3.55, 8.50, GF_PED - 0.02, GF_PED + 0.14, -0.30, 0.14, LIMESTONE)
    w_gf_s.b("GF_Concrete", -0.04, 3.65, GF_PARA - 0.02, GF_PARA + 0.12, -0.30, 0.12, LIMESTONE)
    w_gf_s.b("GF_Concrete", 8.40, w_gf_s.L + 0.04, GF_PARA - 0.02, GF_PARA + 0.12, -0.30, 0.12, LIMESTONE)
    # Carved 1915 stone date tablet in central pediment
    w_gf_s.b("GF_Concrete", 5.20, 6.85, GF_PARA + 0.06, GF_PED - 0.14, 0.04, 0.12, LIMESTONE)
    w_gf_s.q("GF_Signage", 5.28, 6.77, GF_PARA + 0.12, GF_PED - 0.20, 0.126, WHITE, GF_UV["GF_DATE_1915"])

    # Foundation stone plinth, corner brick pilasters, stringcourse & heavy corbeled dentil cornice
    w_gf_s.b("GF_Concrete", -0.02, w_gf_s.L + 0.02, BOT, GF_FL + 0.18, -0.04, 0.06, LIMESTONE, top=True)
    for pu0, pu1 in ((0.0, 0.66), (4.48, 4.96), (7.10, 7.58), (w_gf_s.L - 0.66, w_gf_s.L)):
        w_gf_s.b("GF_RedBrick", pu0, pu1, GF_FL + 0.18, GF_CORN - 0.15, 0.0, 0.10, GF_BRICK_DEEP)
    w_gf_s.b("GF_Concrete", -0.04, w_gf_s.L + 0.04, GF_F2 - 0.18, GF_F2 + 0.04, 0.0, 0.14, LIMESTONE)
    w_gf_s.b("GF_Concrete", -0.06, w_gf_s.L + 0.06, GF_CORN - 0.14, GF_CORN + 0.12, 0.0, 0.28, LIMESTONE)
    for du in [0.22 + k * 0.42 for k in range(int((w_gf_s.L - 0.44) / 0.42))]:
        w_gf_s.b("GF_RedBrick", du, du + 0.18, GF_CORN - 0.36, GF_CORN - 0.14, 0.0, 0.15, GF_BRICK_DEEP)

    # 4 Recessed Arched 2nd-Story Pub Windows on Stark St!
    for uc in arch_centers_s:
        build_arched_window(B, "GF_RedBrick", "GF_Concrete", "GF_Metal", "GF_Glass",
                            w_gf_s, uc, half_w=0.80, v_sill=gf_sill2, v_spring=gf_spr2, arch_h=gf_arch_h, segs=8)

    # Ground-floor tavern storefronts + recessed wood double doors + illuminated concert poster boxes
    for a, b_u in ((0.78, 4.35), (7.70, 11.27)):
        w_gf_s.b("GF_Concrete", a - 0.06, b_u + 0.06, gf_sill1 - 0.10, gf_sill1, -0.18, 0.10, LIMESTONE)
        w_gf_s.b("GF_Metal", a, a + 0.07, gf_sill1, gf_head1, -0.18, 0.02, IRON_BLACK, top=False)
        w_gf_s.b("GF_Metal", b_u - 0.07, b_u, gf_sill1, gf_head1, -0.18, 0.02, IRON_BLACK, top=False)
        w_gf_s.b("GF_Metal", a, b_u, gf_sill1, gf_sill1 + 0.06, -0.18, 0.02, IRON_BLACK, ends=False)
        w_gf_s.b("GF_Metal", a, b_u, GF_FL + 2.42, GF_FL + 2.48, -0.18, 0.02, IRON_BLACK, ends=False)
        w_gf_s.b("GF_Metal", a, b_u, gf_head1 - 0.06, gf_head1, -0.18, 0.02, IRON_BLACK, ends=False)
        um = (a + b_u) * 0.5
        w_gf_s.b("GF_Metal", um - 0.028, um + 0.028, gf_sill1 + 0.06, gf_head1 - 0.06, -0.14, 0.01, IRON_BLACK, top=False)
        w_gf_s.q("GF_Glass", a + 0.07, b_u - 0.07, gf_sill1 + 0.06, GF_FL + 2.42, -0.07, GLASS_PUB)
        w_gf_s.q("GF_Glass", a + 0.07, b_u - 0.07, GF_FL + 2.48, gf_head1 - 0.06, -0.07, GLASS_PUB)
    # Recessed double doors at u=5.05..7.00
    d_rec = -0.34
    w_gf_s.b("GF_Wood", 5.10, 6.00, GF_FL, GF_FL + 2.38, d_rec - 0.04, d_rec + 0.04, GF_WALNUT)
    w_gf_s.b("GF_Wood", 6.05, 6.95, GF_FL, GF_FL + 2.38, d_rec - 0.04, d_rec + 0.04, GF_WALNUT)
    w_gf_s.q("GF_Glass", 5.24, 5.86, GF_FL + 1.02, GF_FL + 2.22, d_rec + 0.05, GLASS_PUB)
    w_gf_s.q("GF_Glass", 6.19, 6.81, GF_FL + 1.02, GF_FL + 2.22, d_rec + 0.05, GLASS_PUB)
    w_gf_s.q("GF_Glass", 5.12, 6.93, GF_FL + 2.44, gf_head1 - 0.06, d_rec + 0.04, GLASS_PUB)
    for sgn in (-1.0, 1.0):
        B.cyl("GF_Metal", w_gf_s.p(6.025 + sgn * 0.14, GF_FL + 0.90, d_rec + 0.09),
              w_gf_s.p(6.025 + sgn * 0.14, GF_FL + 1.26, d_rec + 0.09), 0.015, 0.015, 6, BRASS)

    # THE GOODFOOT GLOWING MARQUEE, CHASE BULBS, NEON HEADER & CONCERT POSTER BOXES!
    B.set_obj("Goodfoot_MarqueeAndNeon")
    mq_u0, mq_u1 = 3.55, 8.50
    mq_y0, mq_y1 = GF_FL + 3.06, GF_FL + 3.84
    mq_out = 1.48
    # Marquee canopy body
    w_gf_s.b("GF_Metal", mq_u0, mq_u1, mq_y0, mq_y1, 0.0, mq_out, GF_MARQUEE_RED, bottom=True)
    # Front backlit readerboard + two angled side readerboards
    w_gf_s.q("GF_Signage", mq_u0 + 0.12, mq_u1 - 0.12, mq_y0 + 0.10, mq_y1 - 0.10, mq_out + 0.012, WHITE, GF_UV["GF_MARQUEE_FR"])
    B.quad("GF_Signage", [w_gf_s.p(mq_u0 - 0.012, mq_y0 + 0.10, 0.12), w_gf_s.p(mq_u0 - 0.012, mq_y0 + 0.10, mq_out - 0.10),
                          w_gf_s.p(mq_u0 - 0.012, mq_y1 - 0.10, mq_out - 0.10), w_gf_s.p(mq_u0 - 0.012, mq_y1 - 0.10, 0.12)],
           WHITE, GF_UV["GF_MARQUEE_SD"])
    B.quad("GF_Signage", [w_gf_s.p(mq_u1 + 0.012, mq_y0 + 0.10, mq_out - 0.10), w_gf_s.p(mq_u1 + 0.012, mq_y0 + 0.10, 0.12),
                          w_gf_s.p(mq_u1 + 0.012, mq_y1 - 0.10, 0.12), w_gf_s.p(mq_u1 + 0.012, mq_y1 - 0.10, mq_out - 0.10)],
           WHITE, GF_UV["GF_MARQUEE_SD"])
    # Bold glowing "THE GOODFOOT PUB & LOUNGE" neon lightbox mounted atop marquee!
    w_gf_s.b("GF_Metal", mq_u0 + 0.25, mq_u1 - 0.25, mq_y1, mq_y1 + 0.72, mq_out - 0.26, mq_out - 0.04, IRON_BLACK)
    w_gf_s.q("GF_Signage", mq_u0 + 0.31, mq_u1 - 0.31, mq_y1 + 0.06, mq_y1 + 0.66, mq_out - 0.03, WHITE, GF_UV["GF_NEON_HEADER"])
    # Steel marquee suspension tie-rods
    for tu in (mq_u0 + 0.35, mq_u1 - 0.35):
        B.cyl("GF_Metal", w_gf_s.p(tu, mq_y1, mq_out - 0.18), w_gf_s.p(tu, mq_y1 + 1.15, 0.04), 0.018, 0.018, 6, IRON_BLACK)
    # 44 glowing golden chase bulbs around front, BOTH sides & soffit of Goodfoot marquee!
    for bi in range(14):
        bu = mq_u0 + 0.18 + bi * ((mq_u1 - mq_u0 - 0.36) / 13.0)
        B.sphere("GF_Signage", w_gf_s.p(bu, mq_y1 - 0.05, mq_out + 0.04), 0.036, seg_u=8, seg_v=5, col=WHITE, uv_box=GF_UV["SW_GOLD"])
        B.sphere("GF_Signage", w_gf_s.p(bu, mq_y0 + 0.05, mq_out + 0.04), 0.036, seg_u=8, seg_v=5, col=WHITE, uv_box=GF_UV["SW_GOLD"])
    for side_u, sgn in ((mq_u0 - 0.04, -1.0), (mq_u1 + 0.04, 1.0)):
        for di in range(5):
            dd = 0.22 + di * ((mq_out - 0.44) / 4.0)
            B.sphere("GF_Signage", w_gf_s.p(side_u, mq_y1 - 0.05, dd), 0.034, seg_u=8, seg_v=4, col=WHITE, uv_box=GF_UV["SW_GOLD"])
            B.sphere("GF_Signage", w_gf_s.p(side_u, mq_y0 + 0.05, dd), 0.034, seg_u=8, seg_v=4, col=WHITE, uv_box=GF_UV["SW_GOLD"])
    for su in (4.15, 5.10, 6.02, 6.95, 7.90):
        B.sphere("GF_Signage", w_gf_s.p(su, mq_y0 - 0.03, mq_out * 0.52), 0.062, seg_u=8, seg_v=5, col=WHITE, uv_box=GF_UV["SW_WARM"])
    # Brass wall sconces flanking Goodfoot tavern entrance
    for su in (4.72, 7.34):
        add_gooseneck_lamp(B, "GF_Metal", "GF_Signage", w_gf_s, su, GF_FL + 2.38, 0.08, GF_UV["SW_WARM"], shade_col=BRASS)
    # Illuminated gig poster boxes flanking entrance + glowing PUB & LOUNGE neon inside east window
    w_gf_s.b("GF_Metal", 4.52, 4.94, GF_FL + 1.12, GF_FL + 2.02, 0.08, 0.16, IRON_BLACK)
    w_gf_s.q("GF_Signage", 4.56, 4.90, GF_FL + 1.16, GF_FL + 1.98, 0.168, WHITE, GF_UV["GF_POSTER_1"])
    w_gf_s.b("GF_Metal", 7.12, 7.54, GF_FL + 1.12, GF_FL + 2.02, 0.08, 0.16, IRON_BLACK)
    w_gf_s.q("GF_Signage", 7.16, 7.50, GF_FL + 1.16, GF_FL + 1.98, 0.168, WHITE, GF_UV["GF_POSTER_2"])
    w_gf_s.q("GF_Signage", 8.15, 10.65, GF_FL + 1.65, GF_FL + 2.28, -0.22, WHITE, GF_UV["GF_PUB_NEON"])

    # East, North & West brick flank walls of Goodfoot
    B.set_obj("Goodfoot_BrickShell")
    w_gf_e = Wall(B, gf_se, gf_ne)  # L ~ 28.72m; faces EAST (+X)
    east_arches = (3.2, 6.8, 10.4, 14.0, 17.6)
    e_ops = [(uc - 0.72, uc + 0.72, gf_sill2, gf_top2) for uc in east_arches]
    w_gf_e.holes("GF_RedBrick", 0.0, w_gf_e.L, BOT, GF_ROOF_EAVE + 0.52, e_ops, reveal=0.20, col=mul(GF_BRICK_RED, 0.96))
    w_gf_e.b("GF_Concrete", -0.02, w_gf_e.L + 0.02, BOT, GF_FL + 0.16, -0.04, 0.05, LIMESTONE, top=True)
    w_gf_e.b("GF_Concrete", -0.02, w_gf_e.L + 0.02, GF_F2 - 0.18, GF_F2 + 0.02, 0.0, 0.10, LIMESTONE)
    w_gf_e.b("GF_Metal", -0.04, w_gf_e.L + 0.04, GF_ROOF_EAVE + 0.50, GF_ROOF_EAVE + 0.60, -0.28, 0.10, IRON_BLACK)
    for uc in east_arches:
        build_arched_window(B, "GF_RedBrick", "GF_Concrete", "GF_Metal", "GF_Glass",
                            w_gf_e, uc, half_w=0.72, v_sill=gf_sill2, v_spring=gf_spr2, arch_h=gf_arch_h, segs=8)
    # Historic 1915 Wrought-Iron Exterior Fire-Escape Balcony & Stair on East Flank!
    fe_u0, fe_u1 = 12.6, 19.0
    fe_y = GF_F2 + 0.10
    w_gf_e.b("GF_Metal", fe_u0, fe_u1, fe_y - 0.08, fe_y, 0.0, 1.05, IRON_BLACK)
    w_gf_e.b("GF_Metal", fe_u0, fe_u1, fe_y + 0.98, fe_y + 1.04, 0.98, 1.05, IRON_BLACK)
    for bi in range(21):
        bu = fe_u0 + bi * ((fe_u1 - fe_u0) / 20.0)
        B.cyl("GF_Metal", w_gf_e.p(bu, fe_y, 1.02), w_gf_e.p(bu, fe_y + 1.00, 1.02), 0.014, 0.014, 5, IRON_BLACK)
    for bu in (fe_u0 + 0.3, (fe_u0 + fe_u1) * 0.5, fe_u1 - 0.3):
        B.cyl("GF_Metal", w_gf_e.p(bu, fe_y - 0.95, 0.04), w_gf_e.p(bu, fe_y - 0.06, 0.98), 0.024, 0.024, 6, IRON_BLACK)
    # Angled iron stair stringers + 10 treads from 2nd-floor balcony down toward east alley
    B.cyl("GF_Metal", w_gf_e.p(fe_u1 - 0.3, fe_y, 0.85), w_gf_e.p(fe_u1 + 2.8, GF_FL + 1.2, 0.85), 0.032, 0.032, 6, IRON_BLACK)
    B.cyl("GF_Metal", w_gf_e.p(fe_u1 - 0.3, fe_y, 0.20), w_gf_e.p(fe_u1 + 2.8, GF_FL + 1.2, 0.20), 0.032, 0.032, 6, IRON_BLACK)
    for ti in range(10):
        tf = (ti + 0.5) / 10.0
        tu = fe_u1 - 0.3 + tf * 3.1
        ty = fe_y + tf * (GF_FL + 1.2 - fe_y)
        w_gf_e.b("GF_Metal", tu - 0.14, tu + 0.14, ty - 0.025, ty + 0.025, 0.20, 0.85, IRON_BLACK)
    # Side service door + utility conduit on east flank
    w_gf_e.b("GF_Metal", 21.5, 22.6, GF_FL, GF_FL + 2.22, -0.10, 0.05, IRON_BLACK)
    add_utility_service(B, "GF_Metal", w_gf_e, 24.0, GF_FL, GF_ROOF_EAVE + 0.40)

    w_gf_n = Wall(B, gf_ne, gf_nw)  # Rear north wall (L ~ 12.05m)
    w_gf_n.q("GF_RedBrick", 0.0, w_gf_n.L, BOT, GF_ROOF_EAVE + 0.52, 0.0, mul(GF_BRICK_RED, 0.90), grime=True)
    # Rear gable triangle up to pitched roof ridge
    B.face("GF_RedBrick", [w_gf_n.p(0.0, GF_ROOF_EAVE + 0.50, 0.0), w_gf_n.p(w_gf_n.L, GF_ROOF_EAVE + 0.50, 0.0),
                           w_gf_n.p(w_gf_n.L * 0.5, GF_ROOF_RIDGE, 0.0)],
           [(0.0, 0.0), (4.0, 0.0), (2.0, 1.0)], mul(GF_BRICK_RED, 0.88))
    w_gf_n.b("GF_Metal", 4.8, 6.2, GF_FL, GF_FL + 2.25, -0.10, 0.06, CHARCOAL)

    w_gf_w = Wall(B, gf_nw, gf_sw)  # West wall facing 1.77m gangway to Baby Doll Pizza
    w_gf_w.q("GF_RedBrick", 0.0, w_gf_w.L, BOT, GF_ROOF_EAVE + 0.52, 0.0, mul(GF_BRICK_RED, 0.92), grime=True)
    w_gf_w.b("GF_Metal", -0.04, w_gf_w.L + 0.04, GF_ROOF_EAVE + 0.50, GF_ROOF_EAVE + 0.60, -0.28, 0.08, IRON_BLACK)

    # Pitched historic roof behind Goodfoot stepped parapet + brick chimney stack!
    gf_cx = (gf_sw[0] + gf_se[0]) * 0.5
    gf_z0, gf_z1 = gf_ne[1] + 0.12, gf_se[1] - 0.25
    # West roof slope & East roof slope
    B.quad("GF_Concrete", [
        (gf_sw[0] + 0.12, GF_ROOF_EAVE + 0.35, gf_z1),
        (gf_cx, GF_ROOF_RIDGE, gf_z1),
        (gf_cx, GF_ROOF_RIDGE, gf_z0),
        (gf_nw[0] + 0.12, GF_ROOF_EAVE + 0.35, gf_z0),
    ], SHINGLE_DARK)
    B.quad("GF_Concrete", [
        (gf_cx, GF_ROOF_RIDGE, gf_z1),
        (gf_se[0] - 0.12, GF_ROOF_EAVE + 0.35, gf_z1),
        (gf_ne[0] - 0.12, GF_ROOF_EAVE + 0.35, gf_z0),
        (gf_cx, GF_ROOF_RIDGE, gf_z0),
    ], SHINGLE_DARK)
    # Front parapet inner return wall + brick chimney + roof vent pipes
    B.quad("GF_RedBrick", [w_gf_s.p(w_gf_s.L, GF_ROOF_EAVE, -0.26), w_gf_s.p(0.0, GF_ROOF_EAVE, -0.26),
                           w_gf_s.p(0.0, GF_PARA, -0.26), w_gf_s.p(w_gf_s.L, GF_PARA, -0.26)], mul(GF_BRICK_DEEP, 0.85))
    B.box("GF_RedBrick", (gf_se[0] - 1.6, GF_ROOF_RIDGE + 0.25, gf_z1 - 11.5), (1.05, 1.85, 1.05), GF_BRICK_DEEP, skip="b")
    B.box("GF_Concrete", (gf_se[0] - 1.6, GF_ROOF_RIDGE + 1.22, gf_z1 - 11.5), (1.18, 0.12, 1.18), LIMESTONE, skip="b")
    add_hvac(B, "GF_Metal", gf_cx - 2.2, gf_z0 + 5.5, GF_ROOF_EAVE + 0.72, 1.9, 1.4, h=0.80)

    # WARM LIT UPSTAIRS PUB & POOL ROOM + DOWNSTAIRS TAVERN LOBBY!
    B.set_obj("Goodfoot_Interiors")
    # 2nd-story pub floor, ceiling & warm-lit gallery/backbar walls
    g2_x0, g2_x1 = gf_sw[0] + 0.28, gf_se[0] - 0.28
    g2_z0, g2_z1 = gf_se[1] - 18.5, gf_se[1] - 0.25
    B.quad("GF_Wood", [(g2_x0, GF_F2, g2_z1), (g2_x1, GF_F2, g2_z1), (g2_x1, GF_F2, g2_z0), (g2_x0, GF_F2, g2_z0)], GF_WALNUT)
    B.quad("GF_Stucco", [(g2_x0, GF_CORN - 0.25, g2_z0), (g2_x1, GF_CORN - 0.25, g2_z0),
                         (g2_x1, GF_CORN - 0.25, g2_z1), (g2_x0, GF_CORN - 0.25, g2_z1)], CREAM)
    # Lit warm art-gallery & pub backbar wall facing south Stark St windows & east windows
    B.quad("GF_Signage", [(g2_x0, GF_F2, g2_z1 - 7.8), (g2_x1, GF_F2, g2_z1 - 7.8),
                          (g2_x1, GF_CORN - 0.30, g2_z1 - 7.8), (g2_x0, GF_CORN - 0.30, g2_z1 - 7.8)], WHITE, GF_UV["GF_ART_WALL"])
    B.quad("GF_Signage", [(g2_x0 + 0.15, GF_F2, g2_z1 - 0.5), (g2_x0 + 0.15, GF_F2, g2_z1 - 15.0),
                          (g2_x0 + 0.15, GF_CORN - 0.30, g2_z1 - 15.0), (g2_x0 + 0.15, GF_CORN - 0.30, g2_z1 - 0.5)],
           WHITE, GF_UV["GF_ART_WALL"])

    # TWO SCULPTED 3D BILLIARD / POOL TABLES WITH BILLIARD BALLS, CUES & GLOWING TIFFANY LAMPS!
    for ptx, ptz in ((gf_cx - 2.6, gf_se[1] - 3.6), (gf_cx + 2.5, gf_se[1] - 3.6)):
        # Turned mahogany table legs + apron + green baize playing bed
        B.box("GF_Wood", (ptx, GF_F2 + 0.72, ptz), (2.45, 0.20, 1.38), GF_WALNUT)
        B.box("GF_Stucco", (ptx, GF_F2 + 0.84, ptz), (2.22, 0.04, 1.15), GF_FELT_GREEN, skip="b")
        for lx in (-1.02, 1.02):
            for lz in (-0.52, 0.52):
                B.cyl("GF_Wood", (ptx + lx, GF_F2, ptz + lz), (ptx + lx, GF_F2 + 0.65, ptz + lz), 0.075, 0.095, 8, GF_WALNUT)
        # Billiard balls rack + cue stick resting on felt
        for bi, (bx, bz, bcol) in enumerate((
            (-0.55, 0.0, WHITE), (0.35, 0.0, BD_RED), (0.44, 0.06, BD_YELLOW),
            (0.44, -0.06, BS_HOP_GREEN), (0.53, 0.12, IRON_BLACK), (0.53, 0.0, BD_RED), (0.53, -0.12, BD_YELLOW),
        )):
            B.sphere("GF_Stucco", (ptx + bx, GF_F2 + 0.89, ptz + bz), 0.032, seg_u=6, seg_v=4, col=bcol)
        B.cyl("GF_Wood", (ptx - 1.10, GF_F2 + 0.88, ptz + 0.32), (ptx + 0.25, GF_F2 + 0.87, ptz + 0.44), 0.014, 0.008, 6, BS_CEDAR)
        # Hanging stained-glass Tiffany billiard light bar directly over each pool table!
        B.cyl("GF_Metal", (ptx - 0.62, GF_F2 + 1.98, ptz), (ptx - 0.62, GF_CORN - 0.25, ptz), 0.012, 0.012, 6, BRASS)
        B.cyl("GF_Metal", (ptx + 0.62, GF_F2 + 1.98, ptz), (ptx + 0.62, GF_CORN - 0.25, ptz), 0.012, 0.012, 6, BRASS)
        B.cyl("GF_Metal", (ptx - 0.80, GF_F2 + 1.96, ptz), (ptx + 0.80, GF_F2 + 1.96, ptz), 0.016, 0.016, 6, BRASS)
        for sx in (-0.65, 0.0, 0.65):
            B.cyl("GF_Signage", (ptx + sx, GF_F2 + 1.72, ptz), (ptx + sx, GF_F2 + 1.96, ptz),
                  0.22, 0.06, 10, WHITE, uv_box=GF_UV["SW_TIFFANY"])
            B.sphere("GF_Signage", (ptx + sx, GF_F2 + 1.74, ptz), 0.055, seg_u=6, seg_v=4, col=WHITE, uv_box=GF_UV["SW_WARM"])

    # Upstairs Goodfoot Mahogany Pub Bar + 6 Barstools + 3 Pub Tables visible through East & South Arched Windows!
    ub_x = g2_x0 + 2.2
    ub_z0, ub_z1 = gf_se[1] - 13.5, gf_se[1] - 8.2
    B.box("GF_Wood", (ub_x, GF_F2 + 0.54, (ub_z0 + ub_z1) * 0.5), (0.76, 1.08, ub_z1 - ub_z0), GF_WALNUT)
    B.box("GF_Wood", (ub_x + 0.04, GF_F2 + 1.11, (ub_z0 + ub_z1) * 0.5), (0.92, 0.07, ub_z1 - ub_z0 + 0.14), BS_CEDAR)
    B.cyl("GF_Metal", (ub_x + 0.48, GF_F2 + 0.22, ub_z0), (ub_x + 0.48, GF_F2 + 0.22, ub_z1), 0.022, 0.022, 6, BRASS)
    for si in range(6):
        sz = ub_z0 + 0.45 + si * 0.88
        B.cyl("GF_Metal", (ub_x + 0.92, GF_F2, sz), (ub_x + 0.92, GF_F2 + 0.72, sz), 0.03, 0.03, 8, IRON_BLACK)
        B.cyl("GF_Wood", (ub_x + 0.92, GF_F2 + 0.72, sz), (ub_x + 0.92, GF_F2 + 0.78, sz), 0.19, 0.19, 8, GF_MARQUEE_RED)
    for tz in (gf_se[1] - 9.2, gf_se[1] - 12.2, gf_se[1] - 15.2):
        tx = g2_x1 - 2.4
        B.cyl("GF_Metal", (tx, GF_F2, tz), (tx, GF_F2 + 0.74, tz), 0.04, 0.04, 8, IRON_BLACK)
        B.cyl("GF_Wood", (tx, GF_F2 + 0.74, tz), (tx, GF_F2 + 0.79, tz), 0.48, 0.48, 10, GF_WALNUT)
        add_pendant_globe(B, "GF_Metal", "GF_Signage", (tx, GF_F2 + 2.58, tz), GF_CORN - 0.25, 0.16, GF_UV["SW_WARM"])

    # Ground-floor Goodfoot warm lit tavern room behind Stark St windows (lobby bar + wooden benches + pendants)
    B.quad("GF_Wood", [(g2_x0, GF_FL, g2_z1), (g2_x1, GF_FL, g2_z1), (g2_x1, GF_FL, gf_se[1] - 6.2), (g2_x0, GF_FL, gf_se[1] - 6.2)], GF_WALNUT)
    B.quad("GF_Signage", [(g2_x0, GF_FL, gf_se[1] - 6.2), (g2_x1, GF_FL, gf_se[1] - 6.2),
                          (g2_x1, GF_F2 - 0.15, gf_se[1] - 6.2), (g2_x0, GF_F2 - 0.15, gf_se[1] - 6.2)], WHITE, GF_UV["GF_ART_WALL"])
    for tx in (gf_cx - 3.6, gf_cx + 3.6):
        B.box("GF_Wood", (tx, GF_FL + 0.72, gf_se[1] - 2.4), (1.30, 0.06, 0.85), GF_WALNUT)
        B.cyl("GF_Metal", (tx, GF_FL, gf_se[1] - 2.4), (tx, GF_FL + 0.72, gf_se[1] - 2.4), 0.04, 0.04, 8, IRON_BLACK)
        for sx in (-0.75, 0.75):
            B.box("GF_Wood", (tx + sx, GF_FL + 0.44, gf_se[1] - 2.4), (0.38, 0.05, 0.38), GF_WALNUT)
    for gx in (gf_cx - 3.6, gf_cx, gf_cx + 3.6):
        add_pendant_globe(B, "GF_Metal", "GF_Signage", (gx, GF_FL + 2.75, gf_se[1] - 2.4), GF_F2 - 0.15, 0.17, GF_UV["SW_WARM"])

    # =========================================================================
    # PART B: BABY DOLL PIZZA (2835 SE STARK, EAST HALF) + BONFIRE LOUNGE (2821, WEST HALF)
    # =========================================================================
    B.set_obj("BabyDoll_Bonfire_Shell")
    w_bd_s = Wall(B, bd_sw, bd_se)  # L ~ 29.65m; u=0 at west (Bonfire), u=L at east (Baby Doll next to Goodfoot!)
    u_split = w_bd_s.L * 0.50       # ~14.82m dividing Bonfire Lounge (west) & Baby Doll Pizza (east)

    # --- EAST HALF: BABY DOLL PIZZA (u = u_split .. w_bd_s.L, 2835 SE Stark St) ---
    bd_sill = BD_FL + 0.68
    bd_head = BD_FL + 3.10
    bd_trans = BD_FL + 2.44
    bd_u0, bd_u1 = u_split, w_bd_s.L
    bd_openings = [
        (bd_u0 + 0.65, bd_u0 + 5.15, bd_sill, bd_head),   # West slice-counter display window
        (bd_u0 + 5.75, bd_u0 + 7.55, BD_FL, bd_head),     # Center red-framed glass entry door
        (bd_u0 + 8.15, bd_u1 - 0.75, bd_sill, bd_head),   # East dining / pinball display window
    ]
    # Cheerful sunny vintage yellow upper facade + red-brick lower wainscot!
    w_bd_s.holes("GF_Stucco", bd_u0, bd_u1, BD_FL + 0.68, BD_PARA, bd_openings, reveal=0.20, col=BD_YELLOW)
    w_bd_s.holes("GF_RedBrick", bd_u0, bd_u1, BOT, BD_FL + 0.68, [(bd_u0 + 5.75, bd_u0 + 7.55, BD_FL, BD_FL + 0.68)],
                 reveal=0.20, col=BD_TILE_RED)
    w_bd_s.b("GF_Concrete", bd_u0, bd_u1 + 0.02, BOT, BD_FL + 0.06, -0.04, 0.05, CONCRETE_C, top=True)
    # Red accent trim belt course + stepped retro parapet cap
    w_bd_s.b("GF_Stucco", bd_u0, bd_u1 + 0.02, bd_head + 0.02, bd_head + 0.16, 0.0, 0.12, BD_RED)
    w_bd_s.b("GF_Stucco", bd_u0, bd_u1 + 0.02, BD_PARA - 0.22, BD_PARA - 0.04, 0.0, 0.14, BD_RED)
    w_bd_s.b("GF_Metal", bd_u0, bd_u1 + 0.04, BD_PARA - 0.02, BD_PARA + 0.08, -0.30, 0.12, IRON_BLACK)

    # Baby Doll Pizza glazed storefronts, red-framed door & VIBRANT RED/WHITE STRIPED AWNING!
    for a, b_u in ((bd_u0 + 0.65, bd_u0 + 5.15), (bd_u0 + 8.15, bd_u1 - 0.75)):
        w_bd_s.b("GF_Concrete", a - 0.06, b_u + 0.06, bd_sill - 0.09, bd_sill, -0.18, 0.10, BD_CREAM)
        w_bd_s.b("GF_Metal", a, a + 0.07, bd_sill, bd_head, -0.18, 0.03, BD_RED, top=False)
        w_bd_s.b("GF_Metal", b_u - 0.07, b_u, bd_sill, bd_head, -0.18, 0.03, BD_RED, top=False)
        w_bd_s.b("GF_Metal", a, b_u, bd_sill, bd_sill + 0.06, -0.18, 0.03, BD_RED, ends=False)
        w_bd_s.b("GF_Metal", a, b_u, bd_trans - 0.04, bd_trans + 0.04, -0.18, 0.03, BD_RED, ends=False)
        w_bd_s.b("GF_Metal", a, b_u, bd_head - 0.06, bd_head, -0.18, 0.03, BD_RED, ends=False)
        um = (a + b_u) * 0.5
        w_bd_s.b("GF_Metal", um - 0.026, um + 0.026, bd_sill + 0.06, bd_head - 0.06, -0.14, 0.02, BD_RED, top=False)
        w_bd_s.q("GF_Glass", a + 0.07, b_u - 0.07, bd_sill + 0.06, bd_trans - 0.04, -0.06, GLASS_CLEAR)
        w_bd_s.q("GF_Glass", a + 0.07, b_u - 0.07, bd_trans + 0.04, bd_head - 0.06, -0.06, GLASS_CLEAR)
    # Recessed red-framed entry door
    du0, du1 = bd_u0 + 5.80, bd_u0 + 7.50
    w_bd_s.b("GF_Metal", du0, du0 + 0.12, BD_FL, bd_trans, -0.28, -0.20, BD_RED, top=False)
    w_bd_s.b("GF_Metal", du1 - 0.12, du1, BD_FL, bd_trans, -0.28, -0.20, BD_RED, top=False)
    w_bd_s.b("GF_Metal", du0, du1, BD_FL, BD_FL + 0.34, -0.28, -0.20, BD_RED)
    w_bd_s.q("GF_Glass", du0 + 0.12, du1 - 0.12, BD_FL + 0.34, bd_trans - 0.05, -0.24, GLASS_CLEAR)
    w_bd_s.q("GF_Glass", du0, du1, bd_trans + 0.04, bd_head - 0.06, -0.24, GLASS_CLEAR)
    B.cyl("GF_Metal", w_bd_s.p(du1 - 0.22, BD_FL + 0.90, -0.16), w_bd_s.p(du1 - 0.22, BD_FL + 1.24, -0.16), 0.016, 0.016, 6, CHROME)

    # Baby Doll Pizza Signage, Vibrant Red/White Striped Awning & Glowing PIZZA Neon!
    B.set_obj("BabyDoll_SignageAndAwning")
    add_striped_awning(B, "GF_Stucco", "GF_Metal", w_bd_s, bd_u0 + 0.45, bd_u1 - 0.45,
                       bd_trans + 0.14, out=1.32, drop=0.62, col1=BD_RED, col2=BD_CREAM, stripes=18)
    # Bold retro illuminated fascia signboard: "BABY DOLL PIZZA • 2835 SE STARK • NY SLICES"
    w_bd_s.b("GF_Metal", bd_u0 + 0.85, bd_u1 - 0.85, bd_head + 0.28, BD_PARA - 0.34, 0.02, 0.18, IRON_BLACK)
    w_bd_s.q("GF_Signage", bd_u0 + 0.93, bd_u1 - 0.93, bd_head + 0.34, BD_PARA - 0.40, 0.19, WHITE, GF_UV["BD_FASCIA"])
    for gx in (bd_u0 + 2.2, bd_u0 + 5.2, bd_u0 + 8.2, bd_u0 + 11.2, bd_u1 - 1.8):
        add_gooseneck_lamp(B, "GF_Metal", "GF_Signage", w_bd_s, gx, BD_PARA - 0.26, 0.04, GF_UV["SW_WARM"], shade_col=BD_RED)
    # Glowing red/gold PIZZA neon sign hanging inside the west slice-counter window!
    w_bd_s.q("GF_Signage", bd_u0 + 1.25, bd_u0 + 4.45, bd_trans - 0.82, bd_trans - 0.14, -0.22, WHITE, GF_UV["BD_PIZZA_NEON"])
    # Retro oval BABY DOLL badge mounted on east display window pier
    w_bd_s.b("GF_Metal", bd_u0 + 9.40, bd_u0 + 11.80, bd_trans - 0.72, bd_trans - 0.14, -0.24, -0.18, IRON_BLACK)
    w_bd_s.q("GF_Signage", bd_u0 + 9.44, bd_u0 + 11.76, bd_trans - 0.68, bd_trans - 0.18, -0.17, WHITE, GF_UV["BD_OVAL_SIGN"])

    # WARM LIT 3D PIZZA-SLICE COUNTER INTERIOR (VISIBLE BEHIND BABY DOLL GLAZING!)
    B.set_obj("BabyDoll_Interiors")
    bd_x0, bd_x1 = bd_sw[0] + bd_u0 + 0.25, bd_se[0] - 0.25
    bd_z_fr, bd_z_bk = bd_se[1] - 0.25, bd_se[1] - 6.8
    B.quad("GF_Concrete", [(bd_x0, BD_FL, bd_z_fr), (bd_x1, BD_FL, bd_z_fr),
                           (bd_x1, BD_FL, bd_z_bk), (bd_x0, BD_FL, bd_z_bk)], BD_CREAM)
    B.quad("GF_Stucco", [(bd_x0, BD_EAVE - 0.12, bd_z_bk), (bd_x1, BD_EAVE - 0.12, bd_z_bk),
                         (bd_x1, BD_EAVE - 0.12, bd_z_fr), (bd_x0, BD_EAVE - 0.12, bd_z_fr)], WARM_WHITE)
    # Lit back-counter menu board & glowing pizza oven wall
    B.quad("GF_Signage", [(bd_x0 + 0.2, BD_FL + 0.1, bd_z_bk + 0.1), (bd_x1 - 0.2, BD_FL + 0.1, bd_z_bk + 0.1),
                          (bd_x1 - 0.2, BD_EAVE - 0.2, bd_z_bk + 0.1), (bd_x0 + 0.2, BD_EAVE - 0.2, bd_z_bk + 0.1)],
           WHITE, GF_UV["BD_MENU_BOARD"])
    # 3D Red-Tiled Ordering & Slice-Display Counter + Glass Sneeze Guard + 4 Golden Pizza Pies!
    cnt_z = bd_z_fr - 2.45
    cnt_x0, cnt_x1 = bd_x0 + 0.45, bd_x0 + 6.45
    B.box("GF_RedBrick", ((cnt_x0 + cnt_x1) * 0.5, BD_FL + 0.50, cnt_z), (cnt_x1 - cnt_x0, 1.00, 0.88), BD_TILE_RED)
    B.box("GF_Stucco", ((cnt_x0 + cnt_x1) * 0.5, BD_FL + 1.03, cnt_z), (cnt_x1 - cnt_x0 + 0.12, 0.06, 0.98), BD_CREAM)
    # Glass pizza showcase hood + stainless frame + warm orange heat-lamp strip
    B.box("GF_Metal", ((cnt_x0 + cnt_x1) * 0.5, BD_FL + 1.54, cnt_z + 0.04), (3.80, 0.06, 0.62), CHROME)
    B.quad("GF_Glass", [(cnt_x0 + 0.4, BD_FL + 1.06, cnt_z + 0.36), (cnt_x0 + 4.2, BD_FL + 1.06, cnt_z + 0.36),
                        (cnt_x0 + 4.2, BD_FL + 1.54, cnt_z + 0.32), (cnt_x0 + 0.4, BD_FL + 1.54, cnt_z + 0.32)], GLASS_CLEAR)
    for pi in range(5):
        px = cnt_x0 + 0.72 + pi * 0.78
        B.cyl("GF_Metal", (px, BD_FL + 1.06, cnt_z + 0.06), (px, BD_FL + 1.09, cnt_z + 0.06), 0.28, 0.28, 12, CHROME)
        B.cyl("GF_Signage", (px, BD_FL + 1.09, cnt_z + 0.06), (px, BD_FL + 1.12, cnt_z + 0.06), 0.26, 0.26, 12, WHITE, uv_box=GF_UV["SW_PIZZA"])
    # 6 Retro red vinyl diner swivel stools along the front slice-counter window bar!
    B.box("GF_Wood", (cnt_x0 + 2.6, BD_FL + 1.02, bd_z_fr - 0.45), (4.6, 0.06, 0.46), BD_CREAM)
    for si in range(6):
        sx = cnt_x0 + 0.65 + si * 0.78
        B.cyl("GF_Metal", (sx, BD_FL, bd_z_fr - 0.88), (sx, BD_FL + 0.70, bd_z_fr - 0.88), 0.032, 0.032, 8, CHROME)
        B.cyl("GF_Metal", (sx, BD_FL + 0.22, bd_z_fr - 0.88), (sx, BD_FL + 0.26, bd_z_fr - 0.88), 0.17, 0.17, 10, CHROME)
        B.cyl("GF_Stucco", (sx, BD_FL + 0.70, bd_z_fr - 0.88), (sx, BD_FL + 0.80, bd_z_fr - 0.88), 0.19, 0.19, 12, BD_RED)
    # Stainless steel deck pizza oven behind counter with warm glowing hearth slot + exhaust canopy
    B.box("GF_Metal", (cnt_x0 + 2.5, BD_FL + 1.15, cnt_z - 2.2), (3.2, 2.1, 1.35), GALV)
    B.box("GF_Metal", (cnt_x0 + 2.5, BD_FL + 2.55, cnt_z - 2.1), (3.5, 0.55, 1.55), CHROME)
    B.quad("GF_Signage", [(cnt_x0 + 1.2, BD_FL + 1.22, cnt_z - 1.51), (cnt_x0 + 3.8, BD_FL + 1.22, cnt_z - 1.51),
                          (cnt_x0 + 3.8, BD_FL + 1.52, cnt_z - 1.51), (cnt_x0 + 1.2, BD_FL + 1.52, cnt_z - 1.51)],
           WHITE, GF_UV["SW_WARM"])
    # East dining side: 3 red diner booths + 3 glowing retro pinball machines!
    for bx in (bd_x1 - 5.0, bd_x1 - 3.1, bd_x1 - 1.3):
        B.box("GF_Wood", (bx, BD_FL + 0.74, bd_z_fr - 2.0), (1.15, 0.06, 0.85), BD_CREAM)
        B.cyl("GF_Metal", (bx, BD_FL, bd_z_fr - 2.0), (bx, BD_FL + 0.74, bd_z_fr - 2.0), 0.04, 0.04, 8, CHROME)
        for sz in (-0.72, 0.72):
            B.box("GF_Stucco", (bx, BD_FL + 0.48, bd_z_fr - 2.0 + sz), (1.15, 0.92, 0.46), BD_RED)
    for px in (bd_x1 - 4.4, bd_x1 - 3.2, bd_x1 - 2.0):
        B.box("GF_Stucco", (px, BD_FL + 0.72, bd_z_bk + 1.2), (0.62, 0.42, 1.25), BD_YELLOW)
        B.box("GF_Stucco", (px, BD_FL + 1.38, bd_z_bk + 0.72), (0.68, 0.78, 0.24), BD_RED)
        for lx in (-0.25, 0.25):
            for lz in (-0.48, 0.48):
                B.cyl("GF_Metal", (px + lx, BD_FL, bd_z_bk + 1.2 + lz), (px + lx, BD_FL + 0.52, bd_z_bk + 1.2 + lz), 0.022, 0.022, 6, CHROME)
        B.quad("GF_Signage", [(px - 0.30, BD_FL + 1.05, bd_z_bk + 0.85), (px + 0.30, BD_FL + 1.05, bd_z_bk + 0.85),
                              (px + 0.30, BD_FL + 1.72, bd_z_bk + 0.85), (px - 0.30, BD_FL + 1.72, bd_z_bk + 0.85)],
               WHITE, GF_UV["PINBALL_SCREEN"])
    # Warm retro hanging globe pendants inside Baby Doll Pizza
    for px in (bd_x0 + 1.8, bd_x0 + 4.4, bd_x0 + 7.2, bd_x0 + 10.4, bd_x1 - 1.8):
        add_pendant_globe(B, "GF_Metal", "GF_Signage", (px, BD_FL + 2.74, bd_z_fr - 1.85), BD_EAVE - 0.12, 0.16, GF_UV["SW_WARM"])

    # 3 Sidewalk Bistro Cafe Tables + 1 Red/White Patio Umbrella + Terracotta Herb Planters outside Baby Doll Pizza!
    for ti, tx in enumerate((bd_x0 + 1.9, bd_x0 + 4.3, bd_x1 - 2.4)):
        tz = bd_se[1] + 1.15
        ty = dem(tx, tz) + WALK_LIFT
        B.cyl("GF_Metal", (tx, ty, tz), (tx, ty + 0.74, tz), 0.03, 0.03, 8, IRON_BLACK)
        B.cyl("GF_Metal", (tx, ty + 0.02, tz), (tx, ty + 0.06, tz), 0.28, 0.28, 10, IRON_BLACK)
        B.cyl("GF_Stucco", (tx, ty + 0.74, tz), (tx, ty + 0.78, tz), 0.42, 0.42, 12, BD_CREAM)
        for sx in (-0.58, 0.58):
            B.box("GF_Stucco", (tx + sx, ty + 0.44, tz), (0.38, 0.05, 0.38), BD_RED)
            B.box("GF_Metal", (tx + sx + (0.18 if sx > 0 else -0.18), ty + 0.68, tz), (0.04, 0.48, 0.38), IRON_BLACK)
            for clx in (-0.15, 0.15):
                for clz in (-0.15, 0.15):
                    B.cyl("GF_Metal", (tx + sx + clx, ty, tz + clz), (tx + sx + clx, ty + 0.44, tz + clz), 0.014, 0.014, 5, IRON_BLACK)
        if ti == 2:
            B.cyl("GF_Metal", (tx, ty + 0.78, tz), (tx, ty + 2.38, tz), 0.024, 0.024, 8, IRON_BLACK)
            nseg = 10
            apex = (tx, ty + 2.46, tz)
            rim = [(tx + 1.05 * math.cos(2 * math.pi * k / nseg), ty + 2.10, tz + 1.05 * math.sin(2 * math.pi * k / nseg))
                   for k in range(nseg)]
            for k in range(nseg):
                nk = (k + 1) % nseg
                uc = BD_RED if k % 2 == 0 else BD_CREAM
                B.face("GF_Stucco", [rim[nk], rim[k], apex], [(0.0, 0.0), (1.0, 0.0), (0.5, 1.0)], uc)
                B.face("GF_Stucco", [rim[k], rim[nk], apex], [(0.0, 0.0), (1.0, 0.0), (0.5, 1.0)], mul(uc, 0.72))
        B.prop_box((tx, ty + 0.40, tz), (1.35, 0.82, 0.90))
    # Terracotta herb planters flanking Baby Doll Pizza red entry door
    for px in (bd_x0 + 5.45, bd_x0 + 7.85):
        pz = bd_se[1] + 0.38
        py = dem(px, pz) + WALK_LIFT
        B.cyl("GF_RedBrick", (px, py, pz), (px, py + 0.48, pz), 0.22, 0.28, 10, GF_BRICK_RED)
        B.sphere("GF_Stucco", (px, py + 0.68, pz), 0.30, seg_u=8, seg_v=5, col=BS_SHRUB)

    # --- WEST HALF: BONFIRE LOUNGE (u = 0 .. u_split, 2821 SE Stark St) ---
    B.set_obj("BabyDoll_Bonfire_Shell")
    bf_sill = BF_FL + 0.72
    bf_head = BF_FL + 3.04
    bf_openings = [
        (0.85, 5.25, bf_sill, bf_head),     # West lounge window
        (6.05, 7.85, BF_FL, bf_head),       # Recessed entry door
        (8.65, u_split - 0.85, bf_sill, bf_head),  # East lounge window
    ]
    w_bd_s.holes("GF_RedBrick", 0.0, u_split, BOT, BF_PARA, bf_openings, reveal=0.20, col=BF_CHARCOAL)
    w_bd_s.b("GF_Concrete", -0.02, u_split, BOT, BF_FL + 0.08, -0.04, 0.05, CONCRETE_C, top=True)
    w_bd_s.b("GF_Wood", -0.02, u_split, bf_head + 0.04, bf_head + 0.18, 0.0, 0.11, BF_AMBER_WOOD)
    w_bd_s.b("GF_Metal", -0.04, u_split, BF_PARA - 0.02, BF_PARA + 0.08, -0.30, 0.12, IRON_BLACK)
    for a, b_u in ((0.85, 5.25), (8.65, u_split - 0.85)):
        w_bd_s.b("GF_Metal", a, b_u, bf_sill, bf_sill + 0.06, -0.18, 0.03, IRON_BLACK)
        w_bd_s.b("GF_Metal", a, b_u, bf_head - 0.06, bf_head, -0.18, 0.03, IRON_BLACK)
        w_bd_s.b("GF_Metal", (a + b_u) * 0.5 - 0.025, (a + b_u) * 0.5 + 0.025, bf_sill, bf_head, -0.14, 0.02, IRON_BLACK)
        w_bd_s.q("GF_Glass", a + 0.05, b_u - 0.05, bf_sill + 0.06, bf_head - 0.06, -0.07, GLASS_PUB)
    w_bd_s.b("GF_Wood", 6.10, 7.80, BF_FL, BF_FL + 2.38, -0.28, -0.20, GF_WALNUT)
    w_bd_s.q("GF_Glass", 6.26, 7.64, BF_FL + 0.95, BF_FL + 2.24, -0.19, GLASS_PUB)
    add_striped_awning(B, "GF_Stucco", "GF_Metal", w_bd_s, 0.65, u_split - 0.65,
                       bf_head - 0.48, out=1.08, drop=0.54, col1=CHARCOAL, col2=SLATE_DARK, stripes=12, scallops=False)
    # Bonfire Lounge illuminated fascia, gooseneck lamps & window neon
    w_bd_s.b("GF_Metal", 2.40, u_split - 2.40, bf_head + 0.26, BF_PARA - 0.30, 0.02, 0.16, IRON_BLACK)
    w_bd_s.q("GF_Signage", 2.48, u_split - 2.48, bf_head + 0.32, BF_PARA - 0.36, 0.17, WHITE, GF_UV["BF_FASCIA"])
    for gx in (3.6, 6.2, 8.8, 11.4):
        add_gooseneck_lamp(B, "GF_Metal", "GF_Signage", w_bd_s, gx, BF_PARA - 0.24, 0.04, GF_UV["SW_WARM"])
    for du in [0.30 + k * 0.48 for k in range(int((u_split - 0.6) / 0.48))]:
        w_bd_s.b("GF_RedBrick", du, du + 0.18, BF_PARA - 0.28, BF_PARA - 0.14, 0.0, 0.09, mul(BF_CHARCOAL, 0.90))
    w_bd_s.q("GF_Signage", 1.50, 4.50, BF_FL + 1.60, BF_FL + 2.22, -0.22, WHITE, GF_UV["BF_NEON"])
    # Warm lit Bonfire Lounge interior behind windows (booths, bar counter, barstools & pendants!)
    bf_x0, bf_x1 = bd_sw[0] + 0.25, bd_sw[0] + u_split - 0.25
    B.quad("GF_Wood", [(bf_x0, BF_FL, bd_z_fr), (bf_x1, BF_FL, bd_z_fr), (bf_x1, BF_FL, bd_z_bk), (bf_x0, BF_FL, bd_z_bk)], GF_WALNUT)
    B.quad("GF_Signage", [(bf_x0, BF_FL, bd_z_bk + 0.2), (bf_x1, BF_FL, bd_z_bk + 0.2),
                          (bf_x1, BF_EAVE - 0.15, bd_z_bk + 0.2), (bf_x0, BF_EAVE - 0.15, bd_z_bk + 0.2)], WHITE, GF_UV["GF_ART_WALL"])
    B.box("GF_Wood", (bf_x0 + 4.4, BF_FL + 0.54, bd_z_fr - 3.6), (5.2, 1.08, 0.78), GF_WALNUT)
    for si in range(5):
        sx = bf_x0 + 2.2 + si * 1.05
        B.cyl("GF_Metal", (sx, BF_FL, bd_z_fr - 2.85), (sx, BF_FL + 0.72, bd_z_fr - 2.85), 0.03, 0.03, 8, IRON_BLACK)
        B.cyl("GF_Wood", (sx, BF_FL + 0.72, bd_z_fr - 2.85), (sx, BF_FL + 0.78, bd_z_fr - 2.85), 0.18, 0.18, 8, BF_AMBER_WOOD)
    for bx in (bf_x1 - 4.6, bf_x1 - 2.0):
        B.box("GF_Wood", (bx, BF_FL + 0.74, bd_z_fr - 2.2), (1.15, 0.06, 0.85), BF_AMBER_WOOD)
        B.cyl("GF_Metal", (bx, BF_FL, bd_z_fr - 2.2), (bx, BF_FL + 0.74, bd_z_fr - 2.2), 0.04, 0.04, 8, IRON_BLACK)
        for sz in (-0.70, 0.70):
            B.box("GF_Wood", (bx, BF_FL + 0.48, bd_z_fr - 2.2 + sz), (1.15, 0.90, 0.44), GF_WALNUT)
    for px in (bf_x0 + 2.4, bf_x0 + 5.6, bf_x0 + 9.2, bf_x1 - 2.2):
        add_pendant_globe(B, "GF_Metal", "GF_Signage", (px, BF_FL + 2.70, bd_z_fr - 2.0), BF_EAVE - 0.15, 0.16, GF_UV["SW_WARM"])

    # East, North & West perimeter walls + flat roof + HVACs of 1N1E36CC-5400-B1
    B.set_obj("BabyDoll_Bonfire_Roof")
    for pa, pb, col_w in ((bd_se, bd_ne, BD_YELLOW), (bd_ne, bd_nw, CONCRETE_C), (bd_nw, bd_sw, BF_CHARCOAL)):
        w_per = Wall(B, pa, pb)
        w_per.q("GF_RedBrick", 0.0, w_per.L, BOT, BD_PARA, 0.0, mul(col_w, 0.88), grime=True)
        w_per.b("GF_Metal", -0.04, w_per.L + 0.04, BD_PARA - 0.02, BD_PARA + 0.08, -0.30, 0.08, IRON_BLACK)
        B.quad("GF_RedBrick", [w_per.p(w_per.L, BD_ROOF, -0.26), w_per.p(0.0, BD_ROOF, -0.26),
                               w_per.p(0.0, BD_PARA, -0.26), w_per.p(w_per.L, BD_PARA, -0.26)], mul(CONCRETE_C, 0.80))
    B.poly_flat("GF_Concrete", [bd_sw, bd_se, bd_ne, bd_nw], BD_ROOF, ROOF_TAR)
    # Pizza oven exhaust hood + rooftop HVACs + skylights on Baby Doll / Bonfire flat roof
    B.cyl("GF_Metal", (bd_x0 + 4.5, BD_ROOF, bd_z_fr - 4.8), (bd_x0 + 4.5, BD_ROOF + 1.55, bd_z_fr - 4.8), 0.34, 0.30, 10, GALV)
    B.cyl("GF_Metal", (bd_x0 + 4.5, BD_ROOF + 1.55, bd_z_fr - 4.8), (bd_x0 + 4.5, BD_ROOF + 1.95, bd_z_fr - 4.8), 0.48, 0.22, 10, CHARCOAL)
    for hx, hz in ((bd_x0 + 9.0, bd_z_bk - 6.0), (bf_x0 + 5.0, bd_z_bk - 7.5), (bf_x0 + 10.5, bd_z_bk - 14.0)):
        add_hvac(B, "GF_Metal", hx, hz, BD_ROOF, 2.3, 1.5, h=0.88)
    for sx, sz in ((bd_x0 + 6.5, bd_z_bk - 14.0), (bf_x0 + 7.5, bd_z_bk - 18.0)):
        add_skylight(B, "GF_Metal", "GF_Glass", sx, sz, BD_ROOF, 1.65, 1.25)

    # =========================================================================
    # PART C: GANGWAY IRON GATE, DRAPED STARK ST SIDEWALK & STREET FURNITURE
    # =========================================================================
    B.set_obj("Stark_Streetscape")
    # Black wrought-iron security gate spanning the 1.77m gangway between Baby Doll & Goodfoot
    gw_x0, gw_x1 = bd_se[0], gf_sw[0]
    gw_z = gf_sw[1] - 0.55
    gw_y = dem((gw_x0 + gw_x1) * 0.5, gw_z) + WALK_LIFT
    B.box("GF_Metal", ((gw_x0 + gw_x1) * 0.5, gw_y + 2.35, gw_z), (gw_x1 - gw_x0, 0.08, 0.08), IRON_BLACK)
    B.box("GF_Metal", ((gw_x0 + gw_x1) * 0.5, gw_y + 0.14, gw_z), (gw_x1 - gw_x0, 0.08, 0.08), IRON_BLACK)
    for gi in range(9):
        gx = gw_x0 + 0.12 + gi * ((gw_x1 - gw_x0 - 0.24) / 8.0)
        B.cyl("GF_Metal", (gx, gw_y + 0.14, gw_z), (gx, gw_y + 2.35, gw_z), 0.016, 0.016, 5, IRON_BLACK)

    # Continuous draped concrete sidewalk across the entire 44m Stark St frontage
    B.drape("GF_Concrete", min_x - 0.20, max_x + 0.80, max_z - 0.08, max_z + 2.65, WALK_LIFT, step=3.2, col=CONCRETE_C)
    B.skirt("GF_Concrete", [(max_x + 0.80, max_z + 2.65), (min_x - 0.20, max_z + 2.65)], WALK_LIFT, down=0.28, col=LIMESTONE)

    # 2 Portland black U-shaped bike racks along SE Stark St curb
    add_bike_rack(B, "GF_Metal", gf_sw[0] + 1.85, max_z + 2.05, yaw=0.0)
    add_bike_rack(B, "GF_Metal", bd_se[0] - 5.40, max_z + 2.05, yaw=0.0)

    # =========================================================================
    # PART D: EXACT JOLT COLLIDER MARKERS (GoodfootBabyDoll_Markers)
    # =========================================================================
    B.solid(min(xs_gf), max(xs_gf), BOT, GF_PARA, min(zs_gf), max(zs_gf))          # Goodfoot 2-story brick
    B.solid(bd_sw[0] + u_split, max(xs_bd), BOT, BD_PARA, min(zs_bd), max(zs_bd))  # Baby Doll Pizza east half
    B.solid(min(xs_bd), bd_sw[0] + u_split, BOT, BF_PARA, min(zs_bd), max(zs_bd))  # Bonfire Lounge west half
    B.solid(gw_x0, gw_x1, BOT, gw_y + 2.40, gw_z - 0.12, gw_z + 0.12)              # Gangway gate
    B.floor_slab(min_x, max_x, max_z, max_z + 2.60, WALK_LIFT)                     # Walkable Stark St sidewalk

    return B, (min_x, max_x, min_z, max_z), min_dem


# =============================================================================
# 6. PURE-NUMPY 2048x2048 PBR TEXTURE & SIGNAGE ENGINE (NO PIL)
# =============================================================================

def spectral(n: int, beta: float = 1.8, lo: int = 1, hi=None, seed: int = 0):
    """Tileable 1/f noise in [0, 1]."""
    g = np.random.default_rng(seed)
    f = np.hypot(*np.meshgrid(np.fft.fftfreq(n) * n, np.fft.fftfreq(n) * n))
    amp = np.where((f >= lo) & (f <= (hi or n)), 1.0 / np.maximum(f, 1.0) ** beta, 0.0)
    a = np.fft.ifft2(amp * np.exp(2j * np.pi * g.random((n, n)))).real
    a = (a - a.mean()) / (a.std() + 1e-9)
    return np.clip(a * 0.18 + 0.5, 0.0, 1.0)


def up(a, n: int):
    m = a.shape[0]
    t = np.arange(n) * m / n
    i = t.astype(int)
    f = t - i
    a = a[i] * (1.0 - f)[:, None] + a[(i + 1) % m] * f[:, None]
    return a[:, i] * (1.0 - f)[None] + a[:, (i + 1) % m] * f[None]


def normal_from(h, k: float):
    dx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * k
    dy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * k
    n = np.dstack([-dx, dy, np.ones_like(h)])
    return n / np.linalg.norm(n, axis=2, keepdims=True) * 0.5 + 0.5


def orm(rough, metal=0.0, ao=None):
    r = np.clip(rough, 0.02, 0.99)
    o = np.ones_like(r) if ao is None else np.clip(ao, 0.0, 1.0)
    m = np.full_like(r, metal) if isinstance(metal, (int, float)) else np.clip(metal, 0.0, 1.0)
    return np.dstack([o, r, m])


def write_png(path: Path, a):
    a = (np.clip(a, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)
    h, w, c = a.shape
    raw = np.zeros((h, w * c + 1), dtype=np.uint8)
    raw[:, 1:] = a.reshape(h, -1)
    raw[1:, 1:] -= a[:-1].reshape(h - 1, -1)
    raw[1:, 0] = 2
    ch = lambda tag, data: struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + ch(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, {3: 2, 4: 6}[c], 0, 0, 0))
        + ch(b"IDAT", zlib.compress(raw.tobytes(), 6))
        + ch(b"IEND", b"")
    )


def ensure_min_peak(rgb, min_val: float = 0.88):
    """Ensure even dark textures contain natural bright mineral highlights so peak RGB >= 224."""
    if float(rgb.max()) < min_val:
        h, w = rgb.shape[:2]
        rng = np.random.default_rng(777)
        ys = rng.integers(8, h - 8, size=64)
        xs = rng.integers(8, w - 8, size=64)
        rgb[ys, xs] = np.maximum(rgb[ys, xs], min_val)
    return rgb


def _load_font(font_path: str):
    p = Path(font_path)
    if p.exists():
        return bpy.data.fonts.load(str(p), check_existing=True)
    return bpy.data.fonts.get("Bfont") or list(bpy.data.fonts)[0]


def text_mesh(body: str, res: int = 4, font_path: str = FONT_BOLD):
    cu = bpy.data.curves.new("tmp_txt", "FONT")
    cu.font = _load_font(font_path)
    cu.body = body
    cu.resolution_u = res
    cu.extrude = 0.0
    cu.align_x = "LEFT"
    ob = bpy.data.objects.new("tmp_txt", cu)
    bpy.context.scene.collection.objects.link(ob)
    bpy.context.view_layer.update()
    me = ob.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh()
    me.calc_loop_triangles()
    vs = np.array([v.co[:] for v in me.vertices], dtype=float)
    ts = [tuple(t.vertices) for t in me.loop_triangles]
    ob.to_mesh_clear()
    bpy.data.objects.remove(ob)
    bpy.data.curves.remove(cu)
    return vs, ts


def raster_tris(shape, tris, ss: int = 2):
    H, W = shape
    m = np.zeros((H * ss, W * ss), dtype=bool)
    for t in tris:
        p = np.asarray(t, dtype=float) * ss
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


def text_mask(shape, body: str, cx: float, cy: float, width: float, height=None,
              font_path: str = FONT_BOLD, ss: int = 2):
    vs, ts = text_mesh(body, res=4, font_path=font_path)
    if len(vs) == 0:
        return np.zeros(shape, dtype=float)
    lo, hi = vs.min(0), vs.max(0)
    dx = max(float(hi[0] - lo[0]), 1e-6)
    dy = max(float(hi[1] - lo[1]), 1e-6)
    k = width / dx
    if height is not None:
        k = min(k, height / dy)
    P = np.c_[cx + (vs[:, 0] - (lo[0] + hi[0]) * 0.5) * k, cy - (vs[:, 1] - (lo[1] + hi[1]) * 0.5) * k]
    return raster_tris(shape, [P[list(t)] for t in ts], ss=ss)


def soft_glow(mask, passes: int = 5):
    g = mask.astype(float).copy()
    for _ in range(passes):
        g = (g + np.roll(g, 1, 0) + np.roll(g, -1, 0) + np.roll(g, 1, 1) + np.roll(g, -1, 1)) * 0.2
    return np.clip(g * 2.1, 0.0, 1.0)


def over(img, mask, col255):
    m = np.clip(mask, 0.0, 1.0)[..., None]
    img[:] = img * (1.0 - m) + (np.array(col255, dtype=float) / 255.0) * m


def add_glow(img, mask, col255, strength: float = 1.0):
    m = np.clip(mask, 0.0, 1.0)[..., None] * strength
    img[:] = np.clip(img + (np.array(col255, dtype=float) / 255.0) * m, 0.0, 1.0)


def _uv_px(n: int, r):
    return int(r[0] * n), int(r[2] * n), int((1.0 - r[3]) * n), int((1.0 - r[1]) * n)


def paint_region_text(alb, em, r, lines, bg255, border255=None, emit_bg=0.0, n=TEX_RES):
    """Draw a crisp framed sign panel with multi-line typography and emissive glow into a 2048px atlas."""
    x0, x1, y0, y1 = _uv_px(n, r)
    h, w = y1 - y0, x1 - x0
    sub_a = np.zeros((h, w, 3), dtype=float)
    sub_e = np.zeros((h, w, 3), dtype=float)
    sub_a[:] = np.array(bg255, dtype=float) / 255.0
    if emit_bg > 0.0:
        sub_e[:] = sub_a * emit_bg
    if border255 is not None:
        bw = max(4, min(h, w) // 26)
        bcol = np.array(border255, dtype=float) / 255.0
        sub_a[:bw, :] = bcol; sub_a[-bw:, :] = bcol
        sub_a[:, :bw] = bcol; sub_a[:, -bw:] = bcol
        sub_e[:bw, :] = np.maximum(sub_e[:bw, :], bcol * 0.45)
        sub_e[-bw:, :] = np.maximum(sub_e[-bw:, :], bcol * 0.45)
        sub_e[:, :bw] = np.maximum(sub_e[:, :bw], bcol * 0.45)
        sub_e[:, -bw:] = np.maximum(sub_e[:, -bw:], bcol * 0.45)
    for body, fy, fw, fh, col255, em_s, fpath in lines:
        mk = text_mask((h, w), body, w * 0.5, h * fy, w * fw, h * fh, font_path=fpath, ss=2)
        over(sub_a, mk, col255)
        if em_s > 0.0:
            add_glow(sub_e, mk, col255, em_s)
            add_glow(sub_e, soft_glow(mk, 4), col255, em_s * 0.35)
    alb[y0:y1, x0:x1] = np.clip(sub_a, 0.0, 1.0)
    em[y0:y1, x0:x1] = np.clip(sub_e, 0.0, 1.0)


def tex_brick(seed: int = 1928, neutral_bright: bool = True):
    """2048x2048 running-bond commercial brick (neutral-bright for vertex-color tinting)."""
    n = TEX_RES
    rng = np.random.default_rng(seed)
    rows, cols = 32, 10
    rh, cw = n // rows, n // cols
    y, x = np.mgrid[0:n, 0:n]
    r = np.minimum(y // rh, rows - 1)
    xs = (x + (r % 2) * (cw // 2)) % n
    c = np.minimum(xs // cw, cols - 1)

    tone = rng.uniform(0.78, 1.14, (rows, cols))[r, c]
    clinker = (rng.random((rows, cols)) < 0.10)[r, c].astype(float)
    fine = spectral(n, 0.65, 36, seed=seed + 1)
    mid = up(spectral(512, 1.6, 2, 48, seed=seed + 2), n)

    base = (0.86 - 0.14 * clinker) * tone * (0.90 + 0.18 * (fine - 0.5) + 0.14 * (mid - 0.5))
    col = np.dstack([base, base * 0.96, base * 0.92]) if neutral_bright else np.dstack([base * 0.78, base * 0.44, base * 0.36])

    dy = np.minimum(y % rh, rh - 1 - (y % rh))
    dx = np.minimum(xs % cw, cw - 1 - (xs % cw))
    edge = np.minimum(dy, dx)
    mortar = np.clip(1.0 - (edge - 2.2) / 3.0, 0.0, 1.0)
    mcol = np.dstack([0.64 + 0.10 * (fine - 0.5), 0.62 + 0.10 * (fine - 0.5), 0.58 + 0.09 * (fine - 0.5)])
    col = col * (1.0 - mortar[..., None]) + mcol * mortar[..., None]
    col = ensure_min_peak(np.clip(col, 0.0, 1.0), 0.88)

    h = (1.0 - mortar) * (0.65 + 0.22 * fine + 0.15 * mid) - 0.44 * mortar
    norm = normal_from(h, 3.2)
    rough = 0.80 + 0.14 * mortar - 0.10 * (fine - 0.5)
    ao = 1.0 - 0.28 * mortar
    return col, norm, orm(rough, 0.0, ao)


def tex_stucco_canvas(seed: int = 201):
    """2048x2048 neutral-bright fine stucco / woven awning fabric texture (tinted by vertex color)."""
    n = TEX_RES
    fine = spectral(n, 0.62, 44, seed=seed)
    mid = up(spectral(512, 1.5, 2, 36, seed=seed + 1), n)
    a = 0.90 + 0.08 * (fine - 0.5) + 0.09 * (mid - 0.5)
    col = ensure_min_peak(np.clip(np.dstack([a, a * 0.995, a * 0.985]), 0.0, 1.0), 0.92)
    norm = normal_from(fine * 0.60 + mid * 0.40, 2.0)
    rough = 0.78 + 0.14 * (mid - 0.5)
    return col, norm, orm(rough, 0.0)


def tex_cedar_wood(seed: int = 211):
    """2048x2048 neutral-bright horizontal planked cedar / timber wood texture."""
    n = TEX_RES
    y, x = np.mgrid[0:n, 0:n]
    planks = 16
    ph = n // planks
    seam = np.clip(1.0 - np.minimum(y % ph, ph - 1 - (y % ph)) / 3.0, 0.0, 1.0)
    grain = np.tile(spectral(512, 1.15, 4, 96, seed=seed)[:, :1], (1, 512))
    grain = up(grain, n)
    fine = spectral(n, 0.70, 40, seed=seed + 1)
    a = 0.88 + 0.12 * (grain - 0.5) + 0.08 * (fine - 0.5) - 0.24 * seam
    col = ensure_min_peak(np.clip(np.dstack([a, a * 0.985, a * 0.96]), 0.0, 1.0), 0.90)
    norm = normal_from(grain * 0.55 + fine * 0.30 - seam * 0.75, 2.4)
    rough = 0.64 + 0.16 * (grain - 0.5) + 0.14 * seam
    return col, norm, orm(rough, 0.0, 1.0 - 0.28 * seam)


def tex_concrete(seed: int = 221):
    """2048x2048 brushed concrete sidewalk & roof texture."""
    n = TEX_RES
    fine = spectral(n, 0.55, 60, seed=seed)
    mid = up(spectral(512, 1.6, 2, 40, seed=seed + 1), n)
    y, x = np.mgrid[0:n, 0:n]
    seam = np.maximum(
        np.clip(1.0 - np.abs((x % 512) - 256) / 3.2, 0.0, 1.0),
        np.clip(1.0 - np.abs((y % 512) - 256) / 3.2, 0.0, 1.0),
    )
    a = 0.84 + 0.12 * (fine - 0.5) + 0.16 * (mid - 0.5) - 0.22 * seam
    col = ensure_min_peak(np.clip(np.dstack([a, a * 0.992, a * 0.978]), 0.0, 1.0), 0.88)
    norm = normal_from(fine * 0.5 + mid * 0.4 - seam * 0.65, 2.3)
    rough = 0.86 - 0.10 * (fine - 0.5)
    return col, norm, orm(rough, 0.0, 1.0 - 0.24 * seam)


def tex_metal(seed: int = 231):
    """2048x2048 brushed architectural metal (tinted by vertex color)."""
    n = TEX_RES
    streak = np.tile(spectral(512, 0.7, 8, seed=seed)[:1], (512, 1))
    streak = up(streak, n)
    mid = up(spectral(512, 1.3, 3, 40, seed=seed + 1), n)
    a = 0.90 + 0.10 * (streak - 0.5) + 0.08 * (mid - 0.5)
    col = ensure_min_peak(np.clip(np.dstack([a, a, a * 1.01]), 0.0, 1.0), 0.92)
    norm = normal_from(streak * 0.6 + mid * 0.3, 1.4)
    rough = 0.36 + 0.14 * (mid - 0.5)
    return col, norm, orm(rough, 0.65)


def tex_belmont_signage():
    """2048x2048 Belmont Station illuminated signage, craft-beer cooler wall & draft list atlas."""
    n = TEX_RES
    alb = np.full((n, n, 3), 0.12, dtype=float)
    em = np.zeros((n, n, 3), dtype=float)

    # 1. MAIN FASCIA: BELMONT STATION • BIERCAFE & BOTTLE SHOP
    paint_region_text(alb, em, BS_UV["MAIN_FASCIA"], [
        ("BELMONT STATION", 0.38, 0.84, 0.44, (248, 206, 98), 0.95, FONT_IMPACT),
        ("BIERCAFE  •  BOTTLE SHOP  •  EST. 1997", 0.78, 0.78, 0.22, (244, 238, 222), 0.72, FONT_BOLD),
    ], bg255=(36, 26, 22), border255=(214, 166, 68), emit_bg=0.14)

    # 2. WEST 45TH AVE FASCIA: BIERCAFE • 30+ TAPS • 1,400+ BOTTLES
    paint_region_text(alb, em, BS_UV["WEST_FASCIA"], [
        ("BIERCAFE  •  30+ CRAFT TAPS", 0.38, 0.84, 0.42, (246, 224, 152), 0.90, FONT_BOLD),
        ("1,400+ BOTTLES & CANS  •  BEER GARDEN PATIO", 0.78, 0.82, 0.22, (162, 224, 152), 0.68, FONT_BOLD),
    ], bg255=(28, 42, 32), border255=(214, 166, 68), emit_bg=0.14)

    # 3. CHAMFER CORNER ENTRY SIGN
    paint_region_text(alb, em, BS_UV["CHAMFER_SIGN"], [
        ("BELMONT", 0.28, 0.82, 0.30, (248, 206, 98), 0.95, FONT_IMPACT),
        ("STATION", 0.56, 0.80, 0.28, (248, 206, 98), 0.95, FONT_IMPACT),
        ("4500 SE STARK ST", 0.83, 0.74, 0.16, (242, 236, 224), 0.70, FONT_BOLD),
    ], bg255=(40, 24, 22), border255=(224, 174, 72), emit_bg=0.16)

    # 4. BLADE SIGN (PROJECTING)
    paint_region_text(alb, em, BS_UV["BLADE_SIGN"], [
        ("BELMONT", 0.22, 0.84, 0.20, (248, 206, 98), 0.95, FONT_IMPACT),
        ("STATION", 0.44, 0.84, 0.20, (248, 206, 98), 0.95, FONT_IMPACT),
        ("BOTTLE", 0.68, 0.78, 0.16, (244, 240, 230), 0.80, FONT_BOLD),
        ("SHOP", 0.84, 0.64, 0.16, (152, 228, 146), 0.80, FONT_BOLD),
    ], bg255=(26, 38, 28), border255=(224, 176, 72), emit_bg=0.22)

    # 5. GLOWING OPEN + CRAFT BEER NEON
    paint_region_text(alb, em, BS_UV["OPEN_NEON"], [
        ("OPEN", 0.38, 0.78, 0.46, (255, 72, 62), 1.0, FONT_IMPACT),
        ("COLD CRAFT BEER", 0.78, 0.86, 0.22, (255, 206, 84), 0.95, FONT_BOLD),
    ], bg255=(20, 18, 20), border255=(255, 92, 72), emit_bg=0.06)

    # 6. LIT BIERCAFE CHALKBOARD DRAFT LIST
    paint_region_text(alb, em, BS_UV["DRAFT_BOARD"], [
        ("ON TAP TODAY", 0.14, 0.82, 0.14, (252, 212, 92), 0.88, FONT_BOLD),
        ("1. PFREIM PILSNER     $7", 0.30, 0.84, 0.09, (242, 242, 234), 0.68, FONT_BOLD),
        ("2. BREAKSIDE IPA      $7", 0.43, 0.84, 0.09, (186, 236, 174), 0.68, FONT_BOLD),
        ("3. WAYFINDER HELLES   $7", 0.56, 0.84, 0.09, (242, 242, 234), 0.68, FONT_BOLD),
        ("4. FORT GEORGE STOUT  $8", 0.69, 0.84, 0.09, (252, 210, 146), 0.68, FONT_BOLD),
        ("5. BELGIAN SAISON     $9", 0.82, 0.84, 0.09, (242, 242, 234), 0.68, FONT_BOLD),
    ], bg255=(26, 30, 28), border255=(146, 102, 58), emit_bg=0.20)

    # 7. ILLUMINATED CRAFT-BEER COOLER WALL (rows of colorful lit beer bottles & cans!)
    x0, x1, y0, y1 = _uv_px(n, BS_UV["COOLER_WALL"])
    ch, cw = y1 - y0, x1 - x0
    sub_a = np.full((ch, cw, 3), 0.88, dtype=float)
    sub_e = np.full((ch, cw, 3), 0.52, dtype=float)
    rng = np.random.default_rng(4500)
    palette = [
        (0.76, 0.42, 0.12), (0.18, 0.52, 0.24), (0.86, 0.68, 0.14),
        (0.68, 0.18, 0.18), (0.20, 0.44, 0.72), (0.90, 0.86, 0.74),
        (0.32, 0.22, 0.16), (0.84, 0.48, 0.16),
    ]
    n_shelves = 6
    sh = ch // n_shelves
    for s in range(n_shelves):
        sy0 = s * sh
        # Shelf steel bar
        sub_a[sy0 + sh - 10:sy0 + sh, :] = (0.22, 0.24, 0.26)
        sub_e[sy0 + sh - 10:sy0 + sh, :] = (0.04, 0.04, 0.04)
        # Overhead LED strip glow under upper shelf
        sub_a[sy0:sy0 + 7, :] = (1.0, 0.98, 0.92)
        sub_e[sy0:sy0 + 7, :] = (0.95, 0.92, 0.84)
        # Rows of colorful craft-beer bottles & tallboy cans
        bx = 10
        while bx < cw - 20:
            bw = int(rng.integers(14, 26))
            bh = int(rng.integers(int(sh * 0.52), int(sh * 0.78)))
            col_b = palette[int(rng.integers(0, len(palette)))]
            by0 = sy0 + sh - 10 - bh
            by1 = sy0 + sh - 10
            sub_a[by0:by1, bx:bx + bw] = col_b
            sub_e[by0:by1, bx:bx + bw] = tuple(c * 0.48 for c in col_b)
            # Label band across middle of bottle/can
            sub_a[by0 + bh // 3:by0 + (2 * bh) // 3, bx + 2:bx + bw - 2] = (0.95, 0.92, 0.82)
            sub_e[by0 + bh // 3:by0 + (2 * bh) // 3, bx + 2:bx + bw - 2] = (0.62, 0.58, 0.48)
            bx += bw + int(rng.integers(4, 10))
    # Vertical glass cooler mullions
    for k in range(1, 7):
        mx = int(k * cw / 7)
        sub_a[:, mx - 5:mx + 5] = (0.14, 0.16, 0.18)
        sub_e[:, mx - 5:mx + 5] = (0.02, 0.02, 0.02)
    alb[y0:y1, x0:x1] = sub_a
    em[y0:y1, x0:x1] = sub_e

    # 8. SANDWICH BOARD & ADDRESS PLAQUE
    paint_region_text(alb, em, BS_UV["SANDWICH_BOARD"], [
        ("BELMONT", 0.24, 0.82, 0.20, (248, 206, 98), 0.35, FONT_BOLD),
        ("BEER GARDEN", 0.50, 0.84, 0.18, (162, 232, 148), 0.35, FONT_BOLD),
        ("OPEN NOW!", 0.78, 0.78, 0.20, (250, 244, 232), 0.35, FONT_BOLD),
    ], bg255=(32, 34, 32), border255=(168, 124, 72), emit_bg=0.05)

    paint_region_text(alb, em, BS_UV["ADDR_PLAQUE"], [
        ("4500", 0.42, 0.78, 0.44, (248, 224, 142), 0.70, FONT_BOLD),
        ("SE STARK", 0.78, 0.80, 0.22, (242, 238, 228), 0.50, FONT_BOLD),
    ], bg255=(34, 28, 24), border255=(214, 172, 74), emit_bg=0.10)

    # 9. EMISSIVE SWATCHES (Edison bulbs, amber pints, cooler LED, green, red)
    swatches = [
        ("SW_WARM",  (255, 228, 168), (255, 214, 134)),
        ("SW_AMBER", (236, 152, 42),  (220, 136, 36)),
        ("SW_COOL",  (238, 248, 255), (220, 240, 255)),
        ("SW_GREEN", (112, 224, 118), (92, 214, 102)),
        ("SW_RED",   (255, 76, 68),   (255, 62, 54)),
    ]
    for key, c_a, c_e in swatches:
        sx0, sx1, sy0, sy1 = _uv_px(n, BS_UV[key])
        alb[sy0:sy1, sx0:sx1] = np.array(c_a, dtype=float) / 255.0
        em[sy0:sy1, sx0:sx1] = np.array(c_e, dtype=float) / 255.0

    alb = ensure_min_peak(np.clip(alb, 0.0, 1.0), 0.92)
    em = np.clip(em, 0.0, 1.0)
    norm = np.dstack([np.full((n, n), 0.5), np.full((n, n), 0.5), np.ones((n, n))])
    rough = np.full((n, n), 0.34, dtype=float)
    return alb, norm, orm(rough, 0.08), em


def tex_goodfoot_signage():
    """2048x2048 Goodfoot marquee/neon, Baby Doll Pizza neon/menu, Bonfire signage & lit interiors atlas."""
    n = TEX_RES
    alb = np.full((n, n, 3), 0.14, dtype=float)
    em = np.zeros((n, n, 3), dtype=float)

    # 1. THE GOODFOOT NEON HEADER
    paint_region_text(alb, em, GF_UV["GF_NEON_HEADER"], [
        ("THE GOODFOOT", 0.40, 0.88, 0.48, (255, 206, 78), 1.0, FONT_IMPACT),
        ("PUB  &  LOUNGE  •  2845 SE STARK", 0.80, 0.82, 0.20, (255, 110, 74), 0.92, FONT_BOLD),
    ], bg255=(26, 18, 20), border255=(246, 182, 62), emit_bg=0.14)

    # 2. GOODFOOT MARQUEE FRONT READERBOARD
    paint_region_text(alb, em, GF_UV["GF_MARQUEE_FR"], [
        ("TONIGHT: SOUL STEW  •  LIVE FUNK", 0.34, 0.88, 0.28, (32, 24, 24), 0.0, FONT_BOLD),
        ("UPSTAIRS PUB • POOL • ART • DOWNSTAIRS LIVE", 0.72, 0.88, 0.22, (164, 24, 28), 0.0, FONT_BOLD),
    ], bg255=(252, 244, 218), border255=(164, 28, 32), emit_bg=0.78)

    # 3. GOODFOOT MARQUEE SIDE READERBOARDS
    paint_region_text(alb, em, GF_UV["GF_MARQUEE_SD"], [
        ("GOODFOOT", 0.36, 0.84, 0.38, (164, 24, 28), 0.0, FONT_IMPACT),
        ("2845 SE STARK", 0.74, 0.80, 0.24, (32, 24, 24), 0.0, FONT_BOLD),
    ], bg255=(252, 244, 218), border255=(164, 28, 32), emit_bg=0.76)

    # 4. CONCERT POSTER LIGHTBOXES
    paint_region_text(alb, em, GF_UV["GF_POSTER_1"], [
        ("SOUL", 0.28, 0.76, 0.26, (255, 224, 96), 0.88, FONT_IMPACT),
        ("STEW", 0.56, 0.76, 0.26, (255, 118, 56), 0.88, FONT_IMPACT),
        ("FRIDAYS 9PM", 0.82, 0.78, 0.14, (248, 244, 232), 0.70, FONT_BOLD),
    ], bg255=(54, 22, 64), border255=(248, 198, 72), emit_bg=0.35)

    paint_region_text(alb, em, GF_UV["GF_POSTER_2"], [
        ("LIVE", 0.26, 0.72, 0.24, (108, 236, 218), 0.88, FONT_IMPACT),
        ("MUSIC", 0.54, 0.80, 0.24, (255, 214, 86), 0.88, FONT_IMPACT),
        ("NIGHTLY", 0.82, 0.76, 0.14, (248, 244, 232), 0.70, FONT_BOLD),
    ], bg255=(24, 48, 66), border255=(108, 236, 218), emit_bg=0.35)

    # 5. GOODFOOT PUB & LOUNGE NEON WINDOW SIGN
    paint_region_text(alb, em, GF_UV["GF_PUB_NEON"], [
        ("PUB & LOUNGE", 0.36, 0.86, 0.38, (255, 92, 64), 1.0, FONT_BOLD),
        ("POOL  •  PINBALL  •  2845", 0.76, 0.84, 0.22, (255, 214, 96), 0.92, FONT_BOLD),
    ], bg255=(22, 18, 20), border255=(255, 108, 72), emit_bg=0.06)

    # 6. CARVED STONE 1915 PEDIMENT DATE PLAQUE
    paint_region_text(alb, em, GF_UV["GF_DATE_1915"], [
        ("1915", 0.50, 0.78, 0.62, (74, 66, 58), 0.0, FONT_SERIF),
    ], bg255=(216, 208, 190), border255=(146, 138, 122), emit_bg=0.0)

    # 7. BABY DOLL PIZZA RETRO FASCIA SIGN
    paint_region_text(alb, em, GF_UV["BD_FASCIA"], [
        ("BABY DOLL PIZZA", 0.40, 0.86, 0.48, (255, 244, 216), 0.95, FONT_IMPACT),
        ("2835 SE STARK  •  NY STYLE SLICES & WHOLE PIES", 0.80, 0.84, 0.20, (255, 214, 86), 0.85, FONT_BOLD),
    ], bg255=(188, 28, 28), border255=(252, 238, 188), emit_bg=0.22)

    # 8. GLOWING RED & GOLD PIZZA NEON SIGN
    paint_region_text(alb, em, GF_UV["BD_PIZZA_NEON"], [
        ("PIZZA", 0.38, 0.82, 0.52, (255, 62, 54), 1.0, FONT_IMPACT),
        ("HOT NY SLICES", 0.80, 0.84, 0.22, (255, 224, 82), 0.96, FONT_BOLD),
    ], bg255=(20, 14, 14), border255=(255, 86, 62), emit_bg=0.08)

    # 9. RETRO BABY DOLL PIZZA BADGE
    paint_region_text(alb, em, GF_UV["BD_OVAL_SIGN"], [
        ("BABY DOLL", 0.34, 0.84, 0.32, (192, 26, 26), 0.72, FONT_IMPACT),
        ("SLICE SHOP & BAR", 0.72, 0.84, 0.20, (36, 28, 24), 0.35, FONT_BOLD),
    ], bg255=(252, 222, 92), border255=(192, 26, 26), emit_bg=0.45)

    # 10. BABY DOLL PIZZA LIT BACK-COUNTER MENU BOARD
    paint_region_text(alb, em, GF_UV["BD_MENU_BOARD"], [
        ("BABY DOLL SLICES", 0.16, 0.84, 0.16, (255, 218, 86), 0.90, FONT_IMPACT),
        ("CHEESE $4   PEPPERONI $5", 0.38, 0.86, 0.12, (252, 246, 232), 0.75, FONT_BOLD),
        ("WHITE PIE  •  MEATBALL  •  VEGGIE", 0.58, 0.86, 0.11, (255, 194, 142), 0.72, FONT_BOLD),
        ("GARLIC KNOTS  •  CRAFT BEER", 0.78, 0.84, 0.11, (252, 246, 232), 0.72, FONT_BOLD),
    ], bg255=(118, 26, 24), border255=(248, 214, 102), emit_bg=0.38)

    # 11. BONFIRE LOUNGE FASCIA & WINDOW NEON (2821 SE STARK)
    paint_region_text(alb, em, GF_UV["BF_FASCIA"], [
        ("BONFIRE", 0.38, 0.84, 0.42, (255, 158, 56), 0.95, FONT_IMPACT),
        ("LOUNGE • 2821", 0.78, 0.82, 0.22, (248, 238, 216), 0.80, FONT_BOLD),
    ], bg255=(32, 26, 24), border255=(236, 128, 42), emit_bg=0.14)

    paint_region_text(alb, em, GF_UV["BF_NEON"], [
        ("COCKTAILS • POOL", 0.50, 0.86, 0.50, (255, 148, 52), 0.98, FONT_BOLD),
    ], bg255=(22, 18, 18), border255=(255, 132, 46), emit_bg=0.08)

    # 12. WARM LIT GOODFOOT UPSTAIRS PUB ART GALLERY & BACKBAR WALL
    x0, x1, y0, y1 = _uv_px(n, GF_UV["GF_ART_WALL"])
    gh, gw = y1 - y0, x1 - x0
    sub_a = np.zeros((gh, gw, 3), dtype=float)
    sub_e = np.zeros((gh, gw, 3), dtype=float)
    # Warm golden-amber pub wall gradient
    yy = np.linspace(0.0, 1.0, gh)[:, None]
    sub_a[:] = np.dstack([0.62 - 0.16 * yy, 0.42 - 0.14 * yy, 0.24 - 0.08 * yy])
    sub_e[:] = np.dstack([0.52 - 0.18 * yy, 0.32 - 0.12 * yy, 0.14 - 0.06 * yy])
    # 5 framed colorful local Portland gallery paintings + illuminated amber liquor shelf below
    art_cols = [(0.82, 0.28, 0.22), (0.24, 0.56, 0.68), (0.86, 0.68, 0.22), (0.48, 0.26, 0.62), (0.28, 0.64, 0.38)]
    for k, acol in enumerate(art_cols):
        ax0 = int(gw * (0.06 + k * 0.185))
        ax1 = ax0 + int(gw * 0.13)
        ay0, ay1 = int(gh * 0.14), int(gh * 0.54)
        sub_a[ay0:ay1, ax0:ax1] = (0.14, 0.10, 0.08)
        sub_a[ay0 + 6:ay1 - 6, ax0 + 6:ax1 - 6] = acol
        sub_e[ay0 + 6:ay1 - 6, ax0 + 6:ax1 - 6] = tuple(c * 0.65 for c in acol)
    # Glowing amber bottle bar shelf strip
    sub_a[int(gh * 0.66):int(gh * 0.84), int(gw * 0.06):int(gw * 0.94)] = (0.94, 0.68, 0.28)
    sub_e[int(gh * 0.66):int(gh * 0.84), int(gw * 0.06):int(gw * 0.94)] = (0.88, 0.58, 0.20)
    alb[y0:y1, x0:x1] = sub_a
    em[y0:y1, x0:x1] = sub_e

    # 13. PINBALL BACKGLASS
    paint_region_text(alb, em, GF_UV["PINBALL_SCREEN"], [
        ("PINBALL", 0.50, 0.82, 0.56, (255, 224, 72), 0.95, FONT_IMPACT),
    ], bg255=(46, 26, 118), border255=(255, 76, 132), emit_bg=0.55)

    # 14. EMISSIVE SWATCHES (Warm pub, red neon, gold marquee bulb, Tiffany billiard lamp, pizza pie!)
    swatches = [
        ("SW_WARM",    (255, 218, 148), (255, 198, 112)),
        ("SW_RED",     (255, 68, 58),   (255, 52, 46)),
        ("SW_GOLD",    (255, 236, 142), (255, 224, 108)),
        ("SW_TIFFANY", (98, 216, 128),  (124, 224, 118)),
    ]
    for key, c_a, c_e in swatches:
        sx0, sx1, sy0, sy1 = _uv_px(n, GF_UV[key])
        alb[sy0:sy1, sx0:sx1] = np.array(c_a, dtype=float) / 255.0
        em[sy0:sy1, sx0:sx1] = np.array(c_e, dtype=float) / 255.0

    # Pizza pie swatch with golden crust, melted mozzarella & pepperoni dots!
    px0, px1, py0, py1 = _uv_px(n, GF_UV["SW_PIZZA"])
    ph, pw = py1 - py0, px1 - px0
    yy, xx = np.mgrid[0:ph, 0:pw]
    rr = np.hypot((xx - pw * 0.5) / (pw * 0.48), (yy - ph * 0.5) / (ph * 0.48))
    p_img = np.zeros((ph, pw, 3), dtype=float)
    p_img[:] = (0.86, 0.64, 0.30)  # golden baked crust
    cheese = rr < 0.84
    p_img[cheese] = (0.96, 0.80, 0.36)
    # Pepperoni slices
    for ang in range(8):
        cx_p = pw * 0.5 + math.cos(ang * math.pi / 4.0) * pw * 0.24
        cy_p = ph * 0.5 + math.sin(ang * math.pi / 4.0) * ph * 0.24
        pep = np.hypot(xx - cx_p, yy - cy_p) < min(pw, ph) * 0.08
        p_img[pep] = (0.76, 0.16, 0.12)
    alb[py0:py1, px0:px1] = p_img
    em[py0:py1, px0:px1] = p_img * 0.58

    alb = ensure_min_peak(np.clip(alb, 0.0, 1.0), 0.92)
    em = np.clip(em, 0.0, 1.0)
    norm = np.dstack([np.full((n, n), 0.5), np.full((n, n), 0.5), np.ones((n, n))])
    rough = np.full((n, n), 0.32, dtype=float)
    return alb, norm, orm(rough, 0.08), em


# =============================================================================
# 7. BLENDER 5.3 MATERIAL BUILDER (SAVE -> RELOAD -> PACK), EXPORT & VERIFIER
# =============================================================================

def load_packed_image(tmp_dir: Path, name: str, arr, noncolor: bool):
    """Blender 5.3 bulletproof disk save -> reload -> pack."""
    p = tmp_dir / f"{name}.png"
    write_png(p, arr)
    im = bpy.data.images.load(str(p))
    im.name = name
    if noncolor:
        im.colorspace_settings.name = "Non-Color"
    im.pack()
    return im


def build_pbr_material(tmp_dir: Path, name: str, tex_tuple, prefix: str, emit_strength: float = 1.9):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    L = nt.links.new
    vc = nt.nodes.new("ShaderNodeVertexColor")
    vc.layer_name = "Color"

    if tex_tuple is None:
        L(vc.outputs["Color"], bsdf.inputs["Base Color"])
        L(vc.outputs["Alpha"], bsdf.inputs["Alpha"])
        bsdf.inputs["Roughness"].default_value = 0.06
        bsdf.inputs["Metallic"].default_value = 0.10
        return m

    def _tn(suffix, arr, noncolor):
        tn = nt.nodes.new("ShaderNodeTexImage")
        tn.image = load_packed_image(tmp_dir, f"{prefix}_{name}_{suffix}", arr, noncolor)
        return tn

    alb_node = _tn("albedo", tex_tuple[0], False)
    mx = nt.nodes.new("ShaderNodeMix")
    mx.data_type = "RGBA"
    mx.blend_type = "MULTIPLY"
    mx.inputs["Factor"].default_value = 1.0
    rgba_in = [s for s in mx.inputs if s.type == "RGBA"]
    rgba_out = [s for s in mx.outputs if s.type == "RGBA"]
    L(alb_node.outputs["Color"], rgba_in[0])
    L(vc.outputs["Color"], rgba_in[1])
    L(rgba_out[0], bsdf.inputs["Base Color"])

    if tex_tuple[1] is not None:
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nm.inputs["Strength"].default_value = 0.95
        L(_tn("normal", tex_tuple[1], True).outputs["Color"], nm.inputs["Color"])
        L(nm.outputs["Normal"], bsdf.inputs["Normal"])

    orm_node = _tn("orm", tex_tuple[2], True)
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    L(orm_node.outputs["Color"], sep.inputs[0])
    L(sep.outputs[1], bsdf.inputs["Roughness"])
    L(sep.outputs[2], bsdf.inputs["Metallic"])

    if len(tex_tuple) > 3 and tex_tuple[3] is not None:
        L(_tn("emission", tex_tuple[3], False).outputs["Color"], bsdf.inputs["Emission Color"])
        bsdf.inputs["Emission Strength"].default_value = emit_strength
    return m


def verify_glb(tmp_dir: Path, path: Path, glass_mats: set, marker_root: str,
               expected_xz: tuple, min_dem: float, tri_range: tuple):
    """Patch material flags, verify every embedded PNG is non-black, verify bounds, burial & markers."""
    raw = path.read_bytes()
    json_len = struct.unpack("<I", raw[12:16])[0]
    j = json.loads(raw[20:20 + json_len])
    bin_chunk = raw[20 + json_len + 8:]

    for m in j.get("materials", []):
        name = m["name"]
        m.pop("alphaCutoff", None)
        pbr = m.setdefault("pbrMetallicRoughness", {})
        if name in glass_mats:
            m["alphaMode"] = "BLEND"
            m["doubleSided"] = True
        else:
            m["alphaMode"] = "OPAQUE"
            m["doubleSided"] = False
            pbr.pop("baseColorFactor", None)
            if "metallicRoughnessTexture" in pbr:
                m["occlusionTexture"] = {"index": pbr["metallicRoughnessTexture"]["index"]}

    js_bytes = json.dumps(j, separators=(",", ":")).encode("utf-8")
    js_bytes += b" " * ((-len(js_bytes)) % 4)
    rest = raw[20 + json_len:]
    patched = (
        struct.pack("<4sII", b"glTF", 2, 20 + len(js_bytes) + len(rest))
        + struct.pack("<I4s", len(js_bytes), b"JSON")
        + js_bytes
        + rest
    )
    path.write_bytes(patched)

    worst_peak = 255
    for idx, im in enumerate(j.get("images", [])):
        bv = j["bufferViews"][im["bufferView"]]
        off = bv.get("byteOffset", 0)
        png = bin_chunk[off:off + bv["byteLength"]]
        assert png[:4] == b"\x89PNG", f"{path.name}: image {idx} is not a PNG!"
        chk = tmp_dir / f"verify_{path.stem}_{idx}.png"
        chk.write_bytes(png)
        bi = bpy.data.images.load(str(chk))
        bi.colorspace_settings.name = "Non-Color"
        arr = np.empty(len(bi.pixels), dtype=np.float32)
        bi.pixels.foreach_get(arr)
        rgb = arr.reshape(-1, bi.channels)[:, :3] * 255.0
        peak = int(round(float(rgb.max())))
        mean = float(rgb.mean())
        worst_peak = min(worst_peak, peak)
        print(f"  [PNG OK] {im.get('name', idx):<32s} {bi.size[0]}x{bi.size[1]}  maxRGB={peak:3d}  mean={mean:5.1f}  {len(png)/1e6:.2f} MB")
        bpy.data.images.remove(bi)
        assert peak >= MIN_PNG_PEAK, f"{path.name}: image {im.get('name', idx)} embedded too dark (maxRGB={peak})!"

    tris = 0
    min_b = [1e9, 1e9, 1e9]
    max_b = [-1e9, -1e9, -1e9]
    for mesh in j.get("meshes", []):
        for prim in mesh.get("primitives", []):
            tris += j["accessors"][prim["indices"]]["count"] // 3
            assert "COLOR_0" in prim["attributes"] and "TEXCOORD_0" in prim["attributes"], f"{path.name}: missing attributes"
            pos_acc = j["accessors"][prim["attributes"]["POSITION"]]
            for axis in range(3):
                min_b[axis] = min(min_b[axis], pos_acc["min"][axis])
                max_b[axis] = max(max_b[axis], pos_acc["max"][axis])

    nodes = j.get("nodes", [])
    root_nodes = [nd for nd in nodes if nd.get("name") == marker_root]
    assert len(root_nodes) == 1, f"{path.name}: missing marker root {marker_root}!"
    children = [nodes[ci].get("name", "") for ci in root_nodes[0].get("children", [])]
    box_children = [c for c in children if c.startswith("BOX_")]
    assert len(box_children) >= 3, f"{path.name}: expected >=3 BOX_* markers under {marker_root}, got {children}"

    ex0, ex1, ez0, ez1 = expected_xz
    burial = min_dem - min_b[1]
    print(
        f"  [VERIFY {path.name}] tris={tris:,} (target {tri_range[0]:,}..{tri_range[1]:,})  "
        f"mats={len(j.get('materials', []))}  darkestPNG={worst_peak}  burial={burial:.2f}m  "
        f"size={path.stat().st_size/1e6:.2f} MB  markers={marker_root}({len(children)} total, {len(box_children)} BOX_*)"
    )
    print(
        f"  [BOUNDS] X=[{min_b[0]:.2f}..{max_b[0]:.2f}] (footprint {ex0:.2f}..{ex1:.2f})  "
        f"Y=[{min_b[1]:.2f}..{max_b[1]:.2f}]  "
        f"Z=[{min_b[2]:.2f}..{max_b[2]:.2f}] (footprint {ez0:.2f}..{ez1:.2f})"
    )
    assert min_b[0] <= ex0 + 0.5 and max_b[0] >= ex1 - 0.5, f"{path.name}: X footprint coverage mismatch!"
    assert min_b[2] <= ez0 + 0.5 and max_b[2] >= ez1 - 0.5, f"{path.name}: Z footprint coverage mismatch!"
    assert burial >= 1.10, f"{path.name}: foundation skirt burial {burial:.2f}m < 1.10m!"
    assert tri_range[0] <= tris <= tri_range[1], (
        f"{path.name}: triangle count {tris} outside target budget {tri_range[0]}..{tri_range[1]}!"
    )
    return {"tris": tris, "bounds": (min_b, max_b), "worst_peak": worst_peak, "boxes": len(box_children)}


def export_hero_glb(tmp_dir: Path, B: HeroBuilder, mats: dict, marker_root: str,
                    out_path: Path, glass_mats: set, expected_xz: tuple, min_dem: float, tri_range: tuple):
    objs, mat_stats = B.to_objects(mats, marker_root)
    print(f"  {out_path.name} triangles by material:", mat_stats, "TOTAL:", sum(mat_stats.values()))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=str(out_path),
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
    return verify_glb(tmp_dir, out_path, glass_mats, marker_root, expected_xz, min_dem, tri_range)


# =============================================================================
# 8. 4-ANGLE 1024x768 2x2 CYCLES INSPECTION SHEET (--render <outdir>)
# =============================================================================

def render_inspection_sheet(out_dir: Path, xz_bs: tuple, xz_gf: tuple):
    """Re-import BOTH exported GLBs into a clean Cycles scene and render 4 crisp 1024x768 views -> sheet.png."""
    print(f"\n=== Rendering 4-Angle 1024x768 2x2 Cycles Inspection Sheet -> {out_dir} ===")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    bpy.ops.import_scene.gltf(filepath=str(OUT_BELMONT))
    bpy.ops.import_scene.gltf(filepath=str(OUT_GOODFOOT))

    sc = bpy.context.scene

    # Add two local asphalt ground planes draped beneath each Stark St site
    gmat = bpy.data.materials.new("PreviewAsphalt")
    gmat.use_nodes = True
    bs = gmat.node_tree.nodes["Principled BSDF"]
    bs.inputs["Base Color"].default_value = (0.12, 0.125, 0.135, 1.0)
    bs.inputs["Roughness"].default_value = 0.88
    for name, cx, cz, gy in (
        ("Ground_Belmont", (xz_bs[0] + xz_bs[1]) * 0.5, (xz_bs[2] + xz_bs[3]) * 0.5, dem(496.0, -938.0) - 0.04),
        ("Ground_Goodfoot", (xz_gf[0] + xz_gf[1]) * 0.5, (xz_gf[2] + xz_gf[3]) * 0.5, dem(-1110.0, -985.0) - 0.04),
    ):
        bpy.ops.mesh.primitive_plane_add(size=180.0, location=(cx, -cz, gy))
        pl = bpy.context.active_object
        pl.name = name
        pl.data.materials.append(gmat)

    world = bpy.data.worlds.new("StarkDuskSky")
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs[0].default_value = (0.42, 0.52, 0.68, 1.0)
    bg.inputs[1].default_value = 0.72
    sc.world = world

    sun_key = bpy.data.objects.new("SunKey", bpy.data.lights.new("SunKey", "SUN"))
    sun_key.data.energy = 3.1
    sun_key.data.color = (1.0, 0.93, 0.82)
    sun_key.data.angle = math.radians(3.5)
    sun_key.rotation_euler = (math.radians(44), math.radians(16), math.radians(-140))
    sc.collection.objects.link(sun_key)

    sun_fill = bpy.data.objects.new("SunFill", bpy.data.lights.new("SunFill", "SUN"))
    sun_fill.data.energy = 2.2
    sun_fill.data.color = (0.90, 0.94, 1.0)
    sun_fill.data.angle = math.radians(6.0)
    sun_fill.rotation_euler = (math.radians(52), math.radians(-20), math.radians(42))
    sc.collection.objects.link(sun_fill)

    cam = bpy.data.objects.new("SheetCam", bpy.data.cameras.new("SheetCam"))
    cam.data.clip_end = 1000.0
    sc.collection.objects.link(cam)
    sc.camera = cam

    sc.render.engine = "CYCLES"
    sc.cycles.samples = 40
    sc.cycles.use_denoising = False
    sc.render.resolution_x = 1024
    sc.render.resolution_y = 768
    sc.render.image_settings.file_format = "PNG"
    try:
        sc.view_settings.view_transform = "AgX"
    except Exception:
        sc.view_settings.view_transform = "Standard"

    bs_y = dem(492.0, -950.0)
    gf_y = dem(-1105.0, -973.0)
    views = [
        # 1. Belmont Station NW corner (SE 45th & SE Stark hero angle showing fascia, awnings & cooler glazing)
        ("belmont_station_nw_corner",  (472.5, bs_y + 4.8, -966.5), (495.5, bs_y + 2.4, -943.5), 32.0),
        # 2. Belmont Station SW Beer Garden & Biercafe patio close-up (tables, umbrellas, string lights!)
        ("belmont_station_beer_garden", (476.5, bs_y + 3.2, -922.5), (492.8, bs_y + 1.5, -929.5), 34.0),
        # 3. Goodfoot Pub & Lounge + Baby Doll Pizza full SE Stark St frontage
        ("goodfoot_babydoll_stark",    (-1096.0, gf_y + 6.2, -944.0), (-1108.0, gf_y + 3.4, -974.5), 30.0),
        # 4. Goodfoot marquee + arched windows & Baby Doll Pizza red/white awning close-up
        ("goodfoot_babydoll_closeup",  (-1102.5, gf_y + 3.2, -958.5), (-1101.0, gf_y + 3.3, -973.5), 34.0),
    ]

    tiles = []
    for name, cam_g, tgt_g, lens_mm in views:
        cam.data.lens = lens_mm
        cam.location = g2b(cam_g)
        direction = g2b(tgt_g) - cam.location
        cam.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
        fp = out_dir / f"{name}.png"
        sc.render.filepath = str(fp)
        bpy.ops.render.render(write_still=True)
        im = bpy.data.images.load(str(fp))
        px = np.empty(len(im.pixels), dtype=np.float32)
        im.pixels.foreach_get(px)
        tiles.append(px.reshape(im.size[1], im.size[0], im.channels))
        bpy.data.images.remove(im)
        print(f"  [Render OK] {fp}")

    h, w, c = tiles[0].shape
    sheet = np.zeros((h * 2, w * 2, c), dtype=np.float32)
    sheet[h:2 * h, 0:w] = tiles[0]
    sheet[h:2 * h, w:2 * w] = tiles[1]
    sheet[0:h, 0:w] = tiles[2]
    sheet[0:h, w:2 * w] = tiles[3]

    comp = bpy.data.images.new("v16_hero_stark_landmarks_sheet", w * 2, h * 2, alpha=(c == 4))
    comp.pixels.foreach_set(sheet.ravel())
    comp.update()
    comp.file_format = "PNG"
    sheet_path = out_dir / "sheet.png"
    comp.filepath_raw = str(sheet_path)
    comp.save()
    bpy.data.images.remove(comp)
    print(f"  [Contact Sheet OK] {sheet_path} ({w*2}x{h*2})")


# =============================================================================
# 9. DRY-RUN VERIFIER & MAIN ENTRYPOINT
# =============================================================================

def verify_dry_run(name: str, B: HeroBuilder, expected_xz: tuple, min_dem: float,
                   tri_range: tuple, marker_root: str):
    st = B.stats()
    tris = st["tris"]
    lo, hi = st["lo"], st["hi"]
    ex0, ex1, ez0, ez1 = expected_xz
    burial = min_dem - lo[1]
    boxes = [m[0] for m in B.markers if m[0].startswith("BOX_")]
    floors = [m[0] for m in B.markers if m[0].startswith("FLOOR_")]
    props = [m[0] for m in B.markers if m[0].startswith("PROP_")]

    print(f"\n=== DRY-RUN CHECK: {name} ===")
    print(f"  Triangles : {tris:,}  (budget {tri_range[0]:,}..{tri_range[1]:,})")
    print(f"  By mat    : {st['by_mat']}")
    print(f"  Filtered  : {st['dropped_deg']} degenerate, {st['dropped_dup']} duplicate")
    print(f"  Bounds X  : [{lo[0]:.2f}..{hi[0]:.2f}]  (surveyed {ex0:.2f}..{ex1:.2f})")
    print(f"  Bounds Y  : [{lo[1]:.2f}..{hi[1]:.2f}]  (min_dem={min_dem:.2f}, burial={burial:.2f}m)")
    print(f"  Bounds Z  : [{lo[2]:.2f}..{hi[2]:.2f}]  (surveyed {ez0:.2f}..{ez1:.2f})")
    print(f"  Markers   : {marker_root} -> {len(B.markers)} total ({len(boxes)} BOX_*, {len(floors)} FLOOR_*, {len(props)} PROP_*)")

    assert tri_range[0] <= tris <= tri_range[1], f"{name}: tri count {tris} outside {tri_range}"
    assert lo[0] <= ex0 + 0.5 and hi[0] >= ex1 - 0.5, f"{name}: X footprint mismatch"
    assert lo[2] <= ez0 + 0.5 and hi[2] >= ez1 - 0.5, f"{name}: Z footprint mismatch"
    assert burial >= 1.10, f"{name}: burial {burial:.2f}m < 1.10m"
    assert len(boxes) >= 3, f"{name}: expected >=3 BOX_* markers, got {len(boxes)}"
    assert st["dropped_deg"] == 0 and st["dropped_dup"] == 0, f"{name}: unexpected degenerate/duplicate faces"


def main():
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    dry_run = "--dry-run" in args
    render_dir = Path(args[args.index("--render") + 1]) if "--render" in args else None

    fps = load_surveyed_footprints(["1S2E06BB-2000-B1", "1N1E36CC-5300-B1", "1N1E36CC-5400-B1"])

    B_bs, xz_bs, min_dem_bs = build_belmont_station_geometry(fps["1S2E06BB-2000-B1"])
    B_gf, xz_gf, min_dem_gf = build_goodfoot_and_babydoll_geometry(
        fps["1N1E36CC-5300-B1"], fps["1N1E36CC-5400-B1"]
    )

    if dry_run:
        verify_dry_run("Belmont Station (4500 SE Stark St)", B_bs, xz_bs, min_dem_bs,
                       BELMONT_TRI_RANGE, "BelmontStation_Markers")
        verify_dry_run("Goodfoot Pub + Baby Doll Pizza (2821-2845 SE Stark St)", B_gf, xz_gf, min_dem_gf,
                       GOODFOOT_TRI_RANGE, "GoodfootBabyDoll_Markers")
        print("\nDRY RUN PASSED: Both SE Stark hero landmarks verified within exact footprints, DEM burial & triangle budgets.")
        return

    if bpy is None or np is None:
        sys.exit("ERROR: Run inside Blender 5.3 to build/export GLBs, or pass --dry-run for pure-Python geometry verification.")

    tmp_dir = Path(tempfile.mkdtemp(prefix="v16_stark_heroes_", dir="/tmp"))
    try:
        # --- HERO 1: BELMONT STATION ---
        print("\n=== Building Hero 1: Belmont Station (4500 SE Stark St) ===")
        bpy.ops.wm.read_factory_settings(use_empty=True)
        mats_bs = {
            "BS_DarkBrick": build_pbr_material(tmp_dir, "BS_DarkBrick", tex_brick(4500, neutral_bright=True), "bs"),
            "BS_Stucco":    build_pbr_material(tmp_dir, "BS_Stucco",    tex_stucco_canvas(4510), "bs"),
            "BS_Cedar":     build_pbr_material(tmp_dir, "BS_Cedar",     tex_cedar_wood(4520), "bs"),
            "BS_Concrete":  build_pbr_material(tmp_dir, "BS_Concrete",  tex_concrete(4530), "bs"),
            "BS_Metal":     build_pbr_material(tmp_dir, "BS_Metal",     tex_metal(4540), "bs"),
            "BS_Signage":   build_pbr_material(tmp_dir, "BS_Signage",   tex_belmont_signage(), "bs", emit_strength=2.0),
            "BS_Glass":     build_pbr_material(tmp_dir, "BS_Glass",     None, "bs"),
        }
        res_bs = export_hero_glb(
            tmp_dir, B_bs, mats_bs, "BelmontStation_Markers", OUT_BELMONT,
            glass_mats={"BS_Glass"}, expected_xz=xz_bs, min_dem=min_dem_bs, tri_range=BELMONT_TRI_RANGE,
        )

        # --- HERO 2: GOODFOOT PUB & LOUNGE + BABY DOLL PIZZA ---
        print("\n=== Building Hero 2: Goodfoot Pub & Lounge + Baby Doll Pizza (2821-2845 SE Stark St) ===")
        bpy.ops.wm.read_factory_settings(use_empty=True)
        mats_gf = {
            "GF_RedBrick": build_pbr_material(tmp_dir, "GF_RedBrick", tex_brick(2845, neutral_bright=True), "gf"),
            "GF_Stucco":   build_pbr_material(tmp_dir, "GF_Stucco",   tex_stucco_canvas(2855), "gf"),
            "GF_Wood":     build_pbr_material(tmp_dir, "GF_Wood",     tex_cedar_wood(2865), "gf"),
            "GF_Concrete": build_pbr_material(tmp_dir, "GF_Concrete", tex_concrete(2875), "gf"),
            "GF_Metal":    build_pbr_material(tmp_dir, "GF_Metal",    tex_metal(2885), "gf"),
            "GF_Signage":  build_pbr_material(tmp_dir, "GF_Signage",  tex_goodfoot_signage(), "gf", emit_strength=2.1),
            "GF_Glass":    build_pbr_material(tmp_dir, "GF_Glass",    None, "gf"),
        }
        res_gf = export_hero_glb(
            tmp_dir, B_gf, mats_gf, "GoodfootBabyDoll_Markers", OUT_GOODFOOT,
            glass_mats={"GF_Glass"}, expected_xz=xz_gf, min_dem=min_dem_gf, tri_range=GOODFOOT_TRI_RANGE,
        )

        print(
            f"\nALL DONE:"
            f"\n  Hero 1 ({OUT_BELMONT.name}): {res_bs['tris']:,} tris | darkestPNG={res_bs['worst_peak']} | {res_bs['boxes']} BOX_* markers"
            f"\n  Hero 2 ({OUT_GOODFOOT.name}): {res_gf['tris']:,} tris | darkestPNG={res_gf['worst_peak']} | {res_gf['boxes']} BOX_* markers"
        )

        if render_dir is not None:
            render_inspection_sheet(render_dir, xz_bs, xz_gf)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
