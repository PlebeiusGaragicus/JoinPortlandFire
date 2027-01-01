"""
V11-H1 24-FT EXTENSION LADDER, RESCUE VENT CHAINSAW & ROOF VENTILATION HOLE (Blender 5.3 BMesh + NumPy)

Run:
  /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 --python scripts/build_v11_ladder_and_vent_saw.py

Writes ONLY (override the folder with:  -- --out /some/dir):
  godot_sim/assets_v4/v11_ext_ladder_24ft.glb   Base_Section, Fly_Section, Butt_Spurs (origin on the spur pivots)
  godot_sim/assets_v4/v11_vent_chainsaw.glb     Chainsaw (origin in the rear grip)
  godot_sim/assets_v4/v11_roof_vent_hole.glb    Vent_Hole

Conventions (Godot space, metres, min Y = 0.000, < 8,000 triangles per GLB, one root node each)
  * Ladder: stands upright, long axis +Y, climbing side +Z, nested at 4.20 m. Slide Fly_Section along +Y by up to
    3.00 m for the full 7.20 m. Turn Butt_Spurs about X so the pads lie flat once the ladder leans.
  * Chainsaw: bar points to -Z (forward), +Y up.
  * Vent hole: roof normal is +Y, rafters run along Z (the slope), clear opening 1.25 x 1.25 m. The roof underneath is not
    cut, so the opening is a shallow near-black well with charred rafters inside a raised rim.
"""
import json
import math
import struct
import sys
from pathlib import Path

import bmesh
import numpy as np

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_v8_pfr_gear as g8  # noqa: E402
import build_v10_engine9_compartments as e9  # noqa: E402
from build_v8_pfr_gear import PI, R, T, lerp, smooth_path  # noqa: E402

MAX_TRIS = 8000


# =============================================================================
# MATERIALS
# =============================================================================

def tile_noise(n, cells, seed):
    """Seamless value noise, n x n, 0..1."""
    g = np.random.default_rng(seed).random((cells, cells))
    t = np.arange(n) / n * cells
    i = t.astype(int)
    f = t - i
    f = f * f * (3 - 2 * f)
    j = (i + 1) % cells
    a = g[np.ix_(i, i)] * (1 - f)[None] + g[np.ix_(i, j)] * f[None]
    b = g[np.ix_(j, i)] * (1 - f)[None] + g[np.ix_(j, j)] * f[None]
    return a * (1 - f)[:, None] + b * f[:, None]


def tex_char():
    """Alligatored char: blocky plates, pale ash in the cracks."""
    n = 128
    rng = np.random.default_rng(5)
    c = 8
    y, x = np.mgrid[0:n, 0:n] / n * c
    px, py = rng.random((c, c)) * 0.7 + 0.15, rng.random((c, c)) * 0.7 + 0.15
    d = np.full((2, n, n), 9.0)
    for oy in (-1, 0, 1):
        for ox in (-1, 0, 1):
            cx, cy = np.floor(x) + ox, np.floor(y) + oy
            ix, iy = cx.astype(int) % c, cy.astype(int) % c
            q = np.maximum(np.abs(cx + px[iy, ix] - x), np.abs(cy + py[iy, ix] - y))
            d[1] = np.minimum(d[1], np.maximum(d[0], q))
            d[0] = np.minimum(d[0], q)
    plate = np.clip((d[1] - d[0]) * 5.0, 0, 1)
    ash = (1 - plate) * tile_noise(n, 8, 2)
    alb = (0.060 + 0.050 * tile_noise(n, 16, 3))[..., None] * np.array([1.0, 0.92, 0.86]) + ash[..., None] * 0.17
    return alb, e9.normal_from_height(plate, 2.4), e9.orm(0.62 + 0.30 * (1 - plate), 0.0)


def tex_shingle():
    """Mineral granules on a charcoal composition shingle."""
    n = 128
    rng = np.random.default_rng(8)
    g = rng.random((n, n))
    tone = 0.20 + 0.15 * tile_noise(n, 8, 4) + 0.17 * (g - 0.5)
    warm = np.array([1.05, 1.0, 0.95])
    return tone[..., None] * warm, e9.normal_from_height(g, 0.7), e9.orm(np.full((n, n), 0.95), 0.0)


def tex_sheathing():
    """Broken plywood edge: raw veneers with a scorched tint."""
    n = 64
    y, x = np.mgrid[0:n, 0:n] / n
    ply = 0.5 + 0.5 * np.sign(np.sin(2 * PI * 5 * y))
    grain = tile_noise(n, 16, 6)
    t = np.clip(0.55 * ply + 0.45 * grain, 0, 1)[..., None]
    alb = np.array([0.20, 0.155, 0.115]) * (1 - t) + np.array([0.50, 0.41, 0.30]) * t
    return alb, e9.normal_from_height(grain + 0.4 * ply, 0.8), e9.orm(np.full((n, n), 0.88), 0.0)


