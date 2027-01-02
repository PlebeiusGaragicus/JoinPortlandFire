"""
V16 PORTLAND UTILITY METER KIT: the two meters on the side of every Portland house.

  NW_Natural_Gas_Meter    AC-250 class diaphragm meter (two cast lobes on a bolted centre flange, ribbed front cover,
                          four-dial index), black-iron riser, forged-brass wing-lock cock shown OPEN (lug in line with
                          the pipe), pancake regulator with a gooseneck vent, twin swivel unions on a meter bar, and the
                          house line turning straight back into the siding.
  NW_Gas_GlassDome        clear polycarbonate index cover.
  PGE_Electric_Meter_Set  ring-type NEMA 3R socket, stainless sealing ring with barrel lock, solid-state meter chassis
                          with LCD, 2 in rigid service mast, load-side conduit and grounding electrode conductor.
  PGE_Electric_GlassDome  clear meter cover.

Build:             /Applications/Blender.app/Contents/MacOS/Blender --background --python <this file>
Build and render:  ... --python <this file> -- --render /tmp/v16_meters_sheet
Geometry check:    any Python with NumPy: python3 <this file> --dry-run     (no bpy, writes nothing)

Writes ONLY godot_sim/assets_v4/v15_portland_utility_meters.glb (plus the sheet folder when asked).

Contract with safety_accountability_system.gd (metres, +Y up). It instances each mesh by node name, without the node
transform, at ground level on the wall line:
  * min_y = 0 is grade, z = 0 is the siding and +Z points away from the house;
  * a glass part shares the origin of its body;
  * the kit stays inside the 0.52 x 0.90 x 0.26 m gas collider, and the service mast ends at y = 1.85.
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
    import bmesh
except ImportError:                 # --dry-run outside Blender
    bpy = bmesh = None

sys.dont_write_bytecode = True
OUT = Path(__file__).resolve().parent.parent / "godot_sim/assets_v4/v15_portland_utility_meters.glb"
RENDER = Path(sys.argv[sys.argv.index("--render") + 1]) if "--render" in sys.argv else None
TMP = None                          # made by main()
MIN_TRIS, MAX_TRIS = 4000, 7500
MIN_PEAK = 230
W, H = 2048, 1024
DENSITY = 1500.0                    # texture pixels per metre on plain materials
SHARP_DEG = 38.0

GAS, GAS_GLASS = "NW_Natural_Gas_Meter", "NW_Gas_GlassDome"
PGE, PGE_GLASS = "PGE_Electric_Meter_Set", "PGE_Electric_GlassDome"
# Extent of body + glass in the GLB this one replaces, and how far the new kit may differ from it.
ENVELOPE = {
    GAS: ((-0.2236, 0.0, 0.0), (0.1650, 0.775, 0.240)),
    PGE: ((-0.1550, 0.0, 0.0), (0.1550, 1.850, 0.258)),
}
ENVELOPE_TOL = 0.02

# name: (x0, y0, x1, y1) in atlas pixels, y down
REGIONS = {
    "enamel":     (0, 0, 512, 512),          # gas meter castings, unwrapped from the front
    "socket":     (512, 0, 896, 512),        # powder-coated galvanised socket box
    "galv":       (896, 0, 1152, 512),       # hot-dip spangle: mast, straps, vent
    "iron":       (1152, 0, 1344, 512),      # painted black-iron pipe
    "gas_index":  (1344, 0, 2048, 400),
    "gas_badge":  (1344, 400, 1792, 512),
    "pge_tag":    (1792, 400, 1920, 512),
    "puck":       (1920, 400, 2048, 512),
    "elec_face":  (0, 512, 512, 1024),
    "warning":    (512, 512, 896, 768),
    "brass":      (896, 512, 1088, 768),
    "cast":       (1088, 512, 1344, 768),    # bare cast aluminium
    "stainless":  (1344, 512, 1536, 768),
    "black":      (1536, 512, 1728, 768),    # moulded plastic
    "pvc":        (1728, 512, 1888, 768),
    "copper":     (1888, 512, 2048, 768),
    "disk":       (512, 768, 768, 1024),
    "zinc":       (768, 768, 1024, 1024),    # bolts and screws
    "pge_plate":  (1024, 768, 1408, 896),
    "screen":     (1408, 768, 1536, 896),    # vent bug screen
}


# =============================================================================
# TEXTURES
# =============================================================================

def noise(h, w, len_y, len_x, seed):
    rng = np.random.default_rng(seed)
    f = np.fft.rfft2(rng.standard_normal((h, w)))
    ky = np.fft.fftfreq(h)[:, None] * len_y
    kx = np.fft.rfftfreq(w)[None, :] * len_x
    f *= np.exp(-2.0 * (ky ** 2 + kx ** 2))
    f[0, 0] = 0
    n = np.fft.irfft2(f, s=(h, w))
    return n / max(n.std(), 1e-9)


def sm(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


# Single-stroke lettering on a 4 x 6 grid: "xy" points, strokes split by "|".
_O, _P = "10 01 05 16 36 45 41 30 10", "00 06 36 45 44 33 03"
STROKES = {
    "A": "00 04 26 44 40|02 42", "B": _P + "|33 42 41 30 00", "C": "45 36 16 05 01 10 30 41", "D": "00 06 26 44 42 20 00",
    "E": "46 06 00 40|03 33", "F": "46 06 00|03 33", "G": "45 36 16 05 01 10 30 41 43 23", "H": "00 06|40 46|03 43",
    "I": "10 30|16 36|20 26", "J": "46 41 30 10 01", "K": "06 00|46 02|13 40", "L": "06 00 40", "M": "00 06 23 46 40",
    "N": "00 06 40 46", "O": _O, "P": _P, "Q": _O + "|22 40", "R": _P + "|23 40", "S": "45 36 16 05 04 13 33 42 41 30 10 01",
    "T": "06 46|26 20", "U": "06 01 10 30 41 46", "V": "06 20 46", "W": "06 10 24 30 46", "X": "00 46|06 40",
    "Y": "06 23 46|23 20", "Z": "06 46 00 40", "0": _O, "1": "15 26 20|10 30", "2": "05 16 36 45 44 00 40",
    "3": "05 16 36 45 44 33 13|33 42 41 30 10 01", "4": "30 36 02 42", "5": "46 06 03 33 42 41 30 10 01",
    "6": "45 36 16 05 01 10 30 41 42 33 03", "7": "06 46 10", "8": "13 04 05 16 36 45 44 33 13 02 01 10 30 41 42 33",
    "9": "01 10 30 41 45 36 16 05 04 13 43", "-": "13 33", "/": "00 46", ".": "20 20", "•": "23 23", "!": "26 22|20 20",
    "k": "06 00|34 01|12 30", "h": "06 00|03 14 24 33 30", " ": "",
}
SEVEN = {  # digit: lit segments, a b c d e f g
    "0": "abcdef", "1": "bc", "2": "abged", "3": "abgcd", "4": "fgbc", "5": "afgcd", "6": "afgedc", "7": "abc", "8": "abcdefg", "9": "abcdfg",
}
SEVEN_AT = {"a": (0, 2, 1, 2), "b": (1, 2, 1, 1), "c": (1, 1, 1, 0), "d": (0, 0, 1, 0), "e": (0, 1, 0, 0), "f": (0, 2, 0, 1), "g": (0, 1, 1, 1)}


class Canvas:
    """One atlas region being painted: colour, height (pixels), roughness, metalness, emission. y runs down."""

    def __init__(self, region, rgb, rough, metal):
        x0, y0, x1, y1 = REGIONS[region]
        self.w, self.h = x1 - x0, y1 - y0
        self.rgb = np.ones((self.h, self.w, 3)) * np.array(rgb, float)
        self.ht = np.zeros((self.h, self.w))
        self.rough = np.full((self.h, self.w), float(rough))
        self.metal = np.full((self.h, self.w), float(metal))
        self.emit = np.zeros((self.h, self.w, 3))
        self.yy, self.xx = np.mgrid[0:self.h, 0:self.w] + 0.5

    def noise(self, len_y, len_x, seed):
        return noise(self.h, self.w, len_y, len_x, seed)

    def tint(self, amount):
        self.rgb *= (1 + amount)[..., None]

    def paint(self, mask, rgb=None, lift=None, rough=None, metal=None, emit=None, box=None):
        ys, xs = box or (slice(None), slice(None))
        m = np.clip(mask, 0, 1)
        if rgb is not None:
            self.rgb[ys, xs] += (np.array(rgb, float) - self.rgb[ys, xs]) * m[..., None]
        if emit is not None:
            self.emit[ys, xs] += (np.array(emit, float) - self.emit[ys, xs]) * m[..., None]
        if lift is not None:
            self.ht[ys, xs] += lift * m
        for buf, val in ((self.rough, rough), (self.metal, metal)):
            if val is not None:
                buf[ys, xs] += (val - buf[ys, xs]) * m

    def rect(self, x0, y0, x1, y1, r=0.0, **kw):
        dx = np.abs(self.xx - (x0 + x1) / 2) - (x1 - x0) / 2 + r
        dy = np.abs(self.yy - (y0 + y1) / 2) - (y1 - y0) / 2 + r
        d = np.hypot(np.maximum(dx, 0), np.maximum(dy, 0)) + np.minimum(np.maximum(dx, dy), 0) - r
        self.paint(0.5 - d, **kw)

    def disc(self, cx, cy, r, inner=0.0, **kw):
        d = np.hypot(self.xx - cx, self.yy - cy)
        self.paint(np.minimum(r - d, d - inner if inner else 9.0) + 0.5, **kw)

    def lines(self, segs, width, **kw):
        """Anti-aliased strokes; each segment is (x0, y0, x1, y1)."""
        s = np.array(segs, float)
        pad = width + 2
        bx0, bx1 = int(max(s[:, [0, 2]].min() - pad, 0)), int(min(s[:, [0, 2]].max() + pad, self.w))
        by0, by1 = int(max(s[:, [1, 3]].min() - pad, 0)), int(min(s[:, [1, 3]].max() + pad, self.h))
        if bx1 <= bx0 or by1 <= by0:
            return
        box = (slice(by0, by1), slice(bx0, bx1))
        x, y = self.xx[box], self.yy[box]
        best = np.full(x.shape, 1e9)
        for ax, ay, cx, cy in s:
            ux, uy = cx - ax, cy - ay
            t = np.clip(((x - ax) * ux + (y - ay) * uy) / max(ux * ux + uy * uy, 1e-9), 0, 1)
            best = np.minimum(best, np.hypot(x - ax - t * ux, y - ay - t * uy))
        self.paint(width / 2 + 0.5 - best, box=box, **kw)

    def text(self, cx, cy, s, size, align="c", bold=0.16, **kw):
        """Text whose capitals are `size` pixels tall, centred on (cx, cy) or starting at cx when align is "l"."""
        u = size / 6.0
        adv = 5.7 * u
        x = cx - (adv * len(s) - 1.7 * u) / 2 if align == "c" else cx
        for ch in s:
            segs = []
            for stroke in filter(None, STROKES[ch].split("|")):
                p = [(x + int(a[0]) * u, cy + (3 - int(a[1])) * u) for a in stroke.split()]
                segs += [(*p[i], *p[i + 1]) for i in range(len(p) - 1)]
            if segs:
                self.lines(segs, size * (0.34 if ch == "•" else bold), **kw)
            x += adv

    def seven_segment(self, x, y, s, size, **kw):
        w, t = size * 0.50, size * 0.115
        for ch in s:
            for k in SEVEN[ch]:
                ax, ay, bx, by = SEVEN_AT[k]
                gx, gy = np.sign(bx - ax) * t * 0.62, np.sign(by - ay) * t * 0.62
                p = []
                for gxx, gyy, sg in ((ax, ay, 1), (bx, by, -1)):
                    up = gyy * size / 2 + sg * gy
                    p += [x + gxx * w + sg * gx + up * 0.09, y + size - up]
                self.lines([p], t, **kw)
            x += size * 0.74

    def barcode(self, x0, y0, x1, y1, seed, rgb):
        rng = np.random.default_rng(seed)
        x = x0
        while x < x1 - 4:
            w = float(rng.choice([1.5, 1.5, 3.0, 4.5]))
            self.rect(x, y0, min(x + w, x1), y1, rgb=rgb)
            x += w + float(rng.choice([1.5, 3.0, 3.0]))


INK, WHITE = (0.05, 0.05, 0.06), (0.97, 0.97, 0.95)


def paint_enamel():
    """Weathered cool-grey enamel (#8B9298). The casting is unwrapped from the front: the border is the flange seam."""
    c = Canvas("enamel", (0.545, 0.573, 0.596), 0.52, 0.08)
    cloud, peel = c.noise(150, 120, 1), c.noise(7, 7, 2)
    c.tint(0.035 * cloud + 0.010 * peel)
    c.ht += 0.035 * peel
    c.rough += 0.04 * cloud
    edge = np.minimum.reduce([c.xx, c.w - c.xx, c.yy, c.h - c.yy]) / 256.0
    run = sm(0.5, 2.3, c.noise(260, 5, 3))                                     # rain streaks
    c.paint(run * sm(0.9, 0.1, c.yy / c.h) * 0.30, (0.34, 0.33, 0.30), rough=0.75)
    c.paint(sm(0.16, 0.0, edge + 0.025 * c.noise(26, 26, 4)) * 0.50, (0.30, 0.30, 0.28), rough=0.80)   # dirt along the seam
    c.paint(sm(0.84, 1.0, c.yy / c.h + 0.03 * c.noise(20, 30, 5)) * 0.40, (0.36, 0.32, 0.26), rough=0.85)   # soil splash
    chips = sm(2.75, 2.95, c.noise(6, 8, 6) + 0.9 * sm(0.22, 0.0, edge))
    c.paint(chips, (0.70, 0.71, 0.72), lift=-0.30, rough=0.46, metal=0.6)
    return c


def paint_socket():
    c = Canvas("socket", (0.640, 0.660, 0.672), 0.46, 0.35)
    cloud, peel = c.noise(170, 140, 11), c.noise(6, 6, 12)
    c.tint(0.03 * cloud + 0.008 * peel)
    c.ht += 0.025 * peel
    c.paint(sm(0.7, 2.4, c.noise(300, 5, 13)) * 0.26, (0.42, 0.41, 0.38), rough=0.68)
    c.paint(sm(3.0, 3.2, c.noise(6, 6, 14)), (0.76, 0.77, 0.78), lift=-0.25, rough=0.35, metal=0.9)
    c.paint(sm(2.2, 3.1, c.noise(40, 7, 15)) * 0.45, (0.48, 0.30, 0.17), rough=0.85, metal=0.0)            # faint rust bleed
    return c


def paint_galv():
    """Hot-dip galvanising: a Voronoi spangle with a little white rust."""
    c = Canvas("galv", (0.69, 0.71, 0.73), 0.40, 0.90)
    rng = np.random.default_rng(21)
    near, tone = np.full((c.h, c.w), 1e9), np.zeros((c.h, c.w))
    for x, y, v in rng.random((420, 3)) * (c.w, c.h, 1):
        d = np.hypot(c.xx - x, c.yy - y)
        near, tone = np.where(d < near, d, near), np.where(d < near, v, tone)
    c.tint(0.16 * (tone - 0.5))
    c.rough += 0.16 * (tone - 0.5)
    c.ht += 0.06 * tone
    c.paint(sm(1.1, 2.6, c.noise(70, 24, 22)) * 0.45, (0.80, 0.81, 0.80), rough=0.72, metal=0.3)
    c.paint(sm(1.3, 2.8, c.noise(200, 6, 23)) * 0.25, (0.45, 0.44, 0.42), rough=0.70)
    return c


def paint_iron():
    """Schedule 40 pipe under old grey-black paint, rusting where it chipped."""
    c = Canvas("iron", (0.235, 0.245, 0.255), 0.58, 0.15)
    mill = c.noise(40, 5, 31)
    c.tint(0.07 * mill + 0.05 * c.noise(120, 60, 32))
    c.ht += 0.08 * mill + 0.04 * c.noise(5, 5, 33)
    c.paint(sm(1.5, 2.6, c.noise(22, 12, 34)) * 0.75, (0.36, 0.20, 0.11), lift=-0.25, rough=0.88, metal=0.0)
    c.paint(sm(0.9, 2.6, c.noise(160, 30, 35)) * 0.25, (0.47, 0.47, 0.45), rough=0.8)
    return c


def paint_metal(region, rgb, dark, rough, grain, seed, metal=1.0):
    c = Canvas(region, rgb, rough, metal)
    brush = c.noise(*grain, seed)
    patina = sm(-0.4, 2.2, c.noise(44, 36, seed + 1))
    c.tint(0.035 * brush)
    c.paint(patina * 0.60, dark, rough=min(rough + 0.18, 0.9))
    c.ht += 0.035 * brush
    return c


def paint_cast():
    """Sand-cast aluminium."""
    c = Canvas("cast", (0.645, 0.660, 0.670), 0.56, 0.60)
    grit = c.noise(3, 3, 51)
    c.tint(0.03 * grit + 0.04 * c.noise(70, 70, 52))
    c.ht += 0.06 * grit
    c.paint(sm(0.8, 2.5, c.noise(90, 8, 53)) * 0.35, (0.42, 0.42, 0.40), rough=0.72)
    return c


def paint_plastic(region, rgb, rough, seed):
    c = Canvas(region, rgb, rough, 0.0)
    c.tint(0.05 * c.noise(60, 50, seed))
    c.ht += 0.03 * c.noise(4, 4, seed + 1)
    return c


def paint_disk():
    c = Canvas("disk", (0.86, 0.87, 0.89), 0.24, 1.0)
    r, a = np.hypot(c.xx - 128, c.yy - 128), np.arctan2(c.yy - 128, c.xx - 128)
    c.tint(0.03 * np.sin(r * 1.7) + 0.06 * np.cos(2 * a))
    c.paint((r > 104) * (np.sin(a * 50) > 0) * 0.6, (0.35, 0.36, 0.38))         # edge graduations
    c.rect(118, 128, 138, 256, rgb=INK, metal=0.0, rough=0.5)                   # timing mark, toward the viewer
    return c


def paint_gas_index():
    """Four-dial index. Neighbouring pointers turn in opposite directions; the dials read 4 7 5 1."""
    c = Canvas("gas_index", (0.95, 0.95, 0.93), 0.40, 0.0)
    c.tint(0.008 * c.noise(90, 90, 61))
    c.rect(14, 14, 690, 386, r=16, rgb=(0.55, 0.57, 0.58))
    c.rect(17, 17, 687, 383, r=14, rgb=(0.96, 0.96, 0.94))
    c.text(352, 50, "CUBIC FEET", 30, rgb=INK)
    c.text(44, 50, "NW NATURAL", 15, align="l", rgb=(0.05, 0.22, 0.48))
    c.text(606, 50, "AC-250", 17, rgb=INK)
    value = 4751.0
    for k, (label, per_rev) in enumerate((("100K", 10000.0), ("10K", 1000.0), ("1K", 100.0), ("100", 10.0))):
        cx, cy, r, turn = 107 + k * 163.5, 178, 72, 1 if k % 2 else -1
        c.disc(cx, cy, r + 4, rgb=INK, lift=0.8)
        c.disc(cx, cy, r, rgb=(0.99, 0.99, 0.97), lift=-0.8)
        for n in range(50):
            a, major = turn * n * math.tau / 50, n % 5 == 0
            sx, cs, r0 = math.sin(a), -math.cos(a), r - (13 if major else 7)
            c.lines([(cx + sx * r0, cy + cs * r0, cx + sx * (r - 2), cy + cs * (r - 2))], 3.0 if major else 1.4, rgb=INK)
            if major:
                c.text(cx + sx * (r - 26), cy + cs * (r - 26), str(n // 5), 15, bold=0.17, rgb=INK)
        a = turn * (value % per_rev) / per_rev * math.tau
        sx, cs = math.sin(a), -math.cos(a)
        c.lines([(cx - sx * 13, cy - cs * 13, cx + sx * 30, cy + cs * 30)], 8, rgb=INK, lift=0.7)
        c.lines([(cx + sx * 30, cy + cs * 30, cx + sx * 54, cy + cs * 54)], 3.6, rgb=INK, lift=0.7)
        c.disc(cx, cy, 8, rgb=(0.62, 0.48, 0.20), metal=0.9, lift=0.8)
        c.text(cx, 276, label, 23, rgb=INK)
    c.rect(150, 304, 554, 366, r=6, rgb=(0.80, 0.82, 0.83), metal=0.6, rough=0.34, lift=0.7)      # serial plate
    c.text(166, 320, "NO. 04751208", 15, align="l", rgb=INK)
    c.text(166, 349, "MAOP 5 PSI • 250 CFH", 13, align="l", rgb=INK)
    c.barcode(420, 312, 542, 358, 62, INK)
    c.text(84, 335, "2 FT/REV", 13, rgb=INK)
    c.text(620, 335, "TC 60 F", 13, rgb=INK)
    return c


def paint_gas_badge():
    c = paint_metal("gas_badge", (0.80, 0.81, 0.82), (0.58, 0.59, 0.60), 0.32, (2, 90), 65)
    c.rect(5, 5, 443, 107, r=10, lift=1.2)
    c.rect(11, 11, 437, 101, r=7, rgb=(0.66, 0.67, 0.69), lift=-1.0)
    c.text(224, 39, "NW NATURAL", 33, bold=0.18, rgb=(0.08, 0.14, 0.24), lift=1.5)
    c.text(224, 79, "AC-250 • 250 CFH", 20, bold=0.17, rgb=(0.10, 0.11, 0.13), lift=1.3)
    for x in (24, 424):
        c.disc(x, 56, 7, rgb=(0.88, 0.89, 0.90), lift=1.5)
    return c


def paint_pge_tag():
    c = Canvas("pge_tag", (0.97, 0.79, 0.07), 0.42, 0.0)
    c.rect(5, 5, 123, 107, r=8, rgb=INK)
    c.rect(8, 8, 120, 104, r=6, rgb=(0.97, 0.79, 0.07))
    c.disc(64, 19, 7, rgb=INK)
    c.text(64, 48, "PGE", 27, bold=0.19, rgb=INK, lift=0.6)
    c.text(64, 76, "SEALED", 13, rgb=INK)
    c.text(64, 94, "0417736", 11, rgb=INK)
    return c


def paint_puck():
    c = Canvas("puck", (0.80, 0.81, 0.80), 0.48, 0.0)
    c.disc(64, 56, 44, inner=41, rgb=(0.48, 0.49, 0.50), lift=-0.6)
    c.text(64, 48, "AMI", 19, rgb=(0.20, 0.22, 0.25))
    c.text(64, 71, "RF 900", 10, rgb=(0.30, 0.31, 0.33))
    return c


def paint_elec_face():
    """Solid-state meter faceplate, 512 px across the disc."""
    c = Canvas("elec_face", (0.82, 0.83, 0.84), 0.42, 0.10)
    c.tint(0.008 * c.noise(80, 80, 71))
    c.disc(256, 256, 254, inner=246, rgb=(0.50, 0.51, 0.53), lift=0.8)
    c.text(256, 52, "PGE", 34, bold=0.19, rgb=(0.02, 0.27, 0.45))
    c.text(256, 88, "PORTLAND GENERAL ELECTRIC", 12, rgb=(0.02, 0.27, 0.45))
    c.rect(84, 116, 428, 244, r=12, rgb=(0.055, 0.058, 0.065), rough=0.30)                       # LCD surround
    lcd, glow = (0.66, 0.78, 0.62), (0.30, 0.42, 0.28)
    c.rect(98, 130, 414, 230, r=4, rgb=lcd, emit=glow, rough=0.15, lift=-0.8)
    seg = dict(rgb=(0.05, 0.08, 0.06), emit=(0, 0, 0))
    c.seven_segment(112, 144, "048291", 50, **seg)
    c.text(377, 180, "kWh", 18, bold=0.17, **seg)
    c.text(378, 212, "240V", 15, bold=0.17, **seg)
    c.text(112, 216, "001 DEL", 11, align="l", **seg)
    for k in range(4):
        c.rect(228 + k * 20, 210, 243 + k * 20, 221, **seg)                                       # load-direction blocks
    c.text(256, 263, "PGE • ITRON CENTRON • CL200 240V", 12.5, rgb=INK)
    c.rect(118, 279, 394, 340, r=4, rgb=WHITE)
    c.barcode(132, 285, 380, 318, 72, INK)
    c.text(256, 330, "99 312 047", 13, rgb=INK)
    c.rect(118, 350, 394, 387, r=5, rgb=(0.03, 0.03, 0.035), lift=-1.5)                           # calibration disk slot
    c.text(256, 404, "FM 2S • 3W • 60HZ • KH 1.0", 11, rgb=INK)
    c.disc(200, 450, 34, rgb=(0.72, 0.73, 0.74))
    c.disc(312, 440, 13, rgb=INK, lift=0.8)
    c.disc(312, 440, 9, rgb=(1.0, 0.25, 0.14), emit=(1.0, 0.22, 0.10), rough=0.15)                # status LED
    c.text(312, 465, "TEST", 10, rgb=INK)
    return c


def paint_warning():
    c = Canvas("warning", (0.97, 0.97, 0.95), 0.44, 0.0)
    c.rect(4, 4, 380, 252, r=12, rgb=INK)
    c.rect(8, 8, 376, 248, r=9, rgb=(0.97, 0.97, 0.95))
    c.rect(14, 14, 370, 84, r=7, rgb=INK)
    c.rect(22, 20, 362, 78, r=26, rgb=(0.80, 0.07, 0.06))
    c.text(192, 49, "DANGER", 38, bold=0.20, rgb=WHITE)
    c.lines([(24, 196, 66, 112), (66, 112, 108, 196), (108, 196, 24, 196)], 7, rgb=INK)
    c.lines([(72, 128, 58, 156), (58, 156, 74, 154), (74, 154, 62, 184)], 6, rgb=(0.80, 0.07, 0.06))
    c.text(240, 124, "HIGH VOLTAGE", 21, bold=0.19, rgb=INK)
    c.text(238, 158, "WILL SHOCK OR BURN", 13, rgb=INK)
    c.text(238, 184, "DO NOT BREAK SEAL", 13, rgb=INK)
    c.text(192, 226, "PORTLAND GENERAL ELECTRIC", 13.5, bold=0.18, rgb=(0.02, 0.27, 0.45))
    c.paint(sm(1.2, 2.6, c.noise(120, 5, 75)) * 0.18, (0.55, 0.53, 0.48), rough=0.7)
    return c


def paint_pge_plate():
    c = paint_metal("pge_plate", (0.78, 0.79, 0.80), (0.60, 0.61, 0.62), 0.34, (2, 80), 77)
    c.rect(4, 4, 380, 124, r=9, lift=1.0)
    c.rect(10, 10, 374, 118, r=6, lift=-0.8, rgb=(0.72, 0.73, 0.75))
    c.text(192, 36, "TYPE 3R RAINPROOF", 20, bold=0.17, rgb=INK, lift=0.9)
    c.text(192, 69, "200A 120/240V 1PH 3W", 16, rgb=INK, lift=0.9)
    c.text(192, 98, "RING TYPE • EUSERC 301", 14, rgb=INK, lift=0.9)
    return c


def paint_screen():
    c = Canvas("screen", (0.62, 0.47, 0.20), 0.45, 0.9)
    mesh = (np.sin(c.xx * math.pi / 5) * np.sin(c.yy * math.pi / 5)) > 0.25
    c.paint(mesh * 1.0, (0.05, 0.045, 0.04), lift=-1.0, metal=0.0, rough=0.9)
    return c


def paint_all():
    return {
        "enamel": paint_enamel(), "socket": paint_socket(), "galv": paint_galv(), "iron": paint_iron(), "cast": paint_cast(),
        "brass": paint_metal("brass", (0.86, 0.66, 0.27), (0.52, 0.36, 0.14), 0.30, (4, 4), 41),
        "stainless": paint_metal("stainless", (0.80, 0.81, 0.82), (0.64, 0.65, 0.66), 0.24, (2, 60), 43),
        "zinc": paint_metal("zinc", (0.74, 0.74, 0.72), (0.50, 0.46, 0.38), 0.38, (5, 5), 45),
        "copper": paint_metal("copper", (0.72, 0.42, 0.27), (0.34, 0.25, 0.18), 0.40, (30, 3), 47),
        "black": paint_plastic("black", (0.075, 0.078, 0.085), 0.42, 55), "pvc": paint_plastic("pvc", (0.53, 0.55, 0.56), 0.50, 57),
        "disk": paint_disk(), "gas_index": paint_gas_index(), "gas_badge": paint_gas_badge(), "pge_tag": paint_pge_tag(),
        "puck": paint_puck(), "elec_face": paint_elec_face(), "warning": paint_warning(), "pge_plate": paint_pge_plate(),
        "screen": paint_screen(),
    }


def build_atlas():
    """{"albedo", "normal", "orm", "emissive"}: (H, W, 3) arrays in 0..1, top row first."""
    alb, nrm = np.full((H, W, 3), 0.5), np.ones((H, W, 3)) * (0.5, 0.5, 1.0)
    orm, emi = np.ones((H, W, 3)) * (1.0, 0.6, 0.0), np.zeros((H, W, 3))
    for name, c in paint_all().items():
        x0, y0, x1, y1 = REGIONS[name]
        p = np.pad(c.ht, 1, mode="edge")                                        # Sobel, kept inside the region
        gx = (p[:-2, 2:] + 2 * p[1:-1, 2:] + p[2:, 2:] - p[:-2, :-2] - 2 * p[1:-1, :-2] - p[2:, :-2]) / 8
        gy = (p[2:, :-2] + 2 * p[2:, 1:-1] + p[2:, 2:] - p[:-2, :-2] - 2 * p[:-2, 1:-1] - p[:-2, 2:]) / 8
        n = np.dstack([-gx, gy, np.ones_like(gx)])                              # +Y up, as glTF wants it
        box = (slice(y0, y1), slice(x0, x1))
        nrm[box] = n / np.linalg.norm(n, axis=2, keepdims=True) * 0.5 + 0.5
        low = c.ht - sum(np.roll(c.ht, s, a) for s in (-3, 3) for a in (0, 1)) / 4
        orm[box] = np.dstack([np.clip(1 + 0.45 * np.minimum(low, 0), 0.45, 1), np.clip(c.rough, 0.05, 1), np.clip(c.metal, 0, 1)])
        alb[box], emi[box] = c.rgb, c.emit
    return {k: np.clip(v, 0, 1) for k, v in (("albedo", alb), ("normal", nrm), ("orm", orm), ("emissive", emi))}


# =============================================================================
# MESH BUILDER (Godot space)
# =============================================================================

def V(*a):
    return np.array(a, float)


X, Y, Z = V(1, 0, 0), V(0, 1, 0), V(0, 0, 1)


def frame(axis):
    """(right, up, axis). Looking against `axis`, right x up points at the viewer."""
    a = np.asarray(axis, float) / np.linalg.norm(axis)
    up = Y if abs(a[1]) < 0.8 else -Z * np.sign(a[1])
    r = np.cross(up, a)
    r /= np.linalg.norm(r)
    return r, np.cross(a, r), a


def rounded(corners, seg):
    """Closed outline from (x, y, radius) corners. `seg` is the number of chords per fillet, or one number per corner."""
    out, n = [], len(corners)
    segs = [seg] * n if isinstance(seg, int) else seg
    for i, ((x, y, r), seg) in enumerate(zip(corners, segs)):
        p, a, b = V(x, y), V(*corners[i - 1][:2]), V(*corners[(i + 1) % n][:2])
        da, db = (a - p) / np.linalg.norm(a - p), (b - p) / np.linalg.norm(b - p)
        half = math.acos(float(np.clip(da @ db, -1, 1))) / 2
        t = r / math.tan(half)
        mid = (da + db) / np.linalg.norm(da + db)
        c = p + mid * r / math.sin(half)
        s, e = p + da * t - c, p + db * t - c
        a0 = math.atan2(s[1], s[0])
        sweep = (math.atan2(e[1], e[0]) - a0 + math.pi) % math.tau - math.pi
        out += [c + r * V(math.cos(a0 + sweep * k / seg), math.sin(a0 + sweep * k / seg)) for k in range(seg + 1)]
    return np.array(out)


def rrect(w, h, r, seg=2):
    return rounded([(-w / 2, -h / 2, r), (w / 2, -h / 2, r), (w / 2, h / 2, r), (-w / 2, h / 2, r)], seg)


def normals2(p):
    """Outward normals of a counter-clockwise outline."""
    d = np.roll(p, -1, 0) - np.roll(p, 1, 0)
    n = np.column_stack([d[:, 1], -d[:, 0]])
    return n / np.linalg.norm(n, axis=1, keepdims=True)


def fillet(points, radius, seg=5):
    """Polyline with every inner corner turned into an arc."""
    p = [V(*q) for q in points]
    out = [p[0]]
    for i in range(1, len(p) - 1):
        da, db = p[i - 1] - p[i], p[i + 1] - p[i]
        da, db = da / np.linalg.norm(da), db / np.linalg.norm(db)
        half = math.acos(float(np.clip(da @ db, -1, 1))) / 2
        c = p[i] + (da + db) / np.linalg.norm(da + db) * radius / math.sin(half)
        u = p[i] + da * radius / math.tan(half) - c
        w = p[i] + db * radius / math.tan(half) - c
        sweep = math.pi - 2 * half
        out += [c + (u * math.sin(sweep * (1 - k / seg)) + w * math.sin(sweep * k / seg)) / math.sin(sweep) for k in range(seg + 1)]
    return out + [p[-1]]


class Mesh:
    def __init__(self):
        self.v, self.f, self.uv, self.smooth = [], [], [], []
        self._patches = 0

    # ---- texture coordinates
    @staticmethod
    def at(region, s, t):
        """Atlas UV of (s, t) in 0..1 of a region, t up."""
        x0, y0, x1, y1 = REGIONS[region]
        pad = 3
        return ((x0 + pad + (x1 - x0 - 2 * pad) * min(max(s, 0), 1)) / W, 1 - (y1 - pad - (y1 - y0 - 2 * pad) * min(max(t, 0), 1)) / H)

    def patch(self, region, sm_, tm_):
        """(s, t) -> UV over a piece of `region` covering sm_ x tm_ metres, moved about so parts do not repeat."""
        x0, y0, x1, y1 = REGIONS[region]
        fs, ft = min(1, sm_ * DENSITY / (x1 - x0)), min(1, tm_ * DENSITY / (y1 - y0))
        self._patches += 1
        os_, ot = (1 - fs) * (self._patches * 0.618 % 1), (1 - ft) * (self._patches * 0.381 % 1)
        return lambda s, t: self.at(region, os_ + fs * s, ot + ft * t)

    # ---- faces
    def face(self, pts, uvs, smooth=False):
        keep = [i for i in range(len(pts)) if np.abs(pts[i] - pts[i - 1]).max() > 1e-7]
        if len(keep) < 3:
            return
        i0 = len(self.v)
        self.v += [np.asarray(pts[i], float) for i in keep]
        self.f.append(tuple(range(i0, i0 + len(keep))))
        self.uv.append([uvs[i] for i in keep])
        self.smooth.append(smooth)

    def orient(self, first):
        """Turns the faces from `first` on outward, judged by the volume they enclose."""
        used = [i for f in self.f[first:] for i in f]
        ref, vol = np.mean([self.v[i] for i in used], 0), 0.0
        for f in self.f[first:]:
            p = [self.v[i] - ref for i in f]
            vol += sum(p[0] @ np.cross(p[k], p[k + 1]) for k in range(1, len(p) - 1))
        if vol < 0:
            for k in range(first, len(self.f)):
                self.f[k], self.uv[k] = self.f[k][::-1], self.uv[k][::-1]

    def cap(self, ring, region, centre=None):
        """Flat end, planar mapped. With `centre` it is a fan, for outlines that are not convex."""
        r = np.asarray(ring)
        mid = r.mean(0)
        n = sum(np.cross(r[i] - mid, r[(i + 1) % len(r)] - mid) for i in range(len(r)))
        right, up, _ = frame(n)
        size = max(np.ptp(r @ right), np.ptp(r @ up))
        uv_of = self.patch(region, size, size)

        def uv(p):
            return uv_of(0.5 + (p - mid) @ right / size * 0.98, 0.5 + (p - mid) @ up / size * 0.98)
        if centre is None:
            self.face(list(r), [uv(p) for p in r])
        else:
            for i in range(len(r)):
                tri = [centre, r[i], r[(i + 1) % len(r)]]
                self.face(tri, [uv(p) for p in tri])

    def skin(self, rings, uv, smooth=True):
        """Quads between closed rings. uv(i, k) is asked for k = 0..n."""
        n = len(rings[0])
        for i in range(len(rings) - 1):
            a, b = rings[i], rings[i + 1]
            for k in range(n):
                j = (k + 1) % n
                self.face([a[k], a[j], b[j], b[k]], [uv(i, k), uv(i, k + 1), uv(i + 1, k + 1), uv(i + 1, k)], smooth)

    def loft(self, rings, region, cap0=False, cap1=False, smooth=True):
        """Skin over rings of equal length, mapped by perimeter and distance."""
        first = len(self.f)
        rings = [np.asarray(r, float) for r in rings]
        big = max(rings, key=lambda r: np.linalg.norm(r - np.roll(r, 1, 0), axis=1).sum())
        s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.roll(big, -1, 0) - big, axis=1))])
        t = np.concatenate([[0], np.cumsum([np.linalg.norm(b - a, axis=1).mean() for a, b in zip(rings, rings[1:])])])
        m = self.patch(region, s[-1], t[-1])
        self.skin(rings, lambda i, k: m(s[k] / s[-1], t[i] / t[-1]), smooth)
        if cap0:
            self.cap(rings[0][::-1], region)
        if cap1:
            self.cap(rings[-1], region)
        self.orient(first)

    def lathe(self, base, axis, profile, sides, region, cap0=False, cap1=False, closed=False, planar=False, smooth=True, phase=0.0):
        """Turns (height, radius) along `axis`. `closed` joins the last point to the first; `planar` maps it from the end."""
        first = len(self.f)
        r, u, a = frame(axis)
        prof = list(profile) + ([profile[0]] if closed else [])
        ang = [math.tau * (k + phase) / sides for k in range(sides)]
        rings = [np.array([V(*base) + a * h + rad * (math.cos(q) * r + math.sin(q) * u) for q in ang]) for h, rad in prof]
        big = max(rad for _, rad in prof)
        if planar:
            m = self.patch(region, 2 * big, 2 * big)

            def uv(i, k):
                q, rr = math.tau * (k + phase) / sides, prof[i][1] / big / 2
                return m(0.5 + rr * math.cos(q), 0.5 + rr * math.sin(q))
        else:
            t = np.concatenate([[0], np.cumsum([math.hypot(b[0] - c[0], b[1] - c[1]) for b, c in zip(prof, prof[1:])])])
            m = self.patch(region, math.tau * big, t[-1])

            def uv(i, k):
                return m(k / sides, t[i] / t[-1])
        self.skin(rings, uv, smooth)
        if cap0:
            self.cap(rings[0][::-1], region)
        if cap1:
            self.cap(rings[-1], region)
        self.orient(first)

    def tube(self, path, radius, sides, region, cap0=False, cap1=False):
        path = [np.asarray(p, float) for p in path]
        x = frame(path[1] - path[0])[0]
        rings = []
        for i, p in enumerate(path):
            t = path[min(i + 1, len(path) - 1)] - path[max(i - 1, 0)]
            t = t / np.linalg.norm(t)
            x = x - t * (x @ t)
            x /= np.linalg.norm(x)
            y = np.cross(t, x)
            rings.append(np.array([p + radius * (math.cos(q) * x + math.sin(q) * y) for q in np.arange(sides) * math.tau / sides]))
        self.loft(rings, region, cap0, cap1)

    def prism(self, poly, place, region):
        """Convex polygon swept between two placements: place(p, end) -> point for end 0 and 1."""
        self.loft([[place(p, e) for p in poly] for e in (0, 1)], region, True, True, smooth=False)

    def box(self, lo, hi, region, bevel=0.0):
        """Box without a back (it meets the wall or another part). Its front (+Z) edges can be chamfered."""
        (x0, y0, z0), (x1, y1, z1) = lo, hi

        def ring(i, z):
            return [V(x0 + i, y0 + i, z), V(x1 - i, y0 + i, z), V(x1 - i, y1 - i, z), V(x0 + i, y1 - i, z)]
        self.loft([ring(0, z0), ring(0, z1)] if not bevel else [ring(0, z0), ring(0, z1 - bevel), ring(bevel, z1)], region, False, True, smooth=False)

    def bolt(self, at, axis, r, h, region="zinc", phase=0.0):
        self.lathe(at, axis, [(0, r), (h, r)], 6, region, cap1=True, smooth=False, phase=phase)

    def decal(self, centre, w, h, region):
        """Printed rectangle facing +Z."""
        c = V(*centre)
        self.face([c + X * sx * w / 2 + Y * sy * h / 2 for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))],
                  [self.at(region, *q) for q in ((0, 0), (1, 0), (1, 1), (0, 1))])

    def disc_decal(self, centre, r, sides, region):
        """Printed disc facing +Z."""
        q = np.arange(sides) * math.tau / sides
        self.face([V(*centre) + r * (math.cos(a) * X + math.sin(a) * Y) for a in q],
                  [self.at(region, 0.5 + 0.5 * math.cos(a), 0.5 + 0.5 * math.sin(a)) for a in q])

    def elbow(self, corner, d0, d1, pipe_r, leg=0.030, region="iron"):
        """Malleable-iron 90: a fat bend with a rolled bead on each mouth."""
        c = V(*corner)
        self.tube(fillet([c + d0 * leg, c, c + d1 * leg], leg * 0.80, 3), pipe_r + 0.0035, 10, region)
        for d in (d0, d1):
            self.lathe(c + d * (leg - 0.008), d, [(0, pipe_r + 0.0035), (0.008, pipe_r + 0.0065), (0.010, pipe_r)], 10, region)

    def arrays(self):
        """Triangle soup for checks: positions (n, 3, 3), UVs (n, 3, 2), smooth flags."""
        p, t, s = [], [], []
        for f, uv, sf in zip(self.f, self.uv, self.smooth):
            for k in range(1, len(f) - 1):
                p.append([self.v[f[0]], self.v[f[k]], self.v[f[k + 1]]])
                t.append([uv[0], uv[k], uv[k + 1]])
                s.append(sf)
        return np.array(p), np.array(t), np.array(s)


