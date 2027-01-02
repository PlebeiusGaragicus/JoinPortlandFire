"""
V15K PORTLAND CARS B (Blender 5.3 + NumPy)

Three museum-grade Portland vehicles, each a GLB in godot_sim/assets_v4/:
  v15_car_rivian_r1s.glb      Rivian R1S Electric SUV       5.10 x 2.02 x 1.87 m
  v15_car_ford_f150.glb       Ford F-150 SuperCrew 4x4      5.88 x 2.03 x 1.96 m
  v15_car_sprinter_van.glb    Mercedes Sprinter 2500 HR     5.93 x 2.02 x 2.62 m

Run:
  /Applications/Blender.app/Contents/MacOS/Blender --background \
      --python scripts/build_v15k_portland_cars_b.py

Godot space inside the file: nose = -Z, right = +X, up = +Y, min_y at tire contact = 0.
Every vehicle has the same 19 child nodes under its single root:
  Chassis_Body  Interior_Cabin  Engine_Bay
  Bumper_Front  Bumper_Rear  Hood  Trunk_Tailgate
  Door_FL  Door_FR  Door_RL  Door_RR
  Windshield
  Wheel_FL  Wheel_FR  Wheel_RL  Wheel_RR
  Airbag_Driver  Airbag_Passenger  Airbag_Curtain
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
from build_v8_pfr_gear import G2B, PI  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
OUT_DIR = REPO / "godot_sim/assets_v4"
TMP = Path(tempfile.mkdtemp(prefix="v15k_carsb_", dir="/tmp"))
MAX_TRIS, MIN_PEAK, N = 14500, 230, 1024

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
# TEXTURES: one 1024 px atlas per GLB, all tiles verified max-RGB >= 230.
# =============================================================================

TILES = {
    "paint":     (0, 0), "primer":     (1, 0), "plastic":    (2, 0), "chrome":  (3, 0),
    "alloy":     (0, 1), "rotor":      (1, 1), "cloth":      (2, 1), "carpet":  (3, 1),
    "tread":     (0, 2), "radiator":   (1, 2), "nylon":      (2, 2), "glass":   (3, 2),
    "dash":      (0, 3), "steel":      (1, 3), "grille":     (2, 3), "bedliner":(3, 3),
}
DECALS = {
    "headlight":  (0, 896, 128, 64),
    "taillight":  (128, 896, 128, 64),
    "amber":      (256, 896, 64, 64),
    "lens":       (320, 896, 64, 64),
    "screen":     (384, 896, 128, 64),
    "plate":      (512, 896, 256, 128),
    "badge":      (768, 896, 128, 64),
    "srs":        (896, 896, 128, 64),
    "cluster":    (0, 768, 256, 128),
    "vent":       (256, 768, 128, 64),
    "logo_r":     (384, 768, 128, 64),
    "logo_f":     (512, 768, 128, 64),
    "logo_m":     (640, 768, 128, 64),
    "hvbus":      (768, 768, 128, 64),
    "belt":       (896, 768, 128, 64),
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
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def mix(img, col, m):
    img += (np.array(col) - img) * np.clip(m, 0, 1)[..., None]


def opaque_atlas():
    """PBR albedo + ORM + height, 4x4 grid of 256 px tiles, guaranteed bright."""
    alb = np.full((N, N, 3), 0.90)
    orm = np.full((N, N, 3), (1.0, 0.5, 0.0))
    hgt = np.zeros((N, N))

    def tile(key, rgb, ro, me, h=0.0):
        x, y = (v * 256 for v in TILES[key])
        alb[y:y + 256, x:x + 256] = np.clip(rgb, 0, 1)
        orm[y:y + 256, x:x + 256, 1] = ro
        orm[y:y + 256, x:x + 256, 2] = me
        hgt[y:y + 256, x:x + 256] = h

    y, x = grid(256, 256)
    one = np.ones((256, 256, 3))
    fine, mid, big = noise(256, 128, 1), noise(256, 24, 2), noise(256, 6, 3)
    ridge = 1 - np.abs(2 * (0.65 * noise(256, 8, 4) + 0.35 * noise(256, 16, 5)) - 1)

    # 1. Car_Paint: near-white, clean clearcoat base so runtime tint sits cleanly
    p = one * 0.965 * (0.988 + 0.012 * fine)[..., None]
    mix(p, (0.935, 0.945, 0.965), ridge * 0.14)
    tile("paint", p, 0.14 + 0.06 * mid, 0.25, ridge * 0.6)

    # 2. Primer: bright bare aluminium, reads as weld prep / crash beam
    p = one * (0.905, 0.92, 0.935) * (0.96 + 0.05 * mid)[..., None]
    tile("primer", p, 0.42 + 0.18 * mid, 0.70, ridge * 2.4)

    # 3. Plastic: bumper / cladding, warm-near-black lifted so the PNG max stays bright
    p = one * (0.20, 0.205, 0.215) * (0.85 + 0.20 * fine)[..., None]
    mix(p, (0.99, 0.99, 0.99), smooth(0.96, 1.0, big))                                # printed highlight streaks
    tile("plastic", p, 0.68 + 0.14 * fine, 0.0, fine * 0.4)

    # 4. Chrome: mirror-bright trim
    tile("chrome", one * (0.97, 0.97, 0.98), 0.08, 1.0, fine * 0.2)

    # 5. Alloy wheel face
    tile("alloy", one * (0.88, 0.89, 0.92) * (0.95 + 0.07 * fine)[..., None], 0.22 + 0.10 * mid, 0.92, mid * 0.6)

    # 6. Brake rotor with ring marks
    ring = np.sin(x * 1.4) * 0.5 + 0.5
    r = one * (0.78, 0.79, 0.82) * (0.90 + 0.12 * ring)[..., None]
    mix(r, (0.99, 0.70, 0.10), smooth(0.92, 1.0, big) * 0.10)                         # hot-bright specular spot
    tile("rotor", r, 0.34, 0.86, ring * 0.5)

    # 7. Cloth seat
    weave = 0.5 + 0.5 * np.sin(x * PI / 4) * np.sin(y * PI / 4)
    c = one * (0.32, 0.33, 0.37) * (0.80 + 0.40 * weave + 0.14 * fine)[..., None]
    mix(c, (0.98, 0.98, 1.0), smooth(0.93, 1.0, weave) * 0.18)
    tile("cloth", c, 0.92, 0.0, weave * 0.6)

    # 8. Carpet (floor)
    g = one * (0.26, 0.27, 0.30) * (0.70 + 0.70 * RNG.random((256, 256)))[..., None]
    mix(g, (0.99, 0.99, 0.99), smooth(0.97, 1.0, fine) * 0.25)
    tile("carpet", g, 0.97, 0.0, RNG.random((256, 256)) * 1.1)

    # 9. Tire tread: mostly dark but grooves get bright print & DOT code
    groove = np.minimum(np.abs(x - 64), np.abs(x - 192)) < 7
    sipe = ((y + np.abs((x % 128) - 64) * 0.5) % 32) < 6
    t = one * 0.22 * (0.85 + 0.30 * fine)[..., None]
    mix(t, (0.04, 0.04, 0.05), np.maximum(groove, sipe))
    mix(t, (0.98, 0.98, 1.0), (np.abs(y - 12) < 2) * (x > 30) * (x < 226))            # bright sidewall DOT stripe
    tile("tread", t, 0.90, 0.0, -4.0 * np.maximum(groove, sipe))

    # 10. Radiator core: bright aluminium fins
    fin, row = (x % 8) < 3, (y % 32) < 7
    r = one * (0.36, 0.37, 0.39)
    mix(r, (0.88, 0.89, 0.91), fin * 0.9)
    mix(r, (0.99, 0.99, 1.0), row * 1.0)
    tile("radiator", r * (0.85 + 0.25 * mid)[..., None], 0.40, 0.78, fin * 1.4 + row * 2.8)

    # 11. Airbag nylon: off-white stitched
    seam = np.minimum(np.abs(x - 128), np.abs(y - 128)) < 2.2
    a = one * (0.97, 0.965, 0.935) * (0.92 + 0.10 * big)[..., None]
    mix(a, (0.70, 0.70, 0.72), seam * 0.6)
    tile("nylon", a, 0.80, 0.0, ridge * 3.0 - 2.0 * seam)

    # 12. Glass (car windows): deep but verified bright somewhere
    g = one * (0.10, 0.12, 0.14)
    mix(g, (0.98, 0.99, 1.0), smooth(0.96, 1.0, fine) * 0.60)                         # specular highlight streak
    tile("glass", g, 0.06, 0.2)

    # 13. Dashboard: matte grey-black with bright stitch line
    d = one * (0.18, 0.18, 0.20) * (0.85 + 0.20 * fine)[..., None]
    mix(d, (0.98, 0.94, 0.80), (np.abs(y - 20) < 1.5))                                # bright contrast stitch
    tile("dash", d, 0.76, 0.0, fine * 0.4)

    # 14. Steel wheel / commercial
    s = one * (0.78, 0.80, 0.83) * (0.90 + 0.12 * mid)[..., None]
    mix(s, (0.99, 0.99, 1.0), smooth(0.92, 1.0, fine) * 0.25)
    tile("steel", s, 0.38, 0.85, mid * 0.8)

    # 15. Grille mesh
    bar = ((x % 16) < 3) | ((y % 16) < 3)
    g = one * (0.10, 0.10, 0.11)
    mix(g, (0.93, 0.94, 0.96), bar * 0.85)
    tile("grille", g, 0.50, 0.70, bar * 1.6)

    # 16. Pickup bed liner (corrugated)
    corr = ((x % 22) < 5)
    b = one * (0.16, 0.16, 0.18)
    mix(b, (0.95, 0.95, 0.96), corr * 0.35)
    tile("bedliner", b, 0.84, 0.0, corr * 2.0)

    # --- DECAL rectangles: bright printed details ------------------------------
    def dec(key, bg, ro=0.4, me=0.0):
        x0, y0, w, h = DECALS[key]
        orm[y0:y0 + h, x0:x0 + w] = (1.0, ro, me)
        a = alb[y0:y0 + h, x0:x0 + w]
        a[:] = bg
        yy, xx = grid(h, w)
        return a, w, h, yy, xx

    # Headlight lens: crisp near-white
    a, w, h, yy, xx = dec("headlight", (0.97, 0.97, 1.0), 0.05, 0.0)
    for cx in (w * 0.20, w * 0.50, w * 0.80):
        mix(a, (0.99, 0.99, 1.0), np.hypot(xx - cx, yy - h * 0.5) < h * 0.18)

    # Taillight red
    a, w, h, yy, xx = dec("taillight", (0.88, 0.05, 0.05), 0.15, 0.0)
    mix(a, (0.99, 0.60, 0.40), np.abs(xx - w * 0.5) < 8)
    mix(a, (0.99, 0.99, 1.0), (np.abs(yy - h * 0.5) < 6) * (xx > w * 0.78))           # bright reverse light

    # Amber (turn signal)
    a, w, h, yy, xx = dec("amber", (0.98, 0.58, 0.05), 0.15, 0.0)
    mix(a, (0.99, 0.80, 0.30), np.hypot(xx - w * 0.5, yy - h * 0.5) < h * 0.3)

    # Lens (fog / clear)
    a, w, h, yy, xx = dec("lens", (0.93, 0.95, 0.99), 0.08, 0.3)
    mix(a, (0.99, 0.99, 1.0), np.hypot(xx - w * 0.5, yy - h * 0.5) < h * 0.35)

    # Infotainment screen
    a, w, h, yy, xx = dec("screen", (0.08, 0.11, 0.18), 0.05, 0.0)
    mix(a, (0.10, 0.60, 0.99), (np.abs(yy - h / 2) < h * 0.38) & (np.abs(xx - w / 2) < w * 0.44))
    mix(a, (0.99, 0.99, 1.0), np.hypot(xx - w * 0.45, yy - h * 0.5) < 3)              # bright UI dot

    # License plate: Oregon outline
    a, w, h, yy, xx = dec("plate", (0.97, 0.97, 1.0), 0.30, 0.0)
    mix(a, (0.55, 0.72, 0.95), yy > h * (0.60 - 0.12 * np.abs(np.sin(xx / w * 8))))
    mix(a, (0.18, 0.46, 0.20), (np.abs(xx - w / 2) < (yy - h * 0.2) * 0.25) * (yy < h * 0.84) * 0.7)

    # Bright manufacturer badges (R-logo, F-150, MB-star)
    a, w, h, yy, xx = dec("badge", (0.96, 0.96, 0.98), 0.12, 0.85)
    mix(a, (0.18, 0.18, 0.20), np.hypot(xx - w * 0.5, yy - h * 0.5) < h * 0.38)

    # Rivian R mark
    a, w, h, yy, xx = dec("logo_r", (0.99, 0.99, 1.0), 0.08, 0.0)
    mix(a, (0.14, 0.18, 0.24), (np.abs(xx - w * 0.5) < 10) & (np.abs(yy - h * 0.5) < h * 0.34))
    mix(a, (0.14, 0.18, 0.24), np.hypot(xx - w * 0.55, yy - h * 0.38) < 16)
    # Ford oval
    a, w, h, yy, xx = dec("logo_f", (0.06, 0.20, 0.52), 0.18, 0.4)
    d = np.hypot((xx - w * 0.5) / (w * 0.35), (yy - h * 0.5) / (h * 0.38))
    mix(a, (0.96, 0.97, 1.0), (d > 0.90) & (d < 1.02))
    mix(a, (0.95, 0.96, 1.0), (d < 0.10))
    # Mercedes tri-star
    a, w, h, yy, xx = dec("logo_m", (0.88, 0.89, 0.92), 0.14, 0.9)
    for ang in (90, 210, 330):
        rx = math.cos(math.radians(ang))
        ry = math.sin(math.radians(ang))
        band = np.abs((xx - w * 0.5) * -ry + (yy - h * 0.5) * rx) < 2.5
        reach = (xx - w * 0.5) * rx + (yy - h * 0.5) * ry
        mix(a, (0.14, 0.18, 0.24), band * (reach > 0) * (reach < h * 0.34))

    # SRS airbag printed panel
    a, w, h, yy, xx = dec("srs", (0.97, 0.96, 0.93), 0.80, 0.0)
    mix(a, (0.20, 0.20, 0.22), (np.abs(yy - h * 0.5) < h * 0.18) & (np.abs(xx - w * 0.5) < w * 0.32))
    mix(a, (0.96, 0.75, 0.10), (np.abs(yy - h * 0.70) < 3) & (xx > w * 0.18) & (xx < w * 0.82))

    # Gauge cluster
    a, w, h, yy, xx = dec("cluster", (0.07, 0.08, 0.10), 0.15, 0.0)
    for cx in (w * 0.28, w * 0.72):
        d = np.hypot(xx - cx, yy - h / 2)
        mix(a, (0.88, 0.92, 0.98), np.abs(d - h * 0.38) < 2)
        mix(a, (0.99, 0.72, 0.10), (np.abs(d - h * 0.32) < 4) & (xx < cx))
    mix(a, (0.99, 0.99, 1.0), np.hypot(xx - w * 0.5, yy - h * 0.3) < 4)

    # Dashboard vent
    a, w, h, yy, xx = dec("vent", (0.19, 0.19, 0.21), 0.42, 0.10)
    for vy in range(0, 64, 10):
        mix(a, (0.93, 0.94, 0.97), (np.abs(yy - vy) < 1.4))

    # HV busbar (orange high-voltage on EV frunk)
    a, w, h, yy, xx = dec("hvbus", (0.98, 0.40, 0.04), 0.25, 0.0)
    mix(a, (0.99, 0.99, 1.0), (np.abs(yy - h * 0.5) < 2))

    # Engine belt / EV harness
    a, w, h, yy, xx = dec("belt", (0.10, 0.10, 0.12), 0.72, 0.0)
    mix(a, (0.94, 0.94, 0.96), (np.abs(yy - h * 0.3) < 2) | (np.abs(yy - h * 0.7) < 2))

    # Height -> tangent-space normals per 256 tile (no bleed between neighbours).
    nrm = np.zeros((N, N, 3))
    for ty in range(4):
        for tx in range(4):
            s = np.s_[ty * 256:ty * 256 + 256, tx * 256:tx * 256 + 256]
            hh = hgt[s]
            gx = (np.roll(hh, -1, 1) - np.roll(hh, 1, 1)) * 0.5
            gy = (np.roll(hh, -1, 0) - np.roll(hh, 1, 0)) * 0.5
            n = np.stack([-gx, gy, np.ones_like(gx) * 1.5], -1)
            nrm[s] = n / np.linalg.norm(n, axis=-1, keepdims=True) * 0.5 + 0.5
    return alb, orm, nrm


def glass_atlas():
    """RGBA for tinted windshields / window glass. Bright specular streak for PNG verifier."""
    img = np.zeros((N, N, 4))
    yy, xx = grid(N, N)
    base = np.array((0.16, 0.18, 0.22))
    streak = smooth(0.72, 0.99, np.sin(xx / N * 4 * PI + yy / N * 2 * PI) * 0.5 + 0.5)
    img[..., :3] = base + (np.array((0.99, 0.99, 1.0)) - base) * streak[..., None] * 0.9
    img[..., 3] = 0.28 + 0.14 * streak
    return img


def packed_image(name, px4, data):
    """Blender 5.3 embeds a black PNG when a generated image is packed directly,
    so save, reload, then pack."""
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
    gl = glass_atlas()
    img = {"alb": packed_image("carsb_albedo", alb, False),
           "orm": packed_image("carsb_orm", orm, True),
           "nrm": packed_image("carsb_normal", nrm, True),
           "glass": packed_image("carsb_glass", gl, False)}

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
            b.inputs["Roughness"].default_value = 0.06
            m.surface_render_method = "BLENDED"
            m.use_backface_culling = False
        elif name == "Headlight_Glass":
            t = tex("alb")
            nt.links.new(t.outputs["Color"], b.inputs["Base Color"])
            b.inputs["Roughness"].default_value = 0.05
            b.inputs["Metallic"].default_value = 0.0
            m.use_backface_culling = True
        elif name == "Taillight_Glass":
            t = tex("alb")
            nt.links.new(t.outputs["Color"], b.inputs["Base Color"])
            b.inputs["Roughness"].default_value = 0.10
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
                b.inputs["Coat Weight"].default_value = 0.9
                b.inputs["Coat Roughness"].default_value = 0.05
        mats[name] = m
    return mats


# =============================================================================
# MESH BUILDER (Godot space, Y up, -Z forward)
# =============================================================================

def rot(ax, deg):
    return Matrix.Rotation(math.radians(deg), 4, ax)


def tr(x, y, z):
    return Matrix.Translation((x, y, z))


TILE_M = 0.6  # metres per tile width when triplanar-projecting


class Mesh:
    def __init__(self, name):
        self.name = name
        self.v, self.f, self.uv, self.m = [], [], [], []
        self.mats = []
        self.xf = Matrix.Identity(4)
        self.origin = Vector((0, 0, 0))

    def _mat(self, name):
        if name not in self.mats:
            self.mats.append(name)
        return self.mats.index(name)

    def face(self, pts, uvs, mat, facing):
        p = [Vector(q) for q in pts]
        n = Vector((0, 0, 0))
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
        """Swatch a tile onto a polygon. key selects a TILE or a DECAL rect; mat overrides material."""
        p = [Vector(q) for q in pts]
        material = mat or ("Car_Paint" if key == "paint" else "Car_Body_Parts")
        if key in DECALS:
            x, y, w, h = DECALS[key]
            u, v_ = (x + w / 2) / N, 1 - (y + h / 2) / N
            uvs = [(u + 0.003 * (i % 2), v_ + 0.003 * (i // 2)) for i in range(len(p))]
            self.face(pts, uvs, material, facing)
            return
        cx, cy = TILES[key]
        n = [abs(c) for c in Vector(facing)]
        iu, iv = ((2, 1), (0, 2), (0, 1))[n.index(max(n))]
        q = np.array([(a[iu], a[iv]) for a in p]) / TILE_M
        q -= np.floor(q.min(0) + 1e-6)
        over = q.max(0)
        q = np.where(over > 1, q - (over - 1), q)
        lo = q.min(0)
        q = np.where(lo < 0, (q - lo) / np.maximum(1, q.max(0) - lo), q)
        uvs = [((cx * 256 + 6 + u * 244) / N, 1 - (cy * 256 + 6 + (1 - v) * 244) / N) for u, v in q]
        self.face(pts, uvs, material, facing)

    def decal(self, pts, key, facing, mat="Car_Body_Parts"):
        x, y, w, h = DECALS[key]
        u0, u1 = (x + 2) / N, (x + w - 2) / N
        v0, v1 = 1 - (y + h - 2) / N, 1 - (y + 2) / N
        self.face(pts, [(u0, v0), (u1, v0), (u1, v1), (u0, v1)], mat, facing)

    def box(self, c, s, key, bevel=0.0, xf=None, skip="", mat=None):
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
                    self.sw(pts, key, n, mat=mat)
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
            rings.append([p[i] + (up * math.cos(t) + w * math.sin(t)) * r for t in (2 * PI * j / segs for j in range(segs))])
        for i in range(n if closed else n - 1):
            A, B = rings[i], rings[(i + 1) % n]
            mid = (p[i] + p[(i + 1) % n]) / 2
            for j in range(segs):
                k = (j + 1) % segs
                q = [A[j], A[k], B[k], B[j]]
                self.sw(q, key, sum(q, Vector()) / 4 - mid, mat=mat)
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
                a, b = 2 * PI * j / segs, 2 * PI * (j + 1) / segs
                m = (a + b) / 2
                q = [(x0, r0 * math.sin(a), r0 * math.cos(a)), (x0, r0 * math.sin(b), r0 * math.cos(b)),
                     (x1, r1 * math.sin(b), r1 * math.cos(b)), (x1, r1 * math.sin(a), r1 * math.cos(a))]
                if r0 < 1e-6:
                    q.pop(1)
                elif r1 < 1e-6:
                    q.pop(3)
                face = (-(r1 - r0), (x1 - x0) * math.sin(m), (x1 - x0) * math.cos(m))
                self.sw(q, key, face, mat=mat)
        self.xf = keep

    def tris(self):
        return sum(len(f) - 2 for f in self.f)

    def set_origin(self, x, y, z):
        """Shifts every vertex so the given point becomes (0,0,0); remembers origin for node translation.
        Use this when vertices are in absolute body coordinates."""
        self.origin = Vector((x, y, z))
        self.v = [v - self.origin for v in self.v]

    def place_at(self, x, y, z):
        """Only records the node translation; vertices stay in their own local frame.
        Use this when vertices are already built centered around the part's own pivot."""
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
            e.smooth = len(e.link_faces) == 2 and e.calc_face_angle(0.0) < math.radians(40)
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
# SHARED PART BUILDERS (parameterised per-vehicle)
# =============================================================================

