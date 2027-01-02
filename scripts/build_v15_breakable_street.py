#!/usr/bin/env python3
"""
V15-B3: falling trees, sheared hydrant and breakaway STOP sign for world_destruction_and_fire.gd

Exports godot_sim/assets_v4/v15_falling_tree_kit.glb with seven root nodes, all standing on y = 0 at the origin:
    Tree_Stump_Jagged         0.65 m   mossy flared butt, V-notch of torn heartwood
    Falling_Conifer_Whole     8.50 m   Douglas fir, cut above the root flare, splintered butt
    Falling_Deciduous_Whole   7.20 m   bigleaf maple, the same
    Bucked_Log_Segment        1.60 m   lies along X
    Hydrant_Flange_Broken              riser stub, torn flange, snapped bolts
    Hydrant_Barrel_Flying              body, bonnet, three nozzles, chains
    Breakaway_StopSign                 bent U-channel post, octagon (faces -Z in Godot), concrete plug

The two trees reuse the botanical builder and leaf/bark maps of build_v10_hero_trees.py, so a tree that falls is the
tree that stood there. Every texture goes through a PNG in /tmp/v15b3_build before it is packed.

Run:
    /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 \
        --python scripts/build_v15_breakable_street.py
"""

import json
import math
import random
import shutil
import struct
import sys
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import build_v10_hero_trees as v10  # noqa: E402

OUT = ROOT / "godot_sim" / "assets_v4" / "v15_falling_tree_kit.glb"
V10_TEX = ROOT / "godot_sim" / "textures" / "v10_trees"
TMP = Path("/tmp/v15b3_build")
SIZE = 1024
TRI_BUDGET = 12000
CUT_Z = 0.60            # height of the break in the full-size v10 trees (metres)


# ============================================================================== textures

def save_png(name, arr):
    path = TMP / f"v15b3_{name}.png"
    v10._save_png(arr.astype(np.float32), path, has_alpha=arr.shape[2] == 4)
    return path


def brighten(path):
    """Bark and needles are dark (peak 70-150). Store them stretched to full range and hand the gain back as the base
    colour factor: same colour on screen, finer steps in the shadows."""
    img = bpy.data.images.load(str(path))
    img.colorspace_settings.name = "Non-Color"
    w, h = img.size
    px = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(px)
    bpy.data.images.remove(img)
    px = px.reshape(h, w, 4)
    rgb = px[..., :3]
    lin = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    gain = 0.85 / float(lin.max())
    lin = lin * gain
    px[..., :3] = np.where(lin <= 0.0031308, lin * 12.92, 1.055 * np.maximum(lin, 1e-9) ** (1 / 2.4) - 0.055)
    v10._save_png(np.flipud(px), path)
    return 1.0 / gain


def packed(path, data=False):
    img = bpy.data.images.load(str(path), check_existing=True)
    if data:
        img.colorspace_settings.name = "Non-Color"
    if not img.packed_file:
        img.pack()
    return img


def lerp3(a, b, t):
    return np.asarray(a, np.float32) * (1.0 - t[..., None]) + np.asarray(b, np.float32) * t[..., None]


def heartwood_maps():
    """Left half: torn grain running along V. Right half: growth rings for a sawn end."""
    rng = np.random.default_rng(77)
    fine = v10._tile_noise(SIZE, 256, 6, rng) * 0.6 + v10._tile_noise(SIZE, 90, 3, rng) * 0.4
    broad = v10._tile_fbm(SIZE, 6, 3, 4, rng)
    y, x = np.mgrid[0:SIZE, 0:SIZE].astype(np.float32) / SIZE
    grain_h = fine * 0.75 + broad * 0.25
    grain = lerp3((0.62, 0.42, 0.23), (0.96, 0.82, 0.58), np.clip(grain_h * 1.35 - 0.12, 0, 1))
    u, v = (x - 0.75) * 4.0, (y - 0.5) * 2.0
    r = np.sqrt(u * u + v * v) + (broad - 0.5) * 0.10
    a = np.arctan2(v, u)
    ring = 0.5 + 0.5 * np.sin(r * 88.0)
    check = np.clip(1.0 - np.abs(np.sin(a * 3.5 + broad * 2.0)) * 26.0 * np.clip(r, 0.05, 1), 0, 1) * (r < 0.8)
    end_h = ring * 0.5 + fine * 0.2 - check
    end = lerp3((0.70, 0.47, 0.26), (0.95, 0.80, 0.55), np.clip(ring * 0.55 + (1.0 - r) * 0.15 + fine * 0.3, 0, 1))
    end = lerp3(end, (0.25, 0.15, 0.08), np.clip(check, 0, 1) * 0.8)
    left = (x < 0.5)
    alb = np.where(left[..., None], grain, end)
    h = np.where(left, grain_h, end_h)
    return save_png("heartwood_albedo", alb), save_png("heartwood_normal", v10._height_to_normal(h, 5.0))


# Street-iron atlas: a 4 x 4 grid. The STOP face takes the top-left 2 x 2, the rest are plain swatches.
CELLS = {"red": (2, 0), "yellow": (3, 0), "rust": (2, 1), "galv": (3, 1), "concrete": (0, 2), "alum": (1, 2),
         "bolt": (2, 2), "chrome": (3, 2)}


