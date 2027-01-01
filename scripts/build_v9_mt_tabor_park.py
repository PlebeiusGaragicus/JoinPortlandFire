#!/usr/bin/env python3
"""
V9 Mt. Tabor volcanic park + open-air Reservoirs #1 / #5 / #6 (Blender 5.3 -> Godot 4.8).

Run:
  /Applications/Blender.app/Contents/MacOS/Blender --background \
      --python scripts/build_v9_mt_tabor_park.py

Writes (new files only):
  godot_sim/assets_v4/tabor_*.glb            (5 assets, min_z = 0.000)
  godot_sim/data/mt_tabor_park_hero.json     (reservoirs + instance placement)

Coordinates: Blender (bx East, by North, bz NAVD88 m) -> Godot (gx = bx, gy = bz, gz = -by).

Instance rows: [gx, gy, gz, yaw, scale, ground_offset] + optional [nx, nz]
  gy            exact USGS 3DEP DEM elevation
  ground_offset seat height minus gy. Most props sit on the rendered terrain (~0.16 m under the DEM, more where
                its coarse triangles cut across steep slopes); Reservoir 6 balustrades sit on the landmark wall top.
  nx, nz        ground normal (Godot axes) for the props that lean with the slope (ferns, outcrops)

World limit: the DEM and the rendered terrain both end at bx = +2126 m. Reservoir #1 (bx 2210..2292) and the
192 m summit (bx 2312) lie beyond it, so #1 is exported as reference data only ("rendered": false).
"""

import json
import math
import random
import sys
import tempfile
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Vector, noise
from mathutils.bvhtree import BVHTree
from mathutils.geometry import delaunay_2d_cdt

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import build_v8_laurelhurst_hero_park as v8  # noqa: E402  (mesh builder, materials, exporter; main() is guarded)
from geo_utils import DEMSampler, LocalProjection, point_in_poly_xy  # noqa: E402

DATA = ROOT / "data"
OUT_GLB = ROOT / "godot_sim" / "assets_v4"
OUT_JSON = ROOT / "godot_sim" / "data" / "mt_tabor_park_hero.json"

PARK_OUTER_WAYS = (39515915, 134163588)      # outer rings of OSM relation 11665439 "Mount Tabor Park"
RES_WAYS = {5: 28155350, 6: 28155349}
# Reservoir 1 is outside the bbox of data/osm_fma9.json. Verbatim ring (lat, lon) of OSM way 115707156, read from
# Overpass 2026-12-31 (ODbL, (c) OpenStreetMap contributors); tagged ele=124.
RES1_WAY, RES1_OSM_ELE = 115707156, 124.0
RES1_LL = [
    (45.5096012, -122.5936933), (45.5095709, -122.5937450), (45.5095195, -122.5937843), (45.5087372, -122.5940516),
    (45.5087520, -122.5930071), (45.5095057, -122.5931888), (45.5095515, -122.5932140), (45.5095847, -122.5932522),
    (45.5096182, -122.5933153), (45.5096318, -122.5933920), (45.5096255, -122.5936286),
]
PEAK_LL = (45.5123154, -122.5927534)         # OSM node 297136178, natural=peak "Mount Tabor", ele=192

# Rendered half-widths used by build_v6_pbot_roads_and_streetscape.py
DRIVE_HW = {"primary": 7.35, "secondary": 6.15, "tertiary": 5.35, "residential": 4.55, "unclassified": 4.55,
            "living_street": 4.0, "service": 2.6}
TRAIL_HW = {"footway": 1.25, "path": 1.2, "cycleway": 1.6, "steps": 1.2, "track": 1.6, "pedestrian": 1.6}

WANT = {"ferns": 520, "rhododendrons": 110, "outcrops": 85, "balustrades": 48, "trail_lamps": 16, "benches": 24,
        "trail_signs": 14, "shelters": 2, "picnic_tables": 22}      # balustrades + trail_lamps = 64 historic lamps
GLOBE_Y = 2.56                               # globe centre of tabor_balustrade_lamp.glb


# =====================================================================================
# 1. TEXTURES
# =====================================================================================
def make_textures():
    v8.OUT_TEX = Path(tempfile.mkdtemp(prefix="tabor_tex_"))      # only needed until the GLBs have embedded them
    fft, nmap, save = v8._fft_noise, v8._normal_map, v8.save_png
    n = 512
    t = {}
    # 1911 cast concrete: warm grey, aggregate pitting, soft lichen blotches
    h, blot, pits = fft(n, 0.7, 11), fft(n, 1.7, 12), fft(n, 0.25, 13)
    c = np.array([0.66, 0.63, 0.56]) * (0.80 + 0.22 * h + 0.10 * blot)[..., None]
    lichen = np.clip((blot - 0.66) * 3.0, 0, 1)[..., None]
    c = c * (1 - 0.45 * lichen) + np.array([0.42, 0.43, 0.30]) * 0.45 * lichen
    c *= (1.0 - 0.30 * (pits > 0.93))[..., None]
    t["concrete"] = save("tabor_concrete", np.clip(c, 0, 1).astype(np.float32))
    t["concrete_n"] = save("tabor_concrete_normal", nmap(0.8 * h + 0.2 * pits, 0.9), True)
    # Cedar: grain runs along u
    g = fft(n, 1.05, 14, stretch=(7.0, 1.0))
    broad = fft(n, 1.9, 15, stretch=(5.0, 1.0))
    w = (0.55 * g + 0.45 * broad)[..., None]
    c = np.array([0.33, 0.195, 0.115]) * (1 - w) + np.array([0.60, 0.41, 0.26]) * w
    t["cedar"] = save("tabor_cedar", np.clip(c, 0, 1).astype(np.float32))
    t["cedar_n"] = save("tabor_cedar_normal", nmap(g, 3.0), True)
    # Near-neutral basalt detail: basalt / scoria / moss tint comes from vertex colour
    h = 0.55 * fft(n, 1.4, 16) + 0.45 * fft(n, 0.6, 17)
    t["basalt"] = save("tabor_basalt_detail", np.repeat((0.60 + 0.40 * h)[..., None], 3, 2).astype(np.float32))
    t["basalt_n"] = save("tabor_basalt_normal", nmap(h, 3.0), True)
    # Cedar shakes: random-width butts, split grain, mossy patches
    rng = random.Random(18)
    c = np.zeros((n, n, 3), np.float32)
    x = 0
    while x < n:
        wd = min(rng.randint(26, 62), n - x)
        g = rng.uniform(0.72, 1.12)
        c[:, x:x + wd] = np.array([0.335, 0.285, 0.235]) * g
        c[:, x:x + 3] *= 0.35
        x += wd
    c *= (0.72 + 0.45 * fft(n, 1.0, 19, stretch=(1.0, 7.0)))[..., None]
    m = np.clip((fft(n, 1.5, 20) - 0.60) * 2.6, 0, 1)[..., None] * 0.75
    c = c * (1 - m) + np.array([0.20, 0.27, 0.085]) * m
    t["shake"] = save("tabor_shake", np.clip(c, 0, 1).astype(np.float32))
    return t


# =====================================================================================
# 2. MESH HELPERS
# =====================================================================================
WHITE = (1.0, 1.0, 1.0)


