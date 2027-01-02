"""
V15-B2 CRASH PART KIT FOR THE TRAFFIC FLEET (Blender 5.3 + NumPy)

Run:
  /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 \
      --python scripts/build_v15_crash_car_parts.py            (preview renders too:  -- --render /tmp/some_dir [--only Part,Part])

Writes ONLY godot_sim/assets_v4/v15_crash_parts.glb

Conventions (Godot space, metres): car nose = -Z, right side = +X. In the file every part stands on Y = 0 in a row, like on a
shop floor. vehicle_crash_physics.gd uses the meshes alone, whose own origins are the attachment points below; it scales each
part to the car, so the sizes here are those of a typical mid-size car.
  Bumper_Front / _Rear     middle of the outer face. Front faces -Z, rear faces +Z. 1.80 wide, 0.46 high
  Hood_Panel               middle of the hinge line; 1.00 long toward -Z, 1.44 wide, already buckled
  Trunk_Lid                middle of the hinge line; 1.00 long toward +Z, outside = +Y, 1.30 wide. Upper half is the rear window
  Door_FL/FR/RL/RR         bottom of the hinge line; 1.00 long toward +Z, 1.00 high, leaning in by LEAN at the top
  Wheel_Detached           hub centre, axle along X, outside = +X, radius 0.34
  Engine_Bay_Interior      bottom middle of the firewall; 0.95 toward -Z, +-0.72 wide, 0.50 high
  Cabin_Interior_Reveal    floor, middle of the firewall; 2.10 toward +Z, +-0.72 wide, 1.00 high. Driver on the left (-X)
  Trunk_Interior_Reveal    floor, front edge; 0.90 toward +Z, +-0.60 wide
  Windshield_Spiderweb     middle of the bottom edge; 1.00 wide, 1.00 up, outside = -Z
  Puddle_Oil / _Coolant    centre, flat, about 1 m across
Materials: CrashPaint (tinted per car) and CrashParts share one atlas; CrashClear (glass & fluids) has its own with alpha.
"""
import json
import math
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

OUT = Path(__file__).resolve().parent.parent / "godot_sim/assets_v4/v15_crash_parts.glb"
RENDER = Path(sys.argv[sys.argv.index("--render") + 1]) if "--render" in sys.argv else None
TMP = Path(tempfile.mkdtemp(prefix="v15b2_", dir="/tmp"))
MAX_TRIS, MIN_PEAK, N = 14000, 200, 1024
LEAN = 0.27
WANT = ["Bumper_Front", "Bumper_Rear", "Hood_Panel", "Trunk_Lid", "Door_FL", "Door_FR", "Door_RL", "Door_RR", "Wheel_Detached",
        "Engine_Bay_Interior", "Cabin_Interior_Reveal", "Trunk_Interior_Reveal", "Windshield_Spiderweb", "Puddle_Oil", "Puddle_Coolant"]
RNG = np.random.default_rng(915)


# =============================================================================
# TEXTURES
# =============================================================================

def grid(h, w):
    return np.mgrid[0:h, 0:w].astype(np.float64) + 0.5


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
    return a * (1 - f)[:, None] + b * f[:, None]


def smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def mix(img, col, m):
    img += (np.array(col) - img) * np.clip(m, 0, 1)[..., None]


def text(img, s, cx, cy, col, width=None, height=None, font=FONT_SANS):
    h, w = img.shape[:2]
    k = 3
    m = raster_text((h * k, w * k), s, cx * k, cy * k, font, width=width * k if width else None, height=height * k if height else None)
    mix(img, col, m.reshape(h, k, w, k).mean((1, 3)))


# 256 px tiles: name -> (column, row), metres covered
TILE = {"paint": (0, 0), "primer": (1, 0), "plastic": (2, 0), "tread": (3, 0), "alloy": (0, 1), "cast": (1, 1), "cloth": (2, 1), "carpet": (3, 1),
        "rotor": (0, 2), "radiator": (1, 2), "nylon": (2, 2), "glass": (3, 2)}
TILE_M = {"paint": 1.2, "primer": 0.7, "plastic": 0.5, "tread": 0.22, "alloy": 0.5, "cast": 0.35, "cloth": 0.30, "carpet": 0.4, "rotor": 0.3,
          "radiator": 0.30, "nylon": 0.45, "glass": 1.0}
DECAL = {"plate": (0, 768, 256, 128), "cluster": (256, 768, 256, 128), "srs": (512, 768, 128, 64), "screen": (512, 832, 128, 64), "aid": (640, 768, 128, 128),
         "battery": (768, 768, 128, 128), "bag": (896, 768, 128, 128), "red": (0, 896, 64, 64), "amber": (64, 896, 64, 64), "lens": (128, 896, 64, 64),
         "yellow": (192, 896, 64, 64), "green": (256, 896, 64, 64), "hose": (320, 896, 64, 64), "bread": (384, 896, 64, 64), "belt": (448, 896, 64, 64),
         "tank": (512, 896, 64, 64), "orange": (576, 896, 64, 64), "cover": (640, 896, 256, 128), "box": (896, 896, 128, 128)}