# =============================================================================
# NW NATURAL GAS METER
# =============================================================================

GAS_X, GAS_Y0, GAS_ZC = 0.045, 0.300, 0.112      # meter centre line, underside, flange plane
SPUD_X = (GAS_X - 0.076, GAS_X + 0.076)          # 6 in swivel centres
RISER_X, TOP_Y = -0.160, 0.755                   # supply riser; centre line of the top piping
INDEX_Y = 0.555
PIPE_1, PIPE_34 = 0.0167, 0.0134                 # outside radii of 1 in and 3/4 in Schedule 40


def gas_case(m):
    hw, hh, mid = 0.122, 0.1675, GAS_Y0 + 0.1675
    outline = rounded([(-hw, 0.0, 0.052), (hw, 0.0, 0.052), (hw, 0.255, 0.035), (0.104, 0.335, 0.020), (0.046, 0.335, 0.010),
                       (0.030, 0.321, 0.010), (-0.030, 0.321, 0.010), (-0.046, 0.335, 0.010), (-0.104, 0.335, 0.020), (-hw, 0.255, 0.035)], (4, 4, 2, 2, 1, 1, 1, 1, 2, 2))
    outline = np.delete(outline, [i for i in range(len(outline)) if np.linalg.norm(outline[i] - outline[i - 1]) < 2e-3], 0)
    rel = outline - V(0, hh)                                                   # about the middle of the case

    def ring(inset, z):
        return np.array([V(GAS_X + x * (1 - inset / hw), mid + y * (1 - inset / hh), z) for x, y in rel])

    # Two lobes. Each is unwrapped from its own side so the painted seam dirt lands on the flange.
    for side, prof in ((1, ((0.0, 0.006), (0.002, 0.040), (0.007, 0.058), (0.017, 0.070), (0.031, 0.074))),
                       (-1, ((0.0, 0.006), (0.004, 0.052), (0.028, 0.074)))):
        first = len(m.f)
        rings = [ring(i, GAS_ZC + side * z) for i, z in prof]
        arc = np.concatenate([[0], np.cumsum([math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(prof, prof[1:])])])
        frac = 1 - arc / (arc[-1] + hw - prof[-1][0])

        def uv(i, k):
            x, y = rel[k % len(rel)]
            return m.at("enamel", 0.5 + side * 0.5 * x / hw * frac[i], 0.5 + 0.5 * y / hh * frac[i])
        m.skin(rings, uv)
        last, c = len(rings) - 1, V(GAS_X, mid, GAS_ZC + side * prof[-1][1])
        for k in range(len(rel)):
            m.face([c, rings[-1][k], rings[-1][(k + 1) % len(rel)]], [m.at("enamel", 0.5, 0.5), uv(last, k), uv(last, k + 1)], True)
        m.orient(first)

    # Bolted centre flange: 12 hex heads, kept clear of the spuds.
    nrm = normals2(rel)

    def rim(d, z):
        return np.array([V(GAS_X + p[0], mid + p[1], GAS_ZC + z) for p in rel + nrm * d])
    m.loft([rim(-0.002, -0.0065), rim(0.0105, -0.0065), rim(0.0105, 0.0065), rim(-0.002, 0.0065)], "enamel")
    for x, y in ((-hw, 0.075), (-hw, 0.150), (-hw, 0.225), (hw, 0.075), (hw, 0.150), (hw, 0.225), (-0.070, 0.0), (0.0, 0.0), (0.070, 0.0),
                 (0.0, 0.321), (-0.1145, 0.290), (0.1145, 0.290)):
        q = V(x, y - hh)
        k = int(np.argmin(np.linalg.norm(rel - q, axis=1)))
        p = q + nrm[k] * 0.005 if abs(x) in (0.0, 0.070, hw) else q + V(math.copysign(0.0045, x), 0.0015)
        if abs(x) in (0.0, 0.070):
            p = q + V(0, 0.005 if y > 0.1 else -0.005)
        elif abs(x) == hw:
            p = q + V(math.copysign(0.005, x), 0)
        m.bolt((GAS_X + p[0], mid + p[1], GAS_ZC + 0.0065), Z, 0.0056, 0.0055, phase=0.13 * (k % 4))

    # Front diaphragm cover: pressed rings, radial ribs and six screws.
    cy, cz = 0.398, GAS_ZC + 0.074
    m.lathe((GAS_X, cy, cz - 0.001), Z, [(0, 0.0785), (0.005, 0.0780), (0.008, 0.0750), (0.008, 0.0620), (0.0045, 0.0585), (0.0055, 0.0300),
                                       (0.0095, 0.0265), (0.0105, 0.0)], 22, "enamel", planar=True)
    for k in range(8):
        a = math.tau * (k + 0.5) / 8
        d, s = V(math.cos(a), math.sin(a), 0), V(-math.sin(a), math.cos(a), 0)
        o = V(GAS_X, cy, cz + 0.0030)
        first = len(m.f)
        foot = [o + d * 0.024 - s * 0.0035, o + d * 0.062 - s * 0.0035, o + d * 0.062 + s * 0.0035, o + d * 0.024 + s * 0.0035]
        crest = [o + d * 0.026 - s * 0.0012 + Z * 0.0045, o + d * 0.060 - s * 0.0012 + Z * 0.0045, o + d * 0.060 + s * 0.0012 + Z * 0.0045, o + d * 0.026 + s * 0.0012 + Z * 0.0045]
        m.loft([foot, crest], "enamel", cap1=True, smooth=False)
        m.orient(first)
    for k in range(6):
        a = math.tau * k / 6
        m.bolt((GAS_X + 0.0685 * math.cos(a), cy + 0.0685 * math.sin(a), cz + 0.007), Z, 0.0045, 0.0035, phase=0.2 * (k % 3))

    # Stamped badge between the cover and the index.
    m.box((GAS_X - 0.045, 0.4838, cz - 0.001), (GAS_X + 0.045, 0.5072, cz + 0.0012), "stainless", 0.0006)
    m.decal((GAS_X, 0.4955, cz + 0.0014), 0.0880, 0.0220, "gas_badge")


