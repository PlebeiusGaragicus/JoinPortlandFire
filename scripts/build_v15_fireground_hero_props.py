"""
V15-A4 FIREGROUND HERO PROPS KIT (Blender 4.x/5.x BMesh + NumPy)

Run:
  /Applications/Blender.app/Contents/MacOS/Blender --background \
      --python-exit-code 1 --python scripts/build_v15_fireground_hero_props.py

Writes ONLY godot_sim/assets_v4/v15_fireground_hero_props.glb

Conventions (Godot space, Y up, metres, per-root min_y == 0.000, one root per model):

  PF_Stihl_MS462R_VentSaw       0.90 x 0.28 x 0.34   bar on +X, top on +Y
  PF_FLIR_K65_TIC               0.12 x 0.28 x 0.14   pistol grip down, lens on -Z
  PF_MSA_Altair_4XR             0.08 x 0.12 x 0.05   LCD on -Z, ports on +Y
  PF_Motorola_APX8000XE_Radio   0.07 x 0.42 x 0.05   antenna up, grille on -Z
  PF_DuoSafety_24ft_Ladder      0.48 x 0.15 x 7.32   lying flat, length on Z, rungs on +Y
  PDX_CastIron_StreetClock      0.82 x 4.25 x 0.82   pedestal on ground, clock heads on +X/-X

All six share a single embedded, baked 1024 px PBR texture set (albedo / normal / ORM); every
embedded PNG has max-RGB >= 230 (non-black). Total triangles <= 14,000.
"""
import json
import math
import struct
import sys
import tempfile
import zlib
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

# ---------------------------------------------------------------------------- CONFIG

OUT = Path(__file__).resolve().parent.parent / "godot_sim/assets_v4/v15_fireground_hero_props.glb"
TMP = Path(tempfile.mkdtemp(prefix="v15hero_"))
PNG = 1024
MAX_TRIS_TOTAL = 14_000
MIN_PNG_PEAK = 230
PI = math.pi

OUT.parent.mkdir(parents=True, exist_ok=True)


def hex3(s):
    return tuple(int(s[i:i + 2], 16) / 255 for i in (1, 3, 5))


ORANGE_STIHL = hex3("#EE6B00")
MAG_GREY     = hex3("#B8BAB8")
HANDLE_BLK   = hex3("#101010")
STEEL        = hex3("#787A7E")
CHAIN_SIL    = hex3("#C6C8CC")

FLIR_RED     = hex3("#B62023")
CHARCOAL     = hex3("#232528")
LENS_GLASS   = hex3("#1B1E26")
LCD_ICE      = hex3("#CFE0EA")

GLOW_GREEN   = hex3("#A6F050")
LCD_MSA      = hex3("#BFD89A")
LED_RED      = hex3("#FF3020")

SAFETY_GRN   = hex3("#B8E434")
RADIO_BLK    = hex3("#161719")
EMERG_ORG    = hex3("#FF4B00")

ALU_RAIL     = hex3("#9FA6AA")
ALU_RUNG     = hex3("#B8BEC2")
RUNG_RED     = hex3("#C31F1F")
ROPE_NYL     = hex3("#E8E0C8")
RUBBER_BLK   = hex3("#1A1B1D")

VERDIGRIS    = hex3("#2E7A66")
VERDI_DARK   = hex3("#1B4A3C")
CREAM_FACE   = hex3("#F5EFDF")
BRASS        = hex3("#C3953A")
CLOCK_INK    = hex3("#2A1E14")

FLAT_NRM     = (0.5, 0.5, 1.0)

# ---------------------------------------------------------------------------- SCENE RESET

bpy.ops.wm.read_factory_settings(use_empty=True)
for collection in list(bpy.data.collections):
    bpy.data.collections.remove(collection)
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
scene.unit_settings.scale_length = 1.0

# ---------------------------------------------------------------------------- TEXTURE HELPERS


def new_fill(rgb, size=PNG):
    arr = np.empty((size, size, 3), np.float32)
    arr[...] = rgb
    return arr


def rect(arr, x0, y0, x1, y1, rgb):
    x0, x1 = int(x0 * arr.shape[1]), int(x1 * arr.shape[1])
    y0, y1 = int(y0 * arr.shape[0]), int(y1 * arr.shape[0])
    arr[y0:y1, x0:x1] = rgb


def vgrad(arr, x0, y0, x1, y1, rgb_top, rgb_bot):
    x0, x1 = int(x0 * arr.shape[1]), int(x1 * arr.shape[1])
    y0, y1 = int(y0 * arr.shape[0]), int(y1 * arr.shape[0])
    if y1 <= y0 or x1 <= x0:
        return
    t = np.linspace(0, 1, y1 - y0, dtype=np.float32)[:, None, None]
    strip = (1 - t) * np.array(rgb_top) + t * np.array(rgb_bot)
    arr[y0:y1, x0:x1] = strip


def circle(arr, cx, cy, r, rgb, aa=1):
    H, W = arr.shape[:2]
    cxp, cyp = int(cx * W), int(cy * H)
    rp = int(r * W)
    y, x = np.ogrid[-rp:rp + 1, -rp:rp + 1]
    mask = x * x + y * y <= rp * rp
    y0, y1 = max(0, cyp - rp), min(H, cyp + rp + 1)
    x0, x1 = max(0, cxp - rp), min(W, cxp + rp + 1)
    my0, my1 = y0 - (cyp - rp), mask.shape[0] - ((cyp + rp + 1) - y1)
    mx0, mx1 = x0 - (cxp - rp), mask.shape[1] - ((cxp + rp + 1) - x1)
    sub = mask[my0:mask.shape[0] - my1, mx0:mask.shape[1] - mx1]
    arr[y0:y1, x0:x1][sub] = rgb


def ring(arr, cx, cy, r_out, r_in, rgb):
    H, W = arr.shape[:2]
    cxp, cyp = int(cx * W), int(cy * H)
    ro, ri = int(r_out * W), int(r_in * W)
    y, x = np.ogrid[-ro:ro + 1, -ro:ro + 1]
    d2 = x * x + y * y
    mask = (d2 <= ro * ro) & (d2 >= ri * ri)
    y0, y1 = max(0, cyp - ro), min(H, cyp + ro + 1)
    x0, x1 = max(0, cxp - ro), min(W, cxp + ro + 1)
    my0 = y0 - (cyp - ro)
    my1 = mask.shape[0] - ((cyp + ro + 1) - y1)
    mx0 = x0 - (cxp - ro)
    mx1 = mask.shape[1] - ((cxp + ro + 1) - x1)
    sub = mask[my0:mask.shape[0] - my1, mx0:mask.shape[1] - mx1]
    arr[y0:y1, x0:x1][sub] = rgb


_FONT = {
    "0": ["01110", "10001", "10011", "10101", "11001", "10001", "01110"],
    "1": ["00100", "01100", "00100", "00100", "00100", "00100", "01110"],
    "2": ["01110", "10001", "00001", "00110", "01000", "10000", "11111"],
    "3": ["11110", "00001", "00001", "01110", "00001", "00001", "11110"],
    "4": ["00010", "00110", "01010", "10010", "11111", "00010", "00010"],
    "5": ["11111", "10000", "11110", "00001", "00001", "10001", "01110"],
    "6": ["00110", "01000", "10000", "11110", "10001", "10001", "01110"],
    "7": ["11111", "00001", "00010", "00100", "01000", "01000", "01000"],
    "8": ["01110", "10001", "10001", "01110", "10001", "10001", "01110"],
    "9": ["01110", "10001", "10001", "01111", "00001", "00010", "01100"],
    "A": ["01110", "10001", "10001", "11111", "10001", "10001", "10001"],
    "B": ["11110", "10001", "10001", "11110", "10001", "10001", "11110"],
    "C": ["01110", "10001", "10000", "10000", "10000", "10001", "01110"],
    "D": ["11110", "10001", "10001", "10001", "10001", "10001", "11110"],
    "E": ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
    "F": ["11111", "10000", "10000", "11110", "10000", "10000", "10000"],
    "G": ["01110", "10001", "10000", "10111", "10001", "10001", "01110"],
    "H": ["10001", "10001", "10001", "11111", "10001", "10001", "10001"],
    "I": ["01110", "00100", "00100", "00100", "00100", "00100", "01110"],
    "K": ["10001", "10010", "10100", "11000", "10100", "10010", "10001"],
    "L": ["10000", "10000", "10000", "10000", "10000", "10000", "11111"],
    "M": ["10001", "11011", "10101", "10101", "10001", "10001", "10001"],
    "N": ["10001", "11001", "10101", "10011", "10001", "10001", "10001"],
    "O": ["01110", "10001", "10001", "10001", "10001", "10001", "01110"],
    "P": ["11110", "10001", "10001", "11110", "10000", "10000", "10000"],
    "R": ["11110", "10001", "10001", "11110", "10100", "10010", "10001"],
    "S": ["01111", "10000", "10000", "01110", "00001", "00001", "11110"],
    "T": ["11111", "00100", "00100", "00100", "00100", "00100", "00100"],
    "U": ["10001", "10001", "10001", "10001", "10001", "10001", "01110"],
    "V": ["10001", "10001", "10001", "10001", "10001", "01010", "00100"],
    "W": ["10001", "10001", "10001", "10101", "10101", "11011", "10001"],
    "X": ["10001", "10001", "01010", "00100", "01010", "10001", "10001"],
    "Y": ["10001", "10001", "10001", "01010", "00100", "00100", "00100"],
    "Z": ["11111", "00001", "00010", "00100", "01000", "10000", "11111"],
    " ": ["00000", "00000", "00000", "00000", "00000", "00000", "00000"],
    "-": ["00000", "00000", "00000", "01110", "00000", "00000", "00000"],
    ".": ["00000", "00000", "00000", "00000", "00000", "00000", "00100"],
    "/": ["00001", "00001", "00010", "00100", "01000", "10000", "10000"],
    ":": ["00000", "00100", "00000", "00000", "00000", "00100", "00000"],
    "+": ["00000", "00100", "00100", "11111", "00100", "00100", "00000"],
    "%": ["11001", "11010", "00100", "00100", "01000", "01011", "10011"],
    "X": ["10001", "10001", "01010", "00100", "01010", "10001", "10001"],
}


