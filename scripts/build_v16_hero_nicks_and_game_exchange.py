#!/usr/bin/env python3
"""
V16 HERO ARCHITECTURAL LANDMARKS — SE HAWTHORNE BLVD (Blender 5.3 + NumPy)
==========================================================================
Builds TWO museum-grade, Fred-Meyer-standard 1:1 Godot world-space hero GLBs:

  1. godot_sim/assets_v4/v16_hero_nicks_rudys.glb
       Nick's Famous Coney Island & Rudy's Barbershop (3730-3746 SE Hawthorne Blvd)
       BLDG_ID: 1S1E01DA-12200-B1  |  Built 1925  |  X=[-230.34..-178.42], Z=[-147.47..-114.06]
       DEM_y ~ 49.18 m  |  MAX_HEIGHT = 5.43 m  |  Target: 11,000-15,500 tris
       Markers: NicksRudys_Markers (BOX_* empties for Jolt Layer-2 static walls)

  2. godot_sim/assets_v4/v16_hero_game_exchange.glb
       Hawthorne Game Exchange & 3615-3623 SE Hawthorne Commercial Block
       BLDG_ID: 1S1E01AC-2800-B1  |  Built 1956  |  X=[-346.02..-306.30], Z=[-196.07..-167.51]
       DEM_y ~ 49.31 m  |  MAX_HEIGHT = 5.68 m  |  Target: 10,000-14,500 tris
       Markers: GameExchange_Markers (BOX_* empties for Jolt Layer-2 static walls)

Run:
  /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 \\
      --python scripts/build_v16_hero_nicks_and_game_exchange.py
  Optional 4-angle 2x2 Cycles inspection sheet (1024x768 tiles -> 2048x1536 sheet.png):
      -- --render /tmp/v16_hero_nicks_game_sheet

Visual & Geometric Ground Truth:
  * data/street_level_refs/bldg_1S1E01DA-12200-B1.jpg   (Nick's & Rudy's street front)
  * data/street_level_refs/haw_08_36th_north.jpg        (Hawthorne Game Exchange corner & mural)
  * data/buildings.geojson                              (Surveyed City of Portland footprints)
  * godot_sim/data/sim_runtime.json                     (Exact runtime DEM bilinear height grid)

Coordinate Contract:
  * Authored directly in Godot world metres (+X east, +Y up, +Z south) and mounted at Vector3.ZERO.
  * Pure NumPy procedural 2048x2048 PBR Albedo, Normal, ORM, and Emission PNGs packed via
    Blender 5.3 disk save -> reload -> pack, verified non-black (max RGB >= 200) inside BOTH GLBs.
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

import numpy as np

try:
    import bpy
    from mathutils import Matrix, Vector
    from mathutils.geometry import tessellate_polygon
except ImportError:                    # --dry-run outside Blender: geometry, colliders and budgets only, nothing written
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

DRY = bpy is None

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parent.parent
OUT_NICKS = ROOT / "godot_sim" / "assets_v4" / "v16_hero_nicks_rudys.glb"
OUT_GAME = ROOT / "godot_sim" / "assets_v4" / "v16_hero_game_exchange.glb"
RENDER_DIR = Path(sys.argv[sys.argv.index("--render") + 1]) if "--render" in sys.argv else None

TMP = Path(tempfile.mkdtemp(prefix="v16_nicks_game_", dir="/tmp"))

FONT_BOLD = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
FONT_SERIF = "/System/Library/Fonts/Supplemental/Georgia Bold.ttf"
FONT_IMPACT = "/System/Library/Fonts/Supplemental/Impact.ttf"

MIN_PNG_PEAK = 200
WALK_LIFT = 0.14  # sidewalk lift over raw DEM matching Hawthorne corridor curb grade

# =============================================================================
# 1. RUNTIME DEM SAMPLER & COLOR HELPERS
# =============================================================================

_rt = json.loads((ROOT / "godot_sim" / "data" / "sim_runtime.json").read_text())["dem"]
_D = np.array(_rt["heights"], dtype=float).reshape(_rt["ny"], _rt["nx"])


def dem(x: float, z: float) -> float:
    """Exact bilinear sample matching WorldData._sample_dem()."""
    fx = (x - _rt["xmin"]) / (_rt["xmax"] - _rt["xmin"]) * (_rt["nx"] - 1)
    fy = (-z - _rt["ymin"]) / (_rt["ymax"] - _rt["ymin"]) * (_rt["ny"] - 1)
    i = max(0, min(_rt["nx"] - 2, int(fx)))
    j = max(0, min(_rt["ny"] - 2, int(fy)))
    a = max(0.0, min(1.0, fx - i))
    b = max(0.0, min(1.0, fy - j))
    return float(
        (_D[j, i] * (1.0 - a) + _D[j, i + 1] * a) * (1.0 - b)
        + (_D[j + 1, i] * (1.0 - a) + _D[j + 1, i + 1] * a) * b
    )


def srgb(r: float, g: float, b: float, k: float = 1.0, alpha: float = 1.0):
    def _c(v):
        u = v / 255.0
        return (u / 12.92 if u <= 0.04045 else ((u + 0.055) / 1.055) ** 2.4) * k
    return (_c(r), _c(g), _c(b), alpha)


def mul(c, k: float):
    return (c[0] * k, c[1] * k, c[2] * k, c[3])


def V(*a):
    return np.array(a, dtype=float)


def g2b(p):
    """Godot (x east, y up, z south) -> Blender (x east, y north=-z, z up=y)."""
    return Vector((float(p[0]), -float(p[2]), float(p[1])))


# Palette constants (linear RGB)
WHITE = (1.0, 1.0, 1.0, 1.0)
WARM_WHITE = srgb(244, 240, 232)
CREAM = srgb(232, 222, 202)
STONE = srgb(208, 202, 190)
CONCRETE_C = srgb(214, 210, 202)
ROOF_TAR = srgb(106, 102, 98)
CHARCOAL = srgb(44, 44, 46)
IRON_BLACK = srgb(26, 27, 30)
DARK_BRONZE = srgb(58, 48, 42)
CHROME = srgb(228, 232, 236)
GALV = srgb(174, 178, 182)
BRASS = srgb(208, 168, 86)
CRIMSON = srgb(154, 30, 34)
CRIMSON_DARK = srgb(112, 22, 26)
FOREST_GREEN = srgb(34, 72, 52)
SHRUB_GREEN = srgb(52, 94, 48)
BURGUNDY = srgb(98, 28, 36)
MAHOGANY = srgb(96, 44, 26)
WARM_OAK = srgb(168, 118, 68)
MUSTARD = srgb(223, 180, 56)       # #DFB438 exact Game Exchange entry niche!
ORANGE_SIGN = srgb(240, 110, 40)   # #F06E28 exact Game Exchange oval sign!
TURQUOISE = srgb(56, 182, 223)     # #38B6DF sky-blue/turquoise band!
ARCADE_BLUE = srgb(42, 86, 168)
ARCADE_RED = srgb(204, 42, 46)
SAGE_MASONRY = srgb(158, 162, 146)
SAND_MASONRY = srgb(216, 198, 170)
BUFF_BRICK = srgb(186, 134, 102)
REAR_BRICK = srgb(172, 146, 128)
GLASS_DARK = (0.14, 0.19, 0.21, 0.35)
GLASS_COOL = (0.18, 0.24, 0.28, 0.34)
GLASS_CLEAR = (0.76, 0.84, 0.88, 0.30)


# =============================================================================
# 2. CLEAN PER-HERO GEOMETRY BUILDER & WALL HELPER
# =============================================================================

class Bucket:
    __slots__ = ("v", "f", "uv", "c", "s")

    def __init__(self):
        self.v, self.f, self.uv, self.c, self.s = [], [], [], [], []


class HeroBuilder:
    """Self-contained geometry & marker accumulator for one hero GLB."""

    def __init__(self, uv_scale: dict, seed: int = 100):
        self.uv_scale = uv_scale
        self.rng = random.Random(seed)
        self.buckets = {}
        self.markers = []
        self.doors = []                # entry audit records: every doorway, its grade and its walk-in treatment
        self.obj = "Building"

    def set_obj(self, name: str):
        self.obj = name

    def face(self, mat: str, pts, uvs, cols, smooth: bool = False):
        b = self.buckets.setdefault((self.obj, mat), Bucket())
        i = len(b.v)
        b.v.extend(tuple(float(x) for x in p) for p in pts)
        b.f.append(tuple(range(i, i + len(pts))))
        b.uv.extend((float(u), float(v)) for u, v in uvs)
        if isinstance(cols[0], (int, float)):
            b.c.extend([cols] * len(pts))
        else:
            b.c.extend(list(cols))
        b.s.append(smooth)

    def quad(self, mat: str, pts, col=WHITE, uv=None, smooth: bool = False):
        """pts: 4 corners CCW from visible side. uv=(u0,v0,u1,v1) or world metres if None."""
        p = [V(*q) for q in pts]
        if uv is None:
            s = self.uv_scale.get(mat, 1.0)
            n = np.cross(p[1] - p[0], p[3] - p[0])
            if abs(n[1]) > 0.7 * max(float(np.linalg.norm(n)), 1e-9):
                uvs = [(q[0] * s, -q[2] * s) for q in p]
            else:
                d = V(p[1][0] - p[0][0], 0.0, p[1][2] - p[0][2])
                ln = float(np.linalg.norm(d))
                if ln > 1e-6:
                    d /= ln
                    uvs = [(float(q @ d) * s, q[1] * s) for q in p]
                else:
                    uvs = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]
        else:
            uvs = [(uv[0], uv[1]), (uv[2], uv[1]), (uv[2], uv[3]), (uv[0], uv[3])]
        self.face(mat, p, uvs, col, smooth)

    def box(self, mat: str, c, size, col=WHITE, yaw: float = 0.0, skip: str = "", uv=None, rot=None):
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
                self.quad(mat, [q(*a) for a in pts], col, uv)

    def cyl(self, mat: str, a, b, r0: float, r1: float, n: int, col=WHITE,
            cap_top: bool = True, cap_bot: bool = False, uv_box=None):
        a, b = V(*a), V(*b)
        axis = b - a
        L = float(np.linalg.norm(axis))
        if L < 1e-6:
            return
        w = axis / L
        t = V(1.0, 0.0, 0.0) if abs(w[0]) < 0.9 else V(0.0, 1.0, 0.0)
        u = np.cross(t, w)
        u /= np.linalg.norm(u)
        v = np.cross(w, u)
        ring = lambda ctr, r: [
            ctr + r * (math.cos(2.0 * math.pi * i / n) * u + math.sin(2.0 * math.pi * i / n) * v)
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
                bk.v.append(tuple(float(x) for x in p))
                bk.uv.append((u_val, vv))
                bk.c.append(col)
        for i in range(n):
            k = base + 2 * i
            bk.f.append((k, k + 2, k + 3, k + 1))
            bk.s.append(True)
        if cap_top and r1 > 0.0:
            uvs = [(0.5 + 0.1 * math.cos(2 * math.pi * i / n), 0.5 + 0.1 * math.sin(2 * math.pi * i / n)) for i in range(n)]
            if uv_box is not None:
                cu, cv = (uv_box[0] + uv_box[2]) * 0.5, (uv_box[1] + uv_box[3]) * 0.5
                uvs = [(cu, cv)] * n
            self.face(mat, C, uvs, col)
        if cap_bot and r0 > 0.0:
            uvs = [(0.5, 0.5)] * n
            self.face(mat, list(reversed(A)), uvs, col)

    def sphere(self, mat: str, center, r: float, seg_u: int = 12, seg_v: int = 6, col=WHITE, uv_box=None):
        """Outward-facing UV sphere for globe pendants, barber pole domes & decorative shrubs."""
        cx, cy, cz = center
        u0, v0, u1, v1 = uv_box if uv_box is not None else (0.0, 0.0, 1.0, 1.0)
        rings = []
        for j in range(seg_v + 1):
            phi = -math.pi * 0.5 + math.pi * j / seg_v
            cp, sp = math.cos(phi), math.sin(phi)
            row = []
            for i in range(seg_u):
                th = 2.0 * math.pi * i / seg_u
                row.append(V(cx + r * cp * math.cos(th), cy + r * sp, cz + r * cp * math.sin(th)))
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
        """Flat or height-function polygon facing +Y."""
        h = yf if callable(yf) else (lambda x, z: yf)
        s = self.uv_scale.get(mat, 1.0)
        for t in tessellate_polygon([[Vector((p[0], -p[1], 0.0)) for p in pts]]):
            q = [pts[i] for i in t]
            cross = (q[1][0] - q[0][0]) * -(q[2][1] - q[0][1]) - (q[2][0] - q[0][0]) * -(q[1][1] - q[0][1])
            if cross < 0:
                q.reverse()
            self.face(mat, [V(a, h(a, b), b) for a, b in q], [(a * s, -b * s) for a, b in q], col)

    def drape(self, mat: str, x0: float, x1: float, z0: float, z1: float, lift: float, step: float = 3.5, col=WHITE):
        nz = max(1, round((z1 - z0) / step))
        nx = max(1, round((x1 - x0) / step))
        P = []
        for j in range(nz + 1):
            z = z0 + (z1 - z0) * j / nz
            P.append([V(x, dem(x, z) + lift, z) for x in np.linspace(x0, x1, nx + 1)])
        for j in range(nz):
            for i in range(nx):
                self.quad(mat, [P[j + 1][i], P[j + 1][i + 1], P[j][i + 1], P[j][i]], col)

    def skirt(self, mat: str, line, lift: float, down: float = 0.25, col=WHITE):
        for (ax, az), (bx, bz) in zip(line, line[1:]):
            n = max(1, round(math.hypot(bx - ax, bz - az) / 4.0))
            for i in range(n):
                x0 = ax + (bx - ax) * i / n
                z0 = az + (bz - az) * i / n
                x1 = ax + (bx - ax) * (i + 1) / n
                z1 = az + (bz - az) * (i + 1) / n
                h0, h1 = dem(x0, z0) + lift, dem(x1, z1) + lift
                self.quad(mat, [(x0, h0 - down, z0), (x1, h1 - down, z1), (x1, h1, z1), (x0, h0, z0)], col)

    def mark(self, name: str, pos, yaw: float = 0.0, scale=(1.0, 1.0, 1.0), basis=None):
        R = np.array(Matrix.Rotation(yaw, 3, "Y")) if basis is None else basis
        self.markers.append((name, tuple(float(v) for v in pos), R, tuple(float(v) for v in scale)))

    def solid(self, x0: float, x1: float, y0: float, y1: float, z0: float, z1: float):
        """Register an axis-aligned BOX_* Jolt Layer-2 collider empty."""
        self.mark(
            f"BOX_{len(self.markers):03d}",
            ((x0 + x1) * 0.5, (y0 + y1) * 0.5, (z0 + z1) * 0.5),
            0.0,
            (abs(x1 - x0), abs(y1 - y0), abs(z1 - z0)),
        )

    def tri_count(self) -> int:
        return sum(sum(len(q) - 2 for q in b.f) for b in self.buckets.values())

    def to_objects(self, mats: dict, marker_root_name: str):
        TO_B = Matrix(((1, 0, 0), (0, 0, -1), (0, 1, 0)))
        objs = {}
        stats = {}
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
            objs[name] = ob

        root = bpy.data.objects.new(marker_root_name, None)
        sc.objects.link(root)
        for nm, pos, R, sca in self.markers:
            e = bpy.data.objects.new(nm, None)
            sc.objects.link(e)
            e.parent = root
            r = TO_B @ Matrix(np.array(R).tolist()) @ TO_B.transposed()
            M = Matrix.Translation(TO_B @ Vector(pos)) @ r.to_4x4() @ Matrix.Diagonal((sca[0], sca[2], sca[1], 1.0))
            e.matrix_world = M
        return objs, stats


class Wall:
    """Facade local frame: p0 -> p1 runs left-to-right from outside; u along wall, v world Y, d outward."""

    def __init__(self, B: HeroBuilder, p0, p1):
        self.B = B
        self.o = V(p0[0], 0.0, p0[1])
        d = V(p1[0] - p0[0], 0.0, p1[1] - p0[1])
        self.L = float(np.linalg.norm(d))
        self.u = d / max(self.L, 1e-9)
        self.n = V(-self.u[2], 0.0, self.u[0])

    def p(self, u: float, v: float, d: float = 0.0):
        return self.o + self.u * u + self.n * d + V(0.0, v, 0.0)

    def q(self, mat: str, u0: float, u1: float, v0: float, v1: float, d: float = 0.0,
          col=WHITE, uv=None, grime: bool = False):
        if grime and v1 - v0 > 1.0 and isinstance(col[0], (int, float)):
            col = [mul(col, 0.88), mul(col, 0.88), col, col]
        self.B.quad(mat, [self.p(u0, v0, d), self.p(u1, v0, d), self.p(u1, v1, d), self.p(u0, v1, d)], col, uv)

    def b(self, mat: str, u0: float, u1: float, v0: float, v1: float, d0: float, d1: float,
          col=WHITE, ends: bool = True, top: bool = True, bottom: bool = False, uv=None, grime: bool = False):
        self.q(mat, u0, u1, v0, v1, d1, col, uv, grime=grime)
        if ends:
            c_side = mul(col, 0.93) if isinstance(col[0], (int, float)) else col
            self.B.quad(mat, [self.p(u0, v0, d0), self.p(u0, v0, d1), self.p(u0, v1, d1), self.p(u0, v1, d0)], c_side)
            self.B.quad(mat, [self.p(u1, v0, d1), self.p(u1, v0, d0), self.p(u1, v1, d0), self.p(u1, v1, d1)], c_side)
        if top:
            self.B.quad(mat, [self.p(u0, v1, d1), self.p(u1, v1, d1), self.p(u1, v1, d0), self.p(u0, v1, d0)], col)
        if bottom:
            c_bot = mul(col, 0.78) if isinstance(col[0], (int, float)) else col
            self.B.quad(mat, [self.p(u0, v0, d0), self.p(u1, v0, d0), self.p(u1, v0, d1), self.p(u0, v0, d1)], c_bot)


# =============================================================================
# 2b. WALK-IN ENTRY CONTRACT: ALCOVE CARVES, THRESHOLDS, APRONS, STOOPS, SIDEWALK FLOORS
#     FLOOR_* -> Layer-1 box (any orientation), RAMP_* -> Layer 1|2 sloped box, BOX_* -> Layer-2 wall.
#     Front doors are judged against the hero's own draped sidewalk (DEM + WALK_LIFT); rear doors, which
#     have no sidewalk, against the raw DEM that WorldData.sample_height() returns.
# =============================================================================

STEP_MAXR = 0.175                      # riser limit for every added step
STEP_TREAD = 0.34                      # tread depth for every added step
Y_UP = V(0.0, 1.0, 0.0)


def wall_box(B: HeroBuilder, w: Wall, u0, u1, v0, v1, d0, d1, kind="FLOOR"):
    """Collider box in the wall frame (u along, v world Y, d outward)."""
    p = w.p((u0 + u1) * 0.5, (v0 + v1) * 0.5, (d0 + d1) * 0.5)
    B.mark(f"{kind}_{len(B.markers):03d}", p, math.atan2(-w.u[2], w.u[0]), (abs(u1 - u0), abs(v1 - v0), abs(d1 - d0)))


def wall_ramp(B: HeroBuilder, w: Wall, u0, u1, d0, v0, d1, v1, t=0.25, kind="RAMP"):
    """Sloped collider whose top face runs exactly from (d0, v0) to (d1, v1) across u0..u1."""
    D = w.n * (d1 - d0) + Y_UP * (v1 - v0)
    L = float(np.linalg.norm(D))
    ex = D / L
    ey = Y_UP - ex * float(Y_UP @ ex)
    ey /= np.linalg.norm(ey)
    ez = np.cross(ex, ey)
    c = w.p((u0 + u1) * 0.5, (v0 + v1) * 0.5, (d0 + d1) * 0.5) - ey * (t * 0.5)
    B.mark(f"{kind}_{len(B.markers):03d}", c, 0.0, (L + 0.02, t, abs(u1 - u0)), np.column_stack([ex, ey, ez]))


def front_zone_solids(B: HeroBuilder, w: Wall, u_lo, u_hi, v0, head, v1, dmax, carves):
    """BOX_* for the facade band d in [-dmax, 0] with every entry alcove (u0, u1, depth) left open below the door head."""
    cuts = sorted({u_lo, u_hi, *[min(max(c, u_lo), u_hi) for a, b, _ in carves for c in (a, b)]})
    for a, b in zip(cuts, cuts[1:]):
        if b - a < 1e-4:
            continue
        m = (a + b) * 0.5
        c = max([dd for ca, cb, dd in carves if ca < m < cb], default=0.0)
        if c < dmax - 1e-4:
            wall_box(B, w, a, b, v0, head, -dmax, -c, "BOX")
    wall_box(B, w, u_lo, u_hi, head, v1, -dmax, 0.0, "BOX")


def sidewalk_at(w: Wall, u0, u1, d):
    return min(dem(*w.p(u, 0.0, d)[[0, 2]]) for u in (u0, (u0 + u1) * 0.5, u1)) + WALK_LIFT


def alcove_entry(B: HeroBuilder, w: Wall, u0, u1, d_door, FL, mat, col, label, mouth=None, draw_floor=True):
    """Storefront door at d_door (< 0) behind an alcove open to the sidewalk at d = 0.

    rise = threshold - sidewalk:  > +0.02  level alcove + sloped concrete apron outside (<= 1:8) down to the sidewalk
                                  < -0.02  alcove floor slopes down from the sidewalk to the threshold
                                  else     level alcove flush with the sidewalk
    Every case gets a FLOOR_ threshold slab under the door and a FLOOR_/RAMP_ over the whole alcove.
    """
    ua, ub = mouth if mouth else (u0, u1)
    sw = sidewalk_at(w, ua, ub, 0.05)
    rise = FL - sw
    bury = min(sw, FL) - 0.30
    wall_box(B, w, u0, u1, bury, FL, d_door - 0.12, min(d_door + 0.10, 0.0), "FLOOR")                  # door threshold
    if rise > 0.02:
        ap = max(0.45, rise * 8.0)
        e0, e1 = ua - 0.15, ub + 0.15
        wall_box(B, w, ua, ub, bury, FL, d_door, 0.02, "FLOOR")
        top = sw + 0.004
        B.quad(mat, [w.p(e0, FL, 0.0), w.p(e0, top, ap), w.p(e1, top, ap), w.p(e1, FL, 0.0)], col)
        B.face(mat, [w.p(e0, sw - 0.02, 0.0), w.p(e0, sw - 0.02, ap), w.p(e0, FL, 0.0)], [(0, 0), (1, 0), (0, 1)], mul(col, 0.88))
        B.face(mat, [w.p(e1, sw - 0.02, 0.0), w.p(e1, FL, 0.0), w.p(e1, sw - 0.02, ap)], [(0, 0), (0, 1), (1, 0)], mul(col, 0.88))
        wall_ramp(B, w, e0, e1, 0.0, FL, ap, sw)
        how = f"level alcove + {ap:.2f} m apron 1:{ap / rise:.0f}"
    elif rise < -0.02:
        if draw_floor:
            B.quad(mat, [w.p(ua, sw, 0.0), w.p(ub, sw, 0.0), w.p(u1, FL + 0.006, d_door), w.p(u0, FL + 0.006, d_door)], col)
        wall_ramp(B, w, ua, ub, 0.05, sw + (sw - FL) / max(-d_door, 1e-3) * 0.05, d_door, FL)
        how = f"alcove slopes {-rise:.3f} m down to the door"
    else:
        wall_box(B, w, ua, ub, bury, FL, d_door, 0.05, "FLOOR")
        how = "level, flush with the sidewalk"
    B.doors.append(dict(label=label, w=w, u=(u0, u1), d=d_door, FL=FL, grade=sw, rise=rise, how=how))


def stoop(B: HeroBuilder, w: Wall, u0, u1, FL, mat, col, label, land=1.0):
    """Rear / side door on a flush wall: concrete landing + equal risers down to the raw DEM, FLOOR_ per tread, RAMP_ flight."""
    nmax = 3
    reach = land + nmax * STEP_TREAD
    grade = min(dem(*w.p(u, 0.0, d)[[0, 2]]) for u in (u0, u1) for d in (0.3, land, reach))
    rise = FL - grade
    bury = grade - 0.30
    if rise <= 0.03:
        wall_box(B, w, u0, u1, bury, FL, -0.10, 0.60, "FLOOR")
        B.doors.append(dict(label=label, w=w, u=(u0, u1), d=0.0, FL=FL, grade=grade, rise=rise, how="flush threshold"))
        return
    n = max(1, math.ceil(rise / STEP_MAXR - 1e-9))
    r = rise / n
    w.b(mat, u0, u1, grade - 0.25, FL - 0.004, 0.0, land, col)
    wall_box(B, w, u0, u1, bury, FL, -0.10, land, "FLOOR")
    for k in range(n - 1):
        d0 = land + k * STEP_TREAD
        v = FL - (k + 1) * r
        w.b(mat, u0 - 0.03, u1 + 0.03, grade - 0.25, v, d0, d0 + STEP_TREAD, mul(col, 0.95 - 0.02 * k))
        wall_box(B, w, u0 - 0.03, u1 + 0.03, bury, v, d0, d0 + STEP_TREAD, "FLOOR")
    wall_ramp(B, w, u0, u1, land, FL, land + n * STEP_TREAD, grade)
    B.doors.append(dict(label=label, w=w, u=(u0, u1), d=0.0, FL=FL, grade=grade, rise=rise,
                        how=f"{land:.2f} m landing + {n} riser(s) x {r:.3f} m"))


def plane_floors(B: HeroBuilder, x0, x1, z0, z1, lift=WALK_LIFT, tol=0.02, t=0.30, depth=0):
    """FLOOR_ slabs whose top planes follow a draped DEM + lift apron within tol, split until they do."""
    xm, zm = (x0 + x1) * 0.5, (z0 + z1) * 0.5
    P = np.array([(x, z, dem(x, z) + lift) for x in np.linspace(x0, x1, 7) for z in np.linspace(z0, z1, 7)])
    A = np.c_[P[:, 0] - xm, P[:, 1] - zm, np.ones(len(P))]
    coef = np.linalg.lstsq(A, P[:, 2], rcond=None)[0]
    if np.abs(A @ coef - P[:, 2]).max() > tol and depth < 4:
        if x1 - x0 >= z1 - z0:
            plane_floors(B, x0, xm, z0, z1, lift, tol, t, depth + 1); plane_floors(B, xm, x1, z0, z1, lift, tol, t, depth + 1)
        else:
            plane_floors(B, x0, x1, z0, zm, lift, tol, t, depth + 1); plane_floors(B, x0, x1, zm, z1, lift, tol, t, depth + 1)
        return
    a, b, c = coef
    ey = V(-a, 1.0, -b); ey /= np.linalg.norm(ey)
    ex = V(1.0, a, 0.0); ex -= ey * float(ex @ ey); ex /= np.linalg.norm(ex)
    ez = np.cross(ex, ey)
    top = V(xm, c, zm)
    corners = [V(x, c + a * (x - xm) + b * (z - zm), z) - top for x in (x0, x1) for z in (z0, z1)]
    sx = max(abs(float(q @ ex)) for q in corners) * 2.0
    sz = max(abs(float(q @ ez)) for q in corners) * 2.0
    B.mark(f"FLOOR_{len(B.markers):03d}", top - ey * (t * 0.5), 0.0, (sx, t, sz), np.column_stack([ex, ey, ez]))


def _obb_overlap(ca, Ra, ha, cb, Rb, hb, eps=2e-3):
    """Separating-axis test; touching faces do not count as overlap."""
    axes = [Ra[:, i] for i in range(3)] + [Rb[:, i] for i in range(3)]
    axes += [np.cross(Ra[:, i], Rb[:, j]) for i in range(3) for j in range(3)]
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


def _inside(p, c, R, h):
    q = np.array(R, float).T @ (p - c)
    return all(abs(q[i]) <= h[i] + 1e-4 for i in range(3))


def audit_entries(B: HeroBuilder, title: str):
    """Every door: threshold + 1 m outside supported by FLOOR_/RAMP_, no BOX_ in the doorway or its alcove."""
    boxes = [(V(*p), np.array(R, float), V(*s) * 0.5, n) for n, p, R, s in B.markers if n.startswith("BOX_")]
    walk = [(V(*p), np.array(R, float), V(*s) * 0.5) for n, p, R, s in B.markers if n.startswith(("FLOOR_", "RAMP_"))]
    print(f"  [ENTRY AUDIT {title}]")
    for e in B.doors:
        w, (u0, u1), d, FL = e["w"], e["u"], e["d"], e["FL"]
        Rw = np.column_stack([w.u, Y_UP, w.n])
        d1 = max(d, 0.0) + 0.9
        zc = w.p((u0 + u1) * 0.5, FL + 1.0, (d + 0.005 + d1) * 0.5)
        zh = V((u1 - u0) * 0.5 - 0.02, 0.95, (d1 - d - 0.005) * 0.5)
        for c, R, h, n in boxes:
            assert not _obb_overlap(c, R, h, zc, Rw, zh), f"{title}: {n} blocks the {e['label']} doorway"
        for dd in (d + 0.03, (d + 0.0) * 0.5, 0.30):
            for uu in (u0 + 0.05, (u0 + u1) * 0.5, u1 - 0.05):
                base = w.p(uu, 0.0, dd)
                top = max([FL, e["grade"]]) + 0.05
                probe = [base + V(0.0, y, 0.0) for y in np.linspace(min(FL, e["grade"]) - 0.12, top, 9)]
                assert any(_inside(q, c, R, h) for q in probe for c, R, h in walk), \
                    f"{title}: no FLOOR_/RAMP_ under the {e['label']} entry at u={uu:.2f} d={dd:.2f}"
        print(f"    {e['label']:<26s} threshold {FL:.3f}  grade {e['grade']:.3f}  rise {e['rise']:+.3f}  -> {e['how']}")


def marker_counts(B: HeroBuilder):
    return {k: sum(1 for m in B.markers if m[0].startswith(k + "_")) for k in ("BOX", "FLOOR", "RAMP", "SILL")}


def dry_report(B: HeroBuilder, name: str, tri_range: tuple, expected_xz: tuple):
    tris = B.tri_count()
    pts = np.array([p for b in B.buckets.values() for p in b.v])
    lo, hi = pts.min(0), pts.max(0)
    for key, b in B.buckets.items():                   # finite vertices, no zero-area triangle
        v = np.array(b.v, float)
        t = np.array([(f[0], f[i], f[i + 1]) for f in b.f for i in range(1, len(f) - 1)])
        assert np.isfinite(v).all() and np.isfinite(np.array(b.uv, float)).all(), f"{name}: non-finite data in {key}"
        area = np.linalg.norm(np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]]), axis=1) * 0.5
        assert area.min() > 1e-7, f"{name}: {int((area <= 1e-7).sum())} degenerate triangles in {key}"
    cnt = marker_counts(B)
    assert cnt["FLOOR"] >= 6 and cnt["RAMP"] >= 1 and sum(cnt.values()) == len(B.markers) == len({m[0] for m in B.markers}), f"{name}: {cnt}"
    print(f"  [DRY {name}] tris={tris:,} (target {tri_range[0]:,}..{tri_range[1]:,})  X=[{lo[0]:.2f}..{hi[0]:.2f}]  "
          f"Y=[{lo[1]:.2f}..{hi[1]:.2f}]  Z=[{lo[2]:.2f}..{hi[2]:.2f}]  markers {cnt}")
    ex0, ex1, ez0, ez1 = expected_xz
    assert lo[0] <= ex0 + 0.5 and hi[0] >= ex1 - 0.5 and lo[2] <= ez0 + 0.5 and hi[2] >= ez1 - 0.5, f"{name}: footprint coverage"
    assert tri_range[0] <= tris <= tri_range[1], f"{name}: triangle count {tris} outside {tri_range}"
    return {"tris": tris, "worst_peak": "n/a (dry run)", "boxes": cnt["BOX"], **{k.lower(): v for k, v in cnt.items()}}


# =============================================================================
# 3. PURE-NUMPY 2048x2048 PBR TEXTURE & TYPOGRAPHY ENGINE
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
    """Bilinear tileable upsample from square m x m to n x n."""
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


def ensure_min_peak(rgb, min_val: float = 0.86):
    """Guarantee dark tiling textures include realistic mineral flecks >= min_val so peak RGB >= 218."""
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


def raster(shape, tris, ss: int = 2):
    """Anti-aliased coverage mask of 2D triangles in pixel coordinates (x right, y down)."""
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
    return raster(shape, [P[list(t)] for t in ts], ss=ss)


def soft_glow(mask, passes: int = 6):
    g = mask.astype(float).copy()
    for _ in range(passes):
        g = (g + np.roll(g, 1, 0) + np.roll(g, -1, 0) + np.roll(g, 1, 1) + np.roll(g, -1, 1)) * 0.2
    return np.clip(g * 2.2, 0.0, 1.0)


def over(img, mask, col255):
    m = np.clip(mask, 0.0, 1.0)[..., None]
    img[:] = img * (1.0 - m) + (np.array(col255, dtype=float) / 255.0) * m


def add_glow(img, mask, col255, strength: float = 1.0):
    m = np.clip(mask, 0.0, 1.0)[..., None] * strength
    img[:] = np.clip(img + (np.array(col255, dtype=float) / 255.0) * m, 0.0, 1.0)


def rect_mask(shape, x0, y0, x1, y1):
    H, W = shape
    m = np.zeros(shape, dtype=float)
    m[max(0, int(y0)):min(H, int(y1)), max(0, int(x0)):min(W, int(x1))] = 1.0
    return m


def disc_mask(shape, cx, cy, rx, ry=None, inner_scale=0.0):
    ry = rx if ry is None else ry
    y, x = np.mgrid[0:shape[0], 0:shape[1]] + 0.5
    d = np.hypot((x - cx) / max(rx, 1e-6), (y - cy) / max(ry, 1e-6))
    outer = np.clip((1.0 - d) * min(rx, ry) + 0.5, 0.0, 1.0)
    if inner_scale > 0.0:
        inner = np.clip((d - inner_scale) * min(rx, ry) + 0.5, 0.0, 1.0)
        return outer * inner
    return outer


def load_packed_image(name: str, arr, noncolor: bool):
    """Blender 5.3 bulletproof disk save -> reload -> pack."""
    p = TMP / f"{name}.png"
    write_png(p, arr)
    im = bpy.data.images.load(str(p))
    im.name = name
    if noncolor:
        im.colorspace_settings.name = "Non-Color"
    im.pack()
    return im


def build_pbr_material(name: str, tex_tuple, prefix: str, emit_strength: float = 1.8):
    """Create Principled BSDF material with Albedo x VertexColor, Normal, ORM, optional Emission."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    L = nt.links.new
    vc = nt.nodes.new("ShaderNodeVertexColor")
    vc.layer_name = "Color"

    if tex_tuple is None:
        # Translucent storefront glass (alpha ~0.35 via vertex color)
        L(vc.outputs["Color"], bsdf.inputs["Base Color"])
        L(vc.outputs["Alpha"], bsdf.inputs["Alpha"])
        bsdf.inputs["Roughness"].default_value = 0.08
        bsdf.inputs["Metallic"].default_value = 0.14
        return m

    def _tex_node(suffix, arr, noncolor):
        tn = nt.nodes.new("ShaderNodeTexImage")
        tn.image = load_packed_image(f"{prefix}_{name}_{suffix}", arr, noncolor)
        return tn

    alb_node = _tex_node("albedo", tex_tuple[0], False)
    mx = nt.nodes.new("ShaderNodeMix")
    mx.data_type = "RGBA"
    mx.blend_type = "MULTIPLY"
    mx.inputs["Factor"].default_value = 1.0
    rgba_in = [s for s in mx.inputs if s.type == "RGBA"]
    rgba_out = [s for s in mx.outputs if s.type == "RGBA"]
    L(alb_node.outputs["Color"], rgba_in[0])
    L(vc.outputs["Color"], rgba_in[1])
    L(rgba_out[0], bsdf.inputs["Base Color"])

    if tex_tuple[0].shape[2] == 4:
        L(alb_node.outputs["Alpha"], bsdf.inputs["Alpha"])

    if tex_tuple[1] is not None:
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nm.inputs["Strength"].default_value = 0.95
        n_node = _tex_node("normal", tex_tuple[1], True)
        L(n_node.outputs["Color"], nm.inputs["Color"])
        L(nm.outputs["Normal"], bsdf.inputs["Normal"])

    orm_node = _tex_node("orm", tex_tuple[2], True)
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    L(orm_node.outputs["Color"], sep.inputs[0])
    L(sep.outputs[1], bsdf.inputs["Roughness"])
    L(sep.outputs[2], bsdf.inputs["Metallic"])

    if len(tex_tuple) > 3 and tex_tuple[3] is not None:
        em_node = _tex_node("emission", tex_tuple[3], False)
        L(em_node.outputs["Color"], bsdf.inputs["Emission Color"])
        bsdf.inputs["Emission Strength"].default_value = emit_strength

    return m