def gas_index(m):
    def rr(w, h, r, z):
        return [V(GAS_X + x, INDEX_Y + y, z) for x, y in rrect(w, h, r, 3)]
    m.loft([rr(0.138, 0.083, 0.014, 0.160), rr(0.138, 0.083, 0.014, 0.1995), rr(0.134, 0.079, 0.012, 0.2030), rr(0.126, 0.072, 0.008, 0.2030),
            rr(0.125, 0.071, 0.008, 0.1970)], "enamel")
    m.decal((GAS_X, INDEX_Y, 0.1972), 0.1276, 0.0725, "gas_index")
    px = GAS_X + 0.0835                                                       # AMI telemetry puck beside the index
    m.lathe((px, INDEX_Y, 0.160), Z, [(0, 0.0135), (0.036, 0.0135), (0.040, 0.0115)], 14, "pvc")
    m.disc_decal((px, INDEX_Y, 0.200), 0.0115, 14, "puck")


def gas_supply(m):
    x, z = RISER_X, GAS_ZC
    # Riser out of grade, with its coating sleeve and a stand-off clamp to the wall.
    m.lathe((x, 0, z), Y, [(0, 0.0225), (0.030, 0.0225), (0.040, 0.0172)], 12, "black")
    m.lathe((x, 0.030, z), Y, [(0, PIPE_1), (0.180, PIPE_1)], 12, "iron")
    m.box((x - 0.030, 0.108, 0.0), (x + 0.030, 0.140, 0.004), "galv")
    m.box((x - 0.010, 0.114, 0.003), (x + 0.010, 0.134, z - 0.012), "galv")
    m.lathe((x, 0.114, z), Y, [(0, PIPE_1), (0, 0.0195), (0.020, 0.0195), (0.020, PIPE_1)], 12, "galv")
    for s in (-1, 1):
        m.bolt((x + s * 0.021, 0.124, 0.004), Z, 0.0045, 0.0035)

    # Forged-brass wing-lock cock. OPEN: the wrench lug and its padlock wing stand in line with the pipe.
    vy = 0.242
    for y in (0.204, 0.262):
        m.lathe((x, y, z), Y, [(0, 0.0250), (0.0165, 0.0250), (0.018, 0.0235)], 8, "brass", True, True, smooth=False, phase=0.5)
    m.lathe((x, 0.220, z), Y, [(0, 0.0195), (0.008, 0.0240), (0.022, 0.0265), (0.036, 0.0240), (0.044, 0.0195)], 12, "brass")
    m.lathe((x, vy, z), Z, [(0.012, 0.0195), (0.030, 0.0185), (0.032, 0.0150), (0.039, 0.0150)], 12, "brass")
    m.bolt((x, vy, z - 0.022), -Z, 0.0120, 0.0090, "brass")
    m.box((x - 0.0060, vy - 0.0215, z + 0.038), (x + 0.0060, vy + 0.0215, z + 0.054), "brass", 0.0015)
    m.box((x - 0.0050, vy + 0.015, z + 0.039), (x + 0.0050, vy + 0.0285, z + 0.0430), "brass")
    m.box((x + 0.014, vy - 0.0050, z + 0.0300), (x + 0.0290, vy + 0.0050, z + 0.0340), "brass")
    for cx, cy, cz in ((x, vy + 0.0365, z + 0.039), (x + 0.0370, vy, z + 0.0300)):
        m.lathe((cx, cy, cz), Z, [(0, 0.0105), (0.004, 0.0105), (0.004, 0.0048), (0, 0.0048)], 10, "brass")

    # Nipple, then the regulator: in-line body, bolted clamshell facing out, spring tower.
    ry = 0.432
    m.lathe((x, 0.279, z), Y, [(0, PIPE_1), (0.115, PIPE_1)], 12, "iron")
    for y in (0.390, 0.458):
        m.lathe((x, y, z), Y, [(0, 0.0230), (0.0145, 0.0230), (0.016, 0.0215)], 8, "cast", True, True, smooth=False, phase=0.5)
    m.lathe((x, 0.404, z), Y, [(0, 0.0200), (0.014, 0.0235), (0.042, 0.0235), (0.056, 0.0200)], 12, "cast")
    m.lathe((x, ry, z), Z, [(0.018, 0.0280), (0.024, 0.0530), (0.0285, 0.0625), (0.0335, 0.0625), (0.0342, 0.0600), (0.0349, 0.0625),
                            (0.0395, 0.0625), (0.0405, 0.0520), (0.0490, 0.0450), (0.0540, 0.0230)], 20, "cast")
    m.lathe((x, ry, z), Z, [(0.052, 0.0235), (0.086, 0.0225), (0.089, 0.0200)], 14, "cast", cap1=True)
    m.bolt((x, ry, z + 0.088), Z, 0.0130, 0.0090, "cast")
    for k in range(8):
        a = math.tau * (k + 0.5) / 8
        m.bolt((x + 0.0572 * math.cos(a), ry + 0.0572 * math.sin(a), z + 0.0395), Z, 0.0042, 0.0040, phase=0.3 * (k % 3))

    # Gooseneck vent: up out of the upper case, over, and down to a brass bug screen.
    vx, vz = x - 0.030, z + 0.0490
    m.lathe((vx, ry + 0.022, vz), Y, [(0, 0.0125), (0.018, 0.0125), (0.020, 0.0090)], 10, "cast")
    tip = V(vx - 0.0345, 0.0, vz + 0.0160)
    m.tube(fillet([(vx, ry + 0.036, vz), (vx, 0.545, vz), (tip[0], 0.545, tip[2]), (tip[0], 0.492, tip[2])], 0.0185, 4), 0.0082, 8, "galv")
    m.lathe((tip[0], 0.499, tip[2]), -Y, [(0, 0.0084), (0.001, 0.0108), (0.012, 0.0108), (0.021, 0.0122)], 10, "brass")
    m.lathe((tip[0], 0.499, tip[2]), -Y, [(0.0210, 0.0122), (0.0195, 0.0)], 10, "screen", planar=True)