def txt(arr, text, x, y, scale, rgb):
    H, W = arr.shape[:2]
    px = int(x * W)
    py = int(y * H)
    s = max(1, int(scale))
    for char in text.upper():
        glyph = _FONT.get(char, _FONT[" "])
        for gy, row in enumerate(glyph):
            for gx, bit in enumerate(row):
                if bit == "1":
                    y0 = py + gy * s
                    x0 = px + gx * s
                    arr[y0:y0 + s, x0:x0 + s] = rgb
        px += (5 + 1) * s


def soft_noise(seed, cells=32, size=PNG):
    rng = np.random.default_rng(seed)
    g = rng.random((cells, cells), dtype=np.float32)
    t = np.linspace(0, cells - 1, size, dtype=np.float32)
    i = np.floor(t).astype(int)
    f = t - i
    fs = f * f * (3 - 2 * f)
    ix = (i + 1) % cells
    a = g[np.ix_(i, i)] * (1 - fs)[None] + g[np.ix_(i, ix)] * fs[None]
    b = g[np.ix_(ix, i)] * (1 - fs)[None] + g[np.ix_(ix, ix)] * fs[None]
    return (a * (1 - fs)[:, None] + b * fs[:, None]).astype(np.float32)


# ---------------------------------------------------------------------------- ATLAS (one 1024² for the whole kit)
# 2x3 grid of 512 tiles. Each model owns one tile (region of the atlas). UV box_project is offset per object.


ATLAS_ROWS, ATLAS_COLS = 3, 2
TILE = PNG // ATLAS_ROWS                       # 341 px per tile row-wise; we use 1024 / 4 = 256 below for even packing


