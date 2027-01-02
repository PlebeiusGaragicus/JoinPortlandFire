"""
V16 PHASE 2 PORTLAND CARS B — AAA AUTOMOTIVE REBUILD (Blender 5.3 + NumPy)

Three Forza-grade sculpted Portland civilian vehicles (10,000–12,500 tris each),
exported as GLBs in godot_sim/assets_v4/:
  v15_car_rivian_r1s.glb      Rivian R1S Electric SUV (2024)       5.10 x 2.02 x 1.87 m
  v15_car_ford_f150.glb       Ford F-150 SuperCrew 4x4 (14th-gen)  5.88 x 2.03 x 1.96 m
  v15_car_sprinter_van.glb    Mercedes-Benz Sprinter 2500 HR Van   5.93 x 2.02 x 2.62 m

Run:
  /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 \
      --python scripts/build_v15k_portland_cars_b.py
  Optional 4-angle studio Cycles inspection sheet (1024x768, 32 spp, denoised):
      -- --render /tmp/v16_cars_b_sheet

Godot space inside the file: nose = -Z, right = +X, up = +Y, min_y at tire contact = 0.000.
Every vehicle preserves the exact 19-node runtime & crash-physics hierarchy under its root:
  Chassis_Body  Interior_Cabin  Engine_Bay
  Bumper_Front  Bumper_Rear  Hood  Trunk_Tailgate
  Door_FL  Door_FR  Door_RL  Door_RR
  Windshield
  Wheel_FL  Wheel_FR  Wheel_RL  Wheel_RR
  Airbag_Driver  Airbag_Passenger  Airbag_Curtain
and preserves the exact material contract:
  Car_Paint  Car_Body_Parts  Car_Glass  Headlight_Glass  Taillight_Glass
"""
import json
import math
import shutil
import struct
import sys
import tempfile
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_v8_pfr_gear import FONT_BLACK, FONT_SANS, G2B, PI, raster_text  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
OUT_DIR = REPO / "godot_sim/assets_v4"
RENDER = Path(sys.argv[sys.argv.index("--render") + 1]) if "--render" in sys.argv else None
TMP = Path(tempfile.mkdtemp(prefix="v16_carsb_", dir="/tmp"))

MIN_TRIS, MAX_TRIS, MIN_PEAK, N = 9000, 13000, 200, 2048

NODE_NAMES = [
    "Chassis_Body", "Interior_Cabin", "Engine_Bay",
    "Bumper_Front", "Bumper_Rear", "Hood", "Trunk_Tailgate",
    "Door_FL", "Door_FR", "Door_RL", "Door_RR",
    "Windshield",
    "Wheel_FL", "Wheel_FR", "Wheel_RL", "Wheel_RR",
    "Airbag_Driver", "Airbag_Passenger", "Airbag_Curtain",
]

RNG = np.random.default_rng(20270101)


# =============================================================================
# 2K (2048x2048) NON-OVERLAPPING PBR ATLAS (Albedo, ORM, Tangent Normal, Glass)
# =============================================================================
# Layout (zero overlap, per-tile tangent normals with zero bleed):
#   Rows 0..2 (y=0..1536):     12 primary 512x512 tiles
#   Row 3 Left (x=0..1024):     8 secondary 256x256 tiles (y=1536..2048)
#   Row 3 Right (x=1024..2048): 15 crisp high-res decals  (y=1536..2048)

TILES = {
    # Primary 512x512 tiles: (x0, y0, size)
    "paint":          (0,    0,    512),
    "primer":         (512,  0,    512),
    "plastic":        (1024, 0,    512),
    "chrome":         (1536, 0,    512),
    "alloy":          (0,    512,  512),
    "rotor":          (512,  512,  512),
    "cloth":          (1024, 512,  512),
    "tread":          (1536, 512,  512),
    "radiator":       (0,    1024, 512),
    "nylon":          (512,  1024, 512),
    "bedliner":       (1024, 1024, 512),
    "grille":         (1536, 1024, 512),
    # Secondary 256x256 tiles: (x0, y0, size)
    "dash":           (0,    1536, 256),
    "carpet":         (256,  1536, 256),
    "steel":          (512,  1536, 256),
    "gloss_black":    (768,  1536, 256),
    "caliper_yellow": (0,    1792, 256),
    "caliper_red":    (256,  1792, 256),
    "wood":           (512,  1792, 256),
    "dark_alloy":     (768,  1792, 256),
}

DECALS = {
    # (x0, y0, w, h) strictly within x=[1024..2048], y=[1536..2048]
    "headlight": (1024, 1536, 256, 128),
    "taillight": (1280, 1536, 256, 128),
    "amber":     (1536, 1536, 128, 128),
    "lens":      (1664, 1536, 128, 128),
    "hvbus":     (1792, 1536, 128, 128),
    "belt":      (1920, 1536, 128, 128),
    "plate":     (1024, 1664, 384, 192),
    "screen":    (1408, 1664, 256, 128),
    "cluster":   (1664, 1664, 256, 128),
    "srs":       (1920, 1664, 128, 128),
    "logo_r":    (1024, 1856, 192, 192),
    "logo_f":    (1216, 1856, 256, 192),
    "logo_m":    (1472, 1856, 192, 192),
    "badge":     (1664, 1856, 256, 192),
    "vent":      (1920, 1856, 128, 192),
}


def grid(h, w):
    return np.mgrid[0:h, 0:w].astype(np.float64) + 0.5


def noise(n, cells, seed):
    g = np.random.default_rng(seed).random((cells, cells))
    t = np.arange(n) / n * cells
    i = t.astype(int)
    f = t - i
    f = f * f * (3 - 2 * f)
    j = (i + 1) % cells
    a = g[np.ix_(i, i)] * (1 - f)[None] + g[np.ix_(i, j)] * f[None]
    b = g[np.ix_(j, i)] * (1 - f)[None] + g[np.ix_(j, j)] * f[None]
    return a * (1 - f)[:, None] + b * f[:, None]


def smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def mix(img, col, m):
    img += (np.array(col, dtype=np.float64) - img) * np.clip(m, 0.0, 1.0)[..., None]


def draw_text(img, s, cx, cy, col, width=None, height=None, font=FONT_SANS):
    """Anti-aliased text via Blender font rasterizer; degrades gracefully if unavailable."""
    try:
        h, w, _ = img.shape
        k = 2
        m = raster_text(
            (h * k, w * k), s, cx * k, cy * k, font,
            width=width * k if width else None,
            height=height * k if height else None,
        )
        m = m.reshape(h, k, w, k).mean((1, 3))
        mix(img, col, m)
    except Exception:
        pass


def opaque_atlas():
    """2048x2048 PBR albedo + ORM + tangent-space normal atlas, guaranteed max RGB >= 240."""
    alb = np.full((N, N, 3), 0.85, dtype=np.float64)
    orm = np.full((N, N, 3), (1.0, 0.50, 0.0), dtype=np.float64)
    hgt = np.zeros((N, N), dtype=np.float64)

    def put_tile(key, rgb, ro, me, h=0.0):
        x0, y0, sz = TILES[key]
        alb[y0:y0 + sz, x0:x0 + sz] = np.clip(rgb, 0.0, 1.0)
        orm[y0:y0 + sz, x0:x0 + sz, 0] = 1.0
        orm[y0:y0 + sz, x0:x0 + sz, 1] = np.clip(ro, 0.02, 1.0)
        orm[y0:y0 + sz, x0:x0 + sz, 2] = np.clip(me, 0.0, 1.0)
        hgt[y0:y0 + sz, x0:x0 + sz] = h

    # --- 512x512 helpers ---
    y5, x5 = grid(512, 512)
    one5 = np.ones((512, 512, 3), dtype=np.float64)
    fine5 = noise(512, 256, 11)
    mid5 = noise(512, 48, 12)
    big5 = noise(512, 10, 13)
    flake5 = noise(512, 192, 14)

    # 1. Car_Paint: showroom-clean bright neutral metallic base (tinted per instance in Godot)
    p = one5 * (0.968, 0.968, 0.974) * (0.992 + 0.008 * flake5)[..., None]
    put_tile("paint", p, 0.12 + 0.03 * mid5, 0.34, flake5 * 0.18)

    # 2. Primer: brushed structural aluminum / inner hood & door framing
    brush = noise(512, 64, 15) * 0.5 + (0.5 + 0.5 * np.sin(y5 * 0.9)) * 0.5
    p = one5 * (0.82, 0.84, 0.86) * (0.94 + 0.08 * brush)[..., None]
    put_tile("primer", p, 0.38 + 0.10 * mid5, 0.72, brush * 0.9)

    # 3. Plastic: satin matte automotive lower cladding / wheel arch flares / bumper valances
    pebble = 0.6 * fine5 + 0.4 * mid5
    p = one5 * (0.115, 0.120, 0.128) * (0.88 + 0.24 * pebble)[..., None]
    put_tile("plastic", p, 0.64 + 0.12 * pebble, 0.02, pebble * 0.85)

    # 4. Chrome: mirror-bright automotive trim / grille bars / badging
    put_tile("chrome", one5 * (0.96, 0.965, 0.98) * (0.985 + 0.015 * fine5)[..., None], 0.05, 1.0, fine5 * 0.08)

    # 5. Alloy: machined forged silver alloy wheel face with fine radial turn lines
    rad = np.hypot(x5 - 256.0, y5 - 256.0)
    turn = 0.5 + 0.5 * np.sin(rad * 1.1)
    a = one5 * (0.85, 0.87, 0.90) * (0.93 + 0.09 * turn + 0.03 * fine5)[..., None]
    put_tile("alloy", a, 0.18 + 0.08 * mid5, 0.92, turn * 0.45)

    # 6. Brake rotor: cross-drilled ventilated steel disc with concentric pad-wear rings
    ring = 0.5 + 0.5 * np.sin(rad * 1.6)
    ang = np.arctan2(y5 - 256.0, x5 - 256.0)
    hole_r = np.abs((rad % 38.0) - 19.0)
    hole_a = np.abs(((ang * 12.0 / PI) % 1.0) - 0.5) * rad * 0.25
    drill = (np.hypot(hole_r, hole_a) < 4.2) & (rad > 80.0) & (rad < 236.0)
    r = one5 * (0.74, 0.76, 0.79) * (0.88 + 0.16 * ring)[..., None]
    mix(r, (0.14, 0.14, 0.16), drill * 0.92)
    put_tile("rotor", r, 0.28 + 0.12 * drill, 0.88 * (1.0 - 0.7 * drill), ring * 0.6 - drill * 3.5)

    # 7. Cloth / perforated technical leather seats with clean stitched quilting
    perf = (((x5 % 16) < 3.5) & ((y5 % 16) < 3.5)).astype(np.float64)
    seam = ((np.abs((x5 % 128) - 64) < 2.2) | (np.abs((y5 % 128) - 64) < 2.2)).astype(np.float64)
    c = one5 * (0.20, 0.21, 0.235) * (0.90 + 0.18 * fine5)[..., None]
    mix(c, (0.11, 0.115, 0.13), perf * 0.65)
    mix(c, (0.68, 0.66, 0.62), seam * 0.45)
    put_tile("cloth", c, 0.76 + 0.14 * perf, 0.0, -perf * 1.2 - seam * 1.6 + fine5 * 0.35)

    # 8. Tire tread: deep circumferential rain channels + angled all-terrain shoulder blocks
    groove = (
        (np.abs(x5 - 128) < 12) | (np.abs(x5 - 256) < 10) | (np.abs(x5 - 384) < 12)
    )
    lug = (((y5 + np.abs((x5 - 256.0)) * 0.55) % 42.0) < 9.5)
    sipe = (((y5 - np.abs((x5 - 256.0)) * 0.25) % 21.0) < 2.2)
    cut = np.maximum(groove.astype(np.float64), np.maximum(lug * 0.85, sipe * 0.55))
    t = one5 * (0.105, 0.108, 0.115) * (0.88 + 0.22 * fine5)[..., None]
    mix(t, (0.04, 0.042, 0.046), cut * 0.90)
    put_tile("tread", t, 0.86 + 0.08 * cut, 0.0, -4.5 * cut + fine5 * 0.35)

    # 9. Radiator core: louvered aluminum fins & coolant tubes
    fin = ((x5 % 10) < 4).astype(np.float64)
    row = ((y5 % 40) < 9).astype(np.float64)
    rd = one5 * (0.28, 0.30, 0.33)
    mix(rd, (0.78, 0.81, 0.85), fin * 0.80)
    mix(rd, (0.90, 0.92, 0.95), row * 0.95)
    put_tile("radiator", rd * (0.90 + 0.18 * mid5)[..., None], 0.36, 0.80, fin * 1.4 + row * 2.8)

    # 10. Airbag nylon: crisp off-white woven ripstop with central seam
    weave = 0.5 + 0.5 * np.sin(x5 * PI / 4.0) * np.sin(y5 * PI / 4.0)
    seam_n = np.minimum(np.abs(x5 - 256.0), np.abs(y5 - 256.0)) < 3.0
    ny = one5 * (0.95, 0.945, 0.915) * (0.93 + 0.09 * weave + 0.04 * big5)[..., None]
    mix(ny, (0.68, 0.68, 0.70), seam_n * 0.65)
    put_tile("nylon", ny, 0.82, 0.0, weave * 0.6 - seam_n * 2.0)

    # 11. Pickup bedliner: heavy spray-in polyurethane with pronounced corrugated ribs
    rib = smooth(0.25, 0.75, 0.5 + 0.5 * np.sin(x5 * 2.0 * PI / 42.667))
    grit = noise(512, 256, 19)
    bl = one5 * (0.115, 0.118, 0.125) * (0.82 + 0.34 * rib + 0.18 * grit)[..., None]
    put_tile("bedliner", bl, 0.84 + 0.08 * grit, 0.02, rib * 3.8 + grit * 0.9)

    # 12. Grille mesh: deep dark metallic automotive honeycomb
    hx = (x5 / 26.0)
    hy = (y5 / 22.5)
    row_id = np.floor(hy).astype(int)
    fx = (hx + 0.5 * (row_id & 1)) % 1.0 - 0.5
    fy = (hy % 1.0) - 0.5
    hex_d = np.maximum(np.abs(fx) * 1.15, np.abs(fx) * 0.58 + np.abs(fy) * 0.98)
    wall = smooth(0.36, 0.44, hex_d)
    gm = one5 * (0.045, 0.048, 0.055)
    mix(gm, (0.24, 0.25, 0.28), wall)
    put_tile("grille", gm, 0.36 + 0.25 * (1.0 - wall), 0.55 * wall, wall * 2.6)

    # --- 256x256 secondary tiles ---
    y2, x2 = grid(256, 256)
    one2 = np.ones((256, 256, 3), dtype=np.float64)
    fine2 = noise(256, 128, 21)
    mid2 = noise(256, 24, 22)

    # 13. Dash: soft-touch charcoal leatherette
    d = one2 * (0.13, 0.135, 0.148) * (0.90 + 0.18 * fine2)[..., None]
    put_tile("dash", d, 0.68 + 0.08 * fine2, 0.0, fine2 * 0.55)

    # 14. Carpet: deep charcoal loop carpet
    cp = one2 * (0.135, 0.140, 0.155) * (0.78 + 0.44 * RNG.random((256, 256)))[..., None]
    put_tile("carpet", cp, 0.95, 0.0, RNG.random((256, 256)) * 1.2)

    # 15. Commercial steel wheel silver
    st = one2 * (0.73, 0.75, 0.78) * (0.93 + 0.10 * mid2)[..., None]
    put_tile("steel", st, 0.32 + 0.08 * fine2, 0.84, mid2 * 0.5)

    # 16. Piano gloss black (floating D-pillar, B/C-pillars, mirror trim)
    put_tile("gloss_black", one2 * (0.045, 0.048, 0.056), 0.07, 0.12, fine2 * 0.08)

    # 17. Rivian Compass Yellow brake caliper
    cy = one2 * (0.97, 0.76, 0.05) * (0.97 + 0.03 * fine2)[..., None]
    put_tile("caliper_yellow", cy, 0.22, 0.28, fine2 * 0.2)

    # 18. Crimson red truck brake caliper
    cr = one2 * (0.80, 0.09, 0.07) * (0.96 + 0.04 * fine2)[..., None]
    put_tile("caliper_red", cr, 0.24, 0.32, fine2 * 0.2)

    # 19. Warm Rivian Natural Ash wood dashboard trim
    grain = 0.5 + 0.5 * np.sin(y2 * 0.26 + 5.5 * mid2)
    wd = one2 * (0.52, 0.38, 0.25) * (0.82 + 0.32 * grain)[..., None]
    put_tile("wood", wd, 0.54 + 0.12 * grain, 0.0, grain * 0.7)

    # 20. Dark satin graphite aero wheel insert / trim
    da = one2 * (0.21, 0.22, 0.25) * (0.94 + 0.08 * fine2)[..., None]
    put_tile("dark_alloy", da, 0.26, 0.85, fine2 * 0.3)

    # --- Crisp High-Res DECALS (x=1024..2048, y=1536..2048) ---
    def dec(key, bg, ro=0.30, me=0.0):
        x0, y0, w, h = DECALS[key]
        orm[y0:y0 + h, x0:x0 + w] = (1.0, ro, me)
        a = alb[y0:y0 + h, x0:x0 + w]
        a[:] = bg
        yy, xx = grid(h, w)
        return a, w, h, yy, xx

    # Headlight: crisp cool-white multi-projector LED + bright DRL strip
    a, w, h, yy, xx = dec("headlight", (0.90, 0.94, 0.99), 0.05, 0.10)
    mix(a, (0.99, 0.995, 1.0), (np.abs(yy - h * 0.5) < h * 0.16))
    for cx in (w * 0.24, w * 0.50, w * 0.76):
        d = np.hypot(xx - cx, yy - h * 0.5)
        mix(a, (0.68, 0.76, 0.86), (d < h * 0.36) & (d > h * 0.26))
        mix(a, (1.0, 1.0, 1.0), d < h * 0.25)

    # Taillight: rich deep glossy ruby-red LED light-blade (zero washed-out peach!)
    a, w, h, yy, xx = dec("taillight", (0.52, 0.012, 0.016), 0.08, 0.0)
    mix(a, (0.82, 0.025, 0.020), np.abs(yy - h * 0.5) < h * 0.24)
    mix(a, (0.94, 0.06, 0.03), np.abs(yy - h * 0.5) < h * 0.08)
    mix(a, (0.92, 0.94, 0.98), (np.abs(yy - h * 0.5) < h * 0.14) & (xx > w * 0.84) & (xx < w * 0.96))

    # Amber turn signal / side marker
    a, w, h, yy, xx = dec("amber", (0.96, 0.52, 0.04), 0.12, 0.0)
    mix(a, (1.0, 0.82, 0.28), np.hypot(xx - w * 0.5, yy - h * 0.5) < h * 0.32)

    # Fog / projector crystal lens
    a, w, h, yy, xx = dec("lens", (0.86, 0.90, 0.96), 0.06, 0.25)
    mix(a, (1.0, 1.0, 1.0), np.hypot(xx - w * 0.5, yy - h * 0.5) < h * 0.34)

    # High-voltage orange busbar
    a, w, h, yy, xx = dec("hvbus", (0.98, 0.38, 0.03), 0.24, 0.0)
    mix(a, (0.10, 0.10, 0.10), (np.abs(yy - h * 0.5) < h * 0.10) & (((xx + yy) % 24) < 12))

    # Serpentine engine belt
    a, w, h, yy, xx = dec("belt", (0.09, 0.09, 0.10), 0.74, 0.0)
    for ry in (0.24, 0.42, 0.58, 0.76):
        mix(a, (0.24, 0.25, 0.27), np.abs(yy - h * ry) < 3.0)

    # Authentic Oregon License Plate (384x192): Cascade sky, mountains, Douglas fir, OREGON / 914 PDX
    a, w, h, yy, xx = dec("plate", (0.88, 0.93, 0.97), 0.26, 0.05)
    sky_grad = np.clip(1.0 - yy / h, 0.0, 1.0)
    a[..., 0] = 0.72 + 0.24 * (1.0 - sky_grad)
    a[..., 1] = 0.84 + 0.13 * (1.0 - sky_grad)
    a[..., 2] = 0.95 + 0.04 * (1.0 - sky_grad)
    # Distant Cascade ridge + snow-capped Mt. Hood peak
    ridge = h * (0.64 - 0.10 * np.abs(np.sin(xx / w * 8.5)) - 0.16 * np.exp(-((xx / w - 0.52) / 0.13) ** 2))
    mix(a, (0.46, 0.62, 0.78), yy > ridge)
    # Iconic centered Douglas Fir silhouette
    ty = (yy - h * 0.18) / (h * 0.66)
    fir = (ty > 0.0) & (ty < 1.0) & (np.abs(xx - w * 0.50) < (ty * w * 0.13) * (0.72 + 0.28 * np.sin(ty * 24.0)))
    mix(a, (0.14, 0.42, 0.22), fir * 0.68)
    # Border & corner registration tags
    border = (xx < 6) | (xx > w - 6) | (yy < 6) | (yy > h - 6)
    mix(a, (0.10, 0.20, 0.42), border)
    mix(a, (0.94, 0.76, 0.12), (xx > w * 0.82) & (xx < w * 0.94) & (yy > h * 0.76) & (yy < h * 0.90))
    mix(a, (0.86, 0.20, 0.14), (xx > w * 0.06) & (xx < w * 0.18) & (yy > h * 0.76) & (yy < h * 0.90))
    draw_text(a, "OREGON", w * 0.50, h * 0.16, (0.06, 0.18, 0.44), width=w * 0.44, height=h * 0.18, font=FONT_BLACK)
    draw_text(a, "914 PDX", w * 0.50, h * 0.58, (0.04, 0.10, 0.28), width=w * 0.82, height=h * 0.44, font=FONT_BLACK)

    # Infotainment Navigation Touchscreen (256x128)
    a, w, h, yy, xx = dec("screen", (0.06, 0.08, 0.13), 0.06, 0.0)
    mix(a, (0.10, 0.16, 0.26), (xx > 10) & (xx < w - 10) & (yy > 10) & (yy < h - 18))
    # Map roads + blue Willamette river + green route line
    mix(a, (0.12, 0.46, 0.82), np.abs(xx - (w * 0.62 + 12 * np.sin(yy / 24.0))) < 9.0)
    mix(a, (0.18, 0.82, 0.58), np.abs(xx - w * 0.42) < 3.0)
    mix(a, (0.95, 0.96, 1.0), np.hypot(xx - w * 0.42, yy - h * 0.52) < 5.5)
    mix(a, (0.20, 0.24, 0.30), yy > h - 18)  # climate dock bar

    # Digital Instrument Cluster (256x128)
    a, w, h, yy, xx = dec("cluster", (0.04, 0.05, 0.08), 0.08, 0.0)
    for cx, col in ((w * 0.26, (0.16, 0.72, 0.98)), (w * 0.74, (0.22, 0.88, 0.56))):
        d = np.hypot(xx - cx, yy - h * 0.52)
        mix(a, col, (np.abs(d - h * 0.34) < 3.5) & (yy < h * 0.74))
        mix(a, (0.96, 0.98, 1.0), (np.abs(d - h * 0.34) < 1.5))
    draw_text(a, "35", w * 0.50, h * 0.50, (0.96, 0.98, 1.0), width=w * 0.22, height=h * 0.44, font=FONT_BLACK)

    # SRS Airbag emblem
    a, w, h, yy, xx = dec("srs", (0.95, 0.94, 0.91), 0.80, 0.0)
    mix(a, (0.16, 0.16, 0.18), (np.abs(yy - h * 0.5) < 26) & (np.abs(xx - w * 0.5) < 46))
    draw_text(a, "SRS", w * 0.50, h * 0.50, (0.97, 0.80, 0.12), width=w * 0.56, height=h * 0.34, font=FONT_BLACK)

    # Rivian Compass Diamond Logo (192x192)
    a, w, h, yy, xx = dec("logo_r", (0.08, 0.09, 0.11), 0.14, 0.60)
    dx, dy = np.abs(xx - w * 0.5), np.abs(yy - h * 0.5)
    diam = dx + dy
    mix(a, (0.96, 0.76, 0.06), (diam > 26) & (diam < 52))
    mix(a, (0.96, 0.97, 0.99), (diam > 54) & (diam < 72))
    mix(a, (0.08, 0.09, 0.11), diam <= 26)

    # Ford Blue Oval Logo (256x192)
    a, w, h, yy, xx = dec("logo_f", (0.04, 0.16, 0.48), 0.14, 0.45)
    el = np.hypot((xx - w * 0.5) / (w * 0.44), (yy - h * 0.5) / (h * 0.36))
    mix(a, (0.95, 0.96, 0.99), (el > 0.88) & (el < 1.02))
    mix(a, (0.08, 0.08, 0.10), el >= 1.02)
    draw_text(a, "FORD", w * 0.50, h * 0.50, (0.97, 0.98, 1.0), width=w * 0.64, height=h * 0.34, font=FONT_BLACK)

    # Mercedes-Benz 3-Pointed Chrome Star (192x192)
    a, w, h, yy, xx = dec("logo_m", (0.06, 0.065, 0.08), 0.12, 0.85)
    rad_m = np.hypot(xx - w * 0.5, yy - h * 0.5)
    mix(a, (0.95, 0.96, 0.98), (rad_m > 68) & (rad_m < 82))
    for ang_d in (-90.0, 30.0, 150.0):
        rx, ry = math.cos(math.radians(ang_d)), math.sin(math.radians(ang_d))
        reach = (xx - w * 0.5) * rx + (yy - h * 0.5) * ry
        perp = np.abs((xx - w * 0.5) * -ry + (yy - h * 0.5) * rx)
        taper = np.clip(1.0 - reach / 72.0, 0.0, 1.0)
        mix(a, (0.96, 0.97, 0.99), (reach >= -4.0) & (reach < 72.0) & (perp < 11.0 * taper + 1.5))

    # Brushed Chrome Model Badge ("F-150 / R1S / SPRINTER")
    a, w, h, yy, xx = dec("badge", (0.12, 0.13, 0.15), 0.18, 0.82)
    mix(a, (0.92, 0.93, 0.96), (yy > 22) & (yy < h - 22) & (xx > 16) & (xx < w - 16))
    mix(a, (0.12, 0.13, 0.15), (yy > 32) & (yy < h - 32) & (xx > 26) & (xx < w - 26))
    draw_text(a, "F-150", w * 0.50, h * 0.50, (0.96, 0.97, 0.99), width=w * 0.72, height=h * 0.42, font=FONT_BLACK)

    # Louvered HVAC / Bulkhead Vent
    a, w, h, yy, xx = dec("vent", (0.10, 0.105, 0.12), 0.44, 0.12)
    for vy in range(12, h - 10, 14):
        mix(a, (0.34, 0.36, 0.40), (np.abs(yy - vy) < 2.5) & (xx > 10) & (xx < w - 10))

    # Height -> tangent-space normals computed strictly per tile (zero cross-tile bleed!)
    nrm = np.full((N, N, 3), (0.5, 0.5, 1.0), dtype=np.float64)
    for x0, y0, sz in TILES.values():
        s = np.s_[y0:y0 + sz, x0:x0 + sz]
        hh = hgt[s]
        gx = (np.roll(hh, -1, 1) - np.roll(hh, 1, 1)) * 0.5
        gy = (np.roll(hh, -1, 0) - np.roll(hh, 1, 0)) * 0.5
        n = np.stack([-gx, gy, np.ones_like(gx) * 1.8], axis=-1)
        nrm[s] = n / np.linalg.norm(n, axis=-1, keepdims=True) * 0.5 + 0.5
    return alb, orm, nrm