def gas_top_piping(m):
    z, (xl, xr) = GAS_ZC, SPUD_X
    # Regulator outlet -> up -> across -> down on the inlet spud; outlet spud -> up -> straight back into the siding.
    m.lathe((RISER_X, 0.472, z), Y, [(0, PIPE_34), (TOP_Y - 0.472 - 0.025, PIPE_34)], 12, "iron")
    m.lathe((RISER_X, 0.560, z), Y, [(0, PIPE_34), (0.001, 0.0195), (0.024, 0.0195), (0.025, PIPE_34)], 12, "iron")             # coupling
    m.lathe((RISER_X + 0.025, TOP_Y, z), X, [(0, PIPE_34), (xl - RISER_X - 0.050, PIPE_34)], 12, "iron")
    m.elbow((RISER_X, TOP_Y, z), -Y, X, PIPE_34)
    m.elbow((xl, TOP_Y, z), -X, -Y, PIPE_34)
    m.elbow((xr, TOP_Y, z), -Y, -Z, PIPE_34)
    m.lathe((xr, TOP_Y, z - 0.025), -Z, [(0, PIPE_34), (z - 0.025, PIPE_34)], 12, "iron")
    m.lathe((xr, TOP_Y - 0.001, 0), Z, [(0.005, 0.0195), (0.018, 0.0185), (0.020, PIPE_34)], 12, "iron")
    m.box((xr - 0.034, TOP_Y - 0.019, 0.0), (xr + 0.034, TOP_Y + 0.019, 0.0055), "iron", 0.0015)                                # wall flange
    for s in (-1, 1):
        m.bolt((xr + s * 0.0265, TOP_Y, 0.0055), Z, 0.0045, 0.0035)
    for x in (xl, xr):
        m.lathe((x, 0.612, z), Y, [(0, 0.0270), (0.024, 0.0255), (0.030, 0.0215)], 12, "enamel", cap1=True)                      # cast spud boss
        m.lathe((x, 0.641, z), Y, [(0, 0.0185), (0.011, 0.0185)], 10, "brass")     # thread
        m.lathe((x, 0.652, z), Y, [(0, 0.0255), (0.021, 0.0255), (0.024, 0.0220)], 8, "zinc", True, True, smooth=False, phase=0.5)   # swivel nut
        m.lathe((x, 0.676, z), Y, [(0, 0.0180), (0.011, 0.0225), (0.030, 0.0225), (0.032, PIPE_34), (TOP_Y - 0.676 - 0.025, PIPE_34)], 10, "iron")
    m.box((xl, 0.6900, z - 0.0110), (xr, 0.7040, z + 0.0110), "iron")                                                            # meter bar