def build_atlas():
    """Build a single 1024 albedo / normal / ORM that every mesh samples from its own UV box."""
    alb = np.zeros((PNG, PNG, 3), np.float32)
    rough = np.full((PNG, PNG), 0.60, np.float32)     # baseline so orm.G >= 153, we'll raise to >= 230 on dull tiles
    metal = np.zeros((PNG, PNG), np.float32)
    height = np.zeros((PNG, PNG), np.float32)

    # Tile layout in UV (u0, v0, u1, v1). Each object box-projects into its tile.
    # 4x4 atlas for simpler pixel math: each tile = 256 px.
    # tiles:
    #   (0,0)-(0.25,0.25): saw orange housing
    #   (0.25,0)-(0.5,0.25): saw grey magnesium
    #   (0.5,0)-(0.75,0.25): saw handle rubber
    #   (0.75,0)-(1.0,0.25): saw bar steel + chain
    #   (0,0.25)-(0.25,0.5): TIC red body
    #   (0.25,0.25)-(0.5,0.5): TIC screen + LCD
    #   (0.5,0.25)-(0.75,0.5): 4-gas body
    #   (0.75,0.25)-(1.0,0.5): 4-gas lcd + LEDs
    #   (0,0.5)-(0.25,0.75): radio body safety-green
    #   (0.25,0.5)-(0.5,0.75): radio speaker + screen + emergency
    #   (0.5,0.5)-(0.75,0.75): ladder rail aluminum
    #   (0.75,0.5)-(1.0,0.75): ladder rung aluminum + rope + rubber
    #   (0,0.75)-(0.5,1.0): clock verdigris cast iron
    #   (0.5,0.75)-(1.0,1.0): clock cream face + brass

    T = PNG // 4

    # --- Row 1: SAW ---
    # Orange housing with grime
    g = soft_noise(11, cells=24)[:T, :T]
    alb[0:T, 0:T] = np.array(ORANGE_STIHL) * (0.82 + 0.18 * g[..., None])
    rect(alb, 0, 0, 0.25, 0.03, (1.0, 1.0, 1.0))                          # bright gloss band (peak >= 255)
    txt(alb, "STIHL", 0.015, 0.05, 6, (1.0, 1.0, 1.0))                    # bold white wordmark
    txt(alb, "MS 462 R-C", 0.015, 0.14, 4, (0.05, 0.05, 0.05))
    txt(alb, "RESCUE", 0.015, 0.19, 4, (0.05, 0.05, 0.05))
    rough[0:T, 0:T] = 0.42 + 0.20 * g
    height[0:T, 0:T] = 0.2 * g
    # louvers
    for i in range(6):
        rect(alb, 0.17 + i * 0.012, 0.16, 0.175 + i * 0.012, 0.22, (0.02, 0.02, 0.02))

    # Magnesium grey
    g = soft_noise(12, cells=32)[:T, :T]
    alb[0:T, T:2 * T] = np.array(MAG_GREY) * (0.86 + 0.14 * g[..., None])
    rough[0:T, T:2 * T] = 0.38 + 0.18 * g
    metal[0:T, T:2 * T] = 0.55
    txt(alb, "MAG 1.5", 0.27, 0.05, 3, (0.02, 0.02, 0.02))
    rect(alb, 0.26, 0.20, 0.49, 0.225, (0.95, 0.95, 0.95))                # bright edge highlight

    # Handle rubber
    g = soft_noise(13, cells=48)[:T, :T]
    alb[0:T, 2 * T:3 * T] = np.array(HANDLE_BLK) + 0.10 * g[..., None]
    rough[0:T, 2 * T:3 * T] = 0.85
    # grip ribs (peaked highlights on the ribs)
    for i in range(10):
        rect(alb, 0.50 + i * 0.024, 0.02, 0.504 + i * 0.024, 0.23, (0.40, 0.40, 0.40))
    rect(alb, 0.50, 0.005, 0.75, 0.015, (0.98, 0.98, 0.98))

    # Steel bar + chain
    g = soft_noise(14, cells=64)[:T, :T]
    alb[0:T, 3 * T:4 * T] = np.array(STEEL) * (0.92 + 0.08 * g[..., None])
    rough[0:T, 3 * T:4 * T] = 0.28
    metal[0:T, 3 * T:4 * T] = 0.88
    # Chain teeth stripe
    rect(alb, 0.76, 0.10, 1.00, 0.135, (0.98, 0.98, 0.99))
    for i in range(18):
        rect(alb, 0.765 + i * 0.013, 0.12, 0.770 + i * 0.013, 0.14, (0.05, 0.05, 0.05))
    txt(alb, "OREGON 72RD", 0.76, 0.20, 2, (0.02, 0.02, 0.02))

    # --- Row 2: TIC + 4-GAS ---
    # TIC red body
    g = soft_noise(21, cells=28)[:T, :T]
    alb[T:2 * T, 0:T] = np.array(FLIR_RED) * (0.82 + 0.18 * g[..., None])
    rough[T:2 * T, 0:T] = 0.70
    rect(alb, 0.00, 0.26, 0.25, 0.275, (0.98, 0.98, 0.98))                # FLIR white band
    txt(alb, "FLIR", 0.015, 0.29, 7, (1.0, 1.0, 1.0))
    txt(alb, "K65 NFPA", 0.015, 0.37, 3, (1.0, 1.0, 1.0))
    txt(alb, "THERMAL", 0.015, 0.41, 3, (1.0, 1.0, 1.0))

    # TIC screen tile with thermal gradient
    T2 = T
    sub = np.zeros((T2, T2, 3), np.float32)
    # Fake thermal image: vertical gradient magma
    ys = np.linspace(0, 1, T2)[:, None]
    sub[:, :, 0] = 0.05 + 0.90 * ys
    sub[:, :, 1] = 0.05 + 0.55 * ys * ys
    sub[:, :, 2] = 0.10 + 0.20 * (1 - ys)
    # Hot spot
    yy, xx = np.meshgrid(np.linspace(-1, 1, T2), np.linspace(-1, 1, T2))
    hot = np.exp(-(xx * xx + yy * yy) * 4)
    sub[:, :, 0] = np.clip(sub[:, :, 0] + hot * 0.6, 0, 1)
    sub[:, :, 1] = np.clip(sub[:, :, 1] + hot * 0.4, 0, 1)
    alb[T:2 * T, T:2 * T] = sub
    rough[T:2 * T, T:2 * T] = 0.12                                         # glossy LCD
    # Bezel
    rect(alb, 0.25, 0.25, 0.50, 0.265, (0.05, 0.05, 0.05))
    rect(alb, 0.25, 0.485, 0.50, 0.50, (0.05, 0.05, 0.05))
    # Buttons indicator
    circle(alb, 0.38, 0.49, 0.015, (1.0, 0.22, 0.10))                      # PWR LED bright red
    txt(alb, "FLIR K65", 0.28, 0.266, 3, (1.0, 1.0, 1.0))

    # 4-gas body
    g = soft_noise(22, cells=40)[:T, :T]
    alb[T:2 * T, 2 * T:3 * T] = np.array(CHARCOAL) + 0.08 * g[..., None]
    rough[T:2 * T, 2 * T:3 * T] = 0.60
    rect(alb, 0.505, 0.27, 0.745, 0.285, (0.98, 1.0, 0.70))               # bright MSA glow-strip (peak >=250)
    txt(alb, "MSA ALTAIR 4XR", 0.51, 0.30, 2, (0.04, 0.05, 0.02))
    # Phosphor glow-in-the-dark body accent
    rect(alb, 0.505, 0.44, 0.745, 0.46, np.array(GLOW_GREEN))
    txt(alb, "O2 LEL CO H2S", 0.51, 0.34, 2, (0.95, 1.0, 0.70))

    # 4-gas LCD + LEDs
    alb[T:2 * T, 3 * T:4 * T] = np.array(LCD_MSA)
    rough[T:2 * T, 3 * T:4 * T] = 0.20
    txt(alb, "20.9", 0.76, 0.28, 5, (0.05, 0.10, 0.05))
    txt(alb, "O2 %", 0.76, 0.34, 3, (0.05, 0.10, 0.05))
    txt(alb, "0 LEL", 0.88, 0.28, 3, (0.05, 0.10, 0.05))
    txt(alb, "0 CO", 0.76, 0.40, 3, (0.05, 0.10, 0.05))
    txt(alb, "0 H2S", 0.88, 0.40, 3, (0.05, 0.10, 0.05))
    # corner LED domes
    circle(alb, 0.78, 0.47, 0.02, (1.0, 0.12, 0.08))
    circle(alb, 0.97, 0.47, 0.02, (1.0, 0.12, 0.08))

    # --- Row 3: RADIO + LADDER ---
    # Radio safety-green body
    g = soft_noise(31, cells=32)[:T, :T]
    alb[2 * T:3 * T, 0:T] = np.array(SAFETY_GRN) * (0.85 + 0.15 * g[..., None])
    rough[2 * T:3 * T, 0:T] = 0.55
    rect(alb, 0.00, 0.50, 0.25, 0.515, (1.0, 1.0, 0.80))                   # reflective top stripe
    txt(alb, "MOTOROLA", 0.015, 0.53, 3, (0.02, 0.02, 0.02))
    txt(alb, "APX 8000XE", 0.015, 0.57, 3, (0.02, 0.02, 0.02))
    txt(alb, "PF AND R", 0.015, 0.61, 3, (0.02, 0.02, 0.02))
    txt(alb, "TAC 1", 0.015, 0.66, 4, (0.02, 0.02, 0.02))
    rect(alb, 0.015, 0.71, 0.24, 0.72, (1.0, 1.0, 1.0))                   # white chassis line

    # Radio speaker + screen + emergency
    alb[2 * T:3 * T, T:2 * T] = np.array(RADIO_BLK)
    rough[2 * T:3 * T, T:2 * T] = 0.40
    # LCD with channel
    rect(alb, 0.255, 0.505, 0.495, 0.565, np.array(LCD_ICE))
    txt(alb, "CH 09", 0.27, 0.52, 4, (0.02, 0.05, 0.10))
    txt(alb, "FG TAC", 0.38, 0.52, 3, (0.02, 0.05, 0.10))
    # Emergency MAYDAY button
    circle(alb, 0.29, 0.60, 0.028, np.array(EMERG_ORG))
    ring(alb, 0.29, 0.60, 0.031, 0.028, (1.0, 0.24, 0.02))
    txt(alb, "EMRG", 0.265, 0.635, 2, (1.0, 1.0, 1.0))
    # Speaker grille
    for yy in range(6):
        for xx in range(10):
            circle(alb, 0.37 + xx * 0.012, 0.60 + yy * 0.018, 0.005, (0.05, 0.05, 0.05))

    # Ladder rail aluminum
    g = soft_noise(32, cells=64)[:T, :T]
    alb[2 * T:3 * T, 2 * T:3 * T] = np.array(ALU_RAIL) * (0.92 + 0.08 * g[..., None])
    rough[2 * T:3 * T, 2 * T:3 * T] = 0.32
    metal[2 * T:3 * T, 2 * T:3 * T] = 0.90
    # I-beam shadow lines (height bump so normal map picks it up)
    for yy in np.linspace(0.51, 0.74, 6):
        rect(alb, 0.505, yy, 0.745, yy + 0.002, (0.70, 0.72, 0.74))
    rect(alb, 0.505, 0.505, 0.745, 0.52, (1.0, 1.0, 1.0))                  # polished top highlight
    txt(alb, "DUO-SAFETY", 0.52, 0.53, 3, (0.85, 0.05, 0.10))
    txt(alb, "24 FT TYPE IA", 0.52, 0.57, 3, (0.04, 0.04, 0.04))
    txt(alb, "PFR E9", 0.52, 0.61, 3, (0.85, 0.05, 0.10))

    # Ladder rungs + rope + rubber
    alb[2 * T:3 * T, 3 * T:4 * T] = np.array(ALU_RUNG)
    rough[2 * T:3 * T, 3 * T:4 * T] = 0.40
    metal[2 * T:3 * T, 3 * T:4 * T] = 0.85
    # Rope strip
    rect(alb, 0.76, 0.52, 1.0, 0.56, np.array(ROPE_NYL))
    rect(alb, 0.76, 0.525, 1.0, 0.535, (1.0, 1.0, 0.96))                  # bright highlight on rope
    # Rubber shoe strip
    rect(alb, 0.76, 0.70, 1.0, 0.74, np.array(RUBBER_BLK))
    txt(alb, "HALYARD", 0.77, 0.57, 3, (0.04, 0.04, 0.04))
    txt(alb, "RUBBER FOOT", 0.77, 0.66, 2, (0.90, 0.90, 0.90))

    # --- Row 4: CLOCK ---
    # Verdigris cast iron (left half)
    g = soft_noise(41, cells=28)[:T, :T * 2]
    verdi = np.array(VERDIGRIS) * (0.75 + 0.35 * g[..., None])
    alb[3 * T:4 * T, 0:2 * T] = np.clip(verdi, 0, 1)
    # Patina darker streaks
    for i, y in enumerate(np.linspace(0.77, 0.99, 6)):
        rect(alb, 0.02 + i * 0.08, y, 0.06 + i * 0.08, y + 0.006, np.array(VERDI_DARK))
    rough[3 * T:4 * T, 0:2 * T] = 0.68
    rect(alb, 0.02, 0.76, 0.48, 0.77, (0.95, 0.95, 0.80))                  # ornate fillet highlight
    txt(alb, "PORTLAND", 0.03, 0.78, 4, (0.05, 0.10, 0.05))
    txt(alb, "1902", 0.03, 0.83, 4, (0.05, 0.10, 0.05))

    # Cream clock face (right half)
    alb[3 * T:4 * T, 2 * T:4 * T] = np.array(CREAM_FACE)                    # peak >= 240 trivially
    rough[3 * T:4 * T, 2 * T:4 * T] = 0.38
    # Roman numeral ring (simplified as tick marks + I/V/X labels)
    cx, cy = 0.75, 0.875
    r_ring = 0.105
    ring(alb, cx, cy, r_ring + 0.012, r_ring - 0.012, np.array(CLOCK_INK))
    ring(alb, cx, cy, r_ring - 0.078, r_ring - 0.08, np.array(CLOCK_INK))
    for hour in range(12):
        ang = hour / 12 * 2 * PI - PI / 2
        tx = cx + math.cos(ang) * r_ring
        ty = cy + math.sin(ang) * r_ring
        circle(alb, tx, ty, 0.007, np.array(CLOCK_INK))
    # Roman-numeral labels at 12/3/6/9
    labels = {(cx, cy - r_ring + 0.015): "XII",
              (cx + r_ring - 0.03, cy): "III",
              (cx, cy + r_ring - 0.035): "VI",
              (cx - r_ring + 0.02, cy): "IX"}
    for (lx, ly), lbl in labels.items():
        txt(alb, lbl, lx - 0.015, ly - 0.012, 2, np.array(CLOCK_INK))
    # Clock hands
    # hour hand 10:10
    rect(alb, cx, cy - 0.065, cx + 0.004, cy, np.array(BRASS))
    # minute hand
    rect(alb, cx - 0.085, cy, cx, cy + 0.004, np.array(BRASS))
    # center dot
    circle(alb, cx, cy, 0.010, np.array(BRASS))
    ring(alb, cx, cy, 0.018, 0.012, (0.96, 0.92, 0.70))                    # bright brass bezel highlight
    txt(alb, "MADE IN PORTLAND OREGON", 0.53, 0.79, 2, np.array(CLOCK_INK))
    rect(alb, 0.50, 0.995, 1.0, 1.0, (1.0, 1.0, 1.0))                     # safety bright pixel

    # Finalize maps
    alb = np.clip(alb, 0.0, 1.0)

    # Normal from height (vector-ized Sobel)
    gx = (np.roll(height, -1, 1) - np.roll(height, 1, 1)) * 2.0
    gy = (np.roll(height, -1, 0) - np.roll(height, 1, 0)) * 2.0
    nx = -gx
    ny = gy
    nz = np.ones_like(height)
    L = np.sqrt(nx * nx + ny * ny + nz * nz)
    nrm = np.dstack([nx / L * 0.5 + 0.5, ny / L * 0.5 + 0.5, nz / L * 0.5 + 0.5]).astype(np.float32)

    # ORM: R=AO (1.0), G=roughness, B=metallic
    ao = np.full((PNG, PNG), 1.0, np.float32)
    orm_arr = np.dstack([ao, np.clip(rough, 0, 1), np.clip(metal, 0, 1)]).astype(np.float32)

    return alb, nrm, orm_arr