e9.TEXTURED.update({"char": tex_char, "shingle": tex_shingle, "sheathing": tex_sheathing})
g8.PALETTE.update({
    "rail_alu": ((0.60, 0.61, 0.63), 0.92, 0.38, {}),
    "rung_alu": ((0.70, 0.71, 0.73), 1.0, 0.30, {}),
    "pawl_steel": ((0.30, 0.31, 0.33), 1.0, 0.36, {}),
    "sticker_yel": ((0.92, 0.66, 0.02), 0.0, 0.40, {}),
    "sticker_red": ((0.62, 0.012, 0.014), 0.0, 0.40, {}),
    "halyard": ((0.72, 0.68, 0.56), 0.0, 0.92, {}),
    "saw_orange": ((0.88, 0.155, 0.006), 0.0, 0.34, {}),
    "saw_gray": ((0.58, 0.58, 0.56), 0.0, 0.46, {}),
    "saw_black": ((0.020, 0.020, 0.022), 0.0, 0.56, {}),
    "bar_steel": ((0.60, 0.61, 0.63), 1.0, 0.26, {}),
    "chain_steel": ((0.50, 0.51, 0.54), 1.0, 0.22, {}),
    "carbide": ((0.80, 0.78, 0.70), 1.0, 0.18, {}),
    "void": ((0.0015, 0.0014, 0.0013), 0.0, 1.0, {}),
})


# =============================================================================
# 24-FT EXTENSION LADDER
# =============================================================================

NESTED = 4.20
RUNG0, PITCH, RUNGS = 0.25, 0.35, 12
SPUR_Y = 0.085


def rail(b, x, z, y0, y1, side, w=0.030, d=0.076, t=0.0055):
    """C-channel beam with its flat web facing outward (side = +/-1)."""
    o, i = side * w * 0.5, -side * w * 0.5
    k = o - side * t
    h, g = d * 0.5, d * 0.5 - t
    prof = [(o, -h), (o, h), (i, h), (i, g), (k, g), (k, -g), (i, -g), (i, -h)]
    b.rings([[(x + px, y, z + pz) for px, pz in prof] for y in (y0, y1)], "rail_alu")


def rung(b, y, z, half):
    """D-shaped rung, flat tread up, with seven serrations pressed into the tread."""
    r = 0.0165
    prof = [(r * math.cos(a), r * math.sin(a)) for a in np.linspace(PI, 2 * PI, 8)]
    for k in range(7):
        q = lerp(r, -r, (k + 0.5) / 7)
        prof.append((q, 0.0072 if k % 2 else 0.0044))
    b.rings([[(x, y + py, z + pz) for pz, py in prof] for x in (-half, half)], "rung_alu", cap=False)
    for s in (-1, 1):                                              # swaged collar where the rung meets the rail
        b.lathe([(0.0215, 0.0), (0.0215, 0.006), (0.0165, 0.008)], (s * (half - 0.001), y, z), (-s, 0, 0), "rung_alu", segs=10, cap=False)


def sticker(b, x, y, z, side):
    """Heat-sensor label: yellow field, red sensor dot that darkens at 300 F."""
    b.box((x, y, z), (0.0016, 0.082, 0.050), "sticker_yel", bevel=0)
    b.box((x + side * 0.0006, y + 0.030, z), (0.0016, 0.012, 0.050), "sticker_red", bevel=0)
    b.lathe([(0.0135, 0.0), (0.0135, 0.0016)], (x, y - 0.008, z), (side, 0, 0), "sticker_red", segs=14)


def rail_text(b, s, x, y, z, side, size, mat, width=None):
    b.text(s, size, mat, T(x, y, z) @ R(0, 90 * side, 0) @ R(0, 0, 90), extrude=0.0, width=width)


BASE_X, BASE_Z = 0.232, 0.0
FLY_X, FLY_Z = 0.190, 0.064


