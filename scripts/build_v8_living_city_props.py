#!/usr/bin/env python3
"""
V8 LIVING CITY PROPS — 16 Portland neighborhood props + collision-clean placement table (Blender 5.3)
------------------------------------------------------------------------------------------------------
Run:
  /Applications/Blender.app/Contents/MacOS/Blender --background --python scripts/build_v8_living_city_props.py
  (GLBs that already exist are kept untouched; append  -- --rebuild-glbs  to re-export all 16.)

Placement runs in two stages. The HERO stage dresses the blocks around Station 9, Hawthorne, Belmont & Laurelhurst
Park with a fixed random seed, so its records never move. The CITY stage then adds props out to CITY_R (1,650 m)
across all of FMA 09 under exactly the same clearance rules, using its own seed.

Outputs:
  godot_sim/assets_v4/<prop>.glb          16 single-mesh props, 60-350 tris, real meters, min_z = 0.000.
                                          Each has its own small PBR atlas (albedo + normal + rough/metal), so a prop
                                          is one draw call per MultiMesh chunk (Little Free Library adds a glass surface).
  godot_sim/data/living_city_props.json   {"<prop>": [[gx, gy, gz, yaw_rad, scale], ...], ...}

Conventions:
  * Every prop FACES Blender +Y (= Godot -Z). yaw is a rotation about Godot +Y, numerically equal to a CCW Blender
    Z rotation, so a prop facing Blender direction (dx, dy) has yaw = atan2(-dx, dy).
  * gy is ray-cast onto the exported terrain / road / sidewalk meshes (the surfaces the player actually sees), taking
    the lowest hit under the footprint so nothing floats. Lawns are rendered 0.16 m below the DEM and verges/sidewalks
    ~0.16 m above it, so a plain DEM height would float or sink props. DEM + offset is the fallback if GLBs are absent.
  * Street positions come from OSM geometry (SE Hawthorne is y = +156, SE Belmont y = +645..+660).

The script re-validates every record at the end and exits non-zero if any rule is broken.
"""

import json
import math
import random
import struct
import sys
import tempfile
import time
import traceback
from collections import defaultdict
from pathlib import Path

import blf
import bmesh
import bpy
import imbuf
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parent
DATA_DIR = ROOT / "data"
OUT_ASSETS = ROOT / "godot_sim" / "assets_v4"
OUT_JSON = ROOT / "godot_sim" / "data" / "living_city_props.json"
sys.path.insert(0, str(SCRIPT_DIR))
from geo_utils import DEMSampler, LocalProjection, clean_ring_xy, point_in_poly_xy  # noqa: E402

TILE = 128          # px per material tile
COLS = 4            # atlas tiles per row
PAD = 3.0 / TILE    # UV inset against mip bleeding
TAU = math.tau


# =============================================================================
# 1. PROCEDURAL PBR TILES (sRGB albedo, height -> normal, roughness, metallic)
# =============================================================================

def _noise(seed, fx, fy, octaves=3):
    """Tileable-ish smooth value noise in 0..1, fx/fy = base cells across the tile."""
    rng = np.random.default_rng(seed)
    out = np.zeros((TILE, TILE)); amp, tot = 1.0, 0.0
    for o in range(octaves):
        nx, ny = max(1, int(fx * 2 ** o)), max(1, int(fy * 2 ** o))
        g = rng.random((ny, nx)); g = np.pad(g, ((0, 1), (0, 1)), mode="wrap")
        x = np.linspace(0, nx, TILE, endpoint=False); y = np.linspace(0, ny, TILE, endpoint=False)
        i, j = x.astype(int), y.astype(int)
        tx, ty = x - i, (y - j)[:, None]
        tx = tx * tx * (3 - 2 * tx); ty = ty * ty * (3 - 2 * ty)
        a = g[j][:, i] * (1 - tx) + g[j][:, i + 1] * tx
        b = g[j + 1][:, i] * (1 - tx) + g[j + 1][:, i + 1] * tx
        out += amp * (a * (1 - ty) + b * ty); tot += amp; amp *= 0.5
    return out / tot


_U = (np.arange(TILE) + 0.5) / TILE
UU, VV = np.meshgrid(_U, _U)      # row 0 = v 0 (Blender images are bottom-up)


def _rgb(c):
    return np.ones((TILE, TILE, 3)) * np.array(c)


def _tint(c, field, lo, hi):
    return np.clip(_rgb(c) * (lo + (hi - lo) * field)[..., None], 0, 1)


def _mix(a, b, t):
    return a * (1 - t[..., None]) + b * t[..., None]


def _text_mask(lines):
    """Rasterise centred text lines [(text, v_center, px_size)] to a 0..1 mask through blf."""
    ib = imbuf.new((TILE, TILE))
    with blf.bind_imbuf(0, ib):
        blf.color(0, 1, 1, 1, 1)
        for txt, vc, size in lines:
            blf.size(0, size)
            w, h = blf.dimensions(0, txt)
            if w > TILE - 10:
                size *= (TILE - 10) / w; blf.size(0, size); w, h = blf.dimensions(0, txt)
            blf.position(0, (TILE - w) / 2, vc * TILE - h / 2, 0)
            blf.draw_buffer(0, txt)
    with tempfile.TemporaryDirectory() as td:
        fp = str(Path(td) / "t.png"); imbuf.write(ib, filepath=fp)
        im = bpy.data.images.load(fp); a = np.array(im.pixels[:]).reshape(TILE, TILE, 4)[:, :, 0]
        bpy.data.images.remove(im)
    return np.clip(a, 0, 1)


def tile_plastic(c, seed=1, rough=0.46):
    n = _noise(seed, 5, 5); sp = _noise(seed + 9, 40, 40, 1)
    return _tint(c, n, 0.94, 1.05), sp * 0.22, rough + 0.12 * n, 0.0 * n


def tile_paint(c, seed=2, rough=0.34, metal=0.25):
    n = _noise(seed, 4, 4); wear = np.clip((_noise(seed + 5, 14, 14) - 0.70) * 5, 0, 1)
    return _mix(_tint(c, n, 0.90, 1.08), _rgb([v * 0.6 + 0.05 for v in c]), wear * 0.5), n * 0.25, rough + 0.2 * wear, metal * (1 - wear * 0.5)


def tile_steel(c, seed=3, rough=0.40, metal=0.75):
    n = _noise(seed, 3, 50, 2)
    return _tint(c, n, 0.82, 1.12), n * 0.3, rough + 0.15 * n, metal + 0 * n


def tile_wood(c, seed=4, rough=0.72):
    warp = _noise(seed, 2, 5, 2)
    grain = 0.5 + 0.5 * np.sin((VV * 15 + warp * 4.5) * TAU)
    fine = _noise(seed + 3, 4, 60, 2)
    f = 0.32 * grain + 0.68 * fine
    return _tint(c, f, 0.78, 1.10), f * 0.6, rough + 0.14 * (1 - f), 0.0 * f


def tile_clay(c, seed=5):
    n = _noise(seed, 5, 5); bloom = np.clip((_noise(seed + 7, 6, 4) - 0.55) * 3, 0, 1)
    return _mix(_tint(c, n, 0.82, 1.10), _rgb((0.86, 0.72, 0.62)), bloom * 0.35), n * 0.5, 0.82 + 0.1 * n, 0.0 * n


def tile_soil(seed=6):
    n = _noise(seed, 20, 20, 3)
    return _tint((0.20, 0.13, 0.085), n, 0.45, 1.5), n * 1.6, 0.95 + 0 * n, 0.0 * n


def tile_leaf(c, seed=7):
    n = _noise(seed, 6, 6); mid = np.exp(-((VV - 0.5) / 0.035) ** 2)
    veins = np.clip(np.sin((UU * 9 - np.abs(VV - 0.5) * 7) * TAU) - 0.55, 0, 1)
    a = _tint(c, n * 0.5 + UU * 0.5, 0.62, 1.25)
    return _mix(a, _rgb((0.55, 0.72, 0.30)), np.clip(mid * 0.7 + veins * 0.35, 0, 1)), veins + mid, 0.52 + 0.1 * n, 0.0 * n


def tile_fur(back, belly, seed=8, rough=0.80, contrast=0.30):
    """u runs along the body, v is height off the ground: pale legs/belly blend up into the darker saddle."""
    streak = _noise(seed, 26, 40, 2); clump = _noise(seed + 4, 6, 8, 2)
    t = np.clip((VV - 0.30) / 0.42 + (clump - 0.5) * 0.18, 0, 1); t = t * t * (3 - 2 * t)
    a = _mix(_rgb(belly), _rgb(back), t)
    f = 0.65 * streak + 0.35 * clump
    return np.clip(a * (1 - contrast + 2 * contrast * f)[..., None], 0, 1), f * 0.45, rough - 0.12 * f, 0.0 * f


def tile_flat(c, rough=0.6, metal=0.0):
    z = np.zeros((TILE, TILE))
    return _rgb(c), z, z + rough, z + metal


def tile_canvas(c, seed=10):
    weave = 0.5 + 0.25 * np.sin(UU * 60 * TAU) + 0.25 * np.sin(VV * 60 * TAU); n = _noise(seed, 3, 3)
    return _tint(c, 0.4 * weave + 0.6 * n, 0.86, 1.08), weave * 0.5, 0.88 + 0 * n, 0.0 * n


def tile_reflective():
    hexa = 0.5 + 0.5 * np.sin(UU * 26 * TAU) * np.sin(VV * 26 * TAU)
    return _tint((0.93, 0.94, 0.95), hexa, 0.90, 1.04), hexa * 0.3, 0.22 + 0 * hexa, 0.15 + 0 * hexa


def tile_louver(c, n=15):
    p = (VV * n) % 1.0
    slot = np.clip((p - 0.62) * 9, 0, 1) * np.clip((0.98 - p) * 20, 0, 1)
    edge = ((UU < 0.05) | (UU > 0.95) | (VV < 0.04) | (VV > 0.96)).astype(float); slot = slot * (1 - edge)
    d = _noise(12, 6, 6)
    return _mix(_tint(c, d, 0.90, 1.07), _rgb((0.03, 0.032, 0.035)), slot), (1 - slot) * 2.2 + 0.5 * p, 0.48 + 0.3 * slot, 0.35 * (1 - slot)


def tile_books(seed=13, n=16):
    """n spine swatches across u, each with a title band."""
    rng = np.random.default_rng(seed)
    pal = [(0.72, 0.13, 0.11), (0.10, 0.30, 0.55), (0.93, 0.72, 0.15), (0.12, 0.42, 0.26), (0.90, 0.87, 0.78), (0.47, 0.17, 0.42),
           (0.90, 0.42, 0.12), (0.10, 0.52, 0.56), (0.20, 0.20, 0.25), (0.83, 0.35, 0.45), (0.38, 0.55, 0.75), (0.60, 0.62, 0.22),
           (0.55, 0.30, 0.16), (0.80, 0.20, 0.30), (0.25, 0.25, 0.55), (0.95, 0.60, 0.45)]
    a = np.zeros((TILE, TILE, 3)); idx = np.minimum((UU * n).astype(int), n - 1)
    for i in range(n):
        a[idx == i] = pal[i % len(pal)]
        lo = 0.52 + 0.2 * rng.random(); lt = 0.95 if sum(pal[i % len(pal)]) < 1.6 else 0.15
        p = (UU * n) % 1.0
        a[(idx == i) & (VV > lo) & (VV < lo + 0.20) & (p > 0.3) & (p < 0.7)] = (lt, lt * 0.95, lt * 0.8)
        a[(idx == i) & (VV > 0.12) & (VV < 0.16)] = (lt, lt * 0.9, lt * 0.6)
    p = (UU * n) % 1.0
    return a, np.sin(p * math.pi) * 2.0, 0.62 + 0 * p, 0.0 * p


def tile_label(bg, fg, lines, frame=True, rough=0.5):
    m = _text_mask(lines)
    if frame:
        e = np.minimum(np.minimum(UU, 1 - UU), np.minimum(VV, 1 - VV)); m = np.maximum(m, ((e > 0.035) & (e < 0.055)).astype(float))
    return _mix(_rgb(bg), _rgb(fg), m), m * 0.4, rough + 0 * m, 0.0 * m


def tile_cart_label(bg, word):
    """White hot-stamp: three chasing arrows ring + word."""
    m = _text_mask([(word, 0.20, 24), ("PORTLAND", 0.06, 13)])
    dx, dy = UU - 0.5, VV - 0.62
    r = np.hypot(dx, dy); th = (np.arctan2(dy, dx) / TAU * 3) % 1.0
    ring = ((np.abs(r - 0.20) < 0.045) & (th > 0.10) & (th < 0.74)).astype(float)
    head = ((th >= 0.74) & (np.abs(r - 0.20) < 0.095 * (1.0 - (th - 0.74) / 0.26))).astype(float)
    m = np.clip(m + ring + head, 0, 1)
    base, h, rg, mt = tile_plastic(bg)
    return _mix(base, _rgb((0.92, 0.93, 0.92)), m * 0.92), h, rg, mt


# =============================================================================
# 2. LOW-POLY MESH BUILDER (every part carries tile-local UVs)
# =============================================================================

def rot(ax=0.0, ay=0.0, az=0.0):
    return Matrix.Rotation(az, 3, "Z") @ Matrix.Rotation(ay, 3, "Y") @ Matrix.Rotation(ax, 3, "X")


