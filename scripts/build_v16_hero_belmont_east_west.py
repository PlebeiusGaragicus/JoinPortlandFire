#!/usr/bin/env python3
"""
V16 HERO LANDMARKS: SE BELMONT ST, 42ND-45TH AND 29TH-30TH (Blender 5.3 + NumPy)
================================================================================
Builds two 1:1 Godot world-space hero GLBs from surveyed footprints (data/buildings.geojson) and the
runtime DEM (godot_sim/data/sim_runtime.json):

  1. godot_sim/assets_v4/v16_hero_belmont_42nd_44th.glb    (markers: Belmont4244_Markers)
       1S2E06BB-12800-B1  Slappy Cakes and the vet clinic    4244-4246 SE Belmont (1924)
       1S2E06BB-70000-B1  four-storey apartments             4262 SE Belmont (2017)
       1S2E06BB-11000-B1  Tabor Bread, Belmont Barbershop    4430-4438 SE Belmont (1910)
     Nothing is built between x = 353 and 457, so Movie Madness (x 386..403) and Horse Brass (x 512..549) stay clear.
  2. godot_sim/assets_v4/v16_hero_belmont_bare_bones.glb   (markers: BelmontBareBones_Markers)
       1S1E01BA-18100-B1  Bare Bones Cafe & Bar              2900-2908 SE Belmont (1910)
       1S1E01BA-18000-B1  corner duplex and garages          2903-2905 SE Belmont (1909)
       1S1E01BA-17600-B1  Plaid Pantry and its neighbour     2983 and 2955 SE Belmont (one surveyed polygon)

Run:
  python3 scripts/build_v16_hero_belmont_east_west.py --dry-run          (no Blender or NumPy needed)
  Blender --background --python-exit-code 1 --python scripts/build_v16_hero_belmont_east_west.py
  ... after `--`: --only belmont42 | --only barebones     build one GLB
                  --render <prefix>                       4-angle Cycles sheet per GLB: <prefix>_belmont42.png, ...
                  --tenant musashis                       newer sign set for 4246 (default: slappy)

Evidence used
  * data/street_level_refs: bldg_1S2E06BB-{12800,70000,11000}-B1.jpg, bldg_1S1E01BA-{18100,18000,17600,18400}-B1.jpg
    and the neighbours 90000-B3, 11100, 13400, 13800, 9702, 17900 and 18200.
  * Wikimedia Commons, geotagged to these lots: "Portland, Oregon (July 26, 2022) - 028/029/030" and "Portland, Oregon
    in January 2025 - 012" (Slappy Cakes); "January 2025 - 153..156" and "Portland, Oregon, US - June 2025 - 069..071"
    (Tabor Bread); "Bare Bones Bar, Belmont, (SE) Portland, Oregon" and "January 2025 - 058" (Bare Bones);
    "20250905 - Plaid Pantry store 35" (2983 SE Belmont).
  * Bay positions were scaled from the photos against the surveyed wall lengths and lidar heights.

Where the evidence and the work order differ (photos win)
  * 4246's newest Street View shows Musashi's signs where Slappy Cakes' hung in 2022-2025. Slappy Cakes is the default
    because the work order names it and its signs are photographed; `--tenant musashis` switches the sign set.
  * Bare Bones is three storeys, not two: storefront plus two apartment floors with angled bays.
  * 1S1E01BA-18000-B1 is a grey clapboard duplex with a two-car garage wing, not a brick corner.
  * This Plaid Pantry is blue, white and red, not green and white. Its polygon also holds the 2955 apartment house,
    so the old shell of both goes and both are rebuilt here.
  * Tabor Bread left its wood-fired oven on Hawthorne (Portland Monthly, March 2023), so a deck oven is shown, no chimney.
  * The survey gives 4244-4246 four storeys; it is one tall storey (lidar 5.2 m mean, 6.3 m peak).
  * Modelled from context, not seen: rear and party walls, the apartments' east and south sides, the south front of
    2903, the south third of Bare Bones' 29th Ave side, and all interiors except Tabor Bread's.
  * Street trees, utility poles, signs and the TriMet shelter are placed by the sim from GIS data and are not duplicated.

Axes: +X east, +Y up, +Z south, metres, mounted at Vector3.ZERO. Foundations reach 1.2 m below min(dem).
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
OUT_EAST = ROOT / "godot_sim" / "assets_v4" / "v16_hero_belmont_42nd_44th.glb"
OUT_WEST = ROOT / "godot_sim" / "assets_v4" / "v16_hero_belmont_bare_bones.glb"
ID_SLAPPY, ID_APTS, ID_TABOR = "1S2E06BB-12800-B1", "1S2E06BB-70000-B1", "1S2E06BB-11000-B1"
ID_BONES, ID_DUPLEX, ID_PLAID = "1S1E01BA-18100-B1", "1S1E01BA-18000-B1", "1S1E01BA-17600-B1"

_FD = "/System/Library/Fonts/Supplemental/"
FONT_BOLD, FONT_BLACK, FONT_ROUND = _FD + "Arial Bold.ttf", _FD + "Arial Black.ttf", _FD + "Arial Rounded Bold.ttf"
FONT_SERIF, FONT_SCRIPT, FONT_IMPACT = _FD + "Times New Roman.ttf", _FD + "Brush Script.ttf", _FD + "Impact.ttf"
FONT_ITALIC = _FD + "Arial Bold Italic.ttf"

MIN_PNG_PEAK = 200
TEX_RES = 2048
WALK_LIFT = 0.12      # paving lift over raw DEM
BURIAL_DEPTH = 1.20   # foundations below min(dem) of the footprints
TRI_RANGE = (11500, 15000)
# Old-shell cut rects, Rect2(x, z, width, depth). The loader drops triangles whose XZ centroid is inside. 4246 shares
# its west wall with 4220 (1S2E06BB-90000-B3), so the main rect starts 0.04 m inside and two slivers take the free ends.
CUTS_EAST = [(281.42, -650.8, 29.5, 31.4), (281.0, -630.9, 0.42, 11.5), (281.0, -650.8, 0.42, 0.72),
             (311.8, -651.0, 40.6, 35.1), (458.1, -651.1, 17.5, 18.8)]
CUTS_WEST = [(-1067.9, -635.9, 17.0, 31.3), (-1066.5, -683.4, 14.0, 29.6), (-1020.1, -682.2, 33.1, 25.3)]
OBBS_EAST = [(295.9, -635.1), (332.1, -633.5), (466.8, -641.7)]          # building_obbs centres, sim_v4_instances.json
OBBS_WEST = [(-1059.4, -620.2), (-1059.5, -668.6), (-1003.6, -669.5)]
# Clear-of-road limits (x0, x1, z0, z1): curb lines from pbot_curbs.geojson in the east; in the west, where PBOT has no
# curb data, 3.7 m sidewalks off the surveyed fronts. KEEP_OUT holds the finished neighbour heroes.
ROAD_EAST, ROAD_WEST = (280.5, 479.2, -653.3, -612.0), (-1071.3, -985.4, -683.6, -603.9)
CURB_WEST = (-650.4, -639.2)                                             # no geometry between the Belmont curbs
KEEP_OUT = [("Movie Madness", 386.0, 403.2), ("Horse Brass", 512.0, 549.0)]


# Exact Station 9 WGS84 origin matching scripts/geo_utils.py & sim_v4_instances.json
ST9_LAT = 45.510639853548
ST9_LON = -122.62234398286
_RAD = math.radians(ST9_LAT)
M_PER_LAT = 111132.92 - 559.82 * math.cos(2.0 * _RAD) + 1.175 * math.cos(4.0 * _RAD)
M_PER_LON = 111412.84 * math.cos(_RAD) - 93.5 * math.cos(3.0 * _RAD)


# =============================================================================
# 1. RUNTIME DEM AND SURVEYED FOOTPRINTS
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
# 2. VECTOR MATHS, COLOURS, GEOMETRY BUILDER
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
                    if p in (a, b, c):           # bridged counters repeat vertices
                        continue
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


# Shared palette (linear RGB); building colours sit with the components below.
WHITE = (1.0, 1.0, 1.0, 1.0)
WARM_WHITE = srgb(244, 240, 232)
CREAM = srgb(232, 222, 200)
CONCRETE_C = srgb(206, 202, 194)
CHARCOAL = srgb(44, 44, 48)
IRON_BLACK = srgb(26, 27, 30)
CHROME = srgb(226, 230, 234)
GALV = srgb(172, 176, 180)
GOLD_ACCENT = srgb(226, 176, 62)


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
        """Solid wall with true recessed openings [(a, b, va, vb[, edges]), ...]; edges picks reveals from "lrtb"."""
        us = sorted({u0, u1} | {x for op in openings for x in (op[0], op[1]) if u0 < x < u1})
        vs = sorted({v0, v1} | {y for op in openings for y in (op[2], op[3]) if v0 < y < v1})
        for va, vb in zip(vs, vs[1:]):
            vm, start = (va + vb) * 0.5, None
            for ua, ub in zip(us, us[1:]):               # merge free cells along each course
                um = (ua + ub) * 0.5
                free = not any(op[0] <= um <= op[1] and op[2] <= vm <= op[3] for op in openings)
                if free and start is None:
                    start = ua
                if start is not None and (not free or ub == us[-1]):
                    self.q(mat, start, ub if free else ua, va, vb, 0.0, col, grime=(grime and va <= v0 + 0.5))
                    start = None
        c_rev = mul(col, 0.86)
        for op in openings:
            a, b_u, va, vb = op[:4]
            edges = op[4] if len(op) > 4 else "lrtb"
            if "l" in edges:
                self.B.quad(mat, [self.p(a, va, 0.0), self.p(a, va, -reveal), self.p(a, vb, -reveal), self.p(a, vb, 0.0)], c_rev)
            if "r" in edges:
                self.B.quad(mat, [self.p(b_u, va, -reveal), self.p(b_u, va, 0.0), self.p(b_u, vb, 0.0), self.p(b_u, vb, -reveal)], c_rev)
            if "t" in edges:
                self.B.quad(mat, [self.p(a, vb, -reveal), self.p(b_u, vb, -reveal), self.p(b_u, vb, 0.0), self.p(a, vb, 0.0)], mul(col, 0.78))
            if "b" in edges:
                self.B.quad(mat, [self.p(a, va, 0.0), self.p(b_u, va, 0.0), self.p(b_u, va, -reveal), self.p(a, va, -reveal)], mul(col, 0.94))

    def back(self, d: float, a: float = 0.0, b=None):
        """A parallel wall frame set back by d, covering u = a..b (its own u starts at 0)."""
        p, q = self.p(a, 0, -d), self.p(self.L if b is None else b, 0, -d)
        return Wall(self.B, (p[0], p[2]), (q[0], q[2]))


# =============================================================================
# 3. SHARED STREET-FRONT COMPONENTS
# =============================================================================

UP, DOWN = (0.0, 1.0, 0.0), (0.0, -1.0, 0.0)
INK = srgb(30, 31, 34)
ALU = srgb(178, 182, 184)
MEMBRANE = srgb(232, 234, 232)
PAVING = srgb(186, 182, 174)
GLASS = (0.62, 0.72, 0.76, 0.28)
LEAF = srgb(74, 112, 56)
YEW = srgb(50, 82, 44)

TEX_SCALE = {"Brick": 1 / 2.6, "Board": 1 / 2.4, "Wood": 1 / 2.4, "Plaster": 1 / 2.4, "Block": 1 / 2.4,
             "Shingle": 1 / 2.4, "Asphalt": 1 / 4.0, "Concrete": 1 / 3.0, "Metal": 1 / 1.5, "Roof": 1 / 9.0, "Garden": 1 / 2.0}


class Block(HeroBuilder):
    """HeroBuilder plus street-front parts. Materials are prefixed per GLB; `alias` maps unused kinds to shared ones."""

    def __init__(self, prefix: str, seed: int, atlas: dict, alias: dict):
        super().__init__({f"{prefix}_{k}": v for k, v in TEX_SCALE.items()}, seed=seed)
        self.px, self.atlas = prefix, atlas
        for k in (*TEX_SCALE, "Signage", "Glass"):
            setattr(self, k, f"{prefix}_{alias.get(k, k)}")

    def sub(self, key, x0=0.0, y0=0.0, x1=1.0, y1=1.0):
        """UV rectangle inside an atlas region, in 0..1 coordinates with y up."""
        a, b, c, d = self.atlas[key]
        return (a + (c - a) * x0, b + (d - b) * y0, a + (c - a) * x1, b + (d - b) * y1)

    def face_to(self, mat, pts, want, col=WHITE):
        """World-mapped polygon wound so its normal faces `want`, UVs measured in its own plane from edge 0-1."""
        if vdot(newell_normal(pts), want) < 0:
            pts = [pts[1], pts[0]] + list(reversed(pts[2:]))
        s = self.uv_scale.get(mat, 1.0)
        e = vunit(vsub(pts[1], pts[0]))
        f = vunit(vcross(vunit(newell_normal(pts)), e))
        o = (e[0] * pts[0][0] + e[2] * pts[0][2]) * s
        self.face(mat, pts, [(o + vdot(vsub(p, pts[0]), e) * s, vdot(vsub(p, pts[0]), f) * s) for p in pts], col)

    def strip(self, mat, rows, col=WHITE, smooth=True, two=False):
        """Shared-vertex surface through equal-length rows; rows run bottom to top, points left to right."""
        for flip in ((False, True) if two else (False,)):
            bk = self.buckets.setdefault((self.obj, mat), Bucket())
            o, n, s = len(bk.v), len(rows[0]), self.uv_scale.get(mat, 1.0)
            for j, row in enumerate(rows):
                run = 0.0
                for i, p in enumerate(row):
                    run += vlen(vsub(p, row[i - 1])) if i else 0.0
                    bk.v.append(tuple(map(float, p)))
                    bk.uv.append((run * s, (p[1] if abs(rows[-1][0][1] - rows[0][0][1]) > 0.05 else j * 0.3) * s))
                    bk.c.append(col)
            for j in range(len(rows) - 1):
                for i in range(n - 1):
                    a, b = o + j * n + i, o + (j + 1) * n + i
                    bk.f.append((a, b, b + 1, a + 1) if flip else (a, a + 1, b + 1, b))
                    bk.s.append(smooth)

    def two_sided(self, mat, pts, col=WHITE, uv=None):
        self.quad(mat, pts, col, uv)
        self.quad(mat, [pts[1], pts[0], pts[3], pts[2]], col, None if uv is None else (uv[2], uv[1], uv[0], uv[3]))

    def bar(self, a, b, r, col, n=5):
        self.cyl(self.Metal, a, b, r, r, n, col, cap_top=False)

    def beam(self, mat, a, b, w, t, col, side=UP):
        """Rectangular member from a to b, w wide along `side` x axis and t deep; ends left open."""
        ax = vunit(vsub(b, a))
        s = vunit(vcross(side, ax)) if abs(vdot(side, ax)) < 0.98 else (1.0, 0.0, 0.0)
        q = vcross(ax, s)
        c = [vadd(vscl(s, i * w / 2), vscl(q, j * t / 2)) for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        for i in range(4):
            m, n = c[i], c[(i + 1) % 4]
            self.face_to(mat, [vadd(a, m), vadd(a, n), vadd(b, n), vadd(b, m)], vadd(m, n), col)

    def slab(self, mat, x0, x1, z0, z1, y, col=WHITE, want=UP):
        self.face_to(mat, [(x0, y, z1), (x1, y, z1), (x1, y, z0), (x0, y, z0)], want, col)

    def disc(self, c, e1, e2, key, n=24, col=WHITE):
        """Elliptical sign face: semi-axes e1 (reader's right) and e2 (up), mapped to the ellipse inside an atlas region."""
        a, b, cc, d = self.atlas[key]
        P, T = [], []
        for i in range(n):
            s, t = math.cos(2 * math.pi * i / n), math.sin(2 * math.pi * i / n)
            P.append(vadd(c, vadd(vscl(e1, s), vscl(e2, t))))
            T.append(((a + cc) / 2 + (cc - a) / 2 * s * 0.985, (b + d) / 2 + (d - b) / 2 * t * 0.985))
        self.face(self.Signage, P, T, col)

    def shrub(self, x, y, z, r, h, col=LEAF, seg=6, rings=((0.0, 0.72), (0.45, 1.0), (0.82, 0.62))):
        """Faceted bush or column of foliage, smooth shaded."""
        rnd, n = self.rng, len(rings)
        bk = self.buckets.setdefault((self.obj, self.Garden), Bucket())
        o, ph = len(bk.v), rnd.uniform(0, 6.28)
        for fy, fr in rings:
            for i in range(seg):
                a, q = ph + 2 * math.pi * i / seg, r * fr * rnd.uniform(0.84, 1.14)
                bk.v.append((x + q * math.cos(a), y + h * fy, z - q * math.sin(a)))
                bk.uv.append((i / seg * r * 2, fy * h * 0.6))
                bk.c.append(mul(col, 0.62 + 0.5 * fy))
        bk.v.append((x, y + h, z)); bk.uv.append((r, h * 0.7)); bk.c.append(mul(col, 1.16))
        for j in range(n - 1):
            for i in range(seg):
                k = (i + 1) % seg
                bk.f.append((o + j * seg + i, o + j * seg + k, o + (j + 1) * seg + k, o + (j + 1) * seg + i))
                bk.s.append(True)
        for i in range(seg):
            bk.f.append((o + (n - 1) * seg + i, o + (n - 1) * seg + (i + 1) % seg, o + n * seg)); bk.s.append(True)

    def floor(self, x0, x1, z0, z1, y, t=0.30):
        self.mark(f"FLOOR_{len(self.markers):03d}", ((x0 + x1) / 2, y - t / 2, (z0 + z1) / 2), 0.0, (abs(x1 - x0), t, abs(z1 - z0)))

    def prop(self, x, z, y, size, yaw=0.0):
        self.prop_box((x, y + size[1] / 2, z), size, yaw)

    def pole(self, x, z, y, h, dia):
        self.mark(f"POLE_{len(self.markers):03d}", (x, y, z), 0.0, (dia, h, dia))


def walk(x, z):
    return dem(x, z) + WALK_LIFT


def wall_yaw(w: Wall) -> float:
    return math.atan2(-w.u[2], w.u[0])


def min_dem_of(polys, n=10):
    out = []
    for pts in polys:
        xs, zs = [p[0] for p in pts], [p[1] for p in pts]
        out += [dem(min(xs) + (max(xs) - min(xs)) * i / n, min(zs) + (max(zs) - min(zs)) * j / n) for i in range(n + 1) for j in range(n + 1)]
    return min(out)


def skirt(B, pts, bot, top, d=0.05):
    """Buried concrete foundation around a clockwise-from-above ring of outward-facing walls."""
    for a, b in zip(pts, pts[1:] + pts[:1]):
        w = Wall(B, a, b)
        w.b(B.Concrete, -0.04, w.L + 0.04, bot, top, -0.05, d, CONCRETE_C, ends=False)


def glazing(B, w, a, b, v0, v1, col, rail=None, top=1, low=1, d=-0.10, back=None):
    """Glazed unit for one opening: frame, transom rail, upper and lower mullions, glass, optional picture behind."""
    f = 0.06
    for ua, ub in ((a, a + f), (b - f, b)):
        w.q(B.Metal, ua, ub, v0, v1, d + 0.04, col)
    w.b(B.Metal, a, b, v0, v0 + f, d - 0.03, d + 0.06, col, ends=False)
    w.q(B.Metal, a, b, v1 - f, v1, d + 0.04, col)
    parts = [(v0, v1, low)] if rail is None else [(v0, rail, low), (rail, v1, top)]
    if rail is not None:
        w.b(B.Metal, a, b, rail - 0.045, rail + 0.045, d, d + 0.05, col, ends=False, bottom=True)
    for va, vb, n in parts:
        for i in range(1, n):
            u = a + (b - a) * i / n
            w.b(B.Metal, u - 0.03, u + 0.03, va + 0.04, vb - 0.04, d, d + 0.04, col, top=False)
    w.q(B.Glass, a + 0.02, b - 0.02, v0 + 0.02, v1 - 0.02, d, GLASS)
    if back:
        w.q(B.Signage, a, b, v0, v1, d - 0.14, WHITE, back)


def door(B, w, a, b, v0, v1, col, frame, head=None, leaves=1, d=-0.10, kick=0.28, solid=False, film=None):
    """Framed door with glazed or solid leaves, pull bars, and a transom light when the opening runs above `head`."""
    f = 0.055
    head = head or v1
    for ua, ub in ((a, a + f), (b - f, b)):
        w.b(B.Metal, ua, ub, v0, v1, d - 0.03, d + 0.06, frame, top=False)
    w.q(B.Metal, a, b, v1 - f, v1, d + 0.06, frame)
    if head < v1 - 0.1:
        w.b(B.Metal, a, b, head - 0.01, head + 0.07, d, d + 0.06, frame, ends=False, bottom=True)
        w.q(B.Glass, a + f, b - f, head + 0.07, v1 - f, d, GLASS)
    du = (b - a - 2 * f) / leaves
    for i in range(leaves):
        p, q = a + f + i * du + 0.01, a + f + (i + 1) * du - 0.01
        top = min(head, v1 - f)
        if solid:
            w.q(B.Metal, p, q, v0 + 0.01, top, d + 0.02, col)
            w.q(B.Metal, p + du * 0.16, q - du * 0.16, v0 + 1.1, top - 0.25, d + 0.03, mul(col, 1.5))
        else:
            s = 0.11
            for r in ((p, q, v0 + 0.01, v0 + kick), (p, q, top - 0.12, top), (p, p + s, v0 + kick, top - 0.12), (q - s, q, v0 + kick, top - 0.12)):
                w.q(B.Metal, *r, d + 0.02, col)
            if film:
                w.q(B.Signage, p + s, q - s, v0 + kick, top - 0.12, d + 0.005, WHITE, film)
            else:
                w.q(B.Glass, p + s, q - s, v0 + kick, top - 0.12, d + 0.005, GLASS)
        h = q - 0.07 if i % 2 == 0 and leaves > 1 or leaves == 1 else p + 0.07
        w.b(B.Metal, h - 0.018, h + 0.018, v0 + 0.95, v0 + 1.35, d + 0.05, d + 0.085, CHROME, bottom=True)


def recess(B, w, a, b, v0, v1, d0, d1, mat, col, floor_col=PAVING):
    """Side walls, ceiling and floor of an entry pocket running from depth d0 back to d1."""
    inv = vscl(w.u, -1.0)
    for u, want in ((a, w.u), (b, inv)):
        B.face_to(mat, [w.p(u, v0, -d1), w.p(u, v0, -d0), w.p(u, v1, -d0), w.p(u, v1, -d1)], want, mul(col, 0.9))
    B.face_to(mat, [w.p(a, v1, -d0), w.p(b, v1, -d0), w.p(b, v1, -d1), w.p(a, v1, -d1)], DOWN, mul(col, 0.8))
    B.face_to(B.Concrete, [w.p(a, v0, -d0), w.p(b, v0, -d0), w.p(b, v0, -d1), w.p(a, v0, -d1)], UP, floor_col)


def interior(B, w, a, b, fl, ceil, depth, arts, d0=0.24, floor_col=srgb(122, 104, 84), side=CREAM, lights=True):
    """Lit room behind a shopfront: floor, ceiling, side walls, painted back wall and light strips."""
    B.face_to(B.Concrete, [w.p(a, fl, -d0), w.p(b, fl, -d0), w.p(b, fl, -depth), w.p(a, fl, -depth)], UP, floor_col)
    B.face_to(B.Plaster, [w.p(a, ceil, -d0), w.p(b, ceil, -d0), w.p(b, ceil, -depth), w.p(a, ceil, -depth)], DOWN, mul(side, 0.8))
    for u, want in ((a, w.u), (b, vscl(w.u, -1.0))):
        B.face_to(B.Plaster, [w.p(u, fl, -depth), w.p(u, fl, -d0), w.p(u, ceil, -d0), w.p(u, ceil, -depth)], want, side)
    n = len(arts)
    for i, key in enumerate(arts):
        ua, ub = a + (b - a) * i / n, a + (b - a) * (i + 1) / n
        w.q(B.Signage, ua, ub, fl, ceil, -depth, WHITE, B.sub(key))
        if lights:
            for f in (0.3, 0.7):
                u = ua + (ub - ua) * f
                B.quad(B.Signage, [w.p(u - 0.16, ceil - 0.03, -depth + 0.6), w.p(u + 0.16, ceil - 0.03, -depth + 0.6),
                                   w.p(u + 0.16, ceil - 0.03, -d0 - 0.5), w.p(u - 0.16, ceil - 0.03, -d0 - 0.5)], WHITE, B.sub("WARM"))


def picnic(B, x, z, yaw, col, L=1.45):
    """A-frame timber picnic table with attached benches."""
    y, M = walk(x, z), rot_y_mat(yaw)
    P = lambda a, v, c: vadd((x, y, z), mat_mul_v(M, (a, v, c)))
    B.box(B.Wood, P(0, 0.74, 0), (L, 0.05, 0.70), col, yaw=yaw)
    for s in (-1, 1):
        B.box(B.Wood, P(0, 0.44, s * 0.66), (L, 0.05, 0.26), col, yaw=yaw, skip="b")
        a = s * (L / 2 - 0.22)
        side = mat_mul_v(M, (1, 0, 0))
        for c in (-1, 1):
            B.beam(B.Wood, P(a, -0.03, c * 0.62), P(a, 0.72, c * 0.24), 0.13, 0.09, mul(col, 0.9), side)
        B.beam(B.Wood, P(a, 0.38, -0.76), P(a, 0.38, 0.76), 0.06, 0.12, mul(col, 0.85), side)
    B.prop(x, z, y, (L, 0.78, 1.58), yaw)


def planter(B, x, z, y, r0, r1, h, col, leaf=None, lr=0.45, lh=0.7, n=9, mat=None):
    """Round pot or barrel with soil and optional shrub."""
    B.cyl(mat or B.Concrete, (x, y - 0.04, z), (x, y + h * 0.55, z), r0, r1, n, col, cap_top=False)
    B.cyl(mat or B.Concrete, (x, y + h * 0.55, z), (x, y + h, z), r1, r1 * 0.93, n, col, cap_top=False)
    B.cyl(B.Garden, (x, y + h - 0.08, z), (x, y + h - 0.05, z), r1 * 0.93, r1 * 0.93, n, srgb(92, 70, 52))
    if leaf:
        B.shrub(x, y + h - 0.08, z, lr, lh, leaf)
    B.pole(x, z, y, h + 0.3, r1 * 2)


def a_frame(B, x, z, yaw, key, col=WHITE, w=0.62, h=1.05):
    """Folding sidewalk sign with artwork on both faces."""
    y, M = walk(x, z), rot_y_mat(yaw)
    P = lambda a, v, c: vadd((x, y, z), mat_mul_v(M, (a, v, c)))
    for s in (1, -1):
        F = [P(-s * w / 2, 0, s * 0.28), P(s * w / 2, 0, s * 0.28), P(s * w / 2, h, s * 0.03), P(-s * w / 2, h, s * 0.03)]
        B.two_sided(B.Metal, F, col)
        k = lambda a, t: vadd(vadd(vscl(F[0], (1 - a) * (1 - t)), vscl(F[1], a * (1 - t))), vadd(vscl(F[2], a * t), vscl(F[3], (1 - a) * t)))
        o = mat_mul_v(M, (0, 0.002, s * 0.008))
        B.quad(B.Signage, [vadd(k(a, t), o) for a, t in ((.07, .12), (.93, .12), (.93, .95), (.07, .95))], WHITE, B.sub(key))
    B.prop(x, z, y, (w, h, 0.6), yaw)


def blade(B, c, along, up, half_w, half_h, t, key, col):
    """Projecting lightbox with artwork on both faces. `along` is the direction it projects, `up` is vertical."""
    n = vunit(vcross(along, up))
    for s in (1, -1):
        o, e = vscl(n, s * t / 2), vscl(along, s)
        ring = [(-1, -1), (1, -1), (1, 1), (-1, 1)]
        B.face_to(B.Metal, [vadd(c, vadd(o, vadd(vscl(e, a * half_w), vscl(up, b * half_h)))) for a, b in ring], vscl(n, s), col)
        o = vscl(n, s * (t / 2 + 0.006))
        B.quad(B.Signage, [vadd(c, vadd(o, vadd(vscl(e, a * (half_w - 0.05)), vscl(up, b * (half_h - 0.05))))) for a, b in ring], WHITE, B.sub(key))
    for d, hw, want in ((along, half_w, half_h), (up, half_h, half_w)):
        e = up if d is along else along
        for s in (1, -1):
            B.face_to(B.Metal, [vadd(c, vadd(vscl(d, s * hw), vadd(vscl(e, i * want), vscl(n, j * t / 2)))) for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))], vscl(d, s), col)


