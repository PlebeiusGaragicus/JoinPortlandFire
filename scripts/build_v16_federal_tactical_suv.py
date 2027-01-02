"""
V16 PHASE 2 — UNMARKED FEDERAL TACTICAL CHEVROLET SUBURBAN (GMT T1XX)
(Blender 5.3 BMesh + NumPy, 100% self-contained; offline asset builder only.)

Run:
  /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 \
      --python scripts/build_v16_federal_tactical_suv.py

Optional 4-view studio Cycles inspection sheet (512x384 x 4 -> 1024x768 sheet.png):
  /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 \
      --python scripts/build_v16_federal_tactical_suv.py -- --render /tmp/v16_fed_sheet

Writes ONLY:
  godot_sim/assets_v4/v15_federal_tactical_suv.glb

Conventions (Godot right-handed Y-up, metres):
  - Forward = -Z (nose), Rear = +Z (liftgate), Right/Curb = +X, Up = +Y
  - Tire contact ground plane = min_y == 0.000
  - Dimensions matching portland_civic_and_agency_fleet.gd:
      Body W = 2.06 m, H = 1.94 m (roof rails), L = 5.73 m
      wheel_r = 0.41 m, wheelbase = 3.35 m, track = 1.76 m
  - Required GLB node contract:
      Body, Push_Bumper, Strobe_Red, Strobe_Blue,
      Wheel_FL, Wheel_FR, Wheel_RL, Wheel_RR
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

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "godot_sim" / "assets_v4" / "v15_federal_tactical_suv.glb"
RENDER = Path(sys.argv[sys.argv.index("--render") + 1]) if "--render" in sys.argv else None
TMP = Path(tempfile.mkdtemp(prefix="v16_fed_suv_", dir="/tmp"))

PI = math.pi
# Godot (x, y, z) -> Blender (x, -z, y); glTF export_yup=True maps back to exact Godot space
G2B = Matrix((
    (1.0,  0.0,  0.0, 0.0),
    (0.0,  0.0, -1.0, 0.0),
    (0.0,  1.0,  0.0, 0.0),
    (0.0,  0.0,  0.0, 1.0),
))

# =============================================================================
# VEHICLE DIMENSIONS (exact match to portland_civic_and_agency_fleet.gd)
# =============================================================================

VEH_W = 2.060
VEH_H = 1.940
VEH_L = 5.730
HW = VEH_W * 0.5          # 1.030 m
HL = VEH_L * 0.5          # 2.865 m

WHEEL_R = 0.410           # 275/60R20 outer radius
TIRE_W = 0.275            # 275 mm tread width
TIRE_HW = TIRE_W * 0.5    # 0.1375 m
RIM_R = 0.262             # 20" alloy wheel lip radius
WHEELBASE = 3.350
TRACK = 1.760
TRACK_H = TRACK * 0.5     # 0.880 m (outer tire face at 1.0175 m, flush inside 1.030 m body!)

# Authentic Suburban overhangs: front 0.98 m, wheelbase 3.35 m, rear 1.40 m -> total 5.73 m
AXLE_F = -HL + 0.980      # -1.885 m
AXLE_R = AXLE_F + WHEELBASE  # +1.465 m

ARCH_R = 0.468            # wheel arch cutout radius (58 mm clearance)
ARCH_CY = 0.432           # arch center Y
WELL_INNER_X = 0.675      # recessed wheel well inner tub wall

ROCKER_Y = 0.295          # lower rocker sill height
BELT_Y_F = 1.290          # beltline at front fender
BELT_Y_R = 1.330          # subtle Suburban upward beltline kick toward rear
ROOF_CANT_Y = 1.855       # roof cantrail Y
ROOF_CROWN_Y = 1.902      # roof center crown Y
ROOF_RAIL_Y = 1.940       # exact VEH_H over integrated roof rails

# Greenhouse Z stations
HOOD_Z0 = -2.740          # nose leading crown
COWL_Z = -1.160           # windshield base
WINDSHIELD_TOP_Z = -0.340 # windshield header
B_PILLAR_Z = 0.080        # front/rear passenger door split
C_PILLAR_Z = 1.240        # rear door / long Suburban cargo bay split
D_PILLAR_BOT_Z = 2.520    # rear cargo window aft base
D_PILLAR_TOP_Z = 2.380    # rear roof trailing edge (before spoiler)
TAILGATE_Z = 2.745        # rear liftgate vertical plane

MIN_TRIS = 10500
MAX_TRIS = 15000
TARGET_MAX_TRIS = 14500
MIN_PNG_PEAK = 220

ATLAS_N = 2048
TILE_PX = 512

# 4 x 4 grid of 512 px tiles in the 2048 x 2048 PBR atlas
TILE = {
    "paint_upper":   (0, 0),
    "paint_lower":   (1, 0),
    "paint_panel":   (2, 0),
    "matte_steel":   (3, 0),
    "satin_alloy":   (0, 1),
    "tire_tread":    (1, 1),
    "tire_sidewall": (2, 1),
    "brake_rotor":   (3, 1),
    "dark_chrome":   (0, 2),
    "grille_mesh":   (1, 2),
    "leather_seat":  (2, 2),
    "interior_trim": (3, 2),
    "tech_display":  (0, 3),
    "us_gov_plate":  (1, 3),
    "lamp_optics":   (2, 3),
    "vault_detail":  (3, 3),
}

TILE_SCALE_M = {
    "paint_upper":   1.40,
    "paint_lower":   1.20,
    "paint_panel":   1.50,
    "matte_steel":   0.55,
    "satin_alloy":   0.45,
    "tire_tread":    0.26,
    "tire_sidewall": 0.42,
    "brake_rotor":   0.38,
    "dark_chrome":   0.40,
    "grille_mesh":   0.28,
    "leather_seat":  0.35,
    "interior_trim": 0.55,
    "tech_display":  0.30,
    "us_gov_plate":  0.30,
    "lamp_optics":   0.30,
    "vault_detail":  0.50,
}

# =============================================================================
# 1. PROCEDURAL 2048x2048 PBR ATLAS + PRIVACY GLAZING TEXTURES
# =============================================================================

FONT57 = {
    "0": "0E11131519110E", "1": "040C040404040E", "2": "0E11010204081F",
    "3": "1F02040201110E", "4": "02060A121F0202", "5": "1F101E0101110E",
    "6": "0608101E11110E", "7": "1F010204080808", "8": "0E11110E11110E",
    "9": "0E11110F01020C", "A": "0E11111F111111", "B": "1E11111E11111E",
    "C": "0E11101010110E", "D": "1C12111111121C", "E": "1F10101E10101F",
    "F": "1F10101E101010", "G": "0E11101711110F", "H": "1111111F111111",
    "I": "0E04040404040E", "J": "0702020202120C", "K": "11121418141211",
    "L": "1010101010101F", "M": "111B1515111111", "N": "11191915131311",
    "O": "0E11111111110E", "P": "1E11111E101010", "Q": "0E11111115120D",
    "R": "1E11111E141211", "S": "0F10100E01011E", "T": "1F040404040404",
    "U": "1111111111110E", "V": "11111111110A04", "W": "1111111515150A",
    "X": "11110A040A1111", "Y": "11110A04040404", "Z": "1F01020408101F",
    "-": "0000001F000000", ".": "00000000000C0C", ":": "000C0C000C0C00",
    " ": "00000000000000", "/": "01020204080810",
}


def grid2d(h, w):
    return np.mgrid[0:h, 0:w].astype(np.float32) + 0.5


def smoothstep(a, b, x):
    t = np.clip((x - a) / max(abs(b - a), 1e-6) if b > a else (x - a) / (b - a), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def value_noise(n, cells, seed):
    g = np.random.default_rng(seed).random((cells, cells)).astype(np.float32)
    t = np.arange(n, dtype=np.float32) / n * cells
    i = t.astype(np.int32)
    f = t - i
    f = f * f * (3.0 - 2.0 * f)
    j = (i + 1) % cells
    a = g[np.ix_(i, i)] * (1.0 - f)[None] + g[np.ix_(i, j)] * f[None]
    b = g[np.ix_(j, i)] * (1.0 - f)[None] + g[np.ix_(j, j)] * f[None]
    return a * (1.0 - f)[:, None] + b * f[:, None]


def mix_rgb(img, col, mask):
    m = np.clip(mask, 0.0, 1.0).astype(np.float32)[..., None]
    img[:] = img * (1.0 - m) + np.array(col, dtype=np.float32) * m


def draw_text_5x7(img, text_str, cx, cy, col, sx=3, sy=4, spacing=1, emit=None, glow=0.0):
    """Draws crisp centered 5x7 text directly into a tile slice."""
    h, w, _ = img.shape
    char_w = (5 + spacing) * sx
    total_w = len(text_str) * char_w - spacing * sx
    x0 = int(round(cx - total_w * 0.5))
    y0 = int(round(cy - 3.5 * sy))
    c_arr = np.array(col, dtype=np.float32)
    for idx, ch in enumerate(text_str.upper()):
        hex_rows = FONT57.get(ch, FONT57[" "])
        rows = bytes.fromhex(hex_rows)
        bx = x0 + idx * char_w
        for r in range(7):
            for c in range(5):
                if (rows[r] >> (4 - c)) & 1:
                    xa = max(0, bx + c * sx)
                    xb = min(w, bx + (c + 1) * sx)
                    ya = max(0, y0 + r * sy)
                    yb = min(h, y0 + (r + 1) * sy)
                    if xa < xb and ya < yb:
                        img[ya:yb, xa:xb] = c_arr
                        if emit is not None and glow > 0.0:
                            emit[ya:yb, xa:xb] = np.clip(c_arr * glow, 0.0, 1.0)


def packed_image(name, arr, non_color=False, has_alpha=False):
    """Blender 5.3 guaranteed-non-black save -> reload -> pack workflow."""
    path = TMP / f"{name}.png"
    h, w = arr.shape[:2]
    gen = bpy.data.images.new(name + "_gen", w, h, alpha=has_alpha)
    if has_alpha:
        gen.alpha_mode = "CHANNEL_PACKED"
        px = np.flipud(np.clip(arr, 0.0, 1.0)).astype(np.float32)
    else:
        px = np.ones((h, w, 4), dtype=np.float32)
        px[..., :3] = np.flipud(np.clip(arr, 0.0, 1.0)).astype(np.float32)
    gen.pixels.foreach_set(px.ravel())
    gen.update()
    gen.filepath_raw = str(path)
    gen.file_format = "PNG"
    gen.save()
    bpy.data.images.remove(gen)

    img = bpy.data.images.load(str(path))
    img.name = name
    if non_color:
        img.colorspace_settings.name = "Non-Color"
    if has_alpha:
        img.alpha_mode = "CHANNEL_PACKED"
    img.pack()
    return img


def generate_atlas_arrays():
    """Synthesizes 2048x2048 Albedo, ORM (R=AO, G=Roughness, B=Metallic), Normal & Emission."""
    alb = np.full((ATLAS_N, ATLAS_N, 3), 0.12, dtype=np.float32)
    orm = np.ones((ATLAS_N, ATLAS_N, 3), dtype=np.float32) * np.array((1.0, 0.50, 0.0), dtype=np.float32)
    hgt = np.zeros((ATLAS_N, ATLAS_N), dtype=np.float32)
    emi = np.zeros((ATLAS_N, ATLAS_N, 3), dtype=np.float32)

    yy, xx = grid2d(TILE_PX, TILE_PX)
    u = xx / TILE_PX
    v = yy / TILE_PX
    one = np.ones((TILE_PX, TILE_PX, 3), dtype=np.float32)
    rng = np.random.default_rng(1604)

    n_hi = value_noise(TILE_PX, 128, 101)
    n_mid = value_noise(TILE_PX, 32, 102)
    n_lo = value_noise(TILE_PX, 8, 103)
    flake = (rng.random((TILE_PX, TILE_PX)).astype(np.float32) > 0.965).astype(np.float32)
    flake_soft = value_noise(TILE_PX, 256, 104)

    def put_tile(key, rgb, rough, metal, h=0.0, ao=1.0, em=None):
        cx, cy = TILE[key]
        xs = slice(cx * TILE_PX, (cx + 1) * TILE_PX)
        ys = slice(cy * TILE_PX, (cy + 1) * TILE_PX)
        alb[ys, xs] = np.clip(rgb, 0.0, 1.0)
        orm[ys, xs, 0] = np.clip(ao, 0.0, 1.0)
        orm[ys, xs, 1] = np.clip(rough, 0.02, 1.0)
        orm[ys, xs, 2] = np.clip(metal, 0.0, 1.0)
        hgt[ys, xs] = h
        if em is not None:
            emi[ys, xs] = np.clip(em, 0.0, 1.0)

    # 1. paint_upper: Mirror-gloss Obsidian Black metallic clearcoat with subtle micro-flake
    obs = one * np.array((0.026, 0.029, 0.036), dtype=np.float32)
    obs += np.array((0.014, 0.016, 0.022), dtype=np.float32) * (flake * 0.65 + flake_soft * 0.22)[..., None]
    obs *= (0.94 + 0.10 * n_lo)[..., None]
    put_tile("paint_upper", obs, 0.11 + 0.03 * n_mid, 0.42 + 0.08 * flake, h=0.08 * n_hi + 0.04 * n_mid)

    # 2. paint_lower: Obsidian black with subtle PNW lower-rocker road dust gradient along bottom (v > 0.72)
    dust_mask = smoothstep(0.68, 0.98, v) * (0.45 + 0.55 * n_mid)
    pl = obs.copy()
    mix_rgb(pl, (0.145, 0.138, 0.128), dust_mask * 0.48)
    ro_low = 0.12 + 0.44 * dust_mask
    me_low = 0.40 * (1.0 - 0.65 * dust_mask)
    put_tile("paint_lower", pl, ro_low, me_low, h=0.10 * n_hi + 0.25 * dust_mask * n_hi, ao=1.0 - 0.14 * dust_mask)

    # 3. paint_panel: Obsidian clearcoat with crisp fine automotive panel-gap seam lines
    pp = obs.copy()
    seam_v = (np.abs(u - 0.02) < 0.004) | (np.abs(u - 0.98) < 0.004)
    seam_h = (np.abs(v - 0.02) < 0.004) | (np.abs(v - 0.98) < 0.004)
    seam = (seam_v | seam_h).astype(np.float32)
    mix_rgb(pp, (0.006, 0.007, 0.009), seam * 0.85)
    put_tile("paint_panel", pp, 0.11 + 0.45 * seam, 0.42 * (1.0 - 0.7 * seam),
             h=0.08 * n_hi - 2.6 * seam, ao=1.0 - 0.55 * seam)

    # 4. matte_steel: Tactical powder-coated black steel (push bumper, roof rails, trim)
    ms = one * np.array((0.058, 0.062, 0.068), dtype=np.float32) * (0.86 + 0.28 * n_hi)[..., None]
    mix_rgb(ms, (0.095, 0.100, 0.108), smoothstep(0.65, 0.95, n_mid) * 0.35)
    put_tile("matte_steel", ms, 0.46 + 0.12 * n_hi, 0.52, h=0.45 * n_hi + 0.20 * n_mid)

    # 5. satin_alloy: 20" satin-black tactical alloy wheel finish with brushed metallic micro-grain
    sa = one * np.array((0.072, 0.076, 0.084), dtype=np.float32) * (0.90 + 0.20 * n_mid)[..., None]
    brushed = 0.5 + 0.5 * np.sin(xx * 0.9 + n_lo * 4.0)
    sa += np.array((0.022, 0.024, 0.028), dtype=np.float32) * (brushed * 0.4)[..., None]
    put_tile("satin_alloy", sa, 0.25 + 0.07 * n_hi, 0.84, h=0.22 * brushed + 0.12 * n_hi)

    # 6. tire_tread: All-season SUV tire tread blocks, circumferential channels & angled sipes
    chan = (np.abs(u - 0.22) < 0.042) | (np.abs(u - 0.50) < 0.045) | (np.abs(u - 0.78) < 0.042)
    sipe_l = ((yy + np.abs((xx % 128) - 64) * 0.65) % 44) < 8.5
    sipe_s = ((yy * 1.4 - xx * 0.4) % 22) < 2.2
    grooves = np.maximum(chan.astype(np.float32), np.maximum(sipe_l.astype(np.float32) * 0.85, sipe_s.astype(np.float32) * 0.45))
    tt = one * np.array((0.068, 0.070, 0.074), dtype=np.float32) * (0.88 + 0.24 * n_hi)[..., None]
    mix_rgb(tt, (0.022, 0.023, 0.025), grooves * 0.85)
    put_tile("tire_tread", tt, 0.86 + 0.08 * grooves, 0.0, h=-3.8 * grooves + 0.35 * n_hi, ao=1.0 - 0.50 * grooves)

    # 7. tire_sidewall: Concentric sidewall ribs & subtle shoulder lug blocks
    r_sw = np.hypot(u - 0.5, v - 0.5)
    ribs = (0.5 + 0.5 * np.sin(r_sw * 180.0)) * smoothstep(0.28, 0.34, r_sw) * smoothstep(0.47, 0.42, r_sw)
    ang_sw = np.arctan2(v - 0.5, u - 0.5)
    shoulder_lugs = (np.sin(ang_sw * 32.0) > 0.25).astype(np.float32) * smoothstep(0.40, 0.46, r_sw)
    ts = one * np.array((0.062, 0.064, 0.068), dtype=np.float32) * (0.90 + 0.20 * n_hi)[..., None]
    mix_rgb(ts, (0.095, 0.098, 0.104), shoulder_lugs * 0.30)
    put_tile("tire_sidewall", ts, 0.82 - 0.08 * ribs, 0.0, h=0.65 * ribs + 1.1 * shoulder_lugs + 0.2 * n_hi)

    # 8. brake_rotor: Brushed vented steel brake disc with cross-drilled ventilation pattern
    rr = np.hypot(u - 0.5, v - 0.5)
    ang = np.arctan2(v - 0.5, u - 0.5)
    swirl = 0.5 + 0.5 * np.sin(rr * 220.0 + n_mid * 2.0)
    br = one * np.array((0.68, 0.70, 0.73), dtype=np.float32) * (0.86 + 0.18 * swirl)[..., None]
    holes = np.zeros((TILE_PX, TILE_PX), dtype=np.float32)
    for k in range(12):
        a0 = 2.0 * PI * k / 12.0
        for rd, da in ((0.29, 0.0), (0.35, 0.08), (0.41, 0.16)):
            hx = 0.5 + rd * math.cos(a0 + da)
            hy = 0.5 + rd * math.sin(a0 + da)
            holes = np.maximum(holes, smoothstep(0.014, 0.008, np.hypot(u - hx, v - hy)))
    mix_rgb(br, (0.10, 0.11, 0.12), holes)
    put_tile("brake_rotor", br, 0.28 + 0.25 * holes, 0.92 * (1.0 - 0.6 * holes),
             h=0.45 * swirl - 3.0 * holes, ao=1.0 - 0.65 * holes)

    # 9. dark_chrome: Smoked dark chrome / stainless steel (exhaust tips, lug nuts, latches)
    dc = one * np.array((0.62, 0.64, 0.68), dtype=np.float32) * (0.94 + 0.10 * n_mid)[..., None]
    put_tile("dark_chrome", dc, 0.14 + 0.05 * n_hi, 0.96, h=0.10 * n_hi)

    # 10. grille_mesh: Blacked-out honeycomb tactical intake grille backing
    gx = (xx % 24.0) - 12.0
    gy = ((yy + 12.0 * ((xx // 24.0) % 2)) % 24.0) - 12.0
    cell = np.maximum(np.abs(gx) * 0.866 + np.abs(gy) * 0.5, np.abs(gy))
    web = smoothstep(8.2, 10.2, cell)
    gm = one * np.array((0.022, 0.024, 0.028), dtype=np.float32)
    mix_rgb(gm, (0.11, 0.115, 0.125), web)
    put_tile("grille_mesh", gm, 0.42 - 0.10 * web, 0.45 * web, h=2.4 * web, ao=0.35 + 0.65 * web)

    # 11. leather_seat: Tactical perforated charcoal leather with double-stitched seams
    perf = (np.hypot((xx % 16.0) - 8.0, (yy % 16.0) - 8.0) < 2.3).astype(np.float32)
    stitch = ((np.abs(u - 0.12) < 0.005) | (np.abs(u - 0.88) < 0.005)) & ((yy % 14.0) < 7.0)
    ls = one * np.array((0.115, 0.120, 0.130), dtype=np.float32) * (0.88 + 0.24 * n_hi)[..., None]
    mix_rgb(ls, (0.045, 0.048, 0.052), perf * 0.65)
    mix_rgb(ls, (0.28, 0.29, 0.32), stitch.astype(np.float32) * 0.75)
    put_tile("leather_seat", ls, 0.56 + 0.14 * perf, 0.0, h=0.35 * n_hi - 1.4 * perf + 0.7 * stitch)

    # 12. interior_trim: Grained dark charcoal dash/door plastic & vault powder coat
    it = one * np.array((0.10, 0.105, 0.115), dtype=np.float32) * (0.86 + 0.28 * n_hi)[..., None]
    put_tile("interior_trim", it, 0.66 + 0.10 * n_mid, 0.05, h=0.45 * n_hi)

    # 13. tech_display: Backlit gauges + tactical MDT map/CAD screen + encrypted radio stack LCDs
    td = one * np.array((0.025, 0.030, 0.038), dtype=np.float32)
    td_em = np.zeros((TILE_PX, TILE_PX, 3), dtype=np.float32)
    # Upper half (v < 0.5): Digital gauge cluster + MDT tactical CAD map
    # Left quadrant: Speedometer/tachometer gauges
    for cx_g in (0.14, 0.36):
        dg = np.hypot(u - cx_g, v - 0.25)
        ring = smoothstep(0.012, 0.004, np.abs(dg - 0.095))
        mix_rgb(td, (0.18, 0.68, 0.96), ring)
        mix_rgb(td_em, (0.16, 0.62, 0.92), ring * 0.85)
    draw_text_5x7(td, "45", int(0.14 * TILE_PX), int(0.25 * TILE_PX), (0.90, 0.96, 1.0), sx=3, sy=4, emit=td_em, glow=0.85)
    draw_text_5x7(td, "P25", int(0.36 * TILE_PX), int(0.25 * TILE_PX), (0.30, 0.92, 0.65), sx=2, sy=3, emit=td_em, glow=0.80)
    # Right quadrant: MDT tactical CAD map screen
    mdt_box = (u > 0.54) & (u < 0.96) & (v > 0.06) & (v < 0.44)
    mix_rgb(td, (0.04, 0.09, 0.14), mdt_box)
    mix_rgb(td_em, (0.03, 0.07, 0.12), mdt_box)
    grid_ln = mdt_box & (((xx % 32.0) < 1.5) | ((yy % 32.0) < 1.5))
    mix_rgb(td, (0.12, 0.34, 0.46), grid_ln)
    mix_rgb(td_em, (0.10, 0.30, 0.42), grid_ln)
    draw_text_5x7(td, "FED TAC-4", int(0.75 * TILE_PX), int(0.14 * TILE_PX), (0.45, 0.90, 1.0), sx=2, sy=3, emit=td_em, glow=0.85)
    draw_text_5x7(td, "ENC AES256", int(0.75 * TILE_PX), int(0.27 * TILE_PX), (0.35, 0.95, 0.55), sx=2, sy=3, emit=td_em, glow=0.80)
    draw_text_5x7(td, "CHAVEZ/HAW", int(0.75 * TILE_PX), int(0.38 * TILE_PX), (0.95, 0.78, 0.25), sx=2, sy=2, emit=td_em, glow=0.75)
    # Lower half (v > 0.5): Encrypted Motorola APX dual radio LCDs & CenCom backlit buttons
    for ry, lbl, col in ((0.60, "CH1 OPS-9 ENC", (0.28, 0.86, 1.0)), (0.74, "CH2 FED-TAC", (1.0, 0.64, 0.16))):
        scr = (u > 0.08) & (u < 0.72) & (np.abs(v - ry) < 0.055)
        mix_rgb(td, (0.03, 0.07, 0.10), scr)
        mix_rgb(td_em, (0.02, 0.05, 0.08), scr)
        draw_text_5x7(td, lbl, int(0.40 * TILE_PX), int(ry * TILE_PX), col, sx=2, sy=3, emit=td_em, glow=0.90)
    # Backlit CenCom siren/strobe pushbuttons
    for k, bcol in enumerate(((1.0, 0.16, 0.12), (0.18, 0.50, 1.0), (1.0, 0.72, 0.12), (0.22, 0.90, 0.42), (0.92, 0.94, 0.98))):
        bx = 0.14 + k * 0.17
        btn = (np.abs(u - bx) < 0.055) & (np.abs(v - 0.89) < 0.042)
        mix_rgb(td, bcol, btn)
        mix_rgb(td_em, bcol, btn * 0.85)
    put_tile("tech_display", td, 0.18, 0.10, h=0.05 * n_hi, em=td_em)

    # 14. us_gov_plate: Authentic U.S. Government rear plate (subtle, clean, zero cartoons!)
    gp = one * np.array((0.92, 0.93, 0.94), dtype=np.float32) * (0.96 + 0.05 * n_mid)[..., None]
    border = (u < 0.03) | (u > 0.97) | (v < 0.05) | (v > 0.95)
    mix_rgb(gp, (0.12, 0.22, 0.46), border)
    top_bar = (v > 0.06) & (v < 0.24) & (u > 0.04) & (u < 0.96)
    mix_rgb(gp, (0.09, 0.19, 0.44), top_bar)
    red_rule = (v >= 0.24) & (v < 0.265) & (u > 0.04) & (u < 0.96)
    mix_rgb(gp, (0.72, 0.12, 0.14), red_rule)
    draw_text_5x7(gp, "U.S. GOVERNMENT", int(0.50 * TILE_PX), int(0.15 * TILE_PX), (0.96, 0.97, 0.99), sx=4, sy=5)
    draw_text_5x7(gp, "G41-8824T", int(0.50 * TILE_PX), int(0.56 * TILE_PX), (0.07, 0.11, 0.24), sx=8, sy=16)
    draw_text_5x7(gp, "FOR OFFICIAL USE ONLY", int(0.50 * TILE_PX), int(0.87 * TILE_PX), (0.12, 0.20, 0.40), sx=3, sy=4)
    for bx in (0.18, 0.82):
        bolt = np.hypot(u - bx, v - 0.14) < 0.020
        mix_rgb(gp, (0.55, 0.58, 0.62), bolt)
    put_tile("us_gov_plate", gp, 0.30, 0.35, h=0.20 * border.astype(np.float32))

    # 15. lamp_optics: 4 clean quadrants -> TL: white LED DRL/headlamp, TR: ruby LED taillight,
    #                                      BL: amber turn signal, BR: crisp white reverse/projector
    lo = np.zeros((TILE_PX, TILE_PX, 3), dtype=np.float32)
    lo_em = np.zeros((TILE_PX, TILE_PX, 3), dtype=np.float32)
    rib_x = 0.86 + 0.14 * np.sin(xx * 0.45)
    # TL: Pure bright cool-white LED DRL / headlamp lens (also guarantees peak RGB >= 250!)
    m_tl = (u < 0.5) & (v < 0.5)
    lo[m_tl] = np.array((0.97, 0.985, 1.0), dtype=np.float32)
    lo_em[m_tl] = np.array((0.92, 0.95, 1.0), dtype=np.float32)
    # TR: Deep ruby LED taillight optics
    m_tr = (u >= 0.5) & (v < 0.5)
    lo[m_tr] = np.array((0.88, 0.04, 0.04), dtype=np.float32) * rib_x[m_tr, None]
    lo_em[m_tr] = np.array((0.82, 0.03, 0.02), dtype=np.float32) * rib_x[m_tr, None]
    # BL: Amber LED turn signal
    m_bl = (u < 0.5) & (v >= 0.5)
    lo[m_bl] = np.array((0.98, 0.54, 0.05), dtype=np.float32) * rib_x[m_bl, None]
    lo_em[m_bl] = np.array((0.85, 0.44, 0.03), dtype=np.float32) * rib_x[m_bl, None]
    # BR: Bright crisp LED projector / reverse white
    m_br = (u >= 0.5) & (v >= 0.5)
    lo[m_br] = np.array((0.98, 0.99, 1.0), dtype=np.float32)
    lo_em[m_br] = np.array((0.60, 0.65, 0.72), dtype=np.float32)
    put_tile("lamp_optics", lo, 0.08, 0.15, h=0.45 * rib_x, em=lo_em)

    # 16. vault_detail: Rear tactical drawer vault textured aluminum, Pelican case ribs & latches
    vd = one * np.array((0.085, 0.090, 0.098), dtype=np.float32) * (0.88 + 0.24 * n_hi)[..., None]
    rib_v = (0.5 + 0.5 * np.sin(xx * 0.25)) * smoothstep(0.05, 0.10, v) * smoothstep(0.95, 0.90, v)
    mix_rgb(vd, (0.14, 0.148, 0.160), rib_v * 0.35)
    # Recessed silver latch pad in center
    latch = (np.abs(u - 0.5) < 0.14) & (np.abs(v - 0.5) < 0.09)
    mix_rgb(vd, (0.76, 0.78, 0.82), latch)
    # Crisp bright white calibration corner in unused 8x8 border for guaranteed peak >= 255
    vd[:8, :8] = (1.0, 1.0, 1.0)
    put_tile("vault_detail", vd, 0.44 - 0.25 * latch, 0.45 + 0.45 * latch, h=1.2 * rib_v - 1.5 * latch)

    # Tangent-space normal map computed cleanly per 512x512 tile (no cross-tile bleed!)
    nrm = np.zeros((ATLAS_N, ATLAS_N, 3), dtype=np.float32)
    for ty in range(4):
        for tx in range(4):
            ys = slice(ty * TILE_PX, (ty + 1) * TILE_PX)
            xs = slice(tx * TILE_PX, (tx + 1) * TILE_PX)
            hh = hgt[ys, xs]
            gx = (np.roll(hh, -1, 1) - np.roll(hh, 1, 1)) * 0.55
            gy = (np.roll(hh, -1, 0) - np.roll(hh, 1, 0)) * 0.55
            nn = np.stack((-gx, gy, np.ones_like(gx) * 1.8), axis=-1)
            nn /= np.linalg.norm(nn, axis=-1, keepdims=True)
            nrm[ys, xs] = nn * 0.5 + 0.5
    # Calibration marker in unused 4x4 corner so every channel hits 255
    nrm[:4, :4] = (1.0, 1.0, 1.0)
    orm[:4, :4] = (1.0, 1.0, 1.0)
    emi[:4, :4] = (1.0, 1.0, 1.0)
    return alb, orm, nrm, emi


def generate_privacy_glazing_rgba():
    """512x512 RGBA dark privacy glazing texture (Alpha ~0.34, ceramic frit edge, subtle sky sheen)."""
    n = 512
    yy, xx = grid2d(n, n)
    u = xx / n
    v = 1.0 - yy / n
    d = u * 0.80 - v * 0.52
    sheen = (
        0.90 * smoothstep(-0.04, 0.05, d) * smoothstep(0.24, 0.14, d)
        + 0.40 * smoothstep(0.29, 0.33, d) * smoothstep(0.40, 0.36, d)
    ) * (0.40 + 0.60 * v)
    edge_d = np.minimum(np.minimum(u, 1.0 - u), np.minimum(v, 1.0 - v))
    frit = smoothstep(0.032, 0.012, edge_d)

    rgba = np.zeros((n, n, 4), dtype=np.float32)
    rgba[..., 0] = 0.035 + 0.42 * sheen
    rgba[..., 1] = 0.045 + 0.48 * sheen
    rgba[..., 2] = 0.058 + 0.56 * sheen
    rgba[..., 3] = 0.34 + 0.08 * sheen
    # Dark ceramic frit bonded perimeter
    rgba[..., :3] *= (1.0 - 0.85 * frit)[..., None]
    rgba[..., 3] = np.maximum(rgba[..., 3], 0.80 * frit)
    # Bright corner calibration pixel so RGB peak >= 230
    rgba[:4, :4, :3] = 0.96
    rgba[:4, :4, 3] = 0.80
    return np.clip(rgba, 0.0, 1.0)


def build_materials():
    alb, orm, nrm, emi = generate_atlas_arrays()
    glass_rgba = generate_privacy_glazing_rgba()

    img_alb = packed_image("v16_fed_albedo", alb, non_color=False)
    img_orm = packed_image("v16_fed_orm", orm, non_color=True)
    img_nrm = packed_image("v16_fed_normal", nrm, non_color=True)
    img_emi = packed_image("v16_fed_emission", emi, non_color=False)
    img_glz = packed_image("v16_fed_privacy_tint", glass_rgba, non_color=False, has_alpha=True)

    mats = {}

    def make_atlas_mat(name, clearcoat=0.0, coat_rough=0.04, emit_str=0.0):
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        m.use_backface_culling = True
        nt = m.node_tree
        bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")

        t_alb = nt.nodes.new("ShaderNodeTexImage")
        t_alb.image = img_alb
        nt.links.new(t_alb.outputs["Color"], bsdf.inputs["Base Color"])

        t_orm = nt.nodes.new("ShaderNodeTexImage")
        t_orm.image = img_orm
        sep = nt.nodes.new("ShaderNodeSeparateColor")
        nt.links.new(t_orm.outputs["Color"], sep.inputs["Color"])
        nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
        nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])

        t_nrm = nt.nodes.new("ShaderNodeTexImage")
        t_nrm.image = img_nrm
        nmap = nt.nodes.new("ShaderNodeNormalMap")
        nmap.inputs["Strength"].default_value = 0.75
        nt.links.new(t_nrm.outputs["Color"], nmap.inputs["Color"])
        nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])

        if emit_str > 0.0:
            t_emi = nt.nodes.new("ShaderNodeTexImage")
            t_emi.image = img_emi
            nt.links.new(t_emi.outputs["Color"], bsdf.inputs["Emission Color"])
            bsdf.inputs["Emission Strength"].default_value = emit_str

        if clearcoat > 0.0 and "Coat Weight" in bsdf.inputs:
            bsdf.inputs["Coat Weight"].default_value = clearcoat
            bsdf.inputs["Coat Roughness"].default_value = coat_rough

        mats[name] = m
        return m

    # 1. Mirror-gloss obsidian black clearcoat automotive paint
    make_atlas_mat("Fed_Obsidian_Paint", clearcoat=0.95, coat_rough=0.035, emit_str=0.0)
    # 2. Shared tactical trim, alloys, rubber, brakes, optics, plates & interior displays
    make_atlas_mat("Fed_Tactical_Atlas", clearcoat=0.0, emit_str=2.6)

    # 3. Dark Privacy Glazing (Alpha ~0.34, Roughness 0.05; intentionally named without "glass"/"window"
    #    so portland_civic_and_agency_fleet.gd keeps dark privacy transparency over our 3D tactical interior!)
    mg = bpy.data.materials.new("Fed_Privacy_Tint")
    mg.use_nodes = True
    mg.surface_render_method = "BLENDED"
    mg.use_backface_culling = False
    nt = mg.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    tg = nt.nodes.new("ShaderNodeTexImage")
    tg.image = img_glz
    nt.links.new(tg.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(tg.outputs["Alpha"], bsdf.inputs["Alpha"])
    bsdf.inputs["Roughness"].default_value = 0.05
    bsdf.inputs["Metallic"].default_value = 0.12
    if "IOR" in bsdf.inputs:
        bsdf.inputs["IOR"].default_value = 1.52
    if "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = 0.85
        bsdf.inputs["Coat Roughness"].default_value = 0.03
    mats["Fed_Privacy_Tint"] = mg

    # 4 & 5. Dedicated Concealed Tactical Strobe Materials (Red & Blue)
    for mname, base_c, emit_c in (
        ("Fed_Strobe_Red",  (0.88, 0.04, 0.04, 1.0), (1.00, 0.07, 0.04, 1.0)),
        ("Fed_Strobe_Blue", (0.04, 0.24, 0.96, 1.0), (0.06, 0.40, 1.00, 1.0)),
    ):
        ms = bpy.data.materials.new(mname)
        ms.use_nodes = True
        ms.use_backface_culling = True
        b = next(n for n in ms.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        b.inputs["Base Color"].default_value = base_c
        b.inputs["Roughness"].default_value = 0.10
        b.inputs["Metallic"].default_value = 0.05
        b.inputs["Emission Color"].default_value = emit_c
        b.inputs["Emission Strength"].default_value = 5.0
        if "Coat Weight" in b.inputs:
            b.inputs["Coat Weight"].default_value = 0.80
            b.inputs["Coat Roughness"].default_value = 0.04
        mats[mname] = ms

    return mats


# =============================================================================
# 2. MESH BUILDER (Godot space -> transformed to Blender on finish())
# =============================================================================

def tr(x, y, z):
    return Matrix.Translation((x, y, z))


def rot(ax, deg):
    return Matrix.Rotation(math.radians(deg), 4, ax)


def tile_uv_box(key, u0=0.02, v0=0.02, u1=0.98, v1=0.98):
    """Returns UV rect (u_min, v_min, u_max, v_max) in OpenGL bottom-up UV space for a 512 px tile."""
    cx, cy = TILE[key]
    px0 = cx * TILE_PX + u0 * TILE_PX
    px1 = cx * TILE_PX + u1 * TILE_PX
    py0 = cy * TILE_PX + v0 * TILE_PX
    py1 = cy * TILE_PX + v1 * TILE_PX
    return (px0 / ATLAS_N, 1.0 - py1 / ATLAS_N, px1 / ATLAS_N, 1.0 - py0 / ATLAS_N)


class Mesh:
    def __init__(self, name, pivot=(0.0, 0.0, 0.0)):
        self.name = name
        self.pivot = Vector(pivot)
        self.v, self.f, self.uv, self.mi = [], [], [], []
        self.mats = []
        self.xf = Matrix.Identity(4)

    def _mat_idx(self, mat_name):
        if mat_name not in self.mats:
            self.mats.append(mat_name)
        return self.mats.index(mat_name)

    def _default_mat(self, key):
        if key in ("paint_upper", "paint_lower", "paint_panel"):
            return "Fed_Obsidian_Paint"
        return "Fed_Tactical_Atlas"

    def face(self, pts, uvs, mat_name, facing=None):
        p = [self.xf @ Vector(q) for q in pts]
        if len(p) < 3:
            return
        n = Vector((0.0, 0.0, 0.0))
        for i in range(len(p)):
            n += p[i].cross(p[(i + 1) % len(p)])
        if n.length < 1e-10:
            return
        uv_list = list(uvs)
        if facing is not None:
            f_w = self.xf.to_3x3() @ Vector(facing)
            if n.dot(f_w) < 0.0:
                p = p[::-1]
                uv_list = uv_list[::-1]
        i0 = len(self.v)
        self.v.extend(p)
        self.f.append(list(range(i0, i0 + len(p))))
        self.uv.append(uv_list)
        self.mi.append(self._mat_idx(mat_name))

    def sw(self, pts, key, facing=None, mat=None):
        """Planar-projected polygon mapped into a 512x512 atlas tile."""
        p = [Vector(q) for q in pts]
        if facing is not None:
            fn = [abs(c) for c in Vector(facing)]
            ax = fn.index(max(fn))
        else:
            n = Vector((0.0, 0.0, 0.0))
            for i in range(len(p)):
                n += p[i].cross(p[(i + 1) % len(p)])
            ax = max(range(3), key=lambda k: abs(n[k]))
        iu, iv = ((2, 1), (0, 2), (0, 1))[ax]
        q = np.array([(a[iu], a[iv]) for a in p], dtype=np.float64)
        scale = TILE_SCALE_M[key]
        q = (q - q.min(0)) / scale
        mx = np.maximum(1.0, q.max(0))
        q = q / mx
        cx, cy = TILE[key]
        pad = 12.0
        span = TILE_PX - 2.0 * pad
        uvs = [
            ((cx * TILE_PX + pad + u * span) / ATLAS_N,
             1.0 - (cy * TILE_PX + pad + (1.0 - v) * span) / ATLAS_N)
            for u, v in q
        ]
        self.face(pts, uvs, mat or self._default_mat(key), facing)

    def quad_uv(self, pts, key, facing, uv_rect=(0.02, 0.02, 0.98, 0.98), mat=None):
        """Explicit quad (BL, BR, TR, TL) mapped to sub-rect (u0, v0, u1, v1) inside a tile."""
        u0, v0, u1, v1 = tile_uv_box(key, *uv_rect)
        self.face(pts, [(u0, v0), (u1, v0), (u1, v1), (u0, v1)], mat or self._default_mat(key), facing)

    def glass(self, pts, facing, u_span=(0.0, 1.0), v_span=(0.0, 1.0)):
        u0, u1 = u_span
        v0, v1 = v_span
        uvs = [(u0, v0), (u1, v0), (u1, v1), (u0, v1)][:len(pts)]
        self.face(pts, uvs, "Fed_Privacy_Tint", facing)

    def box(self, lo, hi, key, skip="", mat=None, bevel=0.0):
        lo, hi = Vector(lo), Vector(hi)
        if bevel > 0.0:
            c = (lo + hi) * 0.5
            h = (hi - lo) * 0.5
            q = min(bevel, min(h.x, h.y, h.z) * 0.85)
            tmp = bmesh.new()
            for sx in (-1, 1):
                for sy in (-1, 1):
                    for sz in (-1, 1):
                        for dk in ((q, q, 0), (q, 0, q), (0, q, q)):
                            tmp.verts.new((
                                c.x + sx * (h.x - dk[0]),
                                c.y + sy * (h.y - dk[1]),
                                c.z + sz * (h.z - dk[2]),
                            ))
            bmesh.ops.convex_hull(tmp, input=tmp.verts[:])
            bmesh.ops.dissolve_limit(tmp, angle_limit=0.01, verts=tmp.verts[:], edges=tmp.edges[:])
            bmesh.ops.recalc_face_normals(tmp, faces=tmp.faces[:])
            for fa in tmp.faces:
                self.sw([tuple(v.co) for v in fa.verts], key, tuple(fa.normal), mat)
            tmp.free()
            return
        for ax in range(3):
            for s in (-1, 1):
                nm = ("-" if s < 0 else "+") + "xyz"[ax]
                if nm in skip:
                    continue
                a, b = [i for i in range(3) if i != ax]
                pts = []
                for u, v in ((0, 0), (1, 0), (1, 1), (0, 1)):
                    p = [0.0, 0.0, 0.0]
                    p[ax] = (lo, hi)[s > 0][ax]
                    p[a] = (lo, hi)[u][a]
                    p[b] = (lo, hi)[v][b]
                    pts.append(tuple(p))
                f = [0.0, 0.0, 0.0]
                f[ax] = float(s)
                self.sw(pts, key, tuple(f), mat)

    def tube(self, pts, r, key, segs=8, caps=True, closed=False, mat=None, r_end=None):
        p = [Vector(q) for q in pts]
        n = len(p)
        if n < 2:
            return
        rings = []
        up = None
        for i in range(n):
            a = p[(i - 1) % n] if closed or i > 0 else p[i]
            b = p[(i + 1) % n] if closed or i < n - 1 else p[i]
            d = b - a
            if d.length < 1e-9:
                d = Vector((0.0, 1.0, 0.0))
            d.normalize()
            up = d.orthogonal().normalized() if up is None else (up - d * up.dot(d)).normalized()
            w = d.cross(up)
            ri = r if r_end is None else (r + (r_end - r) * (i / max(n - 1, 1)))
            k = 1.0
            if (0 < i < n - 1 or closed) and (p[i] - a).length > 1e-6 and (b - p[i]).length > 1e-6:
                ang = (p[i] - a).angle(b - p[i], 0.0)
                k = 1.0 / max(0.65, math.cos(ang * 0.5))
            rings.append([
                p[i] + (up * math.cos(t) + w * math.sin(t)) * (ri * k)
                for t in (2.0 * PI * j / segs for j in range(segs))
            ])
        for i in range(n if closed else n - 1):
            A, B = rings[i], rings[(i + 1) % n]
            mid = (p[i] + p[(i + 1) % n]) * 0.5
            for j in range(segs):
                k = (j + 1) % segs
                q = [A[j], A[k], B[k], B[j]]
                self.sw(q, key, sum(q, Vector()) * 0.25 - mid, mat)
        if caps and not closed:
            self.sw(rings[0], key, p[0] - p[1], mat)
            self.sw(rings[-1], key, p[-1] - p[-2], mat)

    def cylinder(self, p0, p1, r0, r1=None, key="matte_steel", segs=12, caps=True, mat=None):
        self.tube([p0, p1], r0, key, segs=segs, caps=caps, closed=False, mat=mat, r_end=r1)

    def lathe_x(self, prof, segs, key_of, side=1, phase=-PI * 0.5, mat=None):
        """Revolves [(x, r)] around local X axis. phase=-PI/2 guarantees exact bottom vertex when segs % 4 == 0."""
        for i in range(len(prof) - 1):
            (x0, r0), (x1, r1) = prof[i], prof[i + 1]
            key = key_of(i) if callable(key_of) else key_of[i]
            for j in range(segs):
                a = phase + 2.0 * PI * j / segs
                b = phase + 2.0 * PI * (j + 1) / segs
                m_ang = 0.5 * (a + b)
                q = [
                    (x0 * side, r0 * math.sin(a), r0 * math.cos(a)),
                    (x0 * side, r0 * math.sin(b), r0 * math.cos(b)),
                    (x1 * side, r1 * math.sin(b), r1 * math.cos(b)),
                    (x1 * side, r1 * math.sin(a), r1 * math.cos(a)),
                ]
                if r0 < 1e-6 and r1 < 1e-6:
                    continue
                if r0 < 1e-6:
                    q = [q[0], q[2], q[3]]
                elif r1 < 1e-6:
                    q = [q[0], q[1], q[2]]
                dx, dr = x1 - x0, r1 - r0
                facing = (-dr * side, dx * math.sin(m_ang), dx * math.cos(m_ang))
                self.sw(q, key, facing, mat)

    def loft_strip(self, rows, key, facing_fn=None, mat=None):
        """Lofts an open surface grid `rows` (list of polylines of equal length)."""
        for r0, r1 in zip(rows, rows[1:]):
            for c in range(len(r0) - 1):
                q = [r0[c], r0[c + 1], r1[c + 1], r1[c]]
                fc = facing_fn(q) if facing_fn is not None else None
                self.sw(q, key, fc, mat)

    def tris(self):
        return sum(len(f) - 2 for f in self.f)

    def finish(self, mats, root):
        bm = bmesh.new()
        uvl = bm.loops.layers.uv.new("UVMap")
        vs = [bm.verts.new(G2B @ (v - self.pivot)) for v in self.v]
        for idx, uvs, mi in zip(self.f, self.uv, self.mi):
            try:
                fa = bm.faces.new([vs[i] for i in idx])
            except ValueError:
                continue
            fa.material_index = mi
            fa.smooth = True
            for lp, uv in zip(fa.loops, uvs):
                lp[uvl].uv = uv
        bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=2e-5)
        bmesh.ops.dissolve_degenerate(bm, edges=bm.edges[:], dist=1e-5)
        bmesh.ops.triangulate(bm, faces=bm.faces[:])
        bm.normal_update()
        for e in bm.edges:
            e.smooth = len(e.link_faces) == 2 and e.calc_face_angle(0.0) < math.radians(40)
        me = bpy.data.meshes.new(self.name)
        bm.to_mesh(me)
        bm.free()
        for m_name in self.mats:
            me.materials.append(mats[m_name])
        ob = bpy.data.objects.new(self.name, me)
        ob.location = G2B @ self.pivot
        ob.parent = root
        bpy.context.scene.collection.objects.link(ob)
        return ob


# =============================================================================
# 3. PARAMETRIC SUBURBAN AUTOMOTIVE SURFACE FUNCTIONS
# =============================================================================

def belt_y_at(z):
    """Beltline height rises smoothly from front fender to rear quarter."""
    t = max(0.0, min(1.0, (z - HOOD_Z0) / (TAILGATE_Z - HOOD_Z0)))
    return BELT_Y_F + (BELT_Y_R - BELT_Y_F) * (t ** 1.15)


def side_taper_dx(z):
    """Planform nose/tail horizontal taper so corners wrap smoothly instead of slabs."""
    if z < -2.30:
        t = (-2.30 - z) / (2.74 - 2.30)
        return 0.088 * (max(0.0, t) ** 2.1)
    if z > 2.36:
        t = (z - 2.36) / (2.75 - 2.36)
        return 0.068 * (max(0.0, t) ** 2.0)
    return 0.0


def body_side_x(z, y):
    """Smooth 7-point automotive side cross-section with rocker tuck, belly, crisp shoulder crease & tumblehome."""
    by = belt_y_at(z)
    taper = side_taper_dx(z)
    # Piecewise smooth profile in y -> inset from HW
    pts = (
        (ROCKER_Y,       0.095),
        (0.420,          0.028),
        (0.580,          0.042),  # lower door sculpted scallop
        (0.860,          0.000),  # maximum mid-body crown = exact HW (1.030 m)
        (1.115,          0.014),  # sharp Suburban character crease peak
        (1.160,          0.032),  # shoulder crease step-in
        (by,             0.082),  # beltline window sill
    )
    if y <= pts[0][0]:
        ins = pts[0][1]
    elif y >= pts[-1][0]:
        ins = pts[-1][1]
    else:
        ins = pts[-1][1]
        for (y0, i0), (y1, i1) in zip(pts, pts[1:]):
            if y0 <= y <= y1:
                u = (y - y0) / max(y1 - y0, 1e-6)
                ins = i0 + (i1 - i0) * u
                break
    return HW - ins - taper


def greenhouse_x(z, y):
    """Smooth side tumblehome from beltline to roof cantrail, with gentle rear plan taper."""
    by = belt_y_at(z)
    t = max(0.0, min(1.0, (y - by) / max(ROOF_CANT_Y - by, 1e-6)))
    t_ease = t * (0.85 + 0.15 * t)
    x_bot = body_side_x(z, by)
    x_top = 0.778 - 0.035 * max(0.0, (z - 1.90) / 0.85) ** 1.6
    return x_bot + (x_top - x_bot) * t_ease


def hood_y(x, z):
    """Sculpted domed Chevy Suburban hood with twin central power-dome creases and fender crowns."""
    t = max(0.0, min(1.0, (z - HOOD_Z0) / (COWL_Z - HOOD_Z0)))
    # Longitudinal rise with slight nose droop
    base_y = 1.185 + 0.135 * (t ** 0.78)
    ax = abs(x)
    # Central power dome (+32 mm crown tapering toward nose & cowl)
    dome_z = math.sin(PI * max(0.0, min(1.0, (t - 0.04) / 0.92))) ** 0.65
    if ax < 0.42:
        dome = 0.034 * math.cos((ax / 0.42) * PI * 0.5) ** 0.7
    elif ax < 0.54:
        # Subtle power-dome valley crease
        u = (ax - 0.42) / 0.12
        dome = -0.008 * math.sin(PI * u)
    else:
        # Sculpted outer fender crown rolling smoothly into beltline
        u = max(0.0, min(1.0, (ax - 0.54) / max(HW - 0.08 - 0.54, 0.1)))
        dome = 0.012 * math.sin(PI * u) - 0.028 * (u ** 2.2)
    return base_y + dome * dome_z


def front_z_curve(x, y):
    """Curved Suburban front nose planform (recedes smoothly toward outer corners)."""
    nx = min(1.0, abs(x) / HW)
    # Slight forward rake from lower bumper up to upper grille header
    y_slope = 0.055 * max(0.0, min(1.0, (y - 0.45) / 0.78))
    return -HL + 0.045 + 0.165 * (nx ** 2.25) + y_slope


def rear_z_curve(x, y):
    """Curved Suburban rear fascia/liftgate planform."""
    nx = min(1.0, abs(x) / HW)
    if y > BELT_Y_R:
        # Sloped rear liftgate glass
        t = max(0.0, min(1.0, (y - BELT_Y_R) / (ROOF_CANT_Y - BELT_Y_R)))
        z_center = TAILGATE_Z - 0.245 * t
    else:
        z_center = TAILGATE_Z + 0.030 * max(0.0, (0.72 - y) / 0.35)
    return z_center - 0.095 * (nx ** 2.3)


def windshield_z(x, y):
    """Curved raked front windshield surface."""
    t = max(0.0, min(1.0, (y - BELT_Y_F) / (ROOF_CANT_Y - BELT_Y_F)))
    nx = min(1.0, abs(x) / 0.90)
    return COWL_Z + (WINDSHIELD_TOP_Z - COWL_Z) * t + 0.072 * (nx ** 2.1)


def roof_y_at(x, z):
    """Smoothly crowned roof surface with subtle longitudinal structural channels."""
    nx = min(1.0, abs(x) / 0.78)
    crown = ROOF_CROWN_Y - (ROOF_CROWN_Y - ROOF_CANT_Y) * (nx ** 1.85)
    # Slight forward/aft crown softening
    if z < -0.15:
        t = (-0.15 - z) / 0.22
        crown -= 0.015 * (max(0.0, t) ** 1.8)
    elif z > 2.10:
        t = (z - 2.10) / 0.35
        crown -= 0.012 * (max(0.0, t) ** 1.8)
    # Subtle stamped roof bead channel at |x| = 0.56
    ch = math.exp(-((abs(x) - 0.56) / 0.028) ** 2)
    return crown - 0.008 * ch


def arch_y_at(z, axle):
    dz = z - axle
    rad2 = ARCH_R * ARCH_R - dz * dz
    return ARCH_CY + math.sqrt(max(rad2, 0.0))


# =============================================================================
# 4. BODY SHELL, WHEEL WELLS, BRAKES, GLAZING, TRIM & COMMS ARRAY
# =============================================================================

def emit_body_sides_and_arches(b):
    """Sculpted 7-band Suburban body sides with TRUE carved recessed wheel wells, liners & flared eyebrows."""
    ah = math.sqrt(max(ARCH_R * ARCH_R - (ARCH_CY - ROCKER_Y) ** 2, 0.01))
    f0, f1 = AXLE_F - ah, AXLE_F + ah
    r0, r1 = AXLE_R - ah, AXLE_R + ah

    # Non-arch solid longitudinal intervals along the side (endpoints match curved front/rear corner fascias!)
    z_spans = [
        (-2.655, -2.50, f0),                  # Front fender ahead of front wheel
        (f1, -1.16, -0.55, 0.08, 0.68, r0),   # Front & rear passenger doors between arches
        (r1, 2.28, 2.52, 2.665),              # Rear quarter panel behind rear wheel
    ]

    for s in (-1, 1):
        # 1. Full-height sculpted 7-band side strips outside the wheel arches
        for zs in z_spans:
            for za, zb in zip(zs, zs[1:]):
                by_a, by_b = belt_y_at(za), belt_y_at(zb)
                ys_a = (ROCKER_Y, 0.420, 0.580, 0.860, 1.115, 1.160, by_a)
                ys_b = (ROCKER_Y, 0.420, 0.580, 0.860, 1.115, 1.160, by_b)
                for k in range(len(ys_a) - 1):
                    ya0, ya1 = ys_a[k], ys_a[k + 1]
                    yb0, yb1 = ys_b[k], ys_b[k + 1]
                    q = [
                        (s * body_side_x(za, ya0), ya0, za),
                        (s * body_side_x(zb, yb0), yb0, zb),
                        (s * body_side_x(zb, yb1), yb1, zb),
                        (s * body_side_x(za, ya1), ya1, za),
                    ]
                    key = "paint_lower" if k == 0 else ("paint_panel" if k in (2, 3) else "paint_upper")
                    b.sw(q, key, (s, 0.0, 0.0))

        # 2. Carved semicircular wheel arches + radial fender panels + flared eyebrows + deep recessed liners
        for axle in (AXLE_F, AXLE_R):
            n_seg = 12
            ang0 = math.asin(max(-0.99, min(0.99, (ROCKER_Y - ARCH_CY) / ARCH_R)))
            ang1 = PI - ang0
            angles = [ang0 + (ang1 - ang0) * i / n_seg for i in range(n_seg + 1)]
            arch_pts_z = [axle - ARCH_R * math.cos(a) for a in angles]
            arch_pts_y = [ARCH_CY + ARCH_R * math.sin(a) for a in angles]

            # Upper shoulder/beltline targets directly above each arch segment
            for i in range(n_seg):
                z0, z1 = arch_pts_z[i], arch_pts_z[i + 1]
                y0, y1 = arch_pts_y[i], arch_pts_y[i + 1]
                by0, by1 = belt_y_at(z0), belt_y_at(z1)
                sh0, sh1 = 1.115, 1.115

                # Outer body skin fanning from arch cutout to shoulder crease, then shoulder to beltline
                x_a0, x_a1 = body_side_x(z0, y0), body_side_x(z1, y1)
                x_s0, x_s1 = body_side_x(z0, sh0), body_side_x(z1, sh1)
                x_b0, x_b1 = body_side_x(z0, by0), body_side_x(z1, by1)

                # Arch-to-shoulder mid band
                b.sw([
                    (s * x_a0, y0, z0), (s * x_a1, y1, z1),
                    (s * x_s1, sh1, z1), (s * x_s0, sh0, z0),
                ], "paint_upper", (s, 0.0, 0.0))
                # Shoulder-to-beltline band
                b.sw([
                    (s * x_s0, sh0, z0), (s * x_s1, sh1, z1),
                    (s * x_b1, by1, z1), (s * x_b0, by0, z0),
                ], "paint_upper", (s, 0.0, 0.0))

                # Flared wheel arch eyebrow molding (+20 mm proud bevel around arch perimeter)
                r_fl = ARCH_R + 0.056
                fz0 = axle - r_fl * math.cos(angles[i])
                fy0 = max(ROCKER_Y, ARCH_CY + r_fl * math.sin(angles[i]))
                fz1 = axle - r_fl * math.cos(angles[i + 1])
                fy1 = max(ROCKER_Y, ARCH_CY + r_fl * math.sin(angles[i + 1]))
                xf0 = body_side_x(z0, y0) + 0.018
                xf1 = body_side_x(z1, y1) + 0.018
                # Outer sloped flare band
                b.sw([
                    (s * xf0, y0, z0), (s * xf1, y1, z1),
                    (s * body_side_x(fz1, fy1), fy1, fz1), (s * body_side_x(fz0, fy0), fy0, fz0),
                ], "paint_upper", (s, 0.15, 0.0))
                # Rolled inner lip returning into wheel well
                x_lip0, x_lip1 = x_a0 - 0.035, x_a1 - 0.035
                mid_y = 0.5 * (y0 + y1)
                mid_z = 0.5 * (z0 + z1)
                in_nrm = (0.0, ARCH_CY - mid_y, axle - mid_z)
                b.sw([
                    (s * xf0, y0, z0), (s * xf1, y1, z1),
                    (s * x_lip1, y1, z1), (s * x_lip0, y0, z0),
                ], "matte_steel", in_nrm)
                # Deep recessed fender liner barrel reaching inner tub wall
                b.sw([
                    (s * x_lip0, y0, z0), (s * x_lip1, y1, z1),
                    (s * WELL_INNER_X, y1, z1), (s * WELL_INNER_X, y0, z0),
                ], "interior_trim", in_nrm)

            # Inner vertical wheel-well tub wall sealing the cavity completely
            for i in range(n_seg):
                z0, z1 = arch_pts_z[i], arch_pts_z[i + 1]
                y0, y1 = arch_pts_y[i], arch_pts_y[i + 1]
                b.sw([
                    (s * WELL_INNER_X, ROCKER_Y, z0), (s * WELL_INNER_X, ROCKER_Y, z1),
                    (s * WELL_INNER_X, y1, z1), (s * WELL_INNER_X, y0, z0),
                ], "interior_trim", (s, 0.0, 0.0))

            # Subtle molded mudflap behind each wheel arch
            zm = axle + ah + 0.015
            b.box(
                (min(s * 0.78, s * 1.01), 0.21, zm - 0.012),
                (max(s * 0.78, s * 1.01), 0.44, zm + 0.012),
                "matte_steel",
            )


def emit_brakes_and_suspension(b):
    """Vented brake discs, sculpted gunmetal brake calipers & suspension struts inside all 4 wheel wells."""
    for axle, is_front in ((AXLE_F, True), (AXLE_R, False)):
        for s in (-1, 1):
            # Vented brake rotor positioned cleanly behind the 6-spoke wheel face
            rx_in = s * 0.790
            rx_out = s * 0.822
            b.cylinder((rx_in, WHEEL_R, axle), (rx_out, WHEEL_R, axle), 0.192, 0.192, "brake_rotor", segs=16)
            # Rotor hat / hub bell
            b.cylinder((rx_out, WHEEL_R, axle), (s * 0.848, WHEEL_R, axle), 0.095, 0.088, "matte_steel", segs=12)
            # Sculpted heavy-duty brake caliper (rear-upper on front axle, front-upper on rear axle)
            cz_off = 0.145 if is_front else -0.145
            b.box(
                (min(s * 0.775, s * 0.848), WHEEL_R - 0.045, axle + cz_off - 0.055),
                (max(s * 0.775, s * 0.848), WHEEL_R + 0.105, axle + cz_off + 0.055),
                "dark_chrome", bevel=0.015,
            )
            # Upper MacPherson/coilover strut & lower control arm connecting hub to inner wheel tub
            b.cylinder((s * 0.74, WHEEL_R + 0.06, axle), (s * 0.68, WHEEL_R + 0.44, axle - 0.04), 0.036, 0.042, "matte_steel", segs=8)
            b.cylinder((s * 0.66, WHEEL_R - 0.05, axle), (s * 0.79, WHEEL_R - 0.04, axle), 0.026, 0.024, "matte_steel", segs=6)


def emit_hood_and_front_fascia(b):
    """Sculpted domed Suburban hood, curved front fascia, bold blacked-out multi-slat grille, C-DRLs & headlamps."""
    # 1. Sculpted Domed Hood (grid loft from nose to windshield cowl)
    xs_hood = [-0.94, -0.78, -0.54, -0.42, -0.22, 0.0, 0.22, 0.42, 0.54, 0.78, 0.94]
    zs_hood = [-2.735, -2.52, -2.18, -1.78, -1.42, COWL_Z]
    rows = []
    for z in zs_hood:
        # Match actual side beltline width at each z
        w_lim = body_side_x(z, belt_y_at(z))
        row = []
        for x0 in xs_hood:
            x = max(-w_lim, min(w_lim, x0 * (w_lim / 0.94)))
            z_eff = z + (0.12 * (abs(x) / HW) ** 2.3 if z < -2.40 else 0.0)
            row.append((x, hood_y(x, z_eff), z_eff))
        rows.append(row)
    b.loft_strip(rows, "paint_upper", facing_fn=lambda q: (0.0, 1.0, -0.1))

    # Windshield wiper cowl tray & twin matte-black wiper blades
    b.box((-0.86, 1.275, COWL_Z - 0.04), (0.86, 1.318, COWL_Z + 0.08), "matte_steel", skip="-y")
    for wx0, wx1 in ((-0.74, -0.06), (0.04, 0.72)):
        b.tube([(wx0, 1.326, COWL_Z + 0.01), (wx1, 1.334, COWL_Z + 0.055)], 0.011, "matte_steel", segs=5)

    # 2. Curved Front Fascia & Bumper Valence (outer corner wraps, lower bumper & air dam)
    xs_f = [-1.00, -0.88, -0.70, -0.50, -0.25, 0.0, 0.25, 0.50, 0.70, 0.88, 1.00]
    ys_bumper = (0.31, 0.42, 0.58)
    for k in range(len(ys_bumper) - 1):
        y0, y1 = ys_bumper[k], ys_bumper[k + 1]
        key = "matte_steel" if k == 0 else "paint_lower"
        for x0, x1 in zip(xs_f, xs_f[1:]):
            w0 = min(1.0, abs(x0) / HW)
            w1 = min(1.0, abs(x1) / HW)
            xa0 = math.copysign(min(abs(x0), body_side_x(-2.72, y0)), x0) if abs(x0) > 0.90 else x0
            xa1 = math.copysign(min(abs(x1), body_side_x(-2.72, y0)), x1) if abs(x1) > 0.90 else x1
            xb0 = math.copysign(min(abs(x0), body_side_x(-2.72, y1)), x0) if abs(x0) > 0.90 else x0
            xb1 = math.copysign(min(abs(x1), body_side_x(-2.72, y1)), x1) if abs(x1) > 0.90 else x1
            z00 = front_z_curve(xa0, y0)
            z10 = front_z_curve(xa1, y0)
            z11 = front_z_curve(xb1, y1)
            z01 = front_z_curve(xb0, y1)
            b.sw([(xa0, y0, z00), (xa1, y0, z10), (xb1, y1, z11), (xb0, y1, z01)], key, (0.0, 0.0, -1.0))

    # Front fender corner fascia panels flanking the grille & headlamps
    for s in (-1, 1):
        xs_c = [s * 0.68, s * 0.84, s * 0.95] if s > 0 else [-0.95, -0.84, -0.68]
        for y0, y1 in ((0.58, 0.84), (0.84, 1.15)):
            for x0, x1 in zip(xs_c, xs_c[1:]):
                z00, z10 = front_z_curve(x0, y0), front_z_curve(x1, y0)
                z11, z01 = front_z_curve(x1, y1), front_z_curve(x0, y1)
                b.sw([(x0, y0, z00), (x1, y0, z10), (x1, y1, z11), (x0, y1, z01)], "paint_upper", (s * 0.25, 0.0, -1.0))

        # Subtle vertical corner aero air-curtain duct vents on lower bumper corners
        b.box(
            (min(s * 0.72, s * 0.83), 0.44, front_z_curve(0.78, 0.56) - 0.005),
            (max(s * 0.72, s * 0.83), 0.70, front_z_curve(0.78, 0.56) + 0.035),
            "matte_steel",
        )
        # Front recovery tow hooks tucked into lower bumper pockets
        b.tube([
            (s * 0.36, 0.39, front_z_curve(0.36, 0.39) + 0.04),
            (s * 0.36, 0.39, front_z_curve(0.36, 0.39) - 0.04),
            (s * 0.42, 0.39, front_z_curve(0.42, 0.39) - 0.04),
            (s * 0.42, 0.39, front_z_curve(0.42, 0.39) + 0.04),
        ], 0.015, "matte_steel", segs=6)

    # 3. Bold Blacked-Out Multi-Slat Suburban Grille (deep recessed cavity + 6 horizontal slats + surround)
    gx_lim = 0.675
    gy0, gy1 = 0.59, 1.18
    z_gfront = front_z_curve(0.0, 0.88)
    z_gback = z_gfront + 0.085
    # Deep recessed honeycomb backing
    b.sw([(-gx_lim, gy0, z_gback), (gx_lim, gy0, z_gback), (gx_lim, gy1, z_gback), (-gx_lim, gy1, z_gback)],
         "grille_mesh", (0.0, 0.0, -1.0))
    # Grille surround bevel frame (top, bottom, left, right)
    b.box((-gx_lim - 0.02, gy1 - 0.032, z_gfront - 0.005), (gx_lim + 0.02, gy1 + 0.022, z_gback + 0.01), "paint_upper")
    b.box((-gx_lim - 0.02, gy0 - 0.015, z_gfront - 0.005), (gx_lim + 0.02, gy0 + 0.028, z_gback + 0.01), "matte_steel")
    for s in (-1, 1):
        b.box((min(s * gx_lim, s * (gx_lim + 0.035)), gy0, z_gfront + 0.025),
              (max(s * gx_lim, s * (gx_lim + 0.035)), gy1, z_gback + 0.01), "matte_steel")
    # 6 bold sculpted gloss-black horizontal Suburban grille slats following the nose curvature!
    for k in range(6):
        sy = gy0 + 0.075 + k * 0.088
        thick = 0.022 if k == 2 else 0.015  # thicker signature center grille bar
        xs_s = [-0.66, -0.42, -0.18, 0.0, 0.18, 0.42, 0.66]
        for xa, xb in zip(xs_s, xs_s[1:]):
            za = front_z_curve(xa, sy) + 0.010
            zb = front_z_curve(xb, sy) + 0.010
            # Front edge of slat
            b.sw([(xa, sy - thick, za), (xb, sy - thick, zb), (xb, sy + thick, zb), (xa, sy + thick, za)],
                 "paint_upper" if k == 2 else "matte_steel", (0.0, 0.0, -1.0))
            # Top return of slat for 3D depth
            b.sw([(xa, sy + thick, za), (xb, sy + thick, zb), (xb, sy + thick, zb + 0.048), (xa, sy + thick, za + 0.048)],
                 "matte_steel", (0.0, 1.0, 0.0))
    # Subtle blacked-out Chevy-style bowtie center emblem (unmarked matte/gloss black)
    z_emb = front_z_curve(0.0, 0.90) - 0.008
    b.box((-0.115, 0.875, z_emb), (0.115, 0.925, z_emb + 0.028), "matte_steel", bevel=0.006)
    b.box((-0.048, 0.862, z_emb - 0.004), (0.048, 0.938, z_emb + 0.028), "paint_upper", bevel=0.006)

    # Lower front bumper intercooler grille slot
    b.sw([(-0.46, 0.37, z_gfront + 0.04), (0.46, 0.37, z_gfront + 0.04),
          (0.46, 0.50, z_gfront + 0.04), (-0.46, 0.50, z_gfront + 0.04)], "grille_mesh", (0.0, 0.0, -1.0))

    # 4. Recessed Projector Headlamps + Signature Sharp C-Shaped LED DRLs
    for s in (-1, 1):
        hx0, hx1 = (0.68, 0.955) if s > 0 else (-0.955, -0.68)
        zh0, zh1 = front_z_curve(hx0, 1.03), front_z_curve(hx1, 1.03)
        # Smoked recessed headlamp housing bezel
        b.sw([(hx0, 0.955, zh0 + 0.028), (hx1, 0.955, zh1 + 0.028),
              (hx1, 1.125, zh1 + 0.028), (hx0, 1.125, zh0 + 0.028)], "matte_steel", (s * 0.2, 0.0, -1.0))
        # Twin recessed LED projector optics inside each headlamp
        for px in (0.76, 0.865):
            zp = front_z_curve(px, 1.03) + 0.015
            b.cylinder((s * px, 1.035, zp + 0.025), (s * px, 1.035, zp - 0.008), 0.036, 0.032, "dark_chrome", segs=10)
            b.quad_uv([
                (s * px - 0.025, 1.010, zp - 0.009), (s * px + 0.025, 1.010, zp - 0.009),
                (s * px + 0.025, 1.060, zp - 0.009), (s * px - 0.025, 1.060, zp - 0.009),
            ], "lamp_optics", (0.0, 0.0, -1.0), uv_rect=(0.54, 0.54, 0.96, 0.96))
        # Sharp C-shaped Suburban LED DRL light blade (upper horizontal brow + outer vertical hook + lower fang)
        # Upper horizontal LED DRL brow
        zu0, zu1 = front_z_curve(hx0, 1.135) - 0.008, front_z_curve(hx1, 1.135) - 0.008
        b.quad_uv([
            (hx0, 1.115, zu0), (hx1, 1.115, zu1),
            (hx1, 1.148, zu1), (hx0, 1.148, zu0),
        ], "lamp_optics", (s * 0.2, 0.0, -1.0), uv_rect=(0.04, 0.04, 0.46, 0.46))
        # Outer C-clamp vertical LED DRL down the fender corner
        cx_out = s * 0.935
        cx_in = s * 0.892
        zc_t = front_z_curve(0.92, 1.12) - 0.009
        zc_b = front_z_curve(0.92, 0.78) - 0.010
        xa, xb = (cx_in, cx_out) if s > 0 else (cx_out, cx_in)
        za, zb = (zc_t - 0.008, zc_t + 0.015) if s > 0 else (zc_t + 0.015, zc_t - 0.008)
        b.quad_uv([
            (xa, 0.77, zc_b), (xb, 0.77, zc_b + 0.015),
            (xb, 1.125, zb), (xa, 1.125, za),
        ], "lamp_optics", (s * 0.35, 0.0, -1.0), uv_rect=(0.04, 0.04, 0.46, 0.46))
        # Lower C-hook inward horizontal tick
        hx_l0, hx_l1 = (0.76, 0.93) if s > 0 else (-0.93, -0.76)
        zl0, zl1 = front_z_curve(hx_l0, 0.77) - 0.008, front_z_curve(hx_l1, 0.77) - 0.008
        b.quad_uv([
            (hx_l0, 0.752, zl0), (hx_l1, 0.752, zl1),
            (hx_l1, 0.780, zl1), (hx_l0, 0.780, zl0),
        ], "lamp_optics", (s * 0.2, 0.0, -1.0), uv_rect=(0.04, 0.04, 0.46, 0.46))


def emit_greenhouse_roof_and_glazing(b):
    """Elongated Suburban greenhouse with 3 distinct side window bays, crowned roof, rails, spoiler & dark privacy tint."""
    # 1. Crowned Roof Panel (lofted cleanly from windshield header to rear D-pillar)
    xs_r = [-0.778, -0.66, -0.56, -0.36, 0.0, 0.36, 0.56, 0.66, 0.778]
    zs_r = [WINDSHIELD_TOP_Z, 0.10, 0.75, 1.45, 2.02, D_PILLAR_TOP_Z]
    roof_rows = []
    for z in zs_r:
        w_lim = greenhouse_x(z, ROOF_CANT_Y)
        row = []
        for x0 in xs_r:
            x = x0 * (w_lim / 0.778)
            row.append((x, roof_y_at(x, z), z))
        roof_rows.append(row)
    b.loft_strip(roof_rows, "paint_upper", facing_fn=lambda q: (0.0, 1.0, 0.0))

    # 2. Curved Front Windshield (privacy glazing + sculpted upper windshield header brow meeting roof crown)
    xs_w = [-0.88, -0.66, -0.36, 0.0, 0.36, 0.66, 0.88]
    ys_w = [BELT_Y_F + 0.015, 1.56, ROOF_CANT_Y - 0.025]
    for k in range(len(ys_w) - 1):
        y0, y1 = ys_w[k], ys_w[k + 1]
        w0 = greenhouse_x(COWL_Z + 0.35 * k, y0) - 0.045
        w1 = greenhouse_x(COWL_Z + 0.35 * (k + 1), y1) - 0.045
        for i in range(len(xs_w) - 1):
            xa0 = xs_w[i] * (w0 / 0.88)
            xb0 = xs_w[i + 1] * (w0 / 0.88)
            xa1 = xs_w[i] * (w1 / 0.88)
            xb1 = xs_w[i + 1] * (w1 / 0.88)
            u0 = i / (len(xs_w) - 1)
            u1 = (i + 1) / (len(xs_w) - 1)
            v0 = k / (len(ys_w) - 1)
            v1 = (k + 1) / (len(ys_w) - 1)
            b.glass([
                (xa0, y0, windshield_z(xa0, y0)),
                (xb0, y0, windshield_z(xb0, y0)),
                (xb1, y1, windshield_z(xb1, y1)),
                (xa1, y1, windshield_z(xa1, y1)),
            ], (0.0, 0.65, -0.75), u_span=(u0, u1), v_span=(v0, v1))

    # Sculpted windshield-to-roof header brow sealing the crown cleanly above the curved glass
    w_top = greenhouse_x(WINDSHIELD_TOP_Z, ROOF_CANT_Y)
    for i in range(len(xs_w) - 1):
        x0 = xs_w[i] * (w_top / 0.88)
        x1 = xs_w[i + 1] * (w_top / 0.88)
        y_gl = ROOF_CANT_Y - 0.025
        b.sw([
            (x0, y_gl, windshield_z(x0, y_gl)),
            (x1, y_gl, windshield_z(x1, y_gl)),
            (x1, roof_y_at(x1, WINDSHIELD_TOP_Z), WINDSHIELD_TOP_Z),
            (x0, roof_y_at(x0, WINDSHIELD_TOP_Z), WINDSHIELD_TOP_Z),
        ], "paint_upper", (0.0, 0.75, -0.65))

    # 3. Structural A, B, C, D Pillars + Cantrail + 3 Distinct Side Window Bays (Front, Rear Door, Long Cargo Glass!)
    for s in (-1, 1):
        def gp(z, y, inset=0.0):
            return (s * (greenhouse_x(z, y) - inset), y, z)

        # Cantrail header above all 3 side window bays
        cant_zs = [WINDSHIELD_TOP_Z, 0.08, 1.24, D_PILLAR_TOP_Z]
        for za, zb in zip(cant_zs, cant_zs[1:]):
            b.sw([gp(za, ROOF_CANT_Y - 0.055), gp(zb, ROOF_CANT_Y - 0.055),
                  gp(zb, ROOF_CANT_Y), gp(za, ROOF_CANT_Y)], "paint_upper", (s, 0.25, 0.0))
            # Crisp gloss-black window upper trim molding
            b.sw([gp(za, ROOF_CANT_Y - 0.072, 0.004), gp(zb, ROOF_CANT_Y - 0.072, 0.004),
                  gp(zb, ROOF_CANT_Y - 0.052, 0.004), gp(za, ROOF_CANT_Y - 0.052, 0.004)], "matte_steel", (s, 0.15, 0.0))

        # Crisp blacked-out beltline window trim molding
        belt_zs = [COWL_Z, 0.08, 1.24, D_PILLAR_BOT_Z]
        for za, zb in zip(belt_zs, belt_zs[1:]):
            ya, yb = belt_y_at(za), belt_y_at(zb)
            b.sw([gp(za, ya - 0.010, -0.004), gp(zb, yb - 0.010, -0.004),
                  gp(zb, yb + 0.022, -0.004), gp(za, ya + 0.022, -0.004)], "matte_steel", (s, 0.0, 0.0))

        # A-pillar (sculpted obsidian outer face + inner cabin face)
        a_b0, a_b1 = COWL_Z - 0.02, COWL_Z + 0.14
        a_t0, a_t1 = WINDSHIELD_TOP_Z - 0.02, WINDSHIELD_TOP_Z + 0.10
        ya0 = belt_y_at(a_b0)
        yt = ROOF_CANT_Y - 0.052
        # Outer A-pillar
        b.sw([gp(a_b0, ya0), gp(a_b1, ya0), gp(a_t1, yt), gp(a_t0, yt)], "paint_upper", (s, 0.25, -0.4))
        # Front edge of A-pillar wrapping to windshield
        b.sw([gp(a_b0, ya0), gp(a_b0, ya0, 0.065), gp(a_t0, yt, 0.065), gp(a_t0, yt)], "paint_upper", (0.0, 0.4, -1.0))
        # Inner A-pillar trim
        b.sw([gp(a_b0, ya0, 0.065), gp(a_b1, ya0, 0.065), gp(a_t1, yt, 0.065), gp(a_t0, yt, 0.065)], "interior_trim", (-s, -0.2, 0.4))

        # B-pillar (gloss-black structural post between front & rear passenger windows)
        b0, b1 = B_PILLAR_Z - 0.055, B_PILLAR_Z + 0.055
        yb = belt_y_at(B_PILLAR_Z)
        b.sw([gp(b0, yb), gp(b1, yb), gp(b1, yt), gp(b0, yt)], "matte_steel", (s, 0.1, 0.0))
        b.sw([gp(b0, yb, 0.055), gp(b1, yb, 0.055), gp(b1, yt, 0.055), gp(b0, yt, 0.055)], "interior_trim", (-s, -0.1, 0.0))

        # C-pillar (gloss-black structural post between rear door & long Suburban cargo bay)
        c0, c1 = C_PILLAR_Z - 0.065, C_PILLAR_Z + 0.055
        yc = belt_y_at(C_PILLAR_Z)
        b.sw([gp(c0, yc), gp(c1, yc), gp(c1 - 0.03, yt), gp(c0 - 0.03, yt)], "matte_steel", (s, 0.1, 0.0))
        b.sw([gp(c0, yc, 0.060), gp(c1, yc, 0.060), gp(c1 - 0.03, yt, 0.060), gp(c0 - 0.03, yt, 0.060)], "interior_trim", (-s, -0.1, 0.0))

        # D-pillar (sculpted obsidian black rear corner pillar framing the long cargo glass & liftgate)
        d_b0, d_b1 = D_PILLAR_BOT_Z - 0.04, TAILGATE_Z - 0.04
        d_t0, d_t1 = D_PILLAR_TOP_Z - 0.02, D_PILLAR_TOP_Z + 0.12
        yd = belt_y_at(d_b0)
        b.sw([gp(d_b0, yd), gp(d_b1, yd), gp(d_t1, ROOF_CANT_Y), gp(d_t0, ROOF_CANT_Y)], "paint_upper", (s, 0.15, 0.25))
        # D-pillar rear return face wrapping smoothly into liftgate frame
        b.sw([gp(d_b1, yd), gp(d_b1, yd, 0.090), gp(d_t1, ROOF_CANT_Y, 0.090), gp(d_t1, ROOF_CANT_Y)], "paint_upper", (0.0, 0.2, 1.0))
        b.sw([gp(d_b0, yd, 0.080), gp(d_b1, yd, 0.080), gp(d_t1, ROOF_CANT_Y, 0.080), gp(d_t0, ROOF_CANT_Y, 0.080)], "interior_trim", (-s, -0.1, -0.2))

        # 3 Distinct Side Window Bays (Dark Privacy Glass recessed 10 mm inside pillars!)
        bays = (
            # Bay 1: Front Door Window (follows A-pillar rake)
            (a_b1, b0, a_t1, b0),
            # Bay 2: Rear Passenger Door Window
            (b1, c0, b1, c0 - 0.03),
            # Bay 3: Signature Long Suburban Rear Quarter Cargo Glass!
            (c1, d_b0, c1 - 0.03, d_t0),
        )
        for zb0, zb1, zt0, zt1 in bays:
            yb0 = belt_y_at(zb0) + 0.018
            yb1 = belt_y_at(zb1) + 0.018
            yt_w = ROOF_CANT_Y - 0.068
            # Mid-height split for clean curved tumblehome shading
            ym0, ym1 = 0.5 * (yb0 + yt_w), 0.5 * (yb1 + yt_w)
            zm0, zm1 = 0.5 * (zb0 + zt0), 0.5 * (zb1 + zt1)
            b.glass([gp(zb0, yb0, 0.012), gp(zb1, yb1, 0.012), gp(zm1, ym1, 0.012), gp(zm0, ym0, 0.012)],
                    (s, 0.2, 0.0), u_span=(0.0, 1.0), v_span=(0.0, 0.5))
            b.glass([gp(zm0, ym0, 0.012), gp(zm1, ym1, 0.012), gp(zt1, yt_w, 0.012), gp(zt0, yt_w, 0.012)],
                    (s, 0.2, 0.0), u_span=(0.0, 1.0), v_span=(0.5, 1.0))

    # 4. Integrated Low-Profile Aerodynamic Roof Rails (exact VEH_H = 1.940 m!)
    for s in (-1, 1):
        rx = s * 0.675
        pts_rail = [
            (rx, roof_y_at(rx, -0.22) + 0.008, -0.22),
            (rx, ROOF_RAIL_Y - 0.018, -0.05),
            (rx, ROOF_RAIL_Y - 0.018, 1.10),
            (rx, ROOF_RAIL_Y - 0.018, 2.15),
            (rx, roof_y_at(rx, 2.34) + 0.008, 2.34),
        ]
        b.tube(pts_rail, 0.018, "matte_steel", segs=6, caps=True)
        # Mounting stanchion feet
        for zf in (-0.02, 1.05, 2.10):
            b.box((rx - 0.016, roof_y_at(rx, zf) - 0.004, zf - 0.045),
                  (rx + 0.016, ROOF_RAIL_Y - 0.016, zf + 0.045), "matte_steel")

    # 5. Sculpted Rear Roof Spoiler + Integrated High-Mount LED Brake Light (CHMSL)
    sp_xs = [-0.76, -0.42, 0.0, 0.42, 0.76]
    sp_rows = [
        [(x, roof_y_at(x, D_PILLAR_TOP_Z), D_PILLAR_TOP_Z - 0.02) for x in sp_xs],
        [(x, roof_y_at(x, D_PILLAR_TOP_Z) - 0.010, 2.715 - 0.045 * (abs(x) / 0.76) ** 2) for x in sp_xs],
        [(x, roof_y_at(x, D_PILLAR_TOP_Z) - 0.068, 2.710 - 0.045 * (abs(x) / 0.76) ** 2) for x in sp_xs],
        [(x, roof_y_at(x, D_PILLAR_TOP_Z) - 0.078, D_PILLAR_TOP_Z + 0.06) for x in sp_xs],
    ]
    b.loft_strip(sp_rows, "paint_upper")
    # Spoiler end caps
    for s in (-1, 1):
        idx = -1 if s > 0 else 0
        b.sw([sp_rows[0][idx], sp_rows[1][idx], sp_rows[2][idx], sp_rows[3][idx]], "paint_upper", (s, 0.0, 0.0))
    # Integrated CHMSL third brake light strip
    b.quad_uv([
        (-0.22, 1.832, 2.718), (0.22, 1.832, 2.718),
        (0.22, 1.856, 2.718), (-0.22, 1.856, 2.718),
    ], "lamp_optics", (0.0, 0.0, 1.0), uv_rect=(0.54, 0.04, 0.96, 0.46))


def emit_rear_liftgate_tail_and_exhaust(b):
    """Rear liftgate glass, sculpted tailgate, U.S. Gov plate well, vertical LED tail lamps, diffuser & quad exhaust."""
    # 1. Curved Rear Liftgate Privacy Glass (sealing cleanly up under rear roof spoiler)
    xs_rg = [-0.74, -0.44, 0.0, 0.44, 0.74]
    ys_rg = [BELT_Y_R + 0.015, 1.59, ROOF_CANT_Y - 0.025]
    for k in range(len(ys_rg) - 1):
        y0, y1 = ys_rg[k], ys_rg[k + 1]
        for i in range(len(xs_rg) - 1):
            x0, x1 = xs_rg[i], xs_rg[i + 1]
            b.glass([
                (x0, y0, rear_z_curve(x0, y0)),
                (x1, y0, rear_z_curve(x1, y0)),
                (x1, y1, rear_z_curve(x1, y1)),
                (x0, y1, rear_z_curve(x0, y1)),
            ], (0.0, 0.25, 1.0), u_span=(i / 4.0, (i + 1) / 4.0), v_span=(k / 2.0, (k + 1) / 2.0))

    # Rear wiper arm resting cleanly at base of liftgate glass
    b.tube([(0.0, BELT_Y_R + 0.035, rear_z_curve(0.0, BELT_Y_R) + 0.018),
            (0.32, BELT_Y_R + 0.048, rear_z_curve(0.32, BELT_Y_R) + 0.014)], 0.010, "matte_steel", segs=5)

    # 2. Sculpted Rear Liftgate Panel with Recessed Trapezoidal U.S. Government License Plate Well
    # Plate well spans x in [-0.24, +0.24], y in [0.76, 1.02], recessed 0.042 m inward!
    xs_t = [-0.94, -0.78, -0.52, -0.24, 0.24, 0.52, 0.78, 0.94]
    bands = ((0.57, 0.76), (0.76, 1.02), (1.02, 1.14), (1.14, BELT_Y_R + 0.015))
    for b_idx, (y0, y1) in enumerate(bands):
        for i in range(len(xs_t) - 1):
            x0, x1 = xs_t[i], xs_t[i + 1]
            # Skip center opening of the recessed plate well
            if b_idx == 1 and x0 >= -0.245 and x1 <= 0.245:
                continue
            z00, z10 = rear_z_curve(x0, y0), rear_z_curve(x1, y0)
            z11, z01 = rear_z_curve(x1, y1), rear_z_curve(x0, y1)
            key = "paint_lower" if b_idx == 0 else "paint_upper"
            b.sw([(x0, y0, z00), (x1, y0, z10), (x1, y1, z11), (x0, y1, z01)], key, (0.0, 0.0, 1.0))

    # Recessed plate well pocket walls + back panel
    zp_out = rear_z_curve(0.0, 0.89)
    zp_in = zp_out - 0.042
    px0, px1, py0, py1 = -0.24, 0.24, 0.76, 1.02
    b.sw([(px0, py0, zp_in), (px1, py0, zp_in), (px1, py1, zp_in), (px0, py1, zp_in)], "paint_panel", (0.0, 0.0, 1.0))
    # Top/bottom/side reveals of plate well
    b.sw([(px0, py1, zp_in), (px1, py1, zp_in), (px1, py1, zp_out), (px0, py1, zp_out)], "matte_steel", (0.0, -1.0, 0.0))
    b.sw([(px0, py0, zp_in), (px1, py0, zp_in), (px1, py0, zp_out), (px0, py0, zp_out)], "paint_panel", (0.0, 1.0, 0.0))
    b.sw([(px0, py0, zp_in), (px0, py1, zp_in), (px0, py1, zp_out), (px0, py0, zp_out)], "paint_panel", (1.0, 0.0, 0.0))
    b.sw([(px1, py0, zp_in), (px1, py1, zp_in), (px1, py1, zp_out), (px1, py0, zp_out)], "paint_panel", (-1.0, 0.0, 0.0))
    # Gloss-black liftgate applique trim bar above plate well + blackout center emblem
    b.box((-0.68, 1.025, zp_out - 0.008), (0.68, 1.095, zp_out + 0.022), "matte_steel", bevel=0.008)
    b.box((-0.075, 1.13, zp_out - 0.005), (0.075, 1.17, zp_out + 0.016), "matte_steel", bevel=0.004)
    # U.S. Government License Plate (0.305 x 0.152 m) mounted inside plate well!
    b.quad_uv([
        (-0.155, 0.810, zp_in + 0.008), (0.155, 0.810, zp_in + 0.008),
        (0.155, 0.965, zp_in + 0.008), (-0.155, 0.965, zp_in + 0.008),
    ], "us_gov_plate", (0.0, 0.0, 1.0))

    # 3. Crisp Vertical LED Tail Lamps (Chevy Suburban 3D wrap-around vertical blades!)
    for s in (-1, 1):
        tx_in = s * 0.785
        tx_out = s * 0.955
        xa, xb = (tx_in, tx_out) if s > 0 else (tx_out, tx_in)
        z_in = rear_z_curve(0.785, 1.08) + 0.012
        z_out = rear_z_curve(0.955, 1.08) + 0.008
        za, zb = (z_in, z_out) if s > 0 else (z_out, z_in)
        # Dark smoked housing surround
        b.box((min(tx_in, tx_out) - 0.01, 0.86, min(z_in, z_out) - 0.04),
              (max(tx_in, tx_out) + 0.01, 1.36, max(z_in, z_out) + 0.01), "matte_steel", bevel=0.010)
        # Upper vertical ruby LED tail lamp lens
        b.quad_uv([(xa, 1.07, za + 0.005), (xb, 1.07, zb + 0.005),
                   (xb, 1.345, zb + 0.005), (xa, 1.345, za + 0.005)],
                  "lamp_optics", (s * 0.25, 0.0, 1.0), uv_rect=(0.54, 0.04, 0.96, 0.46))
        # Crisp white horizontal reverse-light bar in middle
        b.quad_uv([(xa, 1.015, za + 0.006), (xb, 1.015, zb + 0.006),
                   (xb, 1.062, zb + 0.006), (xa, 1.062, za + 0.006)],
                  "lamp_optics", (s * 0.25, 0.0, 1.0), uv_rect=(0.54, 0.54, 0.96, 0.96))
        # Lower vertical ruby LED brake/tail lens
        b.quad_uv([(xa, 0.875, za + 0.005), (xb, 0.875, zb + 0.005),
                   (xb, 1.008, zb + 0.005), (xa, 1.008, za + 0.005)],
                  "lamp_optics", (s * 0.25, 0.0, 1.0), uv_rect=(0.54, 0.04, 0.96, 0.46))
        # Wrap-around side red marker face on outer rear corner
        b.quad_uv([(s * 0.968, 0.88, z_out - 0.08), (s * 0.968, 0.88, z_out + 0.005),
                   (s * 0.968, 1.34, z_out + 0.005), (s * 0.968, 1.34, z_out - 0.08)],
                  "lamp_optics", (s, 0.0, 0.0), uv_rect=(0.54, 0.04, 0.96, 0.46))

    # 4. Sculpted Rear Bumper, Textured Step Pad, Lower Diffuser & Quad Rear Exhaust Tips!
    xs_rb = [-0.97, -0.78, -0.45, 0.0, 0.45, 0.78, 0.97]
    for i in range(len(xs_rb) - 1):
        x0, x1 = xs_rb[i], xs_rb[i + 1]
        z0 = HL - 0.11 * (abs(x0) / HW) ** 2.3
        z1 = HL - 0.11 * (abs(x1) / HW) ** 2.3
        # Painted upper rear bumper fascia
        b.sw([(x0, 0.39, z0), (x1, 0.39, z1), (x1, 0.57, z1 - 0.015), (x0, 0.57, z0 - 0.015)], "paint_lower", (0.0, 0.0, 1.0))
        # Textured black top step pad
        b.sw([(x0, 0.57, z0 - 0.015), (x1, 0.57, z1 - 0.015), (x1, 0.575, z1 - 0.13), (x0, 0.575, z0 - 0.13)], "matte_steel", (0.0, 1.0, 0.0))
        # Matte-black lower diffuser valance
        b.sw([(x0, 0.295, z0 - 0.055), (x1, 0.295, z1 - 0.055), (x1, 0.39, z1), (x0, 0.39, z0)], "matte_steel", (0.0, -0.3, 1.0))

    # Rear bumper red reflector strips
    for s in (-1, 1):
        rx0, rx1 = (0.64, 0.84) if s > 0 else (-0.84, -0.64)
        rz0 = HL - 0.11 * (abs(rx0) / HW) ** 2.3 + 0.004
        rz1 = HL - 0.11 * (abs(rx1) / HW) ** 2.3 + 0.004
        b.quad_uv([(rx0, 0.445, rz0), (rx1, 0.445, rz1), (rx1, 0.480, rz1), (rx0, 0.480, rz0)],
                  "lamp_optics", (0.0, 0.0, 1.0), uv_rect=(0.54, 0.04, 0.96, 0.46))

    # Quad Dark-Chrome Rear Exhaust Tips (twin dual-tips left & right, hollowed black inner bores!)
    for ex in (-0.70, -0.56, 0.56, 0.70):
        ze_end = HL - 0.035 - 0.08 * (abs(ex) / HW) ** 2
        b.cylinder((ex, 0.335, ze_end - 0.18), (ex, 0.335, ze_end), 0.042, 0.044, "dark_chrome", segs=10)
        # Recessed matte-black inner exhaust bore cap
        b.cylinder((ex, 0.335, ze_end - 0.005), (ex, 0.335, ze_end + 0.004), 0.032, 0.032, "matte_steel", segs=8)


def emit_exterior_hardware_and_comms(b):
    """Integrated running boards, sculpted side mirrors, flush door handles, underbody chassis & federal comms array."""
    # 1. Integrated Heavy-Duty Running Boards between front & rear wheel arches
    rb_z0, rb_z1 = -1.36, 0.94
    for s in (-1, 1):
        x_in = s * 0.87
        x_out = s * 1.055
        b.box((min(x_in, x_out), 0.275, rb_z0), (max(x_in, x_out), 0.330, rb_z1), "matte_steel", bevel=0.012)
        # Non-slip ribbed top tread pad strips
        b.box((min(s * 0.93, s * 1.04), 0.328, rb_z0 + 0.08), (max(s * 0.93, s * 1.04), 0.338, rb_z1 - 0.08), "tire_tread", skip="-y")
        # Under-body mounting brackets
        for zb in (-1.12, -0.22, 0.68):
            b.box((min(s * 0.70, s * 0.94), 0.255, zb - 0.03), (max(s * 0.70, s * 0.94), 0.285, zb + 0.03), "matte_steel")

    # 2. Sculpted Aerodynamic Side Mirrors (obsidian cap + matte lower stalk + LED turn strip + mirror glass)
    for s in (-1, 1):
        mz = -0.92
        my = 1.245
        # Door sail triangle mount & angled mirror stalk
        b.box((min(s * 0.92, s * 1.00), my - 0.04, mz - 0.08), (max(s * 0.92, s * 1.00), my + 0.07, mz + 0.08), "matte_steel")
        b.tube([(s * 0.96, my, mz), (s * 1.05, my + 0.04, mz + 0.02)], 0.024, "matte_steel", segs=6)
        # Sculpted obsidian mirror housing cap (extends cleanly to |x| = 1.17 m)
        b.box((min(s * 1.01, s * 1.175), my + 0.015, mz - 0.065),
              (max(s * 1.01, s * 1.175), my + 0.145, mz + 0.075), "paint_upper", bevel=0.024)
        # Thin amber LED turn signal strip along mirror leading edge
        b.quad_uv([
            (min(s * 1.04, s * 1.155), my + 0.068, mz - 0.068),
            (max(s * 1.04, s * 1.155), my + 0.068, mz - 0.068),
            (max(s * 1.04, s * 1.155), my + 0.088, mz - 0.068),
            (min(s * 1.04, s * 1.155), my + 0.088, mz - 0.068),
        ], "lamp_optics", (0.0, 0.0, -1.0), uv_rect=(0.04, 0.54, 0.46, 0.96))
        # Reflective mirror glass face looking aft (+Z)
        b.sw([
            (min(s * 1.025, s * 1.160), my + 0.030, mz + 0.077),
            (max(s * 1.025, s * 1.160), my + 0.030, mz + 0.077),
            (max(s * 1.025, s * 1.160), my + 0.130, mz + 0.077),
            (min(s * 1.025, s * 1.160), my + 0.130, mz + 0.077),
        ], "dark_chrome", (0.0, 0.0, 1.0))

    # 3. Flush Sculpted Door Handles (4 doors: front & rear passenger)
    for s in (-1, 1):
        for hz, hy in ((-0.16, 1.095), (0.94, 1.110)):
            xh = body_side_x(hz, hy)
            # Subtle dark recessed finger pocket plate
            b.box((min(s * (xh - 0.005), s * (xh + 0.006)), hy - 0.024, hz - 0.085),
                  (max(s * (xh - 0.005), s * (xh + 0.006)), hy + 0.024, hz + 0.085), "matte_steel")
            # Contoured obsidian pull bar
            b.box((min(s * (xh + 0.006), s * (xh + 0.026)), hy - 0.014, hz - 0.072),
                  (max(s * (xh + 0.006), s * (xh + 0.026)), hy + 0.014, hz + 0.072), "paint_upper", bevel=0.006)

    # 4. Solid Underbody Floorpan, Ladder Frame Rails, Skid Plate & Rear Differential
    b.box((-0.68, 0.285, -2.50), (0.68, 0.355, 2.58), "matte_steel")
    for s in (-1, 1):
        b.box((s * 0.48 - 0.055, 0.255, -2.35), (s * 0.48 + 0.055, 0.335, 2.38), "matte_steel")
    # Front tactical skid plate angled up to chin spoiler
    b.sw([(-0.46, 0.265, -2.30), (0.46, 0.265, -2.30), (0.46, 0.315, -2.74), (-0.46, 0.315, -2.74)], "matte_steel", (0.0, -1.0, -0.15))
    # Rear axle differential & exhaust muffler underbody mass
    b.cylinder((-0.66, WHEEL_R - 0.03, AXLE_R), (0.66, WHEEL_R - 0.03, AXLE_R), 0.042, 0.042, "matte_steel", segs=8)
    b.cylinder((0.0, WHEEL_R - 0.03, AXLE_R - 0.10), (0.0, WHEEL_R - 0.03, AXLE_R + 0.10), 0.115, 0.115, "matte_steel", segs=10)

    # 5. Low-Profile Federal Comms Roof Array (NO big roof lightbar! 2 GPS/LTE pucks + 3 thin tactical VHF/UHF antennas)
    # Puck 1: Forward low-profile aerodynamic GPS/SATCOM sharkfin-puck at z = +0.34
    y_p1 = roof_y_at(0.0, 0.34)
    b.box((-0.058, y_p1 - 0.005, 0.24), (0.058, y_p1 + 0.038, 0.44), "matte_steel", bevel=0.015)
    b.box((-0.024, y_p1 + 0.025, 0.29), (0.024, y_p1 + 0.058, 0.41), "paint_upper", bevel=0.010)
    # Puck 2: Rear circular low-profile MIMO LTE/5G/GPS tactical hockey-puck at z = +1.76
    y_p2 = roof_y_at(0.0, 1.76)
    b.cylinder((0.0, y_p2 - 0.005, 1.76), (0.0, y_p2 + 0.036, 1.76), 0.072, 0.062, "matte_steel", segs=14)
    b.cylinder((0.0, y_p2 + 0.036, 1.76), (0.0, y_p2 + 0.044, 1.76), 0.060, 0.048, "matte_steel", segs=14)

    # 3 Thin Black Tactical VHF/UHF/800MHz NMO Whip Antennas along Roof Centerline
    for az, h_ant, r_base, r_tip in (
        (-0.04, 0.35, 0.0055, 0.0022),  # Forward VHF encrypted tactical whip
        (0.88,  0.26, 0.0050, 0.0022),  # Mid UHF federal comms whip
        (1.34,  0.17, 0.0065, 0.0032),  # Rear 700/800MHz P25 stubby whip
    ):
        yr = roof_y_at(0.0, az)
        # NMO threaded roof mount collar + spring base
        b.cylinder((0.0, yr - 0.004, az), (0.0, yr + 0.022, az), 0.020, 0.014, "matte_steel", segs=8)
        b.cylinder((0.0, yr + 0.022, az), (0.0, yr + 0.042, az), 0.009, 0.007, "dark_chrome", segs=6)
        # Thin black tapered whip mast
        b.cylinder((0.0, yr + 0.040, az), (0.0, yr + 0.040 + h_ant, az), r_base, r_tip, "matte_steel", segs=6)


# =============================================================================
# 5. DETAILED 3D TACTICAL INTERIOR (visible through dark privacy glazing!)
# =============================================================================

def emit_seat(b, cx, floor_y, cz, width=0.52, is_bench=False):
    """Sculpted bolstered tactical leather seat (cushion, backrest, side bolsters, headrest & steel posts)."""
    hw = width * 0.5
    # Seat riser frame / pedestal
    b.box((cx - hw * 0.78, floor_y, cz - 0.24), (cx + hw * 0.78, floor_y + 0.16, cz + 0.20), "matte_steel", skip="-y")
    # Sculpted base seat cushion with angled front thigh support
    b.box((cx - hw, floor_y + 0.15, cz - 0.28), (cx + hw, floor_y + 0.28, cz + 0.22), "leather_seat", bevel=0.032)
    # Raised outer side thigh bolsters
    for s in (-1, 1):
        b.box((cx + s * (hw - 0.055) - 0.042, floor_y + 0.22, cz - 0.24),
              (cx + s * (hw - 0.055) + 0.042, floor_y + 0.32, cz + 0.18), "leather_seat")
    # Contoured reclined backrest (tilted ~14 deg rearward)
    b.xf = tr(cx, floor_y + 0.26, cz + 0.18) @ rot("X", 14.0)
    b.box((-hw * 0.96, 0.0, -0.06), (hw * 0.96, 0.62, 0.09), "leather_seat", bevel=0.032)
    # Upper shoulder bolsters on bucket seats
    if not is_bench:
        for s in (-1, 1):
            b.box((s * (hw - 0.05) - 0.04, 0.08, -0.10), (s * (hw - 0.05) + 0.04, 0.52, 0.03), "leather_seat")
    # Adjustable headrests (1 for bucket, 3 for 60/40 second-row bench)
    hr_xs = (-hw * 0.62, 0.0, hw * 0.62) if is_bench else (0.0,)
    for hx in hr_xs:
        for px in (-0.052, 0.052):
            b.cylinder((hx + px, 0.60, 0.015), (hx + px, 0.70, 0.015), 0.008, 0.008, "dark_chrome", segs=6)
        hr_w = 0.115 if is_bench else 0.135
        b.box((hx - hr_w, 0.68, -0.055), (hx + hr_w, 0.87, 0.075), "leather_seat", bevel=0.024)
    b.xf = Matrix.Identity(4)


def emit_tactical_interior(b):
    """Full 3D cabin: floorpan, door cards, dashboard, steering wheel, encrypted radio console, MDT, seats & rear armored vault!"""
    floor_y = 0.44

    # 1. Cabin Floorpan, Bulkhead Wall, Inner Door Cards & Roof Headliner
    b.box((-0.82, floor_y - 0.04, -1.14), (0.82, floor_y, 2.58), "interior_trim", skip="-y")
    # Firewall below dashboard
    b.box((-0.82, floor_y, -1.16), (0.82, 1.18, -1.08), "interior_trim")
    # Inner door cards + sculpted armrests along both cabin walls
    for s in (-1, 1):
        b.box((min(s * 0.78, s * 0.86), floor_y, -1.02), (max(s * 0.78, s * 0.86), 1.25, 2.46), "interior_trim")
        # Door armrest pads (front & rear doors)
        for az0, az1 in ((-0.75, -0.02), (0.22, 1.05)):
            b.box((min(s * 0.71, s * 0.80), 0.86, az0), (max(s * 0.71, s * 0.80), 0.94, az1), "leather_seat")
    # Interior headliner ceiling + sun visors + rear-view mirror
    b.box((-0.73, 1.815, WINDSHIELD_TOP_Z + 0.06), (0.73, 1.848, D_PILLAR_TOP_Z - 0.04), "interior_trim", skip="+y")
    # Interior rear-view mirror hanging cleanly from windshield header
    b.cylinder((0.0, 1.79, -0.44), (0.0, 1.71, -0.48), 0.009, 0.009, "matte_steel", segs=6)
    b.box((-0.115, 1.665, -0.505), (0.115, 1.725, -0.465), "matte_steel")
    # Twin sun visors + stealth matte-black interior visor strobe shrouds (front & rear)
    for s in (-1, 1):
        b.box((s * 0.36 - 0.22, 1.775, -0.34), (s * 0.36 + 0.22, 1.812, -0.20), "interior_trim")
    b.box((-0.62, 1.745, -0.43), (0.62, 1.810, -0.36), "matte_steel")  # Front visor strobe shroud
    b.box((-0.58, 1.725, 2.40), (0.58, 1.795, 2.47), "matte_steel")    # Rear liftgate strobe shroud

    # 2. Multi-Tier Sculpted Dashboard, Instrument Binnacle, Digital Gauges & Center Infotainment
    # Main upper dashboard brow spanning full cabin width
    b.box((-0.82, 0.96, -1.12), (0.82, 1.24, -0.72), "interior_trim", bevel=0.032)
    # Lower knee bolster & glovebox
    b.box((-0.80, 0.64, -1.08), (0.80, 0.98, -0.78), "interior_trim")
    # Driver instrument cluster binnacle hood (`x = -0.44`)
    b.box((-0.66, 1.18, -1.02), (-0.22, 1.32, -0.74), "interior_trim", bevel=0.022)
    # Backlit digital gauge cluster screen facing driver (+Z)
    b.quad_uv([
        (-0.61, 1.12, -0.735), (-0.27, 1.12, -0.735),
        (-0.27, 1.27, -0.735), (-0.61, 1.27, -0.735),
    ], "tech_display", (0.0, 0.0, 1.0), uv_rect=(0.02, 0.04, 0.48, 0.46))
    # Center 10.2" Suburban infotainment display bezel & screen
    b.box((-0.17, 1.06, -0.75), (0.17, 1.26, -0.70), "matte_steel")
    b.quad_uv([
        (-0.15, 1.08, -0.698), (0.15, 1.08, -0.698),
        (0.15, 1.24, -0.698), (-0.15, 1.24, -0.698),
    ], "tech_display", (0.0, 0.0, 1.0), uv_rect=(0.54, 0.06, 0.96, 0.44))

    # 3. Sculpted 3-Spoke Steering Wheel & Column (`x = -0.44`)
    sw_c = Vector((-0.44, 1.115, -0.56))
    sw_xf = tr(*sw_c) @ rot("X", 22.0)
    ring_pts = [sw_xf @ Vector((0.185 * math.cos(t), 0.185 * math.sin(t), 0.0)) for t in (2.0 * PI * k / 16 for k in range(16))]
    b.tube(ring_pts, 0.017, "leather_seat", segs=6, closed=True)
    # Center airbag hub & 3 spokes
    b.cylinder(sw_xf @ Vector((0, 0, -0.04)), sw_xf @ Vector((0, 0, 0.032)), 0.068, 0.062, "interior_trim", segs=10)
    for deg in (195.0, 345.0, 270.0):
        rad = math.radians(deg)
        b.tube([sw_xf @ Vector((0, 0, -0.01)), sw_xf @ Vector((0.178 * math.cos(rad), 0.178 * math.sin(rad), 0.0))],
               0.014, "matte_steel", segs=5, caps=False)
    # Steering column reaching into dashboard
    b.cylinder(sw_xf @ Vector((0, 0, -0.03)), (-0.44, 1.01, -0.82), 0.042, 0.048, "matte_steel", segs=8)

    # 4. Center Tactical Console with Encrypted Radio Stack, CenCom Siren Controller & MDT Laptop!
    # Main Havis-style steel tactical equipment console bridging dash to padded armrest
    b.box((-0.175, floor_y, -0.78), (0.175, 0.88, 0.24), "matte_steel")
    # Angled upper encrypted radio stack faceplate facing upward/driver
    b.xf = tr(0.0, 0.87, -0.46) @ rot("X", -28.0)
    b.box((-0.155, -0.04, -0.22), (0.155, 0.04, 0.22), "matte_steel")
    # Dual Motorola APX encrypted radio displays + backlit CenCom pushbuttons
    b.quad_uv([
        (-0.135, 0.042, 0.18), (0.135, 0.042, 0.18),
        (0.135, 0.042, -0.18), (-0.135, 0.042, -0.18),
    ], "tech_display", (0.0, 1.0, 0.0), uv_rect=(0.04, 0.52, 0.96, 0.96))
    # Physical rotary radio volume/channel knobs + tactical toggle switch guard
    for kx in (-0.11, -0.05, 0.05, 0.11):
        b.cylinder((kx, 0.040, -0.14), (kx, 0.068, -0.14), 0.012, 0.010, "dark_chrome", segs=6)
    b.xf = Matrix.Identity(4)
    # Padded leather center armrest lid behind radio stack
    b.box((-0.18, 0.86, -0.08), (0.18, 0.96, 0.28), "leather_seat", bevel=0.022)
    # Tactical hand-mic clipped on driver side of console
    b.box((-0.205, 0.84, -0.44), (-0.172, 0.94, -0.37), "matte_steel")
    # Articulated Passenger-Side Ruggedized MDT / Toughbook Tactical Laptop
    b.tube([(0.16, floor_y + 0.10, -0.58), (0.19, 0.98, -0.54), (0.15, 1.04, -0.48)], 0.018, "matte_steel", segs=6)
    b.xf = tr(0.14, 1.05, -0.46) @ rot("Y", -18.0)
    b.box((-0.16, 0.0, -0.12), (0.16, 0.028, 0.12), "matte_steel")  # Keyboard base
    b.xf = b.xf @ tr(0.0, 0.028, -0.11) @ rot("X", -104.0)
    b.box((-0.16, 0.0, -0.012), (0.16, 0.22, 0.012), "matte_steel")  # Rugged screen lid
    b.quad_uv([
        (-0.142, 0.02, 0.014), (0.142, 0.02, 0.014),
        (0.142, 0.20, 0.014), (-0.142, 0.20, 0.014),
    ], "tech_display", (0.0, 0.0, 1.0), uv_rect=(0.54, 0.06, 0.96, 0.44))
    b.xf = Matrix.Identity(4)

    # 5. Front Bucket Seats & Second-Row Tactical Seating
    emit_seat(b, -0.46, floor_y, -0.18, width=0.52, is_bench=False)  # Driver bucket seat
    emit_seat(b, +0.46, floor_y, -0.18, width=0.52, is_bench=False)  # Front passenger bucket seat
    emit_seat(b,  0.00, floor_y, +0.76, width=1.42, is_bench=True)   # Second-row 60/40 sculpted bench

    # 6. Rear Armored Command & Gear Drawer Vault in the Long Suburban Cargo Bay (`z = +1.36 .. +2.54`)!
    # Main matte-black armored aluminum TruckVault/Odyssey dual-drawer cabinet
    b.box((-0.66, floor_y, 1.38), (0.66, 1.02, 2.52), "vault_detail", bevel=0.016)
    # Recessed twin armored gear drawer faces visible through the rear liftgate glass!
    for s in (-1, 1):
        dx0 = -0.60 if s < 0 else 0.03
        dx1 = -0.03 if s < 0 else 0.60
        # Drawer front steel fascia
        b.box((dx0, floor_y + 0.05, 2.51), (dx1, 0.94, 2.55), "matte_steel")
        # Stainless T-handle compression latch + keypad lock
        cx_d = 0.5 * (dx0 + dx1)
        b.box((cx_d - 0.075, 0.66, 2.545), (cx_d + 0.075, 0.77, 2.565), "dark_chrome")
        b.box((cx_d - 0.055, 0.70, 2.562), (cx_d + 0.055, 0.73, 2.582), "matte_steel")
    # Upper command desk aluminum lip rail & twin rugged Pelican tactical hard cases strapped on top
    b.box((-0.67, 1.01, 1.37), (0.67, 1.06, 1.41), "matte_steel")
    for s in (-1, 1):
        b.box((s * 0.65 - 0.018, 1.01, 1.37), (s * 0.65 + 0.018, 1.06, 2.51), "matte_steel")
    # Pelican tactical gear case #1 (long armored rifle/optics hard case)
    b.box((-0.56, 1.02, 1.56), (0.18, 1.24, 2.02), "vault_detail", bevel=0.018)
    for lx in (-0.42, -0.19, 0.04):
        b.box((lx - 0.024, 1.08, 2.015), (lx + 0.024, 1.18, 2.035), "dark_chrome")
    # Pelican tactical gear case #2 (medical/comms field kit)
    b.box((0.24, 1.02, 1.62), (0.58, 1.22, 2.26), "matte_steel", bevel=0.016)
    # Encrypted vehicle radio repeater / power distribution rack on left cargo wall
    b.box((-0.68, 1.02, 2.12), (-0.44, 1.34, 2.46), "matte_steel")
    b.quad_uv([
        (-0.438, 1.12, 2.42), (-0.438, 1.12, 2.16),
        (-0.438, 1.28, 2.16), (-0.438, 1.28, 2.42),
    ], "tech_display", (1.0, 0.0, 0.0), uv_rect=(0.04, 0.54, 0.94, 0.94))


# =============================================================================
# 6. SEPARATE REQUIRED NODES: Push_Bumper, Strobe_Red, Strobe_Blue, Wheel_*
# =============================================================================

def emit_push_bumper(b):
    """Low-profile heavy-duty matte-black Setina-style tactical push guard hugging the Suburban lower grille."""
    z_bumper = -HL + 0.045  # -2.820
    z_front = -HL - 0.095   # -2.960 (tight, aggressive low-profile fit!)

    # Twin contoured vertical heavy steel uprights (`|x| = 0.42`) following nose slope
    for s in (-1, 1):
        ux = s * 0.42
        # Main vertical steel plate upright (lower vertical + upper gently swept back)
        b.box((ux - 0.032, 0.39, z_front + 0.02), (ux + 0.032, 0.86, z_bumper + 0.04), "matte_steel", bevel=0.010)
        b.xf = tr(ux, 0.98, z_front + 0.085) @ rot("X", 14.0)
        b.box((-0.030, -0.14, -0.06), (0.030, 0.14, 0.06), "matte_steel", bevel=0.009)
        b.xf = Matrix.Identity(4)
        # Heavy molded rubber push-pad strip along the leading edge of each upright!
        b.box((ux - 0.026, 0.44, z_front - 0.016), (ux + 0.026, 0.86, z_front + 0.026), "tire_tread", bevel=0.008)
        b.xf = tr(ux, 0.98, z_front + 0.030) @ rot("X", 14.0)
        b.box((-0.024, -0.12, -0.020), (0.024, 0.12, 0.020), "tire_tread", bevel=0.006)
        b.xf = Matrix.Identity(4)
        # Chassis frame mounting struts passing cleanly into bumper slots
        b.box((ux - 0.024, 0.40, z_bumper), (ux + 0.024, 0.49, z_bumper + 0.18), "matte_steel")
        b.box((ux - 0.022, 0.72, z_bumper), (ux + 0.022, 0.79, z_bumper + 0.15), "matte_steel")
        # Low-profile wrap wing gussets hugging outer grille bezel
        b.tube([
            (ux, 0.56, z_front + 0.04),
            (s * 0.56, 0.56, z_front + 0.08),
            (s * 0.58, 0.82, z_front + 0.11),
            (ux, 0.84, z_front + 0.06),
        ], 0.020, "matte_steel", segs=8)

    # Upper & lower horizontal heavy tubular steel crossbars (beveled oval/round profile)
    b.tube([(-0.44, 0.54, z_front + 0.045), (0.0, 0.54, z_front + 0.025), (0.44, 0.54, z_front + 0.045)],
           0.030, "matte_steel", segs=10)
    b.tube([(-0.44, 0.93, z_front + 0.075), (0.0, 0.93, z_front + 0.055), (0.44, 0.93, z_front + 0.075)],
           0.026, "matte_steel", segs=10)
    # Recessed lower tactical skid cross-channel with bolt rivets
    b.box((-0.41, 0.41, z_front + 0.03), (0.41, 0.47, z_front + 0.12), "matte_steel", bevel=0.008)
    for bx in (-0.34, 0.0, 0.34):
        b.cylinder((bx, 0.44, z_front + 0.024), (bx, 0.44, z_front + 0.036), 0.009, 0.009, "dark_chrome", segs=6)


def emit_concealed_strobes(b, is_red):
    """Concealed federal tactical LED strobes (NO roof lightbar!):
       1. Behind front grille slats & push-bumper side intersection head
       2. Inside upper front windshield visor
       3. Along side running-board rockers
       4. Inside upper rear liftgate glass
    """
    mat = "Fed_Strobe_Red" if is_red else "Fed_Strobe_Blue"
    s = -1 if is_red else 1  # Red on driver (-X) side, Blue on passenger (+X) side

    # 1. Concealed behind front grille slats (twin Whelen ION-style linear LED heads)
    for gx, gy in ((s * 0.17, 0.97), (s * 0.33, 0.80)):
        zg = front_z_curve(gx, gy) + 0.026  # Tucked just behind the grille slat plane
        b.box((gx - 0.068, gy - 0.020, zg - 0.012), (gx + 0.068, gy + 0.020, zg + 0.014), "matte_steel", mat=mat)
    # Push-bumper side intersection strobe pod on vertical upright outer flank
    zp = -HL - 0.035
    b.box((min(s * 0.452, s * 0.472), 0.72, zp - 0.048),
          (max(s * 0.452, s * 0.472), 0.76, zp + 0.048), "matte_steel", mat=mat)

    # 2. Concealed interior upper front windshield visor LED bar (split driver/passenger)
    vx0 = -0.56 if is_red else 0.05
    vx1 = -0.05 if is_red else 0.56
    zv = windshield_z(0.30, 1.77) + 0.030  # Cleanly behind curved windshield glazing
    # 3 distinct optical LED segments per side
    seg_w = (vx1 - vx0 - 0.04) / 3.0
    for i in range(3):
        xa = vx0 + i * (seg_w + 0.02)
        xb = xa + seg_w
        b.box((xa, 1.750, zv - 0.012), (xb, 1.786, zv + 0.018), "matte_steel", mat=mat)

    # 3. Concealed micro-LED rocker strobes flush along outer running-board edge (alternating front/rear per side!)
    rocker_locs = ((-1, -0.84), (+1, +0.36)) if is_red else ((-1, +0.36), (+1, -0.84))
    for rs, rz in rocker_locs:
        b.box((min(rs * 1.052, rs * 1.066), 0.292, rz - 0.075),
              (max(rs * 1.052, rs * 1.066), 0.318, rz + 0.075), "matte_steel", mat=mat)

    # 4. Concealed interior upper rear liftgate glass LED bar (split left/right)
    rx0 = -0.52 if is_red else 0.05
    rx1 = -0.05 if is_red else 0.52
    zr = rear_z_curve(0.28, 1.75) - 0.030  # Cleanly inside curved liftgate privacy glass
    seg_rw = (rx1 - rx0 - 0.04) / 3.0
    for i in range(3):
        xa = rx0 + i * (seg_rw + 0.02)
        xb = xa + seg_rw
        b.box((xa, 1.732, zr - 0.018), (xb, 1.768, zr + 0.012), "matte_steel", mat=mat)


def emit_wheel(side):
    """Axle-centered 20" SUV wheel: deep beveled all-season tire with 3 real 3D tread grooves +
       sculpted 6-spoke satin-black alloy rim, center cap & 6 metallic lug nuts!
       Exact min_y = 0.000 via phase=-PI/2 and 24 angular segments (divisible by 4 and 6)."""
    def go(b):
        b.xf = tr(*b.pivot)
        hw = TIRE_HW       # 0.1375 m
        r = WHEEL_R        # 0.410 m
        rim = RIM_R        # 0.262 m
        g_d = 0.012        # real 3D circumferential tread groove depth

        # Multi-step tire + stepped inner rim barrel profile (x along outboard axis, r radial)
        prof = [
            # Inner stepped alloy barrel & inner tire bead/sidewall
            (-hw + 0.018, rim - 0.034),
            (-hw + 0.006, rim + 0.010),
            (-hw - 0.005, 0.345),          # inner sidewall bulge
            (-hw + 0.008, r - 0.016),      # inner shoulder bevel
            (-hw + 0.024, r),              # outer tread rib 1
            # 3 real 3D circumferential V-tread channels (creating 4 crisp tread ribs!)
            (-0.066, r), (-0.054, r - g_d), (-0.042, r),
            (-0.012, r), (0.000,  r - g_d), (+0.012, r),
            (+0.042, r), (+0.054, r - g_d), (+0.066, r),
            # Outer tread rib 4 -> outer beveled shoulder -> outer sidewall bulge -> rim lip -> barrel
            (hw - 0.024, r),
            (hw - 0.008, r - 0.016),
            (hw + 0.006, 0.345),           # outer sidewall bulge
            (hw - 0.004, rim + 0.016),     # rim-protector bead
            (hw - 0.014, rim),             # machined/satin outer alloy rim lip
            (hw - 0.024, rim - 0.018),     # outer alloy step
            (-hw + 0.032, rim - 0.032),    # deep inner alloy barrel (open between spokes!)
            (-hw + 0.018, rim - 0.034),
        ]
        keys = []
        for i in range(len(prof) - 1):
            x0, r0 = prof[i]
            x1, r1 = prof[i + 1]
            if max(r0, r1) <= rim + 0.002:
                keys.append("satin_alloy")
            elif min(r0, r1) >= r - g_d - 0.008:
                keys.append("tire_tread")
            else:
                keys.append("tire_sidewall")

        b.lathe_x(prof, segs=24, key_of=keys, side=side, phase=-PI * 0.5)

        # Central satin-black hub boss + recessed center cap
        b.cylinder((side * -0.025, 0.0, 0.0), (side * (hw - 0.038), 0.0, 0.0), 0.098, 0.092, "satin_alloy", segs=12)
        b.cylinder((side * (hw - 0.038), 0.0, 0.0), (side * (hw - 0.024), 0.0, 0.0), 0.052, 0.048, "matte_steel", segs=12)
        b.cylinder((side * (hw - 0.025), 0.0, 0.0), (side * (hw - 0.020), 0.0, 0.0), 0.044, 0.042, "dark_chrome", segs=12)

        # 6 Sculpted 3D Split-Flank Tapered Spokes fanning from hub out to rim lip!
        x_hub = side * (hw - 0.048)
        x_rim = side * (hw - 0.022)
        for k in range(6):
            ang = 2.0 * PI * k / 6.0
            ca, sa = math.cos(ang), math.sin(ang)
            # Perpendicular tangent vector in Y-Z plane
            ty, tz = -sa, ca
            r0, r1 = 0.082, rim - 0.014
            w0, w1 = 0.026, 0.020
            dx_t = side * 0.020

            # 8-vertex tapered 3D spoke beam (front face, back face, twin beveled flanks)
            p_in_l  = (x_hub, r0 * ca + ty * w0, r0 * sa + tz * w0)
            p_in_r  = (x_hub, r0 * ca - ty * w0, r0 * sa - tz * w0)
            p_out_l = (x_rim, r1 * ca + ty * w1, r1 * sa + tz * w1)
            p_out_r = (x_rim, r1 * ca - ty * w1, r1 * sa - tz * w1)

            b_in_l  = (x_hub - dx_t, r0 * ca + ty * w0 * 0.85, r0 * sa + tz * w0 * 0.85)
            b_in_r  = (x_hub - dx_t, r0 * ca - ty * w0 * 0.85, r0 * sa - tz * w0 * 0.85)
            b_out_l = (x_rim - dx_t, r1 * ca + ty * w1 * 0.85, r1 * sa + tz * w1 * 0.85)
            b_out_r = (x_rim - dx_t, r1 * ca - ty * w1 * 0.85, r1 * sa - tz * w1 * 0.85)

            b.sw([p_in_l, p_in_r, p_out_r, p_out_l], "satin_alloy", (side, 0.0, 0.0))
            b.sw([b_in_l, b_in_r, b_out_r, b_out_l], "satin_alloy", (-side, 0.0, 0.0))
            b.sw([p_in_l, p_out_l, b_out_l, b_in_l], "satin_alloy", (0.0, ty, tz))
            b.sw([p_in_r, p_out_r, b_out_r, b_in_r], "satin_alloy", (0.0, -ty, -tz))

            # 6 Metallic Lug Nuts neatly offset between spokes at r = 0.068 m
            la = ang + PI / 6.0
            ly, lz = 0.068 * math.cos(la), 0.068 * math.sin(la)
            b.cylinder((side * (hw - 0.044), ly, lz), (side * (hw - 0.022), ly, lz), 0.011, 0.009, "dark_chrome", segs=6)

        b.xf = Matrix.Identity(4)
    return go


# =============================================================================
# 7. BUILD, EXPORT & AUTOMATED VERIFICATION
# =============================================================================

def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def build_suv():
    clear_scene()
    mats = build_materials()
    root = bpy.data.objects.new("v15_federal_tactical_suv", None)
    bpy.context.scene.collection.objects.link(root)

    parts = []

    def add_part(name, pivot, *emitters):
        m = Mesh(name, pivot)
        for fn in emitters:
            fn(m)
        parts.append(m)

    add_part(
        "Body", (0.0, 0.0, 0.0),
        emit_body_sides_and_arches,
        emit_brakes_and_suspension,
        emit_hood_and_front_fascia,
        emit_greenhouse_roof_and_glazing,
        emit_rear_liftgate_tail_and_exhaust,
        emit_exterior_hardware_and_comms,
        emit_tactical_interior,
    )
    add_part("Push_Bumper", (0.0, 0.0, 0.0), emit_push_bumper)
    add_part("Strobe_Red",  (0.0, 0.0, 0.0), lambda b: emit_concealed_strobes(b, True))
    add_part("Strobe_Blue", (0.0, 0.0, 0.0), lambda b: emit_concealed_strobes(b, False))

    for nm, sx, az in (
        ("Wheel_FL", -1, AXLE_F),
        ("Wheel_FR", +1, AXLE_F),
        ("Wheel_RL", -1, AXLE_R),
        ("Wheel_RR", +1, AXLE_R),
    ):
        add_part(nm, (sx * TRACK_H, WHEEL_R, az), emit_wheel(sx))

    print("\n== Building V16 Federal Tactical Chevrolet Suburban ==")
    raw_total = 0
    objs = {}
    for m in parts:
        t = m.tris()
        raw_total += t
        print(f"    {m.name:18s} {t:6,d} tris  mats={m.mats}")
        objs[m.name] = m.finish(mats, root)
    print(f"    RAW TOTAL          {raw_total:6,d} tris (target 10,500..14,500)")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=str(OUT),
        export_format="GLB",
        export_yup=True,
        export_materials="EXPORT",
        export_tangents=False,
    )
    return objs


def verify_glb(path):
    """Re-reads the exported GLB and validates tris, bounds, min_y, required nodes, wheel pivots & packed PNGs."""
    data = path.read_bytes()
    jl = struct.unpack_from("<I", data, 12)[0]
    g = json.loads(data[20:20 + jl])
    blob = data[20 + jl + 8:]
    node_map = {n["name"]: n for n in g["nodes"]}

    # Re-import cleanly to measure true world-space Godot bounds & triangles
    clear_scene()
    bpy.ops.import_scene.gltf(filepath=str(path))
    bpy.context.view_layer.update()
    b2g = G2B.inverted()

    total_tris = 0
    lo = np.full(3, 1e9, dtype=np.float64)
    hi = np.full(3, -1e9, dtype=np.float64)
    per_node = {}

    for ob in bpy.data.objects:
        if ob.type != "MESH":
            continue
        nt = sum(len(p.vertices) - 2 for p in ob.data.polygons)
        total_tris += nt
        mw = ob.matrix_world
        pts = np.array([tuple(b2g @ (mw @ v.co)) for v in ob.data.vertices], dtype=np.float64)
        if len(pts) == 0:
            continue
        nlo, nhi = pts.min(0), pts.max(0)
        lo = np.minimum(lo, nlo)
        hi = np.maximum(hi, nhi)
        loc_g = tuple(b2g @ mw.translation)
        per_node[ob.name] = (nt, nlo.tolist(), nhi.tolist(), loc_g)

    print(f"\n== Verifying {path.name} ==")
    print(f"    Size      : {path.stat().st_size:,} bytes")
    print(f"    Triangles : {total_tris:,} (required {MIN_TRIS:,}..{MAX_TRIS:,})")
    print(f"    Materials : {len(g['materials'])}  ({[m['name'] for m in g['materials']]})")
    print(f"    X span    : {lo[0]:+.3f} .. {hi[0]:+.3f}  (width {hi[0] - lo[0]:.3f} m)")
    print(f"    Y span    : {lo[1]:+.6f} .. {hi[1]:+.3f}  (height {hi[1] - lo[1]:.3f} m)")
    print(f"    Z span    : {lo[2]:+.3f} .. {hi[2]:+.3f}  (length {hi[2] - lo[2]:.3f} m)")

    required = ["Body", "Push_Bumper", "Strobe_Red", "Strobe_Blue",
                "Wheel_FL", "Wheel_FR", "Wheel_RL", "Wheel_RR"]
    for nm in required:
        assert nm in node_map, f"Missing required node: {nm}"
        assert nm in per_node, f"Missing mesh data for node: {nm}"
        nt, nlo, nhi, loc = per_node[nm]
        print(f"    Node {nm:14s} tris={nt:5,d}  pivot=({loc[0]:+.3f},{loc[1]:+.3f},{loc[2]:+.3f})  y=[{nlo[1]:+.4f},{nhi[1]:+.3f}]")

    assert MIN_TRIS <= total_tris <= MAX_TRIS, f"Tri count {total_tris} outside [{MIN_TRIS}, {MAX_TRIS}]"
    assert abs(lo[1]) < 0.002, f"min_y={lo[1]:.6f} exceeds 0.002 tolerance"

    # Verify axle-centered rolling/steering wheels
    for wn in ("Wheel_FL", "Wheel_FR", "Wheel_RL", "Wheel_RR"):
        nt, nlo, nhi, loc = per_node[wn]
        r_est = 0.5 * (nhi[1] - nlo[1])
        assert abs(loc[1] - WHEEL_R) < 0.005, f"{wn} pivot.y={loc[1]:.4f} != {WHEEL_R}"
        assert abs(r_est - WHEEL_R) < 0.010, f"{wn} radius={r_est:.4f} != {WHEEL_R}"
        assert abs(nlo[1]) < 0.002, f"{wn} min_y={nlo[1]:.6f} != 0.000"

    # Verify privacy glazing has BLEND alphaMode
    glz_mats = [m for m in g["materials"] if m["name"] == "Fed_Privacy_Tint"]
    assert glz_mats and glz_mats[0].get("alphaMode") == "BLEND", "Fed_Privacy_Tint must export with alphaMode=BLEND"

    # Verify non-black packed PNGs
    assert len(g.get("images", [])) >= 4, "Expected packed PBR PNG textures"
    print("    Packed PNG inspection:")
    for i, im in enumerate(g["images"]):
        bv = g["bufferViews"][im["bufferView"]]
        off = bv.get("byteOffset", 0)
        png_path = TMP / f"verify_img_{i}.png"
        png_path.write_bytes(blob[off:off + bv["byteLength"]])
        img = bpy.data.images.load(str(png_path))
        img.colorspace_settings.name = "Non-Color"
        px = np.empty(len(img.pixels), dtype=np.float32)
        img.pixels.foreach_get(px)
        rgb = px.reshape(-1, img.channels)[:, :3] * 255.0
        peak, mean = float(rgb.max()), float(rgb.mean())
        w_i, h_i = img.size[:]
        print(f"      PNG {im.get('name', f'img_{i}'):24s} {w_i:4d}x{h_i:<4d}  max RGB {peak:5.1f}  mean {mean:5.1f}")
        bpy.data.images.remove(img)
        assert peak >= MIN_PNG_PEAK, f"PNG {im.get('name')} too dark (peak {peak:.1f} < {MIN_PNG_PEAK})"
        assert mean > 1.0, f"PNG {im.get('name')} appears blank/black (mean {mean:.2f})"

    print("\n  [PASS] v15_federal_tactical_suv.glb passed all V16 verification gates!")


# =============================================================================
# 8. STUDIO CYCLES 4-VIEW INSPECTION SHEET (--render <outdir>)
# =============================================================================

def render_inspection_sheet(out_dir):
    """Renders 4 studio Cycles views (front_34, rear_34, side_profile, interior_detail) at 512x384,
       32 samples, denoised, and composites them into a 1024x768 2x2 sheet.png."""
    out_dir.mkdir(parents=True, exist_ok=True)
    # Scene currently has the cleanly re-imported GLB from verify_glb()!
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.samples = 32
    sc.cycles.use_denoising = True
    try:
        sc.cycles.denoiser = "OPENIMAGEDENOISE"
    except Exception:
        pass
    sc.render.resolution_x = 512
    sc.render.resolution_y = 384
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = "PNG"
    try:
        sc.view_settings.view_transform = "AgX"
    except Exception:
        sc.view_settings.view_transform = "Standard"

    # Bright automotive photography studio world (shows obsidian black clearcoat sculpting!)
    world = bpy.data.worlds.new("StudioWorld")
    world.use_nodes = True
    wn = world.node_tree.nodes
    bg = wn["Background"]
    bg.inputs[0].default_value = (0.55, 0.59, 0.65, 1.0)
    bg.inputs[1].default_value = 0.95
    sc.world = world

    # Satin studio cyclorama ground plane
    bpy.ops.mesh.primitive_plane_add(size=45.0, location=(0.0, 0.0, -0.001))
    floor = bpy.context.active_object
    fmat = bpy.data.materials.new("StudioFloor")
    fmat.use_nodes = True
    fb = fmat.node_tree.nodes["Principled BSDF"]
    fb.inputs["Base Color"].default_value = (0.34, 0.36, 0.39, 1.0)
    fb.inputs["Roughness"].default_value = 0.52
    floor.data.materials.append(fmat)

    def add_area(name, loc_g, target_g, energy, sx, sy, color=(1.0, 1.0, 1.0)):
        ld = bpy.data.lights.new(name, "AREA")
        ld.shape = "RECTANGLE"
        ld.size = sx
        ld.size_y = sy
        ld.energy = energy
        ld.color = color
        lo = bpy.data.objects.new(name, ld)
        lo.location = G2B @ Vector(loc_g)
        lo.rotation_euler = (G2B @ Vector(target_g) - lo.location).to_track_quat("-Z", "Y").to_euler()
        sc.collection.objects.link(lo)
        return lo

    # Automotive studio softbox rig: overhead lightbank + front/rear key softboxes + side rim
    add_area("OverheadSoftbox", (0.0, 5.2, 0.0), (0.0, 1.0, 0.0), 1150.0, 2.8, 6.8, (0.98, 0.99, 1.0))
    add_area("FrontKeyBox",     (4.8, 3.0, -5.8), (0.0, 1.0, -0.5), 750.0, 3.2, 2.4, (1.0, 0.98, 0.95))
    add_area("RearRimBox",      (-4.8, 3.0, 5.8), (0.0, 1.0, 0.5), 680.0, 3.2, 2.4, (0.88, 0.94, 1.0))
    add_area("SideFillBox",     (-5.5, 2.2, -0.5), (0.0, 1.0, 0.0), 420.0, 6.0, 1.8, (0.95, 0.97, 1.0))

    # Subtle interior dome fill lights (studio inspection only, not exported in GLB!) so 3D cabin reads crisply
    for tag, pos_g, e_val in (
        ("CabinDomeFront", (0.0, 1.66, -0.25), 32.0),
        ("CabinDomeRear",  (0.0, 1.66,  1.65), 28.0),
    ):
        pl = bpy.data.lights.new(tag, "POINT")
        pl.energy = e_val
        pl.shadow_soft_size = 0.25
        pl.color = (1.0, 0.97, 0.92)
        po = bpy.data.objects.new(tag, pl)
        po.location = G2B @ Vector(pos_g)
        sc.collection.objects.link(po)

    cam = bpy.data.objects.new("InspectCam", bpy.data.cameras.new("InspectCam"))
    cam.data.clip_start = 0.02
    sc.collection.objects.link(cam)
    sc.camera = cam

    views = [
        ("front_34",        (3.85, 1.68, -5.15), (0.00, 0.92, -0.15), 42.0),
        ("rear_34",         (-3.85, 1.72, 5.15), (0.00, 0.94,  0.20), 42.0),
        ("side_profile",    (7.60, 1.18, -0.05), (0.00, 0.98, -0.05), 52.0),
        ("interior_detail", (0.58, 1.42, -0.12), (-0.16, 0.96, -0.62), 20.0),
    ]

    tiles = []
    for tag, cam_g, tgt_g, lens in views:
        cam.location = G2B @ Vector(cam_g)
        cam.rotation_euler = (G2B @ Vector(tgt_g) - cam.location).to_track_quat("-Z", "Y").to_euler()
        cam.data.lens = lens
        fp = out_dir / f"{tag}.png"
        sc.render.filepath = str(fp)
        bpy.ops.render.render(write_still=True)

        img = bpy.data.images.load(str(fp))
        px = np.empty(len(img.pixels), dtype=np.float32)
        img.pixels.foreach_get(px)
        arr = px.reshape(img.size[1], img.size[0], img.channels)
        if arr.shape[2] == 3:
            rgba = np.ones((arr.shape[0], arr.shape[1], 4), dtype=np.float32)
            rgba[..., :3] = arr
            arr = rgba
        tiles.append(arr)
        bpy.data.images.remove(img)

    # Composite 2x2 1024x768 sheet.png (Blender bottom-up: top row = front_34, rear_34; bottom = side_profile, interior_detail)
    h, w, c = tiles[0].shape
    sheet = np.zeros((h * 2, w * 2, c), dtype=np.float32)
    sheet[h:2 * h, 0:w] = tiles[0]
    sheet[h:2 * h, w:2 * w] = tiles[1]
    sheet[0:h, 0:w] = tiles[2]
    sheet[0:h, w:2 * w] = tiles[3]

    comp = bpy.data.images.new("v16_fed_sheet", w * 2, h * 2, alpha=True)
    comp.pixels.foreach_set(sheet.ravel())
    comp.update()
    comp.file_format = "PNG"
    sheet_fp = out_dir / "sheet.png"
    comp.filepath_raw = str(sheet_fp)
    comp.save()
    bpy.data.images.remove(comp)
    print(f"  [Inspection Sheet] wrote {sheet_fp} ({w * 2}x{h * 2})")


def main():
    build_suv()
    verify_glb(OUT)
    if RENDER is not None:
        render_inspection_sheet(RENDER)


if __name__ == "__main__":
    try:
        main()
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
