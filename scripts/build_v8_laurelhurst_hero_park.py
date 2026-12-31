#!/usr/bin/env python3
"""
V8 Laurelhurst Park hero botanicals, pond & historic lamps (Blender 5.3 -> Godot 4.8).

Run:
  /Applications/Blender.app/Contents/MacOS/Blender --background \
      --python scripts/build_v8_laurelhurst_hero_park.py

Writes (new files only):
  godot_sim/textures/park_*.png
  godot_sim/assets_v4/park_*.glb            (7 assets, min_z = 0.000)
  godot_sim/data/laurelhurst_park_hero.json (pond + instance placement)

Coordinates: Blender (bx East, by North, bz NAVD88 m) -> Godot (gx = bx, gy = bz, gz = -by).

Instance rows: [gx, gy, gz, yaw, scale, ground_offset]
  gy            exact USGS 3DEP DEM elevation (pond water level for lily pads / ducks)
  ground_offset rendered terrain height minus gy. The V4 terrain mesh is deliberately drawn ~0.16 m
                under the DEM, so the runtime adds this to seat props on the visible ground.
Duck rows append: [half_length, half_width, period_s, phase] for the figure-8 swim path.
"""

import json
import math
import random
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Vector, noise
from mathutils.bvhtree import BVHTree
from mathutils.geometry import delaunay_2d_cdt

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from geo_utils import DEMSampler, LocalProjection, point_in_poly_xy  # noqa: E402

DATA = ROOT / "data"
OUT_GLB = ROOT / "godot_sim" / "assets_v4"
OUT_TEX = ROOT / "godot_sim" / "textures"
OUT_JSON = ROOT / "godot_sim" / "data" / "laurelhurst_park_hero.json"

PARK_WAY_ID = 39415016       # OSM leisure=park "Laurelhurst Park"
POND_REL_ID = 18161265       # OSM natural=water multipolygon (tagged name="Firwood Lake")
CHAVEZ_X = -36.03
CHAVEZ_CLEAR = 9.5
LILY_FREEBOARD = 0.02        # keeps pads from z-fighting the water plane
TERRAIN_VISUAL_DROP = -0.16  # fallback when the terrain GLB is unavailable

# data/osm_fma9.json was fetched with `way["natural"="water"]` only, so the pond (a multipolygon
# RELATION) is absent from it. These are its verbatim OSM rings (lat, lon), read from Overpass
# 2026-12-31 (ODbL, (c) OpenStreetMap contributors). A copy in the cached file takes precedence.
POND_OUTER_LL = [
    (45.5209322, -122.6254678), (45.5210378, -122.6251143), (45.5211502, -122.6246953),
    (45.5212367, -122.6244551), (45.5213093, -122.6242842), (45.5216539, -122.6239658),
    (45.5217777, -122.6237261), (45.5218217, -122.6237027), (45.5218619, -122.6237385),
    (45.5218317, -122.6239508), (45.5218373, -122.6241254), (45.5217157, -122.6247473),
    (45.5216589, -122.6249775), (45.5216377, -122.6251339), (45.5216238, -122.6253605),
    (45.5216689, -122.6254893), (45.5216503, -122.6255296), (45.5216161, -122.6255724),
    (45.5215660, -122.6255909), (45.5214810, -122.6255429), (45.5214419, -122.6255541),
    (45.5214055, -122.6255831), (45.5213416, -122.6256645), (45.5213192, -122.6257311),
    (45.5213079, -122.6258101), (45.5212797, -122.6259052), (45.5212499, -122.6260076),
    (45.5212362, -122.6261369), (45.5211771, -122.6262493), (45.5211126, -122.6262617),
    (45.5209907, -122.6262298), (45.5209022, -122.6260901), (45.5208946, -122.6258970),
    (45.5208946, -122.6257682),
]
POND_ISLAND_LL = [
    (45.5212275, -122.6255763), (45.5212439, -122.6255397), (45.5212638, -122.6255067),
    (45.5212909, -122.6254818), (45.5213180, -122.6254645), (45.5213543, -122.6254604),
    (45.5213813, -122.6254615), (45.5214006, -122.6254523), (45.5214155, -122.6254147),
    (45.5214241, -122.6253751), (45.5214248, -122.6253324), (45.5214148, -122.6252968),
    (45.5213970, -122.6252673), (45.5213635, -122.6252490), (45.5213336, -122.6252450),
    (45.5213058, -122.6252511), (45.5212781, -122.6252836), (45.5212524, -122.6253253),
    (45.5212225, -122.6253832), (45.5211997, -122.6254401), (45.5211848, -122.6254960),
    (45.5211770, -122.6255539), (45.5211812, -122.6255773), (45.5211905, -122.6255895),
    (45.5212069, -122.6255926),
]


# =====================================================================================
# 1. TEXTURES (numpy leaf rasteriser, 2x supersampled, colour bled under alpha)
# =====================================================================================
SS = 2


def _smooth(x):
    x = np.clip(x, 0.0, 1.0)
    return x * x * (3.0 - 2.0 * x)


class Canvas:
    """Premultiplied RGBA canvas. Origin bottom-left, coordinates in final-resolution pixels."""

    def __init__(self, w, h):
        self.w, self.h = w, h
        self.px = np.zeros((h * SS, w * SS, 4), dtype=np.float32)

    def leaf(self, x, y, ang, length, half_w, c0, c1, shape="lance", rib=0.0, bend=0.0, shade=0.28):
        x, y, L, W = x * SS, y * SS, length * SS, half_w * SS
        H, Wd = self.px.shape[:2]
        reach = L + W + abs(bend) * L + 3
        x0, x1 = max(0, int(x - reach)), min(Wd, int(x + reach) + 1)
        y0, y1 = max(0, int(y - reach)), min(H, int(y + reach) + 1)
        if x0 >= x1 or y0 >= y1:
            return
        gy, gx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
        ca, sa = math.cos(ang), math.sin(ang)
        along = (gx - x) * ca + (gy - y) * sa
        u = along / L
        uc = np.clip(u, 0.0, 1.0)
        v = -(gx - x) * sa + (gy - y) * ca - bend * L * uc * uc
        if shape == "lance":
            prof = 1.75 * np.power(uc, 0.55) * np.power(1.0 - uc, 0.75)
        elif shape == "oval":
            prof = 2.0 * np.sqrt(uc * (1.0 - uc))
        else:  # petal: narrow base, broad round tip
            prof = 1.28 * np.power(uc, 0.8) * np.sqrt(np.clip(1.0 - uc ** 4, 0.0, 1.0))
        hw = W * prof
        a = np.clip(hw - np.abs(v) + 0.5, 0.0, 1.0) * ((u >= 0) & (u <= 1))
        t = np.clip(np.abs(v) / np.maximum(hw, 1e-3), 0.0, 1.0)
        c0, c1 = np.array(c0, np.float32), np.array(c1, np.float32)
        col = c0 + (c1 - c0) * uc[..., None]
        col = col * (1.0 - shade * t * t)[..., None]
        if rib > 0:
            r = np.clip(1.0 - np.abs(v) / (rib * SS), 0.0, 1.0) * (1.0 - uc * 0.6)
            col = col + 0.16 * r[..., None]
        self._over(y0, y1, x0, x1, np.clip(col, 0, 1), a)

    def stroke(self, pts, w0, w1, col):
        n = len(pts) - 1
        for i in range(n):
            (ax, ay), (bx, by) = pts[i], pts[i + 1]
            d = math.hypot(bx - ax, by - ay)
            steps = max(1, int(d))
            for k in range(steps):
                f = k / steps
                g = (i + f) / n
                self.dot(ax + (bx - ax) * f, ay + (by - ay) * f, w0 + (w1 - w0) * g, col)

    def dot(self, x, y, r, col):
        x, y, r = x * SS, y * SS, r * SS
        H, Wd = self.px.shape[:2]
        x0, x1 = max(0, int(x - r - 2)), min(Wd, int(x + r + 3))
        y0, y1 = max(0, int(y - r - 2)), min(H, int(y + r + 3))
        if x0 >= x1 or y0 >= y1:
            return
        gy, gx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
        a = np.clip(r - np.hypot(gx - x, gy - y) + 0.5, 0.0, 1.0)
        self._over(y0, y1, x0, x1, np.broadcast_to(np.array(col, np.float32), a.shape + (3,)), a)

    def _over(self, y0, y1, x0, x1, col, a):
        d = self.px[y0:y1, x0:x1]
        a = a[..., None]
        d[..., :3] = col * a + d[..., :3] * (1.0 - a)
        d[..., 3:] = a + d[..., 3:] * (1.0 - a)

    def finish(self):
        p = self.px.reshape(self.h, SS, self.w, SS, 4).mean(axis=(1, 3))
        a = p[..., 3:4]
        acc, wsum = p[..., :3].copy(), a.copy()
        fill, w = p[..., :3].copy(), a.copy()
        for s in (1, 2, 4, 8, 16, 32, 64):    # push colour outward so mips never show dark halos
            for ax in (0, 1):
                fill = (fill + np.roll(fill, s, ax) + np.roll(fill, -s, ax)) / 3.0
                w = (w + np.roll(w, s, ax) + np.roll(w, -s, ax)) / 3.0
            need = np.clip(1.0 - wsum, 0.0, 1.0)
            acc += fill * need
            wsum += w * need
        rgb = acc / np.maximum(wsum, 1e-5)
        return np.concatenate([np.clip(rgb, 0, 1), a], axis=-1)