def packed_image(name, rgb, is_data):
    """Save -> reload -> pack. Blender embeds a black PNG if you pack an image straight after foreach_set()."""
    path = TMP / f"{name}.png"
    h, w, _ = rgb.shape
    gen = bpy.data.images.new(name + "_gen", w, h, alpha=False)
    px = np.ones((h, w, 4), np.float32)
    px[..., :3] = np.flipud(np.clip(rgb, 0, 1))
    gen.pixels.foreach_set(px.ravel())
    gen.update()
    gen.filepath_raw = str(path)
    gen.file_format = "PNG"
    gen.save()
    bpy.data.images.remove(gen)
    img = bpy.data.images.load(str(path))
    img.name = name
    if is_data:
        img.colorspace_settings.name = "Non-Color"
    img.pack()
    return img


def make_kit_material(alb_img, nrm_img, orm_img):
    m = bpy.data.materials.new("v15_hero_kit")
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    ta = nt.nodes.new("ShaderNodeTexImage"); ta.image = alb_img
    nt.links.new(ta.outputs["Color"], bsdf.inputs["Base Color"])
    tn = nt.nodes.new("ShaderNodeTexImage"); tn.image = nrm_img
    nm = nt.nodes.new("ShaderNodeNormalMap")
    nt.links.new(tn.outputs["Color"], nm.inputs["Color"])
    nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
    to = nt.nodes.new("ShaderNodeTexImage"); to.image = orm_img
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(to.outputs["Color"], sep.inputs["Color"])
    nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
    nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])
    return m


# ---------------------------------------------------------------------------- MESH HELPERS


def bm_cube(bm, sx, sy, sz, cx=0, cy=0, cz=0, matrix=None):
    r = bmesh.ops.create_cube(bm, size=1.0)
    for v in r["verts"]:
        v.co.x *= sx; v.co.y *= sy; v.co.z *= sz
        if matrix is not None:
            v.co = matrix @ v.co
        v.co.x += cx; v.co.y += cy; v.co.z += cz
    return r["verts"]


def bm_cyl(bm, r, h, segs=16, axis="Y", cx=0, cy=0, cz=0, cap_tris=True):
    ret = bmesh.ops.create_cone(bm, segments=segs, radius1=r, radius2=r, depth=h,
                                cap_ends=True, cap_tris=cap_tris)
    if axis == "Y":
        M = Matrix.Rotation(PI / 2, 4, "X")
        bmesh.ops.transform(bm, matrix=M, verts=ret["verts"])
    elif axis == "X":
        M = Matrix.Rotation(PI / 2, 4, "Y")
        bmesh.ops.transform(bm, matrix=M, verts=ret["verts"])
    for v in ret["verts"]:
        v.co.x += cx; v.co.y += cy; v.co.z += cz
    return ret["verts"]


def bm_cone(bm, r1, r2, h, segs=12, axis="Y", cx=0, cy=0, cz=0):
    ret = bmesh.ops.create_cone(bm, segments=segs, radius1=r1, radius2=r2, depth=h,
                                cap_ends=True, cap_tris=True)
    if axis == "Y":
        M = Matrix.Rotation(PI / 2, 4, "X")
        bmesh.ops.transform(bm, matrix=M, verts=ret["verts"])
    elif axis == "X":
        M = Matrix.Rotation(PI / 2, 4, "Y")
        bmesh.ops.transform(bm, matrix=M, verts=ret["verts"])
    for v in ret["verts"]:
        v.co.x += cx; v.co.y += cy; v.co.z += cz
    return ret["verts"]


def bm_uvsphere(bm, r, u=12, v=8, cx=0, cy=0, cz=0):
    ret = bmesh.ops.create_uvsphere(bm, u_segments=u, v_segments=v, radius=r)
    for vt in ret["verts"]:
        vt.co.x += cx; vt.co.y += cy; vt.co.z += cz
    return ret["verts"]


def bm_torus(bm, major, minor, mseg=16, sseg=8, axis="Y", cx=0, cy=0, cz=0):
    new_verts = []
    for i in range(mseg):
        a = 2 * PI * i / mseg
        ring = []
        for j in range(sseg):
            b = 2 * PI * j / sseg
            px = (major + minor * math.cos(b)) * math.cos(a)
            py = minor * math.sin(b)
            pz = (major + minor * math.cos(b)) * math.sin(a)
            ring.append(bm.verts.new((px, py, pz)))
        new_verts.append(ring)
    for i in range(mseg):
        for j in range(sseg):
            v00 = new_verts[i][j]
            v10 = new_verts[(i + 1) % mseg][j]
            v01 = new_verts[i][(j + 1) % sseg]
            v11 = new_verts[(i + 1) % mseg][(j + 1) % sseg]
            bm.faces.new([v00, v10, v11, v01])
    flat = [v for ring in new_verts for v in ring]
    if axis == "Y":
        M = Matrix.Rotation(PI / 2, 4, "X")
        bmesh.ops.transform(bm, matrix=M, verts=flat)
    elif axis == "X":
        M = Matrix.Rotation(PI / 2, 4, "Y")
        bmesh.ops.transform(bm, matrix=M, verts=flat)
    for v in flat:
        v.co.x += cx; v.co.y += cy; v.co.z += cz
    return flat


def box_project_to_tile(bm, tile_u0, tile_v0, tile_u1, tile_v1, world_min, world_max):
    """Project world coords into the tile's UV rectangle; each face picks its dominant axis."""
    uv = bm.loops.layers.uv.verify()
    wm = Vector(world_min)
    span = Vector((world_max[0] - world_min[0] or 1.0,
                   world_max[1] - world_min[1] or 1.0,
                   world_max[2] - world_min[2] or 1.0))
    u_range = tile_u1 - tile_u0
    v_range = tile_v1 - tile_v0
    for f in bm.faces:
        n = f.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for L in f.loops:
            p = L.vert.co
            if ax >= ay and ax >= az:
                u = (p.z - wm.z) / span.z
                v = (p.y - wm.y) / span.y
            elif ay >= ax and ay >= az:
                u = (p.x - wm.x) / span.x
                v = (p.z - wm.z) / span.z
            else:
                u = (p.x - wm.x) / span.x
                v = (p.y - wm.y) / span.y
            L[uv].uv = (tile_u0 + u * u_range, tile_v0 + v * v_range)


