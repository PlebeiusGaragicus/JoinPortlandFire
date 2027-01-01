#!/usr/bin/env python3
"""
V12-A5: AAA PACIFIC NORTHWEST MICRO-GROUND DETAIL GLB GENERATOR (Blender 5.3 + NumPy)

Generates 5 ultra-low-poly, handcrafted PBR micro-detail GLBs for Portland Fire Station 9 & FMA 09:
  1. godot_sim/assets_v4/v12_ground_petal_drift.glb   — Drifted pink Portland cherry-blossom petals
  2. godot_sim/assets_v4/v12_ground_maple_leaves.glb  — Damp golden/amber PNW Bigleaf Maple leaf pile
  3. godot_sim/assets_v4/v12_ground_storm_grate.glb   — PBOT cast-iron curb storm drain inlet grate
  4. godot_sim/assets_v4/v12_ground_manhole_pbot.glb  — City of Portland BES cast-iron manhole cover
  5. godot_sim/assets_v4/v12_ground_curb_weeds.glb    — PNW sidewalk-crack moss/clover/dandelion tufts

Strict invariants enforced & self-verified on every GLB:
  - Exact min_y == 0.000 m in Godot Y-up space
  - <= 280 triangles per GLB
  - Exactly 1 PBR material per GLB (1 draw call per MultiMesh chunk)
  - Blender 5.3 save-reload-pack image pipeline (ZERO black embedded textures!)
  - Writes ONLY godot_sim/assets_v4/v12_ground_*.glb (temp PNGs cleaned immediately)

Run:
  /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 \
      --python /Users/anon/Documents/Station9FMA/scripts/build_v12_pnw_ground_detail.py
"""

import json
import math
import os
import random
import struct
import sys
import tempfile
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "godot_sim" / "assets_v4"
OUT_DIR.mkdir(parents=True, exist_ok=True)

TEX_SIZE = 512
MAX_TRIS = 280


# =============================================================================
# 1. BLENDER 5.3 SAVE-RELOAD IMAGE PACKING + NOISE / NORMAL / DILATION HELPERS
# =============================================================================

def _clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def _pack_rgba_image(name: str, rgba_top_down: np.ndarray, srgb: bool = True, has_alpha: bool = True):
    """
    Blender 5.3 save-reload-pack fix:
    Write numpy (H, W, 3|4) top-down [0..1] array to a temp PNG, remove the in-memory image,
    reload from disk via bpy.data.images.load(), set colorspace, pack(), and delete the temp PNG.
    Guarantees 100% crisp, non-black embedded PNG textures inside exported GLBs!
    """
    h, w, c = rgba_top_down.shape
    if c == 3:
        rgba = np.ones((h, w, 4), dtype=np.float32)
        rgba[..., :3] = rgba_top_down
    else:
        rgba = rgba_top_down.astype(np.float32, copy=False)

    # Blender image buffers are bottom-up; flipud so row 0 is top of PNG (UV.y = 1.0)
    flipped = np.flipud(np.clip(rgba, 0.0, 1.0)).astype(np.float32)

    tmp_img = bpy.data.images.new(name=name + "_tmp", width=w, height=h, alpha=has_alpha, float_buffer=False)
    tmp_img.pixels.foreach_set(flipped.ravel())
    tmp_img.update()

    tmp_dir = Path(tempfile.mkdtemp(prefix="v12_ground_tex_"))
    fp = tmp_dir / f"{name}.png"
    tmp_img.filepath_raw = str(fp)
    tmp_img.file_format = "PNG"
    tmp_img.save()
    bpy.data.images.remove(tmp_img)

    img = bpy.data.images.load(str(fp))
    img.name = name
    img.colorspace_settings.name = "sRGB" if srgb else "Non-Color"
    img.pack()

    try:
        os.remove(fp)
        os.rmdir(tmp_dir)
    except OSError:
        pass
    return img


def _tile_noise(size: int, freq_x: int, freq_y: int, rng: np.random.Generator) -> np.ndarray:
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


def _fbm(size: int, base_f: int, octaves: int, rng: np.random.Generator, persistence: float = 0.54) -> np.ndarray:
    acc = np.zeros((size, size), dtype=np.float32)
    amp = 1.0
    norm = 0.0
    f = base_f
    for _ in range(octaves):
        acc += amp * _tile_noise(size, min(f, size // 2), min(f, size // 2), rng)
        norm += amp
        amp *= persistence
        f *= 2
    return acc / max(norm, 1e-6)


def _height_to_normal(height: np.ndarray, strength: float = 3.2, wrap: bool = False) -> np.ndarray:
    hp = np.pad(height, 1, mode="wrap" if wrap else "edge")
    dx = (
        (hp[0:-2, 2:] + 2.0 * hp[1:-1, 2:] + hp[2:, 2:]) -
        (hp[0:-2, 0:-2] + 2.0 * hp[1:-1, 0:-2] + hp[2:, 0:-2])
    ) * (0.125 * strength)
    dy_row = (
        (hp[2:, 0:-2] + 2.0 * hp[2:, 1:-1] + hp[2:, 2:]) -
        (hp[0:-2, 0:-2] + 2.0 * hp[0:-2, 1:-1] + hp[0:-2, 2:])
    ) * (0.125 * strength)
    nx = -dx
    ny = dy_row
    nz = np.ones_like(nx)
    inv_len = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz + 1e-8)
    nor = np.empty((height.shape[0], height.shape[1], 3), dtype=np.float32)
    nor[..., 0] = np.clip(nx * inv_len * 0.5 + 0.5, 0.0, 1.0)
    nor[..., 1] = np.clip(ny * inv_len * 0.5 + 0.5, 0.0, 1.0)
    nor[..., 2] = np.clip(nz * inv_len * 0.5 + 0.5, 0.0, 1.0)
    return nor


def _dilate_alpha_maps(rgb: np.ndarray, alpha: np.ndarray, normal: np.ndarray, rough: np.ndarray, iters: int = 24):
    """24-pass edge dilation outward from opaque texels so mipmaps NEVER bleed black halos."""
    valid = alpha > 0.30
    out_rgb = rgb.copy()
    out_nor = normal.copy()
    out_rgh = rough.copy()
    out_nor[~valid] = (0.5, 0.5, 1.0)
    out_rgh[~valid] = 0.50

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

    if not filled.all() and valid.any():
        out_rgb[~filled] = rgb[valid].mean(axis=0)
        out_nor[~filled] = (0.5, 0.5, 1.0)
        out_rgh[~filled] = float(rough[valid].mean())
    return out_rgb, out_nor, out_rgh


def _make_single_pbr_material(
    mat_name: str,
    albedo_rgba: np.ndarray,
    normal_rgb: np.ndarray,
    rough_map: np.ndarray,
    metal_map: np.ndarray = None,
    alpha_cutout: bool = False,
    two_sided: bool = False,
    normal_strength: float = 0.90,
):
    """Build 1 single Principled BSDF PBR material with packed non-black textures (glTF 2.0 ready)."""
    mat = bpy.data.materials.new(mat_name)
    if mat.node_tree is None:
        mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    # Albedo (+ optional Alpha)
    img_alb = _pack_rgba_image(f"{mat_name}_albedo", albedo_rgba, srgb=True, has_alpha=alpha_cutout)
    t_alb = nt.nodes.new("ShaderNodeTexImage")
    t_alb.image = img_alb
    nt.links.new(t_alb.outputs["Color"], bsdf.inputs["Base Color"])
    if alpha_cutout:
        # Use Math GREATER_THAN so glTF 2.0 exports crisp alphaMode="MASK" (alphaCutoff=0.36) instead of BLEND!
        m_cut = nt.nodes.new("ShaderNodeMath")
        m_cut.operation = "GREATER_THAN"
        m_cut.inputs[1].default_value = 0.36
        nt.links.new(t_alb.outputs["Alpha"], m_cut.inputs[0])
        nt.links.new(m_cut.outputs["Value"], bsdf.inputs["Alpha"])

    # Normal Map
    img_nor = _pack_rgba_image(f"{mat_name}_normal", normal_rgb, srgb=False, has_alpha=False)
    t_nor = nt.nodes.new("ShaderNodeTexImage")
    t_nor.image = img_nor
    nmap = nt.nodes.new("ShaderNodeNormalMap")
    nmap.inputs["Strength"].default_value = normal_strength
    nt.links.new(t_nor.outputs["Color"], nmap.inputs["Color"])
    nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])

    # ORM / Roughness+Metallic Map (glTF packs Green=Roughness, Blue=Metallic from SeparateColor)
    h, w = rough_map.shape
    orm = np.zeros((h, w, 3), dtype=np.float32)
    orm[..., 0] = 1.0  # AO default 1.0
    orm[..., 1] = np.clip(rough_map, 0.04, 0.98)
    orm[..., 2] = np.clip(metal_map, 0.0, 1.0) if metal_map is not None else 0.0
    img_orm = _pack_rgba_image(f"{mat_name}_orm", orm, srgb=False, has_alpha=False)
    t_orm = nt.nodes.new("ShaderNodeTexImage")
    t_orm.image = img_orm
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(t_orm.outputs["Color"], sep.inputs["Color"])
    nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
    if metal_map is not None:
        nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])
    else:
        bsdf.inputs["Metallic"].default_value = 0.0

    mat.use_backface_culling = not two_sided
    return mat