def _seg(px, py, ax, ay, bx, by):
    t = np.clip(((px - ax) * (bx - ax) + (py - ay) * (by - ay)) / max((bx - ax) ** 2 + (by - ay) ** 2, 1e-9), 0, 1)
    return np.hypot(px - ax - t * (bx - ax), py - ay - t * (by - ay))


def _polyline(px, py, pts):
    d = np.full_like(px, 9.0)
    for p, q in zip(pts, pts[1:]):
        d = np.minimum(d, _seg(px, py, *p, *q))
    return d


def stop_face(n):
    """R1-1: red octagon, white border, white legend. y runs down; coordinates -1..1."""
    y, x = np.mgrid[0:n, 0:n].astype(np.float32)
    x, y = (x + 0.5) / n * 2 - 1, (y + 0.5) / n * 2 - 1
    octo = np.maximum(np.maximum(np.abs(x), np.abs(y)), (np.abs(x) + np.abs(y)) / math.sqrt(2.0))
    arc = lambda cx, cy, rx, ry, a0, a1: [(cx + rx * math.cos(math.radians(a)), cy + ry * math.sin(math.radians(a)))
                                          for a in np.linspace(a0, a1, 14)]
    top, bot, w = -0.31, 0.31, 0.155
    glyphs = [
        arc(-0.57, top + w, 0.125, w, -20, -270) + arc(-0.57, bot - w, 0.125, w, -90, 160),
        [(-0.35, top), (-0.03, top)], [(-0.19, top), (-0.19, bot)],
        arc(0.19, top + 0.14, 0.125, 0.14, 180, 360) + arc(0.19, bot - 0.14, 0.125, 0.14, 0, 180) + [(0.065, top + 0.14)],
        [(0.45, bot), (0.45, top), (0.56, top)] + arc(0.56, top + 0.165, 0.135, 0.165, -90, 90) + [(0.45, top + 0.33)],
    ]
    d = np.full_like(x, 9.0)
    for g in glyphs:
        d = np.minimum(d, _polyline(x, y, g))
    aa = 2.0 / n
    white = np.clip((0.050 - d) / aa + 0.5, 0, 1)
    white = np.maximum(white, np.clip((octo - 0.915) / aa, 0, 1) * np.clip((0.972 - octo) / aa, 0, 1))
    return lerp3((0.74, 0.035, 0.05), (0.97, 0.97, 0.95), white), white


def iron_maps():
    rng = np.random.default_rng(1909)
    fbm = v10._tile_fbm(SIZE, 24, 24, 5, rng)
    fine = v10._tile_noise(SIZE, 340, 340, rng)
    scr = v10._tile_noise(SIZE, 300, 14, rng)
    alb = np.zeros((SIZE, SIZE, 3), np.float32)
    rough = np.full((SIZE, SIZE), 0.6, np.float32)
    metal = np.zeros((SIZE, SIZE), np.float32)
    h = fbm * 0.35 + fine * 0.15
    c = SIZE // 4
    chip = np.clip((fbm - 0.63) * 22.0, 0, 1)
    rust = lerp3((0.20, 0.085, 0.04), (0.50, 0.24, 0.10), np.clip(fbm * 1.5 - 0.25 + fine * 0.2, 0, 1))

    def cell(name):
        cx, cy = CELLS[name]
        return np.s_[cy * c:(cy + 1) * c, cx * c:(cx + 1) * c]

    for name, paint in (("red", (0.72, 0.045, 0.03)), ("yellow", (0.95, 0.70, 0.05))):
        s = cell(name)
        body = np.asarray(paint, np.float32) * (0.82 + 0.3 * fbm[s])[..., None]
        alb[s] = lerp3(body, (0.24, 0.10, 0.05), chip[s] * 0.9)
        rough[s] = 0.42 + 0.45 * chip[s] + 0.1 * fine[s]
        h[s] -= chip[s] * 0.35
    s = cell("rust")
    alb[s], rough[s], metal[s] = rust[s], 0.88, 0.25
    h[s] = fbm[s] * 1.0 + fine[s] * 0.4
    s = cell("galv")
    alb[s] = lerp3((0.50, 0.53, 0.55), (0.78, 0.80, 0.82), np.clip(np.round(fbm[s] * 9) / 9 * 1.5 - 0.25, 0, 1))
    rough[s], metal[s] = 0.42, 0.75
    s = cell("concrete")
    alb[s] = lerp3((0.42, 0.41, 0.39), (0.72, 0.71, 0.68), np.clip(fbm[s] * 1.3 - 0.2 + fine[s] * 0.35, 0, 1))
    rough[s] = 0.93
    h[s] = fbm[s] * 1.1 + fine[s] * 0.7
    s = cell("alum")
    alb[s] = lerp3((0.62, 0.63, 0.64), (0.84, 0.85, 0.86), scr[s])
    rough[s], metal[s] = 0.38, 0.8
    s = cell("bolt")
    alb[s] = lerp3((0.16, 0.14, 0.13), (0.62, 0.60, 0.57), np.clip(scr[s] * 1.3 - 0.3, 0, 1))      # bright torn metal
    rough[s], metal[s] = 0.45, 0.8
    s = cell("chrome")
    alb[s] = lerp3((0.55, 0.56, 0.57), (0.90, 0.90, 0.91), fbm[s])
    rough[s], metal[s] = 0.28, 0.9
    face, white = stop_face(2 * c)
    dirt = np.clip(fbm[:2 * c, :2 * c] - 0.55, 0, 1) * 0.5
    alb[:2 * c, :2 * c] = lerp3(face, (0.25, 0.22, 0.18), dirt)
    rough[:2 * c, :2 * c] = 0.34
    h[:2 * c, :2 * c] = 0.1 * fine[:2 * c, :2 * c]
    orm = np.stack([np.ones_like(rough), rough, metal], -1)
    return (save_png("iron_albedo", alb), save_png("iron_normal", v10._height_to_normal(h, 3.0)), save_png("iron_orm", orm))


