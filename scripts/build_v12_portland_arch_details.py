"""
V12-A3 PORTLAND CRAFTSMAN ARCHITECTURAL DETAIL GENERATOR (Blender 5.3 BMesh + NumPy)

Run:
  /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 --python scripts/build_v12_portland_arch_details.py

Exports 3 crisp, low-poly, PBR architectural GLBs into godot_sim/assets_v4/:
  1. v12_arch_chimney.glb           Classic Portland red-brick Craftsman chimney stack with corbeled cap & terracotta flue tiles
  2. v12_arch_gutter_downspout.glb  Painted aluminum fascia rain gutter section + gooseneck elbow & corrugated downspout with wall straps
  3. v12_arch_porch_canopy.glb      Authentic Craftsman tapered wood porch columns on brick piers + timber eave canopy

Strict Engineering Guarantees:
  - Godot space (+X right, +Y up, +Z front/outward), exact min_y == 0.000
  - <= 700 triangles per GLB, <= 3 materials per GLB
  - Blender 5.3 headless save-reload PNG image packing fix -> ZERO black embedded textures!
  - Built-in binary GLB parser verifies bounds, tri counts, material counts, and non-black embedded PNGs.
"""
import json
import math
import os
import struct
import sys
import tempfile
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Vector

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "godot_sim" / "assets_v4"
if "--" in sys.argv:
    extra = sys.argv[sys.argv.index("--") + 1:]
    if "--out" in extra:
        OUT_DIR = Path(extra[extra.index("--out") + 1])

MAX_TRIS = 700
MAX_MATS = 3


# =============================================================================
# BLENDER 5.3 HEADLESS-SAFE SAVE-RELOAD PACKED IMAGE HELPER
# =============================================================================

def _numpy_to_packed_image(name: str, rgba_arr: np.ndarray, srgb: bool = True):
    """Create a Blender packed image from (H, W, 4) float32 bottom-up numpy array.
    Uses the Blender 5.3 save->remove->load->pack fix so glTF NEVER embeds blank black images!
    """
    h, w, _ = rgba_arr.shape
    tmp_img = bpy.data.images.new(name=name + "_tmp", width=w, height=h, alpha=True, float_buffer=False)
    tmp_img.pixels.foreach_set(np.clip(rgba_arr, 0.0, 1.0).astype(np.float32).ravel())
    tmp_img.update()
    tmp_dir = Path(tempfile.mkdtemp(prefix="v12_arch_tex_"))
    fp = str(tmp_dir / f"{name}.png")
    tmp_img.filepath_raw = fp
    tmp_img.file_format = "PNG"
    tmp_img.save()
    bpy.data.images.remove(tmp_img)

    img = bpy.data.images.load(fp)
    img.name = name
    img.colorspace_settings.name = "sRGB" if srgb else "Non-Color"
    img.pack()
    try:
        os.remove(fp)
        os.rmdir(str(tmp_dir))
    except OSError:
        pass
    return img


def _normal_from_height(height: np.ndarray, strength: float = 2.4) -> np.ndarray:
    """Convert (H, W) heightmap (bottom-up) into OpenGL tangent-space RGBA normal map."""
    dx = (np.roll(height, -1, axis=1) - np.roll(height, 1, axis=1)) * strength
    dy = (np.roll(height, -1, axis=0) - np.roll(height, 1, axis=0)) * strength
    nx = -dx
    ny = -dy
    nz = np.ones_like(height)
    inv = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz + 1e-8)
    out = np.ones((height.shape[0], height.shape[1], 4), dtype=np.float32)
    out[:, :, 0] = nx * inv * 0.5 + 0.5
    out[:, :, 1] = ny * inv * 0.5 + 0.5
    out[:, :, 2] = nz * inv * 0.5 + 0.5
    return out


def _make_pbr_mat(name: str, alb_rgba: np.ndarray, nrm_rgba: np.ndarray = None,
                  roughness: float = 0.72, metallic: float = 0.0, coat: float = 0.0):
    mat = bpy.data.materials.new(name=name)
    if mat.node_tree is None:
        mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    if coat > 0.0 and "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = coat
        bsdf.inputs["Coat Roughness"].default_value = 0.14
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    tex_alb = nt.nodes.new("ShaderNodeTexImage")
    tex_alb.image = _numpy_to_packed_image(f"{name}_albedo", alb_rgba, srgb=True)
    nt.links.new(tex_alb.outputs["Color"], bsdf.inputs["Base Color"])

    if nrm_rgba is not None:
        tex_nrm = nt.nodes.new("ShaderNodeTexImage")
        tex_nrm.image = _numpy_to_packed_image(f"{name}_normal", nrm_rgba, srgb=False)
        nrm_node = nt.nodes.new("ShaderNodeNormalMap")
        nrm_node.inputs["Strength"].default_value = 0.85
        nt.links.new(tex_nrm.outputs["Color"], nrm_node.inputs["Color"])
        nt.links.new(nrm_node.outputs["Normal"], bsdf.inputs["Normal"])

    return mat


# =============================================================================
# PROCEDURAL PORTLAND ARCHITECTURAL PBR TEXTURES (256x256)
# =============================================================================