def cbox(b, center, size, bevel=0.012, mat=0, rot=None, grain=0, uv_scale=1.0, col=WHITE):
    """Chamfered box with per-face UVs (u follows the grain axis), so planks never smear their texture."""
    c, h = Vector(center), [s * 0.5 for s in size]
    bv = min(bevel, min(h) * 0.9)
    o = (abs(math.sin(c.x * 12.99 + c.y * 78.2 + c.z * 37.7)) * 7.0, abs(math.sin(c.x * 4.1 + c.z * 9.7 + c.y)) * 5.0)

    def poly(pts):
        n = (pts[1] - pts[0]).cross(pts[2] - pts[0])
        mid = sum(pts, Vector()) / len(pts)
        if n.dot(mid) < 0:
            pts, n = pts[::-1], -n
        ax = max(range(3), key=lambda i: abs(n[i]))
        ua = grain if grain != ax else (ax + 1) % 3
        va = 3 - ua - ax
        b.face([b.vert(c + (rot @ p if rot else p), (p[ua] * uv_scale + o[0], p[va] * uv_scale + o[1]), col)
                for p in pts], mat)

    def at(a, va, i, vi, j, vj):
        p = Vector()
        p[a], p[i], p[j] = va, vi, vj
        return p

    for a in range(3):
        i, j = (a + 1) % 3, (a + 2) % 3
        for s in (-1, 1):
            poly([at(a, s * h[a], i, si * (h[i] - bv), j, sj * (h[j] - bv))
                  for si, sj in ((-1, -1), (1, -1), (1, 1), (-1, 1))])
            for s2 in (-1, 1):                                            # chamfer between faces a and i
                poly([at(a, s * h[a], i, s2 * (h[i] - bv), j, -(h[j] - bv)), at(a, s * h[a], i, s2 * (h[i] - bv), j, h[j] - bv),
                      at(a, s * (h[a] - bv), i, s2 * h[i], j, h[j] - bv), at(a, s * (h[a] - bv), i, s2 * h[i], j, -(h[j] - bv))])
    for sx in (-1, 1):
        for sy in (-1, 1):
            for sz in (-1, 1):
                poly([Vector((sx * h[0], sy * (h[1] - bv), sz * (h[2] - bv))), Vector((sx * (h[0] - bv), sy * h[1], sz * (h[2] - bv))),
                      Vector((sx * (h[0] - bv), sy * (h[1] - bv), sz * h[2]))])


def beam(b, p0, p1, w, d, mat=0, bevel=0.012):
    """Timber from p0 to p1. w = horizontal width, d = depth."""
    p0, p1 = Vector(p0), Vector(p1)
    x = (p1 - p0).normalized()
    ref = Vector((0, 0, 1)) if abs(x.z) < 0.95 else Vector((0, 1, 0))
    y = ref.cross(x).normalized()
    z = x.cross(y)
    cbox(b, (p0 + p1) / 2, ((p1 - p0).length, w, d), bevel, mat, Matrix((x, y, z)).transposed(), 0)


def prism(b, outline, y0, y1, mat=0):
    """Extrude an XZ outline (counter-clockwise seen from -Y) between y0 (front) and y1 (back)."""
    uv = lambda p: (p[0], p[1])
    b.face([b.vert((x, y0, z), uv((x, z))) for x, z in outline], mat)
    b.face([b.vert((x, y1, z), uv((x, z))) for x, z in reversed(outline)], mat)
    for (ax, az), (cx, cz) in zip(outline, outline[1:] + outline[:1]):
        b.face([b.vert(p, (p[0], p[2] + p[1])) for p in ((ax, y0, az), (ax, y1, az), (cx, y1, cz), (cx, y0, cz))], mat)


def text(b, body, height, cx, cz, y_front, y_back, mat):
    """Flat lettering on both faces of a board: readable from -Y at y_front and from +Y at y_back."""
    cu = bpy.data.curves.new("txt", "FONT")
    cu.body, cu.size, cu.align_x, cu.align_y, cu.resolution_u = body, height * 1.38, "CENTER", "CENTER", 2
    ob = bpy.data.objects.new("txt", cu)
    bpy.context.scene.collection.objects.link(ob)
    bpy.context.view_layer.update()
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    for s, y in ((1, y_front), (-1, y_back)):
        ids = [b.vert((cx + s * v.co.x, y, cz + v.co.y)) for v in me.vertices]
        for p in me.polygons:
            q = list(p.vertices) if p.normal.z > 0 else list(p.vertices)[::-1]
            b.face([ids[i] for i in q], mat)
    bpy.data.objects.remove(ob, do_unlink=True)
    bpy.data.curves.remove(cu)
    bpy.data.meshes.remove(me)


def rock(b, center, radii, seed, sub, mat=0, cube=None, moss=1.0, scoria=0.0, yaw=0.0, planes=14):
    """Fractured basalt lump. cube < 1 clips it towards a masonry block."""
    import bmesh
    rng = random.Random(seed)
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=sub, radius=1.0)
    cuts = [(Vector((rng.gauss(0, 1), rng.gauss(0, 1), rng.gauss(0.1, 0.8))).normalized(), rng.uniform(0.64, 0.88))
            for _ in range(planes)]
    off = Vector((seed * 7.3, seed * 3.1, seed * 5.7))
    for v in bm.verts:
        p = v.co.copy()
        if cube:
            p = Vector([max(-cube, min(cube, q)) / cube for q in p])
        else:
            for n, d in cuts:
                k = p.dot(n) - d
                if k > 0:
                    p -= n * k * 0.95
        v.co = p * (1.0 + (0.05 if cube else 0.09) * noise.noise(p * 2.1 + off) + 0.022 * noise.noise(p * 7.0 + off))
    bm.normal_update()
    R = Matrix.Rotation(yaw, 3, "Z")
    base = len(b.v)
    for v in bm.verts:
        p = Vector(center) + R @ Vector([v.co[i] * radii[i] for i in range(3)])
        p.z = max(p.z, 0.0)
        nz = 0.5 + 0.5 * noise.noise(v.co * 3.2 + off)
        g = 0.72 + 0.55 * nz
        basalt = Vector((0.142, 0.138, 0.137)) * g
        red = max(0.0, min(1.0, (0.5 + 0.5 * noise.noise(v.co * 1.6 - off) - 0.52) * 5.0)) * scoria
        rockc = basalt.lerp(Vector((0.240, 0.104, 0.068)) * g, red)        # oxidised cinder
        m = max(0.0, min(1.0, (v.normal.z + 0.8 * nz - 0.80) * 2.4)) * moss
        b.vert(p, (p.x, p.y), tuple(rockc.lerp(Vector((0.105, 0.172, 0.034)) * g, m)))
    for f in bm.faces:
        b.face([base + v.index for v in f.verts], mat)
    bm.free()


def finish(b, mats, sharp=34, rock_mat=None, use_col=False):
    """Seat at z = 0, box-project UVs for the rock slot only, and shade smooth with crisp creases."""
    b.nor = [None] * len(b.v)
    ob = b.build(mats, sharp=sharp, use_col=use_col)
    if rock_mat is not None:
        me, uv = ob.data, ob.data.uv_layers[0].data
        for p in me.polygons:
            if p.material_index == rock_mat:
                a = [abs(q) for q in p.normal]
                i, j = (0, 1) if a[2] >= max(a[0], a[1]) else ((1, 2) if a[0] > a[1] else (0, 2))
                for li in p.loop_indices:
                    co = me.vertices[me.loops[li].vertex_index].co
                    uv[li].uv = (co[i] * 1.1, co[j] * 1.1)
    return ob