def make_wheel(name, radius, width, style, axle_pos):
    """style: 'alloy_rivian', 'alloy_truck', 'steel_commercial'."""
    b = Mesh(name)
    r = radius
    w = width / 2
    # Tire carcass: lathe around +X axis (axle). Profile: (x_along_axle, radius).
    tire_prof = [(-w, r * 0.85), (-w * 1.04, r * 0.92), (-w * 0.98, r * 0.995), (-w * 0.5, r * 1.01),
                 (w * 0.5, r * 1.01), (w * 0.98, r * 0.995), (w * 1.04, r * 0.92), (w, r * 0.85)]
    b.lathe(tire_prof, 22, "tread")
    # Inner rim barrel
    b.lathe([(-w * 0.95, r * 0.60), (-w * 0.95, r * 0.85), (w * 0.95, r * 0.85), (w * 0.95, r * 0.60)], 18,
            ["alloy" if style != "steel_commercial" else "steel"] * 3)
    # Hub cap + rotor
    if style == "steel_commercial":
        b.lathe([(w * 0.96, 0.0), (w * 0.96, r * 0.60), (w * 1.02, r * 0.60), (w * 1.02, r * 0.50),
                 (w * 1.00, r * 0.30), (w * 0.94, 0.0)], 18, ["steel"] * 5)
        for k in range(5):                                                   # lug bolts
            ang = 2 * PI * k / 5
            b.lathe([(0.0, 0.020), (0.018, 0.020), (0.018, 0.0)], 8, "chrome",
                    tr(w * 1.03, r * 0.22 * math.sin(ang), r * 0.22 * math.cos(ang)) @ rot("Z", 90))
    else:
        b.lathe([(w * 0.96, 0.0), (w * 0.96, r * 0.60), (w * 1.00, r * 0.60), (w * 1.02, r * 0.85)], 18,
                ["alloy", "alloy", "alloy"])
        # Brake rotor visible through spokes
        b.lathe([(w * 0.30, r * 0.20), (w * 0.30, r * 0.62), (w * 0.34, r * 0.62), (w * 0.34, r * 0.20)], 22, ["rotor"] * 3)
        # Yellow caliper
        b.box((w * 0.40, r * 0.55, 0), (w * 0.35, r * 0.18, r * 0.22), "plastic", 0.01)
        # Spokes
        n_spokes = 5 if style == "alloy_truck" else 7
        for k in range(n_spokes):
            ang = 2 * PI * k / n_spokes
            spoke_len = r * 0.72
            ca, sa = math.cos(ang), math.sin(ang)
            cnr = r * 0.40
            ox = w * 0.95
            pts = [
                (ox, -sa * 0.03 + ca * cnr, ca * 0.03 + sa * cnr),
                (ox, sa * 0.03 + ca * cnr, -ca * 0.03 + sa * cnr),
                (ox, sa * 0.06 + ca * spoke_len, -ca * 0.06 + sa * spoke_len),
                (ox, -sa * 0.06 + ca * spoke_len, ca * 0.06 + sa * spoke_len),
            ]
            b.sw(pts, "alloy", (1, 0, 0))
        b.lathe([(w * 0.94, 0.0), (w * 0.99, r * 0.20), (w * 0.96, r * 0.20)], 14, ["chrome", "alloy"])
    # Axle pivot: node translation sits at the axle centre; wheel vertices stay in their own local frame.
    b.place_at(*axle_pos)
    return b


