#!/usr/bin/env python3
"""
V15-B5 HIGH-DETAIL SKELETON3D PORTLAND CITIZEN RIG (Blender 5.3.1 BMesh + NumPy)
================================================================================
Run:
  /Applications/Blender.app/Contents/MacOS/Blender --background --python scripts/build_v15_skeleton_npcs.py

Outputs:
  godot_sim/assets_v4/v15_skeleton_citizen.glb

Architecture & Guarantees:
  * Reads exact 19-bone hierarchy & rest positions from godot_sim/assets_v4/npc_motion_clips.json:
      Pelvis -> Spine -> Chest -> Neck -> Head
                       -> Shoulder_L -> UpperArm_L -> Forearm_L -> Hand_L
                       -> Shoulder_R -> UpperArm_R -> Forearm_R -> Hand_R
             -> Thigh_L -> Shin_L -> Foot_L
             -> Thigh_R -> Shin_R -> Foot_R
  * Every EditBone is aligned to Godot Basis.IDENTITY (Blender +Z up, +X right, -Y back -> Godot +Y up, +X right, +Z back)
    so Animation.TYPE_ROTATION_3D quaternions from npc_motion_clips.json apply 1:1 with zero retargeting offset!
  * Realistic 1.74 m human anatomy with smooth vertex-skinned multi-bone weight blending (zero stiff sausage limbs!),
    min_y = 0.000, <= 8,500 triangles total across base body + all toggleable Portland accessories.
  * Toggleable bone-skinned mesh nodes for rich Portland variety:
      CitizenBody, Hair_Short, Hair_Long, Beanie, Backpack, Smartphone, Umbrella
  * Clean UVs & 1024 px procedural PBR textures (albedo + normal + ORM) saved to /tmp/v15b5_*, reloaded from disk,
    verified max RGB >= 200, and packed cleanly into the GLB. Temporary PNGs are deleted after export.
  * Post-export verification inspects the exported GLB binary directly:
      - All 19 bone names match npc_motion_clips.json 1:1
      - min_y == 0.000 (+/- 0.002 m), height ~= 1.74 m
      - Triangle count <= 8,500
      - Every embedded PNG image has max RGB >= 200
"""

from __future__ import annotations

import json
import math
import os
import shutil
import struct
import sys
import traceback
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parent.parent
CLIPS_JSON = ROOT / "godot_sim" / "assets_v4" / "npc_motion_clips.json"
OUT_GLB = ROOT / "godot_sim" / "assets_v4" / "v15_skeleton_citizen.glb"
TMP_DIR = Path("/tmp/v15b5_tex")

TAU = math.tau


def g2b(gx: float, gy: float, gz: float) -> Vector:
    """Convert Godot coordinates (+X right, +Y up, -Z forward) to Blender (+X right, +Y forward, +Z up)."""
    return Vector((gx, -gz, gy))


def b2g(v: Vector) -> Tuple[float, float, float]:
    """Convert Blender coordinates back to Godot (+X right, +Y up, -Z forward)."""
    return (float(v.x), float(v.z), float(-v.y))


def clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def smoothstep(e0: float, e1: float, x: float) -> float:
    if abs(e1 - e0) < 1e-9:
        return 0.0 if x < e0 else 1.0
    t = clamp((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


# =============================================================================
# 1. PROCEDURAL 1024 PX PBR TEXTURE SUITE (DISK-SAVED, RELOADED & PACKED)
# =============================================================================

def _normal_from_height(h: np.ndarray, strength: float) -> np.ndarray:
    dx = (np.roll(h, -1, axis=1) - np.roll(h, 1, axis=1)) * strength
    dy = (np.roll(h, -1, axis=0) - np.roll(h, 1, axis=0)) * strength
    n = np.dstack([-dx, dy, np.ones_like(h)])
    n /= np.linalg.norm(n, axis=2, keepdims=True)
    return np.clip(n * 0.5 + 0.5, 0.0, 1.0).astype(np.float32)


def _make_orm(rough: np.ndarray, metal: float | np.ndarray = 0.0, ao: Optional[np.ndarray] = None) -> np.ndarray:
    ao_arr = np.ones_like(rough, dtype=np.float32) if ao is None else ao.astype(np.float32)
    m_arr = np.full_like(rough, float(metal), dtype=np.float32) if isinstance(metal, (int, float)) else metal.astype(np.float32)
    return np.clip(np.dstack([ao_arr, rough.astype(np.float32), m_arr]), 0.0, 1.0).astype(np.float32)


def _save_reload_pack_image(name: str, rgb: np.ndarray, is_data: bool = False) -> bpy.types.Image:
    """CRITICAL RULE: Save PNG to /tmp/v15b5_*, remove raw image, reload from disk, verify max RGB >= 200, pack."""
    TMP_DIR.mkdir(parents=True, exist_ok=True)
    h, w, _ = rgb.shape
    raw_img = bpy.data.images.new(name + "_raw", width=w, height=h, alpha=False)
    if is_data:
        raw_img.colorspace_settings.name = "Non-Color"
    px = np.ones((h, w, 4), dtype=np.float32)
    px[..., :3] = np.flipud(np.clip(rgb, 0.0, 1.0))
    raw_img.pixels.foreach_set(px.ravel())
    raw_img.update()

    png_path = TMP_DIR / f"{name}.png"
    raw_img.filepath_raw = str(png_path)
    raw_img.file_format = "PNG"
    raw_img.save()
    bpy.data.images.remove(raw_img)

    img = bpy.data.images.load(str(png_path), check_existing=False)
    img.name = name
    if is_data:
        img.colorspace_settings.name = "Non-Color"
    buf = np.empty(len(img.pixels), dtype=np.float32)
    img.pixels.foreach_get(buf)
    max_rgb = int(round(float(buf.reshape(-1, img.channels)[:, :3].max()) * 255.0))
    assert max_rgb >= 200, f"Texture {name} failed max RGB >= 200 check (got {max_rgb})"
    img.pack()
    print(f"  [tex] {name}: {w}x{h} max_rgb={max_rgb} packed OK")
    return img


def _tile_noise(n: int, seed: int, blur_iters: int = 3) -> np.ndarray:
    rng = np.random.default_rng(seed)
    a = rng.random((n, n), dtype=np.float32)
    for _ in range(blur_iters):
        a = (a + np.roll(a, 1, 0) + np.roll(a, -1, 0) + np.roll(a, 1, 1) + np.roll(a, -1, 1)) * 0.2
    return a


def generate_textures() -> Dict[str, bpy.types.Image]:
    """Generate crisp 1024x1024 PBR maps (bright neutral tintable albedos + normals + ORM + glowing phone UI)."""
    N = 1024
    y, x = np.mgrid[0:N, 0:N].astype(np.float32)
    u = x / float(N)
    v = y / float(N)

    # 1. Jacket / Rain Shell / Hoodie woven ripstop fabric (1024 px albedo + crisp 512 px normal/ORM)
    rip_u = np.sin(x * (TAU / 8.0))
    rip_v = np.sin(y * (TAU / 8.0))
    grid_h = 0.5 + 0.16 * (rip_u * rip_v) + 0.08 * ((np.abs(x % 32.0 - 16.0) < 1.5).astype(np.float32)
                                                    + (np.abs(y % 32.0 - 16.0) < 1.5).astype(np.float32))
    folds = 0.5 + 0.5 * np.sin(v * TAU * 5.0 + 0.6 * np.sin(u * TAU * 3.0))
    fine = _tile_noise(N, seed=101, blur_iters=3)
    seam_mask = ((np.abs(u - 0.50) < 0.008) | (np.abs(u - 0.25) < 0.004) | (np.abs(u - 0.75) < 0.004)).astype(np.float32)
    stitch = ((np.abs(u - 0.50) > 0.009) & (np.abs(u - 0.50) < 0.013) & ((y % 12.0) < 6.0)).astype(np.float32)
    h_jacket = np.clip(0.55 * grid_h + 0.25 * folds + 0.20 * fine - 0.24 * seam_mask + 0.12 * stitch, 0.0, 1.0)
    j_val = np.clip(0.84 + 0.09 * folds + 0.04 * (fine - 0.5) - 0.14 * seam_mask + 0.05 * stitch, 0.62, 0.98)
    jacket_alb = np.dstack([j_val, j_val * 0.996, j_val * 0.992])
    jacket_nrm = _normal_from_height(h_jacket[::2, ::2], 1.35)
    jacket_orm = _make_orm(np.clip(0.68 - 0.08 * folds[::2, ::2] + 0.10 * fine[::2, ::2], 0.48, 0.88), 0.02, 1.0 - 0.22 * seam_mask[::2, ::2])

    # 2. Denim / Chino twill pants (1024 px albedo + 512 px normal/ORM)
    twill = 0.5 + 0.5 * np.sin((x * 1.15 + y * 0.95) * (TAU / 6.5))
    warp = 0.5 + 0.5 * np.sin(x * (TAU / 14.0))
    knee_crease = np.exp(-((v - 0.50) / 0.09) ** 2) * (0.5 + 0.5 * np.sin(v * TAU * 18.0 + np.sin(u * TAU * 4.0)))
    p_noise = _tile_noise(N, seed=202, blur_iters=3)
    outseam = ((np.abs(u - 0.25) < 0.006) | (np.abs(u - 0.75) < 0.006)).astype(np.float32)
    h_pants = np.clip(0.45 * twill + 0.25 * warp + 0.20 * p_noise + 0.18 * knee_crease - 0.22 * outseam, 0.0, 1.0)
    p_val = np.clip(0.82 + 0.09 * twill + 0.05 * knee_crease + 0.03 * (p_noise - 0.5) - 0.13 * outseam, 0.60, 0.97)
    pants_alb = np.dstack([p_val * 0.99, p_val * 0.995, p_val])
    pants_nrm = _normal_from_height(h_pants[::2, ::2], 1.55)
    pants_orm = _make_orm(np.clip(0.84 - 0.06 * knee_crease[::2, ::2] + 0.06 * p_noise[::2, ::2], 0.68, 0.95), 0.0, 1.0 - 0.20 * outseam[::2, ::2])

    # 3. Skin + Painted Face Detail Atlas (UV u=0.5 is front center of face, v=0..1 from chin to crown!)
    # Base skin is bright neutral-warm (0.88..0.97) so multiplying by SKIN_TONES works naturally for all complexions!
    s_noise = _tile_noise(N, seed=303, blur_iters=3)
    skin_r = np.full((N, N), 0.935, dtype=np.float32) + 0.025 * (s_noise - 0.5)
    skin_g = np.full((N, N), 0.910, dtype=np.float32) + 0.022 * (s_noise - 0.5)
    skin_b = np.full((N, N), 0.895, dtype=np.float32) + 0.020 * (s_noise - 0.5)

    # Subtle warm blush on cheeks (u around 0.42 & 0.58, v around 0.46)
    for cx in (0.415, 0.585):
        blush = np.exp(-(((u - cx) / 0.045) ** 2 + ((v - 0.46) / 0.055) ** 2))
        skin_r = np.clip(skin_r + 0.045 * blush, 0.0, 1.0)
        skin_g = np.clip(skin_g - 0.035 * blush, 0.0, 1.0)
        skin_b = np.clip(skin_b - 0.040 * blush, 0.0, 1.0)

    # Soft eye-socket shading & upper-lid crease (u around 0.44 & 0.56, v around 0.55)
    for cx in (0.442, 0.558):
        socket = np.exp(-(((u - cx) / 0.032) ** 2 + ((v - 0.545) / 0.026) ** 2))
        skin_r -= 0.09 * socket
        skin_g -= 0.10 * socket
        skin_b -= 0.10 * socket
        # Subtle painted eyebrow arch above socket (v around 0.605)
        brow_v = 0.608 + 0.008 * np.cos((u - cx) * (math.pi / 0.038))
        brow = np.exp(-(((u - cx) / 0.034) ** 2 + ((v - brow_v) / 0.009) ** 2))
        skin_r *= (1.0 - 0.46 * brow)
        skin_g *= (1.0 - 0.50 * brow)
        skin_b *= (1.0 - 0.52 * brow)

    # Nose bridge highlight & under-nose soft shadow
    nose_hi = np.exp(-(((u - 0.50) / 0.011) ** 2 + ((v - 0.515) / 0.048) ** 2))
    skin_r = np.clip(skin_r + 0.05 * nose_hi, 0.0, 1.0)
    skin_g = np.clip(skin_g + 0.045 * nose_hi, 0.0, 1.0)
    skin_b = np.clip(skin_b + 0.04 * nose_hi, 0.0, 1.0)
    nose_sh = np.exp(-(((u - 0.50) / 0.024) ** 2 + ((v - 0.442) / 0.012) ** 2))
    skin_r -= 0.13 * nose_sh
    skin_g -= 0.15 * nose_sh
    skin_b -= 0.15 * nose_sh

    # Natural lips (soft rose-tinted mouth at u=0.50, v=0.355)
    mouth_arch = 0.358 - 0.004 * ((u - 0.50) / 0.042) ** 2
    lips = np.exp(-(((u - 0.50) / 0.040) ** 2 + ((v - mouth_arch) / 0.013) ** 2))
    lip_line = np.exp(-(((u - 0.50) / 0.036) ** 2 + ((v - mouth_arch) / 0.0032) ** 2))
    skin_r = np.clip(skin_r * (1.0 - 0.14 * lips) + 0.10 * lips - 0.28 * lip_line, 0.0, 1.0)
    skin_g = np.clip(skin_g * (1.0 - 0.30 * lips) - 0.32 * lip_line, 0.0, 1.0)
    skin_b = np.clip(skin_b * (1.0 - 0.32 * lips) - 0.32 * lip_line, 0.0, 1.0)

    skin_alb = np.clip(np.dstack([skin_r, skin_g, skin_b]), 0.0, 1.0)
    skin_nrm = _normal_from_height((s_noise * 0.5 + nose_hi * 0.4 - lip_line * 0.35)[::2, ::2], 0.85)

    # 4. Hair / Knit Beanie / Accessories strand & rib texture (1024 px albedo + 512 px normal)
    strands = 0.5 + 0.32 * np.sin(u * TAU * 72.0 + 0.7 * np.sin(v * TAU * 4.0)) \
        + 0.18 * np.sin(u * TAU * 144.0 + 1.3 * np.cos(v * TAU * 7.0))
    h_noise = _tile_noise(N, seed=404, blur_iters=2)
    hair_h = np.clip(0.72 * strands + 0.28 * h_noise, 0.0, 1.0)
    hair_val = np.clip(0.78 + 0.18 * hair_h, 0.60, 0.98)
    hair_alb = np.dstack([hair_val, hair_val * 0.99, hair_val * 0.97])
    hair_nrm = _normal_from_height(hair_h[::2, ::2], 2.0)

    # 5. Crisp Eyeball texture (256x256 white sclera + deep hazel-blue iris + dark pupil + specular catchlight)
    E = 256
    ey, ex = np.mgrid[0:E, 0:E].astype(np.float32)
    eu, ev = ex / float(E), ey / float(E)
    eye_r = np.full((E, E), 0.96, dtype=np.float32)
    eye_g = np.full((E, E), 0.95, dtype=np.float32)
    eye_b = np.full((E, E), 0.94, dtype=np.float32)
    ed = np.sqrt(((eu - 0.50) * 2.2) ** 2 + ((ev - 0.50) * 2.2) ** 2)
    iris_m = (ed < 0.36).astype(np.float32)
    pupil_m = (ed < 0.18).astype(np.float32)
    ring_m = ((ed >= 0.30) & (ed < 0.37)).astype(np.float32)
    catch_m = (np.sqrt(((eu - 0.54) * 4.0) ** 2 + ((ev - 0.55) * 4.0) ** 2) < 0.16).astype(np.float32)
    eye_r = eye_r * (1.0 - iris_m) + 0.24 * iris_m
    eye_g = eye_g * (1.0 - iris_m) + 0.32 * iris_m
    eye_b = eye_b * (1.0 - iris_m) + 0.38 * iris_m
    eye_r = eye_r * (1.0 - 0.55 * ring_m) * (1.0 - 0.85 * pupil_m)
    eye_g = eye_g * (1.0 - 0.55 * ring_m) * (1.0 - 0.85 * pupil_m)
    eye_b = eye_b * (1.0 - 0.55 * ring_m) * (1.0 - 0.85 * pupil_m)
    eye_r = np.clip(eye_r + 0.88 * catch_m, 0.0, 1.0)
    eye_g = np.clip(eye_g + 0.88 * catch_m, 0.0, 1.0)
    eye_b = np.clip(eye_b + 0.88 * catch_m, 0.0, 1.0)
    eye_alb = np.dstack([eye_r, eye_g, eye_b])

    # 6. Glowing Smartphone Screen UI (256x256 crisp dark bezel + camera/chat UI + red REC indicator)
    M = 256
    py, px_g = np.mgrid[0:M, 0:M].astype(np.float32)
    pu = px_g / float(M)
    pv = py / float(M)
    ph = np.full((M, M, 3), 0.06, dtype=np.float32)
    screen = (pu > 0.07) & (pu < 0.93) & (pv > 0.05) & (pv < 0.95)
    # Cool blue-slate chat / camera viewfinder gradient
    ph[screen, 0] = 0.56 + 0.34 * pv[screen]
    ph[screen, 1] = 0.72 + 0.22 * pv[screen]
    ph[screen, 2] = 0.96 - 0.08 * pv[screen]
    # Bright message cards / viewfinder framing lines
    card1 = (pu > 0.14) & (pu < 0.78) & (pv > 0.22) & (pv < 0.34)
    card2 = (pu > 0.24) & (pu < 0.86) & (pv > 0.40) & (pv < 0.54)
    ph[card1] = [0.96, 0.98, 1.0]
    ph[card2] = [0.82, 0.95, 1.0]
    # Bright red REC indicator dot in upper-left & white shutter circle at bottom
    rec = np.sqrt((pu - 0.20) ** 2 + (pv - 0.86) ** 2) < 0.045
    shutter = np.sqrt((pu - 0.50) ** 2 + (pv - 0.13) ** 2) < 0.065
    ph[rec] = [1.0, 0.16, 0.12]
    ph[shutter] = [1.0, 0.99, 0.98]

    return {
        "jacket_alb": _save_reload_pack_image("v15_citizen_jacket_albedo", jacket_alb, False),
        "jacket_nrm": _save_reload_pack_image("v15_citizen_jacket_normal", jacket_nrm, True),
        "jacket_orm": _save_reload_pack_image("v15_citizen_jacket_orm", jacket_orm, True),
        "pants_alb": _save_reload_pack_image("v15_citizen_pants_albedo", pants_alb, False),
        "pants_nrm": _save_reload_pack_image("v15_citizen_pants_normal", pants_nrm, True),
        "pants_orm": _save_reload_pack_image("v15_citizen_pants_orm", pants_orm, True),
        "skin_alb": _save_reload_pack_image("v15_citizen_skin_albedo", skin_alb, False),
        "skin_nrm": _save_reload_pack_image("v15_citizen_skin_normal", skin_nrm, True),
        "hair_alb": _save_reload_pack_image("v15_citizen_hair_albedo", hair_alb, False),
        "hair_nrm": _save_reload_pack_image("v15_citizen_hair_normal", hair_nrm, True),
        "eye_alb": _save_reload_pack_image("v15_citizen_eye_albedo", eye_alb, False),
        "phone_alb": _save_reload_pack_image("v15_citizen_phone_albedo", ph, False),
    }


def build_materials(tex: Dict[str, bpy.types.Image]) -> Dict[str, bpy.types.Material]:
    """Create named PBR materials matching living_npcs.gd tint slots."""
    mats: Dict[str, bpy.types.Material] = {}

    def make_pbr(
        name: str,
        base_col: Tuple[float, float, float],
        rough: float,
        metal: float = 0.0,
        alb_img: Optional[bpy.types.Image] = None,
        nrm_img: Optional[bpy.types.Image] = None,
        orm_img: Optional[bpy.types.Image] = None,
        nrm_strength: float = 0.8,
        emissive_img: Optional[bpy.types.Image] = None,
        emissive_strength: float = 0.0,
        double_sided: bool = False,
    ) -> bpy.types.Material:
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        m.use_backface_culling = not double_sided
        nt = m.node_tree
        nt.nodes.clear()

        out = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

        bsdf.inputs["Base Color"].default_value = (*base_col, 1.0)
        bsdf.inputs["Roughness"].default_value = rough
        bsdf.inputs["Metallic"].default_value = metal

        if alb_img is not None:
            t_alb = nt.nodes.new("ShaderNodeTexImage")
            t_alb.image = alb_img
            # Leave Base Color factor cleanly multiplied or direct white texture so Godot albedo_color tints cleanly
            if base_col == (1.0, 1.0, 1.0):
                nt.links.new(t_alb.outputs["Color"], bsdf.inputs["Base Color"])
            else:
                mix = nt.nodes.new("ShaderNodeMix")
                mix.data_type = "RGBA"
                mix.blend_type = "MULTIPLY"
                mix.inputs["Factor"].default_value = 1.0
                mix.inputs["B"].default_value = (*base_col, 1.0)
                nt.links.new(t_alb.outputs["Color"], mix.inputs["A"])
                nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])

        if nrm_img is not None:
            t_nrm = nt.nodes.new("ShaderNodeTexImage")
            t_nrm.image = nrm_img
            n_map = nt.nodes.new("ShaderNodeNormalMap")
            n_map.inputs["Strength"].default_value = nrm_strength
            nt.links.new(t_nrm.outputs["Color"], n_map.inputs["Color"])
            nt.links.new(n_map.outputs["Normal"], bsdf.inputs["Normal"])

        if orm_img is not None:
            t_orm = nt.nodes.new("ShaderNodeTexImage")
            t_orm.image = orm_img
            sep = nt.nodes.new("ShaderNodeSeparateColor")
            nt.links.new(t_orm.outputs["Color"], sep.inputs["Color"])
            nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
            nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])

        if emissive_img is not None and emissive_strength > 0.0:
            t_em = nt.nodes.new("ShaderNodeTexImage")
            t_em.image = emissive_img
            nt.links.new(t_em.outputs["Color"], bsdf.inputs["Emission Color"])
            bsdf.inputs["Emission Strength"].default_value = emissive_strength

        mats[name] = m
        return m

    # Tintable slots use white base color (1, 1, 1) with bright neutral textures so Godot albedo_color tints richly!
    make_pbr("Jacket", (1.0, 1.0, 1.0), 0.72, 0.02, tex["jacket_alb"], tex["jacket_nrm"], tex["jacket_orm"], 0.65)
    make_pbr("Pants", (1.0, 1.0, 1.0), 0.86, 0.0, tex["pants_alb"], tex["pants_nrm"], tex["pants_orm"], 0.75)
    make_pbr("Skin", (1.0, 1.0, 1.0), 0.54, 0.0, tex["skin_alb"], tex["skin_nrm"], None, 0.35)
    make_pbr("Hair", (1.0, 1.0, 1.0), 0.64, 0.0, tex["hair_alb"], tex["hair_nrm"], None, 0.85)
    make_pbr("Beanie", (1.0, 1.0, 1.0), 0.90, 0.0, tex["hair_alb"], tex["hair_nrm"], None, 1.0)
    make_pbr("Shoes", (1.0, 1.0, 1.0), 0.62, 0.04, tex["jacket_alb"], tex["jacket_nrm"], None, 0.55)
    make_pbr("Backpack", (1.0, 1.0, 1.0), 0.76, 0.02, tex["jacket_alb"], tex["jacket_nrm"], tex["jacket_orm"], 0.80)
    make_pbr("Umbrella", (1.0, 1.0, 1.0), 0.44, 0.04, tex["jacket_alb"], tex["jacket_nrm"], None, 0.35, double_sided=True)
    # Fixed detail materials
    make_pbr("Trim", (0.14, 0.145, 0.16), 0.68, 0.18, tex["jacket_alb"], None, None)
    make_pbr("Sole", (0.86, 0.85, 0.82), 0.78, 0.0, None, None, None)
    make_pbr("Eye", (1.0, 1.0, 1.0), 0.12, 0.0, tex["eye_alb"], None, None)
    make_pbr("PhoneBody", (0.09, 0.10, 0.12), 0.28, 0.65, None, None, None)
    make_pbr("PhoneScreen", (1.0, 1.0, 1.0), 0.14, 0.0, tex["phone_alb"], None, None, 0.0, tex["phone_alb"], 2.4)
    return mats