def make_gas_meter():
    m = Mesh()
    gas_case(m)
    gas_index(m)
    gas_supply(m)
    gas_top_piping(m)
    return m


def make_gas_glass_dome():
    m = Mesh()

    def rr(w, h, r, z):
        return [V(GAS_X + x, INDEX_Y + y, z) for x, y in rrect(w, h, r, 3)]
    m.loft([rr(0.1310, 0.0765, 0.011, 0.2032), rr(0.1290, 0.0745, 0.011, 0.2250), rr(0.1240, 0.0695, 0.0105, 0.2340), rr(0.1130, 0.0585, 0.0090, 0.2388),
            rr(0.0980, 0.0435, 0.0070, 0.2400)], "stainless", cap1=True)
    return m


# =============================================================================
# PGE ELECTRIC METER
# =============================================================================

BOX_Y = 0.600                                    # middle of the box and axis of the meter
BOX_W, BOX_H = 0.280, 0.420
COVER_Z = 0.128                                  # front of the cover; the hood overhangs it to 0.140
MAST_Z, MAST_R, MAST_TOP = 0.062, 0.0302, 1.850  # 2 in rigid conduit
FACE_Z, FACE_R = 0.205, 0.0685


def pge_box(m):
    y0, y1 = BOX_Y - BOX_H / 2, BOX_Y + BOX_H / 2

    def rr(grow, r, z):
        return [V(x, BOX_Y + y, z) for x, y in rrect(BOX_W + 2 * grow, BOX_H + 2 * grow, r, 2)]
    # Bent box, shadow gap, then the lipped cover with rolled edges.
    m.loft([rr(0, 0.008, 0.0), rr(0, 0.008, 0.104), rr(-0.003, 0.006, 0.105), rr(-0.003, 0.006, 0.108), rr(0.0015, 0.008, 0.109),
            rr(0.0015, 0.008, COVER_Z - 0.004), rr(-0.0025, 0.006, COVER_Z)], "socket", cap1=True)
    m.lathe((0, BOX_Y, COVER_Z - 0.001), Z, [(0, 0.1110), (0.005, 0.1070), (0.005, 0.0900)], 24, "socket")                     # drawn collar
    # Rain hood: sloped top and a drip lip over the cover.
    hx = BOX_W / 2 + 0.006
    for poly in (((y1 - 0.004, 0.0), (y1 + 0.018, 0.0), (y1 + 0.006, 0.136), (y1 + 0.002, 0.140), (y1 - 0.004, 0.140)),
                 ((y1 - 0.016, 0.1355), (y1 - 0.0035, 0.1355), (y1 - 0.0035, 0.140), (y1 - 0.016, 0.140))):
        m.prism(poly, lambda p, e: V(hx if e else -hx, p[0], p[1]), "socket")
    # Mounting ears and side knockouts.
    for s in (-1, 1):
        for y in (y0 + 0.045, y1 - 0.060):
            m.box((min(s * 0.138, s * 0.155), y - 0.016, 0.0), (max(s * 0.138, s * 0.155), y + 0.016, 0.0030), "galv")
            m.bolt((s * 0.1480, y, 0.0030), Z, 0.0048, 0.0032)
        m.lathe((s * (BOX_W / 2 - 0.001), BOX_Y - 0.115, 0.055), X * s, [(0, 0.0215), (0.0022, 0.0205)], 12, "socket", cap1=True)
    # Bottom hinge, padlock hasp, and the yellow seal tag on its wire.
    for s in (-1, 1):
        m.lathe((s * 0.082 - 0.021, y0 + 0.001, COVER_Z - 0.002), X, [(0, 0.0052), (0.042, 0.0052)], 6, "stainless", True, True)
    m.box((-0.013, y0 - 0.0060, COVER_Z - 0.010), (0.013, y0 + 0.024, COVER_Z + 0.0025), "stainless", 0.0010)
    m.lathe((0, y0 + 0.011, COVER_Z + 0.0025), Z, [(0, 0.0090), (0.0055, 0.0090), (0.0055, 0.0042), (0, 0.0042)], 8, "stainless")
    m.tube([V(0.000, y0 + 0.011, COVER_Z + 0.0085), V(0.006, y0 + 0.003, COVER_Z + 0.0095), V(0.0125, y0 - 0.004, COVER_Z + 0.0060)], 0.0009, 4, "zinc")
    m.box((0.0005, y0 - 0.0265, COVER_Z + 0.0030), (0.0265, y0 - 0.0035, COVER_Z + 0.0050), "brass")
    m.decal((0.0135, y0 - 0.0150, COVER_Z + 0.0053), 0.0254, 0.0222, "pge_tag")
    # Printed plates.
    m.decal((0, y0 + 0.0590, COVER_Z + 0.0006), 0.0990, 0.0660, "warning")
    m.decal((0, y1 - 0.0400, COVER_Z + 0.0006), 0.1080, 0.0360, "pge_plate")