# ============================================================================== materials

def material(name, alb, nor, rough=None, orm=None, clip=False, roughness=0.85, tint=1.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    b = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(b.outputs["BSDF"], out.inputs["Surface"])
    b.inputs["Roughness"].default_value = roughness

    def tex(path, data):
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = packed(path, data)
        return t
    a = tex(alb, False)
    if tint < 1.0:                                  # Mix/Multiply by a constant exports as baseColorFactor
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type, mix.blend_type = "RGBA", "MULTIPLY"
        mix.inputs[0].default_value = 1.0
        mix.inputs[7].default_value = (tint, tint, tint, 1.0)
        nt.links.new(a.outputs["Color"], mix.inputs[6])
        nt.links.new(mix.outputs[2], b.inputs["Base Color"])
    else:
        nt.links.new(a.outputs["Color"], b.inputs["Base Color"])
    if clip:                                        # alpha > cutoff exports as glTF MASK
        gt = nt.nodes.new("ShaderNodeMath")
        gt.operation = "GREATER_THAN"
        gt.inputs[1].default_value = 0.42
        nt.links.new(a.outputs["Alpha"], gt.inputs[0])
        nt.links.new(gt.outputs[0], b.inputs["Alpha"])
    m.use_backface_culling = not clip
    nm = nt.nodes.new("ShaderNodeNormalMap")
    nt.links.new(tex(nor, True).outputs["Color"], nm.inputs["Color"])
    nt.links.new(nm.outputs["Normal"], b.inputs["Normal"])
    if orm:
        sep = nt.nodes.new("ShaderNodeSeparateColor")
        nt.links.new(tex(orm, True).outputs["Color"], sep.inputs["Color"])
        nt.links.new(sep.outputs["Green"], b.inputs["Roughness"])
        nt.links.new(sep.outputs["Blue"], b.inputs["Metallic"])
    elif rough:
        nt.links.new(tex(rough, True).outputs["Color"], b.inputs["Roughness"])
    return m


# ============================================================================== mesh helpers

class Builder:
    def __init__(self):
        self.bm = bmesh.new()
        self.uv = self.bm.loops.layers.uv.new("UVMap")

    def face(self, verts, uvs, mat, smooth=True):
        try:
            f = self.bm.faces.new(verts)
        except ValueError:
            return
        f.material_index = mat
        f.smooth = smooth
        for lp, uv in zip(f.loops, uvs):
            lp[self.uv].uv = uv

    def rings(self, rings, uv_of, mat, close=True, smooth=True):
        """Skin a list of equal-length vertex rings. uv_of(i, k) gives the UV of ring i, vertex k."""
        for i in range(len(rings) - 1):
            n = len(rings[i])
            for k in range(n if close else n - 1):
                q = (k + 1) % n
                self.face((rings[i][k], rings[i][q], rings[i + 1][q], rings[i + 1][k]),
                          (uv_of(i, k), uv_of(i, k + 1), uv_of(i + 1, k + 1), uv_of(i + 1, k)), mat, smooth)

    def finish(self, name, mats, weld=False):
        if weld:
            bmesh.ops.remove_doubles(self.bm, verts=self.bm.verts, dist=1e-5)
        bmesh.ops.triangulate(self.bm, faces=self.bm.faces)
        low = min(v.co.z for v in self.bm.verts)
        for v in self.bm.verts:
            v.co.z -= low
        me = bpy.data.meshes.new(name)
        self.bm.to_mesh(me)
        self.bm.free()
        for m in mats:
            me.materials.append(m)
        ob = bpy.data.objects.new(name, me)
        bpy.context.scene.collection.objects.link(ob)
        return ob


def swatch(name, u, v):
    """0..1 inside one atlas cell, kept off its edges."""
    cx, cy = CELLS[name]
    fu, fv = 0.06 + 0.88 * (u % 1.0001), 0.06 + 0.88 * (v % 1.0001)
    return ((cx + fu) / 4.0, 1.0 - (cy + 1 - fv) / 4.0)


def lathe(b, profile, seg, frame, cell, smooth=True):
    """profile: (radius, height) pairs. frame maps local (x, y, height) to the model."""
    rings = [[b.bm.verts.new(frame @ Vector((max(r, 1e-4) * math.cos(math.tau * k / seg),
                                             max(r, 1e-4) * math.sin(math.tau * k / seg), h))) for k in range(seg)]
             for r, h in profile]
    top = max(h for _, h in profile) - min(h for _, h in profile) + 1e-5
    base = min(h for _, h in profile)
    b.rings(rings, lambda i, k: swatch(cell, k / seg, (profile[i][1] - base) / top), 0, smooth=smooth)


def box(b, frame, size, cell):
    hx, hy, hz = (s * 0.5 for s in size)
    v = [b.bm.verts.new(frame @ Vector((x, y, z))) for x in (-hx, hx) for y in (-hy, hy) for z in (-hz, hz)]
    for q in ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)):
        b.face([v[i] for i in q], [swatch(cell, *c) for c in ((0, 0), (1, 0), (1, 1), (0, 1))], 0, False)