# =============================================================================
# 2. SKELETON BUILDER (1:1 MATCH WITH npc_motion_clips.json!)
# =============================================================================

def load_skeleton_spec() -> Tuple[List[str], List[Dict], Dict[str, Tuple[float, float, float]]]:
    data = json.loads(CLIPS_JSON.read_text(encoding="utf-8"))
    skel = data["skeleton"]
    bone_order: List[str] = list(skel["bone_order"])
    bones_list: List[Dict] = list(skel["bones"])

    world_pos: Dict[str, Tuple[float, float, float]] = {}
    for b in bones_list:
        name = b["name"]
        parent = b["parent"]
        rx, ry, rz = [float(v) for v in b["rest_pos"]]
        if parent is None:
            world_pos[name] = (rx, ry, rz)
        else:
            px, py, pz = world_pos[parent]
            world_pos[name] = (px + rx, py + ry, pz + rz)
    return bone_order, bones_list, world_pos


def build_armature(bones_list: List[Dict], world_pos: Dict[str, Tuple[float, float, float]]) -> bpy.types.Object:
    """
    Create Armature with exact 19 bones matching npc_motion_clips.json.
    Every bone points along Blender +Z with roll aligned to -Y so its exported glTF/Godot
    Skeleton3D rest rotation is EXACT Basis.IDENTITY!
    """
    arm_data = bpy.data.armatures.new("CitizenArmature")
    arm_obj = bpy.data.objects.new("Armature", arm_data)
    bpy.context.scene.collection.objects.link(arm_obj)

    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode="EDIT")
    ebones = arm_data.edit_bones

    created: Dict[str, bpy.types.EditBone] = {}
    for b in bones_list:
        name = b["name"]
        parent = b["parent"]
        gx, gy, gz = world_pos[name]
        eb = ebones.new(name)
        eb.head = g2b(gx, gy, gz)
        eb.tail = eb.head + Vector((0.0, 0.0, 0.095))
        eb.align_roll(Vector((0.0, -1.0, 0.0)))
        eb.use_connect = False
        if parent is not None:
            eb.parent = created[parent]
        created[name] = eb

    # Verify every single bone has exact +X=(1,0,0), +Y=(0,0,1), +Z=(0,-1,0) in Blender
    for name, eb in created.items():
        m3 = eb.matrix.to_3x3()
        assert (m3.col[0] - Vector((1, 0, 0))).length < 1e-4, f"{name} X-axis mismatch: {m3.col[0]}"
        assert (m3.col[1] - Vector((0, 0, 1))).length < 1e-4, f"{name} Y-axis mismatch: {m3.col[1]}"
        assert (m3.col[2] - Vector((0, -1, 0))).length < 1e-4, f"{name} Z-axis mismatch: {m3.col[2]}"

    bpy.ops.object.mode_set(mode="OBJECT")
    return arm_obj


# =============================================================================
# 3. ANATOMICAL BMESH SCULPTING + CLEAN UVS + SMOOTH SKIN WEIGHTING
# =============================================================================

