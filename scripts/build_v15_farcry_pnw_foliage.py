#!/usr/bin/env python3
"""
V15-C4: FAR-CRY PACIFIC NORTHWEST BOTANICAL FOLIAGE KIT GENERATOR (Blender 5.3.1 + NumPy)

Builds a lush, multi-layered, high-volume Pacific Northwest foliage kit (<= 18,000 tris total)
with crisp 1024x1024 alpha-cutout + tangent-space normal + ORM PBR textures (saved to PNG in
/tmp/v15c4_*, reloaded, packed via img.pack(), verified max RGB >= 200, then cleaned up!).

Exports `godot_sim/assets_v4/v15_pnw_foliage_kit.glb` containing 8 grounded (min_y == 0.000)
root mesh archetypes:
  1. PNW_DouglasFir_Hero          (16.0 m — furrowed mossy trunk, flared buttresses, 8-9 drooping bough whorls)
  2. PNW_WesternRedCedar          (14.0 m — reddish-brown fibrous mossy bark, graceful draping cedar sprays)
  3. PNW_BigleafMaple             (11.0 m — gnarled mossy spreading limbs, dappled 5-lobed maple leaf crowns)
  4. PNW_CherryBlossom_Tuned      ( 7.5 m — delicate layered blush-pink sakura clusters, albedo <= (0.86, 0.64, 0.72))
  5. PNW_SwordFern_Cluster        ( 0.85 m — 14 arching curved feathery pinna fronds from a mossy crown)
  6. PNW_Salal_Rhododendron_Bush  ( 1.30 m — broad glossy PNW salal/rhodie foliage + magenta/coral flower trusses)
  7. PNW_Hydrangea_Hedge          ( 1.00 m — dense Portland boxwood/hydrangea border + soft lavender-blue mopheads)
  8. PNW_WildGrass_Clump          ( 0.48 m — curved multi-blade Oregon meadow grass & wild clover tuft clump)

Mesh attributes for Godot 4.8 `foliage_wind_sss.gdshader`:
  - COLOR_0 (`Color`)  : RGB = neutral baked canopy AO (0.45..1.0), A = SSS transmittance mask
  - TEXCOORD_0 (`UVMap`)  : PBR texture coordinates
  - TEXCOORD_1 (`UVMap2`) : X = wind flutter tip weight (0.0 anchored -> 1.0 outer tips), Y = cluster hue seed
  - Custom outward-blended split normals for volumetric Far-Cry canopy shading without flat card facets.

Run:
    /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 \
        --python scripts/build_v15_farcry_pnw_foliage.py
"""

import json
import math
import os
import random
import shutil
import struct
import sys
import time
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parent.parent
OUT_GLB = ROOT / "godot_sim" / "assets_v4" / "v15_pnw_foliage_kit.glb"
TMP_DIR = Path("/tmp/v15c4_foliage")
PREVIEW_DIR = Path("/tmp/v15c4_previews")
TEX_SIZE = 1024
TRI_BUDGET = 18000
RENDER_PREVIEWS = os.environ.get("V15C4_RENDER_PREVIEW", "0") == "1"


# =============================================================================
# 1. PROCEDURAL NOISE, PNG I/O, NORMAL/ORM BUILDERS & 24-PASS ALPHA BLEED
# =============================================================================

def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def save_png(arr: np.ndarray, path: Path, has_alpha: bool = True):
    """Save (H, W, 3|4) float32 [0..1] (row 0 = top) as exact PNG via Blender."""
    h, w, c = arr.shape
    if c == 3:
        rgba = np.ones((h, w, 4), dtype=np.float32)
        rgba[..., :3] = arr
    else:
        rgba = arr
    flipped = np.flipud(np.clip(rgba, 0.0, 1.0)).astype(np.float32)
    img = bpy.data.images.new(path.stem, width=w, height=h, alpha=has_alpha, is_data=True)
    img.pixels.foreach_set(flipped.ravel())
    img.filepath_raw = str(path)
    img.file_format = "PNG"
    img.save()
    bpy.data.images.remove(img)


def load_packed_image(path: Path, is_data: bool = False):
    """CRITICAL RULE: Always load from saved PNG on disk, then pack via img.pack()!"""
    img = bpy.data.images.load(str(path), check_existing=True)
    if is_data:
        img.colorspace_settings.name = "Non-Color"
    else:
        img.colorspace_settings.name = "sRGB"
    if not img.packed_file:
        img.pack()
    return img


def ensure_min_peak_and_tint(rgb: np.ndarray, alpha: np.ndarray | None = None,
                             min_peak: float = 0.82, max_cap: tuple | None = None):
    """
    Guarantee embedded PNG reaches max RGB >= 200 (0.784 -> target >= 0.82 = 209) without
    distorting dark PNW foliage/bark on screen: if peak < min_peak, scale RGB up into the PNG
    and return the exact linear inverse tint factor (for glTF baseColorFactor)!
    If max_cap is supplied (e.g. cherry blossoms <= (0.86, 0.64, 0.72)), clamp strictly after.
    """
    out = np.clip(rgb.astype(np.float32), 0.0, 1.0)
    if alpha is not None and (alpha > 0.25).any():
        peak = float(out[alpha > 0.25].max())
    else:
        peak = float(out.max())
    tint = 1.0
    if peak < min_peak and peak > 1e-4:
        # Work in linear space so sRGB gamma stays physically identical when multiplied by tint!
        lin = np.where(out <= 0.04045, out / 12.92, ((out + 0.055) / 1.055) ** 2.4)
        target_lin = ((min_peak + 0.055) / 1.055) ** 2.4
        cur_lin = max(float(lin.max()), 1e-6)
        gain = target_lin / cur_lin
        lin = np.clip(lin * gain, 0.0, 1.0)
        out = np.where(lin <= 0.0031308, lin * 12.92, 1.055 * np.maximum(lin, 1e-9) ** (1.0 / 2.4) - 0.055)
        tint = 1.0 / gain
    if max_cap is not None:
        cap = np.asarray(max_cap, dtype=np.float32)
        out = np.minimum(out, cap[None, None, :])
    return np.clip(out, 0.0, 1.0), float(tint)


def tile_noise(size: int, fx: int, fy: int, rng: np.random.Generator) -> np.ndarray:
    grid = rng.random((fy, fx), dtype=np.float32)
    ys = np.linspace(0.0, fy, size, endpoint=False, dtype=np.float32)
    xs = np.linspace(0.0, fx, size, endpoint=False, dtype=np.float32)
    y0 = np.floor(ys).astype(np.int32) % fy
    x0 = np.floor(xs).astype(np.int32) % fx
    y1 = (y0 + 1) % fy
    x1 = (x0 + 1) % fx
    fy_f = ys - np.floor(ys)
    fx_f = xs - np.floor(xs)
    sy = fy_f * fy_f * (3.0 - 2.0 * fy_f)
    sx = fx_f * fx_f * (3.0 - 2.0 * fx_f)
    c00 = grid[y0[:, None], x0[None, :]]
    c10 = grid[y0[:, None], x1[None, :]]
    c01 = grid[y1[:, None], x0[None, :]]
    c11 = grid[y1[:, None], x1[None, :]]
    top = c00 * (1.0 - sx[None, :]) + c10 * sx[None, :]
    bot = c01 * (1.0 - sx[None, :]) + c11 * sx[None, :]
    return top * (1.0 - sy[:, None]) + bot * sy[:, None]


