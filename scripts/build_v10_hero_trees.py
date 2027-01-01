#!/usr/bin/env python3
"""
V10-F: AAA PHOTOREALISTIC PACIFIC NORTHWEST HERO TREE GENERATOR (Blender 5.3 + NumPy)

Generates 100% procedural, botanically accurate 1024x1024 PBR leaf-cluster & deeply furrowed
mossy Pacific Northwest bark PNG texture sets in:
    godot_sim/textures/v10_trees/

And exports 4 lush, multi-layered, wind-ready, custom-normal-blended PNW hero tree GLBs
(2,400–4,200 triangles each, exact min_y == 0.000, matching multimesh_world.gd height &
2-surface material conventions) to:
    godot_sim/assets_v4/v10_tree_douglas_fir.glb       (14.00 m nominal — Pseudotsuga menziesii)
    godot_sim/assets_v4/v10_tree_bigleaf_maple.glb     (10.50 m nominal — Acer macrophyllum)
    godot_sim/assets_v4/v10_tree_oregon_oak.glb        (10.00 m nominal — Quercus garryana)
    godot_sim/assets_v4/v10_tree_flowering_cherry.glb  ( 8.80 m nominal — Prunus serrulata)

Vertex Color Attribute (`Color` -> glTF `COLOR_0`) channels for `foliage_wind_sss.gdshader`:
    R = Baked canopy interior-to-exterior Ambient Occlusion (0.38..1.00)
    G = Wind flutter tip weight (0.00 trunk/stems -> 1.00 outer foliage tips)
    B = Per-cluster botanical hue/warmth seed (0.00..1.00)
    A = Backlit subsurface transmittance mask (0.55..1.00)

Run:
    /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 \
        --python /Users/anon/Documents/Station9FMA/scripts/build_v10_hero_trees.py
"""

import math
import random
import time
from pathlib import Path

import bpy
import bmesh
import numpy as np
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parent.parent
SIM_DIR = ROOT / "godot_sim"
OUT_ASSETS = SIM_DIR / "assets_v4"
OUT_TEX = SIM_DIR / "textures" / "v10_trees"
OUT_ASSETS.mkdir(parents=True, exist_ok=True)
OUT_TEX.mkdir(parents=True, exist_ok=True)

TEX_SIZE = 1024


# =============================================================================
# 1. PNG I/O, TILEABLE NOISE, NORMAL MAP GENERATION & 24-PASS RGB ALPHA-BLEED
# =============================================================================

def _clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def _save_png(arr: np.ndarray, filepath: Path, has_alpha: bool = True):
    """Save (H, W, 3|4) float32 [0..1] (row 0 = top of image) as exact raw PNG bytes via Blender."""
    h, w, c = arr.shape
    if c == 3:
        rgba = np.ones((h, w, 4), dtype=np.float32)
        rgba[..., :3] = arr
    else:
        rgba = arr
    flipped = np.flipud(np.clip(rgba, 0.0, 1.0)).astype(np.float32)
    img = bpy.data.images.new(filepath.stem, width=w, height=h, alpha=has_alpha, is_data=True)
    img.pixels.foreach_set(flipped.ravel())
    img.filepath_raw = str(filepath)
    img.file_format = "PNG"
    img.save()
    bpy.data.images.remove(img)


def _tile_noise(size: int, freq_x: int, freq_y: int, rng: np.random.Generator) -> np.ndarray:
    """Fast 100% seamless tileable bicubic/smoothstep value noise on (size, size)."""
    grid = rng.random((freq_y, freq_x), dtype=np.float32)
    ys = np.linspace(0.0, freq_y, size, endpoint=False, dtype=np.float32)
    xs = np.linspace(0.0, freq_x, size, endpoint=False, dtype=np.float32)
    y0 = np.floor(ys).astype(np.int32) % freq_y
    x0 = np.floor(xs).astype(np.int32) % freq_x
    y1 = (y0 + 1) % freq_y
    x1 = (x0 + 1) % freq_x
    fy = ys - np.floor(ys)
    fx = xs - np.floor(xs)
    sy = fy * fy * (3.0 - 2.0 * fy)
    sx = fx * fx * (3.0 - 2.0 * fx)
    c00 = grid[y0[:, None], x0[None, :]]
    c10 = grid[y0[:, None], x1[None, :]]
    c01 = grid[y1[:, None], x0[None, :]]
    c11 = grid[y1[:, None], x1[None, :]]
    top = c00 * (1.0 - sx[None, :]) + c10 * sx[None, :]
    bot = c01 * (1.0 - sx[None, :]) + c11 * sx[None, :]
    return top * (1.0 - sy[:, None]) + bot * sy[:, None]


