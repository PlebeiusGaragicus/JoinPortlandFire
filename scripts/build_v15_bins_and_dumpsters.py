#!/usr/bin/env python3
"""
V16-BINS: Portland curbside roll-carts, yellow glass "Curby" crate, heat-slumped cart, and commercial 3-yd dumpster.

Exports godot_sim/assets_v4/v15_portland_bins_dumpsters.glb. Every mesh stands on y = 0 at its wheels, feet or base:
    Bin_Trash_DarkGreen       dark green HDPE roll-cart, GARBAGE hot-stamp, ribs, domed hinged lid, recessed wheels
    Bin_Recycle_LightBlue     the same cart in blue, RECYCLING hot-stamp and chasing arrows
    Bin_Glass_Curby           open flared yellow crate, GLASS ONLY stencil, side carry handles
    Bin_Melted_Slumped        heat-slumped cart: sagging rippled walls, caved-in lid, a skirt of run plastic
    Dumpster_Commercial_3yd   ribbed steel front-load box, fork sleeves, twin ribbed lids, bumpers, casters, rust

All five share one 2048 px PBR atlas (albedo / normal / ORM) and one material, so each bin type is one draw call.
Geometry and painting are plain numpy. bpy is only used to save the PNGs, build the meshes and export.

Axes: Blender Z up. +Y is the front (street side; Godot -Z), -Y the wheels and hinges. +X is the viewer's left
when looking at the front.

Run:
    /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 \
        --python scripts/build_v15_bins_and_dumpsters.py
"""

import json
import math
import shutil
import struct
from pathlib import Path

import bpy
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "godot_sim" / "assets_v4" / "v15_portland_bins_dumpsters.glb"
TMP = Path("/tmp/v15g_bins_build")
SIZE = 2048
TRI_BUDGET = 8000
CREASE_DEG = 38.0                       # sharper edges than this are split, the rest shade smooth


# ============================================================================== atlas layout
# name: (x, y, w, h) in pixels from the top left. Front panels carry their stencil in the paint, at about 900 px per metre.

REGIONS = {
    "green_side":   (0, 0, 512, 512),
    "green_front":  (512, 0, 512, 512),
    "blue_side":    (1024, 0, 512, 512),
    "blue_front":   (1536, 0, 512, 512),
    "yellow_side":  (0, 512, 512, 512),
    "yellow_front": (512, 512, 512, 512),
    "melted":       (1024, 512, 512, 512),
    "steel_side":   (1536, 512, 512, 512),
    "steel_front":  (0, 1024, 1024, 512),
    "green_lid":    (1024, 1024, 512, 512),
    "blue_lid":     (1536, 1024, 512, 512),
    "black_lid":    (0, 1536, 512, 512),
    "green_plain":  (512, 1536, 256, 256),
    "blue_plain":   (768, 1536, 256, 256),
    "yellow_plain": (1024, 1536, 256, 256),
    "steel_plain":  (1280, 1536, 256, 256),
    "black_plain":  (1536, 1536, 256, 256),
    "hazard":       (1792, 1536, 256, 256),
    "tread":        (512, 1792, 256, 256),
    "sidewall":     (768, 1792, 256, 256),
    "galv":         (1024, 1792, 256, 256),
    "shadow":       (1280, 1792, 256, 256),
    "yellow_inner": (1536, 1792, 256, 256),
    "green_shade":  (1792, 1792, 128, 128),
    "blue_shade":   (1920, 1792, 128, 128),
    "yellow_shade": (1792, 1920, 128, 128),
    "steel_shade":  (1920, 1920, 128, 128),
}
# Bins cast no shadows in the game, so the flanks of a rib are painted in the half-dark of the groove beside them.
FLANK = {"green_side": "green_shade", "blue_side": "blue_shade", "yellow_side": "yellow_shade", "steel_side": "steel_shade"}
GUTTER = 8                              # px kept clear at every region edge so mipmaps do not bleed

GREEN = (0.105, 0.235, 0.150)
BLUE = (0.215, 0.455, 0.700)
YELLOW = (0.930, 0.715, 0.090)
DUMPSTER_GREEN = (0.135, 0.265, 0.195)
STAMP_WHITE = (0.930, 0.930, 0.900)


def uv(region, u, v):
    """0..1 inside a region, v up."""
    x, y, w, h = REGIONS[region]
    u = min(max(u, 0.0), 1.0)
    v = min(max(v, 0.0), 1.0)
    px = x + GUTTER + (w - 2 * GUTTER) * u
    py = y + GUTTER + (h - 2 * GUTTER) * (1.0 - v)
    return (px / SIZE, 1.0 - py / SIZE)


# ============================================================================== painting tools

def _noise(seed, h, w, ny, nx, octaves=3):
    """Smooth value noise, 0..1, ny x nx cells over an h x w image."""
    rng = np.random.default_rng(seed)
    out, amp, tot = np.zeros((h, w), np.float32), 1.0, 0.0
    for o in range(octaves):
        cx, cy = max(1, int(nx * 2 ** o)), max(1, int(ny * 2 ** o))
        g = rng.random((cy + 1, cx + 1)).astype(np.float32)
        x = np.linspace(0, cx, w, endpoint=False)
        y = np.linspace(0, cy, h, endpoint=False)
        ix, iy = x.astype(int), y.astype(int)
        tx = (x - ix).astype(np.float32)
        ty = (y - iy).astype(np.float32)[:, None]
        tx, ty = tx * tx * (3 - 2 * tx), ty * ty * (3 - 2 * ty)
        a = g[iy][:, ix] * (1 - tx) + g[iy][:, ix + 1] * tx
        b = g[iy + 1][:, ix] * (1 - tx) + g[iy + 1][:, ix + 1] * tx
        out += amp * (a * (1 - ty) + b * ty)
        tot += amp
        amp *= 0.5
    return out / tot


def _smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def _mix(rgb, colour, t):
    return rgb * (1.0 - t[..., None]) + np.asarray(colour, np.float32) * t[..., None]


def _stroke(mask, pts, radius, value=1.0):
    """Anti-aliased round-capped polyline, in pixels (x right, y down), max-blended into mask."""
    h, w = mask.shape
    for (x0, y0), (x1, y1) in zip(pts[:-1], pts[1:]):
        r = radius + 1.5
        ax, bx = int(max(0, min(x0, x1) - r)), int(min(w, max(x0, x1) + r + 1))
        ay, by = int(max(0, min(y0, y1) - r)), int(min(h, max(y0, y1) + r + 1))
        if ax >= bx or ay >= by:
            continue
        xs = np.arange(ax, bx, dtype=np.float32)[None, :] + 0.5
        ys = np.arange(ay, by, dtype=np.float32)[:, None] + 0.5
        dx, dy = x1 - x0, y1 - y0
        t = np.clip(((xs - x0) * dx + (ys - y0) * dy) / max(dx * dx + dy * dy, 1e-9), 0.0, 1.0)
        d = np.hypot(xs - x0 - t * dx, ys - y0 - t * dy)
        sub = mask[ay:by, ax:bx]
        np.maximum(sub, np.clip(radius + 0.5 - d, 0.0, 1.0) * value, out=sub)


def _polygon(mask, pts):
    """Anti-aliased filled polygon (4 x 4 supersampling), max-blended into mask."""
    h, w = mask.shape
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    ax, bx = int(max(0, min(xs) - 1)), int(min(w, max(xs) + 2))
    ay, by = int(max(0, min(ys) - 1)), int(min(h, max(ys) + 2))
    if ax >= bx or ay >= by:
        return
    n = 4
    gx = (ax + (np.arange((bx - ax) * n) + 0.5) / n)[None, :]
    gy = (ay + (np.arange((by - ay) * n) + 0.5) / n)[:, None]
    inside = np.zeros((gy.shape[0], gx.shape[1]), bool)
    for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]):
        if y0 == y1:
            continue
        cross = (gy > min(y0, y1)) & (gy <= max(y0, y1))
        inside ^= cross & (gx < x0 + (gy - y0) * (x1 - x0) / (y1 - y0))
    cover = inside.reshape(by - ay, n, bx - ax, n).mean((1, 3)).astype(np.float32)
    sub = mask[ay:by, ax:bx]
    np.maximum(sub, cover, out=sub)


# ------------------------------------------------------------------------------ stencil lettering
# A small stroke font (x right, y up, cap height 1), so the build needs no font file.