def save_png(name, arr, non_color=False):
    h, w = arr.shape[:2]
    if arr.shape[2] == 3:
        arr = np.concatenate([arr, np.ones((h, w, 1), np.float32)], axis=-1)
    img = bpy.data.images.new(name, w, h, alpha=True)
    img.alpha_mode = "STRAIGHT"
    if non_color:
        img.colorspace_settings.name = "Non-Color"
    img.pixels.foreach_set(arr.astype(np.float32).ravel())
    path = OUT_TEX / f"{name}.png"
    img.filepath_raw = str(path)
    img.file_format = "PNG"
    img.save()
    bpy.data.images.remove(img)
    img = bpy.data.images.load(str(path))
    img.name = name
    if non_color:
        img.colorspace_settings.name = "Non-Color"
    return img


def tex_sword_fern():
    rng = random.Random(9)
    c = Canvas(256, 1024)
    cx = 128
    n = 54
    for i in range(n):
        t = i / (n - 1)
        y = 26 + t * 962
        ln = 116 * min(1.0, 0.45 + t * 3.2) * (1.0 - t ** 2.6) + 7
        for side in (-1, 1):
            g = rng.uniform(0.88, 1.12)
            lift = math.radians(12 + 30 * t + rng.uniform(-3, 3))
            ang = lift if side > 0 else math.pi - lift
            c.leaf(cx + side * 2, y + (4 if side > 0 else 0), ang, ln, 7.6 * (1 - 0.35 * t),
                   (0.17 * g, 0.35 * g, 0.10 * g), (0.33 * g, 0.54 * g, 0.17 * g),
                   rib=1.1, bend=0.05 * side)
    c.stroke([(cx, 0), (cx, 1010)], 4.2, 1.2, (0.34, 0.33, 0.13))
    return save_png("park_sword_fern", c.finish())


def tex_rhodo():
    """Atlas: left half = glossy leaf whorl, right half = whorl carrying a full flower truss."""
    rng = random.Random(21)
    c = Canvas(1024, 512)

    def whorl(ox, oy, r):
        for ring, (cnt, rad, dark) in enumerate(((13, 1.0, 0.78), (10, 0.80, 0.95), (7, 0.55, 1.12))):
            for k in range(cnt):
                a = math.tau * (k + 0.5 * ring) / cnt + rng.uniform(-0.12, 0.12)
                g = dark * rng.uniform(0.9, 1.1)
                c.leaf(ox, oy, a, r * rad * rng.uniform(0.92, 1.0), 25 * (0.75 + 0.25 * rad),
                       (0.07 * g, 0.20 * g, 0.075 * g), (0.15 * g, 0.36 * g, 0.12 * g),
                       rib=2.2, bend=rng.uniform(-0.08, 0.08))

    whorl(256, 256, 246)
    whorl(768, 256, 246)
    blooms = []
    for cnt, rad in ((13, 128), (9, 84), (5, 42), (1, 0)):
        for k in range(cnt):
            a = math.tau * (k + rng.random() * 0.4) / cnt
            blooms.append((768 + rad * math.cos(a), 256 + rad * math.sin(a), rad))
    for bx, by, rad in blooms:
        g = 1.04 - 0.16 * rad / 128 + rng.uniform(-0.05, 0.05)
        a0 = rng.uniform(0, math.tau)
        mag = rng.random()
        tip = (0.95 * g, (0.42 + 0.26 * mag) * g, (0.62 + 0.14 * mag) * g)
        base = (0.74 * g, 0.12 * g, 0.36 * g)
        for k in range(5):
            c.leaf(bx, by, a0 + k * math.tau / 5, 44, 21, base, tip, shape="petal", rib=1.4, shade=0.16)
        c.dot(bx, by, 6.0, (0.52, 0.03, 0.24))
        for k in range(6):
            a = a0 + k * math.tau / 6
            c.dot(bx + 13 * math.cos(a), by + 13 * math.sin(a), 1.9, (0.99, 0.88, 0.72))
    return save_png("park_rhodo_bloom", c.finish())


def tex_willow():
    rng = random.Random(33)
    c = Canvas(512, 1024)
    for s in range(12):
        x = 26 + s * 41.5 + rng.uniform(-7, 7)
        end = rng.uniform(0, 330) if s % 3 else rng.uniform(0, 70)
        ph, amp = rng.uniform(0, 6.28), rng.uniform(4, 12)
        pts = []
        y = 1023.0
        while y > end:
            pts.append((x + amp * math.sin(ph + (1023 - y) * 0.006), y))
            y -= 9.5
        c.stroke(pts, 2.3, 0.9, (0.50, 0.46, 0.17))
        for i, (px, py) in enumerate(pts):
            taper = 1.0 - 0.45 * i / max(1, len(pts))
            for side in (-1, 1):
                if rng.random() < 0.10:
                    continue
                g = rng.uniform(0.84, 1.14)
                a = -math.pi / 2 + side * rng.uniform(0.28, 0.72)
                c.leaf(px, py, a, rng.uniform(34, 50) * taper, 4.1,
                       (0.22 * g, 0.32 * g, 0.085 * g), (0.43 * g, 0.49 * g, 0.155 * g),
                       rib=0.8, bend=-0.10 * side)
    return save_png("park_willow_frond", c.finish())


def _fft_noise(n, beta, seed, stretch=(1.0, 1.0)):
    """Seamlessly tiling 1/f noise in 0..1."""
    rs = np.random.RandomState(seed)
    fy = np.fft.fftfreq(n)[:, None] * n * stretch[1]
    fx = np.fft.fftfreq(n)[None, :] * n * stretch[0]
    f = np.sqrt(fx * fx + fy * fy)
    f[0, 0] = 1.0
    spec = np.fft.fft2(rs.randn(n, n)) / f ** beta
    spec[0, 0] = 0
    z = np.real(np.fft.ifft2(spec))
    lo, hi = np.percentile(z, [1, 99])
    return np.clip((z - lo) / (hi - lo), 0, 1).astype(np.float32)


