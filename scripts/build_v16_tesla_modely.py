"""
V16 TESLA MODEL Y PERFORMANCE (Blender 5.3 + NumPy, Opus 5.6)

One sculpted 2024 Tesla Model Y Performance on the exact 19-node contract that traffic_manager.gd
and vehicle_crash_physics.gd expect:

  godot_sim/assets_v4/v15_car_tesla_modely.glb   (4.750 x 1.921 [2.129 over mirrors] x 1.624 m, wheelbase 2.890)

Run (pure offline, never launch Godot):
  /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 \
      --python scripts/build_v16_tesla_modely.py
      (plus a 1024 x 768 Cycles inspection sheet:  -- --render /tmp/v16_modely_sheet)

Conventions (Godot metres): +X right, +Y up, nose = -Z, car centred on the origin, min_y = 0 at
tire contact. Every node origin is the part's own pivot: Wheel_* at the axle centre, Hood at the
rear cowl edge, Trunk_Tailgate at the roof hinge, Door_* at the front edge of each door.

How the body works (the build_v15k_portland_cars_a.py method, taken one step further): the whole
car is ONE skin. Every station along the car is a single column running rocker - flank - shoulder -
haunch deck - side glass - cant rail - roof centre, and nose and tail are superellipse wraps that
leave the wheel arches tangentially, so there is no slab and no corner anywhere in plan view.
Normals are area-weighted over that whole welded skin before it is cut into panels, so reflections
run unbroken across every shut line. Each panel edge gets a real 2.5 mm gap and a folded flange.
"""
import json
import math
import struct
import sys
import tempfile
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parent.parent
OUT_GLB = ROOT / "godot_sim" / "assets_v4" / "v15_car_tesla_modely.glb"
RENDER = Path(sys.argv[sys.argv.index("--render") + 1]) if "--render" in sys.argv else None
MIN_TRIS, MAX_TRIS, MIN_PEAK = 10000, 13000, 200
N, T = 2048, 512                       # atlas and tile size in pixels
PI = math.pi

WANT = ["Chassis_Body", "Interior_Cabin", "Engine_Bay",
        "Bumper_Front", "Bumper_Rear", "Hood", "Trunk_Tailgate",
        "Door_FL", "Door_FR", "Door_RL", "Door_RR",
        "Windshield",
        "Wheel_FL", "Wheel_FR", "Wheel_RL", "Wheel_RR",
        "Airbag_Driver", "Airbag_Passenger", "Airbag_Curtain"]
WANT_MATS = ["Car_Paint", "Car_Body_Parts", "Car_Glass", "Headlight_Glass", "Taillight_Glass"]
MAY_MATS = ["Car_LED"]

# Opaque atlas: key -> pixel rect (x, y, w, h), y down.
TILE = {"paint": (0, 0, T, T), "trim": (T, 0, T, T), "alloy": (2 * T, 0, T, T), "matte": (3 * T, 0, T, T),
        "tread": (0, T, T, T), "rotor": (T, T, T, T), "seat": (2 * T, T, T, T), "carpet": (3 * T, T, T, T),
        "cast": (0, 2 * T, T, T), "carbon": (T, 2 * T, T, T), "nylon": (2 * T, 2 * T, T, T), "wood": (3 * T, 2 * T, T, T),
        "plate": (0, 3 * T, T, 256), "screen": (0, 3 * T + 256, T, 256),
        "sidewall": (T, 3 * T, 256, 256), "leather": (T + 256, 3 * T, 256, 256),
        "crimson": (T, 3 * T + 256, 256, 256), "hose": (T + 256, 3 * T + 256, 256, 256),
        "red": (2 * T, 3 * T, 256, 256), "amber": (2 * T + 256, 3 * T, 256, 256),
        "lens": (2 * T, 3 * T + 256, 256, 256), "white": (2 * T + 256, 3 * T + 256, 256, 256),
        "drl": (3 * T, 3 * T, 256, 128), "dual": (3 * T, 3 * T + 128, 256, 128), "chrome": (3 * T + 256, 3 * T, 256, 256),
        "black": (3 * T, 3 * T + 256, 256, 256), "blue": (3 * T + 256, 3 * T + 256, 256, 256)}
TILE_M = {"trim": 0.35, "alloy": 0.45, "matte": 0.45, "tread": 0.24, "rotor": 0.30, "seat": 0.45, "carpet": 0.45,
          "cast": 0.40, "carbon": 0.13, "nylon": 0.45, "leather": 0.25, "hose": 0.30}    # others: one tile per 8 m (uniform)
# Glass atlas: key -> rect in fractions of the image, y down. Every pane is one flat, uniform tint: no bands, no wires.
GLASS = {"shield": (0.0, 0.0, 0.5, 0.35), "roof": (0.5, 0.0, 0.5, 0.35), "side": (0.0, 0.35, 0.5, 0.35), "rear": (0.5, 0.35, 0.5, 0.35),
         "head": (0.0, 0.70, 0.5, 0.30), "tail": (0.5, 0.70, 0.5, 0.30)}
TINTS = {"shield": (0.055, 0.070, 0.080, 0.42), "roof": (0.030, 0.036, 0.044, 0.78), "side": (0.045, 0.056, 0.064, 0.56),
         "rear": (0.030, 0.036, 0.044, 0.70), "head": (0.90, 0.93, 0.96, 0.16), "tail": (0.62, 0.012, 0.022, 0.52)}


# =============================================================================
# TEXTURES
# =============================================================================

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
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def mix(img, col, m):
    img += (np.array(col) - img) * np.clip(m, 0, 1)[..., None]


FONT = {"O": "0E11111111110E", "R": "1E11111E141211", "E": "1F10101E10101F", "G": "0E11101713110F", "N": "11191915131311",
        "M": "111B1515111111", "T": "1F040404040404", "P": "1E11111E101010", "L": "1010101010101F", "D": "1E11111111111E",
        "U": "1111111111110E", "A": "0E11111F111111", "V": "1111111111 0A04".replace(" ", ""), "H": "1111111F111111", "F": "1F10101E101010",
        "0": "0E11131519110E", "1": "040C040404040E", "2": "0E11010204081F", "3": "1F02040201110E", "4": "02060A121F0202",
        "5": "1F101E0101110E", "6": "0608101E11110E", "7": "1F010204080808", "8": "0E11110E11110E", "9": "0E11110F01020C"}


def text(img, s, cx, cy, px, col):
    """Centred 5 x 7 bitmap lettering, `px` screen pixels per font pixel."""
    w = len(s) * 6 * px - px
    x0, y0 = int(cx - w / 2), int(cy - 3.5 * px)
    for k, ch in enumerate(s):
        if ch == " ":
            continue
        bits = FONT[ch]
        for r in range(7):
            row = int(bits[r * 2:r * 2 + 2], 16)
            for c in range(5):
                if row >> (4 - c) & 1:
                    img[y0 + r * px:y0 + (r + 1) * px, x0 + (k * 6 + c) * px:x0 + (k * 6 + c + 1) * px] = col


def oregon_plate():
    """The blue-sky, Cascades and Douglas-fir passenger plate: OREGON / EV 5037."""
    yy, xx = grid(256, 512)
    p = np.ones((256, 512, 3)) * (0.86, 0.91, 0.95)
    mix(p, (0.97, 0.93, 0.88), smooth(40, 170, yy))
    ridge = 168 - 34 * np.exp(-((xx - 120) / 46) ** 2) - 26 * np.exp(-((xx - 400) / 60) ** 2) + 5 * np.sin(xx / 17)
    mix(p, (0.66, 0.66, 0.80), smooth(-1, 2, yy - ridge))
    mix(p, (0.52, 0.66, 0.58), smooth(-2, 3, yy - 206 - 6 * np.sin(xx / 40)))
    fir = np.abs(xx - 256) < (yy - 62) * 0.19 * (0.72 + 0.28 * ((yy % 22) / 22))
    mix(p, (0.28, 0.52, 0.38), (fir & (yy > 62) & (yy < 206)) * 0.55)
    text(p, "OREGON", 256, 32, 5, (0.10, 0.16, 0.38))
    text(p, "EV 5037", 256, 132, 10, (0.07, 0.10, 0.27))
    edge = np.minimum(np.minimum(xx, 512 - xx), np.minimum(yy, 256 - yy))
    mix(p, (0.10, 0.16, 0.38), (edge > 5) & (edge < 9))
    for bx in (70, 442):
        for by in (22, 234):
            mix(p, (0.35, 0.36, 0.38), np.hypot(xx - bx, yy - by) < 7)
    return p


def touchscreen():
    """15-inch landscape display: driving view on the left third, Portland map with the Willamette on the right."""
    yy, xx = grid(256, 512)
    s = np.ones((256, 512, 3)) * (0.13, 0.15, 0.18)
    river = 372 + 34 * np.sin(yy / 52) + 0.16 * (yy - 128)
    street = (((xx - 0.10 * yy) % 26) < 2.2) | (((yy + 0.10 * xx) % 24) < 2.2)
    mix(s, (0.24, 0.27, 0.32), street)
    mix(s, (0.17, 0.27, 0.22), np.hypot((xx - 222) / 46, (yy - 74) / 40) < 1)                  # Forest Park
    mix(s, (0.13, 0.33, 0.52), np.abs(xx - river) < 17)
    for y0 in (52, 96, 138, 182):                                                             # the bridges
        mix(s, (0.60, 0.62, 0.66), (np.abs(yy - y0 - 0.06 * (xx - 372)) < 2.6) & (np.abs(xx - river) < 24))
    mix(s, (0.86, 0.62, 0.22), np.abs(xx - river - 42 - 5 * np.sin(yy / 30)) < 3.0)            # I-5
    route = np.where(yy > 138, np.abs(xx - 300) < 3.6, (np.abs(yy - 138 - 0.06 * (xx - 372)) < 3.6) & (xx > 297) & (xx < 462))
    mix(s, (0.16, 0.56, 1.0), route)
    mix(s, (0.96, 0.24, 0.22), np.hypot(xx - 462, yy - 140) < 8)
    left = xx < 166
    mix(s, (0.90, 0.91, 0.93), left)
    lane = np.abs(np.abs(xx - 84) - (14 + 0.28 * (yy - 86))) < 2.0
    mix(s, (0.35, 0.55, 0.92), left & lane & (yy > 92) & (yy < 214))
    mix(s, (0.50, 0.52, 0.56), (np.abs(xx - 84) < 16) & (np.abs(yy - 158) < 27))
    mix(s, (0.16, 0.17, 0.20), (np.abs(xx - 84) < 12) & (np.abs(yy - 154) < 15))
    text(s, "35", 84, 46, 7, (0.10, 0.11, 0.13))
    text(s, "D", 22, 22, 2, (0.10, 0.11, 0.13))
    text(s, "PORTLAND", 262, 22, 2, (0.92, 0.94, 0.97))
    mix(s, (0.045, 0.048, 0.055), yy > 226)
    for k, col in enumerate(((0.92, 0.94, 0.97), (0.20, 0.72, 0.42), (0.95, 0.55, 0.16), (0.90, 0.25, 0.30), (0.30, 0.55, 0.95), (0.92, 0.94, 0.97))):
        mix(s, col, (np.abs(xx - (116 + 56 * k)) < 9) & (np.abs(yy - 241) < 8))
    return s