def glass_atlas():
    """2K RGBA sleek uniform automotive tinted privacy glass (zero tiling stripes!)."""
    img = np.zeros((N, N, 4), dtype=np.float64)
    yy, xx = grid(N, N)
    # Subtle vertical gradient only (slightly darker near top visor band), zero diagonal tiling artifacts
    vt = yy / N
    grad = 0.035 + 0.030 * vt
    img[..., 0] = grad * 0.72
    img[..., 1] = grad * 0.96
    img[..., 2] = grad * 1.10
    img[..., 3] = 0.42 - 0.10 * vt
    return img


def packed_image(name, px4, data):
    """Blender 5.3 embeds a black PNG if a generated image is packed directly:
    save to disk, reload, set colorspace, then pack."""
    path = TMP / f"{name}.png"
    h, w, c = px4.shape
    gen = bpy.data.images.new(name + "_gen", w, h, alpha=(c == 4))
    px = np.ones((h, w, 4), dtype=np.float32)
    px[..., :c] = np.flipud(np.clip(px4, 0.0, 1.0))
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
    alb, orm, nrm = opaque_atlas()
    gl = glass_atlas()
    img = {
        "alb": packed_image("carsb_albedo", alb, False),
        "orm": packed_image("carsb_orm", orm, True),
        "nrm": packed_image("carsb_normal", nrm, True),
        "glass": packed_image("carsb_glass", gl, False),
    }

    mats = {}
    for name in ("Car_Paint", "Car_Body_Parts", "Car_Glass", "Headlight_Glass", "Taillight_Glass"):
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        nt = m.node_tree
        b = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")

        def tex(key):
            t = nt.nodes.new("ShaderNodeTexImage")
            t.image = img[key]
            return t

        if name == "Car_Glass":
            t = tex("glass")
            nt.links.new(t.outputs["Color"], b.inputs["Base Color"])
            nt.links.new(t.outputs["Alpha"], b.inputs["Alpha"])
            b.inputs["Roughness"].default_value = 0.04
            if "Coat Weight" in b.inputs:
                b.inputs["Coat Weight"].default_value = 0.85
                b.inputs["Coat Roughness"].default_value = 0.03
            m.surface_render_method = "BLENDED"
            m.use_backface_culling = False
        elif name == "Headlight_Glass":
            t = tex("alb")
            nt.links.new(t.outputs["Color"], b.inputs["Base Color"])
            b.inputs["Roughness"].default_value = 0.04
            b.inputs["Metallic"].default_value = 0.0
            if "Coat Weight" in b.inputs:
                b.inputs["Coat Weight"].default_value = 0.90
                b.inputs["Coat Roughness"].default_value = 0.03
            if "Emission Color" in b.inputs:
                nt.links.new(t.outputs["Color"], b.inputs["Emission Color"])
                b.inputs["Emission Strength"].default_value = 0.55
            m.use_backface_culling = True
        elif name == "Taillight_Glass":
            t = tex("alb")
            nt.links.new(t.outputs["Color"], b.inputs["Base Color"])
            b.inputs["Roughness"].default_value = 0.08
            if "Coat Weight" in b.inputs:
                b.inputs["Coat Weight"].default_value = 0.85
                b.inputs["Coat Roughness"].default_value = 0.04
            if "Emission Color" in b.inputs:
                nt.links.new(t.outputs["Color"], b.inputs["Emission Color"])
                b.inputs["Emission Strength"].default_value = 0.18
            m.use_backface_culling = True
        else:
            m.use_backface_culling = True
            nt.links.new(tex("alb").outputs["Color"], b.inputs["Base Color"])
            sep = nt.nodes.new("ShaderNodeSeparateColor")
            nt.links.new(tex("orm").outputs["Color"], sep.inputs["Color"])
            nt.links.new(sep.outputs["Green"], b.inputs["Roughness"])
            nt.links.new(sep.outputs["Blue"], b.inputs["Metallic"])
            nm = nt.nodes.new("ShaderNodeNormalMap")
            nt.links.new(tex("nrm").outputs["Color"], nm.inputs["Color"])
            nt.links.new(nm.outputs["Normal"], b.inputs["Normal"])
            if name == "Car_Paint":
                if "Coat Weight" in b.inputs:
                    b.inputs["Coat Weight"].default_value = 1.0
                    b.inputs["Coat Roughness"].default_value = 0.04
        mats[name] = m
    return mats


# =============================================================================
# SCULPTED AUTOMOTIVE MESH BUILDER (Godot space: +X right, +Y up, -Z forward)
# =============================================================================

def rot(ax, deg):
    return Matrix.Rotation(math.radians(deg), 4, ax)


def tr(x, y, z):
    return Matrix.Translation((x, y, z))


def clamp(v, lo, hi):
    return max(lo, min(hi, v))