def emit_base(b):
    for s in (-1, 1):
        rail(b, s * BASE_X, BASE_Z, SPUR_Y - 0.020, NESTED, s)
        web = s * (BASE_X + 0.0158)
        sticker(b, web, 1.50, BASE_Z, s)
        sticker(b, web, 3.72, BASE_Z, s)
        rail_text(b, "PF&R  ENGINE 9", web, 2.42, BASE_Z, s, 0.046, "sticker_red", width=0.62)
        rail_text(b, "24 FT", web, 0.62, BASE_Z, s, 0.044, "saw_black", width=0.20)
        b.box((s * BASE_X, NESTED - 0.07, BASE_Z), (0.0325, 0.11, 0.0785), "sticker_red", bevel=0)     # tip marking
        # Guide irons at the top hold the fly against the bed
        b.box((s * (BASE_X - 0.003), NESTED - 0.20, 0.070), (0.010, 0.070, 0.075), "pawl_steel", bevel=0.002)
        b.box((s * (BASE_X - 0.020), NESTED - 0.20, 0.106), (0.040, 0.070, 0.006), "pawl_steel", bevel=0.0015)
    for k in range(RUNGS):
        rung(b, RUNG0 + PITCH * k, BASE_Z, BASE_X - 0.008)
    # Halyard: pulley hung from the top rung, rope down both sides, cleat hitch on a lower rung
    top = RUNG0 + PITCH * (RUNGS - 1)
    b.lathe([(0.010, -0.011), (0.030, -0.010), (0.021, 0.0), (0.030, 0.010), (0.010, 0.011)], (0.045, top - 0.075, 0.024), (1, 0, 0), "pawl_steel", segs=16)
    b.box((0.045, top - 0.040, 0.020), (0.030, 0.090, 0.006), "pawl_steel", bevel=0.0015)
    y_tie = RUNG0 + PITCH * 2
    for z, y0 in ((0.050, y_tie), (-0.004, y_tie - 0.02)):
        b.sweep([(0.045, top - 0.075, z), (0.046, 2.3, z + 0.002), (0.045, y0, z)], 0.0058, "halyard", segs=6)
    for k in range(4):
        a = [(0.030 + 0.011 * k + 0.004 * math.cos(q), y_tie + 0.024 * math.cos(q), 0.024 * math.sin(q)) for q in np.linspace(0, 2 * PI, 9)[:-1]]
        b.sweep(a, 0.0058, "halyard", segs=5, loop=True)
    b.sweep(smooth_path([(0.040, y_tie, 0.030), (0.020, y_tie - 0.12, 0.040), (0.050, y_tie - 0.24, 0.036), (0.030, y_tie - 0.33, 0.034)], 3), 0.0058, "halyard", segs=6)


def emit_fly(b):
    lift = 0.10
    for s in (-1, 1):
        rail(b, s * FLY_X, FLY_Z, lift, NESTED, s, w=0.026, d=0.066)
        sticker(b, s * (FLY_X + 0.0138), 3.35, FLY_Z, s)
        b.box((s * FLY_X, NESTED - 0.045, FLY_Z), (0.030, 0.090, 0.070), "rubber", bevel=0.006)        # rail-end bumpers
        # Pawl (dog): hooked steel finger that drops over a bed rung, with its return spring
        y = RUNG0 + PITCH
        hook = [(-0.012, 0.050), (0.016, 0.050), (0.020, 0.018), (0.050, 0.014), (0.054, -0.010), (0.044, -0.014), (0.040, -0.002), (0.000, -0.004), (-0.014, 0.020)]
        with b.at(T(s * (FLY_X - 0.034), y, FLY_Z - 0.006) @ R(0, 90, 0)):
            b.prism(hook, -0.007, 0.007, "pawl_steel")
        b.lathe([(0.0075, 0.0), (0.0075, 0.044)], (s * (FLY_X - 0.056), y + 0.020, FLY_Z), (s, 0, 0), "pawl_steel", segs=10)
        coil = [(s * (FLY_X - 0.022) + 0.0065 * math.cos(q), y + 0.050 + 0.010 * q / PI, FLY_Z + 0.0065 * math.sin(q)) for q in np.linspace(0, 6 * PI, 19)]
        b.sweep(coil, 0.0016, "chain_steel", segs=3)
    for k in range(RUNGS):
        rung(b, RUNG0 + PITCH * k, FLY_Z, FLY_X - 0.006)
    b.box((0.0, RUNG0 - 0.004, FLY_Z - 0.026), (0.050, 0.030, 0.012), "pawl_steel", bevel=0.002)                # halyard anchor