def _arc(cx, cy, rx, ry, a0, a1, n=9):
    return [(cx + rx * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
             cy + ry * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]


_OVAL = _arc(0.29, 0.70, 0.29, 0.30, 0, 180) + _arc(0.29, 0.30, 0.29, 0.30, 180, 360) + [(0.58, 0.70)]
_BOWL = [(0, 1), (0.30, 1)] + _arc(0.30, 0.76, 0.25, 0.24, 90, -90) + [(0, 0.52)]
GLYPHS = {
    " ": (0.34, []),
    "A": (0.62, [[(0, 0), (0.31, 1), (0.62, 0)], [(0.11, 0.32), (0.51, 0.32)]]),
    "B": (0.58, [[(0, 0)] + _BOWL, [(0.30, 0.52)] + _arc(0.32, 0.26, 0.26, 0.26, 90, -90) + [(0, 0)]]),
    "C": (0.56, [_arc(0.29, 0.70, 0.29, 0.30, 25, 180) + _arc(0.29, 0.30, 0.29, 0.30, 180, 335)]),
    "D": (0.58, [[(0, 0), (0, 1), (0.24, 1)] + _arc(0.24, 0.66, 0.34, 0.34, 90, 0)
                 + _arc(0.24, 0.34, 0.34, 0.34, 0, -90) + [(0, 0)]]),
    "E": (0.50, [[(0.50, 0), (0, 0), (0, 1), (0.50, 1)], [(0, 0.52), (0.42, 0.52)]]),
    "F": (0.48, [[(0, 0), (0, 1), (0.48, 1)], [(0, 0.50), (0.40, 0.50)]]),
    "G": (0.58, [_arc(0.29, 0.70, 0.29, 0.30, 25, 180) + _arc(0.29, 0.30, 0.29, 0.30, 180, 360)
                 + [(0.58, 0.47), (0.34, 0.47)]]),
    "H": (0.58, [[(0, 0), (0, 1)], [(0.58, 0), (0.58, 1)], [(0, 0.51), (0.58, 0.51)]]),
    "I": (0.00, [[(0, 0), (0, 1)]]),
    "K": (0.56, [[(0, 0), (0, 1)], [(0.54, 1), (0, 0.38)], [(0.19, 0.58), (0.56, 0)]]),
    "L": (0.46, [[(0, 1), (0, 0), (0.46, 0)]]),
    "M": (0.72, [[(0, 0), (0, 1), (0.36, 0.30), (0.72, 1), (0.72, 0)]]),
    "N": (0.58, [[(0, 0), (0, 1), (0.58, 0), (0.58, 1)]]),
    "O": (0.58, [_OVAL]),
    "P": (0.55, [[(0, 0)] + _BOWL]),
    "Q": (0.58, [_OVAL, [(0.34, 0.24), (0.60, -0.06)]]),
    "R": (0.58, [[(0, 0)] + _BOWL, [(0.28, 0.52), (0.58, 0)]]),
    "S": (0.56, [_arc(0.28, 0.755, 0.27, 0.245, 22, 270) + _arc(0.28, 0.255, 0.28, 0.255, 90, -158)]),
    "T": (0.56, [[(0, 1), (0.56, 1)], [(0.28, 1), (0.28, 0)]]),
    "U": (0.58, [[(0, 1)] + _arc(0.29, 0.30, 0.29, 0.30, 180, 360) + [(0.58, 1)]]),
    "V": (0.60, [[(0, 1), (0.30, 0), (0.60, 1)]]),
    "W": (0.86, [[(0, 1), (0.21, 0), (0.43, 0.78), (0.65, 0), (0.86, 1)]]),
    "Y": (0.60, [[(0, 1), (0.30, 0.48), (0.60, 1)], [(0.30, 0.48), (0.30, 0)]]),
    "0": (0.58, [_OVAL]),
    "1": (0.24, [[(0, 0.80), (0.22, 1), (0.22, 0)]]),
    "3": (0.55, [_arc(0.27, 0.755, 0.25, 0.245, 155, -90), _arc(0.27, 0.26, 0.28, 0.26, 90, -155)]),
    "5": (0.55, [[(0.50, 1), (0.07, 1), (0.03, 0.55)] + _arc(0.27, 0.32, 0.28, 0.32, 130, -150)]),
    "9": (0.56, [_arc(0.28, 0.69, 0.28, 0.31, 0, 360, 14), [(0.56, 0.69), (0.53, 0.34), (0.32, 0)]]),
    "-": (0.32, [[(0, 0.48), (0.32, 0.48)]]),
    "&": (0.68, [[(0.68, 0), (0.17, 0.64)] + _arc(0.30, 0.80, 0.16, 0.20, 215, -35) + [(0.07, 0.40)]
                 + _arc(0.25, 0.23, 0.24, 0.23, 150, 330) + [(0.64, 0.44)]]),
}
LETTER_GAP = 0.34


def _text_width(text):
    return sum(GLYPHS[c][0] for c in text) + LETTER_GAP * (len(text) - 1)


def _text(mask, text, cx, cy, height, max_width=None, weight=0.17, stencil=False):
    """Centred on (cx, cy) in pixels. Shrinks to max_width. `stencil` cuts the bridges of a sprayed stencil."""
    full = _text_width(text) + weight
    if max_width is not None:
        height = min(height, max_width / full)
    layer = np.zeros_like(mask)
    x = cx - (full - weight) * height * 0.5
    for c in text:
        width, strokes = GLYPHS[c]
        for s in strokes:
            _stroke(layer, [(x + px * height, cy + (0.5 - py) * height) for px, py in s], weight * height * 0.5)
        if stencil and c in "ADGOPR0":
            bx, hw = x + width * height * 0.5, max(1.0, 0.045 * height)
            layer[int(cy - 0.62 * height):int(cy + 0.62 * height) + 1, int(round(bx - hw)):int(round(bx + hw))] = 0.0
        x += (width + LETTER_GAP) * height
    np.maximum(mask, layer, out=mask)
    return height


def _recycle_arrows(mask, cx, cy, r):
    """The universal three chasing arrows: each runs up one side of the triangle, folds over a corner and points on."""
    band = 0.36 * r

    def side(k, t, off):
        """A point along side k of the centre-line triangle, `off` outward from it."""
        a0, a1 = math.radians(90 - 120 * k), math.radians(90 - 120 * (k + 1))
        x0, y0, x1, y1 = math.cos(a0) * r, math.sin(a0) * r, math.cos(a1) * r, math.sin(a1) * r
        mx, my = (x0 + x1) * 0.5, (y0 + y1) * 0.5
        m = math.hypot(mx, my)
        return (cx + x0 + (x1 - x0) * t + mx / m * off, cy - (y0 + (y1 - y0) * t + my / m * off))

    for k in range(3):
        o = band * 0.5
        # tail on side k, up to the flattened corner; head on side k + 1
        _polygon(mask, [side(k, 0.56, o), side(k, 0.86, o), side(k, 0.86, -o), side(k, 0.56, -o)])
        _polygon(mask, [side(k, 0.86, o), side(k + 1, 0.14, o), side(k + 1, 0.14, -o), side(k, 0.86, -o)])
        _polygon(mask, [side(k + 1, 0.14, o), side(k + 1, 0.27, o), side(k + 1, 0.27, -o), side(k + 1, 0.14, -o)])
        _polygon(mask, [side(k + 1, 0.27, o * 1.95), side(k + 1, 0.50, 0.0), side(k + 1, 0.27, -o * 1.95)])


def _scuffs(seed, h, w, count, length, radius, lean=0.5):
    """Thin, mostly horizontal scrapes, 0..1."""
    rng = np.random.default_rng(seed)
    m = np.zeros((h, w), np.float32)
    for _ in range(count):
        x, y = rng.uniform(0, w), rng.uniform(0, h)
        a = rng.normal(0.0, lean)
        l = length * rng.uniform(0.25, 1.0)
        bend = rng.uniform(-0.15, 0.15) * l
        mid = (x + math.cos(a) * l * 0.5 - math.sin(a) * bend, y + math.sin(a) * l * 0.5 + math.cos(a) * bend)
        _stroke(m, [(x, y), mid, (x + math.cos(a) * l, y + math.sin(a) * l)], radius * rng.uniform(0.5, 1.0),
                rng.uniform(0.25, 0.9))
    return m * _noise(seed + 1, h, w, 24, 24, 2)


def _drips(seed, h, w, count, strength):
    """Rain and rust runs: narrow streaks that fade on the way down."""
    rng = np.random.default_rng(seed)
    m = np.zeros((h, w), np.float32)
    ys = np.arange(h, dtype=np.float32)
    xs = np.arange(w, dtype=np.float32)
    for _ in range(count):
        x, y0, l = rng.uniform(0, w), rng.uniform(-0.1, 0.6) * h, rng.uniform(0.15, 0.55) * h
        s = rng.uniform(0.8, 3.4)
        t = (ys - y0) / l
        fall = np.where((t >= 0) & (t <= 1), (1 - t) * np.minimum(1.0, t * 12), 0.0)
        m = np.maximum(m, fall[:, None] * np.exp(-((xs - x) / s) ** 2)[None, :] * rng.uniform(0.3, 1.0))
    return m * strength


# ============================================================================== surfaces
# Each returns (albedo, height in px of relief, roughness, metallic, ao).

def _hdpe(base, seed, h, w, grime=1.0, stamp=None, stamp_rgb=STAMP_WHITE):
    """Rotomoulded polyethylene: fine orange-peel grain, chalky sun fade, white stress scuffs, road grime at the foot."""
    v = 1.0 - (np.arange(h, dtype=np.float32)[:, None] + 0.5) / h          # 0 at the foot, 1 at the rim
    broad = _noise(seed, h, w, 3, 3)
    mottle = _noise(seed + 1, h, w, 18, 18, 3)
    grain = _noise(seed + 2, h, w, h // 4, w // 4, 1)
    fade = _smooth(0.35, 1.0, v * 0.7 + broad * 0.5)
    rgb = np.ones((h, w, 3), np.float32) * np.asarray(base, np.float32)
    rgb *= (0.90 + 0.16 * broad + 0.07 * (mottle - 0.5) + 0.05 * (grain - 0.5))[..., None]
    chalk = np.asarray(base, np.float32) * 0.62 + 0.27
    rgb = _mix(rgb, chalk, fade * 0.16)
    relief = 0.35 * grain + 0.5 * mottle
    rough = 0.50 + 0.10 * mottle + 0.10 * fade
    if stamp is not None:                                                  # hot-stamped foil, rubbed through in places
        worn = _smooth(0.17, 0.30, _noise(seed + 5, h, w, 40, 40, 3)) * (1.0 - 0.75 * _scuffs(seed + 6, h, w, 26, 90, 1.4))
        ink = stamp * np.clip(worn, 0.0, 1.0)
        rgb = _mix(rgb, stamp_rgb, ink * 0.95)
        rough = rough * (1 - ink) + 0.40 * ink
        relief = relief + 0.5 * ink
    marks = _scuffs(seed + 3, h, w, 70, 0.20 * w, 1.0) + _scuffs(seed + 4, h, w, 12, 0.35 * w, 2.0, 0.25) * 0.7
    marks = np.clip(marks * (0.45 + 0.9 * _smooth(0.55, 0.0, v)), 0.0, 1.0)
    rgb = _mix(rgb, np.asarray(base, np.float32) * 0.45 + 0.42, marks * 0.55)
    relief = relief - 0.6 * marks
    dirt = np.clip(_smooth(0.30, 0.0, v + 0.16 * (mottle - 0.5) + 0.10 * (broad - 0.5)) * 0.75
                   + _drips(seed + 7, h, w, 26, 0.35), 0.0, 1.0) * grime
    rgb = _mix(rgb, (0.215, 0.185, 0.140), dirt * 0.62)
    rough = rough + 0.20 * marks + 0.26 * dirt
    return rgb, relief, rough, 0.0, 1.0 - 0.35 * _smooth(0.10, 0.0, v) * grime


def _painted_steel(seed, h, w, stamp=None, stamp_rgb=STAMP_WHITE, floor_rust=1.0):
    """Repainted dumpster plate: dents, runs, chips down to primer and rust, rust eating up from the floor."""
    v = 1.0 - (np.arange(h, dtype=np.float32)[:, None] + 0.5) / h
    sx = max(1, round(w / h))
    broad = _noise(seed, h, w, 3, 3 * sx)
    mottle = _noise(seed + 1, h, w, 14, 14 * sx, 4)
    fine = _noise(seed + 2, h, w, h // 5, w // 5, 2)
    rgb = np.ones((h, w, 3), np.float32) * np.asarray(DUMPSTER_GREEN, np.float32)
    rgb *= (0.86 + 0.22 * broad + 0.08 * (mottle - 0.5) + 0.04 * (fine - 0.5))[..., None]
    relief = 5.0 * broad + 0.5 * fine
    rough = 0.44 + 0.14 * mottle
    if stamp is not None:
        ink = stamp * _smooth(0.20, 0.34, _noise(seed + 5, h, w, 34, 34 * sx, 3))
        rgb = _mix(rgb, stamp_rgb, ink * 0.92)
        rough = rough * (1 - ink) + 0.55 * ink
    scrape = np.clip(_scuffs(seed + 3, h, w, 60 * sx, 0.22 * h, 1.6, 0.35) * 1.3, 0.0, 1.0)
    foot = _smooth(0.34, 0.0, v) * floor_rust
    top = _smooth(0.95, 1.0, v)
    chips = _smooth(0.66, 0.72, mottle * 0.72 + fine * 0.28 + 0.24 * foot + 0.12 * top)
    bleed = np.clip(_drips(seed + 6, h, w, 34 * sx, 0.75) * _smooth(0.35, 0.60, mottle) + foot * (0.35 + 0.5 * mottle), 0, 1)
    rgb = _mix(rgb, (0.330, 0.175, 0.085), bleed * 0.55)
    rust_tone = np.stack([0.34 + 0.20 * fine, 0.150 + 0.12 * fine, 0.060 + 0.06 * fine], -1)
    rust = np.clip(chips + scrape * 0.55 * foot, 0.0, 1.0)
    rgb = rgb * (1 - rust[..., None]) + rust_tone * rust[..., None]
    bare = np.clip(scrape * (1.0 - foot) * (1.0 - chips), 0.0, 1.0)
    rgb = _mix(rgb, (0.46, 0.47, 0.46), bare * 0.55)
    grime = _smooth(0.16, 0.0, v + 0.10 * (mottle - 0.5)) * floor_rust
    rgb = _mix(rgb, (0.120, 0.105, 0.085), grime * 0.6)
    relief = relief - 1.4 * chips + 0.9 * chips * fine - 0.8 * bare
    rough = rough + 0.34 * rust + 0.15 * bleed + 0.15 * grime - 0.08 * bare
    metal = np.clip(0.85 * bare + 0.10 * rust, 0.0, 1.0)
    return rgb, relief, rough, metal, 1.0 - 0.35 * _smooth(0.07, 0.0, v)


def _melted(seed, h, w):
    """Burnt polyethylene: glossy where it ran, matt and ashy where it charred, blistered in between."""
    flow = _noise(seed, h, w, 3, 26, 3)
    char = _smooth(0.34, 0.60, _noise(seed + 1, h, w, 4, 4, 4))
    cells = _noise(seed + 2, h, w, 34, 34, 2)
    blister = _smooth(0.60, 0.78, cells)
    ash = _smooth(0.62, 0.80, _noise(seed + 3, h, w, 9, 9, 4)) * char
    rgb = np.ones((h, w, 3), np.float32) * np.array((0.085, 0.135, 0.098), np.float32) * (0.75 + 0.5 * flow)[..., None]
    rgb = _mix(rgb, (0.035, 0.034, 0.033), char * 0.9)
    rgb = _mix(rgb, (0.115, 0.095, 0.070), blister * 0.35)
    rgb = _mix(rgb, (0.360, 0.350, 0.330), ash * 0.50)
    relief = 6.0 * flow + 3.0 * blister + 1.0 * cells
    rough = 0.24 + 0.52 * char + 0.16 * ash - 0.06 * blister
    return rgb, relief, rough, 0.0, 1.0 - 0.25 * char


def _ribbed_lid(seed, h, w):
    """Black dumpster lid: shallow moulded corrugation along the slope, grey with sun and dust."""
    rgb, relief, rough, metal, ao = _hdpe((0.070, 0.072, 0.076), seed, h, w, grime=0.35)
    dust = _smooth(0.45, 0.85, _noise(seed + 9, h, w, 5, 5, 4))
    return _mix(rgb, (0.330, 0.315, 0.285), dust * 0.28), relief, rough + 0.12 * dust, metal, ao


def _tread(seed, h, w):
    """Solid rubber tyre, one lap across u: chevron lugs with grit in the grooves."""
    u = (np.arange(w, dtype=np.float32)[None, :] + 0.5) / w
    v = (np.arange(h, dtype=np.float32)[:, None] + 0.5) / h
    lug = _smooth(0.28, 0.44, np.abs(((u * 20 + np.abs(v - 0.5) * 1.6) % 1.0) - 0.5) * 2)
    n = _noise(seed, h, w, 24, 24, 2)
    rgb = np.ones((h, w, 3), np.float32) * (0.055 + 0.030 * n)[..., None]
    rgb = _mix(rgb, (0.230, 0.205, 0.170), (1 - lug) * (0.35 + 0.4 * n))
    return rgb, 5.0 * lug + n, 0.84 + 0.08 * n, 0.0, 0.65 + 0.35 * lug


def _rubber(seed, h, w):
    n = _noise(seed, h, w, 12, 12, 3)
    rgb = np.ones((h, w, 3), np.float32) * (0.055 + 0.050 * n)[..., None]
    return _mix(rgb, (0.240, 0.215, 0.180), _smooth(0.52, 0.80, n) * 0.5), 1.2 * n, 0.82 + 0.08 * n, 0.0, 1.0


def _galvanised(seed, h, w):
    n = _noise(seed, h, w, 16, 16, 3)
    fine = _noise(seed + 1, h, w, 80, 80, 1)
    rust = _smooth(0.62, 0.74, _noise(seed + 2, h, w, 9, 9, 4))
    rgb = np.ones((h, w, 3), np.float32) * (0.36 + 0.16 * n + 0.05 * fine)[..., None]
    rgb = _mix(rgb, (0.370, 0.190, 0.095), rust * 0.8)
    return rgb, 0.6 * fine + 0.8 * rust, 0.40 + 0.14 * n + 0.34 * rust, 0.88 * (1 - 0.85 * rust), 1.0


def _hazard(seed, h, w):
    u = (np.arange(w, dtype=np.float32)[None, :] + 0.5) / w
    v = (np.arange(h, dtype=np.float32)[:, None] + 0.5) / h
    s = _smooth(0.46, 0.54, np.abs(((u + v) * 3.0) % 1.0 - 0.5) * 2)
    worn = _smooth(0.60, 0.72, _noise(seed, h, w, 16, 16, 4))
    rgb = _mix(np.ones((h, w, 3), np.float32) * np.array((0.62, 0.075, 0.060), np.float32), (0.86, 0.86, 0.83), s)
    rgb = _mix(rgb, (0.300, 0.190, 0.120), worn * 0.8)
    return rgb, 0.8 * (1 - worn), 0.36 + 0.40 * worn, 0.0, 1.0


def _normal_map(relief, strength=0.55):
    gy, gx = np.gradient(relief.astype(np.float32))
    nx, ny = -gx * strength, gy * strength                                 # rows run down, +G is up (glTF / OpenGL)
    inv = 1.0 / np.sqrt(nx * nx + ny * ny + 1.0)
    return np.stack([nx * inv, ny * inv, inv], -1) * 0.5 + 0.5


# ------------------------------------------------------------------------------ what is printed on them

def _stamp_cart(h, w, big, arrows):
    """Front of a roll-cart. The lift bar crosses it at v 0.70 - 0.84, so the print sits below, between the two frame ribs.
    The panel is about twice as tall as it is wide: drawn at 1:2 and squeezed into the square region."""
    m = np.zeros((h * 2, w), np.float32)
    c, h2 = w * 0.5, h * 2
    _text(m, "CITY OF PORTLAND", c, h2 * 0.385, 30, w * 0.60, 0.16)
    _text(m, big, c, h2 * 0.455, 84, w * 0.64, 0.20, stencil=True)
    if arrows:
        _recycle_arrows(m, c, h2 * 0.628, 84)
    else:
        for y in (0.525, 0.540):
            _stroke(m, [(w * 0.19, h2 * y), (w * 0.81, h2 * y)], 2.2)
        _text(m, "NO HOT ASHES", c, h2 * 0.590, 34, w * 0.48, 0.16)
        _text(m, "NO LIQUIDS", c, h2 * 0.640, 34, w * 0.40, 0.16)
    _text(m, "BUREAU OF PLANNING", c, h2 * 0.765, 24, w * 0.52, 0.16)
    _text(m, "& SUSTAINABILITY", c, h2 * 0.795, 24, w * 0.52, 0.16)
    return m.reshape(h, 2, w).mean(1)


def _stamp_lid(h, w, text, arrows):
    m = np.zeros((h, w), np.float32)
    if arrows:
        _recycle_arrows(m, w * 0.5, h * 0.44, 64)
        _text(m, text, w * 0.5, h * 0.72, 40, w * 0.62, 0.18)
    else:
        _text(m, text, w * 0.5, h * 0.52, 52, w * 0.66, 0.19)
    return m


def _stamp_crate(h, w):
    """The crate front is wider than tall: letters are drawn narrow here and come out square on the panel."""
    m = np.zeros((h, w), np.float32)
    _text(m, "GLASS", w * 0.5, h * 0.34, 120, w * 0.66, 0.20, stencil=True)
    _text(m, "ONLY", w * 0.5, h * 0.60, 120, w * 0.66, 0.20, stencil=True)
    _text(m, "CITY OF PORTLAND", w * 0.5, h * 0.795, 30, w * 0.70, 0.15)
    return m


def _stamp_dumpster(h, w):
    m = np.zeros((h, w), np.float32)
    _text(m, "ARROW SANITARY", w * 0.5, h * 0.29, 74, w * 0.72, 0.19, stencil=True)
    _text(m, "PORTLAND OR", w * 0.5, h * 0.48, 54, w * 0.48, 0.17, stencil=True)
    _text(m, "3 YD", w * 0.27, h * 0.67, 46, None, 0.18, stencil=True)
    _text(m, "NO PARKING", w * 0.62, h * 0.67, 46, w * 0.36, 0.18, stencil=True)
    return m


def paint_atlas():
    """(albedo, normal, ORM) as SIZE x SIZE x 3 float arrays, 0..1. Albedo is sRGB."""
    alb = np.full((SIZE, SIZE, 3), 0.2, np.float32)
    nor = np.ones((SIZE, SIZE, 3), np.float32) * np.array((0.5, 0.5, 1.0), np.float32)
    orm = np.ones((SIZE, SIZE, 3), np.float32) * np.array((1.0, 0.7, 0.0), np.float32)

    def put(name, surface):
        x, y, w, h = REGIONS[name]
        rgb, relief, rough, metal, ao = surface
        sl = np.s_[y:y + h, x:x + w]
        alb[sl] = np.clip(rgb, 0.02, 0.96)
        nor[sl] = _normal_map(relief)
        orm[sl][..., 0] = np.clip(ao, 0.0, 1.0)
        orm[sl][..., 1] = np.clip(rough, 0.08, 0.98)
        orm[sl][..., 2] = np.clip(metal, 0.0, 1.0)

    def size(name):
        return REGIONS[name][3], REGIONS[name][2]

    for k, (cart, rgb, word, lid_word) in enumerate((("green", GREEN, "GARBAGE", "GARBAGE"), ("blue", BLUE, "RECYCLING", "RECYCLE"))):
        h, w = size(cart + "_side")
        put(cart + "_side", _hdpe(rgb, 100 + 40 * k, h, w))
        put(cart + "_front", _hdpe(rgb, 110 + 40 * k, h, w, stamp=_stamp_cart(h, w, word, k == 1)))
        put(cart + "_lid", _hdpe(rgb, 120 + 40 * k, h, w, grime=0.25, stamp=_stamp_lid(h, w, lid_word, k == 1)))
        put(cart + "_plain", _hdpe(rgb, 130 + 40 * k, 256, 256, grime=0.3))
    h, w = size("yellow_side")
    put("yellow_side", _hdpe(YELLOW, 200, h, w))
    put("yellow_front", _hdpe(YELLOW, 210, h, w, stamp=_stamp_crate(h, w), stamp_rgb=(0.055, 0.060, 0.065)))
    put("yellow_plain", _hdpe(YELLOW, 220, 256, 256, grime=0.3))
    put("yellow_inner", _hdpe(tuple(c * 0.80 for c in YELLOW), 230, 256, 256, grime=1.3))
    put("melted", _melted(300, *size("melted")))
    put("steel_side", _painted_steel(400, *size("steel_side")))
    h, w = size("steel_front")
    put("steel_front", _painted_steel(410, h, w, stamp=_stamp_dumpster(h, w)))
    put("steel_plain", _painted_steel(420, 256, 256, floor_rust=0.15))
    put("black_lid", _ribbed_lid(500, *size("black_lid")))
    put("black_plain", _hdpe((0.070, 0.072, 0.076), 510, 256, 256, grime=0.4))
    for name, rgb in (("green", GREEN), ("blue", BLUE), ("yellow", YELLOW), ("steel", DUMPSTER_GREEN)):
        albedo, relief, rough, metal, _ = _hdpe(tuple(c * 0.50 for c in rgb), 560, 128, 128, grime=0.0)
        put(name + "_shade", (albedo, relief * 0.4, rough + 0.15, metal, 0.55))
    put("hazard", _hazard(520, 256, 256))
    put("tread", _tread(530, 256, 256))
    put("sidewall", _rubber(540, 256, 256))
    put("galv", _galvanised(550, 256, 256))
    dark = np.zeros((256, 256), np.float32)
    put("shadow", (np.full((256, 256, 3), 0.025, np.float32), dark, dark + 0.9, 0.0, dark + 0.3))
    return alb, nor, orm


# ============================================================================== geometry

def _v(x, y, z):
    return np.array((x, y, z), np.float64)


def _unit(a):
    return a / max(float(np.linalg.norm(a)), 1e-12)


def _rot_x(deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return np.array(((1, 0, 0), (0, c, -s), (0, s, c)), np.float64)


class Builder:
    """Collects polygons. Everything is wound counter-clockwise seen from outside."""

    def __init__(self, crease=CREASE_DEG):
        self.crease = crease
        self.verts = []
        self.faces = []                 # vertex index tuples
        self.uvs = []                   # one (u, v) per face corner
        self.parts = []                 # (first face, name) of each closed part, for checking

    def part(self, name):
        self.parts.append((len(self.faces), name))

    def vert(self, p):
        self.verts.append(np.asarray(p, np.float64))
        return len(self.verts) - 1

    def face(self, idx, uvs):
        self.faces.append(tuple(idx))
        self.uvs.append(tuple(uvs))

    def hexa(self, c, region, name="box", faces=None):
        """A box from 8 corners: bottom ring CCW from above, then the top ring. `faces` maps a side to another region;
        sides are bottom, top, and the four walls 0-3 that start at each bottom corner."""
        self.part(name)
        i = [self.vert(p) for p in c]
        quads = {"bottom": (3, 2, 1, 0), "top": (4, 5, 6, 7), 0: (0, 1, 5, 4), 1: (1, 2, 6, 5), 2: (2, 3, 7, 6), 3: (3, 0, 4, 7)}
        for key, q in quads.items():
            r = (faces or {}).get(key, region)
            p = [self.verts[i[k]] for k in q]
            a, b = np.linalg.norm(p[1] - p[0]), np.linalg.norm(p[3] - p[0])
            m = max(a, b, 1e-6)
            a, b = a / m, b / m                                    # keep the texture's proportions
            self.face([i[k] for k in q], [uv(r, 0, 0), uv(r, a, 0), uv(r, a, b), uv(r, 0, b)])

    def box(self, centre, size, region, rot=None, name="box", faces=None):
        hx, hy, hz = (s * 0.5 for s in size)
        ring = [(-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy)]
        c = [_v(x, y, z) for z in (-hz, hz) for x, y in ring]
        r = np.eye(3) if rot is None else rot
        self.hexa([r @ p + np.asarray(centre) for p in c], region, name, faces)

    def rib(self, a, b, out, width, height, region, v=(0.0, 1.0), taper=0.55):
        """A moulded rib standing on a wall from a to b: drafted sides, sloped ends, open at the back. `v` is the height
        in the texture at each end, so grime and rust on a rib line up with the wall it stands on."""
        a, b, out = np.asarray(a), np.asarray(b), _unit(np.asarray(out))
        along = b - a
        length = float(np.linalg.norm(along))
        d = along / length
        side = np.cross(d, out)
        w0, w1 = width * 0.5, width * 0.5 * taper
        run = min(height * 1.05, length * 0.3)
        sunk = out * 0.002
        base = [a - side * w0 - sunk, a + side * w0 - sunk, b + side * w0 - sunk, b - side * w0 - sunk]
        top = [a + d * run - side * w1 + out * height, a + d * run + side * w1 + out * height,
               b - d * run + side * w1 + out * height, b - d * run - side * w1 + out * height]
        i = [self.vert(p) for p in base + top]
        u0 = (len(self.faces) * 0.137) % 0.8                       # no two ribs wear the same scratches
        u1, u2 = u0 + 0.05, u0 + 0.12
        v0, v1 = v
        flank = FLANK.get(region, region)
        for r, q, t in ((region, (4, 5, 6, 7), ((u1, v0), (u2, v0), (u2, v1), (u1, v1))),
                        (flank, (1, 2, 6, 5), ((u2 + 0.05, v0), (u2 + 0.05, v1), (u2, v1), (u2, v0))),
                        (flank, (3, 0, 4, 7), ((u0, v1), (u0, v0), (u1, v0), (u1, v1))),
                        (region, (0, 1, 5, 4), ((u1, v0), (u2, v0), (u2, v0 + 0.03), (u1, v0 + 0.03))),
                        (region, (2, 3, 7, 6), ((u2, v1), (u1, v1), (u1, v1 - 0.03), (u2, v1 - 0.03)))):
            self.face([i[n] for n in q], [uv(r, *c) for c in t])

    def tube(self, pts, radius, segs, region, name="tube"):
        """Round bar through a list of points, mitred at the bends, capped."""
        self.part(name)
        pts = [np.asarray(p, np.float64) for p in pts]
        dirs = [_unit(b - a) for a, b in zip(pts[:-1], pts[1:])]
        ref = _v(0, 0, 1) if abs(dirs[0][2]) < 0.9 else _v(1, 0, 0)
        rings = []
        for k, p in enumerate(pts):
            d = _unit(dirs[max(k - 1, 0)] + dirs[min(k, len(dirs) - 1)])
            e = _unit(np.cross(ref, d))
            f = np.cross(d, e)
            bend = 1.0 / max(float(np.dot(d, dirs[min(k, len(dirs) - 1)])), 0.5)
            rings.append([self.vert(p + (e * math.cos(math.tau * i / segs) + f * math.sin(math.tau * i / segs)) * radius
                                    * (bend if 0 < k < len(pts) - 1 else 1.0)) for i in range(segs)])
        for k in range(len(rings) - 1):
            for i in range(segs):
                j = (i + 1) % segs
                u0, u1 = i / segs, (i + 1) / segs
                self.face((rings[k][i], rings[k][j], rings[k + 1][j], rings[k + 1][i]),
                          [uv(region, u0, k % 2), uv(region, u1, k % 2), uv(region, u1, (k + 1) % 2), uv(region, u0, (k + 1) % 2)])
        cap = [(0.5 + 0.1 * math.cos(math.tau * i / segs), 0.5 + 0.1 * math.sin(math.tau * i / segs)) for i in range(segs)]
        self.face(rings[0][::-1], [uv(region, *c) for c in cap[::-1]])
        self.face(rings[-1], [uv(region, *c) for c in cap])

    def lathe_x(self, centre, profile, segs, name="wheel"):
        """Revolves (x, radius, region) rings about the X axis. A vertex sits exactly at the bottom, so a wheel touches
        the ground at centre z - radius. The first and last rings are closed with a fan."""
        assert segs % 4 == 0
        self.part(name)
        cx, cy, cz = centre
        rings = []
        for x, r, _ in profile:
            rings.append([self.vert((cx + x, cy + r * math.cos(math.tau * i / segs), cz + r * math.sin(math.tau * i / segs)))
                          for i in range(segs)])
        rmax = max(r for _, r, _ in profile)
        for k in range(len(rings) - 1):
            (x0, r0, _), (x1, r1, region) = profile[k], profile[k + 1]
            flat = abs(r1 - r0) > abs(x1 - x0)                     # a disc face: map it face on, else wrap it round
            for i in range(segs):
                j = (i + 1) % segs
                if flat:
                    def m(r, n):
                        a = math.tau * n / segs
                        return uv(region, 0.5 + 0.49 * r / rmax * math.cos(a), 0.5 + 0.49 * r / rmax * math.sin(a))
                    t = [m(r0, i), m(r0, i + 1), m(r1, i + 1), m(r1, i)]
                else:
                    t = [uv(region, i / segs, 0), uv(region, (i + 1) / segs, 0), uv(region, (i + 1) / segs, 1), uv(region, i / segs, 1)]
                self.face((rings[k][i], rings[k][j], rings[k + 1][j], rings[k + 1][i]), t)
        for ring, (x, r, region), flip in ((rings[0], profile[0], True), (rings[-1], profile[-1], False)):
            t = [uv(region, 0.5 + 0.3 * math.cos(math.tau * i / segs), 0.5 + 0.3 * math.sin(math.tau * i / segs)) for i in range(segs)]
            self.face(ring[::-1] if flip else ring, t[::-1] if flip else t)

    def loft(self, levels, mapper, name="loft", cap_bottom=None, cap_top=None):
        """Skins rings of equal length, each CCW from above, from the first to the last. mapper(k, i) -> 4 uvs for the
        quad between level k and k + 1 at ring segment i. Caps are regions for a planar-mapped fan."""
        self.part(name)
        rings = [[self.vert(p) for p in level] for level in levels]
        n = len(rings[0])
        for k in range(len(rings) - 1):
            for i in range(n):
                j = (i + 1) % n
                self.face((rings[k][i], rings[k][j], rings[k + 1][j], rings[k + 1][i]), mapper(k, i))
        for ring, region, flip in ((rings[0], cap_bottom, True), (rings[-1], cap_top, False)):
            if region is None:
                continue
            p = np.array([self.verts[i] for i in ring])
            lo, span = p.min(0), np.maximum(p.max(0) - p.min(0), 1e-6)
            c = self.vert(p.mean(0))
            t = [uv(region, 1.0 - (q[0] - lo[0]) / span[0], 1.0 - (q[1] - lo[1]) / span[1]) for q in p]
            for i in range(n):
                j = (i + 1) % n
                a = (ring[j], ring[i], c) if flip else (ring[i], ring[j], c)
                self.face(a, (t[j], t[i], uv(region, 0.5, 0.5)) if flip else (t[i], t[j], uv(region, 0.5, 0.5)))

    def arrays(self):
        """(verts, triangles, corner uvs) standing exactly on z = 0, with creases split so smooth shading stays crisp."""
        v = np.array(self.verts)
        tris, tuv = [], []
        for f, t in zip(self.faces, self.uvs):
            for k in range(1, len(f) - 1):
                a, b, c = f[0], f[k], f[k + 1]
                if np.linalg.norm(np.cross(v[b] - v[a], v[c] - v[a])) > 1e-9:
                    tris.append((a, b, c))
                    tuv.append((t[0], t[k], t[k + 1]))
        tris, tuv = np.array(tris), np.array(tuv)
        v[:, 2] -= v[np.unique(tris), 2].min()
        v[np.abs(v[:, 2]) < 1e-7, 2] = 0.0

        # Around each vertex, faces that meet across a soft edge share one copy of it; a crease starts another.
        nrm = np.cross(v[tris[:, 1]] - v[tris[:, 0]], v[tris[:, 2]] - v[tris[:, 0]])
        nrm /= np.linalg.norm(nrm, axis=1)[:, None]
        limit = math.cos(math.radians(self.crease))
        edges = {}
        for f, t in enumerate(tris):
            for k in range(3):
                edges.setdefault((min(t[k], t[(k + 1) % 3]), max(t[k], t[(k + 1) % 3])), []).append(f)
        parent = {(f, int(c)): (f, int(c)) for f, t in enumerate(tris) for c in t}

        def root(a):
            while parent[a] != a:
                parent[a] = parent[parent[a]]
                a = parent[a]
            return a

        for (a, b), fs in edges.items():
            for g in fs[1:]:
                if float(nrm[fs[0]] @ nrm[g]) > limit:
                    for c in (int(a), int(b)):
                        parent[root((g, c))] = root((fs[0], c))
        ids, verts, out = {}, [], np.zeros_like(tris)
        for f, t in enumerate(tris):
            for k in range(3):
                r = root((f, int(t[k])))
                if r not in ids:
                    ids[r] = len(verts)
                    verts.append(v[t[k]])
                out[f, k] = ids[r]
        return np.array(verts), out, tuv


# ------------------------------------------------------------------------------ rounded-rectangle sections

def _section(w, d, r, z, nc=3, cy=0.0, extra=(), limit=None):
    """Rounded rectangle, CCW from above, starting at the rear right corner. Order: rear-right arc, right wall, front-right
    arc, front-left arc, left wall, rear-left arc. `extra` adds points on both side walls at those y.
    limit = (y, half_width) pinches everything behind y to that half width, which is what makes room for the wheels."""
    hw, hd = w * 0.5, d * 0.5
    r = min(r, hw * 0.98, hd * 0.98)

    def arc(sx, sy, a0):
        return [(sx * (hw - r) + r * math.cos(math.radians(a0 + 90 * i / nc)),
                 sy * (hd - r) + r * math.sin(math.radians(a0 + 90 * i / nc))) for i in range(nc + 1)]

    ys = sorted(extra)
    pts = arc(1, -1, 270) + [(hw, y) for y in ys] + arc(1, 1, 0) + arc(-1, 1, 90) + [(-hw, y) for y in reversed(ys)] + arc(-1, -1, 180)
    out = []
    for x, y in pts:
        if limit is not None and y < limit[0]:
            x = max(-limit[1], min(limit[1], x))
        out.append(_v(x, y + cy, z))
    return out


def _wall_mapper(levels, side, front, v_of, nc=3, extra=0, front_width=None):
    """UVs for a stack of _section rings: the flat front gets its own region, face on; both sides and the back wrap `side`."""
    n = 4 * (nc + 1) + 2 * extra
    right_end = 2 * nc + extra + 1                                 # segments 0 .. right_end - 1 are the right wall + corners
    width = front_width or max(abs(l[right_end][0]) * 2 for l in levels)
    run = []
    for level in levels:
        p = np.array(level)
        seg = np.linalg.norm(np.roll(p, -1, 0) - p, axis=1)
        right = np.concatenate([[0], np.cumsum(seg[:right_end])])
        left = np.concatenate([[0], np.cumsum(seg[right_end + 1:n - 1])])
        run.append((right / max(right[-1], 1e-9), left / max(left[-1], 1e-9)))

    def mapper(k, i):
        v0, v1 = v_of(k), v_of(k + 1)
        if i == right_end:                                         # front
            a, b = levels[k], levels[k + 1]
            j = i + 1
            return [uv(front, 0.5 - a[i][0] / width, v0), uv(front, 0.5 - a[j][0] / width, v0),
                    uv(front, 0.5 - b[j][0] / width, v1), uv(front, 0.5 - b[i][0] / width, v1)]
        if i == n - 1:                                             # back
            a, b = levels[k], levels[k + 1]
            return [uv(side, 0.5 + a[i][0] / width, v0), uv(side, 0.5 + a[0][0] / width, v0),
                    uv(side, 0.5 + b[0][0] / width, v1), uv(side, 0.5 + b[i][0] / width, v1)]
        s, o = (0, i) if i < right_end else (1, i - right_end - 1)
        return [uv(side, run[k][s][o], v0), uv(side, run[k][s][o + 1], v0), uv(side, run[k + 1][s][o + 1], v1), uv(side, run[k + 1][s][o], v1)]

    return mapper


def _top_mapper(levels, region, n):
    """Planar, from above, readable by someone standing at the front."""
    p = np.concatenate([np.array(l) for l in levels])
    lo, span = p.min(0), p.max(0) - p.min(0)

    def at(q):
        return uv(region, 1.0 - (q[0] - lo[0]) / span[0], 1.0 - (q[1] - lo[1]) / span[1])

    return lambda k, i: [at(levels[k][i]), at(levels[k][(i + 1) % n]), at(levels[k + 1][(i + 1) % n]), at(levels[k + 1][i])]


# ============================================================================== the bins

def roll_cart(colour):
    """65-gallon city roll-cart: 0.60 wide, 1.04 tall to the handle. Wheels and the two front feet carry it at z = 0."""
    b = Builder()
    side, front, lid, plain = colour + "_side", colour + "_front", colour + "_lid", colour + "_plain"
    rim = 0.925

    # --- body. Width, depth, corner radius by height; behind y = -0.07 the lower body is pinched in for the wheels.
    def section(z, grow=0.0, pinch=None):
        t = (z - 0.03) / (rim - 0.03)
        w, d = 0.450 + 0.100 * t + grow, 0.500 + 0.110 * t + grow
        return _section(w, d, 0.055 + 0.01 * t, z, extra=(-0.075, -0.065), limit=(-0.07, pinch) if pinch else None, cy=0.012 * t)

    zs = [0.030, 0.052, 0.262, 0.292, 0.845, 0.852, 0.900, rim]
    levels = [section(0.030, -0.030, 0.168), section(0.052, 0.0, 0.180), section(0.262, 0.0, 0.192), section(0.292),
              section(0.845), section(0.852, 0.030), section(0.900, 0.034), section(rim, 0.016)]
    b.loft(levels, _wall_mapper(levels, side, front, lambda k: zs[k] / rim, extra=2), "body", cap_bottom=plain, cap_top="shadow")

    def wall(sx, sy, z, across=0.0):
        """A point on the flat of a wall at height z, and that wall's outward direction."""
        t = (z - 0.03) / (rim - 0.03)
        hw, hd = 0.225 + 0.050 * t, 0.250 + 0.055 * t
        return _v(sx * hw + (across if sy else 0), sy * hd + 0.012 * t + (across if sx else 0), z)

    # --- moulded ribs: three down each side, two framing the print, three on the back
    for sx in (-1, 1):
        for y, lo in ((-0.150, 0.310), (0.030, 0.085), (0.165, 0.085)):
            b.rib(wall(sx, 0, lo, y), wall(sx, 0, 0.835, y * 1.10), (sx, 0, -0.056), 0.034, 0.011, side, (lo / rim, 0.9))
        b.rib(wall(0, 1, 0.085, sx * 0.158), wall(0, 1, 0.640, sx * 0.184), (0, 1, -0.075), 0.022, 0.009, side, (0.09, 0.69))
    for x in (-0.11, 0.0, 0.11):
        b.rib(wall(0, -1, 0.100, x), wall(0, -1, 0.830, x * 1.2), (0, -1, -0.048), 0.030, 0.010, side, (0.11, 0.9))

    # --- lift pocket and galvanised catch bar across the front, which the truck's arm hooks
    p = wall(0, 1, 0.728)
    b.box((0, p[1] + 0.000, 0.728), (0.400, 0.010, 0.105), plain, name="lift pocket")
    for z in (0.668, 0.788):
        b.box((0, wall(0, 1, z)[1] + 0.012, z), (0.430, 0.036, 0.018), plain, name="lift lip")
    for sx in (-1, 1):
        b.box((sx * 0.206, p[1] + 0.012, 0.728), (0.018, 0.036, 0.104), plain, name="lift cheek")
    b.tube([(-0.200, p[1] + 0.018, 0.738), (0.200, p[1] + 0.018, 0.738)], 0.0115, 8, "galv", "catch bar")

    # --- front feet
    for sx in (-1, 1):
        c = [(sx * 0.130 - 0.050, 0.120, 0), (sx * 0.130 + 0.050, 0.120, 0), (sx * 0.130 + 0.050, 0.212, 0), (sx * 0.130 - 0.050, 0.212, 0)]
        t = [(x + (0.006 if x > sx * 0.130 else -0.006), y + (0.008 if y > 0.15 else -0.008), 0.040) for x, y, _ in c]
        b.hexa([_v(*q) for q in c + t], plain, "foot")

    # --- axle and wheels: 9 in solid rubber on a plastic hub, tucked under the shoulder
    wr, ay = 0.114, -0.232
    b.tube([(-0.268, ay, wr), (0.268, ay, wr)], 0.0095, 8, "galv", "axle")
    for sx in (-1, 1):
        x = sx * 0.232
        outer = [(-0.027, 0.030, "black_plain"), (-0.027, 0.070, "black_plain"), (-0.019, 0.074, "sidewall"), (-0.025, 0.104, "sidewall"),
                 (-0.016, wr, "sidewall"), (0.016, wr, "tread"), (0.025, 0.104, "sidewall"), (0.019, 0.074, "sidewall"),
                 (0.027, 0.070, "black_plain"), (0.027, 0.030, "black_plain"), (0.034, 0.024, "black_plain")]
        # the hub boss faces outward on both sides
        prof = outer if sx > 0 else [(-q, r, outer[min(n + 1, len(outer) - 1)][2]) for n, (q, r, _) in reversed(list(enumerate(outer)))]
        b.lathe_x((x, ay, wr), prof, 16)

    # --- lid: overlapping skirt, domed top, a panel step, and a lift lip at the front
    def lid_ring(w, d, r, z, fall=0.0):
        return [q - _v(0, 0, fall * (q[1] + 0.3) / 0.6) for q in _section(w, d, r, z, cy=0.014)]

    levels = [lid_ring(0.580, 0.642, 0.070, 0.893), lid_ring(0.606, 0.668, 0.075, 0.890), lid_ring(0.610, 0.672, 0.078, 0.936),
              lid_ring(0.586, 0.648, 0.075, 0.953, 0.004), lid_ring(0.500, 0.560, 0.070, 0.972, 0.010),
              lid_ring(0.470, 0.530, 0.065, 0.967, 0.010), lid_ring(0.300, 0.350, 0.060, 0.975, 0.010)]
    top = _top_mapper(levels, lid, 16)
    skirt = _wall_mapper(levels, plain, plain, lambda k: (0.0, 0.1, 0.4, 0.5, 0.6, 0.7, 0.8)[k])
    b.loft(levels, lambda k, i: skirt(k, i) if k < 2 else top(k, i), "lid", cap_bottom="shadow")
    lo, hi = np.concatenate([np.array(l) for l in levels]).min(0), np.concatenate([np.array(l) for l in levels]).max(0)
    ring = [len(b.verts) - 1 - 16 + i for i in range(16)]          # cap_bottom added one vertex after the last ring
    c = b.vert(np.mean([b.verts[i] for i in ring], 0) + _v(0, 0, 0.002))
    at = lambda q: uv(lid, 1.0 - (q[0] - lo[0]) / (hi[0] - lo[0]), 1.0 - (q[1] - lo[1]) / (hi[1] - lo[1]))
    for i in range(16):
        j = (i + 1) % 16
        b.face((ring[i], ring[j], c), (at(b.verts[ring[i]]), at(b.verts[ring[j]]), at(b.verts[c])))
    y0 = 0.014 + 0.336
    b.hexa([_v(-0.130, y0 - 0.012, 0.902), _v(0.130, y0 - 0.012, 0.902), _v(0.110, y0 + 0.036, 0.896), _v(-0.110, y0 + 0.036, 0.896),
            _v(-0.130, y0 - 0.012, 0.930), _v(0.130, y0 - 0.012, 0.930), _v(0.110, y0 + 0.036, 0.912), _v(-0.110, y0 + 0.036, 0.912)],
           plain, "lift lip")

    # --- hinge: knuckles on the lid and body, a steel pin through them
    hy, hz = -0.338, 0.934
    b.tube([(-0.225, hy, hz), (0.225, hy, hz)], 0.0065, 6, "galv", "hinge pin")
    for x, w in ((-0.175, 0.050), (-0.060, 0.036), (0.060, 0.036), (0.175, 0.050)):
        b.tube([(x - w / 2, hy, hz), (x + w / 2, hy, hz)], 0.0165, 8, plain, "knuckle")
        b.box((x, hy + 0.022, hz + (0.006 if abs(x) < 0.1 else -0.014)), (w, 0.046, 0.016), plain, name="knuckle strap")

    # --- push handle: a bar between two arms moulded out of the rear rim
    for sx in (-1, 1):
        x = sx * 0.232
        b.hexa([_v(x - 0.016, -0.392, 0.992), _v(x + 0.016, -0.392, 0.992), _v(x + 0.016, -0.285, 0.855), _v(x - 0.016, -0.285, 0.855),
                _v(x - 0.014, -0.398, 1.030), _v(x + 0.014, -0.398, 1.030), _v(x + 0.014, -0.285, 0.905), _v(x - 0.014, -0.285, 0.905)],
               plain, "handle arm")
    b.tube([(-0.262, -0.398, 1.020), (0.262, -0.398, 1.020)], 0.0175, 10, plain, "push handle")
    return b


def glass_curby():
    """The yellow glass crate: open, flared, 0.59 over the handles, 0.37 deep, 0.335 tall. Stands on its whole base."""
    b = Builder()
    h = 0.335
    outer = [(0.000, 0.424, 0.276, 0.045), (0.012, 0.440, 0.292, 0.050), (0.285, 0.484, 0.334, 0.055), (0.288, 0.512, 0.362, 0.062),
             (0.326, 0.518, 0.368, 0.064), (h, 0.508, 0.358, 0.062)]
    levels = [_section(w, d, r, z) for z, w, d, r in outer]
    zs = [o[0] for o in outer]
    b.loft(levels + [_section(0.484, 0.334, 0.055, h), _section(0.470, 0.320, 0.050, 0.280), _section(0.420, 0.272, 0.044, 0.020)],
           (lambda wall, inner: lambda k, i: wall(k, i) if k < 5 else inner(k - 5, i))(
               _wall_mapper(levels, "yellow_side", "yellow_front", lambda k: zs[k] / h),
               _wall_mapper([levels[-1], _section(0.484, 0.334, 0.055, h), _section(0.470, 0.320, 0.050, 0.280), _section(0.420, 0.272, 0.044, 0.020)],
                            "yellow_inner", "yellow_inner", lambda k: (1.0, 0.98, 0.82, 0.04)[k])),
           "crate", cap_bottom="yellow_plain", cap_top="yellow_inner")

    # --- wall ribs. The front keeps its middle clear for the stencil.
    def wall(sx, sy, z, across):
        t = (z - 0.012) / 0.273
        return _v(sx * (0.220 + 0.022 * t) if sx else across, sy * (0.146 + 0.021 * t) if sy else across, z)

    for sy, xs in ((1, (-0.166, 0.166)), (-1, (-0.155, -0.078, 0.0, 0.078, 0.155))):
        for x in xs:
            b.rib(wall(0, sy, 0.022, x * 0.94), wall(0, sy, 0.280, x * 1.04), (0, sy, -0.077), 0.024, 0.009, "yellow_side", (0.06, 0.84))
    for sx in (-1, 1):
        for y in (-0.092, 0.092):
            b.rib(wall(sx, 0, 0.022, y * 0.94), wall(sx, 0, 0.280, y * 1.04), (sx, 0, -0.080), 0.024, 0.009, "yellow_side", (0.06, 0.84))
        # --- carry handle: a dark hand-hole under a grip that stands off the rim on two cheeks
        x = sx * 0.2385
        b.box((x, 0, 0.246), (0.006, 0.118, 0.040), "shadow", name="hand hole")
        b.box((sx * 0.262, 0, 0.283), (0.046, 0.150, 0.018), "yellow_plain", name="grip shelf")
        b.tube([(sx * 0.281, -0.075, 0.276), (sx * 0.281, 0.075, 0.276)], 0.0125, 8, "yellow_plain", "grip")
        for y in (-0.072, 0.072):
            lo, hi = sx * 0.247, sx * 0.262
            b.hexa([_v(lo - 0.010, y - 0.007, 0.222), _v(lo + 0.010, y - 0.007, 0.222), _v(lo + 0.010, y + 0.007, 0.222), _v(lo - 0.010, y + 0.007, 0.222),
                    _v(hi - 0.024, y - 0.007, 0.282), _v(hi + 0.024, y - 0.007, 0.282), _v(hi + 0.024, y + 0.007, 0.282), _v(hi - 0.024, y + 0.007, 0.282)],
                   "yellow_plain", "grip cheek")
    return b


def melted_slumped():
    """A roll-cart after the fire next door: walls sagged into folds, the lid sunk in, plastic run out round the base."""
    b = Builder(crease=75.0)
    rng = np.random.default_rng(9917)
    n = 32
    ph = rng.uniform(0, math.tau, 9)

    def ring(w, d, z, wob=0.03, fold=0.0, sag=0.0, lean=0.0, k=0):
        """`fold` bulges the wall out on some sides only, and lifts or drops it there, so no crease runs level all round."""
        out = []
        for i in range(n):
            a = math.tau * i / n
            c, s = math.cos(a), math.sin(a)
            sq = (abs(c) ** 5 + abs(s) ** 5) ** -0.2
            f = 1 + wob * (0.55 * math.sin(3 * a + ph[0]) + 0.45 * math.sin(7 * a + ph[1]) + 0.3 * math.sin(12 * a + ph[2]))
            f += fold * (0.5 + 0.5 * math.sin(2 * a + ph[3] + 1.9 * k)) * (0.75 + 0.25 * math.sin(5 * a + ph[4]))
            dz = sag * (0.5 + 0.5 * math.sin(a + ph[5])) + 0.3 * sag * math.sin(3 * a + ph[6])
            dz += 0.035 * (1 if fold or sag else 0) * math.sin(2 * a + ph[7] + 1.3 * k) * min(1.0, z / 0.2)
            out.append(_v(c * sq * w * 0.5 * f + lean * 0.07, s * sq * d * 0.5 * f + lean * 0.10, max(z - dz, 0.0)))
        return out

    levels = [ring(0.590, 0.650, 0.000, 0.100), ring(0.606, 0.666, 0.007, 0.100), ring(0.545, 0.600, 0.022, 0.070), ring(0.455, 0.510, 0.055, 0.030),
              ring(0.445, 0.495, 0.120, 0.025, 0.06, 0.0, 0.0, 0), ring(0.455, 0.510, 0.190, 0.030, 0.20, 0.010, 0.1, 1),
              ring(0.465, 0.520, 0.265, 0.025, 0.03, 0.020, 0.2, 2), ring(0.475, 0.530, 0.340, 0.030, 0.22, 0.040, 0.35, 3),
              ring(0.490, 0.545, 0.425, 0.025, 0.04, 0.070, 0.5, 4), ring(0.505, 0.560, 0.515, 0.030, 0.16, 0.110, 0.65, 5),
              ring(0.535, 0.590, 0.610, 0.030, 0.05, 0.160, 0.8, 6), ring(0.580, 0.635, 0.690, 0.035, 0.03, 0.205, 0.9, 6),
              ring(0.565, 0.620, 0.722, 0.035, 0.02, 0.215, 0.9, 6), ring(0.500, 0.550, 0.712, 0.040, 0.02, 0.210, 0.9, 6),
              ring(0.380, 0.420, 0.630, 0.060, 0.05, 0.150, 0.9, 7), ring(0.190, 0.210, 0.540, 0.080, 0.05, 0.060, 0.9, 7)]
    zs = [float(np.mean([q[2] for q in l])) for l in levels]
    run = np.concatenate([[0], np.cumsum([abs(b1 - a1) + 0.02 for a1, b1 in zip(zs[:-1], zs[1:])])])
    run /= run[-1]

    def mapper(k, i):
        u0, u1 = (abs(2 * ((j / n * 2) % 1.0) - 1) for j in (i, i + 1))     # there and back twice round, so no seam
        return [uv("melted", u0, run[k]), uv("melted", u1, run[k]), uv("melted", u1, run[k + 1]), uv("melted", u0, run[k + 1])]

    b.loft(levels, mapper, "slump", cap_bottom="melted", cap_top="melted")
    # --- what is left of the axle, one wheel, and the handle hanging off the back
    b.tube([(-0.25, -0.300, 0.060), (0.285, -0.305, 0.085)], 0.0095, 6, "galv", "axle")
    b.lathe_x((0.262, -0.300, 0.088), [(-0.026, 0.040, "melted"), (-0.020, 0.082, "melted"), (0.014, 0.088, "melted"), (0.024, 0.070, "melted"),
                                       (0.020, 0.030, "melted")], 12)
    b.tube([(-0.235, -0.180, 0.520), (-0.215, -0.330, 0.560), (-0.060, -0.372, 0.490), (0.110, -0.366, 0.440), (0.225, -0.318, 0.500),
            (0.240, -0.180, 0.480)], 0.0160, 6, "melted", "handle")
    return b


def dumpster_3yd():
    """Front-load 3-yard steel box: 1.85 wide over the fork sleeves, 1.40 deep, 1.28 tall at the hinges, on four casters."""
    b = Builder()
    hw, back, front = 0.820, -0.640, 0.620                          # body half width, rear and front wall at the rim
    floor, zb, zf = 0.165, 1.215, 1.020                             # floor; rim height at the back and at the front
    foot = 0.540                                                    # front wall at the floor: it leans out toward the top

    # --- box: bottom ring then top ring, CCW from above, starting rear left
    c = [_v(-hw, back, floor), _v(hw, back, floor), _v(hw, foot, floor), _v(-hw, foot, floor),
         _v(-hw, back, zb), _v(hw, back, zb), _v(hw, front, zf), _v(-hw, front, zf)]
    b.part("body")
    i = [b.vert(p) for p in c]
    vz = lambda z: (z - floor) / (zb - floor)
    b.face((i[3], i[2], i[1], i[0]), [uv("steel_plain", *t) for t in ((0, 1), (1, 1), (1, 0), (0, 0))])
    b.face((i[4], i[5], i[6], i[7]), [uv("shadow", *t) for t in ((0, 0), (1, 0), (1, 1), (0, 1))])
    b.face((i[0], i[1], i[5], i[4]), [uv("steel_side", *t) for t in ((0, 0), (1, 0), (1, 1), (0, 1))])
    b.face((i[1], i[2], i[6], i[5]), [uv("steel_side", *t) for t in ((0, 0), (0.95, 0), (1, vz(zf)), (0, 1))])
    b.face((i[2], i[3], i[7], i[6]), [uv("steel_front", *t) for t in ((0, 0), (1, 0), (1, 1), (0, 1))])
    b.face((i[3], i[0], i[4], i[7]), [uv("steel_side", *t) for t in ((0.05, 0), (1, 0), (1, 1), (0, vz(zf)))])

    def front_y(z):
        return foot + (front - foot) * (z - floor) / (zf - floor)

    # --- pressed ribs: closely spaced on the sides and back, framing the stencil at the front
    lean = (0, 1, -(front - foot) / (zf - floor))
    for x in (-0.700, 0.700):
        b.rib((x, front_y(0.24), 0.24), (x, front_y(0.95), 0.95), lean, 0.075, 0.030, "steel_side", (vz(0.24), vz(0.95)))
    b.rib((0.655, front_y(0.265), 0.265), (-0.655, front_y(0.265), 0.265), lean, 0.070, 0.028, "steel_side", (0.22, 0.26))
    for x in np.linspace(-0.66, 0.66, 7):
        b.rib((x, back, 0.24), (x, back, 1.14), (0, -1, 0), 0.085, 0.030, "steel_side", (vz(0.24), vz(1.14)))
    for sx in (-1, 1):
        for y in (-0.52, -0.34, -0.16, 0.02, 0.20, 0.38):
            hi = zb + (zf - zb) * (y - back) / (front - back) - 0.075
            b.rib((sx * hw, y, 0.24), (sx * hw, y, 0.555), (sx, 0, 0), 0.085, 0.028, "steel_side", (vz(0.24), vz(0.555)))
            b.rib((sx * hw, y, 0.715), (sx * hw, y, hi), (sx, 0, 0), 0.085, 0.028, "steel_side", (vz(0.715), vz(hi)))

    # --- rim: square tube all round the mouth
    slope = math.degrees(math.atan2(zf - zb, front - back))
    length = math.hypot(front - back, zf - zb) + 0.05
    for sx in (-1, 1):
        b.box((sx * (hw + 0.008), (back + front) / 2, (zb + zf) / 2 - 0.014), (0.052, length, 0.052), "steel_plain", _rot_x(slope), "side rim")
    b.box((0, back - 0.008, zb - 0.014), (2 * hw + 0.060, 0.052, 0.052), "steel_plain", name="rear rim")
    b.box((0, front + 0.008, zf - 0.014), (2 * hw + 0.060, 0.052, 0.052), "steel_plain", name="front rim")

    # --- fork sleeves down both sides, nose tipped down a little, flared and dark at each mouth
    for sx in (-1, 1):
        x, r = sx * (hw + 0.0525), _rot_x(-1.6)
        for dz, size in ((0.062, (0.103, 1.060, 0.010)), (-0.062, (0.103, 1.060, 0.010))):
            b.box(_v(x, 0, 0.635) + r @ _v(0, 0, dz), size, "steel_plain", r, "sleeve plate")
        b.box(_v(x + sx * 0.0465, 0, 0.635), (0.010, 1.060, 0.124), "steel_plain", r, "sleeve web")
        b.box(_v(x - sx * 0.005, 0, 0.635), (0.088, 0.980, 0.112), "shadow", r, "sleeve bore")
        for y in (-0.530, 0.530):
            o = _v(x, 0, 0.635) + r @ _v(0, y, 0)
            b.box(o + _v(0, 0, 0.072), (0.105, 0.045, 0.016), "steel_plain", r, "mouth")
            b.box(o - _v(0, 0, 0.072), (0.105, 0.045, 0.016), "steel_plain", r, "mouth")

    # --- corner posts, rubber bumpers, reflective tape
    for sx in (-1, 1):
        b.box((sx * (hw - 0.012), back + 0.006, 0.69), (0.060, 0.060, 1.02), "steel_plain", name="rear post")
        t = math.degrees(math.atan2(front - foot, zf - floor))
        b.box((sx * (hw - 0.012), front_y(0.59) - 0.004, 0.59), (0.060, 0.060, 0.84), "steel_plain", _rot_x(-t), "front post")
        b.box((sx * (hw - 0.012), front_y(0.50) + 0.0285, 0.50), (0.050, 0.004, 0.34), "hazard", _rot_x(-t), "tape")
        for y in (back - 0.018, front_y(0.215) + 0.022):
            b.box((sx * (hw - 0.020), y, 0.215), (0.110, 0.062, 0.105), "sidewall", name="bumper")
    # --- floor skids
    for y in (-0.430, 0.330):
        b.box((0, y, floor - 0.016), (2 * hw - 0.06, 0.120, 0.034), "steel_plain", name="skid")

    # --- casters: plate, swivel, fork and a 5 in wheel whose lowest point is the ground
    wr = 0.062
    for sx in (-1, 1):
        for y, trail in ((-0.430, -0.022), (0.330, 0.022)):
            x = sx * 0.640
            b.box((x, y, floor - 0.036), (0.110, 0.105, 0.010), "galv", name="caster plate")
            b.box((x, y, floor - 0.048), (0.070, 0.070, 0.016), "galv", name="swivel")
            for s in (-1, 1):
                b.hexa([_v(x + s * 0.030 - 0.003, y + trail - 0.018, wr - 0.014), _v(x + s * 0.030 + 0.003, y + trail - 0.018, wr - 0.014),
                        _v(x + s * 0.030 + 0.003, y + trail + 0.018, wr - 0.014), _v(x + s * 0.030 - 0.003, y + trail + 0.018, wr - 0.014),
                        _v(x + s * 0.030 - 0.003, y - 0.032, floor - 0.054), _v(x + s * 0.030 + 0.003, y - 0.032, floor - 0.054),
                        _v(x + s * 0.030 + 0.003, y + 0.032, floor - 0.054), _v(x + s * 0.030 - 0.003, y + 0.032, floor - 0.054)], "galv", "fork")
            b.lathe_x((x, y + trail, wr), [(-0.021, 0.020, "galv"), (-0.021, 0.044, "galv"), (-0.018, wr, "sidewall"), (0.018, wr, "tread"),
                                          (0.021, 0.044, "sidewall"), (0.021, 0.020, "galv")], 12, "caster wheel")

    # --- twin lids, hinged along the back, lying on the rim
    hinge_y, hinge_z = back - 0.030, zb + 0.040
    b.tube([(-hw - 0.02, hinge_y, hinge_z), (hw + 0.02, hinge_y, hinge_z)], 0.0120, 8, "galv", "hinge rod")
    for sx, lift in ((-1, 0.0), (1, 0.55)):                         # one lid never quite shuts
        x0, lw, ld = sx * 0.4225, 0.825, 1.352
        r = _rot_x(slope + lift)
        o = _v(x0, hinge_y, hinge_z)
        at = lambda x, y, z: o + r @ _v(x, y, z)
        b.hexa([at(-lw / 2, -0.008, -0.010), at(lw / 2, -0.008, -0.010), at(lw / 2, ld, -0.010), at(-lw / 2, ld, -0.010),
                at(-lw / 2, -0.008, 0.012), at(lw / 2, -0.008, 0.012), at(lw / 2, ld, 0.010), at(-lw / 2, ld, 0.010)],
               "black_plain", "lid", {"top": "black_lid", "bottom": "black_plain"})
        up = r @ _v(0, 0, 1)
        for x in np.linspace(-0.33, 0.33, 5):
            b.rib(at(x, 0.075, 0.012), at(x, ld - 0.085, 0.010), up, 0.088, 0.024, "black_lid", taper=0.62)
        b.rib(at(-lw / 2 + 0.03, ld - 0.030, 0.010), at(lw / 2 - 0.03, ld - 0.030, 0.010), up, 0.036, 0.020, "black_plain")
        b.hexa([at(-lw / 2, ld - 0.008, -0.058), at(lw / 2, ld - 0.008, -0.058), at(lw / 2, ld + 0.008, -0.058), at(-lw / 2, ld + 0.008, -0.058),
                at(-lw / 2, ld - 0.010, 0.010), at(lw / 2, ld - 0.010, 0.010), at(lw / 2, ld + 0.008, 0.010), at(-lw / 2, ld + 0.008, 0.010)],
               "black_plain", "lid apron")
        b.tube([at(-0.085, ld + 0.004, -0.022), at(-0.075, ld + 0.034, -0.022), at(0.075, ld + 0.034, -0.022), at(0.085, ld + 0.004, -0.022)],
               0.0085, 6, "black_plain", "lid pull")
        for x in (-0.30, 0.0, 0.30):
            b.tube([at(x - 0.045, 0, 0), at(x + 0.045, 0, 0)], 0.0225, 8, "black_plain", "lid knuckle")
    return b


def build_all():
    """Every mesh of the kit, by the name the game looks it up under."""
    return {
        "Bin_Trash_DarkGreen": roll_cart("green"),
        "Bin_Recycle_LightBlue": roll_cart("blue"),
        "Bin_Glass_Curby": glass_curby(),
        "Bin_Melted_Slumped": melted_slumped(),
        "Dumpster_Commercial_3yd": dumpster_3yd(),
    }


# ============================================================================== Blender side

def _save_png(rgb, path, srgb=False):
    h, w = rgb.shape[:2]
    rgba = np.concatenate([np.asarray(rgb, np.float32), np.ones((h, w, 1), np.float32)], -1)
    im = bpy.data.images.new(path.stem, width=w, height=h, alpha=True)
    im.colorspace_settings.name = "sRGB" if srgb else "Non-Color"
    im.pixels.foreach_set(np.flipud(rgba).ravel())
    im.filepath_raw = str(path)
    im.file_format = "PNG"
    im.save()
    bpy.data.images.remove(im)
    return path


def make_object(name, builder, material):
    verts, tris, tuv = builder.arrays()
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(map(float, p)) for p in verts], [], [tuple(map(int, t)) for t in tris])
    me.polygons.foreach_set("use_smooth", [True] * len(tris))         # creases are already split
    layer = me.uv_layers.new(name="UVMap")
    layer.data.foreach_set("uv", tuv.astype(np.float32).ravel())
    me.materials.append(material)
    me.update()
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def make_pbr_material(alb, nor, orm):
    m = bpy.data.materials.new("V15G_Bins_Atlas")
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    def texture(path, srgb):
        img = bpy.data.images.load(str(path), check_existing=True)
        img.colorspace_settings.name = "sRGB" if srgb else "Non-Color"
        if not img.packed_file:
            img.pack()
        node = nt.nodes.new("ShaderNodeTexImage")
        node.image = img
        return node

    nt.links.new(texture(alb, True).outputs["Color"], bsdf.inputs["Base Color"])
    nm = nt.nodes.new("ShaderNodeNormalMap")
    nt.links.new(texture(nor, False).outputs["Color"], nm.inputs["Color"])
    nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(texture(orm, False).outputs["Color"], sep.inputs["Color"])
    nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
    nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])
    m.use_backface_culling = True
    return m