def _fbm_tile(n: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    acc = np.zeros((n, n), dtype=np.float32)
    amp = 0.5
    for k in (4, 8, 16, 32):
        g = rng.random((k, k)).astype(np.float32)
        y = np.linspace(0, k, n, endpoint=False)
        x = np.linspace(0, k, n, endpoint=False)
        yi = np.floor(y).astype(int) % k
        xi = np.floor(x).astype(int) % k
        y1 = (yi + 1) % k
        x1 = (xi + 1) % k
        fy = (y - np.floor(y))[:, None]
        fx = (x - np.floor(x))[None, :]
        fy = fy * fy * (3.0 - 2.0 * fy)
        fx = fx * fx * (3.0 - 2.0 * fx)
        v00 = g[np.ix_(yi, xi)]
        v10 = g[np.ix_(yi, x1)]
        v01 = g[np.ix_(y1, xi)]
        v11 = g[np.ix_(y1, x1)]
        interp = (v00 * (1.0 - fx) + v10 * fx) * (1.0 - fy) + (v01 * (1.0 - fx) + v11 * fx) * fy
        acc += amp * interp
        amp *= 0.5
    return np.clip(acc / 0.9375, 0.0, 1.0)


def tex_portland_red_brick(seed: int = 109, dark_clinker: bool = False):
    """Authentic SE Portland Craftsman weathered red/clinker running-bond brick."""
    n = 256
    rows = 12
    cols = 4
    y, x = np.mgrid[0:n, 0:n].astype(np.float32)
    v = y / n
    u = x / n

    row_i = np.floor(v * rows).astype(int)
    row_f = (v * rows) - row_i
    u_shift = (u * cols + 0.5 * (row_i % 2)) % cols
    col_i = np.floor(u_shift).astype(int)
    col_f = u_shift - col_i

    mortar_h = (row_f < 0.11) | (row_f > 0.94)
    mortar_v = (col_f < 0.045) | (col_f > 0.975)
    mortar = mortar_h | mortar_v

    # Per-brick color variation (warm terracotta red, oxide crimson, occasional Portland clinker charcoal-brown)
    rng = np.random.default_rng(seed)
    brick_r = rng.uniform(0.42, 0.62, (rows, cols))
    brick_g = rng.uniform(0.14, 0.23, (rows, cols))
    brick_b = rng.uniform(0.10, 0.17, (rows, cols))
    if dark_clinker:
        clink = rng.random((rows, cols)) < 0.24
        brick_r[clink] *= 0.58
        brick_g[clink] *= 0.56
        brick_b[clink] *= 0.62

    noise_hi = _fbm_tile(n, seed + 7)
    noise_lo = _fbm_tile(n, seed + 21)

    r = brick_r[row_i % rows, col_i % cols] * (0.84 + 0.30 * noise_hi)
    g = brick_g[row_i % rows, col_i % cols] * (0.84 + 0.30 * noise_hi)
    b = brick_b[row_i % rows, col_i % cols] * (0.84 + 0.30 * noise_hi)

    # Subtle PNW damp soot / moss weathering streaks
    soot = np.clip((noise_lo - 0.58) * 1.4, 0.0, 0.42)
    r *= (1.0 - soot * 0.65)
    g *= (1.0 - soot * 0.48)
    b *= (1.0 - soot * 0.55)

    # Warm lime-sand Portland mortar
    mr = 0.56 + 0.14 * noise_hi
    mg = 0.53 + 0.14 * noise_hi
    mb = 0.48 + 0.13 * noise_hi
    r = np.where(mortar, mr, r)
    g = np.where(mortar, mg, g)
    b = np.where(mortar, mb, b)

    alb = np.ones((n, n, 4), dtype=np.float32)
    alb[:, :, 0] = np.clip(r, 0.0, 1.0)
    alb[:, :, 1] = np.clip(g, 0.0, 1.0)
    alb[:, :, 2] = np.clip(b, 0.0, 1.0)

    height = np.where(mortar, 0.20 + 0.10 * noise_hi, 0.78 + 0.22 * noise_hi)
    return alb, _normal_from_height(height, 2.8)


def tex_concrete_weathered(seed: int = 207, moss: float = 0.16):
    n = 256
    f1 = _fbm_tile(n, seed)
    f2 = _fbm_tile(n, seed + 13)
    base = 0.44 + 0.18 * f1 + 0.06 * f2
    moss_m = np.clip((f2 - 0.58) * 2.2, 0.0, 1.0) * moss
    alb = np.ones((n, n, 4), dtype=np.float32)
    alb[:, :, 0] = np.clip(base * (1.0 - 0.45 * moss_m), 0.0, 1.0)
    alb[:, :, 1] = np.clip(base * (1.0 - 0.15 * moss_m) + 0.06 * moss_m, 0.0, 1.0)
    alb[:, :, 2] = np.clip(base * 0.96 * (1.0 - 0.55 * moss_m), 0.0, 1.0)
    return alb, _normal_from_height(f1 * 0.7 + f2 * 0.3, 1.8)


def tex_terracotta_flue(seed: int = 311):
    n = 256
    y = np.linspace(0.0, 1.0, n, dtype=np.float32)[:, None]
    f1 = _fbm_tile(n, seed)
    soot_top = np.clip((y - 0.62) * 2.4, 0.0, 0.72)
    alb = np.ones((n, n, 4), dtype=np.float32)
    alb[:, :, 0] = np.clip((0.68 + 0.14 * f1) * (1.0 - soot_top * 0.75), 0.0, 1.0)
    alb[:, :, 1] = np.clip((0.33 + 0.10 * f1) * (1.0 - soot_top * 0.78), 0.0, 1.0)
    alb[:, :, 2] = np.clip((0.18 + 0.07 * f1) * (1.0 - soot_top * 0.76), 0.0, 1.0)
    return alb, _normal_from_height(f1, 1.2)


def tex_painted_aluminum_gutter(seed: int = 409):
    """Satin dark architectural bronze-pewter aluminum with vertical corrugation & rain streaks."""
    n = 256
    x = np.linspace(0.0, 1.0, n, dtype=np.float32)[None, :]
    f1 = _fbm_tile(n, seed)
    # Subtle vertical corrugated ribs + rain grime streaks
    ribs = 0.5 + 0.5 * np.sin(x * math.pi * 24.0)
    streaks = np.repeat(np.mean(f1, axis=0, keepdims=True), n, axis=0)
    val = 0.24 + 0.055 * ribs + 0.045 * streaks + 0.025 * f1
    alb = np.ones((n, n, 4), dtype=np.float32)
    alb[:, :, 0] = np.clip(val * 1.00, 0.0, 1.0)
    alb[:, :, 1] = np.clip(val * 1.02, 0.0, 1.0)
    alb[:, :, 2] = np.clip(val * 1.05, 0.0, 1.0)
    h = 0.65 * ribs + 0.35 * f1
    return alb, _normal_from_height(h, 1.6)


def tex_galvanized_steel(seed: int = 433):
    n = 128
    f1 = _fbm_tile(n, seed)
    base = 0.54 + 0.16 * f1
    alb = np.ones((n, n, 4), dtype=np.float32)
    alb[:, :, 0] = base * 0.98
    alb[:, :, 1] = base * 1.00
    alb[:, :, 2] = np.clip(base * 1.03, 0.0, 1.0)
    return alb, _normal_from_height(f1, 1.1)


def tex_craftsman_trim_wood(seed: int = 521):
    """Warm cream-ivory painted Craftsman timber with subtle vertical wood grain."""
    n = 256
    f1 = _fbm_tile(n, seed)
    grain = np.repeat(np.mean(f1, axis=0, keepdims=True), n, axis=0) * 0.65 + f1 * 0.35
    alb = np.ones((n, n, 4), dtype=np.float32)
    alb[:, :, 0] = np.clip(0.84 + 0.09 * grain, 0.0, 1.0)
    alb[:, :, 1] = np.clip(0.80 + 0.09 * grain, 0.0, 1.0)
    alb[:, :, 2] = np.clip(0.71 + 0.08 * grain, 0.0, 1.0)
    return alb, _normal_from_height(grain, 1.3)


def tex_roof_shingle(seed: int = 617):
    """Dark Portland charcoal-slate architectural composition roof shingles."""
    n = 256
    rows = 10
    cols = 6
    y, x = np.mgrid[0:n, 0:n].astype(np.float32)
    v = y / n
    u = x / n
    ri = np.floor(v * rows).astype(int)
    rf = (v * rows) - ri
    us = (u * cols + 0.5 * (ri % 2)) % cols
    ci = np.floor(us).astype(int)
    cf = us - ci

    rng = np.random.default_rng(seed)
    tab_val = rng.uniform(0.14, 0.24, (rows, cols))
    f1 = _fbm_tile(n, seed + 5)
    seam = (rf < 0.09) | (cf < 0.04)
    val = tab_val[ri % rows, ci % cols] * (0.78 + 0.40 * f1) * (0.72 + 0.28 * rf)
    val = np.where(seam, val * 0.48, val)

    alb = np.ones((n, n, 4), dtype=np.float32)
    alb[:, :, 0] = np.clip(val * 0.96, 0.0, 1.0)
    alb[:, :, 1] = np.clip(val * 1.00, 0.0, 1.0)
    alb[:, :, 2] = np.clip(val * 1.06, 0.0, 1.0)
    h = np.where(seam, 0.15, 0.55 + 0.30 * rf + 0.15 * f1)
    return alb, _normal_from_height(h, 2.5)


# =============================================================================
# GODOT-SPACE BMESH BUILDER (x=right, y=up, z=front -> Blender (x, -z, y))
# =============================================================================

def _reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def _g2b(p) -> Vector:
    return Vector((float(p[0]), -float(p[2]), float(p[1])))


class ArchBuilder:
    def __init__(self, name: str):
        self.name = name
        self.bm = bmesh.new()
        self.uv_layer = self.bm.loops.layers.uv.verify()

    def _assign_box_uvs(self, face, scale: float = 1.0):
        n = face.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for lp in face.loops:
            co = lp.vert.co
            if az >= ax and az >= ay:
                lp[self.uv_layer].uv = (co.x * scale, co.y * scale)
            elif ax >= ay:
                lp[self.uv_layer].uv = (co.y * scale, co.z * scale)
            else:
                lp[self.uv_layer].uv = (co.x * scale, co.z * scale)

    def add_quad(self, p0, p1, p2, p3, mat_idx: int, uv_scale: float = 1.0):
        vs = [self.bm.verts.new(_g2b(p)) for p in (p0, p1, p2, p3)]
        try:
            f = self.bm.faces.new(vs)
        except ValueError:
            return None
        f.material_index = mat_idx
        f.smooth = False
        f.normal_update()
        self._assign_box_uvs(f, uv_scale)
        return f

    def add_tri(self, p0, p1, p2, mat_idx: int, uv_scale: float = 1.0):
        vs = [self.bm.verts.new(_g2b(p)) for p in (p0, p1, p2)]
        try:
            f = self.bm.faces.new(vs)
        except ValueError:
            return None
        f.material_index = mat_idx
        f.smooth = False
        f.normal_update()
        self._assign_box_uvs(f, uv_scale)
        return f

    def add_box(self, center, size, mat_idx: int, uv_scale: float = 1.0,
                skip_bot: bool = False, skip_top: bool = False):
        cx, cy, cz = center
        hx, hy, hz = size[0] * 0.5, size[1] * 0.5, size[2] * 0.5
        self.add_frustum((cx, cy - hy, cz), (size[0], size[2]),
                         (cx, cy + hy, cz), (size[0], size[2]),
                         mat_idx, uv_scale=uv_scale, cap_bot=not skip_bot, cap_top=not skip_top)

    def add_frustum(self, bot_c, bot_sz, top_c, top_sz, mat_idx: int,
                    uv_scale: float = 1.0, cap_bot: bool = True, cap_top: bool = True):
        bx, by, bz = bot_c
        tx, ty, tz = top_c
        bhx, bhz = bot_sz[0] * 0.5, bot_sz[1] * 0.5
        thx, thz = top_sz[0] * 0.5, top_sz[1] * 0.5
        bpts = [
            (bx - bhx, by, bz + bhz),
            (bx + bhx, by, bz + bhz),
            (bx + bhx, by, bz - bhz),
            (bx - bhx, by, bz - bhz),
        ]
        tpts = [
            (tx - thx, ty, tz + thz),
            (tx + thx, ty, tz + thz),
            (tx + thx, ty, tz - thz),
            (tx - thx, ty, tz - thz),
        ]
        bv = [self.bm.verts.new(_g2b(p)) for p in bpts]
        tv = [self.bm.verts.new(_g2b(p)) for p in tpts]
        for i in range(4):
            ni = (i + 1) % 4
            f = self.bm.faces.new((bv[i], bv[ni], tv[ni], tv[i]))
            f.material_index = mat_idx
            f.smooth = False
            f.normal_update()
            self._assign_box_uvs(f, uv_scale)
        if cap_top:
            f = self.bm.faces.new((tv[0], tv[1], tv[2], tv[3]))
            f.material_index = mat_idx
            f.smooth = False
            f.normal_update()
            self._assign_box_uvs(f, uv_scale)
        if cap_bot:
            f = self.bm.faces.new((bv[3], bv[2], bv[1], bv[0]))
            f.material_index = mat_idx
            f.smooth = False
            f.normal_update()
            self._assign_box_uvs(f, uv_scale)

    def add_hollow_flue(self, cx: float, y0: float, y1: float, cz: float,
                        outer: float, wall: float, mat_idx: int, uv_scale: float = 2.5):
        """Crisp square terracotta flue tile with recessed hollow top rim."""
        ho = outer * 0.5
        hi = max(0.02, ho - wall)
        y_in = y1 - 0.14
        # Outer 4 sides + top rim + inner 4 walls + dark recessed floor
        op0 = [(cx - ho, y0, cz + ho), (cx + ho, y0, cz + ho), (cx + ho, y0, cz - ho), (cx - ho, y0, cz - ho)]
        op1 = [(cx - ho, y1, cz + ho), (cx + ho, y1, cz + ho), (cx + ho, y1, cz - ho), (cx - ho, y1, cz - ho)]
        ip1 = [(cx - hi, y1, cz + hi), (cx + hi, y1, cz + hi), (cx + hi, y1, cz - hi), (cx - hi, y1, cz - hi)]
        ip0 = [(cx - hi, y_in, cz + hi), (cx + hi, y_in, cz + hi), (cx + hi, y_in, cz - hi), (cx - hi, y_in, cz - hi)]
        ov0 = [self.bm.verts.new(_g2b(p)) for p in op0]
        ov1 = [self.bm.verts.new(_g2b(p)) for p in op1]
        iv1 = [self.bm.verts.new(_g2b(p)) for p in ip1]
        iv0 = [self.bm.verts.new(_g2b(p)) for p in ip0]
        for i in range(4):
            ni = (i + 1) % 4
            for quad in (
                (ov0[i], ov0[ni], ov1[ni], ov1[i]),
                (ov1[i], ov1[ni], iv1[ni], iv1[i]),
                (iv1[i], iv1[ni], iv0[ni], iv0[i]),
            ):
                f = self.bm.faces.new(quad)
                f.material_index = mat_idx
                f.smooth = False
                f.normal_update()
                self._assign_box_uvs(f, uv_scale)
        f_bot = self.bm.faces.new((iv0[0], iv0[1], iv0[2], iv0[3]))
        f_bot.material_index = mat_idx
        f_bot.normal_update()
        self._assign_box_uvs(f_bot, uv_scale)

    def add_rect_sweep(self, points, widths_x, depths_z, mat_idx: int,
                       uv_scale: float = 1.6, cap_start: bool = True, cap_end: bool = True):
        """Sweep a rectangular section along points in the YZ plane (for gutters/downspout elbows)."""
        rings = []
        n = len(points)
        for i, p in enumerate(points):
            p_prev = points[max(0, i - 1)]
            p_next = points[min(n - 1, i + 1)]
            # Tangent in YZ plane
            ty = p_next[1] - p_prev[1]
            tz = p_next[2] - p_prev[2]
            tl = max(math.hypot(ty, tz), 1e-6)
            ty /= tl
            tz /= tl
            # In-plane perpendicular normal in YZ: (+tz, -ty)
            ny, nz = tz, -ty
            hx = widths_x[i] * 0.5
            hz = depths_z[i] * 0.5
            cx, cy, cz = p
            ring_pts = [
                (cx - hx, cy + ny * hz, cz + nz * hz),
                (cx + hx, cy + ny * hz, cz + nz * hz),
                (cx + hx, cy - ny * hz, cz - nz * hz),
                (cx - hx, cy - ny * hz, cz - nz * hz),
            ]
            rings.append([self.bm.verts.new(_g2b(q)) for q in ring_pts])
        for s in range(n - 1):
            r0, r1 = rings[s], rings[s + 1]
            for k in range(4):
                nk = (k + 1) % 4
                f = self.bm.faces.new((r0[k], r0[nk], r1[nk], r1[k]))
                f.material_index = mat_idx
                f.smooth = False
                f.normal_update()
                self._assign_box_uvs(f, uv_scale)
        if cap_start:
            r0 = rings[0]
            f = self.bm.faces.new((r0[3], r0[2], r0[1], r0[0]))
            f.material_index = mat_idx
            f.normal_update()
            self._assign_box_uvs(f, uv_scale)
        if cap_end:
            rn = rings[-1]
            f = self.bm.faces.new((rn[0], rn[1], rn[2], rn[3]))
            f.material_index = mat_idx
            f.normal_update()
            self._assign_box_uvs(f, uv_scale)

    def add_extruded_x_profile(self, x0: float, x1: float, yz_poly, mat_idx: int, uv_scale: float = 1.6):
        """Extrude a closed 2D polygon in (y, z) along Godot X from x0 to x1."""
        r0 = [self.bm.verts.new(_g2b((x0, y, z))) for (y, z) in yz_poly]
        r1 = [self.bm.verts.new(_g2b((x1, y, z))) for (y, z) in yz_poly]
        m = len(yz_poly)
        for i in range(m):
            ni = (i + 1) % m
            f = self.bm.faces.new((r0[i], r1[i], r1[ni], r0[ni]))
            f.material_index = mat_idx
            f.smooth = False
            f.normal_update()
            self._assign_box_uvs(f, uv_scale)
        f0 = self.bm.faces.new(tuple(reversed(r0)))
        f1 = self.bm.faces.new(tuple(r1))
        for fc in (f0, f1):
            fc.material_index = mat_idx
            fc.normal_update()
            self._assign_box_uvs(fc, uv_scale)

    def add_beam_between(self, p0, p1, w: float, h: float, mat_idx: int, uv_scale: float = 1.2):
        """Sloped timber brace/beam connecting p0 to p1 in Godot space."""
        v0 = Vector(p0)
        v1 = Vector(p1)
        d = v1 - v0
        L = d.length
        if L < 1e-4:
            return
        fwd = d / L
        up_ref = Vector((0.0, 1.0, 0.0)) if abs(fwd.y) < 0.92 else Vector((0.0, 0.0, 1.0))
        right = fwd.cross(up_ref).normalized()
        up = right.cross(fwd).normalized()
        hw, hh = w * 0.5, h * 0.5
        r0 = [self.bm.verts.new(_g2b(v0 + right * sx * hw + up * sy * hh))
              for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        r1 = [self.bm.verts.new(_g2b(v1 + right * sx * hw + up * sy * hh))
              for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        for i in range(4):
            ni = (i + 1) % 4
            f = self.bm.faces.new((r0[i], r0[ni], r1[ni], r1[i]))
            f.material_index = mat_idx
            f.normal_update()
            self._assign_box_uvs(f, uv_scale)
        for fc in (self.bm.faces.new((r0[3], r0[2], r0[1], r0[0])),
                   self.bm.faces.new((r1[0], r1[1], r1[2], r1[3]))):
            fc.material_index = mat_idx
            fc.normal_update()
            self._assign_box_uvs(fc, uv_scale)

    def export_glb(self, out_path: Path, materials: list):
        bm = self.bm
        bmesh.ops.triangulate(bm, faces=bm.faces[:])
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        # Ground strictly to min_z == 0.000 in Blender (= min_y == 0.000 in Godot!)
        min_z = min(v.co.z for v in bm.verts)
        if abs(min_z) > 1e-7:
            for v in bm.verts:
                v.co.z -= min_z

        me = bpy.data.meshes.new(self.name)
        bm.to_mesh(me)
        bm.free()
        for m in materials:
            me.materials.append(m)

        ob = bpy.data.objects.new(self.name, me)
        bpy.context.scene.collection.objects.link(ob)
        bpy.ops.object.select_all(action="DESELECT")
        ob.select_set(True)
        bpy.context.view_layer.objects.active = ob

        out_path.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.export_scene.gltf(
            filepath=str(out_path),
            export_format="GLB",
            use_selection=True,
            export_apply=True,
            export_yup=True,
            export_materials="EXPORT",
            export_normals=True,
            export_texcoords=True,
            export_animations=False,
        )


# =============================================================================
# 1. PORTLAND RED-BRICK CRAFTSMAN CHIMNEY STACK (v12_arch_chimney.glb)
#    Centered in X/Z, min_y = 0.000 (lower 0.90m embeds cleanly into sloped roofs)
#    Total height = 2.62m, shaft 0.78 x 0.62m, 2-step corbeled crown, concrete cap,
#    twin hollow terracotta clay flue tiles + galvanized spark-arrestor cap
# =============================================================================

def build_chimney(out_path: Path):
    _reset_scene()
    b_alb, b_nrm = tex_portland_red_brick(seed=109, dark_clinker=True)
    c_alb, c_nrm = tex_concrete_weathered(seed=207, moss=0.14)
    t_alb, t_nrm = tex_terracotta_flue(seed=311)

    mats = [
        _make_pbr_mat("V12_Portland_RedBrick", b_alb, b_nrm, roughness=0.86, metallic=0.0),
        _make_pbr_mat("V12_ConcreteCap_Flashing", c_alb, c_nrm, roughness=0.76, metallic=0.08),
        _make_pbr_mat("V12_Terracotta_Flue", t_alb, t_nrm, roughness=0.70, metallic=0.0),
    ]

    b = ArchBuilder("V12_Arch_Chimney")
    # Main red-brick shaft (y = 0.00 .. 2.04) — lower 0.90m seats seamlessly into sloped roofs
    b.add_box((0.0, 1.02, 0.0), (0.78, 2.04, 0.62), mat_idx=0, uv_scale=1.15)
    # Stepped lead/concrete roof flashing apron collar around mid-lower shaft (y = 0.84 .. 0.98)
    b.add_frustum((0.0, 0.84, 0.0), (0.90, 0.74), (0.0, 0.98, 0.0), (0.81, 0.65),
                  mat_idx=1, uv_scale=1.4, cap_bot=False, cap_top=True)
    # Decorative Portland Craftsman soldier-course brick belt halfway up stack (y = 1.60 .. 1.69)
    b.add_box((0.0, 1.645, 0.0), (0.83, 0.09, 0.67), mat_idx=0, uv_scale=1.15)
    # Classic Portland Craftsman 2-step corbeled brick crown (y = 2.04 .. 2.24)
    b.add_box((0.0, 2.09, 0.0), (0.86, 0.10, 0.70), mat_idx=0, uv_scale=1.15)
    b.add_box((0.0, 2.19, 0.0), (0.94, 0.10, 0.78), mat_idx=0, uv_scale=1.15)
    # Beveled cast-concrete weather wash cap (y = 2.24 .. 2.34)
    b.add_frustum((0.0, 2.24, 0.0), (0.98, 0.82), (0.0, 2.34, 0.0), (0.90, 0.74),
                  mat_idx=1, uv_scale=1.25)
    # Twin hollow fired-clay terracotta flue tiles (y = 2.32 .. 2.60)
    b.add_hollow_flue(-0.18, 2.32, 2.60, 0.0, outer=0.22, wall=0.032, mat_idx=2, uv_scale=2.2)
    b.add_hollow_flue(+0.18, 2.32, 2.60, 0.0, outer=0.22, wall=0.032, mat_idx=2, uv_scale=2.2)
    # Subtle concrete-grey spark arrestor rain hood over twin flues (y = 2.58 .. 2.74)
    for sx in (-0.31, 0.31):
        for sz in (-0.13, 0.13):
            b.add_box((sx, 2.65, sz), (0.024, 0.14, 0.024), mat_idx=1, uv_scale=2.0, skip_bot=True, skip_top=True)
    b.add_frustum((0.0, 2.71, 0.0), (0.74, 0.36), (0.0, 2.77, 0.0), (0.56, 0.18),
                  mat_idx=1, uv_scale=1.6)

    b.export_glb(out_path, mats)


# =============================================================================
# 2. PAINTED ALUMINUM FASCIA GUTTER & CORRUGATED DOWNSPOUT (v12_arch_gutter_downspout.glb)
#    Wall face lies on z = 0.0 (outward normal +Z); downspout hugs wall at z = +0.055;
#    fascia gutter runs 3.20m along -X at eave y = 4.48..4.60, z = +0.36 (eave overhang);
#    gooseneck S-elbow returns cleanly to wall; 3 steel straps; kickout elbow + splash block at y = 0.000!
# =============================================================================

def build_gutter_downspout(out_path: Path):
    _reset_scene()
    a_alb, a_nrm = tex_painted_aluminum_gutter(seed=409)
    h_alb, h_nrm = tex_galvanized_steel(seed=433)
    s_alb, s_nrm = tex_concrete_weathered(seed=457, moss=0.28)

    mats = [
        _make_pbr_mat("V12_Gutter_PaintedAlum", a_alb, a_nrm, roughness=0.36, metallic=0.40, coat=0.25),
        _make_pbr_mat("V12_Gutter_Hardware", h_alb, h_nrm, roughness=0.38, metallic=0.78),
        _make_pbr_mat("V12_SplashBlock_Concrete", s_alb, s_nrm, roughness=0.88, metallic=0.0),
    ]

    b = ArchBuilder("V12_Arch_Gutter_Downspout")
    # K-style ogee aluminum rain gutter profile along fascia (x = -3.05 .. +0.16, y = 4.46 .. 4.60, z = 0.30 .. 0.44)
    k_profile = [
        (4.46, 0.30),  # back-bottom against fascia
        (4.60, 0.30),  # back-top against fascia
        (4.60, 0.44),  # front lip top
        (4.55, 0.44),  # front ogee upper curve
        (4.51, 0.40),  # front ogee step
        (4.46, 0.39),  # front bottom
    ]
    b.add_extruded_x_profile(-3.05, 0.16, k_profile, mat_idx=0, uv_scale=1.5)

    # 4 hidden-fascia gutter hanger brackets along gutter run
    for hx in (-2.70, -1.80, -0.90, -0.05):
        b.add_box((hx, 4.59, 0.37), (0.045, 0.018, 0.14), mat_idx=1, uv_scale=3.0)

    # Upper gooseneck S-elbow connecting gutter outlet (z=0.35, y=4.46) to wall downspout (z=0.055, y=4.04)
    gooseneck_pts = [
        (0.0, 4.47, 0.35),
        (0.0, 4.35, 0.34),
        (0.0, 4.24, 0.21),
        (0.0, 4.13, 0.08),
        (0.0, 4.02, 0.055),
    ]
    b.add_rect_sweep(gooseneck_pts, [0.084] * 5, [0.068] * 5, mat_idx=0, uv_scale=2.2, cap_start=False, cap_end=False)

    # Main vertical rectangular corrugated downspout hugging the building corner wall (y = 0.24 .. 4.02)
    b.add_box((0.0, 2.13, 0.055), (0.084, 3.78, 0.064), mat_idx=0, uv_scale=2.0, skip_bot=True, skip_top=True)

    # 3 galvanized steel wall-mounting straps with side flange ears touching z = -0.015 (zero wall gap!)
    for sy in (1.05, 2.35, 3.58):
        b.add_box((0.0, sy, 0.058), (0.098, 0.042, 0.074), mat_idx=1, uv_scale=3.0)
        b.add_box((0.0, sy, 0.004), (0.175, 0.038, 0.032), mat_idx=1, uv_scale=3.0)

    # Lower kickout discharge elbow curving out onto splash block (y = 0.24 -> 0.07, z = 0.055 -> 0.28)
    kick_pts = [
        (0.0, 0.25, 0.055),
        (0.0, 0.16, 0.080),
        (0.0, 0.10, 0.175),
        (0.0, 0.085, 0.300),
    ]
    b.add_rect_sweep(kick_pts, [0.084] * 4, [0.066] * 4, mat_idx=0, uv_scale=2.2, cap_start=False, cap_end=True)

    # Mossy precast Portland concrete splash block seated cleanly at min_y = 0.000
    b.add_frustum((0.0, 0.000, 0.44), (0.30, 0.56), (0.0, 0.055, 0.44), (0.24, 0.50),
                  mat_idx=2, uv_scale=2.0)

    b.export_glb(out_path, mats)


# =============================================================================
# 3. PORTLAND CRAFTSMAN PORCH CANOPY (v12_arch_porch_canopy.glb)
#    Back ledger sits at z = 0.00 (embeds to -0.04), extends forward to +Z = 1.82m.
#    Twin red-brick Craftsman piers at x = +/-1.12m (open 1.80m center entry clear of doorways!),
#    tapered painted-wood columns, angled timber knee braces, exposed rafter tails & gabled shingle canopy!
# =============================================================================

def build_porch_canopy(out_path: Path):
    _reset_scene()
    br_alb, br_nrm = tex_portland_red_brick(seed=509, dark_clinker=True)
    wd_alb, wd_nrm = tex_craftsman_trim_wood(seed=521)
    sh_alb, sh_nrm = tex_roof_shingle(seed=617)

    mats = [
        _make_pbr_mat("V12_Craftsman_BrickPier", br_alb, br_nrm, roughness=0.84, metallic=0.0),
        _make_pbr_mat("V12_Craftsman_TrimWood", wd_alb, wd_nrm, roughness=0.52, metallic=0.0),
        _make_pbr_mat("V12_Craftsman_RoofShingle", sh_alb, sh_nrm, roughness=0.80, metallic=0.02),
    ]

    b = ArchBuilder("V12_Arch_Porch_Canopy")
    pier_z = 1.40
    # Twin Craftsman brick piers (y = 0.000 .. 0.94) + beveled cream trim/stone cap + tapered wood columns (0.94 .. 2.42)
    for sx in (-1.12, 1.12):
        # Tapered red-brick Craftsman pier resting cleanly on y = 0.000
        b.add_frustum((sx, 0.000, pier_z), (0.44, 0.44), (sx, 0.92, pier_z), (0.40, 0.40),
                      mat_idx=0, uv_scale=1.25)
        # Beveled pier cap overhang
        b.add_frustum((sx, 0.92, pier_z), (0.48, 0.48), (sx, 0.98, pier_z), (0.44, 0.44),
                      mat_idx=1, uv_scale=1.4)
        # Tapered Craftsman box wood column (0.28 -> 0.20m)
        b.add_frustum((sx, 0.98, pier_z), (0.28, 0.28), (sx, 2.38, pier_z), (0.20, 0.20),
                      mat_idx=1, uv_scale=1.0, cap_bot=False, cap_top=False)
        # Column base & capital necking trim collars
        b.add_box((sx, 1.02, pier_z), (0.31, 0.07, 0.31), mat_idx=1, uv_scale=1.5)
        b.add_box((sx, 2.38, pier_z), (0.26, 0.08, 0.26), mat_idx=1, uv_scale=1.5)
        # Side return header beam from column back into wall (z = -0.04 .. 1.50)
        b.add_box((sx, 2.52, 0.73), (0.18, 0.22, 1.54), mat_idx=1, uv_scale=1.0)
        # Classic Craftsman angled timber knee braces under eave beam (front + side!)
        inward = -1.0 if sx > 0.0 else 1.0
        b.add_beam_between((sx + inward * 0.10, 2.04, pier_z), (sx + inward * 0.44, 2.42, pier_z),
                           0.09, 0.09, mat_idx=1, uv_scale=1.4)
        b.add_beam_between((sx, 2.04, pier_z - 0.10), (sx, 2.42, pier_z - 0.44),
                           0.09, 0.09, mat_idx=1, uv_scale=1.4)

    # Main front horizontal Craftsman architrave beam + wall ledger board
    b.add_box((0.0, 2.52, pier_z), (2.68, 0.22, 0.20), mat_idx=1, uv_scale=1.0)
    b.add_box((0.0, 2.52, 0.01), (2.68, 0.22, 0.10), mat_idx=1, uv_scale=1.0)

    # 5 exposed Craftsman timber rafter tails jutting under front eave fascia (signature Portland bungalow detail!)
    for rx in (-1.20, -0.60, 0.0, 0.60, 1.20):
        b.add_box((rx, 2.66, 0.88), (0.075, 0.11, 1.84), mat_idx=1, uv_scale=1.4)

    # Low-pitched gabled Craftsman porch canopy roof (ridge runs along Z from wall z=-0.04 to front overhang z=1.82!)
    z_back = -0.04
    z_front = 1.82
    x_eave = 1.52
    y_eave = 2.65
    y_ridge = 3.24
    thick = 0.10

    # Left & right sloped roof decks (shingle top + trim soffit underside + fascia edges)
    for side in (-1.0, 1.0):
        # Top shingle surface
        p_b_r = (0.0, y_ridge + thick, z_back)
        p_f_r = (0.0, y_ridge + thick, z_front)
        p_f_e = (side * x_eave, y_eave + thick, z_front)
        p_b_e = (side * x_eave, y_eave + thick, z_back)
        # Bottom soffit surface
        q_b_r = (0.0, y_ridge, z_back)
        q_f_r = (0.0, y_ridge, z_front)
        q_f_e = (side * x_eave, y_eave, z_front)
        q_b_e = (side * x_eave, y_eave, z_back)
        if side > 0.0:
            b.add_quad(p_b_r, p_f_r, p_f_e, p_b_e, mat_idx=2, uv_scale=0.85)  # shingle top
            b.add_quad(q_b_e, q_f_e, q_f_r, q_b_r, mat_idx=1, uv_scale=1.0)   # soffit underside
            b.add_quad(q_f_e, p_f_e, p_b_e, q_b_e, mat_idx=1, uv_scale=1.0)   # side eave fascia
            b.add_quad(q_f_r, p_f_r, p_f_e, q_f_e, mat_idx=1, uv_scale=1.0)   # front bargeboard
            b.add_quad(q_b_e, p_b_e, p_b_r, q_b_r, mat_idx=1, uv_scale=1.0)   # back verge
        else:
            b.add_quad(p_b_e, p_f_e, p_f_r, p_b_r, mat_idx=2, uv_scale=0.85)  # shingle top
            b.add_quad(q_b_r, q_f_r, q_f_e, q_b_e, mat_idx=1, uv_scale=1.0)   # soffit underside
            b.add_quad(q_b_e, p_b_e, p_f_e, q_f_e, mat_idx=1, uv_scale=1.0)   # side eave fascia
            b.add_quad(q_f_e, p_f_e, p_f_r, q_f_r, mat_idx=1, uv_scale=1.0)   # front bargeboard
            b.add_quad(q_b_r, p_b_r, p_b_e, q_b_e, mat_idx=1, uv_scale=1.0)   # back verge

    # Front timber gable pediment triangle & Craftsman king-post truss detail (z = pier_z + 0.08)
    zg = pier_z + 0.08
    b.add_tri((-1.32, y_eave, zg), (1.32, y_eave, zg), (0.0, y_ridge, zg), mat_idx=1, uv_scale=1.0)
    b.add_tri((1.32, y_eave, zg - 0.06), (-1.32, y_eave, zg - 0.06), (0.0, y_ridge, zg - 0.06), mat_idx=1, uv_scale=1.0)
    # Raised Craftsman gable king-post & struts on front pediment
    b.add_box((0.0, 2.94, zg + 0.045), (0.11, 0.50, 0.07), mat_idx=1, uv_scale=1.2)
    b.add_beam_between((0.0, 2.74, zg + 0.045), (-0.58, 2.94, zg + 0.045), 0.075, 0.075, mat_idx=1, uv_scale=1.4)
    b.add_beam_between((0.0, 2.74, zg + 0.045), (+0.58, 2.94, zg + 0.045), 0.075, 0.075, mat_idx=1, uv_scale=1.4)

    b.export_glb(out_path, mats)


# =============================================================================
# GLB VERIFICATION (bounds, min_y == 0.000, tri count, mat count, NON-BLACK PNGs!)
# =============================================================================

def verify_glb(path: Path) -> dict:
    raw = path.read_bytes()
    magic, ver, total_len = struct.unpack_from("<4sII", raw, 0)
    assert magic == b"glTF", f"{path.name}: bad magic {magic}"
    json_len, json_type = struct.unpack_from("<I4s", raw, 12)
    gltf = json.loads(raw[20:20 + json_len].decode("utf-8"))
    bin_off = 20 + json_len
    bin_len, bin_type = struct.unpack_from("<I4s", raw, bin_off)
    bin_data = raw[bin_off + 8:bin_off + 8 + bin_len]

    tris = 0
    lo = np.array([1e9, 1e9, 1e9], dtype=np.float64)
    hi = np.array([-1e9, -1e9, -1e9], dtype=np.float64)
    for node in gltf.get("nodes", []):
        if "mesh" not in node:
            continue
        t = np.array(node.get("translation", [0.0, 0.0, 0.0]), dtype=np.float64)
        for prim in gltf["meshes"][node["mesh"]]["primitives"]:
            acc = gltf["accessors"][prim["attributes"]["POSITION"]]
            lo = np.minimum(lo, t + np.array(acc["min"], dtype=np.float64))
            hi = np.maximum(hi, t + np.array(acc["max"], dtype=np.float64))
            if "indices" in prim:
                tris += gltf["accessors"][prim["indices"]]["count"] // 3
            else:
                tris += acc["count"] // 3

    mats = [m.get("name", "") for m in gltf.get("materials", [])]
    images = gltf.get("images", [])
    img_stats = []

    # Verify every embedded PNG in the binary chunk is non-black by loading it back through Blender
    tmp_dir = Path(tempfile.mkdtemp(prefix="v12_verify_"))
    try:
        for idx, im_meta in enumerate(images):
            bv = gltf["bufferViews"][im_meta["bufferView"]]
            off = bv.get("byteOffset", 0)
            length = bv["byteLength"]
            blob = bin_data[off:off + length]
            assert blob[:8] == b"\x89PNG\r\n\x1a\n", f"{path.name}: image {idx} is not valid PNG"
            fp = tmp_dir / f"img_{idx}.png"
            fp.write_bytes(blob)
            bim = bpy.data.images.load(str(fp))
            w, h = bim.size[0], bim.size[1]
            px = np.empty(w * h * 4, dtype=np.float32)
            bim.pixels.foreach_get(px)
            bpy.data.images.remove(bim)
            rgb = px.reshape((h, w, 4))[:, :, :3]
            mean_v = float(rgb.mean())
            std_v = float(rgb.std())
            img_stats.append((im_meta.get("name", f"img_{idx}"), w, h, mean_v, std_v))
            if mean_v < 0.04 or std_v < 0.005:
                raise RuntimeError(f"{path.name}: BLACK/FLAT image {im_meta.get('name')} mean={mean_v:.4f} std={std_v:.4f}")
            fp.unlink(missing_ok=True)
    finally:
        try:
            tmp_dir.rmdir()
        except OSError:
            pass

    if abs(lo[1]) > 5e-4:
        raise RuntimeError(f"{path.name}: min_y={lo[1]:.6f} (must be 0.000!)")
    if tris > MAX_TRIS:
        raise RuntimeError(f"{path.name}: tris={tris} exceeds limit {MAX_TRIS}!")
    if len(mats) > MAX_MATS:
        raise RuntimeError(f"{path.name}: materials={len(mats)} exceeds limit {MAX_MATS}!")
    if len(img_stats) == 0:
        raise RuntimeError(f"{path.name}: zero embedded textures!")

    return {
        "name": path.name,
        "bytes": path.stat().st_size,
        "tris": tris,
        "mats": mats,
        "min": lo.tolist(),
        "max": hi.tolist(),
        "size": (hi - lo).tolist(),
        "images": img_stats,
    }


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    jobs = [
        ("v12_arch_chimney.glb", build_chimney),
        ("v12_arch_gutter_downspout.glb", build_gutter_downspout),
        ("v12_arch_porch_canopy.glb", build_porch_canopy),
    ]
    print("\n=== V12-A3 PORTLAND ARCHITECTURAL DETAILS BUILD ===")
    for fname, fn in jobs:
        out_p = OUT_DIR / fname
        fn(out_p)
        info = verify_glb(out_p)
        sx, sy, sz = info["size"]
        print(
            f"  OK {info['name']:32s} | {info['bytes']:>8,} B | {info['tris']:>4d} tris | "
            f"{len(info['mats'])} mats | {sx:.2f}x{sy:.2f}x{sz:.2f} m | min_y={info['min'][1]:+.6f}"
        )
        for im_name, w, h, mv, sv in info["images"]:
            print(f"      tex {im_name:34s} {w}x{h}  mean={mv:.3f}  std={sv:.3f}")
    print("=== ALL 3 V12 ARCHITECTURAL GLBs VERIFIED CLEAN ===\n")


if __name__ == "__main__":
    main()