def pge_meter(m):
    # Stainless sealing ring; its clamp and barrel lock sit at the bottom.
    m.lathe((0, BOX_Y, COVER_Z + 0.002), Z, [(0, 0.0985), (0.006, 0.1010), (0.013, 0.0990), (0.0185, 0.0940), (0.0200, 0.0855)], 32, "stainless")
    ly = BOX_Y - 0.1035
    for s in (-1, 1):
        m.box((min(s * 0.005, s * 0.011), ly - 0.0080, COVER_Z + 0.003), (max(s * 0.005, s * 0.011), ly + 0.0070, COVER_Z + 0.017), "stainless", 0.0012)
    m.lathe((-0.019, ly - 0.0015, COVER_Z + 0.0105), X, [(0, 0.0060), (0.001, 0.0070), (0.034, 0.0070), (0.036, 0.0055)], 10, "zinc", True, True)
    # Chassis under glass: black base, bright frame, faceplate.
    m.lathe((0, BOX_Y, 0), Z, [(0.1310, 0.0870), (0.1480, 0.0840), (0.1500, 0.0770), (0.1620, 0.0750)], 22, "black")
    m.lathe((0, BOX_Y, 0), Z, [(0.1600, 0.0730), (0.1980, 0.0725), (FACE_Z + 0.0005, 0.0710), (FACE_Z + 0.0005, 0.0675)], 24, "stainless")
    m.disc_decal((0, BOX_Y, FACE_Z), FACE_R, 24, "elec_face")
    px = FACE_R / 256.0                                                       # metres per faceplate pixel

    def on_face(x, y):
        return (x - 256) * px, BOX_Y + (256 - y) * px
    lx, ly = on_face(256, 180)

    def rr(w, h, r, z):
        return [V(lx + x, ly + y, z) for x, y in rrect(w * px, h * px, r, 1)]
    m.loft([rr(350, 134, 0.003, FACE_Z - 0.001), rr(344, 128, 0.003, FACE_Z + 0.0035), rr(324, 108, 0.002, FACE_Z + 0.0035), rr(316, 100, 0.002, FACE_Z)], "black")   # LCD bezel
    _, dy = on_face(256, 368.5)
    m.lathe((0, dy - 0.0008, 0.1500), Y, [(0, 0.0640), (0.0016, 0.0640)], 24, "disk")                                # calibration disk edge
    first = len(m.f)
    for k, (h, face_up) in enumerate(((0.0008, True), (-0.0008, False))):
        q = [math.tau * i / 24 for i in range(24)]
        pts = [V(0.064 * math.cos(a), dy + h, 0.1500 + 0.064 * math.sin(a)) for a in q]
        uvs = [m.at("disk", 0.5 + 0.5 * math.cos(a), 0.5 - 0.5 * math.sin(a)) for a in q]
        m.face(pts[::-1] if face_up else pts, uvs[::-1] if face_up else uvs)
    m.orient(first)
    ox, oy = on_face(200, 450)
    m.lathe((ox, oy, FACE_Z - 0.0005), Z, [(0, 0.0092), (0.0070, 0.0084), (0.0070, 0.0058), (0.0030, 0.0052), (0.0030, 0.0)], 12, "black")     # optical port

