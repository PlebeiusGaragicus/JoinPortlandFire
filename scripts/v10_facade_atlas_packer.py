#!/usr/bin/env python3
"""
V10 GPU TEXTURE ATLAS PACKER & 4x4 SPATIAL CHUNKED AI FACADE PIPELINE (Blender 5.3)
====================================================================================
Replaces V9's per-building uncompressed material GLB (`ai_hero_facades_v9.glb`, ~16 MB
for 11 buildings -> ~2.3 GB at 1,600 buildings) with a scalable GPU-atlased, 4x4
spatially chunked pipeline built for Godot 4.8 (Metal 4.0 / Apple Silicon):

  1. Unified Verified Facade Discovery:
     - Loads curated `HERO_FACADE_MAP` entries AND every `"status": "done"` entry in
       `data/overnight_facade_queue.json` whose `<id>_albedo.png` exists in
       `godot_sim/textures/ai_facades/`.
     - Rejects any queue entry with `qc_score` explicitly `< --qc-min` (default 6.5).
     - Deduplicates shared textures (e.g. Fred Meyer main + east annex share 1 slot).

  2. Automatic Pure-White Border Auto-Crop + 2048x2048 GPU Atlas Packing:
     - Trims pure-white generation margins with a 2px halo shave (aligned across both
       albedo and normal maps).
     - Downsamples albedo in linear light using a separable anti-aliased Lanczos-2 filter
       (crisp window mullions & lap siding) and normal maps using a non-ringing separable
       area/tent filter with per-texel unit normal re-normalization.
     - Packs into 2048x2048 power-of-two GPU atlases (default `--slot-res 512x256` ->
       4 cols x 8 rows = 32 facades/atlas matching typical Portland ~2:1 house aspect
       ratios; configurable to `512x512` = 16/atlas or `1024x512` = 8/atlas).
     - Wraps every slot with a 4px (`--gutter 4`) edge-bleed gutter so mipmapping and
       anisotropic filtering NEVER bleed neighboring building colors across seams.
     - Saves lossless sRGB `atlas_XX_albedo.png` + linear OpenGL `atlas_XX_normal.png`
       (+ `atlas_manifest.json`) into `godot_sim/textures/ai_atlases/`.

  3. Aspect-Preserving Stepped-Front UVs & Zero-Bleed Tiled Subdivision:
     - Single-house facades (`tile_w is None`): preserves V9's continuous stepped-front
       multi-segment UV projection (correct un-mirrored orientation for all 4 cardinal
       directions E/W/S/N + SE, +0.055m outward offset, ZERO Z-fighting), remapped cleanly
       into each texture's inner atlas slot using the pre-pack cropped aspect ratio.
     - Wide commercial/apartment facades (`tile_w is not None`, e.g. 3805 Fred Meyer):
       subdivides each wall horizontally into exact architectural tile quads, each
       mapping strictly within `[u_slot_lo, u_slot_hi]` inside its atlas slot -> ZERO
       repeat-wrapping bleed into neighboring slots!

  4. 4x4 Spatial Grid Chunking (`AIChunk_r_c`) with Spatial-Locality Atlas Sorting:
     - Sorts textures by FMA 09 spatial chunk `(r, c)` BEFORE packing into atlases so
       each `AIChunk_r_c` mesh only binds the compact subset of atlases it actually uses
       (minimizing Godot 4.8 draw calls and enabling effortless frustum & distance culling).
     - Exports `godot_sim/assets_v4/ai_city_facades_v10.glb`.

USAGE:
  /Applications/Blender.app/Contents/MacOS/blender --background --python-exit-code 1 \\
      --python scripts/v10_facade_atlas_packer.py -- \\
      --atlas-res 2048x2048 --slot-res 512x256 --gutter 4 --qc-min 6.5 --grid 4
"""

import argparse
import json
import math
import sys
import time
from collections import defaultdict
from pathlib import Path

import bpy
import bmesh
import numpy as np

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parent
DATA_DIR = ROOT / "data"
SIM_DIR = ROOT / "godot_sim"
AI_DIR = SIM_DIR / "textures" / "ai_facades"
DEFAULT_ATLAS_DIR = SIM_DIR / "textures" / "ai_atlases"
DEFAULT_OUT_GLB = SIM_DIR / "assets_v4" / "ai_city_facades_v10.glb"
V9_GLB = SIM_DIR / "assets_v4" / "ai_hero_facades_v9.glb"

sys.path.insert(0, str(SCRIPT_DIR))
from geo_utils import FT_TO_M, LocalProjection, DEMSampler, clean_ring_xy


# Hand-verified hero mappings (take precedence over auto-guessed queue orientation)
# PortlandMaps BLDG_ID -> (ai_texture_id, face_dir, tile_width_m_or_None)
HERO_FACADE_MAP = {
    # Chavez Blvd Hero Block Directly Facing Station 9 (1706 SE Cesar E Chavez Blvd)
    "1S1E01DA-9300-B2": ("1S1E01DA-9300-B2", "E",  None),   # 1705 SE 39th Ave (2-story slate-blue Craftsman)
    "1S1E01DA-9400-B1": ("1S1E01DA-9400-B1", "E",  None),   # 1713 SE 39th Ave (sage bungalow)
    "1S1E01DA-9500-B2": ("1S1E01DA-9500-B2", "E",  None),   # 1719 SE 39th Ave (golden ochre bungalow)
    "1S1E01DA-9700-B1": ("1S1E01DA-9700-B1", "E",  None),   # 1737 SE 39th Ave (dark espresso Craftsman)
    "1S1E01DA-9200-B1": ("1S1E01DA-9200-B1", "E",  None),   # 1621-1627 SE 39th Ave (deep navy duplex)
    "1S1E01DA-7500-B1": ("1S1E01DA-7500-B1", "W",  None),   # 1734 SE 39th Ave (2-story white Craftsman)
    "1S1E01DA-7400-B1": ("1S1E01DA-7400-B1", "W",  None),   # 1800 SE 39th Ave (red-brown brick ranch)
    # SE Hawthorne Blvd Commercial Corridors (34th–39th Ave)
    "1S1E01AD-22600-B1": ("haw_fred_meyer",  "SE", 11.5),   # 3805 SE Hawthorne Blvd (Fred Meyer main store!)
    "1S1E01AD-22600-B2": ("haw_fred_meyer",  "SE", 11.5),   # 3805 SE Hawthorne Blvd (Fred Meyer east annex)
    "1S1E01AC-12300-B1": ("haw_3400_north",  "S",  11.0),   # 3525-3541 SE Hawthorne Blvd (modern mixed-use)
    "1S1E01AC-2800-B1":  ("haw_3600_north",  "S",   9.5),   # 3615 SE Hawthorne Blvd (retail storefront)
}

OUTWARD_OFFSET_M = 0.055  # +5.5cm proud of PortlandMaps wall -> ZERO Z-fighting!


# =============================================================================
# CLI PARSING
# =============================================================================

