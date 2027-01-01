#!/usr/bin/env python3
"""
V9 CITY-WIDE ARCHITECTURAL FACADE PBR ATLASES (outer FMA 09 buildings, >390 m from Station 9)

Writes 5 seamless 1024x1024 facade sets to godot_sim/textures/outer_facades/:
    craftsman_light | multifamily_apt | commercial_brick | craftsman_shingle | modern_townhouse
each with  *_albedo.png (sRGB)  *_normal.png (OpenGL / +Y up, Godot + glTF)  *_roughness.png (linear, 8-bit gray)

SCALE: 1.0 UV tile = 6.4 m wide x 3.2 m tall = 2 window bays x 1 storey.
    uv_scale_x = 1 / 6.4 = 0.15625      uv_scale_y = 1 / 3.2 = 0.3125
    v = 0 is the storey floor line (bottom of the PNG). Windows are centred at u = 0.25 and 0.75, so
    u = 0, 0.5 and 1 are always solid wall: fit a whole number of 0.5-U bays per wall to keep windows uncut.

USAGE
    python3 scripts/build_v9_citywide_facade_textures.py [--only NAME ...] [--out DIR] [--tints]

    --tints also writes craftsman_light_albedo_<paint>.png, where only the siding is painted and the trim, sash
    and glass keep their own colors (a material-level multiply tints those too). They share the
    craftsman_light normal and roughness maps.

Needs only NumPy (PNG encoding is zlib). If the calling python3 has no NumPy, the script re-runs itself with the
NumPy-equipped Python bundled in Blender, so nothing has to be installed.
"""

import argparse
import glob
import os
import struct
import subprocess
import sys
import time
import zlib
from pathlib import Path

try:
    import numpy as np
except ModuleNotFoundError:
    if os.environ.get("V9_FACADE_REEXEC"):
        raise
    for _py in sorted(glob.glob("/Applications/Blender*.app/Contents/Resources/*/python/bin/python3*"), reverse=True):
        _env = dict(os.environ, V9_FACADE_REEXEC="1")
        sys.exit(subprocess.call([_py, os.path.abspath(__file__), *sys.argv[1:]], env=_env))
    sys.exit("NumPy not found: install it for this python3, or install Blender in /Applications.")

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "godot_sim" / "textures" / "outer_facades"

TILE_W, TILE_H = 6.4, 3.2       # metres covered by one tile
OUT_RES = 1024
SS = 2                          # supersampling per axis
N = OUT_RES * SS
DX, DY = TILE_W / N, TILE_H / N  # metres per working pixel

xs = ((np.arange(N) + 0.5) * DX).astype(np.float32)
ys = ((N - np.arange(N) - 0.5) * DY).astype(np.float32)  # row 0 is the top of the image
X, Y = np.meshgrid(xs, ys)
_FX = np.fft.rfftfreq(N, DX)[None, :]
_FY = np.fft.fftfreq(N, DY)[:, None]

GLASS_ROUGH = 0.06
TRIM_ROUGH = 0.45
SIDING_ROUGH = 0.85


# ---------------------------------------------------------------------------------------------------------------------
# Periodic helpers: every filter wraps, so anything built from them tiles exactly
# ---------------------------------------------------------------------------------------------------------------------
def blur(a, sx, sy=None):
    """Periodic Gaussian blur, sigmas in metres."""
    sy = sx if sy is None else sy
    g = np.exp(-2.0 * np.pi ** 2 * ((_FX * sx) ** 2 + (_FY * sy) ** 2))
    return np.fft.irfft2(np.fft.rfft2(a) * g, s=(N, N)).astype(np.float32)


def noise(rng, sx, sy=None):
    """Periodic Gaussian noise with zero mean and unit deviation; feature size sx, sy in metres."""
    n = blur(rng.standard_normal((N, N)).astype(np.float32), sx, sy)
    return (n - n.mean()) / n.std()