def torn_wood(b, rng, centre, radius, seg, up, notch, spike, mat, edge=None):
    """Torn end grain facing `up` (+1 or -1). `edge` reuses an existing outer ring. Returns the outer ring."""
    phase = rng.uniform(0, math.tau)
    jag = [rng.random() for _ in range(seg)]

    def height(k, f):
        a = math.tau * k / seg
        vee = abs(math.cos(a - phase)) * f                # low along one diameter, high on both lips
        return notch * vee + spike * (jag[k % seg] - 0.35) * (0.45 + 0.55 * f)
    rings = []
    for f in (1.0, 0.72, 0.38):
        if f == 1.0 and edge is not None:
            for k, v in enumerate(edge):
                v.co.z = centre.z + up * height(k, 1.0)
            rings.append(edge)
            continue
        rings.append([b.bm.verts.new(centre + Vector((math.cos(math.tau * k / seg) * radius * f, math.sin(math.tau * k / seg) * radius * f,
                                                      up * (height(k, f) + rng.uniform(-0.25, 0.35) * spike)))) for k in range(seg)])
    mid = b.bm.verts.new(centre + Vector((0, 0, -up * 0.02)))
    order = (lambda q: q) if up > 0 else (lambda q: q[::-1])
    grain = lambda k, f: (0.02 + 0.46 * (k / seg), 0.1 + 0.8 * f)
    for i, (f0, f1) in enumerate(((1.0, 0.72), (0.72, 0.38))):
        for k in range(seg):
            q = (k + 1) % seg
            b.face(order((rings[i][k], rings[i][q], rings[i + 1][q], rings[i + 1][k])),
                   order((grain(k, f0), grain(k + 1, f0), grain(k + 1, f1), grain(k, f1))), mat, False)
    for k in range(seg):
        b.face(order((rings[2][k], rings[2][(k + 1) % seg], mid)), order((grain(k, 0.38), grain(k + 1, 0.38), (0.25, 0.1))), mat, False)
    # Slivers the break pulled out of the other half
    for _ in range(13):
        a, rr = rng.uniform(0, math.tau), radius * math.sqrt(rng.uniform(0.05, 0.85))
        at = centre + Vector((math.cos(a) * rr, math.sin(a) * rr, up * (notch * 0.3 - 0.03)))
        tall, wide = rng.uniform(0.7, 2.0) * spike + notch * 0.5, radius * rng.uniform(0.06, 0.15)
        side = Vector((-math.sin(a), math.cos(a), 0))
        out = Vector((math.cos(a), math.sin(a), 0))
        base = [b.bm.verts.new(at + side * wide), b.bm.verts.new(at - side * wide), b.bm.verts.new(at + out * wide * 0.7)]
        tip = b.bm.verts.new(at + Vector((rng.uniform(-0.03, 0.03), rng.uniform(-0.03, 0.03), up * tall)))
        u = rng.uniform(0.02, 0.4)
        for i in range(3):
            tri = (base[i], base[(i + 1) % 3], tip)
            b.face(order(tri), order(((u, 0.1), (u + 0.06, 0.1), (u + 0.03, 0.9))), mat, False)
    return rings[0]


# ============================================================================== parts

def stump(mats):
    rng = random.Random(41)
    b = Builder()
    seg = 24
    rings = []
    # Root flare with buttress lobes, easing into the round trunk
    for z, r, lobe in ((0.0, 0.46, 0.22), (0.07, 0.41, 0.17), (0.17, 0.35, 0.09), (0.30, 0.315, 0.05), (0.48, 0.295, 0.02)):
        ring = []
        for k in range(seg):
            a = math.tau * k / seg
            f = 1.0 + lobe * (max(0.0, math.cos(a * 5 + 0.6)) ** 1.5) + 0.02 * math.sin(a * 11)
            ring.append(b.bm.verts.new((math.cos(a) * r * f, math.sin(a) * r * f, z)))
        rings.append(ring)
    b.rings(rings, lambda i, k: (k / seg * 2.0, rings[i][0].co.z * 0.9), 0)
    torn_wood(b, rng, Vector((0, 0, 0.46)), 0.295, seg, 1, 0.14, 0.10, 1, rings[-1])
    low, high = 0.0, max(v.co.z for v in b.bm.verts)
    for v in b.bm.verts:
        v.co.z = (v.co.z - low) * 0.65 / (high - low)
    return b.finish("Tree_Stump_Jagged", mats)


