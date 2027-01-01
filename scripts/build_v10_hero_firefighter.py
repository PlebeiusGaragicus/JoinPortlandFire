#!/usr/bin/env python3
"""
V10 HERO FIREFIGHTER - articulated third-person PF&R firefighter in full turnouts (Blender 5.3)
------------------------------------------------------------------------------------------------
Run:
  /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 \
      --python scripts/build_v10_hero_firefighter.py

Output: godot_sim/assets_v4/hero_firefighter_pfr.glb

Node tree (every node's ORIGIN IS ITS JOINT and has zero rest rotation, except the two tool sockets):
  Root > Pelvis > HipL/R > ThighL/R > KneeL/R > ShinL/R > AnkleL/R > BootL/R
                > Spine > Chest > SCBA_Pack > PASS_LED
                                > Neck > Head > Helmet
                                > ShoulderL/R > UpperArmL/R > ElbowL/R > ForearmL/R > HandL/R > ToolSocketL/R

Conventions:
  * Real metres, lugs at z = 0, FACES Blender +Y (= Godot -Z). L is -X, R is +X. Arms hang straight down at rest.
  * In Godot: +rotation.x swings a limb forward and bends an elbow; -rotation.x bends a knee.
  * ToolSocket +Y (Godot) runs along the grip channel and out of the THUMB side of the fist. +Z points up the forearm.
  * Cloth folds are real geometry; the weave, crumple and webbing are tiling normal maps; AO and soot are vertex colour.

The script re-imports the GLB and raises if a joint is missing, a pivot moved, min Y is not 0 or the budget is blown.
"""

import math
import sys
import tempfile
import zlib
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector, noise
from mathutils.bvhtree import BVHTree

ROOT = Path(__file__).resolve().parent.parent
GLB = ROOT / "godot_sim" / "assets_v4" / "hero_firefighter_pfr.glb"
TMP = Path(tempfile.mkdtemp(prefix="hero_ff_tex_"))
FONTS = Path("/System/Library/Fonts/Supplemental")
PI, TAU = math.pi, math.tau
FRONT, BACK = PI * 0.5, PI * 1.5
TRI_BUDGET = (18000, 28000)

# Joint positions in Blender space, right-hand side (+X). Left is mirrored.
HIP, KNEE, ANKLE = (0.100, 0.0, 0.900), (0.104, 0.004, 0.495), (0.108, -0.004, 0.110)
SHOULDER, ELBOW, WRIST = (0.212, -0.006, 1.412), (0.232, -0.006, 1.140), (0.234, 0.002, 0.872)
SOCKET = (0.210, 0.004, 0.786)
PELVIS, SPINE, CHEST = (0, 0, 0.940), (0, 0, 1.060), (0, 0, 1.230)
NECK, HEAD, HELMET, PACK = (0, -0.012, 1.490), (0, -0.004, 1.572), (0, -0.002, 1.742), (0, -0.150, 1.260)


# =============================================================================
# 1. TEXTURES (display-space numpy arrays, row 0 = top)
# =============================================================================

def rng(seed):
    return np.random.default_rng(seed)


def fbm(n, seed, base=4, octaves=5, gain=0.55):
    """Seamlessly tiling value noise, 0..1."""
    out, amp, r = np.zeros((n, n)), 1.0, rng(seed)
    f = base
    for _ in range(octaves):
        if f > n // 2:
            break
        g = r.random((f, f))
        t = np.arange(n) * f / n
        i = t.astype(int)
        u = t - i
        u = u * u * (3 - 2 * u)
        a, b = i % f, (i + 1) % f
        top = g[np.ix_(a, a)] * (1 - u)[None, :] + g[np.ix_(a, b)] * u[None, :]
        bot = g[np.ix_(b, a)] * (1 - u)[None, :] + g[np.ix_(b, b)] * u[None, :]
        out += amp * (top * (1 - u)[:, None] + bot * u[:, None])
        amp *= gain
        f *= 2
    return (out - out.min()) / (out.max() - out.min())