def smooth(e0, e1, v):
    t = np.clip((v - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def to_linear(c):
    c = np.asarray(c, np.float32)
    return np.where(c <= 0.04045, c / 12.92, ((np.maximum(c, 0) + 0.055) / 1.055) ** 2.4)


def to_srgb(c):
    c = np.clip(c, 0.0, 1.0)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.power(np.maximum(c, 1e-8), 1 / 2.4) - 0.055)


def rect(x0, x1, y0, y1):
    return (X >= x0) & (X < x1) & (Y >= y0) & (Y < y1)


def periodic_dist(a, b, period):
    d = np.abs(a - b) % period
    return np.minimum(d, period - d)


def vlines(positions, half):
    m = np.zeros((N, N), bool)
    for p in positions:
        m |= periodic_dist(X, p, TILE_W) < half
    return m


def hlines(positions, half):
    m = np.zeros((N, N), bool)
    for p in positions:
        m |= periodic_dist(Y, p, TILE_H) < half
    return m


class Facade:
    """Layered height (m), sRGB albedo, roughness, and masks used by the weathering and bake passes."""

    def __init__(self, seed):
        self.rng = np.random.default_rng(seed)
        self.h = np.zeros((N, N), np.float32)
        self.a = np.zeros((N, N, 3), np.float32)
        self.r = np.full((N, N), SIDING_ROUGH, np.float32)
        self.wall = np.ones((N, N), bool)     # bare wall: receives paint tint and grime
        self.glass = np.zeros((N, N), bool)
        self.streaks = []                     # (x0, x1, y_top, length)

    def fill(self, mask, color=None, height=None, rough=None):
        if color is not None:
            self.a[mask] = color
        if height is not None:
            self.h[mask] = height[mask] if isinstance(height, np.ndarray) else height
        if rough is not None:
            self.r[mask] = rough
        self.wall &= ~mask

    def frame(self, outer, inner, **kw):
        self.fill(outer & ~inner, **kw)

    def glaze(self, mask, box, height, interior):
        """Glass pane: dark room, interior dressing seen through it, and a soft baked sky gradient."""
        x0, x1, y0, y1 = box
        u = (X - x0) / (x1 - x0)
        v = (Y - y0) / (y1 - y0)
        col = np.array([0.105, 0.135, 0.165], np.float32) + 0.05 * (1 - v)[..., None] * np.array([1.0, 0.85, 0.65], np.float32)

        def through(m, c, shade, k):
            nonlocal col
            cc = np.asarray(c, np.float32) * shade[..., None]
            col = np.where(m[..., None], col * (1 - k) + cc * k, col)

        if "curtain" in interior:
            w = interior["curtain"]
            fold = 0.80 + 0.20 * np.sin(2 * np.pi * (X - x0) / 0.055 + 0.9 * np.sin(5 * v))
            edge = w * (1.0 + 0.18 * np.sin(2.6 * v + 0.4))
            through((u < edge) | (u > 1 - edge), (0.62, 0.60, 0.54), fold, 0.66)
        if "blind" in interior:
            slat = ((Y - y0) % 0.050) / 0.050
            shade = 0.72 + 0.28 * smooth(0.0, 0.55, slat) - 0.35 * (slat > 0.86)
            through(v > 1 - interior["blind"], (0.66, 0.66, 0.62), shade, 0.62)
        if "shade" in interior:
            through(v > 1 - interior["shade"], (0.64, 0.60, 0.50), np.ones_like(v), 0.62)
        if "lamp" in interior:
            lu, lv = interior["lamp"]
            glow = np.exp(-(((u - lu) / 0.22) ** 2 + ((v - lv) / 0.16) ** 2))
            col = col + glow[..., None] * np.array([0.075, 0.048, 0.020], np.float32)

        sky = smooth(0.15, 1.05, v + 0.28 * (u - 0.5))
        col = col * (1 - 0.30 * sky[..., None]) + np.array([0.43, 0.54, 0.66], np.float32) * (0.30 * sky)[..., None]
        self.a[mask] = col[mask]
        self.h[mask] = height
        self.r[mask] = GLASS_ROUGH
        self.wall &= ~mask
        self.glass |= mask

    # -- finishing ----------------------------------------------------------------------------------------------------
    def weather(self, grime=0.10, streak=0.22):
        """Broad dirt variation on the wall plus rain streaks fading out below each sill."""
        k = 1.0 + grime * 0.45 * np.clip(noise(self.rng, 0.28, 0.20), -2, 2)
        run = smooth(-0.2, 1.5, noise(self.rng, 0.011, 0.55))
        for x0, x1, y_top, length in self.streaks:
            side = smooth(x0 - 0.02, x0 + 0.03, X) * (1 - smooth(x1 - 0.03, x1 + 0.02, X))
            ends = 0.45 + 0.55 * np.maximum(np.exp(-((X - x0) / 0.07) ** 2), np.exp(-((X - x1) / 0.07) ** 2))
            fall = (Y < y_top) * np.clip(1 - (y_top - Y) / length, 0, 1) ** 1.4
            k = k * (1 - streak * side * ends * fall * (0.25 + 0.75 * run))
        tone = np.stack([k, k ** 1.04, k ** 1.10], -1)
        self.a = np.where(self.wall[..., None], self.a * tone, self.a)

    def bake(self, name, out_dir, shadow=0.42, ao=0.9, soften=0.0016, suffix="", albedo_only=False):
        """Bake overhead-sky shadowing and cavity AO into albedo, derive normals, downsample and write PNGs."""
        h = blur(self.h, soften)
        sh = np.zeros_like(h)
        for d in np.geomspace(0.008, 0.20, 14):      # light from above: does something up-wall overhang this point?
            s = int(round(d / DY))
            sh = np.maximum(sh, np.clip((np.roll(h, s, 0) - h - 0.55 * d) / 0.022, 0, 1) * (1 - 0.55 * d / 0.20))
        sh = blur(sh, 0.005)
        cav = np.clip((blur(self.h, 0.022) - h) / 0.05, 0, 1)
        k = (1 - shadow * np.clip(sh, 0, 1)) * (1 - ao * 0.45 * cav)
        lin = to_linear(self.a) * k[..., None] ** 1.35

        alb = down(lin)
        write_png(out_dir / f"{name}_albedo{suffix}.png", to_srgb(alb))
        if albedo_only:
            return
        gx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) / (2 * DX)
        gy = (np.roll(h, 1, 0) - np.roll(h, -1, 0)) / (2 * DY)
        mag = np.sqrt(gx * gx + gy * gy)
        lim = 1.9 * np.tanh(mag / 1.9) / np.maximum(mag, 1e-6)   # keep deep reveals from flattening to edge-on normals
        n = np.stack([-gx * lim, -gy * lim, np.ones_like(gx)], -1)
        n /= np.linalg.norm(n, axis=-1, keepdims=True)
        n = down(n)
        n /= np.linalg.norm(n, axis=-1, keepdims=True)
        write_png(out_dir / f"{name}_normal.png", n * 0.5 + 0.5)
        write_png(out_dir / f"{name}_roughness.png", down(self.r[..., None])[..., 0])