def _finalize_and_export(bm: bmesh.types.BMesh, name: str, mat, out_path: Path, smooth_shading: bool = False):
    """Triangulate, ground exact min_z == 0.000 (-> Godot min_y == 0.000), export single-material GLB."""
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])

    min_z = min(v.co.z for v in bm.verts)
    for v in bm.verts:
        v.co.z -= min_z
    for f in bm.faces:
        f.material_index = 0
        f.smooth = smooth_shading

    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(mat)

    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    bpy.ops.object.select_all(action="DESELECT")
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob

    bpy.ops.export_scene.gltf(
        filepath=str(out_path),
        export_format="GLB",
        use_selection=True,
        export_apply=True,
        export_yup=True,
        export_normals=True,
        export_tangents=True,
        export_materials="EXPORT",
        export_animations=False,
        export_image_format="AUTO",
    )


def _add_uv_quad(bm, uv_layer, pts, uvs):
    verts = [bm.verts.new(p) for p in pts]
    f = bm.faces.new(verts)
    for lp, uv in zip(f.loops, uvs):
        lp[uv_layer].uv = uv
    return f


def _add_bent_card(bm, uv_layer, center, width, length, yaw, pitch, roll, cup_z, uv_rect):
    """4-triangle gently cupped/curled 3D botanical card (2x1 hinged diamond/grid)."""
    u0, v0, u1, v1 = uv_rect
    um = 0.5 * (u0 + u1)
    hw = width * 0.5
    hl = length * 0.5
    rot = Euler((pitch, roll, yaw), "XYZ").to_matrix()

    # 6 vertices -> 2 quads -> 4 tris with organic upward/downward cup
    local_pts = [
        Vector((-hw, -hl, cup_z * 0.65)),
        Vector((0.0, -hl, 0.0)),
        Vector((hw, -hl, cup_z * 0.65)),
        Vector((-hw, hl, cup_z)),
        Vector((0.0, hl, cup_z * 0.25)),
        Vector((hw, hl, cup_z)),
    ]
    wpts = [center + rot @ p for p in local_pts]
    vs = [bm.verts.new(p) for p in wpts]

    f0 = bm.faces.new((vs[0], vs[1], vs[4], vs[3]))
    for lp, uv in zip(f0.loops, ((u0, v0), (um, v0), (um, v1), (u0, v1))):
        lp[uv_layer].uv = uv

    f1 = bm.faces.new((vs[1], vs[2], vs[5], vs[4]))
    for lp, uv in zip(f1.loops, ((um, v0), (u1, v0), (u1, v1), (um, v1))):
        lp[uv_layer].uv = uv


# =============================================================================
# 2. ASSET 1: v12_ground_petal_drift.glb — PORTLAND CHERRY BLOSSOM PETAL DRIFT
# =============================================================================

def _stamp_sakura_petal(rgb, alpha, height, rough, cx, cy, rx, ry, ang, col_tip, col_base, h_base):
    """Stamp a botanically authentic notched obovate Portland sakura petal into top-down canvas."""
    s = rgb.shape[0]
    pad = int(max(rx, ry) * 1.45) + 3
    x0, x1 = max(0, int(cx - pad)), min(s, int(cx + pad + 1))
    y0, y1 = max(0, int(cy - pad)), min(s, int(cy + pad + 1))
    if x0 >= x1 or y0 >= y1:
        return
    yy, xx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
    dx = xx - cx
    dy = yy - cy
    ca, sa = math.cos(ang), math.sin(ang)
    lx = (dx * ca + dy * sa) / max(rx, 1.0)
    ly = (-dx * sa + dy * ca) / max(ry, 1.0)

    # Obovate sakura shape: wider near tip (ly > 0), tapered claw at base (ly < 0), iconic V-notch at tip!
    width_mod = 0.72 + 0.34 * np.clip((ly + 0.8) * 0.65, 0.0, 1.2)
    u = lx / np.maximum(width_mod, 0.25)
    r2 = u * u + ly * ly
    # Iconic apical cherry-petal cleft notch at ly > 0.55 near u == 0
    notch = 0.24 * np.exp(-((u * 4.5) ** 2)) * np.clip((ly - 0.35) / 0.65, 0.0, 1.0)
    dist = np.sqrt(r2) + notch
    mask = np.clip((1.0 - dist) * 7.5, 0.0, 1.0)
    if not (mask > 0.02).any():
        return

    # Delicate pink-to-white color gradient + subtle radial petal venation
    grad_t = np.clip((ly + 1.0) * 0.5, 0.0, 1.0)
    vein = 0.5 + 0.5 * np.cos(u * 14.0 + ly * 2.5)
    col = col_base[None, None, :] * (1.0 - grad_t[..., None]) + col_tip[None, None, :] * grad_t[..., None]
    col = col * (0.96 + 0.05 * vein[..., None])

    # Soft cupped petal relief height
    cup = np.clip(1.0 - dist, 0.0, 1.0)
    h_val = h_base + 0.14 * cup + 0.03 * vein * cup
    r_val = 0.42 + 0.14 * (1.0 - cup)

    # Alpha-over compositing with soft shadow darkening underneath newly stamped petals
    sub_rgb = rgb[y0:y1, x0:x1]
    sub_a = alpha[y0:y1, x0:x1]
    sub_h = height[y0:y1, x0:x1]
    sub_r = rough[y0:y1, x0:x1]

    # Subtle ambient shadow ONLY on already-opaque underlying petals (zero gray rim on transparent edges!)
    sh_mask = np.clip((1.12 - dist) * 4.2, 0.0, 1.0) * (1.0 - mask) * np.clip(sub_a * 2.5, 0.0, 1.0) * 0.24
    sub_rgb *= (1.0 - sh_mask[..., None])

    # Crisp clean petal color on first paint (avoid blending with black empty canvas when sub_a == 0!)
    blend_w = np.where(sub_a > 0.05, mask, np.where(mask > 0.02, 1.0, 0.0))
    rgb[y0:y1, x0:x1] = sub_rgb * (1.0 - blend_w[..., None]) + col * blend_w[..., None]
    alpha[y0:y1, x0:x1] = np.maximum(sub_a, mask)
    height[y0:y1, x0:x1] = np.where(mask > 0.15, np.maximum(sub_h, h_val), sub_h)
    rough[y0:y1, x0:x1] = sub_r * (1.0 - mask) + r_val * mask