def tile_fbm(size: int, base_fx: int, base_fy: int, octaves: int,
             rng: np.random.Generator, persistence: float = 0.52) -> np.ndarray:
    acc = np.zeros((size, size), dtype=np.float32)
    amp = 1.0
    norm = 0.0
    fx, fy = base_fx, base_fy
    for _ in range(octaves):
        acc += amp * tile_noise(size, min(fx, size // 2), min(fy, size // 2), rng)
        norm += amp
        amp *= persistence
        fx *= 2
        fy *= 2
    return acc / max(norm, 1e-6)


def height_to_normal(height: np.ndarray, strength: float = 3.2, wrap: bool = False) -> np.ndarray:
    """OpenGL tangent-space Normal Map (R=+X, G=+Y up, B=+Z out)."""
    hp = np.pad(height, 1, mode="wrap" if wrap else "edge")
    dx = ((hp[0:-2, 2:] + 2.0 * hp[1:-1, 2:] + hp[2:, 2:]) -
          (hp[0:-2, 0:-2] + 2.0 * hp[1:-1, 0:-2] + hp[2:, 0:-2])) * (0.125 * strength)
    dy = ((hp[2:, 0:-2] + 2.0 * hp[2:, 1:-1] + hp[2:, 2:]) -
          (hp[0:-2, 0:-2] + 2.0 * hp[0:-2, 1:-1] + hp[0:-2, 2:])) * (0.125 * strength)
    nx = -dx
    ny = dy
    nz = np.ones_like(nx)
    inv = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz + 1e-8)
    nor = np.empty((height.shape[0], height.shape[1], 3), dtype=np.float32)
    nor[..., 0] = np.clip(nx * inv * 0.5 + 0.5, 0.0, 1.0)
    nor[..., 1] = np.clip(ny * inv * 0.5 + 0.5, 0.0, 1.0)
    nor[..., 2] = np.clip(nz * inv * 0.5 + 0.5, 0.0, 1.0)
    return nor


def dilate_alpha_bleed(rgb: np.ndarray, alpha: np.ndarray, normal: np.ndarray,
                       orm: np.ndarray, iters: int = 28):
    """28-pass morphological RGB/Normal/ORM bleed into transparent pixels to prevent mip halos."""
    valid = alpha > 0.30
    out_rgb = rgb.copy()
    out_nor = normal.copy()
    out_orm = orm.copy()
    out_nor[~valid] = (0.5, 0.5, 1.0)
    out_orm[~valid] = (0.85, 0.72, 0.0)
    shifts = ((-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (-1, 1), (1, -1), (1, 1))
    weights = (1.0, 1.0, 1.0, 1.0, 0.7, 0.7, 0.7, 0.7)
    filled = valid.copy()
    h, w = alpha.shape
    for _ in range(iters):
        if filled.all():
            break
        need = ~filled
        acc_rgb = np.zeros_like(out_rgb)
        acc_nor = np.zeros_like(out_nor)
        acc_orm = np.zeros_like(out_orm)
        acc_w = np.zeros((h, w), dtype=np.float32)
        for (dy, dx), wt in zip(shifts, weights):
            sf = np.roll(np.roll(filled, dy, axis=0), dx, axis=1)
            if dy > 0:
                sf[:dy, :] = False
            elif dy < 0:
                sf[dy:, :] = False
            if dx > 0:
                sf[:, :dx] = False
            elif dx < 0:
                sf[:, dx:] = False
            m = sf & need
            if not m.any():
                continue
            mw = m.astype(np.float32) * wt
            acc_w += mw
            acc_rgb += np.roll(np.roll(out_rgb, dy, axis=0), dx, axis=1) * mw[..., None]
            acc_nor += np.roll(np.roll(out_nor, dy, axis=0), dx, axis=1) * mw[..., None]
            acc_orm += np.roll(np.roll(out_orm, dy, axis=0), dx, axis=1) * mw[..., None]
        upd = acc_w > 0.0
        if not upd.any():
            break
        inv = 1.0 / np.where(upd, acc_w, 1.0)
        out_rgb[upd] = acc_rgb[upd] * inv[upd, None]
        out_nor[upd] = acc_nor[upd] * inv[upd, None]
        out_orm[upd] = acc_orm[upd] * inv[upd, None]
        filled |= upd
    if not filled.all() and valid.any():
        out_rgb[~filled] = rgb[valid].mean(axis=0)
        out_nor[~filled] = (0.5, 0.5, 1.0)
        out_orm[~filled] = (0.85, 0.72, 0.0)
    return out_rgb, out_nor, out_orm


def lerp3(a, b, t):
    return np.asarray(a, np.float32) * (1.0 - t[..., None]) + np.asarray(b, np.float32) * t[..., None]


# =============================================================================
# 2. 1024x1024 BOTANICAL PAINTER ENGINE (SPRIGS, LOBED LEAVES, PETALS, FERNS)
# =============================================================================

class FoliageCanvas:
    def __init__(self, size: int = TEX_SIZE):
        self.size = size
        self.rgb = np.zeros((size, size, 3), dtype=np.float32)
        self.alpha = np.zeros((size, size), dtype=np.float32)
        self.height = np.zeros((size, size), dtype=np.float32)
        self.rough = np.full((size, size), 0.74, dtype=np.float32)
        self.ao = np.ones((size, size), dtype=np.float32)

    def _blend(self, y0, y1, x0, x1, a_mask, col, h_val, r_val, ao_val=1.0, shadow=True, sh_dark=0.76):
        if x1 <= x0 or y1 <= y0:
            return
        if shadow:
            sy0 = min(self.size - 1, y0 + 4)
            sy1 = min(self.size - 1, y1 + 4)
            sx0 = min(self.size - 1, x0 + 3)
            sx1 = min(self.size - 1, x1 + 3)
            sh_h = sy1 - sy0 + 1
            sh_w = sx1 - sx0 + 1
            if sh_h > 0 and sh_w > 0:
                sa = a_mask[:sh_h, :sh_w] * self.alpha[sy0:sy1 + 1, sx0:sx1 + 1]
                dark = 1.0 - sa * (1.0 - sh_dark)
                self.rgb[sy0:sy1 + 1, sx0:sx1 + 1] *= dark[..., None]
                self.ao[sy0:sy1 + 1, sx0:sx1 + 1] *= (1.0 - sa * 0.22)
        pr = self.rgb[y0:y1 + 1, x0:x1 + 1]
        pa = self.alpha[y0:y1 + 1, x0:x1 + 1]
        ph = self.height[y0:y1 + 1, x0:x1 + 1]
        pg = self.rough[y0:y1 + 1, x0:x1 + 1]
        po = self.ao[y0:y1 + 1, x0:x1 + 1]
        a3 = a_mask[..., None]
        pr[:] = pr * (1.0 - a3) + col * a3
        pa[:] = np.clip(pa + a_mask * (1.0 - pa), 0.0, 1.0)
        hm = np.clip(a_mask * 1.4, 0.0, 1.0)
        ph[:] = ph * (1.0 - hm) + h_val * hm
        pg[:] = pg * (1.0 - hm) + r_val * hm
        po[:] = po * (1.0 - hm) + ao_val * hm

    def stroke(self, x0, y0, x1, y1, w0, w1, col0, col1, h_base=0.45, rough=0.84,
               curve=0.0, shadow=False, sharpness=1.35):
        """Draw a tapered curved woody twig, conifer needle, fern rachis, or grass blade."""
        mx = 0.5 * (x0 + x1) - (y1 - y0) * curve
        my = 0.5 * (y0 + y1) + (x1 - x0) * curve
        segs = 5 if abs(curve) > 0.01 else 1
        pts = []
        for i in range(segs + 1):
            t = i / float(segs)
            it = 1.0 - t
            px = it * it * x0 + 2 * it * t * mx + t * t * x1
            py = it * it * y0 + 2 * it * t * my + t * t * y1
            pts.append((px, py, t))
        c0 = np.asarray(col0, np.float32)
        c1 = np.asarray(col1, np.float32)
        for i in range(segs):
            ax, ay, ta = pts[i]
            bx, by, tb = pts[i + 1]
            wa = w0 + (w1 - w0) * ta
            wb = w0 + (w1 - w0) * tb
            pad = max(wa, wb) + 2.5
            minx = max(0, int(min(ax, bx) - pad))
            maxx = min(self.size - 1, int(max(ax, bx) + pad))
            miny = max(0, int(min(ay, by) - pad))
            maxy = min(self.size - 1, int(max(ay, by) + pad))
            if maxx <= minx or maxy <= miny:
                continue
            yy, xx = np.mgrid[miny:maxy + 1, minx:maxx + 1].astype(np.float32)
            dx, dy = bx - ax, by - ay
            l2 = max(dx * dx + dy * dy, 1e-5)
            lt = np.clip(((xx - ax) * dx + (yy - ay) * dy) / l2, 0.0, 1.0)
            dist = np.hypot(xx - (ax + dx * lt), yy - (ay + dy * lt))
            rad = np.maximum(wa + (wb - wa) * lt, 0.65)
            a_mask = np.clip((rad - dist) * sharpness + 0.5, 0.0, 1.0)
            if not (a_mask > 0.01).any():
                continue
            t_glob = ta + (tb - ta) * lt
            cyl = np.sqrt(np.clip(1.0 - (dist / rad) ** 2, 0.0, 1.0))
            col = (c0 * (1.0 - t_glob[..., None]) + c1 * t_glob[..., None]) * (0.82 + 0.24 * cyl[..., None])
            h_val = h_base + 0.22 * cyl
            self._blend(miny, maxy, minx, maxx, a_mask, col, h_val, rough, 0.85 + 0.15 * cyl, shadow=shadow)

    def draw_oval_leaf(self, cx, cy, length, width, angle, col_base, col_tip, col_vein,
                       h_base=0.58, rough=0.66, serrate=0.0, thumb=0.0, shadow=True):
        """Draw an articulated botanical leaf / fern pinna / rhododendron or boxwood leaf."""
        rad = max(length, width) * 1.18 + 6.0
        minx = max(0, int(cx - rad))
        maxx = min(self.size - 1, int(cx + rad))
        miny = max(0, int(cy - rad))
        maxy = min(self.size - 1, int(cy + rad))
        if maxx <= minx or maxy <= miny:
            return
        yy, xx = np.mgrid[miny:maxy + 1, minx:maxx + 1].astype(np.float32)
        dx, dy = xx - cx, yy - cy
        ca, sa = math.cos(angle), math.sin(angle)
        u = (dx * ca + dy * sa) / max(length, 1.0)   # 0 base -> 1 tip
        v = (-dx * sa + dy * ca) / max(width, 1.0)   # -1..1 across
        # Natural teardrop/lance profile with optional sword-fern basal thumb!
        t = np.clip(u, 0.0, 1.0)
        prof = np.sin(np.pi * np.power(t, 0.72)) * (1.0 - 0.18 * t)
        if serrate > 0.0:
            prof = prof * (1.0 + serrate * np.sin(t * 28.0) * (1.0 - t * 0.4))
        if thumb > 0.0:
            # Sword-fern characteristic basal auricle/hilt lobe on the upper side (v > 0, t ~ 0.14)
            aur = thumb * np.exp(-((t - 0.14) / 0.085) ** 2) * (v > 0).astype(np.float32)
            prof = prof + aur
        valid_u = (u >= -0.02) & (u <= 1.03)
        dist = (np.abs(v) - prof) * width
        a_mask = np.where(valid_u, np.clip(0.6 - dist * 0.9, 0.0, 1.0), 0.0)
        if not (a_mask > 0.01).any():
            return
        midrib = np.exp(-((v * width) / max(width * 0.075, 1.1)) ** 2) * (1.0 - 0.6 * t)
        lat_v = np.exp(-((np.sin((t * 9.5 - np.abs(v) * 1.4) * np.pi)) ** 2) * 14.0) * 0.45 * (1.0 - np.abs(v))
        vein = np.clip(midrib + lat_v * 0.45, 0.0, 1.0)
        c0 = np.asarray(col_base, np.float32)
        c1 = np.asarray(col_tip, np.float32)
        cv = np.asarray(col_vein, np.float32)
        cup = np.clip(1.0 - (v / np.maximum(prof, 0.12)) ** 2, 0.0, 1.0)
        col = c0 * (1.0 - t[..., None]) + c1 * t[..., None]
        col = col * (0.86 + 0.18 * cup[..., None]) * (1.0 - vein[..., None] * 0.35) + cv * (vein[..., None] * 0.35)
        h_val = h_base + 0.16 * cup + 0.08 * midrib
        r_val = np.clip(rough - 0.08 * cup + 0.06 * midrib, 0.42, 0.95)
        self._blend(miny, maxy, minx, maxx, a_mask, col, h_val, r_val, 0.84 + 0.16 * cup, shadow=shadow)

    def draw_maple_leaf(self, cx, cy, radius, angle, col_base, col_tip, col_vein, h_base=0.60, rough=0.72):
        """Authentic 5-lobed serrated Oregon Bigleaf Maple (Acer macrophyllum) leaf!"""
        pad = radius * 1.25 + 6.0
        minx = max(0, int(cx - pad))
        maxx = min(self.size - 1, int(cx + pad))
        miny = max(0, int(cy - pad))
        maxy = min(self.size - 1, int(cy + pad))
        if maxx <= minx or maxy <= miny:
            return
        yy, xx = np.mgrid[miny:maxy + 1, minx:maxx + 1].astype(np.float32)
        dx, dy = xx - cx, yy - cy
        ca, sa = math.cos(angle), math.sin(angle)
        lx = (dx * ca + dy * sa) / max(radius, 1.0)
        ly = (-dx * sa + dy * ca) / max(radius, 1.0)
        r = np.hypot(lx, ly)
        th = np.arctan2(ly, lx)  # 0 = main central lobe tip

        # 5 bold palmate maple lobes at 0, ±58°, ±116° — lush authentic Acer macrophyllum silhouette!
        lobe_angles = (0.0, 1.00, -1.00, 1.98, -1.98)
        lobe_lens = (1.02, 0.90, 0.90, 0.56, 0.56)
        lobe_widths = (0.44, 0.40, 0.40, 0.36, 0.36)
        rmax = np.full_like(r, 0.32)
        vein = np.zeros_like(r)
        for la, ll, lw in zip(lobe_angles, lobe_lens, lobe_widths):
            dth = np.arctan2(np.sin(th - la), np.cos(th - la))
            w_l = np.exp(-((dth / lw) ** 2) * 1.15)
            teeth = 1.0 + 0.08 * np.cos(dth * 14.0) * np.exp(-((dth / (lw * 0.9)) ** 2))
            rmax = np.maximum(rmax, ll * w_l * teeth)
            v_ray = np.exp(-((dth * np.maximum(r, 0.08)) / 0.032) ** 2) * (r < ll * 0.92)
            vein = np.maximum(vein, v_ray)
        # Cut basal notch at petiole (th ~ ±pi)
        notch = np.exp(-((np.abs(th) - math.pi) / 0.44) ** 2)
        rmax = rmax * (1.0 - 0.68 * notch)

        dist = (r - rmax) * radius
        a_mask = np.clip(0.65 - dist * 0.85, 0.0, 1.0)
        if not (a_mask > 0.01).any():
            return
        t = np.clip(r / np.maximum(rmax, 0.15), 0.0, 1.0)
        c0 = np.asarray(col_base, np.float32)
        c1 = np.asarray(col_tip, np.float32)
        cv = np.asarray(col_vein, np.float32)
        col = c0 * (1.0 - t[..., None]) + c1 * t[..., None]
        col = col * (1.0 - vein[..., None] * 0.42) + cv * (vein[..., None] * 0.42)
        h_val = h_base + 0.14 * (1.0 - t) + 0.09 * vein
        self._blend(miny, maxy, minx, maxx, a_mask, col, h_val, rough, 0.82 + 0.18 * t, shadow=True)

    def draw_blossom_floret(self, cx, cy, radius, angle, n_petals, col_outer, col_inner,
                            col_center, h_base=0.68, rough=0.86, notch_depth=0.22):
        """Draw a crisp 5-petal sakura cherry blossom, rhododendron bell floret, or 4-petal hydrangea sepal!"""
        pad = radius * 1.18 + 4.0
        minx = max(0, int(cx - pad))
        maxx = min(self.size - 1, int(cx + pad))
        miny = max(0, int(cy - pad))
        maxy = min(self.size - 1, int(cy + pad))
        if maxx <= minx or maxy <= miny:
            return
        yy, xx = np.mgrid[miny:maxy + 1, minx:maxx + 1].astype(np.float32)
        dx, dy = xx - cx, yy - cy
        r = np.hypot(dx, dy) / max(radius, 1.0)
        th = np.arctan2(dy, dx) - angle

        # Multi-petal silhouette with authentic sakura tip notch!
        pet = np.abs(np.cos(th * (n_petals * 0.5)))
        tip_notch = 1.0 - notch_depth * np.exp(-((np.sin(th * (n_petals * 0.5))) ** 2) * 32.0)
        rmax = (0.28 + 0.72 * np.power(pet, 0.52)) * tip_notch
        dist = (r - rmax) * radius
        a_mask = np.clip(0.65 - dist * 1.05, 0.0, 1.0)
        if not (a_mask > 0.01).any():
            return
        t = np.clip(r / np.maximum(rmax, 0.12), 0.0, 1.0)
        c_out = np.asarray(col_outer, np.float32)
        c_in = np.asarray(col_inner, np.float32)
        c_ctr = np.asarray(col_center, np.float32)
        # Soft rose gradient from throat -> mid petal -> delicate blush outer edge
        col = c_in * (1.0 - t[..., None]) + c_out * t[..., None]
        ctr_m = np.exp(-((r / 0.24) ** 2))
        col = col * (1.0 - ctr_m[..., None]) + c_ctr * ctr_m[..., None]
        # Subtle petal crease shading
        crease = 0.90 + 0.12 * pet
        col = col * crease[..., None]
        h_val = h_base + 0.12 * np.sin(t * math.pi) - 0.06 * ctr_m
        self._blend(miny, maxy, minx, maxx, a_mask, col, h_val, rough, 0.85 + 0.15 * t, shadow=True, sh_dark=0.82)

    def finalize(self, stem: str, out_dir: Path, normal_strength: float = 3.2,
                 min_peak: float = 0.82, max_cap: tuple | None = None):
        """Bake Normal + ORM, apply 28-pass alpha bleed, enforce max RGB >= 200 & optional cap, save PNGs."""
        nor = height_to_normal(self.height, strength=normal_strength, wrap=False)
        orm = np.stack([
            np.clip(self.ao, 0.35, 1.0),
            np.clip(self.rough, 0.45, 0.96),
            np.zeros_like(self.rough),
        ], axis=-1)
        rgb_d, nor_d, orm_d = dilate_alpha_bleed(self.rgb, self.alpha, nor, orm, iters=28)
        rgb_cal, tint = ensure_min_peak_and_tint(rgb_d, self.alpha, min_peak=min_peak, max_cap=max_cap)
        rgba = np.concatenate([rgb_cal, np.clip(self.alpha[..., None], 0.0, 1.0)], axis=-1)

        p_alb = out_dir / f"v15c4_{stem}_albedo.png"
        p_nor = out_dir / f"v15c4_{stem}_normal.png"
        p_orm = out_dir / f"v15c4_{stem}_orm.png"
        save_png(rgba, p_alb, has_alpha=True)
        save_png(nor_d, p_nor, has_alpha=False)
        save_png(orm_d, p_orm, has_alpha=False)
        return p_alb, p_nor, p_orm, tint


# =============================================================================
# 3. GENERATE ALL PROCEDURAL 1024x1024 PBR BARK & FOLIAGE TEXTURE SETS
# =============================================================================

def make_bark_set(stem: str, out_dir: Path, seed: int, col_ridge, col_furrow, col_moss,
                  fx: int, fy: int, moss_amt: float = 0.38, lenticels: bool = False):
    rng = np.random.default_rng(seed)
    coarse = tile_fbm(TEX_SIZE, fx, fy, 5, rng, 0.54)
    fine = tile_fbm(TEX_SIZE, fx * 4, fy * 4, 4, rng, 0.55)
    moss_n = tile_fbm(TEX_SIZE, 10, 10, 4, rng, 0.55)
    # Deep vertical furrows (for fir/cedar/maple) or smooth horizontal lenticel bands (cherry)
    if lenticels:
        band = tile_noise(TEX_SIZE, 6, 84, rng)
        lent = np.clip((band - 0.72) * 5.0, 0.0, 1.0) * np.clip(fine * 1.4, 0.0, 1.0)
        h = coarse * 0.35 + fine * 0.25 + lent * 0.40
        alb = lerp3(col_furrow, col_ridge, np.clip(coarse * 1.15 + fine * 0.2, 0.0, 1.0))
        alb = lerp3(alb, (0.78, 0.62, 0.50), lent * 0.72)
        rough = np.clip(0.68 + 0.22 * (1.0 - coarse) + 0.12 * lent, 0.55, 0.94)
    else:
        ridge = np.power(np.clip(coarse * 1.35 - 0.18, 0.0, 1.0), 0.75)
        h = ridge * 0.72 + fine * 0.28
        alb = lerp3(col_furrow, col_ridge, np.clip(ridge * 0.85 + fine * 0.25, 0.0, 1.0))
        # Pacific Northwest mossy crevices & pale-sage lichen flecks
        moss_m = np.clip((moss_n - (0.68 - moss_amt * 0.5)) * 4.5, 0.0, 1.0) * np.clip(1.15 - ridge * 0.7, 0.15, 1.0)
        alb = lerp3(alb, col_moss, moss_m * 0.82)
        lichen = np.clip((moss_n * fine - 0.46) * 14.0, 0.0, 1.0)
        alb = lerp3(alb, (0.62, 0.68, 0.54), lichen * 0.45)
        rough = np.clip(0.84 + 0.12 * (1.0 - ridge) + 0.06 * moss_m, 0.76, 0.96)

    ao = np.clip(0.55 + 0.45 * h, 0.45, 1.0)
    alb_cal, tint = ensure_min_peak_and_tint(alb, None, min_peak=0.83)
    nor = height_to_normal(h, strength=4.6 if not lenticels else 2.4, wrap=True)
    orm = np.stack([ao, rough, np.zeros_like(rough)], axis=-1)

    p_alb = out_dir / f"v15c4_{stem}_albedo.png"
    p_nor = out_dir / f"v15c4_{stem}_normal.png"
    p_orm = out_dir / f"v15c4_{stem}_orm.png"
    save_png(alb_cal, p_alb, has_alpha=False)
    save_png(nor, p_nor, has_alpha=False)
    save_png(orm, p_orm, has_alpha=False)
    return p_alb, p_nor, p_orm, tint


def generate_douglas_fir_foliage(out_dir: Path):
    """Layered feather-like Douglas Fir bough spray with deep emerald needles & fresh spring tips."""
    c = FoliageCanvas(TEX_SIZE)
    rng = random.Random(1501)
    S = TEX_SIZE
    # Central main bough woody stem running bottom (v=0 -> y=S-1) to top (v=1 -> y=0)
    c.stroke(S * 0.50, S * 0.98, S * 0.50, S * 0.09, 10.5, 2.2,
             (0.24, 0.16, 0.10), (0.34, 0.24, 0.14), h_base=0.40, rough=0.88, curve=0.012)

    # 15 pairs of lush overlapping sub-shoots fanning outward like dense old-growth Pseudotsuga menziesii boughs
    shoots = []
    for i in range(15):
        t = i / 14.0
        sy = S * (0.94 - t * 0.82)
        sx = S * 0.50 + math.sin(t * 2.4) * 8.0
        span = S * (0.43 * math.sin(math.pi * (0.14 + 0.80 * t)) + 0.08)
        for side in (-1.0, 1.0):
            ang = (-math.pi * 0.5) + side * (0.62 + 0.34 * (1.0 - t) + rng.uniform(-0.08, 0.08))
            ex = sx + math.cos(ang) * span
            ey = sy + math.sin(ang) * span
            c.stroke(sx, sy, ex, ey, 5.2 * (1.0 - 0.50 * t), 1.6,
                     (0.26, 0.18, 0.10), (0.34, 0.25, 0.14), h_base=0.44, curve=side * 0.04)
            shoots.append((sx, sy, ex, ey, t, side))
            if 0.08 < t < 0.84:
                for sub_f in (0.32, 0.60, 0.82):
                    bx = sx + (ex - sx) * sub_f
                    by = sy + (ey - sy) * sub_f
                    sang = ang + side * rng.uniform(-0.48, 0.48)
                    slen = span * rng.uniform(0.36, 0.52)
                    c.stroke(bx, by, bx + math.cos(sang) * slen, by + math.sin(sang) * slen,
                             2.6, 1.1, (0.28, 0.20, 0.12), (0.34, 0.28, 0.15), h_base=0.46)
                    shoots.append((bx, by, bx + math.cos(sang) * slen, by + math.sin(sang) * slen, t, side))

    # Paint ~2,600 thick lush bottle-brush fir needles radiating along every shoot & main leader!
    all_lines = [(S * 0.50, S * 0.96, S * 0.50, S * 0.06, 0.5, 0.0)] + shoots
    for (ax, ay, bx, by, tf, _sd) in all_lines:
        seg_len = math.hypot(bx - ax, by - ay)
        n_needles = max(16, int(seg_len / 4.2))
        base_ang = math.atan2(by - ay, bx - ax)
        for k in range(n_needles):
            u = (k + rng.uniform(0.0, 0.9)) / float(n_needles)
            px = ax + (bx - ax) * u
            py = ay + (by - ay) * u
            for side in (-1.0, 1.0):
                n_ang = base_ang + side * rng.uniform(0.42, 1.24)
                n_len = rng.uniform(28.0, 46.0) * (1.0 - 0.24 * u * tf)
                is_tip = (u > 0.76)
                if is_tip:
                    c0 = (0.14, 0.32, 0.12)
                    c1 = (0.34, 0.58, 0.20)
                else:
                    v = rng.uniform(-0.03, 0.04)
                    c0 = (0.07 + v, 0.21 + v, 0.09 + v * 0.5)
                    c1 = (0.16 + v, 0.36 + v, 0.15 + v * 0.6)
                c.stroke(px, py, px + math.cos(n_ang) * n_len, py + math.sin(n_ang) * n_len,
                         3.4, 1.2, c0, c1, h_base=0.52 + 0.22 * u, rough=0.72,
                         curve=side * rng.uniform(-0.06, 0.08), shadow=(k % 3 == 0), sharpness=1.35)

    return c.finalize("douglas_fir_foliage", out_dir, normal_strength=3.4, min_peak=0.82)


def generate_red_cedar_foliage(out_dir: Path):
    """Lush cascading lacy fan-shaped Western Red Cedar (Thuja plicata) scale-leaf bough curtains."""
    c = FoliageCanvas(TEX_SIZE)
    rng = random.Random(1502)
    S = TEX_SIZE
    c.stroke(S * 0.50, S * 0.98, S * 0.50, S * 0.06, 9.0, 2.0,
             (0.32, 0.18, 0.11), (0.38, 0.26, 0.14), h_base=0.42, rough=0.86)

    # Rich dense overlapping cascading fern-like cedar fans filling full silhouette!
    for i in range(20):
        t = i / 19.0
        sy = S * (0.95 - t * 0.85)
        span = S * (0.45 * math.sin(math.pi * (0.10 + 0.85 * t)) + 0.07)
        for side in (-1.0, 1.0):
            ang = -math.pi * 0.5 + side * (0.48 + 0.42 * (1.0 - t) + rng.uniform(-0.08, 0.08))
            ex = S * 0.50 + math.cos(ang) * span
            ey = sy + math.sin(ang) * span
            c.stroke(S * 0.50, sy, ex, ey, 4.2, 1.4,
                     (0.22, 0.28, 0.11), (0.32, 0.46, 0.16), h_base=0.48, curve=side * 0.07)
            n_fan = max(10, int(span / 18.0))
            for k in range(n_fan):
                u = (k + 0.25) / float(n_fan)
                fx = S * 0.50 + (ex - S * 0.50) * u
                fy = sy + (ey - sy) * u
                for fside in (-1.0, 1.0):
                    fang = ang + fside * rng.uniform(0.32, 0.78)
                    flen = rng.uniform(46.0, 86.0) * (1.0 - 0.30 * u)
                    is_outer = (u > 0.62)
                    col0 = (0.11, 0.27, 0.09) if not is_outer else (0.20, 0.40, 0.12)
                    col1 = (0.26, 0.48, 0.15) if not is_outer else (0.44, 0.62, 0.19)
                    c.draw_oval_leaf(fx, fy, flen, flen * 0.28, fang, col0, col1, (0.36, 0.54, 0.18),
                                     h_base=0.55 + 0.15 * u, rough=0.68, serrate=0.14, shadow=(k % 2 == 0))
    return c.finalize("western_red_cedar_foliage", out_dir, normal_strength=3.0, min_peak=0.82)


def generate_bigleaf_maple_foliage(out_dir: Path):
    """Dappled clusters of large 5-lobed Pacific Bigleaf Maple leaves on forked mossy twigs."""
    c = FoliageCanvas(TEX_SIZE)
    rng = random.Random(1503)
    S = TEX_SIZE
    # Forked central twig skeleton
    twigs = [
        (S * 0.50, S * 0.96, S * 0.50, S * 0.30, 8.0, 2.2),
        (S * 0.50, S * 0.72, S * 0.22, S * 0.40, 5.2, 1.8),
        (S * 0.50, S * 0.70, S * 0.78, S * 0.38, 5.2, 1.8),
        (S * 0.50, S * 0.48, S * 0.28, S * 0.18, 4.0, 1.5),
        (S * 0.50, S * 0.46, S * 0.74, S * 0.20, 4.0, 1.5),
    ]
    for (x0, y0, x1, y1, w0, w1) in twigs:
        c.stroke(x0, y0, x1, y1, w0, w1, (0.28, 0.21, 0.14), (0.36, 0.29, 0.18), h_base=0.40, rough=0.86)

    # Layer 1: deeper inner shadow maple leaves -> Layer 2: sunlit vibrant PNW maple leaves
    leaf_specs = [
        # (cx_f, cy_f, rad, ang_deg, layer)
        (0.32, 0.72, 145, -140, 0), (0.68, 0.72, 145, -40, 0),
        (0.22, 0.50, 155, -165, 0), (0.78, 0.48, 155, -15, 0),
        (0.46, 0.62, 160, -95, 0),  (0.55, 0.42, 155, -80, 0),
        (0.30, 0.30, 145, -125, 0), (0.70, 0.30, 145, -55, 0),
        (0.50, 0.22, 150, -90, 0),
        # Upper sunlit layer
        (0.38, 0.76, 132, -118, 1), (0.64, 0.76, 132, -62, 1),
        (0.24, 0.56, 142, -148, 1), (0.76, 0.56, 140, -32, 1),
        (0.50, 0.54, 150, -88, 1),  (0.34, 0.38, 142, -116, 1),
        (0.66, 0.38, 142, -64, 1),  (0.48, 0.26, 140, -92, 1),
        (0.28, 0.22, 120, -135, 1), (0.72, 0.22, 120, -45, 1),
        (0.50, 0.14, 118, -86, 1),
    ]
    for (fx, fy, rad, adeg, layer) in leaf_specs:
        v = rng.uniform(-0.04, 0.05)
        if layer == 0:
            c0 = (0.12 + v, 0.26 + v, 0.07)
            c1 = (0.20 + v, 0.38 + v, 0.10)
            cv = (0.34, 0.46, 0.16)
        else:
            c0 = (0.18 + v, 0.36 + v, 0.09)
            c1 = (0.38 + v, 0.58 + v, 0.14)  # Rich dappled sunlit PNW maple gold-emerald!
            cv = (0.56, 0.68, 0.24)
        c.draw_maple_leaf(fx * S + rng.uniform(-12, 12), fy * S + rng.uniform(-12, 12),
                          rad * rng.uniform(0.92, 1.08), math.radians(adeg + rng.uniform(-14, 14)),
                          c0, c1, cv, h_base=0.56 + layer * 0.14, rough=0.72 - layer * 0.05)
    return c.finalize("bigleaf_maple_foliage", out_dir, normal_strength=3.0, min_peak=0.82)


def generate_cherry_blossom_tuned(out_dir: Path):
    """
    Delicate Portland spring ornamental cherry blossom spray — STRICTLY albedo-capped
    <= (0.86, 0.64, 0.72) with rich rose-pink petal centers & airy gaps between sprays so
    it NEVER clips to pure white in ACES HDR sunlight (and satisfies max RGB >= 200!).
    """
    c = FoliageCanvas(TEX_SIZE)
    rng = random.Random(1504)
    S = TEX_SIZE
    # Fine dark mahogany cherry twigs
    twigs = [
        (S * 0.50, S * 0.96, S * 0.48, S * 0.18, 7.5, 1.8),
        (S * 0.49, S * 0.74, S * 0.18, S * 0.48, 5.0, 1.4),
        (S * 0.50, S * 0.72, S * 0.82, S * 0.46, 5.0, 1.4),
        (S * 0.49, S * 0.52, S * 0.22, S * 0.24, 4.0, 1.2),
        (S * 0.49, S * 0.50, S * 0.78, S * 0.24, 4.0, 1.2),
        (S * 0.34, S * 0.61, S * 0.26, S * 0.74, 3.0, 1.0),
        (S * 0.66, S * 0.60, S * 0.74, S * 0.74, 3.0, 1.0),
    ]
    for (x0, y0, x1, y1, w0, w1) in twigs:
        c.stroke(x0, y0, x1, y1, w0, w1, (0.24, 0.12, 0.10), (0.32, 0.16, 0.13), h_base=0.40, rough=0.84)

    # Tiny fresh spring bronze-emerald cherry stipule leaves poking gracefully behind petals
    for _ in range(18):
        lx = rng.uniform(0.16, 0.84) * S
        ly = rng.uniform(0.16, 0.82) * S
        if math.hypot((lx / S - 0.5) * 1.1, (ly / S - 0.5) * 1.1) > 0.44:
            continue
        c.draw_oval_leaf(lx, ly, rng.uniform(48, 78), rng.uniform(16, 26), rng.uniform(-math.pi, math.pi),
                         (0.24, 0.30, 0.14), (0.38, 0.42, 0.18), (0.44, 0.48, 0.24),
                         h_base=0.50, rough=0.72, serrate=0.08, shadow=False)

    # 11 airy blossom cluster umbels along twigs (leaving delicate breathing sky gaps between clusters!)
    umbels = [
        (0.50, 0.20, 9), (0.25, 0.27, 8), (0.75, 0.27, 8),
        (0.49, 0.40, 10), (0.20, 0.48, 9), (0.80, 0.48, 9),
        (0.36, 0.56, 8), (0.64, 0.56, 8), (0.50, 0.68, 9),
        (0.28, 0.72, 7), (0.72, 0.72, 7),
    ]
    for (ux, uy, count) in umbels:
        for j in range(count):
            ang_u = rng.uniform(0.0, math.tau)
            dist_u = rng.uniform(0.0, 74.0)
            bx = ux * S + math.cos(ang_u) * dist_u
            by = uy * S + math.sin(ang_u) * dist_u
            rad = rng.uniform(32.0, 52.0)
            # Soft blush-pink petals strictly capped <= (0.85, 0.62, 0.70) with warm airy inner blush!
            tone = rng.uniform(-0.03, 0.03)
            c_out = (min(0.84, 0.82 + tone), min(0.62, 0.58 + tone * 0.8), min(0.70, 0.66 + tone * 0.8))
            c_in = (0.78 + tone, 0.48 + tone * 0.6, 0.58 + tone * 0.7)
            c_ctr = (0.64, 0.28, 0.40)
            c.draw_blossom_floret(bx, by, rad, rng.uniform(0, math.tau), 5,
                                  c_out, c_in, c_ctr, h_base=0.62 + 0.14 * (j / float(count)),
                                  rough=0.88, notch_depth=0.22)

    return c.finalize("cherry_blossom_tuned", out_dir, normal_strength=2.6,
                      min_peak=0.80, max_cap=(0.85, 0.63, 0.71))


def generate_sword_fern_texture(out_dir: Path):
    """Crisp Oregon Sword Fern (Polystichum munitum) single full feathery frond (V=0 stem -> V=1 tip)."""
    c = FoliageCanvas(TEX_SIZE)
    rng = random.Random(1505)
    S = TEX_SIZE
    # Central tapered chestnut-emerald rachis (stem) from bottom to top
    c.stroke(S * 0.50, S * 0.99, S * 0.50, S * 0.03, 9.5, 1.5,
             (0.24, 0.20, 0.09), (0.28, 0.44, 0.14), h_base=0.46, rough=0.80, curve=0.008)

    # 28 pairs of alternating lance-shaped glossy emerald sword-fern pinnae with basal "sword-hilt" thumb!
    n_pairs = 28
    for i in range(n_pairs):
        t = i / float(n_pairs - 1)  # 0 = bottom -> 1 = tip
        y_pos = S * (0.94 - t * 0.88)
        # Authentic sword-fern outline: widens quickly near base, stays bold through middle, tapers to a dagger tip!
        width_env = math.sin(math.pi * (0.12 + 0.85 * t)) ** 0.75 * (1.0 - 0.18 * t)
        p_len = S * (0.06 + 0.40 * width_env)
        p_wid = max(7.0, 21.0 * (0.45 + 0.55 * width_env))
        for side in (-1.0, 1.0):
            y_jit = y_pos + (5.5 if side > 0 else -5.5)
            ang = (-0.20 - 0.32 * t) if side > 0 else (math.pi + 0.20 + 0.32 * t)
            v = rng.uniform(-0.025, 0.03)
            c0 = (0.08 + v, 0.24 + v, 0.07)
            c1 = (0.22 + v + 0.10 * t, 0.46 + v + 0.14 * t, 0.11 + 0.04 * t)
            cv = (0.36, 0.58, 0.18)
            c.draw_oval_leaf(S * 0.50 + side * 3.0, y_jit, p_len, p_wid, ang,
                             c0, c1, cv, h_base=0.56 + 0.12 * t, rough=0.58,
                             serrate=0.06, thumb=0.38 if side > 0 else -0.0, shadow=(i % 2 == 0))
    # Pointed terminal tip pinna
    c.draw_oval_leaf(S * 0.50, S * 0.07, 56.0, 14.0, -math.pi * 0.5,
                     (0.18, 0.40, 0.10), (0.36, 0.62, 0.16), (0.48, 0.68, 0.22),
                     h_base=0.68, rough=0.58, shadow=False)
    return c.finalize("sword_fern_frond", out_dir, normal_strength=3.2, min_peak=0.82)


def generate_salal_rhododendron_atlas(out_dir: Path):
    """
    1024x1024 Unified Atlas for PNW_Salal_Rhododendron_Bush (1 draw call per chunk!):
      - Left half  U in [0.00..0.56] : Glossy dark-green PNW Rhododendron & Salal broad-leaf sprays
      - Right top  U in [0.58..1.00], V in [0.46..1.00] : Deep magenta / coral Rhododendron flower trusses!
      - Right bot  U in [0.58..1.00], V in [0.00..0.44] : Lush young glossy emerald Salal shoot rosette
    """
    c = FoliageCanvas(TEX_SIZE)
    rng = random.Random(1506)
    S = TEX_SIZE

    # --- REGION A: Broad glossy Rhododendron / Salal leaf rosette (left half with clean margins!) ---
    cx_a, cy_a = S * 0.28, S * 0.54
    c.stroke(cx_a, S * 0.90, cx_a, S * 0.40, 7.5, 2.8, (0.24, 0.16, 0.10), (0.30, 0.22, 0.12), h_base=0.40)
    for layer in (0, 1):
        n_l = 16 if layer == 0 else 14
        for k in range(n_l):
            ang = math.tau * k / float(n_l) + rng.uniform(-0.18, 0.18) + layer * 0.22
            ox = cx_a + math.cos(ang) * rng.uniform(8, 36)
            oy = cy_a + math.sin(ang) * rng.uniform(8, 48) - layer * 18
            llen = rng.uniform(105, 168) * (0.85 if layer == 1 else 1.0)
            lwid = llen * rng.uniform(0.28, 0.38)
            v = rng.uniform(-0.02, 0.03)
            if layer == 0:
                c0, c1, cv = (0.06 + v, 0.18 + v, 0.06), (0.13 + v, 0.31 + v, 0.09), (0.24, 0.42, 0.15)
            else:
                c0, c1, cv = (0.09 + v, 0.24 + v, 0.08), (0.20 + v, 0.42 + v, 0.13), (0.36, 0.56, 0.20)
            c.draw_oval_leaf(ox, oy, llen, lwid, ang, c0, c1, cv,
                             h_base=0.54 + 0.14 * layer, rough=0.52, shadow=True)

    # --- REGION B: Sculptural Magenta / Rose-Coral Rhododendron Flower Truss (top-right x=600..990, y=30..520) ---
    cx_b, cy_b = S * 0.79, S * 0.27
    # Small green calyx leaves framing bottom of flower truss
    for ka in range(6):
        ang = 0.2 + ka * 0.45 + rng.uniform(-0.1, 0.1)
        c.draw_oval_leaf(cx_b, cy_b + 30, 125, 42, ang, (0.07, 0.20, 0.06), (0.16, 0.34, 0.10),
                         (0.28, 0.44, 0.16), h_base=0.48, rough=0.56, shadow=False)
    # 18 lush ruffled deep magenta / coral rhododendron bell florets packed into a dome truss!
    for j in range(18):
        r_ring = 0.0 if j == 17 else (65.0 if j >= 11 else 128.0)
        ang_r = rng.uniform(0, math.tau) if r_ring == 0 else (j * 2.39996)
        fx = cx_b + math.cos(ang_r) * r_ring * rng.uniform(0.75, 1.05)
        fy = cy_b + math.sin(ang_r) * r_ring * rng.uniform(0.72, 1.02)
        rad = rng.uniform(50.0, 68.0)
        # Rich deep Pacific Northwest magenta/coral-rose (peaking ~0.84 -> 214, ZERO white blowout!)
        warm = rng.uniform(0.0, 1.0)
        c_out = (0.83, 0.24 + 0.14 * warm, 0.48 - 0.10 * warm)
        c_in = (0.64, 0.10 + 0.08 * warm, 0.32 - 0.06 * warm)
        c_ctr = (0.42, 0.06, 0.20)
        c.draw_blossom_floret(fx, fy, rad, rng.uniform(0, math.tau), 5,
                              c_out, c_in, c_ctr, h_base=0.64 + 0.12 * (j / 18.0),
                              rough=0.78, notch_depth=0.14)

    # --- REGION C: Glossy Salal broad-leaf shoot cluster (bottom-right x=600..990, y=565..995) ---
    cx_c, cy_c = S * 0.79, S * 0.79
    c.stroke(cx_c, S * 0.98, cx_c, S * 0.60, 6.0, 2.0, (0.28, 0.16, 0.11), (0.32, 0.22, 0.12), h_base=0.42)
    for k in range(14):
        t = k / 13.0
        sy = S * (0.94 - t * 0.30)
        side = -1.0 if (k % 2 == 0) else 1.0
        ang = (-math.pi * 0.5) + side * rng.uniform(0.45, 1.25)
        c.draw_oval_leaf(cx_c + side * 8.0, sy, rng.uniform(95, 140), rng.uniform(46, 68), ang,
                         (0.10, 0.26, 0.07), (0.26, 0.48, 0.14), (0.38, 0.58, 0.20),
                         h_base=0.56 + 0.12 * t, rough=0.54, serrate=0.05, shadow=True)

    return c.finalize("salal_rhododendron_atlas", out_dir, normal_strength=3.0, min_peak=0.82)


def generate_hydrangea_hedge_atlas(out_dir: Path):
    """
    1024x1024 Unified Atlas for PNW_Hydrangea_Hedge (1 draw call per chunk!):
      - Left half  U in [0.00..0.56] : Dense Portland boxwood & serrated hydrangea foliage
      - Right top  U in [0.58..1.00], V in [0.42..1.00] : Soft lavender / periwinkle-blue mophead hydrangea blooms!
      - Right bot  U in [0.58..1.00], V in [0.00..0.40] : Compact boxwood leaf spray
    """
    c = FoliageCanvas(TEX_SIZE)
    rng = random.Random(1507)
    S = TEX_SIZE

    # --- REGION A: Serrated dark-emerald hydrangea leaves (left half with crisp organic margins!) ---
    cx_a, cy_a = S * 0.28, S * 0.52
    c.stroke(cx_a, S * 0.90, cx_a, S * 0.34, 7.0, 2.5, (0.24, 0.22, 0.12), (0.28, 0.34, 0.14), h_base=0.42)
    for layer in (0, 1):
        for k in range(13):
            ang = math.tau * k / 13.0 + rng.uniform(-0.2, 0.2) + layer * 0.25
            ox = cx_a + math.cos(ang) * rng.uniform(10, 44)
            oy = cy_a + math.sin(ang) * rng.uniform(10, 62)
            llen = rng.uniform(96, 146)
            lwid = llen * rng.uniform(0.42, 0.54)
            v = rng.uniform(-0.02, 0.03)
            c0 = (0.09 + v, 0.24 + v, 0.08) if layer == 0 else (0.15 + v, 0.35 + v, 0.11)
            c1 = (0.18 + v, 0.38 + v, 0.11) if layer == 0 else (0.28 + v, 0.52 + v, 0.16)
            c.draw_oval_leaf(ox, oy, llen, lwid, ang, c0, c1, (0.38, 0.58, 0.22),
                             h_base=0.52 + 0.15 * layer, rough=0.68, serrate=0.11, shadow=True)

    # --- REGION B: Soft Lavender / Periwinkle-Blue Hydrangea Mophead Cluster (top-right) ---
    cx_b, cy_b = S * 0.79, S * 0.29
    # 38 tight 4-petal papery hydrangea sepals packed into a sumptuous spherical mophead!
    for j in range(38):
        r_ring = 152.0 * math.sqrt(j / 38.0)
        ang_r = j * 2.399963
        fx = cx_b + math.cos(ang_r) * r_ring
        fy = cy_b + math.sin(ang_r) * r_ring
        rad = rng.uniform(34.0, 48.0)
        # Authentic Portland acid-soil periwinkle-blue / soft lavender (strictly <= 0.85 -> zero white clipping!)
        lav = rng.uniform(0.0, 1.0)
        c_out = (0.48 + 0.22 * lav, 0.56 + 0.08 * lav, 0.84)
        c_in = (0.34 + 0.18 * lav, 0.40 + 0.06 * lav, 0.70)
        c_ctr = (0.24, 0.28, 0.52)
        c.draw_blossom_floret(fx, fy, rad, rng.uniform(0, math.tau), 4,
                              c_out, c_in, c_ctr, h_base=0.64 + 0.12 * (1.0 - r_ring / 160.0),
                              rough=0.84, notch_depth=0.06)

    # --- REGION C: Compact boxwood foliage sprig (bottom-right) ---
    cx_c, cy_c = S * 0.79, S * 0.79
    for s_ang in (-0.35, 0.0, 0.35):
        tx = cx_c + math.sin(s_ang) * 145
        ty = S * 0.62
        c.stroke(cx_c, S * 0.96, tx, ty, 4.0, 1.4, (0.24, 0.20, 0.12), (0.28, 0.30, 0.14), h_base=0.42)
        for k in range(12):
            u = k / 11.0
            px = cx_c + (tx - cx_c) * u
            py = S * 0.96 + (ty - S * 0.96) * u
            for side in (-1.0, 1.0):
                la = (-math.pi * 0.5 + s_ang) + side * rng.uniform(0.55, 1.05)
                c.draw_oval_leaf(px, py, rng.uniform(44, 62), rng.uniform(22, 30), la,
                                 (0.09, 0.24, 0.08), (0.22, 0.44, 0.14), (0.32, 0.52, 0.18),
                                 h_base=0.55 + 0.10 * u, rough=0.64, shadow=False)

    return c.finalize("hydrangea_hedge_atlas", out_dir, normal_strength=2.9, min_peak=0.82)


def generate_wild_grass_clover_atlas(out_dir: Path):
    """Lush multi-blade Oregon meadow grass + golden fescue seedheads + white/pink wild clover sprigs."""
    c = FoliageCanvas(TEX_SIZE)
    rng = random.Random(1508)
    S = TEX_SIZE
    # Paint 120 lush sunlit Oregon meadow grass blades across U!
    for i in range(120):
        bx = rng.uniform(0.04, 0.96) * S
        by = S * rng.uniform(0.95, 1.00)
        lean = rng.uniform(-0.34, 0.34)
        h_blade = rng.uniform(0.42, 0.93) * S
        tx = bx + lean * h_blade * 0.65
        ty = by - h_blade
        dry = (rng.random() < 0.15)
        v = rng.uniform(-0.03, 0.04)
        if dry:
            c0 = (0.28, 0.34, 0.11)
            c1 = (0.68, 0.62, 0.28)
        else:
            c0 = (0.14 + v, 0.30 + v, 0.08)
            c1 = (0.36 + v, 0.60 + v, 0.16)
        c.stroke(bx, by, tx, ty, rng.uniform(7.5, 13.0), rng.uniform(1.4, 2.6),
                 c0, c1, h_base=0.48 + 0.22 * (i / 120.0), rough=0.72,
                 curve=lean * 0.35, shadow=(i % 3 == 0), sharpness=1.35)
        # Occasional delicate fescue seed plume at tall dry stalk tips
        if dry and h_blade > 0.66 * S:
            for sp in range(5):
                sa = -math.pi * 0.5 + lean + rng.uniform(-0.5, 0.5)
                c.draw_oval_leaf(tx, ty + sp * 12, 22, 5.5, sa, (0.58, 0.52, 0.24),
                                 (0.78, 0.72, 0.38), (0.82, 0.76, 0.42), h_base=0.74, rough=0.80, shadow=False)

    # Charming Oregon wild white/blush clover trifoliate leaves & clover heads in lower 45%
    for _ in range(18):
        cx = rng.uniform(0.08, 0.92) * S
        cy = rng.uniform(0.58, 0.88) * S
        for k in range(3):
            la = k * (math.tau / 3.0) + rng.uniform(-0.25, 0.25)
            c.draw_oval_leaf(cx, cy, rng.uniform(26, 38), rng.uniform(18, 26), la,
                             (0.11, 0.28, 0.09), (0.24, 0.46, 0.16), (0.48, 0.64, 0.36),
                             h_base=0.66, rough=0.68, shadow=False)
        if rng.random() < 0.48:
            c.draw_blossom_floret(cx + rng.uniform(-16, 16), cy - rng.uniform(14, 28),
                                  rng.uniform(15, 22), rng.uniform(0, math.tau), 7,
                                  (0.84, 0.80, 0.76), (0.74, 0.62, 0.66), (0.64, 0.48, 0.52),
                                  h_base=0.74, rough=0.84, notch_depth=0.10)

    return c.finalize("wild_grass_clover", out_dir, normal_strength=2.8, min_peak=0.82)


# =============================================================================
# 4. BLENDER 5.3.1 PBR MATERIAL BUILDER (PACKED PNG + GLTF MASK + ORM)
# =============================================================================

def make_pbr_material(name: str, alb_path: Path, nor_path: Path, orm_path: Path,
                      alpha_clip: bool = False, roughness: float = 0.84, tint: float = 1.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = 0.0
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    t_alb = nt.nodes.new("ShaderNodeTexImage")
    t_alb.image = load_packed_image(alb_path, is_data=False)
    if tint < 0.995:
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.blend_type = "MULTIPLY"
        mix.inputs[0].default_value = 1.0
        mix.inputs[7].default_value = (tint, tint, tint, 1.0)
        nt.links.new(t_alb.outputs["Color"], mix.inputs[6])
        nt.links.new(mix.outputs[2], bsdf.inputs["Base Color"])
    else:
        nt.links.new(t_alb.outputs["Color"], bsdf.inputs["Base Color"])

    if alpha_clip:
        gt = nt.nodes.new("ShaderNodeMath")
        gt.operation = "GREATER_THAN"
        gt.inputs[1].default_value = 0.40
        nt.links.new(t_alb.outputs["Alpha"], gt.inputs[0])
        nt.links.new(gt.outputs[0], bsdf.inputs["Alpha"])
    mat.use_backface_culling = not alpha_clip

    t_nor = nt.nodes.new("ShaderNodeTexImage")
    t_nor.image = load_packed_image(nor_path, is_data=True)
    nm = nt.nodes.new("ShaderNodeNormalMap")
    nm.inputs["Strength"].default_value = 0.85
    nt.links.new(t_nor.outputs["Color"], nm.inputs["Color"])
    nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])

    t_orm = nt.nodes.new("ShaderNodeTexImage")
    t_orm.image = load_packed_image(orm_path, is_data=True)
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(t_orm.outputs["Color"], sep.inputs["Color"])
    nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
    nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])

    return mat