def whole_tree(name, builder, tex, height, trunk_r, mats, seed):
    """A v10 hero tree, severed at CUT_Z and given a torn butt."""
    before = set(bpy.data.objects)
    builder(tex)
    ob = (set(bpy.data.objects) - before).pop()
    me = ob.data
    bm = bmesh.new()
    bm.from_mesh(me)
    bark = [f for f in bm.faces if f.material_index == 0]
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.material_index == 1 and min(v.co.z for v in f.verts) < CUT_Z + 0.25], context="FACES")
    geom = set(bark)
    for f in bark:
        geom.update(f.verts, f.edges)
    bmesh.ops.bisect_plane(bm, geom=list(geom), plane_co=(0, 0, CUT_Z), plane_no=(0, 0, 1), clear_inner=True)
    cut = [v for v in bm.verts if abs(v.co.z - CUT_Z) < 1e-4]
    mid = sum((v.co for v in cut), Vector()) / len(cut)
    bm.to_mesh(me)
    bm.free()
    b = Builder()
    lip = torn_wood(b, random.Random(seed), mid, trunk_r, 14, -1, 0.10, 0.16, 0)
    sleeve = [b.bm.verts.new((v.co.x * 0.985 + mid.x * 0.015, v.co.y * 0.985 + mid.y * 0.015, CUT_Z + 0.04)) for v in lip]
    b.rings([lip, sleeve], lambda i, k: (0.02 + 0.46 * k / 14, 0.2 + 0.3 * i), 0, smooth=False)
    low = min(v.co.z for v in b.bm.verts)
    butt = b.finish(name + "_butt", [mats[2]])
    butt.data.transform(Matrix.Translation((0, 0, low)))
    col = butt.data.color_attributes.new(name="Color", type="BYTE_COLOR", domain="CORNER")
    for d in col.data:
        d.color = (1.0, 1.0, 1.0, 1.0)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.select_all(action="DESELECT")
    butt.select_set(True)
    ob.select_set(True)
    bpy.ops.object.join()
    me = ob.data
    zs = [v.co.z for v in me.vertices]
    s = height / (max(zs) - min(zs))
    me.transform(Matrix.Scale(s, 4) @ Matrix.Translation((-mid.x, -mid.y, -min(zs))))
    ob.name = name
    me.name = name
    return ob


def log(mats):
    rng = random.Random(9)
    b = Builder()
    seg, L, R = 16, 1.6, 0.20
    wob = [rng.uniform(-0.03, 0.03) for _ in range(seg)]
    rings = []
    for i, x in enumerate((-L / 2, -L / 2 + 0.03, -0.2, 0.3, L / 2 - 0.03, L / 2)):
        rr = R * (0.955 if i in (0, 5) else 1.0) * (1.04 - 0.05 * i / 5)
        rings.append([b.bm.verts.new((x, math.cos(math.tau * k / seg) * rr * (1 + wob[k]), math.sin(math.tau * k / seg) * rr * (1 + wob[k])))
                      for k in range(seg)])
    b.rings(rings, lambda i, k: (k / seg * 1.5, rings[i][0].co.x * 0.7), 0)
    for ring, flip in ((rings[0], True), (rings[-1], False)):
        c = b.bm.verts.new((ring[0].co.x, 0, 0))
        edge = [b.bm.verts.new(v.co) for v in ring]
        for k in range(seg):
            q = (k + 1) % seg
            uv = lambda j: (0.75 + 0.235 * math.cos(math.tau * j / seg), 0.5 + 0.47 * math.sin(math.tau * j / seg))
            vs, us = (edge[k], edge[q], c), (uv(k), uv(q), (0.75, 0.5))
            b.face(vs[::-1] if flip else vs, us[::-1] if flip else us, 1, False)
    # Two limb stubs
    for x, a in ((-0.35, 1.0), (0.42, 2.5)):
        out = Vector((0.15, math.cos(a), math.sin(a))).normalized()
        side = out.cross(Vector((1, 0, 0))).normalized()
        fwd = out.cross(side)
        rr = [[b.bm.verts.new(Vector((x, 0, 0)) + out * d + (side * math.cos(math.tau * k / 6) + fwd * math.sin(math.tau * k / 6)) * w)
               for k in range(6)] for d, w in ((0.16, 0.05), (0.27, 0.036))]
        b.rings(rr, lambda i, k: (k / 6 * 0.4, i * 0.1), 0)
        b.face(rr[1], [(0.1 + 0.05 * math.cos(k), 0.5 + 0.05 * math.sin(k)) for k in range(6)], 1, False)
    bmesh.ops.recalc_face_normals(b.bm, faces=b.bm.faces)
    return b.finish("Bucked_Log_Segment", mats)


I4 = Matrix.Identity(4)