class SkinnedPartBuilder:
    """
    Sculpts clean triangulated BMesh surfaces directly in Godot coordinates (+X right, +Y up, -Z forward),
    tracking per-vertex anatomical part tags & clean planar/cylindrical UVs for smooth 4-bone skinning.
    """

    def __init__(self, name: str, mat_map: Dict[str, bpy.types.Material]):
        self.name = name
        self.mat_map = mat_map
        self.bm = bmesh.new()
        self.uv_layer = self.bm.loops.layers.uv.new("UVMap")
        self.slots: List[str] = []
        self.vert_tags: List[Tuple[str, Tuple[float, float, float]]] = []  # indexed parallel to bm.verts

    def _slot(self, mat_name: str) -> int:
        if mat_name not in self.slots:
            self.slots.append(mat_name)
        return self.slots.index(mat_name)

    def _new_vert(self, gx: float, gy: float, gz: float, tag: str) -> bmesh.types.BMVert:
        v = self.bm.verts.new(g2b(gx, gy, gz))
        self.vert_tags.append((tag, (gx, gy, gz)))
        return v

    def add_loft(
        self,
        mat_name: str,
        tag: str,
        rings_spec: Sequence[Tuple[float, float, float, float, float, float, float]],
        n_seg: int = 16,
        cap_bottom: bool = False,
        cap_top: bool = False,
        uv_mode: str = "cyl",
        uv_v_range: Tuple[float, float] = (0.0, 1.0),
        front_bulge: float = 0.0,
        back_bulge: float = 0.0,
        axis: str = "y",
    ) -> None:
        """
        Loft a smooth anatomical surface through rings:
          each ring = (cx, cy, cz, rx, rz, front_shift_z, super_exp)
        where front is -Z (theta = -pi/2) and back is +Z (theta = +pi/2), right is +X (theta = 0).
        If axis == 'z', loft extends along Z with cross-section in (X, Y) using (rx, ry).
        """
        mi = self._slot(mat_name)
        v_rings: List[List[bmesh.types.BMVert]] = []
        u_vals: List[float] = []
        for k in range(n_seg):
            u_vals.append(float(k) / float(n_seg))

        num_r = len(rings_spec)
        v_lo, v_hi = uv_v_range

        for ri, spec in enumerate(rings_spec):
            cx, cy, cz, ra, rb, shift_f, p_exp = spec
            ring_verts: List[bmesh.types.BMVert] = []
            for k in range(n_seg):
                # Start at back (+Z) so UV seam is cleanly along the back and u=0.5 is dead-center front (-Z)!
                ang = TAU * (float(k) / float(n_seg))
                # sin(ang): 0 at back (k=0), +1 at right, 0 at front (k=n/2), -1 at left
                # cos(ang): +1 at back (k=0), 0 at sides, -1 at front (k=n/2)
                sx = math.sin(ang)
                cz_c = math.cos(ang)
                if abs(p_exp - 2.0) > 1e-3:
                    sx_p = math.copysign(abs(sx) ** (2.0 / p_exp), sx)
                    cz_p = math.copysign(abs(cz_c) ** (2.0 / p_exp), cz_c)
                else:
                    sx_p, cz_p = sx, cz_c

                if axis == "y":
                    gx = cx + ra * sx_p
                    dz = rb * cz_p
                    if cz_p < 0.0 and front_bulge != 0.0:
                        dz += front_bulge * cz_p * (1.0 - sx * sx)
                    elif cz_p > 0.0 and back_bulge != 0.0:
                        dz += back_bulge * cz_p * (1.0 - sx * sx)
                    gz = cz + shift_f + dz
                    gy = cy
                else:
                    # Horizontal loft along -Z (used for shoes/snouts/hood)
                    gx = cx + ra * sx_p
                    gy = cy + rb * cz_p
                    gz = cz + shift_f
                ring_verts.append(self._new_vert(gx, gy, gz, tag))
            v_rings.append(ring_verts)

        faces: List[bmesh.types.BMFace] = []
        for ri in range(num_r - 1):
            r0 = v_rings[ri]
            r1 = v_rings[ri + 1]
            v0 = v_lo + (v_hi - v_lo) * (float(ri) / float(max(1, num_r - 1)))
            v1 = v_lo + (v_hi - v_lo) * (float(ri + 1) / float(max(1, num_r - 1)))
            for k in range(n_seg):
                kn = (k + 1) % n_seg
                u0 = u_vals[k]
                u1 = 1.0 if kn == 0 else u_vals[kn]
                try:
                    f = self.bm.faces.new((r0[k], r0[kn], r1[kn], r1[k]))
                    f.material_index = mi
                    f.smooth = True
                    uvs = [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]
                    for loop, uv in zip(f.loops, uvs):
                        loop[self.uv_layer].uv = uv
                    faces.append(f)
                except ValueError:
                    pass

        if cap_bottom and num_r >= 1:
            cx, cy, cz, _, _, shift_f, _ = rings_spec[0]
            vc = self._new_vert(cx, cy, cz + shift_f, tag)
            r0 = v_rings[0]
            for k in range(n_seg):
                kn = (k + 1) % n_seg
                try:
                    f = self.bm.faces.new((vc, r0[kn], r0[k]))
                    f.material_index = mi
                    f.smooth = True
                    for loop in f.loops:
                        loop[self.uv_layer].uv = (0.5, v_lo)
                    faces.append(f)
                except ValueError:
                    pass

        if cap_top and num_r >= 1:
            cx, cy, cz, _, _, shift_f, _ = rings_spec[-1]
            vc = self._new_vert(cx, cy, cz + shift_f, tag)
            r_last = v_rings[-1]
            for k in range(n_seg):
                kn = (k + 1) % n_seg
                try:
                    f = self.bm.faces.new((vc, r_last[k], r_last[kn]))
                    f.material_index = mi
                    f.smooth = True
                    for loop in f.loops:
                        loop[self.uv_layer].uv = (0.5, v_hi)
                    faces.append(f)
                except ValueError:
                    pass

        bmesh.ops.recalc_face_normals(self.bm, faces=faces)

    def add_ellipsoid(
        self,
        mat_name: str,
        tag: str,
        center: Tuple[float, float, float],
        radii: Tuple[float, float, float],
        u_seg: int = 12,
        v_seg: int = 8,
        uv_front_eye: bool = False,
    ) -> None:
        mi = self._slot(mat_name)
        cx, cy, cz = center
        rx, ry, rz = radii
        rings: List[List[bmesh.types.BMVert]] = []
        v_bot = self._new_vert(cx, cy - ry, cz, tag)
        v_top = self._new_vert(cx, cy + ry, cz, tag)

        for iv in range(1, v_seg):
            phi = -math.pi * 0.5 + math.pi * (float(iv) / float(v_seg))
            cp, sp = math.cos(phi), math.sin(phi)
            ring: List[bmesh.types.BMVert] = []
            for iu in range(u_seg):
                ang = TAU * (float(iu) / float(u_seg))
                gx = cx + rx * cp * math.sin(ang)
                gy = cy + ry * sp
                gz = cz + rz * cp * math.cos(ang)
                ring.append(self._new_vert(gx, gy, gz, tag))
            rings.append(ring)

        faces: List[bmesh.types.BMFace] = []

        def set_uv(f: bmesh.types.BMFace) -> None:
            for loop in f.loops:
                gx, gy, gz = b2g(loop.vert.co)
                if uv_front_eye:
                    # Front (-Z) maps directly to UV (0.5, 0.5) so iris/pupil faces straight forward!
                    dx = (gx - cx) / max(rx, 1e-5)
                    dy = (gy - cy) / max(ry, 1e-5)
                    dz = (gz - cz) / max(rz, 1e-5)
                    if dz < 0.0:
                        loop[self.uv_layer].uv = (0.5 + dx * 0.24, 0.5 + dy * 0.24)
                    else:
                        loop[self.uv_layer].uv = (0.05, 0.05)
                else:
                    ang = math.atan2(gx - cx, gz - cz)
                    u_c = (ang / TAU) % 1.0
                    v_c = clamp(0.5 + (gy - cy) / max(2.0 * ry, 1e-5), 0.0, 1.0)
                    loop[self.uv_layer].uv = (u_c, v_c)

        for iu in range(u_seg):
            iun = (iu + 1) % u_seg
            f0 = self.bm.faces.new((v_bot, rings[0][iun], rings[0][iu]))
            f0.material_index = mi
            f0.smooth = True
            set_uv(f0)
            faces.append(f0)
            f1 = self.bm.faces.new((v_top, rings[-1][iu], rings[-1][iun]))
            f1.material_index = mi
            f1.smooth = True
            set_uv(f1)
            faces.append(f1)

        for iv in range(len(rings) - 1):
            r0, r1 = rings[iv], rings[iv + 1]
            for iu in range(u_seg):
                iun = (iu + 1) % u_seg
                f = self.bm.faces.new((r0[iu], r0[iun], r1[iun], r1[iu]))
                f.material_index = mi
                f.smooth = True
                set_uv(f)
                faces.append(f)

        bmesh.ops.recalc_face_normals(self.bm, faces=faces)

    def add_box(
        self,
        mat_name: str,
        tag: str,
        center: Tuple[float, float, float],
        size: Tuple[float, float, float],
        rot_euler_godot: Tuple[float, float, float] = (0.0, 0.0, 0.0),
        front_mat: Optional[str] = None,
    ) -> None:
        mi = self._slot(mat_name)
        mi_front = self._slot(front_mat) if front_mat else mi
        hx, hy, hz = size[0] * 0.5, size[1] * 0.5, size[2] * 0.5
        rx, ry, rz = rot_euler_godot
        rot_m = Matrix.Rotation(ry, 3, "Y") @ Matrix.Rotation(rx, 3, "X") @ Matrix.Rotation(rz, 3, "Z")
        c = Vector(center)
        corners_local = [
            Vector((-hx, -hy, -hz)), Vector((+hx, -hy, -hz)), Vector((+hx, +hy, -hz)), Vector((-hx, +hy, -hz)),
            Vector((-hx, -hy, +hz)), Vector((+hx, -hy, +hz)), Vector((+hx, +hy, +hz)), Vector((-hx, +hy, +hz)),
        ]
        vs = []
        for cl in corners_local:
            p = c + (rot_m @ cl)
            vs.append(self._new_vert(p.x, p.y, p.z, tag))

        # Face index 0 is -Z (front screen face!)
        quad_defs = [
            ((0, 1, 2, 3), mi_front, [(0, 0), (1, 0), (1, 1), (0, 1)]),
            ((5, 4, 7, 6), mi, [(0, 0), (1, 0), (1, 1), (0, 1)]),
            ((4, 0, 3, 7), mi, [(0, 0), (1, 0), (1, 1), (0, 1)]),
            ((1, 5, 6, 2), mi, [(0, 0), (1, 0), (1, 1), (0, 1)]),
            ((3, 2, 6, 7), mi, [(0, 0), (1, 0), (1, 1), (0, 1)]),
            ((4, 5, 1, 0), mi, [(0, 0), (1, 0), (1, 1), (0, 1)]),
        ]
        faces = []
        for idxs, f_mi, uvs in quad_defs:
            f = self.bm.faces.new(tuple(vs[i] for i in idxs))
            f.material_index = f_mi
            f.smooth = False
            for loop, uv in zip(f.loops, uvs):
                loop[self.uv_layer].uv = uv
            faces.append(f)
        bmesh.ops.recalc_face_normals(self.bm, faces=faces)

    def add_umbrella_canopy(
        self,
        mat_name: str,
        tag: str,
        apex: Tuple[float, float, float],
        radius: float = 0.49,
        drop: float = 0.19,
        ribs: int = 8,
        rings: int = 4,
    ) -> None:
        mi = self._slot(mat_name)
        ax, ay, az = apex
        v_top = self._new_vert(ax, ay, az, tag)
        ring_verts: List[List[bmesh.types.BMVert]] = []
        for r_i in range(1, rings + 1):
            t = float(r_i) / float(rings)
            rad = radius * math.sin(t * math.pi * 0.5)
            dy = -drop * (t ** 1.75)
            rv: List[bmesh.types.BMVert] = []
            for k in range(ribs):
                ang = TAU * float(k) / float(ribs)
                # Subtle scalloped edge at outer rim
                scallop = -0.012 if (r_i == rings and k % 2 == 1) else 0.0
                rv.append(self._new_vert(ax + rad * math.sin(ang), ay + dy + scallop, az + rad * math.cos(ang), tag))
            ring_verts.append(rv)

        faces: List[bmesh.types.BMFace] = []
        for k in range(ribs):
            kn = (k + 1) % ribs
            f = self.bm.faces.new((v_top, ring_verts[0][k], ring_verts[0][kn]))
            f.material_index = mi
            f.smooth = True
            for loop, uv in zip(f.loops, [(0.5, 1.0), (float(k) / ribs, 0.75), (float(k + 1) / ribs, 0.75)]):
                loop[self.uv_layer].uv = uv
            faces.append(f)

        for r_i in range(len(ring_verts) - 1):
            r0, r1 = ring_verts[r_i], ring_verts[r_i + 1]
            v0 = 1.0 - float(r_i + 1) / float(rings)
            v1 = 1.0 - float(r_i + 2) / float(rings)
            for k in range(ribs):
                kn = (k + 1) % ribs
                f = self.bm.faces.new((r0[k], r1[k], r1[kn], r0[kn]))
                f.material_index = mi
                f.smooth = True
                for loop, uv in zip(f.loops, [(float(k) / ribs, v0), (float(k) / ribs, v1),
                                              (float(k + 1) / ribs, v1), (float(k + 1) / ribs, v0)]):
                    loop[self.uv_layer].uv = uv
                faces.append(f)
        bmesh.ops.recalc_face_normals(self.bm, faces=faces)

    def finalize_skinned_object(
        self,
        arm_obj: bpy.types.Object,
        bone_order: List[str],
        weight_fn,
    ) -> Tuple[bpy.types.Object, int]:
        """Triangulate, create Mesh + Object, bind to Armature with normalized <= 4-bone weights."""
        # Preserve vert tag lookup before triangulation (triangulation only adds edges/faces, not verts)
        self.bm.verts.ensure_lookup_table()
        orig_vert_count = len(self.bm.verts)
        assert orig_vert_count == len(self.vert_tags), "Vert tag mismatch!"

        bmesh.ops.triangulate(self.bm, faces=self.bm.faces)
        tri_count = len(self.bm.faces)

        me = bpy.data.meshes.new(self.name + "_Mesh")
        self.bm.to_mesh(me)
        self.bm.free()

        for slot_name in self.slots:
            me.materials.append(self.mat_map[slot_name])

        obj = bpy.data.objects.new(self.name, me)
        bpy.context.scene.collection.objects.link(obj)
        obj.parent = arm_obj

        mod = obj.modifiers.new("Armature", "ARMATURE")
        mod.object = arm_obj
        mod.use_vertex_groups = True

        vgroups = {b: obj.vertex_groups.new(name=b) for b in bone_order}

        for vi in range(len(me.vertices)):
            tag, (gx, gy, gz) = self.vert_tags[vi]
            raw_w: Dict[str, float] = weight_fn(tag, gx, gy, gz)
            # Keep top 4 weights & normalize strictly to 1.0
            items = sorted(((k, float(v)) for k, v in raw_w.items() if v > 1e-4), key=lambda kv: -kv[1])[:4]
            total = sum(v for _, v in items)
            if total <= 1e-6:
                items = [("Pelvis", 1.0)]
                total = 1.0
            for bname, w in items:
                vgroups[bname].add([vi], w / total, "REPLACE")

        return obj, tri_count