def down(a):
    return a.reshape(OUT_RES, SS, OUT_RES, SS, -1).mean((1, 3))


def write_png(path, img):
    """8-bit RGB or grayscale PNG with a per-row choice of None/Sub/Up filter."""
    px = (np.clip(img, 0, 1) * 255 + 0.5).astype(np.uint8)
    gray = px.ndim == 2
    bpp = 1 if gray else 3
    rows = px.reshape(px.shape[0], -1)
    sub = rows.copy()
    sub[:, bpp:] -= rows[:, :-bpp]
    up = rows.copy()
    up[1:] -= rows[:-1]
    cand = np.stack([rows, sub, up])
    best = np.abs(cand.astype(np.int8).astype(np.int32)).sum(2).argmin(0)
    data = np.concatenate([best[:, None].astype(np.uint8), cand[best, np.arange(len(rows))]], 1).tobytes()

    def chunk(tag, body):
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body))

    ihdr = struct.pack(">IIBBBBB", px.shape[1], px.shape[0], 8, 0 if gray else 2, 0, 0, 0)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(data, 7)) + chunk(b"IEND", b""))
    tmp.replace(path)


# ---------------------------------------------------------------------------------------------------------------------
# Wall claddings
# ---------------------------------------------------------------------------------------------------------------------
def coursed_pieces(f, courses, min_w, max_w, jitter):
    """Random-width pieces in horizontal courses (shingles, lap boards). Returns per-pixel piece data."""
    e = TILE_H / courses
    idx = np.zeros((courses, N), np.int32)
    gap = np.zeros((courses, N), np.float32)
    low = np.zeros((courses, N), np.float32)
    base = 0
    for c in range(courses):
        w = f.rng.uniform(min_w, max_w, int(TILE_W / min_w) + 1)
        n = max(1, int(np.searchsorted(np.cumsum(w), TILE_W)))
        edges = np.cumsum(w[:n]) * TILE_W / w[:n].sum()
        pos = (xs + f.rng.uniform(0, TILE_W)) % TILE_W
        i = np.minimum(np.searchsorted(edges, pos), n - 1)
        left = np.concatenate([[0.0], edges[:-1]])[i]
        idx[c] = base + i
        gap[c] = np.minimum(pos - left, edges[i] - pos)
        low[c] = f.rng.uniform(0, jitter, n)[i]
        base += n
    k = np.minimum((Y / e).astype(np.int32), courses - 1)
    cols = np.broadcast_to(np.arange(N), (N, N))
    below = (Y - k * e) < low[k, cols]                     # under this piece's raised butt: still the course below
    k2 = np.where(below, (k - 1) % courses, k)
    frac = (Y - k * e + below * e - low[k2, cols]) / e     # 0 at the butt edge, 1 under the next course
    return idx[k2, cols], gap[k2, cols], np.clip(frac, 0, 1), base