def smoothstep(a, b, x):
    t = clamp((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


TILE_M = 0.62


class Mesh:
    def __init__(self, name):
        self.name = name
        self.v, self.f, self.uv, self.m = [], [], [], []
        self.mats = []
        self.xf = Matrix.Identity(4)
        self.origin = Vector((0.0, 0.0, 0.0))

    def _mat(self, name):
        if name not in self.mats:
            self.mats.append(name)
        return self.mats.index(name)

    def face(self, pts, uvs, mat, facing):
        p = [Vector(q) for q in pts]
        n = Vector((0.0, 0.0, 0.0))
        for i in range(len(p)):
            n += p[i].cross(p[(i + 1) % len(p)])
        if n.length < 1e-9:
            return
        uvs = list(uvs)
        if (n.dot(Vector(facing)) < 0) != (self.xf.determinant() < 0):
            p, uvs = p[::-1], uvs[::-1]
        i = len(self.v)
        self.v += [self.xf @ q for q in p]
        self.f.append(list(range(i, i + len(p))))
        self.uv.append(uvs)
        self.m.append(self._mat(mat))

    def sw(self, pts, key, facing, mat=None):
        """Map a tile or swatch onto a polygon with automatic outward winding."""
        p = [Vector(q) for q in pts]
        material = mat or ("Car_Paint" if key == "paint" else "Car_Body_Parts")
        if key == "glass":
            material = mat or "Car_Glass"
            uvs = [((i % 2) * 0.8 + 0.1, (i // 2) * 0.8 + 0.1) for i in range(len(p))]
            self.face(pts, uvs, material, facing)
            return
        if key in DECALS:
            x0, y0, w, h = DECALS[key]
            u, v_ = (x0 + w * 0.5) / N, 1.0 - (y0 + h * 0.5) / N
            uvs = [(u + 0.002 * (i % 2), v_ + 0.002 * (i // 2)) for i in range(len(p))]
            self.face(pts, uvs, material, facing)
            return
        x0, y0, sz = TILES[key]
        pad = 8.0
        span = sz - 2.0 * pad
        nv = [abs(c) for c in Vector(facing)]
        iu, iv = ((2, 1), (0, 2), (0, 1))[nv.index(max(nv))]
        q = np.array([(a[iu], a[iv]) for a in p], dtype=np.float64) / TILE_M
        q -= np.floor(q.min(0) + 1e-6)
        over = q.max(0)
        q = np.where(over > 1.0, q - (over - 1.0), q)
        lo = q.min(0)
        q = np.where(lo < 0.0, (q - lo) / np.maximum(1.0, q.max(0) - lo), q)
        uvs = [((x0 + pad + u * span) / N, 1.0 - (y0 + pad + (1.0 - v) * span) / N) for u, v in q]
        self.face(pts, uvs, material, facing)

    def decal(self, pts, key, facing, mat="Car_Body_Parts"):
        x0, y0, w, h = DECALS[key]
        u0, u1 = (x0 + 3.0) / N, (x0 + w - 3.0) / N
        v0, v1 = 1.0 - (y0 + h - 3.0) / N, 1.0 - (y0 + 3.0) / N
        self.face(pts, [(u0, v0), (u1, v0), (u1, v1), (u0, v1)], mat, facing)

    def loft_grid(self, rows, key, outward_dir=None, mat=None, flip=False):
        """Loft a smooth parametric (M x N) grid of 3D points into outward-oriented quads."""
        nr = len(rows)
        nc = len(rows[0])
        for r in range(nr - 1):
            for c in range(nc - 1):
                p00 = Vector(rows[r][c])
                p01 = Vector(rows[r][c + 1])
                p11 = Vector(rows[r + 1][c + 1])
                p10 = Vector(rows[r + 1][c])
                n = (p11 - p00).cross(p01 - p10)
                if n.length < 1e-9:
                    continue
                if flip:
                    n = -n
                if outward_dir is not None:
                    d = Vector(outward_dir)
                    if n.dot(d) < 0:
                        n = -n
                self.sw([p00, p01, p11, p10], key, n, mat=mat)

    def box(self, c, s, key, bevel=0.0, xf=None, skip="", mat=None):
        keep = self.xf
        self.xf = keep @ tr(*c) @ (xf or Matrix.Identity(4))
        h = [v / 2.0 for v in s]
        if bevel <= 0.0:
            for ax in range(3):
                for d in (-1, 1):
                    if ("-+"[d > 0] + "xyz"[ax]) in skip:
                        continue
                    a, b = [i for i in range(3) if i != ax]
                    pts = []
                    for u, v in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                        p = [0.0, 0.0, 0.0]
                        p[ax], p[a], p[b] = d * h[ax], u * h[a], v * h[b]
                        pts.append(p)
                    n = [0.0, 0.0, 0.0]
                    n[ax] = d
                    self.sw(pts, key, n, mat=mat)
        else:
            q = min(bevel, min(h) * 0.85)
            tmp = bmesh.new()
            for sx in (-1, 1):
                for sy in (-1, 1):
                    for sz in (-1, 1):
                        for k in ((q, q, 0.0), (q, 0.0, q), (0.0, q, q)):
                            tmp.verts.new((sx * (h[0] - k[0]), sy * (h[1] - k[1]), sz * (h[2] - k[2])))
            bmesh.ops.convex_hull(tmp, input=tmp.verts[:])
            bmesh.ops.dissolve_limit(tmp, angle_limit=0.01, verts=tmp.verts[:], edges=tmp.edges[:])
            bmesh.ops.recalc_face_normals(tmp, faces=tmp.faces[:])
            for f in tmp.faces:
                self.sw([tuple(v.co) for v in f.verts], key, tuple(f.normal), mat=mat)
            tmp.free()
        self.xf = keep

    def tube(self, pts, r, key, segs=6, closed=False, mat=None):
        p = [Vector(q) for q in pts]
        n = len(p)
        rings, up = [], None
        for i in range(n):
            a = p[(i - 1) % n] if closed or i else p[i]
            b = p[(i + 1) % n] if closed or i < n - 1 else p[i]
            d = (b - a).normalized()
            up = d.orthogonal().normalized() if up is None else (up - d * up.dot(d)).normalized()
            w = d.cross(up)
            rings.append([
                p[i] + (up * math.cos(t) + w * math.sin(t)) * r
                for t in (2.0 * PI * j / segs for j in range(segs))
            ])
        for i in range(n if closed else n - 1):
            A, B = rings[i], rings[(i + 1) % n]
            mid = (p[i] + p[(i + 1) % n]) * 0.5
            for j in range(segs):
                k = (j + 1) % segs
                q = [A[j], A[k], B[k], B[j]]
                self.sw(q, key, sum(q, Vector()) / 4.0 - mid, mat=mat)
        if not closed:
            self.sw(rings[0], key, p[0] - p[1], mat=mat)
            self.sw(rings[-1], key, p[-1] - p[-2], mat=mat)

    def lathe(self, prof, segs, keys, xf=None, mats=None):
        keep = self.xf
        self.xf = keep @ (xf or Matrix.Identity(4))
        for i in range(len(prof) - 1):
            (x0, r0), (x1, r1) = prof[i], prof[i + 1]
            key = keys if isinstance(keys, str) else keys[i]
            mat = None
            if mats is not None:
                mat = mats if isinstance(mats, str) else mats[i]
            for j in range(segs):
                a, b = 2.0 * PI * j / segs, 2.0 * PI * (j + 1) / segs
                m = (a + b) * 0.5
                q = [
                    (x0, r0 * math.sin(a), r0 * math.cos(a)),
                    (x0, r0 * math.sin(b), r0 * math.cos(b)),
                    (x1, r1 * math.sin(b), r1 * math.cos(b)),
                    (x1, r1 * math.sin(a), r1 * math.cos(a)),
                ]
                if r0 < 1e-6:
                    q.pop(1)
                elif r1 < 1e-6:
                    q.pop(3)
                face = (-(r1 - r0), (x1 - x0) * math.sin(m), (x1 - x0) * math.cos(m))
                self.sw(q, key, face, mat=mat)
        self.xf = keep

    def prism_quad(self, p0, p1, p2, p3, thick_vec, key, mat=None):
        """Extrude a 4-point quad along thick_vec into a closed 3D solid panel."""
        tv = Vector(thick_vec)
        a = [Vector(p0), Vector(p1), Vector(p2), Vector(p3)]
        b = [q + tv for q in a]
        n = (a[2] - a[0]).cross(a[1] - a[3])
        if n.dot(tv) > 0:
            n = -n
        self.sw(a, key, n, mat=mat)
        self.sw(b[::-1], key, -n, mat=mat)
        for i in range(4):
            j = (i + 1) % 4
            side_n = (a[j] - a[i]).cross(tv)
            mid = (a[i] + a[j] + b[i] + b[j]) * 0.25
            cen = sum(a, Vector()) * 0.25 + tv * 0.5
            if side_n.dot(mid - cen) < 0:
                side_n = -side_n
            self.sw([a[i], a[j], b[j], b[i]], key, side_n, mat=mat)

    def tris(self):
        return sum(len(f) - 2 for f in self.f)

    def set_origin(self, x, y, z):
        self.origin = Vector((x, y, z))
        self.v = [v - self.origin for v in self.v]

    def place_at(self, x, y, z):
        self.origin = Vector((x, y, z))

    def finish(self, mats, root):
        bm = bmesh.new()
        uvl = bm.loops.layers.uv.new("UVMap")
        vs = [bm.verts.new(G2B @ v) for v in self.v]
        for idx, uvs, mi in zip(self.f, self.uv, self.m):
            try:
                f = bm.faces.new([vs[i] for i in idx])
            except ValueError:
                continue
            f.material_index, f.smooth = mi, True
            for lp, uv in zip(f.loops, uvs):
                lp[uvl].uv = uv
        bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=2e-5)
        bmesh.ops.dissolve_degenerate(bm, edges=bm.edges[:], dist=1e-5)
        bmesh.ops.triangulate(bm, faces=bm.faces[:])
        bm.normal_update()
        for e in bm.edges:
            e.smooth = len(e.link_faces) == 2 and e.calc_face_angle(0.0) < math.radians(42)
        me = bpy.data.meshes.new(self.name)
        bm.to_mesh(me)
        bm.free()
        for m in self.mats:
            me.materials.append(mats[m])
        ob = bpy.data.objects.new(self.name, me)
        ob.parent = root
        bpy.context.scene.collection.objects.link(ob)
        ob.location = G2B @ self.origin
        return ob


# =============================================================================
# SHARED AAA AUTOMOTIVE COMPONENT BUILDERS
# =============================================================================

def add_wheel_arch_panel(
    b, side, ax_z, ax_y, z_lo, z_hi, y_rocker, y_belt, x_fn,
    arch_r, flare_w=0.058, flare_out=0.022, well_depth=0.34,
    segs=16, flare_key="plastic", body_key="paint", trapezoidal=False,
):
    """Sculpts a real carved wheel-arch fender panel with recessed wheel-well tub,
    protruding matte cladding lip, and curved multi-ring sheet metal stitched cleanly
    to the rectangular fender bounds [z_lo..z_hi] x [y_rocker..y_belt]."""
    dy = clamp(ax_y - y_rocker, 0.0, arch_r * 0.65)
    a_off = math.asin(dy / arch_r)
    a_min, a_max = -a_off, PI + a_off

    p_in, p_well, p_lip, p_flr, p_mid, p_out = [], [], [], [], [], []
    q1 = segs // 4
    q3 = segs - q1

    for i in range(segs + 1):
        t = a_min + (a_max - a_min) * i / segs
        ct, st = math.cos(t), math.sin(t)
        r_mod = 1.0
        if trapezoidal:
            # Subtle squared-off Ford F-150 / SUV trapezoidal arch shoulder
            r_mod = 1.0 + 0.045 * (math.sin(2.0 * t) ** 2) * max(0.0, st)
        ri = arch_r * r_mod
        z_a = clamp(ax_z - ri * ct, z_lo + 0.02, z_hi - 0.02)
        y_a = clamp(ax_y + ri * st, y_rocker, y_belt - flare_w - 0.02)

        rf = (arch_r + flare_w) * r_mod
        z_f = clamp(ax_z - rf * ct, z_lo + 0.01, z_hi - 0.01)
        y_f = clamp(ax_y + rf * st, y_rocker, y_belt - 0.01)

        # Perimeter point mapped monotonically around [z_lo..z_hi] x [y_rocker..y_belt]
        if i <= q1:
            u = i / q1
            zp, yp = z_lo, y_rocker + (y_belt - y_rocker) * u
        elif i <= q3:
            u = (i - q1) / (q3 - q1)
            zp, yp = z_lo + (z_hi - z_lo) * u, y_belt
        else:
            u = (i - q3) / (segs - q3)
            zp, yp = z_hi, y_belt - (y_belt - y_rocker) * u

        zm, ym = 0.5 * (z_f + zp), 0.5 * (y_f + yp)

        x_a = x_fn(y_a, z_a)
        x_f = x_fn(y_f, z_f)
        x_m = x_fn(ym, zm)
        x_p = x_fn(yp, zp)

        p_in.append(Vector((side * (x_a - 0.010), y_a, z_a)))
        p_well.append(Vector((side * (x_a - well_depth), y_a, z_a)))
        p_lip.append(Vector((side * (x_a + flare_out), y_a + 0.008 * max(0.0, st), z_a)))
        p_flr.append(Vector((side * x_f, y_f, z_f)))
        p_mid.append(Vector((side * (x_m + 0.010), ym, zm)))
        p_out.append(Vector((side * x_p, yp, zp)))

    # 1. Dark recessed wheel-well liner + inner backing tub (exact radial inward normals!)
    for i in range(segs):
        q = [p_well[i], p_well[i + 1], p_in[i + 1], p_in[i]]
        mid = sum(q, Vector()) * 0.25
        inward = Vector((0.0, ax_y - mid.y, ax_z - mid.z))
        b.sw(q, "plastic", inward)
    hub_center = Vector((side * (x_fn(ax_y, ax_z) - well_depth), ax_y, ax_z))
    for i in range(segs):
        b.sw([hub_center, p_well[i], p_well[i + 1]], "plastic", (side, 0, 0))

    # 2. Sculpted protruding arch cladding lip (exact radial inner bevel + outer face)
    for i in range(segs):
        q = [p_in[i], p_in[i + 1], p_lip[i + 1], p_lip[i]]
        mid = sum(q, Vector()) * 0.25
        inward = Vector((0.0, ax_y - mid.y, ax_z - mid.z))
        b.sw(q, flare_key, inward)
    b.loft_grid([p_lip, p_flr], flare_key, outward_dir=(side, 0, 0))

    # 3. Curved painted fender sheet metal (2 smooth contour rings to fender boundary)
    b.loft_grid([p_flr, p_mid, p_out], body_key, outward_dir=(side, 0, 0))


def add_brake_caliper(b, side, ax_z, ax_y, hub_x, wheel_r, key, front=True):
    """Sculpted multi-piston brake caliper mounted on Chassis_Body straddling the rotor,
    clearly visible through open alloy spokes and stationary while the wheel spins."""
    ang = math.radians(18.0 if front else 162.0)
    rc = wheel_r * 0.44
    cz = ax_z + rc * math.cos(ang)
    cy = ax_y + rc * math.sin(ang)
    cx = side * (hub_x + 0.005)
    # Curved caliper body + outer bridge + twin piston housing
    tilt = -18.0 if front else 18.0
    b.box((cx, cy, cz), (0.068, wheel_r * 0.34, wheel_r * 0.17), key, 0.014, rot("X", tilt))
    b.box((cx + side * 0.022, cy, cz), (0.026, wheel_r * 0.24, wheel_r * 0.11), key, 0.0, rot("X", tilt))


def make_wheel(name, radius, width, style, axle_pos, side):
    """Sculpted axle-centered 3D wheel (vertices centered on (0,0,0), mirrored cleanly by side)."""
    b = Mesh(name)
    r = radius
    w = width * 0.5
    s = side  # -1 = left (-X outward), +1 = right (+X outward)
    rim_r = r * (0.66 if style == "alloy_rivian" else (0.58 if style == "alloy_truck" else 0.56))

    # Helper to build lathe in +X outward frame then mirror X by side
    b.xf = Matrix.Diagonal((float(s), 1.0, 1.0, 1.0))

    # 1. Tire carcass (24 radial segs x 7 profile stations, exact outer radius == r)
    if style == "alloy_truck":
        tire_prof = [
            (-w * 0.90, rim_r),
            (-w * 1.03, rim_r + (r - rim_r) * 0.48),
            (-w * 0.96, r * 0.985),
            (-w * 0.58, r * 1.000),
            (w * 0.58,  r * 1.000),
            (w * 0.96,  r * 0.985),
            (w * 1.03,  rim_r + (r - rim_r) * 0.48),
            (w * 0.90,  rim_r),
        ]
    else:
        tire_prof = [
            (-w * 0.88, rim_r),
            (-w * 1.01, rim_r + (r - rim_r) * 0.52),
            (-w * 0.92, r * 0.988),
            (-w * 0.48, r * 1.000),
            (w * 0.48,  r * 1.000),
            (w * 0.92,  r * 0.988),
            (w * 1.01,  rim_r + (r - rim_r) * 0.52),
            (w * 0.88,  rim_r),
        ]
    b.lathe(tire_prof, 24, "tread")

    # 2. Rim barrel + outer machined rim lip
    rim_key = "steel" if style == "steel_commercial" else "dark_alloy"
    lip_key = "steel" if style == "steel_commercial" else "alloy"
    b.lathe([
        (-w * 0.86, rim_r),
        (-w * 0.86, rim_r * 0.86),
        (w * 0.72,  rim_r * 0.86),
        (w * 0.88,  rim_r * 0.94),
        (w * 0.90,  rim_r),
    ], 20, [rim_key, rim_key, lip_key, lip_key])

    # 3. Cross-drilled ventilated brake rotor disc inside the barrel
    rot_r = rim_r * 0.78
    b.lathe([
        (w * 0.08, rot_r * 0.34),
        (w * 0.08, rot_r),
        (w * 0.22, rot_r),
        (w * 0.22, rot_r * 0.34),
    ], 18, ["rotor", "rotor", "rotor"])

    # 4. Sculpted wheel face, 3D spokes & lug hardware
    if style == "alloy_rivian":
        # 21" Rivian Aero 5-twin-spoke machined Y-spokes + dark graphite aero inserts + yellow-accent center cap
        b.lathe([(w * 0.62, 0.0), (w * 0.84, rim_r * 0.25), (w * 0.74, rim_r * 0.28)], 14, ["dark_alloy", "alloy"])
        b.lathe([(w * 0.85, 0.0), (w * 0.87, rim_r * 0.13), (w * 0.84, rim_r * 0.15)], 12, ["caliper_yellow", "dark_alloy"])
        for k in range(5):
            ang = 2.0 * PI * k / 5.0
            # Twin sculpted Y-blades per spoke
            for da in (-0.17, 0.17):
                a = ang + da
                ca, sa = math.cos(a), math.sin(a)
                rm = rim_r * 0.57
                b.box((w * 0.78, rm * sa, rm * ca), (0.032, 0.032, rim_r * 0.64),
                      "alloy", 0.0, rot("X", -math.degrees(a)))
            # Recessed dark graphite aero vane insert between main spokes
            am = ang + PI / 5.0
            cm, sm = math.cos(am), math.sin(am)
            ri = rim_r * 0.62
            b.box((w * 0.68, ri * sm, ri * cm), (0.020, 0.068, rim_r * 0.52),
                  "dark_alloy", 0.0, rot("X", -math.degrees(am)))
            # Chrome lug nut
            b.box((w * 0.82, rim_r * 0.19 * math.sin(ang), rim_r * 0.19 * math.cos(ang)),
                  (0.028, 0.020, 0.020), "chrome")
    elif style == "alloy_truck":
        # F-150 muscular 6-spoke split-V machined truck alloy + deep dish + 6 chrome lug nuts
        b.lathe([(w * 0.54, 0.0), (w * 0.78, rim_r * 0.30), (w * 0.64, rim_r * 0.34)], 14, ["dark_alloy", "alloy"])
        b.lathe([(w * 0.79, 0.0), (w * 0.82, rim_r * 0.16), (w * 0.78, rim_r * 0.18)], 12, ["chrome", "alloy"])
        for k in range(6):
            ang = 2.0 * PI * k / 6.0
            ca, sa = math.cos(ang), math.sin(ang)
            rm = rim_r * 0.59
            # Main chunky machined spoke + recessed dark pocket rib
            b.box((w * 0.74, rm * sa, rm * ca), (0.044, 0.056, rim_r * 0.60),
                  "alloy", 0.0, rot("X", -math.degrees(ang)))
            b.box((w * 0.78, rm * sa, rm * ca), (0.018, 0.024, rim_r * 0.50),
                  "dark_alloy", 0.0, rot("X", -math.degrees(ang)))
            # Heavy chrome lug nut
            b.box((w * 0.78, rim_r * 0.22 * sa, rim_r * 0.22 * ca),
                  (0.032, 0.022, 0.022), "chrome")
    else:
        # Mercedes Sprinter heavy-duty commercial stamped steel wheel w/ ventilation cutouts & hub dome
        b.lathe([
            (w * 0.62, 0.0),
            (w * 0.84, rim_r * 0.28),
            (w * 0.76, rim_r * 0.44),
            (w * 0.64, rim_r * 0.68),
            (w * 0.84, rim_r * 0.88),
        ], 20, ["steel", "steel", "steel", "steel"])
        b.lathe([(w * 0.85, 0.0), (w * 0.88, rim_r * 0.17), (w * 0.84, rim_r * 0.20)], 12, ["plastic", "steel"])
        # 12 stamped dark ventilation holes around the dish
        for k in range(12):
            ang = 2.0 * PI * k / 12.0
            rv = rim_r * 0.65
            b.box((w * 0.68, rv * math.sin(ang), rv * math.cos(ang)),
                  (0.016, 0.028, 0.028), "plastic", 0.0, rot("X", -math.degrees(ang)))
        # 6 heavy lug bolts
        for k in range(6):
            ang = 2.0 * PI * k / 6.0
            b.box((w * 0.82, rim_r * 0.30 * math.sin(ang), rim_r * 0.30 * math.cos(ang)),
                  (0.030, 0.022, 0.022), "chrome")

    b.xf = Matrix.Identity(4)
    b.place_at(*axle_pos)
    return b


def add_sculpted_seat(b, x, y_base, z, width=0.48, back_h=0.58, yaw=0.0, key="cloth"):
    """Contoured automotive bucket seat with thigh bolsters, reclined lumbar bolsters & headrest."""
    b.xf = tr(x, y_base, z) @ rot("Y", yaw)
    # Pedestal rails
    for s in (-1, 1):
        b.box((s * (width * 0.34), 0.05, 0.0), (0.04, 0.10, 0.44), "plastic")
    # Contoured lower cushion + side thigh bolsters
    b.box((0.0, 0.14, -0.02), (width * 0.72, 0.11, 0.48), key, 0.025)
    for s in (-1, 1):
        b.box((s * (width * 0.40), 0.17, -0.02), (width * 0.22, 0.14, 0.48), key, 0.02)
    # Reclined backrest + lumbar side bolsters
    recline = rot("X", 13.0)
    b.box((0.0, 0.18 + back_h * 0.50, 0.22), (width * 0.70, back_h, 0.11), key, 0.025, recline)
    for s in (-1, 1):
        b.box((s * (width * 0.39), 0.18 + back_h * 0.46, 0.20), (width * 0.20, back_h * 0.88, 0.13), key, 0.0, recline)
    # Twin chrome headrest posts + contoured headrest
    top_y = 0.18 + back_h + 0.03
    top_z = 0.22 + back_h * 0.12
    for s in (-1, 1):
        b.box((s * 0.07, top_y + 0.02, top_z), (0.014, 0.08, 0.014), "chrome")
    b.box((0.0, top_y + 0.10, top_z + 0.01), (width * 0.52, 0.17, 0.10), key, 0.022, rot("X", 6.0))
    b.xf = Matrix.Identity(4)


def add_rear_bench(b, y_base, z, width=1.42, back_h=0.54, key="cloth"):
    """Contoured 60/40 rear bench seat with 3 headrests."""
    b.box((0.0, y_base + 0.13, z), (width, 0.13, 0.48), key, 0.025)
    b.box((0.0, y_base + 0.18 + back_h * 0.50, z + 0.22), (width, back_h, 0.12), key, 0.025, rot("X", 12.0))
    for hx in (-width * 0.33, 0.0, width * 0.33):
        b.box((hx, y_base + 0.18 + back_h + 0.10, z + 0.28), (0.24, 0.16, 0.09), key, 0.02)


def add_steering_wheel(b, center, r=0.178, tilt_deg=-22.0):
    """Tubular 3-spoke steering wheel, center boss, steering column & twin control stalks."""
    b.xf = tr(*center) @ rot("X", tilt_deg)
    b.tube(
        [(r * math.cos(2.0 * PI * k / 16), r * math.sin(2.0 * PI * k / 16), 0.0) for k in range(16)],
        0.018, "dash", 6, True,
    )
    b.lathe([(-0.04, 0.052), (0.020, 0.062), (0.026, 0.0)], 12, "dash", rot("Y", -90))
    for ang in (0.0, 180.0, 270.0):
        ca, sa = math.cos(math.radians(ang)), math.sin(math.radians(ang))
        b.box((0.095 * ca, 0.095 * sa, -0.006), (0.125, 0.028, 0.014), "alloy", 0.0, rot("Z", ang))
    # Steering column & wiper/signal stalks
    b.tube([(0.0, 0.0, -0.03), (0.0, 0.0, -0.24)], 0.034, "plastic", 8)
    for s in (-1, 1):
        b.box((s * 0.085, 0.02, -0.08), (0.11, 0.014, 0.014), "plastic", 0.0, rot("Z", s * 14.0))
    b.xf = Matrix.Identity(4)


def add_rearview_mirror(b, y_head, z_pos):
    """Windshield-mounted interior rearview mirror + twin sun visors."""
    b.box((0.0, y_head - 0.05, z_pos), (0.018, 0.09, 0.018), "plastic")
    b.box((0.0, y_head - 0.11, z_pos + 0.02), (0.24, 0.062, 0.028), "plastic", 0.008)
    b.box((0.0, y_head - 0.11, z_pos + 0.036), (0.22, 0.052, 0.004), "chrome")
    for s in (-1, 1):
        b.box((s * 0.44, y_head - 0.03, z_pos + 0.04), (0.36, 0.024, 0.14), "cloth", 0.0, rot("X", 14.0))


def add_wiper_pair(b, y_cowl, z_cowl, span_x, slope_deg=34.0):
    """Twin sculpted front windshield wiper arms & rubber blades resting on cowl/glass."""
    for px in (-span_x * 0.52, span_x * 0.06):
        b.xf = tr(px, y_cowl, z_cowl) @ rot("X", -slope_deg)
        b.box((0.0, 0.012, 0.0), (0.032, 0.024, 0.032), "plastic")
        b.box((0.20, 0.020, 0.02), (0.42, 0.012, 0.016), "plastic", 0.0, rot("Z", 8.0))
        b.box((0.36, 0.044, 0.032), (0.50, 0.016, 0.012), "gloss_black", 0.0, rot("Z", 6.0))
        b.xf = Matrix.Identity(4)


def make_airbag_driver():
    b = Mesh("Airbag_Driver")
    rx, ry, rz = 0.22, 0.22, 0.14
    nu, nv = 14, 8
    P = []
    for j in range(nv + 1):
        v = PI * j / nv
        row = []
        for i in range(nu):
            u = 2.0 * PI * i / nu
            sq = math.sin(v) ** 0.7
            k = 1.0 + 0.045 * math.sin(3 * u) * math.sin(v) + 0.06 * abs(math.sin(5 * u)) * math.sin(v) ** 2
            row.append(Vector((
                rx * sq * math.cos(u) * k,
                ry * sq * math.sin(u) * k,
                rz * math.cos(v) * (1.0 - 0.14 * sq * max(0.0, math.cos(v))),
            )))
        P.append(row)
    for j in range(nv):
        for i in range(nu):
            k = (i + 1) % nu
            q = [P[j][i], P[j][k], P[j + 1][k], P[j + 1][i]]
            if j == 0:
                q = q[1:]
            elif j == nv - 1:
                q = q[:3]
            b.sw(q, "nylon", sum(q, Vector()) / 4.0 or Vector((0, 0, 1)))
    b.decal([(-0.08, 0.06, rz), (0.08, 0.06, rz), (0.08, -0.06, rz), (-0.08, -0.06, rz)], "srs", (0, 0, 1))
    return b


def make_airbag_passenger():
    b = Mesh("Airbag_Passenger")
    rx, ry, rz = 0.28, 0.22, 0.20
    nu, nv = 14, 8
    P = []
    for j in range(nv + 1):
        v = PI * j / nv
        row = []
        for i in range(nu):
            u = 2.0 * PI * i / nu
            sq = math.sin(v) ** 0.7
            k = 1.0 + 0.05 * math.sin(4 * u) * math.sin(v)
            row.append(Vector((
                rx * sq * math.cos(u) * k,
                ry * sq * math.sin(u) * k,
                rz * math.cos(v) * (1.0 - 0.12 * sq * max(0.0, math.cos(v))),
            )))
        P.append(row)
    for j in range(nv):
        for i in range(nu):
            k = (i + 1) % nu
            q = [P[j][i], P[j][k], P[j + 1][k], P[j + 1][i]]
            if j == 0:
                q = q[1:]
            elif j == nv - 1:
                q = q[:3]
            b.sw(q, "nylon", sum(q, Vector()) / 4.0 or Vector((0, 0, 1)))
    b.decal([(-0.12, 0.06, rz), (0.12, 0.06, rz), (0.12, -0.06, rz), (-0.12, -0.06, rz)], "srs", (0, 0, 1))
    return b


def make_airbag_curtain(length):
    b = Mesh("Airbag_Curtain")
    for side in (-1, 1):
        nu, nv = 16, 4
        for j in range(nv):
            for i in range(nu):
                u0, u1 = i / nu, (i + 1) / nu
                v0, v1 = j / nv, (j + 1) / nv
                z0 = length * 0.5 - length * u0
                z1 = length * 0.5 - length * u1
                y0 = 0.12 * math.sin(PI * v0)
                y1 = 0.12 * math.sin(PI * v1)
                bulge0 = 0.05 * math.sin(PI * v0)
                bulge1 = 0.05 * math.sin(PI * v1)
                q = [
                    (side * (0.02 + bulge0), y0, z0),
                    (side * (0.02 + bulge0), y0, z1),
                    (side * (0.02 + bulge1), y1, z1),
                    (side * (0.02 + bulge1), y1, z0),
                ]
                b.sw(q, "nylon", (side, 0, 0))
    b.decal([(-0.08, 0.02, 0.08), (0.08, 0.02, 0.08), (0.08, -0.02, 0.08), (-0.08, -0.02, 0.08)], "srs", (0, 1, 0))
    return b


# =============================================================================
# VEHICLE 1: RIVIAN R1S (2024 ELECTRIC SUV) — 5.10 x 2.02 x 1.87 m
# =============================================================================

def rivian_r1s():
    L, W, H = 5.10, 2.02, 1.87
    wheel_r = 0.415
    ax_f, ax_r = -1.56, 1.50
    track_x = 0.875
    y_rocker, y_belt, y_roof = 0.31, 1.17, 1.84

    def r1s_x(y, z):
        """Smooth slab-free Rivian R1S tumblehome + rounded nose/tail planform."""
        # Vertical cross-section: subtle rocker tuck -> muscular body swell -> greenhouse tumblehome
        if y <= y_belt:
            t = clamp((y - y_rocker) / (y_belt - y_rocker), 0.0, 1.0)
            w_v = 0.945 + 0.065 * math.sin(t * PI * 0.82) + 0.015 * t
        else:
            t = clamp((y - y_belt) / (y_roof - y_belt), 0.0, 1.0)
            w_v = 0.960 - 0.175 * (t ** 1.15)
        # Longitudinal corner rounding at nose & tail (eliminates boxy corners)
        if z < -2.02:
            tn = clamp((-2.02 - z) / 0.48, 0.0, 1.0)
            w_v *= (1.0 - 0.16 * (tn ** 2.0))
        elif z > 2.04:
            tr_ = clamp((z - 2.04) / 0.46, 0.0, 1.0)
            w_v *= (1.0 - 0.14 * (tr_ ** 2.0))
        # Subtle muscular rear fender haunch swell
        haunch = 0.016 * math.exp(-((z - ax_r) / 0.58) ** 2) * smoothstep(0.65, 1.15, y) * (1.0 - smoothstep(1.15, 1.40, y))
        return w_v + haunch

    parts = []

    # ---------- Chassis_Body -------------------------------------------------
    b = Mesh("Chassis_Body")

    # 1. Carved sculpted front fenders & rear quarter panels with recessed wheel wells
    for s in (-1, 1):
        # Front fender (-2.42 .. -0.98) around ax_f=-1.56
        add_wheel_arch_panel(
            b, s, ax_f, wheel_r, -2.42, -0.98, y_rocker, y_belt, r1s_x,
            arch_r=0.468, flare_w=0.056, flare_out=0.024, well_depth=0.36, segs=16,
            flare_key="plastic", body_key="paint", trapezoidal=True,
        )
        # Rear quarter panel (+1.02 .. +2.42) around ax_r=+1.50
        add_wheel_arch_panel(
            b, s, ax_r, wheel_r, 1.02, 2.42, y_rocker, y_belt + 0.02, r1s_x,
            arch_r=0.468, flare_w=0.056, flare_out=0.024, well_depth=0.36, segs=16,
            flare_key="plastic", body_key="paint", trapezoidal=True,
        )
        # Lower matte-black rocker cladding + door sill beam between arches (-0.98 .. +1.02)
        rock_rows = []
        for y in (y_rocker, y_rocker + 0.09, y_rocker + 0.16):
            row = []
            for k in range(7):
                zk = -0.98 + 2.00 * k / 6.0
                row.append(Vector((s * (r1s_x(y, zk) + 0.012), y, zk)))
            rock_rows.append(row)
        b.loft_grid(rock_rows, "plastic", outward_dir=(s, 0, 0))
        # Structural inner door sill step & rocker return
        b.box((s * 0.84, y_rocker + 0.06, 0.02), (0.16, 0.10, 2.02), "primer")

        # --- Greenhouse Pillars (TRUE OPEN WINDOW APERTURES!) ---
        # A-pillar (sleek painted + gloss-black trim sweeping back from cowl to roof)
        ap_rows = []
        for t in (0.0, 0.33, 0.67, 1.0):
            za = -0.98 + 0.64 * t
            ya = y_belt + (y_roof - y_belt) * t
            xa = r1s_x(ya, za)
            ap_rows.append([
                Vector((s * xa, ya, za - 0.05)),
                Vector((s * xa, ya, za + 0.05)),
                Vector((s * (xa - 0.07), ya - 0.02, za + 0.05)),
                Vector((s * (xa - 0.07), ya - 0.02, za - 0.05)),
            ])
        for k in range(3):
            b.loft_grid([[ap_rows[r][k], ap_rows[r][k + 1]] for r in range(4)], "paint", outward_dir=(s, 0.2, -0.3))
        # B-pillar (piano gloss-black upright between front & rear doors)
        bp_rows = []
        for t in (0.0, 0.5, 1.0):
            yb = y_belt + (y_roof - y_belt) * t
            xb = r1s_x(yb, 0.04) - 0.008
            bp_rows.append([Vector((s * xb, yb, 0.00)), Vector((s * xb, yb, 0.08))])
        b.loft_grid(bp_rows, "gloss_black", outward_dir=(s, 0, 0))
        # C-pillar (gloss-black upright behind rear door)
        cp_rows = []
        for t in (0.0, 0.5, 1.0):
            yc = y_belt + (y_roof - y_belt) * t
            xc = r1s_x(yc, 1.03) - 0.008
            cp_rows.append([Vector((s * xc, yc, 0.99)), Vector((s * xc, yc, 1.08))])
        b.loft_grid(cp_rows, "gloss_black", outward_dir=(s, 0, 0))
        # Floating blacked-out D-pillar (iconic Rivian R1S signature!)
        dp_rows = []
        for t in (0.0, 0.35, 0.70, 1.0):
            yd = (y_belt + 0.02) + (y_roof - 0.02 - (y_belt + 0.02)) * t
            z_front = 2.04 + 0.14 * t
            z_back = 2.40 - 0.06 * t
            dp_rows.append([
                Vector((s * r1s_x(yd, z_front), yd, z_front)),
                Vector((s * r1s_x(yd, z_back), yd, z_back)),
            ])
        b.loft_grid(dp_rows, "gloss_black", outward_dir=(s, 0.1, 0.2))
        # Rear quarter cargo glass (transparent tinted Car_Glass between C & D pillars!)
        qg_rows = []
        for t in (0.0, 0.5, 1.0):
            yg = (y_belt + 0.03) + (y_roof - 0.05 - (y_belt + 0.03)) * t
            z0 = 1.08
            z1 = 2.04 + 0.13 * t
            qg_rows.append([
                Vector((s * (r1s_x(yg, z0) - 0.015), yg, z0)),
                Vector((s * (r1s_x(yg, (z0 + z1) * 0.5) - 0.015), yg, (z0 + z1) * 0.5)),
                Vector((s * (r1s_x(yg, z1) - 0.015), yg, z1)),
            ])
        b.loft_grid(qg_rows, "glass", outward_dir=(s, 0, 0), mat="Car_Glass")

        # Iconic Rivian chrome/bright-silver roofline hockey-stick accent molding!
        hc_pts = [
            (s * (r1s_x(y_belt + 0.05, -0.96) + 0.006), y_belt + 0.05, -0.96),
            (s * (r1s_x(y_roof - 0.01, -0.34) + 0.006), y_roof - 0.01, -0.34),
            (s * (r1s_x(y_roof, 0.50) + 0.006),         y_roof,         0.50),
            (s * (r1s_x(y_roof - 0.01, 1.50) + 0.006),  y_roof - 0.01,  1.50),
            (s * (r1s_x(y_roof - 0.03, 2.24) + 0.006),  y_roof - 0.03,  2.24),
            (s * (r1s_x(y_belt + 0.04, 2.40) + 0.006),  y_belt + 0.04,  2.40),
        ]
        b.tube(hc_pts, 0.016, "chrome", 6)

        # Roof side rails (cantrail painted strip + low-profile black rack rail)
        rail_rows = []
        for k in range(8):
            zk = -0.34 + 2.66 * k / 7.0
            yk = y_roof - 0.02 * ((zk - 0.6) / 1.8) ** 2
            xk = r1s_x(yk, zk)
            rail_rows.append([Vector((s * xk, yk - 0.05, zk)), Vector((s * (xk - 0.06), yk + 0.01, zk))])
        b.loft_grid(rail_rows, "paint", outward_dir=(s * 0.5, 0.85, 0))
        b.box((s * 0.66, y_roof + 0.035, 0.92), (0.045, 0.038, 2.25), "gloss_black", 0.01)

        # Iconic bright Compass Yellow Rivian brake calipers (front & rear!)
        add_brake_caliper(b, s, ax_f, wheel_r, track_x, wheel_r, "caliper_yellow", front=True)
        add_brake_caliper(b, s, ax_r, wheel_r, track_x, wheel_r, "caliper_yellow", front=False)

    # 2. Curved Roof Crown + Panoramic Glass Sunroof + Shark-Fin Antenna
    roof_rows = []
    for k in range(8):
        zk = -0.34 + 2.68 * k / 7.0
        yc = y_roof + 0.032 - 0.024 * ((zk - 0.65) / 1.85) ** 2
        row = []
        for i in range(7):
            u = -1.0 + 2.0 * i / 6.0
            xw = r1s_x(y_roof, zk) - 0.05
            row.append(Vector((u * xw, yc - 0.032 * (u * u), zk)))
        roof_rows.append(row)
    b.loft_grid(roof_rows, "paint", outward_dir=(0, 1, 0))
    # Panoramic tinted roof glass inset slightly proud on crown
    b.loft_grid([
        [Vector((-0.56, y_roof + 0.026, -0.10)), Vector((0.0, y_roof + 0.036, -0.10)), Vector((0.56, y_roof + 0.026, -0.10))],
        [Vector((-0.56, y_roof + 0.028, 0.90)),  Vector((0.0, y_roof + 0.038, 0.90)),  Vector((0.56, y_roof + 0.028, 0.90))],
        [Vector((-0.56, y_roof + 0.018, 1.86)),  Vector((0.0, y_roof + 0.028, 1.86)),  Vector((0.56, y_roof + 0.018, 1.86))],
    ], "glass", outward_dir=(0, 1, 0), mat="Car_Glass")
    b.box((0.0, y_roof + 0.045, 2.08), (0.048, 0.068, 0.17), "gloss_black", 0.012, rot("X", 22.0))

    # 3. Sculpted Rounded Rivian Front Nose + Iconic Full-Width LED Lightbar + Twin Stadium-Oval Headlights!
    nose_rows = []
    for j in range(6):
        t = j / 5.0
        yn = y_rocker + 0.14 + (y_belt - 0.02 - (y_rocker + 0.14)) * t
        row = []
        for i in range(9):
            u = -1.0 + 2.0 * i / 8.0
            xw = r1s_x(yn, -2.42)
            # Smooth rounded horizontal wrap + slight nose tuck at bottom and hood lip
            zn = -2.48 + 0.11 * (u * u) + 0.04 * ((t - 0.55) ** 2)
            row.append(Vector((u * xw, yn, zn)))
        nose_rows.append(row)
    b.loft_grid(nose_rows, "paint", outward_dir=(0, 0, -1))

    # Recessed gloss-black full-width lightbar channel + glowing white LED lightbar
    lb_y = 0.92
    lb_rows_bg, lb_rows_led = [], []
    for dy_l in (-0.048, 0.048):
        row = []
        for i in range(9):
            u = -1.0 + 2.0 * i / 8.0
            x = u * 0.88
            z = -2.495 + 0.10 * (u * u)
            row.append(Vector((x, lb_y + dy_l, z)))
        lb_rows_bg.append(row)
    b.loft_grid(lb_rows_bg, "gloss_black", outward_dir=(0, 0, -1))
    for dy_l in (-0.026, 0.026):
        row = []
        for i in range(9):
            u = -1.0 + 2.0 * i / 8.0
            x = u * 0.85
            z = -2.502 + 0.10 * (u * u)
            row.append(Vector((x, lb_y + dy_l, z)))
        lb_rows_led.append(row)
    b.loft_grid(lb_rows_led, "headlight", outward_dir=(0, 0, -1), mat="Headlight_Glass")

    # Twin Iconic Rivian Vertical Stadium-Oval Projector Headlights!
    for s in (-1, 1):
        hx = s * 0.67
        hz = -2.458
        # Build true 14-segment 3D stadium capsule bezel + white DRL oval + twin projector lenses
        n_st = 14
        ring_outer, ring_inner, ring_led = [], [], []
        for k in range(n_st + 1):
            a = 2.0 * PI * k / n_st
            ca, sa = math.cos(a), math.sin(a)
            # Stadium height 0.34m, width 0.13m
            dy_s = 0.095 * (1.0 if sa >= 0 else -1.0) + 0.068 * sa
            dx_s = 0.066 * ca
            dz_wrap = 0.045 * ((hx + dx_s) / 0.85) ** 2 - 0.045 * (hx / 0.85) ** 2
            ring_outer.append(Vector((hx + dx_s, lb_y + dy_s, hz + dz_wrap + 0.022)))
            ring_inner.append(Vector((hx + dx_s * 0.84, lb_y + dy_s * 0.88, hz + dz_wrap - 0.012)))
            ring_led.append(Vector((hx + dx_s * 0.72, lb_y + dy_s * 0.78, hz + dz_wrap - 0.016)))
        b.loft_grid([ring_outer, ring_inner], "gloss_black", outward_dir=(s * 0.2, 0, -1))
        b.loft_grid([ring_inner, ring_led], "headlight", outward_dir=(0, 0, -1), mat="Headlight_Glass")
        # Dark optical backing inside stadium + twin stacked LED projector globes
        b.box((hx, lb_y, hz + 0.004), (0.088, 0.24, 0.026), "gloss_black")
        for py in (lb_y + 0.062, lb_y - 0.062):
            b.lathe(
                [(0.0, 0.0), (0.014, 0.036), (0.022, 0.024), (0.025, 0.0)],
                10, ["chrome", "headlight", "headlight"],
                tr(hx, py, hz - 0.010) @ rot("Y", 90),
                mats=["Car_Body_Parts", "Headlight_Glass", "Headlight_Glass"],
            )
        # Side amber marker on front fender corner
        b.box((s * 0.945, 0.64, -2.26), (0.018, 0.036, 0.11), "amber")

    # Rivian Compass Diamond emblem on upper nose center
    b.decal([
        (-0.065, 1.07, -2.478), (0.065, 1.07, -2.478),
        (0.065, 1.15, -2.468), (-0.065, 1.15, -2.468),
    ], "logo_r", (0, 0.15, -1))

    # Cowl grille + twin windshield wipers
    b.box((0.0, y_belt - 0.01, -1.00), (1.76, 0.04, 0.12), "plastic")
    add_wiper_pair(b, y_belt + 0.02, -0.96, 1.56, slope_deg=38.0)

    # 4. Rear Quarter Corner Wrap + Iconic Full-Width Rear Red LED Lightbar End Caps
    for s in (-1, 1):
        # Corner pillar behind liftgate edge (x = 0.80..0.92)
        b.box((s * 0.85, 0.84, 2.41), (0.14, 0.72, 0.10), "paint", 0.02)
        # Wrap-around rear red taillight corner blades
        b.box((s * 0.84, 1.16, 2.465), (0.16, 0.088, 0.048), "gloss_black", 0.008)
        b.box((s * 0.84, 1.16, 2.482), (0.15, 0.056, 0.022), "taillight", 0.0, mat="Taillight_Glass")

    # Flat underbody EV battery skid pan (keeps bottom sealed, well above ground)
    b.sw([
        (-0.88, y_rocker - 0.01, -2.18), (0.88, y_rocker - 0.01, -2.18),
        (0.88, y_rocker - 0.01, 2.18), (-0.88, y_rocker - 0.01, 2.18),
    ], "plastic", (0, -1, 0))
    parts.append(b)

    # ---------- Interior_Cabin (Visible Through Transparent Tinted Glass!) ---
    b = Mesh("Interior_Cabin")
    y_fl = y_rocker + 0.14
    b.sw([(-0.84, y_fl, -0.90), (0.84, y_fl, -0.90), (0.84, y_fl, 2.24), (-0.84, y_fl, 2.24)], "carpet", (0, 1, 0))
    # Layered Rivian dashboard: dark upper cowl + signature Natural Ash wood trim bar + lower console
    dash_rows = []
    for k in range(7):
        u = -1.0 + 2.0 * k / 6.0
        xd = u * 0.82
        zc = -0.92 + 0.06 * (u * u)
        dash_rows.append([
            Vector((xd, y_fl + 0.36, zc + 0.24)),
            Vector((xd, y_fl + 0.62, zc + 0.22)),
            Vector((xd, y_fl + 0.68, zc + 0.04)),
            Vector((xd, y_fl + 0.64, zc - 0.06)),
        ])
    b.loft_grid(dash_rows, "dash", outward_dir=(0, 0.5, 1))
    # Natural Ash wood horizontal dashboard inlay
    b.box((0.0, y_fl + 0.54, -0.68), (1.56, 0.085, 0.06), "wood", 0.01)
    # Floating 15.6" landscape central touchscreen + driver digital display
    b.box((0.02, y_fl + 0.60, -0.62), (0.44, 0.23, 0.022), "gloss_black", 0.006)
    b.decal([
        (-0.18, y_fl + 0.50, -0.608), (0.22, y_fl + 0.50, -0.608),
        (0.22, y_fl + 0.70, -0.608), (-0.18, y_fl + 0.70, -0.608),
    ], "screen", (0, 0, 1))
    b.box((-0.48, y_fl + 0.62, -0.65), (0.34, 0.14, 0.02), "gloss_black")
    b.decal([
        (-0.63, y_fl + 0.56, -0.638), (-0.33, y_fl + 0.56, -0.638),
        (-0.33, y_fl + 0.68, -0.638), (-0.63, y_fl + 0.68, -0.638),
    ], "cluster", (0, 0, 1))
    # Steering wheel + column (driver on left = -X)
    add_steering_wheel(b, (-0.48, y_fl + 0.58, -0.48), r=0.175, tilt_deg=-22.0)
    # Rearview mirror + visors
    add_rearview_mirror(b, y_roof - 0.04, -0.42)
    # Center console w/ wireless charging pad & armrest
    b.box((0.0, y_fl + 0.28, -0.14), (0.28, 0.34, 0.94), "dash", 0.02)
    b.box((0.0, y_fl + 0.46, 0.06), (0.26, 0.06, 0.42), "cloth", 0.015)
    # Row 1 contoured front captain seats
    add_sculpted_seat(b, -0.46, y_fl, -0.10, width=0.50, back_h=0.58, yaw=0.0)
    add_sculpted_seat(b, 0.46, y_fl, -0.10, width=0.50, back_h=0.58, yaw=0.0)
    # Row 2 contoured 60/40 SUV bench + Row 3 rear headrests visible through cargo glass
    add_rear_bench(b, y_fl, 0.78, width=1.42, back_h=0.54)
    add_rear_bench(b, y_fl + 0.04, 1.56, width=1.24, back_h=0.46)
    parts.append(b)

    # ---------- Engine_Bay (EV Frunk + Dual-Motor Drive Unit + HV Bus) -------
    b = Mesh("Engine_Bay")
    w2, fz0, fz1, y0, y1 = 0.78, -2.32, -1.08, y_rocker + 0.24, y_belt - 0.08
    # Molded frunk tub walls & floor
    for s in (-1, 1):
        b.sw([(s * w2, y0, fz0), (s * w2, y0, fz1), (s * w2, y1, fz1), (s * w2, y1, fz0)], "plastic", (-s, 0, 0))
    b.sw([(-w2, y0, fz0), (w2, y0, fz0), (w2, y0, fz1), (-w2, y0, fz1)], "plastic", (0, 1, 0))
    b.sw([(-w2, y0, fz1), (w2, y0, fz1), (w2, y1, fz1), (-w2, y1, fz1)], "plastic", (0, 0, -1))
    # Dual-motor inverter housing + cooling fins + orange HV busbar
    b.box((0.0, y0 + 0.12, -1.62), (0.74, 0.18, 0.42), "alloy", 0.02)
    b.box((0.0, y0 + 0.24, -1.24), (0.58, 0.09, 0.12), "plastic", 0.01)
    b.decal([(-0.24, y0 + 0.29, -1.19), (0.24, y0 + 0.29, -1.19),
             (0.24, y0 + 0.29, -1.29), (-0.24, y0 + 0.29, -1.29)], "hvbus", (0, 1, 0))
    # Front heat-pump radiator & coolant expansion bottles
    b.box((0.0, y0 + 0.22, fz0 + 0.06), (1.06, 0.30, 0.045), "radiator")
    for s in (-1, 1):
        b.box((s * 0.44, y0 + 0.26, -1.86), (0.22, 0.16, 0.24), "plastic", 0.015)
        b.lathe([(0.0, 0.0), (0.0, 0.065), (0.14, 0.065), (0.15, 0.0)], 10, "chrome",
                tr(s * 0.56, y0 + 0.20, -1.34) @ rot("Z", 90))
    parts.append(b)

    # ---------- Bumper_Front -------------------------------------------------
    b = Mesh("Bumper_Front")
    # Curved wrap-around matte-black lower bumper fascia w/ solid top & bottom returns
    bf_rows = []
    for y, z_off in (
        (y_rocker - 0.01, 0.14),
        (y_rocker - 0.01, 0.03),
        (y_rocker + 0.11, 0.00),
        (y_rocker + 0.24, 0.00),
        (y_rocker + 0.24, 0.12),
    ):
        row = []
        for i in range(9):
            u = -1.0 + 2.0 * i / 8.0
            x = u * 0.94
            z = -2.54 + 0.16 * (u * u) + z_off
            row.append(Vector((x, y, z)))
        bf_rows.append(row)
    b.loft_grid(bf_rows[:2], "plastic", outward_dir=(0, -1, 0))
    b.loft_grid(bf_rows[1:4], "plastic", outward_dir=(0, 0, -1))
    b.loft_grid(bf_rows[3:], "plastic", outward_dir=(0, 1, 0))
    # Brushed-silver front skid plate + horizontal aero air-dam intake
    b.box((0.0, y_rocker + 0.06, -2.52), (0.98, 0.12, 0.06), "alloy", 0.015, rot("X", 16.0))
    b.box((0.0, y_rocker + 0.18, -2.52), (1.10, 0.08, 0.04), "grille")
    # Twin iconic exposed Rivian front recovery tow hooks + LED fog lamps
    for s in (-1, 1):
        b.tube([(s * 0.34, y_rocker + 0.17, -2.48), (s * 0.34, y_rocker + 0.17, -2.565),
                (s * 0.40, y_rocker + 0.17, -2.565), (s * 0.40, y_rocker + 0.17, -2.48)], 0.018, "dark_alloy", 6)
        b.box((s * 0.68, y_rocker + 0.16, -2.465), (0.14, 0.055, 0.04), "gloss_black", 0.0, rot("Y", -s * 16.0))
        b.box((s * 0.68, y_rocker + 0.16, -2.482), (0.11, 0.034, 0.012), "lens", 0.0, rot("Y", -s * 16.0), mat="Headlight_Glass")
    # Front Oregon license plate
    b.decal([
        (0.155, y_rocker + 0.10, -2.552), (-0.155, y_rocker + 0.10, -2.552),
        (-0.155, y_rocker + 0.24, -2.552), (0.155, y_rocker + 0.24, -2.552),
    ], "plate", (0, 0, -1))
    parts.append(b)

    # ---------- Bumper_Rear --------------------------------------------------
    b = Mesh("Bumper_Rear")
    br_rows = []
    for y, z_off in (
        (y_rocker + 0.02, -0.14),
        (y_rocker + 0.02, -0.025),
        (y_rocker + 0.14, 0.00),
        (y_rocker + 0.28, 0.00),
        (y_rocker + 0.28, -0.12),
    ):
        row = []
        for i in range(9):
            u = -1.0 + 2.0 * i / 8.0
            x = u * 0.94
            z = 2.54 - 0.14 * (u * u) + z_off
            row.append(Vector((x, y, z)))
        br_rows.append(row)
    b.loft_grid(br_rows[:2], "plastic", outward_dir=(0, -1, 0))
    b.loft_grid(br_rows[1:4], "plastic", outward_dir=(0, 0, 1))
    b.loft_grid(br_rows[3:], "plastic", outward_dir=(0, 1, 0))
    # Brushed-silver rear diffuser/skid plate + hitch cover + red rear reflectors
    b.box((0.0, y_rocker + 0.09, 2.525), (1.02, 0.12, 0.05), "alloy", 0.012, rot("X", -14.0))
    b.box((0.0, y_rocker + 0.05, 2.545), (0.14, 0.08, 0.07), "dark_alloy")
    for s in (-1, 1):
        b.box((s * 0.68, y_rocker + 0.20, 2.475), (0.18, 0.038, 0.022), "taillight", 0.0, rot("Y", s * 14.0), mat="Taillight_Glass")
    parts.append(b)

    # ---------- Hood (Curved Clamshell Power-Dome Hood) ----------------------
    b = Mesh("Hood")
    hood_rows = []
    for j in range(7):
        tj = j / 6.0
        zh = -2.44 + 1.46 * tj
        row = []
        for i in range(9):
            u = -1.0 + 2.0 * i / 8.0
            xw = r1s_x(y_belt, zh) - 0.03
            crown = 0.038 * (1.0 - u * u) * math.sin(tj * PI * 0.85)
            crease = 0.014 * math.exp(-((abs(u) - 0.56) / 0.12) ** 2) * (1.0 - 0.3 * tj)
            slope = -0.055 * ((1.0 - tj) ** 1.6)
            yh = y_belt + 0.01 + slope + crown + crease
            row.append(Vector((u * xw, yh, zh)))
        hood_rows.append(row)
    b.loft_grid(hood_rows, "paint", outward_dir=(0, 1, 0))
    # Underside stamped aluminum inner skin
    b.sw([(-0.84, y_belt - 0.03, -2.34), (0.84, y_belt - 0.03, -2.34),
          (0.84, y_belt - 0.01, -1.02), (-0.84, y_belt - 0.01, -1.02)], "primer", (0, -1, 0))
    b.set_origin(0.0, y_belt, -0.98)
    parts.append(b)

    # ---------- Trunk_Tailgate (Sculpted R1S Split Liftgate + Full-Width LED Bar)
    b = Mesh("Trunk_Tailgate")
    # Lower painted tailgate panel (y = 0.58 .. 1.24)
    tg_rows = []
    for j in range(5):
        tj = j / 4.0
        yt = 0.58 + 0.66 * tj
        row = []
        for i in range(7):
            u = -1.0 + 2.0 * i / 6.0
            x = u * 0.80
            z = 2.495 - 0.055 * (u * u) - 0.035 * tj
            row.append(Vector((x, yt, z)))
        tg_rows.append(row)
    b.loft_grid(tg_rows, "paint", outward_dir=(0, 0, 1))
    # Iconic full-width rear red LED lightbar across liftgate!
    b.box((0.0, 1.16, 2.475), (1.58, 0.088, 0.044), "gloss_black", 0.008)
    b.box((0.0, 1.16, 2.494), (1.54, 0.054, 0.018), "taillight", 0.0, mat="Taillight_Glass")
    # Recessed Oregon license plate + Rivian chrome lettering bar
    b.box((0.0, 0.84, 2.488), (0.36, 0.18, 0.022), "plastic")
    b.decal([
        (-0.155, 0.76, 2.502), (0.155, 0.76, 2.502),
        (0.155, 0.91, 2.502), (-0.155, 0.91, 2.502),
    ], "plate", (0, 0, 1))
    b.box((0.0, 1.04, 2.482), (0.48, 0.032, 0.012), "chrome")
    # Upper liftgate tinted glass window (transparent Car_Glass!)
    rg_rows = []
    for j in range(4):
        tj = j / 3.0
        yg = 1.24 + (y_roof - 0.08 - 1.24) * tj
        zg = 2.46 - 0.13 * tj
        row = []
        for i in range(7):
            u = -1.0 + 2.0 * i / 6.0
            row.append(Vector((u * (0.76 - 0.06 * tj), yg, zg - 0.035 * (u * u))))
        rg_rows.append(row)
    b.loft_grid(rg_rows, "glass", outward_dir=(0, 0.2, 1), mat="Car_Glass")
    # Sculpted rear roof spoiler overhang + high-mount 3rd brake light + rear wiper
    b.box((0.0, y_roof - 0.02, 2.39), (1.46, 0.075, 0.22), "paint", 0.02)
    b.box((0.0, y_roof - 0.01, 2.495), (0.36, 0.024, 0.016), "taillight", 0.0, mat="Taillight_Glass")
    b.box((0.12, 1.29, 2.465), (0.32, 0.020, 0.020), "gloss_black", 0.0, rot("Z", 8.0))
    b.set_origin(0.0, y_roof - 0.02, 2.34)
    parts.append(b)

    # ---------- Doors (Sculpted Curvature + Flush Retractable Handles + Aero Mirrors)
    for name, s, rear in [("Door_FL", -1, False), ("Door_FR", 1, False),
                          ("Door_RL", -1, True), ("Door_RR", 1, True)]:
        parts.append(_rivian_door(name, s, rear, y_rocker, y_belt, y_roof, r1s_x))

    # ---------- Windshield (Curved Raked Automotive Glass) -------------------
    b = Mesh("Windshield")
    ws_rows = []
    for j in range(6):
        tj = j / 5.0
        yw = y_belt + 0.01 + (y_roof - 0.01 - (y_belt + 0.01)) * tj
        zw = -0.98 + 0.64 * tj
        xw = r1s_x(yw, zw) - 0.04
        row = []
        for i in range(9):
            u = -1.0 + 2.0 * i / 8.0
            bulge = 0.055 * (1.0 - u * u) * (1.0 - 0.35 * tj)
            row.append(Vector((u * xw, yw, zw - bulge)))
        ws_rows.append(row)
    b.loft_grid(ws_rows, "glass", outward_dir=(0, 0.5, -1), mat="Car_Glass")
    parts.append(b)

    # ---------- Wheels (21" Rivian Aero Alloys, Properly Side-Mirrored!) -----
    for nm, ax, s in [
        ("Wheel_FL", (-track_x, wheel_r, ax_f), -1),
        ("Wheel_FR", (track_x,  wheel_r, ax_f),  1),
        ("Wheel_RL", (-track_x, wheel_r, ax_r), -1),
        ("Wheel_RR", (track_x,  wheel_r, ax_r),  1),
    ]:
        parts.append(make_wheel(nm, wheel_r, 0.27, "alloy_rivian", ax, s))

    # ---------- Airbags ------------------------------------------------------
    drv = make_airbag_driver()
    drv.place_at(-0.48, y_rocker + 0.72, -0.42)
    parts.append(drv)
    pas = make_airbag_passenger()
    pas.place_at(0.48, y_rocker + 0.76, -0.46)
    parts.append(pas)
    cur = make_airbag_curtain(3.2)
    cur.place_at(0.0, y_roof - 0.14, 0.40)
    parts.append(cur)

    return parts


def _rivian_door(name, side, rear, y_rocker, y_belt, y_roof, x_fn):
    b = Mesh(name)
    z0, z1 = (0.06, 1.00) if rear else (-0.96, 0.02)
    y_bot = y_rocker + 0.16

    # Sculpted curved outer door skin (5 vertical stations x 5 Z stations)
    skin_rows = []
    for j in range(5):
        tj = j / 4.0
        yd = y_bot + (y_belt - y_bot) * tj
        # Subtle lower door undercut sculpting
        undercut = -0.016 * math.exp(-((tj - 0.22) / 0.14) ** 2)
        row = []
        for i in range(5):
            zd = z0 + (z1 - z0) * i / 4.0
            row.append(Vector((side * (x_fn(yd, zd) + undercut), yd, zd)))
        skin_rows.append(row)
    b.loft_grid(skin_rows, "paint", outward_dir=(side, 0, 0))

    # Beltline weatherstrip + transparent tinted door window glass
    b.box((side * (x_fn(y_belt, (z0 + z1) * 0.5) - 0.005), y_belt + 0.012, (z0 + z1) * 0.5),
          (0.026, 0.028, z1 - z0), "gloss_black")
    g_rows = []
    for j in range(4):
        tj = j / 3.0
        yg = y_belt + 0.02 + (y_roof - 0.05 - (y_belt + 0.02)) * tj
        zf = z0 + (0.58 * tj if not rear else 0.02)
        zr = z1 - 0.02
        row = []
        for i in range(4):
            zg = zf + (zr - zf) * i / 3.0
            row.append(Vector((side * (x_fn(yg, zg) - 0.016), yg, zg)))
        g_rows.append(row)
    b.loft_grid(g_rows, "glass", outward_dir=(side, 0, 0), mat="Car_Glass")

    # Flush retractable Rivian door handle (inset chrome-rimmed bar)
    hz = z1 - 0.24
    hx = x_fn(y_belt - 0.14, hz)
    b.box((side * (hx + 0.004), y_belt - 0.14, hz), (0.016, 0.036, 0.165), "gloss_black")
    b.box((side * (hx + 0.010), y_belt - 0.14, hz), (0.012, 0.026, 0.145), "paint")
    b.box((side * (hx + 0.014), y_belt - 0.14, hz), (0.006, 0.008, 0.120), "chrome")

    # Sculpted inner door card + armrest
    x_in = x_fn(y_belt - 0.30, (z0 + z1) * 0.5) - 0.085
    b.sw([
        (side * x_in, y_bot + 0.04, z0 + 0.04), (side * x_in, y_bot + 0.04, z1 - 0.04),
        (side * x_in, y_belt - 0.02, z1 - 0.04), (side * x_in, y_belt - 0.02, z0 + 0.04),
    ], "dash", (-side, 0, 0))
    b.box((side * (x_in - 0.03), y_bot + 0.34, (z0 + z1) * 0.5), (0.065, 0.055, (z1 - z0) * 0.52), "cloth", 0.012)

    # Front doors get sculpted aerodynamic Rivian side mirrors w/ amber turn strip
    if not rear:
        mx = x_fn(y_belt + 0.04, z0 + 0.14)
        b.box((side * (mx + 0.04), y_belt + 0.02, z0 + 0.18), (0.09, 0.04, 0.07), "gloss_black")
        b.box((side * (mx + 0.13), y_belt + 0.07, z0 + 0.17), (0.17, 0.11, 0.11), "paint", 0.024)
        b.box((side * (mx + 0.14), y_belt + 0.07, z0 + 0.114), (0.13, 0.016, 0.012), "amber")
        b.box((side * (mx + 0.13), y_belt + 0.07, z0 + 0.228), (0.14, 0.09, 0.008), "chrome")

    b.set_origin(side * x_fn(y_belt, z0), (y_bot + y_belt) * 0.5, z0)
    return b


# =============================================================================
# VEHICLE 2: FORD F-150 SUPERCREW 4x4 (14th-GEN 2024) — 5.88 x 2.03 x 1.96 m
# =============================================================================

def ford_f150():
    L, W, H = 5.88, 2.03, 1.96
    wheel_r = 0.425
    ax_f, ax_r = -1.88, 1.82
    track_x = 0.870
    y_rocker = 0.35
    y_belt = 1.32
    y_bed_floor = 0.86
    y_bed_top = 1.38
    y_roof = 1.92
    cab_front_z = -1.26
    cab_rear_z = 0.96
    bed_front_z = 1.01
    bed_rear_z = 2.84

    def f150_x(y, z):
        """Muscular chiseled 14th-gen Ford F-150 planform & tumblehome."""
        if y <= y_belt + 0.06:
            t = clamp((y - y_rocker) / (y_belt - y_rocker), 0.0, 1.0)
            # Crisp lower tuck -> bold muscular mid-body character bulge -> crisp shoulder
            w_v = 0.955 + 0.062 * math.sin(t * PI * 0.84) + 0.012 * t
        else:
            t = clamp((y - y_belt) / (y_roof - y_belt), 0.0, 1.0)
            w_v = 0.975 - 0.165 * (t ** 1.12)
        if z < -2.42:
            tn = clamp((-2.42 - z) / 0.42, 0.0, 1.0)
            w_v *= (1.0 - 0.09 * (tn ** 2.0))
        elif z > 2.55:
            tr_ = clamp((z - 2.55) / 0.32, 0.0, 1.0)
            w_v *= (1.0 - 0.05 * (tr_ ** 2.0))
        return w_v

    parts = []

    # ---------- Chassis_Body (Complete Truck: Front Fenders, Grille, Cab Frame, Real Recessed Bed!)
    b = Mesh("Chassis_Body")

    for s in (-1, 1):
        # 1. Front sculpted muscular fender (-2.78 .. -1.20) around ax_f=-1.88
        add_wheel_arch_panel(
            b, s, ax_f, wheel_r, -2.78, -1.20, y_rocker, y_belt + 0.02, f150_x,
            arch_r=0.485, flare_w=0.065, flare_out=0.028, well_depth=0.38, segs=16,
            flare_key="plastic", body_key="paint", trapezoidal=True,
        )
        # Signature Ford F-150 side fender vent & chrome badge
        b.box((s * (f150_x(1.14, -1.32) + 0.008), 1.14, -1.32), (0.022, 0.11, 0.18), "gloss_black")
        b.decal([
            (s * (f150_x(1.14, -1.32) + 0.021), 1.10, -1.40),
            (s * (f150_x(1.14, -1.32) + 0.021), 1.10, -1.24),
            (s * (f150_x(1.14, -1.32) + 0.021), 1.18, -1.24),
            (s * (f150_x(1.14, -1.32) + 0.021), 1.18, -1.40),
        ], "badge", (s, 0, 0))

        # 2. Rear outer bed quarter panel (+1.01 .. +2.84) around ax_r=+1.82
        add_wheel_arch_panel(
            b, s, ax_r, wheel_r, bed_front_z, bed_rear_z, y_rocker, y_bed_top, f150_x,
            arch_r=0.485, flare_w=0.065, flare_out=0.028, well_depth=0.38, segs=16,
            flare_key="plastic", body_key="paint", trapezoidal=True,
        )

        # 3. Cab rocker sill + full-length chrome/matte running board step (-1.20 .. +0.94)
        b.box((s * 0.92, y_rocker + 0.05, -0.13), (0.14, 0.10, 2.16), "paint")
        b.box((s * 1.035, y_rocker - 0.03, -0.13), (0.14, 0.048, 2.02), "plastic", 0.012)
        b.box((s * 1.095, y_rocker - 0.03, -0.13), (0.024, 0.042, 1.98), "chrome")

        # 4. Cab Pillars (TRUE OPEN WINDOW APERTURES!)
        # A-pillar
        ap_rows = []
        for t in (0.0, 0.5, 1.0):
            ya = y_belt + (y_roof - y_belt) * t
            za = cab_front_z + 0.52 * t
            xa = f150_x(ya, za)
            ap_rows.append([
                Vector((s * xa, ya, za - 0.05)),
                Vector((s * xa, ya, za + 0.05)),
                Vector((s * (xa - 0.08), ya - 0.02, za + 0.05)),
            ])
        for k in range(2):
            b.loft_grid([[ap_rows[r][k], ap_rows[r][k + 1]] for r in range(3)], "paint", outward_dir=(s, 0.2, -0.3))
        # B-pillar (gloss black between front & rear SuperCrew doors)
        bp_rows = []
        for t in (0.0, 0.5, 1.0):
            yb = y_belt + (y_roof - y_belt) * t
            xb = f150_x(yb, -0.13) - 0.008
            bp_rows.append([Vector((s * xb, yb, -0.17)), Vector((s * xb, yb, -0.09))])
        b.loft_grid(bp_rows, "gloss_black", outward_dir=(s, 0, 0))
        # C-pillar (muscular painted rear cab corner pillar)
        cp_rows = []
        for t in (0.0, 0.5, 1.0):
            yc = y_belt + (y_roof - y_belt) * t
            xc = f150_x(yc, 0.92)
            cp_rows.append([Vector((s * xc, yc, 0.87)), Vector((s * xc, yc, cab_rear_z))])
        b.loft_grid(cp_rows, "paint", outward_dir=(s, 0, 0))
        # Roof cantrail strip
        cr_rows = []
        for k in range(6):
            zk = -0.74 + (cab_rear_z + 0.74) * k / 5.0
            xk = f150_x(y_roof, zk)
            cr_rows.append([Vector((s * xk, y_roof - 0.05, zk)), Vector((s * (xk - 0.07), y_roof + 0.02, zk))])
        b.loft_grid(cr_rows, "paint", outward_dir=(s * 0.5, 0.85, 0))

        # Bold crimson-red F-150 brake calipers visible behind 6-spoke alloys!
        add_brake_caliper(b, s, ax_f, wheel_r, track_x, wheel_r, "caliper_red", front=True)
        add_brake_caliper(b, s, ax_r, wheel_r, track_x, wheel_r, "caliper_red", front=False)

    # 5. Cab Roof Crown + Ribbed Stiffening Channels + Rear Cab Wall & Transparent Rear Cab Window!
    roof_rows = []
    for k in range(6):
        zk = -0.74 + (cab_rear_z + 0.74) * k / 5.0
        row = []
        for i in range(7):
            u = -1.0 + 2.0 * i / 6.0
            xw = f150_x(y_roof, zk) - 0.06
            rib = 0.008 * math.cos(u * 4.0 * PI) * (1.0 - u * u)
            row.append(Vector((u * xw, y_roof + 0.036 - 0.028 * (u * u) + rib, zk)))
        roof_rows.append(row)
    b.loft_grid(roof_rows, "paint", outward_dir=(0, 1, 0))
    # Rear cab wall below rear window + flanking pillars + transparent rear cab window!
    b.sw([(-0.92, y_rocker + 0.08, cab_rear_z), (0.92, y_rocker + 0.08, cab_rear_z),
          (0.92, y_belt + 0.04, cab_rear_z), (-0.92, y_belt + 0.04, cab_rear_z)], "paint", (0, 0, 1))
    for s in (-1, 1):
        b.sw([(s * 0.68, y_belt + 0.04, cab_rear_z), (s * 0.88, y_belt + 0.04, cab_rear_z),
              (s * 0.80, y_roof, cab_rear_z), (s * 0.66, y_roof, cab_rear_z)], "paint", (0, 0, 1))
    b.sw([(-0.68, y_belt + 0.06, cab_rear_z - 0.01), (0.68, y_belt + 0.06, cab_rear_z - 0.01),
          (0.66, y_roof - 0.06, cab_rear_z - 0.01), (-0.66, y_roof - 0.06, cab_rear_z - 0.01)],
         "glass", (0, 0, 1), mat="Car_Glass")
    # High-mount LED 3rd brake / cargo bed work lamp above rear cab glass
    b.box((0.0, y_roof - 0.03, cab_rear_z + 0.012), (0.34, 0.045, 0.032), "gloss_black")
    b.box((0.0, y_roof - 0.03, cab_rear_z + 0.028), (0.14, 0.028, 0.012), "taillight", 0.0, mat="Taillight_Glass")
    for s in (-1, 1):
        b.box((s * 0.12, y_roof - 0.03, cab_rear_z + 0.028), (0.06, 0.028, 0.012), "headlight", 0.0, mat="Headlight_Glass")

    # 6. Bold 14th-Gen F-150 Front Face: Multi-Bar Chrome Grille + Iconic C-Clamp LED Headlights!
    gz = -2.81
    # Upper & lower painted grille surround cheeks
    b.box((0.0, 1.32, gz + 0.04), (1.84, 0.10, 0.10), "paint", 0.018)
    b.box((0.0, 0.72, gz + 0.03), (1.84, 0.12, 0.10), "paint", 0.018)
    # Recessed honeycomb grille core
    b.box((0.0, 1.02, gz + 0.04), (1.16, 0.50, 0.06), "grille")
    # Sculpted chrome outer grille frame + twin bold horizontal crossbars (signature 14th-gen look!)
    b.box((0.0, 1.255, gz + 0.01), (1.20, 0.045, 0.055), "chrome")
    b.box((0.0, 0.785, gz + 0.01), (1.20, 0.045, 0.055), "chrome")
    for y_bar in (1.10, 0.94):
        b.box((0.0, y_bar, gz + 0.005), (1.18, 0.058, 0.052), "chrome")
        b.box((0.0, y_bar, gz - 0.018), (1.14, 0.016, 0.014), "dark_alloy")
    for s in (-1, 1):
        b.box((s * 0.58, 1.02, gz + 0.01), (0.048, 0.48, 0.055), "chrome")
    # Centered Ford Blue Oval emblem!
    b.box((0.0, 1.02, gz - 0.015), (0.28, 0.14, 0.038), "chrome")
    b.decal([
        (0.13, 0.96, gz - 0.036), (-0.13, 0.96, gz - 0.036),
        (-0.13, 1.08, gz - 0.036), (0.13, 1.08, gz - 0.036),
    ], "logo_f", (0, 0, -1))

    # Iconic Bold C-Clamp LED Headlights flanking the grille!
    for s in (-1, 1):
        hx = s * 0.78
        # Dark recessed headlight housing wrapping around front fender corner
        b.box((hx, 1.02, gz + 0.03), (0.34, 0.46, 0.10), "gloss_black", 0.012, rot("Y", -s * 10.0))
        # Twin stacked projector LED optics inside housing
        for py in (1.11, 0.93):
            b.box((hx - s * 0.02, py, gz - 0.005), (0.15, 0.11, 0.038), "chrome", 0.0, rot("Y", -s * 10.0))
            b.box((hx - s * 0.02, py, gz - 0.022), (0.12, 0.08, 0.016), "headlight", 0.0, rot("Y", -s * 10.0), mat="Headlight_Glass")
        # Bold C-Clamp bright LED DRL signature (upper bar + outer vertical bar + lower bar!)
        b.box((hx, 1.225, gz - 0.018), (0.32, 0.034, 0.028), "headlight", 0.0, rot("Y", -s * 10.0), mat="Headlight_Glass")
        b.box((hx, 0.815, gz - 0.018), (0.32, 0.034, 0.028), "headlight", 0.0, rot("Y", -s * 10.0), mat="Headlight_Glass")
        b.box((hx + s * 0.145, 1.02, gz - 0.005), (0.042, 0.44, 0.048), "headlight", 0.0, rot("Y", -s * 18.0), mat="Headlight_Glass")
        # Outer amber side marker strip
        b.box((s * 0.935, 0.98, gz + 0.10), (0.026, 0.16, 0.06), "amber")

    # Cowl grille + twin windshield wipers
    b.box((0.0, y_belt + 0.01, cab_front_z - 0.02), (1.80, 0.04, 0.12), "plastic")
    add_wiper_pair(b, y_belt + 0.03, cab_front_z + 0.01, 1.60, slope_deg=34.0)

    # 7. REAL RECESSED OPEN PICKUP CARGO BED (Ribbed Bedliner, Wheel-Well Humps, Tie-Down Hooks!)
    x_bi = 0.82  # inner bedliner wall X
    # Corrugated bedliner floor (3D raised longitudinal ribs + textured bedliner floor!)
    b.sw([(-x_bi, y_bed_floor, bed_front_z), (x_bi, y_bed_floor, bed_front_z),
          (x_bi, y_bed_floor, bed_rear_z), (-x_bi, y_bed_floor, bed_rear_z)], "bedliner", (0, 1, 0))
    for rx in np.linspace(-0.60, 0.60, 9):
        b.box((float(rx), y_bed_floor + 0.010, (bed_front_z + bed_rear_z) * 0.5),
              (0.055, 0.020, bed_rear_z - bed_front_z - 0.08), "bedliner")
    # Front bed bulkhead wall (painted outside behind cab, ribbed bedliner inside!)
    b.sw([(-0.96, y_rocker + 0.12, bed_front_z), (0.96, y_rocker + 0.12, bed_front_z),
          (0.96, y_bed_top, bed_front_z), (-0.96, y_bed_top, bed_front_z)], "paint", (0, 0, -1))
    b.sw([(-x_bi, y_bed_floor, bed_front_z + 0.06), (x_bi, y_bed_floor, bed_front_z + 0.06),
          (x_bi, y_bed_top - 0.02, bed_front_z + 0.06), (-x_bi, y_bed_top - 0.02, bed_front_z + 0.06)], "bedliner", (0, 0, 1))
    b.box((0.0, y_bed_top + 0.01, bed_front_z + 0.03), (1.92, 0.035, 0.09), "plastic")
    for s in (-1, 1):
        # Inner ribbed bedliner side wall
        b.sw([(s * x_bi, y_bed_floor, bed_front_z + 0.06), (s * x_bi, y_bed_floor, bed_rear_z),
              (s * x_bi, y_bed_top - 0.02, bed_rear_z), (s * x_bi, y_bed_top - 0.02, bed_front_z + 0.06)],
             "bedliner", (-s, 0, 0))
        # Stamped 3D vertical structural ribs along inner bed walls
        for rz in (1.18, 1.38, 2.28, 2.48, 2.66):
            b.box((s * (x_bi - 0.012), (y_bed_floor + y_bed_top) * 0.5, rz),
                  (0.024, y_bed_top - y_bed_floor - 0.06, 0.055), "bedliner")
        # Protective textured black bed-rail top cap (connecting outer painted bed wall & inner liner!)
        b.box((s * 0.90, y_bed_top + 0.012, (bed_front_z + bed_rear_z) * 0.5),
              (0.18, 0.038, bed_rear_z - bed_front_z + 0.02), "plastic", 0.01)
        # Sculpted inner rear wheel-well humps protruding into the cargo bed!
        b.box((s * (x_bi - 0.11), y_bed_floor + 0.135, ax_r), (0.22, 0.27, 0.84), "bedliner", 0.045)
        # Heavy-duty steel corner tie-down hooks/cleats (front & rear corners of bed!)
        for tz in (bed_front_z + 0.18, bed_rear_z - 0.16):
            b.box((s * (x_bi - 0.028), y_bed_floor + 0.14, tz), (0.045, 0.065, 0.08), "dark_alloy")
            b.tube([
                (s * (x_bi - 0.035), y_bed_floor + 0.12, tz - 0.028),
                (s * (x_bi - 0.065), y_bed_floor + 0.12, tz - 0.028),
                (s * (x_bi - 0.065), y_bed_floor + 0.12, tz + 0.028),
                (s * (x_bi - 0.035), y_bed_floor + 0.12, tz + 0.028),
            ], 0.009, "chrome", 5)
        # Bold tall vertical C-shaped 3D rear LED taillights flanking the tailgate!
        b.box((s * 0.91, 1.11, bed_rear_z + 0.005), (0.14, 0.48, 0.08), "gloss_black", 0.014)
        b.box((s * 0.92, 1.11, bed_rear_z + 0.042), (0.11, 0.44, 0.022), "taillight", 0.0, mat="Taillight_Glass")
        b.box((s * 0.975, 1.11, bed_rear_z - 0.01), (0.022, 0.42, 0.06), "taillight", 0.0, mat="Taillight_Glass")

    # Underbody steel ladder frame rails & skid pan
    for s in (-1, 1):
        b.box((s * 0.44, y_rocker + 0.08, 0.05), (0.12, 0.14, 5.20), "plastic")
    b.sw([(-0.88, y_rocker + 0.02, -2.20), (0.88, y_rocker + 0.02, -2.20),
          (0.88, y_rocker + 0.02, 2.50), (-0.88, y_rocker + 0.02, 2.50)], "plastic", (0, -1, 0))
    parts.append(b)

    # ---------- Interior_Cabin (Spacious SuperCrew 4-Door Cab Interior) ------
    b = Mesh("Interior_Cabin")
    y_fl = y_rocker + 0.16
    b.sw([(-0.86, y_fl, cab_front_z + 0.04), (0.86, y_fl, cab_front_z + 0.04),
          (0.86, y_fl, cab_rear_z - 0.04), (-0.86, y_fl, cab_rear_z - 0.04)], "carpet", (0, 1, 0))
    # Chunky F-150 dashboard with raised center cowl
    dash_rows = []
    for k in range(7):
        u = -1.0 + 2.0 * k / 6.0
        xd = u * 0.84
        dash_rows.append([
            Vector((xd, y_fl + 0.42, cab_front_z + 0.28)),
            Vector((xd, y_fl + 0.72, cab_front_z + 0.26)),
            Vector((xd, y_fl + 0.78, cab_front_z + 0.08)),
            Vector((xd, y_fl + 0.74, cab_front_z - 0.02)),
        ])
    b.loft_grid(dash_rows, "dash", outward_dir=(0, 0.5, 1))
    # 12" SYNC 4 Center Touchscreen + flanking vertical chrome-trimmed HVAC vents
    b.box((0.0, y_fl + 0.62, cab_front_z + 0.27), (0.36, 0.24, 0.025), "gloss_black", 0.008)
    b.decal([
        (-0.16, y_fl + 0.52, cab_front_z + 0.284), (0.16, y_fl + 0.52, cab_front_z + 0.284),
        (0.16, y_fl + 0.72, cab_front_z + 0.284), (-0.16, y_fl + 0.72, cab_front_z + 0.284),
    ], "screen", (0, 0, 1))
    for s in (-1, 1):
        b.box((s * 0.24, y_fl + 0.62, cab_front_z + 0.27), (0.065, 0.22, 0.026), "alloy")
    # Digital truck gauge cluster
    b.decal([
        (-0.66, y_fl + 0.58, cab_front_z + 0.275), (-0.34, y_fl + 0.58, cab_front_z + 0.275),
        (-0.34, y_fl + 0.74, cab_front_z + 0.275), (-0.66, y_fl + 0.74, cab_front_z + 0.275),
    ], "cluster", (0, 0, 1))
    # Thick F-150 steering wheel + column + rearview mirror
    add_steering_wheel(b, (-0.50, y_fl + 0.64, cab_front_z + 0.44), r=0.186, tilt_deg=-20.0)
    add_rearview_mirror(b, y_roof - 0.04, -0.78)
    # Massive wide SuperCrew center console + gear shifter
    b.box((0.0, y_fl + 0.30, -0.44), (0.34, 0.38, 0.88), "dash", 0.024)
    b.box((0.0, y_fl + 0.50, -0.26), (0.32, 0.06, 0.46), "cloth", 0.015)
    b.box((-0.07, y_fl + 0.54, -0.68), (0.045, 0.14, 0.055), "alloy", 0.008)
    # Front captain seats + full rear SuperCrew bench
    add_sculpted_seat(b, -0.50, y_fl, -0.42, width=0.52, back_h=0.60)
    add_sculpted_seat(b, 0.50, y_fl, -0.42, width=0.52, back_h=0.60)
    add_rear_bench(b, y_fl, 0.44, width=1.48, back_h=0.56)
    parts.append(b)

    # ---------- Engine_Bay (3.5L EcoBoost / 5.0L V8 Engine Bay) --------------
    b = Mesh("Engine_Bay")
    eb_z0, eb_z1, w2 = -2.68, cab_front_z - 0.04, 0.78
    y0, y1 = y_rocker + 0.24, y_belt - 0.04
    for s in (-1, 1):
        b.sw([(s * w2, y0, eb_z0), (s * w2, y0, eb_z1), (s * w2, y1, eb_z1), (s * w2, y1, eb_z0)], "plastic", (-s, 0, 0))
    b.sw([(-w2, y0, eb_z0), (w2, y0, eb_z0), (w2, y0, eb_z1), (-w2, y0, eb_z1)], "plastic", (0, 1, 0))
    b.sw([(-w2, y0, eb_z1), (w2, y0, eb_z1), (w2, y1, eb_z1), (-w2, y1, eb_z1)], "plastic", (0, 0, -1))
    # V8 Engine block + twin ribbed valve covers + intake plenum + belt pulleys
    ec = -1.94
    b.box((0.0, y0 + 0.24, ec), (0.56, 0.34, 0.62), "alloy", 0.025)
    b.box((0.0, y0 + 0.46, ec), (0.34, 0.14, 0.54), "plastic", 0.02)
    for s in (-1, 1):
        b.box((s * 0.24, y0 + 0.42, ec), (0.16, 0.10, 0.56), "dark_alloy", 0.015, rot("Z", -s * 24.0))
    # Angled aluminum radiator core + twin cooling fan shrouds
    b.box((0.0, y0 + 0.34, eb_z0 + 0.08), (1.16, 0.44, 0.055), "radiator", 0.0, rot("X", -6.0))
    for s in (-1, 1):
        b.lathe([(0.0, 0.0), (0.0, 0.15), (0.03, 0.15), (0.03, 0.0)], 12, "plastic",
                tr(s * 0.28, y0 + 0.34, eb_z0 + 0.14) @ rot("Y", 90))
    # Battery, airbox & serpentine pulley
    b.box((-0.56, y0 + 0.34, -2.28), (0.20, 0.20, 0.28), "plastic")
    b.box((0.54, y0 + 0.38, -2.20), (0.22, 0.18, 0.32), "plastic")
    b.lathe([(0.0, 0.0), (0.0, 0.075), (0.03, 0.075), (0.03, 0.0)], 12, ["alloy", "belt", "alloy"],
            tr(0.0, y0 + 0.24, ec - 0.34) @ rot("Y", 90))
    parts.append(b)

    # ---------- Bumper_Front (Heavy Chrome Truck Bumper + Twin Tow Hooks) ----
    b = Mesh("Bumper_Front")
    bf_rows = []
    for y, z_off in (
        (y_rocker + 0.08, 0.12),
        (y_rocker + 0.08, 0.00),
        (y_rocker + 0.22, 0.00),
        (y_rocker + 0.34, 0.00),
        (y_rocker + 0.34, 0.12),
    ):
        row = []
        for i in range(9):
            u = -1.0 + 2.0 * i / 8.0
            x = u * 0.99
            z = -2.93 + 0.14 * (u * u) + z_off
            row.append(Vector((x, y, z)))
        bf_rows.append(row)
    b.loft_grid(bf_rows[:2], "chrome", outward_dir=(0, -1, 0))
    b.loft_grid(bf_rows[1:4], "chrome", outward_dir=(0, 0, -1))
    b.loft_grid(bf_rows[3:], "plastic", outward_dir=(0, 1, 0))
    # Lower matte-black aerodynamic air dam
    b.box((0.0, y_rocker + 0.02, -2.86), (1.84, 0.12, 0.08), "plastic")
    # Central intercooler grille opening + Oregon front license plate
    b.box((0.0, y_rocker + 0.20, -2.925), (0.68, 0.14, 0.04), "grille")
    b.decal([
        (0.155, y_rocker + 0.13, -2.948), (-0.155, y_rocker + 0.13, -2.948),
        (-0.155, y_rocker + 0.27, -2.948), (0.155, y_rocker + 0.27, -2.948),
    ], "plate", (0, 0, -1))
    # Twin heavy-duty exposed steel front tow hooks + rectangular LED fog lamps!
    for s in (-1, 1):
        b.tube([
            (s * 0.44, y_rocker + 0.18, -2.85), (s * 0.44, y_rocker + 0.18, -2.955),
            (s * 0.51, y_rocker + 0.18, -2.955), (s * 0.51, y_rocker + 0.18, -2.85),
        ], 0.020, "dark_alloy", 6)
        b.box((s * 0.76, y_rocker + 0.20, -2.855), (0.16, 0.09, 0.05), "gloss_black", 0.0, rot("Y", -s * 14.0))
        b.box((s * 0.76, y_rocker + 0.20, -2.878), (0.13, 0.06, 0.014), "lens", 0.0, rot("Y", -s * 14.0), mat="Headlight_Glass")
    parts.append(b)

    # ---------- Bumper_Rear (Chrome Step Bumper + Hitch + Oregon Plate) ------
    b = Mesh("Bumper_Rear")
    for s in (-1, 1):
        # Left & right chrome bumper wings flanking the recessed center license plate step!
        b.box((s * 0.62, y_rocker + 0.30, bed_rear_z + 0.055), (0.72, 0.24, 0.13), "chrome", 0.024)
        b.box((s * 0.62, y_rocker + 0.425, bed_rear_z + 0.055), (0.70, 0.028, 0.12), "plastic")
    # Center recessed step pad + Class IV tow hitch receiver + Oregon license plate
    b.box((0.0, y_rocker + 0.24, bed_rear_z + 0.04), (0.54, 0.12, 0.12), "plastic")
    b.box((0.0, y_rocker + 0.14, bed_rear_z + 0.07), (0.14, 0.11, 0.14), "dark_alloy")
    b.decal([
        (-0.155, y_rocker + 0.25, bed_rear_z + 0.104), (0.155, y_rocker + 0.25, bed_rear_z + 0.104),
        (0.155, y_rocker + 0.40, bed_rear_z + 0.104), (-0.155, y_rocker + 0.40, bed_rear_z + 0.104),
    ], "plate", (0, 0, 1))
    parts.append(b)

    # ---------- Hood (Muscular Power-Dome F-150 Hood) ------------------------
    b = Mesh("Hood")
    hz0, hz1 = -2.79, cab_front_z - 0.02
    hood_rows = []
    for j in range(7):
        tj = j / 6.0
        zh = hz0 + (hz1 - hz0) * tj
        row = []
        for i in range(9):
            u = -1.0 + 2.0 * i / 8.0
            xw = f150_x(y_belt, zh) - 0.035
            dome = 0.048 * (1.0 - (u * u)) * smoothstep(0.0, 0.35, tj)
            channel = -0.018 * math.exp(-((abs(u) - 0.46) / 0.10) ** 2) * (1.0 - 0.2 * tj)
            brow = -0.045 * ((1.0 - tj) ** 1.8)
            yh = y_belt + 0.02 + brow + dome + channel
            row.append(Vector((u * xw, yh, zh)))
        hood_rows.append(row)
    b.loft_grid(hood_rows, "paint", outward_dir=(0, 1, 0))
    b.sw([(-0.88, y_belt - 0.02, hz0 + 0.08), (0.88, y_belt - 0.02, hz0 + 0.08),
          (0.88, y_belt, hz1 - 0.04), (-0.88, y_belt, hz1 - 0.04)], "primer", (0, -1, 0))
    b.set_origin(0.0, y_belt, hz1)
    parts.append(b)

    # ---------- Trunk_Tailgate (Sculpted F-150 Tailgate w/ Embossed Recess) --
    b = Mesh("Trunk_Tailgate")
    tw = 0.84
    # Outer painted tailgate skin with sculpted stamped horizontal recess!
    tg_rows = []
    for j, (yt, z_rec) in enumerate([
        (y_bed_floor - 0.04, 0.00),
        (y_bed_floor + 0.08, 0.008),
        (y_bed_floor + 0.14, -0.018),  # embossed F-150 horizontal channel!
        (y_bed_floor + 0.28, -0.018),
        (y_bed_floor + 0.34, 0.010),
        (y_bed_top,          0.004),
    ]):
        row = []
        for i in range(7):
            u = -1.0 + 2.0 * i / 6.0
            in_rec = 1.0 if abs(u) < 0.78 else 0.0
            row.append(Vector((u * tw, yt, bed_rear_z + 0.02 + z_rec * in_rec)))
        tg_rows.append(row)
    b.loft_grid(tg_rows, "paint", outward_dir=(0, 0, 1))
    # Inner ribbed bedliner tailgate face + black protective top cap
    b.sw([(-tw, y_bed_floor - 0.02, bed_rear_z - 0.04), (tw, y_bed_floor - 0.02, bed_rear_z - 0.04),
          (tw, y_bed_top, bed_rear_z - 0.04), (-tw, y_bed_top, bed_rear_z - 0.04)], "bedliner", (0, 0, -1))
    b.box((0.0, y_bed_top + 0.010, bed_rear_z - 0.01), (tw * 2.0, 0.036, 0.085), "plastic", 0.01)
    # Embossed F-150 nameplate, tailgate handle bezel + backup camera + Ford Blue Oval!
    b.decal([
        (-0.34, y_bed_floor + 0.16, bed_rear_z + 0.005), (0.34, y_bed_floor + 0.16, bed_rear_z + 0.005),
        (0.34, y_bed_floor + 0.26, bed_rear_z + 0.005), (-0.34, y_bed_floor + 0.26, bed_rear_z + 0.005),
    ], "badge", (0, 0, 1))
    b.box((0.0, y_bed_top - 0.09, bed_rear_z + 0.034), (0.24, 0.085, 0.036), "plastic", 0.008)
    b.box((0.0, y_bed_top - 0.085, bed_rear_z + 0.052), (0.15, 0.024, 0.022), "chrome")
    b.decal([
        (-0.10, y_bed_top - 0.24, bed_rear_z + 0.032), (0.10, y_bed_top - 0.24, bed_rear_z + 0.032),
        (0.10, y_bed_top - 0.15, bed_rear_z + 0.032), (-0.10, y_bed_top - 0.15, bed_rear_z + 0.032),
    ], "logo_f", (0, 0, 1))
    b.set_origin(0.0, y_bed_floor, bed_rear_z)
    parts.append(b)

    # ---------- Doors (Signature Ford F-150 Stepped Front Door Window Dip!) --
    for name, s, rear in [("Door_FL", -1, False), ("Door_FR", 1, False),
                          ("Door_RL", -1, True), ("Door_RR", 1, True)]:
        parts.append(_ford_door(name, s, rear, y_rocker, y_belt, y_roof, f150_x))

    # ---------- Windshield ---------------------------------------------------
    b = Mesh("Windshield")
    ws_rows = []
    for j in range(6):
        tj = j / 5.0
        yw = y_belt + 0.02 + (y_roof - 0.01 - (y_belt + 0.02)) * tj
        zw = cab_front_z + 0.52 * tj
        xw = f150_x(yw, zw) - 0.04
        row = []
        for i in range(9):
            u = -1.0 + 2.0 * i / 8.0
            bulge = 0.042 * (1.0 - u * u) * (1.0 - 0.3 * tj)
            row.append(Vector((u * xw, yw, zw - bulge)))
        ws_rows.append(row)
    b.loft_grid(ws_rows, "glass", outward_dir=(0, 0.45, -1), mat="Car_Glass")
    parts.append(b)

    # ---------- Wheels (Deep-Tread AT Truck Tires on 6-Spoke Alloys!) --------
    for nm, ax, s in [
        ("Wheel_FL", (-track_x, wheel_r, ax_f), -1),
        ("Wheel_FR", (track_x,  wheel_r, ax_f),  1),
        ("Wheel_RL", (-track_x, wheel_r, ax_r), -1),
        ("Wheel_RR", (track_x,  wheel_r, ax_r),  1),
    ]:
        parts.append(make_wheel(nm, wheel_r, 0.29, "alloy_truck", ax, s))

    # ---------- Airbags ------------------------------------------------------
    drv = make_airbag_driver()
    drv.place_at(-0.50, y_rocker + 0.78, cab_front_z + 0.48)
    parts.append(drv)
    pas = make_airbag_passenger()
    pas.place_at(0.50, y_rocker + 0.82, cab_front_z + 0.44)
    parts.append(pas)
    cur = make_airbag_curtain(2.05)
    cur.place_at(0.0, y_roof - 0.12, -0.14)
    parts.append(cur)

    return parts


def _ford_door(name, side, rear, y_rocker, y_belt, y_roof, x_fn):
    b = Mesh(name)
    z0, z1 = (-0.11, 0.87) if rear else (-1.20, -0.15)
    y_bot = y_rocker + 0.10

    def belt_y(z):
        """Signature Ford F-150 stepped front door window dip!"""
        if rear:
            return y_belt
        # Front half drops 0.085 m toward the A-pillar/mirror, then steps crisply up!
        return y_belt - 0.085 * (1.0 - smoothstep(-0.76, -0.58, z))

    # Sculpted outer door skin (5 vertical x 6 longitudinal stations so the step dip is silky-smooth!)
    skin_rows = []
    for j in range(5):
        tj = j / 4.0
        # Crisp lower truck character crease
        crease = 0.014 * math.exp(-((tj - 0.26) / 0.12) ** 2)
        row = []
        for i in range(6):
            zd = z0 + (z1 - z0) * i / 5.0
            yb_z = belt_y(zd)
            yd = y_bot + (yb_z - y_bot) * tj
            row.append(Vector((side * (x_fn(yd, zd) + crease), yd, zd)))
        skin_rows.append(row)
    b.loft_grid(skin_rows, "paint", outward_dir=(side, 0, 0))

    # Black stepped window sill weatherstrip following the signature Ford dip!
    ws_pts = []
    for i in range(6):
        zd = z0 + (z1 - z0) * i / 5.0
        yb_z = belt_y(zd)
        ws_pts.append((side * (x_fn(yb_z, zd) - 0.004), yb_z + 0.010, zd))
    b.tube(ws_pts, 0.015, "gloss_black", 5)

    # Transparent tinted door window glass following the stepped Ford sill!
    g_rows = []
    for j in range(4):
        tj = j / 3.0
        row = []
        for i in range(6):
            u = i / 5.0
            zf_line = z0 + (0.48 * tj if not rear else 0.02)
            zr_line = z1 - 0.02
            zg = zf_line + (zr_line - zf_line) * u
            yb_z = belt_y(zg)
            yg = yb_z + 0.015 + (y_roof - 0.05 - (yb_z + 0.015)) * tj
            row.append(Vector((side * (x_fn(yg, zg) - 0.016), yg, zg)))
        g_rows.append(row)
    b.loft_grid(g_rows, "glass", outward_dir=(side, 0, 0), mat="Car_Glass")

    # Door upper window frame rail
    b.box((side * (x_fn(y_roof - 0.03, (z0 + z1) * 0.5) - 0.005), y_roof - 0.03, (z0 + z1) * 0.5 + (0.20 if not rear else 0.0)),
          (0.032, 0.045, (z1 - z0) - (0.42 if not rear else 0.02)), "paint")

    # Chunky chrome truck grab door handle
    hz = z1 - 0.20
    hx = x_fn(y_belt - 0.14, hz)
    b.box((side * (hx + 0.008), y_belt - 0.14, hz), (0.022, 0.052, 0.18), "plastic")
    b.box((side * (hx + 0.026), y_belt - 0.14, hz), (0.022, 0.028, 0.15), "chrome")

    # Inner door card + chunky truck armrest
    x_in = x_fn(y_belt - 0.30, (z0 + z1) * 0.5) - 0.09
    b.sw([
        (side * x_in, y_bot + 0.04, z0 + 0.04), (side * x_in, y_bot + 0.04, z1 - 0.04),
        (side * x_in, y_belt - 0.06, z1 - 0.04), (side * x_in, y_belt - 0.06, z0 + 0.04),
    ], "dash", (-side, 0, 0))
    b.box((side * (x_in - 0.035), y_bot + 0.38, (z0 + z1) * 0.5), (0.075, 0.06, (z1 - z0) * 0.54), "cloth", 0.012)

    # Large boxy F-150 twin-arm tow/side mirrors + triangular sail panel in stepped front window dip!
    if not rear:
        mz = z0 + 0.16
        my = belt_y(mz) + 0.06
        mx = x_fn(my, mz)
        # Gloss-black triangular A-pillar mirror sail panel
        b.sw([
            (side * (x_fn(belt_y(z0), z0) - 0.008), belt_y(z0), z0),
            (side * (x_fn(belt_y(z0 + 0.18), z0 + 0.18) - 0.008), belt_y(z0 + 0.18), z0 + 0.18),
            (side * (x_fn(belt_y(z0) + 0.18, z0 + 0.16) - 0.012), belt_y(z0) + 0.18, z0 + 0.16),
        ], "gloss_black", (side, 0, 0))
        for dy_arm in (-0.04, 0.05):
            b.box((side * (mx + 0.08), my + dy_arm, mz), (0.16, 0.026, 0.038), "plastic")
        b.box((side * (mx + 0.19), my + 0.02, mz), (0.15, 0.21, 0.11), "plastic", 0.018)
        b.box((side * (mx + 0.20), my + 0.08, mz - 0.01), (0.14, 0.09, 0.09), "paint")
        b.box((side * (mx + 0.265), my + 0.02, mz - 0.02), (0.018, 0.024, 0.07), "amber")
        b.box((side * (mx + 0.19), my + 0.02, mz + 0.058), (0.13, 0.18, 0.008), "chrome")

    b.set_origin(side * x_fn(y_belt, z0), (y_bot + y_belt) * 0.5, z0)
    return b


# =============================================================================
# VEHICLE 3: MERCEDES-BENZ SPRINTER 2500 HIGH-ROOF VAN — 5.93 x 2.02 x 2.62 m
# =============================================================================

def sprinter_van():
    L, W, H = 5.93, 2.02, 2.62
    wheel_r = 0.385
    ax_f, ax_r = -1.98, 1.70
    track_x = 0.885
    y_rocker = 0.28
    y_clad = 0.56
    y_belt = 1.30
    y_cant = 2.34
    y_roof = 2.58  # ribs crown to 2.62
    nose_z = -2.86
    cowl_z = -2.14
    ws_top_z = -1.44
    door_f0, door_f1 = -1.48, -0.54
    cargo_d0, cargo_d1 = -0.52, 0.74
    rear_z = 2.88

    def sprinter_x(y, z):
        """Smooth aerodynamic Mercedes Sprinter van cross-section & sloped nose taper."""
        if y <= y_belt:
            t = clamp((y - y_rocker) / (y_belt - y_rocker), 0.0, 1.0)
            w_v = 0.960 + 0.048 * math.sin(t * PI * 0.85)
        elif y <= y_cant:
            t = clamp((y - y_belt) / (y_cant - y_belt), 0.0, 1.0)
            w_v = 0.992 - 0.095 * (t ** 1.25)
        else:
            t = clamp((y - y_cant) / (y_roof - y_cant), 0.0, 1.0)
            w_v = 0.897 - 0.165 * (t ** 1.55)
        # Smooth aerodynamic Sprinter nose taper forward of cowl
        if z < -2.14:
            tn = clamp((-2.14 - z) / 0.74, 0.0, 1.0)
            w_v *= (1.0 - 0.16 * (tn ** 1.8))
        elif z > 2.64:
            tr_ = clamp((z - 2.64) / 0.26, 0.0, 1.0)
            w_v *= (1.0 - 0.05 * (tr_ ** 2.0))
        return w_v

    parts = []

    # ---------- Chassis_Body -------------------------------------------------
    b = Mesh("Chassis_Body")

    for s in (-1, 1):
        # 1. Front sculpted Sprinter fender (-2.76 .. -1.48) around ax_f=-1.98
        add_wheel_arch_panel(
            b, s, ax_f, wheel_r, -2.76, door_f0, y_rocker, y_belt, sprinter_x,
            arch_r=0.435, flare_w=0.052, flare_out=0.018, well_depth=0.35, segs=16,
            flare_key="plastic", body_key="paint", trapezoidal=False,
        )
        # Heavy matte-black lower rocker cladding strip along cab & cargo lower body!
        b.box((s * 0.965, (y_rocker + y_clad) * 0.5, -1.01), (0.06, y_clad - y_rocker, 0.96), "plastic")
        b.box((s * 0.965, (y_rocker + y_clad) * 0.5, 0.11), (0.06, y_clad - y_rocker, 1.28), "plastic")
        # Rear lower flank + carved rear wheel arch (+0.74 .. +2.86) around ax_r=+1.70
        add_wheel_arch_panel(
            b, s, ax_r, wheel_r, cargo_d1, rear_z - 0.02, y_rocker, y_belt, sprinter_x,
            arch_r=0.435, flare_w=0.052, flare_out=0.018, well_depth=0.35, segs=16,
            flare_key="plastic", body_key="paint", trapezoidal=False,
        )
        # Heavy matte-black lower protective cladding panels on rear flank (fore & aft of rear wheel arch)
        b.box((s * 0.985, (y_rocker + y_clad) * 0.5, 0.99), (0.045, y_clad - y_rocker, 0.50), "plastic")
        b.box((s * 0.985, (y_rocker + y_clad) * 0.5, 2.51), (0.045, y_clad - y_rocker, 0.68), "plastic")

        # 2. Tall Upper Rear Cargo Side Panel (+0.74 .. +2.86, y = y_belt .. y_cant)
        # Includes Sprinter's iconic DEEP RECESSED SIDE BODY CREASE & window-line panel indent!
        flank_rows = []
        y_stations = [
            (y_belt,        0.000),
            (y_belt + 0.05, -0.026),  # deep recessed Sprinter beltline/waist groove!
            (y_belt + 0.11, -0.026),
            (y_belt + 0.15, 0.000),
            (y_belt + 0.55, -0.012),  # subtle stamped upper cargo panel recess
            (y_cant - 0.10, 0.000),
            (y_cant,        0.000),
        ]
        for yk, dx_in in y_stations:
            row = []
            for i in range(8):
                zk = cargo_d1 + (rear_z - 0.02 - cargo_d1) * i / 7.0
                edge_fade = smoothstep(cargo_d1, cargo_d1 + 0.08, zk) * (1.0 - smoothstep(rear_z - 0.14, rear_z - 0.02, zk))
                row.append(Vector((s * (sprinter_x(yk, zk) + dx_in * edge_fade), yk, zk)))
            flank_rows.append(row)
        b.loft_grid(flank_rows, "paint", outward_dir=(s, 0, 0))

        # REAL RECESSED SLIDING CARGO DOOR RAIL TRACK on RIGHT (+X) rear flank!
        if s == 1:
            track_y = y_belt + 0.08
            # Recessed dark metallic U-channel track (z = +0.74 .. +2.74)
            b.box((sprinter_x(track_y, 1.74) - 0.014, track_y, 1.74), (0.036, 0.056, 2.00), "dark_alloy")
            # Upper & lower crisp metallic rail lips
            b.box((sprinter_x(track_y, 1.74) + 0.004, track_y + 0.028, 1.74), (0.018, 0.012, 2.02), "chrome")
            b.box((sprinter_x(track_y, 1.74) + 0.004, track_y - 0.028, 1.74), (0.018, 0.012, 2.02), "plastic")
            # End stopper cap at rear of track
            b.box((sprinter_x(track_y, 2.74) + 0.006, track_y, 2.75), (0.024, 0.058, 0.04), "plastic")

        # 3. High-Roof Curved Side Cantrail Header (-1.44 .. +2.86, y = y_cant .. y_roof)
        cant_rows = []
        for j in range(4):
            tj = j / 3.0
            yk = y_cant + (y_roof - y_cant) * tj
            row = []
            for i in range(9):
                zk = ws_top_z + (rear_z - 0.02 - ws_top_z) * i / 8.0
                row.append(Vector((s * sprinter_x(yk, zk), yk, zk)))
            cant_rows.append(row)
        b.loft_grid(cant_rows, "paint", outward_dir=(s * 0.65, 0.75, 0))

        # 4. Cab Pillars + Authentic Sprinter Fixed A-Pillar Triangular Quarter Window!
        # Steeply raked A-pillar (-2.14 -> -1.44)
        ap_rows = []
        for t in (0.0, 0.5, 1.0):
            ya = y_belt + (y_cant - 0.08 - y_belt) * t
            za = cowl_z + (ws_top_z - cowl_z) * t
            xa = sprinter_x(ya, za)
            ap_rows.append([
                Vector((s * xa, ya, za - 0.045)),
                Vector((s * xa, ya, za + 0.045)),
                Vector((s * (xa - 0.075), ya - 0.02, za + 0.045)),
            ])
        for k in range(2):
            b.loft_grid([[ap_rows[r][k], ap_rows[r][k + 1]] for r in range(3)], "paint", outward_dir=(s, 0.2, -0.3))
        # Fixed triangular A-pillar quarter glass (-1.96 .. -1.48)
        b.sw([
            (s * (sprinter_x(y_belt, -1.96) - 0.015), y_belt + 0.02, -1.96),
            (s * (sprinter_x(y_belt, door_f0) - 0.015), y_belt + 0.02, door_f0),
            (s * (sprinter_x(y_cant - 0.16, door_f0) - 0.015), y_cant - 0.16, door_f0),
        ], "glass", (s, 0, 0), mat="Car_Glass")
        # B-pillar between cab door & cargo bay
        b.box((s * (sprinter_x(1.75, -0.53) - 0.01), (y_belt + y_cant) * 0.5, -0.53),
              (0.06, y_cant - y_belt, 0.08), "paint")
        # Upper header over cab & cargo door openings (y = 2.18 .. y_cant)
        b.box((s * (sprinter_x(2.26, -0.36) - 0.01), 2.26, -0.36), (0.06, 0.16, 2.24), "paint")

        # 5. Tall Vertical Sprinter Corner Taillights flanking rear barn doors!
        b.box((s * 0.90, 1.06, rear_z - 0.01), (0.14, 0.88, 0.09), "gloss_black", 0.014)
        # Stacked red brake/tail, amber turn, and clear reverse lenses!
        b.box((s * 0.91, 1.24, rear_z + 0.032), (0.11, 0.44, 0.024), "taillight", 0.0, mat="Taillight_Glass")
        b.box((s * 0.91, 0.92, rear_z + 0.032), (0.11, 0.16, 0.024), "amber")
        b.box((s * 0.91, 0.74, rear_z + 0.032), (0.11, 0.16, 0.024), "lens")
        b.box((s * 0.965, 1.12, rear_z - 0.02), (0.022, 0.72, 0.055), "taillight", 0.0, mat="Taillight_Glass")

        # Cast-steel commercial brake calipers
        add_brake_caliper(b, s, ax_f, wheel_r, track_x, wheel_r, "steel", front=True)
        add_brake_caliper(b, s, ax_r, wheel_r, track_x, wheel_r, "steel", front=False)

    # 6. Smooth Aerodynamic High-Roof Forehead Brow + RIBBED HIGH-ROOF CROWN!
    brow_rows = []
    for j in range(5):
        tj = j / 4.0
        yb = (y_cant - 0.08) + (y_roof - (y_cant - 0.08)) * math.sin(tj * PI * 0.5)
        zb = ws_top_z + 0.52 * (1.0 - math.cos(tj * PI * 0.5))
        row = []
        for i in range(7):
            u = -1.0 + 2.0 * i / 6.0
            xw = sprinter_x(yb, zb)
            row.append(Vector((u * xw, yb + 0.025 * (1.0 - u * u), zb - 0.045 * (1.0 - u * u) * (1.0 - tj))))
        brow_rows.append(row)
    b.loft_grid(brow_rows, "paint", outward_dir=(0, 0.75, -0.65))

    # Main high-roof crown (-0.92 .. +2.86) + 5 stamped longitudinal structural roof ribs!
    roof_rows = []
    for k in range(8):
        zk = -0.92 + (rear_z - 0.02 + 0.92) * k / 7.0
        row = []
        for i in range(7):
            u = -1.0 + 2.0 * i / 6.0
            xw = sprinter_x(y_roof, zk)
            row.append(Vector((u * xw, y_roof + 0.030 * (1.0 - u * u), zk)))
        roof_rows.append(row)
    b.loft_grid(roof_rows, "paint", outward_dir=(0, 1, 0))
    for rx in (-0.48, -0.24, 0.0, 0.24, 0.48):
        yc = y_roof + 0.030 * (1.0 - (rx / 0.72) ** 2)
        b.box((rx, yc + 0.014, 0.96), (0.055, 0.026, 3.62), "paint")
    # Roof whip antenna + rear high-mount 3rd brake light & backup camera housing
    b.tube([(0.0, y_roof + 0.03, -1.08), (0.0, y_roof + 0.24, -0.94)], 0.008, "plastic", 5)
    b.box((0.0, y_roof - 0.06, rear_z + 0.01), (0.34, 0.065, 0.055), "gloss_black", 0.01)
    b.box((0.0, y_roof - 0.06, rear_z + 0.038), (0.24, 0.036, 0.014), "taillight", 0.0, mat="Taillight_Glass")
    # Rear upper header bar above barn doors
    b.box((0.0, y_cant + 0.08, rear_z - 0.02), (1.76, 0.26, 0.08), "paint")

    # 7. Smooth Aerodynamic Sloped Sprinter Nose + Iconic Twin-Slat Grille & Chrome Surround + Teardrop Headlights!
    nose_rows = []
    for j in range(5):
        tj = j / 4.0
        yn = y_clad + (1.06 - y_clad) * tj
        row = []
        for i in range(9):
            u = -1.0 + 2.0 * i / 8.0
            xw = sprinter_x(yn, nose_z + 0.14 * tj)
            zn = nose_z + 0.10 * tj + 0.16 * (u * u)
            row.append(Vector((u * xw, yn, zn)))
        nose_rows.append(row)
    b.loft_grid(nose_rows, "paint", outward_dir=(0, 0.2, -1))

    # Iconic Mercedes Sprinter Trapezoidal Grille w/ Chrome Surround, Twin Slats & Large Tri-Star!
    gz = -2.855
    b.box((0.0, 0.85, gz + 0.05), (0.94, 0.34, 0.06), "grille", 0.0, rot("X", 14.0))
    # Chrome surround bezel (top, bottom, angled sides)
    b.box((0.0, 1.025, gz + 0.07), (0.96, 0.032, 0.045), "chrome", 0.008)
    b.box((0.0, 0.685, gz + 0.00), (0.82, 0.032, 0.045), "chrome", 0.008)
    for s in (-1, 1):
        b.box((s * 0.455, 0.855, gz + 0.035), (0.034, 0.35, 0.045), "chrome", 0.008, rot("Z", -s * 12.0))
    # Twin horizontal sculpted Sprinter grille slats
    for y_slat, z_slat in ((0.91, gz + 0.038), (0.79, gz + 0.010)):
        b.box((0.0, y_slat, z_slat), (0.86, 0.036, 0.042), "chrome", 0.008)
    # Iconic large circular Mercedes-Benz 3-pointed star emblem!
    b.lathe(
        [(0.0, 0.0), (0.018, 0.115), (0.026, 0.105), (0.026, 0.0)],
        16, ["chrome", "chrome", "gloss_black"],
        tr(0.0, 0.86, gz + 0.010) @ rot("X", 14.0) @ rot("Y", 90),
    )
    b.decal([
        (0.095, 0.77, gz - 0.012), (-0.095, 0.77, gz - 0.012),
        (-0.095, 0.95, gz + 0.032), (0.095, 0.95, gz + 0.032),
    ], "logo_m", (0, 0.25, -1))

    # Swept Teardrop Sprinter Headlights curving cleanly back into front fenders!
    for s in (-1, 1):
        hl_rows = []
        for j in range(3):
            tj = j / 2.0
            row = []
            for i in range(5):
                ti = i / 4.0
                xh = s * (0.49 + 0.40 * ti)
                # Teardrop taper: narrower inboard, taller & swept back outboard
                yh = 0.76 + 0.16 * ti + (0.14 + 0.06 * math.sin(ti * PI)) * tj
                zh = -2.81 + 0.34 * (ti ** 1.35) + 0.04 * tj
                row.append(Vector((xh, yh, zh)))
            hl_rows.append(row)
        b.loft_grid(hl_rows, "headlight", outward_dir=(s * 0.45, 0.25, -0.85), mat="Headlight_Glass")
        # Dark headlight inner housing frame + amber corner signal
        b.box((s * 0.86, 0.92, -2.52), (0.04, 0.10, 0.12), "amber", 0.0, rot("Y", -s * 24.0))

    # Cowl vent + twin large commercial windshield wipers
    b.box((0.0, y_belt + 0.01, cowl_z - 0.02), (1.76, 0.04, 0.12), "plastic")
    add_wiper_pair(b, y_belt + 0.03, cowl_z + 0.02, 1.62, slope_deg=48.0)

    # Underbody commercial chassis floor pan
    b.sw([(-0.88, y_rocker + 0.02, -2.55), (0.88, y_rocker + 0.02, -2.55),
          (0.88, y_rocker + 0.02, rear_z - 0.06), (-0.88, y_rocker + 0.02, rear_z - 0.06)], "plastic", (0, -1, 0))
    parts.append(b)

    # ---------- Interior_Cabin (Commercial Cab + Bulkhead + Cargo Shelving) --
    b = Mesh("Interior_Cabin")
    y_fl = y_rocker + 0.16
    b.sw([(-0.86, y_fl, cowl_z + 0.08), (0.86, y_fl, cowl_z + 0.08),
          (0.86, y_fl, -0.52), (-0.86, y_fl, -0.52)], "carpet", (0, 1, 0))
    b.sw([(-0.88, y_fl, -0.52), (0.88, y_fl, -0.52),
          (0.88, y_fl, rear_z - 0.08), (-0.88, y_fl, rear_z - 0.08)], "bedliner", (0, 1, 0))
    # Sprinter utilitarian sculpted dashboard + twin round vents + MBUX touchscreen
    dash_rows = []
    for k in range(7):
        u = -1.0 + 2.0 * k / 6.0
        xd = u * 0.84
        dash_rows.append([
            Vector((xd, y_fl + 0.44, cowl_z + 0.36)),
            Vector((xd, y_fl + 0.78, cowl_z + 0.34)),
            Vector((xd, y_fl + 0.84, cowl_z + 0.12)),
            Vector((xd, y_fl + 0.80, cowl_z + 0.02)),
        ])
    b.loft_grid(dash_rows, "dash", outward_dir=(0, 0.5, 1))
    # MBUX center touchscreen + instrument cluster + overhead cab parcel shelf
    b.box((0.0, y_fl + 0.68, cowl_z + 0.35), (0.34, 0.21, 0.025), "gloss_black", 0.008)
    b.decal([
        (-0.15, y_fl + 0.59, cowl_z + 0.365), (0.15, y_fl + 0.59, cowl_z + 0.365),
        (0.15, y_fl + 0.77, cowl_z + 0.365), (-0.15, y_fl + 0.77, cowl_z + 0.365),
    ], "screen", (0, 0, 1))
    b.decal([
        (-0.66, y_fl + 0.64, cowl_z + 0.358), (-0.34, y_fl + 0.64, cowl_z + 0.358),
        (-0.34, y_fl + 0.78, cowl_z + 0.358), (-0.66, y_fl + 0.78, cowl_z + 0.358),
    ], "cluster", (0, 0, 1))
    b.box((0.0, y_cant - 0.14, -1.16), (1.62, 0.06, 0.42), "dash")  # overhead cab storage shelf
    add_steering_wheel(b, (-0.50, y_fl + 0.70, cowl_z + 0.52), r=0.182, tilt_deg=-26.0)
    add_rearview_mirror(b, y_cant - 0.14, -1.48)
    # Two tall commercial Sprinter captain seats (driver + passenger)
    add_sculpted_seat(b, -0.50, y_fl + 0.08, -1.04, width=0.50, back_h=0.64)
    add_sculpted_seat(b, 0.50, y_fl + 0.08, -1.04, width=0.50, back_h=0.64)
    # Steel cargo partition bulkhead wall behind cab seats w/ louver vent
    b.box((0.0, y_fl + 0.98, -0.54), (1.72, 1.92, 0.04), "primer")
    b.decal([(-0.24, y_fl + 1.32, -0.562), (0.24, y_fl + 1.32, -0.562),
             (0.24, y_fl + 1.66, -0.562), (-0.24, y_fl + 1.66, -0.562)], "vent", (0, 0, -1))
    # Commercial metal van cargo shelving racks on both interior walls + interior roof bows
    for s in (-1, 1):
        for y_sh in (y_fl + 0.56, y_fl + 1.12, y_fl + 1.68):
            b.box((s * 0.74, y_sh, 1.40), (0.30, 0.035, 2.40), "steel")
        for z_post in (0.25, 1.40, 2.55):
            b.box((s * 0.60, y_fl + 0.92, z_post), (0.035, 1.80, 0.035), "steel")
    for z_rib in (0.0, 0.70, 1.40, 2.10, 2.70):
        b.box((0.0, y_roof - 0.08, z_rib), (1.46, 0.045, 0.045), "steel")
    parts.append(b)

    # ---------- Engine_Bay (OM654 2.0L Turbo-Diesel) -------------------------
    b = Mesh("Engine_Bay")
    eb_z0, eb_z1, w2 = -2.74, cowl_z - 0.04, 0.74
    y0, y1 = y_rocker + 0.24, y_belt - 0.06
    for s in (-1, 1):
        b.sw([(s * w2, y0, eb_z0), (s * w2, y0, eb_z1), (s * w2, y1, eb_z1), (s * w2, y1, eb_z0)], "plastic", (-s, 0, 0))
    b.sw([(-w2, y0, eb_z0), (w2, y0, eb_z0), (w2, y0, eb_z1), (-w2, y0, eb_z1)], "plastic", (0, 1, 0))
    b.sw([(-w2, y0, eb_z1), (w2, y0, eb_z1), (w2, y1, eb_z1), (-w2, y1, eb_z1)], "plastic", (0, 0, -1))
    # Compact inline-4 turbo-diesel engine block + turbocharger + radiator/intercooler
    ec = -2.42
    b.box((0.0, y0 + 0.26, ec), (0.44, 0.34, 0.44), "alloy", 0.02)
    b.box((0.0, y0 + 0.45, ec), (0.32, 0.08, 0.38), "dark_alloy", 0.012)
    b.lathe([(0.0, 0.0), (0.0, 0.085), (0.10, 0.085), (0.10, 0.0)], 12, "chrome",
            tr(0.28, y0 + 0.32, ec) @ rot("Z", 90))
    b.box((0.0, y0 + 0.28, eb_z0 + 0.06), (1.02, 0.40, 0.05), "radiator")
    b.box((-0.48, y0 + 0.32, -2.36), (0.18, 0.18, 0.24), "plastic", 0.012)
    b.box((0.46, y0 + 0.34, -2.36), (0.18, 0.16, 0.26), "plastic", 0.012)
    parts.append(b)

    # ---------- Bumper_Front (Heavy Commercial Matte Bumper w/ Twin Footsteps!)
    b = Mesh("Bumper_Front")
    bf_rows = []
    for y, z_off in (
        (y_rocker, 0.14),
        (y_rocker, 0.00),
        (y_rocker + 0.16, 0.00),
        (y_clad + 0.10, 0.00),
        (y_clad + 0.10, 0.12),
    ):
        row = []
        for i in range(9):
            u = -1.0 + 2.0 * i / 8.0
            x = u * 0.96
            z = -2.96 + 0.20 * (u * u) + z_off
            row.append(Vector((x, y, z)))
        bf_rows.append(row)
    b.loft_grid(bf_rows[:2], "plastic", outward_dir=(0, -1, 0))
    b.loft_grid(bf_rows[1:4], "plastic", outward_dir=(0, 0, -1))
    b.loft_grid(bf_rows[3:], "plastic", outward_dir=(0, 1, 0))
    # Lower radiator air dam grille + authentic Sprinter twin recessed windshield footsteps!
    b.box((0.0, y_rocker + 0.14, -2.945), (0.86, 0.14, 0.04), "grille")
    for s in (-1, 1):
        b.box((s * 0.34, y_rocker + 0.26, -2.905), (0.20, 0.055, 0.08), "dark_alloy")
        b.box((s * 0.72, y_rocker + 0.20, -2.85), (0.15, 0.08, 0.045), "gloss_black", 0.0, rot("Y", -s * 18.0))
        b.box((s * 0.72, y_rocker + 0.20, -2.872), (0.11, 0.05, 0.012), "lens", 0.0, rot("Y", -s * 18.0), mat="Headlight_Glass")
    b.decal([
        (0.155, y_rocker + 0.10, -2.968), (-0.155, y_rocker + 0.10, -2.968),
        (-0.155, y_rocker + 0.24, -2.968), (0.155, y_rocker + 0.24, -2.968),
    ], "plate", (0, 0, -1))
    parts.append(b)

    # ---------- Bumper_Rear (Heavy Matte Commercial Bumper + Corner Bumper Steps!)
    b = Mesh("Bumper_Rear")
    # Heavy matte wrap-around commercial rear bumper
    b.box((0.0, y_rocker + 0.14, rear_z + 0.03), (1.96, 0.26, 0.14), "plastic", 0.024)
    # Recessed textured corner bumper steps + center ribbed loading step pad!
    for s in (-1, 1):
        b.box((s * 0.78, y_rocker + 0.275, rear_z + 0.04), (0.34, 0.042, 0.15), "dark_alloy", 0.008)
        b.box((s * 0.80, y_rocker + 0.14, rear_z + 0.102), (0.18, 0.045, 0.012), "taillight", 0.0, mat="Taillight_Glass")
    b.box((0.0, y_rocker + 0.24, rear_z + 0.095), (1.06, 0.055, 0.16), "steel", 0.010)
    b.box((0.0, y_rocker + 0.10, rear_z + 0.10), (0.14, 0.09, 0.12), "dark_alloy")
    parts.append(b)

    # ---------- Hood (Smooth Aerodynamic Sloped Sprinter Hood w/ Twin Cowl Vents)
    b = Mesh("Hood")
    hz0, hz1 = -2.81, cowl_z
    hood_rows = []
    for j in range(6):
        tj = j / 5.0
        zh = hz0 + (hz1 - hz0) * tj
        row = []
        for i in range(9):
            u = -1.0 + 2.0 * i / 8.0
            xw = sprinter_x(1.06 + 0.24 * tj, zh) - 0.035
            # Smooth sloped Sprinter hood rising from 1.04 at nose up to 1.30 at cowl!
            yh = 1.04 + 0.26 * (tj ** 0.88) + 0.042 * (1.0 - u * u) * (1.0 - 0.25 * tj)
            row.append(Vector((u * xw, yh, zh)))
        hood_rows.append(row)
    b.loft_grid(hood_rows, "paint", outward_dir=(0, 0.88, -0.48))
    # Authentic twin black Sprinter hood cowl intake vents
    for s in (-1, 1):
        b.box((s * 0.42, 1.255, -2.26), (0.28, 0.022, 0.14), "plastic", 0.0, rot("X", 20.0))
    b.set_origin(0.0, y_belt, cowl_z)
    parts.append(b)

    # ---------- Trunk_Tailgate (Dual Rear 270-deg Barn Doors + 4 External Barrel Hinges!)
    b = Mesh("Trunk_Tailgate")
    y_b0, y_b1 = y_clad, y_cant - 0.02
    # Left & right barn door leaves (x = -0.84..-0.012 and +0.012..+0.84)
    for s in (-1, 1):
        x_in_e, x_out_e = (0.012, 0.84) if s == 1 else (-0.84, -0.012)
        # Lower solid painted barn door panel with subtle stamped recess
        bd_rows = []
        for j, (yb, zb_off) in enumerate([
            (y_b0, 0.0), (y_b0 + 0.14, 0.0), (y_belt, 0.008),
            (y_belt + 0.06, -0.014), (y_belt + 0.12, 0.006), (1.62, 0.0),
        ]):
            row = []
            for i in range(4):
                x = x_in_e + (x_out_e - x_in_e) * i / 3.0
                row.append(Vector((x, yb, rear_z + zb_off)))
            bd_rows.append(row)
        b.loft_grid(bd_rows, "paint", outward_dir=(0, 0, 1))
        # Upper barn door window frame + tinted rear barn-door window (Car_Glass!)
        b.box((s * 0.426, 2.27, rear_z - 0.005), (0.82, 0.12, 0.04), "paint")
        b.box((s * 0.06, 1.92, rear_z - 0.005), (0.10, 0.62, 0.04), "paint")
        b.box((s * 0.78, 1.92, rear_z - 0.005), (0.12, 0.62, 0.04), "paint")
        b.sw([
            (s * 0.11 if s == 1 else -0.72, 1.63, rear_z - 0.010),
            (0.72 if s == 1 else -0.11,     1.63, rear_z - 0.010),
            (0.72 if s == 1 else -0.11,     2.21, rear_z - 0.010),
            (s * 0.11 if s == 1 else -0.72, 2.21, rear_z - 0.010),
        ], "glass", (0, 0, 1), mat="Car_Glass")
        # 2 Heavy External 270-degree Black Barrel Hinges per side (4 total!)
        for y_h in (0.86, 1.94):
            b.box((s * 0.84, y_h, rear_z + 0.018), (0.11, 0.075, 0.046), "dark_alloy", 0.008)
            b.lathe([(0.0, 0.022), (0.095, 0.022), (0.095, 0.0)], 10, "plastic",
                    tr(s * 0.88, y_h - 0.048, rear_z + 0.032) @ rot("Z", 90))

    # Vertical center rubber barn-door weatherstrip seam + vertical grab handle + Mercedes star + Oregon plate!
    b.box((0.0, (y_b0 + y_b1) * 0.5, rear_z + 0.004), (0.028, y_b1 - y_b0, 0.036), "plastic")
    b.box((0.09, 1.16, rear_z + 0.028), (0.045, 0.17, 0.042), "plastic", 0.008)
    b.decal([(-0.08, 1.38, rear_z + 0.012), (0.08, 1.38, rear_z + 0.012),
             (0.08, 1.54, rear_z + 0.012), (-0.08, 1.54, rear_z + 0.012)], "logo_m", (0, 0, 1))
    b.decal([(-0.60, 0.86, rear_z + 0.012), (-0.28, 0.86, rear_z + 0.012),
             (-0.28, 1.02, rear_z + 0.012), (-0.60, 1.02, rear_z + 0.012)], "plate", (0, 0, 1))
    b.set_origin(-0.84, (y_b0 + y_b1) * 0.5, rear_z)
    parts.append(b)

    # ---------- Doors (Cab Doors w/ Twin-Arm Mirrors + Sliding Cargo Door!) --
    parts.append(_sprinter_door("Door_FL", -1, False, y_clad, y_belt, y_cant, door_f0, door_f1, sprinter_x))
    parts.append(_sprinter_door("Door_FR",  1, False, y_clad, y_belt, y_cant, door_f0, door_f1, sprinter_x))
    parts.append(_sprinter_door("Door_RL", -1, True,  y_clad, y_belt, y_cant, cargo_d0, cargo_d1, sprinter_x))
    parts.append(_sprinter_door("Door_RR",  1, True,  y_clad, y_belt, y_cant, cargo_d0, cargo_d1, sprinter_x))

    # ---------- Windshield (Large Steeply Raked Panoramic Sprinter Glass) ----
    b = Mesh("Windshield")
    ws_rows = []
    for j in range(6):
        tj = j / 5.0
        yw = y_belt + 0.01 + (y_cant - 0.08 - (y_belt + 0.01)) * tj
        zw = cowl_z + (ws_top_z - cowl_z) * tj
        xw = sprinter_x(yw, zw) - 0.04
        row = []
        for i in range(9):
            u = -1.0 + 2.0 * i / 8.0
            bulge = 0.052 * (1.0 - u * u) * (1.0 - 0.25 * tj)
            row.append(Vector((u * xw, yw, zw - bulge)))
        ws_rows.append(row)
    b.loft_grid(ws_rows, "glass", outward_dir=(0, 0.55, -0.84), mat="Car_Glass")
    parts.append(b)

    # ---------- Wheels (Heavy Commercial Steel Wheels w/ Vent Cutouts!) ------
    for nm, ax, s in [
        ("Wheel_FL", (-track_x, wheel_r, ax_f), -1),
        ("Wheel_FR", (track_x,  wheel_r, ax_f),  1),
        ("Wheel_RL", (-track_x, wheel_r, ax_r), -1),
        ("Wheel_RR", (track_x,  wheel_r, ax_r),  1),
    ]:
        parts.append(make_wheel(nm, wheel_r, 0.24, "steel_commercial", ax, s))

    # ---------- Airbags ------------------------------------------------------
    drv = make_airbag_driver()
    drv.place_at(-0.50, y_rocker + 0.86, cowl_z + 0.56)
    parts.append(drv)
    pas = make_airbag_passenger()
    pas.place_at(0.50, y_rocker + 0.92, cowl_z + 0.52)
    parts.append(pas)
    cur = make_airbag_curtain(1.55)
    cur.place_at(0.0, y_cant - 0.16, -1.05)
    parts.append(cur)

    return parts


def _sprinter_door(name, side, cargo, y_clad, y_belt, y_cant, z0, z1, x_fn):
    b = Mesh(name)
    y_bot = y_clad

    if not cargo:
        # Cab door: sloped Sprinter window sill + large transparent glass + TWIN-ARM COMMERCIAL SIDE MIRRORS!
        skin_rows = []
        for j in range(5):
            tj = j / 4.0
            row = []
            for i in range(5):
                zd = z0 + (z1 - z0) * i / 4.0
                # Authentic Sprinter cab door sill rises slightly from front to B-pillar
                yb_z = y_belt - 0.045 * (1.0 - i / 4.0)
                yd = y_bot + (yb_z - y_bot) * tj
                row.append(Vector((side * x_fn(yd, zd), yd, zd)))
            skin_rows.append(row)
        b.loft_grid(skin_rows, "paint", outward_dir=(side, 0, 0))
        # Transparent cab door window glass
        g_rows = []
        for j in range(4):
            tj = j / 3.0
            row = []
            for i in range(4):
                u = i / 3.0
                zg = (z0 + 0.04) + (z1 - z0 - 0.06) * u
                yb_z = y_belt - 0.045 * (1.0 - u)
                yg = yb_z + 0.02 + (y_cant - 0.18 - (yb_z + 0.02)) * tj
                row.append(Vector((side * (x_fn(yg, zg) - 0.016), yg, zg)))
            g_rows.append(row)
        b.loft_grid(g_rows, "glass", outward_dir=(side, 0, 0), mat="Car_Glass")
        # Vertical commercial black grab handle
        hx = x_fn(y_belt - 0.16, z1 - 0.12)
        b.box((side * (hx + 0.016), y_belt - 0.16, z1 - 0.12), (0.032, 0.15, 0.048), "plastic", 0.008)
        # Inner door card + armrest
        x_in = x_fn(y_belt - 0.30, (z0 + z1) * 0.5) - 0.085
        b.sw([
            (side * x_in, y_bot + 0.04, z0 + 0.04), (side * x_in, y_bot + 0.04, z1 - 0.04),
            (side * x_in, y_belt - 0.04, z1 - 0.04), (side * x_in, y_belt - 0.04, z0 + 0.04),
        ], "dash", (-side, 0, 0))
        b.box((side * (x_in - 0.035), y_bot + 0.36, (z0 + z1) * 0.5), (0.07, 0.06, 0.44), "cloth")
        # TWIN-ARM COMMERCIAL SPRINTER SIDE MIRROR (upper & lower tubular arms + tall split mirror housing!)
        mz = z0 + 0.10
        my = y_belt + 0.14
        mx = x_fn(my, mz)
        b.tube([(side * mx, my + 0.12, mz), (side * (mx + 0.16), my + 0.15, mz - 0.03)], 0.014, "plastic", 6)
        b.tube([(side * mx, my - 0.12, mz), (side * (mx + 0.16), my - 0.12, mz - 0.03)], 0.014, "plastic", 6)
        # Tall vertical commercial mirror head w/ main upper + lower blind-spot mirrors + amber blinker!
        b.box((side * (mx + 0.20), my + 0.02, mz - 0.03), (0.095, 0.34, 0.13), "plastic", 0.018)
        b.box((side * (mx + 0.20), my + 0.07, mz + 0.038), (0.082, 0.20, 0.008), "chrome")
        b.box((side * (mx + 0.20), my - 0.09, mz + 0.038), (0.082, 0.09, 0.008), "chrome")
        b.box((side * (mx + 0.245), my + 0.02, mz - 0.05), (0.016, 0.045, 0.08), "amber")
    else:
        # Tall Commercial Cargo Sliding Door (Door_RR) & Left Cargo Panel Bay (Door_RL)
        # Sculpted with Sprinter's deep recessed waist crease + stamped upper window recess!
        panel_rows = []
        y_st = [
            (y_bot,          0.000),
            (y_belt,         0.000),
            (y_belt + 0.05, -0.026),  # matches deep side body crease seamlessly!
            (y_belt + 0.11, -0.026),
            (y_belt + 0.15,  0.000),
            (y_belt + 0.52, -0.014),  # upper stamped van bay indent
            (y_cant - 0.16,  0.000),
        ]
        for yk, dx_in in y_st:
            row = []
            for i in range(6):
                zd = z0 + (z1 - z0) * i / 5.0
                fade = smoothstep(z0, z0 + 0.07, zd) * (1.0 - smoothstep(z1 - 0.07, z1, zd))
                row.append(Vector((side * (x_fn(yk, zd) + dx_in * fade), yk, zd)))
            panel_rows.append(row)
        b.loft_grid(panel_rows, "paint", outward_dir=(side, 0, 0))
        # Inner stamped steel reinforcement lining
        x_in = x_fn(y_belt, (z0 + z1) * 0.5) - 0.07
        b.sw([
            (side * x_in, y_bot + 0.04, z0 + 0.04), (side * x_in, y_bot + 0.04, z1 - 0.04),
            (side * x_in, y_cant - 0.20, z1 - 0.04), (side * x_in, y_cant - 0.20, z0 + 0.04),
        ], "primer", (-side, 0, 0))
        # Sliding cargo door (Door_RR) gets vertical black pull handle & rear rail-track roller arm!
        if side == 1:
            hx = x_fn(y_belt - 0.12, z0 + 0.14)
            b.box((hx + 0.016, y_belt - 0.12, z0 + 0.14), (0.032, 0.18, 0.05), "plastic", 0.008)
            # Sliding roller carriage bracket engaging the recessed side track at z1!
            b.box((x_fn(y_belt + 0.08, z1) + 0.012, y_belt + 0.08, z1 + 0.02), (0.042, 0.048, 0.11), "dark_alloy")

    b.set_origin(side * x_fn(y_belt, z0), (y_bot + y_belt) * 0.5, z0)
    return b


# =============================================================================
# EXPORT + VERIFY
# =============================================================================

def clear_scene():
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob)
    for me in list(bpy.data.meshes):
        bpy.data.meshes.remove(me)
    for mat in list(bpy.data.materials):
        bpy.data.materials.remove(mat)
    for img in list(bpy.data.images):
        bpy.data.images.remove(img)
    for w in list(bpy.data.worlds):
        bpy.data.worlds.remove(w)
    for lt in list(bpy.data.lights):
        bpy.data.lights.remove(lt)
    for cm in list(bpy.data.cameras):
        bpy.data.cameras.remove(cm)


def export_vehicle(fname, parts):
    root_name = Path(fname).stem
    mats = build_materials()
    root = bpy.data.objects.new(root_name, None)
    bpy.context.scene.collection.objects.link(root)
    for m in parts:
        m.finish(mats, root)
    # Normalise min_y (Blender Z) to exactly 0.000 at tire contact patch
    bpy.context.view_layer.update()
    lo = min((obj.matrix_world @ v.co).z for obj in root.children for v in obj.data.vertices)
    for child in root.children:
        child.location.z -= lo
    out = OUT_DIR / fname
    out.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=str(out),
        export_format="GLB",
        export_yup=True,
        export_materials="EXPORT",
        export_tangents=True,
    )
    return out


def verify_glb(path):
    data = path.read_bytes()
    jl = struct.unpack_from("<I", data, 12)[0]
    g = json.loads(data[20:20 + jl])
    blob = data[20 + jl + 8:]
    total_tris = 0
    lowest = 1e9
    wheel_centres = {}
    for node in g["nodes"]:
        if "mesh" not in node:
            continue
        tx = node.get("translation", (0.0, 0.0, 0.0))
        mesh = g["meshes"][node["mesh"]]
        for p in mesh["primitives"]:
            total_tris += g["accessors"][p["indices"]]["count"] // 3
            pos_min = g["accessors"][p["attributes"]["POSITION"]]["min"]
            lowest = min(lowest, pos_min[1] + tx[1])
        if node["name"].startswith("Wheel_"):
            wheel_centres[node["name"]] = tx
    have = {n["name"] for n in g["nodes"]}
    missing = [n for n in NODE_NAMES if n not in have]
    mat_names = {m.get("name", "") for m in g.get("materials", [])}
    req_mats = {"Car_Paint", "Car_Glass", "Headlight_Glass", "Taillight_Glass"}
    missing_mats = req_mats - mat_names
    assert not missing, f"{path.name} missing nodes: {missing}"
    assert not missing_mats, f"{path.name} missing materials: {missing_mats}"
    assert MIN_TRIS <= total_tris <= MAX_TRIS, f"{path.name} {total_tris} tris outside [{MIN_TRIS}, {MAX_TRIS}]"
    assert abs(lowest) < 5e-4, f"{path.name} min_y = {lowest:+.5f}, not zero"
    png_results = []
    for i, im in enumerate(g["images"]):
        bv = g["bufferViews"][im["bufferView"]]
        pth = TMP / f"chk_{path.stem}_{i}.png"
        pth.write_bytes(blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]])
        img = bpy.data.images.load(str(pth))
        img.colorspace_settings.name = "Non-Color"
        px = np.empty(len(img.pixels), dtype=np.float32)
        img.pixels.foreach_get(px)
        rgb = px.reshape(-1, img.channels)[:, :3] * 255.0
        png_results.append((im.get("name", f"img_{i}"), list(img.size), float(rgb.max()), float(rgb.mean())))
        req_peak = 12.0 if "glass" in str(im.get("name", "")).lower() else MIN_PEAK
        assert rgb.max() >= req_peak, f"{path.name} PNG {im.get('name', i)} max RGB {rgb.max():.1f} < {req_peak}"
        bpy.data.images.remove(img)
    return {
        "file": path.name,
        "bytes": path.stat().st_size,
        "tris": total_tris,
        "min_y": lowest,
        "node_count": len(have),
        "all_nodes_present": not missing,
        "wheels": wheel_centres,
        "pngs": png_results,
    }


# =============================================================================
# 4-ANGLE STUDIO CYCLES INSPECTION SHEET (--render /tmp/v16_cars_b_sheet)
# =============================================================================

def _tint_imported_paint(root, tint_rgb):
    """Duplicates Car_Paint on one staged vehicle root and multiplies authentic Portland color."""
    tinted = None
    stack = [root]
    while stack:
        ob = stack.pop()
        stack.extend(ob.children)
        if ob.type != "MESH" or ob.data is None:
            continue
        # Stow SRS airbags for exterior showroom inspection; ensure all vehicle meshes render!
        is_airbag = ob.name.startswith("Airbag_")
        ob.hide_render = is_airbag
        ob.hide_viewport = is_airbag
        for idx, mat in enumerate(ob.data.materials):
            if mat is None:
                continue
            if mat.name == "Car_Paint" or mat.name.startswith("Car_Paint."):
                if tinted is None:
                    tinted = mat.copy()
                    nt = tinted.node_tree
                    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
                    base_in = bsdf.inputs["Base Color"]
                    if base_in.links:
                        src_sock = base_in.links[0].from_socket
                        mx = nt.nodes.new("ShaderNodeMix")
                        mx.data_type = "RGBA"
                        mx.blend_type = "MULTIPLY"
                        mx.inputs["Factor"].default_value = 1.0
                        rgba_in = [s for s in mx.inputs if s.type == "RGBA"]
                        rgba_out = [s for s in mx.outputs if s.type == "RGBA"]
                        rgba_in[1].default_value = (tint_rgb[0], tint_rgb[1], tint_rgb[2], 1.0)
                        nt.links.new(src_sock, rgba_in[0])
                        nt.links.new(rgba_out[0], base_in)
                    else:
                        base_in.default_value = (tint_rgb[0], tint_rgb[1], tint_rgb[2], 1.0)
                    if "Metallic" in bsdf.inputs and not bsdf.inputs["Metallic"].links:
                        bsdf.inputs["Metallic"].default_value = 0.42
                    if "Coat Weight" in bsdf.inputs:
                        bsdf.inputs["Coat Weight"].default_value = 1.0
                        bsdf.inputs["Coat Roughness"].default_value = 0.04
                ob.data.materials[idx] = tinted


def _stage_vehicle(glb_path, tint_rgb):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(glb_path))
    added = [ob for ob in bpy.data.objects if ob not in before]
    roots = [ob for ob in added if ob.parent is None]
    holder = bpy.data.objects.new(f"Stage_{glb_path.stem}", None)
    bpy.context.scene.collection.objects.link(holder)
    for r in roots:
        r.parent = holder
    _tint_imported_paint(holder, tint_rgb)
    return holder


def render_inspection_sheet(render_target):
    """Renders a crisp 4-angle 2x2 studio Cycles sheet (sheet.png, 1024x768, 32 spp, denoised)
    showing all 3 vehicles in authentic Portland colors with hide_render=False."""
    clear_scene()
    sc = bpy.context.scene

    # Stage all 3 exported GLBs with authentic Portland showroom colors:
    # Rivian R1S = Forest Green, Ford F-150 = Deep Navy, Mercedes Sprinter = Crisp White
    stage_rivian = _stage_vehicle(OUT_DIR / "v15_car_rivian_r1s.glb",   (0.11, 0.25, 0.16))
    stage_f150 = _stage_vehicle(OUT_DIR / "v15_car_ford_f150.glb",      (0.07, 0.13, 0.28))
    stage_sprinter = _stage_vehicle(OUT_DIR / "v15_car_sprinter_van.glb", (0.94, 0.95, 0.96))

    # Clean studio seamless floor
    bpy.ops.mesh.primitive_plane_add(size=80.0, location=(0.0, 0.0, -0.001))
    floor = bpy.context.active_object
    floor.hide_render = False
    fmat = bpy.data.materials.new("StudioFloor")
    fmat.use_nodes = True
    fbsdf = fmat.node_tree.nodes["Principled BSDF"]
    fbsdf.inputs["Base Color"].default_value = (0.48, 0.50, 0.53, 1.0)
    fbsdf.inputs["Roughness"].default_value = 0.62
    floor.data.materials.append(fmat)

    # Studio 3-point lighting + neutral overcast-Portland sky dome
    world = bpy.data.worlds.new("StudioWorld")
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs[0].default_value = (0.72, 0.77, 0.84, 1.0)
    bg.inputs[1].default_value = 0.90
    sc.world = world

    key = bpy.data.objects.new("KeySun", bpy.data.lights.new("KeySun", "SUN"))
    key.data.energy = 3.2
    key.data.angle = math.radians(7.0)
    key.rotation_euler = (math.radians(46), math.radians(14), math.radians(-38))
    sc.collection.objects.link(key)

    fill = bpy.data.objects.new("FillSun", bpy.data.lights.new("FillSun", "SUN"))
    fill.data.energy = 1.25
    fill.data.color = (0.86, 0.92, 1.0)
    fill.data.angle = math.radians(14.0)
    fill.rotation_euler = (math.radians(52), math.radians(-16), math.radians(140))
    sc.collection.objects.link(fill)

    rim = bpy.data.objects.new("RimSun", bpy.data.lights.new("RimSun", "SUN"))
    rim.data.energy = 0.95
    rim.data.color = (1.0, 0.96, 0.90)
    rim.rotation_euler = (math.radians(32), math.radians(10), math.radians(65))
    sc.collection.objects.link(rim)

    cam = bpy.data.objects.new("SheetCam", bpy.data.cameras.new("SheetCam"))
    cam.data.clip_start = 0.05
    cam.data.clip_end = 250.0
    sc.collection.objects.link(cam)
    sc.camera = cam

    sc.render.engine = "CYCLES"
    sc.cycles.samples = 32
    try:
        sc.cycles.use_denoising = True
        sc.cycles.denoiser = "OPENIMAGEDENOISE"
    except Exception:
        pass
    # Each quadrant is 512x384 -> composited 2x2 into crisp 1024x768 sheet.png
    sc.render.resolution_x = 512
    sc.render.resolution_y = 384
    sc.render.resolution_percentage = 100
    try:
        sc.view_settings.view_transform = "AgX"
    except Exception:
        sc.view_settings.view_transform = "Standard"

    def place(holder, godot_xyz, yaw_deg=0.0):
        holder.location = G2B @ Vector(godot_xyz)
        holder.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))

    if render_target.suffix.lower() == ".png":
        out_dir = render_target.parent
        sheet_path = render_target
    else:
        out_dir = render_target
        sheet_path = out_dir / "sheet.png"
    out_dir.mkdir(parents=True, exist_ok=True)

    # 4 studio panels covering all requested viewpoints & hero details
    panels = [
        # 1. Top-Left: Front 3/4 Fleet Hero (all 3 iconic faces & lighting signatures)
        (
            "panel1_front_34",
            ((-3.2, 0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 0.0), (3.3, 0.0, 0.0, 0.0)),
            (-6.8, 2.25, -8.4), (0.1, 1.05, 0.0), 38.0,
        ),
        # 2. Top-Right: Rear 3/4 Fleet Hero (Sprinter barn doors, F-150 bed/tailgate, Rivian lightbar)
        (
            "panel2_rear_34",
            ((-3.2, 0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 0.0), (3.3, 0.0, 0.0, 0.0)),
            (7.0, 2.60, 8.6), (0.0, 1.05, 0.1), 38.0,
        ),
        # 3. Bottom-Left: Unobstructed Side Profile Elevation Lineup (all 3 silhouettes + wheels)
        (
            "panel3_side_profiles",
            ((0.0, 0.0, -6.4, 0.0), (0.0, 0.0, 0.0, 0.0), (0.0, 0.0, 6.6, 0.0)),
            (-16.2, 1.45, 0.1), (0.0, 1.15, 0.1), 40.0,
        ),
        # 4. Bottom-Right: Hero Feature Detail Showcase (Rivian face & yellow calipers + F-150 open bed + Sprinter rear/track)
        (
            "panel4_hero_details",
            ((-3.0, 0.0, -0.3, 152.0), (0.1, 0.0, 0.2, -16.0), (3.1, 0.0, 0.1, -24.0)),
            (-0.1, 3.05, 7.6), (0.0, 1.05, 0.2), 38.0,
        ),
    ]

    tiles = []
    for tag, poses, cam_g, tgt_g, lens in panels:
        place(stage_rivian, poses[0][:3], poses[0][3])
        place(stage_f150, poses[1][:3], poses[1][3])
        place(stage_sprinter, poses[2][:3], poses[2][3])
        bpy.context.view_layer.update()
        cam.location = G2B @ Vector(cam_g)
        cam.rotation_euler = (G2B @ Vector(tgt_g) - cam.location).to_track_quat("-Z", "Y").to_euler()
        cam.data.lens = lens
        fp = out_dir / f"{tag}.png"
        sc.render.filepath = str(fp)
        bpy.ops.render.render(write_still=True)
        img = bpy.data.images.load(str(fp))
        px = np.empty(len(img.pixels), dtype=np.float32)
        img.pixels.foreach_get(px)
        tiles.append(px.reshape(img.size[1], img.size[0], img.channels))
        bpy.data.images.remove(img)

    # Composite 2x2 contact sheet (Blender image array is bottom-up: top row = panels 0,1; bottom row = panels 2,3)
    h, w, c = tiles[0].shape
    sheet = np.zeros((h * 2, w * 2, c), dtype=np.float32)
    sheet[h:2 * h, 0:w] = tiles[0]
    sheet[h:2 * h, w:2 * w] = tiles[1]
    sheet[0:h, 0:w] = tiles[2]
    sheet[0:h, w:2 * w] = tiles[3]

    comp = bpy.data.images.new("v16_cars_b_sheet", w * 2, h * 2, alpha=(c == 4))
    comp.pixels.foreach_set(sheet.ravel())
    comp.update()
    comp.file_format = "PNG"
    comp.filepath_raw = str(sheet_path)
    comp.save()
    bpy.data.images.remove(comp)
    print(f"  [Inspection Sheet] wrote {sheet_path} ({w * 2}x{h * 2})")