def hvac(B, x, z, y, sx, sz, h=1.0):
    B.box(B.Metal, (x, y + 0.1, z), (sx + 0.14, 0.2, sz + 0.14), CHARCOAL, skip="b")
    B.box(B.Metal, (x, y + 0.2 + h / 2, z), (sx, h, sz), GALV, skip="b")
    B.cyl(B.Metal, (x, y + 0.2 + h, z), (x, y + 0.34 + h, z), min(sx, sz) * 0.34, min(sx, sz) * 0.32, 10, CHARCOAL)


def roof_fan(B, x, z, y, r=0.38):
    B.box(B.Metal, (x, y + 0.14, z), (r * 1.9, 0.28, r * 1.9), GALV, skip="b")
    B.cyl(B.Metal, (x, y + 0.28, z), (x, y + 0.66, z), r * 0.72, r, 8, ALU)


def skylight(B, x, z, y, s=1.15):
    B.box(B.Metal, (x, y + 0.11, z), (s, 0.22, s), GALV, skip="bt")
    B.slab(B.Glass, x - s / 2, x + s / 2, z - s / 2, z + s / 2, y + 0.23, (0.70, 0.78, 0.80, 0.85))


def downspout(B, w, u, v0, v1, col=GALV):
    w.b(B.Metal, u - 0.14, u + 0.14, v1 - 0.24, v1, 0.0, 0.22, col, bottom=True)
    B.cyl(B.Metal, w.p(u, v0, 0.08), w.p(u, v1 - 0.2, 0.08), 0.05, 0.05, 5, col, cap_top=False)


# =============================================================================
# 4. BELMONT COMPONENTS
# =============================================================================

ROOMS = ("APT_A", "APT_B", "APT_C", "APT_D", "APT_B", "APT_D")
BLACK = srgb(24, 24, 27)
BRONZE = srgb(62, 50, 46)
CORTEN = srgb(140, 78, 48)


def ring_walls(B, pts):
    return [Wall(B, a, b) for a, b in zip(pts, pts[1:] + pts[:1])]


def offset_ring(pts, d):
    """Move every edge of an outward-walled ring inward by d (negative: outward) and re-intersect neighbours."""
    L = []
    for (ax, az), (bx, bz) in zip(pts, pts[1:] + pts[:1]):
        n = math.hypot(bx - ax, bz - az)
        ux, uz = (bx - ax) / n, (bz - az) / n
        L.append((ax + uz * d, az - ux * d, ux, uz))
    out = []
    for (px, pz, pu, pw), (qx, qz, qu, qw) in zip(L[-1:] + L[:-1], L):
        den = pu * qw - pw * qu
        if abs(den) < 0.05:
            out.append((qx, qz))
        else:
            t = ((qx - px) * qw - (qz - pz) * qu) / den
            out.append((px + pu * t, pz + pw * t))
    return out


def parapet(B, pts, deck, top, th, mat, col, cap=CHARCOAL, roof=MEMBRANE):
    """Membrane roof with the inner faces and metal coping of a parapet of thickness th."""
    I = offset_ring(pts, th)
    B.poly_flat(B.Roof, I, deck, roof)
    n = len(pts)
    for i in range(n):
        a, b, c, d = pts[i], pts[(i + 1) % n], I[(i + 1) % n], I[i]
        inward = (c[0] - b[0] + d[0] - a[0], 0.0, c[1] - b[1] + d[1] - a[1])
        B.face_to(mat, [(d[0], deck, d[1]), (c[0], deck, c[1]), (c[0], top, c[1]), (d[0], top, d[1])], inward, col)
        B.face_to(B.Metal, [(a[0], top, a[1]), (b[0], top, b[1]), (c[0], top, c[1]), (d[0], top, d[1])], UP, cap)


def shell_boxes(B, pts, y0, y1, th=0.30):
    """Oriented BOX_* wall colliders just inside every footprint edge."""
    for w in ring_walls(B, pts):
        if w.L > 0.35:
            B.mark(f"BOX_{len(B.markers):03d}", w.p(w.L / 2, (y0 + y1) / 2, -th / 2), wall_yaw(w), (w.L, y1 - y0, th))


def unit(B, w, a, b, v0, v1, frame, style="hung", units=1, gap=0.0, trim=None, tw=0.11, d=-0.08, room=None, sill=True):
    """Window filling a wall opening: casing, sash, glass and the room behind. style: hung, cross, slider or fixed."""
    f = 0.045
    if trim:
        for q in ((a - tw, a, v0 - tw, v1 + tw), (b, b + tw, v0 - tw, v1 + tw), (a, b, v1, v1 + tw)):
            w.q(B.Board, *q, 0.022, trim)
        if sill:
            w.b(B.Board, a - tw - 0.03, b + tw + 0.03, v0 - 0.07, v0, 0.0, 0.06, trim, bottom=True)
        w.q(B.Board, a, b, v0 - tw, v0 - (0.07 if sill else 0.0), 0.022, trim)
    w.q(B.Glass, a, b, v0, v1, d, GLASS)
    w.q(B.Signage, a, b, v0, v1, d - 0.035, WHITE, B.sub(room or B.rng.choice(ROOMS)))
    du = (b - a - gap * (units - 1)) / units
    for i in range(units):
        p = a + i * (du + gap)
        q = p + du
        if i and gap:
            w.q(B.Board, p - gap, p, v0, v1, 0.0, trim or frame)
        for r in ((p, p + f, v0, v1), (q - f, q, v0, v1), (p + f, q - f, v0, v0 + f), (p + f, q - f, v1 - f, v1)):
            w.q(B.Metal, *r, d + 0.035, frame)
        m, c = (v0 + v1) / 2, (p + q) / 2
        if style in ("hung", "cross"):
            w.q(B.Metal, p + f, q - f, m - 0.025, m + 0.025, d + 0.03, frame)
        if style == "cross":
            w.q(B.Metal, c - 0.022, c + 0.022, v0 + f, v1 - f, d + 0.032, frame)
        if style == "slider":
            c = p + du * 0.34
            w.q(B.Metal, c - 0.035, c + 0.035, v0 + f, v1 - f, d + 0.032, frame)


def sectional(B, w, a, b, v0, v1, cols, rows, col=ALU, d=-0.12):
    """Glazed overhead door."""
    w.q(B.Glass, a, b, v0, v1, d, GLASS)
    for i in range(cols + 1):
        u = a + (b - a) * i / cols
        w.q(B.Metal, max(a, u - 0.045), min(b, u + 0.045), v0, v1, d + 0.035, col)
    for j in range(rows + 1):
        v = v0 + (v1 - v0) * j / rows
        w.b(B.Metal, a, b, max(v0, v - 0.045), min(v1, v + 0.045), d, d + 0.05, col, ends=False)


def simplify(pts, tol):
    """Ramer-Douglas-Peucker: fewest points that stay within tol of the outline."""
    (ax, ay), (bx, by) = pts[0], pts[-1]
    L = math.hypot(bx - ax, by - ay) or 1.0
    d, k = max(((abs((bx - ax) * (y - ay) - (by - ay) * (x - ax)) / L, i) for i, (x, y) in enumerate(pts[1:-1], 1)), default=(0.0, 0))
    return simplify(pts[:k + 1], tol)[:-1] + simplify(pts[k:], tol) if d > tol else [pts[0], pts[-1]]