def emit_spurs(b):
    """Swivel butt spurs: steel shoe, ribbed rubber pad and a pointed ice spur at the toe."""
    for s in (-1, 1):
        x = s * BASE_X
        for o in (-1, 1):
            with b.at(T(x + o * 0.0195, 0, 0) @ R(0, 90, 0)):
                b.prism([(-0.034, 0.016), (0.034, 0.016), (0.018, SPUR_Y + 0.016), (-0.018, SPUR_Y + 0.016)], -0.0022, 0.0022, "pawl_steel")
        b.lathe([(0.0085, 0.0), (0.0085, 0.054)], (x - 0.027, SPUR_Y, 0), (1, 0, 0), "chain_steel", segs=12)
        b.box((x, 0.017, 0), (0.052, 0.006, 0.106), "pawl_steel", bevel=0.0015)
        b.box((x, 0.0095, 0), (0.056, 0.011, 0.112), "rubber", bevel=0.002)
        for k in range(5):
            b.box((x, 0.0025, lerp(-0.044, 0.044, k / 4)), (0.056, 0.005, 0.011), "rubber", bevel=0)
        b.rings([[(x + px * q, y, -0.060 + pz * q) for px, pz in ((-1, -1), (1, -1), (1, 1), (-1, 1))] for q, y in ((0.0075, 0.030), (0.0075, 0.014), (0.0012, 0.0))],
                "pawl_steel")


# =============================================================================
# RESCUE VENT CHAINSAW
# =============================================================================

GRIP = (0.0, 0.205, 0.205)
BAR_X, BAR_Y = 0.074, 0.083
BAR_TIP = -0.690                      # 20 in of bar beyond the bumper spikes


def cbox(b, c, s, mat, rot=None, bevel=0.002):
    """Box with single-segment chamfers: a third of the triangles of Builder.box."""
    h, q = [v / 2 for v in s], min(bevel, min(s) * 0.45)
    tmp = bmesh.new()
    for sx in (-1, 1):
        for sy in (-1, 1):
            for sz in (-1, 1):
                for k in ((q, q, 0), (q, 0, q), (0, q, q)):
                    tmp.verts.new((sx * (h[0] - k[0]), sy * (h[1] - k[1]), sz * (h[2] - k[2])))
    bmesh.ops.convex_hull(tmp, input=tmp.verts[:])
    bmesh.ops.dissolve_limit(tmp, angle_limit=0.01, verts=tmp.verts[:], edges=tmp.edges[:])
    bmesh.ops.recalc_face_normals(tmp, faces=tmp.faces[:])
    with b.at(T(*c) @ (rot or R())):
        b._merge(tmp, mat, 1.0)


def rrect(w, h, r, n=3):
    """Rounded rectangle outline, centred."""
    out = []
    for cx, cy, a0 in ((1, 1, 0), (-1, 1, 90), (-1, -1, 180), (1, -1, 270)):
        for k in range(n + 1):
            a = math.radians(a0 + 90 * k / n)
            out.append((cx * (w / 2 - r) + r * math.cos(a), cy * (h / 2 - r) + r * math.sin(a)))
    return out


def loft_z(b, secs, mat):
    """secs: (z, centre x, centre y, width, height, corner radius)."""
    b.rings([[(cx + x, cy + y, z) for x, y in rrect(w, h, r)] for z, cx, cy, w, h, r in secs], mat)


def emit_body(b):
    # Crankcase and tank, light gray
    loft_z(b, [(0.150, 0, 0.083, 0.128, 0.090, 0.018), (0.140, 0, 0.082, 0.150, 0.118, 0.022), (0.020, -0.004, 0.080, 0.168, 0.136, 0.024),
               (-0.100, -0.004, 0.084, 0.164, 0.132, 0.024), (-0.138, 0, 0.090, 0.140, 0.104, 0.022)], "saw_gray")
    for x in (-0.055, 0.055):
        for z in (-0.080, 0.100):
            b.lathe([(0.013, 0.0), (0.015, 0.003), (0.013, 0.016)], (x, 0, z), (0, 1, 0), "rubber", segs=10)
    # Signature orange shroud over the cylinder, then the filter cover behind it
    loft_z(b, [(0.140, 0, 0.176, 0.100, 0.060, 0.022), (0.118, 0, 0.190, 0.132, 0.094, 0.030), (0.040, 0, 0.198, 0.140, 0.112, 0.034),
               (-0.060, 0, 0.196, 0.140, 0.106, 0.032), (-0.118, 0, 0.180, 0.122, 0.078, 0.026), (-0.136, 0, 0.168, 0.096, 0.050, 0.020)], "saw_orange")
    loft_z(b, [(0.082, 0, 0.2005, 0.1425, 0.1145, 0.034), (0.078, 0, 0.2005, 0.1425, 0.1145, 0.034)], "saw_black")                  # shut line
    for k in range(5):                                                                                                       # cooling louvres
        b.box((0.0695, 0.196, -0.052 + 0.020 * k), (0.006, 0.050, 0.008), "saw_black", rot=R(18, 0, 0), bevel=0)
    b.lathe([(0.016, 0.0), (0.016, 0.006), (0.012, 0.009)], (0, 0.2535, 0.040), (0, 1, 0), "saw_black", segs=14)                       # cover twist lock
    cbox(b, (0, 0.2640, 0.040), (0.006, 0.006, 0.026), "saw_gray", bevel=0.001)
    b.text("MS 462 R", 0.030, "saw_gray", T(-0.0712, 0.205, 0.002) @ R(0, -90, 0), extrude=0.0, width=0.105)