# =============================================================================
# 4. SMOOTH BIOMECHANICAL SKINNING WEIGHTS (ZERO SAUSAGE JOINTS!)
# =============================================================================

def compute_citizen_weights(tag: str, gx: float, gy: float, gz: float) -> Dict[str, float]:
    """Smooth Hermite weight blending across all 19 bones in Godot rest-pose coordinates."""
    if tag == "head":
        t_neck = 1.0 - smoothstep(1.505, 1.555, gy)
        return {"Head": 1.0 - t_neck, "Neck": t_neck}

    if tag == "neck":
        t_chest = 1.0 - smoothstep(1.405, 1.460, gy)
        t_head = smoothstep(1.495, 1.545, gy)
        t_neck = max(0.0, 1.0 - t_chest - t_head)
        return {"Chest": t_chest, "Neck": t_neck, "Head": t_head}

    if tag == "hair_short" or tag == "beanie":
        return {"Head": 1.0}

    if tag == "hair_long":
        t_chest = (1.0 - smoothstep(1.37, 1.48, gy)) * 0.28
        return {"Head": 1.0 - t_chest, "Chest": t_chest}

    if tag == "backpack":
        t_spine = (1.0 - smoothstep(1.06, 1.24, gy)) * 0.30
        return {"Chest": 1.0 - t_spine, "Spine": t_spine}

    if tag == "smartphone":
        return {"Hand_R": 1.0}

    if tag == "umbrella":
        return {"Hand_L": 1.0}

    if tag == "torso":
        # Spine chain: Pelvis (0.94) -> Spine (1.05) -> Chest (1.215) -> Neck (1.44)
        w_pelvis = 1.0 - smoothstep(0.94, 1.07, gy)
        w_chest = smoothstep(1.08, 1.23, gy)
        w_spine = max(0.0, 1.0 - w_pelvis - w_chest)
        w_neck = smoothstep(1.42, 1.48, gy) * 0.55
        w_chest = max(0.0, w_chest - w_neck)

        # Smooth shoulder influence on outer upper torso (|x| > 0.135, y > 1.28)
        abs_x = abs(gx)
        sh_f = smoothstep(0.125, 0.195, abs_x) * smoothstep(1.25, 1.37, gy)
        w: Dict[str, float] = {"Pelvis": w_pelvis, "Spine": w_spine, "Chest": w_chest, "Neck": w_neck}
        if sh_f > 0.01:
            side = "L" if gx < 0.0 else "R"
            ua_f = smoothstep(0.175, 0.215, abs_x) * sh_f * 0.45
            sh_only = sh_f * 0.55
            scale = max(0.0, 1.0 - ua_f - sh_only)
            for k in list(w.keys()):
                w[k] *= scale
            w[f"Shoulder_{side}"] = sh_only
            w[f"UpperArm_{side}"] = ua_f
        return w

    if tag in ("arm_l", "arm_r"):
        side = "L" if tag == "arm_l" else "R"
        # Shoulder blend at top (y = 1.32..1.42) -> UpperArm -> Elbow (1.105) -> Forearm -> Wrist (0.850) -> Hand
        w_sh = smoothstep(1.335, 1.415, gy) * (1.0 - smoothstep(0.185, 0.235, abs(gx))) * 0.65
        w_ch = smoothstep(1.355, 1.425, gy) * (1.0 - smoothstep(0.145, 0.195, abs(gx))) * 0.40
        t_elbow = 1.0 - smoothstep(1.055, 1.155, gy)  # 0 above elbow, 1 below elbow
        t_wrist = 1.0 - smoothstep(0.835, 0.878, gy)  # 0 above wrist, 1 in hand
        arm_rem = max(0.0, 1.0 - w_sh - w_ch)
        w_ua = arm_rem * (1.0 - t_elbow)
        w_fa = arm_rem * t_elbow * (1.0 - t_wrist)
        w_ha = arm_rem * t_elbow * t_wrist
        return {
            "Chest": w_ch,
            f"Shoulder_{side}": w_sh,
            f"UpperArm_{side}": w_ua,
            f"Forearm_{side}": w_fa,
            f"Hand_{side}": w_ha,
        }

    if tag in ("hand_l", "hand_r"):
        side = "L" if tag == "hand_l" else "R"
        t_fa = smoothstep(0.840, 0.878, gy)
        return {f"Hand_{side}": 1.0 - t_fa, f"Forearm_{side}": t_fa}

    if tag == "pelvis_pants":
        # Continuous trouser pelvis block transitioning smoothly to left/right thighs
        w_spine = smoothstep(0.955, 1.02, gy) * 0.35
        t_thigh = 1.0 - smoothstep(0.835, 0.935, gy)
        side = "L" if gx < 0.0 else "R"
        side_sep = smoothstep(0.008, 0.060, abs(gx))
        w_th = t_thigh * (0.5 + 0.5 * side_sep) * 0.82
        w_pel = max(0.0, 1.0 - w_spine - w_th)
        return {"Pelvis": w_pel, "Spine": w_spine, f"Thigh_{side}": w_th}

    if tag in ("leg_l", "leg_r"):
        side = "L" if tag == "leg_l" else "R"
        # Hip blend (0.835..0.935), Knee blend (0.415..0.535), Ankle blend (0.048..0.108)
        w_pel = smoothstep(0.835, 0.935, gy) * 0.72
        rem = 1.0 - w_pel
        t_knee = 1.0 - smoothstep(0.415, 0.535, gy)   # 0 above knee, 1 below knee
        t_ank = 1.0 - smoothstep(0.048, 0.108, gy)    # 0 above ankle, 1 in foot
        return {
            "Pelvis": w_pel,
            f"Thigh_{side}": rem * (1.0 - t_knee),
            f"Shin_{side}": rem * t_knee * (1.0 - t_ank),
            f"Foot_{side}": rem * t_knee * t_ank,
        }

    if tag in ("shoe_l", "shoe_r"):
        side = "L" if tag == "shoe_l" else "R"
        t_shin = smoothstep(0.065, 0.102, gy) * 0.30
        return {f"Foot_{side}": 1.0 - t_shin, f"Shin_{side}": t_shin}

    return {"Pelvis": 1.0}


# =============================================================================
# 5. SCULPTING THE PORTLAND CITIZEN & ACCESSORIES
# =============================================================================