def normal_from_height(h, strength):
    """OpenGL (+Y up) tangent normals from a tiling height field."""
    dx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * strength
    dy = (np.roll(h, 1, 0) - np.roll(h, -1, 0)) * strength
    n = np.stack([-dx, -dy, np.ones_like(h)], -1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    return n * 0.5 + 0.5


def rgb(r, g, b):
    return np.array([r, g, b], float) / 255.0


def mix(a, b, t):
    t = np.asarray(t)[..., None]
    return a * (1 - t) + b * t


def image(name, arr, data=False):
    """Write an (H, W, 3|4) array as PNG and load it back as a packed image."""
    h, w, c = arr.shape
    full = np.ones((h, w, 4), np.float32)
    full[..., :c] = np.clip(arr, 0, 1)
    img = bpy.data.images.new(name, width=w, height=h, alpha=(c == 4))
    if data:
        img.colorspace_settings.name = "Non-Color"
    img.pixels.foreach_set(np.flipud(full).ravel())
    img.filepath_raw = str(TMP / f"{name}.png")
    img.file_format = "PNG"
    img.save()
    img.pack()
    return img


def orm(rough, metal, ao=None):
    return np.stack([np.ones_like(rough) if ao is None else ao, rough, metal], -1)


def text_mask(shape, s, cx, cy, font, width=None, height=None):
    """Boolean mask of text centred on pixel (cx, cy), scaled to fit width and/or height."""
    H, W = shape
    cu = bpy.data.curves.new("txt", "FONT")
    cu.body, cu.resolution_u = s, 8
    cu.font = bpy.data.fonts.load(str(FONTS / font), check_existing=True)
    ob = bpy.data.objects.new("txt", cu)
    bpy.context.scene.collection.objects.link(ob)
    ev = ob.evaluated_get(bpy.context.evaluated_depsgraph_get())
    me = ev.to_mesh()
    me.calc_loop_triangles()
    v = np.array([p.co[:2] for p in me.vertices])
    tris = [tuple(t.vertices) for t in me.loop_triangles]
    ev.to_mesh_clear()
    bpy.data.objects.remove(ob)
    bpy.data.curves.remove(cu)
    lo, hi = v.min(0), v.max(0)
    k = min(width / (hi - lo)[0] if width else 1e9, height / (hi - lo)[1] if height else 1e9)
    v = (v - (lo + hi) * 0.5) * k
    px, py = cx + v[:, 0], cy - v[:, 1]
    m = np.zeros((H, W), bool)
    for t in tris:
        xs, ys = px[list(t)], py[list(t)]
        x0, x1 = max(int(xs.min()), 0), min(int(xs.max()) + 2, W)
        y0, y1 = max(int(ys.min()), 0), min(int(ys.max()) + 2, H)
        if x1 <= x0 or y1 <= y0:
            continue
        gx, gy = np.meshgrid(np.arange(x0, x1) + 0.5, np.arange(y0, y1) + 0.5)
        e = [(xs[(i + 1) % 3] - xs[i]) * (gy - ys[i]) - (ys[(i + 1) % 3] - ys[i]) * (gx - xs[i]) for i in range(3)]
        m[y0:y1, x0:x1] |= ((e[0] >= 0) & (e[1] >= 0) & (e[2] >= 0)) | ((e[0] <= 0) & (e[1] <= 0) & (e[2] <= 0))
    return m


def weave_height(n, cells, seed):
    """Plain weave of `cells` yarns with a heavier ripstop yarn every 16th, plus soft garment crumple."""
    t = np.arange(n) * cells / n
    x, y = np.meshgrid(t, t)
    over = ((np.floor(x) + np.floor(y)) % 2) * 2 - 1
    warp = np.abs(np.sin(PI * x)) * (0.72 + 0.28 * over * np.sin(PI * y) ** 2)
    weft = np.abs(np.sin(PI * y)) * (0.72 - 0.28 * over * np.sin(PI * x) ** 2)
    h = np.maximum(warp, weft)
    rip = ((np.floor(x) % 16) == 0) | ((np.floor(y) % 16) == 0)
    return h, rip, fbm(n, seed, 3, 4, 0.5)


def ridged(n, seed, base):
    return 1.0 - np.abs(fbm(n, seed, base, 4, 0.5) * 2 - 1)


def make_textures():
    tex = {}
    n = 1024
    # --- PBI Gold shell: 0.34 m tile, 224 yarns
    h, rip, big = weave_height(n, 224, 3)
    crease = ridged(n, 11, 5) ** 2
    height = h * 0.9 + rip * 0.55 + big * 30.0 + crease * 7.0
    tex["cloth_n"] = image("turnout_pbi_normal", normal_from_height(height, 0.42), True)
    grime, speck = fbm(n, 21, 3, 6, 0.6), rng(5).random((n, n))
    gold = mix(rgb(188, 149, 92), rgb(160, 122, 72), np.clip(grime * 1.3 - 0.25, 0, 1))
    gold = gold * (0.80 + 0.20 * h)[..., None] * (1.0 - 0.045 * rip)[..., None]
    gold = mix(gold, rgb(205, 172, 118), crease ** 3 * 0.22)       # wear on fold crests
    gold = mix(gold, rgb(74, 58, 40), np.clip(fbm(n, 31, 5, 5, 0.6) * 1.5 - 0.70, 0, 1) ** 1.5 * 0.60)  # soot blotches
    gold *= (0.96 + 0.08 * speck)[..., None]
    tex["cloth_a"] = image("turnout_pbi_albedo", gold)
    tex["cloth_r"] = image("turnout_pbi_orm", orm(np.clip(0.80 + 0.12 * grime - 0.05 * crease, 0, 1), np.zeros((n, n)), 0.72 + 0.28 * h), True)

    # --- Black aramid / webbing / polymer-coated reinforcement (256 yarns across 0.18 m)
    m = 512
    h, rip, big = weave_height(m, 96, 8)
    tex["web_n"] = image("aramid_black_normal", normal_from_height(h * 1.2 + big * 8, 0.5), True)
    tex["web_a"] = image("aramid_black_albedo", mix(rgb(40, 40, 42), rgb(24, 24, 25), big) * (0.75 + 0.35 * h)[..., None])

    # --- NFPA triple trim: lime / retroreflective silver / lime, stitched both edges (v across the tape)
    H, W = 128, 256
    y = (np.arange(H) + 0.5) / H
    lime, silver = rgb(206, 255, 20), rgb(214, 220, 224)
    col, rough, metal = np.zeros((H, W, 3)), np.full((H, W), 0.62), np.zeros((H, W))
    sil = (np.abs(y - 0.5) < 0.19)[:, None] & np.ones((1, W), bool)
    col[:] = lime
    col[sil] = silver
    rough[sil], metal[sil] = 0.30, 0.55
    gx, gy = np.meshgrid(np.arange(W), np.arange(H))
    hexes = (np.sin(gx * TAU / 8) * np.sin(gy * TAU / 8)) > 0.55
    col[sil & hexes] *= 0.86
    edge = np.abs(np.abs(y - 0.5) - 0.20)[:, None] < 0.014
    col[np.broadcast_to(edge, sil.shape)] *= 0.55
    for v in (0.055, 0.945):
        stitch = (np.abs(y - v) < 0.018)[:, None] & ((np.arange(W) % 16) < 10)[None, :]
        col[stitch] *= 0.45
    col *= (0.90 + 0.10 * fbm(256, 2, 4, 5)[:H])[..., None]
    tex["trim_a"] = image("nfpa_triple_trim_albedo", col)
    tex["trim_r"] = image("nfpa_triple_trim_orm", orm(rough, metal), True)

    # --- Glove leather & helmet leather share one grain normal
    grain = ridged(m, 41, 24) ** 2 * 3 + fbm(m, 42, 6, 4) * 7
    tex["leather_n"] = image("leather_grain_normal", normal_from_height(grain, 0.8), True)
    g = fbm(m, 43, 4, 6, 0.6)
    tan = mix(rgb(196, 142, 78), rgb(140, 92, 46), np.clip(g * 1.5 - 0.3, 0, 1))
    tan = mix(tan, rgb(58, 42, 28), np.clip(fbm(m, 44, 5, 5) * 2.2 - 1.35, 0, 1) * 0.7)
    tex["glove_a"] = image("glove_leather_albedo", tan)
    blk = mix(rgb(30, 29, 29), rgb(17, 16, 16), g)
    scuff = np.clip(ridged(m, 47, 10) ** 10 * 1.3 - 0.45, 0, 1)
    tex["helmet_a"] = image("helmet_leather_albedo", mix(blk, rgb(92, 82, 70), scuff * 0.55))
    tex["helmet_r"] = image("helmet_leather_orm", orm(np.clip(0.34 + 0.22 * g + 0.25 * scuff, 0, 1), np.zeros((m, m))), True)

    tex["face_a"] = image("firefighter_face_albedo", paint_face(1024))
    tex["shield_a"], tex["shield_r"] = paint_shield()
    tex["bottle_a"], tex["bottle_r"] = paint_bottle()
    tex["letters_a"] = paint_letters()
    tex["gauge_a"] = paint_gauge()
    tex["eye_a"] = paint_eye()
    return tex


def paint_face(n):
    """u = longitude (0.5 = nose), v = height from chin-50mm (bottom) to crown (top). Matches head_uv()."""
    u = (np.arange(n) + 0.5) / n
    v = 1.0 - (np.arange(n) + 0.5) / n
    U, V = np.meshgrid(u, v)
    lon = (U - 0.5) * TAU
    z = V * 0.290 - 0.170                         # metres from the head centre
    x = np.sin(lon) * 0.074                       # approximate lateral position
    front = np.cos(lon) > 0
    f1, f2 = fbm(n, 61, 6, 6, 0.6), fbm(n, 62, 48, 3, 0.6)

    def blob(cx, cz, sx, sz):
        return np.exp(-(((np.abs(x) if cx else x) - cx) / sx) ** 2 - ((z - cz) / sz) ** 2) * front

    col = mix(rgb(206, 156, 128), rgb(186, 132, 104), f1)
    col = mix(col, rgb(196, 104, 84), 0.42 * blob(0.043, -0.026, 0.020, 0.017) + 0.45 * blob(0, -0.034, 0.013, 0.011))
    col = mix(col, rgb(150, 98, 80), 0.55 * blob(0.031, -0.006, 0.019, 0.006) + 0.35 * blob(0.031, 0.013, 0.021, 0.006))
    jaw = np.clip((-z - 0.040) / 0.030, 0, 1) * np.clip(np.cos(lon) * 1.6 + 0.75, 0, 1)
    tache = blob(0, -0.053, 0.030, 0.006)
    f3 = rng(63).random((n, n))
    stub = np.clip(jaw + tache, 0, 1) * (0.45 + 0.35 * f2 + 0.30 * (f3 > 0.55)) * (1 - 0.9 * blob(0, -0.068, 0.027, 0.0085))
    col = mix(col, rgb(84, 64, 54), stub * 0.52)
    lip = np.clip(1.35 * np.exp(-(x / 0.0235) ** 4 - ((z + 0.0685 + 0.06 * np.abs(x)) / 0.0085) ** 4), 0, 1) * front
    col = mix(col, rgb(168, 92, 82), lip * 0.78)
    line = np.exp(-(x / 0.024) ** 6 - ((z + 0.0680 - 2.5 * x * x) / 0.0016) ** 2) * front
    col = mix(col, rgb(66, 28, 26), np.clip(line, 0, 1) * 0.9)
    ax = np.abs(x)
    arch = 0.0270 + 0.006 * np.sin(np.clip((ax - 0.012) / 0.040, 0, 1) * PI) - 0.10 * np.clip(ax - 0.040, 0, 1)
    brow = np.exp(-((z - arch) / 0.0044) ** 4) * (ax > 0.011) * (ax < 0.053) * front
    hairs = 0.60 + 0.40 * (np.sin(x * 5200 + z * 3600) > -0.3)
    col = mix(col, rgb(52, 36, 27), np.clip(brow * hairs, 0, 1) * 0.92)
    nostril = np.exp(-((ax - 0.0068) / 0.0034) ** 2 - ((z + 0.0440) / 0.0024) ** 2) * front
    col = mix(col, rgb(58, 26, 22), np.clip(nostril * 1.2, 0, 1))
    # Short dark hair above the hairline, tapered sides and nape
    line_z = np.where(np.cos(lon) > 0.30, 0.068, np.interp(np.cos(lon), [-1, -0.25, 0.10, 0.30], [-0.062, -0.030, 0.000, 0.068]))
    hair = np.clip((z - line_z + (f2 - 0.5) * 0.020) / 0.010, 0, 1)
    col = mix(col, mix(rgb(54, 38, 28), rgb(30, 21, 16), f2), hair * 0.95)
    return col * (0.96 + 0.06 * f2)[..., None]


def paint_shield():
    """Cairns-style front piece: gold-stitched red leather, arched PORTLAND / FIRE ribbons, big gold 9."""
    n = 512
    y, x = np.mgrid[0:n, 0:n]
    leather = fbm(n, 71, 20, 4)
    red, gold = rgb(150, 14, 18), rgb(232, 176, 58)
    col = mix(red, rgb(104, 8, 12), leather)
    metal, rough = np.zeros((n, n)), 0.42 + 0.18 * leather
    u = (x + 0.5) / n
    v = 1 - (y + 0.5) / n
    half = shield_half_width(v)
    d = half - np.abs(u - 0.5) * SHIELD_W            # metres to the side edge
    d = np.minimum(d, np.minimum(v, 1 - v) * SHIELD_H)
    border = d < 0.0052
    stitch = (np.abs(d - 0.0076) < 0.0009) & (((x + y) % 18) < 11)
    ribbon = ((v > 0.735) & (v < 0.885)) | ((v > 0.085) & (v < 0.225))
    ribbon &= d > 0.0052
    rib_edge = ribbon & ((np.abs(v - 0.735) < 0.010) | (np.abs(v - 0.885) < 0.010) | (np.abs(v - 0.085) < 0.010) | (np.abs(v - 0.225) < 0.010))
    col[ribbon] = rgb(20, 18, 18)
    nine = text_mask((n, n), "9", n * 0.5, n * 0.515, "Arial Black.ttf", height=n * 0.40)
    halo = nine.copy()
    for a in np.linspace(0, TAU, 24, endpoint=False):
        halo |= np.roll(nine, (int(round(9 * math.sin(a))), int(round(9 * math.cos(a)))), (0, 1))
    col[halo] = rgb(18, 12, 12)
    words = text_mask((n, n), "PORTLAND", n * 0.5, n * (1 - 0.81), "Arial Bold.ttf", width=n * 0.72, height=n * 0.098)
    words |= text_mask((n, n), "FIRE", n * 0.5, n * (1 - 0.155), "Arial Black.ttf", width=n * 0.44, height=n * 0.095)
    for m in (border, stitch, rib_edge, nine, words):
        col[m] = gold * (0.88 + 0.12 * leather[m])[:, None]
        metal[m], rough[m] = 0.55, 0.34
    return image("helmet_shield_9_portland_fire_albedo", col), image("helmet_shield_orm", orm(rough, metal), True)


def paint_bottle():
    """SCBA cylinder wrap. u = around (0.5 faces away from the wearer), v = along."""
    H = W = 512
    y, x = np.mgrid[0:H, 0:W]
    v, u = 1 - (y + 0.5) / H, (x + 0.5) / W
    twill = ((x // 8 + y // 8) % 4) < 2
    carbon = np.where(twill[..., None], rgb(50, 52, 56), rgb(26, 27, 30)) * (0.85 + 0.25 * np.abs(np.sin(x * PI / 8)))[..., None]
    dirt = fbm(W, 81, 4, 6, 0.6)
    yel = mix(rgb(250, 196, 16), rgb(214, 154, 10), dirt)
    yellow = (v > 0.30) & (v < 0.80)
    col = np.where(yellow[..., None], yel, carbon)
    rough = np.where(yellow, 0.36 + 0.2 * dirt, 0.26)
    refl = (np.abs(v - 0.335) < 0.020) | (np.abs(v - 0.765) < 0.020)
    col[refl] = rgb(222, 226, 228)
    metal = np.where(refl, 0.5, 0.0)
    for s, cy, w, h, f in (("PF&R 9", 0.615, 0.33, 0.105, "Arial Black.ttf"), ("SCOTT", 0.50, 0.20, 0.048, "Arial Bold Italic.ttf"),
                           ("4500 PSI", 0.425, 0.24, 0.050, "Arial Bold.ttf")):
        col[text_mask((H, W), s, W * 0.5, H * (1 - cy), f, width=W * w, height=H * h)] = rgb(16, 16, 17)
    col = mix(col, rgb(40, 34, 28), np.clip(fbm(W, 83, 7, 5) * 2.3 - 1.5, 0, 1) * 0.6)
    return image("scba_cylinder_albedo", col), image("scba_cylinder_orm", orm(rough, metal), True)


def paint_letters():
    """Coat-tail name patch: PORTLAND / FIRE, lime reflective letters on black."""
    H, W = 192, 512
    col = np.zeros((H, W, 3)) + rgb(22, 22, 23)
    m = text_mask((H, W), "PORTLAND FIRE", W * 0.5, H * 0.33, "Arial Black.ttf", width=W * 0.90, height=H * 0.34)
    m |= text_mask((H, W), "STATION 9", W * 0.5, H * 0.73, "Arial Black.ttf", width=W * 0.62, height=H * 0.30)
    col[m] = rgb(214, 255, 40)
    return image("coat_tail_letters_albedo", col)


def paint_gauge():
    n = 128
    y, x = np.mgrid[0:n, 0:n]
    dx, dy = (x + 0.5) / n - 0.5, 0.5 - (y + 0.5) / n
    r, a = np.hypot(dx, dy), np.degrees(np.arctan2(dx, dy))
    col = np.zeros((n, n, 3)) + rgb(232, 236, 226)
    col[(r > 0.34) & (r < 0.43) & (a < -60)] = rgb(210, 30, 24)
    col[(r > 0.34) & (r < 0.43) & (a >= -60)] = rgb(40, 170, 70)
    col[(r > 0.30) & (r < 0.44) & (np.abs((a + 360) % 30 - 15) > 13.2)] = 0.05
    col[(np.abs(dx * math.cos(1.2) - dy * math.sin(1.2)) < 0.018) & (dx * math.sin(1.2) + dy * math.cos(1.2) > -0.05) & (r < 0.38)] = 0.03
    col[r > 0.455] = 0.03
    return image("scba_gauge_albedo", col)


def paint_eye():
    """Polar UV: u around, v = 0 at the pupil to 1 at the back of the eyeball."""
    n = 128
    v = np.repeat((1 - (np.arange(n) + 0.5) / n)[:, None], n, 1)
    fib = fbm(n, 91, 32, 2)
    col = np.zeros((n, n, 3)) + rgb(232, 224, 216)
    col[v < 0.215] = rgb(40, 42, 40)
    iris = v < 0.195
    col[iris] = mix(rgb(96, 116, 104), rgb(54, 70, 66), fib)[iris]
    col[v < 0.085] = 0.01
    return image("eye_albedo", col)


# =============================================================================
# 2. MATERIALS
# =============================================================================

def build_materials(tex):
    def mk(name, color=(1, 1, 1), rough=0.6, metal=0.0, albedo=None, normal=None, orm_img=None, nstr=1.0, emit=0.0, emit_col=None, alpha=1.0):
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        nt = m.node_tree
        nt.nodes.clear()
        out, b = nt.nodes.new("ShaderNodeOutputMaterial"), nt.nodes.new("ShaderNodeBsdfPrincipled")
        nt.links.new(b.outputs["BSDF"], out.inputs["Surface"])
        b.inputs["Base Color"].default_value = (*color, 1)
        b.inputs["Roughness"].default_value = rough
        b.inputs["Metallic"].default_value = metal

        def sample(img):
            t = nt.nodes.new("ShaderNodeTexImage")
            t.image = img
            return t
        if albedo:
            nt.links.new(sample(albedo).outputs["Color"], b.inputs["Base Color"])
        if orm_img:
            s = nt.nodes.new("ShaderNodeSeparateColor")
            nt.links.new(sample(orm_img).outputs["Color"], s.inputs["Color"])
            nt.links.new(s.outputs["Green"], b.inputs["Roughness"])
            nt.links.new(s.outputs["Blue"], b.inputs["Metallic"])
        if normal:
            nm = nt.nodes.new("ShaderNodeNormalMap")
            nm.inputs["Strength"].default_value = nstr
            nt.links.new(sample(normal).outputs["Color"], nm.inputs["Color"])
            nt.links.new(nm.outputs["Normal"], b.inputs["Normal"])
        if emit:
            b.inputs["Emission Color"].default_value = (*(emit_col or color), 1)
            b.inputs["Emission Strength"].default_value = emit
        if alpha < 1:
            b.inputs["Alpha"].default_value = alpha
            m.surface_render_method = "BLENDED"
        m.use_backface_culling = True
        return m

    t = tex
    return {
        "cloth": mk("FF_Turnout_PBI_Gold", albedo=t["cloth_a"], normal=t["cloth_n"], orm_img=t["cloth_r"]),
        "black": mk("FF_Aramid_Black", rough=0.78, albedo=t["web_a"], normal=t["web_n"]),
        "trim": mk("FF_NFPA_Triple_Trim", albedo=t["trim_a"], orm_img=t["trim_r"]),
        "glove": mk("FF_Glove_Leather", rough=0.74, albedo=t["glove_a"], normal=t["leather_n"], nstr=0.45),
        "helmet": mk("FF_Helmet_Leather", albedo=t["helmet_a"], normal=t["leather_n"], orm_img=t["helmet_r"], nstr=0.22),
        "shield": mk("FF_Helmet_Shield", albedo=t["shield_a"], orm_img=t["shield_r"]),
        "rubber": mk("FF_Boot_Rubber", (0.016, 0.016, 0.017), 0.52, normal=t["leather_n"], nstr=0.35),
        "yellow": mk("FF_Safety_Yellow", (0.90, 0.56, 0.02), 0.46),
        "lime": mk("FF_Reflective_Tetra", (0.62, 1.0, 0.02), 0.30, 0.10),
        "skin": mk("FF_Skin", rough=0.58, albedo=t["face_a"]),
        "eye": mk("FF_Eye", rough=0.08, albedo=t["eye_a"]),
        "brass": mk("FF_Brass", (0.83, 0.52, 0.16), 0.27, 0.95),
        "steel": mk("FF_Steel", (0.62, 0.63, 0.65), 0.28, 0.95),
        "plastic": mk("FF_Black_Polymer", (0.022, 0.022, 0.024), 0.45),
        "bottle": mk("FF_SCBA_Cylinder", albedo=t["bottle_a"], orm_img=t["bottle_r"]),
        "letters": mk("FF_Coat_Letters", rough=0.42, albedo=t["letters_a"]),
        "gauge": mk("FF_SCBA_Gauge", rough=0.20, albedo=t["gauge_a"]),
        "lens": mk("FF_Goggle_Lens", (0.80, 0.90, 0.95), 0.05, alpha=0.26),
        "led": mk("FF_PASS_LED", (0.05, 1.0, 0.16), 0.3, emit=1.8),
    }


# =============================================================================
# 3. GEOMETRY KIT
# =============================================================================

def smoothstep(a, b, x):
    t = min(max((x - a) / (b - a), 0.0), 1.0)
    return t * t * (3 - 2 * t)


def catmull(rows, sub):
    out = []
    for i in range(len(rows) - 1):
        p0, p1 = rows[max(i - 1, 0)], rows[i]
        p2, p3 = rows[i + 1], rows[min(i + 2, len(rows) - 1)]
        for k in range(sub):
            t = k / sub
            out.append([0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t + (3 * b - a - 3 * c + d) * t ** 3)
                        for a, b, c, d in zip(p0, p1, p2, p3)])
    out.append(list(rows[-1]))
    return out


class Surf:
    """A garment: vertical superellipse loft P(theta, z) plus a fold displacement. theta 0 = +X, 90 deg = front."""

    def __init__(self, rows, power=2.3, disp=None):
        rows = sorted(rows, key=lambda r: r[2])
        self.t = np.array(catmull(rows, 10))
        self.power, self.disp = power, disp
        self.z0, self.z1 = rows[0][2], rows[-1][2]
        self.flats = []          # (z, half width) where sewn-on tape irons out the folds

    def base(self, th, z):
        cx, cy, rx, ry = (float(np.interp(z, self.t[:, 2], self.t[:, k])) for k in (0, 1, 3, 4))
        e = 2.0 / self.power
        c, s = math.cos(th), math.sin(th)
        return Vector((cx, cy, z)), Vector((math.copysign(abs(c) ** e, c) * rx, math.copysign(abs(s) ** e, s) * ry, 0))

    def P(self, th, z, off=0.0):
        c, r = self.base(th, z)
        d = self.disp(th, z) if self.disp else 0.0
        for zf, hw in self.flats:
            d *= 0.22 + 0.78 * smoothstep(hw + 0.004, hw + 0.030, abs(z - zf))
        d += off
        return c + r * (1.0 + d / max(r.length, 1e-5))

    def N(self, th, z):
        a = self.P(th + 0.03, z) - self.P(th - 0.03, z)
        b = self.P(th, z + 0.004) - self.P(th, z - 0.004)
        n = a.cross(b)
        return n.normalized() if n.length > 1e-12 else Vector((0, 0, 1))


def nz(p, scale, seed):
    return noise.noise(Vector((p[0] * scale + seed * 7.13, p[1] * scale - seed * 3.7, p[2] * scale + seed)))


def folds(cx, cy, bends=(), drape=0.0035, seed=0, stack=None):
    """Cloth displacement: soft drape, compression folds at each (z, amp, inner_theta) bend, optional cuff stacking."""
    def f(th, z):
        p = (math.cos(th) * 0.08, math.sin(th) * 0.08, z * 0.55)
        d = drape * (1.5 * nz(p, 13, seed) + 0.9 * nz(p, 27, seed + 3))
        d += drape * 0.55 * math.sin(3 * th + 17 * z + seed)
        for zb, amp, inner in bends:
            w = math.exp(-((z - zb) / 0.055) ** 2)
            side = 0.35 + 0.65 * max(0.0, math.cos(th - inner))
            d += amp * w * side * math.sin((z - zb) * TAU / 0.056 + 0.9 * math.cos(2 * (th - inner)) + seed)
        if stack:
            za, zb, amp = stack
            w = smoothstep(za - 0.02, za + 0.02, z) * (1 - smoothstep(zb - 0.04, zb + 0.02, z))
            d += amp * w * math.sin(z * TAU / 0.060 + 1.1 * math.sin(th + seed) + 0.6 * math.sin(2 * th))
        return d
    return f


class Part:
    """One node's mesh, authored in character space and shifted to its joint on finish."""
    TILE = {"cloth": 0.34, "black": 0.16, "glove": 0.16, "helmet": 0.22, "rubber": 0.20}

    def __init__(self, name, pivot, parent, group):
        self.name, self.pivot, self.parent, self.group = name, Vector(pivot), parent, group
        self.bm = bmesh.new()
        self.uv = self.bm.loops.layers.uv.new("UVMap")
        self.mats = []

    def _mat(self, m):
        if m not in self.mats:
            self.mats.append(m)
        return self.mats.index(m)

    def grid(self, pts, mat, uvs, closed=False, out=None, cap0=False, cap1=False):
        """Quad grid pts[row][col]. `closed` wraps columns (uvs then need one extra column). `out` is a point or a
        direction function used to face the sheet outward."""
        rows, cols = len(pts), len(pts[0])
        mi = self._mat(mat)
        vs = [[self.bm.verts.new(p) for p in row] for row in pts]
        faces = []
        for i in range(rows - 1):
            for j in range(cols if closed else cols - 1):
                j1 = (j + 1) % cols
                f = self.bm.faces.new((vs[i][j], vs[i][j1], vs[i + 1][j1], vs[i + 1][j]))
                for lp, uv in zip(f.loops, (uvs[i][j], uvs[i][j + 1], uvs[i + 1][j + 1], uvs[i + 1][j])):
                    lp[self.uv].uv = uv
                faces.append(f)
        for flag, row, uvr in ((cap0, vs[0], uvs[0]), (cap1, vs[-1], uvs[-1])):
            if flag:
                c = self.bm.verts.new(sum((v.co for v in row), Vector()) / cols)
                cu = (sum(u[0] for u in uvr) / len(uvr), sum(u[1] for u in uvr) / len(uvr) + 0.02)
                for j in range(cols):
                    a, b = (j, (j + 1) % cols) if row is vs[-1] else ((j + 1) % cols, j)
                    f = self.bm.faces.new((row[a], row[b], c))
                    for lp, uv in zip(f.loops, (uvr[a if a or b != cols - 1 else cols], uvr[b if b or a != cols - 1 else cols], cu)):
                        lp[self.uv].uv = uv
                    faces.append(f)
        vote = 0.0
        for f in faces:
            f.material_index, f.smooth = mi, True
            f.normal_update()
            c = f.calc_center_median()
            o = out(c) if callable(out) else (c - Vector(out) if out is not None else Vector((0, 0, 1)))
            vote += f.normal.dot(o.normalized()) * f.calc_area()
        if vote < 0:
            bmesh.ops.reverse_faces(self.bm, faces=faces)
        return faces

    # --- garments -------------------------------------------------------------------------------------------------
    def shell(self, s, mat, z0, z1, rings, n, bot=None, top=None, lip=0.0, dome=1.0, seal=False):
        """Mesh a Surf between z0 and z1. bot/top: None | "ball" (rounded joint cap) | "hem" (turned-in thickness).
        seal closes the inside of a bottom hem so low cameras never see through the garment."""
        tile = self.TILE.get(mat, 0.3)
        ths = [TAU * k / n for k in range(n)]
        data = []          # (points, v)

        def ball(z, sgn):
            c, _ = s.base(0, z)
            ring = [s.P(t, z) for t in ths]
            h = sum((p - c).length for p in ring) / n * (dome if sgn > 0 else 1.0)
            return [([c + (p - c) * math.cos(a) + Vector((0, 0, sgn * h * math.sin(a))) for p in ring], z + sgn * h * a)
                    for a in (math.radians(28), math.radians(54), math.radians(76))]

        if bot == "ball":
            data += reversed(ball(z0, -1))
        elif bot == "hem":
            data.append(([s.P(t, z0 + 0.030, -0.016) for t in ths], z0 - 0.02))
            data.append(([s.P(t, z0, -0.008) for t in ths], z0 - 0.006))
        for i in range(rings + 1):
            z = z0 + (z1 - z0) * i / rings
            o = lip * math.exp(-((z - z0) / 0.012) ** 2) if lip else 0.0
            data.append(([s.P(t, z, o) for t in ths], z))
        if top == "ball":
            data += ball(z1, 1)
        elif top == "hem":
            data.append(([s.P(t, z1, -0.008) for t in ths], z1 + 0.006))
            data.append(([s.P(t, z1 - 0.030, -0.016) for t in ths], z1 + 0.02))
        zm = 0.5 * (z0 + z1)
        girth = sum((s.P(ths[k], zm) - s.P(ths[k - 1], zm)).length for k in range(n))
        rep = max(1, round(girth / tile))
        uvs = [[(rep * k / n, v / tile) for k in range(n + 1)] for _, v in data]
        axis = lambda c: c - s.base(0, min(max(c.z, z0), z1))[0]
        self.grid([d[0] for d in data], mat, uvs, True, axis, cap0=bot == "ball" or seal, cap1=top == "ball")

    def band(self, s, z, width, n, mat="trim", off=0.0035, th0=0.0, th1=TAU, tilt=0.0):
        """Reflective tape wrapped around a Surf, hugging its folds."""
        closed = th1 - th0 > TAU - 1e-4
        cols = [th0 + (th1 - th0) * k / n for k in range(n if closed else n + 1)]
        prof = ((-0.5, -0.003), (-0.5, off), (0.0, off), (0.5, off), (0.5, -0.003))
        zz = lambda t, k: z + tilt * math.sin(t) + k * width
        pts = [[s.P(t, zz(t, k), o) for t in cols] for k, o in prof]
        girth = sum((pts[1][k] - pts[1][k - 1]).length for k in range(1, len(cols)))
        rep = max(1, round(girth / (width * 2)))
        uvs = [[(rep * k / n, v) for k in range(n + 1)] for v in (0.0, 0.02, 0.5, 0.98, 1.0)]
        self.grid(pts, mat, uvs, closed, lambda c: c - s.base(0, c.z)[0])

    def patch(self, s, mat, th0, th1, z0, z1, h=0.006, nu=6, nv=6, taper=0.0, bulge=0.0, uv01=False, edge=0.16):
        """Raised conformal panel (pocket, flap, reinforcement). taper narrows the top, bulge puffs the middle."""
        tile = self.TILE.get(mat, 0.3)
        us = [0, edge * 0.35, *[edge + (1 - 2 * edge) * i / (nu - 2) for i in range(nu - 1)], 1 - edge * 0.35, 1] if nu > 2 else [0, edge, 1 - edge, 1]
        vs = [0, edge * 0.35, *[edge + (1 - 2 * edge) * i / (nv - 2) for i in range(nv - 1)], 1 - edge * 0.35, 1] if nv > 2 else [0, edge, 1 - edge, 1]
        mid = 0.5 * (th0 + th1)
        W = (s.P(th1, 0.5 * (z0 + z1)) - s.P(th0, 0.5 * (z0 + z1))).length
        H = z1 - z0
        pts, uvs = [], []
        for v in vs:
            row, ur = [], []
            for u in us:
                k = min(smoothstep(0, edge * 0.6, min(u, 1 - u)), smoothstep(0, edge * 0.6, min(v, 1 - v)))
                th = mid + (th0 + (th1 - th0) * u - mid) * (1 - taper * v)
                row.append(s.P(th, z0 + H * v, -0.003 + (h + 0.003) * k + bulge * math.sin(PI * u) * math.sin(PI * v)))
                ur.append((u, v) if uv01 else (u * W / tile, (z0 + H * v) / tile))
            pts.append(row)
            uvs.append(ur)
        self.grid(pts, mat, uvs, False, lambda c: c - s.base(0, c.z)[0])

    # --- hard surface ---------------------------------------------------------------------------------------------
    def tube(self, mat, pts, n=8, sub=4, cap=True, ref=(0, 0, 1), power=2.0):
        """Loft along a path of (x, y, z, r_side[, r_other])."""
        rows = catmull([(*p, p[3]) if len(p) == 4 else tuple(p) for p in pts], sub) if len(pts) > 2 and sub > 1 else [(*p, p[3]) if len(p) == 4 else tuple(p) for p in pts]
        c = [Vector(r[:3]) for r in rows]
        up, grid, uvs, run = Vector(ref), [], [], 0.0
        e, tile = 2.0 / power, self.TILE.get(mat, 0.2)
        centre = {}
        for i, r in enumerate(rows):
            t = (c[min(i + 1, len(c) - 1)] - c[max(i - 1, 0)]).normalized()
            side = up - t * up.dot(t)
            side = side.normalized() if side.length > 1e-4 else t.orthogonal().normalized()
            up = side
            oth = t.cross(side)
            ring = []
            for k in range(n):
                a, b = math.cos(TAU * k / n), math.sin(TAU * k / n)
                ring.append(c[i] + side * math.copysign(abs(a) ** e, a) * r[3] + oth * math.copysign(abs(b) ** e, b) * r[4])
            if i:
                run += (c[i] - c[i - 1]).length
            grid.append(ring)
            uvs.append([(k / n * max(1, round(TAU * r[3] / tile)), run / tile) for k in range(n + 1)])
        kd = lambda p: p - min(c, key=lambda q: (q - p).length_squared)
        self.grid(grid, mat, uvs, True, kd, cap, cap)

    def capsule(self, mat, a, b, r, n=8):
        """Rounded rod from a to b."""
        a, b = Vector(a), Vector(b)
        d = (b - a).normalized()
        rows = [(*(a - d * r * 0.9), r * 0.35), (*(a - d * r * 0.55), r * 0.82), (*a, r), (*b, r), (*(b + d * r * 0.55), r * 0.82), (*(b + d * r * 0.9), r * 0.35)]
        self.tube(mat, rows, n, 1)

    def box(self, mat, c, size, rot=None, bevel=0.004):
        m = Matrix.Translation(c) @ (rot.to_4x4() if rot else Matrix.Identity(4))
        r = bmesh.ops.create_cube(self.bm, size=1.0, matrix=m @ Matrix.Diagonal((*size, 1)))
        geom = list({f for v in r["verts"] for f in v.link_faces})
        if bevel:
            b = bmesh.ops.bevel(self.bm, geom=list({e for f in geom for e in f.edges}), offset=bevel, segments=1, affect="EDGES", profile=0.7)
            geom = list({f for v in b["verts"] for f in v.link_faces} | {f for f in geom if f.is_valid})
        mi, inv, tile = self._mat(mat), m.inverted().to_3x3(), self.TILE.get(mat, 0.2)
        for f in geom:
            f.material_index, f.smooth = mi, True
            f.normal_update()
            n = inv @ f.normal
            ax = max(range(3), key=lambda i: abs(n[i]))
            for lp in f.loops:
                p = inv @ (lp.vert.co - Vector(c))
                q = [p[i] for i in range(3) if i != ax]
                lp[self.uv].uv = (q[0] / tile, q[1] / tile)

    def lathe(self, mat, prof, origin, axis, n=20, uv_v=None, ref=(0, 0, 1)):
        """Revolve [(radius, distance)] about `axis`. Zero radii become poles."""
        ax = Vector(axis).normalized()
        side = Vector(ref) - ax * ax.dot(Vector(ref))
        side = side.normalized() if side.length > 1e-4 else ax.orthogonal().normalized()
        oth, o = ax.cross(side), Vector(origin)
        d0, d1 = prof[0][1], prof[-1][1]
        pts = [[o + ax * d + (side * math.cos(TAU * k / n) + oth * math.sin(TAU * k / n)) * max(r, 1e-4) for k in range(n)] for r, d in prof]
        uvs = [[(k / n, (d - d0) / max(d1 - d0, 1e-6)) for k in range(n + 1)] for r, d in prof]
        mid = o + ax * 0.5 * (d0 + d1)
        self.grid(pts, mat, uvs, True, lambda c: c - (o + ax * min(max((c - o).dot(ax), d0 + 0.25 * (d1 - d0)), d0 + 0.75 * (d1 - d0))) if d1 - d0 > 0.02 else c - mid)

    def ring(self, mat, c, normal, R, r, n=12, m=5, squash=1.0):
        """Torus; squash stretches one axis for carabiners."""
        q = Vector(normal).to_track_quat("Z", "Y")
        pts, uvs = [], []
        for i in range(n + 1):
            a = TAU * i / n
            d = Vector((math.cos(a), math.sin(a) * squash, 0))
            pts.append([Vector(c) + q @ (d * R + Vector((math.cos(a), math.sin(a), 0)) * r * math.cos(TAU * k / m) + Vector((0, 0, r * math.sin(TAU * k / m)))) for k in range(m)])
            uvs.append([(i / n, k / m) for k in range(m + 1)])
        rc = [Vector(c) + q @ Vector((math.cos(TAU * i / n) * R, math.sin(TAU * i / n) * squash * R, 0)) for i in range(n)]
        self.grid(pts, mat, uvs, True, lambda p: p - min(rc, key=lambda q2: (q2 - p).length_squared))

    def strap(self, mat, path, width, thick=0.005):
        """Ribbon along [(point, outward normal)], with real edges."""
        P = [Vector(p) for p, _ in path]
        pts, uvs, run, tile = [], [], 0.0, self.TILE.get(mat, 0.2)
        for i, (p, nrm) in enumerate(path):
            p, nrm = Vector(p), Vector(nrm).normalized()
            t = (P[min(i + 1, len(P) - 1)] - P[max(i - 1, 0)]).normalized()
            s = t.cross(nrm).normalized() * width * 0.5
            o = nrm * thick
            pts.append([p - s, p - s + o, p + s + o, p + s])
            if i:
                run += (P[i] - P[i - 1]).length
            uvs.append([(0, run / tile), (0.05, run / tile), (0.05 + width / tile, run / tile), (0.1 + width / tile, run / tile)])
        nm = [Vector(x).normalized() for _, x in path]
        self.grid(pts, mat, uvs, False, lambda c: nm[min(range(len(P)), key=lambda i: (P[i] - c).length_squared)])

    def finish_mesh(self):
        bm = self.bm
        bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 3])
        bm.normal_update()
        for e in bm.edges:
            if len(e.link_faces) == 2:
                hard = bm_hard(self.mats[e.link_faces[0].material_index])
                e.smooth = e.calc_face_angle(0) < math.radians(hard)
        return bm