def verify(path):
    """Reads the GLB back. Every mesh must stand on y = 0 with no node transform, in budget, with sane textures."""
    raw = path.read_bytes()
    n = struct.unpack("<I", raw[12:16])[0]
    doc = json.loads(raw[20:20 + n])
    blob = raw[20 + n + 8:]
    ok, total, names = True, 0, set()
    node_by_mesh = {node["mesh"]: node for node in doc["nodes"] if "mesh" in node}
    for idx, mesh in enumerate(doc["meshes"]):
        node = node_by_mesh.get(idx, {})
        acc = [doc["accessors"][p["attributes"]["POSITION"]] for p in mesh["primitives"]]
        tris = sum(doc["accessors"][p["indices"]]["count"] // 3 for p in mesh["primitives"])
        lo = [min(a["min"][i] for a in acc) for i in range(3)]
        hi = [max(a["max"][i] for a in acc) for i in range(3)]
        total += tris
        name = node.get("name", "?")
        names.add(name)
        good = abs(lo[1]) < 1e-5 and not any(k in node for k in ("translation", "rotation", "scale", "matrix"))
        ok &= good
        print("  %-26s %5d tris  min_y=%+.6f  size %.3f x %.3f x %.3f  %s" % (
            name, tris, lo[1], hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2], "OK" if good else "BAD"))
    wanted = {"Bin_Trash_DarkGreen", "Bin_Recycle_LightBlue", "Bin_Glass_Curby", "Bin_Melted_Slumped", "Dumpster_Commercial_3yd"}
    if names != wanted:
        ok = False
        print("  BAD mesh names:", sorted(names))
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
        print("  %-34s %s %dx%d  max RGB=%d  %s" % (im["name"], im["mimeType"], *img.size, top, "OK" if png_ok else "BAD"))
        bpy.data.images.remove(img)
    print("  TOTAL %d tris of %d, %.2f MB" % (total, TRI_BUDGET, len(raw) / 1e6))
    if not ok or total > TRI_BUDGET:
        raise SystemExit("v15_portland_bins_dumpsters.glb failed its checks")


def main():
    shutil.rmtree(TMP, ignore_errors=True)
    TMP.mkdir(parents=True, exist_ok=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    alb, nor, orm = paint_atlas()
    mat = make_pbr_material(_save_png(alb, TMP / "v15g_atlas_albedo.png", srgb=True),
                            _save_png(nor, TMP / "v15g_atlas_normal.png"),
                            _save_png(orm, TMP / "v15g_atlas_orm.png"))
    obs = [make_object(name, builder, mat) for name, builder in build_all().items()]
    bpy.ops.object.select_all(action="DESELECT")
    for o in obs:
        o.select_set(True)
    bpy.ops.export_scene.gltf(
        filepath=str(OUT), export_format="GLB", use_selection=True,
        export_apply=True, export_yup=True, export_normals=True, export_tangents=True,
        export_materials="EXPORT", export_image_format="AUTO",
    )
    print("\nV16 bins & dumpsters kit:", OUT)
    verify(OUT)
    shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    main()