def build_petal_drift():
    _clear_scene()
    s = TEX_SIZE
    rng = np.random.Generator(np.random.PCG64(1201))

    rgb = np.zeros((s, s, 3), dtype=np.float32)
    alpha = np.zeros((s, s), dtype=np.float32)
    height = np.zeros((s, s), dtype=np.float32)
    rough = np.full((s, s), 0.50, dtype=np.float32)

    palettes = [
        (np.array([0.99, 0.87, 0.92]), np.array([0.86, 0.44, 0.59])),  # Yoshino blush
        (np.array([0.97, 0.74, 0.84]), np.array([0.80, 0.34, 0.52])),  # Kwanzan sakura rose
        (np.array([0.99, 0.94, 0.96]), np.array([0.92, 0.64, 0.75])),  # Pale ivory-pink
        (np.array([0.94, 0.66, 0.78]), np.array([0.74, 0.28, 0.46])),  # Damp deep sakura
    ]

    # Lower UV region (V 0.00..0.62 -> rows 195..511): dense organic curb-gutter drift cluster
    for i in range(185):
        # Elongated organic drift density concentrated along horizontal spine with feathered edges
        u = rng.normal(0.50, 0.23)
        v_rel = rng.normal(0.48, 0.20)
        if u < 0.06 or u > 0.94 or v_rel < 0.08 or v_rel > 0.92:
            continue
        # Soft organic wave modulation so drift silhouette is wispy & wind-swept, never rectangular
        edge_d = ((u - 0.5) / 0.44) ** 2 + ((v_rel - 0.5) / 0.41) ** 2
        if edge_d > 0.85 and rng.random() > 0.28:
            continue
        cx = u * s
        cy = (0.38 + (1.0 - v_rel) * 0.60) * s
        rx = float(rng.uniform(11.0, 22.0))
        ry = rx * float(rng.uniform(1.12, 1.42))
        ang = float(rng.uniform(0.0, math.tau))
        c_tip, c_base = palettes[int(rng.integers(0, len(palettes)))]
        # Slight damp darkening on lower layer petals
        layer_t = i / 185.0
        shade = 0.76 + 0.26 * layer_t
        _stamp_sakura_petal(rgb, alpha, height, rough, cx, cy, rx, ry, ang,
                            c_tip * shade, c_base * shade, 0.10 + 0.55 * layer_t)

    # Upper UV region (V 0.65..0.98 -> rows 10..180): 4 crisp hero petal clusters for 3D floating cards
    hero_slots = [(0.13, 0.18), (0.38, 0.18), (0.63, 0.18), (0.87, 0.18)]
    for si, (hu, hv_top) in enumerate(hero_slots):
        hcx, hcy = hu * s, hv_top * s
        n_pet = 5 if si == 0 else (3 if si in (1, 2) else 2)
        for pi in range(n_pet):
            a = (math.tau * pi / n_pet) + si * 0.7 + float(rng.uniform(-0.25, 0.25))
            off = 14.0 if n_pet == 5 else (11.0 if n_pet == 3 else 7.0)
            px = hcx + math.cos(a) * off
            py = hcy + math.sin(a) * off
            c_tip, c_base = palettes[(si + pi) % len(palettes)]
            _stamp_sakura_petal(rgb, alpha, height, rough, px, py, 20.0, 26.0, a + math.pi * 0.5,
                                c_tip, c_base, 0.35 + 0.08 * pi)

    normal = _height_to_normal(height, strength=3.6, wrap=False)
    rgb, normal, rough = _dilate_alpha_maps(rgb, alpha, normal, rough, iters=24)
    albedo_rgba = np.dstack([rgb, alpha])

    mat = _make_single_pbr_material(
        "Mat_V12_PetalDrift", albedo_rgba, normal, rough,
        metal_map=None, alpha_cutout=True, two_sided=True, normal_strength=0.85,
    )

    # Build low organic gutter-drift mesh + 28 cupped 3D hero petal cards (<= 220 tris!)
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    py_rng = random.Random(1201)

    # Organic curb-hugging drift blanket (6x3 quads = 36 tris)
    nx, ny = 6, 3
    len_x, wid_y = 1.68, 0.72
    grid = []
    for iy in range(ny + 1):
        row = []
        ty = iy / ny  # 0 = road side, 1 = curb side
        for ix in range(nx + 1):
            tx = ix / nx
            x = (tx - 0.5) * len_x
            y = (ty - 0.5) * wid_y
            # Subtle mound peaking gently toward curb gutter spine, pinned to 0.000 along outer skirt
            env_x = math.sin(tx * math.pi)
            env_y = math.sin(ty * math.pi) * (0.65 + 0.55 * ty)
            z = 0.028 * env_x * env_y + (0.004 * math.sin(tx * 9.0 + ty * 5.0) * env_x * env_y)
            row.append(bm.verts.new((x, y, max(0.0, z))))
        grid.append(row)

    for iy in range(ny):
        for ix in range(nx):
            v00, v10 = grid[iy][ix], grid[iy][ix + 1]
            v11, v01 = grid[iy + 1][ix + 1], grid[iy + 1][ix]
            f = bm.faces.new((v00, v10, v11, v01))
            u0, u1 = ix / nx, (ix + 1) / nx
            v0, v1 = (iy / ny) * 0.60, ((iy + 1) / ny) * 0.60
            for lp, uv in zip(f.loops, ((u0, v0), (u1, v0), (u1, v1), (u0, v1))):
                lp[uv_layer].uv = uv

    # 30 curled 3D sakura petal clusters scattered organically across & spilling off the drift (120 tris)
    slot_uvs = [
        (0.02, 0.66, 0.24, 0.98),
        (0.27, 0.66, 0.49, 0.98),
        (0.52, 0.66, 0.74, 0.98),
        (0.77, 0.66, 0.98, 0.98),
    ]
    for ci in range(30):
        tx = py_rng.gauss(0.5, 0.24)
        ty = py_rng.gauss(0.54, 0.22)
        tx = max(0.05, min(0.95, tx))
        ty = max(0.06, min(0.94, ty))
        x = (tx - 0.5) * len_x * 1.04
        y = (ty - 0.5) * wid_y * 1.02
        env = math.sin(tx * math.pi) * math.sin(ty * math.pi)
        base_z = 0.004 + 0.022 * env + py_rng.uniform(0.0, 0.006)
        sz = py_rng.uniform(0.11, 0.21)
        _add_bent_card(
            bm, uv_layer,
            Vector((x, y, base_z)),
            sz, sz * py_rng.uniform(0.85, 1.15),
            yaw=py_rng.uniform(0.0, math.tau),
            pitch=py_rng.uniform(-0.14, 0.14),
            roll=py_rng.uniform(-0.14, 0.14),
            cup_z=py_rng.uniform(0.004, 0.012),
            uv_rect=slot_uvs[ci % 4],
        )

    out_path = OUT_DIR / "v12_ground_petal_drift.glb"
    _finalize_and_export(bm, "V12_Ground_PetalDrift", mat, out_path, smooth_shading=True)
    return out_path


# =============================================================================
# 3. ASSET 2: v12_ground_maple_leaves.glb — DAMP GOLDEN BIGLEAF MAPLE DRIFT
# =============================================================================

def _stamp_bigleaf_maple(rgb, alpha, height, rough, cx, cy, rad, ang, col_main, col_edge, h_base):
    """Stamp an authentic 5-lobed serrated Pacific NW Bigleaf Maple (Acer macrophyllum) leaf."""
    s = rgb.shape[0]
    pad = int(rad * 1.35) + 3
    x0, x1 = max(0, int(cx - pad)), min(s, int(cx + pad + 1))
    y0, y1 = max(0, int(cy - pad)), min(s, int(cy + pad + 1))
    if x0 >= x1 or y0 >= y1:
        return
    yy, xx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
    dx = xx - cx
    dy = yy - cy
    ca, sa = math.cos(ang), math.sin(ang)
    lx = (dx * ca + dy * sa) / max(rad, 1.0)
    ly = (-dx * sa + dy * ca) / max(rad, 1.0)

    r = np.sqrt(lx * lx + ly * ly) + 1e-6
    theta = np.arctan2(ly, lx)  # 0 = tip (+X), +/-pi = petiole base (-X)

    # 5 broad palmate Pacific NW Bigleaf Maple (Acer macrophyllum) lobes with broad toothed margins
    lobe0 = np.exp(-((theta / 0.50) ** 2)) * 1.02
    lobe1 = np.exp(-(((np.abs(theta) - 0.98) / 0.46) ** 2)) * 0.94
    lobe2 = np.exp(-(((np.abs(theta) - 1.98) / 0.42) ** 2)) * 0.68
    base_palm = np.where(np.abs(theta) > 2.55, 0.24, 0.54)
    serration = 0.070 * np.sin(theta * 17.0) * np.clip(1.0 - np.abs(theta) / 2.6, 0.0, 1.0)
    r_max = np.maximum(np.maximum(lobe0, np.maximum(lobe1, lobe2)), base_palm) + serration

    # Short slender woody petiole stem extending to -X
    stem_m = (lx < -0.18) & (lx > -0.78) & (np.abs(ly) < 0.042)
    mask = np.clip((r_max - r) * 9.5, 0.0, 1.0)
    mask = np.where(stem_m, np.maximum(mask, 0.92), mask)
    if not (mask > 0.02).any():
        return

    # Palmate midribs & secondary venation
    d_v0 = np.abs(theta)
    d_v1 = np.abs(np.abs(theta) - 0.98)
    d_v2 = np.abs(np.abs(theta) - 1.98)
    vein_d = np.minimum(d_v0, np.minimum(d_v1, d_v2)) * r
    vein_ridge = np.exp(-((vein_d / 0.036) ** 2)) * np.clip(1.05 - r, 0.0, 1.0)

    edge_t = np.clip(r / np.maximum(r_max, 0.2), 0.0, 1.0)
    col = col_main[None, None, :] * (1.0 - edge_t[..., None] * 0.52) + col_edge[None, None, :] * (edge_t[..., None] * 0.52)
    # Dark damp veins + subtle organic mottling
    col = col * (1.0 - 0.26 * vein_ridge[..., None])
    col = np.where(stem_m[..., None], np.array([0.28, 0.16, 0.07], dtype=np.float32), col)

    h_val = h_base + 0.16 * np.clip(1.0 - edge_t * 0.65, 0.0, 1.0) + 0.08 * vein_ridge
    # Glossy damp Pacific NW maple leaves -> low wet roughness (0.20..0.38)!
    r_val = 0.20 + 0.16 * edge_t + 0.10 * vein_ridge

    sub_rgb = rgb[y0:y1, x0:x1]
    sub_a = alpha[y0:y1, x0:x1]
    sub_h = height[y0:y1, x0:x1]
    sub_r = rough[y0:y1, x0:x1]

    sh_m = np.clip((r_max + 0.12 - r) * 5.0, 0.0, 1.0) * (1.0 - mask) * np.clip(sub_a * 2.5, 0.0, 1.0) * 0.28
    sub_rgb *= (1.0 - sh_m[..., None])

    blend_w = np.where(sub_a > 0.05, mask, np.where(mask > 0.02, 1.0, 0.0))
    rgb[y0:y1, x0:x1] = sub_rgb * (1.0 - blend_w[..., None]) + col * blend_w[..., None]
    alpha[y0:y1, x0:x1] = np.maximum(sub_a, mask)
    height[y0:y1, x0:x1] = np.where(mask > 0.15, np.maximum(sub_h, h_val), sub_h)
    rough[y0:y1, x0:x1] = sub_r * (1.0 - mask) + r_val * mask


