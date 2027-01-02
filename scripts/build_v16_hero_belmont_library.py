#!/usr/bin/env python3
"""
V16 HERO LANDMARK: BELMONT LIBRARY (1038 SE Cesar E Chavez Blvd, Portland OR)
=============================================================================
Blender --background --python scripts/build_v16_hero_belmont_library.py
Geometry, collider and budget checks only (NumPy, no Blender, writes nothing):
python3 scripts/build_v16_hero_belmont_library.py --dry-run
Inspection sheet:
Blender --background --python scripts/build_v16_hero_belmont_library.py \
    -- --render /tmp/v16_hero_belmont_library_sheet

Architectural design (Bora Architecture & Interiors 2026 renovation):
  - Preserves the historic 1924 red-brown tapestry brick library core along the
    south-west corner (cream limestone water table, corner pilasters, molded
    entablature frieze engraved "MULTNOMAH COUNTY LIBRARY • BELMONT", deeply
    recessed arched multi-pane reading-room windows with stone keystones,
    bracketed eaves, copper flashing, and pitched clay-tile hipped roof).
  - Adds Bora Architecture's luminous 2-story Douglas-fir mass-timber & clear
    curtain-wall "community living room" pavilion on the north & east footprint
    (exposed golden glulam columns, vaulted mass-timber ceiling beams, acoustic
    wood-slat soffits, cantilevered timber roof overhang with recessed LED
    downlights, and vertical western red cedar rainscreen accent siding).
  - Rich visible 3D interior through clear architectural glazing (alpha ~0.34):
    floor-to-ceiling wooden book stacks with colorful book rows, glowing
    reading tables & study chairs along SE Cesar E Chavez Blvd windows, central
    circulation desk, mezzanine & timber stair, children's learning alcove, and
    warm suspended linear architectural pendant lights.
  - Draped civic entry plaza & ADA ramp with brushed steel handrails
    (dem(x, z) + 0.21 m), brushed stainless Multnomah County Library book drop,
    sculpted concrete/cedar civic benches, Portland U-bike racks, low PNW fern
    & rhododendron beds, and crisp civic monument sign.

Coordinate system:
  Authored 1:1 in Godot world meters (+X east, +Y up, +Z south) draped on
  godot_sim/data/sim_runtime.json["dem"], exported to
  godot_sim/assets_v4/v16_hero_belmont_library.glb (mounts at Vector3.ZERO).
  Jolt colliders travel under BelmontLibrary_Markers: BOX_* walls, FLOOR_* plaza,
  beds, terrace and every stair tread, RAMP_* the ADA ramp and the portico flight.
"""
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
    from mathutils.geometry import tessellate_polygon
except ImportError:                    # --dry-run outside Blender: geometry, colliders and budget only, nothing written
    if "--dry-run" not in sys.argv:
        raise
    bpy = None

    class Matrix:
        def __init__(self, rows):
            self.rows = rows

        @staticmethod
        def Rotation(a, n, axis):
            assert n == 3 and axis == "Y"
            c, s = math.cos(a), math.sin(a)
            return np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]])

    def Vector(v):
        return np.array(v, dtype=float)

    def tessellate_polygon(loops):
        """Ear clipping, same triangle count as mathutils for the simple roof outlines used here."""
        P = [(float(q[0]), float(q[1])) for q in loops[0]]
        idx = list(range(len(P)))
        area = sum(P[i][0] * P[(i + 1) % len(P)][1] - P[(i + 1) % len(P)][0] * P[i][1] for i in range(len(P)))
        sgn = 1.0 if area > 0 else -1.0
        cr = lambda a, b, c: (P[b][0] - P[a][0]) * (P[c][1] - P[a][1]) - (P[b][1] - P[a][1]) * (P[c][0] - P[a][0])
        out = []
        while len(idx) > 3:
            for k in range(len(idx)):
                a, b, c = idx[k - 1], idx[k], idx[(k + 1) % len(idx)]
                if cr(a, b, c) * sgn <= 1e-12:
                    continue
                if any(cr(a, b, p) * sgn >= 0 and cr(b, c, p) * sgn >= 0 and cr(c, a, p) * sgn >= 0 for p in idx if p not in (a, b, c)):
                    continue
                out.append((a, b, c))
                idx.pop(k)
                break
            else:
                out.append(tuple(idx[:3]))
                idx.pop(1)
        out.append(tuple(idx))
        return out

# =============================================================================
# 1. CONSTANTS, PATHS & REAL-WORLD FOOTPRINT GROUND TRUTH
# =============================================================================
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "godot_sim" / "assets_v4" / "v16_hero_belmont_library.glb"
TMP = Path("/tmp/v16_belmont_library_textures")
RENDER = Path(sys.argv[sys.argv.index("--render") + 1]) if "--render" in sys.argv else None

FONT_SANS = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
FONT_SERIF = "/System/Library/Fonts/Supplemental/Georgia Bold.ttf"

MIN_TRIS, MAX_TRIS = 10000, 16500
MIN_PNG_PEAK = 200
RNG = random.Random(1038)
NP = np.random.default_rng(1038)

TO_B = Matrix(((1.0, 0.0, 0.0), (0.0, 0.0, -1.0), (0.0, 1.0, 0.0)))

# Exact 1S1E01AD-4500-B1 polygon in Godot world meters (x east, z south)
FOOTPRINT_POLY = [
    (-16.59, -531.76), (-35.65, -531.85), (-35.70, -521.93),
    (-32.72, -521.91), (-32.73, -519.10), (-34.27, -519.11),
    (-34.41, -512.04), (-35.93, -512.05), (-35.95, -507.70),
    (-34.43, -507.69), (-34.47, -500.40), (-24.13, -500.35),
    (-24.12, -501.87), (-18.58, -501.85), (-18.50, -518.49),
    (-18.64, -518.49), (-18.63, -521.85), (-16.64, -521.84),
]

# Key architectural extents locked to FOOTPRINT_POLY
# Historic 1924 Brick Core (SW Wing)
HX_W, HX_E = -34.45, -24.12
HZ_N, HZ_S = -519.11, -500.35
# Historic 1924 Chavez Portico Projection
PX_W, PX_E = -35.95, -34.41
PZ_N, PZ_S = -512.05, -507.69
# North Mass-Timber & Glass Pavilion (Bora 2026 Expansion)
NX_W, NX_E = -35.68, -16.61
NZ_N, NZ_S = -531.84, -521.88
# Recessed Glazed Civic Entry Link
LX_W, LX_E = -32.73, -24.12
LZ_N, LZ_S = -521.91, -519.10
# East Reading Gallery Wing
EX_W, EX_E = -24.12, -18.54
EZ_N, EZ_S = -521.85, -501.85

# =============================================================================
# 2. DEM HEIGHT SAMPLER (1:1 WorldData._sample_dem() match)
# =============================================================================
_rt = json.loads((ROOT / "godot_sim/data/sim_runtime.json").read_text())["dem"]
_D = np.array(_rt["heights"], float).reshape(_rt["ny"], _rt["nx"])


def dem(x, z):
    """Exact bilinear sample matching WorldData._sample_dem()."""
    fx = (x - _rt["xmin"]) / (_rt["xmax"] - _rt["xmin"]) * (_rt["nx"] - 1)
    fy = (-z - _rt["ymin"]) / (_rt["ymax"] - _rt["ymin"]) * (_rt["ny"] - 1)
    i = max(0, min(_rt["nx"] - 2, int(fx)))
    j = max(0, min(_rt["ny"] - 2, int(fy)))
    a = fx - i
    b = fy - j
    return float(
        (_D[j, i] * (1.0 - a) + _D[j, i + 1] * a) * (1.0 - b)
        + (_D[j + 1, i] * (1.0 - a) + _D[j + 1, i + 1] * a) * b
    )


WALK = 0.21          # concrete plaza / sidewalk lift above DEM
KERB = 0.27          # raised planter curb lift above DEM
B = 51.79            # site datum (DEM_y ≈ 51.79 m)
FOUND_LO = B - 1.35  # buried foundation skirt below all surrounding grade
FLOOR_Y = B + 0.22   # interior finished floor (accessible via ADA ramp & steps)
MEZZ_Y = B + 4.42    # second-story mass-timber reading mezzanine

# Historic 1924 Brick elevations (MAX_HEIGHT = 7.84 m above B)
H_WATER_TOP = B + 1.18
H_FRIEZE_BOT = B + 4.92
H_EAVE_Y = B + 5.74
H_RIDGE_Y = B + 7.84

# Bora Modern Mass-Timber Pavilion elevations (~9.2 m above B)
N_CURB_TOP = B + 0.54
N_GLASS_TOP = B + 8.02
N_SOFFIT_Y = B + 8.18
N_FASCIA_TOP = B + 8.78
N_CROWN_Y = B + 9.20

# East Reading Gallery elevations
E_GLASS_TOP = B + 6.22
E_SOFFIT_Y = B + 6.36
E_FASCIA_TOP = B + 6.86

# Glazed Entry Link elevations
L_CANOPY_Y = B + 3.92
L_ROOF_TOP = B + 5.42


# Walkable plaza layout, shared by the mesh (build_civic_plaza) and the colliders (build_markers)
TERRACE_Y = FLOOR_Y - 0.01                                     # Bora entry terrace and ADA landing
COURT = (-35.65, -32.70, -521.92, -519.10)                     # entry terrace outside the sliding doors
RAMP_X = (-36.95, -35.55)
RAMP_Z_BOT, RAMP_Z_TOP, LANDING_Z = -514.2, -519.4, -521.65
RAMP_Y_BOT = dem(0.5 * (RAMP_X[0] + RAMP_X[1]), RAMP_Z_BOT) + WALK
STEP_N, STEP_TREAD, STEP_X0 = 3, 0.36, -37.05                  # 1924 portico steps; the top one is the door landing
STEP_Z = (PZ_N + 0.15, PZ_S - 0.15)
STEP_Y0 = dem(-36.9, -509.9) + WALK
STEP_R = (FLOOR_Y - STEP_Y0) / STEP_N
PORTICO_DOOR_U, PORTICO_DOOR_D = 0.92, 0.52                    # door reveal: inset from each portico corner, depth
SIGN = (-37.85, -512.55, 0.22)                                 # monument sign x, z, yaw (1.1 m clear of the ramp foot)
PLAZA_DRAPES = (                                               # x0, x1, z0, z1, all at dem + WALK
    (-39.0, -34.2, -533.0, -499.4), (-34.5, -15.8, -500.5, -499.1), (-18.5, -15.8, -522.0, -500.5),
)
BEDS = (
    (-36.2, -34.6, -507.2, -500.6),   # SW Historic facade planter bed (Chavez)
    (-35.2, -34.4, -518.6, -512.5),   # Middle Chavez planter bed beside ADA ramp
    (-35.2, -22.0, -533.4, -532.0),   # North Salmon pavilion border bed
    (-33.8, -19.2, -500.2, -499.2),   # South Taylor border bed
    (-18.3, -16.9, -519.2, -502.4),   # East Rear Reading Garden lush bed
)

# =============================================================================
# 3. COLOR PALETTE & MESH BUCKET ENGINE
# =============================================================================
def srgb(r, g, b, k=1.0, a=1.0):
    f = lambda c: ((c / 255.0) / 12.92 if c <= 10.31 else ((c / 255.0 + 0.055) / 1.055) ** 2.4) * k
    return (f(r), f(g), f(b), a)


def mul(c, k):
    return (c[0] * k, c[1] * k, c[2] * k, c[3])


WHITE = (1.0, 1.0, 1.0, 1.0)
BRICK_TINT = srgb(245, 232, 222)
LIMESTONE_CREAM = srgb(236, 228, 210)
LIMESTONE_DARK = srgb(206, 196, 178)
CLAY_TILE_TINT = srgb(235, 218, 205)
FIR_GOLD = srgb(242, 214, 170)
FIR_WARM = srgb(225, 186, 134)
CEDAR_RICH = srgb(232, 194, 160)
BRONZE_DARK = srgb(54, 46, 42)
BRONZE_TRIM = srgb(76, 65, 58)
STEEL_BRUSHED = srgb(218, 222, 226)
GALV_STEEL = srgb(186, 192, 196)
COPPER_PATINA = srgb(104, 146, 126)
COPPER_AGED = srgb(138, 92, 66)
CONC_PLAZA = srgb(224, 219, 210)
CONC_CURB = srgb(205, 200, 192)
CONC_STEP = srgb(212, 208, 202)
ADA_YELLOW = srgb(236, 188, 36)
TEAL_ACCENT = srgb(44, 118, 122)
OCHRE_ACCENT = srgb(208, 148, 54)
NAVY_ACCENT = srgb(42, 68, 108)
TERRACOTTA = srgb(182, 86, 58)
SAGE_GREEN = srgb(96, 136, 92)
CREAM_MUNTIN = srgb(234, 228, 214)
GLASS_CLEAR = srgb(186, 214, 224, 1.0, 0.34)
GLASS_HISTORIC = srgb(198, 218, 224, 1.0, 0.36)
GLASS_RAIL = srgb(195, 222, 232, 1.0, 0.30)

UV_SCALE = {
    "BL_Brick1924": 1.0 / 2.6,
    "BL_Limestone": 1.0 / 2.8,
    "BL_ClayTileRoof": 1.0 / 2.4,
    "BL_MassTimber": 1.0 / 2.8,
    "BL_CedarSiding": 1.0 / 2.6,
    "BL_Concrete": 1.0 / 3.2,
    "BL_Metal": 1.0 / 2.0,
    "BL_BarkDust": 1.0 / 2.4,
    "BL_GlassClear": 1.0,
}

BUCKETS = {}
OBJ = "BL_Historic1924"


class Bucket:
    def __init__(self):
        self.v, self.f, self.uv, self.c, self.s = [], [], [], [], []


def V(*a):
    return np.array(a, float)


def face(mat, pts, uvs, cols, smooth=False):
    keep = [k for k in range(len(pts)) if np.abs(V(*pts[k]) - V(*pts[k - 1])).sum() > 1e-6]
    if len(keep) < len(pts):           # a quad with two corners in one place (roof fascia ends) is written as a triangle
        if len(keep) < 3:
            return
        pts, uvs = [pts[k] for k in keep], [uvs[k] for k in keep]
        cols = cols if isinstance(cols[0], (int, float)) else [cols[k] for k in keep]
    b = BUCKETS.setdefault((OBJ, mat), Bucket())
    i = len(b.v)
    b.v += [tuple(p) for p in pts]
    b.f.append(tuple(range(i, i + len(pts))))
    b.uv += uvs
    b.c += [cols] * len(pts) if isinstance(cols[0], (int, float)) else list(cols)
    b.s.append(smooth)


def quad(mat, p, col=WHITE, uv=None, smooth=False):
    """p: 4 corners CCW from visible side. uv: (u0, v0, u1, v1) or world meters."""
    p = [V(*q) for q in p]
    if uv is None:
        s = UV_SCALE.get(mat, 1.0)
        n = np.cross(p[1] - p[0], p[3] - p[0])
        if abs(n[1]) > 0.65 * max(np.linalg.norm(n), 1e-9):
            uvs = [(q[0] * s, -q[2] * s) for q in p]
        else:
            d = V(p[1][0] - p[0][0], 0.0, p[1][2] - p[0][2])
            dn = np.linalg.norm(d)
            if dn < 1e-6:
                d = V(1.0, 0.0, 0.0)
            else:
                d = d / dn
            uvs = [(float(q @ d) * s, q[1] * s) for q in p]
    else:
        uvs = [(uv[0], uv[1]), (uv[2], uv[1]), (uv[2], uv[3]), (uv[0], uv[3])]
    face(mat, p, uvs, col, smooth)


def tri(mat, p, col=WHITE, uv=None, smooth=False):
    p = [V(*q) for q in p]
    if uv is None:
        s = UV_SCALE.get(mat, 1.0)
        n = np.cross(p[1] - p[0], p[2] - p[0])
        if abs(n[1]) > 0.65 * max(np.linalg.norm(n), 1e-9):
            uvs = [(q[0] * s, -q[2] * s) for q in p]
        else:
            d = V(p[1][0] - p[0][0], 0.0, p[1][2] - p[0][2])
            dn = np.linalg.norm(d)
            d = d / dn if dn > 1e-6 else V(1.0, 0.0, 0.0)
            uvs = [(float(q @ d) * s, q[1] * s) for q in p]
    else:
        uvs = list(uv)
    face(mat, p, uvs, col, smooth)


def box(mat, c, size, col=WHITE, yaw=0.0, skip="", uv=None, rot=None):
    """Axis box at center c. skip: any of 'b','t','n'(-z),'s'(+z),'w'(-x),'e'(+x)."""
    hx, hy, hz = size[0] * 0.5, size[1] * 0.5, size[2] * 0.5
    R = rot if rot is not None else np.array(Matrix.Rotation(yaw, 3, "Y"))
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


def cyl(mat, a, b, r0, r1, n=6, col=WHITE, cap=True, cap_a=False):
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
    ring = lambda c, r: [c + r * (math.cos(2 * math.pi * i / n) * u + math.sin(2 * math.pi * i / n) * v) for i in range(n)]
    A, C = ring(a, r0), ring(b, r1)
    bk = BUCKETS.setdefault((OBJ, mat), Bucket())
    base = len(bk.v)
    for i in range(n + 1):
        for p, h in ((A[i % n], 0.0), (C[i % n], L)):
            bk.v.append(tuple(p))
            bk.uv.append((i / n, h * 0.5))
            bk.c.append(col)
    for i in range(n):
        k = base + 2 * i
        bk.f.append((k, k + 2, k + 3, k + 1))
        bk.s.append(True)
    if cap and r1 > 0.0:
        face(mat, C, [(0.5 + 0.1 * math.cos(6.283 * i / n), 0.5 + 0.1 * math.sin(6.283 * i / n)) for i in range(n)], col)
    if cap_a and r0 > 0.0:
        face(mat, A[::-1], [(0.5 + 0.1 * math.cos(6.283 * i / n), 0.5 + 0.1 * math.sin(6.283 * i / n)) for i in range(n)], col)


def poly_flat(mat, pts, yf, col=WHITE, flip=False):
    """Flat or draped polygon facing up (or down if flip=True)."""
    h = yf if callable(yf) else (lambda x, z: yf)
    s = UV_SCALE.get(mat, 1.0)
    for t in tessellate_polygon([[Vector((p[0], -p[1], 0.0)) for p in pts]]):
        q = [pts[i] for i in t]
        if (q[1][0] - q[0][0]) * -(q[2][1] - q[0][1]) - (q[2][0] - q[0][0]) * -(q[1][1] - q[0][1]) < 0:
            q.reverse()
        if flip:
            q.reverse()
        face(mat, [V(a, h(a, b), b) for a, b in q], [(a * s, -b * s) for a, b in q], col)


def drape(mat, x0, x1, z0, z1, lift, step=3.5, col=None):
    """Rectangle draped onto dem(x, z) + lift."""
    fx0 = x0 if callable(x0) else (lambda z: x0)
    fx1 = x1 if callable(x1) else (lambda z: x1)
    nz = max(1, round((z1 - z0) / step))
    nx = max(1, round(max(fx1(z0) - fx0(z0), fx1(z1) - fx0(z1)) / step))
    P = []
    for j in range(nz + 1):
        z = z0 + (z1 - z0) * j / nz
        P.append([V(x, dem(x, z) + lift, z) for x in np.linspace(fx0(z), fx1(z), nx + 1)])
    for j in range(nz):
        for i in range(nx):
            q = [P[j + 1][i], P[j + 1][i + 1], P[j][i + 1], P[j][i]]
            quad(mat, q, [col(a[0], a[2]) for a in q] if callable(col) else (col or WHITE))


def skirt(mat, line, lift, down=0.45, col=WHITE):
    """Vertical curb face under a draped edge; visible face is to right of travel."""
    for (ax, az), (bx, bz) in zip(line, line[1:]):
        n = max(1, round(math.hypot(bx - ax, bz - az) / 3.5))
        for i in range(n):
            x0, z0 = ax + (bx - ax) * i / n, az + (bz - az) * i / n
            x1, z1 = ax + (bx - ax) * (i + 1) / n, az + (bz - az) * (i + 1) / n
            h0, h1 = dem(x0, z0) + lift, dem(x1, z1) + lift
            quad(mat, [(x0, h0 - down, z0), (x1, h1 - down, z1), (x1, h1, z1), (x0, h0, z0)], col)


class Wall:
    """Local facade frame: p0 -> p1 runs left-to-right from outside; n points outward."""
    def __init__(self, p0, p1):
        self.o = V(p0[0], 0.0, p0[1])
        d = V(p1[0] - p0[0], 0.0, p1[1] - p0[1])
        self.L = float(np.linalg.norm(d))
        self.u = d / self.L
        self.n = V(-self.u[2], 0.0, self.u[0])

    def p(self, u, v, d=0.0):
        return self.o + self.u * u + self.n * d + V(0.0, v, 0.0)

    def q(self, mat, u0, u1, v0, v1, d=0.0, col=WHITE, uv=None, back=False):
        pts = [self.p(u0, v0, d), self.p(u1, v0, d), self.p(u1, v1, d), self.p(u0, v1, d)]
        if back:
            pts = [pts[1], pts[0], pts[3], pts[2]]
        quad(mat, pts, col, uv)

    def b(self, mat, u0, u1, v0, v1, d0, d1, col=WHITE, ends=True, top=True, bottom=False, back=False, uv=None):
        self.q(mat, u0, u1, v0, v1, d1, col, uv)
        if back:
            self.q(mat, u0, u1, v0, v1, d0, mul(col, 0.92), uv, back=True)
        if ends:
            quad(mat, [self.p(u0, v0, d0), self.p(u0, v0, d1), self.p(u0, v1, d1), self.p(u0, v1, d0)], mul(col, 0.94))
            quad(mat, [self.p(u1, v0, d1), self.p(u1, v0, d0), self.p(u1, v1, d0), self.p(u1, v1, d1)], mul(col, 0.94))
        if top:
            quad(mat, [self.p(u0, v1, d1), self.p(u1, v1, d1), self.p(u1, v1, d0), self.p(u0, v1, d0)], col)
        if bottom:
            quad(mat, [self.p(u0, v0, d0), self.p(u1, v0, d0), self.p(u1, v0, d1), self.p(u0, v0, d1)], mul(col, 0.82))


# =============================================================================
# 4. ATLAS UV REGIONS & MARKER REGISTRY
# =============================================================================
# BL_InteriorAtlas (2048x2048):
#   v=0.50..1.00 : Full-width colorful 3D library bookcase rows (8 shelves)
#   u=0.00..0.50, v=0.25..0.50 : Engraved limestone frieze "MULTNOMAH COUNTY LIBRARY • BELMONT"
#   u=0.50..1.00, v=0.25..0.50 : Civic monument sign "BELMONT LIBRARY — 1038 SE CESAR E CHAVEZ BLVD"
#   u=0.00..0.50, v=0.00..0.25 : Brushed steel & Multnomah blue "BOOK RETURN" badge
#   u=0.50..1.00, v=0.00..0.25 : Children's colorful woven reading rug & acoustic ceiling tile
UV_BOOKS = (0.01, 0.51, 0.99, 0.99)
UV_FRIEZE = (0.01, 0.26, 0.49, 0.49)
UV_MONUMENT = (0.51, 0.26, 0.99, 0.49)
UV_BOOKDROP = (0.01, 0.01, 0.49, 0.24)
UV_RUG = (0.52, 0.02, 0.98, 0.23)