def emit_starter(b):
    """Recoil starter on the left, with its slotted fan cover and pull grip."""
    c = (-0.084, 0.100, -0.030)
    b.lathe([(0.074, 0.0), (0.074, 0.014), (0.066, 0.022), (0.030, 0.026), (0.028, 0.022)], c, (-1, 0, 0), "saw_gray", segs=26)
    for k in range(12):
        with b.at(T(c[0] - 0.0205, c[1], c[2]) @ R(30 * k, 0, 0)):
            b.box((0, 0.049, 0), (0.0070, 0.026, 0.0065), "saw_black", bevel=0)
    b.lathe([(0.020, 0.0), (0.020, 0.006), (0.015, 0.008)], (c[0] - 0.0225, c[1], c[2]), (-1, 0, 0), "saw_orange", segs=14)
    b.sweep([(-0.096, 0.160, -0.058), (-0.100, 0.190, -0.064)], 0.0024, "halyard", segs=6)
    b.sweep([(-0.100, 0.193, -0.094), (-0.1005, 0.197, -0.064), (-0.100, 0.193, -0.034)], [0.0070, 0.0090, 0.0070], "saw_black", segs=8)
    for x, y, z, ax in ((-0.086, 0.040, 0.100, (-1, 0, 0)), (-0.086, 0.046, -0.108, (-1, 0, 0))):                                   # fuel and bar-oil caps
        b.lathe([(0.018, -0.006), (0.018, 0.006), (0.014, 0.010)], (x, y, z), ax, "saw_black", segs=14)


def emit_handles(b):
    # Rear handle: rubbered grip, throttle trigger, lockout and the wide rear hand guard
    path = smooth_path([(0, 0.196, 0.128), (0, 0.208, 0.165), GRIP, (0, 0.192, 0.262), (0, 0.140, 0.300), (0, 0.074, 0.296), (0, 0.034, 0.240), (0, 0.032, 0.135)], 4)
    n = len(path)
    b.sweep(path, [0.0175 if i < n * 0.55 else 0.0150 for i in range(n)], "saw_black", ry=[0.0215 if i < n * 0.55 else 0.0130 for i in range(n)], up=(1, 0, 0), segs=12)
    cbox(b, (0, 0.176, 0.190), (0.013, 0.030, 0.022), "saw_orange", rot=R(-20, 0, 0), bevel=0.003)
    cbox(b, (0, 0.229, 0.208), (0.013, 0.009, 0.052), "saw_orange", rot=R(8, 0, 0), bevel=0.003)
    cbox(b, (0.014, 0.022, 0.220), (0.096, 0.007, 0.130), "saw_black", bevel=0.003)
    # Full-wrap aluminum front handle in black rubber: reaches round both sides for roof work
    wrap = smooth_path([(-0.060, 0.030, -0.070), (-0.116, 0.050, -0.072), (-0.132, 0.130, -0.078), (-0.124, 0.230, -0.086), (-0.072, 0.286, -0.090), (0.030, 0.290, -0.090),
                        (0.112, 0.262, -0.086), (0.142, 0.180, -0.080), (0.138, 0.080, -0.074), (0.098, 0.030, -0.070), (0.040, 0.024, -0.070)], 4)
    b.sweep(wrap, 0.0125, "saw_black", segs=10)
    for x, y in ((-0.1165, 0.052), (0.1375, 0.082)):
        b.lathe([(0.0145, -0.010), (0.0145, 0.010)], (x, y, -0.073), (0, 1, 0), "rail_alu", segs=10)
    # Chain-brake hand guard
    guard = [(-0.090, 0.0), (0.082, 0.0), (0.090, 0.060), (0.070, 0.082), (-0.078, 0.082), (-0.098, 0.060)]
    with b.at(T(0, 0.212, -0.132) @ R(-14, 0, 0)):
        b.prism(guard, -0.004, 0.004, "saw_black", bevel=0.002)
    for x in (-0.074, 0.070):
        cbox(b, (x, 0.200, -0.124), (0.012, 0.060, 0.020), "saw_black", bevel=0.003)


