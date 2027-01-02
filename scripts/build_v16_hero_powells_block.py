#!/usr/bin/env python3
"""
V16  POWELL'S BOOKS ON HAWTHORNE + THE 3709-3747 SE HAWTHORNE NORTH BLOCK
-------------------------------------------------------------------------
Blender --background --python scripts/build_v16_hero_powells_block.py
Blender --background --python scripts/build_v16_hero_powells_block.py -- --render /tmp/v16_hero_powells_sheet
python3 scripts/build_v16_hero_powells_block.py --dry-run        (numpy only: geometry, atlas and budget checks, writes nothing)

Writes godot_sim/assets_v4/v16_hero_powells_block.glb, authored 1:1 in Godot world metres (x east, y up, z south), so it
mounts at Vector3.ZERO. Colliders travel in the GLB as empties under PowellsBlock_Markers: BOX_* walls with every entry
alcove open to its door, FLOOR_* alcoves, sidewalk aprons and stoops, RAMP_* the sloped threshold aprons, PROP_* furniture.

Sources (measured, not invented):
  data/buildings.geojson              the five footprints; every wall stands on them
  godot_sim/data/sim_runtime.json     the DEM grid WorldData.sample_height() reads; aprons and furniture are draped on it
  data/pbot_curbs.geojson             Hawthorne north kerb, z = -165.6
  data/street_level_refs/bldg_1S1E01AD-{23600-B2,23900-B5,23900-B6,23900-B7,24000-B1}.jpg
      3709-3715  cream brick, red-brown sashes, corbelled belt course, navy 3709 awning, black awnings, Curios on Hawthorne
      3723       red painted brick, weathered shingle band (only its west edge is in frame; the rest follows the brief)
      3729-3731  red-brown brick, 1948 stone, striped coffee awning, white Meadow awning, black tile, canted windows
      3739       WHITE wall with red 2nd STREET letters, red doors, black tile (see SECOND_ST_WALL)
      3747       navy "Pallet" fascia and ledge, painted white boards, BUY SELL TRADE, blue chair on the ledge
"""
import json
import math
import random
import shutil
import struct
import sys
import tempfile
import zlib
from pathlib import Path

import numpy as np

try:
    import bpy
    from mathutils import Matrix, Vector
except ImportError:                                   # --dry-run works in any python that has numpy
    bpy = None

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "godot_sim" / "assets_v4" / "v16_hero_powells_block.glb"
TMP = Path("/tmp/v16_powells_textures")               # replaced by a private folder in main()
FONTS = Path("/System/Library/Fonts/Supplemental")
MIN_TRIS, MAX_TRIS, N = 13000, 22000, 2048
RNG = random.Random(3723)
NP = np.random.default_rng(3723)

# ------------------------------------------------------------------------------------------------ ground
_rt = json.loads((ROOT / "godot_sim/data/sim_runtime.json").read_text())["dem"]
_D = np.array(_rt["heights"], float).reshape(_rt["ny"], _rt["nx"])


def dem(x, z):
    """Same bilinear sample as WorldData._sample_dem()."""
    fx = (x - _rt["xmin"]) / (_rt["xmax"] - _rt["xmin"]) * (_rt["nx"] - 1)
    fy = (-z - _rt["ymin"]) / (_rt["ymax"] - _rt["ymin"]) * (_rt["ny"] - 1)
    i, j = int(fx), int(fy)
    a, b = fx - i, fy - j
    return float((_D[j, i] * (1 - a) + _D[j, i + 1] * a) * (1 - b) + (_D[j + 1, i] * (1 - a) + _D[j + 1, i + 1] * a) * b)


WALK, KERB_Z = 0.21, -165.6

# Footprints (x, z): SW, SE, then round by the north back to the west, so each edge runs left to right seen from outside.
# grade = DEM height of the record, h = height above it, roof = deck below the parapet top.
BLD = {
    "3709": dict(poly=[(-270.38, -168.80), (-241.81, -168.66), (-241.96, -193.08), (-270.25, -193.03)], grade=49.29, h=8.8, roof=0.75,
                 box=(-270.38, -241.81, -193.08, -168.66)),
    "3723": dict(poly=[(-241.81, -168.66), (-230.18, -168.61), (-229.84, -209.76), (-239.52, -209.80), (-241.21, -209.84), (-241.17, -193.08),
                       (-241.96, -193.08)], grade=49.45, h=5.8, roof=0.80, box=(-241.96, -229.84, -209.84, -168.61)),
    "3729": dict(poly=[(-230.18, -168.61), (-218.88, -168.56), (-218.53, -209.71), (-229.84, -209.76)], grade=49.47, h=5.6, roof=0.70,
                 box=(-230.18, -218.53, -209.76, -168.55)),
    "3739": dict(poly=[(-218.88, -168.56), (-205.66, -168.49), (-205.33, -204.86), (-205.71, -204.86), (-205.63, -209.65), (-218.53, -209.71)],
                 grade=49.47, h=5.4, roof=0.65, box=(-218.88, -205.33, -209.71, -168.49)),
    "3747": dict(poly=[(-205.66, -168.49), (-192.03, -168.43), (-191.98, -188.13), (-192.32, -188.13), (-192.32, -204.78), (-205.33, -204.86)],
                 grade=49.50, h=5.3, roof=0.60, box=(-205.66, -191.98, -204.86, -168.43)),
}
for _b in BLD.values():
    _b["top"] = _b["grade"] + _b["h"]
    _b["deck"] = _b["top"] - _b["roof"]
    (_x0, _z0), (_x1, _z1) = _b["poly"][:2]
    _b["F"] = max(dem(_x0 + (_x1 - _x0) * t, _z0) for t in np.linspace(0, 1, 9)) + WALK + 0.015      # shop floor, flush with the walk


def srgb(r, g, b, k=1.0):
    f = lambda c: min(1.0, ((c / 255.0) / 12.92 if c <= 10.31 else ((c / 255.0 + 0.055) / 1.055) ** 2.4) * k)
    return (f(r), f(g), f(b), 1.0)


def mul(c, k):
    return (c[0] * k, c[1] * k, c[2] * k, c[3])


WHITE = (1.0, 1.0, 1.0, 1.0)
CREAM_BRICK, CREAM, POWELL_RED = srgb(238, 229, 207), srgb(240, 226, 192), srgb(160, 42, 36)
CRIMSON, SASH, NAVY, BLACK = srgb(158, 18, 30), srgb(138, 74, 58), srgb(34, 46, 86), srgb(30, 30, 33)
STEEL, ALU, GALV, CHARCOAL = srgb(44, 46, 50), srgb(206, 210, 214), srgb(172, 176, 180), srgb(56, 58, 62)
OFFWHITE, SIGN_RED, MEMBRANE, CONCRETE = srgb(238, 236, 230), srgb(204, 24, 36), srgb(206, 205, 198), srgb(188, 184, 174)
PALLET_NAVY, PALLET_RED, SHOP_YELLOW, COFFEE_RED = srgb(32, 60, 112), srgb(150, 52, 44), srgb(226, 200, 130), srgb(150, 42, 40)
# 3739 is white in Street View; the brief asks for charcoal. The photo wins; the charcoal goes into the coping and the
# lintel band. To paint the whole fascia, set this to CHARCOAL.
SECOND_ST_WALL = OFFWHITE

A, I, E, DEC, GLASS = "PB_Atlas", "PB_Interior", "PB_Emissive", "PB_Decal", "PB_GlassClear"
BP, BR, PL = "PB_BrickPainted", "PB_BrickRed", "PB_Plaster"
TILE_M = {BP: 4.88, BR: 4.88, PL: 3.0}                # metres covered by one repeat of the tiling textures


# ------------------------------------------------------------------------------------------------ fonts (TrueType outlines)
class Font:
    def __init__(s, path):
        d = s.d = Path(path).read_bytes()
        t = {}
        for i in range(struct.unpack(">H", d[4:6])[0]):
            tag, _, off, ln = struct.unpack(">4sIII", d[12 + 16 * i:28 + 16 * i])
            t[tag.decode()] = (off, ln)
        s.em, s.long = struct.unpack(">H", d[t["head"][0] + 18:t["head"][0] + 20])[0], struct.unpack(">h", d[t["head"][0] + 50:t["head"][0] + 52])[0]
        s.nh = struct.unpack(">H", d[t["hhea"][0] + 34:t["hhea"][0] + 36])[0]
        s.t, s.cm, c = t, {}, t["cmap"][0]
        for i in range(struct.unpack(">H", d[c + 2:c + 4])[0]):
            pid, eid, off = struct.unpack(">HHI", d[c + 4 + 8 * i:c + 12 + 8 * i])
            o = c + off
            if (pid, eid) == (3, 1) and struct.unpack(">H", d[o:o + 2])[0] == 4:
                n = struct.unpack(">H", d[o + 6:o + 8])[0] // 2
                rd = lambda p, f="H": struct.unpack(f">{n}{f}", d[p:p + 2 * n])
                end, start, delta, ro = rd(o + 14), rd(o + 16 + 2 * n), rd(o + 16 + 4 * n), rd(o + 16 + 6 * n)
                for k in range(n):
                    for ch in range(start[k], min(end[k], 0x2122) + 1):
                        if ro[k] == 0:
                            g = (ch + delta[k]) & 0xFFFF
                        else:
                            p = o + 16 + 6 * n + 2 * k + ro[k] + 2 * (ch - start[k])
                            g = struct.unpack(">H", d[p:p + 2])[0]
                            g = (g + delta[k]) & 0xFFFF if g else 0
                        s.cm[ch] = g

    def glyph(s, ch, res):
        d, g = s.d, s.cm.get(ord(ch), 0)
        h = s.t["hmtx"][0] + 4 * min(g, s.nh - 1)
        adv = struct.unpack(">H", d[h:h + 2])[0] / s.em
        l = s.t["loca"][0]
        a, b = struct.unpack(">II", d[l + 4 * g:l + 4 * g + 8]) if s.long else [2 * v for v in struct.unpack(">HH", d[l + 2 * g:l + 2 * g + 4])]
        if a == b:
            return [], adv
        p = s.t["glyf"][0] + a
        nc = struct.unpack(">h", d[p:p + 2])[0]
        assert nc >= 0, f"composite glyph {ch!r}"
        ends = struct.unpack(f">{nc}H", d[p + 10:p + 10 + 2 * nc])
        q = p + 10 + 2 * nc
        q += 2 + struct.unpack(">H", d[q:q + 2])[0]
        n, fl = ends[-1] + 1, []
        while len(fl) < n:
            f = d[q]; q += 1
            fl.append(f)
            if f & 8:
                fl += [f] * d[q]; q += 1
        axes = []
        for short, same in ((2, 16), (4, 32)):
            v, out = 0, []
            for f in fl:
                if f & short:
                    v += d[q] if f & same else -d[q]; q += 1
                elif not f & same:
                    v += struct.unpack(">h", d[q:q + 2])[0]; q += 2
                out.append(v / s.em)
            axes.append(out)
        cont, k = [], 0
        for e in ends:
            P = [(axes[0][i], axes[1][i], fl[i] & 1) for i in range(k, e + 1)]; k = e + 1
            Q = []                                    # insert the implied on-curve points
            for i, c in enumerate(P):
                pr = P[i - 1]
                if not c[2] and not pr[2]:
                    Q.append(((c[0] + pr[0]) / 2, (c[1] + pr[1]) / 2, 1))
                Q.append(c)
            i0 = next(i for i, c in enumerate(Q) if c[2])
            Q = Q[i0:] + Q[:i0]
            out, i = [], 0
            while i < len(Q):
                a_, b_ = Q[i], Q[(i + 1) % len(Q)]
                out.append(a_[:2])
                if b_[2]:
                    i += 1
                    continue
                c_ = Q[(i + 2) % len(Q)]
                out += [tuple((1 - t) ** 2 * a_[j] + 2 * t * (1 - t) * b_[j] + t * t * c_[j] for j in (0, 1)) for t in np.arange(1, res) / res]
                i += 2
            cont.append(np.array(out))
        return cont, adv


_fonts = {}


def outline(body, font="Arial Bold", res=5, track=0.0):
    """[glyph][contour] point arrays in em units, and the (x0, y0, x1, y1) ink box."""
    f = _fonts.setdefault(font, None) or _fonts.__setitem__(font, Font(FONTS / f"{font}.ttf")) or _fonts[font]
    x, out = 0.0, []
    for ch in body:
        c, adv = f.glyph(ch, res)
        if c:
            out.append([q + (x, 0) for q in c])
        x += adv + track
    P = np.concatenate([q for g in out for q in g])
    return out, (*P.min(0), *P.max(0))


def simplify(p, eps):
    """Douglas-Peucker on a closed contour."""
    def run(a):
        if len(a) < 3:
            return list(a[:-1])
        d = a[-1] - a[0]; L = np.hypot(*d)
        h = np.abs((a[:, 0] - a[0, 0]) * d[1] - (a[:, 1] - a[0, 1]) * d[0]) / L if L > 1e-9 else np.hypot(*(a - a[0]).T)
        k = int(h.argmax())
        return list(a[:1]) if h[k] < eps else run(a[:k + 1]) + run(a[k:])
    k = int(np.hypot(*(p - p[0]).T).argmax())
    return np.array(run(p[:k + 1]) + run(np.vstack([p[k:], p[:1]])))


def area2(p):
    return float(np.sum(p[:, 0] * np.roll(p[:, 1], -1) - np.roll(p[:, 0], -1) * p[:, 1]))


def _cross(o, a, b):
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def earclip(p):
    """Triangles (indices) of a simple polygon, counter-clockwise; bridged duplicates are fine."""
    idx = list(range(len(p)))
    if area2(np.array(p, float)) < 0:
        idx.reverse()
    out = []
    while len(idx) > 3:
        best = None
        for k in range(len(idx)):
            a, b, c = idx[k - 1], idx[k], idx[(k + 1) % len(idx)]
            A_, B_, C_ = p[a], p[b], p[c]
            cr = _cross(A_, B_, C_)
            if cr <= 1e-12:
                if abs(cr) <= 1e-12 and best is None:
                    best = (k, None)
                continue
            if any(_cross(A_, B_, p[j]) >= -1e-12 and _cross(B_, C_, p[j]) >= -1e-12 and _cross(C_, A_, p[j]) >= -1e-12 for j in idx
                   if tuple(p[j]) not in (tuple(A_), tuple(B_), tuple(C_))):
                continue
            best = (k, (a, b, c))
            break
        if best is None:
            raise ValueError("polygon cannot be triangulated")
        if best[1]:
            out.append(best[1])
        idx.pop(best[0])
    return out + [tuple(idx)]


def with_holes(outer, holes):
    """Bridge holes (opposite winding) into one polygon."""
    seg = lambda a, b, c, d: _cross(a, b, c) * _cross(a, b, d) < -1e-15 and _cross(c, d, a) * _cross(c, d, b) < -1e-15
    poly = [tuple(q) for q in outer]
    holes = [[tuple(q) for q in h] for h in holes]
    while holes:
        h = holes.pop(0)
        edges = [(r[i - 1], r[i]) for r in [poly, h] + holes for i in range(len(r))]
        _, i, j = min((math.dist(a, b), i, j) for i, a in enumerate(poly) for j, b in enumerate(h) if not any(seg(a, b, *e) for e in edges))
        poly = poly[:i + 1] + h[j:] + h[:j + 1] + poly[i:]
    return poly


# ------------------------------------------------------------------------------------------------ texture helpers
def spectral(n, beta=1.8, lo=1, hi=None, seed=0):
    """Tileable 1/f noise, 0..1."""
    g = np.random.default_rng(seed)
    f = np.hypot(*np.meshgrid(np.fft.fftfreq(n) * n, np.fft.fftfreq(n) * n))
    amp = np.where((f >= lo) & (f <= (hi or n)), 1.0 / np.maximum(f, 1) ** beta, 0)
    a = np.fft.ifft2(amp * np.exp(2j * np.pi * g.random((n, n)))).real
    return np.clip((a - a.mean()) / (a.std() + 1e-9) * 0.18 + 0.5, 0, 1)


def up(a, n):
    m = a.shape[0]; t = np.arange(n) * m / n; i = t.astype(int); f = t - i
    a = a[i] * (1 - f)[:, None] + a[(i + 1) % m] * f[:, None]
    return a[:, i] * (1 - f)[None] + a[:, (i + 1) % m] * f[None]


def normal_from(h, k):
    dx, dy = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * k, (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * k
    n = np.dstack([-dx, dy, np.ones_like(h)])         # rows run down, green points up
    return n / np.linalg.norm(n, axis=2, keepdims=True) * 0.5 + 0.5


def write_png(path, a):
    a = (np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8)
    h, w, c = a.shape
    raw = np.zeros((h, w * c + 1), np.uint8)
    raw[:, 1:] = a.reshape(h, -1)
    raw[1:, 1:] -= a[:-1].reshape(h - 1, -1)          # "up" filter
    raw[1:, 0] = 2
    ch = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + ch(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, {3: 2, 4: 6}[c], 0, 0, 0))
                     + ch(b"IDAT", zlib.compress(raw.tobytes(), 7)) + ch(b"IEND", b""))


def raster(shape, rings, ss=4):
    """Anti-aliased even-odd fill of closed rings given in pixels (x right, y down)."""
    H, W = shape
    tog = np.zeros((H * ss, W * ss + 1), np.int32)
    for r in rings:
        r = np.asarray(r, float) * ss
        for a, b in zip(r, np.roll(r, -1, 0)):
            if a[1] == b[1]:
                continue
            if a[1] > b[1]:
                a, b = b, a
            ys = np.arange(max(0, math.ceil(a[1] - .5)), min(H * ss, math.ceil(b[1] - .5)))
            if len(ys):
                xs = a[0] + (ys + .5 - a[1]) * (b[0] - a[0]) / (b[1] - a[1])
                np.add.at(tog, (ys, np.clip(np.ceil(xs - .5), 0, W * ss).astype(int)), 1)
    return (np.cumsum(tog, 1)[:, :-1] % 2).reshape(H, ss, W, ss).mean((1, 3))


