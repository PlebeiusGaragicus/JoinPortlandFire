#!/usr/bin/env python3
"""
V9 PORTLAND STREET CAMPS: 7 encampment props + 14 collision-verified camp clusters (Blender 5.3)
------------------------------------------------------------------------------------------------
Run:
  /Applications/Blender.app/Contents/MacOS/Blender --background --python scripts/build_v9_portland_camps.py
  (append `-- --place-only` to re-run placement against rebuilt roads / terrain without re-exporting the GLBs)

Outputs:
  godot_sim/assets_v4/camp_*.glb        7 single-mesh, single-material props in real metres, min_z = 0.000, each with its
                                        own PBR atlas (albedo + normal + rough/metal; the fire ring adds an emissive map)
  godot_sim/data/portland_camps.json    {"meta": {...}, "camps": [{id, name, area, x, y, z, has_fire, fire, props}, ...]}
                                        props = {"<glb name>": [[gx, gy, gz, yaw_rad, scale], ...]}

Conventions (same as build_v8_living_city_props.py):
  * Props FACE Blender +Y (= Godot -Z): tent doors, the shelter's open side and the seated person's hands.
  * yaw is a rotation about Godot +Y, numerically equal to a CCW Blender Z rotation.
  * gy is ray-cast onto the exported terrain / road / sidewalk meshes, taking the lowest hit under the footprint,
    because lawns are drawn 0.16 m below the DEM and verges above it.

Every footprint is tested against OSM road and footway ribbons, the rendered road / sidewalk / path triangles, building
footprints, existing props and Station 9's surroundings. The written JSON is then re-validated from scratch and the
script exits non-zero if any rule is broken.
"""

import json
import math
import random
import struct
import sys
import time
import traceback
from collections import Counter, defaultdict
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parent
DATA_DIR = ROOT / "data"
SIM_DATA = ROOT / "godot_sim" / "data"
OUT_ASSETS = ROOT / "godot_sim" / "assets_v4"
OUT_JSON = SIM_DATA / "portland_camps.json"
sys.path.insert(0, str(SCRIPT_DIR))
from geo_utils import DEMSampler, LocalProjection, clean_ring_xy, point_in_poly_xy  # noqa: E402

TAU = math.tau
COLS = 4            # atlas tiles per row
TILE = 256          # px per material tile, set per prop by set_tile()
UU = VV = None


# =============================================================================
# 1. PROCEDURAL PBR TILES: (sRGB albedo, height, roughness, metallic[, emission])
# =============================================================================

def set_tile(px):
    global TILE, UU, VV
    TILE = px; u = (np.arange(px) + 0.5) / px
    UU, VV = np.meshgrid(u, u)      # row 0 = v 0 (Blender images are bottom-up)


def _noise(seed, fx, fy, octaves=3):
    """Tileable smooth value noise in 0..1, fx/fy = base cells across the tile."""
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