def _tile_fbm(size: int, base_fx: int, base_fy: int, octaves: int, rng: np.random.Generator,
              persistence: float = 0.52) -> np.ndarray:
    acc = np.zeros((size, size), dtype=np.float32)
    amp = 1.0
    norm = 0.0
    fx, fy = base_fx, base_fy
    for _ in range(octaves):
        acc += amp * _tile_noise(size, min(fx, size // 2), min(fy, size // 2), rng)
        norm += amp
        amp *= persistence
        fx *= 2
        fy *= 2
    return acc / max(norm, 1e-6)


def _height_to_normal(height: np.ndarray, strength: float = 3.0, wrap: bool = False) -> np.ndarray:
    """
    Convert top-down height buffer (row 0 = top, V=1) into OpenGL tangent-space Normal Map (R,G,B in [0..1]).
    OpenGL/glTF/Godot convention: +X right (R>0.5), +Y up (G>0.5), +Z out (B>0.5).
    """
    if wrap:
        hp = np.pad(height, 1, mode="wrap")
    else:
        hp = np.pad(height, 1, mode="edge")
    # 3x3 Sobel gradients for smooth, noise-free normal maps
    dx = (
        (hp[0:-2, 2:] + 2.0 * hp[1:-1, 2:] + hp[2:, 2:]) -
        (hp[0:-2, 0:-2] + 2.0 * hp[1:-1, 0:-2] + hp[2:, 0:-2])
    ) * (0.125 * strength)
    dy_row = (
        (hp[2:, 0:-2] + 2.0 * hp[2:, 1:-1] + hp[2:, 2:]) -
        (hp[0:-2, 0:-2] + 2.0 * hp[0:-2, 1:-1] + hp[0:-2, 2:])
    ) * (0.125 * strength)

    nx = -dx
    ny = dy_row  # +V is UP (decreasing row), so positive dh/dy_row means surface faces +V (UP)!
    nz = np.ones_like(nx)
    inv_len = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz + 1e-8)
    nor = np.empty((height.shape[0], height.shape[1], 3), dtype=np.float32)
    nor[..., 0] = np.clip(nx * inv_len * 0.5 + 0.5, 0.0, 1.0)
    nor[..., 1] = np.clip(ny * inv_len * 0.5 + 0.5, 0.0, 1.0)
    nor[..., 2] = np.clip(nz * inv_len * 0.5 + 0.5, 0.0, 1.0)
    return nor


def _dilate_maps(rgb: np.ndarray, alpha: np.ndarray, normal: np.ndarray, rough: np.ndarray,
                 iters: int = 28):
    """
    28-pass fast morphological RGB/Normal/Roughness edge dilation (alpha-bleed) outward from
    opaque leaf pixels into transparent background pixels -> 100% eliminates dark/white mipmap halos!
    """
    valid = alpha > 0.32
    out_rgb = rgb.copy()
    out_nor = normal.copy()
    out_rgh = rough.copy()
    out_nor[~valid] = (0.5, 0.5, 1.0)
    out_rgh[~valid] = 0.62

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
        acc_rgh = np.zeros_like(out_rgh)
        acc_w = np.zeros((h, w), dtype=np.float32)
        for (dy, dx), wt in zip(shifts, weights):
            s_fill = np.roll(np.roll(filled, dy, axis=0), dx, axis=1)
            # Prevent wrap-around across texture border
            if dy > 0:
                s_fill[:dy, :] = False
            elif dy < 0:
                s_fill[dy:, :] = False
            if dx > 0:
                s_fill[:, :dx] = False
            elif dx < 0:
                s_fill[:, dx:] = False
            m = s_fill & need
            if not m.any():
                continue
            mw = m.astype(np.float32) * wt
            acc_w += mw
            acc_rgb += np.roll(np.roll(out_rgb, dy, axis=0), dx, axis=1) * mw[..., None]
            acc_nor += np.roll(np.roll(out_nor, dy, axis=0), dx, axis=1) * mw[..., None]
            acc_rgh += np.roll(np.roll(out_rgh, dy, axis=0), dx, axis=1) * mw
        upd = acc_w > 0.0
        if not upd.any():
            break
        inv = 1.0 / np.where(upd, acc_w, 1.0)
        out_rgb[upd] = acc_rgb[upd] * inv[upd, None]
        out_nor[upd] = acc_nor[upd] * inv[upd, None]
        out_rgh[upd] = acc_rgh[upd] * inv[upd]
        filled |= upd

    # Any remaining far background pixels get the mean foliage color (never black!)
    if not filled.all() and valid.any():
        mean_col = rgb[valid].mean(axis=0)
        out_rgb[~filled] = mean_col
        out_nor[~filled] = (0.5, 0.5, 1.0)
        out_rgh[~filled] = 0.65

    return out_rgb, out_nor, out_rgh


# =============================================================================
# 2. HEIGHT-BUFFERED BOTANICAL PAINTER (1024x1024 ALBEDO + NORMAL + ROUGHNESS)
# =============================================================================

class BotanicalCanvas:
    def __init__(self, size: int = TEX_SIZE):
        self.size = size
        self.rgb = np.zeros((size, size, 3), dtype=np.float32)
        self.alpha = np.zeros((size, size), dtype=np.float32)
        self.height = np.zeros((size, size), dtype=np.float32)
        self.rough = np.full((size, size), 0.65, dtype=np.float32)
        self.tilt_x = np.zeros((size, size), dtype=np.float32)
        self.tilt_y = np.zeros((size, size), dtype=np.float32)

    def _blend_patch(self, miny, maxy, minx, maxx, a_mask, col, h_val, r_val,
                     tx=0.0, ty=0.0, cast_shadow=True, shadow_dark=0.76):
        if maxx <= minx or maxy <= miny:
            return
        # Soft cast drop-shadow onto previously stamped underlying leaves
        if cast_shadow:
            sy0 = min(self.size - 1, miny + 5)
            sy1 = min(self.size - 1, maxy + 5)
            sx0 = min(self.size - 1, minx + 3)
            sx1 = min(self.size - 1, maxx + 3)
            sh_h = sy1 - sy0 + 1
            sh_w = sx1 - sx0 + 1
            if sh_h > 0 and sh_w > 0:
                sa = a_mask[:sh_h, :sh_w] * self.alpha[sy0:sy1 + 1, sx0:sx1 + 1]
                dark = 1.0 - sa * (1.0 - shadow_dark)
                self.rgb[sy0:sy1 + 1, sx0:sx1 + 1] *= dark[..., None]

        p_rgb = self.rgb[miny:maxy + 1, minx:maxx + 1]
        p_alp = self.alpha[miny:maxy + 1, minx:maxx + 1]
        p_hgt = self.height[miny:maxy + 1, minx:maxx + 1]
        p_rgh = self.rough[miny:maxy + 1, minx:maxx + 1]
        p_tx = self.tilt_x[miny:maxy + 1, minx:maxx + 1]
        p_ty = self.tilt_y[miny:maxy + 1, minx:maxx + 1]

        a3 = a_mask[..., None]
        p_rgb[:] = p_rgb * (1.0 - a3) + col * a3
        p_alp[:] = np.clip(p_alp + a_mask * (1.0 - p_alp), 0.0, 1.0)
        # Update height & roughness smoothly on covered area
        hm = np.clip(a_mask * 1.4, 0.0, 1.0)
        p_hgt[:] = p_hgt * (1.0 - hm) + h_val * hm
        p_rgh[:] = p_rgh * (1.0 - hm) + r_val * hm
        p_tx[:] = p_tx * (1.0 - hm) + tx * hm
        p_ty[:] = p_ty * (1.0 - hm) + ty * hm

    def draw_tapered_stroke(self, x0, y0, x1, y1, w0, w1, col0, col1, h_base=0.45,
                            rough=0.84, curve=0.0, cast_shadow=False, sharpness=1.35):
        """Draw a gracefully curved, tapered woody twig or fine conifer needle with 3D cylindrical height!"""
        mx = 0.5 * (x0 + x1) - (y1 - y0) * curve
        my = 0.5 * (y0 + y1) + (x1 - x0) * curve
        # Subdivide into 2-4 segments if curved, else 1 segment
        segs = 4 if abs(curve) > 0.015 else 1
        pts = []
        for i in range(segs + 1):
            t = i / float(segs)
            omt = 1.0 - t
            px = omt * omt * x0 + 2.0 * omt * t * mx + t * t * x1
            py = omt * omt * y0 + 2.0 * omt * t * my + t * t * y1
            pts.append((px, py, t))

        c0 = np.array(col0, dtype=np.float32)
        c1 = np.array(col1, dtype=np.float32)
        for i in range(segs):
            ax, ay, ta = pts[i]
            bx, by, tb = pts[i + 1]
            wa = w0 + (w1 - w0) * ta
            wb = w0 + (w1 - w0) * tb
            pad = max(wa, wb) + 3.0
            minx = max(0, int(min(ax, bx) - pad))
            maxx = min(self.size - 1, int(max(ax, bx) + pad))
            miny = max(0, int(min(ay, by) - pad))
            maxy = min(self.size - 1, int(max(ay, by) + pad))
            if maxx <= minx or maxy <= miny:
                continue
            yy, xx = np.mgrid[miny:maxy + 1, minx:maxx + 1]
            dx, dy = bx - ax, by - ay
            l2 = dx * dx + dy * dy + 1e-6
            u = np.clip(((xx - ax) * dx + (yy - ay) * dy) / l2, 0.0, 1.0)
            qx = ax + u * dx
            qy = ay + u * dy
            dist = np.hypot(xx - qx, yy - qy)
            rad = (wa + (wb - wa) * u) * 0.5
            a_mask = np.clip((rad - dist) * sharpness + 0.5, 0.0, 1.0)
            if not (a_mask > 0.01).any():
                continue
            t_glob = ta + (tb - ta) * u
            # Cylindrical cross-section shading + highlight ridge
            cyl = np.sqrt(np.clip(1.0 - (dist / np.maximum(rad, 0.6)) ** 2, 0.0, 1.0))
            shade = 0.72 + 0.36 * cyl
            col = (c0[None, None, :] * (1.0 - t_glob[..., None]) + c1[None, None, :] * t_glob[..., None]) * shade[..., None]
            col = np.clip(col, 0.0, 1.0)
            h_val = h_base + 0.22 * cyl
            r_val = np.full_like(a_mask, rough)
            self._blend_patch(miny, maxy, minx, maxx, a_mask, col, h_val, r_val,
                              cast_shadow=cast_shadow, shadow_dark=0.84)

    def stamp_maple_leaf(self, cx, cy, radius, angle, col_base, col_tip, col_vein,
                         h_layer=0.5, rng=None):
        """
        Botanically authentic 5-lobed palmate Pacific NW Bigleaf Maple (Acer macrophyllum) leaf!
        Broad webbed palmate blade, 5 classic acuminate pointed maple lobes with jagged sub-teeth,
        crisp U-sinuses, cordate base notch, 5 radiating palmate veins + herringbone veinlets,
        and 3D pillowed inter-vein height relief!
        """
        pad = int(radius * 1.24) + 4
        minx = max(0, int(cx - pad))
        maxx = min(self.size - 1, int(cx + pad))
        miny = max(0, int(cy - pad))
        maxy = min(self.size - 1, int(cy + pad))
        if maxx <= minx or maxy <= miny:
            return
        yy, xx = np.mgrid[miny:maxy + 1, minx:maxx + 1]
        ca, sa = math.cos(-angle), math.sin(-angle)
        lx = ((xx - cx) * ca - (yy - cy) * sa) / radius
        ly = ((xx - cx) * sa + (yy - cy) * ca) / radius
        ly_p = ly + 0.24
        r = np.hypot(lx, ly_p)
        th = np.arctan2(lx, ly_p)  # 0 = central lobe tip, +-pi = cordate base notch
        ath = np.abs(th)

        # Broad webbed palmate maple core + 5 full triangular-pointed Acer macrophyllum lobes!
        core_palm = 0.50 * np.exp(-((ath / 2.25) ** 2))
        lobe0 = 1.04 * np.exp(-((ath - 0.00) / 0.34) ** 2)
        lobe0_s = 0.26 * np.exp(-((ath - 0.24) / 0.095) ** 2)
        lobe1 = 0.92 * np.exp(-((ath - 0.95) / 0.36) ** 2)
        lobe1_sa = 0.25 * np.exp(-((ath - 0.70) / 0.095) ** 2)
        lobe1_sb = 0.23 * np.exp(-((ath - 1.22) / 0.095) ** 2)
        lobe2 = 0.62 * np.exp(-((ath - 1.84) / 0.34) ** 2)
        lobe2_s = 0.16 * np.exp(-((ath - 2.08) / 0.10) ** 2)

        R_env = np.maximum.reduce([
            core_palm,
            lobe0 + lobe0_s,
            lobe1 + lobe1_sa + lobe1_sb,
            lobe2 + lobe2_s,
        ])
        # Crisp medium-deep maple sinuses (webbed palm stays rich & full!) + cordate base notch
        sinus1 = 0.25 * np.exp(-((ath - 0.50) / 0.095) ** 2)
        sinus2 = 0.22 * np.exp(-((ath - 1.44) / 0.105) ** 2)
        base_notch = 0.30 * np.exp(-((math.pi - ath) / 0.42) ** 2)
        teeth = 0.036 * np.sin(ath * 22.0) * np.clip(R_env - 0.44, 0.0, 1.0)
        R_bound = np.clip(R_env - sinus1 - sinus2 - base_notch + teeth, 0.05, 1.22)

        sdf = (R_bound - r) * radius
        a_mask = np.clip(sdf * 0.95 + 0.5, 0.0, 1.0)
        if not (a_mask > 0.02).any():
            return

        # 5 Primary palmate veins + secondary branching lateral veins
        vein_angles = (0.0, 0.95, -0.95, 1.84, -1.84)
        vein_lens = (0.98, 0.86, 0.86, 0.56, 0.56)
        vein_mask = np.zeros_like(r)
        for va, vl in zip(vein_angles, vein_lens):
            vc, vs = math.cos(va), math.sin(va)
            proj = lx * vs + ly_p * vc
            perp = np.abs(lx * vc - ly_p * vs)
            in_span = (proj >= 0.0) & (proj <= vl)
            vw = 0.022 * (1.0 - 0.65 * np.clip(proj / vl, 0.0, 1.0))
            v_main = np.exp(-((perp / np.maximum(vw, 0.004)) ** 2)) * in_span
            lat_coord = (proj * 9.0 - perp * 7.8)
            v_lat = np.exp(-((np.abs(np.sin(lat_coord * math.pi)) / 0.14) ** 2)) * in_span
            v_lat *= np.exp(-((perp / 0.28) ** 2)) * 0.34 * np.clip(proj / 0.15, 0.0, 1.0)
            vein_mask = np.maximum(vein_mask, np.maximum(v_main, v_lat))

        # Organic laminar shading: sunlit outer lobe tips, slightly deeper base, gentle fold gradient
        grad_tip = np.clip(r / np.maximum(R_bound, 0.2), 0.0, 1.0)
        fold = 0.93 + 0.14 * np.tanh(lx * 2.2)
        micro = 0.96 + 0.08 * np.sin(lx * 28.0 + ly_p * 23.0) * np.cos(lx * 19.0 - ly_p * 31.0)
        cb = np.array(col_base, dtype=np.float32)
        ct = np.array(col_tip, dtype=np.float32)
        cv = np.array(col_vein, dtype=np.float32)
        col = cb[None, None, :] * (1.0 - grad_tip[..., None] * 0.72) + ct[None, None, :] * (grad_tip[..., None] * 0.72)
        col = col * (fold * micro)[..., None]
        col = col * (1.0 - vein_mask[..., None] * 0.54) + cv[None, None, :] * (vein_mask[..., None] * 0.54)
        col = np.clip(col, 0.0, 1.0)

        blade_dome = np.clip(1.0 - 0.35 * (grad_tip ** 2), 0.45, 1.0)
        h_val = h_layer + 0.14 * blade_dome - 0.065 * vein_mask + 0.03 * np.sin(lx * 6.0)
        r_val = np.clip(0.50 + 0.18 * vein_mask - 0.06 * blade_dome, 0.36, 0.78)
        tx = rng.uniform(-0.22, 0.22) if rng else 0.0
        ty = rng.uniform(-0.22, 0.22) if rng else 0.0
        self._blend_patch(miny, maxy, minx, maxx, a_mask, col, h_val, r_val, tx=tx, ty=ty,
                          cast_shadow=True, shadow_dark=0.74)

    def stamp_oak_leaf(self, cx, cy, length, width, angle, col_base, col_tip, col_vein,
                       h_layer=0.5, rng=None):
        """
        Botanically authentic Oregon White Oak (Quercus garryana) leaf!
        Exact smooth-union SDF of plump, softly rounded thumb-like lateral lobes + rounded apical lobe
        + smooth deep U-sinuses, stout pale midrib + straight pinnate lobe veins, and waxy leathery sheen!
        """
        pad = int(max(length, width) * 1.15) + 4
        minx = max(0, int(cx - pad))
        maxx = min(self.size - 1, int(cx + pad))
        miny = max(0, int(cy - pad))
        maxy = min(self.size - 1, int(cy + pad))
        if maxx <= minx or maxy <= miny:
            return
        yy, xx = np.mgrid[miny:maxy + 1, minx:maxx + 1]
        ca, sa = math.cos(-angle), math.sin(-angle)
        # Normalized metric coordinates where leaf length = 1.0 (ly in [-0.45..+0.55]), half-width ~ 0.33
        scale = max(length, 1.0)
        aspect = width / scale
        lx = ((xx - cx) * ca - (yy - cy) * sa) / scale
        ly = ((xx - cx) * sa + (yy - cy) * ca) / scale + 0.46  # 0 = petiole base, 1 = tip

        def _sd_capsule(px, py, ax, ay, bx, by, r):
            pax, pay = px - ax, py - ay
            bax, bay = bx - ax, by - ay
            h = np.clip((pax * bax + pay * bay) / (bax * bax + bay * bay + 1e-8), 0.0, 1.0)
            return np.hypot(pax - bax * h, pay - bay * h) - r

        def _smin(d1, d2, k=0.055):
            h = np.clip(0.5 + 0.5 * (d2 - d1) / k, 0.0, 1.0)
            return d2 * (1.0 - h) + d1 * h - k * h * (1.0 - h)

        # Central narrow blade spine + cuneate base
        d = _sd_capsule(lx, ly, 0.0, 0.06, 0.0, 0.88, 0.085 * aspect)
        # Rounded apical terminal lobe (broad rounded oak tip!)
        d = _smin(d, _sd_capsule(lx, ly, 0.0, 0.78, 0.0, 0.89, 0.145 * aspect), k=0.05)

        # 3 pairs of plump rounded-obtuse Oregon White Oak lateral lobes!
        lobe_specs = (
            # (base_y, tip_x, tip_y, lobe_rad)
            (0.20, 0.24 * aspect, 0.32, 0.105 * aspect),
            (0.41, 0.38 * aspect, 0.57, 0.132 * aspect),
            (0.62, 0.33 * aspect, 0.78, 0.125 * aspect),
        )
        vein_lat = np.zeros_like(lx)
        for idx_l, (by_l, tx_l, ty_l, lr_l) in enumerate(lobe_specs):
            for sgn in (-1.0, 1.0):
                # Subtle organic asymmetry between left & right lobes
                y_off = 0.018 * sgn * (1 if idx_l == 1 else -1)
                dl = _sd_capsule(lx, ly, 0.0, by_l + y_off, sgn * tx_l, ty_l + y_off, lr_l)
                d = _smin(d, dl, k=0.042)
                # Straight pinnate lateral vein entering the center of each rounded lobe!
                v_d = _sd_capsule(lx, ly, 0.0, by_l + y_off, sgn * tx_l * 0.96, ty_l + y_off, 0.008)
                vein_lat = np.maximum(vein_lat, np.exp(-((np.maximum(v_d, 0.0) / 0.011) ** 2)) * 0.85)

        sdf_px = -d * scale
        a_mask = np.clip(sdf_px * 0.95 + 0.5, 0.0, 1.0)
        if not (a_mask > 0.02).any():
            return

        # Prominent pale yellow-olive central midrib tapering cleanly to apex
        mid_w = 0.016 * (1.0 - 0.68 * np.clip(ly, 0.0, 1.0))
        vein_mid = np.exp(-((np.abs(lx) / np.maximum(mid_w, 0.004)) ** 2)) * (ly > 0.02) * (ly < 0.94)
        vein_mask = np.maximum(vein_mid, vein_lat)

        # Leathery glossy Oregon White Oak coloration (rich deep olive-emerald + subtle sun-warmed lobes)
        cb = np.array(col_base, dtype=np.float32)
        ct = np.array(col_tip, dtype=np.float32)
        cv = np.array(col_vein, dtype=np.float32)
        edge_dist = np.clip(-d / 0.14, 0.0, 1.0)
        sun_grad = np.clip(0.40 * np.clip(ly, 0.0, 1.0) + 0.60 * (1.0 - edge_dist), 0.0, 1.0)
        fold = 0.92 + 0.15 * np.tanh(lx * 6.0)
        col = cb[None, None, :] * (1.0 - sun_grad[..., None] * 0.62) + ct[None, None, :] * (sun_grad[..., None] * 0.62)
        col *= fold[..., None]
        col = col * (1.0 - vein_mask[..., None] * 0.60) + cv[None, None, :] * (vein_mask[..., None] * 0.60)
        col = np.clip(col, 0.0, 1.0)

        h_val = h_layer + 0.16 * np.sqrt(edge_dist + 0.05) - 0.07 * vein_mask
        r_val = np.clip(0.44 + 0.22 * vein_mask + 0.08 * (1.0 - edge_dist), 0.34, 0.76)
        tx = rng.uniform(-0.24, 0.24) if rng else 0.0
        ty = rng.uniform(-0.24, 0.24) if rng else 0.0
        self._blend_patch(miny, maxy, minx, maxx, a_mask, col, h_val, r_val, tx=tx, ty=ty,
                          cast_shadow=True, shadow_dark=0.73)

    def stamp_cherry_leaf(self, cx, cy, length, width, angle, col_base, col_tip, h_layer=0.45, rng=None):
        """Fresh serrated elliptical bronze-green/emerald young Portland cherry leaf."""
        pad = int(max(length, width) * 1.1) + 4
        minx = max(0, int(cx - pad))
        maxx = min(self.size - 1, int(cx + pad))
        miny = max(0, int(cy - pad))
        maxy = min(self.size - 1, int(cy + pad))
        if maxx <= minx or maxy <= miny:
            return
        yy, xx = np.mgrid[miny:maxy + 1, minx:maxx + 1]
        ca, sa = math.cos(-angle), math.sin(-angle)
        lx = ((xx - cx) * ca - (yy - cy) * sa) / max(width * 0.5, 1.0)
        ly = (((xx - cx) * sa + (yy - cy) * ca) / max(length, 1.0)) + 0.5
        in_y = (ly >= 0.0) & (ly <= 1.0)
        v = np.clip(ly, 0.0, 1.0)
        # Pointed acuminate tip + fine saw-toothed serrations
        env = np.sin(math.pi * np.power(v, 0.85)) * (1.0 + 0.075 * np.sin(v * 52.0))
        sdf = (env - np.abs(lx)) * (width * 0.5)
        sdf = np.where(in_y, sdf, -10.0)
        a_mask = np.clip(sdf * 1.0 + 0.5, 0.0, 1.0)
        if not (a_mask > 0.02).any():
            return

        vein_m = np.exp(-((lx / 0.045) ** 2))
        vein_l = np.exp(-((np.abs(np.sin((v * 11.0 - np.abs(lx) * 3.8) * math.pi)) / 0.14) ** 2)) * 0.45
        vm = np.maximum(vein_m, vein_l)
        cb = np.array(col_base, dtype=np.float32)
        ct = np.array(col_tip, dtype=np.float32)
        col = cb[None, None, :] * (1.0 - v[..., None] * 0.65) + ct[None, None, :] * (v[..., None] * 0.65)
        col *= (0.92 + 0.14 * np.tanh(lx * 2.5))[..., None]
        col = np.clip(col * (1.0 + 0.18 * vm[..., None]), 0.0, 1.0)
        h_val = h_layer + 0.12 * (1.0 - np.abs(lx) * 0.4) - 0.05 * vm
        r_val = np.full_like(a_mask, 0.48)
        self._blend_patch(miny, maxy, minx, maxx, a_mask, col, h_val, r_val,
                          tx=rng.uniform(-0.2, 0.2) if rng else 0.0,
                          ty=rng.uniform(-0.2, 0.2) if rng else 0.0,
                          cast_shadow=True, shadow_dark=0.78)

    def stamp_cherry_blossom(self, cx, cy, radius, angle, col_throat, col_petal, col_rim,
                             double_bloom=False, h_layer=0.6, rng=None):
        """
        Authentic Portland Yoshino/Kwanzan 5-petal notched cherry blossom!
        Includes outer notched sakura petals, optional inner Kwanzan ruffle petals,
        warm rose-pink center throat, and golden-amber radiating stamen dots!
        """
        pad = int(radius * 1.18) + 4
        minx = max(0, int(cx - pad))
        maxx = min(self.size - 1, int(cx + pad))
        miny = max(0, int(cy - pad))
        maxy = min(self.size - 1, int(cy + pad))
        if maxx <= minx or maxy <= miny:
            return
        yy, xx = np.mgrid[miny:maxy + 1, minx:maxx + 1]
        dx = (xx - cx) / radius
        dy = (yy - cy) / radius
        r = np.hypot(dx, dy)
        th = np.arctan2(dy, dx) + angle

        # 5-petal sakura rosette with cleft between petals + iconic V-notch at center of each petal tip!
        p5 = np.mod(th * 5.0 / math.tau, 1.0) * 2.0 - 1.0  # -1..+1 across each petal
        ap = np.abs(p5)
        petal_w = np.power(np.clip(1.0 - np.power(ap, 2.3), 0.0, 1.0), 0.42)
        tip_notch = 0.14 * np.exp(-((ap / 0.16) ** 2))
        R_outer = 0.20 + 0.84 * petal_w - tip_notch

        sdf = (R_outer - r) * radius
        a_mask = np.clip(sdf * 1.1 + 0.5, 0.0, 1.0)
        if not (a_mask > 0.02).any():
            return

        frac_r = np.clip(r / np.maximum(R_outer, 0.15), 0.0, 1.0)
        ct = np.array(col_throat, dtype=np.float32)
        cp = np.array(col_petal, dtype=np.float32)
        cr = np.array(col_rim, dtype=np.float32)

        # Delicate radial sakura petal shading: deep rose throat -> soft pink body -> luminous blush-white rim
        w_throat = np.exp(-((frac_r / 0.36) ** 2))
        w_rim = np.power(np.clip((frac_r - 0.52) / 0.48, 0.0, 1.0), 1.4)
        col = cp[None, None, :] * (1.0 - w_rim[..., None]) + cr[None, None, :] * w_rim[..., None]
        col = col * (1.0 - w_throat[..., None] * 0.85) + ct[None, None, :] * (w_throat[..., None] * 0.85)
        # Subtle petal cleft crease shading & delicate petal striations
        cleft = np.exp(-(((1.0 - ap) / 0.14) ** 2)) * np.clip(frac_r * 1.5, 0.0, 1.0)
        col *= (1.0 - 0.14 * cleft + 0.04 * np.cos(p5 * 14.0))[..., None]

        # Optional inner Kwanzan double-blossom ruffle ring (rotated 36 deg)
        h_cup = 0.16 * np.sin(frac_r * math.pi * 0.85) - 0.05 * cleft
        if double_bloom:
            p5_in = np.mod((th + math.pi / 5.0) * 5.0 / math.tau, 1.0) * 2.0 - 1.0
            r_in = 0.14 + 0.54 * np.power(np.clip(1.0 - np.abs(p5_in) ** 2.2, 0.0, 1.0), 0.45)
            in_m = np.clip((r_in - r) * radius * 0.9, 0.0, 1.0)
            col = col * (1.0 - in_m[..., None] * 0.45) + (cp * 0.65 + ct * 0.35)[None, None, :] * (in_m[..., None] * 0.45)
            h_cup += 0.07 * in_m

        # Golden-amber stamen filaments & anthers radiating from flower center!
        stamen_ang = np.sin(th * 13.0) ** 2
        anther = np.exp(-(((r - 0.25) / 0.065) ** 2)) * (stamen_ang > 0.62)
        center_dot = np.exp(-((r / 0.11) ** 2))
        col = col * (1.0 - anther[..., None] * 0.85) + np.array([0.96, 0.78, 0.26], dtype=np.float32) * (anther[..., None] * 0.85)
        col = col * (1.0 - center_dot[..., None] * 0.55) + np.array([0.74, 0.26, 0.38], dtype=np.float32) * (center_dot[..., None] * 0.55)
        col = np.clip(col, 0.0, 1.0)

        h_val = h_layer + h_cup + 0.05 * anther
        r_val = np.full_like(a_mask, 0.66)
        tx = rng.uniform(-0.28, 0.28) if rng else 0.0
        ty = rng.uniform(-0.28, 0.28) if rng else 0.0
        self._blend_patch(miny, maxy, minx, maxx, a_mask, col, h_val, r_val, tx=tx, ty=ty,
                          cast_shadow=True, shadow_dark=0.82)

    def stamp_oval_detail(self, cx, cy, rx, ry, angle, col_a, col_b, scale_pattern=False, h_layer=0.58):
        """Stamp botanical micro-details like pendulous Douglas Fir cones, cherry buds, or Oregon acorns."""
        pad = int(max(rx, ry) * 1.2) + 3
        minx = max(0, int(cx - pad))
        maxx = min(self.size - 1, int(cx + pad))
        miny = max(0, int(cy - pad))
        maxy = min(self.size - 1, int(cy + pad))
        if maxx <= minx or maxy <= miny:
            return
        yy, xx = np.mgrid[miny:maxy + 1, minx:maxx + 1]
        ca, sa = math.cos(-angle), math.sin(-angle)
        lx = ((xx - cx) * ca - (yy - cy) * sa) / max(rx, 1.0)
        ly = ((xx - cx) * sa + (yy - cy) * ca) / max(ry, 1.0)
        d = np.hypot(lx, ly)
        a_mask = np.clip((1.0 - d) * min(rx, ry) * 0.9 + 0.5, 0.0, 1.0)
        if not (a_mask > 0.02).any():
            return
        dome = np.sqrt(np.clip(1.0 - d * d, 0.0, 1.0))
        ca_arr = np.array(col_a, dtype=np.float32)
        cb_arr = np.array(col_b, dtype=np.float32)
        t = np.clip(ly * 0.5 + 0.5, 0.0, 1.0)
        col = ca_arr[None, None, :] * (1.0 - t[..., None]) + cb_arr[None, None, :] * t[..., None]
        if scale_pattern:
            sc = 0.80 + 0.30 * np.sin(ly * 22.0 + np.abs(lx) * 8.0) * np.cos(lx * 14.0)
            col *= sc[..., None]
        col = np.clip(col * (0.68 + 0.42 * dome)[..., None], 0.0, 1.0)
        self._blend_patch(miny, maxy, minx, maxx, a_mask, col, h_layer + 0.20 * dome,
                          np.full_like(a_mask, 0.72), cast_shadow=True, shadow_dark=0.80)

    def finalize_and_save(self, stem: str, normal_strength: float = 3.2):
        """Pre-dilate height to prevent silhouette cliff spikes, compute OpenGL normal map, dilate maps, save PNGs."""
        # Pre-dilate height 6px outward from opaque leaf pixels BEFORE Sobel gradient
        # so outer leaf rims get smooth surface normals instead of steep silhouette-cliff spikes!
        valid = self.alpha > 0.32
        h_pad = self.height.copy()
        filled_h = valid.copy()
        for _ in range(6):
            need = ~filled_h
            acc = np.zeros_like(h_pad)
            cnt = np.zeros_like(h_pad)
            for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                sf = np.roll(np.roll(filled_h, dy, axis=0), dx, axis=1)
                if dy > 0: sf[:dy, :] = False
                elif dy < 0: sf[dy:, :] = False
                if dx > 0: sf[:, :dx] = False
                elif dx < 0: sf[:, dx:] = False
                m = sf & need
                if m.any():
                    mf = m.astype(np.float32)
                    acc += np.roll(np.roll(h_pad, dy, axis=0), dx, axis=1) * mf
                    cnt += mf
            upd = cnt > 0.0
            if not upd.any():
                break
            h_pad[upd] = acc[upd] / cnt[upd]
            filled_h |= upd

        nor = _height_to_normal(h_pad, strength=normal_strength, wrap=False)
        # Subtle per-leaf angular facet tilt for natural organic variation (kept gentle to avoid Fresnel artifacts)
        nx = (nor[..., 0] * 2.0 - 1.0) + self.tilt_x * 0.45
        ny = (nor[..., 1] * 2.0 - 1.0) + self.tilt_y * 0.45
        nz = np.maximum(nor[..., 2] * 2.0 - 1.0, 0.45)
        inv = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz + 1e-8)
        nor[..., 0] = np.clip(nx * inv * 0.5 + 0.5, 0.0, 1.0)
        nor[..., 1] = np.clip(ny * inv * 0.5 + 0.5, 0.0, 1.0)
        nor[..., 2] = np.clip(nz * inv * 0.5 + 0.5, 0.0, 1.0)

        rgb_dil, nor_dil, rgh_dil = _dilate_maps(self.rgb, self.alpha, nor, self.rough, iters=28)

        alb_rgba = np.empty((self.size, self.size, 4), dtype=np.float32)
        alb_rgba[..., :3] = rgb_dil
        alb_rgba[..., 3] = self.alpha

        p_alb = OUT_TEX / f"{stem}_albedo.png"
        p_nor = OUT_TEX / f"{stem}_normal.png"
        p_rgh = OUT_TEX / f"{stem}_roughness.png"
        _save_png(alb_rgba, p_alb, has_alpha=True)
        _save_png(nor_dil, p_nor, has_alpha=False)
        rgh_rgb = np.repeat(rgh_dil[..., None], 3, axis=2)
        _save_png(rgh_rgb, p_rgh, has_alpha=False)

        cov = float((self.alpha > 0.42).mean() * 100.0)
        print(f"  Saved {stem}_{{albedo,normal,roughness}}.png (1024px, opaque coverage {cov:.1f}%)", flush=True)
        return p_alb, p_nor, p_rgh


