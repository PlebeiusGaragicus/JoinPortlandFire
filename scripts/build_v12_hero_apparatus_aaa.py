#!/usr/bin/env python3
"""
V12-A2 HERO APPARATUS: PF&R CHIEF C4, AMR MEDIC 309 AND THE ENGINE 9 DETAIL KIT (Blender 5.3)

Run:
  /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 \
      --python scripts/build_v12_hero_apparatus_aaa.py [-- c4 amr e9]

Writes ONLY these files in godot_sim/assets_v4/:
  v11_chief_c4_truck.glb      5.95 L x 2.08 W x 2.15 H, bed open for v11_chief_c4_tray.glb and its 1.45 m slide
  v11_amr_ambulance.glb       6.75 L x 2.38 W x 2.75 H
  pfr_engine9_livery_kit.glb  drawn in Engine 9 `visual_pivot` space, same datum as the V8 kit

Conventions
  * Authored in GODOT space: X right, Y up, front = -Z, metres, tyre contact at Y = 0.
  * All paint and lettering on a vehicle share ONE material and one atlas. Lettering is projected onto the
    sculpted panels, so it follows doors and seams, costs no extra draw call and cannot z-fight.
  * Every texture goes PNG on disk -> images.load -> pack(). Packing a generated image exports it black.
  * The mesh toolkit and the conformal truck ray-caster come from build_v8_pfr_gear.py (read only).
"""
import json
import math
import os
import struct
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

import blf
import bmesh
import bpy
import imbuf
import numpy as np
from mathutils import Matrix, Vector
from mathutils.geometry import tessellate_polygon

import build_v8_pfr_gear as v8
from build_v8_pfr_gear import G2B, PI, R, T, lerp, smooth_path

OUT = v8.OUT_GLB
TRAY_GLB = OUT / "v11_chief_c4_tray.glb"
# Must match TRAY_STOWED_POS and TRAY_SLIDE_M in station9_c4_and_fleet.gd
TRAY_POS = Vector((0.0, 0.782, 1.79))
TRAY_SLIDE = 1.45

F_SERIF = "/System/Library/Fonts/Supplemental/Times New Roman Bold.ttf"      # lining numerals, unlike Georgia
F_SANS = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
F_BLACK = "/System/Library/Fonts/Supplemental/Arial Black.ttf"
F_NARROW = "/System/Library/Fonts/Supplemental/Arial Narrow Bold.ttf"
F_IMPACT = "/System/Library/Fonts/Supplemental/Impact.ttf"

GOLD, WHITE, BLACK = (0.93, 0.70, 0.22), (0.97, 0.97, 0.95), (0.03, 0.03, 0.035)


def smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def to_srgb(c):
    return tuple(12.92 * x if x <= 0.0031308 else 1.055 * x ** (1 / 2.4) - 0.055 for x in c)


# =============================================================================
# TEXTURES
# =============================================================================

def packed_image(name, arr, srgb=True):
    """arr: (H, W, 3) floats 0..1 in stored (display) space, row 0 = top."""
    h, w = arr.shape[:2]
    rgba = np.ones((h, w, 4), np.float32)
    rgba[..., :3] = np.clip(arr[::-1], 0, 1)
    tmp = bpy.data.images.new(name + "_src", width=w, height=h, alpha=False)
    tmp.pixels.foreach_set(rgba.ravel())
    with tempfile.TemporaryDirectory(prefix="v12_tex_") as td:
        fp = os.path.join(td, name + ".png")
        tmp.filepath_raw = fp
        tmp.file_format = "PNG"
        tmp.save()
        bpy.data.images.remove(tmp)
        img = bpy.data.images.load(fp)
        img.name = name
        img.colorspace_settings.name = "sRGB" if srgb else "Non-Color"
        img.pack()
    return img


def normal_from_height(h, strength):
    """Tileable OpenGL (+Y up) tangent-space normal map. Row 0 is the top of the image."""
    dx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * 0.5 * strength
    dy = (np.roll(h, 1, 0) - np.roll(h, -1, 0)) * 0.5 * strength
    n = np.dstack([-dx, -dy, np.ones_like(h)])
    n /= np.linalg.norm(n, axis=2, keepdims=True)
    return n * 0.5 + 0.5


DIAMOND_UV = 1.0 / 0.16      # one texture tile spans 16 cm of plate


def diamond_plate_maps():
    """Tread plate: raised lozenges, alternately turned +-45 degrees. Returns (normal, ORM)."""
    n, cells = 512, 4
    y, x = np.mgrid[0:n, 0:n] / n * cells
    h = np.zeros((n, n))
    for i in range(-1, cells + 1):
        for j in range(-1, cells + 1):
            a = PI / 4 if (i + j) % 2 else -PI / 4
            dx, dy = x - (i + 0.5), y - (j + 0.5)
            u, v = dx * math.cos(a) + dy * math.sin(a), -dx * math.sin(a) + dy * math.cos(a)
            d = np.abs(u) / 0.56 + np.abs(v) / 0.155      # pointed lozenge
            h = np.maximum(h, 1.0 - smooth(0.62, 1.0, d))
    rng = np.random.default_rng(12)
    grain = sum(np.roll(rng.random((n, n)), s, 1) for s in range(9)) / 9.0
    rough = 0.44 - 0.20 * h + 0.10 * (grain - 0.5)
    ao = 0.80 + 0.20 * h
    return normal_from_height(h + grain * 0.012, 9.0), np.dstack([ao, rough, np.full_like(h, 1.0)])


def tread_normal():
    """Top 3/4 of the image: one all-terrain tread pitch. Bottom 1/4: plain sidewall."""
    n = 512
    y, x = np.mgrid[0:n, 0:n] / n
    t = np.clip(y / 0.75, 0, 1)                     # across the tread
    h = np.ones((n, n))

    def groove(d, w):
        nonlocal h
        h = np.minimum(h, smooth(w * 0.5, w * 0.5 + 0.022, np.abs(d)))
    for c in (0.20, 0.40, 0.60, 0.80):               # zig-zag circumferential grooves
        groove(t - c - 0.022 * np.sign(np.sin(x * 4 * PI)) * np.minimum(1, np.abs(np.sin(x * 4 * PI)) * 3), 0.040)
    for k in range(5):                               # lateral slots, staggered per rib
        rib = (t > k * 0.2) & (t <= (k + 1) * 0.2)
        ph = (x * 2 + k * 0.37 + (t - 0.5) * (0.5 if k % 2 else -0.5)) % 1.0 - 0.5
        g = smooth(0.055, 0.10, np.abs(ph))
        sipe = 0.55 + 0.45 * smooth(0.010, 0.030, np.abs((x * 8 + t * 2.0) % 1.0 - 0.5) * 0.5)
        h = np.where(rib, np.minimum(h, np.minimum(g, sipe)), h)
    side = y > 0.75
    h = np.where(side, 0.5 + 0.5 * (np.abs((y * 48) % 1.0 - 0.5) < 0.2) * (y > 0.80) * (y < 0.84), h)
    return normal_from_height(h, 7.0)