def lap_siding(f, color, courses=24, thick=0.013):
    idx, gap, frac, n = coursed_pieces(f, courses, 2.2, 4.2, 0.0)
    tone = f.rng.normal(0, 0.014, n).astype(np.float32)[idx]
    grain = noise(f.rng, 0.055, 0.0022)
    joint = gap < 0.0016
    f.h[:] = thick * (1 - frac) + 0.00018 * grain - 0.004 * joint
    shade = 1 + tone + 0.010 * grain - 0.20 * smooth(0.86, 1.0, frac) - 0.24 * joint
    f.a[:] = np.asarray(color, np.float32) * shade[..., None]
    f.r[:] = SIDING_ROUGH


def shingles(f):
    idx, gap, frac, n = coursed_pieces(f, 16, 0.085, 0.27, 0.011)
    pal = np.array([[0.46, 0.37, 0.29], [0.42, 0.34, 0.27], [0.50, 0.41, 0.32], [0.40, 0.35, 0.30], [0.46, 0.41, 0.36]], np.float32)
    tone = pal[f.rng.integers(0, len(pal), n)] * f.rng.normal(1.0, 0.075, (n, 1)).astype(np.float32)
    shift = f.rng.integers(0, N, n)[idx]
    rows = np.arange(N)[:, None]
    cols = (np.arange(N)[None, :] + shift) % N
    grain = noise(f.rng, 0.0032, 0.085)[rows, cols]        # vertical split grain, different for every shingle
    lift = f.rng.uniform(0, 0.005, n).astype(np.float32)[idx]
    cut = 1 - smooth(0.0015, 0.0045, gap)
    f.h[:] = (0.017 + lift) * (1 - 0.92 * frac) + 0.0009 * grain - 0.011 * cut
    shade = 1 + 0.085 * grain - 0.20 * smooth(0.82, 1.0, frac) + 0.06 * (1 - smooth(0.0, 0.25, frac)) - 0.50 * cut
    f.a[:] = tone[idx] * shade[..., None]
    f.r[:] = 0.88


def bricks(f):
    bw, bh, m = 0.20, TILE_H / 48, 0.0048
    row = np.minimum((Y / bh).astype(np.int32), 47)
    xo = (X + (row % 2) * bw / 2) % TILE_W
    col = np.minimum((xo / bw).astype(np.int32), 31)
    dx = np.minimum(xo - col * bw, (col + 1) * bw - xo)
    dy = np.minimum(Y - row * bh, (row + 1) * bh - Y)
    wob = 0.0010 * noise(f.rng, 0.012)
    d = np.minimum(dx, dy) + wob
    body = smooth(m - 0.0012, m + 0.0022, d)
    pal = np.array([[0.53, 0.27, 0.20], [0.49, 0.24, 0.18], [0.57, 0.31, 0.22], [0.45, 0.23, 0.19], [0.55, 0.33, 0.25], [0.35, 0.20, 0.18]], np.float32)
    pick = f.rng.choice(len(pal), (48, 32), p=[0.27, 0.23, 0.18, 0.15, 0.11, 0.06])
    tone = pal[pick] * f.rng.normal(1.0, 0.055, (48, 32, 1)).astype(np.float32)
    lift = f.rng.normal(0, 0.0009, (48, 32)).astype(np.float32)
    fine = noise(f.rng, 0.0035)
    pits = smooth(1.5, 2.4, noise(f.rng, 0.005))
    c = tone[row, col] * (1 + 0.050 * fine - 0.22 * pits)[..., None]
    mortar = np.array([0.60, 0.57, 0.52], np.float32) * (1 + 0.05 * fine)[..., None]
    f.a[:] = mortar * (1 - body[..., None]) + c * body[..., None]
    f.h[:] = body * (0.0085 + lift[row, col]) + 0.00035 * fine - 0.0012 * pits * body
    f.r[:] = 0.93 * (1 - body) + 0.84 * body