# BL_Emissive swatches (2048x2048):
EM_WARM = (0.02, 0.55, 0.23, 0.96)     # 2900K warm architectural LED linear pendant
EM_SOFFIT = (0.27, 0.55, 0.48, 0.96)   # 3000K recessed soffit downlight
EM_AMBER = (0.52, 0.55, 0.73, 0.96)    # 2400K heritage brass lantern / table task lamp
EM_SOFT = (0.77, 0.55, 0.98, 0.96)     # 3500K crisp museum/desk LED glow

# BL_FoliageCutout (2048x2048 2x2 botanical sprites):
FOL_FERN = (0.01, 0.51, 0.49, 0.99)
FOL_RHODIE = (0.51, 0.51, 0.99, 0.99)
FOL_OREGON = (0.01, 0.01, 0.49, 0.49)
FOL_SEDGE = (0.51, 0.01, 0.99, 0.49)


def sub_uv(r, a0, b0, a1, b1):
    return (
        r[0] + (r[2] - r[0]) * a0,
        r[1] + (r[3] - r[1]) * b0,
        r[0] + (r[2] - r[0]) * a1,
        r[1] + (r[3] - r[1]) * b1,
    )


MARK = []


def mark(name, pos, yaw=0.0, scale=(1.0, 1.0, 1.0), basis=None):
    R = np.array(Matrix.Rotation(yaw, 3, "Y")) if basis is None else basis
    MARK.append((name, tuple(pos), R, tuple(scale)))


def solid_box(x0, x1, y0, y1, z0, z1):
    idx = sum(1 for m in MARK if m[0].startswith("BOX_"))
    mark(f"BOX_{idx:03d}", ((x0 + x1) * 0.5, (y0 + y1) * 0.5, (z0 + z1) * 0.5), 0.0, (x1 - x0, y1 - y0, z1 - z0))


# =============================================================================
# 5. PURE NUMPY 2048x2048 PROCEDURAL PBR TEXTURES
# =============================================================================
def spectral(n, beta=1.7, lo=1, hi=None, seed=0):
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


def normal_from(h, k=2.5):
    dx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * k
    dy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * k
    n = np.dstack([-dx, dy, np.ones_like(h)])
    return n / np.linalg.norm(n, axis=2, keepdims=True) * 0.5 + 0.5


def orm_map(rough, metal=0.0, ao=None):
    r = np.clip(rough, 0.04, 0.99)
    o = np.ones_like(r) if ao is None else np.clip(ao, 0.25, 1.0)
    m = np.full_like(r, metal) if np.isscalar(metal) else np.clip(metal, 0.0, 1.0)
    return np.dstack([o, r, m])


def write_png(path, arr):
    a = (np.clip(arr, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)
    h, w, c = a.shape
    raw = np.zeros((h, w * c + 1), np.uint8)
    raw[:, 1:] = a.reshape(h, -1)
    raw[1:, 1:] = (a[1:].reshape(h - 1, -1).astype(np.int16) - a[:-1].reshape(h - 1, -1).astype(np.int16)) & 0xFF
    raw[1:, 0] = 2
    ch = lambda tag, data: struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))
    png = (
        b"\x89PNG\r\n\x1a\n"
        + ch(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, {3: 2, 4: 6}[c], 0, 0, 0))
        + ch(b"IDAT", zlib.compress(raw.tobytes(), 6))
        + ch(b"IEND", b"")
    )
    path.write_bytes(png)


def text_mesh(body, font_path=FONT_SANS, res=4):
    cu = bpy.data.curves.new("tmp_txt", "FONT")
    cu.font = bpy.data.fonts.load(font_path, check_existing=True)
    cu.body = body
    cu.resolution_u = res
    cu.extrude = 0.0
    cu.align_x = "LEFT"
    ob = bpy.data.objects.new("tmp_txt", cu)
    bpy.context.scene.collection.objects.link(ob)
    bpy.context.view_layer.update()
    me = ob.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh()
    me.calc_loop_triangles()
    vs = np.array([v.co[:] for v in me.vertices], dtype=np.float64)
    ts = [tuple(t.vertices) for t in me.loop_triangles]
    bpy.data.objects.remove(ob)
    bpy.data.curves.remove(cu)
    return vs, ts


def raster(shape, tris, ss=2):
    H, W = shape
    m = np.zeros((H * ss, W * ss), bool)
    for t in tris:
        p = np.array(t) * ss
        x0 = max(0, int(p[:, 0].min()))
        x1 = min(W * ss - 1, int(p[:, 0].max()) + 1)
        y0 = max(0, int(p[:, 1].min()))
        y1 = min(H * ss - 1, int(p[:, 1].max()) + 1)
        d = (p[1, 0] - p[0, 0]) * (p[2, 1] - p[0, 1]) - (p[2, 0] - p[0, 0]) * (p[1, 1] - p[0, 1])
        if x1 <= x0 or y1 <= y0 or abs(d) < 1e-9:
            continue
        gx, gy = np.meshgrid(np.arange(x0, x1 + 1) + 0.5, np.arange(y0, y1 + 1) + 0.5)
        u = ((gx - p[0, 0]) * (p[2, 1] - p[0, 1]) - (p[2, 0] - p[0, 0]) * (gy - p[0, 1])) / d
        v = ((p[1, 0] - p[0, 0]) * (gy - p[0, 1]) - (gx - p[0, 0]) * (p[1, 1] - p[0, 1])) / d
        m[y0:y1 + 1, x0:x1 + 1] |= (u >= 0.0) & (v >= 0.0) & (u + v <= 1.0)
    return m.reshape(H, ss, W, ss).mean((1, 3))


def text_mask(shape, body, cx, cy, width, height=None, font_path=FONT_SANS):
    vs, ts = text_mesh(body, font_path=font_path, res=4)
    lo, hi = vs.min(0), vs.max(0)
    k = width / max(hi[0] - lo[0], 1e-6)
    if height:
        k = min(k, height / max(hi[1] - lo[1], 1e-6))
    P = np.c_[cx + (vs[:, 0] - (lo[0] + hi[0]) * 0.5) * k, cy - (vs[:, 1] - (lo[1] + hi[1]) * 0.5) * k]
    return raster(shape, [P[list(t)] for t in ts], ss=2)


def over(img, mask, col):
    c = np.array(col, float) / 255.0
    img[:] = img * (1.0 - mask[..., None]) + c * mask[..., None]