def bm_hard(mat):
    return 75.0 if mat in ("cloth", "skin", "glove", "eye") else 42.0


def mirrored(src, name, parent, group, pivot):
    """Left-hand copy of a right-hand part."""
    p = Part(name, pivot, parent, group)
    p.bm.free()
    p.bm = src.bm.copy()
    p.uv = p.bm.loops.layers.uv["UVMap"]
    p.mats = list(src.mats)
    for v in p.bm.verts:
        v.co.x = -v.co.x
    bmesh.ops.reverse_faces(p.bm, faces=p.bm.faces)
    return p


def mx(p):
    return (-p[0], p[1], p[2])


# =============================================================================
# 4. BODY
# =============================================================================

COAT_CHEST = Surf([(0, 0.000, 1.190, 0.196, 0.150), (0, 0.004, 1.260, 0.206, 0.156), (0, 0.004, 1.335, 0.216, 0.158), (0, -0.002, 1.400, 0.216, 0.146),
                   (0, -0.008, 1.442, 0.205, 0.122), (0, -0.011, 1.470, 0.166, 0.103), (0, -0.013, 1.492, 0.122, 0.092), (0, -0.014, 1.512, 0.090, 0.086)],
                  2.45, folds(0, 0, [(1.20, 0.0035, FRONT)], 0.0042, 1))