# =============================================================================
# 5. HIGH-VOLUME 3D BOTANICAL MESH BUILDER (CUSTOM NORMALS + COLOR_0 + UV2)
# =============================================================================

class BotanicalMeshBuilder:
    def __init__(self, name: str):
        self.name = name
        self.bm = bmesh.new()
        self.uv = self.bm.loops.layers.uv.new("UVMap")
        self.uv2 = self.bm.loops.layers.uv.new("UVMap2")
        self.vtag = self.bm.verts.layers.int.new("vtag")
        self.meta = []  # (is_foliage, target_normal, ao, flutter, var_seed, sss)

    def _v(self, pos: Vector, is_fol: bool, normal: Vector, ao: float,
           flutter: float, var_seed: float, sss: float):
        v = self.bm.verts.new(pos)
        idx = len(self.meta)
        v[self.vtag] = idx
        n = normal.normalized() if normal.length > 1e-4 else Vector((0.0, 0.0, 1.0))
        self.meta.append((is_fol, n, ao, flutter, var_seed, sss))
        return v

    def add_branch(self, pts_rads, segs: int = 8, mat_idx: int = 0, v_scale: float = 0.42,
                   root_flare: bool = False, flare_lobes: int = 6, flare_amp: float = 0.40,
                   flare_phase: float = 0.0, ao_base: float = 0.72, cap_tip: bool = True):
        n = len(pts_rads)
        if n < 2:
            return
        rings = []
        v_cum = 0.0
        for i, (pt, rad) in enumerate(pts_rads):
            if i == 0:
                tang = (pts_rads[1][0] - pt).normalized()
            elif i == n - 1:
                tang = (pt - pts_rads[-2][0]).normalized()
            else:
                tang = (pts_rads[i + 1][0] - pts_rads[i - 1][0]).normalized()
            if i > 0:
                v_cum += (pt - pts_rads[i - 1][0]).length * v_scale
            ref = Vector((1.0, 0.0, 0.0)) if abs(tang.z) > 0.92 else Vector((0.0, 0.0, 1.0))
            bx = tang.cross(ref).normalized()
            by = tang.cross(bx).normalized()
            ring = []
            ao_v = min(1.0, ao_base + 0.25 * (i / float(max(n - 1, 1))))
            for k in range(segs):
                a = math.tau * k / float(segs)
                nd = bx * math.cos(a) + by * math.sin(a)
                r_eff = rad
                if root_flare and i <= 1:
                    fw = 1.0 if i == 0 else 0.36
                    lobe = 0.5 + 0.5 * math.cos(flare_lobes * a + flare_phase)
                    r_eff = rad * (1.0 + fw * (0.20 + flare_amp * lobe))
                pos = pt + nd * r_eff
                if root_flare and i == 0:
                    pos.z = 0.0
                ring.append(self._v(pos, False, nd, ao_v, 0.0, 0.5, 0.0))
            rings.append((ring, v_cum))

        for i in range(n - 1):
            r0, v0 = rings[i]
            r1, v1 = rings[i + 1]
            for k in range(segs):
                nk = (k + 1) % segs
                f = self.bm.faces.new((r0[k], r0[nk], r1[nk], r1[k]))
                f.material_index = mat_idx
                f.smooth = True
                u0, u1 = k / float(segs), (k + 1) / float(segs)
                f.loops[0][self.uv].uv = (u0, v0)
                f.loops[1][self.uv].uv = (u1, v0)
                f.loops[2][self.uv].uv = (u1, v1)
                f.loops[3][self.uv].uv = (u0, v1)

        if cap_tip:
            last_pt, last_r = pts_rads[-1]
            t_end = (last_pt - pts_rads[-2][0]).normalized()
            tip_v = self._v(last_pt + t_end * (last_r * 1.4), False, t_end, 0.95, 0.0, 0.5, 0.0)
            r_end, v_end = rings[-1]
            for k in range(segs):
                nk = (k + 1) % segs
                f = self.bm.faces.new((r_end[k], r_end[nk], tip_v))
                f.material_index = mat_idx
                f.smooth = True
                f.loops[0][self.uv].uv = (k / float(segs), v_end)
                f.loops[1][self.uv].uv = ((k + 1) / float(segs), v_end)
                f.loops[2][self.uv].uv = ((k + 0.5) / float(segs), v_end + 0.08)

    def add_arched_frond(self, origin: Vector, forward: Vector, up_hint: Vector,
                         width: float, length: float, center: Vector,
                         arch_pts=((0.0, 0.65, 0.0, 0.10), (0.35, 1.05, 0.18, 0.45),
                                   (0.72, 0.95, 0.04, 0.80), (1.0, 0.62, -0.22, 1.0)),
                         ridge: float = 0.14, uv_rect=(0.0, 0.0, 1.0, 1.0),
                         ao: float = 0.86, var_seed: float = 0.5, sss: float = 0.88, mat_idx: int = 1):
        """
        Multi-segment V-tented curved botanical frond (conifer bough, cedar drape, fern frond, grass blade)!
        Never reads as a flat card from any viewing angle!
        """
        fwd = forward.normalized()
        right = fwd.cross(up_hint)
        if right.length < 1e-4:
            right = fwd.cross(Vector((1.0, 0.0, 0.0)))
        right = right.normalized()
        up = right.cross(fwd).normalized()

        u0, v0, u1, v1 = uv_rect
        hw = width * 0.5
        grid = []
        for (t_len, w_m, z_off, flt) in arch_pts:
            row = []
            c_pt = origin + fwd * (length * t_len) + up * (length * z_off)
            for si, sx in enumerate((-1.0, 0.0, 1.0)):
                r_lift = ridge * width * (1.0 - abs(sx))
                pos = c_pt + right * (sx * hw * w_m) + up * r_lift
                on = pos - center
                on = (on.normalized() + Vector((0.0, 0.0, 0.46))).normalized() if on.length > 1e-4 else Vector((0.0, 0.0, 1.0))
                v_ao = min(1.0, ao * (0.82 + 0.18 * t_len))
                vert = self._v(pos, True, on, v_ao, flt, var_seed, sss)
                uu = u0 + (u1 - u0) * (si * 0.5)
                vv = v0 + (v1 - v0) * t_len
                row.append((vert, uu, vv))
            grid.append(row)

        for r in range(len(grid) - 1):
            for c_i in range(2):
                v00, a00, b00 = grid[r][c_i]
                v10, a10, b10 = grid[r][c_i + 1]
                v11, a11, b11 = grid[r + 1][c_i + 1]
                v01, a01, b01 = grid[r + 1][c_i]
                f = self.bm.faces.new((v00, v10, v11, v01))
                f.material_index = mat_idx
                f.smooth = True
                for lp, uv_c in zip(f.loops, ((a00, b00), (a10, b10), (a11, b11), (a01, b01))):
                    lp[self.uv].uv = uv_c

    def add_cupped_cluster(self, center: Vector, forward: Vector, up_hint: Vector,
                           width: float, length: float, dome_center: Vector,
                           cup_depth: float = 0.26, uv_rect=(0.0, 0.0, 1.0, 1.0),
                           ao: float = 0.86, flutter_base: float = 0.55,
                           var_seed: float = 0.5, sss: float = 0.88, mat_idx: int = 1):
        """5-vertex doubly-curved cupped cluster (4 tris) — ultra-lush layered canopy volume."""
        fwd = forward.normalized()
        right = fwd.cross(up_hint)
        if right.length < 1e-4:
            right = fwd.cross(Vector((1.0, 0.0, 0.0)))
        right = right.normalized()
        up = right.cross(fwd).normalized()

        u0, v0, u1, v1 = uv_rect
        um, vm = 0.5 * (u0 + u1), 0.5 * (v0 + v1)
        hw, hl = width * 0.5, length * 0.5
        cup = cup_depth * min(width, length)

        p_bl = center - right * hw - fwd * hl - up * cup * 0.55
        p_br = center + right * hw - fwd * hl - up * cup * 0.55
        p_tr = center + right * hw + fwd * hl - up * cup * 0.82
        p_tl = center - right * hw + fwd * hl - up * cup * 0.82
        p_mid = center + up * cup * 0.82

        def cn(p: Vector) -> Vector:
            d = p - dome_center
            return (d.normalized() + Vector((0.0, 0.0, 0.38))).normalized() if d.length > 1e-4 else Vector((0.0, 0.0, 1.0))

        v_bl = self._v(p_bl, True, cn(p_bl), ao * 0.86, min(1.0, flutter_base * 0.45), var_seed, sss * 0.88)
        v_br = self._v(p_br, True, cn(p_br), ao * 0.86, min(1.0, flutter_base * 0.45), var_seed, sss * 0.88)
        v_tr = self._v(p_tr, True, cn(p_tr), min(1.0, ao * 1.04), min(1.0, flutter_base * 1.12 + 0.12), var_seed, sss)
        v_tl = self._v(p_tl, True, cn(p_tl), min(1.0, ao * 1.04), min(1.0, flutter_base * 1.12 + 0.12), var_seed, sss)
        v_c = self._v(p_mid, True, cn(p_mid), ao, min(1.0, flutter_base * 0.80), var_seed, sss * 0.94)

        tris = (
            ((v_bl, v_br, v_c), ((u0, v0), (u1, v0), (um, vm))),
            ((v_br, v_tr, v_c), ((u1, v0), (u1, v1), (um, vm))),
            ((v_tr, v_tl, v_c), ((u1, v1), (u0, v1), (um, vm))),
            ((v_tl, v_bl, v_c), ((u0, v1), (u0, v0), (um, vm))),
        )
        for vs, uvs in tris:
            f = self.bm.faces.new(vs)
            f.material_index = mat_idx
            f.smooth = True
            for lp, uv_c in zip(f.loops, uvs):
                lp[self.uv].uv = uv_c

    def add_crossed_bloom_truss(self, center: Vector, dome_center: Vector, size: float,
                                uv_rect, rng: random.Random, ao: float = 0.94,
                                flutter: float = 0.72, mat_idx: int = 0):
        """Sculptural 3D 3-plane crossed cupped flower truss / hydrangea mophead (12 tris)."""
        out_dir = (center - dome_center)
        out_dir = (out_dir.normalized() + Vector((0.0, 0.0, 0.45))).normalized() if out_dir.length > 1e-4 else Vector((0.0, 0.0, 1.0))
        seed = rng.random()
        # Top dome cap + two crossed vertical cupped planes = volumetric flower sphere from ALL angles!
        self.add_cupped_cluster(center + out_dir * (size * 0.16), Vector((math.cos(seed * 6.28), math.sin(seed * 6.28), 0.18)),
                                out_dir, size, size, dome_center, cup_depth=0.34, uv_rect=uv_rect,
                                ao=ao, flutter_base=flutter, var_seed=seed, sss=0.92, mat_idx=mat_idx)
        for a_off in (0.0, math.pi * 0.5):
            ang = seed * math.tau + a_off
            fwd = Vector((math.cos(ang), math.sin(ang), 0.25)).normalized()
            up_h = Vector((-math.sin(ang) * 0.3, math.cos(ang) * 0.3, 0.95)).normalized()
            self.add_cupped_cluster(center, fwd, up_h, size * 0.96, size * 0.92, dome_center,
                                    cup_depth=0.28, uv_rect=uv_rect, ao=ao * 0.95,
                                    flutter_base=flutter, var_seed=seed, sss=0.90, mat_idx=mat_idx)

    def finish(self, target_height: float, materials: list, normal_blend: float = 0.72):
        """Normalize exact min_z == 0.000 & height == target_height, apply split normals, COLOR_0, UVMap2."""
        min_z = min(v.co.z for v in self.bm.verts)
        max_z = max(v.co.z for v in self.bm.verts)
        cur_h = max(max_z - min_z, 1e-4)
        scale = target_height / cur_h
        for v in self.bm.verts:
            v.co.x *= scale
            v.co.y *= scale
            v.co.z = max(0.0, (v.co.z - min_z) * scale)
            if v.co.z < 0.002:
                v.co.z = 0.0

        bmesh.ops.triangulate(self.bm, faces=self.bm.faces)
        self.bm.verts.ensure_lookup_table()
        v_meta = [self.meta[v[self.vtag]] for v in self.bm.verts]

        me = bpy.data.meshes.new(f"{self.name}_Mesh")
        self.bm.to_mesh(me)
        self.bm.free()
        me.update()

        for m in materials:
            me.materials.append(m)

        loop_normals = []
        ca = me.color_attributes.new(name="Color", type="BYTE_COLOR", domain="CORNER")
        me.color_attributes.active_color = ca
        uv2_data = me.uv_layers["UVMap2"].data

        for poly in me.polygons:
            f_norm = poly.normal
            for li in poly.loop_indices:
                vi = me.loops[li].vertex_index
                is_fol, target_n, r_ao, g_flut, b_var, a_sss = v_meta[vi]
                if is_fol:
                    fn = f_norm if f_norm.dot(target_n) >= 0.0 else -f_norm
                    bl = fn * (1.0 - normal_blend) + target_n * normal_blend
                    bl = bl.normalized() if bl.length > 1e-4 else target_n
                    loop_normals.append(tuple(bl))
                    ao_c = max(0.45, min(1.0, r_ao))
                    ca.data[li].color = (ao_c, ao_c, ao_c, max(0.48, min(1.0, a_sss)))
                    uv2_data[li].uv = (max(0.0, min(1.0, g_flut)), max(0.0, min(1.0, b_var)))
                else:
                    vn = me.vertices[vi].normal
                    loop_normals.append(tuple(vn if vn.length > 1e-4 else f_norm))
                    ao_b = max(0.68, min(1.0, r_ao))
                    ca.data[li].color = (ao_b, ao_b, ao_b, 1.0)
                    uv2_data[li].uv = (0.0, 0.5)

        me.normals_split_custom_set(loop_normals)
        ob = bpy.data.objects.new(self.name, me)
        bpy.context.scene.collection.objects.link(ob)
        me.calc_loop_triangles()
        xs = [v.co.x for v in me.vertices]
        ys = [v.co.y for v in me.vertices]
        zs = [v.co.z for v in me.vertices]
        return ob, {
            "name": self.name,
            "tris": len(me.loop_triangles),
            "min_z": min(zs),
            "max_z": max(zs),
            "rx": max(abs(min(xs)), abs(max(xs))),
            "ry": max(abs(min(ys)), abs(max(ys))),
        }