VEHICLES = [
    ("v15_car_rivian_r1s.glb",   rivian_r1s),
    ("v15_car_ford_f150.glb",    ford_f150),
    ("v15_car_sprinter_van.glb", sprinter_van),
]


def main():
    results = []
    try:
        for fname, builder in VEHICLES:
            clear_scene()
            print(f"\n=== Building {fname} ===")
            parts = builder()
            names = [m.name for m in parts]
            missing = [n for n in NODE_NAMES if n not in names]
            extra = [n for n in names if n not in NODE_NAMES]
            assert not missing, f"{fname} missing parts: {missing}"
            assert not extra, f"{fname} extra parts: {extra}"
            assert len(parts) == 19, f"{fname} has {len(parts)} parts, expected 19"
            for m in parts:
                print(f"    {m.name:18s} {m.tris():5d} tris")
            out = export_vehicle(fname, parts)
            info = verify_glb(out)
            results.append(info)

        if RENDER is not None:
            print(f"\n=== Rendering 4-angle studio Cycles sheet -> {RENDER} ===")
            render_inspection_sheet(RENDER)
    finally:
        shutil.rmtree(TMP, ignore_errors=True)

    print("\n" + "=" * 80)
    print(f"{'file':32s} {'bytes':>10s} {'tris':>6s} {'nodes':>5s} {'min_y':>10s} {'ok':>4s}")
    print("-" * 80)
    for r in results:
        print(
            f"{r['file']:32s} {r['bytes']:>10,d} {r['tris']:>6d} "
            f"{r['node_count']:>5d} {r['min_y']:>+10.6f} {'Y' if r['all_nodes_present'] else 'N':>4s}"
        )
    print("\n  V16 Phase 2 Portland Cars B: all three AAA vehicles verified.")


if __name__ == "__main__":
    main()