def build_citizen_body(mat_map: Dict[str, bpy.types.Material]) -> SkinnedPartBuilder:
    b = SkinnedPartBuilder("CitizenBody", mat_map)

    # --- A. TORSO RAIN JACKET / HOODIE (continuous sculpted jacket y = 0.865..1.475) ---
    jacket_rings = [
        # (cx, cy, cz, rx, rz, shift_z, super_exp)
        (0.0, 0.862, 0.0, 0.175, 0.123,  0.006, 2.3),   # jacket hem bottom
        (0.0, 0.884, 0.0, 0.178, 0.126,  0.006, 2.3),   # hem welt fold
        (0.0, 0.915, 0.0, 0.175, 0.124,  0.005, 2.3),   # lower hip
        (0.0, 0.968, 0.0, 0.166, 0.118,  0.003, 2.2),   # lower waist
        (0.0, 1.035, 0.0, 0.160, 0.114,  0.000, 2.2),   # natural waist taper
        (0.0, 1.110, 0.0, 0.169, 0.120, -0.002, 2.2),   # lower ribs
        (0.0, 1.190, 0.0, 0.181, 0.126, -0.004, 2.2),   # mid chest
        (0.0, 1.270, 0.0, 0.189, 0.125, -0.003, 2.3),   # upper pectoral
        (0.0, 1.345, 0.0, 0.199, 0.117,  0.000, 2.4),   # deltoid transition
        (0.0, 1.395, 0.0, 0.203, 0.105,  0.004, 2.5),   # shoulder crest
        (0.0, 1.428, 0.0, 0.136, 0.089,  0.005, 2.2),   # trapezius slope
        (0.0, 1.454, 0.0, 0.081, 0.083,  0.005, 2.0),   # collar base
        (0.0, 1.484, 0.0, 0.074, 0.078,  0.006, 2.0),   # standing zip collar top
        (0.0, 1.472, 0.0, 0.056, 0.060,  0.006, 2.0),   # collar inner lip
    ]
    b.add_loft("Jacket", "torso", jacket_rings, n_seg=24, cap_bottom=True, cap_top=False,
               uv_v_range=(0.0, 1.0), front_bulge=0.009, back_bulge=0.007)

    # Layered shirt/flannel hem subtly peeking under jacket hem + front storm-flap zipper & chest zip pocket
    b.add_loft("Trim", "torso", [
        (0.0, 0.844, 0.0, 0.168, 0.116, 0.005, 2.3),
        (0.0, 0.870, 0.0, 0.171, 0.119, 0.005, 2.3),
    ], n_seg=18, cap_bottom=False, cap_top=False)
    b.add_box("Trim", "torso", (0.0, 1.170, -0.127), (0.022, 0.595, 0.012))
    # Chest waterproof pocket welt + side hip pocket welts + hoodie drawstrings
    b.add_box("Trim", "torso", (-0.082, 1.255, -0.124), (0.052, 0.014, 0.010), (0.0, -0.26, 0.0))
    for sx in (-1.0, 1.0):
        b.add_box("Trim", "torso", (sx * 0.118, 0.965, -0.105), (0.058, 0.016, 0.014), (0.0, sx * 0.45, sx * 0.35))
        b.add_box("Sole", "torso", (sx * 0.028, 1.385, -0.110), (0.006, 0.135, 0.006), (0.14, 0.0, sx * 0.06))

    # Draped hoodie hood resting neatly behind collar
    hood_rings = [
        (0.0, 1.458, 0.056, 0.088, 0.044, 0.0, 2.1),
        (0.0, 1.422, 0.098, 0.116, 0.050, 0.0, 2.2),
        (0.0, 1.370, 0.120, 0.110, 0.038, 0.0, 2.2),
        (0.0, 1.324, 0.114, 0.076, 0.022, 0.0, 2.0),
    ]
    b.add_loft("Jacket", "torso", hood_rings, n_seg=14, cap_bottom=True, cap_top=True, uv_v_range=(0.7, 0.95))

    # --- B. SLEEVES & SCULPTED HANDS (L & R, aligned to Shoulder/UpperArm/Forearm/Hand joints!) ---
    for sx, tag_arm, tag_hand in ((-1.0, "arm_l", "hand_l"), (1.0, "arm_r", "hand_r")):
        # Sleeve seamlessly tucked into shoulder yoke down to wrist cuff (y = 0.870)
        sleeve_rings = [
            (sx * 0.172, 1.402, 0.002, 0.064, 0.068, 0.0, 2.0),   # shoulder socket anchor
            (sx * 0.194, 1.385, 0.000, 0.066, 0.068, 0.0, 2.0),   # deltoid cap (UpperArm joint)
            (sx * 0.203, 1.330, 0.000, 0.060, 0.062, 0.0, 2.0),   # upper bicep
            (sx * 0.202, 1.250, 0.000, 0.056, 0.058, 0.0, 2.0),   # mid bicep
            (sx * 0.201, 1.170, 0.002, 0.053, 0.055, 0.0, 2.0),   # above elbow
            (sx * 0.200, 1.105, 0.004, 0.051, 0.053, 0.0, 2.0),   # Forearm (elbow) joint
            (sx * 0.200, 1.035, 0.000, 0.049, 0.050, 0.0, 2.0),   # upper forearm
            (sx * 0.200, 0.955, -0.003, 0.045, 0.047, 0.0, 2.0),  # mid forearm
            (sx * 0.200, 0.885, -0.004, 0.043, 0.045, 0.0, 2.0),  # sleeve cuff outer
            (sx * 0.200, 0.870, -0.004, 0.036, 0.038, 0.0, 2.0),  # cuff taper
        ]
        b.add_loft("Jacket", tag_arm, sleeve_rings, n_seg=16, cap_bottom=True, cap_top=True, uv_v_range=(0.15, 0.85))
        # Dark elastic cuff band
        cuff_rings = [
            (sx * 0.200, 0.882, -0.004, 0.0445, 0.0465, 0.0, 2.0),
            (sx * 0.200, 0.866, -0.004, 0.0395, 0.0415, 0.0, 2.0),
        ]
        b.add_loft("Trim", tag_arm, cuff_rings, n_seg=14, cap_bottom=False, cap_top=False)

        # Sculpted wrist + flattened palm + gently curled fingers (y = 0.875 down to 0.742)
        hand_rings = [
            (sx * 0.200, 0.875, -0.004, 0.028, 0.032, 0.0, 2.0),   # inside cuff
            (sx * 0.200, 0.850, -0.005, 0.026, 0.033, 0.0, 2.1),   # Hand (wrist) joint
            (sx * 0.199, 0.818, -0.006, 0.022, 0.043, 0.0, 2.4),   # palm center
            (sx * 0.196, 0.785, -0.008, 0.019, 0.041, 0.0, 2.4),   # knuckles
            (sx * 0.191, 0.758, -0.010, 0.016, 0.036, 0.0, 2.2),   # mid fingers (gentle curl inward)
            (sx * 0.186, 0.742, -0.011, 0.011, 0.025, 0.0, 2.0),   # fingertips
        ]
        b.add_loft("Skin", tag_hand, hand_rings, n_seg=12, cap_bottom=True, cap_top=True, uv_v_range=(0.05, 0.25))
        # Sculpted thumb on forward (-Z) palm edge
        thumb_rings = [
            (sx * 0.192, 0.828, -0.030, 0.013, 0.013, 0.0, 2.0),
            (sx * 0.187, 0.800, -0.046, 0.011, 0.012, 0.0, 2.0),
            (sx * 0.185, 0.778, -0.048, 0.008, 0.009, 0.0, 2.0),
        ]
        b.add_loft("Skin", tag_hand, thumb_rings, n_seg=8, cap_bottom=True, cap_top=True, uv_v_range=(0.05, 0.20))

    # --- C. CONTINUOUS DENIM / CHINO PANTS (Pelvis block + tapered legs y = 0.072..0.995) ---
    pelvis_rings = [
        (0.0, 0.825, 0.004, 0.168, 0.104, 0.004, 2.2),   # crotch / upper thigh bridge
        (0.0, 0.870, 0.006, 0.178, 0.116, 0.006, 2.3),   # glute & hip fullness
        (0.0, 0.920, 0.004, 0.174, 0.116, 0.004, 2.3),   # Pelvis hip band
        (0.0, 0.975, 0.002, 0.160, 0.110, 0.002, 2.2),   # waistband under jacket
    ]
    b.add_loft("Pants", "pelvis_pants", pelvis_rings, n_seg=22, cap_bottom=True, cap_top=True,
               uv_v_range=(0.78, 1.0), back_bulge=0.011)

    for sx, tag_leg, tag_shoe in ((-1.0, "leg_l", "shoe_l"), (1.0, "leg_r", "shoe_r")):
        leg_rings = [
            (sx * 0.095, 0.072,  0.002, 0.055, 0.058, 0.0, 2.1),   # trouser cuff at ankle
            (sx * 0.095, 0.092,  0.002, 0.058, 0.061, 0.0, 2.1),   # rolled pant cuff ridge
            (sx * 0.095, 0.145,  0.003, 0.057, 0.060, 0.0, 2.0),   # lower shin
            (sx * 0.095, 0.245,  0.005, 0.063, 0.067, 0.0, 2.0),   # lower calf
            (sx * 0.095, 0.345,  0.006, 0.069, 0.073, 0.0, 2.0),   # upper calf fullness
            (sx * 0.095, 0.430,  0.002, 0.064, 0.067, 0.0, 2.0),   # below knee fold
            (sx * 0.095, 0.475, -0.004, 0.066, 0.070, 0.0, 2.1),   # Shin (knee) joint patella
            (sx * 0.095, 0.530,  0.000, 0.069, 0.073, 0.0, 2.0),   # above knee
            (sx * 0.095, 0.650,  0.002, 0.080, 0.084, 0.0, 2.0),   # mid thigh
            (sx * 0.095, 0.770,  0.004, 0.089, 0.094, 0.0, 2.1),   # upper thigh
            (sx * 0.092, 0.865,  0.005, 0.092, 0.098, 0.0, 2.1),   # hip crease
            (sx * 0.086, 0.915,  0.004, 0.088, 0.095, 0.0, 2.1),   # Thigh joint anchor inside pelvis
        ]
        b.add_loft("Pants", tag_leg, leg_rings, n_seg=18, cap_bottom=True, cap_top=True, uv_v_range=(0.0, 0.82))

        # --- D. SCULPTED SNEAKERS / BOOTS (flat rubber outsole resting at EXACT min_y = 0.000!) ---
        # Rubber midsole/outsole lofted horizontally along -Z (axis='z'): center y = 0.013, ry = 0.013 -> min_y = 0.000!
        sole_rings = [
            (sx * 0.095, 0.013,  0.058, 0.036, 0.013, 0.0, 2.6),   # heel rear
            (sx * 0.095, 0.013,  0.025, 0.044, 0.013, 0.0, 2.8),   # heel wide
            (sx * 0.095, 0.013, -0.035, 0.042, 0.013, 0.0, 2.8),   # arch
            (sx * 0.095, 0.013, -0.105, 0.048, 0.013, 0.0, 2.8),   # ball of foot
            (sx * 0.095, 0.014, -0.155, 0.040, 0.012, 0.0, 2.5),   # toe curve
            (sx * 0.095, 0.017, -0.176, 0.022, 0.009, 0.0, 2.2),   # toe bumper tip
        ]
        b.add_loft("Sole", tag_shoe, sole_rings, n_seg=12, cap_bottom=True, cap_top=True, axis="z")

        # Sneaker upper body (heel counter -> instep/tongue -> curved toe box)
        upper_rings = [
            (sx * 0.095, 0.052,  0.054, 0.036, 0.034, 0.0, 2.3),   # heel counter
            (sx * 0.095, 0.058,  0.015, 0.043, 0.038, 0.0, 2.3),   # ankle collar
            (sx * 0.095, 0.055, -0.038, 0.043, 0.035, 0.0, 2.3),   # lace instep
            (sx * 0.095, 0.042, -0.102, 0.046, 0.025, 0.0, 2.4),   # vamp
            (sx * 0.095, 0.032, -0.150, 0.038, 0.017, 0.0, 2.3),   # toe box
            (sx * 0.095, 0.024, -0.172, 0.021, 0.010, 0.0, 2.0),   # toe cap
        ]
        b.add_loft("Shoes", tag_shoe, upper_rings, n_seg=12, cap_bottom=True, cap_top=True, axis="z")
        # Crisp sneaker tongue & lace strip
        b.add_box("Sole", tag_shoe, (sx * 0.095, 0.068, -0.052), (0.032, 0.012, 0.068), (-0.42, 0.0, 0.0))

        # Ankle sock/collar cuff bridging sneaker to trouser hem cleanly
        ankle_rings = [
            (sx * 0.095, 0.058, 0.004, 0.043, 0.046, 0.0, 2.0),
            (sx * 0.095, 0.088, 0.003, 0.044, 0.047, 0.0, 2.0),
        ]
        b.add_loft("Shoes", tag_shoe, ankle_rings, n_seg=12, cap_bottom=False, cap_top=True)

    # --- E. NECK & SCULPTED HUMAN HEAD (Head joint at y=1.545, crown at y=1.738 -> 1.74 m tall!) ---
    neck_rings = [
        (0.0, 1.425, 0.006, 0.055, 0.057, 0.0, 2.0),
        (0.0, 1.468, 0.006, 0.050, 0.052, 0.0, 2.0),
        (0.0, 1.515, 0.008, 0.049, 0.052, 0.0, 2.0),
        (0.0, 1.552, 0.010, 0.052, 0.055, 0.0, 2.0),
    ]
    b.add_loft("Skin", "neck", neck_rings, n_seg=14, cap_bottom=True, cap_top=True, uv_v_range=(0.05, 0.22))

    # Realistic sculpted head profile: chin (1.516) -> jaw -> cheeks -> brow -> forehead -> crown (1.739)
    head_rings = [
        (0.0, 1.516,  0.000, 0.025, 0.032, -0.028, 2.0),   # chin tip
        (0.0, 1.534,  0.004, 0.049, 0.062, -0.018, 2.1),   # jawline
        (0.0, 1.564,  0.008, 0.065, 0.080, -0.010, 2.1),   # lower cheeks / mouth
        (0.0, 1.598,  0.010, 0.074, 0.089, -0.006, 2.1),   # cheekbones / nose level
        (0.0, 1.628,  0.012, 0.077, 0.092, -0.004, 2.1),   # eye sockets
        (0.0, 1.656,  0.013, 0.078, 0.095, -0.005, 2.1),   # brow ridge
        (0.0, 1.686,  0.014, 0.075, 0.093,  0.000, 2.0),   # forehead / parietal
        (0.0, 1.714,  0.015, 0.063, 0.078,  0.004, 2.0),   # upper cranium
        (0.0, 1.734,  0.014, 0.036, 0.046,  0.006, 2.0),   # crown top
        (0.0, 1.739,  0.014, 0.010, 0.014,  0.006, 2.0),   # crown apex (~1.740 m!)
    ]
    b.add_loft("Skin", "head", head_rings, n_seg=24, cap_bottom=True, cap_top=True,
               uv_v_range=(0.24, 0.94), front_bulge=0.004, back_bulge=0.006)

    # Sculpted nose bridge & tip
    nose_rings = [
        (0.0, 1.640, -0.082, 0.009, 0.008, 0.0, 2.0),
        (0.0, 1.612, -0.097, 0.013, 0.011, 0.0, 2.0),
        (0.0, 1.596, -0.098, 0.015, 0.010, 0.0, 2.1),
        (0.0, 1.590, -0.086, 0.012, 0.007, 0.0, 2.0),
    ]
    b.add_loft("Skin", "head", nose_rings, n_seg=10, cap_bottom=True, cap_top=True, uv_v_range=(0.45, 0.56))

    # Crisp eyeballs (white sclera + iris + pupil!) + sculpted ears + subtle brow ridges
    for sx in (-1.0, 1.0):
        b.add_ellipsoid("Eye", "head", (sx * 0.030, 1.628, -0.077), (0.0115, 0.0092, 0.0095),
                        u_seg=12, v_seg=8, uv_front_eye=True)
        b.add_ellipsoid("Skin", "head", (sx * 0.079, 1.616, 0.016), (0.010, 0.028, 0.018),
                        u_seg=10, v_seg=6)
        b.add_box("Hair", "head", (sx * 0.031, 1.644, -0.082), (0.028, 0.0055, 0.006), (0.0, sx * -0.22, sx * -0.08))

    return b