# =============================================================================
# 6. BUILD ALL 8 FAR-CRY PACIFIC NORTHWEST ARCHETYPES
# =============================================================================

def build_douglas_fir_hero(m_bark, m_fol):
    """1. PNW_DouglasFir_Hero (16.0 m): towering furrowed mossy trunk + 12 dense sweeping drooping bough whorls!"""
    rng = random.Random(15101)
    tb = BotanicalMeshBuilder("PNW_DouglasFir_Hero")
    trunk = [
        (Vector((0.00, 0.00, 0.00)), 0.38),
        (Vector((0.02, -0.01, 0.90)), 0.29),
        (Vector((0.05, -0.03, 3.20)), 0.24),
        (Vector((0.03, 0.02, 6.40)), 0.18),
        (Vector((-0.02, 0.04, 9.80)), 0.13),
        (Vector((-0.01, 0.01, 13.00)), 0.075),
        (Vector((0.00, 0.00, 15.50)), 0.024),
    ]
    tb.add_branch(trunk, segs=9, mat_idx=0, v_scale=0.35, root_flare=True,
                  flare_lobes=6, flare_amp=0.45, flare_phase=0.4, ao_base=0.66)

    canopy_ctr = Vector((0.0, 0.0, 9.2))
    # 12 lush overlapping tiered whorls from z=3.05m up to 14.8m — showcases mossy buttress roots + cathedral conifer volume!
    whorls = [
        (3.05, 8, 2.75, 1.66, -0.22),
        (4.05, 8, 2.82, 1.70, -0.20),
        (5.05, 8, 2.72, 1.66, -0.18),
        (6.05, 8, 2.56, 1.60, -0.16),
        (7.10, 7, 2.38, 1.52, -0.12),
        (8.15, 7, 2.18, 1.44, -0.09),
        (9.20, 7, 1.96, 1.36, -0.05),
        (10.25, 7, 1.74, 1.26, -0.01),
        (11.30, 6, 1.50, 1.16, 0.04),
        (12.35, 6, 1.24, 1.02, 0.10),
        (13.45, 6, 0.98, 0.88, 0.18),
        (14.50, 5, 0.72, 0.72, 0.28),
    ]
    fir_arch = ((0.0, 0.72, 0.00, 0.14), (0.50, 1.10, 0.14, 0.56), (1.0, 0.80, -0.24, 1.00))
    fir_skirt = ((0.0, 0.68, 0.00, 0.22), (0.50, 1.04, -0.12, 0.65), (1.0, 0.76, -0.36, 1.00))
    for wi, (wz, n_b, b_len, b_wid, pitch) in enumerate(whorls):
        wf = wi / float(len(whorls) - 1)
        ao_w = 0.68 + 0.30 * wf
        for k in range(n_b):
            ang = math.tau * k / float(n_b) + wi * 0.54 + rng.uniform(-0.16, 0.16)
            rad = Vector((math.cos(ang), math.sin(ang), 0.0))
            tang = Vector((-math.sin(ang), math.cos(ang), 0.0))
            p0 = Vector((0.0, 0.0, wz + rng.uniform(-0.20, 0.20)))
            if wi < 6:
                p_mid = p0 + rad * (b_len * 0.45) + Vector((0.0, 0.0, b_len * (pitch - 0.04)))
                p_tip = p0 + rad * (b_len * 0.70) + Vector((0.0, 0.0, b_len * (pitch + 0.02)))
                tb.add_branch([(p0, 0.052 * (1.0 - 0.4 * wf)), (p_mid, 0.026), (p_tip, 0.011)],
                              segs=4, mat_idx=0, v_scale=0.6, ao_base=ao_w * 0.9, cap_tip=False)

            fwd = (rad + Vector((0.0, 0.0, pitch + rng.uniform(-0.07, 0.07)))).normalized()
            up_h = (Vector((0.0, 0.0, 1.0)) + tang * rng.uniform(-0.28, 0.28)).normalized()
            seed = rng.random()
            # Main sweeping arched upper bough frond
            tb.add_arched_frond(p0 + rad * 0.10, fwd, up_h, b_wid, b_len * rng.uniform(0.95, 1.10),
                                canopy_ctr, arch_pts=fir_arch, ridge=0.18, ao=ao_w,
                                var_seed=seed, sss=0.86, mat_idx=1)
            # Lower drooping shadowed skirt frond underneath (thick tiered Douglas Fir silhouette!)
            tb.add_arched_frond(p0 + rad * 0.18 + Vector((0.0, 0.0, -0.16)),
                                (rad + Vector((0.0, 0.0, pitch - 0.24))).normalized(),
                                (Vector((0.0, 0.0, 1.0)) - tang * 0.34).normalized(),
                                b_wid * 0.92, b_len * 0.90, canopy_ctr, arch_pts=fir_skirt,
                                ridge=0.15, ao=ao_w * 0.85, var_seed=rng.random(), sss=0.78, mat_idx=1)
            # Vertical-tilted flank plume for lush 3D cross-sectional depth from EVERY angle!
            if wi < 10:
                s_dir = (rad * 0.84 + tang * (0.46 if (k + wi) % 2 == 0 else -0.46) + Vector((0.0, 0.0, pitch + 0.06))).normalized()
                tb.add_arched_frond(p0 + rad * (b_len * 0.26), s_dir,
                                    (Vector((0.0, 0.0, 0.80)) + tang * (0.60 if (k + wi) % 2 == 0 else -0.60)).normalized(),
                                    b_wid * 0.78, b_len * 0.72, canopy_ctr, arch_pts=fir_arch,
                                    ridge=0.14, ao=min(1.0, ao_w * 0.96), var_seed=rng.random(), sss=0.88, mat_idx=1)

    # Full lush spire needle crown (z=14.6..16.0m)
    for k in range(6):
        a = math.tau * k / 6.0 + 0.25
        fwd = Vector((math.cos(a) * 0.50, math.sin(a) * 0.50, 0.86)).normalized()
        tb.add_arched_frond(Vector((0.0, 0.0, 14.55)), fwd, Vector((0.0, 0.0, 1.0)),
                            0.74, 1.24, canopy_ctr, arch_pts=fir_arch, ridge=0.16, ao=0.98, var_seed=rng.random(), sss=0.92, mat_idx=1)
    for k in range(4):
        a = math.tau * k / 4.0
        tb.add_arched_frond(Vector((0.0, 0.0, 15.10)), Vector((math.cos(a) * 0.20, math.sin(a) * 0.20, 0.98)).normalized(),
                            Vector((-math.sin(a), math.cos(a), 0.0)), 0.56, 0.94, canopy_ctr,
                            arch_pts=fir_arch, ridge=0.14, ao=1.0, var_seed=rng.random(), sss=0.95, mat_idx=1)

    return tb.finish(16.0, [m_bark, m_fol], normal_blend=0.72)