def _parse_wxh(spec: str, label: str) -> tuple[int, int]:
    parts = spec.lower().replace("×", "x").split("x")
    if len(parts) == 1:
        v = int(parts[0])
        return v, v
    if len(parts) == 2:
        return int(parts[0]), int(parts[1])
    raise ValueError(f"Invalid {label} '{spec}' (expected WxH, e.g. 512x256)")


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser(description="V10 GPU Facade Atlas Packer & 4x4 Chunked GLB Exporter")
    p.add_argument("--atlas-res", default="2048x2048", help="Atlas resolution WxH (default: 2048x2048)")
    p.add_argument("--slot-res", default="512x256", help="Per-facade slot resolution WxH (default: 512x256 -> 32/atlas; try 512x512 or 1024x512)")
    p.add_argument("--gutter", type=int, default=4, help="Edge-bleed gutter in pixels per side (default: 4)")
    p.add_argument("--qc-min", type=float, default=6.5, help="Minimum queue qc_score to include (default: 6.5)")
    p.add_argument("--grid", type=int, default=4, help="Spatial chunk grid NxN across FMA 09 (default: 4 -> 4x4)")
    p.add_argument("--atlas-dir", default=str(DEFAULT_ATLAS_DIR), help="Output directory for packed atlas PNGs")
    p.add_argument("--out-glb", default=str(DEFAULT_OUT_GLB), help="Output GLB path")
    p.add_argument("--image-format", choices=("AUTO", "WEBP", "JPEG"), default="AUTO", help="glTF embedded image format (default: AUTO lossless PNG)")
    p.add_argument("--verbose", action="store_true", help="Print per-building UV mapping lines even at large scale")
    return p.parse_args(argv)


# =============================================================================
# COLOR SPACE & HIGH-QUALITY SEPARABLE NUMPY RESAMPLING (NO PIL REQUIRED)
# =============================================================================

def _srgb_to_linear(c: np.ndarray) -> np.ndarray:
    return np.where(c <= 0.04045, c / 12.92, np.power(np.clip((c + 0.055) / 1.055, 0.0, 1.0), 2.4))


def _linear_to_srgb(c: np.ndarray) -> np.ndarray:
    c = np.clip(c, 0.0, 1.0)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.power(c, 1.0 / 2.4) - 0.055)


def _resample_weights_1d(src_n: int, dst_n: int, mode: str) -> np.ndarray:
    """Build exact normalized (dst_n, src_n) separable filter matrix (Lanczos-2 or non-ringing Tent/Area)."""
    scale = max(1.0, src_n / float(dst_n))
    dst_c = (np.arange(dst_n, dtype=np.float32) + 0.5) * (src_n / float(dst_n))
    src_c = np.arange(src_n, dtype=np.float32) + 0.5
    d = (src_c[None, :] - dst_c[:, None]) / scale

    if mode == "lanczos2":
        a = 2.0
        ad = np.abs(d)
        w = np.where(ad < a, np.sinc(d) * np.sinc(d / a), 0.0).astype(np.float32)
    else:
        # Non-ringing Bartlett/tent area filter (ideal for tangent-space normal maps)
        w = np.maximum(0.0, 1.0 - np.abs(d)).astype(np.float32)

    row_sum = w.sum(axis=1, keepdims=True)
    # Guard against any degenerate empty kernel row (e.g., extreme upscaling)
    bad = (row_sum[:, 0] <= 1e-6)
    if np.any(bad):
        nearest = np.clip(np.floor(dst_c[bad]).astype(np.int32), 0, src_n - 1)
        w[bad, :] = 0.0
        w[bad, nearest] = 1.0
        row_sum = w.sum(axis=1, keepdims=True)
    return w / row_sum


def _resize_rgb(arr_rgb: np.ndarray, dst_h: int, dst_w: int, is_normal: bool = False) -> np.ndarray:
    """
    Ultra-fast BLAS-accelerated separable resampler:
      - Albedo (sRGB): converts to linear -> Lanczos-2 -> clamps -> back to sRGB.
      - Normal (OpenGL tangent-space): decodes [-1,1] -> non-ringing Area/Tent -> re-normalizes unit length -> [0,1].
    """
    src_h, src_w, ch = arr_rgb.shape
    if src_h == dst_h and src_w == dst_w:
        if is_normal:
            v = arr_rgb * 2.0 - 1.0
            v[:, :, 2] = np.maximum(v[:, :, 2], 0.05)
            inv_l = 1.0 / np.maximum(np.linalg.norm(v, axis=2, keepdims=True), 1e-6)
            return np.clip(v * inv_l * 0.5 + 0.5, 0.0, 1.0).astype(np.float32)
        return arr_rgb.astype(np.float32, copy=False)

    if is_normal:
        work = (arr_rgb * 2.0 - 1.0).astype(np.float32)
        mode = "tent"
    else:
        work = _srgb_to_linear(arr_rgb.astype(np.float32))
        mode = "lanczos2"

    # Pass 1: vertical (src_h -> dst_h)
    wy = _resample_weights_1d(src_h, dst_h, mode)
    tmp = (wy @ work.reshape(src_h, src_w * ch)).reshape(dst_h, src_w, ch)

    # Pass 2: horizontal (src_w -> dst_w)
    wx = _resample_weights_1d(src_w, dst_w, mode)
    out = np.einsum("hwc,xw->hxc", tmp, wx, optimize=True)

    if is_normal:
        out[:, :, 2] = np.maximum(out[:, :, 2], 0.05)
        inv_l = 1.0 / np.maximum(np.linalg.norm(out, axis=2, keepdims=True), 1e-6)
        return np.clip(out * inv_l * 0.5 + 0.5, 0.0, 1.0).astype(np.float32)
    return _linear_to_srgb(np.clip(out, 0.0, 1.0)).astype(np.float32)


# =============================================================================
# BLENDER IMAGE I/O & PURE-WHITE BORDER AUTO-CROP
# =============================================================================

def _load_image_rgb(path: Path, is_linear: bool) -> np.ndarray:
    """Load PNG via Blender into (H, W, 3) float32 (bottom-to-top rows matching UV V=0..1)."""
    im = bpy.data.images.load(str(path), check_existing=False)
    im.colorspace_settings.name = "Non-Color" if is_linear else "sRGB"
    w, h = im.size[0], im.size[1]
    buf = np.empty(w * h * 4, dtype=np.float32)
    im.pixels.foreach_get(buf)
    bpy.data.images.remove(im)
    return buf.reshape((h, w, 4))[:, :, :3].copy()


def _save_atlas_png(arr_rgb: np.ndarray, out_path: Path, is_linear: bool):
    """Save (H, W, 3) float32 array as compact lossless 24-bit RGB PNG via Blender."""
    h, w, _ = arr_rgb.shape
    rgba = np.empty((h, w, 4), dtype=np.float32)
    rgba[:, :, :3] = np.clip(arr_rgb, 0.0, 1.0)
    rgba[:, :, 3] = 1.0

    scene = bpy.context.scene
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"
    scene.render.image_settings.compression = 90
    scene.render.dither_intensity = 0.0

    im = bpy.data.images.new(out_path.name, width=w, height=h, alpha=False, is_data=is_linear)
    im.colorspace_settings.name = "Non-Color" if is_linear else "sRGB"
    im.pixels.foreach_set(rgba.ravel())
    im.filepath_raw = str(out_path)
    im.file_format = "PNG"
    im.save()
    bpy.data.images.remove(im)