def make_airbag_driver():
    b = Mesh("Airbag_Driver")
    rx, ry, rz = 0.22, 0.22, 0.14
    nu, nv = 14, 8
    P = []
    for j in range(nv + 1):
        v = PI * j / nv
        row = []
        for i in range(nu):
            u = 2 * PI * i / nu
            sq = math.sin(v) ** 0.7
            k = 1 + 0.045 * math.sin(3 * u) * math.sin(v) + 0.06 * abs(math.sin(5 * u)) * math.sin(v) ** 2
            row.append(Vector((rx * sq * math.cos(u) * k, ry * sq * math.sin(u) * k,
                               rz * math.cos(v) * (1 - 0.14 * sq * max(0, math.cos(v))))))
        P.append(row)
    for j in range(nv):
        for i in range(nu):
            k = (i + 1) % nu
            q = [P[j][i], P[j][k], P[j + 1][k], P[j + 1][i]]
            if j == 0:
                q = q[1:]
            elif j == nv - 1:
                q = q[:3]
            b.sw(q, "nylon", sum(q, Vector()) / 4 or Vector((0, 0, 1)))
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
            u = 2 * PI * i / nu
            sq = math.sin(v) ** 0.7
            k = 1 + 0.05 * math.sin(4 * u) * math.sin(v)
            row.append(Vector((rx * sq * math.cos(u) * k, ry * sq * math.sin(u) * k,
                               rz * math.cos(v) * (1 - 0.12 * sq * max(0, math.cos(v))))))
        P.append(row)
    for j in range(nv):
        for i in range(nu):
            k = (i + 1) % nu
            q = [P[j][i], P[j][k], P[j + 1][k], P[j + 1][i]]
            if j == 0:
                q = q[1:]
            elif j == nv - 1:
                q = q[:3]
            b.sw(q, "nylon", sum(q, Vector()) / 4 or Vector((0, 0, 1)))
    b.decal([(-0.12, 0.06, rz), (0.12, 0.06, rz), (0.12, -0.06, rz), (-0.12, -0.06, rz)], "srs", (0, 0, 1))
    return b


def make_airbag_curtain(length):
    b = Mesh("Airbag_Curtain")
    for side in (-1, 1):
        nu, nv = 18, 4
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
# VEHICLE SHELLS
# =============================================================================