def tex_brick1924():
    """2048x2048 1924 Portland tapestry running-bond red-brown brick with buff mortar."""
    n = 2048
    rows, cols = 32, 10
    rh, cw = n // rows, n // cols
    y, x = np.mgrid[0:n, 0:n]
    r = (y // rh) % rows
    xs = (x + (r % 2) * (cw // 2)) % n
    c = (xs // cw) % cols
    g = np.random.default_rng(1924)
    tone = g.uniform(0.68, 1.16, (rows, cols))[r, c]
    hue = g.uniform(0.0, 1.0, (rows, cols))[r, c]
    clinker = (g.random((rows, cols))[r, c] > 0.88).astype(float)
    fine = up(spectral(512, 0.7, 25, seed=101), n)
    mid = up(spectral(512, 1.6, 2, 45, seed=102), n)
    # Warm red-brown tapestry brick palette
    rb = (0.48 + 0.14 * hue - 0.16 * clinker) * tone + 0.10 * (fine - 0.5) + 0.08 * (mid - 0.5)
    gb = (0.21 + 0.08 * hue - 0.07 * clinker) * tone + 0.06 * (fine - 0.5) + 0.05 * (mid - 0.5)
    bb = (0.14 + 0.05 * hue - 0.03 * clinker) * tone + 0.04 * (fine - 0.5) + 0.03 * (mid - 0.5)
    alb = np.dstack([rb, gb, bb])
    # Recessed cream-buff lime mortar joints
    ey = np.minimum(y % rh, rh - 1 - (y % rh))
    ex = np.minimum(xs % cw, cw - 1 - (xs % cw))
    edge = np.minimum(ey, ex)
    mortar = np.clip(1.0 - (edge - 4.0) / 3.0, 0.0, 1.0)
    mc = np.array([0.74, 0.70, 0.63]) * (0.92 + 0.16 * fine[..., None])
    alb = alb * (1.0 - mortar[..., None]) + mc * mortar[..., None]
    # Subtle weather patina
    rain = up(spectral(256, 1.8, 1, 18, seed=103), n)
    alb *= (0.94 + 0.12 * rain)[..., None]
    alb[0:4, 0:24] = np.maximum(alb[0:4, 0:24], 0.84)
    hmap = (0.55 + 0.25 * fine + 0.18 * mid) * (1.0 - mortar) + 0.12 * mortar
    rough = np.clip(0.82 - 0.12 * clinker + 0.12 * mortar + 0.08 * (fine - 0.5), 0.55, 0.96)
    ao = np.clip(1.0 - 0.32 * mortar, 0.60, 1.0)
    return np.clip(alb, 0.0, 1.0), normal_from(hmap, 3.6), orm_map(rough, 0.0, ao)


def tex_limestone():
    """2048x2048 Indiana cream limestone ashlar with subtle chisel joints & fossil grain."""
    n = 2048
    rows, cols = 8, 4
    rh, cw = n // rows, n // cols
    y, x = np.mgrid[0:n, 0:n]
    r = (y // rh) % rows
    xs = (x + (r % 2) * (cw // 2)) % n
    c = (xs // cw) % cols
    g = np.random.default_rng(1925)
    bt = g.uniform(0.93, 1.05, (rows, cols))[r, c]
    fine = up(spectral(512, 0.6, 30, seed=111), n)
    mid = up(spectral(512, 1.8, 2, 35, seed=112), n)
    sed = up(spectral(256, 1.5, 1, 15, seed=113), n)
    base = (0.84 * bt + 0.08 * (fine - 0.5) + 0.10 * (mid - 0.5) + 0.05 * (sed - 0.5))
    edge = np.minimum(np.minimum(y % rh, rh - 1 - y % rh), np.minimum(xs % cw, cw - 1 - xs % cw))
    joint = np.clip(1.0 - (edge - 2.5) / 2.5, 0.0, 1.0)
    alb = np.dstack([base * 1.0, base * 0.965, base * 0.895]) * (1.0 - 0.28 * joint[..., None])
    hmap = 0.65 + 0.20 * fine + 0.15 * mid - 0.45 * joint
    rough = 0.78 + 0.12 * joint - 0.08 * (mid - 0.5)
    ao = 1.0 - 0.25 * joint
    return np.clip(alb, 0.0, 1.0), normal_from(hmap, 2.4), orm_map(rough, 0.0, ao)


def tex_clay_tile():
    """2048x2048 architectural clay roof tiles in overlapping scalloped courses."""
    n = 2048
    rows, cols = 16, 14
    rh, cw = n // rows, n // cols
    y, x = np.mgrid[0:n, 0:n]
    r = (y // rh) % rows
    xs = (x + (r % 2) * (cw // 2)) % n
    c = (xs // cw) % cols
    g = np.random.default_rng(1926)
    tone = g.uniform(0.72, 1.14, (rows, cols))[r, c]
    hue = g.uniform(0.0, 1.0, (rows, cols))[r, c]
    fine = up(spectral(512, 0.8, 20, seed=121), n)
    moss = np.clip((up(spectral(256, 1.8, 2, 18, seed=122), n) - 0.64) * 3.5, 0.0, 1.0)
    # Barrel / Roman curved tile height profile across each tile width
    tx = (xs % cw) / float(cw)
    ty = (y % rh) / float(rh)
    arch_h = np.sin(tx * math.pi) ** 0.75
    lap_shadow = np.clip(1.0 - ty * 7.5, 0.0, 1.0)
    seam = np.clip(1.0 - np.minimum(tx, 1.0 - tx) * 18.0, 0.0, 1.0)
    # Terracotta / weathered slate-red tile colors
    rt = (0.50 + 0.14 * hue) * tone * (0.85 + 0.20 * arch_h) + 0.07 * (fine - 0.5)
    gt = (0.25 + 0.07 * hue) * tone * (0.85 + 0.20 * arch_h) + 0.05 * (fine - 0.5)
    bt = (0.19 + 0.05 * hue) * tone * (0.85 + 0.20 * arch_h) + 0.04 * (fine - 0.5)
    alb = np.dstack([rt, gt, bt])
    # Subtle Portland moss & lap shading
    alb = alb * (1.0 - 0.35 * moss[..., None]) + np.array([0.19, 0.25, 0.14]) * (0.35 * moss[..., None])
    alb *= (1.0 - 0.32 * lap_shadow[..., None] - 0.22 * seam[..., None])
    alb[0:4, 0:24] = np.maximum(alb[0:4, 0:24], 0.84)
    hmap = 0.25 + 0.55 * arch_h + 0.18 * (1.0 - ty) + 0.08 * fine - 0.25 * seam
    rough = 0.68 + 0.18 * moss + 0.10 * lap_shadow
    ao = np.clip(1.0 - 0.35 * lap_shadow - 0.25 * seam, 0.45, 1.0)
    return np.clip(alb, 0.0, 1.0), normal_from(hmap, 3.2), orm_map(rough, 0.0, ao)


def tex_mass_timber():
    """2048x2048 golden Douglas-fir glulam laminations & acoustic slat grain."""
    n = 2048
    y, x = np.mgrid[0:n, 0:n]
    lam_h = n // 16
    lam = (y // lam_h) % 16
    g = np.random.default_rng(2026)
    lam_tone = g.uniform(0.88, 1.08, 16)[lam]
    # Elongated Douglas-fir wood grain along X
    n_lo = up(spectral(256, 1.9, 1, 20, seed=131), n)
    grain_phase = (y * 0.14 + 14.0 * n_lo + lam * 3.7)
    ring = 0.5 + 0.5 * np.sin(grain_phase + 0.8 * np.sin(grain_phase * 0.5))
    fine = up(spectral(512, 0.7, 25, seed=132), n)
    ey = np.minimum(y % lam_h, lam_h - 1 - (y % lam_h))
    seam = np.clip(1.0 - ey / 2.2, 0.0, 1.0)
    # Warm golden honey Douglas-fir albedo
    k = lam_tone * (0.86 + 0.18 * ring + 0.07 * (fine - 0.5)) * (1.0 - 0.22 * seam)
    alb = np.dstack([0.82 * k, 0.62 * k, 0.38 * k])
    hmap = 0.55 + 0.16 * ring + 0.10 * fine - 0.35 * seam
    rough = 0.40 + 0.14 * (1.0 - ring) + 0.18 * seam
    ao = 1.0 - 0.22 * seam
    return np.clip(alb, 0.0, 1.0), normal_from(hmap, 1.8), orm_map(rough, 0.0, ao)


def tex_cedar_siding():
    """2048x2048 vertical western red cedar tongue-and-groove rainscreen siding."""
    n = 2048
    y, x = np.mgrid[0:n, 0:n]
    planks = 20
    pw = n // planks
    p_idx = (x // pw) % planks
    g = np.random.default_rng(2027)
    ptone = g.uniform(0.76, 1.16, planks)[p_idx]
    phue = g.uniform(0.0, 1.0, planks)[p_idx]
    # Vertical cedar grain along Y
    n_lo = up(spectral(256, 1.9, 1, 20, seed=141), n)
    grain = 0.5 + 0.5 * np.sin(x * 0.22 + 12.0 * n_lo + p_idx * 4.1)
    fine = up(spectral(512, 0.8, 22, seed=142), n)
    ex = np.minimum(x % pw, pw - 1 - (x % pw))
    reveal = np.clip(1.0 - (ex - 2.0) / 3.0, 0.0, 1.0)
    k = ptone * (0.85 + 0.18 * grain + 0.08 * (fine - 0.5)) * (1.0 - 0.52 * reveal)
    alb = np.dstack([(0.66 + 0.08 * phue) * k, (0.41 + 0.05 * phue) * k, (0.25 + 0.03 * phue) * k])
    alb[0:4, 0:24] = np.maximum(alb[0:4, 0:24], 0.84)
    hmap = 0.65 + 0.14 * grain + 0.08 * fine - 0.55 * reveal
    rough = 0.58 + 0.14 * (1.0 - grain) + 0.20 * reveal
    ao = 1.0 - 0.40 * reveal
    return np.clip(alb, 0.0, 1.0), normal_from(hmap, 2.8), orm_map(rough, 0.0, ao)


def tex_concrete():
    """2048x2048 scored architectural Portland civic concrete."""
    n = 2048
    fine = up(spectral(512, 0.55, 35, seed=151), n)
    mid = up(spectral(512, 1.65, 2, 40, seed=152), n)
    stain = np.clip((up(spectral(256, 1.4, 3, 40, seed=153), n) - 0.62) * 2.8, 0.0, 1.0)
    a = 0.72 + 0.10 * (fine - 0.5) + 0.16 * (mid - 0.5) - 0.10 * stain
    groove = np.zeros(n)
    groove[:6] = 1.0
    groove[-5:] = 1.0
    groove[n // 2 - 3:n // 2 + 3] = 0.7
    g2 = np.maximum(groove[:, None], groove[None, :])
    a *= (1.0 - 0.36 * g2)
    alb = np.dstack([a * 1.0, a * 0.985, a * 0.955])
    alb[0:4, 0:24] = np.maximum(alb[0:4, 0:24], 0.86)
    hmap = 0.55 + 0.22 * fine + 0.18 * mid - 0.55 * g2
    return np.clip(alb, 0.0, 1.0), normal_from(hmap, 2.2), orm_map(0.84 - 0.10 * fine + 0.10 * g2, 0.0, 1.0 - 0.25 * g2)


def tex_metal():
    """2048x2048 finely brushed architectural metal (vertex-color tintable to bronze/stainless/copper)."""
    n = 2048
    brush = np.tile(up(spectral(512, 0.6, 10, seed=161), n)[:1], (n, 1))
    cloud = up(spectral(512, 1.4, 2, 30, seed=162), n)
    a = 0.90 + 0.10 * (brush - 0.5) + 0.06 * (cloud - 0.5)
    alb = np.dstack([a, a, a])
    hmap = 0.50 + 0.20 * brush + 0.10 * cloud
    rough = 0.32 + 0.14 * (cloud - 0.5) + 0.08 * (brush - 0.5)
    return np.clip(alb, 0.0, 1.0), normal_from(hmap, 1.2), orm_map(rough, 0.76)


def tex_bark():
    """2048x2048 dark PNW hemlock bark mulch."""
    n = 2048
    a = np.full((n, n, 3), (0.11, 0.075, 0.052))
    h = np.zeros((n, n))
    g = np.random.default_rng(171)
    for i in range(18000):
        L = g.uniform(14, 42)
        w = g.uniform(4, 11)
        t = g.uniform(0, math.pi)
        R = int(L * 0.55) + 2
        cx, cy = int(g.integers(n)), int(g.integers(n))
        yy, xx = np.mgrid[-R:R + 1, -R:R + 1]
        m = (np.abs(xx * math.cos(t) + yy * math.sin(t)) < L * 0.5) & (np.abs(-xx * math.sin(t) + yy * math.cos(t)) < w * 0.5)
        iy, ix = (yy[m] + cy) % n, (xx[m] + cx) % n
        s = g.uniform(0.55, 1.55)
        a[iy, ix] = np.array([0.28, 0.18, 0.11]) * s
        h[iy, ix] = (i / 18000.0) * 0.65 + 0.35 * g.random()
    # Natural pale wood-chip highlights keep texture lively & non-black
    a[0:4, 0:24] = np.maximum(a[0:4, 0:24], 0.82)
    return np.clip(a, 0.0, 1.0), normal_from(h, 2.4), orm_map(np.full((n, n), 0.92))


def tex_foliage_cutout():
    """2048x2048 2x2 botanical PNW alpha-cutout sprite atlas (Sword Fern, Rhododendron, Oregon Grape, Sedge)."""
    n = 2048
    h = n // 2
    rgb = np.full((n, n, 3), (0.09, 0.18, 0.07))
    al = np.zeros((n, n))
    g = np.random.default_rng(181)

    def draw_blade(cx, cy, length, width, angle, col, bx, by, bw):
        R = int(length) + 4
        yy, xx = np.mgrid[-R:R + 1, -R:R + 1]
        u = xx * math.cos(angle) + yy * math.sin(angle)
        v = -xx * math.sin(angle) + yy * math.cos(angle)
        t = u / max(length, 1.0)
        m = (u >= 0.0) & (u <= length) & (np.abs(v) < width * np.sin(np.clip(t, 0.0, 1.0) * math.pi) ** 0.7)
        iy = yy[m] + int(cy)
        ix = xx[m] + int(cx)
        ok = (ix >= bx + 4) & (ix < bx + bw - 4) & (iy >= by + 4) & (iy < by + bw - 4)
        iy, ix = iy[ok], ix[ok]
        shade = 0.82 + 0.30 * (1.0 - np.abs(v[m][ok]) / max(width, 1.0))
        rgb[iy, ix] = np.clip(np.array(col) * shade[:, None], 0.0, 1.0)
        al[iy, ix] = 1.0

    # Top-left (0, 0..h): PNW Sword Fern (Polystichum munitum)
    for f_ang in np.linspace(-2.55, -0.58, 13):
        flen = g.uniform(460, 740)
        x0, y0 = 512.0 + g.uniform(-25, 25), h - 36.0
        for step in np.linspace(0.10, 0.96, 22):
            px = x0 + math.cos(f_ang) * flen * step
            py = y0 + math.sin(f_ang) * flen * step
            pin_l = 88.0 * math.sin(step * math.pi) ** 0.65 + 16.0
            for side in (-1, 1):
                col = (0.14 + 0.08 * step, 0.36 + 0.14 * step, 0.10 + 0.04 * step)
                draw_blade(px, py, pin_l, 16.0, f_ang + side * 1.18, col, 0, 0, h)
        draw_blade(x0, y0, flen, 8.0, f_ang, (0.20, 0.30, 0.10), 0, 0, h)

    # Top-right (h..n, 0..h): Blooming Portland Rhododendron
    for i in range(420):
        ang = g.uniform(-2.65, -0.48)
        dist = g.uniform(90, 440)
        cx = h + 512 + math.cos(ang) * dist
        cy = h - 70 + math.sin(ang) * dist * 1.55
        if not (h + 50 < cx < n - 50 and 60 < cy < h - 40):
            continue
        s = 0.55 + 0.65 * (1.0 - cy / h)
        draw_blade(cx, cy, g.uniform(62, 108), g.uniform(22, 36), ang + g.normal(0, 0.5),
                   (0.09 * s, 0.28 * s, 0.08 * s), h, 0, h)
    # Vibrant pink-magenta Rhododendron flower trusses
    for b_cx, b_cy in ((h + 330, 290), (h + 520, 220), (h + 710, 310), (h + 430, 470), (h + 640, 490)):
        for p in range(14):
            pa = p * (2.0 * math.pi / 14.0) + g.uniform(-0.2, 0.2)
            pr = g.uniform(10, 48)
            col = (0.88 + g.uniform(-0.06, 0.08), 0.32 + g.uniform(-0.06, 0.12), 0.56 + g.uniform(-0.06, 0.10))
            draw_blade(b_cx + math.cos(pa) * pr, b_cy + math.sin(pa) * pr, 46, 22, pa, col, h, 0, h)

    # Bottom-left (0..h, h..n): Oregon Grape (Mahonia aquifolium) with golden blossoms
    for i in range(380):
        ang = g.uniform(-2.6, -0.5)
        dist = g.uniform(70, 430)
        cx = 512 + math.cos(ang) * dist
        cy = n - 60 + math.sin(ang) * dist * 1.55
        if not (50 < cx < h - 50 and h + 50 < cy < n - 40):
            continue
        s = 0.55 + 0.65 * (1.0 - (cy - h) / h)
        draw_blade(cx, cy, g.uniform(55, 95), g.uniform(20, 32), ang + g.normal(0, 0.55),
                   (0.14 * s, 0.31 * s, 0.09 * s), 0, h, h)
    for b_cx, b_cy in ((350, h + 320), (540, h + 250), (690, h + 380)):
        for p in range(10):
            pa = p * 0.628 + g.uniform(-0.2, 0.2)
            draw_blade(b_cx + math.cos(pa) * 22, b_cy + math.sin(pa) * 22, 34, 15, pa, (0.94, 0.78, 0.18), 0, h, h)

    # Bottom-right (h..n, h..n): Ornamental Cascading PNW Sedge Grass
    for i in range(95):
        a0 = g.uniform(-2.55, -0.58)
        blen = g.uniform(340, 740)
        x0 = h + 512 + g.uniform(-90, 90)
        y0 = n - 30
        s = g.uniform(0.70, 1.15)
        draw_blade(x0, y0, blen, g.uniform(10, 18), a0, (0.28 * s, 0.44 * s, 0.14 * s), h, h, h)

    rgb[0:4, 0:24] = np.maximum(rgb[0:4, 0:24], 0.85)
    hmap = al * 0.6 + 0.2 * up(spectral(256, 1.2, 4, seed=182), n)
    return np.dstack([np.clip(rgb, 0.0, 1.0), al]), normal_from(hmap, 1.6), orm_map(np.full((n, n), 0.70))


def tex_interior_atlas():
    """2048x2048 library interior & civic signage atlas (albedo, normal, orm, emission)."""
    n = 2048
    h = n // 2
    rgb = np.full((n, n, 3), (0.78, 0.74, 0.68))
    em = np.zeros((n, n, 3))
    hmap = np.full((n, n), 0.50)
    rough = np.full((n, n), 0.68)
    g = np.random.default_rng(2028)

    # --- TOP HALF (rows 0..h, UV v=0.5..1.0): Rich 8-shelf library bookcases
    shelves = 8
    sh = h // shelves
    palette = [
        (0.68, 0.22, 0.18), (0.18, 0.30, 0.52), (0.20, 0.42, 0.28), (0.82, 0.62, 0.22),
        (0.86, 0.82, 0.74), (0.50, 0.18, 0.30), (0.26, 0.48, 0.54), (0.76, 0.42, 0.22),
        (0.36, 0.28, 0.44), (0.58, 0.50, 0.38), (0.28, 0.34, 0.36), (0.82, 0.30, 0.28),
    ]
    rgb[:h, :] = (0.12, 0.09, 0.07)  # deep shelf recess
    for s in range(shelves):
        y0 = s * sh
        y1 = (s + 1) * sh
        # Wooden shelf board at bottom of each shelf
        rgb[y1 - 14:y1, :] = (0.58, 0.41, 0.25)
        hmap[y1 - 14:y1, :] = 0.82
        u = 8
        while u < n - 12:
            if g.random() < 0.05:  # occasional breathing gap / leaning book space
                u += int(g.integers(24, 58))
                continue
            bw = int(g.integers(14, 34))
            bh = int(g.uniform(0.62, 0.90) * (sh - 20))
            by0 = y1 - 14 - bh
            by1 = y1 - 14
            col = np.array(palette[int(g.integers(len(palette)))]) * g.uniform(0.82, 1.15)
            e = min(u + bw - 2, n - 4)
            rgb[by0:by1, u:e] = np.clip(col, 0.0, 1.0)
            hmap[by0:by1, u:e] = 0.68 + 0.10 * g.random()
            # Spine title band / gold foil label
            if g.random() < 0.72 and e - u > 8:
                ly0 = by0 + int(bh * g.uniform(0.18, 0.42))
                ly1 = min(by1 - 6, ly0 + int(g.integers(8, 22)))
                rgb[ly0:ly1, u + 2:e - 2] = (0.94, 0.90, 0.80) if g.random() < 0.6 else (0.90, 0.76, 0.36)
            # Catalog call-number white spine sticker near bottom
            if e - u > 8:
                rgb[by1 - 18:by1 - 6, u + 3:e - 3] = (0.93, 0.92, 0.88)
            u += bw
    # Warm interior bounce emission on books so they read warmly through glass
    em[:h, :] = rgb[:h, :] * np.array([0.42, 0.34, 0.24])

    # --- LOWER-LEFT (rows h..h+512, cols 0..1024 -> UV u=0..0.5, v=0.25..0.50):
    # Engraved limestone entablature frieze: "MULTNOMAH COUNTY LIBRARY • BELMONT"
    fy0, fy1, fx0, fx1 = h, h + 512, 0, h
    fshp = (fy1 - fy0, fx1 - fx0)
    stone = up(spectral(256, 1.6, 2, 35, seed=191), h)[:512, :]
    panel = np.dstack([0.87 + 0.07 * (stone - 0.5), 0.84 + 0.07 * (stone - 0.5), 0.77 + 0.06 * (stone - 0.5)])
    # Molded architectural border grooves
    panel[22:32, 24:-24] *= 0.72
    panel[-32:-22, 24:-24] *= 0.72
    panel[22:-22, 24:34] *= 0.72
    panel[22:-22, -34:-24] *= 0.72
    m_top = text_mask(fshp, "MULTNOMAH COUNTY LIBRARY", fshp[1] * 0.5, fshp[0] * 0.37, fshp[1] * 0.86, 105, FONT_SERIF)
    m_bot = text_mask(fshp, "BELMONT  •  EST. 1924", fshp[1] * 0.5, fshp[0] * 0.69, fshp[1] * 0.60, 82, FONT_SERIF)
    m_all = np.maximum(m_top, m_bot)
    # Chiseled bevel highlight + dark carved recess
    m_hi = np.roll(m_all, 3, axis=0)
    over(panel, m_hi * 0.45, (248, 244, 232))
    over(panel, m_all, (62, 54, 46))
    rgb[fy0:fy1, fx0:fx1] = panel
    hmap[fy0:fy1, fx0:fx1] = 0.65 - 0.45 * m_all
    rough[fy0:fy1, fx0:fx1] = 0.78

    # --- LOWER-RIGHT (rows h..h+512, cols 1024..2048 -> UV u=0.5..1.0, v=0.25..0.50):
    # Civic Monument Sign: "BELMONT LIBRARY — 1038 SE CESAR E CHAVEZ BLVD"
    my0, my1, mx0, mx1 = h, h + 512, h, n
    mshp = (my1 - my0, mx1 - mx0)
    mp = np.full(mshp + (3,), (0.11, 0.16, 0.22))
    # Warm golden Douglas-fir & Multnomah teal top accent stripe
    mp[0:48, :] = (0.16, 0.44, 0.46)
    mp[48:62, :] = (0.86, 0.62, 0.24)
    mp[-24:, :] = (0.16, 0.44, 0.46)
    t1 = text_mask(mshp, "BELMONT LIBRARY", mshp[1] * 0.5, mshp[0] * 0.36, mshp[1] * 0.84, 132, FONT_SANS)
    t2 = text_mask(mshp, "1038 SE CESAR E CHAVEZ BLVD", mshp[1] * 0.5, mshp[0] * 0.64, mshp[1] * 0.80, 62, FONT_SANS)
    t3 = text_mask(mshp, "MULTNOMAH COUNTY LIBRARY", mshp[1] * 0.5, mshp[0] * 0.83, mshp[1] * 0.64, 48, FONT_SANS)
    over(mp, t1, (250, 248, 242))
    over(mp, t2, (242, 206, 128))
    over(mp, t3, (190, 224, 228))
    rgb[my0:my1, mx0:mx1] = mp
    em[my0:my1, mx0:mx1] = mp * (0.20 + 0.85 * np.maximum(t1, np.maximum(t2, t3))[..., None])
    rough[my0:my1, mx0:mx1] = 0.35

    # --- BOTTOM-LEFT (rows h+512..n, cols 0..1024 -> UV u=0..0.5, v=0..0.25):
    # Brushed Stainless Book Drop Badge "BOOK RETURN"
    by0, by1, bx0, bx1 = h + 512, n, 0, h
    bshp = (by1 - by0, bx1 - bx0)
    bp = np.full(bshp + (3,), (0.12, 0.34, 0.46))
    bp[22:34, 28:-28] = (0.94, 0.96, 0.98)
    bp[-34:-22, 28:-28] = (0.94, 0.96, 0.98)
    tb1 = text_mask(bshp, "BOOK RETURN", bshp[1] * 0.5, bshp[0] * 0.38, bshp[1] * 0.80, 124, FONT_SANS)
    tb2 = text_mask(bshp, "MULTNOMAH COUNTY LIBRARY", bshp[1] * 0.5, bshp[0] * 0.72, bshp[1] * 0.76, 56, FONT_SANS)
    over(bp, tb1, (252, 252, 252))
    over(bp, tb2, (236, 212, 148))
    rgb[by0:by1, bx0:bx1] = bp
    rough[by0:by1, bx0:bx1] = 0.36

    # --- BOTTOM-RIGHT (rows h+512..n, cols 1024..2048 -> UV u=0.5..1.0, v=0..0.25):
    # Children's woven geometric rug pattern
    ry0, ry1, rx0, rx1 = h + 512, n, h, n
    yy, xx = np.mgrid[0:512, 0:1024]
    cx, cy = 512.0, 256.0
    rad = np.hypot((xx - cx) * 0.55, yy - cy)
    rp = np.full((512, 1024, 3), (0.86, 0.82, 0.72))
    rp[rad < 235] = (0.20, 0.50, 0.48)
    rp[rad < 175] = (0.84, 0.62, 0.24)
    rp[rad < 115] = (0.72, 0.30, 0.24)
    rp[rad < 58] = (0.24, 0.42, 0.62)
    weave = 0.94 + 0.12 * ((xx // 4 + yy // 4) % 2)
    rgb[ry0:ry1, rx0:rx1] = np.clip(rp * weave[..., None], 0.0, 1.0)
    rough[ry0:ry1, rx0:rx1] = 0.92

    return np.clip(rgb, 0.0, 1.0), normal_from(hmap, 2.0), orm_map(rough, 0.0), np.clip(em, 0.0, 1.0)


def tex_emissive():
    """2048x2048 architectural luminaire emission swatch sheet."""
    n = 2048
    rgb = np.full((n, n, 3), (0.95, 0.88, 0.74))
    em = np.full((n, n, 3), (0.95, 0.88, 0.74))
    swatches = [
        (0, n // 4, (1.00, 0.90, 0.72)),       # EM_WARM
        (n // 4, n // 2, (1.00, 0.93, 0.78)),  # EM_SOFFIT
        (n // 2, 3 * n // 4, (1.00, 0.76, 0.42)),  # EM_AMBER
        (3 * n // 4, n, (0.96, 0.97, 1.00)),   # EM_SOFT
    ]
    for x0, x1, col in swatches:
        rgb[:, x0:x1] = col
        em[:, x0:x1] = col
    return rgb, None, orm_map(np.full((n, n), 0.25), 0.0), em


def load_packed_image(name, arr, noncolor):
    p = TMP / f"v16_belmont_{name}.png"
    write_png(p, arr)
    im = bpy.data.images.load(str(p))
    im.name = name
    if noncolor:
        im.colorspace_settings.name = "Non-Color"
    im.pack()
    return im


def make_materials():
    """Creates all PBR materials using Blender 5.3 disk save -> reload -> pack."""
    spec = {
        "BL_Brick1924": tex_brick1924,
        "BL_Limestone": tex_limestone,
        "BL_ClayTileRoof": tex_clay_tile,
        "BL_MassTimber": tex_mass_timber,
        "BL_CedarSiding": tex_cedar_siding,
        "BL_Concrete": tex_concrete,
        "BL_Metal": tex_metal,
        "BL_BarkDust": tex_bark,
        "BL_FoliageCutout": tex_foliage_cutout,
        "BL_InteriorAtlas": tex_interior_atlas,
        "BL_Emissive": tex_emissive,
        "BL_GlassClear": None,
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
            # Clear architectural glazing (alpha ~0.34 driven by vertex alpha)
            L(vc.outputs["Color"], bs.inputs["Base Color"])
            L(vc.outputs["Alpha"], bs.inputs["Alpha"])
            bs.inputs["Roughness"].default_value = 0.07
            if "IOR" in bs.inputs:
                bs.inputs["IOR"].default_value = 1.52
            if "Specular IOR Level" in bs.inputs:
                bs.inputs["Specular IOR Level"].default_value = 0.65
            mats[name] = m
            continue

        t = fn()

        def img_node(im):
            nd = nt.nodes.new("ShaderNodeTexImage")
            nd.image = im
            return nd

        alb = img_node(load_packed_image(f"{name}_albedo", t[0], False))
        mx = nt.nodes.new("ShaderNodeMix")
        mx.data_type = "RGBA"
        mx.blend_type = "MULTIPLY"
        mx.inputs[0].default_value = 1.0
        L(alb.outputs["Color"], mx.inputs[6])
        L(vc.outputs["Color"], mx.inputs[7])
        L(mx.outputs[2], bs.inputs["Base Color"])
        if t[0].shape[2] == 4:
            L(alb.outputs["Alpha"], bs.inputs["Alpha"])
        if t[1] is not None:
            nm = nt.nodes.new("ShaderNodeNormalMap")
            nm.inputs["Strength"].default_value = 0.85
            L(img_node(load_packed_image(f"{name}_normal", t[1], True)).outputs["Color"], nm.inputs["Color"])
            L(nm.outputs["Normal"], bs.inputs["Normal"])
        sep = nt.nodes.new("ShaderNodeSeparateColor")
        L(img_node(load_packed_image(f"{name}_orm", t[2], True)).outputs["Color"], sep.inputs[0])
        L(sep.outputs[1], bs.inputs["Roughness"])
        L(sep.outputs[2], bs.inputs["Metallic"])
        if len(t) > 3 and t[3] is not None:
            L(img_node(load_packed_image(f"{name}_emission", t[3], False)).outputs["Color"], bs.inputs["Emission Color"])
            bs.inputs["Emission Strength"].default_value = 2.4 if name == "BL_Emissive" else 1.25
        mats[name] = m
        print(f"  [Material] {name} packed (2048x2048)", flush=True)
    return mats


# =============================================================================
# 6. ARCHITECTURAL BUILDERS — HISTORIC 1924 BRICK LIBRARY CORE
# =============================================================================
def arched_window_bay(w, u0, u1, v_bot, v_top, win_w=1.84, v_sill=B + 1.52, v_spring=B + 3.68, rec=-0.32):
    """Brick bay containing a deeply recessed tall arched multi-pane window with stone keystone & sill."""
    uc = 0.5 * (u0 + u1)
    r = win_w * 0.5
    wl, wr = uc - r, uc + r
    # Solid brick below sill and piers flanking the opening (both exterior & interior faces!)
    w.q("BL_Brick1924", u0, u1, v_bot, v_sill, 0.0, BRICK_TINT)
    w.q("BL_Brick1924", u0, u1, v_bot, v_sill, rec, mul(LIMESTONE_CREAM, 0.88), back=True)
    for a, b in ((u0, wl), (wr, u1)):
        if b - a > 0.02:
            w.q("BL_Brick1924", a, b, v_sill, v_top, 0.0, BRICK_TINT)
            w.q("BL_Brick1924", a, b, v_sill, v_top, rec, mul(LIMESTONE_CREAM, 0.90), back=True)

    # Semicircular arch spandrel above the arch opening (10 smooth segments)
    nseg = 10
    angs = [math.pi * (1.0 - i / nseg) for i in range(nseg + 1)]
    pts_arch = [(uc + r * math.cos(a), v_spring + r * math.sin(a)) for a in angs]
    pts_out = [(uc + (r + 0.17) * math.cos(a), v_spring + (r + 0.17) * math.sin(a)) for a in angs]
    pts_fan = [(uc + r * 0.48 * math.cos(a), v_spring + r * 0.48 * math.sin(a)) for a in angs]
    for i in range(nseg):
        ua, va = pts_arch[i]
        ub, vb = pts_arch[i + 1]
        # Exterior brick spandrel up to v_top
        quad("BL_Brick1924", [w.p(ua, va, 0.0), w.p(ub, vb, 0.0), w.p(ub, v_top, 0.0), w.p(ua, v_top, 0.0)], BRICK_TINT)
        # Interior spandrel face
        quad("BL_Limestone", [w.p(ub, vb, rec), w.p(ua, va, rec), w.p(ua, v_top, rec), w.p(ub, v_top, rec)], mul(LIMESTONE_CREAM, 0.90))
        # Deep arched masonry soffit reveal
        quad("BL_Limestone", [w.p(ua, va, rec), w.p(ub, vb, rec), w.p(ub, vb, 0.0), w.p(ua, va, 0.0)], LIMESTONE_DARK)
        # Projecting limestone archivolt band
        oa, ova = pts_out[i]
        ob, ovb = pts_out[i + 1]
        quad("BL_Limestone", [w.p(ua, va, 0.05), w.p(ub, vb, 0.05), w.p(ob, ovb, 0.05), w.p(oa, ova, 0.05)], LIMESTONE_CREAM)
        quad("BL_Limestone", [w.p(oa, ova, 0.05), w.p(ob, ovb, 0.05), w.p(ob, ovb, 0.0), w.p(oa, ova, 0.0)], LIMESTONE_DARK)

    # Molded limestone keystone at crown
    w.b("BL_Limestone", uc - 0.14, uc + 0.14, v_spring + r - 0.05, v_spring + r + 0.26, 0.0, 0.11, LIMESTONE_CREAM, bottom=True)
    # Recessed vertical masonry jambs
    quad("BL_Brick1924", [w.p(wl, v_sill, rec), w.p(wl, v_sill, 0.0), w.p(wl, v_spring, 0.0), w.p(wl, v_spring, rec)], mul(BRICK_TINT, 0.85))
    quad("BL_Brick1924", [w.p(wr, v_sill, 0.0), w.p(wr, v_sill, rec), w.p(wr, v_spring, rec), w.p(wr, v_spring, 0.0)], mul(BRICK_TINT, 0.85))
    # Molded projecting limestone sill + twin carved sill corbels
    w.b("BL_Limestone", wl - 0.15, wr + 0.15, v_sill - 0.14, v_sill, rec, 0.13, LIMESTONE_CREAM, bottom=True)
    for cu in (wl - 0.04, wr + 0.04):
        w.b("BL_Limestone", cu - 0.07, cu + 0.07, v_sill - 0.26, v_sill - 0.14, 0.0, 0.10, LIMESTONE_DARK, bottom=True)

    # Clear architectural glass plane inside reveal (so interior books/lamps shine through!)
    gd = rec + 0.06
    w.q("BL_GlassClear", wl + 0.04, wr - 0.04, v_sill + 0.04, v_spring, gd, GLASS_HISTORIC)
    for i in range(nseg):
        ua, va = pts_arch[i]
        ub, vb = pts_arch[i + 1]
        tri("BL_GlassClear", [w.p(uc, v_spring, gd), w.p(ub, vb, gd), w.p(ua, va, gd)], GLASS_HISTORIC)

    # Multi-pane wood/bronze window frame & muntins
    md0, md1 = gd - 0.02, gd + 0.05
    w.b("BL_Metal", wl, wl + 0.06, v_sill, v_spring, md0, md1, CREAM_MUNTIN, top=False)
    w.b("BL_Metal", wr - 0.06, wr, v_sill, v_spring, md0, md1, CREAM_MUNTIN, top=False)
    w.b("BL_Metal", wl, wr, v_spring - 0.045, v_spring + 0.045, md0, md1, CREAM_MUNTIN, ends=False)
    # 2 vertical muntins + 3 lower horizontal transoms
    for frac in (1.0 / 3.0, 2.0 / 3.0):
        um = wl + win_w * frac
        w.b("BL_Metal", um - 0.018, um + 0.018, v_sill + 0.04, v_spring - 0.04, md0, md1, CREAM_MUNTIN, top=False)
    for frac in (0.25, 0.50, 0.75):
        vm = v_sill + (v_spring - v_sill) * frac
        w.b("BL_Metal", wl + 0.05, wr - 0.05, vm - 0.018, vm + 0.018, md0, md1, CREAM_MUNTIN, ends=False)
    # Concentric inner fanlight ring & 5 radial fanlight muntin spokes
    for i in range(nseg):
        fa, fva = pts_fan[i]
        fb, fvb = pts_fan[i + 1]
        cyl("BL_Metal", w.p(fa, fva, gd + 0.02), w.p(fb, fvb, gd + 0.02), 0.014, 0.014, 4, CREAM_MUNTIN, cap=False)
    for ang_deg in (30.0, 60.0, 90.0, 120.0, 150.0):
        ar = math.radians(ang_deg)
        cyl("BL_Metal", w.p(uc, v_spring, gd + 0.02),
            w.p(uc + r * 0.96 * math.cos(ar), v_spring + r * 0.96 * math.sin(ar), gd + 0.02),
            0.015, 0.015, 4, CREAM_MUNTIN, cap=False)


def build_historic_1924():
    global OBJ
    OBJ = "BL_Historic1924"

    # ------------------------------------------------------------------ West Chavez Facade (1924 Brick)
    w_w = Wall((HX_W, HZ_N), (HX_W, HZ_S))  # u=0 at HZ_N (-519.11), u=18.76 at HZ_S (-500.35)
    u_pn = PZ_N - HZ_N   # 7.06 m (north edge of projecting portico)
    u_ps = PZ_S - HZ_N   # 11.42 m (south edge of projecting portico)

    # Limestone water table & drip cap along north & south wings of West facade
    for a, b in ((0.0, u_pn + 0.05), (u_ps - 0.05, w_w.L)):
        w_w.b("BL_Limestone", a, b, FOUND_LO, H_WATER_TOP, -0.32, 0.06, LIMESTONE_CREAM, ends=False, top=False)
        w_w.b("BL_Limestone", a - 0.04, b + 0.04, H_WATER_TOP, H_WATER_TOP + 0.11, -0.05, 0.11, LIMESTONE_CREAM)

    # 2 arched windows north of portico, 2 arched windows south of portico
    mid_n = u_pn * 0.5
    arched_window_bay(w_w, 0.45, mid_n, H_WATER_TOP + 0.11, H_FRIEZE_BOT, win_w=1.80)
    arched_window_bay(w_w, mid_n, u_pn - 0.15, H_WATER_TOP + 0.11, H_FRIEZE_BOT, win_w=1.80)
    mid_s = 0.5 * (u_ps + w_w.L - 0.45)
    arched_window_bay(w_w, u_ps + 0.15, mid_s, H_WATER_TOP + 0.11, H_FRIEZE_BOT, win_w=1.80)
    arched_window_bay(w_w, mid_s, w_w.L - 0.45, H_WATER_TOP + 0.11, H_FRIEZE_BOT, win_w=1.80)
    # Corner brick pilasters, alternating limestone quoins & capitals
    for a, b in ((0.0, 0.45), (w_w.L - 0.45, w_w.L)):
        w_w.b("BL_Brick1924", a, b, H_WATER_TOP + 0.11, H_FRIEZE_BOT, -0.32, 0.08, BRICK_TINT, top=False)
        w_w.b("BL_Limestone", a - 0.03, b + 0.03, H_FRIEZE_BOT - 0.24, H_FRIEZE_BOT, 0.0, 0.13, LIMESTONE_CREAM)
        for qv in np.arange(H_WATER_TOP + 0.35, H_FRIEZE_BOT - 0.45, 0.62):
            w_w.b("BL_Limestone", a - 0.02, b + 0.02, qv, qv + 0.28, 0.06, 0.11, LIMESTONE_CREAM)

    # Molded limestone entablature frieze & cornice across West facade
    w_w.b("BL_Limestone", -0.08, w_w.L + 0.08, H_FRIEZE_BOT, H_EAVE_Y, -0.35, 0.12, LIMESTONE_CREAM, bottom=True)
    w_w.b("BL_Limestone", -0.14, w_w.L + 0.14, H_EAVE_Y - 0.18, H_EAVE_Y + 0.06, 0.0, 0.28, LIMESTONE_CREAM, bottom=True)
    # Rhythmic dentil cornice brackets & deeper carved eave rafters along West overhang
    for u in np.arange(0.35, w_w.L - 0.25, 0.88):
        w_w.b("BL_Limestone", u - 0.07, u + 0.07, H_EAVE_Y - 0.34, H_EAVE_Y - 0.16, 0.10, 0.26, LIMESTONE_DARK, bottom=True)
        w_w.b("BL_MassTimber", u - 0.05, u + 0.05, H_EAVE_Y - 0.22, H_EAVE_Y - 0.04, 0.22, 0.54, mul(FIR_WARM, 0.72), bottom=True)

    # Oxidized copper downspouts with wall straps at SW and NW 1924 brick corners
    for dz_ds in (HZ_N + 0.22, HZ_S - 0.22):
        cyl("BL_Metal", (HX_W - 0.14, FOUND_LO + 0.8, dz_ds), (HX_W - 0.14, H_EAVE_Y - 0.02, dz_ds), 0.048, 0.048, 6, COPPER_PATINA, cap=False)
        for sv in (B + 1.5, B + 3.4, B + 5.1):
            box("BL_Metal", (HX_W - 0.10, sv, dz_ds), (0.14, 0.05, 0.12), COPPER_AGED)

    # ------------------------------------------------------------------ Projecting 1924 Chavez Entrance Portico
    pw_w = Wall((PX_W, PZ_N), (PX_W, PZ_S))
    pw_n = Wall((PX_E, PZ_N), (PX_W, PZ_N))
    pw_s = Wall((PX_W, PZ_S), (PX_E, PZ_S))

    # Portico side returns (brick + limestone water table + cornice)
    for sw in (pw_n, pw_s):
        sw.b("BL_Limestone", 0.0, sw.L, FOUND_LO, H_WATER_TOP, -0.25, 0.06, LIMESTONE_CREAM, top=False)
        sw.b("BL_Brick1924", 0.0, sw.L, H_WATER_TOP, H_FRIEZE_BOT - 0.10, -0.25, 0.0, BRICK_TINT, top=False)
        sw.b("BL_Limestone", -0.04, sw.L + 0.08, H_FRIEZE_BOT - 0.10, H_EAVE_Y - 0.35, -0.25, 0.12, LIMESTONE_CREAM, bottom=True)

    # Portico West Face: classical limestone pilasters, engraved frieze plaque, recessed arched heritage entry
    pw_w.b("BL_Limestone", -0.06, pw_w.L + 0.06, FOUND_LO, FLOOR_Y, -0.30, 0.08, LIMESTONE_CREAM)
    # Flanking brick + fluted limestone classical pilasters (with 3 carved flute ribs each)
    for a, b in ((0.0, 0.92), (pw_w.L - 0.92, pw_w.L)):
        pw_w.b("BL_Brick1924", a, b, FLOOR_Y, H_FRIEZE_BOT - 0.10, -0.28, 0.0, BRICK_TINT, top=False)
        c_u = 0.5 * (a + b)
        pw_w.b("BL_Limestone", c_u - 0.30, c_u + 0.30, FLOOR_Y, H_FRIEZE_BOT - 0.10, 0.0, 0.15, LIMESTONE_CREAM, top=False)
        for fu in (-0.18, 0.0, 0.18):
            pw_w.b("BL_Limestone", c_u + fu - 0.032, c_u + fu + 0.032, FLOOR_Y + 0.42, H_FRIEZE_BOT - 0.40, 0.15, 0.185, LIMESTONE_CREAM, top=False)
        pw_w.b("BL_Limestone", c_u - 0.36, c_u + 0.36, FLOOR_Y, FLOOR_Y + 0.38, 0.0, 0.21, LIMESTONE_CREAM)
        pw_w.b("BL_Limestone", c_u - 0.37, c_u + 0.37, H_FRIEZE_BOT - 0.36, H_FRIEZE_BOT - 0.10, 0.0, 0.23, LIMESTONE_CREAM, bottom=True)
    # Engraved Limestone Entablature Plaque: "MULTNOMAH COUNTY LIBRARY • BELMONT"
    pw_w.b("BL_Limestone", -0.10, pw_w.L + 0.10, H_FRIEZE_BOT - 0.10, H_EAVE_Y - 0.34, -0.30, 0.14, LIMESTONE_CREAM, bottom=True)
    pw_w.q("BL_InteriorAtlas", 0.12, pw_w.L - 0.12, H_FRIEZE_BOT - 0.04, H_EAVE_Y - 0.42, 0.152, WHITE, UV_FRIEZE)
    # Pediment cornice cap + rhythmic portico dentils above engraved plaque
    pw_w.b("BL_Limestone", -0.18, pw_w.L + 0.18, H_EAVE_Y - 0.34, H_EAVE_Y - 0.14, -0.25, 0.34, LIMESTONE_CREAM, bottom=True)
    for du in np.arange(0.18, pw_w.L - 0.12, 0.44):
        pw_w.b("BL_Limestone", du - 0.05, du + 0.05, H_EAVE_Y - 0.42, H_EAVE_Y - 0.32, 0.14, 0.26, LIMESTONE_DARK, bottom=True)

    # Recessed heritage arched double doorway in center of portico (u = 0.92 .. 3.44)
    du0, du1 = 0.92, pw_w.L - 0.92
    dm = 0.5 * (du0 + du1)
    d_head = FLOOR_Y + 2.48
    d_rec = -0.52
    # Deep tiled threshold floor & portico ceiling soffit
    quad("BL_Limestone", [pw_w.p(du0, FLOOR_Y, 0.05), pw_w.p(du1, FLOOR_Y, 0.05), pw_w.p(du1, FLOOR_Y, d_rec), pw_w.p(du0, FLOOR_Y, d_rec)], LIMESTONE_DARK)
    quad("BL_Limestone", [pw_w.p(du0, H_FRIEZE_BOT - 0.10, d_rec), pw_w.p(du1, H_FRIEZE_BOT - 0.10, d_rec), pw_w.p(du1, H_FRIEZE_BOT - 0.10, 0.0), pw_w.p(du0, H_FRIEZE_BOT - 0.10, 0.0)], LIMESTONE_CREAM)
    quad("BL_Limestone", [pw_w.p(du0, FLOOR_Y, d_rec), pw_w.p(du0, FLOOR_Y, 0.0), pw_w.p(du0, H_FRIEZE_BOT - 0.10, 0.0), pw_w.p(du0, H_FRIEZE_BOT - 0.10, d_rec)], LIMESTONE_DARK)
    quad("BL_Limestone", [pw_w.p(du1, FLOOR_Y, 0.0), pw_w.p(du1, FLOOR_Y, d_rec), pw_w.p(du1, H_FRIEZE_BOT - 0.10, d_rec), pw_w.p(du1, H_FRIEZE_BOT - 0.10, 0.0)], LIMESTONE_DARK)
    # Recessed dark-bronze glazed double heritage doors + fanlight transom
    pw_w.q("BL_GlassClear", du0 + 0.08, du1 - 0.08, FLOOR_Y + 0.28, H_FRIEZE_BOT - 0.20, d_rec + 0.04, GLASS_HISTORIC)
    for u in (du0 + 0.04, dm - 0.04, dm + 0.04, du1 - 0.04):
        pw_w.b("BL_Metal", u - 0.04, u + 0.04, FLOOR_Y, H_FRIEZE_BOT - 0.12, d_rec, d_rec + 0.09, BRONZE_DARK, top=False)
    for v in (FLOOR_Y + 0.14, d_head, H_FRIEZE_BOT - 0.18):
        pw_w.b("BL_Metal", du0, du1, v - 0.07, v + 0.07, d_rec, d_rec + 0.09, BRONZE_DARK, ends=False)
    # Brass push-bar door pulls
    for s in (-0.16, 0.16):
        cyl("BL_Metal", pw_w.p(dm + s, FLOOR_Y + 0.90, d_rec + 0.13), pw_w.p(dm + s, FLOOR_Y + 1.38, d_rec + 0.13), 0.018, 0.018, 5, OCHRE_ACCENT)
    # Flanking heritage bronze carriage lanterns with warm amber glow
    for lu in (0.46, pw_w.L - 0.46):
        lv = FLOOR_Y + 2.32
        pw_w.b("BL_Metal", lu - 0.06, lu + 0.06, lv - 0.18, lv + 0.18, 0.16, 0.24, BRONZE_DARK)
        pw_w.b("BL_Metal", lu - 0.13, lu + 0.13, lv + 0.14, lv + 0.24, 0.24, 0.46, BRONZE_DARK, bottom=True)
        pw_w.b("BL_Metal", lu - 0.11, lu + 0.11, lv - 0.22, lv - 0.16, 0.26, 0.44, BRONZE_DARK)
        pw_w.b("BL_Emissive", lu - 0.09, lu + 0.09, lv - 0.16, lv + 0.14, 0.28, 0.42, WHITE, uv=EM_AMBER)

    # ------------------------------------------------------------------ South Taylor Facade (1924 Brick)
    w_s = Wall((HX_W, HZ_S), (HX_E, HZ_S))  # length 10.33 m
    w_s.b("BL_Limestone", 0.0, w_s.L, FOUND_LO, H_WATER_TOP, -0.32, 0.06, LIMESTONE_CREAM, ends=False, top=False)
    w_s.b("BL_Limestone", -0.04, w_s.L + 0.04, H_WATER_TOP, H_WATER_TOP + 0.11, -0.05, 0.11, LIMESTONE_CREAM)
    # 3 tall arched reading-room windows facing SE Taylor St
    edges_s = [0.48, 3.60, 6.72, w_s.L - 0.48]
    for a, b in zip(edges_s, edges_s[1:]):
        arched_window_bay(w_s, a, b, H_WATER_TOP + 0.11, H_FRIEZE_BOT, win_w=1.84)
    for a, b in ((0.0, 0.48), (w_s.L - 0.48, w_s.L)):
        w_s.b("BL_Brick1924", a, b, H_WATER_TOP + 0.11, H_FRIEZE_BOT, -0.32, 0.08, BRICK_TINT, top=False)
        w_s.b("BL_Limestone", a - 0.03, b + 0.03, H_FRIEZE_BOT - 0.24, H_FRIEZE_BOT, 0.0, 0.13, LIMESTONE_CREAM)
    w_s.b("BL_Limestone", -0.08, w_s.L + 0.08, H_FRIEZE_BOT, H_EAVE_Y, -0.35, 0.12, LIMESTONE_CREAM, bottom=True)
    w_s.b("BL_Limestone", -0.14, w_s.L + 0.14, H_EAVE_Y - 0.18, H_EAVE_Y + 0.06, 0.0, 0.28, LIMESTONE_CREAM, bottom=True)
    for u in np.arange(0.45, w_s.L - 0.35, 0.88):
        w_s.b("BL_Limestone", u - 0.07, u + 0.07, H_EAVE_Y - 0.34, H_EAVE_Y - 0.16, 0.10, 0.26, LIMESTONE_DARK, bottom=True)
        w_s.b("BL_MassTimber", u - 0.05, u + 0.05, H_EAVE_Y - 0.22, H_EAVE_Y - 0.04, 0.22, 0.54, mul(FIR_WARM, 0.72), bottom=True)

    # Small East-facing return at south jog (-24.13, -500.35) -> (-24.12, -501.87)
    w_sj = Wall((HX_E, HZ_S), (HX_E, EZ_S))
    w_sj.b("BL_Limestone", 0.0, w_sj.L, FOUND_LO, H_WATER_TOP + 0.11, -0.30, 0.08, LIMESTONE_CREAM)
    w_sj.b("BL_Brick1924", 0.0, w_sj.L, H_WATER_TOP + 0.11, H_FRIEZE_BOT, -0.30, 0.0, BRICK_TINT, top=False)
    w_sj.b("BL_Limestone", -0.05, w_sj.L + 0.05, H_FRIEZE_BOT, H_EAVE_Y, -0.30, 0.12, LIMESTONE_CREAM)

    # North wall of 1924 wing facing the recessed Chavez entry court (-34.45..-32.73 at Z=-519.11)
    w_nc = Wall((LX_W, HZ_N), (HX_W, HZ_N))
    w_nc.b("BL_Limestone", 0.0, w_nc.L, FOUND_LO, H_WATER_TOP + 0.11, -0.30, 0.08, LIMESTONE_CREAM)
    w_nc.b("BL_Brick1924", 0.0, w_nc.L, H_WATER_TOP + 0.11, H_FRIEZE_BOT, -0.30, 0.0, BRICK_TINT, top=False)
    w_nc.b("BL_Limestone", -0.05, w_nc.L + 0.05, H_FRIEZE_BOT, H_EAVE_Y, -0.30, 0.12, LIMESTONE_CREAM)

    # ------------------------------------------------------------------ Pitched Clay-Tile Hipped Roof (1924 Core)
    ov = 0.56
    rx0, rx1 = HX_W - ov, HX_E + 0.20
    rz0, rz1 = HZ_N - 0.35, HZ_S + ov
    rmx = 0.5 * (rx0 + rx1)
    rzn, rzs = rz0 + 4.9, rz1 - 4.9
    ye, yr = H_EAVE_Y - 0.02, H_RIDGE_Y

    # Main 4 hipped roof slopes
    quad("BL_ClayTileRoof", [(rx0, ye, rz0), (rx0, ye, rz1), (rmx, yr, rzs), (rmx, yr, rzn)], CLAY_TILE_TINT)  # West
    quad("BL_ClayTileRoof", [(rx1, ye, rz1), (rx1, ye, rz0), (rmx, yr, rzn), (rmx, yr, rzs)], CLAY_TILE_TINT)  # East
    tri("BL_ClayTileRoof", [(rx0, ye, rz1), (rx1, ye, rz1), (rmx, yr, rzs)], CLAY_TILE_TINT)                   # South hip
    tri("BL_ClayTileRoof", [(rx1, ye, rz0), (rx0, ye, rz0), (rmx, yr, rzn)], CLAY_TILE_TINT)                   # North hip

    # Under-eave horizontal soffit + oxidized copper fascia gutters
    quad("BL_Limestone", [(rx0, ye, rz1), (rx0, ye, rz0), (HX_W, ye, rz0), (HX_W, ye, rz1)], LIMESTONE_DARK)
    quad("BL_Limestone", [(rx1, ye, rz1), (rx0, ye, rz1), (rx0, ye, HZ_S), (rx1, ye, HZ_S)], LIMESTONE_DARK)
    # Copper ridge roll & hip flashing caps
    cyl("BL_Metal", (rmx, yr + 0.05, rzn), (rmx, yr + 0.05, rzs), 0.09, 0.09, 6, COPPER_PATINA)
    for hx, hz, rx_t, rz_t in (
        (rx0, rz0, rmx, rzn), (rx0, rz1, rmx, rzs),
        (rx1, rz1, rmx, rzs), (rx1, rz0, rmx, rzn),
    ):
        cyl("BL_Metal", (hx, ye + 0.04, hz), (rx_t, yr + 0.04, rz_t), 0.065, 0.065, 5, COPPER_PATINA)
    # Copper eave gutters along West & South + scalloped 3D barrel clay-tile starter rolls along eaves
    box("BL_Metal", (rx0 - 0.04, ye - 0.02, 0.5 * (rz0 + rz1)), (0.14, 0.14, rz1 - rz0 + 0.12), COPPER_PATINA)
    box("BL_Metal", (0.5 * (rx0 + rx1), ye - 0.02, rz1 + 0.04), (rx1 - rx0 + 0.14, 0.14, 0.14), COPPER_PATINA)
    for tz in np.arange(rz0 + 0.35, rz1 - 0.25, 0.72):
        cyl("BL_ClayTileRoof", (rx0 + 0.04, ye + 0.06, tz), (rx0 + 0.58, ye + 0.26, tz), 0.08, 0.08, 5, CLAY_TILE_TINT)
    for tx in np.arange(rx0 + 0.45, rx1 - 0.35, 0.72):
        cyl("BL_ClayTileRoof", (tx, ye + 0.06, rz1 - 0.04), (tx, ye + 0.26, rz1 - 0.58), 0.08, 0.08, 5, CLAY_TILE_TINT)

    # Cross-hipped clay-tile roof over projecting Chavez Portico
    prx0, prx1 = PX_W - 0.42, HX_W + 0.90
    prz0, prz1 = PZ_N - 0.42, PZ_S + 0.42
    pr_zc = 0.5 * (prz0 + prz1)
    pye, pyr = H_EAVE_Y - 0.22, H_EAVE_Y + 0.85
    quad("BL_ClayTileRoof", [(prx0, pye, prz0), (prx1, pye, prz0), (prx1, pyr, pr_zc), (prx0 + 1.0, pyr, pr_zc)], CLAY_TILE_TINT)
    quad("BL_ClayTileRoof", [(prx1, pye, prz1), (prx0, pye, prz1), (prx0 + 1.0, pyr, pr_zc), (prx1, pyr, pr_zc)], CLAY_TILE_TINT)
    tri("BL_ClayTileRoof", [(prx0, pye, prz0), (prx0, pye, prz1), (prx0 + 1.0, pyr, pr_zc)], CLAY_TILE_TINT)
    cyl("BL_Metal", (prx0 + 1.0, pyr + 0.04, pr_zc), (prx1, pyr + 0.04, pr_zc), 0.07, 0.07, 5, COPPER_PATINA)
    quad("BL_Limestone", [(prx0, pye, prz1), (prx0, pye, prz0), (PX_W, pye, prz0), (PX_W, pye, prz1)], LIMESTONE_DARK)

    # Historic 1924 brick chimney stack with corbeled limestone crown
    chx, chz = -25.85, -506.2
    box("BL_Brick1924", (chx, H_EAVE_Y + 1.35, chz), (1.05, 2.55, 1.05), BRICK_TINT, skip="b")
    box("BL_Limestone", (chx, H_EAVE_Y + 2.68, chz), (1.24, 0.20, 1.24), LIMESTONE_CREAM)
    box("BL_Metal", (chx, H_EAVE_Y + 2.86, chz), (0.68, 0.16, 0.68), COPPER_AGED, skip="b")

    # Historic interior flat plaster/timber ceiling & exposed brick archway opening to East Gallery
    quad("BL_MassTimber", [(HX_W + 0.3, H_FRIEZE_BOT + 0.25, HZ_S - 0.3), (HX_W + 0.3, H_FRIEZE_BOT + 0.25, HZ_N + 0.3),
                           (HX_E, H_FRIEZE_BOT + 0.25, HZ_N + 0.3), (HX_E, H_FRIEZE_BOT + 0.25, HZ_S - 0.3)], FIR_GOLD)


# =============================================================================
# 7. ARCHITECTURAL BUILDERS — BORA MODERN MASS-TIMBER & GLASS EXPANSION
# =============================================================================
def curtain_wall(w, u0, u1, v_curb, v_top, bays, transoms, depth=0.16, frame=BRONZE_DARK):
    """Double-height architectural curtain wall with deep dark-bronze mullions & clear glazing."""
    # Board-formed concrete sill curb buried down to FOUND_LO
    w.b("BL_Concrete", u0, u1, FOUND_LO, v_curb, -0.22, 0.05, CONC_CURB, ends=False)
    # Clear transparent glazing pane (alpha ~0.34, double-sided in GLB)
    w.q("BL_GlassClear", u0 + 0.04, u1 - 0.04, v_curb + 0.04, v_top - 0.04, -0.02, GLASS_CLEAR)
    # Deep slender dark-bronze aluminum vertical structural mullions
    for i in range(bays + 1):
        u = u0 + (u1 - u0) * i / bays
        a, b = (u0, u0 + 0.08) if i == 0 else ((u1 - 0.08, u1) if i == bays else (u - 0.04, u + 0.04))
        w.b("BL_Metal", a, b, v_curb, v_top, -depth * 0.5, depth * 0.5, frame, top=False, bottom=False)
    # Horizontal transoms
    for tv in [v_curb + 0.04] + list(transoms) + [v_top - 0.04]:
        w.b("BL_Metal", u0, u1, tv - 0.045, tv + 0.045, -depth * 0.4, depth * 0.4, frame, ends=False)


def build_timber_pavilion():
    global OBJ
    OBJ = "BL_TimberPavilion"

    # ------------------------------------------------------------------ North Pavilion Curtain Walls
    # West Chavez face of North Pavilion (X = -35.68, Z = -531.84 .. -521.88, L = 9.96 m)
    wn_w = Wall((NX_W, NZ_N), (NX_W, NZ_S))
    curtain_wall(wn_w, 0.0, wn_w.L, N_CURB_TOP, N_GLASS_TOP, bays=4, transoms=[B + 2.88, MEZZ_Y, B + 6.42])

    # North Salmon face of North Pavilion (Z = -531.84, X = -16.61 .. -35.68, L = 19.07 m)
    # Eastmost 3.6 m is vertical cedar rainscreen stair/service core; remaining 15.47 m is full glass!
    wn_n = Wall((NX_E, NZ_N), (NX_W, NZ_N))
    core_w = 3.60
    wn_n.b("BL_Concrete", 0.0, core_w, FOUND_LO, N_CURB_TOP, -0.25, 0.05, CONC_CURB)
    wn_n.b("BL_CedarSiding", 0.0, core_w, N_CURB_TOP, N_SOFFIT_Y, -0.25, 0.06, CEDAR_RICH, top=False)
    # Clerestory ribbon window punched in upper cedar core
    wn_n.q("BL_GlassClear", 0.55, core_w - 0.55, B + 6.45, B + 7.55, 0.07, GLASS_CLEAR)
    wn_n.b("BL_Metal", 0.50, core_w - 0.50, B + 6.40, B + 6.48, 0.02, 0.11, BRONZE_DARK)
    wn_n.b("BL_Metal", 0.50, core_w - 0.50, B + 7.52, B + 7.60, 0.02, 0.11, BRONZE_DARK)
    curtain_wall(wn_n, core_w, wn_n.L, N_CURB_TOP, N_GLASS_TOP, bays=6, transoms=[B + 2.88, MEZZ_Y, B + 6.42])

    # East face of North Pavilion (X = -16.61, Z = -521.88 .. -531.84, L = 9.96 m)
    wn_e = Wall((NX_E, NZ_S), (NX_E, NZ_N))
    # South 5.2 m glazed reading view, North 4.76 m vertical cedar rainscreen core
    curtain_wall(wn_e, 0.0, 5.20, N_CURB_TOP, N_GLASS_TOP, bays=2, transoms=[B + 2.88, MEZZ_Y, B + 6.42])
    wn_e.b("BL_Concrete", 5.20, wn_e.L, FOUND_LO, N_CURB_TOP, -0.25, 0.05, CONC_CURB)
    wn_e.b("BL_CedarSiding", 5.20, wn_e.L, N_CURB_TOP, N_SOFFIT_Y, -0.25, 0.06, CEDAR_RICH, top=False)

    # South return of North Pavilion facing the Chavez Entry Court (X = -35.68 .. -32.73 at Z = -521.88)
    wn_sc = Wall((NX_W, NZ_S), (LX_W, NZ_S))
    curtain_wall(wn_sc, 0.0, wn_sc.L, N_CURB_TOP, N_GLASS_TOP, bays=2, transoms=[B + 2.88, MEZZ_Y, B + 6.42])
    # South return of North Pavilion projecting east of East Gallery (X = -18.54 .. -16.61 at Z = -521.85)
    wn_se = Wall((EX_E, NZ_S), (NX_E, NZ_S))
    wn_se.b("BL_Concrete", 0.0, wn_se.L, FOUND_LO, N_CURB_TOP, -0.25, 0.05, CONC_CURB)
    wn_se.b("BL_CedarSiding", 0.0, wn_se.L, N_CURB_TOP, N_SOFFIT_Y, -0.25, 0.06, CEDAR_RICH, top=False)
    # Upper South clerestory wall of North Pavilion rising above the lower Entry Link & East Gallery
    wn_su = Wall((LX_W, NZ_S), (EX_E, NZ_S))
    curtain_wall(wn_su, 0.0, wn_su.L, E_FASCIA_TOP - 0.10, N_GLASS_TOP, bays=5, transoms=[])

    # Vertical western red cedar architectural sun-shading fins along NW corner (signature Bora detail!)
    for zf in np.linspace(NZ_N + 0.55, NZ_N + 2.95, 5):
        box("BL_CedarSiding", (NX_W - 0.18, B + 4.35, zf), (0.30, 7.50, 0.07), CEDAR_RICH)
    for xf in np.linspace(NX_E - core_w - 0.45, NX_E - core_w - 2.45, 4):
        box("BL_CedarSiding", (xf, B + 4.35, NZ_N - 0.18), (0.07, 7.50, 0.30), CEDAR_RICH)

    # ------------------------------------------------------------------ Exposed Golden Douglas-Fir Glulam Structure
    # 12 tall structural glulam columns (0.30 x 0.30 m) with dark-bronze steel knife-plate base shoes
    col_xs = [-35.05, -30.50, -25.80, -21.20]
    col_zs = [-531.15, -526.85, -522.45]
    for cx in col_xs:
        for cz in col_zs:
            # Skip interior center column right at the entry sightline
            if abs(cx + 30.50) < 0.2 and abs(cz + 526.85) < 0.2:
                continue
            box("BL_MassTimber", (cx, 0.5 * (FLOOR_Y + N_SOFFIT_Y), cz), (0.28, N_SOFFIT_Y - FLOOR_Y, 0.28), FIR_GOLD, skip="tb")
            box("BL_Metal", (cx, FLOOR_Y + 0.14, cz), (0.33, 0.28, 0.33), BRONZE_DARK, skip="b")
            box("BL_Metal", (cx, N_SOFFIT_Y - 0.22, cz), (0.33, 0.22, 0.33), BRONZE_DARK, skip="t")

    # 6 Sweeping Vaulted / Arched Mass-Timber Glulam Roof Beams spanning E-W inside the Community Living Room
    beam_zs = np.linspace(NZ_N + 0.75, NZ_S - 0.75, 6)
    bx0, bx1 = NX_W + 0.35, NX_E - 0.45
    n_arc = 12
    arc_xs = np.linspace(bx0, bx1, n_arc + 1)
    # Vault rises gracefully from B + 7.52 at outer columns to B + 8.48 at center crown!
    arc_y = lambda x: B + 7.52 + 0.96 * math.sin(math.pi * (x - bx0) / (bx1 - bx0)) ** 0.85

    for bz in beam_zs:
        hw = 0.11  # glulam beam width 0.22 m, depth 0.44 m
        hd = 0.44
        for i in range(n_arc):
            xa, xb = arc_xs[i], arc_xs[i + 1]
            ya, yb = arc_y(xa), arc_y(xb)
            # Bottom, North, South faces of curved glulam arch rib
            quad("BL_MassTimber", [(xa, ya - hd, bz + hw), (xb, yb - hd, bz + hw), (xb, yb, bz + hw), (xa, ya, bz + hw)], FIR_WARM)
            quad("BL_MassTimber", [(xb, yb - hd, bz - hw), (xa, ya - hd, bz - hw), (xa, ya, bz - hw), (xb, yb, bz - hw)], FIR_WARM)
            quad("BL_MassTimber", [(xa, ya - hd, bz - hw), (xb, yb - hd, bz - hw), (xb, yb - hd, bz + hw), (xa, ya - hd, bz + hw)], mul(FIR_WARM, 0.86))
        # Dark-bronze steel tie rod + vertical king-post & side hangers across vault
        cyl("BL_Metal", (bx0 + 1.2, B + 7.36, bz), (bx1 - 1.2, B + 7.36, bz), 0.024, 0.024, 5, BRONZE_DARK, cap=False)
        for hx in (bx0 + 4.8, 0.5 * (bx0 + bx1), bx1 - 4.8):
            cyl("BL_Metal", (hx, B + 7.36, bz), (hx, arc_y(hx) - hd, bz), 0.018, 0.018, 4, BRONZE_DARK, cap=False)

    # Vaulted acoustic Douglas-fir wood-slat ceiling deck & 3D acoustic timber battens
    for i in range(n_arc):
        xa, xb = arc_xs[i], arc_xs[i + 1]
        ya, yb = arc_y(xa) + 0.02, arc_y(xb) + 0.02
        quad("BL_MassTimber", [(xa, ya, NZ_N + 0.15), (xb, yb, NZ_N + 0.15), (xb, yb, NZ_S - 0.15), (xa, ya, NZ_S - 0.15)], FIR_GOLD)
        if i > 0:
            box("BL_MassTimber", (xa, ya - 0.09, 0.5 * (NZ_N + NZ_S)), (0.10, 0.12, NZ_S - NZ_N - 0.4), FIR_WARM, skip="ns")

    # ------------------------------------------------------------------ Cantilevered Flat Mass-Timber Roof Overhang
    ov_w, ov_n, ov_e, ov_s = 1.28, 1.22, 0.88, 1.15
    rx0, rx1 = NX_W - ov_w, NX_E + ov_e
    rz0, rz1 = NZ_N - ov_n, NZ_S + ov_s

    # Warm Douglas-fir slatted soffit underside around the entire cantilevered perimeter!
    quad("BL_MassTimber", [(rx0, N_SOFFIT_Y, rz0), (NX_W, N_SOFFIT_Y, rz0), (NX_W, N_SOFFIT_Y, rz1), (rx0, N_SOFFIT_Y, rz1)], FIR_GOLD)
    quad("BL_MassTimber", [(NX_W, N_SOFFIT_Y, rz0), (rx1, N_SOFFIT_Y, rz0), (rx1, N_SOFFIT_Y, NZ_N), (NX_W, N_SOFFIT_Y, NZ_N)], FIR_GOLD)
    quad("BL_MassTimber", [(NX_E, N_SOFFIT_Y, NZ_N), (rx1, N_SOFFIT_Y, NZ_N), (rx1, N_SOFFIT_Y, rz1), (NX_E, N_SOFFIT_Y, rz1)], FIR_GOLD)
    quad("BL_MassTimber", [(NX_W, N_SOFFIT_Y, NZ_S), (rx1, N_SOFFIT_Y, NZ_S), (rx1, N_SOFFIT_Y, rz1), (NX_W, N_SOFFIT_Y, rz1)], FIR_GOLD)

    # 3D Acoustic Douglas-fir wood-slat soffit battens & exposed glulam outrigger tails
    for zt in np.linspace(NZ_N + 0.4, NZ_S - 0.4, 14):
        box("BL_MassTimber", (NX_W - ov_w * 0.52, N_SOFFIT_Y - 0.08, zt), (ov_w * 0.94, 0.14, 0.11), FIR_WARM, skip="e")
    for xt in np.linspace(NX_W + 0.5, NX_E - 0.5, 18):
        box("BL_MassTimber", (xt, N_SOFFIT_Y - 0.08, NZ_N - ov_n * 0.52), (0.11, 0.14, ov_n * 0.94), FIR_WARM, skip="s")
    for zt in np.linspace(NZ_N + 0.6, NZ_S - 0.6, 8):
        box("BL_MassTimber", (NX_E + ov_e * 0.50, N_SOFFIT_Y - 0.08, zt), (ov_e * 0.92, 0.14, 0.11), FIR_WARM, skip="w")

    # Warm recessed LED soffit downlights with dark-bronze trim bezels under West, North & South eaves
    for zl in np.linspace(NZ_N + 0.9, NZ_S - 0.7, 7):
        box("BL_Metal", (NX_W - 0.56, N_SOFFIT_Y - 0.015, zl), (0.36, 0.03, 0.36), BRONZE_DARK, skip="t")
        quad("BL_Emissive", [
            (NX_W - 0.71, N_SOFFIT_Y - 0.032, zl - 0.15), (NX_W - 0.41, N_SOFFIT_Y - 0.032, zl - 0.15),
            (NX_W - 0.41, N_SOFFIT_Y - 0.032, zl + 0.15), (NX_W - 0.71, N_SOFFIT_Y - 0.032, zl + 0.15),
        ], WHITE, EM_SOFFIT)
    for xl in np.linspace(NX_W + 1.2, NX_E - 3.8, 7):
        box("BL_Metal", (xl, N_SOFFIT_Y - 0.015, NZ_N - 0.56), (0.36, 0.03, 0.36), BRONZE_DARK, skip="t")
        quad("BL_Emissive", [
            (xl - 0.15, N_SOFFIT_Y - 0.032, NZ_N - 0.71), (xl + 0.15, N_SOFFIT_Y - 0.032, NZ_N - 0.71),
            (xl + 0.15, N_SOFFIT_Y - 0.032, NZ_N - 0.41), (xl - 0.15, N_SOFFIT_Y - 0.032, NZ_N - 0.41),
        ], WHITE, EM_SOFFIT)

    # Dark-bronze perimeter fascia band & gently vaulted upper standing-seam roof crown (reaching N_CROWN_Y = B + 9.20 m!)
    box("BL_Metal", (0.5 * (rx0 + rx1), 0.5 * (N_SOFFIT_Y + N_FASCIA_TOP), rz0), (rx1 - rx0, N_FASCIA_TOP - N_SOFFIT_Y, 0.24), BRONZE_DARK)
    box("BL_Metal", (0.5 * (rx0 + rx1), 0.5 * (N_SOFFIT_Y + N_FASCIA_TOP), rz1), (rx1 - rx0, N_FASCIA_TOP - N_SOFFIT_Y, 0.24), BRONZE_DARK)
    box("BL_Metal", (rx0, 0.5 * (N_SOFFIT_Y + N_FASCIA_TOP), 0.5 * (rz0 + rz1)), (0.24, N_FASCIA_TOP - N_SOFFIT_Y, rz1 - rz0), BRONZE_DARK)
    box("BL_Metal", (rx1, 0.5 * (N_SOFFIT_Y + N_FASCIA_TOP), 0.5 * (rz0 + rz1)), (0.24, N_FASCIA_TOP - N_SOFFIT_Y, rz1 - rz0), BRONZE_DARK)

    # Gently vaulted upper roof deck peaking cleanly at N_CROWN_Y = B + 9.20 m + standing-seam ribs
    vx = [rx0, rx0 + 4.5, 0.5 * (rx0 + rx1), rx1 - 4.5, rx1]
    vy = [N_FASCIA_TOP - 0.04, N_FASCIA_TOP + 0.28, N_CROWN_Y, N_FASCIA_TOP + 0.28, N_FASCIA_TOP - 0.04]
    for i in range(4):
        quad("BL_Metal", [(vx[i], vy[i], rz1), (vx[i + 1], vy[i + 1], rz1),
                          (vx[i + 1], vy[i + 1], rz0), (vx[i], vy[i], rz0)], mul(BRONZE_TRIM, 1.35))
        if vy[i] > N_FASCIA_TOP - 0.01 or vy[i + 1] > N_FASCIA_TOP - 0.01:
            quad("BL_Metal", [(vx[i + 1], N_FASCIA_TOP - 0.04, rz0), (vx[i], N_FASCIA_TOP - 0.04, rz0),
                              (vx[i], vy[i], rz0), (vx[i + 1], vy[i + 1], rz0)], BRONZE_DARK)
            quad("BL_Metal", [(vx[i], N_FASCIA_TOP - 0.04, rz1), (vx[i + 1], N_FASCIA_TOP - 0.04, rz1),
                              (vx[i + 1], vy[i + 1], rz1), (vx[i], vy[i], rz1)], BRONZE_DARK)
    # Standing-seam roof ribs running E-W across the vaulted roof
    for rz_rib in np.linspace(rz0 + 0.8, rz1 - 0.8, 10):
        for i in range(4):
            cyl("BL_Metal", (vx[i], vy[i] + 0.03, rz_rib), (vx[i + 1], vy[i + 1] + 0.03, rz_rib), 0.025, 0.025, 4, BRONZE_DARK, cap=False)

    # Low-profile screened architectural mechanical louver enclosure tucked below N_CROWN_Y = B + 9.20 m
    box("BL_Metal", (-19.2, N_FASCIA_TOP + 0.20, -526.8), (3.4, 0.40, 4.0), BRONZE_TRIM, skip="b")

    # ------------------------------------------------------------------ Glazed Civic Entry Link & Cantilevered Canopy
    wl_w = Wall((LX_W, LZ_N), (LX_W, LZ_S))  # X = -32.73, Z = -521.91 .. -519.10, L = 2.81 m
    # Automatic sliding bronze-framed glass doors standing welcomingly parted 1.6 m!
    dm = wl_w.L * 0.5
    door_h = FLOOR_Y + 2.45
    for s in (-1, 1):
        a, b = sorted((dm + s * 0.78, dm + s * 1.36))
        wl_w.q("BL_GlassClear", a, b, FLOOR_Y + 0.14, door_h, -0.02, GLASS_CLEAR)
        wl_w.b("BL_Metal", a, a + 0.06, FLOOR_Y, door_h, -0.06, 0.04, BRONZE_DARK, top=False)
        wl_w.b("BL_Metal", b - 0.06, b, FLOOR_Y, door_h, -0.06, 0.04, BRONZE_DARK, top=False)
        wl_w.b("BL_Metal", a, b, FLOOR_Y, FLOOR_Y + 0.15, -0.06, 0.04, BRONZE_DARK, ends=False)
    # Full-height upper transom glazing above sliding doors
    wl_w.b("BL_Metal", 0.0, wl_w.L, door_h, door_h + 0.16, -0.08, 0.06, BRONZE_DARK)
    wl_w.q("BL_GlassClear", 0.05, wl_w.L - 0.05, door_h + 0.16, L_ROOF_TOP - 0.20, -0.02, GLASS_CLEAR)
    wl_w.b("BL_Metal", 0.0, wl_w.L, L_ROOF_TOP - 0.22, L_ROOF_TOP, -0.10, 0.12, BRONZE_DARK)
    # Entry link roof slab & interior warm timber ceiling
    quad("BL_Metal", [(LX_W, L_ROOF_TOP, LZ_S), (LX_E, L_ROOF_TOP, LZ_S), (LX_E, L_ROOF_TOP, LZ_N), (LX_W, L_ROOF_TOP, LZ_N)], BRONZE_TRIM)
    quad("BL_MassTimber", [(LX_W, L_ROOF_TOP - 0.22, LZ_N), (LX_E, L_ROOF_TOP - 0.22, LZ_N), (LX_E, L_ROOF_TOP - 0.22, LZ_S), (LX_W, L_ROOF_TOP - 0.22, LZ_S)], FIR_GOLD)
    # Cantilevered Douglas-fir & dark-bronze civic entrance canopy projecting out to X = -35.85
    cx0, cx1 = NX_W - 0.15, LX_W + 0.05
    cz0, cz1 = LZ_N + 0.06, LZ_S - 0.06
    box("BL_Metal", (0.5 * (cx0 + cx1), L_CANOPY_Y + 0.14, 0.5 * (cz0 + cz1)), (cx1 - cx0, 0.26, cz1 - cz0), BRONZE_DARK, skip="b")
    quad("BL_MassTimber", [(cx0, L_CANOPY_Y, cz0), (cx1, L_CANOPY_Y, cz0), (cx1, L_CANOPY_Y, cz1), (cx0, L_CANOPY_Y, cz1)], FIR_GOLD)
    # Glowing recessed warm linear LED light strip under entry canopy
    quad("BL_Emissive", [(cx0 + 0.55, L_CANOPY_Y - 0.014, cz0 + 1.05), (cx1 - 0.45, L_CANOPY_Y - 0.014, cz0 + 1.05),
                         (cx1 - 0.45, L_CANOPY_Y - 0.014, cz1 - 1.05), (cx0 + 0.55, L_CANOPY_Y - 0.014, cz1 - 1.05)], WHITE, EM_WARM)

    # ------------------------------------------------------------------ East Reading Gallery Wing
    # East wall facing quiet rear garden (X = -18.54, Z = -501.85 .. -521.85, L = 20.00 m)
    we_e = Wall((EX_E, EZ_S), (EX_E, EZ_N))
    we_e.b("BL_Concrete", 0.0, we_e.L, FOUND_LO, N_CURB_TOP, -0.24, 0.05, CONC_CURB, ends=False)
    # Alternating vertical western red cedar rainscreen piers & 5 tall floor-to-ceiling reading windows
    segs = [0.0, 1.4, 4.7, 5.9, 9.2, 10.4, 13.7, 14.9, 18.2, we_e.L]
    for idx in range(len(segs) - 1):
        a, b = segs[idx], segs[idx + 1]
        if idx % 2 == 0:
            we_e.b("BL_CedarSiding", a, b, N_CURB_TOP, E_SOFFIT_Y, -0.24, 0.06, CEDAR_RICH, top=False)
        else:
            curtain_wall(we_e, a, b, N_CURB_TOP, E_GLASS_TOP, bays=2, transoms=[B + 2.88, B + 4.85])

    # South wall of East Reading Gallery (Z = -501.85, X = -24.12 .. -18.54, L = 5.58 m)
    we_s = Wall((EX_W, EZ_S), (EX_E, EZ_S))
    we_s.b("BL_Concrete", 0.0, we_s.L, FOUND_LO, N_CURB_TOP, -0.24, 0.05, CONC_CURB)
    we_s.b("BL_CedarSiding", 0.0, 1.05, N_CURB_TOP, E_SOFFIT_Y, -0.24, 0.06, CEDAR_RICH, top=False)
    curtain_wall(we_s, 1.05, we_s.L - 1.05, N_CURB_TOP, E_GLASS_TOP, bays=2, transoms=[B + 2.88, B + 4.85])
    we_s.b("BL_CedarSiding", we_s.L - 1.05, we_s.L, N_CURB_TOP, E_SOFFIT_Y, -0.24, 0.06, CEDAR_RICH, top=False)

    # Cantilevered timber roof overhang & dark-bronze fascia over East Reading Gallery
    erx0, erx1 = EX_W - 0.10, EX_E + 0.92
    erz0, erz1 = EZ_N - 0.10, EZ_S + 0.88
    box("BL_Metal", (0.5 * (erx0 + erx1), 0.5 * (E_SOFFIT_Y + E_FASCIA_TOP), 0.5 * (erz0 + erz1)),
        (erx1 - erx0, E_FASCIA_TOP - E_SOFFIT_Y, erz1 - erz0), BRONZE_DARK, skip="b")
    quad("BL_MassTimber", [(erx0, E_SOFFIT_Y, erz0), (erx1, E_SOFFIT_Y, erz0), (erx1, E_SOFFIT_Y, erz1), (erx0, E_SOFFIT_Y, erz1)], FIR_GOLD)
    # Warm soffit downlights & exposed timber outrigger slats along east garden overhang
    for zl in np.linspace(EZ_S - 1.4, EZ_N + 1.4, 12):
        box("BL_MassTimber", (EX_E + 0.46, E_SOFFIT_Y - 0.06, zl), (0.86, 0.10, 0.10), FIR_WARM, skip="w")
    for zl in np.linspace(EZ_S - 2.2, EZ_N + 2.2, 5):
        box("BL_Metal", (EX_E + 0.43, E_SOFFIT_Y - 0.014, zl), (0.34, 0.028, 0.34), BRONZE_DARK, skip="t")
        quad("BL_Emissive", [
            (EX_E + 0.29, E_SOFFIT_Y - 0.030, zl - 0.13), (EX_E + 0.57, E_SOFFIT_Y - 0.030, zl - 0.13),
            (EX_E + 0.57, E_SOFFIT_Y - 0.030, zl + 0.13), (EX_E + 0.29, E_SOFFIT_Y - 0.030, zl + 0.13),
        ], WHITE, EM_SOFFIT)


# =============================================================================
# 8. VISIBLE WARM 3D LIBRARY INTERIOR
# =============================================================================
def bookshelf_unit(cx, cz, length, height, depth=0.62, yaw=0.0, double_sided=True, base_y=None):
    """Floor-to-ceiling or mid-height Douglas-fir book stack with 3D shelf boards & colorful book rows."""
    by = FLOOR_Y if base_y is None else base_y
    R = np.array(Matrix.Rotation(yaw, 3, "Y"))
    q = lambda x, y, z: V(cx, by, cz) + R @ V(x, y, z)
    hl, hd = length * 0.5, depth * 0.5
    # End panels, intermediate vertical bay dividers, top cornice cap & toe-kick plinth
    n_bays = max(1, round(length / 1.35))
    for i in range(n_bays + 1):
        ux = -hl + 0.04 + (length - 0.08) * i / n_bays
        box("BL_MassTimber", q(ux, height * 0.5, 0.0), (0.06, height, depth), FIR_WARM, yaw, skip="b")
    box("BL_MassTimber", q(0.0, height - 0.04, 0.0), (length, 0.08, depth + 0.06), FIR_GOLD, yaw)
    box("BL_Metal", q(0.0, 0.06, 0.0), (length - 0.08, 0.12, depth - 0.06), BRONZE_DARK, yaw, skip="tb")
    # Real 3D proud wooden shelf boards giving crisp interior parallax depth
    n_shelves = max(2, int(height / 0.42))
    for s_i in range(1, n_shelves):
        sy = 0.12 + (height - 0.20) * s_i / n_shelves
        box("BL_MassTimber", q(0.0, sy, 0.0), (length - 0.10, 0.035, depth + 0.015), FIR_GOLD, yaw, skip="we")
    # Continuous richly textured 3D book-row blocks on front (and back if double-sided)
    u_span = min(0.98, 0.35 + length * 0.18)
    u0 = RNG.uniform(0.01, 0.99 - u_span)
    v_span = min(0.48, 0.18 + height * 0.11)
    uv_b = (u0, 0.51, u0 + u_span, 0.51 + v_span)
    sides = (1, -1) if double_sided else (1,)
    for s in sides:
        zf = s * (hd - 0.045)
        pts = [q(-hl + 0.08, 0.12, zf), q(hl - 0.08, 0.12, zf), q(hl - 0.08, height - 0.08, zf), q(-hl + 0.08, height - 0.08, zf)]
        if s < 0:
            pts = [pts[1], pts[0], pts[3], pts[2]]
        quad("BL_InteriorAtlas", pts, WHITE, uv_b)


def reading_table_set(cx, cz, length=2.8, width=1.05, yaw=0.0, chairs_per_side=2, base_y=None):
    """Live-edge Douglas-fir reading table, glowing brass linear table lamp, open books & sculpted study chairs."""
    by = FLOOR_Y if base_y is None else base_y
    R = np.array(Matrix.Rotation(yaw, 3, "Y"))
    q = lambda x, y, z: V(cx, by, cz) + R @ V(x, y, z)
    # Table top + steel trestle legs
    box("BL_MassTimber", q(0.0, 0.75, 0.0), (length, 0.065, width), FIR_GOLD, yaw)
    for sx in (-length * 0.38, length * 0.38):
        for sz in (-width * 0.38, width * 0.38):
            box("BL_Metal", q(sx, 0.36, sz), (0.06, 0.72, 0.06), BRONZE_DARK, yaw, skip="tb")
        box("BL_Metal", q(sx, 0.18, 0.0), (0.05, 0.05, width * 0.76), BRONZE_DARK, yaw, skip="we")
    # Warm glowing brass architectural table task lamp along centerline
    cyl("BL_Metal", q(-0.55, 0.78, 0.0), q(-0.55, 1.18, 0.0), 0.018, 0.018, 6, OCHRE_ACCENT)
    cyl("BL_Metal", q(0.55, 0.78, 0.0), q(0.55, 1.18, 0.0), 0.018, 0.018, 6, OCHRE_ACCENT)
    box("BL_Metal", q(0.0, 1.20, 0.0), (1.30, 0.06, 0.14), OCHRE_ACCENT, yaw, skip="b")
    quad("BL_Emissive", [q(-0.62, 1.168, -0.05), q(0.62, 1.168, -0.05), q(0.62, 1.168, 0.05), q(-0.62, 1.168, 0.05)], WHITE, EM_AMBER)
    # Open study books & colorful hardcovers resting on table
    for bx, bz, bc in ((-0.75, 0.28, TERRACOTTA), (0.68, -0.26, NAVY_ACCENT)):
        box("BL_MassTimber", q(bx, 0.80, bz), (0.34, 0.035, 0.24), bc, yaw + 0.18, skip="b")
        box("BL_Concrete", q(bx, 0.822, bz), (0.30, 0.016, 0.21), WHITE, yaw + 0.18, skip="b")

    # Sculpted wood & upholstered study chairs with armrests
    chair_cols = [TEAL_ACCENT, OCHRE_ACCENT, TERRACOTTA, SAGE_GREEN]
    for side in (-1, 1):
        for i in range(chairs_per_side):
            ox = (i - (chairs_per_side - 1) * 0.5) * (length * 0.52)
            oz = side * (width * 0.5 + 0.30)
            cc = chair_cols[(i + (0 if side > 0 else 2)) % len(chair_cols)]
            box("BL_MassTimber", q(ox, 0.46, oz), (0.44, 0.06, 0.44), cc, yaw)
            box("BL_MassTimber", q(ox, 0.72, oz + side * 0.20), (0.44, 0.34, 0.05), FIR_WARM, yaw)
            for arm_x in (-0.21, 0.21):
                box("BL_MassTimber", q(ox + arm_x, 0.62, oz), (0.04, 0.04, 0.38), FIR_WARM, yaw)
            for lx in (-0.18, 0.18):
                for lz in (-0.18, 0.18):
                    box("BL_Metal", q(ox + lx, 0.22, oz + lz), (0.032, 0.44, 0.032), BRONZE_DARK, yaw, skip="tb")


def build_interior():
    global OBJ
    OBJ = "BL_Interior"

    # ------------------------------------------------------------------ Interior Finished Floor & Mezzanine
    # Ground-floor warm polished concrete / terrazzo across entire real-world footprint
    poly_flat("BL_Concrete", FOOTPRINT_POLY, FLOOR_Y, srgb(218, 210, 196))

    # Upper Mezzanine reading gallery in East half of North Pavilion (X = -26.4 .. -17.0, Z = -531.3 .. -522.3)
    mx0, mx1, mz0, mz1 = -26.4, -17.0, -531.3, -522.3
    box("BL_MassTimber", (0.5 * (mx0 + mx1), MEZZ_Y - 0.14, 0.5 * (mz0 + mz1)), (mx1 - mx0, 0.28, mz1 - mz0), FIR_WARM)
    # Frameless glass & Douglas-fir handrail mezzanine balustrade facing West Chavez curtain wall!
    quad("BL_GlassClear", [(mx0, MEZZ_Y, mz0 + 0.3), (mx0, MEZZ_Y, mz1 - 0.3), (mx0, MEZZ_Y + 1.06, mz1 - 0.3), (mx0, MEZZ_Y + 1.06, mz0 + 0.3)], GLASS_RAIL)
    box("BL_MassTimber", (mx0, MEZZ_Y + 1.08, 0.5 * (mz0 + mz1)), (0.09, 0.07, mz1 - mz0 - 0.4), FIR_GOLD)
    for zs in np.linspace(mz0 + 0.5, mz1 - 0.5, 5):
        box("BL_Metal", (mx0, MEZZ_Y + 0.52, zs), (0.04, 1.04, 0.04), BRONZE_DARK, skip="tb")

    # Open architectural Douglas-fir & dark-bronze stair rising up to the mezzanine (along Z = -523.4)
    sx0, sx1 = -30.8, -26.4
    sz_c = -523.4
    n_steps = 14
    for i in range(n_steps):
        t = (i + 0.5) / n_steps
        tx = sx0 + (sx1 - sx0) * t
        ty = FLOOR_Y + (MEZZ_Y - FLOOR_Y) * ((i + 1) / n_steps)
        box("BL_MassTimber", (tx, ty - 0.04, sz_c), ((sx1 - sx0) / n_steps + 0.04, 0.07, 1.38), FIR_GOLD, skip="b")
    # Twin diagonal steel stringers, vertical balusters & warm timber stair handrail
    for zs in (sz_c - 0.68, sz_c + 0.68):
        cyl("BL_Metal", (sx0, FLOOR_Y + 0.06, zs), (sx1, MEZZ_Y - 0.06, zs), 0.06, 0.06, 6, BRONZE_DARK)
        cyl("BL_MassTimber", (sx0, FLOOR_Y + 0.96, zs), (sx1, MEZZ_Y + 0.96, zs), 0.034, 0.034, 6, FIR_GOLD)
        for bi in range(6):
            frac = bi / 5.0
            bx = sx0 + (sx1 - sx0) * frac
            by = FLOOR_Y + (MEZZ_Y - FLOOR_Y) * frac
            cyl("BL_Metal", (bx, by, zs), (bx, by + 0.96, zs), 0.016, 0.016, 4, BRONZE_DARK, cap=False)

    # ------------------------------------------------------------------ Floor-to-Ceiling & Freestanding Book Stacks
    # 4 freestanding double-sided Douglas-fir book stack ranges in East Gallery & Historic Hall
    for bz in (-516.8, -513.4, -510.0, -506.6):
        bookshelf_unit(-22.2, bz, length=4.2, height=2.25, depth=0.62, yaw=0.0, double_sided=True)
    # 2 freestanding ranges in South Historic reading room (clearly visible through arched Chavez & Taylor windows!)
    bookshelf_unit(-28.8, -505.4, length=3.8, height=2.10, depth=0.62, yaw=0.0, double_sided=True)
    bookshelf_unit(-28.8, -513.8, length=3.6, height=2.10, depth=0.62, yaw=0.0, double_sided=True)
    # Floor-to-ceiling perimeter wooden bookcases along solid walls & mezzanine
    bookshelf_unit(-20.4, -528.0, length=4.8, height=3.80, depth=0.45, yaw=math.pi * 0.5, double_sided=False)
    # Upper Mezzanine book stacks & study tables visible high through the 2-story Chavez & North curtain walls!
    for mz in (-529.4, -525.8):
        bookshelf_unit(-21.8, mz, length=3.8, height=2.25, depth=0.58, yaw=0.0, double_sided=True, base_y=MEZZ_Y)
    reading_table_set(-24.8, -527.6, length=2.8, width=0.95, yaw=math.pi * 0.5, chairs_per_side=2, base_y=MEZZ_Y)

    # ------------------------------------------------------------------ Glowing Reading Tables & Chavez Window Seats
    # Prominent reading tables right behind the big Chavez double-height curtain wall (North Pavilion)
    reading_table_set(-33.4, -525.2, length=2.8, width=1.05, yaw=math.pi * 0.5, chairs_per_side=2)
    reading_table_set(-29.2, -526.2, length=2.8, width=1.05, yaw=0.0, chairs_per_side=2)
    # Reading tables in Historic 1924 Reading Hall & East Reading Gallery
    reading_table_set(-31.6, -503.4, length=2.6, width=1.00, yaw=0.0, chairs_per_side=2)
    reading_table_set(-31.6, -516.2, length=2.6, width=1.00, yaw=0.0, chairs_per_side=2)
    reading_table_set(-20.4, -504.4, length=2.4, width=0.95, yaw=math.pi * 0.5, chairs_per_side=2)

    # Built-in Douglas-fir Chavez window seat benches with colorful cushions
    for wz in (-524.2, -527.8):
        box("BL_MassTimber", (-35.12, FLOOR_Y + 0.24, wz), (0.68, 0.48, 2.40), FIR_WARM, skip="b")
        box("BL_MassTimber", (-35.12, FLOOR_Y + 0.52, wz), (0.64, 0.09, 2.34), TEAL_ACCENT if wz > -526 else OCHRE_ACCENT, skip="b")

    # ------------------------------------------------------------------ Central Circulation / Reference Desk
    # Right inside the glazed Entry Link (X = -28.4, Z = -520.4), immediately visible from Chavez plaza!
    dx, dz = -28.4, -520.4
    box("BL_CedarSiding", (dx, FLOOR_Y + 0.48, dz), (1.10, 0.96, 3.40), CEDAR_RICH, skip="b")
    box("BL_Concrete", (dx - 0.06, FLOOR_Y + 0.99, dz), (1.28, 0.07, 3.56), LIMESTONE_CREAM)
    # Warm under-counter LED toe-kick glow
    quad("BL_Emissive", [(dx - 0.56, FLOOR_Y + 0.04, dz - 1.60), (dx - 0.56, FLOOR_Y + 0.04, dz + 1.60),
                         (dx - 0.56, FLOOR_Y + 0.14, dz + 1.60), (dx - 0.56, FLOOR_Y + 0.14, dz - 1.60)], WHITE, EM_WARM)
    # Two sleek circulation computer monitors
    for mz in (dz - 0.85, dz + 0.85):
        box("BL_Metal", (dx - 0.10, FLOOR_Y + 1.24, mz), (0.05, 0.34, 0.52), BRONZE_DARK)
        quad("BL_Emissive", [(dx - 0.06, FLOOR_Y + 1.10, mz - 0.23), (dx - 0.06, FLOOR_Y + 1.10, mz + 0.23),
                             (dx - 0.06, FLOOR_Y + 1.38, mz + 0.23), (dx - 0.06, FLOOR_Y + 1.38, mz - 0.23)], WHITE, EM_SOFT)

    # ------------------------------------------------------------------ Children's Learning Area Alcove (NW Pavilion)
    kx, kz = -31.8, -529.2
    # Colorful woven circular reading rug
    quad("BL_InteriorAtlas", [(kx - 2.1, FLOOR_Y + 0.015, kz + 1.7), (kx + 2.1, FLOOR_Y + 0.015, kz + 1.7),
                              (kx + 2.1, FLOOR_Y + 0.015, kz - 1.7), (kx - 2.1, FLOOR_Y + 0.015, kz - 1.7)], WHITE, UV_RUG)
    # Low kid-height curved wooden picture-book browser bins
    for bx, bz, yaw in ((-33.6, -530.4, 0.25), (-30.0, -530.5, -0.20)):
        bookshelf_unit(bx, bz, length=1.85, height=0.86, depth=0.58, yaw=yaw, double_sided=True)
    # Round children's activity table + 5 colorful learning stools
    cyl("BL_MassTimber", (kx, FLOOR_Y + 0.52, kz), (kx, FLOOR_Y + 0.57, kz), 0.72, 0.72, 10, FIR_GOLD)
    cyl("BL_Metal", (kx, FLOOR_Y, kz), (kx, FLOOR_Y + 0.52, kz), 0.08, 0.08, 6, BRONZE_DARK, cap=False)
    stool_cols = [TEAL_ACCENT, OCHRE_ACCENT, TERRACOTTA, SAGE_GREEN, NAVY_ACCENT]
    for i, sc in enumerate(stool_cols):
        ang = i * (2.0 * math.pi / 5.0)
        sx, sz = kx + math.cos(ang) * 0.96, kz + math.sin(ang) * 0.96
        cyl("BL_MassTimber", (sx, FLOOR_Y, sz), (sx, FLOOR_Y + 0.34, sz), 0.17, 0.18, 7, sc)

    # ------------------------------------------------------------------ Warm Suspended Linear Architectural Pendants
    # 9 sleek dark-bronze & warm LED linear pendants suspended from the vaulted Douglas-fir beams!
    pendant_coords = [
        (-33.4, -529.2, B + 6.40, 2.8, True), (-33.4, -525.2, B + 6.40, 2.8, True),
        (-29.2, -529.2, B + 6.70, 2.8, False), (-29.2, -525.6, B + 6.70, 2.8, False),
        (-24.2, -529.2, MEZZ_Y + 2.85, 2.6, False), (-24.2, -525.4, MEZZ_Y + 2.85, 2.6, False),
        (-20.6, -516.0, B + 5.20, 2.6, True), (-20.6, -509.5, B + 5.20, 2.6, True),
        (-28.4, -520.4, B + 4.35, 2.4, True),
    ]
    for px, pz, py, plen, along_z in pendant_coords:
        sx, sz = (0.14, plen) if along_z else (plen, 0.14)
        box("BL_Metal", (px, py + 0.04, pz), (sx, 0.07, sz), BRONZE_DARK, skip="b")
        quad("BL_Emissive", [
            (px - sx * 0.48, py, pz - sz * 0.48), (px + sx * 0.48, py, pz - sz * 0.48),
            (px + sx * 0.48, py, pz + sz * 0.48), (px - sx * 0.48, py, pz + sz * 0.48),
        ], WHITE, EM_WARM)
        # Fine vertical suspension cables up to timber vault
        for off in (-plen * 0.36, plen * 0.36):
            hx, hz = (px, pz + off) if along_z else (px + off, pz)
            cyl("BL_Metal", (hx, py + 0.07, hz), (hx, py + 1.35, hz), 0.012, 0.012, 4, BRONZE_DARK, cap=False)

    # 4 Warm heritage opal-globe brass chandeliers hanging in the 1924 Brick Reading Hall
    for gx, gz in ((-31.4, -516.2), (-31.4, -503.4), (-27.8, -509.8), (-27.8, -515.4)):
        gy = B + 4.05
        cyl("BL_Metal", (gx, gy + 0.22, gz), (gx, H_FRIEZE_BOT + 0.24, gz), 0.018, 0.018, 5, OCHRE_ACCENT, cap=False)
        cyl("BL_Metal", (gx, gy + 0.19, gz), (gx, gy + 0.26, gz), 0.09, 0.05, 8, OCHRE_ACCENT)
        # Sculpted 3-tier glowing opal globe
        cyl("BL_Emissive", (gx, gy - 0.18, gz), (gx, gy - 0.08, gz), 0.06, 0.17, 8, WHITE, cap=False, cap_a=True)
        cyl("BL_Emissive", (gx, gy - 0.08, gz), (gx, gy + 0.08, gz), 0.17, 0.17, 8, WHITE, cap=False)
        cyl("BL_Emissive", (gx, gy + 0.08, gz), (gx, gy + 0.18, gz), 0.17, 0.06, 8, WHITE, cap=True)


# =============================================================================
# 9. CIVIC ENTRY PLAZA, ADA RAMP & PORTLAND STREET FURNITURE
# =============================================================================
def foliage_cluster(cx, cz, base_y, sprite_uv, width=0.95, height=0.82, planes=2):
    """Multi-plane crossed alpha-cutout PNW botanical shrub / Sword Fern."""
    for i in range(planes):
        ang = RNG.uniform(0.0, math.pi) + i * (math.pi / planes)
        dx, dz = math.cos(ang) * width * 0.5, math.sin(ang) * width * 0.5
        quad("BL_FoliageCutout", [
            (cx - dx, base_y, cz - dz), (cx + dx, base_y, cz + dz),
            (cx + dx, base_y + height, cz + dz), (cx - dx, base_y + height, cz - dz),
        ], WHITE, sprite_uv)


def civic_bench(cx, cz, yaw=0.0):
    """Sculpted architectural concrete monolith & warm western red cedar civic bench."""
    y = dem(cx, cz) + WALK
    R = np.array(Matrix.Rotation(yaw, 3, "Y"))
    q = lambda a, b, c: V(cx, y, cz) + R @ V(a, b, c)
    # Two board-formed concrete end monoliths
    for sx in (-0.72, 0.72):
        box("BL_Concrete", q(sx, 0.22, 0.0), (0.28, 0.44, 0.54), CONC_CURB, yaw, skip="b")
    # 5 warm horizontal cedar seat slats
    for sz in np.linspace(-0.22, 0.22, 5):
        box("BL_CedarSiding", q(0.0, 0.465, sz), (1.92, 0.055, 0.08), CEDAR_RICH, yaw)
    # 3 brushed steel armrest dividers
    for sx in (-0.88, 0.0, 0.88):
        box("BL_Metal", q(sx, 0.58, 0.0), (0.04, 0.20, 0.50), STEEL_BRUSHED, yaw)


def portland_bike_rack(cx, cz, yaw=0.0):
    """Classic Portland inverted-U brushed galvanized steel staple bike rack."""
    y = dem(cx, cz) + WALK
    R = np.array(Matrix.Rotation(yaw, 3, "Y"))
    q = lambda a, b, c: V(cx, y, cz) + R @ V(a, b, c)
    r_arch = 0.28
    h_post = 0.56
    # Two vertical posts + base mounting flanges
    for sx in (-r_arch, r_arch):
        cyl("BL_Metal", q(sx, -0.02, 0.0), q(sx, h_post, 0.0), 0.026, 0.026, 6, GALV_STEEL, cap=False)
        box("BL_Metal", q(sx, 0.015, 0.0), (0.12, 0.03, 0.12), GALV_STEEL, yaw, skip="b")
    # Smooth 5-segment rounded top inverted-U arch
    pts = [q(r_arch * math.cos(math.pi * (1.0 - i / 5.0)), h_post + r_arch * math.sin(math.pi * (1.0 - i / 5.0)), 0.0) for i in range(6)]
    for p0, p1 in zip(pts, pts[1:]):
        cyl("BL_Metal", p0, p1, 0.026, 0.026, 6, GALV_STEEL, cap=False)


def book_drop_bin(cx, cz, yaw=0.0):
    """Brushed stainless steel Multnomah County Library outdoor book return bin."""
    y = dem(cx, cz) + WALK
    R = np.array(Matrix.Rotation(yaw, 3, "Y"))
    q = lambda a, b, c: V(cx, y, cz) + R @ V(a, b, c)
    # Concrete base pad
    box("BL_Concrete", q(0.0, 0.04, 0.0), (1.05, 0.08, 1.05), CONC_CURB, yaw, skip="b")
    # Stainless steel cabinet body
    box("BL_Metal", q(0.0, 0.62, 0.0), (0.82, 1.08, 0.82), STEEL_BRUSHED, yaw, skip="b")
    # Sloped weather hood & recessed book chute slot on -X (Chavez) front face
    box("BL_Metal", q(-0.08, 1.24, 0.0), (0.98, 0.16, 0.86), STEEL_BRUSHED, yaw)
    box("BL_Metal", q(-0.44, 1.06, 0.0), (0.14, 0.14, 0.62), BRONZE_DARK, yaw)
    # Crisp Multnomah County Library "BOOK RETURN" badge on front & side faces
    quad("BL_InteriorAtlas", [q(-0.422, 0.42, -0.34), q(-0.422, 0.42, 0.34),
                              q(-0.422, 0.84, 0.34), q(-0.422, 0.84, -0.34)], WHITE, UV_BOOKDROP)
    quad("BL_InteriorAtlas", [q(-0.34, 0.42, 0.422), q(0.34, 0.42, 0.422),
                              q(0.34, 0.84, 0.422), q(-0.34, 0.84, 0.422)], WHITE, UV_BOOKDROP)


def civic_monument_sign(cx, cz, yaw=0.0):
    """Crisp architectural civic monument sign: BELMONT LIBRARY — 1038 SE CESAR E CHAVEZ BLVD."""
    y = dem(cx, cz) + WALK
    R = np.array(Matrix.Rotation(yaw, 3, "Y"))
    q = lambda a, b, c: V(cx, y, cz) + R @ V(a, b, c)
    # Board-formed concrete base plinth
    box("BL_Concrete", q(0.0, 0.24, 0.0), (2.72, 0.48, 0.48), CONC_CURB, yaw, skip="b")
    # Dark-bronze & cedar sign cabinet frame
    box("BL_Metal", q(0.0, 1.08, 0.0), (2.60, 1.24, 0.34), BRONZE_DARK, yaw, skip="b")
    box("BL_CedarSiding", q(-1.38, 0.90, 0.0), (0.18, 1.56, 0.40), CEDAR_RICH, yaw, skip="b")
    box("BL_CedarSiding", q(1.38, 0.90, 0.0), (0.18, 1.56, 0.40), CEDAR_RICH, yaw, skip="b")
    # Double-sided backlit crisp civic sign faces (visible from North & South along SE Chavez!)
    for s in (1, -1):
        pts = [q(-1.22 * s, 0.54, 0.178 * s), q(1.22 * s, 0.54, 0.178 * s),
               q(1.22 * s, 1.62, 0.178 * s), q(-1.22 * s, 1.62, 0.178 * s)]
        quad("BL_InteriorAtlas", pts, WHITE, UV_MONUMENT)


def bollard_light(cx, cz):
    """Architectural dark-bronze pedestrian bollard light with glowing warm lens ring."""
    y = dem(cx, cz) + WALK
    cyl("BL_Metal", (cx, y - 0.05, cz), (cx, y + 0.72, cz), 0.09, 0.09, 8, BRONZE_DARK, cap=False)
    cyl("BL_Emissive", (cx, y + 0.72, cz), (cx, y + 0.86, cz), 0.086, 0.086, 8, WHITE, cap=False)
    cyl("BL_Metal", (cx, y + 0.86, cz), (cx, y + 0.96, cz), 0.094, 0.090, 8, BRONZE_DARK)


def build_civic_plaza():
    global OBJ
    OBJ = "BL_CivicPlaza"

    # ------------------------------------------------------------------ Draped Concrete Entry Plaza & Walkways
    # Main Chavez frontage plaza & sidewalk apron (X = -39.0 .. -34.2, Z = -533.0 .. -499.4)
    drape("BL_Concrete", -39.0, -34.2, -533.0, -499.4, WALK, step=3.6, col=CONC_PLAZA)
    skirt("BL_Concrete", [(-39.0, -533.0), (-39.0, -499.4), (-34.2, -499.4)], WALK, down=0.45, col=CONC_CURB)
    skirt("BL_Concrete", [(-34.2, -533.0), (-39.0, -533.0)], WALK, down=0.45, col=CONC_CURB)

    # Recessed Civic Entry Court connecting Chavez plaza into the glazed vestibule (X = -35.8 .. -32.7, Z = -521.9 .. -519.1)
    # Level terrace slab matching FLOOR_Y - 0.01 right outside the automatic doors!
    quad("BL_Concrete", [(-35.65, FLOOR_Y - 0.01, -519.10), (-32.70, FLOOR_Y - 0.01, -519.10),
                         (-32.70, FLOOR_Y - 0.01, -521.92), (-35.65, FLOOR_Y - 0.01, -521.92)], CONC_PLAZA)
    # Vertical apron under entry terrace
    quad("BL_Concrete", [(-35.65, B - 0.4, -521.92), (-35.65, B - 0.4, -519.10),
                         (-35.65, FLOOR_Y - 0.01, -519.10), (-35.65, FLOOR_Y - 0.01, -521.92)], CONC_CURB)
    # South riser of the terrace, between the ramp cheek and the 1924 north wall
    quad("BL_Concrete", [(-35.65, B - 0.4, -519.10), (HX_W, B - 0.4, -519.10),
                         (HX_W, TERRACE_Y, -519.10), (-35.65, TERRACE_Y, -519.10)], CONC_CURB)

    # South Taylor perimeter apron & East rear garden walkway
    drape("BL_Concrete", -34.5, -15.8, -500.5, -499.1, WALK, step=3.5, col=CONC_PLAZA)
    skirt("BL_Concrete", [(-34.5, -499.1), (-15.8, -499.1)], WALK, down=0.40, col=CONC_CURB)
    drape("BL_Concrete", -18.5, -15.8, -522.0, -500.5, WALK, step=3.5, col=CONC_PLAZA)
    skirt("BL_Concrete", [(-15.8, -499.1), (-15.8, -522.0)], WALK, down=0.40, col=CONC_CURB)

    # ------------------------------------------------------------------ Accessible ADA Entry Ramp & Brushed Steel Handrails
    # Runs smoothly north along X = -36.95 .. -35.55 from Z = -514.2 (plaza grade) up to Z = -519.5 (entry court FLOOR_Y)!
    rx0, rx1 = RAMP_X
    rz_bot, rz_top = RAMP_Z_BOT, RAMP_Z_TOP
    y_bot, y_top = RAMP_Y_BOT, TERRACE_Y
    # Sloped concrete ramp surface & solid cheek walls
    quad("BL_Concrete", [(rx0, y_bot, rz_bot), (rx1, y_bot, rz_bot), (rx1, y_top, rz_top), (rx0, y_top, rz_top)], CONC_STEP)
    quad("BL_Concrete", [(rx0, y_bot - 0.45, rz_top), (rx0, y_bot - 0.45, rz_bot), (rx0, y_bot, rz_bot), (rx0, y_top, rz_top)], CONC_CURB)
    quad("BL_Concrete", [(rx1, y_bot - 0.45, rz_bot), (rx1, y_bot - 0.45, rz_top), (rx1, y_top, rz_top), (rx1, y_bot, rz_bot)], CONC_CURB)
    # Upper ADA ramp landing connecting cleanly east into entry court
    quad("BL_Concrete", [(rx0, y_top, rz_top), (rx1, y_top, rz_top), (rx1, y_top, -521.65), (rx0, y_top, -521.65)], CONC_STEP)
    quad("BL_Concrete", [(rx0, y_bot - 0.45, -521.65), (rx0, y_bot - 0.45, rz_top), (rx0, y_top, rz_top), (rx0, y_top, -521.65)], CONC_CURB)
    quad("BL_Concrete", [(rx1, y_bot - 0.45, -521.65), (rx0, y_bot - 0.45, -521.65), (rx0, y_top, -521.65), (rx1, y_top, -521.65)], CONC_CURB)
    # Tactile safety-yellow detectable warning strip at bottom & top of ADA ramp
    quad("BL_Concrete", [(rx0 + 0.06, y_bot + 0.012, rz_bot + 0.05), (rx1 - 0.06, y_bot + 0.012, rz_bot + 0.05),
                         (rx1 - 0.06, y_bot + 0.016, rz_bot - 0.55), (rx0 + 0.06, y_bot + 0.016, rz_bot - 0.55)], ADA_YELLOW)
    # Double-height brushed stainless steel tubular ADA handrails (0.90 m & 0.46 m) on both sides
    for hx in (rx0 + 0.09, rx1 - 0.09):
        for rh in (0.46, 0.90):
            cyl("BL_Metal", (hx, y_bot + rh, rz_bot), (hx, y_top + rh, rz_top), 0.024, 0.024, 6, STEEL_BRUSHED)
            # Horizontal top return on outer West edge
            if hx < -36.2:
                cyl("BL_Metal", (hx, y_top + rh, rz_top), (hx, y_top + rh, -521.55), 0.024, 0.024, 6, STEEL_BRUSHED)
        for frac in (0.0, 0.33, 0.67, 1.0):
            pz = rz_bot + (rz_top - rz_bot) * frac
            py = y_bot + (y_top - y_bot) * frac
            cyl("BL_Metal", (hx, py - 0.02, pz), (hx, py + 0.90, pz), 0.022, 0.022, 5, STEEL_BRUSHED, cap=False)
        if hx < -36.2:
            cyl("BL_Metal", (hx, y_top - 0.02, -521.55), (hx, y_top + 0.90, -521.55), 0.022, 0.022, 5, STEEL_BRUSHED, cap=False)

    # Broad civic granite/concrete steps up to the 1924 Historic Chavez Portico
    ps_y0 = STEP_Y0
    for st in range(STEP_N):
        sy = ps_y0 + STEP_R * (st + 1)
        sx_w = STEP_X0 + st * STEP_TREAD
        box("BL_Concrete", (0.5 * (sx_w + PX_W), 0.5 * (ps_y0 - 0.10 + sy), 0.5 * (PZ_N + PZ_S)),
            (PX_W - sx_w, sy - (ps_y0 - 0.10), STEP_Z[1] - STEP_Z[0]), CONC_STEP, skip="b")
    # Center brushed steel stair handrail on historic steps
    zc_p = 0.5 * (PZ_N + PZ_S)
    cyl("BL_Metal", (-36.95, ps_y0 + 0.88, zc_p), (PX_W - 0.05, FLOOR_Y + 0.88, zc_p), 0.022, 0.022, 5, STEEL_BRUSHED)
    cyl("BL_Metal", (-36.95, ps_y0, zc_p), (-36.95, ps_y0 + 0.88, zc_p), 0.022, 0.022, 5, STEEL_BRUSHED, cap=False)
    cyl("BL_Metal", (PX_W - 0.08, FLOOR_Y, zc_p), (PX_W - 0.08, FLOOR_Y + 0.88, zc_p), 0.022, 0.022, 5, STEEL_BRUSHED, cap=False)

    # ------------------------------------------------------------------ Civic Street Furniture
    # Brushed stainless outdoor Multnomah County Library Book Drop Bin (prominent near Chavez entry court!)
    book_drop_bin(-37.85, -520.6, yaw=-0.12)

    # Crisp Civic Monument Sign: BELMONT LIBRARY — 1038 SE CESAR E CHAVEZ BLVD
    civic_monument_sign(SIGN[0], SIGN[1], yaw=SIGN[2])

    # 4 Sculpted concrete & western red cedar civic benches + 2 architectural cedar entry planters
    civic_bench(-37.85, -524.2, yaw=math.pi * 0.5)
    civic_bench(-37.85, -527.6, yaw=math.pi * 0.5)
    civic_bench(-37.85, -504.2, yaw=math.pi * 0.5)
    civic_bench(-16.95, -510.2, yaw=math.pi * 0.5)

    for px_p, pz_p in ((-36.2, -522.4), (-37.55, -518.4)):      # second one stands beside the ADA ramp, not on it
        py = dem(px_p, pz_p) + WALK
        box("BL_Concrete", (px_p, py + 0.26, pz_p), (0.92, 0.52, 0.92), CONC_CURB, skip="b")
        box("BL_CedarSiding", (px_p, py + 0.28, pz_p), (0.96, 0.38, 0.96), CEDAR_RICH, skip="tb")
        quad("BL_BarkDust", [(px_p - 0.42, py + 0.50, pz_p + 0.42), (px_p + 0.42, py + 0.50, pz_p + 0.42),
                             (px_p + 0.42, py + 0.50, pz_p - 0.42), (px_p - 0.42, py + 0.50, pz_p - 0.42)], WHITE)
        foliage_cluster(px_p, pz_p, py + 0.48, FOL_FERN, width=0.86, height=0.72, planes=3)

    # Portland twin dark-bronze civic trash & recycling receptacles beside Chavez benches
    for tx, tz in ((-37.85, -522.8), (-37.85, -502.6)):
        ty = dem(tx, tz) + WALK
        cyl("BL_Metal", (tx, ty, tz), (tx, ty + 0.88, tz), 0.24, 0.26, 10, BRONZE_DARK)
        cyl("BL_Metal", (tx, ty + 0.90, tz), (tx, ty + 1.02, tz), 0.27, 0.21, 10, STEEL_BRUSHED)

    # 5 Portland inverted-U galvanized bike racks along North Chavez plaza
    for i, bz in enumerate(np.linspace(-529.6, -532.4, 5)):
        portland_bike_rack(-37.75, bz, yaw=0.0)

    # 4 Architectural dark-bronze pedestrian bollard lights along plaza edge
    for bx, bz in ((-38.55, -522.2), (-38.55, -516.8), (-38.55, -507.2), (-16.35, -516.5)):
        bollard_light(bx, bz)

    # ------------------------------------------------------------------ Low PNW Fern & Rhododendron Landscaped Beds
    for x0, x1, z0, z1 in BEDS:
        drape("BL_BarkDust", x0 + 0.12, x1 - 0.12, z0 + 0.12, z1 - 0.12, KERB - 0.02, step=3.2)
        for a, b, c, d in (
            (x0, x1, z0, z0 + 0.13), (x0, x1, z1 - 0.13, z1),
            (x0, x0 + 0.13, z0, z1), (x1 - 0.13, x1, z0, z1),
        ):
            drape("BL_Concrete", a, b, c, d, KERB, step=4.0, col=CONC_CURB)
        skirt("BL_Concrete", [(x0, z0), (x0, z1), (x1, z1), (x1, z0), (x0, z0)], KERB, down=0.30, col=CONC_CURB)

    # Lush PNW Sword Ferns, blooming Rhododendrons, Oregon Grape & Ornamental Sedges
    plant_specs = [
        # SW Chavez bed
        (-35.4, -506.4, FOL_RHODIE, 1.12, 0.96), (-35.4, -505.2, FOL_FERN, 1.00, 0.78),
        (-35.4, -503.9, FOL_OREGON, 0.98, 0.82), (-35.4, -502.6, FOL_SEDGE, 0.92, 0.68),
        (-35.4, -501.4, FOL_FERN, 1.05, 0.82),
        # Middle Chavez bed
        (-34.8, -517.8, FOL_FERN, 0.88, 0.72), (-34.8, -516.6, FOL_SEDGE, 0.82, 0.66),
        (-34.8, -515.4, FOL_OREGON, 0.88, 0.74), (-34.8, -514.2, FOL_FERN, 0.92, 0.74),
        (-34.8, -513.1, FOL_RHODIE, 0.98, 0.88),
        # North Salmon bed
        (-34.2, -532.7, FOL_RHODIE, 1.15, 0.98), (-32.4, -532.7, FOL_FERN, 1.05, 0.80),
        (-30.6, -532.7, FOL_SEDGE, 0.95, 0.72), (-28.8, -532.7, FOL_OREGON, 1.00, 0.84),
        (-27.0, -532.7, FOL_FERN, 1.05, 0.82), (-25.2, -532.7, FOL_RHODIE, 1.12, 0.96),
        (-23.2, -532.7, FOL_FERN, 1.00, 0.78),
        # South Taylor bed
        (-32.8, -499.7, FOL_FERN, 0.92, 0.76), (-30.8, -499.7, FOL_RHODIE, 1.05, 0.90),
        (-28.6, -499.7, FOL_FERN, 0.95, 0.76), (-26.4, -499.7, FOL_SEDGE, 0.88, 0.68),
        (-24.2, -499.7, FOL_OREGON, 0.95, 0.82), (-21.4, -499.7, FOL_RHODIE, 1.04, 0.92),
        # East Rear Garden bed
        (-17.6, -518.2, FOL_RHODIE, 1.15, 1.02), (-17.6, -516.2, FOL_FERN, 1.05, 0.84),
        (-17.6, -514.2, FOL_OREGON, 1.00, 0.86), (-17.6, -512.2, FOL_SEDGE, 0.94, 0.72),
        (-17.6, -508.2, FOL_FERN, 1.05, 0.84), (-17.6, -506.2, FOL_RHODIE, 1.15, 1.00),
        (-17.6, -504.4, FOL_OREGON, 0.98, 0.84), (-17.6, -503.0, FOL_SEDGE, 0.95, 0.72),
    ]
    for px, pz, uv_spr, pw, ph in plant_specs:
        foliage_cluster(px, pz, dem(px, pz) + KERB - 0.04, uv_spr, width=pw, height=ph, planes=3)


# =============================================================================
# 10. JOLT LAYER-2 COLLIDERS & FLOOR MARKERS (BelmontLibrary_Markers)
# =============================================================================
def add(kind, c, size, yaw=0.0, basis=None):
    idx = sum(1 for m in MARK if m[0].startswith(kind + "_"))
    mark(f"{kind}_{idx:03d}", c, yaw, size, basis)


def floor_solid(x0, x1, y_top, z0, z1):
    """Level walkable block, buried 0.30 m below the lowest DEM point under it."""
    lo = min(dem(x, z) for x in (x0, x1) for z in (z0, z1)) - 0.30
    add("FLOOR", ((x0 + x1) * 0.5, (lo + y_top) * 0.5, (z0 + z1) * 0.5), (x1 - x0, y_top - lo, z1 - z0))


def draped_floor(x0, x1, z0, z1, lift, tol=0.012, t=0.55, depth=0):
    """FLOOR_ slabs whose tilted tops follow dem + lift within tol (split until they do); undersides 0.3 m below the DEM."""
    xm, zm = (x0 + x1) * 0.5, (z0 + z1) * 0.5
    P = np.array([(x - xm, z - zm, dem(x, z) + lift) for x in np.linspace(x0, x1, 9) for z in np.linspace(z0, z1, 9)])
    A = np.c_[P[:, :2], np.ones(len(P))]
    a, b, c = np.linalg.lstsq(A, P[:, 2], rcond=None)[0]
    if np.abs(A @ (a, b, c) - P[:, 2]).max() > tol and depth < 6:
        halves = ((x0, xm, z0, z1), (xm, x1, z0, z1)) if x1 - x0 >= z1 - z0 else ((x0, x1, z0, zm), (x0, x1, zm, z1))
        for h in halves:
            draped_floor(*h, lift, tol, t, depth + 1)
        return
    ey = V(-a, 1.0, -b)
    ey /= np.linalg.norm(ey)
    ex = V(1.0, a, 0.0)
    ex /= np.linalg.norm(ex)
    ez = np.cross(ex, ey)
    q = [V(sx * (x1 - x0) * 0.5, a * sx * (x1 - x0) * 0.5 + b * sz * (z1 - z0) * 0.5, sz * (z1 - z0) * 0.5) for sx in (-1, 1) for sz in (-1, 1)]
    size = (2.0 * max(abs(k @ ex) for k in q), t, 2.0 * max(abs(k @ ez) for k in q))
    add("FLOOR", V(xm, c, zm) - ey * (t * 0.5), size, basis=np.column_stack([ex, ey, ez]))


def slope_ramp(p_hi, p_lo, width, t=0.25):
    """RAMP_ box whose top face centreline runs exactly from p_hi down to p_lo."""
    p_hi, p_lo = V(*p_hi), V(*p_lo)
    L = float(np.linalg.norm(p_lo - p_hi))
    ex = (p_lo - p_hi) / L
    ey = V(0.0, 1.0, 0.0) - ex * ex[1]
    ey /= np.linalg.norm(ey)
    add("RAMP", (p_hi + p_lo) * 0.5 - ey * (t * 0.5), (L + 0.02, t, width), basis=np.column_stack([ex, ey, np.cross(ex, ey)]))


def build_markers():
    """BOX_* walls with both entrances left open; FLOOR_* / RAMP_* under the whole plaza, steps, ramp and terrace."""
    # Historic 1924 Brick Wing solid perimeter walls & roof mass
    solid_box(HX_W, HX_E, FOUND_LO, H_RIDGE_Y, HZ_N, HZ_S)
    # Chavez portico: two piers, header and the mass behind the doors, so the 0.52 m door reveal can be walked into
    dz0, dz1, dx = PZ_N + PORTICO_DOOR_U, PZ_S - PORTICO_DOOR_U, PX_W + PORTICO_DOOR_D
    solid_box(dx, PX_E, FOUND_LO, H_EAVE_Y, PZ_N, PZ_S)
    solid_box(PX_W, dx, FOUND_LO, H_EAVE_Y, PZ_N, dz0)
    solid_box(PX_W, dx, FOUND_LO, H_EAVE_Y, dz1, PZ_S)
    solid_box(PX_W, dx, H_FRIEZE_BOT - 0.10, H_EAVE_Y, dz0, dz1)

    # North Mass-Timber & Glass Pavilion solid perimeter & roof mass
    solid_box(NX_W, NX_E, FOUND_LO, N_CROWN_Y, NZ_N, NZ_S)

    # East Reading Gallery Wing solid mass
    solid_box(EX_W, EX_E, FOUND_LO, E_FASCIA_TOP, EZ_N, EZ_S)

    # Glazed Civic Entry Link: keep center doorway navigable (Z = -521.25 .. -519.75 open up to door_h),
    # box the flanking mullions, interior back wall, and upper header!
    solid_box(LX_W, LX_W + 0.20, FOUND_LO, L_ROOF_TOP, LZ_N, -521.25)
    solid_box(LX_W, LX_W + 0.20, FOUND_LO, L_ROOF_TOP, -519.75, LZ_S)
    solid_box(LX_W, LX_E, FLOOR_Y + 2.45, L_ROOF_TOP, LZ_N, LZ_S)
    solid_box(LX_W + 3.2, LX_E, FOUND_LO, L_ROOF_TOP, LZ_N, LZ_S)

    # Plaza furniture collision boxes (Monument Sign & Book Drop)
    y_ms = dem(*SIGN[:2]) + WALK
    add("BOX", (SIGN[0], y_ms + 0.86, SIGN[1]), (2.94, 1.72, 0.48), SIGN[2])
    y_bd = dem(-37.85, -520.6) + WALK
    solid_box(-38.35, -37.35, y_bd, y_bd + 1.35, -521.1, -520.1)

    # Plaza, Taylor apron, rear garden walk (tilted with the DEM) and the raised planting beds
    for r in PLAZA_DRAPES:
        draped_floor(*r, WALK)
    for r in BEDS:
        draped_floor(*r, KERB - 0.01)
    # Bora entrance: terrace, ADA landing, ADA ramp, interior floor
    floor_solid(COURT[0], COURT[1], TERRACE_Y, COURT[2], COURT[3])
    floor_solid(RAMP_X[0], RAMP_X[1], TERRACE_Y, LANDING_Z, RAMP_Z_TOP)
    xc = 0.5 * (RAMP_X[0] + RAMP_X[1])
    slope_ramp((xc, TERRACE_Y, RAMP_Z_TOP), (xc, RAMP_Y_BOT, RAMP_Z_BOT), RAMP_X[1] - RAMP_X[0])
    # Interior floor, wing by wing (one big slab used to stick out over the south-east notch of the footprint)
    for r in ((NX_W, NX_E, NZ_N, NZ_S), (LX_W, EX_E, LZ_N, LZ_S), (HX_W, HX_E, HZ_N, HZ_S), (EX_W, EX_E, EZ_N, EZ_S)):
        floor_solid(r[0], r[1], FLOOR_Y, r[2], r[3])
    # 1924 portico: one block per stone tread, the door landing through the reveal, and one ramp grazing every nosing
    for st in range(STEP_N - 1):
        x0 = STEP_X0 + st * STEP_TREAD
        floor_solid(x0, x0 + STEP_TREAD, STEP_Y0 + STEP_R * (st + 1), *STEP_Z)
    x_land, zc = STEP_X0 + (STEP_N - 1) * STEP_TREAD, 0.5 * (STEP_Z[0] + STEP_Z[1])
    floor_solid(x_land, PX_W, FLOOR_Y, *STEP_Z)
    floor_solid(PX_W - 0.02, dx, FLOOR_Y, dz0, dz1)
    slope_ramp((x_land, FLOOR_Y, zc), (STEP_X0 - STEP_TREAD, STEP_Y0, zc), STEP_Z[1] - STEP_Z[0])


def marker_counts():
    cnt = {k: sum(m[0].startswith(k + "_") for m in MARK) for k in ("BOX", "FLOOR", "RAMP")}
    assert sum(cnt.values()) == len(MARK) == len({m[0] for m in MARK}), f"duplicate or unknown marker names: {cnt}"
    assert cnt["BOX"] >= 6 and cnt["FLOOR"] >= 12 and cnt["RAMP"] >= 2, f"insufficient markers: {cnt}"
    return cnt


def _overlap(ca, Ra, ha, cb, Rb, hb, eps=2e-3):
    """Separating-axis test of two oriented boxes; touching faces do not count."""
    axes = [Ra[:, i] for i in range(3)] + [Rb[:, i] for i in range(3)] + [np.cross(Ra[:, i], Rb[:, j]) for i in range(3) for j in range(3)]
    for ax in axes:
        n = float(np.linalg.norm(ax))
        if n < 1e-6:
            continue
        ax = ax / n
        if abs(ax @ (cb - ca)) >= np.abs(ax @ Ra) @ ha + np.abs(ax @ Rb) @ hb - eps:
            return False
    return True


def audit_walkable(step=0.10):
    """Samples every walkable surface of the plaza: the highest FLOOR_/RAMP_ top must match what is drawn there."""
    walk = [(V(*p), np.array(R, float), V(*sc) * 0.5) for n, p, R, sc in MARK if n.startswith(("FLOOR_", "RAMP_"))]
    boxes = [(n, V(*p), np.array(R, float), V(*sc) * 0.5) for n, p, R, sc in MARK if n.startswith("BOX_")]

    def top(x, z):
        """Highest collider top on the vertical line through each (x, z)."""
        best = np.full(len(x), -np.inf)
        for c, R, h in walk:
            y = c[1] + h[1] / R[1, 1] - (R[0, 1] * (x - c[0]) + R[2, 1] * (z - c[2])) / R[1, 1]
            q = np.column_stack([x - c[0], y - c[1], z - c[2]]) @ R
            hit = (np.abs(q[:, 0]) <= h[0] + 2e-3) & (np.abs(q[:, 2]) <= h[2] + 2e-3)
            best = np.where(hit, np.maximum(best, y), best)
        return best

    level = lambda v: (lambda x, z: np.full(len(x), v))
    drape_y = lambda lift: (lambda x, z: np.array([dem(a, b) for a, b in zip(x, z)]) + lift)
    surf = [("plaza, aprons, garden walk", r, drape_y(WALK)) for r in PLAZA_DRAPES]
    surf += [("planting beds", r, drape_y(KERB - 0.01)) for r in BEDS]
    surf += [("Bora entry terrace", COURT, level(TERRACE_Y)), ("ADA landing", (*RAMP_X, LANDING_Z, RAMP_Z_TOP), level(TERRACE_Y)),
             ("ADA ramp", (*RAMP_X, RAMP_Z_TOP, RAMP_Z_BOT),
              lambda x, z: RAMP_Y_BOT + (TERRACE_Y - RAMP_Y_BOT) * (z - RAMP_Z_BOT) / (RAMP_Z_TOP - RAMP_Z_BOT))]
    for st in range(STEP_N):
        x0 = STEP_X0 + st * STEP_TREAD
        surf.append((f"portico step {st + 1}", (x0, x0 + STEP_TREAD if st < STEP_N - 1 else PX_W, *STEP_Z), level(STEP_Y0 + STEP_R * (st + 1))))
    surf.append(("portico door reveal", (PX_W, PX_W + PORTICO_DOOR_D, PZ_N + PORTICO_DOOR_U, PZ_S - PORTICO_DOOR_U), level(FLOOR_Y)))

    def drawn(x, z):
        best = np.full(len(x), -np.inf)
        for _, (x0, x1, z0, z1), fn in surf:
            k = (x >= x0 - 2e-3) & (x <= x1 + 2e-3) & (z >= z0 - 2e-3) & (z <= z1 + 2e-3)
            best[k] = np.maximum(best[k], fn(x[k], z[k]))
        return best

    rows = {}
    for name, (x0, x1, z0, z1), fn in surf:
        nx, nz = max(2, math.ceil((x1 - x0) / step)), max(2, math.ceil((z1 - z0) / step))
        gx, gz = np.meshgrid(x0 + (np.arange(nx) + 0.5) * (x1 - x0) / nx, z0 + (np.arange(nz) + 0.5) * (z1 - z0) / nz)
        x, z = gx.ravel(), gz.ravel()
        want, have = drawn(x, z), top(x, z)
        buried = np.zeros(len(x), bool)                # drawn under a wall: no one can stand there
        for _, p, R, h in boxes:
            buried |= (np.abs(np.column_stack([x - p[0], want + 0.05 - p[1], z - p[2]]) @ R) <= h).all(1)
        # a smooth ramp may stand up to one riser over the tread it bridges, never below it
        flight = (x > STEP_X0 - STEP_TREAD - 0.02) & (x < PX_W) & (z > STEP_Z[0]) & (z < STEP_Z[1])
        hi = np.where(flight, STEP_R + 0.005, 0.03)
        bad = ((have < want - 0.03) | (have > want + hi)) & ~buried
        if bad.any():
            for k in np.flatnonzero(bad)[::max(1, int(bad.sum()) // 6)]:
                print(f"    {name}: off at x={x[k]:.2f} z={z[k]:.2f} drawn {want[k]:.3f} collider {have[k]:.3f}")
        cell = (x1 - x0) * (z1 - z0) / (nx * nz)
        a, b = rows.get(name, (0.0, 0.0))
        rows[name] = (a + (x1 - x0) * (z1 - z0), b + cell * bad.sum())
    print("  [WALKABLE AUDIT v16_hero_belmont_library.glb]")
    for name, (area, bad) in rows.items():
        print(f"    {name:<28s} {area:7.2f} m2   uncollided {bad:.2f} m2")
    assert sum(b for _, b in rows.values()) == 0.0, "walkable surface without an exact FLOOR_/RAMP_"

    # Nothing on Layer 2 may stand in an entrance, on the steps or ramp, or within 0.9 m of their foot
    zones = [("portico steps + reveal", (STEP_X0 - 0.90, PX_W, FLOOR_Y + 0.02, FLOOR_Y + 2.0, *STEP_Z)),
             ("portico doorway", (PX_W, PX_W + PORTICO_DOOR_D, FLOOR_Y + 0.02, FLOOR_Y + 2.4, PZ_N + PORTICO_DOOR_U, PZ_S - PORTICO_DOOR_U)),
             ("ADA ramp + foot", (*RAMP_X, TERRACE_Y + 0.02, FLOOR_Y + 2.0, LANDING_Z, RAMP_Z_BOT + 0.90)),
             ("Bora terrace + sliding doors", (RAMP_X[0], LX_W + 1.0, FLOOR_Y + 0.02, FLOOR_Y + 2.4, -521.24, -519.76))]
    for what, (x0, x1, y0, y1, z0, z1) in zones:
        c, h = V((x0 + x1) * 0.5, (y0 + y1) * 0.5, (z0 + z1) * 0.5), V((x1 - x0) * 0.5, (y1 - y0) * 0.5, (z1 - z0) * 0.5)
        for n, p, R, hb in boxes:
            assert not _overlap(c, np.eye(3), h, p, R, hb), f"{n} blocks the {what}"
    assert STEP_R <= 0.18 and STEP_TREAD >= 0.34
    print(f"    steps {STEP_N} x {STEP_R:.3f} m rise, {STEP_TREAD} m treads; ADA ramp 1:{(RAMP_Z_BOT - RAMP_Z_TOP) / (TERRACE_Y - RAMP_Y_BOT):.0f}; no BOX_ in any entrance")


# =============================================================================
# 11. BLENDER MESH ASSEMBLY, GLB EXPORT, PATCHING & VERIFICATION
# =============================================================================
def to_blender_objects(mats):
    objs = {}
    stats = {}
    sc = bpy.context.scene.collection
    for obj_name in sorted({k[0] for k in BUCKETS}):
        keys = [k for k in BUCKETS if k[0] == obj_name]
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
        me = bpy.data.meshes.new(obj_name)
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
        ob = bpy.data.objects.new(obj_name, me)
        sc.objects.link(ob)
        objs[obj_name] = ob

    root = bpy.data.objects.new("BelmontLibrary_Markers", None)
    sc.objects.link(root)
    for name, pos, R, sca in MARK:
        e = bpy.data.objects.new(name, None)
        sc.objects.link(e)
        e.parent = root
        r_b = TO_B @ Matrix(np.array(R).tolist()) @ TO_B.transposed()
        e.matrix_world = Matrix.Translation(TO_B @ Vector(pos)) @ r_b.to_4x4() @ Matrix.Diagonal((sca[0], sca[2], sca[1], 1.0))
    return objs, stats


def patch_glb_materials(path):
    """Sets deterministic glTF alphaMode/doubleSided flags on the exported GLB."""
    b = path.read_bytes()
    n = struct.unpack("<I", b[12:16])[0]
    j = json.loads(b[20:20 + n])
    for m in j["materials"]:
        k = m["name"]
        m.pop("alphaCutoff", None)
        m["alphaMode"] = {"BL_FoliageCutout": "MASK", "BL_GlassClear": "BLEND"}.get(k, "OPAQUE")
        if m["alphaMode"] == "MASK":
            m["alphaCutoff"] = 0.45
        m["doubleSided"] = k in ("BL_FoliageCutout", "BL_GlassClear")
        m.get("pbrMetallicRoughness", {}).pop("baseColorFactor", None)
    s = json.dumps(j, separators=(",", ":")).encode()
    s += b" " * (-len(s) % 4)
    rest = b[20 + n:]
    path.write_bytes(struct.pack("<4sII", b"glTF", 2, 20 + len(s) + len(rest)) + struct.pack("<I4s", len(s), b"JSON") + s + rest)


def check_bounds(lo, hi):
    assert -40.5 <= lo[0] <= -35.8 and -16.8 <= hi[0] <= -14.5, f"Unexpected X bounds: {lo[0]:.2f}..{hi[0]:.2f}"
    assert -534.5 <= lo[2] <= -531.5 and -500.5 <= hi[2] <= -497.5, f"Unexpected Z bounds: {lo[2]:.2f}..{hi[2]:.2f}"
    assert 49.5 <= lo[1] <= 51.6 and 60.5 <= hi[1] <= 61.6, f"Unexpected Y bounds: {lo[1]:.2f}..{hi[1]:.2f}"


def dry_run():
    """Mesh, collider and budget checks without Blender; textures and the GLB are not produced."""
    tris, lo, hi = 0, np.full(3, 1e9), np.full(3, -1e9)
    for key, b in BUCKETS.items():
        v = np.array(b.v, float)
        assert np.isfinite(v).all() and np.isfinite(np.array(b.uv, float)).all(), f"non-finite data in {key}"
        t = np.array([(f[0], f[i], f[i + 1]) for f in b.f for i in range(1, len(f) - 1)])
        area = np.linalg.norm(np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]]), axis=1) * 0.5
        assert area.min() > 1e-7, f"{int((area <= 1e-7).sum())} degenerate triangles in {key}"
        tris, lo, hi = tris + len(t), np.minimum(lo, v.min(0)), np.maximum(hi, v.max(0))
    assert MIN_TRIS <= tris <= MAX_TRIS, f"Triangle count {tris} outside [{MIN_TRIS}, {MAX_TRIS}]"
    check_bounds(lo, hi)
    cnt = marker_counts()
    print(f"  {tris:,} tris, 0 degenerate   X=[{lo[0]:.2f} .. {hi[0]:.2f}]  Y=[{lo[1]:.2f} .. {hi[1]:.2f}]  Z=[{lo[2]:.2f} .. {hi[2]:.2f}]")
    print(f"dry run passed, markers {len(MARK)} " + " ".join(f"{k} {v}" for k, v in cnt.items()) + " (nothing written)")


def verify_glb(path):
    """Re-imports exported GLB cleanly and validates non-black PNGs, exact bounds, markers & tri budget."""
    data = path.read_bytes()
    jl = struct.unpack_from("<I", data, 12)[0]
    g = json.loads(data[20:20 + jl])
    blob = data[20 + jl + 8:]

    # Clean factory reset & re-import
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(path))
    bpy.context.view_layer.update()
    b2g = TO_B.inverted()

    total_tris = 0
    lo = np.full(3, 1e9, dtype=np.float64)
    hi = np.full(3, -1e9, dtype=np.float64)
    for ob in bpy.data.objects:
        if ob.type != "MESH":
            continue
        nt = sum(len(p.vertices) - 2 for p in ob.data.polygons)
        total_tris += nt
        mw = ob.matrix_world
        pts = np.array([tuple(b2g @ (mw @ v.co)) for v in ob.data.vertices], dtype=np.float64)
        if len(pts) == 0:
            continue
        lo = np.minimum(lo, pts.min(0))
        hi = np.maximum(hi, pts.max(0))
        print(f"    Mesh {ob.name:20s} tris={nt:5,d}")

    node_names = {n["name"] for n in g.get("nodes", [])}
    box_cnt = sum(1 for nm in node_names if nm.startswith("BOX_"))
    flr_cnt = sum(1 for nm in node_names if nm.startswith("FLOOR_"))
    rmp_cnt = sum(1 for nm in node_names if nm.startswith("RAMP_"))

    print(f"\n== Verifying {path.name} ==")
    print(f"    Size      : {path.stat().st_size / 1e6:.2f} MB")
    print(f"    Triangles : {total_tris:,} (required {MIN_TRIS:,}..{MAX_TRIS:,})")
    print(f"    Materials : {len(g['materials'])}  ({[m['name'] for m in g['materials']]})")
    print(f"    Markers   : BelmontLibrary_Markers ({box_cnt} BOX_*, {flr_cnt} FLOOR_*, {rmp_cnt} RAMP_*)")
    print(f"    X span    : {lo[0]:+.2f} .. {hi[0]:+.2f}  (W {hi[0] - lo[0]:.2f} m)")
    print(f"    Y span    : {lo[1]:+.2f} .. {hi[1]:+.2f}  (H {hi[1] - lo[1]:.2f} m, top above B={hi[1] - B:.2f} m)")
    print(f"    Z span    : {lo[2]:+.2f} .. {hi[2]:+.2f}  (D {hi[2] - lo[2]:.2f} m)")

    assert "BelmontLibrary_Markers" in node_names, "Missing BelmontLibrary_Markers empty"
    assert {"BOX": box_cnt, "FLOOR": flr_cnt, "RAMP": rmp_cnt} == marker_counts(), "markers lost in export"
    assert MIN_TRIS <= total_tris <= MAX_TRIS, f"Triangle count {total_tris} outside [{MIN_TRIS}, {MAX_TRIS}]"
    check_bounds(lo, hi)

    # Verify glass & cutout material flags
    mat_map = {m["name"]: m for m in g["materials"]}
    assert mat_map["BL_GlassClear"].get("alphaMode") == "BLEND", "BL_GlassClear must use BLEND"
    assert mat_map["BL_FoliageCutout"].get("alphaMode") == "MASK", "BL_FoliageCutout must use MASK"

    # Verify all embedded PNGs are valid & non-black
    assert len(g.get("images", [])) >= 20, "Expected full 2048x2048 PBR texture set"
    TMP.mkdir(parents=True, exist_ok=True)
    for i, im in enumerate(g["images"]):
        bv = g["bufferViews"][im["bufferView"]]
        off = bv.get("byteOffset", 0)
        png_bytes = blob[off:off + bv["byteLength"]]
        assert png_bytes[:4] == b"\x89PNG", f"Image {im.get('name')} is not PNG"
        p = TMP / f"verify_{i}.png"
        p.write_bytes(png_bytes)
        bi = bpy.data.images.load(str(p))
        bi.colorspace_settings.name = "Non-Color"
        px = np.empty(len(bi.pixels), dtype=np.float32)
        bi.pixels.foreach_get(px)
        rgb = px.reshape(-1, bi.channels)[:, :3] * 255.0
        peak, mean = float(rgb.max()), float(rgb.mean())
        print(f"      PNG {im.get('name', f'img_{i}'):28s} {bi.size[0]:4d}x{bi.size[1]:<4d}  peak={peak:5.1f}  mean={mean:5.1f}")
        bpy.data.images.remove(bi)
        assert peak >= MIN_PNG_PEAK, f"PNG {im.get('name')} too dark (peak {peak:.1f} < {MIN_PNG_PEAK})"
        assert mean > 3.0, f"PNG {im.get('name')} appears blank/black (mean {mean:.2f})"

    print("\n  [PASS] v16_hero_belmont_library.glb passed all verification gates!\n")


# =============================================================================
# 12. 4-ANGLE 1024x768 2x2 CYCLES INSPECTION SHEET (--render <outdir>)
# =============================================================================
def render_inspection_sheet(out_dir, glb_path):
    """Factory-resets Blender, re-imports the GLB, and renders 4 Cycles views into a 1024x768 2x2 sheet.png."""
    out_dir.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(glb_path))
    bpy.context.view_layer.update()

    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.samples = 36
    sc.cycles.use_denoising = True
    try:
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

    # Portland golden-hour architectural sky backdrop (lets glowing warm interior shine through glass!)
    world = bpy.data.worlds.new("BelmontInspectWorld")
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs[0].default_value = (0.48, 0.58, 0.72, 1.0)
    bg.inputs[1].default_value = 0.72
    sc.world = world

    # Contextual asphalt/lawn ground plane below the draped plaza (inspection only, never in GLB)
    bpy.ops.mesh.primitive_plane_add(size=140.0, location=tuple(TO_B @ Vector((-26.0, B - 0.14, -516.0))))
    gnd = bpy.context.active_object
    gm = bpy.data.materials.new("InspectGround")
    gm.use_nodes = True
    gbs = gm.node_tree.nodes["Principled BSDF"]
    gbs.inputs["Base Color"].default_value = (0.18, 0.20, 0.19, 1.0)
    gbs.inputs["Roughness"].default_value = 0.88
    gnd.data.materials.append(gm)

    # Golden late-afternoon Portland key sun from SW-W + cool skylight fill from NE
    def add_sun(name, loc_g, tgt_g, energy, color, angle_deg=1.8):
        ld = bpy.data.lights.new(name, "SUN")
        ld.energy = energy
        ld.color = color
        ld.angle = math.radians(angle_deg)
        lo = bpy.data.objects.new(name, ld)
        lo.location = TO_B @ Vector(loc_g)
        lo.rotation_euler = (TO_B @ Vector(tgt_g) - lo.location).to_track_quat("-Z", "Y").to_euler()
        sc.collection.objects.link(lo)

    add_sun("KeySunSW", (-70.0, B + 32.0, -475.0), (-26.0, B + 3.0, -516.0), 3.6, (1.00, 0.92, 0.80), 1.6)
    add_sun("FillSunNE", (25.0, B + 26.0, -565.0), (-26.0, B + 3.0, -516.0), 1.15, (0.76, 0.86, 1.00), 6.0)

    # Inspection-only warm interior architectural glow lights so bookshelves, tables & glulam vault read vividly
    for tag, pos_g, e_val in (
        ("IntPavilionW", (-32.0, B + 5.8, -526.8), 1600.0),
        ("IntPavilionN", (-26.5, B + 6.2, -529.2), 1400.0),
        ("IntEntryLink", (-28.5, B + 3.4, -520.5), 950.0),
        ("IntHistoric",  (-30.0, B + 3.8, -509.5), 1100.0),
        ("IntEastGall",  (-21.0, B + 4.4, -511.0), 1000.0),
    ):
        pl = bpy.data.lights.new(tag, "POINT")
        pl.energy = e_val
        pl.shadow_soft_size = 0.85
        pl.color = (1.0, 0.86, 0.64)
        po = bpy.data.objects.new(tag, pl)
        po.location = TO_B @ Vector(pos_g)
        sc.collection.objects.link(po)

    cam = bpy.data.objects.new("InspectCam", bpy.data.cameras.new("InspectCam"))
    cam.data.clip_start = 0.1
    cam.data.clip_end = 500.0
    sc.collection.objects.link(cam)
    sc.camera = cam

    views = [
        ("sw_chavez_hero",         (-56.0, B + 7.2, -489.5), (-29.5, B + 3.8, -514.5), 34.0),
        ("nw_timber_pavilion",     (-53.5, B + 6.8, -547.5), (-28.0, B + 4.2, -523.5), 34.0),
        ("se_rear_garden",         (2.5,   B + 7.5, -490.5), (-24.5, B + 3.8, -515.5), 34.0),
        ("closeup_entry_interior", (-44.8, B + 2.6, -514.8), (-31.8, B + 3.0, -520.2), 26.0),
    ]

    tiles = []
    for tag, cam_g, tgt_g, lens in views:
        cam.location = TO_B @ Vector(cam_g)
        cam.rotation_euler = (TO_B @ Vector(tgt_g) - cam.location).to_track_quat("-Z", "Y").to_euler()
        cam.data.lens = lens
        fp = out_dir / f"{tag}.png"
        sc.render.filepath = str(fp)
        bpy.ops.render.render(write_still=True)

        img = bpy.data.images.load(str(fp))
        px = np.empty(len(img.pixels), dtype=np.float32)
        img.pixels.foreach_get(px)
        arr = px.reshape(img.size[1], img.size[0], img.channels)
        if arr.shape[2] == 3:
            rgba = np.ones((arr.shape[0], arr.shape[1], 4), dtype=np.float32)
            rgba[..., :3] = arr
            arr = rgba
        tiles.append(arr)
        bpy.data.images.remove(img)

    # Composite 1024x768 2x2 sheet.png (Blender bottom-up: top = sw_chavez_hero, nw_timber_pavilion)
    h, w, c = tiles[0].shape
    sheet = np.zeros((h * 2, w * 2, c), dtype=np.float32)
    sheet[h:2 * h, 0:w] = tiles[0]
    sheet[h:2 * h, w:2 * w] = tiles[1]
    sheet[0:h, 0:w] = tiles[2]
    sheet[0:h, w:2 * w] = tiles[3]

    comp = bpy.data.images.new("v16_belmont_sheet", w * 2, h * 2, alpha=True)
    comp.pixels.foreach_set(sheet.ravel())
    comp.update()
    comp.file_format = "PNG"
    sheet_fp = out_dir / "sheet.png"
    comp.filepath_raw = str(sheet_fp)
    comp.save()
    bpy.data.images.remove(comp)
    print(f"  [Inspection Sheet] wrote {sheet_fp} ({w * 2}x{h * 2})")


# =============================================================================
# 13. MAIN ENTRY POINT
# =============================================================================
def build_geometry():
    build_historic_1924()
    build_timber_pavilion()
    build_interior()
    build_civic_plaza()
    build_markers()
    audit_walkable()


def main():
    if "--dry-run" in sys.argv:
        build_geometry()
        return dry_run()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    shutil.rmtree(TMP, ignore_errors=True)
    TMP.mkdir(parents=True, exist_ok=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)

    print("Building Belmont Library (1038 SE Cesar E Chavez Blvd)...", flush=True)
    build_geometry()

    mats = make_materials()
    _, stats = to_blender_objects(mats)
    print(f"  Triangles by material: {stats}  TOTAL = {sum(stats.values()):,}", flush=True)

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
    patch_glb_materials(OUT)
    verify_glb(OUT)

    if RENDER is not None:
        render_inspection_sheet(RENDER, OUT)


if __name__ == "__main__":
    try:
        main()
    finally:
        if bpy is not None:
            shutil.rmtree(TMP, ignore_errors=True)