def _normal_map(h, strength):
    dx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * strength
    dy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * strength
    n = np.stack([-dx, -dy, np.ones_like(h)], -1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    return (n * 0.5 + 0.5).astype(np.float32)


def tex_rock_and_bark():
    # Rock albedo is a near-neutral detail layer: basalt / moss tint comes from vertex colour.
    h = 0.6 * _fft_noise(512, 1.5, 4) + 0.4 * _fft_noise(512, 0.8, 5)
    rock = save_png("park_boulder_detail", np.repeat((0.62 + 0.38 * h)[..., None], 3, 2))
    rock_n = save_png("park_boulder_normal", _normal_map(h, 5.0), True)
    b = _fft_noise(512, 1.15, 6, stretch=(1.0, 5.0))   # fissures run along the trunk (v)
    b = _smooth(b * 1.15)
    dark, light = np.array([0.16, 0.13, 0.10]), np.array([0.50, 0.44, 0.35])
    bark = save_png("park_willow_bark", (dark + (light - dark) * b[..., None]).astype(np.float32))
    bark_n = save_png("park_willow_bark_normal", _normal_map(b, 5.0), True)
    return rock, rock_n, bark, bark_n


# =====================================================================================
# 2. MATERIALS & MESH BUILDER
# =====================================================================================
def make_mat(name, color=(1, 1, 1), rough=0.6, metal=0.0, tex=None, normal=None, cutout=False,
             vcol=False, emission=None):
    m = bpy.data.materials.new(name)
    if m.node_tree is None:          # always present from Blender 5 on
        m.use_nodes = True
    nt = m.node_tree
    bs = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    bs.inputs["Base Color"].default_value = (*color, 1.0)
    bs.inputs["Roughness"].default_value = rough
    bs.inputs["Metallic"].default_value = metal
    m.use_backface_culling = not cutout
    if tex:
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = tex
        nt.links.new(t.outputs["Color"], bs.inputs["Base Color"])
        if cutout:   # "alpha > cutoff" is the node pattern the glTF exporter writes as alphaMode MASK
            g = nt.nodes.new("ShaderNodeMath")
            g.operation = "GREATER_THAN"
            g.inputs[1].default_value = 0.38
            nt.links.new(t.outputs["Alpha"], g.inputs[0])
            nt.links.new(g.outputs[0], bs.inputs["Alpha"])
    if normal:
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = normal
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nt.links.new(t.outputs["Color"], nm.inputs["Color"])
        nt.links.new(nm.outputs["Normal"], bs.inputs["Normal"])
    if emission:
        bs.inputs["Emission Color"].default_value = (*emission[0], 1.0)
        bs.inputs["Emission Strength"].default_value = emission[1]
    return m


class MB:
    def __init__(self, name):
        self.name = name
        self.v, self.f, self.uv, self.col, self.nor, self.mi = [], [], [], [], [], []

    def vert(self, p, uv=(0.0, 0.0), col=(1.0, 1.0, 1.0), nor=None):
        self.v.append(Vector(p))
        self.uv.append(uv)
        self.col.append(col)
        self.nor.append(nor)
        return len(self.v) - 1

    def face(self, idx, mat=0):
        self.f.append(tuple(idx))
        self.mi.append(mat)

    def grid(self, rows, mat=0, closed=False):
        """rows: list of equal-length vertex-index lists."""
        for a, b in zip(rows, rows[1:]):
            n = len(a)
            for i in range(n if closed else n - 1):
                k = (i + 1) % n
                self.face((a[i], a[k], b[k], b[i]), mat)

    def tube(self, pts, radii, segs, mat=0, col=(1, 1, 1), v_scale=0.5, u_rep=2):
        pts = [Vector(p) for p in pts]
        rows, dist = [], 0.0
        ref = Vector((1, 0, 0))
        for i, p in enumerate(pts):
            d = (pts[min(i + 1, len(pts) - 1)] - pts[max(i - 1, 0)]).normalized()
            if abs(d.dot(ref)) > 0.95:
                ref = Vector((0, 1, 0))
            ax = (ref - d * ref.dot(d)).normalized()
            ref = ax
            ay = d.cross(ax)
            if i:
                dist += (p - pts[i - 1]).length
            # one extra column so the bark UV wraps without a smeared seam
            rows.append([self.vert(p + (ax * math.cos(t) + ay * math.sin(t)) * radii[i],
                                   (u_rep * k / segs, dist * v_scale), col,
                                   ax * math.cos(t) + ay * math.sin(t))
                         for k in range(segs + 1) for t in (math.tau * (k % segs) / segs,)])
        self.grid(rows, mat)

    def lathe(self, prof, segs, mat=0, col=(1, 1, 1), center=(0, 0), flute=None):
        """prof: [(r, z)]. flute(theta, z) -> radius multiplier."""
        rows = []
        for r, z in prof:
            rows.append([self.vert((center[0] + r * (flute(t, z) if flute else 1) * math.cos(t),
                                    center[1] + r * (flute(t, z) if flute else 1) * math.sin(t), z),
                                   (k / segs, z), col)
                         for k in range(segs) for t in (math.tau * k / segs,)])
        self.grid(rows, mat, closed=True)

    def build(self, mats, size=None, sharp=None, loop_uv=None, use_col=False):
        """size: (x, y, z) target dimensions, None entries keep the modelled size. Seats min_z at 0."""
        lo = Vector([min(p[i] for p in self.v) for i in range(3)])
        hi = Vector([max(p[i] for p in self.v) for i in range(3)])
        s = [1.0, 1.0, 1.0]
        if size:
            s = [size[i] / (hi[i] - lo[i]) if size[i] else 1.0 for i in range(3)]
        pts = [(p.x * s[0], p.y * s[1], (p.z - lo.z) * s[2]) for p in self.v]
        me = bpy.data.meshes.new(self.name)
        me.from_pydata(pts, [], self.f)
        for m in mats:
            me.materials.append(m)
        me.polygons.foreach_set("material_index", self.mi)
        me.polygons.foreach_set("use_smooth", [True] * len(self.f))
        uvl = me.uv_layers.new(name="UVMap")
        if loop_uv:
            for poly in me.polygons:
                for li in poly.loop_indices:
                    uvl.data[li].uv = loop_uv(poly.normal, me.vertices[me.loops[li].vertex_index].co)
        else:
            uvl.data.foreach_set("uv", [c for l in me.loops for c in self.uv[l.vertex_index]])
        if use_col:
            ca = me.color_attributes.new("Color", "FLOAT_COLOR", "POINT")
            ca.data.foreach_set("color", [c for q in self.col for c in (*q, 1.0)])
            me.color_attributes.active_color = ca
            me.color_attributes.render_color_index = 0
        if sharp is not None:
            me.set_sharp_from_angle(angle=math.radians(sharp))
        me.validate()
        if all(n is not None for n in self.nor):
            me.normals_split_custom_set_from_vertices([Vector(n).normalized() for n in self.nor])
        me.update()
        ob = bpy.data.objects.new(self.name, me)
        bpy.context.scene.collection.objects.link(ob)
        return ob


def export(ob):
    co = np.array([v.co for v in ob.data.vertices])
    assert abs(co[:, 2].min()) < 1e-6, f"{ob.name}: min_z = {co[:, 2].min()}"
    bpy.ops.object.select_all(action="DESELECT")
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    path = OUT_GLB / f"{ob.name}.glb"
    bpy.ops.export_scene.gltf(
        filepath=str(path), export_format="GLB", use_selection=True, export_yup=True,
        export_apply=True, export_animations=False, export_materials="EXPORT",
        export_tangents=False,
        export_vertex_color="ACTIVE" if ob.data.color_attributes else "NONE",
    )
    tris = sum(len(p.vertices) - 2 for p in ob.data.polygons)
    d = co.max(0) - co.min(0)
    print(f"  [GLB] {path.name:32s} {tris:6d} tris  {d[0]:.2f} x {d[1]:.2f} x {d[2]:.2f} m  "
          f"min_z={co[:, 2].min():.3f}  {path.stat().st_size / 1024:.0f} KB", flush=True)
    ob.hide_set(True)


# =====================================================================================
# 3. ASSETS
# =====================================================================================
def asset_fern(tex):
    rng = random.Random(5)
    b = MB("park_sword_fern")
    # mossy crown the fronds radiate from
    b_rows = []
    for r, z in ((0.085, 0.0), (0.075, 0.025), (0.045, 0.050), (0.01, 0.060)):
        b_rows.append([b.vert((r * math.cos(t), r * math.sin(t), z), (0.5, 0.5), (1, 1, 1),
                              (math.cos(t), math.sin(t), 0.8))
                       for k in range(9) for t in (math.tau * k / 9,)])
    b.grid(b_rows, 1, closed=True)
    for i in range(10):
        yaw = math.tau * i / 10 + rng.uniform(-0.13, 0.13)
        upright = i % 2 == 0
        reach = rng.uniform(0.60, 0.675) if not upright else rng.uniform(0.50, 0.60)
        peak = rng.uniform(0.46, 0.56) if upright else rng.uniform(0.28, 0.36)
        end = peak * (0.62 if upright else 0.36)
        d, side = Vector((math.cos(yaw), math.sin(yaw), 0)), Vector((-math.sin(yaw), math.cos(yaw), 0))
        half = rng.uniform(0.145, 0.170)
        rows = []
        for k in range(8):
            t = k / 7
            z = 0.03 * (1 - t) ** 2 + 2 * t * (1 - t) * (2 * peak - 0.5 * (0.03 + end)) + end * t * t
            c = d * (0.02 + (reach - 0.02) * t ** 1.12) + Vector((0, 0, z))
            fold = 0.028 * (1 - 0.6 * t)
            nor = Vector((0, 0, 1)) + d * (0.75 * t)
            rows.append([b.vert(c + side * half + Vector((0, 0, fold)), (0.0, t), nor=nor + side * 0.25),
                         b.vert(c, (0.5, t), nor=nor),
                         b.vert(c - side * half + Vector((0, 0, fold)), (1.0, t), nor=nor - side * 0.25)])
        b.grid(rows, 0)
    return b.build([make_mat("Park_Foliage_SwordFern", tex=tex, cutout=True, rough=0.62),
                    make_mat("Park_Fern_MossCrown", (0.060, 0.075, 0.022), 0.95)], size=(1.35, 1.35, None))


def asset_rhodo(tex):
    rng = random.Random(17)
    b = MB("park_rhododendron_bloom")
    for i in range(6):                                                    # woody stems
        a = math.tau * i / 6 + rng.uniform(-0.2, 0.2)
        d = Vector((math.cos(a), math.sin(a), 0))
        b.tube([d * 0.06, d * 0.22 + Vector((0, 0, 0.45)), d * 0.55 + Vector((0, 0, 1.05))],
               [0.032, 0.024, 0.010], 5, 1)
    n = 132
    for i in range(n):
        f = (i + 0.5) / n
        phi = i * 2.399963
        el = math.asin(min(1.0, -0.16 + 1.16 * f))                         # dome plus a skirt to the ground
        nrm = Vector((math.cos(el) * math.cos(phi), math.cos(el) * math.sin(phi), math.sin(el)))
        inner = i % 5 == 0
        rad = 0.72 if inner else rng.uniform(0.90, 1.0)
        c = Vector((nrm.x * 0.84 * rad, nrm.y * 0.84 * rad, 0.30 + nrm.z * (1.22 if nrm.z > 0 else 0.9) * rad))
        up = (nrm + Vector((rng.uniform(-.35, .35), rng.uniform(-.35, .35), rng.uniform(0.0, .45)))).normalized()
        ax = up.orthogonal().normalized()
        ax = Matrix.Rotation(rng.uniform(0, math.tau), 3, up) @ ax
        ay = up.cross(ax)
        bloom = (not inner) and nrm.z > 0.08 and rng.random() < 0.50
        h = rng.uniform(0.30, 0.37)
        u0 = 0.5 if bloom else 0.0
        mid = b.vert(c + up * (0.13 if bloom else 0.07), (u0 + 0.25, 0.5), nor=nrm)
        q = []
        for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            p = c + ax * (h * sx) + ay * (h * sy)
            p.z = max(p.z, 0.03)
            q.append(b.vert(p, (u0 + 0.25 + 0.248 * sx, 0.5 + 0.495 * sy), nor=nrm + (p - c) * 0.6))
        for k in range(4):
            b.face((q[k], q[(k + 1) % 4], mid), 0)
    return b.build([make_mat("Park_Foliage_RhodoBloom", tex=tex, cutout=True, rough=0.42),
                    make_mat("Park_Rhodo_Stem", (0.09, 0.060, 0.040), 0.9)], size=(2.2, 2.2, 1.8))


def asset_willow(tex, bark, bark_n):
    rng = random.Random(41)
    b = MB("park_weeping_willow")

    def dome(r, a):
        # lobed crown: each scaffold limb carries its own mound of foliage
        lobes = 0.5 + 0.5 * math.sin(4 * a + 0.7) * math.cos(1.0 * a - 0.4)
        return 11.3 - 0.15 * r * r - 1.9 * lobes * min(1.0, r / 2.4)

    for i in range(4):                                                    # curved multi-trunk
        a = math.tau * i / 4 + 0.4 + rng.uniform(-0.3, 0.3)
        d = Vector((math.cos(a), math.sin(a), 0))
        s = Vector((-d.y, d.x, 0)) * rng.uniform(-0.5, 0.5)
        pts = [d * 0.16, d * 0.24 + Vector((0, 0, 0.7)), d * 0.55 + s * 0.5 + Vector((0, 0, 2.6)),
               d * 1.15 + s + Vector((0, 0, 5.0)), d * 1.7 + s * 0.6 + Vector((0, 0, 7.6)),
               d * 2.3 + Vector((0, 0, 9.4))]
        b.tube(pts, [0.42, 0.30, 0.245, 0.185, 0.115, 0.05], 9, 1)
        for k in range(6):                                                # arching limbs
            f = rng.uniform(0.35, 1.0)
            j = 3 + (k % 2)
            o = pts[j].lerp(pts[j + 1], f)
            a2 = a + (k - 2.5) * 0.46
            r2 = rng.uniform(3.2, 4.5)
            e = Vector((math.cos(a2) * r2, math.sin(a2) * r2, dome(r2, a2) - 0.15))
            m = o.lerp(e, 0.5) + Vector((0, 0, 0.9))
            m.z = min(m.z, dome(math.hypot(m.x, m.y), math.atan2(m.y, m.x)) - 0.1)
            b.tube([o, m, e], [0.085, 0.055, 0.018], 5, 1)
    n = 165
    for i in range(n):                                                    # hanging frond curtains
        outer = math.sqrt((i + 0.5) / n)
        phi = i * 2.399963 + rng.uniform(-0.1, 0.1)
        r = 4.5 * outer * (1.0 + 0.13 * math.sin(2 * phi + 1.0) + 0.09 * math.sin(5 * phi))
        d = Vector((math.cos(phi), math.sin(phi), 0))
        top = Vector((d.x * r, d.y * r, dome(r, phi)))
        bottom = rng.uniform(0.35, 3.4) if outer > 0.78 else rng.uniform(2.2, 6.0) + (1 - outer) * 1.6
        drop = top.z - bottom
        yaw = phi + rng.uniform(-0.7, 0.7)
        side = Vector((-math.sin(yaw), math.cos(yaw), 0))
        face = Vector((math.cos(yaw), math.sin(yaw), 0))
        half = rng.uniform(0.75, 1.05)
        fling = rng.uniform(0.55, 1.0)
        rows = []
        for k in range(6):
            t = k / 5
            c = top + d * (fling * (1 - (1 - t) ** 3)) - Vector((0, 0, drop * (0.25 * t + 0.75 * t ** 1.5)))
            nor = d * (0.45 + 0.55 * outer) + Vector((0, 0, 0.45 - 0.35 * t))
            u0 = 0.0 if i % 2 else 1.0
            rows.append([b.vert(c + side * half - face * 0.12, (u0, 1 - t), nor=nor + side * 0.35),
                         b.vert(c + face * 0.10, (0.5, 1 - t), nor=nor),
                         b.vert(c - side * half - face * 0.12, (1 - u0, 1 - t), nor=nor - side * 0.35)])
        b.grid(rows, 0)
    return b.build([make_mat("Park_Foliage_WillowFrond", tex=tex, cutout=True, rough=0.60),
                    make_mat("Park_Willow_Bark", tex=bark, normal=bark_n, rough=0.92)], size=(None, None, 11.5))


def asset_duck():
    """Drake mallard facing Blender +Y (Godot -Z). Colours are linear."""
    b = MB("park_duck_mallard")
    GREY, BROWN, DARK = (0.36, 0.34, 0.31), (0.15, 0.105, 0.070), (0.018, 0.016, 0.018)
    CHEST, WHITE, BLUE = (0.155, 0.042, 0.018), (0.86, 0.86, 0.82), (0.03, 0.09, 0.42)
    SEG = 28

    def mix(a, c, t):
        t = max(0.0, min(1.0, t))
        return tuple(x + (y - x) * t for x, y in zip(a, c))

    # body loft: (y, centre z, half width, half height)
    key = [(-0.300, 0.150, 0.004, 0.003), (-0.265, 0.142, 0.034, 0.013), (-0.215, 0.120, 0.064, 0.038),
           (-0.150, 0.098, 0.090, 0.070), (-0.070, 0.088, 0.108, 0.086), (0.010, 0.086, 0.110, 0.086),
           (0.080, 0.090, 0.098, 0.082), (0.130, 0.098, 0.076, 0.068), (0.165, 0.106, 0.046, 0.046),
           (0.182, 0.110, 0.006, 0.006)]
    ys = [k[0] for k in key]
    rows = []
    for i in range(34):
        y = ys[0] + (ys[-1] - ys[0]) * i / 33
        zc, hw, hh = (float(np.interp(y, ys, [k[j] for k in key])) for j in (1, 2, 3))
        row = []
        for k in range(SEG):
            t = math.tau * k / SEG
            x, z = hw * math.cos(t), hh * math.sin(t)
            up = math.sin(t)
            speck = 0.5 + 0.5 * noise.noise(Vector((x * 60, y * 60, z * 60)))
            c = mix(GREY, BROWN, (up - 0.25) * 2.2)
            c = mix(c, tuple(q * 0.6 for q in c), speck * 0.35)
            c = mix(c, CHEST, (y - 0.060) / 0.035)
            c = mix(c, DARK, (-0.165 - y) / 0.02)
            c = mix(c, WHITE, (-0.235 - y) / 0.015)
            row.append(b.vert((x, y, zc + z), col=c))
        rows.append(row)
    b.grid(rows, 0, closed=True)

    for s in (-1, 1):                                                     # folded wings + blue speculum
        rows = []
        for i in range(14):
            u = i / 13
            y = 0.075 - 0.275 * u
            w = math.sin(math.pi * min(1.0, 0.08 + 0.92 * u) ** 0.8) if u < 1 else 0.0
            row = []
            for k in range(12):
                t = math.tau * k / 12
                p = Vector((s * (0.080 - 0.040 * u + 0.030 * w * math.cos(t)), y,
                            0.128 + 0.012 * u + 0.040 * w * math.sin(t)))
                c = mix(GREY, BROWN, 0.35 + 0.65 * math.sin(t))
                if 0.60 < u < 0.76 and math.sin(t) < 0.35:
                    c = BLUE
                elif 0.55 < u < 0.81 and math.sin(t) < 0.35:
                    c = WHITE
                row.append(b.vert(p, col=c))
            rows.append(row)
        b.grid(rows, 0, closed=True)

    # neck (white ring at its base) and iridescent head
    neck = [((0.125, 0.130), 0.052), ((0.138, 0.160), 0.045), ((0.146, 0.178), 0.0415), ((0.149, 0.188), 0.0405),
            ((0.153, 0.200), 0.0395), ((0.158, 0.225), 0.039), ((0.164, 0.245), 0.043)]
    rows = []
    for (y, z), r in neck:
        rows.append([b.vert((r * math.cos(t), y + r * 1.05 * math.sin(t), z),
                            col=CHEST if z < 0.176 else (WHITE if z < 0.191 else (0.008, 0.085, 0.030)))
                     for k in range(SEG) for t in (math.tau * k / SEG,)])
    b.grid(rows[:5], 0, closed=True)
    b.grid(rows[4:], 1, closed=True)
    rows = []
    for i in range(15):
        ph = math.pi * i / 14
        rows.append([b.vert((0.0435 * math.sin(ph) * math.cos(t),
                             0.176 + 0.056 * math.sin(ph) * math.sin(t),
                             0.262 - 0.044 * math.cos(ph)), col=(0.008, 0.105, 0.036))
                     for k in range(SEG) for t in (math.tau * k / SEG,)])
    b.grid(rows, 1, closed=True)
    rows = []                                                             # flat rounded bill
    for y, z, w, h in ((0.215, 0.254, 0.020, 0.017), (0.240, 0.247, 0.0175, 0.011), (0.262, 0.243, 0.0195, 0.007),
                       (0.276, 0.241, 0.0165, 0.005), (0.284, 0.240, 0.003, 0.002)):
        rows.append([b.vert((w * math.cos(t), y, z + h * math.sin(t)), col=(0.72, 0.47, 0.035))
                     for k in range(14) for t in (math.tau * k / 14,)])
    b.grid(rows, 2, closed=True)
    for s in (-1, 1):                                                     # eyes
        rows = []
        for i in range(7):
            ph = math.pi * i / 6
            rows.append([b.vert((s * 0.0365 + 0.0062 * math.sin(ph) * math.cos(t), 0.198 + 0.0062 * math.sin(ph) * math.sin(t),
                                 0.272 + 0.0062 * math.cos(ph)), col=(0.004, 0.003, 0.003))
                         for k in range(8) for t in (math.tau * k / 8,)])
        b.grid(rows, 2, closed=True)
    b.tube([(0, -0.225, 0.150), (0, -0.250, 0.176), (0, -0.236, 0.194), (0, -0.220, 0.188)],   # drake tail curl
           [0.010, 0.008, 0.006, 0.002], 6, 0, col=DARK)
    b.nor = [None] * len(b.v)
    return b.build([make_mat("Park_Duck_Feathers", rough=0.72), make_mat("Park_Duck_EmeraldHead", rough=0.24, metal=0.45),
                    make_mat("Park_Duck_BillEye", rough=0.32)], size=(None, 0.58, None), use_col=True)


def asset_lamp():
    b = MB("park_lamp_historic")

    def flute(t, z):
        return 1.0 - 0.085 * (0.5 + 0.5 * math.cos(14 * t)) if 0.74 < z < 2.94 else 1.0

    b.lathe([(0.0, 0.0), (0.215, 0.0), (0.215, 0.07), (0.195, 0.10), (0.195, 0.16), (0.150, 0.22), (0.135, 0.42),
             (0.150, 0.50), (0.128, 0.56), (0.092, 0.64), (0.104, 0.68), (0.104, 0.72), (0.076, 0.735)], 28, 0)
    b.lathe([(0.076, 0.735), (0.074, 0.76), (0.066, 1.6), (0.056, 2.4), (0.050, 2.92), (0.050, 2.945)], 56, 0, flute=flute)
    b.lathe([(0.050, 2.945), (0.078, 2.96), (0.078, 2.99), (0.052, 3.02), (0.056, 3.07), (0.100, 3.13),
             (0.132, 3.17), (0.132, 3.20), (0.105, 3.215), (0.0, 3.215)], 28, 0)
    gr, gz = 0.225, 3.415                                                  # frosted globe
    b.lathe([(max(0.0005, gr * math.sin(math.pi * i / 18)), gz - gr * math.cos(math.pi * i / 18)) for i in range(19)], 28, 1)
    b.lathe([(0.0, 3.615), (0.082, 3.618), (0.086, 3.640), (0.050, 3.668), (0.022, 3.690), (0.032, 3.722),
             (0.022, 3.752), (0.007, 3.785), (0.0, 3.80)], 20, 0)          # cap + finial
    for k in range(4):                                                     # cage straps hugging the globe
        a = math.tau * k / 4 + math.pi / 4
        d = Vector((math.cos(a), math.sin(a), 0))
        b.tube([d * (0.236 * math.sin(p)) + Vector((0, 0, gz - 0.236 * math.cos(p)))
                for p in np.linspace(0.42, 2.80, 11)], [0.008] * 11, 5, 0)
    b.nor = [None] * len(b.v)
    return b.build([make_mat("Park_Lamp_CastIron", (0.012, 0.018, 0.015), 0.42, 0.75),
                    make_mat("Park_Lamp_FrostedGlobe", (0.93, 0.89, 0.80), 0.35, emission=((1.0, 0.72, 0.40), 1.0))],
                   size=(None, None, 3.8), sharp=38)


def asset_boulder(rock, rock_n):
    import bmesh
    rng = random.Random(77)
    b = MB("park_boulder_mossy")
    for cx, cy, r, zs, sub, seed in ((-0.10, 0.02, 0.50, 0.92, 4, 1), (0.40, -0.20, 0.30, 0.80, 3, 2),
                                     (0.22, 0.36, 0.24, 0.75, 3, 3)):
        bm = bmesh.new()
        bmesh.ops.create_icosphere(bm, subdivisions=sub, radius=1.0)
        planes = [(Vector((rng.gauss(0, 1), rng.gauss(0, 1), rng.gauss(0.15, 0.8))).normalized(), rng.uniform(0.66, 0.88))
                  for _ in range(15)]
        off = Vector((seed * 7.3, seed * 3.1, seed * 5.7))
        pos = []
        for v in bm.verts:
            p = v.co.copy()
            for n, d in planes:                                           # fractured basalt facets
                k = p.dot(n) - d
                if k > 0:
                    p -= n * k * 0.93
            p *= 1.0 + 0.07 * noise.noise(p * 2.2 + off) + 0.025 * noise.noise(p * 8.0 + off)
            v.co = p
        bm.normal_update()
        base = len(b.v)
        for v in bm.verts:
            p = Vector((cx + v.co.x * r, cy + v.co.y * r * 0.9, v.co.z * r * zs + r * zs * 0.52))
            p.z = max(p.z, 0.0)
            nz = 0.5 + 0.5 * noise.noise(v.co * 3.5 + off)
            m = max(0.0, min(1.0, (v.normal.z + 0.75 * nz - 0.72) * 2.6))
            g = 0.75 + 0.5 * nz
            basalt = (0.105 * g, 0.105 * g, 0.108 * g)
            moss = (0.085 * g, 0.150 * g, 0.022 * g)
            wet = 0.55 + 0.45 * min(1.0, p.z / 0.10)                       # damp dark waterline
            b.vert(p, col=tuple((x + (y - x) * m) * wet for x, y in zip(basalt, moss)))
        for f in bm.faces:
            b.face([base + v.index for v in f.verts])
        bm.free()

    def box_uv(n, p):
        a = [abs(c) for c in n]
        if a[2] >= a[0] and a[2] >= a[1]:
            return p.x * 1.6, p.y * 1.6
        return (p.y * 1.6, p.z * 1.6) if a[0] > a[1] else (p.x * 1.6, p.z * 1.6)

    return b.build([make_mat("Park_Boulder_Basalt", tex=rock, normal=rock_n, rough=0.86)],
                   size=(1.4, None, None), loop_uv=box_uv, use_col=True)


def asset_lily():
    rng = random.Random(3)
    b = MB("park_lily_pad")
    for x, y, r, z in ((-0.17, -0.05, 0.185, 0.004), (0.17, 0.12, 0.175, 0.000), (0.10, -0.22, 0.150, 0.006),
                       (-0.10, 0.25, 0.135, 0.002), (0.32, -0.10, 0.085, 0.003)):
        a0 = rng.uniform(0, math.tau)
        g = rng.uniform(0.85, 1.15)
        rows = []
        for fr, lift in ((0.0, 0.004), (0.5, 0.0), (0.88, 0.0), (1.0, 0.010)):
            row = []
            for k in range(23):
                a = a0 + 0.17 + (math.tau - 0.34) * k / 22
                vein = 1.0 + (0.22 if k % 3 == 0 else 0.0)
                c = (0.055 * g * vein, 0.165 * g * vein, 0.030 * g)
                if fr == 1.0:
                    c = (0.120 * g, 0.115 * g, 0.030 * g)
                wob = 1.0 + (0.02 * math.sin(5 * a + a0) if fr == 1.0 else 0.0)
                row.append(b.vert((x + r * fr * wob * math.cos(a), y + r * fr * wob * math.sin(a), z + lift), col=c))
            rows.append(row)
        b.grid(rows, 0)
    fx, fy = 0.03, 0.02                                                    # creamy white water-lily
    for ring, (cnt, ln, tilt, w) in enumerate(((9, 0.098, 0.22, 0.026), (8, 0.082, 0.62, 0.023), (6, 0.062, 1.02, 0.018))):
        for k in range(cnt):
            a = math.tau * (k + 0.5 * ring) / cnt
            d, s = Vector((math.cos(a), math.sin(a), 0)), Vector((-math.sin(a), math.cos(a), 0))
            rows = []
            for t, wf in ((0.0, 0.35), (0.35, 0.95), (0.7, 0.85), (1.0, 0.04)):
                el = tilt + 0.45 * t
                c = Vector((fx, fy, 0.022)) + d * (0.008 + ln * t * math.cos(el)) + Vector((0, 0, ln * t * math.sin(el)))
                col = tuple(p + (q - p) * t for p, q in zip((0.80, 0.70, 0.42), (0.90, 0.88, 0.78)))
                rows.append([b.vert(c + s * w * wf + Vector((0, 0, 0.006 * wf)), col=col), b.vert(c, col=col),
                             b.vert(c - s * w * wf + Vector((0, 0, 0.006 * wf)), col=col)])
            b.grid(rows, 1)
    b.lathe([(0.0, 0.020), (0.020, 0.028), (0.022, 0.046), (0.010, 0.056), (0.0, 0.057)], 12, 1,
            col=(0.85, 0.50, 0.03), center=(fx, fy))
    b.nor = [None] * len(b.v)
    pad, bloom = make_mat("Park_Lily_Pad", rough=0.34), make_mat("Park_Lily_Blossom", rough=0.50)
    for m in (pad, bloom):
        m.use_backface_culling = False
    return b.build([pad, bloom], size=(0.8, None, None), use_col=True)


# =====================================================================================
# 4. PLACEMENT
# =====================================================================================
def seg_dist(px, py, poly, closed=True):
    """Distance from arrays of points to a polyline / ring."""
    p = np.asarray(poly, float)
    a, c = (p, np.roll(p, -1, 0)) if closed else (p[:-1], p[1:])
    px, py = np.atleast_1d(px).astype(float), np.atleast_1d(py).astype(float)
    d = c - a
    l2 = np.maximum((d ** 2).sum(1), 1e-9)
    t = np.clip(((px[:, None] - a[:, 0]) * d[:, 0] + (py[:, None] - a[:, 1]) * d[:, 1]) / l2, 0, 1)
    return np.hypot(px[:, None] - a[:, 0] - t * d[:, 0], py[:, None] - a[:, 1] - t * d[:, 1]).min(1)


def resample(line, step):
    out = []
    for (ax, ay), (bx, by) in zip(line, line[1:]):
        n = max(1, int(math.hypot(bx - ax, by - ay) / step))
        out += [(ax + (bx - ax) * i / n, ay + (by - ay) * i / n) for i in range(n)]
    return out + [line[-1]]


def load_terrain():
    """Rendered terrain surface (read-only import) so props sit on the ground the player actually sees."""
    p = OUT_GLB / "terrain_roads_v4.glb"
    if not p.exists():
        print("  [WARN] terrain_roads_v4.glb missing: ground_offset falls back to -0.16 m", flush=True)
        return None
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(p))
    trees = []
    new = [o for o in bpy.data.objects if o not in before]
    for o in new:
        if o.type == "MESH" and o.name.startswith("Terrain_"):
            mw = o.matrix_world
            trees.append(BVHTree.FromPolygons([mw @ v.co for v in o.data.vertices], [p.vertices[:] for p in o.data.polygons]))
    for o in new:
        bpy.data.objects.remove(o, do_unlink=True)
    return trees