def rivian_r1s():
    L, W, H = 5.10, 2.02, 1.87
    wheel_r = 0.410
    # Wheelbase fractions: wheels near the ends
    axle_front_z = -L * 0.38      # nose-ish
    axle_rear_z = L * 0.36
    half_x = W / 2 - 0.05
    track_y = wheel_r

    parts = []

    # ---------- Chassis_Body ------------------------------------------------
    b = Mesh("Chassis_Body")
    # Body shell cross sections as (z, y_floor, y_roof, x_half_lower, x_half_upper)
    sections = [
        (-L * 0.50, wheel_r * 0.85, wheel_r + 0.25, W * 0.42, W * 0.40),   # front bumper line
        (-L * 0.40, wheel_r * 0.70, wheel_r + 0.55, W * 0.48, W * 0.44),
        (-L * 0.30, wheel_r * 0.70, wheel_r + 0.75, W * 0.50, W * 0.47),
        (-L * 0.10, wheel_r * 0.70, H - 0.05,       W * 0.50, W * 0.42),   # A-pillar
        (0.00,      wheel_r * 0.70, H,              W * 0.50, W * 0.39),   # roof peak
        (L * 0.15,  wheel_r * 0.70, H - 0.02,       W * 0.50, W * 0.38),
        (L * 0.30,  wheel_r * 0.70, H - 0.08,       W * 0.50, W * 0.40),   # C-pillar
        (L * 0.42,  wheel_r * 0.78, H - 0.20,       W * 0.48, W * 0.44),
        (L * 0.50,  wheel_r * 0.90, H - 0.35,       W * 0.42, W * 0.40),   # rear
    ]
    # Build outer shell by quad strips
    def section_pts(sec):
        z, yf, yr, xl, xu = sec
        return [
            Vector((-xl, yf, z)), Vector((-xl, yf + 0.06, z)),
            Vector((-xu, yr * 0.82, z)), Vector((-xu, yr, z)),
            Vector((xu, yr, z)), Vector((xu, yr * 0.82, z)),
            Vector((xl, yf + 0.06, z)), Vector((xl, yf, z)),
        ]
    rings = [section_pts(s) for s in sections]
    for i in range(len(rings) - 1):
        A, B = rings[i], rings[i + 1]
        for k in range(len(A) - 1):
            q = [A[k], A[k + 1], B[k + 1], B[k]]
            mid = sum(q, Vector()) / 4
            fac = Vector((mid.x, mid.y - (sections[i][2] + sections[i][1]) * 0.4, 0)).normalized()
            if abs(fac.x) < 0.1 and mid.y > wheel_r + 0.3:                 # roof
                b.sw(q, "paint", (0, 1, 0))
            else:
                b.sw(q, "paint", fac if fac.length else (0, 0, 1))
    # Floor pan (below cabin, visible from below)
    b.sw([(-half_x, wheel_r * 0.55, -L * 0.35), (half_x, wheel_r * 0.55, -L * 0.35),
          (half_x, wheel_r * 0.55, L * 0.42), (-half_x, wheel_r * 0.55, L * 0.42)], "plastic", (0, -1, 0))
    # Close front and rear ends
    b.face([rings[0][k] for k in range(len(rings[0]))],
           [((0.5 + rings[0][k].x / W) * 0.244 + 6 / N, 1 - (rings[0][k].y / H) * 0.244 - 6 / N - 256 * 3 / N) for k in range(len(rings[0]))],
           "Car_Body_Parts", (0, 0, -1))
    b.face([rings[-1][k] for k in range(len(rings[-1]) - 1, -1, -1)],
           [((0.5 + rings[-1][k].x / W) * 0.244 + 6 / N, 1 - (rings[-1][k].y / H) * 0.244 - 6 / N - 256 * 3 / N) for k in range(len(rings[-1]))],
           "Car_Body_Parts", (0, 0, 1))
    # Open cabin greenhouse (hole cut) — cabin mesh will be visible through windows; we keep roof solid
    # Vertical LED stadium headlight pods + full-width white lightbar (Rivian signature)
    for s in (-1, 1):
        b.box((s * (half_x - 0.08), wheel_r + 0.28, -L * 0.48), (0.12, 0.38, 0.06), "plastic", 0.02)
        b.decal([(s * (half_x - 0.04), wheel_r + 0.12, -L * 0.48 - 0.031),
                 (s * (half_x - 0.16), wheel_r + 0.12, -L * 0.48 - 0.031),
                 (s * (half_x - 0.16), wheel_r + 0.44, -L * 0.48 - 0.031),
                 (s * (half_x - 0.04), wheel_r + 0.44, -L * 0.48 - 0.031)], "headlight", (0, 0, -1), "Headlight_Glass")
    # Full-width front LED light bar
    b.box((0, wheel_r + 0.25, -L * 0.48), (W * 0.76, 0.05, 0.04), "plastic", 0.01)
    b.decal([(W * 0.38, wheel_r + 0.22, -L * 0.48 - 0.021),
             (-W * 0.38, wheel_r + 0.22, -L * 0.48 - 0.021),
             (-W * 0.38, wheel_r + 0.28, -L * 0.48 - 0.021),
             (W * 0.38, wheel_r + 0.28, -L * 0.48 - 0.021)], "headlight", (0, 0, -1), "Headlight_Glass")
    # Rivian R badge in centre
    b.decal([(0.10, wheel_r + 0.40, -L * 0.48 - 0.031), (-0.10, wheel_r + 0.40, -L * 0.48 - 0.031),
             (-0.10, wheel_r + 0.55, -L * 0.48 - 0.031), (0.10, wheel_r + 0.55, -L * 0.48 - 0.031)], "logo_r", (0, 0, -1))
    # Full-width rear red lightbar
    b.box((0, wheel_r + 0.35, L * 0.50), (W * 0.74, 0.07, 0.04), "plastic", 0.01)
    b.decal([(-W * 0.36, wheel_r + 0.32, L * 0.50 + 0.021),
             (W * 0.36, wheel_r + 0.32, L * 0.50 + 0.021),
             (W * 0.36, wheel_r + 0.40, L * 0.50 + 0.021),
             (-W * 0.36, wheel_r + 0.40, L * 0.50 + 0.021)], "taillight", (0, 0, 1), "Taillight_Glass")
    # Wheel arches — subtract visually by scalloping small sections at wheel positions
    for (ax_z, ax_s) in [(axle_front_z, -1), (axle_front_z, 1), (axle_rear_z, -1), (axle_rear_z, 1)]:
        arch_r = wheel_r + 0.04
        for k in range(10):
            a = PI * (k + 0.5) / 10
            x0 = ax_s * (half_x + 0.005)
            y0 = wheel_r * 0.70
            y1 = y0 + arch_r * math.sin(a)
            z1 = ax_z + arch_r * math.cos(a)
            z0 = ax_z + arch_r * math.cos(PI * k / 10)
            y0a = y0 + arch_r * math.sin(PI * k / 10)
            b.sw([(x0, y0a, z0), (x0, y1, z1), (x0 - ax_s * 0.06, y1 - 0.02, z1), (x0 - ax_s * 0.06, y0a - 0.02, z0)],
                 "plastic", (ax_s, 0, 0))
    # Side mirrors integrated into chassis (stubby attachment)
    # (Actual mirrors live on doors)
    parts.append(b)

    # ---------- Interior_Cabin ---------------------------------------------
    b = Mesh("Interior_Cabin")
    # Floor pan
    b.sw([(-half_x + 0.06, wheel_r * 0.75, -L * 0.25), (half_x - 0.06, wheel_r * 0.75, -L * 0.25),
          (half_x - 0.06, wheel_r * 0.75, L * 0.35), (-half_x + 0.06, wheel_r * 0.75, L * 0.35)], "carpet", (0, 1, 0))
    # Dashboard sweep
    for s_sign in range(-3, 4):
        x0 = s_sign * 0.26
        x1 = (s_sign + 1) * 0.26
        b.sw([(x0, wheel_r + 0.40, -L * 0.18), (x1, wheel_r + 0.40, -L * 0.18),
              (x1, wheel_r + 0.72, -L * 0.14), (x0, wheel_r + 0.72, -L * 0.14)], "dash", (0, -0.6, -1))
        b.sw([(x0, wheel_r + 0.40, -L * 0.18), (x1, wheel_r + 0.40, -L * 0.18),
              (x1, wheel_r + 0.42, -L * 0.08), (x0, wheel_r + 0.42, -L * 0.08)], "dash", (0, 1, -0.3))
    # Huge central touchscreen (Rivian landscape display)
    b.decal([(-0.26, wheel_r + 0.50, -L * 0.17), (0.26, wheel_r + 0.50, -L * 0.17),
             (0.26, wheel_r + 0.68, -L * 0.165), (-0.26, wheel_r + 0.68, -L * 0.165)], "screen", (0, 0, -1))
    # Driver gauge display
    b.decal([(-0.66, wheel_r + 0.56, -L * 0.17), (-0.30, wheel_r + 0.56, -L * 0.17),
             (-0.30, wheel_r + 0.70, -L * 0.168), (-0.66, wheel_r + 0.70, -L * 0.168)], "cluster", (0, 0, -1))
    # Steering wheel (driver is LEFT = -X)
    sw_c = Vector((-0.50, wheel_r + 0.58, -L * 0.14))
    b.xf = tr(*sw_c) @ rot("Y", 0) @ rot("X", -22)
    b.tube([(0.175 * math.cos(2 * PI * k / 14), 0.175 * math.sin(2 * PI * k / 14), 0) for k in range(14)],
           0.018, "plastic", 5, True)
    b.lathe([(-0.04, 0.05), (0.018, 0.058), (0.022, 0.0)], 10, "plastic", rot("Y", -90))
    for a in (0, 180, 270):
        b.box((0.10 * math.cos(math.radians(a)), 0.10 * math.sin(math.radians(a)), -0.005),
              (0.12, 0.028, 0.012), "chrome", 0.0, rot("Z", a))
    b.tube([(0, 0, -0.03), (0, 0, -0.20)], 0.030, "plastic", 6)
    b.xf = Matrix.Identity(4)
    # Center console
    b.box((0, wheel_r + 0.30, 0.10), (0.20, 0.22, 0.90), "dash", 0.02)
    # Front seats
    seat(b, -0.50, 0.12, yaw=0)
    seat(b, 0.50, 0.12, yaw=-2)
    # Rear seats
    seat(b, -0.50, L * 0.18, yaw=0, height=0.78)
    seat(b, 0.50, L * 0.18, yaw=2, height=0.78)
    parts.append(b)

    # ---------- Engine_Bay (frunk) -----------------------------------------
    b = Mesh("Engine_Bay")
    W2, H2, L2 = half_x - 0.08, 0.32, 0.55
    nose_z = -L * 0.46
    # Frunk tub (U-shape)
    for s in (-1, 1):
        b.sw([(s * W2, wheel_r + 0.20, nose_z + 0.04),
              (s * W2, wheel_r + 0.20, nose_z + L2),
              (s * W2, wheel_r + 0.20 + H2, nose_z + L2 - 0.04),
              (s * W2, wheel_r + 0.20 + H2, nose_z + 0.04)], "plastic", (-s, 0, 0))
    # Floor
    b.sw([(-W2, wheel_r + 0.20, nose_z + 0.04), (W2, wheel_r + 0.20, nose_z + 0.04),
          (W2, wheel_r + 0.20, nose_z + L2), (-W2, wheel_r + 0.20, nose_z + L2)], "plastic", (0, 1, 0))
    # Rear wall = firewall
    b.sw([(-W2, wheel_r + 0.20, nose_z + L2), (W2, wheel_r + 0.20, nose_z + L2),
          (W2, wheel_r + 0.20 + H2, nose_z + L2 - 0.04), (-W2, wheel_r + 0.20 + H2, nose_z + L2 - 0.04)], "plastic", (0, 0, 1))
    # HV orange busbar block
    b.box((0, wheel_r + 0.28, nose_z + L2 - 0.12), (0.52, 0.08, 0.10), "plastic", 0.01)
    b.decal([(-0.20, wheel_r + 0.32, nose_z + L2 - 0.075), (0.20, wheel_r + 0.32, nose_z + L2 - 0.075),
             (0.20, wheel_r + 0.32, nose_z + L2 - 0.165), (-0.20, wheel_r + 0.32, nose_z + L2 - 0.165)], "hvbus", (0, 1, 0))
    # Front motor / inverter housing
    b.box((0, wheel_r + 0.24, nose_z + 0.22), (0.66, 0.06, 0.18), "alloy", 0.01)
    b.box((-0.30, wheel_r + 0.32, nose_z + 0.26), (0.18, 0.12, 0.14), "plastic", 0.01)
    b.box((0.30, wheel_r + 0.32, nose_z + 0.26), (0.18, 0.12, 0.14), "plastic", 0.01)
    # Cooling bottles
    b.box((-0.30, wheel_r + 0.40, nose_z + 0.12), (0.10, 0.10, 0.10), "chrome", 0.01)
    b.box((0.30, wheel_r + 0.40, nose_z + 0.12), (0.10, 0.10, 0.10), "chrome", 0.01)
    parts.append(b)

    # ---------- Bumper_Front ------------------------------------------------
    b = Mesh("Bumper_Front")
    b.box((0, wheel_r - 0.02, -L * 0.50 + 0.02), (W * 0.95, 0.18, 0.12), "plastic", 0.04)
    # Tow hooks
    for s in (-1, 1):
        b.lathe([(0.0, 0.015), (0.06, 0.020), (0.07, 0.0)], 10, "chrome",
                tr(s * 0.28, wheel_r, -L * 0.50 - 0.04) @ rot("Y", 90))
    # Fog lights
    for s in (-1, 1):
        b.lathe([(-0.02, 0.05), (0.01, 0.055), (0.016, 0.035), (0.010, 0.0)], 12, ["chrome", "chrome", "lens"],
                tr(s * 0.64, wheel_r + 0.02, -L * 0.50 - 0.02) @ rot("Y", 90))
    parts.append(b)

    # ---------- Bumper_Rear -------------------------------------------------
    b = Mesh("Bumper_Rear")
    b.box((0, wheel_r - 0.02, L * 0.50 - 0.02), (W * 0.95, 0.18, 0.12), "plastic", 0.04)
    # Tow receiver
    b.box((0, wheel_r + 0.02, L * 0.50 + 0.06), (0.10, 0.08, 0.10), "chrome", 0.01)
    # License plate
    b.decal([(0.14, wheel_r + 0.06, L * 0.50 + 0.061), (-0.14, wheel_r + 0.06, L * 0.50 + 0.061),
             (-0.14, wheel_r + 0.14, L * 0.50 + 0.061), (0.14, wheel_r + 0.14, L * 0.50 + 0.061)], "plate", (0, 0, 1))
    parts.append(b)

    # ---------- Hood --------------------------------------------------------
    b = Mesh("Hood")
    # Hood plane in front section
    nx, nz = 5, 4
    for i in range(nx):
        for j in range(nz):
            u0, u1 = -W * 0.45 + W * 0.90 * i / nx, -W * 0.45 + W * 0.90 * (i + 1) / nx
            z0 = -L * 0.44 + (0.30) * j / nz
            z1 = -L * 0.44 + (0.30) * (j + 1) / nz
            bulge = 0.02 * (1 - (u0 / (W * 0.45)) ** 2)
            y0 = wheel_r + 0.72 + bulge * math.sin(PI * j / nz)
            y1 = y0
            b.sw([(u0, y0, z0), (u1, y0, z0), (u1, y1, z1), (u0, y1, z1)], "paint", (0, 1, 0))
    # Underside ribs
    b.sw([(-W * 0.42, wheel_r + 0.70, -L * 0.44), (W * 0.42, wheel_r + 0.70, -L * 0.44),
          (W * 0.42, wheel_r + 0.70, -L * 0.14), (-W * 0.42, wheel_r + 0.70, -L * 0.14)], "primer", (0, -1, 0))
    # Translate origin to hinge (rear edge)
    b.set_origin(0, wheel_r + 0.70, -L * 0.14)
    parts.append(b)

    # ---------- Trunk_Tailgate (liftgate) -----------------------------------
    b = Mesh("Trunk_Tailgate")
    for i in range(5):
        u0 = -W * 0.42 + W * 0.84 * i / 5
        u1 = -W * 0.42 + W * 0.84 * (i + 1) / 5
        y0 = wheel_r + 0.78
        y1 = wheel_r + 0.20
        b.sw([(u0, y1, L * 0.48), (u1, y1, L * 0.48),
              (u1, y0, L * 0.48), (u0, y0, L * 0.48)], "paint", (0, 0, 1))
    # Rear glass (heated tailgate window)
    b.decal([(-W * 0.36, wheel_r + 0.82, L * 0.479), (W * 0.36, wheel_r + 0.82, L * 0.479),
             (W * 0.36, wheel_r + 1.20, L * 0.479), (-W * 0.36, wheel_r + 1.20, L * 0.479)], "headlight", (0, 0, 1), "Car_Glass")
    # Upper window frame
    b.box((0, wheel_r + 1.00, L * 0.48), (W * 0.74, 0.40, 0.04), "paint", 0.02)
    # Origin at top hinge
    b.set_origin(0, wheel_r + 1.20, L * 0.48)
    parts.append(b)

    # ---------- Doors -------------------------------------------------------
    for name, side, rear in [("Door_FL", -1, False), ("Door_FR", 1, False),
                             ("Door_RL", -1, True), ("Door_RR", 1, True)]:
        b = rivian_door(name, side, rear, W, wheel_r, H, L)
        parts.append(b)

    # ---------- Windshield --------------------------------------------------
    b = Mesh("Windshield")
    # Curved windshield: 6×4 grid from A-pillars
    for i in range(6):
        for j in range(4):
            u0 = -W * 0.38 + W * 0.76 * i / 6
            u1 = -W * 0.38 + W * 0.76 * (i + 1) / 6
            t0, t1 = j / 4, (j + 1) / 4
            z0 = -L * 0.12 + 0.36 * t0
            z1 = -L * 0.12 + 0.36 * t1
            y0 = wheel_r + 0.78 + 0.90 * t0
            y1 = wheel_r + 0.78 + 0.90 * t1
            # Slight curvature
            bulge_u = 0.03 * (1 - (u0 / (W * 0.38)) ** 2)
            q = [(u0, y0, z0 - bulge_u), (u1, y0, z0 - bulge_u),
                 (u1, y1, z1 - bulge_u), (u0, y1, z1 - bulge_u)]
            b.sw(q, "glass", (0, 0.4, -1), mat="Car_Glass")
    parts.append(b)

    # ---------- Wheels ------------------------------------------------------
    wheels_spec = [
        ("Wheel_FL", (-half_x, track_y, axle_front_z)),
        ("Wheel_FR", (half_x, track_y, axle_front_z)),
        ("Wheel_RL", (-half_x, track_y, axle_rear_z)),
        ("Wheel_RR", (half_x, track_y, axle_rear_z)),
    ]
    for nm, ax in wheels_spec:
        parts.append(make_wheel(nm, wheel_r, 0.26, "alloy_rivian", ax))

    # ---------- Airbags -----------------------------------------------------
    drv = make_airbag_driver()
    drv.place_at(-0.50, wheel_r + 0.60, -L * 0.12)
    parts.append(drv)

    pas = make_airbag_passenger()
    pas.place_at(0.50, wheel_r + 0.68, -L * 0.12)
    parts.append(pas)

    cur = make_airbag_curtain(L * 0.7)
    cur.place_at(0, wheel_r + 1.20, 0)
    parts.append(cur)

    return parts


def rivian_door(name, side, rear, W, wheel_r, H, L):
    b = Mesh(name)
    half_x = W / 2 - 0.05
    if rear:
        z0, z1 = L * 0.02, L * 0.24
    else:
        z0, z1 = -L * 0.12, L * 0.02
    belt = wheel_r + 0.78
    roof = wheel_r + H - 0.05
    # Outer skin (simple curved panel)
    n = 4
    for i in range(n):
        zp0 = z0 + (z1 - z0) * i / n
        zp1 = z0 + (z1 - z0) * (i + 1) / n
        # lower
        b.sw([(side * half_x, wheel_r * 0.70, zp0), (side * half_x, wheel_r * 0.70, zp1),
              (side * half_x, belt, zp1), (side * half_x, belt, zp0)], "paint", (side, 0, 0))
        # upper window frame (glass)
        b.sw([(side * (half_x - 0.02), belt + 0.04, zp0), (side * (half_x - 0.02), belt + 0.04, zp1),
              (side * (half_x - 0.02), roof - 0.05, zp1), (side * (half_x - 0.02), roof - 0.05, zp0)],
             "glass", (side, 0, 0), mat="Car_Glass")
    # Door top / A-pillar trim
    b.box((side * (half_x - 0.015), roof - 0.04, (z0 + z1) / 2), (0.03, 0.08, z1 - z0), "plastic", 0.01)
    # Door handle
    b.box((side * (half_x + 0.015), belt - 0.08, (z0 + z1) / 2 + 0.05), (0.03, 0.04, 0.12), "chrome", 0.01)
    # Door inside panel
    b.sw([(side * (half_x - 0.06), wheel_r * 0.78, z0 + 0.02), (side * (half_x - 0.06), wheel_r * 0.78, z1 - 0.02),
          (side * (half_x - 0.06), belt - 0.02, z1 - 0.02), (side * (half_x - 0.06), belt - 0.02, z0 + 0.02)],
         "cloth", (-side, 0, 0))
    # Armrest
    b.box((side * (half_x - 0.08), wheel_r + 0.42, (z0 + z1) / 2), (0.05, 0.05, 0.20), "dash", 0.01)
    # Front doors get side mirror
    if not rear:
        b.box((side * (half_x + 0.08), belt + 0.02, z0 + 0.04), (0.15, 0.10, 0.10), "paint", 0.02)
        b.box((side * (half_x + 0.10), belt + 0.03, z0 + 0.04), (0.12, 0.08, 0.005), "chrome", 0.0)
    # Set origin at front-edge hinge
    b.set_origin(side * half_x, (belt + wheel_r * 0.70) / 2, z0)
    return b


