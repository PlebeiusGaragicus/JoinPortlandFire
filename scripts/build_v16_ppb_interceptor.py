"""
V16 PHASE 2 - PORTLAND POLICE BUREAU 2024 FORD POLICE INTERCEPTOR UTILITY (Blender 5.3 + NumPy, self-contained)

Run:
  /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 \
      --python scripts/build_v16_ppb_interceptor.py
      (studio inspection sheet as well:  -- --render /tmp/v16_ppb_sheet)
Geometry and atlas self-check without Blender (any Python with NumPy; writes nothing):
  /Applications/Blender.app/Contents/Resources/5.3/python/bin/python3.13 scripts/build_v16_ppb_interceptor.py --dry-run

Writes ONLY godot_sim/assets_v4/v15_ppb_interceptor.glb (plus the PNGs in the --render folder)

Conventions (Godot space, metres): nose = -Z, up = +Y, driver side = -X, tyres on Y = 0, origin midway between the axles.
Sheet metal is 5.05 x 1.98 m and the lightbar tops out at 1.82 m. As on the real car, the push bumper, the door mirrors
and the antennas stand outside that envelope.

Nodes
  Body            shell, glass, lamps, cabin, wheel wells, calipers
  Push_Bumper     Setina-style PB450L with wrap-around bars
  Cab_Lightbar    Valor-style V bar: tray, feet and clear outer lenses
  Strobe_Red      driver side modules    (bar, grille, push bumper, mirror, rear deck)
  Strobe_Blue     passenger side modules (same places)
  Wheel_FL / FR / RL / RR   origin on the axle. Rolling forward: rotation.x decreases; steering: rotation.y

Everything up to "BLENDER" below is plain NumPy. Meshes are welded, split at creases and given area-weighted normals here,
so Blender only stores and exports them.
"""
import json
import math
import shutil
import struct
import sys
import tempfile
from pathlib import Path

import numpy as np

try:
    import bpy
    from mathutils import Vector
except ImportError:            # --dry-run outside Blender
    bpy = None

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "godot_sim/assets_v4/v15_ppb_interceptor.glb"
PI = math.pi
MIN_TRIS, MAX_TRIS = 11000, 16000
MIN_PEAK = 200
REQUIRED = ("Body", "Push_Bumper", "Cab_Lightbar", "Strobe_Red", "Strobe_Blue", "Wheel_FL", "Wheel_FR", "Wheel_RL", "Wheel_RR")

# --- Dimensions (mirrors VEHICLE_SPECS["ppb_interceptor"] in portland_civic_and_agency_fleet.gd) -------------------
WIDTH, HEIGHT, LENGTH = 1.98, 1.82, 5.05
WHEEL_R, WHEELBASE, TRACK = 0.37, 2.95, 1.68
HL, HW = LENGTH / 2, WIDTH / 2
AXLE_F, AXLE_R, WHEEL_X = -WHEELBASE / 2, WHEELBASE / 2, TRACK / 2
TYRE_HW = 0.1275
ARCH_R, CLAD_R = 0.425, 0.475          # wheel opening, outer edge of the black arch cladding
WELL_X = 0.56                          # inboard wall of the wheel wells
CREASE_DEG = 33.0


def hex3(s):
    return tuple(int(s[i:i + 2], 16) / 255 for i in (1, 3, 5))