def build_placement():
    rng = random.Random(1909)     # Laurelhurst Park was founded in 1909
    proj = LocalProjection(45.510639853548, -122.62234398286)
    dem = DEMSampler(bpy, DATA / "dem_fma9.tif", proj)
    trees = load_terrain()

    def ground(x, y):
        hits = [h[0].z for t in (trees or []) for h in (t.ray_cast(Vector((x, y, 500)), Vector((0, 0, -1))),) if h[0]]
        return max(hits) if hits else dem.sample(x, y) + TERRAIN_VISUAL_DROP

    osm = json.loads((DATA / "osm_fma9.json").read_text())["elements"]
    nodes = {e["id"]: proj.ll_to_xy(e["lon"], e["lat"]) for e in osm if e["type"] == "node"}
    ways = {e["id"]: e for e in osm if e["type"] == "way"}

    def way_xy(e):
        return [nodes[i] for i in e["nodes"] if i in nodes]

    def ring(pts):
        return pts[:-1] if pts[0] == pts[-1] else pts

    park = ring(way_xy(ways[PARK_WAY_ID]))

    # --- pond outline: cached OSM first, embedded rings of the same OSM relation otherwise ---
    outer = island = None
    source = "embedded rings of OSM relation 18161265 (absent from data/osm_fma9.json)"
    for e in osm:
        if e.get("tags", {}).get("natural") != "water":
            continue
        if e["type"] == "way" and len(way_xy(e)) > 3:
            r = ring(way_xy(e))
            cx, cy = np.mean(r, axis=0)
            if point_in_poly_xy(cx, cy, park):
                outer, island, source = r, None, f"data/osm_fma9.json way {e['id']}"
        elif e["type"] == "relation" and e["id"] == POND_REL_ID:
            got = {m["role"]: ring(way_xy(ways[m["ref"]])) for m in e["members"] if m["ref"] in ways}
            if len(got.get("outer", [])) > 3:
                outer, island, source = got["outer"], got.get("inner"), f"data/osm_fma9.json relation {e['id']}"
                break
    if outer is None:
        outer = [proj.ll_to_xy(lo, la) for la, lo in POND_OUTER_LL]
        island = [proj.ll_to_xy(lo, la) for la, lo in POND_ISLAND_LL]
    print(f"  Pond outline: {source}", flush=True)

    def in_water(x, y):
        return point_in_poly_xy(x, y, outer) and not (island and point_in_poly_xy(x, y, island))

    def shore_dist(x, y):
        d = seg_dist(x, y, outer)
        return np.minimum(d, seg_dist(x, y, island)) if island else d

    ox, oy = [p[0] for p in outer], [p[1] for p in outer]
    x0, x1, y0, y1 = min(ox), max(ox), min(oy), max(oy)
    # LiDAR returns off the pond are dead flat, so the DEM's basin floor IS the water surface.
    wet = np.array([dem.sample(x, y) for x in np.arange(x0, x1, 3.0) for y in np.arange(y0, y1, 3.0)
                    if in_water(x, y) and shore_dist(x, y)[0] > 9.0])
    level = round(float(np.percentile(wet, 10)), 3)
    print(f"  Pond water level {level:.3f} m (DEM interior p10/p50 = {np.percentile(wet, 10):.3f}/{np.percentile(wet, 50):.3f})", flush=True)

    # --- pond surface mesh with per-vertex shore distance ---
    pv = [Vector(p) for p in outer] + [Vector(p) for p in (island or [])]
    no, ni = len(outer), len(island or [])
    pe = [(i, (i + 1) % no) for i in range(no)] + [(no + i, no + (i + 1) % ni) for i in range(ni)]
    for gx in np.arange(x0, x1, 3.0):
        for gy in np.arange(y0, y1, 3.0):
            if in_water(gx, gy) and shore_dist(gx, gy)[0] > 0.9:
                pv.append(Vector((gx, gy)))
    vs, _, fs, *_ = delaunay_2d_cdt(pv, pe, [], 0, 1e-4)
    tris, area = [], 0.0
    for f in fs:
        a, c, d = (vs[i] for i in f)
        m = (a + c + d) / 3
        if in_water(m.x, m.y):
            cr = (c - a).cross(d - a)
            area += abs(cr) / 2
            # Godot front faces wind clockwise seen from above; (x, y) -> (x, -z) flips handedness once
            tris += list(f) if cr < 0 else [f[0], f[2], f[1]]
    sd = shore_dist(np.array([v.x for v in vs]), np.array([v.y for v in vs]))
    sd[:no + ni] = 0.0
    seen = np.mean([ground(v.x, v.y) < level for v in vs[no + ni:]])
    print(f"  Pond mesh {len(vs)} verts / {len(tris) // 3} tris, {area:.0f} m2; "
          f"{seen * 100:.0f}% of it clears the rendered terrain", flush=True)

    # --- trails, lawns & existing trunks to respect ---
    trails, lit = [], []
    keepout = []
    for e in ways.values():
        t = e.get("tags", {})
        pts = way_xy(e)
        if len(pts) < 2 or not any(point_in_poly_xy(*p, park) for p in pts):
            continue
        if t.get("highway") in ("path", "footway", "cycleway", "service"):
            trails.append(pts)
            if t.get("highway") == "path" and t.get("surface") != "dirt":
                lit.append(pts)
        elif t.get("leisure") in ("pitch", "playground") and len(pts) > 3:
            keepout.append(ring(pts))
    tpts = np.array([p for l in trails for p in resample(l, 0.8)])
    firs, trunks = [], []
    for fn in ("trees_park.geojson", "trees_street.geojson"):
        for f in json.loads((DATA / fn).read_text())["features"]:
            p = proj.ll_to_xy(*f["geometry"]["coordinates"][:2])
            if x0 - 400 < p[0] < 0 and 900 < p[1] < 1400:
                trunks.append(p)
                if f["properties"].get("species_common") == "Douglas-fir" and point_in_poly_xy(*p, park):
                    firs.append(p)
    trunks = np.array(trunks)
    print(f"  {len(trails)} OSM trails, {len(firs)} surveyed Douglas-firs, {len(trunks)} trunks in range", flush=True)

    def near(arr, x, y):
        return float(np.hypot(arr[:, 0] - x, arr[:, 1] - y).min()) if len(arr) else 1e9

    def clear(x, y, trail, trunk, edge=1.0):
        return (point_in_poly_xy(x, y, park) and seg_dist(x, y, park)[0] >= edge
                and abs(x - CHAVEZ_X) >= CHAVEZ_CLEAR and near(tpts, x, y) >= trail and near(trunks, x, y) >= trunk
                and not any(point_in_poly_xy(x, y, k) for k in keepout))

    placed = []            # (x, y, radius) of every solid-ish prop, across layers

    def free(x, y, r):
        return all((x - a) ** 2 + (y - c) ** 2 >= (r + q) ** 2 for a, c, q in placed)

    def fill(label, want, gen, ok, radius, tries=60000):
        got = []
        for _ in range(tries):
            if len(got) == want:
                return got
            x, y = gen()
            if ok(x, y) and free(x, y, radius):
                got.append((x, y))
                placed.append((x, y, radius))
        raise RuntimeError(f"{label}: only {len(got)} of {want} placed")

    def row(p, yaw, scale):
        z = dem.sample(*p)
        return [round(p[0], 3), round(z, 3), round(-p[1], 3), round(yaw, 4), round(scale, 3), round(ground(*p) - z, 3)]

    def outward(ring_pts, s, off):
        """Point at arc length s along the ring, pushed `off` metres to the land side."""
        r = ring_pts + [ring_pts[0]]
        for a, c in zip(r, r[1:]):
            L = math.hypot(c[0] - a[0], c[1] - a[1])
            if s <= L:
                nx, ny = (c[1] - a[1]) / L, -(c[0] - a[0]) / L
                x, y = a[0] + (c[0] - a[0]) * s / L, a[1] + (c[1] - a[1]) * s / L
                if in_water(x + nx * 0.4, y + ny * 0.4):
                    nx, ny = -nx, -ny
                return x + nx * off, y + ny * off
            s -= L
        return ring_pts[0]

    peri = sum(math.hypot(a[0] - c[0], a[1] - c[1]) for a, c in zip(outer, outer[1:] + outer[:1]))
    out = {}

    # 10 willows, evenly framing the shoreline
    willows = []
    for i in range(10):
        best = None
        for _ in range(500):
            s = (i + 0.5 + rng.uniform(-0.42, 0.42)) * peri / 10
            p = outward(outer, s % peri, rng.uniform(1.6, 5.0))
            if in_water(*p) or not clear(*p, 2.6, 1.4) or not free(*p, 3.2):
                continue
            score = min(near(trunks, *p), 6.0) - 0.4 * abs(s * 10 / peri - i - 0.5)
            if best is None or score > best[0]:
                best = (score, p)
        if best is None:
            raise RuntimeError(f"willow {i}: no clear shoreline slot")
        willows.append(best[1])
        placed.append((*best[1], 3.2))
    out["willows"] = [row(p, rng.uniform(0, math.tau), rng.uniform(0.86, 1.06)) for p in willows]
    placed[:] = [(x, y, 0.7) for x, y, _ in placed]        # understorey may grow beneath the canopy

    # 32 lamps: Chavez entrances first, then farthest-point spread along the paved walks
    cand = []
    for l in lit:
        pts = resample(l, 2.0)
        for k in range(1, len(pts) - 1):
            dx, dy = pts[k + 1][0] - pts[k - 1][0], pts[k + 1][1] - pts[k - 1][1]
            L = math.hypot(dx, dy) or 1.0
            for s in (-1, 1):
                p = (pts[k][0] - s * dy / L * 2.5, pts[k][1] + s * dx / L * 2.5)
                if not in_water(*p) and shore_dist(*p)[0] > 0.8 and clear(*p, 2.3, 0.9) and free(*p, 0.5):
                    cand.append(p)
    cand = np.array(cand)
    east = max(p[0] for p in park)
    ends = sorted({(round(p[0], 1), round(p[1], 1)) for l in trails for p in (l[0], l[-1]) if p[0] > east - 9}, key=lambda p: p[1])
    lamps = []
    for ex, ey in ends:
        c = cand[np.argmin(np.hypot(cand[:, 0] - ex, cand[:, 1] - ey))]
        if math.hypot(c[0] - ex, c[1] - ey) < 14 and all(math.hypot(c[0] - a, c[1] - d) > 12 for a, d in lamps):
            lamps.append(tuple(c))
    n_ent = len(lamps)
    while len(lamps) < 32:
        d = np.min([np.hypot(cand[:, 0] - a, cand[:, 1] - c) for a, c in lamps], axis=0)
        lamps.append(tuple(cand[int(np.argmax(d))]))
    gap = min(math.hypot(a[0] - c[0], a[1] - c[1]) for i, a in enumerate(lamps) for c in lamps[:i])
    print(f"  Lamps: {n_ent} at Chavez entrances + {32 - n_ent} along walks, closest pair {gap:.1f} m", flush=True)
    placed += [(x, y, 0.5) for x, y in lamps]
    out["park_lamps"] = [row(p, rng.uniform(0, math.tau), 1.0) for p in lamps]

    # 95 rhododendrons: 65 trailside + 30 along the Chavez edge
    ys = [p[1] for p in park]

    def by_trail():
        x, y = tpts[rng.randrange(len(tpts))]
        a, r = rng.uniform(0, math.tau), rng.uniform(3.2, 5.0)
        return x + r * math.cos(a), y + r * math.sin(a)

    dry = lambda x, y, m: not in_water(x, y) and shore_dist(x, y)[0] > m
    rh = fill("rhododendrons (Chavez edge)", 30, lambda: (east - rng.uniform(1.6, 5.5), rng.uniform(min(ys) + 6, max(ys) - 6)),
              lambda x, y: clear(x, y, 3.0, 1.1, 1.4), 1.0)
    rh += fill("rhododendrons (trails)", 65, by_trail,
               lambda x, y: x < east - 8 and dry(x, y, 1.8) and clear(x, y, 3.1, 1.1, 1.4), 1.15)
    out["rhododendrons"] = [row(p, rng.uniform(0, math.tau), rng.uniform(0.78, 1.18)) for p in rh]

    # 65 mossy boulders: shoreline clumps, a few on the island
    clumps = [rng.uniform(0, peri) for _ in range(20)]
    bl = fill("boulders (shore)", 57, lambda: outward(outer, (rng.choice(clumps) + rng.gauss(0, 3.2)) % peri, rng.uniform(-0.2, 1.3)),
              lambda x, y: clear(x, y, 2.6, 0.8, 0.5), 0.42)
    if island:
        ip = sum(math.hypot(a[0] - c[0], a[1] - c[1]) for a, c in zip(island, island[1:] + island[:1]))
        bl += fill("boulders (island)", 8, lambda: outward(island, rng.uniform(0, ip), rng.uniform(0.0, 1.2)),
                   lambda x, y: not in_water(x, y), 0.45)
    bl += fill("boulders (extra)", 65 - len(bl), lambda: outward(outer, rng.uniform(0, peri), rng.uniform(0, 1.5)),
               lambda x, y: clear(x, y, 2.6, 0.8, 0.5), 0.42)
    out["boulders"] = [row(p, rng.uniform(0, math.tau), rng.uniform(0.55, 1.25)) for p in bl]

    # 380 sword ferns carpeting the Douglas-fir groves
    def by_fir():
        x, y = firs[rng.randrange(len(firs))]
        a, r = rng.uniform(0, math.tau), math.sqrt(rng.uniform(0.9 ** 2, 5.0 ** 2))
        return x + r * math.cos(a), y + r * math.sin(a)

    fe = fill("ferns", 380, by_fir, lambda x, y: dry(x, y, 0.8) and clear(x, y, 2.5, 0.75, 0.8), 0.45)
    out["ferns"] = [row(p, rng.uniform(0, math.tau), rng.uniform(0.75, 1.30)) for p in fe]

    # --- on the water: only where the rendered terrain is actually submerged ---
    def open_water(x, y, m):
        return in_water(x, y) and shore_dist(x, y)[0] >= m and ground(x, y) < level - 0.04

    def eight(cx, cy, h, a, w, n=40):
        """Same curve the runtime animates, in Blender XY. h is the Godot yaw about +Y."""
        r = []
        for k in range(n):
            t = math.tau * k / n
            u, v = a * math.sin(t), w * math.sin(2 * t)
            r.append((cx + u * math.cos(h) + v * math.sin(h), cy + u * math.sin(h) - v * math.cos(h)))
        return r

    ducks, dpts = [], np.zeros((0, 2))
    for shrink in (1.0, 0.75, 0.5):
        for _ in range(6000):
            if len(ducks) == 10:
                break
            cx, cy = rng.uniform(x0, x1), rng.uniform(y0, y1)
            a = rng.uniform(4.5, 9.5) * shrink
            w, h = a * rng.uniform(0.32, 0.5), rng.uniform(0, math.pi)
            path = eight(cx, cy, h, a, w)
            if all(near(dpts, *p) > 1.2 for p in path) and all(open_water(*p, 1.2) for p in path):
                ducks.append((cx, cy, h, a, w))
                dpts = np.vstack([dpts, path])
    if len(ducks) != 10:
        raise RuntimeError(f"ducks: only {len(ducks)} of 10 paths fit")
    out["ducks"] = []
    for cx, cy, h, a, w in ducks:
        speed = rng.uniform(0.28, 0.45)                                   # lazy paddling, m/s
        path = eight(cx, cy, h, a, w, 200)
        length = sum(math.hypot(p[0] - q[0], p[1] - q[1]) for p, q in zip(path, path[1:] + path[:1]))
        out["ducks"].append([round(cx, 3), level, round(-cy, 3), round(h, 4), round(rng.uniform(0.92, 1.06), 3), 0.0,
                             round(a, 3), round(w, 3), round(length / speed, 2), round(rng.uniform(0, math.tau), 3)])

    seeds = [v for v in vs[no + ni:] if open_water(v.x, v.y, 1.2) and shore_dist(v.x, v.y)[0] < 9 and near(dpts, v.x, v.y) > 1.5]
    rng.shuffle(seeds)
    seeds = seeds[:12]

    def by_seed():
        s = rng.choice(seeds)
        return s.x + rng.gauss(0, 1.5), s.y + rng.gauss(0, 1.5)

    li = fill("lily pads", 45, by_seed, lambda x, y: open_water(x, y, 0.7) and near(dpts, x, y) > 0.9, 0.40)
    out["lily_pads"] = [[round(x, 3), level, round(-y, 3), round(rng.uniform(0, math.tau), 4), round(rng.uniform(0.75, 1.35), 3), LILY_FREEBOARD]
                        for x, y in li]

    # --- invariants ---
    want = {"ferns": 380, "rhododendrons": 95, "willows": 10, "boulders": 65, "lily_pads": 45, "ducks": 10, "park_lamps": 32}
    for k, n in want.items():
        assert len(out[k]) == n, (k, len(out[k]))
        for r in out[k]:
            assert abs(r[0] - CHAVEZ_X) >= CHAVEZ_CLEAR, (k, r)
            assert point_in_poly_xy(r[0], -r[2], park), (k, "outside park", r)
            if k in ("ferns", "rhododendrons", "willows", "park_lamps"):
                assert not in_water(r[0], -r[2]), (k, "in pond", r)
            if k not in ("ducks", "lily_pads"):
                assert abs(r[1] - dem.sample(r[0], -r[2])) < 0.01, (k, "off DEM", r)

    offs = np.array([r[5] for k in ("ferns", "rhododendrons", "willows", "boulders", "park_lamps") for r in out[k]])
    print(f"  Rendered-ground offset vs DEM: median {np.median(offs):+.3f} m, range {offs.min():+.3f}..{offs.max():+.3f}", flush=True)
    rd = lambda pts: [[round(x, 3), round(-y, 3)] for x, y in pts]
    data = {
        "meta": {
            "origin_lat": proj.lat0, "origin_lon": proj.lon0,
            "park_source": f"OSM way {PARK_WAY_ID} (data/osm_fma9.json)", "pond_source": source,
            "pond_osm_name": "Firwood Lake", "dem": "data/dem_fma9.tif (USGS 3DEP, NAVD88 m)",
            "row": ["gx", "gy", "gz", "yaw", "scale", "ground_offset"],
            "duck_extra": ["half_length", "half_width", "period_s", "phase"],
            "counts": {k: len(out[k]) for k in want},
        },
        "pond_center": [round((x0 + x1) / 2, 3), level, round(-(y0 + y1) / 2, 3)],
        "pond_rx": round((x1 - x0) / 2, 3),
        "pond_rz": round((y1 - y0) / 2, 3),
        "pond_bounds": {"xmin": round(x0, 3), "xmax": round(x1, 3), "zmin": round(-y1, 3), "zmax": round(-y0, 3)},
        "pond_area_m2": round(area, 1),
        "pond_outline": rd(outer), "pond_island": rd(island or []),
        "pond_mesh": {"verts": [[round(v.x, 3), round(-v.y, 3), round(float(s), 3)] for v, s in zip(vs, sd)], "tris": tris},
        "park_bounds": {"xmin": round(min(p[0] for p in park), 2), "xmax": round(east, 2),
                        "zmin": round(-max(ys), 2), "zmax": round(-min(ys), 2)},
        **out,
    }
    OUT_JSON.write_text(json.dumps(data, separators=(",", ":")))
    print(f"  [JSON] {OUT_JSON.name} {OUT_JSON.stat().st_size / 1024:.0f} KB  " +
          "  ".join(f"{k}={len(out[k])}" for k in want), flush=True)


def main():
    print("=== V8 Laurelhurst Park hero build ===", flush=True)
    for d in (OUT_GLB, OUT_TEX, OUT_JSON.parent):
        d.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    build_placement()
    fern, rhodo, willow = tex_sword_fern(), tex_rhodo(), tex_willow()
    rock, rock_n, bark, bark_n = tex_rock_and_bark()
    for ob in (asset_fern(fern), asset_rhodo(rhodo), asset_willow(willow, bark, bark_n), asset_duck(),
               asset_lamp(), asset_boulder(rock, rock_n), asset_lily()):
        export(ob)
    print("=== DONE ===", flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        # Blender exits 0 on script errors unless told otherwise
        import traceback
        traceback.print_exc()
        sys.stdout.flush()
        sys.exit(1)
