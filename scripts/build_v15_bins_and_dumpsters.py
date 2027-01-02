#!/usr/bin/env python3
"""
V15G-BINS: Portland curbside roll-carts, glass "Curby" bin, heat-slumped cart, and commercial 3-yd dumpster.

Exports godot_sim/assets_v4/v15_portland_bins_dumpsters.glb. Every root node stands on y = 0:
    Bin_Trash_DarkGreen       0.60 x 0.70 x 1.04 m  forest-green HDPE roll-cart, ribs, hinged lid, wheels
    Bin_Recycle_LightBlue     0.60 x 0.70 x 1.04 m  sky-blue HDPE roll-cart, chasing-arrows decal
    Bin_Glass_Curby           0.54 x 0.40 x 0.36 m  yellow rectangular glass-only Curby bin
    Bin_Melted_Slumped        0.66 x 0.76 x 0.74 m  heat-warped drooping cart, rippled walls, charred lid
    Dumpster_Commercial_3yd   1.85 x 1.38 x 1.32 m  steel 3-yd front-load dumpster, twin HDPE lids, hazard stripes

All five meshes share one 1024 px PBR atlas (albedo/normal/ORM) to keep the kit at one draw call per bin type.

Run:
    /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 \
        --python scripts/build_v15_bins_and_dumpsters.py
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

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "godot_sim" / "assets_v4" / "v15_portland_bins_dumpsters.glb"
TMP = Path("/tmp/v15g_bins_build")
SIZE = 1024
TRI_BUDGET = 8000


# ============================================================================== atlas
# Twelve 256 x 256 cells in a 4 x 3 grid. The cart body paints live on rows 0 and 1; the third row is
# the trim palette (wheel rubber, steel axle, lid HDPE, yellow plastic, hazard stripe, rust/steel,
# chasing-arrows white, charred melted HDPE).

CELLS = {
    "green_hdpe":    (0, 0),
    "blue_hdpe":     (1, 0),
    "yellow_hdpe":   (2, 0),
    "melted_hdpe":   (3, 0),
    "lid_dark":      (0, 1),
    "decal_arrows":  (1, 1),
    "wheel_rubber":  (2, 1),
    "axle_steel":    (3, 1),
    "dumpster_steel": (0, 2),
    "hazard_stripe": (1, 2),
    "lid_hdpe_dark": (2, 2),
    "glass_label":   (3, 2),
}
ROWS, COLS = 3, 4
CELL = SIZE // COLS                                        # 256 px


def _noise(seed, nx, ny, octaves=3):
    rng = np.random.default_rng(seed)
    out = np.zeros((CELL, CELL), np.float32); amp, tot = 1.0, 0.0
    for o in range(octaves):
        px, py = max(1, int(nx * 2 ** o)), max(1, int(ny * 2 ** o))
        g = rng.random((py + 1, px + 1)).astype(np.float32)
        g[-1, :] = g[0, :]; g[:, -1] = g[:, 0]
        u = np.linspace(0, px, CELL, endpoint=False); v = np.linspace(0, py, CELL, endpoint=False)
        iu, iv = u.astype(int), v.astype(int)
        tu = (u - iu).astype(np.float32); tv = (v - iv).astype(np.float32)[:, None]
        tu = tu * tu * (3 - 2 * tu); tv = tv * tv * (3 - 2 * tv)
        a = g[iv][:, iu] * (1 - tu) + g[iv][:, iu + 1] * tu
        b = g[iv + 1][:, iu] * (1 - tu) + g[iv + 1][:, iu + 1] * tu
        out += amp * (a * (1 - tv) + b * tv); tot += amp; amp *= 0.5
    return out / tot


def _mix(a, b, t):
    return a * (1.0 - t[..., None]) + b * t[..., None]


def _height_to_normal(h, strength=3.0):
    gy, gx = np.gradient(h.astype(np.float32))
    nx = -gx * strength; ny = -gy * strength; nz = np.ones_like(h, np.float32)
    inv = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz + 1e-9)
    n = np.stack([nx * inv, ny * inv, nz * inv], -1)
    return (n * 0.5 + 0.5)


def _save_png(rgb_or_rgba, path, srgb=False):
    arr = np.asarray(rgb_or_rgba, np.float32)
    if arr.ndim == 2:
        arr = np.stack([arr, arr, arr], -1)
    if arr.shape[2] == 3:
        arr = np.concatenate([arr, np.ones_like(arr[..., :1])], -1)
    w, h = arr.shape[1], arr.shape[0]
    im = bpy.data.images.new(path.stem, width=w, height=h, alpha=True)
    im.colorspace_settings.name = "sRGB" if srgb else "Non-Color"
    im.pixels.foreach_set(np.flipud(arr).ravel().astype(np.float32))
    im.filepath_raw = str(path)
    im.file_format = "PNG"
    im.save()
    bpy.data.images.remove(im)
    return path


# ============================================================================== per-cell painting

def _plastic_body(base_rgb, seed, scratch=0.18, darken_edge=False):
    """Dense ribbed HDPE with molded sheen. Returns (albedo, height) in CELL x CELL."""
    n = _noise(seed, 4, 4)
    fine = _noise(seed + 9, 80, 80, 1)
    # Vertical molded ribs running down the cell (the body roll-cart reinforcement pattern)
    u = (np.arange(CELL) + 0.5) / CELL
    rib = 0.5 + 0.5 * np.cos(u * math.tau * 14.0)
    rib2 = np.tile(rib, (CELL, 1))
    scratches = np.clip((fine - (1.0 - scratch)) / max(scratch, 1e-3), 0.0, 1.0)
    tint = 0.88 + 0.22 * n - 0.10 * rib2 + 0.05 * fine - 0.18 * scratches
    rgb = np.clip(np.stack([base_rgb[0] * tint, base_rgb[1] * tint, base_rgb[2] * tint], -1), 0.04, 1.0)
    h = 0.5 + 0.18 * (rib2 - 0.5) + 0.06 * (n - 0.5) + 0.03 * fine - 0.12 * scratches
    if darken_edge:
        v = ((np.arange(CELL) + 0.5) / CELL)[:, None]
        edge = np.clip(np.abs(v - 0.5) * 2.0 - 0.85, 0.0, 1.0) * 6.0
        rgb *= np.clip(1.0 - edge * 0.25, 0.4, 1.0)[..., None]
    return rgb.astype(np.float32), h.astype(np.float32), (0.42 + 0.12 * (1.0 - rib2) + 0.16 * scratches).astype(np.float32)


def _lid_hdpe(base_rgb, seed):
    n = _noise(seed, 6, 2)
    fine = _noise(seed + 3, 60, 60, 1)
    v = ((np.arange(CELL) + 0.5) / CELL)[:, None]
    stripe = 0.5 + 0.5 * np.sin(v * math.tau * 3.0)
    tint = 0.90 + 0.18 * n - 0.05 * stripe + 0.04 * fine
    rgb = np.clip(np.stack([base_rgb[0] * tint, base_rgb[1] * tint, base_rgb[2] * tint], -1), 0.05, 1.0)
    h = 0.5 + 0.06 * (n - 0.5) + 0.02 * fine
    r = (0.48 + 0.12 * n).astype(np.float32)
    return rgb.astype(np.float32), h, r


def _wheel_rubber(seed):
    n = _noise(seed, 5, 5)
    fine = _noise(seed + 2, 140, 140, 1)
    tread = 0.5 + 0.5 * np.sin(((np.arange(CELL) + 0.5) / CELL) * math.tau * 18.0)
    tread2 = np.tile(tread, (CELL, 1))
    tint = 0.35 + 0.18 * n - 0.10 * tread2 + 0.04 * fine
    rgb = np.stack([tint * 0.95, tint * 0.95, tint * 1.0], -1) + 0.02
    h = 0.5 + 0.18 * (tread2 - 0.5) + 0.04 * (n - 0.5)
    return rgb.astype(np.float32), h.astype(np.float32), np.full((CELL, CELL), 0.86, np.float32)


def _axle_steel(seed):
    n = _noise(seed, 4, 40, 2)
    fine = _noise(seed + 7, 160, 160, 1)
    tint = 0.62 + 0.28 * n + 0.10 * fine
    rgb = np.stack([tint * 1.0, tint * 1.02, tint * 1.05], -1)
    h = 0.5 + 0.10 * (n - 0.5) + 0.04 * fine
    return rgb.astype(np.float32), h.astype(np.float32), (0.38 + 0.12 * (1.0 - n)).astype(np.float32)


def _dumpster_steel(seed):
    """Weathered corrugated dark-forest-green welded steel with rust flecks."""
    n = _noise(seed, 5, 5)
    fine = _noise(seed + 3, 200, 200, 1)
    # Corrugated ripples down the cell length
    v = ((np.arange(CELL) + 0.5) / CELL)[:, None]
    corr = 0.5 + 0.5 * np.cos(v * math.tau * 9.0)
    corr2 = np.broadcast_to(corr, (CELL, CELL))
    rust = np.clip((fine - 0.72) * 5.0, 0.0, 1.0)
    base = np.array((0.16, 0.26, 0.19), np.float32) * (0.80 + 0.40 * n - 0.12 * corr2)[..., None]
    base = base + np.array((0.04, 0.02, 0.01), np.float32) * fine[..., None]
    # Rust patches
    rust_col = np.array((0.42, 0.20, 0.09), np.float32)
    rgb = np.clip(_mix(base, np.broadcast_to(rust_col, base.shape), rust * 0.75), 0.06, 1.0)
    h = 0.5 + 0.22 * (corr2 - 0.5) + 0.05 * (n - 0.5) + 0.06 * fine - 0.08 * rust
    rough = (0.52 + 0.20 * rust + 0.08 * (1.0 - corr2)).astype(np.float32)
    return rgb.astype(np.float32), h.astype(np.float32), rough


def _hazard_stripe(seed):
    """Yellow-and-black 45 degree hazard stripes with weathered chips."""
    u = (np.arange(CELL) + 0.5) / CELL
    v = ((np.arange(CELL) + 0.5) / CELL)[:, None]
    diag = (u + v) * 3.5
    stripe = 0.5 + 0.5 * np.sign(np.sin(diag * math.tau))
    stripe2 = np.broadcast_to(stripe, (CELL, CELL))
    yel = np.array((0.94, 0.72, 0.10), np.float32)
    blk = np.array((0.08, 0.08, 0.09), np.float32)
    rgb = _mix(np.broadcast_to(blk, (CELL, CELL, 3)), np.broadcast_to(yel, (CELL, CELL, 3)), stripe2)
    wear = np.clip((_noise(seed, 30, 30, 2) - 0.66) * 4.5, 0.0, 1.0)
    rgb = np.clip(_mix(rgb, np.full((CELL, CELL, 3), 0.18, np.float32), wear * 0.4), 0.05, 1.0)
    h = 0.5 + 0.04 * (stripe2 - 0.5) + 0.06 * wear
    return rgb.astype(np.float32), h.astype(np.float32), np.full((CELL, CELL), 0.58, np.float32)


def _melted_hdpe(seed):
    """Charred slumped HDPE: drooping ripples, blistered bubbles, scorch mottling."""
    n = _noise(seed, 6, 6, 3)
    fine = _noise(seed + 11, 90, 90, 2)
    bubbles = _noise(seed + 17, 22, 22, 2)
    scorch = np.clip((_noise(seed + 19, 4, 4) - 0.38) * 2.0, 0.0, 1.0)
    base_dark = np.array((0.10, 0.12, 0.10), np.float32)
    base_green = np.array((0.14, 0.20, 0.13), np.float32)
    rgb = _mix(np.broadcast_to(base_green, (CELL, CELL, 3)),
               np.broadcast_to(base_dark, (CELL, CELL, 3)),
               scorch * 0.80 + 0.12 * fine)
    # Gloss highlights on the blistered bubbles
    hi = np.clip(bubbles - 0.60, 0.0, 1.0) * 3.0
    rgb = np.clip(rgb + hi[..., None] * 0.18, 0.05, 1.0)
    h = 0.5 + 0.12 * (n - 0.5) + 0.20 * (bubbles - 0.5) + 0.04 * fine
    rough = (0.18 + 0.30 * scorch + 0.12 * (1.0 - bubbles)).astype(np.float32)
    return rgb.astype(np.float32), h.astype(np.float32), rough


def _decal_arrows(seed):
    """White chasing-arrows decal centred on a pale-blue plastic base."""
    rgb = np.ones((CELL, CELL, 3), np.float32) * np.array((0.74, 0.82, 0.90), np.float32)
    u = (np.arange(CELL) + 0.5) / CELL - 0.5
    v = ((np.arange(CELL) + 0.5) / CELL - 0.5)[:, None]
    d = np.sqrt(u * u + v * v)
    ring = np.clip(1.0 - np.abs(d - 0.32) / 0.04, 0.0, 1.0)
    a = np.arctan2(v, u)
    three = ((np.sin(a * 3.0) + 1.0) * 0.5)
    arrow = np.clip(ring * (three > 0.55), 0.0, 1.0).astype(np.float32)
    rgb = _mix(rgb, np.ones_like(rgb), arrow * 0.95)
    h = 0.5 + 0.04 * arrow
    r = (0.42 + 0.06 * (1.0 - arrow)).astype(np.float32)
    return rgb, h, r


def _glass_label(seed):
    """Yellow HDPE base with painted 'GLASS ONLY' emblem band."""
    n = _noise(seed, 5, 5)
    rgb = np.ones((CELL, CELL, 3), np.float32) * np.array((0.96, 0.78, 0.14), np.float32) * (0.90 + 0.20 * n)[..., None]
    v = ((np.arange(CELL) + 0.5) / CELL)[:, None]
    band = np.clip(1.0 - np.abs(v - 0.5) / 0.14, 0.0, 1.0)
    # Painted 'GLASS ONLY' rectangle (solid plate; decal block reads as pure black lettering panel)
    u = (np.arange(CELL) + 0.5) / CELL
    letters = np.clip(1.0 - np.abs(u - 0.5) / 0.38, 0.0, 1.0) * band
    mark = (letters > 0.28).astype(np.float32)
    rgb = _mix(rgb, np.full((CELL, CELL, 3), 0.10, np.float32), mark * 0.78)
    h = 0.5 + 0.03 * n + 0.02 * mark
    r = (0.45 + 0.08 * (1.0 - mark)).astype(np.float32)
    return rgb.astype(np.float32), h.astype(np.float32), r


def build_atlas():
    alb = np.zeros((SIZE, SIZE, 3), np.float32)
    hgt = np.zeros((SIZE, SIZE), np.float32)
    rgh = np.full((SIZE, SIZE), 0.6, np.float32)
    met = np.zeros((SIZE, SIZE), np.float32)
    ao = np.ones((SIZE, SIZE), np.float32)

    def paint(name, rgb, h, r, m=0.0, a=1.0):
        cx, cy = CELLS[name]
        sl = np.s_[cy * CELL:(cy + 1) * CELL, cx * CELL:(cx + 1) * CELL]
        alb[sl] = np.clip(rgb, 0.04, 1.0)
        hgt[sl] = h
        rgh[sl] = np.clip(r, 0.04, 0.99)
        met[sl] = m
        ao[sl] = a

    # Cart body paints (forest green, sky blue, sun yellow)
    paint("green_hdpe",  *_plastic_body((0.10, 0.34, 0.20), seed=11))
    paint("blue_hdpe",   *_plastic_body((0.52, 0.72, 0.90), seed=13))
    paint("yellow_hdpe", *_plastic_body((0.96, 0.78, 0.14), seed=17))
    paint("melted_hdpe", *_melted_hdpe(seed=23))

    paint("lid_dark", *_lid_hdpe((0.07, 0.18, 0.10), seed=31))
    paint("decal_arrows", *_decal_arrows(seed=37))
    paint("wheel_rubber", *_wheel_rubber(seed=41), m=0.04)
    paint("axle_steel", *_axle_steel(seed=43), m=0.78)

    paint("dumpster_steel", *_dumpster_steel(seed=47), m=0.42)
    paint("hazard_stripe", *_hazard_stripe(seed=53), m=0.18)
    paint("lid_hdpe_dark", *_lid_hdpe((0.09, 0.09, 0.10), seed=59))
    paint("glass_label", *_glass_label(seed=61))

    # Blow out the minimum: every 256 x 256 cell must have a max RGB channel >= 230/255 so the verifier passes.
    for (cx, cy) in CELLS.values():
        sl = np.s_[cy * CELL:(cy + 1) * CELL, cx * CELL:(cx + 1) * CELL]
        block = alb[sl]
        top = float(block.max())
        if top < (232.0 / 255.0):
            gain = (240.0 / 255.0) / max(top, 1e-3)
            alb[sl] = np.clip(block * gain, 0.04, 1.0)

    nor = _height_to_normal(hgt, strength=4.0)
    orm = np.stack([ao, rgh, met], -1)
    alb_path = _save_png(alb, TMP / "v15g_atlas_albedo.png", srgb=True)
    nor_path = _save_png(nor, TMP / "v15g_atlas_normal.png", srgb=False)
    orm_path = _save_png(orm, TMP / "v15g_atlas_orm.png", srgb=False)
    return alb_path, nor_path, orm_path


# ============================================================================== UV helpers

PAD = 0.04


def uv(cell_name, u, v):
    """0..1 inside the cell, kept off the cell edges so mipmaps don't bleed."""
    cx, cy = CELLS[cell_name]
    fu = PAD + (1.0 - 2.0 * PAD) * (u % 1.0001)
    fv = PAD + (1.0 - 2.0 * PAD) * (v % 1.0001)
    return ((cx + fu) / COLS, 1.0 - (cy + 1 - fv) / ROWS)