def opaque_atlas():
    """Albedo, ORM and height of everything solid."""
    alb, orm, hgt = np.full((N, N, 3), 0.5), np.ones((N, N, 3)) * (1.0, 0.5, 0.0), np.zeros((N, N))

    def tile(key, rgb, ro, me, h=0.0):
        x, y = (v * 256 for v in TILE[key])
        alb[y:y + 256, x:x + 256] = np.clip(rgb, 0, 1)
        orm[y:y + 256, x:x + 256, 1] = ro
        orm[y:y + 256, x:x + 256, 2] = me
        hgt[y:y + 256, x:x + 256] = h
    y, x = grid(256, 256)
    one = np.ones((256, 256, 3))
    fine, mid, big = noise(256, 128, 1), noise(256, 24, 2), noise(256, 6, 3)
    ridge = 1 - np.abs(2 * (0.65 * noise(256, 8, 4) + 0.35 * noise(256, 16, 5)) - 1)
    scratch = np.zeros((256, 256))
    for _ in range(46):                                                                   # scuffs, mostly along one direction
        cx, cy, a, ln = RNG.uniform(0, 256), RNG.uniform(0, 256), RNG.normal(0.2, 0.25), RNG.uniform(8, 50)
        u, v = (x - cx) * math.cos(a) + (y - cy) * math.sin(a), -(x - cx) * math.sin(a) + (y - cy) * math.cos(a)
        scratch = np.maximum(scratch, (np.abs(u) < ln) * np.clip(1.1 - np.abs(v), 0, 1) * RNG.uniform(0.3, 1.0))
    p = one * 0.94 * (0.985 + 0.03 * fine)[..., None]
    mix(p, (0.42, 0.42, 0.43), scratch * 0.55)
    tile("paint", p, 0.20 + 0.35 * scratch + 0.05 * mid, 0.30, ridge * 1.6)
    p = one * (0.50, 0.51, 0.53) * (0.72 + 0.34 * mid + 0.10 * fine)[..., None]
    mix(p, (0.80, 0.81, 0.83), smooth(0.86, 0.98, ridge) * 0.7)                          # bare metal where it creased
    mix(p, (0.36, 0.20, 0.11), smooth(0.66, 0.90, big * 0.6 + mid * 0.4) * 0.35)
    tile("primer", p, 0.42 + 0.22 * mid, 0.72, ridge * 4.0)
    tile("plastic", one * 0.075 * (0.9 + 0.25 * fine)[..., None], 0.66, 0.0, fine * 0.5)
    groove = np.minimum(np.abs(x - 64), np.abs(x - 192)) < 7
    sipe = ((y + np.abs((x % 128) - 64) * 0.5) % 32) < 6
    t = one * 0.085 * (0.85 + 0.3 * fine)[..., None]
    mix(t, (0.022, 0.022, 0.024), np.maximum(groove, sipe))
    tile("tread", t, 0.90, 0.0, -5.0 * np.maximum(groove, sipe))
    tile("alloy", one * (0.74, 0.75, 0.77) * (0.95 + 0.07 * fine)[..., None], 0.26 + 0.1 * mid, 0.92)
    c = one * (0.30, 0.31, 0.32) * (0.75 + 0.45 * mid + 0.1 * fine)[..., None]
    mix(c, (0.07, 0.055, 0.045), smooth(0.55, 0.85, big))                                # oil film
    tile("cast", c, 0.52, 0.65, fine * 1.4 + mid * 1.5)
    weave = 0.5 + 0.5 * np.sin(x * PI / 4) * np.sin(y * PI / 4)
    pleat = np.abs((y % 64) - 32) / 32
    tile("cloth", one * (0.125, 0.130, 0.142) * (0.75 + 0.4 * weave + 0.15 * fine)[..., None] * (1 - 0.5 * smooth(0.90, 1.0, pleat))[..., None],
         0.92, 0.0, weave * 0.7 - 4.0 * pleat ** 6)
    tile("carpet", one * (0.085, 0.087, 0.092) * (0.6 + 0.8 * RNG.random((256, 256)))[..., None], 0.97, 0.0, RNG.random((256, 256)) * 1.2)
    ring = np.sin(x * 1.3) * 0.5 + 0.5
    r = one * (0.56, 0.55, 0.54) * (0.85 + 0.2 * ring)[..., None]
    mix(r, (0.38, 0.19, 0.09), smooth(0.58, 0.85, big) * 0.45)
    tile("rotor", r, 0.38, 0.88, ring * 0.6)
    fin, row = (x % 8) < 3, (y % 32) < 7
    r = one * (0.16, 0.165, 0.17)
    mix(r, (0.40, 0.41, 0.42), fin * 0.9)
    mix(r, (0.56, 0.57, 0.58), row * 1.0)
    tile("radiator", r * (0.85 + 0.25 * mid)[..., None], 0.45, 0.75, fin * 1.5 + row * 3.0)
    seam = np.minimum(np.abs(x - 128), np.abs(y - 128)) < 2.2
    a = one * (0.90, 0.895, 0.875) * (0.90 + 0.12 * big)[..., None] * (1 - 0.18 * seam)[..., None]
    tile("nylon", a, 0.84, 0.0, ridge * 3.5 - 2.0 * seam + 0.4 * weave)
    tile("glass", one * (0.022, 0.032, 0.042), 0.05, 0.2)

    def dec(key, bg, ro=0.4, me=0.0):
        x0, y0, w, h = DECAL[key]
        orm[y0:y0 + h, x0:x0 + w] = (1.0, ro, me)
        a = alb[y0:y0 + h, x0:x0 + w]
        a[:] = bg
        yy, xx = grid(h, w)
        return a, w, h, yy, xx
    a, w, h, yy, xx = dec("plate", (0.80, 0.86, 0.92), 0.35)                              # Oregon: mountains and a fir
    mix(a, (0.60, 0.70, 0.82), yy > h * (0.62 - 0.12 * np.abs(np.sin(xx / w * 8))))
    mix(a, (0.25, 0.48, 0.34), (np.abs(xx - w / 2) < (yy - h * 0.2) * 0.25) * (yy < h * 0.84) * 0.6)
    text(a, "OREGON", w / 2, h * 0.13, (0.06, 0.12, 0.3), height=h * 0.13, width=w * 0.34)
    text(a, "309 KMB", w / 2, h * 0.55, (0.03, 0.06, 0.18), width=w * 0.86, height=h * 0.46)
    a, w, h, yy, xx = dec("cluster", (0.02, 0.023, 0.027), 0.15)
    for cx in (0.27, 0.73):
        d, ang = np.hypot(xx - w * cx, yy - h / 2), np.arctan2(yy - h / 2, xx - w * cx)
        mix(a, (0.75, 0.82, 0.90), np.abs(d - h * 0.40) < 1.5)
        mix(a, (0.90, 0.92, 0.95), (np.abs(d - h * 0.34) < 4) * (np.abs(((ang * 15 / PI) % 1) - 0.5) > 0.36))
        mix(a, (1.0, 0.25, 0.08), (np.abs((yy - h / 2) - (xx - w * cx) * 0.9) < 2) * (d < h * 0.33) * (xx < w * cx))
    mix(a, (1.0, 0.62, 0.05), np.hypot(xx - w * 0.5, yy - h * 0.3) < 6)
    mix(a, (1.0, 0.10, 0.06), np.hypot(xx - w * 0.5, yy - h * 0.6) < 6)
    a, w, h, yy, xx = dec("srs", (0.90, 0.895, 0.875), 0.84)
    text(a, "SRS AIRBAG", w / 2, h * 0.5, (0.35, 0.35, 0.36), width=w * 0.8, height=h * 0.24)
    a, w, h, yy, xx = dec("screen", (0.03, 0.05, 0.08), 0.12)
    mix(a, (0.10, 0.30, 0.50), (np.abs(yy - h / 2) < h * 0.36) & (np.abs(xx - w / 2) < w * 0.44))
    text(a, "CALL 911", w / 2, h / 2, (0.95, 0.97, 1.0), width=w * 0.66, height=h * 0.30)
    a, w, h, yy, xx = dec("aid", (0.72, 0.05, 0.05), 0.5)
    mix(a, (0.95, 0.95, 0.94), ((np.abs(xx - w / 2) < 13) & (np.abs(yy - h / 2) < 38)) | ((np.abs(yy - h / 2) < 13) & (np.abs(xx - w / 2) < 38)))
    a, w, h, yy, xx = dec("battery", (0.05, 0.052, 0.056), 0.5)
    mix(a, (0.95, 0.78, 0.05), np.abs(yy - h * 0.55) < h * 0.20)
    text(a, "12V 70Ah", w / 2, h * 0.55, (0.04, 0.04, 0.04), width=w * 0.8, height=h * 0.18)
    a, w, h, yy, xx = dec("bag", (0.62, 0.45, 0.28), 0.9)
    mix(a, (0.50, 0.35, 0.21), (noise(128, 12, 8) > 0.66) * 0.6)
    text(a, "FMA", w / 2, h * 0.42, (0.10, 0.30, 0.16), width=w * 0.56, height=h * 0.26, font=FONT_BLACK)
    text(a, "GROCERY", w / 2, h * 0.68, (0.10, 0.30, 0.16), width=w * 0.62, height=h * 0.10)
    for key, col, ro, me in (("red", (0.62, 0.02, 0.02), 0.12, 0.0), ("amber", (0.95, 0.42, 0.03), 0.12, 0.0), ("lens", (0.86, 0.90, 0.94), 0.06, 0.2),
                             ("yellow", (0.96, 0.78, 0.05), 0.4, 0.0), ("green", (0.20, 0.42, 0.10), 0.7, 0.0), ("hose", (0.050, 0.050, 0.053), 0.60, 0.0),
                             ("bread", (0.72, 0.45, 0.20), 0.85, 0.0), ("belt", (0.06, 0.06, 0.062), 0.75, 0.0), ("tank", (0.84, 0.86, 0.80), 0.35, 0.0),
                             ("orange", (0.90, 0.30, 0.04), 0.5, 0.0)):
        dec(key, col, ro, me)
    a, w, h, yy, xx = dec("cover", (0.055, 0.057, 0.061), 0.38)
    mix(a, (0.025, 0.025, 0.027), (np.abs((xx % 32) - 16) < 2.5) * (np.abs(yy - h / 2) > h * 0.24))
    text(a, "V6  DOHC", w / 2, h / 2, (0.80, 0.82, 0.85), width=w * 0.60, height=h * 0.22, font=FONT_BLACK)
    a, w, h, yy, xx = dec("box", (0.92, 0.66, 0.10), 0.6)
    mix(a, (0.70, 0.10, 0.08), yy < h * 0.3)
    text(a, "OATS", w / 2, h * 0.58, (0.30, 0.10, 0.04), width=w * 0.7, height=h * 0.24, font=FONT_BLACK)
    # Tangent-space normals (+Y up) from the height field, per tile so that neighbours do not bleed
    nrm = np.zeros((N, N, 3))
    for ty in range(4):
        for tx in range(4):
            s = np.s_[ty * 256:ty * 256 + 256, tx * 256:tx * 256 + 256]
            hh = hgt[s]
            gx, gy = (np.roll(hh, -1, 1) - np.roll(hh, 1, 1)) * 0.5, (np.roll(hh, -1, 0) - np.roll(hh, 1, 0)) * 0.5
            n = np.stack([-gx, gy, np.ones_like(gx) * 1.6], -1)
            nrm[s] = n / np.linalg.norm(n, axis=-1, keepdims=True) * 0.5 + 0.5
    return alb, orm, nrm


WEB = (0, 0, 1024, 640)
OIL, COOLANT = (0, 640, 384, 384), (384, 640, 384, 384)


def clear_atlas():
    """RGBA: cracked laminated glass on top, two puddles below."""
    img = np.zeros((N, N, 4))
    _, _, w, h = WEB
    yy, xx = grid(h, w)
    crack = np.zeros((h, w))
    frost = np.zeros((h, w))
    wob = noise(1024, 24, 31)[:h] - 0.5
    for cx, cy, size, n_ray, seed in ((330, 330, 560, 30, 1), (735, 250, 330, 22, 2)):
        rng = np.random.default_rng(seed)
        dx, dy = xx - cx, (yy - cy) * 1.05
        r, th = np.hypot(dx, dy), np.arctan2(dy, dx) % (2 * PI)
        edge = np.sort((np.arange(n_ray) + rng.uniform(-0.34, 0.34, n_ray)) * 2 * PI / n_ray)
        bend = wob * np.clip(r / 120, 0, 1) * 0.12
        d = (th + bend)[..., None] - edge
        d = np.abs((d + PI) % (2 * PI) - PI)
        k = d.argmin(-1)
        reach = rng.uniform(0.45, 1.25, n_ray)[k] * size
        crack = np.maximum(crack, np.clip(1.7 - d.min(-1) * r, 0, 1) * smooth(reach, reach * 0.8, r))
        # Rings are straight chords between two rays
        sec = (((th + bend) % (2 * PI))[..., None] >= edge).sum(-1) % n_ray
        a0, a1 = edge[sec - 1], edge[sec]
        a1 = np.where(a1 < a0, a1 + 2 * PI, a1)
        t = np.where((th + bend) % (2 * PI) < a0, (th + bend) % (2 * PI) + 2 * PI, (th + bend) % (2 * PI))
        rc = r * np.cos(t - (a0 + a1) / 2)
        rad = 15.0
        while rad < size * 0.8:
            at = rad * rng.uniform(0.92, 1.08, n_ray)[sec]
            on = rng.random(n_ray)[sec] < np.interp(rad, (0, size * 0.25, size * 0.8), (1.0, 0.9, 0.35))
            crack = np.maximum(crack, np.clip(1.5 - np.abs(rc - at), 0, 1) * on)
            rad *= 1.26
        frost = np.maximum(frost, np.clip(1 - r / (size * 0.16), 0, 1) ** 0.7 + 0.25 * np.clip(1 - r / (size * 0.6), 0, 1))
    grit = noise(1024, 256, 33)[:h]
    frost = np.clip(frost * (0.5 + 0.8 * grit), 0, 1)
    img[:h, :w, :3] = np.array((0.55, 0.70, 0.72)) + (np.array((0.97, 0.99, 1.0)) - np.array((0.55, 0.70, 0.72))) * np.clip(crack + frost, 0, 1)[..., None]
    img[:h, :w, 3] = np.clip(0.13 + 0.80 * crack + 0.72 * frost, 0, 0.95)
    for (x0, y0, w, h), seed in ((OIL, 41), (COOLANT, 42)):
        yy, xx = grid(h, w)
        u, v = (xx / w - 0.5) * 2, (yy / h - 0.5) * 2
        n = noise(h, 5, seed) * 0.65 + noise(h, 11, seed + 7) * 0.35
        f = 0.60 + 0.52 * (n - 0.5) - np.hypot(u, v * 1.12) * 0.80 + 0.14                   # >0 inside the pool
        for k in range(9):                                                                # satellite drops
            a, d = RNG.uniform(0, 2 * PI), RNG.uniform(0.74, 0.90)
            f = np.maximum(f, RNG.uniform(0.025, 0.06) - np.hypot(u - d * math.cos(a), v - d * math.sin(a)))
        body = smooth(0.0, 0.035, f) * smooth(1.0, 0.95, np.maximum(np.abs(u), np.abs(v)))
        col = np.ones((h, w, 3))
        if seed == 41:
            col *= (0.012, 0.011, 0.012)
            film = smooth(0.02, 0.10, f) * smooth(0.34, 0.14, f) * smooth(0.35, 0.65, noise(h, 7, 44))
            ph = f * 34 + n * 5
            mix(col, (1, 1, 1), film * 0.0)
            col += (0.5 + 0.5 * np.cos(ph[..., None] + np.array((0.0, 2.1, 4.2)))) * film[..., None] * 0.26
            al = body * 0.95
        else:
            col *= (0.16, 0.96, 0.10)
            col *= (0.72 + 0.28 * smooth(0.25, 0.0, f))[..., None]
            al = body * (0.62 + 0.24 * smooth(0.0, 0.3, f))
        s = np.s_[y0:y0 + h, x0:x0 + w]
        img[s][..., :3], img[s][..., 3] = np.clip(col, 0, 1), al
    img[640:, 768:] = (0.9, 0.95, 1.0, 0.0)
    return img