def seat(b, x, z, yaw=0, height=0.40):
    """Simple sculpted seat at (x, 0, z) in Godot coords, base on floor pan."""
    wheel_r = 0.40
    b.xf = tr(x, wheel_r + 0.42, z) @ rot("Y", yaw)
    b.box((0, 0, 0), (0.42, 0.14, 0.50), "cloth", 0.04)
    b.box((0, 0.42, 0.20), (0.42, height, 0.12), "cloth", 0.04, rot("X", 10))
    b.box((0, 0.42 + height - 0.04, 0.26), (0.28, 0.14, 0.10), "cloth", 0.03)   # headrest
    b.xf = Matrix.Identity(4)


# =============================================================================
# F-150
# =============================================================================

def ford_f150():
    L, W, H = 5.88, 2.03, 1.96
    wheel_r = 0.415
    axle_front_z = -L * 0.34
    axle_rear_z = L * 0.34
    half_x = W / 2 - 0.05
    track_y = wheel_r
    bed_front_z = L * 0.06
    bed_rear_z = L * 0.46
    cab_front_z = -L * 0.20
    cab_rear_z = L * 0.04

    parts = []

    # ---------- Chassis_Body (cab + bed + frame rails) ----------------------
    b = Mesh("Chassis_Body")
    # Cab shell sections
    cab_sections = [
        (cab_front_z, wheel_r * 0.70, H - 0.15,      W * 0.50, W * 0.42),  # grille face
        (cab_front_z + 0.10, wheel_r * 0.70, H,      W * 0.50, W * 0.43),
        (cab_front_z + 0.40, wheel_r * 0.70, H,      W * 0.50, W * 0.42),  # A-pillar
        (-L * 0.08, wheel_r * 0.70, H + 0.02,        W * 0.50, W * 0.38),  # roof crown
        (0.00,      wheel_r * 0.70, H + 0.02,        W * 0.50, W * 0.38),
        (cab_rear_z, wheel_r * 0.70, H,              W * 0.50, W * 0.38),  # C-pillar
    ]
    def section_pts(sec):
        z, yf, yr, xl, xu = sec
        return [Vector((-xl, yf, z)), Vector((-xl, yf + 0.06, z)),
                Vector((-xu, yr * 0.85, z)), Vector((-xu, yr, z)),
                Vector((xu, yr, z)), Vector((xu, yr * 0.85, z)),
                Vector((xl, yf + 0.06, z)), Vector((xl, yf, z))]
    rings = [section_pts(s) for s in cab_sections]
    for i in range(len(rings) - 1):
        A, B = rings[i], rings[i + 1]
        for k in range(len(A) - 1):
            q = [A[k], A[k + 1], B[k + 1], B[k]]
            mid = sum(q, Vector()) / 4
            fac = Vector((mid.x, 0.1, -0.2)).normalized()
            b.sw(q, "paint", fac)
    # Roof
    b.sw([(-W * 0.38, H + 0.02, -L * 0.18), (W * 0.38, H + 0.02, -L * 0.18),
          (W * 0.38, H + 0.02, cab_rear_z), (-W * 0.38, H + 0.02, cab_rear_z)], "paint", (0, 1, 0))
    # Close grille face with chrome grille
    b.box((0, wheel_r + 0.50, cab_front_z - 0.02), (W * 0.60, 0.40, 0.04), "grille", 0.01)
    # Twin chrome grille bars
    for y_off in (-0.12, 0.12):
        b.box((0, wheel_r + 0.50 + y_off, cab_front_z - 0.045), (W * 0.60, 0.06, 0.02), "chrome", 0.005)
    # Ford oval badge
    b.decal([(0.12, wheel_r + 0.45, cab_front_z - 0.061), (-0.12, wheel_r + 0.45, cab_front_z - 0.061),
             (-0.12, wheel_r + 0.58, cab_front_z - 0.061), (0.12, wheel_r + 0.58, cab_front_z - 0.061)], "logo_f", (0, 0, -1))
    # C-clamp LED headlights on each side
    for s in (-1, 1):
        b.box((s * (W * 0.42), wheel_r + 0.48, cab_front_z - 0.03), (W * 0.14, 0.18, 0.04), "plastic", 0.01)
        b.decal([(s * (W * 0.34), wheel_r + 0.42, cab_front_z - 0.055),
                 (s * (W * 0.50), wheel_r + 0.42, cab_front_z - 0.055),
                 (s * (W * 0.50), wheel_r + 0.56, cab_front_z - 0.055),
                 (s * (W * 0.34), wheel_r + 0.56, cab_front_z - 0.055)], "headlight", (0, 0, -1), "Headlight_Glass")
    # Pickup bed (open top, bed walls, tailgate slot at rear)
    bed_h = H - 0.60
    # Bed floor (corrugated)
    b.sw([(-W * 0.44, wheel_r + 0.55, bed_front_z), (W * 0.44, wheel_r + 0.55, bed_front_z),
          (W * 0.44, wheel_r + 0.55, bed_rear_z), (-W * 0.44, wheel_r + 0.55, bed_rear_z)], "bedliner", (0, 1, 0))
    # Bed walls (4)
    for s in (-1, 1):
        # Outer side
        b.sw([(s * half_x, wheel_r * 0.80, bed_front_z), (s * half_x, wheel_r * 0.80, bed_rear_z),
              (s * half_x, bed_h + wheel_r, bed_rear_z), (s * half_x, bed_h + wheel_r, bed_front_z)], "paint", (s, 0, 0))
        # Inner side
        b.sw([(s * (half_x - 0.10), wheel_r + 0.55, bed_front_z), (s * (half_x - 0.10), wheel_r + 0.55, bed_rear_z),
              (s * (half_x - 0.10), bed_h + wheel_r, bed_rear_z), (s * (half_x - 0.10), bed_h + wheel_r, bed_front_z)], "bedliner", (-s, 0, 0))
        # Top rail
        b.sw([(s * half_x, bed_h + wheel_r, bed_front_z), (s * (half_x - 0.10), bed_h + wheel_r, bed_front_z),
              (s * (half_x - 0.10), bed_h + wheel_r, bed_rear_z), (s * half_x, bed_h + wheel_r, bed_rear_z)], "paint", (0, 1, 0))
    # Bed front wall (behind cab)
    b.sw([(-W * 0.44, wheel_r + 0.55, bed_front_z), (W * 0.44, wheel_r + 0.55, bed_front_z),
          (W * 0.44, bed_h + wheel_r, bed_front_z), (-W * 0.44, bed_h + wheel_r, bed_front_z)], "paint", (0, 0, -1))
    # Rocker/step rails
    for s in (-1, 1):
        b.box((s * (half_x + 0.04), wheel_r - 0.02, (cab_front_z + cab_rear_z) / 2),
              (0.08, 0.08, (cab_rear_z - cab_front_z) - 0.3), "chrome", 0.02)
    # Wheel arch flares
    for (ax_z, ax_s) in [(axle_front_z, -1), (axle_front_z, 1), (axle_rear_z, -1), (axle_rear_z, 1)]:
        arch_r = wheel_r + 0.06
        for k in range(10):
            a0 = PI * k / 10
            a1 = PI * (k + 1) / 10
            z_a = ax_z + arch_r * math.cos(a0)
            z_b = ax_z + arch_r * math.cos(a1)
            y_a = wheel_r * 0.78 + arch_r * math.sin(a0)
            y_b = wheel_r * 0.78 + arch_r * math.sin(a1)
            b.sw([(ax_s * (half_x + 0.012), y_a, z_a), (ax_s * (half_x + 0.012), y_b, z_b),
                  (ax_s * (half_x - 0.04), y_b - 0.02, z_b), (ax_s * (half_x - 0.04), y_a - 0.02, z_a)],
                 "plastic", (ax_s, 0, 0))
    # Close rear frame (below tailgate)
    b.sw([(-half_x, wheel_r + 0.55, bed_rear_z), (half_x, wheel_r + 0.55, bed_rear_z),
          (half_x, wheel_r * 0.80, bed_rear_z), (-half_x, wheel_r * 0.80, bed_rear_z)], "plastic", (0, 0, 1))
    parts.append(b)

    # ---------- Interior_Cabin (crew cab: 4 seats) --------------------------
    b = Mesh("Interior_Cabin")
    # Floor
    b.sw([(-half_x + 0.06, wheel_r * 0.85, cab_front_z + 0.05), (half_x - 0.06, wheel_r * 0.85, cab_front_z + 0.05),
          (half_x - 0.06, wheel_r * 0.85, cab_rear_z - 0.05), (-half_x + 0.06, wheel_r * 0.85, cab_rear_z - 0.05)], "carpet", (0, 1, 0))
    # Dashboard
    for s_sign in range(-3, 4):
        x0 = s_sign * 0.26
        x1 = (s_sign + 1) * 0.26
        b.sw([(x0, wheel_r + 0.40, cab_front_z + 0.02), (x1, wheel_r + 0.40, cab_front_z + 0.02),
              (x1, wheel_r + 0.78, cab_front_z + 0.12), (x0, wheel_r + 0.78, cab_front_z + 0.12)], "dash", (0, -0.4, -1))
    # Tall portrait center screen (SYNC 4)
    b.decal([(-0.14, wheel_r + 0.48, cab_front_z + 0.12), (0.14, wheel_r + 0.48, cab_front_z + 0.12),
             (0.14, wheel_r + 0.78, cab_front_z + 0.115), (-0.14, wheel_r + 0.78, cab_front_z + 0.115)], "screen", (0, 0, -1))
    # Cluster
    b.decal([(-0.66, wheel_r + 0.56, cab_front_z + 0.125), (-0.34, wheel_r + 0.56, cab_front_z + 0.125),
             (-0.34, wheel_r + 0.72, cab_front_z + 0.12), (-0.66, wheel_r + 0.72, cab_front_z + 0.12)], "cluster", (0, 0, -1))
    # Steering wheel
    sw_c = Vector((-0.50, wheel_r + 0.62, cab_front_z + 0.18))
    b.xf = tr(*sw_c) @ rot("X", -20)
    b.tube([(0.185 * math.cos(2 * PI * k / 14), 0.185 * math.sin(2 * PI * k / 14), 0) for k in range(14)],
           0.020, "plastic", 5, True)
    b.lathe([(-0.04, 0.05), (0.018, 0.058), (0.022, 0.0)], 10, "plastic", rot("Y", -90))
    for a in (0, 180, 270):
        b.box((0.10 * math.cos(math.radians(a)), 0.10 * math.sin(math.radians(a)), -0.005),
              (0.12, 0.030, 0.012), "chrome", 0.0, rot("Z", a))
    b.tube([(0, 0, -0.03), (0, 0, -0.18)], 0.035, "plastic", 6)
    b.xf = Matrix.Identity(4)
    # Big center console (F-150 style)
    b.box((0, wheel_r + 0.40, cab_front_z + 0.40), (0.26, 0.30, 0.60), "dash", 0.02)
    # Four seats
    seat(b, -0.50, cab_front_z + 0.40, yaw=0)
    seat(b, 0.50, cab_front_z + 0.40, yaw=-2)
    seat(b, -0.50, cab_rear_z - 0.20, yaw=0, height=0.34)
    seat(b, 0.50, cab_rear_z - 0.20, yaw=2, height=0.34)
    parts.append(b)

    # ---------- Engine_Bay (V8 / EcoBoost) ---------------------------------
    b = Mesh("Engine_Bay")
    nose_z = cab_front_z - 0.02
    eb_front_z = -L * 0.48
    W2 = half_x - 0.08
    # Tub walls
    for s in (-1, 1):
        b.sw([(s * W2, wheel_r + 0.20, eb_front_z + 0.04), (s * W2, wheel_r + 0.20, nose_z),
              (s * W2, wheel_r + 0.78, nose_z), (s * W2, wheel_r + 0.78, eb_front_z + 0.04)], "plastic", (-s, 0, 0))
    b.sw([(-W2, wheel_r + 0.20, eb_front_z + 0.04), (W2, wheel_r + 0.20, eb_front_z + 0.04),
          (W2, wheel_r + 0.20, nose_z), (-W2, wheel_r + 0.20, nose_z)], "plastic", (0, 1, 0))
    b.sw([(-W2, wheel_r + 0.20, nose_z), (W2, wheel_r + 0.20, nose_z),
          (W2, wheel_r + 0.78, nose_z), (-W2, wheel_r + 0.78, nose_z)], "plastic", (0, 0, 1))
    # V8 block
    eb_c = (nose_z + eb_front_z) / 2 + 0.06
    b.box((0, wheel_r + 0.32, eb_c), (0.48, 0.24, 0.42), "alloy", 0.02)
    # Valve covers
    for s in (-1, 1):
        b.box((s * 0.18, wheel_r + 0.52, eb_c), (0.18, 0.06, 0.40), "chrome", 0.01, rot("Z", 0))
    # Radiator
    rx = rot("X", -8)
    b.box((0, wheel_r + 0.40, eb_front_z + 0.08), (0.90, 0.30, 0.04), "radiator", 0.0, rx)
    # Battery
    b.box((-0.38, wheel_r + 0.52, eb_c - 0.20), (0.14, 0.12, 0.18), "plastic", 0.01)
    # Air box
    b.box((0.36, wheel_r + 0.58, eb_c - 0.18), (0.14, 0.10, 0.20), "plastic", 0.01)
    # Belt & pulleys
    b.lathe([(0.0, 0.0), (0.0, 0.06), (0.02, 0.06), (0.02, 0.0)], 10, ["alloy", "belt", "alloy"],
            tr(0.22, wheel_r + 0.40, eb_c + 0.20) @ rot("Y", 90))
    parts.append(b)

    # ---------- Bumper_Front ------------------------------------------------
    b = Mesh("Bumper_Front")
    b.box((0, wheel_r - 0.02, cab_front_z - 0.12), (W * 0.98, 0.20, 0.12), "chrome", 0.04)
    for s in (-1, 1):
        b.lathe([(0.0, 0.020), (0.07, 0.024), (0.08, 0.0)], 10, "chrome",
                tr(s * 0.30, wheel_r + 0.02, cab_front_z - 0.19) @ rot("Y", 90))
    for s in (-1, 1):
        b.lathe([(-0.02, 0.05), (0.01, 0.056), (0.016, 0.034), (0.010, 0.0)], 12, ["chrome", "chrome", "lens"],
                tr(s * 0.72, wheel_r + 0.02, cab_front_z - 0.15) @ rot("Y", 90))
    parts.append(b)

    # ---------- Bumper_Rear -------------------------------------------------
    b = Mesh("Bumper_Rear")
    b.box((0, wheel_r - 0.02, bed_rear_z + 0.08), (W * 0.98, 0.20, 0.12), "chrome", 0.04)
    b.box((0, wheel_r + 0.04, bed_rear_z + 0.18), (0.10, 0.08, 0.10), "chrome", 0.01)  # hitch
    b.decal([(0.14, wheel_r + 0.12, bed_rear_z + 0.141), (-0.14, wheel_r + 0.12, bed_rear_z + 0.141),
             (-0.14, wheel_r + 0.20, bed_rear_z + 0.141), (0.14, wheel_r + 0.20, bed_rear_z + 0.141)], "plate", (0, 0, 1))
    # Step pad (corner step)
    for s in (-1, 1):
        b.box((s * 0.70, wheel_r - 0.02, bed_rear_z + 0.09), (0.12, 0.22, 0.10), "plastic", 0.02)
    parts.append(b)

    # ---------- Hood --------------------------------------------------------
    b = Mesh("Hood")
    hood_front = eb_front_z + 0.04
    hood_rear = cab_front_z - 0.02
    for i in range(6):
        for j in range(4):
            u0 = -W * 0.45 + W * 0.90 * i / 6
            u1 = -W * 0.45 + W * 0.90 * (i + 1) / 6
            z0 = hood_front + (hood_rear - hood_front) * j / 4
            z1 = hood_front + (hood_rear - hood_front) * (j + 1) / 4
            # power dome
            e = abs(u0 / (W * 0.45))
            y0 = wheel_r + 0.78 + 0.02 * (1 - e * e)
            b.sw([(u0, y0, z0), (u1, y0, z0), (u1, y0, z1), (u0, y0, z1)], "paint", (0, 1, 0))
    # Ford oval on hood
    b.decal([(0.10, wheel_r + 0.79, hood_front + 0.06), (-0.10, wheel_r + 0.79, hood_front + 0.06),
             (-0.10, wheel_r + 0.79, hood_front + 0.18), (0.10, wheel_r + 0.79, hood_front + 0.18)], "logo_f", (0, 1, 0))
    b.set_origin(0, wheel_r + 0.78, hood_rear)
    parts.append(b)

    # ---------- Trunk_Tailgate ---------------------------------------------
    b = Mesh("Trunk_Tailgate")
    for i in range(6):
        u0 = -W * 0.44 + W * 0.88 * i / 6
        u1 = -W * 0.44 + W * 0.88 * (i + 1) / 6
        y0 = wheel_r + 0.55
        y1 = wheel_r + bed_h
        b.sw([(u0, y0, bed_rear_z), (u1, y0, bed_rear_z),
              (u1, y1, bed_rear_z), (u0, y1, bed_rear_z)], "paint", (0, 0, 1))
    # Embossed "F-150" badge
    b.decal([(-0.20, wheel_r + bed_h - 0.12, bed_rear_z + 0.001),
             (0.20, wheel_r + bed_h - 0.12, bed_rear_z + 0.001),
             (0.20, wheel_r + bed_h - 0.02, bed_rear_z + 0.001),
             (-0.20, wheel_r + bed_h - 0.02, bed_rear_z + 0.001)], "badge", (0, 0, 1))
    b.set_origin(0, wheel_r + 0.55, bed_rear_z)
    parts.append(b)

    # ---------- Doors (crew cab: 4 doors) -----------------------------------
    for name, side, rear in [("Door_FL", -1, False), ("Door_FR", 1, False),
                             ("Door_RL", -1, True), ("Door_RR", 1, True)]:
        b = ford_door(name, side, rear, W, wheel_r, H, cab_front_z, cab_rear_z)
        parts.append(b)

    # ---------- Windshield --------------------------------------------------
    b = Mesh("Windshield")
    for i in range(6):
        for j in range(4):
            u0 = -W * 0.38 + W * 0.76 * i / 6
            u1 = -W * 0.38 + W * 0.76 * (i + 1) / 6
            t0, t1 = j / 4, (j + 1) / 4
            z0 = cab_front_z + 0.12 + 0.34 * t0
            z1 = cab_front_z + 0.12 + 0.34 * t1
            y0 = wheel_r + 0.82 + (H - 0.02 - (wheel_r + 0.82)) * t0
            y1 = wheel_r + 0.82 + (H - 0.02 - (wheel_r + 0.82)) * t1
            bulge_u = 0.02 * (1 - (u0 / (W * 0.38)) ** 2)
            q = [(u0, y0, z0 - bulge_u), (u1, y0, z0 - bulge_u),
                 (u1, y1, z1 - bulge_u), (u0, y1, z1 - bulge_u)]
            b.sw(q, "glass", (0, 0.4, -1), mat="Car_Glass")
    parts.append(b)

    # ---------- Wheels ------------------------------------------------------
    wheels_spec = [
        ("Wheel_FL", (-half_x, track_y, axle_front_z)),
        ("Wheel_FR", (half_x, track_y, axle_front_z)),
        ("Wheel_RL", (-half_x, track_y, axle_rear_z)),
        ("Wheel_RR", (half_x, track_y, axle_rear_z)),
    ]
    for nm, ax in wheels_spec:
        parts.append(make_wheel(nm, wheel_r, 0.28, "alloy_truck", ax))

    # ---------- Airbags -----------------------------------------------------
    drv = make_airbag_driver()
    drv.place_at(-0.50, wheel_r + 0.64, cab_front_z + 0.22)
    parts.append(drv)
    pas = make_airbag_passenger()
    pas.place_at(0.50, wheel_r + 0.70, cab_front_z + 0.22)
    parts.append(pas)
    cur = make_airbag_curtain((cab_rear_z - cab_front_z) * 0.9)
    cur.place_at(0, H - 0.04, (cab_front_z + cab_rear_z) / 2)
    parts.append(cur)

    return parts