def build_hair_short(mat_map: Dict[str, bpy.types.Material]) -> SkinnedPartBuilder:
    b = SkinnedPartBuilder("Hair_Short", mat_map)
    rings = [
        (0.0, 1.595, 0.044, 0.072, 0.068, 0.0, 2.0),   # nape hairline
        (0.0, 1.635, 0.028, 0.083, 0.088, 0.0, 2.1),   # sides above ears
        (0.0, 1.672, 0.014, 0.085, 0.100, -0.004, 2.1),  # temples & swept front fringe
        (0.0, 1.706, 0.012, 0.078, 0.095, -0.006, 2.1),  # crown volume
        (0.0, 1.734, 0.012, 0.056, 0.070, -0.002, 2.0),  # upper crown
        (0.0, 1.747, 0.012, 0.020, 0.026,  0.000, 2.0),  # top
    ]
    b.add_loft("Hair", "hair_short", rings, n_seg=16, cap_bottom=True, cap_top=True, uv_v_range=(0.0, 1.0))
    return b


def build_hair_long(mat_map: Dict[str, bpy.types.Material]) -> SkinnedPartBuilder:
    b = SkinnedPartBuilder("Hair_Long", mat_map)
    # Crown cap
    cap_rings = [
        (0.0, 1.655, 0.016, 0.086, 0.101, -0.002, 2.1),
        (0.0, 1.695, 0.014, 0.082, 0.098, -0.003, 2.1),
        (0.0, 1.728, 0.014, 0.062, 0.076,  0.000, 2.0),
        (0.0, 1.746, 0.014, 0.022, 0.028,  0.000, 2.0),
    ]
    b.add_loft("Hair", "hair_long", cap_rings, n_seg=16, cap_bottom=False, cap_top=True, uv_v_range=(0.55, 1.0))
    # Flowing back & side locks draping past shoulders cleanly behind ears
    drape_rings = [
        (0.0, 1.385, 0.072, 0.108, 0.044, 0.0, 2.2),
        (0.0, 1.470, 0.068, 0.104, 0.052, 0.0, 2.2),
        (0.0, 1.565, 0.056, 0.096, 0.064, 0.0, 2.2),
        (0.0, 1.662, 0.032, 0.088, 0.082, 0.0, 2.1),
    ]
    b.add_loft("Hair", "hair_long", drape_rings, n_seg=14, cap_bottom=True, cap_top=True, uv_v_range=(0.0, 0.65))
    return b


def build_beanie(mat_map: Dict[str, bpy.types.Material]) -> SkinnedPartBuilder:
    b = SkinnedPartBuilder("Beanie", mat_map)
    # Chunky folded Portland beanie cuff + knit dome
    rings = [
        (0.0, 1.652, 0.015, 0.087, 0.104, -0.004, 2.1),  # cuff bottom
        (0.0, 1.676, 0.015, 0.090, 0.107, -0.004, 2.1),  # folded cuff rim
        (0.0, 1.690, 0.016, 0.084, 0.100, -0.002, 2.1),  # above cuff step
        (0.0, 1.724, 0.018, 0.074, 0.089,  0.004, 2.0),  # beanie crown
        (0.0, 1.750, 0.022, 0.046, 0.056,  0.008, 2.0),  # soft slouch top
        (0.0, 1.760, 0.024, 0.016, 0.020,  0.010, 2.0),  # crown gather
    ]
    b.add_loft("Beanie", "beanie", rings, n_seg=16, cap_bottom=True, cap_top=True, uv_v_range=(0.0, 1.0))
    return b