COAT_WAIST = Surf([(0, 0.0, 0.985, 0.186, 0.144), (0, 0.0, 1.060, 0.183, 0.142), (0, 0.0, 1.150, 0.187, 0.144), (0, 0.002, 1.255, 0.194, 0.148)],
                  2.45, folds(0, 0, [(1.13, 0.005, FRONT), (1.09, 0.004, BACK)], 0.0045, 4))
COAT_SKIRT = Surf([(0, 0.002, 0.772, 0.222, 0.184), (0, 0.001, 0.850, 0.213, 0.172), (0, 0.0, 0.950, 0.199, 0.155), (0, 0.0, 1.000, 0.190, 0.148), (0, 0.0, 1.050, 0.178, 0.137)],
                  2.5, folds(0, 0, [(0.97, 0.004, BACK)], 0.0062, 6))
PANTS_SEAT = Surf([(0, 0.0, 0.800, 0.110, 0.095), (0, -0.004, 0.850, 0.172, 0.130), (0, -0.004, 0.930, 0.180, 0.136), (0, 0.0, 1.000, 0.165, 0.125)], 2.3)
THIGH = Surf([(0.104, 0.004, 0.470, 0.088, 0.091), (0.104, 0.005, 0.540, 0.092, 0.095), (0.103, 0.002, 0.680, 0.099, 0.104), (0.101, -0.002, 0.820, 0.105, 0.114), (0.100, -0.003, 0.900, 0.100, 0.110)],
             2.15, folds(0.1, 0, [(0.535, 0.0065, BACK), (0.80, 0.0055, FRONT)], 0.0060, 9))
SHIN = Surf([(0.108, -0.006, 0.105, 0.088, 0.096), (0.108, -0.006, 0.180, 0.087, 0.095), (0.107, -0.008, 0.300, 0.087, 0.094), (0.105, -0.002, 0.420, 0.087, 0.092), (0.104, 0.003, 0.510, 0.084, 0.088)],
            2.15, folds(0.1, 0, [(0.455, 0.0060, BACK)], 0.0050, 12, stack=(0.20, 0.36, 0.0062)))
UPPER = Surf([(0.232, -0.006, 1.120, 0.065, 0.068), (0.231, -0.006, 1.180, 0.068, 0.071), (0.226, -0.006, 1.290, 0.072, 0.077), (0.215, -0.006, 1.370, 0.077, 0.085), (0.203, -0.007, 1.425, 0.072, 0.082)],
             2.1, folds(0.2, 0, [(1.175, 0.0055, FRONT), (1.39, 0.0040, PI)], 0.0048, 15))
FORE = Surf([(0.234, 0.001, 0.884, 0.057, 0.060), (0.234, 0.0, 0.960, 0.060, 0.063), (0.233, -0.003, 1.060, 0.064, 0.067), (0.232, -0.006, 1.150, 0.063, 0.066)],
            2.1, folds(0.2, 0, [(1.105, 0.0055, FRONT)], 0.0044, 18, stack=(0.95, 1.05, 0.0035)))


for _surf, _bands in ((COAT_SKIRT, ((0.824, 0.038),)), (COAT_WAIST, ((1.052, 0.022),)), (COAT_CHEST, ((1.250, 0.038),)), (UPPER, ((1.292, 0.030),)),
                      (FORE, ((0.944, 0.032), (0.894, 0.010), (1.100, 0.030))), (SHIN, ((0.222, 0.038), (0.124, 0.013), (0.440, 0.040)))):
    _surf.flats += _bands


