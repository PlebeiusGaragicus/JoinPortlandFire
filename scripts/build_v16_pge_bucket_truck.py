"""
V16-P2 PORTLAND GENERAL ELECTRIC LINE CREW BUCKET TRUCK (Blender 5.3 + NumPy)

Run:
  /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 \
      --python scripts/build_v16_pge_bucket_truck.py
      (inspection sheet as well:  -- --render /tmp/v16_pge_sheet)

Writes ONLY godot_sim/assets_v4/v15_pge_bucket_truck.glb

Conventions (Godot space, metres): nose = -Z, curb side = +X, tyres on Y = 0, origin under the middle of the truck.
2.42 x 3.35 x 7.80 m. As on the real truck (and on the TriMet bus), the cab mirrors stand outside the width.

Nodes
  PGE_Body                   cab, interior, panes, chassis, service body, outriggers, pedestal
  Aerial_Turntable           origin on the slewing axis.               rotation.y = azimuth
    Aerial_Boom              origin on the main hinge pin, boom points to -Z.  rotation.x = +elevation (raises the bucket)
      Aerial_Bucket          origin on the bucket levelling pin. Optional: rotation.x = -elevation keeps the basket upright
  Strobe_Amber               lenses only, so the game can override the material of the whole node
  Wheel_FL / FR / RL / RR    origin on the axle. Rolling forward: rotation.x decreases

portland_civic_and_agency_fleet.gd repaints materials whose name contains "glass" or "window" as opaque black (since V16 only
if they are opaque). The tinted panes are called PGE_Tinted_Pane to stay clear of that: the cab has a real interior behind them.

All geometry and texture code below is plain NumPy; only the sections after "BLENDER" need bpy.
"""
import json
import math
import struct
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

import numpy as np

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

OUT = Path(__file__).resolve().parent.parent / "godot_sim/assets_v4/v15_pge_bucket_truck.glb"
RENDER = Path(sys.argv[sys.argv.index("--render") + 1]) if "--render" in sys.argv else None
MIN_TRIS, MAX_TRIS = 13000, 17000
MIN_PEAK = 200
PI = math.pi

# --- Dimensions -------------------------------------------------------------------------------------------------------
HL, HW, TOP = 3.90, 1.21, 3.35
WHEEL_R, AXLE_F, AXLE_R, TRACK = 0.49, -2.90, 1.70, 2.04
ARCH_F, ARCH_R = 0.585, 0.60
HOOD_END = -2.28                          # hood / cab joint
CAB_BACK = -1.05
BELT, HEADER = 1.50, 2.16                 # window sill and top of the cab sides
XB = 1.18                                 # outer skin of the service body
BED_F, BED_R = -0.72, 3.55
SILL, PACK_TOP, PACK_IN, BED = 0.60, 1.74, 0.72, 1.02
SLEW = (0.0, 2.06, 1.60)                  # slewing ring: origin of Aerial_Turntable
HINGE = (0.0, 2.74, 1.74)                 # main hinge pin: origin of Aerial_Boom
LEVEL = (0.0, 2.74, -1.76)                # levelling pin: origin of Aerial_Bucket


def hex3(s):
    return tuple(int(s[i:i + 2], 16) / 255 for i in (1, 3, 5))


WHITE, BLUE, CYAN = hex3("#F1F4F6"), hex3("#005DAA"), hex3("#00A9E0")
NAVY, ORANGE, RED = hex3("#063A6B"), hex3("#FF6A13"), hex3("#C4161C")
REFLEX = (0.97, 0.97, 0.95)


def smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


# =============================================================================
# ATLAS: one 2048 px set of albedo, height (-> normal) and ORM
# =============================================================================

ATLAS = 2048
LIV_H, LIV_Y0, LIV_Y1 = 512, 0.40, 2.36
PPM = LIV_H / (LIV_Y1 - LIV_Y0)           # 261 px per metre, the same along the truck
LIV_Z = 2048 / PPM / 2