# =============================================================================
# 4. HERO A TEXTURES — NICK'S FAMOUS CONEY ISLAND & RUDY'S BARBERSHOP (2048px)
# =============================================================================

NR_UV = {
    "NICK_BLADE":      (0.01, 0.52, 0.14, 0.99),   # vertical glowing NICK'S blade sign
    "NICK_FASCIA":     (0.16, 0.87, 0.74, 0.98),   # FAMOUS CONEY ISLAND • EST. 1935
    "NICK_TRANSOM":    (0.16, 0.67, 0.74, 0.85),   # 4 glowing neon beer & diner transom signs
    "RUDY_TRANSOM":    (0.16, 0.52, 0.74, 0.65),   # E   S   T   D white transom lettering
    "RUDY_MAIN":       (0.76, 0.73, 0.99, 0.99),   # RUDY'S barbershop window graphic
    "RUDY_FASCIA":     (0.76, 0.58, 0.99, 0.71),   # RUDY'S BARBERSHOP • 3738
    "OPEN_NEON":       (0.76, 0.44, 0.99, 0.56),   # Glowing red OPEN neon sign
    "BARBER_POLE":     (0.01, 0.02, 0.24, 0.48),   # Seamless 45-deg red/white/blue barber stripe
    "NICK_DOOR_CARD":  (0.26, 0.30, 0.42, 0.49),   # NICK'S door menu card + 3746 plaque
    "NICK_EST1935":    (0.26, 0.18, 0.42, 0.28),   # Est. 1935 vestibule glass script
    "RETAIL_3736":     (0.44, 0.38, 0.74, 0.49),   # HAWTHORNE VINTAGE • 3736
    "RETAIL_3734":     (0.44, 0.25, 0.74, 0.36),   # 3734 • ESPRESSO & BAKERY
    "RETAIL_3730":     (0.44, 0.12, 0.74, 0.23),   # BAGDAD BLOCK GOODS • 3730
    "DINER_BACK":      (0.76, 0.18, 0.99, 0.42),   # Lit retro diner menu board & neon strip
    "BARBER_MIRROR":   (0.26, 0.02, 0.42, 0.16),   # Lit barbershop mirror reflection
    "SW_WARM":         (0.45, 0.02, 0.53, 0.09),   # Warm pendant/interior glow
    "SW_RED":          (0.55, 0.02, 0.63, 0.09),   # Crimson neon glow
    "SW_BLUE":         (0.65, 0.02, 0.73, 0.09),   # Cool blue neon glow
    "SW_AMBER":        (0.76, 0.02, 0.84, 0.09),   # Warm amber neon glow
    "SW_WHITE":        (0.86, 0.02, 0.98, 0.09),   # Bright warm-white lamp glow
}


def _uv_px(n: int, r):
    return int(r[0] * n), int(r[2] * n), int((1.0 - r[3]) * n), int((1.0 - r[1]) * n)


