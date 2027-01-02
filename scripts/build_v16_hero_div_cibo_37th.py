#!/usr/bin/env python3
"""
V16 HERO LANDMARKS: CIBO / TOMORROW THEATER + 37TH & DIVISION BLOCK, SE DIVISION ST (Blender 5.3 + NumPy)
=========================================================================================================
Builds two 1:1 Godot world-space hero GLBs from surveyed footprints (data/buildings.geojson) and the
runtime DEM (godot_sim/data/sim_runtime.json):

  1. godot_sim/assets_v4/v16_hero_div_cibo_block.glb    (markers: DivCibo_Markers)
       1S1E01DC-10000-B1  Cibo, Todo Tacos, City Pets      3519-3539 SE Division (north side, 1926)
       1S1E12AB-4300-B1   Tomorrow Theater, The End, Dream Deli  3530-3542 SE Division (south side, 1926)
  2. godot_sim/assets_v4/v16_hero_div_37th_plaza.glb    (markers: Div37Plaza_Markers)
       1S1E01DD-17200-B2  four-storey apartments over Collage and Pinolo Gelato   3701-3707 (2013)
       1S1E01DD-17200-B1  Harlow                            3715 SE Division (1925)
       1S1E01DD-17100-B1  garden shed behind Harlow
       1S1E01DD-17000-B1/-B2  Field Trip shop and the two-storey house behind it   3725 SE Division

Run:
  python3 scripts/build_v16_hero_div_cibo_37th.py --dry-run      (no Blender or NumPy needed)
  Blender --background --python-exit-code 1 --python scripts/build_v16_hero_div_cibo_37th.py
  ... add `-- --render <out_dir>` for the 6-panel Cycles sheet (3 views per hero, one of each at dusk).

Evidence used
  * Wikimedia Commons street photos by Another Believer, Dec 2014 to Oct 2026 (all geotagged to these blocks):
    "Portland, Oregon, US - August 2025 - 043", "Southeast Portland, Oregon - March 2022 - 22",
    "Nov 2020, Portland, Oregon 18/24/25", "Portland, Oregon, U.S., December 2024 - 36..41",
    "SE Portland, March 2025 - 09/10/17/19/53..60", "Portland, Oregon, October 2026 - 222/223/237".
  * City of Portland Summer 2024 orthophoto (roof outlines, rooftop plant, skylights, courtyard shade sail).
  * Bay positions were solved from the photos with the surveyed wall lengths and the 2007 lidar heights.
  * Portland Monthly: Xico's (now Harlow's) 20-seat back patio with "lights strung across it" (2016), and
    Field Trip's two storeys "and a patio full of furniture" (2018).

Where the evidence and the work order differ (photos win)
  * The "two-storey brick commercial block" opposite Cibo is the former Oregon Theatre, now the Tomorrow Theater:
    white-painted brick, arched portal, blue pilasters, The End bar and Dream Deli beside it.
  * Cibo's building is grey-green stucco with a clay barrel-tile parapet, not brick.
  * 1S1E01DD-17200-B1 is recorded as one storey, but is two storeys with bay windows (Harlow, sky-blue shopfront).
  * No photo or aerial shows a food cart inside the 37th block. The courtyard gets its photographed shade sail plus
    picnic benches and string lights; the real Farmhouse Food Carts are north of Cibo and appear here as signs only.
  * Modelled from context, not seen: the apartments' 37th Ave, north and east elevations, rear walls of every
    building, the theater's 35th Pl side, Field Trip's front detail and rear house, and all interior layouts
    except Pinolo's.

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
OUT_CIBO = ROOT / "godot_sim" / "assets_v4" / "v16_hero_div_cibo_block.glb"
OUT_PLAZA = ROOT / "godot_sim" / "assets_v4" / "v16_hero_div_37th_plaza.glb"
ID_CIBO, ID_THEATER = "1S1E01DC-10000-B1", "1S1E12AB-4300-B1"
ID_APTS, ID_HARLOW, ID_SHED = "1S1E01DD-17200-B2", "1S1E01DD-17200-B1", "1S1E01DD-17100-B1"
ID_TRIP, ID_HOUSE = "1S1E01DD-17000-B1", "1S1E01DD-17000-B2"

_FD = "/System/Library/Fonts/Supplemental/"
FONT_BOLD, FONT_BLACK, FONT_ROUND = _FD + "Arial Bold.ttf", _FD + "Arial Black.ttf", _FD + "Arial Rounded Bold.ttf"
FONT_SERIF, FONT_SCRIPT, FONT_IMPACT = _FD + "Times New Roman.ttf", _FD + "Brush Script.ttf", _FD + "Impact.ttf"

MIN_PNG_PEAK = 200
TEX_RES = 2048
WALK_LIFT = 0.12      # paving lift over raw DEM
BURIAL_DEPTH = 1.20   # foundations below min(dem) of the footprints
TRI_RANGE = (11000, 14500)
# Old-shell cut rects, Rect2(x, z, width, depth). One box per hero would also delete neighbours (6100/6200 beside the
# theater, 17400/17500 on SE Caruthers St), so each hero gets a list; verify_shell_cuts() proves both directions.
CUTS_CIBO = [(-454.0, 608.8, 32.4, 31.7), (-431.1, 657.4, 36.7, 24.4)]
CUTS_PLAZA = [(-255.2, 576.5, 23.8, 64.1), (-232.0, 609.3, 26.4, 31.3)]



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
SLATE = srgb(66, 74, 86)             # painted storefront frames on the theater block
ALU = srgb(178, 182, 184)
MEMBRANE = srgb(232, 234, 232)
PAVING = srgb(186, 182, 174)
GLASS = (0.62, 0.72, 0.76, 0.28)
LEAF = srgb(74, 112, 56)
YEW = srgb(50, 82, 44)
CEDAR = srgb(158, 112, 72)
TERRACOTTA = srgb(196, 112, 78)

TEX_SCALE = {"Brick": 1 / 2.6, "Board": 1 / 2.4, "Wood": 1 / 2.4, "Plaster": 1 / 2.4, "Block": 1 / 2.4,
             "Concrete": 1 / 3.0, "Metal": 1 / 1.5, "Roof": 1 / 9.0, "Garden": 1 / 2.0}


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

    def cypress(self, x, y, z, r, h, col=YEW):
        self.shrub(x, y, z, r, h, col, 6, ((0.0, 0.8), (0.3, 1.0), (0.7, 0.72)))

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


def awning(B, w, u0, u1, v_top, v_bot, out, col, under, drop=0.20, pitch=0.30):
    """Retractable fabric awning: sloped cloth, dark underside, scalloped valance, front bar and folding arms."""
    L = [w.p(u0, v_bot, out), w.p(u1, v_bot, out), w.p(u1, v_top, 0.06), w.p(u0, v_top, 0.06)]
    nrm = vadd(w.n, UP)
    B.face_to(B.Plaster, L, nrm, col)
    B.face_to(B.Plaster, [vsub(p, (0, 0.02, 0)) for p in L], vscl(nrm, -1.0), under)
    n = max(2, round((u1 - u0) / pitch))
    du = (u1 - u0) / n
    for i in range(n):
        a = u0 + i * du
        ring = [(a, v_bot + 0.03), (a, v_bot - drop * 0.6), (a + du / 2, v_bot - drop), (a + du, v_bot - drop * 0.6), (a + du, v_bot + 0.03)]
        B.face_to(B.Plaster, [w.p(u, v, out + 0.01) for u, v in ring], w.n, col)
        B.face_to(B.Plaster, [w.p(u, v, out) for u, v in ring], vscl(w.n, -1.0), under)
    B.bar(w.p(u0, v_bot, out - 0.02), w.p(u1, v_bot, out - 0.02), 0.035, CHARCOAL)
    B.bar(w.p(u0, v_top + 0.03, 0.09), w.p(u1, v_top + 0.03, 0.09), 0.06, CHARCOAL, 6)
    for u in (u0 + 0.35, u1 - 0.35):
        B.bar(w.p(u, v_top - 0.25, 0.04), w.p(u, v_bot - 0.01, out - 0.05), 0.022, CHARCOAL, 4)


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


def lights_string(B, a, b, n, sag=0.35, r=0.045):
    """Festoon cable with warm bulbs between two points."""
    P = [vsub(vadd(a, vscl(vsub(b, a), i / n)), (0, sag * 4 * (i / n) * (1 - i / n), 0)) for i in range(n + 1)]
    for p, q in zip(P, P[1:]):
        B.cyl(B.Metal, p, q, 0.009, 0.009, 3, INK, cap_top=False)
    for p in P[1:-1]:
        B.sphere(B.Signage, vsub(p, (0, 0.07, 0)), r, 5, 2, WHITE, B.sub("WARM"))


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


def curtains(B, w, a, b, v0, v1, d, col, pitch=0.20):
    """Hanging cloth with soft folds."""
    n = max(2, round((b - a) / pitch))
    row = lambda v, k: [w.p(a + (b - a) * i / n, v, d + k * (0.05 if i % 2 else -0.05)) for i in range(n + 1)]
    B.strip(B.Plaster, [row(v0, 1.2), row(v1, 0.7)], col)


# =============================================================================
# 4. HERO 1A: CIBO, TODO TACOS AND CITY PETS (3519-3539 SE DIVISION ST)
# =============================================================================

STUCCO = srgb(128, 130, 116)
STUCCO_BASE = srgb(176, 172, 136)     # sun-bleached paint under the windows
TILES = [srgb(198, 92, 58), srgb(184, 80, 50), srgb(208, 106, 68), srgb(170, 72, 48), srgb(192, 98, 70)]
RUST = srgb(150, 78, 46)
PLANK = srgb(150, 110, 78)

CB_ATLAS = {
    "OVAL": (0.01, 0.80, 0.27, 0.99), "TOMORROW": (0.29, 0.93, 0.83, 0.99), "N3530": (0.85, 0.93, 0.99, 0.99),
    "GLASSOVAL": (0.29, 0.80, 0.43, 0.91), "RUST": (0.45, 0.80, 0.59, 0.91), "PETS": (0.61, 0.84, 0.79, 0.91), "TODO": (0.81, 0.80, 0.99, 0.91),
    "CARTS": (0.01, 0.60, 0.33, 0.78), "BANNER": (0.35, 0.60, 0.61, 0.78), "POSTER": (0.63, 0.60, 0.74, 0.78), "GRAD": (0.76, 0.60, 0.99, 0.78),
    "IN_CIBO": (0.01, 0.38, 0.33, 0.58), "IN_TACO": (0.34, 0.38, 0.66, 0.58), "IN_PETS": (0.67, 0.38, 0.99, 0.58),
    "IN_BAR": (0.01, 0.16, 0.33, 0.36), "IN_DELI": (0.34, 0.16, 0.66, 0.36), "IN_LOBBY": (0.67, 0.16, 0.99, 0.36),
    "WOODPILE": (0.01, 0.02, 0.13, 0.14), "AFRAME": (0.15, 0.02, 0.24, 0.14), "THEEND": (0.26, 0.04, 0.42, 0.14),
    "DELI": (0.44, 0.02, 0.56, 0.14), "MENU": (0.58, 0.02, 0.66, 0.14), "OPEN": (0.68, 0.04, 0.76, 0.10),
    "LIGHT": (0.78, 0.02, 0.83, 0.08), "WARM": (0.85, 0.02, 0.90, 0.08), "YELLOW": (0.92, 0.02, 0.97, 0.08),
}


def tile_band(B, w, u0, u1, v0, v1, d0, d1, pitch=0.245, courses=2):
    """Clay barrel-tile parapet skirt: real half-round covers in overlapping courses over a dark pan."""
    B.face_to(B.Plaster, [w.p(u0, v0, d0), w.p(u1, v0, d0), w.p(u1, v1, d1), w.p(u0, v1, d1)], vadd(w.n, UP), srgb(120, 52, 36))
    B.face_to(B.Plaster, [w.p(u0, v0, 0.0), w.p(u1, v0, 0.0), w.p(u1, v0, d0), w.p(u0, v0, d0)], DOWN, mul(STUCCO, 0.6))
    L = math.hypot(v1 - v0, d1 - d0)
    nv, nd = (d0 - d1) / L, (v1 - v0) / L
    n = round((u1 - u0) / pitch)
    du = (u1 - u0) / n
    for i in range(n):
        uc = u0 + (i + 0.5) * du
        for k in range(courses):
            col, rows = B.rng.choice(TILES), []
            for t, r, lift in ((k / courses, 0.108, 0.030), ((k + 1) / courses + 0.02, 0.092, 0.004)):
                v, d = v0 + (v1 - v0) * t, d0 + (d1 - d0) * t
                arc = [(-r * math.cos(a), r * math.sin(a) * 0.85 + lift) for a in (0.0, math.pi / 3, 2 * math.pi / 3, math.pi)]
                rows.append([w.p(uc + s, v + nv * h, d + nd * h) for s, h in arc])
            B.strip(B.Plaster, rows, col)
            if k == 0:
                B.face_to(B.Plaster, rows[0], w.n, mul(col, 0.35))


def mosaic(B, w, u0, u1, v, step=0.34):
    """Row of black mosaic squares between two white diamonds."""
    diamond(B, w, u0, v); diamond(B, w, u1, v)
    n = max(1, round((u1 - u0 - 0.5) / step))
    for i in range(n):
        u = u0 + 0.25 + (u1 - u0 - 0.5) * (i + 0.5) / n
        w.q(B.Metal, u - 0.055, u + 0.055, v - 0.055, v + 0.055, 0.008, INK)


def mosaic_col(B, w, u, v0, v1, step=0.34):
    diamond(B, w, u, v0); diamond(B, w, u, v1)
    n = max(1, round((v1 - v0 - 0.4) / step))
    for i in range(n):
        v = v0 + 0.2 + (v1 - v0 - 0.4) * (i + 0.5) / n
        w.q(B.Metal, u - 0.055, u + 0.055, v - 0.055, v + 0.055, 0.008, INK)


def diamond(B, w, u, v, r=0.115, col=WARM_WHITE, d=0.010):
    B.quad(B.Plaster, [w.p(u, v - r, d), w.p(u + r, v, d), w.p(u, v + r, d), w.p(u - r, v, d)], col)


def gooseneck(B, w, u, v, col=GALV):
    a, b, c = w.p(u, v, 0.02), w.p(u, v + 0.22, 0.28), w.p(u, v + 0.06, 0.50)
    B.bar(a, b, 0.016, col, 4); B.bar(b, c, 0.016, col, 4)
    B.cyl(B.Metal, vsub(c, (0, 0.16, 0)), c, 0.15, 0.04, 8, col)
    B.sphere(B.Signage, vsub(c, (0, 0.15, 0)), 0.055, 5, 2, WHITE, B.sub("WARM"))


def plank_table(B, w, u, d, L=1.25):
    """Live-edge plank table on two square steel posts, standing along the sidewalk."""
    q = w.p(u, 0, d)
    y, yaw = walk(q[0], q[2]), wall_yaw(w)
    for s in (-1, 1):
        c = w.p(u, y + 0.80, d + s * 0.13)
        B.box(B.Wood, c, (L, 0.055, 0.245), mul(PLANK, B.rng.uniform(0.9, 1.2)), yaw=yaw)
        B.box(B.Metal, w.p(u + s * L * 0.34, y + 0.37, d), (0.11, 0.80, 0.11), srgb(92, 66, 56), yaw=yaw, skip="tb")
    B.bar(w.p(u - L * 0.34, y + 0.55, d), w.p(u + L * 0.34, y + 0.55, d), 0.018, INK, 4)
    B.prop(q[0], q[2], y, (L, 0.84, 0.52), yaw)


def build_cibo(B, pts, bot):
    B.set_obj("CiboBlock")
    SW, SE, NE, NW = pts
    S, E, N, Wt = Wall(B, SW, SE), Wall(B, SE, NE), Wall(B, NE, NW), Wall(B, NW, SW)
    g = walk(SE[0], SE[1] + 1.0)
    T, EAVE, DECK = g + 5.85, g + 5.28, g + 4.85
    base = g - 0.12
    skirt(B, pts, bot, base + 0.14)

    # --- Division St elevation (u = metres east of the southwest corner) ---
    fl, flc = walk(-446, 641) + 0.03, g + 0.05
    sill, head, rail = g + 0.80, g + 3.50, g + 2.25
    wins = [(0.85, 4.35, 6, 3), (5.05, 8.45, 6, 3), (11.15, 14.48, 5, 3), (16.75, 23.55, 9, 5), (24.95, 29.20, 6, 4)]
    drs = [(15.17, 16.03, fl), (29.32, 30.38, flc)]
    pocket = (8.96, 10.42)
    ops = [(a, b, sill, head) for a, b, *_ in wins] + [(a, b, f, head) for a, b, f in drs] + [(*pocket, fl, head)]
    S.holes(B.Plaster, 0, S.L, base, EAVE + 0.02, ops, reveal=0.16, col=STUCCO)
    for a, b, top, low in wins:
        S.q(B.Plaster, a - 0.02, b + 0.02, base, sill - 0.05, 0.012, STUCCO_BASE)
        S.b(B.Metal, a - 0.03, b + 0.03, sill - 0.05, sill + 0.02, -0.12, 0.05, INK)
        glazing(B, S, a, b, sill, head, INK, rail, top, low)
    door(B, S, 15.17, 16.03, fl, head, INK, INK, head=fl + 2.30)
    door(B, S, 29.32, 30.38, flc, head, INK, INK, head=flc + 2.30)
    recess(B, S, *pocket, fl, head, 0.16, 1.30, B.Plaster, STUCCO)
    door(B, S, pocket[0] + 0.28, pocket[1] - 0.2, fl, head, INK, INK, head=fl + 2.25, d=-1.28)
    B.floor(SW[0] + pocket[0], SW[0] + pocket[1], SW[1] - 1.3, SW[1], fl)

    for a, b in ((0.55, 4.65), (4.75, 8.75), (10.95, 16.2), (16.55, 23.75), (24.75, 30.6)):
        mosaic(B, S, a, b, g + 3.80)
    for u in (0.45, 4.70, 10.78, 24.25, 30.74):
        mosaic_col(B, S, u, g + 1.35, g + 3.45)
    for v in (4.98, 5.10):                                # two-step stucco moulding under the tile
        S.b(B.Plaster, 0, S.L, g + v, g + v + 0.06, 0.0, 0.05 + (v - 4.98) * 0.4, STUCCO, ends=False, bottom=True)
    tile_band(B, S, -0.26, S.L + 0.26, EAVE, T, 0.28, 0.02)
    awning(B, S, 17.3, 23.7, g + 3.62, g + 2.72, 1.75, srgb(214, 208, 198), srgb(70, 64, 66))
    awning(B, S, 24.9, 29.1, g + 3.62, g + 2.72, 1.75, srgb(214, 208, 198), srgb(70, 64, 66))

    B.disc(S.p(23.2, g + 4.28, 0.012), vscl(S.u, 1.02), (0, 0.66, 0), "OVAL")
    B.disc(S.p(29.85, flc + 2.86, 0.0), vscl(S.u, 0.42), (0, 0.31, 0), "GLASSOVAL", 18)
    c = S.p(30.3, g + 4.35, 0.62)                         # rusted steel projecting sign on a bracket
    B.bar(S.p(30.3, g + 4.35, 0.0), S.p(30.3, g + 4.35, 0.20), 0.03, RUST)
    for s in (1, -1):
        B.disc(vadd(c, vscl(S.u, s * 0.03)), vscl(S.n, -s * 0.44), (0, 0.23, 0), "RUST", 18)
    blade(B, S.p(10.78, g + 3.05, 0.45), S.n, UP, 0.38, 0.17, 0.05, "PETS", srgb(70, 120, 140))
    B.bar(S.p(10.78, g + 3.3, 0.0), S.p(10.78, g + 3.3, 0.85), 0.014, INK)
    S.q(B.Signage, 12.1, 13.5, g + 1.35, g + 1.95, -0.085, WHITE, B.sub("TODO"))
    S.q(B.Signage, 15.3, 15.9, fl + 1.25, fl + 1.75, -0.07, WHITE, B.sub("MENU"))
    for u in (10.78, 24.25):
        gooseneck(B, S, u, g + 2.55)

    # --- SE 35th Pl elevation (u = metres north of the southeast corner) ---
    up_g = lambda u: walk(SE[0] + 1.0, SE[1] - u)
    f1, f2, f3 = up_g(11.7) + 0.03, up_g(18.5) + 0.03, up_g(21.6) + 0.01
    e_ops = [(0.50, 1.65, flc, head), (1.95, 4.85, sill, head), (11.3, 12.2, f1, f1 + 2.2), (18.1, 19.0, f2, f2 + 2.2),
             (20.2, 23.0, f3, f3 + 3.0), (26.2, 29.5, f3 + 1.0, f3 + 2.9)]
    STEP = 14.5
    E.holes(B.Plaster, 0, E.L, base, EAVE - 0.33, e_ops, reveal=0.16, col=STUCCO)
    E.q(B.Plaster, 0, STEP, EAVE - 0.33, EAVE + 0.02, 0.0, STUCCO)
    door(B, E, 0.50, 1.65, flc, head, INK, INK, head=flc + 2.30)
    E.b(B.Metal, 1.92, 4.88, sill - 0.05, sill + 0.02, -0.12, 0.05, INK)
    glazing(B, E, 1.95, 4.85, sill, head, INK, rail, 5, 4)
    for a, b, f in ((11.3, 12.2, f1), (18.1, 19.0, f2)):
        door(B, E, a, b, f, f + 2.2, INK, INK, solid=True)
    for i in range(10):                                   # white roll-up service door
        E.b(B.Metal, 20.2, 23.0, f3 + i * 0.3, f3 + i * 0.3 + 0.27, -0.14, -0.10, WARM_WHITE, ends=False)
    glazing(B, E, 26.2, 29.5, f3 + 1.0, f3 + 2.9, INK, f3 + 2.3, 6, 6, back=B.sub("IN_BAR", 0, 0.2, 1, 0.9))
    for u in (26.6, 27.4, 28.2, 29.0):
        gooseneck(B, E, u, f3 + 3.25, INK)
    mosaic(B, E, 0.28, 5.25, g + 3.80)
    mosaic_col(B, E, 0.24, g + 1.35, g + 3.45)
    mosaic_col(B, E, 5.22, g + 1.35, g + 3.45)
    for v in (4.98, 5.10):
        E.b(B.Plaster, 0, STEP, g + v, g + v + 0.06, 0.0, 0.05 + (v - 4.98) * 0.4, STUCCO, ends=False, bottom=True)
        E.b(B.Plaster, STEP, E.L, g + v - 0.35, g + v - 0.29, 0.0, 0.05 + (v - 4.98) * 0.4, STUCCO, ends=False, bottom=True)
    tile_band(B, E, -0.26, STEP, EAVE, T, 0.28, 0.02)
    tile_band(B, E, STEP, E.L, EAVE - 0.35, T - 0.35, 0.28, 0.02)
    B.face_to(B.Plaster, [E.p(STEP, EAVE - 0.35, 0.28), E.p(STEP, EAVE, 0.28), E.p(STEP, T, 0.02), E.p(STEP, T - 0.35, 0.02)], vscl(E.u, 1.0), TILES[1])
    awning(B, E, 1.75, 4.95, g + 3.62, g + 3.22, 0.85, srgb(222, 218, 210), srgb(70, 64, 66))
    B.disc(E.p(7.25, g + 3.95, 0.012), vscl(E.u, 1.40), (0, 0.97, 0), "OVAL", 32)
    E.q(B.Signage, 9.1, 13.0, f1 + 2.28, g + 4.60, 0.012, WHITE, B.sub("CARTS"))
    B.disc(E.p(1.07, flc + 2.86, 0.0), vscl(E.u, 0.46), (0, 0.33, 0), "GLASSOVAL", 18)
    downspout(B, E, 14.85, up_g(14.8) - 0.1, EAVE - 0.45)

    # --- party and alley walls, parapets, roof ---
    for w in (N, Wt):
        w.q(B.Plaster, 0, w.L, base, T - 0.45, 0.0, STUCCO, grime=True)
        w.b(B.Metal, 0, w.L, T - 0.45, T - 0.38, -0.30, 0.04, CHARCOAL)
        B.face_to(B.Plaster, [w.p(0, DECK, -0.28), w.p(w.L, DECK, -0.28), w.p(w.L, T - 0.45, -0.28), w.p(0, T - 0.45, -0.28)], vscl(w.n, -1.0), WARM_WHITE)
    for w, a, b, t in ((S, 0, S.L, T), (E, 0, STEP, T), (E, STEP, E.L, T - 0.35)):
        w.b(B.Metal, a, b, t - 0.02, t + 0.05, -0.30, 0.07, CHARCOAL)
        B.face_to(B.Plaster, [w.p(a, DECK, -0.28), w.p(b, DECK, -0.28), w.p(b, t, -0.28), w.p(a, t, -0.28)], vscl(w.n, -1.0), WARM_WHITE)
    B.poly_flat(B.Roof, pts, DECK, MEMBRANE)
    for x in (-449.9, -445.1, -439.7, -433.5, -428.0):
        skylight(B, x, 629.6, DECK)
    skylight(B, -444.9, 618.2, DECK, 1.3)
    for x in (-447.8, -443.2, -436.6, -430.3):
        roof_fan(B, x, 634.6, DECK)
    hvac(B, -427.3, 615.3, DECK, 1.5, 1.5)
    B.box(B.Metal, (-429.0, DECK + 0.45, 632.3), (2.6, 0.4, 0.45), GALV, skip="b")      # kitchen exhaust run
    B.cyl(B.Metal, (-431.2, DECK, 632.3), (-431.2, DECK + 1.5, 632.3), 0.22, 0.22, 8, GALV)
    B.cyl(B.Metal, (-426.0, DECK, 636.9), (-426.0, DECK + 1.35, 636.9), 0.16, 0.16, 8, GALV)   # pizza-oven flue
    B.cyl(B.Metal, (-426.0, DECK + 1.35, 636.9), (-426.0, DECK + 1.6, 636.9), 0.26, 0.14, 8, GALV)

    # --- interiors ---
    ceil = g + 4.2
    interior(B, S, 0.3, 8.5, fl, ceil, 5.5, ["IN_PETS"], side=srgb(206, 224, 220))
    interior(B, S, 10.7, 16.3, fl, ceil, 5.5, ["IN_TACO"], side=srgb(240, 222, 180))
    interior(B, S, 16.5, 30.75, flc, ceil, 6.5, ["IN_CIBO", "IN_BAR"], side=srgb(150, 160, 70))
    for i in range(5):                                    # red leather booths with tables
        u = 17.3 + i * 1.5
        S.b(B.Plaster, u, u + 0.45, flc, flc + 1.15, -2.2, -0.9, srgb(158, 38, 36))
        S.b(B.Wood, u + 0.6, u + 1.2, flc + 0.72, flc + 0.77, -2.1, -1.0, srgb(140, 92, 58))
        B.cyl(B.Metal, S.p(u + 0.9, flc, -1.55), S.p(u + 0.9, flc + 0.72, -1.55), 0.05, 0.05, 5, INK, cap_top=False)
    S.b(B.Wood, 25.2, 29.0, flc, flc + 1.08, -4.2, -3.6, srgb(118, 72, 46))               # bar
    S.b(B.Concrete, 25.1, 29.1, flc + 1.08, flc + 1.13, -4.3, -3.5, srgb(220, 214, 204))
    B.sphere(B.Plaster, S.p(23.6, flc + 1.15, -5.2), 1.0, 12, 6, srgb(196, 120, 84))      # Ligurian pizza oven
    S.b(B.Concrete, 22.6, 24.6, flc, flc + 0.95, -6.1, -4.2, srgb(190, 176, 158))
    S.q(B.Signage, 23.25, 23.95, flc + 1.05, flc + 1.5, -4.17, WHITE, B.sub("YELLOW"))
    for u in (18.2, 19.7, 21.2, 22.7, 26.0, 27.2, 28.4):
        d = -1.55 if u < 24 else -3.9
        B.bar(S.p(u, ceil, d), S.p(u, flc + 2.3, d), 0.008, INK, 3)
        B.cyl(B.Signage, S.p(u, flc + 2.05, d), S.p(u, flc + 2.3, d), 0.14, 0.06, 7, WHITE, uv_box=B.sub("WARM"))

    # --- sidewalk ---
    for u in (17.9, 19.6, 21.3, 23.0, 25.7, 27.5):
        plank_table(B, S, u, 0.85)
    y = walk(SE[0] + 0.5, SE[1] - 3.4)
    E.b(B.Wood, 1.9, 4.9, y + 0.44, y + 0.51, 0.06, 0.48, PLANK, bottom=True)
    for u in (2.2, 3.4, 4.6):
        E.b(B.Metal, u - 0.03, u + 0.03, y, y + 0.44, 0.10, 0.40, INK, top=False)
    B.prop(SE[0] + 0.3, SE[1] - 3.4, y, (0.5, 0.52, 3.0))
    x, z = SE[0] + 0.30, SE[1] + 0.45                     # corner planter with two columnar cypresses
    y = walk(x, z)
    B.box(B.Wood, (x, y + 0.34, z), (1.35, 0.76, 1.05), srgb(150, 104, 66), skip="bt")
    B.slab(B.Garden, x - 0.66, x + 0.66, z - 0.5, z + 0.5, y + 0.66, srgb(92, 70, 52))
    for dx, h in ((-0.3, 2.3), (0.32, 2.6)):
        B.cypress(x + dx, y + 0.6, z - 0.12, 0.24, h)
    for i in range(5):
        B.shrub(x - 0.5 + i * 0.26, y + 0.56, z + 0.28 * (-1) ** i, 0.28, 0.38, mul(LEAF, B.rng.uniform(0.9, 1.3)), 5)
    B.prop(x, z, y, (1.35, 1.0, 1.05))
    q = S.p(24.25, 0, 0.42)                               # ivy planter between the two Cibo bays
    y = walk(q[0], q[2])
    B.box(B.Metal, (q[0], y + 0.36, q[2]), (0.62, 0.80, 0.55), srgb(96, 70, 54), skip="b")
    B.shrub(q[0], y + 0.3, q[2], 0.46, 0.68, srgb(104, 132, 92))
    B.cypress(q[0], y + 0.8, q[2], 0.30, 1.45, srgb(122, 156, 62))
    B.prop(q[0], q[2], y, (0.65, 1.1, 0.6))
    q = E.p(5.75, 0, 0.35)
    B.cypress(q[0], walk(q[0], q[2]), q[2], 0.24, 2.2)
    a0, a1 = E.p(5.4, 0, 1.0), E.p(7.4, 0, 1.55)           # firewood rack for the pizza oven
    x0, x1, z1, z0 = a0[0], a1[0], a0[2], a1[2]
    y = walk(x0, z0)
    for x in (x0, x1):
        for z in (z0, z1):
            B.box(B.Metal, (x, y + 0.80, z), (0.09, 1.64, 0.09), srgb(112, 66, 48), skip="b")
        B.box(B.Metal, (x, y + 1.62, (z0 + z1) / 2), (0.09, 0.09, z1 - z0), srgb(112, 66, 48))
    wp = B.sub("WOODPILE")
    B.quad(B.Signage, [(x1, y + 0.1, z1), (x1, y + 0.1, z0), (x1, y + 1.35, z0), (x1, y + 1.35, z1)], WHITE, wp)
    B.quad(B.Signage, [(x0, y + 0.1, z0), (x0, y + 0.1, z1), (x0, y + 1.35, z1), (x0, y + 1.35, z0)], WHITE, wp)
    B.box(B.Wood, ((x0 + x1) / 2, y + 0.72, (z0 + z1) / 2), (x1 - x0 - 0.02, 1.26, z1 - z0 - 0.02), srgb(146, 104, 68), skip="ewb")
    for i in range(16):                                   # proud log ends
        zc, yc = z0 + 0.2 + (i % 8) * 0.23, y + 0.3 + (i // 8) * 0.55 + 0.1 * (i % 3)
        B.cyl(B.Wood, (x1 - 0.05, yc, zc), (x1 + 0.06, yc, zc), 0.085, 0.085, 6, srgb(214, 172, 118))
    B.prop((x0 + x1) / 2, (z0 + z1) / 2, y, (x1 - x0 + 0.1, 1.66, z1 - z0 + 0.1))
    for u in (9.4, 11.0, 12.6, 14.2):                     # wine-barrel planters along 35th Pl
        q = E.p(u, 0, 1.75)
        planter(B, q[0], q[2], walk(q[0], q[2]), 0.31, 0.38, 0.86, srgb(176, 168, 156), YEW, 0.62, 0.85, 9, B.Wood)
    for u in (9.9, 12.2):
        plank_table(B, E, u, 0.75, 1.3)
    a_frame(B, SE[0] + 2.1, SE[1] - 0.9, 1.15, "AFRAME")

    xm0, xm1, zn, zs = (SW[0] + NW[0]) / 2, (SE[0] + NE[0]) / 2, NE[1], SE[1]
    B.solid(xm0, xm1, bot, T, zn, zs - 1.32)
    B.solid(xm0, SW[0] + pocket[0], bot, T, zs - 1.32, zs)
    B.solid(SW[0] + pocket[1], xm1, bot, T, zs - 1.32, zs)
    return g


# =============================================================================
# 5. HERO 1B: TOMORROW THEATER, THE END AND DREAM DELI (3530-3542 SE DIVISION ST)
# =============================================================================

WHITE_BRICK = srgb(238, 234, 222)
BAND_TAN = srgb(206, 194, 168)
BAND_GREY = srgb(206, 204, 190)
RAW_BRICK = srgb(112, 84, 72)
ROYAL = srgb(44, 52, 158)
NAVY = srgb(38, 44, 74)
GREEN_T, RED_T = srgb(34, 128, 88), srgb(206, 48, 42)


def shop_bay(B, w, a, b, fl, g, parts, head=3.20, door_col=SLATE, lights=4, glass_low=True):
    """Theater-block storefront: slate bulkhead, plate glass, divided transom band. parts = [(u0, u1, "w"|"d"), ...]."""
    sill, tr = g + 0.50, g + 2.42
    for p, q, kind in parts:
        if kind == "w":
            w.b(B.Metal, p, q, g - 0.1, sill, -0.14, -0.03, SLATE, ends=False)
            w.b(B.Metal, p, q, sill, sill + 0.07, -0.12, 0.05, SLATE, ends=False, bottom=True)
            w.q(B.Glass, p, q, sill + 0.07, tr, -0.10, GLASS)
        else:
            door(B, w, p, q, fl, tr, door_col, SLATE)
        n = lights if kind == "w" else 2
        for i in range(1, n):
            u = p + (q - p) * i / n
            w.q(B.Metal, u - 0.02, u + 0.02, tr + 0.10, g + head - 0.08, -0.07, SLATE)
    for u in sorted({x for p in parts for x in p[:2]}):
        u = min(max(u, a + 0.05), b - 0.05)
        w.b(B.Metal, u - 0.05, u + 0.05, g - 0.1, g + head, -0.12, -0.01, SLATE, top=False)
    w.b(B.Metal, a, b, tr, tr + 0.12, -0.12, 0.02, SLATE, ends=False, bottom=True)
    w.b(B.Metal, a, b, g + head - 0.09, g + head, -0.12, 0.02, SLATE, ends=False, bottom=True)
    w.q(B.Glass, a, b, tr + 0.12, g + head - 0.09, -0.10, GLASS)


def sash(B, w, a, b, v0, v1, units=1, lit=None):
    """Double-hung windows in a painted frame with a brick sill, over a dim room or lit blind."""
    du = (b - a) / units
    for i in range(units):
        glazing(B, w, a + i * du, a + (i + 1) * du, v0, v1, SLATE, (v0 + v1) / 2)
    w.q(B.Signage if lit else B.Plaster, a, b, v0, v1, -0.158, WHITE if lit else srgb(84, 88, 92), lit)
    w.b(B.Brick, a - 0.08, b + 0.08, v0 - 0.09, v0, -0.02, 0.06, BAND_GREY, bottom=True)


def build_theater(B, pts, bot):
    B.set_obj("TomorrowTheater")
    NE, NW, SW, SE = pts
    N, Wt, S, E = Wall(B, NE, NW), Wall(B, NW, SW), Wall(B, SW, SE), Wall(B, SE, NE)
    g = walk(-420, 656.8)
    fl, T, DECK = g + 0.05, g + 7.95, g + 7.0
    base = g - 0.10
    TU = N.L - 6.35                                       # east edge of the theater tower
    skirt(B, pts, bot, base + 0.10)

    # --- Division St elevation (u = metres west of the northeast corner) ---
    bays = [(0.75, 7.25), (8.00, 13.90), (15.66, 20.76), (21.67, 28.80)]
    hall = (14.45, 15.20)
    wins = [(1.2, 3.6, 2), (4.9, 7.3, 2), (8.6, 11.0, 2), (12.1, 14.5, 2), (16.38, 17.59, 1), (18.68, 19.89, 1), (21.62, 24.09, 2), (26.06, 28.40, 2)]
    ops = [(a, b, base, g + 3.20, "lrt") for a, b in bays] + [(*hall, fl, g + 2.45)] + [(a, b, g + 4.25, g + 5.75) for a, b, _ in wins]
    N.holes(B.Brick, 0, TU, base, T - 0.45, ops, reveal=0.16, col=WHITE_BRICK)
    for (a, b), mid in zip(bays, (4.0, 10.95, 18.2, 25.35)):
        da, db = mid - 0.49, mid + 0.49
        n = 2 if b - a > 5.5 else 1
        parts = [(a + (da - a) * i / n, a + (da - a) * (i + 1) / n, "w") for i in range(n)] + [(da, db, "d")]
        parts += [(db + (b - db) * i / n, db + (b - db) * (i + 1) / n, "w") for i in range(n)]
        shop_bay(B, N, a, b, fl, g, parts, door_col=srgb(24, 84, 66) if a < 14 else SLATE)
    door(B, N, *hall, fl, g + 2.45, srgb(186, 168, 132), SLATE, solid=True)
    for i, (a, b, n) in enumerate(wins):
        sash(B, N, a, b, g + 4.25, g + 5.75, n, B.sub("IN_LOBBY", 0.0, 0.0, 0.25, 0.3) if i == 1 else B.sub("IN_TACO", 0.02, 0.5, 0.12, 0.95) if i == 6 else None)
    N.b(B.Brick, 0, TU, g + 3.42, g + 3.52, 0, 0.05, BAND_TAN, bottom=True)
    N.b(B.Brick, 0, TU, g + 3.98, g + 4.15, 0, 0.035, BAND_GREY, bottom=True)
    N.b(B.Brick, 0, TU, g + 5.98, g + 6.22, 0, 0.035, BAND_GREY, bottom=True)
    n = round(TU / 0.27)                                  # sawtooth brick course
    for i in range(n):
        a = TU * i / n
        m, b = a + TU / n / 2, a + TU / n
        for p, q, dp, dq in ((a, m, 0.0, 0.085), (m, b, 0.085, 0.0)):
            B.quad(B.Brick, [N.p(p, g + 6.88, dp), N.p(q, g + 6.88, dq), N.p(q, g + 7.04, dq), N.p(p, g + 7.04, dp)], WHITE_BRICK if p == a else BAND_GREY)
    N.b(B.Brick, 0, TU, g + 7.04, g + 7.12, 0, 0.10, WHITE_BRICK, bottom=True)
    for k, d in enumerate((0.04, 0.08, 0.13)):
        N.b(B.Brick, 0, TU, T - 0.45 + k * 0.13, T - 0.45 + (k + 1) * 0.13, 0, d, WHITE_BRICK, bottom=True)
    N.b(B.Metal, 0, TU, T - 0.06, T + 0.03, -0.32, 0.17, CHARCOAL)
    for u in (0.37, 7.62, 14.18, 15.43, 21.2):            # navy pier caps with lanterns
        N.b(B.Plaster, u - 0.34, u + 0.34, g + 3.02, g + 3.16, 0, 0.07, NAVY, bottom=True)
        N.b(B.Plaster, u - 0.30, u + 0.30, base, g + 0.42, 0, 0.03, SLATE)
        if u not in (14.18, 15.43):
            N.b(B.Metal, u - 0.07, u + 0.07, g + 2.60, g + 2.88, 0.05, 0.19, INK, bottom=True)
            N.b(B.Signage, u - 0.045, u + 0.045, g + 2.65, g + 2.82, 0.19, 0.195, WHITE, ends=False, top=False, uv=B.sub("WARM"))
    for v in (1.3, 1.6):
        N.b(B.Metal, 14.05, 14.32, g + v, g + v + 0.22, 0, 0.09, INK)

    # --- tower ---
    uc, r, spring, rise = N.L - 3.175, 2.03, g + 3.35, 1.15
    a0, a1, eave = uc - r, uc + r, g + 8.20
    M = 20
    arc = [(uc - r * math.cos(math.pi * i / M), spring + rise * math.sin(math.pi * i / M)) for i in range(M + 1)]
    N.q(B.Brick, TU, a0, spring, eave, 0.03, WHITE_BRICK)
    N.q(B.Brick, a1, N.L, spring, eave, 0.03, WHITE_BRICK)
    for (ua, va), (ub, vb) in zip(arc, arc[1:]):
        B.quad(B.Brick, [N.p(ua, va, 0.03), N.p(ub, vb, 0.03), N.p(ub, eave, 0.03), N.p(ua, eave, 0.03)], WHITE_BRICK)
        B.face_to(B.Brick, [N.p(ua, va, 0.10), N.p(ub, vb, 0.10), N.p(ub, vb, -1.1), N.p(ua, va, -1.1)], (0, -1, 0), mul(WHITE_BRICK, 0.72))
    for i in range(26):                                   # rowlock arch ring, alternately toned
        t0, t1 = math.pi * i / 26, math.pi * (i + 0.94) / 26
        P = lambda t, k, d: N.p(uc - (r + k) * math.cos(t), spring + (rise + k) * math.sin(t), d)
        B.quad(B.Brick, [P(t0, 0, 0.10), P(t1, 0, 0.10), P(t1, 0.27, 0.10), P(t0, 0.27, 0.10)], mul(WHITE_BRICK, 1.0 if i % 2 else 0.86))
        B.quad(B.Brick, [P(t0, 0.27, 0.10), P(t1, 0.27, 0.10), P(t1, 0.27, 0.03), P(t0, 0.27, 0.03)], WHITE_BRICK)
        if i % 2 == 0:                                    # yellow light line on the intrados
            B.bar(P(t0, 0.03, 0.125), P(math.pi * (i + 2) / 26, 0.03, 0.125), 0.013, GOLD_ACCENT, 3)
    for lo, hi in ((29.90, 31.85), (32.50, 34.45)):       # two diaper-work panels in herringbone frames
        v0, v1, k = g + 4.97, g + 7.85, 0.17
        for ua, ub, va, vb in ((lo, hi, v0, v0 + k), (lo, hi, v1 - k, v1), (lo, lo + k, v0 + k, v1 - k), (hi - k, hi, v0 + k, v1 - k)):
            N.b(B.Brick, ua, ub, va, vb, 0.03, 0.065, BAND_GREY, bottom=True)
        mu, mv = (lo + hi) / 2, (v0 + v1) / 2
        for u, v in ((mu, v0 + k / 2), (mu, v1 - k / 2), (lo + k / 2, mv), (hi - k / 2, mv)):
            diamond(B, N, u, v, 0.12, srgb(136, 128, 118), 0.072)
        nu, nv = 9, 24
        for j in range(nv):
            for i in range(nu):
                u, v = lo + k + 0.09 + (hi - lo - 2 * k - 0.18) * i / (nu - 1), v0 + k + 0.06 + (v1 - v0 - 2 * k - 0.12) * j / (nv - 1)
                if (i + j) % 8 and (i - j) % 8:
                    continue
                if v > g + 5.66 and any(abs(u - c) < 0.58 for c in (uc - 1.33, uc, uc + 1.33)):
                    continue                              # hidden behind the PAM CUT banners
                N.b(B.Brick, u - 0.10, u + 0.10, v - 0.045, v + 0.045, 0.03, 0.065, mul(WHITE_BRICK, 0.9), ends=False, top=False, bottom=True)
    for i, c in enumerate((uc - 1.33, uc, uc + 1.33)):    # sunburst banners, up since early 2025
        N.q(B.Signage, c - 0.5, c + 0.5, g + 5.72, g + 7.82, 0.11, WHITE, B.sub("BANNER", i / 3, 0, (i + 1) / 3, 1))
        B.bar(N.p(c - 0.52, g + 7.82, 0.10), N.p(c + 0.52, g + 7.82, 0.10), 0.015, GALV, 4)
    for s, ua, ub in ((1, TU, a0), (-1, a1, N.L)):
        bu = (ua + 0.10, ub) if s > 0 else (ua, ub - 0.10)
        N.b(B.Brick, *bu, spring, g + 9.15, -0.55, 0.15, WHITE_BRICK, grime=True)
        N.b(B.Plaster, bu[0] - 0.05, bu[1] + 0.05, g + 9.15, g + 9.24, -0.60, 0.20, WARM_WHITE, bottom=True)
        m = (bu[0] + bu[1]) / 2                           # pointed cement drop near the pier top
        B.face_to(B.Plaster, [N.p(m - 0.12, g + 8.35, 0.17), N.p(m, g + 8.2, 0.17), N.p(m + 0.12, g + 8.35, 0.17), N.p(m + 0.12, g + 9.1, 0.17), N.p(m - 0.12, g + 9.1, 0.17)], N.n, WARM_WHITE)
        N.b(B.Plaster, ua, ub, base, spring, -1.1, 0.24, ROYAL, top=True)
        N.b(B.Plaster, ua - 0.06, ub + 0.06, g + 3.22, spring + 0.03, -0.2, 0.31, NAVY, bottom=True)
        N.b(B.Plaster, ua - 0.03, ub + 0.03, g + 2.86, g + 2.96, -0.2, 0.28, NAVY, bottom=True)
        N.b(B.Metal, m - 0.38, m + 0.38, g + 1.50, g + 2.45, 0.24, 0.32, INK, bottom=True)
        N.q(B.Signage, m - 0.32, m + 0.32, g + 1.56, g + 2.39, 0.325, WHITE, B.sub("POSTER"))
        N.b(B.Metal, m - 0.08, m + 0.08, g + 3.02, g + 3.14, 0.24, 0.36, INK, bottom=True)

    # vestibule, doors and sign
    V = N.back(1.05, a0, a1)
    B.face_to(B.Concrete, [N.p(a0, fl, 0.24), N.p(a1, fl, 0.24), N.p(a1, fl, -1.05), N.p(a0, fl, -1.05)], UP, PAVING)
    B.face_to(B.Concrete, [N.p(a0, fl, 0.24), N.p(a1, fl, 0.24), N.p(a1, fl - 0.2, 0.24), N.p(a0, fl - 0.2, 0.24)], N.n, PAVING)
    x0, x1 = N.p(a1, 0)[0], N.p(a0, 0)[0]
    B.floor(x0, x1, NW[1] - 0.24, NW[1] + 1.05, fl)
    cuts = [0.0, 0.46, 1.42, 2.38, 3.42, 4.06]
    for i, (p, q) in enumerate(zip(cuts, cuts[1:])):
        film = B.sub("GRAD", i / 5, 0, (i + 1) / 5, 1)
        if i in (1, 2, 3):
            door(B, V, p, q, fl, g + 2.52, SLATE, SLATE, d=0.0, film=film)
        else:
            V.q(B.Metal, p, q, fl, fl + 0.25, 0.02, SLATE)
            V.q(B.Signage, p, q, fl + 0.25, g + 2.45, 0.0, WHITE, film)
        for u in (p, q):
            V.b(B.Metal, max(u - 0.04, 0), min(u + 0.04, 4.06), fl, g + 4.3 if 0 < u < 4.06 else g + 3.3, -0.05, 0.07, SLATE, top=False)
    V.b(B.Metal, 0, 4.06, g + 2.46, g + 2.58, -0.05, 0.08, SLATE, ends=False, bottom=True)
    V.q(B.Signage, 1.62, 2.18, g + 2.475, g + 2.565, 0.085, WHITE, B.sub("N3530"))
    V.q(B.Glass, 0, 4.06, g + 2.58, spring, 0.0, GLASS)
    B.face_to(B.Glass, [V.p(u - a0, v, 0.0) for u, v in arc], N.n, GLASS)
    crown = max(v for _, v in arc) + 0.15                 # upper lobby seen through the transom and fanlight
    V.q(B.Signage, 0, 4.06, g + 2.5, crown, -2.2, WHITE, B.sub("IN_LOBBY", 0, 0.35, 1, 1))
    for u, want in ((0.0, V.u), (4.06, vscl(V.u, -1.0))):
        B.face_to(B.Plaster, [V.p(u, g + 2.5, -2.2), V.p(u, g + 2.5, -0.05), V.p(u, crown, -0.05), V.p(u, crown, -2.2)], want, srgb(122, 74, 128))
    B.face_to(B.Plaster, [V.p(0, crown, -2.2), V.p(4.06, crown, -2.2), V.p(4.06, crown, -0.05), V.p(0, crown, -0.05)], DOWN, srgb(96, 62, 112))
    N.b(B.Metal, a0 + 0.02, a1 - 0.02, g + 3.27, g + 3.74, 0.06, 0.40, NAVY, bottom=True)
    N.q(B.Signage, a0 + 0.06, a1 - 0.06, g + 3.30, g + 3.71, 0.406, WHITE, B.sub("TOMORROW"))

    # shingled hip behind the tower parapet
    zf, depth, top, run = 0.0, 6.0, g + 9.02, 1.35
    hip = lambda k: (TU + 0.05 + run * k, N.L - 0.02 - run * k, 0.10 - run * k, -depth + run * k, eave + (top - eave) * k)
    for c in range(5):
        k0, k1 = c / 5, (c + 1) / 5
        ua, ub, da, db, va = hip(k0)
        uc0, uc1, dc, dd, vb = hip(k1 + (0.05 if c < 4 else 0.0))    # tuck the top under the next course
        va += 0.025 if c else 0.0
        col = mul(srgb(58, 62, 72), B.rng.uniform(0.85, 1.15))
        for P in ([N.p(ua, va, da), N.p(ub, va, da), N.p(uc1, vb, dc), N.p(uc0, vb, dc)], [N.p(ub, va, da), N.p(ub, va, db), N.p(uc1, vb, dd), N.p(uc1, vb, dc)],
                  [N.p(ub, va, db), N.p(ua, va, db), N.p(uc0, vb, dd), N.p(uc1, vb, dd)], [N.p(ua, va, db), N.p(ua, va, da), N.p(uc0, vb, dc), N.p(uc0, vb, dd)]):
            B.face_to(B.Wood, P, UP, col)
    ua, ub, da, db, v = hip(1.0)
    B.face_to(B.Roof, [N.p(ua, v, da), N.p(ub, v, da), N.p(ub, v, db), N.p(ua, v, db)], UP, MEMBRANE)
    N.b(B.Metal, TU + 0.05, N.L, eave - 0.06, eave + 0.02, 0.0, 0.13, INK, bottom=True)
    B.face_to(B.Brick, [N.p(TU, DECK, 0), N.p(TU, DECK, -depth), N.p(TU, eave, -depth), N.p(TU, eave, 0)], vscl(N.u, -1.0), WHITE_BRICK)
    B.face_to(B.Brick, [N.p(TU, DECK, -depth), N.p(N.L, DECK, -depth), N.p(N.L, eave, -depth), N.p(TU, eave, -depth)], vscl(N.n, -1.0), RAW_BRICK)

    # --- remaining walls: auditorium behind a front wing ---
    FD = 6.5                                              # depth of the two-storey front wing
    AT, RIDGE = g + 7.70, g + 8.45
    Wt.q(B.Brick, 0, 1.6, base, eave, 0.0, WHITE_BRICK, grime=True)
    Wt.q(B.Brick, 1.6, depth, base, eave, 0.0, RAW_BRICK, grime=True)
    Wt.q(B.Brick, depth, Wt.L, base, AT, 0.0, RAW_BRICK, grime=True)
    f = walk(NE[0] + 1, 672) + 0.03
    e_ops = [(E.L - 5.2, E.L - 4.1, g + 4.25, g + 5.75), (E.L - 3.0, E.L - 1.9, g + 4.25, g + 5.75), (E.L - 2.9, E.L - 0.9, g + 0.5, g + 3.1), (8.0, 9.9, f, f + 2.3)]
    E.holes(B.Brick, 0, E.L, base, AT, e_ops, reveal=0.16, col=WHITE_BRICK)
    E.q(B.Brick, E.L - FD, E.L, AT, T - 0.06, 0.0, WHITE_BRICK)
    for a, b, v0, v1 in e_ops[:2]:
        sash(B, E, a, b, v0, v1)
    glazing(B, E, *e_ops[2], SLATE, g + 2.42, 4, 2, back=B.sub("IN_DELI", 0.1, 0.1, 0.5, 0.8))
    door(B, E, *e_ops[3], SLATE, SLATE, leaves=2, solid=True)
    E.b(B.Brick, E.L - FD, E.L, g + 3.98, g + 4.15, 0, 0.035, BAND_GREY, bottom=True)
    E.b(B.Brick, E.L - FD, E.L, g + 5.98, g + 6.22, 0, 0.035, BAND_GREY, bottom=True)
    S.q(B.Brick, 0, S.L, base, AT, 0.0, RAW_BRICK, grime=True)
    for u in (9.0, 21.0, 33.0):
        downspout(B, S, u, walk(SW[0] + u, 681.5) - 0.1, AT)
    F = lambda u, v, d: N.p(u, v, -d)                     # low gabled auditorium roof, ridge along X
    dm, dn = (FD + 23.0) / 2, 23.02
    for d0, d1, v0, v1 in ((FD, dm, AT, RIDGE), (dm, dn, RIDGE, AT)):
        B.face_to(B.Roof, [F(-0.02, v0, d0), F(N.L, v0, d0), F(N.L, v1, d1), F(-0.02, v1, d1)], UP, MEMBRANE)
    for u, want, col in ((0.0, vscl(N.u, -1), WHITE_BRICK), (N.L, N.u, RAW_BRICK)):
        B.face_to(B.Brick, [F(u, AT, FD), F(u, AT, dn), F(u, RIDGE, dm)], want, col)
    B.face_to(B.Brick, [F(0, DECK, FD), F(N.L, DECK, FD), F(N.L, AT, FD), F(0, AT, FD)], N.n, RAW_BRICK)
    B.face_to(B.Roof, [F(0, DECK, 0.3), F(TU, DECK, 0.3), F(TU, DECK, FD), F(0, DECK, FD)], UP, MEMBRANE)
    B.face_to(B.Roof, [F(TU, DECK, depth), F(N.L, DECK, depth), F(N.L, DECK, FD), F(TU, DECK, FD)], UP, MEMBRANE)
    for a, b, want in ((F(0, 0, 0.3), F(TU, 0, 0.3), vscl(N.n, -1)), (F(0.3, 0, 0), F(0.3, 0, FD), N.u)):
        B.face_to(B.Plaster, [(a[0], DECK, a[2]), (b[0], DECK, b[2]), (b[0], T, b[2]), (a[0], T, a[2])], want, WARM_WHITE)
    E.b(B.Metal, E.L - FD, E.L, T - 0.06, T + 0.03, -0.32, 0.06, CHARCOAL)
    for u in (4.5, 8.0, 11.0, 15.5, 21.0):
        q = F(u, 0, 5.2)
        roof_fan(B, q[0], q[2], DECK, 0.32)
    for u, d in ((33.2, 12.0), (32.0, 15.5), (1.8, 11.0)):
        q = F(u, 0, d)
        hvac(B, q[0], q[2], AT + 0.25, 1.3, 1.2, 0.8)

    # --- interiors and window dressing ---
    interior(B, N, 0.4, 14.0, fl, g + 3.25, 5.5, ["IN_DELI", "IN_DELI"], side=srgb(222, 220, 208), floor_col=srgb(150, 146, 138))
    interior(B, N, 15.5, 28.85, fl, g + 3.25, 5.5, ["IN_BAR", "IN_BAR"], side=srgb(120, 62, 46), floor_col=srgb(92, 66, 50))
    for a, b in bays[:2]:                                 # deli roller shades
        m = (a + b) / 2
        for p, q in ((a + 0.1, m - 0.55), (m + 0.55, b - 0.1)):
            N.q(B.Plaster, p, q, g + 1.25, g + 2.42, -0.135, srgb(232, 224, 214))
    for a, b, m in ((15.7, 20.7, 18.2), (21.75, 28.75, 25.35)):   # mustard velvet curtains in The End
        curtains(B, N, a, m - 0.5, g + 0.5, g + 2.42, -0.22, srgb(196, 138, 66))
        curtains(B, N, m + 0.5, b, g + 0.5, g + 2.42, -0.22, srgb(196, 138, 66))
    N.q(B.Signage, 15.95, 17.5, g + 1.45, g + 2.30, -0.085, WHITE, B.sub("THEEND"))
    for m in (4.0, 10.95):
        N.q(B.Signage, m - 0.33, m + 0.33, fl + 1.15, fl + 1.95, -0.07, WHITE, B.sub("DELI"))
    for a, b in bays:
        for i in range(6):                                # bar and deli lamps seen through the transoms
            u = a + (b - a) * (i + 0.5) / 6
            B.sphere(B.Signage, N.p(u, g + 2.85, -1.0), 0.07, 5, 2, WHITE, B.sub("WARM"))

    # --- sidewalk: photographed table rows, and the magenta-stained paving at the theater door ---
    yaw = wall_yaw(N) + math.pi / 2
    for u, col in [(u, RED_T) for u in (1.5, 3.0, 5.2, 6.7, 9.0, 12.8)] + [(u, GREEN_T) for u in (16.3, 19.7, 22.7, 24.3, 26.5, 28.1)]:
        q = N.p(u, 0, 0.98)
        picnic(B, q[0], q[2], yaw, col, 1.30)
    for u in (17.4, 17.9):                                # two stools by The End's door
        q = N.p(u, 0, 0.55)
        y = walk(q[0], q[2])
        B.cyl(B.Wood, (q[0], y + 0.70, q[2]), (q[0], y + 0.75, q[2]), 0.18, 0.18, 9, srgb(214, 172, 108), cap_bot=True)
        for a in range(3):
            e = (math.cos(a * 2.094), math.sin(a * 2.094))
            B.bar((q[0] + e[0] * 0.19, y, q[2] + e[1] * 0.19), (q[0] + e[0] * 0.11, y + 0.7, q[2] + e[1] * 0.11), 0.014, INK, 4)
    B.drape(B.Concrete, x0 - 1.1, x1 + 1.1, NW[1] - 2.6, NW[1] - 0.33, WALK_LIFT + 0.012, 1.6, srgb(150, 62, 66))

    xw, xe, zn, zs = NW[0], NE[0], NW[1], SE[1]
    B.solid(xw, xe, bot, RIDGE, zn + 1.05, zs)
    B.solid(x1, xe, bot, T, zn, zn + 1.05)
    B.solid(xw, x0, bot, g + 9.2, zn - 0.24, zn + 1.05)
    B.solid(x0, x1, g + 3.3, g + 9.0, zn - 0.2, zn + 1.05)


def build_cibo_block(fps):
    B = Block("CB", 3539, CB_ATLAS, {"Board": "Wood", "Block": "Concrete"})
    cibo, theater = fps[ID_CIBO]["pts"], fps[ID_THEATER]["pts"]
    md = min_dem_of([cibo, theater])
    bot = md - BURIAL_DEPTH
    build_cibo(B, cibo, bot)
    build_theater(B, theater, bot)
    return B, extent_of([cibo, theater]), md


def extent_of(polys):
    xs, zs = [p[0] for q in polys for p in q], [p[1] for q in polys for p in q]
    return min(xs), max(xs), min(zs), max(zs)


# =============================================================================
# 6. HERO 2: 37TH & DIVISION APARTMENTS, HARLOW, FIELD TRIP AND THE COURTYARD
# =============================================================================

APT_BRICK = srgb(150, 78, 64)
KHAKI = srgb(178, 170, 150)           # lap siding between the brick piers
CREAM_LAP = srgb(226, 222, 208)       # fourth-floor siding
SIDE_LAP = srgb(98, 98, 98)
BRONZE = srgb(84, 76, 68)
CMU = srgb(176, 166, 156)
SKY = srgb(118, 176, 212)             # Harlow shopfront
COAL = srgb(66, 64, 66)
TEAL_SOFFIT = srgb(44, 92, 84)
SHINGLE = srgb(66, 64, 64)
TRIP_ROOF = srgb(134, 88, 78)
TRIP_WALL = srgb(138, 98, 66)
HOUSE_WALL = srgb(116, 126, 118)
SAIL = srgb(206, 178, 140)
PINOLO_RED = srgb(206, 38, 42)

PZ_ATLAS = {
    "PINOLO": (0.01, 0.87, 0.17, 0.99), "HARLOW": (0.19, 0.87, 0.53, 0.99), "COLLAGE": (0.55, 0.89, 0.83, 0.99),
    "N3707": (0.85, 0.94, 0.99, 0.99), "N2450": (0.85, 0.87, 0.99, 0.92), "FIELD": (0.01, 0.78, 0.31, 0.85),
    "BOARD1": (0.33, 0.68, 0.43, 0.86), "BOARD2": (0.45, 0.68, 0.55, 0.86), "AFRAME": (0.57, 0.68, 0.67, 0.86),
    "VALANCE": (0.69, 0.77, 0.99, 0.86), "OPEN": (0.69, 0.68, 0.83, 0.75), "HDOOR": (0.85, 0.68, 0.92, 0.75), "CASE": (0.01, 0.68, 0.31, 0.77),
    "IN_GELATO": (0.01, 0.46, 0.33, 0.66), "IN_COLLAGE": (0.34, 0.46, 0.66, 0.66), "IN_HARLOW": (0.67, 0.46, 0.99, 0.66),
    "IN_TRIP": (0.01, 0.25, 0.33, 0.45), "IN_LOBBY": (0.34, 0.25, 0.66, 0.45), "MURAL": (0.67, 0.25, 0.99, 0.45),
    "APT_A": (0.01, 0.10, 0.24, 0.24), "APT_B": (0.26, 0.10, 0.49, 0.24), "APT_C": (0.51, 0.10, 0.74, 0.24), "APT_D": (0.76, 0.10, 0.99, 0.24),
    "LIGHT": (0.02, 0.02, 0.12, 0.08), "WARM": (0.16, 0.02, 0.26, 0.08), "RUG": (0.30, 0.02, 0.50, 0.08),
}
APT_ROOMS = ("APT_A", "APT_B", "APT_C", "APT_D", "APT_B", "APT_D")


def unit_window(B, w, a, b, v0, v1, mull=1, balcony_door=False):
    """Bronze apartment window or window-door-window group with a blind or lit room behind."""
    f = 0.06
    frame = [(a, a + f, v0, v1), (b - f, b, v0, v1), (a + f, b - f, v0, v0 + f), (a + f, b - f, v1 - f, v1)]
    if not balcony_door:
        r = v0 + (v1 - v0) * 0.36
        frame.append((a + f, b - f, r - 0.04, r + 0.04))
    for q in frame:
        w.q(B.Metal, *q, -0.03, BRONZE)
    w.q(B.Glass, a, b, v0, v1, -0.07, GLASS)
    cuts = (a + (b - a) * 0.30, a + (b - a) * 0.70) if balcony_door else [a + (b - a) * i / (mull + 1) for i in range(1, mull + 1)]
    for u in cuts:
        w.q(B.Metal, u - 0.05, u + 0.05, v0 + 0.06, v1 - 0.06, -0.025, BRONZE)
    if balcony_door:
        w.q(B.Metal, cuts[0], cuts[1], v0 + 0.06, v0 + 0.36, -0.03, BRONZE)
    w.q(B.Signage, a, b, v0, v1, -0.095, WHITE, B.sub(B.rng.choice(APT_ROOMS)))


def balcony(B, w, uc, v, width=2.9, d0=-0.25, d1=1.10):
    """Galvanised channel-frame balcony with picket railing."""
    a, b = uc - width / 2, uc + width / 2
    w.b(B.Metal, a, b, v - 0.27, v, d0, d1, GALV, bottom=True)
    for s in (a + 0.4, b - 0.4):
        w.b(B.Metal, s - 0.05, s + 0.05, v - 0.42, v - 0.27, d0, d1 - 0.35, CHARCOAL, bottom=True, top=False)
    top = v + 1.06
    for p, q in (((a, d0), (a, d1)), ((a, d1), (b, d1)), ((b, d1), (b, d0))):
        for h in (v + 0.10, top):
            B.bar(w.p(p[0], h, p[1]), w.p(q[0], h, q[1]), 0.024, GALV, 3)
    for u in (a, b):
        B.bar(w.p(u, v, d1), w.p(u, top, d1), 0.030, GALV, 3)
    n = 15
    for i in range(1, n):
        u = a + (b - a) * i / n
        w.q(B.Metal, u - 0.013, u + 0.013, v + 0.1, top, d1, GALV)
    for u, s in ((a, -1), (b, 1)):
        for i in range(1, 7):
            d = d0 + (d1 - d0) * i / 7
            B.face_to(B.Metal, [w.p(u, v + 0.1, d - 0.013), w.p(u, v + 0.1, d + 0.013), w.p(u, top, d + 0.013), w.p(u, top, d - 0.013)], vscl(w.u, s), GALV)


def steel_canopy(B, w, a, b, v, depth=1.45, bulbs=9):
    """Galvanised shop canopy with ribbed underside and a row of festoon bulbs."""
    w.b(B.Metal, a, b, v, v + 0.24, 0.0, depth, GALV, bottom=True)
    for i in range(1, 5):
        d = depth * i / 5
        w.b(B.Metal, a + 0.05, b - 0.05, v - 0.03, v, d - 0.05, d + 0.05, mul(GALV, 0.7), ends=False, top=False, bottom=True)
    for i in range(bulbs):
        B.sphere(B.Signage, w.p(a + 0.15 + (b - a - 0.3) * i / (bulbs - 1), v - 0.10, depth - 0.06), 0.045, 4, 2, WHITE, B.sub("WARM"))


def bistro(B, x, z, yaw=0.0, chairs=2, col=PINOLO_RED):
    """Folding steel cafe table and chairs."""
    y, M = walk(x, z), rot_y_mat(yaw)
    P = lambda a, v, c: vadd((x, y, z), mat_mul_v(M, (a, v, c)))
    B.cyl(B.Metal, P(0, 0.70, 0), P(0, 0.73, 0), 0.33, 0.33, 10, col, cap_bot=True)
    for a in range(3):
        t = a * 2.094
        B.bar(P(0.27 * math.cos(t), 0, 0.27 * math.sin(t)), P(-0.1 * math.cos(t), 0.70, -0.1 * math.sin(t)), 0.014, col, 3)
    for s in (-1, 1)[:chairs]:
        B.box(B.Metal, P(s * 0.66, 0.45, 0), (0.38, 0.025, 0.38), col, yaw=yaw)
        for c in (-0.17, 0.17):
            B.bar(P(s * 0.50, 0, c), P(s * 0.86, 0.86, c), 0.014, col, 3)
            B.bar(P(s * 0.84, 0, c), P(s * 0.50, 0.45, c), 0.014, col, 3)
        B.box(B.Metal, P(s * 0.85, 0.78, 0), (0.02, 0.16, 0.38), col, yaw=yaw)
    B.prop(x, z, y, (1.9, 0.86, 0.72), yaw)


def build_apartments(B, pts, bot):
    B.set_obj("Apartments37th")
    edges = {n: Wall(B, pts[i], pts[(i + 1) % len(pts)]) for i, n in enumerate(
        ("step_s", "E1", "step_a", "E2", "step_b", "E3", "N", "W1", "court_n", "court_back", "court_s", "W2", "S", "E0"))}
    S, W2, W1 = edges["S"], edges["W2"], edges["W1"]
    g = walk(-242, 641)
    fl = g + 0.05
    F2, F3, F4, RF = fl + 4.00, fl + 7.05, fl + 10.05, fl + 13.20
    base, SP, CM = bot + 1.0, fl + 3.72, fl + 1.62        # SP: foot of the siding bays, CM: top of the block base
    skirt(B, pts, bot, base + 0.02)

    def upper_bays(w, bays, balconies=()):
        """Floors 2-4: recessed khaki bays between brick piers, cream lap siding above."""
        for k, (a, b) in enumerate(bays):
            r = w.back(0.25, a, b)
            m, ops, bal = (b - a) / 2, [], k in balconies
            for f in (F2, F3):
                ops.append((m - 1.2, m + 1.2, f + 0.06, f + 2.36) if bal else (m - 1.15, m + 1.15, f + 0.78, f + 2.36))
            r.holes(B.Board, 0, r.L, SP, F4, ops, reveal=0.08, col=KHAKI, grime=False)
            for o in ops:
                unit_window(B, r, *o, balcony_door=bal)
            if bal:
                for f in (F2, F3, F4):
                    balcony(B, w, (a + b) / 2, f)
        r = w.back(0.12)
        ops = []
        for k, (a, b) in enumerate(bays):
            m = (a + b) / 2
            ops.append((m - 1.2, m + 1.2, F4 + 0.06, F4 + 2.36) if k in balconies else (m - 1.15, m + 1.15, F4 + 0.78, F4 + 2.36))
        r.holes(B.Board, 0, r.L, F4, RF, ops, reveal=0.08, col=CREAM_LAP, grime=False)
        for k, o in enumerate(ops):
            unit_window(B, r, *o, balcony_door=k in balconies)
        w.b(B.Metal, -0.02, w.L + 0.02, F4 - 0.05, F4 + 0.03, -0.26, 0.05, BRONZE, bottom=True)

    def base_wall(w, shops, rooms, bays, z_top=None):
        """Ground floor: split-face block to CM, brick above, with the siding-bay openings cut through to F4."""
        cm = [(a, b, fl, CM, "lr") for a, b in shops]
        br = [(a, b, CM, fl + 3.02, "lrt") for a, b in shops] + [(a, b, CM + 0.08, fl + 3.0) for a, b in rooms]
        br += [(a, b, SP, F4, "lrb") for a, b in bays]
        w.holes(B.Block, 0, w.L, base, CM, cm, reveal=0.25, col=CMU)
        w.holes(B.Brick, 0, w.L, CM, F4, br, reveal=0.25, col=APT_BRICK, grime=False)
        prev = 0.0                                        # rowlock course over the block
        for a, b in sorted(shops) + [(w.L, w.L)]:
            w.b(B.Brick, prev, a, CM - 0.03, CM + 0.08, 0, 0.035, mul(APT_BRICK, 0.85), bottom=True)
            prev = b
        for a, b in rooms:
            unit_window(B, w, a, b, CM + 0.08, fl + 3.0)
        for a, b in zip([0.0] + [q for _, q in bays], [p for p, _ in bays] + [w.L]):
            if b - a > 1.0:                               # slender brick pilaster strip on each pier
                w.b(B.Brick, (a + b) / 2 - 0.30, (a + b) / 2 + 0.30, fl + 3.35, F4 - 0.05, 0, 0.055, APT_BRICK, top=False)

    def shopfront(w, a, b, door_at=None):
        """Aluminium storefront with brick bulkhead, rowlock sill and double doors."""
        r, n = 0.16, max(2, round((b - a) / 1.45))
        du = (b - a) / n
        for i in range(n):
            p, q = a + i * du, a + (i + 1) * du
            if i == door_at:
                continue
            w.b(B.Brick, p, q, fl - 0.1, fl + 0.34, -0.25, -0.03, mul(APT_BRICK, 0.9), ends=False)
            w.b(B.Brick, p, q, fl + 0.34, fl + 0.42, -0.25, 0.03, mul(APT_BRICK, 0.8), ends=False, bottom=True)
            glazing(B, w, p, q, fl + 0.42, fl + 3.02, ALU, fl + 2.28, d=-r)
        if door_at is not None:
            p = a + door_at * du
            door(B, w, p, p + du, fl, fl + 3.02, ALU, ALU, head=fl + 2.25, leaves=2, d=-r)

    # --- SE Division St front: four bays between brick piers (u = metres east of the 37th Ave corner) ---
    bays = [(2.30, 6.90), (8.20, 12.60), (13.90, 18.30), (19.60, 24.00)]
    base_wall(S, bays, [], bays)
    upper_bays(S, bays, range(4))
    shopfront(S, *bays[0])
    shopfront(S, *bays[1], door_at=1)
    shopfront(S, *bays[2])
    a, b = bays[3]                                        # Pinolo's recessed entry, 3707
    recess(B, S, a, b, fl, fl + 3.02, 0.25, 1.0, B.Brick, mul(APT_BRICK, 0.8))
    P = S.back(0.95, a, b)
    door(B, P, 1.35, 3.05, fl, fl + 3.02, ALU, ALU, head=fl + 2.25, leaves=2)
    for p, q in ((0.0, 1.35), (3.05, 4.4)):
        P.b(B.Brick, p, q, fl, fl + 0.42, -0.1, 0.06, mul(APT_BRICK, 0.9), ends=False)
        glazing(B, P, p, q, fl + 0.42, fl + 3.02, ALU, fl + 2.28)
        P.q(B.Signage, p + 0.05, q - 0.05, fl + 1.85, fl + 2.24, -0.088, WHITE, B.sub("VALANCE", 0, 0, 0.4, 1))
    P.q(B.Signage, 1.85, 2.55, fl + 2.46, fl + 2.76, -0.085, WHITE, B.sub("N3707"))
    S.q(B.Signage, bays[2][0] + 0.1, bays[2][1] - 0.1, fl + 1.80, fl + 2.24, -0.15, WHITE, B.sub("VALANCE"))
    B.floor(S.p(a, 0)[0], S.p(b, 0)[0], pts[12][1] - 0.95, pts[12][1], fl)
    for a, b in bays:
        steel_canopy(B, S, a - 0.05, b + 0.05, fl + 3.02)
    blade(B, S.p(18.95, fl + 2.60, 0.62), S.n, UP, 0.42, 0.36, 0.05, "PINOLO", PINOLO_RED)
    B.bar(S.p(18.95, fl + 3.0, 0.0), S.p(18.95, fl + 3.0, 1.1), 0.02, INK)
    S.b(B.Signage, 3.1, 6.1, fl + 3.30, fl + 3.66, 0.0, 1.47, WHITE, ends=False, top=False, uv=B.sub("COLLAGE"))
    for u in (1.3, 7.55, 13.25, 18.95, 24.55):            # cylinder wall sconces
        B.cyl(B.Metal, S.p(u, fl + 2.95, 0.12), S.p(u, fl + 3.25, 0.12), 0.06, 0.06, 5, BRONZE)
        B.cyl(B.Signage, S.p(u, fl + 2.93, 0.12), S.p(u, fl + 2.95, 0.12), 0.05, 0.05, 6, WHITE, cap_top=False, cap_bot=True, uv_box=B.sub("WARM"))
    for u in (24.45, 24.72):                              # paired white service conduits
        B.bar(S.p(u, fl + 3.3, 0.09), S.p(u, F3 + 1.7, 0.09), 0.045, WARM_WHITE, 6)
        B.box(B.Metal, S.p(u, fl + 3.25, 0.09), (0.16, 0.34, 0.12), GALV)

    # --- SE 37th Ave side (context): same rhythm, Collage's shop windows wrap the corner ---
    bw2 = [(1.20, 5.60), (6.90, 11.30), (12.60, 17.00), (18.30, 22.70), (24.00, 28.40)]
    base_wall(W2, bw2[3:], [((a + b) / 2 - 1.15, (a + b) / 2 + 1.15) for a, b in bw2[:3]], bw2)
    upper_bays(W2, bw2)
    for a, b in bw2[3:]:
        shopfront(W2, a, b)
        steel_canopy(B, W2, a - 0.05, b + 0.05, fl + 3.02, 1.2, 0)
    bw1 = [(1.10, 5.30), (6.60, 10.80), (12.10, 16.30), (17.60, 21.80), (23.10, 27.30)]
    base_wall(W1, [], [((a + b) / 2 - 1.15, (a + b) / 2 + 1.15) for a, b in bw1], bw1)
    upper_bays(W1, bw1)
    bn = [(1.00, 5.20), (6.60, 10.80), (11.20, 15.40), (16.80, 21.00)]
    base_wall(edges["N"], [], [((a + b) / 2 - 1.15, (a + b) / 2 + 1.15) for a, b in bn], bn)
    upper_bays(edges["N"], bn)

    # --- entry court on 37th Ave and the lap-sided east walls ---
    def lap_wall(w, groups, floors, low=SIDE_LAP):
        ops = [(u - 1.0, u + 1.0, f + 0.78, f + 2.30) for f in floors if f < F4 for u in groups]
        w.holes(B.Board, 0, w.L, base, F4, ops, reveal=0.08, col=low)
        hi = [(u - 1.0, u + 1.0, F4 + 0.78, F4 + 2.30) for u in groups if F4 in floors]
        w.holes(B.Board, 0, w.L, F4, RF, hi, reveal=0.08, col=CREAM_LAP, grime=False)
        for o in ops + hi:
            unit_window(B, w, *o)

    lap_wall(edges["E3"], (4.0, 10.5, 17.0, 23.5), (fl, F2, F3, F4))
    lap_wall(edges["E2"], (3.0, 6.7), (F2, F3, F4))
    lap_wall(edges["E1"], (3.5,), (F2, F3, F4))
    lap_wall(edges["E0"], (), ())
    for k in ("step_s", "step_a", "step_b"):
        lap_wall(edges[k], (), ())
    lap_wall(edges["court_n"], (3.6,), (F2, F3, F4), KHAKI)
    lap_wall(edges["court_s"], (3.6,), (F2, F3, F4), KHAKI)
    c = edges["court_back"]
    fc = walk(-250.5, 607.9) + 0.04
    c.holes(B.Board, 0, c.L, base, F4, [(1.0, 3.07, fc, fc + 2.9)], reveal=0.16, col=KHAKI)
    c.q(B.Board, 0, c.L, F4, RF, 0.0, CREAM_LAP)
    door(B, c, 1.0, 3.07, fc, fc + 2.9, ALU, ALU, head=fc + 2.25, leaves=2)
    c.q(B.Signage, 1.0, 3.07, fc, fc + 2.9, -0.9, WHITE, B.sub("IN_LOBBY", 0.2, 0, 0.6, 1))
    c.q(B.Signage, 1.6, 2.47, fc + 3.35, fc + 3.65, 0.012, WHITE, B.sub("N2450"))
    steel_canopy(B, c, 0.6, 3.47, fc + 3.0, 1.3, 5)
    B.drape(B.Concrete, -254.3, -247.0, 605.95, 609.88, WALK_LIFT, 2.5, PAVING)
    for x in (-252.9, -250.6):
        for z in (606.5, 609.3):
            y = walk(x, z)
            B.box(B.Concrete, (x, y + 0.2, z), (1.5, 0.5, 0.6), CONCRETE_C, skip="b")
            B.shrub(x, y + 0.42, z, 0.5, 0.6, mul(LEAF, B.rng.uniform(0.9, 1.2)))
            B.prop(x, z, y, (1.5, 0.9, 0.6))

    # --- roof: membrane, low parapet, cantilevered front wing, plant from the 2024 orthophoto ---
    DECK = RF - 0.35
    B.poly_flat(B.Roof, pts, DECK, MEMBRANE)
    for w in edges.values():
        w.b(B.Metal, -0.03, w.L + 0.03, RF - 0.03, RF + 0.05, -0.28, 0.06, BRONZE)
        B.face_to(B.Concrete, [w.p(0, DECK, -0.26), w.p(w.L, DECK, -0.26), w.p(w.L, RF, -0.26), w.p(0, RF, -0.26)], vscl(w.n, -1.0), WARM_WHITE)
    for d0, d1, v0, v1 in ((-1.6, 1.55, RF + 0.06, RF + 0.50),):
        A = lambda u, d, lo: S.p(u, (v0 + (v1 - v0) * (d - d0) / (d1 - d0)) + (0.0 if lo else 0.34), d)
        a, b = -0.55, S.L + 0.20
        B.face_to(B.Metal, [A(a, d0, 1), A(b, d0, 1), A(b, d1, 1), A(a, d1, 1)], DOWN, BRONZE)
        B.face_to(B.Roof, [A(a, d0, 0), A(b, d0, 0), A(b, d1, 0), A(a, d1, 0)], UP, MEMBRANE)
        B.face_to(B.Metal, [A(a, d1, 1), A(b, d1, 1), A(b, d1, 0), A(a, d1, 0)], S.n, BRONZE)
        B.face_to(B.Metal, [A(a, d0, 1), A(b, d0, 1), A(b, d0, 0), A(a, d0, 0)], vscl(S.n, -1), BRONZE)
        for u, s in ((a, -1), (b, 1)):
            B.face_to(B.Metal, [A(u, d0, 1), A(u, d1, 1), A(u, d1, 0), A(u, d0, 0)], vscl(S.u, s), BRONZE)
        S.q(B.Board, 0, S.L, RF - 0.05, RF + 0.30, -0.12, CREAM_LAP)
    for x, z, sx, sz, h in ((-240.9, 628.6, 2.2, 1.6, 1.3), (-236.4, 626.9, 1.9, 1.3, 1.0), (-240.6, 631.3, 1.4, 1.0, 0.8), (-243.4, 631.2, 1.2, 1.0, 0.8)):
        hvac(B, x, z, DECK, sx, sz, h)
    B.box(B.Metal, (-238.6, DECK + 0.4, 628.9), (2.4, 0.4, 0.5), GALV, skip="b")
    B.box(B.Board, (-240.0, DECK + 1.2, 611.5), (2.4, 2.4, 3.0), SIDE_LAP, skip="b")     # stair and lift overrun
    B.slab(B.Roof, -241.3, -238.7, 609.9, 613.1, DECK + 2.44, MEMBRANE)
    skylight(B, -239.0, 590.9, DECK, 2.0)
    for x0, x1, z0, z1 in ((-242.1, -241.5, 592.2, 628.0), (-242.1, -237.6, 591.6, 592.2)):
        B.slab(B.Roof, x0, x1, z0, z1, DECK + 0.02, srgb(176, 178, 176))                 # walkway pads
    for x, z in ((-250.6, 581.0), (-250.9, 595.0), (-251.0, 602.6), (-240.0, 591.0 + 9), (-251.5, 611.9), (-251.6, 619.7), (-251.9, 635.9), (-243.1, 633.8), (-240.9, 636.6)):
        B.cyl(B.Metal, (x, DECK, z), (x, DECK + 0.45, z), 0.16, 0.16, 7, GALV)

    # --- lit shops ---
    interior(B, S, 0.3, 13.3, fl, fl + 3.4, 6.0, ["IN_COLLAGE", "IN_COLLAGE"], side=srgb(240, 236, 226), floor_col=srgb(150, 140, 128))
    interior(B, W2, 18.0, W2.L - 6.02, fl, fl + 3.4, 5.0, ["IN_COLLAGE"], side=srgb(240, 236, 226), floor_col=srgb(150, 140, 128))
    interior(B, S, 13.4, 24.7, fl, fl + 3.4, 6.0, ["IN_GELATO", "IN_GELATO"], d0=1.1, side=srgb(236, 222, 190), floor_col=srgb(128, 116, 104))
    for i, u in enumerate((3.2, 5.6, 9.2)):    # Collage paper racks and work tables
        S.b(B.Board, u - 0.55, u + 0.55, fl, fl + 0.9, -2.6, -1.9, srgb(226, 222, 214))
        for k in range(4):
            S.b(B.Concrete, u - 0.5 + k * 0.26, u - 0.3 + k * 0.26, fl + 0.9, fl + 1.02 + 0.07 * ((i + k) % 3), -2.5, -2.05, [srgb(226, 72, 96), srgb(64, 150, 196), srgb(246, 196, 60), srgb(112, 176, 92)][(i + k) % 4])
    S.b(B.Concrete, 20.3, 23.4, fl, fl + 0.82, -3.3, -2.4, srgb(246, 228, 180))           # gelato case
    S.q(B.Signage, 20.3, 23.4, fl + 0.05, fl + 1.24, -2.39, WHITE, B.sub("CASE"))
    S.b(B.Glass, 20.3, 23.4, fl + 0.82, fl + 1.28, -3.3, -2.42, GLASS)
    for i in range(7):                                    # drop-light cluster over the counter
        u, h = 20.6 + i * 0.41, fl + 2.1 + 0.22 * ((i * 5) % 4)
        B.bar(S.p(u, fl + 3.4, -2.8), S.p(u, h, -2.8), 0.006, CHROME, 3)
        B.sphere(B.Signage, S.p(u, h, -2.8), 0.045, 5, 2, WHITE, B.sub("WARM"))

    # --- sidewalk: Pinolo's menu boards, red bistro sets, olive pots, A-frame; Collage's sandwich board ---
    for u, key in ((20.35, "BOARD1"), (23.15, "BOARD2")):
        q = S.p(u, 0, 0.55)
        y = walk(q[0], q[2])
        for du in (-0.24, 0.24):
            B.bar(S.p(u + du, y, 0.53), S.p(u + du, fl + 3.02, 0.53), 0.016, srgb(96, 68, 54), 4)
        S.b(B.Metal, u - 0.29, u + 0.29, y + 1.0, y + 2.15, 0.55, 0.575, CREAM, bottom=True)
        S.q(B.Signage, u - 0.28, u + 0.28, y + 1.01, y + 2.14, 0.58, WHITE, B.sub(key))
        B.pole(q[0], q[2], y, 2.2, 0.5)
    for u in (20.2, 23.45):
        q = S.p(u, 0, -0.42)
        planter(B, q[0], q[2], fl, 0.19, 0.27, 0.45, TERRACOTTA, None)
        B.bar((q[0], fl + 0.4, q[2]), (q[0], fl + 1.1, q[2]), 0.025, srgb(110, 90, 66), 5)
        B.shrub(q[0], fl + 1.0, q[2], 0.34, 0.95, srgb(122, 138, 102))
    for u, yaw in ((18.3, 0.1), (16.0, -0.15), (24.5, 0.05)):
        q = S.p(u, 0, 1.05)
        bistro(B, q[0], q[2], yaw)
    q = S.p(23.9, 0, 1.0)
    a_frame(B, q[0] - 1.0, q[2] + 0.15, 0.35, "AFRAME", srgb(150, 84, 48))
    for u in (4.2, 9.6):
        q = S.p(u, 0, 1.6)
        B.box(B.Concrete, (q[0], walk(q[0], q[2]) + 0.22, q[2]), (1.3, 0.52, 0.5), CONCRETE_C, skip="b")
        B.shrub(q[0], walk(q[0], q[2]) + 0.42, q[2], 0.42, 0.55, srgb(146, 96, 62))
        B.prop(q[0], q[2], walk(q[0], q[2]), (1.3, 0.9, 0.5))

    xw, xe = pts[10][0], pts[13][0]
    B.solid(xw, S.p(19.6, 0)[0], bot, RF, pts[12][1] - 1.0, pts[12][1])
    B.solid(S.p(24.0, 0)[0], xe, bot, RF, pts[12][1] - 1.0, pts[12][1])
    B.solid(xw, pts[1][0], bot, RF, pts[11][1], pts[12][1] - 1.0)
    B.solid(pts[1][0], xe, bot, RF, pts[0][1], pts[12][1] - 1.0)
    B.solid(pts[9][0], pts[3][0], bot, RF, pts[4][1], pts[11][1])
    B.solid(pts[7][0], pts[6][0], bot, RF, pts[6][1], pts[8][1])
    return g


def build_harlow(B, pts, bot):
    B.set_obj("Harlow")
    SW, SE, NE, NW = pts
    S, E, N, Wt = Wall(B, SW, SE), Wall(B, SE, NE), Wall(B, NE, NW), Wall(B, NW, SW)
    g = walk(-224.7, 640.0)
    fl, MEZ, EAVE, T = g + 0.46, g + 3.45, g + 6.45, g + 7.85
    base, DECK = g - 0.25, T - 0.45
    skirt(B, pts, bot, base + 0.1)

    # --- Division St front (u = metres east of the southwest corner) ---
    shop0, head = 1.18, g + 3.05
    S.holes(B.Board, 0, shop0, base, MEZ, [(0.16, 1.02, g + 0.06, g + 2.15)], reveal=0.12, col=COAL)
    door(B, S, 0.16, 1.02, g + 0.06, g + 2.15, COAL, COAL, d=-0.08)
    S.b(B.Metal, 0.0, shop0, g + 2.40, g + 2.52, 0.0, 0.55, CHARCOAL, bottom=True)
    wins, ent = [(1.40, 3.38), (5.82, 8.07)], (3.58, 5.60)
    S.holes(B.Concrete, shop0, S.L, base, MEZ, [(a, b, g + 0.78, head) for a, b in wins] + [(*ent, fl, head)], reveal=0.14, col=SKY)
    for a, b in wins:
        glazing(B, S, a, b, g + 0.78, head, BRONZE, g + 2.12, 3, 1)
        S.b(B.Concrete, a - 0.06, b + 0.06, g + 0.68, g + 0.78, 0, 0.07, SKY, bottom=True)
        S.b(B.Concrete, a, b, g + 0.16, g + 0.20, 0, 0.03, mul(SKY, 0.85))
    for u in (shop0 + 0.1, 3.48, 5.71, 8.38):             # fluted pilaster strips
        S.b(B.Concrete, u - 0.09, u + 0.09, base, MEZ, 0, 0.05, SKY)
    S.b(B.Concrete, shop0, S.L, g + 3.12, g + 3.28, 0, 0.09, SKY, bottom=True)
    a, b = ent                                            # splayed entry with glazed side and timber door
    D = 1.15
    for p, q, want in ((S.p(a, 0, -0.14), S.p(a + 0.55, 0, -D), vadd(S.u, S.n)), (S.p(b, 0, -0.14), S.p(b - 0.30, 0, -D), vsub(S.n, S.u))):
        ring = lambda v0, v1: [(p[0], v0, p[2]), (q[0], v0, q[2]), (q[0], v1, q[2]), (p[0], v1, p[2])]
        B.face_to(B.Concrete, ring(fl, g + 0.95), want, SKY)
        B.face_to(B.Glass, ring(g + 0.95, head - 0.15), want, GLASS)
        B.face_to(B.Concrete, ring(head - 0.15, head), want, SKY)
    B.face_to(B.Concrete, [S.p(a, fl, 0.0), S.p(b, fl, 0.0), S.p(b - 0.3, fl, -D), S.p(a + 0.55, fl, -D)], UP, PAVING)
    B.face_to(B.Concrete, [S.p(a, head, 0.0), S.p(b, head, 0.0), S.p(b - 0.3, head, -D), S.p(a + 0.55, head, -D)], DOWN, mul(SKY, 0.8))
    K = S.back(D, a + 0.55, b - 0.30)
    K.q(B.Concrete, 0, 0.15, fl, head, 0.0, SKY)
    K.q(B.Concrete, 1.06, K.L, fl, head, 0.0, SKY)
    K.q(B.Concrete, 0.15, 1.06, fl + 2.2, head, 0.0, SKY)
    door(B, K, 0.15, 1.06, fl, fl + 2.2, srgb(140, 88, 50), srgb(112, 68, 40), d=-0.03)
    K.q(B.Signage, 0.42, 0.80, fl + 1.25, fl + 1.65, 0.0, WHITE, B.sub("HDOOR"))
    for i in (1, 2):                                      # two risers up from the sidewalk
        S.b(B.Concrete, a, b, base, fl - i * 0.155, 0.0 if i == 1 else 0.28, i * 0.28, PAVING)
    B.floor(S.p(a, 0)[0], S.p(b, 0)[0], SW[1] - D, SW[1], fl)
    for u in (a + 0.06, b - 0.06):
        B.bar(S.p(u, g, 0.60), S.p(u, g + 0.92, 0.60), 0.02, INK, 5); B.bar(S.p(u, g + 0.92, 0.60), S.p(u, fl + 0.92, -0.1), 0.02, INK, 5)
    S.q(B.Signage, 6.55, 7.35, g + 2.48, g + 2.80, -0.085, WHITE, B.sub("OPEN"))

    # second floor: lap siding at the west, two splayed bay windows with panelled aprons
    S.q(B.Board, 0, S.L, MEZ, EAVE + 0.25, 0.0, COAL)
    for a, b in ((1.40, 4.24), (5.02, 7.95)):
        v0, v1, s0, s1, D = MEZ + 0.12, EAVE, g + 4.40, g + 6.12, 0.62
        plan = [(a, 0.0), (a + 0.72, D), (b - 0.72, D), (b, 0.0)]
        for (ua, da), (ub, db) in zip(plan, plan[1:]):
            p, q = S.p(ua, 0, da), S.p(ub, 0, db)
            w = Wall(B, (p[0], p[2]), (q[0], q[2]))
            m = 0.13
            w.holes(B.Concrete, 0, w.L, v0, v1, [(m, w.L - m, s0, s1)], reveal=0.08, col=COAL, grime=False)
            glazing(B, w, m, w.L - m, s0, s1, BRONZE, s0 + 0.52, d=-0.06)
            w.q(B.Signage, m, w.L - m, s0, s1, -0.085, WHITE, B.sub(B.rng.choice(APT_ROOMS)))
            w.b(B.Concrete, m, w.L - m, v0 + 0.16, s0 - 0.14, 0, 0.03, mul(COAL, 1.7), bottom=True)
            w.b(B.Concrete, 0.02, w.L - 0.02, s0 - 0.07, s0, 0, 0.05, COAL, bottom=True)
        B.face_to(B.Concrete, [S.p(u, v0, d) for u, d in plan], DOWN, COAL)
    S.b(B.Concrete, 4.42, 4.84, MEZ + 0.35, EAVE - 0.3, 0, 0.03, mul(COAL, 1.7), bottom=True)
    S.b(B.Concrete, -0.02, S.L + 0.02, MEZ - 0.04, MEZ + 0.12, 0, 0.10, COAL, bottom=True)
    # shingled pent roof with teal soffit, returned at both ends, and the lap-sided parapet above it
    rows = 4
    for i in range(rows):
        t0, t1 = i / rows, (i + 1) / rows
        r = lambda t, lip=0.0: (EAVE + 0.16 + 0.78 * t + lip, 1.15 * (1 - t))
        (va, da), (vb, db) = r(t0, 0.02 if i else 0.0), r(t1 + (0.05 if i < rows - 1 else 0.0))
        B.face_to(B.Board, [S.p(-0.35, va, da), S.p(S.L + 0.55, va, da), S.p(S.L + 0.55, vb, db), S.p(-0.35, vb, db)], vadd(S.n, UP), mul(SHINGLE, B.rng.uniform(0.85, 1.15)))
    S.b(B.Metal, -0.35, S.L + 0.55, EAVE + 0.02, EAVE + 0.17, 1.12, 1.18, COAL, bottom=True)
    B.face_to(B.Board, [S.p(-0.35, EAVE + 0.03, 1.15), S.p(S.L + 0.55, EAVE + 0.03, 1.15), S.p(S.L + 0.55, EAVE + 0.03, 0), S.p(-0.35, EAVE + 0.03, 0)], DOWN, TEAL_SOFFIT)
    for u, s in ((-0.35, -1), (S.L + 0.55, 1)):
        B.face_to(B.Board, [S.p(u, EAVE + 0.03, 1.15), S.p(u, EAVE + 0.16, 1.15), S.p(u, EAVE + 0.94, 0), S.p(u, EAVE + 0.03, 0)], vscl(S.u, s), COAL)
    S.q(B.Board, 0, S.L, EAVE + 0.25, T, 0.0, SIDE_LAP)
    c = S.p(4.63, g + 3.72, 0.98)
    blade(B, c, S.n, UP, 0.78, 0.33, 0.26, "HARLOW", INK)
    B.bar(vadd(c, (0, 0.33, 0)), S.p(4.63, EAVE, 0.15), 0.012, INK, 4)

    # --- side and rear walls, parapet, roof ---
    E.q(B.Board, 0, E.L, base, MEZ, 0.0, SKY, grime=True)
    e_ops = [(5.0, 6.1, g + 4.5, g + 5.9), (10.0, 11.1, g + 4.5, g + 5.9)]
    E.holes(B.Board, 0, E.L, MEZ, T, e_ops, reveal=0.08, col=SIDE_LAP, grime=False)
    N.holes(B.Board, 0, N.L, base, T, [(1.0, 2.9, fl, fl + 2.25), (4.4, 7.4, fl + 0.8, fl + 2.2), (1.5, 2.6, g + 4.5, g + 5.9), (5.6, 6.7, g + 4.5, g + 5.9)], reveal=0.08, col=SIDE_LAP)
    Wt.q(B.Board, 0, Wt.L, base, T, 0.0, SIDE_LAP, grime=True)
    for o in e_ops:
        unit_window(B, E, *o, mull=0)
    for o in ((1.5, 2.6, g + 4.5, g + 5.9), (5.6, 6.7, g + 4.5, g + 5.9)):
        unit_window(B, N, *o, mull=0)
    door(B, N, 1.0, 2.9, fl, fl + 2.25, INK, INK, leaves=2, d=-0.05)
    glazing(B, N, 4.4, 7.4, fl + 0.8, fl + 2.2, INK, None, 1, 3, d=-0.05, back=B.sub("IN_HARLOW", 0.1, 0.2, 0.9, 0.9))
    N.b(B.Concrete, 0.7, 3.2, base, fl - 0.03, 0, 1.2, PAVING); N.b(B.Concrete, 0.7, 3.2, base, fl - 0.2, 1.2, 1.5, PAVING)
    q0, q1 = N.p(0.7, 0), N.p(3.2, 0)
    B.floor(q0[0], q1[0], NE[1] - 1.2, NE[1], fl - 0.03)
    for u in (1.1, 1.45, 1.8):                            # service conduits and meters down the alley wall
        B.bar(E.p(u, g + 1.6, 0.06), E.p(u, g + 5.6, 0.06), 0.03, SKY, 5)
    E.b(B.Metal, 1.0, 2.0, g + 0.7, g + 1.65, 0, 0.22, GALV, bottom=True)
    for w in (S, E, N, Wt):
        w.b(B.Metal, -0.02, w.L + 0.02, T - 0.02, T + 0.05, -0.22, 0.05, CHARCOAL)
        B.face_to(B.Concrete, [w.p(0, DECK, -0.20), w.p(w.L, DECK, -0.20), w.p(w.L, T, -0.20), w.p(0, T, -0.20)], vscl(w.n, -1.0), WARM_WHITE)
    B.poly_flat(B.Roof, pts, DECK, MEMBRANE)
    skylight(B, -225.6, 628.0, DECK, 0.9)
    roof_fan(B, -221.8, 628.3, DECK, 0.34); roof_fan(B, -221.8, 630.6, DECK, 0.34)
    B.box(B.Metal, (-223.3, DECK + 0.35, 630.2), (2.6, 0.35, 0.5), GALV, skip="b")
    interior(B, S, 1.25, 8.6, fl, g + 3.35, 6.0, ["IN_HARLOW"], side=srgb(224, 226, 214), floor_col=srgb(150, 118, 84), d0=1.25)
    for u in (2.1, 2.9, 6.3, 7.5):
        S.b(B.Board, u - 0.3, u + 0.3, fl + 0.72, fl + 0.76, -2.1, -1.5, srgb(196, 150, 98))
        B.cyl(B.Metal, S.p(u, fl, -1.8), S.p(u, fl + 0.72, -1.8), 0.035, 0.035, 5, INK, cap_top=False)
        B.sphere(B.Signage, S.p(u, fl + 2.1, -1.8), 0.10, 6, 3, WHITE, B.sub("WARM"))

    for u in (3.25, 5.95):                                # potted windmill palms either side of the steps
        q = S.p(u, 0, 0.75)
        y = walk(q[0], q[2])
        planter(B, q[0], q[2], y, 0.22, 0.36, 0.72, srgb(74, 72, 78), None)
        top = (q[0], y + 2.15, q[2])
        B.cyl(B.Garden, (q[0], y + 0.6, q[2]), top, 0.12, 0.10, 7, srgb(112, 88, 62), cap_top=False)
        for i in range(13):
            a, e = i * 2.4, 0.9 - 1.3 * ((i * 7) % 13) / 13
            h = (math.cos(a), math.sin(a))
            s = (-h[1] * 0.17, 0, h[0] * 0.17)
            m = vadd(top, (h[0] * 0.42, 0.42 * e + 0.12, h[1] * 0.42))
            t = vadd(m, (h[0] * 0.34, 0.20 * e - 0.20, h[1] * 0.34))
            n = vscl(s, 0.35)
            col = mul(srgb(112, 146, 66), B.rng.uniform(0.8, 1.25))
            B.two_sided(B.Garden, [vsub(top, vscl(s, 0.1)), vadd(top, vscl(s, 0.1)), vadd(m, s), vsub(m, s)], col)
            B.two_sided(B.Garden, [vsub(m, s), vadd(m, s), vadd(t, n), vsub(t, n)], col)
    for u in (1.55, 7.75):
        q = S.p(u, 0, 0.5)
        planter(B, q[0], q[2], walk(q[0], q[2]), 0.17, 0.26, 0.42, TERRACOTTA, srgb(138, 156, 62), 0.36, 0.85)
    B.solid(SW[0], SE[0], bot, T, NE[1], SW[1] - 1.2)
    B.solid(SW[0], S.p(3.58, 0)[0], bot, T, SW[1] - 1.2, SW[1])
    B.solid(S.p(5.60, 0)[0], SE[0], bot, T, SW[1] - 1.2, SW[1])
    return g


def hip_roof(B, x0, x1, z0, z1, ye, yr, axis, col, gable=False, over=0.5, courses=4):
    """Shingled hip (or gable) roof in stepped courses with fascia and soffit; ridge runs along `axis`."""
    x0, x1, z0, z1 = x0 - over, x1 + over, z0 - over, z1 + over
    half = ((z1 - z0) if axis == "x" else (x1 - x0)) / 2
    run = 0.0 if gable else half
    def ring(t, lift=0.0):
        k, r, y = half * t, run * t, ye + (yr - ye) * t + lift
        ax, az = (r, k) if axis == "x" else (k, r)
        return [(x0 + ax, y, z1 - az), (x1 - ax, y, z1 - az), (x1 - ax, y, z0 + az), (x0 + ax, y, z0 + az)]
    wants = [(0, 1, 1), (1, 1, 0), (0, 1, -1), (-1, 1, 0)]
    for c in range(courses):
        A, C = ring(c / courses, 0.03 if c else 0.0), ring((c + 1) / courses + (0.05 if c < courses - 1 else 0.0))
        for i in range(4):
            j = (i + 1) % 4
            if gable and (i % 2 == 1) == (axis == "x"):
                continue
            P = [A[i], A[j], C[j], C[i]]
            if vlen(vsub(C[i], C[j])) < 1e-3:
                P = P[:3]
            B.face_to(B.Board, P, wants[i], mul(col, B.rng.uniform(0.84, 1.16)))
    E0 = ring(0.0)
    for i in range(4):
        j = (i + 1) % 4
        if gable and (i % 2 == 1) == (axis == "x"):
            continue
        want = (wants[i][0], 0, wants[i][2])
        B.face_to(B.Metal, [vsub(E0[i], (0, 0.18, 0)), vsub(E0[j], (0, 0.18, 0)), E0[j], E0[i]], want, srgb(70, 54, 46))
    B.face_to(B.Board, [vsub(p, (0, 0.17, 0)) for p in E0], DOWN, srgb(150, 130, 108))


def build_field_trip(B, shop, house, bot):
    B.set_obj("FieldTrip")
    g = walk(-212, 640.0)
    fl, EV = g + 0.28, g + 2.75
    base = g - 0.35
    skirt(B, shop, bot, base + 0.1); skirt(B, house, bot, base + 0.1)
    # shop ring: NE, inner corner, wing NE, wing NW, SW, SE
    ring = shop
    n = len(ring)
    for i in range(n):
        w = Wall(B, ring[i], ring[(i + 1) % n])
        ops = []
        if i == n - 2:                                    # Division St front: two display windows and the door
            ops = [(0.9, 3.9, g + 1.0, g + 2.4), (4.7, 5.7, fl, g + 2.42), (6.5, 10.5, g + 1.0, g + 2.4)]
        elif i == 2:
            ops = [(1.0, 2.0, fl, fl + 2.1), (3.0, 4.8, g + 1.1, g + 2.3)]
        elif i == 3:
            ops = [(2.0, 3.6, g + 1.1, g + 2.3), (7.5, 9.5, g + 1.1, g + 2.3)]
        elif i == n - 1:
            ops = [(2.2, 4.2, g + 1.1, g + 2.3)]
        w.holes(B.Board, 0, w.L, g + 0.92, EV, [(a, b, max(v0, g + 0.92), v1, "lrt" if v0 < g + 0.92 else "lrtb") for a, b, v0, v1 in ops], reveal=0.10, col=TRIP_WALL, grime=False)
        w.holes(B.Block, 0, w.L, base, g + 0.92, [(a, b, v0, g + 0.92, "lr") for a, b, v0, v1 in ops if v0 < g + 0.92], reveal=0.10, col=srgb(104, 100, 96))
        w.b(B.Concrete, 0, w.L, g + 0.90, g + 0.98, 0, 0.05, srgb(92, 86, 80), bottom=True) if i != n - 2 else None
        for a, b, v0, v1 in ops:
            if v0 == fl:
                door(B, w, a, b, v0, v1, srgb(52, 96, 92), INK, d=-0.06)
            else:
                glazing(B, w, a, b, v0, v1, INK, None, 1, max(1, round((b - a) / 1.3)), d=-0.06, back=None if i == n - 2 else B.sub("IN_TRIP", 0.1, 0.3, 0.6, 0.9))
                w.b(B.Concrete, a - 0.07, b + 0.07, v0 - 0.09, v0, 0, 0.07, INK, bottom=True)
    F = Wall(B, ring[n - 2], ring[n - 1])
    interior(B, F, 0.3, F.L - 0.3, fl, g + 2.7, 4.6, ["IN_TRIP", "IN_TRIP"], side=srgb(236, 230, 216), floor_col=srgb(156, 122, 86), d0=0.16)
    F.b(B.Board, 4.4, 6.0, base, fl - 0.02, 0, 1.0, srgb(150, 124, 98))
    B.floor(F.p(4.4, 0)[0], F.p(6.0, 0)[0], ring[n - 2][1], ring[n - 2][1] + 1.0, fl - 0.02)
    F.b(B.Metal, 6.9, 10.1, g + 2.46, g + 2.94, 0.0, 0.62, INK, bottom=True)
    F.q(B.Signage, 6.95, 10.05, g + 2.49, g + 2.91, 0.625, WHITE, B.sub("FIELD"))
    x0, x1, z0, zi, z1 = ring[4][0], ring[0][0], ring[2][1], ring[0][1], ring[4][1]
    hip_roof(B, x0, x1, zi, z1, EV + 0.15, g + 5.25, "x", TRIP_ROOF, over=0.55)
    hip_roof(B, x0, ring[1][0], z0, zi + 3.0, EV + 0.15, g + 5.05, "z", TRIP_ROOF, over=0.55)
    B.cyl(B.Metal, (-215.9, g + 4.2, 631.4), (-215.9, g + 5.7, 631.4), 0.13, 0.13, 7, GALV)
    B.solid(x0, x1, bot, g + 3.6, zi, z1); B.solid(x0, ring[1][0], bot, g + 3.6, z0, zi)
    for i in (1, 2, 3, 7, 8, 9):                          # yucca and grass strip along the front
        q = F.p(i * 1.05 + 0.3, 0, 0.5)
        B.shrub(q[0], walk(q[0], q[2]) - 0.05, q[2], 0.34, 0.5 + 0.1 * (i % 3), mul(srgb(142, 160, 112), B.rng.uniform(0.8, 1.2)), 5)

    # --- two-storey rear house (context) ---
    B.set_obj("RearHouse")
    h, base = walk(-210, 617), walk(-210, 617) - 0.35
    ev = h + 4.95
    m = len(house)
    for i in range(m):
        w = Wall(B, house[i], house[(i + 1) % m])
        ops = []
        if w.L > 6:
            k = max(1, int(w.L // 3.4))
            for v in (h + 0.95, h + 3.45):
                ops += [(w.L * (j + 0.5) / k - 0.55, w.L * (j + 0.5) / k + 0.55, v, v + 1.25) for j in range(k)]
        elif w.L > 4:
            ops = [(w.L / 2 - 1.0, w.L / 2 + 1.0, h + 0.15, h + 2.25), (w.L / 2 - 0.6, w.L / 2 + 0.6, h + 3.45, h + 4.6)]
        w.holes(B.Board, 0, w.L, base, ev, ops, reveal=0.08, col=HOUSE_WALL)
        for o in ops:
            unit_window(B, w, *o, mull=1 if o[1] - o[0] > 1.5 else 0)
    xs, zs = [p[0] for p in house], [p[1] for p in house]
    hx0, hx1, hz0, hz1 = min(xs), max(xs), min(zs), max(zs)
    top = h + 7.35
    zm, wx = house[4][1], house[5][0]                     # main body ends at the step; a lower gable covers the south wing
    for a, b, za, zb, t in ((hx0, hx1, hz0, zm, top), (wx, hx1, zm - 2.5, hz1, h + 6.45)):
        hip_roof(B, a, b, za, zb, ev + 0.1, t, "z", srgb(78, 78, 84), gable=True, over=0.40)
        for z, s in ((za - 0.37, -1), (zb + 0.37, 1)):
            B.face_to(B.Board, [(a - 0.36, ev + 0.02, z), (b + 0.36, ev + 0.02, z), ((a + b) / 2, t - 0.06, z)], (0, 0, s), HOUSE_WALL)
    for x, z, sx, sz in ((-209.0, 614.4, 3.4, 3.4), (-211.5, 620.2, 2.6, 2.0)):           # white flat-topped dormers
        B.box(B.Board, (x, h + 6.25, z), (sx, 1.9, sz), HOUSE_WALL, skip="bt")
        B.slab(B.Roof, x - sx / 2 - 0.15, x + sx / 2 + 0.15, z - sz / 2 - 0.15, z + sz / 2 + 0.15, h + 7.24, MEMBRANE)
        B.box(B.Metal, (x, h + 7.15, z), (sx + 0.3, 0.17, sz + 0.3), WARM_WHITE, skip="t")
    B.solid(hx0, hx1, bot, top - 0.8, hz0, hz1 - 2.05); B.solid(house[5][0], hx1, bot, top - 0.8, hz1 - 2.05, hz1)


def build_courtyard(B, shed, harlow, bot):
    """Dining patio behind Harlow and Field Trip: pavers, shade sail, festoon lights, picnic tables, planters, alley gate."""
    B.set_obj("Courtyard")
    B.drape(B.Concrete, -228.9, -214.7, 610.2, 622.55, WALK_LIFT, 3.0, srgb(198, 180, 160))
    B.drape(B.Concrete, -220.2, -217.75, 622.55, 639.3, WALK_LIFT, 3.4, PAVING)
    xs, zs = [p[0] for p in shed], [p[1] for p in shed]
    x0, x1, z0, z1 = min(xs), max(xs), min(zs), max(zs)
    y = walk((x0 + x1) / 2, (z0 + z1) / 2)
    skirt(B, shed, bot, y - 0.1)
    for i in range(len(shed)):                            # garden shed
        w = Wall(B, shed[i], shed[(i + 1) % len(shed)])
        ops = [(w.L / 2 - 0.8, w.L / 2 + 0.8, y + 0.03, y + 2.05)] if w.n[2] > 0.9 and w.L > 2.5 else []
        w.holes(B.Board, 0, w.L, y - 0.3, y + 2.5, ops, reveal=0.08, col=srgb(122, 96, 74))
        for o in ops:
            door(B, w, *o, srgb(64, 108, 104), INK, leaves=2, solid=True, d=-0.05)
    hip_roof(B, x0, x1, z0, z1, y + 2.55, y + 3.7, "z", srgb(92, 90, 92), gable=True, over=0.25, courses=3)
    for z, s in ((z0 - 0.02, -1), (z1 + 0.02, 1)):
        B.face_to(B.Board, [(x0 - 0.2, y + 2.48, z), (x1 + 0.2, y + 2.48, z), ((x0 + x1) / 2, y + 3.66, z)], (0, 0, s), srgb(122, 96, 74))
    B.solid(x0, x1, bot, y + 3.2, z0, z1)

    px = [(-228.35, 611.2), (-223.95, 611.2), (-228.35, 621.9), (-223.95, 621.9)]
    gy = walk(-226, 616.5)
    for (x, z), h in zip(px, (3.35, 2.75, 2.85, 3.35)):   # timber posts and tensioned shade sail
        B.box(B.Board, (x, walk(x, z) + h / 2 - 0.15, z), (0.14, h + 0.3, 0.14), CEDAR, skip="b")
        B.pole(x, z, walk(x, z), h, 0.2)
    k, rows = 6, []
    for j in range(k + 1):
        t, row = j / k, []
        for i in range(k + 1):
            s = i / k
            v = (3.35 * (1 - s) + 2.75 * s) * (1 - t) + (2.85 * (1 - s) + 3.35 * s) * t
            pinch = 0.5 * (math.sin(math.pi * t) * (1 - 2 * s), math.sin(math.pi * s) * (1 - 2 * t))[0], 0.5 * math.sin(math.pi * s) * (1 - 2 * t)
            row.append((-228.3 + 4.3 * s + pinch[0] * 0.7, gy + v - 0.28 * math.sin(math.pi * s) * math.sin(math.pi * t), 611.25 + 10.6 * t + pinch[1] * 0.7))
        rows.append(row)
    B.strip(B.Concrete, rows, SAIL, two=True)

    hy = walk(-224, 622.6)
    hooks = [(-228.35, gy + 3.25, 611.2), (-223.95, gy + 2.65, 611.2), (-220.5, hy + 3.7, 622.45), (-228.35, gy + 2.75, 621.9), (-223.95, gy + 3.25, 621.9), (-215.2, hy + 3.5, 622.3), (-215.2, hy + 3.4, 611.5), (-219.3, hy + 2.9, 616.3)]
    for a, b, c in ((0, 4, 11), (1, 3, 11), (1, 7, 5), (4, 7, 6), (7, 5, 7), (2, 6, 11)):
        lights_string(B, hooks[a], hooks[b], c, 0.30)
    for x, z in ((-215.2, 622.3), (-215.2, 611.5)):
        B.box(B.Board, (x, walk(x, z) + 1.75, z), (0.12, 3.7, 0.12), CEDAR, skip="b")
        B.pole(x, z, walk(x, z), 3.5, 0.2)
    lights_string(B, (-220.25, hy + 3.3, 637.9), (-217.75, hy + 2.7, 634.0), 6, 0.2)
    lights_string(B, (-220.25, hy + 3.3, 630.0), (-217.75, hy + 2.7, 634.0), 6, 0.2)
    lights_string(B, (-220.25, hy + 3.3, 630.0), (-217.75, hy + 2.7, 625.8), 6, 0.2)

    for x, z, yaw in ((-226.9, 613.2, 0.0), (-226.9, 616.6, 0.0), (-226.9, 620.0, 0.0), (-221.6, 618.9, 1.57), (-217.3, 613.4, 1.57), (-217.3, 617.4, 1.57)):
        picnic(B, x, z, yaw, CEDAR)
    for x, z, yaw in ((-224.6, 614.6, 1.3), (-224.6, 618.4, 1.7), (-217.4, 620.9, 0.3)):
        bistro(B, x, z, yaw, col=WARM_WHITE)
    for x, z, r in ((-228.4, 618.2, 0.5), (-228.4, 614.8, 0.5), (-223.2, 621.7, 0.45), (-219.4, 610.8, 0.5), (-215.5, 619.0, 0.45), (-215.5, 615.4, 0.45)):
        y = walk(x, z)
        B.box(B.Board, (x, y + 0.24, z), (0.8, 0.56, 0.8), srgb(128, 96, 68), skip="b")
        B.shrub(x, y + 0.45, z, r, 1.0 + B.rng.uniform(0, 0.7), mul(LEAF, B.rng.uniform(0.85, 1.4)))
        B.prop(x, z, y, (0.8, 1.2, 0.8))
    for xa, za, xb, zb in ((-228.9, 610.3, -223.6, 610.3), (-218.9, 610.3, -214.8, 610.3)):   # cedar fence on the north edge
        n = round(math.hypot(xb - xa, zb - za) / 0.66)
        for i in range(n):
            x = xa + (xb - xa) * (i + 0.5) / n
            B.box(B.Board, (x, walk(x, za) + 0.88, za), (0.63, 1.9, 0.04), mul(CEDAR, B.rng.uniform(0.75, 1.0)), skip="b")
        B.solid(xa, xb, walk(xa, za) - 0.2, walk(xa, za) + 1.85, za - 0.06, za + 0.06)
    y = walk(-219, 637.2)                                 # alley gate: block wing wall and steel mesh leaf
    B.box(B.Block, (-218.05, y + 0.75, 637.4), (0.20, 2.1, 3.2), srgb(110, 108, 106), skip="b")
    for x in (-220.1, -218.2):
        B.bar((x, y - 0.1, 636.6), (x, y + 1.95, 636.6), 0.03, INK)
    for v in (0.15, 1.05, 1.9):
        B.bar((-220.1, y + v, 636.6), (-218.2, y + v, 636.6), 0.02, INK)
    for i in range(1, 12):
        x = -220.1 + 1.9 * i / 12
        B.two_sided(B.Metal, [(x - 0.01, y + 0.15, 636.6), (x + 0.01, y + 0.15, 636.6), (x + 0.01, y + 1.9, 636.6), (x - 0.01, y + 1.9, 636.6)], INK)
    B.prop(-219.15, 636.6, y, (1.9, 1.95, 0.1))
    B.box(B.Metal, (-219.6, y + 0.55, 638.3), (0.62, 1.05, 0.72), srgb(36, 62, 50), skip="b")   # roll cart
    B.prop(-219.6, 638.3, y, (0.62, 1.08, 0.72))


def build_37th_plaza(fps):
    B = Block("PZ", 3701, PZ_ATLAS, {"Wood": "Board", "Plaster": "Concrete"})
    polys = [fps[k]["pts"] for k in (ID_APTS, ID_HARLOW, ID_SHED, ID_TRIP, ID_HOUSE)]
    md = min_dem_of(polys)
    bot = md - BURIAL_DEPTH
    build_apartments(B, polys[0], bot)
    build_harlow(B, polys[1], bot)
    build_field_trip(B, polys[3], polys[4], bot)
    build_courtyard(B, polys[2], polys[1], bot)
    return B, extent_of(polys), md


# =============================================================================
# 7. PURE NUMPY 2048 x 2048 PBR TEXTURES (TrueType glyphs rasterised here, no PIL)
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


def tex_brick(seed, rows, cols, spread=0.10, dark=0.0, joint=5.0, speckle=0.2, level=0.88):
    """Running-bond masonry, neutral-bright for vertex tinting. `dark` is the share of burnt units; also used for block."""
    rng = np.random.default_rng(seed)
    y, x = grid()
    rh, cw = TEX_RES / rows, TEX_RES / cols
    r = np.minimum((y // rh).astype(int), rows - 1)
    xs = (x + (r % 2) * cw / 2) % TEX_RES
    c = np.minimum((xs // cw).astype(int), cols - 1)
    tone = rng.uniform(1.0 - spread, 1.0 + spread, (rows, cols))
    tone = np.where(rng.random((rows, cols)) < dark, tone * 0.58, tone)[r, c]
    hue = rng.uniform(-0.04, 0.04, (rows, cols))[r, c]
    fine, mid = spectral(TEX_RES, 0.5, 40, seed=seed + 1), noise(seed + 2)
    mortar = np.clip(np.maximum(line(y, rh, joint), line(xs, cw, joint)) * 2.2, 0, 1)
    base = level * tone * (1.0 + speckle * (fine - 0.5) + 0.14 * (mid - 0.5))
    face = np.dstack([base * (1 + hue), base * 0.98, base * (0.96 - hue)])
    col = face * (1 - mortar[..., None]) + 0.70 * (0.92 + 0.2 * (fine[..., None] - 0.5)) * mortar[..., None]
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


def tex_plaster(seed):
    fine, mid = spectral(TEX_RES, 0.62, 44, seed=seed), noise(seed + 1)
    v = 0.93 + 0.07 * (fine - 0.5) + 0.045 * (mid - 0.5)
    return tinted(v, (1.0, 0.995, 0.985), 0.92), normal_from(fine * 0.6 + mid * 0.4, 1.7), orm(0.80 + 0.12 * (mid - 0.5))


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

    def scallops(self, y0, drop, n, c, e=0.0):
        """Coloured cloth from the top edge down to a scalloped hem."""
        x, y = self.xy()
        self._mix((y < y0 + drop * np.abs(np.sin(np.pi * n * x))).astype(float), c, e)

    def turned(self, body, x, y, w, h, c, e=0.0, font=FONT_BOLD, up=False):
        """Text rotated a quarter turn: reading top to bottom, or bottom to top with `up`."""
        cx, cy = ((1 - y) * self.h, x * self.w) if up else (y * self.h, (1 - x) * self.w)
        m = text_mask((self.w, self.h), body, cx, cy, w * self.h, h * self.w, font)
        self._mix(np.rot90(m, 1 if up else -1), c, e)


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


def tex_signage_cb():
    """Cibo and Tomorrow Theater block: signs as photographed 2022-2026, banners, door films and lit interiors."""
    n = TEX_RES
    alb, em = np.full((n, n, 3), 0.5), np.zeros((n, n, 3))
    C = lambda k: Canvas(alb, em, CB_ATLAS[k])
    rng = np.random.default_rng(3539)
    white, red, stucco = (244, 240, 232), (158, 38, 44), (119, 121, 108)

    def cibo(c, col, y=.5, h=.30, e=0.0, w=.66):
        for ch, x, s in (("C", .5 - w * .42, 1.0), ("I", .5 - w * .135, .66), ("B", .5 + w * .045, .66), ("O", .5 + w * .36, 1.0)):
            c.text(ch, x, y if s == 1 else y - h * .06, w * .36, h * s, col, e, FONT_SERIF)

    c = C("OVAL")
    c.rect(0, 0, 1, 1, white); c.ellipse(.5, .5, .5, .5, white); c.ellipse(.5, .5, .478, .470, red)
    c.text("PIZZERIA", .5, .145, .30, .075, white, 0, FONT_SERIF); cibo(c, white, .46, .40, 0, .72)
    c.text("BAR", .5, .735, .12, .062, white, 0, FONT_SERIF); c.text("RISTORANTE", .5, .86, .40, .07, white, 0, FONT_SERIF)
    c = C("RUST")
    c.rect(0, 0, 1, 1, (152, 84, 48))
    c.a *= (0.86 + 0.28 * np.resize(spectral(256, 1.1, 2, 60, seed=5), c.a.shape[:2]))[..., None]
    cibo(c, (70, 26, 22), .5, .42)
    c = C("GLASSOVAL")
    c.rect(0, 0, 1, 1, (176, 202, 190), .25); c.ellipse(.5, .5, .47, .45, (196, 218, 206), .3); cibo(c, (70, 92, 86), .5, .40)
    c = C("PETS")
    c.rect(0, 0, 1, 1, (120, 176, 196), .15); c.rect(.03, .08, .97, .92, (38, 78, 104)); c.rect(.045, .13, .955, .87, (196, 226, 232), .2)
    c.text("CITY PETS", .5, .5, .80, .42, (30, 70, 98))
    c = C("TODO")
    c.rect(0, 0, 1, 1, (246, 236, 206), .35); c.text("todo", .5, .40, .66, .48, (222, 84, 44), .3, FONT_ROUND)
    c.text("TACOS", .5, .80, .5, .16, (40, 92, 84), .2)
    c = C("CARTS")                                   # rooster mural on bare stucco
    c.rect(0, 0, 1, 1, stucco)
    k = (28, 28, 30)
    c.poly([(.40, .60), (.36, .30), (.30, .10), (.38, .16), (.42, .06), (.47, .24), (.56, .30), (.62, .14), (.60, .06), (.64, .02), (.67, .05), (.70, .03), (.72, .09), (.77, .12), (.71, .17), (.72, .40), (.66, .62), (.58, .72), (.48, .72)], k)
    c.poly([(.52, .70), (.54, .70), (.55, .84), (.60, .86), (.50, .86)], k); c.poly([(.60, .68), (.62, .68), (.63, .84), (.68, .86), (.58, .86)], k)
    for t, x in (("FOOD", .21), ("CARTS", .80)):
        c.text(t, x + .006, .445, .385, .345, k, 0, FONT_IMPACT); c.text(t, x, .43, .37, .33, (236, 128, 44), 0, FONT_IMPACT)
    c.rect(.03, .885, .86, .935, (238, 182, 48)); c.poly([(.85, .83), (.97, .91), (.85, .99)], (238, 182, 48))

    c = C("TOMORROW")
    c.rect(0, 0, 1, 1, (38, 44, 74), .05)
    for i, ch in enumerate("TOMORROW"):
        x = .07 + i * .1229
        for dx, dy, col in ((-.004, -.03, (232, 72, 168)), (.004, .03, (86, 204, 84))):
            c.text(ch, x + dx, .5 + dy, .082, .66, col, .9, FONT_BLACK)
        c.text(ch, x, .5, .082, .66, (250, 250, 250), 1.0, FONT_BLACK)
    c = C("N3530"); c.rect(0, 0, 1, 1, (66, 74, 86)); c.text("3530", .5, .5, .7, .8, white)
    c = C("BANNER")                                  # three cloths forming one sunburst behind PAM CUT
    x, y = c.xy()
    i = np.minimum((x * 3).astype(int), 2)
    X, Y = (i - 1) * 1.33 + (x * 3 - i - .5), (y - .5) * 2.1
    r, t = np.hypot(X / .44, Y / .55), np.arctan2(Y, X)
    ray, on = ((t + np.pi) / (2 * np.pi) * 44).astype(int), ((t + np.pi) / (2 * np.pi) * 44) % 1 < .56
    pal = np.array([(206, 62, 84), (176, 54, 92), (58, 48, 140), (122, 44, 120), (40, 42, 118)]) / 255
    pick = np.where(i == 0, ray % 2, np.where(i == 1, (ray * 3) % 5, 2 + ray % 3))
    img = np.where((on & (r > 1.22))[..., None], pal[pick], .95)
    c.a[:] = np.where((r < 1)[..., None], np.array((44, 40, 124)) / 255, img)
    c.turned("PAM", .452, .50, .26, .046, (224, 62, 150), 0, FONT_BLACK, up=True); c.text("CUT", .532, .42, .095, .085, (236, 84, 70), 0, FONT_BLACK)
    c = C("POSTER")
    x, y = c.xy()
    c.a[:] = np.dstack([.92 + 0 * x, .30 + .38 * x * (1 - y) + .2 * y * (1 - x), .78 - .55 * x + .1 * y]); c.e[:] = c.a * .35
    c.rect(0, 0, .17, 1, white, .35); c.turned("CINEMA UNBOUND", .085, .5, .86, .09, (36, 42, 120), .1, up=True)
    c.text("TOMORROW THEATER", .58, .07, .74, .05, white, .5); c.ellipse(.58, .42, .30, .21, (238, 226, 214), .4)
    c.ellipse(.58, .38, .10, .085, (92, 62, 54), .2); c.ellipse(.58, .54, .17, .09, (60, 92, 140), .2)
    for k in range(6):
        c.rect(.28, .72 + k * .04, .28 + .5 * rng.uniform(.6, 1), .735 + k * .04, white, .4)
    c = C("GRAD")                                    # rainbow door film with black dots
    x, y = c.xy()
    h = (np.hypot((x - .55) * 2.2, y - .55) * 1.25 + .08) % 1.0
    hue = lambda s: .5 + .42 * np.cos(2 * np.pi * (h + s))
    c.a[:] = np.dstack([hue(0), hue(.68) * .9, hue(.36)]) ** .8; c.e[:] = c.a * .45
    for px, py, pr in ((.05, .22, .016), (.08, .66, .03), (.25, .2, .018), (.27, .62, .034), (.31, .42, .014), (.55, .7, .03), (.66, .15, .016), (.63, .48, .024), (.86, .34, .03), (.93, .52, .022), (.88, .74, .016)):
        c.ellipse(px, py, pr, pr * c.w / c.h, (14, 14, 18))
    c.turned("TOMORROW", .51, .52, .74, .062, (40, 52, 168), .2, FONT_BLACK); c.turned("THEATER", .445, .68, .42, .035, (220, 64, 150), .3)
    c.text("PAM CUT", .50, .08, .14, .06, (224, 62, 150), .4, FONT_BLACK)
    for k, t in enumerate(("SPACE", "FOR ART,", "CINEMA,", "& MULTIMEDIA", "STORYTELLING")):
        c.text(t, .70, .28 + k * .055, .15 if k > 2 else .085, .036, (52, 56, 150), .2)
    c.rect(.655, .66, .745, .86, white, .3)
    for k in range(120):
        a, b = rng.integers(0, 14), rng.integers(0, 14)
        c.rect(.658 + a * .006, .668 + b * .0131, .664 + a * .006, .681 + b * .0131, (20, 20, 24))

    c = C("THEEND")                                  # green script neon over the bar curtain
    c.rect(0, 0, 1, 1, (34, 30, 28), .03)
    c.text("The End", .5, .5, .86, .74, (24, 120, 30), .6, FONT_SCRIPT); c.text("The End", .5, .5, .845, .72, (124, 255, 96), 1.0, FONT_SCRIPT)
    c = C("DELI")
    c.rect(0, 0, 1, 1, (232, 224, 214), .25); c.text("dream", .48, .30, .74, .27, (48, 104, 178), 0, FONT_SCRIPT)
    c.text("DELI", .5, .58, .72, .27, (48, 104, 178), 0, FONT_BLACK); c.text("welcome in!", .5, .85, .5, .11, (48, 104, 178), 0, FONT_SCRIPT)
    c = C("MENU")
    c.rect(0, 0, 1, 1, (248, 246, 240), .3); c.text("MENU", .5, .12, .6, .1, (40, 40, 44))
    for k in range(11):
        c.rect(.12, .24 + k * .065, .12 + rng.uniform(.5, .76), .262 + k * .065, (96, 96, 100), .1)
    c = C("OPEN"); c.rect(0, 0, 1, 1, (24, 26, 34)); c.text("OPEN", .5, .5, .8, .6, (255, 96, 84), 1.0)
    c = C("WOODPILE")
    c.rect(0, 0, 1, 1, (54, 40, 30))
    for k in range(150):
        px, py, s = (k % 14 + .5 + .3 * rng.random()) / 14, (k // 14 + .5 + .25 * rng.random()) / 11, rng.uniform(.026, .046)
        tone = rng.uniform(.75, 1.1)
        c.ellipse(px, py, s, s * 1.15, tuple(np.array((112, 78, 50)) * tone)); c.ellipse(px, py, s * .8, s * .92, tuple(np.minimum(np.array((206, 160, 104)) * tone, 250)))
        c.ellipse(px, py, s * .3, s * .35, tuple(np.array((170, 122, 74)) * tone))
    c = C("AFRAME")
    c.rect(0, 0, 1, 1, white)
    c.text("FARMHOUSE", .5, .15, .84, .1, (228, 184, 40), 0, FONT_IMPACT); c.ellipse(.5, .44, .2, .2, (28, 28, 30))
    for t, y in (("FOOD", .40), ("CARTS", .58)):
        c.text(t, .5, y, .8, .17, (28, 28, 30), 0, FONT_IMPACT); c.text(t, .5, y, .77, .155, (222, 72, 40), 0, FONT_IMPACT)
    c.rect(.08, .77, .78, .9, (206, 40, 40)); c.poly([(.77, .72), (.94, .835), (.77, .95)], (206, 40, 40)); c.text("ON 35TH PLACE", .43, .835, .62, .07, white)

    # lit back walls
    c = C("IN_CIBO")
    c.rect(0, 0, 1, 1, (164, 168, 72), .32); c.rect(0, .62, 1, 1, (126, 40, 36), .25); c.rect(0, .60, 1, .625, (70, 44, 30), .2)
    for k in range(7):
        c.rect(.05 + k * .135, .16, .15 + k * .135, .46, (54, 36, 26), .2)
        c.rect(.06 + k * .135, .18, .14 + k * .135, .44, [(222, 196, 140), (178, 92, 60), (120, 150, 160)][k % 3], .45)
    for k in range(5):
        c.ellipse(.1 + k * .2, .07, .05, .06, (255, 224, 160), .9)
    c = C("IN_BAR")
    c.rect(0, 0, 1, 1, (96, 56, 40), .28); c.rect(.10, .10, .90, .62, (48, 34, 28), .25); c.rect(.12, .13, .88, .59, (196, 150, 96), .5)
    shelf_wall(c, rng, 3, .12, .88, .13, .59, 34, [(92, 140, 84), (196, 120, 48), (224, 210, 170), (150, 50, 44), (70, 96, 130), (232, 196, 110)], .6)
    c.rect(0, .68, 1, 1, (74, 44, 32), .22)
    for k in range(9):
        c.rect(.03 + k * .108, .73, .125 + k * .108, .96, (92, 56, 40), .24)
    c = C("IN_TACO")
    c.rect(0, 0, 1, 1, (244, 226, 186), .42); c.rect(0, .58, 1, 1, (38, 120, 112), .3)
    for k in range(24):
        c.rect(k / 24, .58, k / 24 + .002, 1, (226, 226, 210), .2)
    c.rect(.14, .10, .86, .42, (30, 32, 34), .2); c.text("todo", .29, .25, .22, .2, (240, 110, 60), .8, FONT_ROUND)
    for k in range(12):
        c.rect(.46 + (k // 6) * .2, .14 + (k % 6) * .044, .46 + (k // 6) * .2 + rng.uniform(.1, .17), .155 + (k % 6) * .044, white, .6)
    c.rect(.08, .66, .92, .72, (214, 180, 128), .4); c.rect(.3, .46, .7, .57, (210, 214, 214), .5)
    c = C("IN_PETS")
    c.rect(0, 0, 1, 1, (202, 224, 220), .42)
    shelf_wall(c, rng, 5, .04, .96, .14, .94, 26, [(214, 74, 60), (64, 132, 184), (240, 190, 70), (108, 168, 92), (236, 232, 220), (160, 96, 168)], .45)
    c.rect(.36, .02, .64, .11, (38, 78, 104), .3); c.text("CITY PETS", .5, .065, .22, .055, (240, 246, 246), .6)
    c = C("IN_DELI")
    c.rect(0, 0, 1, 1, (232, 228, 214), .42); c.rect(0, .56, 1, 1, (28, 88, 70), .28)
    c.rect(.06, .10, .46, .44, (44, 104, 176), .4); c.text("dream", .26, .2, .26, .13, white, .7, FONT_SCRIPT); c.text("DELI", .26, .34, .22, .11, white, .7, FONT_BLACK)
    shelf_wall(c, rng, 3, .54, .94, .10, .48, 16, [(206, 48, 42), (240, 196, 80), (236, 232, 220), (92, 140, 84)], .5)
    c.rect(.05, .62, .95, .68, (206, 164, 110), .4); c.rect(.10, .70, .55, .92, (210, 222, 224), .5)
    c = C("IN_LOBBY")                                # theater lobby: deep blue and magenta, stair to the auditorium
    x, y = c.xy()
    c.a[:] = np.dstack([.34 + .4 * x, .10 + .1 * y, .50 - .18 * x]); c.e[:] = c.a * .55
    for k in range(7):
        c.rect(.34 - k * .012, .62 + k * .05, .66 + k * .012, .655 + k * .05, (214, 186, 140), .4)
    c.rect(.38, .26, .62, .62, (26, 20, 40), .2)
    for k in range(12):
        c.ellipse(.06 + k * .08, .10, .018, .03, (255, 220, 170), 1.0)
    C("LIGHT").rect(0, 0, 1, 1, (250, 248, 238), 1.0)
    C("WARM").rect(0, 0, 1, 1, (255, 214, 150), 1.0)
    C("YELLOW").rect(0, 0, 1, 1, (255, 150, 40), 1.0)
    flat = np.dstack([np.full((n, n), .5), np.full((n, n), .5), np.ones((n, n))])
    return np.clip(alb, 0, 1), flat, orm(np.full((n, n), .46), 0.0), np.clip(em, 0, 1)


def tex_signage_pz():
    """37th block: Pinolo, Harlow, Collage and Field Trip signs, menu boards, apartment rooms and lit interiors."""
    n = TEX_RES
    alb, em = np.full((n, n, 3), 0.5), np.zeros((n, n, 3))
    C = lambda k: Canvas(alb, em, PZ_ATLAS[k])
    rng = np.random.default_rng(3701)
    white, red, cream = (246, 242, 234), (196, 30, 38), (246, 232, 190)

    c = C("PINOLO")
    c.rect(0, 0, 1, 1, red, .2); c.text("Pinolo", .5, .36, .78, .42, white, .5, FONT_SCRIPT)
    c.text("GELATERIA", .5, .68, .56, .08, white, .4); c.text("AUTENTICA TOSCANA", .5, .81, .66, .06, white, .4); c.text("EST 2015", .5, .91, .22, .045, white, .4)
    c = C("HARLOW")
    c.rect(0, 0, 1, 1, (228, 204, 74), .55); k = (38, 38, 34)
    for px, py, pr in ((.15, .30, .085), (.10, .40, .06), (.20, .40, .065), (.15, .42, .08), (.12, .24, .05), (.19, .25, .05)):
        c.ellipse(px, py, pr * .8, pr * 2.0, k)
    c.poly([(.140, .45), (.160, .45), (.165, .74), (.20, .84), (.10, .84), (.135, .74)], k)
    c.text("HARLOW", .62, .42, .66, .32, k); c.text("CAFE + JUICE BAR", .62, .76, .50, .12, k)
    c = C("HDOOR"); c.rect(0, 0, 1, 1, (28, 28, 28)); c.ellipse(.5, .32, .2, .2, white, .2); c.rect(.47, .4, .53, .6, white, .2); c.text("HARLOW", .5, .78, .8, .16, white, .3)
    c = C("COLLAGE"); c.rect(0, 0, 1, 1, (46, 46, 50)); c.text("collage", .5, .46, .62, .62, white, .5, FONT_ROUND)
    for i, col in enumerate(((226, 72, 96), (244, 160, 60), (246, 214, 70), (104, 180, 96), (64, 140, 200), (140, 92, 180))):
        c.rect(i / 6, .90, (i + 1) / 6, 1, col, .3)
    c = C("N3707"); c.rect(0, 0, 1, 1, (64, 70, 72), .08); c.text("3707", .5, .5, .8, .8, (226, 230, 230), .2)
    c = C("N2450"); c.rect(0, 0, 1, 1, (84, 76, 68)); c.text("2450", .5, .5, .7, .78, white, .3)
    c = C("FIELD"); c.rect(0, 0, 1, 1, (38, 62, 58), .1); c.rect(.008, .05, .992, .95, (52, 96, 88), .12); c.text("FIELD TRIP", .5, .5, .74, .56, (244, 226, 176), .5)
    for key, head, items in (("BOARD1", "Classics", ("FIOR DI LATTE", "STRACCIATELLA", "CIOCCOLATO", "NOCCIOLA", "PISTACCHIO")), ("BOARD2", "Specials", ("DOLCE AGLI AGRUMI", "YOGURT", "SANGUINELLA", "POMPELMO", "LIMONE"))):
        c = C(key)
        c.rect(0, 0, 1, 1, cream, .12); c.text(head, .5, .09, .56, .10, red, 0, FONT_SCRIPT)
        for i, t in enumerate(items):
            y = .22 + i * .135
            c.text(t, .5, y, min(.64, .055 * len(t)), .028, (52, 52, 56)); c.rect(.2, y + .032, .8, y + .038, (140, 136, 124)); c.rect(.26, y + .05, .74, y + .056, (140, 136, 124))
        if key == "BOARD1":
            c.ellipse(.2, .92, .14, .07, red); c.ellipse(.2, .92, .12, .06, cream); c.text("FRESCO", .2, .92, .18, .024, red)
        else:
            c.text("Dairy Free", .5, .92, .5, .07, red, 0, FONT_SCRIPT)
    c = C("AFRAME"); c.rect(0, 0, 1, 1, (40, 42, 44)); c.rect(0, 0, 1, .58, red, .1); c.text("Pinolo", .5, .24, .76, .24, white, .2, FONT_SCRIPT)
    c.text("GELATERIA", .5, .44, .5, .045, white, .2); c.text("Open!!", .46, .78, .5, .12, (206, 208, 206), 0, FONT_SCRIPT)
    c = C("VALANCE"); c.rect(0, 0, 1, 1, (64, 52, 44), .22); c.scallops(.66, .22, 9, white, .3); c.scallops(.60, .22, 9, red, .4)
    c = C("OPEN"); c.rect(0, 0, 1, 1, (26, 30, 32)); c.text("OPEN", .5, .5, .84, .6, (236, 246, 255), 1.0, _FD + "Arial.ttf")
    c = C("CASE"); c.rect(0, 0, 1, 1, cream, .35); c.rect(0, 0, 1, .30, (196, 210, 214), .6)
    for i in range(14):
        c.rect(.02 + i * .07, .10, .08 + i * .07, .28, [(240, 226, 196), (236, 150, 130), (120, 74, 48), (196, 206, 140), (246, 240, 226), (222, 96, 84)][i % 6], .6)
    c.text("Pinolo", .5, .66, .36, .44, red, .2, FONT_SCRIPT)

    c = C("IN_GELATO"); c.rect(0, 0, 1, 1, (240, 222, 176), .46); c.rect(0, .92, 1, 1, (70, 60, 52), .2)
    c.text("Gelato", .36, .22, .44, .26, (30, 28, 28), 0, FONT_SCRIPT)
    for x in (.10, .30, .50):
        c.rect(x, .42, x + .15, .80, (28, 28, 30), .1)
        for i in range(7):
            c.rect(x + .02, .46 + i * .046, x + .02 + rng.uniform(.06, .11), .47 + i * .046, white, .4)
    c.rect(.74, .30, .95, .92, (176, 34, 36), .4); c.rect(.77, .36, .92, .6, (226, 220, 206), .4)
    for i in range(6):
        c.ellipse(.08 + i * .17, .04, .03, .035, (255, 236, 196), 1.0)
    paper = [(226, 72, 96), (244, 160, 60), (246, 214, 70), (104, 180, 96), (64, 140, 200), (140, 92, 180), (240, 236, 228), (240, 150, 180)]
    c = C("IN_COLLAGE"); c.rect(0, 0, 1, 1, (242, 238, 228), .46); shelf_wall(c, rng, 6, .03, .97, .16, .95, 30, paper, .5); c.text("collage", .5, .08, .22, .09, (40, 40, 44), 0, FONT_ROUND)
    c = C("IN_HARLOW"); c.rect(0, 0, 1, 1, (226, 228, 214), .44); c.rect(0, .60, 1, 1, (176, 132, 86), .32)
    for i in range(20):
        c.rect(i / 20, .60, i / 20 + .002, 1, (120, 84, 52), .2)
    for i in range(9):
        c.ellipse(.08 + i * .105, .30 + .05 * (i % 2), .045, .10, (72, 120, 64), .35)
    c.rect(.3, .1, .7, .44, (34, 36, 34), .1)
    for i in range(14):
        c.rect(.33 + (i % 2) * .18, .15 + (i // 2) * .038, .33 + (i % 2) * .18 + rng.uniform(.08, .15), .16 + (i // 2) * .038, white, .5)
    c.rect(.1, .64, .9, .69, (232, 222, 200), .4)
    c = C("IN_TRIP"); c.rect(0, 0, 1, 1, (236, 228, 210), .42); shelf_wall(c, rng, 4, .04, .48, .18, .92, 12, [(196, 120, 72), (92, 140, 132), (232, 220, 190), (150, 72, 60), (210, 170, 90)], .44)
    for i in range(6):
        c.rect(.54 + (i % 3) * .14, .18 + (i // 3) * .25, .66 + (i % 3) * .14, .39 + (i // 3) * .25, [(178, 78, 58), (70, 110, 104), (222, 180, 96)][i % 3], .4)
    c.rect(.54, .70, .96, .92, (140, 96, 60), .3)
    c = C("IN_LOBBY"); c.rect(0, 0, 1, 1, (222, 212, 190), .5); c.rect(0, .85, 1, 1, (92, 84, 76), .2); c.rect(.25, .3, .42, .85, (150, 156, 158), .4); c.rect(.5, .3, .78, .7, (120, 122, 118), .3)
    for i in range(24):
        c.rect(.51 + (i % 6) * .045, .33 + (i // 6) * .09, .55 + (i % 6) * .045, .41 + (i // 6) * .09, (178, 180, 176), .35)
    c = C("MURAL"); c.rect(0, 0, 1, 1, (64, 140, 150))
    for i in range(30):
        c.ellipse(rng.random(), rng.random(), .05, .08, paper[i % 8])
    for key, wall, e, blind in (("APT_A", (238, 212, 164), .62, 0), ("APT_B", (232, 230, 222), .05, .96), ("APT_C", (222, 216, 200), .45, .45), ("APT_D", (70, 76, 84), .04, .30)):
        c = C(key)
        c.rect(0, 0, 1, 1, wall, e); c.rect(0, .8, 1, 1, tuple(np.array(wall) * .5), e * .5)
        c.rect(.56, .3, .78, .58, (108, 132, 140), e * .7); c.rect(.08, .62, .5, .86, (96, 88, 96), e * .6); c.ellipse(.88, .42, .05, .09, (255, 230, 180), min(1, e * 1.6))
        nb = int(blind * 26)
        for i in range(nb):                          # mini-blind slats
            c.rect(0, i / 26, 1, (i + .82) / 26, (236, 236, 230), .07); c.rect(0, (i + .82) / 26, 1, (i + 1) / 26, (176, 176, 172), .03)
    C("LIGHT").rect(0, 0, 1, 1, (250, 248, 238), 1.0)
    C("WARM").rect(0, 0, 1, 1, (255, 218, 156), 1.0)
    C("RUG").rect(0, 0, 1, 1, (150, 60, 52), .1)
    flat = np.dstack([np.full((n, n), .5), np.full((n, n), .5), np.ones((n, n))])
    return np.clip(alb, 0, 1), flat, orm(np.full((n, n), .46), 0.0), np.clip(em, 0, 1)


def block_textures(px):
    """Material suffix -> maker of (albedo, normal, ORM[, emission]). None means tinted glass."""
    common = {"Concrete": lambda s: tex_concrete(s + 30), "Metal": lambda s: tex_metal(s + 40), "Roof": lambda s: tex_roof(s + 50), "Garden": lambda s: tex_garden(s + 60)}
    if px == "CB":
        s, own = 3539, {"Brick": lambda s: tex_brick(s, 34, 11, 0.05, 0.0, 4.0, 0.12, 0.97), "Plaster": lambda s: tex_plaster(s + 20), "Wood": lambda s: tex_boards(s + 10, 14, False), "Signage": lambda s: tex_signage_cb()}
    else:
        s, own = 3701, {"Brick": lambda s: tex_brick(s, 34, 11, 0.16, 0.24), "Block": lambda s: tex_brick(s + 20, 8, 4, 0.05, 0.0, 6.0, 0.5),
                        "Board": lambda s: tex_boards(s + 10, 14, False), "Signage": lambda s: tex_signage_pz()}
    return {**{k: (lambda f=f: f(s)) for k, f in {**common, **own}.items()}, "Glass": lambda: None}


# =============================================================================
# 8. BLENDER MATERIALS (SAVE, RELOAD, PACK), EXPORT AND GLB VERIFICATION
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
# 9. SIX-PANEL CYCLES INSPECTION SHEET (--render <out_dir>)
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


def render_views(ec, ep):
    """(name, camera, target, lens, dusk): three views per hero, the last of each row at dusk."""
    yc, yp = dem(-422.0, 642.0), dem(-232.0, 642.0)
    return [
        ("cibo_corner", (-412.6, yc + 2.4, 652.6), (-426.5, yc + 2.7, 634.0), 24.0, False),
        ("tomorrow_theater", (-419.5, yc + 2.6, 641.2), (-421.0, yc + 4.0, 660.0), 17.5, False),
        ("cibo_block_dusk", (-404.0, yc + 11.0, 650.5), (-429.0, yc + 1.8, 649.0), 21.0, True),
        ("plaza_division_front", (-223.5, yp + 2.3, 660.5), (-235.5, yp + 5.8, 636.0), 20.0, False),
        ("plaza_overview_ne", (ep[1] + 19.0, yp + 25.0, 597.0), (-229.0, yp + 2.5, 618.5), 25.0, False),
        ("plaza_courtyard_dusk", (-215.9, yp + 2.6, 622.0), (-226.5, yp + 1.5, 614.6), 18.0, True),
    ]


def render_sheet(out_dir: Path, ec, ep):
    """Re-import both exported GLBs and render what actually ships, in daylight and at dusk."""
    print(f"\n=== Rendering 6-panel sheet -> {out_dir} ===")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    for path in (OUT_CIBO, OUT_PLAZA):
        bpy.ops.import_scene.gltf(filepath=str(path))
    sc = bpy.context.scene
    gmat = bpy.data.materials.new("PreviewGround")
    gmat.use_nodes = True
    bs = gmat.node_tree.nodes["Principled BSDF"]
    bs.inputs["Base Color"].default_value = (0.16, 0.16, 0.16, 1.0)
    bs.inputs["Roughness"].default_value = 0.95
    for e in (ec, ep):
        add_terrain(e, gmat)

    world = bpy.data.worlds.new("PreviewSky")
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    sc.world = world
    suns = {}
    for name, rot in (("Key", (46, 0, 38)), ("Fill", (58, 0, 205))):
        sun = bpy.data.objects.new(name, bpy.data.lights.new(name, "SUN"))
        sun.data.angle = math.radians(3)
        sun.rotation_euler = tuple(math.radians(a) for a in rot)
        sc.collection.objects.link(sun)
        suns[name] = sun.data

    def set_sky(dusk):
        bg.inputs[0].default_value = (0.10, 0.13, 0.27, 1.0) if dusk else (0.50, 0.62, 0.80, 1.0)
        bg.inputs[1].default_value = 0.42 if dusk else 0.90
        suns["Key"].energy, suns["Key"].color = (0.12, (1.0, 0.56, 0.36)) if dusk else (3.0, (1.0, 0.94, 0.84))
        suns["Fill"].energy, suns["Fill"].color = (0.05, (0.5, 0.6, 1.0)) if dusk else (1.3, (0.9, 0.95, 1.0))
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
    for name, eye, tgt, lens, dusk in render_views(ec, ep):
        set_sky(dusk)
        cam.data.lens = lens
        cam.location = g2b(eye)
        cam.rotation_euler = (g2b(tgt) - g2b(eye)).to_track_quat("-Z", "Y").to_euler()
        fp = out_dir / f"{name}.png"
        sc.render.filepath = str(fp)
        bpy.ops.render.render(write_still=True)
        im = bpy.data.images.load(str(fp))
        px = np.empty(len(im.pixels), dtype=np.float32)
        im.pixels.foreach_get(px)
        tiles.append(px.reshape(im.size[1], im.size[0], im.channels)[..., :3])
        bpy.data.images.remove(im)
        print(f"  [Render OK] {fp}")
    sheet = np.vstack([np.hstack(tiles[3:]), np.hstack(tiles[:3])])   # Blender rows run bottom-up
    write_png(out_dir / "sheet.png", sheet[::-1])
    print(f"  [Sheet OK] {out_dir / 'sheet.png'} ({sheet.shape[1]}x{sheet.shape[0]})")


# =============================================================================
# 10. DRY RUN AND MAIN
# =============================================================================

def verify_shell_cuts(cuts, own):
    """Every owned footprint lies wholly inside the cuts, and no other surveyed building reaches into them."""
    inside = lambda x, z: any(a <= x <= a + w and b <= z <= b + d for a, b, w, d in cuts)
    for feat in json.loads((ROOT / "data" / "buildings.geojson").read_text())["features"]:
        geom, bid = feat["geometry"], feat.get("properties", {}).get("BLDG_ID")
        for poly in [geom["coordinates"]] if geom["type"] == "Polygon" else geom["coordinates"]:
            ring = [ll_to_godot_xz(c[0], c[1]) for c in poly[0]]
            xs, zs = [p[0] for p in ring], [p[1] for p in ring]
            if bid not in own and not any(min(xs) < a + w and max(xs) > a and min(zs) < b + d and max(zs) > b for a, b, w, d in cuts):
                continue
            pts = [(p[0] + (q[0] - p[0]) * k / 200, p[1] + (q[1] - p[1]) * k / 200) for p, q in zip(ring, ring[1:]) for k in range(200)]
            for i in range(1, 60):                        # interior samples, even-odd rule
                for j in range(1, 60):
                    x, z = min(xs) + (max(xs) - min(xs)) * i / 60, min(zs) + (max(zs) - min(zs)) * j / 60
                    if sum((p[1] > z) != (q[1] > z) and x < p[0] + (q[0] - p[0]) * (z - p[1]) / (q[1] - p[1]) for p, q in zip(ring, ring[1:])) % 2:
                        pts.append((x, z))
            hit = sum(inside(*p) for p in pts)
            if bid in own:
                assert hit == len(pts), f"shell_cuts leave part of {bid} standing"
            else:
                assert hit == 0, f"shell_cuts reach into neighbour {bid}"
    return ", ".join(f"Rect2({', '.join(str(v) for v in c)})" for c in cuts)


def verify_dry_run(title, B, extent, min_dem, marker_root):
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
    assert TRI_RANGE[0] <= st["tris"] <= TRI_RANGE[1], f"{title}: {st['tris']} triangles outside {TRI_RANGE}"
    assert lo[0] <= extent[0] + 0.5 and hi[0] >= extent[1] - 0.5, f"{title}: X footprint not covered"
    assert lo[2] <= extent[2] + 0.5 and hi[2] >= extent[3] - 0.5, f"{title}: Z footprint not covered"
    assert burial >= BURIAL_DEPTH - 0.01, f"{title}: foundations only {burial:.2f} m deep"
    assert kinds.get("BOX", 0) >= 3, f"{title}: too few BOX_* markers"
    assert len({m[0] for m in B.markers}) == len(B.markers), f"{title}: duplicate marker names"
    assert st["dropped_deg"] == 0 and st["dropped_dup"] == 0, f"{title}: {st['dropped_deg']} degenerate, {st['dropped_dup']} duplicate faces"


def main():
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    render_dir = Path(args[args.index("--render") + 1]) if "--render" in args else None
    groups = ([ID_CIBO, ID_THEATER], [ID_APTS, ID_HARLOW, ID_SHED, ID_TRIP, ID_HOUSE])
    fps = load_surveyed_footprints(groups[0] + groups[1])
    heroes = [
        ("Cibo + Tomorrow Theater (3519-3542 SE Division St)", *build_cibo_block(fps), "DivCibo_Markers", OUT_CIBO),
        ("37th & Division Plaza (3701-3725 SE Division St)", *build_37th_plaza(fps), "Div37Plaza_Markers", OUT_PLAZA),
    ]
    for (title, B, extent, min_dem, root, _), ids, cuts in zip(heroes, groups, (CUTS_CIBO, CUTS_PLAZA)):
        verify_dry_run(title, B, extent, min_dem, root)
        print(f"  shell_cuts: [{verify_shell_cuts(cuts, set(ids))}]  (x, z, width, depth)")
    if "--dry-run" in args:
        print("\nDRY RUN PASSED: footprints, burial depth, triangle budgets and markers verified for both heroes.")
        return
    if bpy is None or np is None:
        sys.exit("ERROR: run inside Blender 5.3 to export the GLBs, or pass --dry-run.")

    tmp_dir = Path(tempfile.mkdtemp(prefix="v16_div_cibo_37th_", dir="/tmp"))
    try:
        for title, B, extent, min_dem, root, out in heroes:
            print(f"\n=== Building {title} ===")
            bpy.ops.wm.read_factory_settings(use_empty=True)
            mats = {f"{B.px}_{k}": build_pbr_material(tmp_dir, f"{B.px}_{k}", make(), "div", emit_strength=1.7)
                    for k, make in block_textures(B.px).items()}
            export_hero_glb(tmp_dir, B, mats, root, out, {B.Glass}, extent, min_dem, TRI_RANGE)
        if render_dir is not None:
            render_sheet(render_dir, heroes[0][2], heroes[1][2])
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