# =============================================================================
# 3. GENERATE ALL 4 SPECIES 1024px BOTANICAL FOLIAGE + 4 MOSSY PNW BARK SETS
# =============================================================================

def generate_all_v10_textures() -> dict:
    t0 = time.time()
    print("\n=== 1. Generating 1024x1024 Procedural Botanical Foliage & Mossy PNW Bark PBR Sets ===", flush=True)
    tex = {}

    # -------------------------------------------------------------------------
    # A. DOUGLAS FIR NEEDLE BOUGH (Pseudotsuga menziesii)
    # -------------------------------------------------------------------------
    rng = random.Random(10109)
    c = BotanicalCanvas(TEX_SIZE)
    # Main gently S-curved woody shoot
    spine_pts = []
    for i in range(18):
        f = i / 17.0
        sy = 1008.0 - f * 948.0
        sx = 512.0 + math.sin(f * math.pi * 1.4) * 18.0
        spine_pts.append((sx, sy, f))

    twigs = []
    # Build 12 lush overlapping pairs of gracefully arching lateral branchlets + dense secondary sub-shoots!
    for i in range(12):
        f = i / 11.0
        sy = 955.0 - f * 830.0
        sx = 512.0 + math.sin(f * math.pi * 1.4) * 14.0
        envelope = math.sin(math.pow(0.14 + f * 0.84, 0.76) * math.pi)
        span_base = (145.0 + 320.0 * envelope)
        for side in (-1.0, 1.0):
            ang = side * (0.64 + 0.18 * (1.0 - f) + rng.uniform(-0.09, 0.09))
            slen = span_base * rng.uniform(0.88, 1.08)
            ex = np.clip(sx + math.sin(ang) * slen, 56.0, 968.0)
            ey = np.clip(sy - math.cos(ang) * slen * 0.62, 50.0, 960.0)
            twigs.append((sx, sy, ex, ey, f, side, max(3.0, 8.2 - f * 4.8)))
            # Dense secondary feathered side-twigs filling interior & perimeter lushly
            if f < 0.86 and slen > 145.0:
                for sub_t, sub_side in ((0.30, 1.0), (0.52, -1.0), (0.72, 1.0)):
                    mx = sx + (ex - sx) * sub_t
                    my = sy + (ey - sy) * sub_t
                    sang = ang + sub_side * side * rng.uniform(0.42, 0.66)
                    sub_l = slen * rng.uniform(0.36, 0.54)
                    sex = np.clip(mx + math.sin(sang) * sub_l, 48.0, 976.0)
                    sey = np.clip(my - math.cos(sang) * sub_l * 0.68, 44.0, 960.0)
                    twigs.append((mx, my, sex, sey, min(1.0, f + 0.14), side, 3.0))

    # Pass 0: Deep underside evergreen shadow needles (lush dense bottlebrush base!)
    all_shoots = list(twigs) + [(512.0, 975.0, 512.0, 58.0, 0.65, 1.0, 11.0)]
    for (x0, y0, x1, y1, f, side, bw) in all_shoots:
        ang_t = math.atan2(y1 - y0, x1 - x0)
        dist_s = math.hypot(x1 - x0, y1 - y0)
        n_cnt = max(18, int(dist_s / 4.4))
        for k in range(n_cnt):
            t = k / float(max(n_cnt - 1, 1))
            bx = x0 + (x1 - x0) * t
            by = y0 + (y1 - y0) * t
            for s in (-1.0, 1.0):
                na = ang_t + s * rng.uniform(0.38, 1.22)
                nlen = rng.uniform(34.0, 62.0) * (1.0 - 0.24 * t)
                nx = bx + math.cos(na) * nlen
                ny = by + math.sin(na) * nlen
                g = rng.uniform(0.11, 0.18)
                c.draw_tapered_stroke(bx, by, nx, ny, 4.6, 1.4,
                                      (g * 0.36, g, g * 0.42), (g * 0.46, g * 1.18, g * 0.46),
                                      h_base=0.28, rough=0.72, curve=rng.uniform(-0.08, 0.08))

    # Woody central shoot + lateral branchlets
    for i in range(len(spine_pts) - 1):
        ax, ay, fa = spine_pts[i]
        bx, by, fb = spine_pts[i + 1]
        c.draw_tapered_stroke(ax, ay, bx, by, 14.0 * (1.0 - 0.72 * fa), 14.0 * (1.0 - 0.72 * fb),
                              (0.24, 0.15, 0.09), (0.28, 0.18, 0.11), h_base=0.46, rough=0.88)
    for (x0, y0, x1, y1, f, side, bw) in twigs:
        c.draw_tapered_stroke(x0, y0, x1, y1, bw, max(2.0, bw * 0.38),
                              (0.25, 0.16, 0.10), (0.31, 0.20, 0.12), h_base=0.48, rough=0.86,
                              curve=side * 0.06)

    # Pass 1 & 2: Lush bottlebrush Pacific NW blue-spruce needles + sunlit spring growth tips!
    for (x0, y0, x1, y1, f, side, bw) in all_shoots:
        ang_t = math.atan2(y1 - y0, x1 - x0)
        dist_s = math.hypot(x1 - x0, y1 - y0)
        n_cnt = max(26, int(dist_s / 3.0))
        for k in range(n_cnt):
            t = k / float(max(n_cnt - 1, 1))
            bx = x0 + (x1 - x0) * t + rng.uniform(-2.0, 2.0)
            by = y0 + (y1 - y0) * t + rng.uniform(-2.0, 2.0)
            is_new_tip = (t > 0.76) or (f > 0.82 and t > 0.55)
            for s in (-1.0, 1.0):
                na = ang_t + s * rng.uniform(0.30, 1.02)
                nlen = rng.uniform(28.0, 56.0) * (1.0 - 0.28 * t)
                nx = bx + math.cos(na) * nlen
                ny = by + math.sin(na) * nlen
                if is_new_tip:
                    g = rng.uniform(0.31, 0.44)
                    c0 = (g * 0.46, g * 0.92, g * 0.34)
                    c1 = (g * 0.62, min(0.56, g * 1.18), g * 0.36)
                    hb = 0.66
                else:
                    g = rng.uniform(0.19, 0.32) + 0.05 * f
                    c0 = (g * 0.34, g * 0.86, g * 0.38)
                    c1 = (g * 0.48, g * 1.12, g * 0.44)
                    hb = 0.56 + 0.06 * t
                c.draw_tapered_stroke(bx, by, nx, ny, rng.uniform(3.4, 4.8), 1.05,
                                      c0, c1, h_base=hb, rough=0.58,
                                      curve=rng.uniform(-0.07, 0.07))
        # Subtle reddish-brown pointed winter bud at outer tips only
        if rng.random() < 0.45:
            c.stamp_oval_detail(x1, y1, 3.6, 6.0, ang_t - math.pi * 0.5,
                                (0.34, 0.18, 0.10), (0.44, 0.25, 0.13), scale_pattern=False, h_layer=0.70)

    # 3 authentic pendulous Douglas Fir cones tucked along lower-mid inner twigs
    for (cx_c, cy_c, ang_c) in ((395, 670, 0.35), (625, 550, -0.28), (445, 395, 0.22)):
        c.stamp_oval_detail(cx_c, cy_c, 15.0, 29.0, ang_c,
                            (0.34, 0.20, 0.11), (0.50, 0.33, 0.17), scale_pattern=True, h_layer=0.72)

    tex["douglas_fir_foliage"] = c.finalize_and_save("douglas_fir_foliage", normal_strength=4.2)

    # -------------------------------------------------------------------------
    # B. BIGLEAF MAPLE LEAF SPRAY (Acer macrophyllum — True 5-Lobed Palmate!)
    # -------------------------------------------------------------------------
    rng = random.Random(20209)
    c = BotanicalCanvas(TEX_SIZE)
    maple_twigs = [
        (512, 1005, 512, 220, 12.0, 3.5, 0.02),
        (512, 820, 205, 580, 8.5, 3.0, -0.10),
        (512, 790, 820, 555, 8.5, 3.0, 0.10),
        (512, 575, 215, 290, 7.0, 2.6, -0.08),
        (512, 540, 810, 270, 7.0, 2.6, 0.08),
        (512, 365, 355, 160, 5.2, 2.2, -0.06),
        (512, 355, 675, 165, 5.2, 2.2, 0.06),
    ]
    maple_leaves = []
    for ti, (x0, y0, x1, y1, w0, w1, cv) in enumerate(maple_twigs):
        n_l = 8 if ti == 0 else 6
        for k in range(n_l):
            t = 0.24 + 0.76 * (k / float(max(n_l - 1, 1)))
            bx = x0 + (x1 - x0) * t
            by = y0 + (y1 - y0) * t
            ang_twig = math.atan2(x1 - x0, -(y1 - y0))
            side = -1.0 if (k % 2 == 0) else 1.0
            la = ang_twig + side * rng.uniform(0.32, 1.02) if k < n_l - 1 else ang_twig + rng.uniform(-0.3, 0.3)
            pet_l = rng.uniform(28.0, 62.0)
            lx = np.clip(bx + math.sin(la) * pet_l, 155.0, 869.0)
            ly = np.clip(by - math.cos(la) * pet_l, 150.0, 870.0)
            rad = rng.uniform(118.0, 174.0) * (1.0 - 0.12 * (t if ti == 0 else 0.0))
            maple_leaves.append((bx, by, lx, ly, rad, la))

    # Shuffle slightly and layer in 3 depth tiers (deep interior -> rich mid -> sunlit crown!)
    rng.shuffle(maple_leaves)
    # Draw back-pass leaves BEFORE main twigs for true 3D stem weave!
    n_back = len(maple_leaves) // 3
    for (bx, by, lx, ly, rad, la) in maple_leaves[:n_back]:
        c.draw_tapered_stroke(bx, by, lx, ly, 3.6, 2.0, (0.28, 0.22, 0.13), (0.22, 0.28, 0.12), h_base=0.36, rough=0.80)
        g = rng.uniform(0.24, 0.32)
        c.stamp_maple_leaf(lx, ly, rad * 1.05, la,
                           (g * 0.44, g * 0.88, g * 0.28),
                           (g * 0.56, g * 1.08, g * 0.30),
                           (g * 0.68, g * 1.18, g * 0.36), h_layer=0.34, rng=rng)

    # Woody forked maple stems
    for (x0, y0, x1, y1, w0, w1, cv) in maple_twigs:
        c.draw_tapered_stroke(x0, y0, x1, y1, w0, w1, (0.26, 0.21, 0.15), (0.31, 0.26, 0.18),
                              h_base=0.48, rough=0.88, curve=cv)

    # Mid & sunlit top passes
    for idx, (bx, by, lx, ly, rad, la) in enumerate(maple_leaves[n_back:]):
        top_pass = idx >= (len(maple_leaves) - n_back) // 2
        c.draw_tapered_stroke(bx, by, lx, ly, 3.4, 1.9, (0.29, 0.24, 0.14), (0.26, 0.34, 0.13), h_base=0.50, rough=0.78)
        if top_pass:
            g = rng.uniform(0.36, 0.48)
            warm = rng.uniform(0.52, 0.68)
            c.stamp_maple_leaf(lx, ly, rad, la,
                               (g * (warm - 0.06), g * 0.96, g * 0.25),
                               (min(0.68, g * (warm + 0.12)), min(0.64, g * 1.18), g * 0.26),
                               (min(0.76, g * 0.84), min(0.74, g * 1.30), g * 0.34), h_layer=0.66, rng=rng)
        else:
            g = rng.uniform(0.29, 0.39)
            c.stamp_maple_leaf(lx, ly, rad * 1.02, la,
                               (g * 0.48, g * 0.92, g * 0.26),
                               (g * 0.62, g * 1.12, g * 0.28),
                               (g * 0.74, g * 1.24, g * 0.34), h_layer=0.52, rng=rng)

    tex["bigleaf_maple_foliage"] = c.finalize_and_save("bigleaf_maple_foliage", normal_strength=3.6)

    # -------------------------------------------------------------------------
    # C. OREGON WHITE OAK LEAF SPRAY (Quercus garryana — Deeply Lobed Rosettes!)
    # -------------------------------------------------------------------------
    rng = random.Random(30309)
    c = BotanicalCanvas(TEX_SIZE)
    # Characteristically gnarled, slightly angular pale ash-brown oak twigs
    oak_nodes = [
        (512, 1005, 512, 740, 13.0, 9.0),
        (512, 740, 488, 510, 9.0, 6.5),
        (488, 510, 524, 245, 6.5, 3.5),
        (512, 740, 270, 610, 7.5, 4.0),
        (270, 610, 175, 465, 4.0, 2.5),
        (512, 710, 755, 585, 7.5, 4.0),
        (755, 585, 845, 445, 4.0, 2.5),
        (488, 510, 275, 330, 6.0, 3.0),
        (488, 495, 745, 315, 6.0, 3.0),
        (524, 245, 385, 155, 3.5, 2.2),
        (524, 245, 655, 160, 3.5, 2.2),
    ]
    # Oak rosette clusters radiating from every twig tip & node!
    rosette_centers = [
        (185, 470, -0.8), (275, 610, -1.1), (280, 335, -0.6), (390, 165, -0.35),
        (524, 235, 0.0), (650, 170, 0.35), (740, 320, 0.65), (835, 450, 0.9),
        (750, 590, 1.15), (495, 485, 0.1), (510, 690, -0.15), (365, 465, -0.5),
        (650, 455, 0.5), (450, 320, -0.2), (590, 315, 0.25),
    ]
    oak_leaves = []
    for (rx, ry, base_a) in rosette_centers:
        n_ros = rng.randint(5, 6)
        for k in range(n_ros):
            ang = base_a + math.tau * k / n_ros + rng.uniform(-0.28, 0.28)
            llen = rng.uniform(155.0, 225.0)
            lwid = llen * rng.uniform(0.60, 0.72)
            lx = np.clip(rx + math.sin(ang) * (llen * 0.40), 115.0, 909.0)
            ly = np.clip(ry - math.cos(ang) * (llen * 0.40), 115.0, 909.0)
            oak_leaves.append((rx, ry, lx, ly, llen, lwid, ang))

    rng.shuffle(oak_leaves)
    n_back_o = len(oak_leaves) // 3
    for (rx, ry, lx, ly, llen, lwid, ang) in oak_leaves[:n_back_o]:
        g = rng.uniform(0.20, 0.28)
        c.stamp_oak_leaf(lx, ly, llen, lwid, ang,
                         (g * 0.48, g * 0.85, g * 0.28),
                         (g * 0.62, g * 1.04, g * 0.30),
                         (g * 0.82, g * 1.16, g * 0.42), h_layer=0.34, rng=rng)

    # Gnarled silvery-brown Oregon White Oak twigs
    for (x0, y0, x1, y1, w0, w1) in oak_nodes:
        c.draw_tapered_stroke(x0, y0, x1, y1, w0, w1, (0.35, 0.33, 0.28), (0.41, 0.38, 0.32),
                              h_base=0.48, rough=0.90, curve=rng.uniform(-0.06, 0.06))

    # Mid & sunlit glossy oak rosette passes
    for idx, (rx, ry, lx, ly, llen, lwid, ang) in enumerate(oak_leaves[n_back_o:]):
        top_p = idx >= (len(oak_leaves) - n_back_o) // 2
        if top_p:
            g = rng.uniform(0.30, 0.41)
            c.stamp_oak_leaf(lx, ly, llen, lwid, ang,
                             (g * 0.54, g * 0.92, g * 0.24),
                             (g * 0.72, g * 1.14, g * 0.28),
                             (g * 0.92, g * 1.28, g * 0.40), h_layer=0.66, rng=rng)
        else:
            g = rng.uniform(0.24, 0.34)
            c.stamp_oak_leaf(lx, ly, llen, lwid, ang,
                             (g * 0.50, g * 0.88, g * 0.26),
                             (g * 0.66, g * 1.08, g * 0.29),
                             (g * 0.85, g * 1.20, g * 0.40), h_layer=0.52, rng=rng)

    # 4 authentic little Oregon acorns (scaly cap + glossy warm nut) tucked near woody nodes
    for (ax, ay, aa) in ((482, 540, 0.4), (538, 680, -0.35), (305, 595, 0.65), (710, 560, -0.55)):
        c.stamp_oval_detail(ax, ay, 11.0, 17.0, aa, (0.48, 0.32, 0.14), (0.58, 0.41, 0.19), False, h_layer=0.72)
        c.stamp_oval_detail(ax - math.sin(aa) * 9, ay + math.cos(aa) * 9, 13.0, 9.0, aa,
                            (0.34, 0.27, 0.18), (0.42, 0.34, 0.23), True, h_layer=0.75)

    tex["oregon_oak_foliage"] = c.finalize_and_save("oregon_oak_foliage", normal_strength=3.8)

    # -------------------------------------------------------------------------
    # D. PORTLAND FLOWERING CHERRY BLOSSOM SPRAY (Prunus serrulata)
    # -------------------------------------------------------------------------
    rng = random.Random(40409)
    c = BotanicalCanvas(TEX_SIZE)
    cherry_twigs = [
        (512, 1008, 504, 185, 11.5, 3.2, 0.04),
        (508, 835, 195, 575, 8.0, 2.8, -0.11),
        (510, 810, 825, 545, 8.0, 2.8, 0.11),
        (506, 595, 195, 295, 6.5, 2.4, -0.09),
        (506, 565, 820, 285, 6.5, 2.4, 0.09),
        (504, 385, 315, 145, 4.8, 2.0, -0.07),
        (505, 365, 705, 150, 4.8, 2.0, 0.07),
    ]
    # Fresh copper-green & spring-emerald young cherry leaves tucked gracefully around blossom clusters
    for (x0, y0, x1, y1, w0, w1, cv) in cherry_twigs:
        ang_tw = math.atan2(x1 - x0, -(y1 - y0))
        for k in range(6):
            t = rng.uniform(0.28, 0.98)
            bx = x0 + (x1 - x0) * t
            by = y0 + (y1 - y0) * t
            la = ang_tw + rng.choice((-1.0, 1.0)) * rng.uniform(0.42, 1.20)
            llen = rng.uniform(92.0, 138.0)
            lwid = llen * rng.uniform(0.44, 0.56)
            lx = np.clip(bx + math.sin(la) * llen * 0.52, 85.0, 939.0)
            ly = np.clip(by - math.cos(la) * llen * 0.52, 85.0, 939.0)
            bronze = rng.uniform(0.0, 1.0)
            cb = (0.22 + 0.12 * bronze, 0.36 - 0.05 * bronze, 0.11)
            ct = (0.34 + 0.16 * bronze, 0.49 - 0.07 * bronze, 0.14)
            c.stamp_cherry_leaf(lx, ly, llen, lwid, la, cb, ct, h_layer=0.35, rng=rng)

    # Dark reddish-mahogany Prunus twigs
    for (x0, y0, x1, y1, w0, w1, cv) in cherry_twigs:
        c.draw_tapered_stroke(x0, y0, x1, y1, w0, w1, (0.24, 0.12, 0.10), (0.32, 0.16, 0.13),
                              h_base=0.45, rough=0.80, curve=cv)

    # Generate ~250 lush billowing cherry blossoms clustered in umbel corymbs along every twig!
    blossoms = []
    for (x0, y0, x1, y1, w0, w1, cv) in cherry_twigs:
        n_umbels = 5
        for u in range(n_umbels):
            t = 0.20 + 0.78 * (u / float(n_umbels - 1))
            ux = x0 + (x1 - x0) * t + rng.uniform(-22, 22)
            uy = y0 + (y1 - y0) * t + rng.uniform(-22, 22)
            n_fl = rng.randint(7, 9)
            for _ in range(n_fl):
                a_o = rng.uniform(0.0, math.tau)
                d_o = rng.uniform(5.0, 92.0)
                fx = np.clip(ux + math.cos(a_o) * d_o, 76.0, 948.0)
                fy = np.clip(uy + math.sin(a_o) * d_o, 76.0, 948.0)
                rad = rng.uniform(36.0, 58.0)
                depth_tier = rng.random()
                blossoms.append((depth_tier, ux, uy, fx, fy, rad, rng.uniform(0.0, math.tau)))

    blossoms.sort(key=lambda item: item[0])
    for (tier, ux, uy, fx, fy, rad, ba) in blossoms:
        if tier < 0.45:
            c.draw_tapered_stroke(ux, uy, fx, fy, 2.2, 1.4, (0.42, 0.16, 0.18), (0.50, 0.22, 0.24),
                                  h_base=0.46, rough=0.75)
        if tier < 0.30:
            c.stamp_cherry_blossom(fx, fy, rad * 1.02, ba,
                                   (0.64, 0.22, 0.38), (0.80, 0.46, 0.59), (0.88, 0.64, 0.74),
                                   double_bloom=(rng.random() < 0.35), h_layer=0.46 + tier * 0.2, rng=rng)
        elif tier < 0.72:
            c.stamp_cherry_blossom(fx, fy, rad, ba,
                                   (0.74, 0.26, 0.44), (0.90, 0.56, 0.69), (0.95, 0.76, 0.84),
                                   double_bloom=(rng.random() < 0.42), h_layer=0.56 + tier * 0.2, rng=rng)
        else:
            c.stamp_cherry_blossom(fx, fy, rad * 0.96, ba,
                                   (0.80, 0.34, 0.52), (0.93, 0.68, 0.78), (0.96, 0.85, 0.90),
                                   double_bloom=(rng.random() < 0.45), h_layer=0.70 + tier * 0.15, rng=rng)

    # Small delicate unopened rose-crimson buds tucked neatly near outer twig tips
    for (x0, y0, x1, y1, w0, w1, cv) in cherry_twigs:
        for _ in range(2):
            bx = np.clip(x1 + rng.uniform(-38, 38), 75, 945)
            by = np.clip(y1 + rng.uniform(-38, 38), 75, 945)
            c.stamp_oval_detail(bx, by, 5.2, 9.0, rng.uniform(0, math.tau),
                                (0.68, 0.18, 0.34), (0.92, 0.52, 0.65), False, h_layer=0.78)

    tex["flowering_cherry_foliage"] = c.finalize_and_save("flowering_cherry_foliage", normal_strength=3.2)

    # -------------------------------------------------------------------------
    # E. FOUR 1024x1024 SEAMLESS TILEABLE MOSSY PACIFIC NORTHWEST BARK PBR SETS
    # -------------------------------------------------------------------------
    tex["douglas_fir_bark"] = _generate_pnw_bark("douglas_fir_bark", seed=501, style="fir")
    tex["bigleaf_maple_bark"] = _generate_pnw_bark("bigleaf_maple_bark", seed=502, style="maple")
    tex["oregon_oak_bark"] = _generate_pnw_bark("oregon_oak_bark", seed=503, style="oak")
    tex["flowering_cherry_bark"] = _generate_pnw_bark("flowering_cherry_bark", seed=504, style="cherry")

    print(f"  All 24 V10 botanical PNG maps generated in {time.time() - t0:.1f}s!", flush=True)
    return tex