def tex_nr_brick():
    """2048x2048 mottled 1925 Portland dark red-brown tapestry brick matching bldg_1S1E01DA-12200-B1.jpg."""
    n = 2048
    rng = np.random.default_rng(1925)
    rows, cols = 32, 10
    rh, cw = n // rows, n // cols
    y, x = np.mgrid[0:n, 0:n]
    r = np.minimum(y // rh, rows - 1)
    xs = (x + (r % 2) * (cw // 2)) % n
    c = np.minimum(xs // cw, cols - 1)

    tone = rng.uniform(0.68, 1.24, (rows, cols))[r, c]
    hue = rng.uniform(0.0, 1.0, (rows, cols))[r, c]
    clinker = (rng.random((rows, cols)) < 0.14)[r, c].astype(float)

    fine = spectral(n, 0.65, 36, seed=101)
    mid = up(spectral(512, 1.6, 2, 48, seed=102), n)
    streak = np.tile(np.convolve(rng.random(n), np.ones(11) / 11.0, "same")[None], (n, 1))

    br_r = (0.37 + 0.11 * hue - 0.13 * clinker) * tone
    br_g = (0.165 + 0.055 * hue - 0.06 * clinker) * tone
    br_b = (0.135 + 0.045 * hue - 0.04 * clinker) * tone
    mod = 0.88 + 0.24 * (fine - 0.5) + 0.16 * (mid - 0.5) - 0.08 * np.clip((streak - 0.55) * 3.0, 0.0, 1.0)
    col = np.dstack([br_r * mod, br_g * mod, br_b * mod])

    dy = np.minimum(y % rh, rh - 1 - (y % rh))
    dx = np.minimum(xs % cw, cw - 1 - (xs % cw))
    edge = np.minimum(dy, dx)
    mortar = np.clip(1.0 - (edge - 2.2) / 3.0, 0.0, 1.0)
    mortar_col = np.dstack([0.46 + 0.12 * (fine - 0.5), 0.43 + 0.11 * (fine - 0.5), 0.39 + 0.10 * (fine - 0.5)])
    col = col * (1.0 - mortar[..., None]) + mortar_col * mortar[..., None]
    col = ensure_min_peak(np.clip(col, 0.0, 1.0), 0.86)

    h = (1.0 - mortar) * (0.65 + 0.22 * fine + 0.15 * mid) - 0.42 * mortar
    norm = normal_from(h, 3.2)
    rough = 0.80 + 0.14 * mortar - 0.10 * (fine - 0.5) + 0.06 * clinker
    ao = 1.0 - 0.28 * mortar
    return col, norm, orm(rough, 0.0, ao)


def tex_nr_terracotta_tile():
    """2048x2048 weathered terracotta Spanish barrel-tile clay texture matching bldg_1S1E01DA-12200-B1.jpg."""
    n = 2048
    rng = np.random.default_rng(1935)
    y, x = np.mgrid[0:n, 0:n]
    flutes = 12
    courses = 4
    ch = n // courses
    fw = n / flutes

    phase = (x % fw) / fw
    barrel = np.sin(phase * math.pi) ** 0.72
    valley = np.clip(1.0 - barrel * 1.45, 0.0, 1.0)

    c_idx = np.minimum(y // ch, courses - 1)
    f_idx = np.minimum((x / fw).astype(int), flutes - 1)
    ly = (y % ch) / ch
    lap_shadow = np.clip(1.0 - ly / 0.085, 0.0, 1.0) * 0.52

    tile_var = rng.uniform(0.84, 1.16, (courses, flutes))[c_idx, f_idx]
    fine = spectral(n, 0.75, 42, seed=111)
    mid = up(spectral(512, 1.6, 2, 36, seed=112), n)
    moss = np.clip((mid - 0.62) * 3.2, 0.0, 1.0) * valley

    r_c = (0.58 * (0.62 + 0.42 * barrel)) * tile_var
    g_c = (0.31 * (0.58 + 0.44 * barrel)) * tile_var
    b_c = (0.25 * (0.56 + 0.44 * barrel)) * tile_var
    col = np.dstack([r_c, g_c, b_c])
    col *= (1.0 - lap_shadow)[..., None]
    col *= (0.90 + 0.20 * (fine - 0.5) + 0.14 * (mid - 0.5))[..., None]
    col = col * (1.0 - 0.45 * moss[..., None]) + np.array([0.20, 0.21, 0.16]) * (0.45 * moss[..., None])
    col = ensure_min_peak(np.clip(col, 0.0, 1.0), 0.86)

    h = barrel * 0.85 + ly * 0.22 + 0.08 * fine - 0.35 * lap_shadow
    norm = normal_from(h, 4.0)
    rough = 0.76 + 0.14 * valley + 0.08 * (1.0 - fine)
    ao = np.clip(0.68 + 0.32 * barrel - 0.25 * lap_shadow, 0.25, 1.0)
    return col, norm, orm(rough, 0.0, ao)


def tex_painted_wood(seed: int = 121):
    """2048x2048 neutral-bright painted wood/wainscot/awning texture (tinted by vertex color)."""
    n = 2048
    fine = spectral(n, 0.7, 48, seed=seed)
    mid = up(spectral(512, 1.5, 2, 32, seed=seed + 1), n)
    grain = np.tile(spectral(512, 1.2, 4, 96, seed=seed + 2)[:, :1], (1, 512))
    grain = up(grain, n)
    a = 0.88 + 0.09 * (fine - 0.5) + 0.09 * (mid - 0.5) + 0.07 * (grain - 0.5)
    col = ensure_min_peak(np.clip(np.dstack([a, a * 0.992, a * 0.978]), 0.0, 1.0), 0.90)
    norm = normal_from(grain * 0.55 + fine * 0.35 + mid * 0.2, 2.2)
    rough = 0.58 + 0.18 * (mid - 0.5) + 0.08 * (fine - 0.5)
    return col, norm, orm(rough, 0.0)


def tex_concrete_roof(seed: int = 131):
    """2048x2048 brushed concrete & tar-gravel roof texture (tinted by vertex color)."""
    n = 2048
    fine = spectral(n, 0.55, 60, seed=seed)
    mid = up(spectral(512, 1.6, 2, 40, seed=seed + 1), n)
    y, x = np.mgrid[0:n, 0:n]
    seam_x = np.clip(1.0 - np.abs((x % 512) - 256) / 3.2, 0.0, 1.0)
    seam_y = np.clip(1.0 - np.abs((y % 512) - 256) / 3.2, 0.0, 1.0)
    seam = np.maximum(seam_x, seam_y)
    a = 0.82 + 0.14 * (fine - 0.5) + 0.18 * (mid - 0.5) - 0.24 * seam
    col = ensure_min_peak(np.clip(np.dstack([a, a * 0.99, a * 0.97]), 0.0, 1.0), 0.88)
    norm = normal_from(fine * 0.5 + mid * 0.4 - seam * 0.7, 2.4)
    rough = 0.86 - 0.10 * (fine - 0.5)
    return col, norm, orm(rough, 0.0, 1.0 - 0.25 * seam)


def tex_metal_brushed(seed: int = 141):
    """1024x1024 neutral brushed architectural metal (tinted by vertex color)."""
    n = 1024
    streak = np.tile(spectral(n, 0.7, 8, seed=seed)[:1], (n, 1))
    mid = spectral(n, 1.3, 3, 40, seed=seed + 1)
    a = 0.90 + 0.10 * (streak - 0.5) + 0.08 * (mid - 0.5)
    col = ensure_min_peak(np.clip(np.dstack([a, a, a]), 0.0, 1.0), 0.92)
    norm = normal_from(streak * 0.6 + mid * 0.3, 1.4)
    rough = 0.38 + 0.18 * (mid - 0.5)
    return col, norm, orm(rough, 0.48)


def tex_nr_signage():
    """2048x2048 Nick's Famous Coney Island & Rudy's Barbershop neon, signage & barber-pole atlas."""
    n = 2048
    rgb = np.full((n, n, 3), 0.06, dtype=float)
    em = np.zeros((n, n, 3), dtype=float)

    def paint_panel(key, bg, fn, emit_bg=0.0):
        x0, x1, y0, y1 = _uv_px(n, NR_UV[key])
        shp = (y1 - y0, x1 - x0)
        p = np.ones(shp + (3,), dtype=float) * (np.array(bg, dtype=float) / 255.0)
        e = p * emit_bg
        fn(p, e, shp)
        rgb[y0:y1, x0:x1] = np.clip(p, 0.0, 1.0)
        em[y0:y1, x0:x1] = np.clip(e, 0.0, 1.0)

    def _blade(p, e, s):
        H, W = s
        bw = 10
        border = rect_mask(s, bw, bw, W - bw, H - bw) - rect_mask(s, bw + 7, bw + 7, W - bw - 7, H - bw - 7)
        over(p, border, (245, 224, 170))
        add_glow(e, border, (255, 210, 130), 0.45)
        chars = ["N", "I", "C", "K", "'", "S"]
        ys = np.linspace(H * 0.12, H * 0.88, len(chars))
        for ch, cy in zip(chars, ys):
            m = text_mask(s, ch, W * 0.5, cy, W * 0.62 if ch != "'" else W * 0.20, H * 0.125, FONT_IMPACT)
            g = soft_glow(m, 6)
            add_glow(p, g, (255, 95, 55), 0.55)
            over(p, m, (255, 248, 228))
            add_glow(e, g, (255, 70, 35), 0.88)
            over(e, m, (255, 244, 215))

    paint_panel("NICK_BLADE", (142, 22, 24), _blade, emit_bg=0.14)

    def _fascia(p, e, s):
        H, W = s
        over(p, rect_mask(s, 14, 14, W - 14, 22), (236, 194, 108))
        over(p, rect_mask(s, 14, H - 22, W - 14, H - 14), (236, 194, 108))
        m1 = text_mask(s, "NICK'S FAMOUS CONEY ISLAND", W * 0.42, H * 0.48, W * 0.72, H * 0.52, FONT_SERIF)
        m2 = text_mask(s, "EST. 1935", W * 0.88, H * 0.50, W * 0.17, H * 0.36, FONT_BOLD)
        over(p, m1, (252, 242, 212))
        over(p, m2, (242, 196, 98))
        add_glow(e, m1, (255, 220, 155), 0.70)
        add_glow(e, m2, (255, 190, 88), 0.65)

    paint_panel("NICK_FASCIA", (128, 20, 24), _fascia, emit_bg=0.06)

    def _transom(p, e, s):
        H, W = s
        c1x, c1y = W * 0.125, H * 0.52
        ring = disc_mask(s, c1x, c1y, H * 0.38, H * 0.38, 0.78)
        fill = disc_mask(s, c1x, c1y, H * 0.30, H * 0.30)
        txt = text_mask(s, "CONEY", c1x, c1y, H * 0.48, H * 0.16, FONT_BOLD)
        over(p, fill, (42, 48, 38))
        over(p, ring, (242, 232, 196))
        over(p, txt, (255, 222, 118))
        add_glow(e, soft_glow(ring, 4), (255, 235, 180), 0.90)
        add_glow(e, txt, (255, 210, 95), 0.95)

        for k, ox in enumerate((-0.055, 0.0, 0.055)):
            bx = W * (0.375 + ox)
            body = rect_mask(s, bx - 22, H * 0.34, bx + 22, H * 0.84)
            neck = rect_mask(s, bx - 8, H * 0.16, bx + 8, H * 0.36)
            lbl = rect_mask(s, bx - 18, H * 0.48, bx + 18, H * 0.68)
            bm = np.maximum(body, neck)
            col_b = (128, 228, 66) if k != 1 else (238, 232, 74)
            over(p, bm, col_b)
            over(p, lbl, (252, 248, 212))
            add_glow(e, soft_glow(bm, 4), col_b, 0.92)
            add_glow(e, lbl, (255, 246, 200), 0.85)

        c3x, c3y = W * 0.625, H * 0.50
        emblem = disc_mask(s, c3x, c3y, H * 0.42, H * 0.24, 0.72)
        t3 = text_mask(s, "DRAFT", c3x, c3y, H * 0.56, H * 0.16, FONT_IMPACT)
        over(p, emblem, (52, 218, 178))
        over(p, t3, (238, 255, 246))
        add_glow(e, soft_glow(emblem, 5), (42, 224, 175), 0.95)
        add_glow(e, t3, (210, 255, 240), 0.90)

        c4x, c4y = W * 0.875, H * 0.50
        crest = disc_mask(s, c4x, c4y, H * 0.38, H * 0.34, 0.80)
        t4 = text_mask(s, "BAR", c4x, c4y - H * 0.05, H * 0.44, H * 0.20, FONT_SERIF)
        t4b = text_mask(s, "1935", c4x, c4y + H * 0.15, H * 0.36, H * 0.12, FONT_BOLD)
        over(p, crest, (250, 214, 152))
        over(p, t4, (255, 118, 72))
        over(p, t4b, (252, 236, 198))
        add_glow(e, soft_glow(crest, 4), (255, 200, 128), 0.85)
        add_glow(e, soft_glow(t4, 4), (255, 92, 48), 0.95)
        add_glow(e, t4b, (255, 230, 185), 0.80)

    paint_panel("NICK_TRANSOM", (22, 20, 18), _transom, emit_bg=0.05)

    def _rudy_transom(p, e, s):
        H, W = s
        for ch, fx in zip(("E", "S", "T", "D"), (0.13, 0.38, 0.62, 0.87)):
            m = text_mask(s, ch, W * fx, H * 0.52, W * 0.10, H * 0.56, FONT_SERIF)
            over(p, m, (248, 246, 240))
            add_glow(e, m, (245, 240, 224), 0.48)

    paint_panel("RUDY_TRANSOM", (26, 25, 24), _rudy_transom, emit_bg=0.08)

    def _rudy_main(p, e, s):
        H, W = s
        m1 = text_mask(s, "RUDY'S", W * 0.50, H * 0.42, W * 0.82, H * 0.28, FONT_IMPACT)
        m2 = text_mask(s, "BARBERSHOP", W * 0.50, H * 0.68, W * 0.72, H * 0.14, FONT_SERIF)
        line = rect_mask(s, W * 0.14, H * 0.56, W * 0.86, H * 0.58)
        over(p, m1, (250, 248, 244))
        over(p, line, (218, 44, 48))
        over(p, m2, (232, 54, 52))
        add_glow(e, m1, (252, 248, 238), 0.70)
        add_glow(e, m2, (255, 68, 56), 0.75)

    paint_panel("RUDY_MAIN", (26, 26, 28), _rudy_main, emit_bg=0.08)

    def _rudy_fascia(p, e, s):
        H, W = s
        over(p, rect_mask(s, 10, 12, W - 10, 18), (220, 44, 48))
        over(p, rect_mask(s, 10, H - 18, W - 10, H - 12), (48, 92, 188))
        m = text_mask(s, "RUDY'S BARBERSHOP", W * 0.50, H * 0.50, W * 0.88, H * 0.46, FONT_BOLD)
        over(p, m, (250, 248, 242))
        add_glow(e, m, (255, 246, 224), 0.62)

    paint_panel("RUDY_FASCIA", (32, 32, 36), _rudy_fascia, emit_bg=0.05)

    def _open_neon(p, e, s):
        H, W = s
        frame = rect_mask(s, 16, 16, W - 16, H - 16) - rect_mask(s, 28, 28, W - 28, H - 28)
        m = text_mask(s, "OPEN", W * 0.50, H * 0.50, W * 0.74, H * 0.56, FONT_IMPACT)
        g = soft_glow(m, 6)
        gf = soft_glow(frame, 4)
        over(p, frame, (96, 196, 255))
        add_glow(p, g, (255, 42, 36), 0.65)
        over(p, m, (255, 228, 220))
        add_glow(e, gf, (68, 178, 255), 0.90)
        add_glow(e, g, (255, 36, 28), 1.0)
        over(e, m, (255, 210, 196))

    paint_panel("OPEN_NEON", (16, 14, 18), _open_neon, emit_bg=0.02)

    def _barber(p, e, s):
        H, W = s
        yy, xx = np.mgrid[0:H, 0:W]
        t = ((xx / W) * 2.0 + (yy / H) * 3.0) % 1.0
        p[:] = np.array([248, 246, 242]) / 255.0
        red_m = (t < 0.28)[..., None]
        blue_m = ((t >= 0.50) & (t < 0.78))[..., None]
        p[:] = np.where(red_m, np.array([216, 32, 38]) / 255.0, p)
        p[:] = np.where(blue_m, np.array([32, 74, 178]) / 255.0, p)
        e[:] = p * 0.45

    paint_panel("BARBER_POLE", (245, 245, 245), _barber, emit_bg=0.0)

    def _door_card(p, e, s):
        H, W = s
        over(p, rect_mask(s, 14, 14, W - 14, H - 14), (244, 236, 218))
        over(p, rect_mask(s, 22, 22, W - 22, H - 22), (144, 26, 28))
        over(p, rect_mask(s, 30, 30, W - 30, H - 30), (246, 240, 224))
        m1 = text_mask(s, "NICK'S", W * 0.50, H * 0.34, W * 0.70, H * 0.24, FONT_SERIF)
        m2 = text_mask(s, "CONEY ISLAND", W * 0.50, H * 0.56, W * 0.72, H * 0.11, FONT_BOLD)
        m3 = text_mask(s, "3746", W * 0.50, H * 0.78, W * 0.46, H * 0.16, FONT_IMPACT)
        over(p, m1, (148, 22, 26))
        over(p, m2, (42, 34, 30))
        over(p, m3, (148, 22, 26))
        e[:] = p * 0.35

    paint_panel("NICK_DOOR_CARD", (120, 22, 24), _door_card, emit_bg=0.0)

    def _est1935(p, e, s):
        H, W = s
        m = text_mask(s, "Est. 1935", W * 0.50, H * 0.50, W * 0.80, H * 0.55, FONT_SERIF)
        over(p, m, (246, 224, 162))
        add_glow(e, m, (255, 216, 138), 0.65)

    paint_panel("NICK_EST1935", (28, 24, 22), _est1935, emit_bg=0.05)

    for key, bg, title, accent in (
        ("RETAIL_3736", (34, 62, 48), "HAWTHORNE VINTAGE  •  3736", (242, 224, 172)),
        ("RETAIL_3734", (52, 36, 30), "3734  •  ESPRESSO & BAKERY", (250, 232, 198)),
        ("RETAIL_3730", (82, 28, 36), "BAGDAD BLOCK GOODS  •  3730", (248, 236, 206)),
    ):
        def _mk(t=title, ac=accent):
            def _fn(p, e, s):
                H, W = s
                over(p, rect_mask(s, 10, 12, W - 10, 17), ac)
                over(p, rect_mask(s, 10, H - 17, W - 10, H - 12), ac)
                m = text_mask(s, t, W * 0.50, H * 0.50, W * 0.88, H * 0.44, FONT_BOLD)
                over(p, m, ac)
                add_glow(e, m, ac, 0.45)
            return _fn
        paint_panel(key, bg, _mk(), emit_bg=0.04)

    def _diner_back(p, e, s):
        H, W = s
        over(p, rect_mask(s, 18, 18, W - 18, H * 0.52), (34, 24, 22))
        over(p, rect_mask(s, 26, 26, W - 26, H * 0.48), (242, 224, 176))
        m1 = text_mask(s, "CONEYS  •  BURGERS  •  BEER", W * 0.50, H * 0.24, W * 0.82, H * 0.14, FONT_BOLD)
        over(p, m1, (148, 26, 28))
        bar = rect_mask(s, 24, H * 0.62, W - 24, H * 0.67)
        over(p, bar, (255, 198, 96))
        e[:] = p * 0.58
        add_glow(e, soft_glow(bar, 4), (255, 175, 72), 0.90)

    paint_panel("DINER_BACK", (102, 54, 34), _diner_back, emit_bg=0.22)

    def _barber_mirror(p, e, s):
        H, W = s
        gy = np.linspace(0.0, 1.0, H)[:, None]
        p[:] = (np.array([0.86, 0.80, 0.68]) * (1.0 - 0.35 * gy)[..., None])
        over(p, rect_mask(s, 0, 0, W, 16), (255, 244, 212))
        e[:] = p * 0.55

    paint_panel("BARBER_MIRROR", (215, 200, 176), _barber_mirror, emit_bg=0.0)

    for key, col in (
        ("SW_WARM", (255, 218, 148)),
        ("SW_RED", (255, 48, 42)),
        ("SW_BLUE", (72, 186, 255)),
        ("SW_AMBER", (255, 168, 56)),
        ("SW_WHITE", (255, 248, 232)),
    ):
        paint_panel(key, col, lambda p, e, s: None, emit_bg=1.0)

    return rgb, None, orm(np.full((512, 512), 0.32), 0.05), em


# =============================================================================
# 5. HERO B TEXTURES — HAWTHORNE GAME EXCHANGE (2048px)
# =============================================================================

GE_UV = {
    "OVAL_SIGN":       (0.01, 0.64, 0.54, 0.99),   # Giant Orange Oval HAWTHORNE GAME EXCHANGE
    "MURAL_36TH":      (0.01, 0.02, 0.54, 0.62),   # Vibrant retro pixel/pop-art gaming mural!
    "GAME_INTERIOR":   (0.56, 0.56, 0.99, 0.99),   # Colorful retro game box shelves + CRT screens
    "OPEN_NEON":       (0.56, 0.42, 0.78, 0.54),   # Glowing red OPEN neon sign
    "DOOR_DECALS":     (0.80, 0.42, 0.99, 0.54),   # Entry door hours & trade-in decals + 1428
    "CRT_SCREEN_1":    (0.56, 0.25, 0.77, 0.40),   # Glowing retro platformer CRT screen
    "CRT_SCREEN_2":    (0.79, 0.25, 0.99, 0.40),   # Glowing retro space-shooter CRT screen
    "EAST_3619":       (0.56, 0.14, 0.77, 0.23),   # 3619 SE HAWTHORNE fascia
    "EAST_3621":       (0.79, 0.14, 0.99, 0.23),   # 3621 BOOKS & VINYL fascia
    "EAST_3623":       (0.56, 0.03, 0.77, 0.12),   # 3623 HAWTHORNE CAFE fascia
    "SW_WARM":         (0.79, 0.03, 0.85, 0.11),   # Warm interior fluorescent
    "SW_COOL":         (0.86, 0.03, 0.92, 0.11),   # Cool white fluorescent
    "SW_ORANGE":       (0.93, 0.03, 0.99, 0.11),   # Orange neon accent
}


def tex_ge_white_siding():
    """2048x2048 crisp white vertical-grooved T1-11 siding matching haw_08_36th_north.jpg."""
    n = 2048
    y, x = np.mgrid[0:n, 0:n]
    grooves = 16
    gw = n // grooves
    gx = x % gw
    groove = np.clip(1.0 - np.abs(gx - gw * 0.5) / 5.5, 0.0, 1.0)
    fine = spectral(n, 0.7, 45, seed=201)
    mid = up(spectral(512, 1.6, 2, 36, seed=202), n)
    vgrain = np.tile(spectral(512, 1.1, 4, 80, seed=203)[:1], (512, 1))
    vgrain = up(vgrain, n)

    base = 0.93 + 0.05 * (fine - 0.5) + 0.06 * (mid - 0.5) + 0.04 * (vgrain - 0.5)
    base *= (1.0 - 0.34 * groove)
    col = ensure_min_peak(np.clip(np.dstack([base, base * 0.995, base * 0.985]), 0.0, 1.0), 0.92)
    h = 0.75 + 0.12 * vgrain + 0.08 * fine - 0.65 * groove
    norm = normal_from(h, 3.4)
    rough = 0.62 + 0.18 * groove + 0.10 * (mid - 0.5)
    ao = 1.0 - 0.35 * groove
    return col, norm, orm(rough, 0.0, ao)


def tex_ge_dark_mansard():
    """2048x2048 dark charcoal vertical-ribbed shingled mansard matching haw_08_36th_north.jpg."""
    n = 2048
    rng = np.random.default_rng(1956)
    y, x = np.mgrid[0:n, 0:n]
    ribs = 24
    courses = 10
    rw = n / ribs
    ch = n // courses

    rx = (x % rw) / rw
    rib = np.clip(1.0 - np.abs(rx - 0.5) / 0.14, 0.0, 1.0)
    cy = (y % ch) / ch
    lap = np.clip(1.0 - cy / 0.08, 0.0, 1.0)

    c_idx = np.minimum(y // ch, courses - 1)
    r_idx = np.minimum((x / rw).astype(int), ribs - 1)
    tvar = rng.uniform(0.86, 1.14, (courses, ribs))[c_idx, r_idx]
    fine = spectral(n, 0.45, 70, seed=211)
    mid = up(spectral(512, 1.6, 2, 40, seed=212), n)

    val = (0.245 + 0.045 * rib - 0.08 * lap) * tvar
    val += 0.055 * (fine - 0.5) + 0.045 * (mid - 0.5)
    col = np.dstack([val * 1.02, val * 1.00, val * 0.99])
    col = ensure_min_peak(np.clip(col, 0.0, 1.0), 0.85)

    h = 0.45 + 0.48 * rib + 0.22 * cy + 0.16 * fine - 0.32 * lap
    norm = normal_from(h, 3.6)
    rough = 0.84 - 0.10 * rib + 0.08 * (1.0 - fine)
    ao = np.clip(0.80 + 0.20 * rib - 0.26 * lap, 0.35, 1.0)
    return col, norm, orm(rough, 0.08, ao)


def tex_ge_brick_masonry():
    """2048x2048 1956 mid-century Roman brick & painted masonry for eastern Hawthorne bays."""
    n = 2048
    rng = np.random.default_rng(1957)
    rows, cols = 36, 8
    rh, cw = n // rows, n // cols
    y, x = np.mgrid[0:n, 0:n]
    r = np.minimum(y // rh, rows - 1)
    xs = (x + (r % 2) * (cw // 2)) % n
    c = np.minimum(xs // cw, cols - 1)
    tone = rng.uniform(0.84, 1.14, (rows, cols))[r, c]
    fine = spectral(n, 0.65, 42, seed=221)
    mid = up(spectral(512, 1.6, 2, 36, seed=222), n)

    dy = np.minimum(y % rh, rh - 1 - (y % rh))
    dx = np.minimum(xs % cw, cw - 1 - (xs % cw))
    mortar = np.clip(1.0 - (np.minimum(dy, dx) - 2.0) / 2.8, 0.0, 1.0)

    a = 0.84 * tone * (0.90 + 0.18 * (fine - 0.5) + 0.14 * (mid - 0.5))
    a = a * (1.0 - mortar) + (0.68 + 0.10 * (fine - 0.5)) * mortar
    col = ensure_min_peak(np.clip(np.dstack([a, a * 0.985, a * 0.96]), 0.0, 1.0), 0.88)
    h = (1.0 - mortar) * (0.70 + 0.20 * fine) - 0.40 * mortar
    return col, normal_from(h, 2.8), orm(0.84 + 0.10 * mortar, 0.0, 1.0 - 0.22 * mortar)


def tex_ge_art_signage():
    """2048x2048 Hawthorne Game Exchange Giant Orange Oval sign, 36th Ave retro gaming mural & CRT atlas."""
    n = 2048
    rgb = np.full((n, n, 3), 0.06, dtype=float)
    em = np.zeros((n, n, 3), dtype=float)

    def paint_panel(key, bg, fn, emit_bg=0.0):
        x0, x1, y0, y1 = _uv_px(n, GE_UV[key])
        shp = (y1 - y0, x1 - x0)
        p = np.ones(shp + (3,), dtype=float) * (np.array(bg, dtype=float) / 255.0)
        e = p * emit_bg
        fn(p, e, shp)
        rgb[y0:y1, x0:x1] = np.clip(p, 0.0, 1.0)
        em[y0:y1, x0:x1] = np.clip(e, 0.0, 1.0)

    # 1. SIGNATURE GIANT ORANGE OVAL SIGN (#F06E28) with bright sky-blue/turquoise rim & horizontal band!
    def _oval_sign(p, e, s):
        H, W = s
        cx, cy = W * 0.50, H * 0.50
        rx, ry = W * 0.485, H * 0.475
        outer = disc_mask(s, cx, cy, rx, ry)
        inner = disc_mask(s, cx, cy, rx * 0.935, ry * 0.905)
        over(p, outer, (56, 182, 223))        # #38B6DF sky-blue/turquoise outer border
        over(p, inner, (240, 110, 40))        # #F06E28 signature vibrant orange
        yy, xx = np.mgrid[0:H, 0:W]
        sheen = np.clip(1.0 - ((xx - cx) / rx) ** 2 * 0.35 - ((yy - cy * 0.85) / ry) ** 2 * 0.35, 0.72, 1.08)
        p[:] = np.clip(p * sheen[..., None], 0.0, 1.0)

        band = rect_mask(s, 0, H * 0.42, W, H * 0.62) * inner
        band_hi = rect_mask(s, 0, H * 0.42, W, H * 0.445) * inner
        band_lo = rect_mask(s, 0, H * 0.595, W, H * 0.62) * inner
        over(p, band, (44, 174, 218))
        over(p, band_hi, (124, 220, 246))
        over(p, band_lo, (26, 122, 166))

        sh1 = text_mask(s, "HAWTHORNE", cx + 4, H * 0.415 + 4, W * 0.74, H * 0.17, FONT_IMPACT)
        t1 = text_mask(s, "HAWTHORNE", cx, H * 0.415, W * 0.74, H * 0.17, FONT_IMPACT)
        sh2 = text_mask(s, "GAME EXCHANGE", cx + 3, H * 0.545 + 3, W * 0.76, H * 0.115, FONT_BOLD)
        t2 = text_mask(s, "GAME EXCHANGE", cx, H * 0.545, W * 0.76, H * 0.115, FONT_BOLD)
        over(p, sh1, (38, 42, 54))
        over(p, t1, (248, 250, 252))
        over(p, sh2, (24, 52, 74))
        over(p, t2, (255, 244, 214))

        e[:] = p * (0.34 * outer[..., None])
        add_glow(e, t1, (255, 252, 242), 0.55)
        add_glow(e, t2, (255, 240, 200), 0.50)

    paint_panel("OVAL_SIGN", (240, 110, 40), _oval_sign, emit_bg=0.0)

    # 2. VIBRANT COLORFUL RETRO VIDEO-GAME MURAL (WEST SE 36th AVE WALL — haw_08_36th_north.jpg!)
    def _mural(p, e, s):
        H, W = s
        yy, xx = np.mgrid[0:H, 0:W]
        u = xx / float(W)
        v = yy / float(H)

        wave1 = 0.52 + 0.16 * np.sin(u * 9.5) + 0.07 * np.cos(u * 21.0)
        wave2 = 0.72 + 0.12 * np.cos(u * 7.2 + 1.1)
        p[:] = np.array([26, 22, 52]) / 255.0
        over(p, (v > wave1).astype(float), (168, 46, 174))
        over(p, (v > wave2).astype(float), (214, 56, 146))
        ang = np.arctan2(v - 0.55, u - 0.45)
        rays = (np.sin(ang * 12.0) > 0.35).astype(float) * (v < wave1).astype(float) * 0.55
        over(p, rays, (36, 178, 208))

        sun_o = disc_mask(s, W * 0.62, H * 0.44, W * 0.20, H * 0.32)
        sun_i = disc_mask(s, W * 0.62, H * 0.44, W * 0.175, H * 0.28)
        over(p, sun_o, (22, 18, 34))
        over(p, sun_i, (248, 212, 46))

        hero_o = disc_mask(s, W * 0.24, H * 0.46, W * 0.15, H * 0.26)
        hero_i = disc_mask(s, W * 0.24, H * 0.46, W * 0.13, H * 0.23)
        visor = rect_mask(s, W * 0.17, H * 0.36, W * 0.33, H * 0.47) * hero_i
        over(p, hero_o, (20, 18, 30))
        over(p, hero_i, (44, 208, 224))
        over(p, visor, (246, 108, 38))
        over(p, rect_mask(s, W * 0.19, H * 0.38, W * 0.24, H * 0.41), (255, 248, 220))

        ctrl_o = rect_mask(s, W * 0.34, H * 0.56, W * 0.72, H * 0.84)
        ctrl_i = rect_mask(s, W * 0.355, H * 0.58, W * 0.705, H * 0.82)
        over(p, ctrl_o, (20, 20, 26))
        over(p, ctrl_i, (224, 226, 232))
        over(p, rect_mask(s, W * 0.37, H * 0.62, W * 0.69, H * 0.80), (48, 50, 62))
        over(p, rect_mask(s, W * 0.41, H * 0.65, W * 0.45, H * 0.77), (26, 26, 32))
        over(p, rect_mask(s, W * 0.385, H * 0.685, W * 0.475, H * 0.735), (26, 26, 32))
        over(p, rect_mask(s, W * 0.42, H * 0.66, W * 0.44, H * 0.76), (52, 214, 232))
        over(p, rect_mask(s, W * 0.395, H * 0.695, W * 0.465, H * 0.725), (52, 214, 232))
        for bx in (W * 0.58, W * 0.645):
            over(p, disc_mask(s, bx, H * 0.71, 30, 30), (242, 240, 232))
            over(p, disc_mask(s, bx, H * 0.71, 22, 22), (236, 46, 52))

        rng = np.random.default_rng(1428)
        palette = [
            (250, 216, 42), (48, 218, 232), (244, 98, 42),
            (112, 224, 68), (228, 62, 168), (248, 246, 240),
        ]
        for _ in range(42):
            px = int(rng.uniform(0.03, 0.93) * W)
            py = int(rng.uniform(0.05, 0.90) * H)
            sz = int(rng.uniform(22, 54))
            col_b = palette[int(rng.integers(len(palette)))]
            over(p, rect_mask(s, px - 5, py - 5, px + sz + 5, py + sz + 5), (20, 18, 30))
            over(p, rect_mask(s, px, py, px + sz, py + sz), col_b)
            over(p, rect_mask(s, px + 5, py + 5, px + sz // 3, py + sz // 3), (255, 252, 242))

        gx0, gy0, step = int(W * 0.77), int(H * 0.14), 18
        sprite = [
            "00111100",
            "01111110",
            "11011011",
            "11111111",
            "11111111",
            "10111101",
            "10100101",
        ]
        for r_i, row in enumerate(sprite):
            for c_i, ch in enumerate(row):
                if ch == "1":
                    over(p, rect_mask(s, gx0 + c_i * step - 2, gy0 + r_i * step - 2,
                                      gx0 + (c_i + 1) * step + 2, gy0 + (r_i + 1) * step + 2), (18, 16, 26))
                    over(p, rect_mask(s, gx0 + c_i * step, gy0 + r_i * step,
                                      gx0 + (c_i + 1) * step, gy0 + (r_i + 1) * step), (112, 232, 74))

        groove = np.clip(1.0 - np.abs((xx % 46) - 23) / 3.0, 0.0, 1.0)
        p[:] *= (1.0 - 0.18 * groove[..., None])
        e[:] = 0.0

    paint_panel("MURAL_36TH", (24, 22, 46), _mural, emit_bg=0.0)

    def _game_interior(p, e, s):
        H, W = s
        rng = np.random.default_rng(3615)
        p[:] = np.array([228, 224, 214]) / 255.0
        box_cols = [
            (224, 48, 42), (42, 118, 214), (242, 188, 40), (54, 178, 86),
            (158, 62, 188), (242, 112, 42), (44, 186, 206), (236, 232, 220),
            (48, 52, 68),
        ]
        n_rows = 6
        rh = H // n_rows
        for r_i in range(n_rows):
            ry0 = r_i * rh + 14
            ry1 = (r_i + 1) * rh - 14
            over(p, rect_mask(s, 0, ry1, W, ry1 + 10), (74, 72, 78))
            ux = 10
            while ux < W - 20:
                bw = int(rng.integers(24, 52))
                bh = int(rng.uniform(0.70, 0.96) * (ry1 - ry0))
                col_c = box_cols[int(rng.integers(len(box_cols)))]
                over(p, rect_mask(s, ux, ry1 - bh, min(W - 4, ux + bw - 3), ry1), col_c)
                over(p, rect_mask(s, ux + 4, ry1 - bh + 8, min(W - 8, ux + bw - 7), ry1 - bh + 22), (250, 248, 240))
                ux += bw
        e[:] = p * 0.48

    paint_panel("GAME_INTERIOR", (220, 216, 206), _game_interior, emit_bg=0.0)

    def _open_neon(p, e, s):
        H, W = s
        frame = rect_mask(s, 14, 14, W - 14, H - 14) - rect_mask(s, 24, 24, W - 24, H - 24)
        m = text_mask(s, "OPEN", W * 0.50, H * 0.50, W * 0.78, H * 0.58, FONT_IMPACT)
        g = soft_glow(m, 6)
        over(p, frame, (62, 188, 242))
        add_glow(p, g, (255, 36, 32), 0.70)
        over(p, m, (255, 224, 216))
        add_glow(e, soft_glow(frame, 4), (48, 178, 245), 0.85)
        add_glow(e, g, (255, 32, 24), 1.0)
        over(e, m, (255, 206, 194))

    paint_panel("OPEN_NEON", (18, 16, 20), _open_neon, emit_bg=0.02)

    def _door_decals(p, e, s):
        H, W = s
        over(p, rect_mask(s, 18, 18, W - 18, H * 0.42), (242, 238, 226))
        m1 = text_mask(s, "1428", W * 0.50, H * 0.30, W * 0.58, H * 0.18, FONT_IMPACT)
        over(p, m1, (26, 28, 32))
        over(p, rect_mask(s, 18, H * 0.50, W - 18, H - 18), (240, 110, 40))
        m2 = text_mask(s, "BUY • SELL • TRADE", W * 0.50, H * 0.72, W * 0.78, H * 0.16, FONT_BOLD)
        over(p, m2, (252, 248, 240))
        e[:] = p * 0.30

    paint_panel("DOOR_DECALS", (26, 28, 32), _door_decals, emit_bg=0.0)

    def _crt1(p, e, s):
        H, W = s
        p[:] = np.array([62, 148, 246]) / 255.0
        over(p, rect_mask(s, 0, H * 0.78, W, H), (56, 192, 68))
        over(p, rect_mask(s, W * 0.18, H * 0.50, W * 0.52, H * 0.59), (218, 108, 42))
        over(p, rect_mask(s, W * 0.60, H * 0.34, W * 0.84, H * 0.43), (248, 206, 48))
        over(p, rect_mask(s, W * 0.28, H * 0.62, W * 0.36, H * 0.78), (238, 44, 48))
        over(p, rect_mask(s, W * 0.14, H * 0.14, W * 0.34, H * 0.24), (248, 250, 252))
        p[::4] *= 0.84
        e[:] = p * 0.92

    paint_panel("CRT_SCREEN_1", (48, 128, 224), _crt1, emit_bg=0.0)

    def _crt2(p, e, s):
        H, W = s
        p[:] = np.array([18, 22, 48]) / 255.0
        rng = np.random.default_rng(1988)
        for _ in range(36):
            sx, sy = int(rng.uniform(8, W - 8)), int(rng.uniform(8, H - 8))
            over(p, rect_mask(s, sx, sy, sx + 5, sy + 5), (248, 248, 255))
        for r_i, col_a in enumerate(((246, 72, 168), (52, 224, 232), (124, 238, 72))):
            for c_i in range(6):
                ax = W * (0.14 + c_i * 0.13)
                ay = H * (0.16 + r_i * 0.16)
                over(p, rect_mask(s, ax, ay, ax + 24, ay + 18), col_a)
        over(p, rect_mask(s, W * 0.45, H * 0.80, W * 0.55, H * 0.88), (255, 226, 56))
        over(p, rect_mask(s, W * 0.49, H * 0.56, W * 0.51, H * 0.78), (255, 72, 54))
        p[::4] *= 0.85
        e[:] = p * 0.95

    paint_panel("CRT_SCREEN_2", (18, 22, 48), _crt2, emit_bg=0.0)

    for key, bg, title, fg in (
        ("EAST_3619", (42, 48, 44), "3619  •  HAWTHORNE RECORDS", (246, 236, 204)),
        ("EAST_3621", (68, 44, 34), "3621  •  BOOKS & CURIOS", (250, 238, 212)),
        ("EAST_3623", (38, 54, 64), "3623  •  HAWTHORNE CAFE", (248, 242, 224)),
    ):
        def _mk(t=title, c=fg):
            def _fn(p, e, s):
                H, W = s
                m = text_mask(s, t, W * 0.50, H * 0.50, W * 0.88, H * 0.46, FONT_BOLD)
                over(p, m, c)
                add_glow(e, m, c, 0.48)
            return _fn
        paint_panel(key, bg, _mk(), emit_bg=0.04)

    for key, col in (
        ("SW_WARM", (255, 224, 160)),
        ("SW_COOL", (236, 246, 255)),
        ("SW_ORANGE", (255, 132, 52)),
    ):
        paint_panel(key, col, lambda p, e, s: None, emit_bg=1.0)

    return rgb, None, orm(np.full((512, 512), 0.34), 0.04), em


# =============================================================================
# 6. SHARED MUSEUM-GRADE ARCHITECTURAL PROP HELPERS
# =============================================================================

def add_hvac(B: HeroBuilder, mat_metal: str, x: float, z: float, y: float, sx: float, sz: float, h: float = 1.02):
    """Detailed rooftop RTU with base curb, galvanized body, fan shrouds, fan blades, louvers & duct elbow."""
    B.box(mat_metal, (x, y + 0.10, z), (sx + 0.10, 0.20, sz + 0.10), CHARCOAL, 0.0, "bt")
    B.box(mat_metal, (x, y + 0.20 + h * 0.5, z), (sx, h, sz), GALV, 0.0, "b")
    # Roof cap lip
    B.box(mat_metal, (x, y + 0.22 + h, z), (sx + 0.06, 0.05, sz + 0.06), mul(GALV, 0.92), 0.0, "b")
    n_fans = 2 if max(sx, sz) > 2.2 else 1
    for i in range(n_fans):
        off = (i - (n_fans - 1) * 0.5) * 1.02
        cx, cz = (x + off, z) if sx >= sz else (x, z + off)
        B.cyl(mat_metal, (cx, y + 0.24 + h, cz), (cx, y + 0.42 + h, cz), 0.40, 0.38, 12, CHARCOAL)
        # Internal fan hub + 3 blades
        B.cyl(mat_metal, (cx, y + 0.34 + h, cz), (cx, y + 0.40 + h, cz), 0.09, 0.08, 8, IRON_BLACK)
        for bi in range(3):
            B.box(mat_metal, (cx, y + 0.37 + h, cz), (0.64, 0.02, 0.10), GALV, bi * math.pi / 3.0)
    for k in (0.34, 0.54, 0.74, 0.94):
        B.box(mat_metal, (x, y + k, z + sz * 0.5 + 0.015), (sx * 0.74, 0.07, 0.03), CHARCOAL, 0.0, "nbwe")
        B.box(mat_metal, (x, y + k, z - sz * 0.5 - 0.015), (sx * 0.74, 0.07, 0.03), CHARCOAL, 0.0, "sbwe")
    # Supply/return duct elbow
    B.box(mat_metal, (x + sx * 0.5 + 0.32, y + 0.44, z), (0.64, 0.32, 0.42), GALV)
    B.box(mat_metal, (x + sx * 0.5 + 0.52, y + 0.22, z), (0.28, 0.44, 0.42), GALV, 0.0, "b")


def add_skylight(B: HeroBuilder, mat_metal: str, mat_glass: str, x: float, z: float, y: float, sx: float, sz: float):
    B.box(mat_metal, (x, y + 0.14, z), (sx, 0.28, sz), CHARCOAL, 0.0, "bt")
    hx, hz = sx * 0.48, sz * 0.48
    # Pitched hip skylight dome (4 glass facets + ridge bar)
    B.face(mat_glass, [(x - hx, y + 0.28, z + hz), (x + hx, y + 0.28, z + hz), (x, y + 0.52, z)],
           [(0, 0), (1, 0), (0.5, 1)], GLASS_COOL)
    B.face(mat_glass, [(x + hx, y + 0.28, z + hz), (x + hx, y + 0.28, z - hz), (x, y + 0.52, z)],
           [(0, 0), (1, 0), (0.5, 1)], GLASS_COOL)
    B.face(mat_glass, [(x + hx, y + 0.28, z - hz), (x - hx, y + 0.28, z - hz), (x, y + 0.52, z)],
           [(0, 0), (1, 0), (0.5, 1)], GLASS_COOL)
    B.face(mat_glass, [(x - hx, y + 0.28, z - hz), (x - hx, y + 0.28, z + hz), (x, y + 0.52, z)],
           [(0, 0), (1, 0), (0.5, 1)], GLASS_COOL)


def add_awning(B: HeroBuilder, mat_cloth: str, mat_metal: str, w: Wall, u0: float, u1: float,
               v_top: float, out: float = 1.08, drop: float = 0.64, col1=FOREST_GREEN, col2=CREAM):
    """Sloped striped fabric storefront awning with scalloped valance & curved iron arms."""
    n = max(6, int((u1 - u0) / 0.48))
    for i in range(n):
        a = u0 + (u1 - u0) * i / n
        b = u0 + (u1 - u0) * (i + 1) / n
        c = col1 if (i % 2 == 0) else col2
        B.quad(mat_cloth, [w.p(a, v_top - drop, out), w.p(b, v_top - drop, out),
                           w.p(b, v_top, 0.02), w.p(a, v_top, 0.02)], c)
        B.quad(mat_cloth, [w.p(a, v_top - drop - 0.22, out), w.p(b, v_top - drop - 0.22, out),
                           w.p(b, v_top - drop, out), w.p(a, v_top - drop, out)], mul(c, 0.92))
    B.face(mat_cloth, [w.p(u0, v_top - drop, 0.02), w.p(u0, v_top - drop, out), w.p(u0, v_top, 0.02)],
           [(0, 0), (1, 0), (0, 1)], mul(col1, 0.86))
    B.face(mat_cloth, [w.p(u1, v_top - drop, out), w.p(u1, v_top - drop, 0.02), w.p(u1, v_top, 0.02)],
           [(1, 0), (0, 0), (0, 1)], mul(col1, 0.86))
    for u in (u0 + 0.12, (u0 + u1) * 0.5, u1 - 0.12):
        B.cyl(mat_metal, w.p(u, v_top - drop, out - 0.04), w.p(u, v_top - drop, 0.02), 0.022, 0.022, 6, IRON_BLACK, cap_top=False)
        B.cyl(mat_metal, w.p(u, v_top - drop - 0.30, 0.02), w.p(u, v_top - drop, out * 0.62), 0.018, 0.018, 6, IRON_BLACK, cap_top=False)


def add_wall_lantern(B: HeroBuilder, mat_metal: str, mat_em: str, w: Wall, u: float, v: float, d_wall: float, uv_warm):
    """3D vintage gooseneck wall lantern with backplate, curved arm, shade & glowing bulb."""
    w.b(mat_metal, u - 0.07, u + 0.07, v - 0.12, v + 0.12, d_wall, d_wall + 0.04, IRON_BLACK)
    B.cyl(mat_metal, w.p(u, v + 0.02, d_wall + 0.03), w.p(u, v + 0.14, d_wall + 0.22), 0.018, 0.018, 6, IRON_BLACK, cap_top=False)
    B.cyl(mat_metal, w.p(u, v + 0.14, d_wall + 0.22), w.p(u, v + 0.06, d_wall + 0.26), 0.018, 0.018, 6, IRON_BLACK, cap_top=False)
    # Flared metal shade
    B.cyl(mat_metal, w.p(u, v - 0.04, d_wall + 0.26), w.p(u, v + 0.08, d_wall + 0.26), 0.14, 0.045, 8, DARK_BRONZE)
    B.sphere(mat_em, w.p(u, v - 0.07, d_wall + 0.26), 0.065, seg_u=6, seg_v=4, col=WHITE, uv_box=uv_warm)


def add_pendant_globe(B: HeroBuilder, mat_metal: str, mat_em: str, pos, cord_top_y: float,
                      r: float, uv_glow):
    x, y, z = pos
    B.cyl(mat_metal, (x, y + r * 0.85, z), (x, cord_top_y, z), 0.014, 0.014, 5, IRON_BLACK, cap_top=False)
    B.cyl(mat_metal, (x, y + r * 0.72, z), (x, y + r * 1.05, z), r * 0.42, r * 0.22, 6, BRASS)
    B.sphere(mat_em, (x, y, z), r, seg_u=8, seg_v=5, col=WHITE, uv_box=uv_glow)


def add_conduit_and_meter(B: HeroBuilder, mat_metal: str, w: Wall, u: float, fl: float, top_y: float):
    """Rear wall electrical meter box + vertical galvanized conduit."""
    w.b(mat_metal, u - 0.18, u + 0.18, fl + 1.15, fl + 1.72, 0.0, 0.14, GALV)
    B.cyl(mat_metal, w.p(u, fl + 1.42, 0.14), w.p(u, fl + 1.42, 0.22), 0.09, 0.09, 10, CHARCOAL)
    B.cyl(mat_metal, w.p(u, fl + 1.72, 0.06), w.p(u, top_y - 0.25, 0.06), 0.025, 0.025, 6, GALV, cap_top=False)
    B.cyl(mat_metal, w.p(u - 0.12, fl + 0.10, 0.06), w.p(u - 0.12, fl + 1.15, 0.06), 0.022, 0.022, 6, GALV, cap_top=False)


# =============================================================================
# 7. HERO A BUILDER — NICK'S FAMOUS CONEY ISLAND & RUDY'S BARBERSHOP
#    1S1E01DA-12200-B1  |  3730-3746 SE Hawthorne Blvd
# =============================================================================

def build_nicks_and_rudys():
    """Build Nick's Famous Coney Island & Rudy's Barbershop and export v16_hero_nicks_rudys.glb."""
    print("\n=== Building HERO A: Nick's Famous Coney Island & Rudy's Barbershop (1S1E01DA-12200-B1) ===")
    if not DRY:
        bpy.ops.wm.read_factory_settings(use_empty=True)

    uv_scale = {
        "NR_Brick": 1.0 / 2.4,
        "NR_TerracottaTile": 1.0 / 2.6,
        "NR_WoodTrim": 1.0 / 2.0,
        "NR_RoofConcrete": 1.0 / 3.2,
        "NR_Metal": 1.0 / 1.8,
        "NR_Signage": 1.0,
        "NR_Glass": 1.0,
    }
    B = HeroBuilder(uv_scale, seed=3746)

    # Exact surveyed bounds: X=[-230.34..-178.42], Z=[-147.47..-114.06], DEM_y ~ 49.18, MAX_HEIGHT = 5.43
    DATUM = 49.18
    FL = DATUM + WALK_LIFT             # 49.32 interior/sidewalk floor datum
    BOT = DATUM - 1.20                 # foundation skirt embedded cleanly into sloped DEM
    HEAD_SF = FL + 3.28                # storefront opening top (52.60)
    EAVE_Y = FL + 3.88                 # mansard eave height (53.20)
    MANSARD_TOP = DATUM + 5.36         # terracotta mansard crest (54.54 -> 5.36m above DEM, <= 5.43m)
    ROOF_Y = DATUM + 4.42              # flat tar-and-gravel roof deck behind parapet
    PARAPET_TOP = DATUM + 4.92         # rear/side brick parapet height

    X_W_MAIN, X_E_MAIN = -228.76, -181.53
    X_W_JOG, X_E_ANNEX = -230.34, -178.42
    Z_N_FRONT = -147.47                # SE Hawthorne Blvd north front
    Z_S_MAIN = -124.60
    Z_S_WING = -114.06
    X_SW_L, X_SW_R = -198.41, -183.25

    # North street front wall: p0=EAST (-181.53) -> p1=WEST (-228.76), outward normal = -Z (NORTH into Hawthorne!)
    w_front = Wall(B, (X_E_MAIN, Z_N_FRONT), (X_W_MAIN, Z_N_FRONT))

    # --- 1. CONTINUOUS 1925 MOTTLED RED-BROWN BRICK FACADE & CORBELLED PIERS ---
    B.set_obj("NR_MainShell")
    bays = [
        (0.85, 8.95, "nicks"),
        (9.85, 18.65, "rudys"),
        (19.55, 28.05, "vintage"),
        (28.95, 37.35, "cafe"),
        (38.25, 46.38, "boutique"),
    ]
    pier_spans = [
        (0.0, 0.85), (8.95, 9.85), (18.65, 19.55),
        (28.05, 28.95), (37.35, 38.25), (46.38, w_front.L),
    ]
    for u0, u1 in pier_spans:
        w_front.b("NR_Brick", u0, u1, BOT, EAVE_Y, -0.30, 0.14, WHITE, top=False, grime=True)
        # Stepped stone plinth base + beveled water-table ledge
        w_front.b("NR_RoofConcrete", u0 - 0.03, u1 + 0.03, BOT, FL + 0.18, 0.0, 0.18, STONE, top=True)
        w_front.b("NR_RoofConcrete", u0 - 0.01, u1 + 0.01, FL + 0.18, FL + 0.24, 0.0, 0.16, mul(STONE, 1.05), top=True)
        # Stepped brick corbel capital right below mansard eaves
        w_front.b("NR_Brick", u0 - 0.04, u1 + 0.04, EAVE_Y - 0.22, EAVE_Y - 0.02, 0.10, 0.20, mul(WHITE, 0.94), bottom=True)
        if u0 > 0.0 and u1 < w_front.L:
            add_wall_lantern(B, "NR_Metal", "NR_Signage", w_front, (u0 + u1) * 0.5, HEAD_SF + 0.24, 0.14, NR_UV["SW_WARM"])

    # Brick frieze & soldier-brick header lintel above all storefronts
    w_front.b("NR_Brick", 0.0, w_front.L, HEAD_SF, EAVE_Y, -0.25, 0.14, WHITE, top=False)
    w_front.b("NR_Brick", 0.0, w_front.L, HEAD_SF, HEAD_SF + 0.22, 0.06, 0.18, mul(WHITE, 0.90), ends=False)

    # --- 2. SCULPTED 4-COURSE 3D TERRACOTTA SPANISH BARREL-TILE MANSARD PARAPET! ---
    B.set_obj("NR_TerracottaMansard")

    def build_mansard_run(w: Wall, u0: float, u1: float, d_eave: float = 0.44, d_top: float = 0.02,
                          n_cols: int = 160, n_courses: int = 4):
        u_rep = (u1 - u0) / 2.6
        # Sloped terracotta backing deck
        B.quad(
            "NR_TerracottaTile",
            [w.p(u0, EAVE_Y, d_eave), w.p(u1, EAVE_Y, d_eave),
             w.p(u1, MANSARD_TOP, d_top), w.p(u0, MANSARD_TOP, d_top)],
            mul(WHITE, 0.85),
            uv=(0.0, 0.0, u_rep, 1.0),
        )
        # Underside eave soffit & dark copper drip fascia
        B.quad(
            "NR_WoodTrim",
            [w.p(u0, EAVE_Y, 0.12), w.p(u1, EAVE_Y, 0.12),
             w.p(u1, EAVE_Y, d_eave), w.p(u0, EAVE_Y, d_eave)],
            DARK_BRONZE,
        )
        w.b("NR_Metal", u0, u1, EAVE_Y - 0.06, EAVE_Y + 0.02, d_eave - 0.04, d_eave + 0.03, DARK_BRONZE, ends=False)
        w.b("NR_Metal", u0 - 0.04, u1 + 0.04, MANSARD_TOP - 0.02, MANSARD_TOP + 0.08, d_top - 0.34, d_top + 0.08, DARK_BRONZE)
        B.quad(
            "NR_Brick",
            [w.p(u1, ROOF_Y, d_top - 0.30), w.p(u0, ROOF_Y, d_top - 0.30),
             w.p(u0, MANSARD_TOP, d_top - 0.30), w.p(u1, MANSARD_TOP, d_top - 0.30)],
            REAR_BRICK,
        )

        # Sculpted 4-course overlapping curved 3D Spanish barrel tiles!
        # Each tile has a 3-facet smooth arch + eave mouth shadow cap (8 tris per tile)
        pitch = (u1 - u0) / n_cols
        rw = pitch * 0.38
        rh = 0.064
        prof = [(-rw, 0.0), (-rw * 0.46, rh * 0.88), (rw * 0.46, rh * 0.88), (rw, 0.0)]
        for c_i in range(n_courses):
            f0 = c_i / n_courses
            f1 = (c_i + 1) / n_courses
            vb = EAVE_Y + (MANSARD_TOP - EAVE_Y) * f0
            vt = EAVE_Y + (MANSARD_TOP - EAVE_Y) * f1
            # Overlapping shingle step: lower lip projects +0.022 m proud of upper tail
            db = d_eave + (d_top - d_eave) * f0 + 0.022
            dt = d_eave + (d_top - d_eave) * f1
            for i in range(n_cols):
                uc = u0 + pitch * (i + 0.5)
                # Subtle natural clay hue/brightness variation per tile
                tv = 0.90 + 0.18 * (((i * 37 + c_i * 19) % 11) / 10.0)
                col_t = mul(WHITE, tv)
                uv_u0 = (i % 12) / 12.0
                uv_u1 = uv_u0 + 0.075
                uv_v0 = f0
                uv_v1 = f1
                for fi in range(3):
                    xa, dza = prof[fi]
                    xb, dzb = prof[fi + 1]
                    sh = 1.04 if fi == 1 else (0.96 if fi == 0 else 0.86)
                    B.quad(
                        "NR_TerracottaTile",
                        [w.p(uc + xa, vb, db + dza), w.p(uc + xb, vb, db + dzb),
                         w.p(uc + xb, vt, dt + dzb), w.p(uc + xa, vt, dt + dza)],
                        mul(col_t, sh),
                        uv=(uv_u0, uv_v0, uv_u1, uv_v1),
                        smooth=True,
                    )
                # Barrel-tile eave mouth cap (dark clay underside shadow)
                B.quad(
                    "NR_TerracottaTile",
                    [w.p(uc + prof[0][0], vb, db), w.p(uc + prof[3][0], vb, db),
                     w.p(uc + prof[2][0], vb, db + prof[2][1]), w.p(uc + prof[1][0], vb, db + prof[1][1])],
                    mul(WHITE, 0.52),
                    uv=(uv_u0, 0.01, uv_u1, 0.06),
                )

    build_mansard_run(w_front, -0.06, w_front.L + 0.06, d_eave=0.44, d_top=0.02, n_cols=132, n_courses=4)
    w_east_ret = Wall(B, (X_E_MAIN, Z_N_FRONT + 2.4), (X_E_MAIN, Z_N_FRONT))
    build_mansard_run(w_east_ret, 0.0, 2.42, d_eave=0.38, d_top=0.02, n_cols=7, n_courses=4)
    w_west_ret = Wall(B, (X_W_MAIN, Z_N_FRONT), (X_W_MAIN, Z_N_FRONT + 2.4))
    build_mansard_run(w_west_ret, -0.02, 2.40, d_eave=0.38, d_top=0.02, n_cols=7, n_courses=4)

    # --- 3. HERO BAY 0: NICK'S FAMOUS CONEY ISLAND (3746 SE HAWTHORNE) ---
    B.set_obj("NR_NicksConey")
    nu0, nu1 = bays[0][0], bays[0][1]
    nm = (nu0 + nu1) * 0.50
    trans_y = FL + 2.46
    bulk_y = FL + 0.52
    vest_d = -0.88
    door_hw = 0.56

    w_front.b("NR_Metal", nu0, nu0 + 0.09, FL, HEAD_SF, -0.18, 0.06, IRON_BLACK, top=False)
    w_front.b("NR_Metal", nu1 - 0.09, nu1, FL, HEAD_SF, -0.18, 0.06, IRON_BLACK, top=False)
    w_front.b("NR_Metal", nu0, nu1, HEAD_SF - 0.09, HEAD_SF, -0.18, 0.06, IRON_BLACK, ends=False)
    # Crimson-red horizontal header beam (exact match to photo!)
    w_front.b("NR_WoodTrim", nu0 + 0.09, nu1 - 0.09, trans_y - 0.08, trans_y + 0.08, -0.16, 0.08, CRIMSON, ends=False)
    # Fascia header plaque: "NICK'S FAMOUS CONEY ISLAND • EST. 1935"
    w_front.b("NR_Metal", nu0 + 0.25, nu1 - 0.25, HEAD_SF + 0.14, EAVE_Y - 0.06, 0.13, 0.21, IRON_BLACK)
    w_front.q("NR_Signage", nu0 + 0.30, nu1 - 0.30, HEAD_SF + 0.17, EAVE_Y - 0.09, 0.215, WHITE, NR_UV["NICK_FASCIA"])

    # Upper 4-pane transom with glowing neon beer & diner signs
    w_front.q("NR_Signage", nu0 + 0.10, nu1 - 0.10, trans_y + 0.08, HEAD_SF - 0.09, -0.12, WHITE, NR_UV["NICK_TRANSOM"])
    w_front.q("NR_Glass", nu0 + 0.09, nu1 - 0.09, trans_y + 0.08, HEAD_SF - 0.09, -0.02, GLASS_DARK)
    for k in range(1, 4):
        um = nu0 + (nu1 - nu0) * k / 4.0
        w_front.b("NR_Metal", um - 0.035, um + 0.035, trans_y + 0.08, HEAD_SF - 0.09, -0.10, 0.05, IRON_BLACK, top=False)

    splay_L_out, splay_R_out = nm - 1.32, nm + 1.32
    splay_L_in, splay_R_in = nm - door_hw, nm + door_hw

    # Vestibule floor: the Hawthorne sidewalk stands above FL here, so the terrazzo slopes from the sidewalk edge down
    # to the threshold instead of leaving a lip (level at FL + 0.01 wherever the threshold is not below the sidewalk).
    sw_nick = sidewalk_at(w_front, splay_L_out, splay_R_out, 0.05)
    mouth_y = sw_nick if FL - sw_nick < -0.02 else FL + 0.01
    B.quad("NR_RoofConcrete", [w_front.p(splay_L_out, mouth_y, 0.02), w_front.p(splay_R_out, mouth_y, 0.02),
                               w_front.p(splay_R_in, FL + 0.01, vest_d), w_front.p(splay_L_in, FL + 0.01, vest_d)], STONE)
    nr_carves = [(nm - 1.07, nm + 1.07, 0.29), (nm - 0.81, nm + 0.81, 0.59), (nm - door_hw, nm + door_hw, -(vest_d + 0.02))]
    nr_alcoves = [(splay_L_in, splay_R_in, vest_d + 0.02, "Nick's 3746 vestibule", (splay_L_out, splay_R_out), False)]
    B.quad("NR_WoodTrim", [w_front.p(splay_L_in, trans_y - 0.08, vest_d), w_front.p(splay_R_in, trans_y - 0.08, vest_d),
                           w_front.p(splay_R_out, trans_y - 0.08, 0.02), w_front.p(splay_L_out, trans_y - 0.08, 0.02)], CRIMSON_DARK)

    for a, b_u in ((nu0 + 0.09, splay_L_out), (splay_R_out, nu1 - 0.09)):
        w_front.b("NR_WoodTrim", a, b_u, BOT, bulk_y, -0.18, 0.05, CRIMSON, top=True)
        w_front.b("NR_Metal", a, b_u, bulk_y, bulk_y + 0.04, -0.08, 0.06, IRON_BLACK, ends=False)
        w_front.q("NR_Glass", a, b_u, bulk_y + 0.04, trans_y - 0.08, -0.02, GLASS_DARK)
        um = (a + b_u) * 0.5
        w_front.b("NR_Metal", um - 0.028, um + 0.028, bulk_y, trans_y - 0.08, -0.06, 0.04, IRON_BLACK, top=False)

    for (ua, da), (ub, db), show_est in (
        ((splay_L_out, -0.02), (splay_L_in, vest_d), True),
        ((splay_R_in, vest_d), (splay_R_out, -0.02), False),
    ):
        B.quad("NR_WoodTrim", [w_front.p(ua, BOT, da), w_front.p(ub, BOT, db),
                               w_front.p(ub, bulk_y, db), w_front.p(ua, bulk_y, da)], mul(CRIMSON, 0.92))
        B.quad("NR_Glass", [w_front.p(ua, bulk_y, da), w_front.p(ub, bulk_y, db),
                            w_front.p(ub, trans_y - 0.08, db), w_front.p(ua, trans_y - 0.08, da)], GLASS_DARK)
        for uc, dc in ((ua, da), (ub, db)):
            B.box("NR_Metal", w_front.p(uc, (FL + trans_y) * 0.5, dc), (0.065, trans_y - FL, 0.065), IRON_BLACK)
        if show_est:
            p0 = w_front.p(ua + (ub - ua) * 0.15, bulk_y + 0.12, da + (db - da) * 0.15)
            p1 = w_front.p(ua + (ub - ua) * 0.85, bulk_y + 0.12, da + (db - da) * 0.85)
            p2 = w_front.p(ua + (ub - ua) * 0.85, bulk_y + 0.42, da + (db - da) * 0.85)
            p3 = w_front.p(ua + (ub - ua) * 0.15, bulk_y + 0.42, da + (db - da) * 0.15)
            B.quad("NR_Signage", [p0, p1, p2, p3], WHITE, NR_UV["NICK_EST1935"])

    # Recessed CRIMSON-RED painted wood entry door
    w_front.b("NR_WoodTrim", splay_L_in, splay_R_in, FL, FL + 0.42, vest_d - 0.08, vest_d + 0.02, CRIMSON)
    w_front.b("NR_WoodTrim", splay_L_in, splay_L_in + 0.14, FL, trans_y - 0.08, vest_d - 0.08, vest_d + 0.02, CRIMSON, top=False)
    w_front.b("NR_WoodTrim", splay_R_in - 0.14, splay_R_in, FL, trans_y - 0.08, vest_d - 0.08, vest_d + 0.02, CRIMSON, top=False)
    w_front.b("NR_WoodTrim", splay_L_in, splay_R_in, trans_y - 0.28, trans_y - 0.08, vest_d - 0.08, vest_d + 0.02, CRIMSON)
    w_front.q("NR_Glass", splay_L_in + 0.14, splay_R_in - 0.14, FL + 0.42, trans_y - 0.28, vest_d - 0.02, GLASS_DARK)
    w_front.q("NR_Signage", nm - 0.24, nm + 0.24, FL + 1.18, FL + 1.66, vest_d + 0.015, WHITE, NR_UV["NICK_DOOR_CARD"])
    w_front.b("NR_Metal", splay_L_in + 0.12, splay_R_in - 0.12, FL + 0.02, FL + 0.20, vest_d + 0.01, vest_d + 0.03, BRASS)
    B.cyl("NR_Metal", w_front.p(splay_R_in - 0.10, FL + 0.92, vest_d + 0.06),
          w_front.p(splay_R_in - 0.10, FL + 1.24, vest_d + 0.06), 0.018, 0.018, 8, BRASS)
    # Glowing red OPEN neon sign inside west display pane (matching photo!)
    w_front.q("NR_Signage", splay_R_out + 0.35, splay_R_out + 1.25, FL + 1.72, FL + 2.18, -0.14, WHITE, NR_UV["OPEN_NEON"])
    # Small dark sidewalk cafe table tucked outside Nick's east window (visible in bldg_1S1E01DA-12200-B1.jpg!)
    tp = w_front.p(nu0 + 1.15, FL, 0.62)
    B.cyl("NR_Metal", tp, tp + V(0, 0.04, 0), 0.24, 0.20, 10, IRON_BLACK)
    B.cyl("NR_Metal", tp + V(0, 0.04, 0), tp + V(0, 0.74, 0), 0.032, 0.032, 8, IRON_BLACK)
    B.box("NR_WoodTrim", tp + V(0, 0.76, 0), (0.72, 0.04, 0.72), CHARCOAL)

    # ICONIC PROJECTING VERTICAL GLOWING NEON "NICK'S" BLADE SIGN + STEEL ROOF A-FRAME!
    B.set_obj("NR_NicksBladeSign")
    blade_u = nm
    b_d0 = 0.20
    b_d1 = 1.68
    b_y0 = EAVE_Y - 0.35
    b_y1 = MANSARD_TOP + 0.06
    b_hw = 0.17

    w_front.b("NR_Metal", blade_u - b_hw, blade_u + b_hw, b_y0 + 0.24, b_y1 - 0.24, b_d0, b_d1, CHROME)
    w_front.b("NR_WoodTrim", blade_u - b_hw - 0.025, blade_u + b_hw + 0.025, b_y0, b_y0 + 0.24, b_d0 + 0.06, b_d1 - 0.04, CRIMSON, bottom=True)
    w_front.b("NR_WoodTrim", blade_u - b_hw - 0.025, blade_u + b_hw + 0.025, b_y1 - 0.24, b_y1, b_d0 + 0.06, b_d1 - 0.04, CRIMSON, top=True)
    B.cyl("NR_WoodTrim", w_front.p(blade_u - b_hw - 0.025, b_y0 + 0.12, b_d1 - 0.04),
          w_front.p(blade_u + b_hw + 0.025, b_y0 + 0.12, b_d1 - 0.04), 0.122, 0.122, 14, CRIMSON)
    B.cyl("NR_WoodTrim", w_front.p(blade_u - b_hw - 0.025, b_y1 - 0.12, b_d1 - 0.04),
          w_front.p(blade_u + b_hw + 0.025, b_y1 - 0.12, b_d1 - 0.04), 0.122, 0.122, 14, CRIMSON)
    # Recessed illuminated side molding frames + double-sided glowing NICK'S faces
    B.quad("NR_Signage", [w_front.p(blade_u - b_hw - 0.015, b_y0 + 0.22, b_d0 + 0.10),
                          w_front.p(blade_u - b_hw - 0.015, b_y0 + 0.22, b_d1 - 0.08),
                          w_front.p(blade_u - b_hw - 0.015, b_y1 - 0.22, b_d1 - 0.08),
                          w_front.p(blade_u - b_hw - 0.015, b_y1 - 0.22, b_d0 + 0.10)], WHITE, NR_UV["NICK_BLADE"])
    B.quad("NR_Signage", [w_front.p(blade_u + b_hw + 0.015, b_y0 + 0.22, b_d1 - 0.08),
                          w_front.p(blade_u + b_hw + 0.015, b_y0 + 0.22, b_d0 + 0.10),
                          w_front.p(blade_u + b_hw + 0.015, b_y1 - 0.22, b_d0 + 0.10),
                          w_front.p(blade_u + b_hw + 0.015, b_y1 - 0.22, b_d1 - 0.08)], WHITE, NR_UV["NICK_BLADE"])
    # Twin front-edge glowing vertical red neon border tubes
    for side in (-0.08, 0.08):
        B.cyl("NR_Signage", w_front.p(blade_u + side, b_y0 + 0.25, b_d1 + 0.03),
              w_front.p(blade_u + side, b_y1 - 0.25, b_d1 + 0.03), 0.022, 0.022, 8, WHITE, uv_box=NR_UV["SW_RED"])
    # Steel mounting flanges + triangulated roof A-frame guy-struts (exact silhouette from photo!)
    for v_br in (b_y0 + 0.35, (b_y0 + b_y1) * 0.5, b_y1 - 0.35):
        w_front.b("NR_Metal", blade_u - 0.12, blade_u + 0.12, v_br - 0.04, v_br + 0.04, -0.06, b_d0 + 0.06, IRON_BLACK)
    for side in (-1.0, 1.0):
        B.cyl("NR_Metal", w_front.p(blade_u, b_y1 - 0.06, b_d0 + 0.38),
              w_front.p(blade_u + side * 1.48, MANSARD_TOP - 0.02, -0.55), 0.026, 0.026, 6, IRON_BLACK, cap_top=False)
        B.cyl("NR_Metal", w_front.p(blade_u + side * 0.18, b_y1 - 0.18, b_d1 - 0.22),
              w_front.p(blade_u + side * 1.25, MANSARD_TOP - 0.04, 0.04), 0.020, 0.020, 6, IRON_BLACK, cap_top=False)
        B.cyl("NR_Metal", w_front.p(blade_u + side * 0.18, b_y0 + 0.22, b_d1 - 0.30),
              w_front.p(blade_u + side * 1.15, EAVE_Y + 0.10, 0.25), 0.018, 0.018, 6, IRON_BLACK, cap_top=False)

    # --- 4. HERO BAY 1: RUDY'S BARBERSHOP (3738 SE HAWTHORNE) ---
    B.set_obj("NR_RudysBarbershop")
    ru0, ru1 = bays[1][0], bays[1][1]
    r_bulk = FL + 0.42

    w_front.b("NR_Metal", ru0, ru0 + 0.09, FL, HEAD_SF, -0.18, 0.06, IRON_BLACK, top=False)
    w_front.b("NR_Metal", ru1 - 0.09, ru1, FL, HEAD_SF, -0.18, 0.06, IRON_BLACK, top=False)
    w_front.b("NR_Metal", ru0, ru1, HEAD_SF - 0.09, HEAD_SF, -0.18, 0.06, IRON_BLACK, ends=False)
    w_front.b("NR_Metal", ru0, ru1, trans_y - 0.06, trans_y + 0.06, -0.14, 0.05, IRON_BLACK, ends=False)
    w_front.b("NR_Metal", ru0 + 0.50, ru1 - 0.50, HEAD_SF + 0.14, EAVE_Y - 0.06, 0.13, 0.21, IRON_BLACK)
    w_front.q("NR_Signage", ru0 + 0.55, ru1 - 0.55, HEAD_SF + 0.17, EAVE_Y - 0.09, 0.215, WHITE, NR_UV["RUDY_FASCIA"])

    w_front.q("NR_Signage", ru0 + 0.10, ru1 - 0.10, trans_y + 0.06, HEAD_SF - 0.09, -0.10, WHITE, NR_UV["RUDY_TRANSOM"])
    w_front.q("NR_Glass", ru0 + 0.09, ru1 - 0.09, trans_y + 0.06, HEAD_SF - 0.09, -0.02, GLASS_DARK)
    for k in range(1, 4):
        um = ru0 + (ru1 - ru0) * k / 4.0
        w_front.b("NR_Metal", um - 0.035, um + 0.035, trans_y + 0.06, HEAD_SF - 0.09, -0.10, 0.04, IRON_BLACK, top=False)

    door_u0, door_u1 = ru1 - 2.35, ru1 - 1.15
    nr_carves.append((door_u0 + 0.04, door_u1 - 0.04, 0.34))
    nr_alcoves.append((door_u0 + 0.04, door_u1 - 0.04, -0.34, "Rudy's 3738 door", None, True))
    w_front.b("NR_Brick", ru0 + 0.09, door_u0, BOT, r_bulk, -0.18, 0.05, WHITE, top=True)
    w_front.b("NR_Brick", door_u1, ru1 - 0.09, BOT, r_bulk, -0.18, 0.05, WHITE, top=True)
    w_front.q("NR_Glass", ru0 + 0.09, door_u0, r_bulk, trans_y - 0.06, -0.02, GLASS_DARK)
    w_front.q("NR_Glass", door_u1, ru1 - 0.09, r_bulk, trans_y - 0.06, -0.02, GLASS_DARK)
    w_front.q("NR_Signage", ru0 + 1.15, ru0 + 3.65, FL + 0.85, FL + 2.05, -0.012, WHITE, NR_UV["RUDY_MAIN"])
    for um in (ru0 + 2.85, door_u0, door_u1):
        w_front.b("NR_Metal", um - 0.035, um + 0.035, FL, trans_y - 0.06, -0.08, 0.04, IRON_BLACK, top=False)
    w_front.b("NR_Metal", door_u0 + 0.04, door_u1 - 0.04, FL, FL + 0.28, -0.42, -0.34, IRON_BLACK)
    w_front.b("NR_Metal", door_u0 + 0.04, door_u0 + 0.14, FL, trans_y - 0.06, -0.42, -0.34, IRON_BLACK, top=False)
    w_front.b("NR_Metal", door_u1 - 0.14, door_u1 - 0.04, FL, trans_y - 0.06, -0.42, -0.34, IRON_BLACK, top=False)
    w_front.q("NR_Glass", door_u0 + 0.14, door_u1 - 0.14, FL + 0.28, trans_y - 0.12, -0.38, GLASS_DARK)
    B.cyl("NR_Metal", w_front.p(door_u0 + 0.16, FL + 0.90, -0.30),
          w_front.p(door_u0 + 0.16, FL + 1.25, -0.30), 0.018, 0.018, 8, CHROME)
    for ud in (door_u0 + 0.04, door_u1 - 0.04):
        B.quad("NR_WoodTrim", [w_front.p(ud, FL, -0.42), w_front.p(ud, FL, 0.0),
                               w_front.p(ud, trans_y - 0.06, 0.0), w_front.p(ud, trans_y - 0.06, -0.42)], CHARCOAL)

    # ICONIC 3D SPINNING RED-WHITE-BLUE BARBERSHOP POLE (24-seg glass & candy-stripe + sculpted chrome caps!)
    bp_u = 9.40
    bp_d = 0.35
    bp_y0, bp_y1 = FL + 1.48, FL + 2.52
    w_front.b("NR_Metal", bp_u - 0.10, bp_u + 0.10, bp_y0 - 0.08, bp_y1 + 0.08, 0.13, 0.18, CHROME)
    for vy in (bp_y0 - 0.02, bp_y1 + 0.02):
        B.cyl("NR_Metal", w_front.p(bp_u, vy, 0.16), w_front.p(bp_u, vy, bp_d), 0.034, 0.034, 10, CHROME, cap_top=False)
    B.cyl("NR_Metal", w_front.p(bp_u, bp_y0 - 0.09, bp_d), w_front.p(bp_u, bp_y0 + 0.04, bp_d), 0.118, 0.132, 20, CHROME, cap_bot=True)
    B.cyl("NR_Metal", w_front.p(bp_u, bp_y1 - 0.04, bp_d), w_front.p(bp_u, bp_y1 + 0.09, bp_d), 0.132, 0.118, 20, CHROME, cap_top=True)
    B.sphere("NR_Metal", w_front.p(bp_u, bp_y1 + 0.14, bp_d), 0.092, seg_u=14, seg_v=7, col=CHROME)
    B.sphere("NR_Metal", w_front.p(bp_u, bp_y0 - 0.14, bp_d), 0.092, seg_u=14, seg_v=7, col=CHROME)
    # Glowing upper barber-pole globe light
    B.sphere("NR_Signage", w_front.p(bp_u, bp_y1 + 0.25, bp_d), 0.075, seg_u=12, seg_v=6, col=WHITE, uv_box=NR_UV["SW_WHITE"])
    B.cyl("NR_Signage", w_front.p(bp_u, bp_y0 + 0.04, bp_d), w_front.p(bp_u, bp_y1 - 0.04, bp_d),
          0.090, 0.090, 24, WHITE, cap_top=False, uv_box=NR_UV["BARBER_POLE"])
    B.cyl("NR_Glass", w_front.p(bp_u, bp_y0 + 0.04, bp_d), w_front.p(bp_u, bp_y1 - 0.04, bp_d),
          0.118, 0.118, 24, GLASS_CLEAR, cap_top=False)

    # --- 5. RICH 3D GLOWING INTERIORS (NICK'S DINER + RUDY'S BARBERSHOP + 3 RETAIL SHOPS) ---
    B.set_obj("NR_Interiors")

    def build_interior_room(u0: float, u1: float, depth: float = 4.4, floor_col=STONE, wall_col=WARM_OAK, ceil_col=CREAM):
        D = -depth
        B.quad("NR_RoofConcrete", [w_front.p(u0, FL, 0.0), w_front.p(u1, FL, 0.0),
                                   w_front.p(u1, FL, D), w_front.p(u0, FL, D)], floor_col)
        B.quad("NR_WoodTrim", [w_front.p(u0, HEAD_SF + 0.05, D), w_front.p(u1, HEAD_SF + 0.05, D),
                               w_front.p(u1, HEAD_SF + 0.05, 0.0), w_front.p(u0, HEAD_SF + 0.05, 0.0)], ceil_col)
        B.quad("NR_WoodTrim", [w_front.p(u0, FL, D), w_front.p(u1, FL, D),
                               w_front.p(u1, HEAD_SF + 0.05, D), w_front.p(u0, HEAD_SF + 0.05, D)], wall_col)
        B.quad("NR_WoodTrim", [w_front.p(u0, FL, 0.0), w_front.p(u0, FL, D),
                               w_front.p(u0, HEAD_SF + 0.05, D), w_front.p(u0, HEAD_SF + 0.05, 0.0)], mul(wall_col, 0.90))
        B.quad("NR_WoodTrim", [w_front.p(u1, FL, D), w_front.p(u1, FL, 0.0),
                               w_front.p(u1, HEAD_SF + 0.05, 0.0), w_front.p(u1, HEAD_SF + 0.05, D)], mul(wall_col, 0.90))

    # Nick's Diner & Bar Interior
    build_interior_room(nu0 + 0.05, nu1 - 0.05, depth=4.4, floor_col=srgb(154, 134, 114),
                        wall_col=srgb(138, 86, 52), ceil_col=srgb(228, 208, 174))
    w_front.q("NR_Signage", nu0 + 1.1, nu1 - 1.1, FL + 1.45, FL + 2.95, -4.34, WHITE, NR_UV["DINER_BACK"])
    # Mahogany bar counter, brass footrail, 6 chrome-and-crimson stools, back-bar bottles & beer taps
    w_front.b("NR_WoodTrim", nu0 + 0.55, nm - 0.25, FL, FL + 1.04, -3.15, -2.55, MAHOGANY)
    w_front.b("NR_WoodTrim", nu0 + 0.50, nm - 0.20, FL + 1.04, FL + 1.10, -3.24, -2.46, WARM_OAK)
    B.cyl("NR_Metal", w_front.p(nu0 + 0.55, FL + 0.22, -2.38), w_front.p(nm - 0.25, FL + 0.22, -2.38), 0.02, 0.02, 6, BRASS)
    for k in range(6):
        su = nu0 + 0.82 + k * 0.56
        sp = w_front.p(su, FL, -2.14)
        B.cyl("NR_Metal", sp, sp + V(0, 0.05, 0), 0.16, 0.12, 8, CHROME)
        B.cyl("NR_Metal", sp + V(0, 0.05, 0), sp + V(0, 0.72, 0), 0.028, 0.028, 8, CHROME)
        B.cyl("NR_WoodTrim", sp + V(0, 0.72, 0), sp + V(0, 0.82, 0), 0.19, 0.19, 12, CRIMSON)
    # Back-bar liquor bottles & brass draft beer tower
    w_front.b("NR_WoodTrim", nu0 + 0.65, nm - 0.35, FL + 1.10, FL + 1.18, -4.32, -3.92, MAHOGANY)
    for k in range(10):
        bp = w_front.p(nu0 + 0.85 + k * 0.30, FL + 1.18, -4.12)
        B.cyl("NR_Metal", bp, bp + V(0, 0.22, 0), 0.036, 0.034, 6, BRASS if k % 2 else FOREST_GREEN)
        B.cyl("NR_Metal", bp + V(0, 0.22, 0), bp + V(0, 0.30, 0), 0.014, 0.014, 6, CHROME)
    # 3 classic red-vinyl diner booths + tables + napkin/condiment dispensers
    for k in range(3):
        bu = nm + 0.80 + k * 1.08
        if bu + 0.45 > nu1 - 0.20:
            break
        w_front.b("NR_WoodTrim", bu - 0.32, bu + 0.32, FL + 0.72, FL + 0.78, -2.75, -1.70, CREAM)
        B.cyl("NR_Metal", w_front.p(bu, FL, -2.22), w_front.p(bu, FL + 0.72, -2.22), 0.042, 0.042, 8, CHROME)
        B.box("NR_Metal", w_front.p(bu, FL + 0.84, -2.42), (0.14, 0.12, 0.10), CHROME)
        for off in (-0.42, 0.42):
            w_front.b("NR_WoodTrim", bu + off - 0.16, bu + off + 0.16, FL, FL + 0.46, -2.85, -1.68, CRIMSON)
            w_front.b("NR_WoodTrim", bu + off - 0.08, bu + off + 0.08, FL + 0.46, FL + 1.04, -2.85, -1.68, CRIMSON)
    for pu in np.linspace(nu0 + 1.1, nu1 - 1.1, 5):
        add_pendant_globe(B, "NR_Metal", "NR_Signage", w_front.p(pu, FL + 2.38, -1.55), HEAD_SF + 0.02, 0.17, NR_UV["SW_AMBER"])

    # Rudy's Barbershop Interior (4 mirrors, 4 vintage barber chairs, waiting bench, 5 globe pendants)
    build_interior_room(ru0 + 0.05, ru1 - 0.05, depth=4.4, floor_col=srgb(206, 198, 184),
                        wall_col=srgb(228, 218, 198), ceil_col=WARM_WHITE)
    w_front.b("NR_WoodTrim", ru0 + 0.25, ru1 - 0.25, FL, FL + 0.92, -4.35, -3.72, WARM_OAK)
    w_front.b("NR_RoofConcrete", ru0 + 0.20, ru1 - 0.20, FL + 0.92, FL + 0.98, -4.38, -3.65, CHARCOAL)
    for k in range(4):
        cu = ru0 + 1.15 + k * 1.95
        w_front.b("NR_WoodTrim", cu - 0.58, cu + 0.58, FL + 1.15, FL + 2.55, -4.35, -4.24, MAHOGANY)
        w_front.q("NR_Signage", cu - 0.50, cu + 0.50, FL + 1.23, FL + 2.47, -4.23, WHITE, NR_UV["BARBER_MIRROR"])
        # Tonic bottles on station shelf
        for bx in (-0.28, -0.14, 0.18):
            bp = w_front.p(cu + bx, FL + 0.98, -3.88)
            B.cyl("NR_Metal", bp, bp + V(0, 0.16, 0), 0.026, 0.022, 6, TURQUOISE if bx < 0 else BRASS)
        # Vintage sculpted barber chair
        cp = w_front.p(cu, FL, -2.52)
        B.cyl("NR_Metal", cp, cp + V(0, 0.09, 0), 0.30, 0.26, 12, CHROME)
        B.cyl("NR_Metal", cp + V(0, 0.09, 0), cp + V(0, 0.50, 0), 0.072, 0.072, 10, CHROME)
        B.box("NR_WoodTrim", cp + V(0, 0.56, 0), (0.58, 0.14, 0.54), IRON_BLACK)
        B.box("NR_WoodTrim", cp + V(0, 0.94, 0.22), (0.54, 0.62, 0.12), IRON_BLACK)
        B.box("NR_WoodTrim", cp + V(0, 1.32, 0.22), (0.26, 0.16, 0.10), IRON_BLACK)
        B.box("NR_Metal", cp + V(0, 0.34, -0.34), (0.38, 0.04, 0.24), CHROME)  # footrest
        for side in (-0.31, 0.31):
            B.box("NR_Metal", cp + V(side, 0.72, 0.0), (0.05, 0.06, 0.48), CHROME)
            B.cyl("NR_Metal", cp + V(side, 0.56, -0.22), cp + V(side, 0.72, -0.22), 0.018, 0.018, 6, CHROME)
    # Waiting bench near front window
    w_front.b("NR_WoodTrim", ru0 + 0.55, ru0 + 2.35, FL + 0.42, FL + 0.50, -1.15, -0.68, WARM_OAK)
    for lx in (ru0 + 0.68, ru0 + 2.22):
        B.cyl("NR_Metal", w_front.p(lx, FL, -0.92), w_front.p(lx, FL + 0.42, -0.92), 0.03, 0.03, 6, IRON_BLACK)
    for pu in np.linspace(ru0 + 1.0, ru1 - 1.0, 5):
        add_pendant_globe(B, "NR_Metal", "NR_Signage", w_front.p(pu, FL + 2.42, -1.72), HEAD_SF + 0.02, 0.19, NR_UV["SW_WHITE"])

    # --- 6. WESTERN CLASSIC 1925 BRICK NEIGHBORHOOD RETAIL BAYS (3730-3736 SE HAWTHORNE) ---
    B.set_obj("NR_WestRetailBays")
    west_specs = [
        (bays[2], FOREST_GREEN, "RETAIL_3736", True, (FOREST_GREEN, CREAM), srgb(208, 186, 152)),
        (bays[3], DARK_BRONZE,  "RETAIL_3734", True, (CHARCOAL, WARM_WHITE), srgb(218, 200, 174)),
        (bays[4], BURGUNDY,     "RETAIL_3730", False, None,                  srgb(226, 212, 192)),
    ]
    for (u0, u1, tag), accent, sign_key, has_awning, awn_cols, int_wall in west_specs:
        du0, du1 = u0 + 1.05, u0 + 2.25
        nr_carves.append((du0 + 0.04, du1 - 0.04, 0.50))
        nr_alcoves.append((du0 + 0.04, du1 - 0.04, -0.50, f"{sign_key[-4:]} SE Hawthorne door", None, True))
        w_front.b("NR_Metal", u0, u0 + 0.08, FL, HEAD_SF, -0.16, 0.05, IRON_BLACK, top=False)
        w_front.b("NR_Metal", u1 - 0.08, u1, FL, HEAD_SF, -0.16, 0.05, IRON_BLACK, top=False)
        w_front.b("NR_Metal", u0, u1, HEAD_SF - 0.08, HEAD_SF, -0.16, 0.05, IRON_BLACK, ends=False)
        w_front.b("NR_Metal", u0, u1, trans_y - 0.05, trans_y + 0.05, -0.12, 0.05, IRON_BLACK, ends=False)
        w_front.b("NR_Metal", u0 + 0.55, u1 - 0.55, HEAD_SF + 0.14, EAVE_Y - 0.06, 0.13, 0.21, IRON_BLACK)
        w_front.q("NR_Signage", u0 + 0.60, u1 - 0.60, HEAD_SF + 0.17, EAVE_Y - 0.09, 0.215, WHITE, NR_UV[sign_key])

        w_front.b("NR_WoodTrim", u0 + 0.08, du0, BOT, FL + 0.48, -0.16, 0.04, accent, top=True)
        w_front.b("NR_WoodTrim", du1, u1 - 0.08, BOT, FL + 0.48, -0.16, 0.04, accent, top=True)
        w_front.q("NR_Glass", u0 + 0.08, du0, FL + 0.48, trans_y - 0.05, -0.02, GLASS_DARK)
        w_front.q("NR_Glass", du1, u1 - 0.08, FL + 0.48, trans_y - 0.05, -0.02, GLASS_DARK)
        w_front.q("NR_Glass", u0 + 0.08, u1 - 0.08, trans_y + 0.05, HEAD_SF - 0.08, -0.02, GLASS_DARK)
        for um in (du0, du1, du1 + (u1 - du1) * 0.34, du1 + (u1 - du1) * 0.67):
            w_front.b("NR_Metal", um - 0.03, um + 0.03, FL, HEAD_SF - 0.08, -0.08, 0.04, IRON_BLACK, top=False)
        w_front.b("NR_WoodTrim", du0 + 0.04, du1 - 0.04, FL, FL + 0.40, -0.58, -0.50, accent)
        w_front.b("NR_WoodTrim", du0 + 0.04, du0 + 0.14, FL, trans_y - 0.05, -0.58, -0.50, accent, top=False)
        w_front.b("NR_WoodTrim", du1 - 0.14, du1 - 0.04, FL, trans_y - 0.05, -0.58, -0.50, accent, top=False)
        w_front.q("NR_Glass", du0 + 0.14, du1 - 0.14, FL + 0.40, trans_y - 0.12, -0.54, GLASS_DARK)
        B.cyl("NR_Metal", w_front.p(du1 - 0.16, FL + 0.90, -0.46),
              w_front.p(du1 - 0.16, FL + 1.24, -0.46), 0.016, 0.016, 6, BRASS)
        for ud in (du0 + 0.04, du1 - 0.04):
            B.quad("NR_WoodTrim", [w_front.p(ud, FL, -0.58), w_front.p(ud, FL, 0.0),
                                   w_front.p(ud, trans_y - 0.05, 0.0), w_front.p(ud, trans_y - 0.05, -0.58)], mul(accent, 0.82))
        if has_awning and awn_cols:
            add_awning(B, "NR_WoodTrim", "NR_Metal", w_front, u0 + 0.12, u1 - 0.12,
                       trans_y + 0.08, out=1.08, drop=0.62, col1=awn_cols[0], col2=awn_cols[1])

        build_interior_room(u0 + 0.06, u1 - 0.06, depth=4.0, floor_col=srgb(176, 152, 126),
                            wall_col=int_wall, ceil_col=WARM_WHITE)
        w_front.b("NR_WoodTrim", du1 + 0.35, u1 - 0.35, FL, FL + 0.90, -2.55, -1.75, WARM_OAK)
        w_front.b("NR_WoodTrim", u0 + 0.45, u1 - 0.45, FL, FL + 2.35, -3.95, -3.55, MAHOGANY)
        # Window display pedestals & cafe tables inside each bay
        for k in range(2):
            tu = du1 + 1.15 + k * 2.15
            if tu < u1 - 0.65:
                tp_i = w_front.p(tu, FL, -1.10)
                B.cyl("NR_Metal", tp_i, tp_i + V(0, 0.72, 0), 0.03, 0.03, 6, IRON_BLACK)
                B.cyl("NR_WoodTrim", tp_i + V(0, 0.72, 0), tp_i + V(0, 0.76, 0), 0.36, 0.36, 10, WARM_OAK)
        for pu in np.linspace(u0 + 1.4, u1 - 1.4, 4):
            add_pendant_globe(B, "NR_Metal", "NR_Signage", w_front.p(pu, FL + 2.35, -1.50),
                              HEAD_SF + 0.02, 0.16, NR_UV["SW_WARM"])

    # --- 7. SURVEYED SIDE & REAR MASONRY WALLS, FLAT ROOF & MECHANICALS ---
    B.set_obj("NR_SideRearAndRoof")
    rear_chain = [
        (X_W_MAIN, Z_N_FRONT),
        (X_W_MAIN, -146.30),
        (X_W_JOG, -146.31),
        (X_W_JOG, -129.68),
        (X_W_MAIN, -129.68),
        (X_W_MAIN, Z_S_MAIN),
        (X_SW_L, Z_S_MAIN),
        (X_SW_L, Z_S_WING),
        (X_SW_R, Z_S_WING),
        (X_SW_R, Z_S_MAIN),
        (X_E_ANNEX, Z_S_MAIN),
        (X_E_ANNEX, -130.69),
        (X_E_MAIN, -130.69),
        (X_E_MAIN, Z_N_FRONT),
    ]
    for idx, (a, b_pt) in enumerate(zip(rear_chain, rear_chain[1:])):
        w = Wall(B, a, b_pt)
        if w.L < 0.05:
            continue
        is_side = idx in (0, 2, 12)
        col_w = WHITE if is_side else mul(REAR_BRICK, 1.05)
        w.q("NR_Brick", 0.0, w.L, BOT, PARAPET_TOP, 0.0, col_w, grime=True)
        w.b("NR_Metal", -0.02, w.L + 0.02, PARAPET_TOP - 0.02, PARAPET_TOP + 0.07, -0.32, 0.06, CHARCOAL)
        B.quad("NR_WoodTrim", [w.p(w.L, ROOF_Y, -0.28), w.p(0.0, ROOF_Y, -0.28),
                               w.p(0.0, PARAPET_TOP, -0.28), w.p(w.L, PARAPET_TOP, -0.28)], mul(REAR_BRICK, 0.88))
        if w.L > 10.0:
            du = w.L * 0.35
            w.b("NR_Metal", du - 0.55, du + 0.55, FL, FL + 2.25, -0.10, 0.06, CHARCOAL)
            w.b("NR_Metal", du - 0.62, du + 0.62, FL + 2.25, FL + 2.38, 0.0, 0.14, DARK_BRONZE)
            B.cyl("NR_Metal", w.p(0.65, BOT + 0.5, 0.08), w.p(0.65, PARAPET_TOP - 0.1, 0.08), 0.045, 0.045, 8, GALV, cap_top=False)
            add_conduit_and_meter(B, "NR_Metal", w, du + 1.4, FL, PARAPET_TOP)
            stoop(B, w, du - 0.85, du + 0.85, FL, "NR_RoofConcrete", CONCRETE_C, f"rear door (wall {idx})")
            for wu in (w.L * 0.62, w.L * 0.78):
                w.b("NR_Metal", wu - 0.80, wu + 0.80, FL + 1.85, FL + 2.85, -0.06, 0.06, IRON_BLACK)
                w.q("NR_Glass", wu - 0.74, wu + 0.74, FL + 1.91, FL + 2.79, 0.01, GLASS_DARK)

    roof_poly = [
        (X_E_MAIN - 0.20, Z_N_FRONT + 0.25),
        (X_W_MAIN + 0.20, Z_N_FRONT + 0.25),
        (X_W_MAIN + 0.20, -146.15),
        (X_W_JOG + 0.20, -146.15),
        (X_W_JOG + 0.20, -129.88),
        (X_W_MAIN + 0.20, -129.88),
        (X_W_MAIN + 0.20, Z_S_MAIN - 0.20),
        (X_SW_L + 0.20, Z_S_MAIN - 0.20),
        (X_SW_L + 0.20, Z_S_WING - 0.20),
        (X_SW_R - 0.20, Z_S_WING - 0.20),
        (X_SW_R - 0.20, Z_S_MAIN - 0.20),
        (X_E_ANNEX - 0.20, Z_S_MAIN - 0.20),
        (X_E_ANNEX - 0.20, -130.89),
        (X_E_MAIN - 0.20, -130.89),
    ]
    B.poly_flat("NR_RoofConcrete", roof_poly, ROOF_Y, ROOF_TAR)

    for hx, hz, sx, sz in (
        (-186.5, -138.0, 2.3, 1.5),
        (-196.0, -135.5, 2.4, 1.6),
        (-209.5, -136.0, 2.6, 1.8),
        (-222.0, -136.5, 2.3, 1.5),
    ):
        add_hvac(B, "NR_Metal", hx, hz, ROOF_Y, sx, sz, h=0.72)
    # Twin diner kitchen exhaust fans over Nick's
    for ex, ez in ((-186.5, -131.5), (-189.2, -131.5)):
        B.cyl("NR_Metal", (ex, ROOF_Y, ez), (ex, ROOF_Y + 0.72, ez), 0.34, 0.34, 12, GALV)
        B.cyl("NR_Metal", (ex, ROOF_Y + 0.70, ez), (ex, ROOF_Y + 0.96, ez), 0.64, 0.32, 12, GALV)
    for sx, sz in ((-202.5, -139.0), (-215.5, -139.0), (-190.8, -119.5)):
        add_skylight(B, "NR_Metal", "NR_Glass", sx, sz, ROOF_Y, 1.65, 1.25)
    for vx, vz in ((-184.0, -134.0), (-193.5, -129.0), (-218.5, -131.0), (-206.0, -128.5)):
        B.cyl("NR_Metal", (vx, ROOF_Y, vz), (vx, ROOF_Y + 0.78, vz), 0.08, 0.08, 8, CHARCOAL)

    # Draped concrete Hawthorne front sidewalk apron
    B.drape("NR_RoofConcrete", X_W_MAIN, X_E_MAIN, Z_N_FRONT - 2.65, Z_N_FRONT + 0.05, WALK_LIFT, step=3.2, col=CONCRETE_C)
    B.skirt("NR_RoofConcrete", [(X_W_MAIN, Z_N_FRONT - 2.65), (X_E_MAIN, Z_N_FRONT - 2.65)], WALK_LIFT, down=0.22, col=STONE)

    # --- 8. EXACT JOLT COLLIDER MARKERS (NicksRudys_Markers: BOX_* walls, FLOOR_* / RAMP_* walkable entries) ---
    # Facade band behind the storefront line stays open at every entry alcove, right back to the door face.
    front_zone_solids(B, w_front, 0.0, w_front.L, BOT, HEAD_SF, MANSARD_TOP, 0.86, nr_carves)
    B.solid(X_W_MAIN, X_E_MAIN, BOT, MANSARD_TOP, Z_N_FRONT + 0.86, Z_S_MAIN)
    B.solid(X_W_JOG, X_W_MAIN, BOT, PARAPET_TOP, -146.31, -129.68)
    B.solid(X_E_MAIN, X_E_ANNEX, BOT, PARAPET_TOP, -130.69, Z_S_MAIN)
    B.solid(X_SW_L, X_SW_R, BOT, PARAPET_TOP, Z_S_MAIN, Z_S_WING)
    B.set_obj("NR_SideRearAndRoof")
    for u0, u1, dd, label, mouth, draw in nr_alcoves:
        alcove_entry(B, w_front, u0, u1, dd, FL, "NR_RoofConcrete", STONE, label, mouth=mouth, draw_floor=draw)
    plane_floors(B, X_W_MAIN, X_E_MAIN, Z_N_FRONT - 2.65, Z_N_FRONT)          # draped Hawthorne sidewalk apron
    audit_entries(B, "v16_hero_nicks_rudys.glb")
    if DRY:
        return dry_report(B, OUT_NICKS.name, (11000, 15500), (-230.34, -178.42, -147.47, -114.06))

    mats = {
        "NR_Brick":          build_pbr_material("NR_Brick", tex_nr_brick(), "nr"),
        "NR_TerracottaTile": build_pbr_material("NR_TerracottaTile", tex_nr_terracotta_tile(), "nr"),
        "NR_WoodTrim":       build_pbr_material("NR_WoodTrim", tex_painted_wood(121), "nr"),
        "NR_RoofConcrete":   build_pbr_material("NR_RoofConcrete", tex_concrete_roof(131), "nr"),
        "NR_Metal":          build_pbr_material("NR_Metal", tex_metal_brushed(141), "nr"),
        "NR_Signage":        build_pbr_material("NR_Signage", tex_nr_signage(), "nr", emit_strength=2.1),
        "NR_Glass":          build_pbr_material("NR_Glass", None, "nr"),
    }
    objs, stats = B.to_objects(mats, "NicksRudys_Markers")
    print("  Hero A triangles by material:", stats, "TOTAL:", sum(stats.values()))

    OUT_NICKS.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=str(OUT_NICKS),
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
    return verify_glb(
        OUT_NICKS,
        glass_mats={"NR_Glass"},
        marker_root="NicksRudys_Markers",
        expected_xz=(-230.34, -178.42, -147.47, -114.06),
        tri_range=(11000, 15500),
    )


# =============================================================================
# 8. HERO B BUILDER — HAWTHORNE GAME EXCHANGE (1428 SE 36TH / 3615-3623 HAWTHORNE)
#    1S1E01AC-2800-B1  |  X=[-346.02..-306.30], Z=[-196.07..-167.51]
# =============================================================================

def build_game_exchange():
    """Build Hawthorne Game Exchange & 3615-3623 SE Hawthorne block and export v16_hero_game_exchange.glb."""
    print("\n=== Building HERO B: Hawthorne Game Exchange (1S1E01AC-2800-B1) ===")
    if not DRY:
        bpy.ops.wm.read_factory_settings(use_empty=True)

    uv_scale = {
        "GE_WhiteSiding": 1.0 / 2.4,
        "GE_DarkMansard": 1.0 / 2.6,
        "GE_BrickMasonry": 1.0 / 2.4,
        "GE_ConcreteRoof": 1.0 / 3.2,
        "GE_Metal": 1.0 / 1.8,
        "GE_ArtSignage": 1.0,
        "GE_Glass": 1.0,
    }
    B = HeroBuilder(uv_scale, seed=1428)

    # Exact surveyed bounds: X=[-346.02..-306.30], Z=[-196.07..-167.51], DEM_y ~ 49.31, MAX_HEIGHT = 5.68
    DATUM = 49.31
    FL = DATUM + WALK_LIFT             # 49.45 concrete apron / storefront floor
    BOT = DATUM - 1.20                 # embedded below lowest DEM corner
    EAVE_GE = FL + 3.45                # Game Exchange white soffit overhang (52.90)
    MANSARD_GE = FL + 4.88             # dark charcoal ribbed mansard top (54.33)
    MONITOR_TOP = DATUM + 5.62         # subtle white central roof monitor behind mansard (54.93, <= 5.68m!)
    ROOF_GE = FL + 4.35                # flat roof behind Game Exchange mansard
    PARAPET_EAST = DATUM + 5.25        # 1956 eastern brick commercial parapet (54.56)
    ROOF_EAST = DATUM + 4.65           # eastern flat roof deck

    X_W = -346.02                      # SE 36th Ave mural wall!
    X_APRON_E = -338.80                # east edge of open Game Exchange front apron (7.22 m unobstructed storefront!)
    X_SW_E = -331.35                   # east edge of SW Game Exchange / 3615 wing
    X_MID_E = -316.60                  # east edge of middle setback Hawthorne bays
    X_E = -306.30                      # east property line
    Z_N_GE = -196.07                   # north wall of Game Exchange wing
    Z_N_MID = -193.40                  # north rear wall of middle bays
    Z_N_E = -187.28                    # north rear wall of east corner bay
    Z_S_GE = -188.68                   # Game Exchange main south storefront facing apron (exact photo!)
    Z_S_SW = -168.92                   # SW corner frontage on SE Hawthorne Blvd
    Z_S_MID = -172.86                  # middle setback bays on SE Hawthorne Blvd
    Z_S_E = -167.51                    # east projecting corner bay on SE Hawthorne Blvd

    # --- Helper: Sculpted 3D Dark Charcoal Vertical-Ribbed Mansard Roof (3-facet beveled ribs + shingle courses!) ---
    def build_dark_mansard(w: Wall, u0: float, u1: float, y_eave: float, y_top: float,
                           d_eave: float = 0.44, d_top: float = 0.04, rib_step: float = 0.24):
        u_rep = (u1 - u0) / 2.6
        B.quad(
            "GE_DarkMansard",
            [w.p(u0, y_eave, d_eave), w.p(u1, y_eave, d_eave),
             w.p(u1, y_top, d_top), w.p(u0, y_top, d_top)],
            WHITE,
            uv=(0.0, 0.0, u_rep, 1.0),
        )
        # Crisp white horizontal soffit overhang underneath mansard
        B.quad(
            "GE_WhiteSiding",
            [w.p(u0, y_eave, 0.0), w.p(u1, y_eave, 0.0),
             w.p(u1, y_eave, d_eave), w.p(u0, y_eave, d_eave)],
            WARM_WHITE,
        )
        w.b("GE_Metal", u0, u1, y_eave - 0.05, y_eave + 0.03, d_eave - 0.04, d_eave + 0.03, CHARCOAL, ends=False)
        w.b("GE_Metal", u0 - 0.03, u1 + 0.03, y_top - 0.02, y_top + 0.07, d_top - 0.26, d_top + 0.06, CHARCOAL)

        # 3D beveled standing-seam / vertical-ribbed mansard battens (3 courses x 3-facet cap -> ~2,900 tris total!)
        n_ribs = max(4, int((u1 - u0) / rib_step))
        rw = 0.026
        rh = 0.040
        prof = [(-rw, 0.0), (-rw * 0.42, rh), (rw * 0.42, rh), (rw, 0.0)]
        n_tiers = 2
        for t_i in range(n_tiers):
            f0 = t_i / n_tiers
            f1 = (t_i + 1) / n_tiers
            vb = y_eave + (y_top - y_eave) * f0
            vt = y_eave + (y_top - y_eave) * f1
            db = d_eave + (d_top - d_eave) * f0 + 0.012
            dt = d_eave + (d_top - d_eave) * f1
            for i in range(n_ribs):
                uc = u0 + (u1 - u0) * (i + 0.5) / n_ribs
                for fi in range(3):
                    xa, dza = prof[fi]
                    xb, dzb = prof[fi + 1]
                    sh = 1.12 if fi == 1 else (0.98 if fi == 0 else 0.80)
                    B.quad(
                        "GE_DarkMansard",
                        [w.p(uc + xa, vb, db + dza), w.p(uc + xb, vb, db + dzb),
                         w.p(uc + xb, vt, dt + dzb), w.p(uc + xa, vt, dt + dza)],
                        mul(WHITE, sh),
                    )
                if t_i == 0:
                    B.quad(
                        "GE_DarkMansard",
                        [w.p(uc + prof[0][0], vb, db), w.p(uc + prof[3][0], vb, db),
                         w.p(uc + prof[2][0], vb, db + prof[2][1]), w.p(uc + prof[1][0], vb, db + prof[1][1])],
                        mul(WHITE, 0.55),
                    )

    # --- Helper: Sculpted 48-segment Giant Orange Oval HAWTHORNE GAME EXCHANGE Sign (outward bezel!) ---
    def build_oval_sign(w: Wall, uc: float, vc: float, rx: float, ry: float, d_back: float, d_front: float, segs: int = 44):
        u0, v0, u1, v1 = GE_UV["OVAL_SIGN"]
        um, vm = (u0 + u1) * 0.5, (v0 + v1) * 0.5
        ur, vr = (u1 - u0) * 0.49, (v1 - v0) * 0.49
        d_mid = d_front - 0.045
        ring_f, ring_m, ring_b, ring_o, ring_uv = [], [], [], [], []
        for i in range(segs):
            th = 2.0 * math.pi * i / segs
            ct, st = math.cos(th), math.sin(th)
            ring_f.append(w.p(uc + rx * 0.96 * ct, vc + ry * 0.96 * st, d_front))
            ring_m.append(w.p(uc + rx * 1.02 * ct, vc + ry * 1.02 * st, d_mid))
            ring_b.append(w.p(uc + rx * 1.02 * ct, vc + ry * 1.02 * st, d_back))
            ring_o.append(w.p(uc + rx * 0.96 * ct, vc + ry * 0.96 * st, d_front + 0.012))
            ring_uv.append((um + ur * ct, vm + vr * st))
        ctr_f = w.p(uc, vc, d_front + 0.012)
        ctr_b = w.p(uc, vc, d_back)
        for i in range(segs):
            ni = (i + 1) % segs
            # Front illuminated oval face (CCW facing +n)
            B.face("GE_ArtSignage", [ctr_f, ring_o[i], ring_o[ni]],
                   [(um, vm), ring_uv[i], ring_uv[ni]], WHITE)
            # Back cap
            B.face("GE_Metal", [ctr_b, ring_b[ni], ring_b[i]], [(0.5, 0.5)] * 3, CHARCOAL)
            # Double-beveled turquoise outer oval bezel rim (strictly outward winding!)
            B.quad("GE_Metal", [ring_b[i], ring_b[ni], ring_m[ni], ring_m[i]], TURQUOISE, smooth=True)
            B.quad("GE_Metal", [ring_m[i], ring_m[ni], ring_f[ni], ring_f[i]], mul(TURQUOISE, 1.08), smooth=True)
        # Bolted tubular steel standoffs into sloped mansard
        for sx in (-rx * 0.58, 0.0, rx * 0.58):
            for sy in (-ry * 0.36, ry * 0.36):
                B.cyl("GE_Metal", w.p(uc + sx, vc + sy, d_back - 0.38),
                      w.p(uc + sx, vc + sy, d_back + 0.02), 0.028, 0.028, 8, CHARCOAL, cap_top=False)

    # --- Helper: High-Detail Black U-Shaped Tubular Bike Rack draped onto concrete apron ---
    def build_bike_rack(cx: float, cz: float, yaw: float = 0.0):
        y0 = dem(cx, cz) + WALK_LIFT
        R = np.array(Matrix.Rotation(yaw, 3, "Y"))
        pt = lambda lx, ly, lz: V(cx, y0, cz) + R @ V(lx, ly, lz)
        w_half = 0.30
        h_leg = 0.54
        r_arch = w_half
        tube_r = 0.026
        for sx in (-w_half, w_half):
            # Rectangular bolted steel anchor flange + 4 anchor bolts
            B.box("GE_Metal", pt(sx, 0.012, 0.0), (0.15, 0.024, 0.15), IRON_BLACK, yaw, "b")
            for bx in (-0.048, 0.048):
                for bz in (-0.048, 0.048):
                    B.cyl("GE_Metal", pt(sx + bx, 0.024, bz), pt(sx + bx, 0.040, bz), 0.010, 0.010, 6, GALV)
            B.cyl("GE_Metal", pt(sx, 0.02, 0.0), pt(sx, h_leg, 0.0), tube_r, tube_r, 12, IRON_BLACK, cap_top=False)
        # Smooth 16-segment inverted-U top arch (12-sided tube)
        n_arc = 16
        pts_arc = [
            pt(-w_half * math.cos(math.pi * i / n_arc), h_leg + r_arch * math.sin(math.pi * i / n_arc), 0.0)
            for i in range(n_arc + 1)
        ]
        for a, b_p in zip(pts_arc, pts_arc[1:]):
            B.cyl("GE_Metal", a, b_p, tube_r, tube_r, 12, IRON_BLACK, cap_top=False)

    # =========================================================================
    # 1. HAWTHORNE GAME EXCHANGE CORNER HERO WING (NW WING — haw_08_36th_north.jpg!)
    # =========================================================================
    B.set_obj("GE_HeroStorefront")

    # A) WEST MURAL WALL along SE 36th Ave (X = -346.02, Z = -196.07 -> -188.68, normal = -X WEST!)
    w_mural = Wall(B, (X_W, Z_N_GE), (X_W, Z_S_GE))
    w_mural.b("GE_ConcreteRoof", 0.0, w_mural.L, BOT, FL + 0.12, -0.05, 0.04, STONE, top=True)
    w_mural.q("GE_ArtSignage", 0.04, w_mural.L - 0.04, FL + 0.12, EAVE_GE - 0.04, 0.015, WHITE, GE_UV["MURAL_36TH"])
    w_mural.b("GE_WhiteSiding", -0.02, 0.10, FL + 0.10, EAVE_GE, -0.02, 0.05, WARM_WHITE, top=False)
    w_mural.b("GE_WhiteSiding", w_mural.L - 0.10, w_mural.L + 0.04, FL + 0.10, EAVE_GE, -0.02, 0.05, WARM_WHITE, top=False)
    build_dark_mansard(w_mural, -0.06, w_mural.L + 0.44, EAVE_GE, MANSARD_GE, d_eave=0.44, d_top=0.04, rib_step=0.24)

    # B) SOUTH GAME EXCHANGE STOREFRONT facing open apron (Z = -188.68, X = -346.02 -> -338.80, normal = +Z SOUTH!)
    w_ge_s = Wall(B, (X_W, Z_S_GE), (X_APRON_E, Z_S_GE))  # 7.22 m unobstructed front!
    niche_d = -0.92
    u_n0, u_n1 = 0.85, 2.35
    u_win0, u_win1 = 3.25, 6.15
    win_sill = FL + 0.94
    win_top = FL + 2.74

    w_ge_s.b("GE_WhiteSiding", 0.0, u_n0, BOT, EAVE_GE, -0.15, 0.04, WARM_WHITE, top=False, grime=True)
    w_ge_s.q("GE_WhiteSiding", u_n0, u_n1, BOT, EAVE_GE, niche_d, WARM_WHITE, grime=True)
    B.quad("GE_WhiteSiding", [w_ge_s.p(u_n0, BOT, 0.04), w_ge_s.p(u_n0, BOT, niche_d),
                              w_ge_s.p(u_n0, EAVE_GE, niche_d), w_ge_s.p(u_n0, EAVE_GE, 0.04)], mul(WARM_WHITE, 0.92))
    # WARM MUSTARD-YELLOW (#DFB438) angled/recessed entry wall!
    B.quad("GE_WhiteSiding", [w_ge_s.p(u_n1, BOT, niche_d), w_ge_s.p(u_win0 - 0.14, BOT, 0.04),
                              w_ge_s.p(u_win0 - 0.14, EAVE_GE, 0.04), w_ge_s.p(u_n1, EAVE_GE, niche_d)], MUSTARD)
    w_ge_s.b("GE_WhiteSiding", u_win0 - 0.16, u_win0, BOT, EAVE_GE, -0.12, 0.04, MUSTARD, top=False)
    B.quad("GE_WhiteSiding", [w_ge_s.p(u_n0, EAVE_GE, niche_d), w_ge_s.p(u_n1, EAVE_GE, niche_d),
                              w_ge_s.p(u_win0 - 0.14, EAVE_GE, 0.04), w_ge_s.p(u_n0, EAVE_GE, 0.04)], WARM_WHITE)
    B.quad("GE_ArtSignage", [w_ge_s.p(1.40, EAVE_GE - 0.01, -0.58), w_ge_s.p(1.85, EAVE_GE - 0.01, -0.58),
                             w_ge_s.p(1.85, EAVE_GE - 0.01, -0.32), w_ge_s.p(1.40, EAVE_GE - 0.01, -0.32)], WHITE, GE_UV["SW_WARM"])
    B.quad("GE_ConcreteRoof", [w_ge_s.p(u_n0, FL + 0.01, 0.04), w_ge_s.p(u_win0 - 0.14, FL + 0.01, 0.04),
                               w_ge_s.p(u_n1, FL + 0.01, niche_d), w_ge_s.p(u_n0, FL + 0.01, niche_d)], CONCRETE_C)

    # Black-framed glass entry door with decals, panic bar & welcome mat
    d_u0, d_u1 = u_n0 + 0.16, u_n0 + 1.24
    ge_carves = [(u_n0, 2.76, 0.40), (u_n0, u_n1, -(niche_d + 0.07))]
    ge_alcoves = [(w_ge_s, d_u0, d_u1, niche_d + 0.07, "Game Exchange 1428 SE 36th", (u_n0, u_win0 - 0.14), False)]
    d_top = FL + 2.38
    w_ge_s.b("GE_Metal", d_u0, d_u1, FL, d_top + 0.08, niche_d - 0.02, niche_d + 0.07, IRON_BLACK)
    w_ge_s.q("GE_Glass", d_u0 + 0.11, d_u1 - 0.11, FL + 0.34, d_top - 0.08, niche_d + 0.075, GLASS_DARK)
    w_ge_s.q("GE_ArtSignage", d_u0 + 0.22, d_u1 - 0.22, FL + 1.24, FL + 1.82, niche_d + 0.082, WHITE, GE_UV["DOOR_DECALS"])
    B.cyl("GE_Metal", w_ge_s.p(d_u1 - 0.14, FL + 0.90, niche_d + 0.12),
          w_ge_s.p(d_u1 - 0.14, FL + 1.24, niche_d + 0.12), 0.018, 0.018, 8, CHROME)
    B.cyl("GE_Metal", w_ge_s.p(d_u0 + 0.14, FL + 1.02, niche_d + 0.10),
          w_ge_s.p(d_u1 - 0.16, FL + 1.02, niche_d + 0.10), 0.016, 0.016, 8, CHROME)
    B.box("GE_Metal", w_ge_s.p((d_u0 + d_u1) * 0.5, FL + 0.018, niche_d + 0.44), (1.05, 0.02, 0.62), CHARCOAL)

    # White vertical-grooved siding around display window + east pier
    w_ge_s.b("GE_WhiteSiding", u_win0, u_win1, BOT, win_sill, -0.18, 0.04, WARM_WHITE, top=True, grime=True)
    w_ge_s.b("GE_WhiteSiding", u_win0, u_win1, win_top, EAVE_GE, -0.18, 0.04, WARM_WHITE, bottom=True)
    w_ge_s.b("GE_WhiteSiding", u_win1, w_ge_s.L, BOT, EAVE_GE, -0.18, 0.04, WARM_WHITE, top=False, grime=True)
    # Wide black-framed display window + window sill + glowing red OPEN neon with hanging chains!
    w_ge_s.b("GE_Metal", u_win0, u_win0 + 0.08, win_sill, win_top, -0.14, 0.06, IRON_BLACK, top=False)
    w_ge_s.b("GE_Metal", u_win1 - 0.08, u_win1, win_sill, win_top, -0.14, 0.06, IRON_BLACK, top=False)
    w_ge_s.b("GE_Metal", u_win0, u_win1, win_sill, win_sill + 0.07, -0.14, 0.08, IRON_BLACK, ends=False)
    w_ge_s.b("GE_Metal", u_win0, u_win1, win_top - 0.07, win_top, -0.14, 0.06, IRON_BLACK, ends=False)
    w_ge_s.b("GE_Metal", (u_win0 + u_win1) * 0.5 - 0.025, (u_win0 + u_win1) * 0.5 + 0.025,
             win_sill + 0.07, win_top - 0.07, -0.10, 0.04, IRON_BLACK, top=False)
    w_ge_s.q("GE_Glass", u_win0 + 0.08, u_win1 - 0.08, win_sill + 0.07, win_top - 0.07, -0.02, GLASS_DARK)
    w_ge_s.q("GE_ArtSignage", u_win1 - 1.18, u_win1 - 0.22, win_top - 0.68, win_top - 0.16, -0.16, WHITE, GE_UV["OPEN_NEON"])
    for cx_ch in (u_win1 - 1.05, u_win1 - 0.35):
        B.cyl("GE_Metal", w_ge_s.p(cx_ch, win_top - 0.16, -0.16), w_ge_s.p(cx_ch, win_top - 0.04, -0.16), 0.008, 0.008, 5, GALV, cap_top=False)

    # Dark charcoal vertical-ribbed mansard across Game Exchange south front
    build_dark_mansard(w_ge_s, -0.44, w_ge_s.L + 0.06, EAVE_GE, MANSARD_GE, d_eave=0.44, d_top=0.04, rib_step=0.24)
    # Crisp white central roof monitor behind mansard with louver vents (matches haw_08_36th_north.jpg!)
    mon_cx, mon_cz = (X_W + X_APRON_E) * 0.5 + 0.6, Z_S_GE - 1.55
    B.box("GE_WhiteSiding", (mon_cx, (MANSARD_GE + MONITOR_TOP) * 0.5, mon_cz),
          (6.6, MONITOR_TOP - MANSARD_GE, 3.2), WARM_WHITE, 0.0, "b")
    B.box("GE_Metal", (mon_cx, MONITOR_TOP + 0.03, mon_cz), (6.74, 0.07, 3.34), CHARCOAL, 0.0, "b")
    for ly in np.linspace(MANSARD_GE + 0.18, MONITOR_TOP - 0.16, 4):
        B.box("GE_Metal", (mon_cx, ly, mon_cz + 1.62), (2.2, 0.05, 0.04), STONE)

    # SIGNATURE GIANT ORANGE OVAL "HAWTHORNE GAME EXCHANGE" SIGN (44-seg sculpted bezel!)
    B.set_obj("GE_OvalSigns")
    build_oval_sign(w_ge_s, uc=3.45, vc=EAVE_GE + 0.78, rx=1.52, ry=0.80, d_back=0.32, d_front=0.56, segs=44)

    # TWO BLACK U-SHAPED BIKE RACKS bolted to front concrete apron + wheel stops!
    B.set_obj("GE_BikeRacksAndApron")
    build_bike_rack(X_W + 4.35, Z_S_GE + 0.88, yaw=0.0)
    build_bike_rack(X_W + 5.30, Z_S_GE + 0.88, yaw=0.0)
    # Concrete parking wheel-stops on apron
    for wx in (X_W + 1.4, X_W + 4.6):
        wy = dem(wx, Z_S_GE + 5.6) + WALK_LIFT
        B.box("GE_ConcreteRoof", (wx, wy + 0.07, Z_S_GE + 5.6), (1.75, 0.14, 0.16), STONE, 0.0, "b")

    B.drape("GE_ConcreteRoof", X_W - 1.95, X_APRON_E + 0.05, Z_S_GE - 0.05, Z_S_SW + 0.15, WALK_LIFT, step=3.2, col=CONCRETE_C)
    B.drape("GE_ConcreteRoof", X_W - 1.95, X_W + 0.05, Z_N_GE - 0.10, Z_S_GE + 0.05, WALK_LIFT, step=3.0, col=CONCRETE_C)
    B.skirt("GE_ConcreteRoof", [(X_W - 1.95, Z_S_SW + 0.15), (X_W - 1.95, Z_N_GE - 0.10)], WALK_LIFT, down=0.22, col=STONE)

    # RICH 3D RETRO VIDEO GAME STORE INTERIOR (CRTs, upright arcade cabinets, stepped game shelves!)
    B.set_obj("GE_Interiors")

    def add_arcade_cabinet(w: Wall, u_c: float, d_c: float, col_body, scr_key: str):
        """Upright 1980s retro arcade cabinet with glowing marquee, sloped CRT & joystick deck."""
        w.b("GE_WhiteSiding", u_c - 0.32, u_c + 0.32, FL, FL + 1.72, d_c - 0.56, d_c, col_body)
        # Control deck shelf sticking forward
        w.b("GE_Metal", u_c - 0.32, u_c + 0.32, FL + 0.86, FL + 0.96, d_c, d_c + 0.22, CHARCOAL)
        # Joystick + 2 bright arcade buttons
        B.cyl("GE_Metal", w.p(u_c - 0.12, FL + 0.96, d_c + 0.12), w.p(u_c - 0.12, FL + 1.05, d_c + 0.12), 0.012, 0.012, 6, CHROME)
        B.sphere("GE_WhiteSiding", w.p(u_c - 0.12, FL + 1.07, d_c + 0.12), 0.028, seg_u=8, seg_v=5, col=ARCADE_RED)
        for bx, bc in ((0.06, TURQUOISE), (0.15, MUSTARD)):
            B.cyl("GE_WhiteSiding", w.p(u_c + bx, FL + 0.96, d_c + 0.12), w.p(u_c + bx, FL + 0.99, d_c + 0.12), 0.022, 0.022, 8, bc)
        # Glowing CRT screen + lit top marquee
        w.q("GE_ArtSignage", u_c - 0.25, u_c + 0.25, FL + 1.02, FL + 1.46, d_c + 0.015, WHITE, GE_UV[scr_key])
        w.q("GE_ArtSignage", u_c - 0.28, u_c + 0.28, FL + 1.54, FL + 1.69, d_c + 0.018, WHITE, GE_UV["SW_ORANGE"])

    def build_ge_game_interior(w: Wall, u0: float, u1: float, depth: float = 3.8):
        D = -depth
        B.quad("GE_ConcreteRoof", [w.p(u0, FL, 0.0), w.p(u1, FL, 0.0), w.p(u1, FL, D), w.p(u0, FL, D)], srgb(184, 178, 172))
        B.quad("GE_WhiteSiding", [w.p(u0, EAVE_GE - 0.05, D), w.p(u1, EAVE_GE - 0.05, D),
                                  w.p(u1, EAVE_GE - 0.05, 0.0), w.p(u0, EAVE_GE - 0.05, 0.0)], WARM_WHITE)
        w.q("GE_ArtSignage", u0, u1, FL, EAVE_GE - 0.05, D, WHITE, GE_UV["GAME_INTERIOR"])
        B.quad("GE_ArtSignage", [w.p(u0, FL, 0.0), w.p(u0, FL, D),
                                 w.p(u0, EAVE_GE - 0.05, D), w.p(u0, EAVE_GE - 0.05, 0.0)], WHITE, GE_UV["GAME_INTERIOR"])
        B.quad("GE_ArtSignage", [w.p(u1, FL, D), w.p(u1, FL, 0.0),
                                 w.p(u1, EAVE_GE - 0.05, 0.0), w.p(u1, EAVE_GE - 0.05, D)], WHITE, GE_UV["GAME_INTERIOR"])
        # Display counter shelf + glass showcase top
        w.b("GE_WhiteSiding", u0 + 0.14, u1 - 0.14, FL, FL + 0.92, -1.35, -0.35, srgb(218, 212, 200))
        w.b("GE_Metal", u0 + 0.14, u1 - 0.14, FL + 0.92, FL + 0.98, -1.35, -0.35, CHARCOAL)
        # 2 Sculpted retro CRT TV monitors on display counter
        for i in range(2):
            cu = u0 + (u1 - u0) * (0.28 + 0.44 * i)
            w.b("GE_Metal", cu - 0.28, cu + 0.28, FL + 0.98, FL + 1.48, -1.02, -0.58, CHARCOAL)
            w.b("GE_Metal", cu - 0.18, cu + 0.18, FL + 1.06, FL + 1.40, -1.26, -1.02, CHARCOAL)
            w.b("GE_Metal", cu - 0.30, cu + 0.30, FL + 0.98, FL + 1.04, -0.58, -0.54, IRON_BLACK)
            scr_key = "CRT_SCREEN_1" if i % 2 == 0 else "CRT_SCREEN_2"
            w.q("GE_ArtSignage", cu - 0.23, cu + 0.23, FL + 1.06, FL + 1.42, -0.57, WHITE, GE_UV[scr_key])
        # Upright retro arcade cabinet right behind the window!
        add_arcade_cabinet(w, (u0 + u1) * 0.50, -2.55, ARCADE_BLUE if (u1 - u0) < 4.0 else ARCADE_RED, "CRT_SCREEN_2")
        # 3D stepped game-cartridge shelves & colorful retro console boxes
        for k, col_box in enumerate((ORANGE_SIGN, TURQUOISE, MUSTARD, CRIMSON, ARCADE_BLUE, SHRUB_GREEN)):
            bu = u0 + 0.28 + k * ((u1 - u0 - 0.56) / 5.2)
            w.b("GE_WhiteSiding", bu - 0.11, bu + 0.11, FL + 0.98, FL + 1.24, -1.85, -1.52, col_box)
        # Cool white fluorescent ceiling fixtures
        for f_d in (-0.95, -2.45):
            w.b("GE_Metal", u0 + 0.32, u1 - 0.32, EAVE_GE - 0.11, EAVE_GE - 0.05, f_d - 0.12, f_d + 0.12, WARM_WHITE)
            B.quad("GE_ArtSignage", [w.p(u0 + 0.35, EAVE_GE - 0.115, f_d - 0.09), w.p(u1 - 0.35, EAVE_GE - 0.115, f_d - 0.09),
                                     w.p(u1 - 0.35, EAVE_GE - 0.115, f_d + 0.09), w.p(u0 + 0.35, EAVE_GE - 0.115, f_d + 0.09)],
                   WHITE, GE_UV["SW_COOL"])

    build_ge_game_interior(w_ge_s, u_win0 - 0.10, u_win1 + 0.10, depth=3.8)

    # =========================================================================
    # 2. SW CORNER HAWTHORNE FRONTAGE (3615 SE HAWTHORNE — GAME EXCHANGE CORNER!)
    # =========================================================================
    B.set_obj("GE_SWCornerWing")
    w_sw_w = Wall(B, (X_APRON_E, Z_S_GE), (X_APRON_E, Z_S_SW))
    w_sw_w.q("GE_WhiteSiding", 0.0, w_sw_w.L, BOT, EAVE_GE, 0.0, WARM_WHITE, grime=True)
    w_sw_w.b("GE_ConcreteRoof", 0.0, w_sw_w.L, BOT, FL + 0.18, -0.04, 0.04, STONE, top=True)
    for wu0, wu1 in ((4.0, 8.8), (11.2, 16.0)):
        w_sw_w.b("GE_Metal", wu0, wu1, FL + 0.95, FL + 2.65, -0.08, 0.06, IRON_BLACK)
        w_sw_w.q("GE_ArtSignage", wu0 + 0.08, wu1 - 0.08, FL + 1.03, FL + 2.57, -0.06, WHITE, GE_UV["GAME_INTERIOR"])
        w_sw_w.q("GE_Glass", wu0 + 0.06, wu1 - 0.06, FL + 1.01, FL + 2.59, 0.065, GLASS_DARK)
        # Window sill + center mullion + lantern sconce between windows
        w_sw_w.b("GE_Metal", (wu0 + wu1) * 0.5 - 0.025, (wu0 + wu1) * 0.5 + 0.025, FL + 1.0, FL + 2.6, 0.0, 0.07, IRON_BLACK)
    add_wall_lantern(B, "GE_Metal", "GE_ArtSignage", w_sw_w, 10.0, FL + 2.55, 0.02, GE_UV["SW_WARM"])
    build_dark_mansard(w_sw_w, 0.0, w_sw_w.L + 0.44, EAVE_GE, MANSARD_GE, d_eave=0.44, d_top=0.04, rib_step=0.25)

    w_sw_s = Wall(B, (X_APRON_E, Z_S_SW), (X_SW_E, Z_S_SW))
    w_sw_s.b("GE_WhiteSiding", 0.0, 0.72, BOT, EAVE_GE, -0.15, 0.04, WARM_WHITE, top=False, grime=True)
    w_sw_s.b("GE_WhiteSiding", w_sw_s.L - 0.72, w_sw_s.L, BOT, EAVE_GE, -0.15, 0.04, WARM_WHITE, top=False, grime=True)
    w_sw_s.b("GE_WhiteSiding", 0.72, w_sw_s.L - 0.72, BOT, FL + 0.78, -0.15, 0.04, MUSTARD, top=True)
    w_sw_s.b("GE_WhiteSiding", 0.72, w_sw_s.L - 0.72, FL + 2.75, EAVE_GE, -0.15, 0.04, WARM_WHITE, bottom=True)
    w_sw_s.b("GE_Metal", 0.72, 0.80, FL + 0.78, FL + 2.75, -0.14, 0.06, IRON_BLACK, top=False)
    w_sw_s.b("GE_Metal", w_sw_s.L - 0.80, w_sw_s.L - 0.72, FL + 0.78, FL + 2.75, -0.14, 0.06, IRON_BLACK, top=False)
    w_sw_s.b("GE_Metal", 0.72, w_sw_s.L - 0.72, FL + 0.78, FL + 0.85, -0.14, 0.07, IRON_BLACK, ends=False)
    w_sw_s.b("GE_Metal", 0.72, w_sw_s.L - 0.72, FL + 2.68, FL + 2.75, -0.14, 0.06, IRON_BLACK, ends=False)
    for k in (1, 2):
        um = 0.72 + (w_sw_s.L - 1.44) * k / 3.0
        w_sw_s.b("GE_Metal", um - 0.03, um + 0.03, FL + 0.85, FL + 2.68, -0.10, 0.04, IRON_BLACK, top=False)
    w_sw_s.q("GE_Glass", 0.80, w_sw_s.L - 0.80, FL + 0.85, FL + 2.68, -0.02, GLASS_DARK)
    w_sw_s.q("GE_ArtSignage", w_sw_s.L - 2.05, w_sw_s.L - 1.05, FL + 2.05, FL + 2.55, -0.16, WHITE, GE_UV["OPEN_NEON"])
    build_dark_mansard(w_sw_s, -0.44, w_sw_s.L + 0.08, EAVE_GE, MANSARD_GE, d_eave=0.44, d_top=0.04, rib_step=0.25)

    B.set_obj("GE_OvalSigns")
    build_oval_sign(w_sw_s, uc=w_sw_s.L * 0.50, vc=EAVE_GE + 0.76, rx=1.45, ry=0.76, d_back=0.32, d_front=0.54, segs=40)
    B.set_obj("GE_Interiors")
    build_ge_game_interior(w_sw_s, 0.75, w_sw_s.L - 0.75, depth=3.6)

    B.set_obj("GE_SWCornerWing")
    w_sw_e = Wall(B, (X_SW_E, Z_S_SW), (X_SW_E, Z_S_MID))
    w_sw_e.q("GE_WhiteSiding", 0.0, w_sw_e.L, BOT, EAVE_GE, 0.0, WARM_WHITE, grime=True)
    build_dark_mansard(w_sw_e, -0.04, w_sw_e.L, EAVE_GE, MANSARD_GE, d_eave=0.36, d_top=0.04, rib_step=0.26)

    # =========================================================================
    # 3. EASTERN 1956 HAWTHORNE COMMERCIAL RETAIL BAYS (3619-3623 SE HAWTHORNE)
    # =========================================================================
    B.set_obj("GE_East1956Bays")

    def build_east_retail_bay(w: Wall, u0: float, u1: float, masonry_col, trim_col, sign_key: str,
                              awning_cols=None, door_right: bool = False):
        head_y = FL + 3.22
        trans_y = FL + 2.48
        sill_y = FL + 0.56
        w.b("GE_BrickMasonry", u0, u0 + 0.55, BOT, PARAPET_EAST, -0.22, 0.08, masonry_col, top=False, grime=True)
        w.b("GE_BrickMasonry", u1 - 0.55, u1, BOT, PARAPET_EAST, -0.22, 0.08, masonry_col, top=False, grime=True)
        w.b("GE_BrickMasonry", u0 + 0.55, u1 - 0.55, head_y, PARAPET_EAST, -0.22, 0.08, masonry_col, bottom=True)
        w.b("GE_ConcreteRoof", u0, u1, head_y, head_y + 0.14, 0.0, 0.15, STONE)
        w.b("GE_Metal", u0 - 0.02, u1 + 0.02, PARAPET_EAST - 0.02, PARAPET_EAST + 0.08, -0.30, 0.12, CHARCOAL)
        w.b("GE_Metal", u0 + 0.80, u1 - 0.80, head_y + 0.34, PARAPET_EAST - 0.42, 0.08, 0.17, CHARCOAL)
        w.q("GE_ArtSignage", u0 + 0.85, u1 - 0.85, head_y + 0.38, PARAPET_EAST - 0.46, 0.175, WHITE, GE_UV[sign_key])
        add_wall_lantern(B, "GE_Metal", "GE_ArtSignage", w, u0 + 0.28, head_y - 0.18, 0.08, GE_UV["SW_WARM"])
        add_wall_lantern(B, "GE_Metal", "GE_ArtSignage", w, u1 - 0.28, head_y - 0.18, 0.08, GE_UV["SW_WARM"])

        iu0, iu1 = u0 + 0.55, u1 - 0.55
        du0, du1 = (iu1 - 1.55, iu1 - 0.35) if door_right else (iu0 + 0.35, iu0 + 1.55)
        ge_east_doors.append((w, du0 + 0.06, du1 - 0.06, sign_key[-4:]))
        w.b("GE_Metal", iu0, iu0 + 0.07, FL, head_y, -0.14, 0.04, trim_col, top=False)
        w.b("GE_Metal", iu1 - 0.07, iu1, FL, head_y, -0.14, 0.04, trim_col, top=False)
        w.b("GE_Metal", iu0, iu1, trans_y - 0.04, trans_y + 0.04, -0.12, 0.04, trim_col, ends=False)
        w.b("GE_Metal", iu0, iu1, head_y - 0.07, head_y, -0.14, 0.04, trim_col, ends=False)
        for a, b_u in ((iu0 + 0.07, du0), (du1, iu1 - 0.07)):
            if b_u - a > 0.25:
                w.b("GE_BrickMasonry", a, b_u, BOT, sill_y, -0.16, 0.04, mul(masonry_col, 0.90), top=True)
                w.q("GE_Glass", a, b_u, sill_y, trans_y - 0.04, -0.02, GLASS_DARK)
                if b_u - a > 2.2:
                    um = (a + b_u) * 0.5
                    w.b("GE_Metal", um - 0.025, um + 0.025, sill_y, trans_y - 0.04, -0.08, 0.03, trim_col, top=False)
        w.q("GE_Glass", iu0 + 0.07, iu1 - 0.07, trans_y + 0.04, head_y - 0.07, -0.02, GLASS_DARK)
        for k in (1, 2, 3):
            um = iu0 + (iu1 - iu0) * k / 4.0
            w.b("GE_Metal", um - 0.025, um + 0.025, trans_y + 0.04, head_y - 0.07, -0.08, 0.03, trim_col, top=False)
        w.b("GE_Metal", du0, du0 + 0.06, FL, trans_y - 0.04, -0.52, 0.04, trim_col, top=False)
        w.b("GE_Metal", du1 - 0.06, du1, FL, trans_y - 0.04, -0.52, 0.04, trim_col, top=False)
        w.b("GE_Metal", du0 + 0.06, du1 - 0.06, FL, FL + 0.26, -0.50, -0.44, trim_col)
        w.q("GE_Glass", du0 + 0.06, du1 - 0.06, FL + 0.26, trans_y - 0.08, -0.47, GLASS_DARK)
        B.cyl("GE_Metal", w.p(du1 - 0.16, FL + 0.90, -0.40), w.p(du1 - 0.16, FL + 1.24, -0.40), 0.016, 0.016, 6, CHROME)
        if awning_cols:
            add_awning(B, "GE_WhiteSiding", "GE_Metal", w, iu0 + 0.08, iu1 - 0.08,
                       trans_y + 0.06, out=1.08, drop=0.60, col1=awning_cols[0], col2=awning_cols[1])

        D = -3.8
        B.quad("GE_ConcreteRoof", [w.p(iu0, FL, 0.0), w.p(iu1, FL, 0.0), w.p(iu1, FL, D), w.p(iu0, FL, D)], srgb(188, 174, 152))
        B.quad("GE_WhiteSiding", [w.p(iu0, head_y, D), w.p(iu1, head_y, D), w.p(iu1, head_y, 0.0), w.p(iu0, head_y, 0.0)], WARM_WHITE)
        B.quad("GE_WhiteSiding", [w.p(iu0, FL, D), w.p(iu1, FL, D), w.p(iu1, head_y, D), w.p(iu0, head_y, D)], CREAM)
        B.quad("GE_WhiteSiding", [w.p(iu0, FL, 0.0), w.p(iu0, FL, D), w.p(iu0, head_y, D), w.p(iu0, head_y, 0.0)], mul(CREAM, 0.92))
        B.quad("GE_WhiteSiding", [w.p(iu1, FL, D), w.p(iu1, FL, 0.0), w.p(iu1, head_y, 0.0), w.p(iu1, head_y, D)], mul(CREAM, 0.92))
        w.b("GE_WhiteSiding", iu0 + 0.45, iu1 - 0.45, FL, FL + 0.92, -2.25, -1.55, WARM_OAK)
        w.b("GE_WhiteSiding", iu0 + 0.35, iu1 - 0.35, FL, FL + 2.25, -3.72, -3.35, MAHOGANY)
        for pu in np.linspace(iu0 + 1.2, iu1 - 1.2, 4):
            add_pendant_globe(B, "GE_Metal", "GE_ArtSignage", w.p(pu, FL + 2.38, -1.45), head_y - 0.02, 0.16, GE_UV["SW_WARM"])

    w_mid_s = Wall(B, (X_SW_E, Z_S_MID), (X_MID_E, Z_S_MID))
    ge_east_doors = []
    build_east_retail_bay(w_mid_s, 0.0, 7.38, SAND_MASONRY, DARK_BRONZE, "EAST_3619",
                          awning_cols=(BURGUNDY, CREAM), door_right=False)
    build_east_retail_bay(w_mid_s, 7.38, w_mid_s.L, SAGE_MASONRY, IRON_BLACK, "EAST_3621",
                          awning_cols=(CHARCOAL, WARM_WHITE), door_right=True)
    B.drape("GE_ConcreteRoof", X_SW_E - 0.05, X_MID_E + 0.05, Z_S_MID - 0.05, Z_S_E + 0.10, WALK_LIFT, step=3.2, col=CONCRETE_C)
    # 1956 mid-century concrete planter boxes with sculpted evergreen shrubs in the recessed forecourt!
    for px in (X_SW_E + 2.1, X_MID_E - 2.1):
        pz = Z_S_E - 1.15
        py = dem(px, pz) + WALK_LIFT
        B.box("GE_ConcreteRoof", (px, py + 0.32, pz), (1.85, 0.64, 0.72), STONE, 0.0, "b")
        for sx in (-0.52, 0.0, 0.52):
            B.sphere("GE_WhiteSiding", (px + sx, py + 0.86, pz), 0.34, seg_u=10, seg_v=6, col=SHRUB_GREEN)

    w_east_w = Wall(B, (X_MID_E, Z_S_MID), (X_MID_E, Z_S_E))
    w_east_w.q("GE_BrickMasonry", 0.0, w_east_w.L, BOT, PARAPET_EAST, 0.0, BUFF_BRICK, grime=True)
    w_east_w.b("GE_Metal", -0.02, w_east_w.L + 0.02, PARAPET_EAST - 0.02, PARAPET_EAST + 0.08, -0.30, 0.06, CHARCOAL)

    w_east_s = Wall(B, (X_MID_E, Z_S_E), (X_E, Z_S_E))
    build_east_retail_bay(w_east_s, 0.0, w_east_s.L, BUFF_BRICK, IRON_BLACK, "EAST_3623",
                          awning_cols=(FOREST_GREEN, WARM_WHITE), door_right=False)

    # Continuous Hawthorne south sidewalk strip
    B.drape("GE_ConcreteRoof", X_W - 1.95, X_E + 0.05, Z_S_E - 0.05, Z_S_E + 2.55, WALK_LIFT, step=3.5, col=CONCRETE_C)
    B.skirt("GE_ConcreteRoof", [(X_E + 0.05, Z_S_E + 2.55), (X_W - 1.95, Z_S_E + 2.55)], WALK_LIFT, down=0.22, col=STONE)
    # Infill between the apron / SW corner front and that strip, so there is no bare DEM seam to trip into
    B.drape("GE_ConcreteRoof", X_W - 1.95, X_APRON_E + 0.05, Z_S_SW + 0.10, Z_S_E, WALK_LIFT, step=4.0, col=CONCRETE_C)
    B.drape("GE_ConcreteRoof", X_APRON_E, X_SW_E + 0.05, Z_S_SW - 0.05, Z_S_E, WALK_LIFT, step=4.0, col=CONCRETE_C)

    # =========================================================================
    # 4. REAR/EAST MASONRY WALLS, FLAT ROOFS & ROOFTOP HVAC UNITS
    # =========================================================================
    B.set_obj("GE_RearAndRoof")
    rear_chain = [
        (X_E, Z_S_E),
        (X_E, Z_N_E),
        (X_MID_E, Z_N_E),
        (X_MID_E, Z_N_MID),
        (X_SW_E, Z_N_MID),
        (X_SW_E, Z_N_GE),
        (X_W, Z_N_GE),
    ]
    for idx, (a, b_pt) in enumerate(zip(rear_chain, rear_chain[1:])):
        w = Wall(B, a, b_pt)
        if w.L < 0.05:
            continue
        is_ge_north = (idx == 5)
        top_y = MANSARD_GE if is_ge_north else PARAPET_EAST
        roof_y = ROOF_GE if is_ge_north else ROOF_EAST
        mat_w = "GE_WhiteSiding" if is_ge_north else "GE_BrickMasonry"
        col_w = WARM_WHITE if is_ge_north else STONE
        w.q(mat_w, 0.0, w.L, BOT, top_y, 0.0, col_w, grime=True)
        w.b("GE_Metal", -0.02, w.L + 0.02, top_y - 0.02, top_y + 0.07, -0.30, 0.06, CHARCOAL)
        B.quad("GE_BrickMasonry", [w.p(w.L, roof_y, -0.26), w.p(0.0, roof_y, -0.26),
                                   w.p(0.0, top_y, -0.26), w.p(w.L, top_y, -0.26)], mul(STONE, 0.85))
        if w.L > 9.0:
            du = w.L * 0.42
            w.b("GE_Metal", du - 0.55, du + 0.55, FL, FL + 2.22, -0.10, 0.06, CHARCOAL)
            w.b("GE_Metal", du - 0.62, du + 0.62, FL + 2.22, FL + 2.34, 0.0, 0.14, DARK_BRONZE)
            B.cyl("GE_Metal", w.p(0.75, BOT + 0.5, 0.08), w.p(0.75, top_y - 0.1, 0.08), 0.045, 0.045, 8, GALV, cap_top=False)
            add_conduit_and_meter(B, "GE_Metal", w, du + 1.45, FL, top_y)
            stoop(B, w, du - 0.85, du + 0.85, FL, "GE_ConcreteRoof", CONCRETE_C, f"rear door (wall {idx})")

    ge_roof_poly = [
        (X_W + 0.15, Z_N_GE + 0.15),
        (X_SW_E - 0.05, Z_N_GE + 0.15),
        (X_SW_E - 0.05, Z_S_SW - 0.15),
        (X_APRON_E + 0.15, Z_S_SW - 0.15),
        (X_APRON_E + 0.15, Z_S_GE - 0.15),
        (X_W + 0.15, Z_S_GE - 0.15),
    ]
    B.poly_flat("GE_ConcreteRoof", ge_roof_poly, ROOF_GE, ROOF_TAR)

    east_roof_poly = [
        (X_SW_E, Z_N_MID + 0.15),
        (X_MID_E - 0.10, Z_N_MID + 0.15),
        (X_MID_E - 0.10, Z_N_E + 0.15),
        (X_E - 0.15, Z_N_E + 0.15),
        (X_E - 0.15, Z_S_E - 0.15),
        (X_MID_E + 0.15, Z_S_E - 0.15),
        (X_MID_E + 0.15, Z_S_MID - 0.15),
        (X_SW_E, Z_S_MID - 0.15),
    ]
    B.poly_flat("GE_ConcreteRoof", east_roof_poly, ROOF_EAST, ROOF_TAR)
    w_step = Wall(B, (X_SW_E, Z_N_MID), (X_SW_E, Z_S_MID))
    w_step.q("GE_BrickMasonry", 0.0, w_step.L, ROOF_GE, PARAPET_EAST, 0.0, STONE)

    for hx, hz, ry, sx, sz in (
        (-335.2, -184.5, ROOF_GE,   2.1, 1.4),
        (-335.2, -176.0, ROOF_GE,   1.9, 1.4),
        (-327.0, -184.0, ROOF_EAST, 2.4, 1.6),
        (-320.5, -181.5, ROOF_EAST, 2.3, 1.5),
        (-311.5, -177.5, ROOF_EAST, 2.5, 1.7),
    ):
        add_hvac(B, "GE_Metal", hx, hz, ry, sx, sz, h=0.88)
    for sx, sz, ry in ((-341.8, -193.5, ROOF_GE), (-324.0, -177.5, ROOF_EAST), (-311.2, -172.0, ROOF_EAST)):
        add_skylight(B, "GE_Metal", "GE_Glass", sx, sz, ry, 1.55, 1.20)
    B.box("GE_Metal", (-329.0, ROOF_EAST + 0.22, -189.0), (1.15, 0.44, 1.15), GALV, 0.0, "b")
    for vx, vz, ry in ((-336.5, -192.0, ROOF_GE), (-322.0, -189.5, ROOF_EAST), (-309.5, -183.5, ROOF_EAST), (-315.0, -186.0, ROOF_EAST)):
        B.cyl("GE_Metal", (vx, ry, vz), (vx, ry + 0.72, vz), 0.075, 0.075, 8, CHARCOAL)

    # --- 5. EXACT JOLT COLLIDER MARKERS (GameExchange_Markers: BOX_* walls, FLOOR_* / RAMP_* walkable entries) ---
    # Facade bands stay open at the Game Exchange niche and the three 1956 entry alcoves, right back to each door face.
    front_zone_solids(B, w_ge_s, 0.0, w_ge_s.L, BOT, EAVE_GE, MANSARD_GE, 0.85, ge_carves)
    B.solid(X_W, X_SW_E, BOT, MANSARD_GE, Z_N_GE, Z_S_GE - 0.85)
    B.solid(X_APRON_E, X_SW_E, BOT, MANSARD_GE, Z_S_GE - 0.85, Z_S_SW)
    for w_f in (w_mid_s, w_east_s):
        cv = [(a, b, 0.44) for w_d, a, b, _ in ge_east_doors if w_d is w_f]
        front_zone_solids(B, w_f, 0.0, w_f.L, BOT, FL + 3.22, PARAPET_EAST, 0.44, cv)
    B.solid(X_SW_E, X_MID_E, BOT, PARAPET_EAST, Z_N_MID, Z_S_MID - 0.44)
    B.solid(X_MID_E, X_E, BOT, PARAPET_EAST, Z_N_E, Z_S_E - 0.44)
    B.set_obj("GE_BikeRacksAndApron")
    for w_a, u0, u1, dd, label, mouth, draw in ge_alcoves:
        alcove_entry(B, w_a, u0, u1, dd, FL, "GE_ConcreteRoof", CONCRETE_C, label, mouth=mouth, draw_floor=draw)
    for w_d, u0, u1, tag in ge_east_doors:
        alcove_entry(B, w_d, u0, u1, -0.44, FL, "GE_ConcreteRoof", CONCRETE_C, f"{tag} SE Hawthorne door")
    plane_floors(B, X_W - 1.95, X_APRON_E, Z_S_GE, Z_S_E)                  # bike-rack apron + infill to the strip
    plane_floors(B, X_APRON_E, X_SW_E, Z_S_SW, Z_S_E)                      # in front of the SW corner glazing
    plane_floors(B, X_W - 1.95, X_W, Z_N_GE - 0.10, Z_S_GE)                # SE 36th Ave mural-side strip
    plane_floors(B, X_SW_E, X_MID_E, Z_S_MID, Z_S_E)                       # 1956 recessed forecourt
    plane_floors(B, X_W - 1.95, X_E, Z_S_E, Z_S_E + 2.55)                  # Hawthorne sidewalk strip
    audit_entries(B, "v16_hero_game_exchange.glb")
    if DRY:
        return dry_report(B, OUT_GAME.name, (10000, 14500), (-346.02, -306.30, -196.07, -167.51))

    mats = {
        "GE_WhiteSiding":  build_pbr_material("GE_WhiteSiding", tex_ge_white_siding(), "ge"),
        "GE_DarkMansard":  build_pbr_material("GE_DarkMansard", tex_ge_dark_mansard(), "ge"),
        "GE_BrickMasonry": build_pbr_material("GE_BrickMasonry", tex_ge_brick_masonry(), "ge"),
        "GE_ConcreteRoof": build_pbr_material("GE_ConcreteRoof", tex_concrete_roof(231), "ge"),
        "GE_Metal":        build_pbr_material("GE_Metal", tex_metal_brushed(241), "ge"),
        "GE_ArtSignage":   build_pbr_material("GE_ArtSignage", tex_ge_art_signage(), "ge", emit_strength=2.0),
        "GE_Glass":        build_pbr_material("GE_Glass", None, "ge"),
    }
    objs, stats = B.to_objects(mats, "GameExchange_Markers")
    print("  Hero B triangles by material:", stats, "TOTAL:", sum(stats.values()))

    OUT_GAME.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=str(OUT_GAME),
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
    return verify_glb(
        OUT_GAME,
        glass_mats={"GE_Glass"},
        marker_root="GameExchange_Markers",
        expected_xz=(-346.02, -306.30, -196.07, -167.51),
        tri_range=(10000, 14500),
    )


# =============================================================================
# 9. GLB MATERIAL PATCHER & STRICT VERIFIER (NON-BLACK PNGs, BOUNDS, MARKERS)
# =============================================================================

def verify_glb(path: Path, glass_mats: set, marker_root: str, expected_xz: tuple, tri_range: tuple):
    """Patch material alpha/doubleSided flags, verify every embedded PNG is non-black, verify bounds & markers."""
    raw = path.read_bytes()
    json_len = struct.unpack("<I", raw[12:16])[0]
    j = json.loads(raw[20:20 + json_len])
    bin_chunk = raw[20 + json_len + 8:]

    for m in j.get("materials", []):
        name = m["name"]
        m.pop("alphaCutoff", None)
        if name in glass_mats:
            m["alphaMode"] = "BLEND"
            m["doubleSided"] = True
        else:
            m["alphaMode"] = "OPAQUE"
            m["doubleSided"] = False
            m.get("pbrMetallicRoughness", {}).pop("baseColorFactor", None)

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
        chk = TMP / f"verify_{path.stem}_{idx}.png"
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
            pos_acc = j["accessors"][prim["attributes"]["POSITION"]]
            for axis in range(3):
                min_b[axis] = min(min_b[axis], pos_acc["min"][axis])
                max_b[axis] = max(max_b[axis], pos_acc["max"][axis])

    nodes = j.get("nodes", [])
    root_nodes = [nd for nd in nodes if nd.get("name") == marker_root]
    assert len(root_nodes) == 1, f"{path.name}: missing marker root {marker_root}!"
    box_children = [nodes[ci].get("name", "") for ci in root_nodes[0].get("children", []) if nodes[ci].get("name", "").startswith("BOX_")]
    assert len(box_children) >= 3, f"{path.name}: expected >=3 BOX_* markers under {marker_root}, got {box_children}"
    kids = [nodes[ci].get("name", "") for ci in root_nodes[0].get("children", [])]
    kinds = {k: sum(1 for n in kids if n.startswith(k + "_")) for k in ("BOX", "FLOOR", "RAMP", "SILL")}
    assert kinds["FLOOR"] >= 6 and sum(kinds.values()) == len(kids), f"{path.name}: walkable markers missing {kinds}"

    ex0, ex1, ez0, ez1 = expected_xz
    print(
        f"  [VERIFY {path.name}] tris={tris:,} (target {tri_range[0]:,}..{tri_range[1]:,})  "
        f"mats={len(j.get('materials', []))}  darkestPNG={worst_peak}  size={path.stat().st_size/1e6:.2f} MB  "
        f"markers={marker_root}({kinds['BOX']} BOX_*, {kinds['FLOOR']} FLOOR_*, {kinds['RAMP']} RAMP_*)"
    )
    print(
        f"  [BOUNDS] X=[{min_b[0]:.2f}..{max_b[0]:.2f}] (footprint {ex0:.2f}..{ex1:.2f})  "
        f"Y=[{min_b[1]:.2f}..{max_b[1]:.2f}]  "
        f"Z=[{min_b[2]:.2f}..{max_b[2]:.2f}] (footprint {ez0:.2f}..{ez1:.2f})"
    )
    assert min_b[0] <= ex0 + 0.5 and max_b[0] >= ex1 - 0.5, f"{path.name}: X footprint coverage mismatch!"
    assert min_b[2] <= ez0 + 0.5 and max_b[2] >= ez1 - 0.5, f"{path.name}: Z footprint coverage mismatch!"
    assert tri_range[0] <= tris <= tri_range[1], (
        f"{path.name}: triangle count {tris} outside target budget {tri_range[0]}..{tri_range[1]}!"
    )
    return {"tris": tris, "bounds": (min_b, max_b), "worst_peak": worst_peak, "boxes": len(box_children),
            "box": kinds["BOX"], "floor": kinds["FLOOR"], "ramp": kinds["RAMP"], "sill": kinds["SILL"]}


# =============================================================================
# 10. 4-ANGLE 1024x768 2x2 CYCLES INSPECTION SHEET (--render <outdir>)
# =============================================================================

def render_inspection_sheet(out_dir: Path):
    """Fresh factory scene importing BOTH exported GLBs, rendering 4 crisp 1024x768 Cycles views -> sheet.png."""
    print(f"\n=== Rendering 4-Angle 1024x768 2x2 Cycles Inspection Sheet -> {out_dir} ===")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    bpy.ops.import_scene.gltf(filepath=str(OUT_NICKS))
    bpy.ops.import_scene.gltf(filepath=str(OUT_GAME))

    sc = bpy.context.scene
    bpy.ops.mesh.primitive_plane_add(size=320.0, location=(-265.0, 155.0, 49.15))
    ground = bpy.context.active_object
    gmat = bpy.data.materials.new("PreviewAsphalt")
    gmat.use_nodes = True
    bs = gmat.node_tree.nodes["Principled BSDF"]
    bs.inputs["Base Color"].default_value = (0.14, 0.145, 0.155, 1.0)
    bs.inputs["Roughness"].default_value = 0.88
    ground.data.materials.append(gmat)

    world = bpy.data.worlds.new("HawthorneSky")
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs[0].default_value = (0.48, 0.58, 0.72, 1.0)
    bg.inputs[1].default_value = 0.72
    sc.world = world

    sun_key = bpy.data.objects.new("SunKey", bpy.data.lights.new("SunKey", "SUN"))
    sun_key.data.energy = 3.0
    sun_key.data.color = (1.0, 0.94, 0.84)
    sun_key.data.angle = math.radians(3.5)
    sun_key.rotation_euler = (math.radians(46), math.radians(14), math.radians(-145))
    sc.collection.objects.link(sun_key)

    sun_fill = bpy.data.objects.new("SunFill", bpy.data.lights.new("SunFill", "SUN"))
    sun_fill.data.energy = 2.4
    sun_fill.data.color = (0.94, 0.96, 1.0)
    sun_fill.data.angle = math.radians(6.0)
    sun_fill.rotation_euler = (math.radians(50), math.radians(-18), math.radians(38))
    sc.collection.objects.link(sun_fill)

    cam = bpy.data.objects.new("SheetCam", bpy.data.cameras.new("SheetCam"))
    cam.data.clip_end = 1000.0
    sc.collection.objects.link(cam)
    sc.camera = cam

    sc.render.engine = "CYCLES"
    sc.cycles.samples = 36
    sc.cycles.use_denoising = False
    sc.render.resolution_x = 1024
    sc.render.resolution_y = 768
    sc.render.image_settings.file_format = "PNG"
    try:
        sc.view_settings.view_transform = "AgX"
    except Exception:
        sc.view_settings.view_transform = "Standard"

    views = [
        ("nicks_hawthorne_front",       (-175.0, 56.2, -176.5), (-205.0, 51.6, -146.5), 32.0),
        ("nicks_rudys_closeup",         (-191.2, 51.3, -162.0), (-191.0, 51.9, -147.2), 36.0),
        ("game_exchange_36th_hero",     (-352.6, 51.3, -174.8), (-342.4, 51.8, -189.0), 32.0),
        ("game_exchange_mural_closeup", (-354.2, 51.4, -185.0), (-343.6, 51.5, -191.8), 32.0),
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

    comp = bpy.data.images.new("v16_hero_nicks_game_sheet", w * 2, h * 2, alpha=(c == 4))
    comp.pixels.foreach_set(sheet.ravel())
    comp.update()
    comp.file_format = "PNG"
    sheet_path = out_dir / "sheet.png"
    comp.filepath_raw = str(sheet_path)
    comp.save()
    bpy.data.images.remove(comp)
    print(f"  [Contact Sheet OK] {sheet_path} ({w*2}x{h*2})")


# =============================================================================
# 11. MAIN ENTRYPOINT
# =============================================================================

def main():
    res_a = build_nicks_and_rudys()
    res_b = build_game_exchange()
    print(
        f"\nALL DONE:"
        f"\n  Hero A ({OUT_NICKS.name}): {res_a['tris']:,} tris | darkestPNG={res_a['worst_peak']} | "
        f"BOX {res_a['box']}  FLOOR {res_a['floor']}  RAMP {res_a['ramp']}  SILL {res_a['sill']}"
        f"\n  Hero B ({OUT_GAME.name}): {res_b['tris']:,} tris | darkestPNG={res_b['worst_peak']} | "
        f"BOX {res_b['box']}  FLOOR {res_b['floor']}  RAMP {res_b['ramp']}  SILL {res_b['sill']}"
    )
    if DRY:
        print("dry run passed (no Blender, nothing written)")
        return
    if RENDER_DIR is not None:
        render_inspection_sheet(RENDER_DIR)


if __name__ == "__main__":
    try:
        main()
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