def build_western_red_cedar(m_bark, m_fol):
    """2. PNW_WesternRedCedar (14.0 m): reddish-brown fluted bark + 11 lush draping cascading cedar curtains!"""
    rng = random.Random(15102)
    tb = BotanicalMeshBuilder("PNW_WesternRedCedar")
    trunk = [
        (Vector((0.00, 0.00, 0.00)), 0.42),
        (Vector((-0.02, 0.01, 0.85)), 0.32),
        (Vector((-0.04, 0.03, 3.00)), 0.24),
        (Vector((-0.01, 0.02, 6.20)), 0.17),
        (Vector((0.02, -0.01, 9.60)), 0.11),
        (Vector((0.00, 0.00, 13.45)), 0.022),
    ]
    tb.add_branch(trunk, segs=9, mat_idx=0, v_scale=0.36, root_flare=True,
                  flare_lobes=7, flare_amp=0.52, flare_phase=1.1, ao_base=0.64)

    canopy_ctr = Vector((0.0, 0.0, 7.2))
    cedar_swoop = ((0.0, 0.78, 0.00, 0.12), (0.48, 1.16, -0.22, 0.56), (1.0, 0.88, -0.04, 1.00))
    cedar_curtain = ((0.0, 0.76, 0.00, 0.20), (0.48, 1.12, -0.32, 0.68), (1.0, 0.82, -0.56, 1.00))
    cedar_spire = ((0.0, 0.74, 0.00, 0.14), (0.50, 0.62, 0.04, 0.54), (1.0, 0.20, 0.00, 1.00))
    tiers = [
        (2.35, 8, 2.74, 1.82, -0.18),
        (3.30, 8, 2.70, 1.80, -0.18),
        (4.30, 8, 2.56, 1.72, -0.16),
        (5.30, 8, 2.38, 1.64, -0.12),
        (6.30, 7, 2.18, 1.54, -0.09),
        (7.35, 7, 1.96, 1.44, -0.05),
        (8.40, 7, 1.72, 1.34, -0.01),
        (9.45, 6, 1.46, 1.20, 0.04),
        (10.50, 6, 1.20, 1.06, 0.10),
        (11.50, 6, 0.94, 0.90, 0.18),
        (12.50, 5, 0.68, 0.74, 0.26),
    ]
    for ti, (tz, n_b, b_len, b_wid, pitch) in enumerate(tiers):
        tf = ti / float(len(tiers) - 1)
        ao_t = 0.66 + 0.32 * tf
        for k in range(n_b):
            ang = math.tau * k / float(n_b) + ti * 0.62 + rng.uniform(-0.14, 0.14)
            rad = Vector((math.cos(ang), math.sin(ang), 0.0))
            tang = Vector((-math.sin(ang), math.cos(ang), 0.0))
            p0 = Vector((0.0, 0.0, tz + rng.uniform(-0.18, 0.18)))
            if ti < 5:
                tb.add_branch([(p0, 0.046 * (1.0 - 0.35 * tf)),
                               (p0 + rad * (b_len * 0.52) + Vector((0, 0, -0.35)), 0.014)],
                              segs=4, mat_idx=0, v_scale=0.6, ao_base=ao_t * 0.88, cap_tip=False)
            fwd = (rad + Vector((0.0, 0.0, pitch))).normalized()
            up_h = (Vector((0.0, 0.0, 1.0)) + tang * rng.uniform(-0.24, 0.24)).normalized()
            # 1. Broad sweeping J-curve upper cedar bough
            tb.add_arched_frond(p0 + rad * 0.08, fwd, up_h, b_wid, b_len * rng.uniform(0.95, 1.10),
                                canopy_ctr, arch_pts=cedar_swoop, ridge=0.18, ao=ao_t,
                                var_seed=rng.random(), sss=0.88, mat_idx=1)
            # 2. Lush angled draping curtain spray hanging beneath the bough (gives cathedral cedar fullness!)
            tb.add_arched_frond(p0 + rad * (b_len * 0.22) + Vector((0.0, 0.0, -0.10)),
                                (rad * 0.82 + tang * (0.34 if k % 2 == 0 else -0.34) + Vector((0.0, 0.0, -0.34))).normalized(),
                                (Vector((0.0, 0.0, 0.72)) + tang * (0.68 if k % 2 == 0 else -0.68)).normalized(),
                                b_wid * 0.94, b_len * 0.86, canopy_ctr,
                                arch_pts=cedar_curtain, ridge=0.14, ao=ao_t * 0.86,
                                var_seed=rng.random(), sss=0.82, mat_idx=1)
            # 3. Opposite-angled drooping flank spray for complete 360° lush volume (zero thin edge-on gaps!)
            if ti < 9:
                tb.add_arched_frond(p0 + rad * (b_len * 0.34) + Vector((0.0, 0.0, -0.14)),
                                    (rad * 0.76 - tang * (0.42 if k % 2 == 0 else -0.42) + Vector((0.0, 0.0, -0.26))).normalized(),
                                    (Vector((0.0, 0.0, 0.75)) - tang * (0.65 if k % 2 == 0 else -0.65)).normalized(),
                                    b_wid * 0.82, b_len * 0.74, canopy_ctr,
                                    arch_pts=cedar_curtain, ridge=0.12, ao=min(1.0, ao_t * 0.94),
                                    var_seed=rng.random(), sss=0.88, mat_idx=1)

    # Graceful tapered cedar cathedral spire peak (z=12.6..14.0m)
    for k in range(6):
        a = math.tau * k / 6.0 + 0.2
        tb.add_arched_frond(Vector((0.0, 0.0, 12.60)),
                            Vector((math.cos(a) * 0.42, math.sin(a) * 0.42, 0.90)).normalized(),
                            Vector((0.0, 0.0, 1.0)), 0.74, 1.30, canopy_ctr,
                            arch_pts=cedar_spire, ridge=0.14, ao=0.98, var_seed=rng.random(), sss=0.94, mat_idx=1)
    for k in range(4):
        a = math.tau * k / 4.0
        tb.add_arched_frond(Vector((0.0, 0.0, 13.10)),
                            Vector((math.cos(a) * 0.16, math.sin(a) * 0.16, 0.985)).normalized(),
                            Vector((-math.sin(a), math.cos(a), 0.0)), 0.44, 0.95, canopy_ctr,
                            arch_pts=cedar_spire, ridge=0.12, ao=1.0, var_seed=rng.random(), sss=0.95, mat_idx=1)

    return tb.finish(14.0, [m_bark, m_fol], normal_blend=0.74)


