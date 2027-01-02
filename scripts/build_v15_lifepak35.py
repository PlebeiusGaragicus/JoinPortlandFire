"""
V15M STRYKER LIFEPAK 35 MONITOR / DEFIBRILLATOR (Blender 5.3 BMesh + NumPy)

Run:
  /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 \
      --python scripts/build_v15_lifepak35.py            (other folder:  -- --out /some/dir)

Writes ONLY:
  godot_sim/assets_v4/v15_lifepak35_monitor.glb   Monitor root with housing + side pockets + rear bag + cables

Conventions (Godot space, metres, min Y = 0.000)
  * Monitor footprint sits on Y = 0. Core housing faces -Z (operator side). Display tilted slightly up.
  * ~0.48 x 0.34 x 0.24 m including the soft side pockets and rear storage bag.
  * One material, one 1024 px atlas (albedo, normal, ORM, emission); cables & pockets and body share it.
  * Budget: <= 6,500 tris (one draw call for the whole unit).
"""
import math
import struct
import json
import sys
import tempfile
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Vector

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_v8_pfr_gear as g8  # noqa: E402
import build_v12_extrication_and_ems as v12  # noqa: E402
from build_v8_pfr_gear import FONT_BLACK, FONT_SANS, G2B, PI, R, T, smooth_path  # noqa: E402

OUT = g8.OUT_GLB
if "--out" in sys.argv:
    OUT = Path(sys.argv[sys.argv.index("--out") + 1])
TMP = Path(tempfile.mkdtemp(prefix="v15m_", dir="/tmp"))
v12.TMP = TMP  # v12's atlas helpers reuse their module-level TMP

ATLAS = v12.ATLAS
CELL = v12.CELL
MIN_PEAK = v12.MIN_PEAK


# =============================================================================
# DECALS (drawn into the atlas' decal half)
# =============================================================================

WHITE = (0.96, 0.97, 0.95)
BLACK = (0.045, 0.047, 0.05)
AMBER = (1.0, 0.72, 0.10)
RED = (0.96, 0.10, 0.08)


def decal_lifepak_logo(img):
    H, W, _ = img.shape
    y, x = np.mgrid[0:H, 0:W]
    img[:] = BLACK
    img[np.abs(y - H * 0.50) < H * 0.020] = AMBER
    v12.put(img, "LIFEPAK 35", W * 0.50, H * 0.26, FONT_BLACK, WHITE, width=W * 0.78, height=H * 0.30)
    v12.put(img, "stryker", W * 0.50, H * 0.76, FONT_BLACK, AMBER, width=W * 0.52, height=H * 0.24)