def build_maple_leaves():
    _clear_scene()
    s = TEX_SIZE
    rng = np.random.Generator(np.random.PCG64(1202))

    rgb = np.zeros((s, s, 3), dtype=np.float32)
    alpha = np.zeros((s, s), dtype=np.float32)
    height = np.zeros((s, s), dtype=np.float32)
    rough = np.full((s, s), 0.32, dtype=np.float32)

    palettes = [
        (np.array([0.85, 0.62, 0.16]), np.array([0.62, 0.34, 0.09])),  # Golden Bigleaf amber
        (np.array([0.78, 0.44, 0.12]), np.array([0.46, 0.19, 0.07])),  # Burnished russet copper
        (np.array([0.88, 0.72, 0.22]), np.array([0.64, 0.44, 0.12])),  # Bright Oregon gold
        (np.array([0.54, 0.36, 0.14]), np.array([0.30, 0.18, 0.08])),  # Damp weathered bronze
        (np.array([0.68, 0.56, 0.18]), np.array([0.42, 0.31, 0.10])),  # Late-green turning ochre
    ]

    # Lower UV region (V 0.00..0.60 -> rows 204..511): damp gutter leaf-drift bed
    for i in range(78):
        u = rng.normal(0.50, 0.22)
        v_rel = rng.normal(0.49, 0.19)
        if u < 0.08 or u > 0.92 or v_rel < 0.10 or v_rel > 0.90:
            continue
        edge_d = ((u - 0.5) / 0.43) ** 2 + ((v_rel - 0.5) / 0.40) ** 2
        if edge_d > 0.88 and rng.random() > 0.30:
            continue
        cx = u * s
        cy = (0.40 + (1.0 - v_rel) * 0.58) * s
        rad = float(rng.uniform(28.0, 48.0))
        ang = float(rng.uniform(0.0, math.tau))
        c_m, c_e = palettes[int(rng.integers(0, len(palettes)))]
        layer_t = i / 78.0
        shade = 0.68 + 0.35 * layer_t
        _stamp_bigleaf_maple(rgb, alpha, height, rough, cx, cy, rad, ang,
                             c_m * shade, c_e * shade, 0.08 + 0.58 * layer_t)

    # Upper UV region (V 0.64..0.98 -> rows 10..184): 4 crisp individual hero maple leaves
    for si in range(4):
        hcx = (0.125 + si * 0.25) * s
        hcy = 0.185 * s
        c_m, c_e = palettes[si]
        _stamp_bigleaf_maple(rgb, alpha, height, rough, hcx, hcy, 52.0, -0.35 + si * 0.45,
                             c_m, c_e, 0.45)

    # Subtle micro-vein & damp surface grain
    grain = _fbm(s, 24, 3, rng)
    height = np.clip(height + (grain - 0.5) * 0.04, 0.0, 1.0)
    rough = np.clip(rough + (grain - 0.5) * 0.07, 0.18, 0.46)

    normal = _height_to_normal(height, strength=4.2, wrap=False)
    rgb, normal, rough = _dilate_alpha_maps(rgb, alpha, normal, rough, iters=24)
    albedo_rgba = np.dstack([rgb, alpha])

    mat = _make_single_pbr_material(
        "Mat_V12_MapleLeaves", albedo_rgba, normal, rough,
        metal_map=None, alpha_cutout=True, two_sided=True, normal_strength=0.95,
    )

    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    py_rng = random.Random(1202)

    # Mounded curb-gutter leaf drift bed (6x3 quads = 36 tris)
    nx, ny = 6, 3
    len_x, wid_y = 1.86, 0.82
    grid = []
    for iy in range(ny + 1):
        row = []
        ty = iy / ny
        for ix in range(nx + 1):
            tx = ix / nx
            x = (tx - 0.5) * len_x
            y = (ty - 0.5) * wid_y
            env_x = math.sin(tx * math.pi)
            env_y = math.sin(ty * math.pi) * (0.62 + 0.58 * ty)
            z = 0.044 * env_x * env_y + 0.006 * math.cos(tx * 11.0 - ty * 6.0) * env_x * env_y
            row.append(bm.verts.new((x, y, max(0.0, z))))
        grid.append(row)

    for iy in range(ny):
        for ix in range(nx):
            v00, v10 = grid[iy][ix], grid[iy][ix + 1]
            v11, v01 = grid[iy + 1][ix + 1], grid[iy + 1][ix]
            f = bm.faces.new((v00, v10, v11, v01))
            u0, u1 = ix / nx, (ix + 1) / nx
            v0, v1 = (iy / ny) * 0.58, ((iy + 1) / ny) * 0.58
            for lp, uv in zip(f.loops, ((u0, v0), (u1, v0), (u1, v1), (u0, v1))):
                lp[uv_layer].uv = uv

    # 34 cupped 3D Bigleaf Maple leaves catching wet specular reflections (136 tris -> total 172 tris!)
    slot_uvs = [(i * 0.25 + 0.01, 0.65, (i + 1) * 0.25 - 0.01, 0.98) for i in range(4)]
    for ci in range(34):
        tx = max(0.06, min(0.94, py_rng.gauss(0.5, 0.23)))
        ty = max(0.08, min(0.93, py_rng.gauss(0.55, 0.21)))
        x = (tx - 0.5) * len_x * 1.03
        y = (ty - 0.5) * wid_y * 1.02
        env = math.sin(tx * math.pi) * math.sin(ty * math.pi)
        base_z = 0.006 + 0.036 * env + py_rng.uniform(0.0, 0.008)
        sz = py_rng.uniform(0.16, 0.24)
        _add_bent_card(
            bm, uv_layer,
            Vector((x, y, base_z)),
            sz, sz * py_rng.uniform(0.90, 1.10),
            yaw=py_rng.uniform(0.0, math.tau),
            pitch=py_rng.uniform(-0.16, 0.16),
            roll=py_rng.uniform(-0.16, 0.16),
            cup_z=py_rng.uniform(0.006, 0.016),
            uv_rect=slot_uvs[ci % 4],
        )

    out_path = OUT_DIR / "v12_ground_maple_leaves.glb"
    _finalize_and_export(bm, "V12_Ground_MapleLeaves", mat, out_path, smooth_shading=True)
    return out_path


# =============================================================================
# 4. ASSET 3: v12_ground_storm_grate.glb — PBOT CAST-IRON CURB STORM DRAIN GRATE
# =============================================================================

def _add_uv_box(bm, uv_layer, center, size, uv_fn):
    hx, hy, hz = size[0] * 0.5, size[1] * 0.5, size[2] * 0.5
    cx, cy, cz = center
    c = [
        Vector((cx - hx, cy - hy, cz - hz)),
        Vector((cx + hx, cy - hy, cz - hz)),
        Vector((cx + hx, cy + hy, cz - hz)),
        Vector((cx - hx, cy + hy, cz - hz)),
        Vector((cx - hx, cy - hy, cz + hz)),
        Vector((cx + hx, cy - hy, cz + hz)),
        Vector((cx + hx, cy + hy, cz + hz)),
        Vector((cx - hx, cy + hy, cz + hz)),
    ]
    vs = [bm.verts.new(p) for p in c]
    # Top + 4 vertical sides (skip unseen bottom face resting flush on asphalt -> saves tris!)
    faces_idx = [
        (4, 5, 6, 7),  # +Z top
        (0, 1, 5, 4),  # -Y front
        (1, 2, 6, 5),  # +X right
        (2, 3, 7, 6),  # +Y back
        (3, 0, 4, 7),  # -X left
    ]
    for fi in faces_idx:
        f = bm.faces.new([vs[k] for k in fi])
        for lp in f.loops:
            lp[uv_layer].uv = uv_fn(lp.vert.co)