def build_bigleaf_maple(m_bark, m_fol):
    """3. PNW_BigleafMaple (11.0 m): continuous overarching multi-tiered Portland Bigleaf Maple canopy!"""
    rng = random.Random(15103)
    tb = BotanicalMeshBuilder("PNW_BigleafMaple")
    trunk = [
        (Vector((0.00, 0.00, 0.00)), 0.36),
        (Vector((0.03, -0.02, 0.70)), 0.29),
        (Vector((0.08, -0.04, 1.85)), 0.25),
        (Vector((0.04, 0.02, 3.05)), 0.22),
    ]
    tb.add_branch(trunk, segs=9, mat_idx=0, v_scale=0.38, root_flare=True,
                  flare_lobes=5, flare_amp=0.42, flare_phase=0.6, ao_base=0.68)

    sub_crowns = []  # (center, rx, rz, n_cards, card_size, ao, flutter)
    # 6 sturdy gnarled spreading primary limbs spanning lower & mid crown smoothly (z=4.2..7.8m!)
    for i in range(6):
        ang = math.tau * i / 6.0 + rng.uniform(-0.18, 0.18)
        pitch = rng.uniform(0.68, 0.92)
        l1 = rng.uniform(2.15, 2.65)
        p0 = Vector((0.03, 0.01, 2.65 + (i % 3) * 0.26))
        d1 = Vector((math.cos(ang) * math.cos(pitch), math.sin(ang) * math.cos(pitch), math.sin(pitch)))
        pm = p0 + d1 * (l1 * 0.50) + Vector((math.sin(ang) * rng.uniform(-0.18, 0.18), -math.cos(ang) * rng.uniform(-0.18, 0.18), 0.12))
        p1 = p0 + d1 * l1
        tb.add_branch([(p0, 0.145), (pm, 0.105), (p1, 0.072)], segs=6, mat_idx=0, v_scale=0.48, ao_base=0.68)
        sub_crowns.append((p1 + Vector((0, 0, 0.35)), 1.25, 1.10, 22, 1.48, 0.80, 0.64))

        for s_idx, s_off in enumerate((-0.48, 0.48)):
            sang = ang + s_off + rng.uniform(-0.14, 0.14)
            # Alternate lower spreading & upper ascending forks so the canopy forms one lush continuous dome!
            sp = rng.uniform(0.32, 0.58) if (s_idx + i) % 2 == 0 else rng.uniform(0.68, 0.96)
            l2 = rng.uniform(1.30, 1.75)
            d2 = Vector((math.cos(sang) * math.cos(sp), math.sin(sang) * math.cos(sp), math.sin(sp)))
            p2 = p1 + d2 * l2
            tb.add_branch([(p1, 0.068), (p1.lerp(p2, 0.52) + Vector((0, 0, 0.12)), 0.042), (p2, 0.018)],
                          segs=5, mat_idx=0, v_scale=0.58, ao_base=0.74)
            sub_crowns.append((p2 + Vector((0, 0, 0.28)), 1.32, 1.15, 24, 1.52, 0.88, 0.85))

    # Central ascending crown leader + mid-crown bridge boughs (z=5.6..8.2m -> ZERO gap!) + upper sunlit dome!
    lead = [
        (Vector((0.04, 0.02, 3.00)), 0.165),
        (Vector((-0.05, 0.08, 5.20)), 0.125),
        (Vector((0.03, 0.02, 7.20)), 0.075),
        (Vector((0.00, 0.00, 9.00)), 0.026),
    ]
    tb.add_branch(lead, segs=6, mat_idx=0, v_scale=0.45, ao_base=0.70)
    # Mid-crown bridge lobes filling z=5.8..7.8m seamlessly!
    for k in range(5):
        ka = math.tau * k / 5.0 + 0.30
        p_mid_c = Vector((math.cos(ka) * 1.65, math.sin(ka) * 1.65, 6.75 + (k % 2) * 0.55))
        tb.add_branch([(Vector((-0.02, 0.05, 5.30)), 0.078), (p_mid_c, 0.024)], segs=5, mat_idx=0, v_scale=0.55, ao_base=0.74)
        sub_crowns.append((p_mid_c + Vector((0, 0, 0.35)), 1.48, 1.25, 26, 1.54, 0.90, 0.82))
    # Upper crown lobes (z=8.4..10.6m)
    for k in range(4):
        ka = k * math.pi * 0.5 + 0.52
        pt = Vector((math.cos(ka) * 1.38, math.sin(ka) * 1.38, 8.45 + (k % 2) * 0.35))
        tb.add_branch([(Vector((0.02, 0.02, 7.05)), 0.062), (pt, 0.022)], segs=5, mat_idx=0, v_scale=0.55, ao_base=0.76)
        sub_crowns.append((pt + Vector((0, 0, 0.50)), 1.45, 1.15, 26, 1.50, 0.96, 0.92))
    sub_crowns.append((Vector((0.0, 0.0, 9.65)), 1.55, 1.08, 30, 1.48, 1.00, 1.00))

    tree_ctr = Vector((0.0, 0.0, 6.4))
    for (pc, rx, rz, nc, cs, ao, fl) in sub_crowns:
        for i in range(nc):
            u = (i + 0.5) / float(nc)
            phi = math.acos(1.0 - 2.0 * u)
            theta = i * 2.399963 + rng.uniform(-0.22, 0.22)
            shell = rng.uniform(0.30, 1.00)
            off = Vector((math.sin(phi) * math.cos(theta) * rx * shell,
                          math.sin(phi) * math.sin(theta) * rx * shell,
                          math.cos(phi) * rz * shell))
            pos = pc + off
            out_v = (pos - tree_ctr).normalized() if (pos - tree_ctr).length > 1e-4 else Vector((0, 0, 1))
            fwd = (out_v + Vector((rng.uniform(-0.4, 0.4), rng.uniform(-0.4, 0.4), rng.uniform(-0.25, 0.45)))).normalized()
            up_h = Vector((rng.uniform(-0.35, 0.35), rng.uniform(-0.35, 0.35), 1.0)).normalized()
            sc = cs * rng.uniform(0.82, 1.16)
            tb.add_cupped_cluster(pos, fwd, up_h, sc, sc * rng.uniform(0.90, 1.10), tree_ctr,
                                  cup_depth=0.26, ao=ao * (0.82 + 0.18 * shell),
                                  flutter_base=fl * (0.55 + 0.45 * shell), var_seed=rng.random(),
                                  sss=0.90, mat_idx=1)

    return tb.finish(11.0, [m_bark, m_fol], normal_blend=0.72)