class Prop:
    def __init__(self, name, smooth_deg=50.0, double_sided=False, weighted=True):
        self.name, self.smooth, self.double, self.weighted = name, math.radians(smooth_deg), double_sided, weighted
        self.v, self.f, self.tiles, self.tile_ix = [], [], [], {}
        self.rng = random.Random(name)
        self.vn = []              # sculpted normals for the first len(vn) vertices (see fuse)

    def tile(self, key, spec):
        self.tile_ix[key] = len(self.tiles); self.tiles.append(spec); return key

    def _face(self, ids, uvs, tile, kind="solid"):
        self.f.append((tuple(ids), tuple(uvs), self.tile_ix[tile] if tile != "GLASS" else -1, kind))

    # -- primitives ---------------------------------------------------------
    def box(self, c, s, tile, R=None, min_ext=0.12, skip=(), taper=None):
        """Box at centre c with size s. UV u follows the longest axis (wood grain). skip: subset of '-x+x-y+y-z+z'."""
        R = R or Matrix.Identity(3); c = Vector(c); h = [x * 0.5 for x in s]
        tx, ty = taper or (1.0, 1.0)      # scale of the +Z end
        base = len(self.v)
        for sz in (-1, 1):
            kx, ky = (1, 1) if sz < 0 else (tx, ty)
            for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                self.v.append(c + R @ Vector((sx * h[0] * kx, sy * h[1] * ky, sz * h[2])))
        scale = max(max(s), min_ext)
        ou = self.rng.random(); ov = self.rng.random()
        faces = {"-z": ((0, 3, 2, 1), 0, 1), "+z": ((4, 5, 6, 7), 0, 1), "-y": ((0, 1, 5, 4), 0, 2),
                 "+x": ((1, 2, 6, 5), 1, 2), "+y": ((2, 3, 7, 6), 0, 2), "-x": ((3, 0, 4, 7), 1, 2)}
        cs = [(-h[0], -h[1], -h[2]), (h[0], -h[1], -h[2]), (h[0], h[1], -h[2]), (-h[0], h[1], -h[2]),
              (-h[0], -h[1], h[2]), (h[0], -h[1], h[2]), (h[0], h[1], h[2]), (-h[0], h[1], h[2])]
        for k, (ids, a, b) in faces.items():
            if k in skip:
                continue
            if s[b] > s[a]:
                a, b = b, a
            fu, fv = s[a] / scale, s[b] / scale
            uvs = [((cs[i][a] / s[a] + 0.5) * fu + ou * (1 - fu), (cs[i][b] / s[b] + 0.5) * fv + ov * (1 - fv)) for i in ids]
            self._face([base + i for i in ids], uvs, tile)

    def loft(self, rings, tile, cap0=None, cap1=None, tiles=None, captile=None, u_along=True):
        """Skin closed rings. cap: 'flat' or an apex point. tiles: per-span tile override."""
        n = len(rings[0]); base = len(self.v)
        for r in rings:
            self.v.extend(Vector(p) for p in r)
        cen = [sum((Vector(p) for p in r), Vector()) / n for r in rings]
        lens = [0.0]
        for i in range(1, len(rings)):
            lens.append(lens[-1] + max((cen[i] - cen[i - 1]).length, 0.5 * (Vector(rings[i][0]) - Vector(rings[i - 1][0])).length))
        tot = max(lens[-1], 1e-6)
        for i in range(len(rings) - 1):
            t = tiles[i] if tiles and tiles[i] else tile
            u0, u1 = (0.0, 1.0) if (tiles and tiles[i]) else (lens[i] / tot, lens[i + 1] / tot)
            for j in range(n):
                k = (j + 1) % n; v0, v1 = j / n, (j + 1) / n
                uv = [(u0, v0), (u0, v1), (u1, v1), (u1, v0)]
                if not u_along:
                    uv = [(b, a) for a, b in uv]
                self._face([base + i * n + j, base + i * n + k, base + (i + 1) * n + k, base + (i + 1) * n + j], uv, t)
        for cap, ri in ((cap0, 0), (cap1, len(rings) - 1)):
            if cap is None:
                continue
            ct = captile or tile; ids = [base + ri * n + j for j in range(n)]
            pts = [Vector(p) for p in rings[ri]]
            if cap == "flat":
                e1 = (pts[0] - cen[ri]).normalized(); nn = (pts[1] - pts[0]).cross(pts[2] - pts[1]).normalized(); e2 = nn.cross(e1)
                rad = max(max((p - cen[ri]).length for p in pts), 1e-6)
                self._face(ids, [(0.5 + 0.48 * (p - cen[ri]).dot(e1) / rad, 0.5 + 0.48 * (p - cen[ri]).dot(e2) / rad) for p in pts], ct)
            else:
                a = len(self.v); self.v.append(Vector(cap)); ue = 0.0 if ri == 0 else 1.0
                for j in range(n):
                    self._face([ids[j], ids[(j + 1) % n], a], [(ue, j / n), (ue, (j + 1) / n), (ue, (j + 0.5) / n)], ct)

    def lathe(self, prof, seg, tile, c=(0, 0, 0), R=None, phase=0.0, **kw):
        """prof = [(radius, z)...] revolved about local Z."""
        R = R or Matrix.Identity(3); c = Vector(c)
        rings = [[c + R @ Vector((r * math.cos(phase + TAU * j / seg), r * math.sin(phase + TAU * j / seg), z)) for j in range(seg)] for r, z in prof]
        self.loft(rings, tile, u_along=False, **kw)

    def tube(self, pts, r, seg, tile, cap0=None, cap1=None):
        """Round bar along a polyline; r is a scalar or a per-point list."""
        pts = [Vector(p) for p in pts]; rs = r if isinstance(r, (list, tuple)) else [r] * len(pts)
        rings = []
        for i, p in enumerate(pts):
            d = (pts[min(i + 1, len(pts) - 1)] - pts[max(i - 1, 0)]).normalized()
            ref = Vector((0, 0, 1)) if abs(d.z) < 0.9 else Vector((0, 1, 0))
            a = d.cross(ref).normalized(); b = d.cross(a)
            rings.append([p + a * rs[i] * math.cos(TAU * j / seg) + b * rs[i] * math.sin(TAU * j / seg) for j in range(seg)])
        self.loft(rings, tile, cap0=cap0, cap1=cap1)

    def extrude(self, prof, axis, a0, a1, tile, captile=None):
        """Extrude a closed 2D profile along 'x' (prof=(y,z)) or 'y' (prof=(x,z))."""
        mk = (lambda p, a: (a, p[0], p[1])) if axis == "x" else (lambda p, a: (p[0], a, p[1]))
        self.loft([[mk(p, a0) for p in prof], [mk(p, a1) for p in prof]], tile, cap0="flat", cap1="flat", captile=captile, u_along=False)

    def quad(self, pts, tile, uv=(0, 0, 1, 1), kind="solid"):
        """Decal/sheet quad: pts = BL, BR, TR, TL seen from its front."""
        b = len(self.v); self.v.extend(Vector(p) for p in pts); u0, v0, u1, v1 = uv
        self._face([b, b + 1, b + 2, b + 3], [(u0, v0), (u1, v0), (u1, v1), (u0, v1)], tile, kind if kind != "solid" else "fixed")

    # -- finish ---------------------------------------------------------------
    def tri_count(self):
        return sum(len(f[0]) - 2 for f in self.f)

    def fit(self, size_y, size_z):
        """Scale to a target Y length (X follows) and height, seated on z=0 and centred in X/Y."""
        lo = [min(p[k] for p in self.v) for k in range(3)]; hi = [max(p[k] for p in self.v) for k in range(3)]
        k = size_y / (hi[1] - lo[1]); kz = size_z / (hi[2] - lo[2])
        self.v = [Vector(((p[0] - (lo[0] + hi[0]) / 2) * k, (p[1] - (lo[1] + hi[1]) / 2) * k, (p[2] - lo[2]) * kz)) for p in self.v]

    def seat(self):
        z = min(p[2] for p in self.v); self.v = [p - Vector((0, 0, z)) for p in self.v]

    def _atlas(self):
        rows = max(1, math.ceil(len(self.tiles) / COLS)); rows = 2 ** math.ceil(math.log2(rows))
        W, H = COLS * TILE, rows * TILE
        alb, nor, orm = np.ones((H, W, 4)), np.ones((H, W, 4)), np.ones((H, W, 4))
        alb[..., :3] = 0.5; nor[..., :3] = (0.5, 0.5, 1.0); orm[..., 1] = 0.7; orm[..., 2] = 0.0
        for i, (a, h, r, m) in enumerate(self.tiles):
            y, x = (i // COLS) * TILE, (i % COLS) * TILE; s = np.s_[y:y + TILE, x:x + TILE]
            gy, gx = np.gradient(h); n = np.dstack((-gx * 2.2, -gy * 2.2, np.ones_like(gx))); n /= np.linalg.norm(n, axis=2, keepdims=True)
            alb[s][..., :3] = np.clip(a, 0, 1); nor[s][..., :3] = n * 0.5 + 0.5
            orm[s][..., 1] = np.clip(r, 0.04, 1); orm[s][..., 2] = np.clip(m, 0, 1)
        out = []
        for suf, arr, cs in (("albedo", alb, "sRGB"), ("normal", nor, "Non-Color"), ("orm", orm, "Non-Color")):
            im = bpy.data.images.new(f"{self.name}_{suf}", W, H, alpha=False); im.colorspace_settings.name = cs
            im.pixels.foreach_set(arr.astype(np.float32).ravel()); im.update(); im.pack(); out.append(im)
        return out, rows

    def fuse(self, tile, target, voxel=0.008):
        """Merge everything built so far into one continuous sculpted skin: voxel-union a subdivided copy, smooth it,
        decimate to `target` tris and keep the high-res normals. UVs become a side projection (u = length, v = height)."""
        me = bpy.data.meshes.new("raw"); bm = bmesh.new(); vs = [bm.verts.new(q) for q in self.v]
        for ids, *_ in self.f: bm.faces.new([vs[i] for i in ids])
        bmesh.ops.holes_fill(bm, edges=[e for e in bm.edges if e.is_boundary], sides=8); bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(me); bm.free(); ob = bpy.data.objects.new("raw", me); bpy.context.scene.collection.objects.link(ob)
        ob.modifiers.new("s", "SUBSURF").levels = 2
        m = ob.modifiers.new("r", "REMESH"); m.mode = "VOXEL"; m.voxel_size = voxel
        m = ob.modifiers.new("sm", "SMOOTH"); m.iterations = 5; m.factor = 0.5
        def bake():
            ev = ob.evaluated_get(bpy.context.evaluated_depsgraph_get()); q = ev.to_mesh()
            out = ([v.co.copy() for v in q.vertices], [v.normal.copy() for v in q.vertices], [tuple(t.vertices) for t in q.polygons]); ev.to_mesh_clear(); return out
        co, no, fa = bake(); tree = BVHTree.FromPolygons(co, fa); total = sum(len(t) - 2 for t in fa)
        d = ob.modifiers.new("d", "DECIMATE"); k = target / total
        for _ in range(12):
            d.ratio = k; v2, _, f2 = bake(); n = sum(len(t) - 2 for t in f2)
            if n <= target: break
            k *= 0.985 * target / n
        bpy.data.objects.remove(ob)
        ys = [q.y for q in v2]; zs = [q.z for q in v2]; y0, sy, z0, sz = min(ys), max(ys) - min(ys), min(zs), max(zs) - min(zs)
        self.v, self.f = v2, []; self.vn = []
        for q in v2:
            loc, _, ix, _ = tree.find_nearest(q); w = [1.0 / ((co[i] - loc).length + 1e-5) for i in fa[ix]]
            self.vn.append(sum((no[i] * a for i, a in zip(fa[ix], w)), Vector()).normalized())
        f2 = list({frozenset(t): t for t in f2}.values())      # collapse can leave doubled faces on thin paws
        for t in f2: self._face(t, [((v2[i].y - y0) / sy, (v2[i].z - z0) / sz) for i in t], tile)

    def finish(self, path):
        (alb, nor, orm), rows = self._atlas()
        mat = bpy.data.materials.new(f"LCP_{self.name}"); mat.use_backface_culling = not self.double
        nt = mat.node_tree; bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
        def tex(im):
            t = nt.nodes.new("ShaderNodeTexImage"); t.image = im; return t
        nt.links.new(tex(alb).outputs["Color"], bsdf.inputs["Base Color"])
        sep = nt.nodes.new("ShaderNodeSeparateColor"); nt.links.new(tex(orm).outputs["Color"], sep.inputs["Color"])
        nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"]); nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])
        nm = nt.nodes.new("ShaderNodeNormalMap"); nt.links.new(tex(nor).outputs["Color"], nm.inputs["Color"])
        nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])

        bm = bmesh.new(); uvl = bm.loops.layers.uv.new("UVMap")
        vs = [bm.verts.new(p) for p in self.v]; solids, sheets = [], []
        for ids, uvs, ti, kind in self.f:
            f = bm.faces.new([vs[i] for i in ids]); f.smooth = True; f.material_index = 1 if ti < 0 else 0
            cx, cy = (ti % COLS, ti // COLS) if ti >= 0 else (0, 0)
            for lp, (u, v) in zip(f.loops, uvs):
                u = PAD + min(max(u, 0), 1) * (1 - 2 * PAD); v = PAD + min(max(v, 0), 1) * (1 - 2 * PAD)
                lp[uvl].uv = ((cx + u) / COLS, (cy + v) / rows)
            if kind == "solid": solids.append(f)
            elif kind == "up": sheets.append(f)
        bmesh.ops.recalc_face_normals(bm, faces=solids)
        for f in sheets:
            f.normal_update()
            if f.normal.z < 0: f.normal_flip()
        for e in bm.edges:
            e.smooth = len(e.link_faces) == 2 and e.calc_face_angle(0.0) < self.smooth
        tris = self.tri_count()
        me = bpy.data.meshes.new(self.name); bm.to_mesh(me); bm.free()
        me.materials.append(mat)
        if any(f[2] < 0 for f in self.f):
            g = bpy.data.materials.new(f"LCP_{self.name}_glass"); g.use_backface_culling = True
            b = next(n for n in g.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
            b.inputs["Base Color"].default_value = (0.62, 0.74, 0.78, 1); b.inputs["Roughness"].default_value = 0.06
            b.inputs["Alpha"].default_value = 0.22; g.surface_render_method = "BLENDED"; me.materials.append(g)
        ob = bpy.data.objects.new(self.name, me); bpy.context.scene.collection.objects.link(ob)
        if self.vn:
            nn = [Vector(c.vector) for c in me.corner_normals]
            for li, lp in enumerate(me.loops):
                if lp.vertex_index < len(self.vn): nn[li] = self.vn[lp.vertex_index]
            me.normals_split_custom_set(nn)
        if self.weighted:
            m = ob.modifiers.new("wn", "WEIGHTED_NORMAL"); m.keep_sharp = True
        bpy.ops.object.select_all(action="DESELECT"); ob.select_set(True)
        bpy.ops.export_scene.gltf(filepath=str(path), export_format="GLB", use_selection=True, export_apply=True,
                                  export_yup=True, export_materials="EXPORT", export_animations=False)
        lo = [min(p[k] for p in self.v) for k in range(3)]; hi = [max(p[k] for p in self.v) for k in range(3)]
        assert 60 <= tris <= 350, f"{self.name}: {tris} tris outside 60..350"
        assert abs(lo[2]) < 1e-5, f"{self.name}: min_z = {lo[2]}"
        return tris, lo, hi


def rrect(w, d, ch, z, cx=0.0, cy=0.0):
    a, b = w / 2, d / 2
    return [(cx + x, cy + y, z) for x, y in ((a, -b + ch), (a, b - ch), (a - ch, b), (-a + ch, b), (-a, b - ch), (-a, -b + ch), (-a + ch, -b), (a - ch, -b))]


# =============================================================================
# 3. THE 16 PROPS (front = +Y)
# =============================================================================

def make_cart(name, color, word):
    p = Prop(name)
    p.tile("body", tile_plastic(color)); p.tile("lid", tile_plastic([c * 0.82 for c in color], 21, 0.42))
    p.tile("blk", tile_plastic((0.055, 0.055, 0.06), 22, 0.7)); p.tile("lab", tile_cart_label(color, word))
    # Tapered tub with rolled rim. Handle side = -Y (against the house), label side = +Y
    p.loft([rrect(0.45, 0.46, 0.05, 0.0, cy=0.05), rrect(0.53, 0.58, 0.06, 0.86, cy=0.035), rrect(0.59, 0.64, 0.06, 0.88, cy=0.035),
            rrect(0.59, 0.64, 0.06, 0.935, cy=0.035)], "body", cap0="flat", u_along=False)
    # Domed, overhanging hinged lid
    p.loft([rrect(0.62, 0.68, 0.07, 0.935, cy=0.02), rrect(0.62, 0.68, 0.07, 0.975, cy=0.02), rrect(0.50, 0.54, 0.08, 1.06, cy=0.02)],
           "lid", cap0="flat", cap1="flat", u_along=False)
    p.box((0, 0.350, 0.945), (0.20, 0.020, 0.030), "lid")                                    # lid lift lip
    p.tube([(-0.24, -0.343, 0.965), (0.24, -0.343, 0.965)], 0.017, 6, "blk", "flat", "flat")  # grab handle
    for sx in (-1, 1):
        p.box((sx * 0.22, -0.310, 0.935), (0.035, 0.08, 0.075), "body", skip=("+y",))
        p.lathe([(0.115, -0.030), (0.115, 0.030)], 12, "blk", c=(sx * 0.262, -0.185, 0.115), R=rot(ay=math.pi / 2), cap0="flat", cap1="flat")
    p.box((0, -0.185, 0.115), (0.47, 0.03, 0.03), "blk", skip=("-x", "+x"))                    # axle
    zf = lambda z: 0.28 + 0.045 * z / 0.86 + 0.003                                               # front wall batter
    p.quad([(0.17, zf(0.42), 0.42), (-0.17, zf(0.42), 0.42), (-0.17, zf(0.76), 0.76), (0.17, zf(0.76), 0.76)], "lab")
    return p


def make_trash_can():
    p = Prop("trash_can_city")
    p.tile("steel", tile_paint((0.085, 0.105, 0.10), 31, 0.38, 0.45)); p.tile("liner", tile_plastic((0.035, 0.037, 0.04), 32, 0.8))
    p.tile("lab", tile_label((0.09, 0.30, 0.42), (0.95, 0.95, 0.93), [("KEEP", 0.72, 26), ("PORTLAND", 0.5, 20), ("CLEAN", 0.28, 26)]))
    p.lathe([(0.225, 0.05), (0.225, 0.72)], 10, "liner")
    p.lathe([(0.255, 0.0), (0.270, 0.055), (0.225, 0.075)], 12, "steel")
    for i in range(14):                                                                        # vertical slats
        a = TAU * (i + 0.5) / 14
        p.box((0.250 * math.cos(a), 0.250 * math.sin(a), 0.395), (0.018, 0.076, 0.68), "steel", R=rot(az=a), skip=("-x", "-z", "+z"))
    p.lathe([(0.255, 0.70), (0.290, 0.715), (0.290, 0.765), (0.235, 0.775)], 12, "steel")
    for i in range(4):
        a = TAU * (i + 0.5) / 4
        p.box((0.235 * math.cos(a), 0.235 * math.sin(a), 0.83), (0.022, 0.035, 0.14), "steel", R=rot(az=a), skip=("-z", "+z"))
    p.lathe([(0.272, 0.875), (0.265, 0.905), (0.185, 0.975)], 12, "steel", cap0="flat", cap1=(0, 0, 1.02))
    p.quad([(0.085, 0.262, 0.40), (-0.085, 0.262, 0.40), (-0.085, 0.262, 0.60), (0.085, 0.262, 0.60)], "lab")
    return p


def make_usps():
    p = Prop("mailbox_usps_blue")
    navy = (0.035, 0.10, 0.30)
    p.tile("blue", tile_paint(navy, 41, 0.32, 0.20)); p.tile("dark", tile_paint((0.02, 0.05, 0.16), 42, 0.45, 0.2))
    p.tile("mail", tile_label((0.95, 0.96, 0.97), navy, [("U.S. MAIL", 0.66, 26), ("UNITED STATES", 0.36, 14), ("POSTAL SERVICE", 0.22, 14)], False))
    p.tile("hrs", tile_label((0.94, 0.94, 0.92), (0.10, 0.12, 0.2), [("PICKUP", 0.80, 20), ("MON-FRI 5:00", 0.58, 15), ("SAT 3:00", 0.40, 15), ("97214", 0.18, 17)]))
    p.tile("steel", tile_steel((0.62, 0.64, 0.67), 43))
    d = 0.255; zc = 0.99
    prof = [(-d, 0.29), (d, 0.29), (d, zc)] + [(d * math.cos(a), zc + d * math.sin(a)) for a in [math.pi * k / 10 for k in range(1, 10)]] + [(-d, zc)]
    p.extrude(prof, "x", -0.255, 0.255, "blue")
    p.box((0, 0, 0.31), (0.54, 0.54, 0.045), "dark")                                            # base flange
    for sx in (-1, 1):
        for sy in (-1, 1):
            p.box((sx * 0.222, sy * 0.222, 0.155), (0.055, 0.055, 0.27), "blue", skip=("+z", "-z"))
            p.box((sx * 0.228, sy * 0.228, 0.010), (0.085, 0.085, 0.020), "dark", skip=("-z",))
        p.quad([(sx * 0.2585, -sx * 0.20, 0.76), (sx * 0.2585, sx * 0.20, 0.76), (sx * 0.2585, sx * 0.20, 0.96), (sx * 0.2585, -sx * 0.20, 0.96)], "mail")
    # Pull-down mail chute on the hood + handle bar
    a = math.radians(36); n = Vector((0, math.cos(a), math.sin(a))); c = Vector((0, 0, zc)) + n * 0.262
    p.box(c, (0.40, 0.030, 0.17), "dark", R=rot(ax=a))
    p.tube([(-0.15, *(c + n * 0.045)[1:]), (0.15, *(c + n * 0.045)[1:])], 0.012, 5, "steel", "flat", "flat")
    for sx in (-1, 1):
        p.box((sx * 0.135, *(c + n * 0.028)[1:]), (0.018, 0.045, 0.018), "steel", R=rot(ax=a), skip=("-y", "+y"))
    p.box((0, 0.262, 0.52), (0.40, 0.016, 0.34), "blue", skip=("-y",))                           # collection door
    p.quad([(0.10, 0.2725, 0.46), (-0.10, 0.2725, 0.46), (-0.10, 0.2725, 0.64), (0.10, 0.2725, 0.64)], "hrs")
    p.quad([(0.19, 0.2585, 0.78), (-0.19, 0.2585, 0.78), (-0.19, 0.2585, 0.95), (0.19, 0.2585, 0.95)], "mail")
    return p


def make_post_mailbox():
    p = Prop("mailbox_porch_post")
    p.tile("wood", tile_wood((0.60, 0.42, 0.27), 51)); p.tile("box", tile_paint((0.15, 0.17, 0.18), 52, 0.36, 0.55))
    p.tile("red", tile_paint((0.80, 0.07, 0.05), 53, 0.35, 0.1)); p.tile("steel", tile_steel((0.70, 0.71, 0.73), 54))
    p.tile("num", tile_label((0.15, 0.17, 0.18), (0.93, 0.90, 0.78), [("1722", 0.5, 44)], False))
    p.box((0, -0.06, 0.50), (0.095, 0.095, 1.00), "wood", skip=("-z",))
    p.box((0, -0.06, 1.012), (0.13, 0.13, 0.025), "wood"); p.box((0, -0.06, 1.045), (0.12, 0.12, 0.045), "wood", taper=(0.1, 0.1), skip=("-z",))
    p.box((0, 0.10, 0.80), (0.075, 0.42, 0.075), "wood")
    p.box((0, 0.10, 0.665), (0.055, 0.30, 0.055), "wood", R=rot(ax=math.radians(40)))
    p.box((0, 0.17, 0.850), (0.17, 0.46, 0.022), "wood")
    w = 0.085; z0, zc = 0.861, 0.965
    # The box sits forward of the post, door toward +Y
    prof = [(-w, z0), (w, z0), (w, zc)] + [(w * math.cos(a), zc + w * math.sin(a)) for a in [math.pi * k / 8 for k in range(1, 8)]] + [(-w, zc)]
    p.extrude(prof, "y", 0.005, 0.42, "box")
    k = 1.07; prof2 = [(x * k, (z - zc) * k + zc) for x, z in prof]
    p.extrude(prof2, "y", 0.42, 0.436, "box")
    p.box((0, 0.446, 1.020), (0.030, 0.022, 0.018), "steel", skip=("-y",))
    p.quad([(0.065, 0.4375, 0.895), (-0.065, 0.4375, 0.895), (-0.065, 0.4375, 0.985), (0.065, 0.4375, 0.985)], "num")
    p.box((0.093, 0.20, 1.02), (0.010, 0.018, 0.17), "red"); p.box((0.093, 0.232, 1.085), (0.010, 0.082, 0.048), "red")
    return p


def make_lfl():
    p = Prop("little_free_library")
    p.tile("cedar", tile_wood((0.66, 0.42, 0.25), 61)); p.tile("teal", tile_wood((0.13, 0.42, 0.43), 62, 0.6)); p.tile("trim", tile_wood((0.93, 0.90, 0.82), 63, 0.55))
    p.tile("roof", tile_wood((0.30, 0.25, 0.22), 64, 0.85)); p.tile("books", tile_books()); p.tile("in", tile_flat((0.42, 0.30, 0.20), 0.8))
    p.tile("sign", tile_label((0.95, 0.91, 0.78), (0.13, 0.30, 0.32), [("LITTLE", 0.76, 27), ("FREE", 0.50, 27), ("LIBRARY", 0.24, 27)]))
    p.tile("brass", tile_steel((0.75, 0.58, 0.28), 65))
    p.box((0, 0, 0.47), (0.095, 0.095, 0.94), "cedar", skip=("-z", "+z"))
    for s in (-1, 1):
        p.box((s * 0.115, 0, 0.83), (0.04, 0.055, 0.29), "cedar", R=rot(ay=s * math.radians(42)), skip=("-z", "+z"))
    W, D, z0, z1 = 0.54, 0.36, 0.94, 1.40; t = 0.022; hw, hd = W / 2, D / 2
    p.box((0, 0, z0), (W + 0.05, D + 0.05, 0.035), "trim")
    p.box((0, -hd + t / 2, (z0 + z1) / 2), (W, t, z1 - z0), "teal", skip=("-z", "+z"))
    for s in (-1, 1):
        p.box((s * (hw - t / 2), 0.0, (z0 + z1) / 2), (t, D, z1 - z0), "teal", skip=("-z", "+z"))
    p.quad([(hw - t, -hd + t + 0.002, z0 + 0.018), (-hw + t, -hd + t + 0.002, z0 + 0.018), (-hw + t, -hd + t + 0.002, z1), (hw - t, -hd + t + 0.002, z1)], "in")
    p.box((0, -0.01, 1.175), (W - 2 * t, D - 0.06, 0.018), "trim", skip=("-x", "+x", "-y"))
    # Two shelves of book spines
    rng = random.Random(9214)
    for zs, room in ((z0 + 0.0175, 0.19), (1.184, 0.185)):
        x = -hw + t + 0.012
        while x < hw - t - 0.055:
            w = rng.uniform(0.042, 0.066); h = room * rng.uniform(0.72, 0.97); yb, yf = -0.10, 0.075 + rng.uniform(-0.02, 0.02)
            k = rng.randrange(16) / 16.0; u0, u1 = k + 0.004, k + 1 / 16.0 - 0.004; b = x + w - 0.003
            p.quad([(b, yf, zs), (x, yf, zs), (x, yf, zs + h), (b, yf, zs + h)], "books", (u0, 0.0, u1, 1.0))
            p.quad([(b, yf, zs + h), (x, yf, zs + h), (x, yb, zs + h), (b, yb, zs + h)], "trim", (0.1, 0.4, 0.5, 0.6))
            x += w
    # Gable ends (prisms), pitched shingle roof with overhang, ridge cap
    zr = 1.60
    for yy, sgn in ((hd - t, 1), (-hd + t, -1)):
        p.extrude([(-hw, z1), (hw, z1), (0, zr)], "y", yy - 0.012, yy + 0.012 + (0.010 if sgn > 0 else 0), "teal")
    slope = math.atan2(zr - z1, hw); L = math.hypot(hw, zr - z1) + 0.085
    for s in (-1, 1):
        mid = Vector((s * (L / 2) * math.cos(slope), 0, zr + 0.022 - (L / 2) * math.sin(slope)))
        p.box(mid, (L, D + 0.15, 0.024), "roof", R=rot(ay=s * slope))
    p.box((0, 0, zr + 0.034), (0.05, D + 0.16, 0.022), "trim", skip=("-z",))
    # Glazed door: frame + pane + knob
    y = hd + 0.004; fz0, fz1 = z0 + 0.02, z1 - 0.005; b = 0.04
    for s in (-1, 1):
        p.box((s * (hw - b / 2), y, (fz0 + fz1) / 2), (b, 0.022, fz1 - fz0), "trim", skip=("-z", "+z"))
    for z in (fz0 + b / 2, fz1 - b / 2):
        p.box((0, y, z), (W - 2 * b, 0.022, b), "trim", skip=("-x", "+x"))
    p.quad([(hw - b, y, fz0 + b), (-hw + b, y, fz0 + b), (-hw + b, y, fz1 - b), (hw - b, y, fz1 - b)], "GLASS")
    p.box((-hw + b / 2, y + 0.018, 1.17), (0.016, 0.018, 0.045), "brass", skip=("-y",))
    yq = hd - t + 0.0235
    p.quad([(0.085, yq, z1 + 0.012), (-0.085, yq, z1 + 0.012), (-0.085, yq, z1 + 0.105), (0.085, yq, z1 + 0.105)], "sign")
    return p


def make_dog(name, coat, golden):
    p = Prop(name, smooth_deg=180.0, weighted=False)
    back, belly, ear = coat
    p.tile("fur", tile_fur(back, belly, 71 if golden else 81, 0.78 if golden else 0.50, 0.17 if golden else 0.18))
    p.tile("ear", tile_fur(ear, ear, 73, 0.80 if golden else 0.52, 0.20)); p.tile("blk", tile_flat((0.028, 0.024, 0.024), 0.28))
    p.tile("collar", tile_canvas((0.10, 0.30, 0.62) if golden else (0.78, 0.06, 0.06), 74))
    f = 1.0 if golden else 0.94          # Labs carry less coat
    # --- Sculpt: overlapping lofts, fused below. Spine rings: (y, z, half-width, up, down, pitch), rump -> muzzle
    R = [(-0.340, 0.480, 0.085 * f, 0.085, 0.110, 0.0), (-0.225, 0.482, 0.140 * f, 0.122, 0.145, 0.0), (-0.050, 0.468, 0.128 * f, 0.118, 0.140 * f, 0.0),
         (0.105, 0.462, 0.150 * f, 0.132, 0.190 * f, 0.0), (0.235, 0.488, 0.142 * f, 0.138, 0.205 * f, 0.30), (0.312, 0.568, 0.112 * f, 0.112, 0.150 * f, 0.66),
         (0.365, 0.655, 0.096 * f, 0.092, 0.112 * f, 0.62), (0.430, 0.722, 0.106, 0.084, 0.092, 0.14), (0.500, 0.720, 0.096, 0.076, 0.082, -0.06),
         (0.548, 0.684, 0.062, 0.046, 0.056, -0.05), (0.648, 0.672, 0.054, 0.042, 0.047, -0.03)]
    def ring(y, z, w, up, dn, pitch, n=10):
        out = []
        for j in range(n):
            a = TAU * j / n - math.pi / 2; s, c = math.sin(a), math.cos(a); h = s * (up if s > 0 else dn)
            out.append((c * w, y - h * math.sin(pitch), z + h * math.cos(pitch)))
        return out
    p.loft([ring(*r) for r in R], "fur", cap0="flat", cap1="flat")
    def leg(rows):
        p.loft([[(x + rx * math.cos(TAU * j / 8), y + ry * math.sin(TAU * j / 8), z) for j in range(8)] for x, y, z, rx, ry in rows], "fur", cap0="flat", cap1="flat")
    for s in (-1, 1):
        leg([(s * 0.070, 0.195, 0.500, 0.060, 0.095), (s * 0.084, 0.195, 0.360, 0.062, 0.092), (s * 0.084, 0.200, 0.235, 0.047, 0.056), (s * 0.084, 0.208, 0.100, 0.040, 0.044),
             (s * 0.084, 0.222, 0.045, 0.047, 0.064), (s * 0.084, 0.228, 0.0, 0.050, 0.072), (s * 0.084, 0.228, -0.012, 0.050, 0.072)])
        leg([(s * 0.070, -0.205, 0.530, 0.070, 0.125), (s * 0.088, -0.200, 0.390, 0.070, 0.118), (s * 0.090, -0.215, 0.265, 0.054, 0.078), (s * 0.088, -0.290, 0.150, 0.038, 0.047),
             (s * 0.088, -0.285, 0.080, 0.037, 0.042), (s * 0.088, -0.262, 0.035, 0.047, 0.066), (s * 0.088, -0.258, 0.0, 0.050, 0.072), (s * 0.088, -0.258, -0.012, 0.050, 0.072)])
    # Tail: feathered plume (golden) or tapered otter tail (lab)
    T = [(-0.260, 0.520, 0.050, 0.045), (-0.370, 0.565, 0.038, 0.056), (-0.455, 0.600, 0.034, 0.082), (-0.530, 0.605, 0.026, 0.070), (-0.585, 0.590, 0.012, 0.022)] if golden else \
        [(-0.260, 0.520, 0.050, 0.045), (-0.360, 0.555, 0.038, 0.040), (-0.440, 0.605, 0.029, 0.031), (-0.515, 0.670, 0.019, 0.020)]
    p.loft([[(w * math.cos(TAU * j / 8), y, z + h * math.sin(TAU * j / 8) * (1.35 if math.sin(TAU * j / 8) < 0 else 0.55)) for j in range(8)] for y, z, w, h in T], "fur", cap0="flat", cap1="flat")
    p.fuse("fur", 296)
    # --- Crisp details seated on the fused skin
    skin = BVHTree.FromPolygons(p.v, [t[0] for t in p.f])
    p.box((0, 0.634, 0.698), (0.038, 0.030, 0.027), "blk", skip=("-y", "-z"), taper=(0.75, 0.8))
    for s in (-1, 1):                                                       # glossy eyes set into the brow
        n = Vector((s * 0.80, 0.52, 0.30)).normalized(); c = skin.ray_cast(Vector((s * 0.018, 0.505, 0.712)), n, 0.2)[0] + n * 0.001; a = n.cross(Vector((0, 0, 1))).normalized(); b = a.cross(n); r = 0.0145
        base = len(p.v); p.v.extend([c + a * r, c + b * r, c - a * r, c - b * r, c + n * 0.011])
        for j in range(4): p._face([base + j, base + (j + 1) % 4, base + 4], [(0, 0), (1, 0), (0.5, 1)], "blk")
        L = 0.165 if golden else 0.140                                       # floppy ears: closed wedges folded over the skull
        A, B = Vector((s * 0.056, 0.388, 0.772)), Vector((s * 0.060, 0.482, 0.768)); O = Vector((s * 0.128, 0.434, 0.738)); T_ = Vector((s * 0.122, 0.466, 0.776 - L)); I = Vector((s * 0.092, 0.412, 0.690))
        b0 = len(p.v); p.v.extend([A, B, O, T_, I])
        for tri in ((0, 1, 2), (0, 2, 3), (2, 1, 3), (0, 3, 4), (3, 1, 4), (1, 0, 4)):
            p._face([b0 + i for i in tri], [(0.1, 0.2), (0.6, 0.8), (0.9, 0.5)], "ear")
    cr = []                                                                 # collar cast from the neck axis onto the skin
    for t in (-0.017, 0.017):
        ax_ = Vector((0, math.cos(0.92), math.sin(0.92))); up = Vector((0, -ax_.z, ax_.y)); c = Vector((0, 0.352, 0.625)) + ax_ * t; row = []
        for j in range(8):
            d = Vector((1, 0, 0)) * math.cos(TAU * j / 8) + up * math.sin(TAU * j / 8); h = skin.ray_cast(c, d, 0.4); row.append(c + d * ((h[3] or 0.1) + 0.017))
        cr.append(row)
    p.loft(cr, "collar", u_along=False)
    p.fit(*((0.88, 0.62) if golden else (0.86, 0.60)))
    return p


def make_adirondack():
    p = Prop("porch_chair_adirondack")
    p.tile("wood", tile_wood((0.70, 0.40, 0.22), 91)); p.tile("wood2", tile_wood((0.62, 0.35, 0.19), 92))
    # Seat slopes down to the back; back leans 22 deg
    sl = math.radians(11); seat = lambda y: 0.335 + (y - 0.30) * math.tan(sl)
    for i in range(5):
        y = 0.33 - i * 0.108
        p.box((0, y, seat(y) + 0.012), (0.54, 0.098, 0.022), "wood", R=rot(ax=sl))
    lean = math.radians(22); by, bz = -0.150, seat(-0.150) + 0.01
    for i, L in enumerate((0.60, 0.68, 0.72, 0.68, 0.60)):
        x = (i - 2) * 0.108; fan = (i - 2) * math.radians(2.2); d = Vector((math.sin(fan), -math.sin(lean), math.cos(lean)))
        p.box(Vector((x, by, bz)) + d * L / 2, (0.098, 0.020, L), "wood", R=rot(ax=lean) @ rot(ay=fan), taper=(1.06, 1.0))
    m = Vector((0, -math.sin(lean), math.cos(lean)))
    p.box(Vector((0, by - 0.022, bz)) + m * 0.46, (0.56, 0.024, 0.07), "wood2", R=rot(ax=lean))
    for s in (-1, 1):
        p.box((s * 0.285, 0.30, 0.27), (0.026, 0.105, 0.54), "wood2")                                # front leg
        p.box((s * 0.325, 0.03, 0.551), (0.135, 0.74, 0.022), "wood")                                # wide arm
        a, b = Vector((s * 0.258, 0.345, 0.300)), Vector((s * 0.258, -0.420, 0.045)); d = b - a        # raked back leg / stringer
        p.box((a + b) / 2, (0.026, d.length, 0.085), "wood2", R=rot(ax=math.atan2(-d.z, -d.y)))
        p.box((s * 0.285, 0.375, 0.485), (0.024, 0.045, 0.11), "wood2", skip=("-y", "+z"))            # arm bracket
    p.box((0, 0.352, 0.300), (0.54, 0.022, 0.085), "wood2", skip=("-x", "+x"))
    p.seat(); return p


def make_plant():
    p = Prop("potted_plant_terracotta", double_sided=True)
    p.tile("clay", tile_clay((0.74, 0.36, 0.21))); p.tile("soil", tile_soil()); p.tile("fern", tile_leaf((0.20, 0.46, 0.13), 101)); p.tile("leaf", tile_leaf((0.36, 0.58, 0.17), 102))
    p.tile("pink", tile_canvas((0.88, 0.22, 0.42), 103)); p.tile("yel", tile_canvas((0.98, 0.74, 0.14), 104))
    p.lathe([(0.112, 0.0), (0.158, 0.265), (0.182, 0.272), (0.185, 0.330), (0.160, 0.332), (0.155, 0.295)], 12, "clay", cap0="flat")
    p.lathe([(0.156, 0.300)], 12, "soil", cap1=(0, 0, 0.318))
    rng = random.Random(5)
    def frond(a, reach, rise, w, tile, droop):
        d = Vector((math.cos(a), math.sin(a), 0)); s = Vector((-d.y, d.x, 0)); base = d * 0.03 + Vector((0, 0, 0.31))
        P = [(base + d * reach * t + Vector((0, 0, rise * t - droop * t * t)), w * k) for t, k in ((0, 0.22), (0.38, 1.0), (0.74, 0.72))]
        tip = base + d * reach + Vector((0, 0, rise - droop)); b = len(p.v)
        for c, hw in P: p.v.extend([c - s * hw, c + s * hw])
        p.v.append(tip); us = (0, 0.4, 0.75)
        for i in range(2):
            p._face([b + 2 * i, b + 2 * i + 2, b + 2 * i + 3, b + 2 * i + 1], [(us[i], 0), (us[i + 1], 0), (us[i + 1], 1), (us[i], 1)], tile, "up")
        p._face([b + 4, b + 6, b + 5], [(us[2], 0), (1, 0.5), (us[2], 1)], tile, "up"); return tip
    for i in range(12): frond(TAU * i / 12 + rng.uniform(-.12, .12), rng.uniform(0.26, 0.31), rng.uniform(0.30, 0.38), 0.040, "fern", rng.uniform(0.24, 0.34))
    tips = [frond(TAU * i / 9 + 0.3 + rng.uniform(-.15, .15), rng.uniform(0.11, 0.18), rng.uniform(0.34, 0.46), 0.036, "leaf", rng.uniform(0.04, 0.10)) for i in range(9)]
    for i, c in enumerate(tips[:7]):                                                            # blooms on the upright leaf tips
        p.lathe([(0.040, 0.0)], 5, "yel" if i % 3 == 0 else "pink", c=c, R=rot(ax=0.35, az=i * 1.7), cap0=c + Vector((0, 0, -0.034)), cap1=c + Vector((0, 0, 0.026)))
    return p


def make_ac():
    p = Prop("ac_condenser_unit", smooth_deg=48)
    p.tile("lou", tile_louver((0.60, 0.60, 0.56))); p.tile("cab", tile_paint((0.63, 0.63, 0.59), 111, 0.42, 0.35)); p.tile("dark", tile_flat((0.035, 0.037, 0.04), 0.75))
    p.tile("pad", tile_clay((0.56, 0.55, 0.52), 112)); p.tile("fan", tile_steel((0.16, 0.17, 0.18), 113))
    p.tile("lab", tile_label((0.90, 0.91, 0.90), (0.12, 0.22, 0.42), [("CASCADE", 0.62, 25), ("HVAC 3-TON", 0.34, 17)]))
    p.box((0, 0, 0.03), (0.76, 0.76, 0.06), "pad", skip=("-z",))
    # Louvred sides (one tile per side) between corner posts
    h = 0.335; zb, zt = 0.06, 0.63
    for k in range(4):
        R = rot(az=k * math.pi / 2); q = [R @ Vector(v) for v in ((h - 0.03, h, zb), (-h + 0.03, h, zb), (-h + 0.03, h, zt), (h - 0.03, h, zt))]; p.quad(q, "lou")
        p.box(R @ Vector((h - 0.012, h - 0.012, (zb + zt) / 2)), (0.05, 0.05, zt - zb), "cab", R=R, skip=("-z", "+z", "-x", "-y"))
    # Top pan: 16-point rounded square -> round fan opening -> recessed throat
    n = 16; ro = 0.285
    sq = lambda s, z: [(max(-s, min(s, 1.4143 * s * math.cos(TAU * j / n))), max(-s, min(s, 1.4143 * s * math.sin(TAU * j / n))), z) for j in range(n)]
    ci = lambda r, z: [(r * math.cos(TAU * j / n), r * math.sin(TAU * j / n), z) for j in range(n)]
    p.loft([sq(0.355, 0.625), sq(0.355, 0.670), ci(ro, 0.690), ci(ro - 0.02, 0.560)], "cab", tiles=[None, None, "dark"], u_along=False)
    p.loft([ci(ro - 0.02, 0.560)], "dark", cap1="flat")
    for k in range(4):                                                                          # pitched fan blades
        a = k * math.pi / 2 + 0.3; R = rot(az=a) @ rot(ax=math.radians(24))
        p.box(rot(az=a) @ Vector((0.145, 0, 0.622)), (0.21, 0.12, 0.006), "fan", R=R, skip=("-z", "-x", "+x"))
    p.lathe([(0.055, 0.60), (0.055, 0.692)], 8, "fan", cap1="flat")
    for k in range(6):                                                                          # wire cage bars
        p.box((0, 0, 0.7085 + 0.0015 * k), (0.575, 0.008, 0.008), "fan", R=rot(az=math.pi * k / 6), skip=("-x", "+x", "-z"))
    ring = lambda r: [ci(r, 0.700), ci(r - 0.012, 0.712)]
    p.loft(ring(0.20), "fan"); 
    p.quad([(0.10, h + 0.004, 0.50), (-0.10, h + 0.004, 0.50), (-0.10, h + 0.004, 0.60), (0.10, h + 0.004, 0.60)], "lab")
    return p


def make_picnic():
    p = Prop("picnic_table_park")
    p.tile("wood", tile_wood((0.57, 0.41, 0.27), 121, 0.80)); p.tile("wood2", tile_wood((0.47, 0.33, 0.21), 122, 0.84)); p.tile("wood3", tile_wood((0.63, 0.47, 0.32), 123, 0.80))
    L = 2.10
    for i in range(5):
        p.box((0, (i - 2) * 0.148, 0.742), (L, 0.138, 0.040), "wood" if i % 2 else "wood3")
    for s in (-1, 1):
        for k in (0, 1):
            p.box((0, s * (0.615 + 0.148 * k), 0.440), (L, 0.138, 0.040), "wood3" if k else "wood")
    for sx in (-1, 1):
        x = sx * 0.72
        for s in (-1, 1):                                                                       # splayed A-frame legs
            a, b = Vector((x, s * 0.235, 0.722)), Vector((x, s * 0.585, 0.0)); d = b - a; ang = math.atan2(d.y, -d.z)
            p.box((a + b) / 2, (0.045, 0.095, d.length), "wood2", R=rot(ax=ang))
        p.box((x + sx * 0.045, 0, 0.375), (0.045, 1.54, 0.095), "wood2")                         # bench bearer
        p.box((x + sx * 0.045, 0, 0.680), (0.045, 0.70, 0.085), "wood2", skip=("+z",))           # top cleat
        a, b = Vector((x - sx * 0.02, 0, 0.360)), Vector((sx * 0.26, 0, 0.715)); d = b - a
        p.box((a + b) / 2, (d.length, 0.07, 0.04), "wood2", R=rot(ay=-math.atan2(d.z, d.x)))
    # Cut legs flat on the ground plane
    for v in p.v:
        if v.z < 0.06: v.z = 0.0
    return p


def make_cafe():
    p = Prop("cafe_table_umbrella", smooth_deg=40, double_sided=True)
    p.tile("red", tile_canvas((0.80, 0.17, 0.12), 131)); p.tile("cream", tile_canvas((0.95, 0.89, 0.74), 132)); p.tile("teal", tile_paint((0.07, 0.36, 0.38), 133, 0.38, 0.35))
    p.tile("top", tile_steel((0.72, 0.73, 0.74), 134, 0.32, 0.55)); p.tile("iron", tile_paint((0.07, 0.075, 0.08), 135, 0.5, 0.5)); p.tile("pole", tile_wood((0.78, 0.58, 0.36), 136, 0.5))
    p.lathe([(0.24, 0.0), (0.24, 0.025), (0.055, 0.060)], 10, "iron", cap0="flat")
    p.lathe([(0.034, 0.055), (0.034, 0.72)], 6, "iron"); p.lathe([(0.019, 0.72), (0.019, 2.36)], 6, "pole")
    p.lathe([(0.35, 0.715), (0.36, 0.745)], 14, "top", cap0="flat", cap1="flat")
    # 8-panel canopy with alternating stripes, valance and finial
    n = 8; ph = math.pi / 8; pt = lambda r, z, j: Vector((r * math.cos(ph + TAU * j / n), r * math.sin(ph + TAU * j / n), z))
    for j in range(n):
        t = "red" if j % 2 == 0 else "cream"; b = len(p.v)
        p.v.extend([Vector((0, 0, 2.42)), pt(0.56, 2.275, j), pt(0.56, 2.275, j + 1), pt(1.00, 2.09, j), pt(1.00, 2.09, j + 1), pt(1.004, 1.97, j), pt(1.004, 1.97, j + 1)])
        p._face([b, b + 1, b + 2], [(0, 0.5), (0.5, 0.2), (0.5, 0.8)], t, "up"); p._face([b + 1, b + 3, b + 4, b + 2], [(0.5, 0.2), (1, 0), (1, 1), (0.5, 0.8)], t, "up")
        p._face([b + 3, b + 5, b + 6, b + 4], [(0.8, 0), (1, 0), (1, 1), (0.8, 1)], t, "fixed")
    p.lathe([(0.022, 2.41)], 6, "pole", cap1=(0, 0, 2.47))
    # Two bistro chairs left and right of the table, facing it
    for s in (-1, 1):
        cx = s * 0.66; bx = cx + s * 0.185
        p.box((cx, 0, 0.452), (0.38, 0.38, 0.022), "teal")
        for sx in (-1, 1):
            for sy in (-1, 1):
                p.box((cx + sx * 0.170, sy * 0.170, 0.2205), (0.022, 0.022, 0.441), "iron", skip=("+z", "-z"))
        for sy in (-1, 1):
            p.box((bx + s * 0.022, sy * 0.170, 0.665), (0.022, 0.022, 0.42), "iron", R=rot(ay=s * 0.12), skip=("-z",))
        for z in (0.68, 0.80):
            p.box((bx + s * 0.012 + s * 0.12 * (z - 0.62), 0, z), (0.016, 0.36, 0.075), "teal", R=rot(ay=s * 0.12), skip=("-y", "+y"))
    return p


def make_cone():
    p = Prop("traffic_cone_orange", smooth_deg=40)
    p.tile("org", tile_plastic((0.98, 0.30, 0.03), 141, 0.42)); p.tile("ref", tile_reflective()); p.tile("blk", tile_plastic((0.05, 0.05, 0.055), 142, 0.85))
    p.loft([rrect(0.37, 0.37, 0.05, 0.0), rrect(0.37, 0.37, 0.05, 0.022), rrect(0.34, 0.34, 0.05, 0.036)], "blk", cap0="flat", cap1="flat", u_along=False)
    r = lambda z: 0.136 - (z - 0.036) / 0.684 * 0.108
    zs = (0.036, 0.300, 0.302, 0.420, 0.422, 0.500, 0.502, 0.585, 0.587, 0.720)
    prof = [(r(z) + (0.0025 if k in (2, 3, 6, 7) else 0.0), z) for k, z in enumerate(zs)]
    keep = [prof[0], prof[1], prof[3], prof[5], prof[7], prof[9]]
    p.lathe(keep, 16, "org", tiles=[None, "ref", None, "ref", None], cap1="flat", captile="blk")
    return p


def make_grill():
    p = Prop("bbq_grill_charcoal", smooth_deg=42)
    p.tile("enam", tile_paint((0.028, 0.029, 0.032), 151, 0.16, 0.25)); p.tile("steel", tile_steel((0.68, 0.69, 0.71), 152)); p.tile("blk", tile_plastic((0.05, 0.05, 0.055), 153, 0.75)); p.tile("wood", tile_wood((0.50, 0.30, 0.17), 154))
    n = 12; zr = 0.735
    p.lathe([(0.10, 0.515), (0.205, 0.575), (0.270, 0.660), (0.285, zr)], n, "enam", cap0="flat")
    p.lathe([(0.293, zr - 0.004), (0.293, zr + 0.018), (0.255, 0.860), (0.150, 0.935)], n, "enam", cap1=(0, 0, 0.957), tiles=["steel", None, None])
    for sx in (-1, 1): p.box((sx * 0.055, 0, 0.965), (0.012, 0.016, 0.055), "steel", skip=("-z", "+z"))
    p.box((0, 0, 0.998), (0.165, 0.032, 0.026), "wood")
    for sx in (-1, 1): p.box((sx * 0.315, 0, 0.700), (0.075, 0.13, 0.018), "wood", skip=("-z",))
    p.lathe([(0.145, 0.405), (0.120, 0.375)], 8, "steel", cap1="flat")                           # ash catcher
    p.box((0, 0, 0.46), (0.03, 0.03, 0.12), "steel", skip=("-z", "+z"))
    # Tripod: front leg on a foot, two rear legs on the wheel axle
    p.tube([(0, 0.150, 0.565), (0, 0.300, 0.012)], 0.0125, 4, "steel"); p.box((0, 0.302, 0.012), (0.034, 0.034, 0.024), "blk")
    for sx in (-1, 1):
        p.tube([(sx * 0.130, -0.080, 0.565), (sx * 0.235, -0.215, 0.085)], 0.0125, 4, "steel")
        p.lathe([(0.085, -0.017), (0.085, 0.017)], 10, "blk", c=(sx * 0.262, -0.215, 0.085), R=rot(ay=math.pi / 2), **{"cap1" if sx > 0 else "cap0": "flat"})
    p.box((0, -0.215, 0.085), (0.50, 0.014, 0.014), "steel", skip=("-x", "+x"))
    return p


def props():
    return [
        make_cart("bin_garbage_gray", (0.245, 0.255, 0.270), "GARBAGE"), make_cart("bin_recycle_blue", (0.045, 0.245, 0.640), "RECYCLE"),
        make_cart("bin_compost_green", (0.070, 0.275, 0.135), "COMPOST"), make_trash_can(), make_usps(), make_post_mailbox(), make_lfl(),
        make_dog("dog_golden_retriever", ((0.74, 0.46, 0.20), (0.88, 0.68, 0.42), (0.68, 0.41, 0.18)), True),
        make_dog("dog_labrador_black", ((0.060, 0.052, 0.050), (0.085, 0.070, 0.062), (0.050, 0.043, 0.042)), False),
        make_adirondack(), make_plant(), make_ac(), make_picnic(), make_cafe(), make_cone(), make_grill(),
    ]


# =============================================================================
# 4. WORLD MODEL: roads, buildings, obstacles, visible ground
# =============================================================================

# Curb-to-curb half widths used by build_v6_pbot_roads_and_streetscape.HW_SPECS
ROAD_HW = {"primary": 7.35, "primary_link": 5.5, "secondary": 6.15, "secondary_link": 4.8, "tertiary": 5.35, "tertiary_link": 4.4,
           "residential": 4.55, "unclassified": 4.55, "living_street": 4.0, "service": 2.6}
WALK_HW = {"footway": 1.25, "path": 1.2, "cycleway": 1.6}
ROAD_CLEAR = 0.55
APRON = (-44.0, -13.5, -17.0, 14.0)
HERO_PAD = (-46.0, -26.0, 18.5, 26.0)
CORE_R = 420.0
CITY_R = 1650.0
CELL = 20.0


def seg_dist(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay; L2 = dx * dx + dy * dy
    t = 0.0 if L2 < 1e-9 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L2))
    return math.hypot(px - ax - t * dx, py - ay - t * dy)


class SegGrid:
    def __init__(self): self.g = defaultdict(list)

    def add(self, ax, ay, bx, by, hw, meta=None, pad=12.0):
        for i in range(int((min(ax, bx) - hw - pad) // CELL), int((max(ax, bx) + hw + pad) // CELL) + 1):
            for j in range(int((min(ay, by) - hw - pad) // CELL), int((max(ay, by) + hw + pad) // CELL) + 1):
                self.g[(i, j)].append((ax, ay, bx, by, hw, meta))

    def clearance(self, x, y):
        """Distance beyond the nearest edge (negative = inside); +12 when nothing is near."""
        return min((seg_dist(x, y, s[0], s[1], s[2], s[3]) - s[4] for s in self.g.get((int(x // CELL), int(y // CELL)), ())), default=12.0)


def compute_obb(ring):
    """Same longest-edge OBB as build_v4_pbr_world._compute_obb, so stoops line up with the rendered houses."""
    n = len(ring); bi = max(range(n), key=lambda i: math.hypot(ring[(i + 1) % n][0] - ring[i][0], ring[(i + 1) % n][1] - ring[i][1]))
    (x0, y0), (x1, y1) = ring[bi], ring[(bi + 1) % n]; L = max(math.hypot(x1 - x0, y1 - y0), 1e-6)
    ux, uy = (x1 - x0) / L, (y1 - y0) / L; vx, vy = -uy, ux
    us = [x * ux + y * uy for x, y in ring]; vs = [x * vx + y * vy for x, y in ring]
    uc, vc = (min(us) + max(us)) / 2, (min(vs) + max(vs)) / 2
    return (uc * ux + vc * vx, uc * uy + vc * vy), (ux, uy), (vx, vy), (max(us) - min(us)) / 2, (max(vs) - min(vs)) / 2, bi


class Building:
    def __init__(self, ring, use, dem):
        a = sum(ring[i][0] * ring[(i + 1) % len(ring)][1] - ring[(i + 1) % len(ring)][0] * ring[i][1] for i in range(len(ring))) / 2
        self.ring = ring if a > 0 else ring[::-1]; self.area = abs(a); self.use = use or ""
        self.c, self.u, self.v, self.hu, self.hv, self.bi = compute_obb(self.ring)
        self.r = math.hypot(self.hu, self.hv); self.stoop = None; self.trio = self.yard = False
        self.zg = sum(dem(x, y) for x, y in self.ring) / len(self.ring)
        # Front entry stoop the V6 building exporter adds on the longest wall
        (x0, y0), (x1, y1) = self.ring[self.bi], self.ring[(self.bi + 1) % len(self.ring)]; L = math.hypot(x1 - x0, y1 - y0)
        if L >= 3.0 and math.hypot(*self.c) <= 390.0:
            nw = max(1, min(4, int(L / 4.2))); tc = 0.5 / nw; hw = min(0.297 / nw, 0.68 / L); ta, tb = max(0.05, tc - hw), min(0.95, tc + hw)
            t = (ta + tb) / 2; o = ((y1 - y0) / L, -(x1 - x0) / L); half = max(0.85, (tb - ta) * L * 0.72)
            self.stoop = ((x0 + (x1 - x0) * t, y0 + (y1 - y0) * t), o, ((x1 - x0) / L, (y1 - y0) / L), half)

    def dist(self, x, y):
        d = min(seg_dist(x, y, *self.ring[i], *self.ring[(i + 1) % len(self.ring)]) for i in range(len(self.ring)))
        return -d if point_in_poly_xy(x, y, self.ring) else d


class Ground:
    """Ray-casts the exported visible surfaces."""
    SRC = (("terrain_roads_v4.glb", ("Terrain_",)), ("roads_v7_seamless.glb", None), ("pbot_sidewalks_v4.glb", None),
           ("station9_v4_pbr.glb", ("Station9_Site",)), ("buildings_inner_v4.glb", ("InnerWall",)))

    def __init__(self, dem):
        self.dem = dem; self.trees = []; self.walls = None
        for fn, names in self.SRC:
            fp = OUT_ASSETS / fn
            if not fp.exists():
                print(f"  ! {fn} missing, falling back to DEM for that surface"); continue
            v, t = self._read(fp, names)
            b = BVHTree.FromPolygons(v, t, all_triangles=True)
            if fn.startswith("buildings"): self.walls = b
            else: self.trees.append(b)
        self.exact = len(self.trees) == 4

    @staticmethod
    def _read(fp, names):
        """Positions + triangles straight from the GLB (Y-up -> Blender Z-up), skipping textures."""
        raw = fp.read_bytes(); n = struct.unpack("<I", raw[12:16])[0]; j = json.loads(raw[20:20 + n]); blob = raw[28 + n:]
        def acc(i):
            a = j["accessors"][i]; bv = j["bufferViews"][a["bufferView"]]; k = {"SCALAR": 1, "VEC3": 3}[a["type"]]
            dt = {5126: "<f4", 5125: "<u4", 5123: "<u2", 5121: "u1"}[a["componentType"]]
            assert not bv.get("byteStride") or bv["byteStride"] == np.dtype(dt).itemsize * k
            return np.frombuffer(blob, dt, a["count"] * k, bv.get("byteOffset", 0) + a.get("byteOffset", 0)).reshape(-1, k)
        V, T, off = [], [], 0
        for nd in j["nodes"]:
            if "mesh" not in nd or (names and not any(nd.get("name", "").startswith(s) for s in names)): continue
            t = nd.get("translation", (0, 0, 0)); assert "rotation" not in nd and "scale" not in nd, f"{fp.name}: unexpected node transform"
            for pr in j["meshes"][nd["mesh"]]["primitives"]:
                if "_mesh_draco" in str(pr.get("extensions", "")).lower(): raise RuntimeError("Draco GLB not supported")
                p = acc(pr["attributes"]["POSITION"]).astype(np.float64) + np.array(t)
                V.append(np.column_stack((p[:, 0], -p[:, 2], p[:, 1]))); T.append(acc(pr["indices"]).reshape(-1, 3).astype(np.int64) + off); off += len(p)
        return np.vstack(V).tolist(), np.vstack(T).tolist()

    def z(self, x, y):
        d = self.dem.sample(x, y); best = None
        for b in self.trees:
            h = b.ray_cast(Vector((x, y, d + 1.0)), Vector((0, 0, -1)), 3.0)
            if h[0] is not None and (best is None or h[0].z > best): best = h[0].z
        return best if best is not None else d - 0.16

    def wall_top(self, x, y, z):
        """Porch deck height: first upward surface of the house mesh within 1 m below z."""
        if self.walls is None: return None
        h = self.walls.ray_cast(Vector((x, y, z)), Vector((0, 0, -1)), 1.6)
        return h[0].z if h[0] is not None else None


def yaw_of(dx, dy): return math.atan2(-dx, dy)


# Footprint half extents (local x, local y) used for every clearance test
FOOT = {
    "bin_garbage_gray": (0.31, 0.36), "bin_recycle_blue": (0.31, 0.36), "bin_compost_green": (0.31, 0.36), "trash_can_city": (0.29, 0.29),
    "mailbox_usps_blue": (0.28, 0.29), "mailbox_porch_post": (0.11, 0.28), "little_free_library": (0.31, 0.26), "dog_golden_retriever": (0.15, 0.44),
    "dog_labrador_black": (0.15, 0.43), "porch_chair_adirondack": (0.40, 0.48), "potted_plant_terracotta": (0.24, 0.24), "ac_condenser_unit": (0.38, 0.38),
    "picnic_table_park": (1.05, 0.84), "cafe_table_umbrella": (0.90, 0.36), "traffic_cone_orange": (0.185, 0.185), "bbq_grill_charcoal": (0.36, 0.32),
}
NAMES = list(FOOT)
CANOPY_R = 1.01      # cafe umbrella overhang, wider than the table + chairs footprint


def corners(x, y, yaw, h, grow=0.0):
    c, s = math.cos(yaw), math.sin(yaw); a, b = h[0] + grow, h[1] + grow
    return [(x + c * i * a - s * k * b, y + s * i * a + c * k * b) for i, k in ((1, 1), (-1, 1), (-1, -1), (1, -1))]


def rects_overlap(A, B):
    for P in (A, B):
        for i in range(2):
            ex, ey = P[i + 1][0] - P[i][0], P[i + 1][1] - P[i][1]
            a = [p[0] * ex + p[1] * ey for p in A]; b = [p[0] * ex + p[1] * ey for p in B]
            if max(a) <= min(b) or max(b) <= min(a): return False
    return True


class World:
    def __init__(self):
        sa = json.loads((DATA_DIR / "study_area.json").read_text())["station"]
        self.proj = LocalProjection(sa["lat"], sa["lon"])
        self.dem = DEMSampler(bpy, DATA_DIR / "dem_fma9.tif", self.proj, DATA_DIR / "dem_station9.tif")
        self.ground = Ground(self.dem)
        self.rng = random.Random(97214)
        self.out = {k: [] for k in NAMES}
        self.placed = defaultdict(list)         # cell -> [(corners, name)]
        self.meta = []                          # (name, x, y, yaw, surface) for the final validation
        self.obst = defaultdict(list)
        self._roads(); self._buildings(); self._obstacles()

    # -- sources --------------------------------------------------------------
    def _roads(self):
        els = json.loads((DATA_DIR / "osm_fma9.json").read_text())["elements"]
        self.nodes = {e["id"]: self.proj.ll_to_xy(e["lon"], e["lat"]) for e in els if e["type"] == "node"}
        self.roads, self.walks, self.keepout = SegGrid(), SegGrid(), []
        self.named = defaultdict(list); node_names = defaultdict(dict); self.parks = {}
        way_nodes = {e["id"]: [self.nodes[n] for n in e["nodes"] if n in self.nodes] for e in els if e["type"] == "way"}
        for e in els:
            t = e.get("tags") or {}
            if e["type"] == "relation" and t.get("leisure") == "park":
                self.parks[t.get("name")] = [way_nodes[m["ref"]] for m in e.get("members", []) if m["type"] == "way" and m["ref"] in way_nodes]
            if e["type"] != "way": continue
            P = way_nodes[e["id"]]; hw = t.get("highway")
            if hw in ROAD_HW or hw in WALK_HW:
                w = ROAD_HW.get(hw) or WALK_HW[hw]; g = self.roads if hw in ROAD_HW else self.walks; nm = t.get("name", "")
                for a, b in zip(P, P[1:]):
                    g.add(*a, *b, w, (nm, hw))
                    if nm and hw in ROAD_HW and hw != "service": self.named[nm].append((a, b, w))
                if nm and hw in ROAD_HW and hw != "service":
                    for n in e["nodes"]:
                        if n in self.nodes: node_names[n][nm] = max(w, node_names[n].get(nm, 0))
            elif t.get("leisure") == "park": self.parks[t.get("name")] = [P]
            elif t.get("leisure") in ("pitch", "playground", "garden", "swimming_pool") or t.get("natural") == "water": self.keepout.append(P)
        self.named_grid = defaultdict(list)     # 40 m cell -> named segments within 60 m
        for nm, segs in self.named.items():
            for a, b, w in segs:
                for i in range(int((min(a[0], b[0]) - 60) // 40), int((max(a[0], b[0]) + 60) // 40) + 1):
                    for k in range(int((min(a[1], b[1]) - 60) // 40), int((max(a[1], b[1]) + 60) // 40) + 1): self.named_grid[(i, k)].append((a, b, w, nm))
        # Every node shared by two differently named streets
        self.inters = [(self.nodes[n], d) for n, d in node_names.items() if len(d) >= 2]

    def _buildings(self):
        """Index the hero-stage buildings now and park the rest for add_city_buildings(), so hero records never move."""
        self.blds, self.bgrid, self.later = [], defaultdict(list), []
        zones = ((0, 0, 760), (-180, 1085, 420), (1800, 150, 620))
        for f in json.loads((DATA_DIR / "buildings.geojson").read_text())["features"]:
            g = f["geometry"]
            for poly in ([g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]):
                ring = clean_ring_xy([self.proj.ll_to_xy(c[0], c[1]) for c in poly[0]], min_edge=0.28)
                if len(ring) < 3: continue
                use = f["properties"].get("BLDG_USE")
                if any(math.hypot(ring[0][0] - x, ring[0][1] - y) < r for x, y, r in zones): self._index(ring, use)
                elif math.hypot(*ring[0]) < CITY_R + 120: self.later.append((ring, use))

    def _index(self, ring, use):
        b = Building(ring, use, self.dem.sample); self.blds.append(b)
        xs, ys = [p[0] for p in ring], [p[1] for p in ring]
        for i in range(int((min(xs) - 6) // CELL), int((max(xs) + 6) // CELL) + 1):
            for k in range(int((min(ys) - 6) // CELL), int((max(ys) + 6) // CELL) + 1): self.bgrid[(i, k)].append(b)

    def add_city_buildings(self):
        for ring, use in self.later: self._index(ring, use)
        self.later = []; print(f"  {len(self.blds)} buildings indexed out to {CITY_R:.0f} m")

    def _obst(self, x, y, r): self.obst[(int(x // CELL), int(y // CELL))].append((x, y, r))

    def _obstacles(self):
        """Trees, poles, signs, hydrants, meters and (when exported) yard plants/fences already in the MultiMesh tables."""
        R = {"conifers": 0.75, "broadleaves": 0.60, "streetlights": 0.30, "hydrants_3d": 0.55, "trimet_poles": 0.35, "bike_racks": 0.55, "signal_gantries": 0.45,
             "signs_stop": 0.25, "signs_speed20": 0.25, "signs_pedbike": 0.25, "signs_streetname": 0.25, "gas_meters": 0.50, "electric_meters": 0.35, "power_poles": 0.40,
             "bushes": 0.55, "flowers_white": 0.40, "flowers_color": 0.35, "hedges_boxwood": 0.80, "hedges_arborvitae": 0.60, "fences_picket_red": 0.80, "arbors_red": 0.80,
             "fences_cedar_wire": 0.80, "fences_cedar": 0.80, "fences_chainlink": 0.80, "retaining_walls": 0.80}
        try: d = json.loads((ROOT / "godot_sim" / "data" / "sim_v4_instances.json").read_text())
        except (OSError, ValueError) as e: print(f"  ! sim_v4_instances.json unreadable ({e}); existing street furniture not avoided"); d = {}
        n = 0
        for k, r in R.items():
            for it in d.get(k, ()): self._obst(it[0], -it[2], r); n += 1
        print(f"  {n} existing trees / poles / signs / yard items loaded as obstacles")
        # Hand-placed hero props in main.gd (Godot x, z)
        for x, z, r in ((-27.2, 13.5, 1.7), (-28.0, 9.2, 0.5), (-45.2, -6.5, 0.9), (-44.8, -9.2, 0.6), (-44.8, 14.5, 0.6), (-27.1, -21.0, 0.6), (5.5, -34, 2.9), (5.5, -42, 2.9),
                        (9.5, 4.6, 1.9), (11.8, 4.6, 1.9), (14.1, 4.6, 1.9), (12, 2.2, 1.6), (15, 2.2, 1.6), (12, -0.6, 1.6), (15, -0.6, 1.6)): self._obst(x, -z, r)

    # -- tests ----------------------------------------------------------------
    def bdist(self, x, y):
        return min((b.dist(x, y) for b in self.bgrid.get((int(x // CELL), int(y // CELL)), ())), default=6.0)

    def why_bad(self, name, x, y, yaw, wall=0.06, walks=False, gap=0.10, ignore=(), max_spread=0.10, porch=False):
        h = FOOT[name]; C = corners(x, y, yaw, h); pts = C + [(x, y)] + [((C[i][0] + C[(i + 1) % 4][0]) / 2, (C[i][1] + C[(i + 1) % 4][1]) / 2) for i in range(4)]
        if any(self.roads.clearance(*p) < ROAD_CLEAR + 0.02 for p in pts): return "road"
        if not porch and any(self.bdist(*p) < wall for p in pts): return "building"
        if walks and any(self.walks.clearance(*p) < 0.15 for p in pts): return "walk"
        if name != "traffic_cone_orange" and any(APRON[0] <= p[0] <= APRON[2] and APRON[1] <= p[1] <= APRON[3] for p in pts): return "apron"
        ci, ck = int(x // CELL), int(y // CELL); big = corners(x, y, yaw, h, gap); rad = math.hypot(*h) + 1.6
        co, si = math.cos(-yaw), math.sin(-yaw)
        for i in (ci - 1, ci, ci + 1):
            for k in (ck - 1, ck, ck + 1):
                for ox, oy, r in self.obst.get((i, k), ()):
                    dx, dy = ox - x, oy - y
                    if abs(dx) > rad + r or abs(dy) > rad + r: continue
                    lx, ly = co * dx - si * dy, si * dx + co * dy
                    if math.hypot(max(abs(lx) - h[0], 0), max(abs(ly) - h[1], 0)) < r: return "obstacle"
                for B, nm in self.placed.get((i, k), ()):
                    if nm not in ignore and rects_overlap(big, B): return "prop"
                if not porch:
                    for b in self.bgrid.get((i, k), ()):
                        if b.stoop:                                   # keep stoops and the first 1.6 m of front walk open
                            (sx, sy), o, t, half = b.stoop; d = 1.35
                            S = corners(sx + o[0] * d, sy + o[1] * d, yaw_of(*o), (half + 0.06, d))
                            if rects_overlap(C, S): return "stoop"
        if not porch:
            zs = [self.ground.z(*p) for p in pts]
            if max(zs) - min(zs) > max_spread: return "slope"
        return None

    def put(self, name, x, y, yaw, scale=None, gy=None, surface="ground", **kw):
        if self.why_bad(name, x, y, yaw, porch=gy is not None, **kw): return False
        self.commit(name, x, y, yaw, scale, gy, surface); return True

    def commit(self, name, x, y, yaw, scale=None, gy=None, surface="ground"):
        # Validate and seat the rounded coordinates that actually go into the JSON
        x, y = round(x, 3), round(y, 3); C = corners(x, y, yaw, FOOT[name])
        z = gy if gy is not None else min(self.ground.z(*p) for p in C + [(x, y)])
        yaw = (yaw + math.pi) % TAU - math.pi
        self.out[name].append([x, round(z, 3), round(-y, 3), round(yaw, 4), round(scale or self.rng.uniform(0.97, 1.03), 3)])
        self.placed[(int(x // CELL), int(y // CELL))].append((C, name)); self.meta.append((name, x, y, yaw, surface))

    def verge(self, seg, t, side, off=1.05):
        """Point on the planting strip `off` metres outside the curb; returns x, y, outward direction, street direction."""
        (ax, ay), (bx, by), hw = seg; L = max(math.hypot(bx - ax, by - ay), 1e-6); dx, dy = (bx - ax) / L, (by - ay) / L
        nx, ny = -dy * side, dx * side
        return ax + (bx - ax) * t + nx * (hw + off), ay + (by - ay) * t + ny * (hw + off), (nx, ny), (dx, dy)

    def nearest_street(self, x, y, names=None):
        best = None
        for nm, segs in self.named.items():
            if names and not any(s in nm for s in names): continue
            for a, b, w in segs:
                if min(abs(a[0] - x), abs(b[0] - x)) > 160 and min(abs(a[1] - y), abs(b[1] - y)) > 160: continue
                d = seg_dist(x, y, *a, *b)
                if best is None or d < best[0]: best = (d, (a, b, w), nm)
        return best

    def close_street(self, x, y):
        """Grid-backed nearest_street for the city stage: exact up to 60 m, None beyond."""
        best = None
        for a, b, hw, nm in self.named_grid.get((int(x // 40), int(y // 40)), ()):
            d = seg_dist(x, y, *a, *b)
            if d <= 60 and (best is None or d < best[0]): best = (d, (a, b, hw), nm)
        return best


# =============================================================================
# 5. PLACEMENT PASSES
# =============================================================================

def along(w, names, lo, hi, step, rng, max_r=None):
    """Evenly stepped (segment, t, street name) samples along named streets."""
    out = []
    for nm, segs in w.named.items():
        if not any(nm.endswith(n) for n in names): continue
        for a, b, hw in segs:
            L = math.hypot(b[0] - a[0], b[1] - a[1]); n = max(1, int(L / step))
            for i in range(n):
                t = (i + rng.random()) / n; x, y = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
                if lo(x, y) and (max_r is None or math.hypot(x, y) < max_r): out.append(((a, b, hw), t, nm))
    return out


def corner_spots(w, I, names):
    """Verge points just past the curb return on every leg of an intersection."""
    (ix, iy), d = I; hwmax = max(d.values()); out = []
    for nm in names:
        for a, b, hw in w.named[nm]:
            for p, q in ((a, b), (b, a)):
                if math.hypot(p[0] - ix, p[1] - iy) > 0.5: continue
                L = math.hypot(q[0] - p[0], q[1] - p[1])
                for back in (4.2, 6.0, 8.0, 11.0):
                    t = (hwmax + 2.2 + back) / max(L, 1e-6)
                    for side in (1, -1): out.append(((p, q, hw), t, side, back))
    return out


def can_at_stop(w, x, y, seg):
    """City trash can on the verge beside a bus stop, as close to the pole as the clearances allow."""
    (a, b, hw) = seg
    L = math.hypot(b[0] - a[0], b[1] - a[1]); dx, dy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
    s0 = (x - a[0]) * dx + (y - a[1]) * dy; side = 1 if (x - a[0]) * -dy + (y - a[1]) * dx > 0 else -1
    for ds in (2.2, -2.2, 3.2, -3.2, 4.5, -4.5, 6, -6, 8, -8, 11, -11, 14, -14):
        for off in (1.06, 1.0, 3.6):
            px, py, o, _ = w.verge(seg, (s0 + ds) / L, side, off)
            if w.put("trash_can_city", px, py, yaw_of(*o), max_spread=0.13): return True
    return False


def place_transit_and_corners(w):
    rng = w.rng; stops = 0; missed = []
    for f in json.loads((DATA_DIR / "trimet_stops.geojson").read_text())["features"]:
        x, y = w.proj.ll_to_xy(*f["geometry"]["coordinates"])
        if math.hypot(x, y) > 700: continue
        loc = f["properties"]["LOCATION"]; key = "Hawthorne" if loc.startswith("SE Hawthorne") else ("Belmont" if loc.startswith("SE Belmont") else ("Ch" if "Chavez" in loc.split("&")[0] else None))
        ok = can_at_stop(w, x, y, w.nearest_street(x, y, (key,) if key else None)[1])
        if ok: stops += 1
        else: missed.append(loc)
    major, usps = 0, 0; seen = []
    for I in sorted(w.inters, key=lambda i: math.hypot(*i[0])):
        (x, y), d = I
        if max(d.values()) < 6.0 or math.hypot(x, y) > 550 or any(math.hypot(x - a, y - b) < 24 for a, b in seen): continue
        seen.append((x, y)); need = 2 if min(d.values()) > 5 else 1; big = [n for n in d if d[n] >= 6.0]; got = []
        spots = corner_spots(w, I, big); rng.shuffle(spots); spots.sort(key=lambda s: s[3])
        for seg, t, side, _ in spots:
            px, py, o, _ = w.verge(seg, t, side)
            if any(math.hypot(px - a, py - b) < 14 for a, b in got) or any(math.hypot(px - r[0], py + r[2]) < 7 for r in w.out["trash_can_city"]): continue
            if w.put("trash_can_city", px, py, yaw_of(*o), max_spread=0.13): got.append((px, py)); major += 1
            if len(got) == need: break
    # USPS collection boxes at the four named arterial corners, chute toward the sidewalk
    for cross in ("Hawthorne", "Belmont", "Stark", "Salmon Street"):
        cand = [I for I in w.inters if any("Ch" in n and "vez" in n for n in I[1]) and any(cross in n for n in I[1])]
        assert cand, f"no Chavez & {cross} node in OSM"
        I = min(cand, key=lambda i: math.hypot(*i[0])); got = []
        for seg, t, side, _ in sorted(corner_spots(w, I, list(I[1])), key=lambda s: s[3]):
            px, py, o, _ = w.verge(seg, t, side)
            if any(math.hypot(px - a, py - b) < 16 for a, b in got): continue
            if w.put("mailbox_usps_blue", px, py, yaw_of(*o), scale=1.0, max_spread=0.13): got.append((px, py)); usps += 1
            if len(got) == 2: break
        assert got, f"no clean USPS spot at Chavez & {cross}"
    print(f"  trash cans: {stops} TriMet stops + {major} intersection corners; USPS boxes: {usps}; stops without a clean spot: {missed or 'none'}")


def place_libraries(w, n=18):
    rng = w.rng
    groups = [(("38th Avenue",), 3, None), (("40th Avenue",), 3, None), (("Yamhill Street",), 2, 700), (("Taylor Street",), 2, 700), (("Salmon Street",), 2, 600), (("Main Street",), 3, 600)]
    def spread(c, k, lim=None):
        rng.shuffle(c); got = 0
        for seg, t, nm in c:
            x, y, o, _ = w.verge(seg, t, rng.choice((1, -1)), 1.02)
            if any(math.hypot(x - r[0], y + r[2]) < 55 for r in w.out["little_free_library"]): continue
            if not any(b.area > 45 and b.dist(x, y) < 16 for b in w.bgrid.get((int(x // CELL), int(y // CELL)), ())) and lim is not None: continue
            if w.put("little_free_library", x, y, yaw_of(*o), scale=rng.uniform(0.97, 1.04), max_spread=0.12): got += 1
            if got == k: return got
        return got
    for names, k, r in groups:
        c = along(w, names, lambda x, y: abs(x) < 480, None, 9, rng, r or CORE_R); assert spread(c, k) == k, names
    near = along(w, ("Oak Street", "Ankeny Street", "37th Avenue", "38th Avenue", "Pine Street", "Stark Street", "39th Avenue"), lambda x, y: -420 < x < -20 and 900 < y < 1380, None, 8, rng)
    k = n - len(w.out["little_free_library"]); assert spread(near, k) == k, "Laurelhurst libraries"


def street_frame(w, b, hit=None):
    """Facade frame: outward street direction f, side s, half depth/width, street segment."""
    hit = hit or w.nearest_street(*b.c); d, seg, nm = hit; (ax, ay), (bx, by), _ = seg
    L2 = (bx - ax) ** 2 + (by - ay) ** 2; t = max(0, min(1, ((b.c[0] - ax) * (bx - ax) + (b.c[1] - ay) * (by - ay)) / max(L2, 1e-9)))
    vx, vy = ax + t * (bx - ax) - b.c[0], ay + t * (by - ay) - b.c[1]
    best = max(((b.u[0] * k, b.u[1] * k, b.hu, b.hv) for k in (1, -1)), key=lambda q: q[0] * vx + q[1] * vy)
    alt = max(((b.v[0] * k, b.v[1] * k, b.hv, b.hu) for k in (1, -1)), key=lambda q: q[0] * vx + q[1] * vy)
    fx, fy, hf, hs = best if best[0] * vx + best[1] * vy > alt[0] * vx + alt[1] * vy else alt
    return (fx, fy), (-fy, fx), hf, hs, d, seg, t


def home_dressers(w, frames):
    """(trio, yard) placement functions shared by the hero and city stages."""
    rng = w.rng; wet = ("bin_garbage_gray", "bin_recycle_blue", "bin_compost_green")
    P = lambda b, f, s, a, c: (b.c[0] + f[0] * a + s[0] * c, b.c[1] + f[1] * a + s[1] * c)

    def trio(b):
        f, s, hf, hs = frames[id(b)][:4]
        for back in (0.55, 1.6, 2.8, 4.2, 5.6):
            for sd in rng.sample((1, -1), 2):
                o = (s[0] * sd, s[1] * sd); yaw = yaw_of(*o)
                for gap in (0.10, 0.35):
                    cc = [P(b, f, s, hf - back - 0.36 - i * 0.70, sd * (hs + gap + 0.36)) for i in range(3)]
                    if any(w.bdist(*c) > 1.7 for c in cc): continue      # must hug the wall, not float in a recess
                    if any(w.why_bad(n, *c, yaw, walks=True) for n, c in zip(wet, cc)): continue
                    for n, c in zip(wet, cc):
                        y2 = yaw + rng.uniform(-0.05, 0.05)           # hand-parked look, unless the turn tips a corner over a ledge
                        w.commit(n, *c, yaw if w.why_bad(n, *c, y2, wall=0.02, walks=True, ignore=wet) else y2, scale=1.0)
                    return True
        return False

    def yard(b):
        f, s, hf, hs, dist, seg, t = frames[id(b)]; yf = yaw_of(*f); got = 0
        if rng.random() < 0.62:                                           # Adirondack chairs facing the street
            pos = [c * sg for c in (0.35, 0.60, 0.15, 0.80) for sg in rng.sample((1, -1), 2)]
            for c in pos:
                c *= max(hs - 0.5, 0.2); off = hf + 0.72; pair = rng.random() < 0.45
                if w.bdist(*P(b, f, s, off, c)) < 1.6 and w.put("porch_chair_adirondack", *P(b, f, s, off, c), yf + rng.uniform(-0.12, 0.12), walks=True, wall=0.12):
                    got += 1
                    if pair:
                        for sg in (1, -1):
                            if w.put("porch_chair_adirondack", *P(b, f, s, off + 0.05, c + sg * 1.05), yf + sg * 0.16, walks=True, wall=0.12): got += 1; break
                    break
        if rng.random() < 0.85:                                           # terracotta pots: flanking the stoop, else along the facade
            k = rng.choice((1, 2, 2)); spots = []
            if b.stoop:
                (sx, sy), o, tt, half = b.stoop; spots = [(sx + o[0] * 0.45 + tt[0] * q * (half + 0.42), sy + o[1] * 0.45 + tt[1] * q * (half + 0.42)) for q in (1, -1)]
            spots += [P(b, f, s, hf + 0.38, c * hs) for c in (0.85, -0.85, 0.5, -0.5)]
            for c in spots:
                if k and w.bdist(*c) < 1.0 and w.put("potted_plant_terracotta", *c, rng.uniform(-3.1, 3.1), scale=rng.uniform(0.85, 1.18), walks=True): k -= 1; got += 1
        if rng.random() < 0.50:                                           # AC condenser on a side or rear wall
            opts = [(-hf * q, sd * (hs + 0.62), (s[0] * sd, s[1] * sd)) for q in (0.3, 0.6) for sd in (1, -1)] + [(-hf - 0.62, q * hs, (-f[0], -f[1])) for q in (0.5, -0.5)]
            rng.shuffle(opts)
            for a, c, o in opts:
                q = P(b, f, s, a, c)
                if w.bdist(*q) < 1.1 and w.put("ac_condenser_unit", *q, yaw_of(*o), scale=1.0, walks=True, wall=0.18): got += 1; break
        if rng.random() < 0.45:                                           # kettle grill in the back yard
            for _ in range(10):
                q = P(b, f, s, -hf - rng.uniform(1.4, 3.2), rng.uniform(-0.8, 0.8) * hs)
                if w.roads.clearance(*q) > 2 and w.put("bbq_grill_charcoal", *q, rng.uniform(-3.1, 3.1), walks=True, wall=0.7): got += 1; break
        if rng.random() < 0.50:                                           # post mailbox just behind the sidewalk
            (ax, ay), (bx, by), hw = seg; L = math.hypot(bx - ax, by - ay); side = 1 if (b.c[0] - ax) * -(by - ay) + (b.c[1] - ay) * (bx - ax) > 0 else -1
            for ds in rng.sample((-3.5, -2.2, 2.2, 3.5, -5, 5), 6):
                for off in (3.62, 3.9, 1.02):
                    x, y, o, _ = w.verge(seg, t + ds / L, side, off)
                    if w.put("mailbox_porch_post", x, y, yaw_of(-o[0], -o[1]), scale=1.0, wall=0.5, walks=off > 2, max_spread=0.08): got += 1; break
                else: continue
                break
        return got
    return trio, yard


def place_homes(w, n_trio=120, n_yard=160):
    rng = w.rng
    homes = [b for b in w.blds if "Residential" in b.use and 60 <= b.area <= 330 and math.hypot(*b.c) < CORE_R
             and not (HERO_PAD[0] < b.c[0] < HERO_PAD[2] and HERO_PAD[1] < b.c[1] < HERO_PAD[3])]
    frames = {id(b): street_frame(w, b) for b in homes}
    homes = [b for b in homes if frames[id(b)][4] < 34]           # street-facing houses only (drops rear garages/ADUs)
    homes.sort(key=lambda b: math.hypot(*b.c) / 260 + rng.random())
    trio_homes = yard_homes = 0; trio, yard = home_dressers(w, frames)
    for b in homes:
        if trio_homes < n_trio and trio(b): trio_homes += 1; b.trio = True
        if yard_homes < n_yard and yard(b): yard_homes += 1; b.yard = True
        if trio_homes >= n_trio and yard_homes >= n_yard: break
    print(f"  homes: {trio_homes} roll-cart trios, {yard_homes} dressed yards (from {len(homes)} street-facing core houses)")
    assert trio_homes >= n_trio and yard_homes >= n_yard, "not enough clean core homes"
    return homes, frames


def place_dogs(w, homes, frames, n_porch=8, n_lawn=6):
    rng = w.rng; kinds = ["dog_golden_retriever", "dog_labrador_black"]; k = 0; spots = []
    far = lambda x, y: all(math.hypot(x - a, y - b) > 38 for a, b in spots)
    for b in homes:                                                       # resting on the raised entry stoop, side-on to the door
        if k >= n_porch: break
        if not b.stoop or "Single" not in b.use: continue
        (sx, sy), o, t, half = b.stoop; x, y = sx + o[0] * 0.62, sy + o[1] * 0.62
        if not far(x, y): continue
        yaw = yaw_of(*[c * rng.choice((1, -1)) for c in t]); nm = kinds[k % 2]; zs = [w.ground.wall_top(*p, b.zg + 1.2) for p in corners(x, y, yaw, FOOT[nm]) + [(x, y)]]
        if any(z is None or abs(z - b.zg - 0.28) > 0.03 for z in zs) or b.zg + 0.28 < w.ground.z(sx + o[0] * 1.4, sy + o[1] * 1.4) - 0.02: continue
        if w.put(nm, x, y, yaw, gy=round(min(zs), 3), surface="porch"): spots.append((x, y)); k += 1
    j = 0
    for b in homes:                                                       # front lawns, watching the street
        if j >= n_lawn: break
        f, s, hf, hs = frames[id(b)][:4]
        for _ in range(8):
            a, c = hf + rng.uniform(1.6, 3.4), rng.uniform(-0.8, 0.8) * hs; x, y = b.c[0] + f[0] * a + s[0] * c, b.c[1] + f[1] * a + s[1] * c
            if far(x, y) and w.roads.clearance(x, y) > 3.4 and w.put(kinds[j % 2], x, y, yaw_of(*f) + rng.uniform(-0.9, 0.9), walks=True, wall=0.5, max_spread=0.05): spots.append((x, y)); j += 1; break
    assert k == n_porch and j == n_lawn, (k, j); print(f"  dogs: {k} on porches, {j} on front lawns")


def in_park(w, name, x, y):
    c = False                                                             # even-odd over all member ways (rings need no stitching)
    for P in w.parks[name]:
        for (x0, y0), (x1, y1) in zip(P, P[1:]):
            if (y0 > y) != (y1 > y) and x < (x1 - x0) * (y - y0) / (y1 - y0) + x0: c = not c
    return c


def picnic_in(w, name, n, box, got, gap=13.0, max_walk=11.5):
    rng = w.rng; target = len(got) + n; tries = 0
    while len(got) < target and tries < 60000:
        tries += 1; x, y = rng.uniform(*box[:2]), rng.uniform(*box[2:])
        if not in_park(w, name, x, y) or any(math.hypot(x - a, y - b) < gap for a, b in got) or w.bdist(x, y) < 4: continue
        wk = w.walks.clearance(x, y)
        if not 1.6 < wk < max_walk or w.roads.clearance(x, y) < 5 or any(point_in_poly_xy(x, y, k) for k in w.keepout): continue
        i, k = int(x // CELL), int(y // CELL)                          # grass clearing: 2.6 m from any trunk
        if any(math.hypot(ox - x, oy - y) < 2.6 for a in (i - 1, i, i + 1) for b in (k - 1, k, k + 1) for ox, oy, _ in w.obst.get((a, b), ())): continue
        if w.put("picnic_table_park", x, y, rng.uniform(-3.1, 3.1), walks=True, max_spread=0.12): got.append((x, y))
    assert len(got) == target, f"{name}: only {len(got)} of {target} clean picnic spots"


def place_picnic(w):
    for name, n, box in (("Laurelhurst Park", 14, (-300, -60, 950, 1220)), ("Mount Tabor Park", 10, (1590, 2040, -330, 640))): picnic_in(w, name, n, box, [])
    print("  picnic tables: 14 Laurelhurst Park + 10 Mt. Tabor")


def cafes_on(w, st, n, ok, got, bin_cap=None):
    """Umbrella tables against shopfronts of one street. ok(x, y) limits the stretch; got = sets already there."""
    rng = w.rng; c = along(w, (st,), ok, None, 2.5, rng); rng.shuffle(c); target = len(got) + n; bins = defaultdict(int)
    for tier in (0, 1):                                               # shops first, then any street-wall frontage
        for seg, t, _ in c:
            if len(got) == target: break
            for side in rng.sample((1, -1), 2):
                x0, y0, o, d = w.verge(seg, t, side, 3.0)
                if bin_cap and bins[int(x0 // 120)] >= bin_cap: continue
                # Walk outward to the facade; the set must fit between the 3.14 m sidewalk edge and the wall
                depth = next((q * 0.1 for q in range(0, 60) if w.bdist(x0 + o[0] * q * 0.1, y0 + o[1] * q * 0.1) < 0.05), None)
                if depth is None or depth < 1.50: continue
                fx, fy = x0 + o[0] * depth, y0 + o[1] * depth
                b = min(w.bgrid[(int(fx // CELL), int(fy // CELL))], key=lambda q: q.dist(fx, fy)); shop = "Commercial" in b.use or b.area > 330
                if not shop and (tier == 0 or b.area < 150): continue
                x, y = fx - o[0] * (CANOPY_R + 0.10), fy - o[1] * (CANOPY_R + 0.10)
                if w.bdist(x, y) < CANOPY_R + 0.05: continue             # canopy must clear bays and corners too
                if any(math.hypot(x - a, y - q) < 3.0 for a, q in got) or sum(math.hypot(x - a, y - q) < 16 for a, q in got) >= 3: continue
                if w.put("cafe_table_umbrella", x, y, yaw_of(-o[0], -o[1]), scale=1.0, wall=0.12, max_spread=0.10): got.append((x, y)); bins[int(x0 // 120)] += 1; break
    assert len(got) == target, f"{st}: only {len(got)} of {target} clean cafe spots"


def place_cafes(w):
    for st, n in (("Hawthorne Boulevard", 12), ("Belmont Street", 10)): cafes_on(w, st, n, lambda x, y: -640 < x < 620, [])
    print("  cafe sets: 12 SE Hawthorne Blvd + 10 SE Belmont St")


def place_cones(w):
    rng = w.rng; lot = 0
    for i in range(5):                                                    # driver-training slalom in the open north half of the rear lot
        for y in (6.2, 11.2): lot += w.put("traffic_cone_orange", 6.2 + i * 2.2, y + (0.5 if i % 2 else -0.5), rng.uniform(0, 1.5), scale=1.0)
    apron = sum(w.put("traffic_cone_orange", x, y, 0.2, scale=1.0) for x, y in ((-27.4, 13.0), (-27.4, -12.9), (-18.4, 13.2)))
    sites = 0; c = along(w, ("Hawthorne Boulevard", "40th Avenue", "38th Avenue", "Market Street", "Lincoln Street", "Main Street", "Harrison Street", "Salmon Street"), lambda x, y: True, None, 14, rng, CORE_R); rng.shuffle(c); used = []
    for seg, t, _ in c:                                                   # curb work zones: 4 cones in a taper behind the curb
        if sites == 7: break
        side = rng.choice((1, -1)); L = math.hypot(seg[1][0] - seg[0][0], seg[1][1] - seg[0][1]); q = [w.verge(seg, t + i * 2.4 / L, side, 0.80 + 0.13 * i) for i in range(4)]
        if any(math.hypot(q[0][0] - a, q[0][1] - b) < 90 for a, b in used) or any(w.why_bad("traffic_cone_orange", p[0], p[1], 0.0, max_spread=0.16) for p in q): continue
        for p in q: w.commit("traffic_cone_orange", p[0], p[1], yaw_of(*p[2]), scale=1.0)
        used.append(q[0][:2]); sites += 1
    print(f"  cones: {lot} rear training lot + {apron} apron corners + {sites * 4} at {sites} curb work zones"); assert lot >= 6 and sites == 7


# =============================================================================
# 5B. CITY STAGE: all of FMA 09 out to CITY_R
# =============================================================================

CITY_TOTALS = {"trio": 420, "yard": 520, "trash": 145, "usps": 22, "library": 48, "dog": 32}
NIGHTLIFE_X = {"Hawthorne Boulevard": (-400, 240), "Belmont Street": (-420, 200)}   # patios of hawthorne_belmont_nightlife.gd


def placed_xy(w, *names): return [(r[0], -r[2]) for n in names for r in w.out[n]]


def spaced(pts, x, y, d): return all(abs(x - a) >= d or math.hypot(x - a, y - b) >= d for a, b in pts)


def round_robin(items, pos, size, rng):
    """Shuffle, then deal one item per `size` m cell in turn, so every neighbourhood gets its share."""
    cells = defaultdict(list); items = list(items); rng.shuffle(items)
    for it in items: x, y = pos(it); cells[(x // size, y // size)].append(it)
    keys = list(cells); rng.shuffle(keys)
    return [cells[k][i] for i in range(max(map(len, cells.values()))) for k in keys if i < len(cells[k])]


def city_park_obstacles(w):
    """Laurelhurst and Mt. Tabor hero-park items that are not part of the instance tables."""
    R = {"willows": 1.2, "park_lamps": 0.45, "rhododendrons": 1.4, "boulders": 1.2, "ferns": 0.7,
         "shelters": 5.0, "trail_lamps": 0.45, "trail_signs": 0.6, "benches": 1.3, "picnic_tables": 1.6, "outcrops": 2.5}
    for fn in ("laurelhurst_park_hero.json", "mt_tabor_park_hero.json"):
        try: d = json.loads((ROOT / "godot_sim" / "data" / fn).read_text())
        except (OSError, ValueError): continue
        for k, r in R.items():
            for it in d.get(k, ()): w._obst(it[0], -it[2], r)


def city_trash(w):
    rng = w.rng; stops = corners_n = 0
    for f in json.loads((DATA_DIR / "trimet_stops.geojson").read_text())["features"]:
        x, y = w.proj.ll_to_xy(*f["geometry"]["coordinates"])
        if not 700 < math.hypot(x, y) < CITY_R - 20 or not spaced(placed_xy(w, "trash_can_city"), x, y, 16): continue
        main = f["properties"]["LOCATION"].split("&")[0].split(); key = next((t for t in main if t not in ("SE", "NE", "E", "W") and not t.isdigit()), "")
        near = [(seg_dist(x, y, *a, *b), (a, b, hw), nm) for a, b, hw, nm in w.named_grid.get((int(x // 40), int(y // 40)), ())]
        hits = sorted((q for q in near if key in q[2] and q[0] < 25), key=lambda q: q[0]) or sorted((q for q in near if q[0] < 25), key=lambda q: q[0])
        if hits and can_at_stop(w, x, y, hits[0][1]): stops += 1
    inter = [I for I in w.inters if max(I[1].values()) >= 5.3 and CORE_R < math.hypot(*I[0]) < CITY_R - 20]
    for I in round_robin(inter, lambda I: I[0], 400, rng):
        if len(w.out["trash_can_city"]) >= CITY_TOTALS["trash"]: break
        if not spaced(placed_xy(w, "trash_can_city"), *I[0], 60): continue
        spots = corner_spots(w, I, [n for n in I[1] if I[1][n] >= 5.3]); rng.shuffle(spots); spots.sort(key=lambda s: s[3])
        for seg, t, side, _ in spots:
            px, py, o, _ = w.verge(seg, t, side)
            if w.put("trash_can_city", px, py, yaw_of(*o), max_spread=0.13): corners_n += 1; break
    print(f"  city trash cans: +{stops} TriMet stops, +{corners_n} intersections")


def city_usps(w):
    rng = w.rng; inter = [I for I in w.inters if sorted(I[1].values())[-2] >= 5.3 and math.hypot(*I[0]) < CITY_R - 30]; where = []
    for gap in (420, 340, 270, 200, 150):                                  # widest spacing first
        rng.shuffle(inter)
        for I in inter:
            if len(w.out["mailbox_usps_blue"]) >= CITY_TOTALS["usps"]: break
            if not spaced(placed_xy(w, "mailbox_usps_blue"), *I[0], gap): continue
            for seg, t, side, _ in sorted(corner_spots(w, I, list(I[1])), key=lambda s: s[3]):
                px, py, o, _ = w.verge(seg, t, side)
                if w.put("mailbox_usps_blue", px, py, yaw_of(*o), scale=1.0, max_spread=0.13): where.append(" & ".join(sorted(I[1]))); break
    assert len(w.out["mailbox_usps_blue"]) == CITY_TOTALS["usps"]; print(f"  city USPS boxes: +{len(where)}: {'; '.join(where)}")


def city_libraries(w):
    rng = w.rng; c = []
    for nm, segs in w.named.items():                                       # quiet residential streets, SE 28th - 58th
        for a, b, hw in segs:
            if hw > 4.6: continue
            L = math.hypot(b[0] - a[0], b[1] - a[1])
            for i in range(max(1, int(L / 18))):
                t = rng.random(); x, y = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
                if -1150 < x < 1600 and math.hypot(x, y) < CITY_R - 20: c.append(((a, b, hw), t, (x, y)))
    for gap in (210, 170, 130):
        for seg, t, _ in round_robin(c, lambda q: q[2], 300, rng):
            if len(w.out["little_free_library"]) >= CITY_TOTALS["library"]: return
            x, y, o, _ = w.verge(seg, t, rng.choice((1, -1)), 1.02)
            if not spaced(placed_xy(w, "little_free_library"), x, y, gap): continue
            if not any("Residential" in b.use and b.area > 60 and b.dist(x, y) < 16 for b in w.bgrid.get((int(x // CELL), int(y // CELL)), ())): continue
            w.put("little_free_library", x, y, yaw_of(*o), scale=rng.uniform(0.97, 1.04), max_spread=0.12)
    raise AssertionError("not enough clean library spots")


def city_homes(w):
    rng = w.rng; frames = {}; homes = []
    for b in w.blds:
        if "Residential" not in b.use or not 60 <= b.area <= 330 or not CORE_R <= math.hypot(*b.c) < CITY_R - 25: continue
        hit = w.close_street(*b.c)
        if hit and hit[0] < 34: frames[id(b)] = street_frame(w, b, hit); homes.append(b)
    trio, yard = home_dressers(w, frames); n_trio = len(w.out["bin_garbage_gray"]); n_yard = sum(b.yard for b in w.blds); pool = len(homes)
    homes = round_robin(homes, lambda b: b.c, 165, rng)
    for b in homes:
        if n_trio < CITY_TOTALS["trio"] and trio(b): n_trio += 1; b.trio = True
        if n_yard < CITY_TOTALS["yard"] and yard(b): n_yard += 1; b.yard = True
        if n_trio >= CITY_TOTALS["trio"] and n_yard >= CITY_TOTALS["yard"]: break
    assert n_trio == CITY_TOTALS["trio"] and n_yard == CITY_TOTALS["yard"], (n_trio, n_yard)
    kinds = ("dog_golden_retriever", "dog_labrador_black"); n = sum(len(w.out[k]) for k in kinds)
    for gap in (230, 170, 120):                                            # one dog per few blocks, on the front lawn
        for b in homes:
            if n >= CITY_TOTALS["dog"]: break
            if "Single" not in b.use or not spaced(placed_xy(w, *kinds), *b.c, gap): continue
            f, s, hf, hs = frames[id(b)][:4]
            for _ in range(8):
                a, c = hf + rng.uniform(1.6, 3.4), rng.uniform(-0.8, 0.8) * hs; x, y = b.c[0] + f[0] * a + s[0] * c, b.c[1] + f[1] * a + s[1] * c
                if w.roads.clearance(x, y) > 3.4 and w.put(kinds[n % 2], x, y, yaw_of(*f) + rng.uniform(-0.9, 0.9), walks=True, wall=0.5, max_spread=0.05): n += 1; break
    assert n == CITY_TOTALS["dog"], n
    print(f"  city homes: {n_trio} roll-cart trios, {n_yard} dressed yards, {n} dogs in total ({pool} more street-facing houses available)")


def city_cafes(w):
    old = placed_xy(w, "cafe_table_umbrella"); streets = (("Hawthorne Boulevard", 12), ("Belmont Street", 8), ("Division Street", 22))
    for st, n in streets:
        lo, hi = NIGHTLIFE_X.get(st, (1, 0))
        cafes_on(w, st, n, lambda x, y: math.hypot(x, y) < CITY_R - 20 and not lo < x < hi, list(old), bin_cap=3)
    print("  city cafe sets: " + ", ".join(f"+{n} {st}" for st, n in streets))


def city_picnic(w):
    old = placed_xy(w, "picnic_table_park"); P = [p for r in w.parks["Sewallcrest Park"] for p in r]; xs, ys = [p[0] for p in P], [p[1] for p in P]
    picnic_in(w, "Laurelhurst Park", 6, (-640, -70, 975, 1340), list(old)); picnic_in(w, "Mount Tabor Park", 10, (1380, 2040, -330, 640), list(old))
    picnic_in(w, "Sewallcrest Park", 15, (min(xs), max(xs), min(ys), max(ys)), [], gap=9.0, max_walk=99.0)
    print("  city picnic tables: +6 Laurelhurst Park, +10 Mt. Tabor Park, +15 Sewallcrest Park")


def place_city(w):
    w.rng = random.Random(9092026); hero = {k: len(v) for k, v in w.out.items()}
    w.add_city_buildings(); city_park_obstacles(w); city_trash(w); city_usps(w); city_cafes(w); city_libraries(w); city_homes(w); city_picnic(w)
    return hero


def report_coverage(w):
    """Where the props ended up, by City of Portland neighbourhood."""
    hoods = []
    for f in json.loads((DATA_DIR / "neighborhoods.geojson").read_text())["features"]:
        g = f["geometry"]; pr = f["properties"]; nm = next((str(pr[k]) for k in ("NAME", "MAPLABEL", "name") if pr.get(k)), "?")
        for poly in ([g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]): hoods.append((nm, [w.proj.ll_to_xy(c[0], c[1]) for c in poly[0]]))
    tally = defaultdict(int); far = 0.0
    for rs in w.out.values():
        for r in rs: tally[next((n for n, P in hoods if point_in_poly_xy(r[0], -r[2], P)), "elsewhere")] += 1; far = max(far, math.hypot(r[0], r[2]))
    print(f"  coverage (all stages) to {far:.0f} m: " + ", ".join(f"{k} {v}" for k, v in sorted(tally.items(), key=lambda q: -q[1])))


# =============================================================================
# 6. VALIDATION
# =============================================================================

def validate(w):
    """Re-check the written JSON from scratch, independent of the placement passes."""
    data = json.loads(OUT_JSON.read_text()); assert list(data) == NAMES; bad = []; lo_road = lo_b = 9e9; dz = []
    recs = [(n, r) for n in NAMES for r in data[n]]; surf = {(m[0], m[1], m[2]): m[4] for m in w.meta}
    for n, (gx, gy, gz, yaw, sc) in recs:
        x, y = gx, -gz; C = corners(x, y, yaw, FOOT[n]); porch = surf[(n, x, y)] == "porch"
        rc = min(w.roads.clearance(*p) for p in C + [(x, y)]); lo_road = min(lo_road, rc)
        if rc < ROAD_CLEAR: bad.append((n, x, y, "road", rc))
        if not porch:
            bd = min(w.bdist(*p) for p in C + [(x, y)]); lo_b = min(lo_b, bd)
            if bd < 0: bad.append((n, x, y, "building", bd))
            if n == "cafe_table_umbrella" and w.bdist(x, y) < CANOPY_R: bad.append((n, x, y, "canopy", w.bdist(x, y)))
            g = [w.ground.z(*p) for p in C + [(x, y)]]; dz.append(max(g) - gy)
            if gy > min(g) + 0.002 or max(g) - gy > 0.18: bad.append((n, x, y, "height", gy - min(g)))
        if n != "traffic_cone_orange" and APRON[0] <= x <= APRON[2] and APRON[1] <= y <= APRON[3]: bad.append((n, x, y, "apron", 0))
    cells = defaultdict(list)
    for i, (n, r) in enumerate(recs): cells[(int(r[0] // 4), int(r[2] // 4))].append((i, corners(r[0], -r[2], r[3], FOOT[n])))
    for (i, k), L in cells.items():
        near = [q for a in (-1, 0, 1) for b in (-1, 0, 1) for q in cells.get((i + a, k + b), ())]
        bad += [("overlap", recs[a][0], recs[b][0]) for a, A in L for b, B in near if a < b and rects_overlap(A, B)]
    print(f"  validated {len(recs)} instances: min road-edge clearance {lo_road:.2f} m, min wall clearance {lo_b:.2f} m, "
          f"max uphill sink {max(dz):.3f} m (mean {sum(dz) / len(dz):.3f}), violations: {len(bad)}")
    if bad: raise RuntimeError(f"placement violations: {bad[:12]}")


def main():
    t0 = time.time(); bpy.ops.wm.read_factory_settings(use_empty=True); OUT_ASSETS.mkdir(parents=True, exist_ok=True); OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    if "--rebuild-glbs" in sys.argv or any(not (OUT_ASSETS / f"{n}.glb").exists() for n in NAMES):
        print("\n=== V8-LCP 1. Building 16 living-city props ===", flush=True)
        for p in props():
            fp = OUT_ASSETS / f"{p.name}.glb"; tris, lo, hi = p.finish(fp); rows.append((p.name, tris, [hi[k] - lo[k] for k in range(3)], lo[2], fp.stat().st_size))
        assert [r[0] for r in rows] == NAMES
    else: print("\n=== V8-LCP 1. All 16 prop GLBs present, kept as they are ===", flush=True)
    print("\n=== V8-LCP 2. Placing props ===", flush=True); w = World()
    print(f"  ground source: {'exported visible meshes' if w.ground.exact else 'PARTIAL meshes + DEM fallback'}; {len(w.blds)} buildings indexed")
    place_transit_and_corners(w); place_cafes(w); place_libraries(w)
    homes, frames = place_homes(w); place_dogs(w, homes, frames); place_picnic(w); place_cones(w)
    print(f"\n=== V8-LCP 3. City stage, {CORE_R:.0f} - {CITY_R:.0f} m ===", flush=True); hero = place_city(w)
    OUT_JSON.write_text(json.dumps(w.out, separators=(",", ":"))); validate(w); report_coverage(w)
    print(f"\n  {'prop':26s} {'hero':>6s} {'city':>6s} {'total':>6s}")
    for n in NAMES: print(f"  {n:26s} {hero[n]:6d} {len(w.out[n]) - hero[n]:6d} {len(w.out[n]):6d}")
    if rows: print(f"\n  {'prop':26s} {'tris':>5s} {'W x D x H (m)':>20s} {'min_z':>7s} {'GLB kB':>8s} {'placed':>7s}")
    for n, t, d, z, sz in rows: print(f"  {n:26s} {t:5d} {d[0]:6.2f} x{d[1]:5.2f} x{d[2]:5.2f} {z:7.3f} {sz / 1024:8.1f} {len(w.out[n]):7d}")
    print(f"\n  {OUT_JSON.name}: {sum(map(len, w.out.values()))} instances, {OUT_JSON.stat().st_size / 1024:.1f} kB\n=== V8-LCP COMPLETE in {time.time() - t0:.1f}s ===", flush=True)


if __name__ == "__main__":
    try:
        main()
    except BaseException:
        traceback.print_exc(); sys.stdout.flush(); sys.exit(1)