def _rgb(c): return np.ones((TILE, TILE, 3)) * np.array(c)
def _tint(c, f, lo, hi): return np.clip(_rgb(c) * (lo + (hi - lo) * f)[..., None], 0, 1)
def _mix(a, b, t): return a * (1 - t[..., None]) + b * t[..., None]
def _step(a, b, x): t = np.clip((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t)
def _ridge(seed, fx, fy, o=3): return 1.0 - np.abs(_noise(seed, fx, fy, o) * 2 - 1)      # creased-cloth noise


def tile_plain(c, seed=1, rough=0.55, metal=0.0, lo=0.86, hi=1.08, bump=0.4, cells=6):
    n = _noise(seed, cells, cells)
    return _tint(c, n, lo, hi), n * bump, rough + 0.14 * n, metal + 0 * n


def tile_tentfabric(c, seed, dirt=0.75):
    """Sun-faded ripstop: wrinkles, hem stitching, run-off streaks and a mud-splashed bottom edge (v = height)."""
    w = _ridge(seed, 3, 4); fade = _noise(seed + 1, 2, 2, 2); streak = _noise(seed + 2, 22, 2, 2)
    rip = ((UU * 46 % 1 < 0.07) | (VV * 46 % 1 < 0.07)).astype(float)
    a = _tint(c, 0.5 * w + 0.5 * fade, 0.80, 1.12)
    a = _mix(a, _rgb([0.5 * v + 0.33 for v in c]), np.clip(_step(0.45, 1.0, VV) * 0.34 * fade + rip * 0.05, 0, 1))
    mud = np.clip(_step(0.42, 0.0, VV + 0.22 * (_noise(seed + 3, 7, 7) - 0.5)) + 0.30 * _step(0.62, 0.8, streak) * _step(0.95, 0.35, VV), 0, 1)
    a = _mix(a, _rgb((0.27, 0.235, 0.185)), mud * dirt * 0.72)
    hem = ((VV > 0.030) & (VV < 0.040)).astype(float)
    return np.clip(a * (1 - 0.35 * hem)[..., None], 0, 1), w * 1.3 + rip * 0.05 - hem * 0.3, 0.56 + 0.26 * mud, 0.0 * w


def tile_tentdoor(fly, inner, seed):
    """Front panel: fly fabric around a zippered D-door whose corner hangs open on a dark interior."""
    a, h, r, m = tile_tentfabric(fly, seed)
    b, h2, r2, _ = tile_tentfabric(inner, seed + 20, 0.9)
    d = np.maximum(np.abs(UU - 0.5) / 0.33, 0) ** 2.6 + np.clip(VV / 0.74, 0, 2) ** 2.6      # < 1 inside the door
    inside = _step(1.01, 0.99, d)
    a = _mix(a, b, inside); h = h * (1 - inside) + (h2 - 0.15) * inside; r = r * (1 - inside) + r2 * inside
    mesh = inside * _step(0.43, 0.45, VV) * _step(0.80, 0.78, d)                                # no-see-um mesh window
    weave = 0.5 + 0.5 * np.sin(UU * 110 * TAU) * np.sin(VV * 110 * TAU)
    a = _mix(a, _tint((0.10, 0.105, 0.11), weave, 0.6, 1.3), mesh * 0.92)
    edge = 0.47 + 0.20 * np.clip(VV / 0.70, 0, 1) ** 1.6 + 0.012 * np.sin(VV * 30)             # door flap pulled aside
    gap = inside * _step(edge, edge + 0.012, UU) * _step(0.97, 0.94, d)
    a = _mix(a, _tint((0.022, 0.022, 0.026), _noise(seed + 30, 4, 4), 0.4, 1.8), gap); h = h - gap * 0.5
    fold = inside * np.exp(-((UU - edge + 0.014) / 0.014) ** 2)
    a = _mix(a, _rgb([min(1, v * 1.25 + 0.05) for v in inner]), fold * 0.8); h = h + fold * 0.9
    zipb = np.exp(-((d - 1.0) / 0.040) ** 2); teeth = ((np.arctan2(VV, UU - 0.5) * 55) % 1 < 0.5).astype(float)
    a = _mix(a, _tint((0.13, 0.13, 0.14), teeth, 0.6, 2.1), np.clip(zipb * 1.4, 0, 1) * (1 - gap)); h = h + zipb * 0.5
    return a, h, np.clip(r + gap * 0.3, 0, 1), m


def tile_tarp(c, seed):
    """Woven poly tarp: fold-crease grid, reinforced hem with brass grommets, mildew and grit."""
    w = _ridge(seed, 4, 4); weave = 0.5 + 0.25 * np.sin(UU * 150 * TAU) + 0.25 * np.sin(VV * 150 * TAU); n = _noise(seed + 1, 3, 3)
    crease = np.maximum(np.exp(-(((UU * 6) % 1 - 0.5) / 0.022) ** 2), np.exp(-(((VV * 4) % 1 - 0.5) / 0.016) ** 2))
    a = _tint(c, 0.45 * w + 0.15 * weave + 0.4 * n, 0.72, 1.18)
    a = _mix(a, _rgb((0.42, 0.62, 0.84)), np.clip(crease * 0.42 * (0.4 + n), 0, 1))
    grime = np.clip((_noise(seed + 2, 5, 5) - 0.52) * 2.8, 0, 1)
    a = _mix(a, _rgb((0.20, 0.215, 0.19)), grime * 0.55)
    e = np.minimum(np.minimum(UU, 1 - UU) * 1.25, np.minimum(VV, 1 - VV)); hem = _step(0.034, 0.030, e)
    a = np.clip(a * (1 - 0.14 * hem)[..., None], 0, 1)
    eye = np.zeros_like(UU)
    for k in range(7):
        t = 0.02 + 0.96 * k / 6
        for x, y in ((t, 0.018), (t, 0.982), (0.015, t), (0.985, t)): eye = np.maximum(eye, _step(0.0085, 0.0065, np.hypot((UU - x) * 1.2, VV - y)))
    a = _mix(a, _rgb((0.72, 0.60, 0.34)), eye)
    return a, w * 1.1 + crease * 0.8 + hem * 0.3 + weave * 0.05, 0.36 + 0.34 * grime + 0.08 * n, eye * 0.8


def tile_plaid(c1, c2, c3, seed):
    """Folded wool blanket seen from the side: plaid plus stacked fold edges along v."""
    a = _rgb(c1); s = lambda t, f, w, o=0.0: (((t * f + o) % 1) < w).astype(float)
    a = _mix(a, _rgb(c2), 0.55 * s(UU, 3, 0.34)); a = _mix(a, _rgb(c2), 0.55 * s(VV, 3, 0.34))
    a = _mix(a, _rgb(c3), 0.8 * np.maximum(s(UU, 3, 0.05, 0.4), s(VV, 3, 0.05, 0.4)))
    f = _noise(seed, 40, 40, 2); w = _ridge(seed + 1, 4, 3)
    return np.clip(a * (0.72 + 0.30 * f + 0.20 * w)[..., None], 0, 1), f * 0.5 + w, 0.93 + 0 * f, 0.0 * f


def tile_puffer(c, seed, rough=0.46):
    w = _ridge(seed, 9, 5); n = _noise(seed + 1, 5, 5)
    return _tint(c, 0.5 * w + 0.5 * n, 0.72, 1.28), w * 1.2, rough + 0.2 * n, 0.0 * n


def tile_bag(c, seed, rough=0.22):
    """Stretched, crinkled polyethylene."""
    w = _ridge(seed, 6, 3, 4) ** 1.6; f = _ridge(seed + 1, 14, 9, 2)
    return _tint(c, 0.6 * w + 0.4 * f, 0.70, 1.45), w * 2.3 + f * 0.7, rough + 0.16 * (1 - w), 0.0 * w


def tile_card(c=(0.56, 0.41, 0.26), seed=31, tape=True):
    flute = 0.5 + 0.5 * np.sin(UU * 60 * TAU); n = _noise(seed, 5, 5); wet = _step(0.55, 0.78, _noise(seed + 1, 3, 3))
    a = _mix(_tint(c, 0.25 * flute + 0.75 * n, 0.82, 1.14), _rgb([v * 0.52 for v in c]), wet * 0.7)
    if tape: a = _mix(a, _rgb((0.70, 0.55, 0.34)), 0.8 * ((VV > 0.46) & (VV < 0.55)).astype(float))
    return a, flute * 0.10 + n * 0.4, 0.90 - 0.08 * wet, 0.0 * n


def tile_lattice(c, seed=33):
    """Dairy crate wall: moulded rim plus diamond lattice with dark gaps."""
    p, q = (UU + VV) * 7 % 1, (UU - VV) * 7 % 1
    bar = np.maximum(_step(0.34, 0.26, np.minimum(p, 1 - p)), _step(0.34, 0.26, np.minimum(q, 1 - q)))
    e = np.minimum(np.minimum(UU, 1 - UU), np.minimum(VV, 1 - VV)); bar = np.maximum(bar, _step(0.10, 0.09, e)); n = _noise(seed, 5, 5)
    return _mix(_rgb((0.02, 0.02, 0.022)), _tint(c, n, 0.78, 1.10), bar), bar * 1.6, 0.52 + 0.3 * (1 - bar), 0.0 * n


def tile_wood(c, seed=4, rough=0.80):
    warp = _noise(seed, 2, 5, 2); g = 0.5 + 0.5 * np.sin((VV * 11 + warp * 4.5) * TAU); f = 0.35 * g + 0.65 * _noise(seed + 3, 4, 50, 2)
    return _tint(c, f, 0.66, 1.16), f * 0.9, rough + 0.12 * (1 - f), 0.0 * f


def _voronoi(seed, n):
    """(distance to nearest cell edge, cell id), tileable."""
    rng = np.random.default_rng(seed); P = rng.random((n, 2)); d1 = np.full((TILE, TILE), 9.0); d2 = d1.copy(); ix = np.zeros((TILE, TILE), int)
    for i, (px, py) in enumerate(P):
        dx = np.abs(UU - px); dy = np.abs(VV - py); d = np.hypot(np.minimum(dx, 1 - dx), np.minimum(dy, 1 - dy))
        nearer = d < d1; d2 = np.where(nearer, d1, np.minimum(d2, d)); ix = np.where(nearer, i, ix); d1 = np.where(nearer, d, d1)
    return d2 - d1, ix


def tile_coals(seed=51):
    """Ember bed: ash-dusted black lumps, orange light leaking between them and some lumps fully alight."""
    e, ix = _voronoi(seed, 300); hot = np.random.default_rng(seed + 1).random(300)[ix]; n = _noise(seed + 2, 12, 12)
    crack = np.exp(-(e / 0.011) ** 2); lump = np.clip((hot - 0.60) * 2.2, 0, 1) * (0.45 + 0.75 * n)
    g = np.clip(crack * (0.35 + 0.9 * _noise(seed + 3, 4, 4)) + lump * 0.9, 0, 1)
    em = np.dstack((g, 0.36 * g ** 1.5 + 0.20 * g ** 4, 0.045 * g ** 3))
    a = _mix(_tint((0.060, 0.053, 0.050), n, 0.5, 1.6), _rgb((0.43, 0.41, 0.39)), np.clip((n - 0.56) * 3, 0, 1) * (1 - g))
    return a, np.clip(e * 34, 0, 1) * 1.5, 0.95 + 0 * n, 0.0 * n, em


def tile_char(seed=55, glow=1.0):
    """Alligator-charred timber; u runs along the log and its middle third (over the coals) still glows in the checks."""
    e, _ = _voronoi(seed, 190); n = _noise(seed + 1, 6, 6); crack = np.exp(-(e / 0.010) ** 2)
    ends = np.clip(np.abs(UU - 0.5) * 2, 0, 1)
    a = _mix(_tint((0.040, 0.036, 0.034), n, 0.6, 1.8), _tint((0.30, 0.205, 0.13), _noise(seed + 2, 4, 40, 2), 0.6, 1.1), _step(0.66, 0.98, ends + 0.25 * (n - 0.5)))
    a = _mix(a, _rgb((0.50, 0.48, 0.46)), np.clip((_noise(seed + 4, 9, 9) - 0.66) * 4, 0, 1) * (1 - ends) * 0.7)
    g = np.clip(crack * _step(0.55, 0.10, ends) * (1.5 * n - 0.25) * glow, 0, 1)
    return a, np.clip(e * 26, 0, 1) * 1.3, 0.92 + 0 * n, 0.0 * n, np.dstack((g, 0.34 * g ** 1.5, 0.04 * g ** 3))


def tile_stone(seed=57):
    n = _noise(seed, 5, 5, 4); soot = _step(0.25, 0.85, VV + 0.5 * (_noise(seed + 1, 4, 4) - 0.5))
    return _mix(_tint((0.40, 0.385, 0.365), n, 0.62, 1.25), _tint((0.055, 0.050, 0.048), n, 0.6, 1.5), soot * 0.88), n * 1.8, 0.88 + 0 * n, 0.0 * n


def tile_face(skin, hair, seed=61):
    """Front-projected face, u = across, v = chin to crown: brows, tired eyes, cheeks and a full beard."""
    n = _noise(seed, 8, 8); X = np.abs(UU - 0.5)
    a = _tint(skin, n, 0.90, 1.06)
    a = _mix(a, _rgb((0.66, 0.34, 0.27)), 0.34 * np.exp(-((X - 0.19) / 0.08) ** 2 - ((VV - 0.43) / 0.07) ** 2))
    a = _mix(a, _rgb([v * 0.58 for v in skin]), 0.60 * np.exp(-((X - 0.155) / 0.095) ** 2 - ((VV - 0.555) / 0.050) ** 2))
    eye = np.hypot((X - 0.155) / 0.062, (VV - 0.555) / 0.021)
    a = _mix(a, _rgb((0.82, 0.79, 0.75)), _step(1.05, 0.90, eye)); a = _mix(a, _rgb((0.11, 0.075, 0.05)), _step(0.026, 0.021, np.hypot(X - 0.155, VV - 0.555)) * _step(1.1, 0.95, eye))
    a = _mix(a, _rgb((0.10, 0.065, 0.05)), 0.85 * np.exp(-((VV - 0.578 + 1.4 * (X - 0.155) ** 2) / 0.007) ** 2) * _step(0.075, 0.060, np.abs(X - 0.155)))
    a = _mix(a, _rgb(hair), 0.85 * np.exp(-((VV - 0.632 + 1.8 * (X - 0.15) ** 2) / 0.015) ** 2) * _step(0.095, 0.075, np.abs(X - 0.155)))
    strand = _noise(seed + 1, 50, 9, 2)
    beard = _step(0.0, 0.05, np.minimum(0.405 - VV + 0.9 * np.clip(X - 0.17, 0, 1), 1)) * (1 - 0.9 * np.exp(-((X) / 0.085) ** 2 - ((VV - 0.300) / 0.015) ** 2))
    a = _mix(a, _tint(hair, strand, 0.55, 1.5), np.clip(beard, 0, 1) * 0.95)
    a = _mix(a, _rgb((0.47, 0.25, 0.21)), 0.8 * np.exp(-(X / 0.075) ** 4 - ((VV - 0.300) / 0.012) ** 2))
    return a, strand * beard * 1.2 + n * 0.1, 0.56 + 0.32 * beard, 0.0 * n


def tile_knit(c, seed, ribs=26):
    r = 0.5 + 0.5 * np.sin(UU * ribs * TAU); p = 0.5 + 0.5 * np.sin(VV * 30 * TAU + np.sin(UU * ribs * TAU) * 1.5); n = _noise(seed, 5, 5)
    return _tint(c, 0.45 * r + 0.25 * p + 0.3 * n, 0.60, 1.25), r * 1.6 + p * 0.5, 0.94 + 0 * n, 0.0 * n


def tile_denim(c, seed):
    tw = 0.5 + 0.5 * np.sin((UU + VV) * 70 * TAU); n = _noise(seed, 4, 4); w = _ridge(seed + 1, 7, 4); worn = _step(0.55, 0.8, n)
    return _mix(_tint(c, 0.3 * tw + 0.7 * w, 0.72, 1.18), _rgb([v * 0.6 + 0.16 for v in c]), worn * 0.35), w * 1.2 + tw * 0.08, 0.88 + 0 * n, 0.0 * n


def tile_label(base, stripe, seed):
    """Drink-can / bottle wrap."""
    n = _noise(seed, 5, 5); b = ((VV > 0.30) & (VV < 0.72)).astype(float); z = ((UU * 2 % 1 > 0.25) & (UU * 2 % 1 < 0.7) & (VV > 0.42) & (VV < 0.60)).astype(float)
    return _mix(_mix(_tint(base, n, 0.85, 1.1), _rgb(stripe), b * 0.9), _rgb((0.92, 0.91, 0.87)), z), n * 0.2, 0.30 + 0.12 * n, 0.55 * (1 - b)


# =============================================================================
# 2. MESH BUILDER (every part carries tile-local UVs; one atlas material per prop)
# =============================================================================

def rot(ax=0.0, ay=0.0, az=0.0):
    return Matrix.Rotation(az, 3, "Z") @ Matrix.Rotation(ay, 3, "Y") @ Matrix.Rotation(ax, 3, "X")


I3 = Matrix.Identity(3)


class Prop:
    def __init__(self, name, tile_px=256, smooth_deg=55.0, double_sided=False, max_tris=2400):
        set_tile(tile_px)
        self.name, self.px, self.smooth, self.double, self.max_tris = name, tile_px, math.radians(smooth_deg), double_sided, max_tris
        self.v, self.f, self.tiles, self.ix = [], [], [], {}
        self.rng = random.Random(name)

    def tile(self, key, spec): self.ix[key] = len(self.tiles); self.tiles.append(spec)
    def _face(self, ids, uvs, tile, kind="solid"): self.f.append((tuple(ids), tuple(uvs), self.ix[tile], kind))

    # -- primitives ---------------------------------------------------------
    def box(self, c, s, tile, R=I3, taper=(1.0, 1.0), full_uv=False):
        """Box at centre c, size s. UV u follows each face's longer side (wood grain); full_uv maps the whole tile per face."""
        c = Vector(c); h = [x * 0.5 for x in s]; base = len(self.v); scale = max(max(s), 0.12)
        cs = [(sx * h[0], sy * h[1], sz * h[2]) for sz in (-1, 1) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        for x, y, z in cs: self.v.append(c + R @ Vector((x * (taper[0] if z > 0 else 1), y * (taper[1] if z > 0 else 1), z)))
        ou, ov = self.rng.random(), self.rng.random()
        for ids, a, b in (((0, 3, 2, 1), 0, 1), ((4, 5, 6, 7), 0, 1), ((0, 1, 5, 4), 0, 2), ((1, 2, 6, 5), 1, 2), ((2, 3, 7, 6), 0, 2), ((3, 0, 4, 7), 1, 2)):
            if s[b] > s[a] and not full_uv: a, b = b, a
            fu, fv = (1, 1) if full_uv else (s[a] / scale, s[b] / scale)
            self._face([base + i for i in ids], [((cs[i][a] / s[a] + 0.5) * fu + ou * (1 - fu), (cs[i][b] / s[b] + 0.5) * fv + ov * (1 - fv)) for i in ids], tile)

    def loft(self, rings, tile, cap0=None, cap1=None, captile=None, swap=False):
        """Skin closed rings (u along the loft, v around; swap exchanges them). cap = 'flat' or an apex point."""
        n = len(rings[0]); base = len(self.v); rings = [[Vector(p) for p in r] for r in rings]
        for r in rings: self.v.extend(r)
        cen = [sum(r, Vector()) / n for r in rings]; L = [0.0]
        for i in range(1, len(rings)): L.append(L[-1] + max((cen[i] - cen[i - 1]).length, 0.5 * (rings[i][0] - rings[i - 1][0]).length))
        T = max(L[-1], 1e-6); sw = (lambda u, v: (v, u)) if swap else (lambda u, v: (u, v))
        for i in range(len(rings) - 1):
            for j in range(n):
                k = (j + 1) % n
                self._face([base + i * n + j, base + i * n + k, base + (i + 1) * n + k, base + (i + 1) * n + j],
                           [sw(L[i] / T, j / n), sw(L[i] / T, (j + 1) / n), sw(L[i + 1] / T, (j + 1) / n), sw(L[i + 1] / T, j / n)], tile)
        for cap, ri in ((cap0, 0), (cap1, len(rings) - 1)):
            if cap is None: continue
            ct = captile or tile; ids = [base + ri * n + j for j in range(n)]
            if cap == "flat": self._face(ids, [(0.5 + 0.48 * math.cos(TAU * j / n), 0.5 + 0.48 * math.sin(TAU * j / n)) for j in range(n)], ct)
            else:
                a = len(self.v); self.v.append(Vector(cap)); ue = float(ri != 0)
                for j in range(n): self._face([ids[j], ids[(j + 1) % n], a], [sw(ue, j / n), sw(ue, (j + 1) / n), sw(ue, (j + 0.5) / n)], ct)

    def lathe(self, prof, seg, tile, c=(0, 0, 0), R=I3, **kw):
        """prof = [(radius, z)...] revolved about local Z; u goes around, v along."""
        c = Vector(c)
        self.loft([[c + R @ Vector((r * math.cos(TAU * j / seg), r * math.sin(TAU * j / seg), z)) for j in range(seg)] for r, z in prof], tile, swap=True, **kw)

    def tube(self, pts, r, seg, tile, cap0=None, cap1=None, captile=None, flat=1.0):
        """Round bar along a polyline; r is a scalar or a per-point list, flat squashes the section vertically."""
        pts = [Vector(p) for p in pts]; rs = r if isinstance(r, (list, tuple)) else [r] * len(pts); rings = []; a = None
        for i, p in enumerate(pts):
            d = (pts[min(i + 1, len(pts) - 1)] - pts[max(i - 1, 0)]).normalized()
            if a is None: a = d.cross(Vector((0, 0, 1)) if abs(d.z) < 0.9 else Vector((0, 1, 0)))
            a = (a - d * a.dot(d)).normalized(); b = d.cross(a)                     # parallel-transported frame: no twisting
            rings.append([p + a * rs[i] * math.cos(TAU * j / seg) + b * rs[i] * flat * math.sin(TAU * j / seg) for j in range(seg)])
        self.loft(rings, tile, cap0=cap0, cap1=cap1, captile=captile)

    def grid(self, fn, nu, nv, tile, ref, uv=(0, 0, 1, 1)):
        """Open sheet sampled from fn(u, v), wound to face away from the interior point ref."""
        base = len(self.v); P = [Vector(fn(i / nu, j / nv)) for j in range(nv + 1) for i in range(nu + 1)]; self.v.extend(P); ref = Vector(ref)
        u0, v0, u1, v1 = uv; q = []; s = 0.0
        for j in range(nv):
            for i in range(nu):
                ids = [j * (nu + 1) + i, j * (nu + 1) + i + 1, (j + 1) * (nu + 1) + i + 1, (j + 1) * (nu + 1) + i]
                q.append((ids, [(u0 + (u1 - u0) * a / nu, v0 + (v1 - v0) * b / nv) for a, b in ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1))]))
                s += (P[ids[2]] - P[ids[0]]).cross(P[ids[3]] - P[ids[1]]).dot(P[ids[0]] - ref)
        for ids, uvs in q:
            if s < 0: ids, uvs = ids[::-1], uvs[::-1]
            self._face([base + k for k in ids], uvs, tile, "sheet")

    def blob(self, c, r, tile, nu=12, nv=8, R=I3, amp=0.0, freq=2.3, floor=None, shape=None, tile_fn=None, uv_fn=None):
        """Ellipsoid with low-frequency lumps. shape(t) scales the radius from bottom (0) to top (1); floor flattens it."""
        c = Vector(c); ph = [self.rng.uniform(0, TAU) for _ in range(6)]; base = len(self.v); D = []
        for j in range(nv + 1):
            t = j / nv; el = (t - 0.5) * math.pi
            for i in range(nu):
                az = TAU * i / nu; d = Vector((math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el))); D.append(d)
                k = 1 + amp * (math.sin(d.x * freq * 2 + d.z * freq + ph[0]) + math.sin(d.y * freq * 2 - d.z * freq + ph[1]) + 0.6 * math.sin((d.x - d.y) * freq * 3 + ph[2])) / 2
                s = shape(t) if shape else 1.0
                p = c + R @ Vector((d.x * r[0] * k * s, d.y * r[1] * k * s, d.z * r[2] * (k if shape is None else 1)))
                if floor is not None: p.z = max(p.z, floor)
                self.v.append(p)
        for j in range(nv):
            for i in range(nu):
                k = (i + 1) % nu; ids = [j * nu + i, j * nu + k, (j + 1) * nu + k, (j + 1) * nu + i]; m = sum((D[q] for q in ids), Vector()) / 4
                uvs = [uv_fn(D[q]) for q in ids] if uv_fn else [(i / nu, j / nv), ((i + 1) / nu, j / nv), ((i + 1) / nu, (j + 1) / nv), (i / nu, (j + 1) / nv)]
                if j == 0: ids, uvs = [ids[0], ids[2], ids[3]], [uvs[0], uvs[2], uvs[3]]
                elif j == nv - 1: ids, uvs = ids[:3], uvs[:3]
                self._face([base + q for q in ids], uvs, tile_fn(m) if tile_fn else tile)

    def slab(self, c, s, tile, R=I3, puff=0.20, n=16):
        """Soft folded block (blanket, cushion): rounded-rectangle plan, bulging sides, planar-mapped top and bottom."""
        c = Vector(c); rings = []
        for zz, k in ((-0.5, 0.90), (-0.36, 0.98), (0.0, 1.0), (0.36, 0.98), (0.5, 0.90)):
            ring = []
            for j in range(n):
                a = TAU * (j + 0.5) / n; ca, sa = math.cos(a), math.sin(a); q = (abs(ca) ** 7 + abs(sa) ** 7) ** (-1 / 7)
                w = 1 + 0.025 * self.rng.uniform(-1, 1); ring.append(Vector((ca * q * s[0] / 2 * k * w, sa * q * s[1] / 2 * k * w, zz * s[2] * (1 - puff * 0.3 * self.rng.random()))))
            rings.append(ring)
        self.loft([[c + R @ q for q in ring] for ring in rings], tile, swap=True); m = max(s[0], s[1])
        for ring, z in ((rings[0], -0.5), (rings[-1], 0.55)):
            b = len(self.v); pts = ring + [Vector((0, 0, z * s[2]))]; self.v.extend(c + R @ q for q in pts); uv = [(0.5 + q.x / m * 0.96, 0.5 + q.y / m * 0.96) for q in pts]
            for j in range(n): k = (j + 1) % n; self._face([b + j, b + k, b + n] if z > 0 else [b + k, b + j, b + n], [uv[j], uv[k], uv[n]] if z > 0 else [uv[k], uv[j], uv[n]], tile, "sheet")

    def bag(self, c, r, h, tile, tie="tie", n=14, lean=(0, 0), ears=True):
        """Full refuse bag: slumped belly, gathered pleats and a knotted neck."""
        c = Vector(c); ph = [self.rng.uniform(0, TAU) for _ in range(4)]; rings = []
        for t, k in ((0.0, 0.70), (0.05, 0.90), (0.20, 1.03), (0.40, 1.0), (0.58, 0.84), (0.72, 0.56), (0.81, 0.27), (0.86, 0.13), (0.90, 0.11), (1.0, 0.24)):
            ring = []
            for j in range(n):
                a = TAU * j / n; w = 1 + 0.07 * math.sin(2 * a + ph[0] + t * 2) + 0.05 * math.sin(3 * a + ph[1] - t * 4) + (0.11 if t > 0.5 else 0.035) * math.cos(a * n / 2 + ph[2] * (t < 0.5))
                ring.append(c + Vector((r * k * w * math.cos(a) + lean[0] * t * t, r * k * w * math.sin(a) * 0.93 + lean[1] * t * t, h * t * (1 + (0.05 * math.sin(a * 2 + ph[3]) if t > 0.3 else 0)))))
            rings.append(ring)
        self.loft(rings, tile, cap0="flat", cap1=sum(rings[-1], Vector()) / n - Vector((0, 0, h * 0.06)), swap=True)
        nk = sum(rings[7], Vector()) / n
        self.lathe([(r * 0.155, -0.010), (r * 0.175, 0.0), (r * 0.155, 0.012)], 8, tie, c=nk)
        if ears:
            for s in (-1, 1):
                a = ph[0]; d = Vector((math.cos(a) * s, math.sin(a) * s, 0)); self.tube([nk, nk + d * r * 0.24 + Vector((0, 0, 0.035)), nk + d * r * 0.42 + Vector((0, 0, -0.005))], [0.010, 0.022, 0.006], 5, tile, cap1="flat", flat=0.45)

    # -- finish ---------------------------------------------------------------
    def tri_count(self): return sum(len(f[0]) - 2 for f in self.f)

    def fit(self, size):
        """Scale to the target W x D x H, centred in X/Y and seated on z = 0. Refuses to distort a badly sized model."""
        lo = [min(p[k] for p in self.v) for k in range(3)]; hi = [max(p[k] for p in self.v) for k in range(3)]; k = [size[i] / (hi[i] - lo[i]) for i in range(3)]
        assert max(k) / min(k) < 1.15, f"{self.name}: fit would distort the model, scales {k}"
        self.v = [Vector(((p[0] - (lo[0] + hi[0]) / 2) * k[0], (p[1] - (lo[1] + hi[1]) / 2) * k[1], (p[2] - lo[2]) * k[2])) for p in self.v]

    def _atlas(self):
        rows = 2 ** math.ceil(math.log2(max(1, math.ceil(len(self.tiles) / COLS)))); T = self.px; W, H = COLS * T, rows * T
        alb, nor, orm, emi = (np.ones((H, W, 4)) for _ in range(4)); alb[..., :3] = 0.5; nor[..., :3] = (0.5, 0.5, 1.0); orm[..., 1] = 0.7; orm[..., 2] = 0; emi[..., :3] = 0
        for i, spec in enumerate(self.tiles):
            a, h, r, m = spec[:4]; y, x = (i // COLS) * T, (i % COLS) * T; s = np.s_[y:y + T, x:x + T]; k = 2.2 * T / 256
            gy, gx = np.gradient(h); n = np.dstack((-gx * k, -gy * k, np.ones_like(gx))); n /= np.linalg.norm(n, axis=2, keepdims=True)
            alb[s][..., :3] = np.clip(a, 0, 1); nor[s][..., :3] = n * 0.5 + 0.5; orm[s][..., 1] = np.clip(r, 0.04, 1); orm[s][..., 2] = np.clip(m, 0, 1)
            if len(spec) > 4: emi[s][..., :3] = np.clip(spec[4], 0, 1)
        out = {}
        for suf, arr, cs in (("albedo", alb, "sRGB"), ("normal", nor, "Non-Color"), ("orm", orm, "Non-Color"), ("emission", emi, "sRGB")):
            if suf == "emission" and not any(len(t) > 4 for t in self.tiles): continue
            im = bpy.data.images.new(f"{self.name}_{suf}", W, H, alpha=False); im.colorspace_settings.name = cs
            im.pixels.foreach_set(arr.astype(np.float32).ravel()); im.update(); im.pack(); out[suf] = im
        return out, rows

    def finish(self, path):
        ims, rows = self._atlas(); pad = 3.0 / self.px
        mat = bpy.data.materials.new(f"CAMP_{self.name}"); mat.use_backface_culling = not self.double
        nt = mat.node_tree; bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
        def tex(k): t = nt.nodes.new("ShaderNodeTexImage"); t.image = ims[k]; return t.outputs["Color"]
        nt.links.new(tex("albedo"), bsdf.inputs["Base Color"])
        sep = nt.nodes.new("ShaderNodeSeparateColor"); nt.links.new(tex("orm"), sep.inputs["Color"])
        nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"]); nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])
        nm = nt.nodes.new("ShaderNodeNormalMap"); nt.links.new(tex("normal"), nm.inputs["Color"]); nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
        if "emission" in ims: nt.links.new(tex("emission"), bsdf.inputs["Emission Color"]); bsdf.inputs["Emission Strength"].default_value = 3.0

        bm = bmesh.new(); uvl = bm.loops.layers.uv.new("UVMap"); vs = [bm.verts.new(p) for p in self.v]; solids = []
        for ids, uvs, ti, kind in self.f:
            f = bm.faces.new([vs[i] for i in ids]); f.smooth = True; cx, cy = ti % COLS, ti // COLS
            for lp, (u, v) in zip(f.loops, uvs): lp[uvl].uv = ((cx + pad + min(max(u, 0), 1) * (1 - 2 * pad)) / COLS, (cy + pad + min(max(v, 0), 1) * (1 - 2 * pad)) / rows)
            if kind == "solid": solids.append(f)
        bmesh.ops.recalc_face_normals(bm, faces=solids)
        for v in [v for v in bm.verts if not v.link_faces]: bm.verts.remove(v)
        for e in bm.edges: e.smooth = len(e.link_faces) == 2 and e.calc_face_angle(0.0) < self.smooth
        tris = self.tri_count(); me = bpy.data.meshes.new(self.name); bm.to_mesh(me); bm.free(); me.materials.append(mat)
        ob = bpy.data.objects.new(self.name, me); bpy.context.scene.collection.objects.link(ob)
        ob.modifiers.new("wn", "WEIGHTED_NORMAL").keep_sharp = True
        bpy.ops.object.select_all(action="DESELECT"); ob.select_set(True)
        bpy.ops.export_scene.gltf(filepath=str(path), export_format="GLB", use_selection=True, export_apply=True,
                                  export_yup=True, export_materials="EXPORT", export_animations=False)
        lo = [min(p[k] for p in self.v) for k in range(3)]; hi = [max(p[k] for p in self.v) for k in range(3)]
        assert tris <= self.max_tris, f"{self.name}: {tris} tris > {self.max_tris}"
        assert abs(lo[2]) < 1e-5, f"{self.name}: min_z = {lo[2]}"
        return tris, [hi[k] - lo[k] for k in range(3)], lo[2]


# =============================================================================
# 3. THE 7 PROPS (front = +Y)
# =============================================================================

def _dome(p, W, D, H, cap_r):
    """Two crossed poles on the diagonals, four fabric panels sagging between them, a bathtub floor and a vent cap."""
    def surf(th, t, k=1.0):
        ph = t * math.pi / 2; n = 3.4 - 1.3 * t; c, s = math.cos(th), math.sin(th)
        q = (abs(c) ** n + abs(s) ** n) ** (-1 / n) * math.cos(ph) ** 0.84 * k * (1 - 0.060 * math.sin(2 * ph) * math.cos(2 * th) ** 2)
        return Vector((W / 2 * q * c, D / 2 * q * s, H * math.sin(ph) ** 0.94 * (1 - 0.028 * math.cos(2 * th) ** 2 * math.sin(2 * ph))))
    core = (0, 0, 0.3)
    for i, tile in enumerate(("door", "fly", "fly", "fly")):                     # +Y, -X, -Y, +X
        a0 = math.pi / 4 + i * math.pi / 2
        hem = lambda u: 0.035 if tile == "door" else 0.055 + 0.070 * math.sin(u * math.pi) ** 2
        p.grid(lambda u, v, a0=a0, hem=hem: surf(a0 + u * math.pi / 2, hem(u) + (0.985 - hem(u)) * v) + Vector((0, 0, 0.010 * math.sin(u * 9 + i) * (1 - v))), 10, 10, tile, core)
        p.grid(lambda u, v, a0=a0: surf(a0 + u * math.pi / 2, 0.17 * v, 0.955), 8, 1, "tub", core)
    for a in (math.pi / 4, 3 * math.pi / 4):                                     # shock-corded fibreglass poles in their sleeves
        half = [surf(a, t, 1.012) + Vector((0, 0, 0.008)) for t in (0.0, 0.10, 0.22, 0.36, 0.50, 0.64, 0.78, 0.90)]
        other = [Vector((-q.x, -q.y, q.z)) for q in half]; p.tube(half + [Vector((0, 0, H + 0.012))] + other[::-1], 0.0085, 5, "pole", "flat", "flat")
    def cap(u, v):                                                               # square vent cap lifted off the crown
        a = u * TAU + math.pi / 4; q = (abs(math.cos(a)) ** 3 + abs(math.sin(a)) ** 3) ** (-1 / 3) * cap_r * max(1 - v, 0.02); d = abs(math.sin(2 * a))
        return q * math.cos(a), q * math.sin(a), H - 0.055 - 0.018 * d + 0.100 * (1 - (1 - v) ** 1.7)
    p.grid(cap, 16, 3, "cap", core, uv=(0.05, 0.5, 0.95, 1.0))
    for k in range(4):                                                           # corner guy lines and bent steel stakes
        a = math.pi / 4 + k * math.pi / 2; g = surf(a, 0.24, 1.01); o = Vector((math.copysign(W / 2 + 0.055, g.x), math.copysign(D / 2 + 0.055, g.y), 0.012))
        p.tube([g, o], 0.0035, 3, "line"); p.tube([o + Vector((0, 0, -0.012)), o + Vector((0, 0, 0.05))], 0.006, 4, "pole", cap1="flat")
    return surf


def make_tent_blue():
    p = Prop("camp_dome_tent_blue", 512, double_sided=True)
    p.tile("fly", tile_tentfabric((0.115, 0.285, 0.505), 101)); p.tile("door", tile_tentdoor((0.115, 0.285, 0.505), (0.47, 0.50, 0.53), 104))
    p.tile("tub", tile_tentfabric((0.30, 0.32, 0.345), 107, 1.0)); p.tile("cap", tile_tentfabric((0.44, 0.47, 0.50), 109, 0.3))
    p.tile("pole", tile_plain((0.20, 0.21, 0.22), 111, 0.34, 0.5)); p.tile("line", tile_plain((0.80, 0.78, 0.62), 112, 0.8))
    p.tile("roll", tile_tentfabric((0.47, 0.50, 0.53), 113, 0.4)); p.tile("shoe", tile_plain((0.085, 0.075, 0.068), 114, 0.75))
    s = _dome(p, 2.09, 1.89, 1.19, 0.36)
    a = [s(math.radians(58), t, 1.025) for t in (0.10, 0.24, 0.40, 0.54)]; p.tube(a, [0.020, 0.040, 0.038, 0.016], 7, "roll", "flat", "flat")      # door flap tied back
    for x, w in ((0.20, 0.12), (0.33, -0.22)):                                   # boots left outside the door
        R = rot(az=w); q = Vector((x, 0.905, 0)); p.blob(q + Vector((0, 0.0, 0.035)), (0.046, 0.085, 0.045), "shoe", 8, 5, R=R, floor=0.0); p.lathe([(0.040, 0.03), (0.041, 0.13), (0.032, 0.132), (0.030, 0.07)], 8, "shoe", c=q - R @ Vector((0, 0.045, 0)), cap1="flat")
    p.fit((2.2, 2.0, 1.25)); return p


def make_tent_green():
    p = Prop("camp_dome_tent_green", 512, double_sided=True)
    p.tile("fly", tile_tentfabric((0.255, 0.295, 0.135), 201)); p.tile("door", tile_tentdoor((0.255, 0.295, 0.135), (0.72, 0.325, 0.085), 204))
    p.tile("tub", tile_tentfabric((0.70, 0.31, 0.08), 207, 1.0)); p.tile("cap", tile_tentfabric((0.74, 0.345, 0.095), 209, 0.3))
    p.tile("pole", tile_plain((0.62, 0.60, 0.55), 211, 0.38, 0.3)); p.tile("line", tile_plain((0.85, 0.42, 0.12), 212, 0.8))
    p.tile("bed", tile_plaid((0.33, 0.085, 0.075), (0.075, 0.075, 0.085), (0.75, 0.68, 0.50), 213)); p.tile("tape", tile_bag((0.47, 0.48, 0.49), 214, 0.30))
    s = _dome(p, 1.99, 1.69, 1.14, 0.30)
    def patch(u, v): return s(math.radians(205 + 16 * u), 0.42 + 0.17 * v, 1.012)   # duct-tape repair on the windward panel
    p.grid(patch, 3, 2, "tape", (0, 0, 0.3)); p.grid(lambda u, v: s(math.radians(201 + 24 * u), 0.48 + 0.05 * v, 1.018), 4, 1, "tape", (0, 0, 0.3))
    p.slab((-0.22, 0.79, 0.055), (0.52, 0.22, 0.10), "bed", rot(az=0.16))         # blanket spilling out of the doorway
    p.fit((2.1, 1.8, 1.20)); return p


def make_tarp():
    p = Prop("camp_tarp_shelter", 512, double_sided=True)
    p.tile("tarp", tile_tarp((0.035, 0.205, 0.600), 301)); p.tile("stick", tile_wood((0.40, 0.305, 0.205), 303)); p.tile("rope", tile_plain((0.77, 0.66, 0.36), 305, 0.85, cells=20))
    p.tile("card", tile_card(seed=306)); p.tile("bag", tile_puffer((0.165, 0.205, 0.145), 308, 0.62)); p.tile("blank", tile_plaid((0.24, 0.27, 0.32), (0.10, 0.11, 0.14), (0.66, 0.60, 0.46), 309))
    p.tile("brick", tile_plain((0.42, 0.185, 0.125), 311, 0.9, lo=0.6, hi=1.2, bump=1.4, cells=12)); p.tile("pillow", tile_plain((0.66, 0.63, 0.57), 312, 0.92, lo=0.7))
    X = 1.17; yr, zr = 0.22, 1.405
    def tarp(u, v):
        """v: 0 = weighted back hem, 0.62 = ridge rope, 1 = raised front eave."""
        x = (u - 0.5) * 2 * X; e = abs(u - 0.5) * 2; sag = (1 - e * e)
        ridge = Vector((x, yr, zr - 0.085 * sag)); back = Vector((x * 1.03, -1.03, 0.022 + 0.020 * (1 + math.sin(u * 15)) * (1 - 0.3 * e))); eave = Vector((x * 1.02, 0.99, 1.00 - 0.145 * sag + 0.02 * math.sin(u * 12)))
        if v < 0.62:
            t = v / 0.62; q = back.lerp(ridge, t); q.z -= (0.100 + 0.045 * math.sin(u * 8.5 + 0.6)) * math.sin(t * math.pi) * (0.45 + 0.55 * sag); q.y += 0.022 * math.sin(u * 19 + t * 5) * math.sin(t * math.pi)
        else:
            t = (v - 0.62) / 0.38; q = ridge.lerp(eave, t); q.z -= (0.052 + 0.03 * math.sin(u * 11)) * math.sin(t * math.pi)
        return q
    p.grid(tarp, 20, 16, "tarp", (0, 0, 0.35))
    def side(u, v):                                                              # loose end flap closing the windward gable
        top = tarp(0.0, 0.10 + 0.55 * u); q = Vector((top.x - 0.05 * (1 - v) ** 2 - 0.035 * math.sin(u * 13) * (1 - v), top.y + 0.05 * (1 - v) * math.sin(u * 7), top.z * v + 0.03 * (1 - v))); return q
    p.grid(side, 9, 6, "tarp", (0.5, 0, 0.3), uv=(0.05, 0.0, 0.6, 0.55))
    for s in (-1, 1):
        p.tube([(s * (X + 0.005), yr + 0.03, 0.0), (s * (X + 0.02), yr + 0.015, 0.75), (s * (X - 0.005), yr, 1.44)], [0.024, 0.021, 0.017], 7, "stick", "flat", "flat")       # ridge poles
        p.tube([(s * (X + 0.05), 1.05, 0.0), (s * (X + 0.02), 1.00, 0.55), (s * X * 1.015, 0.985, 1.045)], [0.020, 0.017, 0.014], 6, "stick", "flat", "flat")                   # eave poles
        p.tube([(s * X, yr, 1.40), (s * 1.385, yr + s * 0.10, 0.02)], 0.0055, 4, "rope"); p.tube([(s * 1.385, yr + s * 0.10, 0.0), (s * 1.375, yr + s * 0.10, 0.10)], 0.012, 5, "stick", "flat", "flat")
        p.lathe([(0.026, -0.022), (0.030, 0.0), (0.026, 0.022)], 7, "rope", c=(s * (X - 0.002), yr, 1.395))
    p.tube([(-X, yr, 1.41)] + [((u - 0.5) * 2 * X, yr, zr - 0.085 * (1 - (2 * u - 1) ** 2) + 0.010) for u in (0.2, 0.4, 0.6, 0.8)] + [(X, yr, 1.41)], 0.0065, 4, "rope")
    for x, y, w in ((-0.95, -1.03, 0.2), (-0.30, -1.045, -0.15), (0.38, -1.03, 0.1), (1.0, -1.02, -0.3)): p.box((x, y, 0.065), (0.20, 0.095, 0.062), "brick", rot(az=w))
    p.box((0.08, -0.06, 0.010), (1.95, 1.05, 0.020), "card", rot(az=0.03)); p.box((-0.25, 0.20, 0.027), (1.20, 0.80, 0.014), "card", rot(az=-0.16))
    p.tube([(-0.62, -0.12, 0.115), (-0.30, -0.10, 0.135), (0.05, -0.11, 0.145), (0.40, -0.14, 0.125), (0.70, -0.13, 0.105), (0.84, -0.13, 0.09)], [0.26, 0.285, 0.275, 0.25, 0.22, 0.14], 12, "bag", "flat", "flat", flat=0.36)
    p.slab((-0.78, -0.10, 0.11), (0.28, 0.44, 0.13), "pillow", rot(ay=0.10)); p.slab((0.52, 0.28, 0.085), (0.50, 0.36, 0.12), "blank", rot(az=0.3)); p.slab((0.50, 0.28, 0.175), (0.44, 0.31, 0.09), "blank", rot(az=0.22))
    p.fit((2.8, 2.2, 1.45)); return p


def _lerp(a, b, t): return a + (b - a) * t


def make_cart():
    p = Prop("camp_shopping_cart", 256, max_tris=3600)
    p.tile("chrome", tile_plain((0.66, 0.67, 0.68), 401, 0.24, 0.92, lo=0.72)); p.tile("red", tile_plain((0.58, 0.045, 0.04), 402, 0.42)); p.tile("rub", tile_plain((0.055, 0.055, 0.058), 403, 0.78))
    p.tile("bl1", tile_plaid((0.38, 0.10, 0.085), (0.09, 0.085, 0.095), (0.72, 0.63, 0.42), 404)); p.tile("bl2", tile_plain((0.235, 0.300, 0.275), 406, 0.94, lo=0.65, hi=1.2, bump=1.6, cells=14))
    p.tile("pack", tile_puffer((0.115, 0.135, 0.185), 408, 0.72)); p.tile("roll", tile_puffer((0.63, 0.27, 0.06), 410, 0.55)); p.tile("wht", tile_bag((0.74, 0.74, 0.72), 412, 0.34))
    p.tile("blk", tile_bag((0.040, 0.040, 0.043), 414)); p.tile("tie", tile_plain((0.70, 0.12, 0.09), 416, 0.5)); p.tile("strap", tile_plain((0.05, 0.05, 0.055), 417, 0.85))
    # Basket: top rim (T) to floor (B), corners ordered -x-y, +x-y, +x+y, -x+y. The child-seat end is -Y, under the handle
    T = [Vector(q) for q in ((-0.265, -0.385, 0.865), (0.265, -0.385, 0.865), (0.215, 0.455, 0.815), (-0.215, 0.455, 0.815))]
    B = [Vector(q) for q in ((-0.205, -0.340, 0.435), (0.205, -0.340, 0.435), (0.155, 0.365, 0.475), (-0.155, 0.365, 0.475))]
    for k, t in enumerate((0.0, 0.16, 0.32, 0.48, 0.64, 0.80, 1.0)):
        r = [B[i].lerp(T[i], t) for i in range(4)]; w = 0.0062 if k in (0, 6) else 0.0028
        for i in range(4): p.tube([r[i], r[(i + 1) % 4]], w, 5 if k in (0, 6) else 3, "chrome")
    for i, n in ((0, 9), (1, 15), (2, 8), (3, 15)):
        j = (i + 1) % 4
        for k in range(n + 1): p.tube([B[i].lerp(B[j], k / n), T[i].lerp(T[j], k / n)], 0.0028, 3, "chrome")
    for k in range(1, 8): p.tube([B[0].lerp(B[1], k / 8), B[3].lerp(B[2], k / 8)], 0.0028, 3, "chrome")
    for k in range(1, 9): p.tube([B[0].lerp(B[3], k / 9), B[1].lerp(B[2], k / 9)], 0.0028, 3, "chrome")
    for s in (-1, 1):                                                            # chassis, uprights, handle arms and casters
        p.tube([(s * 0.155, 0.40, 0.155), (s * 0.235, -0.36, 0.145), (s * 0.250, -0.395, 0.19), (s * 0.262, -0.390, 0.84), (s * 0.262, -0.425, 0.935), (s * 0.262, -0.462, 0.958)], 0.0115, 7, "chrome", "flat", "flat")
        p.tube([(s * 0.200, -0.05, 0.15), (s * 0.185, 0.03, 0.44)], 0.0085, 5, "chrome")
        for x, y in ((s * 0.150, 0.345), (s * 0.235, -0.335)):
            p.lathe([(0.020, -0.013), (0.060, -0.013), (0.063, 0.0), (0.060, 0.013), (0.020, 0.013)], 14, "rub", c=(x, y, 0.063), R=rot(ay=math.pi / 2), cap0="flat", cap1="flat", captile="chrome")
            for q in (-1, 1): p.box((x + q * 0.019, y + 0.010, 0.100), (0.004, 0.030, 0.095), "chrome")
            p.box((x, y + 0.012, 0.147), (0.044, 0.044, 0.008), "chrome")
    p.tube([(-0.155, 0.40, 0.155), (0.155, 0.40, 0.155)], 0.0115, 7, "chrome")
    for k in range(5): y = -0.28 + 0.15 * k; w = _lerp(0.228, 0.165, k / 4); p.tube([(-w, y, 0.152), (w, y, 0.152)], 0.004, 4, "chrome")
    p.tube([(-0.272, -0.462, 0.958), (0.272, -0.462, 0.958)], 0.0165, 10, "red", "flat", "flat"); p.box((0, -0.375, 0.845), (0.40, 0.010, 0.055), "red")
    # Load
    p.slab((0.0, 0.05, 0.535), (0.33, 0.60, 0.115), "bl2"); p.slab((0.005, 0.09, 0.640), (0.35, 0.56, 0.105), "bl1", rot(az=0.05)); p.slab((-0.01, 0.13, 0.735), (0.35, 0.47, 0.095), "bl2", rot(az=-0.06))
    R = rot(az=0.10); c = Vector((0.0, 0.335, 0.850)); a = R @ Vector((1, 0, 0))    # sleeping-bag roll across the nose
    p.tube([c - a * 0.235, c - a * 0.215, c - a * 0.10, c - a * 0.09, c - a * 0.08, c + a * 0.08, c + a * 0.09, c + a * 0.10, c + a * 0.215, c + a * 0.235], [0.070, 0.094, 0.097, 0.085, 0.097, 0.097, 0.085, 0.097, 0.094, 0.070], 12, "roll", "flat", "flat")
    for q in (-0.09, 0.09): p.tube([c + a * (q - 0.011), c + a * (q + 0.011)], 0.0895, 12, "strap")
    R = rot(ax=-0.28, az=-0.08); c = Vector((0.03, -0.07, 0.845))                 # backpack lying against the seat flap
    p.blob(c, (0.155, 0.120, 0.215), "pack", 14, 9, R=rot(ax=-0.95, az=-0.08), amp=0.03, shape=lambda t: 1.0 if 0.3 < t < 0.7 else 1.10)
    p.blob(c + Vector((0.0, 0.065, 0.055)), (0.105, 0.085, 0.060), "pack", 10, 6, R=rot(az=-0.08)); p.tube([(-0.055, -0.16, 0.935), (0.01, -0.19, 0.962), (0.085, -0.165, 0.94)], 0.008, 4, "strap")
    for s in (-1, 1): p.tube([(s * 0.065 + 0.02, -0.215, 0.90), (s * 0.085 + 0.02, -0.11, 0.958), (s * 0.075 + 0.03, 0.02, 0.935)], 0.0125, 4, "strap", flat=0.4)
    p.bag((0.175, -0.19, 0.60), 0.085, 0.30, "wht", n=10, ears=False); p.bag((-0.165, -0.16, 0.56), 0.095, 0.36, "blk", n=10, ears=False)
    p.bag((-0.14, -0.415, 0.60), 0.060, 0.32, "wht", n=10, ears=False, lean=(0, -0.035)); p.slab((0.0, 0.05, 0.215), (0.34, 0.50, 0.105), "blk")   # grocery bag on the handle, bag on the lower rack
    p.fit((0.58, 0.95, 0.98)); return p


def make_trash():
    p = Prop("camp_trash_pile", 256, max_tris=3300)
    p.tile("blk", tile_bag((0.036, 0.036, 0.039), 501)); p.tile("wht", tile_bag((0.76, 0.76, 0.74), 503, 0.33)); p.tile("tie", tile_plain((0.72, 0.10, 0.08), 505, 0.5)); p.tile("card", tile_card(seed=506))
    p.tile("card2", tile_card((0.62, 0.48, 0.32), 508, False)); p.tile("crate", tile_lattice((0.075, 0.20, 0.47))); p.tile("can1", tile_label((0.70, 0.71, 0.72), (0.66, 0.06, 0.06), 510)); p.tile("can2", tile_label((0.70, 0.71, 0.72), (0.07, 0.24, 0.52), 511))
    p.tile("brown", tile_plain((0.20, 0.085, 0.022), 512, 0.10)); p.tile("green", tile_plain((0.055, 0.19, 0.075), 513, 0.10)); p.tile("cup", tile_label((0.86, 0.84, 0.79), (0.16, 0.36, 0.25), 514)); p.tile("dark", tile_plain((0.02, 0.02, 0.022), 515, 0.9))
    p.box((-0.10, 0.20, 0.012), (1.02, 0.72, 0.022), "card", rot(az=0.14)); p.box((0.24, -0.12, 0.034), (0.86, 0.60, 0.020), "card2", rot(ax=0.012, az=-0.32)); p.box((-0.38, 0.24, 0.045), (0.62, 0.50, 0.016), "card", rot(az=0.5))
    p.bag((-0.30, -0.22, 0.02), 0.285, 0.54, "blk", lean=(0.03, 0.02)); p.bag((0.20, -0.33, 0.02), 0.255, 0.47, "blk", lean=(-0.05, 0.03)); p.bag((-0.02, 0.06, 0.03), 0.225, 0.42, "wht", lean=(0.04, 0.02))
    p.bag((-0.52, 0.10, 0.02), 0.215, 0.37, "blk", lean=(-0.03, 0.05)); p.bag((0.47, -0.16, 0.02), 0.195, 0.35, "wht", lean=(0.05, 0.0))
    # Dented open carton with one flap torn down
    R = rot(az=0.42); c = Vector((0.44, 0.27, 0.0)); w, d, h = 0.36, 0.28, 0.24
    for o, s in (((0, d / 2, h / 2), (w, 0.008, h)), ((0, -d / 2, h / 2), (w, 0.008, h)), ((w / 2, 0, h / 2), (0.008, d, h)), ((-w / 2, 0, h / 2), (0.008, d, h)), ((0, 0, 0.03), (w, d, 0.01))): p.box(c + R @ Vector(o) + Vector((0, 0, 0.022)), s, "card2", R)
    p.box(c + R @ Vector((0, d / 2 + 0.055, h - 0.005)), (w, 0.13, 0.006), "card2", R @ rot(ax=-0.75)); p.box(c + R @ Vector((w / 2 + 0.045, 0, h + 0.045)), (0.12, d, 0.006), "card2", R @ rot(ay=-0.6)); p.box(c + R @ Vector((-w / 2 + 0.05, 0, h + 0.050)), (0.12, d, 0.006), "card2", R @ rot(ay=0.5))
    p.slab(c + Vector((0, 0, 0.15)), (0.28, 0.20, 0.16), "blk", R)
    R = rot(ax=0.10, az=-0.22); c = Vector((-0.52, 0.40, 0.165)); p.box(c, (0.33, 0.33, 0.275), "crate", R, full_uv=True); p.box(c + R @ Vector((0, 0, 0.1385)), (0.285, 0.285, 0.004), "dark", R)      # milk crate
    def can(x, y, tile, az, up=False): p.lathe([(0.026, 0), (0.033, 0.006), (0.033, 0.112), (0.027, 0.121)], 10, tile, c=(x, y, 0.0) if up else (x, y, 0.033), R=I3 if up else rot(ax=math.pi / 2, az=az), cap0="flat", cap1="flat")
    def bottle(x, y, tile, az, up=False): p.lathe([(0.030, 0), (0.034, 0.008), (0.034, 0.125), (0.028, 0.150), (0.0135, 0.180), (0.0135, 0.232)], 10, tile, c=(x, y, 0.0) if up else (x, y, 0.034), R=I3 if up else rot(ax=math.pi / 2, az=az), cap0="flat", cap1="flat")
    can(0.70, 0.10, "can1", 0.6); can(0.10, 0.585, "can2", 2.1); can(-0.20, 0.60, "can1", 0, True); can(0.66, -0.34, "can2", -0.7); can(0.62, 0.53, "can1", 1.4); can(-0.74, -0.14, "can2", 0, True)
    bottle(0.30, 0.56, "brown", 1.1); bottle(-0.72, -0.36, "green", 2.6); bottle(0.755, 0.34, "brown", 0, True); bottle(-0.05, -0.56, "green", 1.75)
    for x, y, a in ((0.02, 0.42, 0.9), (0.55, 0.60, 2.4)): p.lathe([(0.028, 0), (0.041, 0.11), (0.043, 0.112)], 10, "cup", c=(x, y, 0.063), R=rot(ax=math.pi / 2 + 0.11, az=a), cap0="flat", cap1="flat", captile="dark")
    p.slab((-0.33, 0.53, 0.018), (0.24, 0.16, 0.035), "wht", rot(az=0.4))
    p.fit((1.6, 1.3, 0.58)); return p


def make_fire():
    p = Prop("camp_fire_ring", 256, smooth_deg=48)
    p.tile("coal", tile_coals()); p.tile("char", tile_char()); p.tile("char2", tile_char(58, 0.8)); p.tile("stone", tile_stone()); p.tile("plank", tile_char(59, 0.6)); p.tile("ash", tile_plain((0.30, 0.29, 0.28), 62, 0.96, lo=0.5, hi=1.3, bump=1.0, cells=10))
    p.lathe([(0.335, 0.0), (0.325, 0.022), (0.255, 0.034)], 20, "ash"); n = 20; rings = []                                     # ash skirt, then the domed ember bed
    for r, z in ((0.262, 0.030), (0.205, 0.058), (0.13, 0.082), (0.06, 0.092)): rings.append([(r * math.cos(TAU * j / n), r * math.sin(TAU * j / n), z + 0.010 * math.sin(j * 2.7 + r * 40)) for j in range(n)])
    # Planar UVs across the ember bed keep the coals evenly sized
    b = len(p.v); p.v.extend(Vector(q) for r in rings for q in r); p.v.append(Vector((0, 0, 0.098))); uv = lambda i: (0.5 + p.v[i].x / 0.56, 0.5 + p.v[i].y / 0.56)
    for i in range(3):
        for j in range(n): q = [b + i * n + j, b + i * n + (j + 1) % n, b + (i + 1) * n + (j + 1) % n, b + (i + 1) * n + j]; p._face(q, [uv(k) for k in q], "coal")
    for j in range(n): q = [b + 3 * n + j, b + 3 * n + (j + 1) % n, b + 4 * n]; p._face(q, [uv(k) for k in q], "coal")
    for k in range(11):                                                          # mismatched, sooty field stones
        a = TAU * (k + 0.25 * p.rng.random()) / 11; s = p.rng.uniform(0.88, 1.10); p.blob((0.306 * math.cos(a), 0.306 * math.sin(a), 0.048), (0.066 * s, 0.092 * s, 0.064 * p.rng.uniform(0.85, 1.25)), "stone", 9, 6, R=rot(az=a + p.rng.uniform(-0.25, 0.25)), amp=0.13, freq=1.9, floor=0.0)
    for a, z, t, r, L, tl in ((0.25, 0.120, 0.10, 0.036, 0.27, "char"), (1.45, 0.150, -0.16, 0.032, 0.26, "char2"), (2.45, 0.185, 0.22, 0.029, 0.25, "char"), (0.85, 0.225, -0.26, 0.025, 0.22, "char2")):    # crossed logs
        d = Vector((math.cos(a) * math.cos(t), math.sin(a) * math.cos(t), math.sin(t))); c = Vector((0, 0, z)); pts = [c + d * L * s + Vector((0, 0, 0.006 * math.sin(s * 5 + a))) for s in (-1, -0.94, -0.45, 0, 0.45, 0.94, 1)]
        p.tube(pts, [r * 0.82, r, r * 0.97, r * 0.84, r * 0.95, r, r * 0.80], 8, tl, "flat", "flat", captile="ash")
    p.box((0.055, -0.045, 0.205), (0.46, 0.078, 0.017), "plank", rot(ay=-0.44, az=2.9)); p.box((-0.065, 0.055, 0.195), (0.44, 0.074, 0.016), "plank", rot(ay=-0.46, az=-1.15))      # broken pallet slats
    p.fit((0.75, 0.75, 0.33)); return p


def _curve(P, n):
    """Catmull-Rom resample of a joint chain so elbows and knees bend instead of kinking."""
    P = [Vector(q) for q in P]; Q = [P[0] * 2 - P[1]] + P + [P[-1] * 2 - P[-2]]; out = []
    for i in range(n + 1):
        s = min(i / n * (len(P) - 1), len(P) - 1 - 1e-6); k = int(s); t = s - k; a, b, c, d = Q[k:k + 4]
        out.append(0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t + (3 * b - a - 3 * c + d) * t ** 3))
    return out