def packed_image(name, px4, data):
    """Blender 5.3 embeds a black PNG when a generated image is packed directly, so save, reload, then pack."""
    path = TMP / f"{name}.png"
    h, w, c = px4.shape
    gen = bpy.data.images.new(name + "_gen", w, h, alpha=c == 4)
    px = np.ones((h, w, 4), np.float32)
    px[..., :c] = np.flipud(np.clip(px4, 0, 1))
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
    img = {"alb": packed_image("crash_albedo", alb, False), "orm": packed_image("crash_orm", orm, True),
           "nrm": packed_image("crash_normal", nrm, True), "clear": packed_image("crash_clear", clear_atlas(), False)}
    mats = {}
    for name in ("CrashPaint", "CrashParts", "CrashClear"):
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        nt = m.node_tree
        b = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")

        def tex(k):
            t = nt.nodes.new("ShaderNodeTexImage")
            t.image = img[k]
            return t
        if name == "CrashClear":
            t = tex("clear")
            nt.links.new(t.outputs["Color"], b.inputs["Base Color"])
            nt.links.new(t.outputs["Alpha"], b.inputs["Alpha"])
            b.inputs["Roughness"].default_value = 0.06
            m.surface_render_method = "BLENDED"
            m.use_backface_culling = False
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
            if name == "CrashPaint":
                b.inputs["Coat Weight"].default_value, b.inputs["Coat Roughness"].default_value = 0.9, 0.06
        mats[name] = m
    return mats


# =============================================================================
# MESH BUILDER (Godot space)
# =============================================================================

def rot(ax, deg):
    return Matrix.Rotation(math.radians(deg), 4, ax)


def tr(x, y, z):
    return Matrix.Translation((x, y, z))