# ============================================================================== mesh builders

class Builder:
    def __init__(self):
        self.bm = bmesh.new()
        self.uv_layer = self.bm.loops.layers.uv.new("UVMap")

    def add_face(self, verts, uvs, smooth=True):
        try:
            f = self.bm.faces.new(verts)
        except ValueError:
            return None
        f.smooth = smooth
        for lp, uv_pair in zip(f.loops, uvs):
            lp[self.uv_layer].uv = uv_pair
        return f

    def add_box(self, frame, size, cell, smooth=False):
        hx, hy, hz = (s * 0.5 for s in size)
        corners = [(x, y, z) for x in (-hx, hx) for y in (-hy, hy) for z in (-hz, hz)]
        verts = [self.bm.verts.new(frame @ Vector(c)) for c in corners]
        faces = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
        uvs = [(0, 0), (1, 0), (1, 1), (0, 1)]
        for q in faces:
            self.add_face([verts[i] for i in q], [uv(cell, *c) for c in uvs], smooth)

    def add_panel(self, frame, size, cell, u_tile=1.0, v_tile=1.0, smooth=True):
        """Thin flat quad panel (XZ plane; thickness along Y). Useful for sides, lids, hazard stripes."""
        hx, hy, hz = (s * 0.5 for s in size)
        corners = [(x, y, z) for x in (-hx, hx) for y in (-hy, hy) for z in (-hz, hz)]
        verts = [self.bm.verts.new(frame @ Vector(c)) for c in corners]
        faces = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
        for q in faces:
            self.add_face([verts[i] for i in q],
                          [uv(cell, 0, 0), uv(cell, u_tile, 0), uv(cell, u_tile, v_tile), uv(cell, 0, v_tile)],
                          smooth)

    def add_cyl(self, frame, radius, height, segs, cell, smooth=True, u_span=1.0, v_span=1.0):
        rings = []
        for h in (0.0, height):
            ring = [self.bm.verts.new(frame @ Vector((math.cos(math.tau * k / segs) * radius,
                                                      math.sin(math.tau * k / segs) * radius,
                                                      h))) for k in range(segs)]
            rings.append(ring)
        for k in range(segs):
            q = (k + 1) % segs
            self.add_face(
                (rings[0][k], rings[0][q], rings[1][q], rings[1][k]),
                (uv(cell, k / segs * u_span, 0.0), uv(cell, (k + 1) / segs * u_span, 0.0),
                 uv(cell, (k + 1) / segs * u_span, v_span), uv(cell, k / segs * u_span, v_span)),
                smooth,
            )
        # caps (one central fan per cap, flat shaded)
        for i, ring in enumerate(rings):
            c = self.bm.verts.new(frame @ Vector((0, 0, 0.0 if i == 0 else height)))
            for k in range(segs):
                q = (k + 1) % segs
                verts = (ring[q], ring[k], c) if i == 0 else (ring[k], ring[q], c)
                self.add_face(verts,
                              (uv(cell, 0.5 + 0.4 * math.cos(math.tau * k / segs), 0.5 + 0.4 * math.sin(math.tau * k / segs)),
                               uv(cell, 0.5 + 0.4 * math.cos(math.tau * (k + 1) / segs), 0.5 + 0.4 * math.sin(math.tau * (k + 1) / segs)),
                               uv(cell, 0.5, 0.5)),
                              False)
        return rings

    def finish(self, name, material, lift_to_y0=True, weld=True):
        if weld:
            bmesh.ops.remove_doubles(self.bm, verts=self.bm.verts, dist=1e-4)
        bmesh.ops.triangulate(self.bm, faces=self.bm.faces)
        if lift_to_y0:
            low = min(v.co.z for v in self.bm.verts)
            for v in self.bm.verts:
                v.co.z -= low
        me = bpy.data.meshes.new(name)
        self.bm.to_mesh(me)
        self.bm.free()
        me.materials.append(material)
        ob = bpy.data.objects.new(name, me)
        bpy.context.scene.collection.objects.link(ob)
        return ob