def build_cherry_blossom_tuned(m_bark, m_fol):
    """4. PNW_CherryBlossom_Tuned (7.5 m): airy romantic blush-pink cherry umbrella, ZERO chunky flat cards!"""
    rng = random.Random(15104)
    tb = BotanicalMeshBuilder("PNW_CherryBlossom_Tuned")
    trunk = [
        (Vector((0.00, 0.00, 0.00)), 0.24),
        (Vector((0.02, -0.02, 0.55)), 0.19),
        (Vector((0.04, -0.02, 1.35)), 0.17),
        (Vector((0.01, 0.01, 2.05)), 0.15),
    ]
    tb.add_branch(trunk, segs=8, mat_idx=0, v_scale=0.44, root_flare=True,
                  flare_lobes=5, flare_amp=0.30, flare_phase=0.3, ao_base=0.72)

    clouds = []
    # 6 graceful ascending vase limbs arching out to a refined ~3.0m crown radius
    for i in range(6):
        ang = math.tau * i / 6.0 + rng.uniform(-0.16, 0.16)
        rad = Vector((math.cos(ang), math.sin(ang), 0.0))
        tang = Vector((-math.sin(ang), math.cos(ang), 0.0))
        p0 = Vector((0.01, 0.01, 1.78 + (i % 3) * 0.18))
        pa = p0 + rad * 0.72 + tang * rng.uniform(-0.14, 0.14) + Vector((0, 0, 1.25))
        pb = pa + rad * 0.96 + tang * rng.uniform(-0.14, 0.14) + Vector((0, 0, 1.15))
        pc = pb + rad * 0.68 + Vector((0, 0, 0.42))
        tb.add_branch([(p0, 0.11), (pa, 0.078), (pb, 0.052), (pc, 0.024)], segs=5, mat_idx=0, v_scale=0.55, ao_base=0.72)
        clouds.append((pa.lerp(pb, 0.65) + Vector((0, 0, 0.15)), 0.92, 0.72, 20, 1.02, 0.84, 0.68))
        clouds.append((pc + rad * 0.16, 0.98, 0.76, 26, 1.06, 0.92, 0.90))

        for s_off in (-0.48, 0.48):
            sang = ang + s_off + rng.uniform(-0.12, 0.12)
            sd = Vector((math.cos(sang), math.sin(sang), 0.0))
            sp0 = pa.lerp(pb, rng.uniform(0.45, 0.85))
            sp1 = sp0 + sd * 0.68 + Vector((0, 0, 0.62))
            sp2 = sp1 + sd * 0.56 + Vector((0, 0, 0.12))
            tb.add_branch([(sp0, 0.044), (sp1, 0.026), (sp2, 0.012)], segs=4, mat_idx=0, v_scale=0.62, ao_base=0.78)
            clouds.append((sp2 + Vector((0, 0, 0.08)), 0.94, 0.72, 24, 1.00, 0.92, 0.88))

    # Central sunlit cherry dome crown (~7.5m)
    for k in range(3):
        ka = k * math.tau / 3.0 + 0.5
        kd = Vector((math.cos(ka), math.sin(ka), 0.0))
        cp0 = Vector((0.01, 0.01, 2.00))
        cp1 = cp0 + kd * 0.44 + Vector((0, 0, 2.05))
        cp2 = cp1 + kd * 0.60 + Vector((0, 0, 1.80))
        tb.add_branch([(cp0, 0.082), (cp1, 0.052), (cp2, 0.022)], segs=5, mat_idx=0, v_scale=0.52, ao_base=0.76)
        clouds.append((cp2 + Vector((0, 0, 0.32)), 1.05, 0.78, 28, 1.04, 0.96, 0.94))
    clouds.append((Vector((0.0, 0.0, 6.72)), 1.12, 0.76, 30, 1.04, 1.00, 1.00))

    tree_ctr = Vector((0.0, 0.0, 4.55))
    for (pc, rx, rz, nc, cs, ao, fl) in clouds:
        for i in range(nc):
            u = (i + 0.5) / float(nc)
            phi = math.acos(1.0 - 2.0 * u)
            theta = i * 2.399963 + rng.uniform(-0.22, 0.22)
            shell = rng.uniform(0.30, 1.00)
            off = Vector((math.sin(phi) * math.cos(theta) * rx * shell,
                          math.sin(phi) * math.sin(theta) * rx * shell,
                          math.cos(phi) * rz * shell))
            pos = pc + off
            out_v = (pos - tree_ctr).normalized() if (pos - tree_ctr).length > 1e-4 else Vector((0, 0, 1))
            fwd = (out_v + Vector((rng.uniform(-0.35, 0.35), rng.uniform(-0.35, 0.35), rng.uniform(-0.2, 0.4)))).normalized()
            up_h = Vector((rng.uniform(-0.35, 0.35), rng.uniform(-0.35, 0.35), 1.0)).normalized()
            sc = cs * rng.uniform(0.76, 1.12)
            tb.add_cupped_cluster(pos, fwd, up_h, sc, sc * rng.uniform(0.88, 1.10), tree_ctr,
                                  cup_depth=0.28, ao=ao * (0.82 + 0.18 * shell),
                                  flutter_base=fl * (0.55 + 0.45 * shell), var_seed=rng.random(),
                                  sss=0.82, mat_idx=1)

    return tb.finish(7.5, [m_bark, m_fol], normal_blend=0.80)


def build_sword_fern_cluster(m_fern):
    """5. PNW_SwordFern_Cluster (0.82 m tall, 1.65 m wide): 14 lush arching curved feathery pinna fronds!"""
    rng = random.Random(15105)
    tb = BotanicalMeshBuilder("PNW_SwordFern_Cluster")
    ctr = Vector((0.0, 0.0, 0.20))

    # Inner upright whorl: 6 steeper arching young fronds
    inner_arch = ((0.0, 0.68, 0.00, 0.05), (0.36, 1.06, 0.24, 0.38),
                  (0.72, 0.94, 0.14, 0.78), (1.0, 0.56, -0.10, 1.00))
    for k in range(6):
        ang = math.tau * k / 6.0 + rng.uniform(-0.18, 0.18)
        pitch = rng.uniform(0.88, 1.12)
        fwd = Vector((math.cos(ang) * math.cos(pitch), math.sin(ang) * math.cos(pitch), math.sin(pitch)))
        up_h = Vector((-math.cos(ang) * 0.4, -math.sin(ang) * 0.4, 0.92)).normalized()
        orig = Vector((math.cos(ang) * 0.04, math.sin(ang) * 0.04, 0.02))
        tb.add_arched_frond(orig, fwd, up_h, rng.uniform(0.24, 0.28), rng.uniform(0.70, 0.84),
                            ctr, arch_pts=inner_arch, ridge=0.14, ao=0.88,
                            var_seed=rng.random(), sss=0.94, mat_idx=0)

    # Outer sweeping fountain whorl: 8 grand arching coastal sword fern fronds (total = 14 fronds!)
    outer_arch = ((0.0, 0.70, 0.00, 0.04), (0.34, 1.08, 0.28, 0.38),
                  (0.68, 0.96, 0.12, 0.76), (1.0, 0.54, -0.24, 1.00))
    for k in range(8):
        ang = math.tau * k / 8.0 + 0.36 + rng.uniform(-0.14, 0.14)
        pitch = rng.uniform(0.46, 0.68)
        fwd = Vector((math.cos(ang) * math.cos(pitch), math.sin(ang) * math.cos(pitch), math.sin(pitch)))
        up_h = Vector((-math.cos(ang) * 0.25, -math.sin(ang) * 0.25, 0.96)).normalized()
        orig = Vector((math.cos(ang) * 0.05, math.sin(ang) * 0.05, 0.01))
        tb.add_arched_frond(orig, fwd, up_h, rng.uniform(0.26, 0.32), rng.uniform(0.76, 0.90),
                            ctr, arch_pts=outer_arch, ridge=0.16, ao=0.84 + 0.12 * (k % 2),
                            var_seed=rng.random(), sss=0.92, mat_idx=0)

    return tb.finish(0.82, [m_fern], normal_blend=0.68)


def build_salal_rhododendron_bush(m_sr):
    """6. PNW_Salal_Rhododendron_Bush (1.30 m tall, 1.60 m wide): lush glossy PNW shrub + magenta/coral trusses!"""
    rng = random.Random(15106)
    tb = BotanicalMeshBuilder("PNW_Salal_Rhododendron_Bush")
    dome_ctr = Vector((0.0, 0.0, 0.58))

    # UV regions matching generate_salal_rhododendron_atlas():
    # (Remember: UV.v=0 is bottom of PNG, UV.v=1 is top of PNG!)
    uv_rhodie_leaf = (0.01, 0.02, 0.55, 0.98)
    uv_flower_truss = (0.59, 0.48, 0.99, 0.98)
    uv_salal_shoot = (0.59, 0.01, 0.99, 0.43)

    # Layer 1: Dense lower salal skirt hugging ground (12 outward-leaning cupped clusters)
    for k in range(12):
        ang = math.tau * k / 12.0 + rng.uniform(-0.18, 0.18)
        r = rng.uniform(0.32, 0.56)
        pos = Vector((math.cos(ang) * r, math.sin(ang) * r, rng.uniform(0.20, 0.42)))
        fwd = Vector((math.cos(ang), math.sin(ang), rng.uniform(0.05, 0.35))).normalized()
        up_h = Vector((rng.uniform(-0.25, 0.25), rng.uniform(-0.25, 0.25), 1.0)).normalized()
        sc = rng.uniform(0.56, 0.72)
        tb.add_cupped_cluster(pos, fwd, up_h, sc, sc, dome_ctr, cup_depth=0.28,
                              uv_rect=uv_salal_shoot, ao=0.76, flutter_base=0.42,
                              var_seed=rng.random(), sss=0.86, mat_idx=0)

    # Layer 2: Lush mid & upper broad-leaf glossy rhododendron dome (28 overlapping curved rosettes)
    for i in range(28):
        u = (i + 0.5) / 28.0
        phi = math.acos(1.0 - 1.55 * u)  # Upper 78% hemisphere
        theta = i * 2.399963 + rng.uniform(-0.20, 0.20)
        rad = rng.uniform(0.36, 0.68)
        pos = Vector((math.sin(phi) * math.cos(theta) * rad,
                      math.sin(phi) * math.sin(theta) * rad,
                      0.52 + math.cos(phi) * 0.52 * rng.uniform(0.82, 1.08)))
        pos.z = max(pos.z, 0.24)
        out_v = (pos - dome_ctr).normalized()
        fwd = (out_v + Vector((rng.uniform(-0.35, 0.35), rng.uniform(-0.35, 0.35), 0.25))).normalized()
        up_h = Vector((rng.uniform(-0.3, 0.3), rng.uniform(-0.3, 0.3), 1.0)).normalized()
        sc = rng.uniform(0.56, 0.78)
        tb.add_cupped_cluster(pos, fwd, up_h, sc, sc * 0.95, dome_ctr, cup_depth=0.28,
                              uv_rect=uv_rhodie_leaf, ao=0.78 + 0.20 * (pos.z / 1.15),
                              flutter_base=0.58, var_seed=rng.random(), sss=0.84, mat_idx=0)

    # Layer 3: 9 sculptural 3D deep magenta/coral rhododendron flower trusses crowning the shrub!
    for k in range(9):
        ang = math.tau * k / 9.0 + rng.uniform(-0.22, 0.22)
        if k == 0:
            pos = Vector((rng.uniform(-0.12, 0.12), rng.uniform(-0.12, 0.12), 1.12))
        else:
            r = rng.uniform(0.34, 0.62)
            pos = Vector((math.cos(ang) * r, math.sin(ang) * r, rng.uniform(0.68, 1.04)))
        tb.add_crossed_bloom_truss(pos, dome_ctr, rng.uniform(0.28, 0.38), uv_flower_truss, rng,
                                   ao=0.96, flutter=0.72, mat_idx=0)

    return tb.finish(1.30, [m_sr], normal_blend=0.70)


def build_hydrangea_hedge(m_hyd):
    """7. PNW_Hydrangea_Hedge (1.00 m tall, 1.50 m wide): Portland yard boxwood/hydrangea hedge + lavender mopheads!"""
    rng = random.Random(15107)
    tb = BotanicalMeshBuilder("PNW_Hydrangea_Hedge")
    dome_ctr = Vector((0.0, 0.0, 0.44))

    uv_hyd_leaf = (0.01, 0.02, 0.55, 0.98)
    uv_mophead = (0.59, 0.44, 0.99, 0.98)
    uv_boxwood = (0.59, 0.01, 0.99, 0.39)

    # Slightly elongated front-yard hedge proportions (width X = 1.48 m, depth Y = 1.05 m, height = 1.00 m)
    # Base boxwood density skirt (12 clusters)
    for k in range(12):
        ang = math.tau * k / 12.0 + rng.uniform(-0.15, 0.15)
        pos = Vector((math.cos(ang) * 0.56, math.sin(ang) * 0.38, rng.uniform(0.18, 0.34)))
        fwd = Vector((math.cos(ang), math.sin(ang), 0.22)).normalized()
        sc = rng.uniform(0.48, 0.62)
        tb.add_cupped_cluster(pos, fwd, Vector((0, 0, 1)), sc, sc, dome_ctr, cup_depth=0.26,
                              uv_rect=uv_boxwood, ao=0.76, flutter_base=0.38,
                              var_seed=rng.random(), sss=0.84, mat_idx=0)

    # Lush serrated hydrangea foliage body (24 clusters)
    for i in range(24):
        u = (i + 0.5) / 24.0
        phi = math.acos(1.0 - 1.50 * u)
        theta = i * 2.399963 + rng.uniform(-0.18, 0.18)
        pos = Vector((math.sin(phi) * math.cos(theta) * 0.64 * rng.uniform(0.75, 1.02),
                      math.sin(phi) * math.sin(theta) * 0.44 * rng.uniform(0.75, 1.02),
                      0.40 + math.cos(phi) * 0.42 * rng.uniform(0.84, 1.06)))
        pos.z = max(pos.z, 0.20)
        out_v = (pos - dome_ctr).normalized()
        fwd = (out_v + Vector((rng.uniform(-0.3, 0.3), rng.uniform(-0.3, 0.3), 0.25))).normalized()
        sc = rng.uniform(0.48, 0.66)
        tb.add_cupped_cluster(pos, fwd, Vector((0, 0, 1)), sc, sc, dome_ctr, cup_depth=0.26,
                              uv_rect=uv_hyd_leaf, ao=0.80 + 0.18 * (pos.z / 0.90),
                              flutter_base=0.52, var_seed=rng.random(), sss=0.86, mat_idx=0)

    # 10 sumptuous 3D lavender/periwinkle-blue hydrangea mophead flower globes!
    mop_pts = [
        (-0.50, 0.14, 0.72), (-0.28, -0.22, 0.78), (-0.18, 0.24, 0.82),
        (0.00, 0.00, 0.88),  (0.22, -0.20, 0.80),  (0.24, 0.24, 0.78),
        (0.50, -0.10, 0.72), (0.46, 0.18, 0.68),   (-0.46, -0.18, 0.68),
        (0.02, -0.30, 0.64),
    ]
    for (mx, my, mz) in mop_pts:
        pos = Vector((mx + rng.uniform(-0.05, 0.05), my + rng.uniform(-0.04, 0.04), mz + rng.uniform(-0.04, 0.04)))
        tb.add_crossed_bloom_truss(pos, dome_ctr, rng.uniform(0.24, 0.31), uv_mophead, rng,
                                   ao=0.95, flutter=0.68, mat_idx=0)

    return tb.finish(1.00, [m_hyd], normal_blend=0.72)