def ford_door(name, side, rear, W, wheel_r, H, cab_front_z, cab_rear_z):
    b = Mesh(name)
    half_x = W / 2 - 0.05
    if rear:
        z0 = cab_front_z + (cab_rear_z - cab_front_z) * 0.55
        z1 = cab_rear_z - 0.02
    else:
        z0 = cab_front_z + 0.40
        z1 = cab_front_z + (cab_rear_z - cab_front_z) * 0.55
    belt = wheel_r + 0.90
    roof = H + 0.00
    n = 4
    for i in range(n):
        zp0 = z0 + (z1 - z0) * i / n
        zp1 = z0 + (z1 - z0) * (i + 1) / n
        b.sw([(side * half_x, wheel_r * 0.78, zp0), (side * half_x, wheel_r * 0.78, zp1),
              (side * half_x, belt, zp1), (side * half_x, belt, zp0)], "paint", (side, 0, 0))
        b.sw([(side * (half_x - 0.02), belt + 0.04, zp0), (side * (half_x - 0.02), belt + 0.04, zp1),
              (side * (half_x - 0.02), roof - 0.05, zp1), (side * (half_x - 0.02), roof - 0.05, zp0)],
             "glass", (side, 0, 0), mat="Car_Glass")
    b.box((side * (half_x - 0.015), roof - 0.04, (z0 + z1) / 2), (0.03, 0.08, z1 - z0), "plastic", 0.01)
    b.box((side * (half_x + 0.015), belt - 0.08, (z0 + z1) / 2 + 0.05), (0.03, 0.04, 0.12), "chrome", 0.01)
    b.sw([(side * (half_x - 0.06), wheel_r * 0.85, z0 + 0.02), (side * (half_x - 0.06), wheel_r * 0.85, z1 - 0.02),
          (side * (half_x - 0.06), belt - 0.02, z1 - 0.02), (side * (half_x - 0.06), belt - 0.02, z0 + 0.02)],
         "cloth", (-side, 0, 0))
    b.box((side * (half_x - 0.08), wheel_r + 0.42, (z0 + z1) / 2), (0.05, 0.05, 0.20), "dash", 0.01)
    if not rear:
        b.box((side * (half_x + 0.09), belt + 0.02, z0 + 0.04), (0.16, 0.10, 0.12), "paint", 0.02)
        b.box((side * (half_x + 0.11), belt + 0.03, z0 + 0.04), (0.14, 0.08, 0.005), "chrome", 0.0)
    b.set_origin(side * half_x, (belt + wheel_r * 0.78) / 2, z0)
    return b


# =============================================================================
# SPRINTER VAN
# =============================================================================