def _generate_pnw_bark(stem: str, seed: int, style: str):
    """Generate 100% tileable 1024x1024 deeply furrowed Pacific NW mossy bark (Albedo + Normal + Roughness)."""
    rng = np.random.Generator(np.random.PCG64(seed))
    s = TEX_SIZE
    warp_x = (_tile_fbm(s, 8, 4, 3, rng) - 0.5) * 0.22
    n_ridge = _tile_fbm(s, 36, 7, 5, rng, persistence=0.56)
    n_ridge2 = _tile_fbm(s, 72, 16, 4, rng, persistence=0.54)
    n_fine = _tile_fbm(s, 96, 36, 4, rng, persistence=0.52)
    n_moss_macro = _tile_fbm(s, 5, 4, 4, rng, persistence=0.54)
    n_moss_velvet = _tile_fbm(s, 64, 64, 3, rng, persistence=0.55)
    n_lichen = _tile_fbm(s, 14, 14, 3, rng, persistence=0.55)

    yy_i = np.arange(s, dtype=np.int32)[:, None]
    xx_i = (np.arange(s, dtype=np.int32)[None, :] + (warp_x * 95.0).astype(np.int32)) % s
    ridge_w = n_ridge[yy_i, xx_i]
    ridge2_w = n_ridge2[yy_i, xx_i]

    if style == "fir":
        # Thick deeply fissured Douglas Fir interlocking plates — crisp deep crevices + warm chocolate ridges + PNW moss
        cracks = np.clip((np.abs(ridge_w * 2.0 - 1.0) - 0.14) * 3.2, 0.0, 1.0)
        sub_cracks = np.clip((np.abs(ridge2_w * 2.0 - 1.0) - 0.18) * 2.6, 0.0, 1.0)
        plates = np.clip(cracks * 0.66 + sub_cracks * 0.20 + n_fine * 0.14, 0.0, 1.0)
        h = np.power(plates, 1.15)
        c_deep = np.array([0.055, 0.036, 0.028], dtype=np.float32)
        c_mid = np.array([0.24, 0.148, 0.102], dtype=np.float32)
        c_top = np.array([0.36, 0.235, 0.165], dtype=np.float32)
        alb = c_deep * (1.0 - h[..., None]) + c_mid * h[..., None]
        alb = alb * (1.0 - np.clip(h - 0.55, 0.0, 1.0)[..., None]) + c_top * np.clip(h - 0.55, 0.0, 1.0)[..., None]
        moss_m = np.clip((n_moss_macro - 0.58) * 5.0, 0.0, 1.0) * np.clip((h - 0.30) * 2.6, 0.0, 1.0) * 0.72
        moss_col = np.array([0.14, 0.24, 0.085], dtype=np.float32) * (0.76 + 0.44 * n_moss_velvet[..., None])
        alb = alb * (1.0 - moss_m[..., None]) + moss_col * moss_m[..., None]
        rgh = np.clip(0.95 - 0.12 * h + 0.06 * moss_m, 0.76, 0.98)
        n_str = 6.2

    elif style == "maple":
        # Richly furrowed cool ash-brown Bigleaf Maple hardwood bark + organic Oregon velvety moss cushions (28% cover)
        cracks = np.clip((np.abs(ridge_w * 2.0 - 1.0) - 0.10) * 2.8, 0.0, 1.0)
        furrow = np.clip(cracks * 0.62 + ridge2_w * 0.22 + n_fine * 0.16, 0.0, 1.0)
        h = np.power(furrow, 1.1)
        c_deep = np.array([0.085, 0.080, 0.070], dtype=np.float32)
        c_top = np.array([0.34, 0.32, 0.275], dtype=np.float32)
        alb = c_deep * (1.0 - h[..., None]) + c_top * h[..., None]
        moss_m = np.clip((n_moss_macro - 0.56) * 5.2, 0.0, 1.0) * np.clip((h - 0.22) * 2.5, 0.0, 1.0) * 0.76
        moss_col = np.array([0.16, 0.27, 0.095], dtype=np.float32) * (0.78 + 0.40 * n_moss_velvet[..., None])
        lich_m = np.clip((n_lichen - 0.70) * 5.5, 0.0, 1.0) * (1.0 - moss_m) * 0.50
        lich_col = np.array([0.48, 0.52, 0.46], dtype=np.float32)
        alb = alb * (1.0 - moss_m[..., None]) + moss_col * moss_m[..., None]
        alb = alb * (1.0 - lich_m[..., None]) + lich_col * lich_m[..., None]
        h = np.clip(h + moss_m * 0.10, 0.0, 1.0)
        rgh = np.clip(0.92 - 0.08 * h + 0.07 * moss_m, 0.78, 0.98)
        n_str = 5.4

    elif style == "oak":
        # Distinctive pale silvery-ash-grey blocky/scaly Oregon White Oak (Quercus garryana) bark!
        horiz_check = _tile_fbm(s, 12, 48, 3, rng, persistence=0.52)
        vert_pl = np.clip((np.abs(ridge_w * 2.0 - 1.0) - 0.12) * 3.0, 0.0, 1.0)
        cross_pl = np.clip((np.abs(horiz_check * 2.0 - 1.0) - 0.14) * 2.8, 0.0, 1.0)
        h = np.clip(vert_pl * 0.56 + cross_pl * 0.24 + n_fine * 0.20, 0.0, 1.0)
        c_deep = np.array([0.10, 0.095, 0.088], dtype=np.float32)
        c_top = np.array([0.48, 0.465, 0.43], dtype=np.float32)
        alb = c_deep * (1.0 - h[..., None]) + c_top * h[..., None]
        moss_m = np.clip((n_moss_macro - 0.60) * 5.0, 0.0, 1.0) * 0.56
        lich_m = np.clip((n_lichen - 0.66) * 5.2, 0.0, 1.0) * 0.44
        alb = alb * (1.0 - moss_m[..., None]) + (np.array([0.17, 0.26, 0.11], dtype=np.float32) * (0.80 + 0.36 * n_moss_velvet[..., None])) * moss_m[..., None]
        alb = alb * (1.0 - lich_m[..., None]) + np.array([0.54, 0.58, 0.50], dtype=np.float32) * lich_m[..., None]
        rgh = np.clip(0.93 - 0.10 * h, 0.78, 0.98)
        n_str = 5.8

    else:  # cherry
        # Smooth-lustrous mahogany-copper Prunus bark with crisp thin horizontal pale bronze lenticel dashes!
        horiz_grain = _tile_fbm(s, 8, 96, 4, rng, persistence=0.52)
        # Fine crisp horizontal lenticels (high vertical freq, narrow horizontal dash bands!)
        lent_row = _tile_noise(s, 22, 220, rng)
        lent_gate = _tile_noise(s, 10, 64, rng)
        lent_mask = np.clip((lent_row - 0.78) * 14.0, 0.0, 1.0) * np.clip((lent_gate - 0.42) * 3.8, 0.0, 1.0)
        crack_v = np.clip((0.20 - np.abs(ridge_w * 2.0 - 1.0)) * 4.5, 0.0, 1.0) * 0.42
        h = np.clip(0.54 + (horiz_grain - 0.5) * 0.20 + lent_mask * 0.24 - crack_v * 0.36 + n_fine * 0.06, 0.0, 1.0)
        c_base = np.array([0.24, 0.125, 0.092], dtype=np.float32)
        c_dark = np.array([0.10, 0.054, 0.044], dtype=np.float32)
        c_lent = np.array([0.58, 0.40, 0.27], dtype=np.float32)
        alb = c_base * (0.78 + 0.38 * horiz_grain[..., None])
        alb = alb * (1.0 - crack_v[..., None]) + c_dark * crack_v[..., None]
        alb = alb * (1.0 - lent_mask[..., None] * 0.82) + c_lent * (lent_mask[..., None] * 0.82)
        moss_m = np.clip((n_moss_macro - 0.66) * 5.2, 0.0, 1.0) * 0.46
        alb = alb * (1.0 - moss_m[..., None]) + (np.array([0.14, 0.22, 0.09], dtype=np.float32) * (0.8 + 0.35 * n_moss_velvet[..., None])) * moss_m[..., None]
        rgh = np.clip(0.64 + 0.20 * lent_mask + 0.16 * crack_v + 0.14 * moss_m, 0.50, 0.94)
        n_str = 3.6

    alb = np.clip(alb, 0.0, 1.0)
    nor = _height_to_normal(h, strength=n_str, wrap=True)
    p_alb = OUT_TEX / f"{stem}_albedo.png"
    p_nor = OUT_TEX / f"{stem}_normal.png"
    p_rgh = OUT_TEX / f"{stem}_roughness.png"
    _save_png(alb, p_alb, has_alpha=False)
    _save_png(nor, p_nor, has_alpha=False)
    _save_png(np.repeat(rgh[..., None], 3, axis=2), p_rgh, has_alpha=False)
    print(f"  Saved {stem}_{{albedo,normal,roughness}}.png (1024px seamless PNW bark)", flush=True)
    return p_alb, p_nor, p_rgh