def pge_conduits(m):
    y0, y1 = BOX_Y - BOX_H / 2, BOX_Y + BOX_H / 2
    # Threaded hub and rigid mast up to the eave.
    m.lathe((0, y1 + 0.002, MAST_Z), Y, [(0.008, 0.0500), (0.018, 0.0500), (0.021, 0.0430), (0.036, 0.0465), (0.048, 0.0465), (0.051, MAST_R)], 16, "cast")
    for a, b in ((y1 + 0.050, 1.120), (1.120, 1.400), (1.400, MAST_TOP)):
        m.lathe((0, a, MAST_Z), Y, [(0, MAST_R), (b - a, MAST_R)], 16, "galv", cap1=b == MAST_TOP)
    m.lathe((0, 1.366, MAST_Z), Y, [(0, MAST_R), (0.001, 0.0350), (0.067, 0.0350), (0.068, MAST_R)], 16, "galv")                  # coupling
    for y in (1.060, 1.660):                                                                                                     # two-hole straps
        outer = [V(-0.062, 0.003), V(-0.036, 0.003), V(-0.0335, 0.030)]
        outer += [V(-0.0335 * math.cos(a), MAST_Z + 0.0335 * math.sin(a)) for a in np.linspace(0, math.pi, 9)]
        outer += [V(0.0335, 0.030), V(0.036, 0.003), V(0.062, 0.003)]
        first, half, n = len(m.f), 0.013, len(outer)
        arc = np.concatenate([[0], np.cumsum([np.linalg.norm(b - a) for a, b in zip(outer, outer[1:])])]) / 0.25
        uv = m.patch("galv", 0.25, 0.05)
        inner = [V(p[0], 0.0) if p[1] < 0.004 else V(p[0], p[1]) + (V(0, MAST_Z) - p) * 0.095 for p in outer]
        for i in range(n - 1):
            (a, b), (c, d) = (outer[i], outer[i + 1]), (inner[i], inner[i + 1])

            def at(p, s):
                return V(p[0], y + s * half, p[1])
            m.face([at(a, -1), at(b, -1), at(b, 1), at(a, 1)], [uv(arc[i], 0.2), uv(arc[i + 1], 0.2), uv(arc[i + 1], 0.8), uv(arc[i], 0.8)], True)
            m.face([at(a, 1), at(b, 1), at(d, 1), at(c, 1)], [uv(arc[i], 0.8), uv(arc[i + 1], 0.8), uv(arc[i + 1], 1), uv(arc[i], 1)])
            m.face([at(c, -1), at(d, -1), at(b, -1), at(a, -1)], [uv(arc[i], 0), uv(arc[i + 1], 0), uv(arc[i + 1], 0.2), uv(arc[i], 0.2)])
        m.orient(first)
        for s in (-1, 1):
            m.bolt((s * 0.050, y, 0.003), Z, 0.0060, 0.0045)

    # Load side: PVC sweep out of the bottom and straight back into the wall.
    lx, lz = -0.075, 0.060
    m.lathe((lx, y0 + 0.001, lz), -Y, [(0, 0.0290), (0.010, 0.0290), (0.011, 0.0255), (0.030, 0.0255), (0.031, 0.0211)], 12, "pvc")
    m.tube(fillet([(lx, y0 - 0.020, lz), (lx, 0.300, lz), (lx, 0.300, 0.0)], 0.040, 4), 0.0211, 12, "pvc")
    m.lathe((lx, 0.300, 0.0), Z, [(0, 0.0370), (0.004, 0.0360), (0.005, 0.0255), (0.014, 0.0211)], 12, "pvc")

    # Grounding: bare copper down the siding to a clamp on the ground rod.
    gx, rx, rz = 0.078, 0.092, 0.040
    m.lathe((gx, y0 + 0.001, 0.050), -Y, [(0, 0.0110), (0.012, 0.0110), (0.014, 0.0050)], 8, "zinc", smooth=False)
    wire = fillet([(gx, y0 - 0.006, 0.050), (gx, 0.345, 0.050), (gx, 0.318, 0.0055), (gx, 0.120, 0.0055), (rx - 0.010, 0.085, rz - 0.006), (rx - 0.010, 0.040, rz - 0.001)], 0.012, 1)
    m.tube(wire, 0.0036, 5, "copper", cap1=True)
    for y in (0.285, 0.165):
        m.box((gx - 0.014, y - 0.005, 0.0), (gx + 0.014, y + 0.005, 0.0100), "galv", 0.0025)
    m.lathe((rx, 0.0, rz), Y, [(0, 0.0080), (0.078, 0.0080), (0.084, 0.0060)], 10, "copper", True, True)
    m.lathe((rx - 0.003, 0.048, rz), Y, [(0, 0.0150), (0.002, 0.0170), (0.016, 0.0170), (0.018, 0.0150)], 8, "brass", True, True, smooth=False)
    m.bolt((rx + 0.012, 0.057, rz), X, 0.0055, 0.0110, "brass")


def make_pge_meter_set():
    m = Mesh()
    pge_box(m)
    pge_meter(m)
    pge_conduits(m)
    return m


def make_pge_glass_dome():
    m = Mesh()
    m.lathe((0, BOX_Y, 0), Z, [(0.1450, 0.0862), (0.1500, 0.0835), (0.2330, 0.0810), (0.2460, 0.0775), (0.2540, 0.0690), (0.2580, 0.0540)], 30, "stainless", cap1=True)
    return m


BUILDERS = {GAS: make_gas_meter, PGE: make_pge_meter_set, GAS_GLASS: make_gas_glass_dome, PGE_GLASS: make_pge_glass_dome}


# =============================================================================
# CHECKS SHARED BY THE DRY RUN AND THE EXPORT
# =============================================================================

def check_contract(bounds, tris):
    """bounds: part -> (min, max)."""
    for name, (lo, hi) in bounds.items():
        print(f"  {name:24s} tris {tris[name]:5d}  min ({lo[0]:+.3f} {lo[1]:+.3f} {lo[2]:+.3f})  max ({hi[0]:+.3f} {hi[1]:+.3f} {hi[2]:+.3f})")
    total = sum(tris.values())
    print(f"  total tris {total} (allowed {MIN_TRIS}..{MAX_TRIS})")
    assert MIN_TRIS <= total <= MAX_TRIS, f"triangle count {total}"
    for body, glass in ((GAS, GAS_GLASS), (PGE, PGE_GLASS)):
        (lo, hi), (glo, ghi) = bounds[body], bounds[glass]
        assert abs(lo[1]) < 1e-4, f"{body}: min_y {lo[1]} is not grade"
        assert abs(lo[2]) < 1e-4, f"{body}: back {lo[2]} is not on the wall"
        kit = np.minimum(lo, glo), np.maximum(hi, ghi)
        off = max(np.abs(kit[0] - ENVELOPE[body][0]).max(), np.abs(kit[1] - ENVELOPE[body][1]).max())
        print(f"  {body}: outline within {off * 1000:.1f} mm of the previous GLB")
        assert off <= ENVELOPE_TOL, f"{body}: outline moved {off:.3f} m"
        assert ghi[2] > hi[2], f"{body} pokes through its glass"
    lo, hi = bounds[GAS]
    assert lo[0] >= -0.26 and hi[0] <= 0.26 and hi[1] <= 0.90 and bounds[GAS_GLASS][1][2] <= 0.26, "gas meter leaves its collider"
    assert abs(bounds[PGE][1][1] - MAST_TOP) < 1e-4, "service mast height"


def dry_run():
    """Everything that can be checked without Blender."""
    boxes = list(REGIONS.items())
    for i, (a, (ax0, ay0, ax1, ay1)) in enumerate(boxes):
        assert 0 <= ax0 < ax1 <= W and 0 <= ay0 < ay1 <= H, a
        for b, (bx0, by0, bx1, by1) in boxes[i + 1:]:
            assert ax1 <= bx0 or bx1 <= ax0 or ay1 <= by0 or by1 <= ay0, f"regions {a} and {b} overlap"
    bounds, tris = {}, {}
    for name, build in BUILDERS.items():
        p, uv, _ = build().arrays()
        area = np.linalg.norm(np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]), axis=1) / 2
        d1, d2 = uv[:, 1] - uv[:, 0], uv[:, 2] - uv[:, 0]
        uv_area = np.abs(d1[:, 0] * d2[:, 1] - d1[:, 1] * d2[:, 0]) * W * H / 2
        assert np.isfinite(p).all() and np.isfinite(uv).all(), name
        assert uv.min() >= 0 and uv.max() <= 1, f"{name}: UV outside the atlas"
        assert area.min() > 1e-10, f"{name}: {int((area <= 1e-10).sum())} degenerate triangles"
        print(f"  {name}: {int((uv_area < 0.01).sum())} triangles without UV area")
        bounds[name], tris[name] = (p.min((0, 1)), p.max((0, 1))), len(p)
    check_contract(bounds, tris)
    for k, v in build_atlas().items():
        print(f"  {k:9s} {v.shape[1]}x{v.shape[0]}  max RGB {(v.max((0, 1)) * 255).round().astype(int).tolist()}  mean {(v.mean((0, 1)) * 255).round().astype(int).tolist()}")
        assert np.isfinite(v).all() and v.max() * 255 >= MIN_PEAK, k
    print("  dry run passed")


# =============================================================================
# BLENDER: MATERIALS, EXPORT, FILE CHECK
# =============================================================================

def packed_image(name, rgb, data):
    """Through a PNG on disk, so that the exporter embeds real pixels and not an unsaved buffer."""
    path = TMP / f"{name}.png"
    gen = bpy.data.images.new(name + "_gen", W, H, alpha=False)
    px = np.ones((H, W, 4), np.float32)
    px[..., :3] = np.flipud(rgb)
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


def principled(name):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out, b = nt.nodes.new("ShaderNodeOutputMaterial"), nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(b.outputs["BSDF"], out.inputs["Surface"])
    return m, nt, b