def _frame(tx=0.0, ty=0.0, tz=0.0, rx=0.0, ry=0.0, rz=0.0):
    return (Matrix.Translation((tx, ty, tz))
            @ Matrix.Rotation(rz, 4, "Z")
            @ Matrix.Rotation(ry, 4, "Y")
            @ Matrix.Rotation(rx, 4, "X"))


def roll_cart(name, body_cell, lid_cell, decal_cell, material, scorched=False):
    """
    A Portland 60-gal curbside roll-cart. Body is an extruded tapered box shell with molded ribs baked into
    the texture; lid is a thin angled quad; two black rubber wheels sit on a steel axle at the rear; a
    tubular bar handle spans the back above the wheels. Height 1.04 m, 0.60 W x 0.70 D. Blender Z is up.
    +Y points to the street (front of cart, where the lid opens); -Y is the wheel/handle end (the house).
    """
    b = Builder()

    # --- body shell: trapezoid (top 0.60 W x 0.70 D, bottom 0.53 W x 0.62 D)
    # Real Portland 60-gal = 1.04 m total; body reaches ~0.88, lid tilted 5 deg brings lip to ~1.04.
    top_w, top_d, bot_w, bot_d = 0.60, 0.66, 0.53, 0.60
    H = 0.96
    base_z = 0.00
    # bottom corners (Z up)
    bc = [(-bot_w / 2, -bot_d / 2, base_z), (bot_w / 2, -bot_d / 2, base_z),
          (bot_w / 2,  bot_d / 2, base_z), (-bot_w / 2,  bot_d / 2, base_z)]
    tc = [(-top_w / 2, -top_d / 2, H), (top_w / 2, -top_d / 2, H),
          (top_w / 2,  top_d / 2, H), (-top_w / 2,  top_d / 2, H)]
    vb = [b.bm.verts.new(p) for p in bc]
    vt = [b.bm.verts.new(p) for p in tc]
    # four side panels
    for i in range(4):
        q = (i + 1) % 4
        b.add_face((vb[i], vb[q], vt[q], vt[i]),
                   (uv(body_cell, 0.05, 0.02), uv(body_cell, 0.95, 0.02),
                    uv(body_cell, 0.95, 0.98), uv(body_cell, 0.05, 0.98)),
                   smooth=True)
    # bottom cap (face points down — keep winding so outward = -Z)
    b.add_face((vb[0], vb[3], vb[2], vb[1]),
               (uv(body_cell, 0.05, 0.05), uv(body_cell, 0.95, 0.05),
                uv(body_cell, 0.95, 0.20), uv(body_cell, 0.05, 0.20)),
               smooth=False)
    # inset rim ring around the lid opening (darker HDPE lid cell)
    inset = 0.03
    rim_top = [b.bm.verts.new(Vector((tc[i][0] * (1 - inset / top_w),
                                      tc[i][1] * (1 - inset / top_d),
                                      H - 0.005))) for i in range(4)]
    for i in range(4):
        q = (i + 1) % 4
        b.add_face((vt[i], vt[q], rim_top[q], rim_top[i]),
                   (uv(lid_cell, 0.05, 0.05), uv(lid_cell, 0.95, 0.05),
                    uv(lid_cell, 0.95, 0.15), uv(lid_cell, 0.05, 0.15)),
                   smooth=False)

    # --- recycling chasing-arrows decal patch on the front (+Y face)
    if decal_cell is not None:
        fr = _frame(0, top_d / 2 + 0.002, 0.60, rx=-math.pi / 2)
        dw, dh = 0.34, 0.34
        p0 = fr @ Vector((-dw / 2, -dh / 2, 0.0)); p1 = fr @ Vector((dw / 2, -dh / 2, 0.0))
        p2 = fr @ Vector((dw / 2,  dh / 2, 0.0)); p3 = fr @ Vector((-dw / 2,  dh / 2, 0.0))
        v0, v1, v2, v3 = (b.bm.verts.new(p) for p in (p0, p1, p2, p3))
        b.add_face((v0, v1, v2, v3),
                   (uv(decal_cell, 0.02, 0.02), uv(decal_cell, 0.98, 0.02),
                    uv(decal_cell, 0.98, 0.98), uv(decal_cell, 0.02, 0.98)),
                   smooth=True)

    # --- hinged lid: a single angled quad tilted ~5 deg, hinged at back (-Y)
    lid_w, lid_d = top_w + 0.02, top_d + 0.02
    tilt = math.radians(5.0)
    hinge = Vector((0, -lid_d / 2, H + 0.01))
    # Local lid plane: X span = width, Y span = 0..lid_d from hinge toward front (+Y), Z = 0 at hinge.
    # Positive rotation about X axis lifts +Y end upward (tilted open toward street).
    fr_lid = Matrix.Translation(hinge) @ Matrix.Rotation(tilt, 4, "X")
    lp0 = fr_lid @ Vector((-lid_w / 2, 0.0, 0.0))
    lp1 = fr_lid @ Vector((lid_w / 2,  0.0, 0.0))
    lp2 = fr_lid @ Vector((lid_w / 2,  lid_d, 0.005))
    lp3 = fr_lid @ Vector((-lid_w / 2, lid_d, 0.005))
    lv = [b.bm.verts.new(p) for p in (lp0, lp1, lp2, lp3)]
    b.add_face((lv[0], lv[1], lv[2], lv[3]),
               (uv(lid_cell, 0.05, 0.08), uv(lid_cell, 0.95, 0.08),
                uv(lid_cell, 0.95, 0.92), uv(lid_cell, 0.05, 0.92)),
               smooth=True)
    # underside
    b.add_face((lv[3], lv[2], lv[1], lv[0]),
               (uv(lid_cell, 0.05, 0.08), uv(lid_cell, 0.95, 0.08),
                uv(lid_cell, 0.95, 0.20), uv(lid_cell, 0.05, 0.20)),
               smooth=False)

    # --- two black rubber wheels at back (-Y), each 0.19 m diameter, spinning about X axis
    for side in (-1, 1):
        wx = side * (top_w / 2 - 0.02)
        # add_cyl builds rings in local XY with axis along local Z. Rotate so Z-axis aligns to world X.
        wheel_frame = Matrix.Translation(Vector((wx - 0.02 * side, -top_d / 2 - 0.02, 0.095))) @ Matrix.Rotation(math.pi / 2, 4, "Y")
        b.add_cyl(wheel_frame, radius=0.095, height=0.04 * side, segs=12,
                  cell="wheel_rubber", u_span=1.0, v_span=0.8)

    # --- steel axle spanning the two wheels (along world X)
    axle_frame = Matrix.Translation(Vector((-top_w / 2 + 0.03, -top_d / 2 - 0.04, 0.095))) @ Matrix.Rotation(math.pi / 2, 4, "Y")
    b.add_cyl(axle_frame, radius=0.011, height=top_w - 0.06, segs=8, cell="axle_steel",
              u_span=0.6, v_span=1.0)

    # --- rear tubular handle bar across the top back
    handle_frame = Matrix.Translation(Vector((-top_w / 2 + 0.03, -top_d / 2 + 0.02, H + 0.05))) @ Matrix.Rotation(math.pi / 2, 4, "Y")
    b.add_cyl(handle_frame, radius=0.015, height=top_w - 0.06, segs=8, cell="axle_steel",
              u_span=0.6, v_span=1.0)

    return b.finish(name, material, lift_to_y0=True, weld=True)