def emit_front(b):
    # Muffler with spark-screen slots
    cbox(b, (-0.016, 0.112, -0.160), (0.108, 0.088, 0.046), "dark_steel", bevel=0.008)
    cbox(b, (-0.020, 0.122, -0.1845), (0.064, 0.034, 0.006), "pawl_steel", bevel=0.002)
    for k in range(4):
        b.box((-0.044 + 0.016 * k, 0.122, -0.1880), (0.006, 0.024, 0.003), "void", bevel=0)
    for x in (-0.060, 0.028):
        b.lathe([(0.0055, 0.0), (0.0055, 0.006)], (x, 0.146, -0.1825), (0, 0, -1), "chain_steel", segs=6)
    # Clutch cover with two captive bar nuts
    cover = [(0.100, -0.046), (0.108, 0.010), (0.085, 0.048), (-0.060, 0.052), (-0.112, 0.036), (-0.116, -0.032), (-0.050, -0.052)]
    with b.at(T(0.084, BAR_Y + 0.006, -0.020) @ R(0, 90, 0)):
        b.prism(cover, 0.0, 0.026, "saw_gray", bevel=0.005)
    for z in (-0.066, -0.032):
        b.lathe([(0.0105, 0.0), (0.0105, 0.011), (0.0075, 0.013)], (0.109, BAR_Y, z), (1, 0, 0), "chain_steel", segs=6)
    # Felling spikes either side of the bar
    spikes = [(0.0, -0.050)]
    for k in range(4):
        y = -0.044 + 0.026 * k
        spikes += [(0.006, y), (0.034, y + 0.013), (0.008, y + 0.020)]
    spikes += [(0.0, 0.062)]
    for x in (0.056, 0.092):
        with b.at(T(x, BAR_Y, -0.142) @ R(0, 90, 0)):
            b.prism(spikes, -0.0018, 0.0018, "pawl_steel")


def bar_outline(grow=0.0):
    """Side profile in (z, y): parallel rails, rounded sprocket nose."""
    h = 0.033 + grow
    nose = BAR_TIP + 0.033
    pts = [(-0.040, h)]
    pts += [(z, h + 0.0030 * math.sin(PI * (z + 0.040) / (nose + 0.040))) for z in np.linspace(-0.040, nose, 9)[1:-1]]
    pts += [(nose - h * math.sin(a), h * math.cos(a)) for a in np.linspace(0, PI, 15)]
    return pts + [(z, -y) for z, y in pts[:8][::-1]]


def emit_bar(b):
    out = bar_outline()
    flip = T(BAR_X, BAR_Y, 0) @ R(0, -90, 0)                       # local X -> +Z, local Z -> -X
    with b.at(flip):
        b.prism(out, -0.0024, 0.0024, "bar_steel")
        for s in (-1, 1):                                          # nose sprocket and lightening slots
            b.lathe([(0.0130, 0.0), (0.0130, 0.0006)], (BAR_TIP + 0.033, 0, s * 0.0024), (0, 0, s), "dark_steel", segs=14)
            b.box((-0.30, 0, s * 0.0026), (0.120, 0.012, 0.0006), "saw_orange", bevel=0)
    b.text("20 in  RESCUE", 0.016, "saw_black", T(BAR_X + 0.0031, BAR_Y, -0.300) @ R(0, 90, 0), extrude=0.0, width=0.105)
    # Chain: drive/tie links all round, a carbide cutter with its raker on every third one
    loop = [np.array(p) for p in bar_outline(0.0035)]
    seg = [np.linalg.norm(loop[(i + 1) % len(loop)] - loop[i]) for i in range(len(loop))]
    total = sum(seg) - seg[-1]                                     # the heel end is inside the clutch cover
    count = 84
    for k in range(count):
        d = (k + 0.5) / count * total
        i = 0
        while d > seg[i]:
            d -= seg[i]
            i += 1
        t = (loop[i + 1] - loop[i]) / seg[i]
        p = loop[i] + t * d
        with b.at(flip @ T(p[0], p[1], 0) @ R(0, 0, math.degrees(math.atan2(t[1], t[0])))):
            b.box((0, 0, 0), (total / count * 0.90, 0.0080, 0.0072 if k % 2 else 0.0050), "chain_steel", bevel=0)
            if k % 3 == 0:
                s = 1 if k % 6 else -1
                b.prism([(-0.0075, 0.003), (0.0055, 0.003), (0.0078, 0.0115), (-0.0075, 0.0090)], *sorted((s * 0.0006, s * 0.0052)), "carbide")
                b.box((0.0110, 0.0062, 0), (0.0040, 0.0060, 0.0026), "chain_steel", bevel=0)
    # Depth gauge: saddle that rides the bar on a graduated slide rod, so the cut stops above the rafters
    z = -0.455
    for s in (-1, 1):
        cbox(b, (BAR_X + s * 0.0125, BAR_Y + 0.004, z), (0.004, 0.118, 0.066), "rail_alu", bevel=0.0015)
    cbox(b, (BAR_X, BAR_Y + 0.0610, z), (0.029, 0.005, 0.066), "rail_alu", bevel=0.0015)
    cbox(b, (BAR_X, BAR_Y - 0.0575, z), (0.040, 0.007, 0.088), "saw_orange", bevel=0.002)
    b.lathe([(0.0058, 0.0), (0.0058, 0.345)], (BAR_X, BAR_Y + 0.0730, z - 0.020), (0, 0, 1), "chain_steel", segs=10)
    for k in range(6):
        b.lathe([(0.0066, 0.0), (0.0066, 0.004)], (BAR_X, BAR_Y + 0.0730, z + 0.070 + 0.030 * k), (0, 0, 1), "saw_black", segs=10)
    b.lathe([(0.0130, 0.0), (0.0130, 0.016), (0.0100, 0.018)], (BAR_X + 0.0145, BAR_Y + 0.044, z), (1, 0, 0), "saw_black", segs=10)
    cbox(b, (BAR_X, BAR_Y + 0.0730, -0.126), (0.020, 0.022, 0.030), "saw_black", bevel=0.003)