def flange(mats):
    rng = random.Random(3)
    b = Builder()
    seg = 24
    # Concrete collar, riser barrel, lower flange torn open on one side
    lathe(b, [(0.0, 0.0), (0.27, 0.0), (0.26, 0.035), (0.15, 0.05), (0.10, 0.052)], seg, I4, "concrete", False)
    prof = [(0.105, 0.03), (0.105, 0.085), (0.168, 0.09), (0.170, 0.118), (0.150, 0.122), (0.082, 0.118), (0.080, 0.02), (0.0, 0.02)]
    rings = []
    for i, (r, h) in enumerate(prof):
        ring = []
        for k in range(seg):
            a = math.tau * k / seg
            lip = 0.0
            rr = max(r, 1e-4)
            if i in (2, 3, 4):
                if k in (5, 6, 7):
                    rr = 0.118 + 0.02 * rng.random()                      # bite broken out of the flange
                lip = rng.uniform(-0.006, 0.012) + (0.022 if k in (4, 8) else 0.0)
            elif i == 5:
                lip = rng.uniform(-0.008, 0.045)                          # jagged tear of the barrel wall
            ring.append(b.bm.verts.new((math.cos(a) * rr, math.sin(a) * rr, h + lip)))
        rings.append(ring)
    cells = ["rust", "rust", "rust", "bolt", "bolt", "rust", "rust"]
    for i in range(len(prof) - 1):
        b.rings(rings[i:i + 2], lambda j, k, c=cells[i]: swatch(c, k / seg, j * 0.9 + 0.05), 0, smooth=False)
    for k in range(8):
        a = math.tau * (k + 0.5) / 8
        if 1.1 < a < 2.1:
            continue
        lean = Matrix.Rotation(rng.uniform(-0.35, 0.35), 4, "X") @ Matrix.Rotation(rng.uniform(-0.35, 0.35), 4, "Y")
        fr = Matrix.Translation((math.cos(a) * 0.137, math.sin(a) * 0.137, 0.115)) @ lean
        lathe(b, [(0.0115, 0.0), (0.010, rng.uniform(0.02, 0.05)), (0.0, rng.uniform(0.035, 0.055))], 6, fr, "bolt", False)
        lathe(b, [(0.019, -0.045), (0.019, -0.025), (0.0, -0.025)], 6, fr, "rust", False)
    for s in range(6):                                                     # operating-rod stub and cracked plates
        fr = Matrix.Translation((0.20 * math.cos(s * 1.1 + 2), 0.20 * math.sin(s * 1.1 + 2), 0.052)) @ Matrix.Rotation(s, 4, "Z") @ Matrix.Rotation(0.2, 4, "X")
        box(b, fr, (0.05 + 0.02 * (s % 3), 0.035, 0.014), "rust" if s % 2 else "concrete")
    lathe(b, [(0.014, 0.02), (0.014, 0.13), (0.0, 0.15)], 8, I4, "bolt", False)
    return b.finish("Hydrant_Flange_Broken", mats)


def hydrant(mats):
    b = Builder()
    seg = 20
    lathe(b, [(0.0, 0.0), (0.168, 0.0), (0.170, 0.028), (0.120, 0.034), (0.112, 0.06), (0.110, 0.40), (0.122, 0.43), (0.130, 0.52), (0.122, 0.60),
              (0.158, 0.61), (0.158, 0.645)], seg, I4, "red")
    lathe(b, [(0.158, 0.645), (0.150, 0.655), (0.140, 0.70), (0.112, 0.755), (0.066, 0.79), (0.036, 0.80), (0.034, 0.825), (0.0, 0.825)], seg, I4, "yellow")
    lathe(b, [(0.024, 0.82), (0.021, 0.875), (0.0, 0.88)], 5, I4, "chrome", False)
    for k in range(8):
        a = math.tau * (k + 0.5) / 8
        lathe(b, [(0.014, 0.60), (0.014, 0.665), (0.0, 0.667)], 6, Matrix.Translation((math.cos(a) * 0.144, math.sin(a) * 0.144, 0)), "bolt", False)
    box(b, Matrix.Translation((0, 0.006, 0.0)), (0.10, 0.05, 0.02), "bolt")
    # Two hose nozzles on the sides and the pumper nozzle to the street
    for ang, r, z, out in ((0.0, 0.052, 0.50, 0.215), (math.pi, 0.052, 0.50, 0.215), (math.pi / 2, 0.082, 0.47, 0.220)):
        fr = Matrix.Translation((0, 0, z)) @ Matrix.Rotation(ang, 4, "Z") @ Matrix.Rotation(math.pi / 2, 4, "Y")
        lathe(b, [(r * 0.95, 0.09), (r * 0.95, 0.145), (r * 1.14, 0.15), (r * 1.14, 0.165)], 12, fr, "red")
        lathe(b, [(r * 1.14, 0.165), (r * 1.22, 0.168), (r * 1.22, out - 0.018), (r * 1.0, out - 0.006), (0.0, out - 0.004)], 12, fr, "yellow")
        lathe(b, [(0.020, out - 0.006), (0.017, out + 0.022), (0.0, out + 0.024)], 5, fr, "chrome", False)
        # Cap chain: links hang from under the cap to the barrel, each turned a quarter from the last
        a = fr @ Vector((r * 1.1, 0.0, out - 0.03))
        c = Matrix.Rotation(ang, 4, "Z") @ Vector((0.108, 0.05, z - 0.17))
        n = 5
        pts = [a.lerp(c, t / n) + Vector((0, 0, -0.10 * 4 * (t / n) * (1 - t / n))) for t in range(n + 1)]
        for i in range(n):
            ax = (pts[i + 1] - pts[i])
            rot = ax.to_track_quat("X", "Z").to_matrix().to_4x4() @ Matrix.Rotation(math.pi / 2 * (i % 2), 4, "X")
            m = Matrix.Translation((pts[i] + pts[i + 1]) * 0.5) @ rot
            hl, hw, w = ax.length * 0.62, 0.011, 0.0035
            loop = [(hl, 0), (hl * 0.55, 1), (-hl * 0.55, 1), (-hl, 0), (-hl * 0.55, -1), (hl * 0.55, -1)]
            rr = [[b.bm.verts.new(m @ Vector((x + w * sx, y * hw * (1 + 0.3 * sy), w * sz))) for sx, sy, sz in ((0, 1, 0), (0, 0, 1), (0, -1, -0.6))]
                  for x, y in loop]
            b.rings(rr + [rr[0]], lambda j, k: swatch("chrome", (j % 7) / 7, k / 3), 0)
    return b.finish("Hydrant_Barrel_Flying", mats)