def _auto_crop_white_border_arrays(alb_path: Path, nor_path: Path | None):
    """
    Trim pure-white blank margins cleanly from albedo (+ identically aligned normal map).
    Returns: (alb_crop_rgb, nor_crop_rgb, crop_w, crop_h, orig_w, orig_h)
    """
    alb = _load_image_rgb(alb_path, is_linear=False)
    h, w, _ = alb.shape

    # Non-white mask: any pixel with min(R,G,B) < 0.945 (241/255)
    non_white = (alb.min(axis=2) < 0.945)
    row_ok = non_white.mean(axis=1) > 0.08
    col_ok = non_white.mean(axis=0) > 0.08

    ys = np.where(row_ok)[0]
    xs = np.where(col_ok)[0]
    if len(ys) < 32 or len(xs) < 32:
        y0, y1, x0, x1 = 0, h, 0, w
    else:
        # Shave 2px inward to eliminate anti-aliased white halo fringe
        y0 = min(h - 32, max(0, int(ys[0]) + 2))
        y1 = max(y0 + 32, min(h, int(ys[-1]) - 1))
        x0 = min(w - 32, max(0, int(xs[0]) + 2))
        x1 = max(x0 + 32, min(w, int(xs[-1]) - 1))

    alb_crop = alb[y0:y1, x0:x1, :]
    ch, cw = alb_crop.shape[0], alb_crop.shape[1]

    if nor_path is not None and nor_path.exists():
        nor = _load_image_rgb(nor_path, is_linear=True)
        nh, nw, _ = nor.shape
        if nw == w and nh == h:
            nor_crop = nor[y0:y1, x0:x1, :]
        else:
            # Proportionally map crop rect if normal resolution differs
            ny0 = int(round(y0 * nh / float(h)))
            ny1 = max(ny0 + 1, int(round(y1 * nh / float(h))))
            nx0 = int(round(x0 * nw / float(w)))
            nx1 = max(nx0 + 1, int(round(x1 * nw / float(w))))
            nor_crop = nor[ny0:ny1, nx0:nx1, :]
    else:
        # Neutral flat OpenGL tangent-space normal (0.5, 0.5, 1.0)
        nor_crop = np.empty((ch, cw, 3), dtype=np.float32)
        nor_crop[:, :, 0] = 0.5
        nor_crop[:, :, 1] = 0.5
        nor_crop[:, :, 2] = 1.0

    return alb_crop, nor_crop, cw, ch, w, h


# =============================================================================
# GEOMETRY & UV PROJECTION HELPERS
# =============================================================================

def _ensure_ccw(ring):
    area = 0.0
    n = len(ring)
    for i in range(n):
        x0, y0 = ring[i]
        x1, y1 = ring[(i + 1) % n]
        area += x0 * y1 - x1 * y0
    return list(reversed(ring)) if area < 0.0 else list(ring)


def _face_matches(nx: float, ny: float, mode: str, thresh: float = 0.65) -> bool:
    if mode == "E":  return nx > thresh
    if mode == "W":  return nx < -thresh
    if mode == "S":  return ny < -thresh
    if mode == "N":  return ny > thresh
    diag_t = max(0.35, thresh - 0.10)
    if mode == "SE": return (ny < -diag_t) or (nx > diag_t)
    if mode == "SW": return (ny < -diag_t) or (nx < -diag_t)
    if mode == "NE": return (ny > diag_t) or (nx > diag_t)
    if mode == "NW": return (ny > diag_t) or (nx < -diag_t)
    return False


def _make_atlas_mat(name: str, alb_path: Path, nor_path: Path):
    """Create Godot 4.8-ready single-sided Principled BSDF material for one packed 2048x2048 atlas."""
    mat = bpy.data.materials.new(name)
    if mat.node_tree is None:
        mat.use_nodes = True
    mat.use_backface_culling = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.78
    bsdf.inputs["Metallic"].default_value = 0.0
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    ta = nt.nodes.new("ShaderNodeTexImage")
    ta.image = bpy.data.images.load(str(alb_path), check_existing=True)
    ta.image.colorspace_settings.name = "sRGB"
    ta.extension = "EXTEND"  # Exports as glTF CLAMP_TO_EDGE -> zero wrap bleed!
    nt.links.new(ta.outputs["Color"], bsdf.inputs["Base Color"])

    tn = nt.nodes.new("ShaderNodeTexImage")
    tn.image = bpy.data.images.load(str(nor_path), check_existing=True)
    tn.image.colorspace_settings.name = "Non-Color"
    tn.extension = "EXTEND"
    nmap = nt.nodes.new("ShaderNodeNormalMap")
    nmap.inputs["Strength"].default_value = 0.80
    nt.links.new(tn.outputs["Color"], nmap.inputs["Color"])
    nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def _extract_outer_ring(geom):
    """Support Polygon and MultiPolygon footprints cleanly."""
    gtype = geom.get("type")
    if gtype == "Polygon":
        return geom["coordinates"][0]
    if gtype == "MultiPolygon" and geom.get("coordinates"):
        # Pick largest outer ring by vertex count / bbox span
        best = max(geom["coordinates"], key=lambda poly: len(poly[0]))
        return best[0]
    return None


# =============================================================================
# STEP 1: COLLECT VERIFIED FACADES (HERO_FACADE_MAP + OVERNIGHT QUEUE)
# =============================================================================

def collect_verified_facades(qc_min: float):
    """
    Collect all verified buildings from HERO_FACADE_MAP + `"status": "done"` entries
    in `data/overnight_facade_queue.json`, skipping missing albedos or `qc_score < qc_min`.
    """
    facade_map = {}
    stats = {"hero": 0, "queue_added": 0, "skipped_qc": 0, "skipped_missing": 0}

    for bid, (tex_id, fdir, tile_w) in HERO_FACADE_MAP.items():
        if (AI_DIR / f"{tex_id}_albedo.png").exists():
            facade_map[bid] = (tex_id, fdir, tile_w, "hero", None)
            stats["hero"] += 1
        else:
            stats["skipped_missing"] += 1
            print(f"  [SKIP HERO] Missing {tex_id}_albedo.png for {bid}", flush=True)

    q_path = DATA_DIR / "overnight_facade_queue.json"
    if q_path.exists():
        q_data = json.loads(q_path.read_text())
        for it in q_data.get("items", []):
            if it.get("status") != "done":
                continue
            bid = str(it.get("id") or "")
            if not bid or bid in facade_map:
                continue
            qc = it.get("qc_score")
            if qc is not None and float(qc) < qc_min:
                stats["skipped_qc"] += 1
                continue
            if not (AI_DIR / f"{bid}_albedo.png").exists():
                stats["skipped_missing"] += 1
                continue
            fdir = str(it.get("fdir") or "E").upper()
            tile_w = it.get("tile_w")
            tile_w = float(tile_w) if tile_w is not None else None
            facade_map[bid] = (bid, fdir, tile_w, "queue", float(qc) if qc is not None else None)
            stats["queue_added"] += 1

    return facade_map, stats


# =============================================================================
# STEP 2: PACK SPATIALLY-LOCAL 2048x2048 GPU ATLASES WITH 4PX EDGE-BLEED GUTTER
# =============================================================================