def make_person():
    p = Prop("camp_seated_person", 256, smooth_deg=70, max_tris=4200)
    skin, hair = (0.66, 0.455, 0.345), (0.155, 0.110, 0.080)
    p.tile("coat", tile_puffer((0.060, 0.070, 0.092), 601)); p.tile("hood", tile_plain((0.115, 0.115, 0.125), 603, 0.94, lo=0.7, hi=1.2, bump=1.2, cells=12)); p.tile("face", tile_face(skin, hair)); p.tile("hair", tile_knit(hair, 605, 34))
    p.tile("beanie", tile_knit((0.345, 0.085, 0.065), 606)); p.tile("jean", tile_denim((0.135, 0.165, 0.225), 607)); p.tile("boot", tile_plain((0.215, 0.140, 0.085), 609, 0.72, lo=0.55, hi=1.2, bump=1.2, cells=9)); p.tile("sole", tile_plain((0.045, 0.043, 0.042), 610, 0.85))
    p.tile("glove", tile_knit((0.085, 0.088, 0.092), 611)); p.tile("skin", tile_plain(skin, 612, 0.56, lo=0.9)); p.tile("crate", tile_lattice((0.58, 0.105, 0.075), 613)); p.tile("zip", tile_plain((0.42, 0.43, 0.44), 614, 0.35, 0.7))
    p.box((0, -0.015, 0.140), (0.33, 0.33, 0.28), "crate", full_uv=True)
    # Torso: hunched spine, horizontal quilting baffles. Rings are (z, spine y, half width, half depth)
    key = ((0.265, -0.010, 0.198, 0.172), (0.36, -0.020, 0.212, 0.182), (0.48, -0.018, 0.204, 0.170), (0.60, 0.005, 0.212, 0.160), (0.69, 0.030, 0.212, 0.146), (0.755, 0.050, 0.168, 0.122), (0.80, 0.064, 0.098, 0.088)); rings = []; N = 21; M = 16
    def body(t):
        s = min(t * (len(key) - 1), len(key) - 1 - 1e-6); k = int(s); f = s - k; return [_lerp(key[k][i], key[k + 1][i], f) for i in range(4)]
    for i in range(N + 1):
        z, cy, a, b = body(i / N); q = (0.012 if i % 3 else -0.007) if i < N - 3 else 0.0; rings.append([(math.copysign(abs(math.cos(TAU * j / M)) ** 0.86, math.cos(TAU * j / M)) * (a + q), cy + math.sin(TAU * j / M) * (b + q), z) for j in range(M)])
    p.loft(rings, "coat", cap0="flat", cap1="flat", swap=True)
    f = [body(t) for t in (0.02, 0.2, 0.4, 0.6, 0.78, 0.94)]; p.tube([(0, k[1] + k[3] + 0.011, k[0]) for k in f], 0.006, 5, "zip", "flat", "flat")
    hd = _curve([(-0.070, 0.165, 0.770), (-0.118, 0.090, 0.800), (-0.092, -0.022, 0.828), (0.0, -0.066, 0.838), (0.092, -0.022, 0.828), (0.118, 0.090, 0.800), (0.070, 0.165, 0.770)], 14)
    p.tube(hd, [0.024, 0.032, 0.039, 0.045, 0.049, 0.052, 0.054, 0.055, 0.054, 0.052, 0.049, 0.045, 0.039, 0.032, 0.024], 9, "hood", "flat", "flat")      # hood bunched round the collar
    for s in (-1, 1): p.tube([(s * 0.040, 0.178, 0.772), (s * 0.046, 0.192, 0.70), (s * 0.043, 0.187, 0.625)], 0.0042, 4, "zip", cap1="flat")
    p.lathe([(0.060, -0.05), (0.056, 0.05)], 12, "skin", c=(0, 0.085, 0.815))
    hc = Vector((0, 0.108, 0.918)); Rh = rot(ax=-0.13)                            # head, tipped down toward the fire
    face_uv = lambda d: (0.5 + d.x * 0.5, 0.5 + d.z * 0.5)
    p.blob(hc, (0.079, 0.098, 0.122), "face", 16, 12, R=Rh, shape=lambda t: 1.0 - 0.13 * max(0.0, 0.45 - t) / 0.45, tile_fn=lambda m: "face" if m.y > 0.05 else "hair", uv_fn=face_uv)
    at = lambda x, y, z: hc + Rh @ Vector((x, y, z)); b = len(p.v)
    p.v.extend([at(0, 0.096, 0.022), at(-0.017, 0.088, -0.026), at(0.017, 0.088, -0.026), at(0, 0.121, -0.021), at(0, 0.090, -0.036)])                    # nose
    for q in ((0, 1, 3), (0, 3, 2), (1, 4, 3), (4, 2, 3)): p._face([b + k for k in q], [(0.5, 0.5), (0.47, 0.46), (0.53, 0.46)], "skin")
    for s in (-1, 1): p.blob(at(s * 0.079, -0.006, 0.000), (0.011, 0.020, 0.030), "skin", 7, 5, R=Rh)
    Rb = Rh @ rot(ax=0.14); bc = at(0, -0.006, 0.030)                             # beanie with a turned-up cuff
    p.loft([[bc + Rb @ Vector((0.088 * r * math.cos(TAU * j / 20), 0.107 * r * math.sin(TAU * j / 20), z)) for j in range(20)] for r, z in ((0.985, 0.000), (1.075, 0.004), (1.095, 0.026), (1.060, 0.046), (1.0, 0.049), (1.0, 0.068), (0.91, 0.096), (0.70, 0.120), (0.38, 0.134))], "beanie", cap1=bc + Rb @ Vector((0, 0, 0.138)), swap=True)
    for s in (-1, 1):
        arm = _curve([(s * 0.178, 0.040, 0.712), (s * 0.248, 0.105, 0.600), (s * 0.256, 0.205, 0.500), (s * 0.190, 0.325, 0.540), (s * 0.118, 0.425, 0.598)], 12)
        p.tube(arm, [(_lerp(0.076, 0.050, i / 12)) * (1.0 if i % 3 else 0.90) for i in range(13)], 10, "coat", "flat", "flat")
        w, d = arm[-1], (arm[-1] - arm[-2]).normalized(); p.tube([w - d * 0.008, w + d * 0.022], [0.042, 0.039], 10, "glove", cap1="flat")
        # Open palm held up to the heat, fingers fanned
        Rp = rot(ax=-0.50, az=s * 0.22); pc = w + d * 0.048 + Vector((0, 0, 0.022)); p.blob(pc, (0.043, 0.019, 0.050), "glove", 10, 7, R=Rp)
        for k in range(4):
            x = -0.030 + 0.020 * k; L = (0.058, 0.070, 0.066, 0.052)[k if s < 0 else 3 - k]; o = lambda y, z, x=x: pc + Rp @ Vector((x * (1 + z * 3), y, z))
            p.tube([o(0, 0.032), o(0.0, 0.040 + L * 0.35)], 0.0105, 6, "glove", cap1="flat"); p.tube([o(0.0, 0.040 + L * 0.33), o(0.003, 0.040 + L * 0.7), o(0.012, 0.040 + L)], [0.0092, 0.0088, 0.0066], 6, "skin", cap1=o(0.015, 0.044 + L))
        o = lambda x, y, z: pc + Rp @ Vector((-s * x, y, z)); p.tube([o(0.030, 0.004, -0.012), o(0.053, 0.010, 0.010), o(0.063, 0.014, 0.034)], [0.0125, 0.0108, 0.008], 6, "skin", cap1=o(0.065, 0.015, 0.041))
        leg = _curve([(s * 0.095, 0.020, 0.345), (s * 0.128, 0.220, 0.400), (s * 0.158, 0.405, 0.425), (s * 0.150, 0.435, 0.270), (s * 0.142, 0.415, 0.115)], 12)
        p.tube(leg, [_lerp(0.096, 0.076, i / 6) if i <= 6 else _lerp(0.076, 0.060, (i - 6) / 6) * (1.0 if i % 2 else 1.05) for i in range(13)], 11, "jean", "flat", "flat")
        Rf = rot(az=-s * 0.13); q = Vector((s * 0.142, 0.415, 0)); sec = ((-0.065, 0.036, 0.085), (-0.045, 0.046, 0.120), (0.02, 0.047, 0.125), (0.075, 0.048, 0.090), (0.135, 0.050, 0.072), (0.185, 0.042, 0.058), (0.205, 0.022, 0.040))
        p.loft([[q + Rf @ Vector((w2 * math.copysign(abs(math.cos(a)) ** 0.7, math.cos(a)), y, 0.024 + h * max(math.sin(a), 0) ** 0.8)) for a in (TAU * j / 12 for j in range(12))] for y, w2, h in sec], "boot", cap0="flat", cap1="flat")
        p.loft([[q + Rf @ Vector((x * k, y * k + 0.07 * (1 - k), z)) for x, y in ((-0.040, -0.072), (0.040, -0.072), (0.050, 0.02), (0.055, 0.13), (0.040, 0.195), (0.0, 0.214), (-0.040, 0.195), (-0.055, 0.13), (-0.050, 0.02))] for k, z in ((1.0, 0.0), (1.02, 0.026))], "sole", cap0="flat", cap1="flat")
        p.lathe([(0.053, 0.0), (0.060, 0.012), (0.055, 0.030)], 11, "boot", c=(q.x, q.y - 0.006, 0.128))
    p.fit_height(1.08); return p