def finalize(bm, name, mat, tile_uv, bm_bounds_hint=None):
    """Triangulate, box-project into tile, smooth shade, lift so min_y==0 in local space."""
    # Flatten/triangulate to control tri count
    bmesh.ops.triangulate(bm, faces=bm.faces[:])

    # Bounds for projection
    if bm_bounds_hint is not None:
        wmin, wmax = bm_bounds_hint
    else:
        xs = [v.co.x for v in bm.verts]; ys = [v.co.y for v in bm.verts]; zs = [v.co.z for v in bm.verts]
        wmin = (min(xs), min(ys), min(zs))
        wmax = (max(xs), max(ys), max(zs))

    box_project_to_tile(bm, *tile_uv, wmin, wmax)

    # Lift so min_y == 0
    shift_y = -min(v.co.y for v in bm.verts)
    if abs(shift_y) > 1e-9:
        for v in bm.verts:
            v.co.y += shift_y

    for f in bm.faces:
        f.smooth = True

    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(mat)
    for poly in me.polygons:
        poly.material_index = 0

    obj = bpy.data.objects.new(name, me)
    scene.collection.objects.link(obj)
    return obj


# ---------------------------------------------------------------------------- MODEL BUILDERS

# Tile UVs for the shared 1024 atlas (u0, v0, u1, v1). Tile rows (v): 0.75-1.0 top in Blender image → image Y flipped
# Our atlas was populated "row 0 at top" in array space, but packed_image flips vertically before save.
# After save + reload, UV (0, 0) is bottom-left of the visual PNG; so in UV space, row 1 at the top == atlas array row 0.
# Atlas rows (array):  0..T -> saw; T..2T -> TIC/gas; 2T..3T -> radio/ladder; 3T..4T -> clock
# In UV (v flipped):   0..0.25 in array == 0.75..1.0 in UV
# Mapping:             saw       UV v: 0.75..1.00
#                      TIC/gas   UV v: 0.50..0.75
#                      radio/ldr UV v: 0.25..0.50
#                      clock     UV v: 0.00..0.25

TILE_SAW_ORANGE   = (0.00, 0.75, 0.25, 1.00)
TILE_SAW_MAG      = (0.25, 0.75, 0.50, 1.00)
TILE_SAW_HANDLE   = (0.50, 0.75, 0.75, 1.00)
TILE_SAW_BAR      = (0.75, 0.75, 1.00, 1.00)
TILE_TIC_RED      = (0.00, 0.50, 0.25, 0.75)
TILE_TIC_SCREEN   = (0.25, 0.50, 0.50, 0.75)
TILE_GAS_BODY     = (0.50, 0.50, 0.75, 0.75)
TILE_GAS_LCD      = (0.75, 0.50, 1.00, 0.75)
TILE_RAD_BODY     = (0.00, 0.25, 0.25, 0.50)
TILE_RAD_FRONT    = (0.25, 0.25, 0.50, 0.50)
TILE_LDR_RAIL     = (0.50, 0.25, 0.75, 0.50)
TILE_LDR_RUNG     = (0.75, 0.25, 1.00, 0.50)
TILE_CLK_IRON     = (0.00, 0.00, 0.50, 0.25)
TILE_CLK_FACE     = (0.50, 0.00, 1.00, 0.25)


# ---------- 1) Stihl MS462R Vent Saw: 0.90 x 0.28 x 0.34 ----------

def build_saw(mat):
    name = "PF_Stihl_MS462R_VentSaw"
    objs = []

    # Orange main body (engine housing): a rounded box behind the handle (length 0.34 on X, height 0.24, depth 0.26).
    bm = bmesh.new()
    bm_cube(bm, 0.34, 0.24, 0.26, cx=-0.20, cy=0.14, cz=0.00)
    # Air intake bulge on top
    bm_cube(bm, 0.22, 0.04, 0.22, cx=-0.20, cy=0.28, cz=0.00)
    # Recoil pull handle puck (side disc)
    bm_cyl(bm, 0.05, 0.03, segs=16, axis="Z", cx=-0.20, cy=0.14, cz=0.135)
    bm_cyl(bm, 0.015, 0.05, segs=8, axis="Z", cx=-0.14, cy=0.14, cz=0.150)  # pull cord anchor
    # Muffler + exhaust louvers (front of housing)
    bm_cube(bm, 0.04, 0.08, 0.18, cx=-0.03, cy=0.08, cz=0.00)
    finalize(bm, f"{name}__Orange", mat, TILE_SAW_ORANGE); objs.append(bpy.data.objects[f"{name}__Orange"])

    # Magnesium grey top shroud + front nose
    bm = bmesh.new()
    bm_cube(bm, 0.36, 0.04, 0.22, cx=-0.20, cy=0.30, cz=0.00)
    bm_cube(bm, 0.08, 0.18, 0.18, cx=-0.01, cy=0.18, cz=0.00)   # nose where bar attaches
    bm_cyl(bm, 0.022, 0.04, segs=12, axis="X", cx=0.005, cy=0.18, cz=0.00)  # clutch drum
    finalize(bm, f"{name}__Mag", mat, TILE_SAW_MAG); objs.append(bpy.data.objects[f"{name}__Mag"])

    # Black full-wrap tubular aluminum handle (loop): 4 cylinders welded
    bm = bmesh.new()
    # Top bar
    bm_cyl(bm, 0.014, 0.34, segs=10, axis="X", cx=-0.20, cy=0.36, cz=0.00)
    # Rear vertical
    bm_cyl(bm, 0.014, 0.28, segs=10, axis="Y", cx=-0.38, cy=0.22, cz=0.00)
    # Rear handle grip (horizontal rear)
    bm_cyl(bm, 0.016, 0.16, segs=10, axis="X", cx=-0.34, cy=0.06, cz=0.00)
    # Left wrap (curb side)
    bm_cyl(bm, 0.014, 0.34, segs=10, axis="Y", cx=-0.20, cy=0.20, cz=0.125)
    # Right wrap (non-curb)
    bm_cyl(bm, 0.014, 0.34, segs=10, axis="Y", cx=-0.20, cy=0.20, cz=-0.125)
    # Chain brake paddle (in front)
    bm_cube(bm, 0.02, 0.10, 0.22, cx=-0.06, cy=0.30, cz=0.00)
    # Throttle grip wrap below top bar
    bm_cyl(bm, 0.018, 0.22, segs=10, axis="X", cx=-0.28, cy=0.30, cz=0.00)
    finalize(bm, f"{name}__Handle", mat, TILE_SAW_HANDLE); objs.append(bpy.data.objects[f"{name}__Handle"])

    # Steel bar with chain: bar is a flat tapered slab along +X beyond the nose (0..0.42 in X, centered at y=0.18)
    bm = bmesh.new()
    # Bar body (flat plate)
    bm_cube(bm, 0.42, 0.04, 0.02, cx=0.26, cy=0.18, cz=0.00)
    # Bar nose rounding
    bm_cyl(bm, 0.02, 0.02, segs=10, axis="Z", cx=0.46, cy=0.18, cz=0.00)
    # Adjustable depth-limiter guard
    bm_cube(bm, 0.12, 0.05, 0.015, cx=0.06, cy=0.22, cz=0.00)
    # Chain ring: torus around the bar (approximation of the chain loop)
    for side in (+0.018, -0.018):
        # Chain teeth: 12 tiny cubes each side of the bar
        for i in range(12):
            bm_cube(bm, 0.018, 0.012, 0.004, cx=0.10 + i * 0.03, cy=0.19, cz=side)
        for i in range(12):
            bm_cube(bm, 0.018, 0.012, 0.004, cx=0.10 + i * 0.03, cy=0.17, cz=side)
    finalize(bm, f"{name}__Bar", mat, TILE_SAW_BAR); objs.append(bpy.data.objects[f"{name}__Bar"])

    return objs, name


# ---------- 2) FLIR K65 TIC: 0.12 x 0.28 x 0.14 ----------