# key: (colour, roughness, metallic). 128 px cells, 16 per row from y = 1024
SWATCH = {
    "white": (WHITE, 0.20, 0.0), "blue": (BLUE, 0.20, 0.0), "cyan": (CYAN, 0.22, 0.0), "charcoal": ((0.085, 0.09, 0.10), 0.42, 0.0),
    "plastic": ((0.055, 0.057, 0.06), 0.62, 0.0), "rubber": ((0.045, 0.046, 0.048), 0.88, 0.0), "steel": ((0.60, 0.62, 0.64), 0.36, 0.90),
    "chrome": ((0.91, 0.925, 0.94), 0.07, 1.0), "alu": ((0.80, 0.815, 0.83), 0.24, 0.95), "chassis": ((0.050, 0.052, 0.056), 0.55, 0.15),
    "amber": ((1.0, 0.55, 0.05), 0.14, 0.0), "red": ((0.80, 0.03, 0.03), 0.14, 0.0), "lens": ((0.96, 0.98, 1.0), 0.06, 0.0),
    "orange": (ORANGE, 0.45, 0.0), "reflex": (REFLEX, 0.30, 0.0), "yellow": ((1.0, 0.77, 0.05), 0.34, 0.0),
    "trim": ((0.28, 0.295, 0.31), 0.72, 0.0), "trimdark": ((0.13, 0.137, 0.145), 0.68, 0.0), "seat": ((0.16, 0.175, 0.20), 0.90, 0.0),
    "headliner": ((0.60, 0.61, 0.60), 0.90, 0.0), "hose": ((0.035, 0.035, 0.038), 0.50, 0.0), "drum": ((0.24, 0.17, 0.13), 0.80, 0.35),
    "fiber": ((0.94, 0.945, 0.925), 0.16, 0.0), "fiberyellow": ((0.96, 0.62, 0.10), 0.42, 0.0), "liner": ((0.72, 0.745, 0.755), 0.48, 0.0),
    "brass": ((0.80, 0.62, 0.28), 0.30, 0.95), "mirror": ((0.95, 0.96, 0.97), 0.02, 1.0), "dark": ((0.018, 0.018, 0.020), 0.90, 0.0),
    "knobred": ((0.72, 0.05, 0.04), 0.35, 0.0), "knobgreen": ((0.08, 0.50, 0.18), 0.35, 0.0), "wood": ((0.52, 0.40, 0.26), 0.85, 0.0),
    "floor": ((0.10, 0.105, 0.11), 0.92, 0.0),
}
SW_POS = {k: (i % 16 * 128, 1024 + i // 16 * 128) for i, k in enumerate(SWATCH)}
# 256 px tiles at y = 1280: (x, metres covered)
TILE = {"diamond": (0, 0.55), "perf": (256, 0.34), "tread": (512, 1.0), "tyre": (768, 1.0), "galv": (1024, 0.60), "grip": (1280, 0.40), "fabric": (1536, 0.55), "track": (1792, 0.40)}
DECAL = {   # x, y, w, h
    "chev_l": (0, 1536, 208, 512), "chev_r": (208, 1536, 208, 512), "chev_c": (416, 1536, 512, 180), "pge": (928, 1536, 384, 192),
    "cluster": (1312, 1536, 256, 128), "plate": (1568, 1536, 192, 96), "407": (1760, 1536, 192, 96), "boomtext": (416, 1716, 512, 64),
    "danger": (928, 1728, 192, 128), "caution": (1120, 1728, 192, 128), "controls": (1312, 1664, 256, 192), "valves": (1568, 1632, 256, 128),
    "clean": (416, 1780, 512, 64), "dot": (416, 1860, 1024, 32), "stripes": (416, 1896, 1024, 64), "outrigger": (1568, 1764, 256, 92),
    "console": (1824, 1632, 192, 192), "maker": (1568, 1860, 256, 64), "crew": (416, 1964, 512, 72), "screen": (1440, 1936, 128, 96),
}

raster_text = None                        # set by the Blender part: (shape, text, cx, cy, font, width=, height=) -> bool mask
FONT_BOLD, FONT_BLACK = "sans", "black"


def grid(h, w):
    y, x = np.mgrid[0:h, 0:w].astype(np.float32) + 0.5
    return y, x


def mix(img, col, m):
    img += (np.array(col, np.float32) - img) * np.clip(m, 0, 1)[..., None].astype(np.float32)


def text(img, s, cx, cy, col, width, height=None, font=None):
    """Anti-aliased text centred on (cx, cy) pixels, no wider than width and no taller than height."""
    h, w = img.shape[:2]
    hh = (height or width * 0.6) / 2 + 4
    x0, x1 = max(int(cx - width / 2 - 4), 0), min(int(cx + width / 2 + 4), w)
    y0, y1 = max(int(cy - hh), 0), min(int(cy + hh), h)
    k = 4
    m = raster_text(((y1 - y0) * k, (x1 - x0) * k), s, (cx - x0) * k, (cy - y0) * k, font or FONT_BOLD, width=width * k, height=height * k if height else None)
    m = m.reshape(y1 - y0, k, x1 - x0, k).mean((1, 3))
    mix(img[y0:y1, x0:x1], col, m)


def noise(n, cells, seed):
    """Seamless value noise, 0..1."""
    g = np.random.default_rng(seed).random((cells, cells))
    t = np.arange(n) / n * cells
    i = t.astype(int)
    f = t - i
    f = f * f * (3 - 2 * f)
    j = (i + 1) % cells
    a = g[np.ix_(i, i)] * (1 - f)[None] + g[np.ix_(i, j)] * f[None]
    b = g[np.ix_(j, i)] * (1 - f)[None] + g[np.ix_(j, j)] * f[None]
    return (a * (1 - f)[:, None] + b * f[:, None]).astype(np.float32)


def pge_logo(img, cx, cy, width, col=BLUE, accent=CYAN):
    """Heavy PGE initials over a cyan wave."""
    text(img, "PGE", cx, cy, col, width, font=FONT_BLACK)
    h, w = img.shape[:2]
    y, x = grid(h, w)
    u = (x - cx) / (width / 2)
    wave = cy + width * (0.235 + 0.022 * np.sin(u * 3.0))
    mix(img, accent, smooth(1.2, 0.0, np.abs(y - wave) - width * 0.016 * np.sqrt(np.clip(1 - u * u, 0, 1))) * (np.abs(u) < 1))


def wave_top(z):
    """Upper edge of the blue field: a low tail on the cab door that climbs to the top of the body at the rear."""
    t = (z - BED_F) / (BED_R - BED_F)
    cab = 0.895 + 0.125 * smooth(-2.25, CAB_BACK, z)
    body = 1.02 + 0.10 * t + 0.62 * smooth(0.60, 1.08, t) ** 1.35
    return np.where(z < BED_F, cab, body)


def livery(side):
    """One side as 2048 x 512, as seen by someone standing beside the truck (so lettering reads correctly on both)."""
    y, x = grid(LIV_H, 2048)
    z = (x / PPM - LIV_Z) * (1 if side < 0 else -1)
    h = LIV_Y1 - y / PPM
    aa = 0.0035
    alb = np.ones((LIV_H, 2048, 3), np.float32) * np.array(WHITE, np.float32)
    hgt = np.zeros((LIV_H, 2048), np.float32)
    ao = np.ones((LIV_H, 2048), np.float32)
    rough = np.full((LIV_H, 2048), 0.20, np.float32)
    top = wave_top(z)
    slope = np.sqrt(1 + (np.gradient(top, axis=1) * PPM) ** 2)
    d = (h - top) / slope
    art = z > HOOD_END
    grow = 0.35 + 0.65 * smooth(-2.25, 2.0, z)
    mix(alb, BLUE, smooth(aa, -aa, d) * art)
    a, b = 0.026 * grow, 0.092 * grow
    mix(alb, CYAN, smooth(a - aa, a + aa, d) * smooth(b + aa, b - aa, d) * art)
    a, b = 0.112 * grow, 0.128 * grow
    mix(alb, BLUE, smooth(a - aa, a + aa, d) * smooth(b + aa, b - aa, d) * art)

    def px(zz, yy):
        return ((zz if side < 0 else -zz) + LIV_Z) * PPM, (LIV_Y1 - yy) * PPM
    pge_logo(alb, *px(-1.72, 1.315), 0.60 * PPM)
    text(alb, "Portland General Electric", *px(-1.72, 1.128), NAVY, 0.64 * PPM)
    pge_logo(alb, *px(-0.25, 1.46), 0.58 * PPM)
    text(alb, "Portland General Electric", *px(1.23, 1.485), BLUE, 1.96 * PPM)
    text(alb, "portlandgeneral.com", *px(1.70, 1.352), NAVY, 0.74 * PPM)
    text(alb, "LINE CREW", *px(2.65, 0.95), WHITE, 0.44 * PPM)
    text(alb, "407", *px(3.24, 0.95), WHITE, 0.38 * PPM, font=FONT_BLACK)

    def seam(mask, depth=1.6, dark=0.62):
        hgt[mask] -= depth
        alb[mask] *= 1 - dark
        ao[mask] *= 0.45
    w = 0.0042
    door = (h > 0.93) & (h < BELT + 0.02)
    seam((np.abs(z + 2.185) < w) & door)
    seam((np.abs(z + 1.245) < w) & (h > 0.93) & (h < 2.13))
    seam((np.abs(h - 0.93) < w) & (z > -2.185) & (z < -1.245))
    hgt[(np.abs(h - 1.475) < 0.010) & (z > HOOD_END) & (z < CAB_BACK)] += 1.2        # belt crease
    for yy in (0.672, 1.705):                                                           # body rivets
        r = np.hypot((z + 0.05) % 0.10 - 0.05, h - yy)
        m = (r < 0.0075) & (z > BED_F + 0.02) & (z < BED_R - 0.02)
        hgt[m] += 1.3
        alb[m] *= 0.93
    dot = (h > 0.606) & (h < 0.656) & (z > BED_F + 0.02) & (z < BED_R - 0.02)            # DOT-C2 tape: 11 in red, 7 in white
    red = (z - BED_F) % 0.46 < 0.28
    alb[dot & red], alb[dot & ~red] = RED, REFLEX
    comb = (np.sin(x * 1.5) * np.sin(y * 1.5) > 0.55) & dot
    alb[comb] *= 0.88
    rough[dot] = 0.34
    film = 0.20 * smooth(1.02, 0.50, h) * (0.45 + 0.9 * np.tile(noise(512, 24, 7), (1, 4)))    # light road film
    alb *= (1 - film)[..., None] * 1.0
    alb += np.array((0.30, 0.28, 0.25), np.float32) * (film * 0.55)[..., None]
    rough += film * 1.3
    orm = np.dstack((ao, rough, np.zeros_like(ao)))
    return alb, hgt, orm


def atlas():
    n = ATLAS
    alb = np.ones((n, n, 3), np.float32) * np.array(WHITE, np.float32)
    hgt = np.zeros((n, n), np.float32)
    orm = np.ones((n, n, 3), np.float32) * np.array((1.0, 0.3, 0.0), np.float32)
    for side, y0 in ((-1, 0), (1, LIV_H)):
        alb[y0:y0 + LIV_H], hgt[y0:y0 + LIV_H], orm[y0:y0 + LIV_H] = livery(side)
    grain = noise(128, 24, 3)
    for key, (rgb, ro, me) in SWATCH.items():
        x0, y0 = SW_POS[key]
        s = (slice(y0, y0 + 128), slice(x0, x0 + 128))
        k = 0.0 if key in ("white", "blue", "cyan", "lens", "mirror") else 0.10
        alb[s] = np.clip(np.array(rgb) * (1 + k * (grain - 0.5))[..., None], 0, 1)
        orm[s] = np.dstack((np.ones_like(grain), np.clip(ro + (0.10 if k else 0.0) * (grain - 0.5), 0.02, 1), np.full_like(grain, me)))

    def tile(key):
        x0 = TILE[key][0]
        s = (slice(1280, 1536), slice(x0, x0 + 256))
        return alb[s], hgt[s], orm[s]
    y, x = grid(256, 256)
    fine, coarse = noise(256, 64, 11), noise(256, 12, 12)
    # Aluminium tread plate: alternating lozenges
    a, e, o = tile("diamond")
    a[:] = (np.array((0.74, 0.755, 0.77)) * (0.90 + 0.16 * coarse + 0.06 * fine)[..., None])
    o[:] = (1.0, 0.34, 0.90)
    lug = np.zeros((256, 256), np.float32)
    for px in range(8):
        for py in range(8):
            ang = PI / 4 if (px + py) % 2 else -PI / 4
            dx, dy = (x - (px * 32 + 16) + 128) % 256 - 128, (y - (py * 32 + 16) + 128) % 256 - 128
            u, v = dx * math.cos(ang) + dy * math.sin(ang), -dx * math.sin(ang) + dy * math.cos(ang)
            lug = np.maximum(lug, smooth(1.15, 0.75, np.hypot(u / 13.0, v / 4.2)))
    e[:] = lug * 2.6
    a *= (1 + 0.16 * lug)[..., None]
    o[..., 1] -= 0.12 * lug
    # Perforated chrome / step metal
    a, e, o = tile("perf")
    hx, hy = x % 32 - 16, y % 32 - 16
    hole = np.minimum(np.hypot(hx, hy), np.hypot((x + 16) % 32 - 16, (y + 16) % 32 - 16))
    m = smooth(8.5, 6.5, hole)
    a[:] = np.array((0.80, 0.81, 0.825))
    mix(a, (0.012, 0.012, 0.014), m)
    o[:] = np.dstack((1 - 0.7 * m, 0.20 + 0.7 * m, 0.95 * (1 - m)))
    e[:] = -2.5 * m + 1.0 * smooth(3.0, 0.0, np.abs(hole - 10.5))
    # Tyre tread, two pitches per tile; v runs across the width
    a, e, o = tile("tread")
    lugs = np.ones((256, 256), np.float32)
    for c in (72, 128, 184):
        lugs *= smooth(4.0, 8.0, np.abs(y - c - 3.0 * np.sin(x * 2 * PI / 64)))
    edge = np.abs(y - 128)
    lugs *= np.where(edge > 62, smooth(5, 10, np.abs((x + edge * 0.25) % 128 - 64)), 1)
    sipe = (np.abs((x + y * 0.35) % 32 - 16) < 1.4) & (edge < 54)
    lugs *= np.where(sipe, 0.55, 1)
    a[:] = np.array((0.082, 0.083, 0.086)) * (0.35 + 0.75 * lugs + 0.25 * fine * lugs)[..., None]
    o[:] = np.dstack((0.35 + 0.65 * lugs, np.full_like(x, 0.92), np.zeros_like(x)))
    e[:] = 5.0 * lugs
    # Tyre sidewall, projected along the axle: the tile spans 1 m
    a, e, o = tile("tyre")
    r, ang = np.hypot(x - 128, y - 128) / 256, np.arctan2(y - 128, x - 128)
    a[:] = np.array((0.074, 0.075, 0.078)) * (0.9 + 0.3 * fine)[..., None]
    o[:] = (1.0, 0.86, 0.0)
    for rr in (0.305, 0.325, 0.435, 0.452):
        e[:] += 1.2 * smooth(0.006, 0.002, np.abs(r - rr))
    band = (r > 0.345) & (r < 0.405)                                                     # raised lettering blocks
    glyph = (np.sin(ang * 64) > -0.1) & (np.sin(ang * 23 + 1.0) > -0.35) & (np.cos(ang * 2) > 0.1)
    e[band & glyph] += 1.5
    a[band & glyph] *= 1.9
    e[:] += 0.9 * ((r > 0.455) & (np.sin(ang * 96) > 0))
    a *= (1 + 0.9 * smooth(0.45, 0.49, r))[..., None]
    # Galvanised steel: spangle
    a, e, o = tile("galv")
    rng = np.random.default_rng(5)
    pts, tone = rng.random((260, 2)) * 256, rng.random(260)
    dist = np.stack([np.hypot((x - p[0] + 128) % 256 - 128, (y - p[1] + 128) % 256 - 128) for p in pts])
    cell = tone[dist.argmin(0)].astype(np.float32)
    a[:] = np.array((0.66, 0.68, 0.695)) * (0.91 + 0.11 * cell + 0.08 * fine)[..., None]
    o[:] = np.dstack((np.ones_like(x), 0.36 + 0.16 * cell, np.full_like(x, 0.85)))
    # Grip-strut / non-skid
    a, e, o = tile("grip")
    bump = smooth(0.52, 0.72, noise(256, 96, 21))
    a[:] = np.array((0.085, 0.087, 0.09)) * (0.8 + 0.5 * bump)[..., None]
    o[:] = (1.0, 0.95, 0.0)
    e[:] = bump * 1.8
    # Seat cloth with stitched channels
    a, e, o = tile("fabric")
    weave = 0.5 + 0.5 * np.sin(x * PI / 2) * np.sin(y * PI / 2)
    chan = np.abs(x % 64 - 32) / 32
    a[:] = np.array((0.15, 0.165, 0.19)) * (0.8 + 0.3 * weave)[..., None]
    mix(a, (0.02, 0.19, 0.36), (np.abs(x - 128) < 40).astype(np.float32) * 0.6)
    a *= (1 - 0.55 * (chan > 0.95))[..., None]
    o[:] = (1.0, 0.92, 0.0)
    e[:] = 3.0 * np.sqrt(np.clip(1 - chan ** 2, 0, 1)) + 0.5 * weave
    # Energy-chain links of the hose carrier
    a, e, o = tile("track")
    link = smooth(1.0, 5.0, np.abs(x % 64 - 32)) * smooth(10, 16, y % 128) * smooth(118, 112, y % 128)
    a[:] = np.array((0.060, 0.062, 0.066)) * (0.45 + 0.75 * link)[..., None]
    o[:] = (1.0, 0.55, 0.0)
    e[:] = 3.0 * link

    def dec(key, bg, ro=0.25, me=0.0):
        x0, y0, w, h = DECAL[key]
        s = (slice(y0, y0 + h), slice(x0, x0 + w))
        alb[s], orm[s] = bg, (1.0, ro, me)
        return alb[s], hgt[s], orm[s], w, h
    for key, s, w_m in (("chev_l", -1, 208), ("chev_r", 1, 208), ("chev_c", 0, 512)):     # 6 in stripes, falling away from the centre
        a, e, o, w, h = dec(key, REFLEX, 0.32)
        yy, xx = grid(h, w)
        u = np.abs(xx - w / 2) if s == 0 else (xx if s > 0 else w - xx)
        p = (yy - u) % 142                                                              # as seen from behind, left body side is on the left
        mix(a, ORANGE, smooth(0, 1.5, p) * smooth(72.5, 71, p))
        a *= (1 - 0.07 * (np.sin(xx * 1.1) * np.sin(yy * 1.1) > 0.5))[..., None]
    a, e, o, w, h = dec("pge", WHITE, 0.20)
    pge_logo(a, w * 0.5, h * 0.37, w * 0.66)
    text(a, "Portland General Electric", w * 0.5, h * 0.88, NAVY, w * 0.90, h * 0.16)
    a, e, o, w, h = dec("cluster", (0.02, 0.024, 0.03), 0.15)
    yy, xx = grid(h, w)
    for cx, r, num in ((0.22, 0.40, "MPH"), (0.62, 0.40, "RPM")):
        d, ang = np.hypot(xx - w * cx, yy - h * 0.5), np.arctan2(yy - h * 0.5, xx - w * cx)
        ticks = (np.abs(d - h * r * 0.90) < 5) & (np.abs(((ang * 18 / PI) % 1) - 0.5) > 0.36) & ~((ang > PI * 0.30) & (ang < PI * 0.70))
        needle = (np.abs((yy - h * 0.5) + (xx - w * cx) * 0.7) < 2.0) & (d < h * r * 0.8) & (xx < w * cx)
        for m, col in ((np.abs(d - h * r) < 1.8, (0.75, 0.78, 0.80)), (ticks, (0.95, 0.97, 1.0)), (needle, (1.0, 0.30, 0.06))):
            mix(a, col, m)
        text(a, num, w * cx, h * 0.74, (0.9, 0.93, 1.0), h * 0.22)
    for k, col in enumerate(((0.2, 1.0, 0.3), (1.0, 0.65, 0.05), (1.0, 0.12, 0.08), (0.25, 0.55, 1.0))):
        mix(a, col, (np.abs(xx - w * 0.91) < 9) & (np.abs(yy - h * (0.2 + 0.2 * k)) < 7))
    a, e, o, w, h = dec("screen", (0.03, 0.10, 0.16), 0.10)
    text(a, "OUTAGE MAP", w * 0.5, h * 0.16, (0.8, 0.95, 1.0), w * 0.8)
    yy, xx = grid(h, w)
    mix(a, CYAN, ((np.abs(xx % 24 - 12) < 1) | (np.abs(yy % 18 - 9) < 1)) & (yy > h * 0.30))
    mix(a, (1.0, 0.25, 0.1), np.hypot(xx - w * 0.6, yy - h * 0.62) < 8)
    a, e, o, w, h = dec("plate", (0.74, 0.84, 0.90), 0.35)
    yy, xx = grid(h, w)
    mix(a, (0.55, 0.70, 0.80), yy > h * (0.62 - 0.12 * np.abs(np.sin(xx / w * 9.0))))
    mix(a, (0.24, 0.50, 0.34), ((np.abs(xx - w / 2) < (yy - h * 0.20) * 0.24) & (yy > h * 0.20) & (yy < h * 0.84)) * 0.5)
    text(a, "OREGON", w * 0.5, h * 0.13, (0.06, 0.12, 0.30), w * 0.34, h * 0.14)
    text(a, "T 40758", w * 0.5, h * 0.55, (0.03, 0.07, 0.20), w * 0.84, h * 0.46)
    a, e, o, w, h = dec("407", WHITE, 0.20)
    text(a, "407", w * 0.5, h * 0.5, BLUE, w * 0.84, h * 0.80, FONT_BLACK)
    a, e, o, w, h = dec("boomtext", WHITE, 0.20)
    text(a, "Portland General Electric", w * 0.5, h * 0.5, BLUE, w * 0.94, h * 0.78)
    a, e, o, w, h = dec("crew", BLUE, 0.20)
    text(a, "LINE CREW 407", w * 0.5, h * 0.5, WHITE, w * 0.90, h * 0.72)
    a, e, o, w, h = dec("clean", (1.0, 0.78, 0.08), 0.30)
    text(a, "INSULATED - KEEP CLEAN AND DRY", w * 0.5, h * 0.5, (0.03, 0.03, 0.03), w * 0.94, h * 0.62)
    a, e, o, w, h = dec("danger", WHITE, 0.35)
    yy, xx = grid(h, w)
    mix(a, RED, yy < h * 0.36)
    text(a, "DANGER", w * 0.5, h * 0.18, WHITE, w * 0.84, h * 0.26, FONT_BLACK)
    text(a, "HIGH VOLTAGE", w * 0.5, h * 0.53, (0.05, 0.05, 0.05), w * 0.88, h * 0.18)
    text(a, "STAY 10 FT AWAY", w * 0.5, h * 0.80, (0.05, 0.05, 0.05), w * 0.88, h * 0.16)
    a, e, o, w, h = dec("caution", (1.0, 0.77, 0.05), 0.35)
    yy, xx = grid(h, w)
    mix(a, (0.03, 0.03, 0.03), yy < h * 0.34)
    text(a, "CAUTION", w * 0.5, h * 0.17, (1.0, 0.77, 0.05), w * 0.84, h * 0.24, FONT_BLACK)
    text(a, "FREQUENT STOPS", w * 0.5, h * 0.53, (0.03, 0.03, 0.03), w * 0.88, h * 0.18)
    text(a, "KEEP BACK 50 FT", w * 0.5, h * 0.80, (0.03, 0.03, 0.03), w * 0.88, h * 0.16)
    a, e, o, w, h = dec("outrigger", (1.0, 0.77, 0.05), 0.35)
    text(a, "STAND CLEAR", w * 0.5, h * 0.30, (0.03, 0.03, 0.03), w * 0.86, h * 0.34, FONT_BLACK)
    text(a, "OF OUTRIGGERS", w * 0.5, h * 0.73, (0.03, 0.03, 0.03), w * 0.86, h * 0.28)
    a, e, o, w, h = dec("maker", WHITE, 0.25)
    text(a, "ALTEC", w * 0.5, h * 0.5, NAVY, w * 0.80, h * 0.72, FONT_BLACK)
    for key, labels in (("controls", ("LOWER BOOM", "UPPER BOOM", "ROTATE", "E-STOP")), ("valves", ("FL", "FR", "RL", "RR")), ("console", ("UP", "ROTATE", "STOP"))):
        a, e, o, w, h = dec(key, (0.62, 0.64, 0.66), 0.36, 0.6)
        yy, xx = grid(h, w)
        mix(a, (0.05, 0.05, 0.06), np.minimum(np.minimum(xx, w - xx), np.minimum(yy, h - yy)) < 5)
        nl = len(labels)
        for i, s in enumerate(labels):
            cx = w * (i + 0.5) / nl
            text(a, s, cx, h * 0.86, (0.04, 0.04, 0.05), w / nl * 0.78, h * 0.12)
            ring = np.hypot(xx - cx, yy - h * 0.45)
            mix(a, (0.05, 0.05, 0.06), ring < w / nl * 0.36)
            mix(a, RED if "STOP" in s else (0.85, 0.86, 0.87), ring < w / nl * 0.20)
            e += 2.0 * smooth(1.5, 0, ring - w / nl * 0.20)
    a, e, o, w, h = dec("dot", REFLEX, 0.32)
    yy, xx = grid(h, w)
    a[(xx % 208) < 126] = RED
    a, e, o, w, h = dec("stripes", REFLEX, 0.32)
    yy, xx = grid(h, w)
    u = np.abs(xx - w / 2)
    a[((yy - u) % 64) < 32] = ORANGE

    # Tangent space normals, +Y up as glTF wants them. Regions are padded by the UV insets, so seams between cells are never sampled.
    gy, gx = np.gradient(hgt)
    nrm = np.dstack((-gx * 0.55, gy * 0.55, np.ones_like(hgt)))
    nrm /= np.linalg.norm(nrm, axis=2, keepdims=True)
    return np.clip(alb, 0, 1), nrm * 0.5 + 0.5, np.clip(orm, 0, 1)


# =============================================================================
# MESH BUILDER (Godot space, pure NumPy)
# =============================================================================

def T(x, y, z):
    m = np.eye(4)
    m[:3, 3] = x, y, z
    return m


def R(ax, deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    i, j = {"x": (1, 2), "y": (2, 0), "z": (0, 1)}[ax]
    m = np.eye(4)
    m[i, i], m[j, j], m[i, j], m[j, i] = c, c, -s, s
    return m


UPRIGHT = R("z", 90)                      # lathe axis +X -> +Y
ALONG_Z = R("y", -90)                     # lathe axis +X -> +Z


def newell(p):
    q = np.roll(p, -1, 0)
    return np.array(((p[:, 1] - q[:, 1]) @ (p[:, 2] + q[:, 2]), (p[:, 2] - q[:, 2]) @ (p[:, 0] + q[:, 0]), (p[:, 0] - q[:, 0]) @ (p[:, 1] + q[:, 1])))


def unit(v):
    return v / max(np.linalg.norm(v), 1e-12)


def ortho(d):
    a = np.zeros(3)
    a[np.argmin(np.abs(d))] = 1
    return unit(np.cross(d, a))


class Mesh:
    def __init__(self, name, pivot=(0, 0, 0), parent=None):
        self.name, self.pivot, self.parent = name, np.array(pivot, float), parent
        self.v, self.f, self.uv, self.m, self.mats = [], [], [], [], []
        self.xf = np.eye(4)
        self.lamp = False

    @contextmanager
    def at(self, *ms):
        old = self.xf
        for m in ms:
            self.xf = self.xf @ m
        yield
        self.xf = old

    @contextmanager
    def lit(self):
        """Faces added inside use the emissive lamp material."""
        self.lamp = True
        yield
        self.lamp = False

    def face(self, pts, uvs, facing=None, mat=None):
        """Polygon; `facing` (local) turns it round if it looks the other way. Degenerate polygons are dropped."""
        p = np.asarray(pts, float)
        n = newell(p)
        if np.linalg.norm(n) < 2e-9:
            return
        uvs = list(uvs)
        flip = facing is not None and n @ np.asarray(facing, float) < 0
        if np.linalg.det(self.xf[:3, :3]) < 0:
            flip = not flip
        p = p @ self.xf[:3, :3].T + self.xf[:3, 3]
        if flip:
            p, uvs = p[::-1], uvs[::-1]
        mat = mat or ("PGE_Lamps" if self.lamp else "PGE_Atlas")
        if mat not in self.mats:
            self.mats.append(mat)
        i = len(self.v)
        self.v += list(p)
        self.f.append(list(range(i, i + len(p))))
        self.uv.append(uvs)
        self.m.append(self.mats.index(mat))

    def sw(self, pts, key, facing=None):
        """Polygon in a swatch, a tile, or ("paint") in the planar side livery."""
        p = np.asarray(pts, float)
        n = newell(p)
        if key == "paint":
            w = p @ self.xf[:3, :3].T + self.xf[:3, 3]
            nx = (self.xf[:3, :3] @ n)[0]
            if abs(nx) > 0.42 * np.linalg.norm(n):
                side = 1 if w[:, 0].mean() > 0 else -1
                u = (LIV_Z + w[:, 2] * -side) * PPM
                v = np.clip((LIV_Y1 - w[:, 1]) * PPM, 1.5, LIV_H - 1.5) + (LIV_H if side > 0 else 0)
                self.face(p, [(a / ATLAS, 1 - b / ATLAS) for a, b in zip(u, v)], facing)
                return
            key = "white"
        if key in SWATCH:
            (x0, y0), span, size = SW_POS[key], 88, 0.7
            x0, y0 = x0 + 20, y0 + 20
        else:
            x0, size = TILE[key]
            x0, y0, span = x0 + 5, 1285, 246
        ax = int(np.argmax(np.abs(n)))
        q = p[:, ((2, 1), (0, 2), (0, 1))[ax]]
        q = (q - q.min(0)) / size
        q = q / np.maximum(1.0, q.max(0))
        self.face(p, [((x0 + u * span) / ATLAS, 1 - (y0 + (1 - v) * span) / ATLAS) for u, v in q], facing)

    def tiled(self, o, du, dv, key, facing):
        """Rectangle o + du + dv cut into pieces no larger than one texture tile."""
        o, du, dv = (np.asarray(a, float) for a in (o, du, dv))
        nu, nv = (max(1, math.ceil(np.linalg.norm(a) / TILE[key][1] - 0.25)) for a in (du, dv))
        for i in range(nu):
            for j in range(nv):
                a = o + du * i / nu + dv * j / nv
                self.sw([a, a + du / nu, a + du / nu + dv / nv, a + dv / nv], key, facing)

    def decal(self, pts, key, facing=None):
        """pts: bottom left, bottom right, top right, top left as read."""
        x, y, w, h = DECAL[key]
        u0, u1, v0, v1 = (x + 2) / ATLAS, (x + w - 2) / ATLAS, 1 - (y + h - 2) / ATLAS, 1 - (y + 2) / ATLAS
        self.face(pts, [(u0, v0), (u1, v0), (u1, v1), (u0, v1)], facing)

    def sign(self, c, w, h, key, n):
        """Upright decal centred on c whose normal is n."""
        n = unit(np.asarray(n, float))
        r = unit(np.cross((0, 1, 0), n)) * w / 2
        u = unit(np.cross(n, r)) * h / 2
        c = np.asarray(c, float)
        self.decal([c - r - u, c + r - u, c + r + u, c - r + u], key, n)

    def pane(self, pts, facing):
        self.face(pts, [(0.0, 0.0)] * len(pts), facing, "PGE_Tinted_Pane")

    def box(self, lo, hi, key, skip="", bevel=0.0, keys=None):
        """Axis-aligned box. skip: faces left out, e.g. "-y+x". A bevelled box is always closed."""
        lo, hi = np.minimum(lo, hi).astype(float), np.maximum(lo, hi).astype(float)
        keys = keys or {}
        c, h = (lo + hi) / 2, (hi - lo) / 2
        q = min(bevel, 0.9 * h.min())
        for ax in range(3):
            a, b = [i for i in range(3) if i != ax]
            for s in (-1, 1):
                nm = "-+"[s > 0] + "xyz"[ax]
                if nm in skip:
                    continue
                f = np.zeros(3)
                f[ax] = s
                pts = []
                for u, v in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                    p = c.copy()
                    p[ax] += s * h[ax]
                    p[a] += u * (h[a] - q)
                    p[b] += v * (h[b] - q)
                    pts.append(p)
                self.sw(pts, keys.get(nm, key), f)
        if q <= 0:
            return
        for ax in range(3):                                                             # edges along ax
            a, b = [i for i in range(3) if i != ax]
            for sa in (-1, 1):
                for sb in (-1, 1):
                    pts = []
                    for e, k in ((-1, 0), (1, 0), (1, 1), (-1, 1)):
                        p = c.copy()
                        p[ax] += e * (h[ax] - q)
                        p[a] += sa * (h[a] - (q if k else 0))
                        p[b] += sb * (h[b] - (0 if k else q))
                        pts.append(p)
                    f = np.zeros(3)
                    f[a], f[b] = sa, sb
                    self.sw(pts, key, f)
        for s in np.array(np.meshgrid((-1, 1), (-1, 1), (-1, 1))).T.reshape(-1, 3):
            self.sw([c + s * (h - q * (1 - np.eye(3)[i])) for i in range(3)], key, s)

    def beam(self, p0, p1, w, h, key, bevel=0.0, skip="", up=(0, 1, 0)):
        """Box of width w and height h from p0 to p1 (its local Z)."""
        p0, p1 = np.asarray(p0, float), np.asarray(p1, float)
        z = unit(p1 - p0)
        x = np.cross(up, z)
        x = unit(x) if np.linalg.norm(x) > 1e-6 else ortho(z)
        m = np.eye(4)
        m[:3, 0], m[:3, 1], m[:3, 2], m[:3, 3] = x, np.cross(z, x), z, p0
        with self.at(m):
            self.box((-w / 2, -h / 2, 0), (w / 2, h / 2, np.linalg.norm(p1 - p0)), key, skip, bevel)

    def tube(self, pts, r, key, segs=6, caps=True, closed=False):
        p = np.asarray(pts, float)
        n = len(p)
        rings, up = [], None
        for i in range(n):
            a = p[(i - 1) % n] if closed or i else p[i]
            b = p[(i + 1) % n] if closed or i < n - 1 else p[i]
            d = unit(b - a)
            up = ortho(d) if up is None else unit(up - d * (up @ d))
            w = np.cross(d, up)
            k = 1.0
            if closed or 0 < i < n - 1:
                k = 1 / max(0.6, math.sqrt(max(0.0, (1 + unit(p[i] - a) @ unit(b - p[i])) / 2)))
            rings.append([p[i] + (up * math.cos(t) + w * math.sin(t)) * r * k for t in (2 * PI * j / segs for j in range(segs))])
        for i in range(n if closed else n - 1):
            A, B = rings[i], rings[(i + 1) % n]
            mid = (p[i] + p[(i + 1) % n]) / 2
            for j in range(segs):
                k = (j + 1) % segs
                q = [A[j], A[k], B[k], B[j]]
                self.sw(q, key, sum(q) / 4 - mid)
        if caps and not closed:                                                         # caps="end": the start is buried in something
            if caps != "end":
                self.sw(rings[0], key, p[0] - p[1])
            self.sw(rings[-1], key, p[-1] - p[-2])

    def lathe(self, prof, segs, keys, wobble=None):
        """Revolves (x, r) points around local X. The outside lies to the left of the direction of travel (+x = outward)."""
        for i in range(len(prof) - 1):
            (x0, r0), (x1, r1) = prof[i], prof[i + 1]
            key = keys if isinstance(keys, str) else keys[i]
            for j in range(segs):
                a, b = 2 * PI * j / segs, 2 * PI * (j + 1) / segs
                f = (lambda k, jj, r: r - (wobble.get(k, 0.0) if wobble and jj % 2 else 0.0))
                q = [(x, r * math.sin(t), r * math.cos(t)) for x, r, t in (
                    (x0, f(i, j, r0), a), (x0, f(i, j + 1, r0), b), (x1, f(i + 1, j + 1, r1), b), (x1, f(i + 1, j, r1), a))]
                if r0 < 1e-6:
                    q = [q[0], q[2], q[3]]
                elif r1 < 1e-6:
                    q = [q[0], q[1], q[2]]
                m = (a + b) / 2
                face = (-(r1 - r0), (x1 - x0) * math.sin(m), (x1 - x0) * math.cos(m))
                if key == "tread":
                    x, s = TILE["tread"][0] + 4, 248
                    self.face(q, [((x + u * s) / ATLAS, 1 - (1284 + v * s) / ATLAS) for u, v in ((0, 0), (1, 0), (1, 1), (0, 1))], face)
                elif key == "tyre":
                    x = TILE["tyre"][0]
                    self.face(q, [((x + 128 + p[2] * 250) / ATLAS, 1 - (1408 - p[1] * 250) / ATLAS) for p in q], face)
                else:
                    self.sw(q, key, face)

    def plate(self, prof, x0, x1, key, edge=None):
        """Flat plate: a convex or concave (z, y) outline between two x."""
        area = sum(prof[i - 1][0] * prof[i][1] - prof[i][0] * prof[i - 1][1] for i in range(len(prof)))
        s = 1 if area > 0 else -1
        x0, x1 = min(x0, x1), max(x0, x1)
        for i in range(len(prof)):
            a, b = prof[i - 1], prof[i]
            self.sw([(x0, a[1], a[0]), (x0, b[1], b[0]), (x1, b[1], b[0]), (x1, a[1], a[0])], edge or key, (0, -(b[0] - a[0]) * s, (b[1] - a[1]) * s))
        self.sw([(x0, y, z) for z, y in prof], key, (-1, 0, 0))
        self.sw([(x1, y, z) for z, y in prof], key, (1, 0, 0))

    def loft(self, rings, keys, caps=(None, None)):
        """Skins closed rings of equal length. The first band decides which side is out; later bands keep that winding."""
        rings = [np.asarray(r, float) for r in rings]
        n = len(rings[0])
        A, B = rings[0], rings[1]
        vote = sum(newell(np.array((A[j], A[(j + 1) % n], B[(j + 1) % n], B[j]))) @ ((A[j] + A[(j + 1) % n] + B[j] + B[(j + 1) % n]) / 4 - (A.mean(0) + B.mean(0)) / 2) for j in range(n))
        for i in range(len(rings) - 1):
            A, B = rings[i], rings[i + 1]
            key = keys if isinstance(keys, str) else keys[i]
            for j in range(n):
                k = (j + 1) % n
                q = [A[j], A[k], B[k], B[j]]
                if vote < 0:
                    q = q[::-1]
                self.sw(q, key)
        for ring, key, other in ((rings[0], caps[0], rings[1]), (rings[-1], caps[1], rings[-2])):
            if key:
                self.sw(ring, key, ring.mean(0) - other.mean(0))

    def grid(self, P, us, vs, key, facing, inner=None):
        """Panel over a parameter grid. key(i, j) -> material key, "pane" or None for a hole. facing: vector or f(centre)."""
        for i in range(len(us) - 1):
            for j in range(len(vs) - 1):
                k = key(i, j) if callable(key) else key
                if k is None:
                    continue
                q = [np.array(P(u, v), float) for u, v in ((us[i], vs[j]), (us[i + 1], vs[j]), (us[i + 1], vs[j + 1]), (us[i], vs[j + 1]))]
                f = np.asarray(facing(sum(q) / 4) if callable(facing) else facing, float)
                if k == "pane":
                    self.pane(q, f)
                    continue
                self.sw(q, k, f)
                if inner:                                                               # lining, seen through the panes
                    self.sw([p - unit(f) * 0.03 for p in q], inner, -f)

    def frame(self, P, rect, steps, keys, back=None):
        """Nested rectangles for recesses, door leaves and bezels. P(u, v, d); steps: [(inset, depth)]; depth is inwards."""
        u0, u1, v0, v1 = rect
        loops = [[np.array(P(*q, d), float) for q in ((u0 + i, v0 + i), (u1 - i, v0 + i), (u1 - i, v1 - i), (u0 + i, v1 - i))] for i, d in steps]
        out = np.array(P((u0 + u1) / 2, (v0 + v1) / 2, 0), float) - np.array(P((u0 + u1) / 2, (v0 + v1) / 2, 1), float)
        sgn = 1 if newell(np.array(loops[0])) @ out > 0 else -1
        for n, (A, B) in enumerate(zip(loops, loops[1:])):
            for j in range(4):
                k = (j + 1) % 4
                q = [A[j], A[k], B[k], B[j]]
                self.sw(q if sgn > 0 else q[::-1], keys[n])
        if back:
            self.sw(loops[-1], back, out)

    def tris(self):
        return sum(len(f) - 2 for f in self.f)


def ring_round(w, d, r, y, n=4, cz=0.0):
    """Rounded rectangle in the XZ plane."""
    out = []
    for k, (sx, sz) in enumerate(((1, 1), (-1, 1), (-1, -1), (1, -1))):
        for i in range(n):
            a = PI / 2 * (k + i / (n - 1))
            out.append((sx * (w / 2 - r) + r * math.cos(a), y, cz + sz * (d / 2 - r) + r * math.sin(a)))
    return out


def chamfer(z, w, h, q, cy=0.0, cx=0.0):
    """Chamfered rectangle in the XY plane at z: boom cross-section."""
    a, b = w / 2, h / 2
    return [(cx + x, cy + y, z) for x, y in ((a, -b + q), (a, b - q), (a - q, b), (-a + q, b), (-a, b - q), (-a, -b + q), (-a + q, -b), (a - q, -b))]


# =============================================================================
# CAB: hood, fascia, bumper, greenhouse, interior
# =============================================================================

HOOD_U = (1.0, 0.985, 0.94, 0.85, 0.70, 0.55, 0.45, 0.37, 0.0)     # fractions of the half width, outside in
HOOD_W0 = 1.10


def fascia_z(x, y):
    return -3.74 + 0.18 * abs(x / HOOD_W0) ** 2.6 + 0.10 * (y - 0.74)


def hood_top(u, t):
    ys = 1.10 + 0.06 * t
    yc = 1.30 + 0.06 * smooth(0, 0.14, t) + 0.22 * t
    dome = 0.028 * (1 - smooth(0.40, 0.52, abs(u))) * smooth(0.04, 0.25, t)
    return float(ys + (yc - ys) * (1 - min(1.0, abs(u)) ** 2.6) ** (1 / 2.2) + dome)


def hood_point(u, t, y=None):
    """u in -1..1 across the hood, t from the nose to the cab. y: height on the vertical side (|u| = 1 only)."""
    w = HOOD_W0 + 0.055 * math.sin(PI * min(1.0, t * 0.9))
    yy = hood_top(u, t) if y is None else y
    y0 = hood_top(u, 0.0) if y is None else y
    zs = -3.56 + (HOOD_END + 3.56) * t
    return np.array((u * w, yy, zs + (fascia_z(u * HOOD_W0, y0) + 3.56) * (1 - t) ** 3))


def hood_side_bottom(t):
    z = -3.56 + (HOOD_END + 3.56) * t
    d = ARCH_F ** 2 - (z - AXLE_F) ** 2
    return max(0.74, WHEEL_R + math.sqrt(d)) if d > 0 else 0.74


def emit_hood(b):
    a0 = math.asin((0.74 - WHEEL_R) / ARCH_F)
    arch = [AXLE_F - ARCH_F * math.cos(a0 + (PI - 2 * a0) * i / 8) for i in range(9)]
    ts = [0.0, 0.035] + [(z + 3.56) / (HOOD_END + 3.56) for z in arch] + [1.0]
    for s in (-1, 1):
        for t0, t1 in zip(ts, ts[1:]):
            rows = []
            for t in (t0, t1):
                lo, hi = hood_side_bottom(t), hood_top(1.0, t)
                rows.append([hood_point(s, t, lo + (hi - lo) * k) for k in (0, 0.5, 1.0)] + [hood_point(s * u, t) for u in HOOD_U[1:]])
            for A0, A1, B1, B0 in zip(rows[0], rows[0][1:], rows[1][1:], rows[1]):
                c = (A0 + A1 + B0 + B1) / 4
                b.sw([A0, A1, B1, B0], "paint", (c[0], (c[1] - 0.9) * 1.5, 0))
        # Moulded lip and liner of the wheel opening follow the real edge of the skin
        edge = [hood_point(s, t, hood_side_bottom(t)) for t in ts[2:-1]]
        for p, q in zip(edge, edge[1:]):
            cp, cq = (unit(np.array((0, e[1] - WHEEL_R, e[2] - AXLE_F))) for e in (p, q))
            X = np.array((s, 0, 0))
            lip = [[e + X * 0.000 + c * 0.040, e + X * 0.016 + c * 0.032, e + X * 0.018 - c * 0.004, e - X * 0.030 - c * 0.006] for e, c in ((p, cp), (q, cq))]
            for k, f in enumerate((X + cp, X, -cp)):
                b.sw([lip[0][k], lip[1][k], lip[1][k + 1], lip[0][k + 1]], "plastic", f)
            b.sw([p - X * 0.02, q - X * 0.02, (s * 0.64, q[1], q[2]), (s * 0.64, p[1], p[2])], "dark", -cp)
        b.sw([(s * 0.64, e[1], e[2]) for e in edge], "chassis", (s, 0, 0))
        # Fender rear cap beside the cab, hood latch, side vent
        ring = [hood_point(s, 1.0, 0.74)] + [hood_point(s * u, 1.0) for u in HOOD_U]
        b.sw(ring + [(0, 0.74, HOOD_END)], "chassis", (0, 0, 1))
        b.box((s * 1.095, 1.20, -2.335), (s * 1.135, 1.235, -2.235), "rubber")
        b.sign((s * 1.1565, 1.125, -2.44), 0.13, 0.065, "407", (s, 0.03, 0))
        # Hood mirror arms and convex crossover mirror
        b.tube([(s * 0.94, 1.19, -3.24), (s * 1.00, 1.36, -3.30), (s * 1.06, 1.42, -3.32)], 0.009, "chrome", 5, caps=False)
        with b.at(T(s * 1.06, 1.43, -3.32), ALONG_Z):
            b.lathe([(-0.045, 0.0), (-0.030, 0.050), (0.010, 0.070)], 10, "plastic")
            b.lathe([(0.010, 0.070), (0.024, 0.0)], 10, "mirror")
    for x in (-0.10, 0.10):                                                              # hood pull and seam down the middle
        b.box((x - 0.012, 1.335, -3.66), (x + 0.012, 1.372, -3.62), "chrome")
    b.tube([(-0.10, 1.366, -3.655), (0.10, 1.366, -3.655)], 0.010, "chrome", 6)


def emit_fascia(b):
    def P(u, v, d=0.0):
        y = min(v, hood_top(u / HOOD_W0, 0.0))
        return u, y, fascia_z(u, y) + d
    xs = sorted({round(s * u * HOOD_W0, 6) for u in HOOD_U for s in (-1, 1)})
    G, H0, H1 = round(0.45 * HOOD_W0, 6), round(0.55 * HOOD_W0, 6), round(0.94 * HOOD_W0, 6)
    ys = [0.74, 0.80, 0.90, 1.14, 1.22, 1.40]

    def key(i, j):
        m, v = (xs[i] + xs[i + 1]) / 2, (ys[j] + ys[j + 1]) / 2
        if abs(m) < G and 0.80 < v < 1.22 or H0 < abs(m) < H1 and 0.90 < v < 1.14:
            return None
        return "paint"
    b.grid(P, xs, ys, key, (0, 0, -1))
    # Grille: perforated screen, six chrome slats and a tubular surround
    b.frame(P, (-G, G, 0.80, 1.22), [(0, 0), (0.0, 0.085)], ["charcoal"])
    b.tiled((-G, 0.80, -3.632), (2 * G, 0, 0), (0, 0.42, 0.035), "perf", (0, 0, -1))
    sx = np.linspace(-G + 0.008, G - 0.008, 5)
    for k in range(6):
        y = 0.845 + 0.066 * k
        for x0, x1 in zip(sx, sx[1:]):
            A, B = ((x, fascia_z(x, y)) for x in (x0, x1))
            pr = ((y + 0.012, 0.055), (y + 0.022, 0.004), (y - 0.014, -0.010), (y - 0.022, 0.030))
            for (ya, da), (yb, db), f in zip(pr, pr[1:], ((0, 1, -0.3), (0, 0, -1))):
                b.sw([(A[0], ya, A[1] + da), (B[0], ya, B[1] + da), (B[0], yb, B[1] + db), (A[0], yb, A[1] + db)], "chrome", f)
    loop = [(-G, 0.80), (-G * 0.5, 0.80), (0, 0.80), (G * 0.5, 0.80), (G, 0.80), (G, 1.22), (G * 0.5, 1.22), (0, 1.22), (-G * 0.5, 1.22), (-G, 1.22)]
    b.tube([(x, y, fascia_z(x, y) - 0.004) for x, y in loop], 0.021, "chrome", 4, closed=True)
    b.sign((0, 1.262, fascia_z(0, 1.262) - 0.004), 0.12, 0.060, "pge", (0, 0, -1))
    # Recessed quad headlights with a wraparound turn signal
    for s in (-1, 1):
        r = (H0, H1, 0.90, 1.14)

        def Q(u, v, d=0.0):
            return P(s * u, v, d)
        b.frame(Q, r, [(-0.016, -0.001), (-0.010, -0.014), (0.006, -0.014), (0.016, 0.050)], ["chrome", "chrome", "chrome"], "charcoal")
        for x in (0.715, 0.920):
            with b.at(T(s * x, 1.02, fascia_z(x, 1.02) + 0.012), R("y", 90)):
                b.lathe([(-0.040, 0.096), (0.012, 0.094), (-0.012, 0.072)], 10, "chrome")
                with b.lit():
                    b.lathe([(-0.012, 0.074), (0.004, 0.045), (0.009, 0.0)], 10, "lens")
        with b.lit():
            b.box((s * 1.046, 0.905, fascia_z(1.07, 1.0) - 0.024), (s * 1.094, 1.055, fascia_z(1.07, 1.0) + 0.03), "amber", "+z")


def emit_bumper(b):
    def P(u, v, d=0.0):
        return u, v, -3.872 + 0.20 * abs(u / 1.17) ** 2.8 + 0.25 * max(0.0, 0.52 - v) + d
    half = [0.0, 0.20, 0.34, 0.50, 0.64, 0.78, 0.98, 1.10, 1.17]
    us = [-u for u in half[:0:-1]] + half
    vs = [0.43, 0.52, 0.545, 0.645, 0.725]
    b.grid(P, us, vs, lambda i, j: None if j == 2 and 0.50 < abs(us[i] + us[i + 1]) / 2 < 0.78 else "galv", (0, 0, -1))
    for u0, u1 in zip(us, us[1:]):
        for v, d, f in ((0.725, 0.0, (0, 1, 0)), (0.43, 0.0, (0, -1, 0))):
            b.sw([P(u0, v), P(u1, v), P(u1, v, 0.13), P(u0, v, 0.13)], "galv", f)
    for s in (-1, 1):
        b.sw([P(s * 1.17, v) for v in (0.43, 0.52, 0.725)] + [P(s * 1.17, 0.725, 0.15), P(s * 1.17, 0.43, 0.15)], "galv", (s, 0, 0))
        b.frame(lambda u, v, d=0.0: P(s * u, v, d), (0.50, 0.78, 0.545, 0.645), [(0, 0), (0.0, 0.09)], ["steel"], "dark")
        b.sw([P(s * 0.50, 0.546, 0.002), P(s * 0.78, 0.546, 0.002), P(s * 0.78, 0.546, 0.09), P(s * 0.50, 0.546, 0.09)], "perf", (0, 1, 0))
        # Tow hook
        x = s * 0.27
        b.box((x - 0.035, 0.56, -3.882), (x + 0.035, 0.66, -3.865), "steel", "+z")
        b.tube([(x, 0.650, -3.865), (x, 0.640, -3.886), (x, 0.550, -3.886), (x, 0.530, -3.860)], 0.0135, "knobred", 6, caps=False)
    b.sign((0, 0.615, P(0, 0.6)[2] - 0.004), 0.30, 0.15, "plate", (0, 0, -1))


def cab_x(y):
    """Half width of the cab at height y: gentle barrel below the belt, tumblehome above."""
    return 1.065 - 0.012 * ((y - 1.2) / 0.3) ** 2 if y < BELT else 1.053 - 0.083 * (y - BELT) / (HEADER - BELT) * (0.7 + 0.3 * (y - BELT) / (HEADER - BELT))


def cab_zf(y):
    """Front edge of the cab sides: upright cowl, then the raked A-pillar."""
    return -2.26 + max(0.0, y - BELT) * 0.42 / (HEADER - BELT)


def screen_z(u, y):
    return cab_zf(y) - 0.10 * (1 - u * u)


def cab_side(s):
    def P(u, y, d=0.0):
        zf = cab_zf(y)
        return s * (cab_x(y) - d), y, zf + u * (CAB_BACK - zf)
    return P


def roof_point(u, t):
    e = float(np.interp(t, (0, 0.06, 0.16, 0.36, 0.85, 0.96, 1.0), (0, 0.42, 0.76, 1.0, 1.0, 0.86, 0.60)))
    zf = screen_z(u, HEADER)
    return np.array((u * cab_x(HEADER), HEADER + 0.12 * e * (1 - abs(u) ** 4), zf + t * (CAB_BACK - zf)))


def emit_cab(b):
    for s in (-1, 1):
        P = cab_side(s)
        us, vs = [0.0, 0.075, 0.43, 0.79, 1.0], [0.90, 1.02, 1.28, 1.475, 1.525, 2.095, HEADER]
        b.grid(P, us, vs, lambda i, j: None if i in (1, 2) and j == 4 else "paint", (s, 0.05, 0), inner="trim")
        rect = (us[1], us[3], vs[4], vs[5])
        b.frame(P, rect, [(-0.008, -0.002), (0.0, -0.006), (0.010, -0.004), (0.014, 0.018)], ["rubber"] * 3)
        q = [P(u, v, 0.014) for u, v in ((us[1], vs[4]), (us[3], vs[4]), (us[3], vs[5]), (us[1], vs[5]))]
        b.pane(q, (s, 0, 0))
        b.beam(P(0.215, vs[4], 0.010), P(0.215, vs[5], 0.010), 0.020, 0.022, "rubber", up=(s, 0, 0))    # vent post
        b.sw([(s * cab_x(0.90), 0.90, cab_zf(0.9)), (s * cab_x(0.90), 0.90, CAB_BACK), (0, 0.90, CAB_BACK), (0, 0.90, cab_zf(0.9))], "chassis", (0, -1, 0))
        # Paddle door handle with a recessed cup, keylock and hinges
        b.frame(lambda z, y, d: (s * (cab_x(y) - d), y, z), (-1.41, -1.28, 1.375, 1.445), [(0, -0.008), (0.012, -0.008), (0.016, 0.010)], ["chrome", "plastic"], "dark")
        b.box((s * (cab_x(1.41) + 0.004), 1.398, -1.398), (s * (cab_x(1.41) + 0.022), 1.424, -1.292), "chrome")
        for y in (1.02, 1.38):
            b.tube([(s * (cab_x(y) + 0.008), y - 0.04, -2.196), (s * (cab_x(y) + 0.008), y + 0.04, -2.196)], 0.012, "white", 5)
        # Drip rail
        b.tube([P(0.03, 2.085, -0.008), P(0.06, 2.150, -0.008), P(0.55, 2.152, -0.008), P(0.97, 2.145, -0.006)], 0.010, "plastic", 4, caps=False)
        # West Coast mirror: twin arms, tall flat glass, convex spot, turn repeater
        for y, zz in ((1.56, -2.14), (2.04, -1.90)):
            b.tube([(s * (cab_x(y) - 0.01), y, zz), (s * 1.20, y + 0.01, -2.13), (s * 1.285, y + 0.01, -2.14)], 0.012, "chrome", 5, caps=False)
        b.tube([(s * 1.285, 1.50, -2.14), (s * 1.285, 2.09, -2.14)], 0.013, "chrome", 5)
        with b.at(T(s * 1.285, 0, -2.10), R("y", -s * 7)):
            b.box((-0.088, 1.71, -0.035), (0.088, 2.07, 0.018), "chrome", bevel=0.018)
            b.sw([(-0.074, 1.725, 0.0195), (0.074, 1.725, 0.0195), (0.074, 2.055, 0.0195), (-0.074, 2.055, 0.0195)], "mirror", (0, 0, 1))
            with b.at(T(0, 1.605, -0.012), ALONG_Z):
                b.lathe([(-0.035, 0.0), (-0.018, 0.064), (0.022, 0.084)], 10, "chrome")
                b.lathe([(0.022, 0.084), (0.040, 0.0)], 10, "mirror")
        # Entry steps and the polished tank behind them
        b.tube([(s * 0.80, 0.625, -2.17), (s * 0.80, 0.625, -1.10)], 0.245, "alu", 14)
        for z in (-1.92, -1.38):
            ring = [(s * 0.80 + 0.250 * math.cos(a), 0.625 + 0.250 * math.sin(a), z) for a in (2 * PI * k / 16 for k in range(16))]
            for p, q in zip(ring, ring[1:] + ring[:1]):
                c = (np.array(p) + q) / 2 - (s * 0.80, 0.625, z)
                if c[0] * s < -0.06:
                    continue
                b.sw([np.array(p) - (0, 0, 0.022), np.array(q) - (0, 0, 0.022), np.array(q) + (0, 0, 0.022), np.array(p) + (0, 0, 0.022)], "steel", c)
        b.tube([(s * 0.94, 0.835, -1.165), (s * 0.97, 0.880, -1.165)], 0.045, "chrome", 10, caps="end")
        for y, x0 in ((0.44, 1.00), (0.70, 1.035)):
            b.box((s * x0, y - 0.018, -2.10), (s * 1.165, y + 0.018, -1.26), "alu", skip="+y")
            b.tiled((s * x0, y + 0.018, -2.10), (s * (1.165 - x0), 0, 0), (0, 0, 0.84), "perf", (0, 1, 0))
        for z in (-2.085, -1.275):
            b.box((s * 1.06, 0.42, z - 0.012), (s * 1.10, 0.90, z + 0.012), "steel")
        # Outside grab handle behind the door
        b.tube([(s * cab_x(1.55), 1.56, -1.155), (s * 1.095, 1.59, -1.155), (s * 1.060, 2.00, -1.155), (s * 0.99, 2.03, -1.155)], 0.012, "chrome", 5, caps=False)
    # Windshield in its black surround, lower cowl, wipers
    us = [-1.0, -0.93, -0.62, -0.31, 0.0, 0.31, 0.62, 0.93, 1.0]
    vs = [0.90, 1.565, 1.60, 2.105, HEADER]
    b.grid(lambda u, y: (u * cab_x(y), y, screen_z(u, y)), us, vs,
           lambda i, j: "white" if j == 0 else "pane" if j == 2 and 0 < i < 7 else "plastic" if j in (1, 3) else "white", (0, 0.4, -1))
    for s in (-1, 1):
        b.sw([(s * cab_x(y) * 0.93, y, screen_z(0.93, y) + 0.05) for y in (1.60, 2.105)] + [(s * cab_x(y) * 1.0 - s * 0.02, y, cab_zf(y) + 0.02) for y in (2.105, 1.60)], "trim", (0, 0, 1))
        x = s * 0.10 - 0.16
        p = [(xx, y, screen_z(xx / cab_x(y), y) - 0.014) for xx, y in ((x + 0.02, 1.585), (x + 0.30, 1.72), (x + 0.12, 1.66), (x + 0.44, 1.80))]
        b.tube(p[:2], 0.007, "plastic", 4)
        b.tube(p[2:], 0.008, "rubber", 4)
    # Roof and back wall
    ru = [-1, -0.97, -0.88, -0.66, -0.34, 0, 0.34, 0.66, 0.88, 0.97, 1]
    rt = [0, 0.06, 0.16, 0.36, 0.85, 0.96, 1.0]
    for u0, u1 in zip(ru, ru[1:]):
        for t0, t1 in zip(rt, rt[1:]):
            b.sw([roof_point(u0, t0), roof_point(u1, t0), roof_point(u1, t1), roof_point(u0, t1)], "white", (0, 1, 0))
    b.sw([roof_point(u, 1.0) for u in ru], "white", (0, 0, 1))
    xs, ys = [-1, -0.55, 0.55, 1], [0.90, 1.58, 2.02, HEADER]
    b.grid(lambda u, y: (u * cab_x(y), y, CAB_BACK), xs, ys, lambda i, j: "pane" if i == j == 1 else "white", (0, 0, 1), inner="trim")
    b.frame(lambda u, v, d: (u, v, CAB_BACK - d), (-0.58, 0.58, 1.58, 2.02), [(-0.012, 0), (-0.010, -0.010), (0.012, -0.010), (0.014, 0.01)], ["rubber"] * 3)
    b.sw([(-0.95, 2.145, -1.80), (0.95, 2.145, -1.80), (0.95, 2.145, -1.08), (-0.95, 2.145, -1.08)], "headliner", (0, -1, 0))
    # Cab clearance lights and beacon / strobe housings
    for x in (-0.80, -0.20, 0.0, 0.20, 0.80):
        p = roof_point(x / cab_x(HEADER), 0.10)
        with b.lit():
            b.box((x - 0.036, p[1] - 0.012, p[2] - 0.020), (x + 0.036, p[1] + 0.030, p[2] + 0.030), "amber", "-y")
    for s in (-1, 1):
        with b.at(T(s * 0.70, 2.238, -1.38), UPRIGHT):
            b.lathe([(-0.01, 0.098), (0.020, 0.096), (0.034, 0.080)], 12, "plastic")
    b.tube([(-0.86, 2.24, -1.52), (-0.88, 2.70, -1.47)], 0.0035, "plastic", 4)                    # radio whip


def emit_interior(b):
    b.box((-1.00, 0.95, -2.24), (1.00, 0.985, -1.08), "floor", "-y-x+x-z+z")
    b.sw([(-1.0, 0.96, -2.20), (1.0, 0.96, -2.20), (1.0, 1.52, -2.20), (-1.0, 1.52, -2.20)], "trimdark", (0, 0, 1))
    # Dash: one moulding with a hooded binnacle
    prof = [(-2.27, 1.555), (-2.06, 1.580), (-1.97, 1.555), (-1.95, 1.50), (-2.03, 1.36), (-2.08, 1.24), (-2.20, 1.22)]
    b.plate(prof, -0.99, 0.99, "trimdark")
    with b.at(T(-0.48, 1.575, -2.02), R("x", -18)):
        b.box((-0.20, -0.02, -0.08), (0.20, 0.10, 0.02), "plastic", bevel=0.018)
        with b.lit():
            b.sign((0, 0.040, 0.0215), 0.35, 0.10, "cluster", (0, 0, 1))
    with b.at(T(0.06, 1.47, -1.965), R("x", -12), R("y", -14)):
        b.box((-0.11, -0.075, -0.03), (0.11, 0.075, 0.012), "plastic")
        with b.lit():
            b.sign((0, 0.010, 0.0135), 0.17, 0.105, "screen", (0, 0, 1))
    for x in (-0.88, -0.14, 0.30, 0.88):
        b.sw([(x - 0.06, 1.515, -1.950), (x + 0.06, 1.515, -1.950), (x + 0.06, 1.548, -1.964), (x - 0.06, 1.548, -1.964)], "dark", (0, 0.2, 1))
    # Steering wheel, column, stalk, pedals
    with b.at(T(-0.48, 1.545, -1.84), R("x", -38)):
        b.tube([(0.205 * math.cos(a), 0.205 * math.sin(a), 0) for a in (2 * PI * k / 14 for k in range(14))], 0.015, "plastic", 5, closed=True)
        with b.at(ALONG_Z):
            b.lathe([(-0.05, 0.055), (0.008, 0.058), (0.018, 0.0)], 10, "trimdark")
        for a in (PI / 2, PI * 7 / 6, PI * 11 / 6):
            b.beam((0.045 * math.cos(a), 0.045 * math.sin(a), -0.006), (0.198 * math.cos(a), 0.198 * math.sin(a), -0.002), 0.016, 0.030, "plastic", up=(0, 0, 1))
        b.tube([(0, 0, -0.05), (0, -0.02, -0.26)], 0.035, "trimdark", 8, caps=False)
    for x in (-0.58, -0.38):
        b.beam((x, 1.16, -2.13), (x, 1.04, -2.07), 0.07, 0.014, "rubber", up=(0, 0.4, 1))
    b.box((-0.16, 0.985, -1.95), (0.16, 1.24, -1.35), "trim", "-y", 0.0)                       # engine tunnel / console
    b.tube([(0.0, 1.24, -1.78), (0.01, 1.46, -1.72)], 0.010, "chrome", 5)
    with b.at(T(0.01, 1.47, -1.72), UPRIGHT):
        b.lathe([(-0.02, 0.014), (0.004, 0.028), (0.032, 0.0)], 8, "plastic")
    for s in (-1, 1):
        x = s * 0.50
        # Air-ride seat: bellows, cushion, back, headrest, armrest, belt
        b.box((x - 0.20, 0.985, -1.66), (x + 0.20, 1.02, -1.24), "chassis", "-y")
        for k in range(2):
            b.box((x - 0.15 + 0.012 * (k % 2), 1.02 + 0.0675 * k, -1.60 + 0.012 * (k % 2)), (x + 0.15 - 0.012 * (k % 2), 1.0875 + 0.0675 * k, -1.30 - 0.012 * (k % 2)), "rubber", "-y+y")
        b.box((x - 0.245, 1.155, -1.70), (x + 0.245, 1.285, -1.19), "fabric", bevel=0.035)
        with b.at(T(x, 1.26, -1.235), R("x", 10)):
            b.box((-0.235, 0.0, -0.055), (0.235, 0.62, 0.065), "fabric", bevel=0.035)
            b.box((-0.14, 0.635, -0.045), (0.14, 0.80, 0.045), "fabric")
            b.beam((s * 0.20, 0.60, -0.062), (-s * 0.19, 0.04, -0.062), 0.045, 0.004, "orange", up=(0, 0, 1))
        b.box((x - s * 0.245, 1.42, -1.56), (x - s * 0.295, 1.455, -1.24), "trimdark")
        # A-pillar grab handle, door armrest and pull
        b.tube([(s * 0.965, 1.62, -2.10), (s * 0.915, 1.66, -2.06), (s * 0.885, 1.94, -1.91), (s * 0.925, 1.98, -1.90)], 0.013, "yellow", 5, caps=False)
        b.box((s * 1.03, 1.30, -1.90), (s * 0.965, 1.345, -1.42), "trimdark", "+x" if s > 0 else "-x")
        b.box((s * 0.52 - 0.18, 2.06, -1.795), (s * 0.52 + 0.18, 2.135, -1.775), "headliner")
    with b.at(T(0.62, 1.30, -1.45), UPRIGHT):                                            # white hard hat on the crew seat
        b.lathe([(-0.005, 0.145), (0.010, 0.115), (0.070, 0.098), (0.108, 0.055), (0.118, 0.0)], 10, "fiber")


# =============================================================================
# CHASSIS, SERVICE BODY, EQUIPMENT
# =============================================================================

def emit_chassis(b):
    for s in (-1, 1):
        x = s * 0.43
        for y0, y1, x0, x1 in ((0.62, 0.88, 0.0, 0.02), (0.62, 0.64, 0.0, -0.07), (0.86, 0.88, 0.0, -0.07)):    # C-section rails
            b.box((x + s * x0, y0, -3.62), (x + s * x1, y1, 3.60), "chassis")
        # Front: parabolic spring; rear: multi-leaf pack with helper, both on hangers
        for zc, ln, n, y in ((AXLE_F, 0.62, 1, 0.57), (AXLE_R, 0.66, 3, 0.66)):
            for k in range(n):
                h = ln * (1 - 0.17 * k)
                yy = y - 0.022 * k
                pts = [(zc - h, yy + 0.10 * (1 - 0.17 * k) ** 2), (zc, yy), (zc + h, yy + 0.10 * (1 - 0.17 * k) ** 2)]
                for (z0, a), (z1, c) in zip(pts, pts[1:]):
                    b.beam((s * 0.52, a, z0), (s * 0.52, c, z1), 0.075, 0.020, "steel" if k == 0 else "chassis", skip="-z+z")
            for z in (zc - ln, zc + ln):
                b.box((s * 0.48, y + 0.07, z - 0.03), (s * 0.56, 0.86, z + 0.03), "chassis", "+y")
        b.tube([(s * 0.60, 0.50, AXLE_F - 0.10), (s * 0.50, 0.90, AXLE_F - 0.14)], 0.032, "blue", 8, caps=False)        # shock absorber
        # Mud flaps
        b.box((s * 0.66, 0.16, AXLE_R + 0.615), (s * 1.17, 0.62, AXLE_R + 0.627), "rubber")
        b.sign((s * 0.915, 0.33, AXLE_R + 0.6285), 0.30, 0.15, "pge", (0, 0, 1))
        b.tube([(s * 0.44, 0.60, AXLE_R + 0.621), (s * 1.17, 0.60, AXLE_R + 0.621)], 0.014, "steel", 5)
    b.tube([(-0.86, 0.45, AXLE_F), (-0.60, 0.45, AXLE_F), (-0.50, 0.40, AXLE_F), (0.50, 0.40, AXLE_F), (0.60, 0.45, AXLE_F), (0.86, 0.45, AXLE_F)], 0.050, "chassis", 6)
    with b.at(T(0, WHEEL_R, AXLE_R)):
        b.lathe([(-0.64, 0.085), (-0.24, 0.085), (-0.14, 0.17), (0.14, 0.17), (0.24, 0.085), (0.64, 0.085)], 10, "chassis")
        with b.at(R("y", 180), ALONG_Z):
            b.lathe([(0.05, 0.17), (0.20, 0.12), (0.30, 0.0)], 10, "chassis")
    b.tube([(0, 0.56, -1.60), (0, 0.50, AXLE_R - 0.28)], 0.050, "steel", 8)
    b.box((-0.36, 0.50, -3.50), (0.36, 1.08, -2.34), "chassis")                # engine and gearbox
    b.box((-0.24, 0.46, -2.34), (0.24, 0.88, -1.50), "chassis")
    b.tube([(0.36, 0.50, -2.00), (0.36, 0.48, -0.10), (0.30, 0.46, 0.20)], 0.055, "steel", 8)
    b.tube([(0.30, 0.47, 0.10), (0.30, 0.47, 0.95)], 0.11, "alu", 10)                      # muffler
    for x in (-0.14,):                                                                     # air tank
        b.tube([(x, 0.56, 2.45), (x, 0.56, 3.15)], 0.10, "chassis", 10)


PACK_DOORS = ((-0.66, 0.16, 0.69, 1.68, "f"), (0.22, 1.02, 0.69, 1.68, "r"), (1.14, 2.26, 1.17, 1.68, "t"), (2.38, 2.92, 0.69, 1.68, "f"), (2.98, 3.50, 0.69, 1.68, "r"))


def body_door(b, s, z0, z1, y0, y1, hinge):
    """Recessed cabinet door: jamb, gasket, raised leaf with rolled edges and a stamped centre, hinges, T-handle in a chrome dish."""
    def P(z, y, d):
        return s * (XB - d), y, z
    b.frame(P, (z0, z1, y0, y1), [(0, 0), (0.0, 0.022), (0.011, 0.022), (0.016, -0.004), (0.050, -0.004), (0.060, 0.004)],
            ["paint", "rubber", "paint", "paint", "paint"], "paint")
    if hinge == "t":
        zs, c = [(z0 + (z1 - z0) * k, y1 - 0.004) for k in (0.18, 0.82)], ((z0 + z1) / 2, y0 + 0.095)
        for z, y in zs:
            b.tube([(s * (XB + 0.006), y, z - 0.05), (s * (XB + 0.006), y, z + 0.05)], 0.011, "chrome", 4)
    else:
        zh, zl = (z0 + 0.004, z1 - 0.115) if hinge == "f" else (z1 - 0.004, z0 + 0.115)
        c = (zl, (y0 + y1) / 2 + 0.06)
        for k in (0.14, 0.86):
            y = y0 + (y1 - y0) * k
            b.tube([(s * (XB + 0.006), y - 0.05, zh), (s * (XB + 0.006), y + 0.05, zh)], 0.011, "chrome", 4)
    b.frame(P, (c[0] - 0.062, c[0] + 0.062, c[1] - 0.046, c[1] + 0.046), [(0, 0.000), (0.008, -0.009), (0.022, 0.010)], ["chrome"] * 2, "steel")
    b.box((s * (XB + 0.008), c[1] - 0.012, c[0] - 0.040), (s * (XB + 0.024), c[1] + 0.012, c[0] + 0.040), "chrome")


def emit_service_body(b):
    a0 = math.asin((SILL - WHEEL_R) / ARCH_R)
    arc = [(AXLE_R - ARCH_R * math.cos(a), WHEEL_R + ARCH_R * math.sin(a)) for a in (a0 + (PI - 2 * a0) * i / 12 for i in range(13))]
    za, zb = arc[0][0], arc[-1][0]
    for s in (-1, 1):
        X = (s, 0, 0)

        def q(z0, z1, y0, y1, key="paint"):
            b.sw([(s * XB, y0, z0), (s * XB, y0, z1), (s * XB, y1, z1), (s * XB, y1, z0)], key, X)
        cuts = [BED_F, -0.66, 0.16, 0.22, 1.02, za, zb, 2.38, 2.92, 2.98, 3.50, BED_R]
        for z0, z1 in zip(cuts, cuts[1:]):
            if z0 == za:
                continue
            if any(abs(d[0] - z0) < 1e-6 for d in PACK_DOORS):
                q(z0, z1, SILL, 0.69)
                q(z0, z1, 1.68, PACK_TOP)
            else:
                q(z0, z1, SILL, PACK_TOP)
        for (z0, ya), (z1, yb) in zip(arc, arc[1:]):
            b.sw([(s * XB, ya, z0), (s * XB, yb, z1), (s * XB, 1.17, z1), (s * XB, 1.17, z0)], "paint", X)
        q(za, 1.14, 1.17, PACK_TOP)
        q(2.26, zb, 1.17, PACK_TOP)
        q(1.14, 2.26, 1.68, PACK_TOP)
        for d in PACK_DOORS:
            body_door(b, s, *d)
        # Aluminium arch flare (the widest point of the truck) and the wheel box
        sect = [(1.172, 0.060), (1.205, 0.048), (HW, -0.010), (1.150, -0.014)]
        for i in range(12):
            t0, t1 = (a0 + (PI - 2 * a0) * k / 12 for k in (i, i + 1))
            ring = [[(s * x, WHEEL_R + (ARCH_R + dr) * math.sin(t), AXLE_R - (ARCH_R + dr) * math.cos(t)) for x, dr in sect] for t in (t0, t1)]
            m = (t0 + t1) / 2
            rad = np.array((0, math.sin(m), -math.cos(m)))
            for k, f in enumerate((rad + np.array(X) * 0.4, np.array(X), -rad)):
                b.sw([ring[0][k], ring[1][k], ring[1][k + 1], ring[0][k + 1]], "diamond" if k == 0 else "alu", f)
            (z0, ya), (z1, yb) = arc[i], arc[i + 1]
            b.sw([(s * 1.17, ya, z0), (s * 1.17, yb, z1), (s * 0.60, yb, z1), (s * 0.60, ya, z0)], "dark", -rad)
        b.sw([(s * 0.60, y, z) for z, y in arc], "chassis", X)
        # Tread plate top with a rolled edge, inner wall, ends, underside
        L = BED_R - BED_F
        b.tiled((s * PACK_IN, PACK_TOP + 0.014, BED_F), (s * (XB - 0.012 - PACK_IN), 0, 0), (0, 0, L), "diamond", (0, 1, 0))
        b.sw([(s * (XB - 0.012), PACK_TOP + 0.014, BED_F), (s * (XB - 0.012), PACK_TOP + 0.014, BED_R), (s * (XB + 0.006), PACK_TOP, BED_R), (s * (XB + 0.006), PACK_TOP, BED_F)], "alu", (s, 1, 0))
        b.sw([(s * (XB + 0.006), PACK_TOP, BED_F), (s * (XB + 0.006), PACK_TOP, BED_R), (s * (XB + 0.004), PACK_TOP - 0.022, BED_R), (s * (XB + 0.004), PACK_TOP - 0.022, BED_F)], "alu", X)
        b.sw([(s * PACK_IN, BED, BED_F), (s * PACK_IN, BED, BED_R), (s * PACK_IN, PACK_TOP + 0.014, BED_R), (s * PACK_IN, PACK_TOP + 0.014, BED_F)], "white", (-s, 0, 0))
        b.sw([(s * PACK_IN, SILL, BED_F), (s * XB, SILL, BED_F), (s * XB, PACK_TOP + 0.01, BED_F), (s * PACK_IN, PACK_TOP + 0.01, BED_F)], "white", (0, 0, -1))
        for z0, z1 in ((BED_F, za), (zb, BED_R)):
            b.sw([(s * 0.50, SILL, z0), (s * XB, SILL, z0), (s * XB, SILL, z1), (s * 0.50, SILL, z1)], "chassis", (0, -1, 0))
            b.sw([(s * 0.50, SILL, z0), (s * 0.50, SILL, z1), (s * 0.50, BED, z1), (s * 0.50, BED, z0)], "chassis", (-s, 0, 0))
        # Rear face: orange / white chevrons, lamp cluster, grab handle
        x0, x1 = (s * PACK_IN, s * XB) if s > 0 else (s * XB, s * PACK_IN)
        b.decal([(x0, SILL, BED_R), (x1, SILL, BED_R), (x1, PACK_TOP + 0.01, BED_R), (x0, PACK_TOP + 0.01, BED_R)], "chev_r" if s > 0 else "chev_l", (0, 0, 1))
        b.box((s * 0.985, 1.31, BED_R), (s * 1.135, 1.685, BED_R + 0.028), "plastic", "-z")
        for y, key in ((1.625, "red"), (1.500, "amber"), (1.375, "lens")):
            with b.at(T(s * 1.06, y, BED_R + 0.024), ALONG_Z):
                b.lathe([(0.0, 0.058), (0.012, 0.050)], 10, "chrome")
                with b.lit():
                    b.lathe([(0.010, 0.050), (0.018, 0.030), (0.021, 0.0)], 10, key)
        b.tube([(s * 0.79, 1.22, BED_R), (s * 0.79, 1.24, BED_R + 0.05), (s * 0.79, 1.62, BED_R + 0.05), (s * 0.79, 1.64, BED_R)], 0.013, "yellow", 5, caps=False)
        with b.lit():                                                                      # side markers
            b.box((s * (XB + 0.001), 0.675, 1.055), (s * (XB + 0.012), 0.70, 1.095), "amber")
            b.box((s * (XB + 0.001), 1.705, 3.505), (s * (XB + 0.012), 1.73, 3.545), "red")
    # Load bed, front bulkhead, tailgate
    b.tiled((-PACK_IN, BED, BED_F), (2 * PACK_IN, 0, 0), (0, 0, BED_R - BED_F), "diamond", (0, 1, 0))
    b.sw([(-PACK_IN, BED - 0.10, BED_R), (PACK_IN, BED - 0.10, BED_R), (PACK_IN, BED, BED_R), (-PACK_IN, BED, BED_R)], "steel", (0, 0, 1))
    b.box((-PACK_IN, 0.88, BED_F), (PACK_IN, PACK_TOP, BED_F + 0.03), "white")
    b.box((-PACK_IN, BED - 0.02, BED_R - 0.035), (PACK_IN, 1.50, BED_R), "white", "-x+x")
    b.decal([(-PACK_IN, BED - 0.01, BED_R + 0.002), (PACK_IN, BED - 0.01, BED_R + 0.002), (PACK_IN, 1.49, BED_R + 0.002), (-PACK_IN, 1.49, BED_R + 0.002)], "chev_c", (0, 0, 1))
    b.sign((0, 1.265, BED_R + 0.005), 0.62, 0.31, "pge", (0, 0, 1))
    b.sign((-0.50, 1.18, BED_R + 0.005), 0.24, 0.16, "caution", (0, 0, 1))


def emit_tail(b):
    """Work platform, underride bar, pintle hitch, D-rings, plate."""
    z0, z1 = BED_R + 0.005, 3.835
    b.tiled((-0.80, 0.68, z0), (1.60, 0, 0), (0, 0, z1 - z0), "diamond", (0, 1, 0))
    b.box((-0.80, 0.56, z0), (0.80, 0.68, z1), "galv", "+y")
    b.decal([(-0.79, 0.625, z1 + 0.002), (0.79, 0.625, z1 + 0.002), (0.79, 0.674, z1 + 0.002), (-0.79, 0.674, z1 + 0.002)], "dot", (0, 0, 1))
    b.box((-0.62, 0.36, 3.70), (0.62, 0.45, 3.78), "galv")
    b.decal([(-0.60, 0.368, 3.782), (0.60, 0.368, 3.782), (0.60, 0.442, 3.782), (-0.60, 0.442, 3.782)], "stripes", (0, 0, 1))
    for s in (-1, 1):
        b.box((s * 0.40, 0.44, 3.705), (s * 0.48, 0.57, 3.775), "galv")
        x = s * 0.30                                                                       # D-ring
        b.box((x - 0.035, 0.575, z1), (x + 0.035, 0.612, z1 + 0.014), "steel")
        b.tube([(x + 0.032 * math.cos(a), 0.592 + 0.036 * math.sin(a), z1 + 0.018) for a in (PI + PI * k / 6 for k in range(7))], 0.008, "chrome", 4, caps=False)
    b.box((-0.085, 0.50, z1 - 0.01), (0.085, 0.622, z1 + 0.012), "chassis")
    b.tube([(0, 0.53, z1 + 0.01), (0, 0.525, 3.868), (0, 0.545, 3.886), (0, 0.575, 3.886)], 0.014, "steel", 6)
    b.tube([(0, 0.605, z1 + 0.01), (0, 0.607, 3.868), (0, 0.590, 3.886)], 0.014, "steel", 6)
    b.sign((-0.58, 0.50, 3.7945), 0.26, 0.13, "plate", (0, 0, 1))
    b.box((-0.71, 0.43, 3.780), (-0.45, 0.57, 3.793), "plastic")


def emit_outriggers(b):
    # Front A-frame, folded into the gap between cab and body
    z = -0.885
    b.box((-0.60, 1.30, z - 0.07), (0.60, 1.44, z + 0.07), "blue", bevel=0.014)
    for s in (-1, 1):
        b.box((s * 0.43 - 0.05, 0.88, z - 0.06), (s * 0.43 + 0.05, 1.31, z + 0.06), "blue")
        b.beam((s * 0.54, 1.38, z), (s * 1.01, 0.72, z), 0.12, 0.115, "blue", 0.012, up=(0, 0, 1))
        b.beam((s * 0.98, 0.76, z), (s * 1.085, 0.44, z), 0.085, 0.085, "alu", 0.0, up=(0, 0, 1))
        b.tube([(s * 0.43, 0.97, z), (s * 0.70, 0.87, z)], 0.038, "charcoal", 8, caps="end")
        b.tube([(s * 0.70, 0.87, z), (s * 0.97, 0.77, z)], 0.021, "chrome", 6, caps=False)
        b.tube([(s * 1.085, 0.43, z - 0.07), (s * 1.085, 0.43, z + 0.07)], 0.020, "chrome", 6)
        b.box((s * 1.085 - 0.03, 0.385, z - 0.05), (s * 1.085 + 0.03, 0.455, z + 0.05), "steel")
        b.box((s * 0.965, 0.345, z - 0.135), (s * 1.200, 0.385, z + 0.135), "yellow")
        b.tube([(s * 0.50, 1.02, z + 0.07), (s * 0.60, 1.18, z + 0.09), (s * 0.75, 1.10, z + 0.075), (s * 0.80, 0.90, z + 0.06)], 0.010, "hose", 4, caps=False)
    # Rear stabilisers: vertical jacks at the corners behind the rear axle
    z = 3.665
    for s in (-1, 1):
        x = s * 0.985
        b.box((x - 0.065, 0.66, z - 0.065), (x + 0.065, 1.26, z + 0.065), "blue", bevel=0.012)
        b.box((x - 0.047, 0.40, z - 0.047), (x + 0.047, 0.67, z + 0.047), "alu", "-y+y")
        b.box((x - 0.10, 0.94, BED_R), (x + 0.10, 1.10, z - 0.06), "steel")
        b.tube([(x, 1.255, z), (x, 1.30, z)], 0.030, "chrome", 8, caps="end")
        b.box((x - 0.15, 0.335, z - 0.13), (x + 0.15, 0.378, z + 0.13), "yellow")
        b.sign((x, 1.02, z + 0.067), 0.115, 0.041, "outrigger", (0, 0, 1))
        b.sign((x, 0.80, z + 0.067), 0.100, 0.070, "danger", (0, 0, 1))
        b.tube([(x - s * 0.03, 1.27, z), (x - s * 0.10, 1.32, z), (x - s * 0.19, 1.22, z - 0.05), (x - s * 0.19, 1.06, BED_R)], 0.010, "hose", 4, caps=False)


def emit_equipment(b):
    # Curb side: fibreglass extension ladder standing on edge in aluminium racks
    for x in (0.985, 1.060):
        z0, z1 = (-0.52, 3.22) if x > 1.0 else (-0.40, 3.34)
        for y in (1.90, 2.26):
            b.box((x - 0.016, y - 0.038, z0), (x + 0.016, y + 0.038, z1), "fiberyellow")
        n = 11
        for k in range(n):
            z = z0 + 0.16 + (z1 - z0 - 0.32) * k / (n - 1)
            b.tube([(x, 1.925, z), (x, 2.235, z)], 0.0150, "alu", 4, caps=False)
    for z in (-0.20, 1.40, 3.00):
        b.box((0.935, PACK_TOP, z - 0.022), (0.960, 2.36, z + 0.022), "alu")
        for y in (1.845, 2.305):
            b.box((0.955, y - 0.012, z - 0.022), (1.10, y + 0.010, z + 0.022), "alu")
        b.box((0.90, PACK_TOP + 0.012, z - 0.05), (1.12, PACK_TOP + 0.026, z + 0.05), "alu")
        b.box((1.078, 1.85, z - 0.012), (1.088, 2.30, z + 0.012), "rubber", "-x-y+y")
    # Street side: hot-stick tube and a toolbox on the deck
    for z in (-0.35, 1.30, 2.95):
        b.box((-1.03, PACK_TOP + 0.012, z - 0.03), (-0.83, 1.80, z + 0.03), "alu")
    b.tube([(-0.93, 1.875, -0.60), (-0.93, 1.875, 3.20)], 0.078, "fiber", 10, caps=False)
    for z in (-0.60, 3.20):
        b.tube([(-0.93, 1.875, z - 0.022), (-0.93, 1.875, z + 0.022)], 0.087, "orange", 10)
    # Forward cradle: galvanised goal post with a padded fibreglass saddle under the insulated boom
    zc = -0.60
    for s in (-1, 1):
        b.box((s * 0.30 - 0.04, BED, zc - 0.04), (s * 0.30 + 0.04, 2.44, zc + 0.04), "galv", "-y")
        b.beam((s * 0.30, 1.50, zc + 0.03), (s * 0.30, BED, zc + 0.50), 0.05, 0.05, "galv")
        b.beam((s * 0.06, 2.555, zc), (s * 0.24, 2.620, zc), 0.16, 0.05, "fiber")
        b.beam((s * 0.06, 2.588, zc), (s * 0.24, 2.653, zc), 0.14, 0.014, "rubber", skip="-y")
        # Crew work lights on the cradle
        with b.at(T(s * 0.44, 2.36, zc + 0.02), R("y", s * 25), R("x", 18)):
            b.box((-0.065, -0.05, -0.04), (0.065, 0.05, 0.035), "plastic")
            with b.lit():
                b.sw([(-0.052, -0.038, 0.0365), (0.052, -0.038, 0.0365), (0.052, 0.038, 0.0365), (-0.052, 0.038, 0.0365)], "lens", (0, 0, 1))
        b.tube([(s * 0.34, 2.36, zc), (s * 0.39, 2.36, zc)], 0.014, "steel", 5, caps=False)
        # Rear work lights on posts
        x = s * 0.82
        b.tube([(x, PACK_TOP, 3.44), (x, 1.93, 3.44)], 0.016, "steel", 5, caps=False)
        with b.at(T(x, 1.97, 3.45), R("x", 20)):
            b.box((-0.075, -0.05, -0.035), (0.075, 0.05, 0.035), "plastic")
            with b.lit():
                b.sw([(-0.060, -0.038, 0.0365), (0.060, -0.038, 0.0365), (0.060, 0.038, 0.0365), (-0.060, 0.038, 0.0365)], "lens", (0, 0, 1))
    b.box((-0.36, 2.40, zc - 0.045), (0.36, 2.49, zc + 0.045), "galv")
    b.box((-0.10, 2.48, zc - 0.07), (0.10, 2.575, zc + 0.07), "fiber")
    b.box((-0.10, 2.570, zc - 0.07), (0.10, 2.612, zc + 0.07), "rubber")
    # Traffic cones on the platform, nested
    with b.at(T(0.56, 0.682, 3.69)):
        b.box((-0.135, 0, -0.135), (0.135, 0.030, 0.135), "orange", "-y")
        for k in range(4):
            y = 0.03 + 0.085 * k
            with b.at(T(0, y, 0), UPRIGHT):
                prof = [(0.0, 0.100), (0.085, 0.084)] if k < 3 else [(0.0, 0.100), (0.18, 0.071), (0.29, 0.053), (0.35, 0.043), (0.42, 0.032), (0.52, 0.016), (0.52, 0.0)]
                b.lathe(prof, 10, ["orange"] if k < 3 else ["orange", "reflex", "orange", "reflex", "orange", "orange"])
                if k:
                    b.lathe([(-0.012, 0.113), (0.006, 0.099)], 10, "orange")
    # Wheel chocks in holders under the body, ahead of the rear axle
    for s in (-1, 1):
        with b.at(T(s * 1.05, 0.40, 0.55)):
            b.plate([(-0.14, 0.0), (0.14, 0.0), (0.14, 0.035), (-0.02, 0.165), (-0.14, 0.165)], -0.075, 0.075, "yellow")
            b.box((-0.085, -0.014, -0.10), (0.085, 0.0, 0.10), "steel")
            b.box((-0.02, 0.0, -0.155), (0.02, 0.21, -0.141), "steel", "-y+y")
    # Pedestal of the aerial device
    x, y, z = SLEW
    with b.at(T(x, BED, z), UPRIGHT):
        b.lathe([(0.0, 0.42), (0.032, 0.415), (0.034, 0.255), (0.90, 0.235), (0.94, 0.300), (1.010, 0.300)], 18,
                ["steel", "steel", "white", "white", "steel"])
    for k in range(4):
        with b.at(T(x, BED, z), R("y", 90 * k + 45)):
            b.plate([(0.24, 0.03), (0.40, 0.03), (0.40, 0.06), (0.25, 0.42), (0.24, 0.42)], -0.010, 0.010, "white")
    for s in (-1, 1):
        b.sign((x + s * 0.2465, 1.62, z), 0.20, 0.10, "maker", (s, 0, 0))
    b.box((-0.34, BED, 2.42), (0.34, 1.44, 2.86), "blue", "-y")                        # hydraulic reservoir
    with b.at(T(-0.18, 1.44, 2.64), UPRIGHT):
        b.lathe([(0.0, 0.055), (0.050, 0.050), (0.052, 0.0)], 10, "chrome")
    for xx in (0.06, 0.16):
        b.tube([(xx, 1.43, 2.56), (xx, 1.53, 2.50), (xx * 0.8, 1.50, 2.20), (xx * 0.6, 1.30, 1.86)], 0.014, "hose", 4, caps=False)
    with b.at(T(0, BED + 0.24, 0.45)):                                                     # reel of conductor
        for s in (-1, 1):
            with b.at(T(s * 0.20, 0, 0)):
                b.lathe([(-0.014, 0.0), (-0.014, 0.235), (0.014, 0.235), (0.014, 0.0)], 10, "wood")
        b.lathe([(-0.19, 0.17), (0.19, 0.17)], 10, "alu")


# =============================================================================
# AERIAL DEVICE
# =============================================================================

def emit_turntable(b):
    """Local origin on the slewing axis at the top of the pedestal."""
    hx, hy, hz = np.array(HINGE) - SLEW
    with b.at(T(*SLEW)):
        with b.at(UPRIGHT):
            b.lathe([(-0.045, 0.300), (-0.045, 0.355), (0.0, 0.355), (0.0, 0.380), (0.046, 0.376), (0.046, 0.0)], 22,
                    ["steel", "steel", "steel", "blue", "blue"])
        for k in range(12):                                                                 # slewing ring bolts
            a = 2 * PI * (k + 0.5) / 12
            b.tube([(0.335 * math.cos(a), 0.044, 0.335 * math.sin(a)), (0.335 * math.cos(a), 0.064, 0.335 * math.sin(a))], 0.018, "chrome", 5, caps="end")
        cheek = [(-0.24, 0.046), (0.28, 0.046), (0.28, hy - 0.05), (0.245, hy + 0.06), (hz + 0.02, hy + 0.10), (hz - 0.08, hy + 0.07), (-0.05, 0.42), (-0.24, 0.26)]
        for s in (-1, 1):
            b.plate(cheek, s * 0.168, s * 0.200, "blue")
            with b.at(T(s * 0.200, hy, hz), np.diag((s, 1, 1, 1)).astype(float)):
                b.lathe([(0.0, 0.085), (0.028, 0.080), (0.028, 0.0)], 14, "steel")
                b.lathe([(0.028, 0.046), (0.046, 0.042), (0.046, 0.0)], 10, "chrome")
            b.sign((s * 0.2015, 0.20, 0.03), 0.28, 0.07, "maker", (s, 0, 0))
        b.box((-0.168, 0.046, 0.235), (0.168, 0.36, 0.265), "blue")
        b.box((-0.168, 0.046, -0.235), (0.168, 0.22, -0.205), "blue")
        # Street side: outrigger and boom valve bank
        b.box((-0.47, 0.09, -0.16), (-0.215, 0.27, 0.18), "charcoal", bevel=0.012)
        b.box((-0.40, 0.04, -0.06), (-0.20, 0.10, 0.10), "steel")
        b.sign((-0.4715, 0.175, 0.01), 0.30, 0.13, "valves", (-1, 0, 0))
        for k in range(4):
            zz = -0.08 + 0.060 * k
            b.box((-0.44, 0.27, zz - 0.018), (-0.27, 0.315, zz + 0.018), "steel", "-y")
            b.tube([(-0.39, 0.31, zz), (-0.43, 0.41, zz)], 0.0065, "chrome", 4, caps=False)
            with b.at(T(-0.434, 0.418, zz), UPRIGHT):
                b.lathe([(-0.014, 0.008), (0.002, 0.016), (0.016, 0.0)], 6, "knobred" if k == 3 else "plastic")
        # Curb side: lower control station
        b.beam((0.20, 0.13, 0.02), (0.40, 0.13, 0.02), 0.08, 0.05, "steel")
        with b.at(T(0.43, 0.26, 0.02), R("z", -14)):
            b.box((-0.045, -0.14, -0.155), (0.045, 0.14, 0.155), "steel", bevel=0.012)
            b.sign((0.0465, 0.0, 0), 0.28, 0.21, "controls", (1, 0, 0))
            for k, key in enumerate(("plastic", "plastic", "plastic", "knobred")):
                zz = 0.105 - 0.07 * k
                b.tube([(0.045, 0.02, zz), (0.085, 0.03, zz)], 0.007, "chrome", 4, caps=False)
                with b.at(T(0.085, 0.03, zz)):
                    b.lathe([(-0.008, 0.010), (0.006, 0.018), (0.018, 0.0)], 6, key)
        # Hoses up to the hinge
        for s, xx in ((-1, 0.215), (1, 0.215), (1, 0.240)):
            b.tube([(s * xx, 0.06, 0.16), (s * (xx + 0.05), 0.24, 0.27), (s * (xx + 0.05), 0.48, 0.30), (s * (xx + 0.03), hy - 0.12, hz + 0.06)], 0.012, "hose", 5, caps=False)


def side_sign(b, x, y, z, w, h, key):
    b.sign((x, y, z), w, h, key, (1 if x > 0 else -1, 0, 0))


def emit_boom(b):
    """Local origin on the hinge pin; the boom lies along -Z."""
    with b.at(T(*HINGE)):
        # Lower steel arm: root casting, tapered bevelled box, knuckle collar
        secs = [(0.155, 0.20, 0.20), (0.11, 0.25, 0.27), (-0.30, 0.25, 0.30), (-1.00, 0.25, 0.30), (-1.72, 0.25, 0.28)]
        b.loft([chamfer(z, w, h, 0.028) for z, w, h in secs], "white", ("white", None))
        b.loft([chamfer(z, w, h, 0.030) for z, w, h in ((-1.70, 0.25, 0.28), (-1.70, 0.292, 0.325), (-1.86, 0.292, 0.325), (-1.86, 0.18, 0.21))], "blue")
        b.loft([chamfer(z, 0.272, 0.322, 0.030) for z in (-0.44, -0.38)], "blue", ("blue", "blue"))
        b.tube([(-0.160, 0, 0), (0.160, 0, 0)], 0.105, "steel", 12)                          # hinge boss
        for s in (-1, 1):
            side_sign(b, s * 0.1265, 0.005, -1.05, 1.16, 0.145, "boomtext")
            b.sw([(s * 0.1258, -0.108, -0.46), (s * 0.1258, -0.108, -1.69), (s * 0.1258, -0.082, -1.69), (s * 0.1258, -0.082, -0.46)], "cyan", (s, 0, 0))
        # Lift cylinder. Its base pin sits between the turret cheeks close to the hinge, so the joint stays covered at any elevation.
        for s in (-1, 1):
            b.plate([(0.03, -0.12), (-0.17, -0.12), (-0.13, -0.27), (-0.05, -0.27)], s * 0.048, s * 0.066, "blue")
            b.plate([(-1.36, -0.13), (-1.64, -0.13), (-1.54, -0.275), (-1.46, -0.275)], s * 0.048, s * 0.066, "blue")
        for z in (-0.09, -1.50):
            b.tube([(-0.085, -0.228, z), (0.085, -0.228, z)], 0.020, "chrome", 8)
        b.tube([(-0.044, -0.228, -1.50), (0.044, -0.228, -1.50)], 0.036, "steel", 10)
        with b.at(T(0, -0.228, -0.11), R("y", 90)):                                         # local X runs forward
            b.lathe([(0.0, 0.0), (0.0, 0.058), (0.80, 0.058), (0.80, 0.066), (0.865, 0.066), (0.87, 0.030)], 12,
                    ["blue", "blue", "charcoal", "charcoal", "steel"])
            b.lathe([(0.86, 0.030), (1.37, 0.030)], 12, "chrome")
        # Knuckle: yoke plates, pin and the elbow cylinder on top
        for s in (-1, 1):
            b.plate([(-1.74, -0.10), (-1.74, 0.12), (-1.98, 0.17), (-2.10, 0.10), (-2.12, -0.06), (-2.00, -0.13)], s * 0.122, s * 0.148, "blue")
            b.plate([(-0.84, 0.13), (-1.02, 0.13), (-0.97, 0.245), (-0.89, 0.245)], s * 0.040, s * 0.056, "blue")
            b.plate([(-2.02, 0.10), (-2.20, 0.10), (-2.15, 0.240), (-2.07, 0.240)], s * 0.040, s * 0.056, "blue")
            b.tube([(s * 0.148, 0.02, -1.98), (s * 0.168, 0.02, -1.98)], 0.050, "chrome", 12, caps="end")
        for z in (-0.93, -2.11):
            b.tube([(-0.070, 0.205, z), (0.070, 0.205, z)], 0.016, "chrome", 8)
        with b.at(T(0, 0.205, -0.93), R("y", 90)):
            b.lathe([(0.0, 0.0), (0.0, 0.038), (0.69, 0.040), (0.69, 0.020)], 12, "charcoal")
            b.lathe([(0.69, 0.020), (1.17, 0.020)], 8, "chrome")
        # Upper insulated section
        b.loft([chamfer(z, w, h, 0.030) for z, w, h in ((-1.80, 0.195, 0.235), (-2.52, 0.195, 0.235))], "fiber")
        b.loft([chamfer(z, 0.1965, 0.2365, 0.030) for z in (-2.52, -3.06)], "fiber")
        b.loft([chamfer(z, w, h, 0.030) for z, w, h in ((-3.06, 0.195, 0.235), (-3.36, 0.190, 0.225))], "fiber")
        for z in (-2.52, -3.06):
            b.loft([chamfer(zz, 0.212, 0.252, 0.032) for zz in (z - 0.022, z + 0.022)], "orange", ("orange", "orange"))
        for s in (-1, 1):
            side_sign(b, s * 0.0998, 0.0, -2.79, 0.48, 0.060, "clean")
            b.sw([(s * 0.0995, yy, zz) for zz, yy in ((-2.55, 0.050), (-3.03, 0.050), (-3.03, 0.075), (-2.55, 0.075))], "orange", (s, 0, 0))
        b.loft([chamfer(z, w, h, 0.030) for z, w, h in ((-3.33, 0.215, 0.25), (-3.42, 0.215, 0.25))], "steel", ("steel", "steel"))
        for s in (-1, 1):                                                                   # tip yoke that carries the bucket pin
            b.plate([(-3.38, -0.10), (-3.38, 0.10), (-3.50, 0.065), (-3.555, 0.0), (-3.50, -0.065)], s * 0.108, s * 0.128, "blue")
        b.tube([(-0.150, 0, -3.50), (0.150, 0, -3.50)], 0.030, "chrome", 12)
        # Hose carrier on the curb side, hoses on the street side, levelling rods on top
        for k in range(4):
            z = -0.30 - 0.36 * k
            b.box((0.127, 0.082, z - 0.36), (0.168, 0.132, z), "track", "-x" + ("" if k == 0 else "+z") + ("" if k == 3 else "-z"))
        b.tube([(0.147, 0.107, -1.72), (0.190, 0.107, -1.86), (0.190, 0.095, -2.06), (0.118, 0.085, -2.30), (0.118, 0.085, -3.28)], 0.014, "hose", 5, caps="end")
        for k, yy in enumerate((0.060, 0.092)):
            b.tube([(-0.139, yy, -0.20), (-0.139, yy, -1.66), (-0.172, yy, -1.84), (-0.172, yy, -2.08), (-0.112, yy - 0.01, -2.30), (-0.112, yy - 0.01, -3.30), (-0.135, yy - 0.03, -3.44)], 0.012, "hose", 4, caps=False)
        for s in (-1, 1):
            b.tube([(s * 0.085, 0.172, -0.10), (s * 0.085, 0.172, -1.95), (s * 0.072, 0.140, -2.25), (s * 0.072, 0.140, -3.34)], 0.0085, "fiberyellow", 4)
            b.box((s * 0.085 - 0.014, 0.148, -1.214), (s * 0.085 + 0.014, 0.186, -1.186), "steel", "-y")
        # Material-handling jib with winch line and hook
        b.box((-0.045, 0.11, -3.40), (0.045, 0.24, -3.31), "blue", bevel=0.010)
        b.beam((0, 0.215, -3.30), (0, 0.385, -3.56), 0.050, 0.055, "fiber")
        with b.at(T(0, 0.385, -3.57)):
            b.lathe([(-0.024, 0.0), (-0.024, 0.036), (0.0, 0.026), (0.024, 0.036), (0.024, 0.0)], 8, "steel")
        b.tube([(0, 0.375, -3.602), (0, 0.262, -3.602)], 0.005, "hose", 4)
        b.tube([(0, 0.262, -3.602), (0, 0.225, -3.602), (0, 0.200, -3.586), (0, 0.186, -3.602), (0, 0.198, -3.620)], 0.008, "knobred", 5)


BUCKET_Z = -0.47                          # middle of the basket, measured from the levelling pin


def bucket_ring(y, inset=0.0):
    t = (y + 0.355) / 0.86                # the basket narrows towards its floor
    return ring_round(0.66 + 0.09 * t - 2 * inset, 0.58 + 0.08 * t - 2 * inset, 0.115 - 0.5 * inset, y, 4, BUCKET_Z)


def emit_bucket(b):
    """Local origin on the levelling pin; the basket hangs in front of it (-Z)."""
    with b.at(T(*LEVEL)):
        y0, y1 = -0.355, 0.505
        rings = [bucket_ring(y0, 0.030), bucket_ring(y0 + 0.030), bucket_ring(0.02), bucket_ring(0.045, -0.011), bucket_ring(0.07),
                 bucket_ring(y1 - 0.060), bucket_ring(y1 - 0.052, -0.022), bucket_ring(y1 - 0.008, -0.024), bucket_ring(y1, -0.016),
                 bucket_ring(y1, 0.010), bucket_ring(y1 - 0.012, 0.018), bucket_ring(y0 + 0.030, 0.018)]
        b.loft(rings, ["fiber"] * 10 + ["liner"])
        b.sw(rings[0], "fiber", (0, -1, 0))
        b.sw(rings[-1], "grip", (0, 1, 0))
        # Lettering on the outside. Each decal leans with the wall
        for n, yc, w, h, key in (((-1, 0, 0), 0.255, 0.38, 0.19, "pge"), ((1, 0, 0), 0.255, 0.38, 0.19, "pge"), ((0, 0, -1), 0.255, 0.42, 0.21, "pge"),
                                 ((-1, 0, 0), -0.14, 0.21, 0.14, "danger"), ((1, 0, 0), -0.14, 0.21, 0.14, "danger"), ((0, 0, -1), -0.14, 0.20, 0.10, "407")):
            n = np.array(n, float)
            r = np.cross((0, 1, 0), n) * w / 2

            def on(y):
                t = (y + 0.355) / 0.86
                half = (0.33 + 0.045 * t) if n[0] else (0.29 + 0.04 * t)
                return n * (half + 0.0025) + np.array((0, y, BUCKET_Z))
            lo, hi = on(yc - h / 2), on(yc + h / 2)
            b.decal([lo - r, lo + r, hi + r, hi - r], key, n)
        # Step moulded into the inside corner, outside step on the back wall
        b.box((0.10, y0 + 0.03, BUCKET_Z + 0.06), (0.318, -0.02, BUCKET_Z + 0.272), "liner", "-y")
        b.sw([(0.118, -0.0185, BUCKET_Z + 0.078), (0.300, -0.0185, BUCKET_Z + 0.078), (0.300, -0.0185, BUCKET_Z + 0.254), (0.118, -0.0185, BUCKET_Z + 0.254)], "grip", (0, 1, 0))
        # Steel carrier between the pin and the basket
        b.box((-0.095, -0.20, -0.162), (0.095, 0.20, -0.140), "steel")
        for s in (-1, 1):
            b.plate([(-0.145, -0.12), (-0.145, 0.12), (-0.02, 0.055), (0.045, 0.0), (-0.02, -0.055)], s * 0.072, s * 0.092, "blue")
            b.tube([(s * 0.078, 0.15, -0.140), (s * 0.078, 0.15, -0.128)], 0.015, "chrome", 5, caps="end")
            b.tube([(s * 0.078, -0.15, -0.140), (s * 0.078, -0.15, -0.128)], 0.015, "chrome", 5, caps="end")
        # Upper controls: console on the lip with a single-stick joystick, e-stop, tool pouch, lanyard ring
        with b.at(T(-0.19, y1 - 0.02, BUCKET_Z + 0.30)):
            b.box((-0.125, -0.13, -0.055), (0.125, 0.045, 0.050), "charcoal", bevel=0.014)
            b.decal([(-0.105, 0.0465, 0.040), (0.105, 0.0465, 0.040), (0.105, 0.0465, -0.045), (-0.105, 0.0465, -0.045)], "console", (0, 1, 0))
            b.tube([(-0.055, 0.045, 0.0), (-0.055, 0.082, -0.006)], 0.009, "chrome", 6)
            with b.at(T(-0.055, 0.084, -0.006), UPRIGHT):
                b.lathe([(-0.012, 0.010), (0.006, 0.019), (0.022, 0.0)], 8, "plastic")
            for x, key in ((0.015, "knobgreen"), (0.075, "knobred")):
                with b.at(T(x, 0.046, 0.0), UPRIGHT):
                    b.lathe([(0.0, 0.016), (0.014, 0.018), (0.020, 0.0)], 6, key)
        a = [(0.0 + 0.030 * math.cos(t), 0.40 + 0.030 * math.sin(t), -0.118) for t in (2 * PI * k / 10 for k in range(10))]
        b.tube(a, 0.0065, "orange", 4, closed=True)
        b.box((-0.022, 0.415, -0.150), (0.022, 0.452, -0.108), "steel")
        b.box((0.16, 0.30, BUCKET_Z - 0.392), (0.32, 0.478, BUCKET_Z - 0.345), "orange")                              # tool apron
        for x in (0.20, 0.24, 0.28):
            b.tube([(x, 0.44, BUCKET_Z - 0.368), (x, 0.545, BUCKET_Z - 0.364)], 0.010, "fiberyellow" if x != 0.24 else "knobred", 5)


# =============================================================================
# STROBES AND WHEELS
# =============================================================================

def emit_strobes(b):
    with b.lit():
        for s in (-1, 1):
            with b.at(T(s * 0.70, 2.272, -1.38), UPRIGHT):                                   # beacon domes
                b.lathe([(0.0, 0.082), (0.066, 0.075), (0.100, 0.054), (0.119, 0.0)], 14, "amber")
            p = np.array((s * 0.50, 2.125, screen_z(0.50, 2.125)))                          # brow modules
            b.box(p - (0.085, 0.016, 0.030), p + (0.085, 0.016, 0.010), "amber")
            b.box((s * 0.30 - 0.06, 0.865, fascia_z(0.30, 0.86) - 0.022), (s * 0.30 + 0.06, 0.890, fascia_z(0.30, 0.86) + 0.002), "amber")   # in the grille
            b.box((s * 0.745, PACK_TOP - 0.075, BED_R + 0.001), (s * 0.925, PACK_TOP - 0.030, BED_R + 0.024), "amber")             # rear
            b.box((s * (XB - 0.008), 1.700, -0.56), (s * (XB + 0.014), 1.730, -0.42), "amber")                                     # body sides
            b.box((s * 0.34 - 0.07, 1.440, BED_R + 0.003), (s * 0.34 + 0.07, 1.475, BED_R + 0.022), "amber")


def tyre_profile(x0, x1):
    r = WHEEL_R
    return [(x0 + 0.022, 0.283), (x0, 0.372), (x0 + 0.012, 0.455), (x0 + 0.042, r), (x1 - 0.042, r), (x1 - 0.012, 0.455), (x1, 0.372), (x1 - 0.022, 0.283)]


TYRE_KEYS = ["tyre", "tyre", "tyre", "tread", "tyre", "tyre", "tyre"]


def emit_wheel(side, rear):
    def go(b):
        seg = 24                          # vertices at 90 deg steps: the tyre touches the road exactly at r
        lug = {2: 0.014, 5: 0.014}                                                           # sculpted shoulder blocks
        with b.at(T(*b.pivot), np.diag((side, 1, 1, 1)).astype(float)):
            if rear:                                                                        # the sidewalls that face each other inside the pair are left out
                b.lathe(tyre_profile(-0.36, -0.115)[:6], seg, TYRE_KEYS, lug)
                b.lathe(tyre_profile(-0.065, 0.18)[2:], seg, TYRE_KEYS[2:], {0: 0.014, 3: 0.014})
                b.lathe([(-0.13, 0.43), (-0.05, 0.43)], 16, "dark")
                x1 = 0.18                                                                   # deep dish down to the mounting face, hub standing proud of it
                b.lathe([(x1 - 0.022, 0.290), (x1 - 0.005, 0.286), (x1 - 0.034, 0.260), (x1 - 0.120, 0.245), (x1 - 0.150, 0.205), (x1 - 0.150, 0.108)], seg, "alu")
                b.lathe([(x1 - 0.150, 0.108), (x1 - 0.055, 0.100), (x1 - 0.050, 0.060), (x1 - 0.028, 0.050), (x1 - 0.026, 0.0)], 14, "chrome")
                b.lathe([(-0.28, 0.0), (-0.338, 0.285)], 12, "drum")
                hole_r, prof = 0.222, ((0.108, 0.205, 0.245), (x1 - 0.150, x1 - 0.150, x1 - 0.120))
            else:
                b.lathe(tyre_profile(-0.125, 0.125), seg, TYRE_KEYS, lug)
                x1 = 0.125
                b.lathe([(x1 - 0.022, 0.290), (x1 - 0.004, 0.286), (x1 - 0.032, 0.258), (x1 - 0.084, 0.240), (x1 - 0.066, 0.108)], seg, "alu")
                b.lathe([(x1 - 0.066, 0.108), (x1 - 0.010, 0.098), (x1 + 0.006, 0.078), (x1 + 0.012, 0.0)], 14, "chrome")
                b.lathe([(-0.108, 0.0), (-0.108, 0.205), (-0.06, 0.215), (-0.103, 0.285)], 12, "drum")      # brake drum
                hole_r, prof = 0.208, ((0.108, 0.240), (x1 - 0.066, x1 - 0.084))
            for k in range(10):
                a = 2 * PI * k / 10
                y, z, x = 0.143 * math.sin(a), 0.143 * math.cos(a), float(np.interp(0.143, *prof))
                b.tube([(x, y, z), (x + 0.040, y, z)], 0.0165, "chrome", 5, caps="end")
                a += PI / 10                                                                # hand holes showing the brake drum
                for rr, da, dx, key in ((0.0200, 0.092, 0.0025, "drum"),):
                    pts = []
                    for u, v in ((1, 0), (0.55, 1), (-0.55, 1), (-1, 0), (-0.55, -1), (0.55, -1)):
                        r_, t = hole_r + rr * v, a + da * u
                        pts.append((float(np.interp(r_, *prof)) + dx, r_ * math.sin(t), r_ * math.cos(t)))
                    b.sw(pts, key, (1, 0, 0))
            a = 0.5                                                                         # valve stem: one of a kind, so spin is easy to read
            b.tube([(x1 - 0.060, 0.245 * math.sin(a), 0.245 * math.cos(a)), (x1 - 0.012, 0.236 * math.sin(a), 0.236 * math.cos(a))], 0.006, "brass", 4)
    return go


def build_parts():
    parts = []

    def part(name, pivot, parent, *emitters):
        m = Mesh(name, pivot, parent)
        for e in emitters:
            e(m)
        parts.append(m)
    part("PGE_Body", (0, 0, 0), None, emit_hood, emit_fascia, emit_bumper, emit_cab, emit_interior, emit_chassis, emit_service_body, emit_tail, emit_outriggers, emit_equipment)
    part("Aerial_Turntable", SLEW, None, emit_turntable)
    part("Aerial_Boom", HINGE, "Aerial_Turntable", emit_boom)
    part("Aerial_Bucket", LEVEL, "Aerial_Boom", emit_bucket)
    part("Strobe_Amber", (0, 0, 0), None, emit_strobes)
    for nm, s, z in (("FL", -1, AXLE_F), ("FR", 1, AXLE_F), ("RL", -1, AXLE_R), ("RR", 1, AXLE_R)):
        part("Wheel_" + nm, (s * TRACK / 2, WHEEL_R, z), None, emit_wheel(s, nm[0] == "R"))
    return parts


# =============================================================================
# GEOMETRY CHECKS (NumPy only; they run on the vertices of the exported file)
# =============================================================================

def crossings(A, B, chunk=20000):
    """Index pairs of triangles that cut each other: edges of one against faces of the other. A, B: (n, 3, 3)."""
    lo, hi = B.min((0, 1)), B.max((0, 1))
    ia = np.nonzero(((A.max(1) >= lo) & (A.min(1) <= hi)).all(1))[0]
    lo, hi = A.min((0, 1)), A.max((0, 1))
    ib = np.nonzero(((B.max(1) >= lo) & (B.min(1) <= hi)).all(1))[0]
    if not len(ia) or not len(ib):
        return []
    a, b = A[ia], B[ib]
    near = np.ones((len(ia), len(ib)), bool)
    for k in range(3):
        near &= (a[:, :, k].max(1)[:, None] >= b[:, :, k].min(1)[None]) & (a[:, :, k].min(1)[:, None] <= b[:, :, k].max(1)[None])
    i, j = np.nonzero(near)
    out = []
    for c in range(0, len(i), chunk):
        ii, jj = i[c:c + chunk], j[c:c + chunk]
        hit = np.zeros(len(ii), bool)
        for P, Q in ((a[ii], b[jj]), (b[jj], a[ii])):
            e1, e2 = Q[:, 1] - Q[:, 0], Q[:, 2] - Q[:, 0]
            for k in range(3):                                                              # Moeller-Trumbore on each edge
                o, d = P[:, k], P[:, (k + 1) % 3] - P[:, k]
                h = np.cross(d, e2)
                det = (e1 * h).sum(1)
                ok = np.abs(det) > 1e-12
                inv = np.where(ok, 1 / np.where(ok, det, 1), 0)
                s = o - Q[:, 0]
                u = (s * h).sum(1) * inv
                q = np.cross(s, e1)
                v, t = (d * q).sum(1) * inv, (e2 * q).sum(1) * inv
                hit |= ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (t >= 0) & (t <= 1)
        out += list(zip(ia[ii[hit]], ib[jj[hit]]))
    return out


def check_geometry(tri, origin):
    """tri: {node: (n, 3, 3) world-space triangles at rest}; origin: {node: world position}. Godot space."""
    total = sum(len(t) for t in tri.values())
    allv = np.concatenate([t.reshape(-1, 3) for t in tri.values()])
    body = tri["PGE_Body"].reshape(-1, 3)
    lo, hi = allv.min(0), allv.max(0)
    width = np.ptp(body[body[:, 2] > BED_F][:, 0])
    print(f"    {total:,} tris   L {hi[2] - lo[2]:.3f}   W {width:.3f} (over mirrors {hi[0] - lo[0]:.3f})   H {hi[1]:.3f}   min_y {lo[1]:+.6f}")
    assert MIN_TRIS <= total <= MAX_TRIS, total
    assert abs(lo[1]) < 0.002, f"min_y {lo[1]}"
    assert abs(hi[2] - lo[2] - 2 * HL) < 0.02 and abs(hi[2] + lo[2]) < 0.02, (lo[2], hi[2])
    assert abs(width - 2 * HW) < 0.01 and abs(hi[1] - TOP) < 0.03, (width, hi[1])
    for nm, s, z in (("FL", -1, AXLE_F), ("FR", 1, AXLE_F), ("RL", -1, AXLE_R), ("RR", 1, AXLE_R)):
        o, v = origin["Wheel_" + nm], tri["Wheel_" + nm].reshape(-1, 3)
        assert np.allclose(o, (s * TRACK / 2, WHEEL_R, z), atol=1e-4), (nm, o)
        assert abs(v[:, 1].min()) < 0.002 and abs(v[:, 1].max() - 2 * WHEEL_R) < 0.002, nm
        # The game re-pivots wheels whose bounding box centre is more than 0.15 m from the node
        assert np.linalg.norm((v.min(0) + v.max(0)) / 2 - o) < 0.15, nm
    # Boom contract of portland_civic_and_agency_fleet.gd: box centre in front of the hinge -> elevation sign +1
    hinge, slew = np.array(origin["Aerial_Boom"]), np.array(origin["Aerial_Turntable"])
    boom = tri["Aerial_Boom"]
    bb = boom.reshape(-1, 3) - hinge
    assert np.allclose(hinge, HINGE, atol=1e-4) and np.allclose(slew, SLEW, atol=1e-4)
    assert (bb[:, 2].min() + bb[:, 2].max()) / 2 < -0.25, "boom does not point forward"
    pin = bb[(np.hypot(bb[:, 1], bb[:, 2]) < 0.107) & (np.abs(np.abs(bb[:, 0]) - 0.160) < 1e-4)]
    assert len(pin) and np.allclose((pin.min(0) + pin.max(0)) / 2, 0, atol=1e-3), "hinge boss is not on the boom origin"
    roof = body[(body[:, 2] < CAB_BACK + 0.01) & (np.abs(body[:, 0]) < 0.42)][:, 1].max()
    low = tri["Aerial_Bucket"][:, :, 1].min()
    print(f"    stowed bucket clears the cab roof by {(low - roof) * 1000:.0f} mm")
    assert low - roof > 0.04
    # Sweep the same path as _apply_pge_boom_pose(): pitch and yaw share one smoothstep. Nothing may touch the truck on the way up
    fixed = np.concatenate([tri["PGE_Body"], tri["Strobe_Amber"]])
    moving = np.concatenate([tri["Aerial_Boom"], tri["Aerial_Bucket"]])
    tip0 = tri["Aerial_Bucket"].reshape(-1, 3).mean(0)
    for pitch, yaw in ((28, 50), (28, -50), (45, 0), (62, 50), (62, -50)):
        for f in (0.0, 0.03, 0.08, 0.2, 0.5, 1.0):
            ry, rx = R("y", yaw * f)[:3, :3], R("x", pitch * f)[:3, :3]

            def pose(p):
                return ((p - hinge) @ rx.T + hinge - slew) @ ry.T + slew
            hit = crossings(pose(moving), fixed)
            if hit:
                c = fixed[[h[1] for h in hit]].reshape(-1, 3)
                raise AssertionError(f"boom hits the truck at pitch {pitch * f:.1f} yaw {yaw * f:.1f}: {len(hit)} pairs, {c.min(0).round(3)} .. {c.max(0).round(3)}")
        tip = pose(tip0)
        print(f"    boom at +{pitch} deg, yaw {yaw:+d}: bucket rises {tip[1] - tip0[1]:+.2f} m to y = {tip[1]:.2f}, no contact on the way")
        assert tip[1] - tip0[1] > 1.2


def rest_triangles(parts):
    tri = {}
    for m in parts:
        v = np.array(m.v)
        tri[m.name] = np.array([[v[f[0]], v[f[i]], v[f[i + 1]]] for f in m.f for i in range(1, len(f) - 1)])
    return tri


# =============================================================================
# BLENDER: materials, meshes, export, file checks, renders
# =============================================================================

def start_blender():
    global bpy, bmesh, Matrix, Vector, kit, G2B, raster_text, FONT_BOLD, FONT_BLACK
    import bmesh
    import bpy
    from mathutils import Matrix, Vector
    import build_v12_extrication_and_ems as kit                                            # packed_image(): save -> reload -> pack, so nothing embeds black
    import build_v8_pfr_gear as gear
    G2B, raster_text, FONT_BOLD, FONT_BLACK = gear.G2B, gear.raster_text, gear.FONT_SANS, gear.FONT_BLACK
    kit.TMP.rmdir()                                                                         # private scratch folder, as in the bus build
    kit.TMP = Path(tempfile.mkdtemp(prefix="v16_pge_", dir="/tmp"))


def build_materials():
    alb, nrm, orm = atlas()
    img = {n: kit.packed_image("v16_pge_" + n, a, d) for n, a, d in (("albedo", alb, False), ("normal", nrm, True), ("orm", orm, True))}
    group = bpy.data.node_groups.new("glTF Material Output", "ShaderNodeTree")              # the exporter reads occlusion from this group
    group.interface.new_socket("Occlusion", in_out="INPUT", socket_type="NodeSocketFloat")
    mats = {}
    for name in ("PGE_Atlas", "PGE_Lamps", "PGE_Tinted_Pane"):
        m = mats[name] = bpy.data.materials.new(name)
        m.use_nodes = True
        nt = m.node_tree
        b = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
        if name == "PGE_Tinted_Pane":
            b.inputs["Base Color"].default_value = (0.018, 0.030, 0.034, 1)
            b.inputs["Alpha"].default_value = 0.35
            b.inputs["Roughness"].default_value, b.inputs["Metallic"].default_value = 0.06, 0.0
            m.surface_render_method = "BLENDED"
            m.use_backface_culling = False
            continue
        m.use_backface_culling = True

        def tex(k):
            t = nt.nodes.new("ShaderNodeTexImage")
            t.image = img[k]
            return t.outputs["Color"]
        color = tex("albedo")
        nt.links.new(color, b.inputs["Base Color"])
        sep = nt.nodes.new("ShaderNodeSeparateColor")
        nt.links.new(tex("orm"), sep.inputs["Color"])
        nt.links.new(sep.outputs["Green"], b.inputs["Roughness"])
        nt.links.new(sep.outputs["Blue"], b.inputs["Metallic"])
        ao = nt.nodes.new("ShaderNodeGroup")
        ao.node_tree = group
        nt.links.new(sep.outputs["Red"], ao.inputs["Occlusion"])
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nt.links.new(tex("normal"), nm.inputs["Color"])
        nt.links.new(nm.outputs["Normal"], b.inputs["Normal"])
        if name == "PGE_Lamps":
            nt.links.new(color, b.inputs["Emission Color"])
            b.inputs["Emission Strength"].default_value = 0.9
    return mats


def finish(m, mats, root, done):
    bm = bmesh.new()
    uvl = bm.loops.layers.uv.new("UVMap")
    vs = [bm.verts.new(G2B @ Vector(v - m.pivot)) for v in m.v]
    for idx, uvs, mi in zip(m.f, m.uv, m.m):
        f = bm.faces.new([vs[i] for i in idx])
        f.material_index, f.smooth = mi, True
        for lp, uv in zip(f.loops, uvs):
            lp[uvl].uv = uv
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=2e-5)
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bm.normal_update()
    for e in bm.edges:
        e.smooth = len(e.link_faces) == 2 and e.calc_face_angle(0.0) < math.radians(38)
    me = bpy.data.meshes.new(m.name)
    bm.to_mesh(me)
    bm.free()
    for n in m.mats:
        me.materials.append(mats[n])
    ob = bpy.data.objects.new(m.name, me)
    parent = next((p for p in done if p.name == m.parent), None)
    ob.parent = bpy.data.objects[m.parent] if parent else root
    ob.location = G2B @ Vector(m.pivot - (parent.pivot if parent else 0.0))
    bpy.context.scene.collection.objects.link(ob)
    return ob


def build():
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob)
    parts = build_parts()
    mats = build_materials()
    root = bpy.data.objects.new("v15_pge_bucket_truck", None)
    bpy.context.scene.collection.objects.link(root)
    for i, m in enumerate(parts):
        print(f"    {m.name:18s} {m.tris():6,d} tris  {m.mats}")
        finish(m, mats, root, parts[:i])
    bpy.context.view_layer.update()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", export_yup=True, export_materials="EXPORT", export_tangents=False)


def read_glb(path):
    """-> (gltf json, binary chunk, {mesh node: world triangles}, {node: world origin}, {node: parent name}). Translation-only hierarchy."""
    data = path.read_bytes()
    jl = struct.unpack_from("<I", data, 12)[0]
    g = json.loads(data[20:20 + jl])
    blob = data[20 + jl + 8:]

    def acc(i):
        a = g["accessors"][i]
        v = g["bufferViews"][a["bufferView"]]
        dt = {5121: np.uint8, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}[a["componentType"]]
        n = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[a["type"]]
        return np.frombuffer(blob, dt, a["count"] * n, v.get("byteOffset", 0) + a.get("byteOffset", 0)).reshape(-1, n)
    tri, origin, parent = {}, {}, {}

    def walk(i, off, par):
        nd = g["nodes"][i]
        q = nd.get("rotation", (0, 0, 0, 1))
        assert abs(abs(q[3]) - 1) < 1e-5 and np.allclose(nd.get("scale", (1, 1, 1)), 1), f"{nd['name']} is rotated or scaled"
        off = off + np.array(nd.get("translation", (0, 0, 0)), float)
        origin[nd["name"]], parent[nd["name"]] = off, par
        if "mesh" in nd:
            tri[nd["name"]] = np.concatenate([acc(p["attributes"]["POSITION"])[acc(p["indices"]).ravel()].reshape(-1, 3, 3) for p in g["meshes"][nd["mesh"]]["primitives"]]).astype(float) + off
        for c in nd.get("children", ()):
            walk(c, off, nd["name"])
    for i in g["scenes"][g.get("scene", 0)]["nodes"]:
        walk(i, np.zeros(3), None)
    return g, blob, tri, origin, parent


def check_file():
    g, blob, tri, origin, parent = read_glb(OUT)
    print(f"\n  {OUT.name}: {OUT.stat().st_size:,} bytes, {len(g['materials'])} materials, {len(tri)} mesh nodes")
    want = {"PGE_Body", "Aerial_Turntable", "Aerial_Boom", "Aerial_Bucket", "Strobe_Amber", "Wheel_FL", "Wheel_FR", "Wheel_RL", "Wheel_RR"}
    assert not want - set(tri), want - set(tri)
    assert parent["Aerial_Boom"] == "Aerial_Turntable" and parent["Aerial_Bucket"] == "Aerial_Boom"
    check_geometry(tri, origin)
    mats = {m["name"]: m for m in g["materials"]}
    pane = mats["PGE_Tinted_Pane"]
    assert pane["alphaMode"] == "BLEND" and abs(pane["pbrMetallicRoughness"]["baseColorFactor"][3] - 0.35) < 0.01
    assert not [n for n in mats if "glass" in n.lower() or "window" in n.lower()], "the game may paint this material black"
    for k in ("baseColorTexture", "metallicRoughnessTexture"):
        assert k in mats["PGE_Atlas"]["pbrMetallicRoughness"], k
    assert "normalTexture" in mats["PGE_Atlas"]
    print(f"    occlusion texture: {'yes' if 'occlusionTexture' in mats['PGE_Atlas'] else 'NO'}")
    assert len(g["images"]) >= 3
    for i, im in enumerate(g["images"]):
        bv = g["bufferViews"][im["bufferView"]]
        png = kit.TMP / f"check_{i}.png"
        png.write_bytes(blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]])
        img = bpy.data.images.load(str(png))
        img.colorspace_settings.name = "Non-Color"
        px = np.empty(len(img.pixels), np.float32)
        img.pixels.foreach_get(px)
        rgb = px.reshape(-1, img.channels)[:, :3] * 255
        print(f"    PNG {im['name']:20s} {img.size[0]}x{img.size[1]}  max RGB {rgb.max():5.1f}  mean {rgb.mean():5.1f}")
        assert im["mimeType"] == "image/png" and tuple(img.size) == (ATLAS, ATLAS) and rgb.max() >= MIN_PEAK and rgb.mean() > 20, im["name"]
        bpy.data.images.remove(img)