def _fit_height(self, h):
    lo = [min(q[k] for q in self.v) for k in range(3)]; hi = [max(q[k] for q in self.v) for k in range(3)]; self.fit([(hi[k] - lo[k]) * h / (hi[2] - lo[2]) for k in range(3)])


Prop.fit_height = _fit_height
MAKERS = {"camp_dome_tent_blue": make_tent_blue, "camp_dome_tent_green": make_tent_green, "camp_tarp_shelter": make_tarp, "camp_shopping_cart": make_cart,
          "camp_trash_pile": make_trash, "camp_fire_ring": make_fire, "camp_seated_person": make_person}
NAMES = list(MAKERS)


# =============================================================================
# 4. WORLD MODEL: roads, footways, buildings, obstacles, visible surface classes
# =============================================================================

# Curb-to-curb half widths used by build_v6_pbot_roads_and_streetscape.HW_SPECS
ROAD_HW = {"primary": 7.35, "primary_link": 5.5, "secondary": 6.15, "secondary_link": 4.8, "tertiary": 5.35, "tertiary_link": 4.4,
           "residential": 4.55, "unclassified": 4.55, "living_street": 4.0, "service": 2.6}
WALK_HW = {"footway": 1.25, "path": 1.2, "cycleway": 1.6, "pedestrian": 1.6, "steps": 1.0}
ROAD_CLEAR, WALK_CLEAR, WALL_CLEAR = 0.60, 0.15, 1.20      # minimum metres from any footprint point
FIRE_WALL, FIRE_TRUNK, FIRE_TENT = 3.0, 1.5, 1.2           # fire-ring edge to wall / trunk, tent edge to ring edge
STATION_KEEPOUT = 75.0                                     # no camp centre this close to Station 9
CAMP_SPACING = 60.0
MAX_SPREAD = 0.16                                          # ground relief tolerated under one prop
ROI = (-820.0, -820.0, 520.0, 1420.0)
CELL = 20.0
FOOT = {"camp_dome_tent_blue": (1.10, 1.00), "camp_dome_tent_green": (1.05, 0.90), "camp_tarp_shelter": (1.40, 1.10), "camp_shopping_cart": (0.29, 0.475),
        "camp_trash_pile": (0.80, 0.65), "camp_fire_ring": (0.375, 0.375), "camp_seated_person": (0.325, 0.42)}