def decal_screen(img):
    """10.4-inch medical multi-channel display: ECG Lead-II, SpO2 pleth, EtCO2 cap, NIBP, header."""
    H, W, _ = img.shape
    y, x = np.mgrid[0:H, 0:W]
    img[:] = (0.010, 0.012, 0.018)
    glow = np.zeros((H, W))
    # thin header bar
    m = y < H * 0.10
    img[m] = (0.06, 0.07, 0.09)
    glow[m] = 0.35
    v12.put(img, "LIFEPAK 35", W * 0.20, H * 0.055, FONT_BLACK, (0.98, 0.78, 0.18), width=W * 0.28, height=H * 0.08)
    v12.put(img, "PT 01 · AMR 309", W * 0.78, H * 0.055, FONT_SANS, WHITE, width=W * 0.36, height=H * 0.07)
    # Three horizontal trace lanes: ECG green, SpO2 cyan, EtCO2 yellow
    lanes = [((0.14, 0.34), (0.20, 0.95, 0.30), "ecg"),
             ((0.40, 0.58), (0.20, 0.90, 0.95), "pleth"),
             ((0.64, 0.82), (0.98, 0.90, 0.18), "capno")]
    for (y0, y1), col, kind in lanes:
        mid = (y0 + y1) * 0.5 * H
        band = (y > y0 * H) & (y < y1 * H)
        # faint graticule
        for k in range(1, 8):
            xg = W * k / 8.0
            m = band & (np.abs(x - xg) < 1.0)
            img[m] = (0.10, 0.12, 0.16)
        # trace
        xs = np.arange(W)
        if kind == "ecg":
            # baseline w/ P, QRS spike, T bump, repeated
            period = W / 3.2
            phase = (xs % period) / period
            trace = np.zeros_like(xs, dtype=float)
            trace += 0.10 * np.exp(-((phase - 0.18) / 0.045) ** 2)      # P
            trace += -0.20 * np.exp(-((phase - 0.30) / 0.015) ** 2)     # Q
            trace += 1.00 * np.exp(-((phase - 0.32) / 0.012) ** 2)      # R spike
            trace += -0.35 * np.exp(-((phase - 0.35) / 0.018) ** 2)     # S
            trace += 0.18 * np.exp(-((phase - 0.54) / 0.060) ** 2)      # T
        elif kind == "pleth":
            period = W / 3.2
            phase = (xs % period) / period
            trace = 0.75 * np.exp(-((phase - 0.22) / 0.10) ** 2) + 0.15 * np.exp(-((phase - 0.50) / 0.22) ** 2)
        else:   # capnography box wave
            period = W / 3.2
            phase = (xs % period) / period
            trace = np.where((phase > 0.18) & (phase < 0.78), 0.78, 0.04) + 0.06 * np.sin(phase * 22.0)
        ys = mid - trace * (H * (y1 - y0) * 0.38)
        for j, yy in enumerate(ys):
            m = (np.abs(y - yy) < 1.6) & (np.abs(x - j) < 0.8)
            img[m] = col
            glow[m] = 1.0
        # label + numeric readout for each lane
        if kind == "ecg":
            v12.put(img, "II", W * 0.03, (y0 + 0.04) * H, FONT_BLACK, col, width=W * 0.04, height=H * 0.05)
            v12.put(img, "HR 82", W * 0.93, mid, FONT_BLACK, col, width=W * 0.12, height=H * 0.12)
        elif kind == "pleth":
            v12.put(img, "SpO2", W * 0.04, (y0 + 0.04) * H, FONT_BLACK, col, width=W * 0.08, height=H * 0.05)
            v12.put(img, "98 %", W * 0.93, mid, FONT_BLACK, col, width=W * 0.12, height=H * 0.11)
        else:
            v12.put(img, "EtCO2", W * 0.05, (y0 + 0.04) * H, FONT_BLACK, col, width=W * 0.10, height=H * 0.05)
            v12.put(img, "38", W * 0.93, mid, FONT_BLACK, col, width=W * 0.08, height=H * 0.12)
    # footer NIBP + time
    v12.put(img, "NIBP 126/78 (92)", W * 0.26, H * 0.93, FONT_SANS, (0.95, 0.96, 1.0), width=W * 0.42, height=H * 0.08)
    v12.put(img, "09:42:17", W * 0.80, H * 0.93, FONT_SANS, (0.95, 0.96, 1.0), width=W * 0.24, height=H * 0.08)
    return glow


def decal_buttons(img):
    """SHOCK / CHARGE / ANALYZE therapy key labels beside the display."""
    H, W, _ = img.shape
    img[:] = (0.09, 0.09, 0.10)
    glow = np.zeros((H, W))
    for k, (lbl, col) in enumerate((("SHOCK", (0.96, 0.10, 0.08)), ("CHARGE", (0.98, 0.72, 0.10)), ("ANALYZE", (0.20, 0.90, 0.40)))):
        y0 = H * (0.10 + 0.28 * k)
        y1 = H * (0.10 + 0.28 * k + 0.22)
        m = np.zeros((H, W), bool)
        m[int(y0):int(y1), int(W * 0.08):int(W * 0.92)] = True
        img[m] = col
        glow[m] = 0.55
        v12.put(img, lbl, W * 0.50, (y0 + y1) * 0.5, FONT_BLACK, WHITE, width=W * 0.66, height=(y1 - y0) * 0.55)
    return glow