def build_storm_grate():
    _clear_scene()
    s = TEX_SIZE
    rng = np.random.Generator(np.random.PCG64(1203))

    # Top-down planar PBR texture covering the 0.78m x 0.52m storm grate + dark catch-basin sump!
    # U in [0..1] maps X in [-0.39..+0.39], V in [0..1] maps Y in [-0.26..+0.26]
    # Wait: top-down image row 0 corresponds to V=1.0 (+Y curb side), row s-1 -> V=0.0 (-Y road side)
    yy, xx = np.mgrid[0:s, 0:s].astype(np.float32)
    u = xx / (s - 1.0)
    v = 1.0 - yy / (s - 1.0)

    n_cast = _fbm(s, 18, 4, rng)
    n_rust = _fbm(s, 9, 4, rng)
    n_fine = _fbm(s, 56, 3, rng)

    # Outer frame mask vs recessed inner opening (matches 3D frame: frame width 0.08m X, 0.075m Y)
    in_pit = (u > 0.115) & (u < 0.885) & (v > 0.155) & (v < 0.845)

    # Diamond anti-slip tread bumps embossed onto outer cast-iron frame rim
    du = np.abs(np.sin(u * math.pi * 24.0))
    dv = np.abs(np.sin(v * math.pi * 16.0))
    diamond = np.clip((du * dv - 0.35) * 2.5, 0.0, 1.0) * (~in_pit).astype(np.float32)

    # 4 corner anchor bolts on frame
    bolts = np.zeros((s, s), dtype=np.float32)
    for bu, bv in ((0.06, 0.08), (0.94, 0.08), (0.06, 0.92), (0.94, 0.92)):
        d2 = ((u - bu) / 0.024) ** 2 + ((v - bv) / 0.032) ** 2
        bolts = np.maximum(bolts, np.clip(1.0 - d2, 0.0, 1.0))

    # Base cast iron color with worn tire-swept pewter ridges & PNW rust pockets
    iron_dark = np.array([0.13, 0.145, 0.16], dtype=np.float32)
    iron_worn = np.array([0.33, 0.36, 0.39], dtype=np.float32)
    rust_col = np.array([0.38, 0.19, 0.09], dtype=np.float32)
    sump_col = np.array([0.025, 0.030, 0.036], dtype=np.float32)

    wear = np.clip(0.35 + 0.45 * diamond + 0.35 * bolts + (n_cast - 0.5) * 0.45, 0.0, 1.0)
    rust_m = np.clip((n_rust - 0.52) * 3.0, 0.0, 1.0) * (1.0 - 0.65 * diamond)

    rgb = iron_dark[None, None, :] * (1.0 - wear[..., None]) + iron_worn[None, None, :] * wear[..., None]
    rgb = rgb * (1.0 - rust_m[..., None] * 0.72) + rust_col[None, None, :] * (rust_m[..., None] * 0.72)

    # Dark catch-basin interior with subtle wet silt & leaf debris hint (remember grate bars use top strip V>0.85 or planar)
    # Wait: the 3D grate bars sit OVER the pit in X,Y — if they share planar UV with the pit, their top would sample sump_col!
    # SMART FIX: Put the pit floor in the top-left tiny swatch OR map the recessed pit to V in [0.0..0.14] dark sump band,
    # while ALL iron bars & frame sample the crisp metallic iron region [0.16..1.0]!
    # Even cleaner: Split atlas into TWO clean UV bands:
    #   - V in [0.22..1.00]: Cast-iron frame + iron bars (full diamond-tread border + brushed iron bar steel!)
    #   - V in [0.00..0.20]: Deep damp catch-basin sump pit interior (dark wet concrete/silt & shadow gradient!)
    is_sump_band = v < 0.21
    sump_grad = np.clip(0.55 + 0.45 * n_cast + 0.15 * n_fine, 0.0, 1.0)
    sump_rgb = sump_col[None, None, :] * sump_grad[..., None] + np.array([0.04, 0.03, 0.015], dtype=np.float32) * (n_rust[..., None] * 0.35)
    rgb = np.where(is_sump_band[..., None], sump_rgb, rgb)

    # On the iron band (v >= 0.21), add realistic machined grate-bar grain & curb flange embossing
    v_iron = np.clip((v - 0.21) / 0.79, 0.0, 1.0)
    border_m = (u < 0.10) | (u > 0.90) | (v_iron < 0.12) | (v_iron > 0.88)
    bar_wear = np.clip(0.42 + 0.36 * n_cast + 0.22 * (n_fine - 0.5), 0.0, 1.0)
    frame_diam = np.clip((np.abs(np.sin(u * math.pi * 26.0)) * np.abs(np.sin(v_iron * math.pi * 18.0)) - 0.32) * 2.6, 0.0, 1.0) * border_m

    iron_rgb = iron_dark[None, None, :] * (1.0 - bar_wear[..., None]) + iron_worn[None, None, :] * bar_wear[..., None]
    iron_rgb += np.array([0.08, 0.085, 0.09], dtype=np.float32) * frame_diam[..., None]
    iron_rgb = iron_rgb * (1.0 - rust_m[..., None] * 0.62) + rust_col[None, None, :] * (rust_m[..., None] * 0.62)
    rgb = np.where(is_sump_band[..., None], sump_rgb, iron_rgb)

    height = np.where(is_sump_band, 0.12 + 0.10 * n_fine, 0.45 + 0.28 * frame_diam + 0.12 * n_cast + 0.06 * n_fine)
    rough = np.where(is_sump_band, 0.30 + 0.20 * n_cast, np.clip(0.42 + 0.34 * rust_m - 0.10 * frame_diam + (n_fine - 0.5) * 0.10, 0.28, 0.84))
    metal = np.where(is_sump_band, 0.04, np.clip(0.84 - 0.52 * rust_m, 0.22, 0.90))
    normal = _height_to_normal(height, strength=3.8, wrap=False)

    mat = _make_single_pbr_material(
        "Mat_V12_StormGrate", rgb, normal, rough,
        metal_map=metal, alpha_cutout=False, two_sided=False, normal_strength=0.95,
    )

    # Build real 3D cast-iron PBOT storm drain inlet grate (0.78m x 0.52m, height 0.042m, <= 240 tris!)
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")

    w_x, d_y = 0.78, 0.52
    hx, hy = w_x * 0.5, d_y * 0.5
    fw_x, fw_y = 0.072, 0.068  # Outer cast-iron frame rim width
    frame_h = 0.036

    def iron_uv(co: Vector):
        u_c = max(0.01, min(0.99, (co.x + hx) / w_x))
        v_c = 0.23 + 0.75 * max(0.0, min(1.0, (co.y + hy) / d_y))
        return (u_c, v_c)

    # 4 outer cast-iron frame beams resting flush at z = 0.000 (4 x 10 = 40 tris)
    _add_uv_box(bm, uv_layer, (0.0, -hy + fw_y * 0.5, frame_h * 0.5), (w_x, fw_y, frame_h), iron_uv)
    _add_uv_box(bm, uv_layer, (0.0, hy - fw_y * 0.5, (frame_h + 0.006) * 0.5), (w_x, fw_y, frame_h + 0.006), iron_uv)  # Curb back lip
    inner_d = d_y - 2.0 * fw_y
    _add_uv_box(bm, uv_layer, (-hx + fw_x * 0.5, 0.0, frame_h * 0.5), (fw_x, inner_d, frame_h), iron_uv)
    _add_uv_box(bm, uv_layer, (hx - fw_x * 0.5, 0.0, frame_h * 0.5), (fw_x, inner_d, frame_h), iron_uv)

    # Recessed dark wet catch-basin pit interior floor at z = 0.003m (2 tris)
    ix0, ix1 = -hx + fw_x * 0.92, hx - fw_x * 0.92
    iy0, iy1 = -hy + fw_y * 0.92, hy - fw_y * 0.92
    _add_uv_quad(
        bm, uv_layer,
        [Vector((ix0, iy0, 0.003)), Vector((ix1, iy0, 0.003)), Vector((ix1, iy1, 0.003)), Vector((ix0, iy1, 0.003))],
        [(0.05, 0.02), (0.95, 0.02), (0.95, 0.19), (0.05, 0.19)],
    )

    # 7 genuine 3D parallel bicycle-safe cast-iron grate bars spanning the catch basin (7 x 10 = 70 tris)
    inner_w = w_x - 2.0 * fw_x + 0.012
    n_bars = 7
    bar_w = 0.024
    bar_h = 0.022
    bar_zc = frame_h - bar_h * 0.5 - 0.002
    for bi in range(n_bars):
        t = (bi + 0.5) / n_bars
        bx = -hx + fw_x + t * (w_x - 2.0 * fw_x)
        _add_uv_box(bm, uv_layer, (bx, 0.0, bar_zc), (bar_w, inner_d + 0.010, bar_h), iron_uv)

    # 2 perpendicular cast-iron structural cross-tie ribs (2 x 10 = 20 tris)
    for cy in (-inner_d * 0.24, inner_d * 0.24):
        _add_uv_box(bm, uv_layer, (0.0, cy, bar_zc - 0.002), (inner_w, 0.022, bar_h - 0.004), iron_uv)

    # Total = 40 + 2 + 70 + 20 = 132 tris (ultra-clean, genuinely 3D iron bars over dark recessed pit!)
    out_path = OUT_DIR / "v12_ground_storm_grate.glb"
    _finalize_and_export(bm, "V12_Ground_StormGrate", mat, out_path, smooth_shading=False)
    return out_path


# =============================================================================
# 5. ASSET 4: v12_ground_manhole_pbot.glb — PORTLAND BES CAST-IRON MANHOLE COVER
# =============================================================================