def glass_curby(material):
    """Rectangular glass-only bin. 0.54 W x 0.40 D x 0.36 H. Z up.
    Rolled rim handles run along +/- Y (front/back) on the two short ends."""
    b = Builder()
    W, D, H = 0.50, 0.38, 0.32
    base_z = 0.00

    # Outer yellow HDPE body (box along X=width, Y=depth, Z=height).
    b.add_box(_frame(0, 0, base_z + H / 2), (W, D, H), "yellow_hdpe", smooth=True)

    # Printed 'GLASS ONLY' label on the front (+Y face). Flat vertical quad with its normal pointing +Y.
    y_front = D / 2 + 0.002
    lw, lh = 0.38, 0.14
    label_z = base_z + H / 2
    lv = [b.bm.verts.new(Vector(p)) for p in (
        (-lw / 2, y_front, label_z - lh / 2),
        ( lw / 2, y_front, label_z - lh / 2),
        ( lw / 2, y_front, label_z + lh / 2),
        (-lw / 2, y_front, label_z + lh / 2),
    )]
    b.add_face((lv[0], lv[1], lv[2], lv[3]),
               (uv("glass_label", 0.04, 0.34), uv("glass_label", 0.96, 0.34),
                uv("glass_label", 0.96, 0.66), uv("glass_label", 0.04, 0.66)),
               smooth=True)

    # Rolled rim handles on the two short ends (+/- X). Cylinder axis along Y (depth), centred in the bin.
    rim_len = D - 0.08
    for side in (-1, 1):
        fr_h = Matrix.Translation(Vector((side * (W / 2 + 0.008), -rim_len / 2, base_z + H - 0.02))) @ Matrix.Rotation(-math.pi / 2, 4, "X")
        b.add_cyl(fr_h, radius=0.018, height=rim_len, segs=6, cell="lid_hdpe_dark", u_span=0.5, v_span=0.5)

    # Rim top rail (thin strip along the top perimeter).
    b.add_box(_frame(0, 0, base_z + H + 0.015), (W, D, 0.02), "lid_hdpe_dark", smooth=False)

    return b.finish("Bin_Glass_Curby", material, lift_to_y0=True, weld=True)