def build_pelvis(parts):
    p = Part("Pelvis", PELVIS, "Root", "torso")
    p.shell(PANTS_SEAT, "cloth", 0.805, 0.960, 4, 18, bot="ball")
    p.shell(COAT_SKIRT, "cloth", 0.772, 1.036, 10, 34, bot="hem", lip=0.003, seal=True)
    p.band(COAT_SKIRT, 0.824, 0.076, 34)
    for s in (1, -1):                                                         # bellows cargo pockets + flaps
        a = FRONT - s * 0.92
        p.patch(COAT_SKIRT, "cloth", a - 0.33, a + 0.33, 0.868, 0.985, 0.019, 4, 3, bulge=0.005)
        p.patch(COAT_SKIRT, "cloth", a - 0.36, a + 0.36, 0.957, 1.006, 0.027, 4, 2)
        p.patch(COAT_SKIRT, "black", a - 0.055, a + 0.055, 0.940, 0.985, 0.031, 2, 2)
    p.patch(COAT_SKIRT, "cloth", FRONT - 0.20, FRONT + 0.15, 0.772, 1.020, 0.012, 2, 5, edge=0.12)    # storm flap
    p.patch(COAT_SKIRT, "letters", BACK - 0.62, BACK + 0.62, 0.878, 0.984, 0.007, 7, 2, uv01=True, edge=0.05)
    parts.append(p)


def build_spine(parts):
    p = Part("Spine", SPINE, "Pelvis", "torso")
    p.shell(COAT_WAIST, "cloth", 0.990, 1.245, 10, 30)
    p.patch(COAT_WAIST, "cloth", FRONT - 0.20, FRONT + 0.15, 0.995, 1.245, 0.012, 2, 6, edge=0.12)
    p.band(COAT_WAIST, 1.052, 0.044, 30, "black", 0.013)                      # SCBA waist belt
    b = COAT_WAIST.P(FRONT, 1.052, 0.020)
    p.box("steel", b, (0.060, 0.012, 0.044), bevel=0.003)
    p.box("plastic", b + Vector((0, 0.006, 0)), (0.030, 0.010, 0.026), bevel=0.003)
    # Carabiner with spare webbing, right hip
    c = COAT_WAIST.P(0.55, 1.015, 0.026)
    nrm = COAT_WAIST.N(0.55, 1.015)
    p.ring("steel", c, nrm, 0.020, 0.0042, 12, 5, 1.75)
    p.capsule("steel", c + Vector((0, 0, -0.026)), c + Vector((0, 0, -0.040)), 0.006, 6)
    # Folded work gloves / flashlight on the left hip
    q = COAT_WAIST.P(PI - 0.50, 1.040, 0.030)
    p.lathe("plastic", [(0.0, 0), (0.013, 0.001), (0.013, 0.085), (0.020, 0.100), (0.020, 0.128)], q + Vector((0, 0, -0.090)), (0, 0, 1), 12)
    p.lathe("lens", [(0.0185, 0), (0.0, 0.002)], q + Vector((0, 0, 0.0385)), (0, 0, 1), 12)
    parts.append(p)


def over_shoulder(bvh, x, start=-62.0, stop=100.0, n=12, off=0.004):
    """Strap path over the trapezius found by ray-casting the coat in the plane X = x. Angle 0 = straight up, + = front."""
    c = Vector((x, -0.01, 1.300))
    path = []
    for i in range(n):
        a = math.radians(start + (stop - start) * i / (n - 1))
        d = Vector((0, math.sin(a), math.cos(a)))
        hit = bvh.ray_cast(c + d * 0.6, -d)
        if hit[0]:
            path.append((hit[0] + hit[1] * off, hit[1]))
    # Straps are stretched webbing: bridge the small cloth folds.
    pts = [Vector(p) for p, _ in path]
    for _ in range(2):
        pts = [pts[0]] + [(pts[i - 1] + pts[i] * 2 + pts[i + 1]) / 4 + path[i][1] * 0.001 for i in range(1, len(pts) - 1)] + [pts[-1]]
    return [(q, n_) for q, (_, n_) in zip(pts, path)]


def build_chest(parts):
    p = Part("Chest", CHEST, "Spine", "torso")
    s = COAT_CHEST
    p.shell(s, "cloth", 1.196, 1.512, 14, 34, bot="hem", lip=0.006)
    bare = BVHTree.FromBMesh(p.bm)
    p.band(s, 1.250, 0.076, 34)
    p.patch(s, "cloth", FRONT - 0.21, FRONT + 0.16, 1.200, 1.465, 0.013, 2, 6, edge=0.12)
    for z in (1.300, 1.375, 1.440):                                           # hook-and-dee closures on the storm flap
        q = s.P(FRONT - 0.13, z, 0.017)
        p.box("steel", q, (0.030, 0.007, 0.012), bevel=0.002)
        p.ring("steel", s.P(FRONT + 0.03, z, 0.018), (0, 1, 0), 0.009, 0.0022, 10, 5)
    # Standing collar, open at the throat
    col, uvs = [], []
    for off, z0, z1 in ((0.0, 1.492, 1.572), (-0.010, 1.572, 1.500)):
        for k in range(3):
            z = z0 + (z1 - z0) * k / 2
            row = []
            for j in range(21):
                th = FRONT + 0.20 + (TAU - 0.40) * j / 20
                lean = (z - 1.492) * 0.12
                front = max(0.0, math.sin(th))
                row.append(Vector((math.cos(th) * (0.090 + off + lean + 0.010 * front), -0.014 + math.sin(th) * (0.088 + off + lean + 0.014 * front), z - 0.018 * front)))
            col.append(row)
            uvs.append([(j / 20 * 2, (z + (0.1 if off else 0)) / 0.34) for j in range(21)])
    half = len(col) // 2
    p.grid(col[:half] + col[half:], "cloth", uvs, False, lambda c: Vector((c.x, c.y + 0.014, 0)) * (1 if (c.x ** 2 + (c.y + 0.014) ** 2) ** 0.5 > 0.088 else -0.3))
    # Left chest radio pocket + Motorola portable, antenna and coiled lead to the lapel shoulder mic
    a = PI - 0.98
    p.patch(s, "cloth", a - 0.17, a + 0.17, 1.300, 1.412, 0.022, 3, 4)
    top = s.P(a, 1.418, 0.014)
    p.box("plastic", top, (0.050, 0.026, 0.050), Matrix.Rotation(0.55, 3, "Z"), 0.004)
    p.lathe("plastic", [(0.0, 0), (0.0065, 0.001), (0.006, 0.060), (0.0045, 0.105), (0.0, 0.108)], top + Vector((-0.014, 0, 0.022)), (-0.06, 0.02, 1), 8)
    p.lathe("yellow", [(0.0075, 0), (0.0075, 0.010), (0.0, 0.011)], top + Vector((0.008, 0.002, 0.024)), (0, 0, 1), 10)
    mic = s.P(PI - 1.14, 1.446, 0.020)
    rot = Matrix.Rotation(-0.45, 3, "X") @ Matrix.Rotation(0.30, 3, "Z")
    p.box("plastic", mic, (0.044, 0.026, 0.058), rot, 0.006)
    for k in range(4):
        p.box("steel", mic + rot @ Vector((0, 0.0135, 0.014 - 0.007 * k)), (0.026, 0.002, 0.0028), rot, 0)
    p.box("yellow", mic + rot @ Vector((-0.022, 0, 0.004)), (0.004, 0.014, 0.022), rot, 0)
    a0, a1 = mic + Vector((0, 0.002, -0.032)), top + Vector((0.016, 0.006, 0.022))
    sag = [a0.lerp(a1, t) + Vector((0.010 * math.sin(PI * t), 0.014 * math.sin(PI * t), -0.060 * math.sin(PI * t))) for t in np.linspace(0, 1, 23)]
    p.tube("plastic", [(q.x + 0.0042 * math.cos(i * 2.1), q.y + 0.0042 * math.sin(i * 2.1), q.z, 0.0024) for i, q in enumerate(sag)], 3, 1)
    # Right chest: dee ring and clipped carabiner
    q = s.P(0.98, 1.352, 0.010)
    p.box("black", q, (0.026, 0.010, 0.040), Matrix.Rotation(-0.55, 3, "Z"), 0.002)
    p.ring("steel", q + Vector((0.005, 0.012, -0.040)), (0.5, 0.85, 0), 0.015, 0.0036, 12, 5, 1.75)
    parts.append(p)
    return bare


def build_scba(parts, coat):
    """Scott-style air pack: back frame, yellow/carbon 4500 psi bottle, harness, gauge console and PASS alarm."""
    p = Part("SCBA_Pack", PACK, "Chest", "torso")
    yb = -0.270
    p.box("plastic", (0, -0.176, 1.225), (0.215, 0.020, 0.420), bevel=0.008)
    for x in (-0.088, 0.088):
        p.capsule("plastic", (x, -0.190, 1.030), (x, -0.190, 1.425), 0.012, 8)
    p.box("plastic", (0, -0.198, 1.030), (0.150, 0.050, 0.070), bevel=0.010)
    r = 0.080
    prof = [(0.022, 0.0), (0.030, 0.002), (0.056, 0.016), (0.074, 0.040), (r, 0.068), (r, 0.400), (0.075, 0.432), (0.056, 0.458), (0.028, 0.473), (0.0, 0.476)]
    # u = 0.5 must face away from the wearer, so start the seam on the +Y side
    p.lathe("bottle", prof, (0, yb, 1.020), (0, 0, 1), 20, ref=(0, 1, 0))
    for z in (1.135, 1.380):                                                  # bottle bands with cam latch
        p.lathe("black", [(r + 0.001, -0.017), (r + 0.005, -0.016), (r + 0.005, 0.016), (r + 0.001, 0.017)], (0, yb, z), (0, 0, 1), 20)
        for x in (-1, 1):
            p.box("plastic", (x * 0.066, -0.212, z), (0.022, 0.060, 0.034), bevel=0.004)
    p.box("steel", (0.058, yb - 0.060, 1.380), (0.040, 0.014, 0.022), Matrix.Rotation(0.75, 3, "Z"), 0.003)
    # Valve, handwheel and high-pressure line (bottle is carried valve-down)
    p.lathe("brass", [(0.021, 0), (0.021, 0.022), (0.016, 0.030), (0.016, 0.040), (0.0, 0.041)], (0, yb, 1.024), (0, 0, -1), 14)
    p.lathe("plastic", [(0.010, 0), (0.010, 0.028), (0.025, 0.030), (0.027, 0.040), (0.025, 0.052), (0.0, 0.054)], (0.008, yb, 1.000), (1, 0, 0), 12)
    p.lathe("gauge", [(0.016, 0), (0.0, 0.0005)], (-0.034, yb, 1.000), (-1, 0, 0), 14)
    p.lathe("steel", [(0.011, 0), (0.018, 0.008), (0.018, 0.030)], (-0.006, yb, 1.000), (-1, 0, 0), 14)
    p.tube("black", [(0.0, yb + 0.018, 0.992, 0.007), (-0.02, yb + 0.060, 0.985, 0.007), (-0.07, -0.205, 1.010, 0.007), (-0.105, -0.185, 1.080, 0.007)], 7, 3)
    # Shoulder harness, padded over the top and adjustable webbing down the chest
    for s in (1, -1):
        path = over_shoulder(coat, s * 0.108)
        p.strap("black", path, 0.052, 0.011)
        p.strap("trim", [(q + n * 0.011, n) for q, n in path[6:10]], 0.026, 0.0015)
        q, n = path[-1]
        p.box("steel", q + n * 0.010, (0.046, 0.008, 0.030), bevel=0.002)
        for a0, a1, zt in ((0.98, 0.20, 1.205), (0.20, -0.85, 1.175)):        # lower webbing back to the belt
            web = []
            for k in range(5):
                t = k / 4
                ang = a0 + (a1 - a0) * t
                th = ang if s > 0 else PI - ang
                z = {0.98: 1.285, 0.20: 1.205}[a0] * (1 - t) + zt * t
                web.append((COAT_CHEST.P(th, z, 0.006), COAT_CHEST.N(th, z)))
            p.strap("black", web, 0.026, 0.004)
    chest = [(COAT_CHEST.P(FRONT + a, 1.350, 0.019), COAT_CHEST.N(FRONT + a, 1.350)) for a in np.linspace(-0.62, 0.62, 9)]
    p.strap("black", chest, 0.026, 0.004)
    p.box("plastic", COAT_CHEST.P(FRONT, 1.350, 0.026), (0.050, 0.014, 0.034), bevel=0.004)
    # Right shoulder gauge console (faces up at the wearer) and its armoured line
    q, n = over_shoulder(coat, 0.108)[8]
    g = q + n * 0.022
    p.lathe("plastic", [(0.0, -0.014), (0.026, -0.012), (0.030, 0.004), (0.027, 0.008)], g, n + Vector((0, 0, 0.5)), 18)
    p.lathe("gauge", [(0.027, 0.0078), (0.0, 0.0085)], g, n + Vector((0, 0, 0.5)), 18, ref=(0, 0, 1))
    line = over_shoulder(coat, 0.132, -58, 62, 10, 0.014)
    p.tube("rubber", [(*q2, 0.0065) for q2, _ in line] + [(*g, 0.006)], 5, 1)
    # Left: low-pressure hose over the shoulder to the mask-mounted regulator parked on the waist belt
    line = over_shoulder(coat, -0.140, -58, 88, 10, 0.016)
    hose = [(*q2, 0.0095) for q2, _ in line] + [(-0.165, 0.158, 1.215, 0.0095), (-0.150, 0.172, 1.130, 0.0095), (-0.118, 0.166, 1.092, 0.0095)]
    p.tube("rubber", hose, 7, 1)
    p.lathe("plastic", [(0.0, 0), (0.030, 0.002), (0.034, 0.014), (0.032, 0.030), (0.020, 0.036), (0.0, 0.037)], (-0.100, 0.150, 1.088), (0.1, 1, 0.1), 18)
    p.lathe("yellow", [(0.014, 0.0), (0.014, 0.004), (0.0, 0.005)], (-0.0965, 0.186, 1.0915), (0.1, 1, 0.1), 12)
    # PASS alarm housing on the frame; its LED is a separate node so Godot can blink it
    p.box("plastic", (0.100, -0.228, 1.075), (0.046, 0.050, 0.076), bevel=0.008)
    p.box("yellow", (0.100, -0.254, 1.052), (0.030, 0.004, 0.012), bevel=0.001)
    parts.append(p)
    led = Part("PASS_LED", (0.100, -0.254, 1.088), "SCBA_Pack", "led")
    led.lathe("led", [(0.0115, 0), (0.0105, 0.004), (0.006, 0.007), (0.0, 0.008)], (0.100, -0.2525, 1.088), (0, -1, 0), 12)
    led.lathe("led", [(0.008, 0), (0.007, 0.003), (0.0, 0.005)], (0.1225, -0.232, 1.095), (1, 0, 0), 10)
    parts.append(led)