# =====================================================================================
# 3. ASSETS
# =====================================================================================
def asset_balustrade(t):
    """3.0 m bay along X. Half piers at both ends let bays butt together; the lamp pillar stands in the middle."""
    b = v8.MB("tabor_balustrade_lamp")
    cbox(b, (0, 0, 0.07), (3.0, 0.46, 0.14), 0.020)
    cbox(b, (0, 0, 0.185), (3.0, 0.34, 0.09), 0.022)
    cbox(b, (0, 0, 0.895), (3.0, 0.24, 0.07), 0.018)
    cbox(b, (0, 0, 0.990), (3.0, 0.40, 0.12), 0.028)                      # moulded coping, top at 1.05 m
    for s in (-1, 1):
        cbox(b, (s * 1.41, 0, 0.545), (0.18, 0.30, 0.65), 0.016)          # end half pier
        cbox(b, (s * 1.41, 0, 0.545), (0.10, 0.325, 0.42), 0.010)         # raised panel
        for k in range(5):                                                # turned balusters
            x = s * (0.405 + k * 0.205)
            b.lathe([(0.066, 0.225), (0.066, 0.262), (0.044, 0.280), (0.052, 0.318), (0.076, 0.400), (0.079, 0.455),
                     (0.060, 0.560), (0.039, 0.680), (0.037, 0.740), (0.054, 0.762), (0.040, 0.786), (0.064, 0.815),
                     (0.064, 0.865)], 10, 0, center=(x, 0))
    cbox(b, (0, 0, 0.57), (0.50, 0.50, 1.14), 0.024)                      # lamp pillar
    for s in (-1, 1):
        cbox(b, (0, s * 0.250, 0.60), (0.30, 0.036, 0.62), 0.014)
    cbox(b, (0, 0, 1.165), (0.62, 0.62, 0.09), 0.030)
    cbox(b, (0, 0, 1.235), (0.44, 0.44, 0.06), 0.020)
    b.lathe([(0.0, 1.26), (0.155, 1.26), (0.155, 1.295), (0.090, 1.325), (0.072, 1.350), (0.110, 1.385), (0.168, 1.450),
             (0.190, 1.530), (0.182, 1.585), (0.205, 1.605), (0.205, 1.635), (0.120, 1.655), (0.070, 1.690),
             (0.0, 1.690)], 20, 0)                                        # cast urn
    flute = lambda a, z: 1.0 - 0.10 * (0.5 + 0.5 * math.cos(8 * a)) if 1.74 < z < 2.18 else 1.0
    b.lathe([(0.070, 1.68), (0.074, 1.71), (0.056, 1.735), (0.052, 1.75), (0.042, 2.17), (0.042, 2.19), (0.064, 2.205),
             (0.064, 2.225), (0.044, 2.245), (0.058, 2.285), (0.112, 2.325), (0.118, 2.350), (0.0, 2.352)], 32, 1, flute=flute)
    r = 0.235
    b.lathe([(max(5e-4, r * math.sin(math.pi * i / 14)), GLOBE_Y - r * math.cos(math.pi * i / 14)) for i in range(15)], 24, 2)
    b.lathe([(0.0, 2.768), (0.078, 2.772), (0.082, 2.792), (0.040, 2.815), (0.018, 2.840), (0.030, 2.868), (0.016, 2.900),
             (0.0, 2.935)], 14, 1)
    return finish(b, [v8.make_mat("Tabor_Cast_Concrete_1911", tex=t["concrete"], normal=t["concrete_n"], rough=0.88),
                      v8.make_mat("Tabor_Lamp_CastIron", (0.014, 0.022, 0.018), 0.42, 0.72),
                      v8.make_mat("Tabor_Lamp_FrostedGlobe", (0.93, 0.89, 0.80), 0.35, emission=((1.0, 0.72, 0.40), 1.0))])


def asset_bench(t):
    """Sitter faces Blender -Y (Godot +Z)."""
    b = v8.MB("tabor_stone_bench")
    for s in (-1, 1):
        rock(b, (s * 0.72, 0.02, 0.20), (0.17, 0.27, 0.22), 31 + s, 3, 0, cube=0.60, moss=0.75)
        rock(b, (s * 0.72, 0.375, 0.43), (0.15, 0.085, 0.40), 41 + s, 3, 0, cube=0.60, moss=0.75)
    for k in range(4):
        cbox(b, (0, -0.215 + k * 0.128, 0.455), (2.0, 0.116, 0.055), 0.010, 1)
    lean = Matrix.Rotation(math.radians(-13), 3, "X")
    for k in range(3):
        cbox(b, (0, 0.175 + 0.031 * k, 0.585 + 0.135 * k), (2.0, 0.045, 0.120), 0.009, 1, lean)
    return finish(b, [v8.make_mat("Tabor_Bench_Basalt", tex=t["basalt"], normal=t["basalt_n"], rough=0.90),
                      v8.make_mat("Tabor_Bench_Cedar", tex=t["cedar"], normal=t["cedar_n"], rough=0.74)],
                  rock_mat=0, use_col=True)


def asset_sign(t):
    """Double-sided. The arrow points along local +X; placement turns that towards the real summit."""
    b = v8.MB("tabor_trail_sign")
    for s in (-1, 1):
        cbox(b, (s * 0.62, 0, 1.06), (0.13, 0.13, 2.12), 0.016, 0, grain=2)
        cbox(b, (s * 0.62, 0, 2.135), (0.17, 0.17, 0.045), 0.014, 0)
        rock(b, (s * 0.62, 0, 0.05), (0.19, 0.18, 0.13), 53 + s, 2, 4, moss=0.9)
    for s in (-1, 1):                                                     # green header, one board per face
        cbox(b, (0, s * 0.0805, 1.83), (1.50, 0.029, 0.36), 0.010, 1)
        cbox(b, (0, s * 0.0805, 1.638), (1.50, 0.034, 0.022), 0.006, 3)
    text(b, "MT. TABOR PARK", 0.115, 0, 1.885, -0.0975, 0.0975, 3)
    text(b, "PORTLAND PARKS & RECREATION", 0.046, 0, 1.745, -0.0975, 0.0975, 3)
    prism(b, [(-0.68, 1.29), (0.66, 1.29), (0.84, 1.415), (0.66, 1.54), (-0.68, 1.54)], -0.095, -0.066, 2)   # brown arrow boards
    prism(b, [(-0.68, 1.29), (0.66, 1.29), (0.84, 1.415), (0.66, 1.54), (-0.68, 1.54)], 0.066, 0.095, 2)
    text(b, "SUMMIT TRAIL", 0.105, 0.0, 1.415, -0.0975, 0.0975, 3)
    cbox(b, (0, 0, 1.05), (1.24, 0.045, 0.26), 0.010, 2)
    text(b, "VOLCANIC CINDER CONE", 0.062, 0, 1.095, -0.0250, 0.0250, 3)
    text(b, "STAY ON TRAILS", 0.044, 0, 0.990, -0.0250, 0.0250, 3)
    return finish(b, [v8.make_mat("Tabor_Sign_Post", tex=t["cedar"], normal=t["cedar_n"], rough=0.80),
                      v8.make_mat("Tabor_Sign_ParksGreen", (0.022, 0.095, 0.045), 0.55),
                      v8.make_mat("Tabor_Sign_RoutedBrown", (0.105, 0.048, 0.022), 0.66),
                      v8.make_mat("Tabor_Sign_CreamLetter", (0.84, 0.78, 0.60), 0.60),
                      v8.make_mat("Tabor_Sign_Basalt", tex=t["basalt"], normal=t["basalt_n"], rough=0.90)],
                  rock_mat=4, use_col=True)


def asset_outcrop(t):
    b = v8.MB("tabor_basalt_outcrop")
    for c, r, seed, sub, yaw in (((-0.25, 0.05, 0.48), (1.00, 0.78, 0.86), 3, 4, 0.3),
                                 ((0.72, -0.22, 0.32), (0.72, 0.62, 0.62), 8, 3, 1.1),
                                 ((0.20, 0.62, 0.24), (0.66, 0.50, 0.46), 12, 3, 2.0),
                                 ((-1.00, -0.42, 0.16), (0.46, 0.42, 0.36), 21, 2, 0.7),
                                 ((0.12, -0.84, 0.10), (0.40, 0.33, 0.27), 27, 2, 2.6)):
        rock(b, c, r, seed, sub, 0, scoria=0.85, yaw=yaw)
    return finish(b, [v8.make_mat("Tabor_Outcrop_Basalt", tex=t["basalt"], normal=t["basalt_n"], rough=0.90)],
                  rock_mat=0, use_col=True, sharp=48)