def stucco(f, color):
    a, b = noise(f.rng, 0.006), noise(f.rng, 0.018)
    f.h[:] = 0.0007 * a + 0.0011 * b
    f.a[:] = np.asarray(color, np.float32) * (1 + 0.022 * a + 0.018 * b)[..., None]
    f.r[:] = 0.88


# ---------------------------------------------------------------------------------------------------------------------
# Windows
# ---------------------------------------------------------------------------------------------------------------------
WHITE = (0.875, 0.87, 0.845)


def double_hung(f, cx, w, y0, y1, interior, lites=3, casing=0.115, trim=WHITE):
    """Craftsman lites-over-one double-hung sash with flat casing, crown head, projecting sill and apron."""
    x0, x1 = cx - w / 2, cx + w / 2
    hole = rect(x0, x1, y0, y1)
    f.frame(rect(x0 - casing, x1 + casing, y0, y1 + 0.02), hole, color=trim, height=0.030, rough=TRIM_ROUGH)
    f.fill(rect(x0 - casing - 0.015, x1 + casing + 0.015, y1, y1 + 0.145), trim, 0.036, TRIM_ROUGH)     # head casing
    f.fill(rect(x0 - casing - 0.050, x1 + casing + 0.050, y1 + 0.145, y1 + 0.185), trim, 0.066, TRIM_ROUGH)  # drip cap
    f.fill(rect(x0 - casing + 0.01, x1 + casing - 0.01, y0 - 0.145, y0 - 0.05), trim, 0.026, TRIM_ROUGH)  # apron
    f.fill(rect(x0 - casing - 0.045, x1 + casing + 0.045, y0 - 0.052, y0), trim, 0.072, TRIM_ROUGH)     # sill
    f.streaks.append((x0 - casing - 0.03, x1 + casing + 0.03, y0 - 0.145, 0.60))

    f.fill(hole, tuple(0.88 * c for c in trim), -0.012, TRIM_ROUGH)                                     # jamb stop
    jamb, st, rail = 0.022, 0.048, 0.046
    mid = y0 + (y1 - y0) * 0.56
    a0, a1 = x0 + jamb, x1 - jamb
    for lower in (True, False):
        b0, b1 = (y0 + 0.012, mid + rail / 2) if lower else (mid - rail / 2, y1 - jamb)
        z = -0.034 if lower else -0.020
        if lower:
            b1 = mid - rail / 2 + 0.004
        f.fill(rect(a0, a1, b0, b1), trim, z, TRIM_ROUGH)
        g = (a0 + st, a1 - st, b0 + (0.075 if lower else rail), b1 - (0.006 if lower else st))
        f.glaze(rect(*g), (x0, x1, y0, y1), z - 0.024, interior)
        if not lower:
            for i in range(1, lites):
                xm = g[0] + (g[1] - g[0]) * i / lites
                f.fill(rect(xm - 0.011, xm + 0.011, g[2], g[3]), trim, z - 0.006, TRIM_ROUGH)
                f.glass &= ~rect(xm - 0.011, xm + 0.011, g[2], g[3])


def metal_window(f, x0, x1, y0, y1, color, interior, mullions=(), transoms=(), fr=0.045, depth=0.085, bar=0.040):
    """Recessed aluminium window; mullions are x fractions, transoms are y fractions."""
    hole = rect(x0, x1, y0, y1)
    f.fill(hole, color, -depth + 0.030, 0.38)
    f.glaze(rect(x0 + fr, x1 - fr, y0 + fr, y1 - fr), (x0, x1, y0, y1), -depth, interior)
    for u in mullions:
        xm = x0 + (x1 - x0) * u
        b = rect(xm - bar / 2, xm + bar / 2, y0, y1)
        f.fill(b, color, -depth + 0.026, 0.38)
    for v in transoms:
        ym = y0 + (y1 - y0) * v
        b = rect(x0, x1, ym - bar / 2, ym + bar / 2)
        f.fill(b, color, -depth + 0.026, 0.38)