# --- HEAD -----------------------------------------------------------------------------------------------------------

HC = Vector((0, 0.008, 1.686))      # head centre; chin at -0.112, crown at +0.122


def head_point(lon, lat):
    """lon 0 = nose (+Y), + toward +X. lat -90..90 deg."""
    cl, sl = math.cos(lat), math.sin(lat)
    x, y, z = math.sin(lon) * cl, math.cos(lon) * cl, sl
    rz = 0.120 if z > 0 else 0.114
    p = Vector((x * 0.0760, y * 0.0960, z * rz))
    low = max(0.0, -p.z / 0.114)
    # Square jaw: lower half narrows slowly, then the chin; the nape stays back
    p.x *= 1.0 - 0.10 * low ** 1.5
    w = math.sqrt(max(0.0, 1 - z * z))
    if z < 0 and w > 1e-4:
        fuller = (1 - abs(z) ** 3.2) ** (1 / 3.2) / w
        k = min(fuller, 2.6)
        p.x *= 1 + (k - 1) * (0.55 if y > 0 else 0.20)
        p.y *= 1 + (k - 1) * (0.78 if y > 0 else 0.0)
    if y > 0:
        ax, zz = abs(p.x), p.z
        g = lambda cx, cz, sx, sz: math.exp(-(((ax if cx else p.x) - cx) / sx) ** 2 - ((zz - cz) / sz) ** 2)
        d = 0.0055 * g(0.026, 0.024, 0.024, 0.009) + 0.003 * g(0, 0.022, 0.012, 0.012)          # brow ridge
        d -= 0.0140 * g(0.031, 0.004, 0.015, 0.0115)                                            # eye sockets
        d += 0.0100 * g(0, 0.004, 0.0075, 0.018) + 0.0180 * g(0, -0.018, 0.0085, 0.015)          # nose bridge
        d += 0.0215 * g(0, -0.034, 0.0100, 0.0085) + 0.0110 * g(0.0125, -0.037, 0.0055, 0.0065)  # tip, alae
        d -= 0.0030 * g(0, -0.052, 0.0055, 0.006) * 0.5                                               # philtrum
        d += 0.0042 * g(0, -0.0610, 0.019, 0.0060) + 0.0050 * g(0, -0.0755, 0.017, 0.0065)       # lips
        d -= 0.0012 * g(0, -0.0680, 0.024, 0.0030) + 0.0025 * g(0, -0.0860, 0.018, 0.0050)
        d += 0.0080 * g(0, -0.0980, 0.018, 0.011)                                               # chin
        d += 0.0050 * g(0.046, -0.016, 0.015, 0.013) - 0.0045 * g(0.046, -0.052, 0.014, 0.020)   # cheekbone, hollow
        p.y += d
    return HC + p


def head_uv(p, lon):
    return (lon / TAU + 0.5, (p.z - HC.z + 0.170) / 0.290)


def build_head(parts):
    nk = Part("Neck", NECK, "Chest", "head")
    nk.tube("skin", [(0, -0.018, 1.455, 0.060, 0.062), (0, -0.014, 1.530, 0.056, 0.060), (0, -0.006, 1.610, 0.056, 0.064)], 16, 2, ref=(1, 0, 0))
    for f in nk.bm.faces:                                                     # plain skin from the nape of the face map
        for lp in f.loops:
            lp[nk.uv].uv = (0.30 + lp[nk.uv].uv[0] * 0.02, 0.52 + (lp.vert.co.z - 1.5) * 0.2)
    # Nomex hood pulled down and bunched around the throat
    pts, uvs = [], []
    for i in range(25):
        a = TAU * i / 24
        fr = max(0.0, math.sin(a))
        c = Vector((math.cos(a) * 0.064, -0.014 + math.sin(a) * (0.070 + 0.006 * fr), 1.566 - 0.030 * fr))
        o = Vector((math.cos(a), math.sin(a), 0))
        ring = []
        for k in range(7):
            b = TAU * k / 7
            r = 0.0155 * (1 + 0.25 * math.sin(5 * a + 2 * b) + 0.18 * math.sin(11 * a - b))
            ring.append(c + o * r * math.cos(b) * 0.95 + Vector((0, 0, r * math.sin(b) * 1.55)))
        pts.append(ring)
        uvs.append([(k / 7 * 0.6, i / 24 * 3) for k in range(8)])
    nk.grid(pts, "black", uvs, True, lambda q: q - (Vector((0, -0.014, 1.566)) + Vector((q.x, q.y + 0.014, 0)).normalized() * 0.066))
    parts.append(nk)

    h = Part("Head", HEAD, "Neck", "head")
    lons = []
    for lo, hi, n in ((-180, -75, 5), (-75, -24, 7), (-24, 24, 14), (24, 75, 7), (75, 180, 5)):
        lons += [math.radians(lo + (hi - lo) * k / n) for k in range(n)]
    lats = [math.radians(a) for a in (-82, -70, -60, -53, -48, -44, -40.5, -37.5, -35, -32, -28.5, -25, -21.5, -18, -14.5, -11, -7, -3, 1, 5, 9, 13, 18, 27, 42, 65)]
    pts = [[head_point(lo, la) for lo in lons] for la in lats]
    uvs = [[head_uv(pts[i][j % len(lons)], lons[j] if j < len(lons) else PI) for j in range(len(lons) + 1)] for i in range(len(lats))]
    h.grid(pts, "skin", uvs, True, HC, True, True)
    skull = BVHTree.FromBMesh(h.bm)
    for s in (-1, 1):
        # Eyeball (polar UV aimed down +Y with a touch of toe-out) and an upper + lower lid
        e = HC + Vector((s * 0.0310, 0.0715, 0.0045))
        rot = Matrix.Rotation(-s * 0.06, 3, "Z")
        eye, euv = [], []
        for i in range(6):
            a = PI * 0.62 * (i + 0.02) / 5
            eye.append([e + rot @ (Vector((math.sin(a) * math.cos(b), math.cos(a), math.sin(a) * math.sin(b))) * 0.0125) for b in [TAU * k / 10 for k in range(10)]])
            euv.append([(k / 10, a / PI) for k in range(11)])
        h.grid(eye, "eye", euv, True, e)
        for lo, hi, r in ((7, 88, 0.0139), (-74, -15, 0.0136)):
            lid, luv = [], []
            for i in range(4):
                la = math.radians(lo + (hi - lo) * i / 3)
                row = []
                for k in range(9):
                    lo2 = math.radians(-84 + 168 * k / 8)
                    droop = (1 - math.cos(lo2)) * 0.10 * (1 if lo > 0 else -1)
                    row.append(e + Vector((math.sin(lo2) * math.cos(la - droop), math.cos(lo2) * math.cos(la - droop), math.sin(la - droop))) * r)
                lid.append(row)
                luv.append([(0.5 + s * 0.13 + 0.002 * k, 0.645 + 0.004 * i) for k in range(9)])
            h.grid(lid, "skin", luv, False, e)
        # Ear: cupped ellipse with a raised helix and lobe
        ear, cuv = [], []
        ec = HC + Vector((s * 0.0745, -0.010, -0.004))
        for i, (q, lift) in enumerate(((1.0, -0.006), (1.04, 0.006), (0.92, 0.013), (0.74, 0.011), (0.50, 0.004), (0.22, 0.003))):
            row = []
            for k in range(11):
                a = TAU * k / 11
                ry, rz = 0.0175, 0.0315 * (1.0 if math.sin(a) > 0 else 0.92)
                row.append(ec + Vector((s * (lift + 0.010 * max(0.0, -math.cos(a)) * (1 if i else 0)), math.cos(a) * ry * q - 0.004 * math.sin(a), math.sin(a) * rz * q)))
            ear.append(row)
            cuv.append([(0.33, 0.53 + 0.003 * i) for _ in range(12)])
        h.grid(ear, "skin", cuv, True, lambda c, s=s: Vector((s, 0, 0)), False, True)
    # Chin strap: down both cheeks, under the jaw
    cs = []
    for k in range(17):
        a = math.radians(-100 + 200 * k / 16)
        o = HC + Vector((0, 0.022 + 0.014 * max(0.0, math.cos(a)), -0.020))
        d = Vector((math.sin(a), 0, -math.cos(a)))
        hit = skull.ray_cast(o + d * 0.3, -d)
        cs.append((hit[0] + d * 0.0015, d))
    h.strap("black", cs, 0.017, 0.003)
    h.box("plastic", cs[4][0] + cs[4][1] * 0.004, (0.008, 0.022, 0.026), Matrix.Rotation(0.25, 3, "Y"), 0.002)
    parts.append(h)


# --- HELMET ---------------------------------------------------------------------------------------------------------

SHIELD_W, SHIELD_H = 0.112, 0.142


def shield_half_width(v):
    """Half width (m) of the front piece at height fraction v."""
    return np.interp(v, [0, 0.10, 0.35, 0.62, 0.80, 0.90, 0.96, 1.0], np.array([0.040, 0.0475, 0.0540, 0.0530, 0.0455, 0.0400, 0.0340, 0.0240]))


