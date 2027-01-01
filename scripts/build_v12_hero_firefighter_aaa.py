#!/usr/bin/env python3
"""
V12-A1 HERO FIREFIGHTER + PF&R STATION UNIFORM KIT (Blender 5.3)
----------------------------------------------------------------
Run:
  /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 \
      --python scripts/build_v12_hero_firefighter_aaa.py [-- OUTPUT_DIR]

Outputs: godot_sim/assets_v4/hero_firefighter_pfr.glb      (full turnouts, SCBA, Cairns helmet)
         godot_sim/assets_v4/pfr_station_uniform_kit.glb   (Uni_* pieces, one per joint)

Node tree (unchanged from V10; every ORIGIN IS ITS JOINT with zero rest rotation, except the two tool sockets):
  Root > Pelvis > HipL/R > ThighL/R > KneeL/R > ShinL/R > AnkleL/R > BootL/R
                > Spine > Chest > SCBA_Pack > PASS_LED
                                > Neck > Head > Helmet
                                > ShoulderL/R > UpperArmL/R > ElbowL/R > ForearmL/R > HandL/R > ToolSocketL/R

Draw calls: each node is ONE surface cut from a shared trim sheet, except where a controller needs them apart:
  Helmet = FF_Helmet_Leather (rank colour) + FF_Helmet_Shield (C4 override) + FF_Scott_Gear (brass, liner, lenses)
  Head   = FF_Skin + FF_Aramid_Black (chin strap, dropped by TurnoutDonningController when the helmet is off)
  Spine, Neck and PASS_LED are joints without a mesh: the coat and throat belong to Chest, the LEDs to SCBA_Pack's
  emission map.
SCBA_Pack carries one shape key, "mask_on_face": 1 tucks the stowed facepiece, regulator and hose away while the
wearer is on air.

Conventions: real metres, lugs at z = 0, FACES Blender +Y (= Godot -Z). L is -X, R is +X.
ToolSocket +Y (Godot) runs along the grip channel and out of the THUMB side of the fist.

Both GLBs are re-read after export; the script raises on a missing joint, a moved pivot, min Y != 0, a blown
surface / triangle budget, or an embedded image that came out black.
"""

import json
import math
import struct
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
ASSETS = Path(sys.argv[sys.argv.index("--") + 1]) if "--" in sys.argv else ROOT / "godot_sim" / "assets_v4"
HERO_GLB = ASSETS / "hero_firefighter_pfr.glb"
UNIFORM_GLB = ASSETS / "pfr_station_uniform_kit.glb"
TMP = Path(tempfile.mkdtemp(prefix="v12_ff_tex_"))
FONTS = Path("/System/Library/Fonts/Supplemental")
PI, TAU = math.pi, math.tau
FRONT, BACK = PI * 0.5, PI * 1.5
HERO_TRIS, HERO_SURFACES = (18000, 32000), 20
UNIFORM_TRIS, UNIFORM_SURFACES = (6000, 18000), 15

# Joint positions in Blender space, right-hand side (+X). Left is mirrored. Shared with V10 / V11 wearables.
HIP, KNEE, ANKLE = (0.100, 0.0, 0.900), (0.104, 0.004, 0.495), (0.108, -0.004, 0.110)
SHOULDER, ELBOW, WRIST = (0.212, -0.006, 1.412), (0.232, -0.006, 1.140), (0.234, 0.002, 0.872)
SOCKET = (0.210, 0.004, 0.786)
PELVIS, SPINE, CHEST = (0, 0, 0.940), (0, 0, 1.060), (0, 0, 1.230)
NECK, HEAD, HELMET, PACK = (0, -0.012, 1.490), (0, -0.004, 1.572), (0, -0.002, 1.742), (0, -0.150, 1.260)
LED = (0.100, -0.254, 1.088)


# =============================================================================
# 1. TEXTURE KIT (display-space numpy arrays, row 0 = top)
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


def image(name, arr, data=False):
    """Pack an (H, W, 3) array. Blender 5.3 packs stale black pixels if pack() follows foreach_set() directly, so the
    pixels make a round trip through a PNG on disk and the RELOADED image is the one that gets packed."""
    h, w, c = arr.shape
    full = np.ones((h, w, 4), np.float32)
    full[..., :c] = np.clip(arr, 0, 1)
    png = str(TMP / f"{name}.png")
    img = bpy.data.images.new(name + "_tmp", width=w, height=h, alpha=False)
    if data:
        img.colorspace_settings.name = "Non-Color"
    img.pixels.foreach_set(np.flipud(full).ravel())
    img.update()
    img.filepath_raw = png
    img.file_format = "PNG"
    img.save()
    bpy.data.images.remove(img)
    img = bpy.data.images.load(png)
    img.name = name
    img.colorspace_settings.name = "Non-Color" if data else "sRGB"
    img.pack()
    return img


SHEET_M = 0.42                     # metres of cloth across the full width of a trim sheet


class Sheet:
    """A trim sheet: full-width bands tile along u, graphics and swatches sit in rectangles.
    regions: logical material -> (mode, x0, y0, x1, y1) in pixels from the top left."""

    def __init__(self, w, h):
        self.w, self.h = w, h
        self.col = np.zeros((h, w, 3)) + 0.2
        self.hgt = np.zeros((h, w))
        self.rough, self.metal = np.full((h, w), 0.6), np.zeros((h, w))
        self.emit = np.zeros((h, w, 3))
        self.regions = {}

    def put(self, name, mode, x, y, col, rough=0.5, metal=0.0, hgt=None, w=None, h=None):
        if w is None:
            h, w = col.shape[:2]
        s = np.s_[y:y + h, x:x + w]
        self.col[s], self.rough[s], self.metal[s] = col, rough, metal
        if hgt is not None:
            self.hgt[s] = hgt
        self.regions[name] = (mode, x, y, x + w, y + h)
        return s

    def swatch(self, name, x, y, colour, rough, metal=0.0, size=64):
        self.put(name, "fit", x, y, np.zeros((size, size, 3)) + colour, rough, metal)

    def images(self, prefix, strength):
        out = {"albedo": image(prefix + "_albedo", self.col), "normal": image(prefix + "_normal", normal_from_height(self.hgt, strength), True),
               "orm": image(prefix + "_orm", orm(self.rough, self.metal), True)}
        if self.emit.any():
            out["emission"] = image(prefix + "_emission", self.emit)
        return out