def decal_pocket_label(img):
    H, W, _ = img.shape
    img[:] = (0.09, 0.10, 0.11)
    v12.put(img, "THERAPY  PADS", W * 0.50, H * 0.40, FONT_BLACK, (0.88, 0.88, 0.90), width=W * 0.88, height=H * 0.32)
    v12.put(img, "QUIK-COMBO  12-LEAD  SpO2  NIBP", W * 0.50, H * 0.80, FONT_SANS, (0.82, 0.70, 0.18), width=W * 0.92, height=H * 0.22)


# =============================================================================
# ATLAS LAYOUT
# =============================================================================

TILES = {
    "charcoal":  ((0, 0), ((0.085, 0.088, 0.094), 0.52, 0.0, "composite", 101)),     # main polymer
    "rubber":    ((1, 0), ((0.10, 0.10, 0.105), 0.85, 0.0, "knurl", 103)),            # corner bumpers, handle grip
    "amber":     ((2, 0), ((0.98, 0.72, 0.10), 0.38, 0.0, "paint", 105)),             # Stryker bezel
    "metal":     ((3, 0), ((0.66, 0.67, 0.69), 0.34, 0.90, "forged", 107)),           # D-rings, hinges
    "cordura":   ((0, 1), ((0.060, 0.065, 0.075), 0.90, 0.0, "web", 109)),            # ballistic cordura
    "slate":     ((1, 1), ((0.115, 0.125, 0.145), 0.80, 0.0, "web", 111)),            # dark-slate accent panels
    "cable_red": ((2, 1), ((0.80, 0.10, 0.08), 0.62, 0.0, "composite", 113)),         # therapy cable jacket
    "cable_grn": ((3, 1), ((0.18, 0.60, 0.28), 0.62, 0.0, "composite", 115)),         # ECG trunk jacket
}

DECALS = {
    "d_logo":   ((0, 512, 512, 128), BLACK, decal_lifepak_logo, 0.28),
    "d_screen": ((0, 640, 768, 384), (0.010, 0.012, 0.018), decal_screen, 0.20),
    "d_keys":   ((768, 640, 256, 384), (0.09, 0.09, 0.10), decal_buttons, 0.30),
    "d_pocket": ((512, 512, 512, 128), (0.09, 0.10, 0.11), decal_pocket_label, 0.85),
}


# =============================================================================
# MONITOR GEOMETRY (one emitter, one node: "Monitor")
# =============================================================================

# Core housing: sits centred on X, faces -Z (operator side).
C_W, C_H, C_D = 0.340, 0.230, 0.180          # core housing
BASE_Y = 0.000
FLOOR_Y = BASE_Y + 0.022                      # rubber foot thickness lifts the shell
TOP_Y = FLOOR_Y + C_H                          # top of shell
# Display panel lives tilted on the front face.
SCREEN_W, SCREEN_H = 0.220, 0.165
SCREEN_CX = -0.036                             # screen biased to the left, therapy keys on the right
POCKET_W = 0.072
POCKET_H = 0.150
POCKET_D = 0.195


def rrect(w, h, r, n=4):
    out = []
    for cx, cy, a0 in ((1, 1, 0), (-1, 1, 90), (-1, -1, 180), (1, -1, 270)):
        for k in range(n + 1):
            a = math.radians(a0 + 90 * k / n)
            out.append((cx * (w / 2 - r) + r * math.cos(a), cy * (h / 2 - r) + r * math.sin(a)))
    return out


def loft(b, secs, mat):
    """secs: (z, cy, w, h, r). Rings lofted along +Z."""
    b.rings([[(x, cy + y, z) for x, y in rrect(w, h, r)] for z, cy, w, h, r in secs], mat)