def pack_gpu_atlases(
    ordered_tex_ids: list[str],
    atlas_w: int,
    atlas_h: int,
    slot_w: int,
    slot_h: int,
    gutter: int,
    atlas_dir: Path,
):
    """
    Auto-crop, resample, pad with edge-bleed gutter, and pack all unique facade textures
    into power-of-two albedo + normal atlas PNGs.
    Returns: (slot_lookup, atlas_records, total_raw_pixels)
    """
    cols = atlas_w // slot_w
    rows = atlas_h // slot_h
    per_atlas = cols * rows
    inner_w = slot_w - 2 * gutter
    inner_h = slot_h - 2 * gutter

    if inner_w < 16 or inner_h < 16:
        raise ValueError(f"Slot inner size {inner_w}x{inner_h} too small for gutter={gutter}px!")

    atlas_dir.mkdir(parents=True, exist_ok=True)
    n_atlases = max(1, math.ceil(len(ordered_tex_ids) / float(per_atlas))) if ordered_tex_ids else 0

    slot_lookup = {}     # tex_id -> dict(atlas_idx, col, row, u0, v0, u1, v1, cw, ch, tex_ar, ...)
    atlas_records = []   # list of dicts per generated atlas
    total_raw_pixels = 0
    total_cropped_pixels = 0

    for a_idx in range(n_atlases):
        batch = ordered_tex_ids[a_idx * per_atlas : (a_idx + 1) * per_atlas]

        # Initialize unused slots to constant neutral gray / flat normal (PNG zlib compresses to ~0 bytes!)
        alb_canvas = np.full((atlas_h, atlas_w, 3), 0.5, dtype=np.float32)
        nor_canvas = np.empty((atlas_h, atlas_w, 3), dtype=np.float32)
        nor_canvas[:, :, 0] = 0.5
        nor_canvas[:, :, 1] = 0.5
        nor_canvas[:, :, 2] = 1.0

        for s_idx, tex_id in enumerate(batch):
            col = s_idx % cols
            row = s_idx // cols  # row 0 = bottom (V=0..), row (rows-1) = top (..V=1)

            alb_p = AI_DIR / f"{tex_id}_albedo.png"
            nor_p = AI_DIR / f"{tex_id}_normal.png"
            alb_crop, nor_crop, cw, ch, ow, oh = _auto_crop_white_border_arrays(alb_p, nor_p if nor_p.exists() else None)
            total_raw_pixels += ow * oh
            total_cropped_pixels += cw * ch

            # Resize cropped facade cleanly into the inner slot region (inner_w x inner_h)
            alb_rs = _resize_rgb(alb_crop, inner_h, inner_w, is_normal=False)
            nor_rs = _resize_rgb(nor_crop, inner_h, inner_w, is_normal=True)

            # Edge-bleed gutter replication on all 4 sides + corners -> ZERO mipmap seam bleed!
            if gutter > 0:
                alb_padded = np.pad(alb_rs, ((gutter, gutter), (gutter, gutter), (0, 0)), mode="edge")
                nor_padded = np.pad(nor_rs, ((gutter, gutter), (gutter, gutter), (0, 0)), mode="edge")
            else:
                alb_padded, nor_padded = alb_rs, nor_rs

            px0 = col * slot_w
            py0 = row * slot_h
            alb_canvas[py0 : py0 + slot_h, px0 : px0 + slot_w, :] = alb_padded
            nor_canvas[py0 : py0 + slot_h, px0 : px0 + slot_w, :] = nor_padded

            # Inner active pixel rect -> exact normalized UV bounds inside [0, 1] x [0, 1]
            ix0 = px0 + gutter
            ix1 = px0 + slot_w - gutter
            iy0 = py0 + gutter
            iy1 = py0 + slot_h - gutter

            u0 = ix0 / float(atlas_w)
            u1 = ix1 / float(atlas_w)
            v0 = iy0 / float(atlas_h)
            v1 = iy1 / float(atlas_h)
            tex_ar = cw / float(max(ch, 1))

            slot_lookup[tex_id] = {
                "atlas_idx": a_idx,
                "slot_idx": s_idx,
                "col": col,
                "row": row,
                "u0": u0,
                "v0": v0,
                "u1": u1,
                "v1": v1,
                "orig_w": ow,
                "orig_h": oh,
                "crop_w": cw,
                "crop_h": ch,
                "tex_ar": tex_ar,
                "has_normal": nor_p.exists(),
            }

        alb_out = atlas_dir / f"atlas_{a_idx:02d}_albedo.png"
        nor_out = atlas_dir / f"atlas_{a_idx:02d}_normal.png"
        _save_atlas_png(alb_canvas, alb_out, is_linear=False)
        _save_atlas_png(nor_canvas, nor_out, is_linear=True)

        alb_bytes = alb_out.stat().st_size
        nor_bytes = nor_out.stat().st_size
        atlas_records.append({
            "atlas_idx": a_idx,
            "albedo_file": alb_out.name,
            "normal_file": nor_out.name,
            "albedo_path": alb_out,
            "normal_path": nor_out,
            "slots_used": len(batch),
            "slots_capacity": per_atlas,
            "albedo_bytes": alb_bytes,
            "normal_bytes": nor_bytes,
            "tex_ids": list(batch),
        })
        print(
            f"  Packed Atlas {a_idx:02d}: {len(batch):2d}/{per_atlas} slots "
            f"({atlas_w}x{atlas_h}, slot={slot_w}x{slot_h}, gutter={gutter}px) -> "
            f"albedo={alb_bytes/1e6:.2f} MB, normal={nor_bytes/1e6:.2f} MB",
            flush=True,
        )

    # Remove any stale higher-index atlas PNGs left over from a previous run with different --slot-res
    for old_p in list(atlas_dir.glob("atlas_*_albedo.png")) + list(atlas_dir.glob("atlas_*_normal.png")):
        parts = old_p.stem.split("_")
        if len(parts) >= 3 and parts[1].isdigit() and int(parts[1]) >= n_atlases:
            old_p.unlink(missing_ok=True)

    return slot_lookup, atlas_records, total_raw_pixels, total_cropped_pixels


# =============================================================================
# STEP 3: BUILD 4x4 SPATIAL CHUNKED MESHES (`AIChunk_r_c`) & EXPORT GLB
# =============================================================================