def rows(a, h):
    """Repeat a tiling square down to h rows."""
    return np.concatenate([a] * (h // a.shape[0] + 1))[:h]


def warp(n, seed, base, amount):
    """Domain-warped ridges: the long, branching crease lines of heavy laminated cloth."""
    a, b = fbm(n, seed, base, 3, 0.5), fbm(n, seed + 1, base, 3, 0.5)
    y, x = np.mgrid[0:n, 0:n]
    src = ridged(n, seed + 2, base)
    return src[(y + (a - 0.5) * amount).astype(int) % n, (x + (b - 0.5) * amount * 0.6).astype(int) % n]


def throat_skin():
    return mix(rgb(196, 144, 116), rgb(186, 133, 106), fbm(1024, 61, 4, 3, 0.5))


def trim_tape(w, h, period):
    """NFPA triple trim: lime / retroreflective silver / lime, stitched both edges."""
    y = (np.arange(h) + 0.5) / h
    gx, gy = np.meshgrid(np.arange(w), np.arange(h))
    col, rough, metal = np.zeros((h, w, 3)) + rgb(206, 255, 20), np.full((h, w), 0.58), np.zeros((h, w))
    sil = np.repeat((np.abs(y - 0.5) < 0.19)[:, None], w, 1)
    col[sil], rough[sil], metal[sil] = rgb(216, 221, 226), 0.27, 0.55
    col[sil & ((np.sin(gx * TAU / 8) * np.sin(gy * TAU / 8)) > 0.5)] *= 0.84
    col[np.repeat((np.abs(np.abs(y - 0.5) - 0.20) < 0.012)[:, None], w, 1)] *= 0.50
    hgt = np.repeat(np.where(np.abs(y - 0.5) < 0.19, 1.6, 0.0)[:, None], w, 1)
    for v in (0.085, 0.915):
        stitch = (np.abs(y - v) < 0.020)[:, None] & ((np.arange(w) % (period // 8)) < period // 13)[None, :]
        col[stitch] *= 0.42
        hgt[stitch] = -1.5
    return col, rough, metal, hgt


def turnout_sheet():
    """Everything sewn or moulded on the turnouts: PBI Gold shell, tape, aramid, glove leather, rubber, hardware."""
    n, s = 1024, Sheet(1024, 2048)
    # --- PBI Gold shell: 2 mm ripstop yarns under crumple, crease lines and soot
    h, rip, big = weave_height(n, 208, 3)
    crease, fine = warp(n, 11, 4, 190) ** 3, ridged(n, 17, 11) ** 2
    hgt = h * 0.95 + rip * 0.30 + big * 34 + crease * 15 + fine * 4
    grime = fbm(n, 21, 3, 6, 0.6)
    gold = mix(rgb(196, 156, 97), rgb(165, 126, 74), np.clip(grime * 1.3 - 0.25, 0, 1))
    gold = gold * (0.78 + 0.22 * h)[..., None] * (1.0 - 0.018 * rip)[..., None]
    gold = mix(gold, rgb(217, 185, 130), np.clip(crease * 1.2 - 0.25, 0, 1) * 0.42)                  # wear along the crests
    gold = mix(gold, rgb(72, 56, 39), np.clip(fbm(n, 31, 5, 5, 0.6) * 1.5 - 0.72, 0, 1) ** 1.5 * 0.55)   # soot
    gold *= (0.96 + 0.08 * rng(5).random((n, n)))[..., None]
    H = 1216
    s.put("cloth", "band", 0, 0, rows(gold, H), rows(np.clip(0.80 + 0.12 * grime - 0.10 * crease, 0, 1), H), 0.0, rows(hgt, H))
    col, rough, metal, th = trim_tape(n, 128, 128)
    s.put("trim", "tape", 0, 1216, col * (0.90 + 0.10 * fbm(n, 2, 4, 5)[:128])[..., None], rough, metal, th)
    # --- Black aramid: plain weave, quilted every 1/8 sheet so it tiles at that step
    h, rip, big = weave_height(n, 256, 8)
    gx, gy = np.meshgrid(np.arange(n), np.arange(256))
    quilt = np.minimum(np.abs(np.sin(gx * PI / 64)), np.abs(np.sin(gy * PI / 64))) ** 0.35
    s.put("black", "band", 0, 1344, (mix(rgb(43, 43, 45), rgb(27, 27, 29), fbm(n, 8, 8, 4)) * (0.72 + 0.34 * h)[..., None])[:256],
          0.74, 0.0, h[:256] * 1.0 + quilt * 5.0)
    # --- Structural glove leather
    g, grain = fbm(n, 43, 6, 6, 0.6), ridged(n, 41, 48) ** 2
    tan = mix(rgb(201, 150, 84), rgb(147, 98, 50), np.clip(g * 1.5 - 0.3, 0, 1))
    tan = mix(tan, rgb(56, 41, 28), np.clip(fbm(n, 44, 7, 5) * 2.2 - 1.35, 0, 1) * 0.65)
    s.put("glove", "band", 0, 1600, tan[:192], (0.70 - 0.14 * grain)[:192], 0.0, (grain * 2.2 + warp(n, 51, 12, 60) ** 2 * 6)[:192])
    # --- Vulcanised rubber
    s.put("rubber", "band", 0, 1792, mix(rgb(40, 40, 42), rgb(26, 26, 27), g)[:128] , (0.40 + 0.25 * g)[:128], 0.0, (grain * 0.9)[:128])
    # --- Graphics and swatches
    lab = paint_letters()
    s.put("letters", "unit", 0, 1920, lab, 0.42, 0.0, lab.mean(-1) * 2)
    for i, (k, c, r, m) in enumerate((("yellow", rgb(246, 190, 20), 0.44, 0), ("steel", rgb(206, 208, 212), 0.27, 0.95), ("brass", rgb(226, 178, 88), 0.26, 0.95),
                                      ("plastic", rgb(36, 36, 39), 0.44, 0), ("nomex", rgb(218, 212, 196), 0.90, 0), ("lens", rgb(120, 140, 150), 0.05, 0.55),
                                      ("liner", rgb(30, 29, 28), 0.92, 0), ("orange", rgb(236, 92, 20), 0.42, 0))):
        s.swatch(k, 352 + 64 * i, 1920, c, r, m)
    s.put("skin", "fit", 896, 1920, throat_skin()[:128, :128], 0.56)                 # same tone as the face map
    s.put("grille", "unit", 352, 1984, np.repeat(np.where(np.arange(64) % 10 < 4, 0.03, 0.20)[:, None, None], 64, 1) * np.ones(3), 0.4, 0.3)
    weft = (np.arange(64) % 6 < 3) * 2.0
    s.hgt[1920:1984, 352 + 64 * 4:352 + 64 * 5] = weft[None, :]                      # ribbed hood knit
    return s


def gear_sheet():
    """SCBA and helmet hardware. Carries the emission map for the PASS and console LEDs."""
    n, s = 1024, Sheet(1024, 1024)
    col, rough, metal, hg = paint_bottle(n, 512)
    s.put("bottle", "unit", 0, 0, col, rough, metal, hg)
    gx, gy = np.meshgrid(np.arange(n), np.arange(128))
    web = np.abs(np.sin(gx * PI / 8 + (gy // 6 % 2) * PI / 2))
    edge = np.minimum(gy[:96], 95 - gy[:96]) < 10
    s.put("black", "tape", 0, 512, (rgb(42, 42, 45) * (0.62 + 0.45 * web)[..., None])[:96] * np.where(edge, 0.75, 1.0)[..., None], 0.72, 0.0, (web * 2.5)[:96])
    st = rng(77).random((n, n))
    stip = (st + np.roll(st, 1, 0) + np.roll(st, 1, 1) + np.roll(st, (1, 1), (0, 1))) / 4
    g = fbm(n, 78, 8, 5)
    s.put("plastic", "band", 0, 608, mix(rgb(44, 45, 49), rgb(30, 30, 33), g)[:128], (0.40 + 0.20 * g)[:128], 0.0, stip[:128] * 2.2)
    s.put("rubber", "band", 0, 736, mix(rgb(38, 38, 40), rgb(25, 25, 27), g)[:64], 0.55, 0.0, (np.sin(gy[:64] * TAU / 8) * 1.4))
    s.put("gauge", "unit", 0, 800, paint_gauge(), 0.16)
    lab = np.zeros((64, 320, 3)) + rgb(24, 24, 27)
    lab[:, :86] = rgb(196, 18, 24)
    lab[text_mask((64, 320), "3M", 43, 32, "Arial Black.ttf", width=62, height=36)] = 1.0
    lab[text_mask((64, 320), "SCOTT X3", 202, 32, "Arial Black.ttf", width=204, height=34)] = rgb(236, 238, 240)
    s.put("label", "unit", 128, 800, lab, 0.34)
    pas = np.zeros((64, 128, 3)) + rgb(246, 190, 20)
    pas[text_mask((64, 128), "PASS", 64, 32, "Arial Black.ttf", width=104, height=38)] = 0.04
    s.put("pass", "unit", 128, 864, pas, 0.40)
    col, rough, metal, hg = trim_tape(256, 128, 128)
    s.put("trim", "unit", 448, 800, col, rough, metal, hg)
    # Facepiece lens: opaque to the renderer (no sorting or extra draw call), painted as tinted polycarbonate with a sky sweep
    v, u = np.mgrid[0:128, 0:128] / 127.0
    lens = mix(rgb(30, 40, 46), rgb(150, 178, 192), np.clip(1.15 - 1.5 * v, 0, 1) ** 1.5)
    lens = mix(lens, rgb(226, 240, 246), np.exp(-((u - 0.30 - 0.22 * v) / 0.055) ** 2) * 0.62)
    lens = mix(lens, rgb(200, 220, 230), np.exp(-((u - 0.45 - 0.22 * v) / 0.022) ** 2) * 0.45)
    s.put("lens", "unit", 704, 800, lens, 0.045, 0.35)
    for i, (k, c, r, m) in enumerate((("steel", rgb(206, 208, 212), 0.26, 0.95), ("brass", rgb(228, 180, 88), 0.24, 0.95), ("yellow", rgb(246, 190, 20), 0.42, 0),
                                      ("red", rgb(206, 20, 26), 0.34, 0), ("lime", rgb(206, 255, 30), 0.26, 0.1), ("led", rgb(70, 255, 110), 0.25, 0),
                                      ("liner", rgb(30, 30, 31), 0.90, 0), ("carbon", rgb(38, 39, 43), 0.28, 0))):
        s.swatch(k, 64 * i, 944, c, r, m)
    _, x0, y0, x1, y1 = s.regions["led"]
    s.emit[y0:y1, x0:x1] = rgb(60, 255, 92)
    return s


def face_sheet():
    """Head map (see head_uv) with the eye packed below the jaw line."""
    n = 1024
    s = Sheet(n, n)
    s.col = paint_face(n)
    f1, pores = fbm(n, 64, 20, 4), ridged(n, 65, 90) ** 2
    lum = s.col.mean(-1)
    s.hgt = pores * 1.1 + f1 * 2.0 + lum * 2.5
    s.rough = np.clip(0.50 + 0.12 * f1 + (lum < 0.30) * 0.22, 0, 1)
    s.regions["skin"] = ("free", 0, 0, n, n)
    s.put("eye", "unit", 8, 880, paint_eye(), 0.07, 0.0, 0.0)
    return s


def helmet_textures():
    """Hand-tooled Cairns leather. Engine 9 yellow by default; PFRCrewmatesController swaps in Yellow / Red / White."""
    m = 512
    grain = ridged(m, 41, 26) ** 2 * 3 + fbm(m, 42, 6, 4) * 8
    g = fbm(m, 43, 4, 6, 0.6)
    scuff = np.clip(ridged(m, 47, 10) ** 10 * 1.3 - 0.45, 0, 1)
    col = mix(rgb(244, 192, 26), rgb(214, 152, 14), g)
    col = mix(col, rgb(70, 54, 34), np.clip(fbm(m, 49, 5, 5) * 2.1 - 1.35, 0, 1) * 0.45)
    col = mix(col, rgb(120, 84, 30), scuff * 0.30)
    return {"albedo": image("helmet_leather_albedo", col), "normal": image("helmet_leather_normal", normal_from_height(grain, 0.8), True),
            "orm": image("helmet_leather_orm", orm(np.clip(0.28 + 0.20 * g + 0.25 * scuff, 0, 1), np.zeros((m, m))), True)}


def uniform_sheet():
    """Station uniform: pressed navy twill shirt and trousers, polished leather, skin, badge, patch and nameplate."""
    n, s = 1024, Sheet(1024, 2048)
    y, x = np.mgrid[0:n, 0:n]
    twill = 0.5 + 0.5 * np.sin((x + y) * TAU / 8)
    soft, crease = fbm(n, 101, 3, 4, 0.5), warp(n, 105, 4, 160) ** 3
    fleck = rng(9).random((n, n))
    for name, y0, a, b, r, k in (("cloth", 0, (37, 50, 86), (27, 37, 66), 0.74, 9.0), ("pants", 800, (29, 37, 62), (21, 27, 47), 0.79, 11.0)):
        col = mix(rgb(*a), rgb(*b), soft) * (0.82 + 0.20 * twill + 0.06 * fleck)[..., None]
        col = mix(col, rgb(70, 84, 120), crease * 0.16)
        s.put(name, "band", 0, y0, col[:800], r - 0.06 * twill[:800], 0.0, (twill * 1.5 + soft * 22 + crease * k)[:800])
    g, grain = fbm(n, 111, 6, 5), ridged(n, 112, 60) ** 2
    s.put("leather", "band", 0, 1600, mix(rgb(30, 29, 30), rgb(16, 16, 17), g)[:128], (0.15 + 0.14 * g)[:128], 0.0, (grain * 0.7)[:128])
    s.put("skin", "band", 0, 1728, throat_skin()[:64], 0.56, 0.0, 0.0)
    patch = paint_patch(256)
    s.put("patch", "unit", 0, 1792, patch, 0.70, 0.0, patch.mean(-1) * 3)
    c, h = paint_badge(256)
    s.put("badge", "unit", 256, 1792, c, 0.20, 0.92, h)
    plate = np.zeros((64, 256, 3)) + rgb(226, 182, 82)
    ink = text_mask((64, 256), "STATION 9", 128, 32, "Arial Bold.ttf", width=200, height=30)
    plate[ink] = rgb(24, 20, 16)
    s.put("plate", "unit", 512, 1792, plate, 0.22, np.where(ink, 0.0, 0.95), np.where(ink, 0.0, 2.0))
    dial = np.zeros((64, 64, 3)) + rgb(14, 16, 18)
    dial[text_mask((64, 64), "09:09", 32, 32, "Arial Bold.ttf", width=46)] = rgb(150, 235, 190)
    s.put("dial", "unit", 512, 1856, dial, 0.10)
    for i, (k, c, r, m) in enumerate((("steel", rgb(222, 225, 230), 0.18, 0.95), ("brass", rgb(230, 184, 84), 0.20, 0.95), ("plastic", rgb(24, 25, 30), 0.34, 0),
                                      ("sole", rgb(34, 34, 36), 0.78, 0), ("lace", rgb(20, 20, 22), 0.85, 0), ("tee", rgb(18, 23, 42), 0.86, 0))):
        s.swatch(k, 576 + 64 * i, 1856, c, r, m)
    return s


def maltese(n, cx, cy, r):
    """Signed-ish Maltese cross field: > 0 inside. Four flared arms with notched ends."""
    y, x = np.mgrid[0:n, 0:n]
    dx, dy = (x + 0.5) / n - cx, cy - (y + 0.5) / n
    a = np.abs(((np.arctan2(dy, dx) + PI / 4) % (PI / 2)) - PI / 4)
    d = np.hypot(dx, dy) / r
    arm = np.cos(a) * d                                       # distance along the arm
    half = 0.13 + 0.44 * np.maximum(arm, 0) ** 1.4
    return np.minimum(np.minimum(half - np.sin(a) * d, 1.0 - arm - 0.13 * np.exp(-(np.sin(a) * d / 0.10) ** 2)) * 1.0, 1.0), d


def paint_patch(n):
    """PF&R shoulder patch: navy field, gold merrowed edge, red cross."""
    col = np.zeros((n, n, 3)) + rgb(18, 26, 54)
    y, x = np.mgrid[0:n, 0:n] / n
    e = np.minimum(np.minimum(x, 1 - x), np.minimum(y, 1 - y))
    f, d = maltese(n, 0.5, 0.53, 0.30)
    col[f > 0] = rgb(244, 196, 50)
    col[f > 0.055] = rgb(178, 18, 22)
    col[d < 0.40] = rgb(244, 196, 50)
    col[d < 0.33] = rgb(18, 26, 54)
    col[text_mask((n, n), "9", n * 0.5, n * 0.53, "Arial Black.ttf", height=n * 0.13)] = 1.0
    col[text_mask((n, n), "PORTLAND", n * 0.5, n * 0.135, "Arial Black.ttf", width=n * 0.78, height=n * 0.11)] = rgb(250, 212, 70)
    col[text_mask((n, n), "FIRE & RESCUE", n * 0.5, n * 0.895, "Arial Bold.ttf", width=n * 0.78, height=n * 0.09)] = rgb(250, 250, 250)
    col[(e < 0.045)] = rgb(236, 184, 44)
    return col * (0.88 + 0.12 * np.sin((x - y) * n * TAU / 5))[..., None]


def paint_badge(n):
    """Die-struck silver PF&R Maltese badge with a gilt centre seal."""
    f, d = maltese(n, 0.5, 0.5, 0.49)
    a = np.arctan2(*np.mgrid[-1:1:n * 1j, -1:1:n * 1j])
    col = np.zeros((n, n, 3)) + rgb(196, 200, 208) * (0.90 + 0.10 * np.sin(a * 40))[..., None]
    h = np.clip(f * 30, 0, 4) + 1.2 * np.sin(a * 40)
    col[f < 0.05] = rgb(232, 235, 240)
    col[d < 0.44] = rgb(232, 186, 84)
    h[d < 0.44] = 9
    col[d < 0.34] = rgb(206, 156, 60)
    h[d < 0.34] = 6
    m = text_mask((n, n), "9", n * 0.5, n * 0.5, "Arial Black.ttf", height=n * 0.20)
    col[m], h[m] = rgb(20, 26, 48), 9
    for t, cy in (("PORTLAND", 0.17), ("FIRE", 0.83)):
        m = text_mask((n, n), t, n * 0.5, n * cy, "Arial Black.ttf", width=n * 0.34, height=n * 0.075)
        col[m], h[m] = rgb(28, 32, 48), 2
    return col, h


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


SHIELD_W, SHIELD_H = 0.112, 0.142


def shield_half_width(v):
    """Half width (m) of the front piece at height fraction v."""
    return np.interp(v, [0, 0.10, 0.35, 0.62, 0.80, 0.90, 0.96, 1.0], np.array([0.040, 0.0475, 0.0540, 0.0530, 0.0455, 0.0400, 0.0340, 0.0240]))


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
    words = text_mask((n, n), "PORTLAND", n * 0.5, n * (1 - 0.81), "Arial Bold.ttf", width=n * 0.62, height=n * 0.090)
    words |= text_mask((n, n), "FIRE", n * 0.5, n * (1 - 0.155), "Arial Black.ttf", width=n * 0.44, height=n * 0.095)
    for m in (border, stitch, rib_edge, nine, words):
        col[m] = gold * (0.88 + 0.12 * leather[m])[:, None]
        metal[m], rough[m] = 0.55, 0.34
    hgt = leather * 3 + np.where(border | rib_edge | nine | words, 5.0, 0.0) + stitch * 2.0
    return {"albedo": image("helmet_shield_9_albedo", col), "normal": image("helmet_shield_normal", normal_from_height(hgt, 0.35), True),
            "orm": image("helmet_shield_orm", orm(rough, metal), True)}


def paint_bottle(W, H):
    """SCBA cylinder wrap: carbon ends, yellow 4500 PSI belly. u = around (0.5 faces away from the wearer), v = along."""
    y, x = np.mgrid[0:H, 0:W]
    v = 1 - (y + 0.5) / H
    tow = ((x // 8 + y // 8) % 4) < 2
    weave = np.abs(np.sin(x * PI / 8))
    carbon = np.where(tow[..., None], rgb(56, 58, 63), rgb(25, 26, 29)) * (0.85 + 0.25 * weave)[..., None]
    dirt = np.tile(fbm(512, 81, 4, 6, 0.6), (1, W // 512))[:H]
    yel = mix(rgb(252, 200, 18), rgb(216, 158, 12), dirt)
    yellow = (v > 0.27) & (v < 0.80)
    col = np.where(yellow[..., None], yel, carbon)
    rough = np.where(yellow, 0.30 + 0.2 * dirt, 0.20)
    refl = (np.abs(v - 0.305) < 0.018) | (np.abs(v - 0.765) < 0.018)
    col[refl] = rgb(222, 226, 228)
    col[(np.abs(v - 0.335) < 0.006) | (np.abs(v - 0.735) < 0.006)] = rgb(20, 20, 22)
    hgt = np.where(yellow, 2.0, weave * 0.8 + tow * 0.8)
    for s, cy, w, h, f in (("PF&R 9", 0.635, 0.30, 0.125, "Arial Black.ttf"), ("3M SCOTT", 0.515, 0.24, 0.060, "Arial Bold Italic.ttf"),
                           ("4500 PSI", 0.420, 0.25, 0.070, "Arial Black.ttf")):
        ink = text_mask((H, W), s, W * 0.5, H * (1 - cy), f, width=W * w, height=H * h)
        col[ink], hgt[ink] = rgb(16, 16, 17), 2.6
    col = mix(col, rgb(40, 34, 28), np.clip(np.tile(fbm(512, 83, 7, 5), (1, W // 512))[:H] * 2.3 - 1.55, 0, 1) * 0.55)
    return col, rough, np.where(refl, 0.5, 0.0), hgt


def paint_letters():
    """Coat-tail name patch: PORTLAND FIRE / STATION 9, lime reflective letters on black."""
    H, W = 128, 352
    col = np.zeros((H, W, 3)) + rgb(22, 22, 23)
    m = text_mask((H, W), "PORTLAND FIRE", W * 0.5, H * 0.33, "Arial Black.ttf", width=W * 0.90, height=H * 0.34)
    m |= text_mask((H, W), "STATION 9", W * 0.5, H * 0.73, "Arial Black.ttf", width=W * 0.62, height=H * 0.30)
    col[m] = rgb(214, 255, 40)
    return col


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
    return col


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
    return col


# =============================================================================
# 2. MATERIALS
# =============================================================================

def material(name, tex, nstr=1.0, emit=0.0):
    """Principled material from a dict of albedo / normal / orm / emission images."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out, b = nt.nodes.new("ShaderNodeOutputMaterial"), nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(b.outputs["BSDF"], out.inputs["Surface"])

    def sample(img):
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = img
        return t.outputs["Color"]
    nt.links.new(sample(tex["albedo"]), b.inputs["Base Color"])
    s = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(sample(tex["orm"]), s.inputs["Color"])
    nt.links.new(s.outputs["Green"], b.inputs["Roughness"])
    nt.links.new(s.outputs["Blue"], b.inputs["Metallic"])
    if "normal" in tex:
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nm.inputs["Strength"].default_value = nstr
        nt.links.new(sample(tex["normal"]), nm.inputs["Color"])
        nt.links.new(nm.outputs["Normal"], b.inputs["Normal"])
    if "emission" in tex:
        nt.links.new(sample(tex["emission"]), b.inputs["Emission Color"])
        b.inputs["Emission Strength"].default_value = emit
    m.use_backface_culling = True
    return m


# Which sheet and glTF material serves a part's logical materials. Filled by the two build functions.
SHEETS = {}            # sheet name -> Sheet
SURFACE = {}           # (part sheet, logical material) -> (surface material name, sheet name)


def resolve(sheet, mat):
    return SURFACE.get((sheet, mat)) or SURFACE[(sheet, "*")]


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


def drape(bends=(), amp=0.004, seed=0, stack=None, press=None):
    """Heavy-cloth displacement: soft volume, long slanted tension folds, chevron compression folds at each
    (z, amp, inner_theta) bend, optional stacking above a cuff and an optional pressed crease front and back."""
    def f(th, z):
        p = (math.cos(th) * 0.08, math.sin(th) * 0.08, z * 0.55)
        d = amp * (1.5 * nz(p, 13, seed) + 0.7 * nz(p, 29, seed + 3))
        ph = z * TAU / 0.130 + 1.7 * math.sin(th + seed) + 2.4 * nz(p, 8, seed + 7)
        d += amp * 0.9 * ((1 - abs(math.sin(ph * 0.5))) ** 2 - 0.3)
        for zb, a, inner in bends:
            w = math.exp(-((z - zb) / 0.050) ** 2)
            c = math.cos(th - inner)
            ph = (z - zb) * TAU / 0.046 + 1.5 * c * (1 if z > zb else -1) + 1.2 * nz(p, 11, seed + 9)
            d += a * w * (0.22 + 0.78 * max(0.0, c)) * ((1 - abs(math.sin(ph * 0.5))) ** 1.4 * 1.7 - 0.6)
        if stack:
            za, zb, a = stack
            w = smoothstep(za - 0.02, za + 0.02, z) * (1 - smoothstep(zb - 0.04, zb + 0.02, z))
            d += a * w * ((1 - abs(math.sin(z * PI / 0.062 + 0.55 * math.sin(th + seed) + 0.35 * math.sin(2 * th)))) * 1.6 - 0.6)
        if press:
            d += press * (math.exp(-((math.cos(th)) / 0.09) ** 2))
        return d
    return f


class Part:
    """One node's mesh, authored in character space and shifted to its joint on finish."""
    TILE = {"helmet": 0.22}                 # every sheet band is authored at SHEET_M

    def __init__(self, name, pivot, parent, group, sheet="turnout"):
        self.name, self.pivot, self.parent, self.group, self.sheet = name, Vector(pivot), parent, group, sheet
        self.bm = bmesh.new()
        self.uv = self.bm.loops.layers.uv.new("UVMap")
        self.stow = self.bm.verts.layers.int.new("stow")        # 1 = belongs to the stowed facepiece shape key
        self.mats = []

    def _mat(self, m):
        if m not in self.mats:
            self.mats.append(m)
        return self.mats.index(m)

    def _remap(self, faces, mat, planar=False):
        """Move freshly authored UVs (tiles, or 0..1 for graphics) into this material's region of the sheet."""
        _, sheet = resolve(self.sheet, mat)
        if sheet is None:
            return
        sh = SHEETS[sheet]
        mode, x0, y0, x1, y1 = sh.regions[mat]
        if mode == "free":
            return
        loops = [lp[self.uv] for f in faces for lp in f.loops]
        us, vs = [q.uv[0] for q in loops], [q.uv[1] for q in loops]
        u0, v0, du, dv = min(us), min(vs), max(max(us) - min(us), 1e-6), max(max(vs) - min(vs), 1e-6)
        pad = 5 if mode in ("band", "tape") else 8 if mode == "fit" else 1
        x0, y0, x1, y1 = x0 + pad, y0 + pad, x1 - pad, y1 - pad
        if mode == "unit" and (planar or u0 < -0.01 or u0 + du > 1.01):
            mode = "fit"
        shift = zlib.crc32(self.name.encode()) % 89 / 89.0 if mode == "band" else 0.0
        px = sh.w / SHEET_M * self.TILE.get(mat, SHEET_M)
        for q in loops:
            u, v = q.uv
            if mode == "band":                                   # real scale; shrink only if the part is taller than the band
                k = min(px, (y1 - y0) / dv)
                q.uv = (u + shift, 1 - (y1 - shift * (y1 - y0 - k * dv) - (v - v0) * k) / sh.h)
            elif mode == "tape":
                q.uv = (u, 1 - (y1 - (v - v0) / dv * (y1 - y0)) / sh.h)
            else:
                if mode == "fit":
                    u, v = (u - u0) / du, (v - v0) / dv
                q.uv = ((x0 + u * (x1 - x0)) / sh.w, 1 - (y1 - v * (y1 - y0)) / sh.h)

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
        self._remap(faces, mat)
        return faces

    # --- garments -------------------------------------------------------------------------------------------------
    def shell(self, s, mat, z0, z1, rings, n, bot=None, top=None, lip=0.0, seal=False, dense=()):
        """Mesh a Surf between z0 and z1. bot/top: None | "ball" (rounded joint cap) | "hem" (turned-in thickness) |
        "cap" (the Surf itself closes) | "tuck" (carries on inside the next garment piece).
        seal closes the inside of a bottom hem so low cameras never see through the garment. dense: heights that get
        extra rings because a fold cluster lives there."""
        tile = self.TILE.get(mat, SHEET_M)
        ths = [TAU * k / n for k in range(n)]
        data = []          # (points, v)

        def ball(z, sgn):
            c, _ = s.base(0, z)
            ring = [s.P(t, z) for t in ths]
            h = sum((p - c).length for p in ring) / n
            return [([c + (p - c) * math.cos(a) + Vector((0, 0, sgn * h * math.sin(a))) for p in ring], z + sgn * h * a)
                    for a in (math.radians(34), math.radians(66))]

        if bot == "ball":
            data += reversed(ball(z0, -1))
        elif bot == "hem":
            data.append(([s.P(t, z0 + 0.030, -0.016) for t in ths], z0 - 0.02))
            data.append(([s.P(t, z0, -0.008) for t in ths], z0 - 0.006))
        zs = np.linspace(z0, z1, 200)
        cdf = np.cumsum(1 + 1.8 * sum((np.exp(-((zs - d) / 0.045) ** 2) for d in dense), np.zeros(200)))
        for z in np.interp(np.linspace(cdf[0], cdf[-1], rings + 1), cdf, zs):
            z = float(z)
            o = lip * math.exp(-((z - z0) / 0.012) ** 2) if lip else 0.0
            data.append(([s.P(t, z, o) for t in ths], z))
        if top == "ball":
            data += ball(z1, 1)
        elif top == "hem":
            data.append(([s.P(t, z1, -0.008) for t in ths], z1 + 0.006))
            data.append(([s.P(t, z1 - 0.030, -0.016) for t in ths], z1 + 0.02))
        elif top == "tuck":
            data.append(([s.P(t, z1 + 0.003, -0.006) for t in ths], z1 + 0.006))
            data.append(([s.P(t, z1 + 0.045, -0.014) for t in ths], z1 + 0.045))
        zm = 0.5 * (z0 + z1)
        girth = sum((s.P(ths[k], zm) - s.P(ths[k - 1], zm)).length for k in range(n))
        rep = max(1, round(girth / tile))
        uvs = [[(rep * k / n, v / tile) for k in range(n + 1)] for _, v in data]
        axis = lambda c: c - s.base(0, min(max(c.z, z0), z1))[0]
        self.grid([d[0] for d in data], mat, uvs, True, axis, cap0=bot == "ball" or seal, cap1=top in ("ball", "cap"))

    def band(self, s, z, width, n, mat="trim", off=0.0035, th0=0.0, th1=TAU, tilt=0.0):
        """Reflective tape wrapped around a Surf, hugging its folds."""
        closed = th1 - th0 > TAU - 1e-4
        cols = [th0 + (th1 - th0) * k / n for k in range(n if closed else n + 1)]
        prof = ((-0.5, -0.003), (-0.5, off), (0.5, off), (0.5, -0.003))
        zz = lambda t, k: z + tilt * math.sin(t) + k * width
        pts = [[s.P(t, zz(t, k), o) for t in cols] for k, o in prof]
        girth = sum((pts[1][k] - pts[1][k - 1]).length for k in range(1, len(cols)))
        rep = max(1, round(girth / (width * 2)))
        uvs = [[(rep * 0.375 * k / n, v) for k in range(n + 1)] for v in (0.0, 0.02, 0.98, 1.0)]   # tape repeats every 1/8 sheet
        self.grid(pts, mat, uvs, closed, lambda c: c - s.base(0, c.z)[0])

    def patch(self, s, mat, th0, th1, z0, z1, h=0.006, nu=6, nv=6, taper=0.0, bulge=0.0, uv01=False, edge=0.16):
        """Raised conformal panel (pocket, flap, reinforcement). taper narrows the top, bulge puffs the middle."""
        tile = self.TILE.get(mat, SHEET_M)
        us = [0, *np.linspace(edge * 0.6, 1 - edge * 0.6, max(nu, 2)).tolist(), 1]
        vs = [0, *np.linspace(edge * 0.6, 1 - edge * 0.6, max(nv, 2)).tolist(), 1]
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
        e, tile = 2.0 / power, self.TILE.get(mat, SHEET_M)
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
        mi, inv, tile = self._mat(mat), m.inverted().to_3x3(), self.TILE.get(mat, SHEET_M)
        for f in geom:
            f.material_index, f.smooth = mi, True
            f.normal_update()
            n = inv @ f.normal
            ax = max(range(3), key=lambda i: abs(n[i]))
            for lp in f.loops:
                p = inv @ (lp.vert.co - Vector(c))
                q = [p[i] for i in range(3) if i != ax]
                lp[self.uv].uv = (q[0] / tile, q[1] / tile)
        self._remap(geom, mat, True)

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
        pts, uvs, run, tile = [], [], 0.0, self.TILE.get(mat, SHEET_M)
        for i, (p, nrm) in enumerate(path):
            p, nrm = Vector(p), Vector(nrm).normalized()
            t = (P[min(i + 1, len(P) - 1)] - P[max(i - 1, 0)]).normalized()
            s = t.cross(nrm).normalized() * width * 0.5
            o = nrm * thick
            pts.append([p - s, p - s + o, p + s + o, p + s])
            if i:
                run += (P[i] - P[i - 1]).length
            uvs.append([(run / tile, 0.0), (run / tile, 0.06), (run / tile, 0.94), (run / tile, 1.0)])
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
    return 75.0 if mat in ("cloth", "pants", "skin", "glove", "eye", "nomex", "leather") else 42.0


LETTERED = ("letters", "patch", "plate", "badge", "dial", "label", "pass")


def mirrored(src, name, parent, group, pivot):
    """Left-hand copy of a right-hand part. Lettering is flipped back so it still reads."""
    p = Part(name, pivot, parent, group, src.sheet)
    p.bm.free()
    p.bm = src.bm.copy()
    p.uv = p.bm.loops.layers.uv["UVMap"]
    p.stow = p.bm.verts.layers.int["stow"]
    p.mats = list(src.mats)
    for v in p.bm.verts:
        v.co.x = -v.co.x
    bmesh.ops.reverse_faces(p.bm, faces=p.bm.faces)
    for f in p.bm.faces:
        mat = p.mats[f.material_index]
        if mat in LETTERED:
            sh = SHEETS[resolve(p.sheet, mat)[1]]
            _, x0, _, x1, _ = sh.regions[mat]
            for lp in f.loops:
                lp[p.uv].uv.x = (x0 + x1) / sh.w - lp[p.uv].uv.x
    return p


def mx(p):
    return (-p[0], p[1], p[2])


# =============================================================================
# 4. TURNOUTS
# =============================================================================

COAT = Surf([(0, 0.000, 1.020, 0.176, 0.137), (0, 0.000, 1.060, 0.172, 0.133), (0, 0.001, 1.120, 0.177, 0.136), (0, 0.004, 1.200, 0.191, 0.147),
             (0, 0.006, 1.290, 0.205, 0.156), (0, 0.004, 1.360, 0.209, 0.154), (0, -0.002, 1.408, 0.202, 0.142), (0, -0.007, 1.446, 0.180, 0.122),
             (0, -0.011, 1.473, 0.136, 0.102), (0, -0.013, 1.496, 0.108, 0.091), (0, -0.014, 1.516, 0.092, 0.085)],
            2.35, drape([(1.155, 0.0075, FRONT), (1.120, 0.0060, BACK), (1.335, 0.0040, 0.0), (1.335, 0.0040, PI)], 0.0045, 1))
SKIRT = Surf([(0, 0.002, 0.772, 0.215, 0.179), (0, 0.001, 0.850, 0.207, 0.169), (0, 0.0, 0.950, 0.193, 0.153), (0, 0.0, 1.000, 0.180, 0.142),
              (0, 0.0, 1.040, 0.168, 0.131), (0, 0.0, 1.100, 0.158, 0.122)], 2.4, drape([(0.985, 0.0055, BACK), (0.985, 0.0045, FRONT)], 0.0062, 6))
SEAT = Surf([(0, 0.0, 0.800, 0.110, 0.095), (0, -0.004, 0.850, 0.168, 0.128), (0, -0.004, 0.930, 0.174, 0.132), (0, 0.0, 1.000, 0.155, 0.118)], 2.3)
THIGH = Surf([(0.104, 0.004, 0.470, 0.080, 0.084), (0.104, 0.006, 0.540, 0.084, 0.089), (0.103, 0.004, 0.680, 0.092, 0.100), (0.101, -0.002, 0.800, 0.099, 0.109), (0.100, -0.004, 0.900, 0.096, 0.106)],
             2.1, drape([(0.545, 0.0085, BACK), (0.800, 0.0075, FRONT)], 0.0058, 9))
SHIN = Surf([(0.108, -0.006, 0.105, 0.082, 0.092), (0.108, -0.007, 0.180, 0.079, 0.089), (0.107, -0.012, 0.300, 0.082, 0.092), (0.105, -0.004, 0.420, 0.080, 0.086), (0.104, 0.003, 0.510, 0.078, 0.083)],
            2.1, drape([(0.450, 0.0080, BACK)], 0.0046, 12, stack=(0.17, 0.37, 0.0085)))
UPPER = Surf([(0.232, -0.006, 1.120, 0.055, 0.059), (0.231, -0.006, 1.180, 0.058, 0.063), (0.226, -0.005, 1.270, 0.063, 0.070), (0.218, -0.005, 1.335, 0.066, 0.076), (0.210, -0.006, 1.372, 0.062, 0.073), (0.204, -0.006, 1.396, 0.051, 0.062), (0.198, -0.007, 1.413, 0.033, 0.043), (0.195, -0.007, 1.420, 0.012, 0.016)],
             2.05, drape([(1.185, 0.0065, FRONT), (1.350, 0.0035, PI)], 0.0036, 15))
FORE = Surf([(0.234, 0.001, 0.884, 0.052, 0.055), (0.234, 0.0, 0.950, 0.055, 0.058), (0.233, -0.003, 1.050, 0.058, 0.062), (0.232, -0.006, 1.150, 0.055, 0.059)],
            2.05, drape([(1.095, 0.0070, FRONT)], 0.0042, 18, stack=(0.97, 1.06, 0.0050)))
for _surf, _bands in ((SKIRT, ((0.824, 0.038),)), (COAT, ((1.052, 0.024), (1.250, 0.038), (1.350, 0.012))), (UPPER, ((1.285, 0.030),)),
                      (FORE, ((0.944, 0.032), (0.900, 0.010), (1.100, 0.026))), (SHIN, ((0.214, 0.038), (0.124, 0.013), (0.440, 0.036)))):
    _surf.flats += _bands


def socket_ball(p, mat, c, r, n=12):
    """Cloth sphere concentric with a joint: whatever the limb does, there is never a hole at the shoulder or hip."""
    p.lathe(mat, [(r * math.cos(a), r * math.sin(a)) for a in np.radians((-90, -48, -16, 16, 48, 90))], c, (0, 0, 1), n)


def both(c):
    return (c, mx(c))


def build_pelvis(parts):
    p = Part("Pelvis", PELVIS, "Root", "torso")
    p.shell(SEAT, "cloth", 0.805, 0.960, 3, 14, bot="ball")
    for c in both((0.100, -0.002, 0.898)):
        socket_ball(p, "cloth", c, 0.094)
    p.shell(SKIRT, "cloth", 0.772, 1.100, 11, 34, bot="hem", lip=0.003, seal=True, dense=(0.985,))
    p.band(SKIRT, 0.824, 0.076, 34)
    for s in (1, -1):
        a = FRONT - s * 0.90
        p.patch(SKIRT, "cloth", a - 0.33, a + 0.33, 0.866, 0.984, 0.012, 3, 2, bulge=0.004)                # bellows gusset
        p.patch(SKIRT, "cloth", a - 0.28, a + 0.28, 0.873, 0.980, 0.022, 4, 3, bulge=0.006)
        p.patch(SKIRT, "cloth", a - 0.35, a + 0.35, 0.953, 1.008, 0.029, 4, 2, bulge=0.002)                # flap
        p.patch(SKIRT, "black", a - 0.060, a + 0.060, 0.932, 0.978, 0.033, 2, 2)                           # Velcro pull tab
    p.patch(SKIRT, "cloth", FRONT - 0.20, FRONT + 0.15, 0.772, 1.030, 0.012, 2, 7, edge=0.12)              # storm flap
    p.patch(SKIRT, "black", FRONT + 0.155, FRONT + 0.185, 0.800, 1.030, 0.006, 2, 4)                       # Velcro edge showing
    p.patch(SKIRT, "letters", BACK - 0.64, BACK + 0.64, 0.876, 0.984, 0.008, 8, 2, uv01=True, edge=0.05)
    parts.append(p)


def coil(a, b, sag, turns, r, per=6):
    """Centre line of a coiled cord hanging from a to b."""
    out = []
    for i in range(turns * per + 1):
        t = i / (turns * per)
        q = Vector(a).lerp(Vector(b), t) + Vector(sag) * math.sin(PI * t)
        k = min(1.0, min(t, 1 - t) * 10)
        ang = TAU * turns * t
        out.append((q.x + r * k * math.cos(ang), q.y + r * k * math.sin(ang) * 0.9, q.z + 0.3 * r * math.sin(ang)))
    return out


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


def throat(p, neck_mat, hood_mat):
    """Bare throat and the Nomex hood bunched inside the collar. Lives on the torso so Neck stays a bare joint."""
    neck = [(0, -0.018, 1.450, 0.068, 0.068), (0, -0.014, 1.515, 0.060, 0.063), (0, 0.000, 1.605, 0.055, 0.060)]
    if hood_mat is None:                                       # Open collar: closed on top, so a bowed head never shows a hollow neck
        p.tube(neck_mat, neck + [(0, 0.004, 1.626, 0.043, 0.048), (0, 0.006, 1.636, 0.020, 0.023)], 16, 2, ref=(1, 0, 0), cap=True)
        return
    p.tube(neck_mat, neck, 16, 2, ref=(1, 0, 0), cap=False)
    pts, uvs = [], []
    for i in range(23):
        a = TAU * i / 22
        fr = max(0.0, math.sin(a))
        o = Vector((math.cos(a), math.sin(a), 0))
        c = Vector((o.x * 0.064, -0.014 + o.y * (0.069 + 0.006 * fr), 1.553 - 0.026 * fr))
        ring = []
        for k in range(7):
            b = TAU * k / 7
            r = 0.0140 * (1 + 0.15 * math.sin(5 * a + 2 * b) + 0.07 * math.sin(8 * a - b))
            ring.append(c + o * r * math.cos(b) * 0.9 + Vector((0, 0, r * math.sin(b) * 1.5)))
        pts.append(ring)
        uvs.append([(k / 7, i / 22) for k in range(8)])
    p.grid(pts, hood_mat, uvs, True, lambda q: q - (Vector((0, -0.014, 1.553)) + Vector((q.x, q.y + 0.014, 0)).normalized() * 0.066))


def build_chest(parts):
    p = Part("Chest", CHEST, "Spine", "torso")
    s = COAT
    p.shell(s, "cloth", 1.024, 1.250, 11, 36, bot="hem", lip=0.003, dense=(1.13, 1.16))
    p.shell(s, "cloth", 1.250, 1.516, 11, 36, dense=(1.42,))
    bare = BVHTree.FromBMesh(p.bm)
    for c in both((0.182, -0.007, 1.384)):
        socket_ball(p, "cloth", c, 0.060)
    p.band(s, 1.250, 0.076, 36)
    p.patch(s, "cloth", FRONT - 0.21, FRONT + 0.16, 1.024, 1.468, 0.013, 2, 12, edge=0.08)                # storm flap
    p.patch(s, "black", FRONT + 0.165, FRONT + 0.200, 1.080, 1.455, 0.006, 2, 8)                          # Velcro edge
    for z in (1.125, 1.205, 1.300, 1.400, 1.445):                                                         # hook-and-dee closures
        q, nrm = s.P(FRONT - 0.10, z, 0.016), s.N(FRONT - 0.10, z)
        p.box("steel", q, (0.030, 0.006, 0.011), bevel=0)
        p.ring("steel", s.P(FRONT + 0.03, z, 0.018), nrm, 0.0085, 0.0020, 8, 3)
    # Shoulder yoke: second layer of shell over the shoulder caps, double stitched
    for a in (0.0, PI):
        p.patch(s, "cloth", a - 0.62, a + 0.62, 1.395, 1.474, 0.0035, 5, 3, edge=0.10)
    # Stand-up throat collar with a lined inside and the throat tab pulled across
    col, uvs = [], []
    for off, zs in ((0.0, (1.488, 1.515, 1.548, 1.576)), (-0.004, (1.583,)), (-0.011, (1.576, 1.540, 1.500))):
        for z in zs:
            row = []
            for j in range(25):
                th = FRONT + 0.16 + (TAU - 0.32) * j / 24
                fr = max(0.0, math.sin(th))
                lean, roll = (z - 1.488) * 0.15, 0.0022 * math.sin(3 * th + 1) * (z - 1.488) / 0.09
                row.append(Vector((math.cos(th) * (0.090 + off + lean + roll + 0.008 * fr), -0.014 + math.sin(th) * (0.087 + off + lean + roll + 0.012 * fr), z - 0.022 * fr)))
            col.append(row)
            uvs.append([(j / 24 * 1.4, (z + (0.1 if off < -0.01 else 0)) / SHEET_M) for j in range(25)])

    def collar_out(c):
        r = Vector((c.x, c.y + 0.014, 0))
        return r if r.length > 0.0905 + (c.z - 1.488) * 0.10 else -r * 0.2

    p.grid(col, "cloth", uvs, False, collar_out)
    tab = []
    for k in range(7):
        th = FRONT + 0.34 - 0.68 * k / 6
        o = Vector((math.cos(th), math.sin(th), 0))
        tab.append((Vector((o.x * 0.101, -0.014 + o.y * 0.106, 1.522)), o))
    p.strap("cloth", tab, 0.036, 0.005)
    p.strap("black", [(q + o * 0.005, o) for q, o in tab[3:]], 0.024, 0.0015)
    throat(p, "skin", "nomex")
    # SCBA waist belt rides on the coat
    p.band(s, 1.052, 0.044, 36, "black", 0.013)
    b = s.P(FRONT, 1.052, 0.019)
    p.box("steel", b, (0.064, 0.010, 0.046), bevel=0.003)
    p.box("plastic", b + Vector((0, 0.006, 0)), (0.034, 0.010, 0.028), bevel=0.003)
    for a in (0.95, PI - 0.95):
        p.box("plastic", s.P(a, 1.052, 0.017), (0.030, 0.010, 0.050), Matrix.Rotation(a - FRONT, 3, "Z"), 0.003)
    c, nrm = s.P(0.52, 1.012, 0.022), s.N(0.52, 1.052)                                                   # carabiner, right hip
    p.ring("steel", c, nrm, 0.019, 0.0040, 12, 5, 1.75)
    q = s.P(PI - 0.52, 1.040, 0.030)                                                                     # hand light, left hip
    p.lathe("plastic", [(0.0, 0), (0.013, 0.001), (0.013, 0.085), (0.020, 0.100), (0.020, 0.126)], q + Vector((0, 0, -0.090)), (0, 0, 1), 12)
    p.lathe("lens", [(0.0200, 0), (0.0, 0.003)], q + Vector((0, 0, 0.0362)), (0, 0, 1), 12)
    # Left chest: radio pocket, portable, and the coiled lead up to the lapel speaker mic
    a = PI - 0.98
    p.patch(s, "cloth", a - 0.17, a + 0.17, 1.296, 1.405, 0.023, 3, 3, bulge=0.003)
    p.patch(s, "black", a - 0.05, a + 0.05, 1.300, 1.412, 0.027, 2, 3)
    top = s.P(a, 1.414, 0.014)
    rz = Matrix.Rotation(0.55, 3, "Z")
    p.box("plastic", top, (0.050, 0.028, 0.050), rz, 0.004)
    p.box("grille", top + rz @ Vector((0, 0.0142, 0.004)), (0.034, 0.002, 0.026), rz, 0)
    p.lathe("plastic", [(0.0, 0), (0.0065, 0.001), (0.006, 0.060), (0.0045, 0.100), (0.0, 0.103)], top + Vector((-0.014, 0, 0.022)), (-0.10, -0.06, 1), 8)
    p.lathe("orange", [(0.0070, 0), (0.0070, 0.010), (0.0, 0.011)], top + Vector((0.012, 0.004, 0.024)), (0, 0, 1), 10)
    q, n = over_shoulder(bare, -0.104)[7]
    mic = q + n * 0.032
    rot = n.to_track_quat("Y", "Z").to_matrix()
    p.box("plastic", mic, (0.046, 0.026, 0.062), rot, 0.007)
    p.box("grille", mic + rot @ Vector((0, 0.0136, 0.008)), (0.030, 0.0025, 0.030), rot, 0.001)
    p.box("orange", mic + rot @ Vector((0.012, 0.004, 0.033)), (0.010, 0.010, 0.005), rot, 0.001)
    p.box("yellow", mic + rot @ Vector((-0.0235, 0, 0.004)), (0.004, 0.014, 0.024), rot, 0)
    cord = coil(mic + rot @ Vector((0.006, 0, -0.033)), top + Vector((0.018, 0.010, 0.020)), (0.038, 0.030, -0.105), 12, 0.0080, 5)
    p.tube("plastic", [(*q, 0.0023) for q in cord], 3, 1)
    # Right chest: dee ring with an orange escape-rope carabiner
    q = s.P(1.02, 1.405, 0.008)
    p.box("black", q, (0.026, 0.010, 0.036), Matrix.Rotation(-0.55, 3, "Z"), 0.002)
    parts.append(p)
    return bare


def build_facepiece(p, at, rot):
    """3M Scott AV-3000 HT: panoramic lens, moulded skirt, regulator port, twin voicemitters and net straps.
    Authored facing +Y about its own centre, then hung on the harness and tagged for the shape key."""
    for v in p.bm.verts:
        v[p.stow] += 10
    W, H = 0.066, 0.078

    def face(u, v, off=0.0):
        """u, v in -1..1 across the lens."""
        ax, az = u * 1.18, v * 0.92
        taper = 1 - 0.20 * max(0.0, -v) ** 1.5
        return Vector((math.sin(ax) * (W + off) * 1.06 * taper, 0.005 + math.cos(ax) * math.cos(az) * (0.062 + off), math.sin(az) * (H + off) * 1.16))
    us, vs = np.linspace(-1, 1, 9), np.linspace(-0.62, 1, 6)
    p.grid([[face(u, v) for u in us] for v in vs], "lens", [[((u + 1) / 2, (v + 0.62) / 1.62) for u in us] for v in vs], False, (0, 0, 0))
    rim = [(u, 1.0) for u in us] + [(1.0, v) for v in vs[::-1][1:]] + [(u, -0.62) for u in us[::-1][1:]] + [(-1.0, v) for v in vs[1:-1]]
    loop = [face(u, v, 0.001) for u, v in rim]
    p.tube("plastic", [(*q, 0.0042) for q in loop + loop[:2]], 5, 1, cap=False)
    # Rubber skirt rolling back to the face seal, closed behind by the dark interior
    rings = [[face(u, v if v > -0.6 else v - 0.34, -0.002) + Vector((0, -dy, 0)) + Vector((q.x, 0, q.z)).normalized() * g for (u, v), q in zip(rim, loop)]
             for dy, g in ((0.0, 0.0), (0.016, 0.006), (0.034, 0.008), (0.044, 0.002), (0.040, -0.014))]
    n = len(rim)
    p.grid(rings, "rubber", [[(k / n, i * 0.02) for k in range(n + 1)] for i in range(5)], True, lambda c: Vector((c.x, 0.01, c.z)), cap1=True)
    # Chin cup, quarter-turn regulator port and voicemitters
    p.tube("rubber", [(0, 0.030, -0.030, 0.040, 0.030), (0, 0.050, -0.052, 0.036, 0.027), (0, 0.060, -0.062, 0.028, 0.022)], 10, 1, ref=(1, 0, 0))
    o = Vector((0, 0.064, -0.054))
    d = (0, 1, -0.28)
    p.lathe("plastic", [(0.030, -0.014), (0.031, 0.004), (0.028, 0.012), (0.023, 0.013)], o, d, 16)
    p.lathe("steel", [(0.0235, 0.011), (0.0215, 0.013), (0.0205, 0.004)], o, d, 16)
    p.lathe("liner", [(0.0205, 0.005), (0.0, 0.004)], o, d, 16)
    for s in (-1, 1):
        c = Vector((s * 0.046, 0.040, -0.052))
        p.lathe("plastic", [(0.018, -0.010), (0.018, 0.006), (0.014, 0.008)], c, (s * 0.75, 0.62, -0.1), 12)
        p.lathe("steel", [(0.014, 0.007), (0.0, 0.0085)], c, (s * 0.75, 0.62, -0.1), 12)
        for z, x in ((0.050, 0.060), (-0.030, 0.058)):                       # net straps gathered behind the piece
            p.strap("black", [(Vector((s * x, -0.010, z)), (s, 0, 0)), (Vector((s * (x + 0.006), -0.030, z * 0.9)), (s, -0.3, 0)), (Vector((s * 0.040, -0.052, z * 0.6)), (s * 0.3, -1, 0))], 0.016, 0.003)
    m = Matrix.Translation(at) @ rot.to_4x4()
    for v in p.bm.verts:
        if v[p.stow] >= 10:
            v[p.stow] -= 10
        else:
            v.co = m @ v.co
            v[p.stow] = 1


def stowed(p, fn):
    """Run fn and tag every vertex it adds for the mask_on_face shape key."""
    for v in p.bm.verts:
        v[p.stow] += 10
    fn()
    for v in p.bm.verts:
        v[p.stow] = v[p.stow] - 10 if v[p.stow] >= 10 else 1


def build_scba(parts, coat):
    """3M Scott Air-Pak X3: wire-and-plate back frame, 4500 psi carbon bottle, padded harness, console and PASS alarm."""
    p = Part("SCBA_Pack", PACK, "Chest", "torso", "gear")
    yb, r = -0.270, 0.080
    # Contoured back plate with lumbar pad and two rails
    p.tube("plastic", [(0, -0.172, 1.020, 0.070, 0.008), (0, -0.172, 1.050, 0.098, 0.011), (0, -0.170, 1.120, 0.092, 0.012), (0, -0.176, 1.230, 0.080, 0.012), (0, -0.172, 1.340, 0.094, 0.012), (0, -0.164, 1.420, 0.088, 0.010), (0, -0.160, 1.440, 0.060, 0.007)],
           14, 2, ref=(1, 0, 0), power=3.4)
    p.tube("black", [(0, -0.156, 1.010, 0.095, 0.012), (0, -0.154, 1.050, 0.118, 0.016), (0, -0.154, 1.090, 0.105, 0.012)], 12, 1, ref=(1, 0, 0), power=3)
    for s in (1, -1):
        p.tube("steel", [(s * 0.050, -0.186, 1.020, 0.006), (s * 0.090, -0.188, 1.045, 0.006), (s * 0.098, -0.190, 1.130, 0.006), (s * 0.098, -0.192, 1.330, 0.006), (s * 0.086, -0.188, 1.420, 0.006), (s * 0.050, -0.184, 1.446, 0.006)], 6, 2)
    p.tube("steel", [(-0.050, -0.184, 1.446, 0.006), (0.050, -0.184, 1.446, 0.006)], 7, 1)
    # Cylinder. u = 0.5 must face away from the wearer, so the seam starts on the +Y side
    prof = [(0.022, 0.0), (0.030, 0.002), (0.044, 0.008), (0.060, 0.019), (0.072, 0.036), (0.0785, 0.054), (r, 0.072), (r, 0.400), (0.0775, 0.424), (0.069, 0.445), (0.055, 0.460), (0.034, 0.471), (0.016, 0.475), (0.0, 0.476)]
    p.lathe("bottle", prof, (0, yb, 1.020), (0, 0, 1), 24, ref=(0, 1, 0))
    for z in (1.135, 1.385):                                                  # straps, cradle arms and the cam latch
        p.lathe("black", [(r + 0.0005, -0.017), (r + 0.0045, -0.016), (r + 0.0045, 0.016), (r + 0.0005, 0.017)], (0, yb, z), (0, 0, 1), 24)
        for x in (-1, 1):
            p.tube("plastic", [(x * 0.060, -0.184, z, 0.017, 0.010), (x * 0.078, -0.212, z, 0.017, 0.009), (x * 0.085, -0.250, z, 0.015, 0.005)], 6, 1, power=3)
    lr = Matrix.Rotation(0.75, 3, "Z")
    p.box("steel", (0.058, yb - 0.061, 1.385), (0.044, 0.012, 0.024), lr, 0.003)
    p.box("red", (0.064, yb - 0.064, 1.385), (0.016, 0.014, 0.018), lr, 0.002)
    # Valve, guarded handwheel, gauge and high-pressure line (carried valve-down)
    p.lathe("brass", [(0.021, 0), (0.021, 0.022), (0.016, 0.030), (0.016, 0.040), (0.0, 0.041)], (0, yb, 1.024), (0, 0, -1), 14)
    p.lathe("plastic", [(0.010, 0), (0.010, 0.026), (0.022, 0.028), (0.027, 0.034), (0.027, 0.046), (0.022, 0.052), (0.0, 0.053)], (0.008, yb, 1.000), (1, 0, 0), 14)
    p.lathe("gauge", [(0.016, 0), (0.0, 0.0005)], (-0.034, yb, 1.000), (-1, 0, 0), 14)
    p.lathe("steel", [(0.011, 0), (0.018, 0.008), (0.018, 0.028)], (-0.006, yb, 1.000), (-1, 0, 0), 14)
    p.tube("rubber", [(0.0, yb + 0.018, 0.992, 0.007), (-0.02, yb + 0.060, 0.985, 0.007), (-0.07, -0.205, 1.010, 0.007), (-0.112, -0.185, 1.080, 0.007), (-0.112, -0.182, 1.240, 0.007)], 6, 2)
    p.box("plastic", (0.0, -0.196, 1.040), (0.110, 0.034, 0.046), bevel=0.008)                 # first-stage regulator
    p.box("label", (0.0, -0.198, 1.040), (0.082, 0.033, 0.018), bevel=0)
    # Harness: padded yoke, webbing down the chest and back to the belt
    for s in (1, -1):
        path = over_shoulder(coat, s * 0.108, n=13)
        p.strap("plastic", [(q - n * 0.002, n) for q, n in path[1:9]], 0.066, 0.009)
        p.strap("black", [(q + n * 0.006, n) for q, n in path], 0.050, 0.006)
        p.strap("trim", [(q + n * 0.012, n) for q, n in path[6:10]], 0.026, 0.0015)
        q, n = path[-1]
        p.box("steel", q + n * 0.012, (0.050, 0.008, 0.030), bevel=0.002)
        for a0, a1, za, zt in ((0.98, 0.20, 1.285, 1.170), (0.20, -0.85, 1.170, 1.120)):
            web = []
            for k in range(6):
                t = k / 5
                ang = a0 + (a1 - a0) * t
                th, z = ang if s > 0 else PI - ang, za + (zt - za) * t
                web.append((COAT.P(th, z, 0.006), COAT.N(th, z)))
            p.strap("black", web, 0.026, 0.004)
    chest = [(COAT.P(FRONT + a, 1.350, 0.018), COAT.N(FRONT + a, 1.350)) for a in np.linspace(-0.62, 0.62, 9)]
    p.strap("black", chest, 0.026, 0.004)
    p.box("plastic", COAT.P(FRONT, 1.350, 0.025), (0.052, 0.014, 0.036), bevel=0.004)
    # Right shoulder: lit gauge console facing the wearer, on its armoured line
    q, n = over_shoulder(coat, 0.108)[8]
    g, up = q + n * 0.026, n + Vector((0, 0, 0.5))
    p.lathe("rubber", [(0.0, -0.014), (0.027, -0.012), (0.032, 0.000), (0.031, 0.006), (0.027, 0.008)], g, up, 16)
    p.lathe("gauge", [(0.027, 0.0078), (0.0, 0.0085)], g, up, 16, ref=(0, 0, 1))
    p.box("led", g + Vector((0.0, 0.014, -0.030)), (0.014, 0.008, 0.006), bevel=0.001)
    line = over_shoulder(coat, 0.134, -58, 62, 10, 0.014)
    p.tube("rubber", [(*q2, 0.0065) for q2, _ in line] + [(*g, 0.006)], 5, 1)
    # Left shoulder: low-pressure hose to its quick-disconnect; beyond that it goes wherever the facepiece goes
    line = over_shoulder(coat, -0.142, -58, 70, 9, 0.016)
    p.tube("rubber", [(*q2, 0.0090) for q2, _ in line], 6, 1)
    end = line[-1][0]
    p.capsule("steel", end, end + Vector((0, 0.004, -0.022)), 0.0115, 8)

    def regulator():
        p.tube("rubber", [(*(end + Vector((0, 0.004, -0.024))), 0.0090), (-0.168, 0.155, 1.240, 0.0090), (-0.158, 0.172, 1.150, 0.0090), (-0.120, 0.172, 1.100, 0.0090)], 7, 3)
        p.lathe("plastic", [(0.0, 0), (0.030, 0.002), (0.034, 0.012), (0.034, 0.022), (0.029, 0.033), (0.018, 0.036)], (-0.100, 0.148, 1.090), (0.1, 1, 0.1), 16)
        p.lathe("red", [(0.019, 0.034), (0.017, 0.040), (0.0, 0.042)], (-0.100, 0.148, 1.090), (0.1, 1, 0.1), 16)
        p.box("yellow", (-0.066, 0.168, 1.094), (0.010, 0.014, 0.018), bevel=0.002)
    stowed(p, regulator)
    # Facepiece hanging from the right harness strap, lens out
    hang = COAT.P(1.04, 1.262, 0.016)
    tilt = Matrix.Rotation(-0.48, 3, "Z") @ Matrix.Rotation(-0.16, 3, "X")
    build_facepiece(p, hang + tilt @ Vector((0, 0.008, 0)), tilt)
    stowed(p, lambda: p.strap("black", [(hang + Vector((-0.004, 0.006, 0.120)), (0.4, 0.9, 0)), (hang + Vector((0.0, 0.016, 0.092)), (0.4, 0.9, 0)), (hang + Vector((0.006, 0.052, 0.086)), (0.3, 0.6, 0.8))], 0.020, 0.003))
    # PASS alarm on the frame (LEDs blink through the emission map) and the remote console light bar
    p.box("plastic", (0.100, -0.228, 1.075), (0.048, 0.050, 0.080), bevel=0.008)
    p.box("pass", (0.100, -0.2535, 1.052), (0.034, 0.003, 0.016), bevel=0)
    p.lathe("led", [(0.0115, 0), (0.0105, 0.004), (0.006, 0.007), (0.0, 0.008)], (0.100, -0.2525, 1.088), (0, -1, 0), 12)
    p.lathe("led", [(0.008, 0), (0.007, 0.003), (0.0, 0.005)], (0.1235, -0.232, 1.095), (1, 0, 0), 10)
    parts.append(p)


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
    if z > 0 and w > 1e-4:
        k = min((1 - z ** 2.5) ** 0.4 / w, 1.9)
        p.x *= k
        p.y *= 1 + (k - 1) * 0.85
    line = float(np.interp(math.cos(lon), [-1, -0.25, 0.10, 0.30, 0.45], [-0.062, -0.030, 0.000, 0.060, 0.072]))
    hair = 0.0050 * smoothstep(line - 0.004, line + 0.012, p.z)
    p += Vector((x, y, z)) * hair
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
    h = Part("Head", HEAD, "Neck", "head", "head")
    lons = []
    for lo, hi, n in ((-180, -75, 5), (-75, -24, 7), (-24, 24, 14), (24, 75, 7), (75, 180, 5)):
        lons += [math.radians(lo + (hi - lo) * k / n) for k in range(n)]
    lats = [math.radians(a) for a in (-82, -70, -60, -53, -48, -44, -40.5, -37.5, -35, -32, -28.5, -25, -21.5, -18, -14.5, -11, -7, -3, 1, 5, 9, 13, 18, 27, 37, 50, 65, 79)]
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
        cs.append((hit[0] + d * 0.0035, d))
    h.strap("black", cs, 0.017, 0.003)
    h.box("plastic", cs[4][0] + cs[4][1] * 0.004, (0.008, 0.022, 0.026), Matrix.Rotation(0.25, 3, "Y"), 0.002)
    parts.append(h)


# --- HELMET ---------------------------------------------------------------------------------------------------------

def build_helmet(parts):
    """Cairns N6A Houston: eight-seam leather dome, stitched comb, rolled duck-bill brim, brass eagle and front piece."""
    p = Part("Helmet", HELMET, "Head", "head", "helmet")
    o = Vector((0, 0.002, 1.738))
    RX, RY, RZ = 0.1020, 0.1250, 0.1160

    def dome(th, la, off=0.0):
        c, s = math.cos(la) ** 0.86, math.sin(la)
        fade = (1 - smoothstep(0.95, 1.35, la)) * smoothstep(0.02, 0.16, la)
        rib = max(0.0, math.cos(8 * th)) ** 10 * 0.0046 * fade
        gore = -0.0016 * (0.5 - 0.5 * math.cos(8 * th)) ** 2 * fade
        n = Vector((math.cos(th) / RX, math.sin(th) / RY, 0)).normalized() * math.cos(la) + Vector((0, 0, s))
        return o + Vector((RX * c * math.cos(th), RY * c * math.sin(th), RZ * s)) + n * (rib + gore + off)

    n = 64
    lats = [0, 0.10, 0.26, 0.50, 0.78, 1.08, 1.36]
    ths = [TAU * k / n for k in range(n)]
    p.grid([[dome(t, la) for t in ths] for la in lats], "helmet", [[(4 * k / n, la * 0.5) for k in range(n + 1)] for la in lats], True, o, cap1=True)
    comb = [(0.0, *(dome(FRONT if a > 0 else BACK, PI / 2 - abs(a), 0.003))[1:], 0.0075, 0.0075) for a in np.linspace(0.95, -1.35, 14)]
    p.tube("helmet", comb, 7, 1, ref=(1, 0, 0), power=2.6)

    def brim(th, t):
        s = math.sin(th)
        back, front = max(0.0, -s), max(0.0, s)
        ext = 0.027 + 0.020 * front ** 2 + 0.080 * back ** 2.2
        drop = 0.010 + 0.004 * front + 0.042 * back ** 2
        rad = Vector((RX * math.cos(th), RY * s, 0))
        return o + rad + rad.normalized() * ext * t + Vector((0, 0, 0.002 - drop * max(t, 0.0) ** 1.35 + 0.004 * t * math.cos(2 * th)))
    up = Vector((0, 0, 1))
    m = 40
    bt = [TAU * k / m for k in range(m)]

    def brim_sheet(mat, prof, out):
        p.grid([[brim(t, q) + up * h for t in bt] for q, h in prof], mat, [[(c.x / 0.22, c.y / 0.22) for c in (brim(TAU * k / m, q) for k in range(m + 1))] for q, _ in prof], True, out)
    # Tooled bead inside a rolled, wired edge; underside in black
    brim_sheet("helmet", [(-0.05, 0.001), (0.55, 0.0008), (0.68, 0.0026), (0.80, 0.0012), (0.985, 0.0042), (1.035, 0.0022), (1.030, -0.0025), (0.97, -0.0045)],
               lambda c: Vector((0, 0, 1)) + Vector((c.x, c.y, 0)))
    brim_sheet("liner", [(0.975, -0.0044), (0.55, -0.0040), (-0.10, -0.0040)], lambda c: Vector((0, 0, -1)))
    # Hatband, goggle strap and the liner that closes the underside
    p.grid([[dome(t, la, 0.0025) for t in bt] for la in (0.015, 0.10)], "black", [[(3 * k / m, v) for k in range(m + 1)] for v in (0, 1)], True, o)
    p.grid([[dome(t, la, 0.0066) for t in bt] for la in (0.075, 0.085, 0.215, 0.225)], "black", [[(4 * k / m, v) for k in range(m + 1)] for v in (0, 0.06, 0.94, 1)], True, o)
    p.grid([[o + Vector((RX * q * math.cos(t), RY * q * math.sin(t), -0.003 + h)) for t in bt] for q, h in ((1.0, 0), (0.84, 0.001), (0.80, 0.030))],
           "liner", [[(k / m, i) for k in range(m + 1)] for i in range(3)], True, lambda c: Vector((0, 0, -1)))
    # Nomex ear / neck curtain
    cur, cuv = [], []
    for z, r in ((1.736, 1.0), (1.690, 1.03), (1.640, 1.06), (1.608, 1.09), (1.608, 1.05), (1.690, 0.98)):
        row = []
        for k in range(23):
            th = math.radians(196 + 148 * k / 22)
            wob = 0.0040 * math.sin(9 * th) * (1.736 - z) / 0.1
            lift = 0.022 * (abs(k - 11) / 11) ** 3 * (1.736 - z) / 0.12
            row.append(Vector((math.cos(th) * (0.092 * r + wob), 0.004 + math.sin(th) * (0.112 * r + wob), z + lift)))
        cur.append(row)
        cuv.append([(k / 22, len(cur) / 6) for k in range(23)])
    p.grid(cur, "liner", cuv, False, lambda c: Vector((c.x, c.y, 0)))

    # Front piece: curved leather shield standing off the dome on its brass holder
    def shield(u, v, back=0.0):
        x = (u - 0.5) * 2 * float(shield_half_width(v))
        return Vector((x, 0.151 - 1.5 * x * x - back - 0.026 * v ** 2, 1.738 + SHIELD_H * v))
    vs = [0, 0.05, 0.10, 0.22, 0.35, 0.50, 0.62, 0.72, 0.80, 0.90, 0.96, 1.0]
    us = [0, 0.25, 0.5, 0.75, 1.0]
    p.grid([[shield(u, v) for u in us] for v in vs], "shield", [[(0.5 - shield(u, v).x / SHIELD_W, v) for u in us] for v in vs], False, lambda c: Vector((0, 1, 0.1)))
    p.grid([[shield(u, v, 0.006) for u in us] for v in vs], "liner", [[(u, v) for u in us] for v in vs], False, lambda c: Vector((0, -1, 0)))
    edge = [(0, v) for v in vs] + [(u, 1.0) for u in us[1:-1]] + [(1, v) for v in reversed(vs)]
    p.grid([[shield(u, v) for u, v in edge], [shield(u, v, 0.006) for u, v in edge]], "brass", [[(k / len(edge), i) for k in range(len(edge))] for i in range(2)], False, lambda c: c - Vector((0, 0.145, 1.805)))
    # Brass eagle: ribbed back climbing off the crown, hooked beak over the shield, layered swept wings
    body = [(0, 0.040, 1.850, 0.005, 0.003), (0, 0.062, 1.861, 0.012, 0.008), (0, 0.088, 1.872, 0.0145, 0.0115), (0, 0.108, 1.881, 0.011, 0.0105), (0, 0.122, 1.892, 0.0085, 0.0085), (0, 0.133, 1.900, 0.0092, 0.0085), (0, 0.144, 1.895, 0.0050, 0.0062), (0, 0.151, 1.884, 0.0016, 0.002)]
    p.tube("brass", body, 8, 2, ref=(1, 0, 0))
    for s in (-1, 1):
        for k in range(4):
            a, b = 0.0035 * k, 0.009 * k
            p.tube("brass", [(s * 0.008, 0.104 - b, 1.876 - a, 0.007, 0.0025), (s * 0.026, 0.094 - b, 1.873 - a, 0.008, 0.0022), (s * (0.050 - 0.005 * k), 0.070 - b, 1.853 - 2.1 * a, 0.002, 0.001)], 5, 1, ref=(0, 1, 0))
    p.box("brass", (0, 0.124, 1.812), (0.014, 0.012, 0.110), Matrix.Rotation(0.18, 3, "X"), 0.002)
    # Lime-yellow reflective tetrahedrons between the seams
    for deg in (22.5, 157.5, 202.5, 247.5, 292.5, 337.5):
        a = math.radians(deg)
        tet = [[dome(a + (u - 0.5) * 0.50 * (1 - 0.62 * v), 0.25 + 0.36 * v, 0.0030) for u in (0, 0.25, 0.5, 0.75, 1)] for v in (0, 0.5, 1)]
        p.grid(tet, "lime", [[(u, v) for u in range(5)] for v in range(3)], False, o)
    # Flip-down Bourkes either side of the shield
    for s in (-1, 1):
        fr = [[], []]
        for i, v in enumerate((0, 1)):
            for u in np.linspace(0, 1, 7):
                th = FRONT - s * (0.42 + 0.50 * u)
                fr[i].append(brim(th, 0.80) + up * (0.008 + 0.046 * v) + Vector((math.cos(th), math.sin(th), 0)) * (0.004 + 0.012 * v))
        outward = lambda c: Vector((c.x, c.y, 0))
        uv = [[(u / 6, v) for u in range(7)] for v in range(2)]
        p.grid(fr, "lens", uv, False, outward)
        p.grid([[q - Vector((q.x, q.y, 0)).normalized() * 0.002 for q in r] for r in fr], "lens", uv, False, lambda c: -outward(c))
        loop = fr[0] + fr[1][::-1] + fr[0][:1]
        p.tube("plastic", [(*q, 0.0026) for q in loop], 5, 1)
        p.capsule("brass", fr[0][0] - up * 0.006, fr[0][0] + up * 0.008, 0.0048, 7)
    p.ring("brass", brim(BACK, 0.86) + up * 0.006, (0, 0.2, 1), 0.009, 0.0022, 12, 5)      # hanging ring
    parts.append(p)


# --- LIMBS ----------------------------------------------------------------------------------------------------------

def build_arm(parts):
    a = Part("UpperArmR", SHOULDER, "ShoulderR", "armR")
    a.shell(UPPER, "cloth", 1.140, 1.420, 15, 20, bot="ball", top="cap", dense=(1.19, 1.42))
    a.band(UPPER, 1.285, 0.060, 20)
    f = Part("ForearmR", ELBOW, "ElbowR", "armR")
    f.shell(FORE, "cloth", 0.890, 1.134, 12, 20, bot="hem", top="ball", lip=0.003, dense=(1.095,))
    f.patch(FORE, "black", BACK - 0.90, BACK + 0.90, 1.036, 1.146, 0.010, 5, 4, bulge=0.005)   # padded elbow
    f.band(FORE, 0.944, 0.064, 20)
    f.band(FORE, 0.900, 0.020, 20, "black", 0.004)
    parts += [a, f, build_hand("HandR", "turnout")]


def build_hand(name, sheet):
    """Hand closed round a 38 mm grip channel that runs fore-aft through SOCKET: structural gauntlet or bare skin."""
    bare = sheet == "uniform"
    h = Part(name, WRIST, "ForearmR", "armR", sheet)
    wx, wy, wz = WRIST
    c = Vector(SOCKET)
    k = 0.84 if bare else 1.0                                                                 # skin vs glove bulk
    mat = "skin" if bare else "glove"
    if bare:
        h.tube(mat, [(wx, wy, wz + 0.050, 0.027, 0.032), (wx, wy, wz + 0.010, 0.0255, 0.031), (wx, wy, wz - 0.010, 0.026, 0.034)], 14, 2, ref=(1, 0, 0))
    else:
        # Flared leather gauntlet cuff with a knit wristlet inside, webbing binding and pull loop
        h.tube("black", [(wx, wy, wz + 0.062, 0.038, 0.041), (wx, wy, wz + 0.022, 0.039, 0.042)], 14, 1, ref=(1, 0, 0))
        h.tube(mat, [(wx, wy, wz + 0.024, 0.0475, 0.0505), (wx, wy, wz + 0.014, 0.0480, 0.0510), (wx, wy, wz - 0.004, 0.0400, 0.0455), (wx, wy, wz - 0.020, 0.0330, 0.0440)], 16, 1, ref=(1, 0, 0))
        h.tube("black", [(wx, wy, wz + 0.027, 0.0485, 0.0515), (wx, wy, wz + 0.018, 0.0492, 0.0522)], 16, 1, ref=(1, 0, 0), cap=False)
        h.tube("black", [(wx, wy, wz - 0.002, 0.0415, 0.0475), (wx, wy, wz - 0.011, 0.0385, 0.0470)], 16, 1, ref=(1, 0, 0), cap=False)
        h.strap("black", [(Vector((wx - 0.010, wy - 0.048, wz + 0.016)), (0, -1, 0)), (Vector((wx - 0.010, wy - 0.066, wz - 0.004)), (0, -1, 0.3)), (Vector((wx - 0.010, wy - 0.046, wz - 0.022)), (0, -1, 0))], 0.014, 0.003)
    palm = [(wx, wy, wz + 0.004, 0.031 * k, 0.041 * k), (wx + 0.001, wy + 0.002, wz - 0.020, 0.0275 * k, 0.0435 * k), (wx + 0.006, wy + 0.003, wz - 0.048, 0.0210 * k, 0.050 * (k + 0.06 * bare)),
            (wx + 0.009, wy + 0.002, wz - 0.070, 0.0185 * k, 0.052 * (k + 0.08 * bare)), (wx + 0.008, wy, wz - 0.086, 0.0150 * k, 0.049 * (k + 0.08 * bare))]
    h.tube(mat, palm, 12, 2, ref=(1, 0, 0), power=2.5)
    if not bare:                                                                              # padded knuckle guard + back-of-hand panel
        h.tube("black", [(wx + 0.024, wy - 0.042, wz - 0.064, 0.005, 0.007), (wx + 0.030, wy - 0.018, wz - 0.067, 0.0065, 0.010), (wx + 0.031, wy + 0.010, wz - 0.068, 0.0065, 0.010), (wx + 0.025, wy + 0.042, wz - 0.064, 0.005, 0.007)], 6, 2, ref=(1, 0, 0))
        h.tube("black", [(wx + 0.021, wy, wz - 0.020, 0.004, 0.018), (wx + 0.023, wy, wz - 0.036, 0.005, 0.022), (wx + 0.024, wy, wz - 0.050, 0.004, 0.019)], 6, 1, ref=(1, 0, 0), power=3)
    for y, r, reach in ((0.038, 0.0130, 196), (0.0125, 0.0138, 206), (-0.0135, 0.0132, 204), (-0.0380, 0.0118, 190)):
        y *= 0.86 if bare else 1.0
        pts = [(wx + 0.012, c.y + y * 0.95, wz - 0.060, r * 0.9 * k)]
        for j in range(6):
            ang = math.radians(12 - (reach + 12) * j / 5)
            R = 0.0315 - 0.003 * bare
            rr = r * k * (1.07 if j in (0, 2, 4) else 0.95) * (0.78 if j == 5 else 1.0)          # knuckle swell
            pts.append((c.x + math.cos(ang) * R, c.y + y, c.z + math.sin(ang) * R, rr))
        h.tube(mat, pts, 7, 1, ref=(0, 1, 0))
    thumb = [(wx - 0.006, wy + 0.020, wz - 0.020, 0.0185 * k), (wx - 0.022, wy + 0.044 * (0.9 if bare else 1), wz - 0.040, 0.0170 * k), (wx - 0.042, wy + 0.050 * (0.9 if bare else 1), wz - 0.058, 0.0152 * k), (wx - 0.056, wy + 0.041, wz - 0.078, 0.0145 * k), (wx - 0.060, wy + 0.030, wz - 0.094, 0.0105 * k)]
    h.tube(mat, thumb, 8, 2)
    return h


def build_leg(parts):
    t = Part("ThighR", HIP, "HipR", "legR")
    t.shell(THIGH, "cloth", 0.495, 0.872, 15, 22, bot="ball", top="ball", dense=(0.55, 0.80))
    t.patch(THIGH, "cloth", -0.66, 0.56, 0.592, 0.742, 0.012, 3, 2, bulge=0.003)                # bellows cargo pocket
    t.patch(THIGH, "cloth", -0.58, 0.48, 0.600, 0.738, 0.023, 4, 3, bulge=0.006)
    t.patch(THIGH, "cloth", -0.70, 0.60, 0.706, 0.760, 0.030, 5, 2, bulge=0.002)
    for a in (-0.34, 0.24):
        t.patch(THIGH, "black", a - 0.09, a + 0.09, 0.688, 0.730, 0.034, 2, 2)
    s = Part("ShinR", KNEE, "KneeR", "legR")
    s.shell(SHIN, "cloth", 0.112, 0.492, 17, 22, bot="hem", top="ball", lip=0.004, seal=True, dense=(0.45, 0.30))
    s.patch(SHIN, "black", FRONT - 0.98, FRONT + 0.98, 0.362, 0.512, 0.011, 6, 4, bulge=0.004)  # knee reinforcement
    for k in range(3):                                                                           # quilted silicone pads
        z = 0.384 + 0.040 * k
        s.patch(SHIN, "black", FRONT - 0.66, FRONT + 0.66, z, z + 0.034, 0.019, 4, 2, bulge=0.005)
    s.band(SHIN, 0.214, 0.076, 22)
    s.band(SHIN, 0.124, 0.026, 22, "black", 0.004)
    parts += [t, s, build_boot("BootR", "turnout")]


def build_boot(name, sheet):
    """Bunker boot (vulcanised rubber, yellow toe cap stripe, heel trim and welt) or polished lace-up station boot.
    Lowest lug at z = 0."""
    duty = sheet == "uniform"
    b = Part(name, ANKLE, "AnkleR", "legR", sheet)
    ax, ay, _ = ANKLE
    upper, sole = ("leather", "sole") if duty else ("rubber", "rubber")
    w = 0.94 if duty else 1.06
    if duty:
        b.tube(upper, [(ax, ay - 0.004, 0.215, 0.046, 0.053), (ax, ay - 0.005, 0.170, 0.045, 0.053), (ax, ay - 0.006, 0.120, 0.044, 0.056), (ax, ay - 0.004, 0.080, 0.042, 0.062)], 16, 2, ref=(1, 0, 0))
        b.tube("lace", [(ax, ay - 0.004, 0.220, 0.048, 0.055), (ax, ay - 0.004, 0.208, 0.049, 0.056)], 18, 1, ref=(1, 0, 0))             # padded collar
    else:
        b.tube(upper, [(ax, ay - 0.002, 0.176, 0.030, 0.034), (ax, ay - 0.003, 0.160, 0.052, 0.058), (ax, ay - 0.005, 0.120, 0.061, 0.069)], 18, 1, ref=(1, 0, 0))   # domed about the ankle so it never breaks the cuff
    half = lambda t: w * float(np.interp(t, [0, 0.04, 0.12, 0.25, 0.42, 0.58, 0.74, 0.86, 0.94, 0.98, 1.0], [0.018, 0.030, 0.0400, 0.0425, 0.0390, 0.0440, 0.0520, 0.0500, 0.0385, 0.0240, 0.012]))
    y0, y1 = -0.100, 0.202
    curve = lambda t: ax + 0.006 * smoothstep(0.35, 0.9, t) - 0.004

    def outline(n, grow=0.0):
        """Closed footprint, heel to toe up the outside and back down the inside."""
        ts = [0.5 - 0.5 * math.cos(PI * k / (n // 2)) for k in range(n // 2 + 1)]
        L, M = y1 - y0, 0.5 * (y0 + y1)
        pt = lambda t, s: Vector((curve(t) + s * (half(t) + grow), M + (y0 + L * t - M) * (1 + 2 * grow / L), 0))
        return [pt(t, 1) for t in ts] + [pt(t, -1) for t in reversed(ts[1:-1])]
    n = 24
    base = outline(n)
    cen = sum(base, Vector()) / n
    top = [0.120, 0.135, 0.132, 0.106, 0.080, 0.068, 0.046] if duty else [0.150, 0.158, 0.146, 0.114, 0.092, 0.084, 0.058]
    H = lambda y: float(np.interp(y, [-0.10, -0.03, 0.02, 0.07, 0.12, 0.17, 0.205], top))
    grid, uv = [], []
    for i, (q, zf) in enumerate(((1.0, 0.0), (1.02, 0.18), (1.015, 0.36), (0.97, 0.54), (0.88, 0.71), (0.70, 0.87), (0.32, 0.985))):
        row = []
        for p in base:
            y = cen.y + (p.y - cen.y) * (1 - (1 - q) * (0.55 if p.y > cen.y else 0.30))
            row.append(Vector((curve((y - y0) / (y1 - y0)) + (p.x - curve((p.y - y0) / (y1 - y0))) * q, y, 0.034 + (H(y) - 0.034) * zf)))
        grid.append(row)
        uv.append([(k / n * 2, i * 0.02) for k in range(n + 1)])
    b.grid(grid, upper, uv, True, cen + Vector((0, 0, 0.05)), cap1=True)

    def wrap(mat, keep, lo, hi, off):
        """Raised rubber strip following the upper between two heights (row fractions)."""
        ks = [k for k in range(n) if keep(base[k].y)]
        end = 1 if base[ks[0]].y > cen.y else -1                                                 # toe or heel
        mid = Vector((ax, sum(base[k].y for k in ks) / len(ks) - 0.05 * end, 0))
        ks.sort(key=lambda k: math.atan2(base[k].x - ax, (base[k].y - mid.y) * end))
        at = lambda k, r: grid[int(r)][k].lerp(grid[int(r) + 1][k], r - int(r))
        out = lambda k: Vector((base[k].x - mid.x, base[k].y - mid.y, 0)).normalized()
        b.grid([[at(k, r) + out(k) * o for k in ks] for r, o in ((lo, -0.001), (lo + 0.08, off), (hi - 0.08, off), (hi, -0.001))], mat,
               [[(i / len(ks), v) for i in range(len(ks))] for v in (0, 0.1, 0.9, 1)], False, mid + Vector((0, 0, 0.05)))
    if duty:
        wrap(upper, lambda y: y > 0.110, 0.1, 4.3, 0.0016)                                       # toe cap seam
        for i in range(6):                                                                       # laces over the tongue
            t = i / 5
            q = Vector((ax, 0.098 - 0.050 * t - 0.012 * t * t, 0.098 + 0.098 * t))
            for s in (-1, 1):
                b.tube("lace", [(*(q + Vector((s * 0.019, -0.006, 0.006))), 0.0024), (*(q + Vector((-s * 0.019, -0.002, -0.006))), 0.0024)], 4, 1)
        b.tube(upper, [(ax, 0.110, 0.088, 0.018, 0.005), (ax, 0.078, 0.112, 0.022, 0.006), (ax, 0.053, 0.150, 0.023, 0.006), (ax, 0.046, 0.205, 0.024, 0.006)], 8, 2, ref=(1, 0, 0), power=3)
    else:
        wrap("rubber", lambda y: y > 0.085, 0.05, 1.5, 0.0045)                                   # toe bumper
        wrap("yellow", lambda y: y > 0.085, 1.5, 2.5, 0.0050)                                    # yellow toe cap stripe
        wrap("rubber", lambda y: y > 0.105, 2.5, 4.2, 0.0030)
        wrap("yellow", lambda y: y < -0.055, 0.9, 2.0, 0.0045)                                   # heel trim
        for i in range(3):                                                                       # moulded instep ribs
            y = 0.050 + 0.020 * i
            b.tube("rubber", [(ax - 0.030, y, H(y) - 0.020, 0.0035), (ax - 0.013, y + 0.003, H(y) - 0.002, 0.0040), (ax + 0.013, y + 0.003, H(y) - 0.002, 0.0040), (ax + 0.030, y, H(y) - 0.020, 0.0035)], 4, 1)
    for mat, g0, za, zb in (((sole, 0.0035, 0.012, 0.036),) if duty else (("yellow", 0.0055, 0.030, 0.038), ("rubber", 0.0065, 0.012, 0.031))):
        o = outline(n, g0)
        b.grid([[Vector((p.x, p.y, z)) + (p - cen).normalized() * e for p in o] for z, e in ((za, -0.004), (za + 0.001, 0), (zb - 0.001, 0), (zb, -0.004))],
               mat, [[(k / n * 2, v * 0.02) for k in range(n + 1)] for v in range(4)], True, cen + Vector((0, 0, 0.5 * (za + zb))), cap0=True, cap1=True)
    for i in range(9):                                                                           # chevron lugs, arch left clear
        t = 0.055 + 0.105 * i
        if 0.34 < t < 0.50:
            continue
        for s in (-1, 1):
            hw = half(t) * 0.96 + 0.003
            b.box(sole, (curve(t) + s * hw * 0.54, y0 + (y1 - y0) * t, 0.0075), (hw * 0.90, 0.019, 0.015), Matrix.Rotation(s * 0.22, 3, "Z"), 0)
    return b


# =============================================================================
# 5. STATION UNIFORM
# =============================================================================

U_SHIRT = Surf([(0, 0.000, 0.960, 0.140, 0.098), (0, 0.000, 1.000, 0.149, 0.109), (0, 0.000, 1.060, 0.147, 0.109), (0, 0.001, 1.130, 0.152, 0.112), (0, 0.003, 1.210, 0.165, 0.120), (0, 0.004, 1.290, 0.177, 0.127),
                (0, 0.003, 1.360, 0.183, 0.128), (0, -0.002, 1.408, 0.182, 0.119), (0, -0.007, 1.440, 0.169, 0.104), (0, -0.011, 1.471, 0.133, 0.088), (0, -0.013, 1.496, 0.091, 0.076), (0, -0.013, 1.510, 0.070, 0.070)],
               2.3, drape([(1.075, 0.0060, FRONT), (1.075, 0.0055, BACK), (1.345, 0.0035, 0.0), (1.345, 0.0035, PI)], 0.0026, 31))
U_SEAT = Surf([(0, -0.008, 0.795, 0.048, 0.058), (0, -0.011, 0.838, 0.126, 0.086), (0, -0.011, 0.885, 0.174, 0.103), (0, -0.007, 0.930, 0.175, 0.113), (0, -0.002, 0.985, 0.160, 0.112), (0, 0.000, 1.030, 0.149, 0.109)],
              2.2, drape([(0.865, 0.0035, FRONT)], 0.0022, 33))
U_THIGH = Surf([(0.104, 0.004, 0.470, 0.063, 0.067), (0.104, 0.006, 0.540, 0.066, 0.071), (0.103, 0.004, 0.680, 0.075, 0.083), (0.101, 0.000, 0.810, 0.080, 0.096), (0.099, 0.003, 0.900, 0.075, 0.098)],
               2.05, drape([(0.545, 0.0055, BACK), (0.815, 0.0055, FRONT)], 0.0028, 35, press=0.0035))
U_SHIN = Surf([(0.108, -0.004, 0.110, 0.063, 0.071), (0.108, -0.006, 0.180, 0.060, 0.068), (0.107, -0.011, 0.310, 0.061, 0.071), (0.105, -0.003, 0.420, 0.060, 0.066), (0.104, 0.003, 0.510, 0.062, 0.066)],
              2.05, drape([(0.455, 0.0050, BACK)], 0.0024, 37, stack=(0.13, 0.25, 0.0050), press=0.0035))
U_UPPER = Surf([(0.232, -0.006, 1.120, 0.046, 0.050), (0.231, -0.006, 1.180, 0.049, 0.053), (0.227, -0.005, 1.260, 0.054, 0.060), (0.219, -0.005, 1.320, 0.056, 0.064), (0.209, -0.006, 1.360, 0.053, 0.062), (0.200, -0.007, 1.389, 0.045, 0.055), (0.191, -0.008, 1.409, 0.032, 0.042), (0.184, -0.009, 1.419, 0.012, 0.018)],
               2.0, drape([(1.180, 0.0050, FRONT)], 0.0018, 39))
U_FORE = Surf([(0.234, 0.002, 0.884, 0.037, 0.041), (0.234, 0.001, 0.950, 0.040, 0.044), (0.233, -0.003, 1.060, 0.049, 0.052), (0.232, -0.006, 1.150, 0.046, 0.050)],
              2.0, drape([(1.095, 0.0050, FRONT)], 0.0024, 41, stack=(0.93, 1.02, 0.0036)))
U_SHIRT.flats += [(1.365, 0.045)]
U_UPPER.flats += [(1.300, 0.045)]
U_FORE.flats += [(0.905, 0.018)]


def medal(p, mat, c, normal, R, n=48):
    """Die-struck Maltese badge: domed plate cut to the outline of paint_badge()."""
    q = Vector(normal).to_track_quat("Z", "Y")

    def edge(t):
        a = ((t + PI / 4) % (PI / 2)) - PI / 4
        r = 0.05
        while r < 1.1 and min(0.13 + 0.44 * max(r * math.cos(a), 0) ** 1.4 - abs(math.sin(a)) * r, 1 - r * math.cos(a) - 0.13 * math.exp(-(math.sin(a) * r / 0.10) ** 2)) > 0:
            r += 0.01
        return r
    rim = [edge(TAU * k / n) for k in range(n)]
    pts, uvs = [], []
    for f, z in ((1.0, -0.002), (1.0, 0.0022), (0.93, 0.0032), (0.55, 0.0045), (0.25, 0.0060)):
        ring = [(math.cos(TAU * k / n) * max(r * f, 0.0), math.sin(TAU * k / n) * max(r * f, 0.0)) for k, r in enumerate(rim)]
        pts.append([Vector(c) + q @ Vector((x * R, y * R, z)) for x, y in ring])
        uvs.append([(0.5 + x * 0.49, 0.5 + y * 0.49) for x, y in ring + ring[:1]])
    p.grid(pts, mat, uvs, True, lambda _: Vector(normal), cap1=True)


def build_uniform():
    parts, s = [], U_SHIRT
    c = Part("Uni_Chest", CHEST, None, "torso", "uniform")
    c.shell(s, "cloth", 1.190, 1.510, 14, 32, dense=(1.345, 1.43))
    for q in both((0.168, -0.008, 1.378)):
        socket_ball(c, "cloth", q, 0.052)
    throat(c, "skin", None)
    tee = [(math.cos(a) * 0.0645, -0.014 + math.sin(a) * 0.0675, 1.512 - 0.016 * max(0.0, math.sin(a)), 0.0055) for a in np.linspace(0, TAU, 21)]
    c.tube("tee", tee, 5, 1, cap=False)                                                       # navy crew-neck tee at the open collar
    # Leaf collar: stand, roll, and a fall that ends in two points
    col, uvs = [], []
    for i, (r, z) in enumerate(((0.0700, 1.496), (0.0680, 1.522), (0.0690, 1.543), (0.0740, 1.547), (0.0800, 1.537), (0.0885, 1.516), (0.0960, 1.494))):
        row = []
        for j in range(27):
            t = j / 26
            th = FRONT + 0.30 + (TAU - 0.60) * t
            fr = max(0.0, math.sin(th))
            point = (max(0.0, 1 - min(t, 1 - t) / 0.13)) ** 1.4 * max(0, i - 3) / 3
            row.append(Vector((math.cos(th) * (r + 0.006 * point), -0.013 + math.sin(th) * (r + 0.004 + 0.016 * point), z - 0.016 * fr - 0.030 * point)))
        col.append(row)
        uvs.append([(j / 26 * 1.3, i * 0.012 / SHEET_M) for j in range(27)])
    c.grid(col, "cloth", uvs, False, lambda q: Vector((q.x, q.y + 0.013, 0.02)) * (1 if math.hypot(q.x, q.y + 0.013) > 0.0735 else -0.2))
    c.grid([[q - Vector((q.x, q.y + 0.013, 0)).normalized() * 0.0025 for q in r] for r in col[3:]], "cloth", uvs[3:], False, lambda q: -Vector((q.x, q.y + 0.013, 0)))
    c.patch(s, "cloth", FRONT - 0.13, FRONT + 0.13, 1.190, 1.484, 0.0040, 2, 9, edge=0.10)   # placket
    for z in (1.205, 1.265, 1.325, 1.385, 1.440):
        c.lathe("plastic", [(0.0062, 0), (0.0062, 0.0022), (0.0045, 0.0030), (0.0, 0.0022)], s.P(FRONT, z, 0.0042), s.N(FRONT, z), 10)
    for k in (-1, 1):
        a = FRONT + k * 0.66
        c.patch(s, "cloth", a - 0.30, a + 0.30, 1.272, 1.376, 0.0055, 4, 3, bulge=0.003)        # pleated pocket
        c.patch(s, "cloth", a - 0.045, a + 0.045, 1.276, 1.360, 0.0085, 2, 4)
        c.patch(s, "cloth", a - 0.33, a + 0.33, 1.346, 1.384, 0.0095, 4, 2)                     # flap
        c.lathe("plastic", [(0.0055, 0), (0.0055, 0.002), (0.0, 0.0024)], s.P(a, 1.356, 0.0095), s.N(a, 1.356), 9)
    medal(c, "badge", s.P(FRONT + 0.66, 1.412, 0.0035), s.N(FRONT + 0.66, 1.412), 0.031)         # wearer's left breast
    c.patch(s, "plate", FRONT - 0.66 - 0.235, FRONT - 0.66 + 0.235, 1.394, 1.411, 0.0045, 3, 2, uv01=True, edge=0.05)
    for a in (0.0, PI):
        c.patch(s, "cloth", a - 0.17, a + 0.17, 1.424, 1.486, 0.0085, 2, 4)                     # epaulettes
        c.lathe("brass", [(0.0055, 0), (0.0050, 0.003), (0.0, 0.0035)], s.P(a, 1.474, 0.0085), s.N(a, 1.474), 9)
    parts.append(c)

    b = Part("Uni_Spine", SPINE, None, "torso", "uniform")
    b.shell(s, "cloth", 0.965, 1.190, 10, 32, top="tuck", dense=(1.075,))
    b.patch(s, "cloth", FRONT - 0.13, FRONT + 0.13, 1.000, 1.196, 0.0040, 2, 6, edge=0.10)
    for z in (1.085, 1.145):
        b.lathe("plastic", [(0.0062, 0), (0.0062, 0.0022), (0.0045, 0.0030), (0.0, 0.0022)], s.P(FRONT, z, 0.0032), s.N(FRONT, z), 10)
    parts.append(b)

    p = Part("Uni_Pelvis", PELVIS, None, "torso", "uniform")
    p.shell(U_SEAT, "pants", 0.800, 1.024, 9, 28, bot="ball", dense=(0.865,))
    for q in both((0.100, -0.003, 0.898)):
        socket_ball(p, "pants", q, 0.076)
    p.patch(U_SEAT, "pants", FRONT - 0.15, FRONT + 0.10, 0.850, 1.012, 0.0035, 3, 5)             # fly
    for a in (BACK - 0.55, BACK + 0.55):
        p.patch(U_SEAT, "pants", a - 0.27, a + 0.27, 0.880, 0.985, 0.0035, 5, 4)                 # hip pockets
        p.patch(U_SEAT, "pants", a - 0.29, a + 0.29, 0.960, 0.992, 0.0070, 5, 2)
    p.band(s, 1.018, 0.042, 32, "leather", 0.0095)                                             # polished duty belt: worn on the trousers, so the shirt bends out of it
    for a in (0.55, 1.05, PI - 1.05, PI - 0.55, BACK - 0.5, BACK + 0.5):
        p.patch(s, "leather", a - 0.045, a + 0.045, 0.994, 1.042, 0.0135, 2, 3)                # keepers
    k = s.P(FRONT, 1.018, 0.012)
    p.box("steel", k, (0.062, 0.007, 0.046), bevel=0.003)
    medal(p, "badge", k + Vector((0, 0.0045, 0)), (0, 1, 0), 0.019, 32)
    q = s.P(PI - 0.30, 1.016, 0.022)                                                           # glove pouch and key ring
    p.box("leather", q, (0.030, 0.062, 0.070), Matrix.Rotation(-0.25, 3, "Z"), 0.007)
    p.ring("steel", s.P(0.62, 0.985, 0.016), s.N(0.62, 1.018), 0.014, 0.0018, 12, 4)
    parts.append(p)

    right = []
    u = Part("Uni_UpperArmR", SHOULDER, None, "armR", "uniform")
    u.shell(U_UPPER, "cloth", 1.140, 1.419, 14, 20, bot="ball", top="cap", dense=(1.18, 1.41))
    u.patch(U_UPPER, "patch", -0.60, 0.60, 1.258, 1.340, 0.0030, 6, 4, uv01=True, edge=0.05)
    f = Part("Uni_ForearmR", ELBOW, None, "armR", "uniform")
    f.shell(U_FORE, "cloth", 0.898, 1.134, 11, 20, bot="hem", top="ball", lip=0.002, dense=(1.095,))
    f.band(U_FORE, 0.916, 0.042, 20, "cloth", 0.0035)                                            # buttoned cuff
    f.lathe("plastic", [(0.0050, 0), (0.0050, 0.002), (0.0, 0.0024)], U_FORE.P(BACK + 0.5, 0.914, 0.0035), U_FORE.N(BACK + 0.5, 0.914), 8)
    h = build_hand("Uni_HandR", "uniform")
    t = Part("Uni_ThighR", HIP, None, "legR", "uniform")
    t.shell(U_THIGH, "pants", 0.495, 0.874, 14, 22, bot="ball", top="ball", dense=(0.55, 0.81))
    t.patch(U_THIGH, "pants", -0.66, 0.56, 0.600, 0.735, 0.011, 4, 3, bulge=0.003)               # EMS cargo pocket
    t.patch(U_THIGH, "pants", -0.70, 0.60, 0.704, 0.745, 0.016, 5, 2)
    t.lathe("plastic", [(0.0055, 0), (0.0055, 0.002), (0.0, 0.0024)], U_THIGH.P(-0.05, 0.716, 0.016), U_THIGH.N(-0.05, 0.716), 8)
    n = Part("Uni_ShinR", KNEE, None, "legR", "uniform")
    n.shell(U_SHIN, "pants", 0.116, 0.492, 14, 22, bot="hem", top="ball", lip=0.002, seal=True, dense=(0.45, 0.19))
    right += [u, f, h, t, n, build_boot("Uni_BootR", "uniform")]
    for r in right:
        r.parent = None
        left = mirrored(r, r.name[:-1] + "L", None, r.group[:-1] + "L", mx(r.pivot))
        if left.name == "Uni_ForearmL":                                                        # wristwatch, left arm only
            w = Vector((-0.234, 0.002, 0.892))
            left.tube("lace", [(w.x, w.y, w.z + 0.009, 0.0300, 0.0345), (w.x, w.y, w.z - 0.009, 0.0295, 0.0345)], 16, 1, ref=(1, 0, 0))
            left.box("plastic", w + Vector((-0.032, 0, 0)), (0.009, 0.030, 0.030), bevel=0.003)
            left.patch(Surf([(w.x, w.y, 0.87, 0.0375, 0.0375), (w.x, w.y, 0.91, 0.0375, 0.0375)]), "dial", PI - 0.30, PI + 0.30, w.z - 0.011, w.z + 0.011, 0.0005, 2, 2, uv01=True)
        parts += [r, left]
    return parts


# =============================================================================
# 6. ASSEMBLY
# =============================================================================

def build_hero():
    """Returns (parts, joints) with joints as [(name, position, parent)] for every node that has no mesh."""
    parts, right = [], []
    build_pelvis(parts)
    coat = build_chest(parts)
    build_scba(parts, coat)
    build_head(parts)
    build_helmet(parts)
    build_arm(right)
    build_leg(right)
    for p in right:
        L = lambda s: s[:-1] + "L"
        parts += [p, mirrored(p, L(p.name), L(p.parent), p.group[:-1] + "L", mx(p.pivot))]
    joints = [("Spine", Vector(SPINE), "Pelvis"), ("Neck", Vector(NECK), "Chest"), ("PASS_LED", Vector(LED), "SCBA_Pack")]
    for name, pos, parent in (("Hip", HIP, "Pelvis"), ("Knee", KNEE, "Thigh"), ("Ankle", ANKLE, "Shin"), ("Shoulder", SHOULDER, "Chest"), ("Elbow", ELBOW, "UpperArm"), ("ToolSocket", SOCKET, "Hand")):
        for s in "RL":
            joints.append((name + s, Vector(pos if s == "R" else mx(pos)), parent + (s if parent not in ("Pelvis", "Chest") else "")))
    return parts, joints


def assemble(parts, joints, mats, dirty):
    """Turn parts into objects. One mesh per node, one surface per glTF material. Returns (pivots, parent_of)."""
    for p in parts:
        p.finish_mesh()
    bake_vertex_colour(parts, dirty)
    scene = bpy.context.scene.collection
    objs, pivots, parent_of = {}, {}, {}
    if joints:
        objs["Root"], pivots["Root"] = bpy.data.objects.new("Root", None), Vector()
        scene.objects.link(objs["Root"])
    for p in parts:
        surf = []
        for f in p.bm.faces:
            name = resolve(p.sheet, p.mats[f.material_index])[0]
            if name not in surf:
                surf.append(name)
            f.material_index = surf.index(name)
        bmesh.ops.translate(p.bm, verts=p.bm.verts, vec=-p.pivot)
        stow = [i for i, v in enumerate(p.bm.verts) if v[p.stow] == 1]
        p.bm.verts.layers.int.remove(p.stow)
        me = bpy.data.meshes.new(p.name)
        p.bm.to_mesh(me)
        p.bm.free()
        for name in surf:
            me.materials.append(mats[name])
        me.color_attributes.active_color_index = 0
        me.color_attributes.render_color_index = 0
        ob = bpy.data.objects.new(p.name, me)
        scene.objects.link(ob)
        if stow:
            ob.shape_key_add(name="Basis")
            key = ob.shape_key_add(name="mask_on_face")
            for i in stow:
                key.data[i].co = (0, -0.06, 0.05)                 # a point buried in the bottle
            key.value = 0.0
        objs[p.name], pivots[p.name], parent_of[p.name] = ob, p.pivot, p.parent
    for name, pos, parent in joints:
        ob = bpy.data.objects.new(name, None)
        ob.empty_display_size = 0.05
        scene.objects.link(ob)
        objs[name], pivots[name], parent_of[name] = ob, pos, parent
        if name.startswith("ToolSocket"):
            ob.rotation_euler.x = -PI / 2
    for name, par in parent_of.items():
        if par:
            objs[name].parent = objs[par]
        objs[name].location = pivots[name] - (pivots[par] if par else Vector())
    return pivots, parent_of


def bake_vertex_colour(parts, dirty=True):
    """Ray-traced AO inside each limb group, then (turnouts only) soot and road grime, stored as linear COLOR_0."""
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
            polys += [[base + v.index for v in f.verts] for f in p.bm.faces]
        both_on = BVHTree.FromPolygons(verts, polys)
        for p in members:
            # A helmet comes off: the head takes half of its shade from the brim and half from itself
            trees = [both_on, BVHTree.FromBMesh(p.bm)] if p.name == "Head" else [both_on]
            layer = p.bm.loops.layers.color.new("Col")
            cloth = {i for i, m in enumerate(p.mats) if dirty and m in ("cloth", "glove", "rubber", "trim", "letters")}
            shade = {}
            for v in p.bm.verts:
                q = v.normal.to_track_quat("Z", "Y")
                hit, org = 0.0, v.co + v.normal * 0.0025
                for d in dirs:
                    for tree in trees:
                        h = tree.ray_cast(org, q @ d, 0.16)
                        if h[0]:
                            hit += (1.0 - 0.55 * h[3] / 0.16) / len(trees)
                shade[v.index] = max(0.38, 1.0 - 0.85 * hit / len(dirs))
            for f in p.bm.faces:
                for lp in f.loops:
                    v = lp.vert
                    a = shade[v.index]
                    r = g = b = a
                    if p.mats[f.material_index] in ("led", "lens", "eye", "gauge", "dial"):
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


# =============================================================================
# 7. EXPORT AND VERIFICATION
# =============================================================================

def export(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.export_scene.gltf(filepath=str(path), export_format="GLB", use_selection=True, export_apply=False, export_yup=True,
                              export_materials="EXPORT", export_image_format="AUTO", export_tangents=True, export_animations=False,
                              export_vertex_color="ACTIVE", export_all_vertex_colors=False, export_morph=True, export_morph_normal=False)


def read_glb(path):
    raw = path.read_bytes()
    n = struct.unpack("<I", raw[12:16])[0]
    return json.loads(raw[20:20 + n]), raw[28 + n:]


def verify(path, title, pivots, parent_of, tri_range, max_surfaces):
    """Check the finished file the way Godot will see it: nodes, pivots, bounds, budgets and decoded images."""
    js, blob = read_glb(path)
    nodes = js["nodes"]
    parent = {c: i for i, nd in enumerate(nodes) for c in nd.get("children", [])}
    index = {nd["name"]: i for i, nd in enumerate(nodes)}
    missing = [n for n in pivots if n not in index]
    if missing:
        raise RuntimeError(f"nodes missing from {path.name}: {missing}")

    def world(i):
        m = Matrix.Translation(nodes[i].get("translation", (0, 0, 0)))
        x, y, z, w = nodes[i].get("rotation", (0, 0, 0, 1))
        from_q = Matrix.Identity(4) if (x, y, z) == (0, 0, 0) else __import__("mathutils").Quaternion((w, x, y, z)).to_matrix().to_4x4()
        m = m @ from_q
        return world(parent[i]) @ m if i in parent else m
    print(f"\n=== {title} ===\n  {'node':15s}{'parent':12s}{'Godot joint (x, y, z)':28s}{'tris':>6s}{'surf':>6s}  materials")
    lo, hi, tris, surfaces = [9e9] * 3, [-9e9] * 3, 0, 0
    for n, p in pivots.items():
        i = index[n]
        want = Vector((p[0], p[2], -p[1]))
        m = world(i)
        if (m.translation - want).length > 1e-4:
            raise RuntimeError(f"{n} pivot moved: {tuple(m.translation)} != {tuple(want)}")
        if parent_of.get(n) and nodes[parent[i]]["name"] != parent_of[n]:
            raise RuntimeError(f"{n} parent is {nodes[parent[i]]['name']}, expected {parent_of[n]}")
        t, names = 0, []
        prims = js["meshes"][nodes[i]["mesh"]]["primitives"] if "mesh" in nodes[i] else []
        for pr in prims:
            t += js["accessors"][pr["indices"]]["count"] // 3
            names.append(js["materials"][pr["material"]]["name"])
            a = js["accessors"][pr["attributes"]["POSITION"]]
            for k in range(3):
                lo[k] = min(lo[k], m.translation[k] + a["min"][k])
                hi[k] = max(hi[k], m.translation[k] + a["max"][k])
        tris, surfaces = tris + t, surfaces + len(prims)
        print(f"  {n:15s}{parent_of.get(n) or '-':12s}({want.x:+.3f}, {want.y:+.3f}, {want.z:+.3f})".ljust(57) + f"{t or '':>6}{len(prims) or '':>6}  {', '.join(names)}")
    print(f"  bounds X {lo[0]:+.3f}..{hi[0]:+.3f}  Y {lo[1]:.4f}..{hi[1]:.3f}  Z {lo[2]:+.3f}..{hi[2]:+.3f}")
    for im in js["images"]:
        bv = js["bufferViews"][im["bufferView"]]
        tmp = TMP / "check.png"
        tmp.write_bytes(blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]])
        img = bpy.data.images.load(str(tmp), check_existing=False)
        px = np.empty(len(img.pixels), np.float32)
        img.pixels.foreach_get(px)
        px = px.reshape(-1, 4)[:, :3] * 255
        print(f"  image {im['name']:28s}{img.size[0]}x{img.size[1]}  max RGB {px.max():5.0f}  mean {px.mean():5.1f}  {bv['byteLength'] / 1024:7.0f} KB")
        if px.max() <= 50:
            raise RuntimeError(f"embedded image {im['name']} is black")
        bpy.data.images.remove(img)
    print(f"  TOTAL {tris:,} triangles, {surfaces} surfaces, {len(js['materials'])} materials, {path.stat().st_size:,} bytes -> {path}")
    if abs(lo[1]) > 5e-5:
        raise RuntimeError(f"min Y is {lo[1]:.5f}, expected 0.000")
    if not tri_range[0] <= tris <= tri_range[1]:
        raise RuntimeError(f"{tris} triangles, outside {tri_range}")
    if surfaces > max_surfaces:
        raise RuntimeError(f"{surfaces} surfaces, budget {max_surfaces}")


def main():
    # --- Turnouts
    bpy.ops.wm.read_factory_settings(use_empty=True)
    SHEETS["face"], SHEETS["turnout"], SHEETS["gear"] = face_sheet(), turnout_sheet(), gear_sheet()
    SURFACE.update({("turnout", "*"): ("FF_Turnout_PBI_Gold", "turnout"), ("gear", "*"): ("FF_Scott_Gear", "gear"),
                    ("head", "skin"): ("FF_Skin", "face"), ("head", "eye"): ("FF_Skin", "face"), ("head", "*"): ("FF_Aramid_Black", "turnout"),
                    ("helmet", "helmet"): ("FF_Helmet_Leather", None), ("helmet", "shield"): ("FF_Helmet_Shield", None), ("helmet", "*"): ("FF_Scott_Gear", "gear"),
                    ("uniform", "*"): ("PFR_Station_Uniform", "uniform")})
    turnout = SHEETS["turnout"].images("turnout_pbi", 0.42)
    mats = {"FF_Turnout_PBI_Gold": material("FF_Turnout_PBI_Gold", turnout), "FF_Aramid_Black": material("FF_Aramid_Black", turnout),
            "FF_Scott_Gear": material("FF_Scott_Gear", SHEETS["gear"].images("scott_gear", 0.40), emit=1.8),
            "FF_Skin": material("FF_Skin", SHEETS["face"].images("firefighter_face", 0.35), 0.6),
            "FF_Helmet_Leather": material("FF_Helmet_Leather", helmet_textures(), 0.35), "FF_Helmet_Shield": material("FF_Helmet_Shield", paint_shield())}
    parts, joints = build_hero()
    info = assemble(parts, joints, mats, True)
    export(HERO_GLB)
    verify(HERO_GLB, "V12 HERO FIREFIGHTER", *info, HERO_TRIS, HERO_SURFACES)
    # --- Station uniform
    bpy.ops.wm.read_factory_settings(use_empty=True)
    SHEETS["uniform"] = uniform_sheet()
    mats = {"PFR_Station_Uniform": material("PFR_Station_Uniform", SHEETS["uniform"].images("pfr_uniform", 0.42))}
    info = assemble(build_uniform(), [], mats, False)
    export(UNIFORM_GLB)
    verify(UNIFORM_GLB, "V12 STATION UNIFORM KIT", *info, UNIFORM_TRIS, UNIFORM_SURFACES)


if __name__ == "__main__":
    main()