def stop_sign(mats):
    b = Builder()
    rng = random.Random(8)
    # Concrete plug torn out of the sidewalk with the post
    seg = 9
    rings = []
    for z, r in ((0.0, 0.07), (0.05, 0.125), (0.17, 0.135), (0.21, 0.10)):
        rings.append([b.bm.verts.new((math.cos(math.tau * k / seg) * r * rng.uniform(0.82, 1.15), math.sin(math.tau * k / seg) * r * rng.uniform(0.82, 1.15),
                                      z + rng.uniform(0, 0.02))) for k in range(seg)])
    b.rings(rings, lambda i, k: swatch("concrete", k / seg, i / 3.01), 0, smooth=False)
    for ring, flip in ((rings[0], True), (rings[-1], False)):
        vs = ring[::-1] if flip else ring
        b.face(vs, [swatch("concrete", 0.5 + 0.45 * math.cos(math.tau * k / seg), 0.5 + 0.45 * math.sin(math.tau * k / seg)) for k in range(seg)], 0, False)

    # U-channel: open outline, skinned front and back. The post kinks where the bumper caught it.
    def bend(z):
        return 0.30 * max(0.0, z - 0.55) ** 1.25 * 0.35 - 0.05 * max(0.0, 0.55 - z)
    outline = [(-0.040, -0.016), (-0.022, -0.016), (-0.014, 0.014), (0.014, 0.014), (0.022, -0.016), (0.040, -0.016)]
    zs = (0.12, 0.40, 0.52, 0.60, 0.72, 1.05, 1.45, 1.85, 2.05, 2.25, 2.42, 2.57)
    for side, flip in ((0.0, False), (-0.004, True)):
        rr = [[b.bm.verts.new((x, y + side + bend(z), z)) for x, y in (outline[::-1] if flip else outline)] for z in zs]
        b.rings(rr, lambda i, k: swatch("galv", k / 5.01, zs[i] / 2.63), 0, close=False, smooth=False)
    # Octagon, face to +Y (Godot -Z): a warped fan, one corner folded back
    cz, R = 2.25, 0.381 / math.cos(math.pi / 8)

    def plate(front):
        y0 = 0.022 if front else 0.018
        grid = []
        for f in (0.0, 0.5, 1.0):
            ring = []
            for k in range(8 if f else 1):
                a = math.tau * (k + 0.5) / 8
                x, z = math.cos(a) * R * f, math.sin(a) * R * f
                fold = -1.7 * max(0.0, (x * 0.9 + z * 0.43) - 0.30) ** 1.3 + 0.10 * x * x - 0.16 * max(0.0, -x - 0.2)
                ring.append((b.bm.verts.new((x, y0 + fold + bend(cz + z), cz + z)), x, z))
            grid.append(ring)

        def uv(x, z):
            if not front:
                return swatch("alum", x / 0.84 + 0.5, z / 0.84 + 0.5)
            # Seen from +Y the sign's right is -X
            u, v = -x / 0.762 * 0.992 + 0.5, z / 0.762 * 0.992 + 0.5
            return (min(max(u, 0.002), 0.998) * 0.5, 0.5 + min(max(v, 0.002), 0.998) * 0.5)

        def add(tri):
            vs, us = [t[0] for t in tri], [uv(t[1], t[2]) for t in tri]
            b.face(vs[::-1] if front else vs, us[::-1] if front else us, 0, True)
        for k in range(8):
            q = (k + 1) % 8
            # (x, z) counter-clockwise faces -Y; the front is reversed
            add((grid[0][0], grid[1][k], grid[1][q]))
            add((grid[1][k], grid[2][k], grid[2][q], grid[1][q]))
    plate(True)
    plate(False)
    for z in (2.08, 2.42):
        lathe(b, [(0.013, 0.0), (0.012, 0.010), (0.0, 0.012)], 6, Matrix.Translation((0, 0.022 + bend(z), z)) @ Matrix.Rotation(-math.pi / 2, 4, "X"), "chrome", False)
    return b.finish("Breakaway_StopSign", mats)