# ---------------------------------------------------------------------------------------------------------------------
# The 5 facades
# ---------------------------------------------------------------------------------------------------------------------
BAYS = (1.6, 4.8)


def craftsman_light(paint=(0.80, 0.79, 0.76)):
    f = Facade(901)
    lap_siding(f, paint)
    for cx, interior in zip(BAYS, ({"curtain": 0.20, "lamp": (0.55, 0.45)}, {"blind": 0.40})):
        double_hung(f, cx, 1.00, 0.84, 2.42, interior)
    f.weather(grime=0.055, streak=0.26)
    return f


def multifamily_apt():
    f = Facade(902)
    stucco(f, (0.74, 0.715, 0.66))
    bronze = (0.17, 0.145, 0.125)
    for cx, interior in zip(BAYS, ({"blind": 0.55}, {"curtain": 0.17, "lamp": (0.4, 0.5)})):
        x0, x1 = cx - 0.86, cx + 0.86
        f.fill(rect(x0, x1, 0.30, 0.88), (0.43, 0.42, 0.395), -0.014, 0.72)                   # spandrel panel
        for xg in (cx - 0.43, cx, cx + 0.43):
            f.fill(rect(xg - 0.005, xg + 0.005, 0.30, 0.88), (0.25, 0.245, 0.23), -0.024, 0.8)
        metal_window(f, x0, x1, 0.94, 2.46, bronze, interior, mullions=(0.5,))
        f.fill(rect(x0 - 0.05, x1 + 0.05, 0.875, 0.94), (0.80, 0.78, 0.73), 0.045, 0.70)       # cast sill
        f.fill(rect(x0 - 0.05, x1 + 0.05, 2.46, 2.56), (0.80, 0.78, 0.73), 0.030, 0.75)        # lintel
        f.fill(rect(x0 - 0.05, x1 + 0.05, 2.56, 2.575), (0.42, 0.40, 0.37), -0.008, 0.85)      # shadow groove
        f.streaks += [(x0 - 0.04, x0 + 0.10, 0.875, 0.60), (x1 - 0.10, x1 + 0.04, 0.875, 0.60)]
    groove = vlines((0.0, 3.2), 0.007)
    f.fill(groove, (0.45, 0.43, 0.40), -0.010, 0.88)
    f.fill((Y < 0.20) | (Y >= 3.19), (0.63, 0.605, 0.555), 0.020, 0.80)                        # floor-line band
    f.fill((Y >= 0.20) & (Y < 0.218), (0.80, 0.78, 0.73), 0.034, 0.75)                         # band cap
    f.fill((Y >= 3.172) & (Y < 3.19), (0.40, 0.385, 0.35), -0.010, 0.85)                       # drip groove below next floor
    f.wall |= groove
    f.weather(grime=0.040, streak=0.20)
    return f


