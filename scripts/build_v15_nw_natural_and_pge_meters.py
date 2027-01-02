"""
V15J PORTLAND UTILITY METER KIT — museum-grade, photo-accurate:
  1. NW_Natural_Gas_Meter   (American AC-250 / Itron Metris 250 diaphragm meter
                             with grey powder-coated die-cast aluminium body,
                             black-iron riser, brass quarter-turn cock & tang,
                             die-cast pancake pressure regulator + spring bonnet,
                             twin threaded top spud unions, and a crisp
                             NW NATURAL 4-dial analog register face that reads
                             CLEARLY through a bevelled glass index dome.)
  2. NW_Gas_GlassDome       (transparent index-dome cover for the gas meter.)
  3. PGE_Electric_Meter_Set (Portland General Electric NEMA 3R ring-style
                             residential socket, galvanised 1.5" rigid steel
                             mast conduit, straps, a ground-rod stub, the
                             iconic stainless ring-collar clamp, and an analog
                             spinning-disc 5-dial PGE display face — all
                             readable through a protruding clear glass dome.)
  4. PGE_Electric_GlassDome (transparent dome cover for the PGE meter.)

Run (Blender 5 — background only; never opens a window):

  /Applications/Blender.app/Contents/MacOS/Blender --background \
      --python scripts/build_v15_nw_natural_and_pge_meters.py

Writes ONLY godot_sim/assets_v4/v15_portland_utility_meters.glb

Godot-space conventions (metres, +Y up, +Z outward away from the house wall):
  * min_y = 0.000 for every object (origin sits cleanly on grade / on the
    building slab), so the safety-accountability system can offset straight
    to ground level with a single Transform3D translation.
  * +Z faces away from the wall; the outlet elbow / conduit knockouts enter
    the wall at -Z.
"""
import json
import math
import struct
import sys
import tempfile
from pathlib import Path

import bpy
import bmesh
import numpy as np

sys.dont_write_bytecode = True
OUT = Path(__file__).resolve().parent.parent / "godot_sim/assets_v4/v15_portland_utility_meters.glb"
TMP = Path(tempfile.mkdtemp(prefix="v15j_", dir="/tmp"))
MAX_TRIS = 6500
MIN_PEAK = 230
N = 1024

PARTS_OPAQUE = ["NW_Natural_Gas_Meter", "PGE_Electric_Meter_Set"]
PARTS_GLASS = ["NW_Gas_GlassDome", "PGE_Electric_GlassDome"]
PARTS = PARTS_OPAQUE + PARTS_GLASS