def pose_boom(elevation, azimuth):
    """Same rotations as the game. Godot X = Blender X, Godot Y = Blender Z."""
    for name, rot in (("Aerial_Turntable", (0, 0, math.radians(azimuth))), ("Aerial_Boom", (math.radians(elevation), 0, 0))):
        ob = bpy.data.objects[name]
        ob.rotation_mode = "XYZ"
        ob.rotation_euler = rot
    bpy.context.view_layer.update()


def render(folder):
    folder.mkdir(parents=True, exist_ok=True)
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.samples, sc.cycles.use_denoising = 32, True
    W, H = 512, 384
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = W, H, 100
    sc.render.image_settings.file_format = "PNG"
    sc.view_settings.view_transform = "Standard"
    world = bpy.data.worlds.new("studio")
    sc.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs[0].default_value, bg.inputs[1].default_value = (0.60, 0.68, 0.78, 1), 0.55
    for name, rot, energy, angle in (("key", (50, 0, 222), 2.6, 6), ("fill", (58, 0, 42), 1.7, 25), ("top", (12, 0, 130), 0.7, 40)):
        sun = bpy.data.objects.new(name, bpy.data.lights.new(name, "SUN"))
        sun.data.energy, sun.data.angle = energy, math.radians(angle)
        sun.rotation_euler = [math.radians(a) for a in rot]
        sc.collection.objects.link(sun)
    bpy.ops.mesh.primitive_plane_add(size=80)
    floor = bpy.data.materials.new("studio_floor")
    floor.use_nodes = True
    fb = next(n for n in floor.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    fb.inputs["Base Color"].default_value, fb.inputs["Roughness"].default_value = (0.16, 0.165, 0.175, 1), 0.7
    bpy.context.object.data.materials.append(floor)
    for m in bpy.data.materials:                                                            # Cycles ignores culling; the game does not
        if m.name in ("PGE_Atlas", "PGE_Lamps"):
            nt = m.node_tree
            out = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
            mx, tr, geo = nt.nodes.new("ShaderNodeMixShader"), nt.nodes.new("ShaderNodeBsdfTransparent"), nt.nodes.new("ShaderNodeNewGeometry")
            src = out.inputs["Surface"].links[0].from_socket
            nt.links.new(geo.outputs["Backfacing"], mx.inputs[0])
            nt.links.new(src, mx.inputs[1])
            nt.links.new(tr.outputs[0], mx.inputs[2])
            nt.links.new(mx.outputs[0], out.inputs["Surface"])
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    sheet = np.ones((2 * H, 2 * W, 4), np.float32)
    views = (("front_34", (-6.6, 2.5, -8.6), (0.0, 1.45, -0.35), 52, 0, 0), ("rear_34", (6.4, 2.9, 8.9), (0.0, 1.45, 0.30), 52, 0, 0),
             ("side_profile", (-13.5, 1.9, 0.0), (0.0, 1.62, 0.0), 54, 0, 0), ("boom_bucket_detail", (-6.2, 3.9, -6.4), (-0.35, 3.45, -0.55), 40, 32, 12))
    for i, (name, pos, at, lens, elevation, azimuth) in enumerate(views):
        pose_boom(elevation, azimuth)
        cam.location = G2B @ Vector(pos)
        cam.rotation_euler = (G2B @ Vector(at) - cam.location).to_track_quat("-Z", "Y").to_euler()
        cam.data.lens = lens
        path = folder / f"{name}.png"
        sc.render.filepath = str(path)
        bpy.ops.render.render(write_still=True)
        img = bpy.data.images.load(str(path), check_existing=False)
        img.colorspace_settings.name = "Non-Color"
        px = np.empty(W * H * img.channels, np.float32)
        img.pixels.foreach_get(px)
        r, c = 1 - i // 2, i % 2                                                            # Blender rows start at the bottom
        sheet[r * H:(r + 1) * H, c * W:(c + 1) * W, :3] = px.reshape(H, W, -1)[..., :3]
        bpy.data.images.remove(img)
    pose_boom(0, 0)
    out = bpy.data.images.new("sheet", 2 * W, 2 * H, alpha=False)
    out.pixels.foreach_set(sheet.ravel())
    out.update()
    out.filepath_raw, out.file_format = str(folder / "sheet.png"), "PNG"
    out.save()
    print(f"    sheet: {folder / 'sheet.png'}")


def main():
    start_blender()
    build()
    check_file()
    if RENDER:
        render(RENDER)
    for f in kit.TMP.iterdir():
        f.unlink()
    kit.TMP.rmdir()
    print("\n  v15_pge_bucket_truck.glb verified")


if __name__ == "__main__":
    main()