def build_manhole_pbot():
    _clear_scene()
    s = TEX_SIZE
    rng = np.random.Generator(np.random.PCG64(1204))

    yy, xx = np.mgrid[0:s, 0:s].astype(np.float32)
    u = xx / (s - 1.0)
    v = 1.0 - yy / (s - 1.0)
    dx = (u - 0.5) * 2.0
    dy = (v - 0.5) * 2.0
    r = np.sqrt(dx * dx + dy * dy)
    ang = np.arctan2(dy, dx)

    n_iron = _fbm(s, 14, 4, rng)
    n_rust = _fbm(s, 8, 4, rng)
    n_fine = _fbm(s, 52, 3, rng)

    # Authentic City of Portland BES circular cast-iron manhole relief heightfield:
    h = np.full((s, s), 0.44, dtype=np.float32)

    # Outer asphalt-rimmed cast-iron street collar (r = 0.86..1.00)
    outer_collar = (r >= 0.86) & (r <= 0.99)
    h = np.where(outer_collar, 0.58 + 0.05 * n_iron, h)

    # Deep dark recessed lid seating groove (r = 0.825..0.865)
    groove = (r >= 0.825) & (r < 0.865)
    h = np.where(groove, 0.14, h)

    # Raised embossed concentric Portland rings
    for rr, rw, rh in (
        (0.805, 0.022, 0.78),
        (0.690, 0.018, 0.74),
        (0.455, 0.020, 0.76),
        (0.245, 0.018, 0.74),
    ):
        ring_m = np.clip(1.0 - np.abs(r - rr) / rw, 0.0, 1.0)
        h = np.maximum(h, 0.44 + (rh - 0.44) * ring_m)

    # Classic Portland waffle-block / radial traction ribs between r = 0.47..0.79
    in_waffle = (r > 0.48) & (r < 0.785)
    rad_ribs = np.clip((np.cos(ang * 24.0) - 0.30) * 2.2, 0.0, 1.0)
    circ_ribs = np.clip((np.cos(r * 68.0) - 0.25) * 2.2, 0.0, 1.0)
    waffle_studs = np.maximum(rad_ribs * 0.75, (rad_ribs * circ_ribs)) * in_waffle.astype(np.float32)
    h = np.maximum(h, 0.46 + 0.28 * waffle_studs)

    # Inner Portland BES / SEWER embossed lug band (r = 0.27..0.43) — 16 crisp raised cast-iron letter/lug blocks
    in_band = (r > 0.28) & (r < 0.42)
    lugs = np.clip((np.cos(ang * 16.0) - 0.20) * 2.6, 0.0, 1.0) * np.clip(1.0 - np.abs(r - 0.35) / 0.055, 0.0, 1.0)
    h = np.maximum(h, 0.45 + 0.27 * lugs * in_band.astype(np.float32))

    # Central embossed medallion rosette (r < 0.22)
    center_med = np.clip((np.cos(ang * 8.0) * 0.5 + 0.5) * np.clip(1.0 - r / 0.22, 0.0, 1.0), 0.0, 1.0)
    h = np.maximum(h, 0.46 + 0.24 * center_med * (r < 0.22).astype(np.float32))

    # 2 recessed pry-bar pick slots + center vent hole
    pick1 = (np.abs(dx - 0.74) < 0.038) & (np.abs(dy) < 0.052)
    pick2 = (np.abs(dx + 0.74) < 0.038) & (np.abs(dy) < 0.052)
    vent_c = r < 0.042
    holes = pick1 | pick2 | vent_c
    h = np.where(holes, 0.05, h)

    # Micro foundry sand-cast texture
    h = np.clip(h + (n_fine - 0.5) * 0.045, 0.0, 1.0)

    # Realistic weathered Portland cast-iron albedo, metallic, and roughness
    iron_valley = np.array([0.11, 0.12, 0.135], dtype=np.float32)
    iron_crown = np.array([0.38, 0.405, 0.43], dtype=np.float32)
    rust_patina = np.array([0.39, 0.20, 0.095], dtype=np.float32)
    tar_edge = np.array([0.075, 0.078, 0.082], dtype=np.float32)

    high_t = np.clip((h - 0.42) / 0.36, 0.0, 1.0)
    rgb = iron_valley[None, None, :] * (1.0 - high_t[..., None]) + iron_crown[None, None, :] * high_t[..., None]
    # Foundry rust collects in recessed grooves & damp iron seams (NOT on tire-polished crowns!)
    rust_m = np.clip((n_rust - 0.46) * 2.6, 0.0, 1.0) * (1.0 - high_t * 0.78)
    rgb = rgb * (1.0 - rust_m[..., None] * 0.68) + rust_patina[None, None, :] * (rust_m[..., None] * 0.68)
    # Dark asphalt tar & road grit along outermost collar edge + inside groove/pick holes
    tar_m = np.clip((r - 0.93) / 0.07, 0.0, 1.0)
    rgb = rgb * (1.0 - tar_m[..., None] * 0.75) + tar_edge[None, None, :] * (tar_m[..., None] * 0.75)
    rgb = np.where((groove | holes)[..., None], rgb * 0.30, rgb)

    rough = np.clip(0.68 - 0.34 * high_t + 0.24 * rust_m + 0.15 * tar_m + (n_fine - 0.5) * 0.08, 0.28, 0.90)
    metal = np.clip(0.38 + 0.50 * high_t - 0.42 * rust_m - 0.55 * tar_m, 0.05, 0.90)
    metal = np.where(groove | holes, 0.08, metal)

    normal = _height_to_normal(h, strength=4.5, wrap=False)
    mat = _make_single_pbr_material(
        "Mat_V12_ManholePBOT", rgb, normal, rough,
        metal_map=metal, alpha_cutout=False, two_sided=False, normal_strength=1.0,
    )

    # 20-sided circular beveled cast-iron outer frame + recessed seating ring + crowned lid (180 tris!)
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    segs = 20
    r_max = 0.360  # 0.72m outer Portland BES frame diameter

    # Profile rings from outer base -> collar top -> seating groove -> lid rim -> center crown
    profile = [
        (0.360, 0.000),  # Outer base flush on asphalt
        (0.348, 0.018),  # Outer beveled cast-iron frame top
        (0.314, 0.015),  # Recessed lid seating groove
        (0.304, 0.022),  # Raised lid edge
        (0.180, 0.025),  # Mid lid crown
    ]
    rings = []
    for rad, z in profile:
        ring = []
        for i in range(segs):
            a = math.tau * i / segs
            ring.append(bm.verts.new((math.cos(a) * rad, math.sin(a) * rad, z)))
        rings.append(ring)

    center_v = bm.verts.new((0.0, 0.0, 0.026))

    def planar_uv(co: Vector):
        return (0.5 + (co.x / (2.0 * r_max)), 0.5 + (co.y / (2.0 * r_max)))

    for ri in range(len(rings) - 1):
        r0, r1 = rings[ri], rings[ri + 1]
        for i in range(segs):
            j = (i + 1) % segs
            f = bm.faces.new((r0[i], r0[j], r1[j], r1[i]))
            for lp in f.loops:
                lp[uv_layer].uv = planar_uv(lp.vert.co)

    inner_ring = rings[-1]
    for i in range(segs):
        j = (i + 1) % segs
        f = bm.faces.new((inner_ring[i], inner_ring[j], center_v))
        for lp in f.loops:
            lp[uv_layer].uv = planar_uv(lp.vert.co)

    # Total = 20 * 4 * 2 + 20 = 180 tris (<= 280!), exact min_y == 0.000, 1 material!
    out_path = OUT_DIR / "v12_ground_manhole_pbot.glb"
    _finalize_and_export(bm, "V12_Ground_ManholePBOT", mat, out_path, smooth_shading=True)
    return out_path


# =============================================================================
# 6. ASSET 5: v12_ground_curb_weeds.glb — PNW MOSS / CLOVER / DANDELION TUFTS
# =============================================================================

def _draw_capsule(rgb, alpha, height, rough, x0, y0, x1, y1, r0, r1, col0, col1, h_v, rgh_v):
    s = rgb.shape[0]
    pad = int(max(r0, r1)) + 3
    bx0, bx1 = max(0, int(min(x0, x1) - pad)), min(s, int(max(x0, x1) + pad + 1))
    by0, by1 = max(0, int(min(y0, y1) - pad)), min(s, int(max(y0, y1) + pad + 1))
    if bx0 >= bx1 or by0 >= by1:
        return
    yy, xx = np.mgrid[by0:by1, bx0:bx1].astype(np.float32)
    vx, vy = x1 - x0, y1 - y0
    l2 = max(vx * vx + vy * vy, 1e-4)
    t = np.clip(((xx - x0) * vx + (yy - y0) * vy) / l2, 0.0, 1.0)
    px, py = x0 + t * vx, y0 + t * vy
    d = np.sqrt((xx - px) ** 2 + (yy - py) ** 2)
    rad = r0 * (1.0 - t) + r1 * t
    m = np.clip((rad - d) * 1.45 + 0.5, 0.0, 1.0)
    if not (m > 0.02).any():
        return
    col = col0[None, None, :] * (1.0 - t[..., None]) + col1[None, None, :] * t[..., None]
    rgb[by0:by1, bx0:bx1] = rgb[by0:by1, bx0:bx1] * (1.0 - m[..., None]) + col * m[..., None]
    alpha[by0:by1, bx0:bx1] = np.maximum(alpha[by0:by1, bx0:bx1], m)
    height[by0:by1, bx0:bx1] = np.where(m > 0.2, np.maximum(height[by0:by1, bx0:bx1], h_v + 0.08 * np.clip(1.0 - d / np.maximum(rad, 1.0), 0.0, 1.0)), height[by0:by1, bx0:bx1])
    rough[by0:by1, bx0:bx1] = rough[by0:by1, bx0:bx1] * (1.0 - m) + rgh_v * m


def _draw_disc(rgb, alpha, height, rough, cx, cy, rad, col_in, col_out, h_v, rgh_v, serrated=0.0):
    s = rgb.shape[0]
    pad = int(rad * 1.25) + 3
    x0, x1 = max(0, int(cx - pad)), min(s, int(cx + pad + 1))
    y0, y1 = max(0, int(cy - pad)), min(s, int(cy + pad + 1))
    if x0 >= x1 or y0 >= y1:
        return
    yy, xx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
    dx, dy = xx - cx, yy - cy
    d = np.sqrt(dx * dx + dy * dy)
    ang = np.arctan2(dy, dx)
    rmax = rad * (1.0 + serrated * np.cos(ang * 18.0))
    m = np.clip((rmax - d) * 1.4 + 0.5, 0.0, 1.0)
    if not (m > 0.02).any():
        return
    t = np.clip(d / max(rad, 1.0), 0.0, 1.0)
    col = col_in[None, None, :] * (1.0 - t[..., None]) + col_out[None, None, :] * t[..., None]
    rgb[y0:y1, x0:x1] = rgb[y0:y1, x0:x1] * (1.0 - m[..., None]) + col * m[..., None]
    alpha[y0:y1, x0:x1] = np.maximum(alpha[y0:y1, x0:x1], m)
    height[y0:y1, x0:x1] = np.where(m > 0.2, np.maximum(height[y0:y1, x0:x1], h_v + 0.14 * (1.0 - t)), height[y0:y1, x0:x1])
    rough[y0:y1, x0:x1] = rough[y0:y1, x0:x1] * (1.0 - m) + rgh_v * m