# =============================================================================
# 4. 3D TREE BUILDER PRIMITIVES (BUTTRESS TRUNK, SPLINES, CUPPED CARDS, CUSTOM NORMALS)
# =============================================================================

class HeroTreeBuilder:
    def __init__(self, name: str):
        self.name = name
        self.bm = bmesh.new()
        self.uv = self.bm.loops.layers.uv.new("UVMap")
        self.uv2 = self.bm.loops.layers.uv.new("UVMap2")
        self.vtag = self.bm.verts.layers.int.new("vtag")
        # Metadata per vertex: (is_foliage, target_norm: Vector, r_ao, g_flut, b_var, a_sss)
        self.meta = []

    def _new_vert(self, co: Vector, is_foliage: bool, target_norm: Vector,
                  r_ao: float, g_flut: float, b_var: float, a_sss: float):
        v = self.bm.verts.new(co)
        v[self.vtag] = len(self.meta)
        self.meta.append((is_foliage, target_norm.copy(), r_ao, g_flut, b_var, a_sss))
        return v

    def add_spline_branch(self, pts_rads, segs: int, mat_idx: int = 0, v_scale: float = 0.42,
                          root_flare: bool = False, flare_lobes: int = 5, flare_amp: float = 0.34,
                          flare_phase: float = 0.0, cap_tip: bool = True, ao_base: float = 0.72):
        """
        Build a continuous parallel-transport spline tube with smooth rings and optional
        sculpted multi-lobe root collar flare seated cleanly at exact Z = 0.000!
        """
        if len(pts_rads) < 2:
            return
        n = len(pts_rads)
        rings = []
        v_cum = 0.0
        # Initial parallel-transport tangent & frame
        t0 = (pts_rads[1][0] - pts_rads[0][0]).normalized()
        ref = Vector((1.0, 0.0, 0.0)) if abs(t0.x) < 0.85 else Vector((0.0, 1.0, 0.0))
        bx = ref.cross(t0).normalized()
        by = t0.cross(bx).normalized()
        prev_t = t0

        for i, (pt, rad) in enumerate(pts_rads):
            if i > 0:
                v_cum += (pt - pts_rads[i - 1][0]).length * v_scale
            if i == 0:
                t_dir = t0
            elif i == n - 1:
                t_dir = (pt - pts_rads[i - 1][0]).normalized()
            else:
                t_dir = (pts_rads[i + 1][0] - pts_rads[i - 1][0]).normalized()

            # Parallel transport frame rotation (zero branch twist!)
            q = prev_t.rotation_difference(t_dir)
            bx = (q @ bx).normalized()
            by = t_dir.cross(bx).normalized()
            prev_t = t_dir

            ring = []
            frac_i = i / float(max(n - 1, 1))
            ao_v = min(1.0, ao_base + 0.25 * frac_i)
            for k in range(segs):
                a = math.tau * k / float(segs)
                n_dir = bx * math.cos(a) + by * math.sin(a)
                r_eff = rad
                if root_flare and i <= 1:
                    f_w = 1.0 if i == 0 else 0.35
                    lobe = 0.5 + 0.5 * math.cos(flare_lobes * a + flare_phase)
                    r_eff = rad * (1.0 + f_w * (0.18 + flare_amp * lobe))
                pos = pt + n_dir * r_eff
                if root_flare and i == 0:
                    pos.z = 0.0  # Exact ground contact: min_y == 0.000!
                v = self._new_vert(pos, False, n_dir, ao_v, 0.0, 0.5, 0.0)
                ring.append(v)
            rings.append((ring, v_cum))

        for i in range(n - 1):
            r0, v0 = rings[i]
            r1, v1 = rings[i + 1]
            for k in range(segs):
                nk = (k + 1) % segs
                f = self.bm.faces.new((r0[k], r0[nk], r1[nk], r1[k]))
                f.material_index = mat_idx
                f.smooth = True
                u0 = k / float(segs)
                u1 = (k + 1) / float(segs)
                f.loops[0][self.uv].uv = (u0, v0)
                f.loops[1][self.uv].uv = (u1, v0)
                f.loops[2][self.uv].uv = (u1, v1)
                f.loops[3][self.uv].uv = (u0, v1)

        if cap_tip and len(rings[-1][0]) >= 3:
            last_pt, _ = pts_rads[-1]
            t_end = (last_pt - pts_rads[-2][0]).normalized()
            tip_v = self._new_vert(last_pt + t_end * (pts_rads[-1][1] * 1.4), False, t_end, 0.95, 0.0, 0.5, 0.0)
            r_end, v_end = rings[-1]
            for k in range(segs):
                nk = (k + 1) % segs
                f = self.bm.faces.new((r_end[k], r_end[nk], tip_v))
                f.material_index = mat_idx
                f.smooth = True
                f.loops[0][self.uv].uv = (k / float(segs), v_end)
                f.loops[1][self.uv].uv = ((k + 1) / float(segs), v_end)
                f.loops[2][self.uv].uv = ((k + 0.5) / float(segs), v_end + 0.08)

    def add_conifer_bough_card(self, origin: Vector, forward: Vector, up_hint: Vector,
                               width: float, length: float, canopy_center: Vector,
                               droop: float = 0.22, arch: float = 0.14, ridge: float = 0.12,
                               ao: float = 0.85, var_seed: float = 0.5, sss: float = 0.85,
                               mat_idx: int = 1):
        """
        Doubly-curved 3x3 (8-tri) arched drooping conifer bough!
        Curves gracefully along length (upward arch -> natural droop -> slight sunlit tip lift)
        AND tents slightly across width so it never reads as a flat card from any angle!
        """
        fwd = forward.normalized()
        right = fwd.cross(up_hint)
        if right.length < 1e-4:
            right = fwd.cross(Vector((1.0, 0.0, 0.0)))
        right = right.normalized()
        up = right.cross(fwd).normalized()

        hw = width * 0.5
        rows = (
            (0.00, 0.72, 0.00, 0.16),  # (t_len, w_mult, z_off_frac, flutter)
            (0.50, 1.05, arch, 0.60),
            (1.00, 0.78, -droop, 1.00),
        )
        grid = []
        for t_len, w_m, z_off, flt in rows:
            row_v = []
            c_pt = origin + fwd * (length * t_len) + up * (length * z_off)
            for si, s_x in enumerate((-1.0, 0.0, 1.0)):
                # Tent ridge along center spine (s_x == 0 lifted)
                r_lift = ridge * width * (1.0 - abs(s_x))
                pos = c_pt + right * (s_x * hw * w_m) + up * r_lift
                # Canopy-centric outward normal biased gently upward (+Z)
                out_n = (pos - canopy_center)
                if out_n.length < 1e-4:
                    out_n = Vector((0.0, 0.0, 1.0))
                else:
                    out_n = (out_n.normalized() + Vector((0.0, 0.0, 0.42))).normalized()
                v_ao = min(1.0, ao * (0.84 + 0.16 * t_len))
                v = self._new_vert(pos, True, out_n, v_ao, flt, var_seed, sss)
                row_v.append((v, si * 0.5, t_len))
            grid.append(row_v)

        for r in range(2):
            for c_i in range(2):
                v00, u00, w00 = grid[r][c_i]
                v10, u10, w10 = grid[r][c_i + 1]
                v11, u11, w11 = grid[r + 1][c_i + 1]
                v01, u01, w01 = grid[r + 1][c_i]
                f = self.bm.faces.new((v00, v10, v11, v01))
                f.material_index = mat_idx
                f.smooth = True
                for lp, uv_c in zip(f.loops, ((u00, w00), (u10, w10), (u11, w11), (u01, w01))):
                    lp[self.uv].uv = uv_c

    def add_cupped_cluster_card(self, center: Vector, forward: Vector, up_hint: Vector,
                                width: float, length: float, dome_center: Vector,
                                cup_depth: float = 0.24, ao: float = 0.85,
                                flutter_base: float = 0.45, var_seed: float = 0.5,
                                sss: float = 0.88, mat_idx: int = 1):
        """
        5-vertex doubly-curved cupped botanical foliage card (4 tris)!
        Curves simultaneously in BOTH X and Y like a natural cupped leaf cluster, enabling
        500–650 lush multi-angled cards per broadleaf tree inside a fast 3,400–3,800 tri budget!
        """
        fwd = forward.normalized()
        right = fwd.cross(up_hint)
        if right.length < 1e-4:
            right = fwd.cross(Vector((1.0, 0.0, 0.0)))
        right = right.normalized()
        up = right.cross(fwd).normalized()

        hw = width * 0.5
        hl = length * 0.5
        cup = cup_depth * min(width, length)

        # Base of card (UV.y = 0) sits toward twig attachment; tip (UV.y = 1) sweeps outward!
        p_bl = center - right * hw - fwd * hl - up * cup * 0.55
        p_br = center + right * hw - fwd * hl - up * cup * 0.55
        p_tr = center + right * hw + fwd * hl - up * cup * 0.85
        p_tl = center - right * hw + fwd * hl - up * cup * 0.85
        p_mid = center + up * cup * 0.80

        def _cnorm(p: Vector) -> Vector:
            d = p - dome_center
            if d.length < 1e-4:
                return Vector((0.0, 0.0, 1.0))
            return (d.normalized() + Vector((0.0, 0.0, 0.36))).normalized()

        fl_low = min(1.0, flutter_base * 0.45)
        fl_mid = min(1.0, flutter_base * 0.80)
        fl_tip = min(1.0, flutter_base * 1.15 + 0.15)

        v_bl = self._new_vert(p_bl, True, _cnorm(p_bl), ao * 0.86, fl_low, var_seed, sss * 0.88)
        v_br = self._new_vert(p_br, True, _cnorm(p_br), ao * 0.86, fl_low, var_seed, sss * 0.88)
        v_tr = self._new_vert(p_tr, True, _cnorm(p_tr), min(1.0, ao * 1.04), fl_tip, var_seed, sss)
        v_tl = self._new_vert(p_tl, True, _cnorm(p_tl), min(1.0, ao * 1.04), fl_tip, var_seed, sss)
        v_c = self._new_vert(p_mid, True, _cnorm(p_mid), ao, fl_mid, var_seed, sss * 0.94)

        tris = (
            ((v_bl, v_br, v_c), ((0.0, 0.0), (1.0, 0.0), (0.5, 0.5))),
            ((v_br, v_tr, v_c), ((1.0, 0.0), (1.0, 1.0), (0.5, 0.5))),
            ((v_tr, v_tl, v_c), ((1.0, 1.0), (0.0, 1.0), (0.5, 0.5))),
            ((v_tl, v_bl, v_c), ((0.0, 1.0), (0.0, 0.0), (0.5, 0.5))),
        )
        for vs, uvs in tris:
            f = self.bm.faces.new(vs)
            f.material_index = mat_idx
            f.smooth = True
            for lp, uv_c in zip(f.loops, uvs):
                lp[self.uv].uv = uv_c

    def build_object(self, target_height: float, mat_bark, mat_foliage,
                     normal_blend: float = 0.78) -> tuple:
        """
        Triangulate, normalize exact min_z == 0.000 & exact max_z == target_height,
        apply canopy-blended custom split normals + `Color` vertex attribute, and return (obj, stats).
        """
        # 1. Exact grounding & uniform height normalization BEFORE mesh conversion
        min_z = min(v.co.z for v in self.bm.verts)
        max_z = max(v.co.z for v in self.bm.verts)
        cur_h = max(max_z - min_z, 1e-4)
        scale = target_height / cur_h
        for v in self.bm.verts:
            v.co.x *= scale
            v.co.y *= scale
            v.co.z = max(0.0, (v.co.z - min_z) * scale)

        # Snap any root base vertices within 2 mm of ground strictly to 0.000
        for v in self.bm.verts:
            if v.co.z < 0.002:
                v.co.z = 0.0

        # 2. Clean triangulation for exact triangle count & tangent stability
        bmesh.ops.triangulate(self.bm, faces=self.bm.faces)

        # Capture vertex tag mapping before freeing bmesh (indices are preserved in to_mesh)
        self.bm.verts.ensure_lookup_table()
        v_meta_ordered = [self.meta[v[self.vtag]] for v in self.bm.verts]

        me = bpy.data.meshes.new(f"{self.name}_Mesh")
        self.bm.to_mesh(me)
        self.bm.free()
        me.update()

        # 3. Assign the 2 standard surfaces: Slot 0 = Bark, Slot 1 = Foliage
        me.materials.append(mat_bark)
        me.materials.append(mat_foliage)

        # 4. Bake Canopy-Centric Blended Custom Split Normals, Neutral Greyscale AO Color (`COLOR_0`),
        #    AND `UVMap2` (`TEXCOORD_1` -> UV2.x = wind flutter weight, UV2.y = per-cluster hue seed)!
        #    Keeping COLOR_0 neutral greyscale (ao, ao, ao, sss) prevents any StandardMaterial3D tinting
        #    on bark OR foliage while giving full AO + SSS + Wind + Variation to foliage_wind_sss.gdshader!
        loop_normals = []
        ca = me.color_attributes.new(name="Color", type="BYTE_COLOR", domain="CORNER")
        me.color_attributes.active_color = ca
        uv2_data = me.uv_layers["UVMap2"].data

        for poly in me.polygons:
            f_norm = poly.normal
            for li in poly.loop_indices:
                vi = me.loops[li].vertex_index
                is_fol, target_n, r_ao, g_flut, b_var, a_sss = v_meta_ordered[vi]
                if is_fol:
                    fn = f_norm if f_norm.dot(target_n) >= 0.0 else -f_norm
                    blended = (fn * (1.0 - normal_blend) + target_n * normal_blend)
                    if blended.length < 1e-4:
                        blended = target_n
                    else:
                        blended.normalize()
                    loop_normals.append(tuple(blended))
                    ao_c = max(0.45, min(1.0, r_ao))
                    ca.data[li].color = (ao_c, ao_c, ao_c, max(0.45, min(1.0, a_sss)))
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
        bark_tris = sum(1 for p in me.polygons if p.material_index == 0)
        fol_tris = sum(1 for p in me.polygons if p.material_index == 1)
        stats = {
            "tris": len(me.loop_triangles),
            "bark_tris": bark_tris,
            "foliage_tris": fol_tris,
            "min_z": min(zs),
            "max_z": max(zs),
            "width_x": max(xs) - min(xs),
            "width_y": max(ys) - min(ys),
        }
        return ob, stats