def build_helmet(parts):
    p = Part("Helmet", HELMET, "Head", "head")
    o = Vector((0, 0.002, 1.738))
    RX, RY, RZ = 0.1020, 0.1250, 0.1160

    def dome(th, la, off=0.0):
        c, s = math.cos(la) ** 0.86, math.sin(la)
        rib = max(0.0, math.cos(4 * th)) ** 22 * 0.0042 * (1 - smoothstep(0.85, 1.3, la)) * smoothstep(0.02, 0.16, la)
        seam = -0.0012 * max(0.0, math.cos(4 * th + PI)) ** 40
        n = Vector((math.cos(th) / RX, math.sin(th) / RY, 0)).normalized() * math.cos(la) + Vector((0, 0, s))
        return o + Vector((RX * c * math.cos(th), RY * c * math.sin(th), RZ * s)) + n * (rib + seam + off)

    n = 48
    lats = [0, 0.10, 0.28, 0.54, 0.84, 1.14, 1.38]
    ths = [TAU * k / n for k in range(n)]
    p.grid([[dome(t, la) for t in ths] for la in lats], "helmet", [[(4 * k / n, la * 0.5) for k in range(n + 1)] for la in lats], True, o, cap1=True)
    # Leather comb from the eagle over the crown to the back
    comb = [(0.0, *(dome(FRONT if a > 0 else BACK, PI / 2 - abs(a), 0.003))[1:], 0.007, 0.0065) for a in np.linspace(0.95, -1.35, 12)]
    p.tube("helmet", comb, 6, 1, ref=(1, 0, 0))

    # Duck-bill brim: short at the sides, long and dropped over the neck
    def brim(th, t):
        s = math.sin(th)
        back, front = max(0.0, -s), max(0.0, s)
        ext = 0.027 + 0.020 * front ** 2 + 0.078 * back ** 2.2
        drop = 0.010 + 0.004 * front + 0.040 * back ** 2
        c, sn = math.cos(th), math.sin(th)
        rad = Vector((RX * c, RY * sn, 0))
        return o + rad + rad.normalized() * ext * t + Vector((0, 0, 0.002 - drop * max(t, 0.0) ** 1.35 + 0.004 * t * math.cos(2 * th)))
    up = Vector((0, 0, 1))
    m = 36
    bt = [TAU * k / m for k in range(m)]
    prof = [(-0.05, 0.001), (0.45, 0.001), (0.95, 0.003), (1.02, 0.0005), (0.98, -0.0045), (0.55, -0.004), (-0.10, -0.004)]
    p.grid([[brim(t, q) + up * h for t in bt] for q, h in prof], "helmet", [[(c.x / 0.22, c.y / 0.22) for c in (brim(TAU * k / m, q) for k in range(m + 1))] for q, _ in prof], True,
           lambda c: Vector((0, 0, 1)) if c.z > brim(math.atan2(c.y - o.y, c.x), 0.5).z - 0.03 else Vector((c.x, c.y, 0)))
    # Brass-edged hatband and black liner closing the underside
    p.grid([[dome(t, la, 0.0025) for t in bt] for la in (0.015, 0.10)], "black", [[(3 * k / m, v) for k in range(m + 1)] for v in (0, 0.08)], True, o)
    p.grid([[o + Vector((RX * q * math.cos(t), RY * q * math.sin(t), -0.003 + h)) for t in bt] for q, h in ((1.0, 0), (0.84, 0.001), (0.80, 0.030))],
           "plastic", [[(k / m, i) for k in range(m + 1)] for i in range(3)], True, lambda c: Vector((0, 0, -1)))
    # Nomex ear / neck curtain
    cur, cuv = [], []
    for z, r in ((1.736, 1.0), (1.690, 1.03), (1.640, 1.06), (1.608, 1.09), (1.608, 1.05), (1.690, 0.98)):
        row = []
        for k in range(21):
            th = math.radians(196 + 148 * k / 20)
            wob = 0.0035 * math.sin(7 * th) * (1.736 - z) / 0.1
            lift = 0.022 * (abs(k - 10) / 10) ** 3 * (1.736 - z) / 0.12
            row.append(Vector((math.cos(th) * (0.092 * r + wob), 0.004 + math.sin(th) * (0.112 * r + wob), z + lift)))
        cur.append(row)
        cuv.append([(k / 20 * 2.4, z * 6 + (1 if r == 0.98 else 0)) for k in range(21)])
    p.grid(cur, "black", cuv, False, lambda c: Vector((c.x, c.y, 0)))

    # Front piece: curved leather shield standing off the dome on its brass holder
    def shield(u, v, back=0.0):
        hw = float(shield_half_width(v))
        x = (u - 0.5) * 2 * hw
        return Vector((x, 0.151 - 1.5 * x * x - back - 0.026 * v ** 2, 1.738 + SHIELD_H * v))
    vs = [0, 0.05, 0.10, 0.22, 0.35, 0.50, 0.62, 0.72, 0.80, 0.90, 0.96, 1.0]
    us = [0, 0.25, 0.5, 0.75, 1.0]
    # Seen from the front, +X is on the left
    p.grid([[shield(u, v) for u in us] for v in vs], "shield", [[(0.5 - shield(u, v).x / SHIELD_W, v) for u in us] for v in vs], False, lambda c: Vector((0, 1, 0.1)))
    p.grid([[shield(u, v, 0.006) for u in us] for v in vs], "helmet", [[(u, v) for u in us] for v in vs], False, lambda c: Vector((0, -1, 0)))
    edge = [(0, v) for v in vs] + [(u, 1.0) for u in us[1:-1]] + [(1, v) for v in reversed(vs)]
    p.grid([[shield(u, v) for u, v in edge], [shield(u, v, 0.006) for u, v in edge]], "brass", [[(0, 0)] * len(edge)] * 2, False, lambda c: c - Vector((0, 0.145, 1.805)))
    # Ribbed brass eagle: body climbing off the crown, neck, beak over the shield, swept wings
    body = [(0, 0.052, 1.852, 0.006, 0.004), (0, 0.078, 1.866, 0.013, 0.009), (0, 0.102, 1.876, 0.014, 0.011), (0, 0.120, 1.888, 0.009, 0.009), (0, 0.132, 1.897, 0.0085, 0.0085), (0, 0.143, 1.893, 0.005, 0.006), (0, 0.151, 1.884, 0.0016, 0.002)]
    p.tube("brass", body, 7, 2, ref=(1, 0, 0))
    for s in (-1, 1):
        for k in range(3):                                                    # layered feathers give the ribbed look
            a, b = 0.004 * k, 0.010 * k
            p.tube("brass", [(s * 0.008, 0.100 - b, 1.874 - a, 0.007, 0.0025), (s * 0.024, 0.090 - b, 1.870 - a, 0.008, 0.0022), (s * (0.044 - 0.005 * k), 0.066 - b, 1.852 - 2.2 * a, 0.002, 0.001)], 5, 1, ref=(0, 1, 0))
    p.box("brass", (0, 0.124, 1.812), (0.014, 0.012, 0.110), Matrix.Rotation(0.18, 3, "X"), 0.002)

    # Lime-yellow reflective tetrahedrons round the crown
    for deg in (22.5, 157.5, 202.5, 247.5, 292.5, 337.5):
        a = math.radians(deg)
        tet = [[dome(a + (u - 0.5) * 0.52 * (1 - 0.62 * v), 0.17 + 0.42 * v, 0.0022) for u in (0, 0.33, 0.67, 1)] for v in (0, 0.5, 1)]
        p.grid(tet, "lime", [[(u, v) for u in range(4)] for v in range(3)], False, o)
    # Goggle strap round the hatband, buckle at the back
    p.grid([[dome(t, la, 0.0062) for t in bt] for la in (0.075, 0.085, 0.215, 0.225)], "black", [[(4 * k / m, v) for k in range(m + 1)] for v in (0, 0.01, 0.15, 0.16)], True, o)
    # Flip-down Bourkes: two clear lenses hinged on the brim either side of the shield
    for s in (-1, 1):
        fr = [[], []]
        for i, v in enumerate((0, 1)):
            for u in np.linspace(0, 1, 6):
                th = FRONT - s * (0.42 + 0.50 * u)
                q = brim(th, 0.80) + up * (0.008 + 0.046 * v)
                fr[i].append(q + Vector((math.cos(th), math.sin(th), 0)) * (0.004 + 0.012 * v))
        outward = lambda c: Vector((c.x, c.y, 0))
        uv = [[(u, v) for u in range(6)] for v in range(2)]
        p.grid(fr, "lens", uv, False, outward)
        p.grid([[q - Vector((q.x, q.y, 0)).normalized() * 0.002 for q in r] for r in fr], "lens", uv, False, lambda c: -outward(c))
        loop = fr[0] + fr[1][::-1] + fr[0][:1]
        p.tube("plastic", [(*q, 0.0026) for q in loop], 5, 1)
        p.capsule("brass", fr[0][0] - up * 0.006, fr[0][0] + up * 0.008, 0.0048, 6)
    p.ring("brass", brim(BACK, 0.86) + up * 0.006, (0, 0.2, 1), 0.009, 0.0022, 12, 5)      # hanging ring
    parts.append(p)


# --- LIMBS ----------------------------------------------------------------------------------------------------------

def build_arm(parts):
    a = Part("UpperArmR", SHOULDER, "ShoulderR", "armR")
    a.shell(UPPER, "cloth", 1.140, 1.412, 14, 20, bot="ball", top="ball", dome=0.72)
    a.patch(UPPER, "cloth", 0.0 - 1.05, 0.0 + 1.05, 1.360, 1.418, 0.005, 5, 2)                  # shoulder cap
    a.band(UPPER, 1.292, 0.060, 20)
    f = Part("ForearmR", ELBOW, "ElbowR", "armR")
    f.shell(FORE, "cloth", 0.886, 1.132, 12, 20, bot="hem", top="ball", lip=0.003)
    f.patch(FORE, "black", BACK - 0.85, BACK + 0.85, 1.040, 1.142, 0.010, 4, 3)                 # elbow reinforcement
    f.band(FORE, 0.944, 0.064, 20)
    f.band(FORE, 0.894, 0.020, 20, "black", 0.004)
    parts += [a, f, build_glove()]


def build_glove():
    """Leather structural glove closed round a 38 mm grip channel that runs fore-aft through SOCKET."""
    h = Part("HandR", WRIST, "ForearmR", "armR")
    wx, wy, wz = WRIST
    c = Vector(SOCKET)
    h.tube("black", [(wx, wy, wz + 0.060, 0.040, 0.043), (wx, wy, wz + 0.010, 0.041, 0.045), (wx, wy, wz - 0.004, 0.038, 0.043)], 12, 1, ref=(1, 0, 0))
    palm = [(wx, wy, wz + 0.006, 0.034, 0.040), (wx + 0.001, wy + 0.002, wz - 0.020, 0.028, 0.043), (wx + 0.006, wy + 0.003, wz - 0.048, 0.0215, 0.050),
            (wx + 0.009, wy + 0.002, wz - 0.072, 0.0185, 0.052), (wx + 0.008, wy, wz - 0.088, 0.015, 0.049)]
    h.tube("glove", palm, 12, 2, ref=(1, 0, 0), power=2.5)
    h.tube("black", [(wx + 0.027, wy - 0.030, wz - 0.066, 0.005, 0.006), (wx + 0.030, wy + 0.002, wz - 0.070, 0.006, 0.008), (wx + 0.027, wy + 0.036, wz - 0.066, 0.005, 0.006)], 7, 3, ref=(1, 0, 0))   # knuckle guard
    for y, r, reach in ((0.038, 0.0130, 196), (0.0125, 0.0138, 206), (-0.0135, 0.0132, 204), (-0.0380, 0.0118, 190)):
        pts = [(wx + 0.012, c.y + y * 0.95, wz - 0.062, r * 0.9)]
        for k in range(5):
            ang = math.radians(12 - (reach + 12) * k / 4)
            R = 0.0315
            rr = r * (1.05 if k in (0, 2) else 0.97) * (0.80 if k == 4 else 1.0)
            pts.append((c.x + math.cos(ang) * R, c.y + y, c.z + math.sin(ang) * R, rr))
        h.tube("glove", pts, 7, 2, ref=(0, 1, 0))
    thumb = [(wx - 0.006, wy + 0.022, wz - 0.022, 0.017), (wx - 0.022, wy + 0.046, wz - 0.040, 0.0165), (wx - 0.042, wy + 0.052, wz - 0.058, 0.0150), (wx - 0.056, wy + 0.042, wz - 0.078, 0.0140), (wx - 0.060, wy + 0.030, wz - 0.094, 0.0105)]
    h.tube("glove", thumb, 7, 2)
    return h


def build_leg(parts):
    t = Part("ThighR", HIP, "HipR", "legR")
    t.shell(THIGH, "cloth", 0.495, 0.880, 14, 20, bot="ball", top="ball")
    t.patch(THIGH, "cloth", -0.62, 0.52, 0.600, 0.745, 0.017, 3, 3, bulge=0.004)                # cargo pocket
    t.patch(THIGH, "cloth", -0.68, 0.58, 0.712, 0.758, 0.024, 4, 2)
    s = Part("ShinR", KNEE, "KneeR", "legR")
    s.shell(SHIN, "cloth", 0.112, 0.490, 16, 20, bot="hem", top="ball", lip=0.004, seal=True)
    s.patch(SHIN, "black", FRONT - 0.95, FRONT + 0.95, 0.368, 0.506, 0.014, 5, 4, bulge=0.005)  # padded knee
    s.band(SHIN, 0.222, 0.076, 20)
    s.band(SHIN, 0.124, 0.026, 20, "black", 0.004)
    parts += [t, s, build_boot()]