def asset_shelter(t):
    """6.0 x 4.8 m slab, gabled shake roof, ridge along X."""
    b = v8.MB("tabor_picnic_shelter")
    CONC, WOOD, SHAKE, STONE, IRON = range(5)
    cbox(b, (0, 0, 0.17), (6.3, 5.1, 0.34), 0.030, CONC, uv_scale=0.6)
    tan, ridge = math.tan(math.radians(31)), 4.42
    roof = lambda y: ridge - abs(y) * tan
    for x in (-2.65, 0.0, 2.65):
        for s in (-1, 1):
            rock(b, (x, s * 2.05, 0.62), (0.27, 0.27, 0.32), int(60 + x * 3 + s), 3, STONE, cube=0.58, moss=0.55)
            cbox(b, (x, s * 2.05, 1.86), (0.20, 0.20, 1.94), 0.018, WOOD, grain=2)
            cbox(b, (x, s * 2.05, 0.975), (0.235, 0.235, 0.09), 0.006, IRON)
            for d in ((1, 0), (-1, 0)):
                if abs(x + d[0]) < 2.7:                                   # knee braces along the plate
                    beam(b, (x, s * 2.05, 2.20), (x + d[0] * 0.68, s * 2.05, 2.82), 0.10, 0.13, WOOD)
            beam(b, (x, s * 2.05, 2.20), (x, s * 1.40, 2.82), 0.10, 0.13, WOOD)
        beam(b, (x, -2.45, 2.90), (x, 2.45, 2.90), 0.16, 0.24, WOOD, 0.018)   # tie beam
        cbox(b, (x, 0, 3.62), (0.16, 0.16, 1.26), 0.014, WOOD, grain=2)       # king post
        for s in (-1, 1):
            beam(b, (x, s * 0.05, 3.12), (x, s * 1.02, roof(1.02) - 0.24), 0.11, 0.13, WOOD)
    for s in (-1, 1):
        beam(b, (-3.35, s * 2.05, 2.91), (3.35, s * 2.05, 2.91), 0.20, 0.22, WOOD, 0.018)
    beam(b, (-3.45, 0, ridge - 0.20), (3.45, 0, ridge - 0.20), 0.14, 0.24, WOOD, 0.016)
    for i in range(10):                                                   # exposed rafters
        x = -3.33 + i * 0.74
        for s in (-1, 1):
            beam(b, (x, 0, roof(0) - 0.105), (x, s * 2.92, roof(2.92) - 0.105), 0.075, 0.15, WOOD, 0.008)
    slope = math.hypot(3.05, 3.05 * tan)
    u = Vector((0, 3.05, -3.05 * tan)) / slope
    for s in (-1, 1):
        d = Vector((0, s * u.y, u.z))
        mid = Vector((0, 0, ridge)) + d * slope * 0.5
        rot = Matrix((Vector((1, 0, 0)), -d * s, Vector((1, 0, 0)).cross(-d * s))).transposed()
        cbox(b, mid - Vector((0, 0, 0.005)), (6.95, slope, 0.040), 0.006, WOOD, rot, 0)   # decking
        n = 11                                                            # lapped shake courses
        for k in range(n):
            c = Vector((0, 0, ridge + 0.040)) + d * (slope * (k + 0.5) / n + 0.035)
            tilt = Matrix.Rotation(s * math.radians(4.0), 3, "X")
            cbox(b, c, (7.05, slope / n + 0.10, 0.030), 0.005, SHAKE, tilt @ rot, 0, uv_scale=0.9)
    for s in (-1, 1):
        cbox(b, (0, s * 0.075, ridge + 0.075), (7.08, 0.19, 0.030), 0.005, SHAKE, Matrix.Rotation(-s * math.radians(31), 3, "X"), 0)
        for e in (-1, 1):                                                 # barge boards
            beam(b, (e * 3.50, 0, ridge - 0.075), (e * 3.50, s * 3.06, roof(3.06) - 0.075), 0.045, 0.22, WOOD, 0.008)
    return finish(b, [v8.make_mat("Tabor_Shelter_Slab", tex=t["concrete"], normal=t["concrete_n"], rough=0.90),
                      v8.make_mat("Tabor_Shelter_Timber", tex=t["cedar"], normal=t["cedar_n"], rough=0.76),
                      v8.make_mat("Tabor_Shelter_Shake", tex=t["shake"], rough=0.92),
                      v8.make_mat("Tabor_Shelter_Basalt", tex=t["basalt"], normal=t["basalt_n"], rough=0.90),
                      v8.make_mat("Tabor_Shelter_Iron", (0.02, 0.02, 0.022), 0.5, 0.8)],
                  rock_mat=3, use_col=True)


# =====================================================================================
# 4. WORLD SURFACES (read-only)
# =====================================================================================
def load_bvh(glb, keep_obj, keep_mat=lambda m: True):
    """BVH of the faces east of bx = 1500 whose object and material names pass the filters."""
    p = OUT_GLB / glb
    if not p.exists():
        raise RuntimeError(f"{p} is missing: build the base world first")
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(p))
    new = [o for o in bpy.data.objects if o not in before]
    verts, faces = [], []
    for o in new:
        if o.type != "MESH" or not keep_obj(o.name):
            continue
        me, mw = o.data, o.matrix_world
        ok = [keep_mat(m.name if m else "") for m in me.materials] or [True]
        co = [mw @ v.co for v in me.vertices]
        idx = {}
        for f in me.polygons:
            if ok[f.material_index] and max(co[i].x for i in f.vertices) > 1500:
                q = []
                for i in f.vertices:
                    if i not in idx:
                        idx[i] = len(verts)
                        verts.append(co[i])
                    q.append(idx[i])
                faces.append(q)
    for o in new:
        bpy.data.objects.remove(o, do_unlink=True)
    if not faces:
        raise RuntimeError(f"{glb}: no faces matched near Mt. Tabor")
    print(f"  {glb}: {len(faces)} faces near Mt. Tabor", flush=True)
    return BVHTree.FromPolygons(verts, faces)


def drop_ray(bvh, x, y):
    h = bvh.ray_cast(Vector((x, y, 600.0)), Vector((0, 0, -1)))
    return h[0].z if h[0] else None


class Segs:
    """Clearance to a set of polylines, each with its own half-width."""

    def __init__(self, lines):
        a, d, w = [], [], []
        for pts, hw in lines:
            for p, q in zip(pts, pts[1:]):
                a.append(p)
                d.append((q[0] - p[0], q[1] - p[1]))
                w.append(hw)
        self.a, self.d, self.w = np.array(a, float), np.array(d, float), np.array(w, float)
        self.l2 = np.maximum((self.d ** 2).sum(1), 1e-9)

    def clearance(self, x, y):
        rx, ry = x - self.a[:, 0], y - self.a[:, 1]
        t = np.clip((rx * self.d[:, 0] + ry * self.d[:, 1]) / self.l2, 0, 1)
        return float((np.hypot(rx - t * self.d[:, 0], ry - t * self.d[:, 1]) - self.w).min())