def _make_pbr_material(name: str, alb_path: Path, nor_path: Path, rgh_path: Path,
                       alpha_clip: bool = False, roughness: float = 0.85):
    mat = bpy.data.materials.new(name)
    if mat.node_tree is None:
        mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = 0.0
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    if alb_path and alb_path.exists():
        t_alb = nt.nodes.new("ShaderNodeTexImage")
        t_alb.image = bpy.data.images.load(str(alb_path), check_existing=True)
        nt.links.new(t_alb.outputs["Color"], bsdf.inputs["Base Color"])
        if alpha_clip:
            nt.links.new(t_alb.outputs["Alpha"], bsdf.inputs["Alpha"])
            if hasattr(mat, "alpha_threshold"):
                mat.alpha_threshold = 0.42
            if hasattr(mat, "use_backface_culling"):
                mat.use_backface_culling = False
    if nor_path and nor_path.exists():
        t_nor = nt.nodes.new("ShaderNodeTexImage")
        t_nor.image = bpy.data.images.load(str(nor_path), check_existing=True)
        t_nor.image.colorspace_settings.name = "Non-Color"
        nmap = nt.nodes.new("ShaderNodeNormalMap")
        nmap.inputs["Strength"].default_value = 0.85
        nt.links.new(t_nor.outputs["Color"], nmap.inputs["Color"])
        nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])
    if rgh_path and rgh_path.exists():
        t_rgh = nt.nodes.new("ShaderNodeTexImage")
        t_rgh.image = bpy.data.images.load(str(rgh_path), check_existing=True)
        t_rgh.image.colorspace_settings.name = "Non-Color"
        nt.links.new(t_rgh.outputs["Color"], bsdf.inputs["Roughness"])
    return mat