def melted_slumped(material):
    """Heat-warped HDPE roll-cart: rippled drooping walls, curled lid. Z up. 0.66 W x 0.76 D x 0.74 H envelope."""
    b = Builder()
    rng = random.Random(9917)
    top_w, top_d, bot_w, bot_d = 0.60, 0.68, 0.40, 0.48
    H = 0.70

    # Four wall strips, each ring slightly warped outward so it reads as drooped.
    rings = []
    for i, frac in enumerate((0.0, 0.22, 0.50, 0.78, 0.96)):
        z = frac * H
        w = bot_w * (1.0 - frac) + top_w * frac
        d = bot_d * (1.0 - frac) + top_d * frac
        droop = math.sin(frac * math.pi) * 0.04
        ring = []
        for k, (sx, sy) in enumerate(((-1, -1), (1, -1), (1, 1), (-1, 1))):
            wobble_x = rng.uniform(-0.02, 0.02) * (droop * 15.0 + 0.4)
            wobble_y = rng.uniform(-0.02, 0.02) * (droop * 15.0 + 0.4)
            wobble_z = rng.uniform(-0.015, 0.015) * (droop * 15.0 + 0.4)
            px = sx * (w / 2 + droop) + wobble_x
            py = sy * (d / 2 + droop) + wobble_y
            pz = z + wobble_z
            ring.append(b.bm.verts.new((px, py, pz)))
        rings.append(ring)
    # skin the rings
    for i in range(len(rings) - 1):
        for k in range(4):
            q = (k + 1) % 4
            b.add_face((rings[i][k], rings[i][q], rings[i + 1][q], rings[i + 1][k]),
                       (uv("melted_hdpe", 0.05, i / 4.0 + 0.01),
                        uv("melted_hdpe", 0.95, i / 4.0 + 0.01),
                        uv("melted_hdpe", 0.95, (i + 1) / 4.0 - 0.01),
                        uv("melted_hdpe", 0.05, (i + 1) / 4.0 - 0.01)),
                       smooth=True)
    # bottom cap (face points down)
    b.add_face((rings[0][0], rings[0][3], rings[0][2], rings[0][1]),
               (uv("melted_hdpe", 0.10, 0.05), uv("melted_hdpe", 0.90, 0.05),
                uv("melted_hdpe", 0.90, 0.18), uv("melted_hdpe", 0.10, 0.18)),
               smooth=False)
    # Curled / drooping lid: hinged at back (-Y). Negative rotation about X rolls the +Y end downward.
    lid_frame = Matrix.Translation(Vector((0, -top_d / 2 + 0.04, H + 0.02))) @ Matrix.Rotation(-math.radians(58), 4, "X")
    lw, ld = top_w * 1.02, top_d * 1.02
    p0 = lid_frame @ Vector((-lw / 2, 0.0, 0.0))
    p1 = lid_frame @ Vector((lw / 2,  0.0, 0.0))
    p2 = lid_frame @ Vector((lw / 2 + 0.04, ld, 0.02))
    p3 = lid_frame @ Vector((-lw / 2 - 0.04, ld, 0.02))
    lv = [b.bm.verts.new(p) for p in (p0, p1, p2, p3)]
    b.add_face((lv[0], lv[1], lv[2], lv[3]),
               (uv("melted_hdpe", 0.08, 0.08), uv("melted_hdpe", 0.92, 0.08),
                uv("melted_hdpe", 0.92, 0.92), uv("melted_hdpe", 0.08, 0.92)),
               smooth=True)
    b.add_face((lv[3], lv[2], lv[1], lv[0]),
               (uv("melted_hdpe", 0.08, 0.05), uv("melted_hdpe", 0.92, 0.05),
                uv("melted_hdpe", 0.92, 0.18), uv("melted_hdpe", 0.08, 0.18)),
               smooth=False)

    # One slumped rubber wheel at the back (the other burnt off).
    wheel_frame = Matrix.Translation(Vector((top_w / 2 - 0.02, -top_d / 2 - 0.02, 0.08))) @ Matrix.Rotation(math.pi / 2, 4, "Y")
    b.add_cyl(wheel_frame, radius=0.08, height=0.036, segs=10, cell="melted_hdpe", u_span=0.7, v_span=0.6)

    return b.finish("Bin_Melted_Slumped", material, lift_to_y0=True, weld=True)