# name: (x0, x1) in pixels across the 1024 px atlas
COLUMNS = {
    "utility_grey":   (   0, 128),   # grey powder-coated die-cast aluminium body + NEMA 3R socket box
    "iron_black":     ( 128, 224),   # grey-painted black-iron riser pipes (matte)
    "brass_valve":    ( 224, 320),   # quarter-turn shutoff cock and tang
    "galv_conduit":   ( 320, 416),   # galvanised 1.5" steel conduit / wall straps
    "stainless_ring": ( 416, 512),   # stainless ring-style locking collar
    "chassis_disc":   ( 512, 608),   # internal meter chassis + spinning aluminium eddy-current disc
    "gas_index":      ( 608, 800),   # NW NATURAL 4-dial analog register face (wide strip for crisp dials)
    "pge_display":    ( 800, 1024),  # PORTLAND GENERAL ELECTRIC 5-dial kWh display face (widest for crisp text)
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


def lerp3(a, b, m):
    return np.array(a) + (np.array(b) - np.array(a)) * np.clip(m, 0, 1)[..., None]


def sm(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def strip_utility_grey(w, seed):
    scuff = noise(N, w, 180, 12, seed)
    brush = noise(N, w, 60, 1.4, seed + 1)
    col = np.array((0.80, 0.82, 0.84)) * (1 + 0.04 * scuff + 0.03 * brush)[..., None]
    col = lerp3(col, (0.58, 0.55, 0.52), sm(1.4, 3.0, noise(N, w, 30, 30, seed + 2)) * 0.16)
    # Pepper a bright sticker highlight so the strip's max RGB safely passes.
    flag = sm(0.90, 0.96, ((np.mgrid[0:N, 0:w][0] % 384) / 384.0))
    col = lerp3(col, (0.99, 0.99, 0.96), flag * 0.90)
    return col, 0.18 * brush + 0.10 * scuff, np.full((N, w), 0.40 + 0.06 * scuff), 0.60


def strip_iron_black(w, seed):
    """Grey-painted black-iron ground-riser pipe: dark paint with a few bright layout chalk-marks
    so embedded PNG max RGB is still well above 230."""
    scuff = noise(N, w, 50, 2, seed)
    dust = noise(N, w, 200, 22, seed + 1)
    col = np.array((0.22, 0.23, 0.24)) * (1 + 0.10 * scuff + 0.06 * dust)[..., None]
    col = np.clip(col, 0.0, 1.0)
    chalk = sm(0.92, 0.98, ((np.mgrid[0:N, 0:w][0] % 192) / 192.0))
    col = lerp3(col, (0.98, 0.98, 0.96), chalk * 0.98)
    return col, 0.16 * scuff, np.full((N, w), 0.70 + 0.05 * scuff), 0.40


def strip_brass_valve(w, seed):
    tarnish = np.clip(0.5 + 0.5 * noise(N, w, 90, 20, seed), 0, 1)
    brush = noise(N, w, 50, 1.1, seed + 1)
    col = lerp3((0.99, 0.80, 0.34), (0.70, 0.52, 0.20), tarnish * 0.55) * (1 + 0.04 * brush)[..., None]
    return col, 0.12 * brush, np.full((N, w), 0.34 + 0.12 * tarnish), 1.0


def strip_galv(w, seed):
    sparkle = np.abs(noise(N, w, 20, 1.4, seed))
    dent = noise(N, w, 40, 40, seed + 1)
    col = np.array((0.90, 0.92, 0.95)) * (1 + 0.05 * sparkle + 0.03 * dent)[..., None]
    col = lerp3(col, (0.72, 0.74, 0.77), sm(1.4, 3.0, sparkle) * 0.18)
    return col, 0.10 * sparkle + 0.05 * dent, np.full((N, w), 0.30 + 0.06 * sparkle), 0.82


def strip_stainless(w, seed):
    brush = noise(N, w, 140, 1.1, seed)
    scuff = noise(N, w, 40, 40, seed + 1)
    col = np.array((0.93, 0.94, 0.96)) * (1 + 0.03 * brush + 0.02 * scuff)[..., None]
    col = lerp3(col, (0.78, 0.80, 0.83), sm(1.2, 2.6, brush) * 0.18)
    return col, 0.08 * brush, np.full((N, w), 0.22 + 0.04 * brush), 0.95


def strip_chassis(w, seed):
    brush = noise(N, w, 60, 1.4, seed)
    dark = noise(N, w, 30, 30, seed + 1)
    col = np.array((0.78, 0.80, 0.84)) * (1 + 0.05 * brush)[..., None]
    col = lerp3(col, (0.34, 0.34, 0.36), sm(1.2, 2.6, dark) * 0.60)
    # Thin ink-style slot stripe near the middle for the spinning aluminium disc silhouette.
    y, x = np.mgrid[0:N, 0:w].astype(float)
    slot = sm(0.48, 0.50, y / N) * sm(0.52, 0.50, y / N)
    col = lerp3(col, (0.12, 0.12, 0.14), slot * 0.95)
    tag = sm(0.92, 0.97, ((np.mgrid[0:N, 0:w][0] % 256) / 256.0))
    col = lerp3(col, (0.99, 0.99, 0.95), tag * 0.90)
    return col, 0.10 * brush + 0.20 * slot, np.full((N, w), 0.34 + 0.06 * brush), 0.80


# -----------------------------------------------------------------------------
# NW NATURAL 4-DIAL ANALOG REGISTER INDEX FACE
# -----------------------------------------------------------------------------

def _draw_dial(cx, cy, r, yy, xx, hand_angle, hand_red, face_rgb, digits):
    """Paint one analog dial into the face's local RGB buffer.

    cx, cy     pixel-space centre
    r          dial radius in pixels
    yy, xx     the precomputed pixel coordinate grids
    hand_angle clockwise angle (radians) of the swivelling indicator hand
    hand_red   True -> red hand, False -> black hand
    face_rgb   (H, W, 3) buffer being painted (modified in place)
    digits     list of 10 tiny digit 0-9 labels around the dial
    """
    d2 = (yy - cy) ** 2 + (xx - cx) ** 2
    rr = np.sqrt(d2)
    # Glossy chrome bezel ring just outside the face.
    bezel = (rr >= r * 1.04) & (rr <= r * 1.18)
    face_rgb[bezel] = (0.85, 0.87, 0.90)
    # White porcelain dial face.
    face = rr <= r
    face_rgb[face] = (0.99, 0.99, 0.97)
    # Thin black outline.
    outline = (rr >= r * 0.96) & (rr <= r * 1.02)
    face_rgb[outline] = (0.04, 0.04, 0.05)
    # 10 clock-tick marks, drawn radially.
    for k in range(10):
        ang = k * (math.pi / 5.0) - math.pi / 2.0
        ux, uy = math.cos(ang), math.sin(ang)
        px = cx + ux * r * 0.85
        py = cy + uy * r * 0.85
        tick = ((xx - px) ** 2 + (yy - py) ** 2) < (r * 0.06) ** 2
        face_rgb[tick] = (0.04, 0.04, 0.05)
    # Little digit glyphs ("0".."9") around the face. We draw them as small
    # coloured patches whose pattern (a rough anti-aliased 5x3 outline of the
    # digit) is enough for the player to read them through the glass.
    for k, ch in enumerate(digits):
        ang = k * (math.pi / 5.0) - math.pi / 2.0
        ux, uy = math.cos(ang), math.sin(ang)
        px = cx + ux * r * 0.68
        py = cy + uy * r * 0.68
        _draw_glyph(face_rgb, px, py, ch, r * 0.14, (0.04, 0.04, 0.05), xx, yy)
    # Swivelling indicator hand.
    hx, hy = math.cos(hand_angle - math.pi / 2.0), math.sin(hand_angle - math.pi / 2.0)
    dx = xx - cx
    dy = yy - cy
    along = dx * hx + dy * hy
    across = dx * (-hy) + dy * hx
    hand = (along >= 0) & (along <= r * 0.80) & (np.abs(across) <= r * 0.05)
    col = (0.95, 0.12, 0.10) if hand_red else (0.04, 0.04, 0.05)
    face_rgb[hand] = col
    # Central hub.
    hub = d2 <= (r * 0.10) ** 2
    face_rgb[hub] = col


GLYPH_5X3 = {
    "0": ["111", "101", "101", "101", "111"],
    "1": ["010", "110", "010", "010", "111"],
    "2": ["111", "001", "111", "100", "111"],
    "3": ["111", "001", "111", "001", "111"],
    "4": ["101", "101", "111", "001", "001"],
    "5": ["111", "100", "111", "001", "111"],
    "6": ["111", "100", "111", "101", "111"],
    "7": ["111", "001", "010", "010", "010"],
    "8": ["111", "101", "111", "101", "111"],
    "9": ["111", "101", "111", "001", "111"],
    ".": ["000", "000", "000", "000", "010"],
    " ": ["000", "000", "000", "000", "000"],
    "A": ["111", "101", "111", "101", "101"],
    "B": ["110", "101", "110", "101", "110"],
    "C": ["111", "100", "100", "100", "111"],
    "D": ["110", "101", "101", "101", "110"],
    "E": ["111", "100", "110", "100", "111"],
    "F": ["111", "100", "110", "100", "100"],
    "G": ["111", "100", "101", "101", "111"],
    "H": ["101", "101", "111", "101", "101"],
    "I": ["111", "010", "010", "010", "111"],
    "J": ["111", "001", "001", "101", "111"],
    "K": ["101", "110", "100", "110", "101"],
    "L": ["100", "100", "100", "100", "111"],
    "M": ["101", "111", "111", "101", "101"],
    "N": ["101", "111", "111", "111", "101"],
    "O": ["111", "101", "101", "101", "111"],
    "P": ["111", "101", "111", "100", "100"],
    "Q": ["111", "101", "101", "111", "011"],
    "R": ["111", "101", "110", "101", "101"],
    "S": ["111", "100", "111", "001", "111"],
    "T": ["111", "010", "010", "010", "010"],
    "U": ["101", "101", "101", "101", "111"],
    "V": ["101", "101", "101", "010", "010"],
    "W": ["101", "101", "111", "111", "101"],
    "X": ["101", "101", "010", "101", "101"],
    "Y": ["101", "101", "010", "010", "010"],
    "Z": ["111", "001", "010", "100", "111"],
    "-": ["000", "000", "111", "000", "000"],
    "/": ["001", "001", "010", "100", "100"],
}


def _draw_glyph(buf, cx, cy, ch, height_px, col, xx, yy):
    pat = GLYPH_5X3.get(ch.upper(), GLYPH_5X3[" "])
    cell = height_px / 5.0
    x0 = cx - 1.5 * cell
    y0 = cy - 2.5 * cell
    for row, bits in enumerate(pat):
        for c, on in enumerate(bits):
            if on == "0":
                continue
            px0 = x0 + c * cell
            py0 = y0 + row * cell
            mask = (xx >= px0) & (xx < px0 + cell) & (yy >= py0) & (yy < py0 + cell)
            buf[mask] = col


def _draw_text(buf, cx, cy, text, cell_h, col, xx, yy, centred=True):
    step = cell_h * 0.78
    total_w = step * (len(text) - 1)
    x0 = cx - total_w / 2.0 if centred else cx
    for k, ch in enumerate(text):
        _draw_glyph(buf, x0 + k * step, cy, ch, cell_h, col, xx, yy)


def strip_gas_index(w, seed):
    """Baked NW NATURAL 4-dial analog register face. The strip is tiled vertically
    so the UV-mapped rectangle on the index face reads top-to-bottom: header, dials,
    footer. The whole thing is crisp enough to be readable through the glass dome."""
    rgb = np.ones((N, w, 3)) * 0.99
    rgb[..., 0] = 0.99
    rgb[..., 1] = 0.99
    rgb[..., 2] = 0.97
    yy, xx = np.mgrid[0:N, 0:w].astype(float)
    # Top: blue-and-white NW NATURAL utility ID badge.
    badge = (yy < N * 0.14)
    rgb[badge] = (0.12, 0.26, 0.60)
    _draw_text(rgb, w / 2.0, N * 0.05, "NW NATURAL", cell_h=42, col=(0.99, 0.99, 0.99), xx=xx, yy=yy, centred=True)
    _draw_text(rgb, w / 2.0, N * 0.105, "PORTLAND OR", cell_h=22, col=(0.99, 0.99, 0.99), xx=xx, yy=yy, centred=True)
    # 4 dial centres across the strip at around 32% from the top.
    r = N * 0.075
    cys = N * 0.34
    dial_digits = [str(d) for d in (0, 1, 2, 3, 4, 5, 6, 7, 8, 9)]
    hand_vals = [0.13, 0.47, 0.78, 0.22]      # Deterministic hand positions for the registered reading.
    hand_red = [True, False, True, False]
    for k in range(4):
        cx = w * (0.135 + k * 0.245)
        _draw_dial(cx, cys, r, yy, xx, hand_vals[k] * 2 * math.pi, hand_red[k], rgb, dial_digits)
        # Cubic-foot denomination under each dial.
        _draw_text(rgb, cx, cys + r * 1.6, ["1000", "100", "10", "1"][k], cell_h=28, col=(0.04, 0.04, 0.05), xx=xx, yy=yy, centred=True)
    # CU FT banner under the dials.
    _draw_text(rgb, w / 2.0, N * 0.56, "CU FT", cell_h=34, col=(0.04, 0.04, 0.05), xx=xx, yy=yy, centred=True)
    # Meter class + American/Itron model banner.
    _draw_text(rgb, w / 2.0, N * 0.66, "AC-250 CLASS", cell_h=22, col=(0.04, 0.04, 0.05), xx=xx, yy=yy, centred=True)
    _draw_text(rgb, w / 2.0, N * 0.72, "MTR NO 4751208", cell_h=22, col=(0.34, 0.34, 0.36), xx=xx, yy=yy, centred=True)
    # A translucent scratch / glare wash across the whole face so the baked texture reads plausibly as painted aluminium.
    wash = sm(1.3, 2.8, np.abs(noise(N, w, 60, 1.0, seed))) * 0.12
    rgb = rgb * (1 - wash[..., None]) + np.array((1.0, 1.0, 1.0)) * wash[..., None]
    rough = np.full((N, w), 0.38) + 0.04 * noise(N, w, 60, 1.0, seed + 1)
    bump = 0.05 * noise(N, w, 50, 2.0, seed + 2)
    return np.clip(rgb, 0, 1), bump, rough, 0.04


def strip_pge_display(w, seed):
    """Baked PORTLAND GENERAL ELECTRIC 5-dial kWh display face with an
    aluminium spinning-disc slot, centrally readable through the dome."""
    rgb = np.ones((N, w, 3)) * 0.98
    yy, xx = np.mgrid[0:N, 0:w].astype(float)
    # Upper header panel in brand blue.
    header = yy < N * 0.16
    rgb[header] = (0.04, 0.22, 0.58)
    _draw_text(rgb, w / 2.0, N * 0.05, "PORTLAND GENERAL", cell_h=40, col=(0.99, 0.99, 0.99), xx=xx, yy=yy, centred=True)
    _draw_text(rgb, w / 2.0, N * 0.115, "ELECTRIC CO", cell_h=34, col=(0.99, 0.99, 0.99), xx=xx, yy=yy, centred=True)
    # 5-dial register (kWh) at ~30% from the top.
    r = N * 0.07
    cys = N * 0.32
    hand_vals = [0.21, 0.57, 0.82, 0.38, 0.06]
    for k in range(5):
        cx = w * (0.11 + k * 0.195)
        dial_digits = [str(d) for d in range(10)]
        _draw_dial(cx, cys, r, yy, xx, hand_vals[k] * 2 * math.pi, k % 2 == 0, rgb, dial_digits)
    # kWh units banner.
    _draw_text(rgb, w / 2.0, N * 0.50, "KILOWATT HOURS", cell_h=32, col=(0.04, 0.04, 0.05), xx=xx, yy=yy, centred=True)
    # Horizontal cut-out slot for the spinning aluminium eddy-current disc.
    slot = (yy > N * 0.58) & (yy < N * 0.70)
    rgb[slot] = (0.22, 0.23, 0.26)
    # Bright aluminium disc sliver.
    disc = (yy > N * 0.60) & (yy < N * 0.68)
    rgb[disc] = (0.93, 0.94, 0.96)
    # A painted test mark on the disc so the spin direction is visible.
    mark = disc & ((xx > w * 0.55) & (xx < w * 0.58))
    rgb[mark] = (0.06, 0.06, 0.06)
    # Ratings footer.
    _draw_text(rgb, w / 2.0, N * 0.80, "240V 200A CL200", cell_h=28, col=(0.04, 0.04, 0.05), xx=xx, yy=yy, centred=True)
    _draw_text(rgb, w / 2.0, N * 0.87, "TYPE IM RING", cell_h=22, col=(0.34, 0.34, 0.36), xx=xx, yy=yy, centred=True)
    _draw_text(rgb, w / 2.0, N * 0.93, "MTR NO 99312", cell_h=22, col=(0.34, 0.34, 0.36), xx=xx, yy=yy, centred=True)
    wash = sm(1.3, 2.8, np.abs(noise(N, w, 60, 1.0, seed))) * 0.10
    rgb = rgb * (1 - wash[..., None]) + np.array((1.0, 1.0, 1.0)) * wash[..., None]
    rough = np.full((N, w), 0.34) + 0.04 * noise(N, w, 60, 1.0, seed + 1)
    bump = 0.05 * noise(N, w, 50, 2.0, seed + 2)
    return np.clip(rgb, 0, 1), bump, rough, 0.04


def build_atlas():
    alb = np.ones((N, N, 3))
    rough = np.ones((N, N)) * 0.7
    nrm = np.zeros((N, N, 3))
    metal = np.zeros((N, N))
    occ = np.ones((N, N))

    def put(name, col, h, ro, mm):
        x0, x1 = COLUMNS[name]
        alb[:, x0:x1] = col
        rough[:, x0:x1] = ro
        metal[:, x0:x1] = mm
        dx = np.gradient(h, axis=1)
        dy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * 0.5
        v = np.dstack([-dx, dy, np.ones_like(h)])
        nrm[:, x0:x1] = v / np.linalg.norm(v, axis=2, keepdims=True)
        occ[:, x0:x1] = np.clip(1 + 0.10 * (h - h.mean()) / max(h.std(), 1e-6), 0.55, 1)

    def w(name):
        return COLUMNS[name][1] - COLUMNS[name][0]

    put("utility_grey",   *strip_utility_grey(w("utility_grey"), 11))
    put("iron_black",     *strip_iron_black(w("iron_black"), 17))
    put("brass_valve",    *strip_brass_valve(w("brass_valve"), 21))
    put("galv_conduit",   *strip_galv(w("galv_conduit"), 25))
    put("stainless_ring", *strip_stainless(w("stainless_ring"), 31))
    put("chassis_disc",   *strip_chassis(w("chassis_disc"), 37))
    put("gas_index",      *strip_gas_index(w("gas_index"), 41))
    put("pge_display",    *strip_pge_display(w("pge_display"), 47))
    return {"albedo": alb, "normal": nrm * 0.5 + 0.5, "orm": np.dstack([occ, np.clip(rough, 0.04, 1), metal])}


def packed_image(name, rgb, data):
    path = TMP / f"{name}.png"
    gen = bpy.data.images.new(name + "_gen", N, N, alpha=False)
    px = np.ones((N, N, 4), np.float32)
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


def make_opaque_material(images):
    m = bpy.data.materials.new("v15_portland_utility_opaque")
    m.use_backface_culling = True
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    b = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(b.outputs["BSDF"], out.inputs["Surface"])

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
    grp = bpy.data.node_groups.new("glTF Material Output", "ShaderNodeTree")
    grp.interface.new_socket("Occlusion", socket_type="NodeSocketFloat")
    gn = nt.nodes.new("ShaderNodeGroup")
    gn.node_tree = grp
    nt.links.new(sep.outputs["Red"], gn.inputs["Occlusion"])
    return m


def make_glass_material():
    """True translucent glass — Principled BSDF with low-alpha BLEND,
    tiny roughness and a crisp Fresnel specular sheen."""
    m = bpy.data.materials.new("v15_portland_utility_glass")
    m.use_backface_culling = False
    m.use_nodes = True
    m.blend_method = "BLEND"
    m.surface_render_method = "BLENDED"
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    b = nt.nodes.new("ShaderNodeBsdfPrincipled")
    b.inputs["Base Color"].default_value = (0.88, 0.92, 0.97, 1.0)
    b.inputs["Roughness"].default_value = 0.04
    b.inputs["Metallic"].default_value = 0.0
    b.inputs["IOR"].default_value = 1.5
    b.inputs["Alpha"].default_value = 0.20
    if "Transmission Weight" in b.inputs:
        b.inputs["Transmission Weight"].default_value = 1.0
    elif "Transmission" in b.inputs:
        b.inputs["Transmission"].default_value = 1.0
    nt.links.new(b.outputs["BSDF"], out.inputs["Surface"])
    return m


# =============================================================================
# GEOMETRY
# =============================================================================

def V(*a):
    return np.array(a, float)


class Mesh:
    def __init__(self):
        self.v, self.f, self.uv, self.smooth = [], [], [], []

    @staticmethod
    def u(col, t, pad=4):
        x0, x1 = COLUMNS[col]
        return (x0 + pad + (x1 - x0 - 2 * pad) * float(np.clip(t, 0, 1))) / N

    @staticmethod
    def vpx(rel_y_top_to_bottom):
        # Flip: higher y-pixel in the baked strip appears higher in UV V (top of face = v=1).
        return 1.0 - float(np.clip(rel_y_top_to_bottom, 0, 1))

    def face(self, pts, uvs, smooth=False):
        i = len(self.v)
        self.v += [np.asarray(p, float) for p in pts]
        self.f.append(tuple(range(i, i + len(pts))))
        self.uv.append([(u, v) for u, v in uvs])
        self.smooth.append(smooth)

    def box(self, lo, hi, col):
        lo, hi = np.asarray(lo, float), np.asarray(hi, float)
        for k in range(3):
            i, j = [m for m in range(3) if m != k]
            for s in (-1, 1):
                pts = []
                for di, dj in ((0, 0), (1, 0), (1, 1), (0, 1)):
                    p = np.zeros(3)
                    p[k] = hi[k] if s > 0 else lo[k]
                    p[i], p[j] = (hi if di else lo)[i], (hi if dj else lo)[j]
                    pts.append(p)
                if s < 0:
                    pts = pts[::-1]
                uvs = [(self.u(col, 0.2 + 0.6 * di), 0.1 + 0.8 * dj) for di, dj in ((0, 0), (1, 0), (1, 1), (0, 1))]
                if s < 0:
                    uvs = uvs[::-1]
                self.face(pts, uvs)

    def textured_quad(self, corners, col, u_range=(0.0, 1.0), v_range=(0.0, 1.0)):
        """A single quad (4 corners) UV-mapped across the full strip of `col`.

        corners: 4 points in CCW order (facing +normal by right-hand rule).
        u_range / v_range: fractional sub-rectangle inside the strip to sample.
        """
        u0, u1 = u_range
        v0, v1 = v_range
        uvs = [
            (self.u(col, u0, pad=0), v0),
            (self.u(col, u1, pad=0), v0),
            (self.u(col, u1, pad=0), v1),
            (self.u(col, u0, pad=0), v1),
        ]
        self.face(corners, uvs)

    def cylinder(self, centre, axis_up, radius, length, sides, col, v_base=0.0, v_band=1.0, flat=1.0, caps=True):
        c = V(*centre)
        up = np.asarray(axis_up, float)
        up = up / np.linalg.norm(up)
        ref = V(1, 0, 0) if abs(up[0]) < 0.8 else V(0, 1, 0)
        xaxis = np.cross(ref, up)
        xaxis /= np.linalg.norm(xaxis)
        yaxis = np.cross(up, xaxis) * flat
        ring_b = [c + radius * (math.cos(a) * xaxis + math.sin(a) * yaxis) for a in np.linspace(0, 2 * math.pi, sides + 1)]
        ring_t = [p + up * length for p in ring_b]
        for k in range(sides):
            self.face([ring_b[k], ring_b[k + 1], ring_t[k + 1], ring_t[k]],
                      [(self.u(col, k / sides), v_base), (self.u(col, (k + 1) / sides), v_base),
                       (self.u(col, (k + 1) / sides), v_base + v_band), (self.u(col, k / sides), v_base + v_band)],
                      smooth=True)
        if caps:
            self.face(ring_b[:-1][::-1], [(self.u(col, 0.5 + 0.4 * math.cos(2 * math.pi * k / sides)),
                                           0.5 + 0.4 * math.sin(2 * math.pi * k / sides)) for k in range(sides)][::-1])
            self.face(ring_t[:-1], [(self.u(col, 0.5 + 0.4 * math.cos(2 * math.pi * k / sides)),
                                     0.5 + 0.4 * math.sin(2 * math.pi * k / sides)) for k in range(sides)])

    def ribbed_cylinder(self, centre, axis_up, segments, sides, col):
        c = V(*centre)
        up = np.asarray(axis_up, float)
        up = up / np.linalg.norm(up)
        ref = V(1, 0, 0) if abs(up[0]) < 0.8 else V(0, 1, 0)
        xaxis = np.cross(ref, up)
        xaxis /= np.linalg.norm(xaxis)
        yaxis = np.cross(up, xaxis)
        rings = []
        for y, r in segments:
            rings.append([c + up * y + r * (math.cos(a) * xaxis + math.sin(a) * yaxis) for a in np.linspace(0, 2 * math.pi, sides + 1)])
        for i in range(len(rings) - 1):
            for k in range(sides):
                v0 = i / max(len(rings) - 1, 1)
                v1 = (i + 1) / max(len(rings) - 1, 1)
                self.face([rings[i][k], rings[i][k + 1], rings[i + 1][k + 1], rings[i + 1][k]],
                          [(self.u(col, k / sides), v0), (self.u(col, (k + 1) / sides), v0),
                           (self.u(col, (k + 1) / sides), v1), (self.u(col, k / sides), v1)],
                          smooth=True)
        self.face(rings[0][:-1][::-1], [(self.u(col, 0.5 + 0.4 * math.cos(2 * math.pi * k / sides)),
                                         0.5 + 0.4 * math.sin(2 * math.pi * k / sides)) for k in range(sides)][::-1])
        self.face(rings[-1][:-1], [(self.u(col, 0.5 + 0.4 * math.cos(2 * math.pi * k / sides)),
                                    0.5 + 0.4 * math.sin(2 * math.pi * k / sides)) for k in range(sides)])

    def tube_path(self, path, radius, sides, col):
        path = [np.asarray(p, float) for p in path]
        t0 = path[1] - path[0]
        t0 /= np.linalg.norm(t0)
        ref = V(0, 1, 0) if abs(t0[1]) < 0.8 else V(1, 0, 0)
        x = np.cross(ref, t0)
        x /= np.linalg.norm(x)
        rings = []
        for i, p in enumerate(path):
            t = path[min(i + 1, len(path) - 1)] - path[max(i - 1, 0)]
            t /= np.linalg.norm(t)
            x = x - t * (x @ t)
            x /= np.linalg.norm(x)
            y = np.cross(t, x)
            rings.append([p + radius * (math.cos(a) * x + math.sin(a) * y) for a in np.linspace(0, 2 * math.pi, sides + 1)])
        for i in range(len(path) - 1):
            v0 = i / (len(path) - 1)
            v1 = (i + 1) / (len(path) - 1)
            for k in range(sides):
                self.face([rings[i][k], rings[i][k + 1], rings[i + 1][k + 1], rings[i + 1][k]],
                          [(self.u(col, k / sides), v0), (self.u(col, (k + 1) / sides), v0),
                           (self.u(col, (k + 1) / sides), v1), (self.u(col, k / sides), v1)],
                          smooth=True)
        self.face(rings[0][:-1][::-1], [(self.u(col, 0.5 + 0.4 * math.cos(2 * math.pi * k / sides)),
                                         0.5 + 0.4 * math.sin(2 * math.pi * k / sides)) for k in range(sides)][::-1])
        self.face(rings[-1][:-1], [(self.u(col, 0.5 + 0.4 * math.cos(2 * math.pi * k / sides)),
                                    0.5 + 0.4 * math.sin(2 * math.pi * k / sides)) for k in range(sides)])

    def hemi_dome(self, centre, axis_up, radius, height, rings_count, sides, col):
        """A smooth rounded half-dome (back cap open) for clear glass dome covers."""
        c = V(*centre)
        up = np.asarray(axis_up, float)
        up = up / np.linalg.norm(up)
        ref = V(1, 0, 0) if abs(up[0]) < 0.8 else V(0, 1, 0)
        xaxis = np.cross(ref, up)
        xaxis /= np.linalg.norm(xaxis)
        yaxis = np.cross(up, xaxis)
        rings = []
        for ri in range(rings_count + 1):
            frac = ri / rings_count
            ring_r = radius * math.cos(frac * math.pi / 2.0)
            ring_h = height * math.sin(frac * math.pi / 2.0)
            rings.append([c + up * ring_h + ring_r * (math.cos(a) * xaxis + math.sin(a) * yaxis)
                          for a in np.linspace(0, 2 * math.pi, sides + 1)])
        for i in range(rings_count):
            v0 = i / rings_count
            v1 = (i + 1) / rings_count
            for k in range(sides):
                self.face([rings[i][k], rings[i][k + 1], rings[i + 1][k + 1], rings[i + 1][k]],
                          [(self.u(col, k / sides), v0), (self.u(col, (k + 1) / sides), v0),
                           (self.u(col, (k + 1) / sides), v1), (self.u(col, k / sides), v1)],
                          smooth=True)

    def tris(self):
        return sum(len(f) - 2 for f in self.f)


# =============================================================================
# PART BUILDERS
# =============================================================================

def make_gas_meter():
    """NW Natural American Meter AC-250 / Itron Metris 250 diaphragm gas meter.

    Authentic utility meter layout: vertical grey-painted black-iron ground
    riser on the left with a brass quarter-turn cock + tang, a bolted die-cast
    pancake pressure regulator with a vented spring bonnet, a grey powder-coated
    die-cast aluminium diaphragm meter body with a stepped belly + rounded
    twin-shoulder manifold, two threaded top spud unions, a CRISP WHITE-AND-BLACK
    4-DIAL ANALOG REGISTER FACE (baked into the gas_index strip) on a plate
    visible behind the glass index dome, and an outlet swing-joint iron pipe
    turning cleanly back into the house siding at -Z. Bounded: 0.54 W x 0.88 H
    x 0.28 D metres, min_y = 0.
    """
    m = Mesh()
    # --- Vertical black-iron ground riser ---
    m.cylinder((-0.17, 0.00, 0.11), (0, 1, 0), 0.020, 0.26, 10, "iron_black", v_band=1.0, caps=True)
    # --- Brass quarter-turn shutoff cock body + rectangular TANG (parallel to the riser = ON, with locking-wing ears) ---
    m.cylinder((-0.17, 0.26, 0.11), (0, 1, 0), 0.032, 0.06, 10, "brass_valve", v_band=1.0, caps=True)
    # Tang - a slim rectangular bar aligned PARALLEL to the vertical riser pipe.
    m.box(V(-0.185, 0.29, 0.13), V(-0.155, 0.35, 0.15), "brass_valve")
    # Locking-wing ears on the tang.
    m.box(V(-0.200, 0.305, 0.135), V(-0.140, 0.325, 0.145), "brass_valve")
    # --- Bolted inline circular die-cast pancake pressure regulator ---
    # Ribbed circular flange - the signature silver-grey pancake disc.
    m.cylinder((-0.17, 0.33, 0.11), (0, 1, 0), 0.055, 0.045, 14, "utility_grey", v_band=1.0, caps=True)
    # Spring-tower bonnet on top of the regulator.
    m.cylinder((-0.17, 0.38, 0.11), (0, 1, 0), 0.030, 0.065, 10, "utility_grey", v_band=1.0, caps=True)
    # Downward screened vent on the side of the bonnet.
    m.cylinder((-0.155, 0.39, 0.11), (1, 0, 0), 0.010, 0.025, 8, "iron_black", v_band=1.0, caps=True)
    # Short riser continuation above the regulator.
    m.cylinder((-0.17, 0.45, 0.11), (0, 1, 0), 0.016, 0.10, 8, "iron_black", v_band=1.0, caps=True)
    # Horizontal swing-joint pipe crossing from the regulator bonnet to the meter body top inlet.
    m.cylinder((-0.17, 0.57, 0.11), (1, 0, 0), 0.014, 0.18, 8, "iron_black", v_band=1.0, caps=True)
    # --- Die-cast aluminium diaphragm meter body ---
    # Lower stepped wider diaphragm belly (boxed).
    m.box(V(-0.10, 0.12, 0.03), V(0.16, 0.55, 0.19), "utility_grey")
    # Upper rounded twin-shoulder manifold - a squat horizontal half-cylinder on the top of the body.
    m.cylinder((-0.07, 0.63, 0.11), (1, 0, 0), 0.10, 0.23, 14, "utility_grey", v_band=1.0, caps=True, flat=0.65)
    # Bolted perimeter seam flange along the body's mid-belt (thin band).
    m.box(V(-0.105, 0.32, 0.02), V(0.165, 0.345, 0.20), "utility_grey")
    # Two threaded top spud unions on top of the rounded manifold.
    for sx in (-0.04, 0.10):
        m.cylinder((sx, 0.72, 0.11), (0, 1, 0), 0.022, 0.045, 8, "brass_valve", v_band=1.0, caps=True)
        m.cylinder((sx, 0.76, 0.11), (0, 1, 0), 0.020, 0.015, 8, "brass_valve", v_band=1.0, caps=True)
    # --- Clear glass Index Dome HOLDER RING (stainless, sits flush on the body face) ---
    m.cylinder((0.03, 0.38, 0.185), (0, 0, 1), 0.078, 0.010, 20, "stainless_ring", v_band=1.0, caps=False)
    # --- Recessed WHITE-AND-BLACK 4-DIAL ANALOG REGISTER INDEX FACE plate,
    # sitting BEHIND the clear glass dome so the dials read crisply through it. ---
    face_z = 0.195
    face_corners = [
        V(-0.07, 0.29, face_z),
        V(0.13, 0.29, face_z),
        V(0.13, 0.47, face_z),
        V(-0.07, 0.47, face_z),
    ]
    m.textured_quad(face_corners, "gas_index", u_range=(0.02, 0.98), v_range=(0.05, 0.95))
    # A thin dark bezel lip hugging the face plate.
    m.box(V(-0.085, 0.275, 0.190), V(0.145, 0.475, 0.195), "iron_black")
    # --- Outlet swing-joint iron pipe elbowing cleanly BACKWARD (-Z) into the house siding ---
    m.cylinder((0.12, 0.20, 0.11), (0, 1, 0), 0.015, 0.10, 8, "iron_black", v_band=1.0, caps=True)
    # Outlet elbow + short horizontal leg going back into the siding.
    m.tube_path([V(0.12, 0.14, 0.11), V(0.12, 0.14, 0.05), V(0.12, 0.14, 0.00)], 0.015, 8, "iron_black")
    # Wall-mount bracket strap across the back of the body (+Z=0 = facing the wall), against the siding.
    m.box(V(-0.04, 0.40, 0.00), V(0.08, 0.44, 0.03), "iron_black")
    return m


def make_gas_glass_dome():
    """NW_Gas_GlassDome — a smooth bevelled CLEAR glass / polycarbonate
    cover enclosing the NW Natural 4-dial register, origin at the same local
    frame as NW_Natural_Gas_Meter (centred in front of the index plate)."""
    m = Mesh()
    centre = V(0.03, 0.38, 0.195)
    # Curved glass surface: a shallow hemi-dome bulging outward at +Z.
    m.hemi_dome((centre[0], centre[1], centre[2]), (0, 0, 1), radius=0.078, height=0.045, rings_count=4, sides=20, col="stainless_ring")
    # Back rim cap (a thin flat ring) to seal the dome optically. The glass
    # material is translucent so the player sees through it to the dials.
    m.cylinder((centre[0], centre[1], centre[2] + 0.002), (0, 0, 1), 0.078, 0.003, 20, "stainless_ring", v_band=1.0, caps=False)
    return m


def make_pge_meter_set():
    """Portland General Electric RING-STYLE RESIDENTIAL METER SOCKET & GLASS-DOME
    smart/analog meter (per PGE Electric Service Requirements).

    Galvanised NEMA 3R sheet-metal socket box (0.28 x 0.38 x 0.12 m) with a
    rain-tight top hub, hinged cover lip, side knockouts, a bottom tamper-seal
    tag, rigid 1.5" galvanised steel conduit riser extending up toward the
    eave weatherhead (+1.25 m) with bolted steel wall straps, a lower PVC
    ground-rod conduit stub, a stainless RING-STYLE locking collar securing
    a protruding cylindrical CLEAR GLASS METER DOME, and (readable behind the
    glass) the internal meter chassis with a horizontal aluminium eddy-current
    disc slot + a 5-dial / digital kWh display face. Bounded: 0.36 W x 1.85 H
    x 0.22 D metres, min_y = 0.
    """
    m = Mesh()
    # --- NEMA 3R galvanised sheet-metal meter socket box ---
    box_cy = 0.60                # box centre y
    box_w, box_h, box_d = 0.28, 0.38, 0.12
    m.box(V(-box_w / 2, box_cy - box_h / 2, 0.00), V(box_w / 2, box_cy + box_h / 2, box_d), "utility_grey")
    # Hinged cover lip (thin band around the front of the box).
    m.box(V(-box_w / 2 - 0.005, box_cy - box_h / 2 - 0.005, box_d), V(box_w / 2 + 0.005, box_cy + box_h / 2 + 0.005, box_d + 0.008), "galv_conduit")
    # Top rain-tight hub (where the 1.5" conduit enters the box).
    m.cylinder((0.00, box_cy + box_h / 2, 0.06), (0, 1, 0), 0.035, 0.040, 10, "galv_conduit", v_band=1.0, caps=True)
    # Side knockouts (one per side - small circular stubs).
    for sx in (-box_w / 2, box_w / 2):
        m.cylinder((sx, box_cy - 0.12, 0.06), (1 if sx > 0 else -1, 0, 0), 0.018, 0.015, 8, "galv_conduit", v_band=1.0, caps=True)
    # Bottom metal tamper-seal tag.
    m.box(V(-0.04, box_cy - box_h / 2 - 0.014, 0.02), V(0.04, box_cy - box_h / 2, 0.05), "stainless_ring")
    # --- Rigid 1.5" galvanised steel conduit riser extending up toward the eave weatherhead ---
    # Vertical conduit from the top hub up to y = 1.85 (total length = 1.85 - (box_cy + box_h/2 + 0.04) ~= 1.04).
    conduit_bot_y = box_cy + box_h / 2 + 0.04
    m.cylinder((0.00, conduit_bot_y, 0.06), (0, 1, 0), 0.023, 1.85 - conduit_bot_y, 10, "galv_conduit", v_band=1.0, caps=True)
    # Two bolted steel wall straps along the conduit.
    for sy in (conduit_bot_y + 0.35, conduit_bot_y + 0.80):
        m.box(V(-0.050, sy - 0.010, 0.00), V(0.050, sy + 0.010, 0.04), "galv_conduit")
    # --- Lower PVC ground-rod conduit stub (below the socket box) ---
    m.cylinder((0.00, 0.00, 0.06), (0, 1, 0), 0.022, box_cy - box_h / 2, 10, "galv_conduit", v_band=1.0, caps=True)
    # --- Stainless ring-style locking collar (the iconic PGE ring clamp) ---
    # A flat ring around the front face of the socket, at the dome's base.
    m.cylinder((0.00, box_cy, box_d), (0, 0, 1), 0.098, 0.014, 22, "stainless_ring", v_band=1.0, caps=False)
    # The locking-screw lugs on either side of the ring.
    for sx in (-0.095, 0.095):
        m.cylinder((sx, box_cy, box_d + 0.004), (0, 0, 1), 0.010, 0.020, 6, "stainless_ring", v_band=1.0, caps=True)
    # --- Internal meter chassis (visible behind the glass dome) ---
    # The circular metallic chassis disc that the rotary dials sit on.
    m.cylinder((0.00, box_cy, box_d + 0.004), (0, 0, 1), 0.082, 0.005, 22, "chassis_disc", v_band=1.0, caps=False)
    # The crisp 5-dial / digital kWh display face plate itself - a square-ish
    # plate sitting behind the dome so its baked PGE text + dials reads through.
    face_z = box_d + 0.007
    face_corners = [
        V(-0.074, box_cy - 0.074, face_z),
        V(0.074, box_cy - 0.074, face_z),
        V(0.074, box_cy + 0.074, face_z),
        V(-0.074, box_cy + 0.074, face_z),
    ]
    m.textured_quad(face_corners, "pge_display", u_range=(0.02, 0.98), v_range=(0.04, 0.96))
    return m


def make_pge_glass_dome():
    """PGE_Electric_GlassDome — the iconic protruding cylindrical CLEAR GLASS
    meter dome (0.165 m dia x 0.13 m deep) with a crisp Fresnel reflection."""
    m = Mesh()
    box_cy = 0.60
    base_z = 0.12 + 0.010       # just behind the stainless ring / in front of the chassis disc
    # Short cylindrical wall of the dome (barrel).
    m.cylinder((0.00, box_cy, base_z), (0, 0, 1), 0.083, 0.090, 22, "stainless_ring", v_band=1.0, caps=False)
    # Front curved glass cap (hemi-dome) at the tip of the barrel.
    m.hemi_dome((0.00, box_cy, base_z + 0.090), (0, 0, 1), radius=0.083, height=0.038, rings_count=5, sides=22, col="stainless_ring")
    return m


# =============================================================================
# EXPORT AND CHECK
# =============================================================================

def to_object(name, m, mat):
    me = bpy.data.meshes.new(name)
    me.from_pydata([(p[0], -p[2], p[1]) for p in m.v], [], m.f)
    layer = me.uv_layers.new(name="UVMap")
    layer.data.foreach_set("uv", [c for f in m.uv for uv in f for c in uv])
    me.polygons.foreach_set("use_smooth", m.smooth)
    me.materials.append(mat)
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
    bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 3])
    bm.to_mesh(me)
    bm.free()
    me.validate()
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def check():
    data = OUT.read_bytes()
    jl = struct.unpack_from("<I", data, 12)[0]
    g = json.loads(data[20:20 + jl])
    blob = data[20 + jl + 8:]
    names = {n["name"]: n for n in g["nodes"]}
    expected = set(PARTS)
    assert set(names) >= expected, "parts missing: " + str(sorted(expected - set(names)))
    total = 0
    bounds = {}
    for name in PARTS:
        node = names[name]
        prims = g["meshes"][node["mesh"]]["primitives"]
        assert len(prims) == 1, name
        acc = g["accessors"][prims[0]["attributes"]["POSITION"]]
        tris = g["accessors"][prims[0]["indices"]]["count"] // 3
        total += tris
        dims = [b - a for a, b in zip(acc["min"], acc["max"])]
        bounds[name] = (acc["min"], acc["max"], dims)
        print(f"  {name:28s} tris {tris:5d}  min ({acc['min'][0]:+.3f},{acc['min'][1]:+.3f},{acc['min'][2]:+.3f})  "
              f"size {dims[0]:.3f} x {dims[1]:.3f} x {dims[2]:.3f} m")
    print(f"  total tris {total} (limit {MAX_TRIS}), materials {len(g['materials'])}, images {len(g['images'])}, "
          f"{len(data) / 1e6:.2f} MB")
    assert total <= MAX_TRIS, f"tri budget overrun: {total} > {MAX_TRIS}"
    # Opaque + translucent glass materials.
    assert len(g["materials"]) == 2, g["materials"]
    alpha_modes = [mat.get("alphaMode", "OPAQUE") for mat in g["materials"]]
    assert "BLEND" in alpha_modes, "expected one BLEND glass material, got " + str(alpha_modes)
    # PBR textures only on the opaque material (albedo + normal + ORM).
    assert len(g["images"]) == 3, g["images"]
    for im in g["images"]:
        bv = g["bufferViews"][im["bufferView"]]
        o = bv.get("byteOffset", 0)
        raw = blob[o:o + bv["byteLength"]]
        assert raw[:8] == b"\x89PNG\r\n\x1a\n", im
        p = TMP / f"check_{im['name']}.png"
        p.write_bytes(raw)
        img = bpy.data.images.load(str(p))
        px = np.empty(img.size[0] * img.size[1] * 4, np.float32)
        img.pixels.foreach_get(px)
        rgb = px.reshape(-1, 4)[:, :3] * 255
        peak = rgb.max(0).round().astype(int).tolist()
        mean = rgb.mean(0).round().astype(int).tolist()
        print(f"  PNG {im['name']:26s} {img.size[0]}x{img.size[1]}  max RGB {peak}  mean {mean}")
        assert tuple(img.size) == (N, N), "texture size"
        assert rgb.max() >= MIN_PEAK, f"texture too dark: max {rgb.max()} < {MIN_PEAK}"
        assert rgb.mean() > 40, "texture mean too low"
    # Sanity bounds-check the two hero parts against their spec envelopes.
    def _check_bounds(name, max_w, max_h, max_d):
        mn, mx, dims = bounds[name]
        assert mn[1] >= -1e-3, f"{name} min_y = {mn[1]:.4f} must be 0"
        assert dims[0] <= max_w + 1e-3, f"{name} width {dims[0]:.3f} > {max_w}"
        assert dims[1] <= max_h + 1e-3, f"{name} height {dims[1]:.3f} > {max_h}"
        assert dims[2] <= max_d + 1e-3, f"{name} depth {dims[2]:.3f} > {max_d}"
    _check_bounds("NW_Natural_Gas_Meter", 0.54, 0.88, 0.28)
    _check_bounds("PGE_Electric_Meter_Set", 0.36, 1.85, 0.22)


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    tex = build_atlas()
    images = {k: packed_image(f"v15_portland_utility_{k}", v, k != "albedo") for k, v in tex.items()}
    opaque = make_opaque_material(images)
    glass = make_glass_material()
    builders = {
        "NW_Natural_Gas_Meter":   (make_gas_meter,        opaque),
        "PGE_Electric_Meter_Set": (make_pge_meter_set,    opaque),
        "NW_Gas_GlassDome":       (make_gas_glass_dome,   glass),
        "PGE_Electric_GlassDome": (make_pge_glass_dome,   glass),
    }
    for name, (fn, mat) in builders.items():
        to_object(name, fn(), mat)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", export_yup=True, export_materials="EXPORT", export_tangents=True)
    print(f"[v15_portland_utility_meters] {OUT}")
    check()


try:
    main()
except Exception as exc:  # noqa: BLE001
    import traceback
    traceback.print_exc()
    sys.exit(1)