def emit_saw(b):
    emit_body(b)
    emit_starter(b)
    emit_handles(b)
    emit_front(b)
    emit_bar(b)


# =============================================================================
# ROOF VENTILATION HOLE
# =============================================================================

HALF = 0.625                          # clear opening, 1.25 m square
SIDE_N = 30                           # points per side of the torn edge


def square_ring(half_fn, y_fn):
    """Square outline walked counter-clockwise; half_fn(i) is the half width at that point, y_fn(i) its height."""
    out = []
    for s in range(4):
        c, sn = ((1, 0), (0, 1), (-1, 0), (0, -1))[s]
        for k in range(SIDE_N):
            i = s * SIDE_N + k
            h = half_fn(i)
            u = lerp(-1, 1, k / SIDE_N) * h
            out.append((c * h - sn * u, y_fn(i), sn * h + c * u))
    return out


def emit_hole(b):
    rng = np.random.default_rng(24)
    n = SIDE_N * 4
    saw = rng.normal(0, 0.006, n)
    torn = np.repeat(rng.normal(0, 0.016, n // 3), 3) + rng.normal(0, 0.005, n)
    curl = np.clip(np.repeat(rng.normal(0.004, 0.008, n // 3), 3), 0, 0.020)
    outer = np.repeat(rng.normal(0, 0.014, n // 5), 5)

    # Attic darkness
    b.box((0, 0.002, 0), (HALF * 2 + 0.05, 0.004, HALF * 2 + 0.05), "void", bevel=0)
    # Cut edge, sheathing lip, torn shingle edge, shingle field, feathered perimeter
    rings = [
        square_ring(lambda i: HALF + saw[i], lambda i: 0.003),
        square_ring(lambda i: HALF + saw[i], lambda i: 0.062),
        square_ring(lambda i: HALF + 0.052 + torn[i], lambda i: 0.064),
        square_ring(lambda i: HALF + 0.055 + torn[i], lambda i: 0.080 + curl[i]),
        square_ring(lambda i: HALF + 0.105 + torn[i] * 0.4, lambda i: 0.074 + curl[i] * 0.3),
        square_ring(lambda i: HALF + 0.170 + outer[i], lambda i: 0.030),
        square_ring(lambda i: HALF + 0.178 + outer[i], lambda i: 0.0),
    ]
    b.rings(rings, "shingle", cap=False, uv=(10.0, 5.0), mats=["sheathing", "sheathing", "shingle", "shingle", "shingle", "shingle"])

    # 2x6 rafters at 24 in centres, charred, with a cross-cut kerf where the saw kissed them
    for x in (-0.305, 0.305):
        b.box((x, 0.030, 0), (0.040, 0.052, HALF * 2 + 0.03), "char", bevel=0.004, uv_scale=2.2)
        for z in rng.uniform(-0.5, 0.5, 2):
            b.box((x, 0.0560, z), (0.042, 0.0030, 0.007), "void", bevel=0)
    for z in (-0.19, 0.27):                                        # charred skip sheathing left between the rafters
        b.box((rng.uniform(-0.03, 0.03), 0.020, z), (0.57, 0.018, 0.085), "char", rot=R(0, rng.uniform(-5, 5), 2), bevel=0.003, uv_scale=2.2)

    # Splintered sheathing teeth leaning into the opening
    for _ in range(34):
        s, u = rng.integers(4), rng.uniform(-0.57, 0.57)
        ln, w = rng.uniform(0.035, 0.125), rng.uniform(0.006, 0.016)
        y = rng.uniform(0.030, 0.056)
        with b.at(R(0, 90 * int(s), 0) @ T(u, y, HALF + 0.008) @ R(0, rng.uniform(-24, 24), 0)):
            drop = rng.uniform(-0.012, 0.004)
            b.rings([[(px * w * q, py * 0.005 * q + drop * f, -ln * f) for px, py in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
                     for f, q in ((0, 1), (0.55, 0.8), (1, 0.08))], "sheathing")

    # Torn shingle tabs peeled back around the cut
    for s in range(4):
        for k in range(5):
            u = lerp(-0.54, 0.54, k / 4) + rng.uniform(-0.05, 0.05)
            w, ln, up = rng.uniform(0.060, 0.115), rng.uniform(0.11, 0.17), rng.uniform(0.020, 0.062)
            with b.at(R(0, 90 * s, 0) @ T(u, 0.074, HALF + 0.160) @ R(0, rng.uniform(-14, 14), 0)):
                rows = []
                for f in np.linspace(0, 1, 5):
                    taper = w * (1 - 0.25 * f * rng.uniform(0.3, 1.0))
                    y, z = up * f ** 1.8, -ln * f
                    rows.append([(-taper, y, z), (-taper * 0.3, y + 0.004, z - 0.004 * f), (taper * 0.4, y + 0.003, z + 0.008 * f), (taper, y, z),
                                 (taper, y - 0.005, z), (-taper, y - 0.005, z)])
                b.rings(rows, "shingle", uv=(3.0, 8.0))
    # Loose cut-offs lying on the field
    for _ in range(7):
        a, r = rng.uniform(0, 2 * PI), rng.uniform(0.74, 0.79)
        q = max(abs(math.cos(a)), abs(math.sin(a)))
        b.box((r / q * math.cos(a) * 0.96, 0.066, r / q * math.sin(a) * 0.96), (rng.uniform(0.04, 0.09), 0.006, rng.uniform(0.02, 0.05)),
              ["shingle", "sheathing"][rng.integers(2)], rot=R(rng.uniform(-12, 12), rng.uniform(0, 180), rng.uniform(-12, 12)), bevel=0, uv_scale=8.0)


# =============================================================================

def check_glb(path):
    """Reads the file back: (triangles, min, max, scene roots, materials) in glTF / Godot axes."""
    data = path.read_bytes()
    g = json.loads(data[20:20 + struct.unpack_from("<I", data, 12)[0]])
    tris, lo, hi = 0, np.full(3, 1e9), np.full(3, -1e9)
    for node in g["nodes"]:
        if "mesh" not in node:
            continue
        off = np.array(node.get("translation", (0, 0, 0)))
        for p in g["meshes"][node["mesh"]]["primitives"]:
            tris += g["accessors"][p["indices"]]["count"] // 3
            a = g["accessors"][p["attributes"]["POSITION"]]
            lo, hi = np.minimum(lo, off + a["min"]), np.maximum(hi, off + a["max"])
    return tris, lo, hi, len(g["scenes"][0]["nodes"]), len(g["materials"])


def main():
    e9.OUT.mkdir(parents=True, exist_ok=True)
    o = (0, 0, 0)
    jobs = {
        "v11_ext_ladder_24ft.glb": [("Base_Section", emit_base, o), ("Fly_Section", emit_fly, o), ("Butt_Spurs", emit_spurs, (0, SPUR_Y, 0))],
        "v11_vent_chainsaw.glb": [("Chainsaw", emit_saw, GRIP)],
        "v11_roof_vent_hole.glb": [("Vent_Hole", emit_hole, o)],
    }
    print(f"\n  {'GLB':28s}{'bytes':>11s}{'tris':>8s}{'mats':>6s}   W x H x D (m)            min_y")
    for name, parts in jobs.items():
        e9.export(name, parts)
        path = e9.OUT / name
        tris, lo, hi, roots, mats = check_glb(path)
        d = hi - lo
        print(f"  {name:28s}{path.stat().st_size:>11,}{tris:>8,}{mats:>6d}   {d[0]:.3f} x {d[1]:.3f} x {d[2]:.3f}   {lo[1]:+.6f}")
        if abs(lo[1]) >= 5e-4:
            raise RuntimeError(f"{name}: min_y = {lo[1]}")
        if tris >= MAX_TRIS:
            raise RuntimeError(f"{name}: {tris} triangles, limit {MAX_TRIS}")
        if roots != 1:
            raise RuntimeError(f"{name}: {roots} root nodes")
    print("  3 GLBs verified")


if __name__ == "__main__":
    main()