SHELTERS = NAMES[:3]; B, G, S = SHELTERS
CART, TRASH, FIRE, PERSON = NAMES[3:]


def seg_dist(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay; L2 = dx * dx + dy * dy
    t = 0.0 if L2 < 1e-9 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L2))
    return math.hypot(px - ax - t * dx, py - ay - t * dy)


def ring_dist(x, y, R): return min(seg_dist(x, y, *R[i], *R[(i + 1) % len(R)]) for i in range(len(R)))
def cell(x, y): return int(x // CELL), int(y // CELL)


class SegGrid:
    def __init__(self): self.g = defaultdict(list)

    def add(self, a, b, hw, pad=14.0):
        for i in range(int((min(a[0], b[0]) - hw - pad) // CELL), int((max(a[0], b[0]) + hw + pad) // CELL) + 1):
            for j in range(int((min(a[1], b[1]) - hw - pad) // CELL), int((max(a[1], b[1]) + hw + pad) // CELL) + 1): self.g[(i, j)].append((*a, *b, hw))

    def clearance(self, x, y):
        """Distance beyond the nearest edge (negative = inside); 14 when nothing is near."""
        return min((seg_dist(x, y, *s[:4]) - s[4] for s in self.g.get(cell(x, y), ())), default=14.0)


class Surfaces:
    """Classifies and measures the topmost rendered surface at a point by ray-casting the exported GLBs."""
    SRC = {"terrain_roads_v4.glb": {"Terrain_HD_Summer2024_Ortho": "ground", "Terrain_Switchable_ESRI_Ortho": "ground", "Water_Reservoir_Pond": "water"},
           "roads_v7_seamless.glb": {"Road_Arterial_PBR_WetAsphalt": "road", "Road_Neighborhood_PBR_Asphalt": "road", "Park_Concrete_WalkPath": "path"},
           "pbot_sidewalks_v4.glb": {"PBOT_Concrete_Sidewalk": "sidewalk", "PBOT_ADA_YellowPad": "sidewalk", "PBOT_Bioswale_OregonDirt": "bioswale", "PBOT_Verge_LushGrass": "ground"}}
    REQUIRED = {"ground", "road", "path", "sidewalk"}

    def __init__(self, dem):
        self.dem = dem; V, T = defaultdict(list), defaultdict(list); off = Counter()
        for fn, classes in self.SRC.items():
            raw = (OUT_ASSETS / fn).read_bytes(); n = struct.unpack("<I", raw[12:16])[0]; j = json.loads(raw[20:20 + n]); blob = raw[28 + n:]
            def acc(i):
                a = j["accessors"][i]; bv = j["bufferViews"][a["bufferView"]]; k = {"SCALAR": 1, "VEC3": 3}[a["type"]]; dt = {5126: "<f4", 5125: "<u4", 5123: "<u2", 5121: "u1"}[a["componentType"]]
                assert not bv.get("byteStride") or bv["byteStride"] == np.dtype(dt).itemsize * k
                return np.frombuffer(blob, dt, a["count"] * k, bv.get("byteOffset", 0) + a.get("byteOffset", 0)).reshape(-1, k)
            mats = [m.get("name", "").split(".")[0] for m in j["materials"]]; unknown = set()
            for nd in j["nodes"]:
                if "mesh" not in nd: continue
                assert "rotation" not in nd and "scale" not in nd, f"{fn}: unexpected node transform"
                for pr in j["meshes"][nd["mesh"]]["primitives"]:
                    m = mats[pr["material"]]; c = classes.get(m)
                    if c is None: unknown.add(m); continue
                    p = acc(pr["attributes"]["POSITION"]).astype(np.float64) + np.array(nd.get("translation", (0, 0, 0))); p = np.column_stack((p[:, 0], -p[:, 2], p[:, 1]))
                    t = acc(pr["indices"]).reshape(-1, 3).astype(np.int64); q = p[t]; lo, hi = q.min(1), q.max(1)
                    t = t[(hi[:, 0] > ROI[0] - 20) & (lo[:, 0] < ROI[2] + 20) & (hi[:, 1] > ROI[1] - 20) & (lo[:, 1] < ROI[3] + 20)]
                    if not len(t): continue
                    used, inv = np.unique(t, return_inverse=True); V[c].append(p[used]); T[c].append(inv.reshape(-1, 3) + off[c]); off[c] += len(used)
            if unknown - {"Terrain_Maquette_Plinth"}: raise RuntimeError(f"{fn}: unclassified materials {unknown}; update Surfaces.SRC")
        assert self.REQUIRED <= set(V), f"missing surface classes: {self.REQUIRED - set(V)}"
        self.bvh = {c: BVHTree.FromPolygons(np.vstack(V[c]).tolist(), np.vstack(T[c]).tolist(), all_triangles=True) for c in V}
        print("  visible surfaces: " + ", ".join(f"{c} {sum(map(len, T[c]))} tris" for c in T))

    def top(self, x, y):
        """(height, class) of the highest surface within a few metres of the DEM."""
        o = Vector((x, y, self.dem.sample(x, y) + 3.0)); best = (None, None)
        for c, b in self.bvh.items():
            h = b.ray_cast(o, Vector((0, 0, -1)), 7.0)[0]
            if h is not None and (best[0] is None or h.z > best[0]): best = (h.z, c)
        return best


def yaw_to(dx, dy): return math.atan2(-dx, dy)            # yaw that points a prop's +Y along (dx, dy)


def corners(x, y, yaw, h, grow=0.0):
    c, s = math.cos(yaw), math.sin(yaw); a, b = h[0] + grow, h[1] + grow
    return [(x + c * i * a - s * k * b, y + s * i * a + c * k * b) for i, k in ((1, 1), (-1, 1), (-1, -1), (1, -1))]


def samples(x, y, yaw, h):
    """Grid over the whole footprint, edges included, never coarser than 0.35 m."""
    c, s = math.cos(yaw), math.sin(yaw); nx, ny = (max(2, math.ceil(2 * q / 0.35)) for q in h); out = []
    for i in range(nx + 1):
        for k in range(ny + 1): a, b = h[0] * (2 * i / nx - 1), h[1] * (2 * k / ny - 1); out.append((x + c * a - s * b, y + s * a + c * b))
    return out


def rects_overlap(A, B):
    for P in (A, B):
        for i in range(2):
            ex, ey = P[i + 1][0] - P[i][0], P[i + 1][1] - P[i][1]; a = [p[0] * ex + p[1] * ey for p in A]; b = [p[0] * ex + p[1] * ey for p in B]
            if max(a) <= min(b) or max(b) <= min(a): return False
    return True


def rect_point_dist(x, y, yaw, h, px, py):
    dx, dy = px - x, py - y; c, s = math.cos(-yaw), math.sin(-yaw); return math.hypot(max(abs(c * dx - s * dy) - h[0], 0), max(abs(s * dx + c * dy) - h[1], 0))


class World:
    def __init__(self):
        sa = json.loads((DATA_DIR / "study_area.json").read_text())["station"]
        self.proj = LocalProjection(sa["lat"], sa["lon"]); self.dem = DEMSampler(bpy, DATA_DIR / "dem_fma9.tif", self.proj, DATA_DIR / "dem_station9.tif")
        self.surf = Surfaces(self.dem); self._osm(); self._buildings(); self._obstacles()

    def _osm(self):
        els = json.loads((DATA_DIR / "osm_fma9.json").read_text())["elements"]; nodes = {e["id"]: self.proj.ll_to_xy(e["lon"], e["lat"]) for e in els if e["type"] == "node"}
        self.roads, self.walks, self.keepout, self.named = SegGrid(), SegGrid(), [], defaultdict(list); nr = nw = 0
        for e in els:
            if e["type"] != "way": continue
            t = e.get("tags") or {}; P = [nodes[n] for n in e["nodes"] if n in nodes]; hw = t.get("highway")
            if hw in WALK_HW:
                nw += 1
                for a, b in zip(P, P[1:]): self.walks.add(a, b, WALK_HW[hw])
            elif hw:
                nr += 1; w = ROAD_HW.get(hw, 4.55)                               # unknown carriageway types count as residential streets
                for a, b in zip(P, P[1:]):
                    self.roads.add(a, b, w)
                    if t.get("name") and hw != "service": self.named[t["name"]].append((a, b))
            if t.get("leisure") == "park" and t.get("name") == "Laurelhurst Park": self.park = P
            if t.get("leisure") in ("pitch", "playground", "garden", "swimming_pool", "track") or t.get("natural") == "water" or t.get("amenity") in ("school", "kindergarten"):
                if len(P) > 2: self.keepout.append(P)
        print(f"  OSM: {nr} roadways, {nw} footways / paths, {len(self.keepout)} pitches / playgrounds / gardens / ponds")

    def _buildings(self):
        self.blds = []; self.bgrid = defaultdict(list)
        for f in json.loads((DATA_DIR / "buildings.geojson").read_text())["features"]:
            g = f["geometry"]
            if not g: continue
            for poly in ([g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]):
                x, y = self.proj.ll_to_xy(*poly[0][0][:2])
                if not (ROI[0] - 120 < x < ROI[2] + 120 and ROI[1] - 120 < y < ROI[3] + 120): continue
                ring = clean_ring_xy([self.proj.ll_to_xy(c[0], c[1]) for c in poly[0]], min_edge=0.05)
                if len(ring) < 3: continue
                b = (ring, f["properties"].get("BLDG_USE") or ""); self.blds.append(b); xs, ys = [p[0] for p in ring], [p[1] for p in ring]
                for i in range(int((min(xs) - 14) // CELL), int((max(xs) + 14) // CELL) + 1):
                    for k in range(int((min(ys) - 14) // CELL), int((max(ys) + 14) // CELL) + 1): self.bgrid[(i, k)].append(b)
        print(f"  {len(self.blds)} building footprints indexed")

    def bdist(self, x, y, homes=False):
        """Signed distance to the nearest building (or single-family home); 14 when nothing is near."""
        best = 14.0
        for R, use in self.bgrid.get(cell(x, y), ()):
            if homes and "Single" not in use: continue
            d = ring_dist(x, y, R); best = min(best, -d if point_in_poly_xy(x, y, R) else d)
        return best

    def _obstacles(self):
        """Everything already standing in the JSON tables: (x, y, radius, is_trunk)."""
        self.obst = defaultdict(list); n = 0
        R = {"sim_v4_instances.json": {"conifers": 0.75, "broadleaves": 0.60, "streetlights": 0.35, "hydrants_3d": 1.0, "trimet_poles": 1.2, "bike_racks": 0.9, "signal_gantries": 0.6, "signs_stop": 0.3, "signs_speed20": 0.3,
                                       "signs_pedbike": 0.3, "signs_streetname": 0.3, "gas_meters": 0.9, "electric_meters": 0.6, "power_poles": 0.5, "water_meters": 0.35, "bushes": 0.7, "flowers_white": 0.5, "flowers_color": 0.5,
                                       "hedges_boxwood": 0.95, "hedges_arborvitae": 0.75, "fences_picket_red": 0.95, "arbors_red": 0.95, "fences_cedar_wire": 1.0, "fences_cedar": 1.0, "fences_chainlink": 1.0, "retaining_walls": 1.0, "bark_beds": 0.9},
             "living_city_props.json": {"*": 0.50, "picnic_table_park": 1.35, "cafe_table_umbrella": 1.05}, "laurelhurst_park_hero.json": {"willows": 1.0, "park_lamps": 0.35, "rhododendrons": 1.3, "boulders": 1.0, "ferns": 0.55}}
        for fn, radii in R.items():
            d = json.loads((SIM_DATA / fn).read_text())
            for k, rows in d.items():
                r = radii.get(k, radii.get("*") if isinstance(rows, list) else None)
                if r is None or not isinstance(rows, list): continue
                for it in rows:
                    x, y = float(it[0]), -float(it[2])
                    if ROI[0] < x < ROI[2] and ROI[1] < y < ROI[3]: self.obst[cell(x, y)].append((x, y, r, k in ("conifers", "broadleaves", "willows"))); n += 1
        print(f"  {n} existing trees / poles / signs / yard items / park props loaded as obstacles")

    def near_obst(self, x, y):
        i, k = cell(x, y)
        return [o for a in (i - 1, i, i + 1) for b in (k - 1, k, k + 1) for o in self.obst.get((a, b), ())]

    def trunk(self, x, y): return min((math.hypot(o[0] - x, o[1] - y) for o in self.near_obst(x, y) if o[3]), default=20.0)

    def why_bad(self, name, x, y, yaw):
        """None when the footprint is clean, otherwise the rule it breaks."""
        h = FOOT[name]; pts = samples(x, y, yaw, h)
        if any(self.roads.clearance(*p) < ROAD_CLEAR for p in pts): return "road"
        if any(self.walks.clearance(*p) < WALK_CLEAR for p in pts): return "footway"
        if any(self.bdist(*p) < WALL_CLEAR for p in pts): return "building"
        if name == FIRE and (self.bdist(x, y) < FIRE_WALL + h[0] or self.trunk(x, y) < FIRE_TRUNK + h[0]): return "fire clearance"
        if any(point_in_poly_xy(*p, K) for p in (corners(x, y, yaw, h) + [(x, y)]) for K in self.keepout): return "keepout"
        if any(rect_point_dist(x, y, yaw, h, ox, oy) < r for ox, oy, r, _ in self.near_obst(x, y)): return "obstacle"
        tops = [self.surf.top(*p) for p in pts]
        if any(c != "ground" for _, c in tops): return "surface"
        z = [t[0] for t in tops]
        return "slope" if max(z) - min(z) > MAX_SPREAD else None

    def ground_under(self, name, x, y, yaw): return min(self.surf.top(*p)[0] for p in samples(x, y, yaw, FOOT[name]))

    def streets(self, x, y):
        """Nearest street and the nearest street crossing it, from OSM names."""
        d = sorted((min(seg_dist(x, y, *a, *b) for a, b in segs), nm, min(segs, key=lambda s: seg_dist(x, y, *s[0], *s[1]))) for nm, segs in self.named.items())
        (_, n0, (a, b)) = d[0]; u = math.atan2(b[1] - a[1], b[0] - a[0])
        for _, nm, (c, e) in d[1:12]:
            if abs(math.sin(math.atan2(e[1] - c[1], e[0] - c[0]) - u)) > 0.6: return n0, nm
        return n0, d[1][1]


# =============================================================================
# 5. THE 14 CAMPS
# =============================================================================

# id, area, search centre (x east, y north), radius, in park?, fire?, shelters, carts, trash piles, residents.
# The display name in the JSON comes from the OSM streets nearest to wherever the search settles.
SITES = [
    ("laurelhurst_oak_35th",     "Laurelhurst Park",  (-470, 1092), 60, True,  True,  (B, S), 1, 1, 2),
    ("laurelhurst_oak_37th",     "Laurelhurst Park",  (-300, 1092), 55, True,  True,  (G,),   1, 1, 1),
    ("laurelhurst_stark_38th",   "Laurelhurst Park",  (-165,  982), 75, True,  False, (B,),   1, 1, 1),
    ("laurelhurst_chavez_south", "Laurelhurst Park",  (-78,  1110), 60, True,  True,  (G, B), 2, 1, 2),
    ("laurelhurst_chavez_north", "Laurelhurst Park",  (-82,  1290), 60, True,  False, (S,),   1, 1, 1),
    ("hawthorne_a",              "SE Hawthorne Blvd", (-600,  150), 85, False, True,  (S,),   2, 1, 2),
    ("hawthorne_b",              "SE Hawthorne Blvd", (-330,  150), 85, False, False, (B,),   1, 2, 1),
    ("hawthorne_c",              "SE Hawthorne Blvd", (  95,  165), 85, False, True,  (G, S), 1, 1, 2),
    ("hawthorne_d",              "SE Hawthorne Blvd", ( 320,  170), 85, False, False, (G,),   1, 1, 1),
    ("belmont_a",                "SE Belmont St",     (-545,  655), 85, False, True,  (B,),   1, 2, 1),
    ("belmont_b",                "SE Belmont St",     ( 240,  665), 85, False, False, (S,),   1, 1, 1),
    ("division_a",               "SE Division St",    (-545, -610), 85, False, True,  (G,),   2, 1, 2),
    ("division_b",               "SE Division St",    (-240, -610), 85, False, False, (B,),   1, 1, 1),
    ("division_c",               "SE Division St",    ( 170, -610), 85, False, True,  (S, G), 1, 2, 2),
]


def layout(w, rng, cx, cy, site, others=()):
    """Randomised but purposeful arrangement: shelters open toward the fire (or shared clearing), people face it."""
    *_, fire, shelters, n_cart, n_trash, n_ppl = site; placed = []
    def ok(n, x, y, yaw, gap=0.12):
        C = corners(x, y, yaw, FOOT[n], gap)
        return not any(rects_overlap(C, corners(*q[1:], FOOT[q[0]])) for q in placed) and w.why_bad(n, x, y, yaw) is None
    def put(n, tries, pose, gap=0.12):
        for _ in range(tries):
            x, y, yaw = pose(); x, y, yaw = round(x, 3), round(y, 3), round((yaw + math.pi) % TAU - math.pi, 4)          # test exactly what the JSON will hold
            if ok(n, x, y, yaw, gap): placed.append((n, x, y, yaw)); return True
        return False
    def polar(r0, r1, a=None, spread=math.pi, face=0.25, turn=0.0):
        def pose():
            t = (a if a is not None else 0) + rng.uniform(-spread, spread); r = rng.uniform(r0, r1); x, y = cx + r * math.cos(t), cy + r * math.sin(t); return x, y, yaw_to(cx - x, cy - y) + turn + rng.uniform(-face, face)
        return pose
    if fire and not put(FIRE, 1, lambda: (cx, cy, rng.uniform(-3, 3))): return None
    base = rng.uniform(0, TAU); r_t = FOOT[FIRE][0] + FIRE_TENT if fire else 0.75
    for i, s in enumerate(shelters):
        r = r_t + FOOT[s][1]; a = base + i * rng.choice((-1, 1)) * rng.uniform(1.5, 2.3)
        if not put(s, 10, polar(r + 0.05, r + 0.75, a, 0.25, 0.22), 0.25): return None
    for i in range(n_ppl):                                                       # hands 0.15-0.35 m from the stones; without a fire they sit by the doorway
        if not put(PERSON, 40, polar(0.98, 1.16, face=0.12) if fire else polar(0.15, 0.75, base + math.pi, 1.2, 0.7, math.pi), 0.10): return None
    for n, k in ((CART, n_cart), (TRASH, n_trash)):
        for _ in range(k):
            if not put(n, 45, polar(1.9, 4.3, base if n == CART else None, 1.9 if n == CART else math.pi, math.pi), 0.15): return None
    return placed


def find_camp(w, site, done):
    sid, area, (tx, ty), rad, in_park, fire, *_ = site; rng = random.Random("v9-" + sid); best = None; hits = 0; why = Counter()
    for k in range(9000):
        r = rad * math.sqrt(rng.random()); a = rng.uniform(0, TAU); cx, cy = round(tx + r * math.cos(a), 3), round(ty + r * math.sin(a), 3)
        if math.hypot(cx, cy) < STATION_KEEPOUT or any(math.hypot(cx - q[0], cy - q[1]) < CAMP_SPACING for q in done): why["spacing"] += 1; continue
        rc = w.roads.clearance(cx, cy); inside = point_in_poly_xy(cx, cy, w.park)
        if inside != in_park or not (4.6 if in_park else 4.2) < rc < 13.9: why["street distance"] += 1; continue      # behind the sidewalk, still visible from the cab
        home = w.bdist(cx, cy, True)
        if w.bdist(cx, cy) < 2.6 or home < 7.0: why["too close to homes / walls"] += 1; continue                     # never in somebody's front yard
        tree = w.trunk(cx, cy)
        if w.why_bad(FIRE, cx, cy, 0.0): why["centre"] += 1; continue
        # Lower is better: near the intended corner, 5-9 m off the curb, tucked under a tree, away from houses
        score = r * 0.035 + abs(rc - 7.0) * 0.30 + (abs(tree - 4.5) * 0.25 if in_park else min(tree, 9) * 0.06) - min(home, 14) * 0.22
        if best and score >= best[0]: continue
        for _ in range(5):
            L = layout(w, rng, cx, cy, site)
            if L: best = (score, cx, cy, L); hits += 1; break
        else: why["layout"] += 1
        if hits >= 12: break
    if not best: raise RuntimeError(f"{sid}: no clean site found, rejections {dict(why)}")
    return best


def place(w):
    camps, done = [], []
    for i, site in enumerate(SITES):
        t = time.time(); _, cx, cy, L = find_camp(w, site, done); done.append((cx, cy)); props = {}
        for n, x, y, yaw in L: props.setdefault(n, []).append([x, round(w.ground_under(n, x, y, yaw), 3), round(-y, 3), yaw, 1.0])
        s0, s1 = w.streets(cx, cy); fire = props[FIRE][0][:3] if site[5] else None
        camps.append({"id": site[0], "name": f"{s0.replace('Southeast', 'SE')} near {s1.replace('Southeast', 'SE')}", "area": site[1], "x": cx, "y": round(w.surf.top(cx, cy)[0], 3), "z": round(-cy, 3),
                      "has_fire": site[5], "fire": fire, "props": {n: props[n] for n in NAMES if n in props}})
        print(f"  {i + 1:2d}. {site[0]:26s} ({cx:7.1f}, {cy:7.1f}) {'FIRE' if fire else '    '} {len(L):2d} props  curb {w.roads.clearance(cx, cy):4.1f} m, home {w.bdist(cx, cy, True):4.1f} m  {camps[-1]['name']}  [{time.time() - t:.1f}s]", flush=True)
    return camps


# =============================================================================
# 6. VALIDATION (re-reads the written file; independent of the search above)
# =============================================================================

def validate(w):
    camps = json.loads(OUT_JSON.read_text())["camps"]; bad = []; recs = []; lo = {"road": 99.0, "footway": 99.0, "building": 99.0, "fire-tent": 99.0, "fire-wall": 99.0}; sink = 0.0
    for c in camps:
        q = {n: len(c["props"].get(n, ())) for n in NAMES}; shel = sum(q[s] for s in SHELTERS)
        if not (1 <= shel <= 2 and 1 <= q[CART] <= 2 and 1 <= q[TRASH] <= 2 and 1 <= q[PERSON] <= 2 and q[FIRE] == int(c["has_fire"]) and (c["fire"] is not None) == c["has_fire"]): bad.append((c["id"], "composition", q))
        for n, rows in c["props"].items():
            for gx, gy, gz, yaw, sc in rows:
                x, y = gx, -gz; recs.append((c, n, x, y, yaw)); P = samples(x, y, yaw, FOOT[n]); tops = [w.surf.top(*p) for p in P]; zs = [t[0] for t in tops]
                for k, v, lim in (("road", min(w.roads.clearance(*p) for p in P), ROAD_CLEAR), ("footway", min(w.walks.clearance(*p) for p in P), WALK_CLEAR), ("building", min(w.bdist(*p) for p in P), WALL_CLEAR)):
                    lo[k] = min(lo[k], v)
                    if v < lim: bad.append((c["id"], n, k, round(v, 3)))
                wrong = {t[1] for t in tops} - {"ground"}
                if wrong: bad.append((c["id"], n, "stands on", wrong))
                if math.hypot(x, y) < STATION_KEEPOUT - 10: bad.append((c["id"], n, "Station 9"))
                if gy > min(zs) + 0.002 or max(zs) - gy > MAX_SPREAD + 0.002: bad.append((c["id"], n, "height", gy - min(zs), max(zs) - gy))
                sink = max(sink, max(zs) - gy)
                if n == FIRE: lo["fire-wall"] = min(lo["fire-wall"], w.bdist(x, y) - 0.375); lo["fire-tent"] = min([lo["fire-tent"]] + [rect_point_dist(r[0], -r[2], r[3], FOOT[s], x, y) - 0.375 for s in SHELTERS for r in c["props"].get(s, ())])
    for i, a in enumerate(recs):
        for b in recs[i + 1:]:
            if a[0] is b[0] and rects_overlap(corners(*a[2:], FOOT[a[1]]), corners(*b[2:], FOOT[b[1]])): bad.append((a[0]["id"], "overlap", a[1], b[1]))
    if len(camps) != 14 or sum(c["has_fire"] for c in camps) != 8: bad.append(("totals", len(camps)))
    if lo["fire-tent"] < FIRE_TENT - 0.005 or lo["fire-wall"] < FIRE_WALL - 0.005: bad.append(("fire spacing", lo))
    print(f"  validated {len(recs)} props in {len(camps)} camps. Minimum clearances: " + ", ".join(f"{k} {v:.2f} m" for k, v in lo.items()) + f"; max uphill sink {sink:.3f} m; violations: {len(bad)}")
    if bad: raise RuntimeError(f"placement violations: {bad[:12]}")


def main():
    t0 = time.time(); place_only = "--place-only" in sys.argv; bpy.ops.wm.read_factory_settings(use_empty=True); rows = []
    if not place_only:
        print("\n=== V9-CAMPS 1. Building 7 encampment props ===", flush=True)
        for n, make in MAKERS.items(): fp = OUT_ASSETS / f"{n}.glb"; tris, dims, z = make().finish(fp); rows.append((n, tris, dims, z, fp.stat().st_size))
        for n, _, d, *_ in rows: assert max(d[0] / 2 - FOOT[n][0], d[1] / 2 - FOOT[n][1]) < 0.005, f"{n}: FOOT is smaller than the model {d}"
    print("\n=== V9-CAMPS 2. Placing 14 camps ===", flush=True); w = World(); camps = place(w); tot = Counter({n: sum(len(c["props"].get(n, ())) for c in camps) for n in NAMES})
    meta = {"generator": "scripts/build_v9_portland_camps.py", "row": "gx, gy, gz, yaw_rad (about Godot +Y), scale", "facing": "props face local -Z in Godot", "camps": len(camps), "active_fires": sum(c["has_fire"] for c in camps), "counts": dict(tot)}
    OUT_JSON.write_text(json.dumps({"meta": meta, "camps": camps}, indent=1)); validate(w)
    for n, t, d, z, sz in rows: print(f"  {n:22s} {t:5d} tris  {d[0]:.2f} x {d[1]:.2f} x {d[2]:.2f} m  min_z {z:.3f}  {sz / 1024:7.0f} kB  placed {tot[n]}")
    print(f"  {OUT_JSON.name}: {len(camps)} camps, {meta['active_fires']} active fires, {sum(tot.values())} props\n=== V9-CAMPS COMPLETE in {time.time() - t0:.1f}s ===", flush=True)


if __name__ == "__main__":
    try:
        main()
    except BaseException:
        traceback.print_exc(); sys.stdout.flush(); sys.exit(1)