def build_curb_weeds():
    _clear_scene()
    s = TEX_SIZE
    rng = np.random.Generator(np.random.PCG64(1205))

    rgb = np.zeros((s, s, 3), dtype=np.float32)
    alpha = np.zeros((s, s), dtype=np.float32)
    height = np.zeros((s, s), dtype=np.float32)
    rough = np.full((s, s), 0.42, dtype=np.float32)

    # ---- LOWER HALF (V 0.00..0.46 -> rows 276..511): Glossy emerald PNW brick-base moss pillow! ----
    n_moss1 = _fbm(s, 14, 4, rng)
    n_moss2 = _fbm(s, 48, 3, rng)
    yy, xx = np.mgrid[0:s, 0:s].astype(np.float32)
    u = xx / (s - 1.0)
    v = 1.0 - yy / (s - 1.0)

    moss_zone = v < 0.47
    # Organic scalloped moss-cushion silhouette within V 0.02..0.45
    v_m = np.clip((v - 0.02) / 0.43, 0.0, 1.0)
    ex = ((u - 0.5) / 0.46) ** 2 + ((v_m - 0.5) / 0.43) ** 2
    moss_edge = 1.0 - ex + (n_moss1 - 0.5) * 0.55
    moss_a = np.where(moss_zone, np.clip(moss_edge * 5.2, 0.0, 1.0), 0.0)

    moss_deep = np.array([0.08, 0.19, 0.055], dtype=np.float32)
    moss_mid = np.array([0.19, 0.40, 0.10], dtype=np.float32)
    moss_bright = np.array([0.40, 0.62, 0.16], dtype=np.float32)
    soil_dark = np.array([0.11, 0.095, 0.075], dtype=np.float32)

    m_t = np.clip(n_moss1 * 0.65 + n_moss2 * 0.45, 0.0, 1.0)
    moss_col = np.where(
        (m_t < 0.55)[..., None],
        moss_deep[None, None, :] * (1.0 - m_t[..., None] / 0.55) + moss_mid[None, None, :] * (m_t[..., None] / 0.55),
        moss_mid[None, None, :] * (1.0 - (m_t[..., None] - 0.55) / 0.45) + moss_bright[None, None, :] * ((m_t[..., None] - 0.55) / 0.45),
    )
    # Dark damp crack-soil edge where moss meets concrete
    edge_soil = np.clip((0.35 - moss_edge) * 2.4, 0.0, 1.0)
    moss_col = moss_col * (1.0 - edge_soil[..., None] * 0.55) + soil_dark[None, None, :] * (edge_soil[..., None] * 0.55)

    rgb = np.where(moss_zone[..., None], moss_col, rgb)
    alpha = np.where(moss_zone, moss_a, alpha)
    height = np.where(moss_zone, 0.25 + 0.45 * m_t * moss_a, height)
    # Glossy damp green Pacific NW moss patch!
    rough = np.where(moss_zone, np.clip(0.30 + 0.22 * (1.0 - m_t), 0.26, 0.54), rough)

    # ---- UPPER HALF (V 0.49..0.99 -> rows 4..260): 3 crisp PNW sidewalk-crack botanical cutout cards ----
    # Row y_base = 252 corresponds to V = 0.508 (bottom of cutout card anchored into moss!)
    y_bot = 252.0
    stem_dark = np.array([0.14, 0.30, 0.09], dtype=np.float32)
    leaf_green = np.array([0.24, 0.49, 0.13], dtype=np.float32)
    leaf_tip = np.array([0.42, 0.66, 0.18], dtype=np.float32)
    clover_col = np.array([0.21, 0.46, 0.15], dtype=np.float32)
    clover_v = np.array([0.44, 0.64, 0.34], dtype=np.float32)
    dand_core = np.array([0.92, 0.62, 0.06], dtype=np.float32)
    dand_petal = np.array([0.99, 0.84, 0.16], dtype=np.float32)

    # Card 0 (U 0.02..0.34): Dandelion rosette + 2 bright yellow Portland dandelion blooms + crack grass
    cx0 = 0.18 * s
    for bi in range(11):
        ang = -math.pi * 0.5 + (bi - 5) * 0.15 + float(rng.uniform(-0.04, 0.04))
        blen = float(rng.uniform(72.0, 142.0))
        x1 = cx0 + math.cos(ang) * blen * 0.72
        y1 = y_bot + math.sin(ang) * blen
        _draw_capsule(rgb, alpha, height, rough, cx0 + (bi - 5) * 4.0, y_bot, x1, y1,
                      5.2, 1.4, stem_dark, leaf_tip, 0.45, 0.36)
    # 2 upright dandelion flower stalks + vibrant sunny-yellow serrated blooms!
    for sx, sy, fr in ((cx0 - 20.0, y_bot - 165.0, 19.0), (cx0 + 24.0, y_bot - 142.0, 16.5)):
        _draw_capsule(rgb, alpha, height, rough, cx0 + (sx - cx0) * 0.25, y_bot, sx, sy,
                      3.2, 2.2, stem_dark, leaf_green, 0.55, 0.38)
        _draw_disc(rgb, alpha, height, rough, sx, sy, fr, dand_core, dand_petal, 0.72, 0.48, serrated=0.14)

    # Card 1 (U 0.35..0.67): Lush 3-leaf PNW white clover sprig cluster + stemmed cream clover blossom
    cx1 = 0.51 * s
    for ci in range(7):
        ox = cx1 + (ci - 3) * 16.0 + float(rng.uniform(-4.0, 4.0))
        oy = y_bot - float(rng.uniform(54.0, 138.0))
        _draw_capsule(rgb, alpha, height, rough, cx1 + (ci - 3) * 5.0, y_bot, ox, oy,
                      2.4, 1.5, stem_dark, leaf_green, 0.42, 0.36)
        # 3 heart-like clover leaflets
        for li in range(3):
            la = -math.pi * 0.5 + (li - 1) * 2.05 + ci * 0.3
            lx = ox + math.cos(la) * 13.0
            ly = oy + math.sin(la) * 12.0
            _draw_disc(rgb, alpha, height, rough, lx, ly, 12.5, clover_v, clover_col, 0.62, 0.32, serrated=0.0)
    # Stemmed white-cream Pacific NW clover blossom
    _draw_capsule(rgb, alpha, height, rough, cx1 + 2.0, y_bot, cx1 + 7.0, y_bot - 160.0,
                  2.5, 1.7, stem_dark, leaf_green, 0.50, 0.36)
    _draw_disc(rgb, alpha, height, rough, cx1 + 7.0, y_bot - 164.0, 13.0,
               np.array([0.88, 0.91, 0.80], dtype=np.float32), np.array([0.99, 0.99, 0.95], dtype=np.float32),
               0.74, 0.45, serrated=0.14)

    # Card 2 (U 0.69..0.98): Arching damp wild curb-crack grass & sedge blades (strictly inside slot!)
    cx2 = 0.835 * s
    for bi in range(15):
        ang = -math.pi * 0.5 + (bi - 7) * 0.075 + float(rng.uniform(-0.025, 0.025))
        blen = float(rng.uniform(76.0, 170.0))
        xm = cx2 + (bi - 7) * 3.2 + math.cos(ang) * blen * 0.42
        ym = y_bot + math.sin(ang) * blen * 0.55
        xe = max(0.70 * s, min(0.975 * s, xm + math.cos(ang + (0.18 if bi >= 7 else -0.18)) * blen * 0.42))
        ye = ym + math.sin(ang + (0.14 if bi >= 7 else -0.14)) * blen * 0.45
        _draw_capsule(rgb, alpha, height, rough, cx2 + (bi - 7) * 3.0, y_bot, xm, ym,
                      4.6, 3.0, stem_dark, leaf_green, 0.46, 0.34)
        _draw_capsule(rgb, alpha, height, rough, xm, ym, xe, ye,
                      3.0, 1.0, leaf_green, leaf_tip, 0.52, 0.32)

    normal = _height_to_normal(height, strength=3.6, wrap=False)
    rgb, normal, rough = _dilate_alpha_maps(rgb, alpha, normal, rough, iters=24)
    albedo_rgba = np.dstack([rgb, alpha])

    mat = _make_single_pbr_material(
        "Mat_V12_CurbWeeds", albedo_rgba, normal, rough,
        metal_map=None, alpha_cutout=True, two_sided=True, normal_strength=0.90,
    )

    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    py_rng = random.Random(1205)

    # Elongated velvety moss cushion hugging curb/wall crack (6x2 quads = 24 tris)
    nx, ny = 6, 2
    len_x, wid_y = 0.94, 0.34
    grid = []
    for iy in range(ny + 1):
        row = []
        ty = iy / ny
        for ix in range(nx + 1):
            tx = ix / nx
            x = (tx - 0.5) * len_x
            y = (ty - 0.5) * wid_y
            env = math.sin(tx * math.pi) * math.sin(ty * math.pi)
            bump = 0.032 * env * (0.75 + 0.30 * math.sin(tx * 12.0))
            row.append(bm.verts.new((x, y, max(0.0, bump))))
        grid.append(row)

    for iy in range(ny):
        for ix in range(nx):
            v00, v10 = grid[iy][ix], grid[iy][ix + 1]
            v11, v01 = grid[iy + 1][ix + 1], grid[iy + 1][ix]
            f = bm.faces.new((v00, v10, v11, v01))
            u0, u1 = ix / nx, (ix + 1) / nx
            v0, v1 = 0.02 + (iy / ny) * 0.43, 0.02 + ((iy + 1) / ny) * 0.43
            for lp, uv in zip(f.loops, ((u0, v0), (u1, v0), (u1, v1), (u0, v1))):
                lp[uv_layer].uv = uv

    # 16 upright/fanned crossed weed, clover & dandelion tuft cards (2 tris each = 32 tris, or 4 tris bent = 64 tris!)
    # Let's use 18 gently arched 4-tri upright tuft cards = 72 tris + 24 moss tris = 96 tris? Even richer: 22 tufts = 112 tris!
    card_uvs = [
        (0.02, 0.505, 0.33, 0.985),  # Dandelion & blades
        (0.35, 0.505, 0.66, 0.985),  # 3-leaf PNW clover
        (0.68, 0.505, 0.98, 0.985),  # Wild curb crack grass
    ]
    tuft_specs = [
        # (x, y, width, height, yaw, tilt, card_idx)
        (-0.32,  0.02, 0.22, 0.145, 0.25, 0.14, 2),
        (-0.28, -0.02, 0.20, 0.130, 1.85, 0.18, 1),
        (-0.18,  0.03, 0.23, 0.162, 0.60, 0.12, 0),
        (-0.14, -0.02, 0.21, 0.150, 2.25, 0.15, 0),
        (-0.04,  0.01, 0.22, 0.138, 1.10, 0.16, 1),
        ( 0.02, -0.03, 0.24, 0.168, 2.65, 0.12, 2),
        ( 0.10,  0.02, 0.21, 0.152, 0.45, 0.14, 0),
        ( 0.16, -0.02, 0.20, 0.132, 2.05, 0.18, 1),
        ( 0.24,  0.02, 0.22, 0.155, 0.90, 0.15, 2),
        ( 0.32, -0.01, 0.19, 0.122, 2.50, 0.16, 1),
        (-0.22,  0.00, 0.19, 0.125, 1.45, 0.20, 2),
        ( 0.06,  0.03, 0.19, 0.128, 1.75, 0.18, 1),
        ( 0.20,  0.01, 0.20, 0.142, 2.95, 0.14, 0),
        (-0.08, -0.01, 0.21, 0.148, 0.15, 0.16, 2),
    ]
    for (tx, ty, w, h_c, yaw, tilt, cidx) in tuft_specs:
        u0, v0, u1, v1 = card_uvs[cidx]
        um = 0.5 * (u0 + u1)
        vm = 0.5 * (v0 + v1)
        hw = w * 0.5
        ca, sa = math.cos(yaw), math.sin(yaw)
        dx_v = Vector((ca, sa, 0.0))
        out_v = Vector((-sa, ca, 0.0))
        base = Vector((tx, ty, 0.006))
        mid_off = out_v * (h_c * tilt * 0.45) + Vector((0.0, 0.0, h_c * 0.52))
        top_off = out_v * (h_c * tilt * 1.15) + Vector((0.0, 0.0, h_c))

        # 6 verts -> 2 stacked quads (4 tris) gently arching outward!
        vs = [
            bm.verts.new(base - dx_v * hw),
            bm.verts.new(base + dx_v * hw),
            bm.verts.new(base + mid_off - dx_v * (hw * 1.04)),
            bm.verts.new(base + mid_off + dx_v * (hw * 1.04)),
            bm.verts.new(base + top_off - dx_v * (hw * 0.96)),
            bm.verts.new(base + top_off + dx_v * (hw * 0.96)),
        ]
        f0 = bm.faces.new((vs[0], vs[1], vs[3], vs[2]))
        for lp, uv in zip(f0.loops, ((u0, v0), (u1, v0), (u1, vm), (u0, vm))):
            lp[uv_layer].uv = uv
        f1 = bm.faces.new((vs[2], vs[3], vs[5], vs[4]))
        for lp, uv in zip(f1.loops, ((u0, vm), (u1, vm), (u1, v1), (u0, v1))):
            lp[uv_layer].uv = uv

    # Total = 24 + 14 * 4 = 80 tris (ultra-lean, lush 3D moss pillow + 14 arching clover/dandelion/grass tufts!)
    out_path = OUT_DIR / "v12_ground_curb_weeds.glb"
    _finalize_and_export(bm, "V12_Ground_CurbWeeds", mat, out_path, smooth_shading=True)
    return out_path