class Mesh:
    def __init__(self, name):
        self.name = name
        self.v, self.f, self.uv, self.m = [], [], [], []
        self.mats = []
        self.xf = Matrix.Identity(4)

    def face(self, pts, uvs, mat, facing):
        """Adds a polygon and turns it to look along `facing`."""
        p = [Vector(q) for q in pts]
        n = Vector((0, 0, 0))
        for i in range(len(p)):
            n += p[i].cross(p[(i + 1) % len(p)])
        if n.length < 1e-9:
            return
        uvs = list(uvs)
        if (n.dot(Vector(facing)) < 0) != (self.xf.determinant() < 0):
            p, uvs = p[::-1], uvs[::-1]
        if mat not in self.mats:
            self.mats.append(mat)
        i = len(self.v)
        self.v += [self.xf @ q for q in p]
        self.f.append(list(range(i, i + len(p))))
        self.uv.append(uvs)
        self.m.append(self.mats.index(mat))

    def sw(self, pts, key, facing):
        """Polygon with a planar projection of a tile, or the flat middle of a small decal."""
        p = [Vector(q) for q in pts]
        if key in DECAL:
            x, y, w, h = DECAL[key]
            c = ((x + w / 2) / N, 1 - (y + h / 2) / N)
            self.face(pts, [(c[0] + 0.004 * (i % 2), c[1] + 0.004 * (i // 2)) for i in range(len(p))], "CrashParts", facing)
            return
        cx, cy = TILE[key]
        n = [abs(c) for c in Vector(facing)]
        iu, iv = ((2, 1), (0, 2), (0, 1))[n.index(max(n))]
        q = np.array([(a[iu], a[iv]) for a in p]) / TILE_M[key]
        q -= np.floor(q.min(0) + 1e-6)
        over = q.max(0)
        q = np.where(over > 1, q - (over - 1), q)                                         # slide back inside the tile
        lo = q.min(0)
        q = np.where(lo < 0, (q - lo) / np.maximum(1, q.max(0) - lo), q)
        self.face(pts, [((cx * 256 + 6 + u * 244) / N, 1 - (cy * 256 + 6 + (1 - v) * 244) / N) for u, v in q], "CrashPaint" if key == "paint" else "CrashParts", facing)

    def decal(self, pts, key, facing):
        """pts: bottom left, bottom right, top right, top left as read."""
        x, y, w, h = DECAL[key]
        u0, u1, v0, v1 = (x + 2) / N, (x + w - 2) / N, 1 - (y + h - 2) / N, 1 - (y + 2) / N
        self.face(pts, [(u0, v0), (u1, v0), (u1, v1), (u0, v1)], "CrashParts", facing)

    def box(self, c, s, key, bevel=0.0, xf=None, skip=""):
        """Box by centre & size. bevel chamfers every edge."""
        keep = self.xf
        self.xf = keep @ tr(*c) @ (xf or Matrix.Identity(4))
        h = [v / 2 for v in s]
        if bevel <= 0:
            for ax in range(3):
                for d in (-1, 1):
                    if "-+"[d > 0] + "xyz"[ax] in skip:
                        continue
                    a, b = [i for i in range(3) if i != ax]
                    pts = []
                    for u, v in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                        p = [0, 0, 0]
                        p[ax], p[a], p[b] = d * h[ax], u * h[a], v * h[b]
                        pts.append(p)
                    n = [0, 0, 0]
                    n[ax] = d
                    self.sw(pts, key, n)
        else:
            q = min(bevel, min(h) * 0.9)
            tmp = bmesh.new()
            for sx in (-1, 1):
                for sy in (-1, 1):
                    for sz in (-1, 1):
                        for k in ((q, q, 0), (q, 0, q), (0, q, q)):
                            tmp.verts.new((sx * (h[0] - k[0]), sy * (h[1] - k[1]), sz * (h[2] - k[2])))
            bmesh.ops.convex_hull(tmp, input=tmp.verts[:])
            bmesh.ops.dissolve_limit(tmp, angle_limit=0.01, verts=tmp.verts[:], edges=tmp.edges[:])
            bmesh.ops.recalc_face_normals(tmp, faces=tmp.faces[:])
            for f in tmp.faces:
                self.sw([tuple(v.co) for v in f.verts], key, tuple(f.normal))
            tmp.free()
        self.xf = keep

    def tube(self, pts, r, key, segs=6, closed=False):
        p = [Vector(q) for q in pts]
        n = len(p)
        rings, up = [], None
        for i in range(n):
            a = p[(i - 1) % n] if closed or i else p[i]
            b = p[(i + 1) % n] if closed or i < n - 1 else p[i]
            d = (b - a).normalized()
            up = d.orthogonal().normalized() if up is None else (up - d * up.dot(d)).normalized()
            w = d.cross(up)
            rings.append([p[i] + (up * math.cos(t) + w * math.sin(t)) * r for t in (2 * PI * j / segs for j in range(segs))])
        for i in range(n if closed else n - 1):
            A, B = rings[i], rings[(i + 1) % n]
            mid = (p[i] + p[(i + 1) % n]) / 2
            for j in range(segs):
                k = (j + 1) % segs
                q = [A[j], A[k], B[k], B[j]]
                self.sw(q, key, sum(q, Vector()) / 4 - mid)
        if not closed:
            self.sw(rings[0], key, p[0] - p[1])
            self.sw(rings[-1], key, p[-1] - p[-2])

    def lathe(self, prof, segs, keys, xf=None):
        """Revolves (x, r) points around X; outward is to the right of the profile direction. keys: one per segment or one for all."""
        keep = self.xf
        self.xf = keep @ (xf or Matrix.Identity(4))
        for i in range(len(prof) - 1):
            (x0, r0), (x1, r1) = prof[i], prof[i + 1]
            key = keys if isinstance(keys, str) else keys[i]
            for j in range(segs):
                a, b = 2 * PI * j / segs, 2 * PI * (j + 1) / segs
                m = (a + b) / 2
                q = [(x0, r0 * math.sin(a), r0 * math.cos(a)), (x0, r0 * math.sin(b), r0 * math.cos(b)),
                     (x1, r1 * math.sin(b), r1 * math.cos(b)), (x1, r1 * math.sin(a), r1 * math.cos(a))]
                if r0 < 1e-6:
                    q.pop(1)
                elif r1 < 1e-6:
                    q.pop(3)
                face = (-(r1 - r0), (x1 - x0) * math.sin(m), (x1 - x0) * math.cos(m))
                if key == "tread":                                                        # unrolled: grooves run around the tire
                    cx, cy = TILE[key]
                    u = [(cx * 256 + 6 + (p[0] / 0.24 + 0.5) * 244) / N for p in q]
                    k = (j % 4) / 4
                    v = [1 - (cy * 256 + 6 + (k + d) * 244) / N for d in (0, 0.25, 0.25, 0)]
                    self.face(q, list(zip(u, v)), "CrashParts", face)
                else:
                    self.sw(q, key, face)
        self.xf = keep

    def plate(self, P, out, top, bottom, thick, recess=(), rim="plastic"):
        """Panel from a grid of points P[i][j] with outward directions out[i][j]: painted outside, a second skin inside, closed rim.
        recess: (i0, i1, j0, j1, depth, key) blocks of cells sunk into the outside."""
        ni, nj = len(P), len(P[0])
        P = [[Vector(p) for p in r] for r in P]
        O = [[Vector(o).normalized() for o in r] for r in out]
        sunk = {}
        for i0, i1, j0, j1, d, key in recess:
            Q = {(i, j): P[i][j] - O[i][j] * d for i in range(i0, i1 + 1) for j in range(j0, j1 + 1)}
            mid = sum(Q.values(), Vector()) / len(Q)
            for i in range(i0, i1):
                for j in range(j0, j1):
                    sunk[i, j] = True
                    self.sw([Q[i, j], Q[i + 1, j], Q[i + 1, j + 1], Q[i, j + 1]], key, O[i][j])
            for i in range(i0, i1):
                for j in (j0, j1):
                    q = [P[i][j], P[i + 1][j], Q[i + 1, j], Q[i, j]]
                    self.sw(q, rim, mid - sum(q, Vector()) / 4)
            for j in range(j0, j1):
                for i in (i0, i1):
                    q = [P[i][j], P[i][j + 1], Q[i, j + 1], Q[i, j]]
                    self.sw(q, rim, mid - sum(q, Vector()) / 4)
        I = [[P[i][j] - O[i][j] * thick for j in range(nj)] for i in range(ni)]
        for i in range(ni - 1):
            for j in range(nj - 1):
                o = O[i][j] + O[i + 1][j + 1]
                if (i, j) not in sunk:
                    self.sw([P[i][j], P[i + 1][j], P[i + 1][j + 1], P[i][j + 1]], top, o)
                self.sw([I[i][j], I[i + 1][j], I[i + 1][j + 1], I[i][j + 1]], bottom, -o)
        for i in range(ni - 1):
            for j, k in ((0, 1), (nj - 1, nj - 2)):
                self.sw([P[i][j], P[i + 1][j], I[i + 1][j], I[i][j]], top if top != "glass" else rim, P[i][j] - P[i][k])
        for j in range(nj - 1):
            for i, k in ((0, 1), (ni - 1, ni - 2)):
                self.sw([P[i][j], P[i][j + 1], I[i][j + 1], I[i][j]], top if top != "glass" else rim, P[i][j] - P[k][j])

    def tris(self):
        return sum(len(f) - 2 for f in self.f)

    def finish(self, mats, root, at):
        bm = bmesh.new()
        uvl = bm.loops.layers.uv.new("UVMap")
        vs = [bm.verts.new(G2B @ v) for v in self.v]
        for idx, uvs, mi in zip(self.f, self.uv, self.m):
            f = bm.faces.new([vs[i] for i in idx])
            f.material_index, f.smooth = mi, True
            for lp, uv in zip(f.loops, uvs):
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
        for m in self.mats:
            me.materials.append(mats[m])
        ob = bpy.data.objects.new(self.name, me)
        ob.parent = root
        bpy.context.scene.collection.objects.link(ob)
        ob.location = G2B @ Vector((at, -min(v.y for v in self.v), 0))                   # stands on the floor
        return ob


def kink(x, y, z, amp):
    """Sharp-ridged waves: bent sheet metal rather than a soft wobble."""
    return amp * (1 - 2 * abs(math.sin(x * 5.3 + y * 4.1 + z * 6.7)) + 0.6 * (1 - 2 * abs(math.sin(x * -3.1 + y * 8.3 + z * 9.1 + 1.0))))


# =============================================================================
# BODY PANELS
# =============================================================================

def bumper(rear):
    b = Mesh("Bumper_Rear" if rear else "Bumper_Front")
    half = [(0.14, 0.002), (0.30, 0.009), (0.45, 0.022), (0.58, 0.042), (0.69, 0.075), (0.785, 0.130), (0.85, 0.210), (0.89, 0.310), (0.90, 0.430)]
    plan = [(-x, z) for x, z in half[::-1]] + half
    rows = [(-0.230, -0.050), (-0.205, -0.010), (-0.140, 0.006), (-0.050, 0.016), (-0.010, 0.030), (0.060, 0.046), (0.120, 0.044), (0.185, 0.022), (0.230, -0.030)]
    P, O = [], []
    n = len(plan)
    for i, (x, z) in enumerate(plan):
        a, c = plan[max(i - 1, 0)], plan[min(i + 1, n - 1)]
        t = Vector((c[0] - a[0], 0, c[1] - a[1])).normalized()
        o = Vector((t.z, 0, -t.x))                                                        # out of the car, toward -Z in the middle
        P.append([Vector((x, y, z)) + o * (d + kink(x, y, 0, 0.007)) for y, d in rows])
        O.append([o] * len(rows))
    if rear:
        rec = [(6, 11, 4, 6, 0.030, "plastic"), (2, 5, 5, 6, 0.012, "red"), (12, 15, 5, 6, 0.012, "red"), (4, 13, 1, 2, 0.02, "plastic")]
    else:
        rec = [(5, 12, 1, 3, 0.055, "plastic"), (2, 4, 1, 3, 0.045, "plastic"), (13, 15, 1, 3, 0.045, "plastic"), (6, 11, 6, 7, 0.030, "plastic")]
    b.plate(P, O, "paint", "plastic", 0.062, rec)
    f = -1
    if not rear:
        for k in range(4):                                                                # grille bars
            y = -0.192 + 0.042 * k
            b.box((0, y, 0.022), (1.02, 0.012, 0.022), "plastic")
        for s in (-1, 1):                                                                 # fog lamps
            b.lathe([(-0.02, 0.044), (0.012, 0.044), (0.016, 0.034), (0.008, 0.0)], 12, ["alloy", "alloy", "lens"], tr(s * 0.735, -0.115, 0.105) @ rot("Y", 90 - s * 28))
        b.decal([(0.155, 0.012, -0.056), (-0.155, 0.012, -0.056), (-0.155, 0.155, -0.056), (0.155, 0.155, -0.056)], "plate", (0, 0, -1))
        b.box((0, 0.083, -0.045), (0.325, 0.155, 0.016), "plastic")
    else:
        b.decal([(0.155, -0.008, -0.030), (-0.155, -0.008, -0.030), (-0.155, 0.118, -0.030), (0.155, 0.118, -0.030)], "plate", (0, 0, f))
        b.box((0, 0.055, -0.018), (0.32, 0.14, 0.018), "plastic")
        for s in (-1, 1):
            b.lathe([(-0.10, 0.030), (0.045, 0.034), (0.045, 0.027), (-0.05, 0.022)], 12, ["alloy", "alloy", "plastic"], tr(s * 0.52, -0.175, 0.03) @ rot("Y", 90))
    b.box((0, 0.02, 0.15), (1.36, 0.10, 0.05), "primer", 0.012)                            # torn-off crash foam & brackets behind
    for s in (-1, 1):
        b.box((s * 0.46, 0.02, 0.20), (0.07, 0.08, 0.09), "primer", 0.006, rot("Y", s * 14))
    if rear:                                                                              # same build, turned around
        b.v = [Vector((-v.x, v.y, -v.z)) for v in b.v]
    return b


def hood():
    b = Mesh("Hood_Panel")
    P, O = [], []
    xs = [-0.72, -0.66, -0.50, -0.33, -0.16, 0, 0.16, 0.33, 0.50, 0.66, 0.72]
    zs = [0, -0.10, -0.22, -0.34, -0.44, -0.52, -0.60, -0.70, -0.82, -0.94, -1.0]
    for x in xs:
        row, no = [], []
        for z in zs:
            e = abs(x) / 0.72
            fold = -0.50 + 0.13 * e                                                       # the V: deeper on the centreline
            y = 0.028 * (1 - e * e) + 0.125 * max(0.0, 1 - abs(z - fold) / 0.24) * (1 - 0.35 * e) + kink(x, 0, z, 0.008)
            y += 0.012 * (abs(abs(x) - 0.33) < 0.02)                                      # power bulge line
            y -= 0.045 * max(0, (-z - 0.90) / 0.10)
            w = 1.0 - 0.07 * max(0, -z - 0.3)
            row.append((x * w, y, z))
            no.append((0, 1, 0))
        P.append(row)
        O.append(no)
    b.plate(P, O, "paint", "primer", 0.022)

    def under(x, z):
        i = min(range(len(xs)), key=lambda k: abs(xs[k] - x))
        j = min(range(len(zs)), key=lambda k: abs(zs[k] - z))
        return P[i][j][1] - 0.032
    for s in (-1, 1):                                                                     # stamped X brace, latch and hinges
        arm = []
        for j, k in zip(range(1, 10), (4, 3, 3, 2, 0, 2, 3, 3, 4)):
            q = P[5 + s * k][j]
            arm.append((q[0], q[1] - 0.038, q[2]))
        b.tube(arm, 0.017, "primer", 4)
        b.box((s * 0.60, -0.03, -0.03), (0.05, 0.03, 0.14), "cast", 0.004, rot("X", 12))
    b.box((0, under(0, -0.94) - 0.01, -0.93), (0.12, 0.05, 0.04), "cast", 0.005)
    b.tube([(-0.02, under(0, -0.94) - 0.02, -0.93), (-0.02, under(0, -0.94) - 0.07, -0.93), (0.02, under(0, -0.94) - 0.07, -0.93), (0.02, under(0, -0.94) - 0.02, -0.93)], 0.006, "alloy", 4)
    return b


def trunk():
    """Liftgate: every car in the fleet is a hatch. Heated rear window on top, painted lid with plate & lamp bar below."""
    b = Mesh("Trunk_Lid")
    xs = [-0.65, -0.58, -0.38, -0.17, 0.17, 0.38, 0.58, 0.65]
    zs = [0, 0.055, 0.19, 0.34, 0.48, 0.54, 0.62, 0.71, 0.80, 0.90, 0.97, 1.0]
    P = [[(x, 0.02 * (1 - (x / 0.65) ** 2) + 0.032 * smooth(0.48, 0.64, z) - 0.03 * smooth(0.93, 1.0, z) + kink(x, 0, z, 0.006) * (0 if 0.05 < z < 0.5 else 1), z) for z in zs] for x in xs]
    O = [[(0, 1, 0)] * len(zs) for _ in xs]
    b.plate(P, O, "paint", "plastic", 0.034, [(1, 6, 1, 4, 0.008, "glass"), (3, 4, 7, 9, 0.016, "plastic"), (1, 3, 6, 7, 0.006, "red"), (4, 6, 6, 7, 0.006, "red")])
    b.decal([(-0.15, 0.046, 0.885), (0.15, 0.046, 0.885), (0.15, 0.046, 0.735), (-0.15, 0.046, 0.735)], "plate", (0, 1, 0))
    b.tube([(-0.02, 0.022, 0.055), (0.0, 0.04, 0.20), (0.10, 0.032, 0.42)], 0.008, "hose", 4)   # wiper
    b.box((0, 0.054, 0.70), (0.30, 0.014, 0.022), "alloy", 0.004)
    for s in (-1, 1):
        b.tube([(s * 0.60, -0.03, 0.30), (s * 0.60, -0.12, 0.05)], 0.011, "hose", 6)      # gas struts
        b.box((s * 0.48, -0.015, 0.02), (0.07, 0.03, 0.06), "cast", 0.004)
    b.box((0, -0.025, 0.95), (0.11, 0.04, 0.05), "alloy", 0.006)
    return b


def door(name, side, rear):
    b = Mesh(name)
    b.xf = Matrix.Diagonal((side, 1, 1, 1))                                               # modelled as a right-hand door
    belt = 0.57

    def lean(y):
        return -LEAN * max(0.0, (y - belt) / (1 - belt))

    def end(y):
        return 1.0 - (0.30 * math.sqrt(max(0.0, 1 - (y / 0.44) ** 2)) if rear else 0.0)   # wheel arch
    ys = [0, 0.05, 0.12, 0.22, 0.31, 0.36, 0.44, 0.50, belt]
    us = [0, 0.05, 0.20, 0.36, 0.52, 0.70, 0.80, 0.94, 1.0]
    bow = [-0.030, -0.012, 0.004, 0.010, 0.012, 0.026, 0.024, 0.016, 0.0]
    P = [[(bow[j] + kink(0, y, u, 0.006), y, u * end(y)) for j, y in enumerate(ys)] for u in us]
    O = [[(1, 0, 0)] * len(ys) for _ in us]
    b.plate(P, O, "paint", "plastic", 0.060, [(5, 7, 6, 7, 0.016, "plastic")])
    b.box((0.030, 0.474, 0.80), (0.018, 0.020, 0.15), "paint", 0.006)                      # handle
    b.box((0.004, 0.020, 0.34 if rear else 0.48), (0.022, 0.035, 0.62 if rear else 0.92), "plastic", 0.004)
    # Window frame, beltline trim and what is left of the glass
    path = [(belt, 0.02), (0.975, 0.44), (0.985, 0.97), (belt, 0.985)] if not rear else [(belt, 0.015), (0.985, 0.03), (0.965, 0.72), (belt + 0.10, 0.975), (belt, 0.985)]
    for (y0, z0), (y1, z1) in zip(path, path[1:]):
        p0, p1 = Vector((lean(y0) - 0.03, y0, z0)), Vector((lean(y1) - 0.03, y1, z1))
        d = (p1 - p0)
        q = d.to_track_quat("Z", "X").to_matrix().to_4x4()
        b.box((p0 + p1) / 2, (0.030, 0.042, d.length + 0.02), "plastic", 0.0, q)
    b.box((-0.03, belt + 0.005, 0.50), (0.07, 0.022, 0.97), "plastic", 0.005)
    for z0, z1, h in ((0.10, 0.22, 0.05), (0.22, 0.38, 0.09), (0.38, 0.47, 0.035), (0.66, 0.90, 0.07)):       # jagged glass stubs
        for f in (1, -1):
            b.sw([(-0.030 + 0.001 * f, belt + 0.01, z0), (-0.030 + 0.001 * f, belt + 0.01, z1), (lean(belt + h) - 0.030 + 0.001 * f, belt + h, z0 * 0.4 + z1 * 0.6)], "glass", (f, 0, 0))
    # Inside: cloth insert, armrest with switches, pull handle, speaker, latch
    b.box((-0.066, 0.40, 0.46), (0.020, 0.17, 0.60), "cloth", 0.008)
    b.box((-0.088, 0.285, 0.50), (0.070, 0.050, 0.46), "plastic", 0.014)
    b.box((-0.090, 0.314, 0.36), (0.040, 0.010, 0.13), "cast")
    b.box((-0.074, 0.475, 0.26), (0.018, 0.028, 0.10), "alloy")
    b.lathe([(0.0, 0.085), (0.012, 0.085), (0.014, 0.070), (0.004, 0.0)], 14, ["plastic", "plastic", "cast"], tr(-0.056, 0.14, 0.24) @ rot("Y", 180))
    b.box((-0.03, 0.50, 0.995), (0.040, 0.085, 0.012), "alloy")
    for y in (0.14, 0.44):                                                                # torn hinges
        b.box((-0.03, y, -0.012), (0.030, 0.055, 0.050), "primer", 0.0, rot("Y", 20))
    if not rear:                                                                          # door mirror
        b.box((0.085, belt + 0.055, 0.17), (0.155, 0.095, 0.085), "paint", 0.026)
        b.box((0.085, belt + 0.055, 0.215), (0.125, 0.070, 0.006), "alloy")
        b.box((0.0, belt + 0.02, 0.17), (0.05, 0.035, 0.05), "plastic", 0.006)
    return b


def wheel():
    b = Mesh("Wheel_Detached")
    S = 22
    b.lathe([(-0.085, 0.215), (-0.108, 0.235), (-0.114, 0.285), (-0.098, 0.326), (-0.072, 0.340), (0.072, 0.340), (0.098, 0.326), (0.114, 0.285), (0.108, 0.235), (0.085, 0.215)],
            S, ["hose", "hose", "hose", "tread", "tread", "tread", "hose", "hose", "hose"])
    b.lathe([(0.100, 0.232), (0.096, 0.218), (0.060, 0.205), (-0.095, 0.200)], S, "alloy")           # barrel, seen from inside the rim
    b.lathe([(-0.095, 0.200), (-0.095, 0.222), (-0.085, 0.222)], S, "alloy")
    for k in range(5):
        keep = b.xf
        b.xf = rot("X", 72 * k)
        for s in (-1, 1):                                                                 # split spokes
            n = [(0.060, s * 0.012, 0.045), (0.060, s * 0.040, 0.045), (0.088, s * 0.075, 0.212), (0.088, s * 0.040, 0.212)]
            m = [(x - 0.030, y, z) for x, y, z in n]
            mid = sum((Vector(q) for q in n + m), Vector()) / 8
            b.sw(n, "alloy", (1, 0, -0.1))
            b.sw(m, "cast", (-1, 0, 0))
            for i in range(4):
                q = [n[i], n[(i + 1) % 4], m[(i + 1) % 4], m[i]]
                b.sw(q, "alloy", sum((Vector(p) for p in q), Vector()) / 4 - mid)
        b.lathe([(0.066, 0.007), (0.078, 0.007), (0.078, 0.0)], 6, "cast", tr(0, 0.0, 0.040))
        b.xf = keep
    b.lathe([(0.030, 0.062), (0.070, 0.058), (0.084, 0.022), (0.084, 0.0)], 15, ["alloy", "alloy", "cast"])
    b.lathe([(-0.020, 0.065), (-0.020, 0.160), (0.004, 0.160), (0.004, 0.065)], 20, "rotor")
    b.lathe([(-0.080, 0.0), (-0.075, 0.050), (-0.020, 0.065)], 12, "cast")
    b.tube([(-0.07, 0, 0), (-0.17, 0.02, 0.01)], 0.016, "primer", 6)                      # snapped half shaft
    b.box((-0.01, 0.128, 0.06), (0.065, 0.070, 0.13), "cast", 0.012, rot("X", -24))
    return b


# =============================================================================
# WHAT THE PANELS HIDE
# =============================================================================

def engine_bay():
    b = Mesh("Engine_Bay_Interior")
    W, H, L = 0.72, 0.50, 0.95
    # Inward-facing tub, so it never shows from outside
    n = 5
    for s in (-1, 1):
        for i in range(n):
            z0, z1 = -L * i / n, -L * (i + 1) / n
            w0, w1 = (W - (0.03 * (k % 2)) for k in (i, i + 1))
            b.sw([(s * w0, 0, z0), (s * w1, 0, z1), (s * (w1 - 0.02), H, z1), (s * (w0 - 0.02), H, z0)], "primer", (-s, 0, 0))
    b.sw([(-W, 0, 0), (W, 0, 0), (W, H, 0), (-W, H, 0)], "primer", (0, 0, -1))
    b.sw([(-W, 0.0, 0), (W, 0.0, 0), (W, 0.0, -L), (-W, 0.0, -L)], "cast", (0, 1, 0))
    b.box((0, H - 0.06, -0.045), (1.30, 0.08, 0.06), "plastic", 0.012)                     # cowl
    # V6, set across the bay
    b.box((0, 0.13, -0.40), (0.46, 0.22, 0.36), "cast", 0.02)
    for s in (-1, 1):
        b.box((0.0, 0.285, -0.40 + s * 0.125), (0.48, 0.13, 0.135), "cast", 0.014, rot("X", s * 28))
        b.box((0.0, 0.350, -0.40 + s * 0.165), (0.45, 0.045, 0.115), "alloy", 0.014, rot("X", s * 28))
        for k in range(3):
            x = -0.15 + 0.15 * k
            b.tube([(x, 0.30, -0.40 + s * 0.05), (x, 0.40, -0.40 + s * 0.045), (x, 0.428, -0.40)], 0.022, "alloy", 6)
            b.tube([(x + 0.05, 0.25, -0.40 + s * 0.20), (x + 0.04, 0.16, -0.40 + s * 0.235), (x * 0.6, 0.08, -0.40 + s * 0.20)], 0.018, "rotor", 5)
    b.box((0.0, 0.442, -0.40), (0.42, 0.036, 0.20), "plastic", 0.012, rot("Y", 5))
    c = [(-0.17, 0.4615, -0.325), (0.17, 0.4615, -0.325), (0.17, 0.4615, -0.475), (-0.17, 0.4615, -0.475)]
    b.xf = tr(0, 0, -0.40) @ rot("Y", 5) @ tr(0, 0, 0.40)
    b.decal([c[2], c[3], c[0], c[1]], "cover", (0, 1, 0))
    b.xf = Matrix.Identity(4)
    for y, z, r in ((0.11, -0.40, 0.075), (0.27, -0.50, 0.048), (0.26, -0.31, 0.055)):    # belt drive
        b.lathe([(0.0, 0.0), (0.0, r * 0.4), (0.012, r), (0.034, r), (0.034, r * 0.55), (0.030, 0.0)], 12, ["cast", "alloy", "belt", "alloy", "cast"], tr(0.235, y, z))
    b.tube([(0.258, 0.035, -0.40), (0.258, 0.10, -0.478), (0.258, 0.26, -0.55), (0.258, 0.32, -0.50), (0.258, 0.20, -0.42), (0.258, 0.315, -0.31), (0.258, 0.24, -0.25), (0.258, 0.08, -0.33)], 0.007, "belt", 4, True)
    b.lathe([(0.0, 0.03), (0.025, 0.03), (0.025, 0.0)], 10, "yellow", tr(-0.12, 0.395, -0.25) @ rot("Z", 90))
    # Radiator, shroud and the crash beam in front of it
    rx = rot("Z", -5) @ rot("X", -7)
    b.box((0, 0.22, -0.80), (1.00, 0.36, 0.045), "radiator", 0.0, rx)
    b.box((0, 0.415, -0.79), (1.06, 0.035, 0.07), "plastic", 0.008, rx)
    b.box((0, 0.025, -0.80), (1.06, 0.035, 0.07), "plastic", 0.008, rx)
    b.lathe([(0.0, 0.140), (-0.035, 0.145), (-0.035, 0.165), (0.0, 0.155)], 14, "plastic", tr(-0.16, 0.22, -0.745) @ rot("Y", -90))
    for k in range(5):
        b.box((-0.16, 0.22, -0.735), (0.045, 0.27, 0.006), "hose", 0.0, rot("Z", 72 * k + 9) @ rot("Y", 24) @ tr(0, 0.0, 0), "")
    for s in (-1, 1):
        zig = [(s * 0.55, 0.20, -0.25), (s * 0.59, 0.23, -0.45), (s * 0.52, 0.19, -0.62), (s * 0.57, 0.22, -0.78), (s * 0.50, 0.20, -0.90)]       # buckled frame rails
        for p, q in zip(zig, zig[1:]):
            d = Vector(q) - Vector(p)
            b.box((Vector(p) + Vector(q)) / 2, (0.075, 0.11, d.length + 0.03), "primer", 0.0, d.to_track_quat("Z", "Y").to_matrix().to_4x4())
        b.lathe([(0.0, 0.150), (0.10, 0.145), (0.145, 0.115), (0.150, 0.045), (0.135, 0.0)], 12, ["cast", "primer", "primer", "primer"],
                tr(s * 0.55, 0.26, -0.33) @ rot("X", s * 9 + 6) @ rot("Z", 90 - s * 8))                                                          # shock towers
        b.lathe([(0.0, 0.022), (0.03, 0.016), (0.03, 0.0)], 8, "alloy", tr(s * 0.535, 0.40, -0.335) @ rot("Z", 90))
    bx = [-0.68, -0.42, -0.16, 0.08, 0.36, 0.68]
    bz = [-0.845, -0.90, -0.865, -0.925, -0.90, -0.84]
    for i in range(5):
        p, q = Vector((bx[i], 0.20, bz[i])), Vector((bx[i + 1], 0.20, bz[i + 1]))
        b.box((p + q) / 2, (0.045, 0.105, (q - p).length + 0.02), "primer", 0.0, (q - p).to_track_quat("Z", "Y").to_matrix().to_4x4())
    for s in (-1, 1):                                                                     # closes the nose left & right of the radiator
        b.sw([(s * 0.48, 0, -0.80), (s * W, 0, -0.80), (s * W, 0.40, -0.80), (s * 0.48, 0.42, -0.80)], "plastic", (0, 0, -1))
    b.sw([(-W, -0.02, -0.79), (W, -0.02, -0.79), (W, 0.05, -0.79), (-W, 0.05, -0.79)], "plastic", (0, 0, -1))
    # Battery, air box, brake booster, coolant tank, fuse box, hoses
    b.box((-0.47, 0.27, -0.64), (0.24, 0.19, 0.17), "hose", 0.008, rot("Y", -11))
    b.xf = tr(-0.47, 0.27, -0.64) @ rot("Y", -11)
    b.decal([(0.10, 0.097, -0.07), (-0.10, 0.097, -0.07), (-0.10, 0.097, 0.07), (0.10, 0.097, 0.07)], "battery", (0, 1, 0))
    b.xf = Matrix.Identity(4)
    for dx, k in ((-0.07, "red"), (0.07, "hose")):
        b.lathe([(0.0, 0.013), (0.028, 0.011), (0.028, 0.0)], 6, k, tr(-0.47 + dx, 0.365, -0.60) @ rot("Z", 90))
    b.tube([(-0.54, 0.39, -0.60), (-0.50, 0.44, -0.50), (-0.36, 0.38, -0.36), (-0.24, 0.32, -0.34)], 0.009, "red", 5)
    b.tube([(-0.40, 0.39, -0.60), (-0.36, 0.42, -0.70), (-0.52, 0.34, -0.78)], 0.009, "hose", 5)
    b.box((0.47, 0.30, -0.62), (0.24, 0.19, 0.22), "plastic", 0.022, rot("Y", 9))
    b.tube([(0.40, 0.36, -0.56), (0.30, 0.43, -0.52), (0.18, 0.43, -0.44)], 0.036, "hose", 7)
    b.lathe([(0.0, 0.0), (0.0, 0.06), (0.03, 0.105), (0.075, 0.105), (0.10, 0.05), (0.15, 0.03), (0.15, 0.0)], 14, "hose", tr(-0.42, 0.34, -0.09) @ rot("Y", 90))
    b.box((-0.42, 0.42, -0.21), (0.06, 0.06, 0.10), "tank", 0.012)
    b.box((0.44, 0.38, -0.13), (0.17, 0.13, 0.12), "tank", 0.020, rot("Z", 8))
    b.lathe([(0.0, 0.026), (0.022, 0.026), (0.022, 0.0)], 8, "yellow", tr(0.43, 0.445, -0.13) @ rot("Z", 90))
    b.box((0.22, 0.42, -0.12), (0.16, 0.06, 0.10), "plastic", 0.010)
    b.tube([(0.36, 0.38, -0.78), (0.33, 0.40, -0.68), (0.22, 0.36, -0.60), (0.12, 0.33, -0.54)], 0.024, "hose", 7)
    b.tube([(-0.36, 0.10, -0.77), (-0.34, 0.08, -0.66), (-0.20, 0.12, -0.58)], 0.024, "hose", 7)                                                # lower hose, pulled off its neck
    b.tube([(0.37, 0.36, -0.15), (0.28, 0.30, -0.22), (0.24, 0.24, -0.26)], 0.012, "hose", 5)
    return b


def seat(b, x, z, yaw=0.0):
    b.xf = tr(x, 0, z) @ rot("Y", yaw)
    b.box((0, 0.24, 0.0), (0.40, 0.13, 0.48), "cloth", 0.040, rot("X", -5))
    for s in (-1, 1):
        b.box((s * 0.215, 0.265, 0.01), (0.075, 0.13, 0.44), "cloth", 0.028, rot("X", -5))
        b.box((s * 0.205, 0.55, 0.265), (0.075, 0.42, 0.12), "cloth", 0.028, rot("X", 14))
        b.box((s * 0.17, 0.08, 0.0), (0.04, 0.16, 0.42), "plastic")
        b.tube([(s * 0.05, 0.78, 0.335), (s * 0.05, 0.86, 0.355)], 0.008, "alloy", 5)
    b.box((0, 0.54, 0.285), (0.38, 0.52, 0.12), "cloth", 0.040, rot("X", 14))
    b.box((0, 0.875, 0.355), (0.24, 0.13, 0.09), "cloth", 0.032, rot("X", 10))
    b.box((0.245, 0.20, 0.06), (0.018, 0.07, 0.26), "plastic", 0.006)
    b.xf = Matrix.Identity(4)


def airbag(b, c, r, seed, tilt):
    """Limp, creased nylon cushion. r: half sizes."""
    nu, nv = 13, 8
    rng = np.random.default_rng(seed)
    ph = rng.uniform(0, 6, 4)
    P = []
    for j in range(nv + 1):
        v = PI * j / nv
        row = []
        for i in range(nu):
            u = 2 * PI * i / nu
            k = 1 + 0.045 * math.sin(3 * u + ph[0]) * math.sin(v) + 0.06 * abs(math.sin(5 * u + ph[1])) * math.sin(v) ** 2 - 0.05 * abs(math.cos(4 * v + ph[2]))
            sq = math.sin(v) ** 0.7
            row.append(Vector((r[0] * sq * math.cos(u) * k, r[1] * sq * math.sin(u) * k, r[2] * math.cos(v) * (1 - 0.14 * sq * max(0, math.cos(v))))))
        P.append(row)
    b.xf = tr(*c) @ tilt
    for j in range(nv):
        for i in range(nu):
            k = (i + 1) % nu
            q = [P[j][i], P[j][k], P[j + 1][k], P[j + 1][i]]
            b.sw(q[1:] if j == 0 else (q[:3] if j == nv - 1 else q), "nylon", sum(q, Vector()) / 4)
    b.xf = Matrix.Identity(4)


def cabin():
    b = Mesh("Cabin_Interior_Reveal")
    W, L = 0.72, 2.10
    b.sw([(-W, 0.0, 0), (W, 0.0, 0), (W, 0.0, L), (-W, 0.0, L)], "carpet", (0, 1, 0))
    b.box((0, 0.045, 1.05), (0.24, 0.09, 1.9), "carpet", 0.03)
    # Dashboard: one profile swept across the car
    prof = [(0.02, 0.18), (0.02, 0.455), (0.16, 0.475), (0.34, 0.462), (0.40, 0.425), (0.405, 0.36), (0.36, 0.25), (0.30, 0.18)]       # (z, y)
    mid = (0.20, 0.33)
    xs = [-0.70, -0.36, 0, 0.36, 0.70]
    for x0, x1 in zip(xs, xs[1:]):
        for (z0, y0), (z1, y1) in zip(prof, prof[1:] + prof[:1]):
            b.sw([(x0, y0, z0), (x1, y0, z0), (x1, y1, z1), (x0, y1, z1)], "plastic", (0, (y0 + y1) / 2 - mid[1], (z0 + z1) / 2 - mid[0]))
    for s in (-1, 1):
        b.sw([(s * 0.70, y, z) for z, y in prof], "plastic", (s, 0, 0))
    b.box((-0.36, 0.480, 0.33), (0.36, 0.055, 0.16), "plastic", 0.020)                     # binnacle
    b.decal([(-0.50, 0.405, 0.408), (-0.22, 0.405, 0.408), (-0.22, 0.495, 0.413), (-0.50, 0.495, 0.413)], "cluster", (0, 0, 1))
    b.box((0, 0.475, 0.375), (0.27, 0.150, 0.022), "plastic", 0.006, rot("X", -8))
    b.decal([(-0.12, 0.412, 0.397), (0.12, 0.412, 0.397), (0.12, 0.536, 0.380), (-0.12, 0.536, 0.380)], "screen", (0, 0, 1))
    for x in (-0.62, -0.16, 0.19, 0.62):
        b.box((x, 0.385, 0.408), (0.10, 0.045, 0.014), "cast", 0.004)
    b.box((0.37, 0.27, 0.375), (0.36, 0.11, 0.02), "plastic", 0.006, rot("X", 22))         # glove box, knocked open
    b.box((0, 0.20, 0.60), (0.21, 0.20, 0.62), "plastic", 0.022)                           # console
    b.box((0, 0.335, 0.86), (0.19, 0.07, 0.26), "cloth", 0.022)
    b.tube([(0, 0.29, 0.56), (0, 0.38, 0.58)], 0.010, "alloy", 6)
    b.box((0, 0.40, 0.585), (0.045, 0.055, 0.045), "hose", 0.014)
    for z in (0.66, 0.74):
        b.lathe([(0.0, 0.036), (0.004, 0.036), (0.003, 0.0)], 10, "hose", tr(0.04, 0.302, z) @ rot("Z", 90))
    # Steering wheel & both front airbags, driver on the left
    b.xf = tr(-0.36, 0.475, 0.565) @ rot("X", -24)
    b.tube([(0.185 * math.cos(2 * PI * k / 16), 0.185 * math.sin(2 * PI * k / 16), 0) for k in range(16)], 0.016, "hose", 6, True)
    b.lathe([(-0.05, 0.05), (0.012, 0.062), (0.016, 0.0)], 10, "plastic", rot("Y", -90))
    for a in (0, 180, 270):
        b.box((0.11 * math.cos(math.radians(a)), 0.11 * math.sin(math.radians(a)), -0.004), (0.13, 0.034, 0.014), "alloy", 0.0, rot("Z", a))
    b.tube([(0, 0, -0.03), (0, 0, -0.22)], 0.032, "plastic", 7)
    b.xf = Matrix.Identity(4)
    airbag(b, (-0.36, 0.535, 0.690), (0.265, 0.250, 0.125), 3, rot("X", -20))
    b.xf = tr(-0.36, 0.535, 0.690) @ rot("X", -20)
    b.decal([(-0.085, -0.045, 0.1290), (0.085, -0.045, 0.1290), (0.085, 0.045, 0.1290), (-0.085, 0.045, 0.1290)], "srs", (0, 0, 1))
    b.xf = Matrix.Identity(4)
    airbag(b, (0.37, 0.600, 0.555), (0.275, 0.215, 0.215), 8, rot("X", -12))
    b.box((0.37, 0.487, 0.26), (0.30, 0.010, 0.13), "plastic", 0.0, rot("X", 48))          # its door, blown open
    for dx in (-0.06, 0.06):
        b.box((-0.36 + dx, 0.12, 0.25), (0.05, 0.09, 0.016), "alloy", 0.004, rot("X", 28))
    seat(b, -0.36, 0.98)
    seat(b, 0.36, 0.95, -4)
    b.box((0, 0.22, 1.66), (1.26, 0.15, 0.46), "cloth", 0.045, rot("X", -5))               # rear bench
    b.box((0, 0.53, 1.91), (1.26, 0.52, 0.13), "cloth", 0.040, rot("X", 14))
    for x in (-0.40, 0, 0.40):
        b.box((x, 0.825, 1.975), (0.24, 0.10, 0.08), "cloth", 0.026, rot("X", 8))
    for s in (-1, 1):                                                                     # seat belts on the pillars
        b.tube([(s * 0.66, 0.84, 1.24), (s * 0.655, 0.45, 1.26), (s * 0.65, 0.10, 1.22)], 0.014, "hose", 4)
        b.box((s * 0.28, 0.02, 1.34), (0.34, 0.015, 0.20), "hose", 0.0)
    return b


def boot():
    b = Mesh("Trunk_Interior_Reveal")
    W, L, H = 0.60, 0.90, 0.24
    b.sw([(-W, 0.0, 0), (W, 0.0, 0), (W, 0.0, L), (-W, 0.0, L)], "carpet", (0, 1, 0))
    for s in (-1, 1):
        b.sw([(s * W, 0, 0), (s * W, 0, L), (s * (W - 0.02), H, L), (s * (W - 0.02), H, 0)], "carpet", (-s, 0, 0))
        b.box((s * (W - 0.05), 0.09, 0.30), (0.14, 0.18, 0.40), "carpet", 0.04)            # wheel houses
    b.sw([(-W, 0, L), (W, 0, L), (W, 0.16, L), (-W, 0.16, L)], "plastic", (0, 0, -1))
    zig = [-0.60, -0.36, -0.12, 0.16, 0.40, 0.60]
    for i in range(5):                                                                    # rear panel & bent crash beam behind the bumper
        z0, z1 = (L + 0.005 + 0.03 * (k % 2) for k in (i, i + 1))
        b.sw([(zig[i], -0.24, z0), (zig[i + 1], -0.24, z1), (zig[i + 1], 0.16, z1), (zig[i], 0.16, z0)], "primer", (0, 0, 1))
        p, q = Vector((zig[i], -0.08, z0 + 0.03)), Vector((zig[i + 1], -0.08, z1 + 0.03))
        b.box((p + q) / 2, (0.04, 0.10, (q - p).length + 0.02), "primer", 0.0, (q - p).to_track_quat("Z", "Y").to_matrix().to_4x4())
    b.box((0, 0.165, L), (1.16, 0.018, 0.06), "plastic", 0.005)
    b.box((0, 0.172, L - 0.01), (0.08, 0.02, 0.05), "alloy", 0.004)
    # Spare wheel, standing proud of its well
    sp = tr(-0.17, 0.075, 0.44) @ rot("X", 7) @ rot("Z", 90)
    b.lathe([(-0.055, 0.19), (-0.070, 0.215), (-0.068, 0.275), (-0.045, 0.295), (0.045, 0.295), (0.068, 0.275), (0.070, 0.215), (0.055, 0.19)], 20,
            ["hose", "hose", "tread", "tread", "tread", "hose", "hose"], sp)
    b.lathe([(0.058, 0.192), (0.030, 0.165), (0.020, 0.07), (0.040, 0.055), (0.060, 0.0)], 16, ["yellow", "yellow", "yellow", "hose"], sp)
    for x, z, yaw, h in ((0.30, 0.34, 12, 0.30), (0.36, 0.64, -20, 0.27)):                 # paper grocery bags
        b.xf = tr(x, 0.003, z) @ rot("Y", yaw) @ rot("Z", -6)
        w, d = 0.13, 0.085
        ring = [(-w, -d), (w, -d), (w, d), (-w, d)]
        for (x0, z0), (x1, z1) in zip(ring, ring[1:] + ring[:1]):
            n = Vector(((x0 + x1) / 2, 0, (z0 + z1) / 2))
            t = Vector((0, 1, 0)).cross(n).normalized()
            p0, p1 = sorted((Vector((x0, 0, z0)), Vector((x1, 0, z1))), key=lambda p: p.dot(t))
            b.decal([p0, p1, p1 * 1.06 + Vector((0, h, 0)), p0 * 1.06 + Vector((0, h, 0))], "bag", n)
            b.sw([p0, p1, p1 * 1.06 + Vector((0, h, 0)), p0 * 1.06 + Vector((0, h, 0))], "bread", -n)
        b.tube([(-0.05, 0.06, 0.02), (-0.08, h + 0.14, 0.03)], 0.030, "bread", 7)
        b.box((0.055, h - 0.02, 0.0), (0.10, 0.14, 0.05), "orange", 0.006, rot("Z", 8))
        b.box((0.0, h + 0.01, -0.03), (0.09, 0.09, 0.07), "green", 0.030, rot("Y", 30))
        b.xf = Matrix.Identity(4)
    b.xf = tr(-0.36, 0.0, 0.76) @ rot("Y", 14)                                            # first-aid kit and jumper cables
    b.box((0, 0.075, 0), (0.25, 0.13, 0.17), "red", 0.014)
    b.decal([(-0.06, 0.020, 0.0865), (0.06, 0.020, 0.0865), (0.06, 0.130, 0.0865), (-0.06, 0.130, 0.0865)], "aid", (0, 0, 1))
    b.decal([(-0.07, 0.1415, 0.07), (0.07, 0.1415, 0.07), (0.07, 0.1415, -0.07), (-0.07, 0.1415, -0.07)], "aid", (0, 1, 0))
    b.xf = Matrix.Identity(4)
    b.tube([(0.02, 0.02, 0.72), (0.12, 0.03, 0.80), (0.05, 0.05, 0.84), (-0.07, 0.03, 0.79), (-0.02, 0.05, 0.70), (0.10, 0.06, 0.72)], 0.010, "red", 5)
    return b


def clear_uv(rect, u, v):
    x, y, w, h = rect
    return ((x + 3 + u * (w - 6)) / N, 1 - (y + 3 + (1 - v) * (h - 6)) / N)


def windshield():
    b = Mesh("Windshield_Spiderweb")
    nx, ny = 12, 6

    def p(i, j):
        u, v = i / nx, j / ny
        d = 0.0
        for cu, cv, r, k in ((0.32, 0.48, 0.34, 0.045), (0.72, 0.61, 0.22, 0.025)):        # pushed out where heads hit it
            d += k * max(0.0, 1 - math.hypot(u - cu, (v - cv) * 0.8) / r)
        return (u - 0.5, v, 0.05 * (2 * u - 1) ** 2 - d)
    for i in range(nx):
        for j in range(ny):
            c = [(i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1)]
            b.face([p(*q) for q in c], [clear_uv(WEB, 1 - q[0] / nx, q[1] / ny) for q in c], "CrashClear", (0, 0, -1))
    return b


def puddle(name, rect):
    b = Mesh(name)
    r = 0.55
    for i in range(2):
        for j in range(2):
            c = [(i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1)]
            b.face([((u - 1) * r, 0, (v - 1) * r) for u, v in c], [clear_uv(rect, u / 2, v / 2) for u, v in c], "CrashClear", (0, 1, 0))
    return b


# =============================================================================

def build():
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob)
    mats = build_materials()
    root = bpy.data.objects.new("v15_crash_parts", None)
    bpy.context.scene.collection.objects.link(root)
    parts = [bumper(False), bumper(True), hood(), trunk(), door("Door_FL", -1, False), door("Door_FR", 1, False), door("Door_RL", -1, True), door("Door_RR", 1, True),
             wheel(), engine_bay(), cabin(), boot(), windshield(), puddle("Puddle_Oil", OIL), puddle("Puddle_Coolant", COOLANT)]
    at = 0.0
    for m in parts:
        print(f"    {m.name:22s} {m.tris():5,d} tris  {m.mats}")
        m.finish(mats, root, at)
        at += 2.2
    bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", export_yup=True, export_materials="EXPORT", export_tangents=True)


def check_file():
    """Everything here is measured on the exported file."""
    data = OUT.read_bytes()
    jl = struct.unpack_from("<I", data, 12)[0]
    g = json.loads(data[20:20 + jl])
    blob = data[20 + jl + 8:]
    tris, low = 0, 1e9
    for node in g["nodes"]:
        if "mesh" not in node:
            continue
        mine = 1e9
        for p in g["meshes"][node["mesh"]]["primitives"]:
            tris += g["accessors"][p["indices"]]["count"] // 3
            mine = min(mine, g["accessors"][p["attributes"]["POSITION"]]["min"][1] + node.get("translation", (0, 0, 0))[1])
        assert abs(mine) < 5e-4, (node["name"], mine)
        low = min(low, mine)
    print(f"\n  {OUT.name}: {OUT.stat().st_size:,} bytes, {tris:,} tris, {len(g['materials'])} materials, {len(g['images'])} images, min_y {low:+.4f}")
    assert tris <= MAX_TRIS and not set(WANT) - {n["name"] for n in g["nodes"]}
    assert [m for m in g["materials"] if m["name"] == "CrashClear"][0]["alphaMode"] == "BLEND"
    for i, im in enumerate(g["images"]):
        bv = g["bufferViews"][im["bufferView"]]
        png = TMP / f"check_{i}.png"
        png.write_bytes(blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]])
        img = bpy.data.images.load(str(png))
        img.colorspace_settings.name = "Non-Color"
        px = np.empty(len(img.pixels), np.float32)
        img.pixels.foreach_get(px)
        rgb = px.reshape(-1, img.channels)[:, :3] * 255
        print(f"    PNG {im['name']:14s} {img.size[0]}x{img.size[1]}  max RGB {rgb.max():5.1f}  mean {rgb.mean():5.1f}")
        assert rgb.max() >= MIN_PEAK and max(img.size) <= 1024, im["name"]
        bpy.data.images.remove(img)


def render(folder):
    """Contact sheet: each part from two sides, with the game's backface culling."""
    folder.mkdir(parents=True, exist_ok=True)
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.samples, sc.cycles.use_denoising = 16, True
    sc.render.resolution_x, sc.render.resolution_y = 640, 480
    sc.view_settings.view_transform = "Standard"
    w = bpy.data.worlds.new("w")
    sc.world = w
    w.use_nodes = True
    w.node_tree.nodes["Background"].inputs[0].default_value = (0.62, 0.72, 0.85, 1)
    sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
    sun.data.energy, sun.rotation_euler = 2.6, (math.radians(42), 0, math.radians(150))
    sc.collection.objects.link(sun)
    for m in bpy.data.materials:
        if m.use_nodes and m.use_backface_culling:
            nt = m.node_tree
            out = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
            mx, t, geo = nt.nodes.new("ShaderNodeMixShader"), nt.nodes.new("ShaderNodeBsdfTransparent"), nt.nodes.new("ShaderNodeNewGeometry")
            nt.links.new(geo.outputs["Backfacing"], mx.inputs[0])
            nt.links.new(out.inputs["Surface"].links[0].from_socket, mx.inputs[1])
            nt.links.new(t.outputs[0], mx.inputs[2])
            nt.links.new(mx.outputs[0], out.inputs["Surface"])
    bpy.ops.mesh.primitive_plane_add(size=120, location=(15, 0, -0.002))
    gm = bpy.data.materials.new("ground")
    gm.use_nodes = True
    gm.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.16, 0.16, 0.17, 1)
    bpy.context.object.data.materials.append(gm)
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    cam.data.lens = 40
    for ob in [o for o in bpy.data.objects if o.name in (sys.argv[sys.argv.index("--only") + 1].split(",") if "--only" in sys.argv else WANT)]:
        c = sum((ob.matrix_world @ Vector(q) for q in ob.bound_box), Vector()) / 8
        r = max(ob.dimensions) * 0.5 + 0.12
        for k, d in enumerate(((1.1, 1.0, -1.5), (-1.2, 1.25, 1.4))):
            cam.location = c + (G2B @ Vector(d)).normalized() * r * 3.0
            cam.rotation_euler = (c - cam.location).to_track_quat("-Z", "Y").to_euler()
            for o in bpy.data.objects:
                o.hide_render = o.name in WANT and o is not ob
            sc.render.filepath = str(folder / f"{ob.name}_{k}.png")
            bpy.ops.render.render(write_still=True)


def main():
    try:
        build()
        check_file()
        if RENDER:
            render(RENDER)
    finally:
        for f in TMP.iterdir():
            f.unlink()
        TMP.rmdir()
    print("\n  v15_crash_parts.glb verified")


if __name__ == "__main__":
    main()