def main():
    t0 = time.time()
    args = parse_args()

    atlas_w, atlas_h = _parse_wxh(args.atlas_res, "atlas-res")
    slot_w, slot_h = _parse_wxh(args.slot_res, "slot-res")
    gutter = args.gutter
    grid = args.grid
    atlas_dir = Path(args.atlas_dir)
    out_glb = Path(args.out_glb)
    out_glb.parent.mkdir(parents=True, exist_ok=True)

    if atlas_w % slot_w != 0 or atlas_h % slot_h != 0:
        raise ValueError(
            f"Atlas resolution {atlas_w}x{atlas_h} must be an exact multiple of slot resolution {slot_w}x{slot_h}!"
        )

    cols = atlas_w // slot_w
    rows = atlas_h // slot_h
    per_atlas = cols * rows

    bpy.ops.wm.read_factory_settings(use_empty=True)
    print("\n=== V10 GPU TEXTURE ATLAS PACKER & 4x4 SPATIAL CHUNKED AI FACADE PIPELINE ===", flush=True)
    print(
        f"  Config: atlas={atlas_w}x{atlas_h}, slot={slot_w}x{slot_h} "
        f"({cols}x{rows} = {per_atlas} facades/atlas), gutter={gutter}px, "
        f"grid={grid}x{grid}, qc_min={args.qc_min}",
        flush=True,
    )

    # Projection, FMA 09 spatial bounds, and USGS 3DEP DEM sampler
    sa = json.loads((DATA_DIR / "study_area.json").read_text())
    st = sa["station"]
    proj = LocalProjection(st["lat"], st["lon"])
    dem = DEMSampler(bpy, DATA_DIR / "dem_fma9.tif", proj, DATA_DIR / "dem_station9.tif")

    bbox = sa.get("padded_bbox") or sa["fma_bbox"]
    xmin, ymin = proj.ll_to_xy(bbox[0], bbox[1])
    xmax, ymax = proj.ll_to_xy(bbox[2], bbox[3])
    print(
        f"  FMA 09 4x4 Grid Bounds: X=[{xmin:.1f}, {xmax:.1f}]m, Y=[{ymin:.1f}, {ymax:.1f}]m "
        f"(cell={(xmax-xmin)/grid:.0f}m x {(ymax-ymin)/grid:.0f}m)",
        flush=True,
    )

    # 1. Collect all verified facades (HERO_FACADE_MAP + queue done with qc >= qc_min)
    facade_map, col_stats = collect_verified_facades(args.qc_min)
    print(
        f"  Collected {len(facade_map)} verified buildings "
        f"(hero={col_stats['hero']}, queue={col_stats['queue_added']}, "
        f"skipped_qc={col_stats['skipped_qc']}, skipped_missing={col_stats['skipped_missing']})",
        flush=True,
    )
    if not facade_map:
        print("  [WARN] No verified facades available to pack!", flush=True)
        return

    # 2. Match buildings in official PortlandMaps `buildings.geojson` & compute their 4x4 spatial chunk
    feats = json.loads((DATA_DIR / "buildings.geojson").read_text())["features"]
    matched_buildings = []
    tex_primary_chunk = {}  # tex_id -> (r, c) for spatial-locality atlas sorting!

    for feat in feats:
        p = feat.get("properties", {})
        bid = str(p.get("BLDG_ID") or "")
        if bid not in facade_map:
            continue
        geom = feat.get("geometry")
        if not geom:
            continue
        raw_ring = _extract_outer_ring(geom)
        if not raw_ring:
            continue
        ring = clean_ring_xy([proj.ll_to_xy(c[0], c[1]) for c in raw_ring], min_edge=0.28)
        if len(ring) < 3:
            continue
        ring = _ensure_ccw(ring)

        cx = sum(x for x, _ in ring) / len(ring)
        cy = sum(y for _, y in ring) / len(ring)
        gc = min(grid - 1, max(0, int((cx - xmin) / max(xmax - xmin, 1.0) * grid)))
        gr = min(grid - 1, max(0, int((cy - ymin) / max(ymax - ymin, 1.0) * grid)))

        tex_id, fdir, tile_w, source, qc_score = facade_map[bid]
        if tex_id not in tex_primary_chunk:
            tex_primary_chunk[tex_id] = (gr, gc)

        matched_buildings.append({
            "bid": bid,
            "addr": str(p.get("BLDG_ADDR") or ""),
            "props": p,
            "ring": ring,
            "cx": cx,
            "cy": cy,
            "gr": gr,
            "gc": gc,
            "tex_id": tex_id,
            "fdir": fdir,
            "tile_w": tile_w,
            "source": source,
            "qc_score": qc_score,
        })

    if not matched_buildings:
        print("  [WARN] No matched footprints in data/buildings.geojson!", flush=True)
        return

    # Sort unique textures by spatial chunk (r, c) -> maximizes atlas locality per AIChunk_r_c!
    ordered_tex_ids = sorted(tex_primary_chunk.keys(), key=lambda tid: (tex_primary_chunk[tid][0], tex_primary_chunk[tid][1], tid))
    print(f"  Matched {len(matched_buildings)} buildings sharing {len(ordered_tex_ids)} unique textures.", flush=True)

    # 3. Auto-crop + pack 2048x2048 GPU atlases with 4px edge-bleed gutter
    t_pack = time.time()
    slot_lookup, atlas_records, total_raw_px, total_crop_px = pack_gpu_atlases(
        ordered_tex_ids, atlas_w, atlas_h, slot_w, slot_h, gutter, atlas_dir
    )
    print(f"  Atlas packing completed in {time.time() - t_pack:.2f}s.", flush=True)

    # Create one Blender PBR material per atlas
    atlas_mats = [
        _make_atlas_mat(f"V10_AIFacade_Atlas_{rec['atlas_idx']:02d}", rec["albedo_path"], rec["normal_path"])
        for rec in atlas_records
    ]

    # 4. Build 4x4 spatial chunk BMesh containers (one per (r, c), compacting materials per chunk)
    chunk_bms = [[bmesh.new() for _ in range(grid)] for _ in range(grid)]
    chunk_uvs = [[chunk_bms[r][c].loops.layers.uv.verify() for c in range(grid)] for r in range(grid)]
    chunk_mat_maps = [[{} for _ in range(grid)] for _ in range(grid)]  # (r,c) -> {atlas_idx: local_mat_idx}
    chunk_mat_lists = [[[] for _ in range(grid)] for _ in range(grid)]
    chunk_bldg_counts = [[0 for _ in range(grid)] for _ in range(grid)]

    def _get_chunk_local_mat(r: int, c: int, atlas_idx: int) -> int:
        mp = chunk_mat_maps[r][c]
        if atlas_idx not in mp:
            mp[atlas_idx] = len(chunk_mat_lists[r][c])
            chunk_mat_lists[r][c].append(atlas_mats[atlas_idx])
        return mp[atlas_idx]

    total_quads = 0
    total_tiled_subdivs = 0
    mapped_count = 0
    building_manifest = []
    verbose = args.verbose or (len(matched_buildings) <= 40)

    for b in matched_buildings:
        bid = b["bid"]
        p = b["props"]
        ring = b["ring"]
        gr, gc = b["gr"], b["gc"]
        tex_id = b["tex_id"]
        fdir = b["fdir"]
        tile_w = b["tile_w"]

        slot = slot_lookup[tex_id]
        su0, sv0, su1, sv1 = slot["u0"], slot["v0"], slot["u1"], slot["v1"]
        su_span = su1 - su0
        sv_span = sv1 - sv0
        tex_ar = slot["tex_ar"]

        # Exact PortlandMaps eave height & DEM ground elevation (identical to build_v9_ai_hero_facades.py)
        avg_h_ft, max_h_ft, stories = p.get("AVG_HEIGHT"), p.get("MAX_HEIGHT"), p.get("NUM_STORY")
        avg_h = (
            float(avg_h_ft) * FT_TO_M
            if (avg_h_ft and avg_h_ft > 3.0)
            else (float(stories) * 3.2 if (stories and stories > 0) else 5.0)
        )
        max_h = min(float(max_h_ft) * FT_TO_M if (max_h_ft and max_h_ft > 3.0) else avg_h, avg_h + 6.5)
        roof_type = (p.get("ROOF_TYPE") or "").lower()
        use = (p.get("BLDG_USE") or "").lower()
        is_sf = ("single family" in use) or ("residential" in use and "multi" not in use)
        is_pitched = ("pitch" in roof_type or "shingle" in roof_type or (is_sf and max_h <= 11.5)) and max_h >= 3.2
        z_eave_h = max(2.8, avg_h * 0.88) if is_pitched else max(3.0, avg_h)

        corner_zs = [dem.sample(x, y) for x, y in ring]
        z_ground = sum(corner_zs) / len(corner_zs)
        z_bot = z_ground - 0.10
        z_top = z_ground + z_eave_h
        H_wall = max(0.5, z_top - z_bot)

        # Find street-facing footprint edges (strict 0.65 first, relaxed 0.45 fallback for oblique lots)
        n = len(ring)
        matched_edges = []
        for thresh in (0.65, 0.45):
            for i in range(n):
                ni = (i + 1) % n
                x0, y0 = ring[i]
                x1, y1 = ring[ni]
                dx, dy = x1 - x0, y1 - y0
                L = math.hypot(dx, dy)
                if L < 1.2:
                    continue
                # CCW ring -> outward normal is (+dy/L, -dx/L)
                nx, ny = dy / L, -dx / L
                if _face_matches(nx, ny, fdir, thresh=thresh):
                    matched_edges.append((L, x0, y0, x1, y1, nx, ny))
            if matched_edges:
                break

        if not matched_edges:
            continue

        bm = chunk_bms[gr][gc]
        uv_lay = chunk_uvs[gr][gc]
        local_mi = _get_chunk_local_mat(gr, gc, slot["atlas_idx"])
        bldg_quads = 0

        if tile_w is None:
            # Continuous stepped-front multi-segment UV mapping across ALL 4 cardinal directions!
            if fdir == "E":
                front_x = max(0.5 * (e[1] + e[3]) for e in matched_edges)
                front_edges = [e for e in matched_edges if 0.5 * (e[1] + e[3]) >= front_x - 2.6]
                s_vals = [e[2] for e in front_edges] + [e[4] for e in front_edges]
                s_min, s_max = min(s_vals), max(s_vals)
                span_m = max(1.0, s_max - s_min)
                s_fn = lambda px, py: (py - s_min) / span_m
            elif fdir == "W":
                front_x = min(0.5 * (e[1] + e[3]) for e in matched_edges)
                front_edges = [e for e in matched_edges if 0.5 * (e[1] + e[3]) <= front_x + 2.6]
                s_vals = [e[2] for e in front_edges] + [e[4] for e in front_edges]
                s_min, s_max = min(s_vals), max(s_vals)
                span_m = max(1.0, s_max - s_min)
                s_fn = lambda px, py: (s_max - py) / span_m
            elif fdir == "N":
                front_y = max(0.5 * (e[2] + e[4]) for e in matched_edges)
                front_edges = [e for e in matched_edges if 0.5 * (e[2] + e[4]) >= front_y - 2.6]
                # Facing North (+Y): viewer looks South (-Y), so left-to-right is East->West (+X -> -X)!
                s_vals = [e[1] for e in front_edges] + [e[3] for e in front_edges]
                s_min, s_max = min(s_vals), max(s_vals)
                span_m = max(1.0, s_max - s_min)
                s_fn = lambda px, py: (s_max - px) / span_m
            elif fdir == "S":
                front_y = min(0.5 * (e[2] + e[4]) for e in matched_edges)
                front_edges = [e for e in matched_edges if 0.5 * (e[2] + e[4]) <= front_y + 2.6]
                # Facing South (-Y): viewer looks North (+Y), so left-to-right is West->East (-X -> +X)!
                s_vals = [e[1] for e in front_edges] + [e[3] for e in front_edges]
                s_min, s_max = min(s_vals), max(s_vals)
                span_m = max(1.0, s_max - s_min)
                s_fn = lambda px, py: (px - s_min) / span_m
            else:
                front_edges = matched_edges
                s_vals = [e[1] for e in front_edges] + [e[3] for e in front_edges]
                s_min, s_max = min(s_vals), max(s_vals)
                span_m = max(1.0, s_max - s_min)
                s_fn = lambda px, py: (px - s_min) / span_m

            # Exact V9 aspect-ratio preservation using pre-pack cropped aspect ratio `tex_ar`
            wall_ar = span_m / H_wall
            ratio = wall_ar / max(tex_ar, 0.1)
            if ratio < 0.88:
                keep_u = max(0.72, (wall_ar / tex_ar) * 1.12)
                u_pad = 0.5 * (1.0 - keep_u)
                u_lo, u_hi = u_pad, 1.0 - u_pad
                v_lo, v_hi = 0.0, 1.0
                uv_mode = f"SPAN_CROP_U ({keep_u*100:.0f}%)"
            elif ratio > 1.18:
                u_lo, u_hi = 0.0, 1.0
                keep_v = max(0.80, (tex_ar / wall_ar) * 1.14)
                v_pad = 1.0 - keep_v
                v_lo, v_hi = v_pad * 0.15, 1.0 - v_pad * 0.85
                uv_mode = f"SPAN_FIT_W (ratio={ratio:.2f})"
            else:
                u_lo, u_hi, v_lo, v_hi = 0.0, 1.0, 0.0, 1.0
                uv_mode = f"EXACT 1:1 ({ratio:.2f})"

            # Remap local V into atlas slot [sv0, sv1]
            av0 = sv0 + sv_span * v_lo
            av1 = sv0 + sv_span * v_hi

            for L, x0, y0, x1, y1, nx, ny in front_edges:
                s0 = max(0.0, min(1.0, s_fn(x0, y0)))
                s1 = max(0.0, min(1.0, s_fn(x1, y1)))
                au0 = su0 + su_span * (u_lo + (u_hi - u_lo) * s0)
                au1 = su0 + su_span * (u_lo + (u_hi - u_lo) * s1)

                ox, oy = nx * OUTWARD_OFFSET_M, ny * OUTWARD_OFFSET_M
                v_bl = bm.verts.new((x0 + ox, y0 + oy, z_bot))
                v_br = bm.verts.new((x1 + ox, y1 + oy, z_bot))
                v_tr = bm.verts.new((x1 + ox, y1 + oy, z_top))
                v_tl = bm.verts.new((x0 + ox, y0 + oy, z_top))
                try:
                    face = bm.faces.new((v_bl, v_br, v_tr, v_tl))
                    face.material_index = local_mi
                    face.loops[0][uv_lay].uv = (au0, av0)
                    face.loops[1][uv_lay].uv = (au1, av0)
                    face.loops[2][uv_lay].uv = (au1, av1)
                    face.loops[3][uv_lay].uv = (au0, av1)
                    bldg_quads += 1
                    total_quads += 1
                except ValueError:
                    pass

            if verbose:
                print(
                    f"  [Chunk_{gr}_{gc} A{slot['atlas_idx']:02d} s{slot['slot_idx']:02d}] "
                    f"{bid:18s} ({b['addr'][:22]:22s}) span={span_m:5.1f}x{H_wall:4.1f}m "
                    f"({len(front_edges)} segs, fdir={fdir:2s}) -> {uv_mode}",
                    flush=True,
                )
        else:
            # Wide horizontally-tiled commercial/apartment wall -> subdivide into EXACT tile quads!
            # Every sub-quad stays 100% inside [su0, su1] x [sv0, sv1] -> ZERO repeat-wrapping bleed!
            step_w = max(tile_w, 4.0)
            edge_tile_summary = []
            for L, x0, y0, x1, y1, nx, ny in matched_edges:
                ox, oy = nx * OUTWARD_OFFSET_M, ny * OUTWARD_OFFSET_M
                if L < step_w * 0.72:
                    # Narrow alcove / side-return segment: 1 quad with center-cropped U span (no horizontal squash)
                    keep_u = max(0.35, min(1.0, L / step_w))
                    u_pad = 0.5 * (1.0 - keep_u)
                    au0 = su0 + su_span * u_pad
                    au1 = su0 + su_span * (1.0 - u_pad)
                    v_bl = bm.verts.new((x0 + ox, y0 + oy, z_bot))
                    v_br = bm.verts.new((x1 + ox, y1 + oy, z_bot))
                    v_tr = bm.verts.new((x1 + ox, y1 + oy, z_top))
                    v_tl = bm.verts.new((x0 + ox, y0 + oy, z_top))
                    try:
                        face = bm.faces.new((v_bl, v_br, v_tr, v_tl))
                        face.material_index = local_mi
                        face.loops[0][uv_lay].uv = (au0, sv0)
                        face.loops[1][uv_lay].uv = (au1, sv0)
                        face.loops[2][uv_lay].uv = (au1, sv1)
                        face.loops[3][uv_lay].uv = (au0, sv1)
                        bldg_quads += 1
                        total_quads += 1
                    except ValueError:
                        pass
                    edge_tile_summary.append(f"{L:.1f}m(1c)")
                else:
                    n_tiles = max(1, int(round(L / step_w)))
                    for k in range(n_tiles):
                        t0_f = k / float(n_tiles)
                        t1_f = (k + 1) / float(n_tiles)
                        px0 = x0 + (x1 - x0) * t0_f + ox
                        py0 = y0 + (y1 - y0) * t0_f + oy
                        px1 = x0 + (x1 - x0) * t1_f + ox
                        py1 = y0 + (y1 - y0) * t1_f + oy
                        v_bl = bm.verts.new((px0, py0, z_bot))
                        v_br = bm.verts.new((px1, py1, z_bot))
                        v_tr = bm.verts.new((px1, py1, z_top))
                        v_tl = bm.verts.new((px0, py0, z_top))
                        try:
                            face = bm.faces.new((v_bl, v_br, v_tr, v_tl))
                            face.material_index = local_mi
                            face.loops[0][uv_lay].uv = (su0, sv0)
                            face.loops[1][uv_lay].uv = (su1, sv0)
                            face.loops[2][uv_lay].uv = (su1, sv1)
                            face.loops[3][uv_lay].uv = (su0, sv1)
                            bldg_quads += 1
                            total_quads += 1
                            total_tiled_subdivs += 1
                        except ValueError:
                            pass
                    edge_tile_summary.append(f"{L:.1f}m(x{n_tiles})")

            if verbose:
                print(
                    f"  [Chunk_{gr}_{gc} A{slot['atlas_idx']:02d} s{slot['slot_idx']:02d}] "
                    f"{bid:18s} ({b['addr'][:22]:22s}) TILED(tile_w={tile_w:.1f}m, fdir={fdir:2s}) -> "
                    f"{bldg_quads} quads [{', '.join(edge_tile_summary)}]",
                    flush=True,
                )

        if bldg_quads > 0:
            mapped_count += 1
            chunk_bldg_counts[gr][gc] += 1
            building_manifest.append({
                "id": bid,
                "addr": b["addr"],
                "tex_id": tex_id,
                "atlas_idx": slot["atlas_idx"],
                "slot_idx": slot["slot_idx"],
                "chunk": f"AIChunk_{gr}_{gc}",
                "fdir": fdir,
                "tile_w": tile_w,
                "quads": bldg_quads,
                "source": b["source"],
                "qc_score": b["qc_score"],
            })

    # 5. Materialize non-empty AIChunk_r_c objects in the Blender scene
    chunk_objs = []
    chunk_summary = []
    for r in range(grid):
        for c in range(grid):
            bm = chunk_bms[r][c]
            n_faces = len(bm.faces)
            if n_faces > 0:
                nm = f"AIChunk_{r}_{c}"
                me = bpy.data.meshes.new(f"{nm}_Mesh")
                bm.to_mesh(me)
                for m in chunk_mat_lists[r][c]:
                    me.materials.append(m)
                me.update()
                ob = bpy.data.objects.new(nm, me)
                bpy.context.scene.collection.objects.link(ob)
                chunk_objs.append(ob)
                chunk_summary.append({
                    "name": nm,
                    "r": r,
                    "c": c,
                    "buildings": chunk_bldg_counts[r][c],
                    "quads": n_faces,
                    "triangles": n_faces * 2,
                    "materials": len(chunk_mat_lists[r][c]),
                })
            bm.free()

    if not chunk_objs:
        print("  [WARN] No facade geometry generated!", flush=True)
        return

    # 6. Export standalone 4x4 chunked GLB
    bpy.ops.object.select_all(action="DESELECT")
    for ob in chunk_objs:
        ob.select_set(True)

    bpy.context.scene.render.image_settings.file_format = "PNG"
    bpy.context.scene.render.image_settings.color_mode = "RGB"
    bpy.context.scene.render.image_settings.compression = 90

    bpy.ops.export_scene.gltf(
        filepath=str(out_glb),
        export_format="GLB",
        use_selection=True,
        export_apply=True,
        export_yup=True,
        export_materials="EXPORT",
        export_image_format=args.image_format,
    )

    glb_bytes = out_glb.stat().st_size
    v9_bytes = V9_GLB.stat().st_size if V9_GLB.exists() else 0

    # 7. Save machine-readable manifest alongside packed atlases
    manifest = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "config": {
            "atlas_w": atlas_w,
            "atlas_h": atlas_h,
            "slot_w": slot_w,
            "slot_h": slot_h,
            "cols": cols,
            "rows": rows,
            "slots_per_atlas": per_atlas,
            "gutter_px": gutter,
            "grid": grid,
            "qc_min": args.qc_min,
            "image_format": args.image_format,
            "outward_offset_m": OUTWARD_OFFSET_M,
        },
        "bounds_xy": {"xmin": xmin, "ymin": ymin, "xmax": xmax, "ymax": ymax},
        "totals": {
            "buildings_mapped": mapped_count,
            "unique_textures": len(ordered_tex_ids),
            "atlases": len(atlas_records),
            "chunks_populated": len(chunk_objs),
            "total_quads": total_quads,
            "total_triangles": total_quads * 2,
            "tiled_subdiv_quads": total_tiled_subdivs,
            "glb_bytes": glb_bytes,
            "v9_glb_bytes": v9_bytes,
        },
        "atlases": [
            {
                "atlas_idx": r["atlas_idx"],
                "albedo_file": r["albedo_file"],
                "normal_file": r["normal_file"],
                "slots_used": r["slots_used"],
                "slots_capacity": r["slots_capacity"],
                "albedo_bytes": r["albedo_bytes"],
                "normal_bytes": r["normal_bytes"],
                "tex_ids": r["tex_ids"],
            }
            for r in atlas_records
        ],
        "chunks": chunk_summary,
        "slots": slot_lookup,
        "buildings": building_manifest,
    }
    manifest_path = atlas_dir / "atlas_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2))

    # 8. Exact VRAM & Disk Savings Report + Godot 4.8 Integration Snippet
    # Compute exact VRAM metrics (Uncompressed RGBA8+mips vs Apple Silicon VRAM-Compressed BC1/BC5 & BC7/ASTC)
    n_tex = len(ordered_tex_ids)
    n_atl = len(atlas_records)
    mip_f = 4.0 / 3.0  # Full mipmap chain adds +33.3% VRAM
    atlas_px = atlas_w * atlas_h
    avg_raw_px = total_raw_px / float(max(n_tex, 1))
    avg_crop_px = total_crop_px / float(max(n_tex, 1))

    # Current run metrics
    v9_vram_uncomp_mb = (total_crop_px * 2 * 4 * mip_f) / (1024 ** 2)
    v9_vram_bc7_mb = (total_crop_px * 2 * 1.0 * mip_f) / (1024 ** 2)
    v10_active_px = n_tex * (slot_w * slot_h)
    v10_atlas_vram_uncomp_mb = (n_atl * atlas_px * 2 * 4 * mip_f) / (1024 ** 2)
    v10_atlas_vram_bc7_mb = (n_atl * atlas_px * 2 * 1.0 * mip_f) / (1024 ** 2)
    v10_atlas_vram_bc1_mb = (n_atl * atlas_px * 2 * 0.5 * mip_f) / (1024 ** 2)  # 4bpp BC1/ETC2/ASTC-6x6 approx

    # Projected 1,600-building city-scale metrics (assuming 1,600 unique buildings)
    proj_n = 1600
    proj_atlases = math.ceil(proj_n / float(per_atlas))
    proj_v9_glb_gb = (proj_n * (v9_bytes / float(max(n_tex, 1)))) / 1e9 if v9_bytes else (proj_n * 1.5e6) / 1e9
    proj_v9_uncomp_gb = (proj_n * avg_crop_px * 2 * 4 * mip_f) / (1024 ** 3)
    proj_v9_bc7_gb = (proj_n * avg_crop_px * 2 * 1.0 * mip_f) / (1024 ** 3)

    # Full-atlas PNG size estimate from current populated bytes/slot
    bytes_per_slot_disk = sum(r["albedo_bytes"] + r["normal_bytes"] for r in atlas_records) / float(max(n_tex, 1))
    proj_v10_glb_mb = (proj_n * bytes_per_slot_disk) / 1e6
    proj_v10_uncomp_mb = (proj_atlases * atlas_px * 2 * 4 * mip_f) / (1024 ** 2)
    proj_v10_bc7_mb = (proj_atlases * atlas_px * 2 * 1.0 * mip_f) / (1024 ** 2)
    proj_v10_astc8_mb = (proj_atlases * atlas_px * 2 * 0.25 * mip_f) / (1024 ** 2)  # ASTC 8x8 (2bpp)
    proj_v10_bc1_alb_mb = (proj_atlases * atlas_px * 0.5 * mip_f) / (1024 ** 2)     # 4bpp albedo only
    proj_v10_bc1_both_mb = (proj_atlases * atlas_px * 2 * 0.5 * mip_f) / (1024 ** 2)

    elapsed = time.time() - t0
    print("\n" + "=" * 78, flush=True)
    print(f"V10 EXPORT COMPLETE in {elapsed:.2f}s!", flush=True)
    print("=" * 78, flush=True)
    print(f"  Output GLB          : {out_glb} ({glb_bytes / 1e6:.2f} MB)", flush=True)
    if v9_bytes:
        ratio_x = v9_bytes / float(max(glb_bytes, 1))
        print(f"  Legacy V9 GLB       : {V9_GLB} ({v9_bytes / 1e6:.2f} MB)  ->  {ratio_x:.2f}x SMALLER!", flush=True)
    print(f"  Atlas Directory     : {atlas_dir} ({n_atl} atlas pair(s) + atlas_manifest.json)", flush=True)
    print(f"  Buildings / Textures: {mapped_count} buildings, {n_tex} unique textures -> {n_atl} atlas(es)", flush=True)
    print(f"  Geometry            : {total_quads} quads ({total_quads * 2} tris, {total_tiled_subdivs} tiled sub-quads)", flush=True)
    print(f"  Active 4x4 Chunks   : {len(chunk_objs)}/{grid*grid} populated:", flush=True)
    for cs in chunk_summary:
        print(
            f"    - {cs['name']:12s}: {cs['buildings']:4d} bldgs, {cs['quads']:5d} quads, "
            f"{cs['materials']:2d} atlas material(s)",
            flush=True,
        )
    print(
        f"  Pixel Footprint     : raw={total_raw_px/1e6:.2f} MP, cropped={total_crop_px/1e6:.2f} MP "
        f"-> active atlas slots={v10_active_px/1e6:.2f} MP ({total_crop_px/max(v10_active_px,1):.2f}x reduction)",
        flush=True,
    )
    print(f"  Current Run VRAM    : V9 uncomp={v9_vram_uncomp_mb:.1f} MB (BC7={v9_vram_bc7_mb:.1f} MB) | "
          f"V10 {n_atl}-atlas uncomp={v10_atlas_vram_uncomp_mb:.1f} MB (BC7={v10_atlas_vram_bc7_mb:.1f} MB, 4bpp={v10_atlas_vram_bc1_mb:.1f} MB)", flush=True)
    print(f"  1,600-Bldg Forecast : {proj_n} bldgs -> ONLY {proj_atlases} atlases ({per_atlas} slots/atlas)!", flush=True)
    print(f"    - Legacy V9 (1,600 mats): ~{proj_v9_glb_gb:.2f} GB GLB | {proj_v9_uncomp_gb:.2f} GB uncomp VRAM | {proj_v9_bc7_gb:.2f} GB BC7 VRAM | 1,600 draw calls", flush=True)
    print(f"    - V10 Atlas ({proj_atlases:2d} mats) : ~{proj_v10_glb_mb:.0f} MB GLB | {proj_v10_uncomp_mb:.0f} MB uncomp | {proj_v10_bc7_mb:.0f} MB BC7 | {proj_v10_bc1_both_mb:.0f} MB 4bpp ({proj_v10_bc1_alb_mb:.0f} MB albedo / {proj_v10_astc8_mb:.0f} MB ASTC-8x8) | ~12-16 visible draw calls!", flush=True)
    print("\n--- GODOT 4.8 (main.gd) DROP-IN INTEGRATION SNIPPET ---")
    print('  # Replace line 314 (`ai_hero_facades_v9.glb`) in godot_sim/scripts/main.gd with:')
    print('  # 4B. V10 GPU-Atlased 4x4 Spatial-Chunked AI Photographic City Facades (AIChunk_r_c)')
    print('  _load_glb_clean("res://assets_v4/ai_city_facades_v10.glb", world_root, 1200.0, 1, false)')
    print("=" * 78 + "\n", flush=True)


if __name__ == "__main__":
    main()