def build_wild_grass_clump(m_grass):
    """8. PNW_WildGrass_Clump (0.48 m tall, 0.88 m wide): 14 curved arched multi-blade meadow tufts!"""
    rng = random.Random(15108)
    tb = BotanicalMeshBuilder("PNW_WildGrass_Clump")
    ctr = Vector((0.0, 0.0, 0.08))

    # 14 curved 2-segment arched grass-tuft blades arranged in an organic radial meadow clump (112 tris!)
    # Ultra-fast for 8,000+ MultiMesh instances while looking 100% volumetric & lush from every angle!
    arch_tall = ((0.0, 0.88, 0.00, 0.00), (0.52, 1.00, 0.12, 0.48), (1.0, 0.78, -0.18, 1.00))
    uv_slices = ((0.00, 0.00, 0.48, 1.00), (0.26, 0.00, 0.74, 1.00), (0.52, 0.00, 1.00, 1.00))
    for k in range(14):
        ang = math.tau * k / 14.0 + rng.uniform(-0.22, 0.22)
        is_inner = (k < 5)
        rad = rng.uniform(0.02, 0.14) if is_inner else rng.uniform(0.14, 0.34)
        ox, oy = math.cos(ang) * rad, math.sin(ang) * rad
        pitch = rng.uniform(1.10, 1.38) if is_inner else rng.uniform(0.72, 1.12)
        fwd = Vector((math.cos(ang) * math.cos(pitch), math.sin(ang) * math.cos(pitch), math.sin(pitch))).normalized()
        up_h = Vector((-math.cos(ang) * 0.5, -math.sin(ang) * 0.5, 0.86)).normalized()
        length = rng.uniform(0.42, 0.54) if is_inner else rng.uniform(0.32, 0.46)
        width = rng.uniform(0.24, 0.34)
        tb.add_arched_frond(Vector((ox, oy, 0.0)), fwd, up_h, width, length, ctr,
                            arch_pts=arch_tall, ridge=0.12, uv_rect=uv_slices[k % 3],
                            ao=0.80 + 0.16 * (1.0 if is_inner else 0.5),
                            var_seed=rng.random(), sss=0.94, mat_idx=0)

    return tb.finish(0.48, [m_grass], normal_blend=0.78)


# =============================================================================
# 7. OFFLINE BLENDER PREVIEW RENDERER & STRICT GLB VERIFICATION
# =============================================================================

def render_preview_sheets(objs):
    """Render two crisp studio showcase sheets (4 Hero Trees + 4 Understory Plants) to /tmp/v15c4_previews."""
    PREVIEW_DIR.mkdir(parents=True, exist_ok=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 24
    scene.cycles.use_denoising = True
    scene.cycles.transparent_max_bounces = 12
    scene.render.resolution_x = 1280
    scene.render.resolution_y = 720
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "AgX"

    # Soft PNW daylight world + warm golden sun
    world = bpy.data.worlds.new("PNW_Preview_World")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.34, 0.48, 0.64, 1.0)
        bg.inputs[1].default_value = 0.85

    sun_d = bpy.data.lights.new("PNW_Sun", type="SUN")
    sun_d.energy = 3.2
    sun_d.color = (1.0, 0.94, 0.84)
    sun_o = bpy.data.objects.new("PNW_Sun", sun_d)
    sun_o.rotation_euler = (math.radians(48), math.radians(-12), math.radians(38))
    scene.collection.objects.link(sun_o)

    # Subtle ground plane
    bpy.ops.mesh.primitive_plane_add(size=120.0, location=(0.0, 0.0, -0.01))
    gnd = bpy.context.active_object
    gm = bpy.data.materials.new("Preview_Ground")
    gm.use_nodes = True
    gm.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.14, 0.20, 0.10, 1.0)
    gm.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.92
    gnd.data.materials.append(gm)

    cam_d = bpy.data.cameras.new("Preview_Cam")
    cam_d.lens = 42.0
    cam_o = bpy.data.objects.new("Preview_Cam", cam_d)
    scene.collection.objects.link(cam_o)
    scene.camera = cam_o

    def aim(cam, pos, target):
        cam.location = Vector(pos)
        direction = Vector(target) - Vector(pos)
        cam.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()

    # Arrange 4 Hero Trees in a clean lineup for Sheet 1
    orig_locs = [o.location.copy() for o in objs]
    tree_xs = (-10.5, -3.5, 3.8, 10.2)
    for i, o in enumerate(objs):
        if i < 4:
            o.hide_render = False
            o.location = Vector((tree_xs[i], 0.0, 0.0))
        else:
            o.hide_render = True
    aim(cam_o, (0.0, -32.0, 8.2), (0.0, 0.0, 7.2))
    scene.render.filepath = str(PREVIEW_DIR / "sheet1_hero_trees.png")
    bpy.ops.render.render(write_still=True)

    # Arrange 4 Understory Plants in a wide clean close-up lineup for Sheet 2 (all 4 fully visible!)
    under_xs = (-2.95, -0.95, 1.15, 2.90)
    for i, o in enumerate(objs):
        if i >= 4:
            o.hide_render = False
            o.location = Vector((under_xs[i - 4], 0.0, 0.0))
        else:
            o.hide_render = True
    aim(cam_o, (0.0, -7.8, 2.10), (0.0, 0.0, 0.48))
    scene.render.filepath = str(PREVIEW_DIR / "sheet2_understory.png")
    bpy.ops.render.render(write_still=True)

    # Restore locations & clean temporary preview objects
    for o, loc in zip(objs, orig_locs):
        o.location = loc
        o.hide_render = False
    for tmp in (sun_o, gnd, cam_o):
        bpy.data.objects.remove(tmp, do_unlink=True)


def verify_glb(path: Path):
    raw = path.read_bytes()
    chunk0_len = struct.unpack("<I", raw[12:16])[0]
    doc = json.loads(raw[20:20 + chunk0_len])
    blob = raw[20 + chunk0_len + 8:]

    ok = True
    total_tris = 0
    print("\n=== VERIFYING v15_pnw_foliage_kit.glb ===", flush=True)
    for node in doc["nodes"]:
        if "mesh" not in node:
            continue
        mesh = doc["meshes"][node["mesh"]]
        acc = [doc["accessors"][p["attributes"]["POSITION"]] for p in mesh["primitives"]]
        tris = sum(doc["accessors"][p["indices"]]["count"] // 3 for p in mesh["primitives"])
        lo = [min(a["min"][i] for a in acc) for i in range(3)]
        hi = [max(a["max"][i] for a in acc) for i in range(3)]
        total_tris += tris
        has_vcol = all("COLOR_0" in p["attributes"] for p in mesh["primitives"])
        has_uv2 = all("TEXCOORD_1" in p["attributes"] for p in mesh["primitives"])
        grounded = abs(lo[1]) < 0.002
        clean_xf = not any(k in node for k in ("translation", "rotation", "scale"))
        ok &= grounded and clean_xf and has_vcol and has_uv2
        mats = [doc["materials"][p["material"]]["name"] for p in mesh["primitives"]]
        print(
            f"  {node['name']:28s} | {tris:5d} tris | min_y={lo[1]:+.4f} | "
            f"size {hi[0]-lo[0]:.2f}x{hi[1]-lo[1]:.2f}x{hi[2]-lo[2]:.2f}m | "
            f"vcol={has_vcol} uv2={has_uv2} | {mats}",
            flush=True,
        )

    print("\n  Embedded PNG texture audit (MUST be image/png & max RGB >= 200):", flush=True)
    for i, im in enumerate(doc.get("images", [])):
        bv = doc["bufferViews"][im["bufferView"]]
        offset = bv.get("byteOffset", 0)
        png_bytes = blob[offset:offset + bv["byteLength"]]
        chk_p = TMP_DIR / f"verify_{i}.png"
        chk_p.write_bytes(png_bytes)
        img = bpy.data.images.load(str(chk_p))
        img.colorspace_settings.name = "Non-Color"
        px = np.empty(len(img.pixels), dtype=np.float32)
        img.pixels.foreach_get(px)
        rgb = px.reshape(-1, 4)[:, :3]
        max_rgb = int(round(float(rgb.max()) * 255.0))
        max_ch = [int(round(float(rgb[:, c].max()) * 255.0)) for c in range(3)]
        w, h = img.size
        bpy.data.images.remove(img)
        mime = im.get("mimeType", "?")
        is_cherry_alb = "cherry_blossom_tuned_albedo" in im.get("name", "").lower()
        cherry_ok = True
        if is_cherry_alb:
            # Strict cherry blossom HDR cap check: <= (0.86, 0.64, 0.72) -> (220, 164, 184)
            cherry_ok = (max_ch[0] <= 220 and max_ch[1] <= 165 and max_ch[2] <= 185)
        img_ok = (mime == "image/png" and max_rgb >= 200 and cherry_ok)
        ok &= img_ok
        tag = "PASS" if img_ok else "FAIL"
        print(
            f"  [{tag}] {im.get('name', f'img_{i}'):36s} {mime} {w}x{h} maxRGB={max_rgb} (R={max_ch[0]} G={max_ch[1]} B={max_ch[2]})",
            flush=True,
        )

    print(f"\n  TOTAL TRIS: {total_tris} / {TRI_BUDGET} | SIZE: {len(raw) / 1e6:.2f} MB", flush=True)
    if not ok or total_tris > TRI_BUDGET:
        raise SystemExit(f"FAILED verification! ok={ok}, total_tris={total_tris}")
    print("  ALL 8 ARCHETYPES & EMBEDDED PNGs PASSED STRICT VERIFICATION!", flush=True)


def main():
    t0 = time.time()
    shutil.rmtree(TMP_DIR, ignore_errors=True)
    TMP_DIR.mkdir(parents=True, exist_ok=True)
    OUT_GLB.parent.mkdir(parents=True, exist_ok=True)
    clear_scene()

    print("=== 1. Synthesizing 1024x1024 PBR PNW Bark & Botanical Foliage PNGs in /tmp/v15c4_foliage ===", flush=True)
    # Bark PBR sets
    fir_bark = make_bark_set("fir_bark", TMP_DIR, 1511, (0.36, 0.25, 0.17), (0.14, 0.09, 0.06), (0.16, 0.28, 0.10), 28, 6, 0.42)
    cedar_bark = make_bark_set("cedar_bark", TMP_DIR, 1512, (0.44, 0.23, 0.14), (0.18, 0.09, 0.05), (0.17, 0.30, 0.10), 42, 5, 0.44)
    maple_bark = make_bark_set("maple_bark", TMP_DIR, 1513, (0.38, 0.35, 0.30), (0.17, 0.15, 0.12), (0.20, 0.34, 0.14), 22, 8, 0.48)
    cherry_bark = make_bark_set("cherry_bark", TMP_DIR, 1514, (0.32, 0.17, 0.14), (0.16, 0.08, 0.07), (0.20, 0.26, 0.14), 12, 16, 0.12, lenticels=True)

    # Foliage PBR sets
    fir_fol = generate_douglas_fir_foliage(TMP_DIR)
    cedar_fol = generate_red_cedar_foliage(TMP_DIR)
    maple_fol = generate_bigleaf_maple_foliage(TMP_DIR)
    cherry_fol = generate_cherry_blossom_tuned(TMP_DIR)
    fern_fol = generate_sword_fern_texture(TMP_DIR)
    sr_fol = generate_salal_rhododendron_atlas(TMP_DIR)
    hyd_fol = generate_hydrangea_hedge_atlas(TMP_DIR)
    grass_fol = generate_wild_grass_clover_atlas(TMP_DIR)

    print(f"  Textures generated in {time.time() - t0:.1f}s. Packing Blender PBR materials...", flush=True)

    m_fir_bark = make_pbr_material("Mat_V15_Bark_DouglasFir", *fir_bark[:3], alpha_clip=False, roughness=0.90, tint=fir_bark[3])
    m_cedar_bark = make_pbr_material("Mat_V15_Bark_RedCedar", *cedar_bark[:3], alpha_clip=False, roughness=0.90, tint=cedar_bark[3])
    m_maple_bark = make_pbr_material("Mat_V15_Bark_BigleafMaple", *maple_bark[:3], alpha_clip=False, roughness=0.88, tint=maple_bark[3])
    m_cherry_bark = make_pbr_material("Mat_V15_Bark_Cherry", *cherry_bark[:3], alpha_clip=False, roughness=0.78, tint=cherry_bark[3])

    m_fir_fol = make_pbr_material("Mat_V15_Foliage_DouglasFir", *fir_fol[:3], alpha_clip=True, roughness=0.78, tint=fir_fol[3])
    m_cedar_fol = make_pbr_material("Mat_V15_Foliage_RedCedar", *cedar_fol[:3], alpha_clip=True, roughness=0.76, tint=cedar_fol[3])
    m_maple_fol = make_pbr_material("Mat_V15_Foliage_BigleafMaple", *maple_fol[:3], alpha_clip=True, roughness=0.74, tint=maple_fol[3])
    m_cherry_fol = make_pbr_material("Mat_V15_Foliage_CherryBlossom", *cherry_fol[:3], alpha_clip=True, roughness=0.86, tint=cherry_fol[3])
    m_fern = make_pbr_material("Mat_V15_Foliage_SwordFern", *fern_fol[:3], alpha_clip=True, roughness=0.66, tint=fern_fol[3])
    m_sr = make_pbr_material("Mat_V15_Foliage_SalalRhodie", *sr_fol[:3], alpha_clip=True, roughness=0.64, tint=sr_fol[3])
    m_hyd = make_pbr_material("Mat_V15_Foliage_HydrangeaHedge", *hyd_fol[:3], alpha_clip=True, roughness=0.72, tint=hyd_fol[3])
    m_grass = make_pbr_material("Mat_V15_Foliage_WildGrass", *grass_fol[:3], alpha_clip=True, roughness=0.74, tint=grass_fol[3])

    print("=== 2. Sculpting 8 Far-Cry PNW Botanical Archetypes ===", flush=True)
    built = [
        build_douglas_fir_hero(m_fir_bark, m_fir_fol),
        build_western_red_cedar(m_cedar_bark, m_cedar_fol),
        build_bigleaf_maple(m_maple_bark, m_maple_fol),
        build_cherry_blossom_tuned(m_cherry_bark, m_cherry_fol),
        build_sword_fern_cluster(m_fern),
        build_salal_rhododendron_bush(m_sr),
        build_hydrangea_hedge(m_hyd),
        build_wild_grass_clump(m_grass),
    ]
    objs = [b[0] for b in built]
    for _o, st in built:
        print(f"  Built {st['name']:28s} | {st['tris']:5d} tris | H={st['max_z']:5.2f}m | R=({st['rx']:.2f}x{st['ry']:.2f}m)", flush=True)

    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)

    print(f"=== 3. Exporting {OUT_GLB} ===", flush=True)
    bpy.ops.export_scene.gltf(
        filepath=str(OUT_GLB),
        export_format="GLB",
        use_selection=True,
        export_apply=True,
        export_yup=True,
        export_normals=True,
        export_tangents=True,
        export_materials="EXPORT",
        export_vertex_color="ACTIVE",
        export_image_format="AUTO",
    )

    verify_glb(OUT_GLB)

    if RENDER_PREVIEWS:
        print("=== 4. Rendering Offline Cycles Studio Previews ===", flush=True)
        render_preview_sheets(objs)

    # Clean up /tmp/v15c4_foliage strictly!
    shutil.rmtree(TMP_DIR, ignore_errors=True)
    print(f"\n=== V15-C4 PNW Foliage Kit Complete in {time.time() - t0:.1f}s! ===", flush=True)


if __name__ == "__main__":
    main()