# ============================================================================== export and checks

def verify(path):
    raw = path.read_bytes()
    n = struct.unpack("<I", raw[12:16])[0]
    doc = json.loads(raw[20:20 + n])
    blob = raw[20 + n + 8:]
    ok, total = True, 0
    for node in doc["nodes"]:
        mesh = doc["meshes"][node["mesh"]]
        acc = [doc["accessors"][p["attributes"]["POSITION"]] for p in mesh["primitives"]]
        tris = sum(doc["accessors"][p["indices"]]["count"] // 3 for p in mesh["primitives"])
        lo = [min(a["min"][i] for a in acc) for i in range(3)]
        hi = [max(a["max"][i] for a in acc) for i in range(3)]
        total += tris
        ok &= abs(lo[1]) < 5e-4 and not any(k in node for k in ("translation", "rotation", "scale"))
        print("  %-26s %5d tris  min_y=%.3f  size %.2f x %.2f x %.2f  %s" % (node["name"], tris, lo[1] + 0.0, *(hi[i] - lo[i] for i in range(3)),
              [doc["materials"][p["material"]]["name"] for p in mesh["primitives"]]))
    for i, im in enumerate(doc["images"]):
        v = doc["bufferViews"][im["bufferView"]]
        f = TMP / f"v15b3_check_{i}.png"
        f.write_bytes(blob[v.get("byteOffset", 0):v.get("byteOffset", 0) + v["byteLength"]])
        img = bpy.data.images.load(str(f))
        img.colorspace_settings.name = "Non-Color"
        px = np.empty(len(img.pixels), np.float32)
        img.pixels.foreach_get(px)
        top = int(round(float(px.reshape(-1, 4)[:, :3].max()) * 255))
        ok &= top >= 200 and im["mimeType"] == "image/png"
        print("  %-34s %s %dx%d  max RGB %d" % (im["name"], im["mimeType"], *img.size, top))
    print("  alpha modes:", {m["name"]: m.get("alphaMode", "OPAQUE") for m in doc["materials"]})
    print("  TOTAL %d tris of %d, %.2f MB" % (total, TRI_BUDGET, len(raw) / 1e6))
    if not ok or total > TRI_BUDGET:
        raise SystemExit("v15_falling_tree_kit.glb failed its checks")


def main():
    shutil.rmtree(TMP, ignore_errors=True)
    TMP.mkdir(parents=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    t, tint = {}, {}
    for stem in ("douglas_fir_bark", "douglas_fir_foliage", "bigleaf_maple_bark", "bigleaf_maple_foliage"):
        t[stem] = []
        for kind in ("albedo", "normal", "roughness"):
            dst = TMP / f"v15b3_{stem}_{kind}.png"
            shutil.copyfile(V10_TEX / f"{stem}_{kind}.png", dst)
            t[stem].append(dst)
        tint[stem] = brighten(t[stem][0])
    wood = material("V15_Heartwood", *heartwood_maps(), roughness=0.88)
    iron = material("V15_StreetIron", *iron_maps()[:2], orm=TMP / "v15b3_iron_orm.png")
    fir = material("V15_Bark_Fir", *t["douglas_fir_bark"][:2], rough=t["douglas_fir_bark"][2], tint=tint["douglas_fir_bark"])
    needles = material("V15_Needles", *t["douglas_fir_foliage"][:2], clip=True, roughness=0.78, tint=tint["douglas_fir_foliage"])
    maple = material("V15_Bark_Maple", *t["bigleaf_maple_bark"][:2], rough=t["bigleaf_maple_bark"][2], tint=tint["bigleaf_maple_bark"])
    leaves = material("V15_Leaves", *t["bigleaf_maple_foliage"][:2], clip=True, roughness=0.76, tint=tint["bigleaf_maple_foliage"])

    # Borrow the v10 builders: no scene wipe, no export, our packed materials
    v10._clear_scene = lambda: None
    v10._export_glb = lambda _ob, p: p.write_bytes(b"")
    v10.OUT_ASSETS = TMP
    v10._make_pbr_material = lambda name, *_a, **_k: (fir if "Conifer" in name else maple) if "Bark" in name else (needles if "Needles" in name else leaves)

    obs = [stump([fir, wood]),
           whole_tree("Falling_Conifer_Whole", v10._build_douglas_fir, t, 8.5, 0.285, (fir, needles, wood), 5),
           whole_tree("Falling_Deciduous_Whole", v10._build_bigleaf_maple, t, 7.2, 0.305, (maple, leaves, wood), 6),
           log([maple, wood]), flange([iron]), hydrant([iron]), stop_sign([iron])]
    bpy.ops.object.select_all(action="DESELECT")
    for o in obs:
        o.select_set(True)
    bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", use_selection=True, export_apply=True, export_yup=True, export_normals=True,
                              export_tangents=True, export_materials="EXPORT", export_vertex_color="ACTIVE", export_image_format="AUTO")
    print("\nV15-B3 falling tree kit:", OUT)
    verify(OUT)
    shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    main()