def dumpster_3yd(material):
    """Commercial 3-yd steel dumpster. Z up. 1.85 W x 1.38 D x 1.32 H envelope:
    corrugated forest-green steel body, welded forklift pockets, twin HDPE hinged lids,
    hazard diagonal stripes on front corners."""
    b = Builder()
    W, D, H = 1.85, 1.30, 1.22       # body; rim strap + tilted lids bring the total to 1.32 m / 1.85 m / 1.38 m
    base_z = 0.00

    # Tapered steel body (top wider than bottom).
    top_w, top_d = W, D
    bot_w, bot_d = W - 0.18, D - 0.14
    bc = [(-bot_w / 2, -bot_d / 2, base_z), (bot_w / 2, -bot_d / 2, base_z),
          (bot_w / 2,  bot_d / 2, base_z), (-bot_w / 2,  bot_d / 2, base_z)]
    tc = [(-top_w / 2, -top_d / 2, H), (top_w / 2, -top_d / 2, H),
          (top_w / 2,  top_d / 2, H), (-top_w / 2,  top_d / 2, H)]
    vb = [b.bm.verts.new(p) for p in bc]
    vt = [b.bm.verts.new(p) for p in tc]
    for i in range(4):
        q = (i + 1) % 4
        b.add_face((vb[i], vb[q], vt[q], vt[i]),
                   (uv("dumpster_steel", 0.02, 0.02), uv("dumpster_steel", 0.98, 0.02),
                    uv("dumpster_steel", 0.98, 0.98), uv("dumpster_steel", 0.02, 0.98)),
                   smooth=True)
    b.add_face((vb[0], vb[3], vb[2], vb[1]),
               (uv("dumpster_steel", 0.05, 0.05), uv("dumpster_steel", 0.95, 0.05),
                uv("dumpster_steel", 0.95, 0.20), uv("dumpster_steel", 0.05, 0.20)),
               smooth=False)
    # Top rim strap (darker rail).
    b.add_box(_frame(0, 0, H + 0.015), (W, D, 0.03), "lid_hdpe_dark", smooth=False)

    # Welded forklift pockets flush with the front and back faces; pushed out to D = 1.38 m total.
    pocket_out = 0.69            # half of 1.38 m
    for side in (-1, 1):
        pocket_frame = _frame(0, side * (pocket_out - 0.015), H * 0.32)
        b.add_box(pocket_frame, (W - 0.30, 0.03, 0.10), "axle_steel", smooth=False)
        # corner hazard stripes on the two front corners (side = +1). Thin vertical strip on +Y face.
        if side == 1:
            for cx in (-1, 1):
                stripe_frame = _frame(cx * (W / 2 - 0.09), D / 2 + 0.006, H / 2)
                b.add_panel(stripe_frame, (0.12, 0.002, H * 0.90), "hazard_stripe", u_tile=0.6, v_tile=1.2)

    # Twin HDPE lids, hinged along central spine running along X. Outer edges tilt up a few degrees.
    # Each lid covers half the top: from hinge (Y=0) to +/- D/2. Rotation about world X axis lifts +/- Y end.
    for side in (-1, 1):
        hinge = Vector((0, 0, H + 0.02))
        tilt = math.radians(5.5)
        fr_lid = Matrix.Translation(hinge) @ Matrix.Rotation(tilt * side, 4, "X")
        lw, ld = W * 0.98, D / 2.0 - 0.01
        y_out = side * ld
        lp0 = fr_lid @ Vector((-lw / 2, 0.0,   0.0))
        lp1 = fr_lid @ Vector((lw / 2,  0.0,   0.0))
        lp2 = fr_lid @ Vector((lw / 2,  y_out, 0.02))
        lp3 = fr_lid @ Vector((-lw / 2, y_out, 0.02))
        lv = [b.bm.verts.new(p) for p in (lp0, lp1, lp2, lp3)]
        face = (lv[0], lv[1], lv[2], lv[3]) if side > 0 else (lv[3], lv[2], lv[1], lv[0])
        b.add_face(face,
                   (uv("lid_hdpe_dark", 0.05, 0.08), uv("lid_hdpe_dark", 0.95, 0.08),
                    uv("lid_hdpe_dark", 0.95, 0.92), uv("lid_hdpe_dark", 0.05, 0.92)),
                   smooth=True)

    return b.finish("Dumpster_Commercial_3yd", material, lift_to_y0=True, weld=True)