def stroke(shape, pts, w):
    """Round-capped polyline mask."""
    y, x = np.mgrid[0:shape[0], 0:shape[1]] + 0.5
    m = np.zeros(shape)
    for (ax, ay), (bx, by) in zip(pts, pts[1:]):
        L2 = max((bx - ax) ** 2 + (by - ay) ** 2, 1e-9)
        t = np.clip(((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / L2, 0, 1)
        m = np.maximum(m, np.clip(w / 2 - np.hypot(x - ax - t * (bx - ax), y - ay - t * (by - ay)) + .5, 0, 1))
    return m


def disc(shape, cx, cy, r, r_in=0.0):
    y, x = np.mgrid[0:shape[0], 0:shape[1]] + 0.5
    d = np.hypot(x - cx, y - cy)
    return np.clip(r - d + 0.5, 0, 1) * np.clip(d - r_in + 0.5, 0, 1)


def text_mask(shape, body, cx, cy, width, height, font="Arial Bold", track=0.0, slant=0.0):
    gl, (x0, y0, x1, y1) = outline(body, font, 5, track)
    k = min(width / (x1 - x0), height / (y1 - y0))
    m = np.zeros(shape)
    for g in gl:                                      # per glyph, so overlapping script letters do not cancel out
        m = np.maximum(m, raster(shape, [np.c_[cx + (c[:, 0] - (x0 + x1) / 2 + slant * (c[:, 1] - y0)) * k, cy - (c[:, 1] - (y0 + y1) / 2) * k] for c in g]))
    return m


class Tile:
    """One atlas region: albedo, alpha, roughness, metallic, height, emission."""
    def __init__(s, w, h, rgb=(.5, .5, .5), rough=.6, metal=0.0, alpha=1.0):
        s.w, s.h, s.shape = w, h, (h, w)
        s.rgb = np.ones((h, w, 3)) * np.array(rgb, float)
        s.a, s.ro, s.me, s.z = np.full((h, w), alpha), np.full((h, w), rough), np.full((h, w), metal), np.zeros((h, w))
        s.em, s.k = np.zeros((h, w, 3)), 2.0

    def over(s, m, col, alpha=True):
        c = np.array(col, float)
        s.rgb[:] = s.rgb * (1 - m[..., None]) + c * m[..., None]
        if alpha:
            s.a[:] = np.maximum(s.a, m)
        return s

    def lit(s, k, tint=(1.0, .90, .74)):
        s.em = np.clip(s.rgb * k * np.array(tint), 0, 1)
        return s


def c8(*v):
    return tuple(q / 255 for q in v)


def nz(w, h, beta, lo, seed, hi=None):
    n = 1 << max(5, math.ceil(math.log2(max(w, h))))
    return spectral(n, beta, lo, hi, seed)[:h, :w]


SPINES = [c8(*c) for c in ((150, 34, 30), (28, 58, 112), (34, 92, 60), (206, 160, 52), (228, 218, 194), (88, 42, 96), (204, 92, 34), (26, 108, 116), (44, 38, 34),
                           (118, 74, 42), (192, 188, 178), (172, 56, 84), (70, 98, 144), (122, 132, 66), (236, 236, 228), (20, 20, 24))]


# ------------------------------------------------------------------------------------------------ atlas regions
def t_books():
    """Eight shelf rows of spines. 233 px per metre, rows 0.275 m."""
    t = Tile(1280, 512, (.13, .085, .055), .62)
    for r in range(8):
        x, y1 = 0, 64 * (r + 1)
        while x < t.w:
            if NP.random() < .03:
                x += int(NP.integers(6, 18)); continue                                # a gap on the shelf
            run, c0 = (int(NP.integers(3, 8)), None) if NP.random() < .18 else (1, None)
            w, h, c = int(NP.integers(5, 14)), int(NP.integers(42, 61)), np.array(SPINES[int(NP.integers(len(SPINES)))]) * NP.uniform(.82, 1.1)
            st, foil = int(NP.integers(4)), (.86, .72, .36) if c.mean() < .5 else (.16, .12, .10)
            for _ in range(run):                                                     # matching volumes of a set stand together
                e = min(t.w, x + w)
                if e - x < 3:
                    break
                sh = .62 + .46 * np.sin(np.linspace(.35, 2.8, e - x))
                t.rgb[y1 - h:y1, x:e] = c * sh[None, :, None]
                t.z[y1 - h:y1, x:e] = sh
                if st == 0:
                    t.rgb[y1 - h + 7:y1 - h + 9, x + 1:e - 1] = foil; t.rgb[y1 - 9:y1 - 7, x + 1:e - 1] = foil
                elif st == 1:
                    t.rgb[y1 - h + 10:y1 - h + 26, x + 1:e - 1] = np.array(foil) * .9
                elif st == 2:
                    for q in range(y1 - h + 8, y1 - 14, 3):
                        t.rgb[q:q + 2, x + w // 2 - 1:x + w // 2 + 1] = foil
                x = e
        t.rgb[64 * r:64 * r + 6] *= .55                                               # shade under the shelf above
    return t.lit(.80)


def t_covers():
    """Sixteen face-out covers, 8 x 2 cells of 96 x 128."""
    t = Tile(768, 256, rough=.35)
    for i in range(16):
        x, y = (i % 8) * 96, (i // 8) * 128
        c, d = np.array(SPINES[i]), np.array(SPINES[(i * 7 + 4) % 16])
        q = Tile(96, 128, c * 1.05)
        k = i % 5
        if k == 0: q.over(disc(q.shape, 48, 78, 27), d).over(disc(q.shape, 48, 78, 15), c)
        elif k == 1: q.over(raster(q.shape, [[(0, 128), (96, 128), (96, 74), (58, 50), (30, 84), (0, 66)]]), d)
        elif k == 2: q.over(raster(q.shape, [[(8, 46), (88, 46), (88, 120), (8, 120)]]), d).over(disc(q.shape, 60, 72, 12), (.95, .9, .78))
        elif k == 3: [q.over(stroke(q.shape, [(0, 56 + 14 * j), (48, 46 + 14 * j), (96, 60 + 14 * j)], 6), d) for j in range(5)]
        else: q.over(raster(q.shape, [[(48, 44), (80, 118), (16, 118)]]), d)
        ink = (.97, .95, .88) if c.mean() < .55 else (.10, .09, .10)
        for j, w in enumerate((70, 54)):
            q.rgb[12 + 13 * j:20 + 13 * j, 48 - w // 2:48 + w // 2] = np.where((NP.random(w) > .16)[None, :, None], ink, q.rgb[12 + 13 * j:20 + 13 * j, 48 - w // 2:48 + w // 2])
        t.rgb[y:y + 128, x:x + 96] = q.rgb
    return t.lit(.72)


def t_wood(w, h, base, planks=0, seed=0, lit=0.0):
    t = Tile(w, h, base, .48)
    g = up(spectral(256, 1.1, 2, None, 200 + seed), 1024)
    s = g[(np.arange(h) * 3) % 1024][:, (np.arange(w) // 9) % 1024] * .65 + nz(w, h, 1.4, 2, 210 + seed) * .35      # grain runs along u
    k = .70 + .60 * s
    if planks:
        ph = h // planks; row = np.arange(h) // ph
        k *= (.82 + .34 * np.random.default_rng(seed).random(planks + 1))[row][:, None]
        y, x = np.mgrid[0:h, 0:w]
        gap = (y % ph < 2) | ((x + (row * 197)[:, None]) % w < 2)
        k = np.where(gap, .30, k); t.z = np.where(gap, 0, .6) + s * .2
    else:
        t.z = s * .5
    t.rgb *= k[..., None]
    return t.lit(lit) if lit else t


def t_subway(base, seed, rough=.10):
    """Glazed 150 x 75 mm tile, running bond. 1.2 x 0.6 m, repeats in u."""
    t = Tile(512, 256, base, rough)
    y, x = np.mgrid[0:256, 0:512]; r = y // 32; xs = (x + (r % 2) * 32) % 512; c = xs // 64
    tone = np.random.default_rng(seed).random((8, 8))[r, c]
    e = np.minimum(np.minimum(y % 32, 31 - y % 32), np.minimum(xs % 64, 63 - xs % 64))
    g = np.clip(1 - (e - 1) / 1.5, 0, 1)
    t.rgb *= (.82 + .36 * tone)[..., None]
    t.rgb = t.rgb * (1 - g[..., None]) + np.array([.46, .45, .42]) * g[..., None]
    t.ro = rough + .7 * g; t.z = np.clip(e / 5, 0, 1); t.k = 1.6
    return t


def t_terracotta():
    """Small square quarry tile in the recessed entries, 112 mm. 1.8 x 1.8 m."""
    t = Tile(256, 256, c8(158, 98, 74), .58)
    y, x = np.mgrid[0:256, 0:256]; tone = NP.random((16, 16))[y // 16, x // 16]
    e = np.minimum(np.minimum(y % 16, 15 - y % 16), np.minimum(x % 16, 15 - x % 16)); g = np.clip(1 - e, 0, 1)
    t.rgb *= (.80 + .34 * tone)[..., None]
    t.rgb = t.rgb * (1 - g[..., None]) + np.array([.36, .31, .28]) * g[..., None]; t.z = 1 - g
    return t


def t_shingle():
    """Weathered, mossy shingles above the Powell's sign. 2.4 x 1.2 m, repeats in u."""
    t = Tile(512, 256, c8(92, 96, 88), .92)
    y, x = np.mgrid[0:256, 0:512]; r = y // 32; xs = (x + r * 37) % 512; c = xs // 32
    tone = NP.random((8, 16))[r, c]; moss = nz(512, 256, 1.5, 3, 221)
    k = (.62 + .55 * tone) * (.58 + .42 * np.clip((y % 32) / 9, 0, 1)); k = np.where(xs % 32 < 2, k * .45, k)
    t.rgb = t.rgb * k[..., None] * (1 - .35 * np.clip((moss - .5) * 4, 0, 1)[..., None] * np.array([.7, .1, .9])); t.z = (y % 32) / 32 * .8 + tone * .3
    return t


def t_window(i):
    """Upstairs sash: 0 blinds, 1 half-drawn shade, 2 curtains, 3 dark room. Sky reflection on the upper half."""
    t = Tile(192, 288, c8(38, 42, 46), .07)
    y = np.linspace(0, 1, 288)[:, None]
    if i == 0: t.rgb = np.where(((np.arange(288) % 9) < 6)[:, None, None], c8(186, 184, 172), c8(110, 110, 104)) * np.ones((1, 192, 1))
    elif i == 1: t.rgb[:150] = c8(206, 202, 186); t.rgb[146:150] = c8(120, 112, 98)
    elif i == 2:
        f = .78 + .22 * np.sin(np.arange(192) * .42); m = np.abs(np.arange(192) - 96) > 40
        t.rgb[:, m] = (np.array(c8(212, 204, 188)) * f[:, None])[m]
    sky = np.array(c8(150, 176, 200)) * (.75 + .5 * nz(192, 288, 1.8, 1, 230 + i)[..., None])
    k = (.52 - .38 * y)[..., None]
    t.rgb = t.rgb * (1 - k) * .80 + sky * k
    return t


def t_garments():
    """A packed clothes rail, 3.2 x 1.35 m."""
    t = Tile(768, 320, c8(64, 60, 58), .85)
    pal = [c8(*c) for c in ((36, 40, 52), (92, 108, 132), (150, 60, 44), (196, 178, 140), (64, 78, 52), (222, 216, 204), (112, 76, 52), (38, 38, 40), (170, 128, 62), (126, 46, 66), (74, 112, 124))]
    x = 4
    while x < 760:
        w, L = int(NP.integers(16, 34)), int(NP.integers(190, 312)); c = np.array(pal[int(NP.integers(len(pal)))]); e = min(764, x + w)
        sh = .70 + .34 * np.sin(np.linspace(.2, 2.9, e - x)) * (.85 + .15 * np.sin(np.arange(e - x) * 1.1))
        b = c * sh[None, :, None] * np.ones((L - 10, 1, 1))
        st = NP.integers(5)
        if st == 0: b[::14] *= .55; b[1::14] *= .55
        elif st == 1: b[:, ::6] *= .7; b[::12] *= .7
        t.rgb[10:L, x:e] = b; t.z[10:L, x:e] = sh; t.rgb[4:10, x + w // 2 - 1:x + w // 2 + 1] = .7; x = e - int(NP.integers(0, 5))
    t.rgb[2:5] = .74
    return t.lit(.72, (1, .96, .88))


def t_goods(kind):
    """Shelf of small goods, 2.0 x 1.0 m: jars and chocolate (Meadow), sneakers, or curios."""
    t = Tile(384, 192, {"jars": c8(120, 78, 46), "shoes": c8(196, 190, 180), "curios": c8(74, 48, 34)}[kind], .5)
    for r in range(3):
        y1 = 64 * (r + 1) - 5; t.rgb[y1:y1 + 5] = c8(150, 104, 62) if kind != "shoes" else c8(120, 120, 122); x = 6
        while x < 360:
            if kind == "shoes":
                c = np.array(SPINES[int(NP.integers(16))]); q = [(x, y1), (x, y1 - 20), (x + 9, y1 - 26), (x + 20, y1 - 15), (x + 36, y1 - 10), (x + 38, y1)]
                t.over(raster(t.shape, [q]), c).over(raster(t.shape, [[(x, y1), (x, y1 - 4), (x + 38, y1 - 4), (x + 38, y1)]]), (.95, .94, .92)); x += 46
            else:
                w, h = int(NP.integers(10, 24)), int(NP.integers(18, 46)); h = h if kind == "curios" else min(h, 34)
                c = np.array(SPINES[int(NP.integers(16))]) if kind == "curios" or NP.random() < .35 else np.array([(.90, .86, .80), (.84, .62, .56), (.52, .50, .50), (.93, .90, .88)][int(NP.integers(4))])
                t.rgb[y1 - h:y1, x:x + w] = c * (.68 + .4 * np.sin(np.linspace(.3, 2.8, min(w, 384 - x))))[None, :, None]; t.rgb[y1 - h:y1 - h + 5, x:x + w] *= .45
                t.rgb[y1 - h // 2:y1 - h // 2 + 6, x + 2:x + w - 2] = .93; x += w + int(NP.integers(2, 9))
    return t.lit(.72)


def t_blade():
    t = Tile(256, 256, c8(178, 20, 28), .35); S = t.shape; w = (.985, .97, .92)
    fr = 1 - raster(S, [[(12, 12), (244, 12), (244, 244), (12, 244)]])
    t.over(fr, c8(246, 236, 210)).over(raster(S, [[(18, 18), (238, 18), (238, 21), (18, 21)], [(18, 235), (238, 235), (238, 238), (18, 238)]]), w)
    t.over(text_mask(S, "POWELL'S", 128, 72, 200, 50), w).over(text_mask(S, "BOOKS", 128, 128, 200, 52), w)
    pg = [[(128, 190), (76, 178), (52, 184), (52, 222), (78, 216), (128, 228), (178, 216), (204, 222), (204, 184), (180, 178)]]       # an open book
    return t.over(raster(S, pg), w).over(stroke(S, [(128, 191), (128, 227)], 3), c8(178, 20, 28)).lit(.92, (1, 1, 1))


def t_stone():
    t = Tile(256, 104, c8(214, 206, 188), .88); t.rgb *= (.88 + .24 * nz(256, 104, 1.1, 4, 241))[..., None]
    m = text_mask(t.shape, "1948", 128, 52, 206, 62, "Times New Roman Bold"); t.z = -m * 1.0; t.k = 3
    return t.over(m * .72, c8(84, 76, 64))


def t_card():
    t = Tile(128, 128, (.97, .95, .88), .7); S = t.shape
    t.over(raster(S, [[(0, 0), (128, 0), (128, 34), (0, 34)]]), c8(170, 22, 30)).over(text_mask(S, "STAFF PICK", 64, 17, 112, 16), (1, 1, 1))
    for i in range(6): t.over(stroke(S, [(14, 50 + 12 * i), (114 - 17 * (i % 3), 50 + 12 * i)], 3), (.25, .25, .32))
    return t.lit(.75)


def t_menu():
    t = Tile(256, 128, c8(34, 36, 36), .8); S = t.shape; w = (.93, .92, .87)
    t.over(text_mask(S, "COFFEE", 64, 18, 90, 16), w)
    for i, s in enumerate(("ESPRESSO", "CAPPUCCINO", "LATTE", "DRIP", "TEA")): t.over(text_mask(S, s, 58, 42 + 17 * i, 92, 9), w).over(text_mask(S, "%d.%d0" % (3 + i % 3, 5 * (i % 2)), 222, 42 + 17 * i, 40, 9), w)
    return t.lit(.7)


def t_poster(i):
    a, b = np.array(SPINES[(3, 7, 6)[i]]), np.array(SPINES[(0, 4, 1)[i]]); t = Tile(96, 128, a, .8); S = t.shape
    return t.over(disc(S, 48, 74, 30), b).over(disc(S, 48, 74, 16), a).over(raster(S, [[(10, 10), (86, 10), (86, 24), (10, 24)], [(24, 112), (72, 112), (72, 119), (24, 119)]]), b)


def t_flat(rgb, rough=.5, metal=0.0, lit=0.0, tint=(1, .90, .74), w=32, noise=0.0, seed=0):
    t = Tile(w, w, rgb, rough, metal)
    if noise:
        t.rgb = np.clip(t.rgb * (1 - noise / 2 + noise * nz(w, w, 1.2, 2, seed))[..., None], 0, 1)
    return t.lit(lit, tint) if lit else t


# --- cut-out decals
def d_text(w, h, lines, col, font="Arial Bold", neon=False, track=0.0, slant=0.0):
    """lines: [(text, cx, cy, width, height[, font])] as fractions of the region."""
    t = Tile(w, h, col, .5, alpha=0.0); m = np.zeros(t.shape)
    for s in lines:
        m = np.maximum(m, text_mask(t.shape, s[0], s[1] * w, s[2] * h, s[3] * w, s[4] * h, s[5] if len(s) > 5 else font, track, slant))
    t.a = m
    return t.lit(1.0, (1, 1, 1)) if neon else t


def d_coffee():
    t = d_text(384, 96, [("good", .20, .5, .34, .60, "Arial Rounded Bold"), ("coffee", .73, .44, .46, .48, "Arial Rounded Bold")], c8(112, 150, 255), neon=True)
    star = [[(160 + r * math.sin(a), 46 - r * math.cos(a)) for a, r in ((math.pi / 5 * i, 25 if i % 2 == 0 else 11) for i in range(10))]]
    t.over(raster(t.shape, star), c8(255, 56, 64)); return t.lit(1.0, (1, 1, 1))


def d_sun():
    t = Tile(192, 192, c8(236, 178, 62), .5, alpha=0.0); S = t.shape
    for i in range(14):
        a = math.tau * i / 14 + .1; r = 92 if i % 2 == 0 else 72
        t.over(raster(S, [[(96 + 44 * math.cos(a - .15), 96 + 44 * math.sin(a - .15)), (96 + r * math.cos(a), 96 + r * math.sin(a)), (96 + 44 * math.cos(a + .15), 96 + 44 * math.sin(a + .15))]]), c8(226, 152, 50))
    return t.over(disc(S, 96, 96, 38), c8(240, 190, 80)).over(stroke(S, [(80, 104), (88, 112), (104, 112), (112, 104)], 4), c8(150, 84, 30)).over(disc(S, 84, 88, 4), c8(150, 84, 30)).over(disc(S, 108, 88, 4), c8(150, 84, 30))


def d_dog():
    """The painted dog's head on the Pallet boards, redrawn loosely."""
    t = Tile(320, 288, (1, 1, 1), .7, alpha=0.0); S = t.shape; cream, tan, ink = c8(236, 218, 150), c8(190, 116, 48), c8(34, 30, 30)
    for a in range(9):
        q = math.radians(-160 + 35 * a + 8); t.over(stroke(S, [(160 + 122 * math.cos(q), 130 + 108 * math.sin(q)), (160 + 154 * math.cos(q), 130 + 134 * math.sin(q))], 4), c8(168, 184, 60))
    head = [(92, 30), (122, 76), (164, 78), (212, 42), (224, 52), (206, 110), (214, 156), (190, 190), (168, 236), (96, 232), (84, 190), (96, 140), (88, 92)]
    t.over(stroke(S, head + head[:1], 7), ink).over(raster(S, [head]), cream)
    for p in ([(92, 34), (118, 74), (96, 90)], [(210, 48), (220, 56), (200, 96), (180, 82)], [(120, 150), (150, 134), (150, 172), (126, 184)], [(106, 196), (128, 200), (112, 226)]): t.over(raster(S, [p]), tan)
    t.over(raster(S, [[(140, 158), (206, 142), (208, 160), (186, 192), (150, 198)]]), c8(176, 40, 54)).over(raster(S, [[(148, 160), (200, 148), (196, 158), (150, 170)]]), (.97, .96, .92))
    t.over(disc(S, 132, 116, 8), ink).over(disc(S, 184, 110, 8), ink).over(disc(S, 206, 138, 9), ink)
    return t.over(stroke(S, [(90, 226), (130, 246), (172, 236)], 17), ink).over(stroke(S, [(94, 228), (130, 245), (168, 236)], 4), (.9, .9, .9))


def d_key():
    t = Tile(96, 320, (.93, .93, .92), .7, alpha=0.0); S = t.shape; w = (.93, .93, .92)
    for m in (disc(S, 48, 46, 22, 14), disc(S, 27, 74, 18, 11), disc(S, 69, 74, 18, 11), stroke(S, [(48, 92), (48, 292)], 7), stroke(S, [(38, 102), (58, 102)], 6), stroke(S, [(50, 262), (72, 262), (72, 278), (50, 278)], 7), stroke(S, [(50, 290), (68, 290)], 6)): t.over(m, w)
    return t


def d_floral():
    t = Tile(96, 320, (.93, .93, .92), .7, alpha=0.0); S = t.shape; w = (.93, .93, .92); q = lambda y: 48 + 20 * math.sin(y / 38)
    t.over(stroke(S, [(q(y), y) for y in range(14, 310, 10)], 4), w)
    for i, y in enumerate(range(34, 300, 44)):
        s = 1 if i % 2 else -1; x = q(y); t.over(stroke(S, [(x, y), (x + 14 * s, y - 12), (x + 24 * s, y - 4), (x + 18 * s, y + 6)], 3), w)
        for k in range(5): t.over(disc(S, x - s * 20 + 6 * math.cos(k * 1.257), y + 8 + 6 * math.sin(k * 1.257), 4), w)
    return t


def leafy(t, n, root, spread, cols, L=(9, 17), flower=None):
    """Scatter of pointed leaves, darker at the back."""
    H, W = t.shape; yy, xx = np.mgrid[-20:21, -20:21]
    for i in range(n):
        f = i / n; a = NP.uniform(-1.3, 1.3); r = NP.uniform(.1, 1) ** .7 * spread; cx, cy = int(root[0] + math.sin(a) * r), int(root[1] - math.cos(a) * r * 1.5)
        if not (21 < cx < W - 21 and 21 < cy < H - 21):
            continue
        l, w, q = NP.uniform(*L), NP.uniform(3, 6), a + 1.57 + NP.normal(0, .6); u, v = xx * math.cos(q) + yy * math.sin(q), -xx * math.sin(q) + yy * math.cos(q)
        m = np.abs(v) < w * np.clip(1 - (u / l) ** 2, 0, 1); c = np.array(cols[int(NP.integers(len(cols)))]) * (.45 + .70 * f)
        t.rgb[cy + yy[m], cx + xx[m]] = c * (1.1 - .4 * (np.abs(v[m]) < .8))[:, None]; t.a[cy + yy[m], cx + xx[m]] = 1
        if flower and f > .6 and NP.random() < .22:
            for k in range(6): t.over(disc(t.shape, cx + 5 * math.cos(k * 1.05), cy + 5 * math.sin(k * 1.05), 3.6), flower)
            t.over(disc(t.shape, cx, cy, 3), c8(250, 220, 90))
    return t


def d_sunflowers():
    t = Tile(160, 224, c8(60, 92, 40), .7, alpha=0.0); S = t.shape
    for x, y in ((50, 56), (108, 44), (82, 96), (128, 104), (34, 112)):
        t.over(stroke(S, [(x, y), (80 + (x - 80) * .25, 222)], 4), c8(70, 104, 44))
    for x, y in ((50, 56), (108, 44), (82, 96), (128, 104), (34, 112)):
        for k in range(13): a = k * .483; t.over(stroke(S, [(x + 11 * math.cos(a), y + 11 * math.sin(a)), (x + 24 * math.cos(a), y + 24 * math.sin(a))], 8), c8(244, 190 - 14 * (k % 2), 32))
        t.over(disc(S, x, y, 13), c8(92, 54, 24))
    return t.lit(.6)


DARKINK, PAPER = c8(26, 26, 28), c8(240, 238, 230)
REGIONS = {
    "books": t_books, "covers": t_covers, "garments": t_garments,
    "planks": lambda: t_wood(512, 256, c8(178, 124, 76), 8, 1, .52), "subway": lambda: t_subway(c8(24, 24, 27), 5), "tile": lambda: t_subway(c8(232, 230, 224), 6, .16), "shingle": t_shingle,
    "wood": lambda: t_wood(256, 128, c8(156, 106, 64), 0, 2), "iwood": lambda: t_wood(256, 128, c8(168, 112, 64), 0, 3, .62), "terracotta": t_terracotta,
    **{f"win{i}": (lambda i=i: t_window(i)) for i in range(4)}, **{k: (lambda k=k: t_goods(k)) for k in ("jars", "shoes", "curios")},
    "blade": t_blade, "stone": t_stone, "card": t_card, "menu": t_menu, **{f"poster{i}": (lambda i=i: t_poster(i)) for i in range(3)},
    "paint": lambda: t_flat((.965, .965, .965), .46, w=128, noise=.05, seed=251), "metal": lambda: t_flat((.93, .93, .93), .36, .55, w=128, noise=.10, seed=252),
    "skylight": lambda: t_flat(c8(176, 198, 208), .10, w=64, noise=.25, seed=253),
    # self-lit interior paints and light sources
    "i_cream": lambda: t_flat(c8(226, 208, 170), .8, lit=.62), "i_white": lambda: t_flat(c8(232, 228, 216), .8, lit=.66), "i_ceil": lambda: t_flat(c8(214, 204, 184), .9, lit=.58),
    "i_green": lambda: t_flat(c8(96, 118, 98), .8, lit=.58), "i_dark": lambda: t_flat(c8(66, 56, 50), .7, lit=.55), "i_red": lambda: t_flat(c8(170, 34, 38), .7, lit=.62),
    "i_grey": lambda: t_flat(c8(140, 138, 134), .8, lit=.58), "i_curtain": lambda: t_flat(c8(222, 204, 168), .9, lit=.70), "i_black": lambda: t_flat(c8(34, 33, 34), .4, lit=.5),
    "i_mann": lambda: t_flat(c8(232, 228, 222), .5, lit=.66), "i_denim": lambda: t_flat(c8(66, 86, 120), .9, lit=.62), "i_olive": lambda: t_flat(c8(104, 102, 62), .9, lit=.62), "i_rust": lambda: t_flat(c8(168, 84, 48), .9, lit=.62),
    "warm": lambda: t_flat(c8(255, 222, 164), .4, lit=1.0, tint=(1, 1, 1)), "letter": lambda: t_flat(c8(252, 246, 232), .4, lit=.80, tint=(1, 1, 1)), "redglow": lambda: t_flat(c8(216, 24, 36), .4, lit=.80, tint=(1, 1, 1)),
    # decals
    "curios_sign": lambda: d_text(384, 192, [("Curios", .5, .36, .80, .50, "Brush Script"), ("on Hawthorne", .5, .80, .66, .17, "Brush Script")], PAPER),
    "curios_line": lambda: d_text(768, 64, [("Vintage and modern, local and handmade", .5, .5, .97, .8, "Arial Rounded Bold")], PAPER),
    "meadow": lambda: d_text(512, 128, [("The Meadow", .5, .5, .94, .78, "Georgia Bold")], c8(236, 176, 62)),
    "meadow_list": lambda: d_text(128, 160, [(s, .5, .13 + .24 * i, .9, .12, "Arial") for i, s in enumerate(("SALT", "CHOCOLATE", "BITTERS", "FLOWERS"))], c8(222, 176, 92)),
    "coffee": d_coffee, "open": lambda: d_text(192, 96, [("OPEN", .5, .5, .9, .66, "Arial Rounded Bold")], c8(255, 66, 46), neon=True), "sun": d_sun,
    "street_red": lambda: d_text(384, 80, [("2nd STREET", .5, .5, .96, .80)], c8(204, 24, 44)),
    "street_white": lambda: d_text(192, 128, [("2nd STREET", .5, .30, .92, .24), ("Store Hours", .5, .60, .62, .12, "Arial"), ("Everyday 11:00 - 8:00", .5, .80, .84, .12, "Arial")], PAPER),
    "buysell": lambda: d_text(256, 256, [("MORE", .5, .10, .74, .13), ("VALUABLE", .5, .25, .80, .12), ("THAN NEW", .5, .40, .80, .12), ("BUY & SELL", .5, .62, .96, .17), ("Secondhand", .5, .79, .62, .09), ("MEN'S / WOMEN'S", .5, .92, .60, .07)], PAPER),
    "trade": lambda: d_text(320, 256, [("BUY", .55, .18, .62, .25, "Arial Black"), ("SELL", .50, .50, .74, .25, "Arial Black"), ("TRADE", .47, .82, .90, .25, "Arial Black")], DARKINK, slant=.18),
    "dog": d_dog, "pallet": lambda: d_text(256, 80, [("Pallet", .5, .5, .94, .90)], DARKINK), "key": d_key, "floral": d_floral, "sunflowers": d_sunflowers,
    "powells_line": lambda: d_text(768, 56, [("POWELL'S BOOKS ON HAWTHORNE", .5, .5, .97, .72)], PAPER, track=.05),
    "plant0": lambda: leafy(Tile(224, 224, c8(40, 70, 30), .7, alpha=0.0), 520, (112, 216), 112, [c8(74, 118, 52), c8(98, 140, 58), c8(56, 96, 50)]),
    "plant1": lambda: leafy(Tile(224, 224, c8(40, 70, 30), .7, alpha=0.0), 480, (112, 216), 104, [c8(64, 104, 54), c8(84, 126, 62)], flower=c8(226, 92, 128)),
    **{"n" + s: (lambda s=s: d_text(128, 56, [(s, .5, .5, .90, .86)], DARKINK if s == "3747" else PAPER)) for s in ("3709", "3713", "3715", "3723", "3729", "3731", "3739", "3747")},
}
REG, PX = {}, {}                                      # name -> uv box (u0, v0, u1, v1), v up; name -> pixel box
ATLAS = {}


def build_atlas():
    """Shelf-pack every region into one 2048 sheet; edges are smeared 4 px outwards so mips do not bleed."""
    tiles = {k: f() for k, f in REGIONS.items()}
    alb, nrm, orm, em = np.full((N, N, 4), .5), np.ones((N, N, 3)) * (.5, .5, 1), np.ones((N, N, 3)) * (1, .6, 0), np.zeros((N, N, 3))
    P, shelves, bottom = 4, [], 0
    for k in sorted(tiles, key=lambda k: (-tiles[k].h, -tiles[k].w)):
        t = tiles[k]; w, h = t.w + 2 * P, t.h + 2 * P
        s = next((s for s in shelves if s[1] >= h and s[2] + w <= N), None)
        if s is None:
            s = [bottom, h, 0]; shelves.append(s); bottom += h
            assert bottom <= N, f"atlas full at {k}"
        x, y = s[2] + P, s[0] + P; s[2] += w
        iy, ix = np.clip(np.arange(-P, t.h + P), 0, t.h - 1), np.clip(np.arange(-P, t.w + P), 0, t.w - 1)
        sl = (slice(y - P, y + t.h + P), slice(x - P, x + t.w + P)); pick = lambda a: a[iy][:, ix]
        if t.a.min() < 1:                             # colour runs on under the cut-out edge
            t.a[[0, -1]] = 0; t.a[:, [0, -1]] = 0
        alb[sl] = np.dstack([pick(t.rgb), pick(t.a)]); nrm[sl] = pick(normal_from(t.z, t.k)) if np.ptp(t.z) else (.5, .5, 1)
        orm[sl] = np.dstack([np.ones_like(pick(t.ro)), pick(t.ro), pick(t.me)]); em[sl] = pick(t.em)
        PX[k] = (x, y, x + t.w, y + t.h); REG[k] = (x / N, 1 - (y + t.h) / N, (x + t.w) / N, 1 - y / N)
    ATLAS.update(albedo=alb, normal=nrm, orm=orm, emission=em)
    return bottom


def tex_brick():
    """Running bond, 24 stretchers x 72 courses on 4.88 m. Painted and bare albedo share one relief and ORM."""
    y, x = np.mgrid[0:N, 0:N]; rf = y * 72 / N; r = rf.astype(int); cf = (x * 24 / N + (r % 2) * .5) % 24; c = cf.astype(int); g = np.random.default_rng(31)
    ey, ex = np.minimum(rf - r, 1 - rf + r) * N / 72, np.minimum(cf - c, 1 - cf + c) * N / 24; e = np.minimum(ey, ex)
    m = np.clip(1 - (e - 1.4) / 1.6, 0, 1)                                            # mortar mask
    tone, hue, pick = (g.random((72, 24))[r, c] for _ in range(3))
    fine, mid = up(spectral(1024, .9, 20, seed=32), N), up(spectral(512, 1.8, 1, 30, seed=33), N)
    streak = np.clip((np.tile(np.convolve(np.tile(g.random(N), 3), np.ones(23) / 23, "same")[N:2 * N][None], (N, 1)) - .55) * 5, 0, 1) * np.clip((mid - .35) * 2, 0, 1)
    k = .90 + .09 * (tone - .5) + .10 * (fine - .5) + .10 * (mid - .5) - .10 * streak - .17 * m
    chip = np.clip((fine + tone * .30 - .93) * 10, 0, 1)[..., None]                    # paint flaked off here and there
    painted = np.dstack([k, k * .992, k * .972]) * (1 - .35 * chip)
    base = np.array([.50, .235, .175]) * (1 - hue[..., None]) + np.array([.40, .175, .145]) * hue[..., None]
    base = np.where((pick > .90)[..., None], np.array([.26, .135, .125]), np.where((pick < .10)[..., None], np.array([.60, .33, .225]), base))
    bare = base * (.80 + .34 * tone + .30 * (fine - .5) + .22 * (mid - .5))[..., None]
    mort = (np.array([.60, .555, .49]) * (.86 + .3 * (fine - .5) + .25 * (mid - .5))[..., None]); bare = bare * (1 - m[..., None]) + mort * m[..., None]
    h = np.clip(e / 4.5, 0, 1) * .8 + fine * .25 + tone * .08
    return painted, bare, normal_from(h, 1.7), np.dstack([np.ones((N, N)), np.clip(.80 + .14 * m - .10 * (mid - .5), 0, 1), np.zeros((N, N))])


def tex_plaster():
    """Neutral fine-grained coat: stucco, concrete, roof membrane, awning cloth. 3 m repeat, tinted per vertex."""
    fine, mid = up(spectral(1024, .6, 40, seed=41), N), up(spectral(512, 1.8, 1, 24, seed=42), N)
    stain = np.clip((up(spectral(256, 1.6, 2, 20, seed=43), N) - .60) * 3, 0, 1)
    a = .92 + .08 * (fine - .5) + .05 * (mid - .5) - .02 * stain
    return np.dstack([a, a * .994, a * .982]), normal_from(fine * .8 + mid * .2, 1.5), np.dstack([np.ones((N, N)), np.clip(.86 - .14 * stain + .08 * (fine - .5), 0, 1), np.zeros((N, N))])


# ------------------------------------------------------------------------------------------------ mesh buckets
BUCKETS = {}
OBJ = "PB_3709"


class Bucket:
    def __init__(s):
        s.v, s.f, s.uv, s.c, s.s = [], [], [], [], []


def bucket(mat):
    return BUCKETS.setdefault((OBJ, mat), Bucket())


def face(mat, pts, uvs, cols, smooth=False):
    b = bucket(mat); i = len(b.v)
    b.v += [tuple(map(float, p)) for p in pts]; b.f.append(tuple(range(i, i + len(pts)))); b.uv += [tuple(map(float, q)) for q in uvs]
    b.c += [cols] * len(pts) if isinstance(cols[0], (int, float)) else list(cols); b.s.append(smooth)


def V(*a):
    return np.array(a, float)


def sub(r, a0, b0, a1, b1):
    return (r[0] + (r[2] - r[0]) * a0, r[1] + (r[3] - r[1]) * b0, r[0] + (r[2] - r[0]) * a1, r[1] + (r[3] - r[1]) * b1)


def quad(mat, p, col=WHITE, uv=None, smooth=False):
    """Four corners, counter-clockwise from the visible side. uv: atlas region name, uv box, or None (metres on tiling materials)."""
    p = [V(*q) for q in p]
    if mat in TILE_M:
        s = 1 / TILE_M[mat]; n = np.cross(p[1] - p[0], p[3] - p[0])
        if uv == "turn":                              # soldier course: the bond turned on its side
            d = (p[1] - p[0]) / max(np.linalg.norm(p[1] - p[0]), 1e-6); uvs = [(q[1] * s, float(q @ d) * s) for q in p]
        elif abs(n[1]) > .7 * np.linalg.norm(n):
            uvs = [(q[0] * s, -q[2] * s) for q in p]
        else:
            d = V(p[1][0] - p[0][0], 0, p[1][2] - p[0][2]); d /= max(np.linalg.norm(d), 1e-6); uvs = [(float(q @ d) * s, q[1] * s) for q in p]
    elif mat == GLASS:
        uvs = [(0, 0), (1, 0), (1, 1), (0, 1)]
    else:
        r = REG[uv] if isinstance(uv, str) else (uv or REG["paint"]); uvs = [(r[0], r[1]), (r[2], r[1]), (r[2], r[3]), (r[0], r[3])]
    face(mat, p, uvs, col, smooth)


def rot_y(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


def rot_x(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])


def box(mat, c, size, col=WHITE, R=None, skip="b", uv=None, front=None):
    """Box at centre c. skip: 'b' bottom, 't' top, 'n' -z, 's' +z, 'w' -x, 'e' +x. front: another region for the +z side."""
    h = V(*size) / 2; R = np.eye(3) if R is None else R; c = V(*c); q = lambda *s: c + R @ (V(*s) * h)
    S = {"s": [(-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)], "n": [(1, -1, -1), (-1, -1, -1), (-1, 1, -1), (1, 1, -1)], "e": [(1, -1, 1), (1, -1, -1), (1, 1, -1), (1, 1, 1)],
         "w": [(-1, -1, -1), (-1, -1, 1), (-1, 1, 1), (-1, 1, -1)], "t": [(-1, 1, 1), (1, 1, 1), (1, 1, -1), (-1, 1, -1)], "b": [(-1, -1, -1), (1, -1, -1), (1, -1, 1), (-1, -1, 1)]}
    for k, pts in S.items():
        if k not in skip:
            quad(mat, [q(*a) for a in pts], col, front if front and k == "s" else uv)


def cyl(mat, a, b, r0, r1, n, col=WHITE, uv="metal", cap=True):
    a, b = V(*a), V(*b); w = (b - a) / np.linalg.norm(b - a); t = V(1, 0, 0) if abs(w[0]) < .9 else V(0, 1, 0)
    u = np.cross(t, w); u /= np.linalg.norm(u); v = np.cross(w, u); ring = lambda c, r: [c + r * (math.cos(math.tau * i / n) * u + math.sin(math.tau * i / n) * v) for i in range(n)]
    P, Q = ring(a, r0), ring(b, r1); k = bucket(mat); base = len(k.v); reg = REG[uv]
    for i in range(n + 1):                            # shared vertices, so the side shades round
        for p, h in ((P[i % n], .05), (Q[i % n], .95)):
            k.v.append(tuple(map(float, p))); k.uv.append((reg[0] + (reg[2] - reg[0]) * i / n, reg[1] + (reg[3] - reg[1]) * h)); k.c.append(col)
    for i in range(n):
        j = base + 2 * i; k.f.append((j, j + 2, j + 3, j + 1)); k.s.append(True)
    if cap and r1 > 0:
        m = ((reg[0] + reg[2]) / 2, (reg[1] + reg[3]) / 2); face(mat, Q, [m] * n, col)


def lathe(mat, at, prof, n, col=WHITE, uv="paint", sx=1.0, sz=1.0, yaw=0.0):
    """Surface of revolution about y; prof = [(radius, height)] bottom to top. Zero radii close it with fans."""
    k = bucket(mat); base = len(k.v); reg = REG[uv]; R = rot_y(yaw); m = len(prof)
    for i in range(n + 1):
        a = math.tau * i / n
        for j, (r, h) in enumerate(prof):
            k.v.append(tuple(map(float, V(*at) + R @ V(r * math.cos(a) * sx, h, -r * math.sin(a) * sz)))); k.uv.append((reg[0] + (reg[2] - reg[0]) * i / n, reg[1] + (reg[3] - reg[1]) * j / (m - 1))); k.c.append(col)
    for i in range(n):
        for j in range(m - 1):
            a, b = base + i * m + j, base + (i + 1) * m + j
            f = (a, b, b + 1, a + 1)
            if prof[j][0] < 1e-6: f = (a, b + 1, a + 1)
            elif prof[j + 1][0] < 1e-6: f = (a, b, a + 1)
            k.f.append(f); k.s.append(True)


def sphere(mat, c, r, n=8, m=5, col=WHITE, uv="warm"):
    lathe(mat, c, [(r * math.sin(math.pi * j / m), -r * math.cos(math.pi * j / m)) if 0 < j < m else (0.0, r * (-1 if j == 0 else 1)) for j in range(m + 1)], n, col, uv)


def flat(mat, pts, y, col=WHITE, uv=None, down=False, size=None):
    """Horizontal polygon [(x, z)]. uv + size: atlas region stretched over size metres (only for small floors)."""
    P = [(p[0], -p[1]) for p in pts]; s = 1 / TILE_M[mat] if mat in TILE_M else 0; r = REG[uv] if uv else None; x0, z0 = min(p[0] for p in P), min(p[1] for p in P)
    w, h = size or (max(p[0] for p in P) - x0, max(p[1] for p in P) - z0)
    for t in earclip(P):
        q = [P[i] for i in (t[::-1] if down else t)]
        face(mat, [(a, y, -b) for a, b in q], [(a * s, b * s) for a, b in q] if s else [(r[0] + (r[2] - r[0]) * min(1, (a - x0) / w), r[1] + (r[3] - r[1]) * min(1, (b - z0) / h)) for a, b in q], col)


def tiled_floor(mat, pts, y, reg, size):
    """Floor polygon cut on a world grid so the atlas region repeats every `size` metres."""
    def clip(poly, k, lim, sign):
        out = []
        for a, b in zip(poly, poly[1:] + poly[:1]):
            da, db = sign * (a[k] - lim), sign * (b[k] - lim)
            if da >= 0: out.append(a)
            if da * db < 0: t = da / (da - db); out.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
        return out
    r = REG[reg]; P = [(p[0], -p[1]) for p in pts]
    for t in earclip(P):                              # convex pieces only, so the clip stays exact
        T = [P[i] for i in t]; lo, hi = np.floor(np.min(T, 0) / size).astype(int), np.ceil(np.max(T, 0) / size).astype(int)
        for i in range(lo[0], hi[0]):
            for j in range(lo[1], hi[1]):
                q = T
                for k, lim, sg in ((0, i * size, 1), (0, (i + 1) * size, -1), (1, j * size, 1), (1, (j + 1) * size, -1)): q = clip(q, k, lim, sg) if q else q
                if len(q) > 2 and abs(area2(np.array(q))) > 1e-4: face(mat, [(a, y, -b) for a, b in q], [(r[0] + (r[2] - r[0]) * (a / size - i), r[1] + (r[3] - r[1]) * (b / size - j)) for a, b in q], WHITE)


class Wall:
    """p0 -> p1 runs left to right as seen from outside. u along the wall, v world height, d outward."""
    def __init__(s, p0, p1):
        s.o = V(p0[0], 0, p0[1]); d = V(p1[0] - p0[0], 0, p1[1] - p0[1]); s.L = float(np.linalg.norm(d)); s.u = d / s.L; s.n = V(-s.u[2], 0, s.u[0])

    def p(s, u, v, d=0.0):
        return s.o + s.u * u + s.n * d + V(0, v, 0)

    def xz(s, u, d=0.0):
        q = s.p(u, 0, d)
        return (q[0], q[2])

    def R(s):
        return np.c_[s.u, V(0, 1, 0), s.n]            # local x = u, z = outward

    def q(s, mat, u0, u1, v0, v1, d=0.0, col=WHITE, uv=None):
        quad(mat, [s.p(u0, v0, d), s.p(u1, v0, d), s.p(u1, v1, d), s.p(u0, v1, d)], col, uv)

    def b(s, mat, u0, u1, v0, v1, d0, d1, col=WHITE, uv=None, ends=True, top=False, bottom=False, back=False):
        """Box standing on the wall; the front always, the other sides on request."""
        s.q(mat, u0, u1, v0, v1, d1, col, uv)
        if ends:
            quad(mat, [s.p(u0, v0, d0), s.p(u0, v0, d1), s.p(u0, v1, d1), s.p(u0, v1, d0)], col, uv); quad(mat, [s.p(u1, v0, d1), s.p(u1, v0, d0), s.p(u1, v1, d0), s.p(u1, v1, d1)], col, uv)
        if top: quad(mat, [s.p(u0, v1, d1), s.p(u1, v1, d1), s.p(u1, v1, d0), s.p(u0, v1, d0)], col, uv)
        if bottom: quad(mat, [s.p(u0, v0, d0), s.p(u1, v0, d0), s.p(u1, v0, d1), s.p(u0, v0, d1)], mul(col, .8), uv)
        if back: quad(mat, [s.p(u1, v0, d0), s.p(u0, v0, d0), s.p(u0, v1, d0), s.p(u1, v1, d0)], col, uv)

    def tiled(s, mat, reg, u0, u1, v0, v1, d, tw, th, col=WHITE):
        """Atlas region repeated over a wall patch by cutting it at the repeats."""
        r = REG[reg]; u = u0
        while u < u1 - 1e-4:
            e = min(u1, u + tw); v = v1
            while v > v0 + 1e-4:                      # courses start under the cap
                f = max(v0, v - th); s.q(mat, u, e, f, v, d, col, sub(r, 0, 1 - (v - f) / th, (e - u) / tw, 1)); v = f
            u = e


def punched(w, mat, u0, u1, v0, v1, holes, d=0.0, col=WHITE):
    """Wall with rectangular openings [(u0, u1, v0, v1)], cut into as few quads as rows allow."""
    vs = sorted({v0, v1, *[min(max(h[k], v0), v1) for h in holes for k in (2, 3)]})
    for a, b in zip(vs, vs[1:]):
        x = u0
        for h in sorted(h for h in holes if h[2] < b - 1e-6 and h[3] > a + 1e-6):
            if h[0] > x + 1e-4: w.q(mat, x, h[0], a, b, d, col)
            x = max(x, h[1])
        if x < u1 - 1e-4: w.q(mat, x, u1, a, b, d, col)


def letters(w, body, uc, vc, height, d, depth=.10, mat=E, uv="letter", col=WHITE, side=STEEL, font="Arial Bold", eps=.012, track=0.0):
    """Raised letters centred on (uc, vc). Returns their width."""
    gl, (x0, y0, x1, y1) = outline(body, font, 4, track); k = height / (y1 - y0); r = REG[uv]; m = ((r[0] + r[2]) / 2, (r[1] + r[3]) / 2); r2 = REG["paint"]; m2 = ((r2[0] + r2[2]) / 2, (r2[1] + r2[3]) / 2)
    at = lambda q, dd: w.p(uc + (q[0] - (x0 + x1) / 2) * k, vc + (q[1] - (y0 + y1) / 2) * k, dd)
    for g in gl:
        C = [simplify(c, eps) for c in g]; outer = [c for c in C if area2(c) < 0]; holes = [c for c in C if area2(c) > 0]                       # TrueType: outlines run clockwise
        for o in outer:
            inside = [h for h in holes if raster_in(h[0], o)]; P = with_holes(o[::-1], [h[::-1] for h in inside])
            for t in earclip(P): face(mat, [at(P[i], d + depth) for i in t], [m] * 3, col)
        for c in C:
            for a, b in zip(c, np.roll(c, -1, 0)): face(A, [at(a, d + depth), at(b, d + depth), at(b, d), at(a, d)], [m2] * 4, side)
    return (x1 - x0) * k


def raster_in(p, ring):
    c = False
    for a, b in zip(ring, np.roll(ring, -1, 0)):
        if (a[1] > p[1]) != (b[1] > p[1]) and p[0] < (b[0] - a[0]) * (p[1] - a[1]) / (b[1] - a[1]) + a[0]: c = not c
    return c


# ------------------------------------------------------------------------------------------------ storefront kit
def bar(w, u0, u1, v0, v1, col, d=.035, uv="metal", ends=True):
    w.b(A, u0, u1, v0, v1, -d, d, col, uv, ends=ends)


def pane(w, u0, u1, v0, v1, d=0.0):
    w.q(GLASS, u0, u1, v0, v1, d)


def bulkhead(w, F, sill, kind, col=WHITE):
    lo = F - .45
    if kind in ("subway", "tile"):
        w.tiled(A, kind, 0, w.L, F - .05, sill, 0, 1.2, .6, col)
    elif kind in (BR, BP, PL):
        w.q(kind, 0, w.L, lo, sill, 0, col)
    else:
        w.q(A, 0, w.L, lo, sill, 0, col)
        n = max(1, round(w.L / 1.1))
        for i in range(n): w.b(A, w.L * i / n + .10, w.L * (i + 1) / n - .10, F + .10, sill - .10, 0, .02, mul(col, 1.25), top=True)
    quad(I, [w.p(w.L, lo, -.05), w.p(0, lo, -.05), w.p(0, sill, -.05), w.p(w.L, sill, -.05)], WHITE, "i_dark")


def glass_run(w, F, head, sill, panes, frame, bulk, bcol=WHITE, transom=None, t=.055):
    """Bulkhead, sill, mullions and glass on one straight run."""
    bulkhead(w, F, sill, bulk, bcol); w.b(A, 0, w.L, sill, sill + .05, -.05, .07, frame, "metal", ends=False, top=True)
    pane(w, 0, w.L, sill + .05, head - t)
    bar(w, 0, w.L, head - t, head, frame, ends=False)
    for i in range(panes + 1):
        u = w.L * i / panes; a = min(max(u - t / 2, 0), w.L - t); bar(w, a, a + t, sill + .05, head - t, frame)
    if transom: bar(w, t, w.L - t, transom - t / 2, transom + t / 2, frame, ends=False)


def door_run(w, F, head, leaves, frame, leaf=None, number=None, kick=.24, panel=0.0, transom=2.28, text=None):
    """Glazed doors with stiles, rails, pulls and a transom light. panel: height of a solid lower panel."""
    leaf = leaf or frame; t = .07; W = w.L; T = F + transom
    for a in (0, W - t): bar(w, a, a + t, F, head, frame, .05)
    bar(w, t, W - t, T, T + t, frame, .05, ends=False); bar(w, t, W - t, head - t, head, frame, .05, ends=False); pane(w, t, W - t, T + t, head - t)
    lw = (W - 2 * t) / leaves
    for i in range(leaves):
        a, b = t + lw * i + .008, t + lw * (i + 1) - .008; s = .095; lo = F + max(kick, panel)
        for u in (a, b - s): bar(w, u, u + s, F + .012, T - .01, leaf, .025)
        bar(w, a + s, b - s, F + .012, lo, leaf, .025, ends=False); bar(w, a + s, b - s, T - .12, T - .01, leaf, .025, ends=False); pane(w, a + s, b - s, lo, T - .12)
        if panel: w.b(A, a + s + .07, b - s - .07, F + .12, lo - .09, .025, .04, mul(leaf, 1.3), top=True)
        h = b - s / 2 if (i == 0 and leaves == 2) or leaves == 1 else a + s / 2
        w.b(A, h - .016, h + .016, F + .86, F + 1.26, .055, .085, ALU, "metal", top=True, bottom=True)
        for v in (F + .90, F + 1.20): w.b(A, h - .012, h + .012, v, v + .025, .025, .057, ALU, "metal", ends=False, top=True)
    if number: w.q(DEC, W / 2 - .20, W / 2 + .20, T + t + .04, T + t + .215, .02, WHITE, number)
    if text: x0, y0, x1, y1 = PX[text]; h = .39 * (y1 - y0) / (x1 - x0); w.q(DEC, W / 2 - .39, W / 2 + .39, F + 1.52 - h, F + 1.52 + h, .012, WHITE, text)


def storefront(w, F, head, pts, runs, mat, col, floor="terracotta", soffit=OFFWHITE):
    """Storefront in plan. pts [(u, d)] left to right, runs[i] draws the run from pts[i] to pts[i + 1] on its own wall."""
    u0, u1, d0, d1 = pts[0][0], pts[-1][0], pts[0][1], pts[-1][1]; lo = F - .45
    quad(mat, [w.p(u0, lo, 0), w.p(u0, lo, d0), w.p(u0, head, d0), w.p(u0, head, 0)], mul(col, .92))      # jambs
    quad(mat, [w.p(u1, lo, d1), w.p(u1, lo, 0), w.p(u1, head, 0), w.p(u1, head, d1)], mul(col, .92))
    ring = [w.xz(*p) for p in pts] + [w.xz(u1, 0), w.xz(u0, 0)]; ring = [p for i, p in enumerate(ring) if math.dist(p, ring[i - 1]) > 1e-6]
    flat(PL, ring, head, mul(soffit, .9), down=True); tiled_floor(A, ring, F, floor, 1.8)
    for a, b, f in zip(pts, pts[1:], runs): f(Wall(w.xz(*a), w.xz(*b)))


def awning(w, u0, u1, v_hi, v_lo, out, col, val=.22, stripes=None, sag=.0, ribs=1.3):
    """Sloped fabric awning: cloth, lining, cheeks, valance, front bar. stripes: [(width, colour)] repeated."""
    if stripes:
        edges, k, u = [], 0, u0
        while u < u1 - 1e-3: s, c = stripes[k % len(stripes)]; e = min(u1, u + s); edges.append((u, e, c)); u = e; k += 1
    else:
        n = max(1, round((u1 - u0) / ribs)); edges = [(u0 + (u1 - u0) * i / n, u0 + (u1 - u0) * (i + 1) / n, mul(col, (.94, 1.0, .97)[i % 3])) for i in range(n)]
    for a, b, c in edges:
        quad(PL, [w.p(a, v_lo, out), w.p(b, v_lo, out), w.p(b, v_hi, .02), w.p(a, v_hi, .02)], [c, c, mul(c, .90), mul(c, .90)]); w.q(PL, a, b, v_lo - val, v_lo, out, mul(c, .93))
    k = mul(col, .55)
    quad(PL, [w.p(u0, v_hi, .01), w.p(u1, v_hi, .01), w.p(u1, v_lo, out - .01), w.p(u0, v_lo, out - .01)], k); quad(PL, [w.p(u1, v_lo - val, out - .01), w.p(u0, v_lo - val, out - .01), w.p(u0, v_lo, out - .01), w.p(u1, v_lo, out - .01)], k)
    s = 1 / TILE_M[PL]
    for u, rev in ((u0, False), (u1, True)):          # cheeks, seen from both sides
        T = [w.p(u, v_lo, .02), w.p(u, v_lo, out), w.p(u, v_hi, .02)]
        for q in (T, T[::-1]): face(PL, q, [(float(x @ w.n) * s, x[1] * s) for x in q], mul(col, .82))
    for v, d in ((v_lo - .01, out - .05), ((v_lo + v_hi) / 2 - .05, out / 2)): w.b(A, u0, u1, v - .03, v, d - .03, d, GALV, "metal", ends=False, bottom=True)
    for u in (u0 + .04, u1 - .07):
        quad(A, [w.p(u, v_lo - .03, .02), w.p(u + .03, v_lo - .03, .02), w.p(u + .03, v_lo - .03, out), w.p(u, v_lo - .03, out)], GALV, "metal")


def room(w, u0, u1, F, head, depth, wall="i_cream", floor="planks", back=None, da=-.40, db=-.40):
    """Self-lit shell behind the glass: back wall, side walls, ceiling, boards. da, db: where the west and east walls start."""
    a, b, D = u0, u1, -depth; P = w.p; y, c = F - .012, head + .012; d0 = -.40
    w.q(I, a, b, y, c, D, WHITE, back or wall)
    quad(I, [P(a, y, da), P(a, y, D), P(a, c, D), P(a, c, da)], WHITE, wall); quad(I, [P(b, y, D), P(b, y, db), P(b, c, db), P(b, c, D)], WHITE, wall)
    quad(I, [P(a, c, D), P(b, c, D), P(b, c, d0), P(a, c, d0)], WHITE, "i_ceil")
    if floor == "planks":
        r = REG["planks"]; u = a
        while u < b - 1e-3:
            e, d = min(b, u + 2.4), d0
            while d > D + 1e-3: f = max(D, d - 1.2); quad(I, [P(u, y, d), P(e, y, d), P(e, y, f), P(u, y, f)], WHITE, sub(r, 0, 0, (e - u) / 2.4, (d - f) / 1.2)); d = f
            u = e
    else:
        quad(I, [P(a, y, d0), P(b, y, d0), P(b, y, D), P(a, y, D)], WHITE, floor)


def pendant(p, top, r=.15):
    """Glass globe on a cord."""
    cyl(A, (p[0], p[1] + r * .8, p[2]), (p[0], top, p[2]), .012, .012, 3, BLACK, "paint", cap=False); sphere(E, p, r, 7, 4)


def bookcase(w, u0, u1, F, n, rows=7, depth=.32, h=None, crown=True):
    """Run of wooden cases on a frame that faces the shopper, every shelf packed with spines."""
    r = REG["books"]; W = (u1 - u0) / n; rh = .325; base = F + .10; top = base + rows * rh
    w.b(I, u0, u1, F, base, 0, depth - .03, WHITE, "iwood", ends=False)
    for i in range(n + 1): u = min(max(u0 + W * i - .02, u0), u1 - .04); w.b(I, u, u + .04, base, top + .04, 0, depth, WHITE, "iwood")
    for j in range(rows + 1): v = base + rh * j; w.b(I, u0, u1, v - .012, v + .018, 0, depth - .004, WHITE, "iwood", ends=False, top=True)
    for i in range(n):
        for j in range(rows):
            a, b, v = u0 + W * i + .022, u0 + W * (i + 1) - .022, base + rh * j + .018; k = (b - a) * 233 / 1280; o = RNG.random() * (1 - k); q = RNG.randrange(8)
            w.q(I, a, b, v, v + .275, depth - .07, WHITE, sub(r, o, q / 8 + .002, o + k, (q + 1) / 8 - .002))
        for _ in range(2):                            # volumes pulled out a little, real boxes
            j = RNG.randrange(rows); u = RNG.uniform(u0 + W * i + .05, u0 + W * (i + 1) - .10); v = base + rh * j + .018; q = RNG.randrange(16); w.b(I, u, u + .035, v, v + RNG.uniform(.20, .26), depth - .07, depth - .025, WHITE, sub(cover(q), .02, .05, .2, .2))
    if crown: w.b(I, u0 - .02, u1 + .02, top + .04, top + .13, 0, depth + .03, WHITE, "iwood", bottom=True, top=True)


def cover(i):
    return sub(REG["covers"], (i % 8) / 8 + .004, 1 - (i // 8 + 1) / 2 + .01, (i % 8 + 1) / 8 - .004, 1 - (i // 8) / 2 - .01)


def face_out(p, R, i, s=1.0):
    """A book standing face-out on a stand, leaning back."""
    Q = R @ rot_x(-.20); box(I, V(*p) + Q @ V(0, .135 * s, 0), (.19 * s, .27 * s, .03), WHITE, Q, "b", sub(REG["books"], .30, .51, .31, .53), cover(i))


def stack(p, R, n):
    y = 0.0
    for _ in range(n): h = RNG.uniform(.025, .05); box(I, V(*p) + V(0, y + h / 2, 0), (.24, h, .17), WHITE, R @ rot_y(RNG.uniform(-.2, .2)), "b", cover(RNG.randrange(16))); y += h


def table(w, u, d, F, W=1.5, D=.8, h=.76):
    box(I, w.p(u, F + h, d), (W, .05, D), WHITE, w.R(), "", "iwood")
    for a in (-1, 1):
        for b in (-1, 1): box(I, w.p(u + a * (W / 2 - .07), F + h / 2 - .01, d + b * (D / 2 - .07)), (.06, h - .03, .06), WHITE, w.R(), "bt", "iwood")
    box(I, w.p(u, F + .22, d), (W - .12, .03, D - .12), WHITE, w.R(), "b", "iwood")


def platform(w, u0, u1, F, sill, d0=-.42, d1=-1.15, uv="iwood"):
    """Display ledge behind the glass."""
    w.b(I, u0, u1, F, sill, d0, d1, WHITE, uv, ends=False); P = w.p
    quad(I, [P(u0, sill, d0), P(u1, sill, d0), P(u1, sill, d1), P(u0, sill, d1)], WHITE, uv); quad(I, [P(u1, F, d1), P(u0, F, d1), P(u0, sill, d1), P(u1, sill, d1)], WHITE, uv)


def mannequin(p, yaw, top="i_denim", legs="i_black", dress=None):
    """Shop-window figure: base, legs, hips, torso, arms, head."""
    R = rot_y(yaw); q = lambda *a: V(*p) + R @ V(*a); cyl(A, q(0, 0, 0), q(0, .02, 0), .17, .17, 8, ALU)
    if dress:
        cyl(I, q(0, .02, 0), q(0, .55, 0), .018, .018, 4, WHITE, "iwood", cap=False); lathe(I, p, [(.40, .62), (.33, .80), (.13, 1.06), (.17, 1.30), (.12, 1.44), (.045, 1.50), (.04, 1.56), (0.0, 1.58)], 10, WHITE, dress, 1, .8, yaw); return
    for s in (-1, 1):
        cyl(I, q(s * .085, .03, 0), q(s * .08, .86, 0), .055, .085, 6, WHITE, legs, cap=False); cyl(I, q(s * .21, 1.38, 0), q(s * .27, .88, .06), .052, .036, 5, WHITE, top)
    lathe(I, p, [(.165, .80), (.17, .92), (.145, 1.08), (.185, 1.32), (.14, 1.44), (.05, 1.47)], 9, WHITE, top, 1, .68, yaw); lathe(I, p, [(.045, 1.46), (.045, 1.53), (.085, 1.60), (.09, 1.68), (.06, 1.76), (0.0, 1.78)], 8, WHITE, "i_mann", 1, 1.1, yaw)


def clothes_rail(w, u0, u1, d, F, o=0.0):
    """Rail with garments, seen from the front and the back."""
    for u in (u0, u1): cyl(A, w.p(u, F, d), w.p(u, F + 1.55, d), .018, .018, 5, ALU, cap=False)
    cyl(A, w.p(u0, F + 1.53, d), w.p(u1, F + 1.53, d), .016, .016, 5, ALU, cap=False); k = min(1 - o, (u1 - u0) / 3.2); r = sub(REG["garments"], o, .02, o + k, .99)
    w.b(I, u0 + .05, u1 - .05, F + .22, F + 1.52, d - .22, d + .22, WHITE, r, ends=True)


def sash_window(w, u0, u1, v0, v1, i, brick=CREAM_BRICK, frame=SASH):
    """Double-hung sash set 0.22 m into the brick, with a rowlock sill."""
    D = -.22; P = w.p; c = mul(brick, .84)
    quad(BP, [P(u0, v0, 0), P(u0, v0, D), P(u0, v1, D), P(u0, v1, 0)], c); quad(BP, [P(u1, v0, D), P(u1, v0, 0), P(u1, v1, 0), P(u1, v1, D)], c); quad(BP, [P(u0, v1, D), P(u1, v1, D), P(u1, v1, 0), P(u0, v1, 0)], mul(c, .7)); quad(BP, [P(u0, v0, 0), P(u1, v0, 0), P(u1, v0, D), P(u0, v0, D)], c)
    t, m = .085, (v0 + v1) / 2; r = REG[f"win{i % 4}"]
    w.q(A, u0 + t, u1 - t, m, v1 - t, D + .03, WHITE, sub(r, .02, .5, .98, .99)); w.q(A, u0 + t, u1 - t, v0 + t, m, D + .005, WHITE, sub(r, .02, .01, .98, .5))
    for a in (u0, u1 - t): w.b(A, a, a + t, v0, v1, D, D + .09, frame)
    for v, d in ((v0, .09), (v1 - t, .09)): w.b(A, u0 + t, u1 - t, v, v + t, D, D + d, frame, ends=False, top=v == v0, bottom=v != v0)
    w.b(A, u0 + t, u1 - t, m - .03, m + .03, D, D + .06, mul(BLACK, 1.6), ends=False, bottom=True); w.b(BP, u0 - .08, u1 + .08, v0 - .12, v0, 0, .075, mul(brick, .93), "turn", top=True, bottom=True)


def gooseneck(w, u, v):
    """Gooseneck sign lamp."""
    cyl(A, w.p(u, v, 0), w.p(u, v + .18, .30), .014, .014, 4, BLACK, cap=False); cyl(A, w.p(u, v + .18, .30), w.p(u, v + .08, .52), .014, .014, 4, BLACK, cap=False); cyl(A, w.p(u, v - .03, .56), w.p(u, v + .09, .52), .10, .03, 8, BLACK); q = [w.p(u + .07 * math.cos(a), v - .028, .56 + .07 * math.sin(a)) for a in np.arange(4) * math.pi / 2]; quad(E, q, WHITE, "warm")


# ------------------------------------------------------------------------------------------------ markers
MARK = []


def mark(name, c, size, yaw=0.0, R=None):
    MARK.append((name, tuple(map(float, c)), rot_y(yaw) if R is None else np.array(R, float), tuple(map(float, size))))


def solid(x0, x1, y0, y1, z0, z1, kind="BOX"):
    if x1 - x0 > .02 and y1 - y0 > .02 and z1 - z0 > .02: mark(f"{kind}_{len(MARK):03d}", ((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2), (x1 - x0, y1 - y0, z1 - z0))


def shell_colliders(key, head, plan, rects, depth=1.6, side=None):
    """Solid building with its real entry recesses. plan: [(u0, u1, setback)] along the front; rects: footprint [(x0, x1, z0, z1)].
    side: (z0, z1, x_door, v_top) leaves a west-side door reveal open in the first rect."""
    b = BLD[key]; (xw, zw), (xe, ze) = b["poly"][:2]; zf = min(zw, ze); lo, F = b["F"] - 1.2, b["F"]
    for i, (x0, x1, z0, z1) in enumerate(rects):
        z1 = zf - depth if i == 0 else z1
        if i == 0 and side:
            s0, s1, xd, vt = side; solid(x0, xd, lo, b["deck"], z0, s0); solid(x0, xd, lo, b["deck"], s1, z1); solid(x0, xd, vt, b["deck"], s0, s1); x0 = xd
        solid(x0, x1, lo, b["deck"], z0, z1)
    for u0, u1, s in plan: solid(xw + u0, xw + u1, lo, head, zf - depth, zf - s)
    solid(xw, xe, head, b["deck"], zf - depth, zf)
    x0, x1, z0 = min(r[0] for r in rects), max(r[1] for r in rects), min(r[2] for r in rects); t = .25
    for a in ((x0, x1, zf - t, zf), (x0, x1, z0, z0 + t), (x0, x0 + t, z0, zf), (x1 - t, x1, z0, zf)): solid(a[0], a[1], b["deck"], b["top"], a[2], a[3])


# ------------------------------------------------------------------------------------------------ 3709-3715: two storeys, 1911
def build_3709():
    global OBJ
    OBJ = "PB_3709"; b = BLD["3709"]; p, F, top = b["poly"], b["F"], b["top"]; w = Wall(p[0], p[1]); side = Wall(p[3], p[0]); L, S = w.L, side.L; H = F + 3.20; C = CREAM_BRICK; lo = F - .6
    bays = [(.75, 6.20), (7.05, 12.35), (13.25, 15.50), (16.75, 22.15), (23.15, 27.15)]
    v0, v1 = F + 4.72, F + 6.58; nw, ns = 13, 11; us = [L * (i + .5) / nw for i in range(nw)]; ss = [S * (i + .5) / ns for i in range(ns)]; hw = .69
    punched(w, BP, 0, L, lo, top, [(a, c, lo, H) for a, c in bays] + [(u - hw, u + hw, v0, v1) for u in us], 0, C)
    sb = [(S - 5.3, S - .75, lo, H)]; hi = [(u - .55, u + .55, F + 2.15, F + 2.95) for u in (4.2, 8.4, 12.6)]; dr = (1.0, 2.1, lo, F + 2.5)
    punched(side, BP, 0, S, lo, top, sb + hi + [dr] + [(u - hw, u + hw, v0, v1) for u in ss], 0, mul(C, .97))
    for i, u in enumerate(us): sash_window(w, u - hw, u + hw, v0, v1, RNG.randrange(4)); w.q(BR, u - hw - .12, u + hw + .12, v1, v1 + .22, .012, WHITE, "turn")
    for i, u in enumerate(ss): sash_window(side, u - hw, u + hw, v0, v1, RNG.randrange(4)); side.q(BR, u - hw - .12, u + hw + .12, v1, v1 + .22, .012, WHITE, "turn")
    # belt course, brick frieze, dentils and corbelled cornice run round the corner
    for q, a0, a1 in ((w, -1, 0), (side, 0, 1)):
        Lq = q.L
        for v, h, d in ((F + 3.84, .10, .04), (F + 3.94, .16, .09), (F + 4.10, .14, .15)): q.b(BP, a0 * d, Lq + a1 * d, v, v + h, 0, d, mul(C, .86), ends=True, top=d > .1, bottom=True)
        q.b(BR, a0 * .02, Lq + a1 * .02, F + 7.12, F + 7.42, 0, .02, WHITE, ends=False, top=True)
        for v, h, d in ((top - .62, .12, .05), (top - .34, .16, .17), (top - .18, .18, .23)): q.b(BP, a0 * d, Lq + a1 * d, v, v + h, 0, d, mul(C, .95), ends=True, top=True, bottom=True)
        n = int(Lq / .62)
        for i in range(n): u = Lq * (i + .5) / n; q.b(BP, u - .11, u + .11, top - .50, top - .34, 0, .13, C, ends=True, bottom=True)
        q.b(A, a0 * .26, Lq + a1 * .26, top, top + .05, -.28, .26, mul(SASH, .8), "metal", ends=True, top=True, bottom=True)
    # --- ground floor, west to east
    dark = lambda n, tr=None: (lambda s: glass_run(s, F, H, F + .62, n, STEEL, "panel", BLACK, tr)); door = lambda num, **k: (lambda s: door_run(s, F, H, 1, BLACK, None, num, **k))
    a, c = bays[0]; storefront(w, F, H, [(a, -.35), (c, -.35)], [dark(4, F + 2.5)], BP, C)
    a, c = bays[1]; storefront(w, F, H, [(a, -.35), (a + 1.95, -.35), (a + 2.15, -1.2), (a + 3.15, -1.2), (a + 3.35, -.35), (c, -.35)], [dark(2, F + 2.5), dark(1), door(None), dark(1), dark(2, F + 2.5)], BP, C)
    a, c = bays[2]; storefront(w, F, H, [(a, -.45), (c, -.45)], [lambda s: door_run(s, F, H, 2, NAVY, NAVY, None, panel=.95)], BP, NAVY)
    a, c = bays[3]; storefront(w, F, H, [(a, -.35), (c - 1.55, -.35), (c - 1.45, -.75), (c - .30, -.75), (c, -.35)], [dark(3), lambda s: s.q(A, 0, s.L, F - .4, H, 0, BLACK), door("n3713", text="curios_sign"), lambda s: s.q(A, 0, s.L, F - .4, H, 0, BLACK)], BP, C)
    w.q(DEC, a + .25, c - 1.8, F + .70, F + .98, -.335, WHITE, "curios_line")
    a, c = bays[4]; storefront(w, F, H, [(a, -.35), (c - 1.5, -.35), (c - 1.42, -.60), (c - .30, -.60), (c, -.35)], [dark(2), lambda s: s.q(A, 0, s.L, F - .4, H, 0, BLACK), door("n3715"), lambda s: s.q(A, 0, s.L, F - .4, H, 0, BLACK)], BP, C)
    storefront(side, F, H, [(S - 5.3, -.35), (S - .75, -.35)], [dark(3, F + 2.5)], BP, C)
    for u in (4.2, 8.4, 12.6): side.q(A, u - .55, u + .55, F + 2.15, F + 2.95, -.12, WHITE, sub(REG["win3"], .02, .5, .98, .99)); side.b(BP, u - .63, u + .63, F + 2.05, F + 2.15, 0, .06, mul(C, .93), "turn", top=True, bottom=True); [side.b(A, x, x + .05, F + 2.15, F + 2.95, -.12, -.05, SASH) for x in (u - .55, u - .025, u + .50)]
    side.q(A, 1.0, 2.1, lo, F + 2.5, -.16, NAVY); [side.b(A, 1.18, 1.92, F + x, F + y, -.16, -.13, mul(NAVY, 1.4), top=True) for x, y in ((.2, 1.0), (1.15, 2.2))]
    for u0, u1, v in ((.60, 6.35, F + 3.62), (6.90, 12.5, F + 3.62)): awning(w, u0, u1, v, F + 2.72, 1.05, BLACK)
    awning(w, 13.12, 15.63, F + 3.62, F + 2.62, 1.05, NAVY, .30); w.q(DEC, 14.05, 14.70, F + 2.34, F + 2.61, 1.06, WHITE, "n3709")
    awning(w, 16.55, 22.3, F + 3.66, F + 2.66, 1.15, BLACK, .24); awning(w, 23.0, 27.3, F + 3.66, F + 2.66, 1.15, srgb(64, 62, 60), .26); awning(side, S - 5.45, S - .6, F + 3.62, F + 2.72, .95, BLACK)
    for u, r in ((15.78, "key"), (22.30, "floral"), (27.42, "floral")): w.b(A, u, u + .66, F + .55, F + 2.35, 0, .03, BLACK, top=True); w.q(DEC, u + .08, u + .58, F + .62, F + 2.28, .037, WHITE, r)
    # --- interiors
    OBJ = "PB_Interiors"
    room(w, .5, 12.5, F, H, 5.6, "i_cream"); cb = Wall(w.xz(.5, -5.6), w.xz(12.5, -5.6)); [cb.b(I, 1.0 + 2.3 * i, 2.95 + 2.3 * i, F + .5, F + 1.5, 0, .30, WHITE, "curios", top=True) for i in range(5)]
    platform(w, .76, 6.18, F, F + .55); platform(w, 7.06, 8.95, F, F + .55); platform(w, 10.45, 12.3, F, F + .55); table(w, 5.0, -2.5, F); table(w, 9.7, -3.0, F)
    for i in range(9): u = .98 + .62 * i if i < 8 else 7.6; stack(w.p(u, F + .55, -.72), w.R(), 2); face_out(w.p(u + .30, F + .55, -.80), w.R(), (i * 5 + 3) % 16, 1.2)
    for u in (2.6, 5.0, 8.0, 11.2): pendant(w.p(u, F + 2.55, -1.9), H)
    room(w, 13.2, 15.55, F, H, 2.2, "i_green", "i_dark"); pendant(w.p(14.4, F + 2.6, -1.4), H, .12)
    room(w, 16.5, 27.2, F, H, 3.8, "i_dark"); cb = Wall(w.xz(16.5, -3.8), w.xz(27.2, -3.8)); [cb.b(I, .4 + 2.5 * i, 2.4 + 2.5 * i, F + .4, F + 1.4, 0, .28, WHITE, "curios", top=True) for i in range(4)]; [cb.q(I, .4 + 2.5 * i, 2.4 + 2.5 * i, F + 1.55, F + 2.55, .10, WHITE, "curios") for i in range(4)]
    platform(w, 16.8, 20.55, F, F + .55); platform(w, 23.2, 25.6, F, F + .55); mannequin(w.p(24.3, F + .55, -.85), .1, dress="i_red"); cyl(I, w.p(25.1, F + .55, -.8), w.p(25.1, F + .90, -.8), .20, .20, 10, WHITE, "i_rust"); cyl(I, w.p(23.7, F + .55, -.7), w.p(23.7, F + .88, -.7), .07, .11, 8, WHITE, "i_green")
    for u in (17.3, 18.5, 19.8): cyl(I, w.p(u, F + .55, -.78), w.p(u, F + .95, -.78), .10, .05, 8, WHITE, ("i_rust", "i_green", "i_cream")[int(u) % 3]); stack(w.p(u + .5, F + .55, -.75), w.R(), 3)
    for u in (18.0, 20.0, 24.0, 26.0): pendant(w.p(u, F + 2.55, -1.8), H, .13)
    shell_colliders("3709", H, [(0, .75, 0), (.75, 9.0, .35), (10.2, 12.35, .35), (12.35, 13.25, 0), (13.25, 15.5, .45), (15.5, 16.75, 0), (16.75, 20.6, .35), (20.6, 22.15, .75), (22.15, 23.15, 0), (23.15, 25.65, .35), (25.65, 27.15, .60), (27.15, L, 0)], [(-270.30, -241.86, -193.05, -168.7)], side=(side.p(1.0, 0)[2], side.p(2.1, 0)[2], side.p(1.55, 0, -.16)[0], F + 2.5))


# ------------------------------------------------------------------------------------------------ 3723: Powell's Books on Hawthorne
def build_3723():
    global OBJ
    OBJ = "PB_3723_Powells"; b = BLD["3723"]; p, F, top = b["poly"], b["F"], b["top"]; w = Wall(p[0], p[1]); L = w.L; H = F + 3.35; lo = F - .6; R = POWELL_RED; m = L / 2; e0, e1 = .52, L - .52
    punched(w, BP, 0, L, lo, top - .12, [(e0, e1, lo, H)], 0, R)
    for u0, u1 in ((.0, e0 - .02), (e1 + .02, L)):    # pilasters with cream base, sunk panel and cap
        w.b(BP, u0, u1, F + .42, F + 3.86, 0, .09, R, top=True); w.b(PL, u0, u1, F - .5, F + .42, 0, .12, CREAM, top=True); w.b(PL, u0, u1, F + 3.86, F + 4.02, 0, .15, CREAM, top=True, bottom=True)
        for s in (0, 1): w.b(BP, u0 + .07 + s * (u1 - u0 - .18), u0 + .11 + s * (u1 - u0 - .18), F + .75, F + 3.5, .09, .115, mul(R, .78))
    g = lambda n, tr=F + 2.62: (lambda s: glass_run(s, F, H, F + .58, n, STEEL, "tile", srgb(150, 30, 30), tr, .05))
    pts = [(e0, -.35), (m - 1.62, -.35), (m - 1.30, -1.50), (m + 1.30, -1.50), (m + 1.62, -.35), (e1, -.35)]
    storefront(w, F, H, pts, [g(3), g(1), lambda s: door_run(s, F, H, 2, STEEL, srgb(132, 26, 28), None), g(1), g(3)], BP, R, soffit=CREAM)
    dw = Wall(w.xz(*pts[2]), w.xz(*pts[3])); dw.b(A, dw.L / 2 - .36, dw.L / 2 + .36, F + 2.50, F + 2.84, .03, .07, SIGN_RED, top=True, bottom=True); dw.q(DEC, dw.L / 2 - .31, dw.L / 2 + .31, F + 2.53, F + 2.81, .076, WHITE, "n3723")
    w.b(A, .09, .43, F + 2.02, F + 2.24, .115, .14, CREAM, top=True, bottom=True); w.q(DEC, .11, .41, F + 2.05, F + 2.21, .145, srgb(150, 24, 26), "n3723")
    awning(w, e0 - .10, e1 + .10, F + 3.84, F + 3.02, 1.05, CRIMSON, .24); w.q(DEC, m - 2.5, m + 2.5, F + 2.80, F + 3.00, 1.056, WHITE, "powells_line")
    # fascia: cream rails, red sign field, raised letters
    w.b(PL, e0, e1, F + 3.90, F + 4.02, 0, .12, CREAM, top=True, bottom=True, ends=False); w.b(A, e0, e1, F + 4.02, F + 4.80, 0, .08, SIGN_RED, ends=False); w.b(PL, e0, e1, F + 4.80, F + 4.90, 0, .14, CREAM, top=True, bottom=True, ends=False)
    for u in (e0, e1 - .08): w.b(PL, u, u + .08, F + 4.02, F + 4.80, 0, .12, CREAM)
    letters(w, "POWELL'S BOOKS", m - .25, F + 4.41, .54, .08, .09, side=srgb(120, 14, 20), track=.045)
    for u in (1.9, 4.2, 6.9, 9.2): gooseneck(w, u, F + 4.98)
    r = REG["shingle"]; u = e0                         # weathered shingle band under the parapet
    while u < e1 - .01: e = min(e1, u + 2.4); quad(A, [w.p(u, F + 4.90, .30), w.p(e, F + 4.90, .30), w.p(e, F + 5.30, .05), w.p(u, F + 5.30, .05)], WHITE, sub(r, 0, .25, (e - u) / 2.4, .62)); u = e
    quad(A, [w.p(e0, F + 4.90, 0), w.p(e1, F + 4.90, 0), w.p(e1, F + 4.90, .30), w.p(e0, F + 4.90, .30)], STEEL)
    for u, s in ((e0, 1), (e1, -1)): T = [w.p(u, F + 4.90, 0), w.p(u, F + 4.90, .30), w.p(u, F + 5.30, .05), w.p(u, F + 5.30, 0)]; face(A, T if s > 0 else T[::-1], [(REG["paint"][0] + .01, REG["paint"][1] + .01)] * 4, STEEL)
    for v, h, d in ((top - .36, .10, .07), (top - .26, .14, .13), (top - .12, .14, .19)): w.b(PL, 0, L, v, v + h, 0, d, CREAM, top=True, bottom=True)
    n = 19
    for i in range(n): u = L * (i + .5) / n; w.b(PL, u - .07, u + .07, top - .47, top - .36, 0, .09, CREAM, bottom=True)
    # blade sign on a scrolled bracket
    u = e1 - .18; c = lambda v, d: w.p(u, F + v, d); cyl(A, c(4.62, .08), c(4.62, 1.34), .022, .022, 6, BLACK, "paint"); cyl(A, c(4.86, .14), c(4.64, .95), .014, .014, 4, BLACK, "paint", cap=False); sphere(A, c(4.62, 1.36), .04, 6, 4, BLACK, "paint")
    bs = Wall(w.xz(u, .36), w.xz(u, 1.26)); q = lambda t, v, s: bs.p(t, F + v, s)
    for s in (1, -1): quad(E, [q(.02 if s > 0 else .88, 3.64, .045 * s), q(.88 if s > 0 else .02, 3.64, .045 * s), q(.88 if s > 0 else .02, 4.50, .045 * s), q(.02 if s > 0 else .88, 4.50, .045 * s)], WHITE, "blade")
    for a, c_, e, f in ((0, .02, 3.62, 4.52), (.88, .90, 3.62, 4.52)): box(A, bs.p((a + c_) / 2, F + (e + f) / 2, 0), (.03, f - e, .11), BLACK, bs.R(), "")
    for v in (3.625, 4.515): box(A, bs.p(.45, F + v, 0), (.90, .03, .11), BLACK, bs.R(), "")
    for t in (.12, .78): cyl(A, q(t, 4.52, 0), q(t, 4.62, 0), .01, .01, 4, ALU, cap=False)
    # --- the bookstore
    OBJ = "PB_Interiors_Powells"; D = 9.2; a0, a1 = .18, L - .18; room(w, a0, a1, F, H, D, "i_cream")
    back, west, east = Wall(w.xz(a0, -D), w.xz(a1, -D)), Wall(w.xz(a0, -1.5), w.xz(a0, -D + .35)), Wall(w.xz(a1, -D + .35), w.xz(a1, -1.5))
    bookcase(back, .02, back.L - .02, F, 10, 8); bookcase(west, 0, west.L, F, 7, 8); bookcase(east, 0, east.L, F, 7, 8)
    for u, n in ((3.1, 3), (L - 3.1, 3)):             # free-standing aisles, spines both ways
        for d, k in ((-4.6, 1), (-6.7, 1)): s = Wall(w.xz(u - 1.45, d), w.xz(u + 1.45, d)); bookcase(s, 0, 2.9, F, n, 4, .30, crown=False); s = Wall(w.xz(u + 1.45, d), w.xz(u - 1.45, d)); s.q(I, 0, 2.9, F, F + 1.44, .0, WHITE, "iwood"); [face_out(w.p(u - 1.15 + .46 * i, F + 1.45, d + .15), w.R(), RNG.randrange(16), 1.05) for i in range(6)]
    w_ = w.R()
    for u, d in ((2.6, -2.75), (L - 2.6, -2.75), (m, -3.5)):
        table(w, u, d, F, 1.7, .9)
        for i in range(5): stack(w.p(u - .66 + .33 * i, F + .785, d + .22), w_, 1 + (i * 2 + int(u)) % 4)
        for i in range(4): face_out(w.p(u - .55 + .37 * i, F + .785, d - .16), w_, RNG.randrange(16), 1.1)
    for u0, u1 in ((e0 + .02, m - 1.68), (m + 1.68, e1 - .02)):
        platform(w, u0, u1, F, F + .55); W = u1 - u0; w.b(I, u0 + .15, u1 - .15, F + .55, F + .80, -1.12, -.82, WHITE, "iwood", top=True)
        for i in range(7): face_out(w.p(u0 + .32 + (W - .64) * i / 6, F + .80, -.97), w_, RNG.randrange(16), 1.25)
        for i in range(5): u = u0 + .40 + (W - .80) * i / 4; (stack if i % 2 else lambda q, r, n: face_out(q, r, RNG.randrange(16), 1.1))(w.p(u, F + .55, -.60), w_, 3)
        for t in (.30, .72): u = u0 + W * t; cyl(I, w.p(u, F + .55, -.52), w.p(u, F + .86, -.54), .010, .010, 4, WHITE, "i_black", cap=False); Q = w_ @ rot_x(-.12); box(I, w.p(u, F + .97, -.53), (.24, .24, .012), WHITE, Q, "b", "i_white", "card")
    for u in (1.9, m, L - 1.9):
        for d in (-2.1, -4.2, -6.3): pendant(w.p(u, F + 2.66, d), H, .17)
    shell_colliders("3723", H, [(0, e0, 0), (e0, m - 1.46, .35), (m + 1.46, e1, .35), (e1, L, 0)], [(-241.84, -230.0, -193.08, -168.7), (-241.17, -229.86, -209.80, -193.08)])


# ------------------------------------------------------------------------------------------------ 3729-3731: coffee and The Meadow, 1948
def build_3729():
    global OBJ
    OBJ = "PB_3729_Meadow"; b = BLD["3729"]; p, F, top = b["poly"], b["F"], b["top"]; w = Wall(p[0], p[1]); L = w.L; H = F + 3.05; lo = F - .6; m = 5.45; a, c = .30, L - .30
    punched(w, BR, 0, L, lo, top - .30, [(a, c, lo, H)], 0); w.b(BR, 0, L, top - .30, top - .06, 0, .03, WHITE, "turn", bottom=True, top=True); w.b(A, -.02, L + .02, top - .06, top + .04, -.30, .09, mul(SASH, .55), "metal", top=True, bottom=True)
    w.b(A, m - .33, m + .33, F + 4.62, F + 4.90, 0, .035, WHITE, "stone", top=True, bottom=True)
    red = lambda n: (lambda s: glass_run(s, F, H, F + .60, n, COFFEE_RED, "subway", WHITE, None, .07)); wht = lambda n: (lambda s: glass_run(s, F, H, F + .60, n, OFFWHITE, "subway", WHITE, None, .06))
    tile = lambda s: (s.tiled(A, "subway", 0, s.L, F - .05, H, .0, 1.2, .6), None)
    pts = [(a, -.35), (3.55, -.35), (3.85, -1.15), (4.95, -1.15), (4.97, -.70), (5.63, -.70), (5.65, -1.15), (6.70, -1.15), (7.50, -.35), (c, -.35)]
    storefront(w, F, H, pts, [red(2), red(1), lambda s: door_run(s, F, H, 1, COFFEE_RED, ALU, "n3729"), tile, tile, tile, lambda s: door_run(s, F, H, 1, OFFWHITE, OFFWHITE, "n3731", .42), wht(1), wht(3)], BR, WHITE)
    w.b(A, a, m, H, F + 3.42, 0, .04, COFFEE_RED, bottom=True, top=True); w.b(A, m, c, H, F + 3.55, 0, .04, SHOP_YELLOW, bottom=True, top=True)
    for u0, u1 in ((m + .55, m + 2.9), (m + 3.05, c - .25)):           # louvred vents over the Meadow window
        for i in range(5): w.b(A, u0, u1, H + .09 + .07 * i, H + .13 + .07 * i, .04, .065, CHARCOAL, ends=False, top=True)
    gr, rd, tn = srgb(104, 124, 96), srgb(160, 56, 56), srgb(206, 176, 128)
    awning(w, .08, m - .22, F + 4.22, F + 3.16, 1.20, gr, .24, [(.26, gr), (.05, tn), (.05, rd), (.05, tn), (.26, rd), (.05, tn), (.05, gr), (.05, tn)]); awning(w, m + .10, L - .05, F + 4.22, F + 3.22, 1.25, srgb(246, 244, 238), .24)
    for s in range(2): w.b(A, (.06, m + .08)[s], (m - .20, L - .03)[s], F + 4.20, F + 4.29, 0, .12, BLACK, top=True)          # roller boxes
    n = 13                                            # string lights along the parapet
    for i in range(n): u = L * (i + .5) / n; cyl(A, w.p(u, F + 4.98, .02), w.p(u, F + 4.94, .10), .018, .018, 4, BLACK, "paint", cap=False); sphere(E, w.p(u, F + 4.88, .11), .045, 5, 4)
    for i in range(n - 1): u0, u1 = L * (i + .5) / n, L * (i + 1.5) / n; [w.q(A, x, y, F + 4.95 - k, F + 4.962 - k, .10, BLACK) for x, y, k in ((u0, (u0 + u1) / 2, .02), ((u0 + u1) / 2, u1, .02))]
    w.q(DEC, .55, 1.95, F + 2.28, F + 2.63, -.335, WHITE, "coffee"); w.q(DEC, .85, 1.60, F + 1.88, F + 2.25, -.335, WHITE, "open")
    w.q(DEC, 7.85, 10.05, F + 2.28, F + 2.83, -.335, WHITE, "meadow"); w.q(DEC, 7.62, 8.12, F + 1.15, F + 1.78, -.335, WHITE, "meadow_list"); s = Wall(w.xz(6.70, -1.15), w.xz(7.50, -.35)); s.q(DEC, .10, 1.03, F + 1.85, F + 2.78, .012, WHITE, "sun")
    # --- interiors
    OBJ = "PB_Interiors"; D = 5.4; mid = m - .15
    room(w, .15, mid, F, H, D, "i_green", db=-.75); cb = Wall(w.xz(.15, -D), w.xz(mid, -D)); cb.q(I, .5, 2.7, F + 1.85, F + 2.95, .03, WHITE, "menu"); cb.q(I, 2.9, 4.9, F + 1.5, F + 2.5, .03, WHITE, "curios")
    w.b(I, .7, 4.4, F, F + 1.05, -4.5, -3.9, WHITE, "iwood"); box(I, w.p(2.55, F + 1.08, -4.2), (3.9, .06, .75), WHITE, w.R(), "b", "i_dark"); box(A, w.p(1.6, F + 1.33, -4.2), (.85, .44, .5), ALU, w.R(), "b", "metal"); [cyl(A, w.p(1.35 + .25 * i, F + 1.12, -3.95), w.p(1.35 + .25 * i, F + 1.20, -3.95), .05, .05, 6, STEEL) for i in range(3)]; box(I, w.p(3.5, F + 1.27, -4.15), (.9, .34, .45), WHITE, w.R(), "b", "jars")
    for u, d in ((1.15, -1.25), (2.75, -1.35), (1.95, -2.75)):
        cyl(I, w.p(u, F + .70, d), w.p(u, F + .74, d), .34, .34, 12, WHITE, "i_white"); cyl(A, w.p(u, F, d), w.p(u, F + .70, d), .03, .03, 6, STEEL, cap=False); cyl(A, w.p(u, F, d), w.p(u, F + .03, d), .22, .20, 8, STEEL); cyl(I, w.p(u + .1, F + .74, d + .1), w.p(u + .1, F + .83, d + .1), .03, .042, 6, WHITE, "i_cream")
        for s in (-1, 1): chair(w.p(u + s * .58, F, d), math.pi / 2 * -s, I, "iwood")
    for u, d in ((1.1, -1.4), (2.8, -1.4), (1.5, -3.5), (3.4, -3.5)): pendant(w.p(u, F + 2.35, d), H, .14)
    room(w, mid + .1, L - .15, F, H, D, "i_cream", da=-.75); cb = Wall(w.xz(mid + .1, -D), w.xz(L - .15, -D)); [cb.b(I, .2 + 1.9 * i, 2.0 + 1.9 * i, F + .35 + 1.05 * j, F + 1.3 + 1.05 * j, 0, .25, WHITE, "jars", top=True) for i in range(3) for j in range(2)]
    platform(w, 7.55, c - .02, F, F + .55, uv="i_rust"); cw = Wall(w.xz(7.5, -1.3), w.xz(c, -1.3)); n = 18
    for i in range(n): u0, u1 = cw.L * i / n, cw.L * (i + 1) / n; k = .06 * (i % 2); (quad(I, [cw.p(u0, F + .55, k), cw.p(u1, F + .55, .06 - k), cw.p(u1, F + 2.9, .06 - k), cw.p(u0, F + 2.9, k)], WHITE, "i_curtain") if not 7 <= i <= 10 else None)
    for i in range(13): u = 7.75 + .235 * i; cyl(I, w.p(u, F + .55, -.55), w.p(u, F + .55 + .09 + .03 * (i % 3), -.55), .035, .035, 6, WHITE, ("i_white", "i_rust", "i_cream", "i_dark")[i % 4])
    box(I, w.p(10.0, F + .72, -.85), (.62, .34, .2), WHITE, w.R(), "b", "jars")
    for u in (8.55, 9.15, 10.75): cyl(I, w.p(u, F + .55, -.85), w.p(u, F + .85, -.85), .06, .05, 8, WHITE, "i_green"); w.q(DEC, u - .31, u + .31, F + .78, F + 1.65, -.84, WHITE, "sunflowers")
    for u in (7.2, 9.3): pendant(w.p(u, F + 2.55, -2.2), H, .15)
    shell_colliders("3729", H, [(0, .3, 0), (.3, 3.7, .35), (4.97, 5.63, .70), (7.1, c, .35), (c, L, 0)], [(-230.0, -218.72, -209.72, -168.6)])


def chair(p, yaw, mat=I, uv="iwood", col=WHITE, h=.45):
    """Cafe chair facing +z before yaw."""
    R = rot_y(yaw); q = lambda *a: V(*p) + R @ V(*a); box(mat, q(0, h, 0), (.40, .035, .40), col, R, "", uv); box(mat, q(0, h + .32, -.20), (.38, .30, .03), col, R @ rot_x(-.12), "", uv)
    for s in (-1, 1): cyl(A, q(s * .20, 0, .19), q(s * .17, h, .15), .013, .013, 4, STEEL, cap=False); cyl(A, q(s * .20, 0, -.23), q(s * .17, h + .30, -.19), .013, .013, 4, STEEL, cap=False)


# ------------------------------------------------------------------------------------------------ 3739: 2nd STREET
def build_3739():
    global OBJ
    OBJ = "PB_3739_2ndStreet"; b = BLD["3739"]; p, F, top = b["poly"], b["F"], b["top"]; w = Wall(p[0], p[1]); L = w.L; H = F + 2.95; lo = F - .6; m = L / 2; a, c = .35, L - .35; W = SECOND_ST_WALL; RED = SIGN_RED
    punched(w, PL, 0, L, lo, top, [(a, c, lo, H)], 0, W)
    w.b(A, 0, L, H, H + .30, 0, .06, CHARCOAL, "metal", top=True, bottom=True); w.b(A, -.02, L + .02, top - .16, top + .05, -.30, .07, CHARCOAL, "metal", top=True, bottom=True)
    for v in (F + 3.62, F + 4.78): w.b(PL, .3, L - .3, v, v + .05, 0, .03, mul(W, .92), top=True, bottom=True)             # raised frame round the sign
    g = lambda n: (lambda s: glass_run(s, F, H, F + .58, n, OFFWHITE, "subway", WHITE, None, .06)); dr = lambda s: door_run(s, F, H, 1, RED, RED, None, .24, transom=2.30, text="street_white")
    pts = [(a, -.35), (m - 1.75, -.35), (m - 1.55, -1.25), (m - .42, -1.25), (m + .42, -1.25), (m + 1.55, -1.25), (m + 1.75, -.35), (c, -.35)]
    storefront(w, F, H, pts, [g(3), g(1), dr, lambda s: (s.tiled(A, "subway", 0, s.L, F - .05, F + .58, .02, 1.2, .6), s.q(PL, 0, s.L, F + .58, H, 0, OFFWHITE), s.q(DEC, .17, .67, F + 1.6, F + 1.82, .02, srgb(60, 60, 64), "n3739")), dr, g(1), g(3)], PL, W)
    wd = letters(w, "2nd STREET", m, F + 4.22, .66, .0, .10, uv="redglow", side=srgb(140, 14, 26)); k = m - wd / 2 - .62       # shield beside the name
    for s, q, mat, uv in ((.42, .08, E, "redglow"), (.28, .10, E, "letter")): T = [w.p(k - s, F + 4.22 + s * .72, q), w.p(k, F + 4.22 - s, q), w.p(k + s, F + 4.22 + s * .72, q)]; u = ((REG[uv][0] + REG[uv][2]) / 2, (REG[uv][1] + REG[uv][3]) / 2); face(mat, T, [u] * 3, WHITE)
    w.q(DEC, a + .25, a + 1.75, F + 2.38, F + 2.69, -.335, WHITE, "street_red"); w.q(DEC, m - 3.35, m - 1.95, F + 1.05, F + 2.45, -.335, WHITE, "buysell"); w.q(DEC, m + 2.1, m + 3.6, F + 2.38, F + 2.69, -.335, WHITE, "street_red")
    for u in (2.2, L - 2.2): gooseneck(w, u, F + 4.90)
    OBJ = "PB_Interiors"; D = 6.0; room(w, .2, L - .2, F, H, D, "i_grey", "i_grey"); cb = Wall(w.xz(.2, -D), w.xz(L - .2, -D))
    for i in range(4): cb.q(I, .15 + 3.15 * i, 3.1 + 3.15 * i, F + .35, F + 1.60, .30, WHITE, "garments"); cb.q(I, .15 + 3.15 * i, 3.1 + 3.15 * i, F + 1.68, F + 2.85, .10, WHITE, "garments" if i % 2 else "shoes")
    for u0, u1, d, o in ((.9, 3.6, -2.7, .1), (8.9, 11.9, -2.7, .0), (1.3, 4.4, -4.1, .0), (5.1, 7.9, -4.3, .1), (8.7, 11.6, -4.1, .05)): clothes_rail(w, u0, u1, d, F, o)
    platform(w, a + .02, m - 1.80, F, F + .52, d1=-1.35, uv="i_white"); platform(w, m + 1.80, c - .02, F, F + .52, d1=-1.35, uv="i_white")
    for u, y, t, l in ((1.15, .1, "i_olive", "i_denim"), (2.15, -.25, "i_black", "i_black"), (m + 2.55, .2, "i_rust", "i_denim"), (m + 3.7, -.15, "i_denim", "i_black"), (m + 4.8, .1, "i_cream", "i_olive")): mannequin(w.p(u, F + .52, -.88), y, t, l)
    w.b(I, .42, .82, F + .52, F + 1.12, -1.1, -.66, WHITE, "shoes", top=True)
    for u in (1.8, 4.6, 8.6, 11.4):
        for d in (-1.9, -3.6): q = [w.p(u - .55, H - .01, d - .07), w.p(u + .55, H - .01, d - .07), w.p(u + .55, H - .01, d + .07), w.p(u - .55, H - .01, d + .07)]; quad(E, q, WHITE, "letter")
    shell_colliders("3739", H, [(0, a, 0), (a, m - 1.65, .35), (m - 1.65, m + 1.65, 1.25), (m + 1.65, c, .35), (c, L, 0)], [(-218.72, -205.5, -204.86, -168.5), (-218.55, -205.66, -209.68, -204.86)])


# ------------------------------------------------------------------------------------------------ 3747: Pallet, 1954
def build_3747():
    global OBJ
    OBJ = "PB_3747_Pallet"; b = BLD["3747"]; p, F, top = b["poly"], b["F"], b["top"]; w = Wall(p[0], p[1]); L = w.L; H = F + 3.0; lo = F - .6; N_ = PALLET_NAVY; c = L - .35; brd = srgb(232, 231, 226)
    punched(w, PL, 0, L, lo, top, [(.35, 7.15, F + .62, H), (7.35, 9.75, lo, H), (9.95, c, lo, H), (.35, 7.15, lo, F + .62)], 0, OFFWHITE)
    w.q(PL, 0, L, F + 3.34, top, .05, N_); w.q(PL, 0, L, H, F + 3.34, .03, PALLET_RED); w.b(A, 0, L, top - .05, top + .05, -.28, .10, mul(N_, .8), "metal", top=True, bottom=True)
    for u in np.arange(2.28, L - .5, 2.28): w.b(PL, u - .02, u + .02, F + 3.5, top - .05, .05, .06, mul(N_, .75))                   # panel joints
    w.b(A, 0, L, F + 3.14, F + 3.34, 0, 1.15, mul(N_, 1.2), "metal", top=True, bottom=True); w.b(A, 0, L, F + 3.08, F + 3.14, 0, 1.08, PALLET_RED, "paint", bottom=True)          # cantilevered ledge
    for u in (1.7, 4.6, 7.5, 10.4, 12.7): cyl(A, w.p(u, F + 3.09, .62), w.p(u, F + 3.03, .62), .17, .13, 10, ALU); quad(E, [w.p(u - .09, F + 3.028, .53), w.p(u + .09, F + 3.028, .53), w.p(u + .09, F + 3.028, .71), w.p(u - .09, F + 3.028, .71)], WHITE, "warm")
    letters(w, "Pallet", 7.15, F + 4.33, 1.22, .05, .05, mat=A, uv="paint", col=OFFWHITE, side=srgb(190, 190, 188)); w.b(A, .55, .98, F + 4.55, F + 4.80, .05, .07, OFFWHITE, top=True); w.q(A, .60, .93, F + 4.59, F + 4.76, .072, WHITE, "skylight")
    # west bay: glazing behind painted boards, brick bulkhead (as photographed)
    w.b(BR, .35, 7.15, lo, F + .62, -.02, .05, srgb(214, 186, 160), top=True); w.b(PL, .35, 7.15, F + .62, F + .70, -.1, .09, mul(brd, .8), top=True, bottom=True)
    for i in range(3): u0 = .35 + 6.8 * i / 3; w.b(PL, u0 + .012, u0 + 6.8 / 3 - .012, F + .70, H, -.06, .012 + .012 * (i % 2), mul(brd, (1, .97, .99)[i]), top=True)
    w.q(DEC, .55, 2.80, F + 1.02, F + 2.90, .030, WHITE, "dog"); w.q(DEC, .80, 2.35, F + .78, F + 1.16, .032, WHITE, "pallet"); w.q(DEC, 4.25, 6.35, F + 1.02, F + 2.77, .034, WHITE, "trade")
    # boarded entry with the 3747 door
    storefront(w, F, H, [(7.35, -.22), (9.75, -.22)], [lambda s: (s.q(PL, 0, s.L, F - .4, H, 0, brd), s.b(PL, .10, 1.0, F + .05, F + 2.35, 0, .03, mul(brd, .96), top=True), s.b(A, 1.18, 2.22, F + .03, F + 2.20, 0, .05, mul(brd, 1.05), top=True), s.b(A, 1.24, 1.30, F + 1.0, F + 1.14, .05, .10, ALU, "metal", top=True, bottom=True), s.q(DEC, 1.50, 1.90, F + 2.26, F + 2.44, .012, WHITE, "n3747"), [s.b(A, 1.15, 1.19, F + v, F + v + .12, .05, .07, GALV, "metal") for v in (.3, 1.8)])], PL, OFFWHITE, "terracotta")
    storefront(w, F, H, [(9.95, -.35), (c, -.35)], [lambda s: glass_run(s, F, H, F + .58, 3, ALU, BR, srgb(214, 186, 160), F + 2.45, .06)], PL, OFFWHITE, "terracotta")
    chair(w.p(3.0, F + 3.34, .55), .5, A, "paint", srgb(64, 168, 214))           # the blue chair that lives on the ledge
    # rusted cabinet sign on its roof mast
    u, y = 11.4, top; R = w.R(); rust = srgb(112, 78, 60); cyl(A, w.p(u, b["deck"], -.8), w.p(u, y + 2.7, -.8), .09, .07, 8, rust); box(A, w.p(u, y + 1.65, .05), (.34, 1.25, 1.5), rust, R, "")
    for s in (-1, 1): q = Wall(w.xz(u + s * .175, .75 * -s if s < 0 else .75), w.xz(u + s * .175, -.65 if s > 0 else -.65)) if s > 0 else Wall(w.xz(u - .175, -.65), w.xz(u - .175, .75)); q.q(A, .08, q.L - .08, y + 1.12, y + 2.18, .004, srgb(196, 192, 180)); [q.b(A, .08, q.L - .08, y + 1.3 + .22 * i, y + 1.34 + .22 * i, .004, .03, rust, ends=False, top=True) for i in range(4)]
    cyl(A, w.p(u, y + 2.55, -.8), w.p(u, y + 2.27, .1), .02, .02, 4, rust, cap=False); cyl(A, w.p(u - 2.2, b["deck"], -1.6), w.p(u, y + 2.0, -.8), .02, .02, 4, rust, cap=False)
    OBJ = "PB_Interiors"; D = 4.5; room(w, 9.8, L - .2, F, H, D, "i_white", "i_grey"); cb = Wall(w.xz(9.8, -D), w.xz(L - .2, -D)); [cb.b(I, .1 + 1.75 * i, 1.75 + 1.75 * i, F + .45 + 1.1 * j, F + 1.4 + 1.1 * j, 0, .28, WHITE, "shoes", top=True) for i in range(2) for j in range(2)]
    clothes_rail(w, 10.3, 12.9, -2.6, F, .1); platform(w, 9.98, c - .02, F, F + .52, uv="i_white"); mannequin(w.p(12.3, F + .52, -.8), -.2, "i_rust", "i_black"); [box(I, w.p(10.5 + .55 * i, F + .68, -.78), (.40, .32, .34), WHITE, R, "b", ("i_red", "i_cream", "i_denim")[i], "shoes") for i in range(3)]
    for d in (-1.6, -3.1): quad(E, [w.p(10.9, H - .01, d - .07), w.p(12.5, H - .01, d - .07), w.p(12.5, H - .01, d + .07), w.p(10.9, H - .01, d + .07)], WHITE, "letter")
    shell_colliders("3747", F + 3.08, [(0, 7.35, 0), (7.35, 9.75, .22), (9.75, 9.95, 0), (9.95, c, .35), (c, L, 0)], [(-205.5, -192.05, -188.13, -168.45), (-205.4, -192.32, -204.82, -188.13)])


# ------------------------------------------------------------------------------------------------ side and rear walls, roofs
def hvac(x, y, z, s=(2.1, 1.15, 1.5), yaw=0.0):
    """Packaged rooftop unit: curb, louvred cabinet, condenser fan, duct."""
    R = rot_y(yaw); q = lambda *a: V(x, y, z) + R @ V(*a); box(PL, q(0, .11, 0), (s[0] + .1, .22, s[2] + .1), GALV, R); box(A, q(0, .22 + s[1] / 2, 0), s, srgb(198, 199, 194), R, "b", "metal")
    for i in range(4): box(A, q(-s[0] * .22, .44 + .19 * i, s[2] / 2 + .012), (s[0] * .46, .09, .025), srgb(110, 112, 112), R, "nbew", "metal")
    cyl(A, q(s[0] * .22, .22 + s[1], 0), q(s[0] * .22, .36 + s[1], 0), .44, .44, 10, srgb(160, 162, 160)); cyl(A, q(s[0] * .22, .362 + s[1], 0), q(s[0] * .22, .37 + s[1], 0), .36, .36, 8, CHARCOAL, "paint")
    box(A, q(-s[0] / 2 - .35, .45, -.2), (.72, .5, .55), GALV, R, "b", "metal"); mark(f"PROP_{len(MARK):03d}", q(0, .11 + s[1] / 2, 0), (s[0], s[1] + .22, s[2]), yaw)


def vent(x, y, z, h=.7, r=.09, cap=True):
    cyl(A, (x, y - .02, z), (x, y + .06, z), r + .09, r + .03, 6, CHARCOAL, "paint", cap=False); cyl(A, (x, y, z), (x, y + h, z), r, r, 6, GALV, cap=not cap)
    if cap: cyl(A, (x, y + h + .05, z), (x, y + h + .18, z), r * 2.0, r * .5, 6, GALV)


def skylight(x, y, z, sx=1.5, sz=2.4):
    """Curb-mounted ridge skylight."""
    box(PL, (x, y + .14, z), (sx + .16, .30, sz + .16), MEMBRANE); a, b = sx / 2, sz / 2; h0, h1 = y + .29, y + .68; r = REG["skylight"]; m = (r[0] + r[2]) / 2
    for s in (1, -1):
        quad(A, [(x + s * a, h0, z + s * b), (x + s * a, h0, z - s * b), (x, h1, z - s * b), (x, h1, z + s * b)], WHITE, "skylight"); face(A, [(x - s * a, h0, z + s * b), (x + s * a, h0, z + s * b), (x, h1, z + s * b)], [(r[0], r[1]), (r[2], r[1]), (m, r[3])], WHITE)
        for t in (0,): P = [V(x + s * a, h0 + .012, z + t * sz - .02), V(x + s * a, h0 + .012, z + t * sz + .02), V(x, h1 + .012, z + t * sz + .02), V(x, h1 + .012, z + t * sz - .02)]; quad(A, P[::-1] if s > 0 else P, ALU, "metal")
    box(A, (x, h1 + .01, z), (.10, .04, sz + .05), ALU, uv="metal")


def rear_door(w, u, y, W=1.05, h=2.15, col=CHARCOAL, lamp=True):
    w.b(A, u - W / 2 - .07, u + W / 2 + .07, y, y + h + .07, 0, .05, GALV, "metal", top=True); w.q(A, u - W / 2, u + W / 2, y + .02, y + h, .056, col); w.b(A, u + W / 2 - .15, u + W / 2 - .10, y + .95, y + 1.1, .056, .11, ALU, "metal", top=True, bottom=True)
    if lamp: w.b(A, u - .12, u + .12, y + h + .22, y + h + .36, 0, .16, BLACK, top=True); quad(E, [w.p(u - .09, y + h + .218, .03), w.p(u + .09, y + h + .218, .03), w.p(u + .09, y + h + .218, .14), w.p(u - .09, y + h + .218, .14)], WHITE, "warm")


def roll_door(w, u, y, W=2.6, h=2.7):
    """Ribbed rear loading door with bumpers."""
    for s in (-1, 1): w.b(A, u + s * (W / 2 + .06) - .06, u + s * (W / 2 + .06) + .06, y, y + h + .1, 0, .08, CHARCOAL, "metal"); w.b(A, u + s * (W / 2 - .2) - .11, u + s * (W / 2 - .2) + .11, y + .15, y + .5, .05, .17, BLACK, top=True)
    w.b(A, u - W / 2 - .12, u + W / 2 + .12, y + h, y + h + .38, 0, .24, GALV, "metal", top=True, bottom=True)
    for i in range(9): w.b(A, u - W / 2, u + W / 2, y + h * i / 9, y + h * (i + 1) / 9 - .035, .02, .055, mul(GALV, (1, .92)[i % 2]), "metal", ends=False, top=True)


def build_shells():
    """Party, side and rear walls on the exact footprint edges, membrane roofs, parapets and coping."""
    global OBJ
    low = {"3709": {1: BLD["3723"]["deck"] - .1}, "3723": {1: BLD["3729"]["deck"] - .1, 6: BLD["3723"]["deck"] - .1}, "3729": {1: BLD["3739"]["deck"] - .1, 3: BLD["3723"]["deck"] - .1}, "3739": {1: BLD["3747"]["deck"] - .1, 5: BLD["3729"]["deck"] - .1}, "3747": {5: BLD["3739"]["deck"] - .1}}
    skin = {"3709": (BP, mul(CREAM_BRICK, .90)), "3723": (BP, srgb(188, 176, 158)), "3729": (BR, WHITE), "3739": (PL, srgb(206, 202, 192)), "3747": (PL, srgb(196, 194, 188))}
    for key, b in BLD.items():
        OBJ = "PB_Roofs"; p, top, deck = b["poly"], b["top"], b["deck"]; n = len(p); mat, col = skin[key]; t = .24
        E_ = [Wall(p[i], p[(i + 1) % n]) for i in range(n)]; ins = []
        for i in range(n):                            # inner parapet corner = crossing of the two inset edges
            a, c = E_[i - 1], E_[i]; o1, o2 = a.o - a.n * t, c.o - c.n * t; M = np.array([[a.u[0], -c.u[0]], [a.u[2], -c.u[2]]])
            s = np.linalg.solve(M, (o2 - o1)[[0, 2]])[0] if abs(np.linalg.det(M)) > .05 else None; q = o1 + a.u * s if s is not None else o2; ins.append((q[0], q[2]))
        flat(PL, ins, deck, MEMBRANE); x0, x1, z0, z1 = b["box"]; cut = -193.0 if key == "3723" else z0      # lap seams of the membrane
        for z in np.arange(z1 - 3.0, max(z0, cut) + 1, -3.0): quad(PL, [(x0 + .7, deck + .008, z + .03), (x1 - .7, deck + .008, z + .03), (x1 - .7, deck + .008, z - .03), (x0 + .7, deck + .008, z - .03)], mul(MEMBRANE, .72))
        for i, w in enumerate(E_):
            a, c = ins[i], ins[(i + 1) % n]; flag = low[key].get(i, b["F"] - 1.0); skip = (key == "3709" and i == 3) or i == 0      # street fronts are built in detail
            if not skip: w.q(mat, 0, w.L, flag, top, 0, col)
            quad(PL, [(c[0], deck, c[1]), (a[0], deck, a[1]), (a[0], top, a[1]), (c[0], top, c[1])], mul(MEMBRANE, .92))                 # inner face
            if not skip:                              # sheet-metal coping
                o = .04; P = [w.p(0, top + .05, o), w.p(w.L, top + .05, o), V(c[0], top + .05, c[1]), V(a[0], top + .05, a[1])]; quad(A, P, GALV, "metal"); w.q(A, 0, w.L, top - .08, top + .05, o, mul(GALV, .9), "metal"); quad(A, [V(c[0], top - .03, c[1]), V(a[0], top - .03, a[1]), V(a[0], top + .05, a[1]), V(c[0], top + .05, c[1])], mul(GALV, .9), "metal")
    D = {k: b["deck"] for k, b in BLD.items()}
    for x, z, k in ((-262, -176, "3709"), (-250.5, -184, "3709"), (-236.2, -188, "3723"), (-225.5, -184, "3729"), (-211.0, -186, "3739"), (-199.5, -181, "3747"), (-197.0, -198, "3747")): hvac(x, D[k], z, yaw=(0, math.pi / 2)[int(-x) % 2])
    for x, z, k in ((-256.0, -181.5, "3709"), (-238.2, -180.5, "3723"), (-233.6, -180.5, "3723"), (-236.0, -200, "3723"), (-222.4, -178, "3729"), (-224.5, -198, "3729"), (-212.5, -177, "3739"), (-211.5, -198, "3739"), (-201.5, -192, "3747")): skylight(x, D[k], z)
    for x, z, k, h in ((-266.5, -186, "3709", .9), (-265.9, -186, "3709", .6), (-246.2, -176, "3709", .7), (-233.0, -196, "3723", .7), (-238.9, -206, "3723", .9), (-221.0, -190, "3729", 1.1), (-227.8, -174.5, "3729", .6), (-227.3, -203, "3729", .7), (-216.5, -193, "3739", .7), (-208.0, -205, "3739", .8),
                       (-203.4, -176, "3747", .9), (-202.6, -176, "3747", .9), (-195.0, -176.5, "3747", .7), (-194.6, -191, "3747", 1.1), (-204.0, -200, "3747", .6)): vent(x, D[k], z, h)
    # coffee roaster flue, roof hatch, chimney on the corner building
    cyl(A, (-228.6, D["3729"], -188), (-228.6, D["3729"] + 2.1, -188), .15, .15, 8, ALU); cyl(A, (-228.6, D["3729"] + 2.2, -188), (-228.6, D["3729"] + 2.4, -188), .26, .06, 8, ALU)
    box(PL, (-268.0, D["3709"] + .25, -190.3), (1.1, .5, 1.3), MEMBRANE); box(A, (-268.0, D["3709"] + .54, -190.3), (1.2, .08, 1.4), GALV, None, "", "metal"); box(BR, (-245.2, D["3709"] + 1.0, -190.8), (.95, 2.0, .7), WHITE); box(PL, (-245.2, D["3709"] + 2.05, -190.8), (1.1, .12, .85), CONCRETE, None, "")
    # rears: loading doors and service doors on the lanes behind
    for key, i, roll, man in (("3723", 2, None, 7.9), ("3729", 2, None, 2.6), ("3739", 4, 3.6, 8.6), ("3747", 4, 4.2, 9.6)):
        w, y = rear_sill(key, i)
        if roll: roll_door(w, roll, y)
        rear_door(w, man, y); w.b(A, man + .9, man + 1.35, y + .8, y + 1.45, 0, .18, GALV, "metal", top=True, bottom=True); cyl(A, w.p(man + 1.1, y + 1.45, .07), w.p(man + 1.1, BLD[key]["top"] - .1, .07), .03, .03, 5, GALV, cap=False)


# ------------------------------------------------------------------------------------------------ sidewalk
def drape(mat, x0, x1, z0, z1, lift, step, col):
    nx = max(1, round((x1 - x0) / step)); xs = np.linspace(x0, x1, nx + 1)
    for a, b in zip(xs, xs[1:]): quad(mat, [(a, dem(a, z1) + lift, z1), (b, dem(b, z1) + lift, z1), (b, dem(b, z0) + lift, z0), (a, dem(a, z0) + lift, z0)], col)


def planter(x, z, L=1.3, W=.46, h=.55, col=None, yaw=0.0):
    y = dem(x, z) + WALK; R = rot_y(yaw); q = lambda *a: V(x, y, z) + R @ V(*a); col = col or WHITE; n = 4
    for i in range(n): box(A, q(0, .03 + h * (i + .5) / n, 0), (L, h / n - .018, W), mul(col, (1, .9, .96, .86)[i]), R, "b" if i < n - 1 else "bt", "wood")
    for s in (-1, 1): box(A, q(s * (L / 2 + .012), h / 2, 0), (.05, h + .05, W + .04), BLACK, R)
    quad(PL, [q(-L / 2, h - .03, W / 2), q(L / 2, h - .03, W / 2), q(L / 2, h - .03, -W / 2), q(-L / 2, h - .03, -W / 2)], srgb(62, 44, 32))
    for i in range(4):
        for k in (-.5, .6): a = k + .3 * (i % 2); u = -L / 2 + .2 + (L - .4) * i / 3; d = V(math.cos(a), 0, math.sin(a)) * .34; hh = RNG.uniform(.55, .74); quad(DEC, [q(u - d[0], h - .05, -d[2]), q(u + d[0], h - .05, d[2]), q(u + d[0], h - .05 + hh, d[2]), q(u - d[0], h - .05 + hh, -d[2])], mul(WHITE, .95), f"plant{i % 2}")
    solid(x - L / 2, x + L / 2, y - .1, y + h, z - W / 2, z + W / 2, "PROP")


def u_rack(x, z):
    """Black inverted-U staple, set square to the kerb."""
    y = dem(x, z) + WALK; P = [(-.38, -.04), (-.38, .62), (-.30, .78), (-.16, .85), (.16, .85), (.30, .78), (.38, .62), (.38, -.04)]
    for (a, b), (c, d) in zip(P, P[1:]): cyl(A, (x, y + b, z + a), (x, y + d, z + c), .026, .026, 5, BLACK, "paint", cap=False)
    for s in (-.38, .38): cyl(A, (x, y - .01, z + s), (x, y + .012, z + s), .075, .075, 6, BLACK, "paint")
    solid(x - .04, x + .04, y, y + .87, z - .41, z + .41, "PROP")


def build_sidewalk():
    """Entry aprons on the DEM and the kerb-edge furniture; 1.8 m stays clear between them."""
    global OBJ
    OBJ = "PB_Sidewalk"; zf = -168.72
    for i, (key, b) in enumerate(BLD.items()):
        (x0, z0), (x1, z1) = b["poly"][:2]; drape(PL, x0 - (.0 if i else 1.3), x1, zf - .1, zf + 1.45, WALK, 3.3, mul(CONCRETE, (1, .94, .98, .92, .97)[i])); n = round((x1 - x0) / 1.5)
        for k in range(1, n): x = x0 + (x1 - x0) * k / n; quad(A, [(x - .006, dem(x, zf + 1.45) + WALK + .004, zf + 1.45), (x + .006, dem(x, zf + 1.45) + WALK + .004, zf + 1.45), (x + .006, dem(x, zf) + WALK + .004, zf + .02), (x - .006, dem(x, zf) + WALK + .004, zf + .02)], srgb(104, 100, 94))      # score lines
    a, b = -271.68, -270.30                            # SE 37th side
    for z0, z1 in ((-193.0, -186.9), (-186.9, -180.8), (-180.8, -174.8), (-174.8, -168.82)): quad(PL, [(a, dem(a, z1) + WALK, z1), (b, dem(b, z1) + WALK, z1), (b, dem(b, z0) + WALK, z0), (a, dem(a, z0) + WALK, z0)], CONCRETE)
    z = KERB_Z - .52
    for x in (-262.5, -247.6, -241.6, -230.3, -216.6): planter(x, z)
    for x in (-245.2, -244.3, -228.6, -227.7, -226.8, -213.2, -212.3, -198.2): u_rack(x, z - .05)
    # the tall round pot at the 3709 door, and the red bench outside Pallet
    x, zz = -258.6, KERB_Z - .55; y = dem(x, zz) + WALK; lathe(A, (x, y, zz), [(.24, 0), (.33, .62), (.35, .64), (.35, .70), (.30, .70), (.29, .62)], 12, BLACK); flat(PL, [(x + .29 * math.cos(t), zz + .29 * math.sin(t)) for t in np.arange(8) * math.pi / 4], y + .63, srgb(62, 44, 32)); mark(f"PROP_{len(MARK):03d}", (x, y + .35, zz), (.6, .7, .6))
    for t in (0, 1.05, 2.1): d = V(math.cos(t), 0, math.sin(t)) * .48; c = V(x, y + .58, zz); quad(DEC, [c - d, c + d, c + d + V(0, 1.0, 0), c - d + V(0, 1.0, 0)], WHITE, "plant0")
    w = Wall(*BLD["3747"]["poly"][:2]); R = w.R(); g = dem(-203, -168) + WALK; br = srgb(170, 58, 44)
    for i in range(4): box(A, w.p(2.3, g + .45, .22 + .115 * i), (2.5, .045, .10), mul(br, (1, .9, .96, .86)[i]), R, "", "wood")
    for s in (-1.05, 0, 1.05): box(A, w.p(2.3 + s, g + .21, .39), (.07, .43, .40), mul(br, .7), R, "b", "wood")
    q = w.p(2.3, g + .23, .40); mark(f"PROP_{len(MARK):03d}", q, (2.5, .47, .46))


# ------------------------------------------------------------------------------------------------ walk-in entries
# The shop floors are flush with the highest point of the walk in front of each parcel, so along the sloping DEM every sill
# stands 0.03-0.09 m proud of it. Each bay gets a terrazzo sill riser, each doorway a sloped terrazzo apron (<= 1:8) down to
# the walk, each rear or side door a concrete landing with a bevelled foot. Every one has its exact FLOOR_* and RAMP_* marker.
TERRAZZO, MAX_RISE = srgb(196, 186, 168), .175
ENTRIES, UP = [], V(0, 1, 0)
# parcel: storefront bays (u0, u1) and doors (u0, u1, d of the leaf, mouth u0, mouth u1), in the frame of the front wall
M23, M39 = (Wall(*BLD[k]["poly"][:2]).L / 2 for k in ("3723", "3739"))
FRONTS = {
    "3709": ([(.75, 6.20), (7.05, 12.35), (13.25, 15.50), (16.75, 22.15), (23.15, 27.15)],
             [(9.20, 10.20, -1.20, 9.00, 10.40, "3709 west shop"), (13.25, 15.50, -.45, 13.25, 15.50, "3709 upstairs lobby"),
              (20.70, 21.85, -.75, 20.60, 22.15, "3713 Curios"), (25.73, 26.85, -.60, 25.65, 27.15, "3715")]),
    "3723": ([(.52, 2 * M23 - .52)], [(M23 - 1.30, M23 + 1.30, -1.50, M23 - 1.62, M23 + 1.62, "3723 Powell's Books")]),
    "3729": ([(.30, Wall(*BLD["3729"]["poly"][:2]).L - .30)], [(3.85, 4.95, -1.15, 3.55, 4.97, "3729 coffee"), (5.65, 6.70, -1.15, 5.63, 7.50, "3731 The Meadow")]),
    "3739": ([(.35, 2 * M39 - .35)], [(M39 - 1.55, M39 - .42, -1.25, M39 - 1.75, M39, "3739 2nd STREET west"), (M39 + .42, M39 + 1.55, -1.25, M39, M39 + 1.75, "3739 2nd STREET east")]),
    "3747": ([(7.35, 9.75), (9.95, Wall(*BLD["3747"]["poly"][:2]).L - .35)], [(8.53, 9.57, -.22, 7.35, 9.75, "3747 Pallet")]),
}
# rear doors: (parcel, wall index, u, width, loading door). build_shells() draws them, build_entries() gives them landings.
REARS = [("3723", 2, 7.9, 1.05, False), ("3729", 2, 2.6, 1.05, False), ("3739", 4, 3.6, 2.6, True), ("3739", 4, 8.6, 1.05, False), ("3747", 4, 4.2, 2.6, True), ("3747", 4, 9.6, 1.05, False)]


def rear_sill(key, i):
    """Wall and door-sill height shared by the drawn rear doors and their landings."""
    p = BLD[key]["poly"]; w = Wall(p[i], p[i + 1]); q = w.p(w.L / 2, 0); return w, dem(q[0], q[2]) + .10


def wall_floor(w, u0, u1, v0, v1, d0, d1):
    mark(f"FLOOR_{len(MARK):03d}", w.p((u0 + u1) / 2, (v0 + v1) / 2, (d0 + d1) / 2), (u1 - u0, v1 - v0, d1 - d0), R=w.R())


def wall_ramp(w, u0, u1, d0, v0, d1, v1, t=.25):
    """Sloped collider whose top face runs exactly from (d0, v0) to (d1, v1) across u0..u1."""
    D = w.n * (d1 - d0) + UP * (v1 - v0); L = float(np.linalg.norm(D)); ex = D / L; ey = UP - ex * ex[1]; ey /= np.linalg.norm(ey)
    mark(f"RAMP_{len(MARK):03d}", w.p((u0 + u1) / 2, (v0 + v1) / 2, (d0 + d1) / 2) - ey * (t / 2), (L + .02, t, u1 - u0), R=np.c_[ex, ey, np.cross(ex, ey)])


def draped_floor(x0, x1, z0, z1, lift, tol=.012, t=.55, n=0):
    """FLOOR_ slabs tilted with the DEM, tops within tol of dem + lift, undersides 0.3 m below grade."""
    xm, zm = (x0 + x1) / 2, (z0 + z1) / 2; P = np.array([(x - xm, z - zm, dem(x, z) + lift) for x in np.linspace(x0, x1, 9) for z in np.linspace(z0, z1, 9)]); M = np.c_[P[:, :2], np.ones(len(P))]
    a, b, c = np.linalg.lstsq(M, P[:, 2], rcond=None)[0]
    if np.abs(M @ (a, b, c) - P[:, 2]).max() > tol and n < 6:
        for q in (((x0, xm, z0, z1), (xm, x1, z0, z1)) if x1 - x0 >= z1 - z0 else ((x0, x1, z0, zm), (x0, x1, zm, z1))): draped_floor(*q, lift, tol, t, n + 1)
        return
    ey = V(-a, 1, -b); ey /= np.linalg.norm(ey); ex = V(1, a, 0); ex /= np.linalg.norm(ex); ez = np.cross(ex, ey); hx, hz = (x1 - x0) / 2, (z1 - z0) / 2
    K = [V(i * hx, a * i * hx + b * j * hz, j * hz) for i in (-1, 1) for j in (-1, 1)]
    mark(f"FLOOR_{len(MARK):03d}", V(xm, c, zm) - ey * (t / 2), (2 * max(abs(k @ ex) for k in K), t, 2 * max(abs(k @ ez) for k in K)), R=np.c_[ex, ey, ez])


def slope(w, mat, u0, u1, d0, v0, d1, g0, g1, col, lo):
    """Sloped slab from (d0, v0) to (d1, g0 at u0 / g1 at u1) with closed cheeks."""
    quad(mat, [w.p(u0, g0, d1), w.p(u1, g1, d1), w.p(u1, v0, d0), w.p(u0, v0, d0)], col); m = [(0, 0), (.1, 0), (0, .1)]
    face(mat, [w.p(u0, lo, d0), w.p(u0, g0, d1), w.p(u0, v0, d0)], m, mul(col, .85)); face(mat, [w.p(u1, g1, d1), w.p(u1, lo, d0), w.p(u1, v0, d0)], m, mul(col, .85))


def landing(w, u0, u1, v, depth, run, lift, label, col, door):
    """Level landing at sill height plus a bevelled foot (or, with depth = 0, a plain apron) down to dem + lift."""
    gs = [dem(*w.xz(u, d)) + lift for u in (u0, u1) for d in (depth, depth + run)]; g = min(gs); rise = v - g; lo = g - lift - .25; assert 0 < rise <= MAX_RISE, (label, rise)
    g0, g1 = (dem(*w.xz(u, depth + run)) + lift + .004 for u in (u0, u1))
    if depth: w.b(PL, u0, u1, lo, v, 0, depth, col, top=True)
    slope(w, PL, u0, u1, depth, v, depth + run, g0, g1, mul(col, .97), lo)
    wall_floor(w, u0, u1, lo - .05, v, -.10, max(depth, .02)); wall_ramp(w, u0, u1, depth, v, depth + run, (g0 + g1) / 2 - .004)
    ENTRIES.append(dict(label=label, w=w, door=door, F=v, grade=g, reach=depth + run, how=f"{depth:.2f} m landing + {run:.2f} m foot" if depth else f"{run:.2f} m apron 1:{run / rise:.0f}"))


def build_entries():
    """Terrazzo sills and aprons on Hawthorne, landings at the SE 37th and rear doors, and all walkable colliders."""
    global OBJ
    OBJ = "PB_Sidewalk"
    for key, (bays, doors) in FRONTS.items():
        b = BLD[key]; w, F = Wall(*b["poly"][:2]), b["F"]
        for a, c in bays:                             # riser under the open edge of the shop floor, and the alcove floor itself
            g = min(dem(*w.xz(u)) for u in (a, c)); w.q(PL, a, c, g - .05, F, .004, mul(TERRAZZO, .9)); wall_floor(w, a, c, g - .30, F, -1.62, .004)
        for u0, u1, d, m0, m1, label in doors:
            walk = [dem(*w.xz(u, e)) + WALK for u in (m0, m1) for e in (.45, .9)]; g = min(walk); rise = F - g; run = max(.45, rise * 8); assert 0 < rise <= MAX_RISE and run < 1.1, (label, rise)
            g0, g1 = (dem(*w.xz(u, run)) + WALK + .004 for u in (m0, m1)); slope(w, PL, m0, m1, .004, F, run, g0, g1, TERRAZZO, g - WALK - .05)
            wall_ramp(w, m0, m1, 0, F, run, (g0 + g1) / 2 - .004); ENTRIES.append(dict(label=label, w=w, door=(u0, u1, d), F=F, grade=g, reach=run, how=f"{run:.2f} m terrazzo apron 1:{run / rise:.0f}"))
    p = BLD["3709"]["poly"]; side = Wall(p[3], p[0]); landing(side, .85, 2.25, BLD["3709"]["F"], .50, .40, WALK, "3709 side door, SE 37th", CONCRETE, (1.0, 2.1, -.16))
    wall_floor(side, 1.0, 2.1, dem(*side.xz(1.55)) - .30, BLD["3709"]["F"], -.17, 0); side.q(PL, 1.0, 2.1, BLD["3709"]["F"] - .6, BLD["3709"]["F"], .001, CONCRETE)
    quad(PL, [side.p(1.0, BLD["3709"]["F"], .0), side.p(2.1, BLD["3709"]["F"], .0), side.p(2.1, BLD["3709"]["F"], -.16), side.p(1.0, BLD["3709"]["F"], -.16)], CONCRETE)
    for key, i, u, W, roll in REARS:                  # the lanes behind are only 0.75-0.85 m wide at the man doors
        w, y = rear_sill(key, i); h = W / 2 + (.12 if roll else .15)
        rise = y - min(dem(*w.xz(q, d)) for q in (u - h, u + h) for d in (0, 1)); landing(w, u - h, u + h, y, 0 if roll else .40, max(.6, rise * 8) if roll else .34, 0, f"{key} rear {'loading' if roll else 'service'} door", CONCRETE, (u - W / 2, u + W / 2, .17 if roll else .06))
    zf = -168.72
    for i, b in enumerate(BLD.values()): draped_floor(b["poly"][0][0] - (0 if i else 1.3), b["poly"][1][0], zf - .1, zf + 1.45, WALK)
    draped_floor(-271.68, -270.30, -193.0, -168.82, WALK)


def obb_overlap(ca, Ra, ha, cb, Rb, hb):
    """Separating-axis test; touching faces do not count."""
    for ax in [*Ra.T, *Rb.T, *(np.cross(a, b) for a in Ra.T for b in Rb.T)]:
        n = np.linalg.norm(ax)
        if n > 1e-6 and abs(ax @ (cb - ca)) / n >= (np.abs(ax @ Ra) @ ha + np.abs(ax @ Rb) @ hb) / n - 2e-3: return False
    return True


def audit_entries():
    """Every door: its alcove and 0.7 m outside free of BOX_*, and a FLOOR_/RAMP_ top on the drawn surface from the leaf to the walk."""
    M = [(n, V(*c), R, V(*s) / 2) for n, c, R, s in MARK]; walk = [m for m in M if m[0][:5] in ("FLOOR", "RAMP_")]; print("    entry audit")

    def top(p):
        best = -1e9
        for _, c, R, h in walk:
            y = c[1] + (h[1] - R[0, 1] * (p[0] - c[0]) - R[2, 1] * (p[2] - c[2])) / R[1, 1]; q = R.T @ (V(p[0], y, p[2]) - c)
            if abs(q[0]) <= h[0] + 2e-3 and abs(q[2]) <= h[2] + 2e-3: best = max(best, y)
        return best
    for e in ENTRIES:
        w, (u0, u1, d), F = e["w"], e["door"], e["F"]; out = max(d, 0) + .70; z = w.p((u0 + u1) / 2, F + 1.0, (d + out) / 2 + .005); h = V((u1 - u0) / 2 - .02, .95, (out - d) / 2 - .01)
        for n, c, R, s in M: assert not (n.startswith(("BOX_", "PROP_")) and obb_overlap(c, R, s, z, w.R(), h)), f"{n} blocks {e['label']}"
        last = F
        for dd in np.linspace(d + .01, e["reach"] - .01, 24):
            ys = [top(w.p(u, 0, dd)) for u in np.linspace(u0 + .03, u1 - .03, 5)]; assert min(ys) >= e["grade"] - .012 and max(ys) <= F + .002, (e["label"], dd, ys); assert abs(ys[2] - last) < .06, f"lip at {e['label']} d={dd:.2f}"; last = ys[2]
        g = dem(*w.xz((u0 + u1) / 2, e["reach"])); assert abs(last - e["grade"]) < .03, (e["label"], last, e["grade"])
        print(f"      {e['label']:28s} sill {F:.3f}  grade {e['grade']:.3f}  dem {g:.3f}  rise {F - e['grade']:+.3f}  {e['how']}")


def marker_counts():
    cnt = {k: sum(m[0].startswith(k + "_") for m in MARK) for k in ("BOX", "FLOOR", "RAMP", "PROP")}
    assert sum(cnt.values()) == len(MARK) == len({m[0] for m in MARK}) and cnt["FLOOR"] >= 15 and cnt["RAMP"] == len(ENTRIES) == sum(len(d) for _, d in FRONTS.values()) + len(REARS) + 1, cnt
    return cnt


# ------------------------------------------------------------------------------------------------ assembly and checks
def build_geometry():
    used = build_atlas(); print(f"  atlas: {len(REG)} regions, {used} of {N} rows used")
    build_3709(); build_3723(); build_3729(); build_3739(); build_3747(); build_shells(); build_sidewalk(); build_entries(); audit_entries()
    for (_, m), b in BUCKETS.items():
        assert len(b.v) == len(b.uv) == len(b.c) and len(b.f) == len(b.s), m


def tri_count():
    by = {}
    for (o, m), b in BUCKETS.items(): by.setdefault(o, {})[m] = sum(len(f) - 2 for f in b.f)
    return by, sum(sum(v.values()) for v in by.values())


OBJ_OF = {"3709": "PB_3709", "3723": "PB_3723_Powells", "3729": "PB_3729_Meadow", "3739": "PB_3739_2ndStreet", "3747": "PB_3747_Pallet"}
MATERIALS = (A, I, E, DEC, GLASS, BP, BR, PL)


def check_bounds(box):
    """box: object name -> (lo, hi) in world metres. Each front must sit on its footprint; only awnings and signs may lean out."""
    for key, name in OBJ_OF.items():
        b = BLD[key]; lo, hi = box[name]; x0, x1, _, zs = b["box"]; west = 1.35 if key == "3709" else .35
        assert x0 - west < lo[0] < x0 + .35 and x1 - .60 < hi[0] < x1 + .35, (name, "x", lo[0], hi[0]); reach = .65 if key == "3739" else 1.2; assert reach - .25 < hi[2] - zs < reach + .25, (name, "street side", hi[2])      # lamps only on 3739, awnings or a ledge elsewhere
        ceil = b["top"] + (2.9 if key == "3747" else .30); assert b["top"] - .01 <= hi[1] <= ceil, (name, "height", hi[1])
    lo, hi = np.min([v[0] for v in box.values()], 0), np.max([v[1] for v in box.values()], 0); want = [v["box"] for v in BLD.values()]
    assert abs(lo[0] - min(w[0] for w in want)) < 1.4 and abs(hi[0] - max(w[1] for w in want)) < .2 and -211.0 < lo[2] < min(w[2] for w in want) + .1 and KERB_Z - .6 < hi[2] < KERB_Z, (lo, hi)
    r = box["PB_Roofs"]; assert abs(r[0][0] - -270.38) < .2 and abs(r[1][0] - -191.98) < .2 and abs(r[0][2] - -209.84) < .4, r
    print(f"    x {lo[0]:.2f}..{hi[0]:.2f}   y {lo[1]:.2f}..{hi[1]:.2f}   z {lo[2]:.2f}..{hi[2]:.2f}")


def check_markers(names):
    n = [m for m in names if m.startswith("BOX_")]; assert len(n) >= 30, f"only {len(n)} wall boxes"
    for key, b in BLD.items():                        # each footprint centre must lie inside a wall box
        x0, x1, z0, z1 = b["box"]; x, y, z = (x0 + x1) / 2, b["F"] + 1, (z0 + z1) / 2
        assert any(m[0].startswith("BOX_") and all(abs(p - c) <= s / 2 for p, c, s in zip((x, y, z), m[1], m[3])) for m in MARK), f"{key} has no solid body"
    return len(n)


# ------------------------------------------------------------------------------------------------ Blender
def load_img(name, a, data):
    """Save to disk, reload, pack: an image packed straight after foreach_set is exported black by Blender 5.3."""
    p = TMP / f"{name}.png"; write_png(p, a); im = bpy.data.images.load(str(p)); im.name = name
    if data: im.colorspace_settings.name = "Non-Color"
    im.pack()
    return im


def make_materials():
    pa, ba, bn, bo = tex_brick(); ca, cn, co = tex_plaster()
    img = {"brick_painted": load_img("PB_BrickPainted_albedo", pa, False), "brick_red": load_img("PB_BrickRed_albedo", ba, False), "brick_n": load_img("PB_Brick_normal", bn, True), "brick_o": load_img("PB_Brick_orm", bo, True),
           "plaster": load_img("PB_Plaster_albedo", ca, False), "plaster_n": load_img("PB_Plaster_normal", cn, True), "plaster_o": load_img("PB_Plaster_orm", co, True),
           "atlas": load_img("PB_Atlas_albedo", ATLAS["albedo"], False), "atlas_n": load_img("PB_Atlas_normal", ATLAS["normal"], True), "atlas_o": load_img("PB_Atlas_orm", ATLAS["orm"], True), "atlas_e": load_img("PB_Atlas_emission", ATLAS["emission"], False)}
    spec = {BP: ("brick_painted", "brick_n", "brick_o", 0), BR: ("brick_red", "brick_n", "brick_o", 0), PL: ("plaster", "plaster_n", "plaster_o", 0), A: ("atlas", "atlas_n", "atlas_o", 0), I: ("atlas", "atlas_n", "atlas_o", .9), E: ("atlas", None, "atlas_o", 1.0), DEC: ("atlas", None, "atlas_o", 1.0), GLASS: None}
    mats = {}
    for name, s in spec.items():
        m = bpy.data.materials.new(name); m.use_nodes = True; nt = m.node_tree; L = nt.links.new; bs = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"); mats[name] = m
        m.use_backface_culling = name not in (DEC, GLASS)
        if s is None:
            bs.inputs["Base Color"].default_value = (.045, .060, .066, 1); bs.inputs["Alpha"].default_value = .32; bs.inputs["Roughness"].default_value = .05; m.surface_render_method = "BLENDED"; continue

        def node(k):
            t = nt.nodes.new("ShaderNodeTexImage"); t.image = img[k]
            return t
        vc = nt.nodes.new("ShaderNodeVertexColor"); vc.layer_name = "Color"; alb = node(s[0]); mx = nt.nodes.new("ShaderNodeMix"); mx.data_type = "RGBA"; mx.blend_type = "MULTIPLY"; mx.inputs[0].default_value = 1.0
        L(alb.outputs["Color"], mx.inputs[6]); L(vc.outputs["Color"], mx.inputs[7]); L(mx.outputs[2], bs.inputs["Base Color"])
        if name == DEC: L(alb.outputs["Alpha"], bs.inputs["Alpha"])
        if s[1]: nm = nt.nodes.new("ShaderNodeNormalMap"); L(node(s[1]).outputs["Color"], nm.inputs["Color"]); L(nm.outputs["Normal"], bs.inputs["Normal"])
        sep = nt.nodes.new("ShaderNodeSeparateColor"); L(node(s[2]).outputs["Color"], sep.inputs[0]); L(sep.outputs[1], bs.inputs["Roughness"]); L(sep.outputs[2], bs.inputs["Metallic"])
        if s[3]: L(node("atlas_e").outputs["Color"], bs.inputs["Emission Color"]); bs.inputs["Emission Strength"].default_value = s[3]
    return mats


def to_objects(mats):
    sc = bpy.context.scene.collection; TO_B = Matrix(((1, 0, 0), (0, 0, -1), (0, 1, 0)))
    for name in sorted({k[0] for k in BUCKETS}):
        keys = [k for k in BUCKETS if k[0] == name]; v, f, uv, c, s, mi = [], [], [], [], [], []
        for n, k in enumerate(keys):
            b = BUCKETS[k]; o = len(v); v += b.v; f += [tuple(i + o for i in q) for q in b.f]; uv += b.uv; c += b.c; s += b.s; mi += [n] * len(b.f)
        me = bpy.data.meshes.new(name); me.from_pydata([(p[0], -p[2], p[1]) for p in v], [], f)
        for k in keys: me.materials.append(mats[k[1]])
        me.polygons.foreach_set("material_index", mi); me.polygons.foreach_set("use_smooth", s)
        li = np.empty(len(me.loops), np.int32); me.loops.foreach_get("vertex_index", li); ul = me.uv_layers.new(name="UVMap"); ul.data.foreach_set("uv", np.array(uv, np.float32)[li].ravel())
        ca = me.color_attributes.new("Color", "FLOAT_COLOR", "POINT"); ca.data.foreach_set("color", np.clip(np.array(c, np.float32), 0, 1).ravel()); me.color_attributes.active_color = ca
        me.update(); ob = bpy.data.objects.new(name, me); sc.objects.link(ob)
    root = bpy.data.objects.new("PowellsBlock_Markers", None); sc.objects.link(root)
    for n, p, R, size in MARK:
        e = bpy.data.objects.new(n, None); sc.objects.link(e); e.parent = root; r = TO_B @ Matrix(R.tolist()) @ TO_B.transposed()
        e.matrix_world = Matrix.Translation(TO_B @ Vector(p)) @ r.to_4x4() @ Matrix.Diagonal((size[0], size[2], size[1], 1))


def read_glb(path):
    b = path.read_bytes(); assert b[:4] == b"glTF"; n = struct.unpack("<I", b[12:16])[0]
    return json.loads(b[20:20 + n]), b[20 + n:]


def patch_glb(path):
    """Material flags the exporter guesses at are set here outright."""
    j, rest = read_glb(path)
    for m in j["materials"]:
        k = m["name"]; m.pop("alphaCutoff", None); m["alphaMode"] = {DEC: "MASK", GLASS: "BLEND"}.get(k, "OPAQUE"); m["doubleSided"] = k in (DEC, GLASS)
        if k == DEC: m["alphaCutoff"] = .45
        pbr = m.setdefault("pbrMetallicRoughness", {}); pbr.pop("baseColorFactor", None)
        if k == GLASS: pbr.update(baseColorFactor=[.045, .060, .066, .32], metallicFactor=0.0, roughnessFactor=.05)
    s = json.dumps(j, separators=(",", ":")).encode(); s += b" " * (-len(s) % 4)
    path.write_bytes(struct.pack("<4sII", b"glTF", 2, 20 + len(s) + len(rest)) + struct.pack("<I4s", len(s), b"JSON") + s + rest)


def png_stats(data, i):
    """(width, height, peak RGB, mean RGB) of an embedded PNG, decoded by Blender from a disk copy."""
    p = TMP / f"check_{i}.png"; p.write_bytes(data); im = bpy.data.images.load(str(p)); im.colorspace_settings.name = "Non-Color"; px = np.empty(len(im.pixels), np.float32); im.pixels.foreach_get(px)
    rgb = px.reshape(-1, im.channels)[:, :3] * 255; out = (*im.size, float(rgb.max()), float(rgb.mean())); bpy.data.images.remove(im)
    return out


def verify_glb(path):
    """Everything here is measured on the exported file."""
    j, rest = read_glb(path); blob = rest[8:]; tris, box, surf = 0, {}, 0
    for node in j["nodes"]:
        if "mesh" not in node: continue
        assert not any(k in node for k in ("translation", "rotation", "scale", "matrix")), f"{node['name']} is not at the origin"
        lo, hi = np.full(3, 1e9), np.full(3, -1e9)
        for p in j["meshes"][node["mesh"]]["primitives"]:
            a = j["accessors"][p["attributes"]["POSITION"]]; lo, hi = np.minimum(lo, a["min"]), np.maximum(hi, a["max"]); tris += j["accessors"][p["indices"]]["count"] // 3; surf += 1; assert "COLOR_0" in p["attributes"] and "TEXCOORD_0" in p["attributes"], node["name"]
        box[node["name"]] = (lo, hi)
    print(f"\n  {path.name}: {path.stat().st_size / 1e6:.1f} MB, {tris:,} tris, {len(box)} meshes, {surf} surfaces, {len(j['materials'])} materials")
    assert MIN_TRIS <= tris <= MAX_TRIS, tris
    check_bounds(box)
    names = [n["name"] for n in j["nodes"]]; root = next(n for n in j["nodes"] if n["name"] == "PowellsBlock_Markers"); assert len(root["children"]) == len(MARK), "markers lost"; check_markers(names); print("    markers", len(MARK), marker_counts())
    mats = {m["name"]: m for m in j["materials"]}; assert set(mats) == set(MATERIALS), set(mats); assert mats[GLASS]["alphaMode"] == "BLEND" and abs(mats[GLASS]["pbrMetallicRoughness"]["baseColorFactor"][3] - .32) < 1e-6; assert "emissiveTexture" in mats[I] and "emissiveTexture" in mats[E]
    assert len(j["images"]) >= 11, "textures missing"
    for i, im in enumerate(j["images"]):
        v = j["bufferViews"][im["bufferView"]]; o = v.get("byteOffset", 0); data = blob[o:o + v["byteLength"]]; assert data[:4] == b"\x89PNG", im["name"]; w, h, peak, mean = png_stats(data, i)
        print(f"    PNG {im.get('name', i)!s:26s} {w}x{h}  max {peak:5.1f}  mean {mean:5.1f}  {len(data) / 1e6:.2f} MB"); assert (w, h) == (N, N) and peak >= 100 and mean > 2.0, im.get("name")


VIEWS = (   # name, camera, target, lens (Godot world metres)
    ("south_powells_hero", (-236.0, 51.55, -152.4), (-236.0, 52.05, -168.6), 34), ("sw_full_block", (-284.0, 62.0, -104.0), (-238.5, 52.0, -170.0), 37),
    ("se_meadow_2ndst", (-205.5, 51.7, -155.6), (-219.2, 51.75, -168.6), 27), ("closeup_powells_books", (-239.4, 51.15, -162.4), (-235.7, 51.85, -169.4), 23))


def render(folder):
    """Re-imports the exported GLB into an empty file, renders four 1024 x 768 Cycles views, and tiles them on a 1024 x 768 sheet."""
    folder.mkdir(parents=True, exist_ok=True); bpy.ops.wm.read_factory_settings(use_empty=True); bpy.ops.import_scene.gltf(filepath=str(OUT)); sc = bpy.context.scene; g2b = lambda p: Vector((p[0], -p[2], p[1]))
    for m in bpy.data.materials:                      # importer versions differ on COLOR_0; Cycles also ignores culling, the game does not
        nt = m.node_tree; bs = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None) if nt else None
        if bs is None: continue
        L = nt.links.new
        if m.name in MATERIALS and m.name != GLASS and not any(n.type == "VERTEX_COLOR" or (n.type == "ATTRIBUTE" and "ol" in n.attribute_name) for n in nt.nodes) and bs.inputs["Base Color"].links:
            src = bs.inputs["Base Color"].links[0].from_socket; layer = next(a.color_attributes[0].name for a in bpy.data.meshes if len(a.color_attributes)); vc = nt.nodes.new("ShaderNodeVertexColor"); vc.layer_name = layer
            mx = nt.nodes.new("ShaderNodeMix"); mx.data_type = "RGBA"; mx.blend_type = "MULTIPLY"; mx.inputs[0].default_value = 1.0; L(src, mx.inputs[6]); L(vc.outputs["Color"], mx.inputs[7]); L(mx.outputs[2], bs.inputs["Base Color"])
        out = next((n for n in nt.nodes if n.type == "OUTPUT_MATERIAL"), None)
        if m.use_backface_culling and out and out.inputs["Surface"].links:
            mx, tr, geo = nt.nodes.new("ShaderNodeMixShader"), nt.nodes.new("ShaderNodeBsdfTransparent"), nt.nodes.new("ShaderNodeNewGeometry"); src = out.inputs["Surface"].links[0].from_socket; L(geo.outputs["Backfacing"], mx.inputs[0]); L(src, mx.inputs[1]); L(tr.outputs[0], mx.inputs[2]); L(mx.outputs[0], out.inputs["Surface"])
    sc.render.engine = "CYCLES"; sc.cycles.samples, sc.cycles.use_denoising = 48, True; sc.cycles.transparent_max_bounces = 24; sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 1024, 768, 100
    sc.render.image_settings.file_format = "PNG"; sc.view_settings.view_transform = "Standard"
    world = bpy.data.worlds.new("sky"); sc.world = world; world.use_nodes = True; bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND"); bg.inputs[0].default_value, bg.inputs[1].default_value = (.60, .72, .88, 1), .75
    sun = bpy.data.lights.new("sun", "SUN"); sun.energy, sun.angle, sun.color = 3.0, .02, (1, .94, .84); so = bpy.data.objects.new("sun", sun); sc.collection.objects.link(so); so.rotation_euler = (g2b((-236, 49, -170)) - g2b((-262, 82, -128))).to_track_quat("-Z", "Y").to_euler()

    def ground(name, zs, lift, col):                  # stand-in walk and road on the DEM, for the picture only
        xs = np.linspace(-330, -150, 46); v = [(x, -z, dem(x, z) + lift) for z in zs for x in xs]; k = len(xs); f = [(j * k + i, j * k + i + 1, (j + 1) * k + i + 1, (j + 1) * k + i) for j in range(len(zs) - 1) for i in range(k - 1)]; me = bpy.data.meshes.new(name); me.from_pydata(v, [], f)
        m = bpy.data.materials.new(name); m.use_nodes = True; p = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"); p.inputs["Base Color"].default_value, p.inputs["Roughness"].default_value = (*col, 1), .9; me.materials.append(m); sc.collection.objects.link(bpy.data.objects.new(name, me))
    ground("walk", np.linspace(-240, KERB_Z, 16), WALK - .025, (.42, .41, .38)); ground("road", np.linspace(KERB_Z, -110, 10), .08, (.075, .077, .082))
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam")); sc.collection.objects.link(cam); sc.camera = cam; sheet = np.ones((768, 1024, 4), np.float32)
    for i, (name, pos, at, lens) in enumerate(VIEWS):
        cam.location = g2b(pos); cam.rotation_euler = (g2b(at) - g2b(pos)).to_track_quat("-Z", "Y").to_euler(); cam.data.lens, cam.data.clip_start, cam.data.clip_end = lens, .05, 400; path = folder / f"{name}.png"; sc.render.filepath = str(path); bpy.ops.render.render(write_still=True)
        im = bpy.data.images.load(str(path)); px = np.empty(len(im.pixels), np.float32); im.pixels.foreach_get(px); px = px.reshape(768, 1024, im.channels)[..., :3]; y = 384 if i < 2 else 0       # Blender stores rows bottom up
        sheet[y:y + 384, (i % 2) * 512:(i % 2) * 512 + 512, :3] = px.reshape(384, 2, 512, 2, 3).mean((1, 3)); bpy.data.images.remove(im)
    im = bpy.data.images.new("sheet", 1024, 768, alpha=False); im.pixels.foreach_set(sheet.ravel()); im.update(); im.filepath_raw, im.file_format = str(folder / "sheet.png"), "PNG"; im.save(); print(f"  inspection sheet: {folder / 'sheet.png'}")


def report():
    by, total = tri_count()
    for o in sorted(by): print(f"    {o:24s} {sum(by[o].values()):6d}   " + "  ".join(f"{m[3:]} {n}" for m, n in sorted(by[o].items())))
    print(f"    total {total:,} tris"); return total


def dry_run():
    build_geometry(); total = report(); assert MIN_TRIS <= total <= MAX_TRIS, total; box = {}
    for (o, m), b in BUCKETS.items():
        v = np.array(b.v); assert np.isfinite(v).all() and np.isfinite(np.array(b.uv)).all(), (o, m); lo, hi = box.get(o, (np.full(3, 1e9), np.full(3, -1e9))); box[o] = (np.minimum(lo, v.min(0)), np.maximum(hi, v.max(0)))
        t = np.array([(f[0], f[i], f[i + 1]) for f in b.f for i in range(1, len(f) - 1)]); area = np.linalg.norm(np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]]), axis=1) / 2
        assert area.min() > 1e-7, f"{int((area <= 1e-7).sum())} degenerate triangles in {(o, m)}"
    check_bounds(box); check_markers([m[0] for m in MARK]); print(f"    0 degenerate, markers {len(MARK)} " + " ".join(f"{k} {v}" for k, v in marker_counts().items()))
    for k, v in {**ATLAS, **dict(zip(("painted", "bare", "brick_n", "brick_orm"), tex_brick())), **dict(zip(("plaster", "plaster_n", "plaster_orm"), tex_plaster()))}.items(): print(f"    {k:12s} {v.shape[1]}x{v.shape[0]}  max {v[..., :3].max() * 255:.0f}  mean {v[..., :3].mean() * 255:.1f}"); assert v.shape[:2] == (N, N) and np.isfinite(v).all() and v[..., :3].max() * 255 >= 100
    print("  dry run passed (no Blender, nothing written)")


def main():
    global TMP
    argv = sys.argv[1:]
    if "--dry-run" in argv: return dry_run()
    if bpy is None: sys.exit("Run this inside Blender, or pass --dry-run")
    folder = None
    if "--render" in argv: k = argv.index("--render") + 1; assert k < len(argv), "--render needs a folder"; folder = Path(argv[k])
    TMP = Path(tempfile.mkdtemp(prefix="v16_powells_", dir="/tmp"))
    try:
        bpy.ops.wm.read_factory_settings(use_empty=True); build_geometry(); report(); to_objects(make_materials()); OUT.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", export_yup=True, export_apply=False, export_image_format="AUTO", export_vertex_color="ACTIVE", export_all_vertex_colors=False, export_animations=False, export_cameras=False, export_lights=False)
        patch_glb(OUT); verify_glb(OUT)
        if folder: render(folder)
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
    print("\n  v16_hero_powells_block.glb verified")


if __name__ == "__main__":
    main()