def commercial_brick():
    f = Facade(903)
    bricks(f)
    stone_n = noise(f.rng, 0.006)
    stone = np.array([0.72, 0.64, 0.51], np.float32) * (1 + 0.035 * stone_n + 0.03 * noise(f.rng, 0.10, 0.02))[..., None]
    wood = (0.155, 0.17, 0.155)

    def put_stone(mask, height):
        f.fill(mask, None, height + 0.0005 * stone_n, 0.78)
        f.a[mask] = stone[mask]

    belt = Y < 2 * TILE_H / 48
    put_stone(belt, 0.030)
    put_stone((Y >= 2 * TILE_H / 48) & (Y < 2 * TILE_H / 48 + 0.022), 0.046)
    w, y0, spring, rise = 1.24, 0.80, 2.36, 0.20
    rad = (w * w / 4 + rise * rise) / (2 * rise)
    yc = spring + rise - rad
    for cx, interior in zip(BAYS, ({"shade": 0.36}, {"curtain": 0.15, "lamp": (0.5, 0.62)})):
        rr = np.sqrt((X - cx) ** 2 + (Y - yc) ** 2)

        def arch(inset, bottom):
            return (np.abs(X - cx) < w / 2 - inset) & (Y >= bottom) & (rr < rad - inset)

        # Sandstone segmental lintel with voussoir joints and a proud keystone
        lint = (np.abs(X - cx) < w / 2 + 0.13) & (rr >= rad - 0.002) & (rr < rad + 0.20) & (Y > spring - 0.015)
        put_stone(lint, 0.018)
        ang = np.arctan2(X - cx, Y - yc)
        step = 2 * np.arcsin((w / 2 + 0.13) / rad) / 7
        joint = lint & (np.abs((ang / step) % 1.0 - 0.5) * step * rad < 0.0035)
        f.fill(joint, (0.50, 0.44, 0.35), 0.010, 0.9)
        put_stone((np.abs(ang) < step * 0.46) & (rr >= rad - 0.012) & (rr < rad + 0.245), 0.034)
        # Timber frame, sashes and glass
        f.fill(arch(0, y0), wood, -0.045, TRIM_ROUGH)
        f.fill(arch(0.052, y0 + 0.05), tuple(c * 1.18 for c in wood), -0.062, TRIM_ROUGH)
        box = (cx - w / 2, cx + w / 2, y0, spring + rise)
        mid, tr = 1.58, 2.18
        pane = arch(0.100, y0 + 0.115)
        bars = (np.abs(X - cx) < 0.027) | (np.abs(Y - tr) < 0.027) | (np.abs(Y - mid) < 0.022)
        f.glaze(pane & ~bars, box, -0.095, interior)
        f.fill(pane & (np.abs(Y - tr) < 0.027), wood, -0.050, TRIM_ROUGH)
        put_stone(rect(cx - w / 2 - 0.10, cx + w / 2 + 0.10, y0 - 0.125, y0), 0.052)
        f.streaks.append((cx - w / 2 - 0.10, cx + w / 2 + 0.10, y0 - 0.125, 0.50))
    f.weather(grime=0.10, streak=0.24)
    return f


def craftsman_shingle():
    f = Facade(904)
    shingles(f)
    navy = np.array([0.125, 0.165, 0.185], np.float32)
    for cx, interior in zip(BAYS, ({"blind": 0.30}, {"curtain": 0.22})):
        w, y0, y1, casing = 0.94, 0.86, 2.40, 0.105
        double_hung(f, cx, w, y0, y1, interior, lites=2, casing=casing)
        for s in (-1, 1):
            a = cx + s * (w / 2 + casing + 0.02)
            b = a + s * 0.37
            sx0, sx1 = min(a, b), max(a, b)
            f.fill(rect(sx0, sx1, y0 - 0.03, y1 + 0.03), navy, 0.040, 0.50)
            for p0, p1 in ((y0 + 0.045, 1.60), (1.68, y1 - 0.045)):
                m = rect(sx0 + 0.05, sx1 - 0.05, p0, p1)
                q = ((Y - p0) % 0.044) / 0.044                     # louvre slats, tilted to shed rain
                f.fill(m, None, 0.012 + 0.020 * (1 - q), 0.50)
                f.a[m] = (navy * (1.12 - 0.50 * smooth(0.60, 1.0, q))[..., None])[m]
    f.weather(grime=0.16, streak=0.24)
    return f