def letters(B, w, text, uc, vc, width, font, d, region, tol=0.012):
    """Painted window lettering as real geometry, cut from TrueType outlines."""
    if font not in _FONTS:
        _FONTS[font] = TrueType(font)
    f, pen, polys = _FONTS[font], 0, []
    for ch in text:
        g = f.gid(ch)
        cs = []
        for c in f.contours(g):
            c = [p for p, q in zip(c, c[1:]) if p != q]      # closed contour: drops repeats and the closing point
            m = len(c) // 2
            keep = simplify(c[:m + 1], tol * f.upm)[:-1] + simplify(c[m:] + c[:1], tol * f.upm)[:-1]
            if len(keep) > 2:
                cs.append([(x + pen, y) for x, y in keep])
        area = lambda c: sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(c, c[1:] + c[:1])) / 2
        outer = [c for c in cs if area(c) < 0]           # TrueType outers run clockwise
        for h in [c for c in cs if area(c) > 0]:         # bridge each counter into its outline
            best = min(((p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2, k, i, j) for k, o in enumerate(outer)
                       for i, p in enumerate(o) for j, q in enumerate(h))
            _, k, i, j = best
            o = outer[k]
            outer[k] = o[:i + 1] + h[j:] + h[:j + 1] + o[i:]
        polys += outer
        pen += f.advance(g)
    xs = [x for c in polys for x, _ in c]
    ys = [y for c in polys for _, y in c]
    s, mx, my = width / (max(xs) - min(xs)), (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
    r = B.sub(region)
    uv = ((r[0] + r[2]) / 2, (r[1] + r[3]) / 2)
    for c in polys:
        tris = ear_clip_2d(c)
        full, cut = abs(area(c)), sum(abs(area([c[i] for i in t])) for t in tris)
        if abs(full - cut) > 0.01 * full:
            raise AssertionError(f"lettering '{text}' lost fill: {cut:.0f} of {full:.0f}")
        for t in tris:
            P = [w.p(uc + (c[i][0] - mx) * s, vc + (c[i][1] - my) * s, d) for i in t]
            if vdot(newell_normal(P), w.n) < 0:
                P.reverse()
            B.face(B.Signage, P, [uv] * 3)


def pendant(B, x, y_top, y, z, r=0.16, col=srgb(244, 226, 178)):
    B.cyl(B.Metal, (x, y + 0.26, z), (x, y_top, z), 0.008, 0.008, 3, INK, cap_top=False)
    B.cyl(B.Signage, (x, y, z), (x, y + 0.26, z), r, 0.05, 8, col, uv_box=B.sub("WARM"))


def table(B, x, y, z, sx, sz, col, leg=IRON_BLACK):
    B.box(B.Board, (x, y + 0.74, z), (sx, 0.05, sz), col)
    B.box(B.Metal, (x, y + 0.36, z), (0.10, 0.72, 0.10), leg, skip="tb")


def chair(B, x, y, z, yaw, col):
    """Seat, back and two leg frames."""
    M = rot_y_mat(yaw)
    P = lambda a, v, c: vadd((x, y, z), mat_mul_v(M, (a, v, c)))
    B.box(B.Metal, P(0, 0.45, 0), (0.38, 0.03, 0.38), col, yaw=yaw)
    B.box(B.Metal, P(0, 0.76, -0.18), (0.38, 0.22, 0.025), col, yaw=yaw)
    for a in (-0.17, 0.17):
        B.bar(P(a, 0, 0.18), P(a, 0.45, 0.14), 0.014, col, 3)
        B.bar(P(a, 0, -0.20), P(a, 0.86, -0.18), 0.014, col, 3)


def stool(B, x, y, z, col, h=0.72):
    B.cyl(B.Metal, (x, y + h - 0.05, z), (x, y + h, z), 0.17, 0.17, 8, col, cap_bot=True)
    B.cyl(B.Metal, (x, y, z), (x, y + h - 0.05, z), 0.035, 0.03, 4, CHROME, cap_top=False)
    B.cyl(B.Metal, (x, y, z), (x, y + 0.03, z), 0.18, 0.15, 8, CHROME)


def bike_rack(B, x, z, yaw, col=srgb(36, 54, 110)):
    """Inverted-U staple rack."""
    y, M = walk(x, z), rot_y_mat(yaw)
    P = lambda a, v: vadd((x, y, z), mat_mul_v(M, (a, v, 0)))
    ring = [P(-0.36, -0.05), P(-0.36, 0.72), P(-0.26, 0.84), P(0.26, 0.84), P(0.36, 0.72), P(0.36, -0.05)]
    for a, b in zip(ring, ring[1:]):
        B.bar(a, b, 0.028, col, 5)
    B.prop(x, z, y, (0.78, 0.86, 0.08), yaw)


def planter_box(B, x, z, sx, sy, sz, col=CORTEN, grass=True):
    y = walk(x, z)
    B.box(B.Metal, (x, y + sy / 2 - 0.03, z), (sx, sy + 0.06, sz), col, skip="bt")
    B.slab(B.Garden, x - sx / 2, x + sx / 2, z - sz / 2, z + sz / 2, y + sy - 0.05, srgb(84, 66, 50))
    if grass:
        for i in range(3):
            B.shrub(x + sx * (i - 1) * 0.28, y + sy - 0.08, z, sz * 0.52, 0.42, srgb(112, 134, 82), 6, ((0.0, 0.55), (0.55, 1.1)))
    B.prop(x, z, y, (sx, sy + 0.3, sz))


def ac_unit(B, w, u, v, sx=0.62, sy=0.42, out=0.42):
    """Window air conditioner."""
    w.b(B.Metal, u - sx / 2, u + sx / 2, v, v + sy, -0.05, out, srgb(214, 212, 204), bottom=True)
    for i in range(5):
        w.q(B.Metal, u - sx / 2 + 0.05, u + sx / 2 - 0.05, v + 0.05 + i * 0.07, v + 0.085 + i * 0.07, out + 0.004, srgb(120, 120, 118))


def extent_of(polys):
    xs, zs = [p[0] for q in polys for p in q], [p[1] for q in polys for p in q]
    return min(xs), max(xs), min(zs), max(zs)


# =============================================================================
# 5. HERO 1A: SLAPPY CAKES AND THE VET CLINIC (4244-4246 SE BELMONT ST)
# =============================================================================

BE_ATLAS = {
    "SLAPPY": (0.01, 0.80, 0.19, 0.99), "SBLADE": (0.20, 0.85, 0.40, 0.99), "SFRAME": (0.41, 0.76, 0.55, 0.99),
    "VET": (0.56, 0.82, 0.72, 0.99), "VBLADE": (0.73, 0.85, 0.92, 0.99), "N4246": (0.93, 0.95, 0.99, 0.99), "N4262": (0.93, 0.90, 0.99, 0.94),
    "TAFRAME": (0.01, 0.61, 0.12, 0.78), "FLOUR": (0.14, 0.61, 0.26, 0.78), "DOOROVAL": (0.28, 0.61, 0.39, 0.78),
    "TMENU": (0.41, 0.62, 0.60, 0.75), "BARBER": (0.61, 0.62, 0.79, 0.75), "STRIPE": (0.81, 0.62, 0.86, 0.80), "FERN": (0.88, 0.62, 0.99, 0.80),
    "IN_SLAPPY": (0.01, 0.40, 0.49, 0.60), "IN_VET": (0.51, 0.40, 0.99, 0.60),
    "IN_BREAD1": (0.01, 0.19, 0.49, 0.39), "IN_BREAD2": (0.51, 0.19, 0.99, 0.39), "IN_LOBBY": (0.01, 0.03, 0.125, 0.17), "IN_BARBER": (0.135, 0.03, 0.25, 0.17),
    "APT_A": (0.27, 0.03, 0.43, 0.17), "APT_B": (0.45, 0.03, 0.61, 0.17), "APT_C": (0.63, 0.03, 0.79, 0.17), "APT_D": (0.81, 0.03, 0.92, 0.17),
    "LIGHT": (0.94, 0.03, 0.96, 0.08), "WARM": (0.97, 0.03, 0.99, 0.08), "GOLD": (0.94, 0.10, 0.96, 0.16), "RUSTY": (0.97, 0.10, 0.99, 0.16),
}
ROCK = srgb(124, 130, 142)           # blue-grey paint over rock-faced block
SMOOTH = srgb(112, 119, 131)
SLAPPY_ORANGE = srgb(226, 108, 40)


def build_slappy(B, pts, bot):
    B.set_obj("SlappyCakes")
    SW, SE, NE, NW = pts[1], pts[2], pts[3], pts[4]
    ring = [SW, SE, NE, NW]
    S, E, N, Wt = ring_walls(B, ring)
    g = walk(296.0, -651.6)
    fl, base, T, DECK = g + 0.04, g - 0.30, g + 6.25, g + 5.15
    skirt(B, ring, bot, base + 0.12)

    # --- Belmont front (u = metres west of the northeast corner) ---
    SV, GA, EN, GB, GC = (1.6, 5.4), (7.0, 10.9), (12.4, 16.3), (18.0, 21.9), (23.5, 27.4)
    head, band = g + 3.10, g + 3.52
    N.holes(B.Block, 0, N.L, base, band, [(*SV, base, band, "lr"), *[(a, b, base, head, "lrt") for a, b in (GA, EN, GB, GC)]],
            reveal=0.36, col=ROCK, grime=False)
    panels = [(7.2, 10.6), (14.4, 19.4), (23.6, 27.0)]
    N.holes(B.Block, 0, N.L, g + 4.02, T - 0.10, [(a, b, g + 4.62, g + 5.62) for a, b in panels], reveal=0.06, col=ROCK, grime=False)
    for a, b in panels:                                   # blocked-up clerestory signs
        N.q(B.Concrete, a, b, g + 4.62, g + 5.62, -0.06, SMOOTH)
    N.b(B.Concrete, 0, N.L, band, g + 4.02, 0.0, 0.05, SMOOTH, bottom=True)
    N.b(B.Concrete, -0.04, N.L + 0.04, g + 3.92, g + 4.04, 0.05, 0.34, SMOOTH, bottom=True)
    N.b(B.Concrete, -0.02, N.L + 0.02, g + 3.60, g + 3.66, 0.05, 0.11, SMOOTH, ends=False, bottom=True)
    n = 84                                                # dentil course under the cornice
    for i in range(n):
        u = 0.10 + (N.L - 0.20) * i / (n - 1)
        N.b(B.Concrete, u - 0.06, u + 0.06, g + 3.74, g + 3.92, 0.05, 0.25, mul(SMOOTH, 0.9), top=False, bottom=True)
    N.b(B.Metal, -0.05, N.L + 0.05, T - 0.12, T + 0.01, -0.28, 0.06, srgb(74, 78, 86), bottom=True)
    for a, b in ((0.0, 1.6), (5.4, 7.0), (10.9, 12.4), (16.3, 18.0), (21.9, 23.5), (27.4, N.L)):
        N.b(B.Concrete, a + 0.01, b - 0.01, base, g + 0.66, 0.0, 0.075, mul(SMOOTH, 0.88))

    r = N.back(0.34, *SV)                                 # service bay: stucco infill, roll-up door, sconce, call boxes
    r.holes(B.Concrete, 0, r.L, base, band, [(0.12, 2.15, fl, g + 2.72)], reveal=0.18, col=SMOOTH)
    for i in range(12):
        r.b(B.Metal, 0.12, 2.15, fl + i * 0.223, fl + i * 0.223 + 0.205, -0.19, -0.15, srgb(150, 158, 172), ends=False)
    B.face_to(B.Concrete, [N.p(SV[0], base, 0), N.p(SV[1], base, 0), N.p(SV[1], base + 0.3, -0.34), N.p(SV[0], base + 0.3, -0.34)], UP, CONCRETE_C)
    B.cyl(B.Metal, r.p(1.2, g + 2.86, 0.16), r.p(1.2, g + 3.30, 0.16), 0.085, 0.085, 10, ALU)
    for v, s in ((1.62, 0.10), (1.25, 0.12)):
        r.b(B.Metal, 2.75, 2.75 + s, g + v, g + v + s * 1.3, 0, 0.07, CHARCOAL, bottom=True)

    for a, b in (GA, GB, GC):                             # glazed overhead doors in galvanised jambs
        for p, q in ((a, a + 0.13), (b - 0.13, b)):
            N.b(B.Metal, p, q, fl - 0.1, head, -0.34, 0.015, ALU, top=False)
        N.b(B.Metal, a, b, head - 0.14, head, -0.30, 0.015, ALU, ends=False, bottom=True)
        sectional(B, N, a + 0.13, b - 0.13, fl, head - 0.14, 3, 5)
        N.b(B.Concrete, a, b, fl - 0.20, fl, -0.36, 0.02, CONCRETE_C, ends=False)
    r = N.back(0.34, *EN)                                 # paired aluminium entries
    B.face_to(B.Concrete, [N.p(EN[0], fl, 0), N.p(EN[1], fl, 0), N.p(EN[1], fl, -0.5), N.p(EN[0], fl, -0.5)], UP, PAVING)
    N.b(B.Concrete, EN[0], EN[1], fl - 0.25, fl, -0.1, 0.0, CONCRETE_C, ends=False, top=False)
    glazing(B, r, 0.0, 0.68, fl, head, ALU, fl + 2.24)
    door(B, r, 0.70, 1.66, fl, head, ALU, ALU, head=fl + 2.24)
    r.b(B.Metal, 1.66, 2.12, fl, head, -0.16, 0.06, ALU, top=False)
    door(B, r, 2.12, 3.14, fl, head, ALU, ALU, head=fl + 2.24)
    glazing(B, r, 3.16, 3.90, fl, head, ALU, fl + 2.24)
    r.q(B.Signage, 2.40, 2.86, fl + 1.48, fl + 1.66, -0.085, WHITE, B.sub("N4246"))
    r.q(B.Signage, 0.96, 1.40, fl + 1.30, fl + 1.64, -0.085, WHITE, B.sub("SBLADE"))

    steel = srgb(52, 52, 56)                              # open steel canopy
    for a, b in ((6.6, 22.3), (23.1, 27.8)):
        N.b(B.Metal, a, b, g + 2.60, g + 2.84, 1.44, 1.52, steel, bottom=True)
        B.face_to(B.Metal, [N.p(a, g + 2.60, 1.44), N.p(b, g + 2.60, 1.44), N.p(b, g + 2.84, 1.44), N.p(a, g + 2.84, 1.44)], vscl(N.n, -1), steel)
        m = round((b - a) / 0.72)
        for i in range(m + 1):
            u = min(max(a + (b - a) * i / m, a + 0.03), b - 0.03)
            B.beam(B.Metal, N.p(u, g + 2.72, 0.0), N.p(u, g + 2.72, 1.44), 0.05, 0.13, steel)
        for d in (0.35, 0.72, 1.09):
            B.beam(B.Metal, N.p(a, g + 2.80, d), N.p(b, g + 2.80, d), 0.11, 0.03, steel)

    for u, key in ((11.65, "SLAPPY"), (17.15, "VET")):    # plates hung from the canopy rail over each pier
        N.b(B.Signage, u - 0.56, u + 0.56, g + 1.36, g + 2.40, 0.10, 0.14, WHITE, ends=False, uv=B.sub(key), top=False)
        N.b(B.Metal, u - 0.57, u + 0.57, g + 2.40, g + 2.42, 0.08, 0.16, ALU)
        for s in (-0.3, 0.3):
            B.bar(N.p(u + s, g + 2.40, 0.12), N.p(u + s, g + 2.66, 0.12), 0.014, INK, 4)
    for u, key, col in ((12.9, "SBLADE", SLAPPY_ORANGE), (18.1, "VBLADE", srgb(92, 128, 72))):
        blade(B, N.p(u, g + 4.98, 0.86), N.n, UP, 0.62, 0.44, 0.07, key, col)
        N.b(B.Metal, u - 0.03, u + 0.03, g + 4.50, g + 5.46, 0.0, 0.25, steel, bottom=True)

    # --- other walls and the roof ---
    E.q(B.Concrete, 0, E.L, base, T - 0.10, 0.0, SMOOTH, grime=True)
    Wt.q(B.Concrete, 0, Wt.L, base, T - 0.10, 0.0, mul(SMOOTH, 1.1))
    so = [(3.0, 4.0, fl, fl + 2.15), (7.0, 10.4, g + 1.1, g + 2.7), (13.4, 16.8, g + 1.1, g + 2.7), (20.0, 23.4, g + 1.1, g + 2.7), (25.2, 26.2, fl, fl + 2.15)]
    S.holes(B.Concrete, 0, S.L, base, T - 0.10, so, reveal=0.16, col=mul(SMOOTH, 1.05))
    for o in so:
        if o[2] == fl:
            door(B, S, *o, SMOOTH, CHARCOAL, solid=True)
        else:
            unit(B, S, *o, CHARCOAL, "fixed", 3, room="IN_VET")
    parapet(B, ring, DECK, T, 0.28, B.Concrete, SMOOTH, srgb(74, 78, 86))
    for x, z in ((288.5, -638.0), (298.0, -632.5), (304.5, -640.5)):
        hvac(B, x, z, DECK, 1.9, 1.3)
    for x, z in ((301.0, -628.0), (293.5, -645.0), (303.5, -646.0)):
        roof_fan(B, x, z, DECK)
    for x, z in ((291.0, -627.0), (297.5, -640.5), (286.5, -632.5)):
        skylight(B, x, z, DECK, 1.3)
    for x in (305.2, 306.6, 308.0):                       # cellular panels behind the northeast parapet, as photographed
        B.cyl(B.Metal, (x, DECK, -647.6), (x, DECK + 2.7, -647.6), 0.05, 0.05, 6, GALV)
        B.box(B.Metal, (x, DECK + 2.0, -647.85), (0.30, 1.5, 0.16), srgb(206, 206, 200))
        B.box(B.Metal, (x + 0.34, DECK + 1.7, -647.5), (0.26, 0.5, 0.2), srgb(186, 188, 186))
    B.bar((305.0, DECK + 1.2, -647.6), (308.2, DECK + 1.2, -647.6), 0.035, GALV)

    # --- griddle diner behind the east doors, clinic behind the west ones ---
    top, d0 = head + 0.16, 0.36
    interior(B, N, 6.9, 14.28, fl, top, 7.6, ["IN_SLAPPY"], d0, srgb(122, 112, 104), srgb(238, 196, 132))
    interior(B, N, 14.36, 27.5, fl, top, 5.2, ["IN_VET", "IN_VET"], d0, srgb(168, 166, 158), srgb(232, 236, 226))
    wood, seat = srgb(186, 132, 84), SLAPPY_ORANGE
    for row, d in enumerate((-1.75, -4.15)):
        for k in range(3 if row == 0 else 4):
            u = (8.0 if row == 0 else 7.9) + k * 1.72
            if u > 13.6 or (row == 0 and u > 11.6):
                continue
            x, _, z = N.p(u, 0, d)
            table(B, x, fl, z, 0.82, 1.30, wood)
            B.box(B.Metal, (x, fl + 0.78, z), (0.46, 0.035, 0.78), srgb(40, 40, 42), skip="b")     # table-top griddle
            for dx, dz in ((-0.09, -0.2), (0.09, 0.02), (-0.06, 0.24)):
                B.cyl(B.Board, (x + dx, fl + 0.795, z + dz), (x + dx, fl + 0.815, z + dz), 0.085, 0.085, 7, srgb(222, 158, 78))
            B.cyl(B.Metal, (x + 0.32, fl + 0.765, z + 0.45), (x + 0.32, fl + 0.95, z + 0.45), 0.035, 0.012, 5, srgb(246, 226, 150))
            for s in (-1, 1):
                B.box(B.Plaster, (x, fl + 0.24, z + s * 0.95), (0.82, 0.48, 0.42), seat, skip="b")
                B.box(B.Plaster, (x, fl + 0.72, z + s * 1.14), (0.82, 0.50, 0.08), mul(seat, 0.86), skip="b")
            pendant(B, x, top, fl + 1.95, z, 0.19)
    x, _, z = N.p(20.0, 0, -3.4)                          # clinic reception desk and waiting chairs
    B.box(B.Board, (x, fl + 0.52, z), (3.0, 1.04, 0.7), srgb(222, 220, 206), skip="b")
    B.box(B.Board, (x, fl + 1.06, z), (3.2, 0.05, 0.85), srgb(150, 116, 82))
    for u in (18.7, 19.6, 24.1, 25.0, 25.9):
        q = N.p(u, 0, -1.5)
        chair(B, q[0], fl, q[2], math.pi, srgb(104, 142, 84))

    for u in (0.55, 6.25, 17.2, 22.7):                    # weathering-steel planters by the piers
        q = N.p(u, 0, 0.48)
        planter_box(B, q[0], q[2], 0.95 if u < 1 else 0.60, 0.72, 0.58)
    q = N.p(9.0, 0, 1.75)
    a_frame(B, q[0], q[2], math.pi / 2, "SFRAME", SLAPPY_ORANGE)
    for u in (12.9, 20.6):
        q = N.p(u, 0, 2.25)
        bike_rack(B, q[0], q[2], math.pi / 2, GALV)
    shell_boxes(B, ring, base, T)
    B.floor(SW[0], SE[0], NE[1], SE[1], fl)
    B.floor(SW[0], SE[0], NE[1], SE[1], DECK)


# =============================================================================
# 6. HERO 1B: FOUR-STOREY APARTMENTS (4262 SE BELMONT ST)
# =============================================================================

SH_WHITE, SH_GREY, SH_TAUPE = srgb(232, 231, 224), srgb(138, 144, 154), srgb(196, 190, 178)


def build_4262(B, pts, bot):
    B.set_obj("Apartments4262")
    drop = {(331.46, -649.46), (328.79, -649.47), (312.12, -625.83), (327.25, -623.57), (352.02, -650.09)}
    near = lambda p: any(math.hypot(p[0] - q[0], p[1] - q[1]) < 0.05 for q in drop)
    ring = [p for p in pts if not near(p) and not (-650.6 < p[1] < -650.52 and 328 < p[0] < 332)]
    W = ring_walls(B, ring)                               # upper floors run straight over the surveyed entry notch
    iN = next(i for i, w in enumerate(W) if w.L > 39)
    N = W[iN]
    g = walk(332.0, -651.6)
    fl, base = g + 0.03, g - 0.35
    F = [fl, fl + 3.70, fl + 6.80, fl + 9.90]
    RF, T = fl + 13.00, fl + 13.45
    skirt(B, ring, bot, base + 0.12)
    dark = BRONZE

    north = {1: [(1.2, 3.4), (5.0, 7.6), (9.6, 12.0), (13.7, 15.4), (17.3, 20.1), (21.0, 23.5), (25.35, 27.6), (29.5, 32.0), (34.0, 36.8)],
             2: [(1.2, 3.4), (5.0, 7.6), (9.6, 12.0), (13.5, 15.4), (17.3, 20.1), (21.0, 23.5), (24.4, 26.7), (29.5, 32.0), (34.0, 36.8)]}
    north[3] = north[2]
    for i, w in enumerate(W):
        for k in (1, 2, 3):
            v0, v1 = F[k], F[k + 1] if k < 3 else RF + 0.02
            if i == iN:
                bays = north[k]
            elif w.L > 4.0:
                m = max(1, round(w.L / 4.3))
                bays = [(w.L * (j + 0.5) / m - 1.15, w.L * (j + 0.5) / m + 1.15) for j in range(m)]
            elif w.L > 2.5:
                bays = [(0.35, w.L - 0.35)]
            else:
                bays = []
            slot = i != iN and 2.5 < w.L <= 4.0
            ops = [(a, b, v0 + (0.08 if slot else 0.78), v0 + 2.52) for a, b in bays]
            if k == 1 and i == iN:                        # grey field over the entry, white either side
                for a, b, c in ((0, 15.6, SH_WHITE), (15.6, 24.35, SH_GREY), (24.35, N.L, SH_WHITE)):
                    N.holes(B.Shingle, a, b, v0, v1, [o for o in ops if a <= o[0] < b], reveal=0.11, col=c, grime=False)
                for u in (15.6, 24.35):
                    N.b(B.Metal, u - 0.07, u + 0.07, v0, v1, 0, 0.035, dark, top=False)
            else:
                col = SH_TAUPE if k == 3 else SH_GREY if (i + k) % 4 == 0 else SH_WHITE
                w.holes(B.Shingle, 0, w.L, v0, v1, ops, reveal=0.11, col=dark if slot else col, grime=False)
            for o in ops:
                unit(B, w, *o, dark, "slider", d=-0.07)
            w.b(B.Metal, -0.03, w.L + 0.03, v0 - 0.10, v0 + 0.06, 0, 0.045, dark, bottom=True)
            if slot:                                      # Juliet rails across the stair slots
                for v in (0.10, 0.55, 1.05):
                    B.bar(w.p(-0.02, v0 + v, 0.9), w.p(w.L + 0.02, v0 + v, 0.9), 0.022, dark, 4)
        w.q(B.Shingle, 0, w.L, RF + 0.02, T, 0.0, SH_TAUPE)
        w.b(B.Metal, -0.05, w.L + 0.05, T - 0.10, T + 0.02, 0.0, 0.06, dark, bottom=True)

    # --- ground floor on Belmont (u = metres west of the northeast corner) ---
    top = F[1] - 0.10
    hd = fl + 3.02
    shops = [(0.9, 5.7), (6.5, 11.2), (27.0, 31.7)]
    ent, gar = (20.5, 25.7), (33.0, 38.6)
    N.holes(B.Metal, 0, N.L, base, top, [*[(a, b, fl + 0.12, hd) for a, b in shops], (*ent, base, hd, "lrt"), (*gar, base, fl + 2.7, "lrt")],
            reveal=0.16, col=BLACK, grime=False)
    for a, b in shops:
        glazing(B, N, a, b, fl + 0.12, hd, BLACK, fl + 2.45, 4, 4)
        interior(B, N, a, b, fl, hd, 3.6, ["IN_LOBBY"], 0.3, srgb(150, 138, 122), srgb(226, 220, 208))
    N.q(B.Shingle, 11.5, 15.6, base, top, 0.03, SH_WHITE)
    N.b(B.Metal, 15.7, 20.35, fl - 0.02, top - 0.05, 0, 0.06, srgb(234, 234, 230))
    for i in range(1, 20):                                # tongue-and-groove joints
        u = 15.7 + 4.65 * i / 20
        N.q(B.Metal, u - 0.007, u + 0.007, fl, top - 0.06, 0.063, srgb(150, 150, 148))
    N.b(B.Metal, 17.0, 18.7, fl + 1.90, fl + 2.45, 0.06, 0.10, BRONZE, bottom=True)
    N.b(B.Metal, 15.6, 31.9, top - 0.06, top + 0.08, 0.0, 0.14, WARM_WHITE, bottom=True)
    recess(B, N, *ent, fl, hd, 0.0, 1.10, B.Metal, BLACK)
    N.b(B.Concrete, *ent, base, fl, -0.1, 0.0, CONCRETE_C, ends=False, top=False)
    r = N.back(1.10, *ent)
    door(B, r, 0.55, 1.45, fl, hd, BLACK, BLACK, head=fl + 2.5)
    for a, b in ((0.0, 0.55), (1.45, 2.25)):
        glazing(B, r, a, b, fl + 0.03, hd, BLACK, fl + 2.5)
    r.b(B.Metal, 2.25, 2.90, fl, hd, -0.1, 0.10, BLACK, top=False)
    glazing(B, r, 2.90, r.L, fl + 0.03, hd, BLACK, fl + 2.5, 3, 3)
    for i in range(3):
        u = 2.90 + (r.L - 2.90) * i / 3
        r.q(B.Signage, u + 0.08, u + (r.L - 2.90) / 3 - 0.08, fl + 0.10, fl + 1.25, -0.13, WHITE, B.sub("FERN"))
    r.q(B.Signage, 1.55, 2.05, fl + 2.60, fl + 2.80, -0.085, WHITE, B.sub("N4262"))
    interior(B, r, 0.0, r.L, fl, hd, 3.4, ["IN_LOBBY"], 0.2, srgb(170, 160, 146), srgb(232, 224, 206))
    for i in range(9):                                    # parking gate
        N.b(B.Metal, *gar, fl + i * 0.30, fl + i * 0.30 + 0.275, -0.17, -0.12, srgb(96, 92, 90), ends=False)
    for w in W:
        if w is N:
            continue
        m = round(w.L / 6.0) if w.L > 4 else 0
        ops = [(w.L * (j + 0.5) / m - 0.9, w.L * (j + 0.5) / m + 0.9, fl + 1.0, fl + 2.6) for j in range(m)]
        w.holes(B.Concrete, 0, w.L, base, top, ops, reveal=0.12, col=srgb(176, 174, 170))
        for o in ops:
            unit(B, w, *o, dark, "slider", d=-0.07)

    parapet(B, ring, RF, T, 0.25, B.Shingle, SH_TAUPE, dark)
    for row in range(4):                                  # tilted solar array seen over the parapet from Belmont
        z0 = -646.8 + row * 2.6
        P = [(316.0, RF + 0.45, z0 + 1.55), (330.0, RF + 0.45, z0 + 1.55), (330.0, RF + 1.45, z0), (316.0, RF + 1.45, z0)]
        B.face_to(B.Metal, P, UP, srgb(38, 46, 74))
        B.face_to(B.Metal, [vsub(p, (0, 0.05, 0)) for p in P], DOWN, GALV)
        for i in range(1, 8):
            x = 316.0 + 14.0 * i / 8
            B.face_to(B.Metal, [(x - 0.02, RF + 0.465, z0 + 1.55), (x + 0.02, RF + 0.465, z0 + 1.55), (x + 0.02, RF + 1.465, z0), (x - 0.02, RF + 1.465, z0)], UP, ALU)
        for x in (316.4, 320.8, 325.2, 329.6):
            B.bar((x, RF, z0 + 0.08), (x, RF + 1.40, z0 + 0.08), 0.03, GALV, 4)
            B.bar((x, RF, z0 + 1.45), (x, RF + 0.48, z0 + 1.45), 0.03, GALV, 4)
    B.box(B.Metal, (340.5, RF + 1.35, -634.0), (4.4, 2.7, 5.2), srgb(182, 180, 174), skip="b")
    for x, z in ((346.5, -644.0), (346.5, -640.0), (345.5, -624.0), (335.5, -643.0), (338.5, -622.5)):
        hvac(B, x, z, RF, 1.5, 1.1, 0.9)
    for u in (20.0, 26.1, 32.3):
        B.cyl(B.Metal, N.p(u, fl + 2.55, 0.14), N.p(u, fl + 2.90, 0.14), 0.06, 0.06, 8, ALU)
    for u in (23.9, 25.2):
        q = N.p(u, 0, 1.15)
        bike_rack(B, q[0], q[2], 0.0, INK)
    shell_boxes(B, ring, base, T)
    x0, x1, z0, z1 = extent_of([ring])
    B.floor(x0, x1, z0, -623.6, fl)
    B.floor(x0, x1, z0, -623.6, RF)
    B.floor(331.25, x1, -623.6, z1, RF)


# =============================================================================
# 7. HERO 1C: TABOR BREAD AND BELMONT BARBERSHOP (4430-4438 SE BELMONT ST)
# =============================================================================

LAP = srgb(236, 232, 222)
SAGE = srgb(158, 168, 142)
SAGE_BRICK = srgb(182, 190, 166)
CRUST = [srgb(168, 104, 56), srgb(146, 84, 44), srgb(188, 128, 76), srgb(122, 70, 40)]
FIR = srgb(196, 132, 78)


def loaf(B, x, y, z, r=0.13, h=0.13):
    B.shrub(x, y, z, r, h, B.rng.choice(CRUST), 6, ((0.0, 0.86), (0.55, 0.92)))


def bread_rack(B, x, y, z, sx=1.25, sz=0.5, shelves=5):
    for a in (-1, 1):
        for c in (-1, 1):
            B.bar((x + a * sx / 2, y, z + c * sz / 2), (x + a * sx / 2, y + 1.95, z + c * sz / 2), 0.018, CHROME, 4)
    for i in range(shelves):
        v = y + 0.25 + i * 0.40
        B.box(B.Metal, (x, v, z), (sx, 0.03, sz), GALV)
        for k in range(4):
            if B.rng.random() < 0.88:
                loaf(B, x - sx / 2 + sx * (k + 0.5) / 4, v + 0.015, z + B.rng.uniform(-0.06, 0.06))


def build_tabor(B, pts, bot):
    B.set_obj("TaborBread")
    NE, NW, a1, b1, c1 = pts[0], pts[1], pts[2], pts[3], pts[4]
    W = ring_walls(B, pts)
    N, E = W[0], W[-1]
    g = walk(467.0, -651.6)
    fl, flb = walk(474.5, -651.2) + 0.03, walk(460.6, -651.2) + 0.03
    base, L1, EAVE, T = g - 0.35, g + 3.62, g + 6.62, g + 7.05
    skirt(B, pts, bot, base + 0.12)
    sill, tr, hd = g + 0.62, g + 2.55, g + 3.36

    def shopfront(w, a, b, parts, lites, frame=BLACK):
        """Brick bulkhead, plate glass, white rail and a band of transom lites."""
        for p, q, kind in parts:
            if kind == "w":
                w.b(B.Brick, p, q, base, sill - 0.05, -0.16, 0.02, SAGE_BRICK, ends=True, top=False)
                w.b(B.Board, p, q, sill - 0.05, sill, -0.16, 0.05, SAGE, ends=False, bottom=True)
                glazing(B, w, p, q, sill, tr, frame, low=2 if q - p > 2.6 else 1)
            else:
                f = flb if kind == "b" else fl
                w.b(B.Concrete, p, q, base, f, -0.4, 0.0, CONCRETE_C, ends=False)
                door(B, w, p, q, f, tr, frame, frame, film=B.sub("DOOROVAL") if kind == "o" else None)
        w.b(B.Board, a, b, tr, tr + 0.10, -0.14, 0.03, WARM_WHITE, ends=False, bottom=True)
        glazing(B, w, a, b, tr + 0.10, hd, frame, low=lites)

    # --- storefronts: Belmont (u = metres west of 45th) and 45th Ave (u = metres north of the rear corner) ---
    nb = [(0.78, 6.70), (7.10, 12.55), (12.95, 16.25)]
    eb = (11.50, 15.98)
    N.holes(B.Brick, 0, N.L, base, tr, [(a, b, base, tr, "lr") for a, b in nb], reveal=0.18, col=SAGE_BRICK, grime=False)
    N.holes(B.Board, 0, N.L, tr, L1, [(a, b, tr, hd, "lrt") for a, b in nb], reveal=0.18, col=LAP, grime=False)
    shopfront(N, *nb[0], [(0.78, 1.30, "w"), (1.30, 2.34, "o"), (2.34, 6.70, "w")], 7)
    shopfront(N, *nb[1], [(7.10, 8.05, "d"), (8.05, 12.55, "w")], 7)
    shopfront(N, *nb[2], [(12.95, 13.85, "b"), (13.85, 15.25, "w"), (15.25, 16.25, "b")], 4)
    E.holes(B.Brick, 0, E.L, base, g + 1.60, [(*eb, base, g + 1.60, "lr")], reveal=0.18, col=SAGE_BRICK, grime=False)
    E.b(B.Board, 0, eb[0], g + 1.60, g + 1.67, 0, 0.05, SAGE, bottom=True)
    E.holes(B.Board, 0, E.L, g + 1.60, L1, [(*eb, g + 1.60, hd, "lrt")], reveal=0.18, col=LAP, grime=False)
    E.b(B.Brick, eb[1], E.L + 0.02, base, tr, 0, 0.03, SAGE_BRICK)
    shopfront(E, *eb, [(11.50, 14.80, "w"), (14.80, 15.98, "o")], 5)
    for w, a, b in ((N, -0.1, N.L + 0.05), (E, 10.6, E.L + 0.1)):     # storefront cornice
        w.b(B.Board, a, b, L1 - 0.20, L1, 0.0, 0.06, LAP, bottom=True)
        w.b(B.Metal, a, b, L1, L1 + 0.05, 0.0, 0.11, BLACK, bottom=True)
    for w in W[1:-1]:                                     # rear and west ground-floor walls
        ops = []
        if w.L > 12:
            ops = [(3.0, 4.2, g + 1.1, g + 2.6), (8.5, 9.7, g + 1.1, g + 2.6)]
        elif w.L > 6:
            ops = [(0.7, 1.65, g + 0.05, g + 2.15), (3.4, 5.2, g + 1.1, g + 2.5)]
        w.holes(B.Board, 0, w.L, base, L1, ops, reveal=0.10, col=LAP)
        for o in ops:
            if o[2] < g + 0.5:
                door(B, w, *o, SAGE, SAGE, solid=True)
            else:
                unit(B, w, *o, BLACK, trim=SAGE)
    B.poly_flat(B.Roof, [pts[5], pts[6], pts[7], pts[8]], L1 + 0.02, CHARCOAL)
    B.poly_flat(B.Roof, [pts[9], pts[10], pts[11], (475.12, -634.56)], L1 + 0.02, CHARCOAL)

    # --- upper floor: four paired windows to Belmont, the outer two in square bays ---
    up = [NE, NW, a1, b1, c1, (475.12, -634.56)]
    U = ring_walls(B, up)
    w0, w1 = g + 4.25, g + 5.98
    sets = {0: [(5.75, 8.45), (9.55, 12.15)], 3: [(2.0, 4.0), (7.0, 9.0), (11.5, 13.5)], 4: [(1.6, 3.6), (7.0, 9.0), (12.2, 14.2)],
            5: [(2.2, 4.7), (7.0, 9.6), (11.75, 14.75)]}
    for i, w in enumerate(U):
        ops = [(a, b, w0, w1) for a, b in sets.get(i, [])]
        w.holes(B.Board, 0, w.L, L1, EAVE, ops, reveal=0.10, col=LAP, grime=False)
        for o in ops:
            unit(B, w, *o, BLACK, units=2, gap=0.24, trim=SAGE, tw=0.20, sill=False)
    for a, b in ((1.05, 4.75), (13.05, 16.20)):
        f = Wall(B, (N.p(a, 0, 0.72)[0], N.p(a, 0, 0.72)[2]), (N.p(b, 0, 0.72)[0], N.p(b, 0, 0.72)[2]))
        o = (0.42, f.L - 0.42, w0, w1)
        f.holes(B.Board, 0, f.L, L1 + 0.22, EAVE, [o], reveal=0.10, col=LAP, grime=False)
        unit(B, f, *o, BLACK, units=2, gap=0.24, trim=SAGE, tw=0.20, sill=False)
        for u, s in ((a, -1), (b, 1)):
            B.face_to(B.Board, [N.p(u, L1 + 0.22, 0), N.p(u, L1 + 0.22, 0.72), N.p(u, EAVE, 0.72), N.p(u, EAVE, 0)], vscl(N.u, s), mul(LAP, 0.95))
            f.b(B.Board, (0 if s < 0 else f.L - 0.10), (0.10 if s < 0 else f.L), L1 + 0.22, EAVE, 0, 0.02, WARM_WHITE, top=False)
        B.face_to(B.Board, [N.p(a, L1 + 0.22, 0), N.p(b, L1 + 0.22, 0), N.p(b, L1 + 0.22, 0.72), N.p(a, L1 + 0.22, 0.72)], DOWN, mul(LAP, 0.7))
        for u in (a + 0.35, b - 0.35):
            N.b(B.Board, u - 0.07, u + 0.07, L1 + 0.05, L1 + 0.22, 0.0, 0.60, LAP, bottom=True)

    O = offset_ring([NE, NW, c1, (475.12, -634.56)], -0.95)  # deep black eave
    for i in range(4):
        w = Wall(B, O[i], O[(i + 1) % 4])
        w.q(B.Metal, 0, w.L, EAVE, T, 0.0, BLACK)
        w.b(B.Metal, -0.05, w.L + 0.05, T - 0.10, T + 0.05, 0.0, 0.05, BLACK, bottom=True)
    B.face_to(B.Board, [(x, EAVE, z) for x, z in O], DOWN, srgb(66, 64, 66))
    B.poly_flat(B.Roof, O, T + 0.02, srgb(176, 178, 178))
    hvac(B, 466.0, -641.0, T, 1.7, 1.2)
    for x, z in ((470.5, -639.0), (462.5, -645.0)):
        roof_fan(B, x, z, T, 0.3)
    B.cyl(B.Metal, (471.5, T, -643.5), (471.5, T + 1.5, -643.5), 0.14, 0.14, 8, GALV)

    # --- bakery interior (fir panelling, racks, menu boards and flour sacks as photographed in January 2025) ---
    cl, zb = g + 3.45, -643.6
    xe, xw = 474.95, N.p(12.75, 0)[0]
    zf = NE[1] + 0.26
    B.slab(B.Board, xw, xe, zf, zb, fl, srgb(150, 86, 48))
    B.slab(B.Plaster, xw, xe, zf, zb, cl, srgb(206, 186, 152), DOWN)
    back = Wall(B, (xe, zb), (xw, zb))                    # seen from the street through the north glass
    for i, k in enumerate(("IN_BREAD2", "IN_BREAD1")):
        L = back.L / 2
        back.q(B.Signage, i * L, (i + 1) * L, fl, cl, 0.0, WHITE, B.sub(k))
    B.face_to(B.Board, [(xw, fl, zf), (xw, fl, zb), (xw, cl, zb), (xw, cl, zf)], (1, 0, 0), srgb(228, 216, 190))
    inner = Wall(B, (xe, zf), (xe, zb))                   # back of the 45th Ave wall
    off = -633.88 - zf
    inner.holes(B.Board, 0, inner.L, fl, cl, [(max(0.02, off - eb[1]), min(inner.L, off - eb[0]), fl, hd, "")], col=srgb(228, 216, 190), grime=False)
    bx, bz = 468.4, -646.0
    B.box(B.Board, (bx, fl + 0.46, bz), (5.2, 0.92, 0.75), FIR, skip="b")
    B.box(B.Board, (bx, fl + 0.95, bz), (5.4, 0.06, 0.90), srgb(214, 168, 108))
    for s in (-1, 1):                                     # glazed pastry case on the counter
        B.box(B.Board, (bx - 0.6 + s * 1.45, fl + 1.30, bz), (0.05, 0.64, 0.62), FIR)
    B.box(B.Board, (bx - 0.6, fl + 1.63, bz), (2.95, 0.05, 0.64), FIR)
    B.box(B.Metal, (bx - 0.6, fl + 1.30, bz), (2.85, 0.02, 0.56), CHROME)
    B.slab(B.Glass, bx - 2.02, bx + 0.82, bz - 0.33, bz - 0.32, fl + 1.60, GLASS)
    B.face_to(B.Glass, [(bx - 2.02, fl + 0.99, bz - 0.32), (bx + 0.82, fl + 0.99, bz - 0.32), (bx + 0.82, fl + 1.60, bz - 0.32), (bx - 2.02, fl + 1.60, bz - 0.32)], (0, 0, -1), GLASS)
    for k in range(7):
        loaf(B, bx - 1.9 + k * 0.42, fl + 0.99, bz, 0.13, 0.12)
        loaf(B, bx - 1.9 + k * 0.42, fl + 1.32, bz, 0.11, 0.10)
    for x in (462.9, 464.4, 472.6):
        bread_rack(B, x, fl, -644.2)
    for x, yw in ((467.0, 0.0), (469.4, 0.0)):            # hanging letter-board menus
        B.two_sided(B.Signage, [(x + 1.1, fl + 2.25, -645.1), (x - 1.1, fl + 2.25, -645.1), (x - 1.1, fl + 3.15, -645.1), (x + 1.1, fl + 3.15, -645.1)], WHITE, B.sub("TMENU"))
    for k, (x, v) in enumerate(((471.9, 0), (471.1, 0), (470.3, 0), (471.5, 1), (470.7, 1), (471.1, 2))):
        B.box(B.Signage, (x, fl + 0.12 + v * 0.20, -649.75), (0.74, 0.19, 0.46), WHITE, yaw=B.rng.uniform(-0.12, 0.12), skip="b", uv=B.sub("FLOUR"))
    for x, z in ((473.6, -648.3), (471.2, -648.6), (468.8, -648.4), (466.0, -648.6), (463.6, -648.4)):
        pendant(B, x, cl, fl + 2.15, z)
    B.box(B.Board, (464.2, fl + 1.02, -649.75), (3.2, 0.05, 0.42), srgb(206, 164, 108))
    for x in (463.0, 463.9, 464.8, 465.6):
        stool(B, x, fl, -649.15, srgb(70, 104, 106))
    for x, z in ((473.9, -649.8), (474.5, -646.3)):       # window plants
        planter(B, x, z, fl, 0.13, 0.17, 0.30, WARM_WHITE, srgb(70, 112, 60), 0.26, 0.85, 7)
    interior(B, N, 12.85, 16.3, flb, hd, 3.4, ["IN_BARBER"], 0.3, srgb(60, 58, 58), srgb(210, 206, 196))

    letters(B, N, "Tabor Bread", 4.62, g + 2.02, 2.9, FONT_SCRIPT, -0.085, "GOLD", 0.008)
    letters(B, N, "EST. 2012", 4.62, g + 1.60, 0.95, FONT_BOLD, -0.085, "RUSTY", 0.012)
    N.q(B.Signage, 14.0, 15.1, g + 1.25, g + 1.85, -0.088, WHITE, B.sub("BARBER"))
    q = N.p(12.72, 0, 0.20)                               # barber pole
    B.cyl(B.Signage, (q[0], g + 2.50, q[2]), (q[0], g + 3.10, q[2]), 0.085, 0.085, 10, WHITE, uv_box=B.sub("STRIPE"))
    for v in (2.42, 3.10):
        B.cyl(B.Metal, (q[0], g + v, q[2]), (q[0], g + v + 0.09, q[2]), 0.11, 0.11, 8, CHROME, cap_bot=True)
    for u, v0, v1, s in ((5.9, 0.85, 1.95, 0.45), (7.1, 1.2, 1.7, 0.16), (4.7, 1.1, 1.65, 0.15), (7.9, 0.95, 1.65, 0.17)):
        E.b(B.Metal, u - s, u + s, g + v0, g + v1, 0.0, 0.24, srgb(132, 140, 148), bottom=True)      # meters and service gear
    for u in (5.7, 5.9):
        B.bar(E.p(u, g + 1.9, 0.10), E.p(u, EAVE - 0.35, 0.10), 0.04, LAP, 6)
    for u in (3.2, 9.0):
        B.bar(E.p(u, g + 3.02, 0.0), E.p(u, g + 3.10, 0.24), 0.016, BLACK, 4)
        B.cyl(B.Metal, E.p(u, g + 2.84, 0.26), E.p(u, g + 3.10, 0.26), 0.17, 0.05, 9, BLACK)
        B.sphere(B.Signage, E.p(u, g + 2.86, 0.26), 0.06, 5, 2, WHITE, B.sub("WARM"))
    c = vadd(N.p(0.3, g + 4.6, 0.62), (0, 0, 0))          # bicycle-wheel bracket at the corner
    for i in range(12):
        t, s = 2 * math.pi * i / 12, 2 * math.pi * (i + 1) / 12
        P = lambda a, r=0.30: (c[0], c[1] + r * math.sin(a), c[2] + r * math.cos(a))
        B.bar(P(t), P(s), 0.014, INK, 3)
        if i % 2 == 0:
            B.bar(P(t, 0.03), P(t), 0.005, INK, 3)
    B.bar(N.p(0.3, g + 4.28, 0.0), N.p(0.3, g + 4.28, 0.98), 0.014, INK, 4)

    for (x, z, yw) in ((476.35, -646.2, 0.2), (469.2, -651.75, 0.1), (463.8, -651.75, -0.15)):       # folding cafe sets
        y = walk(x, z)
        B.cyl(B.Metal, (x, y + 0.70, z), (x, y + 0.73, z), 0.31, 0.31, 9, BLACK, cap_bot=True)
        for a in (0.0, 2.09, 4.19):
            B.bar((x + 0.25 * math.cos(a), y, z + 0.25 * math.sin(a)), (x - 0.1 * math.cos(a), y + 0.7, z - 0.1 * math.sin(a)), 0.013, BLACK, 3)
        along = (0, 0.66) if x > 475.5 else (0.66, 0)
        for s in (-1, 1):
            chair(B, x + s * along[0], y, z + s * along[1], yw + (math.pi / 2 * -s if along[0] else (math.pi if s > 0 else 0.0)), BLACK)
        B.prop(x, z, y, (1.7 if along[0] else 0.7, 0.85, 0.7 if along[0] else 1.7))
    a_frame(B, 474.3, -651.5, 0.25, "TAFRAME", srgb(120, 84, 56), 0.5, 0.95)
    for x in (471.0, 467.0):
        bike_rack(B, x, -652.7, 0.0)
    shell_boxes(B, pts, base, L1)
    shell_boxes(B, up, L1, EAVE)
    B.floor(c1[0], NE[0], NE[1], c1[1], fl)
    B.floor(c1[0], NE[0], NE[1], c1[1], T)


def build_east(fps):
    B = Block("BE", 4246, BE_ATLAS, {"Wood": "Board", "Plaster": "Concrete", "Asphalt": "Concrete"})
    polys = [fps[k]["pts"] for k in (ID_SLAPPY, ID_APTS, ID_TABOR)]
    md = min_dem_of(polys)
    bot = md - BURIAL_DEPTH
    build_slappy(B, polys[0], bot)
    build_4262(B, polys[1], bot)
    build_tabor(B, polys[2], bot)
    return B, extent_of(polys), md


# =============================================================================
# 8. HERO 2A: BARE BONES CAFE & BAR (2900-2908 SE BELMONT ST)
# =============================================================================

BB_ATLAS = {
    "BARBOARD": (0.01, 0.84, 0.37, 0.99), "BAROVAL": (0.39, 0.87, 0.55, 0.99), "VINTAGE": (0.57, 0.87, 0.80, 0.99),
    "OPEN": (0.82, 0.94, 0.99, 0.99), "PRIDE": (0.82, 0.87, 0.90, 0.93), "PROGRESS": (0.91, 0.87, 0.99, 0.93),
    "PLAID": (0.01, 0.72, 0.45, 0.815), "PIG": (0.47, 0.71, 0.58, 0.82), "BBFRAME": (0.60, 0.70, 0.68, 0.84),
    "PINBALL": (0.70, 0.70, 0.78, 0.84), "SHELF": (0.80, 0.70, 0.99, 0.84),
    "PPHEAD": (0.01, 0.655, 0.99, 0.69), "PPWAVE": (0.01, 0.55, 0.99, 0.645),
    "IN_BAR": (0.01, 0.33, 0.49, 0.53), "IN_CAFE": (0.51, 0.33, 0.99, 0.53), "IN_MART": (0.01, 0.12, 0.49, 0.32), "IN_SHOP": (0.51, 0.12, 0.99, 0.32),
    "APT_A": (0.01, 0.01, 0.15, 0.10), "APT_B": (0.17, 0.01, 0.31, 0.10), "APT_C": (0.33, 0.01, 0.47, 0.10), "APT_D": (0.49, 0.01, 0.63, 0.10),
    "LIGHT": (0.66, 0.02, 0.69, 0.08), "WARM": (0.71, 0.02, 0.74, 0.08), "CREAMY": (0.76, 0.02, 0.79, 0.08), "N2983": (0.82, 0.02, 0.90, 0.06),
    "N2900": (0.91, 0.02, 0.99, 0.06), "ACCESS": (0.82, 0.07, 0.85, 0.11),
}
BONE = srgb(226, 221, 208)           # upper lap siding, 2025
STEEL_BLUE = srgb(146, 153, 168)     # ground-floor siding, 2025
SASH = srgb(240, 240, 236)
POST = srgb(118, 122, 130)
SOFFIT = srgb(214, 198, 148)
OAK = srgb(120, 78, 50)
DARK_TABLE = srgb(58, 58, 60)


def angled_bay(B, w, a, b, v0, v1, proj, inset, floors, front_w, side_w, col):
    """Three-sided bay window over several floors. floors = [(sill, head), ...]."""
    P = [w.p(a, 0, 0), w.p(a + inset, 0, proj), w.p(b - inset, 0, proj), w.p(b, 0, 0)]
    for i in range(3):
        f = Wall(B, (P[i][0], P[i][2]), (P[i + 1][0], P[i + 1][2]))
        m = f.L / 2
        h = (front_w if i == 1 else side_w) / 2
        ops = [(m - h, m + h, s, t) for s, t in floors]
        f.holes(B.Board, 0, f.L, v0, v1, ops, reveal=0.08, col=col, grime=False)
        for o in ops:
            unit(B, f, *o, SASH, "fixed" if i == 1 else "hung", trim=SASH, tw=0.08, d=-0.06, sill=False)
        for u in (0.0, f.L):
            f.q(B.Board, max(0, u - 0.05), min(f.L, u + 0.05), v0, v1, 0.012, WARM_WHITE)
    B.face_to(B.Board, [(p[0], v0, p[2]) for p in P], DOWN, mul(col, 0.7))
    for u in (a + inset + 0.1, b - inset - 0.1):
        w.b(B.Board, u - 0.06, u + 0.06, v0 - 0.16, v0, 0.0, proj * 0.8, mul(col, 0.92), bottom=True)


def build_bones(B, pts, bot):
    B.set_obj("BareBones")
    NE, NW, SW, SE = pts
    N, Wt, S, E = ring_walls(B, pts)
    g = walk(-1060.0, -636.8)
    fl, base = g + 0.14, g - 0.40
    L1, EAVE, DECK, T = g + 3.95, g + 10.40, g + 10.72, g + 11.75
    wg = lambda u: walk(-1068.6, NW[1] + u)
    skirt(B, pts, bot, base + 0.12)
    SF, tr, hd, sill = POST, g + 2.72, g + 3.72, g + 0.66

    def bay_front(w, a, b, lites, kind="w", low=1, door_at=None, dcol=OAK):
        """Panelled bulkhead, plate glass and divided transom between painted posts."""
        for u in (a, b):
            w.b(B.Board, u - 0.075, u + 0.075, base, L1, -0.12, 0.04, SF, top=False)
        w.b(B.Board, a, b, tr - 0.09, tr + 0.03, -0.12, 0.05, SASH, ends=False, bottom=True)
        glazing(B, w, a + 0.06, b - 0.06, tr + 0.03, hd, SASH, low=lites)
        w.q(B.Board, a, b, hd, L1, 0.0, SF)
        if kind == "w":
            w.b(B.Board, a, b, base, sill, -0.14, 0.0, SF, ends=False)
            n = max(1, round((b - a) / 1.3))
            for i in range(n):
                p, q = a + (b - a) * i / n + 0.14, a + (b - a) * (i + 1) / n - 0.14
                w.q(B.Board, p, q, g + 0.16, sill - 0.10, 0.008, mul(SF, 0.62))
            w.b(B.Board, a, b, sill, sill + 0.06, -0.12, 0.06, SASH, ends=False, bottom=True)
            glazing(B, w, a + 0.06, b - 0.06, sill + 0.06, tr - 0.09, SASH, low=low)
        elif kind == "d":
            w.b(B.Concrete, a, b, base, fl, -0.3, 0.02, CONCRETE_C, ends=False)
            door(B, w, a + 0.08, b - 0.08, fl, tr - 0.09, dcol, SF, solid=True)
        else:
            w.b(B.Board, a, b, base, g + 0.32, -0.14, 0.0, SF, ends=False)
            sectional(B, w, a + 0.08, b - 0.08, g + 0.32, tr - 0.09, 2, 5, SASH)

    # --- Belmont storefront (u = metres west of the northeast corner) ---
    R0, R1, CX, CY = 7.30, 9.50, 14.85, 1.62
    bay_front(N, 0.10, 1.50, 2, "d", dcol=srgb(44, 46, 50))
    bay_front(N, 1.50, 6.15, 5, low=2)
    N.q(B.Board, 0.1, 1.55, fl, L1, -0.45, srgb(70, 62, 56))        # stairwell behind the transom
    bay_front(N, 10.65, CX, 5, "g")
    bk = N.back(0.95)
    for p, q in ((N.p(6.15, 0), N.p(R0, 0, -0.95)), (N.p(R1, 0, -0.95), N.p(10.65, 0))):     # splayed entry to the flats
        f = Wall(B, (p[0], p[2]), (q[0], q[2]))
        bay_front(f, 0.02, f.L - 0.02, 2)
    bk.b(B.Concrete, R0, R1, base, fl, -0.3, 0.02, CONCRETE_C, ends=False)
    for u0, u1 in ((R0, 7.90), (8.92, R1)):
        bk.q(B.Board, u0, u1, fl, L1, 0.0, SF)
    bk.q(B.Board, 7.90, 8.92, hd, L1, 0.0, SF)
    door(B, bk, 7.90, 8.92, fl, hd, srgb(150, 26, 62), SASH, head=fl + 2.35, solid=True)
    B.face_to(B.Concrete, [N.p(6.15, fl, 0), N.p(10.65, fl, 0), N.p(R1, fl, -0.95), N.p(R0, fl, -0.95)], UP, PAVING)
    N.b(B.Concrete, 6.15, 10.65, base, fl, -0.05, 0.0, CONCRETE_C, ends=False, top=False)
    B.face_to(B.Board, [N.p(6.15, L1, 0), N.p(10.65, L1, 0), N.p(R1, L1, -0.95), N.p(R0, L1, -0.95)], DOWN, SOFFIT)

    c0, c1, k = N.p(CX, 0), Wt.p(CY, 0), N.p(N.L, 0)      # chamfered corner entry under the overhanging flats
    C = Wall(B, (c0[0], c0[2]), (c1[0], c1[2]))
    m = C.L / 2
    bay_front(C, 0.05, m - 0.52, 1)
    bay_front(C, m + 0.52, C.L - 0.05, 1)
    C.b(B.Concrete, m - 0.5, m + 0.5, base, fl, -0.3, 0.02, CONCRETE_C, ends=False)
    door(B, C, m - 0.44, m + 0.44, fl, hd, srgb(70, 52, 44), SF, head=fl + 2.25)
    C.q(B.Board, m - 0.5, m + 0.5, hd, L1, 0.0, SF)
    C.q(B.Signage, m - 0.2, m + 0.2, fl + 1.35, fl + 1.62, -0.082, WHITE, B.sub("BAROVAL"))
    for y, want in ((fl, UP), (L1, DOWN)):
        B.face_to(B.Concrete if want is UP else B.Board, [(c0[0], y, c0[2]), (k[0], y, k[2]), (c1[0], y, c1[2])], want, PAVING if want is UP else SOFFIT)
    N.b(B.Concrete, CX, N.L, base, fl, -0.05, 0.0, CONCRETE_C, ends=False, top=False)
    Wt.b(B.Concrete, 0, CY, base, fl, -0.05, 0.0, CONCRETE_C, ends=False, top=False)
    B.box(B.Board, (k[0] + 0.11, (fl + L1) / 2, k[2] + 0.11), (0.20, L1 - fl, 0.20), srgb(34, 34, 38), skip="tb")
    B.box(B.Concrete, (k[0] + 0.11, fl + 0.10, k[2] + 0.11), (0.34, 0.24, 0.34), CONCRETE_C, skip="b")

    # --- 29th Ave side (u = metres south of the northwest corner) ---
    bay_front(Wt, 1.70, 5.30, 4, low=2)
    fd, fs = wg(19.2) + 0.04, wg(27.0) + 0.05
    strip = (12.60, 17.10, g + 2.42, g + 3.34)
    bd = (18.75, 19.75, fd, fd + 2.15)
    sw = [(23.90, 26.10, fs + 0.55, fs + 2.55), (27.25, 29.70, fs + 0.55, fs + 2.55)]
    sd = (26.25, 27.10, fs, fs + 2.55)
    Wt.holes(B.Board, 5.37, Wt.L, base, L1, [strip, bd, *sw, sd], reveal=0.12, col=STEEL_BLUE)
    Wt.b(B.Board, 5.3, Wt.L, L1 - 0.02, L1 + 0.08, 0.0, 0.05, SASH, ends=False, bottom=True)
    unit(B, Wt, *strip, srgb(38, 38, 42), "fixed", 5, 0.10, trim=srgb(38, 38, 42), tw=0.10, room="IN_BAR")
    door(B, Wt, *bd, srgb(28, 28, 32), srgb(28, 28, 32), solid=True)
    for a, b, v0, v1 in sw:
        glazing(B, Wt, a, b, v0, v1, BLACK, v1 - 0.55, 3, 2)
    door(B, Wt, *sd, BLACK, BLACK, head=fs + 2.10)
    interior(B, Wt, 23.7, 29.9, fs, fs + 2.75, 4.0, ["IN_SHOP"], 0.3, OAK, srgb(190, 150, 110))
    Wt.b(B.Metal, 23.4, 30.2, fs + 2.85, fs + 2.95, 0.0, 2.2, srgb(40, 40, 44), bottom=True)      # patio canopy on steel posts
    for u in (23.5, 26.8, 30.1):
        q = Wt.p(u, 0, 2.1)
        B.bar((q[0], walk(q[0], q[2]) - 0.1, q[2]), (q[0], fs + 2.85, q[2]), 0.04, INK, 6)
        B.pole(q[0], q[2], walk(q[0], q[2]), 2.8, 0.10)
    ac_unit(B, Wt, 13.05, g + 2.46, 0.80, 0.50)
    for u, v in ((8.0, g + 2.35), (19.2, fd + 2.35)):     # split-system condensers on brackets
        Wt.b(B.Metal, u - 0.48, u + 0.48, v, v + 0.68, 0.08, 0.42, srgb(224, 222, 214), bottom=True)
        o = Wt.p(u - 0.1, v + 0.34, 0.425)
        ringp = [vadd(o, vadd(vscl(Wt.u, 0.27 * math.cos(t)), (0, 0.27 * math.sin(t), 0))) for t in [2 * math.pi * i / 12 for i in range(12)]]
        B.face_to(B.Metal, ringp, Wt.n, srgb(66, 66, 70))
        B.bar(Wt.p(u, v, 0.1), Wt.p(u, v - 0.9, 0.05), 0.025, WARM_WHITE, 4)
    downspout(B, Wt, 11.35, wg(11.35) - 0.1, EAVE, WARM_WHITE)
    for v in (5.6, 8.0):
        Wt.b(B.Metal, 11.24, 11.46, g + v, g + v + 0.05, 0.02, 0.14, GALV)
    for u in (7.6, 16.4, 22.6):
        Wt.q(B.Metal, u - 0.24, u + 0.24, wg(u) + 1.15, wg(u) + 1.60, 0.01, srgb(220, 220, 214))      # posted notices

    # --- two floors of flats: paired, triple and single sashes between angled bays ---
    fv = [(g + 5.22, g + 6.92), (g + 8.28, g + 9.98)]
    flats = {0: (N, [(5.95, 7.70, 1, "cross"), (9.15, 10.90, 1, "cross")], [(0.75, 4.55), (11.95, 15.75)]),
             1: (Wt, [(2.60, 4.00, 1, "cross"), (6.90, 10.20, 3, "hung"), (11.95, 12.75, 1, "hung"), (17.85, 19.65, 2, "hung"), (25.10, 25.95, 1, "hung"),
                      (26.55, 27.45, 1, "hung"), (28.60, 29.80, 1, "cross")], [(13.15, 16.95), (20.55, 24.35)]),
             2: (S, [(2.2, 3.6, 1, "cross"), (7.2, 9.0, 2, "hung"), (12.6, 14.0, 1, "cross")], []),
             3: (E, [(3.0, 4.4, 1, "cross"), (9.5, 10.5, 1, "hung"), (15.0, 16.4, 1, "cross"), (21.0, 22.0, 1, "hung"), (26.2, 27.6, 1, "cross")], [])}
    for i, (w, wins, bays) in flats.items():
        ops = [(a, b, s + (0.42 if b - a < 0.95 or un == 2 else 0.0), t, un, st) for a, b, un, st in wins for s, t in fv]
        w.holes(B.Board, 0, w.L, L1, EAVE, [o[:4] for o in ops], reveal=0.09, col=BONE, grime=False)
        for a, b, s, t, un, st in ops:
            unit(B, w, a, b, s, t, SASH, st, un, 0.12 if un > 1 else 0.0, trim=SASH, tw=0.10)
        for a, b in bays:
            angled_bay(B, w, a, b, L1 + 0.10, EAVE, 0.80, 0.95, fv, 1.30, 0.66, BONE)
        for u in (0.0, w.L):
            w.q(B.Board, max(0, u - 0.10), min(w.L, u + 0.10), L1, EAVE, 0.014, WARM_WHITE)
    for w in (S, E):
        ops = [(w.L * f - 0.6, w.L * f + 0.6, g + 2.0, g + 3.2) for f in ((0.3, 0.7) if w is S else (0.2, 0.5, 0.8))]
        w.holes(B.Board, 0, w.L, base, L1, ops, reveal=0.10, col=STEEL_BLUE)
        for o in ops:
            unit(B, w, *o, SASH, "slider", trim=SASH)
    for w, u, v in ((N, 6.8, 5.24), (N, 10.0, 8.30), (Wt, 3.3, 5.24)):
        ac_unit(B, w, u, g + v)

    # --- deep eave, frieze parapet and roof ---
    O = offset_ring(pts, -0.88)
    for i in range(4):
        a, b, c, d = pts[i], pts[(i + 1) % 4], O[(i + 1) % 4], O[i]
        B.face_to(B.Board, [(a[0], EAVE, a[1]), (b[0], EAVE, b[1]), (c[0], EAVE, c[1]), (d[0], EAVE, d[1])], DOWN, SOFFIT)
        B.face_to(B.Metal, [(a[0], EAVE + 0.26, a[1]), (b[0], EAVE + 0.26, b[1]), (c[0], EAVE + 0.24, c[1]), (d[0], EAVE + 0.24, d[1])], UP, srgb(150, 148, 142))
        w = Wall(B, d, c)
        w.q(B.Board, 0, w.L, EAVE, EAVE + 0.24, 0.0, mul(BONE, 0.9))
        w.b(B.Metal, -0.02, w.L + 0.02, EAVE + 0.17, EAVE + 0.25, 0.0, 0.05, WARM_WHITE, bottom=True)
    for w in (N, Wt, S, E):
        w.q(B.Board, 0, w.L, EAVE + 0.24, T, 0.0, mul(BONE, 0.9))
        w.b(B.Metal, -0.05, w.L + 0.05, T - 0.02, T + 0.06, -0.24, 0.05, srgb(176, 174, 166), bottom=True)
    parapet(B, pts, DECK, T, 0.2, B.Board, mul(BONE, 0.8), srgb(176, 174, 166), srgb(150, 150, 148))
    for x, z in ((-1056.0, -624.0), (-1062.5, -612.0)):
        hvac(B, x, z, DECK, 1.5, 1.1)
    for x, z in ((-1055.0, -631.0), (-1063.0, -627.0), (-1056.5, -609.0)):
        roof_fan(B, x, z, DECK, 0.3)
    B.box(B.Board, (-1059.5, DECK + 1.15, -618.0), (2.4, 2.3, 3.0), mul(BONE, 0.85), skip="b")
    B.cyl(B.Metal, (-1064.5, DECK, -630.5), (-1064.5, DECK + 1.9, -630.5), 0.16, 0.16, 8, GALV)

    # --- fire escape by the south bays ---
    iron = srgb(40, 42, 48)
    for lv in (g + 4.72, g + 7.78):
        a, b = 24.75, 27.70
        Wt.b(B.Metal, a, b, lv - 0.05, lv, 0.05, 1.05, iron, bottom=True)
        for h in (0.5, 0.95):
            for p, q in (((a, 0.0), (a, 1.05)), ((a, 1.05), (b, 1.05)), ((b, 1.05), (b, 0.0))):
                B.bar(Wt.p(p[0], lv + h, p[1]), Wt.p(q[0], lv + h, q[1]), 0.017, iron, 3)
        for i in range(9):
            u = a + (b - a) * i / 8
            B.bar(Wt.p(u, lv, 1.05), Wt.p(u, lv + 0.95, 1.05), 0.012, iron, 3)
        for u in (a + 0.3, b - 0.3):
            B.bar(Wt.p(u, lv - 0.85, 0.02), Wt.p(u, lv - 0.05, 0.95), 0.020, iron, 4)
    for va, vb, ua, ub, d in ((g + 4.72, g + 7.78, 27.2, 25.6, 0.72), (g + 7.78, g + 12.3, 25.0, 25.0, 0.98)):
        for s in (-0.2, 0.2):
            off = (0.0, s) if ua != ub else (s, 0.0)
            B.bar(Wt.p(ua + off[0], va, d + off[1]), Wt.p(ub + off[0], vb, d + off[1]), 0.022, iron, 4)
        for i in range(1, 12):
            t = i / 12
            u, v = ua + (ub - ua) * t, va + (vb - va) * t
            o = (0.0, 0.2) if ua != ub else (0.2, 0.0)
            B.bar(Wt.p(u - o[0], v, d - o[1]), Wt.p(u + o[0], v, d + o[1]), 0.012, iron, 3)
    for s in (-0.2, 0.2):                                 # gooseneck rails over the parapet
        pts3 = [Wt.p(25.0 + s, g + 12.3, 0.98), Wt.p(25.0 + s, g + 12.75, 0.75), Wt.p(25.0 + s, g + 12.8, 0.25), Wt.p(25.0 + s, g + 12.3, -0.15), Wt.p(25.0 + s, T, -0.15)]
        for p, q in zip(pts3, pts3[1:]):
            B.bar(p, q, 0.022, iron, 4)

    # --- signs ---
    Wt.b(B.Metal, 0.12, 2.86, g + 4.00, g + 5.16, 0.0, 0.08, INK, bottom=True)
    Wt.q(B.Signage, 0.16, 2.82, g + 4.04, g + 5.12, 0.084, WHITE, B.sub("BARBOARD"))
    Wt.q(B.Signage, 0.70, 2.30, g + 7.20, g + 8.05, 0.02, WHITE, B.sub("VINTAGE"))
    B.disc(Wt.p(4.35, g + 1.85, -0.086), vscl(Wt.u, 0.52), (0, 0.38, 0), "BAROVAL")
    N.q(B.Signage, 2.05, 2.95, g + 2.20, g + 2.48, -0.08, WHITE, B.sub("OPEN"))
    letters(B, N, "CAFE", 5.0, g + 2.28, 0.72, FONT_BOLD, -0.085, "CREAMY", 0.02)
    bk.q(B.Signage, 8.21, 8.61, hd - 0.42, hd - 0.20, -0.085, WHITE, B.sub("N2900"))
    blade(B, N.p(0.12, g + 3.45, 0.58), N.n, UP, 0.48, 0.38, 0.42, "PIG", INK)
    for u, key in ((3.55, "PRIDE"), (4.85, "PROGRESS")):  # flags over the corner windows
        a, v1 = u - 0.52, g + 4.0
        for j in range(4):
            p, q, dp, dq = j / 4, (j + 1) / 4, 0.14 + 0.05 * (j % 2), 0.14 + 0.05 * ((j + 1) % 2)
            B.two_sided(B.Signage, [Wt.p(a + 1.04 * p, v1 - 0.72, dp), Wt.p(a + 1.04 * q, v1 - 0.72, dq), Wt.p(a + 1.04 * q, v1, dq), Wt.p(a + 1.04 * p, v1, dp)], WHITE, B.sub(key, p, 0, q, 1))
        B.bar(Wt.p(a, v1 + 0.02, 0.16), Wt.p(a + 1.04, v1 + 0.02, 0.16), 0.016, GALV, 4)
    for w, u in ((N, 1.5), (N, 6.1), (N, 10.65), (Wt, 1.7), (Wt, 5.3)):                   # barn lights
        B.bar(w.p(u, g + 3.84, 0.0), w.p(u, g + 3.90, 0.26), 0.016, INK, 4)
        B.cyl(B.Metal, w.p(u, g + 3.60, 0.28), w.p(u, g + 3.88, 0.28), 0.13, 0.05, 8, srgb(70, 86, 100))
        B.sphere(B.Signage, w.p(u, g + 3.62, 0.28), 0.055, 5, 2, WHITE, B.sub("WARM"))

    # --- cafe and bar interiors ---
    cl, zs, zn = L1 - 0.06, -628.9, NE[1] + 0.28
    x0, x1, xm = Wt.p(4, 0)[0] + 0.28, N.p(1.62, 0)[0], N.p(8.4, 0)[0]
    for a, b, za, fc in ((xm, x1, zn, srgb(150, 104, 66)), (x0, xm, zn, srgb(104, 70, 48))):
        B.face_to(B.Board, [(a, fl - 0.02, zs), (b, fl - 0.02, zs), (b, fl - 0.02, za), (a, fl - 0.02, za)], UP, fc)
        B.face_to(B.Plaster, [(a, cl, zs), (b, cl, zs), (b, cl, za), (a, cl, za)], DOWN, srgb(96, 74, 62))
    back = Wall(B, (x1, zs), (x0, zs))
    cut = x1 - xm
    back.q(B.Signage, 0, cut, fl, cl, 0, WHITE, B.sub("IN_CAFE"))
    back.q(B.Signage, cut, back.L, fl, cl, 0, WHITE, B.sub("IN_BAR"))
    for x, want in ((x1, (-1, 0, 0)), (xm + 0.06, (1, 0, 0)), (xm - 0.06, (-1, 0, 0))):
        B.face_to(B.Board, [(x, fl, zs), (x, fl, zn + 0.95 if x != x1 else zn), (x, cl, zn + 0.95 if x != x1 else zn), (x, cl, zs)], want, srgb(166, 76, 56) if x < xm else srgb(206, 184, 136))
    zw = NW[1] + 5.35                                     # inside face of the 29th Ave wall south of its window
    if zs - zw > 0.1:
        B.face_to(B.Board, [(x0, fl, zw), (x0, fl, zs), (x0, cl, zs), (x0, cl, zw)], (1, 0, 0), srgb(166, 76, 56))
    bx = (x0 + xm) / 2 - 0.4                              # the bar, parallel to Belmont
    B.box(B.Board, (bx, fl + 0.54, -630.6), (5.2, 1.08, 0.62), OAK, skip="b")
    B.box(B.Board, (bx, fl + 1.11, -630.65), (5.4, 0.06, 0.80), srgb(84, 48, 30))
    for i in range(6):
        stool(B, bx - 2.2 + i * 0.88, fl, -631.5, srgb(128, 34, 30))
    for i in range(5):                                    # draught tower
        B.cyl(B.Metal, (bx + 0.5 + i * 0.12, fl + 1.14, -630.6), (bx + 0.5 + i * 0.12, fl + 1.52, -630.6), 0.018, 0.026, 5, GOLD_ACCENT)
    B.cyl(B.Metal, (bx + 0.4, fl + 1.34, -630.6), (bx + 1.1, fl + 1.34, -630.6), 0.045, 0.045, 7, CHROME, cap_bot=True)
    for i in range(3):                                    # pinball row along the party wall
        x, z = xm - 0.55, -633.9 + i * 0.95
        B.box(B.Metal, (x - 0.35, fl + 0.82, z), (1.25, 0.34, 0.60), [srgb(160, 36, 40), srgb(40, 70, 150), srgb(50, 50, 54)][i], skip="b")
        B.slab(B.Signage, x - 0.95, x + 0.15, z - 0.26, z + 0.26, fl + 1.0, WHITE)
        for a in (-0.9, 0.2):
            for c in (-0.25, 0.25):
                B.bar((x + a, fl, z + c), (x + a, fl + 0.68, z + c), 0.02, CHROME, 3)
        B.box(B.Metal, (x + 0.33, fl + 1.42, z), (0.24, 0.72, 0.66), INK, skip="b")
        B.quad(B.Signage, [(x + 0.205, fl + 1.10, z - 0.30), (x + 0.205, fl + 1.10, z + 0.30), (x + 0.205, fl + 1.74, z + 0.30), (x + 0.205, fl + 1.74, z - 0.30)], WHITE, B.sub("PINBALL"))
    for z in (-633.6, -631.9):                            # booths by the 29th Ave glass
        table(B, x0 + 0.9, fl, z, 1.1, 0.66, srgb(104, 62, 38))
        for s in (-1, 1):
            B.box(B.Plaster, (x0 + 0.9, fl + 0.24, z + s * 0.56), (1.1, 0.46, 0.34), srgb(122, 30, 30), skip="b")
            B.box(B.Plaster, (x0 + 0.9, fl + 0.76, z + s * 0.74), (1.1, 0.62, 0.08), srgb(104, 26, 28), skip="b")
    for x, z in ((x1 - 1.3, -633.6), (x1 - 3.2, -633.2), (x1 - 1.6, -631.2), (x1 - 3.6, -631.0)):
        table(B, x, fl, z, 0.75, 0.75, srgb(176, 128, 82))
        for s in (-1, 1):
            chair(B, x + s * 0.62, fl, z, -s * math.pi / 2, srgb(178, 182, 186))
    for x, z in ((x1 - 1.5, -632.8), (x1 - 3.5, -632.4), (bx - 1.6, -631.0), (bx, -631.0), (bx + 1.6, -631.0), (x0 + 0.9, -632.8)):
        pendant(B, x, cl, fl + 2.1, z, 0.17)

    # --- pavement ---
    q = N.p(12.7, 0, 1.05)
    picnic(B, q[0], q[2], 0.0, DARK_TABLE, 1.55)
    for u in (7.0, 14.2, 17.0, 21.4):
        q = Wt.p(u, 0, 1.15)
        picnic(B, q[0], q[2], math.pi / 2, DARK_TABLE, 1.55)
    q = N.p(9.2, 0, 1.2)
    a_frame(B, q[0], q[2], math.pi - 0.25, "BBFRAME", INK)
    for u in (3.0, 4.4, 5.8):
        q = N.p(u, 0, 2.75)
        bike_rack(B, q[0], q[2], math.pi / 2)
    shell_boxes(B, [NE, N.p(CX, 0)[::2], (c1[0], c1[2]), SW, SE], base, L1)
    shell_boxes(B, pts, L1, T)
    B.floor(SW[0], NE[0], NE[1], SW[1], fl)
    B.floor(SW[0], NE[0], NE[1], SW[1], DECK)


# =============================================================================
# 9. HERO 2B: CORNER DUPLEX AND GARAGES (2903-2905), APARTMENT HOUSE (2955) AND PLAID PANTRY (2983)
# =============================================================================

DUPLEX = srgb(188, 184, 176)
ASPHALT_SHINGLE = srgb(104, 102, 104)
HOUSE_GREY = srgb(140, 138, 140)
PP_BLUE = srgb(78, 92, 168)
PP_WAVE = [(2.35, 0.96), (4.62, 0.66), (6.77, 0.44), (7.80, 0.38), (8.90, 0.35), (10.68, 0.41), (11.52, 0.51), (13.56, 0.91), (14.24, 1.05), (15.75, 1.55)]
PP_RIVER = 0.74                      # level top of the blue band, metres above the sill (September 2025 photo)


def pp_crest(u):
    """Top of the yellow crest at u metres (pure Python, so the dry run needs no NumPy)."""
    for (a, va), (b, vb) in zip(PP_WAVE, PP_WAVE[1:]):
        if u <= b:
            return va + (vb - va) * (max(u, a) - a) / (b - a)
    return PP_WAVE[-1][1]


def pp_vinyl(B, w, p, q, v0, d):
    """Window vinyl trimmed along the top of the wave, so the glass above stays clear."""
    top = lambda u: max(PP_RIVER, pp_crest(u)) - 0.012
    us = [p] + [u for u in (4.01, 12.69, 13.56) if p + 0.02 < u < q - 0.02] + [q]
    uv = lambda u, v: B.sub("PPWAVE", (u - 2.35) / 13.4, v / 1.60)[:2]
    for a, b in zip(us, us[1:]):
        B.face(B.Signage, [w.p(a, v0, d), w.p(b, v0, d), w.p(b, v0 + top(b), d), w.p(a, v0 + top(a), d)],
               [uv(a, 0), uv(b, 0), uv(b, top(b)), uv(a, top(a))])


def hip_roof(B, x0, x1, z0, z1, ye, yr, axis, col, over=0.5, courses=5, trim=WARM_WHITE):
    """Shingled hip roof in stepped courses with gutter board and soffit; the ridge runs along `axis`."""
    x0, x1, z0, z1 = x0 - over, x1 + over, z0 - over, z1 + over
    half = ((z1 - z0) if axis == "x" else (x1 - x0)) / 2

    def ring(t, lift=0.0):
        k, y = half * t, ye + (yr - ye) * t + lift
        return [(x0 + k, y, z1 - k), (x1 - k, y, z1 - k), (x1 - k, y, z0 + k), (x0 + k, y, z0 + k)]
    wants = [(0, 1, 1), (1, 1, 0), (0, 1, -1), (-1, 1, 0)]
    for c in range(courses):
        A, C = ring(c / courses, 0.03 if c else 0.0), ring((c + 1) / courses + (0.04 if c < courses - 1 else 0.0))
        for i in range(4):
            j = (i + 1) % 4
            P = [A[i], A[j], C[j], C[i]]
            if vlen(vsub(C[i], C[j])) < 1e-3:
                P = P[:3]
            B.face_to(B.Shingle, P, wants[i], mul(col, B.rng.uniform(0.92, 1.08)))
    E0 = ring(0.0)
    for i in range(4):
        j = (i + 1) % 4
        B.face_to(B.Board, [vsub(E0[i], (0, 0.20, 0)), vsub(E0[j], (0, 0.20, 0)), E0[j], E0[i]], (wants[i][0], 0, wants[i][2]), trim)
    B.face_to(B.Board, [vsub(p, (0, 0.19, 0)) for p in E0], DOWN, mul(trim, 0.85))


def windows(B, w, ops, col, trim, **kw):
    for a, b, v0, v1, n in ops:
        unit(B, w, a, b, v0, v1, col, "hung", n, 0.10 if n > 1 else 0.0, trim=trim, **kw)


def build_duplex(B, pts, bot):
    B.set_obj("Duplex2903")
    x0, x1, z0, z1 = -1064.45, -1052.88, -672.58, -654.15
    main = [(x0, z1), (x1, z1), (x1, z0), (x0, z0)]
    gar = [(-1064.36, z0), (-1060.85, z0), (-1060.83, -683.03), (-1066.12, -683.05), (-1066.16, -674.46), (-1064.36, -674.46)]
    g = walk(-1058.0, -653.0)
    base, F1, F2, EAVE = g - 0.35, g + 0.75, g + 3.85, g + 6.85
    skirt(B, main, bot, base + 0.12)
    skirt(B, gar, bot, base + 0.12)
    S, E, N, Wt = ring_walls(B, main)
    u1, u2, d1, d2 = F2 + 0.75, F2 + 2.35, F1 + 0.75, F1 + 2.45
    upper = {S: [(1.3, 3.5, u1, u2, 2), (5.2, 6.4, u1, u2, 1), (8.1, 10.3, u1, u2, 2)], E: [(2.6, 3.7, u1, u2, 1), (7.6, 9.4, u1, u2, 2), (13.4, 14.5, u1, u2, 1)],
             N: [(1.6, 2.7, u1, u2, 1), (4.7, 6.5, u1, u2, 2), (8.4, 9.9, u1, u2, 2)], Wt: [(1.3, 3.0, u1, u2, 2), (5.3, 7.4, u1, u2, 2), (10.4, 12.2, u1, u2, 2), (14.9, 16.8, u1, u2, 2)]}
    lower = {S: [(0.9, 3.3, d1, d2, 2), (8.3, 10.7, d1, d2, 2)], E: [(2.6, 3.7, d1, d2, 1), (7.6, 9.4, d1, d2, 2), (13.4, 14.5, d1, d2, 1)], N: [],
             Wt: [(4.7, 6.9, d1, d2, 2), (10.4, 12.2, d1, d2, 2), (14.9, 16.8, d1, d2, 2)]}
    porch, wd = (4.15, 7.45, F1, F1 + 2.65), (1.0, 1.95, F1, F1 + 2.1)
    for w in (S, E, N, Wt):
        extra = [(*porch, "lrt")] if w is S else [wd] if w is Wt else []
        w.holes(B.Concrete, 0, w.L, base, F1 - 0.12, [], col=srgb(150, 148, 142))
        w.b(B.Board, -0.03, w.L + 0.03, F1 - 0.16, F1 - 0.02, 0, 0.05, WARM_WHITE, bottom=True)
        w.holes(B.Board, 0, w.L, F1 - 0.12, F2, [o[:4] for o in lower[w]] + extra, reveal=0.10, col=DUPLEX, grime=False)
        w.holes(B.Board, 0, w.L, F2, EAVE, [o[:4] for o in upper[w]], reveal=0.10, col=DUPLEX, grime=False)
        w.b(B.Board, -0.05, w.L + 0.05, F2 - 0.06, F2 + 0.10, 0, 0.07, WARM_WHITE, bottom=True)
        windows(B, w, lower[w] + upper[w], srgb(70, 66, 62), WARM_WHITE)
        for u in (0.0, w.L):
            w.q(B.Board, max(0, u - 0.11), min(w.L, u + 0.11), F1, EAVE, 0.016, WARM_WHITE)
    hip_roof(B, x0, x1, z0, z1, EAVE + 0.20, g + 10.35, "z", ASPHALT_SHINGLE, 0.75)
    n = 17                                                # exposed rafter tails under the eave
    for w in (S, Wt):
        for i in range(n):
            u = 0.3 + (w.L - 0.6) * i / (n - 1)
            w.b(B.Board, u - 0.045, u + 0.045, EAVE - 0.14, EAVE + 0.01, 0.0, 0.66, WARM_WHITE, top=False, bottom=True)
    bz = -665.5
    B.box(B.Block, (-1059.6, g + 10.6, bz), (0.72, 2.3, 0.72), srgb(158, 84, 66), skip="b")
    B.box(B.Concrete, (-1059.6, g + 11.80, bz), (0.90, 0.14, 0.90), CONCRETE_C)

    recess(B, S, *porch[:2], F1, porch[3], 0.10, 1.55, B.Board, DUPLEX, srgb(120, 118, 112))      # inset front porch, two doors
    r = S.back(1.55, *porch[:2])
    r.q(B.Board, 0, r.L, F1, porch[3], 0, DUPLEX)
    for a, c in ((0.35, srgb(112, 46, 40)), (2.00, srgb(60, 84, 96))):
        r.b(B.Board, a - 0.08, a + 1.03, F1, F1 + 2.2, 0, 0.12, WARM_WHITE, top=True)
        door(B, r, a, a + 0.95, F1, F1 + 2.1, c, WARM_WHITE, d=0.13, solid=True)
    brick = srgb(150, 74, 58)
    for u in (4.05, 7.55):
        S.b(B.Block, u - 0.22, u + 0.22, base, F1 + 0.55, 0.0, 0.95, brick)
        S.b(B.Concrete, u - 0.27, u + 0.27, F1 + 0.55, F1 + 0.62, 0.0, 1.0, CONCRETE_C)
    for i in range(4):
        S.b(B.Concrete, 4.27, 7.33, base, F1 - 0.18 * i, 0.0, 0.25 + 0.23 * i, CONCRETE_C, ends=False)
    B.mark(f"RAMP_{len(B.markers):03d}", S.p(5.8, g + 0.33, 0.55), 0.0, (3.0, 0.12, 1.25),
           ((1, 0, 0), (0, math.cos(0.62), -math.sin(0.62)), (0, math.sin(0.62), math.cos(0.62))))

    door(B, Wt, *wd, srgb(96, 84, 76), WARM_WHITE, solid=True)                                     # side porch by the garages
    Wt.b(B.Concrete, 0.45, 2.75, base, F1, 0.0, 1.35, srgb(140, 138, 134))
    for i in range(3):
        Wt.b(B.Concrete, 2.75 + 0.28 * i, 3.03 + 0.28 * i, base, F1 - 0.19 * (i + 1), 0.0, 1.35, CONCRETE_C)
    for u in (0.55, 2.62):
        Wt.b(B.Board, u - 0.07, u + 0.07, F1, F1 + 2.35, 1.16, 1.30, WARM_WHITE, top=False)
        B.face_to(B.Board, [Wt.p(u - 0.07, F1, 1.16), Wt.p(u + 0.07, F1, 1.16), Wt.p(u + 0.07, F1 + 2.35, 1.16), Wt.p(u - 0.07, F1 + 2.35, 1.16)], vscl(Wt.n, -1), WARM_WHITE)
    B.face_to(B.Shingle, [Wt.p(0.25, F1 + 2.45, 1.55), Wt.p(2.95, F1 + 2.45, 1.55), Wt.p(2.95, F1 + 2.95, 0.0), Wt.p(0.25, F1 + 2.95, 0.0)], vadd(Wt.n, UP), srgb(70, 68, 72))
    Wt.b(B.Board, 0.25, 2.95, F1 + 2.32, F1 + 2.45, 0.0, 1.55, WARM_WHITE, top=False, bottom=True)

    G = ring_walls(B, gar)                                # garage wing with its flat deck roof
    gg = walk(-1067.2, -679.0)
    top = gg + 3.05
    for w in G:
        front = w.L > 8 and w.n[0] < -0.9
        gops = [(0.95, 3.75, gg, gg + 2.15), (4.75, 7.55, gg, gg + 2.15)] if front else []
        w.holes(B.Board, 0, w.L, base, top, gops, reveal=0.14, col=DUPLEX)
        w.b(B.Board, -0.06, w.L + 0.06, top - 0.10, top + 0.06, 0.0, 0.08, CHARCOAL, bottom=True)
        for a, b, v0, v1 in gops:
            for q in ((a - 0.14, a, v0, v1 + 0.14), (b, b + 0.14, v0, v1 + 0.14), (a, b, v1, v1 + 0.14)):
                w.b(B.Board, *q, 0.0, 0.03, WARM_WHITE, top=False)
            for j in range(4):                            # raised-panel sectional door
                y0, y1 = v0 + (v1 - v0) * j / 4, v0 + (v1 - v0) * (j + 1) / 4
                w.b(B.Metal, a, b, y0, y1 - 0.02, -0.14, -0.08, srgb(196, 194, 186), ends=False)
                for i in range(4):
                    c = a + (b - a) * (i + 0.5) / 4
                    w.q(B.Metal, c - 0.27, c + 0.27, y0 + 0.11, y1 - 0.12, -0.072, srgb(180, 178, 171))
            w.b(B.Metal, a + 0.2, a + 0.28, v0 + 0.85, v0 + 1.0, -0.08, -0.03, INK)
            c = (a + b) / 2                               # slatted vent panels over each door
            w.b(B.Board, c - 1.0, c + 1.0, v1 + 0.26, v1 + 0.72, 0.0, 0.03, WARM_WHITE)
            w.q(B.Metal, c - 0.88, c + 0.88, v1 + 0.32, v1 + 0.67, 0.034, srgb(64, 62, 60))
            for i in range(9):
                u = c - 0.88 + 1.76 * (i + 0.5) / 9
                w.q(B.Board, u - 0.03, u + 0.03, v1 + 0.32, v1 + 0.67, 0.04, WARM_WHITE)
    B.poly_flat(B.Roof, gar, top + 0.05, srgb(96, 94, 94))
    B.drape(B.Concrete, -1069.6, -1066.2, -683.0, -674.6, 0.05, 3.0, srgb(150, 148, 144))
    for x, z in ((-1065.3, -660.5), (-1065.3, -657.6), (-1063.0, -653.4), (-1055.0, -653.4), (-1053.9, -653.4)):
        y = dem(x, z)
        B.shrub(x, y - 0.05, z, 0.42, 0.85, srgb(70, 104, 58))
        B.prop(x, z, y, (0.7, 0.8, 0.7))
    shell_boxes(B, main, base, EAVE)
    shell_boxes(B, gar, base, top)
    B.floor(x0, x1, z0, z1, F1)
    B.floor(-1066.1, -1060.9, -683.0, -674.5, top)
    B.solid(x0, x1, EAVE, EAVE + 1.6, z0, z1)
    B.solid(-1061.5, -1055.8, EAVE + 1.6, g + 10.2, -667.5, -659.2)


def build_house(B, bot):
    B.set_obj("House2955")
    x0, x1, z0, z1 = -1019.72, -1006.10, -677.68, -657.22
    main = [(x0, z1), (x1, z1), (x1, z0), (x0, z0)]
    S, E, N, Wt = ring_walls(B, main)
    g = walk(-1013.0, -655.6)
    base, F1, F2, EAVE = g - 0.30, g + 1.05, g + 4.10, g + 7.05
    skirt(B, main, bot, base + 0.12)
    D = 2.05                                              # depth of the stacked corner porches
    bays = [(0.55, 6.45), (7.15, S.L - 0.55)]
    lv = [(F1, F2), (F2, EAVE)]
    for k, (v0, v1) in enumerate(lv):
        S.holes(B.Board, 0, S.L, base if k == 0 else v0, v1, [(a, b, v0 + 1.02, v0 + 2.55) for a, b in bays], reveal=0.24, col=HOUSE_GREY, grime=False)
        for a, b in bays:
            r = S.back(D, a, b)
            ops = [(0.5, 1.45, v0 + 0.05, v0 + 2.15), (2.2, 5.3, v0 + 0.75, v0 + 2.25)]
            r.holes(B.Board, 0, r.L, v0, v1 - 0.12, ops, reveal=0.10, col=mul(HOUSE_GREY, 1.1), grime=False)
            door(B, r, *ops[0], srgb(214, 212, 204), WARM_WHITE, solid=True)
            windows(B, r, [(*ops[1], 2)], srgb(232, 230, 224), WARM_WHITE, tw=0.14)
            recess(B, S, a, b, v0, v1 - 0.12, 0.24, D, B.Board, HOUSE_GREY, srgb(128, 124, 118))
            S.b(B.Board, a - 0.05, b + 0.05, v0 + 0.98, v0 + 1.05, -0.26, 0.05, WARM_WHITE, bottom=True)
            inner = Wall(B, S.p(b, 0, -0.24)[::2], S.p(a, 0, -0.24)[::2])
            inner.q(B.Board, 0, b - a, v0, v0 + 1.0, 0, mul(HOUSE_GREY, 0.9))
        S.b(B.Board, -0.04, S.L + 0.04, v0 - 0.10, v0 + 0.10, 0, 0.05, mul(HOUSE_GREY, 1.15), bottom=True)
    side = [(3.2, 4.1), (5.6, 6.5), (8.0, 8.9), (10.6, 12.6), (14.2, 15.1), (17.6, 18.5)]
    for w, rev in ((E, False), (Wt, True), (N, False)):
        sp = [(w.L - b, w.L - a) for a, b in side] if rev else side if w is E else [(1.6, 3.2), (6.0, 7.6), (10.4, 12.0)]
        ops = [(a, b, v0 + (1.35 if 0 < i < 3 and w is not N and i == 2 else 0.72), v0 + 2.3, 2 if b - a > 1.2 else 1) for v0, _ in lv for i, (a, b) in enumerate(sp)]
        w.holes(B.Board, 0, w.L, base, EAVE, [o[:4] for o in ops], reveal=0.10, col=HOUSE_GREY)
        windows(B, w, ops, srgb(232, 230, 224), WARM_WHITE)
    for u in (2.4, 7.3, 13.4):
        downspout(B, E, u, g - 0.1, EAVE, mul(HOUSE_GREY, 0.9))
    hip_roof(B, x0, x1, z0, z1, EAVE + 0.20, g + 10.95, "z", srgb(150, 150, 152), 0.70)
    dx, dz = -1012.9, z1 - 0.9                            # front dormer
    B.box(B.Board, (dx, g + 8.75, dz - 1.2), (3.2, 1.7, 2.6), HOUSE_GREY, skip="bt")
    f = Wall(B, (dx - 1.6, dz + 0.1), (dx + 1.6, dz + 0.1))
    f.q(B.Board, 0, 3.2, g + 7.9, g + 9.6, 0.0, HOUSE_GREY)
    for a in (0.45, 1.75):
        f.q(B.Signage, a, a + 1.0, g + 8.35, g + 9.3, 0.02, WHITE, B.sub("APT_D"))
        for q in ((a - 0.09, a, g + 8.28, g + 9.38), (a + 1.0, a + 1.09, g + 8.28, g + 9.38), (a, a + 1.0, g + 8.28, g + 8.35), (a, a + 1.0, g + 9.3, g + 9.38)):
            f.b(B.Board, *q, 0.0, 0.05, WARM_WHITE, top=False)
    hip_roof(B, dx - 1.6, dx + 1.6, dz - 3.2, dz + 0.1, g + 9.68, g + 10.75, "z", srgb(150, 150, 152), 0.35, 3)
    for i in range(6):                                    # concrete stair up to the front walk
        S.b(B.Concrete, 1.3, 3.0, base, F1 - 0.175 * i, 0.0, 0.34 + 0.27 * i, CONCRETE_C, top=True)
    for u in (1.22, 3.08):
        B.bar(S.p(u, F1 + 0.9, 0.1), S.p(u, g + 0.95, 1.65), 0.022, INK, 5)
        B.bar(S.p(u, g + 0.0, 1.65), S.p(u, g + 0.95, 1.65), 0.022, INK, 5)
    for i in range(7):
        x = x0 + 5.0 + i * 1.3
        B.shrub(x, dem(x, -656.3) - 0.05, -656.3, 0.42, 0.62, srgb(74, 104, 62))
    B.prop(-1010.9, -656.3, dem(-1010.9, -656.3), (8.6, 0.6, 0.8))
    B.mark(f"RAMP_{len(B.markers):03d}", S.p(2.15, g + 0.48, 0.85), 0.0, (1.7, 0.12, 2.0),
           ((1, 0, 0), (0, math.cos(0.57), -math.sin(0.57)), (0, math.sin(0.57), math.cos(0.57))))
    shell_boxes(B, main, base, EAVE)
    B.floor(x0, x1, z0, z1, F1)
    B.solid(x0, x1, EAVE, EAVE + 1.5, z0, z1)
    B.solid(-1016.5, -1009.3, EAVE + 1.5, g + 10.8, -674.4, -660.5)


def build_plaid(B, bot):
    B.set_obj("PlaidPantry")
    x0, x1, z0, z1 = -1005.80, -987.36, -681.78, -667.05
    main = [(x0, z1), (x1, z1), (x1, z0), (x0, z0)]
    S, E, N, Wt = ring_walls(B, main)
    g = walk(-996.0, -665.6)
    fl, base, T, DECK = g + 0.02, g - 0.30, g + 4.20, g + 3.70
    skirt(B, main, bot, base + 0.12)
    WH = srgb(238, 238, 236)
    a, b, sill, hd = 2.35, 15.75, g + 0.42, g + 2.70
    S.holes(B.Block, 0, S.L, base, T, [(a, b, base, hd, "lrt")], reveal=0.16, col=WH)
    E.holes(B.Block, 0, E.L, base, T, [], col=WH)
    N.holes(B.Block, 0, N.L, base, T, [(3.0, 4.0, fl, fl + 2.1)], col=WH)
    door(B, N, 3.0, 4.0, fl, fl + 2.1, srgb(110, 116, 124), CHARCOAL, solid=True)
    Wt.holes(B.Block, 0, Wt.L, base, T, [], col=WH)

    # --- shopfront (u = metres east of the southwest corner), panes as photographed in September 2025 ---
    panes = [(2.35, 4.62), (4.70, 6.77), (6.85, 8.82), (8.90, 10.68), (10.76, 11.52), (13.56, 14.16), (14.24, 15.75)]
    dr = (11.60, 13.48)
    for p, q in panes:
        S.b(B.Metal, p, q, base, sill - 0.05, -0.14, -0.02, srgb(44, 74, 166), ends=False)
        glazing(B, S, p, q, sill - 0.05, hd, WH)
        t0, t1 = (p - a) / (b - a), (q - a) / (b - a)
        S.q(B.Signage, p + 0.05, q - 0.05, hd - 0.47, hd - 0.05, -0.09, WHITE, B.sub("PPHEAD", t0, 0, t1, 1))
        pp_vinyl(B, S, p + 0.05, q - 0.05, sill, -0.09)
    S.b(B.Concrete, *dr, base, fl, -0.3, 0.0, CONCRETE_C, ends=False)
    door(B, S, *dr, fl, hd, ALU, WH, head=fl + 2.12, leaves=2)
    S.q(B.Signage, dr[0] + 0.1, dr[1] - 0.1, hd - 0.46, hd - 0.08, -0.08, WHITE, B.sub("PLAID"))
    for p, q in ((dr[0] + 0.13, dr[0] + 0.86), (dr[1] - 0.86, dr[1] - 0.13)):
        pp_vinyl(B, S, p, q, sill, -0.10)
    hood = [(4.86, 0.76), (5.51, 0.82), (5.80, 1.05), (6.06, 1.23), (6.43, 1.08), (6.71, 0.95)]      # Mount Hood line in the COFFEE pane
    for (u0, v0), (u1, v1) in zip(hood, hood[1:]):
        B.face_to(B.Metal, [S.p(u0, sill + v0, -0.09), S.p(u1, sill + v1, -0.09), S.p(u1, sill + v1 + 0.035, -0.09), S.p(u0, sill + v0 + 0.035, -0.09)], S.n, SASH)
    S.q(B.Signage, 17.15, 17.45, g + 1.55, g + 2.00, 0.02, WHITE, B.sub("ACCESS"))
    S.q(B.Signage, 13.70, 14.02, hd - 0.72, hd - 0.52, -0.088, WHITE, B.sub("N2983"))

    vb, vt, db, dt = g + 2.78, g + 4.42, 1.50, 1.28       # standing-seam mansard over the walk
    F = lambda u, t, o=0.0: S.p(u, vb + (vt - vb) * t, db + (dt - db) * t + o)
    ua, ub = -0.05, S.L + 0.30
    B.face_to(B.Metal, [F(ua, 0), F(ub, 0), F(ub, 1), F(ua, 1)], S.n, PP_BLUE)
    for i in range(45):
        u = ua + 0.03 + (ub - ua - 0.06) * i / 44
        B.face_to(B.Metal, [F(u - 0.02, 0, 0.035), F(u + 0.02, 0, 0.035), F(u + 0.02, 1, 0.035), F(u - 0.02, 1, 0.035)], S.n, mul(PP_BLUE, 1.25))
        for s in (-1, 1):
            B.face_to(B.Metal, [F(u + s * 0.02, 0), F(u + s * 0.02, 0, 0.035), F(u + s * 0.02, 1, 0.035), F(u + s * 0.02, 1)], vscl(S.u, s), mul(PP_BLUE, 0.8))
    for u, s in ((ua, -1), (ub, 1)):
        B.face_to(B.Metal, [S.p(u, vb, 0), F(u, 0), F(u, 1), S.p(u, vt, 0)], vscl(S.u, s), PP_BLUE)
    B.face_to(B.Metal, [S.p(ua, vb, 0), S.p(ub, vb, 0), F(ub, 0), F(ua, 0)], DOWN, srgb(226, 226, 222))
    B.face_to(B.Metal, [S.p(ua, vt, -0.3), S.p(ub, vt, -0.3), F(ub, 1), F(ua, 1)], UP, srgb(70, 84, 150))
    bk = Wall(B, S.p(ub, 0, -0.3)[::2], S.p(ua, 0, -0.3)[::2])
    bk.q(B.Metal, 0, bk.L, DECK, vt, 0, srgb(70, 84, 150))
    S.b(B.Metal, 7.25, 12.65, g + 3.08, g + 4.22, db - 0.2, db + 0.16, srgb(206, 202, 190), bottom=True)
    S.q(B.Signage, 7.31, 12.59, g + 3.13, g + 4.17, db + 0.166, WHITE, B.sub("PLAID"))
    for u in (4.3, 9.2, 14.2):                            # fluorescent strips under the soffit
        S.b(B.Signage, u - 0.9, u + 0.9, vb - 0.07, vb, 0.70, 0.86, WHITE, top=False, bottom=True, uv=B.sub("LIGHT"))
    for u in (4.6, 18.2):                                 # floodlights on the fascia cap
        q = F(u, 1)
        B.bar(q, vadd(q, (0, 0.22, 0)), 0.03, GALV, 4)
        B.box(B.Metal, vadd(q, (0, 0.34, 0.06)), (0.42, 0.24, 0.30), srgb(92, 86, 78))
        B.slab(B.Signage, q[0] - 0.17, q[0] + 0.17, q[2] - 0.04, q[2] + 0.18, q[1] + 0.215, WHITE, DOWN)
    parapet(B, main, DECK, T, 0.2, B.Block, WH, srgb(190, 190, 188))
    for x, z in ((-1001.5, -675.5), (-993.0, -674.0), (-997.5, -678.5)):
        hvac(B, x, z, DECK, 1.9, 1.3)
    for x, z in ((-990.0, -678.5), (-1003.0, -671.0)):
        roof_fan(B, x, z, DECK)

    interior(B, S, 2.0, 16.1, fl, hd + 0.25, 9.5, ["IN_MART", "IN_MART"], 0.3, srgb(206, 204, 198), srgb(232, 232, 226))
    for i, d in enumerate((-3.3, -5.1, -6.9)):            # gondola shelving
        for u0, u1 in ((3.0, 7.2), (7.9, 11.0)):
            c = S.p((u0 + u1) / 2, fl + 0.72, d)
            B.box(B.Metal, c, (u1 - u0, 1.44, 0.10), srgb(214, 212, 206), skip="b")
            for s in (-1, 1):
                for k in range(4):
                    v = fl + 0.14 + k * 0.36
                    B.box(B.Signage, (c[0], v + 0.13, c[2] + s * 0.21), (u1 - u0 - 0.1, 0.25, 0.30), WHITE, skip="b", uv=B.sub("SHELF", 0, k / 4, 1, (k + 1) / 4))
                    B.box(B.Metal, (c[0], v - 0.01, c[2] + s * 0.23), (u1 - u0, 0.025, 0.38), srgb(228, 226, 220))
    c = S.p(14.4, fl + 0.5, -2.6)                         # till counter and hot case
    B.box(B.Board, c, (2.6, 1.0, 0.75), srgb(60, 78, 160), skip="b")
    B.box(B.Board, (c[0], fl + 1.02, c[2]), (2.7, 0.05, 0.9), srgb(206, 202, 194))
    B.box(B.Metal, (c[0] + 0.5, fl + 1.24, c[2]), (0.42, 0.36, 0.34), INK, skip="b")
    B.box(B.Signage, (c[0] - 0.6, fl + 1.32, c[2]), (0.8, 0.55, 0.45), WHITE, skip="b", uv=B.sub("SHELF"))

    # --- forecourt: walk, stalls, wheel stops, guard posts, street edge ---
    B.drape(B.Concrete, x0 + 0.05, x1 - 0.02, z1 + 0.02, z1 + 1.72, WALK_LIFT, 3.0, CONCRETE_C)
    P0, P1, Q0, Q1 = -1005.3, -986.2, z1 + 1.72, -655.35
    for i in range(7):                                    # kerb face toward the stalls
        xa, xb = x0 + 0.05 + (x1 - x0 - 0.07) * i / 7, x0 + 0.05 + (x1 - x0 - 0.07) * (i + 1) / 7
        B.face_to(B.Concrete, [(xa, dem(xa, Q0) - 0.05, Q0), (xb, dem(xb, Q0) - 0.05, Q0), (xb, walk(xb, Q0), Q0), (xa, walk(xa, Q0), Q0)], (0, 0, 1), srgb(206, 184, 96))
    B.drape(B.Asphalt, P0, P1, Q0, Q1, 0.035, 2.6, srgb(92, 92, 94))
    for i in range(8):                                    # 2.6 m stalls
        x = -1004.6 + i * 2.55
        B.beam(B.Metal, (x, dem(x, Q0 + 0.3) + 0.045, Q0 + 0.3), (x + 0.9, dem(x + 0.9, Q0 + 5.0) + 0.045, Q0 + 5.0), 0.10, 0.012, srgb(232, 180, 44))
        if i < 7:
            c = (x + 1.35, dem(x + 1.35, Q0 + 0.55) + 0.11, Q0 + 0.55)
            B.box(B.Concrete, c, (1.75, 0.15, 0.17), srgb(178, 174, 166), skip="b")
            B.prop(c[0], c[2], c[1] - 0.08, (1.75, 0.15, 0.17))
    for u in (3.05, 4.85, 7.9, 10.75, 13.5, 15.6):        # green guard posts with white reflective bands
        q = S.p(u, 0, 1.45)
        y = walk(q[0], q[2])
        B.cyl(B.Metal, (q[0], y - 0.05, q[2]), (q[0], y + 0.82, q[2]), 0.055, 0.055, 7, srgb(28, 84, 66))
        B.cyl(B.Metal, (q[0], y + 0.82, q[2]), (q[0], y + 1.0, q[2]), 0.056, 0.056, 7, WARM_WHITE)
        B.mark(f"BOLLARD_{len(B.markers):03d}", (q[0], y, q[2]), 0.0, (0.12, 1.0, 0.12))
    for xa, xb in ((-1005.2, -999.8), (-992.6, -986.3)):  # planted street edge either side of the driveway
        for za, zb in ((Q1 - 0.05, Q1 + 0.13), (Q1 + 1.02, Q1 + 1.20)):
            c = ((xa + xb) / 2, dem((xa + xb) / 2, Q1) + 0.10, (za + zb) / 2)
            B.box(B.Concrete, c, (xb - xa, 0.34, 0.18), CONCRETE_C, skip="b")
        B.slab(B.Garden, xa, xb, Q1 + 0.13, Q1 + 1.02, dem((xa + xb) / 2, Q1) + 0.20, srgb(106, 82, 60))
        for i in range(5):
            x = xa + (xb - xa) * (i + 0.5) / 5
            B.shrub(x, dem(x, Q1) + 0.17, Q1 + 0.57, 0.36, 0.48, srgb(92, 120, 68))
        B.prop((xa + xb) / 2, Q1 + 0.57, dem((xa + xb) / 2, Q1), (xb - xa, 0.55, 1.25))
    shell_boxes(B, main, base, T)
    B.floor(x0, x1, z0, z1 + 1.7, g)
    B.floor(x0, x1, z0, z1, DECK)
    B.solid(x0, x1, vb, vt, z1, z1 + 1.45)


def build_west(fps):
    B = Block("BB", 2900, BB_ATLAS, {"Wood": "Board", "Plaster": "Board", "Brick": "Block"})
    polys = [fps[k]["pts"] for k in (ID_BONES, ID_DUPLEX, ID_PLAID)]
    md = min_dem_of(polys)
    bot = md - BURIAL_DEPTH
    build_bones(B, polys[0], bot)
    build_duplex(B, polys[1], bot)
    build_house(B, bot)
    build_plaid(B, bot)
    return B, extent_of(polys), md


# =============================================================================
# 10. PURE NUMPY 2048 x 2048 PBR TEXTURES (TrueType glyphs rasterised here, no PIL)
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


class TrueType:
    """Minimal glyf/cmap reader: enough to fill simple and compound Latin outlines."""

    def __init__(self, path):
        d = self.d = Path(path).read_bytes()
        U = self.U = lambda fmt, o: struct.unpack_from(">" + fmt, d, o)
        self.t = {d[12 + 16 * i:16 + 16 * i]: U("II", 20 + 16 * i)[0] for i in range(U("H", 4)[0])}
        self.upm, = U("H", self.t[b"head"] + 18)
        self.long, = U("h", self.t[b"head"] + 50)
        self.nh, = U("H", self.t[b"hhea"] + 34)
        cm = self.t[b"cmap"]
        subs = [U("HHI", cm + 4 + 8 * i) for i in range(U("H", cm + 2)[0])]
        o = next(cm + s[2] for s in subs if U("H", cm + s[2])[0] == 4)
        n = U("H", o + 6)[0] // 2
        self.end, self.start = U(f"{n}H", o + 14), U(f"{n}H", o + 16 + 2 * n)
        self.delta, self.ro, self.roff = U(f"{n}H", o + 16 + 4 * n), U(f"{n}H", o + 16 + 6 * n), o + 16 + 6 * n

    def gid(self, ch):
        c = ord(ch)
        for i, e in enumerate(self.end):
            if c <= e:
                if c < self.start[i]:
                    return 0
                if self.ro[i] == 0:
                    return (c + self.delta[i]) & 0xFFFF
                g, = self.U("H", self.roff + 2 * i + self.ro[i] + 2 * (c - self.start[i]))
                return (g + self.delta[i]) & 0xFFFF if g else 0
        return 0

    def advance(self, g):
        return self.U("H", self.t[b"hmtx"] + 4 * min(g, self.nh - 1))[0]

    def contours(self, g):
        loca = self.t[b"loca"]
        a, b = self.U("II", loca + 4 * g) if self.long else (2 * v for v in self.U("HH", loca + 2 * g))
        if a == b:
            return []
        o = self.t[b"glyf"] + a
        nc, = self.U("h", o)
        o += 10
        if nc < 0:
            out = []
            while True:
                fl, gi = self.U("HH", o)
                dx, dy = self.U("hh", o + 4) if fl & 1 else self.U("bb", o + 4)
                o += (8 if fl & 1 else 6) + (2 if fl & 8 else 4 if fl & 0x40 else 8 if fl & 0x80 else 0)
                out += [[(x + dx, y + dy) for x, y in c] for c in self.contours(gi)]
                if not fl & 0x20:
                    return out
        ends = self.U(f"{nc}H", o)
        o += 2 * nc
        o += 2 + self.U("H", o)[0]
        np_, flags = ends[-1] + 1, []
        while len(flags) < np_:
            f = self.d[o]; o += 1
            flags.append(f)
            if f & 8:
                flags += [f] * self.d[o]; o += 1
        axes = []
        for short, same in ((2, 16), (4, 32)):
            v, vals = 0, []
            for f in flags:
                if f & short:
                    v += self.d[o] if f & same else -self.d[o]; o += 1
                elif not f & same:
                    v += self.U("h", o)[0]; o += 2
                vals.append(v)
            axes.append(vals)
        out, s = [], 0
        for e in ends:
            P = [(axes[0][i], axes[1][i], flags[i] & 1) for i in range(s, e + 1)]
            s = e + 1
            Q = []
            for i, q in enumerate(P):                # insert implied on-curve midpoints
                r = P[(i + 1) % len(P)]
                Q.append(q)
                if not q[2] and not r[2]:
                    Q.append(((q[0] + r[0]) / 2, (q[1] + r[1]) / 2, 1))
            k = next(i for i, q in enumerate(Q) if q[2])
            Q = Q[k:] + Q[:k] + [Q[k]]
            poly, i = [Q[0][:2]], 1
            while i < len(Q):
                if Q[i][2]:
                    poly.append(Q[i][:2]); i += 1
                else:
                    (ax, ay), (bx, by), (cx, cy) = poly[-1], Q[i][:2], Q[i + 1][:2]
                    for t in (0.25, 0.5, 0.75, 1.0):
                        m = 1 - t
                        poly.append((m * m * ax + 2 * m * t * bx + t * t * cx, m * m * ay + 2 * m * t * by + t * t * cy))
                    i += 2
            out.append(poly)
        return out


_FONTS = {}


def text_mask(shape, body, cx, cy, width, height, font=FONT_BOLD, ss=3):
    """Anti-aliased nonzero-winding text coverage, fitted inside width x height pixels and centred on (cx, cy)."""
    if font not in _FONTS:
        _FONTS[font] = TrueType(font)
    f, pen, polys = _FONTS[font], 0, []
    for ch in body:
        g = f.gid(ch)
        polys += [np.array([(x + pen, y) for x, y in c], dtype=float) for c in f.contours(g)]
        pen += f.advance(g)
    if not polys:
        return np.zeros(shape)
    P = np.concatenate(polys)
    lo, hi = P.min(0), P.max(0)
    k = min(width / (hi[0] - lo[0]), height / (hi[1] - lo[1]))
    H, W = shape[0] * ss, shape[1] * ss
    acc = np.zeros((H, W + 1), dtype=np.int32)
    for poly in polys:
        X = (cx + (poly[:, 0] - (lo[0] + hi[0]) / 2) * k) * ss
        Y = (cy - (poly[:, 1] - (lo[1] + hi[1]) / 2) * k) * ss
        for xa, ya, xb, yb in zip(X, Y, np.roll(X, -1), np.roll(Y, -1)):
            if ya == yb:
                continue
            y0, y1 = max(0, math.ceil(min(ya, yb) - 0.5)), min(H, math.ceil(max(ya, yb) - 0.5))
            if y1 <= y0:
                continue
            rows = np.arange(y0, y1)
            cols = np.clip(np.ceil(xa + (rows + 0.5 - ya) * (xb - xa) / (yb - ya) - 0.5), 0, W).astype(int)
            np.add.at(acc, (rows, cols), 1 if yb > ya else -1)
    cov = (np.cumsum(acc, 1)[:, :W] != 0).astype(float)
    return cov.reshape(shape[0], ss, shape[1], ss).mean((1, 3))


def noise(seed, beta=1.5, lo=2, hi=48):
    return up(spectral(512, beta, lo, hi, seed=seed), TEX_RES)


def grid():
    return np.mgrid[0:TEX_RES, 0:TEX_RES].astype(float)


def line(t, period, width):
    """1 on lines repeating every `period` pixels, fading over `width` pixels."""
    m = t % period
    return np.clip(1.0 - np.minimum(m, period - m) / width, 0.0, 1.0)


def tinted(a, warm=(1.0, 0.985, 0.965), peak=0.9):
    return ensure_min_peak(np.clip(np.dstack([a * c for c in warm]), 0.0, 1.0), peak)


def tex_brick(seed, rows, cols, spread=0.10, dark=0.0, joint=5.0, speckle=0.2, level=0.88, hue=0.04, grout=0.70):
    """Running-bond masonry, neutral-bright for vertex tinting. `dark` is the share of burnt units; also used for block."""
    rng = np.random.default_rng(seed)
    y, x = grid()
    rh, cw = TEX_RES / rows, TEX_RES / cols
    r = np.minimum((y // rh).astype(int), rows - 1)
    xs = (x + (r % 2) * cw / 2) % TEX_RES
    c = np.minimum((xs // cw).astype(int), cols - 1)
    tone = rng.uniform(1.0 - spread, 1.0 + spread, (rows, cols))
    tone = np.where(rng.random((rows, cols)) < dark, tone * 0.58, tone)[r, c]
    hue = rng.uniform(-hue, hue, (rows, cols))[r, c]
    fine, mid = spectral(TEX_RES, 0.5, 40, seed=seed + 1), noise(seed + 2)
    mortar = np.clip(np.maximum(line(y, rh, joint), line(xs, cw, joint)) * 2.2, 0, 1)
    base = level * tone * (1.0 + speckle * (fine - 0.5) + 0.14 * (mid - 0.5))
    face = np.dstack([base * (1 + hue), base * 0.98, base * (0.96 - hue)])
    col = face * (1 - mortar[..., None]) + grout * (0.92 + 0.2 * (fine[..., None] - 0.5)) * mortar[..., None]
    h = (1 - mortar) * (0.7 + 0.22 * fine)
    return ensure_min_peak(np.clip(col, 0, 1), 0.9), normal_from(h, 3.0), orm(0.80 + 0.12 * mortar - 0.1 * (fine - 0.5), 0.0, 1 - 0.3 * mortar)


def tex_boards(seed, count, vertical):
    """Horizontal lap siding (also planks and shingle courses), or vertical tongue-and-groove."""
    rng = np.random.default_rng(seed)
    y, x = grid()
    a, b = (x, y) if vertical else (y, x)
    w = TEX_RES / count
    tone = rng.uniform(0.94, 1.04, count)[np.minimum((a // w).astype(int), count - 1)]
    streak = up(np.tile(spectral(512, 1.0, 4, 90, seed=seed)[:, :1], (1, 512)), TEX_RES)
    grain = streak.T if vertical else streak
    mid = noise(seed + 1)
    gap = line(a, w, 5.0)
    v = 0.92 * tone + 0.06 * (grain - 0.5) + 0.05 * (mid - 0.5) - 0.26 * gap
    lap = (a % w) / w
    h = 0.5 * grain * 0.3 - 0.9 * gap + (0 if vertical else 0.7 * lap)
    return tinted(v), normal_from(h, 2.2), orm(0.62 + 0.16 * (mid - 0.5) + 0.15 * gap, 0.0, 1 - 0.35 * gap)


def tex_concrete(seed):
    y, x = grid()
    fine, mid = spectral(TEX_RES, 0.55, 60, seed=seed), noise(seed + 1, 1.6)
    seam = np.maximum(line(x, 1024, 4.0), line(y, 1024, 4.0))
    v = 0.88 + 0.12 * (fine - 0.5) + 0.11 * (mid - 0.5) - 0.20 * seam
    return tinted(v, (1.0, 0.992, 0.978)), normal_from(fine * 0.5 + mid * 0.4 - seam * 0.6, 2.2), orm(0.86 - 0.1 * (fine - 0.5), 0.0, 1 - 0.25 * seam)


def tex_metal(seed):
    mid = noise(seed, 1.3, 3, 40)
    streak = up(np.tile(spectral(512, 0.7, 8, seed=seed + 1)[:1], (512, 1)), TEX_RES)
    v = 0.92 + 0.06 * (streak - 0.5) + 0.08 * (mid - 0.5)
    return tinted(v, (1.0, 1.0, 1.0), 0.92), normal_from(streak * 0.5 + mid * 0.3, 1.1), orm(0.42 + 0.14 * (mid - 0.5), 0.35)


def tex_roof(seed):
    """Light membrane roofing: welded seams every metre, ponding stains and dirt."""
    y, x = grid()
    fine, mid, big = spectral(TEX_RES, 0.5, 70, seed=seed), noise(seed + 1), noise(seed + 2, 1.9, 1, 12)
    seam = np.maximum(line(x, TEX_RES / 6, 5.0), 0.5 * line(y, TEX_RES / 2, 4.0))
    v = 0.88 + 0.07 * (fine - 0.5) + 0.08 * (mid - 0.5) + 0.08 * (big - 0.5) - 0.14 * seam
    return tinted(v, (1.0, 0.995, 0.98)), normal_from(fine * 0.3 + seam * 0.8, 1.8), orm(0.74 + 0.16 * (big - 0.5), 0.0)


def tex_garden(seed):
    """Leaf and bark litter, neutral-bright so tint picks foliage, lawn or soil."""
    fine, leaf, mid = spectral(TEX_RES, 0.2, 90, 420, seed=seed), spectral(TEX_RES, 0.4, 40, 160, seed=seed + 1), noise(seed + 2)
    v = np.clip(0.72 + 0.9 * (leaf - 0.5) + 0.5 * (fine - 0.5) + 0.25 * (mid - 0.5), 0.28, 1.0)
    col = np.dstack([v * (0.92 + 0.3 * (mid - 0.5)), v, v * 0.84])
    return ensure_min_peak(np.clip(col, 0, 1), 0.92), normal_from(leaf * 1.2 + fine * 0.6, 3.2), orm(0.88 - 0.1 * (leaf - 0.5), 0.0, np.clip(0.55 + 0.9 * leaf, 0, 1))


class Canvas:
    """One atlas region addressed in 0..1 coordinates with y down, painting albedo and emission together."""

    def __init__(self, alb, em, r):
        n = TEX_RES
        ys, xs = slice(int((1 - r[3]) * n), int((1 - r[1]) * n)), slice(int(r[0] * n), int(r[2] * n))
        self.a, self.e = alb[ys, xs], em[ys, xs]
        self.h, self.w = self.a.shape[:2]

    def rect(self, x0, y0, x1, y1, c, e=0.0):
        s = np.s_[int(y0 * self.h):int(y1 * self.h), int(x0 * self.w):int(x1 * self.w)]
        rgb = np.array(c, dtype=float) / 255
        self.a[s] = rgb
        self.e[s] = rgb * e

    def text(self, body, x, y, w, h, c, e=0.0, font=FONT_BOLD):
        m = text_mask((self.h, self.w), body, x * self.w, y * self.h, w * self.w, h * self.h, font)[..., None]
        rgb = np.array(c, dtype=float) / 255
        self.a[:] = self.a * (1 - m) + rgb * m
        self.e[:] = self.e * (1 - m) + rgb * e * m

    def _mix(self, m, c, e):
        m, rgb = m[..., None], np.array(c, dtype=float) / 255
        self.a[:] = self.a * (1 - m) + rgb * m
        self.e[:] = self.e * (1 - m) + rgb * e * m

    def xy(self):
        y, x = np.mgrid[0:self.h, 0:self.w]
        return (x + 0.5) / self.w, (y + 0.5) / self.h

    def ellipse(self, cx, cy, rx, ry, c, e=0.0):
        x, y = self.xy()
        d = np.hypot((x - cx) / rx, (y - cy) / ry)
        self._mix(np.clip((1.0 - d) * min(rx * self.w, ry * self.h) + 0.5, 0, 1), c, e)

    def poly(self, pts, c, e=0.0):
        """Filled polygon in region coordinates (even-odd)."""
        x, y = self.xy()
        m = np.zeros(x.shape, bool)
        for (xa, ya), (xb, yb) in zip(pts, pts[1:] + pts[:1]):
            if ya != yb:
                m ^= ((ya > y) != (yb > y)) & (x < (xb - xa) * (y - ya) / (yb - ya) + xa)
        self._mix(m.astype(float), c, e)


def shelf_wall(c, rng, rows, x0, x1, y0, y1, cols, palette, e=0.4):
    """Shelving full of small goods."""
    c.rect(x0, y0, x1, y1, (104, 78, 56), e * 0.5)
    for j in range(rows):
        ya, yb = y0 + (y1 - y0) * (j + 0.12) / rows, y0 + (y1 - y0) * (j + 0.9) / rows
        c.rect(x0 + 0.004, ya, x1 - 0.004, yb, (62, 48, 38), e * 0.5)
        for i in range(cols):
            a, w = x0 + (x1 - x0) * (i + 0.08) / cols, (x1 - x0) * rng.uniform(0.6, 0.9) / cols
            h = rng.uniform(0.45, 0.95)
            c.rect(a, yb - (yb - ya) * h, a + w, yb, palette[rng.integers(len(palette))], e)


def tex_rockface(seed, rows=6, cols=3):
    """Rock-faced concrete block: pillowed, chiselled units with narrow struck joints."""
    rng = np.random.default_rng(seed)
    y, x = grid()
    rh, cw = TEX_RES / rows, TEX_RES / cols
    r = np.minimum((y // rh).astype(int), rows - 1)
    xs = (x + (r % 2) * cw / 2) % TEX_RES
    c = np.minimum((xs // cw).astype(int), cols - 1)
    px, py = np.abs((xs % cw) / cw * 2 - 1), np.abs((y % rh) / rh * 2 - 1)
    pillow = (1 - px ** 6) * (1 - py ** 4)
    lump, chip, fine = spectral(TEX_RES, 1.35, 9, 60, seed=seed), spectral(TEX_RES, 0.9, 30, 160, seed=seed + 1), spectral(TEX_RES, 0.4, 120, seed=seed + 2)
    joint = np.clip(np.maximum(line(y, rh, 9.0), line(xs, cw, 9.0)) * 1.8, 0, 1)
    facet = np.round(lump * 9) / 9 * 0.45 + lump * 0.55       # broken planes instead of soft dunes
    h = pillow * (0.45 + 1.1 * facet + 0.25 * chip) * (1 - joint)
    light = np.clip((np.roll(h, 5, 0) - np.roll(h, -5, 0)) * -2.0, -0.22, 0.22)
    v = 0.84 * rng.uniform(0.95, 1.05, (rows, cols))[r, c] + 0.28 * (facet - 0.5) + light + 0.08 * (fine - 0.5) - 0.20 * joint
    return tinted(np.clip(v, 0.25, 1), (1.0, 1.0, 1.0)), normal_from(h, 9.0), orm(0.86 - 0.08 * (fine - 0.5), 0.0, np.clip(1 - 0.45 * joint - 0.3 * (0.5 - facet), 0, 1))


def tex_shingle(seed, rows=12, cols=14):
    """Coursed shingles of random width, usable painted on walls or dark on roofs."""
    rng = np.random.default_rng(seed)
    y, x = grid()
    rh = TEX_RES / rows
    r = np.minimum((y // rh).astype(int), rows - 1)
    tone, edge = np.ones_like(y), np.zeros_like(y)
    for j in range(rows):
        cuts = np.sort((np.arange(cols) + rng.uniform(-0.28, 0.28, cols)) * TEX_RES / cols % TEX_RES)
        xx, s = np.arange(TEX_RES), slice(int(j * rh), int((j + 1) * rh) if j < rows - 1 else TEX_RES)
        k = np.searchsorted(cuts, xx) % cols
        tone[s] = rng.uniform(0.90, 1.05, cols)[k]
        dist = np.min(np.abs((xx[:, None] - cuts[None] + TEX_RES / 2) % TEX_RES - TEX_RES / 2), 1)
        edge[s] = np.clip(1 - dist / 4.0, 0, 1)
    lap = (y % rh) / rh
    butt = np.clip(1 - (1 - lap) * rh / 9.0, 0, 1)             # shadow under each course
    grain, mid = up(np.tile(spectral(512, 0.9, 6, 120, seed=seed + 1)[:1], (512, 1)), TEX_RES), noise(seed + 2)
    v = 0.92 * tone + 0.07 * (grain - 0.5) + 0.07 * (mid - 0.5) - 0.34 * butt - 0.22 * edge
    return tinted(v), normal_from(lap * 1.3 - butt * 0.9 - edge * 0.8 + 0.2 * grain, 2.4), orm(0.78 + 0.1 * (mid - 0.5), 0.0, 1 - 0.4 * np.maximum(butt, edge))


def tex_asphalt(seed):
    """Aggregate, tar-filled cracks and oil stains."""
    fine, mid, big = spectral(TEX_RES, 0.15, 200, seed=seed), noise(seed + 1), noise(seed + 2, 1.9, 1, 10)
    wob = noise(seed + 3, 1.7, 1, 24)
    crack = np.clip(1 - np.abs(wob - 0.5) * 90, 0, 1) * (big > 0.46)
    v = 0.80 + 0.42 * (fine - 0.5) + 0.16 * (mid - 0.5) + 0.22 * (big - 0.5) - 0.42 * crack
    return tinted(np.clip(v, 0.2, 1), (1.0, 1.0, 1.0)), normal_from(fine * 0.9 - crack * 0.6, 2.6), orm(0.90 - 0.12 * (fine - 0.5), 0.0, 1 - 0.3 * crack)


def rooms(C, curtain=(206, 196, 178)):
    """Four apartment rooms: lamp-lit, blinds down, curtained, and dark."""
    for key, wall, e, blind in (("APT_A", (238, 210, 160), .58, 0), ("APT_B", (226, 224, 216), .05, .96), ("APT_C", (150, 150, 150), .10, .40), ("APT_D", (62, 70, 80), .03, 0)):
        c = C(key)
        c.rect(0, 0, 1, 1, wall, e); c.rect(0, .8, 1, 1, tuple(np.array(wall) * .5), e * .5)
        c.rect(.56, .3, .78, .58, (108, 132, 140), e * .7); c.rect(.08, .62, .5, .86, (96, 88, 96), e * .6); c.ellipse(.88, .42, .05, .09, (255, 230, 180), min(1, e * 1.6))
        if key in ("APT_A", "APT_D"):
            for a, b in ((0, .14), (.86, 1)):
                for i in range(5):
                    p = a + (b - a) * i / 5
                    c.rect(p, 0, p + (b - a) / 5, 1, tuple(np.array(curtain) * (.9 if i % 2 else .72) * (1 if e > .1 else .55)), e * .4)
        for i in range(int(blind * 26)):
            c.rect(0, i / 26, 1, (i + .82) / 26, (236, 236, 230), .07); c.rect(0, (i + .82) / 26, 1, (i + 1) / 26, (176, 176, 172), .03)


def sunset(c, e=0.12):
    """Slappy Cakes' orange field with its soft yellow glow."""
    x, y = c.xy()
    k = np.exp(-((x - .55) ** 2 * 5 + (y - .55) ** 2 * 7))[..., None]
    c.a[:] = np.array((222, 92, 34)) / 255 * (1 - k) + np.array((250, 186, 66)) / 255 * k
    c.e[:] = c.a * e


def tex_signage_be(tenant):
    """42nd-45th block: 4246's sign set, clinic, Tabor Bread, barber, apartment rooms and lit interiors."""
    n = TEX_RES
    alb, em = np.full((n, n, 3), 0.5), np.zeros((n, n, 3))
    C = lambda k: Canvas(alb, em, BE_ATLAS[k])
    rng = np.random.default_rng(4246)
    white, ink, chalk = (248, 246, 240), (30, 31, 34), (226, 232, 226)
    slappy = tenant == "slappy"
    violet = (74, 58, 128)

    def flower(c, cy, r):                                # Musashi's grape-blue crest in its diamond lattice
        for k in range(6):
            t = math.pi * k / 3
            c.ellipse(.5 + r * .62 * math.cos(t), cy + r * .62 * c.w / c.h * math.sin(t), r * .52, r * .52 * c.w / c.h, violet)
        c.ellipse(.5, cy, r * .5, r * .5 * c.w / c.h, violet)
        for k in range(7):
            t = math.pi * k / 3
            s = 0 if k == 6 else r * .6
            c.ellipse(.5 + s * math.cos(t), cy + s * c.w / c.h * math.sin(t), r * .13, r * .13 * c.w / c.h, (150, 140, 190))

    def lattice(c):
        c.rect(0, 0, 1, 1, white, .1)
        for a, b, p, q in ((0, .5, .5, 0), (.5, 0, 1, .5), (1, .5, .5, 1), (.5, 1, 0, .5)):
            c.poly([(a, b), (p, q), (p + .012, q + .016), (a + .012, b + .016)], violet)

    for key in ("SLAPPY", "SBLADE"):
        c = C(key)
        if slappy:
            if key == "SLAPPY":                           # sheet hung in a clear acrylic sleeve
                c.rect(0, 0, 1, 1, (206, 212, 214), .05)
                s = Canvas(alb, em, (0.01, 0.825, 0.19, 0.968)); sunset(s)
                s.text("Slappy Cakes", .5, .5, .56, .22, white, .3, FONT_SCRIPT)
            else:
                sunset(c); c.text("Slappy Cakes", .5, .5, .60, .24, white, .3, FONT_SCRIPT)
        else:
            lattice(c); flower(c, .46, .23 if key == "SLAPPY" else .17)
            c.text("MUSASHI'S", .5, .90, .62, .085, ink)
    c = C("SFRAME")
    c.rect(0, 0, 1, 1, (222, 104, 34))
    if slappy:
        s = Canvas(alb, em, (0.41, 0.89, 0.55, 0.99)); sunset(s, .04)
        s.text("Slappy Cakes", .508, .53, .80, .46, (150, 52, 26), 0, FONT_SCRIPT); s.text("Slappy Cakes", .5, .50, .80, .46, white, .05, FONT_SCRIPT)
    else:
        c.rect(.03, .03, .97, .42, white); c.text("MUSASHI'S", .5, .22, .8, .1, violet)
    c.rect(.03, .44, .97, .91, (28, 32, 42))
    c.text("Welcome!", .5, .60, .80, .15, (150, 226, 216), .05, FONT_ROUND); c.text("Welcome!", .5, .60, .76, .115, (28, 32, 42), 0, FONT_ROUND)
    for px, py in ((.14, .50), (.86, .50), (.14, .84), (.5, .86), (.86, .76)):         # chalk eggs and stacks
        c.ellipse(px, py, .07, .035, chalk); c.ellipse(px, py, .06, .028, (28, 32, 42)); c.ellipse(px, py, .022, .013, (150, 232, 130))
    for k in range(4):
        c.ellipse(.32, .765 + k * .016, .08, .007, (240, 224, 150)); c.ellipse(.68, .83 + k * .016, .08, .007, (238, 160, 150))
    c = C("VET")
    c.rect(0, 0, 1, 1, (196, 200, 192), .05); c.ellipse(.62, .36, .24, .27, (132, 176, 72)); c.ellipse(.62, .42, .10, .10, white)
    for px, py in ((.50, .30), (.58, .22), (.66, .22), (.74, .30)):
        c.ellipse(px, py, .04, .055, white)
    c.text("mt. tabor", .42, .72, .52, .10, (70, 84, 66)); c.text("veterinary care", .47, .84, .74, .11, (70, 84, 66))
    c = C("VBLADE"); c.rect(0, 0, 1, 1, (104, 150, 62), .1); c.rect(.03, .04, .97, .96, (226, 232, 214), .1); c.ellipse(.5, .34, .15, .24, (118, 166, 66))
    c.text("mt. tabor", .5, .68, .5, .12, (62, 84, 50)); c.text("veterinary care", .5, .84, .76, .13, (62, 84, 50))
    c = C("N4246"); c.rect(0, 0, 1, 1, (40, 46, 48)); c.text("4246", .5, .5, .88, .74, (206, 214, 66), .25)
    c = C("N4262"); c.rect(0, 0, 1, 1, (26, 26, 29)); c.text("4262", .5, .5, .8, .74, (222, 222, 218), .3)
    c = C("TAFRAME"); c.rect(0, 0, 1, 1, (128, 90, 58)); c.rect(.06, .04, .94, .96, (30, 34, 34)); c.text("Tabor Bread", .5, .14, .78, .12, (238, 206, 128), .1, FONT_SCRIPT)
    for k, t in enumerate(("WARM LOAVES", "CROISSANTS", "BAGELS", "COFFEE")):
        c.text(t, .5, .34 + k * .11, .07 * len(t) * .9, .05, chalk, .05)
    c.ellipse(.5, .84, .22, .07, (206, 146, 84)); c.ellipse(.5, .835, .18, .045, (232, 182, 118))
    c = C("FLOUR"); c.rect(0, 0, 1, 1, (236, 234, 228), .1); c.ellipse(.5, .42, .30, .26, (52, 44, 86)); c.ellipse(.5, .42, .25, .21, (236, 234, 228)); c.text("CAMAS", .5, .40, .36, .09, (52, 44, 86)); c.text("COUNTRY", .5, .52, .36, .05, (52, 44, 86))
    c.rect(.12, .74, .88, .88, (222, 196, 160)); c.text("ORGANIC FLOUR", .5, .81, .64, .06, (60, 48, 40))
    c = C("DOOROVAL"); c.rect(0, 0, 1, 1, (38, 36, 34), .03); c.ellipse(.5, .42, .30, .20, (232, 202, 74), .15); c.ellipse(.5, .42, .26, .17, (246, 226, 128), .15)
    c.poly([(.5, .28), (.55, .44), (.5, .56), (.45, .44)], (120, 76, 32)); c.text("OPEN", .5, .68, .34, .045, white, .3)
    c.rect(.12, .74, .88, .75, (110, 104, 96)); c.rect(.2, .80, .8, .95, (70, 60, 52), .06)

    c = C("TMENU"); c.rect(0, 0, 1, 1, (24, 25, 27), .02); c.text("BAGEL W/ SPREAD", .25, .10, .34, .07, white, .25); c.text("SANDWICHES", .75, .10, .28, .07, white, .25)
    left = ("CHILI ANCHOVY SHMEAR 8", "HERBY CREAM CHEESE 6.75", "PLAIN CREAM CHEESE 6", "BUTTER 5", "VEGAN BUTTER 5", "ADD TOPPINGS .50-2")
    right = ("BELMONT BREAKFAST SAUSAGE", "MOMS CHICKEN 16", "LOXSMITH 16", "GRAB & GO", "CAPICOLA HAM 12", "VEGGIE 14")
    for col, x0 in ((left, .25), (right, .75)):
        for k, t in enumerate(col):
            c.text(t, x0, .25 + k * .125, min(.43, .018 * len(t)), .055, chalk, .22)
    c = C("BARBER"); c.rect(0, 0, 1, 1, (226, 224, 216), .25); c.text("Belmont", .5, .32, .62, .34, ink, 0, FONT_SCRIPT); c.text("BARBERSHOP", .5, .66, .74, .16, ink, 0, FONT_SERIF)
    c.rect(.1, .80, .9, .83, (150, 36, 40)); c.rect(.1, .86, .9, .89, (40, 60, 120))
    c = C("STRIPE"); x, y = c.xy()
    k = ((x * 2 + y * 3) % 1.0)[..., None]
    c.a[:] = np.where(k < .25, np.array((190, 30, 40)) / 255, np.where((k > .5) & (k < .75), np.array((34, 54, 140)) / 255, np.array(white) / 255)); c.e[:] = c.a * .25
    c = C("FERN"); c.rect(0, 0, 1, 1, (36, 40, 42), .03)
    for fx, h in ((.14, .62), (.34, .86), (.56, .70), (.78, .92), (.94, .56)):
        for k in range(18):
            v, s = 1 - h * k / 18, .11 * (1 - k / 20)
            for d in (-1, 1):
                c.poly([(fx, v), (fx + d * s, v - .05), (fx + d * s * .9, v - .025)], (178, 188, 186), .03)
        c.rect(fx - .006, 1 - h, fx + .006, 1, (178, 188, 186), .03)

    c = C("IN_SLAPPY")                                    # diner back wall: pass, griddle line, hood and menu boards
    c.rect(0, 0, 1, 1, (238, 190, 116), .42); c.rect(0, .60, 1, 1, (168, 84, 42), .28)
    for k in range(40):
        c.rect(k / 40, .60, k / 40 + .002, 1, (126, 58, 30), .15)
    c.rect(.30, .22, .86, .58, (64, 62, 60), .25); c.rect(.31, .24, .85, .56, (206, 202, 190), .5)
    c.rect(.33, .24, .83, .33, (164, 168, 170), .5); c.rect(.36, .44, .80, .50, (52, 52, 54), .3)
    for k in range(9):
        c.ellipse(.39 + k * .047, .435, .016, .012, (232, 176, 92), .6)
    for k in range(3):
        c.rect(.03, .10 + k * .16, .27, .24 + k * .16, (38, 34, 34), .1)
        for j in range(5):
            c.rect(.045, .12 + k * .16 + j * .023, .045 + rng.uniform(.09, .2), .13 + k * .16 + j * .023, (246, 226, 180), .45)
    c.rect(.34, .05, .82, .19, (226, 104, 40), .3); c.text("Slappy Cakes" if slappy else "MUSASHI'S", .58, .12, .36, .10, white, .7, FONT_SCRIPT if slappy else FONT_BLACK)
    c.rect(.28, .58, .90, .64, (222, 176, 120), .4)
    for k in range(12):                                   # squeeze bottles of batter along the pass
        c.rect(.31 + k * .045, .50, .325 + k * .045, .58, [(248, 228, 160), (150, 92, 54), (236, 198, 190)][k % 3], .45)
    c.rect(.92, .28, .99, .96, (96, 60, 38), .2)
    c = C("IN_VET"); c.rect(0, 0, 1, 1, (226, 234, 220), .45); c.rect(0, .72, 1, 1, (150, 176, 132), .3)
    c.rect(.08, .30, .24, .94, (176, 150, 112), .3); c.rect(.40, .16, .62, .40, (132, 176, 72), .4); c.ellipse(.51, .28, .04, .07, white, .5)
    shelf_wall(c, rng, 4, .70, .95, .22, .72, 12, [(108, 160, 90), (70, 130, 160), (236, 232, 220), (220, 150, 60)], .4)
    fir = [(206, 140, 84), (190, 122, 70), (214, 152, 94), (198, 130, 76)]
    for key in ("IN_BREAD1", "IN_BREAD2"):                # vertical fir boards, oven line behind a hatch, shelving
        c = C(key)
        for k in range(36):
            c.rect(k / 36, 0, (k + 1) / 36 - .0015, 1, fir[rng.integers(4)], .30)
        c.rect(0, .0, 1, .13, (150, 84, 44), .25)
        if key == "IN_BREAD1":
            for j in range(4):
                v = .24 + j * .13
                c.rect(.06, v, .52, v + .018, (226, 180, 120), .4)
                for k in range(9):
                    hh = rng.uniform(.045, .09)
                    c.rect(.075 + k * .049, v - hh, .11 + k * .049, v, [(236, 234, 228), (96, 100, 104), (140, 110, 84), (190, 200, 200)][rng.integers(4)], .35)
            c.rect(.60, .2, .74, .42, (236, 226, 200), .4); c.rect(.615, .225, .725, .395, (92, 118, 92), .35)
            c.rect(.06, .74, .94, .79, (216, 176, 120), .4); c.rect(.06, .79, .94, 1, (176, 84, 46), .3)
            for k in range(5):
                c.rect(.10 + k * .09, .64, .15 + k * .09, .74, (54, 56, 60), .25)
        else:
            c.rect(.12, .17, .88, .66, (232, 224, 204), .6); c.rect(.16, .26, .48, .66, (176, 180, 182), .5)
            for j in range(3):                            # deck oven doors with a glow
                c.rect(.18, .30 + j * .12, .46, .39 + j * .12, (74, 76, 80), .3); c.rect(.21, .325 + j * .12, .43, .365 + j * .12, (246, 158, 66), .8)
            shelf_wall(c, rng, 5, .54, .85, .22, .66, 10, [(168, 104, 56), (190, 126, 72), (140, 82, 44)], .5)
            c.rect(.06, .70, .94, .76, (216, 176, 120), .4)
    c = C("IN_LOBBY"); c.rect(0, 0, 1, 1, (222, 212, 192), .5); c.rect(0, .86, 1, 1, (110, 100, 90), .2); c.rect(.08, .25, .24, .86, (120, 118, 116), .35)
    for i in range(28):
        c.rect(.34 + (i % 7) * .045, .30 + (i // 7) * .1, .38 + (i % 7) * .045, .39 + (i // 7) * .1, (176, 178, 176), .35)
    c.rect(.74, .22, .94, .56, (82, 116, 110), .4); c.rect(.72, .70, .96, .86, (86, 74, 66), .3)
    for i in range(3):
        c.rect(.1 + i * .3, .04, .28 + i * .3, .07, (255, 246, 226), 1.0)
    c = C("IN_BARBER"); c.rect(0, 0, 1, 1, (206, 204, 196), .42); c.rect(0, .62, 1, 1, (58, 56, 58), .15); c.rect(0, .58, 1, .63, (120, 84, 56), .3)
    for i in range(3):                                    # mirrors over the back bar, one chair at each
        m = .18 + i * .32
        c.rect(m - .12, .18, m + .12, .54, (40, 36, 34), .2); c.rect(m - .105, .20, m + .105, .52, (176, 190, 196), .5)
        c.rect(m - .07, .50, m + .07, .74, (126, 32, 36), .25); c.rect(m - .09, .72, m + .09, .80, (126, 32, 36), .25); c.rect(m - .015, .80, m + .015, .93, (180, 182, 184), .3)
    rooms(C)
    C("LIGHT").rect(0, 0, 1, 1, (250, 248, 238), 1.0)
    C("WARM").rect(0, 0, 1, 1, (255, 214, 150), 1.0)
    C("GOLD").rect(0, 0, 1, 1, (246, 214, 140), .35)
    C("RUSTY").rect(0, 0, 1, 1, (206, 104, 56), .2)
    flat = np.dstack([np.full((n, n), .5), np.full((n, n), .5), np.ones((n, n))])
    return np.clip(alb, 0, 1), flat, orm(np.full((n, n), .46), 0.0), np.clip(em, 0, 1)


def tex_signage_bb():
    """29th-30th block: Bare Bones boards and logos, flags, Plaid Pantry graphics, rooms and lit interiors."""
    n = TEX_RES
    alb, em = np.full((n, n, 3), 0.5), np.zeros((n, n, 3))
    C = lambda k: Canvas(alb, em, BB_ATLAS[k])
    rng = np.random.default_rng(2900)
    white, ink = (246, 244, 238), (22, 22, 25)
    red, blue, yellow = (206, 34, 58), (34, 66, 158), (246, 196, 44)

    def logo(c, cx, cy, rx, ry, e):
        c.ellipse(cx, cy, rx, ry, white, e); c.ellipse(cx, cy, rx * .94, ry * .92, ink); c.ellipse(cx, cy, rx * .90, ry * .87, white, e); c.ellipse(cx, cy, rx * .87, ry * .83, ink)
        c.text("bare bones", cx, cy - ry * .42, rx * 1.12, ry * .30, white, e, FONT_ROUND); c.text("BAR", cx, cy + ry * .22, rx * 1.15, ry * .62, white, e, FONT_BLACK)

    c = C("BARBOARD"); c.rect(0, 0, 1, 1, ink); logo(c, .215, .40, .19, .36, .12)
    for k, t in enumerate(("Cocktails", "Late night food", "Happy Hour 4-7 daily", "Vegan & gluten free available")):
        w = (.22, .31, .42, .62)[k]
        c.text(t, .975 - w / 2, .13 + k * .235, w, .13, white, .12)
    c = C("BAROVAL"); c.rect(0, 0, 1, 1, ink); logo(c, .5, .5, .5, .5, .35)
    c = C("VINTAGE"); c.rect(0, 0, 1, 1, (196, 150, 158)); c.text("vintage furniture", .5, .24, .88, .24, (236, 224, 226), 0, FONT_ROUND)
    c.poly([(.14, .58), (.74, .58), (.74, .46), (.95, .68), (.74, .90), (.74, .78), (.14, .78)], (236, 224, 226))
    c.a *= (0.90 + 0.2 * np.resize(spectral(256, 1.1, 2, 60, seed=5), c.a.shape[:2]))[..., None]
    c = C("OPEN"); c.rect(0, 0, 1, 1, (20, 20, 26)); c.text("OPEN", .5, .5, .8, .66, (255, 70, 60), 1.0, FONT_ROUND)
    c = C("PRIDE")
    for k, col in enumerate(((228, 30, 40), (246, 140, 30), (250, 226, 50), (30, 140, 66), (40, 80, 170), (120, 46, 140))):
        c.rect(0, k / 6, 1, (k + 1) / 6, col)
    c = C("PROGRESS")
    for k, col in enumerate(((228, 30, 40), (246, 140, 30), (250, 226, 50), (30, 140, 66), (40, 80, 170), (120, 46, 140))):
        c.rect(0, k / 6, 1, (k + 1) / 6, col)
    for k, col in enumerate(((20, 20, 22), (110, 66, 36), (110, 196, 232), (244, 168, 190), (250, 250, 250))):
        s = .60 - k * .11
        c.poly([(0, .5 - s * 1.2), (s, .5), (0, .5 + s * 1.2)], col)
    c = C("PLAID")                                        # cream face, swallow-tail flag mark, italic red name
    c.rect(0, 0, 1, 1, (248, 246, 236), .45)
    c.poly([(.055, .14), (.185, .14), (.175, .40), (.175, .44), (.065, .44), (.065, .40)], red, .4)
    c.rect(.065, .40, .175, .66, yellow, .5); c.poly([(.065, .66), (.175, .66), (.19, .88), (.05, .88)], blue, .4)
    c.ellipse(.12, .13, .055, .07, (248, 246, 236), .45); c.ellipse(.12, .90, .055, .07, (248, 246, 236), .45)
    c.text("plaid pantry", .575, .40, .73, .56, red, .45, FONT_ITALIC); c.text("convenience stores", .56, .83, .46, .17, blue, .35, FONT_ITALIC)
    c = C("PIG"); c.rect(0, 0, 1, 1, ink); c.ellipse(.5, .5, .40, .40, white, .15); c.ellipse(.48, .48, .22, .15, ink); c.ellipse(.69, .44, .09, .09, ink); c.rect(.34, .55, .39, .72, ink); c.rect(.56, .55, .61, .72, ink)
    c.poly([(.66, .38), (.70, .28), (.74, .38)], ink); c.text("BARE BONES", .5, .80, .36, .05, ink)
    c = C("BBFRAME"); c.rect(0, 0, 1, 1, ink); c.text("BARE BONES", .5, .12, .82, .11, white); c.text("CAFE & BAR", .5, .25, .66, .08, white)
    for k, t in enumerate(("BREAKFAST ALL DAY", "SANDWICHES", "HAPPY HOUR 4-7", "PINBALL")):
        c.text(t, .5, .42 + k * .13, min(.84, .065 * len(t)), .065, [(250, 214, 110), (160, 226, 220), (246, 160, 170), white][k])
    c = C("PINBALL"); x, y = c.xy()
    c.a[:] = np.dstack([.55 + .4 * np.sin(x * 9 + y * 4), .18 + .3 * y, .5 + .4 * np.cos(x * 5 - y * 8)]).clip(0, 1); c.e[:] = c.a * .8
    c.ellipse(.5, .45, .30, .26, (250, 210, 90), .9); c.text("PINBALL", .5, .45, .48, .14, (160, 24, 40), .5, FONT_IMPACT); c.rect(.15, .80, .85, .93, (20, 20, 24)); c.text("00 284 500", .5, .865, .56, .08, (255, 120, 40), 1.0)
    c = C("SHELF")                                        # four shelves of packaged goods
    goods = [(214, 44, 48), (244, 194, 52), (48, 110, 190), (64, 150, 84), (236, 232, 222), (232, 124, 44), (132, 66, 150), (30, 34, 44)]
    for j in range(4):
        c.rect(0, j / 4, 1, (j + 1) / 4, (60, 56, 54), .08)
        p = 0.0
        while p < 1:
            w, h = rng.uniform(.022, .05), rng.uniform(.14, .235)
            col = goods[rng.integers(8)]
            c.rect(p, (j + 1) / 4 - h, min(1, p + w * .92), (j + 1) / 4, col, .30); c.rect(p + w * .15, (j + 1) / 4 - h * .7, min(1, p + w * .75), (j + 1) / 4 - h * .4, white, .3)
            p += w
    c = C("PPHEAD"); c.rect(0, 0, 1, 1, (214, 218, 216), .25)
    for t, a, b in (("GROCERIES", 2.35, 4.62), ("COFFEE", 4.70, 6.77), ("SNACKS", 6.85, 8.82), ("BEER  POP", 8.90, 10.68), ("ICE", 10.76, 11.52), ("ATM", 13.56, 14.16), ("DAIRY", 14.24, 15.75)):
        m, w = ((a + b) / 2 - 2.35) / 13.4, (b - a) / 13.4
        c.text(t, m, .58, w * (.84 if len(t) > 3 else .62), .66, blue, .25)
    c.rect(0, 0, 1, .13, blue, .1)
    c = C("PPWAVE"); x, y = c.xy()                        # window vinyl: river blue, yellow crest, red hills (1.6 m tall)
    hgt, crest = (1 - y) * 1.60, np.interp(2.35 + x * 13.4, *zip(*PP_WAVE))
    img = np.broadcast_to(np.array((30, 72, 160)) / 255, c.a.shape).copy()
    img[hgt < crest] = np.array(yellow) / 255
    img[hgt < crest - .095] = np.array(red) / 255
    c.a[:], c.e[:] = img, img * .22
    navy = (40, 44, 116)
    X, Y = lambda u: (u - 2.35) / 13.4, lambda v: 1 - v / 1.60
    bar = lambda u0, u1, v0, v1, col=navy: c.rect(X(u0), Y(v1), X(u1), Y(v0), col, .14)
    for u, h in ((2.45, .78), (2.62, .70), (2.84, .62), (11.35, .36), (11.46, .42), (15.1, .92), (15.35, 1.0)):      # firs
        bar(u - .01, u + .01, 0, h)
        for k in range(4):
            v = h * (.42 + .15 * k)
            c.poly([(X(u - .10 + .018 * k), Y(v)), (X(u), Y(v + h * .2)), (X(u + .10 - .018 * k), Y(v))], navy, .14)
    for u in (3.62, 3.86):                                # St Johns Bridge tower
        bar(u - .035, u + .035, 0, .52)
        c.poly([(X(u - .03), Y(.52)), (X(u), Y(.66)), (X(u + .03), Y(.52))], navy, .14)
    for v in (.26, .44):
        bar(3.60, 3.88, v, v + .06)
    for u, h, w in ((4.40, .46, .05), (9.55, .44, .10), (13.75, .62, .03), (14.5, .66, .07)):       # towers and lamp posts
        bar(u - w, u + w, 0, h * .7); bar(u - w * 1.5, u + w * 1.5, h * .7, h * .78); bar(u - w * .6, u + w * .6, h * .78, h)
    for u in (4.85, 5.55, 7.3, 8.2, 10.05, 12.95, 14.95):  # cyclists
        for s in (-.07, .07):
            c.ellipse(X(u + s), Y(.07), .055 / 13.4, .055 / 1.60, navy, .14); c.ellipse(X(u + s), Y(.07), .038 / 13.4, .038 / 1.60, red, .22)
        c.poly([(X(u - .05), Y(.10)), (X(u - .03), Y(.25)), (X(u + .03), Y(.25)), (X(u + .05), Y(.10))], navy, .14); c.ellipse(X(u + .02), Y(.30), .028 / 13.4, .028 / 1.60, navy, .14)
    for u in (5.75, 9.25, 9.95, 11.1):                    # sails on the river
        c.poly([(X(u - .05), Y(.60)), (X(u), Y(.69)), (X(u + .05), Y(.60))], white, .2)
    bar(11.6, 13.48, 0, .16, (30, 72, 160)); c.text("PLAID", X(12.05), Y(.27), .5 / 13.4, .13 / 1.60, (250, 214, 90), .3)

    c = C("IN_BAR")                                       # back bar: mirror, bottle shelves, taps, beer signs
    c.rect(0, 0, 1, 1, (128, 52, 38), .26); c.rect(.14, .10, .86, .66, (58, 36, 26), .22); c.rect(.16, .13, .84, .62, (206, 150, 86), .5)
    shelf_wall(c, rng, 3, .16, .84, .14, .62, 38, [(84, 130, 76), (200, 124, 46), (230, 214, 170), (150, 44, 40), (70, 100, 140), (236, 196, 110), (110, 60, 36)], .62)
    c.rect(0, .70, 1, 1, (86, 50, 34), .22)
    for k in range(10):
        c.rect(.02 + k * .098, .74, .105 + k * .098, .97, (106, 64, 42), .24)
    logo(c, .07, .26, .055, .10, .8); c.rect(.885, .16, .985, .30, (20, 20, 28)); c.text("COLD BEER", .935, .23, .08, .05, (90, 200, 255), 1.0, FONT_ROUND)
    c.rect(.885, .36, .985, .50, (20, 20, 28)); c.text("PBR", .935, .43, .06, .07, (255, 80, 70), 1.0, FONT_IMPACT)
    c = C("IN_CAFE"); c.rect(0, 0, 1, 1, (224, 190, 124), .40); c.rect(0, .66, 1, 1, (120, 76, 48), .25)
    c.rect(.30, .12, .74, .40, (36, 36, 38), .12); c.text("BREAKFAST ALL DAY", .52, .17, .32, .05, white, .5)
    for k in range(14):
        c.rect(.33 + (k % 2) * .2, .22 + (k // 2) * .024, .33 + (k % 2) * .2 + rng.uniform(.08, .16), .229 + (k // 2) * .024, white, .4)
    for px, py, w, h, col in ((.05, .16, .09, .2, (170, 60, 50)), (.17, .2, .08, .14, (60, 110, 130)), (.80, .14, .07, .2, (230, 170, 60)), (.89, .18, .08, .22, (80, 120, 80))):
        c.rect(px - .006, py - .01, px + w + .006, py + h + .01, (40, 30, 26), .2); c.rect(px, py, px + w, py + h, col, .4); c.ellipse(px + w / 2, py + h / 2, w * .3, h * .3, white, .35)
    c.rect(.26, .58, .80, .64, (206, 156, 100), .4); c.rect(.34, .46, .46, .58, (170, 174, 176), .4); c.rect(.60, .48, .72, .58, (210, 222, 224), .5)
    c = C("IN_MART"); c.rect(0, 0, 1, 1, (236, 238, 234), .5); c.rect(0, .02, 1, .14, blue, .3); c.text("COLD BEER    POP    DAIRY", .5, .08, .62, .07, white, .7)
    for k in range(8):                                    # reach-in cooler doors
        a = .01 + k * .1235
        c.rect(a, .18, a + .118, .94, (40, 44, 50), .2); c.rect(a + .006, .195, a + .112, .925, (226, 236, 242), .75)
        for j in range(5):
            for i in range(7):
                h = rng.uniform(.07, .115)
                c.rect(a + .009 + i * .0145, .33 + j * .145 - h, a + .021 + i * .0145, .33 + j * .145, goods[rng.integers(8)], .55)
            c.rect(a + .006, .33 + j * .145, a + .112, .338 + j * .145, (150, 156, 160), .4)
    c = C("IN_SHOP"); c.rect(0, 0, 1, 1, (196, 160, 116), .36); shelf_wall(c, rng, 3, .05, .55, .16, .80, 9, [(160, 90, 60), (90, 120, 110), (214, 190, 140), (120, 60, 50), (70, 70, 90)], .36)
    c.rect(.62, .5, .94, .86, (120, 60, 48), .3); c.ellipse(.78, .30, .09, .15, (230, 220, 190), .45)
    rooms(C)
    C("LIGHT").rect(0, 0, 1, 1, (248, 250, 246), 1.0)
    C("WARM").rect(0, 0, 1, 1, (255, 212, 146), 1.0)
    C("CREAMY").rect(0, 0, 1, 1, (244, 240, 226), .3)
    c = C("N2983"); c.rect(0, 0, 1, 1, (36, 42, 48)); c.text("2983", .5, .5, .84, .74, white, .2)
    c = C("ACCESS"); c.rect(0, 0, 1, 1, white, .1); c.rect(.05, .04, .95, .96, (28, 78, 170), .1)      # accessible-parking plate
    c.ellipse(.48, .62, .25, .25, white, .1); c.ellipse(.48, .62, .17, .17, (28, 78, 170), .1); c.ellipse(.42, .17, .08, .08, white, .1)
    c.poly([(.37, .26), (.47, .26), (.50, .52), (.68, .52), (.80, .78), (.72, .82), (.62, .60), (.41, .60)], white, .1)
    c = C("N2900"); c.rect(0, 0, 1, 1, (238, 236, 228), .1); c.text("2904", .5, .5, .8, .74, ink)
    flat = np.dstack([np.full((n, n), .5), np.full((n, n), .5), np.ones((n, n))])
    return np.clip(alb, 0, 1), flat, orm(np.full((n, n), .46), 0.0), np.clip(em, 0, 1)


def block_textures(px, tenant="slappy"):
    """Material suffix -> maker of (albedo, normal, ORM[, emission]). None means tinted glass."""
    common = {"Board": lambda s: tex_boards(s + 10, 18, False), "Shingle": lambda s: tex_shingle(s + 20), "Concrete": lambda s: tex_concrete(s + 30),
              "Metal": lambda s: tex_metal(s + 40), "Roof": lambda s: tex_roof(s + 50), "Garden": lambda s: tex_garden(s + 60)}
    if px == "BE":
        s, own = 4246, {"Block": lambda s: tex_rockface(s), "Brick": lambda s: tex_brick(s + 5, 34, 11, 0.03, 0.0, 4.0, 0.10, 0.95, 0.008, 0.80), "Signage": lambda s: tex_signage_be(tenant)}
    else:
        s, own = 2900, {"Block": lambda s: tex_brick(s + 5, 12, 6, 0.012, 0.0, 4.0, 0.06, 0.95, 0.003, 0.84), "Asphalt": lambda s: tex_asphalt(s + 70), "Signage": lambda s: tex_signage_bb()}
    return {**{k: (lambda f=f: f(s)) for k, f in {**common, **own}.items()}, "Glass": lambda: None}


# =============================================================================
# 11. BLENDER MATERIALS (SAVE, RELOAD, PACK), EXPORT AND GLB VERIFICATION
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
    assert burial >= BURIAL_DEPTH - 0.01, f"{path.name}: foundation burial {burial:.2f} m is too shallow!"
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
# 12. FOUR-ANGLE CYCLES INSPECTION SHEETS (--render <prefix>)
# =============================================================================


def add_terrain(extent, mat, margin=45.0, n=70):
    """Preview ground sampled from the runtime DEM, so buried foundations and steps read correctly."""
    x0, x1, z0, z1 = extent[0] - margin, extent[1] + margin, extent[2] - margin, extent[3] + margin
    P = [(x0 + (x1 - x0) * i / n, z0 + (z1 - z0) * j / n) for j in range(n + 1) for i in range(n + 1)]
    me = bpy.data.meshes.new("PreviewTerrain")
    me.from_pydata([tuple(g2b((x, dem(x, z) - 0.02, z))) for x, z in P], [],
                   [(j * (n + 1) + i, (j + 1) * (n + 1) + i, (j + 1) * (n + 1) + i + 1, j * (n + 1) + i + 1) for j in range(n) for i in range(n)])
    me.materials.append(mat)
    bpy.context.scene.collection.objects.link(bpy.data.objects.new("PreviewTerrain", me))


def views(key):
    """Four (name, camera, target, lens in mm, dusk) per hero."""
    a, b = dem(310.0, -655.0), dem(-1030.0, -645.0)
    if key == "belmont42":
        return [("slappy_cakes", (291.0, a + 2.0, -664.5), (299.5, a + 2.9, -650.0), 22.0, False),
                ("tabor_corner", (483.0, a + 3.4, -663.5), (468.5, a + 4.6, -648.0), 24.0, False),
                ("apartments_4262", (352.0, a + 5.0, -680.0), (326.0, a + 6.0, -648.0), 24.0, False),
                ("tabor_dusk", (466.5, a + 3.2, -662.0), (468.0, a + 4.4, -650.0), 21.0, True)]
    return [("bare_bones_corner", (-1079.0, b + 2.2, -650.5), (-1061.5, b + 5.2, -630.0), 23.0, False),
            ("plaid_pantry", (-993.5, b + 2.2, -649.5), (-997.0, b + 2.4, -667.0), 18.0, False),
            ("north_side_overview", (-1078.0, b + 19.0, -634.0), (-1036.0, b + 2.0, -668.0), 24.0, False),
            ("bare_bones_dusk", (-1060.5, b + 2.2, -650.0), (-1060.0, b + 3.6, -635.0), 19.0, True)]


def render_sheet(prefix, key, path, extent):
    """Re-import the exported GLB and render what actually ships: three daylight views and one at dusk."""
    out = Path(f"{prefix}_{key}.png")
    print(f"\n=== Rendering 4-angle sheet -> {out} ===")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.import_scene.gltf(filepath=str(path))
    sc = bpy.context.scene
    gmat = bpy.data.materials.new("PreviewGround")
    gmat.use_nodes = True
    bs = gmat.node_tree.nodes["Principled BSDF"]
    bs.inputs["Base Color"].default_value = (0.16, 0.16, 0.16, 1.0)
    bs.inputs["Roughness"].default_value = 0.95
    add_terrain(extent, gmat)

    world = bpy.data.worlds.new("PreviewSky")
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    sc.world = world
    suns = {}
    for name, rot in (("Key", (46, 0, 218)), ("Fill", (58, 0, 25))):      # the Belmont fronts face both ways
        sun = bpy.data.objects.new(name, bpy.data.lights.new(name, "SUN"))
        sun.data.angle = math.radians(3)
        sun.rotation_euler = tuple(math.radians(v) for v in rot)
        sc.collection.objects.link(sun)
        suns[name] = sun.data

    def set_sky(dusk):
        bg.inputs[0].default_value = (0.10, 0.13, 0.27, 1.0) if dusk else (0.50, 0.62, 0.80, 1.0)
        bg.inputs[1].default_value = 0.42 if dusk else 0.90
        suns["Key"].energy, suns["Key"].color = (0.12, (1.0, 0.56, 0.36)) if dusk else (2.6, (1.0, 0.94, 0.84))
        suns["Fill"].energy, suns["Fill"].color = (0.05, (0.5, 0.6, 1.0)) if dusk else (1.8, (1.0, 0.97, 0.92))
        sc.view_settings.exposure = 1.1 if dusk else 0.0

    cam = bpy.data.objects.new("SheetCam", bpy.data.cameras.new("SheetCam"))
    cam.data.clip_end = 1500.0
    sc.collection.objects.link(cam)
    sc.camera = cam
    sc.render.engine = "CYCLES"
    sc.cycles.samples = 64
    sc.cycles.use_denoising = False
    sc.render.resolution_x, sc.render.resolution_y = 1024, 768
    sc.render.image_settings.file_format = "PNG"
    sc.view_settings.view_transform = "AgX"

    tiles = []
    for name, eye, tgt, lens, dusk in views(key):
        set_sky(dusk)
        cam.data.lens = lens
        cam.location = g2b(eye)
        cam.rotation_euler = (g2b(tgt) - g2b(eye)).to_track_quat("-Z", "Y").to_euler()
        fp = Path(f"{prefix}_{key}_{name}.png")
        sc.render.filepath = str(fp)
        bpy.ops.render.render(write_still=True)
        im = bpy.data.images.load(str(fp))
        px = np.empty(len(im.pixels), dtype=np.float32)
        im.pixels.foreach_get(px)
        tiles.append(px.reshape(im.size[1], im.size[0], im.channels)[..., :3])
        bpy.data.images.remove(im)
        print(f"  [Render OK] {fp}")
    sheet = np.vstack([np.hstack(tiles[2:]), np.hstack(tiles[:2])])       # Blender rows run bottom-up
    write_png(out, sheet[::-1])
    print(f"  [Sheet OK] {out} ({sheet.shape[1]}x{sheet.shape[0]})")


# =============================================================================
# 13. DRY RUN AND MAIN
# =============================================================================


def verify_shell_cuts(cuts, own):
    """Owned wall edges and roofs fall inside the cuts; no other surveyed building's do. Mirrors the loader, which drops
    a triangle when its XZ centroid is inside: wall triangles sit at 1/3 and 2/3 of an edge. Walls shared with a
    neighbour may stay, and are returned so the report can name them."""
    inside = lambda x, z: any(a <= x <= a + w and b <= z <= b + d for a, b, w, d in cuts)
    shared = []
    for feat in json.loads((ROOT / "data" / "buildings.geojson").read_text())["features"]:
        geom, bid = feat["geometry"], feat.get("properties", {}).get("BLDG_ID")
        for poly in [geom["coordinates"]] if geom["type"] == "Polygon" else geom["coordinates"]:
            ring = [ll_to_godot_xz(c[0], c[1]) for c in poly[0]]
            xs, zs = [p[0] for p in ring], [p[1] for p in ring]
            if bid not in own and not any(min(xs) < a + w and max(xs) > a and min(zs) < b + d and max(zs) > b for a, b, w, d in cuts):
                continue
            edges = [(p, q) for p, q in zip(ring, ring[1:]) if math.hypot(p[0] - q[0], p[1] - q[1]) > 0.05]
            walls = [[inside(p[0] + (q[0] - p[0]) * k / 3, p[1] + (q[1] - p[1]) * k / 3) for k in (1, 2)] for p, q in edges]
            roof = []
            for i in range(1, 60):                        # interior samples, even-odd rule
                for j in range(1, 60):
                    x, z = min(xs) + (max(xs) - min(xs)) * i / 60, min(zs) + (max(zs) - min(zs)) * j / 60
                    if sum((p[1] > z) != (q[1] > z) and x < p[0] + (q[0] - p[0]) * (z - p[1]) / (q[1] - p[1]) for p, q in zip(ring, ring[1:])) % 2:
                        roof.append(inside(x, z))
            if bid in own:
                assert sum(roof) >= 0.98 * len(roof), f"shell_cuts leave roof of {bid} standing"
                left = [e for e, w in zip(edges, walls) if not all(w)]
                assert sum(math.hypot(p[0] - q[0], p[1] - q[1]) for p, q in left) < 19.5, f"shell_cuts leave walls of {bid} standing"
                shared += [(bid, tuple(round(v, 2) for v in (*p, *q))) for p, q in left]
            else:
                assert not any(map(any, walls)), f"shell_cuts remove a wall of neighbour {bid}"
                assert sum(roof) <= 0.01 * len(roof), f"shell_cuts reach into neighbour {bid}"
    return ", ".join(f"Rect2({', '.join(str(v) for v in c)})" for c in cuts), shared


def verify_dry_run(title, B, extent, min_dem, marker_root, road, curb=None):
    st = B.stats()
    lo, hi = st["lo"], st["hi"]
    burial = min_dem - lo[1]
    kinds = {}
    for m in B.markers:
        k = m[0].split("_")[0]
        kinds[k] = kinds.get(k, 0) + 1
    print(f"\n=== DRY RUN: {title} ===")
    print(f"  Triangles : {st['tris']:,}  (budget {TRI_RANGE[0]:,}..{TRI_RANGE[1]:,})")
    print(f"  Materials : {len(st['by_mat'])}  {st['by_mat']}")
    print(f"  Bounds X  : {lo[0]:.2f}..{hi[0]:.2f}  (surveyed {extent[0]:.2f}..{extent[1]:.2f})")
    print(f"  Bounds Y  : {lo[1]:.2f}..{hi[1]:.2f}  (min dem {min_dem:.2f}, buried {burial:.2f} m)")
    print(f"  Bounds Z  : {lo[2]:.2f}..{hi[2]:.2f}  (surveyed {extent[2]:.2f}..{extent[3]:.2f})")
    print(f"  Markers   : {marker_root} {len(B.markers)}  {kinds}")
    print(f"  Faces     : {st['dropped_deg']} degenerate, {st['dropped_dup']} duplicate")
    assert TRI_RANGE[0] <= st["tris"] <= TRI_RANGE[1], f"{title}: {st['tris']} triangles outside {TRI_RANGE}"
    assert lo[0] <= extent[0] + 0.5 and hi[0] >= extent[1] - 0.5, f"{title}: X footprint not covered"
    assert lo[2] <= extent[2] + 0.5 and hi[2] >= extent[3] - 0.5, f"{title}: Z footprint not covered"
    assert burial >= BURIAL_DEPTH - 0.01, f"{title}: foundations only {burial:.2f} m deep"
    assert kinds.get("BOX", 0) >= 3 and kinds.get("FLOOR", 0) >= 3, f"{title}: too few BOX_* or FLOOR_* markers"
    assert len({m[0] for m in B.markers}) == len(B.markers), f"{title}: duplicate marker names"
    assert st["dropped_deg"] == 0 and st["dropped_dup"] == 0, f"{title}: {st['dropped_deg']} degenerate, {st['dropped_dup']} duplicate faces"
    for (obj, mat), b in B.buckets.items():
        for x, y, z in b.v:
            assert road[0] <= x <= road[1] and road[2] <= z <= road[3], f"{title}: {obj}/{mat} leaves the kerb line at ({x:.2f}, {z:.2f})"
            assert not (curb and curb[0] < z < curb[1]), f"{title}: {obj}/{mat} stands in SE Belmont St at ({x:.2f}, {z:.2f})"
            assert not any(a <= x <= c for _, a, c in KEEP_OUT), f"{title}: {obj}/{mat} enters a neighbour hero at x = {x:.2f}"


HEROES = {
    "belmont42": ("SE Belmont 42nd-45th (4246, 4262, 4438)", build_east, "Belmont4244_Markers", OUT_EAST, CUTS_EAST, OBBS_EAST, (ID_SLAPPY, ID_APTS, ID_TABOR), ROAD_EAST, None),
    "barebones": ("SE Belmont 29th-30th (2900, 2903, 2955, 2983)", build_west, "BelmontBareBones_Markers", OUT_WEST, CUTS_WEST, OBBS_WEST, (ID_BONES, ID_DUPLEX, ID_PLAID), ROAD_WEST, CURB_WEST),
}


def main():
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    opt = lambda flag, default=None: args[args.index(flag) + 1] if flag in args and args.index(flag) + 1 < len(args) else default
    only, prefix, tenant = opt("--only"), opt("--render"), opt("--tenant", "slappy")
    if only is not None and only not in HEROES or "--only" in args and only is None:
        sys.exit(f"ERROR: --only takes {' or '.join(HEROES)}")
    if tenant not in ("slappy", "musashis"):
        sys.exit("ERROR: --tenant takes slappy or musashis")
    built = []
    for key in [only] if only else list(HEROES):
        title, build, root, out, cuts, obbs, ids, road, curb = HEROES[key]
        B, extent, min_dem = build(load_surveyed_footprints(ids))
        verify_dry_run(title, B, extent, min_dem, root, road, curb)
        rects, shared = verify_shell_cuts(cuts, set(ids))
        print(f"  shell_cuts: [{rects}]")
        print(f"  old_obbs  : [{', '.join(f'Vector2({x}, {z})' for x, z in obbs)}]")
        for bid, e in shared:
            print(f"  shared wall left standing inside the neighbour: {bid} {e}")
        built.append((key, title, B, extent, min_dem, root, out))
    if "--dry-run" in args:
        print(f"\nDRY RUN PASSED: {len(built)} hero(es) verified.")
        return
    if bpy is None or np is None:
        sys.exit("ERROR: run inside Blender 5.3 to export the GLBs, or pass --dry-run.")

    tmp_dir = Path(tempfile.mkdtemp(prefix="v16_belmont_ew_", dir="/tmp"))
    try:
        for key, title, B, extent, min_dem, root, out in built:
            print(f"\n=== Building {title} ===")
            bpy.ops.wm.read_factory_settings(use_empty=True)
            mats = {f"{B.px}_{k}": build_pbr_material(tmp_dir, f"{B.px}_{k}", make(), "belmont", emit_strength=1.7)
                    for k, make in block_textures(B.px, tenant).items()}
            export_hero_glb(tmp_dir, B, mats, root, out, {B.Glass}, extent, min_dem, TRI_RANGE)
            if prefix:
                render_sheet(prefix, key, out, extent)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