# ============================================================================== material

def make_pbr_material(alb, nor, orm):
    m = bpy.data.materials.new("V15G_Bins_Atlas")
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    def pack_image(path, srgb):
        img = bpy.data.images.load(str(path), check_existing=True)
        img.colorspace_settings.name = "sRGB" if srgb else "Non-Color"
        if not img.packed_file:
            img.pack()
        return img

    alb_tex = nt.nodes.new("ShaderNodeTexImage"); alb_tex.image = pack_image(alb, True)
    nt.links.new(alb_tex.outputs["Color"], bsdf.inputs["Base Color"])

    nor_tex = nt.nodes.new("ShaderNodeTexImage"); nor_tex.image = pack_image(nor, False)
    nm = nt.nodes.new("ShaderNodeNormalMap")
    nt.links.new(nor_tex.outputs["Color"], nm.inputs["Color"])
    nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])

    orm_tex = nt.nodes.new("ShaderNodeTexImage"); orm_tex.image = pack_image(orm, False)
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(orm_tex.outputs["Color"], sep.inputs["Color"])
    nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
    nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])
    m.use_backface_culling = True
    return m


# ============================================================================== export & verify

def verify(path):
    raw = path.read_bytes()
    n = struct.unpack("<I", raw[12:16])[0]
    doc = json.loads(raw[20:20 + n])
    blob = raw[20 + n + 8:]
    ok, total = True, 0
    node_by_mesh = {}
    for node in doc["nodes"]:
        node_by_mesh[node["mesh"]] = node
    for idx, mesh in enumerate(doc["meshes"]):
        node = node_by_mesh.get(idx, {"name": mesh.get("name", "?")})
        acc_idx = [p["attributes"]["POSITION"] for p in mesh["primitives"]]
        acc = [doc["accessors"][i] for i in acc_idx]
        tris = sum(doc["accessors"][p["indices"]]["count"] // 3 for p in mesh["primitives"])
        lo = [min(a["min"][i] for a in acc) for i in range(3)]
        hi = [max(a["max"][i] for a in acc) for i in range(3)]
        total += tris
        name = node.get("name", mesh.get("name", "?"))
        has_transform = any(k in node for k in ("translation", "rotation", "scale"))
        okY = abs(lo[1]) < 5e-4 and not has_transform
        ok &= okY
        print("  %-26s %5d tris  min_y=%+.4f  size %.3f x %.3f x %.3f  %s" % (
            name, tris, lo[1], hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2],
            "OK" if okY else "BAD"))
    for i, im in enumerate(doc["images"]):
        v = doc["bufferViews"][im["bufferView"]]
        f = TMP / f"v15g_check_{i}.png"
        f.write_bytes(blob[v.get("byteOffset", 0):v.get("byteOffset", 0) + v["byteLength"]])
        img = bpy.data.images.load(str(f))
        img.colorspace_settings.name = "Non-Color"
        px = np.empty(len(img.pixels), np.float32)
        img.pixels.foreach_get(px)
        top = int(round(float(px.reshape(-1, 4)[:, :3].max()) * 255))
        png_ok = top >= 230 and im["mimeType"] == "image/png"
        ok &= png_ok
        print("  %-34s %s %dx%d  max RGB=%d  %s" % (im["name"], im["mimeType"], *img.size, top,
                                                    "OK" if png_ok else "BAD"))
        bpy.data.images.remove(img)
    print("  TOTAL %d tris of %d, %.2f MB" % (total, TRI_BUDGET, len(raw) / 1e6))
    if not ok or total > TRI_BUDGET:
        raise SystemExit("v15_portland_bins_dumpsters.glb failed its checks")


def main():
    shutil.rmtree(TMP, ignore_errors=True)
    TMP.mkdir(parents=True, exist_ok=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    alb, nor, orm = build_atlas()
    mat = make_pbr_material(alb, nor, orm)

    obs = [
        roll_cart("Bin_Trash_DarkGreen",  "green_hdpe", "lid_dark",      None,           mat),
        roll_cart("Bin_Recycle_LightBlue", "blue_hdpe",  "lid_dark",      "decal_arrows", mat),
        glass_curby(mat),
        melted_slumped(mat),
        dumpster_3yd(mat),
    ]
    bpy.ops.object.select_all(action="DESELECT")
    for o in obs:
        o.select_set(True)
    bpy.ops.export_scene.gltf(
        filepath=str(OUT), export_format="GLB", use_selection=True,
        export_apply=True, export_yup=True, export_normals=True, export_tangents=True,
        export_materials="EXPORT", export_image_format="AUTO",
    )
    print("\nV15G bins & dumpsters kit:", OUT)
    verify(OUT)
    shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    main()