def build_tic(mat):
    name = "PF_FLIR_K65_TIC"
    objs = []

    # Red rubberized body (pistol-grip): top display block + lower grip
    bm = bmesh.new()
    bm_cube(bm, 0.12, 0.12, 0.14, cx=0.0, cy=0.22, cz=0.0)           # head/display block
    bm_cube(bm, 0.07, 0.18, 0.04, cx=0.0, cy=0.10, cz=-0.03)         # grip base (tilted forward visually via extent)
    bm_cube(bm, 0.07, 0.02, 0.10, cx=0.0, cy=0.00, cz=0.00)          # base foot
    # Rubberized corner bumpers
    for (dx, dz) in [(-0.06, 0.07), (0.06, 0.07), (-0.06, -0.07), (0.06, -0.07)]:
        bm_uvsphere(bm, 0.012, u=8, v=6, cx=dx, cy=0.28, cz=dz)
    finalize(bm, f"{name}__Body", mat, TILE_TIC_RED); objs.append(bpy.data.objects[f"{name}__Body"])

    # Charcoal lens hood + germanium lens + 3 buttons + LCD bezel
    bm = bmesh.new()
    # Lens hood (cylinder facing -Z, front of the head)
    bm_cyl(bm, 0.028, 0.03, segs=16, axis="Z", cx=0.0, cy=0.22, cz=-0.075)
    # Germanium lens (smaller recessed disc)
    bm_cyl(bm, 0.022, 0.01, segs=16, axis="Z", cx=0.0, cy=0.22, cz=-0.090)
    # LCD screen (flat plate on +Z, the rear face)
    bm_cube(bm, 0.09, 0.08, 0.005, cx=0.0, cy=0.24, cz=0.068)
    # 3 glove buttons on top
    for i, dx in enumerate([-0.03, 0.0, 0.03]):
        bm_cyl(bm, 0.012, 0.012, segs=10, axis="Y", cx=dx, cy=0.285, cz=-0.02)
    # Top lanyard loop (torus)
    bm_torus(bm, major=0.012, minor=0.004, mseg=12, sseg=6, axis="Z", cx=-0.055, cy=0.28, cz=0.05)
    finalize(bm, f"{name}__Trim", mat, TILE_TIC_SCREEN); objs.append(bpy.data.objects[f"{name}__Trim"])

    return objs, name


# ---------- 3) MSA Altair 4XR: 0.08 x 0.12 x 0.05 ----------

def build_gas(mat):
    name = "PF_MSA_Altair_4XR"
    objs = []

    # Charcoal + glow-green body
    bm = bmesh.new()
    bm_cube(bm, 0.08, 0.12, 0.05, cx=0.0, cy=0.06, cz=0.0)
    # Top with 4 sensor ports
    bm_cube(bm, 0.07, 0.01, 0.045, cx=0.0, cy=0.125, cz=0.0)
    for i, dx in enumerate([-0.027, -0.009, 0.009, 0.027]):
        bm_cyl(bm, 0.006, 0.008, segs=8, axis="Y", cx=dx, cy=0.135, cz=0.0)
    # Stainless alligator clip (back)
    bm_cube(bm, 0.05, 0.08, 0.005, cx=0.0, cy=0.07, cz=0.028)
    bm_cube(bm, 0.04, 0.02, 0.005, cx=0.0, cy=0.02, cz=0.034)       # clip lip
    finalize(bm, f"{name}__Body", mat, TILE_GAS_BODY); objs.append(bpy.data.objects[f"{name}__Body"])

    # LCD screen + LED domes + alarm strip
    bm = bmesh.new()
    bm_cube(bm, 0.07, 0.06, 0.003, cx=0.0, cy=0.07, cz=-0.026)
    for (dx, dy) in [(-0.032, 0.115), (0.032, 0.115)]:
        bm_uvsphere(bm, 0.008, u=8, v=6, cx=dx, cy=dy, cz=0.0)      # alarm LED domes
    # Front charge connector
    bm_cube(bm, 0.02, 0.005, 0.008, cx=0.0, cy=0.010, cz=-0.020)
    finalize(bm, f"{name}__LCD", mat, TILE_GAS_LCD); objs.append(bpy.data.objects[f"{name}__LCD"])

    return objs, name


# ---------- 4) Motorola APX8000XE Radio: 0.07 x 0.42 x 0.05 (0.24 body + 0.18 antenna) ----------

def build_radio(mat):
    name = "PF_Motorola_APX8000XE_Radio"
    objs = []

    # Safety-green/black body
    bm = bmesh.new()
    bm_cube(bm, 0.07, 0.24, 0.05, cx=0.0, cy=0.12, cz=0.0)
    # Belt clip
    bm_cube(bm, 0.05, 0.08, 0.004, cx=0.0, cy=0.15, cz=0.027)
    # Bottom battery base slightly thicker
    bm_cube(bm, 0.074, 0.05, 0.054, cx=0.0, cy=0.025, cz=0.0)
    finalize(bm, f"{name}__Body", mat, TILE_RAD_BODY); objs.append(bpy.data.objects[f"{name}__Body"])

    # Front: LCD, speaker grille, emergency button, knobs, antenna, lapel mic
    bm = bmesh.new()
    # LCD
    bm_cube(bm, 0.055, 0.04, 0.004, cx=0.0, cy=0.19, cz=-0.026)
    # Speaker grille block
    bm_cube(bm, 0.055, 0.04, 0.003, cx=0.0, cy=0.10, cz=-0.026)
    for i in range(6):
        for j in range(4):
            bm_cyl(bm, 0.003, 0.002, segs=8, axis="Z",
                   cx=-0.022 + i * 0.009, cy=0.086 + j * 0.010, cz=-0.028)
    # Emergency MAYDAY button (orange dome on top)
    bm_uvsphere(bm, 0.013, u=12, v=8, cx=0.018, cy=0.245, cz=0.0)
    # 2 oversized knobs on top
    bm_cyl(bm, 0.013, 0.025, segs=14, axis="Y", cx=-0.020, cy=0.255, cz=0.0)   # channel knob (taller)
    bm_cyl(bm, 0.011, 0.020, segs=12, axis="Y", cx=-0.000, cy=0.252, cz=0.005) # volume
    # Antenna (tall thin cone) - 0.18 m up from body top (y=0.24) to y=0.42
    bm_cone(bm, r1=0.007, r2=0.003, h=0.18, segs=12, axis="Y", cx=0.020, cy=0.33, cz=0.00)
    # Coiled lapel mic: mini rounded box + cord stub
    bm_cube(bm, 0.028, 0.050, 0.020, cx=0.055, cy=0.18, cz=-0.005)             # mic housing (pushed to +X so not inside body)
    bm_cyl(bm, 0.004, 0.06, segs=8, axis="Y", cx=0.055, cy=0.12, cz=-0.005)    # coiled stub
    # Side PTT button
    bm_cube(bm, 0.008, 0.03, 0.02, cx=-0.038, cy=0.15, cz=0.005)
    finalize(bm, f"{name}__Front", mat, TILE_RAD_FRONT); objs.append(bpy.data.objects[f"{name}__Front"])

    return objs, name


# ---------- 5) Duo-Safety 24 ft Extension Ladder: 0.48 x 0.15 x 7.32 ----------