def text_mask(s, font, height=None, width=None):
    """Anti-aliased coverage of `s`, cropped to its ink, sized in pixels (row 0 = top)."""
    fid = blf.load(font)

    def draw(px):
        blf.size(fid, px)
        tw, th = blf.dimensions(fid, s)
        w, h = int(tw) + 24, int(px * 1.6) + 24
        ib = imbuf.new((w, h))
        with blf.bind_imbuf(fid, ib):
            blf.color(fid, 1, 1, 1, 1)
            blf.position(fid, 12, int(px * 0.4) + 6, 0)
            blf.draw_buffer(fid, s)
        with tempfile.TemporaryDirectory() as td:
            fp = os.path.join(td, "t.png")
            imbuf.write(ib, filepath=fp)
            im = bpy.data.images.load(fp)
            a = np.array(im.pixels[:], np.float32).reshape(h, w, 4)[::-1, :, 3]
            bpy.data.images.remove(im)
        ys, xs = np.where(a > 0.02)
        return a[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    probe = draw(120.0)
    k = min(height / probe.shape[0] if height else 1e9, width / probe.shape[1] if width else 1e9)
    return draw(120.0 * k)


class Atlas:
    def __init__(self, name, w, h, paint_linear):
        self.name, self.W, self.H = name, w, h
        self.paint = np.array(to_srgb(paint_linear), np.float32)
        self.px = np.broadcast_to(self.paint, (h, w, 3)).astype(np.float32).copy()
        self.regions = {}
        self.solid = None        # UV of a plain painted patch

    def uv(self, x, y):
        return x / self.W, 1.0 - y / self.H

    def image(self):
        return packed_image(self.name, self.px)


class Region:
    """A rectangle of the atlas measured in metres on the vehicle: `a` runs left to right as you read it."""

    def __init__(self, atlas, key, x, y, w, h, a0, a1, y0, y1):
        self.at, self.x, self.y, self.w, self.h = atlas, x, y, w, h
        self.a0, self.a1, self.y0, self.y1 = a0, a1, y0, y1
        assert x + w <= atlas.W and y + h <= atlas.H, key
        atlas.regions[key] = self
        self.view = atlas.px[y:y + h, x:x + w]
        self.A = a0 + (np.arange(w) + 0.5)[None, :] / w * (a1 - a0) * np.ones((h, 1))
        self.Y = y1 - (np.arange(h) + 0.5)[:, None] / h * (y1 - y0) * np.ones((1, w))
        self.ppm = h / (y1 - y0)

    def uv(self, a, y):
        fa = min(max((a - self.a0) / (self.a1 - self.a0), 0.001), 0.999)
        fy = min(max((y - self.y0) / (self.y1 - self.y0), 0.001), 0.999)
        return self.at.uv(self.x + fa * self.w, self.y + (1 - fy) * self.h)

    def paint(self, cov, col):
        c = np.asarray(col, np.float32)
        cov = np.asarray(cov, np.float32)[..., None]
        self.view[:] = self.view * (1 - cov) + c * cov

    def sd(self, d):
        """Signed distance in metres -> anti-aliased coverage."""
        return np.clip(0.5 - d * self.ppm, 0, 1)

    def rect(self, a0, a1, y0, y1, r=0.0):
        ca, cy = (a0 + a1) / 2, (y0 + y1) / 2
        dx = np.abs(self.A - ca) - (abs(a1 - a0) / 2 - r)
        dy = np.abs(self.Y - cy) - (abs(y1 - y0) / 2 - r)
        return np.hypot(np.maximum(dx, 0), np.maximum(dy, 0)) + np.minimum(np.maximum(dx, dy), 0) - r

    def fill(self, a0, a1, y0, y1, col, r=0.0):
        self.paint(self.sd(self.rect(a0, a1, y0, y1, r)), col)

    def seam(self, a0, a1, y0, y1, r=0.03, w=0.007):
        """Panel gap: a dark line with a lit edge just inside it."""
        d = self.rect(a0, a1, y0, y1, r)
        self.paint(self.sd(np.abs(d + w) - w * 0.45) * 0.20, (1, 1, 1))
        self.paint(self.sd(np.abs(d) - w * 1.5) * 0.25, (0, 0, 0))
        self.paint(self.sd(np.abs(d) - w * 0.5) * 0.93, (0.015, 0.012, 0.014))

    def text(self, s, a, y, font, col, height=None, width=None, outline=None, shadow=None):
        m = text_mask(s, font, height * self.ppm if height else None, width * self.ppm if width else None)
        pad = int(((outline[1] if outline else 0) + (shadow[1] if shadow else 0)) * self.ppm) + 3
        m = np.pad(m, pad)
        cx = (a - self.a0) / (self.a1 - self.a0) * self.w
        cy = (self.y1 - y) * self.ppm
        x0, y0 = int(round(cx - m.shape[1] / 2)), int(round(cy - m.shape[0] / 2))
        sx, sy = max(0, -x0), max(0, -y0)
        ex, ey = min(m.shape[1], self.w - x0), min(m.shape[0], self.h - y0)
        if sx or sy or ex < m.shape[1] or ey < m.shape[0]:
            print(f"  [warn] lettering clipped: {s!r}")

        def put(mask, c):
            v = self.view[y0 + sy:y0 + ey, x0 + sx:x0 + ex]
            k = mask[sy:ey, sx:ex, None]
            c = np.asarray(c, np.float32)
            v[:] = v * (1 - k) + (c[sy:ey, sx:ex] if c.ndim == 3 else c) * k

        def grow(mask, r):
            out = mask.copy()
            for q in np.linspace(0, 2 * PI, 24, endpoint=False):
                out = np.maximum(out, np.roll(mask, (int(round(r * math.sin(q))), int(round(r * math.cos(q)))), (0, 1)))
            return out
        if shadow:
            k = int(shadow[1] * self.ppm)
            put(np.roll(grow(m, outline[1] * self.ppm) if outline else m, (k, k), (0, 1)), shadow[0])
        if outline:
            put(grow(m, outline[1] * self.ppm), outline[0])
        put(m, v8.gold_leaf(*m.shape) if isinstance(col, str) else col)

    def maltese(self, a, y, r, number, sub=True):
        """Gold-leaf Maltese cross with a dark inline and a numbered medallion (supersampled)."""
        k = 3
        n = int(r * 1.12 * self.ppm) * 2
        yy, x = (np.mgrid[0:n * k, 0:n * k] + 0.5) / (k * self.ppm) - n / (2 * self.ppm)
        px = k * self.ppm
        cross = v8.maltese_mask(x, yy, r)
        gold = v8.gold_leaf(n * k, n * k)
        red = self.at.paint * 0.62
        img, cov = np.zeros((n * k, n * k, 3)), v8.dilate(cross, r * 0.030 * px)
        img[cross] = gold[cross]
        inner = lambda q: ~v8.dilate(~cross, r * q * px)
        line = inner(0.050) & ~inner(0.078)
        img[line] = red
        rad = np.hypot(x, yy)
        for q, c in ((0.47, BLACK), (0.445, None), (0.385, WHITE), (0.360, red)):
            m = rad < r * q
            img[m] = gold[m] if c is None else c
        img, cov = v8.downsample(img, k), v8.downsample(cov[..., None].astype(float), k)
        x0 = int(round((a - self.a0) / (self.a1 - self.a0) * self.w - n / 2))
        y0 = int(round((self.y1 - y) * self.ppm - n / 2))
        v = self.view[y0:y0 + n, x0:x0 + n]
        v[:] = v * (1 - cov) + img
        self.text(number, a, y, F_SERIF, "gold", width=r * 0.50, height=r * 0.34, outline=(BLACK, r * 0.018))
        if sub:
            self.text("PF&R", a, y + r * 0.70, F_SANS, BLACK, width=r * 0.50)
            self.text("FIRE", a, y - r * 0.70, F_SANS, BLACK, width=r * 0.44)

    def star_of_life(self, a, y, r):
        x, yy = self.A - a, self.Y - y
        star = np.full_like(x, 1e9)
        for q in (0, PI / 3, -PI / 3):
            u, v = x * math.cos(q) + yy * math.sin(q), -x * math.sin(q) + yy * math.cos(q)
            star = np.minimum(star, np.maximum(np.abs(u) - r * 0.26, np.abs(v) - r))
        blue = to_srgb((0.010, 0.075, 0.42))
        self.paint(self.sd(star - r * 0.10), blue)
        self.paint(self.sd(star - r * 0.055), WHITE)
        self.paint(self.sd(star), blue)
        self.paint(self.sd(np.maximum(np.abs(x) - r * 0.038, np.abs(yy) - r * 0.80)), WHITE)
        self.paint(self.sd(np.hypot(x, yy - r * 0.80) - r * 0.065), WHITE)
        amp = r * (0.15 + 0.06 * yy / r)
        snake = np.abs(x - amp * np.sin(yy / r * 6.6)) - r * 0.042
        self.paint(self.sd(np.maximum(snake, np.abs(yy + r * 0.02) - r * 0.60)), WHITE)
        self.paint(self.sd(np.hypot(x - r * 0.13, yy - r * 0.57) - r * 0.085), WHITE)

    def chevrons(self, d, stripe, c0, c1, sheet=True):
        """45 degree chevrons falling away from the centreline, limited to coverage of `d`."""
        ph = ((self.Y - np.abs(self.A)) / (stripe * math.sqrt(2.0))) % 2.0
        e = self.ppm * stripe * math.sqrt(2.0)
        k = np.clip((0.5 - np.abs(ph - 0.5)) * e + 0.5, 0, 1)[..., None]
        col = np.array(c0) * k + np.array(c1) * (1 - k)
        if sheet:
            p = 0.022
            u = np.abs(((self.A + self.Y) / p) % 1.0 - 0.5)
            v = np.abs(((self.A - self.Y) / p) % 1.0 - 0.5)
            col = col * np.where((u < 0.06) | (v < 0.06), 0.93, 1.0)[..., None]
        self.paint(self.sd(d), col)

    def plate(self, number):
        """Oregon publicly-owned 'E' plate filling the whole region."""
        W, H = self.a1 - self.a0, self.y1 - self.y0
        g = np.clip((self.Y - self.y0) / H, 0, 1)[..., None]
        self.view[:] = np.array([0.95, 0.78, 0.22]) * (1 - g) + np.array([0.98, 0.90, 0.56]) * g
        ca, cy = (self.a0 + self.a1) / 2, (self.y0 + self.y1) / 2
        navy = (0.05, 0.10, 0.30)
        self.paint(self.sd(np.abs(self.rect(self.a0, self.a1, self.y0, self.y1, 0.012) + 0.005) - 0.0016), navy)
        self.text("OREGON", ca, cy + H * 0.33, F_BLACK, navy, height=H * 0.13)
        self.text(number, ca, cy - H * 0.02, F_NARROW, navy, height=H * 0.40)
        self.text("PUBLICLY OWNED", ca, cy - H * 0.36, F_SANS, navy, height=H * 0.085)
        for s in (-1, 1):
            for t in (-1, 1):
                self.paint(self.sd(np.hypot(self.A - ca - s * W * 0.40, self.Y - cy - t * H * 0.36) - 0.0045), (0.25, 0.25, 0.27))


# =============================================================================
# MATERIALS
# =============================================================================

#                  linear colour           metal rough  extras
VEHICLE_MATS = {
    "BodyPaint":     (None,                  0.0, 0.20, {"coat": 1.0, "tex": "paint"}),
    "GlassTinted":   ((0.010, 0.016, 0.020), 0.0, 0.03, {"alpha": 0.52}),
    "TireRubber":    ((0.020, 0.020, 0.022), 0.0, 0.84, {"tex": "tread"}),
    "WheelAlloy":    ((0.66, 0.67, 0.69),    1.0, 0.24, {}),
    "ChromeTrim":    ((0.80, 0.81, 0.83),    1.0, 0.08, {}),
    "DiamondPlate":  ((0.70, 0.71, 0.73),    1.0, 0.34, {"tex": "diamond"}),
    "BodyCladding":  ((0.018, 0.019, 0.021), 0.0, 0.48, {}),
    "InteriorDark":  ((0.012, 0.012, 0.014), 0.0, 0.85, {}),
    "InteriorTrim":  ((0.13, 0.135, 0.145),   0.0, 0.66, {}),
    "HeadlightGlow": ((0.90, 0.94, 1.00),    0.0, 0.06, {"emit": (1.0, 0.96, 0.90), "k": 1.5}),
    "TaillightRed":  ((0.50, 0.008, 0.008),  0.0, 0.08, {"emit": (0.90, 0.02, 0.01), "k": 1.4, "coat": 1.0}),
    "AmberMarker":   ((0.90, 0.30, 0.010),   0.0, 0.10, {"emit": (1.0, 0.42, 0.02), "k": 1.0, "coat": 1.0}),
    "LightbarRed":   ((0.70, 0.010, 0.012),  0.0, 0.07, {"emit": (1.0, 0.03, 0.02), "k": 1.3, "coat": 1.0}),
    "LightbarWhite": ((0.86, 0.90, 0.96),    0.0, 0.07, {"emit": (0.95, 0.97, 1.0), "k": 1.0, "coat": 1.0}),
}


def bsdf_material(name, col, metal, rough, ex, images):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    b = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(b.outputs["BSDF"], out.inputs["Surface"])
    b.inputs["Metallic"].default_value = metal
    b.inputs["Roughness"].default_value = rough
    if "coat" in ex:
        b.inputs["Coat Weight"].default_value = ex["coat"]
        b.inputs["Coat Roughness"].default_value = 0.03

    def tex(img):
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = img
        return t
    kind = ex.get("tex")
    if kind in ("tread", "diamond"):
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nt.links.new(tex(images[kind]).outputs["Color"], nm.inputs["Color"])
        nt.links.new(nm.outputs["Normal"], b.inputs["Normal"])
    if kind == "diamond":
        sep = nt.nodes.new("ShaderNodeSeparateColor")
        nt.links.new(tex(images["diamond_orm"]).outputs["Color"], sep.inputs["Color"])
        nt.links.new(sep.outputs["Green"], b.inputs["Roughness"])
        nt.links.new(sep.outputs["Blue"], b.inputs["Metallic"])
    if kind and kind in images and kind not in ("tread", "diamond"):
        nt.links.new(tex(images[kind]).outputs["Color"], b.inputs["Base Color"])
    else:
        b.inputs["Base Color"].default_value = (*col, 1.0)
    if "emit" in ex:
        b.inputs["Emission Color"].default_value = (*ex["emit"], 1.0)
        b.inputs["Emission Strength"].default_value = ex["k"]
    if "alpha" in ex:
        b.inputs["Alpha"].default_value = ex["alpha"]
        m.surface_render_method = "BLENDED"
    return m


# =============================================================================
# SCULPT TOOLKIT
# =============================================================================

def round_poly(pts, r, n=4):
    """Fillet every corner of a polygon. `r` may be one radius or one per corner."""
    P = [Vector(p) for p in pts]
    out = []
    for i, p in enumerate(P):
        rad = r[i] if isinstance(r, (list, tuple)) else r
        u, w = P[i - 1] - p, P[(i + 1) % len(P)] - p
        lu, lw = u.length, w.length
        u, w = u / lu, w / lw
        ang = math.acos(max(-1.0, min(1.0, u.dot(w))))
        if rad <= 0 or ang > PI - 0.05:
            out.append(p)
            continue
        cut = min(rad / math.tan(ang / 2), lu * 0.48, lw * 0.48)
        a, c = p + u * cut, p + w * cut
        for k in range(n + 1):
            t = k / n
            out.append(a * (1 - t) ** 2 + p * 2 * t * (1 - t) + c * t * t)
    return out


def offset_poly(pts, d):
    """Grow (d > 0) or shrink a polygon by mitred offset, whatever its winding."""
    P = [Vector(p) for p in pts]
    n = len(P)
    area = sum(P[i].x * P[(i + 1) % n].y - P[(i + 1) % n].x * P[i].y for i in range(n))
    s = 1.0 if area > 0 else -1.0
    out = []
    for i in range(n):
        e0, e1 = (P[i] - P[i - 1]).normalized(), (P[(i + 1) % n] - P[i]).normalized()
        n0, n1 = Vector((e0.y, -e0.x)) * s, Vector((e1.y, -e1.x)) * s
        m = n0 + n1
        m = m / max(m.length_squared, 1e-6) * 2.0
        if m.length > 2.5:
            m = m.normalized() * 2.5
        out.append(P[i] + m * d)
    return out


class Sculpt(v8.Builder):
    """V8 builder plus panels with openings, chamfered slabs and atlas-projected paint."""

    def box(self, c, s, mat, rot=None, bevel=0.006, uv_scale=None, segs=1):
        tmp = bmesh.new()
        bmesh.ops.create_cube(tmp, size=1.0)
        for v in tmp.verts:
            v.co = Vector((v.co.x * s[0], v.co.y * s[1], v.co.z * s[2]))
        bevel = min(bevel, min(s) * 0.45)
        if bevel > 0:
            bmesh.ops.bevel(tmp, geom=tmp.edges[:], offset=bevel, segments=segs, profile=0.5, affect="EDGES")
        if uv_scale is None:
            uv_scale = DIAMOND_UV if mat in ("DiamondPlate", "diamond") else 1.0
        with self.at(T(*c) @ (rot or Matrix.Identity(4))):
            self._merge(tmp, mat, uv_scale)

    def __init__(self, name):
        super().__init__(name)
        self.fixed = set()      # verts kept apart when welding, so panels keep crisp edges
        self.keep = []          # faces that already carry atlas UVs

    def _toward(self, f, want):
        f.normal_update()
        if f.normal.dot((G2B @ self.M).to_3x3() @ Vector(want)) < 0:
            f.normal_flip()

    def grid(self, pts, mat, facing, uvs=None, cell_mat=None):
        """Open quad grid. `facing` is a direction or a function of the face centre (authoring space)."""
        vs = [[self._v(p) for p in r] for r in pts]
        for i in range(len(pts) - 1):
            for j in range(len(pts[0]) - 1):
                q = (vs[i][j], vs[i][j + 1], vs[i + 1][j + 1], vs[i + 1][j])
                key = cell_mat(i, j) if cell_mat else mat
                uv = (uvs[i][j], uvs[i][j + 1], uvs[i + 1][j + 1], uvs[i + 1][j]) if uvs else None
                f = self._face(q, self._mi(key), uv)
                c = (Vector(pts[i][j]) + Vector(pts[i + 1][j + 1])) * 0.5
                self._toward(f, facing(c) if callable(facing) else facing)

    def panel(self, outer, holes, f, mat, facing, front=0.0, back=-0.02, chamfer=0.004,
              rim=False, hole_mat=None, uv_scale=None):
        """Flat-ish panel with openings. f(a, b, off) -> point, `off` measured along `facing`.
        Openings get a chamfer and a return wall; `rim` does the same for the outside edge."""
        loops = [offset_poly(outer, -chamfer) if rim else [Vector(p) for p in outer]]
        loops += [offset_poly(h, chamfer) for h in holes]
        mi = self._mi(mat)
        flat = [p for lp in loops for p in lp]
        vs = [self._v(f(p.x, p.y, front)) for p in flat]
        self.fixed.update(vs)
        k = uv_scale or (DIAMOND_UV if mat in ("DiamondPlate", "diamond") else 1.0)
        for t in tessellate_polygon([[Vector((p.x, p.y, 0)) for p in lp] for lp in loops]):
            try:
                fc = self._face([vs[i] for i in t], mi, [(flat[i].x * k, flat[i].y * k) for i in t])
            except ValueError:
                continue
            self._toward(fc, facing)
        edges = ([(outer, loops[0], 1.0, mat)] if rim else []) + \
                [(h, lp, -1.0, hole_mat or mat) for h, lp in zip(holes, loops[1:])]
        for lip, face_loop, sgn, m in edges:
            c = sum((Vector(p) for p in lip), Vector((0, 0))) / len(lip)
            mid = Vector(f(c.x, c.y, 0.0))
            rows = [[f(p.x, p.y, front) for p in face_loop], [f(p[0], p[1], front - chamfer) for p in lip],
                    [f(p[0], p[1], back) for p in lip]]
            rows = [r + [r[0]] for r in rows]
            self.grid(rows, m, lambda q, mid=mid, sgn=sgn: (q - mid) * sgn)

    def sheet(self, poly, f, mat, facing):
        """Single tessellated polygon, used for glass."""
        vs = [self._v(f(p[0], p[1], 0.0)) for p in poly]
        for t in tessellate_polygon([[Vector((p[0], p[1], 0)) for p in poly]]):
            self._toward(self._face([vs[i] for i in t], self._mi(mat)), facing)

    def finish_object(self, mats, weld=True):
        bm = self.bm
        if weld:
            bmesh.ops.remove_doubles(bm, verts=[v for v in bm.verts if v not in self.fixed], dist=2e-5)
        bmesh.ops.dissolve_degenerate(bm, edges=bm.edges[:], dist=1e-6)
        bm.normal_update()
        for e in bm.edges:
            if len(e.link_faces) == 2 and e.calc_face_angle(0.0) > v8.SHARP_ANGLE:
                e.smooth = False
        me = bpy.data.meshes.new(self.name)
        bm.to_mesh(me)
        bm.free()
        for k in self.mats:
            me.materials.append(mats[k])
        ob = bpy.data.objects.new(self.name, me)
        bpy.context.scene.collection.objects.link(ob)
        wn = ob.modifiers.new("WeightedNormal", "WEIGHTED_NORMAL")
        wn.keep_sharp = True
        wn.weight = 50
        return ob

    def decal(self, atlas, key, quad, facing):
        """Quad (lower-left, lower-right, upper-right, upper-left as read) showing one whole atlas region."""
        r = atlas.regions[key]
        uv = [r.uv(a, y) for a, y in ((r.a0, r.y0), (r.a1, r.y0), (r.a1, r.y1), (r.a0, r.y1))]
        f = self._face([self._v(p) for p in quad], self._mi("BodyPaint"), uv)
        self._toward(f, facing)
        self.keep.append(f)

    def decal_disc(self, atlas, key, cx, cy, z, face, rx, ry, span):
        """Elliptical badge facing +-Z; `span` is how many metres of the region the full width covers."""
        r = atlas.regions[key]
        k = span / (2 * rx)
        P = [(rx * math.cos(q), ry * math.sin(q)) for q in np.linspace(0, 2 * PI, 28, endpoint=False)]
        sgn = 1 if r.a1 > r.a0 else -1
        f = self._face([self._v((cx + face * x, cy + y, z)) for x, y in P], self._mi("BodyPaint"), [r.uv(sgn * x * k, y * k) for x, y in P])
        self._toward(f, (0, 0, face))
        self.keep.append(f)

    def project_paint(self, atlas, classify):
        """UV every BodyPaint face into the atlas. classify(centre, normal) -> (region, fn(point) -> (a, y)) or None."""
        inv = G2B.inverted()
        mi = self._mi("BodyPaint")
        keep = set(self.keep)
        self.bm.normal_update()
        for f in self.bm.faces:
            if f.material_index != mi or f in keep:
                continue
            hit = classify(inv @ f.calc_center_median(), inv.to_3x3() @ f.normal)
            for lp in f.loops:
                if hit:
                    lp[self.uv].uv = atlas.regions[hit[0]].uv(*hit[1](inv @ lp.vert.co))
                else:
                    lp[self.uv].uv = atlas.solid


def export(ob, path):
    bpy.ops.object.select_all(action="DESELECT")
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.export_scene.gltf(filepath=str(path), export_format="GLB", use_selection=True, export_apply=True,
                              export_yup=True, export_materials="EXPORT", export_animations=False)


# =============================================================================
# SHARED VEHICLE PARTS
# =============================================================================

def wheel(b, x, z, side, r, width, rim_r, style, dual=False):
    """Tyre with moulded grooves and tread normal map, brake rotor and caliper, and a modelled alloy rim."""
    o = Vector((x, r, z))
    ax = Vector((side, 0, 0))
    hw = width / 2

    def tyre(cx):
        prof = [(rim_r - 0.006, -0.80), (rim_r + 0.012, -0.93), (lerp(rim_r, r, 0.45), -1.00), (lerp(rim_r, r, 0.82), -0.965),
                (r - 0.010, -0.85), (r, -0.76)]
        for g in (-0.40, 0.0, 0.40):
            prof += [(r, g - 0.085), (r - 0.011, g - 0.055), (r - 0.011, g + 0.055), (r, g + 0.085)]
        prof += [(r, 0.76), (r - 0.010, 0.85), (lerp(rim_r, r, 0.82), 0.965), (lerp(rim_r, r, 0.45), 1.00),
                 (rim_r + 0.012, 0.93), (rim_r - 0.006, 0.80)]
        n = 44
        rows, uvs = [], []
        for rad, h in prof:
            # Offset by half a step so a vertex, not a flat, meets the road at exactly Y = 0
            rows.append([Vector((cx + side * h * hw, r - rad * math.cos(2 * PI * j / n), z + rad * math.sin(2 * PI * j / n)))
                         for j in range(n + 1)])
            tread = rad >= lerp(rim_r, r, 0.82) - 1e-6       # the lugs wrap over the shoulder
            v = 0.26 + 0.73 * (h / 0.965 * 0.5 + 0.5) if tread else 0.06
            uvs.append([(j / n * 16.0, v) for j in range(n + 1)])
        b.grid(rows, "TireRubber", lambda c, cx=cx: Vector(((c.x - cx) * 1.2, c.y - r, c.z - z)), uvs)
    tyre(x)
    if dual:
        tyre(x - side * (width + 0.028))

    # Barrel, rolled lip, brake rotor, caliper
    b.lathe([(rim_r * 0.90, -hw * 0.75), (rim_r * 0.90, hw * 0.35), (rim_r * 0.96, hw * 0.80), (rim_r + 0.006, hw * 0.90),
             (rim_r + 0.008, hw * 0.97), (rim_r - 0.008, hw * 0.99), (rim_r * 0.93, hw * 0.88), (rim_r * 0.87, hw * 0.34), (rim_r * 0.87, -hw * 0.75)],
            o, ax, "WheelAlloy", segs=40, cap=False)
    b.lathe([(rim_r * 0.30, -0.030), (rim_r * 0.80, -0.030), (rim_r * 0.80, -0.004), (rim_r * 0.30, -0.004)], o, ax, "WheelAlloy", segs=32)
    b.box(o + Vector((side * -0.016, rim_r * 0.50, -rim_r * 0.42)), (0.070, 0.115, 0.095), "InteriorTrim", R(45, 0, 0), 0.012)
    b.lathe([(rim_r * 0.88, -hw * 0.5), (0.001, -hw * 0.5)], o, ax, "InteriorDark", segs=24, cap=False)

    if style == "spoke8":       # Super Duty split-spoke alloy
        face = hw * 0.62
        for k in range(8):
            q = 2 * PI * (k + 0.5) / 8
            d = Vector((0, math.cos(q), math.sin(q)))
            tn = Vector((0, -math.sin(q), math.cos(q)))
            rows = []
            for rad, wd, h, th in ((0.34, 0.095, face * 0.95, 0.05), (0.52, 0.072, face * 1.16, 0.05), (0.74, 0.076, face * 1.22, 0.05), (0.92, 0.105, face * 1.10, 0.05)):
                p = o + d * (rad * rim_r)
                w = wd * rim_r / 0.24 * 0.62
                rows.append([p + tn * (-w) + ax * (h - th), p + tn * (-w) + ax * (h - 0.010), p + tn * (-w * 0.62) + ax * h,
                             p + tn * (-w * 0.16) + ax * h, p + ax * (h - 0.008), p + tn * (w * 0.16) + ax * h,
                             p + tn * (w * 0.62) + ax * h, p + tn * w + ax * (h - 0.010), p + tn * w + ax * (h - th)])
            b.grid(rows, "WheelAlloy", lambda c, p=o + d * rim_r * 0.6, h=face: c - p - ax * (h - 0.06))
        b.lathe([(rim_r * 0.44, face - 0.05), (rim_r * 0.44, face - 0.006), (rim_r * 0.40, face + 0.004), (rim_r * 0.24, face + 0.004)],
                o, ax, "WheelAlloy", segs=32)
        lug_r, lug_h, lugs, cap_h = rim_r * 0.33, face + 0.002, 8, face + 0.048
    else:                       # Forged 8-hand-hole commercial disc (dished in at the duals)
        face = hw * (0.10 if dual else 0.80)
        circ = lambda rad, n, cx=0.0, cy=0.0: [Vector((cx + rad * math.cos(2 * PI * i / n), cy + rad * math.sin(2 * PI * i / n))) for i in range(n)]
        holes = [circ(rim_r * 0.115, 12, rim_r * 0.70 * math.cos(q), rim_r * 0.70 * math.sin(q)) for q in (2 * PI * (k + 0.5) / 8 for k in range(8))]
        f = lambda p, q, off: o + Vector((side * (face + off), p, q))
        b.panel(circ(rim_r * 0.90, 40), holes, f, "WheelAlloy", ax, 0.0, -0.030, 0.004)
        b.lathe([(rim_r * 0.90, face), (rim_r * 0.94, face + 0.010)], o, ax, "WheelAlloy", segs=40, cap=False)
        b.lathe([(rim_r * 0.50, face), (rim_r * 0.47, face + 0.012), (rim_r * 0.36, face + 0.014)], o, ax, "WheelAlloy", segs=32)
        lug_r, lug_h, lugs, cap_h = rim_r * 0.40, face + 0.012, 8, face + (0.085 if dual else 0.050)
    b.lathe([(rim_r * 0.235, lug_h - 0.01), (rim_r * 0.235, cap_h - 0.012), (rim_r * 0.20, cap_h), (0.001, cap_h + 0.003)],
            o, ax, "ChromeTrim", segs=24)
    for k in range(lugs):
        q = 2 * PI * k / lugs
        p = o + Vector((0, math.cos(q), math.sin(q))) * lug_r
        b.lathe([(0.0125, lug_h - 0.004), (0.0125, lug_h + 0.014), (0.007, lug_h + 0.022)], p, ax, "ChromeTrim", segs=6)


def wheel_well(b, side, z, yc, rad, x_in, x_out, y_max=9.0):
    """Dark liner seen through the arch, plus its inner wall."""
    q = np.linspace(0, PI, 15)
    arc = [(z + rad * math.cos(a), min(yc + rad * math.sin(a), y_max)) for a in q]
    low = 0.30
    arc = [(arc[0][0], low)] + arc + [(arc[-1][0], low)]
    b.grid([[(side * x, y, zz) for zz, y in arc] for x in (x_in, x_out)], "InteriorDark", lambda c: Vector((0, yc - c.y, z - c.z)))
    b.grid([[(side * x_in, y, zz) for zz, y in arc], [(side * x_in, low, zz) for zz, y in arc]], "InteriorDark", (side, 0, 0))


def lamp_bar(b, c, w, cells, h=0.085, d=0.30, mount_y=None):
    """Low-profile Freedom-style LED bar: black base, individual bevelled lenses, lens dividers and top spine."""
    x0, y, z = c
    b.box((x0, y, z), (w, 0.026, d), "BodyCladding", bevel=0.008)
    cell = (w - 0.02) / len(cells)
    for i, m in enumerate(cells):
        x = x0 - w / 2 + 0.01 + cell * (i + 0.5)
        b.box((x, y + 0.013 + (h - 0.013) / 2, z), (cell - 0.008, h - 0.014, d - 0.020), m, bevel=0.020, segs=2)
        for s in (-1, 1):      # chromed LED reflector behind each lens face
            b.box((x, y + 0.045, z + s * (d / 2 - 0.0105)), (cell - 0.045, 0.026, 0.006), "ChromeTrim", bevel=0.002)
    b.box((x0, y + h, z), (w - 0.03, 0.012, d * 0.46), "BodyCladding", bevel=0.004)
    for s in (-1, 1):
        b.box((x0 + s * (w / 2 - 0.004), y + h * 0.48, z), (0.018, h * 0.92, d - 0.02), "BodyCladding", bevel=0.006)
        if mount_y is not None:
            b.box((x0 + s * w * 0.40, (mount_y + y) / 2, z), (0.07, y - mount_y + 0.02, 0.15), "BodyCladding", bevel=0.006)


def led_pod(b, c, s, mat, facing, bezel="ChromeTrim"):
    """Surface-mounted warning or scene light: bezel, lens and two optic ribs."""
    c, f = Vector(c), Vector(facing)
    along = Vector((0, 0, 1)) if abs(f.x) > 0.5 else Vector((1, 0, 0))

    def size(w, h, d):
        return tuple(abs(along[i]) * w + abs(f[i]) * d + (h if i == 1 else 0) for i in range(3))
    b.box(c, size(s[0], s[1], 0.022), bezel, bevel=0.006)
    b.box(c + f * 0.012, size(s[0] - 0.024, s[1] - 0.022, 0.022), mat, bevel=0.007)
    for k in (-1, 1):
        b.box(c + f * 0.0225 + along * k * s[0] * 0.16, size(0.004, s[1] - 0.040, 0.004), bezel, bevel=0)


class Cab:
    """Parametric conventional cab: sculpted sides with flared arches, crowned hood, greenhouse and interior."""

    def __init__(self, **kw):
        self.__dict__.update(kw)

    # -- outer skin -------------------------------------------------------------------
    def y_top(self, z):
        y = float(np.interp(z, *self.shoulder))
        t = min(max((self.z_roll - z) / (self.z_roll - self.z_nose), 0.0), 1.0)
        return y - self.roll_drop * (1.0 - math.sqrt(max(1.0 - t * t, 0.0)))

    def x_side(self, y, z):
        x = float(np.interp(y, *self.profile))
        t = max((self.z_taper - z) / (self.z_taper - self.z_nose), 0.0)
        x -= self.taper * t * t
        for za in self.axles:
            d = math.hypot(z - za, y - self.arch_y) - self.arch_r
            x += self.flare * (1.0 - float(smooth(0.045, self.ring, d)))
        return x

    def rows(self, z, y0):
        yc = min(self.crease, self.y_top(z) - 0.05)
        low = [y0 + (yc - y0) * f for f in (0.0, 0.14, 0.32, 0.52, 0.72, 0.88, 1.0)]
        return low + [yc + (self.y_top(z) - yc) * f for f in (0.10, 0.25, 0.50, 0.78, 1.0)]

    def side(self, b, s):
        """Body side as one continuous surface, polar around each wheel arch. Returns its column stations."""
        R0, ring, ya = self.arch_r, self.arch_r + self.ring, self.arch_y
        stations = []
        facing = (s, 0, 0)

        def plain(z0, z1, n):
            zs = [lerp(z0, z1, i / n) for i in range(n + 1)]
            if z0 == self.z_nose:       # follow the hood through its roll-over
                zs = sorted(set([z for z in zs if z > self.z_roll + 0.02 or z == z0] +
                                [lerp(z0, self.z_roll, q) for q in (0.04, 0.12, 0.24, 0.42, 0.66, 1.0)]))
            stations.extend(zs)
            cols = [[(s * self.x_side(y, z), y, z) for y in self.rows(z, ya)] for z in zs]
            b.grid(cols, "BodyPaint", facing)
            # Rocker tuck-under
            b.grid([[c[0] for c in cols], [(s * (abs(c[0][0]) - 0.030), ya - 0.035, c[0][2]) for c in cols],
                    [(s * (abs(c[0][0]) - 0.12), ya - 0.045, c[0][2]) for c in cols]], "BodyCladding", (s * 0.6, -1, 0))

        def arch(za):
            cols = []
            for i in range(21):
                q = PI * (1 - i / 20)
                cq, sq = math.cos(q), math.sin(q)
                col = []
                for rad, tuck in ((R0 - 0.004, 0.045), (R0 - 0.004, 0.006), (R0 + 0.006, 0.0), (R0 + 0.045, 0.0)):
                    y, z = ya + rad * sq, za + rad * cq
                    col.append((s * (self.x_side(ya + max(rad, R0) * sq, za + max(rad, R0) * cq) - tuck), y, z))
                z = za + ring * cq
                stations.append(z)
                col += [(s * self.x_side(y, z), y, z) for y in self.rows(z, ya + ring * sq)]
                cols.append(col)
            b.grid(cols, "BodyPaint", facing, cell_mat=lambda i, j: self.flare_mat if j < 3 else "BodyPaint")
        z = self.z_nose
        for za in self.axles:
            plain(z, za - ring, max(3, int((za - ring - z) / 0.12)))
            arch(za)
            z = za + ring
        if self.z_end > z + 0.01:
            plain(z, self.z_end, max(2, int((self.z_end - z) / 0.25)))
        return sorted({round(z, 6) for z in stations})

    F = (0.0, 0.14, 0.28, 0.38, 0.45, 0.52, 0.60, 0.72, 0.84, 0.92, 0.96, 0.985, 1.0)

    def hood_point(self, f, z):
        xs, yt = self.x_side(self.y_top(z), z), self.y_top(z)
        a = abs(f)
        y = yt + self.crown * (1.0 - a ** 4) ** 0.25
        fade = float(smooth(self.z_nose + 0.02, self.z_nose + 0.30, z))
        y += self.dome * (1.0 - float(smooth(0.40, 0.55, a))) * (0.35 + 0.65 * fade)
        return (f * xs, y, z)

    def hood(self, b, stations):
        zs = [z for z in stations if z < self.z_cowl - 0.03]
        zs.append(self.z_cowl)
        zs = sorted({round(z, 5) for z in zs})
        fs = [-f for f in self.F[:0:-1]] + list(self.F)
        b.grid([[self.hood_point(f, z) for f in fs] for z in zs], "BodyPaint", (0, 1, -0.2))
        # Hood shut line, a hair above the sheet metal
        for s in (-1, 1):
            line = []
            for z in zs:
                p, q = Vector(self.hood_point(s * 0.885, z)), Vector(self.hood_point(s * 0.895, z))
                line.append((p + Vector((0, 0.0016, 0)), q + Vector((0, 0.0016, 0))))
            b.grid([[a for a, _ in line], [c for _, c in line]], "InteriorDark", (0, 1, 0))
        # Cowl between hood and windshield
        rear = []
        for f in fs:
            a, s = abs(f), (1 if f >= 0 else -1)
            if a <= 0.96:
                rear.append(self.ws(f / 0.96, 0.0))
            elif a < 1.0:
                rear.append(tuple((Vector(self.ws(s, 0)) + Vector(self.g_front(s, 0))) * 0.5 + Vector((0, 0.002, 0))))
            else:
                rear.append(self.g_front(s, 0))
        b.grid([[self.hood_point(f, self.z_cowl) for f in fs], [(p[0], p[1] - 0.006, p[2]) for p in rear]], "BodyCladding", (0, 1, 0))

    # -- greenhouse ---------------------------------------------------------------------
    def ws(self, u, v):
        """Windshield surface, u -1..1 across, v 0..1 up."""
        return (u * lerp(self.ws_x[0], self.ws_x[1], v),
                lerp(self.ws_y[0] - 0.035 * u * u, self.ws_y[1], v) ,
                lerp(self.ws_z[0], self.ws_z[1], v) + self.ws_bow * u * u - 0.018 * math.sin(PI * v))

    def g_x(self, y):
        t = (y - self.belt) / (self.top - self.belt)
        return lerp(self.x_side(self.belt, self.g_z[0]), self.top_x, t)

    def g_front(self, s, v):
        y = lerp(self.belt, self.top, v)
        return (s * self.g_x(y), y, lerp(self.g_z[0], self.g_z[1], v))

    def greenhouse(self, b):
        us = (-1, -0.955, -0.75, -0.5, -0.25, 0, 0.25, 0.5, 0.75, 0.955, 1)
        vs = (0, 0.06, 0.28, 0.5, 0.72, 0.93, 1)
        b.grid([[self.ws(u, v) for u in us] for v in vs], "GlassTinted", (0, 0.6, -1),
               cell_mat=lambda i, j: "BodyCladding" if i in (0, 5) or j in (0, 9) else "GlassTinted")
        for s in (-1, 1):
            # A-pillar, crowned between glass edge and door frame
            rows = []
            for v in np.linspace(0, 1, 7):
                p, q = Vector(self.ws(s, v)), Vector(self.g_front(s, v))
                out = Vector((s * 0.75, 0.25, -0.6)).normalized() * math.sqrt(math.sin(PI * min(max(v, 0.0), 1.0)) + 1e-9)
                rows.append([p, p.lerp(q, 0.12) + out * 0.010, p.lerp(q, 0.5) + out * 0.017, p.lerp(q, 0.88) + out * 0.008, q])
            b.grid(rows, "BodyPaint", (s, 0.3, -1))
            f = lambda z, y, off, s=s: (s * (self.g_x(y) + off), y, z)
            outer = [(self.g_z[0], self.belt), (self.g_z[1], self.top), (self.g_z[3], self.top), (self.g_z[2], self.belt)]
            b.panel(outer, self.windows, f, "BodyPaint", (s, 0, 0), 0.0, -0.022, 0.005, hole_mat="BodyCladding")
            b.panel(offset_poly(outer, -0.022), self.windows, lambda z, y, off, s=s: (s * (self.g_x(y) - 0.045 + off), y, z), "InteriorDark", (-s, 0, 0), 0.0, 0.022, 0.0)
            for w in self.windows:
                b.sheet(offset_poly(w, 0.004), lambda z, y, off, s=s: (s * (self.g_x(y) - 0.012), y, z), "GlassTinted", (s, 0, 0))
            # Belt moulding and drip rail
            b.sweep([(s * (self.g_x(self.belt) + 0.003), self.belt + 0.006, z) for z in np.linspace(self.g_z[0] + 0.02, self.g_z[2] - 0.01, 6)],
                    0.007, "BodyCladding", ry=0.009, up=(0, 1, 0), rect=True)
        self.roof(b)

    def roof(self, b):
        ring = [self.ws(u, 1.0) for u in np.linspace(-1, 1, 13)]
        zs = [lerp(self.g_z[1], self.g_z[3], t) for t in np.linspace(0, 1, 7)]
        ring += [(self.top_x, self.top, z) for z in zs]
        ring += [(self.top_x * k, self.top, self.g_z[3] + 0.012) for k in (0.5, 0.0, -0.5)]
        ring += [(-self.top_x, self.top, z) for z in reversed(zs)]
        zc = (self.g_z[1] + self.g_z[3]) / 2
        zl = (self.g_z[3] - self.g_z[1]) / 2
        rows = []
        for inset, up in ((0, 0), (0.006, 0.022), (0.022, 0.042), (0.055, 0.058), (0.13, 0.070), (0.30, 0.078), (self.top_x * 0.97, 0.082)):
            rows.append([(x * (1 - inset / self.top_x), y + up * self.roof_h, zc + (z - zc) * (1 - min(inset / zl, 0.97))) for x, y, z in ring])
        rows = [r + [r[0]] for r in rows]
        b.grid(rows, "BodyPaint", lambda c: (c.x * 0.3, 1.0, (c.z - zc) * 0.3))
        b.grid([[(-self.top_x + 0.03, self.top - 0.012, z), (self.top_x - 0.03, self.top - 0.012, z)] for z in (self.ws_z[1] + 0.06, self.g_z[3])],
               "InteriorTrim", (0, -1, 0))

    # -- interior --------------------------------------------------------------------------
    def interior(self, b, atlas, rows_of_seats):
        xi = self.x_side(self.belt, self.g_z[0]) - 0.06
        fl, z0, z1 = self.floor, self.ws_z[0] + 0.03, self.g_z[3] - 0.02
        b.grid([[(-xi, fl, z0), (xi, fl, z0)], [(-xi, fl, z1), (xi, fl, z1)]], "InteriorDark", (0, 1, 0))
        for z, f in ((z0, 1), (z1, -1)):
            top = self.belt + 0.02 if f > 0 else self.top - 0.01
            xt = xi if f > 0 else self.top_x - 0.055       # follow the tumblehome, inside the glass
            b.grid([[(-xi, fl, z), (xi, fl, z)], [(-xi, self.belt, z), (xi, self.belt, z)], [(-xt, top, z), (xt, top, z)]], "InteriorDark", (0, 0, f))
        for s in (-1, 1):
            b.grid([[(s * xi, fl, z0), (s * xi, fl, z1)], [(s * xi, self.belt + 0.01, z0), (s * xi, self.belt + 0.01, z1)]], "InteriorTrim", (-s, 0, 0))
        # Dash: crowned pad swept across the cab, binnacle, vents, screen
        db, zd = self.belt, self.ws_z[0]
        prof = [(0.02, -0.26), (0.05, -0.02), (0.20, 0.012), (0.34, 0.020), (0.41, -0.010), (0.43, -0.09), (0.38, -0.22), (0.30, -0.34)]
        b.grid([[(x, db + dy, zd + dz + 0.05 * (x / xi) ** 2) for dz, dy in prof] for x in np.linspace(-xi, xi, 9)], "InteriorDark", (0, 1, 0.7))
        dx = -0.42 * self.top_x / 0.80
        b.box((dx, db + 0.030, zd + 0.33), (0.36, 0.075, 0.16), "InteriorDark", bevel=0.022)
        b.decal(atlas, "GAUGE", [(dx - 0.15, db + 0.004, zd + 0.4105), (dx + 0.15, db + 0.004, zd + 0.4105), (dx + 0.15, db + 0.058, zd + 0.4105), (dx - 0.15, db + 0.058, zd + 0.4105)], (0, 0, 1))
        b.box((0.02, db - 0.050, zd + 0.445), (0.27, 0.16, 0.022), "InteriorTrim", R(-10, 0, 0), 0.008)
        # Steering wheel on its column
        with b.at(T(dx, db - 0.01, zd + 0.53) @ R(-28, 0, 0)):
            b.sweep([(0.180 * math.cos(q), 0.180 * math.sin(q), 0) for q in np.linspace(0, 2 * PI, 28, endpoint=False)], 0.0145, "InteriorTrim", segs=8, loop=True)
            b.box((0, 0, -0.012), (0.13, 0.095, 0.035), "InteriorTrim", bevel=0.014)
            for q in (0, 180, 270):
                with b.at(R(0, 0, q)):
                    b.box((0.115, 0, -0.010), (0.12, 0.030, 0.014), "InteriorTrim", bevel=0.005)
            b.lathe([(0.035, -0.02), (0.045, -0.20)], (0, 0, 0), (0, 0, 1), "InteriorDark", segs=12)
        # Console with MDT laptop, radio head and mic
        zc = zd + 0.72
        b.box((0, fl + 0.18, zc), (0.27, 0.36, 0.62), "InteriorDark", bevel=0.02)
        with b.at(T(0.10, fl + 0.46, zc - 0.10) @ R(0, -22, 0)):
            b.box((0, 0, 0), (0.30, 0.022, 0.22), "InteriorTrim", bevel=0.005)
            b.box((0, 0.115, -0.125), (0.30, 0.215, 0.014), "InteriorTrim", R(-14, 0, 0), 0.005)
            with b.at(T(0, 0.115, -0.125) @ R(-14, 0, 0)):
                b.decal(atlas, "MDT", [(-0.135, -0.095, 0.0085), (0.135, -0.095, 0.0085), (0.135, 0.095, 0.0085), (-0.135, 0.095, 0.0085)], (0, 0, 1))
        b.box((-0.05, fl + 0.38, zc + 0.16), (0.18, 0.055, 0.16), "InteriorTrim", bevel=0.008)
        # Rear-view mirror
        b.box((0, self.top - 0.10, self.ws_z[1] - 0.04), (0.22, 0.060, 0.028), "InteriorDark", bevel=0.010)
        for z, seats in rows_of_seats:
            for x, w in seats:
                b.box((x, fl + 0.32, z), (w, 0.15, 0.48), "InteriorTrim", bevel=0.045, segs=2)
                b.box((x, fl + 0.17, z), (w * 0.8, 0.20, 0.40), "InteriorDark", bevel=0.01)
                with b.at(T(x, fl + 0.38, z + 0.23) @ R(8, 0, 0)):
                    b.box((0, 0.27, 0), (w, 0.56, 0.13), "InteriorTrim", bevel=0.045, segs=2)
                    for hx in ((-w / 4, w / 4) if w > 0.8 else (0,)):
                        b.box((hx, 0.63, 0), (0.25, 0.155, 0.09), "InteriorTrim", bevel=0.032, segs=2)
                        for s in (-1, 1):
                            b.box((hx + s * 0.055, 0.54, 0), (0.012, 0.08, 0.012), "WheelAlloy", bevel=0)

    def wipers(self, b):
        for x0, x1 in ((-0.55, -0.02), (0.08, 0.62)):
            P = [Vector(self.ws(lerp(x0, x1, t) / self.ws_x[0], 0.03 + 0.11 * t)) + Vector((0, 0.010, -0.012)) for t in np.linspace(0, 1, 7)]
            b.sweep(P, 0.006, "InteriorDark", segs=6)


def bumper(b, z_front, half, y0, y1, depth, wrap, mat, sag=0.0):
    """Lofted bumper: rounded section that sweeps back around the corners."""
    h = y1 - y0
    prof = [(0.010, 0.14), (0.002, 0.32), (0.0, 0.50), (0.0, 0.66), (0.006, 0.80), (0.020, 0.91), (0.045, 0.98), (0.075, 1.0),
            (depth, 1.0), (depth, 0.0), (0.060, 0.0), (0.028, 0.04)]
    rings = []
    for x in np.concatenate([np.linspace(-1, -0.72, 7), np.linspace(-0.5, 0.5, 5), np.linspace(0.72, 1, 7)]):
        back = wrap * abs(x) ** 7 + sag * x * x
        k = 1.0 - 0.10 * abs(x) ** 12
        rings.append([(x * half, y0 + h * (0.5 + (fy - 0.5) * k), z_front + back + dz * (1 - 0.35 * abs(x) ** 9)) for dz, fy in prof])
    b.rings(rings, mat)


def antenna(b, x, y, z, tip, lean=0.0):
    b.lathe([(0.024, 0), (0.024, 0.008), (0.013, 0.022), (0.010, 0.060)], (x, y, z), (0, 1, 0), "BodyCladding", segs=12)
    b.sweep([(x, lerp(y + 0.05, tip, t), z + lean * t * t) for t in (0, 0.4, 0.75, 1)], [0.0045, 0.0036, 0.0028, 0.0022], "InteriorDark", segs=6)


# =============================================================================
# ASSET 1: BATTALION CHIEF C4 (SUPER DUTY CREW CAB + COMMERCIAL CANOPY)
# =============================================================================

C4_PAINT = (0.46, 0.010, 0.016)
BED_X, BED_Y0, BED_Y1 = 0.812, 0.768, 1.765          # clear opening for the slide-out tray
BED_Z0, C4_ZR = 0.700, 2.900


def c4_cab():
    w = lambda p, r: round_poly(p, r, 4)
    return Cab(
        axles=(-1.92, 1.78), arch_y=0.42, arch_r=0.452, ring=0.10, flare=0.036, flare_mat="BodyPaint",
        z_nose=-2.830, z_roll=-2.690, roll_drop=0.060, z_taper=-2.44, taper=0.050, z_cowl=-1.270, z_end=C4_ZR,
        shoulder=([-2.83, -2.60, -1.27, -1.05, 3.0], [1.205, 1.215, 1.285, 1.300, 1.300]),
        profile=([0.40, 0.50, 0.62, 0.84, 1.02, 1.05, 1.085, 1.18, 1.26, 1.31], [0.918, 0.932, 0.936, 0.934, 0.938, 0.948, 0.944, 0.940, 0.934, 0.920]),
        crease=1.05, crown=0.050, dome=0.032,
        belt=1.300, top=1.860, top_x=0.795, g_z=(-1.050, -0.480, 0.630, 0.585),
        ws_x=(0.862, 0.752), ws_y=(1.345, 1.868), ws_z=(-1.215, -0.620), ws_bow=0.085, roof_h=1.0,
        windows=[w([(-0.930, 1.335), (-0.462, 1.795), (-0.205, 1.795), (-0.190, 1.335)], [0.030, 0.050, 0.030, 0.025]),
                 w([(-0.085, 1.335), (-0.085, 1.795), (0.490, 1.795), (0.530, 1.335)], [0.025, 0.030, 0.050, 0.030])],
        floor=0.72)


def mdt_screen(r):
    """Dispatch terminal: map pane, unit status rows, header."""
    r.view[:] = (0.05, 0.09, 0.15)
    for k in range(-4, 5):
        r.paint(r.sd(np.abs(r.A + 0.055 - k * 0.030 - r.Y * 0.1) - 0.0012) * (r.A < 0.035), (0.30, 0.38, 0.46))
        r.paint(r.sd(np.abs(r.Y - k * 0.024) - 0.0012) * (r.A < 0.035), (0.30, 0.38, 0.46))
    r.paint(r.sd(np.hypot(r.A + 0.060, r.Y - 0.01) - 0.008), (0.95, 0.20, 0.15))
    for k, c in enumerate(((0.20, 0.80, 0.35), (0.95, 0.72, 0.15), (0.20, 0.80, 0.35), (0.35, 0.60, 0.95))):
        r.fill(0.045, 0.142, 0.040 - k * 0.030, 0.062 - k * 0.030, c, 0.003)
    r.fill(-0.15, 0.15, 0.072, 0.10, (0.12, 0.30, 0.55))
    r.text("PORTLAND BOEC  MDT", -0.02, 0.086, F_SANS, WHITE, height=0.013)


def gauge_cluster(r):
    r.view[:] = (0.02, 0.025, 0.03)
    for a, rad in ((-0.085, 0.024), (0.085, 0.024), (-0.030, 0.014), (0.030, 0.014)):
        d = np.hypot(r.A - a, r.Y)
        q = np.arctan2(r.Y, r.A - a)
        r.paint(r.sd(np.abs(d - rad) - 0.0009), (0.55, 0.75, 0.85))
        r.paint(r.sd(np.abs(d - rad * 0.84) - rad * 0.09) * (np.abs((q / (PI / 8)) % 1.0 - 0.5) > 0.40), (0.85, 0.92, 0.95))
        r.paint(r.sd(np.maximum(np.abs((r.A - a) * 0.6 - r.Y * 0.8) - 0.0010, np.maximum(d - rad * 0.8, -(r.Y * 0.6 + (r.A - a) * 0.8)))), (0.95, 0.25, 0.12))


def c4_atlas():
    at = Atlas("C4_Livery", 4096, 2048, C4_PAINT)
    at.solid = at.uv(4020, 2000)
    y0, y1, k = 0.42, 2.00, 556
    zf, zr = -2.975, 2.975
    w, h = int((zr - zf) * k), int((y1 - y0) * k)
    gold, white = GOLD, WHITE
    for key, oy, a0, a1 in (("L", 8, zf, zr), ("R", 24 + h, zr, zf)):      # a = Godot Z, left to right as read
        r = Region(at, key, 8, oy, w, h, a0, a1, y0, y1)
        # Reflective belt: white with gold-leaf edges, kicking up over the bed
        lo_y = 0.985 + 0.190 * smooth(0.70, 0.98, r.A)
        d = np.abs(r.Y - lo_y - 0.045)
        body = (r.A > -2.72) & (r.A < 2.86)
        for half, c in ((0.060, gold), (0.049, BLACK), (0.045, white)):
            r.paint(r.sd(d - half) * body, c)
        # Panel gaps: cab / bed split, doors, fender
        r.paint(r.sd(np.maximum(np.abs(r.A - 0.655) - 0.014, np.abs(r.Y - 0.86) - 0.46)) * 0.96, (0.012, 0.010, 0.012))
        r.seam(-1.055, -0.150, 0.475, 1.42, 0.05)
        r.seam(-0.130, 0.560, 0.475, 1.42, 0.05)
        r.paint(r.sd(np.maximum(np.abs(r.A + 1.300) - 0.003, np.abs(r.Y - 0.90) - 0.42)) * 0.9, (0.015, 0.012, 0.014))
        r.maltese(-0.745, 0.865, 0.215, "C4")
        # Door lettering runs from the cross to the rear of the cab
        r.text("PORTLAND FIRE & RESCUE", 0.030, 0.880, F_SERIF, "gold", width=1.03, outline=(BLACK, 0.0045))
        r.text("CHIEF 4", 0.030, 0.725, F_SERIF, white, height=0.135, outline=(BLACK, 0.006), shadow=((0.20, 0.0, 0.0), 0.006))
        r.text("BATTALION COMMAND  •  FMA 09", 0.030, 0.590, F_SANS, GOLD, width=0.86)
        # Canopy
        r.text("CHIEF 4", 1.790, 1.690, F_SERIF, "gold", height=0.235, outline=(BLACK, 0.009), shadow=((0.16, 0.0, 0.0), 0.010))
        r.text("PORTLAND FIRE & RESCUE", 1.790, 1.475, F_SERIF, white, width=1.42, outline=(BLACK, 0.004))
        r.text("C4", -2.560, 1.143, F_SERIF, "gold", height=0.062, outline=(BLACK, 0.004))
    # Rear: NFPA chevrons on pillars, sill and header
    rx = Region(at, "REAR", 24 + w, 8, 752, 552, -0.94, 0.94, 0.62, 2.00)
    rx.chevrons(rx.rect(-0.95, 0.95, 0.60, 1.80), 0.100, (0.72, 0.045, 0.06), (0.97, 0.80, 0.05))
    rx.fill(-0.95, 0.95, 1.775, 2.02, at.paint)
    rx.fill(-0.95, 0.95, 1.768, 1.779, gold)
    rx.text("PORTLAND FIRE & RESCUE", -0.215, 1.865, F_SERIF, "gold", width=0.86, outline=(BLACK, 0.003))
    rx.text("CHIEF 4", 0.480, 1.865, F_SERIF, white, width=0.38, outline=(BLACK, 0.004))
    gauge_cluster(Region(at, "GAUGE", 24 + w, 1504, 512, 92, -0.15, 0.15, -0.027, 0.027))
    mdt_screen(Region(at, "MDT", 24 + w, 1240, 384, 256, -0.15, 0.15, -0.10, 0.10))
    p = Region(at, "PLATE", 24 + w, 580, 752, 376, -0.1525, 0.1525, -0.076, 0.076)
    p.plate("E 90404")
    # Nose badge: gold cross on a dark oval
    g = Region(at, "BADGE", 24 + w, 976, 512, 256, -0.15, 0.15, -0.075, 0.075)
    e = (np.hypot(g.A / 0.145, g.Y / 0.070) - 1.0) * 0.070
    g.view[:] = BLACK
    g.paint(g.sd(e), v8.gold_leaf(g.h, g.w))
    g.paint(g.sd(e + 0.006), at.paint * 0.55)
    g.text("PF&R  C4", 0.0, 0.0, F_SERIF, "gold", width=0.20, outline=(BLACK, 0.002))
    return at


def flat_decal(b, atlas, key, cx, cy, z, face, w=None, h=None):
    """Plate or badge at a fixed Z, facing +Z (1) or -Z (-1)."""
    r = atlas.regions[key]
    hw, hh = (w or abs(r.a1 - r.a0)) / 2 * face, (h or (r.y1 - r.y0)) / 2
    b.decal(atlas, key, [(cx - hw, cy - hh, z), (cx + hw, cy - hh, z), (cx + hw, cy + hh, z), (cx - hw, cy + hh, z)], (0, 0, face))


def build_c4():
    v8.new_scene()
    at = c4_atlas()
    b = Sculpt("PF_Chief_C4_F350")
    c = c4_cab()

    # ---- Painted skin -----------------------------------------------------------------------------
    st = c.side(b, -1)
    c.side(b, 1)
    c.hood(b, [z for z in st if z <= c.z_cowl])
    c.greenhouse(b)
    c.wipers(b)
    c.interior(b, at, [(-0.40, [(-0.42, 0.50), (0.42, 0.50)]), (0.16, [(0.0, 1.42)])])
    zb = c.g_z[2] - 0.002
    xb = c.x_side(1.28, zb) - 0.01
    b.grid([[(-xb, 0.50, zb), (xb, 0.50, zb)], [(-xb, c.belt, zb), (xb, c.belt, zb)],
            [(-c.top_x, c.top, c.g_z[3]), (c.top_x, c.top, c.g_z[3])]], "BodyPaint", (0, 0, 1))

    # ---- Nose: grille, stacked LED headlamps, badge -----------------------------------------------------
    zn = c.z_nose + 0.004
    xn = c.x_side(0.95, c.z_nose)
    face = lambda x, y, off: (x, y, zn - off + 0.030 * max(0.0, (abs(x) - 0.55) / 0.35) ** 2)
    grille = round_poly([(-0.545, 0.735), (0.545, 0.735), (0.565, 1.135), (-0.565, 1.135)], 0.035)
    lamps = [round_poly([(s * 0.605, 0.745), (s * 0.850, 0.765), (s * 0.858, 1.125), (s * 0.605, 1.135)], 0.030) for s in (-1, 1)]
    outline = [(-xn, 0.66), (xn, 0.66)] + [c.hood_point(f, c.z_nose)[:2] for f in reversed(c.F)] + [c.hood_point(-f, c.z_nose)[:2] for f in c.F[1:]]
    b.panel(outline, [grille] + lamps, face, "BodyPaint", (0, 0, -1), 0.0, -0.085, 0.006, hole_mat="BodyCladding")
    b.box((0, 0.93, zn + 0.100), (1.76, 0.50, 0.03), "InteriorDark", bevel=0)
    b.panel(offset_poly(grille, 0.016), [offset_poly(grille, -0.020)], lambda x, y, o: face(x, y, o), "ChromeTrim", (0, 0, -1), 0.016, -0.03, 0.006, rim=True)
    for i in range(9):                                                            # fine slats behind the main bars
        b.box((0, 0.770 + i * 0.041, zn + 0.050), (1.06, 0.010, 0.030), "InteriorTrim", R(-18, 0, 0), 0)
    for x in np.linspace(-0.46, 0.46, 9):
        b.box((x, 0.935, zn + 0.062), (0.008, 0.37, 0.018), "InteriorTrim", bevel=0)
    for y in (0.865, 1.005):                                                      # twin C-bar
        b.box((0, y, zn + 0.004), (1.085, 0.058, 0.040), "ChromeTrim", bevel=0.014, segs=2)
        b.box((0, y, zn - 0.017), (1.03, 0.018, 0.006), "BodyCladding", bevel=0.002)
    for s in (-1, 1):
        b.box((s * 0.215, 0.935, zn + 0.006), (0.050, 0.125, 0.034), "ChromeTrim", bevel=0.012)
        led_pod(b, (s * 0.375, 0.935, zn + 0.004), (0.150, 0.050), "LightbarRed" if s < 0 else "LightbarWhite", (0, 0, -1), "BodyCladding")
    b.prism([(0.158 * math.cos(q), 0.935 + 0.080 * math.sin(q)) for q in np.linspace(0, 2 * PI, 28, endpoint=False)], zn - 0.020, zn + 0.01, "ChromeTrim")
    b.decal_disc(at, "BADGE", 0, 0.935, zn - 0.0205, -1, 0.148, 0.0715, 0.290)
    for s in (-1, 1):
        # Housing, two stacked projector modules, C-shaped running light, amber corner marker
        b.box((s * 0.730, 0.945, zn + 0.090), (0.27, 0.41, 0.02), "BodyCladding", bevel=0)
        for y in (0.862, 1.030):
            b.box((s * 0.712, y, zn + 0.058), (0.166, 0.128, 0.050), "ChromeTrim", bevel=0.020, segs=2)
            b.box((s * 0.712, y, zn + 0.034), (0.140, 0.102, 0.020), "BodyCladding", bevel=0.008)
            for dx in (-0.034, 0.034):
                b.lathe([(0.031, 0.0), (0.031, 0.012), (0.024, 0.021), (0.010, 0.026)], (s * 0.712 + dx, y, zn + 0.030), (0, 0, -1), "HeadlightGlow", segs=14)
        for yy, hh, xx, ww in ((1.113, 0.014, 0.720, 0.215), (0.775, 0.014, 0.720, 0.215), (0.944, 0.330, 0.622, 0.014)):
            b.box((s * xx, yy, zn + 0.016), (ww, hh, 0.020), "HeadlightGlow", bevel=0.004)
        b.box((s * 0.832, 0.944, zn + 0.026), (0.030, 0.290, 0.024), "AmberMarker", bevel=0.006)
        b.box((s * (c.x_side(0.95, -2.70) + 0.001), 0.955, -2.700), (0.010, 0.034, 0.085), "AmberMarker", bevel=0.004)

    # ---- Chrome front bumper, fog lamps, air dam, hooks ------------------------------------------------------
    bumper(b, -2.962, 0.965, 0.430, 0.690, 0.170, 0.150, "ChromeTrim", 0.012)
    b.box((0, 0.685, -2.865), (1.66, 0.024, 0.13), "BodyCladding", bevel=0.005)
    bumper(b, -2.915, 0.900, 0.300, 0.440, 0.120, 0.150, "BodyCladding", 0.012)
    b.panel(round_poly([(-0.33, 0.325), (0.33, 0.325), (0.36, 0.415), (-0.36, 0.415)], 0.015), [], lambda x, y, o: (x, y, -2.917 - o), "InteriorTrim", (0, 0, -1), 0.002, 0, 0.001)
    for s in (-1, 1):
        b.lathe([(0.066, -0.01), (0.066, 0.012), (0.056, 0.016), (0.052, 0.002)], (s * 0.640, 0.560, -2.955), (0, 0, -1), "BodyCladding", segs=24)
        b.lathe([(0.051, 0.0), (0.050, 0.010), (0.034, 0.017), (0.008, 0.019)], (s * 0.640, 0.560, -2.953), (0, 0, -1), "AmberMarker", segs=24)
        b.sweep(smooth_path([(s * 0.43, 0.40, -2.84), (s * 0.43, 0.395, -2.925), (s * 0.43, 0.365, -2.945), (s * 0.43, 0.350, -2.905)], 3), 0.011, "ChromeTrim", segs=8)
    b.box((0, 0.560, -2.966), (0.325, 0.172, 0.010), "BodyCladding", bevel=0.003)
    flat_decal(b, at, "PLATE", 0, 0.560, -2.975, -1)

    # ---- Cab hardware ---------------------------------------------------------------------------------------------
    for s in (-1, 1):
        for z in (-0.245, 0.465):
            x = c.x_side(1.165, z)
            b.box((s * (x - 0.001), 1.165, z), (0.008, 0.062, 0.175), "InteriorDark", bevel=0.003)
            b.sweep([(s * (x + q), 1.170, z + dz) for dz, q in ((-0.085, 0.002), (-0.066, 0.022), (0.0, 0.026), (0.066, 0.022), (0.085, 0.002))],
                    0.007, "ChromeTrim", ry=0.014, up=(0, 1, 0), rect=True)
        # B-pillar applique
        b.sheet([(-0.180, 1.325), (-0.195, 1.815), (-0.095, 1.815), (-0.095, 1.325)], lambda z, y, o, s=s: (s * (c.g_x(y) + 0.0022), y, z), "BodyCladding", (s, 0, 0))
        # Telescoping tow mirror: two arms, sculpted head, main and spotter glass, amber repeater
        for y in (1.415, 1.545):
            b.sweep([(s * 0.872, y, -0.905), (s * 0.915, y, -0.930), (s * 0.965, y, -0.950)], 0.011, "BodyCladding", ry=0.016, up=(0, 1, 0), rect=True)
        b.box((s * 0.874, 1.48, -0.905), (0.020, 0.20, 0.085), "BodyCladding", bevel=0.008)
        rows = []
        for dz, k in ((-0.072, 0.50), (-0.060, 0.76), (-0.034, 0.94), (0.0, 1.0), (0.034, 0.97)):
            rows.append([(s * 0.960 + p.x * k, 1.495 + p.y * (0.5 + 0.5 * k), -0.955 + dz) for p in round_poly([(-0.080, -0.185), (0.080, -0.185), (0.080, 0.185), (-0.080, 0.185)], 0.034, 4)])
        b.rings(rows, "BodyCladding")
        b.box((s * 0.960, 1.555, -0.9195), (0.128, 0.215, 0.006), "ChromeTrim", bevel=0.002)
        b.box((s * 0.960, 1.370, -0.9195), (0.128, 0.095, 0.006), "ChromeTrim", bevel=0.002)
        b.box((s * 1.030, 1.440, -1.000), (0.014, 0.085, 0.026), "AmberMarker", bevel=0.004)
        # Running board: diamond-plate tread in a chrome frame on three brackets
        b.box((s * 0.960, 0.372, -0.085), (0.140, 0.030, 2.380), "DiamondPlate", bevel=0.006)
        b.sweep([(s * 1.022, 0.366, z) for z in (-1.285, -0.5, 0.3, 1.115)], 0.014, "ChromeTrim", ry=0.026, up=(0, 1, 0), rect=True)
        for z in (-1.05, -0.08, 0.88):
            b.box((s * 0.84, 0.365, z), (0.20, 0.030, 0.060), "BodyCladding", bevel=0.005)
        antenna(b, s * 0.842, 1.292, -1.190, 2.150, 0.03)
    for x in (-0.60, -0.20, 0.0, 0.20, 0.60):                     # amber roof clearance lamps
        b.box((x, 1.9335, -0.395 + 0.07 * (x / 0.75) ** 2), (0.085, 0.026, 0.060), "AmberMarker", bevel=0.010, segs=2)
    red, wht = "LightbarRed", "LightbarWhite"
    lamp_bar(b, (0, 1.990, -0.44 + 0.30), 1.42, [red, red, wht, red, wht, wht, red, wht, red, red], 0.095, 0.30, 1.935)

    # ---- Bed and commercial canopy --------------------------------------------------------------------------------------
    sec = [(0.921, 1.312), (0.912, 1.42), (0.899, 1.60), (0.886, 1.78), (0.878, 1.885), (0.868, 1.925), (0.846, 1.955), (0.80, 1.974), (0.60, 1.992), (0.30, 2.002), (0.0, 2.005)]
    loop = sec + [(-x, y) for x, y in reversed(sec[:-1])]
    rows = []
    for z, kx, dy in ((0.690, 0.930, 0.050), (0.700, 0.965, 0.026), (0.722, 0.988, 0.008), (0.760, 1.0, 0.0), (1.4, 1.0, 0.0), (2.1, 1.0, 0.0), (C4_ZR, 1.0, 0.0)):
        rows.append([(x * kx, 1.312 + (y - 1.312) * (1 - dy / 0.69), z) for x, y in loop])
    b.grid(rows, "BodyPaint", lambda q: (q.x * 1.3, q.y - 1.35, 0))
    b.sheet([(p[0], p[1]) for p in rows[0]], lambda x, y, o: (x, y, 0.690), "BodyPaint", (0, 0, -1))
    for s in (-1, 1):
        cx = lambda y: float(np.interp(y, [p[1] for p in sec[:5]], [p[0] for p in sec[:5]]))
        f = lambda z, y, o, s=s: (s * (cx(y) + o), y, z)
        b.sweep([(s * 0.921, 1.306, z) for z in (0.70, 1.4, 2.1, 2.885)], 0.010, "BodyCladding", ry=0.012, up=(0, 1, 0), rect=True)
        lid = round_poly([(0.880, 1.375), (2.700, 1.375), (2.700, 1.865), (0.880, 1.865)], 0.030)
        b.panel(offset_poly(lid, 0.007), [], f, "InteriorDark", (s, 0, 0), 0.0016, 0, 0.0005)
        b.panel(lid, [], f, "BodyPaint", (s, 0, 0), 0.013, 0.0, 0.006, rim=True)
        for z in (1.02, 2.56):                                    # folding T-handles in dished escutcheons
            b.lathe([(0.036, 0.0), (0.036, 0.004), (0.030, 0.005)], (s * (cx(1.425) + 0.013), 1.425, z), (s, 0, 0), "ChromeTrim", segs=20)
            b.box((s * (cx(1.425) + 0.026), 1.425, z), (0.014, 0.018, 0.075), "ChromeTrim", bevel=0.005)
        for z in (1.15, 1.79, 2.43):
            b.box((s * (cx(1.872) + 0.008), 1.874, z), (0.014, 0.020, 0.110), "ChromeTrim", bevel=0.005)
        led_pod(b, (s * 0.886, 1.765, 2.795), (0.120, 0.055), "LightbarRed", (s, 0, 0))
        led_pod(b, (s * 0.886, 1.765, 0.800), (0.095, 0.055), "LightbarWhite", (s, 0, 0))

    # Rear face: one panel with the tray opening cut through it
    left = [(-c.x_side(y, C4_ZR), y) for y in (1.300, 1.18, 1.05, 0.90, 0.75, 0.640)]
    body = [(x, y) for x, y in loop] + left + [(-p[0], p[1]) for p in reversed(left)]
    hole = round_poly([(-BED_X, BED_Y0), (BED_X, BED_Y0), (BED_X, BED_Y1), (-BED_X, BED_Y1)], [0.0, 0.0, 0.050, 0.050])
    b.panel(body, [hole], lambda x, y, o: (x, y, C4_ZR + o), "BodyPaint", (0, 0, 1), 0.0, -0.035, 0.005, hole_mat="BodyCladding")
    # Liner: floor, walls, bulkhead, ceiling, all outside the tray's swept volume
    zi, zo, yt = BED_Z0, C4_ZR - 0.030, 1.900
    X = BED_X + 0.003
    b.box((0, 0.734, (zi + zo) / 2), (X * 2, 0.066, zo - zi), "InteriorTrim", bevel=0)
    for s in (-1, 1):
        b.grid([[(s * X, 0.70, zi), (s * X, 0.70, zo)], [(s * X, 1.80, zi), (s * X, 1.80, zo)], [(s * (X - 0.03), yt, zi), (s * (X - 0.03), yt, zo)]], "InteriorTrim", (-s, 0, 0))
        b.sweep([(s * 0.775, 1.800, 2.80), (s * 0.775, 1.868, 2.45)], 0.009, "ChromeTrim", segs=8)       # hatch gas struts
        b.box((s * 0.40, 1.893, 1.75), (0.045, 0.012, 1.30), "LightbarWhite", bevel=0.003)                # canopy LED strips
    b.grid([[(-X, 0.70, zi), (X, 0.70, zi)], [(-X, yt, zi), (X, yt, zi)]], "InteriorTrim", (0, 0, 1))
    b.grid([[(-X, yt, zi), (X, yt, zi)], [(-X, yt, zo), (X, yt, zo)]], "InteriorTrim", (0, -1, 0))
    b.panel(round_poly([(-0.74, 2.00), (0.74, 2.00), (0.74, 2.80), (-0.74, 2.80)], 0.03), [round_poly([(-0.68, 2.06), (0.68, 2.06), (0.68, 2.74), (-0.68, 2.74)], 0.03)],
            lambda x, z, o: (x, 1.862 - o, z), "BodyCladding", (0, -1, 0), 0.010, 0.0, 0.003, rim=True)    # glass hatch stowed overhead
    b.sheet([(-0.685, 2.055), (0.685, 2.055), (0.685, 2.745), (-0.685, 2.745)], lambda x, z, o: (x, 1.860, z), "GlassTinted", (0, -1, 0))

    for s in (-1, 1):
        # Tail lamps: chrome bezel, LED stop / tail, amber turn, clear reverse
        xl = s * 0.870
        b.box((xl, 1.085, C4_ZR + 0.012), (0.098, 0.400, 0.030), "ChromeTrim", bevel=0.010)
        b.box((xl, 1.190, C4_ZR + 0.026), (0.078, 0.165, 0.022), "TaillightRed", bevel=0.009, segs=2)
        b.box((xl, 1.060, C4_ZR + 0.026), (0.078, 0.080, 0.022), "AmberMarker", bevel=0.009, segs=2)
        b.box((xl, 0.955, C4_ZR + 0.026), (0.078, 0.110, 0.022), "LightbarWhite", bevel=0.009, segs=2)
        led_pod(b, (s * 0.868, 1.400, C4_ZR + 0.008), (0.086, 0.150), "LightbarRed", (0, 0, 1))
        led_pod(b, (s * 0.868, 1.620, C4_ZR + 0.008), (0.086, 0.150), "LightbarWhite", (0, 0, 1))             # LED scene light
    b.box((0, 1.952, C4_ZR + 0.010), (1.18, 0.052, 0.026), "BodyCladding", bevel=0.006)                         # traffic advisor
    for i in range(8):
        x = -0.508 + i * 0.145
        b.box((x, 1.952, C4_ZR + 0.024), (0.125, 0.034, 0.014), "TaillightRed" if i in (3, 4) else "AmberMarker", bevel=0.005)

    # Step bumper, hitch, rear plate
    bumper_z = 2.962
    with b.at(R(0, 180, 0)):
        bumper(b, -bumper_z, 0.960, 0.420, 0.610, 0.130, 0.070, "ChromeTrim", 0.0)
    b.box((0, 0.617, 2.895), (1.80, 0.022, 0.110), "DiamondPlate", bevel=0.005)
    for s in (-1, 1):
        b.box((s * 0.62, 0.520, 2.9635), (0.46, 0.120, 0.010), "DiamondPlate", bevel=0.003)
    b.box((0, 0.375, 2.880), (0.085, 0.085, 0.17), "BodyCladding", bevel=0.010)
    b.box((0, 0.375, 2.966), (0.052, 0.052, 0.006), "InteriorDark", bevel=0)
    b.box((0, 0.515, 2.966), (0.325, 0.172, 0.010), "BodyCladding", bevel=0.003)
    flat_decal(b, at, "PLATE", 0, 0.515, 2.975, 1)

    # ---- Chassis and wheels --------------------------------------------------------------------------------------------------
    r = 0.380        # 33 in tyre at this 0.94-scale wheelbase; its crown stays below the bed floor and the tray
    for s in (-1, 1):
        b.box((s * 0.42, 0.455, 0.0), (0.085, 0.15, 5.50), "InteriorDark", bevel=0)
        wheel_well(b, s, -1.92, c.arch_y, c.arch_r, 0.52, 0.935)
        wheel_well(b, s, 1.78, c.arch_y, c.arch_r, BED_X + 0.006, 0.935)
        wheel_well(b, s, 1.78, c.arch_y, c.arch_r, 0.52, BED_X + 0.006, 0.699)
        for z in c.axles:
            wheel(b, s * 0.828, z, s, r, 0.268, 0.235, "spoke8")
    for z in c.axles:
        b.lathe([(0.050, -0.66), (0.050, 0.66)], (0, r, z), (1, 0, 0), "InteriorDark", segs=10)
        b.ball((0.05, r, z), 0.125, "InteriorDark", 12, 6)
    b.box((0, 0.56, 0.0), (1.60, 0.14, 1.9), "InteriorDark", bevel=0)
    b.sweep([(0.58, 0.36, -0.4), (0.58, 0.36, 2.1), (0.66, 0.37, 2.5), (0.70, 0.37, 2.86)], 0.034, "WheelAlloy", segs=12)

    def classify(p, n):
        if abs(n.x) > 0.55 and abs(p.x) > 0.78:
            return ("R" if n.x > 0 else "L", lambda v: (v.z, v.y))
        if n.z > 0.8 and p.z > C4_ZR - 0.01:
            return ("REAR", lambda v: (v.x, v.y))
        return None
    return b, at, classify


# =============================================================================
# ASSET 2: AMR MEDIC 309 (E-450 CUTAWAY + TYPE III PATIENT MODULE)
# =============================================================================

AMR_PAINT = (0.84, 0.855, 0.87)
BOX_X, BOX_Y0, BOX_Y1, BOX_Z0, BOX_Z1, BOX_R = 1.150, 0.460, 2.690, -1.140, 3.240, 0.055
AMR_NAVY, AMR_RED = (0.035, 0.11, 0.33), (0.78, 0.045, 0.07)


def amr_cab():
    return Cab(
        axles=(-2.450,), arch_y=0.42, arch_r=0.448, ring=0.090, flare=0.024, flare_mat="BodyPaint",
        z_nose=-3.245, z_roll=-3.050, roll_drop=0.075, z_taper=-2.84, taper=0.075, z_cowl=-2.440, z_end=BOX_Z0,
        shoulder=([-3.245, -3.05, -2.44, -2.20, 0.0], [1.135, 1.180, 1.365, 1.420, 1.420]),
        profile=([0.40, 0.50, 0.65, 0.90, 1.07, 1.10, 1.14, 1.26, 1.36, 1.43], [0.945, 0.962, 0.970, 0.975, 0.978, 0.986, 0.980, 0.974, 0.966, 0.952]),
        crease=1.10, crown=0.060, dome=0.014,
        belt=1.420, top=2.020, top_x=0.835, g_z=(-2.190, -1.745, BOX_Z0, BOX_Z0),
        ws_x=(0.892, 0.792), ws_y=(1.462, 2.028), ws_z=(-2.385, -1.905), ws_bow=0.115, roof_h=0.95,
        windows=[round_poly([(-2.060, 1.458), (-1.715, 1.955), (-1.285, 1.955), (-1.285, 1.458)], [0.030, 0.055, 0.035, 0.030], 4)],
        floor=0.80)


def amr_atlas():
    at = Atlas("AMR_Livery", 4096, 2048, AMR_PAINT)
    at.solid = at.uv(4030, 1990)
    navy, red, gold = AMR_NAVY, AMR_RED, (0.90, 0.68, 0.16)
    k = 462

    def bands(r, a_sweep=None):
        """Navy lettering band over a red band, gold pinstripes, sweeping up toward the rear."""
        up = 0.0 if a_sweep is None else 0.46 * smooth(a_sweep, a_sweep + 0.95, r.A) ** 1.4
        for lo, hi, c in ((1.172, 1.332, navy), (1.060, 1.150, red), (1.346, 1.356, gold), (1.030, 1.040, gold)):
            r.paint(r.sd(np.abs(r.Y - up - (lo + hi) / 2) - (hi - lo) / 2), c)
        return up
    for key, x, a0, a1 in (("L", 8, BOX_Z0, BOX_Z1), ("R", 2060, BOX_Z1, BOX_Z0)):
        r = Region(at, key, x, 4, int((BOX_Z1 - BOX_Z0) * k), int((BOX_Y1 - BOX_Y0) * k), a0, a1, BOX_Y0, BOX_Y1)
        bands(r, 2.20)
        # Each block of lettering sits inside one door, clear of hinges and latches
        r.text("MULTNOMAH COUNTY 911", 0.420, 1.252, F_SANS, WHITE, width=0.88)
        r.text("PARAMEDIC", 1.540, 1.252, F_SANS, WHITE, height=0.085)
        r.text("AMR", 0.420, 2.170, F_IMPACT, navy, height=0.350, width=0.84)
        r.fill(0.02, 0.82, 1.960, 1.970, gold)
        r.text("MEDIC 309", 0.420, 1.845, F_BLACK, red, width=0.84)
        r.text("AMERICAN MEDICAL", 0.340, 0.945, F_SANS, navy, width=0.66)
        r.text("RESPONSE", 0.340, 0.865, F_SANS, navy, width=0.36)
        r.text("911", 1.540, 2.130, F_BLACK, red, height=0.270)
        r.text("MULTNOMAH COUNTY", 1.540, 1.880, F_SANS, navy, width=0.86)
        r.text("ADVANCED LIFE SUPPORT", 1.540, 1.780, F_SANS, navy, width=0.86)
        r.star_of_life(2.640, 2.105, 0.262)
        r.text("309", 2.680, 0.870, F_BLACK, navy, height=0.120)
        r.text("MEDIC 309", -0.650, 0.930, F_BLACK, red, width=0.52)
        if key == "L":
            r.star_of_life(-0.620, 1.900, 0.240)
    for key, x, a0, a1 in (("CL", 1032, -3.30, BOX_Z0), ("CR", 1992, BOX_Z0, -3.30)):
        r = Region(at, key, x, 1352, 950, 440, a0, a1, 0.42, 1.42)
        bands(r)
        r.seam(-2.070, -1.200, 0.480, 1.60, 0.045)
        r.text("AMR", -1.560, 0.935, F_IMPACT, navy, height=0.120)
        r.text("MEDIC 309", -1.560, 0.800, F_BLACK, red, width=0.56)
    q = Region(at, "REAR", 8, 1046, 1030, 998, -BOX_X, BOX_X, BOX_Y0, BOX_Y1)
    q.chevrons(q.rect(-1.2, 1.2, 0.30, 1.600), 0.1524, (0.80, 0.045, 0.06), (0.95, 0.95, 0.95))
    q.fill(-1.2, 1.2, 1.600, 1.614, gold)
    q.fill(-1.2, 1.2, 2.235, 2.520, navy)
    q.fill(-1.2, 1.2, 2.222, 2.235, gold)
    q.text("AMR  •  MEDIC 309", 0.0, 2.440, F_BLACK, WHITE, height=0.090)
    q.text("MULTNOMAH COUNTY 911", 0.0, 2.300, F_SANS, (0.98, 0.84, 0.36), height=0.062)
    for s in (-1, 1):
        q.star_of_life(s * 0.980, 1.920, 0.135)
    for s, t in ((-1, "KEEP BACK"), (1, "500 FEET")):
        q.text(t, s * 0.420, 1.650, F_BLACK, red, height=0.045)
    f = Region(at, "BROW", 1048, 1046, 1012, 286, BOX_X, -BOX_X, 2.050, BOX_Y1)
    f.text("AMBULANCE", 0.0, 2.345, F_IMPACT, red, height=0.190, width=1.10)
    f.text("AMR MEDIC 309  —  MULTNOMAH COUNTY 911", 0.0, 2.175, F_SANS, navy, width=1.34)
    for s in (-1, 1):
        f.star_of_life(s * 0.860, 2.310, 0.165)
    Region(at, "PLATE", 2068, 1046, 560, 280, -0.1525, 0.1525, -0.076, 0.076).plate("E 30914")
    gauge_cluster(Region(at, "GAUGE", 3340, 1046, 512, 92, -0.15, 0.15, -0.027, 0.027))
    mdt_screen(Region(at, "MDT", 2640, 1046, 384, 256, -0.15, 0.15, -0.10, 0.10))
    star = Region(at, "STAR", 3032, 1046, 288, 288, -0.16, 0.16, -0.16, 0.16)
    star.star_of_life(0, 0, 0.140)
    return at


def paddle_latch(b, c, s):
    """Flush stainless paddle latch in a recessed dish, on a surface facing +-X."""
    x, y, z = c
    f = lambda a, h, o: (x + s * o, y + h, z + a)
    o, i = round_poly([(-0.068, -0.052), (0.068, -0.052), (0.068, 0.052), (-0.068, 0.052)], 0.014, 3), round_poly([(-0.052, -0.037), (0.052, -0.037), (0.052, 0.037), (-0.052, 0.037)], 0.010, 3)
    b.panel(o, [i], f, "ChromeTrim", (s, 0, 0), 0.006, 0.0005, 0.003, rim=True)
    b.sheet(i, lambda a, h, q: f(a, h, 0.0008), "InteriorDark", (s, 0, 0))
    b.box(f(0.006, 0, 0.005), (0.005, 0.050, 0.070), "ChromeTrim", R(0, 5 * s, 0), 0.002)


def module_door(b, s, z0, z1, y0, y1, hinge, latches, window=None):
    """Raised, chamfered compartment door with gasket gap, piano hinge and paddle latches."""
    f = lambda z, y, o: (s * (BOX_X + o), y, z)
    poly = round_poly([(z0, y0), (z1, y0), (z1, y1), (z0, y1)], 0.040, 4)
    b.panel(offset_poly(poly, 0.008), [], f, "InteriorDark", (s, 0, 0), 0.0018, 0, 0.0005)
    holes = [round_poly(window, 0.045, 4)] if window else []
    b.panel(poly, holes, f, "BodyPaint", (s, 0, 0), 0.016, 0.0, 0.005, rim=True, hole_mat="BodyCladding")
    if window:
        b.sheet(offset_poly(holes[0], 0.004), lambda z, y, o: f(z, y, 0.008), "GlassTinted", (s, 0, 0))
        b.panel(offset_poly(holes[0], 0.022), holes, f, "BodyCladding", (s, 0, 0), 0.021, 0.014, 0.003, rim=True)
    zh = z0 - 0.004 if hinge < 0 else z1 + 0.004
    b.box((s * (BOX_X + 0.011), (y0 + y1) / 2, zh), (0.012, y1 - y0 - 0.10, 0.012), "ChromeTrim", bevel=0.003)
    zl = z1 - 0.115 if hinge < 0 else z0 + 0.115
    for y in latches:
        paddle_latch(b, (s * (BOX_X + 0.016), y, zl), s)


def build_amr():
    v8.new_scene()
    at = amr_atlas()
    b = Sculpt("AMR_Multnomah_Medic309")
    c = amr_cab()

    # ---- Cutaway cab ---------------------------------------------------------------------------------
    st = c.side(b, -1)
    c.side(b, 1)
    c.hood(b, [z for z in st if z <= c.z_cowl])
    c.greenhouse(b)
    c.wipers(b)
    c.interior(b, at, [(-1.50, [(-0.46, 0.52), (0.46, 0.52)])])
    zn = c.z_nose + 0.004
    xn = c.x_side(0.95, c.z_nose)
    face = lambda x, y, off: (x, y, zn - off + 0.050 * max(0.0, (abs(x) - 0.52) / 0.38) ** 2)
    grille = round_poly([(-0.500, 0.740), (0.500, 0.740), (0.515, 1.060), (-0.515, 1.060)], 0.040)
    lamps = [round_poly([(s * 0.560, 0.830), (s * 0.858, 0.840), (s * 0.858, 1.060), (s * 0.560, 1.065)], 0.030) for s in (-1, 1)]
    turns = [round_poly([(s * 0.560, 0.735), (s * 0.858, 0.745), (s * 0.858, 0.805), (s * 0.560, 0.800)], 0.016) for s in (-1, 1)]
    outline = [(-xn, 0.64), (xn, 0.64)] + [c.hood_point(f, c.z_nose)[:2] for f in reversed(c.F)] + [c.hood_point(-f, c.z_nose)[:2] for f in c.F[1:]]
    b.panel(outline, [grille] + lamps + turns, face, "BodyPaint", (0, 0, -1), 0.0, -0.085, 0.006, hole_mat="BodyCladding")
    b.box((0, 0.90, zn + 0.110), (1.72, 0.42, 0.03), "InteriorDark", bevel=0)
    b.panel(offset_poly(grille, 0.018), [offset_poly(grille, -0.018)], face, "ChromeTrim", (0, 0, -1), 0.014, -0.03, 0.006, rim=True)
    for i in range(5):
        b.box((0, 0.782 + i * 0.059, zn + 0.020), (0.975, 0.022, 0.050), "ChromeTrim", R(-14, 0, 0), 0.006)
    for x in (-0.25, 0.0, 0.25):
        b.box((x, 0.90, zn + 0.040), (0.014, 0.30, 0.040), "BodyCladding", bevel=0.003)
    b.prism([(0.082 * math.cos(q), 0.900 + 0.082 * math.sin(q)) for q in np.linspace(0, 2 * PI, 24, endpoint=False)], zn - 0.016, zn + 0.02, "ChromeTrim")
    b.decal_disc(at, "STAR", 0, 0.900, zn - 0.0165, -1, 0.076, 0.076, 0.150)
    for s in (-1, 1):
        led_pod(b, (s * 0.345, 0.900, zn - 0.006), (0.165, 0.060), "LightbarRed" if s < 0 else "LightbarWhite", (0, 0, -1), "BodyCladding")
        b.box((s * 0.709, 0.948, zn + 0.075), (0.30, 0.225, 0.02), "ChromeTrim", bevel=0)
        for dx, rr in ((-0.072, 0.062), (0.072, 0.062)):
            x = s * 0.709 + dx
            dz = face(x, 0, 0)[2] - zn
            b.lathe([(rr + 0.012, 0.0), (rr + 0.006, 0.020), (rr - 0.002, 0.010)], (x, 0.948, zn + 0.048 + dz), (0, 0, -1), "ChromeTrim", segs=24, cap=False)
            b.lathe([(rr, 0.0), (rr * 0.92, 0.014), (rr * 0.55, 0.026), (0.006, 0.030)], (x, 0.948, zn + 0.050 + dz), (0, 0, -1), "HeadlightGlow", segs=24)
        b.box((s * 0.709, 0.771, zn + 0.034), (0.270, 0.056, 0.030), "AmberMarker", R(0, 4 * s, 0), 0.010)
        b.box((s * (c.x_side(0.90, -3.02) + 0.001), 0.90, -3.020), (0.010, 0.036, 0.090), "AmberMarker", bevel=0.004)
    bumper(b, -3.362, 0.985, 0.420, 0.680, 0.180, 0.170, "ChromeTrim", 0.012)
    b.box((0, 0.675, -3.268), (1.62, 0.022, 0.12), "BodyCladding", bevel=0.005)
    bumper(b, -3.310, 0.900, 0.300, 0.430, 0.120, 0.150, "BodyCladding", 0.012)
    b.box((0, 0.550, -3.366), (0.325, 0.172, 0.010), "BodyCladding", bevel=0.003)
    flat_decal(b, at, "PLATE", 0, 0.550, -3.375, -1)
    for x in (-0.60, -0.20, 0.0, 0.20, 0.60):
        b.box((x, 2.094, -1.690 + 0.10 * (x / 0.79) ** 2), (0.090, 0.026, 0.055), "AmberMarker", bevel=0.010, segs=2)
    for s in (-1, 1):
        x = c.x_side(1.215, -1.30)
        b.box((s * (x - 0.001), 1.390, -1.300), (0.008, 0.056, 0.160), "InteriorDark", bevel=0.003)
        b.sweep([(s * (x - 0.008 + q), 1.394, -1.300 + dz) for dz, q in ((-0.076, 0.002), (-0.058, 0.022), (0.0, 0.026), (0.058, 0.022), (0.076, 0.002))],
                0.007, "ChromeTrim", ry=0.013, up=(0, 1, 0), rect=True)
        # Commercial west-coast mirror on a tubular stainless loop
        xm = s * 1.087
        b.sweep(smooth_path([(s * 0.945, 1.300, -2.020), (s * 1.060, 1.330, -2.090), (xm, 1.400, -2.100), (xm, 1.650, -2.100), (xm, 1.880, -2.100), (s * 1.050, 1.935, -2.070), (s * 0.850, 1.925, -1.770)], 3),
                0.0095, "ChromeTrim", segs=8)
        rows = []
        for dz, kk in ((-0.050, 0.60), (-0.040, 0.84), (-0.016, 0.98), (0.012, 1.0), (0.030, 0.97)):
            rows.append([(xm + p.x * kk, 1.655 + p.y * (0.4 + 0.6 * kk), -2.100 + dz) for p in round_poly([(-0.103, -0.205), (0.103, -0.205), (0.103, 0.205), (-0.103, 0.205)], 0.032, 4)])
        b.rings(rows, "BodyCladding")
        b.box((xm, 1.715, -2.068), (0.178, 0.250, 0.006), "ChromeTrim", bevel=0.002)
        b.box((xm, 1.515, -2.068), (0.178, 0.095, 0.006), "ChromeTrim", bevel=0.002)
        # Cab step: two-tier diamond plate
        b.box((s * 1.010, 0.425, -1.555), (0.190, 0.030, 0.800), "DiamondPlate", bevel=0.006)
        b.box((s * 0.930, 0.340, -1.555), (0.060, 0.160, 0.780), "DiamondPlate", bevel=0.005)
        b.sweep([(s * 1.100, 0.420, z) for z in (-1.950, -1.55, -1.160)], 0.008, "ChromeTrim", ry=0.022, up=(0, 1, 0), rect=True)

    # ---- Patient module shell ----------------------------------------------------------------------------
    X, Y0, Y1, Z0, Z1, r = BOX_X, BOX_Y0, BOX_Y1, BOX_Z0, BOX_Z1, BOX_R
    def plan(inset, y):
        out = []
        for sx, sz, q0 in ((1, 1, 0), (-1, 1, 90), (-1, -1, 180), (1, -1, 270)):
            cx, cz = sx * (X - r), (Z1 - r) if sz > 0 else (Z0 + r)
            for i in range(6):
                q = math.radians(q0 + i * 18)
                out.append((cx + (r - inset) * math.cos(q), y, cz + (r - inset) * math.sin(q)))
        return out
    mid = Vector((0, 1.5, (Z0 + Z1) / 2))
    rows = [plan(r * (1 - math.cos(q)), Y1 - r + r * math.sin(q)) for q in np.linspace(0, PI / 2, 6)]
    b.grid([p + [p[0]] for p in rows], "BodyPaint", lambda p: Vector((p.x / X, 0.9, (p.z - mid.z) / 2.2)))
    b.grid([[(-X + r, Y1, Z0 + r), (X - r, Y1, Z0 + r)], [(-X + r, Y1, Z1 - r), (X - r, Y1, Z1 - r)]], "BodyPaint", (0, 1, 0))
    for k in range(4):                                             # corner posts
        seg = plan(0, Y0)[k * 6:k * 6 + 6]
        b.grid([seg, [(x, Y1 - r, z) for x, _, z in seg]], "BodyPaint", lambda p: (p.x, 0, p.z - mid.z))
    b.grid([[(-X + r, y, Z0), (X - r, y, Z0)] for y in (Y0, 2.055, Y1 - r)], "BodyPaint", (0, 0, -1))
    b.grid([[(-X + r, y, Z1), (X - r, y, Z1)] for y in (Y0, Y1 - r)], "BodyPaint", (0, 0, 1))
    for zf0, zf1, wf in ((Z0 + 0.02, 1.190, 2.24), (1.190, 2.110, 1.04), (2.110, Z1 - 0.02, 2.24)):      # floor, clear of the duals
        b.box((0, Y0 + 0.02, (zf0 + zf1) / 2), (wf, 0.05, zf1 - zf0), "InteriorDark", bevel=0)
    za, yc, ra = 1.650, 0.420, 0.455
    q0 = math.asin((Y0 - yc) / ra)
    arc = [(za + ra * math.cos(q), yc + ra * math.sin(q)) for q in np.linspace(PI - q0, q0, 25)]
    wall = [(Z0 + r, Y0)] + arc + [(Z1 - r, Y0), (Z1 - r, Y1 - r), (Z0 + r, Y1 - r)]
    for s in (-1, 1):
        f = lambda z, y, o, s=s: (s * (X + o), y, z)
        b.panel(wall, [], f, "BodyPaint", (s, 0, 0))
        win = [(-0.820, 1.640), (-0.420, 1.640), (-0.420, 2.120), (-0.820, 2.120)] if s > 0 else None
        module_door(b, s, -1.010, -0.230, 0.640, 2.440, -1, (1.480,) if s > 0 else (1.480, 0.800), win)
        module_door(b, s, -0.060, 0.900, 0.640, 2.440, -1, (1.480, 0.800))
        module_door(b, s, 1.020, 2.060, 1.000, 2.440, 1, (1.480,))
        module_door(b, s, 2.210, 3.070, 0.640, 2.440, 1, (1.480, 0.800))
        # Extruded drip rail, polished fenderette, diamond-plate skirt, rub rail with reflectors
        b.sweep([(s * (X + 0.010), 2.475, z) for z in (-1.06, 0.0, 1.0, 2.0, 3.16)], 0.010, "WheelAlloy", ry=0.016, up=(0, 1, 0), rect=True)
        b.sweep([(s * (X + 0.010), yc + (ra + 0.008) * math.sin(q), za + (ra + 0.008) * math.cos(q)) for q in np.linspace(0.02, PI - 0.02, 23)], 0.016, "ChromeTrim", ry=0.030, up=(1, 0, 0), rect=True)
        for z0, z1 in ((-1.090, za - ra - 0.030), (za + ra + 0.030, 3.190)):
            b.box((s * (X + 0.004), 0.535, (z0 + z1) / 2), (0.014, 0.150, z1 - z0), "DiamondPlate", bevel=0.004)
            b.sweep([(s * (X + 0.018), 0.482, z) for z in (z0, (z0 + z1) / 2, z1)], 0.011, "WheelAlloy", ry=0.022, up=(0, 1, 0), rect=True)
            n = max(1, int((z1 - z0) / 0.7))
            for i in range(n + 1):
                z = lerp(z0 + 0.06, z1 - 0.06, i / n)
                b.box((s * (X + 0.030), 0.482, z), (0.006, 0.022, 0.070), "TaillightRed" if z > 2.4 else "AmberMarker", bevel=0.002)
        # Perimeter warning strobes and amber-hooded scene floods
        for z, m in ((-0.900, "LightbarRed"), (0.960, "LightbarWhite"), (2.960, "LightbarRed")):
            led_pod(b, (s * (X + 0.008), 2.575, z), (0.210, 0.100), m, (s, 0, 0))
        for z in (0.000, 2.080):
            b.box((s * (X + 0.012), 2.570, z), (0.030, 0.140, 0.340), "BodyCladding", bevel=0.008)
            led_pod(b, (s * (X + 0.0130), 2.556, z), (0.310, 0.088), "LightbarWhite", (s, 0, 0))
            b.box((s * (X + 0.022), 2.624, z), (0.028, 0.026, 0.310), "AmberMarker", bevel=0.007)
        led_pod(b, (s * (X + 0.008), 0.720, 2.140), (0.110, 0.055), "LightbarRed", (s, 0, 0))
        # Stone guards and lower front corner plates beside the cab
        b.box((s * 1.060, 0.790, Z0 - 0.003), (0.150, 0.640, 0.014), "DiamondPlate", bevel=0.004)
    b.box((1.103, 0.400, -0.620), (0.170, 0.030, 0.760), "DiamondPlate", bevel=0.006)        # curbside entry step
    b.box((1.060, 0.440, -0.620), (0.030, 0.110, 0.700), "BodyCladding", bevel=0.005)

    # Front brow: seven-head warning bar
    for i, x in enumerate((-0.930, -0.620, -0.310, 0.0, 0.310, 0.620, 0.930)):
        led_pod(b, (x, 2.585, Z0 - 0.008), (0.230, 0.098), "LightbarWhite" if i in (1, 3, 5) else "LightbarRed", (0, 0, -1))

    # Rear: two doors with windows, full-height handles, lamps, grab rails
    for s in (-1, 1):
        f = lambda x, y, o: (x, y, Z1 + o)
        poly = round_poly([(s * 0.012, 0.680), (s * 0.780, 0.680), (s * 0.780, 2.215), (s * 0.012, 2.215)], 0.030, 4)
        win = round_poly([(s * 0.180, 1.700), (s * 0.660, 1.700), (s * 0.660, 2.170), (s * 0.180, 2.170)], 0.050, 4)
        b.panel(offset_poly(poly, 0.008), [], f, "InteriorDark", (0, 0, 1), 0.0018, 0, 0.0005)
        b.panel(poly, [win], f, "BodyPaint", (0, 0, 1), 0.016, 0.0, 0.005, rim=True, hole_mat="BodyCladding")
        b.panel(offset_poly(win, 0.022), [win], f, "BodyCladding", (0, 0, 1), 0.021, 0.014, 0.003, rim=True)
        b.sheet(offset_poly(win, 0.004), lambda x, y, o: (x, y, Z1 + 0.008), "GlassTinted", (0, 0, 1))
        for y in (0.820, 1.500, 2.080):
            b.box((s * 0.790, y, Z1 + 0.014), (0.050, 0.090, 0.018), "ChromeTrim", bevel=0.005)
        b.sweep(smooth_path([(s * 0.085, 1.100, Z1 + 0.014), (s * 0.085, 1.120, Z1 + 0.055), (s * 0.085, 1.320, Z1 + 0.058), (s * 0.085, 1.540, Z1 + 0.055), (s * 0.085, 1.560, Z1 + 0.014)], 3), 0.011, "ChromeTrim", segs=8)
        for y, h, m in ((1.395, 0.150, "TaillightRed"), (1.225, 0.150, "AmberMarker"), (1.055, 0.150, "LightbarWhite")):
            led_pod(b, (s * 0.960, y, Z1 + 0.008), (0.220, h), m, (0, 0, 1))
        led_pod(b, (s * 0.960, 1.620, Z1 + 0.008), (0.220, 0.110), "LightbarRed", (0, 0, 1))
        for x, m in ((0.930, "LightbarRed"), (0.560, "AmberMarker"), (0.200, "LightbarWhite")):
            led_pod(b, (s * x, 2.585, Z1 + 0.008), (0.250, 0.098), m, (0, 0, 1))
        b.box((s * 0.930, 0.490, 3.352), (0.140, 0.110, 0.034), "InteriorDark", bevel=0.010)      # dock bumpers
        b.box((s * 0.620, 0.440, 3.24), (0.060, 0.090, 0.14), "BodyCladding", bevel=0.005)
    b.box((0, 0.570, Z1 + 0.004), (2.180, 0.190, 0.012), "DiamondPlate", bevel=0.004)             # kick plate
    b.box((0, 0.480, 3.292), (2.200, 0.130, 0.100), "DiamondPlate", bevel=0.010)
    b.box((0, 0.556, 3.300), (1.300, 0.026, 0.130), "DiamondPlate", bevel=0.006)                   # flip-up centre step
    b.sweep([(x, 0.556, 3.364) for x in (-0.64, 0, 0.64)], 0.010, "ChromeTrim", segs=8)
    b.box((0, 0.462, 3.350), (0.325, 0.172, 0.040), "BodyCladding", bevel=0.003)
    flat_decal(b, at, "PLATE", 0, 0.462, 3.375, 1)

    # Roof: A/C condenser, vent
    b.box((0, Y1 + 0.026, 0.80), (0.92, 0.068, 1.18), "BodyPaint", bevel=0.024, segs=2)
    for i in range(7):
        b.box((0, 2.7455, 0.38 + i * 0.14), (0.78, 0.009, 0.060), "BodyCladding", bevel=0.002)
    b.box((0, Y1 + 0.016, 2.30), (0.36, 0.036, 0.36), "InteriorTrim", bevel=0.010)

    # ---- Chassis and wheels -----------------------------------------------------------------------------------
    rt = 0.380
    for s in (-1, 1):
        b.box((s * 0.42, 0.455, 0.1), (0.085, 0.16, 6.20), "InteriorDark", bevel=0)
        wheel_well(b, s, -2.450, c.arch_y, c.arch_r, 0.54, 0.965)
        wheel_well(b, s, za, yc, ra, 0.52, X - 0.002)
        wheel(b, s * 0.845, -2.450, s, rt, 0.215, 0.212, "disc")
        wheel(b, s * 1.020, za, s, rt, 0.210, 0.212, "disc", dual=True)
    b.lathe([(0.050, -0.70), (0.050, 0.70)], (0, rt, -2.45), (1, 0, 0), "InteriorDark", segs=10)
    b.lathe([(0.060, -0.80), (0.060, 0.80)], (0, rt, za), (1, 0, 0), "InteriorDark", segs=10)
    b.ball((0, rt, za), 0.150, "InteriorDark", 12, 6)
    b.box((0, 0.66, -1.75), (1.60, 0.20, 1.30), "InteriorDark", bevel=0)

    def classify(p, n):
        if abs(n.x) > 0.55 and abs(p.x) > 0.90:
            cab = p.z < BOX_Z0
            if cab and p.y > 1.42:
                return None
            return (("C" if cab else "") + ("R" if n.x > 0 else "L"), lambda v: (v.z, v.y))
        if n.z > 0.8 and p.z > BOX_Z1 - 0.01:
            return ("REAR", lambda v: (v.x, v.y))
        if n.z < -0.8 and abs(p.z - BOX_Z0) < 0.01 and p.y > 2.055:
            return ("BROW", lambda v: (v.x, v.y))
        return None
    return b, at, classify


# =============================================================================
# ASSET 3: ENGINE 9 DETAIL KIT (Pierce Enforcer, visual_pivot space)
# =============================================================================

class KitSculpt(Sculpt):
    """V8 palette keys; near-identical V8 materials share a surface to pay for the new ones."""
    ALIAS = {"dark_steel": "steel", "rope": "white", "rubber": "black"}

    def _mi(self, key):
        return super()._mi(self.ALIAS.get(key, key))


E9_RED = (0.275, 0.0017, 0.0028)        # linear value of the V8 emblem's background


def e9_emblem():
    at = Atlas("V12_E9_DoorEmblem", 2048, 1024, E9_RED)
    r = Region(at, "ALL", 0, 0, 2048, 1024, 0.0, 1.0, 0.0, 0.5)
    shade = 1.06 - 0.22 * ((r.A - 0.5) * 1.6) ** 2 - 0.22 * ((r.Y * 2 - 0.5) * 1.3) ** 2
    r.view *= shade[..., None].astype(np.float32)
    gold = v8.gold_leaf(1024, 2048)
    d = r.rect(0.010, 0.990, 0.010, 0.490, 0.032)
    r.paint(r.sd(np.abs(d + 0.004) - 0.0042), gold)
    r.paint(r.sd(np.abs(d + 0.015) - 0.0014), gold)
    r.maltese(0.242, 0.250, 0.188, "9")
    r.text("PORTLAND", 0.715, 0.400, F_SERIF, "gold", width=0.47, outline=(BLACK, 0.0035))
    r.text("FIRE & RESCUE", 0.715, 0.298, F_SERIF, WHITE, width=0.47, outline=(BLACK, 0.0030))
    for s in (-1, 1):
        r.fill(0.715 + s * 0.140 - 0.095, 0.715 + s * 0.140 + 0.095, 0.2335, 0.2370, GOLD)
    r.paint(r.sd(np.abs(r.A - 0.715) + np.abs(r.Y - 0.2352) - 0.010), gold)
    r.text("ENGINE 9", 0.715, 0.130, F_SERIF, "gold", width=0.47, height=0.115, outline=(BLACK, 0.0045), shadow=((0.10, 0.0, 0.0), 0.005))
    return at.image()


def e9_chevrons():
    w = v8.REAR_PANEL_W
    at = Atlas("V12_E9_RearChevrons", 1024, 1024, E9_RED)
    r = Region(at, "ALL", 0, 0, 1024, 1024, -w / 2, w / 2, 2.50 - w, 2.50)
    r.chevrons(r.rect(-2, 2, -2, 4), 0.1524, (0.78, 0.035, 0.05), (0.98, 0.88, 0.05))
    return at.image()


def q2b_siren(b, q):
    """Federal Q2B: open slotted grille over a swept-vane rotor, ported stator drum, clutch and motor housing."""
    fwd = (0, 0, 1)                      # distances run rearward from the grille face
    # Bell mouth and throat, rolled rim
    b.lathe([(0.118, 0.118), (0.122, 0.030), (0.134, 0.004), (0.146, -0.004), (0.156, 0.002), (0.160, 0.014), (0.158, 0.036), (0.146, 0.050), (0.139, 0.058)],
            q, fwd, "chrome", segs=44, cap=False)
    # Ported stator drum
    b.lathe([(0.128, 0.056), (0.128, 0.150)], q, fwd, "black", segs=32, cap=False)
    for i in range(24):
        a = 2 * PI * i / 24
        b.box(q + Vector((math.cos(a) * 0.1335, math.sin(a) * 0.1335, 0.104)), (0.014, 0.013, 0.096), "chrome", R(0, 0, math.degrees(a)), 0.003)
    # Rear cone, clutch ring, finned motor can
    b.lathe([(0.126, 0.148), (0.146, 0.152), (0.150, 0.162), (0.146, 0.178), (0.122, 0.198), (0.100, 0.216), (0.100, 0.232), (0.106, 0.236), (0.106, 0.250), (0.099, 0.254),
             (0.099, 0.288), (0.103, 0.292), (0.103, 0.300), (0.099, 0.304), (0.099, 0.318), (0.103, 0.322), (0.103, 0.330), (0.099, 0.334), (0.099, 0.388),
             (0.088, 0.420), (0.054, 0.444), (0.012, 0.452)], q, fwd, "chrome", segs=40)
    for k in range(4):                   # cap bolts
        a = PI / 4 + k * PI / 2
        b.lathe([(0.008, 0.404), (0.008, 0.418), (0.004, 0.422)], q + Vector((math.cos(a) * 0.082, math.sin(a) * 0.082, 0)), fwd, "steel", segs=6)
    # Rotor: backplate, hub and twelve swept, pitched vanes
    b.lathe([(0.118, 0.096), (0.001, 0.096)], q, fwd, "black", segs=32, cap=False)
    b.lathe([(0.030, 0.095), (0.028, 0.040), (0.016, 0.026), (0.001, 0.024)], q, fwd, "steel", segs=20)
    for k in range(12):
        rows = []
        for t in np.linspace(0, 1, 5):
            rr, a = lerp(0.024, 0.114, t), 2 * PI * k / 12 + 0.85 * t * t
            rows.append([q + Vector((rr * math.cos(a + tw), rr * math.sin(a + tw), d)) for d, tw in ((0.034, 0.0), (0.060, 0.10), (0.090, 0.26))])
        b.grid(rows, "steel", (0, 0, -1))
    # Slotted grille: three hoops, ten slots, badge boss
    for rad, th in ((0.126, 0.0070), (0.092, 0.0042), (0.060, 0.0042)):
        b.sweep([q + Vector((math.cos(a) * rad, math.sin(a) * rad, -0.004)) for a in np.linspace(0, 2 * PI, 40, endpoint=False)], th, "chrome", segs=6, loop=True)
    for i in range(20):
        a = 2 * PI * i / 20
        b.box(q + Vector((math.cos(a) * 0.082, math.sin(a) * 0.082, -0.004)), (0.090, 0.0058, 0.012), "chrome", R(0, 0, math.degrees(a)), 0.002)
    b.lathe([(0.044, 0.010), (0.045, -0.010), (0.040, -0.017), (0.001, -0.019)], q, fwd, "chrome", segs=28)
    b.text("Q", 0.05, "red", T(q.x, q.y, q.z - 0.0197) @ R(0, 180, 0), 0.0008, Path(F_SERIF), width=0.040)
    # Pedestal
    b.box((q.x, 0.930, q.z + 0.200), (0.150, 0.085, 0.24), "chrome", bevel=0.012, segs=2)
    b.box((q.x, 0.985, q.z + 0.200), (0.110, 0.040, 0.18), "chrome", bevel=0.008)


def storz_cap(b, p, ax):
    """5 in steamer cap: flange, gasket, lugged Storz ring, domed cap with pull handle and keeper chain."""
    p, ax = Vector(p), Vector(ax)
    b.lathe([(0.104, 0.0), (0.104, 0.010), (0.098, 0.014)], p, ax, "chrome", segs=32)
    b.lathe([(0.072, 0.010), (0.072, 0.034)], p, ax, "black", segs=28, cap=False)
    b.lathe([(0.076, 0.030), (0.086, 0.034), (0.086, 0.058), (0.080, 0.064), (0.060, 0.072), (0.030, 0.077), (0.001, 0.078)], p, ax, "aluminum", segs=36)
    for k in range(3):
        a = PI / 2 + k * 2 * PI / 3
        b.box(p + Vector((math.cos(a) * 0.090, math.sin(a) * 0.090, 0.046)), (0.022, 0.036, 0.022), "aluminum", R(0, 0, math.degrees(a)), 0.005)
    b.sweep(smooth_path([p + Vector((-0.040, 0, 0.070)), p + Vector((-0.034, 0, 0.098)), p + Vector((0.034, 0, 0.098)), p + Vector((0.040, 0, 0.070))], 3), 0.0065, "chrome", segs=8)
    for k in range(4):
        a = PI / 4 + k * PI / 2
        b.lathe([(0.0075, 0.010), (0.0075, 0.018), (0.004, 0.021)], p + Vector((math.cos(a) * 0.092, math.sin(a) * 0.092, 0)), ax, "steel", segs=6)
    ch = [p + Vector((0.088, -0.010, 0.046)), p + Vector((0.104, -0.060, 0.050)), p + Vector((0.100, -0.112, 0.030)), p + Vector((0.086, -0.120, 0.006))]
    b.sweep(smooth_path(ch, 4), 0.0035, "steel", segs=6)


def discharge_valve(b, p, ax):
    """2.5 in brass discharge: chrome trim plate, brass body, rocker-lug cap and quarter-turn bleeder."""
    p, ax = Vector(p), Vector(ax)
    b.box(p + ax * 0.004, (0.190, 0.190, 0.008), "chrome", bevel=0.004)
    b.lathe([(0.052, 0.006), (0.052, 0.014), (0.042, 0.020), (0.040, 0.042)], p, ax, "brass", segs=24, cap=False)
    b.lathe([(0.044, 0.038), (0.049, 0.042), (0.049, 0.066), (0.045, 0.072), (0.022, 0.077), (0.001, 0.078)], p, ax, "brass", segs=28)
    for k in range(4):
        a = PI / 4 + k * PI / 2
        b.box(p + Vector((math.cos(a) * 0.052, math.sin(a) * 0.052, 0.054)), (0.016, 0.018, 0.020), "brass", R(0, 0, math.degrees(a)), 0.004)
    b.lathe([(0.009, 0.0), (0.009, 0.030)], p + Vector((0.074, -0.072, 0.008)), ax, "brass", segs=10)
    b.box(p + Vector((0.074, -0.056, 0.040)), (0.010, 0.046, 0.006), "red", bevel=0.002)


def grab_rail(b, pts, out, radius=0.0155):
    """Stainless rail on two flanged stanchions. `pts` = (bottom, top) on the skin, `out` = stand-off vector."""
    lo, hi, out = Vector(pts[0]), Vector(pts[1]), Vector(out)
    n = out.normalized()
    b.sweep(smooth_path([lo, lo + out * 0.72 + (hi - lo) * 0.012, lo + out + (hi - lo) * 0.06, lo + out + (hi - lo) * 0.5,
                         lo + out + (hi - lo) * 0.94, lo + out * 0.72 + (hi - lo) * 0.988, hi], 4), radius, "chrome", segs=12)
    for p in (lo, hi):
        b.lathe([(0.032, -0.004), (0.032, 0.005), (0.024, 0.009)], p, n, "chrome", segs=18)


def emit_e9(b, truck):
    """Same placements as v8.emit_livery; comments mark what V12 replaces or adds."""
    # ---- 1. Side markings ----------------------------------------------------------------------
    for s in (-1, 1):
        def band(ctrl, mat, off):
            P = []
            for (z0, a0, c0), (z1, a1, c1) in zip(ctrl, ctrl[1:]):
                n = max(2, int(math.hypot(z1 - z0, a1 - a0) / 0.08))
                P += [(lerp(z0, z1, i / n), lerp(a0, a1, i / n), lerp(c0, c1, i / n)) for i in range(n)]
            P.append(ctrl[-1])
            rows = [[(truck.side(s, lerp(a, c, q), z, off), lerp(a, c, q), z) for z, a, c in P] for q in np.linspace(0, 1, 4)]
            b.patch(rows, mat, [[(0, 0)] * len(P)] * 4, (s, 0, 0))
        g = 0.020
        for ctrl in ([(-3.96, 1.125, 1.285), (-2.90, 1.125, 1.285)],
                     [(-1.83, 1.125, 1.285), (-0.62, 1.125, 1.285), (-0.36, 1.555, 1.735), (4.62, 1.555, 1.735)]):
            band(ctrl, "white", 0.008)
            band([(z, a - g, a) for z, a, c in ctrl], "gold", 0.009)
            band([(z, c, c + g) for z, a, c in ctrl], "gold", 0.009)

        # Door emblem: V8 position and draping, V12 artwork
        z0, z1, y0, y1 = -2.35, -1.35, 1.312, 1.812
        rows, uvs = [], []
        for v in np.linspace(0, 1, 9):
            row, uvr = [], []
            for u in np.linspace(0, 1, 17):
                z, y = lerp(z0, z1, u), lerp(y0, y1, v)
                row.append((truck.side(s, y, z, 0.011), y, z))
                uvr.append((u if s < 0 else 1 - u, v))
            rows.append(row)
            uvs.append(uvr)
        b.patch(rows, "emblem", uvs, (s, 0, 0))

        xb = abs(truck.side(s, 2.50, 1.6, 0.006))
        b.text("PORTLAND FIRE & RESCUE", 0.12, "gold", T(s * xb, 2.505, 1.75) @ R(0, 90 * s, 0), 0.0015, v8.FONT_SERIF, width=2.30)

        # V12: diamond-plate running boards and cab steps. All below Y 0.745, where engine9_compartments.gd starts cutting doors
        def board(za, zb, x0, x1, y, kick=True):
            xm, w = (x0 + x1) / 2, x1 - x0
            b.box((s * xm, y - 0.016, (za + zb) / 2), (w, 0.032, zb - za), "diamond", bevel=0.005)
            b.sweep([(s * (x1 + 0.004), y - 0.018, z) for z in np.linspace(za, zb, 3)], 0.010, "chrome", ry=0.023, up=(0, 1, 0), rect=True)
            if kick:
                b.box((s * (x0 + 0.004), y + 0.045, (za + zb) / 2), (0.008, 0.100, zb - za - 0.02), "diamond", bevel=0.002)
            n = max(2, int((zb - za) / 0.75) + 1)
            for i in range(n):
                z = lerp(za + 0.10, zb - 0.10, i / (n - 1))
                b.box((s * (xm - 0.03), y - 0.060, z), (w - 0.05, 0.060, 0.045), "steel", bevel=0.005)
        board(-1.560, 1.660, 1.055, 1.185, 0.560)           # crew door, pump panel, L1/L2 and R1/R2 compartments
        board(-3.980, -3.180, 1.055, 1.185, 0.560)          # front door
        board(3.330, 4.600, 1.055, 1.185, 0.560)            # aft of the rear axle
        for za, zb in ((-3.860, -3.300), (-1.540, -0.980)):  # lower cab entry step on hangers
            b.box((s * 1.095, 0.332, (za + zb) / 2), (0.170, 0.030, zb - za), "diamond", bevel=0.005)
            b.sweep([(s * 1.184, 0.330, z) for z in (za, (za + zb) / 2, zb)], 0.008, "chrome", ry=0.021, up=(0, 1, 0), rect=True)
            for z in (za + 0.03, zb - 0.03):
                b.box((s * 1.095, 0.440, z), (0.150, 0.210, 0.014), "steel", bevel=0.003)

        # V12: stainless grab rails beside both cab doors
        for z, ya, yb in ((-2.500, 1.340, 2.140), (-0.745, 1.330, 2.180)):
            lo, hi = truck.side(s, ya, z, 0.0), truck.side(s, yb, z, 0.0)
            x = s * max(abs(lo), abs(hi))
            grab_rail(b, ((x, ya, z), (x, yb, z)), (s * 0.062, 0, 0))

    # ---- 2. Rear chevron panel -------------------------------------------------------------------
    pw, py0, py1, zf = v8.REAR_PANEL_W, 0.92, 2.50, 4.715
    b.box((0, (py0 + py1) / 2, (4.630 + zf) / 2), (pw + 0.02, py1 - py0 + 0.02, zf - 4.630), "aluminum", bevel=0.006)
    v0 = 1.0 - (py1 - py0) / pw
    b.patch([[(-pw / 2, py0, zf + 0.003), (pw / 2, py0, zf + 0.003)], [(-pw / 2, py1, zf + 0.003), (pw / 2, py1, zf + 0.003)]],
            "chevrons", [[(0, v0), (1, v0)], [(0, 1), (1, 1)]], (0, 0, 1))
    b.box((0, 2.33, zf + 0.007), (1.02, 0.20, 0.012), "red", bevel=0.004)
    b.text("ENGINE 9", 0.15, "gold", T(0, 2.33, zf + 0.0145), 0.0015, Path(F_SERIF), width=0.88)
    for s in (-1, 1):
        # Lens stack: positions are shared with engine9_controller.gd's glow faces, keep them
        for y, m in ((1.52, "lens_red"), (1.34, "lens_amber"), (1.16, "lens_clear"), (2.33, "lens_red")):
            b.box((s * 0.90, y, zf + 0.012), (0.190, 0.150, 0.022), "chrome", bevel=0.008, segs=2)
            b.box((s * 0.90, y, zf + 0.026), (0.160, 0.120, 0.016), m, bevel=0.007, segs=2)
        b.sweep(smooth_path([(s * 0.70, 1.10, zf), (s * 0.70, 1.13, zf + 0.055), (s * 0.70, 1.55, zf + 0.060),
                             (s * 0.70, 2.02, zf + 0.055), (s * 0.70, 2.05, zf)], 6), 0.016, "chrome", segs=12)
    # V12: tread-plate tailboard (same envelope), rear steamer and twin discharges between the lens groups
    b.box((0, 0.735, 4.745), (2.02, 0.040, 0.17), "diamond", bevel=0.008)
    b.sweep([(x, 0.735, 4.824) for x in (-1.005, 0, 1.005)], 0.006, "chrome", ry=0.019, up=(0, 1, 0), rect=True)
    b.box((0, 0.838, zf + 0.002), (2.02, 0.150, 0.008), "diamond", bevel=0.003)
    storz_cap(b, (-0.873, 1.925, zf + 0.003), (0, 0, 1))
    for y in (1.800, 2.060):
        discharge_valve(b, (0.873, y, zf + 0.003), (0, 0, 1))

    # ---- 3. Front bumper: trash-line tray, Q2B, Grover horns -------------------------------------
    x0, x1, zt0, zt1, yb, yt = -0.545, 0.545, -4.745, -4.17, 0.885, 1.185
    b.box((0, yb + 0.010, (zt0 + zt1) / 2), (x1 - x0, 0.020, zt1 - zt0), "aluminum", bevel=0.004)
    b.box((0, (yb + yt) / 2, zt0), (x1 - x0, yt - yb, 0.018), "aluminum", bevel=0.005)
    b.box((0, (yb + yt) / 2, zt1), (x1 - x0, yt - yb, 0.018), "aluminum", bevel=0.005)
    for x in (x0, x1):
        b.box((x, (yb + yt) / 2, (zt0 + zt1) / 2), (0.018, yt - yb, zt1 - zt0), "aluminum", bevel=0.005)
    b.box((0, 1.148, (zt0 + zt1) / 2), (x1 - x0 - 0.02, 0.040, zt1 - zt0 - 0.02), "rubber", bevel=0.004)
    for i in range(4):
        with b.at(T(-0.02, 1.166, zt0 + 0.082 + i * 0.128)):
            v8.emit_flat_fold(b, 0.44, 3, 0.036, 0.116, "hose_red")
    with b.at(T(-0.17, 1.316, -4.46) @ R(90, 0, 0)):
        v8.emit_nozzle(b)
    b.text("E9", 0.16, "red", T(0, 1.035, zt0 - 0.0105) @ R(0, 180, 0), 0.0015, Path(F_SERIF), width=0.22)
    q2b_siren(b, Vector((-0.735, 1.105, -4.76)))
    for x, l, y in ((0.640, 0.54, 1.06), (0.800, 0.46, 1.06)):
        prof = [(0.072, 0.000), (0.076, 0.004), (0.070, 0.012), (0.052, 0.045), (0.036, 0.095), (0.026, 0.170), (0.019, l - 0.10), (0.017, l - 0.05)]
        b.lathe(prof, (x, y, -4.74), (0, 0, 1), "chrome", segs=32)
        b.lathe([(0.064, 0.0005), (0.040, 0.030), (0.020, 0.080)], (x, y, -4.742), (0, 0, 1), "black", segs=24)
        b.lathe([(0.030, 0), (0.038, 0.006), (0.038, 0.034), (0.030, 0.040)], (x, y, -4.74 + l - 0.055), (0, 0, 1), "chrome", segs=24)
        for z in (-4.60, -4.74 + l - 0.09):
            b.box((x, 0.970, z), (0.030, 0.160, 0.030), "chrome", bevel=0.005)

    # ---- 4. Roof: lightbars, Opticom, crosslay, supply bed ----------------------------------------
    def lightbar(y, z, w, h=0.135, d=0.34):
        b.box((0, y + 0.018, z), (w, 0.036, d), "chrome", bevel=0.010, segs=2)
        n = 8
        cell = (w - 0.03) / n
        for i in range(n):
            x = -w / 2 + 0.015 + cell * (i + 0.5)
            m = "lens_red" if i in (0, 1, 6, 7) else ("lens_clear" if i in (2, 5) else "lens_amber" if i == 3 else "lens_red")
            b.box((x, y + 0.036 + (h - 0.036) / 2, z), (cell - 0.008, h - 0.036, d - 0.016), m, bevel=0.022, segs=2)
            b.box((x, y + 0.036 + (h - 0.036) / 2, z - d / 2 + 0.006), (cell - 0.05, 0.034, 0.012), "chrome", bevel=0.003)
        b.box((0, y + h - 0.004, z), (w - 0.02, 0.014, 0.070), "chrome", bevel=0.005)
        for s in (-1, 1):
            b.box((s * (w / 2 - 0.004), y + 0.060, z), (0.020, 0.090, d - 0.05), "chrome", bevel=0.007)
    lightbar(2.595, -3.185, 2.01, 0.155, 0.40)
    lightbar(2.940, -1.760, 1.90, 0.160, 0.42)
    # V12: 3M Opticom emitter, lens recessed in a hooded pod on the centre of the forward bar
    yo, zo = 2.795, -3.300
    f = lambda x, y, o: (x, yo + y, zo - o)
    shell, mouth = round_poly([(-0.098, -0.045), (0.098, -0.045), (0.098, 0.045), (-0.098, 0.045)], 0.016, 4), round_poly([(-0.080, -0.030), (0.080, -0.030), (0.080, 0.030), (-0.080, 0.030)], 0.010, 4)
    b.panel(shell, [mouth], f, "black", (0, 0, -1), 0.050, 0.008, 0.004, rim=True)
    b.box((0, yo, zo + 0.050), (0.196, 0.090, 0.110), "black", bevel=0.014, segs=2)
    b.box((0, yo, zo - 0.014), (0.152, 0.052, 0.012), "lens_clear", bevel=0.005)
    for x in np.linspace(-0.060, 0.060, 7):
        b.box((x, yo, zo - 0.0215), (0.0035, 0.050, 0.004), "chrome", bevel=0)
    b.box((0, yo + 0.050, zo - 0.030), (0.200, 0.008, 0.070), "black", bevel=0.003)
    b.box((0, yo - 0.050, zo + 0.040), (0.090, 0.018, 0.080), "chrome", bevel=0.004)

    ys = 2.845
    for z in (0.02, 0.36, 0.70):
        b.box((0, ys + 0.115, z), (1.78, 0.23, 0.012), "aluminum", bevel=0.003)
    b.box((0, ys + 0.006, 0.36), (1.78, 0.012, 0.68), "aluminum", bevel=0.003)
    for zc, m in ((0.19, "hose_red"), (0.53, "hose_yellow")):
        for dz in (-0.078, 0.078):
            with b.at(T(0, ys + 0.014, zc + dz)):
                v8.emit_flat_fold(b, 0.80, 5, 0.040, 0.145, m)
        with b.at(T(0.50, ys + 0.246, zc) @ R(90, 0, 0)):
            v8.emit_nozzle(b)
    pitch, lanes, hw = 0.066, 21, 0.045
    fold = [(z, 2.856 + hw, x) for x, z in ((y - pitch * lanes / 2, -q) for q, y, _ in v8.serpentine(1.50, pitch / 2, lanes, pitch, 5))]
    b.sweep([(x, y, z + 2.52) for z, y, x in fold], pitch * 0.40, "hose_yellow", ry=hw, up=(0, 1, 0), rect=True)
    for x in (-0.735, 0.735):
        b.box((x, 2.905, 2.52), (0.014, 0.130, 3.24), "aluminum", bevel=0.003)
    for z in (0.90, 4.14):
        b.box((0, 2.880, z), (1.484, 0.080, 0.014), "aluminum", bevel=0.003)
    v8.emit_coupling(b, (0.40, 3.000, 3.72), (0, 0, 1), 0.050)

    # ---- 5. Officer-side ground ladder -----------------------------------------------------------
    xl = abs(truck.side(1, 2.15, 2.2, 0.012))
    with b.at(T(xl, 1.835, 2.28) @ R(0, 90, 0) @ Matrix.Diagonal((1, 1, 0.62, 1))):
        v8.emit_ladder(b, 4.50, spurs=True)


def build_e9(path):
    v8.new_scene()
    truck = v8.TruckShell()
    b = KitSculpt("pfr_engine9_livery_kit")
    emit_e9(b, truck)
    images = common_images()
    images.update(emblem=e9_emblem(), chevrons=e9_chevrons())
    mats = {}
    for k in b.mats:
        if k == "diamond":
            col, metal, rough, ex = VEHICLE_MATS["DiamondPlate"]
        elif k in ("emblem", "chevrons"):
            col, metal, rough, ex = None, 0.0, 0.24 if k == "emblem" else 0.32, {"tex": k, "coat": 0.6}
        else:
            col, metal, rough, e = v8.PALETTE[k]
            if k == "chrome":
                rough = 0.07
            ex = {"emit": col, "k": e["emit"]} if "emit" in e else {}
        mats[k] = bsdf_material("PFR_" + k, col, metal, rough, ex, images)
    export(b.finish_object(mats, weld=False), path)


# =============================================================================
# VERIFICATION
# =============================================================================

def read_glb(path):
    """Geometry in Godot axes plus decoded textures, straight from the exported file."""
    raw = Path(path).read_bytes()
    n = struct.unpack("<I", raw[12:16])[0]
    g = json.loads(raw[20:20 + n])
    blob = raw[28 + n:]

    def view(i):
        v = g["bufferViews"][i]
        o = v.get("byteOffset", 0)
        return blob[o:o + v["byteLength"]]

    def acc(i, dt, w):
        a = g["accessors"][i]
        o = a.get("byteOffset", 0)
        return np.frombuffer(view(a["bufferView"])[o:], dt, a["count"] * w).reshape(-1, w)
    idx_t = {5121: np.uint8, 5123: np.uint16, 5125: np.uint32}
    V, F, surf, off = [], [], 0, 0
    for m in g["meshes"]:
        for p in m["primitives"]:
            v = acc(p["attributes"]["POSITION"], np.float32, 3)
            i = acc(p["indices"], idx_t[g["accessors"][p["indices"]]["componentType"]], 1).reshape(-1, 3)
            V.append(v)
            F.append(i.astype(np.int64) + off)
            off += len(v)
            surf += 1
    images = {}
    for im in g.get("images", []):
        with tempfile.TemporaryDirectory() as td:
            fp = os.path.join(td, "i.png")
            Path(fp).write_bytes(view(im["bufferView"]))
            bi = bpy.data.images.load(fp)
            bi.colorspace_settings.name = "Non-Color"
            a = np.empty(len(bi.pixels), np.float32)
            bi.pixels.foreach_get(a)
            images[im["name"]] = (tuple(bi.size), a.reshape(-1, 4)[:, :3].max(0) * 255.0, a.reshape(-1, 4)[:, :3].std() * 255.0)
            bpy.data.images.remove(bi)
    transforms = [nd for nd in g["nodes"] if any(k in nd for k in ("matrix", "translation", "rotation", "scale"))]
    return np.concatenate(V), np.concatenate(F), surf, images, transforms


def tray_hits(v, f):
    """Triangles of the truck that enter the volume swept by the tray between stowed and +1.45 m."""
    tv = read_glb(TRAY_GLB)[0]
    lo, hi = tv.min(0) + np.array(TRAY_POS), tv.max(0) + np.array(TRAY_POS)
    hi[2] += TRAY_SLIDE
    c, h = (lo + hi) / 2, (hi - lo) / 2
    p = v[f] - c                                  # separating-axis test, triangle against box
    alive = np.all((p.min(1) < h) & (p.max(1) > -h), 1)
    p = p[alive]
    e = np.stack([p[:, 1] - p[:, 0], p[:, 2] - p[:, 1], p[:, 0] - p[:, 2]], 1)
    sep = np.zeros(len(p), bool)
    nrm = np.cross(e[:, 0], e[:, 1])
    sep |= np.abs((nrm * p[:, 0]).sum(1)) > (np.abs(nrm) * h).sum(1)
    for i in range(3):
        for k in np.eye(3):
            ax = np.cross(e[:, i], k)
            d = np.einsum("nij,nj->ni", p, ax)
            r = (np.abs(ax) * h).sum(1)
            sep |= (d.min(1) > r) | (d.max(1) < -r)
    hits = int((~sep).sum())
    # Clearance: nearest truck surface to the tray box on each side, inside the bed
    bed = v[(v[:, 2] > 0.80) & (v[:, 2] < 2.96) & (v[:, 1] > lo[1]) & (v[:, 1] < hi[1])]
    side = np.abs(bed[:, 0]).min() - hi[0]
    inside = v[(np.abs(v[:, 0]) < hi[0]) & (v[:, 2] > lo[2]) & (v[:, 2] < hi[2])]
    return hits, (lo, hi), side, lo[1] - inside[inside[:, 1] <= lo[1] + 1e-4][:, 1].max(), inside[inside[:, 1] > hi[1] - 1e-4][:, 1].min() - hi[1]


SPEC = {        # file: (L, W, H) or None, max surfaces, max triangles
    "v11_chief_c4_truck.glb": ((5.95, 2.08, 2.15), 16, 48000),
    "v11_amr_ambulance.glb": ((6.75, 2.38, 2.75), 16, 48000),
    "pfr_engine9_livery_kit.glb": (None, 20, 90000),
}


def verify(path):
    v, f, surf, images, moved = read_glb(path)
    dims, max_surf, max_tris = SPEC[path.name]
    lo, hi = v.min(0), v.max(0)
    bad = []

    def check(ok, msg):
        if not ok:
            bad.append(msg)
    print(f"\n{path.name}: {path.stat().st_size / 1e6:.2f} MB, {len(f):,} tris, {surf} surfaces")
    print("  X %.4f..%.4f  Y %.4f..%.4f  Z %.4f..%.4f" % (lo[0], hi[0], lo[1], hi[1], lo[2], hi[2]))
    check(surf <= max_surf, f"{surf} surfaces")
    check(len(f) <= max_tris, f"{len(f)} tris")
    check(np.isfinite(v).all(), "non-finite vertices")
    check(not moved, "node carries a transform")
    if dims:
        got = (hi[2] - lo[2], hi[0] - lo[0], hi[1] - lo[1])
        check(all(abs(a - b) < 0.002 for a, b in zip(got, dims)), "size L %.4f W %.4f H %.4f != %s" % (*got, dims))
        check(abs(lo[1]) < 1e-4, f"min_y {lo[1]:.5f}")
        check(abs(lo[0] + hi[0]) < 0.002 and abs(lo[2] + hi[2]) < 0.002, "not centred")
    else:
        # The kit hangs on the truck. Its datum (tyre contact at Y = 0) is the node origin, nothing in it touches the road.
        print(f"  datum: node origin = visual_pivot origin (tyres at Y 0.000); lowest kit part is the entry step at Y {lo[1]:.3f}")
        check(0.25 < lo[1] < 0.40, f"lowest part at {lo[1]:.3f}")
    for name, (size, mx, dev) in images.items():
        print(f"  tex {name:26s} {size[0]}x{size[1]}  max RGB {mx[0]:.0f},{mx[1]:.0f},{mx[2]:.0f}  std {dev:.1f}")
        check(mx.max() > 100 and dev > 1.0, f"texture {name} is black or flat")
    check(images, "no textures")
    if path.name == "v11_chief_c4_truck.glb":
        hits, (a, c), side, below, above = tray_hits(v, f)
        print("  tray swept box X +-%.3f  Y %.3f..%.3f  Z %.3f..%.3f: %d truck triangles inside | clearance sides %.1f mm, floor %.1f mm, header %.1f mm" % (
            c[0], a[1], c[1], a[2], c[2], hits, side * 1000, below * 1000, above * 1000))
        check(hits == 0, f"{hits} triangles in the tray's path")
    print("  PASS" if not bad else "  FAIL: " + "; ".join(bad))
    return not bad


# =============================================================================
# DRIVER
# =============================================================================

def common_images():
    dn, dorm = diamond_plate_maps()
    return {"diamond": packed_image("V12_DiamondPlate_Normal", dn, False),
            "diamond_orm": packed_image("V12_DiamondPlate_ORM", dorm, False),
            "tread": packed_image("V12_TireTread_Normal", tread_normal(), False)}


def finish_vehicle(b, at, classify, path):
    b.project_paint(at, classify)
    images = common_images()
    images["paint"] = at.image()
    mats = {k: bsdf_material(k, *VEHICLE_MATS[k], images) for k in b.mats}
    export(b.finish_object(mats), path)


OUT_DIR = Path(os.environ.get("V12_OUT", OUT))        # set V12_OUT to build somewhere else for a dry run
ASSETS = {
    "c4": ("v11_chief_c4_truck.glb", lambda p: finish_vehicle(*build_c4(), p)),
    "amr": ("v11_amr_ambulance.glb", lambda p: finish_vehicle(*build_amr(), p)),
    "e9": ("pfr_engine9_livery_kit.glb", build_e9),
}


def main():
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    done = []
    for key in args or ASSETS:
        name, fn = ASSETS[key]
        fn(OUT_DIR / name)
        done.append(OUT_DIR / name)
    print("\n=== V12 hero apparatus: verification ===")
    if not all([verify(p) for p in done]):
        sys.exit(1)
    print("\nAll checks passed.")


if __name__ == "__main__":
    try:
        main()
    except Exception:       # Blender otherwise exits 0 on a Python error
        import traceback
        traceback.print_exc()
        sys.stdout.flush()
        sys.exit(1)