# =====================================================================================
# 5. PLACEMENT
# =====================================================================================
def build_placement():
    rng = random.Random(1911)     # Reservoirs 5 and 6 were completed in 1911
    proj = LocalProjection(45.510639853548, -122.62234398286)
    dem = DEMSampler(bpy, DATA / "dem_fma9.tif", proj)
    x_max = dem.xmax - 8.0        # keep props off the edge of the rendered world
    terrain = load_bvh("terrain_roads_v4.glb", lambda n: n.startswith("Terrain_"), lambda m: "Plinth" not in m)
    landmark = load_bvh("landmarks_v4.glb", lambda n: "MtTabor" in n)
    asphalt = load_bvh("roads_v7_seamless.glb", lambda n: n.startswith("Roads_"), lambda m: "Asphalt" in m)

    osm = json.loads((DATA / "osm_fma9.json").read_text())["elements"]
    nodes = {e["id"]: proj.ll_to_xy(e["lon"], e["lat"]) for e in osm if e["type"] == "node"}
    ways = {e["id"]: e for e in osm if e["type"] == "way"}

    def way_xy(e):
        return [nodes[i] for i in e["nodes"] if i in nodes]

    def ring(pts):
        return pts[:-1] if pts[0] == pts[-1] else pts

    parks = [ring(way_xy(ways[i])) for i in PARK_OUTER_WAYS]
    park = parks[0]
    in_park = lambda x, y: any(point_in_poly_xy(x, y, p) for p in parks)
    basins = {k: ring(way_xy(ways[i])) for k, i in RES_WAYS.items()}
    peak = proj.ll_to_xy(PEAK_LL[1], PEAK_LL[0])

    def ground(x, y):
        z = drop_ray(terrain, x, y)
        return z if z is not None else -1e3

    # --- drives, trails and everything else to respect ---
    drives, trails, paved, keepout, junction = [], [], [], [], {}
    near_park = lambda p: 1560 < p[0] < 2250 and -640 < p[1] < 720
    for e in ways.values():
        tg, pts = e.get("tags", {}), way_xy(e)
        if len(pts) < 2 or not any(near_park(p) for p in pts):
            continue
        hw = tg.get("highway", "").replace("_link", "")
        if hw in DRIVE_HW:
            drives.append((pts, DRIVE_HW[hw]))
        elif hw in TRAIL_HW:
            trails.append((pts, TRAIL_HW[hw]))
            if tg.get("surface") in ("concrete", "paved", "asphalt"):
                paved.append(pts)
        elif (tg.get("leisure") in ("pitch", "playground", "garden") or "building" in tg) and len(pts) > 3:
            keepout.append(ring(pts))
            continue
        if hw in DRIVE_HW or hw in TRAIL_HW:
            for i in e["nodes"]:
                if i in nodes:
                    junction[i] = junction.get(i, 0) + 1
    D, T = Segs(drives), Segs(trails)
    KO = Segs([(k + [k[0]], 0.0) for k in keepout])
    B = {k: Segs([(r + [r[0]], 0.0)]) for k, r in basins.items()}
    EDGE = Segs([(p + [p[0]], 0.0) for p in parks])

    v4 = json.loads((ROOT / "godot_sim/data/sim_v4_instances.json").read_text())
    trees = np.array([(r[0], -r[2]) for k in ("conifers", "broadleaves") for r in v4[k] if near_park((r[0], -r[2]))])
    firs = [(r[0], -r[2]) for r in v4["conifers"] if in_park(r[0], -r[2]) and r[0] < x_max]
    obbs = [b for b in v4["building_obbs"] if near_park((b[0], -b[1])) and math.hypot(b[2], b[3]) < 160]
    living = json.loads((ROOT / "godot_sim/data/living_city_props.json").read_text())
    old_tables = [(r[0], -r[2]) for r in living["props"]["picnic_table_park"] if near_park((r[0], -r[2]))] \
        if "props" in living else [(r[0], -r[2]) for r in living.get("picnic_table_park", []) if near_park((r[0], -r[2]))]
    print(f"  OSM: {len(drives)} drives, {len(trails)} trails, {len(keepout)} keep-outs; {len(trees)} rendered trees "
          f"({len(firs)} park conifers), {len(obbs)} buildings, {len(old_tables)} existing picnic tables", flush=True)

    def in_building(x, y, m):
        for b in obbs:
            dx, dz = x - b[0], -y - b[1]
            for s in (1, -1):                                             # either yaw sign: conservative
                c, sn = math.cos(b[4]), s * math.sin(b[4])
                if abs(dx * c - dz * sn) < b[2] / 2 + m and abs(dx * sn + dz * c) < b[3] / 2 + m:
                    return True
        return False

    def tree_gap(x, y):
        return float(np.hypot(trees[:, 0] - x, trees[:, 1] - y).min())

    def clear(x, y, drive=1.2, trail=0.5, trunk=1.0, basin=2.0, r=0.5):
        """All margins are measured from the prop centre to the edge of the obstacle."""
        if not (x < x_max and in_park(x, y)) or EDGE.clearance(x, y) < 1.0:
            return False
        if D.clearance(x, y) < drive or T.clearance(x, y) < trail or tree_gap(x, y) < trunk:
            return False
        for k, ring_ in basins.items():                                   # Reservoir 6 also carries a 4.2 m landmark wall
            if point_in_poly_xy(x, y, ring_) or B[k].clearance(x, y) < basin + (3.8 if k == 6 else 0.0):
                return False
        if KO.clearance(x, y) < 1.5 or any(point_in_poly_xy(x, y, k) for k in keepout) or in_building(x, y, 2.0):
            return False
        for a in range(8):
            px, py = x + r * math.cos(a * math.pi / 4), y + r * math.sin(a * math.pi / 4)
            if drop_ray(landmark, px, py) is not None or drop_ray(asphalt, px, py) is not None:
                return False
        return ground(x, y) > 0

    placed = [(x, y, 1.6) for x, y in old_tables]

    def free(x, y, r):
        return all((x - a) ** 2 + (y - c) ** 2 >= (r + q) ** 2 for a, c, q in placed)

    def fill(label, want, gen, ok, radius, tries=80000):
        got = []
        for _ in range(tries):
            if len(got) == want:
                return got
            x, y = gen()
            if free(x, y, radius) and ok(x, y):
                got.append((x, y))
                placed.append((x, y, radius))
        raise RuntimeError(f"{label}: only {len(got)} of {want} placed")

    def footprint(x, y, yaw, hx, hy, surf=ground):
        c, s = math.cos(yaw), math.sin(yaw)
        z = [surf(x + u * hx * c - v * hy * s, y + u * hx * s + v * hy * c) for u in (-1, 0, 1) for v in (-1, 0, 1)]
        return min(z), max(z)

    def row(p, yaw, scale, seat=None, normal=None):
        z = dem.sample(*p)
        g = ground(*p) if seat is None else seat
        r = [round(p[0], 3), round(z, 3), round(-p[1], 3), round(yaw % math.tau, 4), round(scale, 3), round(g - z, 3)]
        return r + ([round(normal[0], 3), round(-normal[1], 3)] if normal else [])

    def slope_normal(x, y, e=1.2):
        n = Vector((ground(x - e, y) - ground(x + e, y), ground(x, y - e) - ground(x, y + e), 2 * e)).normalized()
        return n

    def along(pts, step):
        """(x, y, tangent) every `step` metres of a closed ring."""
        r, out, s, acc = pts + [pts[0]], [], 0.0, 0.0
        for a, c in zip(r, r[1:]):
            L = math.hypot(c[0] - a[0], c[1] - a[1])
            while s <= acc + L:
                f = (s - acc) / L
                out.append((a[0] + (c[0] - a[0]) * f, a[1] + (c[1] - a[1]) * f, math.atan2(c[1] - a[1], c[0] - a[0])))
                s += step
            acc += L
        return out

    def spread_out(cand, n, seeds=()):
        """Farthest-point selection."""
        xy, pick = np.array([c[:2] for c in cand]), list(seeds)
        if not pick:
            pick = [0]
        while len(pick) < n:
            d = np.min([np.hypot(xy[:, 0] - xy[i, 0], xy[:, 1] - xy[i, 1]) for i in pick], axis=0)
            i = int(np.argmax(d))
            if d[i] < 1.0:
                raise RuntimeError(f"spread_out: only {len(pick)} of {n} distinct spots")
            pick.append(i)
        return [cand[i] for i in pick]

    out = {}

    def basin_lining(r, seg, level):
        """Sloped concrete lining from the OSM rim to the waterline, plus a 0.5 m coping. The rendered terrain is a
        ~13 m grid, so without this the waterline is a sawtooth of its triangles."""
        x0, x1 = min(p[0] for p in r), max(p[0] for p in r)
        y0, y1 = min(p[1] for p in r), max(p[1] for p in r)
        inside = [(x, y, seg.clearance(x, y)) for x in np.arange(x0, x1, 2.0) for y in np.arange(y0, y1, 2.0)
                  if point_in_poly_xy(x, y, r)]
        inset = min(18.0, max(c for x, y, c in inside if ground(x, y) > level - 0.03) + 0.5)
        ccw = sum(a[0] * c[1] - c[0] * a[1] for a, c in zip(r, r[1:] + r[:1])) > 0
        rim = []
        for a, c in zip(r, r[1:] + r[:1]):                                # keep every OSM corner
            L = math.hypot(c[0] - a[0], c[1] - a[1])
            n = max(1, round(L / 2.5))
            rim += [(a[0] + (c[0] - a[0]) * i / n, a[1] + (c[1] - a[1]) * i / n) for i in range(n)]
        m = len(rim)
        nor = []
        for i in range(m):
            a, c = rim[i - 1], rim[(i + 1) % m]
            L = math.hypot(c[0] - a[0], c[1] - a[1])
            q = ((c[1] - a[1]) / L, -(c[0] - a[0]) / L)
            nor.append(q if ccw else (-q[0], -q[1]))
        top = np.array([max(ground(x, y), ground(x + 0.5 * u, y + 0.5 * v), level + 0.15) + 0.06
                        for (x, y), (u, v) in zip(rim, nor)])
        rx, ry = np.array([p[0] for p in rim]), np.array([p[1] for p in rim])

        def height(x, y, c):
            d = np.hypot(rx - x, ry - y)
            w = 1.0 / (d + 0.3) ** 3                                      # rim height, blended along the edge
            z = float((w * top).sum() / w.sum())
            f = min(1.0, c / inset)
            return z + (level - z) * f if c >= inset else max(z + (level - z) * f, ground(x, y) + 0.05)

        pv = [Vector(p) for p in rim]
        step = 2.0
        for x in np.arange(x0, x1, step):
            for y in np.arange(y0, y1, step):
                if point_in_poly_xy(x, y, r):
                    c = seg.clearance(x, y)
                    if 1.0 < c < inset + 8.0:
                        pv.append(Vector((x, y)))
        vs, _, fs, *_ = delaunay_2d_cdt(pv, [(i, (i + 1) % m) for i in range(m)], [], 0, 1e-4)
        verts, tris = [], []
        for v in vs:
            c = seg.clearance(v.x, v.y)
            # Past the waterline the slab dives under the water, still draped over any terrain that would surface
            verts.append((v.x, v.y, height(v.x, v.y, c) if c < inset else
                          max(level - 0.10 * (c - inset), min(ground(v.x, v.y) + 0.05, level + 0.5))))
        for i in range(m):
            verts[i] = (*rim[i], float(top[i]))
        for f in fs:
            a, c, d = (vs[i] for i in f)
            q = (a + c + d) / 3
            if point_in_poly_xy(q.x, q.y, r) and max((a - c).length, (c - d).length, (d - a).length) < 7.0:
                tris += list(f) if (c - a).cross(d - a) < 0 else [f[0], f[2], f[1]]

        def strip(pa, pb):                                                # own vertices per strip: crisp edges
            base = len(verts)
            verts.extend(pa + pb)
            for i in range(m):
                j = (i + 1) % m
                q = (base + i, base + j, base + m + j, base + m + i)
                tris.extend((q[0], q[1], q[2], q[0], q[2], q[3]) if ccw else (q[0], q[2], q[1], q[0], q[3], q[2]))

        off = lambda d: [(x + u * d, y + v * d) for (x, y), (u, v) in zip(rim, nor)]
        o = off(0.5)
        # inner riser, coping top, outer skirt: each listed so its front face (clockwise in Godot) looks outwards
        strip([(x, y, float(z)) for (x, y), z in zip(rim, top)], [(x, y, float(z) + 0.14) for (x, y), z in zip(rim, top)])
        strip([(x, y, float(z) + 0.14) for (x, y), z in zip(rim, top)], [(x, y, float(z) + 0.14) for (x, y), z in zip(o, top)])
        strip([(x, y, float(z) + 0.14) for (x, y), z in zip(o, top)], [(x, y, float(z) - 0.9) for (x, y), z in zip(o, top)])
        band = [(x, y, c) for x, y, c in inside if 1.0 < c < inset - 1.0]
        tree = BVHTree.FromPolygons([Vector(v) for v in verts], [tris[i:i + 3] for i in range(0, len(tris), 3)])
        poke = np.mean([(drop_ray(tree, x + 0.7, y + 0.6) or 1e3) < ground(x + 0.7, y + 0.6) for x, y, c in band])
        return verts, tris, inset, float(poke)

    # --- reservoirs: water level, surface mesh with per-vertex distance to the visible shoreline ---
    reservoirs = []
    rd = lambda pts: [[round(x, 3), round(-y, 3)] for x, y in pts]
    for k, r in basins.items():
        x0, x1 = min(p[0] for p in r), max(p[0] for p in r)
        y0, y1 = min(p[1] for p in r), max(p[1] for p in r)
        inner = [(x, y) for x in np.arange(x0, x1, 4.0) for y in np.arange(y0, y1, 4.0)
                 if point_in_poly_xy(x, y, r) and B[k].clearance(x, y) > 14]
        zs = np.array([dem.sample(*p) for p in inner])
        level = round(float(np.percentile(zs, 50)), 3)                    # LiDAR returns off the basin are dead flat
        pv = [Vector(p) for p in r]
        pe = [(i, (i + 1) % len(r)) for i in range(len(r))]
        for x in np.arange(x0 + 2, x1, 5.0):
            for y in np.arange(y0 + 2, y1, 5.0):
                if point_in_poly_xy(x, y, r) and B[k].clearance(x, y) > 1.5:
                    pv.append(Vector((x, y)))
        vs, _, fs, *_ = delaunay_2d_cdt(pv, pe, [], 0, 1e-4)
        tris, area = [], 0.0
        for f in fs:
            a, c, d = (vs[i] for i in f)
            m = (a + c + d) / 3
            if point_in_poly_xy(m.x, m.y, r):
                cr = (c - a).cross(d - a)
                area += abs(cr) / 2
                tris += list(f) if cr < 0 else [f[0], f[2], f[1]]         # clockwise from above once z = -by
        lv, lt, inset, poke = basin_lining(r, B[k], level)
        shore = [max(0.0, B[k].clearance(v.x, v.y) - inset) for v in vs]
        print(f"  Reservoir {k}: level {level:.3f} m (DEM floor p0/p50/p95 {zs.min():.3f}/{np.percentile(zs, 50):.3f}/"
              f"{np.percentile(zs, 95):.3f}), outline {area:.0f} m2, water {len(vs)} verts / {len(tris) // 3} tris, "
              f"lining {len(lv)} verts / {len(lt) // 3} tris, waterline {inset:.1f} m inside the rim, "
              f"terrain pokes through {poke * 100:.1f}% of it", flush=True)
        reservoirs.append({
            "number": k, "name": f"City of Portland Reservoir Number {k}", "rendered": True,
            "source": f"data/osm_fma9.json way {RES_WAYS[k]}", "elevation_source": "data/dem_fma9.tif basin floor (p50)",
            "level": level, "center": [round((x0 + x1) / 2, 3), level, round(-(y0 + y1) / 2, 3)],
            "bounds": {"xmin": round(x0, 3), "xmax": round(x1, 3), "zmin": round(-y1, 3), "zmax": round(-y0, 3)},
            "area_m2": round(area, 1), "outline": rd(r),
            "mesh": {"verts": [[round(v.x, 2), round(-v.y, 2), round(s, 2)] for v, s in zip(vs, shore)], "tris": tris},
            "waterline_inset": round(inset, 2),
            "lining": {"verts": [[round(x, 2), round(z, 3), round(-y, 2)] for x, y, z in lv], "tris": lt},
        })
    r1 = [proj.ll_to_xy(lo, la) for la, lo in RES1_LL]
    a1 = abs(sum(a[0] * c[1] - c[0] * a[1] for a, c in zip(r1, r1[1:] + r1[:1]))) / 2
    bx, by = [p[0] for p in r1], [p[1] for p in r1]
    reservoirs.insert(0, {
        "number": 1, "name": "City of Portland Reservoir Number 1", "rendered": False,
        "note": "East of the DEM and rendered terrain (both end at gx = 2126): reference data only",
        "source": f"embedded ring of OSM way {RES1_WAY} (absent from data/osm_fma9.json)",
        "elevation_source": "OSM ele tag (no DEM coverage)", "level": RES1_OSM_ELE,
        "center": [round((min(bx) + max(bx)) / 2, 3), RES1_OSM_ELE, round(-(min(by) + max(by)) / 2, 3)],
        "bounds": {"xmin": round(min(bx), 3), "xmax": round(max(bx), 3), "zmin": round(-max(by), 3), "zmax": round(-min(by), 3)},
        "area_m2": round(a1, 1), "outline": rd(r1),
    })

    # --- 48 balustrades: 26 on the Reservoir 6 landmark wall, 22 on the Reservoir 5 rim ---
    def deck(x, y):
        z = [q for q in (drop_ray(landmark, x, y), drop_ray(terrain, x, y)) if q is not None]
        return max(z) if z else -1e3

    bal, r6 = [], basins[6]
    wx0, wx1, wy0, wy1 = 1638.5, 1835.5, -65.5, 213.5                     # wall centrelines, scripts/build_landmarks.py
    spots = [(x, -34 + 32 * i, math.pi / 2) for x in (wx0, wx1) for i in range(8)]   # midway between the landmark lamps
    spots += [(1657.0 + 40 * i, y, 0.0) for y in (wy0, wy1) for i in range(5)]
    for x, y, yaw in spots:
        best = None
        for s in sorted(np.arange(-7, 7.1, 0.5), key=abs):                # slide along the wall if something is in the way
            px, py = x + s * math.cos(yaw), y + s * math.sin(yaw)
            lo, hi = footprint(px, py, yaw, 1.5, 0.23, deck)
            if hi - lo < 0.30 and D.clearance(px, py) > 1.8 and tree_gap(px, py) > 0.9:
                best = (px, py, yaw, lo)
                break
        if best is None:
            raise RuntimeError(f"Reservoir 6 balustrade at {x:.0f},{y:.0f}: no level wall top")
        bal.append(best)
    rim = []
    r5 = basins[5]
    for x, y, tan in along(r5, 1.0):
        for off in (1.2, 1.8, 2.6, 3.4):
            nx, ny = math.sin(tan), -math.cos(tan)
            if point_in_poly_xy(x + nx * 0.5, y + ny * 0.5, r5):
                nx, ny = -nx, -ny
            px, py = x + nx * off, y + ny * off
            lo, hi = footprint(px, py, tan, 1.5, 0.23)
            if (hi - lo < 0.55 and lo > reservoirs[2 if reservoirs[2]["number"] == 5 else 1]["level"] + 0.6
                    and clear(px, py, 1.8, 0.35, 0.9, 0.9, 1.5)):
                rim.append((px, py, tan, lo))
                break
    pick = spread_out(rim, 22)
    gap5 = min(math.hypot(a[0] - c[0], a[1] - c[1]) for i, a in enumerate(pick) for c in pick[:i])
    bal += pick
    print(f"  Balustrades: {len(spots)} on the Reservoir 6 wall, {len(pick)} on the Reservoir 5 rim "
          f"({len(rim)} candidates, closest pair {gap5:.1f} m)", flush=True)
    out["balustrades"] = [row(p[:2], p[2], 1.0, p[3] - 0.02) for p in bal]
    placed += [(p[0], p[1], 1.6) for p in bal]

    # --- 2 timber shelters on the two best high, level, treeless benches of land ---
    cand = []
    for x in np.arange(1900, x_max - 5, 3.0):
        for y in np.arange(-560, 640, 3.0):
            z = ground(x, y)
            if z < 128 or not clear(x, y, 5.5, 4.2, 4.3, 6.0, 4.4):
                continue
            for yaw in (0.0, math.pi / 4, math.pi / 2, 3 * math.pi / 4):
                lo, hi = footprint(x, y, yaw, 3.15, 2.55)
                if hi - lo < 0.60:
                    cand.append((z - 12 * (hi - lo), x, y, yaw, lo, hi))
    cand.sort(reverse=True)
    shelters = []
    for c in cand:
        if all(math.hypot(c[1] - s[1], c[2] - s[2]) > 120 for s in shelters):
            shelters.append(c)
            if len(shelters) == 2:
                break
    if len(shelters) < 2:
        raise RuntimeError(f"shelters: only {len(shelters)} sites from {len(cand)} candidates")
    for s in shelters:
        print(f"  Shelter at ({s[1]:.0f}, {s[2]:.0f}), ground {s[4]:.1f} m, {s[5] - s[4]:.2f} m fall across the slab", flush=True)
    # The slab is 0.34 m thick: lift it so the high corner never floods the floor and the low edge stays grounded
    out["shelters"] = [row((s[1], s[2]), s[3], 1.0, max(s[4] - 0.03, s[5] - 0.30)) for s in shelters]
    placed += [(s[1], s[2], 4.3) for s in shelters]

    # --- 16 historic globe lamps along the paved walks ---
    cand = []
    for l in paved:
        pts = v8.resample(l, 2.0)
        for a, c in zip(pts, pts[2:]):
            L = math.hypot(c[0] - a[0], c[1] - a[1]) or 1.0
            m = ((a[0] + c[0]) / 2, (a[1] + c[1]) / 2)
            for s in (-1, 1):
                p = (m[0] - s * (c[1] - a[1]) / L * 2.1, m[1] + s * (c[0] - a[0]) / L * 2.1)
                if clear(*p, 1.2, 0.6, 1.0, 1.5, 0.3) and free(*p, 2.0):
                    cand.append(p)
    lamps = spread_out(cand, WANT["trail_lamps"])
    out["trail_lamps"] = [row(p, rng.uniform(0, math.tau), 1.0) for p in lamps]
    placed += [(x, y, 0.6) for x, y in lamps]

    # --- 14 trailhead signs at real OSM trail junctions, arrow turned towards the summit ---
    cand = []
    for i, n in junction.items():
        x, y = nodes[i]
        if n < 2 or not in_park(x, y) or x > x_max or T.clearance(x, y) > 0.5:
            continue
        yaw = math.atan2(peak[1] - y, peak[0] - x)
        for d in (2.6, 3.2, 4.0, 5.0):
            hit = None
            for a in range(16):
                p = (x + d * math.cos(a * math.pi / 8), y + d * math.sin(a * math.pi / 8))
                lo, hi = footprint(*p, yaw, 0.75, 0.2)
                if hi - lo < 0.40 and clear(*p, 1.4, 0.9, 1.1, 3.0, 0.9) and free(*p, 1.2):
                    hit = (*p, yaw, lo)
                    break
            if hit:
                cand.append(hit)
                break
    signs = spread_out(cand, WANT["trail_signs"])
    out["trail_signs"] = [row(p[:2], p[2], 1.0, p[3] - 0.02) for p in signs]
    placed += [(p[0], p[1], 1.2) for p in signs]
    print(f"  Signs: {len(signs)} of {len(cand)} usable junctions", flush=True)

    # --- 24 overlook benches: 9 facing water, 15 facing the steepest view downhill ---
    def bench_row(p, face):
        yaw = math.atan2(face[0], -face[1])                               # local -Y looks along `face`
        lo, hi = footprint(*p, yaw, 0.95, 0.35)
        return (row(p, yaw, 1.0, lo - 0.01), hi - lo)

    benches, water_side = [], []
    for k, want, zmin in ((5, 6, 125.2), (6, 3, 96.0)):                   # Reservoir 6: only from above its 95.3 m wall
        r, got = basins[k], []
        for x, y, tan in along(r, 2.0):
            for off in np.arange(3.5, 22.0, 1.5):
                nx, ny = math.sin(tan), -math.cos(tan)
                if point_in_poly_xy(x + nx * 0.5, y + ny * 0.5, r):
                    nx, ny = -nx, -ny
                p = (x + nx * off, y + ny * off)
                if ground(*p) < zmin or not clear(*p, 1.8, 0.8, 1.3, 2.6, 1.0) or not free(*p, 1.3) or in_building(*p, 7.0) \
                        or min(math.hypot(p[0] - q[0], p[1] - q[1]) for q in bal) < 7.5 \
                        or any(in_building(p[0] - nx * d, p[1] - ny * d, 1.5) for d in range(2, int(off) + 30, 2)):
                    continue
                rw, sp = bench_row(p, (-nx, -ny))
                if sp < 0.26:
                    got.append((*p, rw))
                    break
        pick = spread_out(got, want)
        water_side += pick
        placed += [(p[0], p[1], 4.0) for p in pick]
    benches += [p[2] for p in water_side]
    tl = [p for l, _ in trails for p in v8.resample(l, 1.0) if p[0] < x_max and in_park(*p)]
    dl = [p for l, _ in drives for p in v8.resample(l, 1.0) if p[0] < x_max and in_park(*p)]
    view = []
    for _ in range(9000):
        x, y = rng.choice(tl)
        a, d = rng.uniform(0, math.tau), rng.uniform(2.2, 4.5)
        p = (x + d * math.cos(a), y + d * math.sin(a))
        z = dem.sample(*p)
        if z < 112 or not free(*p, 1.3) or not clear(*p, 1.8, 0.8, 1.3, 6.0, 1.0):
            continue
        drop, f = max((z - dem.sample(p[0] + 30 * math.cos(q), p[1] + 30 * math.sin(q)), q) for q in np.arange(0, math.tau, 0.2))
        if drop < 5:
            continue
        rw, sp = bench_row(p, (math.cos(f), math.sin(f)))
        if sp < 0.26:
            view.append((*p, rw))
    pick = spread_out(view, WANT["benches"] - len(benches))
    benches += [p[2] for p in pick]
    placed += [(p[0], p[1], 1.3) for p in pick]
    out["benches"] = benches
    print(f"  Benches: {len(water_side)} over the reservoirs, {len(pick)} downhill overlooks ({len(view)} candidates)", flush=True)

    # --- 22 picnic tables: 8 around the shelters, 14 on level lawn near trails ---
    yaws = {}

    def table_ok(margin):
        def ok(x, y):
            yaw = rng.uniform(0, math.tau)
            lo, hi = footprint(x, y, yaw, 1.0, 0.85)
            if hi - lo > 0.24 or not clear(x, y, 2.4, 1.3, 2.0, 5.0, 1.3) or (margin and T.clearance(x, y) > 14):
                return False
            yaws[(x, y)] = (yaw, lo)
            return True
        return ok

    def by_shelter():
        s = rng.choice(shelters)
        a, d = rng.uniform(0, math.tau), rng.uniform(6.5, 24)
        return s[1] + d * math.cos(a), s[2] + d * math.sin(a)

    tb = fill("picnic tables (shelters)", 8, by_shelter, table_ok(False), 1.9)
    tb += fill("picnic tables (lawns)", 14, lambda: (rng.uniform(1610, x_max), rng.uniform(-570, 645)), table_ok(True), 5.0)
    out["picnic_tables"] = [row(p, yaws[p][0], rng.uniform(0.97, 1.03), yaws[p][1] - 0.01) for p in tb]
    placed[-14:] = [(x, y, 1.6) for x, y, _ in placed[-14:]]

    # --- 85 basalt outcrops breaking through the steep cinder-cone slopes ---
    steep = []
    while len(steep) < 30:
        x, y = rng.uniform(1840, x_max), rng.uniform(-420, 620)
        if in_park(x, y) and ground(x, y) > 90 and slope_normal(x, y, 3.0).z < 0.955 and clear(x, y, 2.5, 1.6, 1.5, 4.0, 1.4):
            steep.append((x, y))

    def by_steep():
        s = rng.choice(steep)
        return s[0] + rng.gauss(0, 5.0), s[1] + rng.gauss(0, 5.0)

    oc = fill("outcrops", 85, by_steep, lambda x, y: clear(x, y, 2.4, 1.5, 1.4, 4.0, 1.4) and slope_normal(x, y, 2.0).z < 0.972, 1.15)
    rows = []
    for p in oc:
        s = rng.choice((rng.uniform(0.50, 0.85), rng.uniform(0.80, 1.25)))
        n = Vector((0, 0, 1)).lerp(slope_normal(*p, 1.5), 0.6).normalized()
        rows.append(row(p, rng.uniform(0, math.tau), s, ground(*p) - 0.14 * s, n))
    out["outcrops"] = rows

    # --- 110 rhododendrons lining trails and drives ---
    def beside(pts, d0, d1):
        def gen():
            x, y = rng.choice(pts)
            a, d = rng.uniform(0, math.tau), rng.uniform(d0, d1)
            return x + d * math.cos(a), y + d * math.sin(a)
        return gen

    rh = fill("rhododendrons (trails)", 66, beside(tl, 2.8, 6.0), lambda x, y: clear(x, y, 2.0, 1.4, 1.2, 3.0, 1.1), 1.15)
    rh += fill("rhododendrons (drives)", 44, beside(dl, 4.8, 8.5), lambda x, y: clear(x, y, 2.0, 1.4, 1.2, 3.0, 1.1), 1.15)
    out["rhododendrons"] = [row(p, rng.uniform(0, math.tau), rng.uniform(0.78, 1.20), footprint(*p, 0.0, 0.5, 0.5)[0]) for p in rh]

    # --- 520 sword ferns: conifer understorey plus skirts around the outcrops ---
    def by_fir():
        x, y = rng.choice(firs)
        a, d = rng.uniform(0, math.tau), math.sqrt(rng.uniform(0.9 ** 2, 5.5 ** 2))
        return x + d * math.cos(a), y + d * math.sin(a)

    def by_rock():
        x, y = rng.choice(oc)
        a, d = rng.uniform(0, math.tau), rng.uniform(1.7, 3.6)
        return x + d * math.cos(a), y + d * math.sin(a)

    fern_ok = lambda x, y: clear(x, y, 1.3, 0.75, 0.75, 2.0, 0.7)
    fe = fill("ferns (conifers)", 400, by_fir, fern_ok, 0.45) + fill("ferns (outcrops)", 120, by_rock, fern_ok, 0.45)
    out["ferns"] = [row(p, rng.uniform(0, math.tau), rng.uniform(0.75, 1.35), ground(*p) - 0.015, slope_normal(*p, 0.8)) for p in fe]

    # --- invariants ---
    min_drive = {}
    for k, n in WANT.items():
        assert len(out[k]) == n, (k, len(out[k]))
        for r in out[k]:
            x, y = r[0], -r[2]
            on_wall = k == "balustrades" and B[6].clearance(x, y) < 4
            assert all(math.isfinite(q) for q in r), (k, r)
            assert x < x_max and (on_wall or in_park(x, y)), (k, "outside", r)
            assert not any(point_in_poly_xy(x, y, b) for b in basins.values()), (k, "in a reservoir", r)
            assert abs(r[1] - dem.sample(x, y)) < 0.01, (k, "off DEM", r)
            assert drop_ray(asphalt, x, y) is None, (k, "on asphalt", r)
            min_drive[k] = min(min_drive.get(k, 1e9), D.clearance(x, y))
            assert min_drive[k] > 1.1, (k, "on a drive", r)
    print("  Nearest paved-drive edge (m): " + "  ".join(f"{k} {v:.1f}" for k, v in min_drive.items()), flush=True)
    offs = np.array([r[5] for k in WANT if k != "balustrades" for r in out[k]])
    print(f"  Seat vs DEM: median {np.median(offs):+.3f} m, range {offs.min():+.3f}..{offs.max():+.3f}", flush=True)
    elev = [r[1] for k in WANT for r in out[k]]

    data = {
        "meta": {
            "origin_lat": proj.lat0, "origin_lon": proj.lon0,
            "park_source": f"OSM relation 11665439, outer ways {list(PARK_OUTER_WAYS)} (data/osm_fma9.json)",
            "dem": "data/dem_fma9.tif (USGS 3DEP, NAVD88 m)",
            "world_xmax": round(dem.xmax, 2), "summit": [round(peak[0], 1), 192.0, round(-peak[1], 1)],
            "summit_note": "OSM natural=peak, outside the rendered world; trail sign arrows point at it",
            "row": ["gx", "gy", "gz", "yaw", "scale", "ground_offset"], "row_slope_extra": ["nx", "nz"],
            "globe_y": {"balustrades": GLOBE_Y, "trail_lamps": 3.415},
            "elevation_range": [round(min(elev), 1), round(max(elev), 1)],
            "counts": {k: len(out[k]) for k in WANT},
        },
        "park_outline": rd(park),
        "park_bounds": {"xmin": round(min(p[0] for p in park), 2), "xmax": round(dem.xmax, 2),
                        "zmin": round(-max(p[1] for p in park), 2), "zmax": round(-min(p[1] for p in park), 2)},
        "reservoirs": reservoirs,
        **out,
    }
    OUT_JSON.write_text(json.dumps(data, separators=(",", ":")))
    print(f"  [JSON] {OUT_JSON.name} {OUT_JSON.stat().st_size / 1024:.0f} KB  " +
          "  ".join(f"{k}={len(out[k])}" for k in WANT), flush=True)


def main():
    print("=== V9 Mt. Tabor Park build ===", flush=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    build_placement()
    t = make_textures()
    for fn in (asset_balustrade, asset_bench, asset_sign, asset_outcrop, asset_shelter):
        v8.export(fn(t))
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