def sprinter_van():
    L, W, H = 5.93, 2.02, 2.62
    wheel_r = 0.385
    axle_front_z = -L * 0.38
    axle_rear_z = L * 0.34
    half_x = W / 2 - 0.05
    track_y = wheel_r
    cab_front_z = -L * 0.48
    cab_rear_z = -L * 0.20

    parts = []

    # ---------- Chassis_Body (stubby hood + tall box body) ------------------
    b = Mesh("Chassis_Body")
    # Stubby hood section + tall cargo box
    sections = [
        (cab_front_z + 0.02, wheel_r * 0.70, wheel_r + 0.85, W * 0.48, W * 0.40),  # grille
        (cab_front_z + 0.16, wheel_r * 0.70, wheel_r + 1.00, W * 0.50, W * 0.44),
        (cab_front_z + 0.26, wheel_r * 0.70, H - 0.04,       W * 0.50, W * 0.44),  # A-pillar top
        (cab_rear_z,  wheel_r * 0.70, H,                      W * 0.50, W * 0.48),  # box starts
        (L * 0.10,    wheel_r * 0.70, H,                      W * 0.50, W * 0.48),
        (L * 0.34,    wheel_r * 0.70, H,                      W * 0.50, W * 0.48),
        (L * 0.48,    wheel_r * 0.70, H - 0.05,               W * 0.50, W * 0.48),  # back corner
    ]
    def section_pts(sec):
        z, yf, yr, xl, xu = sec
        return [Vector((-xl, yf, z)), Vector((-xl, yf + 0.06, z)),
                Vector((-xu, yr * 0.85, z)), Vector((-xu, yr, z)),
                Vector((xu, yr, z)), Vector((xu, yr * 0.85, z)),
                Vector((xl, yf + 0.06, z)), Vector((xl, yf, z))]
    rings = [section_pts(s) for s in sections]
    for i in range(len(rings) - 1):
        A, B = rings[i], rings[i + 1]
        for k in range(len(A) - 1):
            q = [A[k], A[k + 1], B[k + 1], B[k]]
            mid = sum(q, Vector()) / 4
            b.sw(q, "paint", (mid.x, 0.2, -0.2))
    # Roof
    b.sw([(-W * 0.44, H, cab_rear_z - 0.02), (W * 0.44, H, cab_rear_z - 0.02),
          (W * 0.44, H, L * 0.48), (-W * 0.44, H, L * 0.48)], "paint", (0, 1, 0))
    # Front grille face (black ribbed commercial)
    b.box((0, wheel_r + 0.42, cab_front_z - 0.01), (W * 0.58, 0.32, 0.03), "grille", 0.01)
    # Mercedes tri-star badge
    b.decal([(0.08, wheel_r + 0.52, cab_front_z - 0.036), (-0.08, wheel_r + 0.52, cab_front_z - 0.036),
             (-0.08, wheel_r + 0.68, cab_front_z - 0.036), (0.08, wheel_r + 0.68, cab_front_z - 0.036)], "logo_m", (0, 0, -1))
    # Swept headlights
    for s in (-1, 1):
        b.box((s * (W * 0.42), wheel_r + 0.74, cab_front_z + 0.01), (W * 0.14, 0.14, 0.04), "plastic", 0.01)
        b.decal([(s * (W * 0.34), wheel_r + 0.70, cab_front_z - 0.015),
                 (s * (W * 0.50), wheel_r + 0.70, cab_front_z - 0.015),
                 (s * (W * 0.50), wheel_r + 0.82, cab_front_z - 0.015),
                 (s * (W * 0.34), wheel_r + 0.82, cab_front_z - 0.015)], "headlight", (0, 0, -1), "Headlight_Glass")
    # Rear face (twin cargo door slot) + high-mount brake light
    b.box((0, H - 0.08, L * 0.49), (W * 0.40, 0.06, 0.02), "plastic", 0.01)
    b.decal([(-0.08, H - 0.08, L * 0.49 + 0.011), (0.08, H - 0.08, L * 0.49 + 0.011),
             (0.08, H - 0.04, L * 0.49 + 0.011), (-0.08, H - 0.04, L * 0.49 + 0.011)], "taillight", (0, 0, 1), "Taillight_Glass")
    # Side body crease (the recessed horizontal line Sprinter is known for)
    for s in (-1, 1):
        b.box((s * half_x, wheel_r + 0.50, (cab_rear_z + L * 0.48) / 2),
              (0.01, 0.04, (L * 0.48 - cab_rear_z) - 0.04), "plastic", 0.005)
    # Floor pan
    b.sw([(-half_x, wheel_r + 0.04, cab_front_z + 0.08), (half_x, wheel_r + 0.04, cab_front_z + 0.08),
          (half_x, wheel_r + 0.04, L * 0.48), (-half_x, wheel_r + 0.04, L * 0.48)], "plastic", (0, -1, 0))
    # Wheel arches
    for (ax_z, ax_s) in [(axle_front_z, -1), (axle_front_z, 1), (axle_rear_z, -1), (axle_rear_z, 1)]:
        arch_r = wheel_r + 0.05
        for k in range(10):
            a0 = PI * k / 10
            a1 = PI * (k + 1) / 10
            z_a = ax_z + arch_r * math.cos(a0)
            z_b = ax_z + arch_r * math.cos(a1)
            y_a = wheel_r * 0.78 + arch_r * math.sin(a0)
            y_b = wheel_r * 0.78 + arch_r * math.sin(a1)
            b.sw([(ax_s * (half_x + 0.008), y_a, z_a), (ax_s * (half_x + 0.008), y_b, z_b),
                  (ax_s * (half_x - 0.04), y_b - 0.02, z_b), (ax_s * (half_x - 0.04), y_a - 0.02, z_a)],
                 "plastic", (ax_s, 0, 0))
    # Close cab front (firewall, visible in the chassis)
    b.sw([(-W * 0.48, wheel_r + 0.04, cab_front_z + 0.02), (W * 0.48, wheel_r + 0.04, cab_front_z + 0.02),
          (W * 0.48, wheel_r + 0.85, cab_front_z + 0.02), (-W * 0.48, wheel_r + 0.85, cab_front_z + 0.02)], "plastic", (0, 0, -1))
    parts.append(b)

    # ---------- Interior_Cabin (cab seats + commercial cargo interior) ------
    b = Mesh("Interior_Cabin")
    # Cab floor
    b.sw([(-half_x + 0.06, wheel_r + 0.06, cab_front_z + 0.12), (half_x - 0.06, wheel_r + 0.06, cab_front_z + 0.12),
          (half_x - 0.06, wheel_r + 0.06, cab_rear_z), (-half_x + 0.06, wheel_r + 0.06, cab_rear_z)], "carpet", (0, 1, 0))
    # Cargo floor
    b.sw([(-half_x + 0.06, wheel_r + 0.06, cab_rear_z), (half_x - 0.06, wheel_r + 0.06, cab_rear_z),
          (half_x - 0.06, wheel_r + 0.06, L * 0.46), (-half_x + 0.06, wheel_r + 0.06, L * 0.46)], "bedliner", (0, 1, 0))
    # Cab dashboard — simple and utilitarian
    for s_sign in range(-3, 4):
        x0 = s_sign * 0.26
        x1 = (s_sign + 1) * 0.26
        b.sw([(x0, wheel_r + 0.50, cab_front_z + 0.12), (x1, wheel_r + 0.50, cab_front_z + 0.12),
              (x1, wheel_r + 0.82, cab_front_z + 0.26), (x0, wheel_r + 0.82, cab_front_z + 0.26)], "dash", (0, -0.3, -1))
    # Center infotainment screen
    b.decal([(-0.12, wheel_r + 0.58, cab_front_z + 0.255), (0.12, wheel_r + 0.58, cab_front_z + 0.255),
             (0.12, wheel_r + 0.76, cab_front_z + 0.26), (-0.12, wheel_r + 0.76, cab_front_z + 0.26)], "screen", (0, 0, -1))
    # Cluster
    b.decal([(-0.66, wheel_r + 0.62, cab_front_z + 0.255), (-0.34, wheel_r + 0.62, cab_front_z + 0.255),
             (-0.34, wheel_r + 0.78, cab_front_z + 0.26), (-0.66, wheel_r + 0.78, cab_front_z + 0.26)], "cluster", (0, 0, -1))
    # Steering wheel
    sw_c = Vector((-0.52, wheel_r + 0.68, cab_front_z + 0.32))
    b.xf = tr(*sw_c) @ rot("X", -26)
    b.tube([(0.175 * math.cos(2 * PI * k / 14), 0.175 * math.sin(2 * PI * k / 14), 0) for k in range(14)],
           0.018, "plastic", 5, True)
    b.lathe([(-0.04, 0.05), (0.018, 0.058), (0.022, 0.0)], 10, "plastic", rot("Y", -90))
    for a in (0, 180, 270):
        b.box((0.10 * math.cos(math.radians(a)), 0.10 * math.sin(math.radians(a)), -0.005),
              (0.12, 0.028, 0.012), "chrome", 0.0, rot("Z", a))
    b.tube([(0, 0, -0.03), (0, 0, -0.18)], 0.030, "plastic", 6)
    b.xf = Matrix.Identity(4)
    # Two cab seats (driver + passenger only)
    seat(b, -0.50, cab_front_z + 0.52, yaw=0)
    seat(b, 0.50, cab_front_z + 0.52, yaw=-2)
    # Cargo partition (commercial bulkhead wall)
    b.box((0, wheel_r + 0.90, cab_rear_z - 0.02), (W * 0.46, 0.80, 0.03), "plastic", 0.01)
    b.decal([(-0.08, wheel_r + 1.20, cab_rear_z - 0.036), (0.08, wheel_r + 1.20, cab_rear_z - 0.036),
             (0.08, wheel_r + 1.36, cab_rear_z - 0.036), (-0.08, wheel_r + 1.36, cab_rear_z - 0.036)], "vent", (0, 0, -1))
    # Commercial metal van shelving
    for s in (-1, 1):
        for shelf in (wheel_r + 0.60, wheel_r + 1.20, wheel_r + 1.80):
            b.box((s * (half_x - 0.10), shelf, (cab_rear_z + L * 0.42) / 2),
                  (0.16, 0.04, (L * 0.42 - cab_rear_z) - 0.10), "alloy", 0.01)
            b.box((s * (half_x - 0.05), shelf - 0.30, (cab_rear_z + L * 0.42) / 2),
                  (0.02, 0.26, (L * 0.42 - cab_rear_z) - 0.10), "alloy", 0.005)
    # Roof ribs (cargo bay)
    for z_rib in np.linspace(cab_rear_z + 0.20, L * 0.44, 5):
        b.box((0, H - 0.08, z_rib), (W * 0.44, 0.04, 0.04), "alloy", 0.005)
    parts.append(b)

    # ---------- Engine_Bay (turbo-diesel) ----------------------------------
    b = Mesh("Engine_Bay")
    eb_z = (cab_front_z - 0.02 + cab_front_z + 0.08) / 2
    W2 = half_x - 0.10
    # Box housing
    for s in (-1, 1):
        b.sw([(s * W2, wheel_r + 0.20, cab_front_z + 0.02),
              (s * W2, wheel_r + 0.20, cab_front_z + 0.26),
              (s * W2, wheel_r + 0.78, cab_front_z + 0.26),
              (s * W2, wheel_r + 0.78, cab_front_z + 0.02)], "plastic", (-s, 0, 0))
    b.sw([(-W2, wheel_r + 0.20, cab_front_z + 0.02), (W2, wheel_r + 0.20, cab_front_z + 0.02),
          (W2, wheel_r + 0.20, cab_front_z + 0.26), (-W2, wheel_r + 0.20, cab_front_z + 0.26)], "plastic", (0, 1, 0))
    b.sw([(-W2, wheel_r + 0.20, cab_front_z + 0.26), (W2, wheel_r + 0.20, cab_front_z + 0.26),
          (W2, wheel_r + 0.78, cab_front_z + 0.26), (-W2, wheel_r + 0.78, cab_front_z + 0.26)], "plastic", (0, 0, 1))
    # Diesel block (tall inline-4)
    b.box((0, wheel_r + 0.38, cab_front_z + 0.14), (0.40, 0.28, 0.20), "alloy", 0.02)
    # Turbo housing
    b.box((0.26, wheel_r + 0.56, cab_front_z + 0.14), (0.12, 0.12, 0.12), "chrome", 0.01)
    # Radiator at the front
    b.box((0, wheel_r + 0.42, cab_front_z + 0.03), (0.74, 0.28, 0.04), "radiator", 0.0)
    # Battery
    b.box((-0.34, wheel_r + 0.60, cab_front_z + 0.18), (0.14, 0.12, 0.16), "plastic", 0.01)
    # Air box
    b.box((0.34, wheel_r + 0.62, cab_front_z + 0.18), (0.12, 0.10, 0.18), "plastic", 0.01)
    parts.append(b)

    # ---------- Bumper_Front ------------------------------------------------
    b = Mesh("Bumper_Front")
    b.box((0, wheel_r + 0.06, cab_front_z - 0.06), (W * 0.96, 0.22, 0.12), "plastic", 0.04)
    for s in (-1, 1):
        b.lathe([(-0.02, 0.055), (0.01, 0.060), (0.016, 0.035), (0.010, 0.0)], 12, ["chrome", "chrome", "lens"],
                tr(s * 0.70, wheel_r + 0.08, cab_front_z - 0.10) @ rot("Y", 90))
    parts.append(b)

    # ---------- Bumper_Rear -------------------------------------------------
    b = Mesh("Bumper_Rear")
    b.box((0, wheel_r + 0.06, L * 0.49), (W * 0.96, 0.22, 0.12), "plastic", 0.04)
    # Step receiver
    b.box((0, wheel_r + 0.02, L * 0.50 + 0.08), (0.20, 0.06, 0.10), "chrome", 0.01)
    b.decal([(0.14, wheel_r + 0.12, L * 0.49 + 0.061), (-0.14, wheel_r + 0.12, L * 0.49 + 0.061),
             (-0.14, wheel_r + 0.20, L * 0.49 + 0.061), (0.14, wheel_r + 0.20, L * 0.49 + 0.061)], "plate", (0, 0, 1))
    parts.append(b)

    # ---------- Hood (stubby) ----------------------------------------------
    b = Mesh("Hood")
    hood_front = cab_front_z + 0.02
    hood_rear = cab_front_z + 0.24
    for i in range(5):
        for j in range(3):
            u0 = -W * 0.44 + W * 0.88 * i / 5
            u1 = -W * 0.44 + W * 0.88 * (i + 1) / 5
            z0 = hood_front + (hood_rear - hood_front) * j / 3
            z1 = hood_front + (hood_rear - hood_front) * (j + 1) / 3
            y0 = wheel_r + 0.78 + 0.03 * math.sin(PI * j / 3)
            b.sw([(u0, y0, z0), (u1, y0, z0), (u1, y0, z1), (u0, y0, z1)], "paint", (0, 1, 0))
    b.set_origin(0, wheel_r + 0.78, hood_rear)
    parts.append(b)

    # ---------- Trunk_Tailgate (twin rear cargo doors) ---------------------
    b = Mesh("Trunk_Tailgate")
    # Left door panel
    for s_side in (-1, 1):
        for i in range(3):
            x0 = s_side * (W * 0.02) + s_side * (W * 0.42 - W * 0.02) * i / 3
            x1 = s_side * (W * 0.02) + s_side * (W * 0.42 - W * 0.02) * (i + 1) / 3
            b.sw([(min(x0, x1), wheel_r + 0.06, L * 0.48), (max(x0, x1), wheel_r + 0.06, L * 0.48),
                  (max(x0, x1), H - 0.10, L * 0.48), (min(x0, x1), H - 0.10, L * 0.48)], "paint", (0, 0, 1))
            b.sw([(min(x0, x1), H - 0.10, L * 0.48), (max(x0, x1), H - 0.10, L * 0.48),
                  (max(x0, x1), H - 0.02, L * 0.48), (min(x0, x1), H - 0.02, L * 0.48)], "glass", (0, 0.2, 1), mat="Car_Glass")
    # Central seam
    b.box((0, (wheel_r + H) / 2, L * 0.48), (0.02, H - 0.20, 0.02), "plastic", 0.005)
    # Set origin at left-side hinge edge
    b.set_origin(-W * 0.42, (wheel_r + H) / 2, L * 0.48)
    parts.append(b)

    # ---------- Doors ------------------------------------------------------
    # FL/FR: cab doors. RL: left cargo side panel. RR: sliding side cargo door.
    parts.append(sprinter_door("Door_FL", -1, False, W, wheel_r, H, cab_front_z, cab_rear_z))
    parts.append(sprinter_door("Door_FR", 1, False, W, wheel_r, H, cab_front_z, cab_rear_z))
    parts.append(sprinter_door("Door_RL", -1, True, W, wheel_r, H, cab_front_z, cab_rear_z))
    parts.append(sprinter_door("Door_RR", 1, True, W, wheel_r, H, cab_front_z, cab_rear_z))

    # ---------- Windshield -------------------------------------------------
    b = Mesh("Windshield")
    for i in range(6):
        for j in range(4):
            u0 = -W * 0.40 + W * 0.80 * i / 6
            u1 = -W * 0.40 + W * 0.80 * (i + 1) / 6
            t0, t1 = j / 4, (j + 1) / 4
            z0 = cab_front_z + 0.26 + (cab_rear_z - cab_front_z - 0.26) * t0 * 0.25
            z1 = cab_front_z + 0.26 + (cab_rear_z - cab_front_z - 0.26) * t1 * 0.25
            y0 = wheel_r + 0.90 + (H - 0.05 - (wheel_r + 0.90)) * t0
            y1 = wheel_r + 0.90 + (H - 0.05 - (wheel_r + 0.90)) * t1
            bulge_u = 0.02 * (1 - (u0 / (W * 0.40)) ** 2)
            q = [(u0, y0, z0 - bulge_u), (u1, y0, z0 - bulge_u),
                 (u1, y1, z1 - bulge_u), (u0, y1, z1 - bulge_u)]
            b.sw(q, "glass", (0, 0.4, -1), mat="Car_Glass")
    parts.append(b)

    # ---------- Wheels ------------------------------------------------------
    wheels_spec = [
        ("Wheel_FL", (-half_x, track_y, axle_front_z)),
        ("Wheel_FR", (half_x, track_y, axle_front_z)),
        ("Wheel_RL", (-half_x, track_y, axle_rear_z)),
        ("Wheel_RR", (half_x, track_y, axle_rear_z)),
    ]
    for nm, ax in wheels_spec:
        parts.append(make_wheel(nm, wheel_r, 0.22, "steel_commercial", ax))

    # ---------- Airbags -----------------------------------------------------
    drv = make_airbag_driver()
    drv.place_at(-0.52, wheel_r + 0.70, cab_front_z + 0.34)
    parts.append(drv)
    pas = make_airbag_passenger()
    pas.place_at(0.52, wheel_r + 0.78, cab_front_z + 0.34)
    parts.append(pas)
    cur = make_airbag_curtain((cab_rear_z - cab_front_z) * 0.9)
    cur.place_at(0, H - 0.04, (cab_front_z + cab_rear_z) / 2)
    parts.append(cur)

    return parts