def opaque_atlas():
    """Albedo, ORM and normal maps for every opaque tile."""
    alb = np.full((N, N, 3), 0.5)
    orm = np.ones((N, N, 3)) * (1.0, 0.5, 0.0)
    nrm = np.ones((N, N, 3)) * (0.5, 0.5, 1.0)
    rng = np.random.default_rng(2027)
    fine, mid, big = noise(T, 190, 11), noise(T, 44, 12), noise(T, 5, 13)
    yy, xx = grid(T, T)
    one = np.ones((T, T, 3))

    def tile(key, rgb, ro, me, h=None):
        x, y, w, hh = TILE[key]
        sl = np.s_[y:y + hh, x:x + w]
        alb[sl] = np.clip(rgb[:hh, :w], 0, 1)
        orm[sl + (1,)] = ro if np.isscalar(ro) else ro[:hh, :w]
        orm[sl + (2,)] = me if np.isscalar(me) else me[:hh, :w]
        if h is not None:
            h = h[:hh, :w]
            gx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * 0.5
            gy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * 0.5
            nn = np.stack([-gx, gy, np.full_like(gx, 1.6)], -1)
            nrm[sl] = nn / np.linalg.norm(nn, axis=-1, keepdims=True) * 0.5 + 0.5

    # Paint: flat neutral near-white with no dirt and no bump, so the runtime tint stays vivid and mirror-smooth.
    tile("paint", one * 0.965, 0.20 + 0.03 * fine, 0.40)
    m = one * 0.070 * (0.90 + 0.24 * fine)[..., None]
    mix(m, (0.045, 0.045, 0.048), smooth(0.60, 0.95, mid) * 0.5)
    tile("matte", m, 0.80, 0.0, fine * 0.55)
    tile("trim", one * 0.060 * (0.92 + 0.18 * fine)[..., None], 0.48, 0.0, fine * 0.30)
    tile("alloy", one * (0.205, 0.208, 0.215) * (0.97 + 0.05 * fine)[..., None], 0.30 + 0.05 * mid, 0.75)    # satin-black turbine alloy
    # Tread: four circumferential grooves and angled sipes. u runs round the tire, v across it.
    groove = np.zeros((T, T), bool)
    for c in (96, 200, 312, 416):
        groove |= np.abs(yy - c) < 13
    sipe = ((xx + np.abs((yy % 104) - 52) * 0.6) % 64) < 9
    cut = np.maximum(groove, sipe)
    tr_ = one * 0.062 * (0.90 + 0.22 * fine)[..., None]
    mix(tr_, (0.016, 0.016, 0.018), cut)
    tile("tread", tr_, 0.90, 0.0, -5.0 * cut + fine * 0.3)
    # Sidewall: v runs bead to shoulder, with rim-protector and lettering ribs.
    y2, x2 = grid(256, 256)
    rib = (np.abs(y2 - 40) < 4) | (np.abs(y2 - 200) < 3) | ((np.abs(y2 - 112) < 20) & ((x2 % 36) < 22) & (x2 < 190))
    sw_ = np.ones((256, 256, 3)) * 0.050
    mix(sw_, (0.085, 0.085, 0.089), rib)
    tile("sidewall", sw_, 0.78, 0.0, rib * 2.2)
    # Rotor: a full ventilated disc face, mapped planar. Swept rings, cross-drilled holes, darker hat.
    dx, dy = (xx - T / 2) / (T / 2), (yy - T / 2) / (T / 2)
    rr, aa = np.hypot(dx, dy), np.arctan2(dy, dx)
    swept = 0.5 + 0.5 * np.sin(rr * 260)
    ro = one * (0.66, 0.665, 0.67) * (0.84 + 0.18 * swept)[..., None]
    hole = np.zeros((T, T), bool)
    for k in range(4):
        rad = 0.56 + 0.11 * k
        q = (aa + k * 0.09 + PI) % (2 * PI / 16) - PI / 16
        hole |= np.hypot(q * rad, rr - rad) < 0.022
    mix(ro, (0.05, 0.05, 0.055), hole)
    mix(ro, (0.20, 0.20, 0.21), smooth(0.50, 0.44, rr))
    tile("rotor", ro, 0.32, 0.88, swept * 0.5 - 3.0 * hole)
    # Ultra-white vegan leather: soft grain, fluted centre panel, twin stitch lines.
    grain = noise(T, 120, 21)
    flute = np.abs((yy % 64) - 32) / 32
    centre = smooth(110, 124, xx) * smooth(402, 388, xx)
    c = one * (0.80, 0.795, 0.780) * (0.95 + 0.06 * grain - 0.13 * centre * smooth(0.84, 1.0, flute))[..., None]
    stitch = (np.minimum(np.abs(xx - 104), np.abs(xx - 408)) < 2.0) & ((yy % 12) < 8)
    mix(c, (0.42, 0.42, 0.43), stitch)
    tile("seat", c, 0.52, 0.0, grain * 0.8 - 3.0 * centre * flute ** 8)
    spk = rng.random((T, T))
    tile("carpet", one * (0.085, 0.087, 0.092) * (0.70 + 0.70 * spk)[..., None], 0.97, 0.0, spk)
    cs = one * (0.46, 0.465, 0.475) * (0.84 + 0.30 * mid + 0.10 * fine)[..., None]
    tile("cast", cs, 0.50, 0.65, fine * 1.2 + mid * 1.2)
    # Carbon fibre: 2 x 2 twill, 16 px tows under gloss clearcoat.
    i, j = (xx // 16).astype(int), (yy // 16).astype(int)
    warp = ((i + j) % 4) < 2
    along = np.where(warp, xx % 16, yy % 16) / 16
    tow = np.sin(PI * along)
    cf = one * (0.085 + 0.155 * np.where(warp, tow, 0.45 * tow))[..., None]
    tile("carbon", cf, 0.14, 0.10, tow * 0.5)
    seam = np.minimum(np.abs(xx - 256), np.abs(yy - 256)) < 3.0
    weave = 0.5 + 0.5 * np.sin(xx * PI / 4) * np.sin(yy * PI / 4)
    tile("nylon", one * (0.93, 0.925, 0.905) * (0.93 + 0.07 * big)[..., None] * (1 - 0.18 * seam)[..., None],
         0.82, 0.0, -2.0 * seam + 0.4 * weave)
    # Open-pore walnut: long grain along u.
    warpv = yy + 16 * noise(T, 4, 31) + 5 * noise(T, 11, 32)
    ring_ = 0.5 + 0.5 * np.sin(warpv * 0.16 + 3.0 * big)
    pore = np.repeat(noise(T, 256, 33)[:, :64], 8, axis=1)
    wd = one * (0.475, 0.335, 0.225)
    mix(wd, (0.315, 0.205, 0.130), ring_ * 0.75)
    mix(wd, (0.215, 0.135, 0.085), smooth(0.66, 0.95, pore) * 0.55)
    tile("wood", wd, 0.58, 0.0, -1.2 * smooth(0.66, 0.95, pore))

    q = np.ones((256, 512, 3))
    tile("plate", oregon_plate(), 0.45, 0.0)
    tile("screen", touchscreen(), 0.08, 0.0)
    dm = q * 0.030
    text(dm, "DUAL MOTOR", 128, 46, 4, (0.88, 0.89, 0.91))
    dm[84:96, 12:244] = (0.80, 0.04, 0.05)                                                     # the Performance underline
    tile("dual", dm, 0.20, 0.30)
    g2 = noise(256, 90, 41)
    tile("leather", np.ones((256, 256, 3)) * 0.085 * (0.90 + 0.20 * g2)[..., None], 0.55, 0.0, g2 * 0.8)
    tile("crimson", one * (0.74, 0.035, 0.045), 0.26, 0.15)
    tile("red", one * (0.86, 0.020, 0.030), 0.12, 0.0)
    tile("amber", one * (0.95, 0.46, 0.04), 0.14, 0.0)
    tile("lens", one * (0.93, 0.955, 0.98), 0.06, 0.20)
    tile("white", one * 0.94, 0.35, 0.0)
    tile("drl", one * (0.95, 0.975, 1.0), 0.10, 0.0)
    tile("chrome", one * (0.86, 0.87, 0.89), 0.12, 0.96)
    tile("black", one * 0.024, 0.12, 0.0)
    tile("hose", one * 0.055, 0.60, 0.0)
    tile("blue", one * (0.10, 0.30, 0.72), 0.35, 0.0)
    return alb, orm, nrm


def glass_atlas():
    """RGBA glass: one clean uniform tint per pane."""
    img = np.zeros((N, N, 4))
    for key, (x, y, w, h) in GLASS.items():
        img[int(y * N):int(round((y + h) * N)), int(x * N):int((x + w) * N)] = TINTS[key]
    return img


def packed_image(name, px4, data, tmp):
    """Save->reload->pack, the only path that embeds non-black PNGs in 5.3."""
    h, w, c = px4.shape
    gen = bpy.data.images.new(name + "_gen", w, h, alpha=c == 4)
    px = np.ones((h, w, 4), np.float32)
    px[..., :c] = np.flipud(np.clip(px4, 0, 1))
    gen.pixels.foreach_set(px.ravel())
    gen.update()
    path = tmp / f"{name}.png"
    gen.filepath_raw, gen.file_format = str(path), "PNG"
    gen.save()
    bpy.data.images.remove(gen)
    img = bpy.data.images.load(str(path))
    img.name = name
    if data:
        img.colorspace_settings.name = "Non-Color"
    img.pack()
    return img


def build_materials(tmp):
    alb, orm, nrm = opaque_atlas()
    img = {
        "alb": packed_image("car_albedo", alb, False, tmp),
        "orm": packed_image("car_orm", orm, True, tmp),
        "nrm": packed_image("car_normal", nrm, True, tmp),
        "glass": packed_image("car_glass", glass_atlas(), False, tmp),
    }
    mats = {}

    def new(name, cull):
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        m.use_backface_culling = cull
        mats[name] = m
        nt = m.node_tree
        return m, nt, next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")

    def tex(nt, key):
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = img[key]
        return t

    def opaque(name):
        _, nt, b = new(name, True)
        ta = tex(nt, "alb")
        nt.links.new(ta.outputs["Color"], b.inputs["Base Color"])
        sep = nt.nodes.new("ShaderNodeSeparateColor")
        nt.links.new(tex(nt, "orm").outputs["Color"], sep.inputs["Color"])
        nt.links.new(sep.outputs["Green"], b.inputs["Roughness"])
        nt.links.new(sep.outputs["Blue"], b.inputs["Metallic"])
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nt.links.new(tex(nt, "nrm").outputs["Color"], nm.inputs["Color"])
        nt.links.new(nm.outputs["Normal"], b.inputs["Normal"])
        return nt, b, ta

    # Car_Paint: neutral bright metallic clearcoat base (runtime tints albedo_color).
    _, b, _ = opaque("Car_Paint")
    b.inputs["Coat Weight"].default_value = 1.0
    b.inputs["Coat Roughness"].default_value = 0.04
    opaque("Car_Body_Parts")
    nt, b, ta = opaque("Car_LED")
    nt.links.new(ta.outputs["Color"], b.inputs["Emission Color"])
    b.inputs["Emission Strength"].default_value = 1.0
    for name in ("Car_Glass", "Headlight_Glass", "Taillight_Glass"):
        m, nt, b = new(name, name != "Car_Glass")
        t = tex(nt, "glass")
        nt.links.new(t.outputs["Color"], b.inputs["Base Color"])
        nt.links.new(t.outputs["Alpha"], b.inputs["Alpha"])
        b.inputs["Roughness"].default_value = 0.05
        m.surface_render_method = "BLENDED"
    return mats


# =============================================================================
# MESH BUILDER (Godot metres, world space; pivot subtracted in finish())
# =============================================================================

MX = np.diag([-1.0, 1.0, 1.0, 1.0])            # mirror to the left side
ID = np.eye(4)
CREASE = math.cos(math.radians(50))


def vec(*p):
    return np.array(p, float)


def unit(v):
    v = np.asarray(v, float)
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


def tr(x, y, z):
    m = np.eye(4)
    m[:3, 3] = x, y, z
    return m


def rot(ax, deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    m = np.eye(4)
    i, j = {"X": (1, 2), "Y": (2, 0), "Z": (0, 1)}[ax]
    m[i, i], m[i, j], m[j, i], m[j, j] = c, -s, s, c
    return m


def tile_uv(key, uv):
    """0..1 tile coordinates (v up) -> atlas UV, 3 px inside the tile."""
    x, y, w, h = TILE[key]
    uv = np.clip(np.asarray(uv, float), 0, 1)
    return np.stack([(x + 3 + uv[:, 0] * (w - 6)) / N, 1 - (y + 3 + (1 - uv[:, 1]) * (h - 6)) / N], -1)


def glass_uv(key, uv):
    x, y, w, h = GLASS[key]
    uv = np.clip(np.asarray(uv, float), 0, 1)
    return np.stack([x + w * (0.002 + 0.996 * uv[:, 0]), 1 - (y + h * (0.002 + 0.996 * (1 - uv[:, 1])))], -1)


def auto_uv(key, p, n):
    ax = int(np.argmax(np.abs(n)))
    q = p[:, ((2, 1), (0, 2), (0, 1))[ax]]
    if key not in TILE_M:
        return tile_uv(key, q / 8.0 + 0.5)
    q = q / TILE_M[key]
    q = q - np.floor(q.min(0) + 1e-6)
    span = q.max(0) - q.min(0)
    q = np.where(span > 1, (q - q.min(0)) / np.maximum(span, 1e-9), q - np.maximum(q.max(0) - 1, 0))
    return tile_uv(key, q)


class Mesh:
    def __init__(self, name):
        self.name = name
        self.M = np.eye(4)
        self.p, self.n, self.uv, self.mat = [], [], [], []      # per triangle: (3,3), (3,3) or None, (3,2), name

    @staticmethod
    def material(key):
        return "Car_Paint" if key == "paint" else "Car_Body_Parts"

    def face(self, pts, key, facing=None, nrm=None, uv=None, mat=None):
        """One convex polygon. Orientation follows `facing` (or the supplied vertex normals), never the winding."""
        p = np.asarray(pts, float)
        R = self.M[:3, :3]
        loc = p
        p = p @ R.T + self.M[:3, 3]
        if nrm is not None:
            nrm = np.asarray(nrm, float) @ R.T
            f = nrm.sum(0)
        else:
            f = R @ np.asarray(facing, float)
        a = np.cross(p, np.roll(p, -1, 0)).sum(0)
        if np.linalg.norm(a) < 2e-8:
            return
        if uv is None:
            uv = auto_uv(key, loc, a @ R)
        uv = np.asarray(uv, float)
        if a @ f < 0:
            p, uv = p[::-1], uv[::-1]
            nrm = None if nrm is None else nrm[::-1]
        k = len(p)
        fan = [(0, i, i + 1) for i in range(1, k - 1)]
        if k == 4 and np.linalg.norm(p[0] - p[2]) > np.linalg.norm(p[1] - p[3]) + 1e-6:
            fan = [(0, 1, 3), (1, 2, 3)]
        for t in fan:
            t = list(t)
            q = p[t]
            if np.linalg.norm(np.cross(q[1] - q[0], q[2] - q[0])) < 2e-8:
                continue
            self.p.append(q)
            self.n.append(None if nrm is None else nrm[t])
            self.uv.append(uv[t])
            self.mat.append(mat or self.material(key))

    # --- primitives -----------------------------------------------------------------------------------------------

    def at(self, m):
        """Context-free transform push: returns the old matrix so callers can restore it."""
        old = self.M
        self.M = old @ m
        return old

    def box(self, c, s, key, bevel=0.0, xf=None, skip="", mat=None):
        """Box, or (bevel > 0) a 44-triangle chamfered box whose weighted normals read as a soft radius."""
        old = self.at(tr(*c) @ (ID if xf is None else xf))
        h = np.array(s, float) / 2
        q = min(bevel, h.min() * 0.9)
        for ax in range(3):
            i, j = [k for k in range(3) if k != ax]
            for d in (-1, 1):
                if "-+"[d > 0] + "xyz"[ax] in skip:
                    continue
                pts = np.zeros((4, 3))
                pts[:, ax] = d * h[ax]
                pts[:, i] = np.array([-1, 1, 1, -1]) * (h[i] - q)
                pts[:, j] = np.array([-1, -1, 1, 1]) * (h[j] - q)
                f = np.zeros(3)
                f[ax] = d
                self.face(pts, key, f, mat=mat)
        if q > 0:
            for ax in range(3):
                i, j = [k for k in range(3) if k != ax]
                for a in (-1, 1):
                    for b in (-1, 1):
                        pts = np.zeros((4, 3))
                        pts[:, ax] = np.array([-1, 1, 1, -1]) * (h[ax] - q)
                        pts[:, i] = a * (h[i] - np.array([0, 0, q, q]))
                        pts[:, j] = b * (h[j] - np.array([q, q, 0, 0]))
                        f = np.zeros(3)
                        f[i], f[j] = a, b
                        self.face(pts, key, f, mat=mat)
            for sg in np.array(np.meshgrid((-1, 1), (-1, 1), (-1, 1))).T.reshape(-1, 3):
                self.face([sg * (h - q * (1 - np.eye(3)[k])) for k in range(3)], key, sg, mat=mat)
        self.M = old

    def tube(self, pts, r, key, segs=6, closed=False, mat=None, caps=True):
        p = np.asarray(pts, float)
        n = len(p)
        rings, up = [], None
        for i in range(n):
            a = p[(i - 1) % n] if closed or i else p[i]
            b = p[(i + 1) % n] if closed or i < n - 1 else p[i]
            d = unit(b - a)
            if up is None:
                up = np.cross(d, (0, 1, 0) if abs(d[1]) < 0.9 else (1, 0, 0))
            up = unit(up - d * (up @ d))
            w = np.cross(d, up)
            t = 2 * PI * np.arange(segs) / segs
            rings.append(p[i] + (np.outer(np.cos(t), up) + np.outer(np.sin(t), w)) * r)
        for i in range(n if closed else n - 1):
            A, B = rings[i], rings[(i + 1) % n]
            c = (p[i] + p[(i + 1) % n]) / 2
            for j in range(segs):
                q = np.array([A[j], A[(j + 1) % segs], B[(j + 1) % segs], B[j]])
                self.face(q, key, q.mean(0) - c, mat=mat)
        if caps and not closed:
            self.face(rings[0], key, p[0] - p[1], mat=mat)
            self.face(rings[-1], key, p[-1] - p[-2], mat=mat)

    def lathe(self, prof, segs, keys, uvf=None):
        """Revolves (x, r) points round X. Walking +x faces outward, walking outward in r faces -x."""
        ang = 2 * PI * np.arange(segs + 1) / segs
        for i in range(len(prof) - 1):
            (x0, r0), (x1, r1) = prof[i], prof[i + 1]
            key = keys if isinstance(keys, str) else keys[i]
            for j in range(segs):
                a, b = ang[j], ang[j + 1]
                q = [(x0, r0 * math.sin(a), r0 * math.cos(a)), (x0, r0 * math.sin(b), r0 * math.cos(b)),
                     (x1, r1 * math.sin(b), r1 * math.cos(b)), (x1, r1 * math.sin(a), r1 * math.cos(a))]
                uv = None
                if uvf:
                    uv = uvf(i, j)
                if r0 < 1e-6:
                    q.pop(1)
                    uv = None if uv is None else np.delete(uv, 1, 0)
                elif r1 < 1e-6:
                    q.pop(3)
                    uv = None if uv is None else np.delete(uv, 3, 0)
                m = (a + b) / 2
                self.face(q, key, (-(r1 - r0), (x1 - x0) * math.sin(m), (x1 - x0) * math.cos(m)), uv=uv)

    def decal(self, c, n, right, w, h, key, mat=None):
        """Flat textured card facing n, `right` = the reader's right-hand direction."""
        n, right = unit(n), np.asarray(right, float)
        right = unit(right - n * (right @ n))
        up = np.cross(n, right)
        c = np.asarray(c, float)
        pts = [c + right * w / 2 * a + up * h / 2 * b for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        self.face(pts, key, n, uv=tile_uv(key, [(0, 0), (1, 0), (1, 1), (0, 1)]), mat=mat)

    def strip(self, P, Nn, w, h, key, mat=None, sink=0.003, taper=0.0):
        """Raised moulding draped along surface points P with normals Nn: top face, two flanks, end caps."""
        P, Nn = np.asarray(P, float), unit(Nn)
        k = len(P)
        t = unit(np.gradient(P, axis=0))
        sd = unit(np.cross(t, Nn))
        ww = np.full(k, w / 2)
        if taper:
            ww *= 1 - taper * np.abs(np.linspace(-1, 1, k)) ** 3
        ww = ww[:, None]
        rows = [P - sd * ww - Nn * sink, P - sd * ww * 0.72 + Nn * h, P + sd * ww * 0.72 + Nn * h, P + sd * ww - Nn * sink]
        for i in range(k - 1):
            for a, f in ((0, -sd[i] + 0.5 * Nn[i]), (1, Nn[i]), (2, sd[i] + 0.5 * Nn[i])):
                self.face([rows[a][i], rows[a][i + 1], rows[a + 1][i + 1], rows[a + 1][i]], key, f, mat=mat)
        for i, sg in ((0, -1), (-1, 1)):
            self.face([r[i] for r in rows], key, sg * t[i], mat=mat)

    # --- skin panels ----------------------------------------------------------------------------------------------

    def skin(self, P, Nn, cells, key, mat=None, uvg=None, off=0.0, flip=False):
        """Draw grid cells with the skin's own smooth normals. key: str or f(r, c)."""
        Q = P + Nn * off
        for r, c in sorted(cells):
            k = key if isinstance(key, str) else key(r, c)
            if k is None:
                continue
            ix = ((r, c), (r, c + 1), (r + 1, c + 1), (r + 1, c))
            nn = np.array([Nn[i] for i in ix])
            self.face([Q[i] for i in ix], k, nrm=-nn if flip else nn, mat=mat,
                      uv=None if uvg is None else np.array([uvg[i] for i in ix]))

    def panel(self, P, Nn, cells, key, gap=0.0025, depth=0.014, flange="matte", keep=(), mat=None, lip=None, tuck=0.004):
        """A body panel: skin cells whose outline is pulled back by `gap` and turned inwards by `depth`.
        keep: predicate f(r0, c0, r1, c1) -> True for outline edges that are not shut lines.
        The flange leans `tuck` past the nominal edge, so no daylight shows through a gap.
        lip: optional predicate choosing which outline edges get the return flange (default: all of them)."""
        cells = set(cells)
        edges, around = {}, {}
        for r, c in cells:
            q = P[r:r + 2, c:c + 2].reshape(-1, 3).mean(0)
            for e in (((r, c), (r, c + 1)), ((r + 1, c), (r + 1, c + 1)), ((r, c), (r + 1, c)), ((r, c + 1), (r + 1, c + 1))):
                edges.setdefault(e, []).append(q)
        rim = [(e, q[0]) for e, q in edges.items() if len(q) == 1 and not (keep and keep(*e[0], *e[1]))]
        for (a, b), q in rim:
            d = P[b] - P[a]
            ln = np.linalg.norm(d)
            if ln < 1e-5:
                continue
            inw = q - P[a]
            inw = inw - d * (inw @ d) / ln ** 2
            for v in (a, b):
                inw_t = inw - Nn[v] * (inw @ Nn[v])
                if np.linalg.norm(inw_t) > 1e-5:
                    around.setdefault(v, []).append(unit(inw_t))
        Q, I = P.copy(), P - Nn * depth
        for v, ds in around.items():
            s = np.sum(ds, 0)
            m = np.linalg.norm(s)
            if m > 0.2:
                Q[v] = P[v] + s / m * gap
                I[v] = I[v] - s / m * tuck
        self.skin(Q, Nn, cells, key, mat)
        if depth > 0:
            for (a, b), q in rim:
                if lip and not lip(*a, *b):
                    continue
                self.face([Q[a], Q[b], I[b], I[a]], flange, (P[a] + P[b]) / 2 - q)

    def recess(self, P, Nn, cells, depth, key, wall="trim"):
        """A pocket behind the skin: floor at `depth`, walls facing in."""
        cells = set(cells)
        Q = P - Nn * depth
        self.skin(Q, Nn, cells, key)
        edges = {}
        for r, c in cells:
            q = P[r:r + 2, c:c + 2].reshape(-1, 3).mean(0)
            for e in (((r, c), (r, c + 1)), ((r + 1, c), (r + 1, c + 1)), ((r, c), (r + 1, c)), ((r, c + 1), (r + 1, c + 1))):
                edges.setdefault(e, []).append(q)
        for (a, b), q in edges.items():
            if len(q) == 1:
                self.face([P[a], P[b], Q[b], Q[a]], wall, q[0] - (P[a] + P[b]) / 2)

    # --- output ---------------------------------------------------------------------------------------------------

    def tris(self):
        return len(self.p)

    def arrays(self):
        """Welded positions, triangle indices, per-corner weighted normals, UVs and material slots."""
        P = np.array(self.p)
        cr = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
        un = unit(cr)
        ids, V, F = {}, [], np.zeros((len(P), 3), int)
        near = {}
        for t in range(len(P)):
            for k in range(3):
                q = tuple(np.round(P[t, k] / 2e-5).astype(int))
                i = ids.setdefault(q, len(V))
                if i == len(V):
                    V.append(P[t, k])
                F[t, k] = i
                near.setdefault(i, []).append(t)
        nn = np.zeros((len(P), 3, 3))
        for t in range(len(P)):
            if self.n[t] is not None:
                nn[t] = unit(self.n[t])
                continue
            for k in range(3):
                ts = [u for u in near[F[t, k]] if self.n[u] is None]
                ts = [u for u in ts if un[u] @ un[t] > CREASE]
                nn[t, k] = unit(cr[ts].sum(0))
        names = list(dict.fromkeys(self.mat))
        return np.array(V), F, nn, np.array(self.uv), names, np.array([names.index(m) for m in self.mat])

    def finish(self, mats, root, pivot):
        """Godot Y-up -> Blender Z-up, origin at the pivot, custom split normals straight from the skin."""
        V, F, nn, uv, names, mi = self.arrays()
        # Drop any degenerate triangles (quantized duplicate vertices) so me.loops matches F*3 in Blender 5.3!
        valid = (F[:, 0] != F[:, 1]) & (F[:, 1] != F[:, 2]) & (F[:, 0] != F[:, 2])
        if not np.all(valid):
            F, nn, uv, mi = F[valid], nn[valid], uv[valid], mi[valid]
        # Also filter duplicate-vertex-set faces that Blender from_pydata silently skips!
        seen = set()
        keep = []
        for idx_f, tri in enumerate(F):
            key = frozenset((int(tri[0]), int(tri[1]), int(tri[2])))
            if key not in seen:
                seen.add(key)
                keep.append(idx_f)
        if len(keep) < len(F):
            karr = np.array(keep, dtype=int)
            F, nn, uv, mi = F[karr], nn[karr], uv[karr], mi[karr]

        def g2b(a):
            return np.stack([a[..., 0], -a[..., 2], a[..., 1]], -1)

        me = bpy.data.meshes.new(self.name)
        me.from_pydata(g2b(V - np.asarray(pivot, float)).tolist(), [], F.tolist())
        for n in names:
            me.materials.append(mats[n])
        me.polygons.foreach_set("material_index", mi[:len(me.polygons)].astype(np.int32))
        me.polygons.foreach_set("use_smooth", np.ones(len(me.polygons), bool))
        layer = me.uv_layers.new(name="UVMap")
        if len(me.loops) == len(F) * 3:
            layer.data.foreach_set("uv", uv.reshape(-1).astype(np.float32))
            me.update()
            n_b = g2b(nn).reshape(-1, 3)
            n_len = np.linalg.norm(n_b, axis=1, keepdims=True)
            n_b = np.where(n_len > 1e-6, n_b / np.maximum(n_len, 1e-6), np.array([0.0, 0.0, 1.0]))
            me.normals_split_custom_set(n_b.tolist())
        me.update()
        ob = bpy.data.objects.new(self.name, me)
        ob.parent = root
        ob.location = tuple(g2b(np.asarray(pivot, float)))
        bpy.context.scene.collection.objects.link(ob)
        return ob


# =============================================================================
# MODEL Y SPECIFICATION  (d = metres behind the nose, y = metres above the road, xf = fraction of half width)
# =============================================================================

LENGTH, WIDTH, HEIGHT, MIRRORS = 4.750, 1.921, 1.624, 2.129
WHEEL_R, WHEEL_W, WHEELBASE, TRACK = 0.355, 0.245, 2.890, 1.636
OVERHANG = 0.880                       # nose to front axle
ARCH_R, FLARE, RING, PROUD = 0.402, 0.020, 0.030, 0.0065
ROCKER = 0.195
ZN, ZT = -LENGTH / 2, LENGTH / 2
FZ, RZ = ZN + OVERHANG, ZN + OVERHANG + WHEELBASE
ZF0, ZR1 = FZ - ARCH_R, RZ + ARCH_R    # where the nose and tail wraps take over from the flank

XF = (0, .18, .36, .49, .635, .73, .81, .88, .93, .965, .988, 1.0)    # wrap columns, centre -> flank
NX = len(XF)
NOSE_N, TAIL_N = 2.35, 2.65            # superellipse exponents of the plan-view wraps: round, never square
FC, RC = 8, 5                          # wrap column where the fender line / the cant rail meets nose / tail

TOP = [(.05, .768), (.20, .818), (.35, .862), (.55, .902), (.88, .938), (1.42, .985), (2.40, 1.030), (3.30, 1.080), (3.77, 1.108),
       (4.17, 1.117), (4.60, 1.108)]                                        # shoulder line
PLAN = [(.48, .982), (.88, .992), (1.50, .976), (2.50, .974), (3.20, .984), (3.77, 1.0), (4.17, .992)]
NOSE = [(.15, .125), (.22, .080), (.30, .046), (.42, .020), (.53, .005), (.61, .000), (.66, .006), (.71, .026), (.76, .058), (.82, .110),
        (.88, .170), (.95, .235)]                                            # duckbill: inset of the nose against height
TAIL = [(.18, .170), (.25, .120), (.33, .072), (.43, .030), (.55, .002), (.60, .000), (.655, .008), (.70, .034), (.80, .060), (.90, .074),
        (.98, .078), (1.05, .070), (1.10, .068), (1.20, .085)]                # bumper shelf, concave liftgate, ducktail

# Flank section: inset from the widest point against height (0 = rocker, 1 = shoulder). CHAR = the widest line.
CHAR = .80
SECTION = [(-.5, .100), (0, .064), (.07, .042), (.16, .024), (.22, .021), (.36, .034), (.52, .027), (.68, .009), (.80, .000), (.88, .006),
           (.94, .020), (.98, .043), (1.0, .066), (1.3, .090)]

# Nose and tail row heights across the car. None = computed (the shoulder line itself).
FRONT = [[(0, .190), (.7, .192), (1, .195)], [(0, .222), (.7, .226), (.93, .245), (1, .255)], [(0, .262), (.7, .266), (.93, .300), (1, .330)],
         [(0, .400), (.5, .396), (.635, .378), (.73, .392), (.88, .396), (1, .440)], [(0, .458), (.6, .446), (.73, .428), (.88, .434), (.93, .470), (1, .550)],
         [(0, .540), (.6, .540), (.93, .560), (1, .640)], [(0, .640), (.6, .645), (.93, .668), (1, .715)],
         [(0, .712), (.36, .728), (.49, .751), (.635, .743), (.73, .745), (.81, .752), (.88, .761), (.93, .772), (.965, .788), (.988, .812), (1, .822)],
         None, None,
         [(0, .768), (.36, .768), (.49, .770), (.635, .794), (.73, .810), (.81, .824), (.88, .834), (.93, .841), (.965, .845), (.988, .846), (1, .850)], None]
REAR = [[(0, .250), (.7, .240), (.93, .215), (1, .200)], [(0, .330), (.6, .320), (.88, .260), (1, .235)],
        [(0, .430), (.5, .425), (.73, .385), (.88, .318), (1, .275)], [(0, .540), (.7, .530), (1, .470)],
        [(0, .650), (.6, .655), (.81, .684), (.93, .712), (1, .700)], [(0, .708), (.36, .708), (.73, .745), (.93, .785), (1, .780)],
        [(0, .800), (.73, .810), (1, .850)], [(0, .893), (.36, .893), (.73, .873), (.93, .873), (1, .900)],
        [(0, .930), (.36, .948), (.49, .962), (.635, .942), (.73, .925), (.88, .906), (.965, .918), (.988, .950), (1, .975)],
        None, [(0, 1.050), (.36, 1.036), (.49, 1.022), (.635, 1.040), (.73, 1.050), (.88, 1.058), (.965, 1.056), (.988, 1.044), (1, 1.060)],
        None]
SKEW = {True: {4: {2: .030, 3: -.030}, 8: {3: .018, 4: .016, 5: .014}}, False: {2: {5: -.045, 7: .030}}}      # slants the ends of the intake and the plate pocket

# Greenhouse: the cant rail in side view and plan, the shoulder ledge outside the glass, and the rise across it.
RAIL_Y = [(1.53, 1.112), (1.75, 1.276), (1.99, 1.430), (2.23, 1.526), (2.46, 1.567), (2.70, 1.575), (3.00, 1.566), (3.37, 1.530),
          (3.67, 1.476), (3.97, 1.402), (4.17, 1.338), (4.37, 1.256)]
RAIL_X = [(1.53, .748), (1.75, .708), (1.99, .664), (2.23, .634), (2.46, .618), (2.80, .608), (3.37, .600), (3.77, .594), (4.17, .604),
          (4.37, .620)]
LEDGE = [(1.53, .092), (1.80, .070), (2.50, .060), (3.20, .072), (3.77, .112), (4.10, .138), (4.25, .125), (4.40, .070), (4.52, .016)]
RISE = [(1.53, .020), (2.50, .018), (3.30, .024), (3.77, .038), (4.10, .046), (4.30, .036), (4.52, .008)]
DOORS = (1.37, 2.51, 3.659)            # front edge (= A-pillar foot), B-pillar shut line, rear edge over the arch
STATIONS_F = (1.53, 1.75, 1.99, 2.23, 2.46, 2.51)
STATIONS_R = (2.56, 2.82, 3.09)
HEADER = 1.99
FRONT_ARCH = tuple(range(0, 181, 20))
REAR_ARCH = (0, 19, 38, 57, 74, 80, 99, 118, 137, 158, 180)                   # 74 = door edge, 80 = quarter glass, 137 = its tip
AR_DOOR, AR_TIP = 4, 8
WHEEL_D, SEAT_D, REAR_D, SEAT_Y = 1.945, 2.40, 3.25, .600
# Rows of the cabin columns above the twelve flank rows.
EDGE, DECK, BASE, SILL, HEAD, HTRIM, RAIL, RSTRIP = 11, 12, 13, 14, 15, 16, 17, 18


# =============================================================================
# BODY SURFACE
# =============================================================================

def curve(pts):
    """Monotone cubic (Fritsch-Carlson) through (x, y) points, flat outside the ends."""
    x, y = np.array(pts, float).T
    h, d = np.diff(x), np.diff(y) / np.diff(x)
    m = np.zeros_like(x)
    m[0], m[-1] = d[0], d[-1]
    for i in range(1, len(x) - 1):
        if d[i - 1] * d[i] > 0:
            w1, w2 = 2 * h[i] + h[i - 1], h[i] + 2 * h[i - 1]
            m[i] = (w1 + w2) / (w1 / d[i - 1] + w2 / d[i])

    def f(q):
        q = np.clip(np.asarray(q, float), x[0], x[-1])
        i = np.clip(np.searchsorted(x, q, side="right") - 1, 0, len(h) - 1)
        t = (q - x[i]) / h[i]
        return ((1 + 2 * t) * (1 - t) ** 2 * y[i] + t * (1 - t) ** 2 * h[i] * m[i]
                + t * t * (3 - 2 * t) * y[i + 1] + t * t * (t - 1) * h[i] * m[i + 1])
    return f


FLANK, NOSE_C, TAIL_C = curve(SECTION), curve(NOSE), curve(TAIL)
TOP_C, PLAN_C = curve(TOP), curve(PLAN)
LEDGE_C, RISE_C = curve(LEDGE), curve(RISE)


def grid_normals(P):
    """Area-weighted vertex normals of an (R, C, 3) grid, pointing away from the car's core."""
    q = np.cross(P[1:, 1:] - P[:-1, :-1], P[1:, :-1] - P[:-1, 1:])
    n = np.zeros_like(P)
    n[:-1, :-1] += q
    n[1:, :-1] += q
    n[:-1, 1:] += q
    n[1:, 1:] += q
    mid = (P[1:, 1:] + P[:-1, :-1]) / 2
    core = np.stack([mid[..., 0] * 0, np.full(mid.shape[:2], 0.6), mid[..., 2] * 0.80], -1)
    if (q * (mid - core)).sum() < 0:
        n = -n
    return unit(n)


def top_y(z):
    return TOP_C(np.asarray(z, float) - ZN)


class Body:
    """The single sculpted skin of the car. All outputs are Godot world coordinates."""

    def __init__(self):
        self.half = WIDTH / 2
        # Settle the half width so the widest point of the haunches, arch moulding included, is exactly WIDTH.
        yy, zz = np.meshgrid(np.linspace(WHEEL_R, 1.1, 60), np.linspace(ZF0, ZR1, 200))
        on = np.hypot(yy - WHEEL_R, zz - RZ) > ARCH_R
        for _ in range(3):
            self.half -= float(self.width(yy, zz)[on].max()) + .0030 - WIDTH / 2
        self.wrap()
        self.zA = float(ZN + DOORS[0])
        self.bonnet()
        self.lift = 0.0
        for _ in range(3):                                            # peak of the glass roof = HEIGHT exactly
            self.greenhouse()
            self.lift += HEIGHT - float(self.S[..., 1].max())
        self.normals()

    # --- flank and nose / tail wrap -------------------------------------------------------------------------------

    def char(self, z):
        """Height of the widest line: a rising wedge that swells over each wheel arch."""
        z = np.asarray(z, float)
        ch = ROCKER + CHAR * (top_y(z) - ROCKER)
        for az in (FZ, RZ):
            lift = WHEEL_R + ARCH_R + 0.058 - (ROCKER + CHAR * (float(top_y(az)) - ROCKER))
            ch = ch + max(lift, 0) * np.exp(-((z - az) / 0.62) ** 4)
        return ch

    def width(self, y, z):
        """Half width of the flank (valid between the outer arch edges)."""
        y, z = np.asarray(y, float), np.asarray(z, float)
        ch, top = self.char(z), top_y(z)
        hh = np.where(y < ch, CHAR * (y - ROCKER) / (ch - ROCKER), CHAR + (1 - CHAR) * (y - ch) / (top - ch))
        x = PLAN_C(z - ZN) * self.half - FLANK(hh)
        for az, swell in ((FZ, .010), (RZ, .016)):
            d = np.hypot(y - WHEEL_R, z - az) - ARCH_R
            x = x + FLARE * np.exp(-(np.maximum(d, 0) / 0.10) ** 2)
            x = x + swell * np.exp(-((z - az) / 0.46) ** 2 - ((hh - 0.86) / 0.15) ** 2)        # muscular haunches
        zd = (z - (FZ + RZ) / 2) / 0.95
        return x - 0.014 * np.exp(-zd ** 4) * np.exp(-((hh - 0.38) / 0.15) ** 2)               # lower-door scallop

    @staticmethod
    def depth(y, front):
        return (ZF0 - ZN - NOSE_C(y)) if front else (ZT - TAIL_C(y) - ZR1)

    def halfwidth(self, y, z):
        """Half width anywhere along the car, including the rounded nose and tail."""
        y, z = np.broadcast_arrays(np.asarray(y, float), np.asarray(z, float))
        x = self.width(y, np.clip(z, ZF0, ZR1))
        for front, n, u in ((True, NOSE_N, ZF0 - z), (False, TAIL_N, z - ZR1)):
            q = np.clip(u / self.depth(y, front), 0, 1)
            x = np.where(u > 0, x * (1 - q ** n) ** (1 / n), x)
        return x

    def fascia(self, front, xf, y, off=0.0, normal=False):
        """Point (and normal) on the nose or tail wrap, right-hand side for xf > 0."""
        xf, y = np.broadcast_arrays(np.asarray(xf, float), np.asarray(y, float))
        n, z0 = (NOSE_N, ZF0) if front else (TAIL_N, ZR1)

        def at(a, h):
            q = np.maximum(1 - np.abs(a) ** n, 0) ** (1 / n) * self.depth(h, front)
            return np.stack([a * self.width(h, z0), h, z0 - q if front else z0 + q], -1)

        p = at(xf, y)
        if not normal and off == 0:
            return p
        e = np.minimum(0.004, (1 - np.abs(xf)) * 0.5)
        nn = unit(np.cross(at(xf + e, y) - at(xf - e, y), at(xf, y + 0.006) - at(xf, y - 0.006)))
        nn = np.where(((nn[..., 2] > 0) == front)[..., None], -nn, nn)
        return (p + nn * off, nn) if normal else p + nn * off

    def side_rows(self, z, yb):
        """Twelve row heights on the flank: sill, trim line, crease, scallop, widest line, shoulder radius."""
        top, ch = float(top_y(z)), float(self.char(z))
        r = [ROCKER, .255, .330, .440, 0, 0, ch - .028, ch, ch + .45 * (top - ch), top - .048, top - .016, top]
        r[4] = r[3] + (r[6] - r[3]) * 0.36
        r[5] = r[3] + (r[6] - r[3]) * 0.72
        if yb > ROCKER:
            for k in range(6):
                r[k] = yb + (r[k] - ROCKER) * (r[6] - yb) / (r[6] - ROCKER)
        return np.array(r)

    def row(self, front, k, xf):
        """Height of styled row k at a nose / tail column."""
        t = FRONT if front else REAR
        xf = abs(xf)
        if t[k] is not None:
            return float(curve(t[k])(xf))
        if k == EDGE:
            c, dip = (XF[FC], -.058) if front else (XF[RC], .030)
            a, h = max(xf, 0.0), .80 if front else 1.09
            for _ in range(14):                                       # shoulder height depends on where it lands in z
                h = 0.5 * h + 0.5 * (float(top_y(self.fascia(front, max(a, c), h)[2])) + dip * max(0.0, 1 - (a / c) ** 2))
            return h
        lo, hi = (7, 10) if front else (8, 10)
        t_ = (k - lo) / (hi - lo)
        return self.row(front, lo, xf) * (1 - t_) + self.row(front, hi, xf) * t_

    def wrap(self):
        """Right half of the skin from nose centre round the flank to tail centre: P[row, column]."""
        cols, tag = [], []

        def cap(front, c):
            sk = np.array([SKEW[front].get(c, {}).get(r, 0.0) for r in range(12)])
            y = np.array([self.row(front, k, XF[c]) for k in range(12)])
            if XF[c] == 1.0:                                          # meet the first arch column vertex for vertex
                y[4:] = self.side_rows(ZF0 if front else ZR1, WHEEL_R)[4:]
            cols.append(self.fascia(front, np.minimum(XF[c] + sk, 1), y))
            tag.append(("f" if front else "r", c))

        def flank(z, yb, t):
            y = self.side_rows(z, yb)
            cols.append(np.stack([self.width(y, z), y, np.full(12, float(z))], -1))
            tag.append(t)

        def arch(az, degs, t):
            for k, a in enumerate(np.radians(degs)):
                flank(az - ARCH_R * math.cos(a), WHEEL_R + ARCH_R * math.sin(a), (t, k))

        for c in range(NX):
            cap(True, c)
        arch(FZ, FRONT_ARCH, "af")
        flank(FZ + ARCH_R, 0, ("s", 0))
        flank(ZN + DOORS[0] - 0.05, 0, ("s", 1))                      # hood shut line at the cowl
        for k, d in enumerate((DOORS[0],) + STATIONS_F + STATIONS_R):
            flank(ZN + d, 0, ("d", k))
        flank(RZ - ARCH_R, 0, ("s", 2))
        arch(RZ, REAR_ARCH, "ar")
        for c in range(NX - 1, -1, -1):
            cap(False, c)
        self.P = np.stack(cols, 1)
        self.tag, self.C = tag, len(tag)
        self.col = {t: i for i, t in enumerate(tag)}
        self.jA = self.col[("d", 0)]                                  # A-pillar foot / front door edge
        self.jB = self.col[("d", 6)]                                  # B-pillar shut line
        self.jD = self.col[("ar", AR_DOOR)]                                 # rear door edge
        self.jT = self.col[("ar", AR_TIP)]                                # tip of the quarter glass
        self.jE = self.col[("r", RC)]                                 # cant rail lands on the tail edge
        self.jL = self.col[("r", 7)]                                  # front edge of the painted hatch lip
        self.jH = self.col[("d", 1 + STATIONS_F.index(HEADER))]       # windshield header
        self.jR = self.col[("ar", 1)]                                 # roof glass / liftgate split

    # --- bonnet and fender tops -----------------------------------------------------------------------------------

    def bonnet(self):
        """Hood + fender-top skin between the nose edge, the two shoulder lines and the cowl."""
        self.cF = self.col[("f", FC)]
        hu = np.array(XF[:FC + 1]) / XF[FC]
        self.HU = np.concatenate([-hu[:0:-1], hu])
        self.hw = 0.871                                               # windshield foot as a fraction of the fender line
        self.H = self.bonnet_at(self.HU, self.P[EDGE, self.cF:self.jA + 1, 2])

    def bonnet_at(self, u, ze):
        F = np.stack([self.fascia(True, abs(q) * XF[FC], self.row(True, EDGE, abs(q) * XF[FC])) for q in u])
        F1 = self.fascia(True, XF[FC], self.row(True, EDGE, XF[FC]))
        au = np.abs(u)
        crest = np.where(au > .86, 1 - ((au - .86) / .14) ** 2, np.exp(-((au - .86) / .125) ** 2))      # fender crests
        zA = ZN + DOORS[0]
        out = np.zeros((len(ze), len(u), 3))
        for i, z in enumerate(ze):
            q = float(np.clip((z - F1[2]) / (zA - F1[2]), 0, 1))
            yt = float(top_y(z))
            x = float(self.halfwidth(yt, z)) if i else F1[0]
            high = .036 * float(smooth(0, .30, q)) * (1 - .45 * float(smooth(.60, 1, q)))
            y = yt + (F[:, 1] - F1[1]) * (1 - q) ** 2 + high * crest
            y = y + .007 * math.sin(PI * q ** .8) * np.exp(-((au - .50) / .09) ** 2)                     # power crease
            y = y + .010 * float(smooth(0, .5, q)) * (1 - au ** 2)
            foot = yt + high * (1 - ((self.hw - .86) / .14) ** 2) + .010 * (1 - self.hw ** 2)
            glass = foot + .020 * (1 - np.minimum(au / self.hw, 1) ** 2.6)
            y = np.where(au < self.hw, y + (glass - y) * float(smooth(.55, 1, q)), y)
            bow = -.27 * np.maximum(1 - (au / self.hw) ** 2, 0)
            out[i] = np.stack([x * u, y, z + (F[:, 2] - F1[2]) * (1 - q) + bow * q], -1)
        return out

    # --- greenhouse -----------------------------------------------------------------------------------------------

    def greenhouse(self):
        """Cabin columns A[row, column] (flank, haunch deck, side glass, cant rail) and roof skin S[station, u]."""
        P, jA, jE = self.P, self.jA, self.jE
        corner = P[EDGE, jE]
        dc = corner[2] - ZN
        foot = self.H[-1, int(np.argmin(np.abs(self.HU - self.hw)))]
        mid0 = self.H[-1, int(np.argmin(np.abs(self.HU - self.hw))) + 1]
        ry = curve([(DOORS[0], foot[1])] + [(d, y + self.lift * smooth(1.05, 1.5, y)) for d, y in RAIL_Y] + [(dc, corner[1])])
        rx = curve([(DOORS[0], foot[0])] + RAIL_X + [(dc, corner[0])])
        self.rail_y = lambda d: ry(d)
        A = np.repeat(P[EDGE][None], RSTRIP + 1, 0)
        A[:12] = P
        self.kind = {}
        dT = P[EDGE, self.jT, 2] - ZN
        for j in range(jA, jE + 1):
            e, d = P[EDGE, j], P[EDGE, j, 2] - ZN
            if j == jA:
                A[DECK, j], A[BASE:, j] = mid0, foot
                continue
            if j == jE:
                A[DECK:, j] = corner
                continue
            r = vec(float(rx(d)), float(ry(d)), e[2])
            a = vec(max(e[0] - float(LEDGE_C(d)), r[0] + .004), e[1] + float(RISE_C(d)), e[2])
            a[1] = min(a[1], r[1] - .004)
            ln = float(np.linalg.norm(r - a))
            t3 = 1 - min(.040, .30 * ln) / ln
            t2 = 1 - min(.055, .42 * ln) / ln
            t1 = min(.017, .20 * ln) / ln
            # Behind the rear door the glass base itself sweeps up to meet the roofline; the paint follows it.
            kick = float(np.clip((d - DOORS[2] - .04) / (dT - DOORS[2] - .04), 0, 1)) ** 1.6
            t0 = (t2 - .002) * kick
            t1 = min(t0 + t1, t2)
            if d > dT + 1e-6:
                t0, t1, t2, t3 = .40, .55, .70, .85
            A[DECK, j] = (e * .5 + a * .5 + vec(0, .25 * (a[1] - e[1]), 0)) * (1 - kick) + a * kick
            A[RAIL, j] = r
            for row, t in ((BASE, t0), (SILL, t1), (HEAD, t2), (HTRIM, t3)):
                A[row, j] = a + (r - a) * t + vec(.016 * min(1, ln / .45) * 4 * t * (1 - t), 0, 0)      # barrel
        # Roof skin: windshield - glass roof - backlight - hatch lip, in one piece.
        hu = np.array(XF[:RC + 1]) / XF[RC]
        self.U = np.concatenate([-hu[:0:-1], hu])
        tail = [P[EDGE, self.col[("r", c)]] for c in range(RC + 1)]
        end = np.array([p * (-1, 1, 1) for p in tail[:0:-1]] + tail)
        u2, u26 = 1 - self.U ** 2, 1 - np.abs(self.U) ** 2.6
        S = np.zeros((jE - jA + 1, len(self.U), 3))
        for k in range(len(S)):
            E = A[RAIL, jA + k]
            d = E[2] - ZN
            t = float(smooth(DOORS[0], HEADER, d))
            bow = -(.27 + (.085 - .27) * t) * (1 - float(smooth(HEADER, 3.0, d)))
            S[k] = np.stack([E[0] * self.U, E[1] + (.020 + .030 * t) * u26, E[2] + bow * u2], -1)
        w = smooth(3.75, dc, S[:, 0, 2] - ZN) ** 1.3
        S = S + (end - S[-1])[None] * w[:, None, None]
        S[-1] = end
        self.S = S
        A[RSTRIP, jA:jE + 1] = S[:, -2]
        self.A = A
        jC = self.jD
        for j in range(jA, jE):
            self.kind[j] = ("sail" if j == jA else "fg" if j < self.jB - 1 else "bp" if j <= self.jB else "rg" if j < jC
                            else "cp" if j == jC else "qg" if j < self.jT else "dp")

    def cabin_x(self, y, z):
        """Half width of the side glass plane at height y."""
        zs = self.A[BASE, self.jA:self.jE + 1, 2]
        a, r = (np.array([np.interp(z, zs, self.A[q, self.jA:self.jE + 1, i]) for i in (0, 1)]) for q in (BASE, RAIL))
        t = np.clip((y - a[1]) / max(r[1] - a[1], 1e-4), 0, 1)
        return float(a[0] + (r[0] - a[0]) * t)

    # --- normals: one welded skin, then the exact flank / fascia functions -------------------------------------------

    def normals(self):
        acc = {}

        def key(p):
            return tuple(np.round(p / 1e-4).astype(int))

        def add(G):
            for r in range(G.shape[0] - 1):
                for c in range(G.shape[1] - 1):
                    q = G[r:r + 2, c:c + 2].reshape(4, 3)
                    n = np.cross(q[3] - q[0], q[2] - q[1])
                    if np.linalg.norm(n) < 1e-9:
                        continue
                    m = q.mean(0)
                    if n @ (m - vec(0, .6, m[2] * .8)) < 0:
                        n = -n
                    for p in {key(p): p for p in q}.values():
                        acc[key(p)] = acc.get(key(p), 0) + n

        flip = np.array([-1, 1, 1.0])
        for G in (self.P, self.P[:, ::-1] * flip, self.H, self.A[EDGE:RAIL + 1, self.jA:self.jE + 1],
                  self.A[EDGE:RAIL + 1, self.jA:self.jE + 1] * flip, self.S):
            add(G)

        def look(G):
            return np.array([[unit(acc.get(key(p), vec(0, 1, 0))) for p in row] for row in G])

        self.Nn, self.HN, self.SN = look(self.P), look(self.H), look(self.S)
        e = 0.005
        for c, (kind, k) in enumerate(self.tag):
            y, z = self.P[:, c, 1], self.P[:, c, 2]
            if kind in "fr" and k < NX - 2:
                sk = np.array([SKEW[kind == "f"].get(k, {}).get(r, 0.0) for r in range(12)])
                n = self.fascia(kind == "f", np.minimum(XF[k] + sk, 1), y, 0.0, True)[1]
            else:
                dy = (self.halfwidth(y + e, z) - self.halfwidth(y - e, z)) / (2 * e)
                dz = (self.halfwidth(y, z + e) - self.halfwidth(y, z - e)) / (2 * e)
                n = unit(np.stack([np.ones(12), -dy, -dz], -1))
            self.Nn[:10, c] = n[:10]
            self.Nn[10, c] = unit(self.Nn[10, c] + n[10])
        self.AN = np.repeat(self.Nn[EDGE][None], RSTRIP + 1, 0)
        self.AN[:12] = self.Nn
        sl = np.s_[DECK:, self.jA:self.jE + 1]
        self.AN[sl] = look(self.A[sl])
        # Full-width copies: nose-centred (column C-1+c) and tail-centred (column c; the mirrored side beyond C-1).
        self.PF, self.NF = (np.concatenate([g[:, :0:-1] * flip, g], 1) for g in (self.P, self.Nn))
        self.PR, self.NR = (np.concatenate([g, g[:, -2::-1] * flip], 1) for g in (self.P, self.Nn))

    # --- lookups --------------------------------------------------------------------------------------------------

    def on_side(self, y, z, off=0.0):
        """Point and normal on the right flank."""
        e = 0.006
        dy = (float(self.halfwidth(y + e, z)) - float(self.halfwidth(y - e, z))) / (2 * e)
        dz = (float(self.halfwidth(y, z + e)) - float(self.halfwidth(y, z - e))) / (2 * e)
        n = unit(vec(1, -dy, -dz))
        return vec(float(self.halfwidth(y, z)), y, z) + n * off, n

    def on_top(self, u, k, off=0.0):
        """Point and normal on the roof skin at column fraction u, fractional station k."""
        i = int(np.clip(int(k), 0, len(self.S) - 2))
        j = int(np.clip(np.searchsorted(self.U, u, side="right") - 1, 0, len(self.U) - 2))
        a, b = k - i, (u - self.U[j]) / (self.U[j + 1] - self.U[j])

        def lerp(A):
            return (A[i, j] * (1 - b) + A[i, j + 1] * b) * (1 - a) + (A[i + 1, j] * (1 - b) + A[i + 1, j + 1] * b) * a
        n = unit(lerp(self.SN))
        return lerp(self.S) + n * off, n

    def at_d(self, d):
        """Fractional roof station at d metres behind the nose (measured on the cant rail)."""
        z = self.A[RAIL, self.jA:self.jE + 1, 2] - ZN
        return float(np.interp(d, z + np.arange(len(z)) * 1e-9, np.arange(len(z))))


# =============================================================================
# EXTERIOR PARTS
# =============================================================================

def align(p, n):
    """Frame at p whose local +X points along n."""
    n = unit(n)
    a = np.cross(n, (0, 1, 0))
    a = unit(a) if np.linalg.norm(a) > 1e-3 else vec(0, 0, 1)
    m = np.eye(4)
    m[:3, 0], m[:3, 1], m[:3, 2], m[:3, 3] = n, np.cross(a, n), a, p
    return m


def both(cells, width):
    """Mirror a set of right-hand grid cells across a full-width grid of `width` cells."""
    return set(cells) | {(r, width - 1 - c) for r, c in cells}


def block(rows, cols):
    return {(r, c) for r in rows for c in cols}


def rim_of(cells):
    """Every grid edge (r0, c0, r1, c1) touching a set of cells."""
    return {e for r, c in cells for e in ((r, c, r, c + 1), (r + 1, c, r + 1, c + 1), (r, c, r + 1, c), (r, c + 1, r + 1, c + 1))}


def flat_uv(shape, key):
    return np.broadcast_to(glass_uv(key, [(0.5, 0.5)])[0], shape[:2] + (2,))


def line(B, front, pts, off=0.0):
    a = np.array(pts, float)
    return B.fascia(front, a[:, 0], a[:, 1], off, normal=True)


def round_path(pts, r=0.35):
    """Chaikin-style corner cut so LED signatures turn instead of snapping."""
    p = np.array(pts, float)
    out = [p[0]]
    for a, b, c in zip(p, p[1:], p[2:]):
        out += [b + (a - b) * r, b + (c - b) * r]
    return np.array(out + [p[-1]])


def frit(b, B, u0, u1, k0, k1, nu=6, nk=1):
    """Black ceramic border printed on the inside of the roof skin, lined towards the cabin."""
    us, ks = np.linspace(u0, u1, nu + 1), np.linspace(k0, k1, nk + 1)
    G = [[B.on_top(u, k) for u in us] for k in ks]
    P, Nn = np.array([[q[0] for q in r] for r in G]), np.array([[q[1] for q in r] for r in G])
    cells = block(range(nk), range(nu))
    b.skin(P, Nn, cells, "black", off=-0.006)
    b.skin(P, Nn, cells, "trim", off=-0.012, flip=True)


def pane(b, B, k0, k1, key):
    """One curved sheet of the roof skin in clean tinted glass, skipping stations that bunch up over the wheel arch."""
    ks = [k0]
    for k in range(k0 + 1, k1):
        if B.S[k, 0, 2] - B.S[ks[-1], 0, 2] > .10 and B.S[k1, 0, 2] - B.S[k, 0, 2] > .05:
            ks.append(k)
    ks.append(k1)
    G, Gn = B.S[ks][:, 1:-1], B.SN[ks][:, 1:-1]
    b.skin(G, Gn, block(range(len(ks) - 1), range(G.shape[1] - 1)), "lens", mat="Car_Glass", uvg=flat_uv(G.shape, key))


LAMP_F = (7, 10, 3, 10)                # rows r0..r1, wrap columns c0..c1
LAMP_R = (8, 10, 3, 10)


def chassis_body(B):
    """Fenders, quarters, haunch decks, sills, cant rails, pillars, glass roof, lamps, wheel wells, calipers, battery tray."""
    b, C, jA, jB, jD, jE, jL = Mesh("Chassis_Body"), B.C, B.jA, B.jB, B.jD, B.jE, B.jL
    a0, a1 = B.col[("s", 2)], B.col[("ar", 0)]
    r0, r1, c0, c1 = LAMP_F
    lamp = block(range(r0, r1), range(c0, c1))
    front = (block(range(7, 11), range(c0, NX)) | block(range(11), range(NX, jA))) - lamp
    q0, q1, _, t1 = LAMP_R
    tail = block(range(q0, q1), range(C - 1 - t1, jE))
    tr_ = B.col[("r", NX - 1)]                                        # the rear bumper starts here
    K = B.kind
    quarter = block((0,), range(jA, a0)) | block(range(4), range(a0, tr_ - 1)) | block(range(4, 13), range(jD, jE))
    quarter |= block((17,), range(jA, jL)) | block((16,), range(jA, jE)) | block(range(13, 16), [j for j in K if K[j] == "dp"])
    quarter -= tail
    bez_f, bez_r = rim_of(lamp), rim_of(tail)
    for M in (ID, MX):
        b.M = M
        b.panel(B.P, B.Nn, front, lambda r, c: "matte" if r == 0 else "paint", depth=0.020, tuck=0.002,
                keep=lambda *e: e in bez_f or e[0] == e[2] == EDGE, lip=lambda r0_, c0_, r1_, c1_: c0_ == c1_ == jA)
        b.panel(B.A, B.AN, quarter, lambda r, c: "matte" if r == 0 else "paint", depth=0.020, tuck=0.002,
                keep=lambda *e: e in bez_r or (e[0] == e[2] and e[0] in (13, 16, 18)),
                lip=lambda r0_, c0_, r1_, c1_: max(c0_, c1_) <= jD and max(r0_, r1_) <= BASE and (r0_, r1_) != (0, 0))
        # Satin-black window surround, pillars and quarter glass
        b.skin(B.A, B.AN, block((15,), [j for j in K if K[j] not in ("dp", "sail")]), "trim")
        b.skin(B.A, B.AN, block((15,), (jA,)), "trim")
        b.skin(B.A, B.AN, block((13, 14), [j for j in K if K[j] in ("bp", "cp")]), "black")
        b.skin(B.A, B.AN, block((13,), [j for j in K if K[j] == "qg"]), "trim")
        b.skin(B.A, B.AN, block((14,), [j for j in K if K[j] == "qg"]), "lens", mat="Car_Glass", uvg=flat_uv(B.A.shape, "side"))
        # Cabin side of everything solid
        js = [jA]
        for j in range(jA + 1, jL + 1):
            if B.A[RAIL, j, 2] - B.A[RAIL, js[-1], 2] > .15 or j == jL:
                js.append(j)
        L, Ln = B.A[np.ix_((HEAD, RAIL, RSTRIP), js)], B.AN[np.ix_((HEAD, RAIL, RSTRIP), js)]
        b.skin(L, Ln, block(range(2), range(len(js) - 1)), "trim", off=-0.012, flip=True)
        for j in [j for j in K if K[j] in ("bp", "cp", "dp") and j < jL]:
            L, Ln = B.A[np.ix_((BASE, HEAD), (j, j + 1))], B.AN[np.ix_((BASE, HEAD), (j, j + 1))]
            b.skin(L, Ln, {(0, 0)}, "trim", off=-0.016, flip=True)
        # --- headlamps: black bowl, twin projectors, clear lens, LED signature standing proud of the lens
        b.recess(B.P, B.Nn, lamp, 0.045, "black", "black")
        b.skin(B.P, B.Nn, lamp, "lens", mat="Headlight_Glass", uvg=flat_uv(B.P.shape, "head"), off=-0.001)
        for xf in (0.655, 0.755, 0.835):
            lo, hi = B.row(True, r0, xf), B.row(True, r1, xf)
            p, n = line(B, True, [(xf, (lo + hi) / 2 - 0.003)], -0.030)
            r = min(0.028, (hi - lo) * 0.36)
            old = b.at(align(p[0], unit(n[0] * (.5, .2, 1) + (0, 0, -1.2))))
            b.lathe([(0.0, r), (0.014, r * 0.96), (0.020, 0)], 7, ["chrome", "lens"])
            b.M = old
        lo = lambda xf, s=.010: (xf, B.row(True, r0, xf) + s)
        hi = lambda xf, s=.011: (xf, B.row(True, r1, xf) - s)
        P, n = line(B, True, np.array([lo(.53, .007), lo(.66), lo(.80), lo(.90), lo(.955), lo(.976, .018), hi(.974, .014), hi(.94), hi(.88)]))
        b.strip(P, n, 0.013, 0.0030, "drl", mat="Car_LED")
        # --- tail lamps: ruby bowl, lens, C-shaped light guide
        b.skin(B.A, B.AN, tail, "red", off=-0.014)
        b.skin(B.A, B.AN, tail, "lens", mat="Taillight_Glass", uvg=flat_uv(B.A.shape, "tail"), off=-0.001)
        for path in tail_paths(B, True):
            P, n = line(B, False, path)
            b.strip(P, n, 0.017, 0.0035, "red", mat="Car_LED")
        # Autopilot repeater blade on the fender
        pts = [B.on_side(.800 + .012 * t, ZN + 1.290 + .050 * t, .001) for t in (-1, -.3, .4, 1)]
        b.strip([p for p, _ in pts], [n for _, n in pts], .024, .009, "trim", taper=.55)
        p, n = B.on_side(.8036, ZN + 1.303, .0095)
        b.decal(p, n + vec(0, 0, .3), (0, 0, -1), .014, .010, "lens")
        # Rear cabin side trim, floor to belt
        x = float(B.halfwidth(0.7, RZ)) - 0.16
        zq = [ZN + DOORS[2] - 0.12, RZ, ZR1 - 0.05, ZT - 0.30]
        xs = [x, x, x, x - 0.10]
        for i in range(3):
            b.face([(xs[i], 0.34, zq[i]), (xs[i + 1], 0.34, zq[i + 1]),
                    (xs[i + 1], float(top_y(zq[i + 1])) + 0.01, zq[i + 1]), (xs[i], float(top_y(zq[i])) + 0.01, zq[i])], "trim", (-1, 0, 0))
        for az, rear in ((FZ, False), (RZ, True)):
            wheel_arch(b, B, az, rear)
    b.M = ID
    # --- cowl panel, wipers, panoramic roof
    U, nu = B.HU, len(B.HU) - 1
    top = [j for j in range(nu) if abs(U[j] + U[j + 1]) / 2 > 0.785]
    b.panel(B.H, B.HN, block(range(len(B.H) - 1), top), "paint", tuck=0.002,
            keep=lambda r0_, c0_, r1_, c1_: r0_ == r1_ or c0_ in (0, nu))
    b.skin(B.H, B.HN, block((len(B.H) - 2,), set(range(nu)) - set(top)), "trim", off=-0.004)
    wipers(b, B)
    kh, kr, nr = B.jH - jA, B.jR - jA, len(B.U) - 1
    pane(b, B, kh, kr, "roof")
    frit(b, B, -.87, .87, kh + .001, B.at_d(HEADER + .095), 6)
    ks = B.at_d(3.34)
    frit(b, B, -.87, .87, ks, kr - 0.03, 6)
    for s in (-1, 1):
        frit(b, B, s * .79, s * .88, B.at_d(HEADER + .095), ks, 1, 4)
    # --- flat battery tray, suspension beams
    fl = ROCKER + 0.02
    b.box((0, fl, (ZF0 + ZN) / 2 + 0.10), (B.half * 1.30, 0.03, ZF0 - ZN - 0.16), "matte")
    b.box((0, fl, 0), (B.half * 1.22, 0.03, ZR1 - ZF0 + 0.02), "matte")
    zm0, zm1 = FZ + ARCH_R + 0.01, RZ - ARCH_R - 0.01
    b.box((0, fl, (zm0 + zm1) / 2), (B.half * 1.80, 0.03, zm1 - zm0), "matte")
    b.box((0, fl + 0.022, (ZR1 + ZT) / 2 - 0.10), (B.half * 1.30, 0.03, ZT - ZR1 - 0.18), "matte")
    for az in (FZ, RZ):
        b.box((0, WHEEL_R - 0.06, az), (B.half * 1.30, 0.07, 0.10), "cast")
    return b


def tail_paths(B, outer):
    """The C: along the top, round the flank end, back along the bottom. The liftgate carries its tapering inner tip."""
    lo = lambda xf, s=.016: (xf, B.row(False, LAMP_R[0], xf) + s)
    hi = lambda xf, s=.016: (xf, B.row(False, LAMP_R[1], xf) - s)
    if outer:
        return [round_path([hi(.742), hi(.86), hi(.968, .018), lo(.968, .022), lo(.86), lo(.742)], .28)]
    return [np.array([hi(.545, .020), hi(.63), hi(.716)]), np.array([lo(.545, .018), lo(.63), lo(.716)])]


def wheel_arch(b, B, az, rear):
    """Flush matte-black arch moulding, sealed wheel-well tub, crimson caliper, hub carrier and damper for one corner."""
    degs = REAR_ARCH if rear else FRONT_ARCH
    path = [(az - ARCH_R, y, -1, 0) for y in (ROCKER, .250, .300)]
    path += [(az - ARCH_R * math.cos(a), WHEEL_R + ARCH_R * math.sin(a), -math.cos(a), math.sin(a)) for a in np.linspace(0, PI, 15)]
    path += [(az + ARCH_R, y, 1, 0) for y in (.300, .250, ROCKER)]
    # The moulding wraps the cut edge of the skin: lip inside the opening, face feathering out onto the paint.
    rows = [[vec(float(B.halfwidth(y + dy * rho, z + dz * rho)) + h, y + dy * rho, z + dz * rho) for z, y, dz, dy in path]
            for rho, h in ((-.007, -.040), (-.007, PROUD), (RING, .0030))]
    for i in range(2):
        for j in range(len(path) - 1):
            dz, dy = path[j][2] + path[j + 1][2], path[j][3] + path[j + 1][3]
            b.face([rows[i][j], rows[i][j + 1], rows[i + 1][j + 1], rows[i + 1][j]], "matte", [(0, -dy, -dz), (1, 0, 0)][i])
    # Tub: follows the skin all the way round, so no light passes between rocker, fender and wheel.
    xi, R2 = B.half * 0.630, ARCH_R + 0.003
    arc = [(az - R2, ROCKER)] + [(az - R2 * math.cos(a), WHEEL_R + R2 * math.sin(a)) for a in np.radians(degs)] + [(az + R2, ROCKER)]
    out = [float(B.halfwidth(y, z)) - 0.006 for z, y in arc]
    for (z0, y0), (z1, y1), x0, x1 in zip(arc, arc[1:], out, out[1:]):
        b.face([(x0, y0, z0), (x1, y1, z1), (xi, y1, z1), (xi, y0, z0)], "matte", (0, WHEEL_R - (y0 + y1) / 2 - 0.02, az - (z0 + z1) / 2))
    b.face([(xi, y, z) for z, y in arc], "matte", (1, 0, 0))
    # Crimson Performance caliper clasping the disc; it stays put while the wheel turns.
    xw, side = TRACK / 2, -1 if rear else 1
    a, r = math.radians(20), WHEEL_R * 0.520
    frame = tr(xw + WHEEL_W * 0.105, WHEEL_R, az) @ rot("X", -math.degrees(a) if side > 0 else math.degrees(a) - 180)
    old = b.at(frame)
    b.box((0, 0, r), (0.078, 0.172, 0.066), "crimson", 0.016)
    b.box((0.0405, 0, r), (0.006, 0.100, 0.020), "white", skip="-x")
    b.M = old
    b.box((xw - 0.07, WHEEL_R, az), (0.10, 0.11, 0.11), "cast")
    b.tube([(xw - 0.09, WHEEL_R + 0.05, az), (xi + 0.05, WHEEL_R + ARCH_R * 0.90, az + 0.02)], 0.028, "cast", 5, caps=False)


def wipers(b, B):
    """Two front arms and blades lying on the glass."""
    for u0, u1, pu in ((-0.74, -0.06, -0.42), (-0.02, 0.66, 0.18)):
        blade = [B.on_top(u, 0.34 + 0.20 * t, 0.012)[0] for t, u in zip((0, .5, 1), (u0, (u0 + u1) / 2, u1))]
        b.tube(blade, 0.0070, "hose", 3)
        piv = B.on_top(pu + 0.20, 0.0, 0.012)[0] + vec(0, 0.0, -0.030)
        b.tube([piv, (piv + blade[1]) / 2 + vec(0, 0.012, 0), blade[1] + vec(0, 0.008, 0)], 0.0080, "trim", 3)


def emblem(b, p, n, h, right, raised=True):
    """The Tesla T as raised chrome: crown arc, shoulders and blade. h = overall height."""
    n = unit(n)
    right = unit(np.asarray(right, float) - n * (np.asarray(right, float) @ n))
    up = np.cross(n, right)
    s = h / 2

    def plate_(pts):
        q = [np.asarray(p) + right * x * s + up * y * s for x, y in pts]
        b.face([v + n * 0.0045 for v in q], "chrome", n)
        c = np.mean(q, 0)
        for i in range(len(q) if raised else 0):
            u, v = q[i], q[(i + 1) % len(q)]
            b.face([u + n * 0.0045, v + n * 0.0045, v - n * 0.003, u - n * 0.003], "chrome", (u + v) / 2 - c)

    bend = lambda x: -.16 * x * x
    for x0, x1 in ((-.98, -.34), (-.34, .34), (.34, .98)):
        plate_([(x0, .84 + bend(x0)), (x1, .84 + bend(x1)), (x1, 1.0 + bend(x1)), (x0, 1.0 + bend(x0))])
    for sg in (-1, 1):
        plate_([(sg * .90, .70 + bend(.9)), (sg * .22, .71), (sg * .20, .44), (sg * .68, .38)])
    plate_([(-.22, .71), (.22, .71), (.0, -1.0)])


def bumper_front(B):
    """Grille-less duckbill nose: recessed lower intake with its vane, air curtains, slim fog lamps, badge."""
    b, C = Mesh("Bumper_Front"), B.C
    o, w = C - 1, 2 * (C - 1)
    full = lambda cs: both({(r, o + c) for r, c in cs}, w)
    cells = block(range(7), range(NX - 1)) | block(range(7, 11), range(LAMP_F[2]))
    intake, curtain, fog = block((2,), range(4)), block((3, 4), (8,)), block((3,), (5, 6))
    holes = intake | curtain | fog
    pocket = rim_of(full(holes))
    b.panel(B.PF, B.NF, full(cells - holes), lambda r, c: "matte" if r < 2 else "paint", depth=0.020,
            lip=lambda *e: e not in pocket, keep=lambda *e: e in pocket)
    b.recess(B.PF, B.NF, full(intake), 0.055, "black", "matte")
    b.recess(B.PF, B.NF, full(curtain), 0.040, "black", "trim")
    b.recess(B.PF, B.NF, full(fog), 0.022, "black", "trim")
    xs = (-.60, -.45, -.30, -.15, 0, .15, .30, .45, .60)
    P, n = line(B, True, [(x, .334) for x in xs], -0.030)              # horizontal aero vane
    b.strip(P, n, 0.022, 0.022, "matte", sink=0.022)
    for M in (ID, MX):
        b.M = M
        P, n = line(B, True, [(x, (B.row(True, 3, x) + B.row(True, 4, x)) / 2) for x in (.752, .805, .858)], -0.012)
        b.strip(P, n, 0.016, 0.006, "drl", mat="Car_LED", sink=0.008)
        P, n = line(B, True, [(x, B.row(True, 1, x) + .004) for x in (.25, .49, .73, .88)], 0.0)
        b.strip(P, n, 0.012, 0.012, "matte")                          # chin splitter bead
    b.M = ID
    p, n = line(B, True, [(0, .733)], 0.001)
    emblem(b, p[0], n[0], 0.082, (-1, 0, 0))
    b.box((0, .50, ZN + 0.20), (B.half * 1.30, 0.11, 0.05), "cast")     # crash beam, seen once the cover is torn off
    return b


def plate(b, p, n, right):
    """Stamped Oregon plate (12 x 6 in) in a slim black frame."""
    n = unit(n)
    m = np.eye(4)
    m[:3, 0], m[:3, 1], m[:3, 2], m[:3, 3] = right, np.cross(n, unit(right)), n, p
    old = b.at(m)
    b.box((0, 0, 0), (0.325, 0.170, 0.012), "trim", skip="-z")
    b.M = old
    b.decal(np.asarray(p) + n * 0.0075, n, right, 0.305, 0.1525, "plate")


def bumper_rear(B):
    """One rounded cover from wheel arch to wheel arch over a clean matte diffuser."""
    b, C = Mesh("Bumper_Rear"), B.C
    w = 2 * (C - 1)
    b.panel(B.PR, B.NR, both(block(range(4), range(C - NX, C - 1)), w), lambda r, c: "matte" if r < 2 else "paint", depth=0.020)
    for M in (ID, MX):
        b.M = M
        P, n = line(B, False, [(x, .478 - .02 * (x - .6)) for x in (.62, .70, .78, .85)])
        b.strip(P, n, 0.022, 0.003, "red")
        for x in (.14, .38):                                           # diffuser strakes
            p = B.fascia(False, x, .320)
            b.box(p + vec(0, -.035, -.070), (0.012, 0.085, 0.120), "matte")
    b.M = ID
    b.box((0, 0.52, ZT - 0.20), (B.half * 1.30, 0.11, 0.05), "cast")
    return b


def hood_panel(B):
    """Sculpted bonnet between the fender crests, on its cowl hinge, with inner frame and hinges."""
    b = Mesh("Hood")
    U = B.HU
    js = [j for j in range(len(U)) if abs(U[j]) < 0.79]
    zs = B.H[:, -1, 2]
    last = len(zs) - 2                                                 # the cowl station
    ks = [0]
    for k in range(1, last):
        if zs[k] - zs[ks[-1]] > (0.030 if zs[k] - zs[0] < 0.20 else 0.130) and zs[last] - zs[k] > 0.05:    # dense where the nose rolls over
            ks.append(k)
    ks.append(last)
    G, Gn = B.H[np.ix_(ks, js)], B.HN[np.ix_(ks, js)]
    b.panel(G, Gn, block(range(len(ks) - 1), range(len(js) - 1)), "paint", depth=0.020)
    I, In = G[::3, ::2].copy(), Gn[::3, ::2]
    if (len(ks) - 1) % 3:
        I, In = np.concatenate([I, G[-1:, ::2]]), np.concatenate([In, Gn[-1:, ::2]])
    b.skin(I, In, block(range(len(I) - 1), range(I.shape[1] - 1)), "trim", off=-0.020, flip=True)
    for j in (0, -1):
        p = G[-1, j] * (.94, 1, 1)
        b.box((p[0], p[1] - 0.034, p[2] - 0.05), (0.035, 0.022, 0.10), "cast")
    return b, vec(0, float(G[-1, len(js) // 2, 1]), float(G[-1, 0, 2]))


def trunk_tailgate(B):
    """Liftgate: backlight, hatch lip with carbon ducktail, lower skin, inner tail lamps, plate pocket, badges."""
    b, C = Mesh("Trunk_Tailgate"), B.C
    w, jA = 2 * (C - 1), B.jA
    kr, kl, K, nu = B.jR - jA, B.jL - jA, len(B.S), len(B.U) - 1
    b.panel(B.S, B.SN, block(range(kl, K - 1), range(nu)), "paint", keep=lambda a, c, d, e: a == d == K - 1)
    pane(b, B, kr, kl, "rear")
    frit(b, B, -.87, .87, kr + .03, B.at_d(3.52), 6)
    k2 = B.at_d(4.41)
    frit(b, B, -.87, .87, k2, kl, 6)
    for s in (-1, 1):
        frit(b, B, s * .79, s * .88, B.at_d(3.52), k2, 1, 4)
    r0, r1, c0, _ = LAMP_R
    lamp = {(r, C - 2 - c) for r in range(r0, r1) for c in range(c0, RC)}
    pocket = both({(r, C - 2 - c) for r in (5, 6) for c in range(2)}, w)
    lower = {(r, C - 2 - c) for r in range(4, 11) for c in range(RC)}
    rim = rim_of(pocket)
    b.panel(B.PR, B.NR, both(lower - lamp, w) - pocket, "paint", depth=0.020, keep=lambda *e: e in rim or e[0] == e[2] == EDGE,
            lip=lambda *e: e not in rim)
    b.recess(B.PR, B.NR, pocket, 0.022, "paint", "paint")
    b.skin(B.PR, B.NR, both(lamp, w), "red", off=-0.014)
    b.skin(B.PR, B.NR, both(lamp, w), "lens", mat="Taillight_Glass", uvg=flat_uv(B.PR.shape, "tail"), off=-0.001)
    for M in (ID, MX):
        b.M = M
        for path in tail_paths(B, False):
            P, n = line(B, False, path)
            b.strip(P, n, 0.017, 0.0035, "red", mat="Car_LED")
    b.M = ID
    # Carbon-fibre ducktail: a lip section swept along the trailing edge, feathering out at both ends
    xs = np.linspace(-XF[RC] * .985, XF[RC] * .985, 13)
    rows = [[], [], [], []]
    for x in xs:
        e, n = line(B, False, [(x, B.row(False, EDGE, x))])
        h = unit(n[0] * (1, 0, 1))
        f = 1 - .75 * abs(x / XF[RC]) ** 5
        for r, (back, up) in zip(rows, ((-.066, .0265), (.024 * f, .008 + .020 * f), (.028 * f, .002 + .014 * f), (.006, -.014))):
            r.append(e[0] + h * back + vec(0, up, 0))
    for i, f in enumerate(((0, 1, -.1), (0, .2, 1), (0, -1, .4))):
        for j in range(12):
            b.face([rows[i][j], rows[i][j + 1], rows[i + 1][j + 1], rows[i + 1][j]], "carbon", f)
    for j, sg in ((0, -1), (12, 1)):
        b.face([r[j] for r in rows], "carbon", (sg, 0, 0))
    # Plate under its hooded garnish, badge, script
    p, n = line(B, False, [(0, .800)], -0.014)
    plate(b, p[0], n[0], (1, 0, 0))
    P, n = line(B, False, [(x, .8935) for x in (-.33, -.17, 0, .17, .33)])
    b.strip(P, n, 0.016, 0.010, "black", taper=0.3)
    p, n = line(B, False, [(0, .990)], 0.001)
    emblem(b, p[0], n[0], 0.070, (1, 0, 0))
    p, n = line(B, False, [(.500, .893)], 0.003)
    b.decal(p[0], n[0], (1, 0, 0), 0.120, 0.034, "dual")
    # Inner trim
    q = [B.fascia(False, x, y) - vec(0, 0, 0.075) for y in (.70, 1.055) for x in (-0.64, 0.64)]
    b.face([q[0], q[1], q[3], q[2]], "trim", (0, 0, -1))
    for s in (-1, 1):
        t0, t1 = B.on_top(s * .84, B.at_d(3.60), -0.03)[0], B.on_top(s * .84, B.at_d(4.32), -0.04)[0]
        b.tube([t0, t1], 0.010, "hose", 4, caps=False)
    return b, B.S[kr, nu // 2].copy()


def door(B, name, side, rear):
    """Door skin up over the shoulder, frameless glass, black belt moulding, flush handle, inner card; the front ones carry a mirror."""
    b = Mesh(name)
    b.M = MX if side < 0 else ID
    jA, jB, jD = B.jA, B.jB, B.jD
    if rear:                                                          # the shut line arcs round the wheel opening
        cells = block(range(1, 13), range(jB, B.col[("s", 2)])) | block(range(4, 13), range(B.col[("s", 2)], jD))
    else:
        cells = block(range(1, 13), range(jA, jB))
    b.panel(B.A, B.AN, cells, "paint", depth=0.022, keep=lambda r0, c0, r1, c1: r0 == r1 == BASE)
    mine = ("rg",) if rear else ("sail", "fg")
    js = [j for j, k in B.kind.items() if k in mine]
    b.skin(B.A, B.AN, block((13,), js), "trim")
    b.skin(B.A, B.AN, block((14,), [j for j in js if B.kind[j] == "sail"]), "trim")
    b.skin(B.A, B.AN, block((14,), [j for j in js if B.kind[j] != "sail"]), "lens", mat="Car_Glass", uvg=flat_uv(B.A.shape, "side"))
    z0, z1 = ZN + DOORS[1 if rear else 0], ZN + (DOORS[1] if not rear else OVERHANG + WHEELBASE - ARCH_R)
    # Flush L-shaped handle in satin black: long blade, thumb pad at its leading end
    zh = ZN + (3.300 if rear else 2.300)
    yh = float(B.char(zh)) + 0.052
    pts = [B.on_side(yh + .004 * t, zh + .110 * t, 0) for t in (-1, -.33, .33, 1)]
    b.strip([p for p, _ in pts], [n for _, n in pts], .024, .0035, "trim")
    pts = [B.on_side(yh - .004, zh + t, 0) for t in (-.110, -.056)]
    b.strip([p for p, _ in pts], [n for _, n in pts], .040, .0045, "trim")
    if not rear:
        mirror(b, B)
    # Inner card: armrest, speaker, pull
    zm, ln = (z0 + z1) / 2, z1 - z0
    xi = float(B.width(0.62, zm)) - 0.085
    yb, yt = ROCKER + 0.085, float(top_y(zm)) + 0.016
    xt = B.cabin_x(yt, zm) - 0.030
    za, zb = z0 + 0.004, z1 - 0.004
    mid = yb * 0.45 + yt * 0.55
    lo, hi = mid - .075, mid + .070                                    # white insert behind the armrest, plain grain
    xh = xi + (xt - xi) * (hi - mid) / (yt - mid)
    grain = tile_uv("seat", [(.02, .02), (.02, .98), (.18, .98), (.18, .02)])
    for x0, y0, x1, y1, k in ((xi, yb, xi, lo, "leather"), (xi, lo, xh, hi, "seat"), (xh, hi, xt, yt, "leather")):
        b.face([(x0, y0, za), (x0, y0, zb), (x1, y1, zb), (x1, y1, za)], k, (-1, 0.1, 0), uv=grain if k == "seat" else None)
    b.face([(xt, yt, za), (xt, yt, zb), (xt + 0.035, yt, zb), (xt + 0.035, yt, za)], "trim", (0, 1, 0))
    b.box((xi - 0.030, mid, zm + 0.04), (0.075, 0.050, ln * 0.52), "leather", skip="+x")
    b.box((xi - 0.030, mid + 0.027, zm - 0.04), (0.045, 0.006, 0.12), "chrome", skip="-y")
    old = b.at(tr(xi + 0.004, yb + 0.12, za + 0.16) @ rot("Y", 180))
    b.lathe([(0.007, 0.070), (0.003, 0)], 6, "hose")
    b.M = old
    return b


def mirror(b, B):
    """Low sculpted mirror on the door shoulder: domed painted cap, black underside and stalk, reflective glass."""
    z, hw, hh = ZN + 1.660, 0.112, 0.066
    j = B.jA + 1
    yb = float(B.A[BASE, j, 1])
    cx, cy = MIRRORS / 2 - hw, yb + 0.088
    a = np.linspace(0, 2 * PI, 11)[:-1]
    sup = np.stack([np.sign(np.cos(a)) * np.abs(np.cos(a)) ** 0.72, np.sign(np.sin(a)) * np.abs(np.sin(a)) ** 0.72], -1)
    rings = []
    for k, dz in ((0.50, -0.072), (0.85, -0.046), (1.0, 0.006), (0.97, 0.044)):
        rings.append(np.stack([cx + sup[:, 0] * hw * k, cy + sup[:, 1] * hh * k - 0.10 * dz, z + dz + 0.14 * sup[:, 0] * hw], -1))
    c = vec(cx, cy, z)
    inv = vec(hw ** -2, hh ** -2, 0.085 ** -2)
    b.face(rings[0], "paint", nrm=unit((rings[0] - c) * inv))
    for A, Z in zip(rings, rings[1:]):
        for i in range(10):
            k = (i + 1) % 10
            q = np.array([A[i], A[k], Z[k], Z[i]])
            b.face(q, "paint" if sup[i, 1] + sup[k, 1] > -1.0 else "trim", nrm=unit((q - c - 0.14 * (q[:, :1] - cx) * (0, 0, 1)) * inv))
    inner = c + (rings[3] - c) * (0.90, 0.87, 1.0)
    for i in range(10):
        k = (i + 1) % 10
        b.face([rings[3][i], rings[3][k], inner[k], inner[i]], "trim", (0, 0, 1))
    b.face(inner - (0, 0, 0.004), "chrome", (0, 0, 1))
    x0 = B.cabin_x(yb + .01, z) - 0.012
    b.box(((x0 + cx - hw * .4) / 2, yb + 0.030, z + 0.002), (cx - hw * .4 - x0, 0.022, 0.066), "trim", xf=rot("Z", 10), skip="+x-x")


def windshield(B):
    b = Mesh("Windshield")
    nu, kh = len(B.U) - 1, B.jH - B.jA
    pane(b, B, 0, kh, "shield")
    frit(b, B, -.87, .87, B.at_d(HEADER - .055), kh - .001, 6)
    frit(b, B, -.87, .87, 0.0, 0.22, 6)
    for s in (-1, 1):
        frit(b, B, s * .82, s * .88, 0.22, B.at_d(HEADER - .055), 1, 3)
    frit(b, B, -.11, .11, B.at_d(HEADER - .150), B.at_d(HEADER - .055), 2)         # Autopilot camera shroud
    return b, B.S[0, nu // 2].copy()


def wheel(name, side):
    """Low-profile tyre with a real tread, 20-inch ten-blade turbine alloy, cross-drilled disc. Origin at the axle centre."""
    b = Mesh(name)
    b.M = MX if side < 0 else ID
    wr, hw = WHEEL_R, WHEEL_W / 2
    S = 28                                        # multiple of 4: a vertex sits exactly at the contact patch
    rim = wr * 0.762

    def rubber(i, j):
        v0, v1 = ((0, 1), (0, 1), (0.94, 1), (1, .45), (.45, 0))[i]
        u0, u1 = (j % 7) / 7, (j % 7 + 1) / 7
        return tile_uv("tread" if i in (1, 2) else "sidewall", [(u0, v0), (u1, v0), (u1, v1), (u0, v1)])

    b.lathe([(-hw * .96, rim), (-hw * .80, wr), (hw * .76, wr), (hw * .92, wr * .975), (hw, wr * .880), (hw * .88, rim)],
            S, ["sidewall", "tread", "tread", "sidewall", "sidewall"], rubber)
    b.lathe([(hw * .88, rim), (hw * .84, rim * .940), (-hw * .55, rim * .90)], S, ["alloy", "trim"])
    # Ventilated disc: drilled face, finned edge
    rr, xr = wr * 0.560, hw * 0.20
    ang = 2 * PI * np.arange(15) / 14
    f = lambda i, j: tile_uv("rotor", [(0.5 + 0.49 * q * math.cos(t), 0.5 + 0.49 * q * math.sin(t))
                                       for q, t in ((1, ang[j]), (1, ang[j + 1]), (.25, ang[j + 1]), (.25, ang[j]))])
    b.lathe([(xr, rr), (xr, rr * .25)], 14, "rotor", f)
    b.lathe([(xr - 0.026, rr), (xr, rr)], 14, "cast")
    # Ten swept turbine blades: the leading edge stands proud, the trailing edge dives into the wheel
    x_hub, x_rim = hw * 0.66, hw * 0.84
    for k in range(10):
        a0 = k * 2 * PI / 10 + PI / 2
        secs = []
        for t in (0.0, 0.35, 0.68, 1.0):
            r = wr * 0.125 + (rim * 0.955 - wr * 0.125) * t
            a = a0 + 0.34 * t ** 1.25
            x = x_hub + (x_rim - x_hub) * t ** 1.5
            w = 0.034 + 0.050 * t ** 1.15
            rad, tan = vec(0, math.sin(a), math.cos(a)), vec(0, math.cos(a), -math.sin(a))
            secs.append([rad * r - tan * w * .58 + (x - .034, 0, 0), rad * r - tan * w * .50 + (x, 0, 0), rad * r - tan * w * .22 + (x + .001, 0, 0),
                         rad * r + tan * w * .50 + (x - .010 - .016 * t, 0, 0)])
        for A, Z in zip(secs, secs[1:]):
            tan = unit(A[3] - A[0])
            for i, (fc, kk) in enumerate(((-tan + (0.4, 0, 0), "trim"), ((1, 0, 0), "alloy"), (tan * .3 + (1, 0, 0), "alloy"))):
                b.face([A[i], A[i + 1], Z[i + 1], Z[i]], kk, fc)
    b.lathe([(x_hub - .030, wr * .200), (x_hub + .003, wr * .170), (x_hub + .007, wr * .085), (x_hub + .014, 0)], 10,
            ["trim", "alloy", "black"])
    return b


# =============================================================================
# CABIN, FRUNK, AIRBAGS
# =============================================================================

def seat_shell(b, x, y, z, half, lean, ridges, n_across, height):
    """One upholstered surface from knee roll to shoulder, two-tone: white faces, black bolster flanks and back.
    ridges: (position across -1..1, height, width) of every bolster."""
    path = [(-.290, -.075), (-.255, .020), (-.090, .006), (.105, -.010), (.190, .028), (.218, .170), (.250, height * .62), (.298, height * .93), (.325, height)]
    path = np.array([(dz + max(dy, 0) * lean, dy) for dz, dy in path])
    t, bench = np.linspace(-1, 1, n_across), n_across > 9
    d = unit(np.gradient(path, axis=0))
    nr = np.stack([-d[:, 1], d[:, 0]], -1)                      # towards the occupant
    lift = sum(h * np.exp(-((t - c) / w) ** 2) for c, h, w in ridges) - 0.022 * (np.abs(t) > 0.99)
    P = np.zeros((len(path), n_across, 3))
    for i, (dz, dy) in enumerate(path):
        f = 1.0 if 0 < i < len(path) - 1 else 0.55
        narrow = 1 - 0.14 * max(0, (dy - height * .5) / (height * .5)) ** 2
        P[i] = np.stack([x + t * half * narrow, y + dy + nr[i, 1] * lift * f, z + dz + nr[i, 0] * lift * f], -1)
    Nn = grid_normals(P)
    if Nn[2, n_across // 2, 1] < 0:
        Nn = -Nn
    R, Cn = P.shape[:2]
    u, v = np.meshgrid(np.linspace(0, 1, Cn), np.linspace(0, 1, R))
    uvg = tile_uv("seat", np.stack([u.ravel(), v.ravel()], -1)).reshape(R, Cn, 2)
    if bench:                                                   # one full tile per place
        per = (Cn - 1) // 3
        for i in range(R - 1):
            for j in range(Cn - 1):
                uv = tile_uv("seat", [((j % per + a) / per, (i + e) / (R - 1)) for e, a in ((0, 0), (0, 1), (1, 1), (1, 0))])
                ix = ((i, j), (i, j + 1), (i + 1, j + 1), (i + 1, j))
                b.face([P[q] for q in ix], "seat", nrm=np.array([Nn[q] for q in ix]), uv=uv)
    else:
        b.skin(P, Nn, block(range(R - 1), range(Cn - 1)), "seat", uvg=uvg)
    Q = P[:, [0, -1]].copy()
    Q[:, :, 1] += nr[:, None, 1] * -0.10
    Q[:, :, 2] += nr[:, None, 0] * -0.10
    for j, c, sg in ((0, 0, -1), (1, -1, 1)):
        for i in range(R - 1):
            b.face([P[i, c], P[i + 1, c], Q[i + 1, j], Q[i, j]], "leather", (sg, 0, 0))
    for i in (3, 5, 7):
        k = min(i + 2, R - 1)
        b.face([Q[i, 0], Q[i, 1], Q[k, 1], Q[k, 0]], "leather", (0, -nr[i, 1], -nr[i, 0]))
    b.face([P[-1, 0], P[-1, -1], Q[-1, 1], Q[-1, 0]], "leather", (0, 1, 0))
    return vec(x, y + path[-1, 1], z + path[-1, 0] + 0.045)


def headrest(b, p, w=0.25, h=0.155):
    b.box(p + (0, 0.02, 0), (0.12, 0.07, 0.012), "trim", skip="+y-y-x+x")
    b.box(p + (0, 0.030 + h / 2, 0.004), (w, h, 0.088), "seat", 0.034, rot("X", 8))


def cabin_frame(B):
    """Shared cabin anchor points: dash, wheel hub, seats."""
    zw = ZN + WHEEL_D
    bt = float(top_y(B.zA)) - 0.010
    return {"zw": zw, "bt": bt, "xd": -.385, "hub": vec(-.385, bt - 0.060, zw), "tilt": 24, "floor": ROCKER + 0.055, "ci": B.cabin_x(bt + 0.06, zw - .12) - 0.050}


def interior_cabin(B):
    """Minimalist cabin: full-width walnut dash, floating 15-inch screen, three-spoke wheel, low console, five contoured seats."""
    b = Mesh("Interior_Cabin")
    q = cabin_frame(B)
    zA, zw, bt, xd, fl, ci = B.zA, q["zw"], q["bt"], q["xd"], q["floor"], q["ci"]
    zg = ZT - 0.24
    b.face([(-ci, fl, zA), (ci, fl, zA), (ci, fl, RZ - 0.42), (-ci, fl, RZ - 0.42)], "carpet", (0, 1, 0))
    zf, xk = zA - 0.055, float(B.width(0.62, zA)) - 0.100                             # toe board and kick panels
    b.face([(-xk, fl, zf), (xk, fl, zf), (xk, bt - .06, zf), (-xk, bt - .06, zf)], "carpet", (0, 0, 1))
    for sg in (-1, 1):
        b.face([(sg * xk, fl, zf), (sg * xk, fl, zA), (sg * xk, bt - .02, zA), (sg * xk, bt - .06, zf)], "carpet", (-sg, 0, 0))
    ys, zs, zr = SEAT_Y, ZN + SEAT_D, ZN + REAR_D
    yd, xg = ys + 0.10, B.half * 0.76
    b.face([(-xg, yd, zr + 0.28), (xg, yd, zr + 0.28), (xg * 0.90, yd, zg), (-xg * 0.90, yd, zg)], "carpet", (0, 1, 0))
    b.face([(-xg, ys + .60, zr + .54), (xg, ys + .60, zr + .54), (xg * .92, B.P[EDGE, -1, 1] - .05, zg), (-xg * .92, B.P[EDGE, -1, 1] - .05, zg)],
           "trim", (0, 1, 0))                                                         # luggage cover
    # Dash: low lofted section in soft black with the full-width air slot and the walnut plank
    zd = zw - 0.19
    prof = [(zA - 0.13, bt - 0.020), (zA + 0.12, bt + 0.004), (zd - 0.07, bt + 0.006), (zd - 0.008, bt - 0.006), (zd, bt - 0.022), (zd - 0.022, bt - 0.026),
            (zd - 0.022, bt - 0.044), (zd + 0.008, bt - 0.048), (zd - 0.012, bt - 0.118), (zd - 0.050, bt - 0.135), (zd - 0.075, bt - 0.290), (zd - 0.140, bt - 0.390)]
    xs = np.array([-1, -.62, -.20, .20, .62, 1]) * ci
    zoff = lambda x: -0.050 * (abs(x) / ci) ** 3
    P = np.array([[(x, y, z + zoff(x)) for x in xs] for z, y in prof])
    fc = [(0, 1, 0), (0, 1, .1), (0, 1, .4), (0, .5, 1), (0, -1, 0), (0, 0, 1), (0, 1, 0), None, (0, -1, 0), (0, -.1, 1), (0, -.3, 1)]
    for i, f in enumerate(fc):
        for j in range(5):
            pts = [P[i, j], P[i, j + 1], P[i + 1, j + 1], P[i + 1, j]]
            if f is None:
                u0, u1 = (x / (2 * ci) + 0.5 for x in xs[j:j + 2])
                b.face(pts, "wood", (0, .2, 1), uv=tile_uv("wood", [(u0, .30), (u1, .30), (u1, .14), (u0, .14)]))
            else:
                b.face(pts, "black" if i in (4, 5, 6) else "leather", f)
    # Floating 15-inch landscape touchscreen on its stalk
    yc, zc = bt + 0.000, zd + 0.075
    b.box((0, yc, zc), (0.352, 0.222, 0.014), "black", 0.005, xf=rot("X", -7))
    n = vec(0, math.sin(math.radians(7)), math.cos(math.radians(7)))
    b.decal(vec(0, yc, zc) + n * 0.0078, n, (1, 0, 0), 0.338, 0.208, "screen", mat="Car_LED")
    b.box((0, yc - 0.045, zc - 0.045), (0.070, 0.060, 0.080), "trim", skip="-z+z")
    # Steering wheel: thick rim, airbag boss, three compact spokes, scroll buttons, stalks
    old = b.at(tr(*q["hub"]) @ rot("X", -q["tilt"]))
    a = 2 * PI * np.arange(16) / 16
    b.tube(np.stack([0.178 * np.cos(a), 0.170 * np.sin(a), 0 * a], -1), 0.0165, "leather", 4, closed=True)
    b.box((0, -0.004, -0.012), (0.150, 0.098, 0.040), "leather", 0.018)
    for deg in (2, 178, 270):
        c = vec(math.cos(math.radians(deg)), math.sin(math.radians(deg)), 0)
        b.box(c * 0.118 + (0, 0, -0.010), (0.110, 0.040 if deg != 270 else .030, 0.014), "trim", 0.0, rot("Z", deg))
    for sg in (-1, 1):
        b.box((sg * 0.098, 0.003, 0.002), (0.016, 0.022, 0.014), "chrome", skip="-z")
    b.tube([(0, 0, -0.03), (0, 0, -0.20)], 0.034, "trim", 6, caps=False)
    b.box((0, 0.02, -0.060), (0.30, 0.014, 0.012), "hose")
    b.M = old
    emblem(b, q["hub"] + rot("X", -q["tilt"])[:3, :3] @ vec(0, 0, .0095), rot("X", -q["tilt"])[:3, :3] @ vec(0, 0, 1), 0.030, (1, 0, 0), False)
    for dx, w, k in ((-.06, .045, "chrome"), (.06, .070, "chrome")):                  # brake and accelerator
        b.box((xd + dx, fl + .17, zA + .16), (w, .085, .012), k, xf=rot("X", -28), skip="-z")
    # Centre console: one low unbroken volume with walnut lid, phone tray, cup holders, armrest
    yk = ys - 0.015
    z0, z1 = zd - 0.10, zs + 0.30
    b.box((0, (fl + yk) / 2, (z0 + z1) / 2), (0.225, yk - fl, z1 - z0), "leather", skip="-y")
    b.face([(-.098, yk + .002, zd + .02), (.098, yk + .002, zd + .02), (.098, yk + .002, zd + .20), (-.098, yk + .002, zd + .20)], "black", (0, 1, 0))
    b.face([(-.098, yk + .003, zd + .21), (.098, yk + .003, zd + .21), (.098, yk + .003, zd + .36), (-.098, yk + .003, zd + .36)], "wood", (0, 1, 0),
           uv=tile_uv("wood", [(.1, .5), (.5, .5), (.5, .8), (.1, .8)]))
    for x in (-0.048, 0.048):
        old = b.at(tr(x, yk + 0.002, zd + .425) @ rot("Z", 90))
        b.lathe([(0, 0.041), (0.004, 0.036), (0.001, 0)], 8, ["chrome", "hose"])
        b.M = old
    b.box((0, yk + 0.030, zs + 0.13), (0.205, 0.066, 0.30), "seat", 0.022, skip="-y")
    b.box((0, yk - 0.075, z1 + .004), (0.150, 0.095, 0.010), "black", skip="-z")      # rear touchscreen
    # Seats
    bolster = ((-.72, .048, .22), (.72, .048, .22))
    for x in (-.385, .385):
        top = seat_shell(b, x, ys, zs, 0.250, 0.30, bolster, 7, 0.600)
        headrest(b, top)
        b.box((x, (fl + ys) / 2 - 0.05, zs - 0.03), (0.40, ys - fl - 0.10, 0.40), "trim", skip="-y+y")
    places = ((-1, .034, .16), (-.333, .030, .15), (.333, .030, .15), (1, .034, .16))
    top = seat_shell(b, 0, ys + 0.030, zr, B.half * 0.700, 0.34, places, 10, 0.55)
    for x in (-.44, 0, .44):
        headrest(b, top + (x, -0.022, 0), 0.23, .125)
    b.face([(-.6, fl, zr - .27), (.6, fl, zr - .27), (.6, ys - .06, zr - .28), (-.6, ys - .06, zr - .28)], "carpet", (0, 0, -1))
    # Belts on the B-pillars and the frameless rearview mirror
    for sg in (-1, 1):
        p = (B.A[HEAD, B.jB - 1] + B.A[HEAD, B.jB + 1]) / 2 + (-0.050, -0.04, 0)
        A_, Z_ = p * (sg, 1, 1), vec(sg * B.half * 0.69, ys - 0.05, zs + 0.24)
        b.face([A_ - (0, 0, .024), A_ + (0, 0, .024), Z_ + (0, 0, .024), Z_ - (0, 0, .024)], "hose", (-sg, 0, 0))
    p = B.on_top(0.0, B.at_d(HEADER - .13), -0.050)[0]
    b.box(p + (0, -0.030, 0.030), (0.235, 0.062, 0.022), "trim", 0.009, rot("X", 8))
    b.decal(p + (0, -0.030, 0.0420), (0, -0.14, 1), (1, 0, 0), 0.216, 0.046, "chrome")
    b.tube([p + (0, 0.040, -0.01), p + (0, -0.02, 0.02)], 0.012, "trim", 4, caps=False)
    return b


def engine_bay(B):
    """The frunk: moulded luggage tub, trim deck out to the fenders, cowl panel, reservoirs, towers, front drive unit."""
    b = Mesh("Engine_Bay")
    zA, z0, fl = B.zA - 0.075, ZN + 0.30, ROCKER + 0.06
    w, hy = B.half * 0.625, float(top_y(FZ)) - 0.095
    hc = float(top_y(ZN + 0.28)) - 0.105
    deck = lambda z: hc + (hy - hc) * (z - z0) / (zA - z0)
    b.face([(-w, fl, zA), (w, fl, zA), (w, hy, zA), (-w, hy, zA)], "trim", (0, 0, -1))
    # Deck ring: nose lip, both flanks, cowl
    out = [B.fascia(True, x, hc - 0.02) + (0, 0, 0.035) for x in (0, .25, .49, .73, .88, .93)]
    inn = [vec(min(x * .56, .40), hc - 0.02, z0 + .02) for x in (0, .25, .49, .73, .88, .93)]
    for z in np.linspace(z0 + .05, zA, 5):
        y = deck(z) - 0.02
        out.append(vec(float(B.halfwidth(y, z)) - 0.025, y, z))
        inn.append(vec(.40, y, min(z, zA - .30)))
    for M in (ID, MX):
        b.M = M
        for i in range(len(out) - 1):
            b.face([out[i], out[i + 1], inn[i + 1], inn[i]], "trim", (0, 1, 0))
    b.M = ID
    zc1, yt = zA - .30, deck(zA) - .02
    b.face([(-.40, yt, zc1), (.40, yt, zc1), (.40, yt, zA), (-.40, yt, zA)], "trim", (0, 1, 0))
    b.box((0, yt + .012, (zc1 + zA) / 2 + .02), (.74, .030, .20), "trim", .010, skip="-y")                 # cowl service cover
    # Tub: carpeted floor, moulded walls with a rolled rim
    yf, za, zb = ROCKER + .16, z0 + .05, zc1
    yn = deck(za) - .02
    b.face([(-.34, yf, za + .05), (.34, yf, za + .05), (.34, yf, zb - .03), (-.34, yf, zb - .03)], "carpet", (0, 1, 0))
    for pts, f in (([(-.34, yf, za + .05), (.34, yf, za + .05), (.40, yn, za - .03), (-.40, yn, za - .03)], (0, 0, 1)),
                   ([(-.34, yf, zb - .03), (.34, yf, zb - .03), (.40, yt, zb), (-.40, yt, zb)], (0, 0, -1)),
                   ([(.34, yf, za + .05), (.34, yf, zb - .03), (.40, yt, zb), (.40, yn, za - .03)], (-1, 0, 0)),
                   ([(-.34, yf, za + .05), (-.34, yf, zb - .03), (-.40, yt, zb), (-.40, yn, za - .03)], (1, 0, 0))):
        b.face(pts, "carpet", f)
    b.tube([(-.40, yn + .004, za - .03), (.40, yn + .004, za - .03), (.40, yt + .004, zb), (-.40, yt + .004, zb)], .010, "hose", 5, closed=True)
    emblem(b, vec(0, (yf + yt) / 2 + .04, zb - .022), (0, .1, -1), .070, (-1, 0, 0), False)
    for sg in (-1, 1):
        old = b.at(tr(sg * (w - 0.02), hy - 0.075, FZ + 0.04) @ rot("Z", 90))                               # strut towers
        b.lathe([(-0.18, .100), (0.060, .088), (.078, .030), (.092, 0)], 8, ["cast", "cast", "chrome"])
        b.M = old
    old = b.at(tr(.52, yt + .002, zA - .12) @ rot("Z", 90))                                                 # washer filler
    b.lathe([(0, .032), (.022, .030), (.022, 0)], 7, "blue")
    b.M = old
    b.box((-.52, yt - .004, zA - .13), (.16, .030, .13), "black", .008, skip="-y")                          # 12 V battery cover
    b.box((-.56, yt + .016, zA - .13), (.05, .012, .03), "crimson", skip="-y")
    # Front drive unit, half shafts, coolant pack, hoses: seen from underneath or once the nose is gone
    old = b.at(tr(-.24, WHEEL_R + .01, FZ + .10))
    b.lathe([(0, 0), (0, .105), (.03, .125), (.30, .125), (.33, .100), (.48, .085), (.48, 0)], 8, "cast")
    b.M = old
    b.box((.02, WHEEL_R + .08, FZ + .22), (.34, .12, .16), "cast")
    for sg in (-1, 1):
        b.tube([(sg * .22, WHEEL_R, FZ), (sg * (TRACK / 2 - .14), WHEEL_R, FZ)], .020, "trim", 6, caps=False)
    b.box((0, fl + .14, z0 - .03), (w * 1.55, .24, .045), "matte")
    b.tube([(.24, fl + .20, z0), (.44, fl + .18, z0 + .16), (.30, WHEEL_R + .06, FZ + .02)], .019, "hose", 5, caps=False)
    b.tube([(-.24, fl + .20, z0), (-.44, fl + .18, z0 + .16), (-.20, WHEEL_R + .08, FZ + .02)], .019, "hose", 5, caps=False)
    return b


def pillow(b, c, r, nu, nv, seed):
    """Inflated, seam-puckered airbag cushion."""
    ph = np.random.default_rng(seed).uniform(0, 6, 3)
    P = []
    for j in range(nv + 1):
        v = PI * j / nv
        row = []
        for i in range(nu):
            u = 2 * PI * i / nu
            k = 1 + 0.045 * math.sin(3 * u + ph[0]) * math.sin(v) + 0.05 * abs(math.sin(5 * u + ph[1])) * math.sin(v) ** 2 - 0.04 * abs(math.cos(4 * v + ph[2]))
            sq = max(math.sin(v), 0) ** 0.7
            row.append(vec(r[0] * sq * math.cos(u) * k, r[1] * sq * math.sin(u) * k, r[2] * math.cos(v)) + c)
        P.append(row)
    for j in range(nv):
        for i in range(nu):
            k = (i + 1) % nu
            q = [P[j][i], P[j][k], P[j + 1][k], P[j + 1][i]]
            b.face(q[1:] if j == 0 else (q[:3] if j == nv - 1 else q), "nylon", np.mean(q, 0) - c)


def airbags(B):
    """Fully inflated SRS bags; the runtime hides them until a crash and scales them out of their pivots."""
    q = cabin_frame(B)
    hub = q["hub"] + vec(0, 0.02, 0.02)
    d = Mesh("Airbag_Driver")
    pillow(d, hub + vec(0, 0.035, 0.115), (0.27, 0.26, 0.120), 8, 5, 31)
    pv = vec(.385, q["bt"] - 0.02, q["zw"] - 0.22)
    p = Mesh("Airbag_Passenger")
    pillow(p, pv + vec(0, 0.09, 0.20), (0.31, 0.24, 0.19), 8, 5, 32)
    c = Mesh("Airbag_Curtain")
    top = B.A[HEAD, [B.jA + 2, B.jH, B.jB - 1, B.jB + 2, B.col[("ar", AR_DOOR - 1)]]]
    for M in (ID, MX):
        c.M = M
        secs = []
        for i, t in enumerate(top):
            puff = 0.050 if 0 < i < len(top) - 1 else 0.022
            secs.append([t + vec(-0.085 + puff * math.cos(a), -0.19 + 0.19 * math.sin(a), 0) for a in np.linspace(0, 2 * PI, 7)[:-1]])
        for A, Z in zip(secs, secs[1:]):
            mid = (np.mean(A, 0) + np.mean(Z, 0)) / 2
            for i in range(6):
                f = [A[i], A[(i + 1) % 6], Z[(i + 1) % 6], Z[i]]
                c.face(f, "nylon", np.mean(f, 0) - mid)
        c.face(secs[0], "nylon", (0, 0, -1))
        c.face(secs[-1], "nylon", (0, 0, 1))
    c.M = ID
    return (d, hub), (p, pv), (c, vec(0, top[:, 1].mean(), top[:, 2].mean()))


# =============================================================================
# BUILD
# =============================================================================

def build_parts():
    """All 19 meshes as (Mesh, pivot). Pure NumPy: no Blender calls."""
    B = Body()
    hood, hp = hood_panel(B)
    gate, gp = trunk_tailgate(B)
    shield, sp = windshield(B)
    o = vec(0, 0, 0)
    parts = [(chassis_body(B), o), (interior_cabin(B), o), (engine_bay(B), o),
             (bumper_front(B), vec(0, 0.50, ZN)), (bumper_rear(B), vec(0, 0.50, ZT)), (hood, hp), (gate, gp), (shield, sp)]
    for name, side, rear in (("Door_FL", -1, False), ("Door_FR", 1, False), ("Door_RL", -1, True), ("Door_RR", 1, True)):
        z = ZN + DOORS[1 if rear else 0]
        y = float(top_y(z))
        parts.append((door(B, name, side, rear), vec(side * (float(B.width(y, z)) - 0.02), y, z)))
    for name, side, z in (("Wheel_FL", -1, FZ), ("Wheel_FR", 1, FZ), ("Wheel_RL", -1, RZ), ("Wheel_RR", 1, RZ)):
        m, pv = wheel(name, side), vec(side * TRACK / 2, WHEEL_R, z)
        m.p = [q + pv for q in m.p]
        parts.append((m, pv))
    parts += airbags(B)
    return parts


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def build_vehicle(tmp):
    """Build and export the GLB from an empty scene."""
    clear_scene()
    mats = build_materials(tmp)
    root = bpy.data.objects.new("v15_car_tesla_modely", None)
    bpy.context.scene.collection.objects.link(root)
    for m, pivot in build_parts():
        print(f"    {m.name:18s} {m.tris():5,d} tris")
        m.finish(mats, root, pivot)
    OUT_GLB.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(filepath=str(OUT_GLB), export_format="GLB",
                              export_yup=True, export_materials="EXPORT",
                              export_tangents=True)
    return OUT_GLB


# =============================================================================
# VERIFY
# =============================================================================

def verify(path, tmp):
    data = path.read_bytes()
    jl = struct.unpack_from("<I", data, 12)[0]
    g = json.loads(data[20:20 + jl])
    blob = data[20 + jl + 8:]
    nodes = {n["name"]: n for n in g["nodes"]}
    meshes = {k for k, n in nodes.items() if "mesh" in n}
    assert meshes == set(WANT), f"{path.name}: node contract broken, missing {sorted(set(WANT) - meshes)}, extra {sorted(meshes - set(WANT))}"
    tris, box, pts = 0, {}, {}
    for name in WANT:
        node = nodes[name]
        t = np.array(node.get("translation", (0, 0, 0)), float)
        ps = []
        for p in g["meshes"][node["mesh"]]["primitives"]:
            tris += g["accessors"][p["indices"]]["count"] // 3
            a = g["accessors"][p["attributes"]["POSITION"]]
            bv = g["bufferViews"][a["bufferView"]]
            ps.append(np.frombuffer(blob, np.float32, a["count"] * 3, bv.get("byteOffset", 0) + a.get("byteOffset", 0)).reshape(-1, 3))
        v = np.concatenate(ps).astype(float)
        pts[name], box[name] = v + t, (t, v.min(0), v.max(0))
    allp = np.concatenate([v for k, v in pts.items() if not k.startswith("Airbag_")])
    lo, hi = allp.min(0), allp.max(0)
    skin = np.concatenate([pts[k] for k in ("Chassis_Body", "Bumper_Front", "Bumper_Rear", "Door_RL", "Door_RR")])
    size = {"length": (hi[2] - lo[2], LENGTH), "body width": (float(np.ptp(skin[:, 0])), WIDTH), "mirror width": (hi[0] - lo[0], MIRRORS),
            "height": (hi[1], HEIGHT)}
    print(f"  {path.name}: {path.stat().st_size:,} bytes, {tris:,} tris, {len(g.get('materials', []))} mats, "
          f"{len(g.get('images', []))} imgs, min_y {lo[1]:+.5f}")
    print("    " + ", ".join(f"{k} {a:.3f} (want {b:.3f})" for k, (a, b) in size.items()))
    assert MIN_TRIS <= tris <= MAX_TRIS, f"{path.name}: {tris} tris outside {MIN_TRIS}-{MAX_TRIS}"
    assert abs(lo[1]) < 0.002, f"{path.name}: min_y {lo[1]:+.5f} not 0.000"
    for k, (a, b) in size.items():
        assert abs(a - b) < 0.012, f"{path.name}: {k} {a:.3f} != {b:.3f}"
    for k in ("FL", "FR", "RL", "RR"):                                    # axle-centred, correct corner, -Z forward
        t, a, b = box["Wheel_" + k]
        want = ((-1 if k[1] == "L" else 1) * TRACK / 2, WHEEL_R, FZ if k[0] == "F" else RZ)
        assert np.allclose(t, want, atol=1e-3), f"{path.name}: Wheel_{k} axle at {t}, want {want}"
        assert abs(a[1] + b[1]) < 1e-3 and abs(a[2] + b[2]) < 1e-3, f"{path.name}: Wheel_{k} is not axle-centred"
        assert abs(b[1] - WHEEL_R) < 1e-3, f"{path.name}: Wheel_{k} radius {b[1]:.4f}"
    vol = {k: float(np.prod(b - a)) for k, (_, a, b) in box.items()}
    assert max(vol, key=vol.get) == "Chassis_Body", "the runtime measures the car by its largest mesh"
    mats = {m["name"]: m for m in g.get("materials", [])}
    assert set(WANT_MATS) <= set(mats) <= set(WANT_MATS + MAY_MATS), f"{path.name}: material contract broken: {sorted(mats)}"
    for k, m in mats.items():
        assert ("Glass" in k) == (m.get("alphaMode") == "BLEND"), f"{path.name}: {k} has alphaMode {m.get('alphaMode')}"
    assert g.get("images"), f"{path.name}: no embedded textures"
    for i, im in enumerate(g["images"]):
        bv = g["bufferViews"][im["bufferView"]]
        png = tmp / f"check_{i}.png"
        offset = bv.get("byteOffset", 0)
        png.write_bytes(blob[offset:offset + bv["byteLength"]])
        img = bpy.data.images.load(str(png))
        img.colorspace_settings.name = "Non-Color"
        px = np.empty(len(img.pixels), np.float32)
        img.pixels.foreach_get(px)
        rgb = px.reshape(-1, img.channels)[:, :3] * 255
        print(f"    PNG {im.get('name', '?'):14s} {img.size[0]}x{img.size[1]}  max RGB {rgb.max():5.1f}  mean {rgb.mean():5.1f}")
        assert rgb.max() >= MIN_PEAK, f"{path.name}: PNG {im.get('name', '?')} max {rgb.max()} < {MIN_PEAK}"
        assert max(img.size) == N, f"{path.name}: PNG {im.get('name', '?')} is not 2K"
        bpy.data.images.remove(img)
    return tris, lo[1]


# =============================================================================
# INSPECTION SHEET (-- --render <outdir>)
# =============================================================================

DEEP_BLUE = (0.010, 0.050, 0.205)      # Tesla Deep Blue Metallic, linear
# name, camera, target, lens (mm; negative = ortho width in m)
VIEWS = [("front_34", (-3.55, 1.45, -5.00), (-0.05, 0.66, -0.20), 46),
         ("rear_34", (3.55, 1.65, 5.00), (0.05, 0.70, 0.20), 46),
         ("side_profile", (-12.0, 0.85, 0.0), (0.0, 0.80, 0.0), -5.5),
         ("interior_detail", (0.04, 1.290, 0.420), (-0.06, 0.880, -0.95), 22)]


def g2b(p):
    return Vector((p[0], -p[2], p[1]))


def import_car(path):
    """Bring the exported GLB back, tint Car_Paint as the game does, and honour backface culling in Cycles."""
    bpy.ops.import_scene.gltf(filepath=str(path))
    done = set()
    for o in list(bpy.data.objects):
        o.hide_render = o.name.startswith("Airbag_")                     # stowed exactly as in the game
        for slot in o.material_slots:
            m = slot.material
            if m is None or m.name in done:
                continue
            done.add(m.name)
            nt = m.node_tree
            bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
            if m.name.split(".")[0] == "Car_Paint":
                sock = bsdf.inputs["Base Color"]
                mul = nt.nodes.new("ShaderNodeVectorMath")
                mul.operation = "MULTIPLY"
                if sock.is_linked:
                    nt.links.new(sock.links[0].from_socket, mul.inputs[0])
                else:
                    mul.inputs[0].default_value = tuple(sock.default_value)[:3]
                mul.inputs[1].default_value = DEEP_BLUE
                nt.links.new(mul.outputs[0], sock)
            if m.use_backface_culling:
                out = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
                mx, clear, geo = (nt.nodes.new(k) for k in ("ShaderNodeMixShader", "ShaderNodeBsdfTransparent", "ShaderNodeNewGeometry"))
                surf = out.inputs["Surface"].links[0].from_socket
                nt.links.new(geo.outputs["Backfacing"], mx.inputs[0])
                nt.links.new(surf, mx.inputs[1])
                nt.links.new(clear.outputs[0], mx.inputs[2])
                nt.links.new(mx.outputs[0], out.inputs["Surface"])


def studio(sc):
    sc.render.engine = "CYCLES"
    sc.cycles.samples, sc.cycles.use_denoising = 48, True
    sc.cycles.transparent_max_bounces = 24
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGB"
    sc.view_settings.view_transform = "AgX"
    w = bpy.data.worlds.new("studio")
    sc.world = w
    w.use_nodes = True
    bg = next(n for n in w.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs[0].default_value, bg.inputs[1].default_value = (0.58, 0.63, 0.70, 1), 0.55

    def card(name, pos, at, size, watts):
        l = bpy.data.lights.new(name, "AREA")
        l.shape, l.size, l.size_y, l.energy = "RECTANGLE", size[0], size[1], watts
        o = bpy.data.objects.new(name, l)
        sc.collection.objects.link(o)
        o.location = g2b(pos)
        o.rotation_euler = (g2b(at) - o.location).to_track_quat("-Z", "Y").to_euler()
        return o

    card("overhead", (0, 6.0, 0), (0, 0, 0), (4, 8), 620)
    card("front", (-3, 3.2, -9), (0, 0.6, 0), (9, 2.2), 420)
    card("back", (3, 3.2, 9), (0, 0.6, 0), (9, 2.2), 420)
    card("left", (-10, 2.8, 0), (0, 0.7, 0), (9, 1.6), 460)
    card("right", (10, 2.8, 0), (0, 0.7, 0), (9, 1.6), 460)
    me = bpy.data.meshes.new("floor")
    me.from_pydata([(-40, -40, -.001), (40, -40, -.001), (40, 40, -.001), (-40, 40, -.001)], [], [(0, 1, 2, 3)])
    gm = bpy.data.materials.new("floor")
    gm.use_nodes = True
    fb = next(n for n in gm.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    fb.inputs["Base Color"].default_value, fb.inputs["Roughness"].default_value = (0.20, 0.205, 0.215, 1), 0.38
    me.materials.append(gm)
    sc.collection.objects.link(bpy.data.objects.new("floor", me))
    return card("cabin", (0, 1.44, 0.05), (0, 0.6, -0.55), (0.7, 0.7), 0.0)


def render_sheet(folder, path):
    """1024 x 768 contact sheet: front 3/4 | rear 3/4 over side profile | interior."""
    folder.mkdir(parents=True, exist_ok=True)
    clear_scene()
    import_car(path)
    sc = bpy.context.scene
    dome = studio(sc)
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    cam.data.clip_start = 0.02
    w, h = 512, 384
    sc.render.resolution_x, sc.render.resolution_y = w, h
    sheet = np.ones((768, 1024, 4), np.float32)
    for k, (name, pos, at, lens) in enumerate(VIEWS):
        cam.location = g2b(pos)
        cam.rotation_euler = (g2b(at) - cam.location).to_track_quat("-Z", "Y").to_euler()
        if lens < 0:
            cam.data.type, cam.data.ortho_scale = "ORTHO", -lens
        else:
            cam.data.type, cam.data.lens = "PERSP", lens
        dome.data.energy = 7.0 if name == "interior_detail" else 0.0
        fp = folder / f"{name}.png"
        sc.render.filepath = str(fp)
        bpy.ops.render.render(write_still=True)
        img = bpy.data.images.load(str(fp))
        px = np.empty(len(img.pixels), np.float32)
        img.pixels.foreach_get(px)
        x, y = (k % 2) * w, (1 - k // 2) * h                              # Blender images run bottom-up
        sheet[y:y + h, x:x + w, :3] = px.reshape(h, w, img.channels)[..., :3]
        bpy.data.images.remove(img)
    out = bpy.data.images.new("sheet", 1024, 768)
    out.pixels.foreach_set(sheet.ravel())
    out.update()
    out.filepath_raw, out.file_format = str(folder / "sheet.png"), "PNG"
    out.save()
    print(f"  wrote {folder / 'sheet.png'} (1024x768)")


def main():
    with tempfile.TemporaryDirectory(prefix="v16_modely_", dir="/tmp") as t:
        tmp = Path(t)
        print("\n[ 2024 Tesla Model Y Performance ]")
        path = build_vehicle(tmp)
        print("\n== verify ==")
        tris, low = verify(path, tmp)
        print(f"\n| file | tris | min_y |\n|------|-----:|------:|\n| {path.name} | {tris:,} | {low:+.5f} |")
        if RENDER:
            render_sheet(RENDER, path)
    print("\nOK: v16_tesla_modely verified.")


if __name__ == "__main__":
    main()