def build_boot():
    """Bunker boot: rubber foxing, yellow toe stripe and welt, lugged sole. Lowest lug at z = 0."""
    b = Part("BootR", ANKLE, "AnkleR", "legR")
    ax, ay, _ = ANKLE
    b.tube("rubber", [(ax, ay - 0.002, 0.176, 0.030, 0.034), (ax, ay - 0.003, 0.160, 0.052, 0.058), (ax, ay - 0.005, 0.120, 0.060, 0.068)], 14, 1, ref=(1, 0, 0))   # domed about the ankle so it never breaks the cuff
    half = lambda t: float(np.interp(t, [0, 0.04, 0.12, 0.25, 0.42, 0.58, 0.74, 0.86, 0.94, 0.98, 1.0], [0.018, 0.030, 0.0400, 0.0425, 0.0390, 0.0440, 0.0520, 0.0500, 0.0385, 0.0240, 0.012]))
    y0, y1 = -0.100, 0.202
    curve = lambda t: ax + 0.006 * smoothstep(0.35, 0.9, t) - 0.004

    def outline(n, grow=0.0):
        """Closed footprint, heel to toe up the outside and back down the inside."""
        ts = [0.5 - 0.5 * math.cos(PI * k / (n // 2)) for k in range(n // 2 + 1)]
        L, M = y1 - y0, 0.5 * (y0 + y1)
        pt = lambda t, s: Vector((curve(t) + s * (half(t) + grow), M + (y0 + L * t - M) * (1 + 2 * grow / L), 0))
        return [pt(t, 1) for t in ts] + [pt(t, -1) for t in reversed(ts[1:-1])]
    n = 28
    base = outline(n)
    cen = sum(base, Vector()) / n
    # Upper: shrink the footprint toward the instep ridge as it climbs
    H = lambda y: float(np.interp(y, [-0.10, -0.03, 0.02, 0.07, 0.12, 0.17, 0.205], [0.150, 0.158, 0.146, 0.112, 0.088, 0.078, 0.052]))
    rows, uv = [], []
    for i, (q, zf) in enumerate(((1.0, 0.0), (1.02, 0.22), (0.99, 0.45), (0.90, 0.68), (0.72, 0.86), (0.44, 0.97), (0.14, 1.0))):
        row = []
        for p in base:
            y = cen.y + (p.y - cen.y) * (1 - (1 - q) * (0.55 if p.y > cen.y else 0.30))
            row.append(Vector((curve((y - y0) / (y1 - y0)) + (p.x - curve((p.y - y0) / (y1 - y0))) * q, y, 0.034 + (H(y) - 0.034) * zf)))
        rows.append(row)
        uv.append([(k / n * 3, i * 0.12) for k in range(n + 1)])
    up_surf = rows
    b.grid(rows, "rubber", uv, True, cen + Vector((0, 0, 0.05)), cap1=True)
    # Yellow toe-cap stripe: band of the upper offset outward, front of the foot only
    L = [k for k in range(n) if base[k].y > 0.095]
    L.sort(key=lambda k: math.atan2(base[k].y - 0.06, base[k].x - ax))
    stripe = []
    for q0, q1, f in ((1, 2, 0.15), (1, 2, 0.75)):
        stripe.append([up_surf[q0][k].lerp(up_surf[q1][k], f) + (base[k] - Vector((ax, 0.06, 0))).normalized() * 0.0035 for k in L])
    b.grid(stripe, "yellow", [[(k, v) for k in range(len(L))] for v in (0, 1)], False, Vector((ax, 0.06, 0.05)))
    # Welt + midsole + outsole
    for mat, g0, za, zb in (("yellow", 0.0050, 0.030, 0.038), ("rubber", 0.0060, 0.012, 0.031)):
        o = outline(n, g0)
        b.grid([[Vector((p.x, p.y, z)) + (p - cen).normalized() * e for p in o] for z, e in ((za, -0.004), (za + 0.001, 0), (zb - 0.001, 0), (zb, -0.004))],
               mat, [[(k / n * 3, v * 0.05) for k in range(n + 1)] for v in range(4)], True, cen + Vector((0, 0, 0.5 * (za + zb))), cap0=True, cap1=True)
    for i in range(9):                                                        # chevron lugs, arch left clear
        t = 0.055 + 0.105 * i
        if 0.34 < t < 0.50:
            continue
        for s in (-1, 1):
            hw = half(t) * 0.96 + 0.003
            b.box("rubber", (curve(t) + s * hw * 0.54, y0 + (y1 - y0) * t, 0.0075), (hw * 0.90, 0.019, 0.015), Matrix.Rotation(s * 0.22, 3, "Z"), 0)
    return b


# =============================================================================
# 5. ASSEMBLY
# =============================================================================

JOINTS = []   # (name, position, parent)


def assemble(mats):
    parts = []
    build_pelvis(parts)
    build_spine(parts)
    coat = build_chest(parts)
    build_scba(parts, coat)
    build_head(parts)
    build_helmet(parts)
    right = []
    build_arm(right)
    build_leg(right)
    for p in right:
        parts.append(p)
        L = lambda s: s[:-1] + "L"
        parts.append(mirrored(p, L(p.name), L(p.parent), p.group[:-1] + "L", mx(p.pivot)))
    for name, pos, parent in (("Hip", HIP, "Pelvis"), ("Knee", KNEE, "Thigh"), ("Ankle", ANKLE, "Shin"), ("Shoulder", SHOULDER, "Chest"), ("Elbow", ELBOW, "UpperArm"), ("ToolSocket", SOCKET, "Hand")):
        for s in "RL":
            JOINTS.append((name + s, Vector(pos if s == "R" else mx(pos)), parent + (s if parent not in ("Pelvis", "Chest") else "")))

    for p in parts:
        p.finish_mesh()
    bake_vertex_colour(parts)

    scene = bpy.context.scene.collection
    objs, pivots, parent_of = {}, {}, {}
    root = bpy.data.objects.new("Root", None)
    scene.objects.link(root)
    objs["Root"], pivots["Root"] = root, Vector()
    tris = {}
    for p in parts:
        me = bpy.data.meshes.new(p.name)
        bmesh.ops.translate(p.bm, verts=p.bm.verts, vec=-p.pivot)
        p.bm.to_mesh(me)
        tris[p.name] = len(p.bm.faces)
        p.bm.free()
        for k in p.mats:
            me.materials.append(mats[k])
        me.color_attributes.active_color_index = 0
        me.color_attributes.render_color_index = 0
        ob = bpy.data.objects.new(p.name, me)
        scene.objects.link(ob)
        objs[p.name], pivots[p.name], parent_of[p.name] = ob, p.pivot, p.parent
    for name, pos, parent in JOINTS:
        ob = bpy.data.objects.new(name, None)
        ob.empty_display_size = 0.05
        scene.objects.link(ob)
        objs[name], pivots[name], parent_of[name] = ob, pos, parent
        if name.startswith("ToolSocket"):
            ob.rotation_euler.x = -PI / 2
    for name, par in parent_of.items():
        objs[name].parent = objs[par]
        objs[name].location = pivots[name] - pivots[par]
    return tris, pivots, parent_of


def bake_vertex_colour(parts):
    """Ray-traced AO inside each limb group, then soot and road grime, stored as linear COLOR_0."""
    groups = {}
    for p in parts:
        groups.setdefault(p.group, []).append(p)
    golden = PI * (3 - math.sqrt(5))
    dirs = []
    for i in range(36):
        z = (i + 0.5) / 36
        dirs.append(Vector((math.sqrt(1 - z * z) * math.cos(golden * i), math.sqrt(1 - z * z) * math.sin(golden * i), z)))
    seed = zlib.crc32(b"station9") % 97
    for name, members in groups.items():
        verts, polys = [], []
        for p in members:
            p.bm.verts.ensure_lookup_table()
            p.bm.verts.index_update()
            base = len(verts)
            verts += [v.co.copy() for v in p.bm.verts]
            polys += [[base + v.index for v in f.verts] for f in p.bm.faces if p.mats[f.material_index] != "lens"]
        tree = BVHTree.FromPolygons(verts, polys)
        for p in members:
            layer = p.bm.loops.layers.color.new("Col")
            cloth = {i for i, m in enumerate(p.mats) if m in ("cloth", "glove", "rubber", "trim", "letters")}
            shade = {}
            for v in p.bm.verts:
                q = v.normal.to_track_quat("Z", "Y")
                hit, org = 0.0, v.co + v.normal * 0.0025
                for d in dirs:
                    h = tree.ray_cast(org, q @ d, 0.16)
                    if h[0]:
                        hit += 1.0 - 0.55 * h[3] / 0.16
                shade[v.index] = max(0.38, 1.0 - 0.85 * hit / len(dirs))
            for f in p.bm.faces:
                for lp in f.loops:
                    v = lp.vert
                    a = shade[v.index]
                    r = g = b = a
                    if name == "led" or p.mats[f.material_index] in ("lens", "eye", "gauge"):
                        r = g = b = 1.0
                    elif f.material_index in cloth:
                        z = v.co.z
                        n1 = 0.5 + 0.5 * nz(v.co, 9.0, seed)
                        n2 = 0.5 + 0.5 * nz(v.co, 31.0, seed + 5)
                        soot = 0.50 * (1 - smoothstep(0.08, 0.62, z)) * n1 * 1.5            # boots & shins
                        if p.group.startswith("arm"):
                            soot = max(soot, 0.42 * (1 - smoothstep(0.84, 1.12, z)) * n1 * 1.4)  # cuffs
                        soot = min(0.62, soot + 0.20 * max(0.0, n1 * n2 * 2 - 0.62))
                        r, g, b = a * (1 - soot * 0.86), a * (1 - soot * 0.90), a * (1 - soot * 0.95)
                    lp[layer] = (r, g, b, 1.0)


def export():
    GLB.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.export_scene.gltf(filepath=str(GLB), export_format="GLB", use_selection=True, export_apply=False, export_yup=True,
                              export_materials="EXPORT", export_image_format="AUTO", export_tangents=True, export_animations=False,
                              export_vertex_color="ACTIVE", export_all_vertex_colors=False)


def verify(pivots, parent_of, tris):
    """Re-import the finished file and check what Godot will actually see."""
    total = sum(tris.values())
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(GLB))
    bpy.context.view_layer.update()
    obs = bpy.data.objects
    missing = [n for n in pivots if n not in obs]
    if missing:
        raise RuntimeError(f"joints missing from GLB: {missing}")
    for n, want in pivots.items():
        got = obs[n].matrix_world.translation
        if (got - want).length > 1e-4:
            raise RuntimeError(f"{n} pivot moved: {tuple(got)} != {tuple(want)}")
        if n in parent_of and obs[n].parent.name != parent_of[n]:
            raise RuntimeError(f"{n} parent is {obs[n].parent.name}, expected {parent_of[n]}")
    co = [ob.matrix_world @ v.co for ob in obs if ob.type == "MESH" for v in ob.data.vertices]
    lo = [min(c[i] for c in co) for i in range(3)]
    hi = [max(c[i] for c in co) for i in range(3)]
    got_tris = sum(len(p.vertices) - 2 for ob in obs if ob.type == "MESH" for p in ob.data.polygons)
    print("\n=== V10 HERO FIREFIGHTER ===")
    print(f"  {'node':14s}{'parent':12s}{'godot joint (x, y, z)':30s}{'tris':>6s}")
    for n, p in pivots.items():
        print(f"  {n:14s}{parent_of.get(n, '-'):12s}({p.x:+.3f}, {p.z:+.3f}, {-p.y:+.3f})".ljust(58) + f"{tris.get(n, 0) or '':>6}")
    print(f"  Godot bounds: X {lo[0]:+.3f}..{hi[0]:+.3f}  Y {lo[2]:.4f}..{hi[2]:.3f}  Z {-hi[1]:+.3f}..{-lo[1]:+.3f}")
    print(f"  Skull crown Y {HC.z + 0.120:.3f} | triangles {got_tris:,} | {GLB.stat().st_size:,} bytes | {GLB}")
    if abs(lo[2]) > 1e-4:
        raise RuntimeError(f"min Y is {lo[2]:.5f}, expected 0.000")
    if got_tris != total or not TRI_BUDGET[0] <= got_tris <= TRI_BUDGET[1]:
        raise RuntimeError(f"triangles {got_tris} (built {total}) outside {TRI_BUDGET}")


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    mats = build_materials(make_textures())
    info = assemble(mats)
    export()
    verify(info[1], info[2], info[0])


if __name__ == "__main__":
    main()