# =============================================================================
# 7. SELF-VERIFICATION (BOUNDS, TRIS, MATERIAL COUNT & EMBEDDED PNG LUMINANCE!)
# =============================================================================

def verify_glb(path: Path) -> dict:
    data = path.read_bytes()
    magic, ver, total_len = struct.unpack_from("<4sII", data, 0)
    assert magic == b"glTF", f"{path.name}: bad GLB magic"

    json_len, json_type = struct.unpack_from("<I4s", data, 12)
    assert json_type == b"JSON"
    gltf = json.loads(data[20:20 + json_len].decode("utf-8"))

    bin_off = 20 + json_len
    bin_len, bin_type = struct.unpack_from("<I4s", data, bin_off)
    assert bin_type == b"BIN\x00"
    bin_blob = data[bin_off + 8:bin_off + 8 + bin_len]

    tris = 0
    lo = np.full(3, 1e9, dtype=np.float64)
    hi = np.full(3, -1e9, dtype=np.float64)
    for node in gltf.get("nodes", []):
        if "mesh" not in node:
            continue
        off = np.array(node.get("translation", (0.0, 0.0, 0.0)), dtype=np.float64)
        for prim in gltf["meshes"][node["mesh"]]["primitives"]:
            tris += gltf["accessors"][prim["indices"]]["count"] // 3
            acc = gltf["accessors"][prim["attributes"]["POSITION"]]
            lo = np.minimum(lo, off + np.array(acc["min"], dtype=np.float64))
            hi = np.maximum(hi, off + np.array(acc["max"], dtype=np.float64))

    mats = gltf.get("materials", [])
    imgs = gltf.get("images", [])
    img_stats = []
    tmp_dir = Path(tempfile.mkdtemp(prefix="v12_verify_"))
    try:
        for idx, im in enumerate(imgs):
            bv = gltf["bufferViews"][im["bufferView"]]
            bo = bv.get("byteOffset", 0)
            bl = bv["byteLength"]
            raw = bin_blob[bo:bo + bl]
            assert raw[:8] == b"\x89PNG\r\n\x1a\n" or raw[:3] == b"\xff\xd8\xff", (
                f"{path.name}: image {idx} is not valid PNG/JPEG!"
            )
            ext = ".png" if raw[:4] == b"\x89PNG" else ".jpg"
            fp = tmp_dir / f"img_{idx}{ext}"
            fp.write_bytes(raw)
            bimg = bpy.data.images.load(str(fp))
            px = np.array(bimg.pixels[:], dtype=np.float32).reshape(-1, 4)
            rgb_mean = float(px[:, :3].mean())
            rgb_max = float(px[:, :3].max())
            a_max = float(px[:, 3].max())
            w_i, h_i = bimg.size[0], bimg.size[1]
            bpy.data.images.remove(bimg)
            os.remove(fp)
            assert rgb_mean > 0.015 and rgb_max > 0.15, (
                f"{path.name}: embedded image {idx} ({im.get('name','')}) looks BLACK! mean={rgb_mean:.4f}, max={rgb_max:.4f}"
            )
            img_stats.append((im.get("name", f"img_{idx}"), w_i, h_i, len(raw), rgb_mean, rgb_max, a_max))
    finally:
        try:
            os.rmdir(tmp_dir)
        except OSError:
            pass

    if abs(lo[1]) >= 5e-4:
        raise RuntimeError(f"{path.name}: min_y={lo[1]:.6f} (must be 0.000!)")
    if tris > MAX_TRIS:
        raise RuntimeError(f"{path.name}: tris={tris} exceeds limit {MAX_TRIS}!")
    if len(mats) != 1:
        raise RuntimeError(f"{path.name}: materials={len(mats)} (must be exactly 1!)")
    if len(imgs) < 2:
        raise RuntimeError(f"{path.name}: expected >= 2 embedded PBR images, found {len(imgs)}!")

    dims = hi - lo
    return {
        "name": path.name,
        "bytes": path.stat().st_size,
        "tris": tris,
        "dims": (float(dims[0]), float(dims[1]), float(dims[2])),
        "min_y": float(lo[1]),
        "mats": len(mats),
        "images": img_stats,
    }


def main():
    builders = [
        build_petal_drift,
        build_maple_leaves,
        build_storm_grate,
        build_manhole_pbot,
        build_curb_weeds,
    ]
    results = []
    for fn in builders:
        out_p = fn()
        results.append(verify_glb(out_p))

    print("\n  === V12-A5 PNW MICRO-GROUND DETAIL GLBs VERIFIED ===")
    print(f"  {'GLB':32s}{'bytes':>10s}{'tris':>7s}{'mats':>6s}   {'W x H x D (m)':22s}{'min_y':>10s}   textures")
    for r in results:
        dx, dy, dz = r["dims"]
        tex_desc = ", ".join(f"{n}({w}x{h} avg={m:.2f})" for (n, w, h, _, m, _, _) in r["images"])
        print(f"  {r['name']:32s}{r['bytes']:>10,}{r['tris']:>7d}{r['mats']:>6d}   "
              f"{dx:.3f} x {dy:.3f} x {dz:.3f}   {r['min_y']:+.6f}   {tex_desc}")
    print("  [PASS] All 5 V12 PNW micro-ground detail GLBs verified (0 black textures, min_y == 0.000, <= 280 tris)!")


if __name__ == "__main__":
    main()