def _export_glb(ob, filepath: Path):
    bpy.ops.object.select_all(action="DESELECT")
    ob.hide_viewport = False
    ob.hide_set(False)
    ob.select_set(True)
    bpy.ops.export_scene.gltf(
        filepath=str(filepath),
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


# =============================================================================
# 5. BUILD THE 4 BOTANICALLY ACCURATE PACIFIC NORTHWEST HERO TREES
# =============================================================================

def _build_douglas_fir(tex: dict) -> dict:
    """
    1. PACIFIC NORTHWEST DOUGLAS FIR (Pseudotsuga menziesii) — 14.00 m nominal
    Towering conical spire with mossy flared buttress trunk, bare lower bole with weathered
    lower stubs, 16 irregular whorls of curved woody bough arms clothed in tiered drooping
    arched needle boughs + ragged sunlit crown spire!
    """
    _clear_scene()
    rng = random.Random(45510)
    tb = HeroTreeBuilder("V10_Tree_DouglasFir")

    # Sculpted curved trunk from exact Z=0.000 up to Z=13.55m
    trunk_pts = [
        (Vector((0.00, 0.00, 0.00)), 0.34),
        (Vector((0.02, -0.01, 0.55)), 0.28),
        (Vector((0.06, -0.03, 1.90)), 0.245),
        (Vector((0.10, 0.02, 4.10)), 0.205),
        (Vector((0.08, 0.06, 6.70)), 0.160),
        (Vector((0.03, 0.04, 9.40)), 0.110),
        (Vector((0.00, 0.01, 11.75)), 0.062),
        (Vector((0.00, 0.00, 13.45)), 0.022),
    ]
    tb.add_spline_branch(trunk_pts, segs=10, mat_idx=0, v_scale=0.35,
                         root_flare=True, flare_lobes=6, flare_amp=0.36, flare_phase=0.4, ao_base=0.68)

    def _trunk_xy(z: float) -> Vector:
        for i in range(len(trunk_pts) - 1):
            p0, _ = trunk_pts[i]
            p1, _ = trunk_pts[i + 1]
            if p0.z <= z <= p1.z:
                t = (z - p0.z) / max(p1.z - p0.z, 1e-4)
                return p0.lerp(p1, t)
        return Vector((0.0, 0.0, z))

    # 5 short weathered bare lower branch stubs along lower bole (Z=1.7..2.7m)
    for si in range(5):
        sz = 1.65 + si * 0.22 + rng.uniform(-0.06, 0.06)
        sa = math.tau * si / 5.0 + rng.uniform(-0.3, 0.3)
        base = _trunk_xy(sz)
        dir_v = Vector((math.cos(sa), math.sin(sa), rng.uniform(-0.32, -0.10))).normalized()
        sl = rng.uniform(0.38, 0.72)
        tb.add_spline_branch([
            (base, 0.042),
            (base + dir_v * (sl * 0.6), 0.026),
            (base + dir_v * sl, 0.012),
        ], segs=5, mat_idx=0, v_scale=0.7, ao_base=0.62)

    canopy_center = Vector((0.04, 0.02, 7.6))

    # 16 irregular natural whorls of drooping woody boughs + arched needle sprays (Z=2.6..13.2m)
    n_tiers = 16
    for tier in range(n_tiers):
        frac = tier / float(n_tiers - 1)
        z = 2.65 + frac * 10.45
        # Classic PNW Douglas Fir tapered spire profile with organic irregularity
        profile = math.pow(1.0 - frac * 0.86, 0.92) * (0.90 + 0.18 * math.sin(tier * 2.15))
        b_len = 0.58 + 2.95 * profile
        n_boughs = max(4, int(round(9.5 - frac * 5.2)))

        for bi in range(n_boughs):
            ang = math.tau * (bi + rng.uniform(-0.20, 0.20)) / n_boughs + tier * 0.74
            z_j = z + rng.uniform(-0.22, 0.22)
            base = _trunk_xy(z_j)
            # Lower boughs sweep down then curve up at tips; upper boughs angle skyward!
            pitch = -0.34 + frac * 0.82 + rng.uniform(-0.08, 0.08)
            rad_dir = Vector((math.cos(ang), math.sin(ang), 0.0))
            b_dir = (rad_dir * math.cos(pitch) + Vector((0.0, 0.0, math.sin(pitch)))).normalized()
            cur_len = b_len * rng.uniform(0.84, 1.14)
            vseed = rng.random()

            # Real visible woody bough arm for lower & mid whorls (clean 4-sided bough core -> saves tris for dense foliage!)
            if frac < 0.72 and (bi % 2 == 0 or frac < 0.35):
                arm_l = cur_len * 0.58
                p1 = base + b_dir * (arm_l * 0.52) + Vector((0.0, 0.0, -0.10 * (1.0 - frac)))
                p2 = base + b_dir * arm_l + Vector((0.0, 0.0, -0.04 + 0.08 * frac))
                r0 = 0.055 * (1.0 - 0.55 * frac)
                tb.add_spline_branch([(base, r0), (p1, r0 * 0.60), (p2, r0 * 0.26)],
                                     segs=4, mat_idx=0, v_scale=0.6, ao_base=0.58 + 0.2 * frac)

            # Primary sweeping 8-tri arched conifer bough card
            ao_t = 0.56 + 0.40 * frac
            b_wid = cur_len * (0.78 + 0.14 * (1.0 - frac))
            tb.add_conifer_bough_card(
                origin=base + rad_dir * 0.06,
                forward=b_dir,
                up_hint=Vector((0.0, 0.0, 1.0)),
                width=b_wid,
                length=cur_len * 1.08,
                canopy_center=canopy_center,
                droop=max(0.04, 0.22 * (1.0 - frac * 0.85)),
                arch=0.14,
                ridge=0.15,
                ao=ao_t,
                var_seed=vseed,
                sss=0.72 + 0.26 * frac,
            )

            # Cross-angled volumetric fill bough (tilted ~48 deg) so NO flat pancake look from side/below!
            if cur_len > 1.05:
                side_up = (Vector((-math.sin(ang) * 0.62, math.cos(ang) * 0.62, 0.78))).normalized()
                tb.add_cupped_cluster_card(
                    center=base + b_dir * (cur_len * 0.54) + Vector((0.0, 0.0, 0.05)),
                    forward=b_dir,
                    up_hint=side_up,
                    width=b_wid * 0.88,
                    length=cur_len * 0.86,
                    dome_center=canopy_center,
                    cup_depth=0.22,
                    ao=ao_t * 0.90,
                    flutter_base=0.45 + 0.45 * frac,
                    var_seed=rng.random(),
                    sss=0.78 + 0.20 * frac,
                )

            # Lush fanned lateral sub-sprays on fuller lower-to-mid boughs (breaks up circular silhouette!)
            if frac < 0.78 and cur_len > 1.35:
                for sub_s in (-1.0, 1.0):
                    if rng.random() > 0.76:
                        continue
                    sang = ang + sub_s * rng.uniform(0.32, 0.52)
                    sdir = Vector((math.cos(sang), math.sin(sang), pitch + 0.08)).normalized()
                    sorig = base + b_dir * (cur_len * 0.44)
                    tb.add_cupped_cluster_card(
                        center=sorig + sdir * (cur_len * 0.34),
                        forward=sdir,
                        up_hint=Vector((0.0, 0.0, 1.0)),
                        width=b_wid * 0.68,
                        length=cur_len * 0.68,
                        dome_center=canopy_center,
                        cup_depth=0.20,
                        ao=min(1.0, ao_t + 0.06),
                        flutter_base=0.65,
                        var_seed=rng.random(),
                        sss=0.88,
                    )

    # Feathered spire leader crown (Z=12.4..14.0m)
    for k in range(6):
        ang = math.tau * k / 6.0 + 0.25
        fdir = Vector((math.cos(ang) * 0.24, math.sin(ang) * 0.24, 0.97)).normalized()
        up_h = Vector((-math.sin(ang), math.cos(ang), 0.15)).normalized()
        tb.add_conifer_bough_card(
            origin=Vector((0.0, 0.0, 12.25 + (k % 2) * 0.38)),
            forward=fdir,
            up_hint=up_h,
            width=0.92,
            length=1.65,
            canopy_center=Vector((0.0, 0.0, 12.6)),
            droop=0.05,
            arch=0.08,
            ridge=0.14,
            ao=0.96,
            var_seed=rng.random(),
            sss=0.96,
        )

    m_bark = _make_pbr_material("Mat_V10_Bark_Conifer", *tex["douglas_fir_bark"], alpha_clip=False, roughness=0.92)
    m_fol = _make_pbr_material("Mat_V10_Foliage_DouglasFir_Needles", *tex["douglas_fir_foliage"], alpha_clip=True, roughness=0.76)
    ob, stats = tb.build_object(14.00, m_bark, m_fol, normal_blend=0.64)
    out_p = OUT_ASSETS / "v10_tree_douglas_fir.glb"
    _export_glb(ob, out_p)
    stats["path"] = str(out_p)
    stats["mb"] = out_p.stat().st_size / 1e6
    return stats


def _populate_subcrown_puff(tb: HeroTreeBuilder, rng: random.Random, puff_center: Vector,
                            tree_center: Vector, rx: float, rz: float, n_cards: int,
                            card_scale: float, base_ao: float, base_flutter: float,
                            sss_val: float, cup_depth: float = 0.26):
    """
    Populate a lush 3D rounded botanical sub-crown cloud around a branch tip using layered:
      - Tangential dome cards (smooth billowing outer crown silhouette & lush aerial view!)
      - Outward-spraying scalloped rim cards (feathery irregular leaf-lobe edge against sky!)
      - Interior crossed fill cards (solid lush depth when looking UP from beneath the tree!)
    """
    # Blend local puff center & whole-tree center for cohesive yet sculptural lighting!
    norm_origin = puff_center.lerp(tree_center, 0.45)

    for ci in range(n_cards):
        # Fibonacci-jittered spherical shell distribution (zero clumping, zero bald spots!)
        golden = math.pi * (3.0 - math.sqrt(5.0))
        y_u = 1.0 - 2.0 * ((ci + 0.5) / float(n_cards))
        # Bias slightly away from the very bottom so branches remain visibly framed underneath
        y_s = max(-0.55, y_u * 0.85 + 0.16)
        r_ring = math.sqrt(max(0.0, 1.0 - y_s * y_s))
        theta = ci * golden + rng.uniform(-0.35, 0.35)
        uvec = Vector((math.cos(theta) * r_ring, math.sin(theta) * r_ring, y_s)).normalized()

        shell_f = rng.uniform(0.58, 1.05) if ci < n_cards - 2 else rng.uniform(0.18, 0.50)
        cpos = puff_center + Vector((uvec.x * rx * shell_f, uvec.y * rx * shell_f, uvec.z * rz * shell_f))

        # Mix card orientations: 55% outward billowing spray, 30% canopy-tangent cap, 15% interior cross!
        mode = ci % 6
        if mode in (0, 2, 4):
            # Outward radiating spray
            fdir = (uvec + Vector((rng.uniform(-0.35, 0.35), rng.uniform(-0.35, 0.35), rng.uniform(-0.20, 0.35)))).normalized()
            up_h = Vector((rng.uniform(-0.45, 0.45), rng.uniform(-0.45, 0.45), 1.0)).normalized()
        elif mode in (1, 3):
            # Tangential horizontal/sloped dome shingle (gorgeous overhead & 3/4 silhouette!)
            tang = uvec.cross(Vector((0.0, 0.0, 1.0)))
            if tang.length < 0.1:
                tang = Vector((1.0, 0.0, 0.0))
            tang.normalize()
            fdir = (tang * rng.choice((-1.0, 1.0)) + uvec * 0.35).normalized()
            up_h = (uvec + Vector((0.0, 0.0, 0.55))).normalized()
        else:
            # Crossed vertical-ish interior depth fill
            a_c = rng.uniform(0.0, math.tau)
            fdir = Vector((math.cos(a_c), math.sin(a_c), rng.uniform(-0.35, 0.55))).normalized()
            up_h = Vector((-math.sin(a_c) * 0.75, math.cos(a_c) * 0.75, 0.65)).normalized()

        w = card_scale * rng.uniform(0.84, 1.24)
        l = card_scale * rng.uniform(0.88, 1.28)
        # AO brighter toward outer upper crown, richer shadow deep inside!
        radial_h = max(0.0, (cpos.z - (tree_center.z - 2.5)) / 5.5)
        ao_v = max(0.42, min(1.0, base_ao * (0.76 + 0.24 * shell_f) * (0.85 + 0.20 * radial_h)))
        tb.add_cupped_cluster_card(
            center=cpos,
            forward=fdir,
            up_hint=up_h,
            width=w,
            length=l,
            dome_center=norm_origin,
            cup_depth=cup_depth,
            ao=ao_v,
            flutter_base=min(1.0, base_flutter * (0.65 + 0.35 * shell_f)),
            var_seed=rng.random(),
            sss=sss_val * (0.82 + 0.18 * shell_f),
        )


def _build_bigleaf_maple(tex: dict) -> dict:
    """
    2. PACIFIC NORTHWEST BIGLEAF MAPLE (Acer macrophyllum) — 10.50 m nominal
    Grand overarching Portland street & park canopy! Mossy buttressed trunk dividing at 2.7m
    into 7 ascending structural limbs, 21 secondary & 28 tertiary curved branches, crowned by
    a lush multi-tiered billowing dome of cupped Bigleaf Maple sub-crowns!
    """
    _clear_scene()
    rng = random.Random(97214)
    tb = HeroTreeBuilder("V10_Tree_BigleafMaple")

    # Stout mossy buttressed trunk with gentle organic lean up to main fork (Z=0.0..3.15m)
    trunk_pts = [
        (Vector((0.00, 0.00, 0.00)), 0.36),
        (Vector((0.03, -0.02, 0.55)), 0.30),
        (Vector((0.08, -0.04, 1.55)), 0.265),
        (Vector((0.06, 0.04, 2.55)), 0.24),
        (Vector((0.02, 0.06, 3.25)), 0.21),
    ]
    tb.add_spline_branch(trunk_pts, segs=10, mat_idx=0, v_scale=0.38,
                         root_flare=True, flare_lobes=5, flare_amp=0.40, flare_phase=0.8, ao_base=0.66)

    sub_crowns = []  # (center, rx, rz, n_cards, card_scale, ao, flutter)

    # 7 grand spreading primary limbs + arched secondary & tertiary forks (graceful ~9.8m spread for 10.5m crown!)
    for i in range(7):
        ang = math.tau * i / 7.0 + rng.uniform(-0.18, 0.18)
        pitch = rng.uniform(0.68, 1.02)
        l1 = rng.uniform(2.15, 2.85)
        z_fork = 2.75 + (i % 3) * 0.26
        p0 = Vector((0.04, 0.03, z_fork))
        dir1 = Vector((math.cos(ang) * math.cos(pitch), math.sin(ang) * math.cos(pitch), math.sin(pitch)))
        p_mid = p0 + dir1 * (l1 * 0.52) + Vector((0.0, 0.0, 0.20))
        p1 = p0 + dir1 * l1 + Vector((rng.uniform(-0.15, 0.15), rng.uniform(-0.15, 0.15), 0.10))
        tb.add_spline_branch([(p0, 0.155), (p_mid, 0.112), (p1, 0.078)],
                             segs=6, mat_idx=0, v_scale=0.48, ao_base=0.64)

        # Mid-limb interior canopy puff
        sub_crowns.append((p1 + Vector((0.0, 0.0, 0.35)), 1.25, 1.05, 14, 1.48, 0.78, 0.65))

        # 2–3 secondary limbs forking outward and upward from each primary limb
        subs = (-0.50, 0.04, 0.54) if (i % 2 == 0) else (-0.44, 0.46)
        for s_off in subs:
            sang = ang + s_off + rng.uniform(-0.14, 0.14)
            spitch = rng.uniform(0.36, 0.84)
            l2 = rng.uniform(1.55, 2.15)
            d2 = Vector((math.cos(sang) * math.cos(spitch), math.sin(sang) * math.cos(spitch), math.sin(spitch)))
            pm2 = p1 + d2 * (l2 * 0.52) + Vector((0.0, 0.0, 0.16))
            p2 = p1 + d2 * l2
            tb.add_spline_branch([(p1, 0.075), (pm2, 0.048), (p2, 0.025)],
                                 segs=5, mat_idx=0, v_scale=0.58, ao_base=0.72)

            # Outer scalloped maple sub-crown puff around every secondary tip!
            sub_crowns.append((p2 + d2 * 0.28, 1.40, 1.15, 19, 1.56, 0.88, 0.85))

            # Fine tertiary twigs reaching into the upper/outer dome
            for t_s in (-0.42, 0.42):
                if rng.random() > 0.46:
                    continue
                tang = sang + t_s
                tpitch = rng.uniform(0.30, 0.78)
                l3 = rng.uniform(0.85, 1.25)
                d3 = Vector((math.cos(tang) * math.cos(tpitch), math.sin(tang) * math.cos(tpitch), math.sin(tpitch)))
                p3 = p2 + d3 * l3
                tb.add_spline_branch([(p2, 0.025), (p3, 0.011)], segs=4, mat_idx=0, v_scale=0.7, ao_base=0.78)
                sub_crowns.append((p3, 1.05, 0.88, 12, 1.38, 0.94, 0.96))

    # Central ascending upper crown leader + 3 high dome puffs (gives stately 10.5m overarching arch!)
    lead_pts = [
        (Vector((0.02, 0.06, 3.20)), 0.175),
        (Vector((-0.06, 0.10, 5.25)), 0.125),
        (Vector((0.04, 0.04, 7.25)), 0.075),
        (Vector((0.00, 0.02, 8.85)), 0.032),
    ]
    tb.add_spline_branch(lead_pts, segs=6, mat_idx=0, v_scale=0.45, ao_base=0.68)
    for ca, cr, cz in ((0.4, 1.05, 8.35), (2.5, 1.15, 8.50), (4.6, 1.05, 8.30)):
        p_t = Vector((math.cos(ca) * cr, math.sin(ca) * cr, cz))
        tb.add_spline_branch([(Vector((0.04, 0.04, 7.0)), 0.065), (p_t, 0.022)],
                             segs=5, mat_idx=0, v_scale=0.55, ao_base=0.76)
        sub_crowns.append((p_t + Vector((0.0, 0.0, 0.55)), 1.45, 1.22, 18, 1.54, 0.96, 0.94))
    sub_crowns.append((Vector((0.0, 0.0, 9.35)), 1.45, 1.12, 20, 1.50, 1.00, 1.00))

    tree_center = Vector((0.0, 0.0, 6.35))
    for (pc, rx, rz, nc, cs, ao, fl) in sub_crowns:
        _populate_subcrown_puff(tb, rng, pc, tree_center, rx, rz, nc, cs, ao, fl, sss_val=0.92, cup_depth=0.25)

    m_bark = _make_pbr_material("Mat_V10_Bark_Hardwood", *tex["bigleaf_maple_bark"], alpha_clip=False, roughness=0.90)
    m_fol = _make_pbr_material("Mat_V10_Foliage_BigleafMaple_Leaves", *tex["bigleaf_maple_foliage"], alpha_clip=True, roughness=0.76)
    ob, stats = tb.build_object(10.50, m_bark, m_fol, normal_blend=0.66)
    out_p = OUT_ASSETS / "v10_tree_bigleaf_maple.glb"
    _export_glb(ob, out_p)
    stats["path"] = str(out_p)
    stats["mb"] = out_p.stat().st_size / 1e6
    return stats


def _build_oregon_oak(tex: dict) -> dict:
    """
    3. OREGON WHITE OAK (Quercus garryana) — 10.00 m nominal
    Iconic gnarled wide-spreading Pacific NW oak! Stout scaly silvery-grey buttressed trunk with
    characterful crooked bends, dramatic low spreading elbowed limbs, and distinct cloud-like
    layered foliage pads with visible sculptural negative space showing off the gnarled oak skeleton!
    """
    _clear_scene()
    rng = random.Random(97215)
    tb = HeroTreeBuilder("V10_Tree_OregonOak")

    # Stout, rugged, slightly crooked Oregon White Oak trunk (Z=0.0..3.1m)
    trunk_pts = [
        (Vector((0.00, 0.00, 0.00)), 0.42),
        (Vector((-0.05, 0.03, 0.60)), 0.34),
        (Vector((-0.14, 0.09, 1.55)), 0.30),
        (Vector((-0.06, -0.04, 2.45)), 0.27),
        (Vector((0.04, -0.02, 3.15)), 0.23),
    ]
    tb.add_spline_branch(trunk_pts, segs=10, mat_idx=0, v_scale=0.36,
                         root_flare=True, flare_lobes=6, flare_amp=0.45, flare_phase=1.3, ao_base=0.68)

    oak_pads = []  # Wide, horizontal cloud-like oak foliage pads!

    # 6 heavy crooked spreading oak boughs (stately broad ~11.2m crown spread for 10.0m height!)
    for i in range(6):
        ang = math.tau * i / 6.0 + rng.uniform(-0.22, 0.22)
        pitch_a = rng.uniform(0.36, 0.72)
        l1 = rng.uniform(2.15, 2.85)
        z_start = 2.40 + (i % 3) * 0.32
        p0 = Vector((-0.03, 0.01, z_start))
        d_a = Vector((math.cos(ang) * math.cos(pitch_a), math.sin(ang) * math.cos(pitch_a), math.sin(pitch_a)))
        p_elbow = p0 + d_a * (l1 * 0.50) + Vector((math.sin(ang) * rng.uniform(-0.34, 0.34),
                                                   -math.cos(ang) * rng.uniform(-0.34, 0.34),
                                                   rng.uniform(-0.14, 0.14)))
        pitch_b = pitch_a + rng.uniform(0.14, 0.34)
        d_b = Vector((math.cos(ang + rng.uniform(-0.2, 0.2)) * math.cos(pitch_b),
                      math.sin(ang + rng.uniform(-0.2, 0.2)) * math.cos(pitch_b),
                      math.sin(pitch_b)))
        p1 = p_elbow + d_b * (l1 * 0.54)
        tb.add_spline_branch([(p0, 0.175), (p_elbow, 0.132), (p1, 0.088)],
                             segs=6, mat_idx=0, v_scale=0.46, ao_base=0.66)

        # 3 twisted secondary oak arms fanning into broad flattened horizontal cloud pads!
        for sub_idx, s_off in enumerate((-0.56, 0.05, 0.56)):
            sang = ang + s_off + rng.uniform(-0.16, 0.16)
            spitch = rng.uniform(0.24, 0.68)
            l2 = rng.uniform(1.35, 1.95)
            d2 = Vector((math.cos(sang) * math.cos(spitch), math.sin(sang) * math.cos(spitch), math.sin(spitch)))
            pm2 = p1 + d2 * (l2 * 0.48) + Vector((0.0, 0.0, rng.uniform(-0.14, 0.16)))
            p2 = p1 + d2 * l2 + Vector((0.0, 0.0, 0.16))
            tb.add_spline_branch([(p1, 0.080), (pm2, 0.050), (p2, 0.025)],
                                 segs=5, mat_idx=0, v_scale=0.56, ao_base=0.72)

            # Wide flattened oak cloud pad (rx > rz for authentic stately broad oak silhouette!)
            oak_pads.append((p2 + Vector((0.0, 0.0, 0.24)), 1.48, 0.98, 25, 1.48, 0.86, 0.80))

            if sub_idx == 1 and rng.random() < 0.72:
                tang = sang + rng.uniform(-0.32, 0.32)
                p3 = p2 + Vector((math.cos(tang) * 0.88, math.sin(tang) * 0.88, rng.uniform(0.22, 0.65)))
                tb.add_spline_branch([(p2, 0.025), (p3, 0.011)], segs=4, mat_idx=0, v_scale=0.65, ao_base=0.78)
                oak_pads.append((p3, 1.12, 0.80, 15, 1.32, 0.94, 0.90))

    # Gnarled central upper oak crown forks (broad flat-topped dome ~10.0m tall!)
    top_pts = [
        (Vector((0.04, -0.02, 3.10)), 0.19),
        (Vector((0.18, 0.10, 4.95)), 0.14),
        (Vector((-0.08, 0.14, 6.65)), 0.095),
        (Vector((0.05, -0.06, 8.05)), 0.045),
    ]
    tb.add_spline_branch(top_pts, segs=6, mat_idx=0, v_scale=0.45, ao_base=0.68)
    for k in range(4):
        ka = k * math.pi * 0.5 + 0.35
        pk_s = Vector((-0.04, 0.08, 6.50))
        pk_e = pk_s + Vector((math.cos(ka) * 1.55, math.sin(ka) * 1.55, rng.uniform(1.15, 1.65)))
        tb.add_spline_branch([(pk_s, 0.072), (pk_s.lerp(pk_e, 0.5) + Vector((0, 0, 0.2)), 0.046), (pk_e, 0.022)],
                             segs=5, mat_idx=0, v_scale=0.55, ao_base=0.76)
        oak_pads.append((pk_e + Vector((0.0, 0.0, 0.35)), 1.58, 1.05, 25, 1.50, 0.95, 0.88))
    oak_pads.append((Vector((0.0, 0.0, 8.85)), 1.68, 1.00, 28, 1.48, 1.00, 0.95))

    tree_center = Vector((0.0, 0.0, 5.85))
    for (pc, rx, rz, nc, cs, ao, fl) in oak_pads:
        _populate_subcrown_puff(tb, rng, pc, tree_center, rx, rz, nc, cs, ao, fl, sss_val=0.86, cup_depth=0.26)

    m_bark = _make_pbr_material("Mat_V10_Bark_Oak", *tex["oregon_oak_bark"], alpha_clip=False, roughness=0.92)
    m_fol = _make_pbr_material("Mat_V10_Foliage_OregonOak_Leaves", *tex["oregon_oak_foliage"], alpha_clip=True, roughness=0.74)
    ob, stats = tb.build_object(10.00, m_bark, m_fol, normal_blend=0.66)
    out_p = OUT_ASSETS / "v10_tree_oregon_oak.glb"
    _export_glb(ob, out_p)
    stats["path"] = str(out_p)
    stats["mb"] = out_p.stat().st_size / 1e6
    return stats


def _build_flowering_cherry(tex: dict) -> dict:
    """
    4. PORTLAND FLOWERING CHERRY (Prunus serrulata — Kwanzan / Yoshino) — 8.80 m nominal
    Graceful ascending vase-shaped ornamental street tree! Warm mahogany lenticel trunk forking
    cleanly at ~2.0m into 6 sweeping vase-form ascending limbs arching gently outward into
    billowing backlit clouds of pink-white Portland spring cherry blossoms!
    """
    _clear_scene()
    rng = random.Random(97232)
    tb = HeroTreeBuilder("V10_Tree_FloweringCherry")

    # Elegant mahogany-bark cherry trunk up to clean low vase fork (Z=0.0..2.25m)
    trunk_pts = [
        (Vector((0.00, 0.00, 0.00)), 0.27),
        (Vector((0.02, -0.02, 0.45)), 0.22),
        (Vector((0.05, -0.03, 1.30)), 0.195),
        (Vector((0.02, 0.02, 2.25)), 0.18),
    ]
    tb.add_spline_branch(trunk_pts, segs=10, mat_idx=0, v_scale=0.42,
                         root_flare=True, flare_lobes=5, flare_amp=0.32, flare_phase=0.2, ao_base=0.72)

    blossom_clouds = []

    # 6 graceful curved spreading vase-form cherry limbs (~9.4m organic umbrella for 8.8m height!)
    for i in range(6):
        ang = math.tau * i / 6.0 + rng.uniform(-0.18, 0.18)
        z_fork = 1.85 + (i % 3) * 0.24
        p0 = Vector((0.02, 0.01, z_fork))
        rad_dir = Vector((math.cos(ang), math.sin(ang), 0.0))
        tang_dir = Vector((-math.sin(ang), math.cos(ang), 0.0))
        # Natural organic spreading arc with subtle sideways bend + lower draping outer sprays!
        p_a = p0 + rad_dir * 0.98 + tang_dir * rng.uniform(-0.22, 0.22) + Vector((0.0, 0.0, 1.38 + rng.uniform(-0.12, 0.15)))
        p_b = p_a + rad_dir * 1.25 + tang_dir * rng.uniform(-0.20, 0.20) + Vector((0.0, 0.0, 1.32 + rng.uniform(-0.12, 0.16)))
        p_c = p_b + rad_dir * 0.98 + Vector((0.0, 0.0, 0.52 + rng.uniform(-0.15, 0.18)))
        tb.add_spline_branch([(p0, 0.132), (p_a, 0.095), (p_b, 0.065), (p_c, 0.035)],
                             segs=6, mat_idx=0, v_scale=0.52, ao_base=0.70)

        # Billowing cherry blossom clouds + lower draped spray softening the fork silhouette!
        blossom_clouds.append((p_a.lerp(p_b, 0.65) + Vector((0.0, 0.0, 0.15)), 1.25, 0.98, 18, 1.40, 0.84, 0.72))
        blossom_clouds.append((p_c + rad_dir * 0.24, 1.32, 1.02, 24, 1.44, 0.92, 0.92))

        for s_off in (-0.50, 0.50):
            sang = ang + s_off + rng.uniform(-0.14, 0.14)
            sd = Vector((math.cos(sang), math.sin(sang), 0.0))
            sp_orig = p_a.lerp(p_b, rng.uniform(0.45, 0.88))
            sp_mid = sp_orig + sd * 0.86 + Vector((0.0, 0.0, 0.78))
            sp_tip = sp_mid + sd * 0.84 + Vector((0.0, 0.0, 0.18))
            tb.add_spline_branch([(sp_orig, 0.056), (sp_mid, 0.034), (sp_tip, 0.016)],
                                 segs=5, mat_idx=0, v_scale=0.60, ao_base=0.76)
            blossom_clouds.append((sp_tip + Vector((0.0, 0.0, 0.10)), 1.28, 0.98, 22, 1.40, 0.92, 0.90))

            if rng.random() < 0.55:
                sp_out = sp_tip + sd * 0.58 + Vector((0.0, 0.0, -0.14))
                tb.add_spline_branch([(sp_tip, 0.016), (sp_out, 0.008)], segs=4, mat_idx=0, v_scale=0.75, ao_base=0.82)
                blossom_clouds.append((sp_out, 0.98, 0.78, 12, 1.22, 0.96, 1.00))

    # Central upper vase crown limbs & sunlit pink blossom crest (~8.80m tall!)
    for k in range(3):
        ka = k * math.tau / 3.0 + 0.55
        kd = Vector((math.cos(ka), math.sin(ka), 0.0))
        cp0 = Vector((0.02, 0.02, 2.20))
        cp1 = cp0 + kd * 0.52 + Vector((0.0, 0.0, 2.35))
        cp2 = cp1 + kd * 0.78 + Vector((0.0, 0.0, 2.15))
        tb.add_spline_branch([(cp0, 0.095), (cp1, 0.064), (cp2, 0.028)],
                             segs=5, mat_idx=0, v_scale=0.52, ao_base=0.74)
        blossom_clouds.append((cp2 + Vector((0.0, 0.0, 0.42)), 1.38, 1.08, 24, 1.42, 0.96, 0.94))
    blossom_clouds.append((Vector((0.0, 0.0, 7.75)), 1.45, 1.00, 26, 1.40, 1.00, 1.00))

    tree_center = Vector((0.0, 0.0, 5.20))
    for (pc, rx, rz, nc, cs, ao, fl) in blossom_clouds:
        _populate_subcrown_puff(tb, rng, pc, tree_center, rx, rz, nc, cs, ao, fl, sss_val=1.00, cup_depth=0.28)

    m_bark = _make_pbr_material("Mat_V10_Bark_Cherry", *tex["flowering_cherry_bark"], alpha_clip=False, roughness=0.78)
    m_fol = _make_pbr_material("Mat_V10_Foliage_Cherry_BlossomLeaves", *tex["flowering_cherry_foliage"], alpha_clip=True, roughness=0.76)
    ob, stats = tb.build_object(8.80, m_bark, m_fol, normal_blend=0.68)
    out_p = OUT_ASSETS / "v10_tree_flowering_cherry.glb"
    _export_glb(ob, out_p)
    stats["path"] = str(out_p)
    stats["mb"] = out_p.stat().st_size / 1e6
    return stats


# =============================================================================
# 6. POST-EXPORT GLB VERIFICATION (EXACT min_y == 0.000, TRI COUNTS, COLOR_0, MATS)
# =============================================================================

def verify_exported_glbs(paths):
    print("\n=== 3. Re-Importing & Verifying Exported V10 Hero Tree GLBs ===", flush=True)
    all_ok = True
    for p in paths:
        _clear_scene()
        bpy.ops.import_scene.gltf(filepath=str(p))
        xs, ys, zs = [], [], []
        tris = 0
        mats = []
        has_vcol = False
        has_uv = False
        for o in bpy.data.objects:
            if o.type == "MESH":
                m = o.data
                m.calc_loop_triangles()
                tris += len(m.loop_triangles)
                mats.extend([mat.name for mat in m.materials if mat])
                if len(m.color_attributes) > 0:
                    has_vcol = True
                if len(m.uv_layers) > 0:
                    has_uv = True
                for v in m.vertices:
                    w = o.matrix_world @ v.co
                    xs.append(w.x)
                    ys.append(w.y)
                    zs.append(w.z)
        min_y_godot = min(zs)
        max_y_godot = max(zs)
        wx = max(xs) - min(xs)
        wz = max(ys) - min(ys)
        ok_min = abs(min_y_godot) < 0.001
        ok_tri = 2400 <= tris <= 4200
        ok_mat = len(mats) == 2
        if not (ok_min and ok_tri and ok_mat and has_vcol and has_uv):
            all_ok = False
        status = "PASS" if (ok_min and ok_tri and ok_mat and has_vcol and has_uv) else "WARN"
        print(
            f"  [{status}] {p.name:30s} | tris={tris:4d} | min_y={min_y_godot:+.4f}m | "
            f"height={max_y_godot:5.2f}m | spread={wx:4.2f}x{wz:4.2f}m | "
            f"vcol={has_vcol} uv={has_uv} | mats={mats}",
            flush=True,
        )
    if not all_ok:
        raise RuntimeError("One or more exported V10 hero tree GLBs failed strict verification!")
    print("  ALL 4 V10 HERO TREE GLBs PASSED STRICT VERIFICATION!", flush=True)


def main():
    t_start = time.time()
    tex = generate_all_v10_textures()

    print("\n=== 2. Building 4 Botanically Accurate Pacific Northwest Hero Tree GLBs ===", flush=True)
    results = []
    for builder_fn in (_build_douglas_fir, _build_bigleaf_maple, _build_oregon_oak, _build_flowering_cherry):
        st = builder_fn(tex)
        results.append(st)
        print(
            f"  Built {Path(st['path']).name:30s} | {st['tris']:4d} tris "
            f"(bark={st['bark_tris']:4d}, foliage={st['foliage_tris']:4d}) | "
            f"H={st['max_z']:5.2f}m (min={st['min_z']:.4f}m) | "
            f"spread={st['width_x']:.2f}x{st['width_y']:.2f}m | {st['mb']:.2f} MB",
            flush=True,
        )

    verify_exported_glbs([Path(r["path"]) for r in results])
    print(f"\n=== V10-F Hero Trees Complete in {time.time() - t_start:.1f}s! ===", flush=True)


if __name__ == "__main__":
    main()