def emit_monitor(b):
    # ------------------------------------------------------------ rubber feet pad
    b.box((0.0, FLOOR_Y - 0.011, 0.0), (C_W - 0.030, 0.022, C_D - 0.020), "rubber", bevel=0.006)

    # ------------------------------------------------------------ core polymer shell: rounded brick
    cy = (FLOOR_Y + TOP_Y) * 0.5
    loft(b, [
        (-C_D * 0.5 + 0.008, cy, C_W - 0.030, C_H - 0.010, 0.022),
        (-C_D * 0.5 + 0.040, cy, C_W - 0.006, C_H - 0.002, 0.024),
        (0.0,                cy, C_W - 0.004, C_H - 0.002, 0.024),
        ( C_D * 0.5 - 0.040, cy, C_W - 0.006, C_H - 0.002, 0.024),
        ( C_D * 0.5 - 0.008, cy, C_W - 0.030, C_H - 0.010, 0.022),
    ], "charcoal")

    # Rubberised corner bumpers: cylinders at the four vertical corners of the shell
    for sx in (-1, 1):
        for sz in (-1, 1):
            cx = sx * (C_W * 0.5 - 0.004)
            cz = sz * (C_D * 0.5 - 0.004)
            b.lathe([(0.026, 0.0), (0.028, 0.008), (0.028, C_H - 0.020), (0.026, C_H - 0.012)],
                    (cx, FLOOR_Y + 0.006, cz), (0, 1, 0), "rubber", segs=10)

    # ------------------------------------------------------------ Stryker amber/red accent bezel stripe along top edge
    for sz in (-1, 1):
        b.box((0.0, TOP_Y - 0.004, sz * (C_D * 0.5 - 0.004)), (C_W - 0.040, 0.012, 0.006), "amber", bevel=0.002)
    # short red accent flags on the front face, framing the therapy keys
    b.box((0.118, FLOOR_Y + 0.036, -C_D * 0.5 - 0.0015), (0.046, 0.010, 0.005), "amber", bevel=0.001)
    b.box((0.118, TOP_Y - 0.036,  -C_D * 0.5 - 0.0015), (0.046, 0.010, 0.005), "amber", bevel=0.001)

    # ------------------------------------------------------------ top carry handle (stretched rounded loop)
    hy = TOP_Y + 0.070
    path = smooth_path([(-C_W * 0.22, TOP_Y + 0.004, -0.010),
                        (-C_W * 0.22, hy - 0.010, -0.010),
                        (-C_W * 0.12, hy, -0.010),
                        ( C_W * 0.12, hy, -0.010),
                        ( C_W * 0.22, hy - 0.010, -0.010),
                        ( C_W * 0.22, TOP_Y + 0.004, -0.010)], 3)
    b.sweep(path, 0.013, "charcoal", segs=8)
    # rubberised grip wrap over the middle of the handle
    n = len(path)
    b.sweep(path[n // 2 - 4:n // 2 + 5], 0.016, "rubber", segs=8)
    # handle anchor pads
    for sx in (-1, 1):
        b.box((sx * C_W * 0.22, TOP_Y + 0.005, -0.010), (0.034, 0.014, 0.038), "charcoal", bevel=0.004)

    # ------------------------------------------------------------ 10.4" touchscreen on the angled front
    front_z = -C_D * 0.5 - 0.0008
    glass_z = front_z - 0.0018
    scx = SCREEN_CX
    scy = (FLOOR_Y + TOP_Y) * 0.5 + 0.004
    # recessed bezel frame
    b.box((scx, scy, front_z + 0.0005), (SCREEN_W + 0.016, SCREEN_H + 0.016, 0.004), "charcoal", bevel=0.002)
    # glass panel with the decal_screen emission texture
    b.patch([[(scx - SCREEN_W * 0.5, scy - SCREEN_H * 0.5, glass_z),
              (scx + SCREEN_W * 0.5, scy - SCREEN_H * 0.5, glass_z)],
             [(scx - SCREEN_W * 0.5, scy + SCREEN_H * 0.5, glass_z),
              (scx + SCREEN_W * 0.5, scy + SCREEN_H * 0.5, glass_z)]],
            "d_screen",
            [[(0, 0), (1, 0)], [(0, 1), (1, 1)]], (0, 0, -1))

    # ------------------------------------------------------------ therapy keypad (SHOCK / CHARGE / ANALYZE) to the right
    kx = 0.118
    b.box((kx, scy, front_z + 0.001), (0.050, SCREEN_H + 0.004, 0.004), "charcoal", bevel=0.002)
    b.patch([[(kx - 0.022, scy - SCREEN_H * 0.5, glass_z),
              (kx + 0.022, scy - SCREEN_H * 0.5, glass_z)],
             [(kx - 0.022, scy + SCREEN_H * 0.5, glass_z),
              (kx + 0.022, scy + SCREEN_H * 0.5, glass_z)]],
            "d_keys", [[(0, 0), (1, 0)], [(0, 1), (1, 1)]], (0, 0, -1))
    # tactile bezel bumps framing the therapy keys
    for ky in (scy - 0.050, scy, scy + 0.050):
        b.lathe([(0.009, 0.0), (0.011, 0.003), (0.011, 0.005), (0.008, 0.008)],
                (kx + 0.028, ky, front_z - 0.002), (0, 0, -1), "amber", segs=10)

    # ------------------------------------------------------------ LIFEPAK 35 logo strip along the top of the front face
    b.patch([[(-0.120, TOP_Y - 0.026, front_z + 0.001), (0.070, TOP_Y - 0.026, front_z + 0.001)],
             [(-0.120, TOP_Y - 0.008, front_z + 0.001), (0.070, TOP_Y - 0.008, front_z + 0.001)]],
            "d_logo", [[(0, 0), (1, 0)], [(0, 1), (1, 1)]], (0, 0, -1))

    # ------------------------------------------------------------ parameter port block (left flank of front face, below screen)
    b.box((-0.128, FLOOR_Y + 0.036, front_z + 0.002), (0.046, 0.046, 0.008), "slate", bevel=0.003)
    # three labelled port bezels: ECG (green), SpO2 (blue ring), NIBP (black)
    for k, col in enumerate(("cable_grn", "metal", "charcoal")):
        b.lathe([(0.009, 0.0), (0.011, 0.002), (0.010, 0.006)],
                (-0.146 + 0.018 * k, FLOOR_Y + 0.036, front_z - 0.002), (0, 0, -1), col, segs=10)

    # therapy (defib) cable port on the right side front (larger)
    b.lathe([(0.014, 0.0), (0.016, 0.004), (0.014, 0.010)],
            (0.148, TOP_Y - 0.062, front_z - 0.002), (0, 0, -1), "cable_red", segs=12)

    # shoulder-strap D-rings on upper corners of the shell
    for sx in (-1, 1):
        ring_c = Vector((sx * (C_W * 0.5 - 0.002), TOP_Y - 0.025, 0.0))
        b.lathe([(0.012, 0.0), (0.014, 0.003), (0.012, 0.006)],
                ring_c, (sx, 0, 0), "metal", segs=8)
        # the oval D-ring itself
        dring = smooth_path([(sx * (C_W * 0.5 + 0.004), TOP_Y - 0.010, 0.0),
                             (sx * (C_W * 0.5 + 0.018), TOP_Y - 0.002, 0.0),
                             (sx * (C_W * 0.5 + 0.022), TOP_Y - 0.025, 0.0),
                             (sx * (C_W * 0.5 + 0.018), TOP_Y - 0.048, 0.0),
                             (sx * (C_W * 0.5 + 0.004), TOP_Y - 0.040, 0.0)], 2)
        b.sweep(dring, 0.0025, "metal", segs=6, loop=True)

    # ------------------------------------------------------------ side storage pockets (left & right ballistic cordura)
    for sx in (-1, 1):
        base_x = sx * (C_W * 0.5 + POCKET_W * 0.5 - 0.004)
        cyP = FLOOR_Y + POCKET_H * 0.5 + 0.020
        # body: two rings of a rounded slab, angled outward slightly
        pock_rings = []
        tilt = sx * 0.055
        for (z, scale) in ((-POCKET_D * 0.5,  0.78), (-POCKET_D * 0.28, 1.00), (POCKET_D * 0.12, 1.00), (POCKET_D * 0.5, 0.74)):
            w = POCKET_W * scale
            h = POCKET_H * (0.92 if abs(z) > POCKET_D * 0.4 else 1.0)
            ring = []
            for x, y in rrect(w, h, 0.022):
                px = base_x + x + tilt * (y / (h * 0.5))
                ring.append((px, cyP + y, z))
            pock_rings.append(ring)
        b.rings(pock_rings, "cordura")
        # inset slate zipper-flap seam strip down the outer face
        b.box((sx * (C_W * 0.5 + POCKET_W - 0.010), cyP, 0.0),
              (0.004, POCKET_H * 0.92, POCKET_D * 0.74), "slate", bevel=0.001)
        # reflective grey piping along the top edge
        b.box((base_x, cyP + POCKET_H * 0.5 - 0.004, 0.0),
              (POCKET_W - 0.010, 0.006, POCKET_D * 0.82), "metal", bevel=0.001)
        # metallic zipper pull (small angled chrome nub)
        b.box((sx * (C_W * 0.5 + POCKET_W - 0.018), cyP + POCKET_H * 0.42, POCKET_D * 0.42),
              (0.010, 0.014, 0.006), "metal", rot=R(0, 0, sx * 14), bevel=0.001)
        # Velcro flap seam line (thin amber stitch across the lower front)
        b.box((base_x, cyP - POCKET_H * 0.32, -POCKET_D * 0.35),
              (POCKET_W - 0.022, 0.003, 0.004), "amber", bevel=0.0005)
        # pocket label patch on outer face
        xd = sx * (C_W * 0.5 + POCKET_W - 0.006)
        half = POCKET_D * 0.30
        b.patch([[(xd, cyP - 0.022, -half * sx), (xd, cyP - 0.022, half * sx)],
                 [(xd, cyP + 0.022, -half * sx), (xd, cyP + 0.022, half * sx)]],
                "d_pocket", [[(0, 0), (1, 0)], [(0, 1), (1, 1)]], (sx, 0, 0))

    # ------------------------------------------------------------ rear storage bag (Stryker Storage Bag Kit accessory)
    rbag_z = C_D * 0.5 + 0.050
    rb_cy = FLOOR_Y + 0.090
    rbag_rings = []
    for (z, w, h, r) in ((C_D * 0.5 - 0.002, C_W * 0.74, 0.150, 0.022),
                         (C_D * 0.5 + 0.030, C_W * 0.82, 0.170, 0.026),
                         (rbag_z,           C_W * 0.80, 0.170, 0.026),
                         (rbag_z + 0.032,    C_W * 0.70, 0.150, 0.022)):
        rbag_rings.append([(x, rb_cy + y, z) for x, y in rrect(w, h, r)])
    b.rings(rbag_rings, "cordura")
    # slate tri-accent panel on the rear bag outer face
    b.box((0.0, rb_cy + 0.020, rbag_z + 0.034),
          (C_W * 0.50, 0.060, 0.004), "slate", bevel=0.002)
    # zipper seam down the centre of the rear bag
    b.box((0.0, rb_cy, rbag_z + 0.033),
          (0.006, 0.130, 0.004), "metal", bevel=0.001)
    # ------------------------------------------------------------ coiled therapy cable: red/grey TRUE-LOCK defib cable from front port into right pocket
    therapy_start = (0.148, TOP_Y - 0.062, front_z - 0.008)
    # coils inside the right pocket (compact helix); exit to outside world trimmed off
    coil_r = 0.040
    coil_cx = C_W * 0.5 + POCKET_W * 0.5 - 0.010
    coil_cy = FLOOR_Y + POCKET_H * 0.5 + 0.026
    coil_cz = -POCKET_D * 0.06
    coil_pts = [therapy_start,
                (0.160, TOP_Y - 0.090, front_z - 0.030),
                (0.200, TOP_Y - 0.110, front_z - 0.040),
                (coil_cx - coil_r * 0.6, coil_cy + coil_r, coil_cz)]
    # helix turns inside the pocket (3 turns, front-of-pocket facing)
    turns = 3
    steps = 18
    for i in range(steps * turns):
        t = i / steps
        ang = t * 2 * PI
        coil_pts.append((coil_cx + coil_r * math.cos(ang),
                         coil_cy + coil_r * math.sin(ang),
                         coil_cz + 0.006 * math.sin(ang * 0.5) + 0.002 * t))
    coil_pts.append((coil_cx + coil_r * 0.8, coil_cy - coil_r * 0.9, coil_cz + 0.018))
    b.sweep(smooth_path(coil_pts, 1), 0.006, "cable_red", segs=6)

    # ------------------------------------------------------------ coiled ECG / SpO2 / NIBP cables: green, blue(metal-ish), black into left pocket
    lp_cx = -(C_W * 0.5 + POCKET_W * 0.5 - 0.010)
    lp_cy = FLOOR_Y + POCKET_H * 0.5 + 0.018
    lp_cz = -POCKET_D * 0.06
    left_cables = [
        ((-0.146, FLOOR_Y + 0.036, front_z - 0.010), "cable_grn", 0.005, 0.034),   # ECG trunk green
        ((-0.128, FLOOR_Y + 0.036, front_z - 0.010), "metal",      0.004, 0.026),   # SpO2 blue-metal
        ((-0.110, FLOOR_Y + 0.036, front_z - 0.010), "charcoal",   0.005, 0.030),   # NIBP black ribbed
    ]
    for (start, mat, r_cable, radius) in left_cables:
        pts = [start,
               (start[0] - 0.020, start[1] + 0.034, front_z - 0.030),
               (start[0] - 0.060, start[1] + 0.046, front_z - 0.048),
               (lp_cx + radius * 0.6, lp_cy + radius, lp_cz)]
        turns = 2
        steps = 14
        for i in range(steps * turns):
            t = i / steps
            ang = t * 2 * PI
            pts.append((lp_cx + radius * math.cos(ang),
                        lp_cy + radius * math.sin(ang),
                        lp_cz + 0.005 * math.sin(ang * 0.5) + 0.002 * t))
        pts.append((lp_cx + radius * 0.8, lp_cy - radius * 0.85, lp_cz + 0.016))
        b.sweep(smooth_path(pts, 1), r_cable, mat, segs=6)


# =============================================================================
# EXPORT & CHECKS
# =============================================================================

def export(fname):
    g8.new_scene()
    stem = Path(fname).stem
    mat = v12.atlas_material(stem, v12.build_atlas(stem, TILES, DECALS), 2.2)
    b = v12.LeanBuilder("Monitor", 0.72)
    emit_monitor(b)
    b.bm.normal_update()
    v12.atlas_uvs(b, TILES, DECALS)
    # bring lowest vertex (blender Z) to zero
    low = min(v.co.z for v in b.bm.verts)
    for v in b.bm.verts:
        v.co.z -= low
    for e in b.bm.edges:
        if len(e.link_faces) == 2 and e.calc_face_angle(0.0) > g8.SHARP_ANGLE:
            e.smooth = False
    for f in b.bm.faces:
        f.material_index = 0
    bmesh.ops.triangulate(b.bm, faces=b.bm.faces[:])
    tris = len(b.bm.faces)
    print(f"    Monitor: {tris:,} tris")
    me = bpy.data.meshes.new("Monitor")
    b.bm.to_mesh(me)
    b.bm.free()
    me.materials.append(mat)
    root = bpy.data.objects.new(stem, None)
    bpy.context.scene.collection.objects.link(root)
    ob = bpy.data.objects.new("Monitor", me)
    ob.parent = root
    bpy.context.scene.collection.objects.link(ob)
    OUT.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(filepath=str(OUT / fname), export_format="GLB", export_yup=True,
                              export_materials="EXPORT", export_tangents=True)


def check_glb(path, tri_range, want_nodes):
    data = path.read_bytes()
    jl = struct.unpack_from("<I", data, 12)[0]
    g = json.loads(data[20:20 + jl])
    blob = data[20 + jl + 8:]
    tris, surfs, lo, hi = 0, 0, np.full(3, 1e9), np.full(3, -1e9)
    for node in g["nodes"]:
        if "mesh" not in node:
            continue
        off = np.array(node.get("translation", (0, 0, 0)))
        for p in g["meshes"][node["mesh"]]["primitives"]:
            surfs += 1
            tris += g["accessors"][p["indices"]]["count"] // 3
            a = g["accessors"][p["attributes"]["POSITION"]]
            lo, hi = np.minimum(lo, off + a["min"]), np.maximum(hi, off + a["max"])
    d = hi - lo
    print(f"\n  {path.name}: {path.stat().st_size:,} bytes, {tris:,} tris, {surfs} surfaces, {len(g['materials'])} material")
    print(f"    size {d[0]:.3f} x {d[1]:.3f} x {d[2]:.3f} m, min_y = {lo[1]:+.6f}, nodes {[n['name'] for n in g['nodes']]}")
    m = g["materials"][0]
    for need in ("normalTexture", "occlusionTexture", "emissiveTexture"):
        assert need in m, f"{path.name}: material has no {need}"
    assert "baseColorTexture" in m["pbrMetallicRoughness"] and "metallicRoughnessTexture" in m["pbrMetallicRoughness"]
    for i, im in enumerate(g["images"]):
        bv = g["bufferViews"][im["bufferView"]]
        png = TMP / f"check_{path.stem}_{i}.png"
        png.write_bytes(blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]])
        img = bpy.data.images.load(str(png))
        img.colorspace_settings.name = "Non-Color"
        px = np.empty(len(img.pixels), np.float32)
        img.pixels.foreach_get(px)
        rgb = px.reshape(-1, img.channels)[:, :3] * 255
        lum = float((rgb @ np.array([0.2126, 0.7152, 0.0722])).mean())
        print(f"    PNG {im['name']:36s} {img.size[0]}x{img.size[1]}  max RGB {rgb.max():5.1f}  mean luminance {lum:5.1f}")
        assert rgb.max() >= 235, f"{path.name}: {im['name']} max RGB {rgb.max():.0f} below 235"
        bpy.data.images.remove(img)
    assert abs(lo[1]) < 5e-4, f"{path.name}: min_y = {lo[1]}"
    assert tri_range[0] <= tris <= tri_range[1], f"{path.name}: {tris} triangles, wanted {tri_range}"
    missing = set(want_nodes) - {n["name"] for n in g["nodes"]}
    assert not missing, f"{path.name}: missing nodes {missing}"


def main():
    export("v15_lifepak35_monitor.glb")
    check_glb(OUT / "v15_lifepak35_monitor.glb", (2800, 6500), ("Monitor",))
    for f in TMP.iterdir():
        f.unlink()
    TMP.rmdir()
    print("\n  v15 LIFEPAK 35 monitor verified")


if __name__ == "__main__":
    main()