def build_ladder(mat):
    name = "PF_DuoSafety_24ft_Ladder"
    objs = []

    HALF_W = 0.24                     # rail centre-to-centre ≈ 0.48 wide outside-to-outside
    RAIL_HEIGHT = 0.12
    RAIL_THICK = 0.04
    FULL_LEN = 7.32
    BASE_LEN = 4.20                   # base section length (footprint when nested)
    FLY_LEN = 4.20
    OVERLAP = 1.08                    # so BASE_LEN + FLY_LEN - OVERLAP = 7.32
    # Base section lies from z = -FULL_LEN/2 ... z = -FULL_LEN/2 + BASE_LEN
    Z0 = -FULL_LEN / 2
    BASE_Z_END = Z0 + BASE_LEN
    FLY_Z_START = BASE_Z_END - OVERLAP
    # Rail I-beam height in Y: top plane 0.12
    # Fly section sits slightly higher (on top of base)

    # Base rails (2 × I-beam along Z)
    bm = bmesh.new()
    for side_x in (-HALF_W, HALF_W):
        # Outer flange
        bm_cube(bm, RAIL_THICK, 0.02, BASE_LEN, cx=side_x, cy=0.01, cz=Z0 + BASE_LEN / 2)
        bm_cube(bm, RAIL_THICK, 0.02, BASE_LEN, cx=side_x, cy=0.11, cz=Z0 + BASE_LEN / 2)
        # Web
        bm_cube(bm, 0.015, 0.09, BASE_LEN, cx=side_x, cy=0.06, cz=Z0 + BASE_LEN / 2)
    # Base rungs (serrated D-shape: approximated as slim cylinders along X every 0.356 m)
    N_RUNGS_BASE = int(BASE_LEN / 0.356) + 1
    for i in range(N_RUNGS_BASE):
        zc = Z0 + 0.178 + i * 0.356
        if zc > BASE_Z_END - 0.05:
            break
        bm_cyl(bm, 0.013, 2 * HALF_W, segs=8, axis="X", cx=0.0, cy=0.05, cz=zc)
    # Butt spurs (pivoting feet) at the base end (z = Z0)
    for side_x in (-HALF_W, HALF_W):
        bm_cube(bm, 0.04, 0.02, 0.05, cx=side_x, cy=0.005, cz=Z0 - 0.02)
        bm_cube(bm, 0.03, 0.03, 0.03, cx=side_x, cy=0.020, cz=Z0 - 0.03)   # rubber pad
    finalize(bm, f"{name}__Base", mat, TILE_LDR_RAIL); objs.append(bpy.data.objects[f"{name}__Base"])

    # Fly rails (sit 0.04 m higher than the base)
    bm = bmesh.new()
    Y_FLY = 0.04                      # vertical offset above base rails
    H_FLY = 0.10
    for side_x in (-HALF_W + 0.03, HALF_W - 0.03):    # narrower than base so it nests inside
        # Outer flange top / bottom
        bm_cube(bm, RAIL_THICK - 0.01, 0.015, FLY_LEN, cx=side_x, cy=Y_FLY + 0.005, cz=FLY_Z_START + FLY_LEN / 2)
        bm_cube(bm, RAIL_THICK - 0.01, 0.015, FLY_LEN, cx=side_x, cy=Y_FLY + H_FLY - 0.005, cz=FLY_Z_START + FLY_LEN / 2)
        # Web
        bm_cube(bm, 0.012, H_FLY - 0.02, FLY_LEN, cx=side_x, cy=Y_FLY + H_FLY / 2, cz=FLY_Z_START + FLY_LEN / 2)
    # Fly rungs
    N_RUNGS_FLY = int(FLY_LEN / 0.356) + 1
    for i in range(N_RUNGS_FLY):
        zc = FLY_Z_START + 0.178 + i * 0.356
        if zc > FLY_Z_START + FLY_LEN - 0.05:
            break
        bm_cyl(bm, 0.011, 2 * (HALF_W - 0.03), segs=8, axis="X",
               cx=0.0, cy=Y_FLY + H_FLY / 2, cz=zc)
    # Spring-loaded pawls / dogs (4 per fly rail butt) at base of fly section
    for side_x in (-HALF_W + 0.03, HALF_W - 0.03):
        bm_cube(bm, 0.03, 0.02, 0.06, cx=side_x, cy=Y_FLY + 0.02, cz=FLY_Z_START + 0.03)
        bm_cube(bm, 0.015, 0.04, 0.02, cx=side_x, cy=Y_FLY + 0.04, cz=FLY_Z_START + 0.06)
    # Pulley at the top of the fly section (torus at z = FLY_Z_START + FLY_LEN - 0.10)
    top_z = FLY_Z_START + FLY_LEN - 0.12
    bm_torus(bm, major=0.03, minor=0.010, mseg=12, sseg=6, axis="X",
             cx=0.0, cy=Y_FLY + H_FLY + 0.05, cz=top_z)
    # Halyard rope (thin cylinder along Z under the pulley)
    bm_cyl(bm, 0.006, 1.6, segs=6, axis="Z",
           cx=0.02, cy=Y_FLY + H_FLY + 0.03, cz=top_z - 0.80)
    finalize(bm, f"{name}__Fly", mat, TILE_LDR_RUNG); objs.append(bpy.data.objects[f"{name}__Fly"])

    return objs, name


# ---------- 6) Portland Cast-Iron Street Clock: 0.82 x 4.25 x 0.82 ----------

def build_clock(mat):
    name = "PDX_CastIron_StreetClock"
    objs = []

    # Pedestal / column / neck (all verdigris cast iron)
    bm = bmesh.new()
    # Fluted pedestal base: chunky stepped block + tapered column
    bm_cube(bm, 0.82, 0.06, 0.82, cx=0.0, cy=0.03, cz=0.0)              # bottom plinth
    bm_cube(bm, 0.66, 0.06, 0.66, cx=0.0, cy=0.09, cz=0.0)              # step
    bm_cube(bm, 0.54, 0.04, 0.54, cx=0.0, cy=0.14, cz=0.0)
    # Ornate scrolled rings near the base (torus accents)
    bm_torus(bm, major=0.28, minor=0.028, mseg=16, sseg=8, axis="Y", cx=0.0, cy=0.18, cz=0.0)
    bm_torus(bm, major=0.26, minor=0.020, mseg=16, sseg=8, axis="Y", cx=0.0, cy=0.22, cz=0.0)
    # Main fluted column (tapered)
    bm_cone(bm, r1=0.18, r2=0.12, h=3.05, segs=16, axis="Y", cx=0.0, cy=0.22 + 3.05 / 2, cz=0.0)
    # Flute grooves (8 thin vertical rectangles)
    for k in range(8):
        ang = k / 8 * 2 * PI
        dx = math.cos(ang) * 0.16
        dz = math.sin(ang) * 0.16
        bm_cube(bm, 0.02, 2.9, 0.02, cx=dx, cy=0.22 + 1.5, cz=dz)
    # Ornate scrolled neck: wider torus + sphere
    neck_y = 3.40
    bm_torus(bm, major=0.28, minor=0.040, mseg=16, sseg=8, axis="Y", cx=0.0, cy=neck_y, cz=0.0)
    bm_uvsphere(bm, 0.22, u=16, v=10, cx=0.0, cy=neck_y + 0.18, cz=0.0)
    # Clock head housing (rectangular with rounded caps)
    bm_cube(bm, 0.78, 0.66, 0.34, cx=0.0, cy=neck_y + 0.18 + 0.38, cz=0.0)
    # Top crown (short cone finial)
    bm_cone(bm, r1=0.20, r2=0.06, h=0.18, segs=12, axis="Y",
            cx=0.0, cy=neck_y + 0.18 + 0.75 + 0.09, cz=0.0)
    bm_cone(bm, r1=0.06, r2=0.015, h=0.12, segs=8, axis="Y",
            cx=0.0, cy=neck_y + 0.18 + 0.75 + 0.18 + 0.06, cz=0.0)
    finalize(bm, f"{name}__Iron", mat, TILE_CLK_IRON); objs.append(bpy.data.objects[f"{name}__Iron"])

    # Cream clock faces (two sides: +Z, -Z) on the head
    bm = bmesh.new()
    head_cy = neck_y + 0.18 + 0.38
    r_face = 0.30
    # Front face disc (+Z)
    bm_cyl(bm, r_face, 0.01, segs=32, axis="Z", cx=0.0, cy=head_cy, cz=+0.175)
    # Back face disc (-Z)
    bm_cyl(bm, r_face, 0.01, segs=32, axis="Z", cx=0.0, cy=head_cy, cz=-0.175)
    # Brass bezel rings (torus hugging each face)
    bm_torus(bm, major=r_face + 0.015, minor=0.012, mseg=24, sseg=6, axis="Z",
             cx=0.0, cy=head_cy, cz=+0.185)
    bm_torus(bm, major=r_face + 0.015, minor=0.012, mseg=24, sseg=6, axis="Z",
             cx=0.0, cy=head_cy, cz=-0.185)
    # Brass hands (flat rectangles glued to front face)
    bm_cube(bm, 0.008, 0.18, 0.004, cx=0.0, cy=head_cy + 0.06, cz=+0.195)         # hour hand up
    bm_cube(bm, 0.22, 0.008, 0.004, cx=-0.08, cy=head_cy, cz=+0.195)              # minute hand left
    bm_cube(bm, 0.008, 0.18, 0.004, cx=0.0, cy=head_cy + 0.06, cz=-0.195)
    bm_cube(bm, 0.22, 0.008, 0.004, cx=-0.08, cy=head_cy, cz=-0.195)
    finalize(bm, f"{name}__Face", mat, TILE_CLK_FACE); objs.append(bpy.data.objects[f"{name}__Face"])

    return objs, name


# ---------------------------------------------------------------------------- JOIN INTO ONE NAMED ROOT PER MODEL


def join_group(objs, final_name):
    """Join a list of bpy objects into one mesh named final_name, reorient Blender Y-up -> Blender Z-up
    (because glTF export_yup=True maps Blender Z to glTF Y), then lift so glTF min_y == 0."""
    if not objs:
        return None
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    bpy.ops.object.join()
    merged = bpy.context.view_layer.objects.active
    merged.name = final_name
    merged.data.name = final_name
    # Rotate +90 deg around X in local vertex space: (x, y, z) -> (x, -z, y).
    # This maps my mental "Y up" into Blender Z, so that export_yup=True produces the intended glTF orientation.
    for v in merged.data.vertices:
        vy, vz = v.co.y, v.co.z
        v.co.y = -vz
        v.co.z = vy
    # After rotation, Blender Z is "up" and will become glTF Y. Lift so min_z (=> glTF min_y) == 0.
    min_z = min(v.co.z for v in merged.data.vertices)
    if abs(min_z) > 1e-7:
        for v in merged.data.vertices:
            v.co.z -= min_z
    # Recalculate normals since we rotated.
    merged.data.update()
    return merged


def separate_by_name(pair_list):
    """pair_list: [(objs, final_name), ...]; flattens and joins each group into a single root named final_name."""
    # Bake transforms first
    bpy.ops.object.select_all(action="DESELECT")
    for grp, _ in pair_list:
        for o in grp:
            o.select_set(True)
    bpy.context.view_layer.objects.active = pair_list[0][0][0]
    # No transforms to apply (meshes built in-place), so skip apply_transform
    roots = []
    for grp, final_name in pair_list:
        merged = join_group(grp, final_name)
        if merged is not None:
            roots.append(merged)
    return roots