def make_opaque_material(images):
    m, nt, b = principled("v15_portland_utility_opaque")
    m.use_backface_culling = True

    def tex(k):
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = images[k]
        return t.outputs["Color"]
    nt.links.new(tex("albedo"), b.inputs["Base Color"])
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(tex("orm"), sep.inputs["Color"])
    nt.links.new(sep.outputs["Green"], b.inputs["Roughness"])
    nt.links.new(sep.outputs["Blue"], b.inputs["Metallic"])
    nm = nt.nodes.new("ShaderNodeNormalMap")
    nt.links.new(tex("normal"), nm.inputs["Color"])
    nt.links.new(nm.outputs["Normal"], b.inputs["Normal"])
    nt.links.new(tex("emissive"), b.inputs["Emission Color"])
    b.inputs["Emission Strength"].default_value = 1.0
    grp = bpy.data.node_groups.new("glTF Material Output", "ShaderNodeTree")
    grp.interface.new_socket("Occlusion", in_out="INPUT", socket_type="NodeSocketFloat")
    gn = nt.nodes.new("ShaderNodeGroup")
    gn.node_tree = grp
    nt.links.new(sep.outputs["Red"], gn.inputs["Occlusion"])
    return m


GLASS = {   # part: (material, tint, alpha). Mid-grey tints: at these alphas a near-white pane turns milky in sunlight.
    GAS_GLASS: ("v15_portland_utility_glass_gas", (0.50, 0.55, 0.57), 0.26),
    PGE_GLASS: ("v15_portland_utility_glass_electric", (0.48, 0.54, 0.58), 0.24),
}


def make_glass_material(name, tint, alpha):
    """Alpha-blended clearcoat. No transmission: with it three.js would redraw the whole scene for each pane."""
    m, _, b = principled(name)
    m.use_backface_culling = False
    m.surface_render_method = "BLENDED"
    b.inputs["Base Color"].default_value = (*tint, 1.0)
    for k, v in (("Alpha", alpha), ("Roughness", 0.04), ("Metallic", 0.0), ("IOR", 1.5), ("Coat Weight", 1.0), ("Coat Roughness", 0.04)):
        b.inputs[k].default_value = v
    return m


def to_object(name, m, mat):
    me = bpy.data.meshes.new(name)
    me.from_pydata([(p[0], -p[2], p[1]) for p in m.v], [], m.f)
    me.uv_layers.new(name="UVMap").data.foreach_set("uv", [c for f in m.uv for uv in f for c in uv])
    me.polygons.foreach_set("use_smooth", m.smooth)
    me.materials.append(mat)
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
    bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 3])
    bm.normal_update()
    for e in bm.edges:
        e.smooth = len(e.link_faces) == 2 and e.calc_face_angle(math.pi) < math.radians(SHARP_DEG)
    bm.to_mesh(me)
    bm.free()
    me.validate()
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def verify_glb():
    data = OUT.read_bytes()
    jl = struct.unpack_from("<I", data, 12)[0]
    g, blob = json.loads(data[20:20 + jl]), data[20 + jl + 8:]
    names = {n["name"]: n for n in g["nodes"]}
    assert set(names) == set(BUILDERS), f"nodes {sorted(names)}"
    bounds, tris = {}, {}
    for name, node in names.items():
        assert not {"translation", "rotation", "scale", "matrix"} & set(node), f"{name}: the game ignores node transforms"
        prims = g["meshes"][node["mesh"]]["primitives"]
        assert len(prims) == 1, f"{name}: the game draws one surface"
        acc = g["accessors"][prims[0]["attributes"]["POSITION"]]
        bounds[name] = np.array(acc["min"]), np.array(acc["max"])
        tris[name] = g["accessors"][prims[0]["indices"]]["count"] // 3
        mat = g["materials"][prims[0]["material"]]
        pbr = mat["pbrMetallicRoughness"]
        if name in GLASS:
            assert mat.get("alphaMode") == "BLEND" and abs(pbr["baseColorFactor"][3] - GLASS[name][2]) < 0.005, f"{name}: glass alpha"
            assert abs(pbr["roughnessFactor"] - 0.04) < 0.005, f"{name}: glass roughness"
            assert mat["extensions"]["KHR_materials_clearcoat"]["clearcoatFactor"] == 1, f"{name}: clearcoat"
        else:
            assert mat.get("alphaMode", "OPAQUE") == "OPAQUE" and not mat.get("doubleSided"), name
            assert {"baseColorTexture", "metallicRoughnessTexture"} <= set(pbr) and {"normalTexture", "occlusionTexture", "emissiveTexture"} <= set(mat), f"{name}: textures"
    check_contract(bounds, tris)
    assert len(g["materials"]) == 3 and len(g["images"]) == 4, "materials or images"
    for im in g["images"]:
        bv = g["bufferViews"][im["bufferView"]]
        raw = blob[bv.get("byteOffset", 0):][:bv["byteLength"]]
        assert raw[:8] == b"\x89PNG\r\n\x1a\n", im
        p = TMP / f"check_{im['name']}.png"
        p.write_bytes(raw)
        img = bpy.data.images.load(str(p))
        img.colorspace_settings.name = "Non-Color"
        px = np.empty(len(img.pixels), np.float32)
        img.pixels.foreach_get(px)
        rgb = px.reshape(-1, img.channels)[:, :3] * 255
        print(f"  PNG {im['name']:32s} {img.size[0]}x{img.size[1]}  max RGB {rgb.max():.0f}  mean {rgb.mean():.1f}  {len(raw) / 1e6:.2f} MB")
        assert tuple(img.size) == (W, H) and rgb.max() >= MIN_PEAK, im["name"]
        assert "emissive" in im["name"] or rgb.mean() > 40, f"{im['name']} is too dark"
        bpy.data.images.remove(img)
    print(f"  {len(data) / 1e6:.2f} MB")


# =============================================================================
# INSPECTION SHEET
# =============================================================================

VIEWS = (   # name, parts shown, camera, target, lens (36 mm sensor)
    ("gas_front_34", "gas", (-0.62, 0.66, 1.40), (-0.02, 0.395, 0.10), 46),
    ("gas_side_profile", "gas", (-1.38, 0.58, 0.62), (-0.02, 0.395, 0.105), 48),
    ("elec_front_34", "elec", (0.40, 0.72, 0.98), (0.0, 0.600, 0.09), 54),
    ("both_mounted_wall", "both", (-0.15, 1.20, 3.90), (0.40, 0.930, 0.05), 50),
)
SIDE_BY_SIDE_M = 0.85


def g2b(p):
    return (p[0], -p[2], p[1])


def render(folder):
    """Four Cycles views of the exported file, 1024 x 768 each, and their 2 x 2 sheet at 1024 x 768."""
    from mathutils import Vector
    folder.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(OUT))
    sc = bpy.context.scene
    obs = {k: bpy.data.objects[k] for k in BUILDERS}
    sc.render.engine = "CYCLES"
    sc.cycles.samples, sc.cycles.use_denoising, sc.cycles.transparent_max_bounces = 96, True, 16
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 1024, 768, 100
    sc.render.image_settings.file_format = "PNG"
    sc.view_settings.view_transform = "AgX"
    world = bpy.data.worlds.new("studio")
    sc.world = world
    world.use_nodes = True
    bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs[0].default_value, bg.inputs[1].default_value = (0.72, 0.78, 0.86, 1), 0.65

    def aim(ob, at):
        ob.rotation_euler = (Vector(g2b(at)) - ob.location).to_track_quat("-Z", "Y").to_euler()

    def solid(name, verts, faces, rgb, rough):
        me = bpy.data.meshes.new(name)
        me.from_pydata([g2b(v) for v in verts], [], faces)
        mat, _, b = principled(name)
        b.inputs["Base Color"].default_value, b.inputs["Roughness"].default_value = (*rgb, 1), rough
        me.materials.append(mat)
        sc.collection.objects.link(bpy.data.objects.new(name, me))
    # Clapboard with 4 in exposure; its butt edges stand on the mounting plane z = 0. Concrete in front.
    verts, faces = [], []
    for i in range(30):
        y, n = 0.02 + i * 0.102, len(verts)
        verts += [(sx, yy, zz) for yy, zz in ((y, -0.012), (y, -0.0005), (y + 0.102, -0.011)) for sx in (-1.6, 2.6)]
        faces += [(n, n + 1, n + 3, n + 2), (n + 2, n + 3, n + 5, n + 4)]
    solid("clapboard", verts, faces, (0.42, 0.50, 0.48), 0.60)
    solid("slab", [(-6, 0, 8), (6, 0, 8), (6, 0, -0.03), (-6, 0, -0.03)], [(0, 1, 2, 3)], (0.34, 0.33, 0.31), 0.85)
    for pos, size, power in (((-2.2, 2.6, 2.6), 1.4, 95), ((2.6, 1.6, 2.4), 1.6, 45), ((0.3, 3.2, 1.2), 1.0, 40)):
        li = bpy.data.objects.new("softbox", bpy.data.lights.new("softbox", "AREA"))
        li.data.energy, li.data.size = power, size
        li.location = g2b(pos)
        aim(li, (0.1, 0.5, 0.1))
        sc.collection.objects.link(li)
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    cam.data.clip_start = 0.02
    sheet = np.ones((768, 1024, 4), np.float32)
    for i, (name, shown, pos, at, lens) in enumerate(VIEWS):
        for k, ob in obs.items():
            ob.hide_render = shown == ("elec" if k in (GAS, GAS_GLASS) else "gas")
            ob.location.x = SIDE_BY_SIDE_M if shown == "both" and k in (PGE, PGE_GLASS) else 0.0
        cam.location, cam.data.lens = g2b(pos), lens
        aim(cam, at)
        path = folder / f"{name}.png"
        sc.render.filepath = str(path)
        bpy.ops.render.render(write_still=True)
        img = bpy.data.images.load(str(path))
        px = np.empty(len(img.pixels), np.float32)
        img.pixels.foreach_get(px)
        small = px.reshape(384, 2, 512, 2, img.channels).mean((1, 3))
        r, c = 1 - i // 2, i % 2                                              # Blender images start at the bottom row
        sheet[r * 384:(r + 1) * 384, c * 512:(c + 1) * 512, :3] = small[..., :3]
        bpy.data.images.remove(img)
    img = bpy.data.images.new("sheet", 1024, 768, alpha=False)
    img.pixels.foreach_set(sheet.ravel())
    img.filepath_raw, img.file_format = str(folder / "sheet.png"), "PNG"
    img.save()
    print(f"  inspection sheet {folder / 'sheet.png'}")


def main():
    global TMP
    if "--dry-run" in sys.argv:
        return dry_run()
    if bpy is None:
        sys.exit("Run this inside Blender, or with --dry-run.")
    TMP = Path(tempfile.mkdtemp(prefix="v16_meters_", dir="/tmp"))
    try:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        images = {k: packed_image(f"v15_portland_utility_{k}", v, k in ("normal", "orm")) for k, v in build_atlas().items()}
        opaque = make_opaque_material(images)
        for name, build in BUILDERS.items():
            to_object(name, build(), make_glass_material(*GLASS[name]) if name in GLASS else opaque)
        OUT.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", export_yup=True, export_materials="EXPORT", export_tangents=True)
        print(f"[v15_portland_utility_meters] {OUT}")
        verify_glb()
        if RENDER:
            render(RENDER)
    finally:
        shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001   Blender would exit 0
        import traceback
        traceback.print_exc()
        sys.exit(1)