def smooth(a, b, x):
    t = np.clip((np.asarray(x, float) - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def lerp(a, b, t):
    return a + (b - a) * t


# =============================================================================
# VECTOR TEXT: a small TrueType outline reader, so lettering is exact and needs no extra modules
# =============================================================================

FONT_DIR = Path("/System/Library/Fonts/Supplemental")
FONT_BLACK, FONT_SANS, FONT_ITALIC = "Arial Black.ttf", "Arial Bold.ttf", "Georgia Bold Italic.ttf"


class Font:
    cache = {}

    def __init__(self, path):
        d = self.d = Path(path).read_bytes()
        tab = {}
        for i in range(struct.unpack_from(">H", d, 4)[0]):
            tag, _, off, _ = struct.unpack_from(">4sIII", d, 12 + 16 * i)
            tab[tag.decode()] = off
        self.units = struct.unpack_from(">H", d, tab["head"] + 18)[0]
        long_loca = struct.unpack_from(">h", d, tab["head"] + 50)[0]
        n = struct.unpack_from(">H", d, tab["maxp"] + 4)[0]
        self.loca = (np.frombuffer(d, ">u4", n + 1, tab["loca"]).astype(int) if long_loca
                     else np.frombuffer(d, ">u2", n + 1, tab["loca"]).astype(int) * 2)
        self.glyf = tab["glyf"]
        nh = struct.unpack_from(">H", d, tab["hhea"] + 34)[0]
        self.adv = np.frombuffer(d, ">u2", nh * 2, tab["hmtx"])[::2].astype(int)
        cmap = tab["cmap"]
        self.map = {}
        for i in range(struct.unpack_from(">H", d, cmap + 2)[0]):
            plat, enc, off = struct.unpack_from(">HHI", d, cmap + 4 + 8 * i)
            p = cmap + off
            if struct.unpack_from(">H", d, p)[0] == 4 and plat in (0, 3):
                sc = struct.unpack_from(">H", d, p + 6)[0] // 2
                end = struct.unpack_from(f">{sc}H", d, p + 14)
                q = p + 16 + 2 * sc
                start = struct.unpack_from(f">{sc}H", d, q)
                delta = struct.unpack_from(f">{sc}H", d, q + 2 * sc)
                ro = struct.unpack_from(f">{sc}H", d, q + 4 * sc)
                for c in range(32, 127):
                    for k in range(sc):
                        if start[k] <= c <= end[k]:
                            g = c if ro[k] == 0 else struct.unpack_from(">H", d, q + 4 * sc + 2 * k + ro[k] + 2 * (c - start[k]))[0]
                            self.map[chr(c)] = (g + delta[k]) & 0xFFFF if g else 0
                            break
                break

    @classmethod
    def get(cls, name):
        if name not in cls.cache:
            for cand in (name, FONT_SANS, "Arial.ttf"):
                if (FONT_DIR / cand).exists():
                    cls.cache[name] = cls(FONT_DIR / cand)
                    break
            else:
                raise FileNotFoundError(f"no usable font for {name} in {FONT_DIR}")
        return cls.cache[name]

    def contours(self, g):
        if self.loca[g] == self.loca[g + 1]:
            return []
        d, p = self.d, self.glyf + int(self.loca[g])
        nc = struct.unpack_from(">h", d, p)[0]
        p += 10
        if nc < 0:                                                       # composite glyph: offsets only, which is all ASCII needs
            out = []
            while True:
                flags, sub = struct.unpack_from(">HH", d, p)
                dx, dy = struct.unpack_from(">hh" if flags & 1 else ">bb", d, p + 4)
                p += 8 if flags & 1 else 6
                p += 2 if flags & 8 else 4 if flags & 0x40 else 8 if flags & 0x80 else 0
                out += [c + (dx, dy) for c in self.contours(sub)]
                if not flags & 0x20:
                    return out
        ends = struct.unpack_from(f">{nc}H", d, p)
        p += 2 * nc
        p += 2 + struct.unpack_from(">H", d, p)[0]
        n, fl = ends[-1] + 1, []
        while len(fl) < n:
            f = d[p]
            p += 1
            fl.append(f)
            if f & 8:
                fl += [f] * d[p]
                p += 1
        xy = []
        for short, same in ((2, 16), (4, 32)):
            v, out = 0, []
            for f in fl:
                if f & short:
                    v += d[p] if f & same else -d[p]
                    p += 1
                elif not f & same:
                    v += struct.unpack_from(">h", d, p)[0]
                    p += 2
                out.append(v)
            xy.append(out)
        pts, res, s = np.array(xy, float).T, [], 0
        for e in ends:
            q, on = pts[s:e + 1], [f & 1 for f in fl[s:e + 1]]
            s, full = e + 1, []
            for i in range(len(q)):                                      # make the implied on-curve points explicit
                full.append((q[i], on[i]))
                j = (i + 1) % len(q)
                if not on[i] and not on[j]:
                    full.append(((q[i] + q[j]) / 2, 1))
            k0 = next(i for i, f in enumerate(full) if f[1])
            full = full[k0:] + full[:k0] + [full[k0]]
            line, i = [full[0][0]], 1
            while i < len(full):
                if full[i][1]:
                    line.append(full[i][0])
                    i += 1
                else:
                    a, b, c = line[-1], full[i][0], full[i + 1][0]
                    line += [(1 - t) ** 2 * a + 2 * t * (1 - t) * b + t * t * c for t in (0.2, 0.4, 0.6, 0.8, 1.0)]
                    i += 2
            res.append(np.array(line))
        return res

    def outline(self, s, track=0.0):
        x, out = 0.0, []
        for ch in s:
            g = self.map.get(ch, 0)
            out += [c + (x, 0) for c in self.contours(g)]
            x += self.adv[min(g, len(self.adv) - 1)] + track * self.units
        return out


def text_mask(shape, s, cx, cy, width=None, height=None, font=FONT_SANS, k=4, track=0.0):
    """Coverage mask (0..1) of a line of text centred on pixel (cx, cy), fitted into width and/or height."""
    cs = Font.get(font).outline(s, track)
    allp = np.concatenate(cs)
    lo, hi = allp.min(0), allp.max(0)
    sc = min(width / (hi[0] - lo[0]) if width else 1e9, height / (hi[1] - lo[1]) if height else 1e9)
    H, W = shape[0] * k, shape[1] * k
    wind = np.zeros((H, W + 1), np.int16)
    mid = (lo + hi) / 2
    for c in cs:
        q = np.stack(((cx + (c[:, 0] - mid[0]) * sc) * k, (cy - (c[:, 1] - mid[1]) * sc) * k), 1)
        for (x0, y0), (x1, y1) in zip(q[:-1], q[1:]):
            if y0 == y1:
                continue
            d = 1 if y1 > y0 else -1
            a, b = sorted((y0, y1))
            rows = np.arange(max(0, math.ceil(a - 0.5)), min(H, math.ceil(b - 0.5)))
            if len(rows):
                xs = x0 + (rows + 0.5 - y0) * (x1 - x0) / (y1 - y0)
                np.add.at(wind, (rows, np.clip(np.ceil(xs - 0.5), 0, W).astype(int)), d)
    return (np.cumsum(wind, 1)[:, :W] != 0).reshape(shape[0], k, shape[1], k).mean((1, 3))


# =============================================================================
# ATLAS: 2048 x 2048 albedo, normal (from a painted height map) and ORM
# =============================================================================

N = 2048
BLACK = hex3("#0B0C0F")                # gloss obsidian
WHITE = hex3("#F4F6F8")
ROSE, ROSE_DARK, LEAF = hex3("#D3122A"), hex3("#6E0716"), hex3("#2F7D3A")
YELLOW_GREEN, REFLECT_RED = hex3("#E2F23A"), hex3("#C81424")

# name: (colour, roughness, metallic, material). 16 cells of 64 px per row
SWATCH = {
    "paint": (BLACK, 0.16, 0.0, "Paint"), "clad": (hex3("#1B1D1F"), 0.62, 0.0, "Atlas"), "trim": (hex3("#08090A"), 0.12, 0.0, "Atlas"),
    "rubber": (hex3("#191A1B"), 0.86, 0.0, "Atlas"), "chrome": (hex3("#DDE1E6"), 0.09, 1.0, "Atlas"), "steel": (hex3("#A3A7AB"), 0.34, 0.9, "Atlas"),
    "cast": (hex3("#5B5E61"), 0.55, 0.8, "Atlas"), "powder": (hex3("#17181A"), 0.42, 0.25, "Atlas"), "liner": (hex3("#0F1011"), 0.92, 0.0, "Atlas"),
    "rim": (hex3("#1E2023"), 0.34, 0.35, "Atlas"), "under": (hex3("#141516"), 0.88, 0.0, "Atlas"), "headliner": (hex3("#8E8C86"), 0.92, 0.0, "Atlas"),
    "dash": (hex3("#26282B"), 0.66, 0.0, "Atlas"), "dashlow": (hex3("#34373B"), 0.72, 0.0, "Atlas"), "carpet": (hex3("#1F2022"), 0.96, 0.0, "Atlas"),
    "caliper": (hex3("#7E8488"), 0.42, 0.6, "Atlas"),
    "bench": (hex3("#54585C"), 0.48, 0.0, "Atlas"), "mesh": (hex3("#77797C"), 0.40, 0.75, "Atlas"), "card": (hex3("#2B2D30"), 0.76, 0.0, "Atlas"),
    "pc": (hex3("#2C2E30"), 0.50, 0.1, "Atlas"), "case": (hex3("#3A4A2E"), 0.60, 0.0, "Atlas"), "belt": (hex3("#C4551A"), 0.80, 0.0, "Atlas"),
    "mirror": (hex3("#C9D3DC"), 0.03, 1.0, "Atlas"), "badge": (hex3("#12397E"), 0.18, 0.2, "Atlas"), "reflector": (hex3("#C2C6CA"), 0.14, 0.9, "Atlas"),
    "tray": (hex3("#101113"), 0.38, 0.1, "Atlas"), "white": (WHITE, 0.30, 0.0, "Atlas"), "gun": (hex3("#121315"), 0.36, 0.5, "Atlas"),
    "seatside": (hex3("#232427"), 0.78, 0.0, "Atlas"), "redrefl": (hex3("#8A0B12"), 0.16, 0.0, "Atlas"), "brushed": (hex3("#C4C7CA"), 0.24, 1.0, "Atlas"),
    "label": (hex3("#D9B21F"), 0.5, 0.0, "Atlas"),
    "drl": (hex3("#F5F9FF"), 0.20, 0.0, "Emissive"), "beam": (hex3("#DCE8FF"), 0.15, 0.0, "Emissive"), "tail": (hex3("#C40A12"), 0.16, 0.0, "Emissive"),
    "amber": (hex3("#FF8A10"), 0.2, 0.0, "Emissive"), "reverse": (hex3("#B9BEC4"), 0.14, 0.0, "Atlas"), "chmsl": (hex3("#8E0A10"), 0.16, 0.0, "Emissive"),
}
# Side livery: 512 px per metre. Four pieces of 2.0 m x 0.84 m: left front / left rear / right rear / right front
LIV_PX, LIV_H = 512, 430
LIV_Z, LIV_Y0, LIV_Y1 = 0.04, 0.42, 0.42 + 430 / 512       # z of the cut under the B pillar, height range
REGION = {   # name: (x, y, w, h)
    "rear": (1024, 192, 768, 256), "hexgrille": (1792, 192, 256, 256), "chevron": (1024, 448, 1024, 96),
    "sidewall": (1024, 544, 384, 384), "tread": (1408, 544, 128, 384), "screen": (1792, 544, 256, 160), "cluster": (1792, 704, 256, 96),
    "plate": (1536, 544, 256, 128), "keys": (1536, 672, 256, 128), "switches": (1536, 800, 256, 128), "nav": (1792, 800, 256, 128),
    "rotor": (1024, 928, 256, 256), "fabric": (1280, 928, 256, 256), "louvre": (1536, 928, 256, 256), "lamp": (1792, 928, 256, 256),
    "roofno": (1024, 1184, 512, 256), "police": (1536, 1184, 512, 128), "k9tail": (1536, 1312, 256, 128), "lightcell": (1792, 1312, 256, 128),
}
REAR_X, REAR_Y0, REAR_Y1 = 0.75, 0.64, 1.14                  # planar range of the lettering on the liftgate


class Canvas:
    """A window of the atlas: albedo, height (px), roughness and metallic."""

    def __init__(self, at, x, y, w, h):
        s = (slice(y, y + h), slice(x, x + w))
        self.a, self.h, self.ro, self.me = at["a"][s], at["h"][s], at["ro"][s], at["me"][s]
        self.w, self.hh = w, h
        self.y, self.x = np.mgrid[0:h, 0:w] + 0.5

    def fill(self, col, ro, me=0.0):
        self.a[:], self.ro[:], self.me[:] = col, ro, me

    def mix(self, col, m, ro=None, me=None, dh=0.0):
        m = np.clip(m, 0, 1)
        self.a += (np.array(col) - self.a) * m[..., None]
        if ro is not None:
            self.ro += (ro - self.ro) * m
        if me is not None:
            self.me += (me - self.me) * m
        if dh:
            self.h += dh * m

    def text(self, s, cx, cy, col, width=None, height=None, font=FONT_SANS, ro=None, track=0.0):
        self.mix(col, text_mask(self.a.shape[:2], s, cx, cy, width, height, font, track=track), ro)


def seg_dist(x, y, pts):
    d = np.full(x.shape, 1e9)
    for (x0, y0), (x1, y1) in zip(pts[:-1], pts[1:]):
        dx, dy = x1 - x0, y1 - y0
        t = np.clip(((x - x0) * dx + (y - y0) * dy) / max(dx * dx + dy * dy, 1e-12), 0, 1)
        d = np.minimum(d, np.hypot(x - x0 - t * dx, y - y0 - t * dy))
    return d


def paint_rose(c, cx, cy, r):
    """Portland Rose: a red bloom of spiralled petals with two leaves, inside a white ring."""
    k = 4
    x0, x1, y0, y1 = int(cx - r - 3), int(cx + r + 3), int(cy - r - 3), int(cy + r + 3)
    h, w = y1 - y0, x1 - x0
    y, x = (np.mgrid[0:h * k, 0:w * k] + 0.5) / k
    x, y = (x + x0 - cx) / r, (y + y0 - cy) / r
    d, img = np.hypot(x, y), np.zeros((h * k, w * k, 3)) + BLACK
    img[d < 1.0] = WHITE
    img[d < 0.93] = BLACK
    for s in (-1, 1):                                                                # leaves
        for a in (38, 78):
            t = math.radians(a)
            u, v = x * s * math.cos(t) + y * math.sin(t), -x * s * math.sin(t) + y * math.cos(t)
            leaf = (np.abs(v) < 0.17 * np.sin(np.clip(u / 0.88, 0, 1) * PI) ** 0.7) & (u > 0) & (u < 0.88)
            img[leaf] = LEAF
            img[leaf & (np.abs(v) < 0.014)] = WHITE
    for rad, size, n, ph, tone in ((0.46, 0.33, 7, 0.0, 0.80), (0.36, 0.29, 6, 0.5, 0.92), (0.24, 0.24, 5, 0.2, 1.0), (0.12, 0.18, 4, 0.6, 1.10), (0.0, 0.12, 1, 0, 1.2)):
        for i in range(n):
            a = ph + 2 * PI * i / n
            e = np.hypot(x - rad * math.cos(a), y + 0.08 - rad * math.sin(a)) / size
            m, edge = e < 1, e > 0.86
            img[m] = np.clip(np.array(ROSE) * (tone * (0.78 + 0.30 * e[m]))[:, None], 0, 1)
            img[m & edge] = ROSE_DARK
    sm = img.reshape(h, k, w, k, 3).mean((1, 3))
    cov = (d < 1.0).reshape(h, k, w, k).mean((1, 3))[..., None]
    t = c.a[y0:y1, x0:x1]
    t += (sm - t) * cov
    c.ro[y0:y1, x0:x1] += (0.32 - c.ro[y0:y1, x0:x1]) * cov[..., 0]


def paint_side(at, left):
    """One full side as 2048 x 430 (nose on the left for the driver side), then cut into the two stacked pieces."""
    full = {"a": np.zeros((LIV_H, 2048, 3)), "h": np.zeros((LIV_H, 2048)), "ro": np.zeros((LIV_H, 2048)), "me": np.zeros((LIV_H, 2048))}
    c = Canvas(full, 0, 0, 2048, LIV_H)
    c.fill(BLACK, 0.16)
    sg = 1 if left else -1

    def px(z):
        return 1024 + sg * (z - LIV_Z) * LIV_PX

    def py(y):
        return (LIV_Y1 - y) * LIV_PX
    z, y = LIV_Z + sg * (c.x - 1024) / LIV_PX, LIV_Y1 - c.y / LIV_PX
    vinyl = 0.32
    for y0, t, col in ((0.548, 0.016, WHITE), (0.530, 0.007, ROSE)):                  # side markings
        ends = smooth(-1.02, -0.90, z + (y - 0.54)) * smooth(1.00, 0.94, z)
        c.mix(col, np.clip((t / 2 - np.abs(y - y0)) * LIV_PX + 0.5, 0, 1) * (ends > 0.02) * np.clip(ends * 3, 0, 1), vinyl)
    c.text("PORTLAND POLICE", px(0.205), py(0.765), WHITE, 1.54 * LIV_PX, 0.150 * LIV_PX, FONT_BLACK, vinyl, 0.01)
    c.text("Sworn to protect. Dedicated to serve.", px(-0.02), py(0.625), WHITE, 1.06 * LIV_PX, None, FONT_ITALIC, vinyl)
    paint_rose(c, px(-0.735), py(0.765), 0.118 * LIV_PX)
    c.text("911", px(1.47), py(1.005), WHITE, None, 0.088 * LIV_PX, FONT_BLACK, vinyl, 0.03)
    c.text("CENTRAL", px(1.47), py(0.912), WHITE, None, 0.036 * LIV_PX, FONT_SANS, vinyl, 0.08)
    c.text("911", px(-1.47), py(0.955), WHITE, None, 0.060 * LIV_PX, FONT_BLACK, vinyl, 0.03)
    # Shut lines: dark groove in the height map with a fine lit lip
    arch = [(1.475 - 0.535 * math.cos(t), 0.37 + 0.535 * math.sin(t)) for t in np.linspace(0.18, 0.86, 8)]
    seams = [[(-0.915, 0.462), (-0.920, 0.80), (-0.935, 1.0), (-0.945, 1.20)], [(0.04, 0.462), (0.04, 1.26)], [(-0.915, 0.462), (arch[0][0], 0.462)],
             arch + [(1.06, 0.92), (1.02, 1.26)]]
    for s in seams:
        d = seg_dist(z, y, s) * LIV_PX
        c.mix((0.045, 0.047, 0.052), np.clip(2.0 - d, 0, 1), 0.38)
        c.mix((0.0, 0.0, 0.0), np.clip(1.5 - d, 0, 1), 0.95, None, -2.6)
    for zc in (-0.12, 0.86):                                                         # scooped pockets behind the door handles
        e = np.hypot((z - zc) / 0.085, (y - 1.012) / 0.036)
        c.h -= 9.0 * smooth(1.0, 0.35, e)
    if left:                                                                         # fuel door
        q = np.maximum(np.abs(z - 1.83), np.abs(y - 1.03)) + 0.10 * np.maximum(0, np.hypot(z - 1.83, y - 1.03) - 0.075)
        d = np.abs(q - 0.070) * LIV_PX
        c.mix((0, 0, 0), np.clip(1.6 - d, 0, 1), 0.9, None, -2.2)
    top = 0 if left else 2
    for half in (0, 1):
        oy = (top + half) * LIV_H
        for k in at:
            at[k][oy:oy + LIV_H, :1024] = full[k][:, half * 1024:(half + 1) * 1024]


def build_atlas():
    at = {"a": np.zeros((N, N, 3)) + BLACK, "h": np.zeros((N, N)), "ro": np.full((N, N), 0.5), "me": np.zeros((N, N))}
    for i, (col, ro, me, _) in enumerate(SWATCH.values()):
        Canvas(at, 1024 + (i % 16) * 64, (i // 16) * 64, 64, 64).fill(col, ro, me)
    paint_side(at, True)
    paint_side(at, False)
    R = {k: Canvas(at, *v) for k, v in REGION.items()}
    rng = np.random.default_rng(911)

    c = R["rear"]                                                                    # liftgate lettering
    c.fill(BLACK, 0.16)

    def rx(x):
        return (x + REAR_X) / (2 * REAR_X) * c.w

    def ry(y):
        return (REAR_Y1 - y) / (REAR_Y1 - REAR_Y0) * c.hh
    c.text("PORTLAND POLICE", rx(0), ry(1.005), WHITE, 1.02 * 512, 0.095 * 512, FONT_BLACK, 0.32, 0.01)
    c.text("911", rx(-0.40), ry(0.80), WHITE, None, 0.090 * 512, FONT_BLACK, 0.32, 0.03)
    c.text("EMERGENCY", rx(0.40), ry(0.832), WHITE, 0.30 * 512, None, FONT_SANS, 0.32)
    c.text("DIAL 9-1-1", rx(0.40), ry(0.775), WHITE, 0.30 * 512, None, FONT_BLACK, 0.32)

    c = R["hexgrille"]                                                               # honeycomb, exactly periodic in the 256 px tile
    c.fill((0.012, 0.012, 0.013), 0.8)
    best, second = np.full(c.x.shape, 1e9), np.full(c.x.shape, 1e9)
    px_, py_ = 256 / 6, 256 / 7 / 1.0
    for i in range(-1, 8):
        for j in range(-1, 9):
            d = np.hypot(c.x - (i + 0.5 * (j % 2)) * px_, c.y - j * py_)
            second = np.where(d < best, best, np.minimum(second, d))
            best = np.minimum(best, d)
    c.mix((0.085, 0.088, 0.092), smooth(7.0, 4.0, second - best), 0.35, None, 7.0)

    c = R["chevron"]                                                                 # reflective rear strip, sloping away from the centre
    idx = np.floor((c.y * 1.0 + np.abs(c.x - c.w / 2)) / 46) % 2
    c.fill(REFLECT_RED, 0.28)
    c.mix(YELLOW_GREEN, idx)
    c.a *= (0.94 + 0.06 * (((c.x + c.y) % 8 < 1) | ((c.x - c.y) % 8 < 1)))[..., None]

    c = R["sidewall"]                                                                # polar: centre of the tile = axle
    c.fill(hex3("#1C1D1E"), 0.84)
    u, v = (c.x - c.w / 2) / (c.w / 2 - 2), (c.y - c.hh / 2) / (c.hh / 2 - 2)
    r, th = np.hypot(u, v), np.arctan2(u, -v)
    c.h += 1.6 * smooth(0.012, 0.004, np.abs(r - 0.725)) + 1.6 * smooth(0.012, 0.004, np.abs(r - 0.93))
    c.h += 1.3 * ((np.sin(th * 90) > 0) & (r > 0.935))
    strip = Canvas({"a": np.zeros((40, 1200, 3)), "h": np.zeros((40, 1200)), "ro": np.zeros((40, 1200)), "me": np.zeros((40, 1200))}, 0, 0, 1200, 40)
    for cx, s in ((300, "PURSUIT  A/S"), (900, "P255/60R18  108V")):
        strip.text(s, cx, 20, (1, 1, 1), 330, 26, FONT_BLACK)
    rr = np.clip((0.890 - r) / 0.125 * 40, 0, 39.9)
    band = strip.a[rr.astype(int), ((th / (2 * PI) % 1.0) * 1199).astype(int), 0] * ((r > 0.765) & (r < 0.890))
    c.mix(hex3("#3A3C3E"), band * 0.85, 0.7, None, 2.0)

    c = R["tread"]                                                                   # across = tyre width, down = one of 10 repeats
    c.fill(hex3("#202122"), 0.88)
    groove = np.zeros(c.x.shape)
    for gx in (26, 50, 78, 102):
        groove = np.maximum(groove, smooth(4.5, 3.0, np.abs(c.x - gx)))
    out = (c.x < 26) | (c.x > 102)
    sipe = np.where(out, np.abs((c.y + 0.2 * np.abs(c.x - 64)) % 24 - 12) < 2.2, np.abs((c.y + 0.7 * np.abs(c.x - 64)) % 16 - 8) < 1.2)
    groove = np.maximum(groove, sipe * 0.85)
    c.mix((0.035, 0.035, 0.036), groove, 0.95, None, -5.0)

    def lcd(key, bg):
        R[key].fill(bg, 0.2)
        return R[key]
    c = lcd("screen", (0.02, 0.05, 0.10))                                            # dispatch software on the MDC
    c.mix((0.05, 0.19, 0.36), c.y < 20)
    c.text("PPB MOBILE  CAD  911", 92, 10, (0.95, 0.97, 1), 164, 9)
    c.mix((0.78, 0.82, 0.84), (c.x > 128) & (c.y > 26) & (c.y < 134))                # map
    for a, b in ((0.3, 150), (0.3, 190), (0.3, 226)):
        c.mix((1, 1, 1), (np.abs(c.x - b - a * (c.y - 80)) < 2.5) & (c.x > 128) & (c.y > 26) & (c.y < 134))
    for b in (48, 78, 110):
        c.mix((1, 1, 1), (np.abs(c.y - b) < 2.5) & (c.x > 128))
    c.mix((0.25, 0.50, 0.85), (c.x > 128) & (np.abs(c.x - 150 - 8 * np.sin(c.y / 20)) < 7) & (c.y > 26) & (c.y < 134))
    c.mix((0.9, 0.1, 0.1), np.hypot(c.x - 204, c.y - 78) < 6)
    for i, col in enumerate(((0.9, 0.25, 0.2), (0.95, 0.75, 0.2), (0.3, 0.8, 0.4), (0.3, 0.8, 0.4), (0.5, 0.6, 0.7), (0.5, 0.6, 0.7))):
        y = 34 + i * 18
        c.mix(col, (c.x > 6) & (c.x < 14) & (np.abs(c.y - y) < 5))
        c.mix((0.55, 0.66, 0.78), (c.x > 20) & (c.x < 20 + 60 + 11 * ((i * 7) % 5)) & (np.abs(c.y - y) < 2.2))
    for i in range(6):
        c.mix((0.10, 0.32, 0.55), (np.abs(c.x - 22 - i * 42) < 18) & (np.abs(c.y - 148) < 7))

    c = lcd("cluster", (0.008, 0.010, 0.014))
    for cx, s in ((52, "35"), (204, "2")):
        d = np.hypot(c.x - cx, c.y - 50)
        ang = np.arctan2(c.y - 50, c.x - cx)
        c.mix((0.35, 0.65, 0.95), np.abs(d - 40) < 1.3)
        c.mix((0.9, 0.95, 1), (np.abs(d - 35) < 3) & (np.abs((ang * 12 / PI) % 1 - 0.5) > 0.38))
        c.text(s, cx, 50, (0.95, 0.97, 1), None, 20)
    c.text("PURSUIT", 128, 30, (0.95, 0.35, 0.2), 50)
    c.text("N  46 F", 128, 62, (0.6, 0.8, 0.95), 42)

    c = lcd("nav", (0.03, 0.035, 0.05))
    c.mix((0.06, 0.16, 0.30), (c.x < 120) & (c.y > 18))
    c.text("SYNC", 60, 40, (0.9, 0.95, 1), 50)
    for i in range(3):
        for j in range(2):
            c.mix((0.12 + 0.1 * i, 0.30, 0.45 + 0.1 * j), (np.abs(c.x - 146 - i * 40) < 16) & (np.abs(c.y - 46 - j * 46) < 19))

    c = R["plate"]                                                                   # Oregon publicly owned plate
    c.fill((0.74, 0.84, 0.91), 0.34)
    ridge = c.hh * (0.62 - 0.10 * np.abs(np.sin(c.x / c.w * 9)) - 0.10 * np.exp(-((c.x / c.w - 0.5) / 0.16) ** 2))
    c.mix((0.56, 0.71, 0.82), c.y > ridge)
    c.mix((0.24, 0.50, 0.34), 0.55 * ((np.abs(c.x - 128) < (c.y - 26) * 0.24) & (c.y > 26) & (c.y < 106)))
    navy = (0.03, 0.07, 0.20)
    c.text("OREGON", 128, 17, navy, 92, 17)
    c.text("E 291142", 128, 68, navy, 220, 54)
    c.text("E-PLATE  PUBLICLY OWNED", 128, 115, navy, 150, 10)
    for bx in (26, 230):
        c.mix((0.35, 0.35, 0.36), np.hypot(c.x - bx, c.y - 16) < 5)

    c = R["keys"]
    c.fill((0.10, 0.105, 0.11), 0.6)
    key = (c.x % 19.7 > 2.5) & (c.y % 17 > 2.5) & (c.y < 86)
    c.mix((0.045, 0.047, 0.05), key, 0.5, None, 2.0)
    c.mix((0.06, 0.06, 0.065), (np.abs(c.x - 128) < 36) & (np.abs(c.y - 106) < 16), 0.3)
    c.mix((0.55, 0.58, 0.60), key & (np.hypot(c.x % 19.7 - 9, c.y % 17 - 8) < 1.8))

    c = R["switches"]                                                                # siren and radio control heads
    c.fill((0.07, 0.072, 0.075), 0.55)
    for i in range(7):
        for j in range(2):
            m = (np.abs(c.x - 22 - i * 35) < 13) & (np.abs(c.y - 24 - j * 30) < 10)
            c.mix(((0.75, 0.12, 0.1), (0.15, 0.3, 0.8), (0.7, 0.72, 0.74), (0.8, 0.5, 0.1))[(i + 2 * j) % 4], m, 0.4, None, 3.0)
    c.mix((0.25, 0.75, 0.45), (c.x > 16) & (c.x < 120) & (c.y > 76) & (c.y < 104), 0.2)
    c.text("PPB CENTRAL 1", 68, 90, (0.02, 0.10, 0.05), 90)
    for kx in (150, 196, 234):
        c.mix((0.03, 0.03, 0.03), np.hypot(c.x - kx, c.y - 92) < 15, 0.4, None, 4.0)

    c = R["rotor"]                                                                   # polar
    c.fill(hex3("#8B8E91"), 0.30, 0.9)
    r = np.hypot(c.x - 128, c.y - 128) / 126
    c.a *= (0.90 + 0.10 * np.sin(r * 190))[..., None]
    for i in range(36):
        for k, rad in enumerate((0.56, 0.72, 0.88)):
            a = 2 * PI * (i + 0.33 * k) / 36
            if i % 2 == k % 2:
                c.mix((0.02, 0.02, 0.02), np.hypot(c.x - 128 - 126 * rad * math.cos(a), c.y - 128 - 126 * rad * math.sin(a)) < 2.6, 0.9, 0.0, -3.0)
    c.mix(hex3("#3A3C3E"), r < 0.46, 0.6, 0.5)

    c = R["fabric"]
    c.fill(hex3("#25272A"), 0.94)
    weave = ((c.x // 3 + c.y // 3) % 2) * 0.5 + rng.random(c.x.shape) * 0.5
    c.a *= (0.82 + 0.34 * weave)[..., None]
    c.h += weave * 1.2
    for gx in (64, 128, 192):
        c.mix((0.05, 0.05, 0.055), smooth(3.5, 1.0, np.abs(c.x - gx)), None, None, -3.0)

    c = R["louvre"]
    c.fill((0.02, 0.02, 0.021), 0.7)
    c.mix((0.10, 0.103, 0.107), (c.y % 32) > 14, 0.5, None, 6.0)

    c = R["lamp"]                                                                    # faceted reflector
    c.fill(hex3("#2A2D31"), 0.22, 0.6)
    c.h += 2.5 * np.abs(np.sin(c.x * PI / 32))
    c.mix(hex3("#8C9298"), 0.5 * (np.abs(np.sin(c.x * PI / 32)) > 0.8), 0.12, 0.9)

    c = R["roofno"]                                                                  # aerial unit number
    c.fill(BLACK, 0.16)
    c.text("911", 256, 128, WHITE, 400, 190, FONT_BLACK, 0.32, 0.03)
    c = R["police"]
    c.fill(hex3("#17181A"), 0.42, 0.25)
    c.text("POLICE", 256, 64, WHITE, 400, 88, FONT_BLACK, 0.32, 0.05)
    c = R["k9tail"]                                                                  # tail lamp optics: bright bars in a red lens
    c.fill(hex3("#6E060C"), 0.14)
    c.mix(hex3("#E8141E"), 0.85 * (np.abs(c.y - 26) < 11) + 0.85 * (np.abs(c.y - 102) < 11) + 0.35 * (np.abs(np.sin(c.x * PI / 16)) > 0.7))
    c = R["lightcell"]
    c.fill(hex3("#D8DCE0"), 0.12, 0.8)
    c.h += 3.0 * np.abs(np.sin(c.x * PI / 32)) * np.abs(np.sin(c.y * PI / 32))

    h = at["h"]
    gx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * 0.5 * 0.35
    gy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * 0.5 * 0.35
    n = np.stack((-gx, gy, np.ones_like(h)), -1)                                     # OpenGL convention: +V is up
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    orm = np.stack((np.clip(1 + np.minimum(h, 0) * 0.08, 0.4, 1), at["ro"], at["me"]), -1)
    return {"albedo": np.clip(at["a"], 0, 1), "normal": n * 0.5 + 0.5, "orm": np.clip(orm, 0, 1)}


# =============================================================================
# TEXTURE MAPPERS: pts (n, 3) -> (material, uvs)
# =============================================================================

def _planar(p, ref=None):
    ref = p if ref is None else ref
    n = np.zeros(3)
    for i in range(len(ref)):
        n += np.cross(ref[i], ref[(i + 1) % len(ref)])
    ax = int(np.argmax(np.abs(n)))
    return p[:, [(2, 1), (0, 2), (0, 1)][ax]]


def sw(name):
    i = list(SWATCH).index(name)
    x, y, mat = 1024 + (i % 16) * 64 + 16, (i // 16) * 64 + 16, SWATCH[name][3]

    def f(p):
        q = _planar(p)
        q = q - q.min(0)
        q = q / max(q.max(), 1e-6)
        return mat, np.stack(((x + q[:, 0] * 32) / N, 1 - (y + (1 - q[:, 1]) * 32) / N), 1)
    return f


def flat(mat):
    return lambda p: (mat, _planar(p) * 0.5)


def region(name, uv, mat="Atlas"):
    """Explicit corner coordinates (0..1, v up) inside a region."""
    x, y, w, h = REGION[name]
    q = np.array(uv, float)
    u = np.stack(((x + 1 + q[:, 0] * (w - 2)) / N, 1 - (y + 1 + (1 - q[:, 1]) * (h - 2)) / N), 1)
    return lambda p: (mat, u[:len(p)])


def region_fn(name, fn, mat="Atlas"):
    """fn(pts) -> (n, 2) coordinates in 0..1."""
    return lambda p: region(name, np.clip(fn(p), 0, 1), mat)(p)


def livery(side):
    """Planar projection of a door-side cell. All corners of a cell lie on the same side of the cut."""
    def f(p):
        rear = p[:, 2].mean() > LIV_Z
        t = (p[:, 2] - LIV_Z) * LIV_PX
        u = np.clip((t if rear else t + 1024) if side < 0 else (1024 - t if rear else -t), 0.5, 1023.5)
        piece = (1 if rear else 0) if side < 0 else (2 if rear else 3)
        v = np.clip((LIV_Y1 - p[:, 1]) * LIV_PX, 0.5, LIV_H - 0.5)
        return "Paint", np.stack((u / N, 1 - (v + piece * LIV_H) / N), 1)
    return f


def rear_map(p):
    u = np.stack(((p[:, 0] + REAR_X) / (2 * REAR_X), (p[:, 1] - REAR_Y0) / (REAR_Y1 - REAR_Y0)), 1)
    x, y, w, h = REGION["rear"]
    u = np.clip(u, 0.002, 0.998)
    return "Paint", np.stack(((x + u[:, 0] * w) / N, 1 - (y + (1 - u[:, 1]) * h) / N), 1)


# =============================================================================
# MESH BUILDER
# =============================================================================

def mat4(rx=0.0, ry=0.0, rz=0.0, t=(0, 0, 0)):
    a, b, c = (math.radians(v) for v in (rx, ry, rz))
    X = np.array([[1, 0, 0], [0, math.cos(a), -math.sin(a)], [0, math.sin(a), math.cos(a)]])
    Y = np.array([[math.cos(b), 0, math.sin(b)], [0, 1, 0], [-math.sin(b), 0, math.cos(b)]])
    Z = np.array([[math.cos(c), -math.sin(c), 0], [math.sin(c), math.cos(c), 0], [0, 0, 1]])
    m = np.eye(4)
    m[:3, :3], m[:3, 3] = Y @ X @ Z, t
    return m


class Mesh:
    def __init__(self, name, pivot=(0, 0, 0)):
        self.name, self.pivot = name, np.array(pivot, float)
        self.p, self.uv, self.m, self.mats = [], [], [], []
        self.xf = np.eye(4)
        self.tally, self.tag = {}, "misc"

    def poly(self, pts, tex, out=None):
        """Convex polygon, turned to face `out`."""
        p = np.array(pts, float)
        if out is not None:
            n = np.zeros(3)
            for i in range(1, len(p) - 1):
                n += np.cross(p[i] - p[0], p[i + 1] - p[0])
            if n @ np.asarray(out, float) < 0:
                p = p[::-1]
                mat, uv = tex(np.array(pts, float))
                uv = np.asarray(uv)[::-1]
            else:
                mat, uv = tex(p)
        else:
            mat, uv = tex(p)
        if mat not in self.mats:
            self.mats.append(mat)
        mi = self.mats.index(mat)
        q = p @ self.xf[:3, :3].T + self.xf[:3, 3]
        order = [(0, i, i + 1) for i in range(1, len(q) - 1)]
        if len(q) == 4 and np.linalg.norm(q[1] - q[3]) < np.linalg.norm(q[0] - q[2]) - 1e-9:
            order = [(1, 2, 3), (1, 3, 0)]
        for t in order:
            tri = q[list(t)]
            if np.linalg.norm(np.cross(tri[1] - tri[0], tri[2] - tri[0])) < 2e-8:
                continue
            self.p.append(tri)
            self.uv.append(np.asarray(uv)[list(t)])
            self.m.append(mi)
            self.tally[self.tag] = self.tally.get(self.tag, 0) + 1

    def grid(self, P, tex, out=None, frm=None, to=None, cu=False, cv=False):
        """Quads over P (m, n, 3). tex is a mapper or a function (i, j) -> mapper or None (a hole).
        Orientation is decided once for the whole patch: along `out`, away from point `frm` or towards point `to`."""
        P = np.asarray(P, float)
        m, n = P.shape[:2]
        cells = [(i, j, P[[i, (i + 1) % m, (i + 1) % m, i], [j, j, (j + 1) % n, (j + 1) % n]]) for i in range(m - (not cu)) for j in range(n - (not cv))]
        vote = 0.0
        for _, _, q in cells:
            nr, c = np.cross(q[2] - q[0], q[3] - q[1]), q.mean(0)
            d = np.asarray(out) if out is not None else c - frm if frm is not None else np.asarray(to) - c
            vote += nr @ d
        for i, j, q in cells:
            try:
                t = tex(i, j)
            except TypeError:
                t = tex
            if t is None:
                continue
            nr = np.cross(q[2] - q[0], q[3] - q[1])
            self.poly(q, t, nr if vote >= 0 else -nr)

    def loft(self, rings, tex, caps=True, cap_tex=None):
        """Closed rings (m, n, 3) -> tube with end caps, facing away from the ring centres."""
        R = np.asarray(rings, float)
        c = R.mean(1)
        cells = []
        vote = 0.0
        n = R.shape[1]
        for i in range(len(R) - 1):
            mid = (c[i] + c[i + 1]) / 2
            for j in range(n):
                q = np.array((R[i, j], R[i, (j + 1) % n], R[i + 1, (j + 1) % n], R[i + 1, j]))
                nr = np.cross(q[2] - q[0], q[3] - q[1])
                vote += nr @ (q.mean(0) - mid)
                cells.append((i, j, q, nr))
        for i, j, q, nr in cells:
            t = tex(i, j) if getattr(tex, "cells", False) else tex
            if t is not None:
                self.poly(q, t, nr if vote >= 0 else -nr)
        if caps:
            self.poly(R[0], cap_tex or tex, c[0] - c[1])
            self.poly(R[-1], cap_tex or tex, c[-1] - c[-2])

    def box(self, lo, hi, tex, skip="", faces=None):
        lo, hi, faces = np.array(lo, float), np.array(hi, float), faces or {}
        for ax in range(3):
            for s in (0, 1):
                nm = "-+"[s] + "xyz"[ax]
                if nm in skip:
                    continue
                a, b = [(2, 1), (0, 2), (0, 1)][ax]
                p = np.zeros((4, 3))
                p[:, ax] = (lo, hi)[s][ax]
                p[:, a], p[:, b] = (lo[a], hi[a], hi[a], lo[a]), (lo[b], lo[b], hi[b], hi[b])
                f = np.zeros(3)
                f[ax] = 2 * s - 1
                if nm in faces and ((ax == 2 and s == 0) or (ax == 0 and s == 1)):
                    p = p[[1, 0, 3, 2]]                                              # keep lettering readable from outside
                self.poly(p, faces.get(nm, tex), f)

    def rbox(self, lo, hi, r, tex, end=None, n=8):
        """Soft box: chamfered outline in XY lofted along Z with pulled-in ends. 60 triangles with n = 8."""
        lo, hi = np.array(lo, float), np.array(hi, float)
        end = min(r if end is None else end, 0.45 * (hi[2] - lo[2]))
        c, h = (lo + hi) / 2, (hi - lo) / 2

        def ring(z, ins):
            hx, hy = h[0] - ins, h[1] - ins
            q = min(r, hx * 0.95, hy * 0.95)
            pts = [(hx, -hy + q), (hx, hy - q), (hx - q, hy), (-hx + q, hy), (-hx, hy - q), (-hx, -hy + q), (-hx + q, -hy), (hx - q, -hy)]
            return [(c[0] + x, c[1] + y, z) for x, y in pts]
        self.loft([ring(lo[2], end), ring(lo[2] + end, 0), ring(hi[2] - end, 0), ring(hi[2], end)], tex)

    def tube(self, pts, r, tex, segs=6, caps=True, closed=False):
        p = np.array(pts, float)
        n, rings, up = len(p), [], None
        rad = np.broadcast_to(np.asarray(r, float), (n,))
        for i in range(n):
            a = p[i - 1] if closed or i else p[i]
            b = p[(i + 1) % n] if closed or i < n - 1 else p[i]
            d = (b - a) / np.linalg.norm(b - a)
            if up is None:
                up = np.cross(d, (0, 1, 0) if abs(d[1]) < 0.9 else (1, 0, 0))
            up = up - d * (up @ d)
            up /= np.linalg.norm(up)
            w, k = np.cross(d, up), 1.0
            if closed or 0 < i < n - 1:
                e, f = p[i] - a, b - p[i]
                k = 1 / max(0.7, math.sqrt(max(0.0, (1 + e @ f / (np.linalg.norm(e) * np.linalg.norm(f))) / 2)))
            t = 2 * PI * (np.arange(segs) + 0.5) / segs
            rings.append(p[i] + (np.cos(t)[:, None] * up + np.sin(t)[:, None] * w) * rad[i] * k)
        self.loft(rings + rings[:1] if closed else rings, tex, caps and not closed)

    def lathe(self, org, axis, prof, segs, tex, phase=-PI / 2, sweep=2 * PI):
        """Revolves (along, radius) points about `axis`. Surfaces face the right-hand side of the profile direction.
        tex: mapper, or a list with one mapper per profile segment."""
        org, ax = np.array(org, float), np.array(axis, float) / np.linalg.norm(axis)
        e2 = np.array((0.0, 1.0, 0.0)) if abs(ax[1]) < 0.9 else np.array((0.0, 0.0, 1.0))      # a vertex at the very bottom of a wheel
        e2 = e2 - ax * (e2 @ ax)
        e2 /= np.linalg.norm(e2)
        e1 = np.cross(ax, e2)
        for i in range(len(prof) - 1):
            (a0, r0), (a1, r1) = prof[i], prof[i + 1]
            t = tex[i] if isinstance(tex, (list, tuple)) else tex
            if t is None:
                continue
            for j in range(segs):
                q = [phase + sweep * (j + k) / segs for k in (0, 1)]
                d = [e1 * math.cos(x) + e2 * math.sin(x) for x in q]
                pts = [org + ax * a0 + d[0] * r0, org + ax * a0 + d[1] * r0, org + ax * a1 + d[1] * r1, org + ax * a1 + d[0] * r1]
                if r0 < 1e-7:
                    pts = [pts[0], pts[2], pts[3]]
                elif r1 < 1e-7:
                    pts = pts[:3]
                m = (d[0] + d[1]) / 2
                self.poly(pts, t, m * (a1 - a0) - ax * (r1 - r0))

    def tris(self):
        return len(self.p)

    def finish(self):
        """Welds, splits at creases and returns verts, tris, area-weighted normals, corner UVs and material indices."""
        P = np.array(self.p)
        n_t = len(P)
        key = np.round(P.reshape(-1, 3) / 2e-5).astype(np.int64)
        _, inv = np.unique(key, axis=0, return_inverse=True)
        idx = inv.reshape(-1, 3)
        fn = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
        unit = fn / np.linalg.norm(fn, axis=1, keepdims=True)
        edges = {}
        for t in range(n_t):
            for k in range(3):
                a, b = idx[t, k], idx[t, (k + 1) % 3]
                edges.setdefault((min(a, b), max(a, b)), []).append((t, k, a < b))
        parent = np.arange(n_t * 3)

        def find(x):
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x
        lim = math.cos(math.radians(CREASE_DEG))
        for lst in edges.values():
            if len(lst) != 2:
                continue
            (t0, k0, f0), (t1, k1, f1) = lst
            if f0 == f1 or unit[t0] @ unit[t1] < lim:
                continue
            parent[find(t0 * 3 + k0)] = find(t1 * 3 + (k1 + 1) % 3)
            parent[find(t0 * 3 + (k0 + 1) % 3)] = find(t1 * 3 + k1)
        root = np.array([find(i) for i in range(n_t * 3)])
        _, first, new = np.unique(root, return_index=True, return_inverse=True)
        nr = np.zeros((len(first), 3))
        np.add.at(nr, new, np.repeat(fn, 3, axis=0))
        nr /= np.maximum(np.linalg.norm(nr, axis=1, keepdims=True), 1e-12)
        return P.reshape(-1, 3)[first], new.reshape(-1, 3), nr, np.array(self.uv), np.array(self.m)


def polyline(pts, t):
    """Point at parameter t (in units of the index) of a polyline."""
    p, i = np.asarray(pts, float), np.clip(np.asarray(t, float), 0, len(pts) - 1)
    k = np.minimum(i.astype(int), len(p) - 2)
    return p[k] + (p[k + 1] - p[k]) * (i - k)[..., None]


def coons(bottom, top, left, right):
    """Patch through four boundary curves. bottom/top: (n, 3) at the ends of v; left/right: (m, 3) at the ends of u."""
    bottom, top, left, right = (np.asarray(a, float) for a in (bottom, top, left, right))

    def par(a, b):
        s = [np.concatenate(([0], np.cumsum(np.linalg.norm(np.diff(c, axis=0), axis=1)))) for c in (a, b)]
        return sum(q / q[-1] for q in s) / 2
    u, v = par(bottom, top)[None, :, None], par(left, right)[:, None, None]
    return ((1 - v) * bottom[None] + v * top[None] + (1 - u) * left[:, None] + u * right[:, None]
            - (1 - u) * (1 - v) * bottom[0] - u * (1 - v) * bottom[-1] - (1 - u) * v * top[0] - u * v * top[-1])


def grid_normals(P, out):
    P = np.asarray(P, float)
    n = np.cross(np.gradient(P, axis=0), np.gradient(P, axis=1))
    n /= np.maximum(np.linalg.norm(n, axis=2, keepdims=True), 1e-12)
    flip = np.sign((n * np.asarray(out, float)).sum(2))
    return n * np.where(flip == 0, 1, flip)[..., None]


# =============================================================================
# BODY SHELL: the lower body is one wrap-around band from the middle of the nose to the middle of the tail
# =============================================================================

def _arch(z0):
    a = [PI * k / 10 for k in range(11)]
    return [z0 - ARCH_R * math.cos(t) for t in a]


def band_columns():
    """Outline of the right half in plan: (x, z, frontness, rearness)."""
    c = [(0.00, -2.525, 1, 0), (0.18, -2.522, 1, 0), (0.37, -2.510, 1, 0), (0.56, -2.482, 1, 0), (0.71, -2.435, 1, 0), (0.825, -2.350, 0.86, 0),
         (0.902, -2.235, 0.62, 0), (0.946, -2.095, 0.34, 0), (0.972, -1.95, 0.12, 0)]
    for z in _arch(AXLE_F):
        c.append((float(np.interp(z, (-1.90, -1.475, -1.0), (0.979, 0.990, 0.990))), z, 0.06 * float(smooth(-1.5, -1.9, z)), 0))
    for z in (-1.0, -0.90, -0.74, -0.52, -0.28, LIV_Z, 0.32, 0.60, 0.82, 1.0):
        c.append((HW, z, 0, 0))
    for z in _arch(AXLE_R):
        c.append((float(np.interp(z, (1.05, 1.475, 1.90), (0.990, 0.988, 0.974))), z, 0, 0.08 * float(smooth(1.5, 1.9, z))))
    c += [(0.970, 1.95, 0, 0.14), (0.958, 2.095, 0, 0.34), (0.932, 2.235, 0, 0.62), (0.870, 2.380, 0, 0.84), (0.755, 2.470, 0, 0.96),
          (0.56, 2.502, 0, 1), (0.37, 2.515, 0, 1), (0.18, 2.522, 0, 1), (0.00, 2.525, 0, 1)]
    return c


COLS = band_columns()
I_A0 = 9                               # first column of the front arch
I_A1 = I_A0 + 10
I_B0 = next(i for i, c in enumerate(COLS) if i > I_A1 and abs(c[1] - (AXLE_R - ARCH_R)) < 1e-6)
I_B1 = I_B0 + 10
I_R3 = len(COLS) - 4                   # x = 0.56 on the tail

# Rows: 0 skirt, 1 opening edge, 2 cladding edge, 3 paint edge, 4 lower door, 5 mid door, 6 crease, 7 upper, 8 belt, 9 shoulder flange
FRONT_Y, FRONT_IN = (0.235, 0.300, 0.400, 0.405, 0.530, 0.660, 0.862, 0.968, 1.018, 1.034), (0.075, 0.022, 0.000, 0.008, 0.002, 0.020, 0.045, 0.078, 0.125, 0.185)
REAR_Y, REAR_IN = (0.350, 0.430, 0.490, 0.495, 0.600, 0.680, 0.930, 1.065, 1.158, 1.178), (0.085, 0.020, 0.000, 0.006, 0.003, 0.070, 0.052, 0.066, 0.112, 0.165)
SIDE_IN = (0.080, 0.012, 0.004, 0.018, 0.034, 0.026, 0.000, 0.012, 0.048, 0.105)


def belt(z):
    return float(np.interp(z, (-2.3, -1.475, -0.95, 0.0, 1.0, 2.1), (1.050, 1.092, 1.120, 1.134, 1.150, 1.172)))


def crease(z):
    return float(np.interp(z, (-2.1, -1.0, 2.1), (0.930, 0.955, 0.978)))


def build_band():
    """(columns, rows, 3) for x >= 0."""
    n_c = len(COLS)
    xz = np.array([(c[0], c[1]) for c in COLS])
    t = np.gradient(xz, axis=0)
    t[0], t[-1] = (1, 0), (-1, 0)
    nrm = np.stack((t[:, 1], -t[:, 0]), 1)
    nrm /= np.linalg.norm(nrm, axis=1, keepdims=True)
    P = np.zeros((n_c, 10, 3))
    for i, (x, z, wf, wr) in enumerate(COLS):
        axle = AXLE_F if z < 0 else AXLE_R
        dz = abs(z - axle)
        y1 = 0.37 + math.sqrt(max(0.0, ARCH_R ** 2 - dz ** 2)) if dz < ARCH_R - 1e-9 else 0.37
        y2 = max(0.44, 0.37 + math.sqrt(max(0.0, CLAD_R ** 2 - dz ** 2)))
        b, k = belt(z), crease(z)
        ys = [0.235, y1, y2, y2 + 0.006, y2 + 0.006 + (k - y2) * 0.23, y2 + 0.006 + (k - y2) * 0.57, k, b - 0.085, b, b + 0.022]
        for j in range(10):
            ins = SIDE_IN[j]
            d = math.hypot(dz, ys[j] - 0.37)
            if 3 <= j <= 7:                                                          # fenders swell around the wheels
                ins *= 1 - 0.80 * math.exp(-((max(d, CLAD_R) - CLAD_R) / 0.10) ** 2)
            ins = ins * (1 - wf - wr) + FRONT_IN[j] * wf + REAR_IN[j] * wr
            y = ys[j] * (1 - wf - wr) + FRONT_Y[j] * wf + REAR_Y[j] * wr
            P[i, j] = (x - nrm[i, 0] * ins, y, z - nrm[i, 1] * ins)
        if i in (0, n_c - 1):
            P[i, :, 0] = 0.0
    return P


BAND = build_band()


def mir(p, s):
    return np.asarray(p, float) * (s, 1, 1)


def shoulder(z, row=9):
    """Point of the side's shoulder line at station z."""
    q = BAND[4:I_R3 + 1, row]
    return np.array([np.interp(z, q[:, 2], q[:, a]) for a in range(3)])


def recess(b, loop, inward, depth, wall, back=None, shrink=0.0):
    """Walls (and a floor) of a pocket behind the boundary polygon `loop`."""
    L = np.asarray(loop, float)
    c = L.mean(0)
    inner = L + np.asarray(inward, float) * depth
    inner += (c + np.asarray(inward, float) * depth - inner) * shrink
    for i in range(len(L)):
        j = (i + 1) % len(L)
        q = [L[i], L[j], inner[j], inner[i]]
        b.poly(q, wall, c + np.asarray(inward, float) * depth * 0.5 - np.mean(q, 0))
    if back is not None:
        b.poly(inner, back, -np.asarray(inward, float))
    return inner


def block_loop(P, i0, i1, j0, j1):
    return np.array([P[i, j0] for i in range(i0, i1 + 1)] + [P[i1, j] for j in range(j0 + 1, j1 + 1)]
                    + [P[i, j1] for i in range(i1 - 1, i0 - 1, -1)] + [P[i0, j] for j in range(j1 - 1, j0, -1)])


def emit_band(b):
    b.tag = "shell"
    last = len(COLS) - 1
    for s in (-1, 1):
        P = mir(BAND, s)
        liv = livery(s)

        def tex(i, j):
            z0, z1 = COLS[i][1], COLS[i + 1][1]
            if j == 0 and (I_A0 <= i < I_A1 or I_B0 <= i < I_B1):
                return None                                                          # wheel openings
            if i < 3 and j in (5, 6):
                return None                                                          # grille
            if i < 3 and j == 1:
                return None                                                          # lower intake
            if 3 <= i < 7 and j == 6:
                return None                                                          # headlamp
            if i >= last - 1 and j == 5:
                return None                                                          # plate well
            if last - 6 <= i < last - 3 and j == 6 or i == last - 7 and j == 6:
                return None                                                          # tail lamp
            if j <= 2:
                return sw("clad")
            if j == 3 and i >= last - 6:                                             # chevrons across the bumper
                return region_fn("chevron", lambda p: np.stack((0.5 + p[:, 0] / 1.84, (p[:, 1] - 0.49) / 0.112), 1))
            if i >= last - 3 and 5 <= j <= 7:
                return rear_map
            if 3 <= j <= 8 and COLS[i][2] < 0.2 and min(z0, z1) >= LIV_Z - 2.0 and max(z0, z1) <= LIV_Z + 2.0:
                return liv
            return sw("paint")
        b.grid(P, tex, frm=np.array((s * 0.3, 0.7, 0.0)))
        # Flange running under the hood: its dark strip is what shows in the hood gap
        k = [i for i, c in enumerate(COLS) if c[1] < -1.06]
        A = P[k, 9]
        centre = np.array((0, 0, -1.6))
        d = centre - A
        d[:, 1] = 0
        d /= np.linalg.norm(d, axis=1, keepdims=True)
        b.grid(np.stack((A, A + d * 0.045 - (0, 0.030, 0)), 1), sw("liner"), out=(0, 1, 0))

    # --- Nose ---------------------------------------------------------------------------------------------------------
    b.tag = "nose"
    R, L = BAND, mir(BAND, -1)
    full = np.concatenate((L[3:0:-1], R[0:4]))                                       # columns from -x to +x across the grille
    back = np.array((0, 0, 1.0))
    lp = block_loop(full, 0, 6, 5, 7)

    recess(b, lp, back, 0.075, sw("trim"))
    deep = full[:, 5:8] + back * 0.075
    b.grid(deep, region_fn("hexgrille", lambda p: np.stack(((p[:, 0] + 0.56) / 0.56 - math.floor((p[:, 0].mean() + 0.56) / 0.56), (p[:, 1] - 0.64) / 0.34), 1)), out=(0, 0, -1))
    # Honeycomb in front of it: flat hexagonal rings that follow the bow of the nose
    pitch = 0.1130

    def nose_z(x, y):
        x = min(abs(x), 0.56)
        col = [np.array([np.interp(y, full[i, 5:8, 1], full[i, 5:8, 2])]) for i in range(3, 7)]
        return float(np.interp(x, [c[0] for c in COLS[:4]], [c[0] for c in col]))
    for j, yc in enumerate((0.7185, 0.8150, 0.9115)):
        for i in range(-4, 5):
            xc = (i + 0.5 * (j % 2)) * pitch
            if abs(xc) > 0.50:
                continue
            o, n = [], []
            for a in range(6):
                t = PI / 6 + a * PI / 3
                for lst, rad in ((o, 0.0632), (n, 0.0505)):
                    x, y = xc + rad * math.cos(t), yc + rad * math.sin(t)
                    lst.append((x, y, nose_z(x, y) + (0.018 if lst is o else 0.032)))
            for a in range(6):
                b.poly([o[a], o[(a + 1) % 6], n[(a + 1) % 6], n[a]], sw("trim"), (0, 0, -1))
    rim = lp - back * 0.004
    b.tube(rim, 0.0095, sw("trim"), 5, closed=True)
    oval = [(0.062 * math.cos(t), 0.815 + 0.026 * math.sin(t), -2.494) for t in np.linspace(0, 2 * PI, 14, endpoint=False)]
    b.loft([[(x, y, -2.470) for x, y, z in oval], oval], sw("chrome"), caps=False)
    b.poly(oval, sw("badge"), (0, 0, -1))
    lo = block_loop(full, 0, 6, 1, 2)
    recess(b, lo, back, 0.06, sw("trim"), region_fn("louvre", lambda p: np.stack((p[:, 0] / 1.2 + 0.5, (p[:, 1] - 0.29) / 0.12), 1)))
    for s in (-1, 1):
        P = mir(BAND, s)
        # Headlamp: reflector housing, two projectors, C-shaped running light, clear cover
        q = P[3:8, 6:8]
        inward = np.array((-s * 0.42, -0.02, 0.91))
        dirs = np.array([(-s * 0.86 * t, -0.02, math.sqrt(1 - (0.86 * t) ** 2)) for t in np.linspace(0, 1, 5)])       # straight back beside the grille
        deep = q + dirs[:, None] * 0.060
        b.grid(deep, region_fn("lamp", lambda p: np.stack((np.hypot(p[:, 0] - s * 0.5, p[:, 2] + 2.5) / 0.65, (p[:, 1] - 0.84) / 0.17), 1)), out=-inward)
        ring = block_loop(q, 0, 4, 0, 1)
        b.grid(np.stack((ring, block_loop(deep, 0, 4, 0, 1)), 1), sw("trim"), to=(q + deep).mean((0, 1)) / 2, cu=True)
        for t, r in ((0.85, 0.034), (1.85, 0.031)):
            at = np.array([t])
            c = (polyline(q[:, 0], at)[0] + polyline(q[:, 1], at)[0]) / 2 + polyline(dirs, at)[0] * 0.030 + (0, 0.008, 0)
            ax = np.array((s * 0.14 * t, 0, -1.0))
            b.lathe(c, -ax, [(0.022, r + 0.004), (-0.006, r + 0.002), (-0.008, r - 0.006), (0.004, r - 0.009)][::-1], 9, sw("chrome"))
            b.lathe(c, -ax, [(-0.010, 0.0), (-0.004, (r - 0.008) * 0.75), (0.004, r - 0.008)], 9, [sw("beam")] * 2)
        low = polyline(q[:, 0], np.linspace(0.06, 3.80, 7)) + inward * 0.014 + (0, 0.011, 0)
        up = lerp(low[0], polyline(q[:, 1], np.array([0.06]))[0] + inward * 0.014, 0.86)
        tail = lerp(low[-1], polyline(q[:, 1], np.array([3.80]))[0] + inward * 0.014, 0.80)
        b.tube([up, *low, tail], 0.0068, sw("drl"), 5)
        b.grid(q, flat("ClearLens"), out=-inward)
        # Fog lamp with its air curtain in the bumper corner
        ax = np.cross(P[5, 4] - P[4, 3], P[5, 3] - P[4, 4])
        ax *= -np.sign(ax[2]) / np.linalg.norm(ax)
        c = P[4:6, 3:5].mean((0, 1)) + ax * 0.002
        b.lathe(c, -ax, [(0.012, 0.043), (-0.004, 0.040), (-0.005, 0.030), (0.000, 0.028), (0.000, 0.0)][::-1], 10, [sw("reverse"), sw("trim"), sw("trim"), sw("trim")])

    # --- Tail ---------------------------------------------------------------------------------------------------------
    b.tag = "tail"
    i0 = len(COLS) - 2
    full = np.concatenate((R[i0:i0 + 2], L[i0:i0 + 1]))                              # +0.18 .. 0 .. -0.18
    lp = block_loop(full, 0, 2, 5, 6)
    recess(b, lp, (0, 0, -1), 0.035, sw("trim"), sw("trim"), 0.04)
    zc = float(full[:, 5:7, 2].mean()) - 0.018
    b.box((-0.158, 0.728, zc - 0.010), (0.158, 0.886, zc), sw("steel"), skip="-z", faces={"+z": region("plate", [(0, 0), (1, 0), (1, 1), (0, 1)])})
    for x in (-0.10, 0.10):
        b.box((x - 0.022, 0.905, zc - 0.002), (x + 0.022, 0.921, zc + 0.014), sw("reverse"), skip="-z")
    b.rbox((-0.20, 0.935, 2.452), (0.20, 0.962, 2.492), 0.008, sw("trim"))           # liftgate handle bar over the plate
    for s in (-1, 1):
        P = mir(BAND, s)
        q = P[last - 7:last - 2, 6:8]
        mid = q.mean(1)
        n = np.gradient(mid, axis=0)
        n = np.stack((-n[:, 2], 0 * n[:, 0], n[:, 0]), 1) * -s
        n /= np.linalg.norm(n, axis=1, keepdims=True)
        outq = np.stack((q[:, 0] + n * 0.004, (q[:, 0] + q[:, 1]) / 2 + n * 0.016, q[:, 1] + n * 0.004), 1)
        out = np.array((s * 0.5, 0, 0.87))
        run = np.concatenate(([0], np.cumsum(np.linalg.norm(np.diff(mid, axis=0), axis=1))))
        run /= run[-1]

        def lens(i, j):
            uv = [(run[i], j / 2), (run[i + 1], j / 2), (run[i + 1], (j + 1) / 2), (run[i], (j + 1) / 2)]
            return region("k9tail", uv, "Emissive")
        b.grid(outq, lens, out=out)
        recess(b, block_loop(outq, 0, 4, 0, 2), -out, 0.022, sw("trim"))
        ring = block_loop(outq, 0, 4, 0, 2)
        b.grid(np.stack((ring, ring - out * 0.03), 1), sw("trim"), frm=ring.mean(0), cu=True)
        b.box((s * 0.62 - 0.07, 0.535, 2.478), (s * 0.62 + 0.07, 0.562, 2.494), sw("redrefl"), skip="-z")
        for x in (0.50, 0.615):                                                      # quad exhaust tips, rolled lips, dark throats
            tip = [(-0.13, 0.034), (0.020, 0.037), (0.024, 0.034), (0.018, 0.030), (-0.07, 0.030)]
            b.lathe((s * x, 0.312, 2.450), (0, 0, 1), tip, 9, [sw("chrome"), sw("chrome"), sw("chrome"), sw("liner")])
            b.lathe((s * x, 0.312, 2.450), (0, 0, 1), [(-0.07, 0.030), (-0.07, 0.0)], 9, sw("liner"))
    b.box((-0.72, 0.262, 2.20), (0.72, 0.352, 2.36), sw("clad"), skip="+y")          # valance behind the tips


def emit_hood(b):
    b.tag = "hood"
    edge = BAND[:, 9]
    ic = 5
    fx = np.array((0.0, 0.16, 0.30, 0.44, 0.56, 1.0))
    front = np.stack([np.interp(fx * edge[ic, 0], edge[:ic + 1, 0], edge[:ic + 1, a]) for a in range(3)], 1)
    zs = np.linspace(edge[ic, 2], -1.115, 9)
    side = np.array([shoulder(z) for z in zs])
    side[0] = edge[ic]
    cowl = np.array([(f * side[-1, 0], lerp(1.172, side[-1, 1], f ** 2), lerp(-1.220, -1.115, f ** 2)) for f in fx])
    P = coons(np.concatenate((mir(front[:0:-1], -1), front)), np.concatenate((mir(cowl[:0:-1], -1), cowl)), mir(side, -1), side)
    v = np.linspace(0, 1, 9)[:, None]
    half = np.abs(P[:, :, 0])
    u = half / np.maximum(half.max(1, keepdims=True), 1e-9)
    rise = np.sin(np.clip(v * 1.25, 0, 1) * PI / 2)
    P[:, :, 1] += 0.030 * (1 - u ** 2) * rise * np.sin(np.clip(1.0 - v, 0, 1) * PI / 2 + 0.25)
    P[:, :, 1] += 0.019 * smooth(0.58, 0.42, u) * smooth(0.05, 0.35, v) * smooth(1.04, 0.80, v)     # power dome between two ridges
    c = np.array((0, 0, -1.75))
    rimmed = P.copy()
    for i in range(P.shape[0]):
        for j in range(P.shape[1]):
            if i == 0 or j in (0, P.shape[1] - 1):
                d = c - P[i, j]
                d[1] = 0
                rimmed[i, j] += d / np.linalg.norm(d) * 0.006 + (0, 0.004, 0)
    b.grid(rimmed, sw("paint"), out=(0, 1, 0))
    loop = np.concatenate((rimmed[::-1, 0], rimmed[0, 1:-1], rimmed[:, -1]))
    b.grid(np.stack((loop, loop - (0, 0.022, 0)), 1), sw("paint"), frm=np.array((0, 1.0, -1.75)))
    # Cowl panel, wipers and washer jets
    a = rimmed[-1]
    b.grid(np.stack((a, a - (0, 0.030, 0.010)), 0), sw("liner"), out=(0, 0, 1))
    b.grid(np.stack((a - (0, 0.018, 0.02), a + (0, -0.022, 0.085)), 0), sw("clad"), out=(0, 1, -0.2))
    for x0, x1 in ((-0.62, -0.06), (0.02, 0.58)):
        pts = [(x0, 1.170 - 0.02 * abs(x0), -1.180 + 0.10 * abs(x0)), (lerp(x0, x1, 0.5), 1.210, -1.162), (x1, 1.204, -1.168 + 0.06 * abs(x1))]
        b.tube(pts, 0.006, sw("powder"), 4)
        b.tube([(x0 + 0.02, 1.164, -1.185), (lerp(x0, x1, 0.55), 1.219, -1.166)], 0.008, sw("powder"), 4)


# --- Greenhouse -----------------------------------------------------------------------------------------------------
# station z, then cantrail point (x, y, z) above it. The first stations climb the A pillar, the last ones descend the D pillar
GH = [(-1.12, None), (-0.98, (0.852, 1.262, -0.98)), (-0.84, (0.806, 1.396, -0.84)), (-0.70, (0.760, 1.520, -0.70)), (-0.58, (0.728, 1.604, -0.58)),
      (-0.50, (0.712, 1.638, -0.50)), (-0.28, (0.699, 1.669, -0.28)), (-0.01, (0.692, 1.685, -0.01)), (0.09, (0.690, 1.688, 0.09)), (0.38, (0.687, 1.691, 0.38)),
      (0.66, (0.684, 1.689, 0.66)), (0.93, (0.681, 1.683, 0.93)), (1.04, (0.679, 1.679, 1.04)), (1.38, (0.674, 1.665, 1.38)), (1.74, (0.668, 1.644, 1.74)),
      (1.90, (0.664, 1.632, 1.90)), (2.06, (0.657, 1.616, 2.05)), (2.14, (0.676, 1.496, 2.12)), (2.21, (0.694, 1.384, 2.19)), (2.265, (0.710, 1.276, 2.245)), (2.305, None)]
G_HEAD, G_TAIL = 5, 16                 # stations of the windshield header and the rear edge of the roof
WINDOWS = ((1, 7), (8, 11), (12, 15))  # front door, rear door, quarter
UX = np.array((0.0, 0.30, 0.60, 0.925, 1.0))
UX = np.concatenate((-UX[:0:-1], UX))


def greenhouse():
    """Right side as (stations, 5 rows, 3): belt, sill, middle, head, cantrail."""
    P = np.zeros((len(GH), 5, 3))
    for i, (z, t) in enumerate(GH):
        lo = shoulder(z) - (0.004, 0.010, 0)
        hi = lo.copy() if t is None else np.array(t)
        d = hi - lo
        ln = np.linalg.norm(d)
        for j, s in enumerate((0, 0.026, None, ln - 0.044, ln)):
            f = 0.5 if s is None else s / ln if ln > 0.1 else j / 4
            P[i, j] = lo + d * f + np.array((0.016, 0, 0)) * math.sin(PI * f) * min(1, ln / 0.4)
    return P


def header_curve(a, rise, bow):
    return np.array([(u * a[0], a[1] + rise * (1 - u * u), a[2] + bow * (1 - u * u)) for u in UX])


GREEN = greenhouse()


def windshield():
    side = GREEN[:G_HEAD + 1, 4]
    bottom = np.array([(u * side[0, 0], lerp(1.164, side[0, 1], u * u), lerp(-1.195, side[0, 2], u * u)) for u in UX])
    top = header_curve(side[-1], 0.036, -0.075)
    P = coons(bottom, top, mir(side, -1), side)
    v = np.linspace(0, 1, len(side))[:, None]
    P += (0.022 * np.sin(PI * v) * (1 - UX[None] ** 2))[..., None] * np.array((0, 0.55, -0.83))
    return P


def roof():
    side = GREEN[G_HEAD:G_TAIL + 1, 4]
    return coons(header_curve(side[0], 0.036, -0.075), header_curve(side[-1], 0.034, 0.045), mir(side, -1), side)


def backlight():
    side = GREEN[G_TAIL:, 4]
    e = BAND[:, 9]
    x = UX * side[-1, 0]
    q = e[np.argsort(e[:, 2])][-9:]
    q = q[np.argsort(q[:, 0])]
    low = np.array([(a, 1.166, np.interp(abs(a), q[:, 0], q[:, 2]) - 0.006) for a in x])
    low[0], low[-1] = mir(side[-1], -1), side[-1]
    return coons(header_curve(side[0], 0.034, 0.045), low, mir(side, -1), side)


def emit_greenhouse(b):
    b.tag = "greenhouse"
    depth = 0.034
    for s in (-1, 1):
        P = mir(GREEN, s)
        nr = grid_normals(P, (s, 0.3, 0))
        nr[0], nr[-1] = nr[1], nr[-2]
        I = P - nr * depth

        def tex(i, j):
            if any(a <= i < c for a, c in WINDOWS) and j in (1, 2):
                return None
            return sw("trim" if i in (7, 11) and j in (1, 2) else "paint")
        b.grid(P, tex, out=(s, 0.2, 0))
        b.grid(I, lambda i, j: None if tex(i, j) is None else sw("headliner" if j == 3 else "card"), out=(-s, -0.2, 0))
        for a, c in WINDOWS:
            ring, inner = block_loop(P, a, c, 1, 3), block_loop(I, a, c, 1, 3)
            b.grid(np.stack((ring, inner), 1), sw("rubber"), to=ring.mean(0), cu=True)
            G = P[a:c + 1, 1:4] - nr[a:c + 1, 1:4] * 0.009
            b.grid(G, flat("Glass"), out=(s, 0.2, 0))
        # Black belt moulding between the glass and the door skin
        zs = np.linspace(-1.08, 2.02, 8)
        m = np.array([mir(shoulder(z), s) for z in zs])
        b.grid(np.stack((m + (s * 0.014, -0.001, 0), m + (s * 0.009, 0.013, 0), m + (-s * 0.008, 0.013, 0)), 1), sw("trim"), out=(s, 1, 0))

    W = windshield()
    n = UX.size
    nr = grid_normals(W, (0, 0.5, -1))
    b.grid(W, lambda i, j: sw("paint") if j in (0, n - 2) else flat("Glass") if i < G_HEAD - 1 else sw("trim"), out=(0, 0.5, -1))
    b.grid(W - nr * 0.03, lambda i, j: sw("card") if j in (0, n - 2) or i == G_HEAD - 1 else None, out=(0, -0.5, 1))
    for S, N_, i0, i1 in ((W, nr, 0, G_HEAD - 1), (backlight(), None, 1, len(GH) - G_TAIL - 2)):      # reveals between skin and lining
        N_ = grid_normals(S, (0, 0.5, 1)) if N_ is None else N_
        ring, inner = block_loop(S, i0, i1, 1, n - 2), block_loop(S - N_ * 0.03, i0, i1, 1, n - 2)
        b.grid(np.stack((ring, inner), 1), sw("rubber"), to=ring.mean(0), cu=True)
    R = roof()
    b.grid(R, sw("paint"), out=(0, 1, 0))
    b.grid(R[::2] - (0, 0.032, 0), sw("headliner"), out=(0, -1, 0)) if len(R) % 2 else b.grid(R - (0, 0.032, 0), sw("headliner"), out=(0, -1, 0))
    B = backlight()
    nr = grid_normals(B, (0, 0.5, 1))
    b.grid(B, lambda i, j: sw("paint") if j in (0, n - 2) else flat("Glass") if 0 < i < len(B) - 2 else sw("trim"), out=(0, 0.5, 1))
    b.grid(B - nr * 0.03, lambda i, j: sw("card") if j in (0, n - 2) or i in (0, len(B) - 2) else None, out=(0, -0.5, -1))
    b.tube([(-0.30, 1.245, 2.352), (0.0, 1.262, 2.372), (0.30, 1.236, 2.356)], 0.008, sw("powder"), 4)     # rear wiper

    # Roof spoiler with the high brake lamp
    b.tag = "roof kit"
    rings = []
    for x in np.linspace(-0.655, 0.655, 7):
        q = 1 - (x / 0.657) ** 2
        y, z, t = 1.618 + 0.034 * q, 2.03 + 0.045 * q, 0.35 + 0.65 * min(1, 3 * q)
        rings.append([(x, y + 0.004, z - 0.03), (x, y + 0.006, z + 0.09 * t), (x, y - 0.012, z + 0.185 * t), (x, y - 0.034, z + 0.178 * t), (x, y - 0.030, z + 0.03)])
    b.loft(rings, sw("paint"))
    b.box((-0.15, 1.619, 2.240), (0.15, 1.635, 2.262), sw("trim"), skip="-z", faces={"+z": sw("chmsl")})
    # Aerial unit number, lying on the roof skin behind the lightbar
    rz = (0.50, 0.96)
    g = np.array([[(x, 0, z) for x in (-0.42, -0.21, 0.0, 0.21, 0.42)] for z in np.linspace(*rz, 3)])
    for p in g.reshape(-1, 3):
        p[1] = roof_y(p[0], p[2]) + 0.003

    def number(i, j):
        return region("roofno", [(j / 4, 1 - i / 2), (j / 4, 1 - (i + 1) / 2), ((j + 1) / 4, 1 - (i + 1) / 2), ((j + 1) / 4, 1 - i / 2)], "Paint")
    b.grid(g, number, out=(0, 1, 0))
    for s in (-1, 1):                                                                # roof rails
        zz = np.array((-0.02, 0.10, 0.80, 1.55, 1.72))
        pts = [(s * 0.625, roof_y(0.625, z) + h, z) for z, h in zip(zz, (-0.004, 0.034, 0.036, 0.034, -0.004))]
        b.tube(pts, 0.0125, sw("trim"), 5)
        b.box((s * 0.625 - 0.010, roof_y(0.625, 0.8) - 0.006, 0.77), (s * 0.625 + 0.010, roof_y(0.625, 0.8) + 0.03, 0.83), sw("trim"), skip="-y+y")
    # Shark fin, twin whips, GPS puck
    ry = roof_y(0, 1.70)
    fin = [[(w, ry - 0.006, z0), (0, ry + h, z0 + lean)] for w, z0, h, lean in ((0.0, 1.60, 0.004, 0.02), (0.030, 1.68, 0.030, 0.03), (0.034, 1.76, 0.062, 0.03), (0.0, 1.80, 0.060, 0.02))]
    for s in (-1, 1):
        b.grid(mir(fin, s), sw("trim"), out=(s, 0.1, 0))
    for x in (-0.34, 0.34):
        y = roof_y(x, 1.24)
        b.lathe((x, y - 0.004, 1.24), (0, 1, 0), [(0, 0.025), (0.030, 0.010), (0.034, 0.0)], 7, sw("chrome"))
        b.tube([(x, y + 0.03, 1.24), (x, y + 0.22, 1.247), (x, y + 0.42, 1.268)], (0.0042, 0.0034, 0.0024), sw("gun"), 4)
    y = roof_y(0, 1.16)
    b.lathe((0, y - 0.004, 1.16), (0, 1, 0), [(0, 0.045), (0.020, 0.040), (0.027, 0.0)], 10, sw("white"))


_ROOF = None


def roof_y(x, z):
    """Height of the roof skin."""
    global _ROOF
    if _ROOF is None:
        _ROOF = roof()
    col = [np.interp(abs(x), r[4:, 0], r[4:, 1]) for r in _ROOF]
    zz = [np.interp(abs(x), r[4:, 0], r[4:, 2]) for r in _ROOF]
    return float(np.interp(z, zz, col))


def emit_wells(b):
    """Carved wheel housings: lip, arched liner, inboard wall, and the calipers that stay with the body."""
    b.tag = "wells"
    for s in (-1, 1):
        for i0, zc in ((I_A0, AXLE_F), (I_B0, AXLE_R)):
            arc = mir(BAND[i0:i0 + 11, 1], s)
            edge = np.concatenate(([mir(BAND[i0, 0], s)], arc, [mir(BAND[i0 + 10, 0], s)]))
            lip = edge - np.array((s * 0.035, 0, 0))
            inner = edge.copy()
            inner[:, 0] = s * WELL_X
            to = np.array((s * 0.78, 0.37, zc))
            b.grid(np.stack((edge, lip), 1), sw("clad"), to=to)
            b.grid(np.stack((lip, inner), 1), sw("liner"), to=to)
            b.poly(inner, sw("liner"), (s, 0, 0))
            # Caliper behind the axle, strut and knuckle
            pts = []
            for a in np.radians((-34, 0, 34)):
                for r in (0.120, 0.188):
                    pts.append((r * math.sin(a) + 0.37, zc + r * math.cos(a)))
            sec = [pts[0], pts[2], pts[4], pts[5], pts[3], pts[1]]
            x0, x1 = s * (WHEEL_X - 0.064), s * (WHEEL_X + 0.030)
            b.loft([[(x, y, z) for y, z in sec] for x in (x0, x1)], sw("caliper"))
            b.tube([(s * (WHEEL_X - 0.085), 0.38, zc - 0.02), (s * (WHEEL_X - 0.15), 0.76, zc)], 0.032, sw("cast"), 5, caps=False)
            b.tube([(s * WELL_X, 0.30, zc), (s * (WHEEL_X - 0.07), 0.33, zc)], 0.028, sw("cast"), 4, caps=False)


def emit_underbody(b):
    b.tag = "under"
    u = sw("under")
    y = 0.237
    b.poly([(-WELL_X, y, AXLE_F - ARCH_R), (WELL_X, y, AXLE_F - ARCH_R), (WELL_X, y, AXLE_R + ARCH_R), (-WELL_X, y, AXLE_R + ARCH_R)], u, (0, -1, 0))
    for s in (-1, 1):
        for cols, z in ((range(0, I_A0 + 1), AXLE_F - ARCH_R), (range(I_B1, len(COLS)), AXLE_R + ARCH_R)):       # from the skirt in to the flat pan
            edge = mir(BAND[list(cols), 0], s)
            pan = np.stack((np.clip(edge[:, 0], -WELL_X, WELL_X), np.full(len(edge), y), np.full(len(edge), z)), 1)
            b.grid(np.stack((edge, pan), 1), u, out=(0, -1, 0))
        za, zb = AXLE_F + ARCH_R, AXLE_R - ARCH_R
        b.poly([(s * WELL_X, y, za), (s * 0.912, y, za), (s * 0.912, y, zb), (s * WELL_X, y, zb)], u, (0, -1, 0))
    b.tube([(-0.22, 0.215, -0.9), (-0.22, 0.215, 1.0), (-0.48, 0.24, 1.9)], 0.035, sw("cast"), 6)
    b.box((-0.16, 0.19, -1.25), (0.16, 0.24, -0.70), sw("cast"), skip="+y")


def emit_mirrors(b):
    b.tag = "mirrors"
    for s in (-1, 1):
        c = np.array((s * 1.045, 1.212, -0.860))
        rings = []
        for z, sx, sy in ((-0.075, 0.35, 0.40), (-0.055, 0.78, 0.80), (-0.005, 1.0, 1.0), (0.040, 0.97, 0.97)):
            rings.append([c + (s * 0.108 * sx * np.sign(math.cos(t)) * abs(math.cos(t)) ** 0.7 + s * 0.02 * (z < -0.05), 0.072 * sy * np.sign(math.sin(t)) * abs(math.sin(t)) ** 0.7, z)
                          for t in 2 * PI * (np.arange(10) + 0.5) / 10])
        b.loft(rings, sw("paint"))
        face = np.array(rings[-1])
        b.poly(c + (face - c) * (0.90, 0.88, 1.0) + (0, 0, 0.002), sw("mirror"), (0, 0, 1))
        a = mir(shoulder(-0.88), s)
        b.loft([[a + (-s * 0.02, dy, dz) for dy, dz in ((-0.006, -0.055), (0.034, -0.04), (0.034, 0.05), (-0.006, 0.05))],
                [(s * 0.965, 1.150 + dy, -0.865 + dz) for dy, dz in ((0.0, -0.035), (0.030, -0.03), (0.030, 0.03), (0.0, 0.03))]], sw("trim"))
        b.box(np.minimum((s * 1.07, 1.222, -0.9335), (s * 1.135, 1.236, -0.905)), np.maximum((s * 1.07, 1.222, -0.9335), (s * 1.135, 1.236, -0.905)), sw("amber"), skip="+z")
        for z in (-0.12, 0.86):                                                      # door handles across their pockets
            x = np.interp(1.012, BAND[:, 6:8, 1][30], BAND[:, 6:8, 0][30])
            pts = [(s * (x - 0.008), 1.012, z - 0.088), (s * (x + 0.016), 1.014, z - 0.066), (s * (x + 0.018), 1.014, z + 0.060), (s * (x - 0.008), 1.012, z + 0.086)]
            b.loft([[np.array(p) + (0, dy, 0) + np.array((s * dx, 0, 0)) for dy, dx in ((-0.013, 0), (-0.008, 0.008), (0.010, 0.008), (0.013, 0))] for p in pts], sw("trim"))
    # Unity spotlight on the driver's A pillar, lens forward
    c = np.array((-0.962, 1.322, -1.005))
    b.lathe(c, (0.06, 0, -1), [(-0.075, 0.0), (-0.070, 0.026), (-0.045, 0.052), (0.000, 0.070), (0.030, 0.074)], 12, [sw("trim")] * 3 + [sw("chrome")])
    b.lathe(c, (0.06, 0, -1), [(0.030, 0.074), (0.034, 0.066), (0.024, 0.060)], 12, sw("chrome"))
    b.lathe(c, (0.06, 0, -1), [(0.024, 0.060), (0.014, 0.030), (0.006, 0.0)], 12, sw("reflector"))
    b.lathe(c, (0.06, 0, -1), [(0.027, 0.062), (0.030, 0.0)], 12, flat("ClearLens"))
    b.lathe(c, (0.06, 0, -1), [(0.006, 0.014), (0.022, 0.010), (0.024, 0.0)], 6, sw("drl"))
    b.tube([(-0.955, 1.266, -0.995), (-0.890, 1.240, -0.970), (-0.800, 1.230, -0.930)], 0.013, sw("chrome"), 6)
    b.tube([(-0.80, 1.230, -0.93), (-0.74, 1.218, -0.87), (-0.735, 1.160, -0.855)], 0.011, sw("powder"), 5)


# =============================================================================
# CABIN
# =============================================================================

DRV = -0.385                           # centre of the driver's seat
CABIN_Z = -0.09                        # dashboard, seats, partition and bench are drawn this far behind their place


def emit_seat(b, x):
    f, side = region_fn("fabric", lambda p: np.stack(((p[:, 0] - x) / 0.56 + 0.5, (p[:, 1] + p[:, 2]) * 0.9 % 1.0 if np.ptp((p[:, 1] + p[:, 2]) * 0.9 // 1) == 0 else
                                                     np.clip((p[:, 1] + p[:, 2] - (p[:, 1] + p[:, 2]).min()) * 0.9, 0, 1)), 1)), sw("seatside")

    def sec(c, half, up, bol, t):
        """Cross-section of a bucket: raised bolsters either side of a hollow. `up` is the surface direction."""
        up = np.array(up, float)
        prof = [(-half, -t), (-half, bol * 0.6), (-half * 0.84, bol), (-half * 0.56, 0), (half * 0.56, 0), (half * 0.84, bol), (half, bol * 0.6), (half, -t)]
        return [np.array((c[0] + a, c[1], c[2])) + up * h for a, h in prof]

    def tex(i, j):
        return f if 1 <= j <= 5 else side
    tex.cells = True
    cushion = [((x, 0.600, -0.290), 0.215, (0, 0.95, -0.3), 0.006, 0.070), ((x, 0.655, -0.255), 0.250, (0, 1, -0.05), 0.022, 0.13), ((x, 0.645, -0.02), 0.255, (0, 1, 0), 0.040, 0.15),
               ((x, 0.630, 0.190), 0.245, (0, 1, 0.0), 0.030, 0.15)]
    b.loft([sec(c, h, u, bol, t) for c, h, u, bol, t in cushion], tex, cap_tex=side)
    back = [((x, 0.640, 0.150), 0.225, 0.020, 0.11), ((x, 0.800, 0.172), 0.252, 0.050, 0.12), ((x, 1.020, 0.212), 0.258, 0.052, 0.11), ((x, 1.190, 0.250), 0.215, 0.022, 0.085), ((x, 1.235, 0.272), 0.165, 0.004, 0.045)]
    b.loft([sec(c, h, (0, 0.16, -0.98), bol, t) for c, h, bol, t in back], tex, cap_tex=side)
    b.rbox((x - 0.135, 1.262, 0.255), (x + 0.135, 1.425, 0.345), 0.030, side)
    for d in (-0.055, 0.055):
        b.tube([(x + d, 1.20, 0.295), (x + d, 1.28, 0.300)], 0.007, sw("steel"), 4, caps=False)
    b.box((x - 0.20, 0.395, -0.20), (x + 0.20, 0.51, 0.20), sw("powder"), skip="-y+y")


def emit_cabin(b):
    b.tag = "cabin"
    floor, card = 0.395, sw("card")
    b.poly([(-0.86, floor, -1.04), (0.86, floor, -1.04), (0.86, floor, 1.00), (-0.86, floor, 1.00)], sw("carpet"), (0, 1, 0))
    b.poly([(-0.88, floor, -1.040), (0.88, floor, -1.040), (0.88, 1.14, -1.040), (-0.88, 1.14, -1.040)], sw("liner"), (0, 0, 1))
    b.poly([(-0.88, 0.86, 1.00), (0.88, 0.86, 1.00), (0.88, 0.86, 2.30), (-0.88, 0.86, 2.30)], sw("carpet"), (0, 1, 0))
    b.poly([(-0.74, 0.86, 2.30), (0.74, 0.86, 2.30), (0.74, 1.17, 2.30), (-0.74, 1.17, 2.30)], card, (0, 0, -1))
    for s in (-1, 1):
        zs = np.array((-1.04, -0.55, 0.04, 0.55, 1.02, 1.60, 2.10, 2.30))
        x1 = np.array([min(0.868, shoulder(z)[0] - 0.02) for z in zs])
        rows = [np.stack((s * (x1 - ins), np.full(8, y), zs), 1) for y, ins in ((floor, 0.03), (0.78, 0.02), (0.84, 0.055), (0.90, 0.055), (0.93, 0.01), (1.148, 0.0))]
        b.grid(np.array(rows), lambda i, j: None if i < 2 and zs[j] > 1.0 else sw("dashlow") if i in (1, 2, 3) else card, out=(-s, 0, 0))    # the wheel wells are down there

    base = mat4(t=(0, 0, CABIN_Z))
    b.xf = base

    # Dashboard: one sculpted profile swept across the car, with a hood over the instruments
    def dash(x):
        k = math.exp(-((x - DRV) / 0.19) ** 4)
        mid = math.exp(-(x / 0.16) ** 4)
        return [(1.160 - 0.03 * (x / 0.86) ** 2, -1.098 + 0.075 * (x / 0.86) ** 2), (1.146 + 0.018 * k, -0.84), (1.136 + 0.046 * k, -0.72), (1.118 + 0.050 * k, -0.640 + 0.015 * k), (1.090 + 0.046 * k, -0.628 + 0.012 * k - 0.01 * mid),
                (1.055, -0.655 - 0.030 * k), (0.960 - 0.02 * k, -0.630 - 0.045 * k + 0.02 * mid), (0.930, -0.585 + 0.015 * mid), (0.800, -0.600 + 0.030 * mid), (0.640, -0.700 + 0.090 * mid), (0.560, -0.90)]
    xs = np.array((-0.865, -0.66, -0.56, -0.47, -0.385, -0.30, -0.21, -0.13, 0.0, 0.13, 0.30, 0.56, 0.865))
    D = np.array([[(x, y, z) for y, z in dash(x)] for x in xs])
    b.grid(D, lambda i, j: sw("dash" if j < 7 else "dashlow"), frm=np.array((0, 0.90, -0.95)))
    b.poly([(DRV - 0.150, 0.985, -0.668), (DRV + 0.150, 0.985, -0.668), (DRV + 0.150, 1.098, -0.690), (DRV - 0.150, 1.098, -0.690)],
           region("cluster", [(0, 0), (1, 0), (1, 1), (0, 1)], "Emissive"), (0, 0, 1))
    b.box((-0.105, 0.965, -0.640), (0.105, 1.095, -0.604), sw("trim"), skip="-z", faces={"+z": region("nav", [(0, 0), (1, 0), (1, 1), (0, 1)], "Emissive")})
    for x in (-0.76, -0.165, 0.165, 0.76):                                           # air vents
        b.box((x - 0.052, 1.005, -0.66), (x + 0.052, 1.070, -0.607), sw("trim"), skip="-z", faces={"+z": region("louvre", [(0, 0), (0.5, 0), (0.5, 0.5), (0, 0.5)])})
    b.box((0.24, 0.79, -0.615), (0.56, 0.90, -0.580), sw("dashlow"), skip="-z")      # glove box lid

    # Steering wheel, column, stalks
    b.xf = base @ mat4(rx=-24, t=(DRV, 1.000, -0.405))
    ring = [(0.183 * math.cos(t), 0.183 * math.sin(t), 0) for t in 2 * PI * np.arange(18) / 18]
    b.tube(ring, 0.0155, sw("dash"), 5, closed=True)
    b.rbox((-0.070, -0.055, -0.035), (0.070, 0.050, 0.006), 0.020, sw("dashlow"))
    for a in (0, 180, 270):
        t = math.radians(a)
        d, w = np.array((math.cos(t), math.sin(t), 0)), np.array((-math.sin(t), math.cos(t), 0))
        b.loft([[d * r + w * hw + (0, 0, z) for hw, z in ((-h, 0.004), (h, 0.004), (h, -0.014), (-h, -0.014))] for r, h in ((0.036, 0.028), (0.176, 0.014))], sw("brushed"), caps=False)
    b.tube([(0, 0, -0.03), (0, 0, -0.25)], 0.034, sw("dash"), 7, caps=False)
    for s in (-1, 1):
        b.tube([(0, 0.01, -0.07), (s * 0.15, 0.035, -0.055)], 0.008, sw("dash"), 4)
    b.xf = base
    for x, w in ((DRV - 0.04, 0.05), (DRV + 0.11, 0.028)):                           # pedals
        b.box((x - w, 0.47, -0.80), (x + w, 0.56, -0.78), sw("steel"))

    emit_seat(b, DRV)
    emit_seat(b, -DRV)

    # Equipment console with siren and radio heads, microphone, cup holders
    sec = [(0.395, -0.62), (0.800, -0.600), (0.780, -0.480), (0.700, -0.300), (0.690, 0.245), (0.395, 0.245)]
    b.loft([[(x, y, z) for y, z in sec] for x in (-0.118, 0.118)], sw("powder"))
    b.poly([(-0.100, 0.7035, -0.305), (0.100, 0.7035, -0.305), (0.100, 0.7785, -0.474), (-0.100, 0.7785, -0.474)], region("switches", [(0, 0), (1, 0), (1, 1), (0, 1)]), (0, 1, 0.4))
    b.rbox((-0.105, 0.690, 0.020), (0.105, 0.760, 0.235), 0.018, sw("seatside"))     # arm rest
    for x in (-0.048, 0.048):
        b.lathe((x, 0.690, -0.055), (0, 1, 0), [(0.0, 0.043), (0.011, 0.038), (0.003, 0.034), (0.002, 0.0)], 8, sw("dashlow"))
    b.rbox((0.126, 0.700, -0.430), (0.160, 0.785, -0.390), 0.010, sw("gun"))
    b.tube([(0.143, 0.700, -0.41), (0.150, 0.58, -0.38), (0.135, 0.50, -0.45), (0.120, 0.58, -0.54)], 0.005, sw("gun"), 4, caps=False)

    # MDC: rugged laptop on a swing arm, turned to the driver
    b.tube([(0.07, 0.72, -0.43), (0.07, 0.905, -0.43), (0.045, 0.925, -0.43)], 0.017, sw("steel"), 6)
    b.xf = base @ mat4(ry=-30, t=(0.045, 0.940, -0.415))
    b.rbox((-0.150, -0.016, -0.115), (0.150, 0.016, 0.120), 0.008, sw("pc"))
    b.poly([(-0.138, 0.0168, 0.108), (0.138, 0.0168, 0.108), (0.138, 0.0168, -0.095), (-0.138, 0.0168, -0.095)], region("keys", [(0, 0), (1, 0), (1, 1), (0, 1)]), (0, 1, 0))
    b.xf = b.xf @ mat4(rx=-17, t=(0, 0.014, -0.112))
    b.rbox((-0.150, 0.0, -0.016), (0.150, 0.215, 0.010), 0.008, sw("pc"), end=0.005)
    b.poly([(-0.132, 0.020, 0.0112), (0.132, 0.020, 0.0112), (0.132, 0.196, 0.0112), (-0.132, 0.196, 0.0112)], region("screen", [(0, 0), (1, 0), (1, 1), (0, 1)], "Emissive"), (0, 0, 1))
    b.xf = base

    # Prisoner partition: steel kick panel, tube frame, welded wire window, long-gun rack
    zp = 0.425

    def half(y):
        return float(np.interp(y, (0.4, 1.14, 1.62), (0.835, 0.835, 0.655)))
    for d in (-0.007, 0.007):
        b.poly([(-half(0.4), 0.40, zp + d), (half(0.4), 0.40, zp + d), (half(1.06), 1.06, zp + d), (-half(1.06), 1.06, zp + d)], sw("powder"), (0, 0, d))
    frame = [(-half(1.06), 1.06, zp), (half(1.06), 1.06, zp), (half(1.14), 1.14, zp), (half(1.60), 1.60, zp), (-half(1.60), 1.60, zp), (-half(1.14), 1.14, zp)]
    b.tube(frame, 0.0155, sw("powder"), 5, closed=True)
    b.tube([(0, 1.06, zp), (0, 1.60, zp)], 0.013, sw("powder"), 5, caps=False)
    w = 0.0028
    for x in np.arange(-0.80, 0.801, 0.0667):
        top = 1.595 if abs(x) < half(1.595) else 1.14 + (half(1.14) - abs(x)) / (half(1.14) - half(1.60)) * 0.46
        for f in (-1, 1):
            b.poly([(x - w, 1.065, zp + f * 0.0005), (x + w, 1.065, zp + f * 0.0005), (x + w, top, zp + f * 0.0005), (x - w, top, zp + f * 0.0005)], sw("mesh"), (0, 0, f))
    for y in np.arange(1.120, 1.59, 0.0667):
        for f in (-1, 1):
            b.poly([(-half(y), y - w, zp + f * 0.0012), (half(y), y - w, zp + f * 0.0012), (half(y), y + w, zp + f * 0.0012), (-half(y), y + w, zp + f * 0.0012)], sw("mesh"), (0, 0, f))
    for x, ln in ((-0.030, 0.74), (0.034, 0.66)):
        b.tube([(x, 0.78, zp - 0.055), (x, 0.78 + ln, zp - 0.055)], 0.010, sw("gun"), 5)
        b.box((x - 0.018, 0.76, zp - 0.085), (x + 0.018, 1.04, zp - 0.038), sw("gun"))
    b.box((-0.07, 1.09, zp - 0.075), (0.07, 1.125, zp - 0.02), sw("steel"), skip="+z")

    # Moulded detainee bench: two scooped seats in one polymer shell
    xs = np.linspace(-0.80, 0.80, 11)
    prof = [(0.40, 0.700), (0.630, 0.690), (0.660, 0.730), (0.640, 0.900), (0.650, 1.040), (0.760, 1.100), (1.000, 1.155), (1.190, 1.195), (1.210, 1.260)]
    P = np.zeros((len(prof), len(xs), 3))
    for i, (y, z) in enumerate(prof):
        for j, x in enumerate(xs):
            hollow = math.sin(PI * abs(x) / 0.80) ** 2
            dy = -0.050 * hollow * (i in (3, 4)) - 0.012 * hollow * (i == 2)
            dz = 0.055 * hollow * (i in (5, 6)) + 0.015 * hollow * (i == 7)
            P[i, j] = (x, y + dy, z + dz)
    b.grid(P, sw("bench"), out=(0, 0.5, -0.8))
    b.poly([(-0.80, 0.86, 1.262), (0.80, 0.86, 1.262), (0.80, 1.19, 1.262), (-0.80, 1.19, 1.262)], sw("bench"), (0, 0, 1))
    for s in (-1, 1):                                                                # orange seat belts
        b.loft([[(s * 0.62 + d, y, z) for d in (-0.022, 0.022)] + [(s * 0.62 + d, y + 0.004, z - 0.004) for d in (0.022, -0.022)] for y, z in ((0.64, 1.00), (0.86, 1.085), (1.20, 1.175))], sw("belt"), caps=False)
    # Cargo: rear cage, equipment cases, medical bag
    for x in np.arange(-0.66, 0.67, 0.12):
        for f in (-1, 1):
            b.poly([(x - 0.004, 1.17, 1.245 + f * 0.0005), (x + 0.004, 1.17, 1.245 + f * 0.0005), (x + 0.004, 1.57, 1.245 + f * 0.0005), (x - 0.004, 1.57, 1.245 + f * 0.0005)], sw("mesh"), (0, 0, f))
    b.tube([(-0.80, 1.19, 1.25), (-0.66, 1.58, 1.25), (0.66, 1.58, 1.25), (0.80, 1.19, 1.25)], 0.014, sw("powder"), 5, closed=True)
    b.rbox((-0.66, 0.862, 1.46), (-0.02, 1.12, 1.96), 0.020, sw("powder"))
    b.rbox((0.08, 0.862, 1.52), (0.62, 1.06, 1.92), 0.030, sw("case"))
    b.rbox((0.12, 1.062, 1.60), (0.50, 1.15, 1.86), 0.030, sw("belt"))
    # Interior mirror and sun visors
    b.rbox((-0.115, 1.515, -0.535), (0.115, 1.575, -0.505), 0.016, sw("trim"))
    for x in (DRV, -DRV):
        b.box((x - 0.17, 1.590, -0.36), (x + 0.17, 1.602, -0.22), sw("headliner"), skip="+y")
    b.xf = np.eye(4)


def emit_body(b):
    emit_band(b)
    emit_hood(b)
    emit_greenhouse(b)
    emit_wells(b)
    emit_underbody(b)
    emit_mirrors(b)
    emit_cabin(b)


# =============================================================================
# POLICE EQUIPMENT
# =============================================================================

def emit_push_bumper(b):
    b.tag = "push bumper"
    k = sw("powder")
    prof = [(0.350, -2.585), (0.370, -2.650), (0.440, -2.690), (0.640, -2.700), (0.900, -2.688), (1.015, -2.645), (1.035, -2.590), (1.005, -2.560), (0.900, -2.618), (0.640, -2.628), (0.450, -2.620), (0.385, -2.560)]
    front = prof[1:6]
    for s in (-1, 1):
        xc = s * 0.265
        # The section is hollow-sided, so build it as a strip of four-cornered slices
        rear = [prof[0], prof[10], prof[9], prof[8], prof[7]]
        rings = []
        for (y0, z0), (y1, z1) in zip(front, rear):
            rings.append([(xc - 0.030, y0, z0), (xc + 0.030, y0, z0), (xc + 0.030, y1, z1), (xc - 0.030, y1, z1)])
        b.loft(rings, k)
        pad = []                                                                     # ribbed rubber pad on the face
        for (y, z), d in zip(front, (0.004, 0.022, 0.024, 0.022, 0.006)):
            pad.append([(xc - 0.027, y, z + 0.004), (xc - 0.018, y, z - d), (xc + 0.018, y, z - d), (xc + 0.027, y, z + 0.004)])
        b.loft(pad, sw("rubber"))
        for y, z0 in ((0.420, -2.635), (0.600, -2.650)):                              # brackets back to the frame rails
            b.box((xc - 0.012, y, z0), (xc + 0.012, y + 0.055, -2.42), k, skip="-z+z")
        # Headlamp wrap: upper and lower bars joined at the fender
        up = [(s * 0.285, 0.948, -2.650), (s * 0.52, 0.956, -2.620), (s * 0.73, 0.962, -2.550), (s * 0.885, 0.962, -2.420), (s * 0.958, 0.940, -2.265), (s * 0.972, 0.860, -2.190),
              (s * 0.965, 0.720, -2.225), (s * 0.900, 0.625, -2.400), (s * 0.740, 0.600, -2.545), (s * 0.52, 0.590, -2.630), (s * 0.285, 0.585, -2.660)]
        b.tube(up, 0.0185, k, 6, caps=False)
        b.tube([(s * 0.63, 0.958, -2.585), (s * 0.63, 0.594, -2.592)], 0.013, k, 6, caps=False)
    # Channel crossbar with the lettered plate, top tube, lower skid
    bar = [(0.500, -2.632), (0.505, -2.664), (0.520, -2.674), (0.622, -2.674), (0.637, -2.664), (0.642, -2.632)]
    b.loft([[(x, y, z) for y, z in bar] for x in (-0.236, 0.236)], k, caps=False)
    b.poly([(0.20, 0.520, -2.6755), (-0.20, 0.520, -2.6755), (-0.20, 0.622, -2.6755), (0.20, 0.622, -2.6755)], region("police", [(0, 0), (1, 0), (1, 1), (0, 1)]), (0, 0, -1))
    b.tube([(-0.24, 0.965, -2.630), (0.24, 0.965, -2.630)], 0.021, k, 7, caps=False)
    b.tube([(-0.24, 0.400, -2.632), (0.24, 0.400, -2.632)], 0.019, k, 6, caps=False)
    b.tube([(-0.24, 0.790, -2.650), (0.24, 0.790, -2.650)], 0.016, k, 7, caps=False)


# Lightbar: centre line of the V in plan, driver side; mirrored for the passenger side
BAR_Y0, BAR_Y1 = 1.748, HEIGHT
BAR_PATH = np.array([(-0.655, 0.085), (-0.600, 0.040), (-0.330, -0.140), (-0.060, -0.285), (0.060, -0.285), (0.330, -0.140), (0.600, 0.040), (0.655, 0.085)])
BAR_HALF = np.array((0.040, 0.105, 0.120, 0.120, 0.120, 0.120, 0.105, 0.040))


def bar_rings(prof, shrink=0.0):
    """Section [(across -1..1, y)] swept along the V. Sections stay parallel to Z, as on the real housing."""
    return [[(x, y, z + a * (h - shrink)) for a, y in prof] for (x, z), h in zip(BAR_PATH, BAR_HALF)]


def emit_lightbar(b):
    b.tag = "lightbar"
    y0, y1 = BAR_Y0, BAR_Y1
    b.loft(bar_rings([(-0.90, y0), (-1.0, y0 + 0.008), (-1.0, y0 + 0.020), (1.0, y0 + 0.020), (1.0, y0 + 0.008), (0.90, y0)]), sw("tray"))
    b.loft(bar_rings([(-0.97, y0 + 0.0201), (-0.94, y1 - 0.013), (-0.76, y1), (0.76, y1), (0.94, y1 - 0.013), (0.97, y0 + 0.0201)]), flat("ClearLens"))
    # Spine that carries the modules, takedown lamps at the apex and alley lamps at the ends
    b.loft(bar_rings([(-0.50, y0 + 0.020), (-0.47, y1 - 0.012), (0.47, y1 - 0.012), (0.50, y0 + 0.020)])[1:-1], sw("tray"))
    for s in (-1, 1):
        b.box((s * 0.031 - 0.026, y0 + 0.025, -0.388), (s * 0.031 + 0.026, y1 - 0.018, -0.342), sw("reflector"), skip="+z", faces={"-z": sw("drl")})
        b.box((min(s * 0.612, s * 0.632), y0 + 0.026, 0.032), (max(s * 0.612, s * 0.632), y1 - 0.020, 0.096), sw("drl"), skip="-y")
        x = s * 0.50                                                                 # mounting feet with gutter straps
        z = -0.025
        yr, k = roof_y(x, z), sw("powder")
        b.loft([[(x + a, yr - 0.004, z + c) for a, c in ((-0.045, -0.05), (0.045, -0.05), (0.045, 0.05), (-0.045, 0.05))],
                [(x + a, y0 + 0.006, z + c) for a, c in ((-0.030, -0.035), (0.030, -0.035), (0.030, 0.035), (-0.030, 0.035))]], k, caps=False)
        b.loft([[(s * 0.545, roof_y(0.545, z) + 0.004, z + c) for c in (-0.018, 0.018)] + [(s * 0.545, roof_y(0.545, z) - 0.002, z + c) for c in (0.018, -0.018)],
                [(s * 0.700, 1.679, z + c) for c in (-0.018, 0.018)] + [(s * 0.695, 1.668, z + c) for c in (0.018, -0.018)]], k)


def led_module(b, c, along, out, w, h, d, mat, cells=1, back=False):
    """Dark-framed module with a stepped lens. c: centre of the back face, along/out: unit directions in plan."""
    a, o, up = np.array(along, float), np.array(out, float), np.array((0, 1.0, 0))
    a, o = a / np.linalg.norm(a), o / np.linalg.norm(o)
    c = np.array(c, float)
    base = [c + a * i * w / 2 + up * j * h / 2 for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    face = [c + o * d + a * i * (w / 2 - 0.004) + up * j * (h / 2 - 0.004) for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    b.loft([base, face], flat(mat), caps=False)
    if back:
        b.poly(base, flat(mat), -o)
    for k in range(cells):
        f0, f1 = k / cells, (k + 1) / cells
        q = [lerp(face[0], face[1], f0), lerp(face[0], face[1], f1), lerp(face[3], face[2], f1), lerp(face[3], face[2], f0)]
        m = np.mean(q, 0) + o * 0.005                                                # each LED cell is a shallow pyramid: it catches light when unlit
        for i in range(4):
            b.poly([q[i], q[(i + 1) % 4], m], flat(mat), o)


def emit_strobes(s):
    """All modules of one side. s = -1 driver / red, +1 passenger / blue."""
    mat = "StrobeRed" if s < 0 else "StrobeBlue"

    def go(b):
        b.tag = "strobes"
        yc, h = (BAR_Y0 + 0.022 + BAR_Y1 - 0.018) / 2, BAR_Y1 - 0.018 - BAR_Y0 - 0.022
        p = mir(np.stack((BAR_PATH[4:7, 0], np.full(3, yc), BAR_PATH[4:7, 1]), 1), s)
        half = BAR_HALF[4:7]
        for face in (-1, 1):                                                         # 5 modules facing forward and 5 facing back
            for k in range(5):
                t = 2 * (k + 0.5) / 5
                i = min(int(t), 1)
                c = lerp(p[i], p[i + 1], t - i)
                hw = lerp(half[i], half[i + 1], t - i)
                along = p[i + 1] - p[i]
                out = np.array((-along[2], 0, along[0])) * s * face
                c = c + (0, 0, face * hw * 0.45)
                led_module(b, c, along, out, 0.108, h, 0.028, mat, 2)
        led_module(b, (s * 0.575, yc, 0.038), (0, 0, 1), (s, 0, 0), 0.060, h * 0.9, 0.020, mat, 1)
        led_module(b, (s * 0.400, 0.815, -2.455), (1, 0, 0), (s * 0.06, 0, -1), 0.125, 0.030, 0.026, mat, 3)       # grille
        led_module(b, (s * 0.130, 0.715, -2.636), (1, 0, 0), (0, 0, -1), 0.120, 0.030, 0.024, mat, 3)              # push bumper
        led_module(b, (s * 1.060, 1.1385, -0.860), (1, 0, -0.1), (0, 0, -1), 0.090, 0.014, 0.040, mat, 2)          # under the mirror
        led_module(b, (s * 0.975, 0.965, -1.965), (0, 0, 1), (s, 0, 0), 0.085, 0.024, 0.014, mat, 2)               # fender intersection light
        for k in range(3):                                                           # rear deck, behind the backlight
            led_module(b, (s * (0.090 + 0.135 * k), 1.500, 2.045 - 0.012 * k), (1, 0, 0), (0, 0, 1), 0.120, 0.034, 0.024, mat, 2, back=True)
        led_module(b, (s * 0.275, 0.640, 2.446), (1, 0, 0), (0, 0, 1), 0.120, 0.026, 0.026, mat, 3)                # above the rear bumper
    return go


# =============================================================================
# WHEELS
# =============================================================================

def emit_wheel(s):
    """Authored around the axle; x grows outboard (s = side)."""
    def go(b):
        b.tag = "wheel"
        b.xf = np.eye(4)
        b.xf[:3, 3] = b.pivot
        n, r = 30, WHEEL_R
        ax = (s, 0, 0)

        def polar(name, rad):
            return region_fn(name, lambda p: np.stack((0.5 - s * p[:, 2] / rad / 2, 0.5 + p[:, 1] / rad / 2), 1))
        wall = polar("sidewall", r)
        prof = [(-0.098, 0.236), (-TYRE_HW, 0.315), (-0.096, r), (0.094, r), (0.117, 0.350), (TYRE_HW, 0.300), (0.119, 0.258), (0.104, 0.232)]

        def tread(p):
            a = np.arctan2(p[:, 1], p[:, 2])
            a = np.where(a - a[0] > PI, a - 2 * PI, np.where(a - a[0] < -PI, a + 2 * PI, a)) * n / (2 * PI)
            a = a - math.floor(a.min() + 1e-6)
            k = 0.33
            return np.stack((s * p[:, 0] / 0.20 + 0.5, a * k), 1)
        b.lathe((0, 0, 0), ax, prof, n, [sw("rubber"), wall, region_fn("tread", tread), wall, wall, wall, wall])
        rim = sw("rim")
        b.lathe((0, 0, 0), ax, [(0.104, 0.232), (0.094, 0.213), (-0.098, 0.206)], n, rim)
        # Pressed steel disc with five wide vents
        R = [(0.094, 0.213), (0.060, 0.190), (0.071, 0.112), (0.080, 0.074), (0.077, 0.040)]

        def ring(i, j):
            a, t = R[i], -PI / 2 + 2 * PI * j / n
            return np.array((s * a[0], a[1] * math.sin(t), a[1] * math.cos(t)))
        for i in range(4):
            for j in range(n):
                if i == 1 and j % 6 in (1, 2, 3, 4):
                    continue
                q = [ring(i, j), ring(i, j + 1), ring(i + 1, j + 1), ring(i + 1, j)]
                b.poly(q, rim, (s, 0, 0))
        for k in range(5):
            j0 = 6 * k + 1
            loop = [ring(1, j) for j in range(j0, j0 + 5)] + [ring(2, j) for j in range(j0 + 4, j0 - 1, -1)]
            recess(b, loop, (-s, 0, 0), 0.016, rim)
            t = -PI / 2 + 2 * PI * (k + 0.5 / 5) / 5
            c = (0.078, 0.0575 * math.sin(t), 0.0575 * math.cos(t))
            b.lathe((s * c[0], c[1], c[2]), ax, [(0.0, 0.0125), (0.018, 0.0105), (0.022, 0.0)], 5, sw("chrome"))
        b.lathe((0, 0, 0), ax, [(0.077, 0.0425), (0.097, 0.0395), (0.105, 0.029), (0.107, 0.0)], 10, sw("chrome"))
        # Ventilated rotor: turns with the wheel, the caliper stays on the body
        b.lathe((0, 0, 0), ax, [(-0.030, 0.168), (-0.002, 0.168), (-0.002, 0.098), (0.040, 0.094), (0.040, 0.0)], 15,
                [sw("cast"), polar("rotor", 0.168), sw("cast"), sw("cast")])
        b.xf = np.eye(4)
    return go


def build_parts():
    parts = []
    for name, pivot, emit in (("Body", (0, 0, 0), emit_body), ("Push_Bumper", (0, 0, 0), emit_push_bumper), ("Cab_Lightbar", (0, 0, 0), emit_lightbar),
                              ("Strobe_Red", (0, 0, 0), emit_strobes(-1)), ("Strobe_Blue", (0, 0, 0), emit_strobes(1)),
                              ("Wheel_FL", (-WHEEL_X, WHEEL_R, AXLE_F), emit_wheel(-1)), ("Wheel_FR", (WHEEL_X, WHEEL_R, AXLE_F), emit_wheel(1)),
                              ("Wheel_RL", (-WHEEL_X, WHEEL_R, AXLE_R), emit_wheel(-1)), ("Wheel_RR", (WHEEL_X, WHEEL_R, AXLE_R), emit_wheel(1))):
        m = Mesh(name, pivot)
        emit(m)
        parts.append(m)
    return parts


def report(parts):
    total = 0
    for m in parts:
        P = np.array(m.p).reshape(-1, 3)
        total += m.tris()
        split = ", ".join(f"{k} {v}" for k, v in m.tally.items()) if len(m.tally) > 1 else ""
        print(f"    {m.name:13s} {m.tris():6,d} tris  x {P[:, 0].min():+.3f}..{P[:, 0].max():+.3f}  y {P[:, 1].min():+.3f}..{P[:, 1].max():+.3f}  z {P[:, 2].min():+.3f}..{P[:, 2].max():+.3f}  {split}")
    print(f"    {'TOTAL':13s} {total:6,d} tris")
    return total


# =============================================================================
# BLENDER: materials, export, checks on the exported file, studio sheet
# =============================================================================

TMP = None
# traffic_manager.gd turns every "...glass..." material into opaque privacy glass except those that begin with
# "TriMetTintedGlass" (vehicles with a cabin worth looking into), and vehicle_crash_physics.gd shatters surfaces whose name
# contains "Glass". This name keeps the cabin visible in traffic and the panes breakable.
MATERIAL_NAMES = {"Glass": "TriMetTintedGlass_PPB"}


def g2b(p):
    """Godot Y-up -> Blender Z-up."""
    p = np.asarray(p, float)
    return np.stack((p[..., 0], -p[..., 2], p[..., 1]), -1)


def packed_image(name, rgb, data):
    """Save -> reload -> pack: an image packed straight after foreach_set is exported black by Blender 5.3."""
    path = TMP / f"{name}.png"
    h, w, _ = rgb.shape
    gen = bpy.data.images.new(name + "_gen", w, h, alpha=False)
    px = np.ones((h, w, 4), np.float32)
    px[..., :3] = np.flipud(np.clip(rgb, 0, 1))
    gen.pixels.foreach_set(px.ravel())
    gen.update()
    gen.filepath_raw, gen.file_format = str(path), "PNG"
    gen.save()
    bpy.data.images.remove(gen)
    img = bpy.data.images.load(str(path))
    img.name = name
    if data:
        img.colorspace_settings.name = "Non-Color"
    img.pack()
    return img


def build_materials():
    tex = build_atlas()
    img = {k: packed_image("v16_ppb_" + k, v, k != "albedo") for k, v in tex.items()}
    mats = {}

    def new(key, cull=True):
        m = bpy.data.materials.new(MATERIAL_NAMES.get(key, "PPB_" + key))
        m.use_nodes = True
        m.use_backface_culling = cull
        mats[key] = m
        return m, m.node_tree, next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")

    def sample(nt, k):
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = img[k]
        return t.outputs["Color"]
    for key in ("Paint", "Atlas", "Emissive"):
        _, nt, b = new(key)
        col = sample(nt, "albedo")
        nt.links.new(col, b.inputs["Base Color"])
        sep = nt.nodes.new("ShaderNodeSeparateColor")
        nt.links.new(sample(nt, "orm"), sep.inputs["Color"])
        nt.links.new(sep.outputs["Green"], b.inputs["Roughness"])
        nt.links.new(sep.outputs["Blue"], b.inputs["Metallic"])
        if key == "Emissive":
            nt.links.new(col, b.inputs["Emission Color"])
            b.inputs["Emission Strength"].default_value = 1.5
            continue
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nt.links.new(sample(nt, "normal"), nm.inputs["Color"])
        nt.links.new(nm.outputs["Normal"], b.inputs["Normal"])
        if key == "Paint":
            b.inputs["Coat Weight"].default_value, b.inputs["Coat Roughness"].default_value = 1.0, 0.04
    for key, col, alpha, ro in (("Glass", (0.020, 0.027, 0.030), 0.38, 0.06), ("ClearLens", (0.80, 0.86, 0.92), 0.14, 0.05)):
        m, nt, b = new(key, cull=False)
        b.inputs["Base Color"].default_value = (*col, 1)
        b.inputs["Alpha"].default_value = alpha
        b.inputs["Roughness"].default_value, b.inputs["Metallic"].default_value = ro, 0.0
        m.surface_render_method = "BLENDED"
    for key, col in (("StrobeRed", (0.90, 0.010, 0.012)), ("StrobeBlue", (0.010, 0.085, 0.95))):
        _, nt, b = new(key)
        b.inputs["Base Color"].default_value = (*col, 1)
        b.inputs["Emission Color"].default_value = (*col, 1)
        b.inputs["Emission Strength"].default_value = 1.6
        b.inputs["Roughness"].default_value = 0.18
    return mats


def make_object(part, mats, root):
    v, t, nr, uv, mi = part.finish()
    me = bpy.data.meshes.new(part.name)
    me.from_pydata(g2b(v - part.pivot).tolist(), [], t.tolist())
    for k in part.mats:
        me.materials.append(mats[k])
    me.polygons.foreach_set("use_smooth", [True] * len(t))                           # creases are already split
    me.polygons.foreach_set("material_index", mi.astype(np.int32))
    layer = me.uv_layers.new(name="UVMap")
    layer.data.foreach_set("uv", uv.reshape(-1).astype(np.float32))
    me.update()
    assert len(me.polygons) == len(t), part.name
    if hasattr(me, "normals_split_custom_set"):
        me.normals_split_custom_set(g2b(nr)[t.reshape(-1)].tolist())
    ob = bpy.data.objects.new(part.name, me)
    ob.location = g2b(part.pivot).tolist()
    ob.parent = root
    ob.hide_render = False
    bpy.context.scene.collection.objects.link(ob)
    return ob


def build():
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob)
    parts = build_parts()
    report(parts)
    mats = build_materials()
    root = bpy.data.objects.new("v15_ppb_interceptor", None)
    bpy.context.scene.collection.objects.link(root)
    for m in parts:
        make_object(m, mats, root)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", export_yup=True, export_materials="EXPORT", export_tangents=False)


def check_file():
    """Everything here is measured on the exported GLB."""
    data = OUT.read_bytes()
    jl = struct.unpack_from("<I", data, 12)[0]
    g = json.loads(data[20:20 + jl])
    blob = data[20 + jl + 8:]
    nodes = {n["name"]: n for n in g["nodes"]}
    missing = [n for n in REQUIRED if "mesh" not in nodes.get(n, {})]
    assert not missing, f"missing nodes: {missing}"
    tris, lo, hi, box = 0, np.full(3, 1e9), np.full(3, -1e9), {}
    for name, node in nodes.items():
        if "mesh" not in node:
            continue
        off = np.array(node.get("translation", (0, 0, 0)), float)
        a, c = np.full(3, 1e9), np.full(3, -1e9)
        for p in g["meshes"][node["mesh"]]["primitives"]:
            tris += g["accessors"][p["indices"]]["count"] // 3
            acc = g["accessors"][p["attributes"]["POSITION"]]
            a, c = np.minimum(a, acc["min"]), np.maximum(c, acc["max"])
        box[name] = (off, a, c)
        lo, hi = np.minimum(lo, off + a), np.maximum(hi, off + c)
    print(f"\n  {OUT.name}: {OUT.stat().st_size:,} bytes, {tris:,} tris, {len(box)} mesh nodes, {len(g['materials'])} materials")
    print(f"    x {lo[0]:+.3f}..{hi[0]:+.3f}   y {lo[1]:+.6f}..{hi[1]:.3f}   z {lo[2]:+.3f}..{hi[2]:+.3f}")
    assert MIN_TRIS <= tris <= MAX_TRIS, tris
    assert abs(lo[1]) < 0.002, lo[1]
    assert abs(box["Cab_Lightbar"][2][1] - HEIGHT) < 0.003, "lightbar height"
    assert abs(box["Body"][1][2] + HL) < 0.01 and abs(box["Body"][2][2] - HL) < 0.01, "body length"
    for n, x, z in (("Wheel_FL", -WHEEL_X, AXLE_F), ("Wheel_FR", WHEEL_X, AXLE_F), ("Wheel_RL", -WHEEL_X, AXLE_R), ("Wheel_RR", WHEEL_X, AXLE_R)):
        off, a, c = box[n]
        assert np.allclose(off, (x, WHEEL_R, z), atol=1e-4), (n, off)
        assert np.allclose((a[1], c[1], a[2] + c[2]), (-WHEEL_R, WHEEL_R, 0), atol=0.003), f"{n} is not centred on its axle"
    assert box["Strobe_Red"][2][0] < 0 < box["Strobe_Blue"][1][0], "red belongs on the driver side, blue on the passenger side"
    assert next(m for m in g["materials"] if m["name"] == MATERIAL_NAMES["Glass"])["alphaMode"] == "BLEND"
    assert len(g["images"]) >= 3, "albedo, normal and ORM expected"
    for i, im in enumerate(g["images"]):
        bv = g["bufferViews"][im["bufferView"]]
        png = TMP / f"check_{i}.png"
        png.write_bytes(blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]])
        img = bpy.data.images.load(str(png))
        img.colorspace_settings.name = "Non-Color"
        px = np.empty(len(img.pixels), np.float32)
        img.pixels.foreach_get(px)
        rgb = px.reshape(-1, img.channels)[:, :3] * 255
        print(f"    PNG {im.get('name', i)!s:20s} {img.size[0]}x{img.size[1]}  max RGB {rgb.max():5.1f}  mean {rgb.mean():5.1f}")
        assert rgb.max() >= MIN_PEAK and tuple(img.size) == (N, N), im.get("name")
        bpy.data.images.remove(img)
    print("    nodes: " + ", ".join(sorted(box)))


VIEWS = (   # name, camera, target, lens, near clip (cuts the near side of the cabin away for the interior view)
    ("front_34", (-4.15, 1.75, -5.55), (-0.05, 0.80, -0.35), 42, 0.05),
    ("rear_34", (4.15, 1.85, 5.55), (0.05, 0.82, 0.35), 42, 0.05),
    ("side_profile", (-9.4, 1.25, 0.0), (0.0, 0.86, 0.0), 58, 0.05),
    ("interior_detail", (-1.75, 2.00, 0.05), (0.05, 0.95, -0.28), 30, 1.15),
)


def render(folder):
    """Four Cycles studio views of the re-imported GLB and a 2 x 2 contact sheet."""
    folder.mkdir(parents=True, exist_ok=True)
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob)
    bpy.ops.import_scene.gltf(filepath=str(OUT))
    for ob in bpy.data.objects:
        ob.hide_render = False
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.samples, sc.cycles.use_denoising = 32, True
    sc.cycles.transparent_max_bounces = 24
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 512, 384, 100
    sc.render.image_settings.file_format = "PNG"
    sc.view_settings.view_transform = "Standard"
    world = bpy.data.worlds.new("studio")
    sc.world = world
    world.use_nodes = True
    bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs[0].default_value, bg.inputs[1].default_value = (0.55, 0.58, 0.62, 1), 0.42
    for m in bpy.data.materials:                                                     # Cycles ignores culling; the game does not
        if m.node_tree and m.use_backface_culling:
            nt = m.node_tree
            out = next((n for n in nt.nodes if n.type == "OUTPUT_MATERIAL"), None)
            if out is None or not out.inputs["Surface"].links:
                continue
            mx, tr, geo = nt.nodes.new("ShaderNodeMixShader"), nt.nodes.new("ShaderNodeBsdfTransparent"), nt.nodes.new("ShaderNodeNewGeometry")
            src = out.inputs["Surface"].links[0].from_socket
            nt.links.new(geo.outputs["Backfacing"], mx.inputs[0])
            nt.links.new(src, mx.inputs[1])
            nt.links.new(tr.outputs[0], mx.inputs[2])
            nt.links.new(mx.outputs[0], out.inputs["Surface"])

    def aim(ob, pos, at):
        ob.location = g2b(pos).tolist()
        ob.rotation_euler = (Vector(g2b(at).tolist()) - ob.location).to_track_quat("-Z", "Y").to_euler()

    def area(name, pos, at, size, power):
        li = bpy.data.lights.new(name, "AREA")
        li.shape, li.size, li.size_y, li.energy = "RECTANGLE", size[0], size[1], power
        ob = bpy.data.objects.new(name, li)
        sc.collection.objects.link(ob)
        ob.visible_camera = False                                                    # softboxes show in the paint, not in the frame
        aim(ob, pos, at)
        return ob
    area("key", (-5.0, 4.6, -4.6), (0, 0.8, 0), (4.5, 2.2), 620)
    area("fill", (6.0, 3.2, -1.5), (0, 0.8, 0), (5.0, 2.0), 330)
    area("back", (2.5, 4.4, 6.2), (0, 0.8, 0), (4.5, 2.2), 560)
    area("top", (0, 5.2, 0), (0, 0, 0.001), (1.6, 6.0), 260)
    cabin = area("cabin", (0.35, 1.56, -0.10), (-0.05, 0.6, 0.0), (0.5, 0.5), 7)
    floor = bpy.data.meshes.new("studio_floor")
    floor.from_pydata([(-40, -40, 0), (40, -40, 0), (40, 40, 0), (-40, 40, 0)], [], [(0, 1, 2, 3)])
    gm = bpy.data.materials.new("studio_floor")
    gm.use_nodes = True
    p = next(n for n in gm.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    p.inputs["Base Color"].default_value, p.inputs["Roughness"].default_value = (0.36, 0.37, 0.38, 1), 0.55
    floor.materials.append(gm)
    sc.collection.objects.link(bpy.data.objects.new("studio_floor", floor))
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    sheet = np.ones((768, 1024, 4), np.float32)
    for i, (name, pos, at, lens, near) in enumerate(VIEWS):
        aim(cam, pos, at)
        cam.data.lens, cam.data.clip_start, cam.data.clip_end = lens, near, 200
        cabin.hide_render = name != "interior_detail"
        path = folder / f"{name}.png"
        sc.render.filepath = str(path)
        bpy.ops.render.render(write_still=True)
        img = bpy.data.images.load(str(path))
        px = np.empty(len(img.pixels), np.float32)
        img.pixels.foreach_get(px)
        px = px.reshape(img.size[1], img.size[0], img.channels)
        y = 384 if i < 2 else 0                                                      # Blender stores rows bottom up
        sheet[y:y + 384, (i % 2) * 512:(i % 2) * 512 + 512, :3] = px[..., :3]
        bpy.data.images.remove(img)
    img = bpy.data.images.new("sheet", 1024, 768, alpha=False)
    img.pixels.foreach_set(sheet.ravel())
    img.update()
    img.filepath_raw, img.file_format = str(folder / "sheet.png"), "PNG"
    img.save()
    print(f"  inspection sheet: {folder / 'sheet.png'}")


def dry_run():
    parts = build_parts()
    total = report(parts)
    assert {m.name for m in parts} == set(REQUIRED)
    assert MIN_TRIS <= total <= MAX_TRIS, total
    assert abs(min(np.array(m.p)[..., 1].min() for m in parts)) < 0.002
    for m in parts:
        v, t, nr, uv, _ = m.finish()
        assert np.isfinite(v).all() and np.isfinite(nr).all() and np.isfinite(uv).all(), m.name
    for k, v in build_atlas().items():
        print(f"    {k:7s} {v.shape[1]}x{v.shape[0]}  max RGB {v.max() * 255:.0f}  mean {v.mean() * 255:.1f}")
        assert np.isfinite(v).all() and v.max() * 255 >= MIN_PEAK, k
    print("  dry run passed (no Blender, nothing written)")


def main():
    global TMP
    argv = sys.argv[1:]
    if "--dry-run" in argv:
        dry_run()
        return
    if bpy is None:
        sys.exit("Run this inside Blender, or pass --dry-run")
    folder = None
    if "--render" in argv:
        k = argv.index("--render") + 1
        assert k < len(argv), "--render needs a folder"
        folder = Path(argv[k])
    TMP = Path(tempfile.mkdtemp(prefix="v16ppb_", dir="/tmp"))
    try:
        build()
        check_file()
        if folder:
            render(folder)
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
    print("\n  v15_ppb_interceptor.glb verified")


if __name__ == "__main__":
    main()