def modern_townhouse():
    f = Facade(905)
    fine = noise(f.rng, 0.010)
    f.a[:] = np.array([0.79, 0.79, 0.775], np.float32) * (1 + 0.008 * fine)[..., None]
    f.h[:] = 0.00025 * fine
    f.r[:] = 0.74
    char = (0.135, 0.142, 0.152)
    # Panels to the right of each window change tone per piece; open-joint reveals between them
    for i, (px0, px1) in enumerate(((0.0, 0.60), (2.66, 3.2), (3.2, 3.80), (5.86, 6.4))):
        for j, (py0, py1) in enumerate(((0.0, 1.14), (1.14, 2.20), (2.20, 3.2))):
            m = rect(px0, px1, py0, py1)
            f.a[m] *= 1 + (((i * 5 + j * 3) % 4) - 1.5) * 0.014
    joints = (vlines((0.0, 3.2), 0.006) | hlines((1.14, 2.20), 0.006))
    f.fill(joints, (0.25, 0.25, 0.25), -0.012, 0.85)
    for px in (0.0, 3.2):                                          # exposed fasteners
        for s in (-1, 1):
            for py in (0.24, 0.66, 1.08, 1.20, 1.67, 2.14, 2.26, 2.66, 3.06):
                d2 = periodic_dist(X, px + s * 0.055, TILE_W) ** 2 + (Y - py) ** 2
                f.fill(d2 < 0.0075 ** 2, (0.55, 0.55, 0.55), 0.0015, 0.5)
    grain = noise(f.rng, 0.11, 0.0030)
    for cx, interior in zip(BAYS, ({"curtain": 0.13}, {"shade": 0.20, "lamp": (0.68, 0.55)})):
        # Cedar rainscreen slats beside the glazing
        c0, c1 = cx - 1.00, cx - 0.58
        m = rect(c0, c1, 0.18, 2.98)
        slat = (Y % (TILE_H / 32)) / (TILE_H / 32)
        k = np.minimum((Y / (TILE_H / 32)).astype(np.int32), 31)
        tone = f.rng.normal(1, 0.07, 32).astype(np.float32)[k]
        openj = slat < 0.11
        f.fill(m, None, np.where(openj, -0.020, 0.012 + 0.0003 * grain).astype(np.float32), 0.62)
        ced = np.array([0.56, 0.355, 0.205], np.float32) * (tone * (1 + 0.075 * grain))[..., None]
        f.a[m] = np.where(openj[..., None], np.array([0.10, 0.075, 0.055], np.float32), ced)[m]
        # Floor-to-ceiling glazing in a charcoal box frame
        x0, x1, y0, y1 = cx - 0.54, cx + 1.02, 0.24, 2.92
        f.fill(rect(x0 - 0.045, x1 + 0.045, y0 - 0.045, y1 + 0.045), char, 0.050, 0.40)
        metal_window(f, x0, x1, y0, y1, char, interior, mullions=(0.36,), fr=0.042, depth=0.060)
        m = rect(x0 + 0.042, x0 + (x1 - x0) * 0.36 - 0.02, 0.0, TILE_H) & (np.abs(Y - 1.14) < 0.022)
        f.fill(m, char, -0.034, 0.38)                              # operable lower sash in the narrow light
    f.fill((Y < 0.13) | (Y >= 3.07), char, 0.022, 0.42)            # metal floor-line band
    for p in (0.13, 3.07):
        f.fill(np.abs(Y - p) < 0.007, tuple(1.5 * c for c in char), 0.032, 0.40)
    f.weather(grime=0.050, streak=0.0)
    return f


FACADES = {
    "craftsman_light": craftsman_light,
    "multifamily_apt": multifamily_apt,
    "commercial_brick": commercial_brick,
    "craftsman_shingle": craftsman_shingle,
    "modern_townhouse": modern_townhouse,
}

# sRGB siding paints for --tints
PAINTS = {
    "cream": (0.86, 0.81, 0.69), "sage": (0.56, 0.62, 0.51), "blue": (0.48, 0.58, 0.66), "ochre": (0.76, 0.62, 0.38),
    "navy": (0.20, 0.25, 0.35), "espresso": (0.29, 0.24, 0.205), "terracotta": (0.62, 0.36, 0.27),
}


def main():
    ap = argparse.ArgumentParser(description="Build the V9 outer-city facade PBR atlases.")
    ap.add_argument("--only", nargs="+", choices=FACADES, default=list(FACADES))
    ap.add_argument("--out", type=Path, default=OUT_DIR)
    ap.add_argument("--tints", action="store_true", help="also write painted craftsman_light albedos with untinted trim")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    for name in args.only:
        t0 = time.time()
        FACADES[name]().bake(name, args.out)
        print(f"  {name}: albedo + normal + roughness  ({time.time() - t0:.1f}s)", flush=True)
    if args.tints:
        for paint, rgb in PAINTS.items():
            craftsman_light(rgb).bake("craftsman_light", args.out, suffix=f"_{paint}", albedo_only=True)
            print(f"  craftsman_light_albedo_{paint}.png", flush=True)
    print(f"Facade atlases in {args.out}  |  uv_scale = ({1 / TILE_W}, {1 / TILE_H})", flush=True)


if __name__ == "__main__":
    main()