def build_backpack(mat_map: Dict[str, bpy.types.Material]) -> SkinnedPartBuilder:
    b = SkinnedPartBuilder("Backpack", mat_map)
    # Main commuter daypack resting cleanly against upper/mid back (+Z = 0.115..0.245)
    pack_rings = [
        (0.0, 1.035, 0.178, 0.132, 0.058, 0.0, 2.8),
        (0.0, 1.115, 0.184, 0.144, 0.068, 0.0, 3.0),
        (0.0, 1.245, 0.182, 0.142, 0.066, 0.0, 3.0),
        (0.0, 1.355, 0.172, 0.126, 0.056, 0.0, 2.6),
        (0.0, 1.402, 0.158, 0.092, 0.036, 0.0, 2.2),
    ]
    b.add_loft("Backpack", "backpack", pack_rings, n_seg=14, cap_bottom=True, cap_top=True, uv_v_range=(0.0, 1.0))
    # Rear zip pocket + dark webbing straps over shoulders
    b.add_box("Trim", "backpack", (0.0, 1.140, 0.246), (0.195, 0.145, 0.028))
    for sx in (-1.0, 1.0):
        # Shoulder strap arch over clavicle & down chest
        b.add_box("Trim", "backpack", (sx * 0.128, 1.410, 0.030), (0.044, 0.020, 0.210))
        b.add_box("Trim", "backpack", (sx * 0.132, 1.245, -0.118), (0.042, 0.310, 0.018))
    return b


def build_smartphone(mat_map: Dict[str, bpy.types.Material]) -> SkinnedPartBuilder:
    b = SkinnedPartBuilder("Smartphone", mat_map)
    # Gripped cleanly in Hand_R palm (Hand_R joint at +0.200, 0.850, 0.000).
    # Screen face (-Z) faces forward/up naturally when Forearm_R bends +94 deg in walk_phone & film_emergency!
    b.add_box(
        "PhoneBody",
        "smartphone",
        center=(0.186, 0.798, -0.034),
        size=(0.072, 0.146, 0.010),
        rot_euler_godot=(0.08, -0.18, 0.06),
        front_mat="PhoneScreen",
    )
    return b


def build_umbrella(mat_map: Dict[str, bpy.types.Material]) -> SkinnedPartBuilder:
    b = SkinnedPartBuilder("Umbrella", mat_map)
    # Gripped cleanly in Hand_L (-0.200, 0.850, 0.000), shaft rises up to clear canopy above head (+1.92 m)
    # Slight tilt inward (+X) so canopy shields head & shoulders when walking in rain!
    gx0, gy0, gz0 = -0.200, 0.805, -0.015
    gx1, gy1, gz1 = -0.035, 1.940, -0.010
    shaft_rings = [
        (gx0, gy0 - 0.035, gz0, 0.012, 0.012, 0.0, 2.0),  # handle base
        (gx0, gy0 + 0.075, gz0, 0.012, 0.012, 0.0, 2.0),  # grip top
        (gx0 * 0.75 + gx1 * 0.25, gy0 * 0.75 + gy1 * 0.25, gz0, 0.006, 0.006, 0.0, 2.0),
        (gx1, gy1, gz1, 0.006, 0.006, 0.0, 2.0),          # canopy apex ferrule
        (gx1, gy1 + 0.055, gz1, 0.004, 0.004, 0.0, 2.0),  # tip spike
    ]
    b.add_loft("Trim", "umbrella", shaft_rings, n_seg=8, cap_bottom=True, cap_top=True)
    b.add_umbrella_canopy("Umbrella", "umbrella", (gx1, gy1, gz1), radius=0.49, drop=0.18, ribs=12, rings=5)
    return b


# =============================================================================
# 6. BINARY GLB VERIFICATION (BONES, BOUNDS, TRIS & NON-BLACK PNG CHECK!)
# =============================================================================

def verify_exported_glb(glb_path: Path, expected_bones: List[str]) -> None:
    raw = glb_path.read_bytes()
    magic, version, total_len = struct.unpack_from("<III", raw, 0)
    assert magic == 0x46546C67, f"Not a valid GLB file: {glb_path}"
    json_len, json_type = struct.unpack_from("<II", raw, 12)
    assert json_type == 0x4E4F534A
    gltf = json.loads(raw[20 : 20 + json_len].decode("utf-8"))
    bin_off = 20 + json_len
    bin_len, bin_type = struct.unpack_from("<II", raw, bin_off)
    assert bin_type == 0x004E4942
    bin_data = raw[bin_off + 8 : bin_off + 8 + bin_len]

    # 1. Verify exact 19 bone names inside Skin joints
    skins = gltf.get("skins", [])
    assert len(skins) >= 1, "No skins found in exported GLB!"
    nodes = gltf.get("nodes", [])
    joint_names = [nodes[ji]["name"] for ji in skins[0]["joints"]]
    missing = [b for b in expected_bones if b not in joint_names]
    assert not missing, f"Missing bones in exported GLB skin: {missing}"
    assert len(joint_names) == len(expected_bones), f"Bone count mismatch: {len(joint_names)} vs {len(expected_bones)}"

    # 2. Verify CitizenBody bounds (min_y == 0.000, height ~= 1.74 m) and total triangles <= 8,500
    accessors = gltf["accessors"]
    total_tris = 0
    body_min_y = 1e9
    body_max_y = -1e9
    mesh_tris: Dict[str, int] = {}
    for m in gltf.get("meshes", []):
        m_tris = 0
        for prim in m["primitives"]:
            idx_acc = accessors[prim["indices"]]
            m_tris += idx_acc["count"] // 3
            pos_acc = accessors[prim["attributes"]["POSITION"]]
            if "CitizenBody" in m["name"]:
                body_min_y = min(body_min_y, float(pos_acc["min"][1]))
                body_max_y = max(body_max_y, float(pos_acc["max"][1]))
        mesh_tris[m["name"]] = m_tris
        total_tris += m_tris

    assert abs(body_min_y) <= 0.002, f"CitizenBody min_y must be 0.000 (got {body_min_y:.4f})"
    assert 1.72 <= body_max_y <= 1.76, f"CitizenBody height should be ~1.74 m (got {body_max_y:.4f})"
    assert total_tris <= 8500, f"Total triangle count {total_tris} exceeds 8,500 budget!"

    # 3. Verify every embedded PNG in the GLB via Blender reload has max RGB >= 200
    images = gltf.get("images", [])
    bviews = gltf.get("bufferViews", [])
    assert len(images) >= 6, f"Expected embedded PBR PNGs in GLB, found {len(images)}"
    verify_dir = Path("/tmp/v15b5_verify_png")
    verify_dir.mkdir(parents=True, exist_ok=True)
    png_stats: List[Tuple[str, int]] = []
    try:
        for i, im in enumerate(images):
            bv = bviews[im["bufferView"]]
            off = bv.get("byteOffset", 0)
            png_bytes = bin_data[off : off + bv["byteLength"]]
            assert png_bytes[:8] == b"\x89PNG\r\n\x1a\n", f"Image {i} is not a valid PNG!"
            tmp_p = verify_dir / f"check_{i}.png"
            tmp_p.write_bytes(png_bytes)
            b_img = bpy.data.images.load(str(tmp_p), check_existing=False)
            buf = np.empty(len(b_img.pixels), dtype=np.float32)
            b_img.pixels.foreach_get(buf)
            mx = int(round(float(buf.reshape(-1, b_img.channels)[:, :3].max()) * 255.0))
            bpy.data.images.remove(b_img)
            assert mx >= 200, f"Embedded PNG #{i} ({im.get('name', '')}) too dark: max RGB = {mx}"
            png_stats.append((im.get("name", f"img_{i}"), mx))
    finally:
        shutil.rmtree(verify_dir, ignore_errors=True)

    print("\n=== V15-B5 SKELETON CITIZEN GLB VERIFICATION PASSED ===")
    print(f"  Output:      {glb_path} ({len(raw) / 1024.0:.1f} KB)")
    print(f"  Bones:       {len(joint_names)}/19 exact match with npc_motion_clips.json")
    print(f"  Bounds Y:    min_y={body_min_y:.4f} m, max_y={body_max_y:.4f} m (height={body_max_y - body_min_y:.4f} m)")
    print(f"  Triangles:   {total_tris} total (<= 8,500) -> {mesh_tris}")
    print(f"  Embedded PNGs ({len(png_stats)}): all max RGB >= 200 -> min_of_max={min(m for _, m in png_stats)}")


# =============================================================================
# 7. MAIN ENTRYPOINT
# =============================================================================

def clear_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def main() -> None:
    try:
        clear_scene()
        bone_order, bones_list, world_pos = load_skeleton_spec()
        tex = generate_textures()
        mats = build_materials(tex)
        arm_obj = build_armature(bones_list, world_pos)

        builders = [
            build_citizen_body(mats),
            build_hair_short(mats),
            build_hair_long(mats),
            build_beanie(mats),
            build_backpack(mats),
            build_smartphone(mats),
            build_umbrella(mats),
        ]

        total_tris = 0
        for bld in builders:
            obj, tris = bld.finalize_skinned_object(arm_obj, bone_order, compute_citizen_weights)
            total_tris += tris
            print(f"  [mesh] {obj.name:14s}: {tris:4d} tris, materials={[m.name for m in obj.data.materials]}")
        print(f"  [total] {total_tris} tris across {len(builders)} skinned parts")

        OUT_GLB.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.object.select_all(action="SELECT")
        bpy.ops.export_scene.gltf(
            filepath=str(OUT_GLB),
            export_format="GLB",
            use_selection=True,
            export_yup=True,
            export_apply=False,
            export_skins=True,
            export_all_influences=False,
            export_def_bones=False,
            export_animations=False,
            export_materials="EXPORT",
            export_texcoords=True,
            export_normals=True,
            export_tangents=False,
            export_image_format="AUTO",
        )

        verify_exported_glb(OUT_GLB, bone_order)
    finally:
        # Clean up temporary PNGs immediately per strict rule!
        shutil.rmtree(TMP_DIR, ignore_errors=True)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)