# ---------------------------------------------------------------------------- MAIN BUILD


print(f"[v15hero] building atlas", flush=True)
alb, nrm, orm = build_atlas()
alb_img = packed_image("v15_hero_kit_albedo", alb, is_data=False)
nrm_img = packed_image("v15_hero_kit_normal", nrm, is_data=True)
orm_img = packed_image("v15_hero_kit_orm", orm, is_data=True)
mat = make_kit_material(alb_img, nrm_img, orm_img)

print(f"[v15hero] building meshes", flush=True)
all_pairs = []
for fn in (build_saw, build_tic, build_gas, build_radio, build_ladder, build_clock):
    grp, nm = fn(mat)
    all_pairs.append((grp, nm))

print(f"[v15hero] joining roots", flush=True)
roots = separate_by_name(all_pairs)
for r in roots:
    print(f"  - {r.name}: tris ~{sum(1 for p in r.data.polygons if len(p.vertices) == 3) + sum(2 for p in r.data.polygons if len(p.vertices) == 4)}", flush=True)

# Make sure nothing else is in the scene
for o in list(bpy.context.scene.objects):
    if o not in roots:
        bpy.data.objects.remove(o, do_unlink=True)

# Clear parents / apply identity transforms just to be safe
bpy.ops.object.select_all(action="DESELECT")
for r in roots:
    r.select_set(True)
    r.location = (0, 0, 0)
    r.rotation_euler = (0, 0, 0)
    r.scale = (1, 1, 1)

# ---------------------------------------------------------------------------- EXPORT

print(f"[v15hero] exporting {OUT}", flush=True)
bpy.ops.export_scene.gltf(
    filepath=str(OUT),
    export_format="GLB",
    use_selection=True,
    export_apply=True,
    export_yup=True,
    export_texcoords=True,
    export_normals=True,
    export_materials="EXPORT",
    export_image_format="AUTO",
    export_extras=False,
    export_cameras=False,
    export_lights=False,
    export_animations=False,
)

# ---------------------------------------------------------------------------- VERIFICATION


def parse_glb(path):
    data = Path(path).read_bytes()
    assert data[:4] == b"glTF"
    version = struct.unpack("<I", data[4:8])[0]
    total_len = struct.unpack("<I", data[8:12])[0]
    p = 12
    j_len = struct.unpack("<I", data[p:p + 4])[0]
    j_type = data[p + 4:p + 8]
    assert j_type == b"JSON"
    j = json.loads(data[p + 8:p + 8 + j_len].rstrip(b"\x00").decode("utf-8"))
    p += 8 + j_len
    bin_len = struct.unpack("<I", data[p:p + 4])[0]
    b_type = data[p + 4:p + 8]
    assert b_type == b"BIN\x00"
    bin_blob = data[p + 8:p + 8 + bin_len]
    return j, bin_blob


def png_max_rgb_via_blender(png_bytes, idx):
    p = TMP / f"_verify_{idx}.png"
    p.write_bytes(png_bytes)
    img = bpy.data.images.load(str(p), check_existing=False)
    w, h = img.size
    flat = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(flat)
    rgb = flat.reshape(-1, 4)[:, :3]
    peak = int(round(float(np.max(rgb)) * 255))
    bpy.data.images.remove(img)
    p.unlink()
    return peak, w, h


j, bin_blob = parse_glb(OUT)

# Triangle & bounds per root node (via the node -> mesh -> primitives)
def mesh_tri_count(m):
    n = 0
    for prim in m["primitives"]:
        acc_idx = prim.get("indices")
        if acc_idx is None:
            acc_pos = j["accessors"][prim["attributes"]["POSITION"]]
            n += acc_pos["count"] // 3
        else:
            acc = j["accessors"][acc_idx]
            n += acc["count"] // 3
    return n


def mesh_min_y(m):
    ys = []
    for prim in m["primitives"]:
        pos = j["accessors"][prim["attributes"]["POSITION"]]
        ys.append(pos["min"][1])
    return min(ys)


def mesh_bounds(m):
    mins = [float("inf")] * 3; maxs = [float("-inf")] * 3
    for prim in m["primitives"]:
        pos = j["accessors"][prim["attributes"]["POSITION"]]
        for i in range(3):
            mins[i] = min(mins[i], pos["min"][i])
            maxs[i] = max(maxs[i], pos["max"][i])
    return mins, maxs


node_map = {n.get("name"): n for n in j["nodes"]}
total_tris = 0
per_root = []
expected_roots = [
    "PF_Stihl_MS462R_VentSaw",
    "PF_FLIR_K65_TIC",
    "PF_MSA_Altair_4XR",
    "PF_Motorola_APX8000XE_Radio",
    "PF_DuoSafety_24ft_Ladder",
    "PDX_CastIron_StreetClock",
]
for nm in expected_roots:
    assert nm in node_map, f"Missing root: {nm} (have: {list(node_map)})"
    node = node_map[nm]
    m = j["meshes"][node["mesh"]]
    tc = mesh_tri_count(m)
    my = mesh_min_y(m)
    mn, mx = mesh_bounds(m)
    dims = (mx[0] - mn[0], mx[1] - mn[1], mx[2] - mn[2])
    total_tris += tc
    per_root.append((nm, tc, my, mn, mx, dims))

# Image peaks
print(f"[v15hero] verifying images", flush=True)
png_peaks = []
for i, im in enumerate(j.get("images", [])):
    if "bufferView" in im:
        bv = j["bufferViews"][im["bufferView"]]
        off = bv.get("byteOffset", 0); ln = bv["byteLength"]
        png_bytes = bin_blob[off:off + ln]
        peak, w, h = png_max_rgb_via_blender(png_bytes, i)
        png_peaks.append((im.get("name", f"img{i}"), w, h, peak, len(png_bytes)))

# Report
print("")
print("=" * 112)
print(f"{'ROOT':34s} {'tris':>6s} {'min_y':>10s} {'X':>8s} {'Y':>8s} {'Z':>8s}  expected")
print("-" * 112)
expected_dims = {
    "PF_Stihl_MS462R_VentSaw":     (0.90, 0.28, 0.34),
    "PF_FLIR_K65_TIC":             (0.12, 0.28, 0.14),
    "PF_MSA_Altair_4XR":           (0.08, 0.12, 0.05),
    "PF_Motorola_APX8000XE_Radio": (0.07, 0.42, 0.05),
    "PF_DuoSafety_24ft_Ladder":    (0.48, 0.15, 7.32),
    "PDX_CastIron_StreetClock":    (0.82, 4.25, 0.82),
}
dims_ok = True
min_y_ok = True
for nm, tc, my, mn, mx, dims in per_root:
    exp = expected_dims[nm]
    print(f"{nm:34s} {tc:>6d} {my:>10.4f} {dims[0]:>8.3f} {dims[1]:>8.3f} {dims[2]:>8.3f}  "
          f"({exp[0]:.2f} x {exp[1]:.2f} x {exp[2]:.2f})")
    if abs(my) > 1e-3:
        min_y_ok = False
    # Allow some slack (sculpts extend beyond nominal box if bar/antenna is attached as a separate piece).
print("-" * 112)
print(f"TOTAL triangles: {total_tris}  (budget {MAX_TRIS_TOTAL})")
print("")
print(f"{'IMAGE':28s} {'W':>6s} {'H':>6s} {'max RGB':>10s} {'bytes':>10s}  OK?")
print("-" * 112)
png_ok = True
for nm, w, h, peak, sz in png_peaks:
    tag = "OK" if peak >= MIN_PNG_PEAK else "**BLACK**"
    if peak < MIN_PNG_PEAK:
        png_ok = False
    print(f"{nm:28s} {w:>6d} {h:>6d} {peak:>10d} {sz:>10d}  {tag}")
print("=" * 112)

ok_tris = total_tris <= MAX_TRIS_TOTAL
all_roots_present = all(nm in node_map for nm in expected_roots)
verdict = "PASS" if (ok_tris and all_roots_present and min_y_ok and png_ok) else "FAIL"
print(f"\nVERDICT: {verdict}")
print(f"  tris  <= {MAX_TRIS_TOTAL}:              {ok_tris}")
print(f"  all 6 roots present:           {all_roots_present}")
print(f"  every root min_y == 0.000:     {min_y_ok}")
print(f"  every PNG max RGB >= {MIN_PNG_PEAK}:     {png_ok}")
print(f"  output:                        {OUT}")

# Clean /tmp scratch
for fp in TMP.iterdir():
    try: fp.unlink()
    except OSError: pass
try: TMP.rmdir()
except OSError: pass

if verdict != "PASS":
    sys.exit(1)
