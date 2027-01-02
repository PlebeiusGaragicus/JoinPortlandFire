#!/usr/bin/env python3
"""
V16 HERO LANDMARKS: ATKINSON + CRESTON ELEMENTARY SCHOOLS, PORTLAND PUBLIC SCHOOLS (Blender 5.3 + NumPy)
========================================================================================================
Builds two 1:1 Godot world-space hero GLBs from surveyed footprints (data/buildings.geojson) and the
runtime DEM (godot_sim/data/sim_runtime.json):

  1. godot_sim/assets_v4/v16_hero_atkinson_school.glb   (markers: AtkinsonSchool_Markers)
       George H. Atkinson Elementary, 5800 SE Division St, BLDG_ID 1S2E06DD-19200-B1
  2. godot_sim/assets_v4/v16_hero_creston_school.glb    (markers: CrestonSchool_Markers)
       Creston Elementary, 4701 SE Bush St, BLDG_ID 1S2E07CA-9600-B1

Run:
  python3 scripts/build_v16_hero_atkinson_creston_schools.py --dry-run      (no Blender or NumPy needed)
  Blender --background --python-exit-code 1 --python scripts/build_v16_hero_atkinson_creston_schools.py
  ... add `-- --render <out_dir>` for the 4-panel Cycles sheet (2 Atkinson + 2 Creston views).

Evidence used
  * Oregon Historic Site Forms for both schools (PPS Historic Building Assessment, ENTRIX 2009): written
    descriptions, floor plans, 2009 exterior/interior photos, a 1950s Atkinson photo, a 1955 Creston photo.
  * City of Portland Summer 2024 orthophoto of each site (roof outlines, solar arrays, shadow heights).

Atkinson (Pietro Belluschi with SOM; building A 1953, B 1954, C extended 1959)
  Three one-storey buildings joined by glazed passages around a courtyard. A: red stretcher-bond brick,
  barrel-vault gym with louvre-flanked tympanum and clerestory, raised cafeteria. B and C: low-pitched roofs on
  projecting glulam beams over mint tongue-and-groove walls with aluminium ribbon windows and plywood panels.
Creston (Wolff & Phillips; designed 1946, opened January 1949)
  Splayed stucco entry bays around a raised plaza, curved auditorium front on two round columns, clerestory
  monitor over the south wing, four finger classrooms to the west, double-height gym, brick bases, teal trim.

Where the evidence and the work order differ
  * Wall lettering follows the photos: "GEORGE H ATKINSON / ELEMENTARY SCHOOL / 5800 SE DIVISION" and
    "CRESTON SCHOOL". The full names in the work order are on the Atkinson canopy and the Creston door sign.
  * The cantilevered Atkinson canopy is requested, not photographed. The real entry has a plain roof overhang.
  * The gym vault rise (8.4 m over the low roof) is scaled from photos and the 2024 shadow. The footprint record's
    MAX_HEIGHT of 16.3 ft is too low for the vault in every photo.
  * Creston's covered play canopy is in the surveyed footprint and the 2007 aerial but gone by the 2024 aerial.
  * Modelled from context, not seen: Creston's gym north windows, boiler wing and cafeteria elevations, and both
    schools' service sides.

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
OUT_ATKINSON = ROOT / "godot_sim" / "assets_v4" / "v16_hero_atkinson_school.glb"
OUT_CRESTON = ROOT / "godot_sim" / "assets_v4" / "v16_hero_creston_school.glb"
BLDG_ATKINSON = "1S2E06DD-19200-B1"
BLDG_CRESTON = "1S2E07CA-9600-B1"

FONT_BOLD = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"

MIN_PNG_PEAK = 200
TEX_RES = 2048
WALK_LIFT = 0.12      # paving lift over raw DEM
BURIAL_DEPTH = 1.20   # foundations below min(dem) of the footprint
TRI_RANGE = (11000, 15000)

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


# Shared palette (linear RGB); per-school colours sit with the school components below.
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
# 3. SHARED SCHOOL COMPONENTS
# =============================================================================

UP, DOWN = (0.0, 1.0, 0.0), (0.0, -1.0, 0.0)

MINT = srgb(206, 218, 204)          # Atkinson tongue-and-groove siding and plywood panels
MINT_PANEL = srgb(188, 206, 198)
GLULAM = srgb(238, 228, 200)        # painted glulam beam ends and soffits
FASCIA_BLUE = srgb(98, 146, 172)    # Atkinson roof edge
AT_BRICK = srgb(182, 84, 60)
DOOR_BLUE = srgb(38, 84, 150)
DOOR_PLUM = srgb(74, 62, 104)
FIR = srgb(150, 86, 46)             # interior Douglas fir posts
VAULT = srgb(206, 214, 218)

STUCCO = srgb(206, 208, 214)        # Creston pale grey stucco
BOARD_GREY = srgb(208, 208, 218)    # Creston horizontal siding
CR_BRICK = srgb(184, 92, 70)
TEAL = srgb(104, 160, 148)          # Creston window trim and roof edge
DOOR_TEAL = srgb(146, 188, 200)
ROOF_GREY = srgb(198, 200, 200)
ALU = srgb(196, 200, 202)
BLIND = srgb(214, 200, 168)
PAVING = srgb(186, 182, 174)
ASPHALT = srgb(92, 92, 96)
DESK = srgb(206, 164, 104)
HEDGE = srgb(70, 112, 54)
GRAVEL = srgb(214, 194, 162)
GLASS = (0.70, 0.80, 0.84, 0.30)

ATLAS = {
    "READER": (0.02, 0.78, 0.48, 0.98), "FULLNAME": (0.52, 0.90, 0.98, 0.98),
    "ADDRESS": (0.52, 0.80, 0.68, 0.88), "EXIT": (0.69, 0.80, 0.76, 0.88), "FLAG": (0.78, 0.78, 0.98, 0.88),
    "CLASS_A": (0.02, 0.54, 0.48, 0.76), "CLASS_B": (0.52, 0.54, 0.98, 0.76),
    "LOBBY": (0.02, 0.30, 0.48, 0.52), "HALL": (0.52, 0.30, 0.98, 0.52),
    "SOLAR": (0.02, 0.10, 0.48, 0.28), "TILE": (0.52, 0.10, 0.74, 0.28), "MURAL": (0.76, 0.10, 0.98, 0.28),
    "LIGHT": (0.02, 0.02, 0.22, 0.08), "WARM": (0.26, 0.02, 0.46, 0.08),
}


class School(HeroBuilder):
    """HeroBuilder plus the parts both schools share. Material keys are prefixed per school (AT_/CR_)."""

    def __init__(self, prefix: str, seed: int):
        scales = {"Brick": 1 / 2.6, "Board": 1 / 2.4, "Plaster": 1 / 2.4, "Concrete": 1 / 3.0,
                  "Metal": 1 / 1.5, "Roof": 1 / 9.0, "Garden": 1 / 2.0}
        super().__init__({f"{prefix}_{k}": v for k, v in scales.items()}, seed=seed)
        self.px = prefix
        for k in (*scales, "Signage", "Glass"):
            setattr(self, k, f"{prefix}_{k}")

    def oquad(self, mat, pts, want, col=WHITE):
        """World-mapped quad, wound so its normal faces `want`."""
        n = newell_normal(pts)
        self.quad(mat, pts if vdot(n, want) > 0 else [pts[1], pts[0], pts[3], pts[2]], col)

    def two_sided(self, mat, pts, col=WHITE, uv=None):
        self.quad(mat, pts, col, uv)
        flip = None if uv is None else (uv[2], uv[1], uv[0], uv[3])
        self.quad(mat, [pts[1], pts[0], pts[3], pts[2]], col, flip)

    def bar(self, a, b, r, col, n=6):
        self.cyl(self.Metal, a, b, r, r, n, col, cap_top=True)

    def roof(self, axis, a0, a1, prof, t=0.28, fascia=FASCIA_BLUE, soffit=GLULAM, col=ROOF_GREY):
        """Extrude a roof section. prof = [(cross position, top height), ...] along the cross axis."""
        P = (lambda a, s, y: (a, y, s)) if axis == "x" else (lambda a, s, y: (s, y, a))
        out = lambda sgn: (sgn, 0, 0) if axis == "x" else (0, 0, sgn)
        side = lambda sgn: (0, 0, sgn) if axis == "x" else (sgn, 0, 0)
        for (s0, y0), (s1, y1) in zip(prof, prof[1:]):
            self.oquad(self.Roof, [P(a0, s0, y0), P(a1, s0, y0), P(a1, s1, y1), P(a0, s1, y1)], UP, col)
            self.oquad(self.Plaster, [P(a0, s0, y0 - t), P(a1, s0, y0 - t), P(a1, s1, y1 - t), P(a0, s1, y1 - t)], DOWN, soffit)
            for a, sg in ((a0, -1), (a1, 1)):
                self.oquad(self.Metal, [P(a, s0, y0 - t), P(a, s1, y1 - t), P(a, s1, y1), P(a, s0, y0)], out(sg), fascia)
        for (s, y), sg in ((prof[0], -1), (prof[-1], 1)):
            self.oquad(self.Metal, [P(a0, s, y - t), P(a1, s, y - t), P(a1, s, y), P(a0, s, y)], side(sg), fascia)

    def flat(self, x0, x1, z0, z1, y, over=0.25, **kw):
        self.roof("x", x0 - over, x1 + over, [(z0 - over, y), (z1 + over, y)], **kw)

    def shrub(self, x, y, z, r, h, col=HEDGE, seg=6):
        """Two-ring faceted bush, smooth shaded."""
        rnd = self.rng
        bk = self.buckets.setdefault((self.obj, self.Garden), Bucket())
        o = len(bk.v)
        ph = rnd.uniform(0, 6.28)
        rings = ((0.0, 0.72), (0.45, 1.0), (0.82, 0.62))
        for fy, fr in rings:
            for i in range(seg):
                a = ph + 2 * math.pi * i / seg
                q = r * fr * rnd.uniform(0.86, 1.12)
                bk.v.append((x + q * math.cos(a), y + h * fy, z - q * math.sin(a)))
                bk.uv.append((i / seg * r * 2, fy * h * 0.6))
                bk.c.append(mul(col, 0.62 + 0.5 * fy))
        bk.v.append((x, y + h, z)); bk.uv.append((r, h * 0.7)); bk.c.append(mul(col, 1.16))
        for j in range(len(rings) - 1):
            for i in range(seg):
                k = (i + 1) % seg
                bk.f.append((o + j * seg + i, o + j * seg + k, o + (j + 1) * seg + k, o + (j + 1) * seg + i))
                bk.s.append(True)
        top, base = o + len(rings) * seg, o + (len(rings) - 1) * seg
        for i in range(seg):
            bk.f.append((base + i, base + (i + 1) % seg, top)); bk.s.append(True)

    def tree(self, x, z, h, r, col=HEDGE):
        y = dem(x, z)
        self.cyl(self.Board, (x, y - 0.2, z), (x, y + h * 0.55, z), 0.16, 0.09, 6, srgb(112, 88, 68), cap_top=False)
        for i in range(4):
            a = i * 1.57 + 0.4
            k = r * (0.55 if i else 0.0)
            self.shrub(x + k * math.cos(a), y + h * (0.50 if i else 0.60), z + k * math.sin(a), r * 0.62, h * 0.42, col)
        self.mark(f"POLE_{len(self.markers):03d}", (x, y, z), 0.0, (0.34, 2.5, 0.34))

    def ramp(self, x0, x1, z0, y0, z1, y1, col=PAVING, visible=True):
        """Walkable slope running north to south from (z0, y0) to (z1, y1), with its collider."""
        if visible:
            self.oquad(self.Concrete, [(x0, y0, z0), (x1, y0, z0), (x1, y1, z1), (x0, y1, z1)], UP, col)
            for x, s in ((x0, -1), (x1, 1)):
                self.oquad(self.Concrete, [(x, y0 - 0.6, z0), (x, y1 - 1.0, z1), (x, y1, z1), (x, y0, z0)], (s, 0, 0), mul(col, 0.9))
        ez = vunit((0.0, y1 - y0, z1 - z0))
        n = vcross(ez, (1.0, 0.0, 0.0))
        L = math.hypot(y1 - y0, z1 - z0)
        ctr = vsub(((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2), vscl(n, 0.125))
        self.mark(f"RAMP_{len(self.markers):03d}", ctr, 0.0, (x1 - x0, 0.25, L),
                  basis=((1.0, 0.0, 0.0), (0.0, n[1], ez[1]), (0.0, n[2], ez[2])))

    def floor(self, x0, x1, z0, z1, y, t=0.30):
        self.mark(f"FLOOR_{len(self.markers):03d}", ((x0 + x1) / 2, y - t / 2, (z0 + z1) / 2), 0.0, (x1 - x0, t, z1 - z0))

    def prop(self, x, z, y, size, yaw=0.0):
        self.prop_box((x, y + size[1] / 2, z), size, yaw)

    def pole(self, x, z, y, h, dia):
        self.mark(f"POLE_{len(self.markers):03d}", (x, y, z), 0.0, (dia, h, dia))


def wall_n(B, x0, x1, z): return Wall(B, (x1, z), (x0, z))
def wall_s(B, x0, x1, z): return Wall(B, (x0, z), (x1, z))
def wall_w(B, z0, z1, x): return Wall(B, (x, z0), (x, z1))
def wall_e(B, z0, z1, x): return Wall(B, (x, z1), (x, z0))


def wall_yaw(w: Wall) -> float:
    return math.atan2(-w.u[2], w.u[0])


def plinth(B, w, bot, top, d=0.05, u0=None, u1=None):
    w.b(B.Concrete, -0.05 if u0 is None else u0, w.L + 0.05 if u1 is None else u1, bot, top, -0.05, d, CONCRETE_C)


def ribbon(B, w, u0, u1, v0, v1, pitch=1.2, col=ALU, rail=None, blind=0.55, sill=None):
    """Glazing for one recessed opening: sill, head, jambs, mullions, hopper rail, glass and roller blinds."""
    n = max(1, round((u1 - u0) / pitch))
    du = (u1 - u0) / n
    w.b(B.Metal, u0 - 0.05, u1 + 0.05, v0 - 0.07, v0 + 0.03, -0.13, 0.07, sill or col)
    w.b(B.Metal, u0, u1, v1 - 0.07, v1, -0.13, -0.02, col, ends=False, top=False, bottom=True)
    for a, b in ((u0, u0 + 0.06), (u1 - 0.06, u1)):
        w.q(B.Metal, a, b, v0 + 0.03, v1 - 0.07, -0.03, col)
    for i in range(1, n):
        u = u0 + i * du
        w.b(B.Metal, u - 0.035, u + 0.035, v0 + 0.03, v1 - 0.07, -0.12, -0.03, col, top=False)
    if rail is not None:
        w.b(B.Metal, u0, u1, rail - 0.03, rail + 0.03, -0.11, -0.04, col, ends=False)
    w.q(B.Glass, u0, u1, v0, v1, -0.09, GLASS)
    for i in range(n):
        if B.rng.random() < blind:
            drop = (v1 - v0) * B.rng.choice((0.22, 0.35, 0.5, 0.5, 0.72))
            w.q(B.Plaster, u0 + i * du + 0.05, u0 + (i + 1) * du - 0.05, v1 - drop, v1 - 0.05, -0.17, BLIND)


def room(B, w, u0, u1, fl, ceil, depth=5.6, width=8.6, desks=4, arts=("CLASS_A", "CLASS_B"), floor_col=srgb(168, 156, 132)):
    """Lit interior strip behind a glazed wall, split into rooms by partitions."""
    n = max(1, round((u1 - u0) / width))
    du = (u1 - u0) / n
    B.oquad(B.Concrete, [w.p(u0, fl, -0.16), w.p(u1, fl, -0.16), w.p(u1, fl, -depth), w.p(u0, fl, -depth)], UP, floor_col)
    B.oquad(B.Plaster, [w.p(u0, ceil, -0.16), w.p(u1, ceil, -0.16), w.p(u1, ceil, -depth), w.p(u0, ceil, -depth)], DOWN, WARM_WHITE)
    inv = (-w.u[0], 0.0, -w.u[2])
    for i in range(n):
        a, b = u0 + i * du, u0 + (i + 1) * du
        w.q(B.Signage, a, b, fl, ceil, -depth, WHITE, ATLAS[arts[i % len(arts)]])
        for u, want in ((a + 0.03, w.u), (b - 0.03, inv)):
            B.oquad(B.Plaster, [w.p(u, fl, -depth), w.p(u, fl, -0.16), w.p(u, ceil, -0.16), w.p(u, ceil, -depth)], want, CREAM)
        for f in (0.28, 0.72):
            uc = a + du * f
            B.quad(B.Signage, [w.p(uc - 0.14, ceil - 0.04, -depth + 0.7), w.p(uc + 0.14, ceil - 0.04, -depth + 0.7),
                               w.p(uc + 0.14, ceil - 0.04, -0.9), w.p(uc - 0.14, ceil - 0.04, -0.9)], WHITE, ATLAS["LIGHT"])
        for k in range(desks):
            uc, d = a + du * (0.16 + 0.68 * (k + 0.5) / desks), -1.5 - 1.5 * (k % 2)
            w.b(B.Board, uc - 0.55, uc + 0.55, fl + 0.66, fl + 0.72, d - 0.35, d + 0.35, DESK)
            w.b(B.Metal, uc - 0.42, uc + 0.42, fl, fl + 0.66, d - 0.22, d - 0.18, GALV, top=False)


def doors(B, w, u0, u1, fl, head, col, frame, leaves=2, glazed=True, d=-0.10, transom=None):
    """Door set in an opening of the wall: frame, leaves with glass lights, push bars and optional transom light."""
    top = transom or head
    for u in (u0, u1 - 0.06):
        w.b(B.Metal, u, u + 0.06, fl, head, d - 0.04, 0.02, frame, top=False)
    w.b(B.Metal, u0, u1, head - 0.06, head, d - 0.04, 0.02, frame, ends=False, bottom=True)
    if transom:
        w.b(B.Metal, u0, u1, transom - 0.03, transom + 0.04, d - 0.04, 0.02, frame, ends=False, bottom=True)
        w.q(B.Glass, u0 + 0.06, u1 - 0.06, transom + 0.04, head - 0.06, d, GLASS)
    du = (u1 - u0 - 0.12) / leaves
    for i in range(leaves):
        a, b = u0 + 0.06 + i * du + 0.012, u0 + 0.06 + (i + 1) * du - 0.012
        v0, v1, g0, g1 = fl + 0.02, top - 0.05, fl + 1.02, top - 0.24
        ga, gb = a + du * 0.17, b - du * 0.17
        if glazed:
            for ua, ub, va, vb in ((a, b, v0, g0), (a, b, g1, v1), (a, ga, g0, g1), (gb, b, g0, g1)):
                w.q(B.Metal, ua, ub, va, vb, d, col)
            w.q(B.Glass, ga, gb, g0, g1, d - 0.01, GLASS)
        else:
            w.q(B.Metal, a, b, v0, v1, d, col)
        w.b(B.Metal, a + 0.10, b - 0.10, fl + 0.94, fl + 0.99, d, d + 0.07, CHROME)


def stoop(B, w, u0, u1, fl, depth=1.5):
    """Concrete landing with risers down to grade, plus FLOOR and SILL colliders."""
    um = (u0 + u1) / 2
    p = w.p(um, 0, depth)
    grade = min(dem(p[0], p[2]), fl - 0.02)
    w.b(B.Concrete, u0, u1, grade - 0.5, fl - 0.02, 0.0, depth, PAVING)
    n = max(0, math.ceil((fl - grade) / 0.17) - 1)
    for i in range(n):
        v = fl - (fl - grade) * (i + 1) / (n + 1)
        w.b(B.Concrete, u0, u1, grade - 0.5, v, depth + i * 0.3, depth + (i + 1) * 0.3, PAVING)
    c, yaw = w.p(um, fl - 0.17, depth / 2), wall_yaw(w)
    B.mark(f"FLOOR_{len(B.markers):03d}", c, yaw, (u1 - u0, 0.30, depth))
    B.mark(f"SILL_{len(B.markers):03d}", w.p(um, fl - 0.02, depth), yaw, (u1 - u0, 1.0, 1.0))


def downspout(B, w, u, v0, v1):
    w.b(B.Metal, u - 0.16, u + 0.16, v1 - 0.26, v1, 0.02, 0.26, ALU)
    B.cyl(B.Metal, w.p(u, v0, 0.10), w.p(u, v1 - 0.2, 0.10), 0.055, 0.055, 6, ALU, cap_top=False)


def raised_bed(B, x, z, lx, lz, yaw=0.0, plants=(0.0,)):
    """Timber garden box with soil fill and planting."""
    y = dem(x, z)
    B.box(B.Board, (x, y + 0.2, z), (lx, 0.5, lz), srgb(150, 112, 78), yaw=yaw, skip="bt")
    B.box(B.Garden, (x, y + 0.2, z), (lx, 0.42, lz), srgb(150, 112, 82), yaw=yaw, skip="bnsew")
    for a in plants:
        B.shrub(x + a * math.cos(yaw), y + 0.38, z - a * math.sin(yaw), 0.40, 0.44, mul(HEDGE, 1.25), 5)


def rooftop_vents(B, pts, y):
    for x, z in pts:
        B.box(B.Metal, (x, y + 0.20, z), (0.9, 0.4, 0.9), GALV, skip="b")


def hvac(B, x, z, y, sx, sz, h=1.0):
    B.box(B.Metal, (x, y + 0.1, z), (sx + 0.14, 0.2, sz + 0.14), CHARCOAL, skip="b")
    B.box(B.Metal, (x, y + 0.2 + h / 2, z), (sx, h, sz), GALV, skip="b")
    B.cyl(B.Metal, (x, y + 0.2 + h, z), (x, y + 0.34 + h, z), min(sx, sz) * 0.34, min(sx, sz) * 0.32, 10, CHARCOAL)


def solar(B, x0, x1, z0, z1, yf, rise=0.22):
    """South-tilted photovoltaic array made of ~6 m strings on a low rack."""
    n = max(1, round((x1 - x0) / 6.0))
    for i in range(n):
        a, b = x0 + (x1 - x0) * i / n + 0.06, x0 + (x1 - x0) * (i + 1) / n - 0.06
        ys, yn = yf(z1) + 0.16, yf(z0) + 0.16 + rise
        B.quad(B.Signage, [(a, ys, z1), (b, ys, z1), (b, yn, z0), (a, yn, z0)], WHITE, ATLAS["SOLAR"])
    B.oquad(B.Metal, [(x0, yf(z0), z0), (x1, yf(z0), z0), (x1, yn, z0), (x0, yn, z0)], (0, 0, -1), GALV)
    B.oquad(B.Metal, [(x0, yf(z1), z1), (x1, yf(z1), z1), (x1, ys, z1), (x0, ys, z1)], (0, 0, 1), GALV)


def flagpole(B, x, z, y, h=9.0):
    B.cyl(B.Concrete, (x, y - 0.3, z), (x, y + 0.45, z), 0.34, 0.28, 8, CONCRETE_C)
    B.cyl(B.Metal, (x, y + 0.45, z), (x, y + h, z), 0.065, 0.035, 8, CHROME)
    B.sphere(B.Metal, (x, y + h + 0.08, z), 0.10, 6, 4, GOLD_ACCENT)
    f = lambda a, v: (x + 0.05 + a, v, z + 0.10 * math.sin(a * 2.6))
    u0, v0, u1, v1 = ATLAS["FLAG"]
    for i in range(3):
        a, b = i * 0.6, (i + 1) * 0.6
        B.two_sided(B.Signage, [f(a, y + h - 1.25), f(b, y + h - 1.28), f(b, y + h - 0.13), f(a, y + h - 0.10)],
                    WHITE, (u0 + (u1 - u0) * i / 3, v0, u0 + (u1 - u0) * (i + 1) / 3, v1))
    B.pole(x, z, y, h, 0.30)


def bike_rack(B, x, z, y, yaw=0.0, loops=3):
    """Row of galvanised staple racks."""
    M = rot_y_mat(yaw)
    P = lambda a, v, c: vadd((x, y, z), mat_mul_v(M, (a, v, c)))
    for i in range(loops):
        a = (i - (loops - 1) / 2) * 0.8
        for c in (-0.38, 0.38):
            B.cyl(B.Metal, P(a, -0.05, c), P(a, 0.84, c), 0.026, 0.026, 5, GALV, cap_top=False)
        B.cyl(B.Metal, P(a, 0.84, -0.40), P(a, 0.84, 0.40), 0.026, 0.026, 5, GALV, cap_bot=True)
    B.prop(x, z, y, (loops * 0.8, 0.9, 0.85), yaw)


def handrail(B, pts, col):
    """Two-rail handrail through floor points, with posts."""
    for h in (0.5, 0.92):
        for a, b in zip(pts, pts[1:]):
            B.bar(vadd(a, (0, h, 0)), vadd(b, (0, h, 0)), 0.024, col, 5)
    for p in pts:
        B.bar(vadd(p, (0, -0.1, 0)), vadd(p, (0, 0.94, 0)), 0.024, col, 5)


# Single-line capitals on a 0.6 x 1.0 cell, extruded into raised metal letters.
STROKES = {
    "A": [[(0, 0), (.3, 1), (.6, 0)], [(.11, .36), (.49, .36)]], "C": [[(.6, .8), (.43, 1), (.17, 1), (0, .8), (0, .2), (.17, 0), (.43, 0), (.6, .2)]],
    "D": [[(0, 0), (0, 1), (.36, 1), (.6, .76), (.6, .24), (.36, 0), (0, 0)]], "E": [[(.56, 1), (0, 1), (0, 0), (.56, 0)], [(0, .52), (.48, .52)]],
    "G": [[(.6, .8), (.43, 1), (.17, 1), (0, .8), (0, .2), (.17, 0), (.43, 0), (.6, .2), (.6, .46), (.34, .46)]],
    "H": [[(0, 0), (0, 1)], [(.6, 0), (.6, 1)], [(0, .52), (.6, .52)]], "I": [[(.3, 0), (.3, 1)]],
    "K": [[(0, 0), (0, 1)], [(.58, 1), (0, .44)], [(.2, .62), (.6, 0)]], "L": [[(0, 1), (0, 0), (.54, 0)]],
    "M": [[(0, 0), (0, 1), (.3, .36), (.6, 1), (.6, 0)]], "N": [[(0, 0), (0, 1), (.6, 0), (.6, 1)]],
    "O": [[(.17, 0), (0, .2), (0, .8), (.17, 1), (.43, 1), (.6, .8), (.6, .2), (.43, 0), (.17, 0)]],
    "R": [[(0, 0), (0, 1), (.42, 1), (.6, .86), (.6, .62), (.42, .48), (0, .48)], [(.34, .48), (.6, 0)]],
    "S": [[(.58, .84), (.42, 1), (.17, 1), (.02, .86), (.02, .66), (.17, .53), (.43, .48), (.6, .34), (.6, .15), (.43, 0), (.17, 0), (0, .16)]],
    "T": [[(0, 1), (.6, 1)], [(.3, 0), (.3, 1)]], "V": [[(0, 1), (.3, 0), (.6, 1)]], "Y": [[(0, 1), (.3, .5), (.6, 1)], [(.3, .5), (.3, 0)]],
    "0": [[(.17, 0), (0, .2), (0, .8), (.17, 1), (.43, 1), (.6, .8), (.6, .2), (.43, 0), (.17, 0)]],
    "5": [[(.56, 1), (.06, 1), (.03, .56), (.4, .6), (.6, .42), (.6, .18), (.42, 0), (.14, 0), (0, .14)]],
    "8": [[(.16, .53), (.03, .68), (.03, .86), (.18, 1), (.42, 1), (.57, .86), (.57, .68), (.44, .53), (.16, .53), (0, .36), (0, .15), (.17, 0), (.43, 0), (.6, .15), (.6, .36), (.44, .53)]],
}


def letters(B, w, text, uc, v0, h, d=lambda u: 0.0, depth=0.05, pitch=0.86, weight=0.13, col=CHROME, sides=True, mat=None):
    """Raised letters centred on uc. d(u) is the wall face offset, so lettering can follow a curved wall."""
    mat = mat or B.Metal
    x = uc - (len(text) * pitch - (pitch - 0.6)) * h / 2
    hw = weight * h / 2
    for ch in text:
        for line in STROKES.get(ch, []):
            for (ax, ay), (bx, by) in zip(line, line[1:]):
                L = math.hypot(bx - ax, by - ay)
                tx, ty = (bx - ax) / L * hw, (by - ay) / L * hw
                ends = [(x + ax * h - tx, v0 + ay * h - ty), (x + bx * h + tx, v0 + by * h + ty)]
                (a, b), (c, e) = ends
                ring = [(a + ty, b - tx), (c + ty, e - tx), (c - ty, e + tx), (a - ty, b + tx)]
                F = [w.p(u, v, d(u) + depth) for u, v in ring]
                B.quad(mat, F, col, (0.1, 0.1, 0.2, 0.2))
                if sides:
                    K = [w.p(u, v, d(u)) for u, v in ring]
                    for i, j in ((0, 1), (2, 3)):
                        B.quad(mat, [K[i], K[j], F[j], F[i]], mul(col, 0.7), (0.1, 0.1, 0.2, 0.2))
        x += pitch * h
# =============================================================================
# 4. HERO 1: ATKINSON ELEMENTARY (5800 SE DIVISION ST)
# =============================================================================

def footprint_extent(pts):
    xs, zs = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), max(xs), min(zs), max(zs)


def max_dem(x0, x1, z0, z1, n=12):
    return max(dem(x0 + (x1 - x0) * i / n, z0 + (z1 - z0) * j / n) for i in range(n + 1) for j in range(n + 1))


def classroom_building(B, name, x0, x1, z0, z1, bot, fl, bays_n, bays_s, doors_n, doors_s, desks=3, open_w=None):
    """Atkinson finger building. x0..z1 is the surveyed roof outline; walls sit back under deep eaves.

    bays and doors are world-X ranges. open_w is the world-Z range of the west wall covered by a passage."""
    B.set_obj(name)
    over, t = 1.35, 0.30
    wx0, wx1, wz0, wz1 = x0 + 0.35, x1 - 0.35, z0 + over, z1 - over
    ye, yr, zm = fl + 3.25, fl + 3.72, (z0 + z1) / 2
    slope = (yr - ye) / (zm - z0)
    top = ye - t + slope * over
    B.roof("x", x0, x1, [(z0, ye), (zm, yr), (z1, ye)], t=t)
    sill, head = fl + 0.92, fl + 2.24
    for w, bays, drs, north in ((wall_n(B, wx0, wx1, wz0), bays_n, doors_n, True), (wall_s(B, wx0, wx1, wz1), bays_s, doors_s, False)):
        U = (lambda a, b: (wx1 - b, wx1 - a)) if north else (lambda a, b: (a - wx0, b - wx0))
        ub, ud = [U(*r) for r in bays], [U(*r) for r in drs]
        w.holes(B.Board, 0, w.L, fl, top, [(a, b, sill, top - 0.03) for a, b in ub] + [(a, b, fl, fl + 2.24) for a, b in ud], reveal=0.14, col=MINT)
        plinth(B, w, bot, fl)
        for a, b in ub:
            ribbon(B, w, a, b, sill, head, pitch=1.3)
            n = max(1, round((b - a) / 1.3))
            for i in range(1, n):                        # aluminium battens carry the mullion lines up over plywood
                u = a + (b - a) * i / n
                w.b(B.Metal, u - 0.025, u + 0.025, head, top - 0.03, -0.05, 0.0, ALU, top=False)
            w.q(B.Plaster, a, b, head, top - 0.03, -0.045, MINT_PANEL)
            room(B, w, a, b, fl, fl + 2.72, width=8.4, desks=desks)
        for a, b in ud:
            doors(B, w, a, b, fl, fl + 2.24, DOOR_PLUM, ALU)
            stoop(B, w, a - 0.3, b + 0.3, fl)
        nb = round(w.L / 2.6)
        for i in range(nb + 1):                          # projecting glulam beams
            u = min(max(w.L * i / nb, 0.09), w.L - 0.09)
            w.b(B.Plaster, u - 0.075, u + 0.075, top - 0.36, top + 0.01, 0.0, over - 0.12, GLULAM, top=False, bottom=True)
        for f in (0.22, 0.62, 0.9):
            downspout(B, w, w.L * f + 0.25, fl - 0.5, top - 0.02)
    for w, west in ((wall_w(B, wz0, wz1, wx0), True), (wall_e(B, wz0, wz1, wx1), False)):
        mid = w.L / 2
        dr = [] if west and open_w else [(mid - 0.95, mid + 0.95)]
        ops = [(a, b, fl, fl + 2.24) for a, b in dr]
        if west and open_w:
            ops = [(open_w[0] - wz0, open_w[1] - wz0, fl, fl + 2.7)]
        w.holes(B.Board, 0, w.L, fl, top, ops, reveal=0.14, col=MINT)
        B.face(B.Board, [w.p(0, top), w.p(w.L, top), w.p(mid, yr - t)], [(0, 0), (w.L / 2.4, 0), (mid / 2.4, 0.2)], MINT)
        plinth(B, w, bot, fl)
        for a, b in dr:
            doors(B, w, a, b, fl, fl + 2.24, DOOR_PLUM, ALU)
            stoop(B, w, a - 0.3, b + 0.3, fl)
            w.q(B.Plaster, a, b, fl, fl + 2.24, -0.6, CHARCOAL)
    B.solid(wx0, wx1, bot, yr, wz0, wz1)
    return lambda z: ye + slope * (min(z - z0, z1 - z))


def build_atkinson(fp):
    p = fp["pts"]
    x0, x1, z0, z1 = footprint_extent(p)
    min_dem = min(dem(*q) for q in p)
    bot = min_dem - BURIAL_DEPTH
    B = School("AT", 5800)

    # Building outlines come straight from the surveyed ring.
    ax0, ax1, az0, az1 = (p[1][0] + p[2][0]) / 2, (p[0][0] + p[21][0]) / 2, (p[0][1] + p[1][1]) / 2, p[2][1]
    bx0, bx1, bz0, bz1 = (p[6][0] + p[7][0]) / 2, (p[8][0] + p[9][0]) / 2, (p[6][1] + p[9][1]) / 2, (p[7][1] + p[8][1]) / 2
    cx0, cx1, cz0, cz1 = (p[16][0] + p[19][0]) / 2, (p[17][0] + p[18][0]) / 2, (p[18][1] + p[19][1]) / 2, (p[16][1] + p[17][1]) / 2
    lz0, lz1 = p[20][1], p[14][1]
    pw0, pe1 = p[4][0], p[11][0]

    fa = max_dem(ax0, ax1, az0, az1) + 0.06
    fb = max_dem(bx0, bx1, bz0, bz1) + 0.02
    fc = max_dem(cx0, cx1, cz0, cz1) + 0.04
    ra = fa + 3.55                                   # building A low roof

    # ---- Building A: administration, gym and cafeteria ----
    B.set_obj("A_Main")
    wx0, wx1, wz0, wz1 = ax0 + 0.22, ax1 - 0.22, az0 + 0.22, az1 - 1.0
    B.roof("x", ax0, ax1, [(az0, ra), (az1, ra)], t=0.26)
    top = ra - 0.25
    wn = wall_n(B, wx0, wx1, wz0)
    U = lambda x: wx1 - x
    bank = 9.4                                       # painted window bank at the east end, brick beyond
    sill, head = fa + 0.92, fa + 2.36
    wn.holes(B.Board, 0, bank, fa, top, [(0.35, bank - 0.25, sill, top - 0.03)], reveal=0.14, col=MINT)
    ribbon(B, wn, 0.35, bank - 0.25, sill, head, pitch=1.26, rail=fa + 1.62, blind=0.3)
    for i in range(1, 7):
        u = 0.35 + (bank - 0.6) * i / 7
        wn.b(B.Metal, u - 0.03, u + 0.03, head, top - 0.03, -0.05, 0.0, ALU, top=False)
    wn.q(B.Plaster, 0.35, bank - 0.25, head, top - 0.03, -0.045, MINT_PANEL)
    room(B, wn, 0.35, bank - 0.25, fa, fa + 2.9, width=8.8, desks=3, arts=("HALL",))
    service = [(U(1369.6), U(1368.5), 2.14), (U(1361.3), U(1358.9), 2.5), (U(1341.6), U(1340.5), 2.14)]
    wn.holes(B.Brick, bank, wn.L, fa, top, [(a, b, fa, fa + h) for a, b, h in service], reveal=0.16, col=AT_BRICK)
    for a, b, h in service:
        doors(B, wn, a, b, fa, fa + h, srgb(120, 104, 96), ALU, leaves=2 if b - a > 1.5 else 1, glazed=False)
        stoop(B, wn, a - 0.25, b + 0.25, fa, depth=1.3)
    plinth(B, wn, bot, fa)

    # Raised metal wall lettering, exactly as photographed beside the window bank.
    B.set_obj("A_Signs")
    for text, h, v in (("GEORGE H ATKINSON", 0.34, 2.62), ("ELEMENTARY SCHOOL", 0.34, 2.12), ("5800 SE DIVISION", 0.19, 1.76)):
        letters(B, wn, text, bank + 3.45, fa + v, h, sides=h > 0.3)

    B.set_obj("A_Main")
    we = wall_e(B, wz0, lz0, wx1)                    # brick flank beside the entry walk, clerestory above
    we.holes(B.Brick, 0, we.L, fa, top, [(1.0, 2.1, fa, fa + 2.14)], reveal=0.16, col=AT_BRICK)
    doors(B, we, 1.0, 2.1, fa, fa + 2.14, DOOR_BLUE, ALU, leaves=1, glazed=False)
    stoop(B, we, 0.8, 2.3, fa, depth=1.2)
    plinth(B, we, bot, fa)
    we2 = wall_e(B, lz1, wz1, wx1)
    we2.q(B.Brick, 0, we2.L, fa, top, 0, AT_BRICK)
    plinth(B, we2, bot, fa)
    ww = wall_w(B, wz0, wz1, wx0)                    # locker-room side: brick with a high strip window
    ww.holes(B.Brick, 0, ww.L, fa, top, [(3.0, 15.0, fa + 2.3, fa + 3.0), (18.0, 27.0, fa + 2.3, fa + 3.0), (31.2, 33.2, fa, fa + 2.24)],
             reveal=0.16, col=AT_BRICK)
    for a, b in ((3.0, 15.0), (18.0, 27.0)):
        ribbon(B, ww, a, b, fa + 2.3, fa + 3.0, pitch=1.2, blind=0)
        room(B, ww, a, b, fa + 1.2, fa + 3.2, depth=2.2, width=12, desks=0, arts=("HALL",))
    doors(B, ww, 31.2, 33.2, fa, fa + 2.24, DOOR_BLUE, ALU)
    ww.q(B.Plaster, 31.2, 33.2, fa, fa + 2.24, -0.6, CHARCOAL)
    stoop(B, ww, 30.9, 33.5, fa)
    plinth(B, ww, bot, fa)
    ws = wall_s(B, wx0, wx1, wz1)                    # courtyard side: mint siding, beams, windows
    bays = [(pw0 + 3.0 - wx0, pw0 + 18.5 - wx0), (pw0 + 20.5 - wx0, pe1 - 3.1 - wx0), (pe1 + 0.8 - wx0, ws.L - 0.8)]
    gaps = [(pw0 - wx0 + 0.15, pw0 + 2.1 - wx0), (pe1 - 2.35 - wx0, pe1 - 0.15 - wx0)]
    ws.holes(B.Board, 0, ws.L, fa, top, [(a, b, sill, head) for a, b in bays] + [(a, b, fa, fa + 2.5) for a, b in gaps], reveal=0.14, col=MINT)
    plinth(B, ws, bot, fa)
    for a, b in bays:
        ribbon(B, ws, a, b, sill, head, pitch=1.2)
        room(B, ws, a, b, fa, fa + 2.95, width=8.0, desks=3)
    for i in range(27):
        u = 0.1 + (ws.L - 0.2) * i / 26
        ws.b(B.Plaster, u - 0.07, u + 0.07, top - 0.34, top, 0.0, 0.88, GLULAM, top=False, bottom=True)
    B.solid(wx0, wx1, bot, ra, wz0, wz1)

    # ---- Barrel-vault gymnasium ----
    B.set_obj("A_GymVault")
    gx0, gx1, gz0, gz1 = ax0 + 2.55, ax0 + 41.1, az0 + 7.4, az0 + 25.6
    half, rise = (gx1 - gx0) / 2, 8.4
    gxm, R = (gx0 + gx1) / 2, (half * half + rise * rise) / (2 * rise)
    vault = lambda x, k=0.0: ra + rise - R + math.sqrt(max(0.0, (R + k) ** 2 - (x - gxm) ** 2))
    half_a, N = math.asin(half / R), 32
    arc = [(gxm + R * math.sin(-half_a + 2 * half_a * i / N), ra + rise - R + R * math.cos(-half_a + 2 * half_a * i / N)) for i in range(N + 1)]
    bk = B.buckets.setdefault((B.obj, B.Roof), Bucket())
    o = len(bk.v)
    for i, (x, y) in enumerate(arc):
        for z in (gz1 + 0.35, gz0 - 0.35):
            bk.v.append((x, y, z)); bk.uv.append((z / 9.0, i * (2 * half_a * R / N) / 9.0)); bk.c.append(VAULT)
    for i in range(N):
        bk.f.append((o + 2 * i, o + 2 * i + 2, o + 2 * i + 3, o + 2 * i + 1)); bk.s.append(True)
    for i in range(N):                               # rolled metal fascia and soffit at both gable ends
        (xa, ya), (xb, yb) = arc[i], arc[i + 1]
        for z, sg in ((gz0 - 0.35, -1), (gz1 + 0.35, 1)):
            B.oquad(B.Metal, [(xa, ya - 0.24, z), (xb, yb - 0.24, z), (xb, yb, z), (xa, ya, z)], (0, 0, sg), FASCIA_BLUE)
            B.oquad(B.Metal, [(xa, ya - 0.24, z), (xb, yb - 0.24, z), (xb, yb - 0.24, z - sg * 0.35), (xa, ya - 0.24, z - sg * 0.35)], DOWN, GLULAM)
    for k in range(5):                               # standing seams following the curve
        z = gz0 + 1.4 + (gz1 - gz0 - 2.8) * k / 4
        for i in range(0, N, 2):
            (xa, ya), (xb, yb) = arc[i], arc[i + 2]
            B.oquad(B.Metal, [(xa, ya + 0.05, z - 0.04), (xb, yb + 0.05, z - 0.04), (xb, yb + 0.05, z + 0.04), (xa, ya + 0.05, z + 0.04)], UP, VAULT)
    cw0, cw1 = gx0 + 8.2, gx1 - 7.2                  # clerestory run; louvres either side of the siding panel
    wg = wall_n(B, gx0, gx1, gz0)
    G = lambda x: gx1 - x
    vs, vh = ra + 0.35, ra + 1.75
    for (xa, _), (xb, _) in zip(arc, arc[1:]):
        lo = ra
        ya, yb = vault(xa) - 0.1, vault(xb) - 0.1
        if xa >= cw0 - 0.9 and xb <= cw1 + 0.9:
            lo = vh
        B.oquad(B.Board, [(xa, lo, gz0), (xb, lo, gz0), (xb, max(yb, lo), gz0), (xa, max(ya, lo), gz0)], (0, 0, -1), GLULAM)
        B.oquad(B.Plaster, [(xa, ra, gz1), (xb, ra, gz1), (xb, max(yb, ra), gz1), (xa, max(ya, ra), gz1)], (0, 0, 1), WARM_WHITE)
    inner = [(a, b) for (a, _), (b, _) in zip(arc, arc[1:]) if a >= cw0 - 0.9 and b <= cw1 + 0.9]
    cw0, cw1 = inner[0][0], inner[-1][1]
    wg.holes(B.Board, G(cw1), G(cw0), ra, vh, [(G(cw1) + 0.1, G(cw0) - 0.1, vs, vh - 0.05)], reveal=0.2, col=GLULAM, grime=False)
    ribbon(B, wg, G(cw1) + 0.1, G(cw0) - 0.1, vs, vh - 0.05, pitch=1.3, blind=0)
    room(B, wg, G(cw1) + 0.1, G(cw0) - 0.1, ra + 0.02, ra + 3.0, depth=3.5, width=12, desks=0, arts=("HALL",))
    for k in range(15):
        v = ra + 0.35 + k * 0.42
        xe = gxm - math.sqrt(max(0.0, R * R - (v + 0.25 - ra - rise + R) ** 2)) + 0.25
        for a, b in ((xe, cw0 - 0.15), (cw1 + 0.15, 2 * gxm - xe)):
            if b - a > 0.3:
                wg.B.quad(B.Metal, [wg.p(G(b), v, 0.14), wg.p(G(a), v, 0.14), wg.p(G(a), v + 0.24, 0.02), wg.p(G(b), v + 0.24, 0.02)], ALU)
    for x in (gx0 + 7.9, gx0 + 8.75):                # boiler flue pair from the 1950s photograph, now one tall one short
        B.cyl(B.Metal, (x, ra, gz0 - 1.5), (x, ra + (9.0 if x < gx0 + 8 else 5.2), gz0 - 1.5), 0.24, 0.24, 10, GALV)
    B.bar((gx0 + 7.9, ra + 7.0, gz0 - 1.5), (gx0 + 7.9, ra + 7.0, gz0), 0.03, GALV, 5)
    B.solid(gx0 + 4, gx1 - 4, ra, ra + 5.6, gz0, gz1)

    # ---- Raised cafeteria / stage block with east clerestory ----
    B.set_obj("A_Cafeteria")
    qx0, qz0, qz1, rc = ax0 + 41.6, az0 + 6.9, az0 + 24.7, fa + 5.3
    ct = rc - 0.25
    B.roof("x", qx0 - 0.2, ax1 + 0.25, [(qz0 - 0.3, rc), (qz1 + 0.3, rc)], t=0.28)
    for w in (wall_n(B, qx0, wx1, qz0), wall_s(B, qx0, wx1, qz1), wall_w(B, qz0, qz1, qx0)):
        w.q(B.Board, 0, w.L, ra - 0.02, ct, 0, MINT)
    wq = wall_e(B, qz0, qz1, wx1)
    wq.holes(B.Brick, 0, wq.L, ra - 0.28, ct, [(0.5, wq.L - 0.5, ra + 0.15, ct - 0.12)], reveal=0.16, col=AT_BRICK, grime=False)
    ribbon(B, wq, 0.5, wq.L - 0.5, ra + 0.15, ct - 0.12, pitch=1.2, blind=0.25)
    room(B, wq, 0.5, wq.L - 0.5, ra - 0.2, ct - 0.02, depth=4.0, width=17, desks=0, arts=("HALL",))
    B.solid(qx0, wx1, ra, rc, qz0, qz1)

    # ---- Glazed entry link A-C with the Division St canopy ----
    B.set_obj("Entry_Link")
    lx0, lx1, rl = wx1, cx0 + 0.35, fa + 3.3
    B.roof("x", lx0 - 0.1, lx1 + 0.1, [(lz0 - 2.5, rl), (lz1 + 0.9, rl)], t=0.3)
    we_n, we_s = wall_n(B, lx0, lx1, lz0 + 0.2), wall_s(B, lx0, lx1, lz1 - 0.2)
    lt = rl - 0.29
    for w, drs in ((we_n, ((1.35, 3.25), (4.35, 6.25))), (we_s, ((3.9, 5.8),))):
        plinth(B, w, bot, fa)
        edges = [0.0] + [e for d in drs for e in d] + [w.L]
        for a, b in drs:
            doors(B, w, a, b, fa, lt, DOOR_BLUE, ALU, transom=fa + 2.2)
            if w is we_s:
                stoop(B, w, a - 0.4, b + 0.4, fa)
        for a, b in zip(edges[0::2], edges[1::2]):
            w.b(B.Plaster, a, b, fa, fa + 0.42, -0.14, 0.02, MINT_PANEL, ends=False)
            ribbon(B, w, a, b, fa + 0.46, lt, pitch=1.25, rail=fa + 2.2, blind=0)
        for u in (0.1, *(e for d in drs for e in d), w.L - 0.1):
            w.b(B.Board, u - 0.07, u + 0.07, fa, lt, -0.3, -0.13, FIR, top=False)
    B.oquad(B.Signage, [(lx0, fa, lz0 + 0.2), (lx1, fa, lz0 + 0.2), (lx1, fa, lz1 - 0.2), (lx0, fa, lz1 - 0.2)], UP)
    bk = B.buckets[(B.obj, B.Signage)]
    u0, v0, u1, v1 = ATLAS["TILE"]
    bk.uv[-4:] = [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]
    for z in (lz0 + 3.0, lz0 + 6.0, lz0 + 9.0):
        B.quad(B.Signage, [(lx0 + 1, lt - 0.05, z - 0.14), (lx1 - 1, lt - 0.05, z - 0.14), (lx1 - 1, lt - 0.05, z + 0.14), (lx0 + 1, lt - 0.05, z + 0.14)], WHITE, ATLAS["LIGHT"])
    for x, z in ((lx0 + 1.2, lz0 + 5.5), (lx1 - 1.2, lz0 + 7.0)):
        B.box(B.Board, (x, fa + 0.43, z), (0.42, 0.06, 1.8), DESK)
        B.box(B.Metal, (x, fa + 0.2, z), (0.08, 0.4, 1.5), GALV, skip="tb")
    B.oquad(B.Signage, [(lx0 + 0.02, fa, lz0 + 0.3), (lx0 + 0.02, fa, lz1 - 0.3), (lx0 + 0.02, lt, lz1 - 0.3), (lx0 + 0.02, lt, lz0 + 0.3)], (1, 0, 0))
    u0, v0, u1, v1 = ATLAS["LOBBY"]
    bk.uv[-4:] = [(u1, v0), (u1, v1), (u0, v1), (u0, v0)] if bk.v[-3][1] > fa + 1 else [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]
    for i in range(5):                               # exposed glulams run out to carry the canopy
        u = 0.35 + (we_n.L - 0.7) * i / 4
        we_n.b(B.Plaster, u - 0.08, u + 0.08, lt - 0.34, lt, 0.0, 2.45, GLULAM, top=False, bottom=True)
    wf = wall_n(B, lx0, lx1, lz0 - 2.5)
    wf.b(B.Metal, 0.0, wf.L, rl - 0.34, rl + 0.16, 0.0, 0.07, FASCIA_BLUE, bottom=True)
    letters(B, wf, "ATKINSON ELEMENTARY SCHOOL", wf.L / 2, rl - 0.25, 0.33, d=lambda u: 0.07, depth=0.05, col=WARM_WHITE)
    for f in (0.3, 0.7):
        B.quad(B.Signage, [we_n.p(we_n.L * f - 0.3, lt - 0.03, 0.9), we_n.p(we_n.L * f + 0.3, lt - 0.03, 0.9),
                           we_n.p(we_n.L * f + 0.3, lt - 0.03, 1.4), we_n.p(we_n.L * f - 0.3, lt - 0.03, 1.4)][::-1], WHITE, ATLAS["WARM"])
    B.solid(lx0, lx1, bot, rl, lz0 + 0.1, lz1 - 0.1)

    # ---- Classroom buildings B (south) and C (north-east) ----
    room_w = (cx1 - cx0) / 7
    bays_c = [(cx0 + 0.9 + i * room_w, cx0 + i * room_w + room_w - 0.5) for i in range(7)]
    dcs = [(cx0 + 2 * room_w + 0.6, cx0 + 2 * room_w + 2.5), (cx0 + 5 * room_w + 0.6, cx0 + 5 * room_w + 2.5)]
    bays_cs = [(a + (2.4 if i in (2, 5) else 0), b) for i, (a, b) in enumerate(bays_c)]
    yc = classroom_building(B, "C_Classrooms", cx0, cx1, cz0, cz1, bot, fc, bays_c, bays_cs, [], dcs, open_w=(lz0 + 0.3, lz1 - 0.3))
    rw = (bx1 - bx0) / 8
    bays_b = [(bx0 + 0.9 + i * rw, bx0 + (i + 1) * rw - 0.5) for i in range(8)]
    pass_w, pass_e = (pw0 + 0.15, pw0 + 2.1), (pe1 - 2.35, pe1 - 0.15)
    bays_bn = [(a, b) for a, b in bays_b if b < pass_w[0] or (a > pass_w[1] and b < pass_e[0]) or a > pass_e[1]]
    dbs = [(bx0 + rw + 0.3, bx0 + rw + 2.2), (bx0 + 6 * rw + 0.3, bx0 + 6 * rw + 2.2)]
    bays_bs = [(a + (2.0 if i in (1, 6) else 0), b) for i, (a, b) in enumerate(bays_b)]
    yb = classroom_building(B, "B_Classrooms", bx0, bx1, bz0, bz1, bot, fb, bays_bn, bays_bs, [], dbs)

    # ---- Glazed courtyard passages A-B (floors slope between the two levels) ----
    B.set_obj("Courtyard_Passages")
    for xa, xb in (pass_w, pass_e):
        za, zb = wz1, bz0 + 1.35
        rp = fa + 2.95
        B.roof("z", za - 0.1, zb, [(xa - 0.35, rp), (xb + 0.35, rp)], t=0.25)
        for w in (wall_w(B, za, zb, xa), wall_e(B, za, zb, xb)):
            plinth(B, w, bot, fb)
            w.q(B.Plaster, 0, w.L, fb, fa + 0.86, 0, MINT_PANEL, grime=True)
            ribbon(B, w, 0, w.L, fa + 0.92, rp - 0.24, pitch=1.5, rail=fa + 2.0, blind=0)
            w.q(B.Plaster, 0, w.L, fb, fa + 0.86, -0.12, CREAM)
            for i in range(5):                       # tubular steel seismic columns
                u = 0.25 + (w.L - 0.5) * i / 4
                w.b(B.Metal, u - 0.06, u + 0.06, fb - 0.6, rp - 0.25, 0.06, 0.18, srgb(112, 74, 60), top=False)
        B.oquad(B.Concrete, [(xa, fa, za), (xb, fa, za), (xb, fb, zb), (xa, fb, zb)], UP, srgb(150, 156, 158))
        B.quad(B.Signage, [((xa + xb) / 2 - 0.1, rp - 0.3, za + 1), ((xa + xb) / 2 + 0.1, rp - 0.3, za + 1),
                           ((xa + xb) / 2 + 0.1, rp - 0.3, zb - 1), ((xa + xb) / 2 - 0.1, rp - 0.3, zb - 1)], WHITE, ATLAS["LIGHT"])
        B.solid(xa, xb, bot, rp, za, zb)

    # ---- Rooftop equipment and the 2024 solar arrays ----
    B.set_obj("Rooftop")
    flat_a = lambda z: ra
    solar(B, ax0 + 2.6, ax0 + 29.0, az1 - 7.3, az1 - 2.3, flat_a)
    solar(B, ax0 + 32.0, ax0 + 60.0, az1 - 7.3, az1 - 2.3, flat_a)
    zc, zb_ = (cz0 + cz1) / 2, (bz0 + bz1) / 2
    solar(B, cx0 + 1.3, cx1 - 7.4, cz0 + 4.2, cz0 + 9.4, yc)
    solar(B, cx0 + 1.3, cx0 + 35.5, cz1 - 9.2, cz1 - 3.9, yc)
    solar(B, cx0 + 38.4, cx1 - 2.0, cz1 - 9.2, cz1 - 3.9, yc)
    solar(B, bx0 + 2.2, bx0 + 46.8, bz0 + 3.0, bz0 + 8.5, yb)
    solar(B, bx0 + 48.2, bx0 + 68.3, bz0 + 3.0, bz0 + 8.5, yb)
    solar(B, bx0 + 17.5, bx0 + 68.3, bz1 - 8.0, bz1 - 2.6, yb)
    rooftop_vents(B, [(cx0 + 4 + i * 8.2, zc + (1.8 if i % 2 else -1.8)) for i in range(7)], yc(zc) - 0.05)
    rooftop_vents(B, [(bx0 + 4.5 + i * 9.0, zb_ + (1.8 if i % 2 else -1.8)) for i in range(7)], yb(zb_) - 0.05)
    rooftop_vents(B, [(ax0 + 33 + i * 2.6, az0 + 5.4) for i in range(6)], ra)
    hvac(B, ax0 + 52.4, az0 + 2.9, ra, 1.9, 1.9, 1.1)
    hvac(B, ax0 + 9.6, az0 + 3.2, ra, 1.8, 1.5, 0.9)
    rooftop_vents(B, [(ax1 - 3.2, qz0 + 3.6), (ax1 - 3.2, qz1 - 4.0)], rc)

    # ---- Entry walk, flagpole garden, courtyard and street furniture ----
    B.set_obj("Site")
    ex0, ex1, ez = lx0 + 0.5, lx1 - 0.6, lz0 + 0.15
    B.box(B.Concrete, ((ex0 + ex1) / 2, fa - 0.5, ez - 1.6), (ex1 - ex0, 0.98, 3.2), PAVING, skip="b")
    B.floor(ex0, ex1, ez - 3.2, ez, fa - 0.01)
    zr = az0 + 8.0
    B.ramp(ex0 + 0.9, ex1 - 0.9, zr, dem((ex0 + ex1) / 2, zr) + WALK_LIFT, ez - 3.2, fa - 0.01)
    B.drape(B.Concrete, ex0 + 0.9, ex1 - 0.9, az0 - 6.6, zr, WALK_LIFT, 3.6, PAVING)
    zt = az0 - 6.3                                   # yellow tactile strip at the Division St sidewalk
    ty = lambda x, z: dem(x, z) + WALK_LIFT + 0.03
    B.quad(B.Metal, [(x, ty(x, z), z) for x, z in ((ex0 + 1.2, zt + 0.6), (ex1 - 1.2, zt + 0.6), (ex1 - 1.2, zt), (ex0 + 1.2, zt))], srgb(236, 190, 40))
    fx, fz = ax1 + 11.2, az0 + 0.4
    fy = dem(fx, fz)
    B.cyl(B.Concrete, (fx, fy - 0.4, fz), (fx, fy + 0.14, fz), 2.6, 2.6, 16, PAVING)
    flagpole(B, fx, fz, fy + 0.12, 10.0)
    for i in range(7):                               # curved planting bed round the flag plaza
        a = math.radians(-30 + i * 32)
        sx, sz = fx + 3.5 * math.cos(a), fz + 3.5 * math.sin(a)
        B.shrub(sx, dem(sx, sz) - 0.05, sz, 0.62, 0.7, srgb(150, 84, 108) if i % 3 == 0 else HEDGE)
    bike_rack(B, ex1 + 0.7, lz0 - 6.2, dem(ex1 + 0.7, lz0 - 6.2) + 0.03, math.pi / 2)
    for i in range(5):
        x, z = wx1 - 1.0 - i * 1.9, az0 - 0.9
        B.shrub(x, dem(x, z) - 0.1, z, 0.75, 0.95, srgb(160, 62, 92) if i == 3 else HEDGE)
    for z in (az0 + 5.2, az0 + 7.0, az0 + 9.0, az0 + 11.2):
        B.shrub(wx1 + 0.75, dem(wx1, z) - 0.1, z, 0.55, 1.1, HEDGE)

    # Double-faced readerboard on the front lawn, square to Division St traffic.
    sx, sz = ax1 - 15.5, az0 - 3.2
    sy = dem(sx, sz)
    for dz in (-1.3, 1.3):
        B.box(B.Metal, (sx, sy + 1.0, sz + dz), (0.14, 2.9, 0.14), IRON_BLACK, skip="b")
    B.box(B.Metal, (sx, sy + 1.66, sz), (0.22, 1.5, 2.56), IRON_BLACK)
    for w, d in ((wall_e(B, sz - 1.22, sz + 1.22, sx), 0.12), (wall_w(B, sz - 1.22, sz + 1.22, sx), 0.12)):
        w.q(B.Signage, 0, w.L, sy + 0.97, sy + 2.35, d, WHITE, ATLAS["READER"])
    B.prop(sx, sz, sy, (0.3, 2.4, 2.9))
    for x in (1355.2, 1357.5):                       # dumpsters beside the loading door
        y = dem(x, az0 - 1.0)
        B.box(B.Metal, (x, y + 0.72, az0 - 1.0), (1.9, 1.2, 1.1), srgb(176, 180, 178), skip="b")
        B.box(B.Metal, (x, y + 1.36, az0 - 1.0), (1.96, 0.08, 1.16), CHARCOAL)
        B.prop(x, az0 - 1.0, y, (1.96, 1.4, 1.16))
    B.drape(B.Concrete, 1358.0, 1364.0, az0 - 6.0, az0 - 1.3, 0.06, 3.0, PAVING)

    # Courtyard: gravel court, radial raised beds, two small trees and planting against the glass.
    kx0, kx1, kz0, kz1 = pass_w[1] + 0.3, pass_e[0] - 0.3, wz1 + 0.1, bz0 + 1.25
    B.drape(B.Plaster, kx0, kx1, kz0, kz1, 0.05, 5.0, GRAVEL)
    gcx, gcz = pw0 + 18.6, (kz0 + kz1) / 2 - 1.0
    for ring_r, count in ((3.0, 5), (5.0, 7)):
        for i in range(count):
            a = math.radians(15 + 150 * i / (count - 1)) if ring_r < 4 else math.radians(5 + 170 * i / (count - 1))
            x, z = gcx - ring_r * 1.25 * math.cos(a), gcz + ring_r * math.sin(a) - 1.2
            raised_bed(B, x, z, 1.7, 0.9, yaw=a + math.pi / 2)
    B.tree(kx0 + 5.0, kz0 + 7.5, 6.2, 2.7)
    B.tree(kx1 - 8.0, kz0 + 8.0, 7.0, 3.1)
    for i in range(7):
        x = kx0 + 2.0 + i * (kx1 - kx0 - 4.0) / 6
        B.shrub(x, dem(x, kz0 + 0.9) - 0.05, kz0 + 0.9, 0.6, 0.8, HEDGE, 5)
    return B, (x0, x1, z0, z1), min_dem

# =============================================================================
# 5. HERO 2: CRESTON ELEMENTARY (4701 SE BUSH ST)
# =============================================================================

def creston_wall(B, w, bot, fl, top, bays=(), drs=(), sill=0.86, head=2.66, pitch=1.15, desks=3, base=True, mat=None, col=BOARD_GREY,
                 rooms=True, hood=True, depth=5.6, base_h=0.80, blind=0.6):
    """Creston wall: brick base with rowlock cap, teal steel sash, board siding, service doors under steel hoods."""
    mat = mat or B.Board
    dh = fl + 2.5
    w.holes(mat, 0, w.L, fl, top, [(a, b, fl + sill, fl + head) for a, b in bays] + [(a, b, fl, dh) for a, b in drs], reveal=0.15, col=col)
    plinth(B, w, bot, fl)
    if base:
        edges = [0.0] + sorted(e for d in drs for e in d) + [w.L]
        for a, b in zip(edges[0::2], edges[1::2]):
            w.b(B.Brick, a, b, fl, fl + base_h - 0.07, 0.0, 0.05, CR_BRICK, top=False)
            w.b(B.Brick, a, b, fl + base_h - 0.07, fl + base_h, 0.0, 0.09, mul(CR_BRICK, 0.85), bottom=True)
    for a, b in bays:
        ribbon(B, w, a, b, fl + sill, fl + head, pitch=pitch, col=TEAL, rail=fl + sill + (head - sill) * 0.36, blind=blind)
        if rooms:
            room(B, w, a, b, fl, fl + max(head + 0.25, 2.9), width=8.4, desks=desks, depth=depth)
    for a, b in drs:
        doors(B, w, a, b, fl, dh, DOOR_TEAL, TEAL, transom=fl + 2.1)
        w.q(B.Plaster, a, b, fl, dh, -0.7, CHARCOAL)
        stoop(B, w, a - 0.35, b + 0.35, fl)
        if hood:                                     # sloped steel door hood
            ua, ub, v1, v0 = a - 0.3, b + 0.3, min(fl + 3.0, top), fl + 2.55
            B.oquad(B.Metal, [w.p(ua, v0, 1.25), w.p(ub, v0, 1.25), w.p(ub, v1, 0.03), w.p(ua, v1, 0.03)], UP, GALV)
            B.oquad(B.Metal, [w.p(ua, v0 - 0.02, 1.25), w.p(ub, v0 - 0.02, 1.25), w.p(ub, v1 - 0.04, 0.03), w.p(ua, v1 - 0.04, 0.03)], DOWN, TEAL)
            w.b(B.Metal, ua, ub, v0 - 0.12, v0, 1.2, 1.26, TEAL)


def rake(B, w, v0, va, vb, mat, col):
    """Siding infill between a level wall top and a sloping roof."""
    B.quad(mat, [w.p(0, v0), w.p(w.L, v0), w.p(w.L, vb), w.p(0, va)], col)


def stucco_wall(B, w, v0, v1, band=None, coping=True):
    w.q(B.Plaster, 0, w.L, v0, v1, 0, STUCCO)
    if band:
        w.b(B.Plaster, 0, w.L, band, band + 0.05, 0.0, 0.03, mul(STUCCO, 0.8), ends=False, bottom=True)
    if coping:
        w.b(B.Metal, -0.06, w.L + 0.06, v1 - 0.04, v1 + 0.12, -0.3, 0.06, TEAL, bottom=True)


def build_creston(fp):
    p = fp["pts"]
    x0, x1, z0, z1 = footprint_extent(p)
    min_dem = min(dem(*q) for q in p)
    bot = min_dem - BURIAL_DEPTH
    B = School("CR", 4701)
    fl = 69.25
    assert fl > max_dem(x0, x1, z0, z1, 24), "Creston floor must clear the terrain"
    F = {"fascia": TEAL, "soffit": WARM_WHITE}

    # Surveyed control lines (ring order: north-west gym, down the finger side, Bush St front, back along the court).
    gx0, gx1, gz0, gz1 = p[5][0], p[2][0], p[4][1], p[5][1]
    ww_x, we_x = p[7][0], (p[46][0] + p[45][0]) / 2
    sn_z, ss_z = (p[44][1] + p[45][1]) / 2, (p[28][1] + p[29][1]) / 2
    ad_x0, ad_x1, ad_z1 = p[29][0], p[35][0], p[30][1]
    ad_z0 = p[43][1] + 9.1                           # stage wall; the survey line includes the old play canopy
    bo_x0, bo_z0, bo_z1 = ad_x1 - 9.0, p[42][1], p[40][1]
    ca_x1, ca_z0, ca_z1 = p[39][0], p[40][1], p[38][1]
    se_x1, se_z1 = p[37][0], p[36][1]

    # ---- Gymnasium: double-height concrete box with projecting columns ----
    B.set_obj("Gymnasium")
    gt = fl + 7.0
    lx = gx0 - 5.4                                   # low locker strip seen on the plan and aerial, absent from the survey
    for w, piers in ((wall_n(B, gx0, gx1, gz0), 6), (wall_s(B, gx0, gx1, gz1), 6), (wall_w(B, gz0, gz1, gx0), 4), (wall_e(B, gz0, gz1, gx1), 4)):
        north = w.n[2] < -0.5
        if north:
            w.holes(B.Plaster, 0, w.L, fl, gt, [(2.6 + i * 4.9, 6.3 + i * 4.9, fl + 4.2, fl + 6.0) for i in range(5)], reveal=0.18, col=STUCCO)
            for i in range(5):
                ribbon(B, w, 2.6 + i * 4.9, 6.3 + i * 4.9, fl + 4.2, fl + 6.0, pitch=1.2, col=TEAL, rail=fl + 5.1, blind=0)
            room(B, w, 2.6, 2.6 + 4 * 4.9 + 3.7, fl + 3.4, fl + 6.6, depth=4.5, width=12, desks=0, arts=("HALL",))
        else:
            w.q(B.Plaster, 0, w.L, fl, gt, 0, STUCCO)
        plinth(B, w, bot, fl, 0.06)
        for i in range(piers):
            u = 0.35 + (w.L - 0.7) * i / (piers - 1)
            w.b(B.Concrete, u - 0.24, u + 0.24, bot if north else fl, gt - 0.3, 0.0, 0.34, CONCRETE_C)
    B.flat(gx0, gx1, gz0, gz1, gt + 0.28, over=0.28, **F)
    for w, s in ((wall_n(B, lx, gx0, gz0 + 0.3), 0), (wall_w(B, gz0 + 0.3, gz1, lx), 1), (wall_s(B, lx, gx0, gz1), 0)):
        creston_wall(B, w, bot, fl, fl + 3.15, [(1.2, 16.2)] if s else [], [], sill=1.9, head=2.7, rooms=False)
        if s:
            room(B, w, 1.2, 16.2, fl + 1.2, fl + 2.95, depth=2.5, width=15, desks=0, arts=("HALL",))
    B.flat(lx, gx0, gz0 + 0.3, gz1, fl + 3.4, over=0.25, **F)
    B.solid(gx0, gx1, bot, gt + 0.3, gz0, gz1)
    B.solid(lx, gx0, bot, fl + 3.4, gz0 + 0.3, gz1)

    # 1967 addition and the connector between the gym and the west wing
    B.set_obj("West_Wing")
    nx1, nz0, nz1 = p[0][0], p[0][1], p[47][1]
    creston_wall(B, wall_e(B, nz0, nz1, nx1), bot, fl, fl + 3.25, [(2.0, 4.6)], [(9.6, 11.5)], sill=1.5, desks=0)
    creston_wall(B, wall_n(B, gx1, nx1, nz0), bot, fl, fl + 3.25)
    creston_wall(B, wall_s(B, we_x, nx1, nz1), bot, fl, fl + 3.25)
    B.flat(we_x - 4.0, nx1, gz1 + 0.3, nz1, fl + 3.5, over=0.25, **F)
    B.flat(gx1 + 0.35, nx1, nz0, gz1 + 0.1, fl + 3.5, over=0.25, **F)
    creston_wall(B, wall_w(B, gz1, p[7][1], gx0), bot, fl, fl + 3.25)
    creston_wall(B, wall_s(B, gx0, ww_x, p[7][1]), bot, fl, fl + 3.25, [], [(2.6, 4.5)])
    B.flat(gx0, we_x - 3.7, gz1 + 0.3, p[7][1], fl + 3.5, over=0.25, **F)
    B.solid(gx0, nx1, bot, fl + 3.5, gz1, p[7][1])
    B.solid(we_x, nx1, bot, fl + 3.5, nz0, nz1)

    # ---- West wing and four finger classrooms ----
    wz0 = p[7][1]
    xe = we_x
    w = wall_e(B, nz1, sn_z, xe)                     # playground side: ribbon windows between two hooded doors
    creston_wall(B, w, bot, fl, fl + 3.1, [(0.8, 8.2), (11.4, 19.8), (21.0, 28.6), (31.8, w.L - 0.8)], [(8.9, 10.7), (29.3, 31.1)], desks=3)
    B.roof("z", wz0 - 0.1, sn_z + 0.2, [(ww_x - 0.3, fl + 3.74), (ww_x + 5.9, fl + 4.2), (xe + 0.55, fl + 3.35)], t=0.26, **F)
    fingers = [(9, 10, 8), (13, 14, 12), (17, 18, 16), (21, 22, 20)]
    for a, b, c in fingers:
        fx0, za, zb, fx1 = (p[a][0] + p[b][0]) / 2, p[a][1], p[b][1], p[c][0]
        tw, te = fl + 2.86, fl + 3.44
        ws, wn = wall_s(B, fx0, fx1 + 0.3, zb), wall_n(B, fx0, fx1 + 0.3, za)
        creston_wall(B, ws, bot, fl, tw, [(ws.L - 5.2, ws.L - 0.9)], [], head=2.62, desks=2, depth=min(6.5, zb - za - 0.5))
        creston_wall(B, wn, bot, fl, tw, [], [(wn.L - 2.7, wn.L - 1.5)])
        rake(B, ws, tw, tw, te, B.Board, BOARD_GREY)
        rake(B, wn, tw, te, tw, B.Board, BOARD_GREY)
        creston_wall(B, wall_w(B, za, zb, fx0), bot, fl, tw)
        B.roof("z", za - 0.4, zb + 0.4, [(fx0 - 0.5, fl + 3.1), (fx1 + 0.3, fl + 3.72)], t=0.24, **F)
        B.solid(fx0, fx1 + 0.3, bot, fl + 3.5, za, zb)
    for a, b in ((7, 8), (11, 12), (15, 16), (19, 20), (23, 24)):
        wg = wall_w(B, p[a][1], p[b][1], (p[a][0] + p[b][0]) / 2)
        creston_wall(B, wg, bot, fl, fl + 3.5, [(1.2, wg.L - 1.2)], [], sill=1.5, head=2.7, rooms=False)
        room(B, wg, 1.2, wg.L - 1.2, fl + 1.0, fl + 2.95, depth=2.4, width=9, desks=0)
    B.solid(ww_x - 0.3, xe, bot, fl + 4.0, wz0, sn_z)

    # South-west kindergarten block
    sx0, sx1, sz0, sz1 = p[25][0], p[27][0], p[25][1], p[26][1]
    w = wall_s(B, sx0, sx1, sz1)
    creston_wall(B, w, bot, fl, fl + 3.3, [(1.2, 8.8), (11.6, 18.0)], [(9.3, 11.1)])
    creston_wall(B, wall_w(B, sz0, sz1, sx0), bot, fl, fl + 3.3, [(1.8, 7.0)], [], sill=1.5, desks=0, depth=2.5)
    creston_wall(B, wall_n(B, sx0, p[24][0], sz0), bot, fl, fl + 3.3)
    creston_wall(B, wall_e(B, ss_z, sz1, sx1), bot, fl, fl + 3.3)
    B.flat(sx0, sx1, sz0, sz1, fl + 3.56, over=0.3, **F)
    B.solid(sx0, sx1, bot, fl + 3.5, sz0, sz1)

    # ---- South wing: ribbon windows below, continuous clerestory monitor above ----
    B.set_obj("South_Wing")
    wxa = p[24][0]
    w = wall_s(B, sx1, ad_x0, ss_z)
    n = 6
    bw = (w.L - 3.4) / n
    creston_wall(B, w, bot, fl, fl + 3.12, [(0.5 + i * bw, 0.5 + (i + 1) * bw - 0.7) for i in range(n)], [(w.L - 2.6, w.L - 0.8)], desks=3)
    w = wall_n(B, xe, ad_x0, sn_z)
    n = 4
    bw = (w.L - 3.6) / n
    creston_wall(B, w, bot, fl, fl + 3.2, [(3.2 + i * bw, 3.2 + (i + 1) * bw - 0.7) for i in range(n)], [(0.7, 2.5)], desks=3)
    mz0, mz1, mx0 = sn_z + 7.7, sn_z + 18.7, wxa + 12.3
    B.roof("x", wxa - 0.1, ad_x0, [(sn_z - 0.45, fl + 3.48), (mz0 + 0.1, fl + 3.66)], t=0.26, **F)
    B.roof("x", wxa - 0.1, mx0, [(mz0 + 0.1, fl + 3.95), (mz1 - 0.1, fl + 3.95)], t=0.3, **F)
    B.roof("x", wxa - 0.1, ad_x0, [(mz1 - 0.1, fl + 3.98), (ss_z + 0.55, fl + 3.36)], t=0.26, **F)
    B.roof("x", mx0 - 0.4, ad_x0, [(mz0 - 0.45, fl + 5.02), (mz1 + 0.45, fl + 5.02)], t=0.24, **F)
    for w, base_v in ((wall_n(B, mx0, ad_x0, mz0), fl + 3.6), (wall_s(B, mx0, ad_x0, mz1), fl + 3.9)):
        ct = fl + 4.79
        w.holes(B.Board, 0, w.L, base_v, ct, [(0.5, w.L - 0.5, base_v + 0.14, ct - 0.06)], reveal=0.15, col=BOARD_GREY, grime=False)
        ribbon(B, w, 0.5, w.L - 0.5, base_v + 0.14, ct - 0.06, pitch=1.4, col=TEAL, blind=0)
        room(B, w, 0.5, w.L - 0.5, base_v, ct - 0.02, depth=3.5, width=13, desks=0, arts=("HALL",))
    wall_w(B, mz0, mz1, mx0).q(B.Board, 0, mz1 - mz0, fl + 3.6, fl + 4.79, 0, BOARD_GREY)
    B.solid(wxa, ad_x0, bot, fl + 4.0, sn_z, ss_z)
    B.solid(mx0, ad_x0, fl + 3.9, fl + 5.0, mz0, mz1)

    # ---- Administration block, splayed entry bays and plaza ----
    B.set_obj("Entry_Block")
    at, band = fl + 4.55, fl + 2.72
    dz = ss_z - 9.0                                  # entry door line, recessed under the auditorium front
    wa, wb = p[31], p[32]                            # west bay: street corner, inner end
    ea, eb = p[33], p[34]                            # east bay: inner end, street corner
    extend = lambda a, b, z: (b[0] + (b[0] - a[0]) * (z - b[1]) / (b[1] - a[1]), z)
    wi, ei = extend(wa, wb, dz), extend(eb, ea, dz)
    splay_w, splay_e = Wall(B, wa, wi), Wall(B, ei, eb)
    for w, ua, ub in ((splay_w, 5.0, 11.4), (splay_e, splay_e.L - 11.4, splay_e.L - 5.0)):
        w.holes(B.Plaster, 0, w.L, fl, at, [(ua, ub, fl + 0.95, fl + 2.5)], reveal=0.16, col=STUCCO)
        ribbon(B, w, ua, ub, fl + 0.95, fl + 2.5, pitch=1.28, col=TEAL, rail=fl + 1.55, blind=0.4)
        room(B, w, ua, ub, fl, fl + 2.8, depth=3.2, width=7, desks=2, arts=("HALL",))
        w.b(B.Plaster, 0, w.L, band, band + 0.05, 0.0, 0.03, mul(STUCCO, 0.8), bottom=True)
        w.b(B.Metal, -0.06, w.L, at - 0.04, at + 0.12, -0.3, 0.06, TEAL, bottom=True)
        plinth(B, w, bot, fl)
    for w in (wall_s(B, p[30][0], wa[0], ad_z1), wall_s(B, eb[0], p[35][0], eb[1]), wall_w(B, ss_z, ad_z1, p[30][0]), wall_e(B, se_z1, eb[1], ad_x1)):
        stucco_wall(B, w, fl, at, band)
        plinth(B, w, bot, fl)
    w = wall_w(B, ad_z0, sn_z, ad_x0)
    creston_wall(B, w, bot, fl, at, [(1.4, 6.6), (11.2, w.L - 1.2)], [(7.6, 9.5)], mat=B.Plaster, col=STUCCO)
    stucco_wall(B, wall_w(B, sn_z, ss_z, ad_x0), fl + 3.0, at)
    w = wall_n(B, ad_x0, bo_x0, ad_z0)
    creston_wall(B, w, bot, fl, at, [(18.6, 24.4)], [(9.0, 10.9), (15.6, 17.5)], mat=B.Plaster, col=STUCCO)
    # One roof slab cut to the splayed plaza outline (auditorium and stage volumes rise through it).
    roof = [(ad_x0 - 0.1, ad_z0 - 0.1), (ad_x1, ad_z0 - 0.1), (ad_x1, eb[1]), eb, ei, wi, wa, (p[30][0] - 0.1, ad_z1)]
    B.poly_flat(B.Roof, roof, at + 0.04, ROOF_GREY)
    for w in (wall_n(B, ad_x0, bo_x0, ad_z0), wall_w(B, ad_z0, sn_z, ad_x0)):
        w.b(B.Metal, -0.06, w.L + 0.06, at - 0.04, at + 0.12, -0.3, 0.06, TEAL, bottom=True)
    B.solid(ad_x0, ad_x1, bot, at, ad_z0, dz - 0.2)
    B.solid(p[30][0], wa[0], bot, at, dz - 0.2, ad_z1)
    B.solid(eb[0], ad_x1, bot, at, dz - 0.2, eb[1])
    for w in (splay_w, splay_e):                     # thick oriented slabs fill the splayed wedges
        B.mark(f"OBOX_{len(B.markers):03d}", w.p(w.L / 2, (bot + at) / 2, -1.5), wall_yaw(w), (w.L, at - bot, 3.0))

    # Auditorium: tapering volume with a bowed stucco front carrying the school name.
    B.set_obj("Auditorium")
    au, xc = fl + 7.5, (wb[0] + ea[0]) / 2
    hs, hn, zn, zf = 11.7, 6.3, ad_z0 + 7.1, wb[1] + 0.05
    front_z = lambda x: zf - 2.3 * ((x - xc) / hs) ** 2
    N = 12
    xs = [xc - hs + 2 * hs * i / N for i in range(N + 1)]
    soff = fl + 2.75
    for xa, xb in zip(xs, xs[1:]):
        lo = soff if wi[0] - 1.0 < (xa + xb) / 2 < ei[0] + 1.0 else at
        w = Wall(B, (xa, front_z(xa)), (xb, front_z(xb)))
        w.q(B.Plaster, 0, w.L, lo, au, 0, STUCCO)
        w.b(B.Metal, 0, w.L, au - 0.04, au + 0.14, -0.3, 0.07, TEAL, ends=False, bottom=True)
    side_w = Wall(B, (xc - hn, zn), (xc - hs, front_z(xs[0])))
    side_e = Wall(B, (xc + hs, front_z(xs[-1])), (xc + hn, zn))
    back = wall_n(B, xc - hn, xc + hn, zn)
    for w in (side_w, side_e, back):
        stucco_wall(B, w, at, au)
    B.poly_flat(B.Roof, [(xc - hn, zn), (xc + hn, zn)] + [(x, front_z(x)) for x in reversed(xs)], au + 0.04, ROOF_GREY)
    st = fl + 5.5
    for w in (wall_n(B, xc - 10.3, xc + 9.2, ad_z0 - 0.02), wall_w(B, ad_z0, zn, xc - 10.3), wall_e(B, ad_z0, zn, xc + 9.2), wall_s(B, xc - 10.3, xc + 9.2, zn)):
        stucco_wall(B, w, at, st)
    B.oquad(B.Roof, [(xc - 10.3, st + 0.04, ad_z0), (xc + 9.2, st + 0.04, ad_z0), (xc + 9.2, st + 0.04, zn), (xc - 10.3, st + 0.04, zn)], UP, ROOF_GREY)
    B.solid(xc - 8.5, xc + 8.5, at, au, zn, zf - 1.2)
    wf = Wall(B, (xc - 5, zf), (xc + 5, zf))
    bow = lambda u: front_z(xc - 5 + u) - zf
    letters(B, wf, "CRESTON SCHOOL", 5.0, fl + 3.95, 0.52, d=bow, depth=0.09, pitch=0.98, col=srgb(150, 156, 162))

    # Recessed doors: three pairs between ribbed-glass windows, under the soffit on two round columns.
    B.set_obj("Entry_Lobby")
    wd = wall_s(B, wi[0], ei[0], dz)
    B.poly_flat(B.Concrete, [wi, ei, ea, wb], fl, PAVING)
    B.face(B.Plaster, [(wi[0], soff, dz), (ei[0], soff, dz), (ea[0], soff, zf), (wb[0], soff, zf)],
           [(0, 0), (5, 0), (5, 1), (0, 1)], WARM_WHITE)
    c = wd.L / 2
    pairs = [(c - 5.5, c - 3.6), (c - 0.95, c + 0.95), (c + 3.6, c + 5.5)]
    edges = [0.0] + [e for q in pairs for e in q] + [wd.L]
    dt = soff - 0.02
    for a, b in pairs:
        doors(B, wd, a, b, fl, dt, srgb(72, 118, 112), TEAL, transom=fl + 2.14)
    for a, b in zip(edges[0::2], edges[1::2]):
        wd.b(B.Brick, a, b, fl, fl + 0.72, -0.2, 0.0, CR_BRICK, ends=False)
        ribbon(B, wd, a, b, fl + 0.78, dt, pitch=1.3, col=TEAL, rail=fl + 2.14, blind=0)
        for k in range(5):                           # horizontal ribs of the mottled privacy glass
            v = fl + 0.98 + k * 0.22
            wd.b(B.Metal, a, b, v, v + 0.025, -0.1, -0.06, (0.80, 0.88, 0.88, 1.0), ends=False)
    wd.q(B.Signage, c - 0.9, c + 0.9, fl + 2.2, fl + 2.2 + 1.8 / 5.75, 0.05, WHITE, ATLAS["FULLNAME"])
    wd.q(B.Signage, c - 3.2, c - 2.5, fl + 2.24, fl + 2.52, 0.05, WHITE, ATLAS["ADDRESS"])
    room(B, wd, 0.05, wd.L - 0.05, fl, fl + 3.0, depth=5.0, width=14, desks=0, arts=("LOBBY",), floor_col=srgb(206, 202, 184))
    for s in (-3.0, 3.0):
        wd.b(B.Board, c + s - 0.9, c + s + 0.9, fl + 0.42, fl + 0.48, -3.6, -3.2, DESK)
        wd.b(B.Metal, c + s - 0.7, c + s + 0.7, fl, fl + 0.42, -3.45, -3.35, GALV, top=False)
    for s in (-3.8, 3.8):
        cx, cz = xc + s, front_z(xc + s) - 0.55
        B.cyl(B.Plaster, (cx, fl, cz), (cx, soff, cz), 0.26, 0.26, 14, STUCCO, cap_top=False)
        B.pole(cx, cz, fl, 2.7, 0.52)
        B.quad(B.Signage, [(cx - 0.2, soff - 0.02, cz - 1.2), (cx + 0.2, soff - 0.02, cz - 1.2), (cx + 0.2, soff - 0.02, cz - 0.8), (cx - 0.2, soff - 0.02, cz - 0.8)], WHITE, ATLAS["WARM"])

    # Raised plaza, five risers, cheek blocks with painted panels, railings and flagpole.
    B.set_obj("Entry_Plaza")
    sz = ad_z1 - 5.4
    lower = dem(xc, sz + 2.2) + 0.06
    xw = lambda z: wa[0] + (wi[0] - wa[0]) * (z - wa[1]) / (wi[1] - wa[1])
    xo = lambda z: eb[0] + (ei[0] - eb[0]) * (z - eb[1]) / (ei[1] - eb[1])
    B.poly_flat(B.Concrete, [(xw(zf), zf), (xo(zf), zf), (xo(sz), sz), (xw(sz), sz)], fl, PAVING)
    rise = (fl - lower) / 5
    for i in range(5):
        za, zb, v = sz + i * 0.32, sz + (i + 1) * 0.32, fl - (i + 1) * rise
        B.oquad(B.Concrete, [(xw(za), v, za), (xo(za), v, za), (xo(za), v + rise, za), (xw(za), v + rise, za)], (0, 0, 1), mul(PAVING, 0.82))
        if i < 4:
            B.oquad(B.Concrete, [(xw(za), v, za), (xo(za), v, za), (xo(zb), v, zb), (xw(zb), v, zb)], UP, PAVING)
    B.poly_flat(B.Concrete, [(xw(sz), sz + 1.28), (xo(sz), sz + 1.28), (xo(ad_z1) + 1.2, ad_z1 + 4.0), (xw(ad_z1) - 1.2, ad_z1 + 4.0)],
                lambda x, z: lower if z < ad_z1 else dem(x, z) + 0.06, PAVING)
    B.floor(xw(sz), xo(sz), dz, sz, fl)
    B.ramp(xw(sz), xo(sz), sz, fl, sz + 1.6, lower, visible=False)
    B.floor(xw(ad_z1), xo(ad_z1), sz + 1.5, ad_z1, lower)
    for s in (-4.7, 4.7):
        B.box(B.Concrete, (xc + s, fl - 0.35, sz + 0.75), (1.2, 1.5, 1.5), CONCRETE_C, skip="b")
        B.quad(B.Signage, [(xc + s - 0.55, fl - 0.45, sz + 1.51), (xc + s + 0.55, fl - 0.45, sz + 1.51),
                           (xc + s + 0.55, fl + 0.36, sz + 1.51), (xc + s - 0.55, fl + 0.36, sz + 1.51)], WHITE, ATLAS["MURAL"])
        B.shrub(xc + s, fl + 0.38, sz + 0.75, 0.42, 0.4, HEDGE)
        B.prop(xc + s, sz + 0.75, fl - 1.0, (1.2, 1.5, 1.5))
    for f in (xw, xo):
        o = 1.1 if f is xw else -1.1
        handrail(B, [(f(sz) + o, fl, sz - 0.6), (f(sz) + o, fl, sz), (f(sz) + o, lower, sz + 1.6), (f(sz) + o, lower, sz + 2.3)], GALV)
    flagpole(B, xc + 6.2, sz + 2.2, lower, 11.0)
    bike_rack(B, xo(ad_z1 - 1.5) - 1.2, ad_z1 - 1.6, lower, math.pi / 2)
    for i in range(6):
        for xs_, sgn in ((p[30][0] + 0.8, 1), (ad_x1 - 0.8, -1)):
            x, z = xs_ + sgn * i * 1.05, ad_z1 + 1.0
            B.shrub(x, dem(x, z) - 0.1, z, 0.62, 0.85, HEDGE)

    # ---- Boiler wing, chimney, cafeteria addition (1954) and south-east classroom ----
    B.set_obj("East_Wing")
    bt = fl + 5.1
    w = wall_n(B, bo_x0, ad_x1, bo_z0)
    w.q(B.Plaster, 0, w.L, fl, bt, 0, STUCCO); plinth(B, w, bot, fl)
    w = wall_w(B, bo_z0, ad_z0, bo_x0)
    w.q(B.Plaster, 0, w.L, fl, bt, 0, STUCCO); plinth(B, w, bot, fl)
    wall_w(B, ad_z0, bo_z1, bo_x0).q(B.Plaster, 0, bo_z1 - ad_z0, at, bt, 0, STUCCO)
    wall_s(B, bo_x0, ad_x1, bo_z1).q(B.Plaster, 0, ad_x1 - bo_x0, at, bt, 0, STUCCO)
    w = wall_e(B, bo_z0, bo_z1, ad_x1)
    creston_wall(B, w, bot, fl, bt, [(2.4, 9.6), (15.2, 21.8)], [(11.0, 13.4)], sill=1.3, head=3.6, mat=B.Plaster, col=STUCCO, desks=0, base=False)
    B.flat(bo_x0, ad_x1, bo_z0, bo_z1, bt + 0.26, over=0.2, **F)
    B.solid(bo_x0, ad_x1, bot, bt, bo_z0, bo_z1)
    chx, chz = xc + 8.0, ad_z0 - 0.75                # brick boiler chimney seen above the auditorium from Bush St
    B.box(B.Brick, (chx, (bot + fl + 11.2) / 2, chz), (1.5, fl + 11.2 - bot, 1.4), CR_BRICK, skip="b")
    B.box(B.Concrete, (chx, fl + 11.28, chz), (1.7, 0.16, 1.6), CONCRETE_C)
    B.solid(chx - 0.75, chx + 0.75, bot, fl + 11.2, chz - 0.7, chz + 0.7)
    ct = fl + 4.3
    w = wall_n(B, ad_x1, ca_x1, ca_z0)
    creston_wall(B, w, bot, fl, ct, [(6.2, 15.4), (16.6, 27.0)], [(2.2, 4.1)], sill=1.1, head=3.3, desks=3, depth=6.5)
    w = wall_e(B, ca_z0, ca_z1, ca_x1)
    creston_wall(B, w, bot, fl, ct, [(2.0, 7.0)], [(11.0, 12.9)], sill=1.5, desks=0)
    w = wall_s(B, se_x1, ca_x1, ca_z1)
    creston_wall(B, w, bot, fl, ct, [(1.0, w.L - 1.0)], [], head=2.9, desks=3)
    B.flat(ad_x1 - 0.1, ca_x1, ca_z0, ca_z1, ct + 0.28, over=0.28, **F)
    w = wall_s(B, ad_x1, se_x1, se_z1)
    creston_wall(B, w, bot, fl, fl + 3.3, [(0.8, w.L - 0.8)], [], desks=3)
    creston_wall(B, wall_e(B, ca_z1, se_z1, se_x1), bot, fl, fl + 3.3)
    B.flat(ad_x1, se_x1, ca_z1 + 0.3, se_z1, fl + 3.56, over=0.3, **F)
    B.solid(ad_x1, ca_x1, bot, ct, ca_z0, ca_z1)
    B.solid(ad_x1, se_x1, bot, fl + 3.5, ca_z1, se_z1)
    for a, b in (((ad_x1, ad_z1 - 1.8), (ad_x1 + 24.3, ad_z1 - 1.8)), ((ad_x1 + 24.3, ad_z1 - 1.8), (ad_x1 + 24.3, ca_z1 + 3.0))):
        mx, mz = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2   # low stucco wall round the school garden
        size = (abs(b[0] - a[0]) + 0.2, 1.9, abs(b[1] - a[1]) + 0.2)
        B.box(B.Plaster, (mx, dem(mx, mz) + 0.25, mz), size, STUCCO, skip="b")
        B.box(B.Metal, (mx, dem(mx, mz) + 1.23, mz), (size[0] + 0.06, 0.07, size[2] + 0.06), TEAL)
        B.solid(mx - size[0] / 2, mx + size[0] / 2, dem(mx, mz) - 0.7, dem(mx, mz) + 1.2, mz - size[2] / 2, mz + size[2] / 2)
    for i in range(6):
        x, z = se_x1 - 7.0 + (i % 3) * 7.5, se_z1 + 2.4 + (i // 3) * 2.6
        raised_bed(B, x, z, 3.2, 1.1, plants=(-1.0, 0.0, 1.0))

    # ---- Covered play canopy behind the stage (2007 survey and aerial) ----
    B.set_obj("Covered_Play")
    kx0, kx1, kz0, kz1 = p[43][0], bo_x0 - 1.0, p[43][1], ad_z0 - 1.6
    kt = fl + 3.5
    B.roof("x", kx0, kx1, [(kz0, kt + 0.25), (kz1, kt - 0.1)], t=0.1, fascia=TEAL, soffit=GALV, col=WARM_WHITE)
    for i in range(6):
        x = kx0 + 0.5 + (kx1 - kx0 - 1.0) * i / 5
        for z, h in ((kz0 + 0.5, kt + 0.1), (kz1 - 0.5, kt - 0.22)):
            g = dem(x, z)
            B.cyl(B.Metal, (x, g - 0.3, z), (x, h - 0.2, z), 0.08, 0.08, 8, TEAL, cap_top=False)
            B.pole(x, z, g, 3.4, 0.2)
        B.box(B.Metal, (x, kt - 0.17, (kz0 + kz1) / 2), (0.14, 0.26, kz1 - kz0 - 0.4), TEAL, skip="t")
    B.drape(B.Concrete, kx0, kx1, kz0, ad_z0 - 0.1, 0.05, 4.5, ASPHALT)

    # ---- Rooftop equipment and east-side solar arrays ----
    B.set_obj("Rooftop")
    top_c = ct + 0.28
    solar(B, ad_x1 + 1.2, ad_x1 + 18.5, ca_z0 + 1.2, ca_z0 + 6.6, lambda z: top_c)
    solar(B, ad_x1 + 1.2, ad_x1 + 18.5, ca_z0 + 8.0, ca_z0 + 13.4, lambda z: top_c)
    solar(B, ca_x1 - 8.0, ca_x1 - 1.6, ca_z0 + 2.6, ca_z0 + 8.2, lambda z: top_c)
    solar(B, xc - 5.2, xc + 3.4, ad_z0 + 1.2, ad_z0 + 6.2, lambda z: st + 0.04)
    solar(B, bo_x0 + 1.6, ad_x1 - 1.8, bo_z0 + 3.6, bo_z0 + 9.2, lambda z: bt + 0.26)
    rooftop_vents(B, [(mx0 + 6 + i * 10.5, mz0 + 4.5) for i in range(5)], fl + 5.02)
    rooftop_vents(B, [(xc - 2 + 4 * (i % 2), zn + 4 + i * 5) for i in range(4)], au + 0.04)
    rooftop_vents(B, [(ad_x0 + 2.4, ad_z0 + 5 + i * 9) for i in range(4)], at + 0.04)
    hvac(B, wxa + 7.6, sn_z + 3.0, fl + 3.55, 2.6, 2.0, 0.9)
    hvac(B, gx0 + 14.0, gz1 - 2.6, gt + 0.28, 2.2, 1.8, 0.9)
    return B, (x0, x1, z0, z1), min_dem

# =============================================================================
# 6. PURE NUMPY 2048 x 2048 PBR TEXTURES (TrueType glyphs rasterised here, no PIL)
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


def tex_brick(seed, rows, cols):
    """All-stretcher running bond, neutral-bright for vertex tinting."""
    rng = np.random.default_rng(seed)
    y, x = grid()
    rh, cw = TEX_RES / rows, TEX_RES / cols
    r = np.minimum((y // rh).astype(int), rows - 1)
    xs = (x + (r % 2) * cw / 2) % TEX_RES
    c = np.minimum((xs // cw).astype(int), cols - 1)
    tone = rng.uniform(0.78, 1.12, (rows, cols))[r, c]
    hue = rng.uniform(-0.05, 0.05, (rows, cols))[r, c]
    fine, mid = spectral(TEX_RES, 0.65, 36, seed=seed + 1), noise(seed + 2)
    mortar = np.maximum(line(y, rh, 5.0), line(xs, cw, 5.0))
    mortar = np.clip(mortar * 2.2, 0, 1)
    base = 0.86 * tone * (1.0 + 0.20 * (fine - 0.5) + 0.16 * (mid - 0.5))
    face = np.dstack([base * (1 + hue), base * 0.97, base * (0.93 - hue)])
    col = face * (1 - mortar[..., None]) + np.array([0.80, 0.82, 0.80]) * (0.92 + 0.2 * (fine[..., None] - 0.5)) * mortar[..., None]
    h = (1 - mortar) * (0.7 + 0.22 * fine)
    return ensure_min_peak(np.clip(col, 0, 1), 0.9), normal_from(h, 3.0), orm(0.82 + 0.12 * mortar - 0.1 * (fine - 0.5), 0.0, 1 - 0.3 * mortar)


def tex_boards(seed, count, vertical):
    """Painted boards: vertical tongue-and-groove (Atkinson) or horizontal lap siding (Creston)."""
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


def tex_signage(school):
    """Signs, lit interior elevations, photovoltaic cells, floor tile and light swatches for one school."""
    n = TEX_RES
    alb, em = np.full((n, n, 3), 0.5), np.zeros((n, n, 3))
    C = lambda k: Canvas(alb, em, ATLAS[k])
    atk = school == "AT"
    rng = np.random.default_rng(58 if atk else 47)
    accent = (38, 84, 150) if atk else (72, 128, 118)

    c = C("READER")                                  # blue header and changeable-letter board
    c.rect(0, 0, 1, 1, (22, 24, 28))
    c.rect(.02, .03, .98, .31, accent, .5)
    c.text("Atkinson Elementary" if atk else "Creston Elementary", .5, .17, .86, .17, (250, 214, 92), .9)
    c.rect(.02, .35, .98, .97, (240, 240, 230), .6)
    for i, t in enumerate(("WELCOME BACK", "FAMILY READING NIGHT", "THURSDAY 6 PM")):
        c.text(t, .5, .47 + i * .185, .84, .11, (28, 28, 32))

    c = C("FULLNAME")
    c.rect(0, 0, 1, 1, accent, .35)
    c.rect(.008, .05, .992, .95, (244, 244, 238), .45)
    c.text(("ATKINSON" if atk else "CRESTON") + " ELEMENTARY SCHOOL", .5, .36, .92, .36, accent, .2)
    c.text("PORTLAND PUBLIC SCHOOLS", .5, .76, .62, .2, (60, 62, 66))
    c = C("ADDRESS")
    c.rect(0, 0, 1, 1, accent, .4)
    c.text("5800" if atk else "4701", .5, .5, .8, .66, (250, 250, 246), .7)
    c = C("EXIT")
    c.rect(0, 0, 1, 1, (236, 240, 236), .4)
    c.text("EXIT", .5, .5, .8, .6, (28, 140, 72), .9)
    c = C("FLAG")
    for i in range(13):
        c.rect(0, i / 13, 1, (i + 1) / 13 + .002, (178, 34, 52) if i % 2 == 0 else (248, 248, 246))
    c.rect(0, 0, .4, 7 / 13, (44, 50, 104))
    for i in range(9):
        for j in range(6 - i % 2):
            x, y = .034 + .0667 * j + (.033 if i % 2 else 0), (i + 1) * .7 / 13
            c.rect(x - .008, y - .014, x + .008, y + .014, (250, 250, 250))

    for key, board in (("CLASS_A", (40, 74, 58)), ("CLASS_B", (236, 240, 242))):
        c = C(key)                                   # classroom wall: board, work displays, shelves, door, clock
        c.rect(0, 0, 1, 1, (234, 224, 198), .34)
        c.rect(0, 0, 1, .05, (250, 246, 232), .6)
        c.rect(0, .93, 1, 1, (110, 88, 66), .2)
        c.rect(.24, .24, .66, .60, (150, 110, 70), .3)
        c.rect(.25, .26, .65, .58, board, .34)
        c.text("Good morning!" if key == "CLASS_A" else "Today we read", .42, .36, .26, .09, (240, 240, 230) if key == "CLASS_A" else (44, 76, 140), .5)
        c.text("2 + 3 = 5    7 + 8 = 15", .44, .49, .3, .07, (226, 226, 190) if key == "CLASS_A" else (190, 60, 50), .45)
        for i in range(20):
            x, y = .69 + (i % 5) * .04, .2 + (i // 5) * .1
            c.rect(x, y, x + .034, y + .08, rng.choice([(226, 96, 70), (244, 196, 76), (92, 158, 206), (126, 182, 96), (240, 238, 226), (204, 130, 180)]), .42)
        c.rect(.02, .22, .11, .93, (168, 112, 62), .3)
        c.rect(.045, .3, .085, .5, (206, 220, 224), .5)
        c.rect(.13, .62, .66, .93, (176, 130, 80), .28)
        for i in range(44):
            x, sh = .14 + (i % 22) * .0235, i // 22
            c.rect(x, .65 + sh * .14, x + .019, .75 + sh * .14, rng.integers(60, 240, 3), .3)
        c.rect(.70, .66, .98, .93, (150, 104, 62), .26)
        for i in range(6):
            c.rect(.71 + .045 * i, .69, .745 + .045 * i, .9, [(208, 74, 60), (72, 132, 190), (240, 190, 70)][i % 3], .3)
        c.rect(.49, .1, .53, .19, (30, 30, 34)); c.rect(.495, .11, .525, .18, (250, 250, 246), .6)

    c = C("LOBBY")                                   # Atkinson fir panelling, Creston glazed tile, with display cases
    c.rect(0, 0, 1, 1, (158, 88, 62) if atk else (222, 206, 160), .32)
    if atk:
        for i in range(48):
            c.rect(i / 48, 0, i / 48 + .002, .45, (110, 62, 34), .15)
    else:
        for i in range(1, 11):
            c.rect(0, i / 11, 1, i / 11 + .005, (170, 152, 108), .2)
        for i in range(1, 30):
            c.rect(i / 30, 0, i / 30 + .0016, 1, (170, 152, 108), .2)
    c.rect(0, .93, 1, 1, (70, 58, 50), .15)
    for x in (.06, .74):
        c.rect(x, .22, x + .2, .68, (90, 66, 46), .2)
        c.rect(x + .01, .25, x + .19, .65, (226, 214, 180), .6)
        for i in range(12):
            a, b = x + .02 + (i % 4) * .042, .29 + (i // 4) * .12
            c.rect(a, b, a + .034, b + .09, rng.integers(70, 245, 3), .5)
    c.rect(.34, .16, .66, .93, accent, .3)
    c.rect(.355, .34, .49, .9, (226, 232, 230), .6); c.rect(.51, .34, .645, .9, (226, 232, 230), .6)
    if atk:
        c.text("WELCOME", .5, .25, .22, .1, (252, 246, 222), .9)

    c = C("HALL")                                    # brick dado and fir boards: gym, cafeteria, offices, clerestories
    c.rect(0, 0, 1, 1, (186, 126, 74) if atk else (224, 218, 196), .36)
    for i in range(64):
        c.rect(i / 64, 0, i / 64 + .0018, .55, (134, 84, 46) if atk else (200, 192, 168), .2)
    c.rect(0, .55, 1, 1, (150, 76, 56) if atk else (168, 118, 72), .24)
    for i in range(6):
        c.rect(.05 + i * .16, .12, .15 + i * .16, .34, (252, 244, 214), .75)
    for i in range(8):
        c.rect(.03 + i * .122, .62, .12 + i * .122, .9, [(44, 92, 156), (214, 182, 92), (196, 200, 196)][i % 3], .26)

    c = C("SOLAR")                                   # 6 x 3 modules of monocrystalline cells
    c.rect(0, 0, 1, 1, (176, 182, 188))
    for i in range(6):
        for j in range(3):
            x, y = i / 6 + .004, j / 3 + .008
            c.rect(x, y, x + 1 / 6 - .008, y + 1 / 3 - .016, (40, 50, 92))
            for k in range(1, 6):
                c.rect(x + k * .0265, y, x + k * .0265 + .0012, y + 1 / 3 - .016, (104, 116, 154))
            for k in range(1, 9):
                c.rect(x, y + k * .0353, x + 1 / 6 - .008, y + k * .0353 + .0028, (88, 100, 140))
    c = C("TILE")                                    # waxed vinyl tile with scattered ochre squares, as photographed
    for i in range(20):
        for j in range(20):
            q = rng.random()
            c.rect(i / 20, j / 20, (i + 1) / 20, (j + 1) / 20, (196, 158, 88) if q < .12 else tuple(np.array((222, 216, 198)) * (.95 + .07 * rng.random())), .1)
    c = C("MURAL")                                   # children's hand-painted planter panel
    c.rect(0, 0, 1, 1, (244, 214, 120))
    for i in range(9):
        x, y = .08 + (i % 3) * .3 + .04 * rng.random(), .12 + (i // 3) * .29
        col = [(212, 76, 70), (70, 120, 184), (92, 158, 86)][i % 3]
        c.rect(x, y + .06, x + .2, y + .14, col); c.rect(x + .06, y, x + .14, y + .2, col); c.rect(x + .075, y + .075, x + .125, y + .125, (252, 246, 226))
    C("LIGHT").rect(0, 0, 1, 1, (250, 248, 238), 1.0)
    C("WARM").rect(0, 0, 1, 1, (255, 226, 168), 1.0)

    flat = np.dstack([np.full((n, n), 0.5), np.full((n, n), 0.5), np.ones((n, n))])
    return np.clip(alb, 0, 1), flat, orm(np.full((n, n), 0.48), 0.0), np.clip(em, 0, 1)


def school_textures(px):
    """Material suffix -> (albedo, normal, ORM[, emission]). None means tinted glass."""
    atk, s = px == "AT", 5800 if px == "AT" else 4701
    return {
        "Brick": lambda: tex_brick(s, 32 if atk else 42, 12 if atk else 8),     # Creston's brick is long and thin
        "Board": lambda: tex_boards(s + 10, 24 if atk else 14, vertical=atk),
        "Plaster": lambda: tex_plaster(s + 20), "Concrete": lambda: tex_concrete(s + 30), "Metal": lambda: tex_metal(s + 40),
        "Roof": lambda: tex_roof(s + 50), "Garden": lambda: tex_garden(s + 60), "Signage": lambda: tex_signage(px), "Glass": lambda: None,
    }


# =============================================================================
# 7. BLENDER MATERIALS (SAVE, RELOAD, PACK), EXPORT AND GLB VERIFICATION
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
# 8. FOUR-PANEL CYCLES INSPECTION SHEET (--render <out_dir>)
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


def render_views(ea, ec):
    """(name, camera, target, lens): Atkinson entry and overview, Creston entry plaza and finger-side overview."""
    ya, yc = dem(ea[1] - 74, ea[2]), 69.0
    xe, xc = ea[0] + 66.5, ec[0] + 96.7
    return [
        ("atkinson_division_entry", (xe + 9.0, ya + 3.6, ea[2] - 15.5), (xe - 8.5, ya + 4.4, ea[2] + 12.0), 23.0),
        ("atkinson_overview_ne", (ea[1] - 18.0, ya + 46.0, ea[2] - 62.0), (ea[0] + 65.0, ya, ea[2] + 30.0), 31.0),
        ("creston_bush_st_plaza", (xc + 2.0, yc + 2.2, ec[3] + 13.0), (xc, yc + 4.4, ec[3] - 14.0), 24.0),
        ("creston_overview_sw", (ec[0] - 12.0, yc + 52.0, ec[3] + 54.0), (ec[0] + 66.0, yc, ec[3] - 42.0), 33.0),
    ]


def render_sheet(out_dir: Path, ea, ec):
    """Re-import both exported GLBs and render what actually ships."""
    print(f"\n=== Rendering 4-panel sheet -> {out_dir} ===")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    for path in (OUT_ATKINSON, OUT_CRESTON):
        bpy.ops.import_scene.gltf(filepath=str(path))
    sc = bpy.context.scene
    gmat = bpy.data.materials.new("PreviewGround")
    gmat.use_nodes = True
    bs = gmat.node_tree.nodes["Principled BSDF"]
    bs.inputs["Base Color"].default_value = (0.13, 0.17, 0.09, 1.0)
    bs.inputs["Roughness"].default_value = 0.95
    for e in (ea, ec):
        add_terrain(e, gmat)

    world = bpy.data.worlds.new("PreviewSky")
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs[0].default_value = (0.50, 0.62, 0.80, 1.0)
    bg.inputs[1].default_value = 0.85
    sc.world = world
    for name, energy, color, rot in (("Key", 3.0, (1.0, 0.94, 0.84), (48, 0, -38)), ("Fill", 1.3, (0.9, 0.95, 1.0), (55, 0, 150))):
        sun = bpy.data.objects.new(name, bpy.data.lights.new(name, "SUN"))
        sun.data.energy, sun.data.color, sun.data.angle = energy, color, math.radians(3)
        sun.rotation_euler = tuple(math.radians(a) for a in rot)
        sc.collection.objects.link(sun)
    cam = bpy.data.objects.new("SheetCam", bpy.data.cameras.new("SheetCam"))
    cam.data.clip_end = 1500.0
    sc.collection.objects.link(cam)
    sc.camera = cam
    sc.render.engine = "CYCLES"
    sc.cycles.samples = 48
    sc.cycles.use_denoising = False
    sc.render.resolution_x, sc.render.resolution_y = 1024, 768
    sc.render.image_settings.file_format = "PNG"
    sc.view_settings.view_transform = "AgX"

    tiles = []
    for name, eye, tgt, lens in render_views(ea, ec):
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
    sheet = np.vstack([np.hstack(tiles[2:]), np.hstack(tiles[:2])])   # Blender rows run bottom-up
    write_png(out_dir / "sheet.png", sheet[::-1])
    print(f"  [Sheet OK] {out_dir / 'sheet.png'} ({sheet.shape[1]}x{sheet.shape[0]})")


# =============================================================================
# 9. DRY RUN AND MAIN
# =============================================================================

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
    fps = load_surveyed_footprints([BLDG_ATKINSON, BLDG_CRESTON])
    heroes = [
        ("Atkinson Elementary School (5800 SE Division St)", *build_atkinson(fps[BLDG_ATKINSON]), "AtkinsonSchool_Markers", OUT_ATKINSON),
        ("Creston Elementary School (4701 SE Bush St)", *build_creston(fps[BLDG_CRESTON]), "CrestonSchool_Markers", OUT_CRESTON),
    ]
    for title, B, extent, min_dem, root, _ in heroes:
        verify_dry_run(title, B, extent, min_dem, root)
    if "--dry-run" in args:
        print("\nDRY RUN PASSED: footprints, burial depth, triangle budgets and markers verified for both schools.")
        return
    if bpy is None or np is None:
        sys.exit("ERROR: run inside Blender 5.3 to export the GLBs, or pass --dry-run.")

    tmp_dir = Path(tempfile.mkdtemp(prefix="v16_schools_", dir="/tmp"))
    try:
        for title, B, extent, min_dem, root, out in heroes:
            print(f"\n=== Building {title} ===")
            bpy.ops.wm.read_factory_settings(use_empty=True)
            mats = {f"{B.px}_{k}": build_pbr_material(tmp_dir, f"{B.px}_{k}", make(), "school", emit_strength=1.7)
                    for k, make in school_textures(B.px).items()}
            export_hero_glb(tmp_dir, B, mats, root, out, {B.Glass}, extent, min_dem, TRI_RANGE)
        if render_dir is not None:
            render_sheet(render_dir, heroes[0][2], heroes[1][2])
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