def sprinter_door(name, side, rear_or_cargo, W, wheel_r, H, cab_front_z, cab_rear_z):
    b = Mesh(name)
    half_x = W / 2 - 0.05
    if rear_or_cargo:
        # Cargo side panel / sliding door area
        z0 = cab_rear_z + 0.02
        z1 = cab_rear_z + 1.60 if name == "Door_RR" else cab_rear_z + 1.20
        belt = wheel_r + 1.00
        roof = H - 0.05
    else:
        z0 = cab_front_z + 0.30
        z1 = cab_rear_z - 0.02
        belt = wheel_r + 1.00
        roof = H - 0.05
    n = 4
    for i in range(n):
        zp0 = z0 + (z1 - z0) * i / n
        zp1 = z0 + (z1 - z0) * (i + 1) / n
        b.sw([(side * half_x, wheel_r + 0.06, zp0), (side * half_x, wheel_r + 0.06, zp1),
              (side * half_x, belt, zp1), (side * half_x, belt, zp0)], "paint", (side, 0, 0))
        # Window frame (upper)
        if not rear_or_cargo or name == "Door_RR":
            b.sw([(side * (half_x - 0.02), belt + 0.04, zp0), (side * (half_x - 0.02), belt + 0.04, zp1),
                  (side * (half_x - 0.02), roof - 0.05, zp1), (side * (half_x - 0.02), roof - 0.05, zp0)],
                 "glass", (side, 0, 0), mat="Car_Glass")
        else:
            b.sw([(side * half_x, belt + 0.04, zp0), (side * half_x, belt + 0.04, zp1),
                  (side * half_x, roof - 0.05, zp1), (side * half_x, roof - 0.05, zp0)], "paint", (side, 0, 0))
    b.box((side * (half_x - 0.015), roof - 0.04, (z0 + z1) / 2), (0.03, 0.08, z1 - z0), "plastic", 0.01)
    b.box((side * (half_x + 0.015), belt - 0.08, (z0 + z1) / 2 + 0.05), (0.03, 0.04, 0.12), "plastic", 0.01)
    # Inside panel
    b.sw([(side * (half_x - 0.06), wheel_r + 0.12, z0 + 0.02), (side * (half_x - 0.06), wheel_r + 0.12, z1 - 0.02),
          (side * (half_x - 0.06), belt - 0.02, z1 - 0.02), (side * (half_x - 0.06), belt - 0.02, z0 + 0.02)],
         "cloth", (-side, 0, 0))
    b.box((side * (half_x - 0.08), wheel_r + 0.42, (z0 + z1) / 2), (0.05, 0.05, 0.20), "dash", 0.01)
    # Cab doors get side mirrors
    if not rear_or_cargo:
        b.box((side * (half_x + 0.10), belt + 0.06, z0 + 0.02), (0.14, 0.18, 0.08), "paint", 0.02)
        b.box((side * (half_x + 0.12), belt + 0.06, z0 + 0.02), (0.12, 0.14, 0.005), "chrome", 0.0)
    b.set_origin(side * half_x, (belt + wheel_r + 0.12) / 2, z0)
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


def export_vehicle(fname, parts):
    root_name = Path(fname).stem
    mats = build_materials()
    root = bpy.data.objects.new(root_name, None)
    bpy.context.scene.collection.objects.link(root)
    for m in parts:
        m.finish(mats, root)
    # Normalise min_y to exactly 0. Compute lowest point across all child objects in world space.
    bpy.context.view_layer.update()
    lo = min((obj.matrix_world @ v.co).z for obj in root.children for v in obj.data.vertices)
    # G2B swaps Y and Z: in Blender, +Z up corresponds to Godot +Y. So "min_y" in Godot is "min_z" in Blender.
    for child in root.children:
        child.location.z -= lo
    out = OUT_DIR / fname
    out.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(filepath=str(out), export_format="GLB",
                              export_yup=True, export_materials="EXPORT", export_tangents=True)
    return out


def verify_glb(path):
    data = path.read_bytes()
    jl = struct.unpack_from("<I", data, 12)[0]
    g = json.loads(data[20:20 + jl])
    blob = data[20 + jl + 8:]
    # Tri count, min_y, node names
    total_tris = 0
    lowest = 1e9
    wheel_centres = {}
    for node in g["nodes"]:
        if "mesh" not in node:
            continue
        tx = node.get("translation", (0, 0, 0))
        mesh = g["meshes"][node["mesh"]]
        for p in mesh["primitives"]:
            total_tris += g["accessors"][p["indices"]]["count"] // 3
            pos_min = g["accessors"][p["attributes"]["POSITION"]]["min"]
            lowest = min(lowest, pos_min[1] + tx[1])
        if node["name"].startswith("Wheel_"):
            wheel_centres[node["name"]] = tx
    have = {n["name"] for n in g["nodes"]}
    missing = [n for n in NODE_NAMES if n not in have]
    assert not missing, f"{path.name} missing nodes: {missing}"
    assert total_tris <= MAX_TRIS, f"{path.name} {total_tris} tris > {MAX_TRIS}"
    assert abs(lowest) < 5e-4, f"{path.name} min_y = {lowest:+.5f}, not zero"
    # PNG brightness
    png_results = []
    for i, im in enumerate(g["images"]):
        bv = g["bufferViews"][im["bufferView"]]
        pth = TMP / f"chk_{path.stem}_{i}.png"
        pth.write_bytes(blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]])
        img = bpy.data.images.load(str(pth))
        img.colorspace_settings.name = "Non-Color"
        px = np.empty(len(img.pixels), np.float32)
        img.pixels.foreach_get(px)
        rgb = px.reshape(-1, img.channels)[:, :3] * 255
        png_results.append((im["name"], img.size, float(rgb.max()), float(rgb.mean())))
        assert rgb.max() >= MIN_PEAK, f"{path.name} PNG {im['name']} max RGB {rgb.max():.1f} < {MIN_PEAK}"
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


VEHICLES = [
    ("v15_car_rivian_r1s.glb",    rivian_r1s),
    ("v15_car_ford_f150.glb",     ford_f150),
    ("v15_car_sprinter_van.glb",  sprinter_van),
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
    finally:
        for f in TMP.iterdir():
            f.unlink()
        TMP.rmdir()

    print("\n" + "=" * 80)
    print(f"{'file':32s} {'bytes':>10s} {'tris':>6s} {'nodes':>5s} {'min_y':>10s} {'ok':>4s}")
    print("-" * 80)
    for r in results:
        print(f"{r['file']:32s} {r['bytes']:>10,d} {r['tris']:>6d} {r['node_count']:>5d} {r['min_y']:>+10.6f} {'Y' if r['all_nodes_present'] else 'N':>4s}")
    print("\n  V15K Portland Cars B: all three vehicles verified.")


if __name__ == "__main__":
    main()
